from contextlib import asynccontextmanager
from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from app.core.config import settings
from app.core.logging import CorrelationLoggingMiddleware
from app.core.ratelimit import enforce_analyze_rate_limit
from app.db.store import (
    check_db,
    create_lead,
    delete_lead,
    get_analysis,
    get_lead,
    init_db,
    list_analysis_edits,
    list_analysis_runs,
    list_lead_analyses,
    list_leads,
    mark_interrupted_analyses_failed,
    record_edit,
    record_run,
    save_analysis,
    update_analysis,
    update_lead,
)
from pydantic import BaseModel, Field
from app.schemas import Analysis as AnalysisSchema, AnalysisUpdate, AnalyzeRequest, EditRecord, LeadUpdate, RunRecord
from app.services.analysis import analyze, drafts, profile_gaps, score
from app.services.guardrails import inspect_analysis_guardrails
from app.services.integrations import export_lead_to_crm
from app.services.runner import runner
from app.services.towns import load_towns, match_towns_detailed


@asynccontextmanager
async def lifespan(application: FastAPI):
    load_towns()
    init_db()
    mark_interrupted_analyses_failed()
    yield


app=FastAPI(title="Agent Lead Copilot", version="0.2.0", lifespan=lifespan)
app.add_middleware(CorrelationLoggingMiddleware)
app.add_middleware(CORSMiddleware, allow_origins=[settings.frontend_origin,"http://localhost:5173"], allow_methods=["*"], allow_headers=["*"])

@app.get("/api/health")
def health(): return {"status":"ok","provider":"openrouter" if settings.openrouter_api_key else "deterministic-demo"}

@app.get("/api/health/ready")
def readiness():
    try:
        check_db()
        town_count = len(load_towns())
    except Exception as exc:
        return JSONResponse(
            status_code=503,
            content={"status": "unready", "error": str(exc)},
        )
    return {
        "status": "ready",
        "checks": {
            "database": "ok",
            "towns": town_count,
            "provider": "openrouter" if settings.openrouter_api_key else "deterministic-demo",
        },
    }

@app.get("/api/leads")
def leads(): return list_leads()

class LeadCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)

@app.post('/api/leads', status_code=201)
def new_lead(request: LeadCreate):
    if not request.name.strip():
        raise HTTPException(422, 'Name must not be blank')
    return create_lead(request.name.strip())

@app.get('/api/leads/{lead_id}')
def lead_detail(lead_id: int):
    result = get_lead(lead_id)
    if result is None:
        raise HTTPException(404, 'Lead not found')
    return result

@app.patch('/api/leads/{lead_id}')
def patch_lead(lead_id: int, request: LeadUpdate):
    cleaned_name = None
    if request.name is not None:
        cleaned_name = request.name.strip()
        if not cleaned_name:
            raise HTTPException(422, 'Name must not be blank')
    result = update_lead(lead_id, name=cleaned_name, stage=request.stage)
    if result is None:
        raise HTTPException(404, 'Lead not found')
    return result

@app.delete('/api/leads/{lead_id}', status_code=204)
def remove_lead(lead_id: int):
    if not delete_lead(lead_id):
        raise HTTPException(404, 'Lead not found')

@app.get('/api/leads/{lead_id}/analyses', response_model=list[AnalysisSchema])
def lead_analyses(lead_id: int):
    items = list_lead_analyses(lead_id)
    if items is None:
        raise HTTPException(404, 'Lead not found')
    return items

@app.post('/api/leads/{lead_id}/export-crm')
async def export_crm(lead_id: int, analysis_id: int | None = None):
    lead = get_lead(lead_id)
    if lead is None:
        raise HTTPException(404, 'Lead not found')
    analyses_list = list_lead_analyses(lead_id) or []
    target_analysis = (
        next((item for item in analyses_list if item.id == analysis_id), None)
        if analysis_id is not None
        else (analyses_list[0] if analyses_list else None)
    )
    if analysis_id is not None and target_analysis is None:
        raise HTTPException(404, 'Analysis not found for this lead')
    return await export_lead_to_crm(lead, target_analysis)

@app.post("/api/leads/{lead_id}/analyze", response_model=AnalysisSchema, dependencies=[Depends(enforce_analyze_rate_limit)])
async def create_analysis(lead_id: int, request: AnalyzeRequest):
    if get_lead(lead_id) is None:
        raise HTTPException(404, 'Lead not found')
    result=await analyze(request.raw_text,request.name,request.source_type,settings.llm_model)
    result=save_analysis(lead_id,result)
    record_run(
        analysis_id=result.id,
        node="analyze",
        model=result.model,
        status=result.status,
        latency_ms=result.latency_ms,
        prompt_tokens=result.total_tokens,
        completion_tokens=0,
        error=result.errors[0].message if result.errors else None,
    )
    return result

@app.post("/api/leads/{lead_id}/analyze/async", response_model=AnalysisSchema, status_code=202, dependencies=[Depends(enforce_analyze_rate_limit)])
async def create_analysis_async(lead_id: int, request: AnalyzeRequest):
    if get_lead(lead_id) is None:
        raise HTTPException(404, 'Lead not found')
    return runner.start(lead_id, request.raw_text, request.name, request.source_type)

@app.get("/api/analyses/{analysis_id}/stream")
async def stream_analysis(analysis_id: int):
    existing = get_analysis(analysis_id)
    if not existing:
        raise HTTPException(404, "Analysis not found")
    return StreamingResponse(
        runner.stream(analysis_id, existing),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )

@app.get("/api/analyses/{analysis_id}", response_model=AnalysisSchema)
def analysis(analysis_id: int):
    result=get_analysis(analysis_id)
    if not result: raise HTTPException(404,"Analysis not found")
    return result

@app.patch("/api/analyses/{analysis_id}", response_model=AnalysisSchema)
def patch_analysis(analysis_id: int, request: AnalysisUpdate):
    current = get_analysis(analysis_id)
    if not current:
        raise HTTPException(404, "Analysis not found")

    updates: dict = {}
    stale = set(current.stale_sections)
    review_status = request.review_status or current.review_status

    if request.profile is not None:
        updates["profile"] = request.profile
        gaps, questions = profile_gaps(request.profile)
        updates["gaps"] = gaps
        updates["clarifying_questions"] = questions
        if request.recompute:
            new_score = score(request.profile)
            new_matches, notes, excluded_matches = match_towns_detailed(request.profile)
            new_email, new_brief = drafts(request.profile, new_score, new_matches)
            updates.update(
                score=new_score,
                matches=new_matches,
                excluded_matches=excluded_matches,
                evidence_warnings=notes,
                email=new_email,
                brief=new_brief,
                draft_source="template",
                status="complete",
            )
            stale.clear()
        else:
            stale.update(["score", "matches", "email", "brief"])
        if request.review_status is None:
            review_status = "draft"

    if request.email is not None:
        updates["email"] = request.email
        stale.discard("email")
        if request.review_status is None and review_status == "approved":
            review_status = "draft"

    if request.brief is not None:
        updates["brief"] = request.brief
        stale.discard("brief")
        if request.review_status is None and review_status == "approved":
            review_status = "draft"

    updates["stale_sections"] = sorted(stale)
    updates["review_status"] = review_status
    candidate = current.model_copy(update=updates)
    candidate = candidate.model_copy(
        update={
            "guardrail_warnings": inspect_analysis_guardrails(
                candidate.email, candidate.brief, candidate.matches
            )
        }
    )
    updated = update_analysis(analysis_id, candidate)
    if not updated:
        raise HTTPException(404, "Analysis not found")

    if request.profile is not None:
        record_edit(analysis_id, "profile", current.profile.model_dump_json(), updated.profile.model_dump_json())
    if request.email is not None:
        record_edit(
            analysis_id,
            "email",
            current.email.model_dump_json() if current.email else "null",
            updated.email.model_dump_json() if updated.email else "null",
        )
    if request.brief is not None:
        record_edit(
            analysis_id,
            "brief",
            current.brief.model_dump_json() if current.brief else "null",
            updated.brief.model_dump_json() if updated.brief else "null",
        )
    if request.review_status is not None and request.review_status != current.review_status:
        record_edit(
            analysis_id,
            "review_status",
            f'"{current.review_status}"',
            f'"{updated.review_status}"',
        )
    return updated


@app.get("/api/analyses/{analysis_id}/edits", response_model=list[EditRecord])
def analysis_edits(analysis_id: int):
    items = list_analysis_edits(analysis_id)
    if items is None:
        raise HTTPException(404, "Analysis not found")
    return items


@app.get("/api/analyses/{analysis_id}/runs", response_model=list[RunRecord])
def analysis_runs(analysis_id: int):
    items = list_analysis_runs(analysis_id)
    if items is None:
        raise HTTPException(404, "Analysis not found")
    return items

@app.get("/api/towns")
def towns(region: str | None = None):
    return [town.model_dump(mode="json") for town in load_towns(region=region)]

try:
    app.mount("/", StaticFiles(directory="frontend/dist", html=True), name="frontend")
except RuntimeError:
    pass

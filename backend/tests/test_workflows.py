import asyncio
import json
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from app.core.config import settings
from app.db import store
from app.main import app
from app.schemas import BuyerProfile, CallBrief, CombinedDraft, EmailDraft, Evidence
from app.services.analysis import analyze
from app.services.openrouter import DraftResult, OpenRouterAdapter, ProviderFailure, ProviderResult


def _isolated_client(monkeypatch):
    database = Path("data") / f"workflow-test-{uuid4().hex}.sqlite3"
    engine = create_engine(f"sqlite:///{database}")
    monkeypatch.setattr(store, "engine", engine)
    monkeypatch.setattr(settings, "openrouter_api_key", "")
    return engine


def test_lead_stage_update_history_and_deletion(monkeypatch):
    engine = _isolated_client(monkeypatch)
    with TestClient(app) as client:
        lead = client.post("/api/leads", json={"name": "Alex Rivera"}).json()
        assert lead["stage"] == "new"

        first = client.post(
            f"/api/leads/{lead['id']}/analyze",
            json={"raw_text": "Pre-approved for 3 beds under $550k, moving within 2 months."},
        ).json()
        second = client.post(
            f"/api/leads/{lead['id']}/analyze",
            json={"raw_text": "Pre-approved for 4 beds under $650k, moving within 2 months."},
        ).json()

        history = client.get(f"/api/leads/{lead['id']}/analyses")
        assert history.status_code == 200
        assert [item["id"] for item in history.json()] == [second["id"], first["id"]]

        patched = client.patch(f"/api/leads/{lead['id']}", json={"stage": "contacted", "name": "Alex R."})
        assert patched.status_code == 200
        assert patched.json()["stage"] == "contacted"
        assert patched.json()["name"] == "Alex R."

        assert client.patch(f"/api/leads/{lead['id']}", json={"name": "   "}).status_code == 422

        deleted = client.delete(f"/api/leads/{lead['id']}")
        assert deleted.status_code == 204
        assert client.get(f"/api/leads/{lead['id']}").status_code == 404
        assert client.get(f"/api/analyses/{first['id']}").status_code == 404
        assert client.delete(f"/api/leads/{lead['id']}").status_code == 404
    engine.dispose()


def test_analysis_edits_stale_recompute_and_approval(monkeypatch):
    engine = _isolated_client(monkeypatch)
    with TestClient(app) as client:
        lead = client.post("/api/leads", json={"name": "Jordan Lee"}).json()
        created = client.post(
            f"/api/leads/{lead['id']}/analyze",
            json={"raw_text": "Pre-approved for 3 beds under $500k, moving within 3 months."},
        ).json()
        assert created["review_status"] == "draft"
        assert created["stale_sections"] == []
        assert created["raw_text"] == "Pre-approved for 3 beds under $500k, moving within 3 months."
        assert created["source_type"] == "chat"

        # Edit email & approve
        edited_email = {**created["email"], "subject": "Custom subject"}
        approved = client.patch(
            f"/api/analyses/{created['id']}",
            json={"email": edited_email, "review_status": "approved"},
        )
        assert approved.status_code == 200
        assert approved.json()["email"]["subject"] == "Custom subject"
        assert approved.json()["review_status"] == "approved"

        # Edit profile without recompute -> marks dependent sections stale and resets approval
        edited_profile = {**created["profile"], "budget_max": 700000}
        stale_res = client.patch(
            f"/api/analyses/{created['id']}",
            json={"profile": edited_profile, "recompute": False},
        )
        assert stale_res.status_code == 200
        assert set(stale_res.json()["stale_sections"]) == {"score", "matches", "email", "brief"}
        assert stale_res.json()["review_status"] == "draft"

        # Recompute clears stale_sections and updates matches/score
        recomputed = client.patch(
            f"/api/analyses/{created['id']}",
            json={"profile": edited_profile, "recompute": True},
        )
        assert recomputed.status_code == 200
        assert recomputed.json()["stale_sections"] == []
        assert recomputed.json()["profile"]["budget_max"] == 700000
    engine.dispose()


def test_openrouter_combined_drafting_and_partial_fallback(monkeypatch):
    sample_profile = BuyerProfile(
        budget_max=550000,
        bedrooms=3,
        financing_status="pre-approved",
        timeline="within 2 months",
        evidence={
            "budget_max": Evidence(value="550000", quote="under $550k"),
            "bedrooms": Evidence(value="3", quote="3 beds"),
            "financing_status": Evidence(value="pre-approved", quote="Pre-approved"),
            "timeline": Evidence(value="within 2 months", quote="within 2 months"),
        },
    )

    async def fake_extract(self, text, validator=None):
        return ProviderResult(profile=sample_profile, model="openrouter/free-model", attempts=1)

    async def fake_draft(self, profile, lead_score, town_matches):
        return DraftResult(
            draft=CombinedDraft(
                email=EmailDraft(
                    subject="AI Personalized Subject",
                    body="AI Personalized Body",
                    short_body="AI Short Body",
                    cta="Book tour",
                ),
                brief=CallBrief(
                    summary="AI Summary",
                    opener="AI Opener",
                    questions=["Q1?"],
                    gaps=[],
                    objections=[],
                    next_best_action="Call today",
                ),
            ),
            model="openrouter/free-model",
            attempts=1,
        )

    monkeypatch.setattr(settings, "openrouter_api_key", "test-key")
    monkeypatch.setattr(OpenRouterAdapter, "extract_profile", fake_extract)
    monkeypatch.setattr(OpenRouterAdapter, "draft_communications", fake_draft)

    ok_result = asyncio.run(
        analyze("Pre-approved for 3 beds under $550k, moving within 2 months.", "Buyer", "chat", "openrouter/free")
    )
    assert ok_result.status == "complete"
    assert ok_result.draft_source == "openrouter"
    assert ok_result.email.subject == "AI Personalized Subject"
    assert ok_result.errors == []

    async def failing_draft(self, profile, lead_score, town_matches):
        raise ProviderFailure("timeout", "OpenRouter timed out during drafting.", True, 3)

    monkeypatch.setattr(OpenRouterAdapter, "draft_communications", failing_draft)
    fallback_result = asyncio.run(
        analyze("Pre-approved for 3 beds under $550k, moving within 2 months.", "Buyer", "chat", "openrouter/free")
    )
    assert fallback_result.status == "complete"
    assert fallback_result.draft_source == "template"
    assert fallback_result.score is not None
    assert fallback_result.errors[0].section == "drafting"
    assert fallback_result.errors[0].category == "timeout"

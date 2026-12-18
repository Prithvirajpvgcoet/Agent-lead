from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: str
    quote: str = ""


class BuyerProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    budget_min: int | None = None
    budget_max: int | None = None
    bedrooms: int | None = None
    bathrooms: float | None = None
    property_type: str | None = None
    timeline: str | None = None
    financing_status: str | None = None
    must_haves: list[str] = Field(default_factory=list)
    nice_to_haves: list[str] = Field(default_factory=list)
    deal_breakers: list[str] = Field(default_factory=list)
    commute: str | None = None
    motivation: str | None = None
    evidence: dict[str, Evidence] = Field(default_factory=dict)


class ScoreDimension(BaseModel):
    score: int
    max_score: int
    reason: str


class LeadScore(BaseModel):
    score: int
    tier: Literal["Hot", "Warm", "Nurture", "Cold"]
    dimensions: dict[str, ScoreDimension]
    reasons: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)


class TownMatch(BaseModel):
    name: str
    region: str
    score: int
    explanation: str
    facts: list[str] = Field(default_factory=list)


class ExcludedTown(BaseModel):
    name: str
    region: str
    reason: str
    observed_value: float | None = None
    zillow_as_of: str | None = None


class EmailDraft(BaseModel):
    subject: str
    body: str
    short_body: str
    cta: str


class CallBrief(BaseModel):
    summary: str
    opener: str
    questions: list[str]
    gaps: list[str]
    objections: list[str]
    next_best_action: str


class CombinedDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailDraft
    brief: CallBrief


class AnalysisError(BaseModel):
    section: Literal["extraction", "drafting"] = "extraction"
    category: Literal[
        "authentication",
        "rate_limited",
        "timeout",
        "network",
        "provider_unavailable",
        "invalid_response",
        "configuration",
    ]
    message: str
    retryable: bool
    attempts: int = Field(ge=1)
    status_code: int | None = None


class AnalyzeRequest(BaseModel):
    name: str = "New buyer"
    source_type: Literal["chat", "call_notes", "email", "intake_form"] = "chat"
    raw_text: str = Field(min_length=10, max_length=30000)


class Analysis(BaseModel):
    id: int
    lead_id: int
    raw_text: str = ""
    source_type: str = "chat"
    profile: BuyerProfile
    score: LeadScore | None = None
    matches: list[TownMatch] = Field(default_factory=list)
    excluded_matches: list[ExcludedTown] = Field(default_factory=list)
    email: EmailDraft | None = None
    brief: CallBrief | None = None
    status: Literal["queued", "running", "complete", "failed", "needs_more_info"]
    model: str
    provider: Literal["openrouter", "deterministic-demo"] = "deterministic-demo"
    prompt_version: str = "v1"
    latency_ms: int = 0
    total_tokens: int = 0
    draft_source: Literal["openrouter", "template"] = "template"
    review_status: Literal["draft", "reviewed", "approved"] = "draft"
    stale_sections: list[str] = Field(default_factory=list)
    errors: list[AnalysisError] = Field(default_factory=list)
    evidence_warnings: list[str] = Field(default_factory=list)
    guardrail_warnings: list[str] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list)
    clarifying_questions: list[str] = Field(default_factory=list)


class EditRecord(BaseModel):
    id: int
    analysis_id: int
    section: str
    before_json: str
    after_json: str
    created_at: str


class RunRecord(BaseModel):
    id: int
    analysis_id: int
    node: str
    model: str
    status: str
    latency_ms: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    error: str | None = None
    created_at: str


class Lead(BaseModel):
    id: int
    name: str
    stage: str
    score: int | None = None
    tier: str | None = None
    top_town: str | None = None
    created_at: str


class LeadUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    stage: Literal["new", "contacted", "qualified", "touring", "archived"] | None = None


class AnalysisUpdate(BaseModel):
    profile: BuyerProfile | None = None
    email: EmailDraft | None = None
    brief: CallBrief | None = None
    review_status: Literal["draft", "reviewed", "approved"] | None = None
    recompute: bool = False

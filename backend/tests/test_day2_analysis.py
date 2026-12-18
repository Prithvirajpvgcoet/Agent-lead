import asyncio
import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from uuid import uuid4
from pathlib import Path

from app.core.config import settings
from app.db import store
from app.main import app
from app.schemas import BuyerProfile, Evidence
from app.services.analysis import (
    EvidenceValidationError,
    analyze,
    fallback_profile,
    score,
    validate_profile_evidence,
)
from app.services.openrouter import OpenRouterAdapter, ProviderFailure


def test_negated_requirements_are_not_positive_signals():
    text = "We are not pre-approved and do not want a garage. Budget is under $500k."
    profile = fallback_profile(text)

    assert profile.financing_status == "not pre-approved"
    assert "garage" not in profile.must_haves
    assert "garage" in profile.deal_breakers
    assert score(profile).dimensions["financial_readiness"].score == 12

    mixed = fallback_profile("We do not want a yard, but a garage is essential. Budget under $500k.")
    assert "yard" in mixed.deal_breakers
    assert "garage" in mixed.must_haves


def test_vague_input_needs_more_info_without_fabricated_outputs(monkeypatch):
    monkeypatch.setattr(settings, "openrouter_api_key", "")
    result = asyncio.run(analyze("Just browsing for now", "Browser", "chat", settings.llm_model))

    assert result.status == "needs_more_info"
    assert result.score is None
    assert result.matches == []
    assert result.email is None and result.brief is None
    assert result.clarifying_questions


def test_evidence_must_be_present_in_source_and_support_the_value():
    profile = BuyerProfile(
        bedrooms=4,
        evidence={"bedrooms": Evidence(value="4", quote="We need 4 beds")},
    )
    with pytest.raises(EvidenceValidationError, match="not present"):
        validate_profile_evidence(profile, "We need 3 beds")

    negated = BuyerProfile(
        must_haves=["garage"],
        evidence={"must_haves:garage": Evidence(value="garage", quote="We do not want a garage")},
    )
    with pytest.raises(EvidenceValidationError, match="negated"):
        validate_profile_evidence(negated, "We do not want a garage")


def test_adapter_retries_invalid_schema_then_records_actual_model(monkeypatch):
    calls = 0

    async def fake_request(self, body):
        nonlocal calls
        calls += 1
        if calls == 1:
            return {"model": "bad-model", "choices": [{"message": {"content": '{"unsupported":"claim"}'}}]}
        content = json.dumps(
            {
                "budget_max": 500000,
                "bedrooms": 3,
                "evidence": {
                    "budget_max": {"value": "500000", "quote": "under $500k"},
                    "bedrooms": {"value": "3", "quote": "3 beds"},
                },
            }
        )
        return {"model": "openrouter/selected-free-model", "choices": [{"message": {"content": content}}]}

    monkeypatch.setattr(settings, "openrouter_api_key", "test-key")
    monkeypatch.setattr(settings, "llm_max_retries", 2)
    monkeypatch.setattr(settings, "llm_retry_backoff_seconds", 0)
    monkeypatch.setattr(OpenRouterAdapter, "_request_once", fake_request)

    result = asyncio.run(OpenRouterAdapter().extract_profile("3 beds under $500k"))
    assert calls == 2
    assert result.attempts == 2
    assert result.model == "openrouter/selected-free-model"


def test_adapter_stops_at_retry_bound(monkeypatch):
    calls = 0

    async def always_invalid(self, body):
        nonlocal calls
        calls += 1
        return {"choices": [{"message": {"content": "not-json"}}]}

    monkeypatch.setattr(settings, "openrouter_api_key", "test-key")
    monkeypatch.setattr(settings, "llm_max_retries", 2)
    monkeypatch.setattr(settings, "llm_retry_backoff_seconds", 0)
    monkeypatch.setattr(OpenRouterAdapter, "_request_once", always_invalid)

    with pytest.raises(ProviderFailure) as caught:
        asyncio.run(OpenRouterAdapter().extract_profile("3 beds under $500k"))
    assert calls == 3
    assert caught.value.category == "invalid_response"
    assert caught.value.attempts == 3


def test_provider_failure_is_returned_as_typed_failed_analysis(monkeypatch):
    async def fail(self, text, validator=None):
        raise ProviderFailure("rate_limited", "OpenRouter rate-limited the extraction request.", True, 3, 429)

    monkeypatch.setattr(settings, "openrouter_api_key", "test-key")
    monkeypatch.setattr(OpenRouterAdapter, "extract_profile", fail)
    result = asyncio.run(analyze("Looking for 3 beds under $500k", "Buyer", "chat", "openrouter/free"))

    assert result.status == "failed"
    assert result.provider == "openrouter"
    assert result.score is None
    assert result.errors[0].category == "rate_limited"
    assert result.errors[0].retryable is True
    assert result.errors[0].attempts == 3
    assert result.errors[0].status_code == 429


def test_provider_failure_is_persisted_and_retrievable(monkeypatch):
    async def fail(self, text, validator=None):
        raise ProviderFailure("provider_unavailable", "OpenRouter is temporarily unavailable.", True, 3, 503)

    database = Path("data") / f"day2-test-{uuid4().hex}.sqlite3"
    engine = create_engine(f"sqlite:///{database}")
    monkeypatch.setattr(store, "engine", engine)
    monkeypatch.setattr(settings, "openrouter_api_key", "test-key")
    monkeypatch.setattr(OpenRouterAdapter, "extract_profile", fail)

    with TestClient(app) as client:
        lead = client.post("/api/leads", json={"name": "Provider failure"}).json()
        response = client.post(
            f"/api/leads/{lead['id']}/analyze",
            json={"raw_text": "Looking for 3 beds under $500k"},
        )
        assert response.status_code == 200
        failed = response.json()
        assert failed["status"] == "failed"
        assert failed["score"] is None
        assert failed["errors"][0]["category"] == "provider_unavailable"
        assert client.get(f"/api/analyses/{failed['id']}").json() == failed
        assert client.get(f"/api/leads/{lead['id']}").json()["score"] is None

    engine.dispose()

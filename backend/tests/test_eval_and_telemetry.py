import asyncio
import json
import sys
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from app.core.config import settings
from app.db import store
from app.main import app
from app.services.openrouter import OpenRouterAdapter, ProviderFailure

SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from eval_harness import GOLDEN_CASES, evaluate_cases


def test_golden_set_evaluation_harness_passes_all_cases():
    assert len(GOLDEN_CASES) >= 20
    summary = asyncio.run(evaluate_cases(use_live=False))
    assert summary["failed"] == 0, summary["results"]
    assert summary["passed"] == len(GOLDEN_CASES)


def test_openrouter_fallback_model_and_token_telemetry(monkeypatch):
    seen_models: list[str] = []

    async def fake_request(self, body):
        seen_models.append(body["model"])
        if body["model"] == "primary/free":
            raise _http_error(429)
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
        return {
            "model": "fallback/free",
            "usage": {"prompt_tokens": 120, "completion_tokens": 45},
            "choices": [{"message": {"content": content}}],
        }

    monkeypatch.setattr(settings, "openrouter_api_key", "test-key")
    monkeypatch.setattr(settings, "llm_max_retries", 0)
    monkeypatch.setattr(settings, "llm_retry_backoff_seconds", 0)
    monkeypatch.setattr(settings, "llm_fallback_models", "fallback/free")
    monkeypatch.setattr(OpenRouterAdapter, "_request_once", fake_request)

    result = asyncio.run(OpenRouterAdapter("primary/free").extract_profile("3 beds under $500k"))
    assert seen_models == ["primary/free", "fallback/free"]
    assert result.model == "fallback/free"
    assert result.prompt_tokens == 120
    assert result.completion_tokens == 45


def test_non_retryable_auth_error_does_not_try_fallback(monkeypatch):
    seen_models: list[str] = []

    async def fake_request(self, body):
        seen_models.append(body["model"])
        raise _http_error(401)

    monkeypatch.setattr(settings, "openrouter_api_key", "bad-key")
    monkeypatch.setattr(settings, "llm_fallback_models", "fallback/free")
    monkeypatch.setattr(OpenRouterAdapter, "_request_once", fake_request)

    with pytest.raises(ProviderFailure) as caught:
        asyncio.run(OpenRouterAdapter("primary/free").extract_profile("3 beds under $500k"))
    assert caught.value.category == "authentication"
    assert seen_models == ["primary/free"]


def test_runs_telemetry_persisted_and_retrievable(monkeypatch):
    database = Path("data") / f"telemetry-test-{uuid4().hex}.sqlite3"
    engine = create_engine(f"sqlite:///{database}")
    monkeypatch.setattr(store, "engine", engine)
    monkeypatch.setattr(settings, "openrouter_api_key", "")

    with TestClient(app) as client:
        lead = client.post("/api/leads", json={"name": "Telemetry Buyer"}).json()
        analysis = client.post(
            f"/api/leads/{lead['id']}/analyze",
            json={"raw_text": "Pre-approved for 3 beds under $550k, moving within 2 months."},
        ).json()
        assert analysis["prompt_version"] == "v1"

        runs_res = client.get(f"/api/analyses/{analysis['id']}/runs")
        assert runs_res.status_code == 200
        runs_list = runs_res.json()
        assert len(runs_list) == 1
        assert runs_list[0]["node"] == "analyze"
        assert runs_list[0]["status"] == "complete"
        assert runs_list[0]["latency_ms"] >= 0
    engine.dispose()


def _http_error(status_code: int):
    import httpx

    request = httpx.Request("POST", "https://openrouter.ai/api/v1/chat/completions")
    response = httpx.Response(status_code, request=request)
    return httpx.HTTPStatusError(f"HTTP {status_code}", request=request, response=response)

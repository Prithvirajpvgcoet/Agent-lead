import json
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from app.core.config import settings
from app.core.ratelimit import analyze_rate_limiter
from app.db import store
from app.main import app
from app.schemas import Analysis, BuyerProfile


def _isolated_engine(monkeypatch):
    database = Path("data") / f"runner-test-{uuid4().hex}.sqlite3"
    engine = create_engine(f"sqlite:///{database}")
    monkeypatch.setattr(store, "engine", engine)
    monkeypatch.setattr(settings, "openrouter_api_key", "")
    analyze_rate_limiter.reset()
    return engine


def test_async_analyze_and_sse_stream(monkeypatch):
    engine = _isolated_engine(monkeypatch)
    with TestClient(app) as client:
        lead = client.post("/api/leads", json={"name": "SSE Buyer"}).json()
        accepted = client.post(
            f"/api/leads/{lead['id']}/analyze/async",
            json={"raw_text": "Pre-approved for 3 beds under $550k, moving within 2 months."},
        )
        assert accepted.status_code == 202
        queued = accepted.json()
        assert queued["status"] == "queued"

        events = []
        with client.stream("GET", f"/api/analyses/{queued['id']}/stream") as response:
            assert response.status_code == 200
            for line in response.iter_lines():
                if line.startswith("data: "):
                    events.append(json.loads(line[6:]))

        assert events
        assert events[-1]["event"] == "analysis_completed"
        assert events[-1]["status"] == "complete"
        assert [e["sequence"] for e in events] == list(range(1, len(events) + 1))

        final = client.get(f"/api/analyses/{queued['id']}").json()
        assert final["status"] == "complete"
        assert final["score"]["score"] > 0
    engine.dispose()


def test_interrupted_running_analyses_are_marked_failed_on_startup(monkeypatch):
    engine = _isolated_engine(monkeypatch)
    with TestClient(app) as client:
        lead = client.post("/api/leads", json={"name": "Restart Buyer"}).json()
        saved = store.save_analysis(
            lead["id"],
            Analysis(
                id=0,
                lead_id=lead["id"],
                profile=BuyerProfile(),
                status="running",
                model="deterministic-demo",
            ),
        )
        assert saved.status == "running"

    # Simulate app restart via TestClient lifespan startup
    with TestClient(app) as client:
        recovered = client.get(f"/api/analyses/{saved.id}").json()
        assert recovered["status"] == "failed"
        assert recovered["errors"][0]["retryable"] is True
        assert "restart" in recovered["errors"][0]["message"].lower()
    engine.dispose()


def test_analyze_rate_limiter_returns_429(monkeypatch):
    engine = _isolated_engine(monkeypatch)
    monkeypatch.setattr(settings, "rate_limit_analyze_requests", 2)
    monkeypatch.setattr(settings, "rate_limit_window_seconds", 60)

    with TestClient(app) as client:
        lead = client.post("/api/leads", json={"name": "Rate Limit Buyer"}).json()
        payload = {"raw_text": "Pre-approved for 3 beds under $500k, moving within 2 months."}
        assert client.post(f"/api/leads/{lead['id']}/analyze", json=payload).status_code == 200
        assert client.post(f"/api/leads/{lead['id']}/analyze", json=payload).status_code == 200
        limited = client.post(f"/api/leads/{lead['id']}/analyze", json=payload)
        assert limited.status_code == 429
        assert "Retry-After" in limited.headers
    analyze_rate_limiter.reset()
    engine.dispose()

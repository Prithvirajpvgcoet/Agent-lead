from pathlib import Path
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from app import main as main_module
from app.core.config import settings
from app.db import store
from app.main import app


def _isolated_engine(monkeypatch):
    database = Path("data") / f"ops-test-{uuid4().hex}.sqlite3"
    engine = create_engine(f"sqlite:///{database}")
    monkeypatch.setattr(store, "engine", engine)
    monkeypatch.setattr(settings, "openrouter_api_key", "")
    monkeypatch.setattr(settings, "crm_webhook_url", "")
    return engine


def test_correlation_id_and_readiness_probe(monkeypatch):
    engine = _isolated_engine(monkeypatch)
    with TestClient(app) as client:
        ready = client.get("/api/health/ready", headers={"X-Request-ID": "req-123"})
        assert ready.status_code == 200
        assert ready.headers["X-Request-ID"] == "req-123"
        assert ready.json()["status"] == "ready"
        assert ready.json()["checks"]["database"] == "ok"
        assert ready.json()["checks"]["towns"] == 15

        generated = client.get("/api/health")
        assert generated.status_code == 200
        assert generated.headers.get("X-Request-ID")

        monkeypatch.setattr(main_module, "check_db", lambda: (_ for _ in ()).throw(RuntimeError("db down")))
        unready = client.get("/api/health/ready")
        assert unready.status_code == 503
        assert unready.json()["status"] == "unready"
    engine.dispose()


def test_crm_export_preview_and_webhook_delivery(monkeypatch):
    engine = _isolated_engine(monkeypatch)
    with TestClient(app) as client:
        lead = client.post("/api/leads", json={"name": "CRM Buyer"}).json()
        analyzed = client.post(
            f"/api/leads/{lead['id']}/analyze",
            json={"raw_text": "Pre-approved for 3 beds under $550k, moving within 2 months."},
        ).json()

        preview = client.post(f"/api/leads/{lead['id']}/export-crm?analysis_id={analyzed['id']}")
        assert preview.status_code == 200
        assert preview.json()["delivered"] is False
        assert preview.json()["mode"] == "preview"
        assert preview.json()["payload"]["lead"]["name"] == "CRM Buyer"
        assert preview.json()["payload"]["analysis"]["id"] == analyzed["id"]

        captured = {}

        class FakeAsyncClient:
            def __init__(self, timeout):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

            async def post(self, url, json):
                captured["url"] = url
                captured["json"] = json
                req = httpx.Request("POST", url)
                return httpx.Response(202, request=req)

        monkeypatch.setattr(settings, "crm_webhook_url", "https://crm.example.test/webhook")
        monkeypatch.setattr(httpx, "AsyncClient", FakeAsyncClient)

        delivered = client.post(f"/api/leads/{lead['id']}/export-crm")
        assert delivered.status_code == 200
        assert delivered.json()["delivered"] is True
        assert delivered.json()["mode"] == "webhook"
        assert delivered.json()["status_code"] == 202
        assert captured["url"] == "https://crm.example.test/webhook"
        assert captured["json"]["event"] == "lead.exported"
    engine.dispose()

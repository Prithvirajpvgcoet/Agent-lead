from sqlalchemy import create_engine
from fastapi.testclient import TestClient
from app.db import store
from app.main import app
from app.core.config import settings
from pathlib import Path
from uuid import uuid4

def test_identity_migrations_and_restart(monkeypatch):
    database = Path('data') / f'day1-test-{uuid4().hex}.sqlite3'
    engine = create_engine(f"sqlite:///{database}")
    monkeypatch.setattr(store, 'engine', engine)
    monkeypatch.setattr(settings, 'openrouter_api_key', '')
    with TestClient(app) as client:
        lead = client.post('/api/leads', json={'name': 'Test buyer'}).json()
        request = {'raw_text': 'Looking for 3 beds under $500k'}
        first = client.post(f"/api/leads/{lead['id']}/analyze", json=request)
        second = client.post(f"/api/leads/{lead['id']}/analyze", json=request)
        assert first.status_code == second.status_code == 200
        assert first.json()['id'] != second.json()['id']
        assert second.json()['lead_id'] == lead['id']
        assert len(client.get('/api/leads').json()) == 1
        assert client.post('/api/leads/9999/analyze', json=request).status_code == 404
    engine.dispose()
    with TestClient(app) as client:
        assert client.get(f"/api/leads/{lead['id']}").status_code == 200
        assert client.get(f"/api/analyses/{first.json()['id']}").json() == first.json()

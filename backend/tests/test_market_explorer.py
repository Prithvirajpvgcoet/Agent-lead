from datetime import date, timedelta
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from app.core.config import settings
from app.db import store
from app.main import app
from app.schemas import BuyerProfile
from app.services.towns import load_towns, match_towns_detailed, staleness_warnings


def test_excluded_towns_explain_missing_and_over_budget():
    matches, notes, excluded = match_towns_detailed(BuyerProfile(budget_max=450000, property_type="single-family"))
    assert len(matches) <= 3
    by_name = {item.name: item for item in excluded}
    assert "Bee Cave" in by_name
    assert "Missing" in by_name["Bee Cave"].reason
    over_budget = [item for item in excluded if item.observed_value is not None]
    assert over_budget
    assert all(item.observed_value > 450000 for item in over_budget)
    assert all("exceeds" in item.reason for item in over_budget)


def test_staleness_warnings_detect_old_observation_dates():
    towns = load_towns()
    old_date = date.today() - timedelta(days=120)
    stale_town = towns[0].model_copy(update={"zillow_as_of": old_date})
    warnings = staleness_warnings([stale_town], max_age_days=90)
    assert len(warnings) == 1
    assert str(old_date) in warnings[0]


def test_towns_region_filter_and_analysis_excluded_matches(monkeypatch):
    database = Path("data") / f"market-test-{uuid4().hex}.sqlite3"
    engine = create_engine(f"sqlite:///{database}")
    monkeypatch.setattr(store, "engine", engine)
    monkeypatch.setattr(settings, "openrouter_api_key", "")

    with TestClient(app) as client:
        all_towns = client.get("/api/towns").json()
        assert len(all_towns) == 15
        region = all_towns[0]["region"]
        filtered = client.get(f"/api/towns?region={region}").json()
        assert len(filtered) == 15
        assert client.get("/api/towns?region=Nonexistent").json() == []

        lead = client.post("/api/leads", json={"name": "Market Buyer"}).json()
        analyzed = client.post(
            f"/api/leads/{lead['id']}/analyze",
            json={"raw_text": "Pre-approved for 3 beds single-family under $450k, moving within 2 months."},
        ).json()
        assert analyzed["status"] == "complete"
        assert len(analyzed["excluded_matches"]) > 0
        assert any(item["name"] == "Bee Cave" for item in analyzed["excluded_matches"])
    engine.dispose()

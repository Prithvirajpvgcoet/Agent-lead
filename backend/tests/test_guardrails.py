from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from app.core.config import settings
from app.db import store
from app.main import app
from app.schemas import CallBrief, EmailDraft, TownMatch
from app.services.guardrails import (
    check_fair_housing,
    inspect_analysis_guardrails,
    redact_pii,
    safe_log_preview,
    sanitize_untrusted_input,
)


def test_pii_redaction_and_safe_preview():
    raw = "Call Jane at (512) 555-0199 or jane.doe@example.com; SSN 123-45-6789."
    redacted = redact_pii(raw)
    assert "[REDACTED_PHONE]" in redacted
    assert "[REDACTED_EMAIL]" in redacted
    assert "[REDACTED_SSN]" in redacted
    assert "555-0199" not in redacted
    assert "jane.doe@example.com" not in redacted
    assert "123-45-6789" not in redacted

    preview = safe_log_preview(raw, max_len=40)
    assert len(preview) <= 40


def test_fair_housing_guardrail_checks():
    assert check_fair_housing("Observed typical single-family value is $450,000.", "match") == []

    warnings = inspect_analysis_guardrails(
        EmailDraft(
            subject="Great family-friendly neighborhood",
            body="This is a safe neighborhood with good schools.",
            short_body="Check out this area.",
            cta="Call me",
        ),
        CallBrief(
            summary="Summary",
            opener="Opener",
            questions=[],
            gaps=[],
            objections=[],
            next_best_action="Follow up",
        ),
        [TownMatch(name="Cedar Park", region="Austin", score=80, explanation="Clean explanation", facts=[])],
    )
    assert len(warnings) == 3
    assert any("family-friendly" in w for w in warnings)
    assert any("safe neighborhood" in w for w in warnings)
    assert any("good schools" in w for w in warnings)


def test_sanitize_untrusted_input_strips_control_chars():
    assert sanitize_untrusted_input("Hello\x00\x07\nWorld") == "Hello\nWorld"


def test_edit_audit_trail_and_guardrail_warnings_on_patch(monkeypatch):
    database = Path("data") / f"guardrail-test-{uuid4().hex}.sqlite3"
    engine = create_engine(f"sqlite:///{database}")
    monkeypatch.setattr(store, "engine", engine)
    monkeypatch.setattr(settings, "openrouter_api_key", "")

    with TestClient(app) as client:
        lead = client.post("/api/leads", json={"name": "Audit Buyer"}).json()
        created = client.post(
            f"/api/leads/{lead['id']}/analyze",
            json={"raw_text": "Pre-approved for 3 beds under $500k, moving within 2 months."},
        ).json()
        assert created["guardrail_warnings"] == []
        assert client.get(f"/api/analyses/{created['id']}/edits").json() == []

        unsafe_email = {**created["email"], "body": "This is a family-friendly area with low crime."}
        patched = client.patch(
            f"/api/analyses/{created['id']}",
            json={"email": unsafe_email, "review_status": "approved"},
        )
        assert patched.status_code == 200
        body = patched.json()
        assert len(body["guardrail_warnings"]) == 2

        edits_res = client.get(f"/api/analyses/{created['id']}/edits")
        assert edits_res.status_code == 200
        sections = [item["section"] for item in edits_res.json()]
        assert "email" in sections
        assert "review_status" in sections

        # Cascading delete removes lead, analyses, and edits cleanly
        assert client.delete(f"/api/leads/{lead['id']}").status_code == 204
        assert client.get(f"/api/analyses/{created['id']}/edits").status_code == 404
    engine.dispose()

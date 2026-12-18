import httpx

from app.core.config import settings
from app.schemas import Analysis, Lead


def build_crm_payload(lead: Lead, analysis: Analysis | None) -> dict:
    return {
        "event": "lead.exported",
        "lead": {
            "id": lead.id,
            "name": lead.name,
            "stage": lead.stage,
            "score": lead.score,
            "tier": lead.tier,
            "top_town": lead.top_town,
            "created_at": lead.created_at,
        },
        "analysis": {
            "id": analysis.id,
            "status": analysis.status,
            "review_status": analysis.review_status,
            "profile": analysis.profile.model_dump(mode="json", exclude={"evidence"}),
            "matches": [m.model_dump(mode="json") for m in analysis.matches],
            "email_subject": analysis.email.subject if analysis.email else None,
            "next_best_action": analysis.brief.next_best_action if analysis.brief else None,
        }
        if analysis
        else None,
    }


async def export_lead_to_crm(lead: Lead, analysis: Analysis | None) -> dict:
    payload = build_crm_payload(lead, analysis)
    webhook_url = settings.crm_webhook_url.strip()
    if not webhook_url:
        return {"delivered": False, "mode": "preview", "payload": payload}

    async with httpx.AsyncClient(timeout=10) as client:
        response = await client.post(webhook_url, json=payload)
    response.raise_for_status()
    return {
        "delivered": True,
        "mode": "webhook",
        "status_code": response.status_code,
        "payload": payload,
    }

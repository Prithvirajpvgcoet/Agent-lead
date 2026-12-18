import asyncio
import json
import time
from collections.abc import Callable
from dataclasses import dataclass

import httpx
from pydantic import ValidationError

from app.core.config import settings
from app.prompts.v1 import DRAFTING_SYSTEM_PROMPT, EXTRACTION_SYSTEM_PROMPT
from app.schemas import BuyerProfile, CombinedDraft, LeadScore, TownMatch
from app.services.guardrails import sanitize_untrusted_input


@dataclass
class ProviderFailure(Exception):
    category: str
    message: str
    retryable: bool
    attempts: int
    status_code: int | None = None

    def __str__(self) -> str:
        return self.message


@dataclass
class ProviderResult:
    profile: BuyerProfile
    model: str
    attempts: int
    latency_ms: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0


@dataclass
class DraftResult:
    draft: CombinedDraft
    model: str
    attempts: int
    latency_ms: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0


class OpenRouterAdapter:
    """Typed OpenRouter adapter with bounded retries and safe errors."""

    def __init__(self, model: str | None = None):
        self.model = model or settings.llm_model

    def _body(self, text: str, repair: str | None = None) -> dict:
        messages = [
            {"role": "system", "content": EXTRACTION_SYSTEM_PROMPT},
            {"role": "user", "content": f"<buyer_text>\n{sanitize_untrusted_input(text)}\n</buyer_text>"},
        ]
        if repair:
            messages.append(
                {
                    "role": "system",
                    "content": f"The previous output was invalid. Correct it and return only valid JSON. Problem: {repair[:500]}",
                }
            )
        return {
            "model": self.model,
            "messages": messages,
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": "buyer_profile",
                    "strict": True,
                    "schema": BuyerProfile.model_json_schema(),
                },
            },
        }

    async def _request_once(self, body: dict) -> dict:
        headers = {
            "Authorization": f"Bearer {settings.openrouter_api_key}",
            "Content-Type": "application/json",
        }
        async with httpx.AsyncClient(timeout=settings.llm_timeout_seconds) as client:
            response = await client.post(
                f"{settings.openrouter_base_url}/chat/completions",
                headers=headers,
                json=body,
            )
        response.raise_for_status()
        return response.json()

    @staticmethod
    def _http_failure(exc: httpx.HTTPStatusError, attempts: int) -> ProviderFailure:
        status = exc.response.status_code
        if status in (401, 403):
            return ProviderFailure("authentication", "OpenRouter rejected the configured API key.", False, attempts, status)
        if status == 429:
            return ProviderFailure("rate_limited", "OpenRouter rate-limited the extraction request.", True, attempts, status)
        if status >= 500:
            return ProviderFailure("provider_unavailable", "OpenRouter is temporarily unavailable.", True, attempts, status)
        return ProviderFailure("invalid_response", f"OpenRouter rejected the extraction request (HTTP {status}).", False, attempts, status)

    def _candidate_models(self) -> list[str]:
        fallbacks = [m.strip() for m in settings.llm_fallback_models.split(",") if m.strip()]
        seen: list[str] = []
        for candidate in [self.model, *fallbacks]:
            if candidate not in seen:
                seen.append(candidate)
        return seen

    async def _run_structured(
        self,
        body_factory: Callable[[str | None], dict],
        parse_content: Callable[[dict], object],
        failure_label: str,
    ) -> tuple[object, str, int, int, int, int]:
        if not settings.openrouter_api_key:
            raise ProviderFailure("configuration", "OPENROUTER_API_KEY is not configured.", False, 1)

        maximum_attempts = max(1, settings.llm_max_retries + 1)
        last_failure: ProviderFailure | None = None
        started = time.perf_counter()

        for candidate_model in self._candidate_models():
            repair: str | None = None
            for attempt in range(1, maximum_attempts + 1):
                body = body_factory(repair)
                body["model"] = candidate_model
                try:
                    payload = await self._request_once(body)
                    content = payload["choices"][0]["message"]["content"]
                    if not isinstance(content, str):
                        raise ValueError("message content was not a JSON string")
                    parsed = parse_content(json.loads(content))
                    usage = payload.get("usage") or {}
                    latency_ms = int((time.perf_counter() - started) * 1000)
                    return (
                        parsed,
                        payload.get("model") or candidate_model,
                        attempt,
                        latency_ms,
                        int(usage.get("prompt_tokens") or 0),
                        int(usage.get("completion_tokens") or 0),
                    )
                except httpx.HTTPStatusError as exc:
                    last_failure = self._http_failure(exc, attempt)
                except httpx.TimeoutException:
                    last_failure = ProviderFailure("timeout", f"OpenRouter timed out during {failure_label}.", True, attempt)
                except httpx.RequestError:
                    last_failure = ProviderFailure("network", "OpenRouter could not be reached.", True, attempt)
                except (json.JSONDecodeError, ValidationError, KeyError, IndexError, TypeError, ValueError) as exc:
                    repair = str(exc)
                    last_failure = ProviderFailure(
                        "invalid_response",
                        f"OpenRouter returned a {failure_label} response that failed schema or evidence validation.",
                        True,
                        attempt,
                    )

                if not last_failure.retryable:
                    raise last_failure
                if attempt < maximum_attempts:
                    await asyncio.sleep(max(0, settings.llm_retry_backoff_seconds) * (2 ** (attempt - 1)))

        raise last_failure or ProviderFailure("provider_unavailable", f"OpenRouter {failure_label} failed.", True, maximum_attempts)

    async def extract_profile(
        self,
        text: str,
        validator: Callable[[BuyerProfile], BuyerProfile] | None = None,
    ) -> ProviderResult:
        def parse(data: dict) -> BuyerProfile:
            profile = BuyerProfile.model_validate(data)
            return validator(profile) if validator else profile

        profile, model, attempts, latency_ms, prompt_tokens, completion_tokens = await self._run_structured(
            lambda repair: self._body(text, repair),
            parse,
            "extraction",
        )
        return ProviderResult(
            profile=profile,
            model=model,
            attempts=attempts,
            latency_ms=latency_ms,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
        )

    def _draft_body(
        self,
        profile: BuyerProfile,
        lead_score: LeadScore,
        town_matches: list[TownMatch],
        repair: str | None = None,
    ) -> dict:
        context = {
            "profile": profile.model_dump(mode="json", exclude={"evidence"}),
            "score": {"score": lead_score.score, "tier": lead_score.tier, "risks": lead_score.risks},
            "town_matches": [m.model_dump(mode="json") for m in town_matches],
        }
        messages = [
            {"role": "system", "content": DRAFTING_SYSTEM_PROMPT},
            {"role": "user", "content": json.dumps(context)},
        ]
        if repair:
            messages.append(
                {
                    "role": "system",
                    "content": f"The previous output was invalid. Correct it and return only valid JSON. Problem: {repair[:500]}",
                }
            )
        return {
            "model": self.model,
            "messages": messages,
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": "combined_draft",
                    "strict": True,
                    "schema": CombinedDraft.model_json_schema(),
                },
            },
        }

    async def draft_communications(
        self,
        profile: BuyerProfile,
        lead_score: LeadScore,
        town_matches: list[TownMatch],
    ) -> DraftResult:
        draft, model, attempts, latency_ms, prompt_tokens, completion_tokens = await self._run_structured(
            lambda repair: self._draft_body(profile, lead_score, town_matches, repair),
            CombinedDraft.model_validate,
            "drafting",
        )
        return DraftResult(
            draft=draft,
            model=model,
            attempts=attempts,
            latency_ms=latency_ms,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
        )

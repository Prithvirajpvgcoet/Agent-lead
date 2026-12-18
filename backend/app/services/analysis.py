import re
import time
from collections.abc import Awaitable, Callable

from app.core.config import settings
from app.prompts.v1 import PROMPT_VERSION
from app.schemas import (
    Analysis,
    AnalysisError,
    BuyerProfile,
    CallBrief,
    EmailDraft,
    Evidence,
    LeadScore,
    ScoreDimension,
    TownMatch,
)
from app.services.guardrails import inspect_analysis_guardrails
from app.services.openrouter import OpenRouterAdapter, ProviderFailure


from app.services.towns import match_towns, match_towns_detailed


PROFILE_FIELDS = {
    "budget_min", "budget_max", "bedrooms", "bathrooms", "property_type", "timeline",
    "financing_status", "must_haves", "nice_to_haves", "deal_breakers", "commute", "motivation",
}
LIST_FIELDS = {"must_haves", "nice_to_haves", "deal_breakers"}
NEGATION = re.compile(r"\b(?:not|no|never|without|avoid|don['’]?t|do not|doesn['’]?t|does not)\b", re.I)


class EvidenceValidationError(ValueError):
    pass


def _money_value(raw: str) -> int:
    cleaned = raw.replace(",", "").replace(" ", "").replace("$", "").lower()
    multiplier = 1000 if cleaned.endswith("k") else 1
    return int(float(cleaned.rstrip("k")) * multiplier)


def money(text: str, pattern: str) -> int | None:
    match = re.search(pattern, text, re.I)
    return _money_value(match.group(1)) if match else None


def _sentence(text: str, start: int, end: int) -> str:
    left = max(text.rfind(".", 0, start), text.rfind("!", 0, start), text.rfind("?", 0, start)) + 1
    stops = [position for marker in ".!?" if (position := text.find(marker, end)) >= 0]
    right = min(stops) + 1 if stops else len(text)
    return text[left:right].strip()


def _negated_near(text: str, start: int) -> bool:
    context = text[max(0, start - 35):start]
    context = re.split(r"[,.;!?]|\bbut\b|\bhowever\b", context, flags=re.I)[-1]
    return bool(NEGATION.search(context))


def _evidence(value: object, quote: str) -> Evidence:
    return Evidence(value=str(value), quote=quote)


def fallback_profile(text: str) -> BuyerProfile:
    """Explicit deterministic-demo extraction; never used after a provider failure."""
    values: dict = {"evidence": {}}
    evidence: dict[str, Evidence] = values["evidence"]

    budget_match = re.search(r"(?:under|below|up to|budget(?:\s+of)?)[\s$]*([\d,.]+\s*k?)", text, re.I)
    if budget_match:
        values["budget_max"] = _money_value(budget_match.group(1))
        evidence["budget_max"] = _evidence(values["budget_max"], budget_match.group(0))

    for field, pattern, cast in (
        ("bedrooms", r"(\d+)\s*(?:bed|br|bedroom)s?", int),
        ("bathrooms", r"(\d+(?:\.5)?)\s*(?:bath|bathroom)s?", float),
    ):
        match = re.search(pattern, text, re.I)
        if match and not _negated_near(text, match.start()):
            values[field] = cast(match.group(1))
            evidence[field] = _evidence(values[field], match.group(0))

    property_match = re.search(r"\b(single[- ]family|condo|townhome|townhouse|apartment)\b", text, re.I)
    if property_match and not _negated_near(text, property_match.start()):
        raw = property_match.group(1).lower().replace(" ", "-")
        values["property_type"] = "single-family" if raw == "single-family" else raw
        evidence["property_type"] = _evidence(values["property_type"], property_match.group(0))

    timeline_match = re.search(r"\b(?:(?:moving\s+)?within|moving\s+in|in)\s+(\d+)\s+months?\b", text, re.I)
    if timeline_match:
        values["timeline"] = f"within {timeline_match.group(1)} months"
        evidence["timeline"] = _evidence(values["timeline"], timeline_match.group(0))

    finance_match = re.search(r"\bpre[- ]?approv(?:ed|al)?\b", text, re.I)
    if finance_match:
        quote = _sentence(text, finance_match.start(), finance_match.end())
        values["financing_status"] = "not pre-approved" if _negated_near(text, finance_match.start()) else "pre-approved"
        evidence["financing_status"] = _evidence(values["financing_status"], quote)
    else:
        cash_match = re.search(r"\bcash(?:\s+buyer)?\b", text, re.I)
        if cash_match and not _negated_near(text, cash_match.start()):
            values["financing_status"] = "cash"
            evidence["financing_status"] = _evidence("cash", cash_match.group(0))

    must_haves: list[str] = []
    deal_breakers: list[str] = []
    for item in ("walkable", "garage", "yard", "transit", "home office", "waterfront", "quiet"):
        for match in re.finditer(rf"\b{re.escape(item)}\b", text, re.I):
            quote = _sentence(text, match.start(), match.end())
            if _negated_near(text, match.start()):
                if item not in deal_breakers:
                    deal_breakers.append(item)
                    evidence[f"deal_breakers:{item}"] = _evidence(item, quote)
            elif item not in must_haves:
                must_haves.append(item)
                evidence[f"must_haves:{item}"] = _evidence(item, quote)
    values["must_haves"] = must_haves
    values["deal_breakers"] = deal_breakers

    relocation = re.search(r"\brelocat(?:e|ing|ion)\b", text, re.I)
    if relocation:
        values["motivation"] = "relocation"
        evidence["motivation"] = _evidence("relocation", relocation.group(0))

    return validate_profile_evidence(BuyerProfile.model_validate(values), text)


def _quote_is_supported(field: str, value: object, quote: str) -> bool:
    low = quote.casefold()
    if field in {"budget_min", "budget_max"}:
        candidates = re.findall(r"\$?[\d,.]+\s*k?", quote, re.I)
        return any(_money_value(item) == int(value) for item in candidates)
    if field in {"bedrooms", "bathrooms"}:
        number = str(value).rstrip("0").rstrip(".")
        return bool(re.search(rf"\b{re.escape(number)}\s*(?:bed|br|bedroom|bath|bathroom)", low))
    if field == "motivation" and str(value).casefold() == "relocation":
        return "relocat" in low
    normalized = str(value).casefold().replace("-", " ")
    quote_normalized = low.replace("-", " ")
    tokens = [token for token in re.findall(r"[a-z0-9]+", normalized) if token not in {"within", "months", "month"}]
    return bool(tokens) and all(token in quote_normalized for token in tokens)


def _value_is_negated(value: str, quote: str) -> bool:
    normalized = value.casefold().replace("-", " ")
    search_term = "pre" if "pre approved" in normalized else normalized
    match = re.search(rf"\b{re.escape(search_term)}", quote, re.I)
    return bool(match and _negated_near(quote, match.start()))


def validate_profile_evidence(profile: BuyerProfile, source: str) -> BuyerProfile:
    errors: list[str] = []
    source_folded = source.casefold()

    for key in profile.evidence:
        if key.split(":", 1)[0] not in PROFILE_FIELDS:
            errors.append(f"unsupported evidence key '{key}'")

    for field in PROFILE_FIELDS - LIST_FIELDS:
        value = getattr(profile, field)
        if value is None:
            continue
        item = profile.evidence.get(field)
        if not item:
            errors.append(f"{field} has no evidence")
            continue
        if not item.quote.strip() or item.quote.casefold() not in source_folded:
            errors.append(f"{field} quote is not present in the source")
        elif not _quote_is_supported(field, value, item.quote):
            errors.append(f"{field} value is not supported by its quote")
        elif str(value).casefold() in {"pre-approved", "cash"} and _value_is_negated(str(value), item.quote):
            errors.append(f"{field} evidence is negated")

    for field in LIST_FIELDS:
        for value in getattr(profile, field):
            key = f"{field}:{value}"
            item = profile.evidence.get(key)
            if not item:
                errors.append(f"{key} has no evidence")
                continue
            if not item.quote.strip() or item.quote.casefold() not in source_folded:
                errors.append(f"{key} quote is not present in the source")
            elif value.casefold() not in item.quote.casefold():
                errors.append(f"{key} value is not supported by its quote")
            elif field != "deal_breakers" and _value_is_negated(value, item.quote):
                errors.append(f"{key} evidence is negated")

    if errors:
        raise EvidenceValidationError("; ".join(errors))
    return profile


def profile_gaps(profile: BuyerProfile) -> tuple[list[str], list[str]]:
    missing = []
    questions = []
    for value, label, question in (
        (profile.budget_max, "budget ceiling", "What is the maximum budget you want to stay under?"),
        (profile.financing_status, "financing status", "Have you spoken with a lender or arranged financing yet?"),
        (profile.timeline, "target move date", "When would you ideally like to move?"),
        (profile.bedrooms, "bedroom requirement", "How many bedrooms do you need?"),
    ):
        if value is None:
            missing.append(label)
            questions.append(question)
    if not profile.must_haves:
        missing.append("non-negotiable requirements")
        questions.append("Which home or location feature is non-negotiable?")
    return missing, questions[:4]


def _useful_field_count(profile: BuyerProfile) -> int:
    scalar = sum(getattr(profile, field) is not None for field in PROFILE_FIELDS - LIST_FIELDS)
    return scalar + sum(bool(getattr(profile, field)) for field in LIST_FIELDS)


def score(profile: BuyerProfile) -> LeadScore:
    ready_financing = profile.financing_status in {"pre-approved", "cash"}
    financial = 30 if ready_financing else 12 if profile.budget_max else 5
    urgency = 22 if profile.timeline else 8
    intent = 17 if len(profile.must_haves) >= 2 else 10
    clarity = 13 if profile.bedrooms and profile.budget_max else 7
    feasibility = 8 if profile.budget_max else 4
    dims = {
        "financial_readiness": ScoreDimension(score=financial, max_score=30, reason="Financing readiness is confirmed." if ready_financing else "Financing readiness needs confirmation."),
        "timeline_urgency": ScoreDimension(score=urgency, max_score=25, reason="A purchase timeline is stated." if profile.timeline else "No move-by date was provided."),
        "intent_and_engagement": ScoreDimension(score=intent, max_score=20, reason="Specific preferences indicate active intent."),
        "clarity_of_requirements": ScoreDimension(score=clarity, max_score=15, reason="The profile has concrete requirements."),
        "fit_and_feasibility": ScoreDimension(score=feasibility, max_score=10, reason="Budget can be compared with the observed town values." if profile.budget_max else "Budget is still unknown."),
    }
    total = sum(item.score for item in dims.values())
    tier = "Hot" if total >= 80 else "Warm" if total >= 60 else "Nurture" if total >= 35 else "Cold"
    risks = []
    if not ready_financing:
        risks.append("Confirm financing readiness.")
    if not profile.timeline:
        risks.append("Confirm the target move date.")
    return LeadScore(score=total, tier=tier, dimensions=dims, reasons=[item.reason for item in dims.values()], risks=risks)


def matches(profile: BuyerProfile) -> list[TownMatch]:
    return match_towns(profile)[0]


def drafts(profile: BuyerProfile, lead_score: LeadScore, town_matches: list[TownMatch]) -> tuple[EmailDraft, CallBrief]:
    if not town_matches:
        return (
            EmailDraft(subject="Confirming your home search criteria", body="Hi there,\n\nNo town candidates could be verified against your criteria in the current dataset. Could we confirm your budget, preferred property type, and commute destination on a short call?\n\nBest,\nYour real-estate agent", short_body="Could we confirm your search criteria? No town candidates are verified yet.", cta="Confirm search criteria"),
            CallBrief(summary="No verified town candidates in the current dataset.", opener="Let us confirm your criteria before suggesting locations.", questions=["What is your budget ceiling?", "Which property type and commute destination should we check?"], gaps=lead_score.risks + ["Town fit is unverified."], objections=[], next_best_action="Confirm criteria and obtain missing market coverage."),
        )
    top = town_matches[0].name
    email = EmailDraft(subject=f"Next steps for your home search in {top}", body=f"Hi there,\n\nThanks for sharing what you are looking for. Based on your preferences, {top} looks like a useful starting point to review. I would love to confirm a few details and narrow the options together.\n\nWould you be open to a 15-minute call this week?\n\nBest,\nYour real-estate agent", short_body=f"Hi there — {top} looks like a useful starting point to review. Are you available for a 15-minute call this week?", cta="Book a 15-minute call")
    brief = CallBrief(summary=f"{lead_score.tier} lead with a score of {lead_score.score}/100. Start by validating the search criteria and timeline.", opener=f"I pulled together a few starting points, including {top}. I’d like to make sure they reflect what matters most to you.", questions=["What is your ideal move-by date?", "How firm is the budget ceiling?", "Which requirement is non-negotiable?"], gaps=lead_score.risks, objections=["The buyer may need more confidence in town fit or financing readiness."], next_best_action="Confirm timeline and financing, then schedule a focused town tour.")
    return email, brief


def _empty_analysis(
    status: str,
    model: str,
    provider: str,
    profile: BuyerProfile,
    gaps: list[str],
    questions: list[str],
    errors: list[AnalysisError] | None = None,
    raw_text: str = "",
    source_type: str = "chat",
) -> Analysis:
    return Analysis(
        id=0,
        lead_id=0,
        raw_text=raw_text,
        source_type=source_type,
        profile=profile,
        status=status,
        model=model,
        provider=provider,
        gaps=gaps,
        clarifying_questions=questions,
        errors=errors or [],
    )


async def _emit(
    on_progress: Callable[[str, str, str | None], Awaitable[None]] | None,
    event: str,
    node: str,
    status: str,
    error_category: str | None = None,
) -> None:
    if on_progress is not None:
        await on_progress(event, node, status, error_category)


async def analyze(
    text: str,
    name: str,
    source_type: str,
    model: str,
    on_progress: Callable[[str, str, str, str | None], Awaitable[None]] | None = None,
) -> Analysis:
    total_tokens = 0
    started = time.perf_counter()

    await _emit(on_progress, "node_started", "ingest", "running")
    await _emit(on_progress, "node_completed", "ingest", "complete")

    await _emit(on_progress, "node_started", "extract_preferences", "running")
    if settings.openrouter_api_key:
        try:
            result = await OpenRouterAdapter(model).extract_profile(text, lambda profile: validate_profile_evidence(profile, text))
            profile = result.profile
            actual_model = result.model
            provider = "openrouter"
            total_tokens += result.prompt_tokens + result.completion_tokens
            await _emit(on_progress, "node_completed", "extract_preferences", "complete")
        except ProviderFailure as exc:
            await _emit(on_progress, "node_failed", "extract_preferences", "failed", exc.category)
            error = AnalysisError(section="extraction", category=exc.category, message=exc.message, retryable=exc.retryable, attempts=exc.attempts, status_code=exc.status_code)
            gaps, questions = profile_gaps(BuyerProfile())
            failed = _empty_analysis("failed", model, "openrouter", BuyerProfile(), gaps, questions, [error], raw_text=text, source_type=source_type)
            return failed.model_copy(update={"prompt_version": PROMPT_VERSION, "latency_ms": int((time.perf_counter() - started) * 1000)})
    else:
        profile = fallback_profile(text)
        actual_model = "deterministic-demo"
        provider = "deterministic-demo"
        await _emit(on_progress, "node_completed", "extract_preferences", "complete")

    await _emit(on_progress, "node_started", "validate_and_find_gaps", "running")
    gaps, questions = profile_gaps(profile)
    if _useful_field_count(profile) < 2:
        await _emit(on_progress, "node_completed", "validate_and_find_gaps", "needs_more_info")
        nmi = _empty_analysis("needs_more_info", actual_model, provider, profile, gaps, questions, raw_text=text, source_type=source_type)
        return nmi.model_copy(update={"prompt_version": PROMPT_VERSION, "latency_ms": int((time.perf_counter() - started) * 1000), "total_tokens": total_tokens})
    await _emit(on_progress, "node_completed", "validate_and_find_gaps", "complete")

    await _emit(on_progress, "node_started", "score_and_match", "running")
    lead_score = score(profile)
    town_matches, matching_notes, excluded_matches = match_towns_detailed(profile)
    await _emit(on_progress, "node_completed", "score_and_match", "complete")

    await _emit(on_progress, "node_started", "draft_communications", "running")
    draft_source = "template"
    draft_errors: list[AnalysisError] = []
    if settings.openrouter_api_key:
        try:
            draft_result = await OpenRouterAdapter(model).draft_communications(profile, lead_score, town_matches)
            email = draft_result.draft.email
            brief = draft_result.draft.brief
            draft_source = "openrouter"
            total_tokens += draft_result.prompt_tokens + draft_result.completion_tokens
            await _emit(on_progress, "node_completed", "draft_communications", "complete")
        except ProviderFailure as exc:
            await _emit(on_progress, "node_failed", "draft_communications", "failed", exc.category)
            email, brief = drafts(profile, lead_score, town_matches)
            draft_errors.append(
                AnalysisError(
                    section="drafting",
                    category=exc.category,
                    message=exc.message,
                    retryable=exc.retryable,
                    attempts=exc.attempts,
                    status_code=exc.status_code,
                )
            )
    else:
        email, brief = drafts(profile, lead_score, town_matches)
        await _emit(on_progress, "node_completed", "draft_communications", "complete")

    await _emit(on_progress, "node_started", "assemble_and_persist", "running")
    await _emit(on_progress, "node_completed", "assemble_and_persist", "complete")
    return Analysis(
        id=0,
        lead_id=0,
        raw_text=text,
        source_type=source_type,
        profile=profile,
        score=lead_score,
        matches=town_matches,
        excluded_matches=excluded_matches,
        email=email,
        brief=brief,
        status="complete",
        evidence_warnings=matching_notes,
        guardrail_warnings=inspect_analysis_guardrails(email, brief, town_matches),
        model=actual_model,
        provider=provider,
        prompt_version=PROMPT_VERSION,
        latency_ms=int((time.perf_counter() - started) * 1000),
        total_tokens=total_tokens,
        draft_source=draft_source,
        errors=draft_errors,
        gaps=gaps,
        clarifying_questions=questions,
    )

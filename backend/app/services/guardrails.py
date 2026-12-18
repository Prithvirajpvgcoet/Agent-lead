import re

from app.schemas import CallBrief, EmailDraft, TownMatch

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
_PHONE_RE = re.compile(r"(?<!\d)(?:\+?1[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}(?!\d)")

_STEERING_TERMS = (
    "family-friendly",
    "family friendly",
    "young professionals",
    "empty nesters",
    "retirees",
    "low crime",
    "safe neighborhood",
    "good schools",
    "christian",
    "muslim",
    "jewish",
    "racial",
    "ethnic",
    "handicapped",
)
_STEERING_RE = re.compile(
    r"\b(" + "|".join(re.escape(term) for term in _STEERING_TERMS) + r")\b",
    re.IGNORECASE,
)


def redact_pii(text: str) -> str:
    """Scrub common PII (SSN, email, phone) before writing logs or telemetry."""
    redacted = _SSN_RE.sub("[REDACTED_SSN]", text)
    redacted = _EMAIL_RE.sub("[REDACTED_EMAIL]", redacted)
    redacted = _PHONE_RE.sub("[REDACTED_PHONE]", redacted)
    return redacted


def safe_log_preview(text: str, max_len: int = 160) -> str:
    cleaned = " ".join(redact_pii(text).split())
    if len(cleaned) <= max_len:
        return cleaned
    return cleaned[: max_len - 3] + "..."


def sanitize_untrusted_input(text: str) -> str:
    """Strip non-printable control characters while preserving newlines and tabs."""
    return "".join(ch for ch in text if ch in ("\n", "\r", "\t") or ord(ch) >= 32).strip()


def check_fair_housing(text: str, location: str) -> list[str]:
    warnings: list[str] = []
    seen: set[str] = set()
    for match in _STEERING_RE.finditer(text):
        phrase = match.group(1).lower()
        if phrase not in seen:
            seen.add(phrase)
            warnings.append(f"Potential fair-housing or steering phrase in {location}: '{match.group(1)}'")
    return warnings


def inspect_analysis_guardrails(
    email: EmailDraft | None,
    brief: CallBrief | None,
    matches: list[TownMatch],
) -> list[str]:
    warnings: list[str] = []
    if email is not None:
        warnings.extend(check_fair_housing(email.subject, "email.subject"))
        warnings.extend(check_fair_housing(email.body, "email.body"))
        warnings.extend(check_fair_housing(email.short_body, "email.short_body"))
    if brief is not None:
        warnings.extend(check_fair_housing(brief.summary, "brief.summary"))
        warnings.extend(check_fair_housing(brief.opener, "brief.opener"))
        warnings.extend(check_fair_housing(brief.next_best_action, "brief.next_best_action"))
    for town in matches:
        warnings.extend(check_fair_housing(town.explanation, f"match.{town.name}"))
    return warnings

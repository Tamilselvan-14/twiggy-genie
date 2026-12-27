"""Centralized LLM provider selection, rate-limit intelligence, and cooldown state."""
import asyncio
import email.utils
import logging
import re
import time
import weakref
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Dict, Optional, Tuple

logger = logging.getLogger(__name__)


@dataclass
class ProviderCooldown:
    until: float = 0.0
    reason: str = ""
    status: Optional[int] = None


_COOLDOWNS: Dict[str, ProviderCooldown] = {
    "gemini": ProviderCooldown(),
    "groq": ProviderCooldown(),
}
_SEMAPHORES: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, Dict[str, asyncio.Semaphore]]" = weakref.WeakKeyDictionary()
_LAST_CALL_AT: Dict[str, float] = {}


def reset_provider_state() -> None:
    """Reset in-memory cooldowns and pacing state (primarily for tests)."""
    for k in _COOLDOWNS:
        _COOLDOWNS[k] = ProviderCooldown()
    _SEMAPHORES.clear()
    _LAST_CALL_AT.clear()


def get_provider_semaphore(provider: str, limit: int = 2) -> asyncio.Semaphore:
    loop = asyncio.get_running_loop()
    per_loop = _SEMAPHORES.setdefault(loop, {})
    sem = per_loop.get(provider)
    if sem is None:
        sem = asyncio.Semaphore(max(1, int(limit)))
        per_loop[provider] = sem
    return sem


async def pace_provider_request(provider: str, min_interval_ms: int = 0) -> None:
    if min_interval_ms <= 0:
        return
    now = time.monotonic()
    last = _LAST_CALL_AT.get(provider, 0.0)
    wait = (min_interval_ms / 1000.0) - (now - last)
    if wait > 0:
        await asyncio.sleep(min(wait, 5.0))
    _LAST_CALL_AT[provider] = time.monotonic()


def is_in_cooldown(provider: str) -> Tuple[bool, float, str]:
    cd = _COOLDOWNS.get(provider)
    if not cd or cd.until <= 0:
        return False, 0.0, ""
    remaining = cd.until - time.monotonic()
    if remaining <= 0:
        _COOLDOWNS[provider] = ProviderCooldown()
        return False, 0.0, ""
    return True, round(remaining, 1), cd.reason


def record_success(provider: str) -> None:
    if provider in _COOLDOWNS and _COOLDOWNS[provider].until > 0:
        _COOLDOWNS[provider] = ProviderCooldown()


def record_failure(
    provider: str,
    category: str,
    status: Optional[int] = None,
    retry_after_seconds: Optional[float] = None,
    default_cooldown: int = 60,
) -> float:
    if category in ("invalid_credentials", "model_unavailable", "bad_request"):
        return 0.0
    if category == "quota_exhausted":
        duration = float(max(default_cooldown, 120))
    elif retry_after_seconds is not None:
        duration = min(max(float(retry_after_seconds), 5.0), 120.0)
    else:
        duration = float(max(5, default_cooldown))

    _COOLDOWNS[provider] = ProviderCooldown(
        until=time.monotonic() + duration,
        reason=category,
        status=status,
    )
    logger.warning(
        "Rate-limit cooldown activated provider=%s category=%s status=%s cooldown_s=%.1f",
        provider,
        category,
        status,
        duration,
    )
    return duration


def parse_retry_after(header_value: Optional[str]) -> Optional[float]:
    """Parse numeric seconds or HTTP-date Retry-After headers into bounded seconds."""
    if not header_value:
        return None
    raw = str(header_value).strip()
    if not raw:
        return None
    try:
        secs = float(raw)
        return min(max(secs, 0.5), 120.0) if secs > 0 else None
    except ValueError:
        pass
    try:
        dt = email.utils.parsedate_to_datetime(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        delta = (dt - datetime.now(timezone.utc)).total_seconds()
        return min(max(delta, 0.5), 120.0) if delta > 0 else None
    except Exception:
        return None


def classify_provider_error(exc: Exception) -> Tuple[str, Optional[int], bool, Optional[float]]:
    """
    Classify a provider exception into:
    (category, http_status, is_recoverable, retry_after_seconds).
    """
    response = getattr(exc, "response", None)
    status: Optional[int] = getattr(response, "status_code", None)
    retry_after: Optional[float] = None
    if response is not None and getattr(response, "headers", None):
        retry_after = parse_retry_after(response.headers.get("retry-after"))

    raw = str(exc)
    lower = raw.lower()
    if status is None:
        m = re.search(r"\b(400|401|403|404|429|500|502|503|504)\b", raw)
        if m:
            status = int(m.group(1))

    if status in (401, 403) or "api_key_invalid" in lower or "api key not valid" in lower or "unauthorized" in lower:
        return "invalid_credentials", status, False, None
    if status == 404 or ("not_found" in lower and "model" in lower) or "model_not_found" in lower:
        return "model_unavailable", status, False, None
    if status == 400 or "bad request" in lower or "invalid_argument" in lower:
        return "bad_request", status, False, None

    if status == 429 or "resource_exhausted" in lower or "rate limit" in lower or "too many requests" in lower:
        if any(tok in lower for tok in ("per day", "daily", "quota exceeded", "billing")):
            return "quota_exhausted", 429, True, retry_after
        return "rate_limit", 429, True, retry_after

    if status in (500, 502, 503, 504) or "unavailable" in lower or "service unavailable" in lower:
        return "provider_outage", status, True, retry_after

    if isinstance(exc, (TimeoutError, asyncio.TimeoutError)) or re.search(
        r"\b(timeout|timed out|connect(?:ion)?|network)\b", lower
    ):
        return "timeout_or_network", status, True, None

    return "provider_error", status, True, retry_after

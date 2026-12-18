import time
from collections import defaultdict, deque
from threading import Lock

from fastapi import HTTPException, Request

from app.core.config import settings


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter."""

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def check(self, key: str, limit: int, window_seconds: int) -> None:
        if limit <= 0 or window_seconds <= 0:
            return
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            bucket = self._hits[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                retry_after = max(1, int(bucket[0] + window_seconds - now) + 1)
                raise HTTPException(
                    status_code=429,
                    detail="Rate limit exceeded for analysis requests. Please wait before retrying.",
                    headers={"Retry-After": str(retry_after)},
                )
            bucket.append(now)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


analyze_rate_limiter = SlidingWindowRateLimiter()


def enforce_analyze_rate_limit(request: Request) -> None:
    client_ip = request.client.host if request.client else "unknown"
    analyze_rate_limiter.check(
        f"analyze:{client_ip}",
        settings.rate_limit_analyze_requests,
        settings.rate_limit_window_seconds,
    )

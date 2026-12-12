"""Limit how often claims can be submitted, so a public demo can't burn the model quota.

A submission must pass every limit: per user (the anonymous X-Client-Id the web app sends), per IP
address, and for everyone together. A user can clear their id or fake an address, which is why the
wider caps exist. Counts are kept in memory, which is enough for one free-tier instance.
"""

import math
import time
from collections import deque

from fastapi import Request
from fastapi.responses import JSONResponse

LIMITED_ROUTES = {("POST", "/api/v1/claims"), ("POST", "/api/v1/claims/adjudicate")}
CLIENT_HEADER = "X-Client-Id"
ONE_DAY = 24 * 60 * 60


class RateLimiter:
    """At most `max_requests` per key in any `window_seconds`. 0 means no limit."""

    def __init__(self, max_requests: int, window_seconds: int, clock=time.monotonic):
        """Keep the recent submission times for each caller."""
        self.max_requests = max_requests
        self.window = window_seconds
        self.clock = clock
        self.hits: dict[str, deque] = {}

    def seconds_to_wait(self, key: str) -> int:
        """0 if this key may submit now, otherwise how long until its oldest submission expires."""
        if self.max_requests == 0:
            return 0
        now = self.clock()
        recent = self.hits.get(key, deque())
        while recent and recent[0] <= now - self.window:
            recent.popleft()
        if len(recent) < self.max_requests:
            return 0
        return math.ceil(recent[0] + self.window - now)

    def record(self, key: str) -> None:
        if self.max_requests:
            self.hits.setdefault(key, deque()).append(self.clock())


def client_ip(request: Request, trust_forwarded_for: bool) -> str:
    """The caller's address; the forwarded header is trusted only behind a known proxy."""
    forwarded = request.headers.get("x-forwarded-for", "")
    if trust_forwarded_for and forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def too_many(seconds: int) -> JSONResponse:
    """A 429 reply that says when to try again."""
    if seconds < 120:
        wait = f"{seconds} seconds"
    elif seconds < 2 * 60 * 60:
        wait = f"{math.ceil(seconds / 60)} minutes"
    else:
        wait = f"{math.ceil(seconds / 3600)} hours"
    return JSONResponse(
        status_code=429,
        headers={"Retry-After": str(seconds)},
        content={"detail": f"Too many claims submitted. Please try again in {wait}."},
    )


def rate_limit_middleware(settings):
    """Limit claim submissions per browser, per address and overall."""
    per_user = RateLimiter(settings.rate_limit_client_requests, settings.rate_limit_client_window_seconds)
    per_user_daily = RateLimiter(settings.rate_limit_client_daily, ONE_DAY)
    per_ip = RateLimiter(settings.rate_limit_requests, settings.rate_limit_window_seconds)
    everyone = RateLimiter(settings.rate_limit_requests * 2, settings.rate_limit_window_seconds)

    async def middleware(request: Request, call_next):
        """Check the limits before the request reaches the route."""
        if (request.method, request.url.path.rstrip("/")) not in LIMITED_ROUTES:
            return await call_next(request)

        checks = [(per_ip, client_ip(request, settings.trust_forwarded_for)), (everyone, "everyone")]
        user = request.headers.get(CLIENT_HEADER, "")[:64]
        if user:  # scripts without an id are still held back by the IP and global caps
            checks += [(per_user, user), (per_user_daily, user)]

        wait = max(limiter.seconds_to_wait(key) for limiter, key in checks)
        if wait:
            return too_many(wait)  # a refused submission is not counted
        for limiter, key in checks:
            limiter.record(key)
        return await call_next(request)

    return middleware

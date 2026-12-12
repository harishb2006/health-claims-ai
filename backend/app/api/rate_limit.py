"""A small per-IP limit on claim submissions, so a public demo can't burn the model quota.

Counts are kept in memory for one process; that is enough for a single free-tier instance.
"""
import threading
import time
from collections import defaultdict, deque

from fastapi import Request
from fastapi.responses import JSONResponse

LIMITED_ROUTES = {("POST", "/api/v1/claims"), ("POST", "/api/v1/claims/adjudicate")}


class RateLimiter:
    def __init__(self, max_requests: int, window_seconds: int, clock=time.monotonic):
        self.max_requests = max_requests
        self.window = window_seconds
        self.clock = clock
        self.hits: dict[str, deque] = defaultdict(deque)
        self.lock = threading.Lock()

    def allow(self, key: str) -> bool:
        if self.max_requests == 0:
            return True
        now = self.clock()
        with self.lock:
            recent = self.hits[key]
            while recent and recent[0] <= now - self.window:
                recent.popleft()
            if len(recent) >= self.max_requests:
                return False
            recent.append(now)
            return True


def client_ip(request: Request, trust_forwarded_for: bool) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    if trust_forwarded_for and forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def rate_limit_middleware(limiter: RateLimiter, trust_forwarded_for: bool):
    # A caller can fake X-Forwarded-For, so everyone together is capped too.
    total = RateLimiter(limiter.max_requests * 2, limiter.window, limiter.clock)

    async def middleware(request: Request, call_next):
        route = (request.method, request.url.path.rstrip("/"))
        if route in LIMITED_ROUTES and not (limiter.allow(client_ip(request, trust_forwarded_for))
                                            and total.allow("everyone")):
            return JSONResponse(status_code=429, headers={"Retry-After": str(limiter.window)},
                                content={"detail": "Too many claims submitted. Please wait a minute and retry."})
        return await call_next(request)

    return middleware

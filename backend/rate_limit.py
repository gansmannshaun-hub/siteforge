"""In-process rate limits for SiteForge API routes.

Limits use a sliding window kept in memory. Each server process keeps its
own count. Set RATE_LIMIT_<NAME> in the form count/seconds to change a
limit, for example RATE_LIMIT_LOGIN=20/300.
"""
from __future__ import annotations

import os
import threading
import time
from collections import defaultdict, deque
from typing import Optional

from fastapi import HTTPException, Request

DEFAULTS: dict[str, tuple[int, int]] = {
    "login": (10, 300),
    "register": (10, 3600),
    "forgot_password": (5, 3600),
    "reset_password": (10, 900),
    "verify_email": (20, 900),
    "resend_verification": (5, 3600),
    "ai_upload": (30, 3600),
    "site_capture": (30, 3600),
    "test_digest": (10, 3600),
    "invite": (20, 3600),
    "checkout": (30, 300),
    "portal": (30, 300),
}

_hits: dict[str, deque[float]] = defaultdict(deque)
_lock = threading.Lock()


def reset() -> None:
    """Clear all counters. Tests use this between cases."""
    with _lock:
        _hits.clear()


def _config(name: str, limit: Optional[int], window: Optional[int]) -> tuple[int, int]:
    d_limit, d_window = DEFAULTS.get(name, (60, 60))
    raw = (os.environ.get(f"RATE_LIMIT_{name.upper()}") or "").strip()
    if raw and "/" in raw:
        left, right = raw.split("/", 1)
        try:
            d_limit, d_window = max(1, int(left)), max(1, int(right))
        except ValueError:
            pass
    return (
        int(limit) if limit else d_limit,
        int(window) if window else d_window,
    )


def client_ip(request: Request) -> str:
    trust_proxy = (os.environ.get("TRUST_PROXY") or "").strip().lower()
    if trust_proxy in ("1", "true", "yes"):
        forwarded = request.headers.get("x-forwarded-for") or ""
        if forwarded.strip():
            return forwarded.split(",")[0].strip()[:80]
    return request.client.host if request.client else "unknown"


def check(
    request: Request,
    name: str,
    *,
    limit: Optional[int] = None,
    window: Optional[int] = None,
    user_id: Optional[str] = None,
) -> None:
    """Count one hit and raise HTTP 429 when the limit is reached."""
    max_hits, seconds = _config(name, limit, window)
    actor = f"user:{user_id}" if user_id else f"ip:{client_ip(request)}"
    key = f"{name}:{actor}"
    now = time.monotonic()
    with _lock:
        hits = _hits[key]
        while hits and now - hits[0] >= seconds:
            hits.popleft()
        if len(hits) >= max_hits:
            retry = max(1, int(seconds - (now - hits[0])) + 1)
            raise HTTPException(
                429,
                f"Too many requests. Try again in {retry} seconds.",
                headers={"Retry-After": str(retry)},
            )
        hits.append(now)
        if len(_hits) > 5000:
            stale = [k for k, q in _hits.items() if not q]
            for k in stale:
                _hits.pop(k, None)

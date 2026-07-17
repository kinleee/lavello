"""Simple in-memory brute-force protection for login.

Logic: if an IP makes `login_max_failures` failed login attempts within
`login_failure_window_seconds`, it is blocked for `login_block_seconds`.

State is kept in the process memory (no DB migration required). This means
blocks are reset when the web server restarts, and if multiple workers/
processes are run, each process has its own counter — which is sufficient
for a small, single-process deployment.
"""
from __future__ import annotations

import time
from collections import defaultdict, deque
from threading import Lock

from fastapi import Request

from src.config import settings

# IP → timestamps of recent failed attempts (monotonic seconds)
_failures: dict[str, deque[float]] = defaultdict(deque)
# IP → time when the block ends (monotonic seconds)
_blocked_until: dict[str, float] = {}
_lock = Lock()


def client_ip(request: Request) -> str:
    """The IP that sent the request. If behind a reverse proxy, takes the first
    (leftmost = original client) value of X-Forwarded-For."""
    if settings.trust_forwarded_for:
        xff = request.headers.get("x-forwarded-for")
        if xff:
            first = xff.split(",")[0].strip()
            if first:
                return first
    return request.client.host if request.client else "unknown"


def blocked_seconds_left(ip: str) -> float | None:
    """Returns the remaining seconds if the IP is blocked, otherwise None."""
    now = time.monotonic()
    with _lock:
        until = _blocked_until.get(ip)
        if until is None:
            return None
        if now >= until:
            # block expired — clean up
            _blocked_until.pop(ip, None)
            _failures.pop(ip, None)
            return None
        return until - now


def record_failure(ip: str) -> None:
    """Record a failed attempt. If the number of attempts in the window exceeds the limit, block the IP."""
    now = time.monotonic()
    cutoff = now - settings.login_failure_window_seconds
    with _lock:
        dq = _failures[ip]
        dq.append(now)
        while dq and dq[0] < cutoff:  # drop old attempts that fell out of the window
            dq.popleft()
        if len(dq) >= settings.login_max_failures:
            _blocked_until[ip] = now + settings.login_block_seconds
            dq.clear()


def record_success(ip: str) -> None:
    """Reset the counter after a successful login."""
    with _lock:
        _failures.pop(ip, None)

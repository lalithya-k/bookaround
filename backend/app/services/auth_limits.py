"""Bounded single-process auth throttling; deployments also need a shared edge limit."""
from collections import OrderedDict, deque
from threading import Lock
from time import monotonic

from fastapi import HTTPException, Request

WINDOW_SECONDS = 60
MAX_CLIENTS = 4096
_attempts = OrderedDict()
_guard = Lock()


def check_auth_limit(request: Request, operation: str, *, limit: int):
    # Never trust a caller-supplied forwarded header. Configure trusted proxies in Uvicorn.
    key = (operation, request.client.host if request.client else "unknown")
    now = monotonic()
    with _guard:
        while _attempts and next(iter(_attempts.values()))[-1] <= now - WINDOW_SECONDS:
            _attempts.popitem(last=False)
        attempts = _attempts.get(key, deque())
        while attempts and attempts[0] <= now - WINDOW_SECONDS:
            attempts.popleft()
        if len(attempts) >= limit:
            retry = max(1, int(WINDOW_SECONDS - (now - attempts[0])) + 1)
            raise HTTPException(429, "Too many authentication attempts. Please wait a minute and try again.", headers={"Retry-After": str(retry)})
        attempts.append(now)
        _attempts[key] = attempts
        _attempts.move_to_end(key)
        while len(_attempts) > MAX_CLIENTS:
            _attempts.popitem(last=False)

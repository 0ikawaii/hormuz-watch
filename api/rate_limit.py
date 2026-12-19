import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, status

TIER_LIMITS = {
    "free": (30, 60),
    "pro":  (150, 60),
}
DEFAULT_LIMIT = (10, 60)

_lock = threading.Lock()
_requests = defaultdict(deque)


def check_rate_limit(key: str, tier: str):
    limit, window = TIER_LIMITS.get(tier, DEFAULT_LIMIT)
    now = time.time()

    with _lock:
        q = _requests[key]
        while q and now - q[0] > window:
            q.popleft()

        if len(q) >= limit:
            retry_after = window - (now - q[0])
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Rate limit exceeded ({limit} requests / {window}s for '{tier}' tier).",
                headers={"Retry-After": str(max(1, int(retry_after) + 1))},
            )

        q.append(now)

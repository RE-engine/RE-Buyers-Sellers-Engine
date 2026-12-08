"""Request plumbing: request IDs, structured access logs, an optional per-client rate limit and ETag revalidation.

Logs carry no client address, query string or body: only method, route path, status, duration and request ID.
"""
import hashlib
import json
import logging
import os
import re
import time
import uuid

log = logging.getLogger("re.access")
errors = logging.getLogger("re.error")
_RID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
# Operator and liveness routes: never stored by a cache.
NO_STORE = ("/api/v1/data/refresh", "/api/v1/jobs/", "/api/v1/health")


def configure_logging() -> None:
    """One JSON-lines handler on the "re" logger (stderr), unless the host process configured one."""
    root = logging.getLogger("re")
    if root.handlers:
        return
    h = logging.StreamHandler()
    h.setFormatter(logging.Formatter("%(message)s"))
    root.addHandler(h)
    root.setLevel(os.environ.get("RE_LOG_LEVEL", "INFO").upper())
    root.propagate = False


def request_id(header: str | None) -> str:
    return header if header and _RID.match(header) else uuid.uuid4().hex


def access(rid: str, method: str, path: str, status: int, started: float) -> None:
    log.info(json.dumps({"event": "request", "rid": rid, "method": method, "path": path, "status": status,
                         "ms": round(1000 * (time.perf_counter() - started), 1)}))


class RateLimiter:
    """Token bucket per client key: `per_minute` requests, refilled continuously. per_minute = 0 disables it."""

    def __init__(self, per_minute: int, max_clients: int = 10_000):
        self.rate, self.capacity, self.max_clients = per_minute / 60.0, float(per_minute), max_clients
        self.buckets: dict[str, tuple[float, float]] = {}

    @property
    def enabled(self) -> bool:
        return self.capacity > 0

    def take(self, key: str, now: float | None = None) -> float:
        """Spend one token. Returns 0 if allowed, else the seconds until a token is available."""
        now = time.monotonic() if now is None else now
        tokens, last = self.buckets.get(key, (self.capacity, now))
        tokens = min(self.capacity, tokens + (now - last) * self.rate)
        if len(self.buckets) >= self.max_clients and key not in self.buckets:
            # Forget clients whose buckets are full again: they hold no state worth keeping.
            self.buckets = {k: v for k, v in self.buckets.items() if v[0] + (now - v[1]) * self.rate < self.capacity}
        if tokens < 1:
            self.buckets[key] = (tokens, now)
            return (1 - tokens) / self.rate
        self.buckets[key] = (tokens - 1, now)
        return 0.0


def etag(body: bytes) -> str:
    return 'W/"' + hashlib.sha256(body).hexdigest()[:32] + '"'


def matches(if_none_match: str | None, tag: str) -> bool:
    return bool(if_none_match) and (if_none_match.strip() == "*" or tag in [t.strip() for t in if_none_match.split(",")])

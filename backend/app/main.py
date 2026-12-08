"""FastAPI application. Run locally (loopback only): uv run python -m backend.app.main"""
import json
import logging
import os
import time
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware

from backend.app.api import (
    admin,
    analytics,
    coverage_registry,
    expansion,
    features,
    forecasts,
    freshness,
    indices,
    property,
    quality,
    reports,
    risk,
    scenarios,
    school_districts,
    screening,
    segments,
    small_areas,
)
from backend.app.api.v1 import ApiError, router
from backend.app.services import http
from backend.app.services.refresh import RefreshRunner
from backend.app.services.store import SnapshotNotBuilt, SnapshotNotFound, Store

ROOT = Path(__file__).resolve().parents[2]


def _error(status: int, code: str, message: str, details=None) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message, "details": details}})


# Loopback names only, so a web page cannot reach the local API through DNS rebinding. "testserver" is the in-process test client.
DEFAULT_HOSTS = ["127.0.0.1", "localhost", "::1", "testserver"]
UI_DIR = ROOT / "frontend" / "out"
# The UI talks only to this origin and draws maps from local GeoJSON: no tiles, fonts or scripts from elsewhere.
# Next.js static export inlines its bootstrap scripts, hence 'unsafe-inline'; MapLibre runs its workers from blob: URLs.
UI_CSP = ("default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
          "worker-src 'self' blob:; connect-src 'self'; font-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'")


def _disclose_undated(store: Store, body: bytes) -> bytes:
    """An as-of envelope names the snapshot's releases that it had to exclude for want of an availability date."""
    try:
        doc = json.loads(body)
    except ValueError:
        return body
    if not isinstance(doc, dict) or "available_as_of" not in doc or not doc.get("snapshot_id"):
        return body
    try:
        doc["excluded_undated_releases"] = store.get(doc["snapshot_id"]).undated_releases()
    except (SnapshotNotFound, SnapshotNotBuilt):
        return body
    return json.dumps(doc, ensure_ascii=False, allow_nan=False, separators=(",", ":"), default=str).encode()


def create_app(data_dir: Path | None = None, ui_dir: Path | None = None) -> FastAPI:
    app = FastAPI(
        title="RE Buyers & Sellers Demographic Intelligence Engine",
        version="0.2.0",
        description="Aggregate, provenance-bearing housing demographics from free public data. "
                    "Not for individual targeting, lending eligibility or underwriting.",
        openapi_url="/api/v1/openapi.json", docs_url="/api/v1/docs", redoc_url=None,
    )
    app.state.store = Store((data_dir or Path(os.environ.get("RE_DATA_DIR", ROOT / "data"))).resolve())
    hosts = os.environ.get("RE_ALLOWED_HOSTS")
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts.split(",") if hosts else DEFAULT_HOSTS)
    app.include_router(router)
    app.include_router(forecasts.router)
    app.include_router(features.router)
    app.include_router(scenarios.router)
    app.include_router(segments.router)
    app.include_router(reports.router)
    app.include_router(admin.router)
    app.include_router(expansion.router)
    app.include_router(school_districts.router)
    app.include_router(indices.router)
    app.include_router(freshness.router)
    app.include_router(screening.router)
    app.include_router(analytics.router)
    app.include_router(quality.router)
    app.include_router(risk.router)
    app.include_router(small_areas.router)
    app.include_router(coverage_registry.router)
    app.include_router(property.router)
    app.state.refresh = RefreshRunner(app.state.store.data_dir)
    http.configure_logging()
    # Per-client API request limit (requests per minute; 0 = off). Set it when the API is exposed beyond loopback.
    limiter = http.RateLimiter(int(os.environ.get("RE_RATE_LIMIT_PER_MINUTE", "0")))

    @app.exception_handler(ApiError)
    async def api_error(_: Request, e: ApiError):
        return _error(e.status, e.code, e.message, e.details)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, e: RequestValidationError):
        details = [{"loc": list(x.get("loc", [])), "msg": x.get("msg")} for x in e.errors()]
        return _error(422, "invalid_request", "request parameters failed validation", details)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_: Request, e: StarletteHTTPException):
        return _error(e.status_code, "not_found" if e.status_code == 404 else "http_error", str(e.detail))

    @app.exception_handler(Exception)
    async def internal_error(request: Request, e: Exception):  # never leak paths, SQL or tracebacks to clients
        rid = getattr(request.state, "rid", None)
        http.errors.error("unhandled error rid=%s path=%s", rid, request.url.path, exc_info=e)  # server log only
        return _error(500, "internal_error", "the server could not complete the request", {"request_id": rid})

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        started = time.perf_counter()
        rid = request.state.rid = http.request_id(request.headers.get("x-request-id"))
        path = request.url.path
        api = path.startswith("/api/")
        wait = limiter.take(request.client.host if request.client else "unknown") if api and limiter.enabled else 0.0
        if wait:
            resp = _error(429, "rate_limited", "too many requests; retry later", {"retry_after_seconds": round(wait, 1)})
            resp.headers["Retry-After"] = str(max(1, round(wait)))
        else:
            resp = await call_next(request)
        if api and request.method == "GET" and resp.status_code == 200 and resp.headers.get("content-type", "").startswith("application/json") \
                and not path.startswith(http.NO_STORE):
            # Data responses change only when the snapshot or code does: let clients revalidate with ETag.
            body = b"".join([chunk async for chunk in resp.body_iterator])
            if request.query_params.get("as_of"):
                body = _disclose_undated(app.state.store, body)
            tag = http.etag(body)
            headers = {k: v for k, v in resp.headers.items() if k.lower() != "content-length"}
            if http.matches(request.headers.get("if-none-match"), tag):
                resp = Response(status_code=304, headers={k: v for k, v in headers.items() if k.lower() != "content-type"})
            else:
                resp = Response(content=body, status_code=200, headers=headers)
            resp.headers["ETag"] = tag
            resp.headers["Cache-Control"] = "no-cache"
        elif api:
            resp.headers["Cache-Control"] = "no-store"
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Request-ID"] = rid
        if api:
            http.access(rid, request.method, path, resp.status_code, started)
        else:
            resp.headers["Content-Security-Policy"] = UI_CSP
            resp.headers["X-Frame-Options"] = "DENY"
            resp.headers["Referrer-Policy"] = "no-referrer"
            # Hashed build assets never change; pages are revalidated so a rebuilt UI shows up at once.
            resp.headers["Cache-Control"] = "public, max-age=31536000, immutable" if path.startswith("/_next/static/") else "no-cache"
        return resp

    @app.api_route("/api/{rest:path}", methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False)
    async def api_not_found(rest: str):  # unknown API paths stay JSON errors, never the UI's 404 page
        return _error(404, "not_found", "Not Found")

    ui = ui_dir or Path(os.environ.get("RE_UI_DIR", UI_DIR))
    if (ui / "index.html").is_file():  # built UI (npm --prefix frontend run build); API-only otherwise
        app.mount("/", StaticFiles(directory=ui, html=True), name="ui")

    return app


app = create_app()


def _warm_indices(store: Store) -> None:
    """Build the current snapshot's county and metro index tables and the coverage diagnostics in the background so the
    first requests do not pay the ~1 s builds (both are cached per immutable snapshot)."""
    from backend.app.analytics import indices as ix
    try:
        sid = store.current()
        if sid:
            snap = store.get(sid)
            for geo_type in ("metro", "county"):
                ix.table(snap.snapshot_id, snap.cursor(), geo_type, None)
            from backend.app.api.coverage_registry import _DIAG_CACHE, _diagnostics
            _DIAG_CACHE.setdefault(snap.snapshot_id, _diagnostics(snap.cursor()))
    except Exception:  # warming is an optimisation; the request path builds and reports errors itself
        logging.getLogger(__name__).exception("index warm-up failed")


if __name__ == "__main__":
    import threading

    import uvicorn

    threading.Thread(target=_warm_indices, args=(app.state.store,), name="warm-indices", daemon=True).start()

    # Loopback by default; remote exposure needs an explicit RE_HOST (decision 0001 §8).
    uvicorn.run("backend.app.main:app", host=os.environ.get("RE_HOST", "127.0.0.1"), port=int(os.environ.get("RE_PORT", "8000")))

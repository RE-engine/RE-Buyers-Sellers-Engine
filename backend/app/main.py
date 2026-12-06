"""FastAPI application. Run locally (loopback only): uv run python -m backend.app.main"""
import os
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.exceptions import HTTPException as StarletteHTTPException

from backend.app.api import forecasts
from backend.app.api.v1 import ApiError, router
from backend.app.services.store import Store

ROOT = Path(__file__).resolve().parents[2]


def _error(status: int, code: str, message: str, details=None) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message, "details": details}})


# Loopback names only, so a web page cannot reach the local API through DNS rebinding. "testserver" is the in-process test client.
DEFAULT_HOSTS = ["127.0.0.1", "localhost", "::1", "testserver"]


def create_app(data_dir: Path | None = None) -> FastAPI:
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
    async def internal_error(_: Request, e: Exception):  # never leak paths, SQL or tracebacks to clients
        return _error(500, "internal_error", "the server could not complete the request")

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        resp = await call_next(request)
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Cache-Control"] = "no-store"
        return resp

    return app


app = create_app()

if __name__ == "__main__":
    import uvicorn

    # Loopback by default; remote exposure needs an explicit RE_HOST (decision 0001 §8).
    uvicorn.run("backend.app.main:app", host=os.environ.get("RE_HOST", "127.0.0.1"), port=int(os.environ.get("RE_PORT", "8000")))

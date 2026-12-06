"""Operator endpoints: refresh and job status. Disabled unless RE_ADMIN_TOKEN is set; Bearer token, constant-time check."""
import hmac
import os
from typing import Annotated

from fastapi import APIRouter, Body, Depends, Request
from fastapi.responses import JSONResponse

from backend.app.api.v1 import ApiError
from backend.app.schemas.jobs import Job
from backend.app.services.refresh import RefreshRunner
from pipelines.refresh import Busy

router = APIRouter(prefix="/api/v1")


def admin(request: Request) -> RefreshRunner:
    token = os.environ.get("RE_ADMIN_TOKEN", "")
    if not token:
        raise ApiError(404, "not_found", "operator endpoints are disabled (RE_ADMIN_TOKEN is not set)")
    scheme, _, given = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not hmac.compare_digest(given.encode(), token.encode()):
        raise ApiError(401, "unauthorized", "a valid operator token is required")
    return request.app.state.refresh


Runner = Annotated[RefreshRunner, Depends(admin)]


@router.post("/data/refresh", status_code=202)
def start_refresh(runner: Runner, sources: Annotated[list[str] | None, Body(embed=True, max_length=20)] = None):
    """Start a background refresh of the policy's sources (or `sources`). 409 while another refresh or ingest runs."""
    if sources and not all(s.replace("_", "").isalnum() and len(s) <= 40 for s in sources):
        raise ApiError(422, "invalid_request", "sources must be catalog source ids")
    try:
        job_id = runner.submit(sources or [])
    except Busy as e:
        raise ApiError(409, "refresh_running", str(e)) from None
    return JSONResponse({"job_id": job_id, "status_url": f"/api/v1/jobs/{job_id}"}, status_code=202)


@router.get("/jobs/{job_id}", response_model=Job)
def job_status(runner: Runner, job_id: int):
    try:
        return runner.job(job_id)
    except TypeError:  # no such row
        raise ApiError(404, "not_found", f"no job {job_id}") from None

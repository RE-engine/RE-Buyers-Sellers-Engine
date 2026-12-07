"""GET /api/v1/reports/market/{geo_type}/{geo_id}: a market report as JSON or printable HTML (save as PDF from the browser)."""
from typing import Literal

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from backend.app.api.v1 import GEO_TYPES, AsOf, Snap, check_geo
from backend.app.reporting.render import build, to_html

router = APIRouter(prefix="/api/v1", tags=["reports"])
# The report is static HTML with inline styles only: nothing may load or run.
REPORT_CSP = "default-src 'none'; style-src 'unsafe-inline'; img-src data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"


@router.get("/reports/market/{geo_type}/{geo_id}")
def market_report(request: Request, snap: Snap, geo_type: GEO_TYPES, geo_id: str, as_of: AsOf = None,
                  format: Literal["html", "json"] = "html"):
    geo_id = check_geo(geo_type, geo_id)
    report = build(snap, geo_type, geo_id, as_of, request.app.state.store.display_names)
    if format == "json":
        return report
    name = f"report-{geo_type}-{geo_id}-{snap.snapshot_id}{'-asof-' + str(as_of) if as_of else ''}.html"
    return HTMLResponse(to_html(report), headers={"Content-Security-Policy": REPORT_CSP, "X-Content-Type-Options": "nosniff",
                                                  "Content-Disposition": f'inline; filename="{name}"'})

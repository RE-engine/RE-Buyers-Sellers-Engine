"""Release validation. A quarantined release is kept on disk unchanged but can never be promoted."""
import csv
import zipfile
from datetime import UTC, datetime
from pathlib import Path

from backend.app.schemas.data import ReleaseManifest
from pipelines.common.manifest import SourceSpec, ValidationReport, report_path, sha256_file, write_atomic


def validate_release(manifest: ReleaseManifest, spec: SourceSpec, data_dir: Path) -> ValidationReport:
    errors: list[str] = []
    path = data_dir / manifest.artifact_path
    if (manifest.source_id, manifest.release_id) != (spec.source_id, spec.release_id):
        errors.append("manifest does not match spec")
    if not path.is_file():
        errors.append("artifact missing")
    else:
        if sha256_file(path) != manifest.sha256:
            errors.append("artifact hash differs from manifest")
        if spec.expected_sha256 and manifest.sha256 != spec.expected_sha256:
            errors.append(f"payload differs from pinned sha256 {spec.expected_sha256}")
        if spec.expected_columns is not None or spec.required_columns is not None:
            with open(path, "rb") as f:  # headers are ASCII; bodies may be cp1252 (sources.yaml)
                first = f.readline().decode("utf-8-sig", errors="replace")
            delim = "|" if spec.delimiter == "," and "|" in first and "," not in first else spec.delimiter
            header = [c.strip() for c in next(csv.reader([first], delimiter=delim), [])]
            if spec.expected_columns is not None and header != spec.expected_columns:
                errors.append(f"schema drift: header {header} != expected {spec.expected_columns}")
            if spec.required_columns is not None:
                missing = sorted({c.lower() for c in spec.required_columns} - {c.lower() for c in header})
                if missing:
                    errors.append(f"schema drift: missing required columns {missing}")
        if spec.required_members is not None:
            try:
                with zipfile.ZipFile(path) as z:
                    missing = sorted(set(spec.required_members) - set(z.namelist()))
                    if missing:
                        errors.append(f"archive missing members {missing}")
                    elif (bad := z.testzip()) is not None:
                        errors.append(f"archive member {bad} is corrupt")
            except (zipfile.BadZipFile, OSError, EOFError, ValueError) as e:  # a corrupt archive quarantines, never crashes
                errors.append(f"not a valid zip archive ({type(e).__name__})")
    if path.is_file() and spec.attributes.get("kind") == "fhfa_county_annual" and not errors:
        from pipelines.fhfa.county import payload_errors as county_errors
        errors += county_errors(path)
    if path.is_file() and spec.attributes.get("kind") == "hmda_lar_national" and not errors:
        from pipelines.hmda.national import payload_errors as lar_errors
        errors += lar_errors(path, str(spec.attributes["member"]), int(spec.attributes["year"]))
    if path.is_file() and spec.attributes.get("kind") == "bls_laus_api":
        from pipelines.bls.laus import payload_errors
        errors += payload_errors(path, str(spec.attributes.get("series") or "").split(","))
    if path.is_file() and spec.attributes.get("kind") == "bls_laus_bulk":
        from pipelines.bls.laus import bulk_payload_errors
        errors += bulk_payload_errors(path, str(spec.attributes["area_type"]))
    kind = spec.attributes.get("kind")
    if path.is_file() and not errors and kind == "bps_place_annual":
        from pipelines.census.bps_place import payload_errors as place_errors
        errors += place_errors(path, int(spec.attributes["year"]))
    if path.is_file() and not errors and kind in ("bps_county_annual", "bps_county_monthly"):
        from pipelines.census.bps import payload_errors as bps_errors
        errors += bps_errors(path, int(spec.attributes["year"]), spec.attributes.get("month"))
    if path.is_file() and not errors and kind == "bls_qcew_quarterly":
        from pipelines.bls.qcew import payload_errors_quarterly
        errors += payload_errors_quarterly(path, int(spec.attributes["year"]), int(spec.attributes["quarter"]))
    if path.is_file() and not errors and kind == "bls_qcew_annual":
        from pipelines.bls.qcew import payload_errors as qcew_errors
        errors += qcew_errors(path, int(spec.attributes["year"]))
    if path.is_file() and not errors and kind == "freddie_pmms_weekly":
        from pipelines.freddie.pmms import payload_errors as pmms_errors
        errors += pmms_errors(path)
    if path.is_file() and not errors and spec.source_id in ("census_new_residential_sales",
                                                            "census_new_residential_construction", "census_hvs"):
        from pipelines.census.newhomes import payload_errors as census_housing_errors
        errors += census_housing_errors(path, str(kind))
    if path.is_file() and not errors and spec.source_id == "fhfa_loan_limits":
        from pipelines.fhfa.loan_limits import payload_errors as cll_errors
        errors += cll_errors(path)
    if path.is_file() and not errors and spec.source_id == "fema_nri":
        from pipelines.fema.nri import payload_errors as nri_errors
        errors += nri_errors(path, str(spec.attributes["version"]))
    if path.is_file() and not errors and spec.source_id == "cfpb_mpt":
        from pipelines.cfpb.mpt import payload_errors as mpt_errors
        errors += mpt_errors(path, str(spec.attributes["level"]), str(spec.attributes["through"]))
    if path.is_file() and not errors and spec.source_id == "hud_fmr_il":
        from pipelines.geography.keys import STATE_FIPS
        from pipelines.hud.fmr_il import payload_errors as hud_errors
        errors += hud_errors(path, str(kind), STATE_FIPS[str(spec.attributes["state"])])
    if path.is_file() and not errors and spec.source_id == "fred":
        from pipelines.fred.series import payload_errors as fred_errors
        errors += fred_errors(path, str(kind), str(spec.attributes.get("series")))
    if path.is_file() and not errors and spec.source_id == "lehd_lodes":
        from pipelines.census.lodes import payload_errors as lodes_errors
        from pipelines.geography.keys import STATE_FIPS
        if kind == "lodes_od":
            from pipelines.census.lodes import od_payload_errors
            errors += od_payload_errors(path, STATE_FIPS[str(spec.attributes["state"]).upper()], str(spec.attributes["part"]))
        else:
            errors += lodes_errors(path, STATE_FIPS[str(spec.attributes["state"]).upper()])
    if path.is_file() and not errors and spec.source_id == "fhfa_nmdb":
        from pipelines.fhfa.nmdb import payload_errors as nmdb_errors
        errors += nmdb_errors(path, str(kind))
    if path.is_file() and not errors and str(kind or "").startswith("property_"):
        from pipelines.property.sources import payload_errors as property_errors
        errors += property_errors(path, str(spec.attributes.get("fields") or "").split(","))
    if path.is_file() and not errors and kind in ("rdc_county", "rdc_metro"):
        from pipelines.realtor.inventory import payload_errors as rdc_errors
        errors += rdc_errors(path, str(kind))
    report = ValidationReport(
        source_id=manifest.source_id,
        release_id=manifest.release_id,
        sha256=manifest.sha256,
        status="quarantined" if errors else "valid",
        errors=errors,
        checked_at=datetime.now(UTC),
    )
    write_atomic(report_path(data_dir, manifest), report.model_dump_json(indent=2))
    return report

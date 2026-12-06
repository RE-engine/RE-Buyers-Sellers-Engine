# RE-Buyers-Sellers-Engine

A planned local application for aggregate residential real estate demographic research using free public data.

## Project baseline

- [Original product requirements document](docs/prd/Real_Estate_Demographic_Intelligence_PRD.md) — supplied baseline, preserved unchanged.
- [Baseline review](docs/reviews/2026-11-30-baseline-review.md) — scope, feasibility, architecture recommendations and open decisions.
- [Work plan](docs/superpowers/plans/2026-11-30-demographic-intelligence.md) — sequenced deliverables, acceptance checks and release gates.

Current status: M0 feasibility evidence is recorded in `docs/research/` and `configs/`; owner approval gates remain open. M1 Task 2 (reproducible ingestion and snapshot lifecycle) is implemented. No API, UI, metrics or models exist yet. The platform is intended for aggregate research, not individual seller targeting, lending eligibility, or property underwriting.

## Ingestion (M1 Task 2)

```sh
uv sync                                              # Python 3.12, locked by uv.lock
uv run pytest -q                                     # synthetic-fixture tests, no network
uv run python scripts/ingest.py --source irs_soi_migration   # real download of verified artifacts
```

`scripts/ingest.py` downloads the `verified` artifacts listed in `configs/sources.yaml` over HTTPS into `data/` (git-ignored). Payloads are stored content-addressed and immutable. A payload is quarantined if it differs from its pinned SHA-256 or header. A snapshot is promoted atomically only when every selected release validates, so a failure leaves the previous snapshot current. Job state is kept in `data/metadata/jobs.sqlite`. Publication dates are unverified, so these releases are excluded from historical as-of queries.

Evidence from 2026-12-05 (macOS arm64): two IRS runs produced the same snapshot, `snap-44f79f1426f108aa`. Six payloads totalled 17 MB, each run took about 2 seconds with a peak RSS of about 60 MB, and the second run stored no new raw files. All 10 verified ACS, HMDA and IRS artifacts matched their M0 hashes.

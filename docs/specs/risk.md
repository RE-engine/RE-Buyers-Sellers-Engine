# Descriptive price-risk history (`/api/v1/geographies/{geo_type}/{geo_id}/risk`)

**Status:** implemented 2026-12-06 (third pass). **Code:** `backend/app/analytics/risk.py`, `backend/app/api/risk.py`.
**Tests:** `backend/tests/test_risk.py`.

What happened to prices, not what will. From the FHFA quarterly index of the area (purchase-only seasonally adjusted
where published, otherwise all-transactions), latest available release, at least 8 quarters:

- the deepest peak-to-trough decline (`max_drawdown_pct`), its peak and trough quarters and length;
- the quarter the index regained its peak, and the quarters it took (null when not yet recovered);
- the current distance from the all-time high;
- the standard deviation and the minimum of four-quarter changes.

`shock_pct` (up to 5 declines, default −10 and −20) are the user's scenarios. Each is set against every market of
the same type with the same index and release: the share whose worst observed decline was at least that deep. Withheld
below 10 markets (nation, states with few series).

**Limits.** No probability of a decline is estimated and nothing is predicted. FHFA history is revised each release
(flag `revised_each_release`), and the master file has no availability date, so an `as_of` request returns 404 with
that reason. Counties are not covered (FHFA county indexes are annual).

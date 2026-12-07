# Segmentation (Task 10): market segments and peers

Status: implemented, descriptive, proposed for owner review.

## Contract

- **Step.** `uv run python -m backend.app.analytics.segments` writes `segments.parquet` and `segments_run.json` into the processed snapshot. `scripts/refresh.py` runs it after the forecasts.
- **Routes.**
  - `GET /api/v1/segments?geo_type=county|metro` returns the chosen k, the quality metrics for every candidate k, and the median of each feature per segment, over all members (`medians`) and over the members the groups were fitted on (`fitted_medians`, segments version 3). They differ where many members have less reliable estimates: in the 2020–2024 county run, segment 1 has 2,268 members of which 997 formed the group, and its fitted median population is about twice the all-member median. The page lets the reader choose.
  - `GET /api/v1/geographies/{county|metro}/{id}/segment?peers=10&same_state=` returns the market's segment, its standardized profile and its nearest peers.
- **Point in time.** Both routes answer 404 when `as_of` is before the ACS release's availability date.

## Data

- **One release.** The latest ACS 5-year release (`acs5_2024` today), so every market is measured over the same window.
- **Nine features.** Median home value, median household income and population (each logged), plus homeownership, vacancy, moved in the past year, moved from another state, and owner and renter cost burden.
- **Left out on purpose.**
  - Price-to-income: it is the difference of two logged features and would double-weight them.
  - Protected characteristics and proxies for them: race, ethnicity, sex, familial status (including households with children), disability, religion and national origin. Grouping markets by these would support steering.
- **Reliability.**
  - Only markets whose every feature has CV ≤ 30% fit the model.
  - Less reliable markets are assigned to the nearest centroid and flagged `fitted: false`.
  - Markets missing a feature get no segment.

## Method

- **Standardization.** Winsorize at the fit set's 1st and 99th percentiles, then z-score with the fit set's mean and SD.
- **Clustering.** k-means (Lloyd's algorithm with k-means++ starts, best of 10) in plain numpy with a fixed seed. No new dependency.
- **Choosing k.** Candidates are k = 3–8.
  - Stability: 20 random 80% subsamples, scored by the adjusted Rand index against the full fit.
  - Among the k with mean stability ≥ 0.75, the highest silhouette wins. If none is stable, the most stable k is published with `stable: false`.
- **Naming.** Segments are numbered by centroid home value, lowest first. Descriptions are template text: up to three features at least 0.5 SD from the mean, worded "higher" or "lower". The numbers carry no rank.
- **Peers.** Euclidean distance on the standardized features across all segmented markets of the same type, optionally limited to one state.
- **Peer robustness (segments version 2).** Most features are ACS survey estimates, so a peer list can be partly sampling noise. The segment run stores each market's standard error per feature on the z scale. That is the MOE / 1.645, divided by the value for logged features (delta method), then by the feature's SD.
  - For each request the API redraws every candidate market's features 200 times, the target included, with independent normal errors. It re-applies the winsorization bounds and recomputes the nearest set each time.
  - `robustness` is the share of redraws in which a listed peer stays in that set. The response also gives the mean over the list (`peer_robustness`).
  - The seed is fixed per market, so responses are reproducible.
  - **Limitation:** ACS publishes no covariances, so errors across one market's features are treated as independent.
  - **On `snap-18ef46a8de0ed31f`:** Travis County 0.88 nationally and 0.96 within Texas; the Austin metro 0.94; Maricopa 0.87. Bastrop County is 0.41: most of its list could change with survey noise alone. The UI says so when the mean is below 50%.
  - **Latency:** 20–110 ms per request (3,138 counties).

## Results on `snap-2708c92ed9b76105`

| Type | k | Silhouette | Davies–Bouldin | Stability (mean ARI) | Fitted | Assigned | No segment |
|---|---|---|---|---|---|---|---|
| County | 3 | 0.23 | 1.57 | 0.94 | 1,797 | 1,341 | 84 |
| Metro | 4 | 0.25 | 1.33 | 0.92 | 385 | 2 | 6 |

- **Weak structure.** A silhouette at or below 0.25 means "no substantial structure" (Kaufman and Rousseeuw). The UI and API say so, and they point to peers, which do not depend on group structure.
- **Reproducible but coarse.** The groups are stable, so the result is reproducible, but it is a coarse partition of a continuum.

## Tests

`backend/tests/test_segments.py` covers:
- determinism, and recovery of planted groups;
- the properties of the adjusted Rand index;
- the silhouette against a brute-force calculation, and Davies–Bouldin ordering;
- the choice of k on planted groups;
- that no protected feature is used;
- the snapshot step: the missing, assigned and numbering rules;
- the routes, including point-in-time gating;
- reproducibility.

The browser journey checks the separation notice and the peer navigation.

## Not done

- **Alternative methods.** No GMM, HDBSCAN, PCA or UMAP: the plan allows them only when justified, and weak structure argues against more complex methods.
- **Stability across periods.** Not measured, because only one ACS 5-year release with full features is in the snapshot. The 2015–2019 prototype release is not comparable.

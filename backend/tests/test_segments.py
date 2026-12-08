"""Task 10 segmentation: algorithms on synthetic blobs, the snapshot step and the API. Invented data."""
from datetime import date

import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend.app.analytics import segments as seg
from backend.app.main import create_app
from backend.tests.api_fixture import build_fixture
from pipelines.build import TRANSFORM_VERSION

API = "/api/v1"


def blobs(n=60, k=3, d=4, sep=6.0, seed=1):
    rng = np.random.default_rng(seed)
    centers = np.eye(k, d) * sep  # equally separated, so the planted k is unambiguous
    X = np.vstack([c + rng.standard_normal((n, d)) for c in centers])
    return X, np.repeat(np.arange(k), n)


def test_kmeans_is_deterministic_and_recovers_separated_groups():
    X, truth = blobs()
    a, Ca, ia = seg.kmeans(X, 3, seed=5)
    b, Cb, ib = seg.kmeans(X, 3, seed=5)
    np.testing.assert_array_equal(a, b)
    assert ia == ib and seg.adjusted_rand(a, truth) == pytest.approx(1.0)


def test_adjusted_rand_index_properties():
    rng = np.random.default_rng(0)
    x = rng.integers(0, 4, 2000)
    assert seg.adjusted_rand(x, x) == pytest.approx(1)
    assert seg.adjusted_rand(x, (x + 1) % 4) == pytest.approx(1)  # label names do not matter
    assert abs(seg.adjusted_rand(x, rng.integers(0, 4, 2000))) < 0.02  # chance agreement scores near 0


def test_silhouette_matches_brute_force_and_davies_bouldin_orders_quality():
    X, truth = blobs(n=15, k=3, d=2)
    D = np.sqrt(((X[:, None] - X[None]) ** 2).sum(-1))
    s = []
    for i in range(len(X)):
        own = (truth == truth[i]) & (np.arange(len(X)) != i)
        a = D[i, own].mean()
        b = min(D[i, truth == j].mean() for j in set(truth) if j != truth[i])
        s.append((b - a) / max(a, b))
    assert seg.silhouette(X, truth) == pytest.approx(np.mean(s))
    good = seg.davies_bouldin(X, truth, np.array([X[truth == j].mean(0) for j in range(3)]))
    shuffled = np.random.default_rng(1).permutation(truth)
    bad = seg.davies_bouldin(X, shuffled, np.array([X[shuffled == j].mean(0) for j in range(3)]))
    assert good < bad


def test_choose_k_finds_the_planted_groups_and_marks_them_stable():
    X, _ = blobs(n=40, k=4, sep=8)
    k, cands, _ = seg.choose_k(X, k_range=range(2, 7))
    assert k == 4
    assert next(c for c in cands if c["k"] == 4)["stability_mean_ari"] > 0.95


def test_features_exclude_protected_characteristics():
    banned = ("race", "hispanic", "ethnic", "sex", "children", "familial", "disab", "religion", "origin", "age")
    assert not [f for f, _ in seg.FEATURES if any(b in f for b in banned)]


def _acs5(w):
    from backend.tests.conftest import make_manifest
    from pipelines.common.observations import Provenance
    data_dir = w.path.parents[3]
    m = make_manifest(data_dir, "acs", "acs5_2024_seg", "seg", published_at=date(2026, 1, 29))
    prov = Provenance.of([m], "acs5_2024", "acs5")
    rng = np.random.default_rng(3)
    base = [(150_000, 50_000, 20_000, 75, 15, 10, 1, 18, 40), (400_000, 95_000, 400_000, 62, 6, 16, 4, 26, 52),
            (250_000, 70_000, 80_000, 70, 9, 12, 2, 21, 46)]
    for i in range(96):
        gid = f"48{i + 100:03d}"
        b = base[i % 3]
        for j, (code, _) in enumerate(seg.FEATURES):
            if gid == "48195" and code == "acs_vacancy_rate":
                continue  # a missing feature: no segment
            v = b[j] * (1 + 0.05 * rng.standard_normal())
            moe = v * (0.9 if gid == "48194" and j == 0 else 0.02)  # 48194: CV far above 30%
            w.add(prov, geo_type="county", geo_id=gid, geo_vintage="census", metric_code=code, period_start=date(2020, 1, 1),
                  period_end=date(2024, 12, 31), period_label="2020-2024", value=v, moe=moe, unit="x", observation_type="estimate")


@pytest.fixture
def api(tmp_path):
    sid = build_fixture(tmp_path, _acs5)
    rep = seg.run(sid, tmp_path)
    return TestClient(create_app(tmp_path)), rep


def test_segment_run_without_acs5_explains_unavailability(tmp_path):
    sid = build_fixture(tmp_path)
    seg.run(sid, tmp_path)
    response = TestClient(create_app(tmp_path)).get(f"{API}/segments")
    assert response.status_code == 404
    error = response.json()["error"]
    assert error["code"] == "no_segments"
    assert "ACS 5-year" in error["message"]
    assert "scripts/ingest.py" in error["message"]


def test_segment_step_and_routes(api):
    c, rep = api
    county = rep["geo_types"]["county"]
    assert county["k"] == 3 and county["stable"] and county["n_without_segment"] == 1 and county["n_assigned_low_reliability"] == 1
    values = [s["medians"]["acs_median_home_value"] for s in county["segments"]]
    assert values == sorted(values)  # numbered by home value, lowest first
    # fitted_medians cover only the members the groups were fitted on; the low-reliability member is in exactly one segment.
    assert sum(s["members"] - s["fitted_members"] for s in county["segments"]) == 1
    for s in county["segments"]:
        assert s["fitted_medians"].keys() == s["medians"].keys()
        if s["members"] == s["fitted_members"]:
            assert s["fitted_medians"] == s["medians"]
    s = c.get(f"{API}/segments", params={"geo_type": "county"}).json()
    assert s["data"]["k"] == 3 and s["data"]["structure"] in ("strong", "reasonable") and s["attribution"]
    assert any("not a rating" in n for n in s["notes"])
    me = c.get(f"{API}/geographies/county/48100/segment", params={"peers": 5}).json()["data"]
    assert len(me["peers"]) == 5 and all(p["segment"] == me["segment"] for p in me["peers"])
    assert [p["distance"] for p in me["peers"]] == sorted(p["distance"] for p in me["peers"])
    flagged = c.get(f"{API}/geographies/county/48194/segment").json()
    assert flagged["data"]["fitted"] is False and any("assigned to the nearest group" in n for n in flagged["notes"])
    assert c.get(f"{API}/geographies/county/48195/segment").json()["error"]["code"] == "no_segment"
    assert c.get(f"{API}/segments", params={"as_of": "2025-12-31"}).json()["error"]["code"] == "no_data"
    assert c.get(f"{API}/segments", params={"geo_type": "state"}).status_code == 422
    missing_metro = c.get(f"{API}/segments", params={"geo_type": "metro"})
    assert missing_metro.status_code == 404
    assert "too few comparable markets" in missing_metro.json()["error"]["message"]


def test_segments_with_unknown_availability_are_hidden_for_any_as_of(api):
    import json
    c, _ = api
    run_path = next(c.app.state.store.data_dir.glob(f"processed/*/v{TRANSFORM_VERSION}/segments_run.json"))
    run = json.loads(run_path.read_text())
    run["available_from"] = None
    run_path.write_text(json.dumps(run))
    assert c.get(f"{API}/segments").status_code == 200
    r = c.get(f"{API}/segments", params={"as_of": "2099-01-01"})
    assert r.status_code == 404 and "unknown" in r.json()["error"]["message"]


def test_segments_are_reproducible(api, tmp_path):
    _, rep = api
    from backend.app.analytics.segments import run
    from pipelines.common.snapshot import current_snapshot
    again = run(current_snapshot(tmp_path), tmp_path)
    assert again["geo_types"]["county"]["segments"] == rep["geo_types"]["county"]["segments"]


def test_peer_robustness_separates_clear_peers_from_survey_noise():
    rng = np.random.default_rng(5)
    Z = np.vstack([np.zeros((1, 4)), rng.normal(0, 0.1, (5, 4)) + 0.0, rng.normal(3, 0.5, (200, 4))])  # 5 clear peers, then far markets
    peers = list(range(1, 6))
    clear = seg.peer_robustness(0, Z, np.zeros_like(Z), peers, None)
    assert np.allclose(clear, 1.0)  # no sampling error: the nearest set never changes
    small = seg.peer_robustness(0, Z, np.full_like(Z, 0.02), peers, None, seed=1)
    assert small.min() > 0.9
    # Errors as large as the whole spread: membership falls toward the base rate (5 of 205).
    noisy = seg.peer_robustness(0, Z, np.full_like(Z, 5.0), peers, None, seed=1)
    assert noisy.mean() < 0.3
    assert np.array_equal(seg.peer_robustness(0, Z, np.full_like(Z, 1.0), peers, None, seed=7),
                          seg.peer_robustness(0, Z, np.full_like(Z, 1.0), peers, None, seed=7))  # reproducible


def test_peer_robustness_in_route_and_legacy_segment_files(api, tmp_path):
    c, _ = api
    me = c.get(f"{API}/geographies/county/48100/segment", params={"peers": 5}).json()
    rob = me["data"]["peer_robustness"]
    assert rob["draws"] == seg.PEER_DRAWS and 0 <= rob["mean"] <= 1 and rob["pool"] == 95
    assert all(0 <= p["robustness"] <= 1 for p in me["data"]["peers"])
    assert c.get(f"{API}/geographies/county/48100/segment", params={"peers": 5}).json()["data"]["peers"] == me["data"]["peers"]
    assert any("robustness" in n for n in me["notes"])
    # A version 1 segment file has no standard errors: the route still answers, with robustness unknown.
    import duckdb

    from pipelines.build import output_dir
    from pipelines.common.snapshot import current_snapshot
    f = output_dir(tmp_path, current_snapshot(tmp_path)) / "segments.parquet"
    con = duckdb.connect()
    keep = [r[0] for r in con.execute(f"DESCRIBE SELECT * FROM '{f}'").fetchall() if not r[0].startswith("se_")]
    con.execute(f"COPY (SELECT {', '.join(keep)} FROM '{f}') TO '{f}.v1' (FORMAT parquet)")
    import os
    os.replace(f"{f}.v1", f)
    old = TestClient(create_app(tmp_path)).get(f"{API}/geographies/county/48100/segment", params={"peers": 5}).json()["data"]
    assert old["peer_robustness"] is None and all(p["robustness"] is None for p in old["peers"])

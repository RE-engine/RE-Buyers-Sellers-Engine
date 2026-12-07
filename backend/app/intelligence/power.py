"""Power of the expansion event study on real outcome panels (simulation; no event data involved).

Owner decision D1 (expansion event source) turns on how many announcements a source must supply before the event
study can see anything. This answers it empirically: random real geographies get a known synthetic shift from a
random event period onward, the unchanged `event_study` runs on the panel, and the share of trials with p < alpha
and the right sign is the detection rate. Effect 0 measures the false-positive rate (should be near alpha).

Every number this produces describes the method on simulated effects. None of it is a finding about any company,
place or announcement.
"""
import argparse
import json
from datetime import date
from pathlib import Path

import duckdb
import numpy as np

from backend.app.intelligence.expansion import event_study

# name -> (metric, geo_type, category, release_id or None, pre, post, period unit, synthetic effects in log points).
# Population moves far less than prices, so its effect grid is smaller.
PANELS = {
    "fhfa_metro_quarterly": ("fhfa_hpi_at_nsa", "metro", "quarterly", None, 4, 4, "quarters", [0, 0.01, 0.02, 0.05]),
    "pep_metro_v2019": ("pep_population", "metro", "", "pep_v2019", 2, 2, "years", [0, 0.0025, 0.005, 0.01]),
}


def load_panel(obs: Path, metric: str, geo_type: str, category: str, release_id: str | None,
               since: str | None = None, available_by: date | None = None) -> tuple[dict[str, np.ndarray], list[str]]:
    """geography -> log value by period (NaN where missing). One release_id keeps a single estimates vintage.
    available_by keeps only values from releases available on or before that date (strict `available_from`, as in
    every core route; unknown availability is excluded). First-publication timing is not enough: FHFA revises every
    quarter in each release, so a quarter first published before available_by but held only in a later release
    carries that later revision."""
    q = ("SELECT geo_id, period_label, value FROM read_parquet(?) WHERE metric_code = ? AND geo_type = ? "
         "AND category = ? AND value > 0" + (" AND release_id = ?" if release_id else "") +
         (" AND period_label >= ?" if since else "") +
         (" AND available_from IS NOT NULL AND available_from <= ?" if available_by else ""))
    args = [str(obs), metric, geo_type, category] + ([release_id] if release_id else []) + ([since] if since else []) + \
        ([available_by] if available_by else [])
    rows = duckdb.connect().execute(q, args).fetchall()
    periods = sorted({p for _, p, _ in rows})
    idx = {p: i for i, p in enumerate(periods)}
    panel: dict[str, np.ndarray] = {}
    for g, p, v in rows:
        panel.setdefault(g, np.full(len(periods), np.nan))[idx[p]] = np.log(float(v))
    return panel, periods


def simulate(panel: dict[str, np.ndarray], n_events: int, effects: list[float], pre: int, post: int, trials: int,
             alpha: float = 0.05, seed: int = 0, placebo_draws: int = 199) -> list[dict]:
    """For each trial draw n_events distinct geographies with a complete window and a random event period; the
    same draw is reused for every effect size (common random numbers), so differences across effects are not noise
    from different draws."""
    rng = np.random.default_rng(seed)
    T = len(next(iter(panel.values())))
    valid = {g: [t0 for t0 in range(pre + 1, T - post + 1) if np.isfinite(y[[t0 - 1 - pre, t0 - 1, t0 - 1 + post]]).all()]
             for g, y in panel.items()}
    eligible = sorted(g for g, ts in valid.items() if ts)
    if len(eligible) < n_events + 20:
        raise ValueError(f"panel has {len(eligible)} usable geographies; {n_events} events need at least {n_events + 20}")
    hits = {e: [] for e in effects}
    est = {e: [] for e in effects}
    for t in range(trials):
        geos = rng.choice(eligible, size=n_events, replace=False)
        events = [(str(g), int(rng.choice(valid[g]))) for g in geos]
        for e in effects:
            p = dict(panel)
            for g, t0 in events:
                p[g] = panel[g].copy()
                p[g][t0:] += e  # synthetic level shift from the event period onward
            r = event_study(p, events, pre, post, placebo_draws=placebo_draws, seed=seed * 7919 + t, min_events=1)
            if r.mean_abnormal is None:
                continue
            est[e].append(r.mean_abnormal)
            hits[e].append(r.p_value < alpha and (e == 0 or np.sign(r.mean_abnormal) == np.sign(e)))
    out = []
    for e in effects:
        a = np.array(est[e])
        out.append({"n_events": n_events, "effect": e, "trials": len(a),
                    "detection_rate": float(np.mean(hits[e])) if hits[e] else None,
                    "mean_estimate": float(a.mean()) if len(a) else None,
                    "bias": float(a.mean() - e) if len(a) else None,
                    "sd_estimate": float(a.std(ddof=1)) if len(a) > 1 else None})
    return out


def run(obs: Path, grid: list[int], trials: int, seed: int) -> dict:
    report = {"kind": "simulation", "seed": seed, "trials": trials, "alpha": 0.05, "panels": {}}
    for name, (metric, gt, cat, rel, pre, post, unit, effects) in PANELS.items():
        panel, periods = load_panel(obs, metric, gt, cat, rel, since="2000Q1" if cat == "quarterly" else None)
        rows = [r for n in grid for r in simulate(panel, n, effects, pre, post, trials, seed=seed)]
        report["panels"][name] = {"metric": metric, "geo_type": gt, "release_id": rel, "pre": pre, "post": post,
                                  "unit": unit, "geographies": len(panel), "periods": [periods[0], periods[-1]],
                                  "results": rows}
    return report


def to_markdown(report: dict) -> str:
    lines = []
    for name, p in report["panels"].items():
        effects = sorted({r["effect"] for r in p["results"]})
        lines += [f"**{name}**: `{p['metric']}` ({p['geographies']} {p['geo_type']}s, {p['periods'][0]}–{p['periods'][1]}), "
                  f"change over {p['post']} {p['unit']} after the event against {p['pre']} {p['unit']} of pre-period matching.", "",
                  "| Events | " + " | ".join("no effect (false positives)" if e == 0 else f"+{e * 100:g}% (log {e:g})" for e in effects) + " |",
                  "|---|" + "---|" * len(effects)]
        for n in sorted({r["n_events"] for r in p["results"]}):
            cells = {r["effect"]: r for r in p["results"] if r["n_events"] == n}
            lines.append(f"| {n} | " + " | ".join(f"{cells[e]['detection_rate']:.0%}" for e in effects) + " |")
        sd = {r["n_events"]: r["sd_estimate"] for r in p["results"] if r["effect"] == 0}
        lines += ["", "Spread of the estimate under no effect (SD, percent): " +
                  ", ".join(f"{n} events {v * 100:.2f}" for n, v in sorted(sd.items())), ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    from pipelines.common.snapshot import current_snapshot
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data-dir", type=Path, default=Path("data"))
    ap.add_argument("--snapshot")
    ap.add_argument("--trials", type=int, default=200)
    ap.add_argument("--seed", type=int, default=20261205)
    ap.add_argument("--grid", default="10,20,40,80")
    ap.add_argument("--json", type=Path, help="also write the full report here")
    a = ap.parse_args(argv)
    snap = a.snapshot or current_snapshot(a.data_dir)
    obs = a.data_dir / "processed" / snap / "v1" / "observations.parquet"
    report = run(obs, [int(x) for x in a.grid.split(",")], a.trials, a.seed)
    report["snapshot_id"] = snap
    if a.json:
        a.json.write_text(json.dumps(report, indent=2))
    print(f"Simulation on {snap}, seed {a.seed}, {a.trials} trials per cell, alpha 0.05\n")
    print(to_markdown(report))


if __name__ == "__main__":
    main()

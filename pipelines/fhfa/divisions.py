"""Parent metro indexes for CBSAs that FHFA publishes only as metropolitan divisions.

FHFA publishes no index for the 2023 CBSAs split into metropolitan divisions (New York, Los Angeles, Chicago,
Dallas, Washington and others): only one series per division. Leaving them out drops most of the largest housing
markets from metro rankings, momentum signals, forecasts and the expansion event study.

The parent is derived from its divisions, never from a partial set: for each quarter the parent's log change is the
weighted mean of its divisions' log changes, over the latest run in which every division is published. The chain starts
at the weighted geometric mean of the division levels; with fixed weights the chain telescopes, so every level equals
that geometric mean and the parent keeps FHFA's own base period (100 wherever every division is 100), making it
comparable with the published metros in rankings and maps. Weights are fixed: each division's share of owner-occupied housing units (ACS 5-year
households times homeownership rate), from the earliest ACS 5-year release in the snapshot that covers every member
county. Fixed shares keep the chain free of compositional jumps; the earliest release keeps later information out
of the weights as far as the snapshot allows. Rows are `observation_type = derived` and flagged
`derived_from_metropolitan_divisions` and `division_weights:<release>`; they are not an FHFA publication.
"""
import math
from datetime import timedelta

from pipelines.common.observations import ObservationWriter, Provenance


def owner_unit_weights(con, parents: dict[str, dict[str, set[str]]]) -> dict[str, tuple[dict[str, float], str]]:
    """parent CBSA -> ({division: weight}, ACS release). Parents whose counties no ACS 5-year release covers are absent."""
    rows = con.execute("""SELECT h.release_id, h.geo_id, h.value * r.value / 100 FROM observations h JOIN observations r
                          ON r.geo_type = h.geo_type AND r.geo_id = h.geo_id AND r.release_id = h.release_id
                          AND r.metric_code = 'acs_homeownership_rate' AND r.category = ''
                          WHERE h.geo_type = 'county' AND h.product = 'acs5' AND h.metric_code = 'acs_households'
                          AND h.category = '' AND h.value IS NOT NULL AND r.value IS NOT NULL""").fetchall()
    by_release: dict[str, dict[str, float]] = {}
    for rel, gid, v in rows:
        by_release.setdefault(rel, {})[gid] = v
    order = sorted(by_release, key=lambda r: (int("".join(ch for ch in r.split("_")[1] if ch.isdigit())[:4] or 0), r))
    out = {}
    for parent, divs in parents.items():
        counties = set().union(*divs.values())
        rel = next((r for r in order if counties <= by_release[r].keys()), None)
        if rel is None:
            continue
        units = {d: sum(by_release[rel][c] for c in cs) for d, cs in divs.items()}
        total = sum(units.values())
        if total > 0:
            out[parent] = ({d: u / total for d, u in units.items()}, rel)
    return out


def derive(series: dict[tuple[str, str], dict[str, dict[tuple[int, int], float | None]]], parents: dict[str, dict[str, set[str]]],
           weights: dict[str, tuple[dict[str, float], str]], periods: dict[tuple[int, int, str], tuple], lag: timedelta,
           prov: Provenance, w: ObservationWriter, published: set[tuple[str, str, str]] = frozenset()) -> dict:
    """series[(metric, frequency)][division][(year, period)] = index; periods[(year, period, frequency)] = (start, end,
    label). `published` holds (metro, metric, frequency) series FHFA publishes itself; those are left alone. Writes parent
    rows and returns what was derived and what was not, with the reason."""
    derived, skipped = {}, {}
    for (metric, freq), by_div in sorted(series.items()):
        for parent, divs in sorted(parents.items()):
            if (parent, metric, freq) in published:
                continue  # FHFA publishes the parent itself: never replaced by a derivation
            key = f"{parent}:{metric}:{freq}"  # one derivation per metric and frequency
            if parent not in weights:
                skipped[key] = "no_acs5_weights"
                continue
            if not set(divs) <= set(by_div):
                skipped[key] = "division_not_published"
                continue
            share, rel = weights[parent]
            common = sorted(set.intersection(*[{k for k, v in by_div[d].items() if v and v > 0} for d in divs]))
            if not common:
                skipped[key] = "no_common_period"
                continue
            run = [common[-1]]  # the latest unbroken run of periods in which every division is published
            for k in reversed(common[:-1]):
                if _step(k, freq) != run[0]:
                    break
                run.insert(0, k)
            if len(run) < 2:
                skipped[key] = "no_common_run"
                continue
            level = sum(share[d] * math.log(by_div[d][run[0]]) for d in divs)  # FHFA's base period, not a new one
            for i, k in enumerate(run):
                if i:
                    prev = run[i - 1]
                    level += sum(share[d] * (math.log(by_div[d][k]) - math.log(by_div[d][prev])) for d in divs)
                start, end, label = periods[(*k, freq)]
                w.add(prov, geo_type="metro", geo_id=parent, geo_vintage="cbsa2023", metric_code=metric, category=freq,
                      period_start=start, period_end=end, period_label=label, value=round(math.exp(level), 6), unit="index",
                      observation_type="derived", first_available_from=end + lag,
                      flags=["revised_vintage_values", "derived_from_metropolitan_divisions", f"division_weights:{rel}"])
            derived[key] = {"divisions": len(divs), "from": periods[(*run[0], freq)][2],
                                             "to": periods[(*run[-1], freq)][2], "weights_release": rel,
                                             "weights": {d: round(s, 4) for d, s in sorted(share.items())}}
    return {"derived": derived, "not_derived": skipped}


def _step(k: tuple[int, int], freq: str) -> tuple[int, int]:
    """The period after k."""
    y, p = k
    n = 4 if freq == "quarterly" else 12
    return (y + 1, 1) if p == n else (y, p + 1)

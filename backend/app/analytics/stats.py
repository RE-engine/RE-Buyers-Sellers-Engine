"""Pure statistical helpers (configs/metrics.yaml conventions, configs/quality.yaml reliability rules).

Every function returns None for an undefined result; callers attach the missing reason. Nothing returns 0 for
missing input. MOEs are at the ACS 90% level (z = 1.645).
"""
import math

Z90 = 1.645


def growth_rate(current: float | None, previous: float | None) -> float | None:
    if current is None or previous is None or previous == 0:
        return None
    return 100.0 * (current - previous) / previous


def share(numerator: float | None, denominator: float | None) -> float | None:
    if numerator is None or denominator is None or denominator == 0:
        return None
    return 100.0 * numerator / denominator


def ratio(numerator: float | None, denominator: float | None) -> float | None:
    if numerator is None or denominator is None or denominator == 0:
        return None
    return numerator / denominator


def moe_sum(moes: list[float | None]) -> float | None:
    """Approximate MOE of a sum of disjoint components (flag moe_approximate)."""
    if not moes or any(m is None for m in moes):
        return None
    return math.sqrt(sum(m * m for m in moes))


def moe_proportion(num: float | None, den: float | None, moe_num: float | None, moe_den: float | None) -> tuple[float | None, bool]:
    """MOE of a proportion (0-1 scale) and whether the ratio fallback was used (negative radicand)."""
    if None in (num, den, moe_num, moe_den) or den <= 0:
        return None, False
    r = num / den
    rad = moe_num**2 - r * r * moe_den**2
    if rad < 0:
        return math.sqrt(moe_num**2 + r * r * moe_den**2) / den, True
    return math.sqrt(rad) / den, False


def moe_ratio(num: float | None, den: float | None, moe_num: float | None, moe_den: float | None) -> float | None:
    if None in (num, den, moe_num, moe_den) or den <= 0:
        return None
    r = num / den
    return math.sqrt(moe_num**2 + r * r * moe_den**2) / den


def moe_percent_change(cur: float | None, prev: float | None, moe_cur: float | None, moe_prev: float | None) -> float | None:
    m = moe_ratio(cur, prev, moe_cur, moe_prev)
    return None if m is None else 100.0 * m


def cv(estimate: float | None, moe: float | None) -> float | None:
    if estimate is None or moe is None or estimate == 0:
        return None
    return (moe / Z90) / abs(estimate) * 100.0


def reliability(estimate: float | None, moe: float | None) -> str | None:
    """Proposed bands (quality.yaml, not approved for display policy)."""
    c = cv(estimate, moe)
    if c is None:
        return None
    return "reliable" if c <= 15 else "use_caution" if c <= 30 else "unreliable"


def significant_difference(a: float | None, b: float | None, moe_a: float | None, moe_b: float | None) -> bool | None:
    """Census 90% test for a difference of independent estimates: |a - b| > sqrt(moe_a^2 + moe_b^2)."""
    if None in (a, b, moe_a, moe_b):
        return None
    return abs(a - b) > math.sqrt(moe_a**2 + moe_b**2)


def median(values: list[float]) -> float | None:
    if not values:
        return None
    v = sorted(values)
    n = len(v)
    return v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2.0

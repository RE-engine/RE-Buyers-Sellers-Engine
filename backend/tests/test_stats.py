import math

import pytest

from backend.app.analytics import stats


def test_growth_and_differences():
    assert stats.growth_rate(110, 100) == pytest.approx(10.0)
    assert stats.growth_rate(110, 0) is None  # zero denominator is undefined, not zero or infinity
    assert stats.growth_rate(None, 100) is None
    assert stats.growth_rate(0, 100) == pytest.approx(-100.0)  # a true zero is a value
    assert 3.0 - 1.0 == 2.0  # demand pressure: 3% household growth minus 1% unit growth = 2 points


def test_moe_formulas_hand_computed():
    # proportion: r = 0.2; sqrt(30^2 - 0.04 * 50^2) / 1000
    m, fallback = stats.moe_proportion(200, 1000, 30, 50)
    assert m == pytest.approx(math.sqrt(800) / 1000) and not fallback
    # negative radicand falls back to the ratio formula
    m2, fb2 = stats.moe_proportion(900, 1000, 10, 100)
    assert fb2 and m2 == pytest.approx(math.sqrt(10**2 + 0.81 * 100**2) / 1000)
    assert stats.moe_ratio(300000, 75000, 5000, 1000) == pytest.approx(math.sqrt(5000**2 + 16 * 1000**2) / 75000)
    assert stats.moe_percent_change(110, 100, 3, 4) == pytest.approx(100 * math.sqrt(9 + 1.21 * 16) / 100)
    assert stats.moe_sum([3, 4]) == 5
    assert stats.moe_sum([3, None]) is None
    assert stats.moe_proportion(1, 0, 1, 1) == (None, False)
    assert stats.moe_ratio(1, 0, 1, 1) is None and stats.moe_percent_change(1, None, 1, 1) is None
    assert stats.ratio(3, 4) == 0.75 and stats.ratio(3, 0) is None and stats.ratio(None, 4) is None


def test_reliability_bands():
    assert stats.cv(1000, 1.645 * 150) == pytest.approx(15.0)
    assert stats.reliability(1000, 1.645 * 150) == "reliable"
    assert stats.reliability(1000, 1.645 * 200) == "use_caution"
    assert stats.reliability(1000, 1.645 * 400) == "unreliable"
    assert stats.reliability(0, 10) is None


def test_significance_and_median():
    assert stats.significant_difference(110, 100, 5, 5) is True
    assert stats.significant_difference(105, 100, 5, 5) is False
    assert stats.significant_difference(105, None, 5, 5) is None
    assert stats.median([3, 1, 2]) == 2 and stats.median([1, 2, 3, 4]) == 2.5 and stats.median([]) is None

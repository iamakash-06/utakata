from __future__ import annotations

from collections import Counter

import pytest
from hypothesis import given
from hypothesis import strategies as st

from utakata.survival import HOUR, bootstrap, hours, kaplan_meier


def brute_force(obs: list[tuple[int, bool]], day: float) -> float:
    """The product-limit estimate written out the slow way, line by line."""
    s = 1.0
    for t in sorted({a for a, died in obs if died}):
        if t * HOUR > day:
            break
        at_risk = sum(1 for a, _ in obs if a >= t)
        deaths = sum(1 for a, died in obs if a == t and died)
        s *= 1 - deaths / at_risk
    return s


_OBS = st.lists(st.tuples(st.integers(0, 2000), st.booleans()), min_size=1, max_size=60)


@given(_OBS, st.floats(0, 2000 * HOUR))
def test_matches_brute_force(obs, day) -> None:
    curve = kaplan_meier(Counter(obs))
    assert curve.lines == len(obs)
    if day > curve.follow_up:
        assert curve.at(day) is None
    else:
        assert curve.at(day) == pytest.approx(brute_force(obs, day))


@given(_OBS)
def test_curve_is_non_increasing_and_median_is_where_it_crosses_half(obs) -> None:
    curve = kaplan_meier(Counter(obs))
    assert all(a >= b for a, b in zip(curve.survival, curve.survival[1:], strict=False))
    median = curve.median()
    if median is None:
        assert all(s > 0.5 for s in curve.survival)
    else:
        assert curve.at(median) is not None and curve.at(median) <= 0.5
        earlier = [s for t, s in zip(curve.times, curve.survival, strict=True) if t < median]
        assert all(s > 0.5 for s in earlier)


def test_textbook_example_with_censoring() -> None:
    # Six lines: deaths at 1, 2, 2, 4 hours; censored at 3 and 5.
    curve = kaplan_meier(
        Counter([(1, True), (2, True), (2, True), (3, False), (4, True), (5, False)])
    )
    assert curve.at(1 * HOUR) == pytest.approx(5 / 6)
    assert curve.at(2 * HOUR) == pytest.approx(0.5)
    assert curve.at(4 * HOUR) == pytest.approx(0.25)
    assert curve.median() == pytest.approx(2 * HOUR)
    assert curve.at(6 * HOUR) is None  # beyond the follow-up
    assert curve.deaths == 4


def test_ties_deaths_before_censoring() -> None:
    curve = kaplan_meier(Counter({(5, True): 1, (5, False): 1}))
    assert curve.at(5 * HOUR) == pytest.approx(0.5)


def test_median_not_reached_and_empty() -> None:
    assert kaplan_meier(Counter({(10, False): 5, (3, True): 1})).median() is None
    empty = kaplan_meier(Counter())
    assert empty.lines == 0 and empty.at(0) is None and empty.median() is None
    assert kaplan_meier(Counter({(1, True): 0})).lines == 0


def test_hours_clamps_a_backwards_clock() -> None:
    assert hours(100, 7300) == (2, False)
    assert hours(7300, 100) == (0, True)


def test_bootstrap_is_seeded_and_brackets_the_estimate() -> None:
    clusters = [Counter({(24 * i, True): 10}) for i in range(1, 30)] + [
        Counter({(24 * 60, False): 10}) for _ in range(10)
    ]
    one = bootstrap(clusters, days=[7, 30], resamples=100, seed=1)
    two = bootstrap(clusters, days=[7, 30], resamples=100, seed=1)
    assert one == two
    assert one is not None
    merged: Counter = Counter()
    for c in clusters:
        merged.update(c)
    median = kaplan_meier(merged).median()
    assert one.median.low is not None and one.median.high is not None
    assert one.median.low <= median <= one.median.high
    assert set(one.at) == {7, 30}


def test_bootstrap_whole_commits_widen_the_interval() -> None:
    # The same 400 lines, either as 400 one-line commits or as 4 commits of 100 lines.
    def clusters(size: int) -> list[Counter]:
        out = []
        for i in range(400 // size):
            age = 24 * (5 if i % 2 else 50)
            out.append(Counter({(age, True): size}))
        return out

    small = bootstrap(clusters(1), days=[20], resamples=200, seed=0)
    big = bootstrap(clusters(100), days=[20], resamples=200, seed=0)
    assert small is not None and big is not None
    width = lambda b: b.at[20].high - b.at[20].low  # noqa: E731
    assert width(big) > 3 * width(small)


def test_bootstrap_not_reached_and_nothing_to_do() -> None:
    clusters = [Counter({(100, False): 5}), Counter({(1, True): 1})]
    result = bootstrap(clusters, days=[1], resamples=50, seed=0)
    assert result is not None and result.median.high is None
    assert bootstrap([], days=[1]) is None
    assert bootstrap(clusters, days=[1], resamples=0) is None


@given(_OBS, st.floats(0, 2100 * HOUR))
def test_at_risk_counts_lines_followed_that_long(obs, day) -> None:
    curve = kaplan_meier(Counter(obs))
    assert curve.at_risk(day) == sum(1 for a, _ in obs if a * HOUR >= day - 1e-9)


def test_difference_interval_can_exclude_zero_while_separate_intervals_overlap() -> None:
    from utakata.survival import difference

    a = [
        Counter({(24 * 30, True): 1}) if i < 112 else Counter({(24 * 200, False): 1})
        for i in range(200)
    ]
    b = [
        Counter({(24 * 30, True): 1}) if i < 88 else Counter({(24 * 200, False): 1})
        for i in range(200)
    ]
    one = bootstrap(a, days=[90], resamples=1000, seed=3)
    two = bootstrap(b, days=[90], resamples=1000, seed=4)
    assert one is not None and two is not None
    assert one.at[90].high >= two.at[90].low  # the separate intervals overlap
    gap = difference(a, b, days=[90], resamples=1000, seed=5)
    assert gap is not None
    assert gap.at[90].high < 0  # but the difference itself excludes zero
    assert gap.median is None  # b's median is never reached
    assert difference([], b, days=[90]) is None


def test_difference_of_medians_when_both_are_reached() -> None:
    from utakata.survival import difference

    a = [Counter({(24 * 5, True): 1}) for _ in range(20)]
    b = [Counter({(24 * 50, True): 1}) for _ in range(20)]
    gap = difference(a, b, days=[1], resamples=50, seed=0)
    assert gap is not None and gap.median is not None
    assert gap.median.low == gap.median.high == -45.0

"""Formula checks independent of B-03 matching and its time windows."""
from math import sqrt

import pytest

from pthoven_analysis.tempo_contracts import TempoInterval, TempoPolicy
from pthoven_analysis.tempo_metrics import compute_tempo_metrics


def calculate(durations, distances=None, policy=None):
    intervals = []
    expected = actual = 0
    for i, duration in enumerate(durations):
        q = distances[i] if distances else 1
        intervals.append(TempoInterval(
            start_note_ids=[f"n{i}"], end_note_ids=[f"n{i+1}"],
            start_event_id=f"e{i}", end_event_id=f"e{i+1}",
            quarter_distance=q, expected_start_ms=expected, expected_end_ms=expected + 1000*q,
            observed_start_ms=actual, observed_end_ms=actual + duration,
            expected_ioi_ms=1000*q, observed_ioi_ms=duration,
            normalized_ioi_ratio=duration / (1000*q), local_bpm=60000*q / duration,
            evaluable=True, reason_codes=[], evidence_refs=["synthetic"],
        ))
        actual += duration
        expected += 1000*q
    return compute_tempo_metrics(60, len(intervals)+1, intervals, policy or TempoPolicy())


@pytest.mark.parametrize("duration,bpm", [(1000, 60), (800, 75), (1200, 50), (400, 150)])
def test_constant_rate(duration, bpm):
    m = calculate([duration]*5)
    assert m.estimated_bpm == bpm
    assert m.bpm_delta == bpm - 60
    assert m.bpm_absolute_error == abs(bpm - 60)
    assert m.tempo_error_ratio == abs(bpm - 60)/60
    assert m.tempo_accuracy_ratio == max(0, 1 - abs(bpm - 60)/60)
    assert m.normalized_ioi_mean == duration/1000
    assert m.normalized_ioi_stddev == m.tempo_cv == 0
    assert m.tempo_stability_ratio == 1
    assert m.measurement_status == "available"


def test_population_and_distance_weighting():
    m = calculate([800, 1200, 900, 1100])
    assert m.estimated_bpm == 60
    assert m.normalized_ioi_mean == 1
    assert m.normalized_ioi_stddev == pytest.approx(sqrt(0.1/4))
    assert m.tempo_stability_ratio == pytest.approx(1-sqrt(0.1/4))
    assert m.measurement_status == "limited"
    m = calculate([500, 1250, 2250], [0.5, 1, 2])
    assert m.estimated_bpm == 52.5
    assert m.total_quarter_distance == 3.5
    assert m.total_observed_ms == 4000
    assert m.normalized_ioi_mean == 1.125
    assert m.tempo_cv == pytest.approx(sqrt(2 * 0.125**2 / 3) / 1.125)


def test_mixed_rhythm_normalization():
    m = calculate([550, 275, 1100, 2200], [0.5, 0.25, 1, 2])
    assert m.tempo_stability_ratio == 1
    assert m.estimated_bpm == pytest.approx(60/1.1)


@pytest.mark.parametrize("count", range(6))
def test_thresholds(count):
    m = calculate([1000]*count)
    assert (m.estimated_bpm is None) == (count < 2)
    assert (m.tempo_accuracy_ratio is None) == (count < 2)
    assert (m.normalized_ioi_mean is None) == (count == 0)
    assert (m.normalized_ioi_stddev is None) == (count < 3)
    assert (m.tempo_cv is None) == (count < 3)
    assert (m.tempo_stability_ratio is None) == (count < 3)
    assert m.tempo_coverage_ratio == (1 if count else None)
    assert ("LOW_INTERVAL_COUNT" in m.reason_codes) == (count < 5)


def test_versioned_policy():
    policy = TempoPolicy(policy_version="custom", min_bpm_interval_count=1,
                         min_stability_interval_count=2, recommended_interval_count=2,
                         accuracy_penalty=2, stability_penalty=3)
    m = calculate([900, 1100], policy=policy)
    assert m.tempo_stability_ratio == pytest.approx(0.7)
    assert calculate([800], policy=policy).tempo_accuracy_ratio == 0.5
    with pytest.raises(ValueError):
        TempoPolicy(min_stability_interval_count=6)

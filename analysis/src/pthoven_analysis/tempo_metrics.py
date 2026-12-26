"""Raw duration-weighted tempo and unweighted normalized interval variability."""
from math import fsum
from statistics import pstdev

from .tempo_contracts import TempoInterval, TempoMetrics, TempoPolicy


def compute_tempo_metrics(target_bpm: float, group_count: int,
                          intervals: list[TempoInterval], policy: TempoPolicy) -> TempoMetrics:
    if len(intervals) != max(0, group_count - 1):
        raise ValueError("MISSING_TEMPO_INTERVALS")
    run = longest = 0
    valid = []
    for item in intervals:
        if item.evaluable:
            valid.append(item)
            run += 1
            longest = max(run, longest)
        else:
            run = 0
    count = len(valid)
    distance = fsum(i.quarter_distance for i in valid)
    elapsed = fsum(i.observed_ioi_ms for i in valid)
    ratios = [i.normalized_ioi_ratio for i in valid]
    mean = fsum(ratios) / count if count else None
    reasons = []
    bpm = delta = absolute = relative = accuracy = None
    stddev = cv = stability = None
    if count >= policy.min_bpm_interval_count:
        bpm = 60000 * distance / elapsed
        delta = bpm - target_bpm
        absolute = abs(delta)
        relative = absolute / target_bpm
        accuracy = max(0.0, 1 - policy.accuracy_penalty * relative)
    else:
        reasons.append("INSUFFICIENT_BPM_INTERVALS")
    if count >= policy.min_stability_interval_count:
        stddev = pstdev(ratios)
        cv = stddev / mean
        stability = max(0.0, 1 - policy.stability_penalty * cv)
    else:
        reasons.append("INSUFFICIENT_STABILITY_INTERVALS")
    if count < policy.recommended_interval_count:
        reasons.append("LOW_INTERVAL_COUNT")
    if count < len(intervals):
        reasons.append("PARTIAL_COVERAGE")
    if not intervals:
        reasons.append("NO_EXPECTED_INTERVALS")
    status = "limited" if reasons else "available"
    return TempoMetrics(
        target_bpm=target_bpm, estimated_bpm=bpm, bpm_delta=delta,
        bpm_absolute_error=absolute, tempo_error_ratio=relative,
        tempo_accuracy_ratio=accuracy, normalized_ioi_mean=mean,
        normalized_ioi_stddev=stddev, tempo_cv=cv, tempo_stability_ratio=stability,
        total_quarter_distance=distance, total_observed_ms=elapsed,
        expected_onset_group_count=group_count, expected_interval_count=len(intervals),
        valid_interval_count=count, excluded_interval_count=len(intervals) - count,
        longest_valid_run_count=longest,
        tempo_coverage_ratio=count / len(intervals) if intervals else None,
        measurement_status="unavailable" if bpm is None else status, reason_codes=reasons,
    )

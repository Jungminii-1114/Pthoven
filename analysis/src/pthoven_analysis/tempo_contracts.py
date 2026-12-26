"""Versioned fixed-quarter tempo sidecar. No fields are added to Snapshot v1."""
from math import isclose
from typing import Literal

from pydantic import Field, FiniteFloat, model_validator

from .contracts import Contract, Counter, EvidenceType, Milliseconds, PositiveBPM, Text


class TempoPolicy(Contract):
    policy_version: Text = "tempo-policy.v1"
    min_bpm_interval_count: int = Field(default=2, ge=1)
    min_stability_interval_count: int = Field(default=3, ge=2)
    recommended_interval_count: int = Field(default=5, ge=2)
    accuracy_penalty: FiniteFloat = Field(default=1.0, gt=0)
    stability_penalty: FiniteFloat = Field(default=1.0, gt=0)

    @model_validator(mode="after")
    def check_thresholds(self):
        if not (self.min_bpm_interval_count <= self.min_stability_interval_count
                <= self.recommended_interval_count):
            raise ValueError("INVALID_TEMPO_THRESHOLDS")
        return self


class TempoInterval(Contract):
    start_note_ids: list[Text] = Field(min_length=1)
    end_note_ids: list[Text] = Field(min_length=1)
    start_event_id: Text | None
    end_event_id: Text | None
    quarter_distance: FiniteFloat = Field(gt=0)
    expected_start_ms: Milliseconds
    expected_end_ms: Milliseconds
    observed_start_ms: Milliseconds | None
    observed_end_ms: Milliseconds | None
    expected_ioi_ms: Milliseconds
    observed_ioi_ms: FiniteFloat | None
    normalized_ioi_ratio: FiniteFloat | None
    local_bpm: FiniteFloat | None
    evaluable: bool
    reason_codes: list[Text]
    evidence_refs: list[Text]

    @model_validator(mode="after")
    def check_interval(self):
        if self.expected_ioi_ms != self.expected_end_ms - self.expected_start_ms:
            raise ValueError("EXPECTED_IOI_MISMATCH")
        duration = None
        if self.observed_start_ms is not None and self.observed_end_ms is not None:
            duration = self.observed_end_ms - self.observed_start_ms
        if duration != self.observed_ioi_ms or self.evaluable == bool(self.reason_codes):
            raise ValueError("INVALID_INTERVAL_EVIDENCE")
        if self.evaluable:
            if (duration is None or duration <= 0 or self.expected_ioi_ms <= 0
                    or not self.start_event_id or not self.end_event_id
                    or len(self.start_note_ids) != 1 or len(self.end_note_ids) != 1
                    or self.normalized_ioi_ratio != duration / self.expected_ioi_ms
                    or self.local_bpm != 60000 * self.quarter_distance / duration):
                raise ValueError("INVALID_TEMPO_INTERVAL")
        elif self.local_bpm is not None or self.normalized_ioi_ratio is not None:
            raise ValueError("EXCLUDED_INTERVAL_HAS_METRICS")
        return self


class TempoMetrics(Contract):
    target_bpm: PositiveBPM
    estimated_bpm: FiniteFloat | None
    bpm_delta: FiniteFloat | None
    bpm_absolute_error: FiniteFloat | None
    tempo_error_ratio: FiniteFloat | None
    tempo_accuracy_ratio: FiniteFloat | None
    normalized_ioi_mean: FiniteFloat | None
    normalized_ioi_stddev: FiniteFloat | None
    tempo_cv: FiniteFloat | None
    tempo_stability_ratio: FiniteFloat | None
    total_quarter_distance: FiniteFloat
    total_observed_ms: Milliseconds
    expected_onset_group_count: Counter
    expected_interval_count: Counter
    valid_interval_count: Counter
    excluded_interval_count: Counter
    longest_valid_run_count: Counter
    tempo_coverage_ratio: FiniteFloat | None
    measurement_status: Literal["available", "limited", "unavailable"]
    reason_codes: list[Text]


class TempoEvaluationResult(Contract):
    schema_version: Literal["tempo-evaluation.v1"] = "tempo-evaluation.v1"
    formula_version: Literal["tempo-metrics.v1"] = "tempo-metrics.v1"
    snapshot_ref: Text
    alignment_ref: Text
    quality_ref: Text
    session_id: Text
    attempt_id: Text
    exercise_ref: Text
    clock_id: Text
    evidence_type: EvidenceType | None
    contact_verified: Literal[False] = False
    policy: TempoPolicy
    intervals: list[TempoInterval]
    metrics: TempoMetrics

    @model_validator(mode="after")
    def validate_chain(self):
        for i, item in enumerate(self.intervals):
            if not isclose(item.expected_ioi_ms, 60000 * item.quarter_distance /
                           self.metrics.target_bpm, abs_tol=1e-6):
                raise ValueError("TEMPO_TARGET_MISMATCH")
            if i:
                prev = self.intervals[i - 1]
                if (prev.end_note_ids != item.start_note_ids
                        or prev.expected_end_ms != item.expected_start_ms
                        or prev.observed_end_ms != item.observed_start_ms
                        or prev.end_event_id != item.start_event_id):
                    raise ValueError("BROKEN_TEMPO_CHAIN")
        return self

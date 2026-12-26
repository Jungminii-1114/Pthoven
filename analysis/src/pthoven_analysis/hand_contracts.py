"""Sidecar contracts. Hand names always refer to the player's anatomy."""
from typing import Literal

from pydantic import Field, FiniteFloat, model_validator

from .contracts import (
    AlignmentLabel, Contract, Counter, EvidenceType, EvaluationWindow,
    Milliseconds, Text,
)

Hand = Literal["left", "right"]


class Assignment(Contract):
    note_id: Text
    expected_hand: Hand | None
    source: Text


class Observation(Contract):
    event_id: Text
    track_id: Text
    observed_hand: Hand | None
    evidence_refs: list[Text] = Field(min_length=1)
    reasons: list[Text] = Field(default_factory=list)
    handedness_score: FiniteFloat | None = Field(default=None, ge=0, le=1)


class Gap(EvaluationWindow):
    reasons: list[Text] = Field(min_length=1)


class HandQuality(Contract):
    quality_id: Text
    usable_intervals: list[EvaluationWindow]
    unknown_intervals: list[Gap]
    evidence_refs: list[Text] = Field(min_length=1)


class HandInputs(Contract):
    schema_version: Literal["hand-inputs.v1"]
    session_id: Text
    attempt_id: Text
    clock_id: Text
    exercise_ref: Text
    alignment_ref: Text
    session_quality_ref: Text
    command_epoch: Counter
    calibration_version: Counter
    geometry_version: Counter
    config_version: Counter
    assignment_version: Text
    quality_policy_version: Text
    identity_policy_version: Text
    assignments: list[Assignment]
    observations: list[Observation]
    quality: dict[Hand, HandQuality]

    @model_validator(mode="after")
    def unique_keys(self):
        if len({a.note_id for a in self.assignments}) != len(self.assignments):
            raise ValueError("DUPLICATE_HAND_ASSIGNMENT")
        if len({o.event_id for o in self.observations}) != len(self.observations):
            raise ValueError("DUPLICATE_HAND_OBSERVATION")
        return self


class HandNote(Contract):
    note_id: Text
    event_id: Text | None
    expected_hand: Hand | None
    observed_hand: Hand | None
    window: EvaluationWindow
    original_classification: AlignmentLabel
    observable: bool | None
    pitch: Literal["matched", "wrong", "missed"] | None
    compliance: Literal["correct", "wrong_hand", "unmeasured", "not_applicable"]
    strict_success: bool | None
    signed_error_ms: FiniteFloat | None
    reasons: list[Text]
    evidence_refs: list[Text]


class HandMetrics(Contract):
    expected_note_count: Counter
    observable_note_count: Counter | None
    evaluable_note_count: Counter
    excluded_note_count: Counter
    matched_note_count: Counter | None
    wrong_note_count: Counter | None
    missed_note_count: Counter | None
    pitch_accuracy_ratio: FiniteFloat | None
    timing_sample_count: Counter
    timing_mae_ms: Milliseconds | None
    timing_bias_ms: FiniteFloat | None
    input_count: Counter
    identified_count: Counter
    correct_hand_count: Counter | None
    wrong_hand_count: Counter | None
    hand_compliance_ratio: FiniteFloat | None
    hand_identification_coverage_ratio: FiniteFloat | None
    strict_sample_count: Counter
    strict_success_count: Counter | None
    strict_hand_accuracy_ratio: FiniteFloat | None
    observation_coverage_ratio: FiniteFloat | None
    evaluation_coverage_ratio: FiniteFloat | None
    denominators: dict[Text, Counter]
    exclusions: dict[Text, dict[Text, list[Text]]]
    reasons: list[Text]


class HandEvaluationResult(Contract):
    schema_version: Literal["hand-evaluation.v1"]
    formula_version: Literal["hand-metrics.v1"]
    snapshot_ref: Text
    evidence_type: EvidenceType | None
    contact_verified: Literal[False]
    inputs: HandInputs
    notes: list[HandNote]
    unassigned_note_count: Counter
    left: HandMetrics
    right: HandMetrics

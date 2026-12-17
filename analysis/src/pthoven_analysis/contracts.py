
"""Shared contracts for Pthoven practice analysis."""

from __future__ import annotations

from typing import Annotated, Generic, Literal, TypeVar

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    FiniteFloat,
    model_validator,
)


# --------------------------------------------------
# Common types
# --------------------------------------------------

Text = Annotated[
    str,
    Field(min_length=1, strict=True),
]

Milliseconds = Annotated[
    FiniteFloat,
    Field(ge=0, strict=True),
]

Counter = Annotated[
    int,
    Field(ge=0, strict=True),
]

MidiNote = Annotated[
    int,
    Field(ge=0, le=127, strict=True),
]

NodeStatus = Literal[
    "success",
    "partial",
    "error",
]

DiagnosticStatus = Literal[
    "success",
    "failed",
    "skipped",
]

T = TypeVar("T")

EvidenceType = Literal[
    "real_capture",
    "annotated_capture",
    "synthetic_contract_fixture",
    "replay",
]

# --------------------------------------------------
# Strict base contract
# --------------------------------------------------

class Contract(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        strict=True,
    )


# --------------------------------------------------
# Common node result
# --------------------------------------------------

class Diagnostic(Contract):
    status: DiagnosticStatus

    error_code: Text | None = None
    reason: str | None = None
    retryable: bool = False

    duration_ms: Milliseconds | None = None
    count: Counter | None = None


class NodeResult(Contract, Generic[T]):
    status: NodeStatus
    data: T | None
    diagnostics: dict[str, Diagnostic]
    outcome: Text | None

    @model_validator(mode="after")
    def validate_result(self):
        if self.status == "error" and self.data is not None:
            raise ValueError(
                "Error results must not contain usable data."
            )

        if self.status == "partial" and self.data is None:
            raise ValueError(
                "Partial results require safe partial data."
            )

        return self


# --------------------------------------------------
# Time interval
# --------------------------------------------------

class TimeInterval(Contract):
    start_ms: Milliseconds
    end_ms: Milliseconds | None

    @model_validator(mode="after")
    def validate_interval(self):
        if (
            self.end_ms is not None
            and self.end_ms <= self.start_ms
        ):
            raise ValueError(
                "end_ms must be greater than start_ms."
            )

        return self

    def contains(self, t_ms: float) -> bool:
        """Half-open interval: [start_ms, end_ms)."""

        if t_ms < self.start_ms:
            return False

        if self.end_ms is None:
            return True

        return t_ms < self.end_ms


# --------------------------------------------------
# Inclusive note-index range
# --------------------------------------------------

class NoteIndexRange(Contract):
    start_index: Counter
    end_index: Counter

    @model_validator(mode="after")
    def validate_range(self):
        if self.end_index < self.start_index:
            raise ValueError(
                "end_index must not precede start_index."
            )

        return self

    def contains(self, index: int) -> bool:
        """Inclusive range: [start_index, end_index]."""

        return self.start_index <= index <= self.end_index

# --------------------------------------------------
# Exercise and attempt contracts
# --------------------------------------------------

PositiveBPM = Annotated[
    FiniteFloat,
    Field(gt=0, strict=True),
]


class EvaluationPolicy(Contract):
    assess_onsets: bool
    assess_duration: bool
    assess_velocity: bool
    observations_must_not_be_snapped_to_reference: Literal[True]


class ExpectedNote(Contract):
    note_id: Text
    note_index: Counter
    midi_note: MidiNote
    virtual_key: Text

    onset_quarter: Milliseconds
    duration_quarter: Annotated[
        FiniteFloat,
        Field(gt=0, strict=True),
    ]

    source_measure_id: Text


class ExerciseExcerpt(Contract):
    exercise_ref: Text
    notes: list[ExpectedNote] = Field(min_length=1)

    time_signature: tuple[int, int]
    evaluation_policy: EvaluationPolicy

    @model_validator(mode="after")
    def validate_notes(self):
        ids = [note.note_id for note in self.notes]
        indices = [note.note_index for note in self.notes]
        onsets = [note.onset_quarter for note in self.notes]

        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate note IDs.")

        if len(indices) != len(set(indices)):
            raise ValueError("Duplicate note indices.")

        if indices != sorted(indices):
            raise ValueError("Note indices must be ordered.")

        if onsets != sorted(onsets):
            raise ValueError("Note onsets must be ordered.")

        if any(value <= 0 for value in self.time_signature):
            raise ValueError("Invalid time signature.")

        return self


class AppliedPracticeConfig(NoteIndexRange):
    bpm: PositiveBPM
    hint_level: Counter
    config_version: Counter


class AttemptContext(Contract):
    session_id: Text
    attempt_id: Text
    exercise_ref: Text
    clock_id: Text
    input_source: Text
    evidence_type: EvidenceType | None = None

    start_ms: Milliseconds
    end_ms: Milliseconds

    calibration_version: Counter
    geometry_version: Counter
    command_epoch: Counter

    actual_config: AppliedPracticeConfig

    @model_validator(mode="after")
    def validate_attempt(self):
        if self.end_ms <= self.start_ms:
            raise ValueError("Invalid attempt time range.")

        return self


class ExpectedTimelineNote(Contract):
    note_id: Text
    note_index: Counter
    midi_note: MidiNote
    virtual_key: Text
    source_measure_id: Text

    expected_onset_ms: Milliseconds
    expected_offset_ms: Milliseconds

# --------------------------------------------------
# Observation quality contracts
# --------------------------------------------------

class ObservationScope(Contract):
    kind: Literal["session", "hand", "finger"]
    target_id: Text | None

    @model_validator(mode="after")
    def validate_scope(self):
        if self.kind != "session" and self.target_id is None:
            raise ValueError("Missing observation target.")

        return self


class QualityInterval(TimeInterval):
    scope: ObservationScope
    reasons: list[Text]
    evidence_refs: list[Text]


class QualityDenominators(Contract):
    processed_frame_count: Counter
    usable_observation_count: Counter

    usable_duration_ms: Milliseconds
    unknown_duration_ms: Milliseconds

    received_frame_count: Counter | None = None
    dropped_frame_count: Counter | None = None

    duration_scope: Text | None = None
    count_scope: Text | None = None

    @model_validator(mode="after")
    def validate_counts(self):

        if (
            self.usable_observation_count
            > self.processed_frame_count
        ):
            raise ValueError(
                "Usable count exceeds processed count."
            )

        if self.received_frame_count is not None:

            if (
                self.processed_frame_count
                > self.received_frame_count
            ):
                raise ValueError(
                    "PROCESSED_COUNT_EXCEEDS_RECEIVED"
                )

            if (
                self.dropped_frame_count is not None
                and self.dropped_frame_count
                > self.received_frame_count
            ):
                raise ValueError(
                    "DROPPED_COUNT_EXCEEDS_RECEIVED"
                )

        return self

class QualityAssessment(Contract):
    quality_id: Text
    quality_state: Text
    policy_version: Text

    session_id: Text
    clock_id: Text

    attempt_id: Text | None = None
    window: TimeInterval | None = None

    command_epoch: Counter
    calibration_version: Counter
    geometry_version: Counter
    config_version: Counter

    scope: ObservationScope

    usable_intervals: list[QualityInterval]
    unknown_intervals: list[QualityInterval]

    denominators: QualityDenominators
    reason_codes: list[Text]

    contact_verified: Literal[False]

    @model_validator(mode="after")
    def validate_quality(self):

        for interval in self.usable_intervals:

            if interval.end_ms is None:
                raise ValueError(
                    "Usable intervals must be bounded."
                )

        for interval in self.unknown_intervals:

            if not interval.reasons:
                raise ValueError(
                    "Unknown intervals require reasons."
                )

        if self.window is not None:

            for interval in (
                self.usable_intervals
                + self.unknown_intervals
            ):

                if interval.start_ms < self.window.start_ms:
                    raise ValueError(
                        "QUALITY_INTERVAL_BEFORE_WINDOW"
                    )

                if self.window.end_ms is not None:

                    if interval.start_ms >= self.window.end_ms:
                        raise ValueError(
                            "QUALITY_INTERVAL_AFTER_WINDOW"
                        )

                    if (
                        interval.end_ms is not None
                        and interval.end_ms > self.window.end_ms
                    ):
                        raise ValueError(
                            "QUALITY_INTERVAL_EXCEEDS_WINDOW"
                        )

        return self

# --------------------------------------------------
# Target evaluation contracts
# --------------------------------------------------

class EvaluationWindow(TimeInterval):
    end_ms: Milliseconds


class TargetEvaluability(Contract):
    target: ExpectedTimelineNote
    evaluation_window: EvaluationWindow

    evaluable: bool
    reason_codes: list[Text]
    evidence_refs: list[Text]

    quality_ref: Text


# --------------------------------------------------
# Virtual input contracts
# --------------------------------------------------

Finger = Literal[
    "thumb",
    "index",
    "middle",
    "ring",
    "pinky",
]


class VirtualInputEvent(Contract):
    schema_version: Literal["virtual-input.v1"]

    event_id: Text
    candidate_id: Text

    session_id: Text
    attempt_id: Text
    clock_id: Text

    t_ms: Milliseconds
    emitted_ms: Milliseconds

    candidate_frame_id: Counter | None

    source: Literal["camera_pose"]
    track_id: Text
    finger: Finger

    kind: Literal["pose_tap_candidate"]
    contact_verified: Literal[False]

    calibration_version: Counter
    geometry_version: Counter
    config_version: Counter
    command_epoch: Counter

    model_ref: Text
    policy_version: Text

    image_xy_normalized: list[FiniteFloat] | None = Field(
        min_length=2,
        max_length=2,
    )

    key_space_xy: list[FiniteFloat] | None = Field(
        min_length=2,
        max_length=2,
    )

    virtual_key: Text | None
    midi_note: MidiNote | None

    input_status: Literal[
        "accepted_provisional",
        "withheld",
    ]

    quality_flags: list[Text]
    evidence_refs: list[Text] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_event(self):

        if self.emitted_ms < self.t_ms:
            raise ValueError("EMITTED_BEFORE_CANDIDATE")

        if self.input_status == "withheld":

            if (
                self.virtual_key is not None
                or self.midi_note is not None
            ):
                raise ValueError("WITHHELD_EVENT_HAS_NOTE")

            if not self.quality_flags:
                raise ValueError("MISSING_WITHHELD_REASON")

        else:

            if (
                self.virtual_key is None
                or self.midi_note is None
            ):
                raise ValueError("ACCEPTED_EVENT_WITHOUT_NOTE")

            if (
                self.image_xy_normalized is None
                or self.key_space_xy is None
                or self.candidate_frame_id is None
            ):
                raise ValueError("MISSING_ACCEPTED_COORDINATE")

        return self


class VirtualInputBatch(Contract):
    session_id: Text
    attempt_id: Text
    clock_id: Text

    source: Literal["camera_pose"]

    events: list[VirtualInputEvent]

    @model_validator(mode="after")
    def validate_batch(self):

        event_ids = set()
        candidate_ids = set()

        for event in self.events:

            if event.event_id in event_ids:
                raise ValueError("DUPLICATE_EVENT_ID")

            if event.candidate_id in candidate_ids:
                raise ValueError("DUPLICATE_CANDIDATE_ID")

            event_ids.add(event.event_id)
            candidate_ids.add(event.candidate_id)

            for field in (
                "session_id",
                "attempt_id",
                "clock_id",
                "source",
            ):
                if getattr(event, field) != getattr(self, field):
                    raise ValueError(
                        f"BATCH_{field.upper()}_MISMATCH"
                    )

        return self


# --------------------------------------------------
# Alignment contracts
# --------------------------------------------------

AlignmentLabel = Literal[
    "matched",
    "wrong",
    "extra",
    "missed",
    "unknown",
]


class AlignmentPair(Contract):
    target: ExpectedTimelineNote | None
    event: VirtualInputEvent | None

    classification: AlignmentLabel

    reason_codes: list[Text]
    evidence_refs: list[Text]


class EventAlignment(Contract):
    policy_version: Text

    pairs: list[AlignmentPair]

    deferred_events: list[VirtualInputEvent]
    evidence_refs: list[Text]


# --------------------------------------------------
# Timing and final alignment contracts
# --------------------------------------------------

class TimingPolicy(Contract):
    policy_version: Text

    time_field: Literal["t_ms"]
    offset_policy: Literal["none"]
    offset_ms: Literal[0.0]


class TimingSample(Contract):
    note_id: Text
    note_index: Counter
    event_id: Text

    clock_id: Text
    input_source: Text

    expected_onset_ms: Milliseconds
    observed_onset_ms: Milliseconds
    emitted_ms: Milliseconds

    signed_error_ms: FiniteFloat
    absolute_error_ms: Milliseconds

    evidence_refs: list[Text]


class TimingExtraction(Contract):
    policy: TimingPolicy

    samples: list[TimingSample]
    available: bool
    unavailable_reason: Text | None


class AlignmentRequest(Contract):
    alignment_id: Text

    exercise: ExerciseExcerpt
    virtual_inputs: VirtualInputBatch
    quality: QualityAssessment

    time_origin_ms: Milliseconds
    origin_quarter: Milliseconds

    evaluation_windows: dict[int, EvaluationWindow]

    alignment_policy_version: Text
    timing_policy: TimingPolicy


class AlignmentResult(Contract):
    alignment_id: Text

    session_id: Text
    attempt_id: Text
    exercise_ref: Text
    clock_id: Text
    input_source: Text
    evidence_type: EvidenceType | None = None

    actual_config: AppliedPracticeConfig

    calibration_version: Counter
    geometry_version: Counter
    command_epoch: Counter

    alignment_policy_version: Text
    timing_policy: TimingPolicy

    quality_ref: Text

    pairs: list[AlignmentPair]

    matched: Counter
    wrong: Counter
    extra: Counter
    missed: Counter
    unknown: Counter

    evaluable_count: Counter
    excluded_count: Counter

    timing_samples: list[TimingSample]
    timing_available: bool
    timing_unavailable_reason: Text | None

    deferred_events: list[VirtualInputEvent]

    contact_verified: Literal[False]
    evidence_refs: list[Text]

    @model_validator(mode="after")
    def validate_alignment_counts(self):

        labels = (
            "matched",
            "wrong",
            "extra",
            "missed",
            "unknown",
        )

        for label in labels:

            actual = sum(
                pair.classification == label
                for pair in self.pairs
            )

            if getattr(self, label) != actual:
                raise ValueError(
                    f"ALIGNMENT_COUNT_MISMATCH:{label}"
                )

        if self.evaluable_count != (
            self.matched + self.wrong + self.missed
        ):
            raise ValueError("EVALUABLE_COUNT_MISMATCH")

        if self.excluded_count != self.unknown:
            raise ValueError("EXCLUDED_COUNT_MISMATCH")

        target_indices = [
            pair.target.note_index
            for pair in self.pairs
            if pair.target is not None
        ]

        if len(target_indices) != len(set(target_indices)):
            raise ValueError("DUPLICATE_ALIGNED_TARGET")

        expected_count = (
            self.actual_config.end_index
            - self.actual_config.start_index
            + 1
        )

        if (
            self.evaluable_count + self.excluded_count
            != expected_count
        ):
            raise ValueError("EXPECTED_COUNT_MISMATCH")

        expected_indices = set(range(
            self.actual_config.start_index,
            self.actual_config.end_index + 1,
        ))

        if set(target_indices) != expected_indices:
            raise ValueError("ALIGNED_RANGE_MISMATCH")

        used_event_ids = [
            pair.event.event_id
            for pair in self.pairs
            if pair.event is not None
        ]

        deferred_ids = [
            event.event_id
            for event in self.deferred_events
        ]

        all_ids = used_event_ids + deferred_ids

        if len(all_ids) != len(set(all_ids)):
            raise ValueError("DUPLICATE_ALIGNED_EVENT")

        if self.timing_available != bool(self.timing_samples):
            raise ValueError("TIMING_AVAILABILITY_MISMATCH")

        if self.timing_available:
            if self.timing_unavailable_reason is not None:
                raise ValueError("UNEXPECTED_TIMING_REASON")
        else:
            if self.timing_unavailable_reason is None:
                raise ValueError("MISSING_TIMING_REASON")

        matched_event_ids = {
            pair.event.event_id
            for pair in self.pairs
            if (
                pair.classification == "matched"
                and pair.event is not None
            )
        }

        sample_ids = [
            sample.event_id
            for sample in self.timing_samples
        ]

        if len(sample_ids) != len(set(sample_ids)):
            raise ValueError("DUPLICATE_TIMING_SAMPLE")

        if not set(sample_ids).issubset(matched_event_ids):
            raise ValueError("INVALID_TIMING_SAMPLE_EVENT")

        return self


# --------------------------------------------------
# Practice metric contracts
# --------------------------------------------------

Ratio = Annotated[
    FiniteFloat,
    Field(ge=0, le=1, strict=True),
]


class PracticeMetrics(Contract):

    evaluable_note_count: Counter
    excluded_note_count: Counter

    matched_note_count: Counter
    wrong_note_count: Counter
    missed_note_count: Counter
    extra_note_count: Counter
    unknown_note_count: Counter

    matched_note_ratio: Ratio | None

    timing_mae_ms: Milliseconds | None
    timing_sample_count: Counter

    duration_mae_ms: Milliseconds | None

    @model_validator(mode="after")
    def validate_metrics(self):

        expected_evaluable = (
            self.matched_note_count
            + self.wrong_note_count
            + self.missed_note_count
        )

        if self.evaluable_note_count != expected_evaluable:
            raise ValueError("METRIC_DENOMINATOR_MISMATCH")

        if self.excluded_note_count != self.unknown_note_count:
            raise ValueError("METRIC_EXCLUDED_COUNT_MISMATCH")

        if self.evaluable_note_count == 0:

            if self.matched_note_ratio is not None:
                raise ValueError("UNDEFINED_MATCHED_RATIO")

        else:

            expected_ratio = (
                self.matched_note_count
                / self.evaluable_note_count
            )

            if self.matched_note_ratio != expected_ratio:
                raise ValueError("MATCHED_RATIO_MISMATCH")

        if self.timing_sample_count > self.matched_note_count:
            raise ValueError("INVALID_TIMING_SAMPLE_COUNT")

        if self.timing_sample_count == 0:

            if self.timing_mae_ms is not None:
                raise ValueError("UNDEFINED_TIMING_MAE")

        elif self.timing_mae_ms is None:

            raise ValueError("MISSING_TIMING_MAE")

        if self.duration_mae_ms is not None:
            raise ValueError("DURATION_NOT_SUPPORTED")

        return self


class MetricDenominators(Contract):

    expected_note_count: Counter

    evaluable_note_count: Counter
    excluded_note_count: Counter

    timing_sample_count: Counter

    duration_sample_count: Literal[0]

    @model_validator(mode="after")
    def validate_denominators(self):

        if self.expected_note_count != (
            self.evaluable_note_count
            + self.excluded_note_count
        ):
            raise ValueError("EXPECTED_DENOMINATOR_MISMATCH")

        return self


class MetricUnavailable(Contract):

    metric_name: Text
    reason_code: Text

    input_source: Text
    evidence_refs: list[Text]


class MetricComputation(Contract):

    alignment_ref: Text

    input_source: Text

    formula_version: Text
    timing_policy: TimingPolicy

    metrics: PracticeMetrics
    denominators: MetricDenominators

    @model_validator(mode="after")
    def validate_computation(self):

        for name in (
            "evaluable_note_count",
            "excluded_note_count",
            "timing_sample_count",
        ):
            if (
                getattr(self.metrics, name)
                != getattr(self.denominators, name)
            ):
                raise ValueError(
                    f"METRIC_COUNT_MISMATCH:{name}"
                )

        return self


# --------------------------------------------------
# Immutable practice snapshot contracts
# --------------------------------------------------

class FrozenContract(Contract):

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        frozen=True,
    )


class FrozenPracticeMetrics(PracticeMetrics):

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        frozen=True,
    )


class FrozenMetricDenominators(MetricDenominators):

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        frozen=True,
    )


class FrozenPracticeConfig(AppliedPracticeConfig):

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        frozen=True,
    )


class FrozenTimingPolicy(TimingPolicy):

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        frozen=True,
    )


class MetricEvidence(FrozenContract):

    metric_name: Text
    value: Counter | FiniteFloat | None

    unit: Literal["count", "ratio", "ms"]

    formula_version: Text
    input_source: Text

    denominator: Counter | None
    excluded_count: Counter | None

    alignment_ref: Text
    quality_ref: Text
    actual_config_ref: Text

    note_indices: tuple[Counter, ...]
    event_ids: tuple[Text, ...]

    evidence_refs: tuple[Text, ...]

    unavailable_reason: Text | None


class FrozenUnavailableMetric(FrozenContract):

    metric_name: Text
    reason_code: Text

    input_source: Text
    evidence_refs: tuple[Text, ...]


class SnapshotRequest(Contract):

    snapshot_id: Text
    state_version: Counter

    alignment: AlignmentResult
    quality: QualityAssessment

    actual_config: AppliedPracticeConfig

    actual_config_ref: Text

    previous_snapshot_ref: Text | None
    intervention_refs: list[Text]


class PracticeSnapshot(FrozenContract):

    schema_version: Literal["practice-snapshot.v1"]

    snapshot_id: Text
    state_version: Counter

    session_id: Text
    attempt_id: Text
    exercise_ref: Text
    clock_id: Text
    input_source: Text
    evidence_type: EvidenceType | None = None

    start_ms: Milliseconds
    end_ms: Milliseconds

    actual_config: FrozenPracticeConfig
    actual_config_ref: Text

    calibration_version: Counter
    geometry_version: Counter
    command_epoch: Counter

    observation_status: Text
    observation_policy_version: Text

    observation_reason_codes: tuple[Text, ...]

    contact_verified: Literal[False]

    metrics: FrozenPracticeMetrics
    denominators: FrozenMetricDenominators

    formula_version: Text
    alignment_policy_version: Text
    timing_policy: FrozenTimingPolicy

    alignment_ref: Text
    quality_ref: Text

    metric_evidence: tuple[MetricEvidence, ...]
    unavailable_metrics: tuple[FrozenUnavailableMetric, ...]

    previous_snapshot_ref: Text | None
    intervention_refs: tuple[Text, ...]

    evidence_refs: tuple[Text, ...]

    @model_validator(mode="after")
    def validate_snapshot(self):

        if self.end_ms <= self.start_ms:
            raise ValueError("INVALID_SNAPSHOT_TIME_RANGE")

        if self.previous_snapshot_ref == self.snapshot_id:
            raise ValueError("SELF_REFERENCING_SNAPSHOT")

        for name in (
            "evaluable_note_count",
            "excluded_note_count",
            "timing_sample_count",
        ):
            if (
                getattr(self.metrics, name)
                != getattr(self.denominators, name)
            ):
                raise ValueError(
                    f"SNAPSHOT_COUNT_MISMATCH:{name}"
                )

        expected_count = (
            self.actual_config.end_index
            - self.actual_config.start_index
            + 1
        )

        if (
            self.denominators.expected_note_count
            != expected_count
        ):
            raise ValueError("SNAPSHOT_RANGE_MISMATCH")

        metric_values = self.metrics.model_dump()

        bindings = {
            item.metric_name: item
            for item in self.metric_evidence
        }

        if len(bindings) != len(self.metric_evidence):
            raise ValueError("DUPLICATE_METRIC_EVIDENCE")

        if set(bindings) != set(metric_values):
            raise ValueError("METRIC_EVIDENCE_COVERAGE_MISMATCH")

        unavailable = {
            item.metric_name: item
            for item in self.unavailable_metrics
        }

        if len(unavailable) != len(self.unavailable_metrics):
            raise ValueError("DUPLICATE_UNAVAILABLE_METRIC")

        expected_unavailable = {
            name
            for name, value in metric_values.items()
            if value is None
        }

        if set(unavailable) != expected_unavailable:
            raise ValueError("UNAVAILABLE_METRIC_MISMATCH")

        required_refs = {
            self.alignment_ref,
            self.quality_ref,
            self.actual_config_ref,
            *self.intervention_refs,
        }

        if self.previous_snapshot_ref is not None:
            required_refs.add(self.previous_snapshot_ref)

        if not required_refs.issubset(self.evidence_refs):
            raise ValueError("MISSING_SNAPSHOT_EVIDENCE")

        for name, value in metric_values.items():

            binding = bindings[name]

            if binding.value != value:
                raise ValueError("METRIC_VALUE_MISMATCH")

            if binding.input_source != self.input_source:
                raise ValueError("INPUT_SOURCE_MISMATCH")

            if binding.formula_version != self.formula_version:
                raise ValueError("FORMULA_VERSION_MISMATCH")

            if (
                binding.alignment_ref != self.alignment_ref
                or binding.quality_ref != self.quality_ref
                or binding.actual_config_ref
                != self.actual_config_ref
            ):
                raise ValueError("METRIC_REFERENCE_MISMATCH")

            if not set(binding.evidence_refs).issubset(
                self.evidence_refs
            ):
                raise ValueError("MISSING_BOUND_EVIDENCE")

            if value is None:

                if (
                    binding.unavailable_reason
                    != unavailable[name].reason_code
                ):
                    raise ValueError(
                        "UNAVAILABLE_REASON_MISMATCH"
                    )

                if unavailable[name].input_source != self.input_source:
                    raise ValueError("INPUT_SOURCE_MISMATCH")

            elif binding.unavailable_reason is not None:

                raise ValueError("UNEXPECTED_UNAVAILABLE_REASON")

        return self

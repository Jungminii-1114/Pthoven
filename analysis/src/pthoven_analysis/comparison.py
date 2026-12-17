"""S-16: deterministic attempt comparability assessment."""

from __future__ import annotations

import math

from typing import Annotated, Literal

from pydantic import Field, FiniteFloat, model_validator

from .contracts import (
    AlignmentResult,
    Counter,
    Diagnostic,
    FrozenContract,
    Milliseconds,
    NodeResult,
    PracticeSnapshot,
    Ratio,
    Text,
)

from .snapshot import compute_supported_metrics

# --------------------------------------------------
# Comparison scope contracts
# --------------------------------------------------

ExerciseScopeStatus = Literal[
    "same_scope",
    "partial_overlap",
    "different_exercise",
    "no_overlap",
]


class CommonNoteRange(FrozenContract):

    start_index: Counter
    end_index: Counter

    @model_validator(mode="after")
    def validate_range(self):

        if self.end_index < self.start_index:
            raise ValueError("INVALID_COMMON_RANGE")

        return self

    @property
    def note_count(self) -> int:

        return (
            self.end_index
            - self.start_index
            + 1
        )


class ExerciseScopeMatch(FrozenContract):

    before_snapshot_ref: Text
    after_snapshot_ref: Text

    before_exercise_ref: Text
    after_exercise_ref: Text

    scope_status: ExerciseScopeStatus

    common_range: CommonNoteRange | None

    requires_recomputation: bool

    reason_codes: tuple[Text, ...]

    evidence_refs: tuple[Text, ...]


ConditionValue = str | int | FiniteFloat | None

class ConditionDifference(FrozenContract):

    field_name: Text

    before_value: ConditionValue
    after_value: ConditionValue

    impact: Literal[
        "changed_condition",
        "comparison_blocker",
        "metadata_only",
    ]

    reason_code: Text


class ActualConditionComparison(FrozenContract):

    before_snapshot_ref: Text
    after_snapshot_ref: Text

    differences: tuple[ConditionDifference, ...]

    blocking_reasons: tuple[Text, ...]

    has_changed_conditions: bool

    caveats: tuple[Text, ...]

    evidence_refs: tuple[Text, ...]


# --------------------------------------------------
# Shared comparison validation
# --------------------------------------------------

def _validate_attempt_pair(
    before: PracticeSnapshot,
    after: PracticeSnapshot,
) -> None:

    if before.session_id != after.session_id:
        raise ValueError("SESSION_MISMATCH")

    if before.snapshot_id == after.snapshot_id:
        raise ValueError("SAME_SNAPSHOT")

    if before.attempt_id == after.attempt_id:
        raise ValueError("SAME_ATTEMPT")

    if after.state_version <= before.state_version:
        raise ValueError("INVALID_SNAPSHOT_ORDER")

    # Absolute timestamps are only directly comparable
    # when they belong to the same clock.
    if before.clock_id == after.clock_id:

        if after.start_ms < before.end_ms:
            raise ValueError("OVERLAPPING_ATTEMPTS")

def _evidence_type_blocking_reasons(
    before: PracticeSnapshot,
    after: PracticeSnapshot,
) -> tuple[str, ...]:

    reasons = set()

    if before.evidence_type != after.evidence_type:
        reasons.add("EVIDENCE_TYPE_MISMATCH")

    if (
        before.evidence_type == "replay"
        or after.evidence_type == "replay"
    ):
        reasons.add("REPLAY_PROVENANCE_UNVERIFIED")

    return tuple(sorted(reasons))

def _snapshot_evidence(
    before: PracticeSnapshot,
    after: PracticeSnapshot,
) -> tuple[str, ...]:

    return tuple(sorted({

        before.snapshot_id,
        after.snapshot_id,

        before.alignment_ref,
        after.alignment_ref,

        before.quality_ref,
        after.quality_ref,

        before.actual_config_ref,
        after.actual_config_ref,

        *before.evidence_refs,
        *after.evidence_refs,
    }))


# --------------------------------------------------
# Step 1: Match exercise scope
# --------------------------------------------------

def match_exercise_scope(
    before: PracticeSnapshot,
    after: PracticeSnapshot,
) -> ExerciseScopeMatch:
    """
    Match exercise identity and inclusive note ranges.

    Do not assume different exercise versions
    contain equivalent notes.
    """

    _validate_attempt_pair(before, after)

    common_range = None

    requires_recomputation = False

    reasons = []

    if before.exercise_ref != after.exercise_ref:

        scope_status = "different_exercise"

        reasons.append(
            "EXERCISE_VERSION_MISMATCH"
        )

    else:

        before_config = before.actual_config
        after_config = after.actual_config

        common_start = max(
            before_config.start_index,
            after_config.start_index,
        )

        common_end = min(
            before_config.end_index,
            after_config.end_index,
        )

        if common_start > common_end:

            scope_status = "no_overlap"

            reasons.append(
                "NO_COMMON_NOTE_RANGE"
            )

        else:

            common_range = CommonNoteRange(

                start_index=common_start,
                end_index=common_end,
            )

            same_range = (
                before_config.start_index
                == after_config.start_index

                and before_config.end_index
                == after_config.end_index
            )

            if same_range:

                scope_status = "same_scope"

            else:

                scope_status = "partial_overlap"

                requires_recomputation = True

                reasons.append(
                    "COMMON_RANGE_RECOMPUTATION_REQUIRED"
                )

    return ExerciseScopeMatch(

        before_snapshot_ref=before.snapshot_id,
        after_snapshot_ref=after.snapshot_id,

        before_exercise_ref=before.exercise_ref,
        after_exercise_ref=after.exercise_ref,

        scope_status=scope_status,

        common_range=common_range,

        requires_recomputation=(
            requires_recomputation
        ),

        reason_codes=tuple(reasons),

        evidence_refs=_snapshot_evidence(
            before,
            after,
        ),
    )


# --------------------------------------------------
# Step 2: Compare actual conditions
# --------------------------------------------------

def compare_actual_conditions(
    before: PracticeSnapshot,
    after: PracticeSnapshot,
) -> ActualConditionComparison:
    """
    Compare recorded actual conditions.

    Do not calculate metric deltas or conclude
    that the intervention improved user ability.
    """

    _validate_attempt_pair(before, after)

    differences = []
    blocking_reasons = set()
    caveats = set()

    def compare(
        field_name,
        before_value,
        after_value,
        impact,
        reason_code,
    ):

        if before_value == after_value:
            return

        differences.append(
            ConditionDifference(

                field_name=field_name,

                before_value=before_value,
                after_value=after_value,

                impact=impact,

                reason_code=reason_code,
            )
        )

        if impact == "comparison_blocker":

            blocking_reasons.add(reason_code)

        elif impact == "changed_condition":

            caveats.add(reason_code)

    # Input source must not be mixed.

    compare(
        "input_source",
        before.input_source,
        after.input_source,
        "comparison_blocker",
        "INPUT_SOURCE_MISMATCH",
    )

    # Evidence provenance must not be mixed.

    compare(
        "evidence_type",
        before.evidence_type,
        after.evidence_type,
        "comparison_blocker",
        "EVIDENCE_TYPE_MISMATCH",
    )

    blocking_reasons.update(
        _evidence_type_blocking_reasons(
            before,
            after,
        )
    )

    if (
        before.evidence_type is None
        and after.evidence_type is None
    ):
        caveats.add("EVIDENCE_TYPE_UNSPECIFIED")

    if (
        before.evidence_type == "synthetic_contract_fixture"
        and after.evidence_type == "synthetic_contract_fixture"
    ):
        caveats.add("SYNTHETIC_COMPARISON_ONLY")
    # Actual practice settings.

    compare(
        "bpm",
        before.actual_config.bpm,
        after.actual_config.bpm,
        "changed_condition",
        "TEMPO_CHANGED",
    )

    compare(
        "hint_level",
        before.actual_config.hint_level,
        after.actual_config.hint_level,
        "changed_condition",
        "HINT_LEVEL_CHANGED",
    )

    compare(
        "start_index",
        before.actual_config.start_index,
        after.actual_config.start_index,
        "changed_condition",
        "PRACTICE_RANGE_CHANGED",
    )

    compare(
        "end_index",
        before.actual_config.end_index,
        after.actual_config.end_index,
        "changed_condition",
        "PRACTICE_RANGE_CHANGED",
    )

    # Calibration and coordinate conditions.

    compare(
        "calibration_version",
        before.calibration_version,
        after.calibration_version,
        "changed_condition",
        "CALIBRATION_CHANGED",
    )

    compare(
        "geometry_version",
        before.geometry_version,
        after.geometry_version,
        "changed_condition",
        "GEOMETRY_CHANGED",
    )

    # Policy versions must be preserved.

    compare(
        "observation_policy_version",
        before.observation_policy_version,
        after.observation_policy_version,
        "comparison_blocker",
        "QUALITY_POLICY_MISMATCH",
    )

    compare(
        "alignment_policy_version",
        before.alignment_policy_version,
        after.alignment_policy_version,
        "comparison_blocker",
        "ALIGNMENT_POLICY_MISMATCH",
    )

    compare(
        "formula_version",
        before.formula_version,
        after.formula_version,
        "comparison_blocker",
        "METRIC_FORMULA_MISMATCH",
    )

    # Quality differences are evaluated further
    # in check_metric_support.

    compare(
        "observation_status",
        before.observation_status,
        after.observation_status,
        "changed_condition",
        "OBSERVATION_STATUS_CHANGED",
    )

    # Version changes are not automatically
    # equivalent to actual difficulty changes.

    compare(
        "config_version",
        before.actual_config.config_version,
        after.actual_config.config_version,
        "metadata_only",
        "CONFIG_VERSION_CHANGED",
    )

    compare(
        "command_epoch",
        before.command_epoch,
        after.command_epoch,
        "metadata_only",
        "COMMAND_EPOCH_CHANGED",
    )

    compare(
        "clock_id",
        before.clock_id,
        after.clock_id,
        "metadata_only",
        "CLOCK_CHANGED",
    )

    # Timing differences can affect only the
    # timing comparison axis.

    compare(
        "timing_policy_version",
        before.timing_policy.policy_version,
        after.timing_policy.policy_version,
        "changed_condition",
        "TIMING_POLICY_CHANGED",
    )

    compare(
        "timing_time_field",
        before.timing_policy.time_field,
        after.timing_policy.time_field,
        "changed_condition",
        "TIMING_FIELD_CHANGED",
    )

    compare(
        "timing_offset_policy",
        before.timing_policy.offset_policy,
        after.timing_policy.offset_policy,
        "changed_condition",
        "TIMING_OFFSET_POLICY_CHANGED",
    )

    compare(
        "timing_offset_ms",
        before.timing_policy.offset_ms,
        after.timing_policy.offset_ms,
        "changed_condition",
        "TIMING_OFFSET_CHANGED",
    )

    if before.clock_id != after.clock_id:

        caveats.add(
            "CROSS_CLOCK_ABSOLUTE_TIME_NOT_COMPARABLE"
        )

    has_changed_conditions = any(
        item.impact == "changed_condition"
        for item in differences
    )

    return ActualConditionComparison(

        before_snapshot_ref=before.snapshot_id,
        after_snapshot_ref=after.snapshot_id,

        differences=tuple(differences),

        blocking_reasons=tuple(
            sorted(blocking_reasons)
        ),

        has_changed_conditions=(
            has_changed_conditions
        ),

        caveats=tuple(sorted(caveats)),

        evidence_refs=_snapshot_evidence(
            before,
            after,
        ),
    )


# --------------------------------------------------
# Common-range metric contracts
# --------------------------------------------------

PositiveCount = Annotated[
    int,
    Field(gt=0, strict=True),
]


class ComparisonPolicy(FrozenContract):

    policy_version: Text

    min_evaluable_notes: PositiveCount
    min_timing_samples: PositiveCount

    max_excluded_note_ratio: Ratio
    max_timing_excluded_ratio: Ratio


class CommonRangeMetrics(FrozenContract):

    snapshot_ref: Text
    alignment_ref: Text
    input_source: Text

    common_note_count: PositiveCount

    evaluable_note_count: Counter
    excluded_note_count: Counter

    matched_note_count: Counter
    wrong_note_count: Counter
    missed_note_count: Counter

    matched_note_ratio: Ratio | None

    timing_sample_count: Counter
    timing_mae_ms: Milliseconds | None

    evidence_refs: tuple[Text, ...]

    @model_validator(mode="after")
    def validate_metrics(self):

        if self.common_note_count != (
            self.evaluable_note_count
            + self.excluded_note_count
        ):
            raise ValueError("COMMON_COUNT_MISMATCH")

        if self.evaluable_note_count != (
            self.matched_note_count
            + self.wrong_note_count
            + self.missed_note_count
        ):
            raise ValueError("COMMON_DENOMINATOR_MISMATCH")

        expected_ratio = (
            self.matched_note_count
            / self.evaluable_note_count
            if self.evaluable_note_count > 0
            else None
        )

        if self.matched_note_ratio != expected_ratio:
            raise ValueError("COMMON_RATIO_MISMATCH")

        if self.timing_sample_count > self.matched_note_count:
            raise ValueError("INVALID_COMMON_TIMING_COUNT")

        if self.timing_sample_count == 0:

            if self.timing_mae_ms is not None:
                raise ValueError("UNDEFINED_TIMING_MAE")

        elif self.timing_mae_ms is None:

            raise ValueError("MISSING_TIMING_MAE")

        return self


class CommonMetricComparison(FrozenContract):

    common_range: CommonNoteRange

    evaluable_note_indices: tuple[Counter, ...]
    excluded_note_indices: tuple[Counter, ...]

    timing_note_indices: tuple[Counter, ...]

    before: CommonRangeMetrics
    after: CommonRangeMetrics

    evidence_refs: tuple[Text, ...]

    @model_validator(mode="after")
    def validate_common_scope(self):

        expected = set(range(
            self.common_range.start_index,
            self.common_range.end_index + 1,
        ))

        evaluable = set(self.evaluable_note_indices)
        excluded = set(self.excluded_note_indices)
        timing = set(self.timing_note_indices)

        if evaluable & excluded:
            raise ValueError("OVERLAPPING_COMMON_SCOPE")

        if evaluable | excluded != expected:
            raise ValueError("INCOMPLETE_COMMON_SCOPE")

        if not timing.issubset(evaluable):
            raise ValueError("INVALID_TIMING_SCOPE")

        for indices in (
            self.evaluable_note_indices,
            self.excluded_note_indices,
            self.timing_note_indices,
        ):
            if tuple(sorted(set(indices))) != indices:
                raise ValueError("INVALID_COMMON_INDICES")

        for metrics in (self.before, self.after):

            if metrics.common_note_count != len(expected):
                raise ValueError("COMMON_COUNT_MISMATCH")

            if metrics.evaluable_note_count != len(evaluable):
                raise ValueError("COMMON_EVALUABLE_MISMATCH")

            if metrics.excluded_note_count != len(excluded):
                raise ValueError("COMMON_EXCLUDED_MISMATCH")

            if metrics.timing_sample_count != len(timing):
                raise ValueError("COMMON_TIMING_MISMATCH")

        if self.before.input_source != self.after.input_source:
            raise ValueError("INPUT_SOURCE_MISMATCH")

        return self


MetricAxis = Literal[
    "matched_note_ratio",
    "timing_mae_ms",
    "duration_mae_ms",
    "extra_note_count",
]


class MetricAxisSupport(FrozenContract):

    metric_name: MetricAxis

    comparable: bool

    before_value: FiniteFloat | None
    after_value: FiniteFloat | None

    before_sample_count: Counter
    after_sample_count: Counter

    excluded_count: Counter | None

    reason_codes: tuple[Text, ...]
    evidence_refs: tuple[Text, ...]


class MetricSupportReport(FrozenContract):

    policy_version: Text

    axes: tuple[MetricAxisSupport, ...]

    comparable_axes: tuple[MetricAxis, ...]
    excluded_axes: tuple[MetricAxis, ...]

    evidence_refs: tuple[Text, ...]


# --------------------------------------------------
# Alignment evidence validation
# --------------------------------------------------

def _validate_alignment_evidence(
    snapshot: PracticeSnapshot,
    alignment: AlignmentResult,
) -> AlignmentResult:

    snapshot = PracticeSnapshot.model_validate(
        snapshot.model_dump()
    )

    alignment = AlignmentResult.model_validate(
        alignment.model_dump()
    )

    if snapshot.alignment_ref != alignment.alignment_id:
        raise ValueError("ALIGNMENT_REFERENCE_MISMATCH")

    for field in (
        "session_id",
        "attempt_id",
        "exercise_ref",
        "clock_id",
        "input_source",
        "evidence_type",
        "calibration_version",
        "geometry_version",
        "command_epoch",
        "alignment_policy_version",
    ):

        if (
            getattr(snapshot, field)
            != getattr(alignment, field)
        ):
            raise ValueError(
                f"ALIGNMENT_{field.upper()}_MISMATCH"
            )

    if snapshot.quality_ref != alignment.quality_ref:
        raise ValueError("QUALITY_REFERENCE_MISMATCH")

    if (
        snapshot.actual_config.model_dump()
        != alignment.actual_config.model_dump()
    ):
        raise ValueError("ACTUAL_CONFIG_MISMATCH")

    if (
        snapshot.timing_policy.model_dump()
        != alignment.timing_policy.model_dump()
    ):
        raise ValueError("TIMING_POLICY_MISMATCH")

    computation = compute_supported_metrics(alignment)

    if (
        snapshot.metrics.model_dump()
        != computation.metrics.model_dump()
    ):
        raise ValueError("SNAPSHOT_METRIC_MISMATCH")

    if (
        snapshot.denominators.model_dump()
        != computation.denominators.model_dump()
    ):
        raise ValueError("SNAPSHOT_DENOMINATOR_MISMATCH")

    if snapshot.formula_version != computation.formula_version:
        raise ValueError("FORMULA_VERSION_MISMATCH")

    # Confirm that the labels and original events agree.

    for pair in alignment.pairs:

        target = pair.target
        event = pair.event
        label = pair.classification

        if label == "extra":

            if target is not None or event is None:
                raise ValueError("INVALID_EXTRA_PAIR")

        elif label in ("matched", "wrong"):

            if target is None or event is None:
                raise ValueError("INVALID_ALIGNED_PAIR")

            same_note = (
                target.midi_note == event.midi_note
            )

            if same_note != (label == "matched"):
                raise ValueError("NOTE_LABEL_MISMATCH")

        elif label in ("missed", "unknown"):

            if target is None or event is not None:
                raise ValueError("INVALID_UNOBSERVED_PAIR")

        if event is not None:

            if event.input_status != "accepted_provisional":
                raise ValueError("INVALID_ALIGNED_EVENT")

            for field in (
                "session_id",
                "attempt_id",
                "clock_id",
                "command_epoch",
                "calibration_version",
                "geometry_version",
            ):

                if (
                    getattr(event, field)
                    != getattr(snapshot, field)
                ):
                    raise ValueError(
                        f"EVENT_{field.upper()}_MISMATCH"
                    )

            if event.source != snapshot.input_source:
                raise ValueError("INPUT_SOURCE_MISMATCH")

            if (
                event.config_version
                != snapshot.actual_config.config_version
            ):
                raise ValueError("EVENT_CONFIG_MISMATCH")

            if not (
                snapshot.start_ms
                <= event.t_ms
                < snapshot.end_ms
            ):
                raise ValueError("EVENT_OUTSIDE_ATTEMPT")

    return alignment


# --------------------------------------------------
# Common-range metric recomputation
# --------------------------------------------------

def recompute_common_metrics(
    before: PracticeSnapshot,
    after: PracticeSnapshot,
    before_alignment: AlignmentResult,
    after_alignment: AlignmentResult,
) -> CommonMetricComparison:

    scope = match_exercise_scope(
        before,
        after,
    )

    if scope.common_range is None:
        raise ValueError("NO_COMPARABLE_EXERCISE_SCOPE")

    if before.input_source != after.input_source:
        raise ValueError("INPUT_SOURCE_MISMATCH")

    evidence_blockers = _evidence_type_blocking_reasons(
        before,
        after,
    )

    if evidence_blockers:
        raise ValueError(evidence_blockers[0])

    before_alignment = _validate_alignment_evidence(
        before,
        before_alignment,
    )

    after_alignment = _validate_alignment_evidence(
        after,
        after_alignment,
    )

    common_range = scope.common_range

    indices = tuple(range(
        common_range.start_index,
        common_range.end_index + 1,
    ))

    before_pairs = {
        pair.target.note_index: pair
        for pair in before_alignment.pairs
        if pair.target is not None
    }

    after_pairs = {
        pair.target.note_index: pair
        for pair in after_alignment.pairs
        if pair.target is not None
    }

    evaluable_indices = []
    excluded_indices = []

    evidence_refs = set(
        _snapshot_evidence(before, after)
    )

    for index in indices:

        if (
            index not in before_pairs
            or index not in after_pairs
        ):
            raise ValueError("MISSING_COMMON_TARGET")

        left = before_pairs[index]
        right = after_pairs[index]

        # Do not match unrelated notes by index alone.

        for field in (
            "note_id",
            "midi_note",
            "virtual_key",
            "source_measure_id",
        ):

            if (
                getattr(left.target, field)
                != getattr(right.target, field)
            ):
                raise ValueError(
                    "COMMON_NOTE_IDENTITY_MISMATCH"
                )

        evidence_refs.update(left.evidence_refs)
        evidence_refs.update(right.evidence_refs)

        if (
            left.classification == "unknown"
            or right.classification == "unknown"
        ):

            excluded_indices.append(index)

        else:

            evaluable_indices.append(index)

    # Timing samples must refer to the same note indices
    # and be valid in both attempts.

    before_samples = {
        sample.note_index: sample
        for sample in before_alignment.timing_samples
    }

    after_samples = {
        sample.note_index: sample
        for sample in after_alignment.timing_samples
    }

    timing_indices = sorted(
        set(evaluable_indices)
        & set(before_samples)
        & set(after_samples)
    )

    def calculate(snapshot, pairs, samples):

        selected_pairs = [
            pairs[index]
            for index in evaluable_indices
        ]

        matched = sum(
            pair.classification == "matched"
            for pair in selected_pairs
        )

        wrong = sum(
            pair.classification == "wrong"
            for pair in selected_pairs
        )

        missed = sum(
            pair.classification == "missed"
            for pair in selected_pairs
        )

        denominator = len(evaluable_indices)

        ratio = (
            matched / denominator
            if denominator > 0
            else None
        )

        timing_count = len(timing_indices)

        timing_mae = (
            math.fsum(
                samples[index].absolute_error_ms
                for index in timing_indices
            ) / timing_count
            if timing_count > 0
            else None
        )

        refs = {
            snapshot.snapshot_id,
            snapshot.alignment_ref,
            snapshot.quality_ref,
            snapshot.actual_config_ref,
        }

        for index in indices:

            pair = pairs[index]

            refs.update(pair.evidence_refs)

            if pair.event is not None:
                refs.add(pair.event.event_id)

        for index in timing_indices:
            refs.update(samples[index].evidence_refs)

        return CommonRangeMetrics(

            snapshot_ref=snapshot.snapshot_id,
            alignment_ref=snapshot.alignment_ref,

            input_source=snapshot.input_source,

            common_note_count=len(indices),

            evaluable_note_count=denominator,
            excluded_note_count=len(excluded_indices),

            matched_note_count=matched,
            wrong_note_count=wrong,
            missed_note_count=missed,

            matched_note_ratio=ratio,

            timing_sample_count=timing_count,
            timing_mae_ms=timing_mae,

            evidence_refs=tuple(sorted(refs)),
        )

    before_metrics = calculate(
        before,
        before_pairs,
        before_samples,
    )

    after_metrics = calculate(
        after,
        after_pairs,
        after_samples,
    )

    evidence_refs.update(
        before_metrics.evidence_refs
    )

    evidence_refs.update(
        after_metrics.evidence_refs
    )

    return CommonMetricComparison(

        common_range=common_range,

        evaluable_note_indices=tuple(
            evaluable_indices
        ),

        excluded_note_indices=tuple(
            excluded_indices
        ),

        timing_note_indices=tuple(
            timing_indices
        ),

        before=before_metrics,
        after=after_metrics,

        evidence_refs=tuple(
            sorted(evidence_refs)
        ),
    )


# --------------------------------------------------
# Step 3: Check metric support
# --------------------------------------------------

def check_metric_support(
    before: PracticeSnapshot,
    after: PracticeSnapshot,
    common: CommonMetricComparison,
    policy: ComparisonPolicy,
) -> MetricSupportReport:

    scope = match_exercise_scope(
        before,
        after,
    )

    conditions = compare_actual_conditions(
        before,
        after,
    )

    if scope.common_range != common.common_range:
        raise ValueError("COMMON_RANGE_MISMATCH")

    for snapshot, metrics in (
        (before, common.before),
        (after, common.after),
    ):

        if snapshot.snapshot_id != metrics.snapshot_ref:
            raise ValueError("SNAPSHOT_REFERENCE_MISMATCH")

        if snapshot.alignment_ref != metrics.alignment_ref:
            raise ValueError("ALIGNMENT_REFERENCE_MISMATCH")

        if snapshot.input_source != metrics.input_source:
            raise ValueError("INPUT_SOURCE_MISMATCH")

    total = common.common_range.note_count

    evaluable_count = len(
        common.evaluable_note_indices
    )

    excluded_count = len(
        common.excluded_note_indices
    )

    timing_count = len(
        common.timing_note_indices
    )

    excluded_ratio = excluded_count / total

    timing_excluded_count = total - timing_count

    timing_excluded_ratio = (
        timing_excluded_count / total
    )

    common_reasons = set(
        conditions.blocking_reasons
    )

    # Current provisional safety policy:
    # hold comparison after calibration/geometry changes
    # until their compatibility is established.

    for item in conditions.differences:

        if item.field_name in (
            "calibration_version",
            "geometry_version",
        ):
            common_reasons.add(
                item.reason_code
            )

    for snapshot in (before, after):

        if snapshot.observation_status != "usable_provisional":

            common_reasons.add(
                "OBSERVATION_NOT_USABLE"
            )

    axes = []

    def add_axis(
        name,
        before_value,
        after_value,
        sample_count,
        excluded,
        reasons,
    ):

        axes.append(
            MetricAxisSupport(

                metric_name=name,

                comparable=not reasons,

                before_value=before_value,
                after_value=after_value,

                before_sample_count=sample_count,
                after_sample_count=sample_count,

                excluded_count=excluded,

                reason_codes=tuple(
                    sorted(reasons)
                ),

                evidence_refs=(
                    common.evidence_refs
                ),
            )
        )

    # Axis 1: Matched note ratio.

    ratio_reasons = set(common_reasons)

    if evaluable_count == 0:

        ratio_reasons.add(
            "NO_COMMON_EVALUABLE_NOTES"
        )

    if (
        evaluable_count
        < policy.min_evaluable_notes
    ):

        ratio_reasons.add(
            "INSUFFICIENT_NOTE_SAMPLES"
        )

    if (
        excluded_ratio
        > policy.max_excluded_note_ratio
    ):

        ratio_reasons.add(
            "EXCESSIVE_NOTE_EXCLUSION"
        )

    if (
        common.before.matched_note_ratio is None
        or common.after.matched_note_ratio is None
    ):

        ratio_reasons.add(
            "MATCHED_RATIO_UNAVAILABLE"
        )

    add_axis(

        "matched_note_ratio",

        common.before.matched_note_ratio,
        common.after.matched_note_ratio,

        evaluable_count,
        excluded_count,

        ratio_reasons,
    )

    # Axis 2: Timing MAE.

    timing_reasons = set(common_reasons)

    if timing_count == 0:

        timing_reasons.add(
            "NO_COMMON_TIMING_SAMPLES"
        )

    if timing_count < policy.min_timing_samples:

        timing_reasons.add(
            "INSUFFICIENT_TIMING_SAMPLES"
        )

    if (
        timing_excluded_ratio
        > policy.max_timing_excluded_ratio
    ):

        timing_reasons.add(
            "EXCESSIVE_TIMING_EXCLUSION"
        )

    if (
        before.timing_policy.model_dump()
        != after.timing_policy.model_dump()
    ):

        timing_reasons.add(
            "TIMING_POLICY_MISMATCH"
        )

    if (
        common.before.timing_mae_ms is None
        or common.after.timing_mae_ms is None
    ):

        timing_reasons.add(
            "TIMING_MAE_UNAVAILABLE"
        )

    add_axis(

        "timing_mae_ms",

        common.before.timing_mae_ms,
        common.after.timing_mae_ms,

        timing_count,
        timing_excluded_count,

        timing_reasons,
    )

    # Axis 3: Duration is not supported.

    add_axis(

        "duration_mae_ms",

        None,
        None,

        0,
        total,

        {"PRESS_RELEASE_NOT_DEFINED"},
    )

    # Axis 4: Extra events have no target note index.
    # Do not assign them to a common range arbitrarily.

    add_axis(

        "extra_note_count",

        None,
        None,

        0,
        None,

        {"EXTRA_EVENT_SCOPE_UNDEFINED"},
    )

    return MetricSupportReport(

        policy_version=policy.policy_version,

        axes=tuple(axes),

        comparable_axes=tuple(
            axis.metric_name
            for axis in axes
            if axis.comparable
        ),

        excluded_axes=tuple(
            axis.metric_name
            for axis in axes
            if not axis.comparable
        ),

        evidence_refs=common.evidence_refs,
    )


# --------------------------------------------------
# Final comparability contracts
# --------------------------------------------------

ComparisonScope = Literal[
    "same_conditions",
    "changed_conditions",
    "not_comparable",
]


class ComparisonContext(FrozenContract):

    session_id: Text


class ComparisonRequest(FrozenContract):

    before_snapshot: PracticeSnapshot
    after_snapshot: PracticeSnapshot

    before_alignment: AlignmentResult
    after_alignment: AlignmentResult

    policy: ComparisonPolicy


class ComparabilityReport(FrozenContract):

    schema_version: Literal["comparability-report.v1"]

    session_id: Text
    exercise_ref: Text | None

    before_snapshot_ref: Text
    after_snapshot_ref: Text

    before_attempt_id: Text
    after_attempt_id: Text

    comparison_scope: ComparisonScope

    comparable_axes: tuple[MetricAxis, ...]
    excluded_axes: tuple[MetricAxis, ...]

    condition_differences: tuple[
        ConditionDifference, ...
    ]

    caveats: tuple[Text, ...]
    evidence_refs: tuple[Text, ...]

    exercise_scope: ExerciseScopeMatch
    condition_comparison: ActualConditionComparison

    common_metrics: CommonMetricComparison | None

    metric_support: MetricSupportReport

    policy: ComparisonPolicy

    @model_validator(mode="after")
    def validate_report(self):

        if self.before_snapshot_ref == self.after_snapshot_ref:
            raise ValueError("SAME_SNAPSHOT")

        if self.before_attempt_id == self.after_attempt_id:
            raise ValueError("SAME_ATTEMPT")

        if self.comparable_axes != (
            self.metric_support.comparable_axes
        ):
            raise ValueError("COMPARABLE_AXES_MISMATCH")

        if self.excluded_axes != (
            self.metric_support.excluded_axes
        ):
            raise ValueError("EXCLUDED_AXES_MISMATCH")

        if set(self.comparable_axes) & set(self.excluded_axes):
            raise ValueError("OVERLAPPING_METRIC_AXES")

        axes = self.metric_support.axes

        expected_axes = {
            "matched_note_ratio",
            "timing_mae_ms",
            "duration_mae_ms",
            "extra_note_count",
        }

        names = [
            axis.metric_name
            for axis in axes
        ]

        if (
            len(names) != len(set(names))
            or set(names) != expected_axes
        ):
            raise ValueError("METRIC_AXIS_COVERAGE_MISMATCH")

        if self.comparable_axes != tuple(
            axis.metric_name
            for axis in axes
            if axis.comparable
        ):
            raise ValueError("INVALID_COMPARABLE_AXES")

        if self.excluded_axes != tuple(
            axis.metric_name
            for axis in axes
            if not axis.comparable
        ):
            raise ValueError("INVALID_EXCLUDED_AXES")

        for axis in axes:

            if axis.comparable:

                if (
                    axis.before_value is None
                    or axis.after_value is None
                ):
                    raise ValueError(
                        "COMPARABLE_METRIC_WITHOUT_VALUE"
                    )

                if (
                    axis.before_sample_count == 0
                    or axis.after_sample_count == 0
                ):
                    raise ValueError(
                        "COMPARABLE_METRIC_WITHOUT_SAMPLES"
                    )

                if axis.reason_codes:
                    raise ValueError(
                        "UNEXPECTED_AXIS_EXCLUSION_REASON"
                    )

            elif not axis.reason_codes:

                raise ValueError(
                    "MISSING_AXIS_EXCLUSION_REASON"
                )

            if not set(axis.evidence_refs).issubset(
                self.evidence_refs
            ):
                raise ValueError("MISSING_AXIS_EVIDENCE")

        if self.comparison_scope == "not_comparable":

            if self.comparable_axes:
                raise ValueError("INVALID_COMPARISON_SCOPE")

        else:

            if not self.comparable_axes:
                raise ValueError("NO_COMPARABLE_AXES")

            if self.common_metrics is None:
                raise ValueError("MISSING_COMMON_METRICS")

        if self.condition_differences != (
            self.condition_comparison.differences
        ):
            raise ValueError("CONDITION_DIFFERENCE_MISMATCH")

        for item in (
            self.exercise_scope,
            self.condition_comparison,
        ):

            if (
                item.before_snapshot_ref
                != self.before_snapshot_ref

                or item.after_snapshot_ref
                != self.after_snapshot_ref
            ):
                raise ValueError(
                    "SNAPSHOT_REFERENCE_MISMATCH"
                )

        if self.common_metrics is not None:

            if (
                self.common_metrics.common_range
                != self.exercise_scope.common_range
            ):
                raise ValueError("COMMON_RANGE_MISMATCH")

            if (
                self.common_metrics.before.snapshot_ref
                != self.before_snapshot_ref

                or self.common_metrics.after.snapshot_ref
                != self.after_snapshot_ref
            ):
                raise ValueError(
                    "COMMON_SNAPSHOT_REFERENCE_MISMATCH"
                )

        if (
            self.policy.policy_version
            != self.metric_support.policy_version
        ):
            raise ValueError("COMPARISON_POLICY_MISMATCH")

        required_refs = {
            self.before_snapshot_ref,
            self.after_snapshot_ref,
        }

        if not required_refs.issubset(self.evidence_refs):
            raise ValueError("MISSING_COMPARISON_EVIDENCE")

        expected_scope = classify_comparison_scope(
            self.exercise_scope,
            self.condition_comparison,
            self.metric_support,
        )

        if self.comparison_scope != expected_scope:
            raise ValueError("COMPARISON_SCOPE_MISMATCH")

        return self


# --------------------------------------------------
# Step 4: Classify comparison scope
# --------------------------------------------------

def classify_comparison_scope(
    exercise_scope: ExerciseScopeMatch,
    conditions: ActualConditionComparison,
    support: MetricSupportReport,
) -> ComparisonScope:
    """
    Classify comparability without calculating deltas.
    """

    if (
        exercise_scope.before_snapshot_ref
        != conditions.before_snapshot_ref

        or exercise_scope.after_snapshot_ref
        != conditions.after_snapshot_ref
    ):
        raise ValueError("SNAPSHOT_REFERENCE_MISMATCH")

    if exercise_scope.common_range is None:
        return "not_comparable"

    if conditions.blocking_reasons:
        return "not_comparable"

    if not support.comparable_axes:
        return "not_comparable"

    if (
        exercise_scope.scope_status == "partial_overlap"

        or conditions.has_changed_conditions
    ):
        return "changed_conditions"

    return "same_conditions"


def _build_blocked_metric_support(
    policy: ComparisonPolicy,
    reasons: tuple[str, ...],
    evidence_refs: tuple[str, ...],
) -> MetricSupportReport:

    if not reasons:
        raise ValueError("MISSING_COMPARISON_BLOCK_REASON")

    metric_names = (
        "matched_note_ratio",
        "timing_mae_ms",
        "duration_mae_ms",
        "extra_note_count",
    )

    axes = tuple(

        MetricAxisSupport(

            metric_name=name,

            comparable=False,

            before_value=None,
            after_value=None,

            before_sample_count=0,
            after_sample_count=0,

            excluded_count=None,

            reason_codes=tuple(
                sorted(set(reasons))
            ),

            evidence_refs=evidence_refs,
        )

        for name in metric_names
    )

    return MetricSupportReport(

        policy_version=policy.policy_version,

        axes=axes,

        comparable_axes=(),

        excluded_axes=metric_names,

        evidence_refs=evidence_refs,
    )


# --------------------------------------------------
# S-16 entry point
# --------------------------------------------------

def compare_attempt_conditions(
    request: ComparisonRequest,
    context: ComparisonContext,
) -> NodeResult[ComparabilityReport]:
    """
    S-16 entry point.

    Determine comparable metric axes and preserve
    the evidence required by S-17.

    Do not calculate intervention effects or select
    the next coaching action.
    """

    steps = (

        "match_exercise_scope",

        "compare_actual_conditions",

        "recompute_common_metrics",

        "check_metric_support",

        "classify_comparison_scope",
    )

    diagnostics = {

        step: Diagnostic(
            status="skipped",
            reason="NOT_EXECUTED",
        )

        for step in steps
    }

    current_step = "validate_comparison_request"

    try:

        # Validate the request and original evidence.

        request = ComparisonRequest.model_validate(
            request.model_dump()
        )

        context = ComparisonContext.model_validate(
            context.model_dump()
        )

        before = request.before_snapshot
        after = request.after_snapshot

        if (
            before.session_id != context.session_id

            or after.session_id != context.session_id
        ):
            raise ValueError("SESSION_MISMATCH")

        _validate_attempt_pair(
            before,
            after,
        )

        _validate_alignment_evidence(
            before,
            request.before_alignment,
        )

        _validate_alignment_evidence(
            after,
            request.after_alignment,
        )

        # Step 1: Match exercise scope.

        current_step = "match_exercise_scope"

        scope = match_exercise_scope(
            before,
            after,
        )

        diagnostics[current_step] = Diagnostic(

            status="success",

            reason=scope.scope_status,

            count=(
                scope.common_range.note_count

                if scope.common_range is not None

                else 0
            ),
        )

        # Step 2: Compare actual conditions.

        current_step = "compare_actual_conditions"

        conditions = compare_actual_conditions(
            before,
            after,
        )

        diagnostics[current_step] = Diagnostic(

            status="success",

            count=len(conditions.differences),
        )

        common = None

        blocking_reasons = set(
            conditions.blocking_reasons
        )

        if scope.common_range is None:

            blocking_reasons.update(
                scope.reason_codes
            )

        # Prepare common-range evidence if allowed.

        current_step = "recompute_common_metrics"

        if blocking_reasons:

            diagnostics[current_step] = Diagnostic(

                status="skipped",

                reason="COMPARISON_BLOCKED",
            )

        else:

            common = recompute_common_metrics(

                before,
                after,

                request.before_alignment,
                request.after_alignment,
            )

            diagnostics[current_step] = Diagnostic(

                status="success",

                count=len(
                    common.evaluable_note_indices
                ),
            )

        # Step 3: Check metric support.

        current_step = "check_metric_support"

        if common is None:

            support = _build_blocked_metric_support(

                request.policy,

                tuple(sorted(blocking_reasons)),

                _snapshot_evidence(
                    before,
                    after,
                ),
            )

        else:

            support = check_metric_support(

                before,
                after,

                common,

                request.policy,
            )

        diagnostics[current_step] = Diagnostic(

            status="success",

            count=len(
                support.comparable_axes
            ),
        )

        # Step 4: Classify comparison scope.

        current_step = "classify_comparison_scope"

        comparison_scope = classify_comparison_scope(

            scope,

            conditions,

            support,
        )

        diagnostics[current_step] = Diagnostic(

            status="success",

            reason=comparison_scope,
        )

        # Preserve comparison limitations.

        caveats = set(
            conditions.caveats
        )

        caveats.update(
            conditions.blocking_reasons
        )

        caveats.update(
            scope.reason_codes
        )

        for axis in support.axes:

            caveats.update(
                axis.reason_codes
            )

        if common is not None:

            if common.excluded_note_indices:

                caveats.add(
                    "COMMON_NOTE_EXCLUSIONS_APPLIED"
                )

            if len(common.timing_note_indices) < (
                common.common_range.note_count
            ):

                caveats.add(
                    "PAIRED_TIMING_SUBSET_ONLY"
                )

        if comparison_scope == "changed_conditions":

            caveats.add(
                "NO_EQUAL_DIFFICULTY_ASSUMPTION"
            )

        evidence_refs = set(
            _snapshot_evidence(
                before,
                after,
            )
        )

        evidence_refs.update(
            scope.evidence_refs
        )

        evidence_refs.update(
            conditions.evidence_refs
        )

        evidence_refs.update(
            support.evidence_refs
        )

        if common is not None:

            evidence_refs.update(
                common.evidence_refs
            )

        current_step = "finalize_comparability_report"

        report = ComparabilityReport(

            schema_version="comparability-report.v1",

            session_id=context.session_id,

            exercise_ref=(
                before.exercise_ref

                if before.exercise_ref
                == after.exercise_ref

                else None
            ),

            before_snapshot_ref=before.snapshot_id,

            after_snapshot_ref=after.snapshot_id,

            before_attempt_id=before.attempt_id,

            after_attempt_id=after.attempt_id,

            comparison_scope=comparison_scope,

            comparable_axes=support.comparable_axes,

            excluded_axes=support.excluded_axes,

            condition_differences=(
                conditions.differences
            ),

            caveats=tuple(
                sorted(caveats)
            ),

            evidence_refs=tuple(
                sorted(evidence_refs)
            ),

            exercise_scope=scope,

            condition_comparison=conditions,

            common_metrics=common,

            metric_support=support,

            policy=request.policy,
        )

        return NodeResult[ComparabilityReport](

            status="success",

            data=report,

            diagnostics=diagnostics,

            outcome=comparison_scope,
        )

    except ValueError as exc:

        message = str(exc)

        error_code = (

            message

            if message.isupper()
            and len(message) <= 100

            else "COMPARISON_VALIDATION_FAILED"
        )

        diagnostics[current_step] = Diagnostic(

            status="failed",

            error_code=error_code,

            reason="Comparison input or evidence validation failed.",

            retryable=False,
        )

        return NodeResult[ComparabilityReport](

            status="error",

            data=None,

            diagnostics=diagnostics,

            outcome=None,
        )

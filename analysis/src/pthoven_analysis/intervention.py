"""S-17: deterministic intervention evaluation."""

from __future__ import annotations

import math

from typing import Literal

from pydantic import FiniteFloat, model_validator

from .contracts import (
    AlignmentResult,
    Counter,
    Diagnostic,
    FrozenContract,
    FrozenPracticeConfig,
    Milliseconds,
    NodeResult,
    PracticeSnapshot,
    Text,
)

from .comparison import (
    CommonNoteRange,
    MetricSupportReport,
    ComparabilityReport,
    ComparisonScope,
    compare_actual_conditions,
    match_exercise_scope,
)
from .review_targets import TargetSamples, target_samples

# --------------------------------------------------
# Metric delta contracts
# --------------------------------------------------

SupportedMetric = Literal[
    "matched_note_ratio",
    "timing_mae_ms",
]


MetricDirection = Literal[
    "increased",
    "decreased",
    "unchanged",
]


ImprovementDirection = Literal[
    "improved",
    "worsened",
    "unchanged",
]


def _subtract(
    after: float,
    before: float,
) -> float:

    value = after - before

    if math.isclose(
        value,
        0.0,
        rel_tol=0.0,
        abs_tol=1e-12,
    ):
        return 0.0

    return value


def _direction(value: float) -> str:

    if value > 0:
        return "increased"

    if value < 0:
        return "decreased"

    return "unchanged"


def _improvement_direction(
    value: float,
) -> str:

    if value > 0:
        return "improved"

    if value < 0:
        return "worsened"

    return "unchanged"


class MetricDelta(FrozenContract):

    metric_name: SupportedMetric

    unit: Literal["ratio", "ms"]

    before_value: FiniteFloat
    after_value: FiniteFloat

    delta: FiniteFloat

    improvement: FiniteFloat

    direction: MetricDirection

    improvement_direction: ImprovementDirection

    before_sample_count: Counter
    after_sample_count: Counter

    excluded_count: Counter | None

    input_source: Text
    formula_version: Text

    before_snapshot_ref: Text
    after_snapshot_ref: Text

    evidence_refs: tuple[Text, ...]

    @model_validator(mode="after")
    def validate_delta(self):

        if (
            self.before_sample_count == 0
            or self.after_sample_count == 0
        ):
            raise ValueError("MISSING_DELTA_SAMPLES")

        if (
            self.before_sample_count
            != self.after_sample_count
        ):
            raise ValueError("DELTA_SAMPLE_COUNT_MISMATCH")

        if self.metric_name == "matched_note_ratio":

            if self.unit != "ratio":
                raise ValueError("INVALID_RATIO_UNIT")

            if not (
                0 <= self.before_value <= 1
                and 0 <= self.after_value <= 1
            ):
                raise ValueError("INVALID_RATIO_VALUE")

        else:

            if self.unit != "ms":
                raise ValueError("INVALID_TIMING_UNIT")

            if (
                self.before_value < 0
                or self.after_value < 0
            ):
                raise ValueError("INVALID_TIMING_VALUE")

        expected_delta = _subtract(
            self.after_value,
            self.before_value,
        )

        if self.delta != expected_delta:
            raise ValueError("DELTA_VALUE_MISMATCH")

        expected_improvement = (
            expected_delta
            if self.metric_name == "matched_note_ratio"
            else -expected_delta
        )

        if self.improvement != expected_improvement:
            raise ValueError("IMPROVEMENT_VALUE_MISMATCH")

        if self.direction != _direction(
            self.delta
        ):
            raise ValueError("DELTA_DIRECTION_MISMATCH")

        if self.improvement_direction != (
            _improvement_direction(
                self.improvement
            )
        ):
            raise ValueError("IMPROVEMENT_DIRECTION_MISMATCH")

        return self


class MetricDeltaReport(FrozenContract):

    before_snapshot_ref: Text
    after_snapshot_ref: Text

    comparison_scope: ComparisonScope

    metric_deltas: tuple[MetricDelta, ...]

    excluded_axes: tuple[Text, ...]

    evidence_refs: tuple[Text, ...]

    @model_validator(mode="after")
    def validate_report(self):

        names = [
            item.metric_name
            for item in self.metric_deltas
        ]

        if len(names) != len(set(names)):
            raise ValueError("DUPLICATE_METRIC_DELTA")

        if set(names) & set(self.excluded_axes):
            raise ValueError("EXCLUDED_METRIC_HAS_DELTA")

        if self.comparison_scope == "not_comparable":

            if self.metric_deltas:
                raise ValueError("UNSUPPORTED_COMPARISON")

        for item in self.metric_deltas:

            if (
                item.before_snapshot_ref
                != self.before_snapshot_ref

                or item.after_snapshot_ref
                != self.after_snapshot_ref
            ):
                raise ValueError("DELTA_REFERENCE_MISMATCH")

            if not set(item.evidence_refs).issubset(
                self.evidence_refs
            ):
                raise ValueError("MISSING_DELTA_EVIDENCE")

        return self


# --------------------------------------------------
# Step 1: Compute supported metric deltas
# --------------------------------------------------

def compute_supported_deltas(
    report: ComparabilityReport,
) -> MetricDeltaReport:

    report = ComparabilityReport.model_validate(
        report.model_dump()
    )

    deltas = []

    evidence_refs = set(
        report.evidence_refs
    )

    if report.comparison_scope == "not_comparable":

        return MetricDeltaReport(

            before_snapshot_ref=(
                report.before_snapshot_ref
            ),

            after_snapshot_ref=(
                report.after_snapshot_ref
            ),

            comparison_scope=report.comparison_scope,

            metric_deltas=(),

            excluded_axes=report.excluded_axes,

            evidence_refs=tuple(
                sorted(evidence_refs)
            ),
        )

    common = report.common_metrics

    if common is None:
        raise ValueError("MISSING_COMMON_METRICS")

    if (
        common.before.input_source
        != common.after.input_source
    ):
        raise ValueError("INPUT_SOURCE_MISMATCH")

    for axis in report.metric_support.axes:

        if not axis.comparable:
            continue

        name = axis.metric_name

        if name not in (
            "matched_note_ratio",
            "timing_mae_ms",
        ):
            raise ValueError("UNSUPPORTED_METRIC_DELTA")

        before_value = getattr(
            common.before,
            name,
        )

        after_value = getattr(
            common.after,
            name,
        )

        if (
            before_value is None
            or after_value is None
        ):
            raise ValueError("MISSING_COMPARABLE_VALUE")

        if (
            axis.before_value != before_value
            or axis.after_value != after_value
        ):
            raise ValueError("METRIC_AXIS_VALUE_MISMATCH")

        if name == "matched_note_ratio":

            unit = "ratio"

            before_count = (
                common.before.evaluable_note_count
            )

            after_count = (
                common.after.evaluable_note_count
            )

            excluded_count = len(
                common.excluded_note_indices
            )

        else:

            unit = "ms"

            before_count = (
                common.before.timing_sample_count
            )

            after_count = (
                common.after.timing_sample_count
            )

            excluded_count = (

                common.common_range.note_count
                - len(common.timing_note_indices)
            )

        if (
            axis.before_sample_count != before_count
            or axis.after_sample_count != after_count
        ):
            raise ValueError("METRIC_AXIS_COUNT_MISMATCH")

        if axis.excluded_count != excluded_count:
            raise ValueError("METRIC_EXCLUSION_MISMATCH")

        delta = _subtract(
            after_value,
            before_value,
        )

        improvement = (

            delta

            if name == "matched_note_ratio"

            else -delta
        )

        refs = {

            report.before_snapshot_ref,
            report.after_snapshot_ref,

            *axis.evidence_refs,

            *common.before.evidence_refs,
            *common.after.evidence_refs,
        }

        evidence_refs.update(refs)

        deltas.append(
            MetricDelta(

                metric_name=name,

                unit=unit,

                before_value=before_value,
                after_value=after_value,

                delta=delta,

                improvement=improvement,

                direction=_direction(delta),

                improvement_direction=(
                    _improvement_direction(
                        improvement
                    )
                ),

                before_sample_count=before_count,

                after_sample_count=after_count,

                excluded_count=excluded_count,

                input_source=(
                    common.before.input_source
                ),

                formula_version=(
                    "common-metric-delta.v1"
                ),

                before_snapshot_ref=(
                    report.before_snapshot_ref
                ),

                after_snapshot_ref=(
                    report.after_snapshot_ref
                ),

                evidence_refs=tuple(
                    sorted(refs)
                ),
            )
        )

    return MetricDeltaReport(

        before_snapshot_ref=(
            report.before_snapshot_ref
        ),

        after_snapshot_ref=(
            report.after_snapshot_ref
        ),

        comparison_scope=report.comparison_scope,

        metric_deltas=tuple(deltas),

        excluded_axes=report.excluded_axes,

        evidence_refs=tuple(
            sorted(evidence_refs)
        ),
    )


# --------------------------------------------------
# Predeclared review criteria contracts
# --------------------------------------------------

CriterionOperator = Literal[
    "min_improvement",
    "after_at_least",
    "after_at_most",
    "max_degradation",
]


QualityMetric = Literal["evaluable_note_count", "unknown_note_count"]
QUALITY_OPERATORS = {"evaluable_note_count": "after_at_least",
                     "unknown_note_count": "after_at_most"}


class ReviewCriterion(FrozenContract):

    criterion_id: Text

    metric_name: SupportedMetric | QualityMetric

    operator: CriterionOperator

    threshold: FiniteFloat

    required: bool

    @model_validator(mode="after")
    def validate_criterion(self):
        if self.metric_name in QUALITY_OPERATORS:
            if self.operator != QUALITY_OPERATORS[self.metric_name]:
                raise ValueError("INVALID_QUALITY_OPERATOR")
            if not self.threshold.is_integer():
                raise ValueError("NON_INTEGER_COUNT_THRESHOLD")

        if self.threshold < 0:
            raise ValueError("NEGATIVE_CRITERION_THRESHOLD")

        if self.metric_name == "matched_note_ratio":

            if self.threshold > 1:
                raise ValueError("INVALID_RATIO_THRESHOLD")

        return self


class PredeclaredReview(FrozenContract):

    review_id: Text

    intervention_id: Text

    baseline_snapshot_ref: Text

    declared_state_version: Counter

    declaration_ref: Text

    criteria: tuple[ReviewCriterion, ...]
    target_range: CommonNoteRange | None = None

    @model_validator(mode="after")
    def validate_review(self):
        for criterion in self.criteria:
            if criterion.metric_name in QUALITY_OPERATORS:
                if self.target_range is None:
                    raise ValueError("MISSING_DECLARED_TARGET_RANGE")
                if criterion.threshold > self.target_range.note_count:
                    raise ValueError("COUNT_EXCEEDS_TARGET_RANGE")

        ids = [

            item.criterion_id

            for item in self.criteria
        ]

        if len(ids) != len(set(ids)):
            raise ValueError("DUPLICATE_CRITERION_ID")

        return self


InterventionLifecycle = Literal[
    "queued",
    "applied",
    "rejected",
    "expired_before_apply",
    "reconciliation_required",
    "confirmed_applied",
    "confirmed_not_applied",
    "unresolved",
]


class InterventionEvidence(FrozenContract):
    """
    Internal adapter contract for S-17.

    Must be populated from trusted S-15 and
    predeclared review records.
    """

    intervention_id: Text

    command_ref: Text

    session_id: Text

    baseline_snapshot_ref: Text

    lifecycle: InterventionLifecycle

    effective_attempt_ref: Text | None

    actual_config: FrozenPracticeConfig | None

    actual_config_ref: Text | None

    applied_at_ms: Milliseconds | None

    applied_clock_id: Text | None

    review_declaration_ref: Text | None

    reconciliation_reason: Text | None

    evidence_refs: tuple[Text, ...]

    @model_validator(mode="after")
    def validate_evidence(self):

        if self.lifecycle in (
            "applied",
            "confirmed_applied",
        ):

            required = (

                self.effective_attempt_ref,

                self.actual_config,

                self.actual_config_ref,

                self.applied_at_ms,

                self.applied_clock_id,
            )

            if any(
                value is None
                for value in required
            ):
                raise ValueError(
                    "INCOMPLETE_APPLIED_EVIDENCE"
                )

        return self


CriterionStatus = Literal[
    "met",
    "not_met",
    "unavailable",
]


class CriterionResult(FrozenContract):

    criterion_id: Text

    metric_name: SupportedMetric | QualityMetric
    category: Literal["observation", "performance"] = "performance"
    scope: Literal["common", "followup_target"] = "common"
    note_range: CommonNoteRange | None = None
    denominator: Counter | None = None
    excluded_count: Counter | None = None
    exclusion_reasons: tuple[Text, ...] = ()

    operator: CriterionOperator

    threshold: FiniteFloat

    observed_value: FiniteFloat | None

    required: bool

    status: CriterionStatus

    reason_codes: tuple[Text, ...]

    evidence_refs: tuple[Text, ...]


class CriterionEvaluation(FrozenContract):
    target_samples: TargetSamples | None = None
    observation_status: Literal["sufficient", "insufficient", "unavailable"] | None = None

    intervention_ref: Text

    review_ref: Text | None

    criterion_results: tuple[CriterionResult, ...]

    evaluation_status: Literal[
        "met",
        "not_met",
        "unavailable",
    ]

    application_confirmed: bool

    reason_codes: tuple[Text, ...]

    evidence_refs: tuple[Text, ...]


# --------------------------------------------------
# Intervention evidence checks
# --------------------------------------------------

def _check_application_evidence(
    intervention: InterventionEvidence,
    before: PracticeSnapshot,
    after: PracticeSnapshot,
) -> tuple[str, ...]:

    if (

        intervention.session_id
        != before.session_id

        or intervention.session_id
        != after.session_id
    ):
        raise ValueError("INTERVENTION_SESSION_MISMATCH")

    if (
        intervention.baseline_snapshot_ref
        != before.snapshot_id
    ):
        raise ValueError("BASELINE_REFERENCE_MISMATCH")

    if intervention.lifecycle not in (
        "applied",
        "confirmed_applied",
    ):

        return (
            "INTERVENTION_APPLICATION_NOT_CONFIRMED",
        )

    reasons = set()

    if (
        intervention.effective_attempt_ref
        != after.attempt_id
    ):

        reasons.add(
            "EFFECTIVE_ATTEMPT_MISMATCH"
        )

    if (
        intervention.actual_config
        != after.actual_config
    ):

        reasons.add(
            "INTERVENTION_ACTUAL_CONFIG_MISMATCH"
        )

    if (
        intervention.actual_config_ref
        != after.actual_config_ref
    ):

        reasons.add(
            "ACTUAL_CONFIG_REFERENCE_MISMATCH"
        )

    if (
        intervention.intervention_id
        not in after.intervention_refs
    ):

        reasons.add(
            "INTERVENTION_NOT_LINKED_TO_SNAPSHOT"
        )

    if (
        intervention.applied_clock_id
        != after.clock_id
    ):

        reasons.add(
            "APPLICATION_CLOCK_MISMATCH"
        )

    elif (
        intervention.applied_at_ms is not None

        and intervention.applied_at_ms
        > after.start_ms
    ):

        reasons.add(
            "APPLICATION_AFTER_ATTEMPT_START"
        )

    if (
        intervention.applied_clock_id
        == before.clock_id

        and intervention.applied_at_ms is not None

        and intervention.applied_at_ms
        < before.end_ms
    ):

        reasons.add(
            "APPLICATION_BEFORE_BASELINE_END"
        )

    return tuple(
        sorted(reasons)
    )


# --------------------------------------------------
# Step 2: Check predeclared review criteria
# --------------------------------------------------

def check_predeclared_criteria(
    deltas: MetricDeltaReport,

    review: PredeclaredReview | None,

    intervention: InterventionEvidence,

    before: PracticeSnapshot,

    after: PracticeSnapshot,
    *,
    after_alignment: AlignmentResult | None = None,
    metric_support: MetricSupportReport | None = None,

) -> CriterionEvaluation:

    deltas = MetricDeltaReport.model_validate(
        deltas.model_dump()
    )

    intervention = InterventionEvidence.model_validate(
        intervention.model_dump()
    )

    before = PracticeSnapshot.model_validate(
        before.model_dump()
    )

    after = PracticeSnapshot.model_validate(
        after.model_dump()
    )

    if (
        deltas.before_snapshot_ref
        != before.snapshot_id

        or deltas.after_snapshot_ref
        != after.snapshot_id
    ):
        raise ValueError("DELTA_SNAPSHOT_MISMATCH")

    application_reasons = (
        _check_application_evidence(

            intervention,

            before,

            after,
        )
    )

    application_confirmed = not (
        application_reasons
    )

    reasons = set(
        application_reasons
    )

    evidence_refs = {

        before.snapshot_id,

        after.snapshot_id,

        intervention.intervention_id,

        intervention.command_ref,

        *intervention.evidence_refs,

        *deltas.evidence_refs,
    }

    if review is None:

        reasons.add(
            "PREDECLARED_REVIEW_MISSING"
        )

        return CriterionEvaluation(

            intervention_ref=(
                intervention.intervention_id
            ),

            review_ref=None,

            criterion_results=(),

            evaluation_status="unavailable",

            application_confirmed=(
                application_confirmed
            ),

            reason_codes=tuple(
                sorted(reasons)
            ),

            evidence_refs=tuple(
                sorted(evidence_refs)
            ),
        )

    review = PredeclaredReview.model_validate(
        review.model_dump()
    )

    evidence_refs.update({

        review.review_id,

        review.declaration_ref,
    })

    if (
        review.intervention_id
        != intervention.intervention_id
    ):
        raise ValueError("REVIEW_INTERVENTION_MISMATCH")

    if (
        review.baseline_snapshot_ref
        != before.snapshot_id
    ):
        raise ValueError("REVIEW_BASELINE_MISMATCH")

    if (
        review.declaration_ref
        != intervention.review_declaration_ref
    ):

        reasons.add(
            "REVIEW_DECLARATION_NOT_CONFIRMED"
        )

    if (
        review.declared_state_version
        > before.state_version
    ):

        reasons.add(
            "REVIEW_NOT_DECLARED_AT_BASELINE"
        )

    target = review.target_range
    samples = None
    observation = None
    if target is not None:
        evidence_refs.update({after.alignment_ref, after.quality_ref, after.actual_config_ref})
        if before.exercise_ref != after.exercise_ref:
            reasons.add("TARGET_EXERCISE_MISMATCH")
        if not reasons:
            samples = target_samples(after, target, after_alignment)
            if samples is None:
                reasons.add("TARGET_EVIDENCE_UNAVAILABLE")
        observation = "unavailable" if samples is None else "sufficient"
    elif deltas.comparison_scope == "not_comparable":
        reasons.add("COMPARISON_NOT_SUPPORTED")

    by_metric = {item.metric_name: item for item in deltas.metric_deltas}
    support = {axis.metric_name: axis for axis in metric_support.axes} if metric_support else {}
    common_range = match_exercise_scope(before, after).common_range
    results = []
    # Stable two-pass evaluation. A failed required observation condition never
    # becomes evidence of a performance failure.
    ordered = sorted(review.criteria, key=lambda c: c.metric_name not in QUALITY_OPERATORS)
    if samples and samples.unknown:
        observation = "insufficient"
        reasons.add("TARGET_NOT_FULLY_OBSERVED")

    for criterion in ordered:
        metric, op = criterion.metric_name, criterion.operator
        quality = metric in QUALITY_OPERATORS
        absolute = op in ("after_at_least", "after_at_most")
        use_target = target is not None and absolute
        delta = by_metric.get(metric)
        refs = set(evidence_refs)
        errors = reasons - {"TARGET_NOT_FULLY_OBSERVED", "OBSERVATION_INSUFFICIENT"}
        excluded = denominator = value = None
        exclusions = []
        if use_target and samples:
            if quality:
                denominator, excluded = target.note_count, 0
                value = (samples.evaluable if metric == "evaluable_note_count" else samples.unknown)
            else:
                ratio = metric == "matched_note_ratio"
                denominator = samples.evaluable if ratio else samples.timing_samples
                excluded = target.note_count - denominator
                if samples.unknown:
                    exclusions.append("UNKNOWN_TARGET_NOTES")
                if not ratio and denominator < samples.evaluable:
                    exclusions.append("NO_VALID_TARGET_TIMING")
                if denominator:
                    value = samples.matched / denominator if ratio else samples.timing_mae_ms
                else:
                    errors.add("CRITERION_METRIC_UNAVAILABLE")
        elif not use_target:
            if delta is None:
                errors.add("CRITERION_METRIC_UNAVAILABLE")
                axis = support.get(metric)
                if axis is not None:
                    refs.update(axis.evidence_refs)
                    exclusions.extend(axis.reason_codes)
                    if axis.excluded_count is not None:
                        denominator = axis.after_sample_count
                        excluded = axis.excluded_count
                if not exclusions:
                    exclusions.append("NO_SUPPORTED_COMMON_DELTA")
            else:
                refs.update(delta.evidence_refs)
                denominator = delta.after_sample_count
                excluded = delta.excluded_count
                if excluded:
                    exclusions.append("NO_COMMON_TIMING" if metric == "timing_mae_ms"
                                      else "NOT_COMMON_EVALUABLE")
                if absolute:
                    # Legacy reviews lack an explicit range. Never promote a
                    # partial intersection to a complete after-attempt target.
                    if (after.metrics.unknown_note_count or
                            (metric == "matched_note_ratio" and
                             denominator != after.metrics.evaluable_note_count)):
                        errors.add("INCOMPLETE_LEGACY_TARGET")
                    value = delta.after_value
                elif op == "min_improvement":
                    value = delta.improvement
                else:
                    value = max(0.0, -delta.improvement)

        if not quality and observation == "insufficient":
            errors.add("OBSERVATION_INSUFFICIENT")
        if errors or value is None:
            status, value = "unavailable", None
        else:
            limit = criterion.threshold
            satisfied = value >= limit if op in ("after_at_least", "min_improvement") else value <= limit
            satisfied = satisfied or math.isclose(value, limit, rel_tol=0.0, abs_tol=1e-12)
            status = "met" if satisfied else "not_met"
            if not satisfied:
                errors.add("QUALITY_THRESHOLD_NOT_MET" if quality else "CRITERION_THRESHOLD_NOT_MET")
                if quality and criterion.required:
                    observation = "insufficient"

        results.append(CriterionResult(
            criterion_id=criterion.criterion_id, metric_name=metric, operator=op,
            threshold=criterion.threshold, required=criterion.required,
            category="observation" if quality else "performance",
            scope="followup_target" if use_target else "common",
            note_range=target if use_target else common_range, denominator=denominator,
            excluded_count=excluded, exclusion_reasons=tuple(exclusions),
            observed_value=value, status=status, reason_codes=tuple(sorted(errors)),
            evidence_refs=tuple(sorted(refs)),
        ))

    required = [r for r in results if r.required and r.category == "performance"]
    if observation == "insufficient":
        reasons.add("OBSERVATION_INSUFFICIENT")
        evaluation_status = "unavailable"
    elif not required:
        evaluation_status = "unavailable"
        reasons.add("NO_REQUIRED_REVIEW_CRITERIA")
    elif any(r.status == "not_met" for r in required):
        evaluation_status = "not_met"
    elif any(r.status == "unavailable" for r in required):
        evaluation_status = "unavailable"
    else:
        evaluation_status = "met"

    for item in results:

        reasons.update(
            item.reason_codes
        )

    return CriterionEvaluation(
        target_samples=samples,
        observation_status=observation,

        intervention_ref=(
            intervention.intervention_id
        ),

        review_ref=review.review_id,

        criterion_results=tuple(results),

        evaluation_status=evaluation_status,

        application_confirmed=(
            application_confirmed
        ),

        reason_codes=tuple(
            sorted(reasons)
        ),

        evidence_refs=tuple(
            sorted(evidence_refs)
        ),
    )


# --------------------------------------------------
# Interpretation and review signal contracts
# --------------------------------------------------

ObservedTrend = Literal[
    "improved",
    "worsened",
    "mixed",
    "unchanged",
    "unavailable",
]


SummaryCode = Literal[
    "insufficient_comparison",
    "application_unconfirmed",
    "criterion_unavailable",
    "criteria_met",
    "criteria_not_met",
]


InterpretationScope = Literal[
    "same_condition_observation",
    "changed_condition_observation",
    "insufficient_evidence",
]


ReviewSignalCode = Literal[
    "collect_more_evidence",
    "verify_application",
    "review_criteria_availability",
    "review_current_intervention",
    "review_unmet_criteria",
    "consider_original_condition_check",
]


class ConditionInterpretation(FrozenContract):

    comparison_scope: ComparisonScope

    interpretation_scope: InterpretationScope

    observed_trend: ObservedTrend

    ability_improvement_confirmed: Literal[False]

    causal_effect_confirmed: Literal[False]

    original_condition_check_needed: bool

    limitations: tuple[Text, ...]

    evidence_refs: tuple[Text, ...]


class ReviewSignal(FrozenContract):

    signal_code: ReviewSignalCode

    intervention_ref: Text

    baseline_snapshot_ref: Text
    latest_snapshot_ref: Text

    requires_agent_review: Literal[True]

    automatic_action_allowed: Literal[False]

    original_condition_check_needed: bool

    reference_config: FrozenPracticeConfig | None

    reason_codes: tuple[Text, ...]

    evidence_refs: tuple[Text, ...]

    @model_validator(mode="after")
    def validate_signal(self):

        if self.original_condition_check_needed:

            if self.reference_config is None:
                raise ValueError(
                    "MISSING_REFERENCE_CONFIG"
                )

        elif self.reference_config is not None:

            raise ValueError(
                "UNEXPECTED_REFERENCE_CONFIG"
            )

        return self


# --------------------------------------------------
# Step 3: Separate conditions from ability
# --------------------------------------------------

def separate_condition_from_ability(
    report: ComparabilityReport,
    deltas: MetricDeltaReport,
) -> ConditionInterpretation:

    if (
        deltas.before_snapshot_ref
        != report.before_snapshot_ref

        or deltas.after_snapshot_ref
        != report.after_snapshot_ref
    ):
        raise ValueError("DELTA_REFERENCE_MISMATCH")

    if (
        deltas.comparison_scope
        != report.comparison_scope
    ):
        raise ValueError("COMPARISON_SCOPE_MISMATCH")

    if deltas != compute_supported_deltas(report):
        raise ValueError("DELTA_REPORT_MISMATCH")

    limitations = set(report.caveats)

    limitations.update({

        "OBSERVED_CHANGE_NOT_CAUSAL_EFFECT",

        "ABILITY_IMPROVEMENT_NOT_ESTABLISHED",

        "PHYSICAL_CONTACT_NOT_VERIFIED",
    })

    improvements = [
        item.improvement
        for item in deltas.metric_deltas
    ]

    if not improvements:

        observed_trend = "unavailable"

    else:

        positive = any(
            value > 0
            for value in improvements
        )

        negative = any(
            value < 0
            for value in improvements
        )

        if positive and negative:

            observed_trend = "mixed"

        elif positive:

            observed_trend = "improved"

        elif negative:

            observed_trend = "worsened"

        else:

            observed_trend = "unchanged"

    changed_practice_settings = any(

        item.field_name in (
            "bpm",
            "hint_level",
            "start_index",
            "end_index",
        )

        for item in report.condition_differences
    )

    original_condition_check_needed = False

    if (
        report.comparison_scope == "not_comparable"
        or not improvements
    ):

        interpretation_scope = (
            "insufficient_evidence"
        )

        limitations.add(
            "COMPARISON_EVIDENCE_INSUFFICIENT"
        )

    elif (
        report.comparison_scope
        == "changed_conditions"
    ):

        interpretation_scope = (
            "changed_condition_observation"
        )

        limitations.add(
            "CHANGED_CONDITIONS_ONLY"
        )

        if changed_practice_settings:

            original_condition_check_needed = True

            limitations.add(
                "ORIGINAL_CONDITION_CHECK_REQUIRED"
            )

    else:

        interpretation_scope = (
            "same_condition_observation"
        )

        limitations.add(
            "SINGLE_ATTEMPT_PAIR_LIMITATION"
        )

    if observed_trend == "mixed":

        limitations.add(
            "METRIC_TRADEOFF_PRESENT"
        )

    if not improvements:

        limitations.add(
            "NO_SUPPORTED_METRIC_CHANGE"
        )

    evidence_refs = {

        *report.evidence_refs,

        *deltas.evidence_refs,
    }

    return ConditionInterpretation(

        comparison_scope=report.comparison_scope,

        interpretation_scope=interpretation_scope,

        observed_trend=observed_trend,

        ability_improvement_confirmed=False,

        causal_effect_confirmed=False,

        original_condition_check_needed=(
            original_condition_check_needed
        ),

        limitations=tuple(
            sorted(limitations)
        ),

        evidence_refs=tuple(
            sorted(evidence_refs)
        ),
    )


# --------------------------------------------------
# Intervention summary classification
# --------------------------------------------------

def determine_summary_code(
    deltas: MetricDeltaReport,
    evaluation: CriterionEvaluation,
) -> SummaryCode:

    if (
        deltas.comparison_scope == "not_comparable"
        or not deltas.metric_deltas
    ):

        return "insufficient_comparison"

    if not evaluation.application_confirmed:

        return "application_unconfirmed"

    if evaluation.evaluation_status == "unavailable":

        return "criterion_unavailable"

    if evaluation.evaluation_status == "not_met":

        return "criteria_not_met"

    return "criteria_met"


# --------------------------------------------------
# Step 4: Emit review signal
# --------------------------------------------------

def emit_review_signal(
    deltas: MetricDeltaReport,
    evaluation: CriterionEvaluation,
    interpretation: ConditionInterpretation,
    before: PracticeSnapshot,
    after: PracticeSnapshot,
) -> ReviewSignal:

    if (
        deltas.before_snapshot_ref
        != before.snapshot_id

        or deltas.after_snapshot_ref
        != after.snapshot_id
    ):
        raise ValueError("DELTA_SNAPSHOT_MISMATCH")

    if (
        interpretation.comparison_scope
        != deltas.comparison_scope
    ):
        raise ValueError("INTERPRETATION_SCOPE_MISMATCH")

    summary_code = determine_summary_code(
        deltas,
        evaluation,
    )

    reasons = {

        *evaluation.reason_codes,

        *interpretation.limitations,
    }

    original_check = (
        interpretation.original_condition_check_needed
    )

    if summary_code == "insufficient_comparison":

        signal_code = "collect_more_evidence"

    elif summary_code == "application_unconfirmed":

        signal_code = "verify_application"

    elif summary_code == "criterion_unavailable":

        signal_code = "review_criteria_availability"

    elif summary_code == "criteria_not_met":

        signal_code = "review_unmet_criteria"

    elif interpretation.observed_trend in (
        "mixed",
        "worsened",
    ):

        signal_code = "review_current_intervention"

        reasons.add(
            "CRITERIA_MET_WITH_METRIC_TRADEOFF"
        )

    elif original_check:

        signal_code = (
            "consider_original_condition_check"
        )

    else:

        signal_code = "review_current_intervention"

    evidence_refs = {

        before.snapshot_id,

        after.snapshot_id,

        *deltas.evidence_refs,

        *evaluation.evidence_refs,

        *interpretation.evidence_refs,
    }

    return ReviewSignal(

        signal_code=signal_code,

        intervention_ref=(
            evaluation.intervention_ref
        ),

        baseline_snapshot_ref=before.snapshot_id,

        latest_snapshot_ref=after.snapshot_id,

        requires_agent_review=True,

        automatic_action_allowed=False,

        original_condition_check_needed=(
            original_check
        ),

        reference_config=(

            before.actual_config

            if original_check

            else None
        ),

        reason_codes=tuple(
            sorted(reasons)
        ),

        evidence_refs=tuple(
            sorted(evidence_refs)
        ),
    )


# --------------------------------------------------
# S-17 final contracts
# --------------------------------------------------

class InterventionContext(FrozenContract):

    session_id: Text


class InterventionRequest(FrozenContract):

    comparison_id: Text

    comparability_report: ComparabilityReport

    before_snapshot: PracticeSnapshot

    after_snapshot: PracticeSnapshot

    intervention: InterventionEvidence

    review: PredeclaredReview | None


class InterventionComparison(FrozenContract):

    schema_version: Literal[
        "intervention-comparison.v1"
    ]

    comparison_id: Text

    session_id: Text

    intervention_ref: Text

    before_snapshot_ref: Text

    after_snapshot_ref: Text

    comparison_scope: ComparisonScope

    summary_code: SummaryCode

    observed_trend: ObservedTrend

    metric_deltas: tuple[MetricDelta, ...]

    criterion_results: tuple[CriterionResult, ...]

    criterion_evaluation: CriterionEvaluation

    application_confirmed: bool

    interpretation: ConditionInterpretation

    limitations: tuple[Text, ...]

    next_review_signal: ReviewSignal

    excluded_axes: tuple[Text, ...]

    evidence_refs: tuple[Text, ...]

    @model_validator(mode="after")
    def validate_comparison(self):

        if (
            self.before_snapshot_ref
            == self.after_snapshot_ref
        ):
            raise ValueError("SAME_SNAPSHOT")

        if self.criterion_results != (
            self.criterion_evaluation.criterion_results
        ):
            raise ValueError("CRITERION_RESULTS_MISMATCH")

        if self.application_confirmed != (
            self.criterion_evaluation.application_confirmed
        ):
            raise ValueError("APPLICATION_STATUS_MISMATCH")

        if self.observed_trend != (
            self.interpretation.observed_trend
        ):
            raise ValueError("OBSERVED_TREND_MISMATCH")

        if self.comparison_scope != (
            self.interpretation.comparison_scope
        ):
            raise ValueError("COMPARISON_SCOPE_MISMATCH")

        if self.intervention_ref != (
            self.criterion_evaluation.intervention_ref
        ):
            raise ValueError("INTERVENTION_REFERENCE_MISMATCH")

        signal = self.next_review_signal

        if (
            signal.intervention_ref
            != self.intervention_ref

            or signal.baseline_snapshot_ref
            != self.before_snapshot_ref

            or signal.latest_snapshot_ref
            != self.after_snapshot_ref
        ):
            raise ValueError("REVIEW_SIGNAL_REFERENCE_MISMATCH")

        if signal.original_condition_check_needed != (
            self.interpretation.original_condition_check_needed
        ):
            raise ValueError("REFERENCE_CHECK_MISMATCH")

        delta_report = MetricDeltaReport(

            before_snapshot_ref=(
                self.before_snapshot_ref
            ),

            after_snapshot_ref=(
                self.after_snapshot_ref
            ),

            comparison_scope=self.comparison_scope,

            metric_deltas=self.metric_deltas,

            excluded_axes=self.excluded_axes,

            evidence_refs=self.evidence_refs,
        )

        if self.summary_code != determine_summary_code(

            delta_report,

            self.criterion_evaluation,
        ):
            raise ValueError("SUMMARY_CODE_MISMATCH")

        if self.comparison_scope == "not_comparable":

            if self.metric_deltas:
                raise ValueError("UNSUPPORTED_COMPARISON")

        required_refs = {

            self.before_snapshot_ref,

            self.after_snapshot_ref,

            self.intervention_ref,

            *self.criterion_evaluation.evidence_refs,

            *self.interpretation.evidence_refs,

            *signal.evidence_refs,
        }

        if not required_refs.issubset(
            self.evidence_refs
        ):
            raise ValueError("MISSING_COMPARISON_EVIDENCE")

        if not set(
            self.interpretation.limitations
        ).issubset(self.limitations):

            raise ValueError("MISSING_INTERPRETATION_LIMITATIONS")

        return self


# --------------------------------------------------
# S-17 input validation
# --------------------------------------------------

def _validate_intervention_request(
    request: InterventionRequest,
    context: InterventionContext,
) -> None:

    before = request.before_snapshot
    after = request.after_snapshot

    report = request.comparability_report

    intervention = request.intervention

    if any(

        session_id != context.session_id

        for session_id in (

            before.session_id,

            after.session_id,

            report.session_id,

            intervention.session_id,
        )
    ):
        raise ValueError("SESSION_MISMATCH")

    if (
        report.before_snapshot_ref
        != before.snapshot_id

        or report.after_snapshot_ref
        != after.snapshot_id
    ):
        raise ValueError("REPORT_SNAPSHOT_MISMATCH")

    if (
        report.before_attempt_id
        != before.attempt_id

        or report.after_attempt_id
        != after.attempt_id
    ):
        raise ValueError("REPORT_ATTEMPT_MISMATCH")

    # Recheck identity and condition metadata.
    # Do not execute S-16 again.

    scope = match_exercise_scope(
        before,
        after,
    )

    if report.exercise_scope != scope:

        raise ValueError("REPORT_EXERCISE_SCOPE_MISMATCH")

    conditions = compare_actual_conditions(
        before,
        after,
    )

    if report.condition_comparison != conditions:

        raise ValueError("REPORT_CONDITIONS_MISMATCH")

    if (
        intervention.baseline_snapshot_ref
        != before.snapshot_id
    ):
        raise ValueError("BASELINE_REFERENCE_MISMATCH")

    common = report.common_metrics

    if common is not None:

        for snapshot, metrics in (

            (before, common.before),

            (after, common.after),
        ):

            if (
                metrics.alignment_ref
                != snapshot.alignment_ref
            ):
                raise ValueError(
                    "ALIGNMENT_REFERENCE_MISMATCH"
                )

            if (
                metrics.input_source
                != snapshot.input_source
            ):
                raise ValueError(
                    "INPUT_SOURCE_MISMATCH"
                )

            if (
                metrics.evaluable_note_count
                > snapshot.metrics.evaluable_note_count
            ):
                raise ValueError(
                    "INVALID_COMMON_EVALUABLE_COUNT"
                )

            if (
                metrics.matched_note_count
                > snapshot.metrics.matched_note_count
            ):
                raise ValueError(
                    "INVALID_COMMON_MATCHED_COUNT"
                )

            if (
                metrics.timing_sample_count
                > snapshot.metrics.timing_sample_count
            ):
                raise ValueError(
                    "INVALID_COMMON_TIMING_COUNT"
                )

    required_refs = {

        before.snapshot_id,

        after.snapshot_id,

        before.alignment_ref,

        after.alignment_ref,

        before.quality_ref,

        after.quality_ref,
    }

    if not required_refs.issubset(
        report.evidence_refs
    ):
        raise ValueError("MISSING_REPORT_EVIDENCE")


# --------------------------------------------------
# S-17 entry point
# --------------------------------------------------

def evaluate_intervention(
    request: InterventionRequest,
    context: InterventionContext,
    *,
    after_alignment: AlignmentResult | None = None,
) -> NodeResult[InterventionComparison]:

    steps = (

        "compute_supported_deltas",

        "check_predeclared_criteria",

        "separate_condition_from_ability",

        "emit_review_signal",
    )

    diagnostics = {

        step: Diagnostic(

            status="skipped",

            reason="NOT_EXECUTED",
        )

        for step in steps
    }

    current_step = "validate_intervention_request"

    try:

        request = InterventionRequest.model_validate(
            request.model_dump()
        )

        context = InterventionContext.model_validate(
            context.model_dump()
        )

        _validate_intervention_request(

            request,

            context,
        )

        before = request.before_snapshot
        after = request.after_snapshot

        report = request.comparability_report

        intervention = request.intervention

        # Step 1: Compute metric deltas.

        current_step = "compute_supported_deltas"

        deltas = compute_supported_deltas(
            report
        )

        diagnostics[current_step] = Diagnostic(

            status="success",

            count=len(deltas.metric_deltas),
        )

        # Step 2: Check predeclared criteria.

        current_step = "check_predeclared_criteria"

        evaluation = check_predeclared_criteria(

            deltas,

            request.review,

            intervention,

            before,

            after,
            after_alignment=after_alignment,
            metric_support=report.metric_support,
        )

        diagnostics[current_step] = Diagnostic(

            status="success",

            reason=evaluation.evaluation_status,

            count=len(
                evaluation.criterion_results
            ),
        )

        # Step 3: Determine interpretation limits.

        current_step = (
            "separate_condition_from_ability"
        )

        interpretation = (
            separate_condition_from_ability(

                report,

                deltas,
            )
        )

        diagnostics[current_step] = Diagnostic(

            status="success",

            reason=(
                interpretation.interpretation_scope
            ),
        )

        # Step 4: Prepare review signal.

        current_step = "emit_review_signal"

        signal = emit_review_signal(

            deltas,

            evaluation,

            interpretation,

            before,

            after,
        )

        diagnostics[current_step] = Diagnostic(

            status="success",

            reason=signal.signal_code,
        )

        # Finalize the immutable comparison result.

        current_step = (
            "finalize_intervention_comparison"
        )

        summary_code = determine_summary_code(

            deltas,

            evaluation,
        )

        limitations = {

            *interpretation.limitations,

            *evaluation.reason_codes,
        }

        if not evaluation.application_confirmed:

            limitations.add(
                "INTERVENTION_ATTRIBUTION_UNAVAILABLE"
            )

        evidence_refs = {

            *report.evidence_refs,

            *deltas.evidence_refs,

            *evaluation.evidence_refs,

            *interpretation.evidence_refs,

            *signal.evidence_refs,

            intervention.intervention_id,
        }

        comparison = InterventionComparison(

            schema_version=(
                "intervention-comparison.v1"
            ),

            comparison_id=request.comparison_id,

            session_id=context.session_id,

            intervention_ref=(
                intervention.intervention_id
            ),

            before_snapshot_ref=before.snapshot_id,

            after_snapshot_ref=after.snapshot_id,

            comparison_scope=(
                report.comparison_scope
            ),

            summary_code=summary_code,

            observed_trend=(
                interpretation.observed_trend
            ),

            metric_deltas=deltas.metric_deltas,

            criterion_results=(
                evaluation.criterion_results
            ),

            criterion_evaluation=evaluation,

            application_confirmed=(
                evaluation.application_confirmed
            ),

            interpretation=interpretation,

            limitations=tuple(
                sorted(limitations)
            ),

            next_review_signal=signal,

            excluded_axes=deltas.excluded_axes,

            evidence_refs=tuple(
                sorted(evidence_refs)
            ),
        )

        # Keep the official S-17 outcome values.

        if summary_code == "insufficient_comparison":

            outcome = "insufficient_comparison"

        elif summary_code in (

            "application_unconfirmed",

            "criterion_unavailable",
        ):

            outcome = "criterion_unavailable"

        else:

            outcome = "comparison_ready"

        return NodeResult[InterventionComparison](

            status="success",

            data=comparison,

            diagnostics=diagnostics,

            outcome=outcome,
        )

    except ValueError as exc:

        message = str(exc)

        error_code = (

            message

            if message.isupper()
            and len(message) <= 100

            else "INTERVENTION_VALIDATION_FAILED"
        )

        diagnostics[current_step] = Diagnostic(

            status="failed",

            error_code=error_code,

            reason=(
                "Intervention request or evidence "
                "validation failed."
            ),

            retryable=False,
        )

        return NodeResult[InterventionComparison](

            status="error",

            data=None,

            diagnostics=diagnostics,

            outcome=None,
        )

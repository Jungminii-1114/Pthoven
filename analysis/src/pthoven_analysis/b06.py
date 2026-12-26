
"""B-06: intervention comparison orchestration."""

from __future__ import annotations

from typing import Callable, Literal, TYPE_CHECKING

from pydantic import model_serializer, model_validator

from .execution import (
    ExecutionState,
    ExecutionInterrupted,
    check_execution_state,
)

from .contracts import (
    Counter,
    Diagnostic,
    FrozenContract,
    NodeResult,
    Text,
)

from .storage import (
    PracticeStore,
    StorageError,
)

from .comparison import (
    ComparabilityReport,
    ComparisonContext,
    ComparisonPolicy,
    ComparisonRequest,
    compare_attempt_conditions,
)

from .intervention import (
    CriterionEvaluation,
    check_predeclared_criteria,
    compute_supported_deltas,
    InterventionComparison,
    InterventionContext,
    InterventionEvidence,
    InterventionRequest,
    PredeclaredReview,
    evaluate_intervention,
)

from .storage import StorageConflictError
from .evaluation_links import EvaluationComparison, EvaluationSources, compare_evaluations

if TYPE_CHECKING:
    from .comparison_storage import ComparisonStore

# --------------------------------------------------
# B-06 execution contracts
# --------------------------------------------------

class B06Request(FrozenContract):

    comparison_id: Text

    review_event_id: Text

    before_snapshot_ref: Text
    after_snapshot_ref: Text

    intervention: InterventionEvidence

    review: PredeclaredReview | None

    policy: ComparisonPolicy


class B06Context(FrozenContract):

    session_id: Text

    command_epoch: Counter


class B06ExecutionState(ExecutionState):
    """Execution state used by the B-06 interface."""

ExecutionStateReader = Callable[
    [],
    B06ExecutionState,
]


# --------------------------------------------------
# Review event contracts
# --------------------------------------------------

ReviewEventType = Literal[
    "intervention_review_ready",
    "intervention_review_deferred",
]


class ReassessmentEvent(FrozenContract):

    schema_version: Literal[
        "reassessment-event.v1"
    ]

    event_id: Text

    event_type: ReviewEventType

    session_id: Text

    command_epoch: Counter

    snapshot_ref: Text

    baseline_snapshot_ref: Text

    state_version: Counter

    intervention_ref: Text

    comparison_ref: Text

    source: Literal["B-06"]

    target: Literal["B-04"]

    reason_codes: tuple[Text, ...]

    evidence_refs: tuple[Text, ...]

    requires_agent_review: Literal[True]

    automatic_action_allowed: Literal[False]


class TargetReview(FrozenContract):
    """Retain the submitted declaration for B-07 replay, even without a delta."""
    review: PredeclaredReview
    intervention: InterventionEvidence
    evaluation: CriterionEvaluation


class B06Result(FrozenContract):
    evaluation_comparison: EvaluationComparison | None = None
    target_review: TargetReview | None = None

    @model_serializer(mode="wrap")
    def serialize_optional_extension(self, handler):
        record = handler(self)
        if self.evaluation_comparison is None:
            record.pop("evaluation_comparison", None)
        return record

    comparison_id: Text

    comparability_report: ComparabilityReport

    intervention_comparison: (
        InterventionComparison | None
    )

    reassessment_event: ReassessmentEvent

    @model_validator(mode="after")
    def validate_result(self):

        report = self.comparability_report

        comparison = self.intervention_comparison

        event = self.reassessment_event
        extra = self.evaluation_comparison
        if extra and (extra.before_snapshot_ref != report.before_snapshot_ref
                      or extra.after_snapshot_ref != report.after_snapshot_ref
                      or extra.session_id != report.session_id):
            raise ValueError("EVALUATION_COMPARISON_SCOPE_MISMATCH")
        if self.target_review is not None:
            target = self.target_review
            if (target.review.target_range is None
                    or target.review.intervention_id != event.intervention_ref
                    or target.intervention.intervention_id != event.intervention_ref
                    or target.review.baseline_snapshot_ref != report.before_snapshot_ref
                    or target.evaluation.review_ref != target.review.review_id
                    or target.evaluation.intervention_ref != event.intervention_ref
                    or (comparison and comparison.criterion_evaluation != target.evaluation)):
                raise ValueError("TARGET_REVIEW_MISMATCH")

        if event.comparison_ref != self.comparison_id:
            raise ValueError(
                "EVENT_COMPARISON_REFERENCE_MISMATCH"
            )

        if event.session_id != report.session_id:
            raise ValueError("EVENT_SESSION_MISMATCH")

        if (
            event.snapshot_ref
            != report.after_snapshot_ref

            or event.baseline_snapshot_ref
            != report.before_snapshot_ref
        ):
            raise ValueError(
                "EVENT_SNAPSHOT_REFERENCE_MISMATCH"
            )

        if report.comparison_scope == "not_comparable":

            if comparison is not None:
                raise ValueError(
                    "UNEXPECTED_INTERVENTION_COMPARISON"
                )

            if event.event_type != (
                "intervention_review_deferred"
            ):
                raise ValueError(
                    "INVALID_DEFERRED_EVENT"
                )

        else:

            if comparison is None:
                raise ValueError(
                    "MISSING_INTERVENTION_COMPARISON"
                )

            if (
                comparison.comparison_id
                != self.comparison_id

                or comparison.session_id
                != report.session_id

                or comparison.before_snapshot_ref
                != report.before_snapshot_ref

                or comparison.after_snapshot_ref
                != report.after_snapshot_ref
            ):
                raise ValueError(
                    "INTERVENTION_COMPARISON_MISMATCH"
                )

            if (
                comparison.comparison_scope
                != report.comparison_scope
            ):
                raise ValueError(
                    "COMPARISON_SCOPE_MISMATCH"
                )

            if (
                comparison.intervention_ref
                != event.intervention_ref
            ):
                raise ValueError(
                    "INTERVENTION_REFERENCE_MISMATCH"
                )

            expected_type = (

                "intervention_review_deferred"

                if comparison.summary_code in (
                    "insufficient_comparison",
                    "application_unconfirmed",
                    "criterion_unavailable",
                )

                else "intervention_review_ready"
            )

            if event.event_type != expected_type:
                raise ValueError(
                    "EVENT_TYPE_MISMATCH"
                )

        required_refs = set(report.evidence_refs)

        required_refs.update({

            event.intervention_ref,

            self.comparison_id,
        })

        if comparison is not None:

            required_refs.update(
                comparison.evidence_refs
            )

        if not required_refs.issubset(
            event.evidence_refs
        ):
            raise ValueError(
                "MISSING_REASSESSMENT_EVIDENCE"
            )

        return self


# --------------------------------------------------
# Execution guards
# --------------------------------------------------

def _check_execution_state(
    context: B06Context,
    read_execution_state: ExecutionStateReader,
) -> None:

    check_execution_state(
        context.session_id,
        context.command_epoch,
        read_execution_state,
    )

# --------------------------------------------------
# Reassessment event generation
# --------------------------------------------------

def build_reassessment_event(
    request: B06Request,
    context: B06Context,
    report: ComparabilityReport,
    comparison: InterventionComparison | None,
    *,
    state_version: int,
    target_review: TargetReview | None = None,
) -> ReassessmentEvent:

    reasons = set(report.caveats)

    evidence_refs = {

        request.comparison_id,

        request.intervention.intervention_id,

        request.intervention.command_ref,

        report.before_snapshot_ref,

        report.after_snapshot_ref,

        *request.intervention.evidence_refs,

        *report.evidence_refs,
    }

    if request.review is not None:

        evidence_refs.update({

            request.review.review_id,

            request.review.declaration_ref,
        })

    if comparison is None:
        if target_review is not None:
            reasons.update(target_review.evaluation.reason_codes)
            evidence_refs.update(target_review.evaluation.evidence_refs)

        if report.comparison_scope != "not_comparable":

            raise ValueError(
                "MISSING_INTERVENTION_COMPARISON"
            )

        event_type = "intervention_review_deferred"

        reasons.add(
            "COMPARISON_NOT_SUPPORTED"
        )

    else:

        reasons.update(
            comparison.limitations
        )

        reasons.update(
            comparison.next_review_signal.reason_codes
        )

        reasons.add(
            comparison.next_review_signal.signal_code
        )

        evidence_refs.update(
            comparison.evidence_refs
        )

        if comparison.summary_code in (

            "insufficient_comparison",

            "application_unconfirmed",

            "criterion_unavailable",
        ):

            event_type = (
                "intervention_review_deferred"
            )

        else:

            event_type = (
                "intervention_review_ready"
            )

    return ReassessmentEvent(

        schema_version="reassessment-event.v1",

        event_id=request.review_event_id,

        event_type=event_type,

        session_id=context.session_id,

        command_epoch=context.command_epoch,

        snapshot_ref=report.after_snapshot_ref,

        baseline_snapshot_ref=(
            report.before_snapshot_ref
        ),

        state_version=state_version,

        intervention_ref=(
            request.intervention.intervention_id
        ),

        comparison_ref=request.comparison_id,

        source="B-06",

        target="B-04",

        reason_codes=tuple(
            sorted(reasons)
        ),

        evidence_refs=tuple(
            sorted(evidence_refs)
        ),

        requires_agent_review=True,

        automatic_action_allowed=False,
    )


# --------------------------------------------------
# B-06 entry point
# --------------------------------------------------

def run_b06(
    request: B06Request,
    context: B06Context,
    store: PracticeStore,
    read_execution_state: ExecutionStateReader,
    comparison_store: ComparisonStore | None = None,
    *, evaluation_sources: EvaluationSources | None = None,
) -> NodeResult[B06Result]:
    """
    Load immutable practice records, execute S-16
    and conditionally execute S-17.

    Return a reassessment event for the harness.
    Do not dispatch commands or invoke B-04 directly.
    """

    steps = (

        "load_records",

        "S-16",

        "S-17",

        "build_reassessment_event",
    )

    diagnostics = {

        step: Diagnostic(

            status="skipped",

            reason="NOT_EXECUTED",
        )

        for step in steps
    }

    current_step = "validate_request"

    def failure(outcome: str | None = None):

        return NodeResult[B06Result](

            status="error",

            data=None,

            diagnostics=diagnostics,

            outcome=outcome,
        )

    try:

        request = B06Request.model_validate(
            request.model_dump()
        )

        context = B06Context.model_validate(
            context.model_dump()
        )

        if (
            request.intervention.session_id
            != context.session_id
        ):
            raise ValueError(
                "INTERVENTION_SESSION_MISMATCH"
            )

        if (
            request.before_snapshot_ref
            == request.after_snapshot_ref
        ):
            raise ValueError("SAME_SNAPSHOT")

        if (
            request.intervention.baseline_snapshot_ref
            != request.before_snapshot_ref
        ):
            raise ValueError(
                "BASELINE_REFERENCE_MISMATCH"
            )

        if request.review is not None:

            if (
                request.review.intervention_id
                != request.intervention.intervention_id
            ):
                raise ValueError(
                    "REVIEW_INTERVENTION_MISMATCH"
                )

            if (
                request.review.baseline_snapshot_ref
                != request.before_snapshot_ref
            ):
                raise ValueError(
                    "REVIEW_BASELINE_MISMATCH"
                )

        _check_execution_state(

            context,

            read_execution_state,
        )

        # --------------------------------------------------
        # Step 1: Load immutable practice records
        # --------------------------------------------------

        current_step = "load_records"

        before = store.get_snapshot(

            request.before_snapshot_ref,

            session_id=context.session_id,
        )

        after = store.get_snapshot(

            request.after_snapshot_ref,

            session_id=context.session_id,
        )

        if before is None:
            raise ValueError(
                "BASELINE_SNAPSHOT_NOT_FOUND"
            )

        if after is None:
            raise ValueError(
                "FOLLOWUP_SNAPSHOT_NOT_FOUND"
            )

        before_alignment = store.get_alignment(

            before.alignment_ref,

            session_id=context.session_id,
        )

        after_alignment = store.get_alignment(

            after.alignment_ref,

            session_id=context.session_id,
        )

        if before_alignment is None:
            raise ValueError(
                "BASELINE_ALIGNMENT_NOT_FOUND"
            )

        if after_alignment is None:
            raise ValueError(
                "FOLLOWUP_ALIGNMENT_NOT_FOUND"
            )

        diagnostics[current_step] = Diagnostic(

            status="success",

            count=2,
        )

        # --------------------------------------------------
        # Step 2: S-16
        # --------------------------------------------------

        current_step = "before_s16"

        _check_execution_state(

            context,

            read_execution_state,
        )

        current_step = "S-16"

        comparison_request = ComparisonRequest(

            before_snapshot=before,

            after_snapshot=after,

            before_alignment=before_alignment,

            after_alignment=after_alignment,

            policy=request.policy,
        )

        s16_result = compare_attempt_conditions(

            comparison_request,

            ComparisonContext(
                session_id=context.session_id
            ),
        )

        for name, diagnostic in (
            s16_result.diagnostics.items()
        ):

            diagnostics[f"S-16.{name}"] = diagnostic

        if (
            s16_result.status != "success"

            or s16_result.data is None
        ):

            diagnostics["S-16"] = Diagnostic(

                status="failed",

                error_code="S16_FAILED",

                reason=s16_result.outcome,

                retryable=False,
            )

            return failure("comparability_failed")

        report = s16_result.data

        diagnostics["S-16"] = Diagnostic(

            status="success",

            reason=report.comparison_scope,

            count=len(report.comparable_axes),
        )

        current_step = "after_s16"

        _check_execution_state(

            context,

            read_execution_state,
        )

        # --------------------------------------------------
        # Step 3: Conditional S-17
        # --------------------------------------------------

        comparison = None

        if report.comparison_scope == "not_comparable":

            diagnostics["S-17"] = Diagnostic(

                status="skipped",

                reason="COMPARISON_NOT_SUPPORTED",
            )

            outcome = "insufficient_comparison"

        else:

            current_step = "S-17"

            intervention_request = InterventionRequest(

                comparison_id=request.comparison_id,

                comparability_report=report,

                before_snapshot=before,

                after_snapshot=after,

                intervention=request.intervention,

                review=request.review,
            )

            s17_result = evaluate_intervention(

                intervention_request,

                InterventionContext(
                    session_id=context.session_id
                ),
                after_alignment=after_alignment,
            )

            for name, diagnostic in (
                s17_result.diagnostics.items()
            ):

                diagnostics[f"S-17.{name}"] = diagnostic

            if (
                s17_result.status != "success"

                or s17_result.data is None
            ):

                diagnostics["S-17"] = Diagnostic(

                    status="failed",

                    error_code="S17_FAILED",

                    reason=s17_result.outcome,

                    retryable=False,
                )

                return failure(
                    "intervention_evaluation_failed"
                )

            comparison = s17_result.data

            outcome = s17_result.outcome

            diagnostics["S-17"] = Diagnostic(

                status="success",

                reason=comparison.summary_code,

                count=len(comparison.metric_deltas),
            )

        target_review = None
        if request.review is not None and request.review.target_range is not None:
            # The comparison may be deferred while the independent target is observable.
            evaluation = (comparison.criterion_evaluation if comparison else
                          check_predeclared_criteria(
                              compute_supported_deltas(report), request.review,
                              request.intervention, before, after, after_alignment=after_alignment,
                              metric_support=report.metric_support))
            target_review = TargetReview(review=request.review, intervention=request.intervention,
                                         evaluation=evaluation)
        current_step = "after_evaluation"

        _check_execution_state(

            context,

            read_execution_state,
        )

        # --------------------------------------------------
        # Step 4: Generate reassessment event
        # --------------------------------------------------

        current_step = "build_reassessment_event"

        event = build_reassessment_event(

            request,

            context,

            report,

            comparison,

            state_version=after.state_version,
            target_review=target_review,
        )

        result = B06Result(
            evaluation_comparison=(compare_evaluations(evaluation_sources, store, report, before, after)
                                   if evaluation_sources is not None else None),
            target_review=target_review,

            comparison_id=request.comparison_id,

            comparability_report=report,

            intervention_comparison=comparison,

            reassessment_event=event,
        )

        diagnostics[current_step] = Diagnostic(

            status="success",

            reason=event.event_type,

            count=1,
        )

        # --------------------------------------------------
        # Step 5: Persist the comparison result
        # --------------------------------------------------

        if comparison_store is not None:

            diagnostics["persist_comparison"] = Diagnostic(
                status="skipped",
                reason="NOT_EXECUTED",
            )

            current_step = "before_persist"

            _check_execution_state(
                context,
                read_execution_state,
            )

            diagnostics[current_step] = Diagnostic(
                status="success",
            )

            current_step = "persist_comparison"

            newly_stored = comparison_store.save(
                result
            )

            diagnostics[current_step] = Diagnostic(
                status="success",
                reason=(
                    "COMPARISON_STORED"
                    if newly_stored
                    else "IDENTICAL_COMPARISON_EXISTS"
                ),
                count=int(newly_stored),
            )

        # --------------------------------------------------
        # Final execution guard
        # --------------------------------------------------

        current_step = "before_return"

        _check_execution_state(
            context,
            read_execution_state,
        )

        return NodeResult[B06Result](
            status="success",
            data=result,
            diagnostics=diagnostics,
            outcome=outcome,
        )
    except ExecutionInterrupted as exc:

        diagnostics[current_step] = Diagnostic(

            status="failed",

            error_code=str(exc),

            reason="Execution is no longer valid.",

            retryable=False,
        )

        return failure("execution_interrupted")

    except StorageConflictError as exc:

        diagnostics[current_step] = Diagnostic(
            status="failed",
            error_code=str(exc),
            reason="Storage identifier conflict.",
            retryable=False,
        )

        return failure("storage_conflict")

    except StorageError:

        diagnostics[current_step] = Diagnostic(
            status="failed",
            error_code=(
                "COMPARISON_STORAGE_FAILED"
                if current_step == "persist_comparison"
                else "PRACTICE_STORAGE_FAILED"
            ),
            retryable=False,
        )

        return failure("storage_failed")

    except ValueError as exc:

        message = str(exc)

        error_code = (

            message

            if message.isupper()

            and len(message) <= 100

            else "B06_VALIDATION_FAILED"
        )

        diagnostics[current_step] = Diagnostic(

            status="failed",

            error_code=error_code,

            reason="B-06 input or evidence validation failed.",

            retryable=False,
        )

        return failure()

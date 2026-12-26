"""B-07: grounded report orchestration and persistence."""

from __future__ import annotations

from typing import Literal

from pydantic import model_validator

from .contracts import (
    Counter,
    Diagnostic,
    FrozenContract,
    NodeResult,
    Text,
)

from .execution import (
    ExecutionState,
    ExecutionStateReader,
    ExecutionInterrupted,
    check_execution_state,
)

from .report_contracts import (
    ReportCompositionRequest,
    ReportContext,
    ReportVerificationRequest,
    DeliveryContext,
    VerifiedReport,
)

from .report import compose_grounded_report
from .report_external import ExternalEvidenceReader
from .evaluation_links import EvaluationSources

from .report_verification import (
    verify_and_deliver_report,
)

from .storage import (
    PracticeStore,
    StorageError,
    StorageConflictError,
)

from .comparison_storage import ComparisonStore

from .report_storage import (
    ReportRecord,
    ReportStore,
    ReportOutcome,
)


# --------------------------------------------------
# 1. B-07 contracts
# --------------------------------------------------


class B07Request(FrozenContract):

    composition: ReportCompositionRequest


class B07Context(FrozenContract):

    session_id: Text

    command_epoch: Counter

    allowed_attempt_ids: tuple[Text, ...]

    @model_validator(mode="after")
    def validate_context(self):

        if len(set(self.allowed_attempt_ids)) != len(
            self.allowed_attempt_ids
        ):

            raise ValueError(
                "DUPLICATE_B07_ALLOWED_ATTEMPT"
            )

        return self


class B07Result(FrozenContract):

    report: VerifiedReport

    composition_outcome: Literal[
        "draft_ready",
        "limited_report",
    ]

    verification_outcome: ReportOutcome

    newly_stored: bool


# --------------------------------------------------
# 2. Execution guard stages
# --------------------------------------------------


B07_GUARD_STAGES = (
    "before_s18",
    "after_s18",
    "after_s19",
    "before_persist",
    "before_return",
)


# --------------------------------------------------
# 3. B-07 entry point
# --------------------------------------------------


def run_b07(
    request: B07Request,
    context: B07Context,
    practice_store: PracticeStore,
    report_store: ReportStore,
    read_execution_state: ExecutionStateReader,
    comparison_store: ComparisonStore | None = None,
    external_reader: ExternalEvidenceReader | None = None,
    evaluation_sources: EvaluationSources | None = None,
) -> NodeResult[B07Result]:
    """
    Execute S-18 and S-19 under lifecycle guards.

    Persist verified, partial or withheld reports.

    Do not execute coaching commands.
    Do not claim successful client delivery.
    """

    steps = (
        "validate_request",
        "before_s18",
        "S-18",
        "after_s18",
        "S-19",
        "after_s19",
        "before_persist",
        "persist_report",
        "before_return",
    )

    diagnostics = {
        step: Diagnostic(
            status="skipped",
            reason="NOT_EXECUTED",
        )
        for step in steps
    }

    current_step = "validate_request"

    def guard(stage: str) -> None:

        check_execution_state(
            context.session_id,
            context.command_epoch,
            read_execution_state,
        )

        diagnostics[stage] = Diagnostic(
            status="success",
        )

    try:

        # --------------------------------------------------
        # Step 1. Validate B-07 scope
        # --------------------------------------------------

        request = B07Request.model_validate(
            request.model_dump()
        )

        context = B07Context.model_validate(
            context.model_dump()
        )

        composition = request.composition

        report_request = composition.report_request

        if report_request.session_id != context.session_id:

            raise ValueError(
                "B07_SESSION_MISMATCH"
            )

        if not set(
            report_request.attempt_ids
        ).issubset(context.allowed_attempt_ids):

            raise ValueError(
                "B07_ATTEMPT_SCOPE_MISMATCH"
            )

        diagnostics[current_step] = Diagnostic(
            status="success",
        )

        # --------------------------------------------------
        # Step 2. Check execution before S-18
        # --------------------------------------------------

        current_step = "before_s18"

        guard(current_step)

        # --------------------------------------------------
        # Step 3. Run S-18
        # --------------------------------------------------

        current_step = "S-18"

        composition_context = ReportContext(
            session_id=context.session_id,
            command_epoch=context.command_epoch,
        )

        s18_result = compose_grounded_report(
            composition,
            composition_context,
            practice_store,
            comparison_store,
            external_reader=external_reader,
            evaluation_sources=evaluation_sources,
        )

        for name, diagnostic in (
            s18_result.diagnostics.items()
        ):

            diagnostics[
                f"S-18.{name}"
            ] = diagnostic

        if (
            s18_result.status != "success"
            or s18_result.data is None
            or s18_result.outcome not in (
                "draft_ready",
                "limited_report",
            )
        ):

            diagnostics[current_step] = Diagnostic(
                status="failed",
                error_code="S18_COMPOSITION_FAILED",
                retryable=False,
            )

            return NodeResult[B07Result](
                status="error",
                data=None,
                diagnostics=diagnostics,
                outcome="report_composition_failed",
            )

        diagnostics[current_step] = Diagnostic(
            status="success",
            reason=s18_result.outcome,
        )

        # --------------------------------------------------
        # Step 4. Check execution after S-18
        # --------------------------------------------------

        current_step = "after_s18"

        guard(current_step)

        # --------------------------------------------------
        # Step 5. Run S-19
        # --------------------------------------------------

        current_step = "S-19"

        verification_request = (
            ReportVerificationRequest(
                draft=s18_result.data,
                evidence_bundle=(
                    composition.evidence_bundle
                ),
                policy=composition.policy,
            )
        )

        delivery_context = DeliveryContext(
            session_id=context.session_id,
            command_epoch=context.command_epoch,
            allowed_attempt_ids=(
                context.allowed_attempt_ids
            ),
        )

        s19_result = verify_and_deliver_report(
            verification_request,
            delivery_context,
            practice_store,
            comparison_store,
            external_reader=external_reader,
            evaluation_sources=evaluation_sources,
        )

        for name, diagnostic in (
            s19_result.diagnostics.items()
        ):

            diagnostics[
                f"S-19.{name}"
            ] = diagnostic

        if (
            s19_result.status != "success"
            or s19_result.data is None
            or s19_result.outcome not in (
                "verified",
                "partially_supported",
                "withheld_report",
            )
        ):

            diagnostics[current_step] = Diagnostic(
                status="failed",
                error_code="S19_VERIFICATION_FAILED",
                retryable=False,
            )

            return NodeResult[B07Result](
                status="error",
                data=None,
                diagnostics=diagnostics,
                outcome="report_verification_failed",
            )

        report = s19_result.data

        # Verify the identity returned from S-19.

        if (
            report.report_id != report_request.report_id

            or report.session_id != context.session_id

            or set(report.attempt_ids)
            != set(report_request.attempt_ids)

            or report.policy_version
            != composition.policy.policy_version
        ):

            raise ValueError(
                "B07_VERIFIED_REPORT_IDENTITY_MISMATCH"
            )

        if report.delivery_state != "not_attempted":

            raise ValueError(
                "B07_UNEXPECTED_DELIVERY_STATE"
            )

        diagnostics[current_step] = Diagnostic(
            status="success",
            reason=s19_result.outcome,
        )

        # --------------------------------------------------
        # Step 6. Check execution after S-19
        # --------------------------------------------------

        current_step = "after_s19"

        guard(current_step)

        # --------------------------------------------------
        # Step 7. Prepare immutable report record
        # --------------------------------------------------

        current_step = "before_persist"

        record = ReportRecord(
            report=report,
            composition_outcome=s18_result.outcome,
            verification_outcome=s19_result.outcome,
        )

        guard(current_step)

        # --------------------------------------------------
        # Step 8. Persist report
        # --------------------------------------------------

        current_step = "persist_report"

        newly_stored = report_store.save(
            record
        )

        diagnostics[current_step] = Diagnostic(
            status="success",
            reason=(
                "REPORT_STORED"
                if newly_stored
                else "IDENTICAL_REPORT_EXISTS"
            ),
            count=int(newly_stored),
        )

        result = B07Result(
            report=report,
            composition_outcome=(
                s18_result.outcome
            ),
            verification_outcome=(
                s19_result.outcome
            ),
            newly_stored=newly_stored,
        )

        # --------------------------------------------------
        # Step 9. Final execution check
        # --------------------------------------------------

        current_step = "before_return"

        guard(current_step)

        return NodeResult[B07Result](
            status="success",
            data=result,
            diagnostics=diagnostics,
            outcome=result.verification_outcome,
        )

    except ExecutionInterrupted as exc:

        diagnostics[current_step] = Diagnostic(
            status="failed",
            error_code=str(exc),
            reason="B-07 execution was interrupted.",
            retryable=False,
        )

        return NodeResult[B07Result](
            status="error",
            data=None,
            diagnostics=diagnostics,
            outcome="execution_interrupted",
        )

    except StorageConflictError as exc:

        diagnostics[current_step] = Diagnostic(
            status="failed",
            error_code=str(exc),
            reason="Conflicting immutable report record.",
            retryable=False,
        )

        return NodeResult[B07Result](
            status="error",
            data=None,
            diagnostics=diagnostics,
            outcome="storage_conflict",
        )

    except StorageError:

        diagnostics[current_step] = Diagnostic(
            status="failed",
            error_code="REPORT_STORAGE_FAILED",
            reason="Report storage operation failed.",
            retryable=False,
        )

        return NodeResult[B07Result](
            status="error",
            data=None,
            diagnostics=diagnostics,
            outcome="storage_failed",
        )

    except ValueError as exc:

        message = str(exc)

        error_code = (
            message

            if (
                message.isupper()
                and len(message) <= 100
                and "\n" not in message
            )

            else "B07_VALIDATION_FAILED"
        )

        diagnostics[current_step] = Diagnostic(
            status="failed",
            error_code=error_code,
            reason="B-07 contract validation failed.",
            retryable=False,
        )

        return NodeResult[B07Result](
            status="error",
            data=None,
            diagnostics=diagnostics,
            outcome=None,
        )

    except Exception:

        diagnostics[current_step] = Diagnostic(
            status="failed",
            error_code="B07_INTERNAL_ERROR",
            reason="Unexpected B-07 execution failure.",
            retryable=False,
        )

        return NodeResult[B07Result](
            status="error",
            data=None,
            diagnostics=diagnostics,
            outcome=None,
        )

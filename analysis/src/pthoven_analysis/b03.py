
"""B-03: practice analysis and snapshot orchestration."""

from __future__ import annotations

from .alignment import align_practice_events

from .snapshot import build_practice_snapshot

from .execution import (
    ExecutionStateReader,
    ExecutionInterrupted,
    check_execution_state,
)

from .storage import (
    PracticeRecord,
    PracticeStore,
    StorageError,
    StorageConflictError,
)

from .contracts import (
    AlignmentRequest,
    AlignmentResult,
    AttemptContext,
    Contract,
    Counter,
    Diagnostic,
    NodeResult,
    PracticeSnapshot,
    SnapshotRequest,
    Text,
)


class B03Request(Contract):

    alignment_request: AlignmentRequest

    snapshot_id: Text
    state_version: Counter

    actual_config_ref: Text

    previous_snapshot_ref: Text | None
    intervention_refs: list[Text]


class B03Result(Contract):

    alignment: AlignmentResult
    snapshot: PracticeSnapshot

    alignment_outcome: Text
    snapshot_outcome: Text

    newly_stored: bool


def run_b03(
    request: B03Request,
    context: AttemptContext,
    store: PracticeStore,
    read_execution_state: ExecutionStateReader | None = None,
) -> NodeResult[B03Result]:
    """
    Execute S-07 and S-08 at the B-03 boundary.

    Persist the completed record before returning
    a successful B-03 result.

    Live execution requires an execution state reader.
    A missing reader is supported for offline compatibility.
    """

    diagnostics = {
        "S-07": Diagnostic(
            status="skipped",
            reason="NOT_EXECUTED",
        ),
        "S-08": Diagnostic(
            status="skipped",
            reason="NOT_EXECUTED",
        ),
        "persist_record": Diagnostic(
            status="skipped",
            reason="NOT_EXECUTED",
        ),
    }

    def failure(outcome: str):

        return NodeResult[B03Result](
            status="error",
            data=None,
            diagnostics=diagnostics,
            outcome=outcome,
        )

    def guard(stage: str) -> bool:

        if read_execution_state is None:
            return True

        try:

            check_execution_state(
                context.session_id,
                context.command_epoch,
                read_execution_state,
            )

        except ExecutionInterrupted as exc:

            diagnostics[stage] = Diagnostic(
                status="failed",
                error_code=str(exc),
                reason="Execution is no longer valid.",
                retryable=False,
            )

            return False

        diagnostics[stage] = Diagnostic(
            status="success",
        )

        return True

    # Validate the complete request at the boundary.

    try:

        request = B03Request.model_validate(
            request.model_dump()
        )

        context = AttemptContext.model_validate(
            context.model_dump()
        )

    except ValueError:

        diagnostics["validate_request"] = Diagnostic(
            status="failed",
            error_code="INVALID_B03_REQUEST",
            retryable=False,
        )

        return failure("invalid_request")

    # --------------------------------------------------
    # Guard 1: Before S-07
    # --------------------------------------------------

    if not guard("before_s07"):
        return failure("execution_interrupted")

    # --------------------------------------------------
    # Step 1: S-07
    # --------------------------------------------------

    alignment_result = align_practice_events(
        request.alignment_request,
        context,
    )

    for name, diagnostic in (
        alignment_result.diagnostics.items()
    ):

        diagnostics[f"S-07.{name}"] = diagnostic

    if (
        alignment_result.status != "success"
        or alignment_result.data is None
    ):

        diagnostics["S-07"] = Diagnostic(
            status="failed",
            error_code="S07_FAILED",
            reason=alignment_result.outcome,
            retryable=False,
        )

        return failure("alignment_failed")

    alignment = alignment_result.data

    diagnostics["S-07"] = Diagnostic(
        status="success",
        reason=alignment_result.outcome,
        count=alignment.evaluable_count,
    )

    # --------------------------------------------------
    # Guard 2: After S-07
    # --------------------------------------------------

    if not guard("after_s07"):
        return failure("execution_interrupted")

    # --------------------------------------------------
    # Step 2: S-08
    # --------------------------------------------------

    try:

        snapshot_request = SnapshotRequest(
            snapshot_id=request.snapshot_id,
            state_version=request.state_version,

            alignment=alignment,

            quality=request.alignment_request.quality,

            actual_config=context.actual_config,

            actual_config_ref=request.actual_config_ref,

            previous_snapshot_ref=(
                request.previous_snapshot_ref
            ),

            intervention_refs=request.intervention_refs,
        )

    except ValueError:

        diagnostics["S-08"] = Diagnostic(
            status="failed",
            error_code="INVALID_SNAPSHOT_REQUEST",
            retryable=False,
        )

        return failure("snapshot_failed")

    snapshot_result = build_practice_snapshot(
        snapshot_request,
        context,
    )

    for name, diagnostic in (
        snapshot_result.diagnostics.items()
    ):

        diagnostics[f"S-08.{name}"] = diagnostic

    if (
        snapshot_result.status != "success"
        or snapshot_result.data is None
    ):

        diagnostics["S-08"] = Diagnostic(
            status="failed",
            error_code="S08_FAILED",
            reason=snapshot_result.outcome,
            retryable=False,
        )

        return failure("snapshot_failed")

    snapshot = snapshot_result.data

    diagnostics["S-08"] = Diagnostic(
        status="success",
        reason=snapshot_result.outcome,
        count=1,
    )

    # --------------------------------------------------
    # Guard 3: After S-08
    # --------------------------------------------------

    if not guard("after_s08"):
        return failure("execution_interrupted")

    # --------------------------------------------------
    # Step 3: Build and persist the immutable record
    # --------------------------------------------------

    try:

        record = PracticeRecord(
            schema_version="practice-record.v1",

            alignment=alignment,
            snapshot=snapshot,

            quality=request.alignment_request.quality,
        )

        result = B03Result(
            alignment=alignment,
            snapshot=snapshot,

            alignment_outcome=alignment_result.outcome,
            snapshot_outcome=snapshot_result.outcome,

            newly_stored=False,
        )

        # ----------------------------------------------
        # Guard 4: Immediately before persistence
        # ----------------------------------------------

        if not guard("before_persist"):
            return failure("execution_interrupted")

        result.newly_stored = store.save(record)

    except StorageConflictError as exc:

        diagnostics["persist_record"] = Diagnostic(
            status="failed",
            error_code=str(exc),
            retryable=False,
        )

        return failure("storage_conflict")

    except StorageError:

        diagnostics["persist_record"] = Diagnostic(
            status="failed",
            error_code="STORAGE_FAILED",
            retryable=False,
        )

        return failure("storage_failed")

    except ValueError:

        diagnostics["persist_record"] = Diagnostic(
            status="failed",
            error_code="INVALID_PRACTICE_RECORD",
            retryable=False,
        )

        return failure("record_validation_failed")

    diagnostics["persist_record"] = Diagnostic(
        status="success",
        reason=(
            "RECORD_STORED"
            if result.newly_stored
            else "IDENTICAL_RECORD_EXISTS"
        ),
        count=int(result.newly_stored),
    )

    # --------------------------------------------------
    # Guard 5: Before publishing the result
    # --------------------------------------------------

    if not guard("before_return"):
        return failure("execution_interrupted")

    return NodeResult[B03Result](
        status="success",

        data=result,

        diagnostics=diagnostics,

        outcome=snapshot_result.outcome,
    )
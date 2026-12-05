"""Integration tests for B-06 execution and persistence."""

from pathlib import Path

import pytest

from pthoven_analysis.b03 import run_b03

from pthoven_analysis.b06 import (
    B06Context,
    B06Request,
    B06ExecutionState,
    run_b06,
)

from pthoven_analysis.comparison import ComparisonPolicy

from pthoven_analysis.comparison_storage import (
    ComparisonStore,
)

from pthoven_analysis.intervention import (
    InterventionEvidence,
    PredeclaredReview,
    ReviewCriterion,
)

from pthoven_analysis.fixtures import (
    prepare_b03_fixture,
)

from pthoven_analysis.storage import PracticeStore

FIXTURE_DIR = Path(__file__).parent / "fixtures" / "b03"


# --------------------------------------------------
# 1. Integration fixture
# --------------------------------------------------


@pytest.fixture
def integration_case(tmp_path):

    def create(
        *,
        block_comparison=False,
    ):

        practice_store = PracticeStore(
            tmp_path / "practice_records.jsonl"
        )

        comparison_store = ComparisonStore(
            tmp_path / "comparison_records.jsonl"
        )

        prepared = prepare_b03_fixture(
            FIXTURE_DIR / "b03-clean.json",
            FIXTURE_DIR / "pleyel-rondo-m1-4.json",
        )

        before_context = prepared.context
        before_request = prepared.request

        before_result = run_b03(
            before_request,
            before_context,
            practice_store,
        )

        assert before_result.status == "success"
        assert before_result.data is not None

        before = before_result.data.snapshot

        # Construct a second synthetic attempt.
        # This does not represent real captured performance.

        after_context = before_context.model_copy(
            update={
                "attempt_id": "integration-attempt-002",
                "clock_id": "integration-clock-002",
                "evidence_type": (
                    "real_capture"
                    if block_comparison
                    else before_context.evidence_type
                ),
            },
            deep=True,
        )

        alignment_request = (
            before_request.alignment_request.model_copy(
                deep=True
            )
        )

        batch = alignment_request.virtual_inputs

        events = [

            event.model_copy(
                update={
                    "event_id": f"integration-event-{index}",
                    "candidate_id": f"integration-tap-{index}",
                    "attempt_id": after_context.attempt_id,
                    "clock_id": after_context.clock_id,
                }
            )

            for index, event in enumerate(
                batch.events,
                start=1,
            )
        ]

        new_batch = batch.model_copy(
            update={
                "attempt_id": after_context.attempt_id,
                "clock_id": after_context.clock_id,
                "events": events,
            }
        )

        quality = alignment_request.quality.model_copy(
            update={
                "quality_id": "integration-quality-002",
                "attempt_id": after_context.attempt_id,
                "clock_id": after_context.clock_id,
            },
            deep=True,
        )

        alignment_request = alignment_request.model_copy(
            update={
                "alignment_id": "integration-alignment-002",
                "virtual_inputs": new_batch,
                "quality": quality,
            }
        )

        after_request = before_request.model_copy(
            update={
                "alignment_request": alignment_request,
                "snapshot_id": "integration-snapshot-002",
                "state_version": before.state_version + 1,
                "actual_config_ref": "integration-config-002",
                "previous_snapshot_ref": before.snapshot_id,
                "intervention_refs": [
                    "integration-intervention-001"
                ],
            }
        )

        after_result = run_b03(
            after_request,
            after_context,
            practice_store,
        )

        assert after_result.status == "success"
        assert after_result.data is not None

        after = after_result.data.snapshot

        # Synthetic application evidence.
        # Not an acknowledgement from a real client.

        intervention = InterventionEvidence(
            intervention_id="integration-intervention-001",
            command_ref="integration-command-001",

            session_id=before.session_id,

            baseline_snapshot_ref=before.snapshot_id,

            lifecycle="applied",

            effective_attempt_ref=after.attempt_id,

            actual_config=after.actual_config,

            actual_config_ref=after.actual_config_ref,

            applied_at_ms=after.start_ms,

            applied_clock_id=after.clock_id,

            review_declaration_ref=(
                "integration-declaration-001"
            ),

            reconciliation_reason=None,

            evidence_refs=(
                "integration-command-001",
                "integration-config-002",
            ),
        )

        review = PredeclaredReview(
            review_id="integration-review-001",

            intervention_id=intervention.intervention_id,

            baseline_snapshot_ref=before.snapshot_id,

            declared_state_version=before.state_version,

            declaration_ref="integration-declaration-001",

            criteria=(
                ReviewCriterion(
                    criterion_id="integration-criterion-001",

                    metric_name="matched_note_ratio",

                    operator="min_improvement",

                    threshold=0.0,

                    required=True,
                ),
            ),
        )

        policy = ComparisonPolicy(
            policy_version="integration-comparison.v1",

            min_evaluable_notes=2,
            min_timing_samples=2,

            max_excluded_note_ratio=0.5,
            max_timing_excluded_ratio=0.5,
        )

        request = B06Request(
            comparison_id="integration-comparison-001",

            review_event_id="integration-event-review-001",

            before_snapshot_ref=before.snapshot_id,

            after_snapshot_ref=after.snapshot_id,

            intervention=intervention,

            review=review,

            policy=policy,
        )

        context = B06Context(
            session_id=before.session_id,
            command_epoch=after.command_epoch,
        )

        return (
            practice_store,
            comparison_store,
            request,
            context,
        )

    return create


def valid_state(context):

    return B06ExecutionState(
        session_id=context.session_id,

        command_epoch=context.command_epoch,

        cancelled=False,

        session_ended=False,
    )


def execute(
    case,
    *,
    reader=None,
):

    practice_store, comparison_store, request, context = case

    if reader is None:

        reader = lambda: valid_state(context)

    return run_b06(
        request,
        context,
        practice_store,
        reader,
        comparison_store,
    )


# --------------------------------------------------
# 2. Successful execution and persistence
# --------------------------------------------------


def test_execute_and_persist(integration_case):

    case = integration_case()

    _, store, request, context = case

    result = execute(case)

    assert result.status == "success"
    assert result.data is not None

    assert store.path.exists()

    assert (
        result.diagnostics["persist_comparison"].status
        == "success"
    )

    assert (
        result.diagnostics["persist_comparison"].reason
        == "COMPARISON_STORED"
    )

    stored = store.get_result(
        request.comparison_id,
        session_id=context.session_id,
    )

    assert stored == result.data


def test_reopen_and_retrieve(integration_case):

    case = integration_case()

    _, store, request, context = case

    result = execute(case)

    assert result.status == "success"
    assert result.data is not None

    reopened = ComparisonStore(store.path)

    assert reopened.get_result(
        request.comparison_id,
        session_id=context.session_id,
    ) == result.data


def test_retrieve_all_components(integration_case):

    case = integration_case()

    _, store, request, context = case

    result = execute(case)

    assert result.status == "success"
    assert result.data is not None

    assert store.get_comparability_report(
        request.comparison_id,
        session_id=context.session_id,
    ) == result.data.comparability_report

    assert store.get_intervention_comparison(
        request.comparison_id,
        session_id=context.session_id,
    ) == result.data.intervention_comparison

    assert store.get_reassessment_event(
        request.review_event_id,
        session_id=context.session_id,
    ) == result.data.reassessment_event


def test_snapshot_references_preserved(integration_case):

    case = integration_case()

    practice_store, store, request, context = case

    result = execute(case)

    assert result.status == "success"

    stored = store.get_result(
        request.comparison_id,
        session_id=context.session_id,
    )

    assert stored is not None

    report = stored.comparability_report

    before = practice_store.get_snapshot(
        report.before_snapshot_ref,
        session_id=context.session_id,
    )

    after = practice_store.get_snapshot(
        report.after_snapshot_ref,
        session_id=context.session_id,
    )

    assert before is not None
    assert after is not None

    assert before.snapshot_id == request.before_snapshot_ref
    assert after.snapshot_id == request.after_snapshot_ref

    assert (
        stored.reassessment_event.snapshot_ref
        == after.snapshot_id
    )

    assert (
        stored.reassessment_event.baseline_snapshot_ref
        == before.snapshot_id
    )


def test_practice_storage_unchanged(integration_case):

    case = integration_case()

    practice_store, _, _, _ = case

    original = practice_store.path.read_bytes()

    result = execute(case)

    assert result.status == "success"

    assert practice_store.path.read_bytes() == original


# --------------------------------------------------
# 3. Not-comparable result persistence
# --------------------------------------------------


def test_not_comparable_result_is_stored(
    integration_case,
):

    case = integration_case(
        block_comparison=True,
    )

    _, store, request, context = case

    result = execute(case)

    assert result.status == "success"
    assert result.data is not None

    assert result.outcome == "insufficient_comparison"

    assert (
        result.data.comparability_report.comparison_scope
        == "not_comparable"
    )

    assert result.data.intervention_comparison is None

    stored = store.get_result(
        request.comparison_id,
        session_id=context.session_id,
    )

    assert stored == result.data

    assert stored.intervention_comparison is None

    assert (
        stored.reassessment_event.event_type
        == "intervention_review_deferred"
    )


# --------------------------------------------------
# 4. Duplicate execution and identifier conflicts
# --------------------------------------------------


def test_duplicate_execution(integration_case):

    case = integration_case()

    _, store, _, context = case

    first = execute(case)

    assert first.status == "success"

    original = store.path.read_bytes()

    second = execute(case)

    assert second.status == "success"

    assert second.data == first.data

    assert (
        second.diagnostics["persist_comparison"].reason
        == "IDENTICAL_COMPARISON_EXISTS"
    )

    assert store.path.read_bytes() == original

    assert len(
        store.list_results(context.session_id)
    ) == 1


def test_comparison_id_conflict(integration_case):

    case = integration_case()

    practice_store, store, request, context = case

    first = execute(case)

    assert first.status == "success"

    original = store.path.read_bytes()

    changed_request = request.model_copy(
        update={
            "review_event_id": "different-review-event",
        }
    )

    result = execute(
        (
            practice_store,
            store,
            changed_request,
            context,
        )
    )

    assert result.status == "error"
    assert result.data is None

    assert result.outcome == "storage_conflict"

    assert (
        result.diagnostics["persist_comparison"].error_code
        == "COMPARISON_ID_CONFLICT"
    )

    assert store.path.read_bytes() == original


def test_event_id_conflict(integration_case):

    case = integration_case()

    practice_store, store, request, context = case

    first = execute(case)

    assert first.status == "success"

    original = store.path.read_bytes()

    changed_request = request.model_copy(
        update={
            "comparison_id": "different-comparison-id",
        }
    )

    result = execute(
        (
            practice_store,
            store,
            changed_request,
            context,
        )
    )

    assert result.status == "error"
    assert result.data is None

    assert result.outcome == "storage_conflict"

    assert (
        result.diagnostics["persist_comparison"].error_code
        == "REASSESSMENT_EVENT_ID_CONFLICT"
    )

    assert store.path.read_bytes() == original


# --------------------------------------------------
# 5. Storage failure
# --------------------------------------------------


def test_corrupted_comparison_storage(
    integration_case,
):

    case = integration_case()

    _, store, _, _ = case

    store.path.write_text(
        "invalid-json\n",
        encoding="utf-8",
    )

    original = store.path.read_bytes()

    result = execute(case)

    assert result.status == "error"
    assert result.data is None

    assert result.outcome == "storage_failed"

    assert (
        result.diagnostics["persist_comparison"].error_code
        == "COMPARISON_STORAGE_FAILED"
    )

    assert store.path.read_bytes() == original


def test_comparison_write_failure(
    integration_case,
    monkeypatch,
):

    case = integration_case()

    _, store, _, _ = case

    def fail_replace(*args, **kwargs):

        raise OSError("Simulated write failure")

    monkeypatch.setattr(
        "pthoven_analysis.comparison_storage.os.replace",
        fail_replace,
    )

    result = execute(case)

    assert result.status == "error"
    assert result.data is None

    assert result.outcome == "storage_failed"

    assert not store.path.exists()


# --------------------------------------------------
# 6. Execution lifecycle and persistence
# --------------------------------------------------


GUARD_STAGES = (
    "validate_request",
    "before_s16",
    "after_s16",
    "after_evaluation",
    "before_persist",
    "before_return",
)


@pytest.mark.parametrize(
    "stage",
    GUARD_STAGES,
)
def test_cancel_at_execution_boundary(
    integration_case,
    stage,
):

    case = integration_case()

    _, store, _, context = case

    interrupt_at = GUARD_STAGES.index(stage) + 1

    calls = []

    def reader():

        calls.append(True)

        state = valid_state(context)

        if len(calls) >= interrupt_at:

            return state.model_copy(
                update={"cancelled": True}
            )

        return state

    result = execute(
        case,
        reader=reader,
    )

    assert result.status == "error"
    assert result.data is None

    assert result.outcome == "execution_interrupted"

    assert (
        result.diagnostics[stage].error_code
        == "EXECUTION_CANCELLED"
    )

    assert len(calls) == interrupt_at

    records = store.list_results(
        context.session_id
    )

    if stage == "before_return":

        assert len(records) == 1

    else:

        assert records == []


@pytest.mark.parametrize(
    "changes, expected_code",
    [
        (
            {"session_ended": True},
            "SESSION_ENDED",
        ),
        (
            {"command_epoch": 999},
            "COMMAND_EPOCH_CHANGED",
        ),
        (
            {"session_id": "different-session"},
            "EXECUTION_SESSION_MISMATCH",
        ),
    ],
)
def test_invalidated_before_persistence(
    integration_case,
    changes,
    expected_code,
):

    case = integration_case()

    _, store, _, context = case

    calls = []

    def reader():

        calls.append(True)

        state = valid_state(context)

        if len(calls) >= 5:

            return state.model_copy(
                update=changes
            )

        return state

    result = execute(case, reader=reader)

    assert result.status == "error"
    assert result.data is None

    assert result.outcome == "execution_interrupted"

    assert (
        result.diagnostics["before_persist"].error_code
        == expected_code
    )

    assert not store.path.exists()


def test_reader_failure_before_persistence(
    integration_case,
):

    case = integration_case()

    _, store, _, context = case

    calls = []

    def reader():

        calls.append(True)

        if len(calls) >= 5:

            raise RuntimeError("State unavailable")

        return valid_state(context)

    result = execute(case, reader=reader)

    assert result.status == "error"
    assert result.data is None

    assert result.outcome == "execution_interrupted"

    assert (
        result.diagnostics["before_persist"].error_code
        == "EXECUTION_STATE_UNAVAILABLE"
    )

    assert not store.path.exists()


# --------------------------------------------------
# 7. Existing interface compatibility
# --------------------------------------------------


def test_without_comparison_store(integration_case):

    case = integration_case()

    practice_store, store, request, context = case

    result = run_b06(
        request,
        context,
        practice_store,
        lambda: valid_state(context),
    )

    assert result.status == "success"
    assert result.data is not None

    assert "persist_comparison" not in result.diagnostics

    assert not store.path.exists()
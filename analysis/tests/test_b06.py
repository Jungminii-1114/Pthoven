
import pytest

from pydantic import ValidationError

import pthoven_analysis.b06 as b06_module

from pthoven_analysis.b06 import (
    B06Context,
    B06ExecutionState,
    B06Request,
    B06Result,
    run_b06,
)

from pthoven_analysis.contracts import (
    NodeResult,
)

from pthoven_analysis.storage import (
    PracticeRecord,
    PracticeStore,
)

from test_alignment import (
    exercise,
    context,
)

from test_s07 import request_factory

from test_common_metrics import (
    attempt_factory,
    comparison_policy,
)

from test_intervention import evaluation_fixture


@pytest.fixture
def b06_fixture(
    evaluation_fixture,
    comparison_policy,
    tmp_path,
):

    def create(**options):

        before, after, report, intervention, review = (
            evaluation_fixture(**options)
        )

        # Load the original B-03 records.

        original_store = PracticeStore(

            tmp_path / "practice_records.jsonl"
        )

        # Create a separate test store with synthetic
        # intervention linkage.

        store = PracticeStore(

            tmp_path / "b06_records.jsonl"
        )

        for snapshot in (before, after):

            alignment = original_store.get_alignment(

                snapshot.alignment_ref,

                session_id=snapshot.session_id,
            )

            quality = original_store.get_quality(

                snapshot.quality_ref,

                session_id=snapshot.session_id,
            )

            assert alignment is not None

            assert quality is not None

            store.save(
                PracticeRecord(

                    schema_version="practice-record.v1",

                    alignment=alignment,

                    snapshot=snapshot,

                    quality=quality,
                )
            )

        request = B06Request(

            comparison_id="comparison-001",

            review_event_id="review-event-001",

            before_snapshot_ref=before.snapshot_id,

            after_snapshot_ref=after.snapshot_id,

            intervention=intervention,

            review=review,

            policy=comparison_policy,
        )

        execution_context = B06Context(

            session_id=before.session_id,

            command_epoch=after.command_epoch,
        )

        state = B06ExecutionState(

            session_id=before.session_id,

            command_epoch=after.command_epoch,

            cancelled=False,

            session_ended=False,
        )

        return (
            request,
            execution_context,
            store,
            state,
        )

    return create


def execute(fixture):

    request, context, store, state = fixture

    return run_b06(

        request,

        context,

        store,

        lambda: state,
    )


def test_b06_success(b06_fixture):

    fixture = b06_fixture()

    result = execute(fixture)

    assert result.status == "success", (
        result.model_dump()
    )

    assert result.outcome == "comparison_ready"

    assert result.data.comparability_report is not None

    comparison = result.data.intervention_comparison

    assert comparison is not None

    assert comparison.summary_code == "criteria_met"

    assert comparison.application_confirmed is True

    assert (

        result.data.reassessment_event.event_type

        == "intervention_review_ready"
    )


def test_b06_reopens_storage(b06_fixture):

    request, context, store, state = b06_fixture()

    reopened = PracticeStore(store.path)

    result = run_b06(

        request,

        context,

        reopened,

        lambda: state,
    )

    assert result.status == "success"

    assert (

        result.data.comparability_report.before_snapshot_ref

        == request.before_snapshot_ref
    )


def test_not_comparable_skips_s17(
    b06_fixture,
    monkeypatch,
):

    fixture = b06_fixture(

        before_unknown=(0, 1),

        after_unknown=(2, 3),
    )

    def unexpected_call(*args, **kwargs):

        pytest.fail(
            "S-17 must not execute."
        )

    monkeypatch.setattr(

        b06_module,

        "evaluate_intervention",

        unexpected_call,
    )

    result = execute(fixture)

    assert result.status == "success"

    assert result.outcome == "insufficient_comparison"

    assert result.data.intervention_comparison is None

    assert result.diagnostics["S-17"].status == "skipped"

    event = result.data.reassessment_event

    assert event.event_type == (
        "intervention_review_deferred"
    )

    assert (
        "COMPARISON_NOT_SUPPORTED"
        in event.reason_codes
    )


def test_unmet_criteria_still_review_ready(
    b06_fixture,
):

    result = execute(

        b06_fixture(
            after_error=60.0
        )
    )

    assert result.status == "success"

    assert result.outcome == "comparison_ready"

    assert (

        result.data.intervention_comparison.summary_code

        == "criteria_not_met"
    )

    assert (

        result.data.reassessment_event.event_type

        == "intervention_review_ready"
    )


def test_unconfirmed_application_deferred(
    b06_fixture,
):

    request, context, store, state = b06_fixture()

    intervention = request.intervention.model_copy(

        update={
            "lifecycle": "reconciliation_required"
        }
    )

    request = request.model_copy(

        update={
            "intervention": intervention
        }
    )

    result = execute(
        (request, context, store, state)
    )

    assert result.status == "success"

    assert result.outcome == "criterion_unavailable"

    assert (

        result.data.intervention_comparison.summary_code

        == "application_unconfirmed"
    )

    assert (

        result.data.reassessment_event.event_type

        == "intervention_review_deferred"
    )


def test_missing_baseline_snapshot(b06_fixture):

    request, context, store, state = b06_fixture()

    intervention = request.intervention.model_copy(

        update={
            "baseline_snapshot_ref": "missing"
        }
    )

    request = request.model_copy(

        update={

            "before_snapshot_ref": "missing",

            "intervention": intervention,

            "review": None,
        }
    )

    result = execute(
        (request, context, store, state)
    )

    assert result.status == "error"

    assert result.data is None

    assert (

        result.diagnostics["load_records"].error_code

        == "BASELINE_SNAPSHOT_NOT_FOUND"
    )

    assert result.diagnostics["S-16"].status == "skipped"


def test_missing_followup_snapshot(b06_fixture):

    request, context, store, state = b06_fixture()

    request = request.model_copy(

        update={
            "after_snapshot_ref": "missing"
        }
    )

    result = execute(
        (request, context, store, state)
    )

    assert result.status == "error"

    assert (

        result.diagnostics["load_records"].error_code

        == "FOLLOWUP_SNAPSHOT_NOT_FOUND"
    )


def test_missing_alignment(b06_fixture, monkeypatch):

    fixture = b06_fixture()

    store = fixture[2]

    monkeypatch.setattr(

        store,

        "get_alignment",

        lambda *args, **kwargs: None,
    )

    result = execute(fixture)

    assert result.status == "error"

    assert (

        result.diagnostics["load_records"].error_code

        == "BASELINE_ALIGNMENT_NOT_FOUND"
    )


def test_wrong_session_rejected(b06_fixture):

    request, context, store, state = b06_fixture()

    context = context.model_copy(

        update={
            "session_id": "wrong-session"
        }
    )

    result = execute(
        (request, context, store, state)
    )

    assert result.status == "error"

    assert result.data is None

    assert (

        result.diagnostics["validate_request"].error_code

        == "INTERVENTION_SESSION_MISMATCH"
    )


def test_baseline_reference_mismatch(b06_fixture):

    request, context, store, state = b06_fixture()

    intervention = request.intervention.model_copy(

        update={
            "baseline_snapshot_ref": "wrong-baseline"
        }
    )

    request = request.model_copy(

        update={
            "intervention": intervention
        }
    )

    result = execute(
        (request, context, store, state)
    )

    assert result.status == "error"

    assert (

        result.diagnostics["validate_request"].error_code

        == "BASELINE_REFERENCE_MISMATCH"
    )


@pytest.mark.parametrize(

    "changes,error_code",

    [

        (
            {"cancelled": True},

            "EXECUTION_CANCELLED",
        ),

        (
            {"session_ended": True},

            "SESSION_ENDED",
        ),

        (
            {"command_epoch": 999},

            "COMMAND_EPOCH_CHANGED",
        ),
    ],
)
def test_execution_state_rejected(
    b06_fixture,
    changes,
    error_code,
):

    request, context, store, state = b06_fixture()

    state = state.model_copy(
        update=changes
    )

    result = execute(
        (request, context, store, state)
    )

    assert result.status == "error"

    assert result.outcome == "execution_interrupted"

    assert result.data is None

    assert (

        result.diagnostics["validate_request"].error_code

        == error_code
    )

    assert result.diagnostics["S-16"].status == "skipped"


def test_cancellation_after_s16(
    b06_fixture,
    monkeypatch,
):

    request, context, store, state = b06_fixture()

    calls = 0

    def read_state():

        nonlocal calls

        calls += 1

        if calls >= 3:

            return state.model_copy(

                update={
                    "cancelled": True
                }
            )

        return state

    def unexpected_call(*args, **kwargs):

        pytest.fail(
            "S-17 must not execute after cancellation."
        )

    monkeypatch.setattr(

        b06_module,

        "evaluate_intervention",

        unexpected_call,
    )

    result = run_b06(

        request,

        context,

        store,

        read_state,
    )

    assert result.status == "error"

    assert result.outcome == "execution_interrupted"

    assert result.data is None

    assert result.diagnostics["S-16"].status == "success"

    assert result.diagnostics["S-17"].status == "skipped"

    assert (

        result.diagnostics["after_s16"].error_code

        == "EXECUTION_CANCELLED"
    )


def test_epoch_change_before_return(b06_fixture):

    request, context, store, state = b06_fixture()

    calls = 0

    def read_state():

        nonlocal calls

        calls += 1

        if calls >= 5:

            return state.model_copy(

                update={
                    "command_epoch": (
                        state.command_epoch + 1
                    )
                }
            )

        return state

    result = run_b06(

        request,

        context,

        store,

        read_state,
    )

    assert result.status == "error"

    assert result.outcome == "execution_interrupted"

    assert result.data is None

    assert (

        result.diagnostics["before_return"].error_code

        == "COMMAND_EPOCH_CHANGED"
    )


def test_execution_state_unavailable(b06_fixture):

    request, context, store, _ = b06_fixture()

    def read_state():

        raise RuntimeError(
            "Test state source unavailable."
        )

    result = run_b06(

        request,

        context,

        store,

        read_state,
    )

    assert result.status == "error"

    assert result.data is None

    assert (

        result.diagnostics["validate_request"].error_code

        == "EXECUTION_STATE_UNAVAILABLE"
    )


@pytest.mark.parametrize(

    "function_name,expected_outcome",

    [

        (
            "compare_attempt_conditions",

            "comparability_failed",
        ),

        (
            "evaluate_intervention",

            "intervention_evaluation_failed",
        ),
    ],
)
def test_small_node_failure(
    b06_fixture,
    monkeypatch,
    function_name,
    expected_outcome,
):

    fixture = b06_fixture()

    def fail_node(*args, **kwargs):

        return NodeResult(

            status="error",

            data=None,

            diagnostics={},

            outcome=None,
        )

    monkeypatch.setattr(

        b06_module,

        function_name,

        fail_node,
    )

    result = execute(fixture)

    assert result.status == "error"

    assert result.outcome == expected_outcome

    assert result.data is None

    assert (

        result.diagnostics[
            "build_reassessment_event"
        ].status

        == "skipped"
    )


def test_corrupted_store(b06_fixture):

    fixture = b06_fixture()

    store = fixture[2]

    store.path.write_text(

        "invalid-json\n",

        encoding="utf-8",
    )

    result = execute(fixture)

    assert result.status == "error"

    assert result.outcome == "storage_failed"

    assert result.data is None


def test_event_references_and_permissions(
    b06_fixture,
):

    fixture = b06_fixture()

    request = fixture[0]

    result = execute(fixture)

    event = result.data.reassessment_event

    assert event.source == "B-06"

    assert event.target == "B-04"

    assert event.event_id == request.review_event_id

    assert event.comparison_ref == request.comparison_id

    assert event.snapshot_ref == request.after_snapshot_ref

    assert (

        event.baseline_snapshot_ref

        == request.before_snapshot_ref
    )

    assert event.requires_agent_review is True

    assert event.automatic_action_allowed is False

    assert (

        request.intervention.intervention_id

        in event.evidence_refs
    )

    assert (

        request.review.declaration_ref

        in event.evidence_refs
    )


def test_b06_result_json_roundtrip(b06_fixture):

    result = execute(
        b06_fixture()
    )

    restored = B06Result.model_validate_json(

        result.data.model_dump_json()
    )

    assert restored == result.data


def test_event_is_frozen(b06_fixture):

    result = execute(
        b06_fixture()
    )

    with pytest.raises(ValidationError):

        result.data.reassessment_event.event_id = (
            "different-event"
        )


def test_deterministic_b06(b06_fixture):

    fixture = b06_fixture()

    first = execute(fixture)

    second = execute(fixture)

    assert first.status == "success"

    assert first == second


def test_practice_storage_not_modified(b06_fixture):

    fixture = b06_fixture()

    store = fixture[2]

    original = store.path.read_bytes()

    result = execute(fixture)

    assert result.status == "success"

    assert store.path.read_bytes() == original

"""Tests for persistent B-06 comparison storage."""

import json

import pytest

from pthoven_analysis.b06 import (
    B06Context,
    B06Request,
    B06Result,
    build_reassessment_event,
)

from pthoven_analysis.comparison import (
    ComparisonContext,
    ComparisonRequest,
    compare_attempt_conditions,
)

from pthoven_analysis.intervention import (
    InterventionContext,
    InterventionRequest,
    evaluate_intervention,
)

from pthoven_analysis.comparison_storage import (
    ComparisonRecord,
    ComparisonStore,
)

from pthoven_analysis.storage import (
    StorageError,
    StorageConflictError,
)

from test_alignment import exercise, context
from test_s07 import request_factory
from test_s16 import (
    attempt_factory,
    comparison_policy,
)
from test_intervention import evaluation_fixture


# --------------------------------------------------
# Fixtures
# --------------------------------------------------


@pytest.fixture
def store(tmp_path):

    return ComparisonStore(
        tmp_path / "comparison_records.jsonl"
    )


@pytest.fixture
def comparison_result(evaluation_fixture):

    before, after, report, intervention, review = (
        evaluation_fixture()
    )

    request = B06Request(
        comparison_id="comparison-storage-001",

        review_event_id="review-event-storage-001",

        before_snapshot_ref=before.snapshot_id,
        after_snapshot_ref=after.snapshot_id,

        intervention=intervention,
        review=review,

        policy=report.policy,
    )

    context = B06Context(
        session_id=before.session_id,
        command_epoch=after.command_epoch,
    )

    intervention_result = evaluate_intervention(
        InterventionRequest(
            comparison_id=request.comparison_id,

            comparability_report=report,

            before_snapshot=before,
            after_snapshot=after,

            intervention=intervention,
            review=review,
        ),
        InterventionContext(
            session_id=before.session_id,
        ),
    )

    assert intervention_result.status == "success"
    assert intervention_result.data is not None

    comparison = intervention_result.data

    event = build_reassessment_event(
        request,
        context,
        report,
        comparison,
        state_version=after.state_version,
    )

    return B06Result(
        comparison_id=request.comparison_id,

        comparability_report=report,

        intervention_comparison=comparison,

        reassessment_event=event,
    )


# --------------------------------------------------
# 1. Empty store
# --------------------------------------------------


def test_empty_store(store):

    assert store.list_results("session-001") == []

    assert store.get_result(
        "missing",
        session_id="session-001",
    ) is None

    assert store.get_comparability_report(
        "missing",
        session_id="session-001",
    ) is None

    assert store.get_intervention_comparison(
        "missing",
        session_id="session-001",
    ) is None

    assert store.get_reassessment_event(
        "missing",
        session_id="session-001",
    ) is None

    assert not store.path.exists()


# --------------------------------------------------
# 2. Save and retrieve
# --------------------------------------------------


def test_save_comparison(
    store,
    comparison_result,
):

    assert store.save(comparison_result) is True

    assert store.path.exists()

    session_id = (
        comparison_result.comparability_report.session_id
    )

    stored = store.get_result(
        comparison_result.comparison_id,
        session_id=session_id,
    )

    assert stored == comparison_result


def test_reopen_store(
    store,
    comparison_result,
):

    store.save(comparison_result)

    reopened = ComparisonStore(store.path)

    stored = reopened.get_result(
        comparison_result.comparison_id,
        session_id=(
            comparison_result.comparability_report.session_id
        ),
    )

    assert stored == comparison_result


def test_get_comparability_report(
    store,
    comparison_result,
):

    store.save(comparison_result)

    report = store.get_comparability_report(
        comparison_result.comparison_id,
        session_id=(
            comparison_result.comparability_report.session_id
        ),
    )

    assert report == (
        comparison_result.comparability_report
    )


def test_get_intervention_comparison(
    store,
    comparison_result,
):

    store.save(comparison_result)

    comparison = store.get_intervention_comparison(
        comparison_result.comparison_id,
        session_id=(
            comparison_result.comparability_report.session_id
        ),
    )

    assert comparison == (
        comparison_result.intervention_comparison
    )


def test_get_reassessment_event(
    store,
    comparison_result,
):

    store.save(comparison_result)

    expected = comparison_result.reassessment_event

    event = store.get_reassessment_event(
        expected.event_id,
        session_id=expected.session_id,
    )

    assert event == expected

    assert event.requires_agent_review is True

    assert event.automatic_action_allowed is False


def test_list_results(
    store,
    comparison_result,
):

    store.save(comparison_result)

    session_id = (
        comparison_result.comparability_report.session_id
    )

    assert store.list_results(session_id) == [
        comparison_result
    ]


def test_jsonl_record_schema(
    store,
    comparison_result,
):

    store.save(comparison_result)

    lines = store.path.read_text(
        encoding="utf-8"
    ).splitlines()

    assert len(lines) == 1

    raw = json.loads(lines[0])

    assert raw["schema_version"] == (
        "comparison-record.v1"
    )

    assert set(raw) == {
        "schema_version",
        "result",
    }

    record = ComparisonRecord.model_validate_json(
        lines[0]
    )

    assert record.result == comparison_result


# --------------------------------------------------
# 3. Duplicate and ID conflict handling
# --------------------------------------------------


def test_identical_retry(
    store,
    comparison_result,
):

    assert store.save(comparison_result) is True

    original_bytes = store.path.read_bytes()

    assert store.save(comparison_result) is False

    assert store.path.read_bytes() == original_bytes


def test_comparison_id_conflict(
    store,
    comparison_result,
):

    store.save(comparison_result)

    original_bytes = store.path.read_bytes()

    changed_event = (
        comparison_result.reassessment_event.model_copy(
            update={
                "event_id": "different-event-id",
            }
        )
    )

    conflicting = comparison_result.model_copy(
        update={
            "reassessment_event": changed_event,
        }
    )

    with pytest.raises(
        StorageConflictError,
        match="COMPARISON_ID_CONFLICT",
    ):

        store.save(conflicting)

    assert store.path.read_bytes() == original_bytes


def make_new_comparison(
    original,
    comparison_id,
    event_id,
):

    comparison = original.intervention_comparison

    if comparison is not None:

        comparison = comparison.model_copy(
            update={
                "comparison_id": comparison_id,
            }
        )

    event = original.reassessment_event.model_copy(
        update={
            "event_id": event_id,

            "comparison_ref": comparison_id,

            "evidence_refs": tuple(sorted({
                *original.reassessment_event.evidence_refs,
                comparison_id,
            })),
        }
    )

    return B06Result(
        comparison_id=comparison_id,

        comparability_report=(
            original.comparability_report
        ),

        intervention_comparison=comparison,

        reassessment_event=event,
    )


def test_event_id_conflict(
    store,
    comparison_result,
):

    store.save(comparison_result)

    original_bytes = store.path.read_bytes()

    conflicting = make_new_comparison(
        comparison_result,
        comparison_id="comparison-storage-002",
        event_id=(
            comparison_result.reassessment_event.event_id
        ),
    )

    with pytest.raises(
        StorageConflictError,
        match="REASSESSMENT_EVENT_ID_CONFLICT",
    ):

        store.save(conflicting)

    assert store.path.read_bytes() == original_bytes


def test_multiple_comparisons(
    store,
    comparison_result,
):

    second = make_new_comparison(
        comparison_result,
        comparison_id="comparison-storage-002",
        event_id="review-event-storage-002",
    )

    assert store.save(comparison_result) is True

    assert store.save(second) is True

    session_id = (
        comparison_result.comparability_report.session_id
    )

    assert store.list_results(session_id) == [
        comparison_result,
        second,
    ]

    assert store.get_result(
        second.comparison_id,
        session_id=session_id,
    ) == second


# --------------------------------------------------
# 4. Session isolation
# --------------------------------------------------


def test_wrong_session_result(
    store,
    comparison_result,
):

    store.save(comparison_result)

    assert store.get_result(
        comparison_result.comparison_id,
        session_id="different-session",
    ) is None


def test_wrong_session_report(
    store,
    comparison_result,
):

    store.save(comparison_result)

    assert store.get_comparability_report(
        comparison_result.comparison_id,
        session_id="different-session",
    ) is None


def test_wrong_session_intervention(
    store,
    comparison_result,
):

    store.save(comparison_result)

    assert store.get_intervention_comparison(
        comparison_result.comparison_id,
        session_id="different-session",
    ) is None


def test_wrong_session_event(
    store,
    comparison_result,
):

    store.save(comparison_result)

    assert store.get_reassessment_event(
        comparison_result.reassessment_event.event_id,
        session_id="different-session",
    ) is None


def test_wrong_session_list(
    store,
    comparison_result,
):

    store.save(comparison_result)

    assert store.list_results(
        "different-session"
    ) == []


# --------------------------------------------------
# 5. Invalid result rejection
# --------------------------------------------------


def test_invalid_event_reference_rejected(
    store,
    comparison_result,
):

    invalid_event = (
        comparison_result.reassessment_event.model_copy(
            update={
                "comparison_ref": "wrong-comparison",
            }
        )
    )

    invalid_result = comparison_result.model_copy(
        update={
            "reassessment_event": invalid_event,
        }
    )

    with pytest.raises(ValueError):

        store.save(invalid_result)

    assert not store.path.exists()


def test_missing_intervention_comparison_rejected(
    store,
    comparison_result,
):

    invalid_result = comparison_result.model_copy(
        update={
            "intervention_comparison": None,
        }
    )

    with pytest.raises(ValueError):

        store.save(invalid_result)

    assert not store.path.exists()


# --------------------------------------------------
# 6. Corrupted storage
# --------------------------------------------------


@pytest.mark.parametrize(
    "content",
    [
        "invalid-json\n",
        "{}\n",
        "\n",
        '{"schema_version":"invalid-version"}\n',
    ],
)
def test_corrupted_storage(
    store,
    content,
):

    store.path.write_text(
        content,
        encoding="utf-8",
    )

    with pytest.raises(StorageError):

        store.list_results("session-001")


def test_duplicate_stored_record_rejected(
    store,
    comparison_result,
):

    store.save(comparison_result)

    original = store.path.read_text(
        encoding="utf-8"
    )

    store.path.write_text(
        original + original,
        encoding="utf-8",
    )

    with pytest.raises(StorageError):

        store.list_results(
            comparison_result.comparability_report.session_id
        )


def test_invalid_stored_event_reference(
    store,
    comparison_result,
):

    store.save(comparison_result)

    raw = json.loads(
        store.path.read_text(
            encoding="utf-8"
        )
    )

    raw["result"]["reassessment_event"][
        "comparison_ref"
    ] = "wrong-comparison"

    store.path.write_text(
        json.dumps(raw) + "\n",
        encoding="utf-8",
    )

    with pytest.raises(StorageError):

        store.list_results(
            comparison_result.comparability_report.session_id
        )


def test_invalid_utf8_storage(store):

    store.path.write_bytes(b"\xff\xfe\xff")

    with pytest.raises(StorageError):

        store.list_results("session-001")


# --------------------------------------------------
# 7. Persistence failure handling
# --------------------------------------------------


def test_write_failure_preserves_existing_record(
    store,
    comparison_result,
    monkeypatch,
):

    store.save(comparison_result)

    original_bytes = store.path.read_bytes()

    second = make_new_comparison(
        comparison_result,
        comparison_id="comparison-storage-002",
        event_id="review-event-storage-002",
    )

    def fail_replace(*args, **kwargs):

        raise OSError("Simulated replacement failure")

    monkeypatch.setattr(
        "pthoven_analysis.comparison_storage.os.replace",
        fail_replace,
    )

    with pytest.raises(
        StorageError,
        match="COMPARISON_STORAGE_WRITE_FAILED",
    ):

        store.save(second)

    assert store.path.read_bytes() == original_bytes

    assert list(
        store.path.parent.glob(".comparison-*.tmp")
    ) == []
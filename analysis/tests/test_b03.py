
import json

import pytest

from pthoven_analysis.b03 import (
    B03Request,
    run_b03,
)

from pthoven_analysis.storage import (
    PracticeRecord,
    PracticeStore,
    StorageError,
)

from test_alignment import (
    exercise,
    context,
)

from test_s07 import request_factory

from test_quality_masking import (
    make_interval,
    make_quality,
)


@pytest.fixture
def store(tmp_path):

    return PracticeStore(
        tmp_path / "practice_records.jsonl"
    )


@pytest.fixture
def b03_factory(request_factory):

    def create(events=None, quality=None):

        return B03Request(

            alignment_request=request_factory(
                events=events,
                quality=quality,
            ),

            snapshot_id="snapshot-001",
            state_version=1,

            actual_config_ref="test-ack-config-001",

            previous_snapshot_ref=None,
            intervention_refs=[],
        )

    return create


def test_b03_success(
    b03_factory, context, store
):

    result = run_b03(
        b03_factory(),
        context,
        store,
    )

    assert result.status == "success"
    assert result.outcome == "snapshot_ready"

    assert result.data.alignment.matched == 4

    assert (
        result.data.snapshot.metrics.matched_note_ratio
        == 1.0
    )

    assert (
        result.data.snapshot.metrics.timing_mae_ms
        == 22.5
    )

    assert result.data.newly_stored is True

    assert store.path.exists()


def test_jsonl_record_structure(
    b03_factory, context, store
):

    result = run_b03(
        b03_factory(),
        context,
        store,
    )

    assert result.status == "success"

    lines = store.path.read_text(
        encoding="utf-8"
    ).splitlines()

    assert len(lines) == 1

    payload = json.loads(lines[0])

    assert set(payload) == {
        "schema_version",
        "alignment",
        "snapshot",
        "quality",
    }

    assert (
        payload["schema_version"]
        == "practice-record.v1"
    )

    restored = PracticeRecord.model_validate_json(
        lines[0]
    )

    assert restored.snapshot == result.data.snapshot
    assert restored.alignment == result.data.alignment


def test_get_snapshot(
    b03_factory, context, store
):

    result = run_b03(
        b03_factory(),
        context,
        store,
    )

    snapshot = store.get_snapshot(
        "snapshot-001",
        session_id=context.session_id,
    )

    assert snapshot == result.data.snapshot


def test_get_alignment(
    b03_factory, context, store
):

    result = run_b03(
        b03_factory(),
        context,
        store,
    )

    alignment = store.get_alignment(
        result.data.snapshot.alignment_ref,
        session_id=context.session_id,
    )

    assert alignment == result.data.alignment


def test_get_quality(
    b03_factory, context, store
):

    request = b03_factory()

    result = run_b03(
        request,
        context,
        store,
    )

    quality = store.get_quality(
        result.data.snapshot.quality_ref,
        session_id=context.session_id,
    )

    assert quality == request.alignment_request.quality


def test_missing_records(store, context):

    assert store.get_snapshot(
        "missing",
        session_id=context.session_id,
    ) is None

    assert store.get_alignment(
        "missing",
        session_id=context.session_id,
    ) is None

    assert store.get_quality(
        "missing",
        session_id=context.session_id,
    ) is None

    assert store.latest_snapshot(
        context.session_id
    ) is None

    assert store.list_snapshots(
        context.session_id
    ) == []


def test_session_isolation(
    b03_factory, context, store
):

    result = run_b03(
        b03_factory(),
        context,
        store,
    )

    assert result.status == "success"

    assert store.get_snapshot(
        result.data.snapshot.snapshot_id,
        session_id="other-session",
    ) is None

    assert store.get_alignment(
        result.data.snapshot.alignment_ref,
        session_id="other-session",
    ) is None

    assert store.get_quality(
        result.data.snapshot.quality_ref,
        session_id="other-session",
    ) is None

    assert store.latest_snapshot(
        "other-session"
    ) is None


def test_latest_snapshot(
    b03_factory, context, store
):

    request = b03_factory()

    first = run_b03(
        request,
        context,
        store,
    )

    assert first.status == "success"

    request.snapshot_id = "snapshot-002"
    request.state_version = 2

    request.previous_snapshot_ref = (
        first.data.snapshot.snapshot_id
    )

    second = run_b03(
        request,
        context,
        store,
    )

    assert second.status == "success"

    latest = store.latest_snapshot(
        context.session_id
    )

    assert latest.snapshot_id == "snapshot-002"
    assert latest.state_version == 2

    snapshots = store.list_snapshots(
        context.session_id
    )

    assert [
        item.state_version
        for item in snapshots
    ] == [1, 2]

    original = store.get_snapshot(
        "snapshot-001",
        session_id=context.session_id,
    )

    assert original == first.data.snapshot


def test_identical_request_not_duplicated(
    b03_factory, context, store
):

    request = b03_factory()

    first = run_b03(
        request,
        context,
        store,
    )

    second = run_b03(
        request,
        context,
        store,
    )

    assert first.status == "success"
    assert second.status == "success"

    assert first.data.newly_stored is True
    assert second.data.newly_stored is False

    assert first.data.snapshot == second.data.snapshot

    lines = store.path.read_text(
        encoding="utf-8"
    ).splitlines()

    assert len(lines) == 1


def test_snapshot_id_conflict(
    b03_factory, context, store
):

    request = b03_factory()

    first = run_b03(
        request,
        context,
        store,
    )

    assert first.status == "success"

    original = store.path.read_bytes()

    request.intervention_refs.append(
        "different-intervention"
    )

    second = run_b03(
        request,
        context,
        store,
    )

    assert second.status == "error"
    assert second.outcome == "storage_conflict"

    assert (
        second.diagnostics["persist_record"].error_code
        == "SNAPSHOT_ID_CONFLICT"
    )

    assert store.path.read_bytes() == original


def test_stale_state_version(
    b03_factory, context, store
):

    request = b03_factory()

    first = run_b03(
        request,
        context,
        store,
    )

    assert first.status == "success"

    request.snapshot_id = "snapshot-002"

    second = run_b03(
        request,
        context,
        store,
    )

    assert second.status == "error"

    assert (
        second.diagnostics["persist_record"].error_code
        == "STATE_VERSION_NOT_INCREASING"
    )


def test_missing_previous_snapshot(
    b03_factory, context, store
):

    request = b03_factory()

    request.previous_snapshot_ref = "missing"

    result = run_b03(
        request,
        context,
        store,
    )

    assert result.status == "error"

    assert (
        result.diagnostics["persist_record"].error_code
        == "PREVIOUS_SNAPSHOT_NOT_FOUND"
    )

    assert not store.path.exists()


def test_insufficient_metrics_are_stored(
    b03_factory, context, store
):

    quality = make_quality(
        [],
        [
            make_interval(
                1000.0,
                15000.0,
                unknown=True,
            )
        ],
    )

    result = run_b03(
        b03_factory(
            events=[],
            quality=quality,
        ),
        context,
        store,
    )

    assert result.status == "success"

    assert (
        result.data.alignment_outcome
        == "insufficient_alignment"
    )

    assert result.outcome == "insufficient_metrics"

    assert (
        result.data.snapshot.metrics.matched_note_ratio
        is None
    )

    assert store.latest_snapshot(
        context.session_id
    ) == result.data.snapshot


def test_s07_failure_does_not_store(
    b03_factory, context, store
):

    request = b03_factory()

    request.alignment_request.quality.clock_id = (
        "wrong-clock"
    )

    result = run_b03(
        request,
        context,
        store,
    )

    assert result.status == "error"
    assert result.outcome == "alignment_failed"

    assert result.diagnostics["S-07"].status == "failed"
    assert result.diagnostics["S-08"].status == "skipped"

    assert not store.path.exists()


def test_s08_failure_does_not_store(
    b03_factory, context, store
):

    request = b03_factory()

    request.previous_snapshot_ref = request.snapshot_id

    result = run_b03(
        request,
        context,
        store,
    )

    assert result.status == "error"
    assert result.outcome == "snapshot_failed"

    assert result.diagnostics["S-07"].status == "success"
    assert result.diagnostics["S-08"].status == "failed"

    assert not store.path.exists()


def test_storage_failure(
    b03_factory, context, store, monkeypatch
):

    def fail_write(records):

        raise StorageError("TEST_WRITE_FAILED")

    monkeypatch.setattr(
        store,
        "_write_all",
        fail_write,
    )

    result = run_b03(
        b03_factory(),
        context,
        store,
    )

    assert result.status == "error"
    assert result.outcome == "storage_failed"
    assert result.data is None

    assert not store.path.exists()


def test_corrupted_storage_rejected(
    b03_factory, context, store
):

    store.path.write_text(
        "not-valid-json\n",
        encoding="utf-8",
    )

    original = store.path.read_bytes()

    with pytest.raises(
        StorageError,
        match="INVALID_RECORD_LINE",
    ):

        store.latest_snapshot(context.session_id)

    result = run_b03(
        b03_factory(),
        context,
        store,
    )

    assert result.status == "error"
    assert result.outcome == "storage_failed"

    assert store.path.read_bytes() == original


def test_storage_reopened(
    b03_factory, context, store
):

    result = run_b03(
        b03_factory(),
        context,
        store,
    )

    assert result.status == "success"

    reopened = PracticeStore(store.path)

    snapshot = reopened.latest_snapshot(
        context.session_id
    )

    assert snapshot == result.data.snapshot


def test_stored_alignment_is_independent(
    b03_factory, context, store
):

    result = run_b03(
        b03_factory(),
        context,
        store,
    )

    alignment_id = result.data.alignment.alignment_id

    result.data.alignment.matched = 999

    restored = store.get_alignment(
        alignment_id,
        session_id=context.session_id,
    )

    assert restored.matched == 4


def test_b03_internal_diagnostics(
    b03_factory, context, store
):

    result = run_b03(
        b03_factory(),
        context,
        store,
    )

    assert result.status == "success"

    expected = {
        "S-07",
        "S-08",
        "persist_record",
        "S-07.build_expected_timeline",
        "S-07.mask_unobservable_targets",
        "S-07.align_virtual_events",
        "S-07.extract_valid_timing_pairs",
        "S-08.compute_supported_metrics",
        "S-08.mark_unavailable_metrics",
        "S-08.bind_metric_evidence",
        "S-08.freeze_coach_snapshot",
    }

    assert expected.issubset(result.diagnostics)

    assert all(
        item.status == "success"
        for item in result.diagnostics.values()
    )

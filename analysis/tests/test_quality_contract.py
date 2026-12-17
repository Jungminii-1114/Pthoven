"""Tests for extended B-03 quality contracts."""

from pathlib import Path

import pytest

from pthoven_analysis.alignment import align_practice_events
from pthoven_analysis.b03 import run_b03
from pthoven_analysis.contracts import (
    QualityAssessment,
    QualityDenominators,
    SnapshotRequest,
)
from pthoven_analysis.fixtures import prepare_b03_fixture
from pthoven_analysis.snapshot import build_practice_snapshot
from pthoven_analysis.storage import (
    PracticeRecord,
    PracticeStore,
    StorageError,
)


FIXTURE_DIR = Path(__file__).parent / "fixtures" / "b03"


@pytest.fixture(params=["clean", "mixed"])
def prepared(request):

    return prepare_b03_fixture(
        FIXTURE_DIR / f"b03-{request.param}.json",
        FIXTURE_DIR / "pleyel-rondo-m1-4.json",
    )


# --------------------------------------------------
# 1. Quality metadata preservation
# --------------------------------------------------


def test_quality_attempt_preserved(prepared):

    quality = prepared.request.alignment_request.quality

    assert quality.attempt_id == prepared.context.attempt_id


def test_quality_window_preserved(prepared):

    quality = prepared.request.alignment_request.quality

    assert quality.window is not None

    assert quality.window.start_ms == prepared.context.start_ms
    assert quality.window.end_ms == prepared.context.end_ms


def test_quality_denominator_scope_preserved(prepared):

    denominators = (
        prepared.request.alignment_request.quality.denominators
    )

    assert denominators.duration_scope == "attempt"
    assert denominators.count_scope == "attempt"


def test_missing_frame_counts_remain_unknown(prepared):

    denominators = (
        prepared.request.alignment_request.quality.denominators
    )

    assert denominators.received_frame_count is None
    assert denominators.dropped_frame_count is None


# --------------------------------------------------
# 2. Quality denominator validation
# --------------------------------------------------


@pytest.mark.parametrize(
    "changes",
    [
        {"usable_observation_count": 101},
        {"received_frame_count": 99},
        {
            "received_frame_count": 100,
            "dropped_frame_count": 101,
        },
        {"received_frame_count": -1},
        {"dropped_frame_count": -1},
        {"received_frame_count": True},
    ],
)
def test_invalid_quality_denominators_rejected(changes):

    raw = {
        "processed_frame_count": 100,
        "usable_observation_count": 90,
        "usable_duration_ms": 900.0,
        "unknown_duration_ms": 100.0,
    }

    raw.update(changes)

    with pytest.raises(ValueError):
        QualityDenominators.model_validate(raw)


def test_provided_frame_counts_preserved():

    denominators = QualityDenominators(
        received_frame_count=110,
        processed_frame_count=100,
        dropped_frame_count=10,
        usable_observation_count=90,
        usable_duration_ms=900.0,
        unknown_duration_ms=100.0,
        duration_scope="attempt",
        count_scope="attempt",
    )

    assert denominators.received_frame_count == 110
    assert denominators.dropped_frame_count == 10


# --------------------------------------------------
# 3. S-07 and S-08 quality context validation
# --------------------------------------------------


@pytest.mark.parametrize(
    "changes",
    [
        {"attempt_id": "different-attempt"},
        {"attempt_id": None},
        {"window": None},
        {
            "window": {
                "start_ms": 9000.0,
                "end_ms": 23000.0,
            }
        },
        {
            "scope": {
                "kind": "session",
                "target_id": "different-session",
            }
        },
    ],
)
def test_s07_invalid_quality_context_rejected(
    prepared,
    changes,
):

    request = prepared.request.alignment_request.model_copy(
        deep=True
    )

    raw = request.quality.model_dump()
    raw.update(changes)

    request.quality = QualityAssessment.model_validate(raw)

    result = align_practice_events(
        request,
        prepared.context,
    )

    assert result.status == "error"
    assert result.data is None


def test_s07_invalid_interval_session_rejected(prepared):

    request = prepared.request.alignment_request.model_copy(
        deep=True
    )

    raw = request.quality.model_dump()

    raw["usable_intervals"][0]["scope"]["target_id"] = (
        "different-session"
    )

    request.quality = QualityAssessment.model_validate(raw)

    result = align_practice_events(
        request,
        prepared.context,
    )

    assert result.status == "error"
    assert result.data is None


def test_s08_invalid_quality_attempt_rejected(prepared):

    result = align_practice_events(
        prepared.request.alignment_request,
        prepared.context,
    )

    assert result.status == "success"
    assert result.data is not None

    raw = (
        prepared.request.alignment_request.quality.model_dump()
    )

    raw["attempt_id"] = "different-attempt"

    quality = QualityAssessment.model_validate(raw)

    request = SnapshotRequest(
        snapshot_id=prepared.request.snapshot_id,
        state_version=prepared.request.state_version,
        alignment=result.data,
        quality=quality,
        actual_config=prepared.context.actual_config,
        actual_config_ref=prepared.request.actual_config_ref,
        previous_snapshot_ref=None,
        intervention_refs=[],
    )

    snapshot_result = build_practice_snapshot(
        request,
        prepared.context,
    )

    assert snapshot_result.status == "error"
    assert snapshot_result.data is None


# --------------------------------------------------
# 4. Quality window validation
# --------------------------------------------------


def test_interval_before_quality_window_rejected(prepared):

    raw = (
        prepared.request.alignment_request.quality.model_dump()
    )

    raw["usable_intervals"][0]["start_ms"] = (
        prepared.context.start_ms - 100.0
    )

    with pytest.raises(ValueError):
        QualityAssessment.model_validate(raw)


def test_interval_exceeding_quality_window_rejected(prepared):

    raw = (
        prepared.request.alignment_request.quality.model_dump()
    )

    raw["usable_intervals"][-1]["end_ms"] = (
        prepared.context.end_ms + 100.0
    )

    with pytest.raises(ValueError):
        QualityAssessment.model_validate(raw)


# --------------------------------------------------
# 5. Persistence validation
# --------------------------------------------------


def test_stored_quality_metadata_preserved(
    prepared,
    tmp_path,
):

    path = tmp_path / "practice_records.jsonl"

    store = PracticeStore(path)

    result = run_b03(
        prepared.request,
        prepared.context,
        store,
    )

    assert result.status == "success"
    assert result.data is not None

    reopened = PracticeStore(path)

    quality = reopened.get_quality(
        result.data.snapshot.quality_ref,
        session_id=prepared.context.session_id,
    )

    assert quality is not None

    assert quality == (
        prepared.request.alignment_request.quality
    )

    assert quality.attempt_id == prepared.context.attempt_id
    assert quality.window is not None

    assert quality.window.start_ms == prepared.context.start_ms
    assert quality.window.end_ms == prepared.context.end_ms

    assert quality.denominators.duration_scope == "attempt"
    assert quality.denominators.count_scope == "attempt"


def test_storage_record_rejects_wrong_attempt(
    prepared,
    tmp_path,
):

    store = PracticeStore(
        tmp_path / "practice_records.jsonl"
    )

    result = run_b03(
        prepared.request,
        prepared.context,
        store,
    )

    assert result.status == "success"
    assert result.data is not None

    raw = (
        prepared.request.alignment_request.quality.model_dump()
    )

    raw["attempt_id"] = "different-attempt"

    quality = QualityAssessment.model_validate(raw)

    with pytest.raises(ValueError):

        PracticeRecord(
            schema_version="practice-record.v1",
            alignment=result.data.alignment,
            snapshot=result.data.snapshot,
            quality=quality,
        )


def test_storage_read_rejects_invalid_quality(
    prepared,
    tmp_path,
):

    import json

    path = tmp_path / "practice_records.jsonl"

    store = PracticeStore(path)

    result = run_b03(
        prepared.request,
        prepared.context,
        store,
    )

    assert result.status == "success"
    assert result.data is not None

    raw = json.loads(
        path.read_text(encoding="utf-8")
    )

    raw["quality"]["attempt_id"] = "different-attempt"

    path.write_text(
        json.dumps(raw) + "\n",
        encoding="utf-8",
    )

    reopened = PracticeStore(path)

    with pytest.raises(StorageError):
        reopened.get_snapshot(
            result.data.snapshot.snapshot_id,
            session_id=prepared.context.session_id,
        )
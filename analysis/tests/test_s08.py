
import json

import pytest

from pydantic import ValidationError

from pthoven_analysis.alignment import (
    align_practice_events,
)

from pthoven_analysis.snapshot import (
    build_practice_snapshot,
)

from pthoven_analysis.contracts import (
    PracticeSnapshot,
    SnapshotRequest,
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
def snapshot_factory(request_factory, context):

    def create(events=None, quality=None):

        alignment_request = request_factory(
            events=events,
            quality=quality,
        )

        result = align_practice_events(
            alignment_request,
            context,
        )

        assert result.status == "success"
        assert result.data is not None

        return SnapshotRequest(

            snapshot_id="snapshot-001",
            state_version=1,

            alignment=result.data,

            quality=alignment_request.quality,

            actual_config=(
                context.actual_config.model_copy(
                    deep=True
                )
            ),

            actual_config_ref="test-ack-config-001",

            previous_snapshot_ref=None,
            intervention_refs=[],
        )

    return create


def get_snapshot_result(request, context):

    result = build_practice_snapshot(
        request,
        context,
    )

    assert result.status == "success"
    assert result.data is not None

    return result.data


def test_snapshot_ready(
    snapshot_factory, context
):

    result = build_practice_snapshot(
        snapshot_factory(),
        context,
    )

    assert result.status == "success"
    assert result.outcome == "snapshot_ready"

    snapshot = result.data

    assert snapshot.snapshot_id == "snapshot-001"
    assert snapshot.state_version == 1

    assert snapshot.metrics.matched_note_ratio == 1.0

    assert snapshot.metrics.timing_mae_ms == 22.5

    assert snapshot.contact_verified is False


def test_all_metrics_have_evidence(
    snapshot_factory, context
):

    snapshot = get_snapshot_result(
        snapshot_factory(),
        context,
    )

    expected = set(
        snapshot.metrics.model_dump()
    )

    actual = {
        item.metric_name
        for item in snapshot.metric_evidence
    }

    assert actual == expected

    for item in snapshot.metric_evidence:

        assert item.input_source == "camera_pose"

        assert (
            item.alignment_ref
            == snapshot.alignment_ref
        )

        assert (
            item.quality_ref
            == snapshot.quality_ref
        )

        assert (
            item.actual_config_ref
            == snapshot.actual_config_ref
        )

        assert item.value == getattr(
            snapshot.metrics,
            item.metric_name,
        )


def test_timing_evidence_denominator(
    snapshot_factory, context
):

    snapshot = get_snapshot_result(
        snapshot_factory(),
        context,
    )

    bindings = {
        item.metric_name: item
        for item in snapshot.metric_evidence
    }

    timing = bindings["timing_mae_ms"]

    assert timing.value == 22.5
    assert timing.unit == "ms"

    assert timing.denominator == 4
    assert timing.excluded_count == 0

    assert timing.note_indices == (0, 1, 2, 3)

    assert len(timing.event_ids) == 4


def test_unavailable_metric_preserved(
    snapshot_factory, context
):

    snapshot = get_snapshot_result(
        snapshot_factory(),
        context,
    )

    assert snapshot.metrics.duration_mae_ms is None

    unavailable = {
        item.metric_name: item.reason_code
        for item in snapshot.unavailable_metrics
    }

    assert (
        unavailable["duration_mae_ms"]
        == "PRESS_RELEASE_NOT_DEFINED"
    )


def test_insufficient_metrics(
    snapshot_factory, context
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

    result = build_practice_snapshot(
        snapshot_factory(
            events=[],
            quality=quality,
        ),
        context,
    )

    assert result.status == "success"

    assert (
        result.outcome
        == "insufficient_metrics"
    )

    assert result.data.metrics.matched_note_ratio is None
    assert result.data.metrics.timing_mae_ms is None

    assert (
        result.data.denominators.excluded_note_count
        == 4
    )


def test_snapshot_is_frozen(
    snapshot_factory, context
):

    snapshot = get_snapshot_result(
        snapshot_factory(),
        context,
    )

    with pytest.raises(ValidationError):

        snapshot.state_version = 2


def test_nested_snapshot_is_frozen(
    snapshot_factory, context
):

    snapshot = get_snapshot_result(
        snapshot_factory(),
        context,
    )

    with pytest.raises(ValidationError):

        snapshot.actual_config.bpm = 90.0

    with pytest.raises(ValidationError):

        snapshot.metrics.matched_note_ratio = 0.0

    with pytest.raises(ValidationError):

        snapshot.metric_evidence[0].value = 100

    assert isinstance(snapshot.evidence_refs, tuple)

    assert isinstance(
        snapshot.metric_evidence[0].evidence_refs,
        tuple,
    )


def test_original_input_changes_do_not_change_snapshot(
    snapshot_factory, context
):

    request = snapshot_factory()

    snapshot = get_snapshot_result(
        request,
        context,
    )

    original = snapshot.model_dump_json()

    request.actual_config.bpm = 90.0

    request.quality.quality_state = "hold_required"

    context.actual_config.bpm = 80.0

    request.alignment.matched = 0

    request.intervention_refs.append(
        "new-intervention"
    )

    assert snapshot.model_dump_json() == original


def test_actual_config_mismatch(
    snapshot_factory, context
):

    request = snapshot_factory()

    request.actual_config.bpm = 90.0

    result = build_practice_snapshot(
        request,
        context,
    )

    assert result.status == "error"
    assert result.data is None

    assert (
        result.outcome
        == "inconsistent_evidence"
    )

    assert (
        result.diagnostics[
            "compute_supported_metrics"
        ].error_code
        == "ACTUAL_CONFIG_MISMATCH"
    )


def test_quality_reference_mismatch(
    snapshot_factory, context
):

    request = snapshot_factory()

    request.quality.quality_id = "other-quality"

    result = build_practice_snapshot(
        request,
        context,
    )

    assert result.status == "error"
    assert result.data is None

    assert (
        result.diagnostics[
            "compute_supported_metrics"
        ].error_code
        == "QUALITY_REFERENCE_MISMATCH"
    )


def test_intervention_history_preserved(
    snapshot_factory, context
):

    request = snapshot_factory()

    request.intervention_refs = [
        "intervention-001",
        "intervention-002",
    ]

    request.previous_snapshot_ref = (
        "snapshot-previous"
    )

    snapshot = get_snapshot_result(
        request,
        context,
    )

    assert snapshot.intervention_refs == (
        "intervention-001",
        "intervention-002",
    )

    assert (
        snapshot.previous_snapshot_ref
        == "snapshot-previous"
    )

    assert (
        "intervention-001"
        in snapshot.evidence_refs
    )

    assert (
        "snapshot-previous"
        in snapshot.evidence_refs
    )


def test_new_snapshot_preserves_old_version(
    snapshot_factory, context
):

    request = snapshot_factory()

    first = get_snapshot_result(
        request,
        context,
    )

    request.snapshot_id = "snapshot-002"
    request.state_version = 2

    request.previous_snapshot_ref = (
        first.snapshot_id
    )

    second = get_snapshot_result(
        request,
        context,
    )

    assert first.snapshot_id == "snapshot-001"
    assert first.state_version == 1

    assert second.snapshot_id == "snapshot-002"
    assert second.state_version == 2

    assert (
        second.previous_snapshot_ref
        == first.snapshot_id
    )


def test_snapshot_json_roundtrip(
    snapshot_factory, context
):

    snapshot = get_snapshot_result(
        snapshot_factory(),
        context,
    )

    serialized = snapshot.model_dump_json()

    restored = PracticeSnapshot.model_validate_json(
        serialized
    )

    assert restored == snapshot

    payload = json.loads(serialized)

    assert (
        payload["schema_version"]
        == "practice-snapshot.v1"
    )

    assert payload["contact_verified"] is False

    assert (
        payload["metrics"]["duration_mae_ms"]
        is None
    )


def test_s08_diagnostics(
    snapshot_factory, context
):

    result = build_practice_snapshot(
        snapshot_factory(),
        context,
    )

    expected = {
        "compute_supported_metrics",
        "mark_unavailable_metrics",
        "bind_metric_evidence",
        "freeze_coach_snapshot",
    }

    assert set(result.diagnostics) == expected

    assert all(
        diagnostic.status == "success"
        for diagnostic in result.diagnostics.values()
    )


def test_deterministic_snapshot(
    snapshot_factory, context
):

    request = snapshot_factory()

    first = build_practice_snapshot(
        request,
        context,
    )

    second = build_practice_snapshot(
        request,
        context,
    )

    assert first == second

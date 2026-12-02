
import pytest

from pthoven_analysis.comparison import (
    match_exercise_scope,
    compare_actual_conditions,
)

from test_alignment import (
    exercise,
    context,
)

from test_s07 import request_factory

from test_s08 import (
    snapshot_factory,
    get_snapshot_result,
)


@pytest.fixture
def attempt_pair(snapshot_factory, context):

    before = get_snapshot_result(
        snapshot_factory(),
        context,
    )

    duration = (
        before.end_ms - before.start_ms
    )

    # Construct comparison fixtures.
    # These are synthetic snapshots, not real attempts.

    after = before.model_copy(
        update={
            "snapshot_id": "snapshot-002",

            "attempt_id": "attempt-002",

            "state_version": (
                before.state_version + 1
            ),

            "start_ms": before.end_ms + 1000.0,

            "end_ms": (
                before.end_ms
                + 1000.0
                + duration
            ),

            "previous_snapshot_ref": (
                before.snapshot_id
            ),
        }
    )

    return before, after


def update_config(snapshot, **changes):

    return snapshot.model_copy(
        update={
            "actual_config": (
                snapshot.actual_config.model_copy(
                    update=changes
                )
            )
        }
    )


def test_same_exercise_scope(attempt_pair):

    before, after = attempt_pair

    result = match_exercise_scope(
        before,
        after,
    )

    assert result.scope_status == "same_scope"

    assert result.requires_recomputation is False

    assert result.common_range.start_index == 0
    assert result.common_range.end_index == 3

    assert result.common_range.note_count == 4


def test_partial_overlap(attempt_pair):

    before, after = attempt_pair

    after = update_config(
        after,
        start_index=2,
        end_index=5,
    )

    result = match_exercise_scope(
        before,
        after,
    )

    assert result.scope_status == "partial_overlap"

    assert result.requires_recomputation is True

    assert result.common_range.start_index == 2
    assert result.common_range.end_index == 3

    assert result.common_range.note_count == 2


def test_single_note_overlap(attempt_pair):

    before, after = attempt_pair

    after = update_config(
        after,
        start_index=3,
        end_index=6,
    )

    result = match_exercise_scope(
        before,
        after,
    )

    assert result.common_range.start_index == 3

    assert result.common_range.end_index == 3

    assert result.common_range.note_count == 1


def test_no_common_range(attempt_pair):

    before, after = attempt_pair

    after = update_config(
        after,
        start_index=4,
        end_index=7,
    )

    result = match_exercise_scope(
        before,
        after,
    )

    assert result.scope_status == "no_overlap"

    assert result.common_range is None


def test_different_exercise(attempt_pair):

    before, after = attempt_pair

    after = after.model_copy(
        update={
            "exercise_ref": "another-exercise.v1"
        }
    )

    result = match_exercise_scope(
        before,
        after,
    )

    assert (
        result.scope_status
        == "different_exercise"
    )

    assert result.common_range is None


def test_same_actual_conditions(attempt_pair):

    before, after = attempt_pair

    result = compare_actual_conditions(
        before,
        after,
    )

    assert result.differences == ()

    assert result.blocking_reasons == ()

    assert result.has_changed_conditions is False


def test_tempo_change(attempt_pair):

    before, after = attempt_pair

    after = update_config(
        after,
        bpm=80.0,
    )

    result = compare_actual_conditions(
        before,
        after,
    )

    assert result.has_changed_conditions is True

    differences = {
        item.field_name: item
        for item in result.differences
    }

    assert differences["bpm"].before_value == 60.0

    assert differences["bpm"].after_value == 80.0

    assert (
        differences["bpm"].reason_code
        == "TEMPO_CHANGED"
    )


def test_hint_change(attempt_pair):

    before, after = attempt_pair

    after = update_config(
        after,
        hint_level=2,
    )

    result = compare_actual_conditions(
        before,
        after,
    )

    assert result.has_changed_conditions is True

    assert "HINT_LEVEL_CHANGED" in result.caveats


def test_input_source_mismatch(attempt_pair):

    before, after = attempt_pair

    after = after.model_copy(
        update={
            "input_source": "keyboard"
        }
    )

    result = compare_actual_conditions(
        before,
        after,
    )

    assert (
        "INPUT_SOURCE_MISMATCH"
        in result.blocking_reasons
    )


def test_calibration_change(attempt_pair):

    before, after = attempt_pair

    after = after.model_copy(
        update={
            "calibration_version": (
                before.calibration_version + 1
            )
        }
    )

    result = compare_actual_conditions(
        before,
        after,
    )

    assert result.has_changed_conditions is True

    assert "CALIBRATION_CHANGED" in result.caveats


def test_geometry_change(attempt_pair):

    before, after = attempt_pair

    after = after.model_copy(
        update={
            "geometry_version": (
                before.geometry_version + 1
            )
        }
    )

    result = compare_actual_conditions(
        before,
        after,
    )

    assert "GEOMETRY_CHANGED" in result.caveats


def test_config_version_only(attempt_pair):

    before, after = attempt_pair

    after = update_config(
        after,
        config_version=(
            before.actual_config.config_version + 1
        ),
    )

    result = compare_actual_conditions(
        before,
        after,
    )

    assert result.has_changed_conditions is False

    assert len(result.differences) == 1

    assert (
        result.differences[0].impact
        == "metadata_only"
    )


@pytest.mark.parametrize(
    "field_name,reason_code",
    [
        (
            "observation_policy_version",
            "QUALITY_POLICY_MISMATCH",
        ),
        (
            "alignment_policy_version",
            "ALIGNMENT_POLICY_MISMATCH",
        ),
        (
            "formula_version",
            "METRIC_FORMULA_MISMATCH",
        ),
    ],
)
def test_policy_mismatch(
    attempt_pair,
    field_name,
    reason_code,
):

    before, after = attempt_pair

    after = after.model_copy(
        update={
            field_name: "different-policy.v2"
        }
    )

    result = compare_actual_conditions(
        before,
        after,
    )

    assert reason_code in result.blocking_reasons


def test_different_clock_recorded(attempt_pair):

    before, after = attempt_pair

    after = after.model_copy(
        update={
            "clock_id": "different-clock"
        }
    )

    result = compare_actual_conditions(
        before,
        after,
    )

    assert (
        "CROSS_CLOCK_ABSOLUTE_TIME_NOT_COMPARABLE"
        in result.caveats
    )


def test_same_attempt_rejected(attempt_pair):

    before, after = attempt_pair

    after = after.model_copy(
        update={
            "attempt_id": before.attempt_id
        }
    )

    with pytest.raises(
        ValueError,
        match="SAME_ATTEMPT",
    ):

        match_exercise_scope(before, after)


def test_session_mismatch(attempt_pair):

    before, after = attempt_pair

    after = after.model_copy(
        update={
            "session_id": "another-session"
        }
    )

    with pytest.raises(
        ValueError,
        match="SESSION_MISMATCH",
    ):

        compare_actual_conditions(
            before,
            after,
        )


def test_invalid_snapshot_order(attempt_pair):

    before, after = attempt_pair

    with pytest.raises(
        ValueError,
        match="INVALID_SNAPSHOT_ORDER",
    ):

        match_exercise_scope(after, before)


def test_overlapping_attempts(attempt_pair):

    before, after = attempt_pair

    after = after.model_copy(
        update={
            "start_ms": before.start_ms
        }
    )

    with pytest.raises(
        ValueError,
        match="OVERLAPPING_ATTEMPTS",
    ):

        match_exercise_scope(
            before,
            after,
        )


def test_evidence_preserved(attempt_pair):

    before, after = attempt_pair

    result = match_exercise_scope(
        before,
        after,
    )

    assert before.snapshot_id in result.evidence_refs

    assert after.snapshot_id in result.evidence_refs

    assert before.alignment_ref in result.evidence_refs


def test_deterministic_comparison(attempt_pair):

    before, after = attempt_pair

    first = compare_actual_conditions(
        before,
        after,
    )

    second = compare_actual_conditions(
        before,
        after,
    )

    assert first == second


def test_original_snapshots_not_modified(attempt_pair):

    before, after = attempt_pair

    original_before = before.model_dump_json()
    original_after = after.model_dump_json()

    match_exercise_scope(before, after)

    compare_actual_conditions(before, after)

    assert before.model_dump_json() == original_before

    assert after.model_dump_json() == original_after

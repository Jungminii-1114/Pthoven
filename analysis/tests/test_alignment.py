
import pytest

from pthoven_analysis.alignment import (
    build_expected_timeline,
)

from pthoven_analysis.contracts import (
    AppliedPracticeConfig,
    AttemptContext,
    EvaluationPolicy,
    ExerciseExcerpt,
    ExpectedNote,
)


@pytest.fixture
def exercise():

    return ExerciseExcerpt(
        exercise_ref="test-exercise.v1",
        time_signature=(4, 4),

        evaluation_policy=EvaluationPolicy(
            assess_onsets=True,
            assess_duration=False,
            assess_velocity=False,
            observations_must_not_be_snapped_to_reference=True,
        ),

        notes=[
            ExpectedNote(
                note_id=f"n{i + 1:03d}",
                note_index=i,
                midi_note=midi,
                virtual_key=key,
                onset_quarter=float(i),
                duration_quarter=1.0,
                source_measure_id="m0001",
            )
            for i, (midi, key) in enumerate([
                (64, "E4"),
                (62, "D4"),
                (60, "C4"),
                (62, "D4"),
            ])
        ],
    )


@pytest.fixture
def context():

    return AttemptContext(
        session_id="session-001",
        attempt_id="attempt-001",
        exercise_ref="test-exercise.v1",
        clock_id="browser-clock-001",
        input_source="camera_pose",

        start_ms=1000.0,
        end_ms=15000.0,

        calibration_version=1,
        geometry_version=1,
        command_epoch=1,

        actual_config=AppliedPracticeConfig(
            bpm=60.0,
            start_index=0,
            end_index=3,
            hint_level=0,
            config_version=1,
        ),
    )


def test_expected_timeline_60_bpm(exercise, context):

    timeline = build_expected_timeline(
        exercise,
        context,
        time_origin_ms=5000.0,
        origin_quarter=0.0,
    )

    assert len(timeline) == 4

    assert [
        note.expected_onset_ms for note in timeline
    ] == [
        5000.0,
        6000.0,
        7000.0,
        8000.0,
    ]

    assert timeline[0].expected_offset_ms == 6000.0


def test_expected_timeline_90_bpm(exercise, context):

    context.actual_config.bpm = 90.0

    timeline = build_expected_timeline(
        exercise,
        context,
        time_origin_ms=5000.0,
        origin_quarter=0.0,
    )

    assert timeline[1].expected_onset_ms == pytest.approx(
        5000.0 + 60000.0 / 90.0
    )


def test_partial_exercise_range(exercise, context):

    context.actual_config.start_index = 2
    context.actual_config.end_index = 3

    timeline = build_expected_timeline(
        exercise,
        context,
        time_origin_ms=5000.0,
        origin_quarter=2.0,
    )

    assert len(timeline) == 2

    assert timeline[0].note_index == 2
    assert timeline[0].note_id == "n003"

    assert timeline[0].expected_onset_ms == 5000.0
    assert timeline[1].expected_onset_ms == 6000.0


def test_leading_rest_preserved(exercise, context):

    context.actual_config.start_index = 2
    context.actual_config.end_index = 3

    timeline = build_expected_timeline(
        exercise,
        context,
        time_origin_ms=5000.0,
        origin_quarter=1.0,
    )

    assert timeline[0].expected_onset_ms == 6000.0


def test_note_identity_preserved(exercise, context):

    timeline = build_expected_timeline(
        exercise,
        context,
        time_origin_ms=5000.0,
        origin_quarter=0.0,
    )

    assert timeline[0].note_id == "n001"
    assert timeline[0].note_index == 0
    assert timeline[0].midi_note == 64
    assert timeline[0].virtual_key == "E4"
    assert timeline[0].source_measure_id == "m0001"


def test_exercise_mismatch(exercise, context):

    context.exercise_ref = "different-exercise.v1"

    with pytest.raises(
        ValueError,
        match="EXERCISE_MISMATCH",
    ):
        build_expected_timeline(
            exercise,
            context,
            time_origin_ms=5000.0,
            origin_quarter=0.0,
        )


def test_invalid_range(exercise, context):

    context.actual_config.end_index = 10

    with pytest.raises(
        ValueError,
        match="INVALID_EXERCISE_RANGE",
    ):
        build_expected_timeline(
            exercise,
            context,
            time_origin_ms=5000.0,
            origin_quarter=0.0,
        )


@pytest.mark.parametrize(
    "origin",
    [
        -1.0,
        999.0,
        15000.0,
        float("nan"),
        float("inf"),
        True,
    ],
)
def test_invalid_time_origin(exercise, context, origin):

    with pytest.raises(
        ValueError,
        match="INVALID_TIME_ORIGIN",
    ):
        build_expected_timeline(
            exercise,
            context,
            time_origin_ms=origin,
            origin_quarter=0.0,
        )


def test_note_before_score_origin(exercise, context):

    with pytest.raises(
        ValueError,
        match="NOTE_BEFORE_SCORE_ORIGIN",
    ):
        build_expected_timeline(
            exercise,
            context,
            time_origin_ms=5000.0,
            origin_quarter=1.0,
        )


def test_deterministic_output(exercise, context):

    first = build_expected_timeline(
        exercise,
        context,
        time_origin_ms=5000.0,
        origin_quarter=0.0,
    )

    second = build_expected_timeline(
        exercise,
        context,
        time_origin_ms=5000.0,
        origin_quarter=0.0,
    )

    assert first == second


import pytest

from pthoven_analysis.alignment import (
    mask_unobservable_targets,
)

from pthoven_analysis.contracts import (
    AppliedPracticeConfig,
    AttemptContext,
    EvaluationWindow,
    ExpectedTimelineNote,
    ObservationScope,
    QualityAssessment,
    QualityDenominators,
    QualityInterval,
)


@pytest.fixture
def context():

    return AttemptContext(
        session_id="session-001",
        attempt_id="attempt-001",
        exercise_ref="exercise.v1",
        clock_id="clock-001",
        input_source="camera_pose",

        start_ms=1000.0,
        end_ms=10000.0,

        calibration_version=1,
        geometry_version=1,
        command_epoch=1,

        actual_config=AppliedPracticeConfig(
            start_index=0,
            end_index=0,
            bpm=60.0,
            hint_level=0,
            config_version=1,
        ),
    )


@pytest.fixture
def timeline():

    return [
        ExpectedTimelineNote(
            note_id="n001",
            note_index=0,
            midi_note=64,
            virtual_key="E4",
            source_measure_id="m0001",
            expected_onset_ms=5000.0,
            expected_offset_ms=6000.0,
        )
    ]


@pytest.fixture
def windows():

    return {
        0: EvaluationWindow(
            start_ms=4800.0,
            end_ms=5200.0,
        )
    }


def make_interval(start, end, *, unknown=False):

    return QualityInterval(
        start_ms=start,
        end_ms=end,

        scope=ObservationScope(
            kind="session",
            target_id=None,
        ),

        reasons=["TRACKING_GAP"] if unknown else [],

        evidence_refs=["observation-001"],
    )


def make_quality(usable, unknown):

    return QualityAssessment(
        quality_id="quality-001",
        quality_state="usable_provisional",
        policy_version="test-quality.v1",

        session_id="session-001",
        clock_id="clock-001",

        command_epoch=1,
        calibration_version=1,
        geometry_version=1,
        config_version=1,

        scope=ObservationScope(
            kind="session",
            target_id=None,
        ),

        usable_intervals=usable,
        unknown_intervals=unknown,

        denominators=QualityDenominators(
            processed_frame_count=100,
            usable_observation_count=80,
            usable_duration_ms=sum(
                interval.end_ms - interval.start_ms
                for interval in usable
            ),
            unknown_duration_ms=sum(
                interval.end_ms - interval.start_ms
                for interval in unknown
                if interval.end_ms is not None
            ),
        ),

        reason_codes=[],
        contact_verified=False,
    )


def run_mask(timeline, quality, context, windows):

    return mask_unobservable_targets(
        timeline,
        quality,
        context,
        evaluation_windows=windows,
    )[0]


def test_fully_observable(timeline, context, windows):

    quality = make_quality(
        [make_interval(4000.0, 6000.0)],
        [],
    )

    result = run_mask(timeline, quality, context, windows)

    assert result.evaluable is True
    assert result.reason_codes == []


def test_unknown_overlap(timeline, context, windows):

    quality = make_quality(
        [
            make_interval(4000.0, 5100.0),
            make_interval(5150.0, 6000.0),
        ],
        [
            make_interval(
                5100.0, 5150.0, unknown=True
            )
        ],
    )

    result = run_mask(timeline, quality, context, windows)

    assert result.evaluable is False
    assert "UNKNOWN_INTERVAL" in result.reason_codes
    assert "TRACKING_GAP" in result.reason_codes


def test_adjacent_usable_intervals(
    timeline, context, windows
):

    quality = make_quality(
        [
            make_interval(4000.0, 5000.0),
            make_interval(5000.0, 6000.0),
        ],
        [],
    )

    result = run_mask(timeline, quality, context, windows)

    assert result.evaluable is True


def test_observation_gap(timeline, context, windows):

    quality = make_quality(
        [
            make_interval(4000.0, 4990.0),
            make_interval(5010.0, 6000.0),
        ],
        [],
    )

    result = run_mask(timeline, quality, context, windows)

    assert result.evaluable is False

    assert (
        "INSUFFICIENT_OBSERVATION_COVERAGE"
        in result.reason_codes
    )


def test_no_quality_coverage(timeline, context, windows):

    quality = make_quality([], [])

    result = run_mask(timeline, quality, context, windows)

    assert result.evaluable is False


def test_open_unknown_interval(
    timeline, context, windows
):

    quality = make_quality(
        [make_interval(4000.0, 4900.0)],
        [
            make_interval(
                4900.0, None, unknown=True
            )
        ],
    )

    result = run_mask(timeline, quality, context, windows)

    assert result.evaluable is False
    assert "UNKNOWN_INTERVAL" in result.reason_codes


def test_half_open_unknown_boundary(
    timeline, context, windows
):

    quality = make_quality(
        [make_interval(4800.0, 5200.0)],
        [
            make_interval(
                5200.0, 6000.0, unknown=True
            )
        ],
    )

    result = run_mask(timeline, quality, context, windows)

    assert result.evaluable is True


def test_outside_attempt(timeline, context, windows):

    context.end_ms = 5100.0

    quality = make_quality(
        [make_interval(4000.0, 6000.0)],
        [],
    )

    result = run_mask(timeline, quality, context, windows)

    assert result.evaluable is False
    assert "OUTSIDE_ATTEMPT" in result.reason_codes


@pytest.mark.parametrize(
    "field,value,error",
    [
        ("session_id", "other", "SESSION_MISMATCH"),
        ("clock_id", "other", "CLOCK_MISMATCH"),
        ("command_epoch", 2, "EPOCH_MISMATCH"),
        (
            "calibration_version",
            2,
            "CALIBRATION_MISMATCH",
        ),
        ("geometry_version", 2, "GEOMETRY_MISMATCH"),
        ("config_version", 2, "CONFIG_MISMATCH"),
    ],
)
def test_context_mismatch(
    timeline, context, windows, field, value, error
):

    quality = make_quality(
        [make_interval(4000.0, 6000.0)],
        [],
    )

    setattr(quality, field, value)

    with pytest.raises(ValueError, match=error):
        run_mask(timeline, quality, context, windows)


def test_missing_evaluation_window(timeline, context):

    quality = make_quality(
        [make_interval(4000.0, 6000.0)],
        [],
    )

    with pytest.raises(
        ValueError,
        match="EVALUATION_WINDOW_MISMATCH",
    ):
        mask_unobservable_targets(
            timeline,
            quality,
            context,
            evaluation_windows={},
        )


def test_evidence_preserved(timeline, context, windows):

    quality = make_quality(
        [make_interval(4000.0, 6000.0)],
        [],
    )

    result = run_mask(timeline, quality, context, windows)

    assert result.quality_ref == "quality-001"
    assert "quality-001" in result.evidence_refs
    assert "observation-001" in result.evidence_refs


def test_original_target_preserved(
    timeline, context, windows
):

    quality = make_quality(
        [make_interval(4000.0, 6000.0)],
        [],
    )

    original = timeline[0].model_dump()

    result = run_mask(timeline, quality, context, windows)

    assert result.target.model_dump() == original
    assert timeline[0].model_dump() == original


def test_unknown_overrides_usable(
    timeline, context, windows
):

    quality = make_quality(
        [make_interval(4000.0, 6000.0)],
        [
            make_interval(
                4900.0, 5100.0, unknown=True
            )
        ],
    )

    result = run_mask(timeline, quality, context, windows)

    assert result.evaluable is False


def test_finger_scope_not_assumed_global(
    timeline, context, windows
):

    quality = make_quality(
        [make_interval(4000.0, 6000.0)],
        [],
    )

    quality.scope = ObservationScope(
        kind="finger",
        target_id="index",
    )

    result = run_mask(timeline, quality, context, windows)

    assert result.evaluable is False

    assert (
        "UNSUPPORTED_QUALITY_SCOPE"
        in result.reason_codes
    )

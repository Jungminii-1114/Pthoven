
import pytest

from pthoven_analysis.b03 import (
    B03Request,
    run_b03,
)

from pthoven_analysis.storage import PracticeStore

from pthoven_analysis.contracts import (
    AttemptContext,
    AppliedPracticeConfig,
    EvaluationWindow,
    ExerciseExcerpt,
    ExpectedNote,
)

from pthoven_analysis.comparison import (
    ComparisonPolicy,
    recompute_common_metrics,
    check_metric_support,
)

from test_alignment import (
    exercise,
    context,
)

from test_s07 import request_factory
from test_event_alignment import make_event

from test_quality_masking import (
    make_interval,
    make_quality,
)


@pytest.fixture
def comparison_policy():

    # Test settings only.
    # These are not production thresholds.

    return ComparisonPolicy(

        policy_version="test-comparison.v1",

        min_evaluable_notes=2,
        min_timing_samples=2,

        max_excluded_note_ratio=0.5,
        max_timing_excluded_ratio=0.5,
    )


@pytest.fixture
def attempt_factory(
    request_factory,
    context,
    tmp_path,
):

    store = PracticeStore(
        tmp_path / "practice_records.jsonl"
    )

    def create(

        number,

        start_index=0,
        end_index=3,

        bpm=60.0,

        missed=(),
        unknown=(),
        wrong=(),

        error_ms=50.0,

        timing_policy_version="test-timing.v1",

        calibration_version=1,
    ):

        request = request_factory()

        # A six-note synthetic score for overlap tests.

        keys = [
            (64, "E4"),
            (62, "D4"),
            (60, "C4"),
            (62, "D4"),
            (64, "E4"),
            (65, "F4"),
        ]

        request.exercise = ExerciseExcerpt(

            exercise_ref=context.exercise_ref,

            notes=[
                ExpectedNote(

                    note_id=f"note-{index}",

                    note_index=index,

                    midi_note=midi,
                    virtual_key=key,

                    onset_quarter=float(index),
                    duration_quarter=1.0,

                    source_measure_id="measure-001",
                )
                for index, (midi, key)
                in enumerate(keys)
            ],

            time_signature=(4, 4),

            evaluation_policy=(
                request.exercise.evaluation_policy
            ),
        )

        shift = (number - 1) * 20000.0

        start = 1000.0 + shift
        end = 15000.0 + shift

        origin = 5000.0 + shift

        attempt = AttemptContext(

            session_id=context.session_id,
            attempt_id=f"attempt-{number}",

            exercise_ref=context.exercise_ref,

            clock_id=context.clock_id,
            input_source="camera_pose",

            start_ms=start,
            end_ms=end,

            calibration_version=calibration_version,
            geometry_version=1,
            command_epoch=1,

            actual_config=AppliedPracticeConfig(

                start_index=start_index,
                end_index=end_index,

                bpm=bpm,
                hint_level=0,
                config_version=1,
            ),
        )

        request.alignment_id = (
            f"alignment-{number}"
        )

        request.time_origin_ms = origin

        request.origin_quarter = float(
            start_index
        )

        request.timing_policy.policy_version = (
            timing_policy_version
        )

        request.evaluation_windows = {}

        events = []

        unknown_intervals = []

        for index in range(
            start_index,
            end_index + 1,
        ):

            onset = (
                origin
                + (index - start_index)
                * 60000.0 / bpm
            )

            request.evaluation_windows[index] = (
                EvaluationWindow(
                    start_ms=onset - 200.0,
                    end_ms=onset + 200.0,
                )
            )

            if index in unknown:

                unknown_intervals.append(
                    make_interval(
                        onset - 200.0,
                        onset + 200.0,
                        unknown=True,
                    )
                )

                continue

            if index in missed:
                continue

            midi = (
                67
                if index in wrong
                else keys[index][0]
            )

            events.append(
                make_event(

                    event_id=f"event-{number}-{index}",

                    t_ms=onset + error_ms,

                    midi_note=midi,

                    session_id=attempt.session_id,
                    attempt_id=attempt.attempt_id,
                    clock_id=attempt.clock_id,

                    calibration_version=(
                        calibration_version
                    ),
                )
            )

        usable_intervals = []

        cursor = start

        for interval in unknown_intervals:

            if cursor < interval.start_ms:

                usable_intervals.append(
                    make_interval(
                        cursor,
                        interval.start_ms,
                    )
                )

            cursor = interval.end_ms

        if cursor < end:

            usable_intervals.append(
                make_interval(cursor, end)
            )

        quality = make_quality(
            usable_intervals,
            unknown_intervals,
        )

        quality.quality_id = f"quality-{number}"

        quality.session_id = attempt.session_id
        quality.clock_id = attempt.clock_id

        quality.calibration_version = (
            calibration_version
        )

        request.quality = quality

        request.virtual_inputs.session_id = (
            attempt.session_id
        )

        request.virtual_inputs.attempt_id = (
            attempt.attempt_id
        )

        request.virtual_inputs.clock_id = (
            attempt.clock_id
        )

        request.virtual_inputs.events = events

        b03_request = B03Request(

            alignment_request=request,

            snapshot_id=f"snapshot-{number}",
            state_version=number,

            actual_config_ref=f"test-ack-{number}",

            previous_snapshot_ref=(
                f"snapshot-{number - 1}"
                if number > 1
                else None
            ),

            intervention_refs=[],
        )

        result = run_b03(
            b03_request,
            attempt,
            store,
        )

        assert result.status == "success", (
            result.model_dump()
        )

        assert result.data is not None

        return result.data

    return create


def recompute(before, after):

    return recompute_common_metrics(

        before.snapshot,
        after.snapshot,

        before.alignment,
        after.alignment,
    )


def check(
    before,
    after,
    policy,
):

    common = recompute(
        before,
        after,
    )

    return check_metric_support(

        before.snapshot,
        after.snapshot,

        common,
        policy,
    )


def test_common_range_recomputation(
    attempt_factory,
):

    before = attempt_factory(
        1,
        start_index=0,
        end_index=3,
        missed=(2,),
    )

    after = attempt_factory(
        2,
        start_index=2,
        end_index=5,
    )

    result = recompute(before, after)

    assert result.common_range.start_index == 2
    assert result.common_range.end_index == 3

    assert result.evaluable_note_indices == (2, 3)

    assert (
        before.snapshot.metrics.matched_note_ratio
        == 0.75
    )

    assert result.before.matched_note_ratio == 0.5

    assert result.after.matched_note_ratio == 1.0


def test_common_unknown_exclusion(
    attempt_factory,
):

    before = attempt_factory(
        1,
        missed=(1,),
        unknown=(2,),
    )

    after = attempt_factory(
        2,
        unknown=(3,),
    )

    result = recompute(before, after)

    assert result.evaluable_note_indices == (0, 1)

    assert result.excluded_note_indices == (2, 3)

    assert result.before.evaluable_note_count == 2

    assert result.after.evaluable_note_count == 2

    assert result.before.matched_note_ratio == 0.5

    assert result.after.matched_note_ratio == 1.0


def test_timing_uses_same_notes(
    attempt_factory,
):

    before = attempt_factory(
        1,
        missed=(1,),
        error_ms=50.0,
    )

    after = attempt_factory(
        2,
        missed=(2,),
        error_ms=-20.0,
    )

    result = recompute(before, after)

    assert result.timing_note_indices == (0, 3)

    assert result.before.timing_sample_count == 2

    assert result.after.timing_sample_count == 2

    assert result.before.timing_mae_ms == 50.0

    assert result.after.timing_mae_ms == 20.0


def test_no_common_evaluable_notes(
    attempt_factory,
):

    before = attempt_factory(
        1,
        unknown=(0, 1),
    )

    after = attempt_factory(
        2,
        unknown=(2, 3),
    )

    result = recompute(before, after)

    assert result.evaluable_note_indices == ()

    assert result.before.matched_note_ratio is None

    assert result.after.matched_note_ratio is None

    assert result.before.timing_mae_ms is None

    assert result.after.timing_mae_ms is None


def test_all_missed_ratio_is_zero(
    attempt_factory,
):

    before = attempt_factory(
        1,
        missed=(0, 1, 2, 3),
    )

    after = attempt_factory(2)

    result = recompute(before, after)

    assert result.before.matched_note_ratio == 0.0

    assert result.after.matched_note_ratio == 1.0

    assert result.before.timing_mae_ms is None

    assert result.after.timing_mae_ms is None


def test_wrong_note_count_preserved(
    attempt_factory,
):

    before = attempt_factory(
        1,
        wrong=(0,),
    )

    after = attempt_factory(2)

    result = recompute(before, after)

    assert result.before.wrong_note_count == 1

    assert result.before.matched_note_count == 3

    assert result.before.matched_note_ratio == 0.75


def test_no_overlap_rejected(
    attempt_factory,
):

    before = attempt_factory(
        1,
        start_index=0,
        end_index=1,
    )

    after = attempt_factory(
        2,
        start_index=4,
        end_index=5,
    )

    with pytest.raises(
        ValueError,
        match="NO_COMPARABLE_EXERCISE_SCOPE",
    ):

        recompute(before, after)


def test_wrong_alignment_reference(
    attempt_factory,
):

    before = attempt_factory(1)
    after = attempt_factory(2)

    with pytest.raises(
        ValueError,
        match="ALIGNMENT_REFERENCE_MISMATCH",
    ):

        recompute_common_metrics(

            before.snapshot,
            after.snapshot,

            after.alignment,
            before.alignment,
        )


def test_note_identity_mismatch(
    attempt_factory,
):

    before = attempt_factory(1)
    after = attempt_factory(2)

    modified = after.alignment.model_copy(
        deep=True
    )

    # Change a measure identity without changing
    # the numeric metrics.

    modified.pairs[0].target.source_measure_id = (
        "different-measure"
    )

    with pytest.raises(
        ValueError,
        match="COMMON_NOTE_IDENTITY_MISMATCH",
    ):

        recompute_common_metrics(

            before.snapshot,
            after.snapshot,

            before.alignment,
            modified,
        )


def test_both_supported_axes(
    attempt_factory,
    comparison_policy,
):

    before = attempt_factory(1)
    after = attempt_factory(2)

    report = check(
        before,
        after,
        comparison_policy,
    )

    assert report.comparable_axes == (
        "matched_note_ratio",
        "timing_mae_ms",
    )

    assert report.excluded_axes == (
        "duration_mae_ms",
        "extra_note_count",
    )


def test_timing_only_excluded(
    attempt_factory,
    comparison_policy,
):

    before = attempt_factory(
        1,
        missed=(0, 1, 2),
    )

    after = attempt_factory(2)

    report = check(
        before,
        after,
        comparison_policy,
    )

    assert report.comparable_axes == (
        "matched_note_ratio",
    )

    axes = {
        axis.metric_name: axis
        for axis in report.axes
    }

    assert (
        "INSUFFICIENT_TIMING_SAMPLES"
        in axes["timing_mae_ms"].reason_codes
    )


def test_timing_policy_mismatch(
    attempt_factory,
    comparison_policy,
):

    before = attempt_factory(1)

    after = attempt_factory(
        2,
        timing_policy_version="test-timing.v2",
    )

    report = check(
        before,
        after,
        comparison_policy,
    )

    assert report.comparable_axes == (
        "matched_note_ratio",
    )


def test_excessive_exclusion(
    attempt_factory,
    comparison_policy,
):

    before = attempt_factory(
        1,
        unknown=(0, 1, 2),
    )

    after = attempt_factory(2)

    report = check(
        before,
        after,
        comparison_policy,
    )

    assert report.comparable_axes == ()

    axes = {
        axis.metric_name: axis
        for axis in report.axes
    }

    assert (
        "EXCESSIVE_NOTE_EXCLUSION"
        in axes["matched_note_ratio"].reason_codes
    )


def test_exclusion_threshold_boundary(
    attempt_factory,
    comparison_policy,
):

    before = attempt_factory(
        1,
        unknown=(0, 1),
    )

    after = attempt_factory(2)

    report = check(
        before,
        after,
        comparison_policy,
    )

    assert "matched_note_ratio" in report.comparable_axes


def test_tempo_change_does_not_block(
    attempt_factory,
    comparison_policy,
):

    before = attempt_factory(
        1,
        bpm=60.0,
    )

    after = attempt_factory(
        2,
        bpm=80.0,
    )

    report = check(
        before,
        after,
        comparison_policy,
    )

    assert "matched_note_ratio" in report.comparable_axes

    assert "timing_mae_ms" in report.comparable_axes


def test_calibration_change_blocks(
    attempt_factory,
    comparison_policy,
):

    before = attempt_factory(1)

    after = attempt_factory(
        2,
        calibration_version=2,
    )

    report = check(
        before,
        after,
        comparison_policy,
    )

    assert report.comparable_axes == ()

    axes = {
        axis.metric_name: axis
        for axis in report.axes
    }

    assert (
        "CALIBRATION_CHANGED"
        in axes["matched_note_ratio"].reason_codes
    )


def test_evidence_preserved(
    attempt_factory,
):

    before = attempt_factory(1)
    after = attempt_factory(2)

    result = recompute(before, after)

    assert (
        before.snapshot.snapshot_id
        in result.evidence_refs
    )

    assert (
        after.snapshot.snapshot_id
        in result.evidence_refs
    )

    assert (
        before.alignment.alignment_id
        in result.evidence_refs
    )

    assert (
        after.alignment.alignment_id
        in result.evidence_refs
    )


def test_deterministic_recomputation(
    attempt_factory,
):

    before = attempt_factory(1)
    after = attempt_factory(2)

    first = recompute(before, after)
    second = recompute(before, after)

    assert first == second


def test_original_records_not_modified(
    attempt_factory,
):

    before = attempt_factory(1)
    after = attempt_factory(2)

    original_before = before.model_dump_json()
    original_after = after.model_dump_json()

    recompute(before, after)

    assert before.model_dump_json() == original_before

    assert after.model_dump_json() == original_after

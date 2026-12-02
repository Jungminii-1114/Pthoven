
import pytest

from pthoven_analysis.alignment import (
    align_practice_events,
)

from pthoven_analysis.contracts import (
    AlignmentRequest,
    EvaluationWindow,
    TimingPolicy,
)

from test_alignment import (
    exercise,
    context,
)

from test_event_alignment import (
    make_event,
)

from test_quality_masking import (
    make_interval,
    make_quality,
)

from pthoven_analysis.contracts import (
    VirtualInputBatch,
)


@pytest.fixture
def request_factory(exercise, context):

    def create(events=None, quality=None):

        if events is None:
            events = [
                make_event(
                    event_id="event-001",
                    t_ms=5050.0,
                    midi_note=64,
                ),
                make_event(
                    event_id="event-002",
                    t_ms=5960.0,
                    midi_note=62,
                ),
                make_event(
                    event_id="event-003",
                    t_ms=7000.0,
                    midi_note=60,
                ),
                make_event(
                    event_id="event-004",
                    t_ms=8000.0,
                    midi_note=62,
                ),
            ]

        if quality is None:
            quality = make_quality(
                [make_interval(1000.0, 15000.0)],
                [],
            )

        quality.session_id = context.session_id
        quality.clock_id = context.clock_id

        normalized_events = []

        for event in events:

            normalized_events.append(
                event.model_copy(
                    update={
                        "session_id": context.session_id,
                        "attempt_id": context.attempt_id,
                        "clock_id": context.clock_id,
                    }
                )
            )

        return AlignmentRequest(
            alignment_id="align-attempt-001",

            exercise=exercise,

            virtual_inputs=VirtualInputBatch(
                session_id=context.session_id,
                attempt_id=context.attempt_id,
                clock_id=context.clock_id,
                source="camera_pose",
                events=normalized_events,
            ),

            quality=quality,

            time_origin_ms=5000.0,
            origin_quarter=0.0,

            evaluation_windows={
                index: EvaluationWindow(
                    start_ms=onset - 200.0,
                    end_ms=onset + 200.0,
                )
                for index, onset in enumerate([
                    5000.0,
                    6000.0,
                    7000.0,
                    8000.0,
                ])
            },

            alignment_policy_version="test-alignment.v1",

            timing_policy=TimingPolicy(
                policy_version="test-timing.v1",
                time_field="t_ms",
                offset_policy="none",
                offset_ms=0.0,
            ),
        )

    return create


def test_complete_alignment(
    request_factory, context
):

    result = align_practice_events(
        request_factory(),
        context,
    )

    assert result.status == "success"
    assert result.outcome == "aligned"

    assert result.data.matched == 4
    assert result.data.wrong == 0
    assert result.data.missed == 0
    assert result.data.extra == 0
    assert result.data.unknown == 0

    assert result.data.evaluable_count == 4
    assert result.data.excluded_count == 0


def test_timing_sample_values(
    request_factory, context
):

    result = align_practice_events(
        request_factory(),
        context,
    )

    samples = result.data.timing_samples

    assert len(samples) == 4

    assert [
        sample.signed_error_ms
        for sample in samples
    ] == [50.0, -40.0, 0.0, 0.0]

    assert [
        sample.absolute_error_ms
        for sample in samples
    ] == [50.0, 40.0, 0.0, 0.0]


def test_wrong_note_excluded_from_timing(
    request_factory, context
):

    result = align_practice_events(
        request_factory(events=[
            make_event(midi_note=65),
        ]),
        context,
    )

    assert result.data.wrong == 1
    assert result.data.missed == 3

    assert result.data.timing_samples == []
    assert result.data.timing_available is False

    assert (
        result.data.timing_unavailable_reason
        == "NO_VALID_TIMING_PAIRS"
    )


def test_no_input_is_not_execution_failure(
    request_factory, context
):

    result = align_practice_events(
        request_factory(events=[]),
        context,
    )

    assert result.status == "success"
    assert result.outcome == "aligned"

    assert result.data.missed == 4
    assert result.data.evaluable_count == 4
    assert result.data.timing_samples == []


def test_all_unknown(
    request_factory, context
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

    result = align_practice_events(
        request_factory(events=[], quality=quality),
        context,
    )

    assert result.status == "success"

    assert (
        result.outcome
        == "insufficient_alignment"
    )

    assert result.data.unknown == 4
    assert result.data.missed == 0
    assert result.data.evaluable_count == 0
    assert result.data.excluded_count == 4
    assert result.data.timing_samples == []


def test_partially_evaluable(
    request_factory, context
):

    quality = make_quality(
        [
            make_interval(1000.0, 6800.0),
            make_interval(7200.0, 15000.0),
        ],
        [
            make_interval(
                6800.0,
                7200.0,
                unknown=True,
            )
        ],
    )

    result = align_practice_events(
        request_factory(quality=quality),
        context,
    )

    assert result.status == "success"

    assert (
        result.outcome
        == "partially_evaluable"
    )

    assert result.data.matched == 3
    assert result.data.unknown == 1

    assert result.data.evaluable_count == 3
    assert result.data.excluded_count == 1

    assert len(result.data.timing_samples) == 3


def test_clock_mismatch(
    request_factory, context
):

    request = request_factory()

    request.quality.clock_id = "different-clock"

    result = align_practice_events(
        request,
        context,
    )

    assert result.status == "error"
    assert result.data is None
    assert result.outcome == "clock_mismatch"

    assert (
        result.diagnostics[
            "mask_unobservable_targets"
        ].status == "failed"
    )

    assert (
        result.diagnostics[
            "align_virtual_events"
        ].status == "skipped"
    )


def test_all_internal_diagnostics(
    request_factory, context
):

    result = align_practice_events(
        request_factory(),
        context,
    )

    expected_steps = {
        "build_expected_timeline",
        "mask_unobservable_targets",
        "align_virtual_events",
        "extract_valid_timing_pairs",
    }

    assert set(result.diagnostics) == expected_steps

    assert all(
        diagnostic.status == "success"
        for diagnostic in result.diagnostics.values()
    )


def test_unsupported_onset_metric(
    request_factory, context
):

    request = request_factory()

    request.exercise.evaluation_policy.assess_onsets = False

    result = align_practice_events(
        request,
        context,
    )

    assert result.status == "success"
    assert result.data.timing_samples == []
    assert result.data.timing_available is False

    assert (
        result.data.timing_unavailable_reason
        == "ONSET_NOT_SUPPORTED"
    )


def test_context_changes_do_not_change_result(
    request_factory, context
):

    result = align_practice_events(
        request_factory(),
        context,
    )

    original_bpm = result.data.actual_config.bpm

    context.actual_config.bpm = 80.0

    assert (
        result.data.actual_config.bpm
        == original_bpm
    )


def test_node_result_serialization(
    request_factory, context
):

    result = align_practice_events(
        request_factory(),
        context,
    )

    payload = result.model_dump(mode="json")

    assert set(payload) == {
        "status",
        "data",
        "diagnostics",
        "outcome",
    }

    assert payload["data"]["contact_verified"] is False

    assert (
        payload["data"]["alignment_id"]
        == "align-attempt-001"
    )


def test_deterministic_s07(
    request_factory, context
):

    request = request_factory()

    first = align_practice_events(
        request,
        context,
    )

    second = align_practice_events(
        request,
        context,
    )

    assert first == second

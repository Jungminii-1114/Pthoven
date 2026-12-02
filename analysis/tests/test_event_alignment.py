
import pytest

from pydantic import ValidationError

from pthoven_analysis.alignment import (
    align_virtual_events,
)

from pthoven_analysis.contracts import (
    VirtualInputBatch,
    VirtualInputEvent,
)

from test_quality_masking import (
    context,
    timeline,
    windows,
    make_interval,
    make_quality,
)

from pthoven_analysis.alignment import (
    mask_unobservable_targets,
)


def make_event(
    event_id="event-001",
    t_ms=5050.0,
    midi_note=64,
    withheld=False,
    **overrides,
):

    keys = {
        60: "C4",
        62: "D4",
        64: "E4",
        65: "F4",
        67: "G4",
    }

    payload = {
        "schema_version": "virtual-input.v1",
        "event_id": event_id,
        "candidate_id": f"candidate-{event_id}",

        "session_id": "session-001",
        "attempt_id": "attempt-001",
        "clock_id": "clock-001",

        "t_ms": t_ms,
        "emitted_ms": t_ms + 30.0,

        "candidate_frame_id": 42,

        "source": "camera_pose",
        "track_id": "hand-001",
        "finger": "index",

        "kind": "pose_tap_candidate",
        "contact_verified": False,

        "calibration_version": 1,
        "geometry_version": 1,
        "config_version": 1,
        "command_epoch": 1,

        "model_ref": "test-model",
        "policy_version": "test-vision.v1",

        "image_xy_normalized": [0.43, 0.72],
        "key_space_xy": [140.0, 70.0],

        "virtual_key": (
            None if withheld else keys[midi_note]
        ),

        "midi_note": (
            None if withheld else midi_note
        ),

        "input_status": (
            "withheld"
            if withheld
            else "accepted_provisional"
        ),

        "quality_flags": (
            ["KEY_BOUNDARY"] if withheld else []
        ),

        "evidence_refs": ["observation-001"],
    }

    payload.update(overrides)

    return VirtualInputEvent(**payload)


def make_batch(events):

    return VirtualInputBatch(
        session_id="session-001",
        attempt_id="attempt-001",
        clock_id="clock-001",
        source="camera_pose",
        events=events,
    )


def run_alignment(
    timeline,
    context,
    windows,
    events,
    quality=None,
):

    if quality is None:

        quality = make_quality(
            [make_interval(1000.0, 10000.0)],
            [],
        )

    targets = mask_unobservable_targets(
        timeline,
        quality,
        context,
        evaluation_windows=windows,
    )

    return align_virtual_events(
        targets,
        make_batch(events),
        quality,
        context,
        policy_version="test-alignment.v1",
    )


def test_matched(timeline, context, windows):

    result = run_alignment(
        timeline,
        context,
        windows,
        [make_event()],
    )

    assert len(result.pairs) == 1
    assert result.pairs[0].classification == "matched"


def test_wrong(timeline, context, windows):

    result = run_alignment(
        timeline,
        context,
        windows,
        [make_event(midi_note=65)],
    )

    assert result.pairs[0].classification == "wrong"


def test_missed(timeline, context, windows):

    result = run_alignment(
        timeline,
        context,
        windows,
        [],
    )

    assert result.pairs[0].classification == "missed"


def test_unknown(timeline, context, windows):

    quality = make_quality(
        [],
        [
            make_interval(
                4000.0, 6000.0, unknown=True
            )
        ],
    )

    result = run_alignment(
        timeline,
        context,
        windows,
        [],
        quality=quality,
    )

    assert result.pairs[0].classification == "unknown"


def test_extra(timeline, context, windows):

    result = run_alignment(
        timeline,
        context,
        windows,
        [
            make_event(),
            make_event(
                event_id="event-002",
                t_ms=7000.0,
                midi_note=67,
            ),
        ],
    )

    assert [
        pair.classification
        for pair in result.pairs
    ] == ["matched", "extra"]


def test_withheld_is_not_missed(
    timeline, context, windows
):

    result = run_alignment(
        timeline,
        context,
        windows,
        [make_event(withheld=True)],
    )

    assert result.pairs[0].classification == "unknown"
    assert len(result.deferred_events) == 1


def test_multiple_candidates_deferred(
    timeline, context, windows
):

    result = run_alignment(
        timeline,
        context,
        windows,
        [
            make_event(),
            make_event(
                event_id="event-002",
                t_ms=5100.0,
                midi_note=65,
            ),
        ],
    )

    assert result.pairs[0].classification == "unknown"

    assert (
        "AMBIGUOUS_ALIGNMENT"
        in result.pairs[0].reason_codes
    )

    assert len(result.deferred_events) == 2


def test_one_event_cannot_match_two_targets(
    timeline, context, windows
):

    second = timeline[0].model_copy(
        update={
            "note_id": "n002",
            "note_index": 1,
            "expected_onset_ms": 5100.0,
            "expected_offset_ms": 6100.0,
        }
    )

    timeline.append(second)

    windows[1] = windows[0].model_copy()

    result = run_alignment(
        timeline,
        context,
        windows,
        [make_event()],
    )

    assert [
        pair.classification
        for pair in result.pairs
    ] == ["unknown", "unknown"]

    assert len(result.deferred_events) == 1


def test_original_event_time_preserved(
    timeline, context, windows
):

    event = make_event(t_ms=5050.0)

    result = run_alignment(
        timeline,
        context,
        windows,
        [event],
    )

    aligned = result.pairs[0].event

    assert aligned.t_ms == 5050.0
    assert aligned.emitted_ms == 5080.0

    assert (
        result.pairs[0].target.expected_onset_ms
        == 5000.0
    )


def test_duplicate_event_rejected():

    with pytest.raises(
        ValidationError,
        match="DUPLICATE_EVENT_ID",
    ):
        make_batch([
            make_event(),
            make_event(),
        ])


def test_unfinalized_proposal_rejected():

    with pytest.raises(ValidationError):

        make_event(
            schema_version="virtual-input-proposal.v1",
            emitted_ms=None,
        )


def test_emitted_before_candidate_rejected():

    with pytest.raises(
        ValidationError,
        match="EMITTED_BEFORE_CANDIDATE",
    ):

        make_event(emitted_ms=1000.0)


def test_clock_mismatch_rejected(
    timeline, context, windows
):

    event = make_event()

    context.clock_id = "different-clock"

    with pytest.raises(
        ValueError,
        match="CLOCK_MISMATCH",
    ):

        # Use quality belonging to the context,
        # so the event clock mismatch is tested.
        quality = make_quality(
            [make_interval(1000.0, 10000.0)],
            [],
        )

        quality.clock_id = context.clock_id

        run_alignment(
            timeline,
            context,
            windows,
            [event],
            quality=quality,
        )


def test_attempt_mismatch_rejected(
    timeline, context, windows
):

    context.attempt_id = "different-attempt"

    with pytest.raises(
        ValueError,
        match="ATTEMPT_MISMATCH",
    ):

        run_alignment(
            timeline,
            context,
            windows,
            [make_event()],
        )


def test_config_mismatch_rejected(
    timeline, context, windows
):

    with pytest.raises(
        ValueError,
        match="CONFIG_MISMATCH",
    ):

        run_alignment(
            timeline,
            context,
            windows,
            [make_event(config_version=2)],
        )


def test_unknown_event_not_counted_as_extra(
    timeline, context, windows
):

    quality = make_quality(
        [make_interval(4000.0, 6000.0)],
        [
            make_interval(
                6000.0, 8000.0, unknown=True
            )
        ],
    )

    result = run_alignment(
        timeline,
        context,
        windows,
        [
            make_event(),
            make_event(
                event_id="event-002",
                t_ms=7000.0,
            ),
        ],
        quality=quality,
    )

    assert len(result.pairs) == 1
    assert len(result.deferred_events) == 1


def test_deterministic_event_order(
    timeline, context, windows
):

    events = [
        make_event(),
        make_event(
            event_id="event-002",
            t_ms=7000.0,
        ),
    ]

    first = run_alignment(
        timeline,
        context,
        windows,
        events,
    )

    second = run_alignment(
        timeline,
        context,
        windows,
        list(reversed(events)),
    )

    assert first == second

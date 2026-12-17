
import pytest

from pydantic import ValidationError

from pthoven_analysis.alignment import (
    align_practice_events,
)

from pthoven_analysis.snapshot import (
    compute_supported_metrics,
    mark_unavailable_metrics,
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


def get_alignment(request, context):

    result = align_practice_events(
        request,
        context,
    )

    assert result.status == "success"
    assert result.data is not None

    return result.data


def test_perfect_note_ratio(
    request_factory, context
):

    alignment = get_alignment(
        request_factory(),
        context,
    )

    result = compute_supported_metrics(
        alignment
    )

    assert result.metrics.matched_note_count == 4

    assert result.metrics.evaluable_note_count == 4

    assert result.metrics.matched_note_ratio == 1.0


def test_timing_mae(
    request_factory, context
):

    alignment = get_alignment(
        request_factory(),
        context,
    )

    result = compute_supported_metrics(
        alignment
    )

    assert result.metrics.timing_sample_count == 4

    assert result.metrics.timing_mae_ms == 22.5


def test_wrong_and_missed_notes(
    request_factory, context
):

    alignment = get_alignment(
        request_factory(events=[
            make_event(
                event_id="event-001",
                t_ms=5050.0,
                midi_note=64,
            ),
            make_event(
                event_id="event-002",
                t_ms=6000.0,
                midi_note=65,
            ),
        ]),
        context,
    )

    result = compute_supported_metrics(
        alignment
    )

    assert result.metrics.matched_note_count == 1

    assert result.metrics.wrong_note_count == 1

    assert result.metrics.missed_note_count == 2

    assert result.metrics.evaluable_note_count == 4

    assert result.metrics.matched_note_ratio == 0.25

    assert result.metrics.timing_sample_count == 1

    assert result.metrics.timing_mae_ms == 50.0


def test_unknown_excluded_from_ratio(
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

    alignment = get_alignment(
        request_factory(quality=quality),
        context,
    )

    result = compute_supported_metrics(
        alignment
    )

    assert result.metrics.matched_note_count == 3

    assert result.metrics.evaluable_note_count == 3

    assert result.metrics.excluded_note_count == 1

    assert result.metrics.matched_note_ratio == 1.0

    assert result.denominators.expected_note_count == 4


def test_all_unknown_ratio_is_none(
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

    alignment = get_alignment(
        request_factory(
            events=[],
            quality=quality,
        ),
        context,
    )

    result = compute_supported_metrics(
        alignment
    )

    assert result.metrics.evaluable_note_count == 0

    assert result.metrics.excluded_note_count == 4

    assert result.metrics.matched_note_ratio is None

    assert result.metrics.timing_mae_ms is None


def test_all_missed_ratio_is_zero(
    request_factory, context
):

    alignment = get_alignment(
        request_factory(events=[]),
        context,
    )

    result = compute_supported_metrics(
        alignment
    )

    assert result.metrics.evaluable_note_count == 4

    assert result.metrics.missed_note_count == 4

    assert result.metrics.matched_note_ratio == 0.0

    assert result.metrics.timing_mae_ms is None


def test_extra_note_does_not_change_denominator(
    request_factory, context
):

    request = request_factory()

    request.virtual_inputs.events.append(
        make_event(
            event_id="extra-001",
            t_ms=10000.0,
            midi_note=67,

            session_id=context.session_id,
            attempt_id=context.attempt_id,
            clock_id=context.clock_id,
        )
    )

    alignment = get_alignment(
        request,
        context,
    )

    result = compute_supported_metrics(
        alignment
    )

    assert result.metrics.extra_note_count == 1

    assert result.metrics.evaluable_note_count == 4

    assert result.metrics.matched_note_ratio == 1.0


def test_duration_metric_unavailable(
    request_factory, context
):

    alignment = get_alignment(
        request_factory(),
        context,
    )

    result = compute_supported_metrics(
        alignment
    )

    assert result.metrics.duration_mae_ms is None

    assert result.denominators.duration_sample_count == 0

    unavailable = mark_unavailable_metrics(
        result,
        alignment,
    )

    assert len(unavailable) == 1

    assert unavailable[0].metric_name == "duration_mae_ms"

    assert (
        unavailable[0].reason_code
        == "PRESS_RELEASE_NOT_DEFINED"
    )


def test_no_timing_sample_reason(
    request_factory, context
):

    alignment = get_alignment(
        request_factory(events=[]),
        context,
    )

    result = compute_supported_metrics(
        alignment
    )

    unavailable = mark_unavailable_metrics(
        result,
        alignment,
    )

    reasons = {
        item.metric_name: item.reason_code
        for item in unavailable
    }

    assert (
        reasons["timing_mae_ms"]
        == "NO_VALID_TIMING_PAIRS"
    )

    assert "matched_note_ratio" not in reasons


def test_unsupported_onset_reason(
    request_factory, context
):

    request = request_factory()

    request.exercise.evaluation_policy.assess_onsets = False

    alignment = get_alignment(
        request,
        context,
    )

    result = compute_supported_metrics(
        alignment
    )

    unavailable = mark_unavailable_metrics(
        result,
        alignment,
    )

    reasons = {
        item.metric_name: item.reason_code
        for item in unavailable
    }

    assert (
        reasons["timing_mae_ms"]
        == "ONSET_NOT_SUPPORTED"
    )


def test_no_evaluable_notes_reason(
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

    alignment = get_alignment(
        request_factory(
            events=[],
            quality=quality,
        ),
        context,
    )

    result = compute_supported_metrics(
        alignment
    )

    unavailable = mark_unavailable_metrics(
        result,
        alignment,
    )

    reasons = {
        item.metric_name: item.reason_code
        for item in unavailable
    }

    assert (
        reasons["matched_note_ratio"]
        == "NO_EVALUABLE_NOTES"
    )


def test_inconsistent_timing_evidence_rejected(
    request_factory, context
):

    alignment = get_alignment(
        request_factory(),
        context,
    )

    alignment.timing_samples[0].absolute_error_ms = 1.0

    with pytest.raises(
        ValueError,
        match="TIMING_ERROR_MISMATCH",
    ):
        compute_supported_metrics(alignment)


def test_inconsistent_alignment_count_rejected(
    request_factory, context
):

    alignment = get_alignment(
        request_factory(),
        context,
    )

    alignment.matched = 100

    with pytest.raises(ValidationError):

        compute_supported_metrics(alignment)


def test_inconsistent_metric_value_rejected(
    request_factory, context
):

    alignment = get_alignment(
        request_factory(),
        context,
    )

    result = compute_supported_metrics(
        alignment
    )

    result.metrics.timing_mae_ms = 1.0

    with pytest.raises(
        ValueError,
        match="METRIC_EVIDENCE_MISMATCH",
    ):

        mark_unavailable_metrics(
            result,
            alignment,
        )


def test_evidence_reference_preserved(
    request_factory, context
):

    alignment = get_alignment(
        request_factory(),
        context,
    )

    result = compute_supported_metrics(
        alignment
    )

    unavailable = mark_unavailable_metrics(
        result,
        alignment,
    )

    assert result.alignment_ref == alignment.alignment_id

    assert result.input_source == alignment.input_source

    assert (
        alignment.alignment_id
        in unavailable[0].evidence_refs
    )

    assert (
        alignment.quality_ref
        in unavailable[0].evidence_refs
    )


def test_deterministic_metrics(
    request_factory, context
):

    alignment = get_alignment(
        request_factory(),
        context,
    )

    first = compute_supported_metrics(
        alignment
    )

    second = compute_supported_metrics(
        alignment
    )

    assert first == second


def test_original_alignment_not_modified(
    request_factory, context
):

    alignment = get_alignment(
        request_factory(),
        context,
    )

    original = alignment.model_dump()

    result = compute_supported_metrics(
        alignment
    )

    mark_unavailable_metrics(
        result,
        alignment,
    )

    assert alignment.model_dump() == original

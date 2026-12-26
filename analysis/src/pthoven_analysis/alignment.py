"""S-07: deterministic practice event alignment."""

from __future__ import annotations

import math

from .contracts import (
    AlignmentPair,
    AlignmentRequest,
    AlignmentResult,
    AttemptContext,
    Diagnostic,
    EvaluationWindow,
    EventAlignment,
    ExerciseExcerpt,
    ExpectedTimelineNote,
    NodeResult,
    QualityAssessment,
    QualityInterval,
    TargetEvaluability,
    TimingExtraction,
    TimingPolicy,
    TimingSample,
    VirtualInputBatch,
    VirtualInputEvent,
)

def build_expected_timeline(
    exercise: ExerciseExcerpt,
    context: AttemptContext,
    *,
    time_origin_ms: float,
    origin_quarter: float,
) -> list[ExpectedTimelineNote]:
    """
    Convert score positions into expected browser-clock times.

    Only confirmed practice configuration is used.
    Original score positions and note identities are preserved.
    """

    if exercise.exercise_ref != context.exercise_ref:
        raise ValueError("EXERCISE_MISMATCH")

    if (
        isinstance(time_origin_ms, bool)
        or not isinstance(time_origin_ms, (int, float))
        or not math.isfinite(time_origin_ms)
        or time_origin_ms < context.start_ms
        or time_origin_ms >= context.end_ms
    ):
        raise ValueError("INVALID_TIME_ORIGIN")

    if (
        isinstance(origin_quarter, bool)
        or not isinstance(origin_quarter, (int, float))
        or not math.isfinite(origin_quarter)
        or origin_quarter < 0
    ):
        raise ValueError("INVALID_SCORE_ORIGIN")

    config = context.actual_config

    selected_notes = [
        note
        for note in exercise.notes
        if config.contains(note.note_index)
    ]

    expected_indices = list(
        range(config.start_index, config.end_index + 1)
    )

    actual_indices = [
        note.note_index for note in selected_notes
    ]

    if actual_indices != expected_indices:
        raise ValueError("INVALID_EXERCISE_RANGE")

    quarter_ms = 60000.0 / config.bpm
    timeline = []

    for note in selected_notes:

        relative_quarter = (
            note.onset_quarter - origin_quarter
        )

        if relative_quarter < 0:
            raise ValueError("NOTE_BEFORE_SCORE_ORIGIN")

        onset_ms = (
            time_origin_ms
            + relative_quarter * quarter_ms
        )

        offset_ms = (
            onset_ms
            + note.duration_quarter * quarter_ms
        )

        timeline.append(
            ExpectedTimelineNote(
                note_id=note.note_id,
                note_index=note.note_index,
                midi_note=note.midi_note,
                virtual_key=note.virtual_key,
                source_measure_id=note.source_measure_id,
                expected_onset_ms=onset_ms,
                expected_offset_ms=offset_ms,
            )
        )

    return timeline

# --------------------------------------------------
# Observation quality masking
# --------------------------------------------------

def _validate_quality_context(
    quality: QualityAssessment,
    context: AttemptContext,
) -> None:

    checks = {
        "session_id": "SESSION_MISMATCH",
        "clock_id": "CLOCK_MISMATCH",
        "command_epoch": "EPOCH_MISMATCH",
        "calibration_version": "CALIBRATION_MISMATCH",
        "geometry_version": "GEOMETRY_MISMATCH",
    }

    for field, error_code in checks.items():
        if getattr(quality, field) != getattr(context, field):
            raise ValueError(error_code)

    if (
        quality.config_version
        != context.actual_config.config_version
    ):
        raise ValueError("CONFIG_MISMATCH")

    # Validate attempt identity when explicitly provided.
    if (
        quality.attempt_id is not None
        and quality.attempt_id != context.attempt_id
    ):
        raise ValueError("QUALITY_ATTEMPT_MISMATCH")

    # Validate session-level observation scope.
    if quality.scope.kind == "session":

        if (
            quality.scope.target_id is not None
            and quality.scope.target_id != context.session_id
        ):
            raise ValueError("QUALITY_SCOPE_SESSION_MISMATCH")

    for interval in (
        quality.usable_intervals
        + quality.unknown_intervals
    ):

        if interval.scope.kind == "session":

            if (
                interval.scope.target_id is not None
                and interval.scope.target_id
                != context.session_id
            ):
                raise ValueError(
                    "QUALITY_INTERVAL_SESSION_MISMATCH"
                )

    # Attempt-scoped quality summaries must describe
    # the corresponding attempt time range.
    attempt_scoped = (
        quality.denominators.duration_scope == "attempt"
        or quality.denominators.count_scope == "attempt"
    )

    if attempt_scoped:

        if quality.attempt_id is None:
            raise ValueError("QUALITY_ATTEMPT_REQUIRED")

        if quality.window is None:
            raise ValueError("QUALITY_WINDOW_REQUIRED")

        if (
            quality.window.start_ms != context.start_ms
            or quality.window.end_ms != context.end_ms
        ):
            raise ValueError("QUALITY_WINDOW_MISMATCH")


def _overlaps(
    interval: QualityInterval,
    window: EvaluationWindow,
) -> bool:

    interval_end = (
        interval.end_ms
        if interval.end_ms is not None
        else math.inf
    )

    return (
        interval.start_ms < window.end_ms
        and window.start_ms < interval_end
    )


def _fully_covered(
    window: EvaluationWindow,
    intervals: list[QualityInterval],
) -> bool:
    """
    Check whether the union of usable intervals
    covers the complete evaluation window.
    """

    cursor = window.start_ms

    ordered = sorted(
        intervals,
        key=lambda interval: interval.start_ms,
    )

    for interval in ordered:

        if interval.end_ms is None:
            raise ValueError("UNBOUNDED_USABLE_INTERVAL")

        if interval.end_ms <= cursor:
            continue

        if interval.start_ms > cursor:
            return False

        cursor = max(cursor, interval.end_ms)

        if cursor >= window.end_ms:
            return True

    return False


def mask_unobservable_targets(
    timeline: list[ExpectedTimelineNote],
    quality: QualityAssessment,
    context: AttemptContext,
    *,
    evaluation_windows: dict[int, EvaluationWindow],
) -> list[TargetEvaluability]:
    """
    Determine target evaluability without modifying
    the original expected timeline.

    P0 conservative policy:
    - Require complete session-level usable coverage.
    - Exclude windows overlapping unknown intervals.
    - Never assume unrecorded time is observable.
    """

    _validate_quality_context(quality, context)

    expected_indices = {
        target.note_index for target in timeline
    }

    if set(evaluation_windows) != expected_indices:
        raise ValueError("EVALUATION_WINDOW_MISMATCH")

    results = []

    for target in timeline:

        window = evaluation_windows[target.note_index]

        if not window.contains(target.expected_onset_ms):
            raise ValueError("EXPECTED_ONSET_OUTSIDE_WINDOW")

        reasons = set()
        evidence_refs = {quality.quality_id}

        if (
            window.start_ms < context.start_ms
            or window.end_ms > context.end_ms
        ):
            reasons.add("OUTSIDE_ATTEMPT")

        if quality.scope.kind != "session":
            reasons.add("UNSUPPORTED_QUALITY_SCOPE")

        for interval in quality.unknown_intervals:

            if _overlaps(interval, window):
                reasons.add("UNKNOWN_INTERVAL")
                reasons.update(interval.reasons)
                evidence_refs.update(
                    interval.evidence_refs
                )

        usable = [
            interval
            for interval in quality.usable_intervals
            if interval.scope.kind == "session"
            and _overlaps(interval, window)
        ]

        for interval in usable:
            evidence_refs.update(
                interval.evidence_refs
            )

        if not _fully_covered(window, usable):
            reasons.add("INSUFFICIENT_OBSERVATION_COVERAGE")

        results.append(
            TargetEvaluability(
                target=target,
                evaluation_window=window,
                evaluable=not reasons,
                reason_codes=sorted(reasons),
                evidence_refs=sorted(evidence_refs),
                quality_ref=quality.quality_id,
            )
        )

    return results


# --------------------------------------------------
# Virtual event alignment
# --------------------------------------------------

def _validate_input_context(
    batch: VirtualInputBatch,
    context: AttemptContext,
) -> None:

    checks = {
        "session_id": "SESSION_MISMATCH",
        "attempt_id": "ATTEMPT_MISMATCH",
        "clock_id": "CLOCK_MISMATCH",
    }

    for field, error in checks.items():
        if getattr(batch, field) != getattr(context, field):
            raise ValueError(error)

    if batch.source != context.input_source:
        raise ValueError("INPUT_SOURCE_MISMATCH")

    for event in batch.events:

        if not (
            context.start_ms
            <= event.t_ms
            < context.end_ms
        ):
            raise ValueError("EVENT_OUTSIDE_ATTEMPT")

        version_checks = {
            "command_epoch": "EPOCH_MISMATCH",
            "calibration_version": "CALIBRATION_MISMATCH",
            "geometry_version": "GEOMETRY_MISMATCH",
        }

        for field, error in version_checks.items():
            if getattr(event, field) != getattr(context, field):
                raise ValueError(error)

        if (
            event.config_version
            != context.actual_config.config_version
        ):
            raise ValueError("CONFIG_MISMATCH")


def _event_evidence(
    event: VirtualInputEvent,
) -> set[str]:

    return {
        event.event_id,
        event.candidate_id,
        *event.evidence_refs,
    }


def _event_is_observable(
    event: VirtualInputEvent,
    quality: QualityAssessment,
) -> bool:

    if quality.scope.kind != "session":
        return False

    if any(
        interval.contains(event.t_ms)
        for interval in quality.unknown_intervals
    ):
        return False

    return any(
        interval.scope.kind == "session"
        and interval.contains(event.t_ms)
        for interval in quality.usable_intervals
    )


def align_virtual_events(
    targets: list[TargetEvaluability],
    batch: VirtualInputBatch,
    quality: QualityAssessment,
    context: AttemptContext,
    *,
    policy_version: str,
) -> EventAlignment:
    """
    Conservative one-to-one event alignment.

    Provisional policy:
    - Use original candidate t_ms.
    - Do not estimate or subtract timing offsets.
    - Defer ambiguous matches.
    - Never align withheld events as played notes.
    """

    _validate_input_context(batch, context)
    _validate_quality_context(quality, context)

    targets = sorted(
        targets,
        key=lambda item: item.target.note_index,
    )

    indices = [
        item.target.note_index
        for item in targets
    ]

    if len(indices) != len(set(indices)):
        raise ValueError("DUPLICATE_TARGET_INDEX")

    if any(
        item.quality_ref != quality.quality_id
        for item in targets
    ):
        raise ValueError("QUALITY_REFERENCE_MISMATCH")

    events = sorted(
        batch.events,
        key=lambda event: (
            event.t_ms,
            event.event_id,
        ),
    )

    accepted = [
        event for event in events
        if event.input_status == "accepted_provisional"
    ]

    withheld = [
        event for event in events
        if event.input_status == "withheld"
    ]

    # Build candidate relationships using time only.
    candidates = {}

    event_targets = {
        event.event_id: []
        for event in accepted
    }

    for item in targets:

        index = item.target.note_index

        matches = [
            event
            for event in accepted
            if item.evaluation_window.contains(event.t_ms)
        ]

        # Opt-in for two-pad exercises only. Both pads can fire on a single
        # frame. Keep repeated candidates on one pad ambiguous. Never move
        # timestamps or turn an unseen target into a correct note.
        if policy_version == "paired-keys-window250.v1" and (
            len({event.virtual_key for event in matches}) > 1
            or any(other.target.note_index != index
                   and other.target.expected_onset_ms == item.target.expected_onset_ms
                   for other in targets)
        ):
            matches = [event for event in matches if event.virtual_key == item.target.virtual_key]

        candidates[index] = matches

        for event in matches:
            event_targets[event.event_id].append(index)

    pairs = []
    consumed = set()

    deferred = {
        event.event_id
        for event in withheld
    }

    all_evidence = {quality.quality_id}

    # Classify each expected target.
    for item in targets:

        target = item.target
        matches = candidates[target.note_index]

        reasons = set(item.reason_codes)
        evidence = set(item.evidence_refs)

        blocked = [
            event
            for event in withheld
            if item.evaluation_window.contains(event.t_ms)
        ]

        for event in matches + blocked:
            evidence.update(_event_evidence(event))

        selected = None

        ambiguous = (
            len(matches) > 1
            or any(
                len(event_targets[event.event_id]) > 1
                for event in matches
            )
        )

        if not item.evaluable:

            classification = "unknown"

            reasons.add("TARGET_NOT_EVALUABLE")

            deferred.update(
                event.event_id
                for event in matches
            )

        elif ambiguous:

            classification = "unknown"

            reasons.add("AMBIGUOUS_ALIGNMENT")

            deferred.update(
                event.event_id
                for event in matches
            )

        elif blocked:

            classification = "unknown"

            reasons.add("WITHHELD_INPUT_IN_WINDOW")

            deferred.update(
                event.event_id
                for event in matches
            )

        elif len(matches) == 1:

            event = matches[0]

            if not _event_is_observable(event, quality):

                classification = "unknown"

                reasons.add("EVENT_NOT_OBSERVABLE")
                deferred.add(event.event_id)

            else:

                selected = event
                consumed.add(event.event_id)

                if event.midi_note == target.midi_note:
                    classification = "matched"
                else:
                    classification = "wrong"

        else:

            classification = "missed"

            reasons.add("NO_ACCEPTED_INPUT")

        all_evidence.update(evidence)

        pairs.append(
            AlignmentPair(
                target=target,
                event=selected,
                classification=classification,
                reason_codes=sorted(reasons),
                evidence_refs=sorted(evidence),
            )
        )

    # Classify events that have no expected target.
    for event in accepted:

        if event.event_id in consumed:
            continue

        if event.event_id in deferred:
            continue

        if event_targets[event.event_id]:

            deferred.add(event.event_id)
            continue

        if not _event_is_observable(event, quality):

            deferred.add(event.event_id)
            continue

        evidence = _event_evidence(event)
        evidence.add(quality.quality_id)

        all_evidence.update(evidence)

        pairs.append(
            AlignmentPair(
                target=None,
                event=event,
                classification="extra",
                reason_codes=["NO_EXPECTED_TARGET"],
                evidence_refs=sorted(evidence),
            )
        )

    deferred_events = [
        event
        for event in events
        if event.event_id in deferred
    ]

    for event in deferred_events:
        all_evidence.update(_event_evidence(event))

    return EventAlignment(
        policy_version=policy_version,
        pairs=pairs,
        deferred_events=deferred_events,
        evidence_refs=sorted(all_evidence),
    )


# --------------------------------------------------
# Valid timing sample extraction
# --------------------------------------------------

def extract_valid_timing_pairs(
    alignment: EventAlignment,
    exercise: ExerciseExcerpt,
    context: AttemptContext,
    *,
    timing_policy: TimingPolicy,
) -> TimingExtraction:
    """
    Extract valid onset timing samples.

    P0 policy:
    - Use matched virtual input events only.
    - Preserve original observed candidate time.
    - Do not estimate or subtract an offset.
    """

    if not exercise.evaluation_policy.assess_onsets:

        return TimingExtraction(
            policy=timing_policy,
            samples=[],
            available=False,
            unavailable_reason="ONSET_NOT_SUPPORTED",
        )

    samples = []

    for pair in alignment.pairs:

        if pair.classification != "matched":
            continue

        if pair.target is None or pair.event is None:
            raise ValueError("INVALID_MATCHED_PAIR")

        target = pair.target
        event = pair.event

        if event.clock_id != context.clock_id:
            raise ValueError("CLOCK_MISMATCH")

        if event.source != context.input_source:
            raise ValueError("INPUT_SOURCE_MISMATCH")

        if event.input_status != "accepted_provisional":
            raise ValueError("INVALID_TIMING_INPUT_STATUS")

        if event.midi_note != target.midi_note:
            raise ValueError("INVALID_MATCHED_NOTE")

        expected = target.expected_onset_ms
        observed = event.t_ms

        signed_error = (
            observed
            - expected
            - timing_policy.offset_ms
        )

        samples.append(
            TimingSample(
                note_id=target.note_id,
                note_index=target.note_index,
                event_id=event.event_id,

                clock_id=context.clock_id,
                input_source=context.input_source,

                expected_onset_ms=expected,
                observed_onset_ms=observed,
                emitted_ms=event.emitted_ms,

                signed_error_ms=signed_error,
                absolute_error_ms=abs(signed_error),

                evidence_refs=sorted(
                    set(pair.evidence_refs)
                    | _event_evidence(event)
                ),
            )
        )

    return TimingExtraction(
        policy=timing_policy,
        samples=samples,
        available=bool(samples),
        unavailable_reason=(
            None if samples else "NO_VALID_TIMING_PAIRS"
        ),
    )


# --------------------------------------------------
# S-07 entry point
# --------------------------------------------------

def align_practice_events(
    request: AlignmentRequest,
    context: AttemptContext,
) -> NodeResult[AlignmentResult]:
    """
    S-07 entry point.

    Execute the deterministic alignment pipeline
    and return the common NodeResult contract.

    This function does not invoke S-08 or persist data.
    """

    steps = (
        "build_expected_timeline",
        "mask_unobservable_targets",
        "align_virtual_events",
        "extract_valid_timing_pairs",
    )

    diagnostics = {
        step: Diagnostic(
            status="skipped",
            reason="NOT_EXECUTED",
        )
        for step in steps
    }

    current_step = steps[0]

    try:

        # Step 1: Expected timeline

        timeline = build_expected_timeline(
            request.exercise,
            context,
            time_origin_ms=request.time_origin_ms,
            origin_quarter=request.origin_quarter,
        )

        diagnostics[current_step] = Diagnostic(
            status="success",
            count=len(timeline),
        )

        # Step 2: Observation quality masking

        current_step = steps[1]

        targets = mask_unobservable_targets(
            timeline,
            request.quality,
            context,
            evaluation_windows=request.evaluation_windows,
        )

        diagnostics[current_step] = Diagnostic(
            status="success",
            count=sum(
                target.evaluable
                for target in targets
            ),
        )

        # Step 3: Virtual event alignment

        current_step = steps[2]

        alignment = align_virtual_events(
            targets,
            request.virtual_inputs,
            request.quality,
            context,
            policy_version=(
                request.alignment_policy_version
            ),
        )

        diagnostics[current_step] = Diagnostic(
            status="success",
            count=len(alignment.pairs),
        )

        # Step 4: Timing sample extraction

        current_step = steps[3]

        timing = extract_valid_timing_pairs(
            alignment,
            request.exercise,
            context,
            timing_policy=request.timing_policy,
        )

        diagnostics[current_step] = Diagnostic(
            status="success",
            count=len(timing.samples),
            reason=timing.unavailable_reason,
        )

        # Build final domain result

        current_step = "finalize_alignment_result"

        counts = {
            label: sum(
                pair.classification == label
                for pair in alignment.pairs
            )
            for label in (
                "matched",
                "wrong",
                "extra",
                "missed",
                "unknown",
            )
        }

        evaluable_count = (
            counts["matched"]
            + counts["wrong"]
            + counts["missed"]
        )

        excluded_count = counts["unknown"]

        result = AlignmentResult(
            alignment_id=request.alignment_id,

            session_id=context.session_id,
            attempt_id=context.attempt_id,
            exercise_ref=context.exercise_ref,
            clock_id=context.clock_id,
            input_source=context.input_source,
            evidence_type=context.evidence_type,
            actual_config=context.actual_config,

            calibration_version=context.calibration_version,
            geometry_version=context.geometry_version,
            command_epoch=context.command_epoch,

            alignment_policy_version=(
                request.alignment_policy_version
            ),

            timing_policy=request.timing_policy,
            quality_ref=request.quality.quality_id,

            pairs=alignment.pairs,

            matched=counts["matched"],
            wrong=counts["wrong"],
            extra=counts["extra"],
            missed=counts["missed"],
            unknown=counts["unknown"],

            evaluable_count=evaluable_count,
            excluded_count=excluded_count,

            timing_samples=timing.samples,
            timing_available=timing.available,

            timing_unavailable_reason=(
                timing.unavailable_reason
            ),

            deferred_events=alignment.deferred_events,

            contact_verified=False,

            evidence_refs=alignment.evidence_refs,
        ).model_copy(deep=True)

        if evaluable_count == 0:
            outcome = "insufficient_alignment"

        elif excluded_count > 0:
            outcome = "partially_evaluable"

        else:
            outcome = "aligned"

        return NodeResult[AlignmentResult](
            status="success",
            data=result,
            diagnostics=diagnostics,
            outcome=outcome,
        )

    except ValueError as exc:

        message = str(exc)

        error_code = (
            message
            if message.isupper()
            and len(message) <= 100
            else "ALIGNMENT_VALIDATION_FAILED"
        )

        diagnostics[current_step] = Diagnostic(
            status="failed",
            error_code=error_code,
            reason="Alignment input or result validation failed.",
            retryable=False,
        )

        outcome = (
            "clock_mismatch"
            if error_code == "CLOCK_MISMATCH"
            else None
        )

        return NodeResult[AlignmentResult](
            status="error",
            data=None,
            diagnostics=diagnostics,
            outcome=outcome,
        )

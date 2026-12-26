"""Independent evaluation of a completed B-03 attempt, without rematching."""
from .alignment import (
    _fully_covered, _overlaps, align_practice_events, mask_unobservable_targets,
)
from .b03 import B03Request, B03Result
from .contracts import AttemptContext
from .hand_contracts import HandEvaluationResult, HandInputs, HandNote
from .hand_metrics import compute_hand_metrics
from .storage import PracticeRecord


def _validate_inputs(inputs, alignment, batch):
    for key in ("session_id", "attempt_id", "clock_id", "exercise_ref",
                "command_epoch", "calibration_version", "geometry_version"):
        if getattr(inputs, key) != getattr(alignment, key):
            raise ValueError(f"HAND_CONTEXT_MISMATCH: {key}")
    if (inputs.alignment_ref != alignment.alignment_id
            or inputs.session_quality_ref != alignment.quality_ref
            or inputs.config_version != alignment.actual_config.config_version):
        raise ValueError("HAND_REFERENCE_MISMATCH")
    targets = [p.target.note_id for p in alignment.pairs if p.target]
    if len(set(targets)) != len(targets):
        raise ValueError("DUPLICATE_TARGET_ID")
    if not {a.note_id for a in inputs.assignments}.issubset(targets):
        raise ValueError("UNKNOWN_HAND_TARGET")
    tracks = {event.event_id: event.track_id for event in batch.events}
    for obs in inputs.observations:
        if tracks.get(obs.event_id) != obs.track_id:
            raise ValueError("HAND_EVENT_MISMATCH")


def _observable(hand, quality, mask, reasons):
    window = mask.evaluation_window
    if hand is None:
        reasons.add("EXPECTED_HAND_UNAVAILABLE")
        return None
    if quality is None:
        reasons.add("HAND_QUALITY_UNAVAILABLE")
        return None
    if not mask.evaluable:
        reasons.update(mask.reason_codes)
    gaps = [gap for gap in quality.unknown_intervals if _overlaps(gap, window)]
    for gap in gaps:
        reasons.update(gap.reasons)
    covered = _fully_covered(window, quality.usable_intervals)
    if gaps or not covered:
        reasons.add("HAND_NOT_OBSERVABLE")
    return mask.evaluable and covered and not gaps


def _evaluate_note(pair, mask, hand, obs, qualities, timing):
    quality = qualities.get(hand)
    reasons = set()
    refs = set(pair.evidence_refs) | set(mask.evidence_refs)
    if quality:
        refs.update(quality.evidence_refs)
    if obs:
        refs.update(obs.evidence_refs)
    actual = obs.observed_hand if obs else None
    observable = _observable(hand, quality, mask, reasons)
    # An event labelled with the other hand needs valid identity evidence
    # at the event instant. Keep the raw label in inputs for auditing.
    if actual and actual != hand:
        other = qualities.get(actual)
        if other:
            refs.update(other.evidence_refs)
        if (not other
                or any(g.contains(pair.event.t_ms) for g in other.unknown_intervals)
                or not any(w.contains(pair.event.t_ms) for w in other.usable_intervals)):
            actual = None
            reasons.add("OBSERVED_HAND_QUALITY_UNAVAILABLE")
    if pair.classification == "unknown":
        reasons.update(pair.reason_codes)
        reasons.add("ALIGNMENT_UNKNOWN")
    pitch = pair.classification if observable and pair.classification != "unknown" else None
    compliance = "unmeasured"
    strict = None
    error = None
    if pitch == "missed":
        compliance = "not_applicable"
        strict = False
    elif pitch in ("matched", "wrong"):
        if actual is None:
            reasons.add("OBSERVED_HAND_UNAVAILABLE")
            if obs:
                reasons.update(obs.reasons)
        else:
            compliance = "correct" if actual == hand else "wrong_hand"
            if actual != hand:
                reasons.add("WRONG_HAND")
        # A known pitch error alone disproves the conjunction.
        if pitch == "wrong":
            strict = False
        else:
            strict = actual == hand if actual is not None else None
            error = timing.get(pair.target.note_id)
            if error is None:
                reasons.add("TIMING_UNAVAILABLE")
    return HandNote(
        note_id=pair.target.note_id,
        event_id=pair.event.event_id if pair.event else None,
        expected_hand=hand, observed_hand=actual,
        window=mask.evaluation_window, original_classification=pair.classification,
        observable=observable, pitch=pitch, compliance=compliance,
        strict_success=strict, signed_error_ms=error,
        reasons=sorted(reasons), evidence_refs=sorted(refs),
    )


def run_hand_evaluation(
    request: B03Request, context: AttemptContext, result: B03Result, inputs: HandInputs,
) -> HandEvaluationResult:
    """Reject stale sidecars and use only the original validated S-07 decisions."""
    inputs = HandInputs.model_validate(inputs.model_dump())
    source = request.alignment_request
    record = PracticeRecord(
        schema_version="practice-record.v1", alignment=result.alignment,
        snapshot=result.snapshot, quality=source.quality,
    )
    alignment = record.alignment
    replay = align_practice_events(source, context)
    if (result.snapshot.snapshot_id != request.snapshot_id
            or replay.status != "success" or replay.data != alignment):
        raise ValueError("HAND_ALIGNMENT_MISMATCH")
    _validate_inputs(inputs, alignment, source.virtual_inputs)
    targets = [pair for pair in alignment.pairs if pair.target is not None]
    masks = mask_unobservable_targets(
        [pair.target for pair in targets], source.quality, context,
        evaluation_windows=source.evaluation_windows,
    )
    assignments = {a.note_id: a.expected_hand for a in inputs.assignments}
    observations = {o.event_id: o for o in inputs.observations}
    timing = {s.note_id: s.signed_error_ms for s in alignment.timing_samples}
    notes = []
    for pair, mask in zip(targets, masks, strict=True):
        hand = assignments.get(pair.target.note_id)
        obs = observations.get(pair.event.event_id) if pair.event else None
        notes.append(_evaluate_note(pair, mask, hand, obs, inputs.quality, timing))
    return HandEvaluationResult(
        schema_version="hand-evaluation.v1", formula_version="hand-metrics.v1",
        snapshot_ref=result.snapshot.snapshot_id, evidence_type=alignment.evidence_type,
        contact_verified=False, inputs=inputs, notes=notes,
        unassigned_note_count=sum(n.expected_hand is None for n in notes),
        left=compute_hand_metrics(notes, "left"),
        right=compute_hand_metrics(notes, "right"),
    )

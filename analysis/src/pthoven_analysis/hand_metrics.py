"""Aggregate only evidence retained for the assigned part."""
from math import fsum

from .hand_contracts import Hand, HandMetrics, HandNote


def ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def _exclusions(part):
    """For each denominator list omitted note IDs and the reason for omission."""
    quality, pitch, timing, identity, compliance, strict = {}, {}, {}, {}, {}, {}
    for note in part:
        key = note.note_id
        if note.observable is None:
            quality[key] = note.reasons
        if note.pitch is None:
            for group in (pitch, timing, identity, compliance, strict):
                group[key] = note.reasons
            continue
        if note.pitch == "missed":
            identity[key] = compliance[key] = ["NO_INPUT"]
        elif note.observed_hand is None:
            compliance[key] = note.reasons
        if note.strict_success is None:
            strict[key] = note.reasons
        if note.pitch != "matched":
            timing[key] = ["PITCH_NOT_MATCHED"]
        elif note.signed_error_ms is None:
            timing[key] = ["TIMING_UNAVAILABLE"]
    return {
        "pitch_accuracy_ratio": pitch,
        "wrong_note_count": pitch,
        "missed_note_count": pitch,
        "timing_mae_ms": timing,
        "timing_bias_ms": timing,
        "hand_compliance_ratio": compliance,
        "hand_identification_coverage_ratio": identity,
        "strict_hand_accuracy_ratio": strict,
        "observation_coverage_ratio": quality,
        "evaluation_coverage_ratio": quality,
    }


def compute_hand_metrics(notes: list[HandNote], hand: Hand) -> HandMetrics:
    part = [note for note in notes if note.expected_hand == hand]
    n = len(part)
    observed = [note.observable for note in part if note.observable is not None]
    pitches = [note.pitch for note in part if note.pitch is not None]
    e = len(pitches)
    matched = pitches.count("matched")
    inputs = matched + pitches.count("wrong")
    correct = sum(note.compliance == "correct" for note in part)
    wrong = sum(note.compliance == "wrong_hand" for note in part)
    identified = correct + wrong
    strict = [note.strict_success for note in part if note.strict_success is not None]
    errors = [note.signed_error_ms for note in part if note.signed_error_ms is not None]
    reasons = {reason for note in part for reason in note.reasons}
    for count, reason in (
        (n, "NO_EXPECTED_HAND_NOTES"),
        (e, "NO_EVALUABLE_HAND_NOTES"),
        (len(errors), "NO_VALID_TIMING_SAMPLES"),
        (inputs, "NO_ALIGNED_INPUTS"),
        (identified, "NO_IDENTIFIED_HANDS"),
        (len(strict), "NO_STRICT_SAMPLES"),
    ):
        if not count:
            reasons.add(reason)

    return HandMetrics(
        expected_note_count=n,
        observable_note_count=sum(observed) if observed else None,
        evaluable_note_count=e,
        excluded_note_count=n - e,
        matched_note_count=matched if e else None,
        wrong_note_count=pitches.count("wrong") if e else None,
        missed_note_count=pitches.count("missed") if e else None,
        pitch_accuracy_ratio=ratio(matched, e),
        timing_sample_count=len(errors),
        timing_mae_ms=ratio(fsum(map(abs, errors)), len(errors)),
        timing_bias_ms=ratio(fsum(errors), len(errors)),
        input_count=inputs,
        identified_count=identified,
        correct_hand_count=correct if identified else None,
        wrong_hand_count=wrong if identified else None,
        hand_compliance_ratio=ratio(correct, identified),
        hand_identification_coverage_ratio=ratio(identified, inputs),
        strict_sample_count=len(strict),
        strict_success_count=sum(strict) if strict else None,
        strict_hand_accuracy_ratio=ratio(sum(strict), len(strict)),
        observation_coverage_ratio=ratio(sum(observed), len(observed)),
        evaluation_coverage_ratio=ratio(e, len(observed)),
        denominators={
            "pitch_accuracy_ratio": e,
            "wrong_note_count": e,
            "missed_note_count": e,
            "timing_mae_ms": len(errors),
            "timing_bias_ms": len(errors),
            "hand_compliance_ratio": identified,
            "hand_identification_coverage_ratio": inputs,
            "strict_hand_accuracy_ratio": len(strict),
            "observation_coverage_ratio": len(observed),
            "evaluation_coverage_ratio": len(observed),
        },
        exclusions=_exclusions(part),
        reasons=sorted(reasons),
    )

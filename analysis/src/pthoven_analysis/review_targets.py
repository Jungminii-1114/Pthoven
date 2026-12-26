"""Absolute targets use the declared inclusive score range, never the S-16 intersection."""
import math

from .comparison import CommonNoteRange, _validate_alignment_evidence
from .contracts import AlignmentResult, Counter, FrozenContract, Milliseconds, PracticeSnapshot


class TargetSamples(FrozenContract):
    target_range: CommonNoteRange
    matched: Counter
    evaluable: Counter
    unknown: Counter
    timing_samples: Counter
    timing_mae_ms: Milliseconds | None


def target_samples(after: PracticeSnapshot, target: CommonNoteRange,
                   alignment: AlignmentResult | None) -> TargetSamples | None:
    config = after.actual_config
    if not (config.start_index <= target.start_index <= target.end_index <= config.end_index):
        return None
    if alignment is None:
        # Standalone S-17 callers can use a complete, exactly matching snapshot.
        metrics = after.metrics
        if (target.start_index != config.start_index or target.end_index != config.end_index
                or metrics.evaluable_note_count + metrics.unknown_note_count != target.note_count):
            return None
        return TargetSamples(target_range=target, matched=metrics.matched_note_count,
                             evaluable=metrics.evaluable_note_count, unknown=metrics.unknown_note_count,
                             timing_samples=metrics.timing_sample_count, timing_mae_ms=metrics.timing_mae_ms)

    alignment = _validate_alignment_evidence(after, alignment)
    pairs = [p for p in alignment.pairs if p.target is not None
             and target.start_index <= p.target.note_index <= target.end_index]
    indices = {p.target.note_index for p in pairs}
    if len(pairs) != target.note_count or len(indices) != target.note_count:
        return None
    matched = {p.target.note_index: p for p in pairs if p.classification == "matched"}
    unknown = sum(p.classification == "unknown" for p in pairs)
    samples = [s for s in alignment.timing_samples if s.note_index in indices]
    if len({s.note_index for s in samples}) != len(samples):
        raise ValueError("DUPLICATE_TARGET_TIMING_SAMPLE")
    for sample in samples:
        pair = matched.get(sample.note_index)
        if (pair is None or pair.target.note_id != sample.note_id
                or pair.event.event_id != sample.event_id or sample.clock_id != after.clock_id):
            raise ValueError("UNLINKED_TARGET_TIMING_SAMPLE")
    return TargetSamples(target_range=target, matched=len(matched),
                         evaluable=len(pairs) - unknown, unknown=unknown,
                         timing_samples=len(samples),
                         timing_mae_ms=(math.fsum(s.absolute_error_ms for s in samples)
                                        / len(samples) if samples else None))

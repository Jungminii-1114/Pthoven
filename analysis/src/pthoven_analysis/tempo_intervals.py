"""Build edges before filtering so no excluded note can be bridged."""
from dataclasses import dataclass
from itertools import groupby, pairwise

from .alignment import _fully_covered, _overlaps
from .contracts import AlignmentRequest, AlignmentResult, EvaluationWindow
from .tempo_contracts import TempoInterval


@dataclass
class _Group:
    quarter: float
    ids: list[str]
    expected: float
    event_id: str | None
    observed: float | None
    reasons: set[str]
    refs: set[str]


def _groups(source, alignment):
    positions = {n.note_id: n.onset_quarter for n in source.exercise.notes}
    samples = {s.note_id: s for s in alignment.timing_samples}
    pairs = sorted((p for p in alignment.pairs if p.target),
                   key=lambda p: p.target.note_index)
    for quarter, members in groupby(pairs, key=lambda p: positions[p.target.note_id]):
        group = list(members)
        ids = [p.target.note_id for p in group]
        refs = {ref for p in group for ref in p.evidence_refs}
        reasons = set()
        if len(group) > 1:
            reasons.add("UNSUPPORTED_ONSET_GROUP")
        for p in group:
            if p.classification == "unknown":
                reasons.update(p.reason_codes)
                reasons.add("AMBIGUOUS_ENDPOINT" if "AMBIGUOUS_ALIGNMENT" in p.reason_codes
                            else "UNOBSERVABLE_ENDPOINT")
            elif p.classification != "matched":
                reasons.add("MISSED_ENDPOINT" if p.classification == "missed"
                            else "WRONG_PITCH_ENDPOINT")
        sample = samples.get(ids[0]) if len(group) == 1 else None
        if not alignment.timing_available:
            reasons.add(alignment.timing_unavailable_reason or "TIMING_UNAVAILABLE")
        if not sample and not reasons:
            reasons.add("TIMING_UNAVAILABLE")
        if sample:
            refs.update(sample.evidence_refs)
        yield _Group(quarter, ids, group[0].target.expected_onset_ms,
                     sample.event_id if sample else None,
                     sample.observed_onset_ms if sample else None, reasons, refs)


def _check_coverage(window, quality, reasons, refs):
    usable = [u for u in quality.usable_intervals
              if u.scope.kind == "session" and _overlaps(u, window)]
    for item in usable:
        refs.update(item.evidence_refs)
    if quality.scope.kind != "session" or not _fully_covered(window, usable):
        reasons.add("INSUFFICIENT_INTERVAL_COVERAGE")
    for gap in quality.unknown_intervals:
        if _overlaps(gap, window):
            reasons.add("UNKNOWN_INTERVAL")
            reasons.update(gap.reasons)
            refs.update(gap.evidence_refs)


def build_tempo_intervals(source: AlignmentRequest, alignment: AlignmentResult):
    blockers = [(p.event, "EXTRA_EVENT_IN_INTERVAL") for p in alignment.pairs
                if p.classification == "extra"]
    blockers.extend((e, "DEFERRED_EVENT_IN_INTERVAL") for e in alignment.deferred_events)
    groups = list(_groups(source, alignment))
    intervals = []
    for a, b in pairwise(groups):
        reasons = a.reasons | b.reasons
        refs = a.refs | b.refs | {alignment.alignment_id, alignment.quality_ref}
        expected = b.expected - a.expected
        distance = b.quarter - a.quarter
        observed = None
        if expected <= 0:
            reasons.add("INVALID_EXPECTED_IOI")
        if a.observed is not None and b.observed is not None:
            observed = b.observed - a.observed
            if observed <= 0:
                reasons.add("INVALID_OBSERVED_IOI")
        start = min(a.expected, a.observed) if a.observed is not None else a.expected
        end = max(b.expected, b.observed) if b.observed is not None else b.expected
        if end > start:
            window = EvaluationWindow(start_ms=start, end_ms=end)
            _check_coverage(window, source.quality, reasons, refs)
            for event, reason in blockers:
                if window.contains(event.t_ms):
                    reasons.add(reason)
                    refs.add(event.event_id)
                    refs.update(event.evidence_refs)
        intervals.append(TempoInterval(
            start_note_ids=a.ids, end_note_ids=b.ids,
            start_event_id=a.event_id, end_event_id=b.event_id,
            quarter_distance=distance,
            expected_start_ms=a.expected, expected_end_ms=b.expected,
            observed_start_ms=a.observed, observed_end_ms=b.observed,
            expected_ioi_ms=expected, observed_ioi_ms=observed,
            normalized_ioi_ratio=None if reasons else observed / expected,
            local_bpm=None if reasons else 60000 * distance / observed,
            evaluable=not reasons, reason_codes=sorted(reasons), evidence_refs=sorted(refs),
        ))
    return len(groups), intervals

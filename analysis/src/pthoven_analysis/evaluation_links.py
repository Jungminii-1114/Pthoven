"""Optional B-03 evidence. The original request supplies score positions and evaluation windows."""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
from typing import Callable, Literal

from pydantic import FiniteFloat

from .b03 import B03Request, B03Result
from .comparison import ComparabilityReport, ComparisonRequest, ComparisonContext, compare_attempt_conditions
from .contracts import AttemptContext, Counter, FrozenContract, Text
from .hand_evaluation import run_hand_evaluation
from .hand_metrics import compute_hand_metrics
from .hand_storage import HandEvaluationStore
from .storage import PracticeStore, StorageError
from .tempo_evaluation import run_tempo_evaluation
from .tempo_metrics import compute_tempo_metrics
from .tempo_storage import TempoEvaluationStore


@dataclass(frozen=True)
class EvaluationSources:
    # (session_id, snapshot_id) -> authorized B-03 request, not a guessed score.
    read_request: Callable[[str, str], B03Request | None]
    hands: HandEvaluationStore | None = None
    tempo: TempoEvaluationStore | None = None


class MetricChange(FrozenContract):
    metric: Text
    before: FiniteFloat | None
    after: FiniteFloat | None
    delta: FiniteFloat | None
    denominator: Counter
    eligible: Counter
    sample_ids: tuple[tuple[Text, ...], ...]
    reasons: tuple[Text, ...]


class EvaluationComparison(FrozenContract):
    schema_version: Literal["evaluation-comparison.v1"] = "evaluation-comparison.v1"
    session_id: Text
    before_snapshot_ref: Text
    after_snapshot_ref: Text
    target_bpms: tuple[FiniteFloat, FiniteFloat]
    changed_conditions: tuple[Text, ...]
    hand_changes: tuple[MetricChange, ...]
    tempo_changes: tuple[MetricChange, ...]
    hand_issues: tuple[Text, ...]
    tempo_issues: tuple[Text, ...]
    source_digests: tuple[Text, ...]


def digest(result):
    data = json.dumps(result.model_dump(mode="json"), sort_keys=True, allow_nan=False)
    return sha256(data.encode()).hexdigest()


def verified_evaluation(kind, sources: EvaluationSources, store: PracticeStore, snapshot):
    """Reopen both stores and replay the original formula including all exclusions."""
    sid, key = snapshot.session_id, snapshot.snapshot_id
    reader = sources.hands if kind == "hand" else sources.tempo
    if reader is None:
        raise ValueError(f"{kind.upper()}_STORE_MISSING")
    saved = reader.get_by_snapshot(key, session_id=sid)
    if saved is None:
        raise ValueError(f"{kind.upper()}_EVALUATION_MISSING")
    raw = sources.read_request(sid, key)
    if raw is None:
        raise ValueError("B03_REQUEST_MISSING")
    req = B03Request.model_validate(raw.model_dump())
    alignment = store.get_alignment(snapshot.alignment_ref, session_id=sid)
    if (alignment is None or req.snapshot_id != key or req.state_version != snapshot.state_version
            or req.actual_config_ref != snapshot.actual_config_ref
            or req.previous_snapshot_ref != snapshot.previous_snapshot_ref
            or tuple(req.intervention_refs) != snapshot.intervention_refs
            or req.alignment_request.quality != store.get_quality(snapshot.quality_ref, session_id=sid)):
        raise ValueError("B03_REFERENCE_MISMATCH")
    ctx = AttemptContext(**{name: getattr(snapshot, name) for name in AttemptContext.model_fields
                            if name != "actual_config"}, actual_config=alignment.actual_config)
    record = B03Result(snapshot=snapshot, alignment=alignment, newly_stored=False,
                       snapshot_outcome="stored", alignment_outcome="stored")
    replay = (run_hand_evaluation(req, ctx, record, saved.inputs) if kind == "hand"
              else run_tempo_evaluation(req, ctx, record, saved.policy))
    if saved != replay:
        raise ValueError(f"{kind.upper()}_REPLAY_MISMATCH")
    return saved, req.alignment_request.exercise


def _change(metric, before, after, ids, eligible, reasons):
    return MetricChange(metric=metric, before=before, after=after,
                        delta=None if before is None or after is None else after-before,
                        denominator=len(ids), eligible=eligible, sample_ids=tuple(ids),
                        reasons=tuple(sorted(set(reasons))))


HAND_METRICS = ("pitch_accuracy_ratio", "hand_compliance_ratio",
                "strict_hand_accuracy_ratio", "timing_mae_ms")
TEMPO_METRICS = ("estimated_bpm", "tempo_error_ratio", "tempo_accuracy_ratio",
                 "tempo_cv", "tempo_stability_ratio")


def _hands(a, b, report, allowed):
    for key in ("assignment_version", "quality_policy_version", "identity_policy_version"):
        if getattr(a.inputs, key) != getattr(b.inputs, key):
            raise ValueError("HAND_POLICY_MISMATCH")
    left, right = ({n.note_id: n for n in value.notes} for value in (a, b))
    common = [k for k in left if k in right and k in allowed]
    if len(common) != len(allowed):
        raise ValueError("MISSING_COMMON_HAND_TARGET")
    if any(left[k].expected_hand != right[k].expected_hand for k in common):
        raise ValueError("HAND_ASSIGNMENT_MISMATCH")
    changes = []
    policy = report.policy
    for hand in ("left", "right"):
        part = [k for k in common if left[k].expected_hand == hand]
        for metric in HAND_METRICS:
            # Each formula has its own eligibility rules (e.g. confirmed misses
            # are strict failures but never compliance or timing observations).
            excluded_a = getattr(a, hand).exclusions[metric]
            excluded_b = getattr(b, hand).exclusions[metric]
            ids = [k for k in part if k not in excluded_a and k not in excluded_b]
            reasons = {r for k in part for ex in (excluded_a, excluded_b) for r in ex.get(k, ())}
            timing = metric == "timing_mae_ms"
            minimum = policy.min_timing_samples if timing else policy.min_evaluable_notes
            limit = policy.max_timing_excluded_ratio if timing else policy.max_excluded_note_ratio
            first = last = None
            if not part:
                reasons.add("NO_COMMON_ASSIGNED_NOTES")
            elif len(ids) < minimum or (len(part)-len(ids))/len(part) > limit:
                reasons.add("INSUFFICIENT_COMMON_HAND_SAMPLES")
            else:
                first, last = (getattr(compute_hand_metrics([notes[k] for k in ids], hand), metric)
                               for notes in (left, right))
            changes.append(_change(f"{hand}.{metric}", first, last, [(k,) for k in ids],
                                   len(part), reasons))
    return tuple(changes)


def _tempo(a, b, report, allowed):
    if a.policy != b.policy:
        raise ValueError("TEMPO_POLICY_MISMATCH")

    def edges(value):
        return {(tuple(i.start_note_ids), tuple(i.end_note_ids)): i for i in value.intervals}

    left, right = edges(a), edges(b)
    common = [k for k in left if k in right and allowed.issuperset(k[0]+k[1])]
    if any(left[k].quarter_distance != right[k].quarter_distance for k in common):
        raise ValueError("SCORE_DISTANCE_MISMATCH")
    usable = {k for k in common if left[k].evaluable and right[k].evaluable}
    ids = [(k[0][0], k[1][0]) for k in common if k in usable]

    def calculate(intervals, bpm):
        # Keep excluded edges in place so disjoint runs never become adjacent.
        masked = []
        for key in common:
            item = intervals[key]
            if key not in usable and item.evaluable:
                item = item.model_copy(update=dict(evaluable=False, local_bpm=None,
                    normalized_ioi_ratio=None, reason_codes=["OTHER_ATTEMPT_EXCLUDED"]))
            masked.append(item)
        return compute_tempo_metrics(bpm, len(common)+1 if common else 0, masked, a.policy)

    first = calculate(left, a.metrics.target_bpm)
    last = calculate(right, b.metrics.target_bpm)
    reasons = {r for k in common for edges_ in (left, right) for r in edges_[k].reason_codes}
    reasons.update(first.reason_codes)
    return tuple(_change(metric, getattr(first, metric), getattr(last, metric),
                         ids, len(common), reasons) for metric in TEMPO_METRICS)


def compare_evaluations(sources: EvaluationSources, store: PracticeStore,
                        report: ComparabilityReport, before, after) -> EvaluationComparison:
    changes = tuple(d.reason_code for d in report.condition_differences if d.impact == "changed_condition")
    blockers = set(report.condition_comparison.blocking_reasons)
    if report.comparison_scope == "not_comparable":
        blockers.add("S16_NOT_COMPARABLE")
    if before.timing_policy != after.timing_policy:
        blockers.add("TIMING_POLICY_MISMATCH")
    blockers.update(set(changes) & {"CALIBRATION_CHANGED", "GEOMETRY_CHANGED"})
    fingerprints = []

    def compare(kind, calculate):
        if blockers:
            return (), tuple(sorted(blockers))
        try:
            (a, score), (b, other) = (verified_evaluation(kind, sources, store, s)
                                      for s in (before, after))
            if (score.exercise_ref != other.exercise_ref or score.time_signature != other.time_signature
                    or score.evaluation_policy != other.evaluation_policy):
                raise ValueError("SCORE_POLICY_MISMATCH")
            notes = {n.note_index: n for n in score.notes}
            if any(n != notes[n.note_index] for n in other.notes if n.note_index in notes):
                raise ValueError("SCORE_NOTE_MISMATCH")
            scope = report.exercise_scope.common_range
            allowed = {n.note_id for n in other.notes
                       if scope.start_index <= n.note_index <= scope.end_index
                       and n.note_index in notes}
            if len(allowed) != scope.note_count:
                raise ValueError("MISSING_COMMON_SCORE_NOTES")
            fingerprints.extend((kind + ":" + digest(a), kind + ":" + digest(b)))
            return calculate(a, b, report, allowed), ()
        except (StorageError, ValueError, OSError, KeyError) as exc:
            code = str(exc)
            return (), (code if code.isupper() and len(code) < 80 else "INVALID_EVALUATION_SOURCE",)

    hands, hand_issues = compare("hand", _hands)
    tempo, tempo_issues = compare("tempo", _tempo)
    return EvaluationComparison(session_id=before.session_id, before_snapshot_ref=before.snapshot_id,
        after_snapshot_ref=after.snapshot_id, target_bpms=(before.actual_config.bpm, after.actual_config.bpm),
        changed_conditions=changes, hand_changes=hands, tempo_changes=tempo,
        hand_issues=hand_issues, tempo_issues=tempo_issues, source_digests=tuple(fingerprints))


def verify_comparison(result, sources, store, snapshots, alignments):
    report = result.comparability_report
    before, after = snapshots[report.before_snapshot_ref], snapshots[report.after_snapshot_ref]
    request = ComparisonRequest(before_snapshot=before, after_snapshot=after,
        before_alignment=alignments[before.alignment_ref], after_alignment=alignments[after.alignment_ref],
        policy=report.policy)
    replay = compare_attempt_conditions(request, ComparisonContext(session_id=before.session_id))
    if replay.status != "success" or replay.data != report:
        raise ValueError("EVALUATION_SCOPE_NOT_VERIFIED")
    current = compare_evaluations(sources, store, report, before, after)
    if current != result.evaluation_comparison:
        raise ValueError("EVALUATION_COMPARISON_NOT_VERIFIED")
    return current

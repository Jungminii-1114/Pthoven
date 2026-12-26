"""Read-only tempo evaluation of a completed B-03 attempt."""
from .alignment import align_practice_events
from .b03 import B03Request, B03Result
from .contracts import AttemptContext
from .storage import PracticeRecord
from .tempo_contracts import TempoEvaluationResult, TempoPolicy
from .tempo_intervals import build_tempo_intervals
from .tempo_metrics import compute_tempo_metrics


def run_tempo_evaluation(request: B03Request, context: AttemptContext, result: B03Result,
                         policy: TempoPolicy | None = None) -> TempoEvaluationResult:
    policy = TempoPolicy() if policy is None else TempoPolicy.model_validate(policy.model_dump())
    source = B03Request.model_validate(request.model_dump()).alignment_request
    context = AttemptContext.model_validate(context.model_dump())
    record = PracticeRecord(
        schema_version="practice-record.v1", alignment=result.alignment,
        snapshot=result.snapshot, quality=source.quality,
    )
    alignment = record.alignment
    replay = align_practice_events(source, context)
    if (record.snapshot.snapshot_id != request.snapshot_id
            or replay.status != "success" or replay.data != alignment):
        raise ValueError("TEMPO_ALIGNMENT_MISMATCH")
    groups, intervals = build_tempo_intervals(source, alignment)
    return TempoEvaluationResult(
        snapshot_ref=record.snapshot.snapshot_id, alignment_ref=alignment.alignment_id,
        quality_ref=alignment.quality_ref, session_id=alignment.session_id,
        attempt_id=alignment.attempt_id, exercise_ref=alignment.exercise_ref,
        clock_id=alignment.clock_id, evidence_type=alignment.evidence_type,
        policy=policy, intervals=intervals,
        metrics=compute_tempo_metrics(alignment.actual_config.bpm, groups, intervals, policy),
    )

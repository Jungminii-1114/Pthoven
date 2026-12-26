"""연습 시도 한 번을 B-03 채점으로 넘긴다. 정렬과 판정은 모두 pthoven_analysis가 한다."""
import json
import math
from pathlib import Path
import uuid

from pthoven_analysis.b02_adapter import convert_input_run
from pthoven_analysis.b03 import B03Request, run_b03
from pthoven_analysis.contracts import AlignmentRequest, AttemptContext, ExerciseExcerpt, TimingPolicy
from pthoven_analysis.storage import PracticeStore

from .contracts import B01Error

ROOT = Path(__file__).resolve().parents[2]
SONGS = ROOT / "web" / "songs"
RECORDS = ROOT / ".cache" / "practice"
WINDOW_MS = 250.0   # analysis 합성 fixture와 같은 잠정값이다. 실측으로 정한 값이 아니다.
POLICY = "nearest-window250.v0-provisional"


def load_chart(song_id):
    songs = json.loads((SONGS / "index.json").read_text(encoding="utf-8"))["songs"]
    song = next((item for item in songs if item["id"] == song_id), None)
    if song is None:
        raise B01Error("SONG_NOT_FOUND", "목록에 없는 연습곡입니다.", 404)
    return json.loads((SONGS / song["file"]).read_text(encoding="utf-8"))


def open_attempt(run, *, song_id, bpm, guide_t0_ms, chart=None):
    chart = chart or load_chart(song_id)
    notes, quarter_ms = chart["notes"], 60000 / bpm
    last = notes[-1]
    end = guide_t0_ms + max((last["onset_quarter"] + last["duration_quarter"]) * quarter_ms,
                            last["onset_quarter"] * quarter_ms + WINDOW_MS)
    context = AttemptContext(
        session_id=run.session_id, attempt_id=f"attempt-{uuid.uuid4().hex}", exercise_ref=song_id,
        clock_id=run.clock_id, input_source="camera_pose", evidence_type="real_capture",
        start_ms=max(0.0, guide_t0_ms - WINDOW_MS), end_ms=end, calibration_version=run.calibration_version,
        geometry_version=run.geometry_version, command_epoch=run.epoch,
        actual_config=dict(bpm=float(bpm), start_index=0, end_index=len(notes) - 1, hint_level=0,
                           config_version=run.config_version))
    return {"chart": chart, "context": context, "guide_t0_ms": float(guide_t0_ms), "score": None}


def score_attempt(run, attempt, state_version, records=RECORDS):
    context, t0 = attempt["context"], attempt["guide_t0_ms"]
    chart, quarter_ms = attempt["chart"], 60000 / context.actual_config.bpm
    inputs = convert_input_run(run.export(), context)
    onsets = [t0 + note["onset_quarter"] * quarter_ms for note in chart["notes"]]
    request = B03Request(
        alignment_request=AlignmentRequest(
            alignment_id=f"alignment:{context.attempt_id}",
            exercise=ExerciseExcerpt(
                exercise_ref=chart["id"], time_signature=tuple(chart["time_signature"]),
                evaluation_policy=chart["evaluation_policy"],
                notes=[dict(note_id=n["id"], note_index=i, midi_note=n["midi"], virtual_key=n["key"],
                            onset_quarter=n["onset_quarter"], duration_quarter=n["duration_quarter"],
                            source_measure_id=n["source_measure_id"]) for i, n in enumerate(chart["notes"])]),
            virtual_inputs=inputs.batch, quality=inputs.quality, time_origin_ms=t0, origin_quarter=0.0,
            evaluation_windows={i: dict(start_ms=max(context.start_ms, onset - WINDOW_MS),
                                        end_ms=min(context.end_ms, math.nextafter(onset + WINDOW_MS, math.inf)))
                                for i, onset in enumerate(onsets)},
            alignment_policy_version=chart.get("alignment_policy", POLICY),
            timing_policy=TimingPolicy(policy_version="raw-t-ms.v1", time_field="t_ms", offset_policy="none", offset_ms=0.0)),
        snapshot_id=f"snapshot:{context.attempt_id}", state_version=state_version,
        actual_config_ref=f"config:{context.attempt_id}", previous_snapshot_ref=attempt["applied"][1].snapshot_id if attempt.get("applied") else None,
        intervention_refs=[attempt["applied"][0]["intervention_id"]] if attempt.get("applied") else [])
    records.mkdir(parents=True, exist_ok=True)
    outcome = run_b03(request, context, PracticeStore(records / f"{context.session_id}.jsonl"))
    if outcome.data is None:
        failed = {name: d.error_code for name, d in outcome.diagnostics.items() if d.status == "failed"}
        raise B01Error("SCORING_FAILED", f"채점하지 못했습니다: {outcome.outcome} {failed}", 500)
    return _summary(outcome.data.alignment, inputs)


def _summary(alignment, inputs):
    errors = {sample.note_id: sample.signed_error_ms for sample in alignment.timing_samples}
    notes = sorted((pair for pair in alignment.pairs if pair.target), key=lambda pair: pair.target.note_index)
    return {
        "attempt_id": alignment.attempt_id, "song_id": alignment.exercise_ref, "bpm": alignment.actual_config.bpm,
        "policy_version": alignment.alignment_policy_version, "window_ms": WINDOW_MS, "contact_verified": False,
        "counts": {name: getattr(alignment, name) for name in ("matched", "wrong", "missed", "extra", "unknown")},
        "mean_signed_error_ms": math.fsum(errors.values()) / len(errors) if errors else None,
        "unpublished_count": len(inputs.pending_event_ids),
        "notes": [{"note_id": pair.target.note_id, "expected_key": pair.target.virtual_key,
                   "classification": pair.classification,
                   "observed_key": pair.event.virtual_key if pair.event else None,
                   "signed_error_ms": errors.get(pair.target.note_id), "reasons": pair.reason_codes} for pair in notes],
    }

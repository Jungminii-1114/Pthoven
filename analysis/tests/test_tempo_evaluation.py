"""Integration tests using the unmodified S-07/S-08 pipeline."""
import json
from pathlib import Path

import pytest

from pthoven_analysis.b03 import run_b03
from pthoven_analysis.storage import PracticeStore, StorageConflictError, StorageError
from pthoven_analysis.tempo_evaluation import run_tempo_evaluation
from pthoven_analysis.tempo_storage import TempoEvaluationStore

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


@pytest.fixture
def execute(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(EXAMPLES))
    from run_tempo_evaluation_example import prepare_case

    def run(name="clean", edit=None):
        case = prepare_case(name)
        if edit:
            edit(case.request.alignment_request)
        result = run_b03(case.request, case.context, PracticeStore(tmp_path / "practice.jsonl"))
        assert result.data is not None, result.outcome
        before = result.data.model_dump(mode="json")
        evaluation = run_tempo_evaluation(case.request, case.context, result.data)
        assert result.data.model_dump(mode="json") == before
        if not edit:
            saved = EXAMPLES / "tempo_outputs" / f"{name}.json"
            assert evaluation.model_dump(mode="json") == json.loads(saved.read_text(encoding="utf8"))
            if name in ("clean", "mixed"):
                path = EXAMPLES / "outputs" / f"{name}_snapshot.json"
                assert before["snapshot"] == json.loads(path.read_text(encoding="utf-8-sig"))
        return evaluation, result.data, case
    return run


@pytest.mark.parametrize("name,scale", [
    ("clean", 1), ("fast", 0.98), ("slow", 1.02), ("delay", 1),
])
def test_fixed_rate(execute, name, scale):
    evaluation, result, _ = execute(name)
    m = evaluation.metrics
    assert m.estimated_bpm == pytest.approx(60/scale)
    assert m.tempo_coverage_ratio == m.tempo_stability_ratio == 1
    assert m.valid_interval_count == m.longest_valid_run_count == 9
    assert m.total_quarter_distance == 11
    assert all(i.local_bpm == pytest.approx(60/scale) for i in evaluation.intervals)
    if name == "delay":
        assert result.snapshot.metrics.timing_mae_ms == 150


def test_variable(execute):
    m = execute("variable")[0].metrics
    assert m.estimated_bpm == 60
    # Ratios .8, 1.2, .9, 1.05, 1, 1, 1, 1, 1
    assert m.normalized_ioi_mean == pytest.approx(8.95/9)
    assert m.tempo_stability_ratio == pytest.approx(0.898207446)


def test_mixed(execute):
    result, _, _ = execute("mixed")
    m = result.metrics
    assert [i.observed_ioi_ms for i in result.intervals if i.evaluable] == [880, 1240, 860]
    assert m.estimated_bpm == pytest.approx(180000/2980)
    assert m.tempo_accuracy_ratio == pytest.approx(0.99328859)
    assert m.tempo_cv == pytest.approx(0.17578256)
    assert m.tempo_coverage_ratio == 3/9
    assert m.excluded_interval_count == 6
    assert m.measurement_status == "limited"
    codes = [i.reason_codes for i in result.intervals]
    assert {"WRONG_PITCH_ENDPOINT", "EXTRA_EVENT_IN_INTERVAL"} <= set(codes[3])
    assert all("MISSED_ENDPOINT" in codes[i] for i in (4, 5))
    assert all("UNKNOWN_INTERVAL" in codes[i] for i in (6, 7))
    assert "DEFERRED_EVENT_IN_INTERVAL" in codes[8]
    assert result.intervals[8].local_bpm is None


def test_gap_inside_edge(execute):
    result, base, _ = execute("gap")
    assert base.alignment.matched == 10
    assert result.metrics.valid_interval_count == 8
    assert result.metrics.longest_valid_run_count == 5
    assert result.metrics.measurement_status == "limited"
    assert "UNKNOWN_INTERVAL" in result.intervals[3].reason_codes


def test_far_fast_alignment_limit(execute):
    result, base, _ = execute("far_fast")
    a = base.alignment
    assert (a.matched, a.wrong, a.missed, a.extra) == (3, 2, 5, 5)
    assert result.intervals[0].local_bpm == 75
    assert result.metrics.tempo_coverage_ratio == 1/9
    assert result.metrics.measurement_status == "unavailable"
    assert result.metrics.estimated_bpm is result.metrics.tempo_cv is None


def test_ambiguous(execute):
    def change(source):
        events = source.virtual_inputs.events
        events.append(events[1].model_copy(update={"event_id": "another", "candidate_id": "dup"}))
    evaluation, _, _ = execute(edit=change)
    assert all("AMBIGUOUS_ENDPOINT" in i.reason_codes for i in evaluation.intervals[:2])
    assert evaluation.metrics.expected_interval_count == 9
    assert evaluation.metrics.valid_interval_count == 7


def test_chord_not_restored(execute):
    def change(source):
        source.exercise.notes[1].onset_quarter = source.exercise.notes[0].onset_quarter
        source.evaluation_windows[1] = source.evaluation_windows[0].model_copy()
    result, _, _ = execute(edit=change)
    assert len(result.intervals) == 8
    assert result.intervals[0].start_note_ids == ["n001", "n002"]
    assert "UNSUPPORTED_ONSET_GROUP" in result.intervals[0].reason_codes
    assert all(i.expected_ioi_ms > 0 for i in result.intervals)


def test_extra_between_matching_endpoints(execute):
    def change(source):
        events = source.virtual_inputs.events
        events.append(events[0].model_copy(update={
            "event_id": "extra", "candidate_id": "extra",
            "t_ms": 14000.0, "emitted_ms": 14045.0,
        }))
        events.sort(key=lambda e: e.t_ms)
    result, base, _ = execute(edit=change)
    assert base.alignment.matched == 10
    assert result.intervals[3].reason_codes == ["EXTRA_EVENT_IN_INTERVAL"]
    assert result.metrics.valid_interval_count == 8


def test_missed_note_never_bridged(execute):
    def change(source):
        source.virtual_inputs.events.pop(2)
    result, _, _ = execute(edit=change)
    assert result.metrics.valid_interval_count == 7
    assert result.metrics.longest_valid_run_count == 6
    assert result.intervals[1].end_note_ids == result.intervals[2].start_note_ids == ["n003"]
    assert all(i.reason_codes == ["MISSED_ENDPOINT"] for i in result.intervals[1:3])


def test_no_onsets(execute):
    def change(source):
        source.exercise.evaluation_policy.assess_onsets = False
    result, _, _ = execute(edit=change)
    assert result.metrics.valid_interval_count == 0
    assert result.metrics.estimated_bpm is None
    assert all("ONSET_NOT_SUPPORTED" in i.reason_codes for i in result.intervals)


def test_stale_source(execute):
    _, result, case = execute()
    case.request.alignment_request.virtual_inputs.events[0].t_ms += 1
    with pytest.raises(ValueError, match="TEMPO_ALIGNMENT_MISMATCH"):
        run_tempo_evaluation(case.request, case.context, result)


def test_checked_storage(execute, tmp_path):
    result, _, _ = execute()
    store = TempoEvaluationStore(tmp_path / "tempo")
    assert store.save(result)
    assert not store.save(result)
    assert store.get_by_snapshot(result.snapshot_ref, session_id=result.session_id) == result
    assert store.get_by_snapshot(result.snapshot_ref, session_id="another") is None
    result.policy.policy_version = "another"
    with pytest.raises(StorageConflictError):
        store.save(result)
    result.metrics.estimated_bpm = 123.0
    with pytest.raises(StorageError):
        store.save(result)
    result.intervals[0].local_bpm = 999.0
    with pytest.raises(ValueError):
        store.save(result)

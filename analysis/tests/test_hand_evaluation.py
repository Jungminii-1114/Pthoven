"""Independent arithmetic oracles for the synthetic B-03 sidecars."""
import json
from pathlib import Path

import pytest

from pthoven_analysis.b03 import run_b03
from pthoven_analysis.fixtures import prepare_b03_fixture
from pthoven_analysis.hand_contracts import Gap, HandInputs
from pthoven_analysis.hand_evaluation import run_hand_evaluation
from pthoven_analysis.hand_storage import HandEvaluationStore
from pthoven_analysis.storage import PracticeStore, StorageConflictError, StorageError

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"


@pytest.fixture
def evaluate(tmp_path):
    def run(name="mixed", modify=None, ambiguous=False):
        base = FIXTURES / "b03"
        case = prepare_b03_fixture(base / f"b03-{name}.json", base / "pleyel-rondo-m1-4.json")
        if ambiguous:
            events = case.request.alignment_request.virtual_inputs.events
            events.append(events[0].model_copy(update={"event_id": "extra", "candidate_id": "extra"}))
        result = run_b03(case.request, case.context, PracticeStore(tmp_path / "base.jsonl"))
        assert result.data is not None
        before = result.data.snapshot.model_dump(mode="json")
        inputs = HandInputs.model_validate_json((FIXTURES / "b03_hands" / f"{name}.json").read_bytes())
        if modify:
            modify(inputs)
        output = run_hand_evaluation(case.request, case.context, result.data, inputs)
        assert before == result.data.snapshot.model_dump(mode="json")
        if not ambiguous:
            expected = ROOT / "examples" / "outputs" / f"{name}_snapshot.json"
            assert before == json.loads(expected.read_text(encoding="utf-8-sig"))
        return output
    return run


def test_clean(evaluate):
    result = evaluate("clean")
    for hand in (result.left, result.right):
        assert hand.expected_note_count == hand.evaluable_note_count == 5
        assert hand.wrong_note_count == hand.missed_note_count == 0
        assert hand.timing_mae_ms == hand.timing_bias_ms == 0
        assert hand.pitch_accuracy_ratio == hand.strict_hand_accuracy_ratio == 1
        assert hand.observation_coverage_ratio == hand.evaluation_coverage_ratio == 1
        assert hand.hand_compliance_ratio == hand.hand_identification_coverage_ratio == 1


def test_hand_calculated_mixed(evaluate):
    result = evaluate()
    left, right = result.left, result.right
    for h in (left, right):
        assert h.pitch_accuracy_ratio == 3 / 4
        assert h.observation_coverage_ratio == h.evaluation_coverage_ratio == 4 / 5
        assert h.timing_sample_count == 3
        assert h.excluded_note_count == 1
    assert (left.wrong_note_count, left.missed_note_count) == (1, 0)
    assert (right.wrong_note_count, right.missed_note_count) == (0, 1)
    assert left.timing_mae_ms == left.timing_bias_ms == (20 + 140 + 45) / 3
    assert right.timing_mae_ms == -right.timing_bias_ms == (100 + 0 + 30) / 3
    assert left.hand_compliance_ratio == 3 / 4
    assert right.hand_compliance_ratio == 2 / 2
    assert left.hand_identification_coverage_ratio == 1
    assert right.hand_identification_coverage_ratio == 2 / 3
    assert left.strict_hand_accuracy_ratio == 2 / 4
    assert right.strict_hand_accuracy_ratio == 2 / 3
    assert right.denominators["strict_hand_accuracy_ratio"] == 3
    for h in (left, right):
        for metric, size in h.denominators.items():
            assert size + len(h.exclusions[metric]) == h.expected_note_count
    assert "HAND_IDENTITY_UNCERTAIN" in right.exclusions["strict_hand_accuracy_ratio"]["n010"]
    notes = result.notes
    assert notes[2].pitch == "matched" and notes[2].compliance == "wrong_hand"
    assert notes[4].pitch == "wrong" and notes[4].compliance == "correct"
    assert notes[5].strict_success is False
    assert notes[6].pitch is None and "HAND_TRACKING_LOST" in notes[6].reasons
    assert notes[7].original_classification == "unknown" and notes[7].pitch is None
    assert notes[9].pitch == "matched" and notes[9].strict_success is None


def test_unknown_identity_does_not_hide_definite_failures(evaluate):
    result = evaluate(modify=lambda x: x.observations.clear())
    assert result.left.hand_compliance_ratio is None
    assert result.left.hand_identification_coverage_ratio == 0
    for h in (result.left, result.right):
        assert h.strict_sample_count == 1
        assert h.strict_hand_accuracy_ratio == 0


def test_no_assignment(evaluate):
    result = evaluate(modify=lambda x: x.assignments.clear())
    assert result.unassigned_note_count == 10
    assert result.left.pitch_accuracy_ratio is None
    assert result.right.observation_coverage_ratio is None


def test_missing_quality(evaluate):
    result = evaluate(modify=lambda x: x.quality.pop("right"))
    assert result.right.missed_note_count is None
    assert result.right.observation_coverage_ratio is None
    assert result.right.evaluation_coverage_ratio is None
    assert result.right.strict_hand_accuracy_ratio is None
    assert result.left.pitch_accuracy_ratio == 0.75
    assert result.notes[2].strict_success is None


def test_occluded_hand(evaluate):
    result = evaluate(modify=lambda x: x.quality["right"].usable_intervals.clear())
    assert result.right.observation_coverage_ratio == 0
    assert result.right.evaluation_coverage_ratio == 0
    assert result.right.missed_note_count is None
    assert result.right.timing_mae_ms is None
    assert result.right.pitch_accuracy_ratio is None


def test_half_open_gap(evaluate):
    def change(inputs):
        inputs.quality["left"].unknown_intervals.append(
            Gap(start_ms=10001, end_ms=11750, reasons=["TEST_GAP"])
        )
    result = evaluate("clean", change)
    assert result.notes[0].pitch is None
    assert result.notes[2].pitch == "matched"
    assert result.right.pitch_accuracy_ratio == 1


def test_ambiguous_stays_unknown(evaluate):
    result = evaluate("clean", ambiguous=True)
    assert "AMBIGUOUS_ALIGNMENT" in result.notes[0].reasons
    assert result.left.observation_coverage_ratio == 1
    assert result.left.evaluation_coverage_ratio == 4 / 5
    assert result.notes[0].strict_success is None


@pytest.mark.parametrize("change", [
    lambda x: x.assignments.append(x.assignments[0]),
    lambda x: setattr(x.assignments[0], "note_id", "absent"),
    lambda x: setattr(x.observations[0], "track_id", "mismatch"),
    lambda x: setattr(x, "session_id", "other"),
    lambda x: setattr(x, "exercise_ref", "other"),
    lambda x: setattr(x, "config_version", 999),
])
def test_stale_or_invalid_sidecar(evaluate, change):
    with pytest.raises(ValueError):
        evaluate(modify=change)


def test_store(evaluate, tmp_path):
    result = evaluate()
    store = HandEvaluationStore(tmp_path / "hands")
    assert store.save(result)
    assert not store.save(result)
    assert store.get_by_snapshot(result.snapshot_ref, session_id=result.inputs.session_id) == result
    assert store.get_by_snapshot(result.snapshot_ref, session_id="other") is None
    result.inputs.assignment_version = "new"
    with pytest.raises(StorageConflictError):
        store.save(result)
    result.left.pitch_accuracy_ratio = 1.0
    with pytest.raises(StorageError):
        store.save(result)

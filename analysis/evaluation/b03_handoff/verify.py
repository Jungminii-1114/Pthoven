"""Offline verification only. Inputs are never opened for writing."""
import json
from hashlib import sha256
from math import isclose
from pathlib import Path
from tempfile import TemporaryDirectory

from pydantic import ValidationError
from pthoven_analysis.b03 import run_b03
from pthoven_analysis.contracts import (
    AppliedPracticeConfig, ExerciseExcerpt, QualityAssessment, VirtualInputBatch,
)
from pthoven_analysis.fixtures import prepare_b03_fixture
from pthoven_analysis.hand_contracts import HandInputs
from pthoven_analysis.hand_evaluation import run_hand_evaluation
from pthoven_analysis.storage import PracticeStore
from pthoven_analysis.tempo_evaluation import run_tempo_evaluation

OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[1]
SOURCE = ROOT.parent / "pthoven-b03-handoff"
FIX = ROOT / "tests" / "fixtures"
CHART = SOURCE / "pleyel-rondo-m1-4.json"


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def hashes():
    return {p.name: sha256(p.read_bytes()).hexdigest() for p in sorted(SOURCE.iterdir())
            if p.is_file()}


def direct_contracts(raw):
    errors = {}
    for key, model in (("virtual_input_batch", VirtualInputBatch),
                       ("quality_assessment", QualityAssessment),
                       ("exercise_excerpt", ExerciseExcerpt),
                       ("actual_config", AppliedPracticeConfig)):
        try:
            model.model_validate(raw[key])
            errors[key] = []
        except ValidationError as exc:
            errors[key] = sorted({".".join(str(k) for k in e["loc"] if not isinstance(k, int))
                                  + "/" + e["type"] for e in exc.errors()})
    return errors


def verify_reference(result, expected):
    a = result.alignment
    assert result.alignment_outcome == expected["s07_outcome"]
    assert all(getattr(a, k) == v for k, v in expected["counts"].items())
    assert all(getattr(result.snapshot.metrics, k) == v
               for k, v in expected["s08_metrics"].items())
    pairs = [dict(expected_note_id=p.target.note_id, observed_event_id=p.event.event_id,
                  classification=p.classification,
                  onset_delta_ms=p.event.t_ms - p.target.expected_onset_ms)
             for p in a.pairs if p.target and p.event]
    assert pairs == expected["pairs"]
    for label in ("missed", "unknown"):
        assert [p.target.note_id for p in a.pairs if p.classification == label] == expected[label+"_note_ids"]
    assert [p.event.event_id for p in a.pairs if p.classification == "extra"] == expected["extra_event_ids"]
    assert [e.event_id for e in a.deferred_events if e.input_status == "withheld"] == expected["withheld_event_ids"]
    assert [s.signed_error_ms for s in a.timing_samples] == [
        p["onset_delta_ms"] for p in pairs if p["classification"] == "matched"]


def main():
    if not __debug__:
        raise RuntimeError("Run without -O")
    initial = hashes()
    assert len(initial) == 5
    assert all((FIX/"b03"/name).read_bytes() == (SOURCE/name).read_bytes() for name in initial)
    expected = read(SOURCE / "expected-checks.json")["cases"]
    original, supplement, cases = {}, {}, {}
    with TemporaryDirectory() as tmp:
        store = PracticeStore(Path(tmp)/"practice.jsonl")
        for name in ("clean", "mixed"):
            path = SOURCE / f"b03-{name}.json"
            raw = read(path)
            case = prepare_b03_fixture(path, CHART)
            ctx, source = case.context, case.request.alignment_request
            result = run_b03(case.request, ctx, store).data
            assert result and result.snapshot.evidence_type == "synthetic_contract_fixture"
            assert not result.snapshot.contact_verified
            verify_reference(result, expected[name])
            snapshot = result.snapshot.model_dump(mode="json")
            assert snapshot == read(ROOT/"examples"/"outputs"/f"{name}_snapshot.json")
            assert all((e.session_id, e.attempt_id, e.clock_id) ==
                       (ctx.session_id, ctx.attempt_id, ctx.clock_id) for e in source.virtual_inputs.events)
            assert all(e.emitted_ms-e.t_ms == 45 for e in source.virtual_inputs.events)
            assert all("expected_hand" not in n for n in raw["exercise_excerpt"]["notes"]+read(CHART)["notes"])
            assert all("observed_hand" not in e for e in raw["virtual_input_batch"]["events"])
            q = source.quality
            assert all(i.scope.kind == "session" for i in q.usable_intervals+q.unknown_intervals)
            tempo = run_tempo_evaluation(case.request, ctx, result)
            m = tempo.metrics
            clean = name == "clean"
            assert m.valid_interval_count == (9 if clean else 3)
            assert isclose(m.estimated_bpm, 60 if clean else 180000/2980)
            assert isclose(m.tempo_accuracy_ratio, 1 if clean else 1-20/2980)
            assert isclose(m.tempo_stability_ratio, 1 if clean else 0.8242174382)
            assert tempo.model_dump(mode="json") == read(ROOT/"examples"/"tempo_outputs"/f"{name}.json")
            d = q.denominators
            original[name] = dict(
                file=path.name, attempt=raw["attempt_context"],
                direct_validation_errors=direct_contracts(raw), reference_checks="pass",
                snapshot=snapshot, alignment=result.alignment.model_dump(mode="json"),
                session_time_coverage=d.usable_duration_ms/(ctx.end_ms-ctx.start_ms),
                evaluable_note_ratio=result.alignment.evaluable_count/len(source.exercise.notes),
                tempo=tempo.model_dump(mode="json"),
                hand_status="unmeasured", left=None, right=None,
                missing=["expected_hand", "observed_hand", "hand_quality"])
            sidecar = FIX / "b03_hands" / f"{name}.json"
            inputs = HandInputs.model_validate_json(sidecar.read_bytes())
            hands = run_hand_evaluation(case.request, ctx, result, inputs)
            assert hands.model_dump(mode="json") == read(ROOT/"examples"/"hand_outputs"/f"{name}.json")
            assert hands.left.strict_hand_accuracy_ratio == (1 if clean else 2/4)
            assert hands.right.strict_hand_accuracy_ratio == (1 if clean else 2/3)
            supplement[name] = dict(additional_file=str(sidecar.relative_to(ROOT).as_posix()),
                                    evaluation=hands.model_dump(mode="json"))
            cases[name] = case, result, inputs
            print(name, result.snapshot.metrics, m)
        for name, other in (("clean", "mixed"), ("mixed", "clean")):
            case, result, _ = cases[name]
            foreign, foreign_result, foreign_inputs = cases[other]
            for key in ("session_id", "attempt_id", "clock_id"):
                assert getattr(case.context, key) != getattr(foreign.context, key)
            snap = result.snapshot
            assert store.get_snapshot(snap.snapshot_id, session_id=snap.session_id) == snap
            assert store.get_snapshot(snap.snapshot_id, session_id=foreign.context.session_id) is None
            try:
                run_hand_evaluation(case.request, case.context, result, foreign_inputs)
            except ValueError as exc:
                assert "HAND_CONTEXT_MISMATCH" in str(exc)
            else:
                raise AssertionError("foreign hand evidence accepted")
            try:
                run_tempo_evaluation(case.request, case.context, foreign_result)
            except ValueError as exc:
                original[name]["foreign_tempo_rejected"] = str(exc).splitlines()[0]
            else:
                raise AssertionError("foreign B03 result accepted")
    assert hashes() == initial
    for filename, payload in (
        ("original.json", dict(source="pthoven-b03-handoff", sha256=initial,
                               fixture_bytes_identical=True, isolation_checks="pass", cases=original)),
        ("supplemental_hands.json", dict(scope="supplementary synthetic hand evidence only",
                                         cases=supplement)),
    ):
        (OUT/filename).write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                                             allow_nan=False)+"\n", encoding="utf-8")
    print("PASS: reference, isolation, supplementary hands, unchanged source")


if __name__ == "__main__":
    main()

"""Deterministic synthetic inputs. Run from analysis with PYTHONPATH=src."""
from pathlib import Path
from tempfile import TemporaryDirectory

from pthoven_analysis.b03 import run_b03
from pthoven_analysis.fixtures import prepare_b03_fixture
from pthoven_analysis.storage import PracticeStore
from pthoven_analysis.tempo_evaluation import run_tempo_evaluation
from pthoven_analysis.tempo_storage import TempoEvaluationStore

BASE = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "b03"
CASES = ("clean", "mixed", "fast", "slow", "variable", "delay", "gap", "far_fast")


def prepare_case(name):
    if name not in CASES:
        raise ValueError(name)
    base = "mixed" if name == "mixed" else "clean"
    case = prepare_b03_fixture(BASE / f"b03-{base}.json", BASE / "pleyel-rondo-m1-4.json")
    if name == base:
        return case
    source = case.request.alignment_request
    case.request.snapshot_id += "-" + name
    source.alignment_id += "-" + name
    source.quality.quality_id += "-" + name
    scale = {"fast": 0.98, "slow": 1.02, "far_fast": 0.8}.get(name, 1)
    for i, event in enumerate(source.virtual_inputs.events):
        shift = (event.t_ms - source.time_origin_ms) * (scale - 1)
        if name == "delay":
            shift = 150
        if name == "variable":
            shift = [0, -200, 0, -100, 0, 0, 0, 0, 0, 0][i]
        event.t_ms += shift
        event.emitted_ms += shift
    if name == "gap":
        quality = source.quality
        original, = quality.usable_intervals
        quality.usable_intervals = [
            original.model_copy(update={"end_ms": 13500.0}),
            original.model_copy(update={"start_ms": 14000.0}),
        ]
        quality.unknown_intervals = [original.model_copy(update={
            "start_ms": 13500.0, "end_ms": 14000.0,
            "reasons": ["TRACKING_GAP"], "evidence_refs": ["synthetic-gap"],
        })]
        quality.denominators.usable_duration_ms -= 500
        quality.denominators.unknown_duration_ms += 500
    return case


def main():
    output = Path(__file__).parent / "tempo_outputs"
    output.mkdir(exist_ok=True)
    with TemporaryDirectory() as temp:
        store = TempoEvaluationStore(Path(temp) / "tempo")
        for name in CASES:
            case = prepare_case(name)
            result = run_b03(case.request, case.context, PracticeStore(Path(temp) / f"{name}.jsonl"))
            if result.data is None:
                raise RuntimeError(result.outcome)
            evaluation = run_tempo_evaluation(case.request, case.context, result.data)
            store.save(evaluation)
            saved = store.get_by_snapshot(evaluation.snapshot_ref, session_id=evaluation.session_id)
            (output / f"{name}.json").write_text(saved.model_dump_json(indent=2) + "\n", encoding="utf-8")
            m = saved.metrics
            print(name, m.estimated_bpm, m.tempo_stability_ratio, m.valid_interval_count,
                  m.longest_valid_run_count, m.measurement_status)


if __name__ == "__main__":
    main()

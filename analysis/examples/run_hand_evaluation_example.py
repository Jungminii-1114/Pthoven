"""Run original synthetic B-03 inputs with explicitly authored hand sidecars."""
from pathlib import Path
from tempfile import TemporaryDirectory

from pthoven_analysis.b03 import run_b03
from pthoven_analysis.fixtures import prepare_b03_fixture
from pthoven_analysis.hand_contracts import HandInputs
from pthoven_analysis.hand_evaluation import run_hand_evaluation
from pthoven_analysis.hand_storage import HandEvaluationStore
from pthoven_analysis.storage import PracticeStore

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"


def main():
    outputs = ROOT / "examples" / "hand_outputs"
    outputs.mkdir(exist_ok=True)
    with TemporaryDirectory() as temp:
        store = PracticeStore(Path(temp) / "practice.jsonl")
        hands = HandEvaluationStore(Path(temp) / "hands")
        for name in ("clean", "mixed"):
            base = FIXTURES / "b03"
            case = prepare_b03_fixture(
                base / f"b03-{name}.json", base / "pleyel-rondo-m1-4.json"
            )
            result = run_b03(case.request, case.context, store)
            if result.data is None:
                raise RuntimeError(result.outcome)
            inputs = HandInputs.model_validate_json(
                (FIXTURES / "b03_hands" / f"{name}.json").read_bytes()
            )
            evaluation = run_hand_evaluation(case.request, case.context, result.data, inputs)
            hands.save(evaluation)
            saved = hands.get_by_snapshot(evaluation.snapshot_ref, session_id=inputs.session_id)
            path = outputs / f"{name}.json"
            path.write_text(saved.model_dump_json(indent=2) + "\n", encoding="utf-8")
            print(name, saved.left, saved.right)


if __name__ == "__main__":
    main()

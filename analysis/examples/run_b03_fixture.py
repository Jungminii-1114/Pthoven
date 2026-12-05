"""Generate shareable B-03 examples from synthetic fixtures."""

from pathlib import Path

from pthoven_analysis.b03 import run_b03
from pthoven_analysis.fixtures import prepare_b03_fixture
from pthoven_analysis.storage import PracticeStore
from pthoven_analysis.execution import ExecutionState


# --------------------------------------------------
# 1. Paths
# --------------------------------------------------

EXAMPLE_DIR = Path(__file__).resolve().parent

ANALYSIS_DIR = EXAMPLE_DIR.parent

FIXTURE_DIR = ANALYSIS_DIR / "tests" / "fixtures" / "b03"

OUTPUT_DIR = EXAMPLE_DIR / "outputs"

CHART_PATH = FIXTURE_DIR / "pleyel-rondo-m1-4.json"

STORE_PATH = OUTPUT_DIR / "practice_records.jsonl"


# --------------------------------------------------
# 2. JSON export
# --------------------------------------------------

def export_json(model, path: Path):

    path.write_text(
        model.model_dump_json(indent=2) + "\n",
        encoding="utf-8",
    )


# --------------------------------------------------
# 3. Execute one synthetic fixture
# --------------------------------------------------

def run_fixture(name: str, store: PracticeStore):

    fixture_path = FIXTURE_DIR / f"b03-{name}.json"

    prepared = prepare_b03_fixture(
        fixture_path,
        CHART_PATH,
    )

    context = prepared.context
    request = prepared.request

    # Fixed execution state for an offline example only.
    # Production code must read the current harness state.

    def read_execution_state():

        return ExecutionState(
            session_id=context.session_id,
            command_epoch=context.command_epoch,
            cancelled=False,
            session_ended=False,
        )

    result = run_b03(
        request,
        context,
        store,
        read_execution_state=read_execution_state,
    )

    if result.status != "success" or result.data is None:

        print(
            result.model_dump_json(indent=2)
        )

        raise RuntimeError(
            f"B-03 fixture execution failed: {name}"
        )

    snapshot = result.data.snapshot
    alignment = result.data.alignment

    # Export actual B-03 outputs without changing values.

    export_json(
        snapshot,
        OUTPUT_DIR / f"{name}_snapshot.json",
    )

    export_json(
        alignment,
        OUTPUT_DIR / f"{name}_alignment.json",
    )

    # Verify that the original snapshot can be retrieved
    # through the public storage interfaces.

    stored_snapshot = store.get_snapshot(
        snapshot.snapshot_id,
        session_id=snapshot.session_id,
    )

    latest_snapshot = store.latest_snapshot(
        snapshot.session_id,
    )

    if stored_snapshot != snapshot:

        raise RuntimeError(
            "Stored snapshot does not match B-03 output."
        )

    if latest_snapshot != snapshot:

        raise RuntimeError(
            "Latest snapshot does not match B-03 output."
        )

    metrics = snapshot.metrics

    print()
    print("=" * 60)
    print(f"Fixture: {name}")
    print("=" * 60)

    print(f"Session ID: {snapshot.session_id}")
    print(f"Attempt ID: {snapshot.attempt_id}")
    print(f"Snapshot ID: {snapshot.snapshot_id}")

    print(f"Evidence type: {snapshot.evidence_type}")
    print(f"Input source: {snapshot.input_source}")
    print(f"Contact verified: {snapshot.contact_verified}")

    print(f"Evaluable notes: {metrics.evaluable_note_count}")
    print(f"Excluded notes: {metrics.excluded_note_count}")
    print(f"Matched notes: {metrics.matched_note_count}")
    print(f"Wrong notes: {metrics.wrong_note_count}")
    print(f"Missed notes: {metrics.missed_note_count}")
    print(f"Unknown notes: {metrics.unknown_note_count}")
    print(f"Extra inputs: {metrics.extra_note_count}")

    print(f"Matched ratio: {metrics.matched_note_ratio}")
    print(f"Timing MAE: {metrics.timing_mae_ms}")
    print(f"Timing samples: {metrics.timing_sample_count}")
    print(f"Duration MAE: {metrics.duration_mae_ms}")

    print(f"Newly stored: {result.data.newly_stored}")

    print("get_snapshot: OK")
    print("latest_snapshot: OK")

    return snapshot


# --------------------------------------------------
# 4. Entry point
# --------------------------------------------------

def main():

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    store = PracticeStore(STORE_PATH)

    run_fixture("clean", store)
    run_fixture("mixed", store)

    print()
    print("=" * 60)
    print("All synthetic examples generated successfully.")
    print(f"Output directory: {OUTPUT_DIR}")
    print(f"Practice store: {STORE_PATH}")
    print("=" * 60)


if __name__ == "__main__":

    main()
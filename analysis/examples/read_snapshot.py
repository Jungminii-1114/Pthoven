"""Read B-03 snapshots without running the analysis pipeline."""

from pathlib import Path

from pthoven_analysis.contracts import PracticeSnapshot
from pthoven_analysis.storage import PracticeStore


EXAMPLE_DIR = Path(__file__).resolve().parent

OUTPUT_DIR = EXAMPLE_DIR / "outputs"

STORE_PATH = OUTPUT_DIR / "practice_records.jsonl"


# --------------------------------------------------
# 1. Load exported snapshot
# --------------------------------------------------

def load_exported_snapshot(name: str):

    path = OUTPUT_DIR / f"{name}_snapshot.json"

    return PracticeSnapshot.model_validate_json(
        path.read_text(encoding="utf-8")
    )


# --------------------------------------------------
# 2. Read from the actual practice store
# --------------------------------------------------

def read_snapshot(name: str, store: PracticeStore):

    exported = load_exported_snapshot(name)

    # Read a specific immutable snapshot.

    snapshot = store.get_snapshot(
        exported.snapshot_id,
        session_id=exported.session_id,
    )

    if snapshot is None:

        raise RuntimeError(
            "Requested snapshot was not found."
        )

    # Read the latest snapshot within the same session.

    latest = store.latest_snapshot(
        exported.session_id,
    )

    if snapshot != exported:

        raise RuntimeError(
            "Exported and stored snapshots differ."
        )

    if latest != exported:

        raise RuntimeError(
            "Unexpected latest snapshot."
        )

    return snapshot


# --------------------------------------------------
# 3. Example B-04 input consumption
# --------------------------------------------------

def show_coach_input(snapshot: PracticeSnapshot):

    print()
    print("=" * 60)
    print(f"Snapshot: {snapshot.snapshot_id}")
    print("=" * 60)

    print(f"Session: {snapshot.session_id}")
    print(f"Attempt: {snapshot.attempt_id}")
    print(f"State version: {snapshot.state_version}")

    print(f"Exercise: {snapshot.exercise_ref}")
    print(f"Evidence type: {snapshot.evidence_type}")

    print()
    print("[Actual practice configuration]")

    print(
        snapshot.actual_config.model_dump_json(
            indent=2
        )
    )

    print()
    print("[Practice metrics]")

    print(
        snapshot.metrics.model_dump_json(
            indent=2
        )
    )

    print()
    print("[Metric denominators]")

    print(
        snapshot.denominators.model_dump_json(
            indent=2
        )
    )

    print()
    print("[Observation limitations]")

    print(
        f"Observation status: "
        f"{snapshot.observation_status}"
    )

    print(
        f"Observation reasons: "
        f"{snapshot.observation_reason_codes}"
    )

    print(
        f"Physical contact verified: "
        f"{snapshot.contact_verified}"
    )

    print()
    print("[Unavailable metrics]")

    for item in snapshot.unavailable_metrics:

        print(
            f"{item.metric_name}: "
            f"{item.reason_code}"
        )

    print()
    print("[Evidence references]")

    print(f"Alignment: {snapshot.alignment_ref}")
    print(f"Quality: {snapshot.quality_ref}")
    print(f"Actual config: {snapshot.actual_config_ref}")

    # The complete snapshot is available as a JSON-compatible
    # dictionary without dropping any contract fields.

    coach_payload = snapshot.model_dump(mode="json")

    return coach_payload


# --------------------------------------------------
# 4. Entry point
# --------------------------------------------------

def main():

    store = PracticeStore(STORE_PATH)

    for name in ("clean", "mixed"):

        snapshot = read_snapshot(name, store)

        coach_payload = show_coach_input(snapshot)

        print()
        print(
            f"Complete snapshot payload: "
            f"{len(coach_payload)} fields"
        )

    print()
    print("All snapshot read examples passed.")


if __name__ == "__main__":

    main()
"""One immutable, session-scoped JSON sidecar per snapshot."""
from hashlib import sha256
from pathlib import Path

from .hand_contracts import HandEvaluationResult
from .hand_metrics import compute_hand_metrics
from .storage import StorageConflictError, StorageError


def _checked(data: bytes) -> HandEvaluationResult:
    result = HandEvaluationResult.model_validate_json(data)
    if (len({n.note_id for n in result.notes}) != len(result.notes)
            or result.unassigned_note_count != sum(n.expected_hand is None for n in result.notes)
            or any(compute_hand_metrics(result.notes, h) != getattr(result, h)
                   for h in ("left", "right"))):
        raise StorageError("HAND_METRIC_MISMATCH")
    return result


class HandEvaluationStore:
    def __init__(self, directory: Path):
        self.directory = Path(directory)

    def _path(self, snapshot_id: str, session_id: str) -> Path:
        key = sha256(repr((session_id, snapshot_id)).encode()).hexdigest()
        return self.directory / f"{key}.json"

    def get_by_snapshot(self, snapshot_id: str, *, session_id: str):
        try:
            result = _checked(self._path(snapshot_id, session_id).read_bytes())
        except FileNotFoundError:
            return None
        if result.snapshot_ref != snapshot_id or result.inputs.session_id != session_id:
            raise StorageError("HAND_STORAGE_KEY_MISMATCH")
        return result

    def save(self, result: HandEvaluationResult) -> bool:
        data = result.model_dump_json(indent=2).encode()
        checked = _checked(data)
        self.directory.mkdir(parents=True, exist_ok=True)
        path = self._path(checked.snapshot_ref, checked.inputs.session_id)
        try:
            with path.open("xb") as output:
                output.write(data)
        except FileExistsError:
            if _checked(path.read_bytes()) != checked:
                raise StorageConflictError("HAND_EVALUATION_CONFLICT")
            return False
        return True

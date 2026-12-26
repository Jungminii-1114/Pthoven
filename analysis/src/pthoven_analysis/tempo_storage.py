"""Immutable session-scoped tempo JSON, checked against its interval evidence."""
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile

from .storage import StorageConflictError, StorageError
from .tempo_contracts import TempoEvaluationResult
from .tempo_metrics import compute_tempo_metrics


def _checked(data: bytes) -> TempoEvaluationResult:
    result = TempoEvaluationResult.model_validate_json(data)
    metrics = result.metrics
    if metrics != compute_tempo_metrics(metrics.target_bpm, metrics.expected_onset_group_count,
                                        result.intervals, result.policy):
        raise StorageError("TEMPO_METRIC_MISMATCH")
    return result


class TempoEvaluationStore:
    def __init__(self, directory: Path):
        self.directory = Path(directory)

    def _path(self, snapshot_id: str, session_id: str) -> Path:
        key = sha256(repr((session_id, snapshot_id)).encode()).hexdigest()
        return self.directory / f"tempo-{key}.json"

    def get_by_snapshot(self, snapshot_id: str, *, session_id: str) -> TempoEvaluationResult | None:
        try:
            result = _checked(self._path(snapshot_id, session_id).read_bytes())
        except FileNotFoundError:
            return None
        if result.snapshot_ref != snapshot_id or result.session_id != session_id:
            raise StorageError("TEMPO_STORAGE_KEY_MISMATCH")
        return result

    def save(self, result: TempoEvaluationResult) -> bool:
        data = result.model_dump_json(indent=2).encode()
        checked = _checked(data)
        self.directory.mkdir(parents=True, exist_ok=True)
        path = self._path(checked.snapshot_ref, checked.session_id)
        # Publish a complete file without overwriting a concurrent writer.
        with NamedTemporaryFile(dir=self.directory, delete=False) as tmp:
            temp = Path(tmp.name)
        try:
            temp.write_bytes(data)
            path.hardlink_to(temp)
        except FileExistsError:
            if _checked(path.read_bytes()) != checked:
                raise StorageConflictError("TEMPO_EVALUATION_CONFLICT")
            return False
        finally:
            temp.unlink(missing_ok=True)
        return True

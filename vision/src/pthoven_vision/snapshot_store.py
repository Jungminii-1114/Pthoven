"""Read-only JSONL implementation of the DH PracticeStore query interface."""
from __future__ import annotations

import json
from pathlib import Path

from .analysis_adapter import adapt_analysis_input


class SnapshotReadError(RuntimeError):
    pass


def as_json(value):
    """Accept either DH Pydantic contracts or detached JSON dictionaries."""
    if value is None:
        return None
    return value.model_dump(mode='json') if hasattr(value, 'model_dump') else value


class JsonlSnapshotStore:
    """No writes. A missing file is a read failure, not an empty history.

    Replace with pthoven_analysis.storage.PracticeStore when that package is
    installed; both expose the five methods consumed by tools.py.
    """
    def __init__(self, path):
        self.path = Path(path)

    def _records(self):
        try:
            rows = []
            ids, versions, artifacts = set(), set(), {}
            for line in self.path.read_text(encoding='utf-8').splitlines():
                row = json.loads(line)
                s = row['snapshot']
                adapt_analysis_input(s, row)
                version = (s['session_id'], s['state_version'])
                if s['snapshot_id'] in ids or version in versions:
                    raise ValueError('Duplicate snapshot identity or state version')
                ids.add(s['snapshot_id'])
                versions.add(version)
                for kind, key in [('alignment', 'alignment_id'), ('quality', 'quality_id')]:
                    artifact = row[kind]
                    ref = (kind, artifact[key])
                    if ref in artifacts and artifacts[ref] != artifact:
                        raise ValueError('Immutable artifact conflict')
                    artifacts[ref] = artifact
                rows.append(row)
            return rows
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise SnapshotReadError('SNAPSHOT_STORE_READ_FAILED') from exc

    def list_snapshots(self, session_id):
        return sorted((r['snapshot'] for r in self._records() if r['snapshot']['session_id'] == session_id),
                      key=lambda s: s['state_version'])

    def latest_snapshot(self, session_id):
        rows = self.list_snapshots(session_id)
        return rows[-1] if rows else None

    def get_snapshot(self, snapshot_id, *, session_id):
        return next((s for s in self.list_snapshots(session_id) if s['snapshot_id'] == snapshot_id), None)

    def get_alignment(self, alignment_id, *, session_id):
        return next((r['alignment'] for r in self._records() if r['snapshot']['session_id'] == session_id
                     and r['alignment']['alignment_id'] == alignment_id), None)

    def get_quality(self, quality_id, *, session_id):
        return next((r['quality'] for r in self._records() if r['snapshot']['session_id'] == session_id
                     and r['quality']['quality_id'] == quality_id), None)

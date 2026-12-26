"""Read DH practice-snapshot.v1 artifacts without importing the analysis package.

The B4 projection references materialized Evidence, not unresolved raw event IDs.
The untouched B3 snapshot (including those IDs) remains in snapshot Evidence.
Live control state, action policy and intervention history must come from callers.
"""
from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from pathlib import Path

from .coaching_contracts import Evidence, PracticeSnapshot


@dataclass
class AnalysisInput:
    snapshot: PracticeSnapshot
    evidence: dict[str, Evidence]


def load_analysis_input(snapshot_path, records_path=None):
    """Load one independent attempt; optionally resolve its alignment and quality.

    Missing records are errors when a records path is explicitly supplied. Without
    records, unknown intervals are unavailable; [] must not be read as no gaps.
    """
    source = json.loads(Path(snapshot_path).read_text(encoding='utf-8'))
    if source.get('schema_version') != 'practice-snapshot.v1':
        raise ValueError('Unsupported analysis snapshot schema')
    record = None
    if records_path is not None:
        matches = []
        for line in Path(records_path).read_text(encoding='utf-8').splitlines():
            if not line.strip():
                continue
            candidate = json.loads(line)
            if candidate.get('snapshot', {}).get('snapshot_id') == source['snapshot_id']:
                matches.append(candidate)
        if len(matches) != 1:
            raise ValueError('Expected exactly one matching practice record')
        record = matches[0]
        if record.get('schema_version') != 'practice-record.v1' or record['snapshot'] != source:
            raise ValueError('Practice record snapshot mismatch')

    return adapt_analysis_input(source, record)


def adapt_analysis_input(source, record=None):
    """Project detached store dictionaries using the same checks as file input."""
    if source.get('schema_version') != 'practice-snapshot.v1':
        raise ValueError('Unsupported analysis snapshot schema')
    if record is not None and (record.get('schema_version') != 'practice-record.v1' or record['snapshot'] != source):
        raise ValueError('Practice record snapshot mismatch')
    fields = set(PracticeSnapshot.model_fields) - {'unknown_intervals', 'evidence_refs'}
    projection = {name: copy.deepcopy(source[name]) for name in fields}
    quality = record['quality'] if record else None
    alignment = record['alignment'] if record else None
    if record:
        for artifact, ref_field, id_field in [(quality, 'quality_ref', 'quality_id'),
                                             (alignment, 'alignment_ref', 'alignment_id')]:
            if artifact[id_field] != source[ref_field]:
                raise ValueError('Practice artifact reference mismatch')
            for name in ('session_id', 'attempt_id', 'clock_id', 'calibration_version',
                         'geometry_version', 'command_epoch', 'contact_verified'):
                if artifact[name] != source[name]:
                    raise ValueError('Practice artifact scope mismatch: ' + name)
        if (alignment['exercise_ref'] != source['exercise_ref'] or
                alignment['actual_config'] != source['actual_config'] or
                alignment['quality_ref'] != source['quality_ref'] or
                quality['config_version'] != source['actual_config']['config_version'] or
                quality['quality_state'] != source['observation_status']):
            raise ValueError('Practice artifact configuration mismatch')
    projection['unknown_intervals'] = copy.deepcopy(quality['unknown_intervals']) if quality else []
    projection['evidence_refs'] = [source['snapshot_id']]
    if record:
        projection['evidence_refs'] += [source['alignment_ref'], source['quality_ref']]
    snapshot = PracticeSnapshot.model_validate(projection)

    values = {}
    for metric in source['metric_evidence']:
        name = metric['metric_name']
        if name in values or name not in source['metrics'] or metric['value'] != source['metrics'][name]:
            raise ValueError('Metric evidence mismatch: ' + name)
        values[name] = {'value': metric['value'], 'unit': metric['unit']}
    if set(values) != set(source['metrics']):
        raise ValueError('Incomplete metric evidence')
    values['source_snapshot'] = {'value': copy.deepcopy(source), 'unit': None}
    values['unknown_intervals_available'] = {'value': record is not None, 'unit': None}

    def evidence(ref, kind, data):
        return Evidence(evidence_ref=ref, session_id=snapshot.session_id,
            attempt_id=snapshot.attempt_id, exercise_ref=snapshot.exercise_ref,
            versions=snapshot.versions(), kind=kind, values=data)

    index = {snapshot.snapshot_id: evidence(snapshot.snapshot_id, 'analysis_snapshot', values)}
    if record:
        for ref, kind, data in [(source['alignment_ref'], 'alignment', alignment),
                                 (source['quality_ref'], 'observation_quality', quality)]:
            index[ref] = evidence(ref, kind, {k: {'value': copy.deepcopy(v), 'unit': None}
                                            for k, v in data.items()})
    return AnalysisInput(snapshot, index)

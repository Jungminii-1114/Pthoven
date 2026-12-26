"""T-01..T-04 store readers registered with the B4 Evidence transport.

The store may be DH PracticeStore or JsonlSnapshotStore. Historical artifacts keep
their own identity/configuration inside values; the envelope binds the query to
the current coaching decision, as required by the B4 read-tool dispatcher.
"""
from __future__ import annotations

import copy
import hashlib
import json
import time

from .analysis_adapter import adapt_analysis_input
from .coaching import ContractViolation, Tool, dump, validate_tool_arguments
from .coaching_contracts import Evidence
from .contracts import result
from .snapshot_store import as_json


def schema(properties, required=()):
    return dict(type='object', properties=properties, required=list(required), additionalProperties=False)


ATTEMPT = {'type': 'string', 'minLength': 1}
INDEX = {'type': 'integer', 'minimum': 0}
TIME = {'type': 'number', 'minimum': 0}
SCHEMAS = {
    'get_practice_state': schema({}),
    'get_segment_evidence': schema({'attempt_id': ATTEMPT, 'start_index': INDEX, 'end_index': INDEX},
                                   ('attempt_id', 'start_index', 'end_index')),
    'get_tracking_summary': schema({'attempt_id': ATTEMPT, 'start_ms': TIME, 'end_ms': TIME},
                                  ('attempt_id', 'start_ms', 'end_ms')),
    'get_attempt_history': schema({'limit': {'type': 'integer', 'minimum': 1, 'maximum': 20, 'default': 5},
        'scope': {'type': 'string', 'enum': ['same_range', 'same_exercise', 'session'], 'default': 'same_range'}}),
}


class Unavailable(Exception):
    pass


class SnapshotTools:
    def __init__(self, store, current_state, intervention_reader=None):
        self.store = store
        self.current_state = current_state
        # Optional confirmed execution store: (ref, session_id=...) -> lifecycle record.
        self.intervention_reader = intervention_reader

    def tools(self):
        return [Tool(name, 'read', copy.deepcopy(parameters),
                     lambda args, _name=name, **kwargs: self.read(_name, args, **kwargs))
                for name, parameters in SCHEMAS.items()]

    def _bound(self, bound):
        source = as_json(self.store.get_snapshot(bound.snapshot_id, session_id=bound.session_id))
        if source is None:
            raise Unavailable('SNAPSHOT_UNAVAILABLE')
        projected = adapt_analysis_input(source).snapshot
        for key in set(type(projected).model_fields) - {'evidence_refs', 'unknown_intervals'}:
            if getattr(projected, key) != getattr(bound, key):
                raise ContractViolation('STALE_CONTEXT')
        return source

    def _attempt(self, bound, attempt_id):
        rows = [as_json(s) for s in self.store.list_snapshots(bound['session_id'])]
        candidates = [s for s in rows if s['attempt_id'] == attempt_id and
            s['state_version'] <= bound['state_version'] and s['exercise_ref'] == bound['exercise_ref']
            and s['input_source'] == bound['input_source']]
        if any(s['session_id'] != bound['session_id'] for s in candidates):
            raise ContractViolation('SESSION_SCOPE_VIOLATION')
        if not candidates:
            raise ContractViolation('ATTEMPT_SCOPE_VIOLATION')
        return max(candidates, key=lambda s: s['state_version'])

    def read(self, name, args, *, snapshot, timeout_ms):
        diag = {'validate_query': {'status': 'skipped'}, 'read_snapshot_store': {'status': 'skipped'}}
        started = time.monotonic()
        step = 'validate_query'
        try:
            validate_tool_arguments(args, SCHEMAS[name])
            if timeout_ms <= 0:
                raise ContractViolation('READ_TIMEOUT')
            diag[step] = {'status': 'success'}
            step = 'read_snapshot_store'
            source = self._bound(snapshot)
            values = getattr(self, name)(args, source)
            if (time.monotonic() - started) * 1000 >= timeout_ms:
                raise ContractViolation('READ_TIMEOUT')
            values['query_snapshot_ref'] = source['snapshot_id']
            values['query_state_version'] = source['state_version']
            # Content-derived IDs allow changed freshness on repeated reads without
            # violating immutable Evidence IDs. Inputs are included in the digest.
            encoded = json.dumps([name, args, source['snapshot_id'], values], sort_keys=True, allow_nan=False)
            ref = 'read-' + hashlib.sha256(encoded.encode()).hexdigest()
            e = Evidence(evidence_ref=ref, session_id=snapshot.session_id, attempt_id=snapshot.attempt_id,
                exercise_ref=snapshot.exercise_ref, versions=snapshot.versions(), kind=name,
                values={k: {'value': copy.deepcopy(v), 'unit': None} for k, v in values.items()})
            diag[step] = {'status': 'success', 'snapshot_ref': source['snapshot_id']}
            return result(dump(e), 'result_available', diagnostics=diag)
        except Unavailable as exc:
            diag[step] = {'status': 'success', 'reason': str(exc)}
            return result(None, str(exc).lower(), diagnostics=diag)
        except ContractViolation as exc:
            diag[step] = {'status': 'failed', 'error_code': str(exc), 'retryable': False}
            return result(None, 'query_rejected', status='error', diagnostics=diag)
        except Exception as exc:
            diag[step] = {'status': 'failed', 'error_code': 'HISTORY_READ_FAILED' if name == 'get_attempt_history'
                          else 'STORE_READ_FAILED', 'reason': type(exc).__name__, 'retryable': True}
            return result(None, 'read_failed', status='error', diagnostics=diag)

    def get_practice_state(self, args, s):
        live = self.current_state()
        if live.session_id != s['session_id']:
            raise ContractViolation('SESSION_SCOPE_VIOLATION')
        latest = as_json(self.store.latest_snapshot(s['session_id']))
        projected = adapt_analysis_input(s).snapshot
        current = (live.attempt_id == s['attempt_id'] and live.exercise_ref == s['exercise_ref'] and
                   live.clock_id == s['clock_id'] and live.versions == projected.versions() and
                   live.actual_config == projected.actual_config and live.phase not in {'closed', 'finished'})
        return dict(snapshot=s, session_phase=live.phase, live_actual_config=dump(live.actual_config),
                    live_versions=dump(live.versions), is_latest=latest is not None and
                    latest['snapshot_id'] == s['snapshot_id'], freshness='current' if current else 'stale',
                    pending_settings_included=False)

    def get_segment_evidence(self, args, bound):
        s = self._attempt(bound, args['attempt_id'])
        start, end = args['start_index'], args['end_index']
        config = s['actual_config']
        if not config['start_index'] <= start <= end <= config['end_index']:
            raise ContractViolation('INVALID_SCORE_RANGE')
        a = as_json(self.store.get_alignment(s['alignment_ref'], session_id=s['session_id']))
        q = as_json(self.store.get_quality(s['quality_ref'], session_id=s['session_id']))
        if a is None or q is None:
            raise Unavailable('ALIGNMENT_UNAVAILABLE' if a is None else 'QUALITY_UNAVAILABLE')
        adapt_analysis_input(s, dict(schema_version='practice-record.v1', snapshot=s, alignment=a, quality=q))
        pairs = [p for p in a['pairs'] if p['target'] is not None and start <= p['target']['note_index'] <= end]
        if {p['target']['note_index'] for p in pairs} != set(range(start, end + 1)):
            raise ContractViolation('EVIDENCE_MISMATCH')
        begin = min(p['target']['expected_onset_ms'] for p in pairs)
        finish = max(p['target']['expected_offset_ms'] for p in pairs)
        extras = [p for p in a['pairs'] if p['target'] is None and p['classification'] == 'extra' and
                  p['event'] is not None and begin <= p['event']['t_ms'] < finish]
        counts = {k + '_count': sum(p['classification'] == k for p in pairs)
                  for k in ('matched', 'wrong', 'missed', 'unknown')}
        return dict(source_snapshot_ref=s['snapshot_id'], source_attempt_id=s['attempt_id'],
            source_versions=dump(adapt_analysis_input(s).snapshot.versions()),
            range={'start_index': start, 'end_index': end}, pairs=pairs + extras,
            evaluable_count=len(pairs) - counts['unknown_count'], excluded_count=counts['unknown_count'],
            extra_count=len(extras), extra_assignment='event_onset_in_target_time_window',
            extra_window={'start_ms': begin, 'end_ms': finish}, input_source=s['input_source'],
            contact_verified=False, alignment_ref=s['alignment_ref'], quality_ref=s['quality_ref'], **counts)

    def get_tracking_summary(self, args, bound):
        s = self._attempt(bound, args['attempt_id'])
        start, end = args['start_ms'], args['end_ms']
        if not s['start_ms'] <= start < end <= s['end_ms']:
            raise ContractViolation('INVALID_TIME_RANGE')
        q = as_json(self.store.get_quality(s['quality_ref'], session_id=s['session_id']))
        if q is None:
            raise Unavailable('QUALITY_UNAVAILABLE')
        if any(q[k] != s[k] for k in ('session_id', 'attempt_id', 'clock_id', 'command_epoch',
                                     'calibration_version', 'geometry_version')) or q['quality_id'] != s['quality_ref'] or q['config_version'] != s['actual_config']['config_version']:
            raise ContractViolation('CLOCK_SCOPE_MISMATCH')
        def clipped(items):
            return [{**copy.deepcopy(i), 'start_ms': max(start, i['start_ms']),
                     'end_ms': min(end, i['end_ms'] if i['end_ms'] is not None else end)}
                    for i in items if i['start_ms'] < end and (i['end_ms'] is None or i['end_ms'] > start)]
        full = start == s['start_ms'] and end == s['end_ms']
        return dict(source_snapshot_ref=s['snapshot_id'], source_attempt_id=s['attempt_id'], clock_id=s['clock_id'],
            window={'start_ms': start, 'end_ms': end}, unknown_intervals=clipped(q['unknown_intervals']),
            usable_intervals=clipped(q['usable_intervals']), quality_ref=s['quality_ref'],
            quality_state=q['quality_state'], quality_policy_version=q['policy_version'],
            reason_codes=q['reason_codes'], denominators=q['denominators'] if full else None,
            denominator_unavailable_reason=None if full else 'SUBWINDOW_FRAME_COUNTS_UNAVAILABLE',
            last_new_frame_age_ms=None, frame_age_unavailable_reason='NO_LIVE_FRAME_TIMESTAMP', contact_verified=False)

    def get_attempt_history(self, args, bound):
        rows = [as_json(s) for s in self.store.list_snapshots(bound['session_id'])]
        scope, limit = args.get('scope', 'same_range'), args.get('limit', 5)
        selected = {}
        for s in sorted(rows, key=lambda s: s['state_version'], reverse=True):
            if s['session_id'] != bound['session_id']:
                raise ContractViolation('HISTORY_SCOPE_VIOLATION')
            if s['state_version'] >= bound['state_version'] or s['attempt_id'] == bound['attempt_id']:
                continue
            if scope != 'session' and s['exercise_ref'] != bound['exercise_ref']:
                continue
            if scope == 'same_range' and any(s['actual_config'][k] != bound['actual_config'][k] for k in ('start_index', 'end_index')):
                continue
            selected.setdefault(s['attempt_id'], s)
        items = []
        for s in list(selected.values())[:limit]:
            interventions = []
            for ref in s['intervention_refs']:
                record = as_json(self.intervention_reader(ref, session_id=s['session_id'])) if self.intervention_reader else None
                if record is not None and (record.get('session_id', s['session_id']) != s['session_id'] or
                                          record.get('intervention_id', ref) != ref):
                    raise ContractViolation('HISTORY_SCOPE_VIOLATION')
                if record is not None and record.get('lifecycle') not in {
                        'confirmed_applied', 'confirmed_not_applied', 'reconciliation_required'}:
                    raise ContractViolation('INVALID_INTERVENTION_LIFECYCLE')
                interventions.append({'intervention_ref': ref, 'record': record,
                                      'availability': 'available' if record else 'unavailable'})
            items.append({k: copy.deepcopy(s[k]) for k in ('attempt_id', 'snapshot_id', 'state_version',
                'exercise_ref', 'input_source', 'actual_config', 'metrics', 'denominators', 'intervention_refs')})
            items[-1]['interventions'] = interventions
        return dict(items=items, returned_count=len(items), order='newest_first',
                    truncated=len(selected) > limit, scope=scope)

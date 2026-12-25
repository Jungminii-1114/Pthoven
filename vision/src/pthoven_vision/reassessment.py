"""Durable B6 event admission and B4 invocation; no B5 execution or HTTP routes."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading

from .coaching import ContractViolation, dump, run_b04
from .coaching_contracts import Evidence, ReassessmentEvent
from .contracts import result
from .snapshot_store import as_json


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)


class ReviewInbox:
    """Persist one model admission per semantic review across runtime instances.

    A processing row after a crash has an uncertain outcome and is never replayed
    automatically. Inspect/reconcile it with the coordinator before retrying.
    Pending rows were not admitted and may be redelivered at the next boundary.
    """
    def __init__(self, path):
        self.lock = threading.RLock()
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.execute('''CREATE TABLE IF NOT EXISTS reviews (
            review_key TEXT PRIMARY KEY, session_id TEXT NOT NULL, body TEXT NOT NULL,
            event TEXT NOT NULL, state TEXT NOT NULL, result TEXT)''')
        self.db.execute('''CREATE TABLE IF NOT EXISTS review_ids (
            session_id TEXT, event_id TEXT, review_key TEXT NOT NULL,
            PRIMARY KEY(session_id,event_id))''')
        self.db.execute("CREATE UNIQUE INDEX IF NOT EXISTS one_active_review ON reviews(session_id) WHERE state='processing'")
        self.db.commit()

    def close(self):
        self.db.close()

    def claim(self, event):
        data = dump(event)
        body = {k: v for k, v in data.items() if k != 'event_id'}
        identity = [data[k] for k in ('session_id', 'snapshot_ref', 'state_version', 'command_epoch',
                                     'comparison_ref', 'intervention_ref', 'event_type')]
        key = hashlib.sha256(canonical(identity).encode()).hexdigest()
        with self.lock, self.db:
            self.db.execute('BEGIN IMMEDIATE')
            old_id = self.db.execute('SELECT review_key FROM review_ids WHERE session_id=? AND event_id=?',
                                    (event.session_id, event.event_id)).fetchone()
            if old_id and old_id[0] != key:
                raise ContractViolation('REVIEW_EVENT_ID_CONFLICT')
            row = self.db.execute('SELECT body,event,state,result FROM reviews WHERE review_key=?', (key,)).fetchone()
            if row and row[0] != canonical(body):
                raise ContractViolation('REVIEW_PAYLOAD_CONFLICT')
            if not row:
                self.db.execute('INSERT INTO reviews VALUES (?,?,?,?,?,NULL)',
                                (key, event.session_id, canonical(body), canonical(data), 'pending'))
                row = (canonical(body), canonical(data), 'pending', None)
            self.db.execute('INSERT OR IGNORE INTO review_ids VALUES (?,?,?)', (event.session_id, event.event_id, key))
            if row[2] != 'pending':
                return key, row[2], json.loads(row[3]) if row[3] else None, json.loads(row[1])
            if self.db.execute("SELECT 1 FROM reviews WHERE session_id=? AND state='processing'", (event.session_id,)).fetchone():
                return key, 'busy', None, json.loads(row[1])
            self.db.execute("UPDATE reviews SET state='processing' WHERE review_key=?", (key,))
            return key, 'claimed', None, json.loads(row[1])

    def finish(self, key, response, *, pending=False):
        with self.lock, self.db:
            self.db.execute('UPDATE reviews SET state=?,result=? WHERE review_key=?',
                            ('pending' if pending else 'completed', canonical(response), key))

    def pending(self, session_id):
        with self.lock:
            return [json.loads(r[0]) for r in self.db.execute(
                "SELECT event FROM reviews WHERE session_id=? AND state='pending' ORDER BY rowid", (session_id,))]


def receive_reassessment(request, context, inbox, store):
    """Receive trusted internal B6 JSON, invoke B4 once, return NodeResult.

    The caller supplies the real runtime and execution state. Both ready and
    deferred events are evidence for agent review, never automatic changes.
    """
    key = None
    try:
        event = ReassessmentEvent.model_validate(request)
        if event.session_id != context.snapshot.session_id:
            raise ContractViolation('REVIEW_SESSION_MISMATCH')
        key, state, previous, canonical_event = inbox.claim(event)
        if state == 'completed':
            return result({'previous_result': previous}, 'suppressed_duplicate')
        if state == 'processing':
            return result(None, 'review_in_progress_or_uncertain')
        if state == 'busy':
            return result(None, 'wait_for_boundary')
        event = ReassessmentEvent.model_validate(canonical_event)
        s = context.snapshot
        source = as_json(store.get_snapshot(event.snapshot_ref, session_id=event.session_id))
        baseline = as_json(store.get_snapshot(event.baseline_snapshot_ref, session_id=event.session_id))
        latest = as_json(store.latest_snapshot(event.session_id))
        if source is None or baseline is None or latest is None:
            response = result(None, 'review_evidence_unavailable')
            inbox.finish(key, response, pending=True)
            return response
        if (source['snapshot_id'] != s.snapshot_id or event.state_version != s.state_version or
                source['state_version'] != event.state_version or event.command_epoch != s.command_epoch or
                source['command_epoch'] != event.command_epoch or latest['snapshot_id'] != event.snapshot_ref or
                source['session_id'] != event.session_id or baseline['session_id'] != event.session_id or
                source['exercise_ref'] != s.exercise_ref or baseline['exercise_ref'] != s.exercise_ref or
                baseline['state_version'] >= source['state_version']):
            raise ContractViolation('STALE_REVIEW_EVENT')
        bound = dump(s)
        if any(source.get(name) != bound[name] for name in set(type(s).model_fields) - {'evidence_refs', 'unknown_intervals'}):
            raise ContractViolation('REVIEW_SNAPSHOT_MISMATCH')
        with context.trigger_lock:
            context.check_live()
            if context.active_request or context.pending_command():
                response = result(None, 'wait_for_boundary')
                inbox.finish(key, response, pending=True)
                return response
            # A comparison reference proves no numerical delta. Preserve exactly
            # what B6 sent and do not manufacture comparison or application data.
            ref = 'review-' + key
            evidence = Evidence(evidence_ref=ref, session_id=s.session_id, attempt_id=s.attempt_id,
                exercise_ref=s.exercise_ref, versions=s.versions(), kind='reassessment_event',
                values={k: {'value': v, 'unit': None} for k, v in canonical_event.items()})
            if ref in context.evidence and context.evidence[ref] != evidence:
                raise ContractViolation('REVIEW_EVIDENCE_CONFLICT')
            context.evidence[ref] = evidence
            if ref not in s.evidence_refs:
                s.evidence_refs.append(ref)
            trigger = dict(trigger_id=ref, kind='reevaluation', session_id=s.session_id,
                attempt_id=s.attempt_id, clock_id=s.clock_id, t_ms=source['end_ms'], review_ref=ref)
            response = run_b04(trigger, context)
        inbox.finish(key, response, pending=response['outcome'] in {'wait_for_boundary', 'budget_exhausted'})
        return response
    except (ValueError, ContractViolation) as exc:
        response = result(None, 'review_rejected', status='error', diagnostics={
            'receive_reassessment': {'status': 'failed', 'error_code': str(exc), 'retryable': False}})
        if key is not None:
            inbox.finish(key, response)
        return response
    except Exception as exc:
        # Never put a claimed event back on the queue after an unknown exception:
        # execution may have started. Durable processing state prevents replay.
        return result(None, 'review_receive_failed', status='error', diagnostics={
            'receive_reassessment': {'status': 'failed', 'error_code': type(exc).__name__, 'retryable': False}})

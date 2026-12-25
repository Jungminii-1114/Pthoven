"""Durable admission scenarios; event comparisons here are synthetic fixtures."""
import copy
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import threading
import unittest

from pthoven_vision.coaching import dump
from pthoven_vision.reassessment import ReviewInbox, receive_reassessment
from test_coaching import fixture, scripted


def setup_review():
    ctx, live, clock, _ = fixture()
    scripted(ctx, [])
    source = {**dump(ctx.snapshot), 'end_ms': 100}
    baseline = {**copy.deepcopy(source), 'snapshot_id': 'before', 'state_version': 0, 'attempt_id': 'before-attempt'}
    class Store:
        def get_snapshot(self, ref, *, session_id):
            return next((s for s in (baseline, source) if s['snapshot_id'] == ref and s['session_id'] == session_id), None)
        def latest_snapshot(self, session_id): return source
    event = dict(schema_version='reassessment-event.v1', event_id='review1', event_type='intervention_review_ready',
        session_id='s1', command_epoch=1, snapshot_ref='snap1', baseline_snapshot_ref='before', state_version=1,
        intervention_ref='intervention1', comparison_ref='comparison1', source='B-06', target='B-04',
        reason_codes=['CRITERION_REACHED'], evidence_refs=['comparison1', 'intervention1'],
        requires_agent_review=True, automatic_action_allowed=False)
    return ctx, live, clock, Store(), event


class ReassessmentTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'reviews.sqlite'
        self.inbox = ReviewInbox(self.path)
        self.addCleanup(self.temp.cleanup)
        self.addCleanup(self.inbox.close)

    def test_wire_event_reaches_context_and_no_commands_are_issued(self):
        ctx, _, _, store, event = setup_review()
        out = receive_reassessment(event, ctx, self.inbox, store)
        self.assertEqual(out['outcome'], 'validated', out)
        self.assertEqual(out['data']['change_set'], [])
        evidence = [e for e in ctx.coach_context.evidence if e.kind == 'reassessment_event'][0]
        self.assertEqual(evidence.values['comparison_ref']['value'], 'comparison1')
        self.assertEqual(evidence.values['automatic_action_allowed']['value'], False)

    def test_duplicates_and_new_transport_ids_are_suppressed_after_reopen(self):
        ctx, _, _, store, event = setup_review()
        self.assertEqual(receive_reassessment(event, ctx, self.inbox, store)['outcome'], 'validated')
        other = ReviewInbox(self.path)
        self.addCleanup(other.close)
        ctx2, _, _, _, _ = setup_review()
        for event_id in ['review1', 'different-transport-id']:
            retry = {**event, 'event_id': event_id}
            self.assertEqual(receive_reassessment(retry, ctx2, other, store)['outcome'], 'suppressed_duplicate')
        self.assertEqual(ctx2.run_count, 0)

    def test_changed_payload_or_reused_id_is_rejected(self):
        ctx, _, _, store, event = setup_review()
        receive_reassessment(event, ctx, self.inbox, store)
        for change in [{'reason_codes': ['CHANGED']}, {'comparison_ref': 'other'}]:
            out = receive_reassessment({**event, **change}, ctx, self.inbox, store)
            self.assertEqual(out['outcome'], 'review_rejected')

    def test_busy_boundary_is_pending_and_can_be_redelivered(self):
        ctx, _, _, store, event = setup_review()
        busy = [True]
        ctx.pending_command = lambda: busy[0]
        self.assertEqual(receive_reassessment(event, ctx, self.inbox, store)['outcome'], 'wait_for_boundary')
        self.assertEqual(len(self.inbox.pending('s1')), 1)
        self.assertEqual(ctx.run_count, 0)
        busy[0] = False
        self.assertEqual(receive_reassessment(event, ctx, self.inbox, store)['outcome'], 'validated')
        self.assertEqual(self.inbox.pending('s1'), [])

    def test_scope_stale_epoch_and_out_of_order_events_do_not_call_model(self):
        for change in [{'session_id': 'foreign'}, {'command_epoch': 0}, {'state_version': 0},
                       {'baseline_snapshot_ref': 'snap1'}, {'automatic_action_allowed': True}]:
            ctx, _, _, store, event = setup_review()
            event.update(change, event_id=str(change))
            self.assertEqual(receive_reassessment(event, ctx, self.inbox, store)['outcome'], 'review_rejected')
            self.assertEqual(ctx.run_count, 0)

    def test_distinct_review_on_same_snapshot_is_not_lost(self):
        ctx, _, clock, store, event = setup_review()
        self.assertEqual(receive_reassessment(event, ctx, self.inbox, store)['outcome'], 'validated')
        clock[0] += 1
        event.update(event_id='review2', comparison_ref='comparison2')
        self.assertEqual(receive_reassessment(event, ctx, self.inbox, store)['outcome'], 'validated')
        self.assertEqual(ctx.run_count, 2)

    def test_concurrent_receivers_and_restart_do_not_replay_inflight_work(self):
        ctx, _, _, store, event = setup_review()
        ctx2, _, _, _, _ = setup_review()
        other = ReviewInbox(self.path)
        self.addCleanup(other.close)
        started, release = threading.Event(), threading.Event()
        original = ctx.model
        def slow(*args, **kwargs):
            started.set()
            if not release.wait(5): raise TimeoutError()
            return original(*args, **kwargs)
        ctx.model = slow
        with ThreadPoolExecutor(max_workers=1) as pool:
            running = pool.submit(receive_reassessment, event, ctx, self.inbox, store)
            try:
                self.assertTrue(started.wait(5))
                self.assertEqual(receive_reassessment(event, ctx2, other, store)['outcome'], 'review_in_progress_or_uncertain')
                second = {**event, 'event_id': 'next', 'comparison_ref': 'next-comparison'}
                self.assertEqual(receive_reassessment(second, ctx2, other, store)['outcome'], 'wait_for_boundary')
            finally:
                release.set()
            self.assertEqual(running.result()['outcome'], 'validated')
        self.assertEqual(ctx2.run_count, 0)

    def test_model_failure_is_terminal_for_automatic_redelivery(self):
        ctx, _, _, store, event = setup_review()
        def broken(*args, **kwargs): raise TimeoutError()
        ctx.model = broken
        self.assertEqual(receive_reassessment(event, ctx, self.inbox, store)['outcome'], 'model_unavailable')
        self.assertEqual(receive_reassessment(event, ctx, self.inbox, store)['outcome'], 'suppressed_duplicate')
        self.assertEqual(ctx.run_count, 1)

    def test_crash_after_claim_does_not_replay_after_reopen(self):
        from pthoven_vision.coaching_contracts import ReassessmentEvent
        ctx, _, _, store, event = setup_review()
        key, state, _, _ = self.inbox.claim(ReassessmentEvent.model_validate(event))
        self.assertEqual(state, 'claimed')
        other = ReviewInbox(self.path)
        self.addCleanup(other.close)
        self.assertEqual(receive_reassessment(event, ctx, other, store)['outcome'], 'review_in_progress_or_uncertain')
        self.assertEqual(ctx.run_count, 0)


if __name__ == '__main__': unittest.main()

"""T-01..T-04 integration against DH's saved practice records."""
import copy
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

from pthoven_vision.analysis_adapter import load_analysis_input
from pthoven_vision.snapshot_store import JsonlSnapshotStore
from pthoven_vision.tools import SnapshotTools
from pthoven_vision.coaching import dump
from pthoven_vision.coaching_contracts import LiveControlState

ROOT = Path(__file__).resolve().parents[2]
OUTPUTS = ROOT / 'analysis/examples/outputs'
spec = importlib.util.spec_from_file_location('dh_tools_example', ROOT / 'vision/examples/run_dh_snapshots.py')
example = importlib.util.module_from_spec(spec)
spec.loader.exec_module(example)


class StorageToolsTests(unittest.TestCase):
    def setUp(self):
        self.data = load_analysis_input(OUTPUTS / 'mixed_snapshot.json', OUTPUTS / 'practice_records.jsonl')
        s = self.data.snapshot
        self.live = LiveControlState(session_id=s.session_id, attempt_id=s.attempt_id, exercise_ref=s.exercise_ref,
            clock_id=s.clock_id, phase='running', actual_config=s.actual_config.model_copy(deep=True), versions=s.versions(),
            observation_status=s.observation_status, calibration_valid=True, user_resume_requested=False, finish_authorized=False)
        self.readers = SnapshotTools(JsonlSnapshotStore(OUTPUTS / 'practice_records.jsonl'), lambda: self.live)

    def read(self, name, args):
        return self.readers.read(name, args, snapshot=self.data.snapshot, timeout_ms=5000)

    def values(self, name, args):
        out = self.read(name, args)
        self.assertEqual(out['outcome'], 'result_available', out)
        return {k: v['value'] for k, v in out['data']['values'].items()}

    def test_all_four_readers_run_through_model_dispatch(self):
        def model(payload, **kwargs):
            if not payload['tool_results']:
                s = payload['context']['snapshot']
                calls = [('get_practice_state', {}), ('get_segment_evidence', dict(attempt_id=s['attempt_id'], start_index=0, end_index=9)),
                    ('get_tracking_summary', dict(attempt_id=s['attempt_id'], start_ms=10000, end_ms=22000)), ('get_attempt_history', {})]
                return {'tokens_used': 1, 'tool_calls': [dict(tool_call_id=str(i), name=n, arguments=a) for i, (n, a) in enumerate(calls)]}
            self.assertTrue(all(r['result']['outcome'] == 'result_available' for r in payload['tool_results']))
            reply = example.smoke_model(payload, **kwargs)
            e = payload['tool_results'][1]['result']['data']
            reply['plan']['evidence_refs'] = [e['evidence_ref']]
            reply['plan']['claims'] = [dict(evidence_ref=e['evidence_ref'], field='missed_count', value=1, unit=None)]
            return reply
        out, ctx = example.run_example('mixed', model=model)
        self.assertEqual(out['outcome'], 'validated', out)
        self.assertEqual(len([t for t in ctx.trace if t['node'] == 'S-11/tool']), 4)

    def test_segment_counts_separate_unknown_from_missed_and_locate_extras(self):
        values = self.values('get_segment_evidence', dict(attempt_id=self.data.snapshot.attempt_id, start_index=0, end_index=9))
        self.assertEqual([values[k] for k in ('evaluable_count', 'excluded_count', 'matched_count', 'wrong_count', 'missed_count', 'extra_count', 'unknown_count')],
                         [9, 1, 7, 1, 1, 1, 1])
        self.assertTrue(any(p['classification'] == 'unknown' for p in values['pairs']))

    def test_tracking_clips_gaps_and_does_not_invent_subwindow_counts(self):
        values = self.values('get_tracking_summary', dict(attempt_id=self.data.snapshot.attempt_id, start_ms=18100, end_ms=18300))
        self.assertEqual(values['unknown_intervals'][0]['start_ms'], 18100)
        self.assertEqual(values['unknown_intervals'][0]['end_ms'], 18300)
        self.assertIsNone(values['denominators'])
        self.assertIsNone(values['last_new_frame_age_ms'])
        full = self.values('get_tracking_summary', dict(attempt_id=self.data.snapshot.attempt_id, start_ms=10000, end_ms=22000))
        self.assertEqual(full['denominators']['unknown_duration_ms'], 400)

    def test_scope_range_clock_and_limit_are_rejected(self):
        for name, args in [('get_segment_evidence', dict(attempt_id='a-b03-synth-clean', start_index=0, end_index=9)),
            ('get_segment_evidence', dict(attempt_id=self.data.snapshot.attempt_id, start_index=9, end_index=0)),
            ('get_tracking_summary', dict(attempt_id=self.data.snapshot.attempt_id, start_ms=0, end_ms=22000)),
            ('get_attempt_history', {'limit': 21}), ('get_practice_state', {'session_id': 'foreign'})]:
            self.assertEqual(self.read(name, args)['status'], 'error')

    def test_history_does_not_treat_clean_as_prior_mixed_attempt(self):
        self.assertEqual(self.values('get_attempt_history', {})['items'], [])

    def test_read_failure_is_not_empty_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.readers.store = JsonlSnapshotStore(Path(tmp) / 'missing.jsonl')
            out = self.read('get_attempt_history', {})
            self.assertEqual(out['status'], 'error')
            self.assertEqual(out['diagnostics']['read_snapshot_store']['error_code'], 'HISTORY_READ_FAILED')
            p = Path(tmp) / 'corrupt.jsonl'
            p.write_text('{broken', encoding='utf-8')
            self.readers.store = JsonlSnapshotStore(p)
            self.assertEqual(self.read('get_attempt_history', {})['status'], 'error')

    def test_freshness_changes_content_id_and_keeps_bound_actual_settings(self):
        before = self.read('get_practice_state', {})
        self.live.versions.config_version += 1
        self.live.actual_config.config_version += 1
        self.live.actual_config.bpm = 55
        after = self.read('get_practice_state', {})
        self.assertNotEqual(before['data']['evidence_ref'], after['data']['evidence_ref'])
        v = after['data']['values']
        self.assertEqual(v['freshness']['value'], 'stale')
        self.assertEqual(v['snapshot']['value']['actual_config']['bpm'], 60)

    def test_history_filters_future_snapshots_and_collapses_attempts(self):
        bound = self.readers._bound(self.data.snapshot)
        bound['state_version'] = 10
        def snapshot(version, attempt, exercise=None):
            s = copy.deepcopy(bound)
            s.update(state_version=version, snapshot_id='history-' + str(version), attempt_id=attempt)
            if exercise: s['exercise_ref'] = exercise
            return s
        rows = [snapshot(2, 'old'), snapshot(3, 'old'), snapshot(4, 'recent'), snapshot(5, 'foreign-song', 'other'), snapshot(11, 'future')]
        class Store:
            def list_snapshots(self, session_id): return rows
        self.readers.store = Store()
        out = self.readers.get_attempt_history({'limit': 1}, bound)
        self.assertEqual(out['items'][0]['attempt_id'], 'recent')
        self.assertTrue(out['truncated'])
        out = self.readers.get_attempt_history({'scope': 'same_exercise'}, bound)
        self.assertEqual([s['state_version'] for s in out['items']], [4, 3])


if __name__ == '__main__': unittest.main()

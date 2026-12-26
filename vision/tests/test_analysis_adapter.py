"""Integration checks against the unmodified DH snapshot and JSONL artifacts."""
import copy
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

from pthoven_vision.analysis_adapter import load_analysis_input


ROOT = Path(__file__).resolve().parents[2]
OUTPUTS = ROOT / 'analysis/examples/outputs'
spec = importlib.util.spec_from_file_location('dh_example', ROOT / 'vision/examples/run_dh_snapshots.py')
example = importlib.util.module_from_spec(spec)
spec.loader.exec_module(example)


class AnalysisAdapterTests(unittest.TestCase):
    def test_both_independent_attempts_pass_b04(self):
        sessions = []
        for case, action in [('clean', 'keep_current'), ('mixed', 'observe_more')]:
            out, ctx = example.run_example(case)
            self.assertEqual(out['outcome'], 'validated', out)
            self.assertEqual(out['data']['change_set'], [])
            self.assertEqual([t['node'] for t in ctx.trace], ['S-09', 'S-10', 'S-11', 'S-12'])
            self.assertEqual(ctx.trace[2]['result']['data']['action'], action)
            self.assertEqual(ctx.history, [])
            sessions.append(ctx.snapshot.session_id)
        self.assertNotEqual(*sessions)

    def test_source_metadata_metrics_and_gaps_survive_context(self):
        out, ctx = example.run_example('mixed')
        self.assertEqual(out['outcome'], 'validated')
        source = json.loads((OUTPUTS / 'mixed_snapshot.json').read_text(encoding='utf-8'))
        e = ctx.coach_context.evidence[0]
        self.assertEqual(e.values['source_snapshot']['value'], source)
        self.assertEqual(ctx.coach_context.snapshot.metrics, source['metrics'])
        self.assertEqual(ctx.snapshot.metrics['missed_note_count'], 1)
        self.assertEqual(ctx.snapshot.metrics['unknown_note_count'], 1)
        self.assertIsNone(ctx.snapshot.metrics['duration_mae_ms'])
        self.assertEqual(ctx.snapshot.unknown_intervals[0]['reasons'], ['TRACKING_GAP'])
        self.assertEqual(len(ctx.coach_context.evidence), 3)
        self.assertEqual(e.values['unknown_intervals_available']['value'], True)
        self.assertEqual(ctx.snapshot.denominators['evaluable_note_count'], 9)

    def test_snapshot_only_does_not_claim_no_gaps(self):
        out, ctx = example.run_example('mixed', with_records=False)
        self.assertEqual(out['outcome'], 'validated', out)
        e = ctx.coach_context.evidence[0]
        self.assertFalse(e.values['unknown_intervals_available']['value'])
        self.assertEqual(e.values['source_snapshot']['value']['observation_reason_codes'], ['TRACKING_GAP'])

    def test_record_scope_and_metric_mismatches_are_rejected(self):
        original = json.loads((OUTPUTS / 'mixed_snapshot.json').read_text(encoding='utf-8'))
        records = [json.loads(line) for line in (OUTPUTS / 'practice_records.jsonl').read_text(encoding='utf-8').splitlines()]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'snapshot.json'
            record_path = Path(tmp) / 'records.jsonl'
            for corruption in ('session', 'version', 'snapshot', 'missing', 'duplicate', 'metric'):
                source, rows = copy.deepcopy(original), copy.deepcopy(records)
                if corruption == 'session': rows[1]['quality']['session_id'] = 'foreign'
                if corruption == 'version': rows[1]['alignment']['command_epoch'] += 1
                if corruption == 'snapshot': rows[1]['snapshot']['state_version'] += 1
                if corruption == 'missing': rows = rows[:1]
                if corruption == 'duplicate': rows.append(rows[1])
                if corruption == 'metric': source['metric_evidence'][0]['value'] = 999
                path.write_text(json.dumps(source), encoding='utf-8')
                record_path.write_text('\n'.join(json.dumps(r) for r in rows), encoding='utf-8')
                with self.assertRaises(ValueError, msg=corruption):
                    load_analysis_input(path, None if corruption == 'metric' else record_path)

    def test_null_cannot_be_claimed_as_zero(self):
        def bad_model(payload, **kwargs):
            reply = example.smoke_model(payload, **kwargs)
            reply['plan']['claims'][0]['value'] = 0
            return reply
        out, _ = example.run_example('mixed', model=bad_model)
        self.assertEqual(out['outcome'], 'rejected', out)


if __name__ == '__main__':
    unittest.main()

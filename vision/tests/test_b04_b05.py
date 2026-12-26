"""B4/B5 functional execution on DH data, with prescribed model responses.

Tests execute the node implementations and the actual S14 JavaScript. They do
not measure an LLM's decisions, camera performance, or an HTTP integration.
"""
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from pthoven_vision.coaching import ToolRegistry, dump, run_b04
from pthoven_vision.practice_commands import CommandContext, CommandJournal, run_b05, reconcile_intervention


ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('dh_b04_b05_fixture', ROOT / 'vision/examples/run_dh_snapshots.py')
example = importlib.util.module_from_spec(spec)
spec.loader.exec_module(example)


class B04B05Tests(unittest.TestCase):
    def runtime(self, case, operations, action='intervene', *, phase='running', resume=False, finish=False):
        ctx, live, trigger = example.build_example_runtime(case)
        live.phase = phase
        live.user_resume_requested = resume
        live.finish_authorized = finish
        ctx.live = live.model_copy(deep=True)
        ctx.registry = ToolRegistry.with_stage_tools(list(ctx.registry.tools.values()))
        ctx.action_policy.allowed_tools += [name for name, _ in operations]
        turns = [0]
        def model(payload, **kwargs):
            turns[0] += 1
            if turns[0] == 1:
                return {'tokens_used': 1, 'tool_calls': [dict(tool_call_id=str(i), name=name, arguments=args)
                        for i, (name, args) in enumerate(operations)]}
            reply = example.smoke_model(payload, **kwargs)
            reply['plan'].update(action=action, proposal_refs=list(ctx.proposals))
            return reply
        ctx.model = model
        return ctx, live, trigger

    def roundtrip(self, case, operations, action='intervene', **kwargs):
        ctx, live, trigger = self.runtime(case, operations, action, **kwargs)
        baseline = dump(live)
        b04 = run_b04(trigger, ctx)
        self.assertEqual(b04['outcome'], 'validated', b04)
        self.assertEqual(dump(live), baseline, 'B4 must only stage changes')
        source = ctx.evidence[ctx.snapshot.snapshot_id].values['source_snapshot']['value']
        controls_without_attempt = {'pause_practice', 'finish_practice', 'request_recalibration'}
        next_attempt = None if operations[0][0] in controls_without_attempt else ctx.snapshot.attempt_id + ':next'
        with tempfile.TemporaryDirectory() as tmp:
            journal = CommandJournal(Path(tmp) / 'commands.sqlite')
            try:
                sent = []
                commands = CommandContext(journal, ctx.action_policy, lambda: live, sent.append, lambda _: None, now=ctx.now)
                b05 = run_b05(b04['data'], commands)
                self.assertEqual(b05['outcome'], 'queued', b05)
                self.assertEqual(dump(live), baseline, 'Issuance must not project unconfirmed values')
                client = json.loads(subprocess.check_output(['node', str(ROOT / 'vision/examples/dh_command_client.mjs')],
                    input=json.dumps(dict(ticket=b05['data'], state=baseline, policy=dump(ctx.action_policy),
                        next_attempt=next_attempt, client_now_ms=source['end_ms'] + 100,
                        client_expiry_ms=source['end_ms'] + 1100)),
                    text=True, encoding='utf-8', timeout=15))
                self.assertEqual(client['applied']['outcome'], 'applied', client)
                self.assertEqual(client['commits'], 1)
                self.assertEqual(client['restored_commits'], 0)
                self.assertEqual(client['duplicate']['outcome'], 'duplicate_ack')
                confirmed = reconcile_intervention({'command_id': b05['data']['command_id'],
                                                   'observation': client['applied']['data']}, commands)
                self.assertEqual(confirmed['outcome'], 'intervention_confirmed', confirmed)
                self.assertEqual(dump(live.actual_config), client['state']['actual_config'])
                self.assertEqual(dump(live.versions), client['state']['versions'])
                self.assertEqual(live.phase, client['state']['phase'])
                self.assertEqual(confirmed['data']['effective_attempt_ref'], next_attempt)
                self.assertFalse(journal.pending(ctx.snapshot.session_id))
                return dump(live)
            finally:
                journal.close()

    def test_tempo_change(self):
        for case in ('clean', 'mixed'):
            with self.subTest(case=case):
                state = self.roundtrip(case, [('set_tempo', {'bpm': 50, 'reason': 'functional test'})])
                self.assertEqual(state['actual_config']['bpm'], 50)

    def test_practice_range_change(self):
        for case in ('clean', 'mixed'):
            with self.subTest(case=case):
                state = self.roundtrip(case, [('set_practice_range', {'start_index': 0, 'end_index': 4, 'reason': 'functional test'})])
                self.assertEqual(state['actual_config']['end_index'], 4)

    def test_hint_change(self):
        for case in ('clean', 'mixed'):
            with self.subTest(case=case):
                state = self.roundtrip(case, [('set_hint_level', {'level': 2, 'reason': 'functional test'})])
                self.assertEqual(state['actual_config']['hint_level'], 2)

    def test_all_config_changes_are_committed_once_as_one_set(self):
        operations = [('set_tempo', {'bpm': 50, 'reason': 'functional test'}),
            ('set_practice_range', {'start_index': 0, 'end_index': 4, 'reason': 'functional test'}),
            ('set_hint_level', {'level': 2, 'reason': 'functional test'})]
        state = self.roundtrip('mixed', operations)
        self.assertEqual(state['actual_config'], dict(bpm=50, start_index=0, end_index=4, hint_level=2, config_version=2))

    def test_pause(self):
        self.assertEqual(self.roundtrip('mixed', [('pause_practice', {'reason': 'functional test'})], 'pause')['phase'], 'paused')

    def test_authorized_resume(self):
        state = self.roundtrip('mixed', [('resume_practice', {'reason': 'functional test'})], 'resume', phase='paused', resume=True)
        self.assertEqual(state['phase'], 'running')

    def test_recalibration_enters_hold(self):
        state = self.roundtrip('mixed', [('request_recalibration', {'reason': 'functional test'})], 'recalibrate')
        self.assertEqual(state['phase'], 'calibrating')
        self.assertEqual(state['observation_status'], 'hold_required')
        self.assertFalse(state['calibration_valid'])

    def test_authorized_finish(self):
        state = self.roundtrip('mixed', [('finish_practice', {'reason': 'functional test'})], 'finish', finish=True)
        self.assertEqual(state['phase'], 'finished')

    def test_resume_without_real_user_intent_is_rejected(self):
        ctx, _, trigger = self.runtime('mixed', [('resume_practice', {'reason': 'user wants it'})], 'resume', phase='paused')
        out = run_b04(trigger, ctx)
        self.assertEqual(out['outcome'], 'rejected', out)
        self.assertEqual(out['diagnostics']['validate_projected_config']['error_code'], 'RESUME_NOT_AUTHORIZED')

    def test_finish_without_authorization_is_rejected(self):
        ctx, _, trigger = self.runtime('mixed', [('finish_practice', {'reason': 'functional test'})], 'finish')
        self.assertEqual(run_b04(trigger, ctx)['outcome'], 'rejected')

    def test_state_changed_between_b04_and_b05_is_rejected(self):
        ctx, live, trigger = self.runtime('mixed', [('set_tempo', {'bpm': 50, 'reason': 'functional test'})])
        plan = run_b04(trigger, ctx)['data']
        live.versions.command_epoch += 1
        journal = CommandJournal(':memory:')
        try:
            sent = []
            commands = CommandContext(journal, ctx.action_policy, lambda: live, sent.append, lambda _: None, now=ctx.now)
            out = run_b05(plan, commands)
            self.assertEqual(out['status'], 'error')
            self.assertEqual(sent, [])
            self.assertFalse(journal.pending(live.session_id))
        finally:
            journal.close()

    def test_malformed_b05_input_returns_node_result(self):
        ctx, live, _ = self.runtime('mixed', [])
        journal = CommandJournal(':memory:')
        try:
            commands = CommandContext(journal, ctx.action_policy, lambda: live, lambda _: None, lambda _: None)
            out = run_b05({'invalid': True}, commands)
            self.assertEqual(out['status'], 'error')
            self.assertEqual(out['outcome'], 'invalid_plan')
        finally:
            journal.close()


if __name__ == '__main__':
    unittest.main()

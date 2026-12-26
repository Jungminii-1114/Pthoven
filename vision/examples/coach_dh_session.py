"""Run DH -> B4 -> B5 with model responses supplied over a JSON stdin bridge.

There is no case-dependent decision, rule model or predetermined plan here.
The current chat assistant reads each request and supplies actual tool choices
and a CoachPlan. Requests/responses are saved so the experiment is inspectable.
S14 runs its real JavaScript implementation with an in-memory client adapter.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys

from run_dh_snapshots import build_example_runtime
from pthoven_vision.coaching import ToolRegistry, dump, run_b04
from pthoven_vision.practice_commands import CommandContext, CommandJournal, run_b05, reconcile_intervention


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n', encoding='utf-8', newline='\n')


class ChatBridge:
    """Manual model transport; no fabricated model usage or runtime benchmarking.

    tokens_used=0 is a transport sentinel because this chat's token meter is not
    exposed. The profile explicitly marks accounting unavailable. Therefore this
    experiment does not verify production token accounting or provider timeouts.
    """
    def __init__(self, folder):
        self.folder = folder
        self.turn = 0

    def __call__(self, payload, **kwargs):
        self.turn += 1
        save(self.folder / f'model-request-{self.turn:02}.json', payload)
        context = payload['context']
        s = context['snapshot']
        print(json.dumps(dict(model_request=self.turn, snapshot_ref=s['snapshot_id'],
            metrics=s['metrics'], denominators=s['denominators'], actual_config=s['actual_config'],
            allowed_tools=context['allowed_tool_ids'],
            tool_results=[dict(tool_call_id=t['tool_call_id'], outcome=t['result']['outcome'],
                reference=t['result']['data'].get('evidence_ref', t['result']['data'].get('proposal_id'))
                if t['result']['data'] else None) for t in payload['tool_results']],
            complete_request=str(self.folder / f'model-request-{self.turn:02}.json')),
            ensure_ascii=False), flush=True)
        line = sys.stdin.readline()
        if not line:
            raise RuntimeError('MODEL_RESPONSE_REQUIRED')
        response = json.loads(line)
        if set(response) not in ({'tool_calls'}, {'plan'}):
            raise ValueError('Expected {tool_calls:[...]} or {plan:{...}}')
        save(self.folder / f'model-response-{self.turn:02}.json', response)
        return {**response, 'tokens_used': 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--case', choices=('clean', 'mixed'), required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stdin.reconfigure(encoding='utf-8')
    bridge = ChatBridge(args.output_dir)
    # Start from only the snapshot. The model may fetch alignment, quality and
    # history through the registered T01..T04 tools when it needs them.
    ctx, live, trigger = build_example_runtime(args.case, with_records=False, model=bridge)
    ctx.registry = ToolRegistry.with_stage_tools(list(ctx.registry.tools.values()))
    ctx.action_policy.allowed_tools += ['set_practice_range', 'set_tempo', 'set_hint_level']
    ctx.run_policy.max_runs = 1
    ctx.run_policy.max_model_calls = 6
    ctx.run_policy.max_tool_calls = 8
    ctx.run_policy.total_time_ms = 600000
    ctx.run_policy.max_tokens = 1000000
    ctx.run_policy.max_context_bytes = 250000
    ctx.model_profile = dict(model_id='current-chat-assistant', transport='manual-json-stdin',
                             token_accounting='unavailable; zero is a transport sentinel')
    initial = dump(live)
    b04 = run_b04(trigger, ctx)
    record = dict(case=args.case, model_profile=ctx.model_profile, initial_live=initial,
                  b04=b04, b04_trace=ctx.trace,
                  test_boundary='Offline live state and memory client; no production API or new performance measurements')
    if b04['outcome'] == 'validated':
        sent = []
        journal = CommandJournal(args.output_dir / 'commands.sqlite')
        try:
            commands = CommandContext(journal, ctx.action_policy, lambda: live, sent.append, lambda _: None, now=ctx.now)
            b05 = run_b05(b04['data'], commands)
            record.update(b05=b05, issued_messages=sent)
            if b05['outcome'] == 'queued':
                source = ctx.evidence[ctx.snapshot.snapshot_id].values['source_snapshot']['value']
                request = dict(ticket=b05['data'], state=initial, policy=dump(ctx.action_policy),
                    next_attempt=ctx.snapshot.attempt_id + ':session-test-next',
                    client_now_ms=source['end_ms'] + 100, client_expiry_ms=source['end_ms'] + 1100)
                save(args.output_dir / 'client-request.json', request)
                client = json.loads(subprocess.check_output(['node', str(Path(__file__).with_name('dh_command_client.mjs'))],
                    input=json.dumps(request), text=True, encoding='utf-8', timeout=15))
                confirmed = reconcile_intervention(dict(command_id=b05['data']['command_id'],
                    observation=client['applied']['data']), commands)
                record.update(client=client, reconciliation=confirmed,
                    next_attempt_config=journal.effective_config(ctx.snapshot.session_id, request['next_attempt']))
        finally:
            journal.close()
    record['final_live'] = dump(live)
    save(args.output_dir / 'session-result.json', record)
    plan = next((t['result']['data'] for t in reversed(ctx.trace) if t['node'] == 'S-11'), None)
    print(json.dumps(dict(case=args.case, b04=b04['outcome'], plan=plan,
        b05=record.get('b05', {}).get('outcome'), s15=record.get('reconciliation', {}).get('outcome'),
        final_config=dump(live.actual_config), result_path=str(args.output_dir / 'session-result.json')),
        ensure_ascii=False), flush=True)
    return 0 if b04['outcome'] == 'validated' and record.get('b05', {}).get('status') == 'success' and (
        not b04['data']['change_set'] or record.get('reconciliation', {}).get('outcome') == 'intervention_confirmed') else 1


if __name__ == '__main__':
    raise SystemExit(main())

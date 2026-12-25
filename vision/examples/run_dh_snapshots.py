"""Offline B3 -> B4 smoke example. No provider calls or B5 commands.

Run from repository root with PYTHONPATH=vision/src. All control state and policy
below are synthetic and must be replaced by coordinator-owned values in service.
"""
import json
from pathlib import Path

from pthoven_vision.analysis_adapter import load_analysis_input
from pthoven_vision.coaching import CoachRuntime, ToolRegistry, dump, run_b04
from pthoven_vision.coaching_contracts import ActionPolicy, LiveControlState, RunPolicy
from pthoven_vision.snapshot_store import JsonlSnapshotStore
from pthoven_vision.tools import SnapshotTools


OUTPUTS = Path(__file__).resolve().parents[2] / 'analysis/examples/outputs'


def smoke_model(payload, **kwargs):
    """Scripted fixture assertion, not a validated teaching strategy or real LLM."""
    s = payload['context']['snapshot']
    m = s['metrics']
    action = 'observe_more' if any(m[k] for k in
        ('wrong_note_count', 'missed_note_count', 'extra_note_count', 'unknown_note_count')) else 'keep_current'
    return {'tokens_used': 1, 'plan': dict(
        decision_id=s['snapshot_id'] + ':smoke', snapshot_ref=s['snapshot_id'],
        evidence_refs=[s['snapshot_id']], action=action, proposal_refs=[],
        rationale={'observation': 'Independent synthetic attempt metrics',
                   'hypothesis': '', 'reason': 'Offline input integration check'},
        review_criteria=[{'metric': 'evaluable_note_count', 'next_attempt': True}],
        user_message='Keep observing virtual input; no intervention effect inferred.',
        claims=[dict(evidence_ref=s['snapshot_id'], field='duration_mae_ms', value=None, unit='ms')])}


def build_example_runtime(case, *, with_records=True, model=smoke_model):
    """Prepare the offline boundary without running nodes, for repeatable checks."""
    data = load_analysis_input(OUTPUTS / f'{case}_snapshot.json',
        OUTPUTS / 'practice_records.jsonl' if with_records else None)
    s = data.snapshot
    live = LiveControlState(session_id=s.session_id, attempt_id=s.attempt_id,
        exercise_ref=s.exercise_ref, clock_id=s.clock_id, phase='running',
        actual_config=s.actual_config, versions=s.versions(),
        observation_status=s.observation_status, calibration_valid=True,
        user_resume_requested=False, finish_authorized=False)
    readers = SnapshotTools(JsonlSnapshotStore(OUTPUTS / 'practice_records.jsonl'), lambda: live).tools()
    ctx = CoachRuntime(snapshot=s, live=live,
        run_policy=RunPolicy(policy_version='offline-smoke-only', cooldown_ms=0, max_runs=1,
            max_model_calls=2, max_tool_calls=4, max_tokens=1000, max_context_bytes=250000,
            max_tool_result_bytes=50000, total_time_ms=5000, max_revisions=0),
        action_policy=ActionPolicy(policy_version='offline-smoke-only', allowed_tools=[t.tool_id for t in readers],
            min_bpm=30, max_bpm=120, max_bpm_delta=10,
            note_count=s.actual_config.end_index + 1, hint_levels=[0, 1, 2],
            command_ttl_ms=1000, ack_timeout_ms=200, apply_at='next_segment'),
        registry=ToolRegistry(readers), evidence=data.evidence, history=[], model=model,
        model_profile={'model_id': 'scripted-smoke', 'revision': 'v1'}, current_state=lambda: live)
    trigger = dict(trigger_id=s.snapshot_id + ':segment_end', kind='segment_end',
        session_id=s.session_id, attempt_id=s.attempt_id, clock_id=s.clock_id,
        t_ms=data.evidence[s.snapshot_id].values['source_snapshot']['value']['end_ms'])
    return ctx, live, trigger


def run_example(case, *, with_records=True, model=smoke_model):
    ctx, _, trigger = build_example_runtime(case, with_records=with_records, model=model)
    return run_b04(trigger, ctx), ctx


if __name__ == '__main__':
    for case in ('clean', 'mixed'):
        result, ctx = run_example(case)
        decisions = [t['result']['data'] for t in ctx.trace if t['node'] == 'S-11']
        print(json.dumps({'case': case, 'outcome': result['outcome'],
            'action': decisions[-1]['action'] if decisions and decisions[-1] else None,
            'metrics': ctx.snapshot.metrics, 'unknown_intervals': ctx.snapshot.unknown_intervals,
            'change_set': result['data']['change_set'] if result['outcome'] == 'validated' else None},
            ensure_ascii=False, indent=2))
        if result['outcome'] != 'validated':
            raise SystemExit(json.dumps(result, ensure_ascii=False))

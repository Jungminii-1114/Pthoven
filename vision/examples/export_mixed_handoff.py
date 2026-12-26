"""Export the recorded Mixed B4/B5 execution without rerunning the model.

Preserve original outputs and IDs. This does not create an after-attempt,
InterventionEvidence, or a predeclared review that was not actually recorded.
"""
from __future__ import annotations

import argparse
import copy
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import zipfile

from pthoven_vision.coaching_contracts import (
    ApplicationAck, CoachPlan, CommandTicket, Evidence, InterventionRecord, ValidatedPlan,
)


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SOURCE = ROOT / 'vision/examples/outputs/assistant-coaching/mixed/session-result.json'
DEFAULT_OUTPUT = ROOT / 'vision/examples/outputs/b04_b05_mixed'


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n', encoding='utf-8', newline='\n')


def extract_results(run):
    if run['case'] != 'mixed' or run['b04']['outcome'] != 'validated':
        raise ValueError('Expected the successful Mixed coaching session')
    if run['client']['applied']['outcome'] != 'applied' or run['reconciliation']['outcome'] != 'intervention_confirmed':
        raise ValueError('The recorded change was not confirmed applied')
    plan = next(t['result']['data'] for t in reversed(run['b04_trace']) if t['node'] == 'S-11')
    payloads = {
        'coach_plan.json': (CoachPlan, plan),
        'validated_plan.json': (ValidatedPlan, run['b04']['data']),
        'command_ticket.json': (CommandTicket, run['b05']['data']),
        'application_ack.json': (ApplicationAck, run['client']['applied']['data']),
        'intervention_record.json': (InterventionRecord, run['reconciliation']['data']),
    }
    for model, value in payloads.values():
        model.model_validate(value)
    validated, ticket = run['b04']['data'], run['b05']['data']
    ack, record = run['client']['applied']['data'], run['reconciliation']['data']
    if not (plan['decision_id'] == validated['plan_ref'] == ticket['decision_id'] and
            plan['snapshot_ref'] == validated['snapshot_ref'] == ticket['snapshot_ref'] and
            plan['proposal_refs'] == validated['proposal_refs'] == ticket['proposal_refs'] and
            validated['change_set'] == ticket['change_set'] and
            ticket['session_id'] == ack['session_id'] and
            ticket['command_id'] == ack['command_id'] == record['command_ref'] and
            ack['client_clock_id'] == ticket['clock_id'] and
            ack['effective_attempt_ref'] == record['effective_attempt_ref'] and
            ack['applied_values'] == record['actual_values'] == run['next_attempt_config'] and
            ack['actual_versions'] == record['actual_versions'] and
            ack['applied_at_ms'] == record['applied_at_ms'] and
            record['lifecycle'] == 'confirmed_applied'):
        raise ValueError('Recorded output identity or application values conflict')

    evidence = {}
    for trace in run['b04_trace']:
        if trace['node'] == 'S-10':
            entries = trace['result']['data']['evidence']
        elif trace['node'] == 'S-11/tool' and trace['result'].get('data', {}).get('evidence_ref'):
            entries = [trace['result']['data']]
        else:
            continue
        for entry in entries:
            Evidence.model_validate(entry)
            ref = entry['evidence_ref']
            if ref in evidence and evidence[ref] != entry:
                raise ValueError('Evidence identity conflict')
            evidence[ref] = entry
    for ref in plan['evidence_refs']:
        if ref not in evidence:
            raise ValueError('Missing plan evidence: ' + ref)
    for claim in plan['claims']:
        value = evidence[claim['evidence_ref']]['values'][claim['field']]
        if value != {'value': claim['value'], 'unit': claim['unit']}:
            raise ValueError('Claim differs from the recorded evidence')
    snapshot = evidence[ticket['snapshot_ref']]['values']['source_snapshot']['value']
    if snapshot['snapshot_id'] != ticket['snapshot_ref'] or snapshot['actual_config'] != run['initial_live']['actual_config']:
        raise ValueError('Baseline snapshot conflict')
    return {name: copy.deepcopy(value) for name, (_, value) in payloads.items()}, evidence, snapshot


def export(source, output):
    run = read_json(source)
    payloads, evidence, snapshot = extract_results(run)
    output.mkdir(parents=True, exist_ok=True)
    ticket = payloads['command_ticket.json']
    record = payloads['intervention_record.json']
    context = dict(
        schema_version='b04-b05-handoff-context.v1', case='mixed',
        execution_date='2026-12-24', exported_at=datetime.now(timezone(timedelta(hours=9))).isoformat(),
        source_data_commit='e26d23f06323bd013f97289ca2be8e9ad6890dcf',
        source_execution_file=source.relative_to(ROOT).as_posix() if source.is_relative_to(ROOT) else source.name,
        source_execution_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
        model_profile=run['model_profile'],
        execution_mode='Current-chat model responses manually transferred to real B4/B5; real S14 JS with memory client adapters',
        session_id=ticket['session_id'], exercise_ref=ticket['exercise_ref'],
        baseline_snapshot_ref=ticket['snapshot_ref'], baseline_attempt_ref=ticket['attempt_ref'],
        baseline_actual_config_ref=snapshot['actual_config_ref'],
        effective_attempt_ref=record['effective_attempt_ref'],
        effective_attempt_is_test_identifier=True, after_practice_data_available=False,
        applied_clock_id=ticket['clock_id'],
        clock_domains=dict(issued_at='coordinator monotonic milliseconds',
            expires_at='coordinator monotonic milliseconds', deadline='coordinator monotonic milliseconds',
            applied_at_ms='client clock_id milliseconds; controlled offline test time'),
        initial_live=run['initial_live'], final_live=run['final_live'],
        applied_actual_config_ref=None, review_declaration_ref=None,
        downstream_limitations=[
            'InterventionRecord is a raw S15 result, not the DH InterventionEvidence schema.',
            'Session/baseline/clock can be joined using CommandTicket and this context.',
            'No persisted applied actual_config_ref or standalone predeclared review was created by this run.',
            'CoachPlan.review_criteria is preserved as originally emitted; observation gates may need a separate DH adapter.',
            'The synthetic next-attempt identifier has no performance snapshot or measurements.',
            'Do not use Clean as the after-attempt or compute intervention effectiveness from this packet.',
            'Token usage is unavailable for the manual chat bridge; recorded zero is not measured usage.',
        ],
    )
    payloads.update({
        'baseline_snapshot.json': snapshot,
        'evidence_index.json': evidence,
        'execution_context.json': context,
        'application_results.json': run['client'],
        'next_attempt_config.json': run['next_attempt_config'],
    })
    bundle = dict(schema_version='b04-b05-mixed-execution.v1',
        coach_plan=payloads['coach_plan.json'], validated_plan=payloads['validated_plan.json'],
        command_ticket=ticket, application_ack=payloads['application_ack.json'],
        intervention_record=record, baseline_snapshot=snapshot, evidence_index=evidence,
        execution_context=context, application_results=run['client'], next_attempt_config=run['next_attempt_config'])
    payloads['mixed_execution.json'] = bundle
    for name, value in payloads.items():
        write_json(output / name, value)
    manifest = dict(schema_version='b04-b05-handoff-manifest.v1',
        source_execution_sha256=context['source_execution_sha256'],
        result_types={name: model.__name__ for name, model in (
            ('coach_plan.json', CoachPlan), ('validated_plan.json', ValidatedPlan),
            ('command_ticket.json', CommandTicket), ('application_ack.json', ApplicationAck),
            ('intervention_record.json', InterventionRecord))},
        verification=dict(contract_validation_passed=True, identity_links_passed=True,
            evidence_refs_resolved=True, claims_match_evidence=True, outputs_preserved=True,
            dh_B06_B07_execution_performed=False),
        files=[dict(path=name, sha256=hashlib.sha256((output / name).read_bytes()).hexdigest(),
                    bytes=(output / name).stat().st_size) for name in sorted(payloads)])
    write_json(output / 'manifest.json', manifest)
    archive = output.with_name(output.name + '.zip')
    with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_DEFLATED) as zipped:
        for name in [*sorted(payloads), 'manifest.json', 'README.md']:
            path = output / name
            if path.is_file():
                zipped.write(path, arcname=output.name + '/' + name)
    return archive


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=DEFAULT_SOURCE)
    parser.add_argument('--output-dir', type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    archive = export(args.source.resolve(), args.output_dir.resolve())
    print('Exported original Mixed outputs and validated their contracts, linked IDs and evidence.')
    print(args.output_dir.resolve())
    print(archive)

"""Produce a shareable, reproducible node handoff from the actual DH artifacts.

Python + Node.js only. B4 uses a scripted protocol model, S14 uses the real JS
implementation with memory adapters. B5 HTTP integration remains deferred.
"""
from __future__ import annotations

import argparse
import ast
import copy
from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

from run_dh_snapshots import OUTPUTS, build_example_runtime, smoke_model
from pthoven_vision.coaching import ToolRegistry, dump, run_b04
from pthoven_vision.coaching_contracts import ApplicationAck
from pthoven_vision.practice_commands import (CommandContext, CommandJournal,
    issue_practice_command, reconcile_intervention, run_b05)
from pthoven_vision.reassessment import ReviewInbox, receive_reassessment
from pthoven_vision.snapshot_store import JsonlSnapshotStore


ROOT = Path(__file__).resolve().parents[2]
TESTS = ROOT / 'vision/tests'
SOURCE_COMMIT = 'e26d23f06323bd013f97289ca2be8e9ad6890dcf'


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n', encoding='utf-8')


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT, text=True, encoding='utf-8').strip()


def write_report(output, summary):
    """Generate prose from the same assertions and artifacts, avoiding stale totals."""
    cases = {}
    for case in ('clean', 'mixed'):
        artifact = json.loads((output / f'{case}-observe.json').read_text(encoding='utf-8'))
        snapshot = artifact['input_snapshot']
        tracking = next(t['result']['data']['values'] for t in artifact['trace']
                        if t['node'] == 'S-11/tool' and t['tool_call']['name'] == 'get_tracking_summary')
        cases[case] = dict(metrics=snapshot['metrics'], denominators=snapshot['denominators'],
                           unknown_ms=tracking['denominators']['value']['unknown_duration_ms'])
    a, b = cases['clean']['metrics'], cases['mixed']['metrics']
    regression = summary['regressions']
    scenario_rows = '\n'.join(f"| {s['name']} | `{s['outcome']}` | [{s['artifact']}]({s['artifact']}) |"
                              for s in summary['scenarios'])
    result = 'PASS' if summary['passed'] else 'FAIL'
    report = f'''# DH 데이터 기반 노드 검증·팀 인계 — 2026-12-24

**결과: {result}.** 저장소의 원본 Clean·Mixed 데이터를 입력한 B4(S-09~S-12),
T-01~T-04 조회 및 B5 내부 S-13→JavaScript S-14→S-15 왕복이 기대 결과와 일치했다.
다음 노드의 입출력 설계는 아래 실행 JSON을 기준으로 진행할 수 있다.
**B6의 정상 개입 전후 평가까지 통합됐다는 의미는 아니다.** 아래 계약 변환과 추가 데이터가 필요하다.

- 실행 시각: {summary['executed_at']} (Asia/Seoul)
- 데이터 출처: DH `{SOURCE_COMMIT}`. 입력 파일 5개가 해당 커밋과 바이트 단위로 일치한다.
- 코드 기준: `{summary['checkout_branch']}` HEAD `{summary['checkout_head']}` 및 미커밋 작업 내용.
  정확한 입력·코드 파일 해시는 [summary.json](summary.json)에 기록했다.
- 환경: Python {summary['python']}, Node.js {summary['node']}.
- 검증: 인계 시나리오 {len(summary['scenarios'])}개, 확인 항목 {summary['check_count']}개,
  실패 {len(summary['failed_checks'])}개. 확인 항목 수에는 원본 일치 검사와 회귀 실행 결과도 포함한다.
- 회귀: Python {regression['python']['tests']}개(실패 {regression['python']['failures']}, 오류 {regression['python']['errors']},
  생략 {regression['python']['skipped']}), JavaScript {regression['javascript']['tests']}개(종료 코드 {regression['javascript']['exit_code']}).

## 1. 검증 조건과 해석 범위

실제 구현한 Python 노드·저장소 reader·JavaScript 명령 처리 코드를 실행했다.
B4 모델은 테스트가 지정한 도구 호출·계획을 반환하는 고정 응답 모델이다.
Clean의 keep_current, Mixed의 observe_more와 60→50 BPM 변경은 계약 경로를 시험하기 위해 지정한 행동이며
모델의 교수 판단·연주 능력·코칭 효과를 검증한 결과가 아니다.

실제 제어 상태·예산·시계는 오프라인 시험 조건이다. S14는 Node.js에서 실제 JS 코드를 실행하되
메모리 상태·저장 어댑터를 사용했다. 앱 화면·카메라·네트워크 전송·물리 접촉 검증은 포함하지 않는다.
클라이언트 적용 시각은 원본 시도 종료 이후로 두었으며, 전송 만료 시각 변환은 시험용으로 지정했다.
원본 입력 파일은 수정하지 않았다. 다음 시도 ID는 테스트용이며 그 시도의 연주 측정값은 생성하지 않았다.

## 2. 원본 데이터 관측값

| 항목 | Clean | Mixed |
| --- | ---: | ---: |
| 기대 음표 | {cases['clean']['denominators']['expected_note_count']} | {cases['mixed']['denominators']['expected_note_count']} |
| 평가 가능 / 제외 | {a['evaluable_note_count']} / {a['excluded_note_count']} | {b['evaluable_note_count']} / {b['excluded_note_count']} |
| 일치 / 잘못된 음표 | {a['matched_note_count']} / {a['wrong_note_count']} | {b['matched_note_count']} / {b['wrong_note_count']} |
| 누락 / 추가 / 관측 불가 | {a['missed_note_count']} / {a['extra_note_count']} / {a['unknown_note_count']} | {b['missed_note_count']} / {b['extra_note_count']} / {b['unknown_note_count']} |
| 일치율 | {a['matched_note_ratio']:.6f} | {b['matched_note_ratio']:.6f} |
| 타이밍 MAE(ms) / 표본 수 | {a['timing_mae_ms']:.6f} / {a['timing_sample_count']} | {b['timing_mae_ms']:.6f} / {b['timing_sample_count']} |
| 음 길이 MAE | null | null |
| 관측 불가 시간(ms) | {cases['clean']['unknown_ms']} | {cases['mixed']['unknown_ms']} |

Mixed는 TRACKING_GAP(18,000~18,400ms)을 보존한다. 관측 불가 1개를 누락 1개와 합산하지 않았다.
두 사례 모두 contact_verified=false, 음 길이 미산출 사유는 PRESS_RELEASE_NOT_DEFINED다.
두 사례는 서로 다른 세션이다. T4의 이전 시도 목록은 각 세션에서 정상적인 빈 배열이다.

## 3. 노드별 확인 결과

| 대상 | 직접 실행한 경로와 결과 | 다음 노드가 소비할 내용 |
| --- | --- | --- |
| S-09 | 정상 trigger→coaching_required, 동일 trigger 재전달→suppressed_duplicate | CoachRequest의 trigger_ref·snapshot_ref·예산·허용 행동 |
| S-10 | context_ready; 지표·분모·null·관측 불가·원본 출처 보존 | CoachContext의 snapshot·evidence·도구 정의 |
| T-01~T-04 | 두 사례에서 실제 JSONL 조회 4개 모두 result_available; 다른 세션·잘못된 범위 거절 | NodeResult[Evidence]. 최상위 도메인 결과가 아닌 values의 value/unit을 읽음 |
| S-11 | 실제 도구 dispatch→지정된 계획; stage 후 실제 설정은 그대로 유지 | CoachPlan의 action·근거·구조화 주장·proposal_refs |
| S-12 | 정상 계획 validated; duration null을 0으로 주장한 계획 rejected | ValidatedPlan의 change_set·expected_versions·apply_at·expires_at |
| S-13 | 변경 있을 때 queued, 같은 계획 재전달 duplicate_ticket·게시 1회; 빈 변경이면 no_change | CommandTicket과 snapshot_ref·실제 제어 버전 |
| S-14 | 경계 전 wait_for_boundary→applied; 재전달·저장 복원 뒤 duplicate_ack, 실제 commit 1회 | ApplicationAck의 applied_values·actual_versions·client_clock_id·effective_attempt_ref |
| S-15 | ACK 부재 reconciliation_required·실제 설정 유지; 명령별 probe ACK 후 intervention_confirmed | InterventionRecord와 확인된 다음 시도 actual_values |
| S-14~S-15 거절 | 클라이언트 정책이 변경을 허용하지 않으면 rejected→intervention_rejected, commit 0회 | confirmed_not_applied, 다음 시도 적용 설정 없음 |
| 재평가 수신 | DH 단일 시도를 자기 자신과 비교하는 부적절한 사건 거절; 회귀에서 동시·중복·재시작·대기·장애 검사 | 실제 B6 ready/deferred 사건의 정상 왕복은 데이터 추가 후 검증 필요 |

하네스에서 실제 제어 epoch가 판단 중 변경되면 model_unavailable과 STALE_CONTROL_CONTEXT로 중단한다.
이 outcome만 보고 모델 제공자 장애로 단정하지 말고 diagnostics의 error_code를 함께 읽어야 한다.
부분 시간 창에서는 원본 전체 프레임 분모를 재사용하지 않는다. 프레임 나이도 근거가 없으면 null과 사유를 반환한다.

## 4. 팀원에게 전달할 실행 결과

모든 JSON은 실제 실행에서 직렬화했다. 성공뿐 아니라 예상한 거절도 검증 통과에 포함한다.

| 시나리오 | 실제 outcome | 저장된 입력·출력·진단 |
| --- | --- | --- |
{scenario_rows}

- observe/stage 파일: 입력 스냅샷, trigger, S09~S12와 도구별 전체 NodeResult, 실행 정책, 변경 전후 제어 상태.
- command-roundtrip/client-rejected 파일: ValidatedPlan→CommandTicket→JS ACK→InterventionRecord,
  중복·복원 결과, ACK 미수신 결과, 다음 시도 설정과 최종 상태.
- [summary.json](summary.json): 모든 확인 항목의 expected/actual·파일 해시·환경·회귀 결과.
- [python-tests.log](python-tests.log), [javascript-tests.log](javascript-tests.log): 회귀 테스트별 결과.

## 5. B6·후속 노드 설계 시 필요한 계약 조정

DH intervention.py 선언과 저장된 실행 JSON의 필드를 정적으로 비교했다.
DH 패키지 자체의 Pydantic 검증이나 B6 실행을 했다는 의미는 아니다.
근거: [downstream-contract-review.json](downstream-contract-review.json).

### S15 InterventionRecord → B6 InterventionEvidence

원본 InterventionRecord를 그대로 넘기면 필드가 일치하지 않는다. 신뢰할 수 있는 명령·적용·선언 저장소를
결합하는 인계 어댑터를 설계해야 한다. 필요한 필드를 임의의 문자열로 채우면 안 된다.

| B6 필드 | 인계 시 가져올 출처 |
| --- | --- |
| intervention_id / command_ref / lifecycle / effective_attempt_ref / applied_at_ms / reconciliation_reason | S15 InterventionRecord |
| session_id / baseline_snapshot_ref | 연결된 CommandTicket.session_id / snapshot_ref |
| actual_config | 확인된 actual_values에서 bpm·start_index·end_index·hint_level·config_version만 분리. phase는 설정 모델에서 제외 |
| actual_config_ref | 실제 적용 설정 저장소가 부여·보관한 불변 참조. 현재 S15 출력에 없음 |
| applied_clock_id | 확인한 ACK의 client_clock_id와 ticket.clock_id를 검증하여 연결 |
| review_declaration_ref | 적용 전에 저장한 사전 재평가 선언의 참조. 현재 별도 저장 필요 |
| evidence_refs | 위 명령·적용·설정·사전 선언 기록의 실제 조회 가능한 참조 |

record의 requested_values와 actual_versions는 추가 근거로 보존한다.
reconciliation_required나 confirmed_not_applied를 confirmed_applied로 바꾸지 않는다.
실제 적용을 확인하기 전 다음 시도의 설정으로 사용하지 않는다.

### B4 review_criteria → B6 PredeclaredReview

현재 실행 예제의 review_criteria는 {{metric: evaluable_note_count, next_attempt: true}}이며
B6의 ReviewCriterion(criterion_id, metric_name, operator, threshold, required)과 다르다.
DH의 지원 지표는 matched_note_ratio·timing_mae_ms이므로 이름만 바꿔서는 변환할 수 없다.
전략에서 지원 가능한 지표·연산자·임계값을 정하고, baseline_snapshot_ref·declared_state_version·
declaration_ref와 함께 **실제 변경 전에** 저장하는 경계를 정해야 한다.
현재 ValidatedPlan은 review_criteria를 포함하지 않으므로 S12 최종 출력만으로 이 선언을 복구할 수 없다.
S11 trace와 별도의 선언 영속화 책임을 팀 계약에서 연결해야 한다.

### 추가로 받아야 할 데이터·책임

1. 같은 세션·곡의 기준 시도와 실제 변경 후 시도, 실제 적용 ACK, 동일 command/intervention 연결.
2. 위 actual_config_ref와 사전 재평가 선언 및 해당 저장소의 조회 경로.
3. B6가 실제 생성한 intervention_review_ready/deferred 이벤트와 비교 결과.
   현재 수신 컨텍스트는 사건의 참조·사유를 보존하지만 comparison_ref의 수치 결과를 자동 조회하지 않는다.
   후속 전략이 변화량을 사용하려면 ComparisonStore 조회 도구·근거 계약을 추가해야 한다.
4. 코디네이터의 실제 제어 상태·시계 변환·다음 시도 ID 전달.
   B5 서버 위치·정민과의 외부 API 연결은 이전 사용자 요청대로 보류 중이다.

## 6. 재현

저장소 루트에서 실행한다. 생성 폴더 전체를 공유하면 문서·JSON·로그의 상대 링크가 유지된다.

```powershell
$env:PYTHONPATH = 'vision/src'
.venv/Scripts/python.exe vision/examples/verify_dh_nodes.py
```

이 실행은 외부 모델·메시지·서버·GitHub 게시를 호출하지 않는다. 기존 산출물은 같은 경로에 다시 쓴다.
보고서 생성 시 입력과 코드 해시도 다시 계산하므로 미커밋 코드와 결과의 대응을 확인할 수 있다.

## 팀 공유용 짧은 문안

DH의 Clean/Mixed 원본으로 제 담당 B4(S09~S12), T01~T04와 B5 내부 S13→실제 JS S14→S15를
로컬 검증했습니다. 확인 항목 {summary['check_count']}개와 Python {regression['python']['tests']}개·JS {regression['javascript']['tests']}개 회귀가 통과했고,
노드별 입력/출력·ACK·진단을 JSON으로 저장했습니다. 관측 불가와 실제 누락, null 지표는 구분해 보존했습니다.
모델 응답과 클라이언트 상태는 시험용이며 실제 코칭 효과나 외부 API 통합 검증은 아닙니다.
B6 설계 시에는 S15 기록→InterventionEvidence 필드 변환, actual_config_ref, 변경 전 재평가 기준의 저장이 필요합니다.
Clean/Mixed는 다른 세션이라 개입 전후로 쓰지 않았고, 정상 B6 왕복에는 같은 세션의 전후 시도·적용 기록·B6 사건이 추가로 필요합니다.
'''
    (output / 'README.md').write_text(report, encoding='utf-8')


def protocol_model(*, stage=False, bad_null=False):
    """Deliberately prescribed test actions; no claim of teaching effectiveness."""
    def model(payload, **kwargs):
        context = payload['context']
        s = context['snapshot']
        if not payload['tool_results']:
            calls = [('get_practice_state', {}), ('get_segment_evidence', dict(attempt_id=s['attempt_id'],
                start_index=s['actual_config']['start_index'], end_index=s['actual_config']['end_index'])),
                ('get_tracking_summary', dict(attempt_id=s['attempt_id'], start_ms=10000, end_ms=22000)),
                ('get_attempt_history', {})]
            return {'tokens_used': 1, 'tool_calls': [dict(tool_call_id='read-' + str(i), name=n, arguments=a)
                                                    for i, (n, a) in enumerate(calls)]}
        if stage and not any(t['result']['outcome'] == 'action_staged' for t in payload['tool_results']):
            return {'tokens_used': 1, 'tool_calls': [dict(tool_call_id='tempo-stage', name='set_tempo',
                arguments={'bpm': 50, 'reason': 'Prescribed offline command-path assertion, not a teaching recommendation'})]}
        reply = smoke_model(payload, **kwargs)
        plan = reply['plan']
        # Cite measured facts from the actual read-tool response as well as the
        # source snapshot, allowing S12 to verify both transport contracts.
        segment = next(r['result']['data'] for r in payload['tool_results']
                       if r['result']['data'] and r['result']['data'].get('kind') == 'get_segment_evidence')
        plan['evidence_refs'].append(segment['evidence_ref'])
        plan['claims'].append(dict(evidence_ref=segment['evidence_ref'], field='matched_count',
            value=s['metrics']['matched_note_count'], unit=None))
        if stage:
            plan['action'] = 'intervene'
            plan['proposal_refs'] = [r['result']['data']['proposal_id'] for r in payload['tool_results']
                                     if r['result']['outcome'] == 'action_staged']
        if bad_null:
            plan['claims'][0]['value'] = 0
        return reply
    return model


class Verification:
    def __init__(self, output):
        self.output = output
        self.checks = []
        self.scenarios = []

    def check(self, name, actual, expected):
        self.checks.append(dict(name=name, passed=actual == expected, expected=expected, actual=actual))

    def save(self, name, value):
        path = self.output / (name + '.json')
        write_json(path, value)
        return path.name

    def runtime(self, case, **kwargs):
        ctx, live, trigger = build_example_runtime(case, model=protocol_model(**kwargs))
        # Keep coordinator clock deterministic; it is deliberately separate from
        # the client's local clock in dh_command_client.mjs.
        ctx.now = lambda: 10.0
        ctx.run_policy.total_time_ms = 5000
        ctx.run_policy.max_model_calls = 3
        ctx.run_policy.max_tool_calls = 5
        if kwargs.get('stage'):
            ctx.registry = ToolRegistry.with_stage_tools(list(ctx.registry.tools.values()))
            ctx.action_policy.allowed_tools.append('set_tempo')
        return ctx, live, trigger

    def b04(self, case, *, stage=False, bad_null=False, label=None):
        name = label or case + ('-stage' if stage else '-invalid-null' if bad_null else '-observe')
        ctx, live, trigger = self.runtime(case, stage=stage, bad_null=bad_null)
        before = dump(live)
        out = run_b04(trigger, ctx)
        self.check(name + '/B04', out['outcome'], 'rejected' if bad_null else 'validated')
        self.check(name + '/live-unchanged-before-ACK', dump(live), before)
        self.check(name + '/source-metrics-preserved', dump(ctx.snapshot)['metrics'],
                   json.loads((OUTPUTS / f'{case}_snapshot.json').read_text(encoding='utf-8'))['metrics'])
        nodes = [t['node'] for t in ctx.trace if t['node'] != 'S-11/tool']
        self.check(name + '/node-order', nodes, ['S-09', 'S-10', 'S-11', 'S-12'])
        reads = [t for t in ctx.trace if t['node'] == 'S-11/tool' and t['tool_call']['name'].startswith('get_')]
        self.check(name + '/four-real-store-reads', [t['result']['outcome'] for t in reads], ['result_available'] * 4)
        self.check(name + '/separate-session-history', reads[3]['result']['data']['values']['items']['value'], [])
        self.check(name + '/duration-remains-null', ctx.snapshot.metrics['duration_mae_ms'], None)
        # Wrong evidence is expected to reach S12 and be rejected, not execute.
        if bad_null:
            self.check(name + '/S12-error-code', out['diagnostics']['verify_evidence_bindings']['error_code'],
                       'CLAIM_VALUE_OR_UNIT_MISMATCH')
        else:
            decision = next(t['result']['data'] for t in ctx.trace if t['node'] == 'S-11')
            self.check(name + '/action', decision['action'], 'intervene' if stage else
                       ('keep_current' if case == 'clean' else 'observe_more'))
            self.check(name + '/changes', len(out['data']['change_set']), int(stage))
        no_change = None
        if not stage and not bad_null:
            journal = CommandJournal(':memory:')
            try:
                publications = []
                no_change = run_b05(out['data'], CommandContext(journal, ctx.action_policy,
                    lambda: live, publications.append, lambda _: None, now=ctx.now))
                self.check(name + '/B05-no-change', no_change['outcome'], 'no_change')
                self.check(name + '/no-command-published', publications, [])
            finally:
                journal.close()
        self.scenarios.append(dict(name=name, input_case=case, nodes=['S-09', 'S-10', 'S-11', 'S-12'],
            fixture_type='original_DH_data_with_scripted_model', outcome=out['outcome'],
            artifact=self.save(name, dict(input_snapshot=dump(ctx.snapshot), trigger=trigger,
                initial_live=before, final_live=dump(live), result=out, trace=ctx.trace, b05_no_change=no_change,
                run_policy=dump(ctx.run_policy), action_policy=dump(ctx.action_policy)))))
        return ctx, live, trigger, out

    def commands(self, case, *, reject=False):
        ctx, live, trigger, out = self.b04(case, stage=True,
                                        label=case + '-stage-for-rejection' if reject else None)
        name = case + ('-client-rejected' if reject else '-command-roundtrip')
        if out['outcome'] != 'validated':
            return
        before = dump(live)
        delivered = []
        with tempfile.TemporaryDirectory() as tmp:
            journal = CommandJournal(Path(tmp) / 'commands.sqlite')
            try:
                commands = CommandContext(journal, ctx.action_policy, lambda: live, delivered.append,
                                          lambda _: None, now=ctx.now)
                issued = run_b05(out['data'], commands)
                ticket = issued['data']
                self.check(name + '/S13', issued['outcome'], 'queued')
                duplicate_ticket = issue_practice_command(out['data'], commands)
                self.check(name + '/S13-duplicate', duplicate_ticket['outcome'], 'duplicate_ticket')
                self.check(name + '/one-publication', len(delivered), 1)
                policy = dump(ctx.action_policy)
                if reject:
                    policy['max_bpm_delta'] = 0
                next_attempt = ctx.snapshot.attempt_id + ':offline-next'
                source = ctx.evidence[ctx.snapshot.snapshot_id].values['source_snapshot']['value']
                client_now = source['end_ms'] + 100
                request = dict(ticket=ticket, state=before, policy=policy, next_attempt=next_attempt,
                               client_now_ms=client_now, client_expiry_ms=client_now + 1000)
                client = json.loads(subprocess.check_output(['node', str(Path(__file__).with_name('dh_command_client.mjs'))],
                    input=json.dumps(request), text=True, encoding='utf-8', cwd=ROOT, timeout=15))
                self.check(name + '/S14-boundary', client['waiting']['outcome'], 'wait_for_boundary')
                self.check(name + '/S14', client['applied']['outcome'], 'rejected' if reject else 'applied')
                self.check(name + '/S14-duplicate', client['duplicate']['outcome'], 'duplicate_ack')
                self.check(name + '/S14-restored-duplicate', client['restored_duplicate']['outcome'], 'duplicate_ack')
                self.check(name + '/commit-count', client['commits'], 0 if reject else 1)
                self.check(name + '/no-recommit-after-restore', client['restored_commits'], 0)
                self.check(name + '/ACK-roundtrip-contract', dump(ApplicationAck.model_validate(client['applied']['data'])),
                           client['applied']['data'])
                if not reject:
                    self.check(name + '/application-after-baseline', client['applied']['data']['applied_at_ms'] > source['end_ms'], True)
                uncertain = reconcile_intervention({'command_id': ticket['command_id'], 'observation': None}, commands)
                self.check(name + '/missing-ACK', uncertain['outcome'], 'reconciliation_required')
                self.check(name + '/no-confirmed-values-without-ACK', uncertain['data']['actual_values'], None)
                self.check(name + '/live-unchanged-without-ACK', dump(live), before)
                commands.probe = lambda _: client['probe']
                reconciled = reconcile_intervention({'command_id': ticket['command_id'], 'observation': None}, commands)
                self.check(name + '/S15', reconciled['outcome'], 'intervention_rejected' if reject else 'intervention_confirmed')
                record = reconciled['data']
                self.check(name + '/lifecycle', record['lifecycle'], 'confirmed_not_applied' if reject else 'confirmed_applied')
                effective = journal.effective_config(ctx.snapshot.session_id, next_attempt)
                self.check(name + '/B06-effective-values', effective,
                           None if reject else client['applied']['data']['applied_values'])
                self.check(name + '/final-bpm', live.actual_config.bpm, 60 if reject else 50)
                duplicate_ack = reconcile_intervention({'command_id': ticket['command_id'], 'observation': client['applied']['data']}, commands)
                self.check(name + '/S15-idempotency', duplicate_ack['data'], record)
                self.scenarios.append(dict(name=name, input_case=case, nodes=['S-13', 'S-14', 'S-15'],
                    fixture_type='DH_based_ticket_with_in_memory_client_and_synthetic_next_attempt',
                    outcome=reconciled['outcome'], artifact=self.save(name, dict(validated_plan=out['data'],
                        initial_live=before, issued=issued, duplicate_ticket=duplicate_ticket, transport=delivered,
                        client_request=request, client=client, missing_ack=uncertain, reconciled=reconciled,
                        duplicate_ack=duplicate_ack, next_attempt_config=effective, final_live=dump(live)))))
            finally:
                journal.close()

    def guards(self, case):
        ctx, live, trigger, _ = self.b04(case)
        name = case + '-guards'
        duplicate = run_b04(trigger, ctx)
        self.check(name + '/S09-duplicate', duplicate['outcome'], 'suppressed_duplicate')
        self.check(name + '/no-second-model-run', ctx.run_count, 1)
        ctx2, live2, trigger2 = self.runtime(case)
        original = ctx2.model
        def stale(payload, **kwargs):
            reply = original(payload, **kwargs)
            live2.versions.command_epoch += 1
            return reply
        ctx2.model = stale
        stale_result = run_b04(trigger2, ctx2)
        self.check(name + '/epoch-race', stale_result['outcome'], 'model_unavailable')
        self.check(name + '/epoch-race-code', stale_result['diagnostics']['call_text_model']['error_code'], 'STALE_CONTROL_CONTEXT')
        foreign = 'a-b03-synth-mixed' if case == 'clean' else 'a-b03-synth-clean'
        queries = [('get_segment_evidence', dict(attempt_id=foreign, start_index=0, end_index=9)),
                   ('get_segment_evidence', dict(attempt_id=ctx.snapshot.attempt_id, start_index=9, end_index=0)),
                   ('get_tracking_summary', dict(attempt_id=ctx.snapshot.attempt_id, start_ms=0, end_ms=22000))]
        query_results = []
        for name_, arguments in queries:
            response = ctx.registry.tools[name_].read(arguments, snapshot=ctx.snapshot, timeout_ms=5000)
            self.check(name + '/' + name_ + '/' + str(arguments), response['outcome'], 'query_rejected')
            query_results.append(dict(name=name_, arguments=arguments, result=response))
        with tempfile.TemporaryDirectory() as tmp:
            inbox = ReviewInbox(Path(tmp) / 'reviews.sqlite')
            try:
                event = dict(schema_version='reassessment-event.v1', event_id='invalid-self-baseline-' + case,
                    event_type='intervention_review_deferred', session_id=ctx.snapshot.session_id,
                    command_epoch=ctx.snapshot.command_epoch, snapshot_ref=ctx.snapshot.snapshot_id,
                    baseline_snapshot_ref=ctx.snapshot.snapshot_id, state_version=ctx.snapshot.state_version,
                    intervention_ref='synthetic-test-only', comparison_ref='synthetic-test-only',
                    source='B-06', target='B-04', reason_codes=['INVALID_BASELINE_TEST'], evidence_refs=[],
                    requires_agent_review=True, automatic_action_allowed=False)
                review = receive_reassessment(event, ctx, inbox, JsonlSnapshotStore(OUTPUTS / 'practice_records.jsonl'))
                self.check(name + '/invalid-review-baseline', review['outcome'], 'review_rejected')
            finally:
                inbox.close()
        self.scenarios.append(dict(name=name, input_case=case, nodes=['S-09', 'S-11', 'T-02', 'T-03', 'B06-receiver'],
            fixture_type='DH_data_with_explicit_invalid_requests', outcome='guards_checked',
            artifact=self.save(name, dict(duplicate=duplicate, stale_result=stale_result,
                query_results=query_results, synthetic_invalid_event=event, reassessment=review))))

    def regressions(self):
        sys.path.insert(0, str(TESTS))
        suite = unittest.TestSuite()
        for pattern in ('test_coaching.py', 'test_coaching_storage.py', 'test_reassessment.py', 'test_analysis_adapter.py'):
            suite.addTests(unittest.defaultTestLoader.discover(str(TESTS), pattern=pattern))
        log = io.StringIO()
        completed = unittest.TextTestRunner(stream=log, verbosity=2).run(suite)
        (self.output / 'python-tests.log').write_text(log.getvalue(), encoding='utf-8')
        env = dict(os.environ)
        env['PATH'] = str(Path(sys.executable).parent) + os.pathsep + env.get('PATH', '')
        node = subprocess.run(['node', '--test', '--test-reporter=tap', 'vision/tests/test_practice_command.mjs'],
                              cwd=ROOT, env=env, text=True, encoding='utf-8', capture_output=True, timeout=60)
        (self.output / 'javascript-tests.log').write_text(node.stdout + node.stderr, encoding='utf-8')
        node_count = re.search(r'^# tests (\d+)', node.stdout, re.MULTILINE)
        self.check('regression/python', completed.wasSuccessful() and not completed.skipped, True)
        self.check('regression/javascript', node.returncode, 0)
        return dict(python=dict(tests=completed.testsRun, failures=len(completed.failures), errors=len(completed.errors),
                    skipped=len(completed.skipped), log='python-tests.log'),
                    javascript=dict(tests=int(node_count.group(1)) if node_count else None,
                                    exit_code=node.returncode, log='javascript-tests.log'))

    def downstream_contracts(self):
        """Inspect DH declarations without pretending its package was executed."""
        source_path = 'analysis/src/pthoven_analysis/intervention.py'
        source = subprocess.check_output(['git', 'show', SOURCE_COMMIT + ':' + source_path],
                                         cwd=ROOT, text=True, encoding='utf-8')
        classes = {c.name: [n.target.id for n in c.body if isinstance(n, ast.AnnAssign)
                           and isinstance(n.target, ast.Name)] for c in ast.parse(source).body if isinstance(c, ast.ClassDef)}
        sample = json.loads((self.output / 'mixed-command-roundtrip.json').read_text(encoding='utf-8'))
        record = sample['reconciled']['data']
        review = json.loads((self.output / 'mixed-stage.json').read_text(encoding='utf-8'))
        plan = next(t['result']['data'] for t in review['trace'] if t['node'] == 'S-11')
        criteria = plan['review_criteria']
        required = classes['InterventionEvidence']
        criterion_fields = classes['ReviewCriterion']
        findings = dict(method='static comparison of DH annotated fields with saved execution JSON; not DH model validation',
            source_commit=SOURCE_COMMIT, source_path=source_path, intervention_evidence_fields=required,
            raw_intervention_record_fields=sorted(record),
            missing_intervention_evidence_fields=sorted(set(required) - set(record)),
            extra_intervention_record_fields=sorted(set(record) - set(required)),
            review_criterion_fields=criterion_fields, example_plan_review_criteria=criteria,
            review_criteria_need_adapter=any(set(c) != set(criterion_fields) for c in criteria),
            validated_plan_preserves_review_criteria='review_criteria' in sample['validated_plan'],
            positive_B06_comparison_data_available=False,
            note='Clean and Mixed are different sessions. No same-session before/after or real B06 events were supplied.')
        self.save('downstream-contract-review', findings)
        return findings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', type=Path, default=ROOT / 'vision/docs/validation/2026-12-24')
    args = parser.parse_args()
    output = args.output_dir.resolve()
    output.mkdir(parents=True, exist_ok=True)
    if shutil.which('node') is None:
        raise SystemExit('Node.js is required for the real S-14 client check.')
    verifier = Verification(output)
    summary = dict(schema_version='node-verification.v1', executed_at=datetime.now(timezone(timedelta(hours=9))).isoformat(),
        data_source_commit=SOURCE_COMMIT, checkout_head=git('rev-parse', 'HEAD'), checkout_branch=git('branch', '--show-current'),
        checkout_has_uncommitted_changes=bool(git('status', '--porcelain')), python=platform.python_version(),
        node=subprocess.check_output(['node', '--version'], text=True).strip(),
        model='scripted protocol assertions; no external model calls',
        control_state='offline synthetic coordinator state; not measured from a running session')
    inputs = sorted(OUTPUTS.glob('*'))
    summary['input_files'] = [dict(path=p.relative_to(ROOT).as_posix(), bytes=p.stat().st_size,
                                  sha256=hashlib.sha256(p.read_bytes()).hexdigest()) for p in inputs if p.is_file()]
    for item in summary['input_files']:
        expected = subprocess.check_output(['git', 'show', SOURCE_COMMIT + ':' + item['path']], cwd=ROOT)
        item['matches_DH_source'] = hashlib.sha256(expected).hexdigest() == item['sha256']
        verifier.check('provenance/' + item['path'], item['matches_DH_source'], True)
    source_files = [p for folder in (ROOT / 'vision/src/pthoven_vision', ROOT / 'vision/examples', TESTS)
                    for p in folder.glob('*.py')]
    source_files += [ROOT / 'vision/web/practice-command.js', Path(__file__).with_name('dh_command_client.mjs'),
                     TESTS / 'test_practice_command.mjs']
    summary['code_files'] = [dict(path=p.relative_to(ROOT).as_posix(), sha256=hashlib.sha256(p.read_bytes()).hexdigest())
                             for p in sorted(source_files)]
    try:
        for case in ('clean', 'mixed'):
            print('Checking DH case: ' + case, flush=True)
            verifier.guards(case)
            verifier.b04(case, bad_null=True)
            verifier.commands(case)
        # Client rejection must reach S15 as confirmed_not_applied.
        verifier.commands('mixed', reject=True)
        summary['downstream_contract_review'] = verifier.downstream_contracts()
        summary['regressions'] = verifier.regressions()
    except Exception as exc:
        import traceback
        summary['execution_error'] = dict(type=type(exc).__name__, message=str(exc), traceback=traceback.format_exc())
    summary['checks'] = verifier.checks
    summary['scenarios'] = verifier.scenarios
    summary['passed'] = 'execution_error' not in summary and all(c['passed'] for c in verifier.checks)
    summary['check_count'] = len(verifier.checks)
    summary['failed_checks'] = [c for c in verifier.checks if not c['passed']]
    write_json(output / 'summary.json', summary)
    if 'execution_error' not in summary:
        write_report(output, summary)
    print(json.dumps({k: summary[k] for k in ('passed', 'check_count', 'failed_checks')}, ensure_ascii=False, indent=2))
    if 'execution_error' in summary:
        print(summary['execution_error']['traceback'])
    print('Artifacts: ' + str(output))
    return 0 if summary['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())

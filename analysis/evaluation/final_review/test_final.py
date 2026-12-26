"""Verification only. Store all transient records under pytest's temporary directory."""
import hashlib
import json
import os
from pathlib import Path

from b03_handoff.verify import SOURCE, CHART, FIX, hashes, read, verify_reference
from b04_b05_mixed.verify import read_folder, links
from test_evaluation_links import session, request_factory, exercise, context
from pthoven_analysis.b03 import run_b03
from pthoven_analysis.b06 import B06Context
from pthoven_analysis.b07 import B07Context, B07Request, run_b07
from pthoven_analysis.comparison import CommonNoteRange
from pthoven_analysis.comparison_storage import ComparisonStore
from pthoven_analysis.evaluation_links import EvaluationSources
from pthoven_analysis.execution import ExecutionState
from pthoven_analysis.fixtures import prepare_b03_fixture
from pthoven_analysis.hand_storage import HandEvaluationStore
from pthoven_analysis.intervention import PredeclaredReview, ReviewCriterion
from pthoven_analysis.reassessment_readiness import check_readiness, ComparisonInputs, run_b06_if_ready
from pthoven_analysis.report_contracts import (ReportRequest, ReportCompositionRequest,
    ReportPolicy, ReportEvidenceReference, EvidenceBundle)
from pthoven_analysis.report_external import KEYS, OfflineEvidenceReader
from pthoven_analysis.report_storage import ReportStore
from pthoven_analysis.report_verification import recheck_external_claims
from pthoven_analysis.storage import PracticeStore
from pthoven_analysis.tempo_evaluation import run_tempo_evaluation
from pthoven_analysis.tempo_storage import TempoEvaluationStore

HERE = Path(__file__).resolve().parent


def save(label, data, report):
    (HERE / f"{label}.json").write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n", encoding="utf8")
    lines = [f"# {label} · {report.report_id}", ""]
    for section in report.rendered_sections:
        lines.extend([f"## {section.title}", "", *("- "+line for line in section.lines), ""])
    (HERE / f"{label}.md").write_text("\n".join(lines), encoding="utf8")


def render(label, path, store, snapshots, sources, *, external=None, comparison=None):
    b = snapshots[0]
    scope = dict(session_id=b.session_id, attempt_ids=tuple(s.attempt_id for s in snapshots))
    refs = [ReportEvidenceReference(evidence_kind=kind, evidence_ref=s.snapshot_id,
                session_id=s.session_id, attempt_ids=(s.attempt_id,)) for s in snapshots
            for kind in ("practice_snapshot", "hand_evaluation", "tempo_evaluation")]
    reader, comparisons = None, None
    if external:
        folder, packet = external
        reader = OfflineEvidenceReader(folder)
        refs.extend(ReportEvidenceReference(evidence_kind=k, evidence_ref=packet[k][field]
                    if field else b.snapshot_id, session_id=b.session_id, attempt_ids=(b.attempt_id,))
                    for k, field in KEYS.items() if k in packet)
    if comparison:
        comparisons, cid = comparison
        refs.extend(ReportEvidenceReference(evidence_kind=k, evidence_ref=cid, **scope) for k in
                    ("comparability_report", "intervention_comparison", "evaluation_comparison", "target_review"))
    request = B07Request(composition=ReportCompositionRequest(
        report_request=ReportRequest(report_id=f"final-{label}", purpose="offline-validation", **scope),
        evidence_bundle=EvidenceBundle(references=tuple(refs), **scope),
        policy=ReportPolicy(policy_version="final-offline.v1")))
    ctx = B07Context(session_id=b.session_id, command_epoch=snapshots[-1].command_epoch,
                     allowed_attempt_ids=scope["attempt_ids"])
    state = ExecutionState(session_id=b.session_id, command_epoch=ctx.command_epoch,
                           cancelled=False, session_ended=False)
    def invoke():
        return run_b07(request, ctx, store, ReportStore(path), lambda: state, comparisons,
                       external_reader=reader, evaluation_sources=sources)
    node = invoke()
    assert node.status == "success", node.model_dump_json()
    report = node.data.report
    assert node.data.newly_stored and report.delivery_state == "not_attempted"
    assert ReportStore(path).get_report(report.report_id, session_id=b.session_id) == report
    retry = invoke()
    assert not retry.data.newly_stored and retry.data.report == report
    assert not report.omitted_claims and all(f.status == "supported" for f in report.verification_findings)
    audit = recheck_external_claims(report, request.composition, store, reader) if reader else ()
    assert all(f.status == "supported" for f in audit)
    print(label, node.outcome, len(report.verified_claims), "claims", len(audit), "external")
    return report, dict(request=request.model_dump(mode="json"), api=node.model_dump(mode="json"),
                        persisted_and_reopened=True, idempotent_retry=True,
                        external_audit=[f.model_dump(mode="json") for f in audit])


def test_original(tmp_path):
    folder = Path(os.environ["B05_PACKET"])
    original = hashes()
    assert len(original) == 5 and all((FIX/"b03"/k).read_bytes() == (SOURCE/k).read_bytes() for k in original)
    files = {p.name: p.read_bytes() for p in folder.iterdir() if p.is_file()}
    packet, manifest = read_folder(files)
    baseline, _, info = links(packet)
    practice = PracticeStore(tmp_path / "original.jsonl")
    tempo = TempoEvaluationStore(tmp_path / "tempo")
    requests = {}
    sources = EvaluationSources(lambda s, k: requests.get((s,k)), HandEvaluationStore(tmp_path/"empty"), tempo)
    for name in ("clean", "mixed"):
        case = prepare_b03_fixture(SOURCE / f"b03-{name}.json", CHART)
        req, ctx = case.request, case.context
        requests[ctx.session_id, req.snapshot_id] = req
        node = run_b03(req, ctx, practice)
        assert node.status == "success"
        verify_reference(node.data, read(SOURCE/"expected-checks.json")["cases"][name])
        s = node.data.snapshot
        assert s.model_dump(mode="json") == read(HERE.parents[1]/"examples/outputs"/f"{name}_snapshot.json")
        assert s.evidence_type == "synthetic_contract_fixture"
        assert all("expected_hand" not in n for n in read(CHART)["notes"])
        assert all("observed_hand" not in e for e in read(SOURCE/f"b03-{name}.json")["virtual_input_batch"]["events"])
        t = run_tempo_evaluation(req, ctx, node.data)
        assert tempo.save(t) and t.metrics.valid_interval_count == (9 if name=="clean" else 3)
        result = dict(source="original handoff / synthetic contract fixtures", sha256=original,
                      b03=node.model_dump(mode="json"), hands=None, tempo=t.model_dump(mode="json"),
                      b06=None, effect=None)
        if name == "mixed":
            assert s == baseline
            ready = check_readiness(packet, store=practice)
            assert ready.status == "applied_evidence_pending" and ready.request is None
            assert ready.adaptation.stage == "confirmed_applied" and len(ready.adaptation.supported)==3
            assert len(ready.blockers) == 7
            result.update(manifest=manifest, identities=info, readiness=ready.model_dump(mode="json"),
                          handoff_sha256={k:hashlib.sha256(v).hexdigest() for k,v in files.items()})
        else:
            assert s.session_id != baseline.session_id
        report, result["b07"] = render(name, tmp_path/"original-reports.jsonl", practice, [s], sources,
                                       external=(folder, packet) if name=="mixed" else None)
        claims = report.verified_claims
        assert result["b07"]["api"]["outcome"] == "partially_supported"
        assert any("HAND_EVALUATION_MISSING" in c.statement for c in claims)
        assert any(c.claim_id.startswith("evaluation:tempo:") for c in claims)
        assert not any(c.claim_type=="conditional_change" for c in claims)
        if name == "mixed":
            assert {c.claim_id.split(":")[1] for c in claims if c.claim_id.startswith("external:")} == {
                "focus", "issued", "applied", "readiness"}
            assert len(result["b07"]["external_audit"]) == 4
        save(name, result, report)
    assert hashes() == original and all((folder/k).read_bytes() == v for k,v in files.items())


def synthetic_flow(session, tmp_path, *, probe_only):
    # Reuse independent DH B03 fixture only. Do not use the original offline packet.
    initial, store, _, sources, state, snapshots = session()
    before, after = snapshots
    def live(s):
        versions = dict(config_version=s.actual_config.config_version, command_epoch=s.command_epoch,
                        geometry_version=s.geometry_version, calibration_version=s.calibration_version)
        return dict(session_id=s.session_id, attempt_id=s.attempt_id, exercise_ref=s.exercise_ref,
                    clock_id=s.clock_id, phase="running", actual_config=s.actual_config.model_dump(),
                    versions=versions)
    first, last = live(before), live(after)
    review = PredeclaredReview(
        review_id="fixture-review", intervention_id="test-link", baseline_snapshot_ref=before.snapshot_id,
        declared_state_version=before.state_version, declaration_ref="fixture-declaration",
        target_range=CommonNoteRange(start_index=1,end_index=7),
        criteria=tuple(ReviewCriterion(criterion_id=metric, metric_name=metric,
            threshold=threshold, operator=operator, required=True) for metric,operator,threshold in (
            ("evaluable_note_count","after_at_least",7), ("unknown_note_count","after_at_most",0),
            ("matched_note_ratio","after_at_least",1))))
    exec_context = dict(schema_version="b04-b05-handoff-context.v1", session_id=before.session_id,
        exercise_ref=before.exercise_ref, baseline_snapshot_ref=before.snapshot_id,
        baseline_attempt_ref=before.attempt_id, baseline_actual_config_ref=before.actual_config_ref,
        initial_live=first, final_live=last, effective_attempt_ref=after.attempt_id,
        effective_attempt_is_test_identifier=False, after_practice_data_available=True,
        applied_clock_id=after.clock_id, applied_actual_config_ref=after.actual_config_ref,
        review_declaration_ref=review.declaration_ref, clock_domains={
            **dict.fromkeys(["issued_at","expires_at","deadline"],"coordinator monotonic milliseconds"),
            "applied_at_ms":"client clock_id milliseconds"})
    changes = [dict(operation="set_practice_range", arguments=dict(start_index=1,end_index=7,reason="test")),
               dict(operation="set_tempo", arguments=dict(bpm=75,reason="test"))]
    ids = ["range","tempo"]
    plan = dict(action="intervene", decision_id="fixture-plan", snapshot_ref=before.snapshot_id,
                proposal_refs=ids, evidence_refs=[before.snapshot_id],
                review_criteria=review.model_dump(mode="json")["criteria"])
    validated = dict(session_id=before.session_id, attempt_ref=before.attempt_id,
        exercise_ref=before.exercise_ref, clock_id=before.clock_id, snapshot_ref=before.snapshot_id,
        proposal_refs=ids, change_set=[dict(c, proposal_id=i, snapshot_ref=before.snapshot_id,
        lifecycle="selected", actual_setting_changed=False) for i,c in zip(ids,changes)],
        expected_versions=first["versions"], expected_phase="running", apply_at="next_segment", expires_at=400)
    ticket = dict(validated, command_id="test-command", decision_id=plan["decision_id"],
                  command_epoch=before.command_epoch, issued_at=100, deadline=200, lifecycle="queued")
    values = dict(last["actual_config"], phase="running")
    outcome = dict(actual_versions=last["versions"], effective_attempt_ref=after.attempt_id,
                   applied_at_ms=before.end_ms+100)
    packet = dict(baseline_snapshot=before.model_dump(mode="json"), execution_context=exec_context,
        coach_plan=plan, validated_plan=dict(validated, validation_id="fixture-validation",
                                            plan_ref=plan["decision_id"]), command_ticket=ticket,
        application_ack=dict(outcome, session_id=before.session_id, command_id=ticket["command_id"],
            result="applied", reason_code="APPLIED", client_clock_id=after.clock_id, applied_values=values),
        intervention_record=dict(outcome, command_ref=ticket["command_id"], intervention_id="test-link",
            requested_values=changes, actual_values=values, lifecycle="confirmed_applied",
            reconciliation_reason="APPLIED"))
    inputs = ComparisonInputs(comparison_id="final-synthetic", review_event_id="fixture-event",
        context=B06Context(session_id=before.session_id, command_epoch=state.command_epoch),
        policy=initial.data.comparability_report.policy)
    comparisons = ComparisonStore(tmp_path/"review.jsonl")
    ready, node = run_b06_if_ready(packet, store=store, inputs=inputs, read_execution_state=lambda:state,
        review=review, after_snapshot_ref=after.snapshot_id, comparison_store=comparisons,
        evaluation_sources=sources)
    assert ready.status == "ready_for_comparison" and not ready.blockers, ready.blockers
    assert node.status == "success" and node.outcome == "comparison_ready"
    result = node.data
    assert result.intervention_comparison.summary_code == "criteria_met"
    assert result.target_review.evaluation.target_samples.evaluable == 7
    assert result.reassessment_event.event_type == "intervention_review_ready"
    assert not result.reassessment_event.automatic_action_allowed
    assert result.evaluation_comparison == initial.data.evaluation_comparison
    comp = (ComparisonStore(comparisons.path), result.comparison_id)
    if not probe_only:
        report, b07 = render("synthetic", tmp_path/"results.jsonl", store, snapshots, sources, comparison=comp)
        assert b07["api"]["outcome"] == "verified"
        assert sum(c.claim_type=="conditional_change" for c in report.verified_claims) == 15
        assert any(c.claim_id.startswith("target-review:") for c in report.verified_claims)
        save("synthetic", dict(source="independent DH test only", packet=packet,
            preparation=ready.model_dump(mode="json"), b06=node.model_dump(mode="json"), b07=b07), report)
        return

    # Diagnostic only: can the same request also carry the issuance-time B05 context?
    folder = tmp_path/"offline"
    folder.mkdir()
    for name, obj in packet.items():
        (folder/f"{name}.json").write_text(json.dumps(obj),encoding="utf8")
    combined, raw = render("probe", tmp_path/"probe.jsonl", store, snapshots, sources,
                           external=(folder, packet), comparison=comp)
    selected = [c for c in combined.verified_claims if c.claim_id.startswith(("external:","target-review:"))]
    assert any(c.claim_id.startswith("external:applied:") for c in selected)
    stale = any(c.claim_id.startswith("external:readiness:") and "보완 대기" in c.statement for c in selected)
    met = any(c.claim_id.startswith("target-review:") and "기준 충족" in c.statement for c in selected)
    assert met
    probe = dict(source="synthetic diagnostic only", actual_preflight=ready.status,
                 consistent=not (stale and met), b07=raw,
                 b06_summary=result.intervention_comparison.summary_code,
                 b07_outcome=raw["api"]["outcome"], claims=[c.model_dump(mode="json") for c in selected])
    (HERE/"probe.json").write_text(json.dumps(probe, ensure_ascii=False, indent=2)+"\n", encoding="utf8")
    assert probe["consistent"], "B07_STALE_READINESS_WITH_COMPLETED_TARGET"


def test_synthetic(session, tmp_path):
    synthetic_flow(session, tmp_path, probe_only=False)


def test_current_readiness_consistency(session, tmp_path):
    synthetic_flow(session, tmp_path, probe_only=True)

"""Synthetic DH chain only. Exercise the same evidence assembly used by S-18 and S-19."""
import pytest

from test_target_review import (GOALS, attempt_factory, b06_fixture, case, comparison_policy,
                                context, evaluation_fixture, exercise, request_factory)
from pthoven_analysis.comparison import CommonNoteRange
from pthoven_analysis.comparison_storage import ComparisonStore
from pthoven_analysis.reassessment_readiness import run_b06_if_ready
from pthoven_analysis.report_contracts import (EvidenceBundle, ReportDraft, ReportEvidenceReference,
                                                 ReportPolicy, ReportRequest)
from pthoven_analysis.report_evidence import assemble_report_evidence
from pthoven_analysis.report_external import KEYS
from pthoven_analysis.report_verification import review_unsupported_explanations


@pytest.fixture
def chain(case, tmp_path):
    packet, args, state = case
    ticket = packet["command_ticket"]
    packet["validated_plan"] = dict(ticket, validation_id="validation", plan_ref=ticket["decision_id"])
    packet["coach_plan"]["review_criteria"] = [c.model_dump() for c in GOALS]
    args["review"] = args["review"].model_copy(update={
        "target_range": CommonNoteRange(start_index=0, end_index=3), "criteria": GOALS})
    comparisons = ComparisonStore(tmp_path / "status.jsonl")
    ready, node = run_b06_if_ready(packet, **args, read_execution_state=lambda: state,
                                   comparison_store=comparisons)
    assert ready.request and node.status == "success"
    report = node.data.comparability_report
    ids = (report.before_attempt_id, report.after_attempt_id)
    scope = dict(session_id=report.session_id, attempt_ids=ids)
    request = ReportRequest(report_id="status", purpose="test", **scope)

    class Reader:
        def read(self, ref):
            return packet.get(ref.evidence_kind)

    def assemble(include_target=True):
        refs = [ReportEvidenceReference(evidence_kind="practice_snapshot", evidence_ref=sid,
                session_id=report.session_id, attempt_ids=(aid,)) for aid, sid in zip(
                    ids, (report.before_snapshot_ref, report.after_snapshot_ref))]
        refs.extend(ReportEvidenceReference(evidence_kind=k, evidence_ref=packet[k][key],
                    session_id=report.session_id, attempt_ids=ids[:1])
                    for k, key in KEYS.items() if k in packet)
        if include_target:
            refs.append(ReportEvidenceReference(evidence_kind="target_review",
                        evidence_ref=node.data.comparison_id, **scope))
        return assemble_report_evidence(request, EvidenceBundle(references=tuple(refs), **scope),
                                        args["store"], comparisons, Reader())
    return packet, assemble


def test_stale_draft_cannot_reintroduce_pending(chain):
    _, assemble = chain
    past = assemble(False)
    pending, = [c for c in past.external_claims if c.claim_id.startswith("external:readiness:")]
    current = assemble()
    target, = current.target_claims
    assert "사전 기준 충족" in target.statement
    assert pending not in current.external_claims
    policy = ReportPolicy(policy_version="test")
    draft = ReportDraft(report_id="status", session_id=current.session_id,
        attempt_ids=current.attempt_ids, policy_version="test", summary="test",
        observations=(target.statement,), uncertainties=(pending.statement,),
        actual_actions=(), changes=(), next_practice=(), claims=(pending, target),
        evidence_refs=target.evidence_refs)
    checked = review_unsupported_explanations(draft, current, policy)
    assert checked.verified_claims == (target,)
    assert checked.omitted_claims[0].reason_codes == ("CONFLICTING_CURRENT_REVIEW_STATUS",)


@pytest.mark.parametrize("field", ["intervention", "command", "session", "attempt", "snapshot", "missing"])
def test_no_promotion_across_unverified_links(chain, field):
    packet, assemble = chain
    assert assemble().target_claims
    if field == "intervention":
        packet["intervention_record"]["intervention_id"] = "other"
    elif field == "command":
        packet["command_ticket"]["command_id"] = packet["application_ack"]["command_id"] = "other"
        packet["intervention_record"]["command_ref"] = "other"
    elif field == "session":
        packet["execution_context"]["session_id"] = "other"
    elif field == "attempt":
        for key in ("application_ack", "intervention_record", "execution_context"):
            packet[key]["effective_attempt_ref"] = "other"
        packet["execution_context"]["final_live"]["attempt_id"] = "other"
    elif field == "snapshot":
        packet["execution_context"]["baseline_snapshot_ref"] = "other"
    else:
        del packet["application_ack"]
    assert not assemble().target_claims

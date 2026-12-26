"""Independent synthetic B-03 records, score indices 4..5. No SE handoff data."""
import json
import os
from pathlib import Path

import pytest
from pydantic import ValidationError

from test_intervention_adapter import (attempt_factory, b06_fixture, case, comparison_policy,
                                        context, evaluation_fixture, exercise, request_factory)
from pthoven_analysis.b06 import B06Request, B06Context, B06ExecutionState, run_b06
from pthoven_analysis.b07 import B07Context, B07Request, run_b07
from pthoven_analysis.comparison import CommonNoteRange, ComparisonPolicy
from pthoven_analysis.comparison_storage import ComparisonStore
from pthoven_analysis.intervention import InterventionEvidence, PredeclaredReview, ReviewCriterion
from pthoven_analysis.reassessment_readiness import run_b06_if_ready
from pthoven_analysis.report_contracts import (EvidenceBundle, ReportCompositionRequest,
    ReportEvidenceReference, ReportPolicy, ReportRequest)
from pthoven_analysis.report_storage import ReportStore
from pthoven_analysis.storage import PracticeRecord, PracticeStore


def criterion(name, op, threshold, required=True):
    return ReviewCriterion(criterion_id=name, metric_name=name, operator=op,
                           threshold=threshold, required=required)


GOALS = (criterion("matched_note_ratio", "after_at_least", 1),
         criterion("evaluable_note_count", "after_at_least", 2),
         criterion("unknown_note_count", "after_at_most", 0))
TARGET = CommonNoteRange(start_index=4, end_index=5)


@pytest.fixture
def session(attempt_factory, tmp_path):
    def build(*, wrong=(), unknown=(), criteria=GOALS, prior_unknown=False, wide=False,
              minimum=1):
        baseline = dict(unknown=(5,)) if prior_unknown else dict(wrong=(4,), missed=(5,))
        before = attempt_factory(1, start_index=4, end_index=5, **baseline)
        after = attempt_factory(2, start_index=0 if wide else 4, end_index=5, wrong=wrong,
                                unknown=unknown, error_ms=30.0)
        b = before.snapshot
        a = after.snapshot.model_copy(update={"intervention_refs": ("synthetic-focus",),
            "evidence_refs": (*after.snapshot.evidence_refs, "synthetic-focus")})
        original = PracticeStore(tmp_path / "practice_records.jsonl")
        store = PracticeStore(tmp_path / "linked.jsonl")
        for snapshot, attempt in ((b, before), (a, after)):
            store.save(PracticeRecord(schema_version="practice-record.v1", snapshot=snapshot,
                alignment=attempt.alignment,
                quality=original.get_quality(snapshot.quality_ref, session_id=b.session_id)))
        intervention = InterventionEvidence(
            intervention_id="synthetic-focus", command_ref="synthetic-command", session_id=b.session_id,
            baseline_snapshot_ref=b.snapshot_id, lifecycle="confirmed_applied",
            effective_attempt_ref=a.attempt_id, actual_config=a.actual_config,
            actual_config_ref=a.actual_config_ref, applied_at_ms=b.end_ms+100, applied_clock_id=a.clock_id,
            review_declaration_ref="synthetic-declaration", reconciliation_reason=None,
            evidence_refs=("synthetic-command", "synthetic-declaration"))
        review = PredeclaredReview(review_id="synthetic-review", intervention_id="synthetic-focus",
            baseline_snapshot_ref=b.snapshot_id, declared_state_version=b.state_version,
            declaration_ref="synthetic-declaration", criteria=criteria, target_range=TARGET)
        policy = ComparisonPolicy(policy_version="target-test.v1", min_evaluable_notes=minimum,
                                  min_timing_samples=2, max_excluded_note_ratio=0.5,
                                  max_timing_excluded_ratio=0.5)
        request = B06Request(comparison_id="synthetic-comparison", review_event_id="synthetic-event",
            before_snapshot_ref=b.snapshot_id, after_snapshot_ref=a.snapshot_id,
            intervention=intervention, review=review, policy=policy)
        ctx = B06Context(session_id=b.session_id, command_epoch=a.command_epoch)
        state = B06ExecutionState(**ctx.model_dump(), cancelled=False, session_ended=False)
        return request, ctx, store, lambda: state
    return build


def report_for(args, comparisons, tmp_path):
    req, ctx, store, state = args
    refs = (req.before_snapshot_ref, req.after_snapshot_ref)
    ids = tuple(store.get_snapshot(ref, session_id=ctx.session_id).attempt_id for ref in refs)
    scope = dict(session_id=ctx.session_id, attempt_ids=ids)
    references = [ReportEvidenceReference(evidence_ref=ref, evidence_kind="practice_snapshot",
        session_id=ctx.session_id, attempt_ids=(aid,)) for ref, aid in zip(refs, ids)]
    references.append(ReportEvidenceReference(evidence_kind="target_review",
                                             evidence_ref=req.comparison_id, **scope))
    request = B07Request(composition=ReportCompositionRequest(
        report_request=ReportRequest(report_id="test-target", purpose="synthetic", **scope),
        evidence_bundle=EvidenceBundle(references=tuple(references), **scope),
        policy=ReportPolicy(policy_version="target.v1")))
    result = run_b07(request, B07Context(**ctx.model_dump(), allowed_attempt_ids=ids), store,
                     ReportStore(tmp_path / "reports.jsonl"), state, comparisons)
    assert result.status == "success", result.model_dump_json()
    return result.data.report


@pytest.mark.parametrize("name,wrong,unknown,count,matched,ratio,status,text", [
    ("both", (), (), 2, 2, 1.0, "met", "사전 기준 충족"),
    ("one_wrong", (5,), (), 2, 1, 0.5, "not_met", "사전 기준 미충족"),
    ("one_unknown", (), (5,), 1, 1, 1.0, "unavailable", "관측 부족"),
    ("both_unknown", (), (4, 5), 0, 0, None, "unavailable", "관측 부족"),
])
def test_target(session, tmp_path, name, wrong, unknown, count, matched, ratio, status, text):
    args = session(wrong=wrong, unknown=unknown)
    comparisons = ComparisonStore(tmp_path / "comparison.jsonl")
    node = run_b06(*args, comparison_store=comparisons)
    assert node.status == "success", node.model_dump_json()
    r = node.data
    e = r.target_review.evaluation
    assert e.evaluation_status == status
    assert e.target_samples.matched == matched
    assert e.observation_status == ("insufficient" if unknown else "sufficient")
    available, excluded, goal = e.criterion_results
    assert available.observed_value == count and excluded.observed_value == 2-count
    assert available.denominator == excluded.denominator == 2
    assert goal.denominator == count and goal.excluded_count == len(unknown)
    assert goal.observed_value == (None if unknown else ratio)
    assert goal.status == status and goal.note_range == TARGET
    assert all(c.scope == "followup_target" for c in e.criterion_results)
    assert r.comparability_report.common_metrics.after.matched_note_ratio == ratio
    if count:
        assert r.intervention_comparison.criterion_evaluation == e
        assert [d.metric_name for d in r.intervention_comparison.metric_deltas] == ["matched_note_ratio"]
    else:
        assert node.outcome == "insufficient_comparison" and r.intervention_comparison is None
    if unknown:
        assert "OBSERVATION_INSUFFICIENT" in r.reassessment_event.reason_codes
        assert r.reassessment_event.event_type == "intervention_review_deferred"
    report = report_for(args, comparisons, tmp_path)
    claim, = [c for c in report.verified_claims if c.claim_id.startswith("target-review:")]
    assert text in claim.statement
    if directory := os.environ.get("B06_TARGET_OUTPUT"):
        out = Path(directory)
        out.mkdir(exist_ok=True, parents=True)
        (out / f"{name}.json").write_text(json.dumps(dict(
            source="independent synthetic DH case", b06=node.model_dump(mode="json"),
            b07_claim=claim.model_dump(mode="json")), indent=2, ensure_ascii=False)+"\n", encoding="utf8")


def test_after_timing_without_before(session):
    timing = criterion("timing_mae_ms", "after_at_most", 30)
    node = run_b06(*session(criteria=(*GOALS, timing)))
    assert node.data.target_review.evaluation.criterion_results[-1].observed_value == 30
    assert all(x.metric_name != "timing_mae_ms" for x in node.data.intervention_comparison.metric_deltas)


def test_relative_timing_cannot_be_reconstructed(session):
    timing = criterion("timing_mae_ms", "min_improvement", 10)
    item = run_b06(*session(criteria=(*GOALS, timing))).data.target_review.evaluation.criterion_results[-1]
    assert item.scope == "common" and item.status == "unavailable" and item.observed_value is None
    assert item.denominator == 0 and item.excluded_count == 2
    assert "NO_COMMON_TIMING_SAMPLES" in item.exclusion_reasons


def test_target_is_not_common_or_full_attempt(session):
    node = run_b06(*session(prior_unknown=True, wide=True, wrong=(5,)))
    assert node.data.comparability_report.common_metrics.after.matched_note_ratio == 1
    evaluation = node.data.target_review.evaluation
    assert evaluation.criterion_results[-1].observed_value == 0.5
    assert evaluation.evaluation_status == "not_met"


def test_absolute_despite_s16_minimum(session):
    node = run_b06(*session(minimum=3))
    assert node.data.intervention_comparison is None
    assert node.data.target_review.evaluation.evaluation_status == "met"
    assert node.data.reassessment_event.event_type == "intervention_review_deferred"


def test_no_implicit_full_coverage_without_quality_rows(session):
    node = run_b06(*session(criteria=(GOALS[0],), unknown=(5,)))
    assert node.data.target_review.evaluation.evaluation_status == "unavailable"


def test_quality_alone_is_not_performance_success(session):
    node = run_b06(*session(criteria=GOALS[1:]))
    evaluation = node.data.target_review.evaluation
    assert evaluation.observation_status == "sufficient"
    assert evaluation.evaluation_status == "unavailable"


def test_invalid_review_scope_blocks_request(case):
    packet, args, state = case
    args["review"] = args["review"].model_copy(update={"target_range": TARGET})
    ready, result = run_b06_if_ready(packet, **args, read_execution_state=lambda: state)
    assert ready.request is result is None and "REVIEW_TARGET_OUTSIDE_CONFIG" in ready.blockers


@pytest.mark.parametrize("name,op,value", [
    ("evaluable_note_count", "min_improvement", 2),
    ("unknown_note_count", "after_at_least", 0),
    ("unknown_note_count", "after_at_most", 0.5),
    ("unknown_note_count", "after_at_most", -1),
    ("unknown_note_count", "after_at_most", True),
    ("matched_note_ratio", "after_at_least", 1.01),
    ("other", "after_at_most", 1),
    ("timing_mae_ms", "bad", 0),
])
def test_invalid_criterion(name, op, value):
    with pytest.raises(ValidationError):
        criterion(name, op, value)


def test_predeclared_scope_validation(session):
    review = session()[0].review.model_dump()
    for target in (None, dict(start_index=4, end_index=4)):
        with pytest.raises(ValidationError):
            PredeclaredReview.model_validate(dict(review, target_range=target))


@pytest.mark.parametrize("change", ["missing", "modified", "invalid", "valid"])
def test_adapter_quality(case, change):
    packet, args, state = case
    packet["coach_plan"]["review_criteria"] = [c.model_dump() for c in GOALS]
    args["review"] = args["review"].model_copy(update={
        "target_range": CommonNoteRange(start_index=0, end_index=3), "criteria": GOALS})
    if change == "missing":
        args["review"] = None
    if change == "modified":
        packet["coach_plan"]["review_criteria"][0]["threshold"] = 0.5
    if change == "invalid":
        packet["coach_plan"]["review_criteria"][1]["operator"] = "max_degradation"
    ready, result = run_b06_if_ready(packet, **args, read_execution_state=lambda: state)
    if change == "valid":
        assert ready.status == "ready_for_comparison" and result.status == "success"
        assert result.data.target_review.evaluation.evaluation_status == "met"
    else:
        assert ready.request is result is None and ready.blockers


def test_b07_rejects_changed_target(session, tmp_path):
    args = session(unknown=(5,))
    store = ComparisonStore(tmp_path / "comparison.jsonl")
    assert run_b06(*args, comparison_store=store).status == "success"
    row = json.loads(store.path.read_text(encoding="utf8"))
    row["result"]["target_review"]["review"]["criteria"][0]["threshold"] = 0.5
    # Even if the final status stays unavailable the rechecked threshold differs.
    store.path.write_text(json.dumps(row)+"\n", encoding="utf8")
    report = report_for(args, store, tmp_path)
    assert not any(c.claim_id.startswith("target-review:") for c in report.verified_claims)

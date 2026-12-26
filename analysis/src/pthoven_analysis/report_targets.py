"""Replay the requested B-06 target against authorized B-03 originals."""
from .b06 import B06Result
from .comparison import (ComparisonContext, ComparisonRequest, compare_attempt_conditions)
from .intervention import check_predeclared_criteria, compute_supported_deltas
from .report_contracts import ReportClaim


def target_claim(result: B06Result, snapshots, alignments) -> ReportClaim:
    saved = result.target_review
    report = result.comparability_report
    before = snapshots[report.before_snapshot_ref]
    after = snapshots[report.after_snapshot_ref]
    alignment = alignments[after.alignment_ref]
    replay = compare_attempt_conditions(ComparisonRequest(
        before_snapshot=before, after_snapshot=after,
        before_alignment=alignments[before.alignment_ref], after_alignment=alignment,
        policy=report.policy), ComparisonContext(session_id=report.session_id))
    if replay.status != "success" or replay.data != report:
        raise ValueError("TARGET_COMPARISON_MISMATCH")
    evaluation = check_predeclared_criteria(
        compute_supported_deltas(report), saved.review, saved.intervention,
        before, after, after_alignment=alignment, metric_support=report.metric_support)
    if evaluation != saved.evaluation:
        raise ValueError("TARGET_EVALUATION_MISMATCH")

    target = saved.review.target_range
    text = f"후속 연습 {target.start_index + 1}~{target.end_index + 1}번째 음표의 재평가 결과"
    samples = evaluation.target_samples
    if evaluation.observation_status == "insufficient":
        text += "는 관측 부족으로 판정 보류입니다."
    elif evaluation.evaluation_status == "met":
        text += "는 사전 기준 충족입니다."
    elif evaluation.evaluation_status == "not_met":
        text += "는 사전 기준 미충족입니다."
    else:
        text += "는 근거 부족으로 판정 보류입니다."
    if samples:
        text += (f" 대상 {target.note_count}개 중 평가 가능 {samples.evaluable}개, "
                 f"관측 불가 {samples.unknown}개, 일치 {samples.matched}개입니다.")
    pending = evaluation.evaluation_status == "unavailable"
    return ReportClaim(
        claim_id=f"target-review:{result.comparison_id}",
        claim_type="uncertainty" if pending else "observation",
        section="uncertainties" if pending else "observations",
        statement=text, session_id=report.session_id,
        attempt_ids=(before.attempt_id, after.attempt_id),
        evidence_refs=tuple(sorted({result.comparison_id, *evaluation.evidence_refs})))

"""S-19: independent report claim verification."""

from __future__ import annotations
from .report_external import ExternalEvidenceReader
from .evaluation_links import EvaluationSources

from .contracts import (
    FrozenContract,
    Text,
)

from .report_contracts import (
    ReportClaim,
    ReportDraft,
    ReportPolicy,
    VerificationFinding,
    OmittedClaim,
)

from .report_evidence import AssembledReportEvidence

from .report import (
    NumericReportFact,
    render_numeric_facts,
    _make_practice_claim,
)

from .comparison import (
    match_exercise_scope,
    compare_actual_conditions,
    recompute_common_metrics,
    check_metric_support,
)

from .intervention import compute_supported_deltas

from .report import _make_comparison_claim

from .contracts import Diagnostic, NodeResult

from .report_contracts import (
    ReportCompositionRequest,
    ReportRequest,
    ReportVerificationRequest,
    DeliveryContext,
    RenderedSection,
    VerifiedReport,
)

from .report import generate_explanations

from .report_evidence import assemble_report_evidence

from .storage import PracticeStore, StorageError

from .comparison_storage import ComparisonStore

from typing import Literal

# --------------------------------------------------
# 1. Internal verification result
# --------------------------------------------------


class ClaimVerificationResult(FrozenContract):

    session_id: Text

    attempt_ids: tuple[Text, ...]

    verified_claims: tuple[ReportClaim, ...]

    omitted_claims: tuple[OmittedClaim, ...]

    verification_findings: tuple[
        VerificationFinding, ...
    ]

    evidence_refs: tuple[Text, ...]


# --------------------------------------------------
# 2. Shared verification scope
# --------------------------------------------------


def _validate_verification_scope(
    draft: ReportDraft,
    evidence: AssembledReportEvidence,
    policy: ReportPolicy,
) -> None:

    if draft.session_id != evidence.session_id:

        raise ValueError(
            "VERIFICATION_SESSION_MISMATCH"
        )

    if set(draft.attempt_ids) != set(
        evidence.attempt_ids
    ):

        raise ValueError(
            "VERIFICATION_ATTEMPT_SCOPE_MISMATCH"
        )

    if draft.policy_version != policy.policy_version:

        raise ValueError(
            "VERIFICATION_POLICY_VERSION_MISMATCH"
        )


# --------------------------------------------------
# 3. Build expected numeric claims
# --------------------------------------------------


def _build_expected_numeric_claims(
    evidence: AssembledReportEvidence,
    policy: ReportPolicy,
) -> dict[
    tuple[str, str],
    tuple[NumericReportFact, ReportClaim],
]:

    numeric_facts = render_numeric_facts(
        evidence,
        policy,
    )

    expected = {}

    for fact in numeric_facts.practice_facts:

        key = (
            fact.snapshot_ref,
            fact.metric_name,
        )

        if key in expected:

            raise ValueError(
                "DUPLICATE_EXPECTED_NUMERIC_FACT"
            )

        expected[key] = (
            fact,
            _make_practice_claim(fact),
        )

    return expected


# --------------------------------------------------
# 4. Verify one numeric claim
# --------------------------------------------------


def _verify_single_numeric_claim(
    claim: ReportClaim,
    expected: dict[
        tuple[str, str],
        tuple[NumericReportFact, ReportClaim],
    ],
    evidence: AssembledReportEvidence,
    policy: ReportPolicy,
) -> VerificationFinding:

    def finding(status, *reasons):

        return VerificationFinding(

            claim_id=claim.claim_id,

            status=status,

            reason_codes=tuple(reasons),

            evidence_refs=claim.evidence_refs,
        )

    if claim.session_id != evidence.session_id:

        return finding(
            "unsupported",
            "NUMERIC_CLAIM_SESSION_MISMATCH",
        )

    if len(claim.attempt_ids) != 1:

        return finding(
            "unsupported",
            "NUMERIC_CLAIM_ATTEMPT_SCOPE_INVALID",
        )

    if claim.attempt_ids[0] not in evidence.attempt_ids:

        return finding(
            "unsupported",
            "NUMERIC_CLAIM_ATTEMPT_SCOPE_MISMATCH",
        )

    if claim.section not in policy.included_sections:

        return finding(
            "unsupported",
            "NUMERIC_CLAIM_SECTION_NOT_ALLOWED",
        )

    if len(claim.evidence_refs) != 1:

        return finding(
            "unverifiable",
            "NUMERIC_CLAIM_EVIDENCE_SCOPE_INVALID",
        )

    snapshot_ref = claim.evidence_refs[0]

    if claim.metric_name is None:

        return finding(
            "unsupported",
            "NUMERIC_CLAIM_METRIC_MISSING",
        )

    key = (
        snapshot_ref,
        claim.metric_name,
    )

    original = expected.get(key)

    if original is None:

        return finding(
            "unverifiable",
            "NUMERIC_CLAIM_ORIGINAL_FACT_NOT_FOUND",
        )

    fact, expected_claim = original

    reasons = []

    if claim.attempt_ids != (fact.attempt_id,):

        reasons.append(
            "NUMERIC_CLAIM_ATTEMPT_MISMATCH"
        )

    if claim.value != fact.value:

        reasons.append(
            "NUMERIC_CLAIM_VALUE_MISMATCH"
        )

    if claim.unit != fact.unit:

        reasons.append(
            "NUMERIC_CLAIM_UNIT_MISMATCH"
        )

    if claim.denominator != fact.denominator:

        reasons.append(
            "NUMERIC_CLAIM_DENOMINATOR_MISMATCH"
        )

    if claim.excluded_count != fact.excluded_count:

        reasons.append(
            "NUMERIC_CLAIM_EXCLUDED_COUNT_MISMATCH"
        )

    if (
        claim.unavailable_reason
        != fact.unavailable_reason
    ):

        reasons.append(
            "NUMERIC_CLAIM_UNAVAILABLE_REASON_MISMATCH"
        )

    if claim.section != expected_claim.section:

        reasons.append(
            "NUMERIC_CLAIM_SECTION_MISMATCH"
        )

    # Structured numeric values alone do not prove
    # that the natural-language statement is correct.

    if claim.statement != expected_claim.statement:

        reasons.append(
            "NUMERIC_CLAIM_STATEMENT_MISMATCH"
        )

    if reasons:

        return finding(
            "unsupported",
            *reasons,
        )

    return finding(
        "supported",
        "NUMERIC_CLAIM_VERIFIED",
    )


# --------------------------------------------------
# 5. S-19: Verify numeric claims
# --------------------------------------------------


def verify_numeric_claims(
    draft: ReportDraft,
    evidence: AssembledReportEvidence,
    policy: ReportPolicy,
) -> ClaimVerificationResult:
    """
    Verify practice numeric claims against resolved
    original evidence.

    The caller must resolve evidence from trusted
    stores before invoking this function.

    Comparison claims, actions, explanations and
    recommendations are handled by other S-19 steps.

    This function does not deliver a report.
    """

    draft = ReportDraft.model_validate(
        draft.model_dump()
    )

    evidence = AssembledReportEvidence.model_validate(
        evidence.model_dump()
    )

    policy = ReportPolicy.model_validate(
        policy.model_dump()
    )

    _validate_verification_scope(
        draft,
        evidence,
        policy,
    )

    expected = _build_expected_numeric_claims(
        evidence,
        policy,
    )

    verified = []

    omitted = []

    findings = []

    verified_refs = set()

    seen_metric_keys = set()

    for claim in draft.claims:

        if claim.claim_type != "numeric_fact":

            continue

        finding = _verify_single_numeric_claim(
            claim,
            expected,
            evidence,
            policy,
        )

        if finding.status == "supported":

            key = (
                claim.evidence_refs[0],
                claim.metric_name,
            )

            if key in seen_metric_keys:

                finding = VerificationFinding(

                    claim_id=claim.claim_id,

                    status="unsupported",

                    reason_codes=(
                        "DUPLICATE_NUMERIC_METRIC_CLAIM",
                    ),

                    evidence_refs=claim.evidence_refs,
                )

            else:

                seen_metric_keys.add(key)

        findings.append(finding)

        if finding.status == "supported":

            verified.append(claim)

            verified_refs.update(
                claim.evidence_refs
            )

        else:

            omitted.append(
                OmittedClaim(

                    claim=claim,

                    reason_codes=finding.reason_codes,
                )
            )

    return ClaimVerificationResult(

        session_id=draft.session_id,

        attempt_ids=draft.attempt_ids,

        verified_claims=tuple(verified),

        omitted_claims=tuple(omitted),

        verification_findings=tuple(findings),

        evidence_refs=tuple(sorted(verified_refs)),
    )

# --------------------------------------------------
# 6. Revalidate original comparison evidence
# --------------------------------------------------


def _revalidate_comparison_evidence(
    evidence: AssembledReportEvidence,
) -> None:
    """
    Recheck stored comparison results against
    their original practice evidence.

    Reuse existing calculation functions without
    executing coaching commands or other nodes.
    """

    authorized = {
        (
            reference.evidence_kind,
            reference.evidence_ref,
        )
        for reference in evidence.resolved_references
    }

    snapshots = {
        snapshot.snapshot_id: snapshot
        for snapshot in evidence.snapshots
    }

    alignments = {
        alignment.alignment_id: alignment
        for alignment in evidence.alignments
    }

    for result in evidence.comparisons:

        comparison_ref = result.comparison_id

        required_refs = {
            ("comparability_report", comparison_ref),
            ("intervention_comparison", comparison_ref),
        }

        if not required_refs.issubset(authorized):

            continue

        report = result.comparability_report

        comparison = result.intervention_comparison

        if report.comparison_scope == "not_comparable":

            continue

        if comparison is None:

            continue

        before = snapshots.get(
            report.before_snapshot_ref
        )

        after = snapshots.get(
            report.after_snapshot_ref
        )

        if before is None or after is None:

            raise ValueError(
                "VERIFICATION_COMPARISON_SNAPSHOT_MISSING"
            )

        before_alignment = alignments.get(
            before.alignment_ref
        )

        after_alignment = alignments.get(
            after.alignment_ref
        )

        if (
            before_alignment is None
            or after_alignment is None
        ):

            raise ValueError(
                "VERIFICATION_COMPARISON_ALIGNMENT_MISSING"
            )

        expected_scope = match_exercise_scope(
            before,
            after,
        )

        if report.exercise_scope != expected_scope:

            raise ValueError(
                "STORED_EXERCISE_SCOPE_MISMATCH"
            )

        expected_conditions = compare_actual_conditions(
            before,
            after,
        )

        if (
            report.condition_comparison
            != expected_conditions
        ):

            raise ValueError(
                "STORED_COMPARISON_CONDITION_MISMATCH"
            )

        expected_common = recompute_common_metrics(
            before,
            after,
            before_alignment,
            after_alignment,
        )

        if report.common_metrics != expected_common:

            raise ValueError(
                "STORED_COMMON_METRIC_MISMATCH"
            )

        expected_support = check_metric_support(
            before,
            after,
            expected_common,
            report.policy,
        )

        if report.metric_support != expected_support:

            raise ValueError(
                "STORED_METRIC_SUPPORT_MISMATCH"
            )

        expected_deltas = compute_supported_deltas(
            report
        )

        if (
            comparison.metric_deltas
            != expected_deltas.metric_deltas
        ):

            raise ValueError(
                "STORED_INTERVENTION_DELTA_MISMATCH"
            )


# --------------------------------------------------
# 7. Build expected comparison claims
# --------------------------------------------------


def _build_expected_comparison_claims(
    evidence: AssembledReportEvidence,
    policy: ReportPolicy,
) -> dict:

    _revalidate_comparison_evidence(evidence)

    numeric_facts = render_numeric_facts(
        evidence,
        policy,
    )

    expected = {}

    for fact in numeric_facts.comparison_facts:

        key = (
            fact.comparison_ref,
            fact.metric_name,
        )

        if key in expected:

            raise ValueError(
                "DUPLICATE_EXPECTED_COMPARISON_CLAIM"
            )

        expected[key] = (
            fact,
            _make_comparison_claim(fact),
        )

    return expected


# --------------------------------------------------
# 8. Verify conditional comparison claims
# --------------------------------------------------


def _verify_single_comparison_claim(
    claim: ReportClaim,
    expected: dict,
    evidence: AssembledReportEvidence,
    policy: ReportPolicy,
) -> VerificationFinding:

    def finding(status, *reasons):

        return VerificationFinding(
            claim_id=claim.claim_id,
            status=status,
            reason_codes=tuple(reasons),
            evidence_refs=claim.evidence_refs,
        )

    if claim.session_id != evidence.session_id:

        return finding(
            "unsupported",
            "COMPARISON_CLAIM_SESSION_MISMATCH",
        )

    if len(claim.attempt_ids) != 2:

        return finding(
            "unsupported",
            "COMPARISON_CLAIM_ATTEMPT_SCOPE_INVALID",
        )

    if not set(claim.attempt_ids).issubset(
        evidence.attempt_ids
    ):

        return finding(
            "unsupported",
            "COMPARISON_CLAIM_ATTEMPT_SCOPE_MISMATCH",
        )

    if claim.section != "changes":

        return finding(
            "unsupported",
            "COMPARISON_CLAIM_SECTION_MISMATCH",
        )

    if claim.section not in policy.included_sections:

        return finding(
            "unsupported",
            "COMPARISON_CLAIM_SECTION_NOT_ALLOWED",
        )

    authorized_comparisons = {
        reference.evidence_ref
        for reference in evidence.resolved_references
        if reference.evidence_kind == (
            "intervention_comparison"
        )
    }

    comparison_refs = (
        set(claim.evidence_refs)
        & authorized_comparisons
    )

    if len(comparison_refs) != 1:

        return finding(
            "unverifiable",
            "COMPARISON_CLAIM_REFERENCE_INVALID",
        )

    comparison_ref = next(
        iter(comparison_refs)
    )

    key = (
        comparison_ref,
        claim.metric_name,
    )

    original = expected.get(key)

    if original is None:

        return finding(
            "unverifiable",
            "COMPARISON_CLAIM_ORIGINAL_FACT_NOT_FOUND",
        )

    fact, expected_claim = original

    reasons = []

    if (
        claim.attempt_ids
        != expected_claim.attempt_ids
    ):

        reasons.append(
            "COMPARISON_CLAIM_ATTEMPT_ORDER_MISMATCH"
        )

    if set(claim.evidence_refs) != set(
        expected_claim.evidence_refs
    ):

        reasons.append(
            "COMPARISON_CLAIM_EVIDENCE_MISMATCH"
        )

    if claim.value != fact.delta:

        reasons.append(
            "COMPARISON_CLAIM_DELTA_MISMATCH"
        )

    if claim.unit != fact.unit:

        reasons.append(
            "COMPARISON_CLAIM_UNIT_MISMATCH"
        )

    if claim.excluded_count != fact.excluded_count:

        reasons.append(
            "COMPARISON_CLAIM_EXCLUDED_COUNT_MISMATCH"
        )

    if (
        claim.denominator
        != expected_claim.denominator
    ):

        reasons.append(
            "COMPARISON_CLAIM_DENOMINATOR_MISMATCH"
        )

    if claim.unavailable_reason is not None:

        reasons.append(
            "COMPARISON_CLAIM_UNAVAILABLE_REASON_INVALID"
        )

    # Verify the entire statement, including:
    # before/after values, sample counts,
    # comparison conditions and limitations.

    if claim.statement != expected_claim.statement:

        reasons.append(
            "COMPARISON_CLAIM_STATEMENT_MISMATCH"
        )

    if reasons:

        return finding(
            "unsupported",
            *reasons,
        )

    return finding(
        "supported",
        "COMPARISON_CLAIM_VERIFIED",
    )


# --------------------------------------------------
# 9. Verify actual action claims
# --------------------------------------------------


def _verify_actual_action_claim(
    claim: ReportClaim,
    evidence: AssembledReportEvidence,
    policy: ReportPolicy,
) -> VerificationFinding:

    def finding(status, *reasons):

        return VerificationFinding(
            claim_id=claim.claim_id,
            status=status,
            reason_codes=tuple(reasons),
            evidence_refs=claim.evidence_refs,
        )

    if claim.session_id != evidence.session_id:

        return finding(
            "unsupported",
            "ACTION_CLAIM_SESSION_MISMATCH",
        )

    if not claim.attempt_ids:

        return finding(
            "unsupported",
            "ACTION_CLAIM_ATTEMPT_SCOPE_MISSING",
        )

    if not set(claim.attempt_ids).issubset(
        evidence.attempt_ids
    ):

        return finding(
            "unsupported",
            "ACTION_CLAIM_ATTEMPT_SCOPE_MISMATCH",
        )

    if claim.section != "actual_actions":

        return finding(
            "unsupported",
            "ACTION_CLAIM_SECTION_MISMATCH",
        )

    if claim.section not in policy.included_sections:

        return finding(
            "unsupported",
            "ACTION_CLAIM_SECTION_NOT_ALLOWED",
        )

    if not claim.evidence_refs:

        return finding(
            "unverifiable",
            "ACTION_CLAIM_EVIDENCE_MISSING",
        )

    if claim in evidence.external_claims:
        return finding("supported", "EXTERNAL_ACTION_VERIFIED")
    if claim.claim_id.startswith("external:"):
        return finding("unverifiable", "EXTERNAL_ACTION_CHANGED_OR_MISSING")

    return finding(
        "unverifiable",
        "ORIGINAL_ACTION_EVIDENCE_NOT_RESOLVED",
    )


# --------------------------------------------------
# 10. S-19: Verify action and scope claims
# --------------------------------------------------


def verify_action_and_scope_claims(
    draft: ReportDraft,
    evidence: AssembledReportEvidence,
    policy: ReportPolicy,
) -> ClaimVerificationResult:
    """
    Verify conditional comparison claims.

    Do not treat comparison records or requested
    commands as proof of actual action execution.
    """

    draft = ReportDraft.model_validate(
        draft.model_dump()
    )

    evidence = AssembledReportEvidence.model_validate(
        evidence.model_dump()
    )

    policy = ReportPolicy.model_validate(
        policy.model_dump()
    )

    _validate_verification_scope(
        draft,
        evidence,
        policy,
    )

    expected = _build_expected_comparison_claims(
        evidence,
        policy,
    )

    verified = []

    omitted = []

    findings = []

    verified_refs = set()

    seen_comparison_claims = set()

    for claim in draft.claims:

        if (claim.claim_type == "conditional_change" and claim.section in policy.included_sections
                and claim in evidence.evaluation_claims):
            finding = VerificationFinding(claim_id=claim.claim_id, status="supported",
                reason_codes=("EVALUATION_CHANGE_VERIFIED",), evidence_refs=claim.evidence_refs)
        elif claim.claim_type == "conditional_change":

            finding = _verify_single_comparison_claim(
                claim,
                expected,
                evidence,
                policy,
            )

        elif claim.claim_type == "actual_action":

            finding = _verify_actual_action_claim(
                claim,
                evidence,
                policy,
            )

        else:

            continue

        if (
            claim.claim_type == "conditional_change"
            and finding.status == "supported"
        ):

            key = (
                claim.metric_name,
                tuple(sorted(claim.evidence_refs)),
            )

            if key in seen_comparison_claims:

                finding = VerificationFinding(
                    claim_id=claim.claim_id,
                    status="unsupported",
                    reason_codes=(
                        "DUPLICATE_COMPARISON_CLAIM",
                    ),
                    evidence_refs=claim.evidence_refs,
                )

            else:

                seen_comparison_claims.add(key)

        findings.append(finding)

        if finding.status == "supported":

            verified.append(claim)

            verified_refs.update(
                claim.evidence_refs
            )

        else:

            omitted.append(
                OmittedClaim(
                    claim=claim,
                    reason_codes=finding.reason_codes,
                )
            )

    return ClaimVerificationResult(
        session_id=draft.session_id,
        attempt_ids=draft.attempt_ids,
        verified_claims=tuple(verified),
        omitted_claims=tuple(omitted),
        verification_findings=tuple(findings),
        evidence_refs=tuple(sorted(verified_refs)),
    )

# --------------------------------------------------
# 11. Review unsupported explanations
# --------------------------------------------------


def review_unsupported_explanations(
    draft: ReportDraft,
    evidence: AssembledReportEvidence,
    policy: ReportPolicy,
) -> ClaimVerificationResult:
    """
    Verify supported limitation statements.

    Arbitrary observations, diagnoses, hypotheses
    and recommendations are not approved without
    an appropriate evidence resolver.
    """

    draft = ReportDraft.model_validate(
        draft.model_dump()
    )

    evidence = AssembledReportEvidence.model_validate(
        evidence.model_dump()
    )

    policy = ReportPolicy.model_validate(
        policy.model_dump()
    )

    _validate_verification_scope(
        draft,
        evidence,
        policy,
    )

    numeric = render_numeric_facts(
        evidence,
        policy,
    )

    explanations = generate_explanations(
        numeric,
        evidence,
        policy,
    )

    expected = {
        claim.claim_id: claim
        for claim in explanations.claims
        if claim.claim_type == "uncertainty"
    }

    verified = []
    omitted = []
    findings = []
    verified_refs = set()

    for claim in draft.claims:

        if claim.claim_type in (
            "numeric_fact",
            "conditional_change",
            "actual_action",
        ):
            continue

        reasons = []
        status = "supported"

        if claim.section not in policy.included_sections:

            status = "unsupported"
            reasons.append(
                "EXPLANATION_SECTION_NOT_ALLOWED"
            )

        elif (claim.claim_id.startswith(("external:readiness:", "external:conflict:"))
              and any(t in draft.claims and t.attempt_ids[0] in claim.attempt_ids
                      for t in evidence.target_claims)):
            status = "unverifiable"
            reasons.append("CONFLICTING_CURRENT_REVIEW_STATUS")
        elif claim in evidence.evaluation_claims:
            reasons.append("EVALUATION_EVIDENCE_VERIFIED")
        elif claim in evidence.target_claims:
            reasons.append("TARGET_REVIEW_VERIFIED")
        elif claim in evidence.external_claims:
            reasons.append("EXTERNAL_SOURCE_VERIFIED")
        elif claim.claim_id.startswith("external:"):
            status = "unverifiable"
            reasons.append("EXTERNAL_SOURCE_CHANGED_OR_MISSING")
        elif claim.claim_type == "uncertainty":

            original = expected.get(
                claim.claim_id
            )

            if original is None:

                status = "unverifiable"
                reasons.append(
                    "UNKNOWN_LIMITATION_CLAIM"
                )

            elif claim != original:

                status = "unsupported"
                reasons.append(
                    "LIMITATION_CLAIM_MISMATCH"
                )

            else:

                reasons.append(
                    "LIMITATION_CLAIM_VERIFIED"
                )

        elif claim.claim_type == "observation":

            status = "unverifiable"
            reasons.append(
                "UNSUPPORTED_FREE_TEXT_OBSERVATION"
            )

        elif claim.claim_type == "hypothesis":

            status = "unverifiable"
            reasons.append(
                "HYPOTHESIS_NOT_VERIFIED"
            )

        elif claim.claim_type == "recommendation":

            status = "unverifiable"
            reasons.append(
                "RECOMMENDATION_EVIDENCE_NOT_RESOLVED"
            )

        else:

            status = "unsupported"
            reasons.append(
                "UNSUPPORTED_EXPLANATION_TYPE"
            )

        finding = VerificationFinding(
            claim_id=claim.claim_id,
            status=status,
            reason_codes=tuple(reasons),
            evidence_refs=claim.evidence_refs,
        )

        findings.append(finding)

        if status == "supported":

            verified.append(claim)

            verified_refs.update(
                claim.evidence_refs
            )

        else:

            omitted.append(
                OmittedClaim(
                    claim=claim,
                    reason_codes=finding.reason_codes,
                )
            )

    return ClaimVerificationResult(
        session_id=draft.session_id,
        attempt_ids=draft.attempt_ids,
        verified_claims=tuple(verified),
        omitted_claims=tuple(omitted),
        verification_findings=tuple(findings),
        evidence_refs=tuple(sorted(verified_refs)),
    )


# --------------------------------------------------
# 12. Verified report rendering contracts
# --------------------------------------------------


SECTION_TITLES = {
    "summary": "연습 분석 요약",
    "observations": "관측된 연습 결과",
    "uncertainties": "관측 및 평가의 제한 사항",
    "actual_actions": "실제 적용된 조치",
    "changes": "개입 전후 비교",
    "next_practice": "다음 연습 안내",
}


class ReportRenderingResult(FrozenContract):

    report: VerifiedReport

    outcome: Literal[
        "verified",
        "partially_supported",
        "withheld_report",
    ]


# --------------------------------------------------
# 13. Merge verification results
# --------------------------------------------------


def _merge_verification_results(
    draft: ReportDraft,
    results: tuple[ClaimVerificationResult, ...],
) -> ClaimVerificationResult:

    original = {
        claim.claim_id: claim
        for claim in draft.claims
    }

    verified = {}
    omitted = {}
    findings = {}

    for result in results:

        if result.session_id != draft.session_id:

            raise ValueError(
                "VERIFICATION_RESULT_SESSION_MISMATCH"
            )

        if set(result.attempt_ids) != set(
            draft.attempt_ids
        ):

            raise ValueError(
                "VERIFICATION_RESULT_SCOPE_MISMATCH"
            )

        for finding in result.verification_findings:

            if finding.claim_id in findings:

                raise ValueError(
                    "DUPLICATE_MERGED_FINDING"
                )

            findings[finding.claim_id] = finding

        for claim in result.verified_claims:

            if original.get(claim.claim_id) != claim:

                raise ValueError(
                    "VERIFIED_CLAIM_ORIGINAL_MISMATCH"
                )

            if claim.claim_id in verified:

                raise ValueError(
                    "DUPLICATE_MERGED_VERIFIED_CLAIM"
                )

            verified[claim.claim_id] = claim

        for item in result.omitted_claims:

            claim_id = item.claim.claim_id

            if original.get(claim_id) != item.claim:

                raise ValueError(
                    "OMITTED_CLAIM_ORIGINAL_MISMATCH"
                )

            if claim_id in omitted:

                raise ValueError(
                    "DUPLICATE_MERGED_OMITTED_CLAIM"
                )

            omitted[claim_id] = item

    if set(verified) & set(omitted):

        raise ValueError(
            "MERGED_CLAIM_STATUS_CONFLICT"
        )

    if set(original) != (
        set(verified) | set(omitted)
    ):

        raise ValueError(
            "MERGED_CLAIM_COVERAGE_MISMATCH"
        )

    if set(findings) != set(original):

        raise ValueError(
            "MERGED_FINDING_COVERAGE_MISMATCH"
        )

    for claim_id in verified:

        if findings[claim_id].status != "supported":

            raise ValueError(
                "MERGED_VERIFIED_STATUS_MISMATCH"
            )

    for claim_id, item in omitted.items():

        finding = findings[claim_id]

        if finding.status == "supported":

            raise ValueError(
                "MERGED_OMITTED_STATUS_MISMATCH"
            )

        if finding.reason_codes != item.reason_codes:

            raise ValueError(
                "MERGED_OMITTED_REASON_MISMATCH"
            )

    refs = {
        ref
        for claim in verified.values()
        for ref in claim.evidence_refs
    }

    return ClaimVerificationResult(
        session_id=draft.session_id,
        attempt_ids=draft.attempt_ids,

        verified_claims=tuple(
            verified[claim_id]
            for claim_id in original
            if claim_id in verified
        ),

        omitted_claims=tuple(
            omitted[claim_id]
            for claim_id in original
            if claim_id in omitted
        ),

        verification_findings=tuple(
            findings[claim_id]
            for claim_id in original
        ),

        evidence_refs=tuple(sorted(refs)),
    )


# --------------------------------------------------
# 14. Check mandatory claim coverage
# --------------------------------------------------


def _check_required_report_coverage(
    verified: ClaimVerificationResult,
    evidence: AssembledReportEvidence,
    policy: ReportPolicy,
) -> tuple[str, ...]:
    """
    Prevent reports from hiding observation exclusions
    or mandatory measurement limitations.

    Core performance evidence must be available for
    every requested attempt.
    """

    numeric = render_numeric_facts(
        evidence,
        policy,
    )

    explanations = generate_explanations(
        numeric,
        evidence,
        policy,
    )

    mandatory_metrics = {
        "evaluable_note_count",
        "excluded_note_count",
        "unknown_note_count",
    }

    required = [
        claim
        for claim in explanations.claims
        if (
            claim.claim_type == "uncertainty"
            or (
                claim.claim_type == "numeric_fact"
                and (
                    claim.metric_name in mandatory_metrics
                    or claim.value is None
                )
            )
        )
    ]

    reasons = set()

    for expected in required:

        matched = any(
            claim.model_dump(
                exclude={"claim_id"}
            )
            == expected.model_dump(
                exclude={"claim_id"}
            )
            for claim in verified.verified_claims
        )

        if not matched:

            reasons.add(
                "REQUIRED_REPORT_CLAIM_MISSING"
            )

    covered_attempts = {
        claim.attempt_ids[0]
        for claim in verified.verified_claims
        if (
            claim.claim_type == "numeric_fact"
            and len(claim.attempt_ids) == 1
            and claim.metric_name in (
                "matched_note_ratio",
                "timing_mae_ms",
            )
            and claim.value is not None
        )
    }

    if not set(evidence.attempt_ids).issubset(
        covered_attempts
    ):

        reasons.add(
            "CORE_REPORT_EVIDENCE_INSUFFICIENT"
        )

    return tuple(sorted(reasons))


# --------------------------------------------------
# 15. S-19: Deliver verified sections
# --------------------------------------------------


def deliver_verified_sections(
    draft: ReportDraft,
    evidence: AssembledReportEvidence,
    policy: ReportPolicy,
    numeric_result: ClaimVerificationResult,
    action_result: ClaimVerificationResult,
    explanation_result: ClaimVerificationResult,
) -> ReportRenderingResult:
    """
    Build a structured report using verified claims only.

    This is an internal rendering operation.
    It does not confirm actual client delivery.
    """

    _validate_verification_scope(
        draft,
        evidence,
        policy,
    )

    merged = _merge_verification_results(
        draft,
        (
            numeric_result,
            action_result,
            explanation_result,
        ),
    )

    coverage_reasons = _check_required_report_coverage(
        merged,
        evidence,
        policy,
    )

    # Do not copy draft.summary or raw section text.
    # Only verified statements may be rendered.

    if coverage_reasons:

        outcome = "withheld_report"

        summary = (
            "필수 관측 정보 또는 핵심 분석 근거가 "
            "충분하지 않아 연주 수행에 대한 "
            "판단을 보류합니다."
        )

    elif (
        merged.omitted_claims
        or evidence.unavailable_evidence
    ):

        outcome = "partially_supported"

        summary = (
            "확인된 근거만 정리한 제한적 보고서입니다. "
            "검증되지 않은 주장은 제외되었습니다."
        )

    else:

        outcome = "verified"

        summary = (
            "원본 근거와 일치하는 분석 내용을 "
            "정리한 보고서입니다."
        )

    if "SYNTHETIC_REPORT_ONLY" in evidence.caveats:

        summary += (
            " 합성 자료가 포함되어 있으며 "
            "실제 연주 성능을 입증하지 않습니다."
        )

    sections = []

    for section_name in policy.included_sections:

        if section_name == "summary":

            sections.append(
                RenderedSection(
                    section="summary",
                    title=SECTION_TITLES["summary"],
                    lines=(summary,),
                    claim_ids=(),
                    evidence_refs=merged.evidence_refs,
                )
            )

            continue

        # When core evidence is missing, expose only
        # verified limitations and safe status messages.

        if (
            outcome == "withheld_report"
            and section_name != "uncertainties"
        ):
            continue

        claims = tuple(
            claim
            for claim in merged.verified_claims
            if claim.section == section_name
        )

        lines = [
            claim.statement
            for claim in claims
        ]

        if section_name == "uncertainties":

            if merged.omitted_claims:

                lines.append(
                    "원본 근거로 확인되지 않은 "
                    "일부 주장을 제외했습니다."
                )

            if coverage_reasons:

                lines.append(
                    "필수 평가 정보가 누락되었거나 "
                    "충분히 검증되지 않았습니다."
                )

                lines.extend(
                    f"판단 보류 사유: {reason}"
                    for reason in coverage_reasons
                )

        elif (
            section_name == "actual_actions"
            and not claims
        ):

            lines.append(
                "독립적으로 확인된 실제 조치 "
                "근거가 없습니다."
            )

        elif (
            section_name == "changes"
            and not claims
        ):

            lines.append(
                "검증된 비교 수치가 없습니다."
            )

        elif (
            section_name == "next_practice"
            and not claims
        ):

            lines.append(
                "검증된 다음 연습 추천 "
                "근거가 없습니다."
            )

        if not lines:
            continue

        refs = {
            ref
            for claim in claims
            for ref in claim.evidence_refs
        }

        sections.append(
            RenderedSection(
                section=section_name,
                title=("명령 발행 및 적용 상태" if section_name == "actual_actions"
                       and evidence.external_claims else SECTION_TITLES[section_name]),
                lines=tuple(lines),
                claim_ids=tuple(
                    claim.claim_id
                    for claim in claims
                ),
                evidence_refs=tuple(sorted(refs)),
            )
        )

    report = VerifiedReport(
        report_id=draft.report_id,
        session_id=draft.session_id,
        attempt_ids=draft.attempt_ids,
        policy_version=policy.policy_version,

        verified_claims=merged.verified_claims,
        omitted_claims=merged.omitted_claims,

        verification_findings=(
            merged.verification_findings
        ),

        rendered_sections=tuple(sections),

        evidence_refs=merged.evidence_refs,

        # A rendered report is not proof of delivery.
        delivery_state="not_attempted",
    )

    return ReportRenderingResult(
        report=report,
        outcome=outcome,
    )


# --------------------------------------------------
# 16. S-19 entry point
# --------------------------------------------------


def recheck_external_claims(
    report: VerifiedReport,
    composition: ReportCompositionRequest,
    practice_store: PracticeStore,
    external_reader: ExternalEvidenceReader,
) -> tuple[VerificationFinding, ...]:
    """Audit a stored report against current sources without replacing history."""
    request = composition.report_request
    if (report.session_id != request.session_id or report.report_id != request.report_id
            or report.attempt_ids != request.attempt_ids
            or report.policy_version != composition.policy.policy_version):
        raise ValueError("EXTERNAL_AUDIT_SCOPE_MISMATCH")
    current = assemble_report_evidence(
        request, composition.evidence_bundle, practice_store, external_reader=external_reader,
    )
    findings = []
    for claim in report.verified_claims:
        if not claim.claim_id.startswith("external:"):
            continue
        matches = claim in current.external_claims and claim.section in composition.policy.included_sections
        findings.append(VerificationFinding(
            claim_id=claim.claim_id, evidence_refs=claim.evidence_refs,
            status="supported" if matches else "unverifiable",
            reason_codes=("EXTERNAL_SOURCE_VERIFIED" if matches else "EXTERNAL_SOURCE_CHANGED_OR_MISSING",),
        ))
    return tuple(findings)


def verify_and_deliver_report(
    request: ReportVerificationRequest,
    context: DeliveryContext,
    practice_store: PracticeStore,
    comparison_store: ComparisonStore | None = None,
    external_reader: ExternalEvidenceReader | None = None,
    evaluation_sources: EvaluationSources | None = None,
) -> NodeResult[VerifiedReport]:
    """
    Independently resolve original evidence and
    verify every claim in the report draft.

    Return structured verified sections.
    Actual client delivery is handled separately.
    """

    steps = (
        "verify_numeric_claims",
        "verify_action_and_scope_claims",
        "review_unsupported_explanations",
        "deliver_verified_sections",
    )

    diagnostics = {
        step: Diagnostic(
            status="skipped",
            reason="NOT_EXECUTED",
        )
        for step in steps
    }

    current_step = steps[0]

    try:

        request = ReportVerificationRequest.model_validate(
            request.model_dump()
        )

        context = DeliveryContext.model_validate(
            context.model_dump()
        )

        draft = request.draft
        policy = request.policy

        if draft.session_id != context.session_id:

            raise ValueError(
                "DELIVERY_CONTEXT_SESSION_MISMATCH"
            )

        if not set(draft.attempt_ids).issubset(
            context.allowed_attempt_ids
        ):

            raise ValueError(
                "DELIVERY_CONTEXT_SCOPE_MISMATCH"
            )

        # Resolve from the original stores again.
        # Do not trust the evidence object used by S-18.

        evidence_request = ReportRequest(
            report_id=draft.report_id,
            session_id=draft.session_id,
            attempt_ids=draft.attempt_ids,
            purpose="보고서 원본 근거 재검증",
        )

        evidence = assemble_report_evidence(
            evidence_request,
            request.evidence_bundle,
            practice_store,
            comparison_store,
            external_reader=external_reader,
            evaluation_sources=evaluation_sources,
        )

        numeric_result = verify_numeric_claims(
            draft,
            evidence,
            policy,
        )

        diagnostics[current_step] = Diagnostic(
            status="success",
            count=len(
                numeric_result.verification_findings
            ),
        )

        current_step = steps[1]

        action_result = verify_action_and_scope_claims(
            draft,
            evidence,
            policy,
        )

        diagnostics[current_step] = Diagnostic(
            status="success",
            count=len(
                action_result.verification_findings
            ),
        )

        current_step = steps[2]

        explanation_result = (
            review_unsupported_explanations(
                draft,
                evidence,
                policy,
            )
        )

        diagnostics[current_step] = Diagnostic(
            status="success",
            count=len(
                explanation_result.verification_findings
            ),
        )

        current_step = steps[3]

        rendered = deliver_verified_sections(
            draft,
            evidence,
            policy,
            numeric_result,
            action_result,
            explanation_result,
        )

        diagnostics[current_step] = Diagnostic(
            status="success",
            reason="STRUCTURED_REPORT_READY",
            count=len(
                rendered.report.rendered_sections
            ),
        )

        return NodeResult[VerifiedReport](
            status="success",
            data=rendered.report,
            diagnostics=diagnostics,
            outcome=rendered.outcome,
        )

    except StorageError:

        diagnostics[current_step] = Diagnostic(
            status="failed",
            error_code="REPORT_VERIFICATION_STORAGE_FAILED",
            reason="Original evidence could not be read.",
            retryable=False,
        )

    except ValueError as exc:

        message = str(exc)

        error_code = (
            message
            if (
                message.isupper()
                and len(message) <= 100
                and "\n" not in message
            )
            else "REPORT_VERIFICATION_VALIDATION_FAILED"
        )

        diagnostics[current_step] = Diagnostic(
            status="failed",
            error_code=error_code,
            reason="Report verification failed.",
            retryable=False,
        )

    except Exception:

        diagnostics[current_step] = Diagnostic(
            status="failed",
            error_code="REPORT_VERIFICATION_INTERNAL_ERROR",
            reason="Unexpected verification failure.",
            retryable=False,
        )

    return NodeResult[VerifiedReport](
        status="error",
        data=None,
        diagnostics=diagnostics,
        outcome=None,
    )

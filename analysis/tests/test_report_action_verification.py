"""Tests for S-19 action and comparison verification."""

import pytest

from pthoven_analysis.report import (
    render_numeric_facts,
    generate_explanations,
    separate_facts_and_hypotheses,
)

from pthoven_analysis.report_contracts import (
    ReportClaim,
    ReportDraft,
)

from pthoven_analysis.report_verification import (
    verify_action_and_scope_claims,
)

from test_report_evidence import (
    practice_case,
    comparison_case,
)

from test_report_numeric_facts import (
    policy,
    rebuild,
    prepare_comparison_evidence,
    prepare_evidence,
)

from test_report_numeric_verification import (
    replace_claim,
    get_finding,
)


# --------------------------------------------------
# 1. Test helpers
# --------------------------------------------------


def make_draft(evidence, policy):

    numeric = render_numeric_facts(
        evidence,
        policy,
    )

    explanations = generate_explanations(
        numeric,
        evidence,
        policy,
    )

    separated = separate_facts_and_hypotheses(
        explanations,
        policy,
    )

    return ReportDraft(
        report_id="action-verification-report",
        session_id=separated.session_id,
        attempt_ids=separated.attempt_ids,
        policy_version=policy.policy_version,
        summary=separated.summary,
        observations=separated.observations,
        uncertainties=separated.uncertainties,
        actual_actions=separated.actual_actions,
        changes=separated.changes,
        next_practice=separated.next_practice,
        claims=separated.claims,
        evidence_refs=separated.evidence_refs,
    )


@pytest.fixture
def action_case(comparison_case, policy):

    evidence, before, after, original = (
        prepare_comparison_evidence(
            comparison_case
        )
    )

    draft = make_draft(
        evidence,
        policy,
    )

    return draft, evidence, policy


def find_comparison_claim(draft):

    return next(
        claim
        for claim in draft.claims
        if (
            claim.claim_type == "conditional_change"
            and claim.metric_name == "matched_note_ratio"
        )
    )


def make_action_claim(
    draft,
    *,
    evidence_refs=None,
    section="actual_actions",
):

    if evidence_refs is None:

        evidence_refs = draft.evidence_refs

    return ReportClaim(
        claim_id="unverified-action-001",
        claim_type="actual_action",
        section=section,
        statement="연습 템포를 낮추었습니다.",
        session_id=draft.session_id,
        attempt_ids=(draft.attempt_ids[-1],),
        evidence_refs=evidence_refs,
    )


def add_claim(draft, claim):

    return rebuild(
        draft,
        claims=(
            *draft.claims,
            claim,
        ),
    )


# --------------------------------------------------
# 2. Valid comparison verification
# --------------------------------------------------


def test_valid_comparison_claims_verified(action_case):

    draft, evidence, policy = action_case

    result = verify_action_and_scope_claims(
        draft,
        evidence,
        policy,
    )

    assert len(result.verified_claims) == 2

    assert result.omitted_claims == ()

    assert len(result.verification_findings) == 2

    assert all(
        finding.status == "supported"
        for finding in result.verification_findings
    )


def test_only_comparison_and_action_claims_processed(
    action_case,
):

    draft, evidence, policy = action_case

    result = verify_action_and_scope_claims(
        draft,
        evidence,
        policy,
    )

    assert all(
        claim.claim_type in (
            "conditional_change",
            "actual_action",
        )
        for claim in result.verified_claims
    )


def test_original_comparison_claims_preserved(
    action_case,
):

    draft, evidence, policy = action_case

    result = verify_action_and_scope_claims(
        draft,
        evidence,
        policy,
    )

    expected = tuple(
        claim
        for claim in draft.claims
        if claim.claim_type == "conditional_change"
    )

    assert result.verified_claims == expected


# --------------------------------------------------
# 3. Tampered comparison claims
# --------------------------------------------------


@pytest.mark.parametrize(
    "changes, expected_code",
    [
        (
            {"value": 0.99},
            "COMPARISON_CLAIM_DELTA_MISMATCH",
        ),
        (
            {"unit": "ms"},
            "COMPARISON_CLAIM_UNIT_MISMATCH",
        ),
        (
            {"excluded_count": 999},
            "COMPARISON_CLAIM_EXCLUDED_COUNT_MISMATCH",
        ),
        (
            {"denominator": 999},
            "COMPARISON_CLAIM_DENOMINATOR_MISMATCH",
        ),
        (
            {"section": "observations"},
            "COMPARISON_CLAIM_SECTION_MISMATCH",
        ),
        (
            {
                "statement":
                "코칭으로 실제 연주 능력이 향상되었습니다."
            },
            "COMPARISON_CLAIM_STATEMENT_MISMATCH",
        ),
        (
            {
                "statement":
                "이전과 동일한 조건에서 일치율이 증가했습니다."
            },
            "COMPARISON_CLAIM_STATEMENT_MISMATCH",
        ),
        (
            {
                "statement":
                "일치율이 이전 20%에서 이후 100%로 증가했습니다."
            },
            "COMPARISON_CLAIM_STATEMENT_MISMATCH",
        ),
        (
            {
                "statement":
                "평가 대상 100개가 모두 일치했습니다."
            },
            "COMPARISON_CLAIM_STATEMENT_MISMATCH",
        ),
    ],
)
def test_tampered_comparison_claim_rejected(
    action_case,
    changes,
    expected_code,
):

    draft, evidence, policy = action_case

    original = find_comparison_claim(draft)

    modified = rebuild(
        original,
        **changes,
    )

    invalid = replace_claim(
        draft,
        original,
        modified,
    )

    result = verify_action_and_scope_claims(
        invalid,
        evidence,
        policy,
    )

    finding = get_finding(
        result,
        original.claim_id,
    )

    assert finding.status == "unsupported"

    assert expected_code in finding.reason_codes

    assert len(result.verified_claims) == 1

    assert len(result.omitted_claims) == 1


def test_comparison_attempt_order_rejected(
    action_case,
):

    draft, evidence, policy = action_case

    original = find_comparison_claim(draft)

    modified = rebuild(
        original,
        attempt_ids=tuple(
            reversed(original.attempt_ids)
        ),
    )

    result = verify_action_and_scope_claims(
        replace_claim(
            draft,
            original,
            modified,
        ),
        evidence,
        policy,
    )

    finding = get_finding(
        result,
        original.claim_id,
    )

    assert finding.status == "unsupported"

    assert (
        "COMPARISON_CLAIM_ATTEMPT_ORDER_MISMATCH"
        in finding.reason_codes
    )


def test_comparison_missing_attempt_scope(
    action_case,
):

    draft, evidence, policy = action_case

    original = find_comparison_claim(draft)

    modified = rebuild(
        original,
        attempt_ids=(),
    )

    result = verify_action_and_scope_claims(
        replace_claim(
            draft,
            original,
            modified,
        ),
        evidence,
        policy,
    )

    finding = get_finding(
        result,
        original.claim_id,
    )

    assert finding.status == "unsupported"

    assert (
        "COMPARISON_CLAIM_ATTEMPT_SCOPE_INVALID"
        in finding.reason_codes
    )


@pytest.mark.parametrize(
    "refs",
    [
        (),
        ("invented-comparison",),
    ],
)
def test_comparison_missing_reference(
    action_case,
    refs,
):

    draft, evidence, policy = action_case

    original = find_comparison_claim(draft)

    modified = rebuild(
        original,
        evidence_refs=refs,
    )

    result = verify_action_and_scope_claims(
        replace_claim(
            draft,
            original,
            modified,
        ),
        evidence,
        policy,
    )

    finding = get_finding(
        result,
        original.claim_id,
    )

    assert finding.status == "unverifiable"

    assert (
        "COMPARISON_CLAIM_REFERENCE_INVALID"
        in finding.reason_codes
    )


def test_comparison_extra_reference_rejected(
    action_case,
):

    draft, evidence, policy = action_case

    original = find_comparison_claim(draft)

    modified = rebuild(
        original,
        evidence_refs=(
            *original.evidence_refs,
            "unrelated-reference",
        ),
    )

    result = verify_action_and_scope_claims(
        replace_claim(
            draft,
            original,
            modified,
        ),
        evidence,
        policy,
    )

    finding = get_finding(
        result,
        original.claim_id,
    )

    assert finding.status == "unsupported"

    assert (
        "COMPARISON_CLAIM_EVIDENCE_MISMATCH"
        in finding.reason_codes
    )


def test_duplicate_comparison_claim_rejected(
    action_case,
):

    draft, evidence, policy = action_case

    original = find_comparison_claim(draft)

    duplicate = rebuild(
        original,
        claim_id="duplicate-comparison-claim",
    )

    result = verify_action_and_scope_claims(
        add_claim(draft, duplicate),
        evidence,
        policy,
    )

    finding = get_finding(
        result,
        duplicate.claim_id,
    )

    assert finding.status == "unsupported"

    assert (
        "DUPLICATE_COMPARISON_CLAIM"
        in finding.reason_codes
    )

    assert len(result.verified_claims) == 2


# --------------------------------------------------
# 4. Original comparison evidence revalidation
# --------------------------------------------------


def test_missing_comparison_alignment_rejected(
    action_case,
):

    draft, evidence, policy = action_case

    invalid = rebuild(
        evidence,
        alignments=(),
    )

    with pytest.raises(
        ValueError,
        match="VERIFICATION_COMPARISON_ALIGNMENT_MISSING",
    ):

        verify_action_and_scope_claims(
            draft,
            invalid,
            policy,
        )


def test_missing_comparison_snapshot_rejected(
    action_case,
):

    draft, evidence, policy = action_case

    invalid = rebuild(
        evidence,
        snapshots=(),
    )

    with pytest.raises(
        ValueError,
        match="VERIFICATION_COMPARISON_SNAPSHOT_MISSING",
    ):

        verify_action_and_scope_claims(
            draft,
            invalid,
            policy,
        )


def test_comparison_recalculation_is_checked(
    action_case,
    monkeypatch,
):

    import pthoven_analysis.report_verification as module

    draft, evidence, policy = action_case

    monkeypatch.setattr(
        module,
        "recompute_common_metrics",
        lambda *args, **kwargs: None,
    )

    with pytest.raises(
        ValueError,
        match="STORED_COMMON_METRIC_MISMATCH",
    ):

        verify_action_and_scope_claims(
            draft,
            evidence,
            policy,
        )


@pytest.mark.parametrize(
    "missing_kind",
    [
        "comparability_report",
        "intervention_comparison",
    ],
)
def test_comparison_requires_authorized_evidence(
    action_case,
    missing_kind,
):

    draft, evidence, policy = action_case

    invalid = rebuild(
        evidence,
        resolved_references=tuple(
            ref
            for ref in evidence.resolved_references
            if ref.evidence_kind != missing_kind
        ),
    )

    result = verify_action_and_scope_claims(
        draft,
        invalid,
        policy,
    )

    assert result.verified_claims == ()

    assert len(result.omitted_claims) == 2

    assert all(
        finding.status == "unverifiable"
        for finding in result.verification_findings
    )


# --------------------------------------------------
# 5. Actual action claims
# --------------------------------------------------


def test_comparison_cannot_prove_actual_action(
    action_case,
):

    draft, evidence, policy = action_case

    claim = make_action_claim(draft)

    result = verify_action_and_scope_claims(
        add_claim(draft, claim),
        evidence,
        policy,
    )

    finding = get_finding(
        result,
        claim.claim_id,
    )

    assert finding.status == "unverifiable"

    assert (
        "ORIGINAL_ACTION_EVIDENCE_NOT_RESOLVED"
        in finding.reason_codes
    )

    assert len(result.verified_claims) == 2

    assert len(result.omitted_claims) == 1


def test_action_without_evidence_rejected(
    action_case,
):

    draft, evidence, policy = action_case

    claim = make_action_claim(
        draft,
        evidence_refs=(),
    )

    result = verify_action_and_scope_claims(
        add_claim(draft, claim),
        evidence,
        policy,
    )

    finding = get_finding(
        result,
        claim.claim_id,
    )

    assert finding.status == "unverifiable"

    assert (
        "ACTION_CLAIM_EVIDENCE_MISSING"
        in finding.reason_codes
    )


def test_action_wrong_section_rejected(
    action_case,
):

    draft, evidence, policy = action_case

    claim = make_action_claim(
        draft,
        section="observations",
    )

    result = verify_action_and_scope_claims(
        add_claim(draft, claim),
        evidence,
        policy,
    )

    finding = get_finding(
        result,
        claim.claim_id,
    )

    assert finding.status == "unsupported"

    assert (
        "ACTION_CLAIM_SECTION_MISMATCH"
        in finding.reason_codes
    )


def test_action_missing_attempt_rejected(
    action_case,
):

    draft, evidence, policy = action_case

    claim = rebuild(
        make_action_claim(draft),
        attempt_ids=(),
    )

    result = verify_action_and_scope_claims(
        add_claim(draft, claim),
        evidence,
        policy,
    )

    finding = get_finding(
        result,
        claim.claim_id,
    )

    assert finding.status == "unsupported"

    assert (
        "ACTION_CLAIM_ATTEMPT_SCOPE_MISSING"
        in finding.reason_codes
    )


# --------------------------------------------------
# 6. Policy and empty comparison evidence
# --------------------------------------------------


def test_changes_disabled_by_policy(action_case):

    draft, evidence, policy = action_case

    restricted = rebuild(
        policy,
        included_sections=(
            "summary",
            "observations",
            "uncertainties",
        ),
    )

    result = verify_action_and_scope_claims(
        draft,
        evidence,
        restricted,
    )

    assert result.verified_claims == ()

    assert len(result.omitted_claims) == 2

    assert all(
        "COMPARISON_CLAIM_SECTION_NOT_ALLOWED"
        in finding.reason_codes

        for finding in result.verification_findings
    )


def test_no_action_or_comparison_claims(
    practice_case,
    policy,
):

    evidence, _ = prepare_evidence(
        practice_case,
    )

    draft = make_draft(
        evidence,
        policy,
    )

    result = verify_action_and_scope_claims(
        draft,
        evidence,
        policy,
    )

    assert result.verified_claims == ()

    assert result.omitted_claims == ()

    assert result.verification_findings == ()


# --------------------------------------------------
# 7. Determinism and input protection
# --------------------------------------------------


def test_action_verification_deterministic(
    action_case,
):

    draft, evidence, policy = action_case

    first = verify_action_and_scope_claims(
        draft,
        evidence,
        policy,
    )

    second = verify_action_and_scope_claims(
        draft,
        evidence,
        policy,
    )

    assert first == second


def test_action_verification_preserves_inputs(
    action_case,
):

    draft, evidence, policy = action_case

    original_draft = draft.model_dump_json()

    original_evidence = evidence.model_dump_json()

    verify_action_and_scope_claims(
        draft,
        evidence,
        policy,
    )

    assert draft.model_dump_json() == original_draft

    assert (
        evidence.model_dump_json()
        == original_evidence
    )
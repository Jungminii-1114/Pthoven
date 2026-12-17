"""Tests for S-19 practice numeric claim verification."""

import pytest

from pthoven_analysis.report_verification import (
    verify_numeric_claims,
)

from test_report_evidence import practice_case

from test_report_numeric_facts import (
    policy,
    rebuild,
    prepare_evidence,
)

from test_s18 import run_practice


# --------------------------------------------------
# 1. Test helpers
# --------------------------------------------------


@pytest.fixture
def verification_case(
    practice_case,
    policy,
):

    result, snapshot, store, request = run_practice(
        practice_case,
        policy,
        "mixed",
    )

    assert result.status == "success"
    assert result.data is not None

    from pthoven_analysis.report_evidence import (
        assemble_report_evidence,
    )

    evidence = assemble_report_evidence(

        request.report_request,

        request.evidence_bundle,

        store,
    )

    return result.data, evidence, policy


def find_claim(draft, metric_name):

    return next(
        claim
        for claim in draft.claims
        if (
            claim.claim_type == "numeric_fact"
            and claim.metric_name == metric_name
        )
    )


def replace_claim(draft, original, modified):

    return rebuild(
        draft,
        claims=tuple(

            modified
            if claim.claim_id == original.claim_id
            else claim

            for claim in draft.claims
        ),
    )


def get_finding(result, claim_id):

    return next(
        finding
        for finding in result.verification_findings
        if finding.claim_id == claim_id
    )


# --------------------------------------------------
# 2. Valid numeric claims
# --------------------------------------------------


def test_all_valid_numeric_claims_verified(
    verification_case,
):

    draft, evidence, policy = verification_case

    result = verify_numeric_claims(
        draft,
        evidence,
        policy,
    )

    assert len(result.verified_claims) == 11

    assert result.omitted_claims == ()

    assert len(result.verification_findings) == 11

    assert all(
        finding.status == "supported"
        for finding in result.verification_findings
    )


def test_nonnumeric_claims_not_processed(
    verification_case,
):

    draft, evidence, policy = verification_case

    result = verify_numeric_claims(
        draft,
        evidence,
        policy,
    )

    assert all(
        claim.claim_type == "numeric_fact"
        for claim in result.verified_claims
    )


def test_original_numeric_claims_preserved(
    verification_case,
):

    draft, evidence, policy = verification_case

    result = verify_numeric_claims(
        draft,
        evidence,
        policy,
    )

    original = tuple(

        claim

        for claim in draft.claims

        if claim.claim_type == "numeric_fact"
    )

    assert result.verified_claims == original


def test_unavailable_duration_verified(
    verification_case,
):

    draft, evidence, policy = verification_case

    original = find_claim(
        draft,
        "duration_mae_ms",
    )

    result = verify_numeric_claims(
        draft,
        evidence,
        policy,
    )

    finding = get_finding(
        result,
        original.claim_id,
    )

    assert finding.status == "supported"

    assert original.value is None


# --------------------------------------------------
# 3. Numeric and statement tampering
# --------------------------------------------------


@pytest.mark.parametrize(
    "changes, expected_code",
    [
        (
            {"value": 0.95},
            "NUMERIC_CLAIM_VALUE_MISMATCH",
        ),
        (
            {"unit": "ms"},
            "NUMERIC_CLAIM_UNIT_MISMATCH",
        ),
        (
            {"denominator": 10},
            "NUMERIC_CLAIM_DENOMINATOR_MISMATCH",
        ),
        (
            {"excluded_count": 0},
            "NUMERIC_CLAIM_EXCLUDED_COUNT_MISMATCH",
        ),
        (
            {"statement": "음표 일치율은 95%입니다."},
            "NUMERIC_CLAIM_STATEMENT_MISMATCH",
        ),
        (
            {"section": "uncertainties"},
            "NUMERIC_CLAIM_SECTION_MISMATCH",
        ),
    ],
)
def test_modified_numeric_claim_rejected(
    verification_case,
    changes,
    expected_code,
):

    draft, evidence, policy = verification_case

    original = find_claim(
        draft,
        "matched_note_ratio",
    )

    modified = rebuild(
        original,
        **changes,
    )

    invalid = replace_claim(
        draft,
        original,
        modified,
    )

    result = verify_numeric_claims(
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

    assert len(result.verified_claims) == 10

    assert len(result.omitted_claims) == 1

    assert result.omitted_claims[0].claim == modified


def test_unavailable_value_replaced_with_zero(
    verification_case,
):

    draft, evidence, policy = verification_case

    original = find_claim(
        draft,
        "duration_mae_ms",
    )

    modified = rebuild(
        original,
        value=0.0,
        unavailable_reason=None,
        section="observations",
        statement="음 길이 오차는 0ms입니다.",
    )

    invalid = replace_claim(
        draft,
        original,
        modified,
    )

    result = verify_numeric_claims(
        invalid,
        evidence,
        policy,
    )

    finding = get_finding(
        result,
        original.claim_id,
    )

    assert finding.status == "unsupported"

    assert (
        "NUMERIC_CLAIM_VALUE_MISMATCH"
        in finding.reason_codes
    )


def test_wrong_unavailable_reason(
    verification_case,
):

    draft, evidence, policy = verification_case

    original = find_claim(
        draft,
        "duration_mae_ms",
    )

    modified = rebuild(
        original,
        unavailable_reason="INCORRECT_REASON",
    )

    result = verify_numeric_claims(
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
        "NUMERIC_CLAIM_UNAVAILABLE_REASON_MISMATCH"
        in finding.reason_codes
    )


# --------------------------------------------------
# 4. Missing and unauthorized evidence
# --------------------------------------------------


@pytest.mark.parametrize(
    "refs, expected_code",
    [
        (
            (),
            "NUMERIC_CLAIM_EVIDENCE_SCOPE_INVALID",
        ),
        (
            ("missing-snapshot",),
            "NUMERIC_CLAIM_ORIGINAL_FACT_NOT_FOUND",
        ),
        (
            ("snapshot-a", "snapshot-b"),
            "NUMERIC_CLAIM_EVIDENCE_SCOPE_INVALID",
        ),
    ],
)
def test_invalid_numeric_evidence_reference(
    verification_case,
    refs,
    expected_code,
):

    draft, evidence, policy = verification_case

    original = find_claim(
        draft,
        "matched_note_ratio",
    )

    modified = rebuild(
        original,
        evidence_refs=refs,
    )

    result = verify_numeric_claims(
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

    assert expected_code in finding.reason_codes


def test_unknown_metric_rejected(
    verification_case,
):

    draft, evidence, policy = verification_case

    original = find_claim(
        draft,
        "matched_note_ratio",
    )

    modified = rebuild(
        original,
        metric_name="invented_metric",
    )

    result = verify_numeric_claims(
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


def test_empty_claim_attempt_scope(
    verification_case,
):

    draft, evidence, policy = verification_case

    original = find_claim(
        draft,
        "matched_note_ratio",
    )

    modified = rebuild(
        original,
        attempt_ids=(),
    )

    result = verify_numeric_claims(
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
        "NUMERIC_CLAIM_ATTEMPT_SCOPE_INVALID"
        in finding.reason_codes
    )


# --------------------------------------------------
# 5. Verification scope
# --------------------------------------------------


def test_verification_session_mismatch(
    verification_case,
):

    draft, evidence, policy = verification_case

    invalid = rebuild(
        evidence,
        session_id="different-session",
    )

    with pytest.raises(
        ValueError,
        match="VERIFICATION_SESSION_MISMATCH",
    ):

        verify_numeric_claims(
            draft,
            invalid,
            policy,
        )


def test_verification_attempt_scope_mismatch(
    verification_case,
):

    draft, evidence, policy = verification_case

    invalid = rebuild(
        evidence,
        attempt_ids=("different-attempt",),
    )

    with pytest.raises(
        ValueError,
        match="VERIFICATION_ATTEMPT_SCOPE_MISMATCH",
    ):

        verify_numeric_claims(
            draft,
            invalid,
            policy,
        )


def test_verification_policy_mismatch(
    verification_case,
):

    draft, evidence, policy = verification_case

    invalid = rebuild(
        policy,
        policy_version="different-policy.v1",
    )

    with pytest.raises(
        ValueError,
        match="VERIFICATION_POLICY_VERSION_MISMATCH",
    ):

        verify_numeric_claims(
            draft,
            evidence,
            invalid,
        )


# --------------------------------------------------
# 6. Duplicate and empty claims
# --------------------------------------------------


def test_duplicate_metric_claim_rejected(
    verification_case,
):

    draft, evidence, policy = verification_case

    original = find_claim(
        draft,
        "matched_note_ratio",
    )

    duplicate = rebuild(
        original,
        claim_id="duplicate-metric-claim",
    )

    modified = rebuild(
        draft,
        claims=(
            *draft.claims,
            duplicate,
        ),
    )

    result = verify_numeric_claims(
        modified,
        evidence,
        policy,
    )

    finding = get_finding(
        result,
        duplicate.claim_id,
    )

    assert finding.status == "unsupported"

    assert (
        "DUPLICATE_NUMERIC_METRIC_CLAIM"
        in finding.reason_codes
    )

    assert len(result.verified_claims) == 11


def test_no_numeric_claims(
    verification_case,
):

    draft, evidence, policy = verification_case

    modified = rebuild(
        draft,
        claims=tuple(

            claim

            for claim in draft.claims

            if claim.claim_type != "numeric_fact"
        ),
    )

    result = verify_numeric_claims(
        modified,
        evidence,
        policy,
    )

    assert result.verified_claims == ()

    assert result.omitted_claims == ()

    assert result.verification_findings == ()


# --------------------------------------------------
# 7. Determinism and original data protection
# --------------------------------------------------


def test_numeric_verification_deterministic(
    verification_case,
):

    draft, evidence, policy = verification_case

    first = verify_numeric_claims(
        draft,
        evidence,
        policy,
    )

    second = verify_numeric_claims(
        draft,
        evidence,
        policy,
    )

    assert first == second


def test_numeric_verification_preserves_inputs(
    verification_case,
):

    draft, evidence, policy = verification_case

    original_draft = draft.model_dump_json()

    original_evidence = evidence.model_dump_json()

    verify_numeric_claims(
        draft,
        evidence,
        policy,
    )

    assert draft.model_dump_json() == original_draft

    assert (
        evidence.model_dump_json()
        == original_evidence
    )


def test_only_verified_evidence_refs_returned(
    verification_case,
):

    draft, evidence, policy = verification_case

    original = find_claim(
        draft,
        "matched_note_ratio",
    )

    modified = rebuild(
        original,
        evidence_refs=("invented-reference",),
    )

    result = verify_numeric_claims(
        replace_claim(
            draft,
            original,
            modified,
        ),
        evidence,
        policy,
    )

    assert (
        "invented-reference"
        not in result.evidence_refs
    )
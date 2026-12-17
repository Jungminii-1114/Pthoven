"""Tests for B-07 report data contracts."""

import pytest

from pydantic import ValidationError

from pthoven_analysis.report_contracts import (
    ReportRequest,
    ReportPolicy,
    ReportEvidenceReference,
    EvidenceBundle,
    ReportClaim,
    ReportDraft,
    VerificationFinding,
    OmittedClaim,
    RenderedSection,
    VerifiedReport,
    ReportCompositionRequest,
    ReportVerificationRequest,
    ReportContext,
    DeliveryContext,
)


# --------------------------------------------------
# 1. Test fixtures
# --------------------------------------------------


@pytest.fixture
def report_request():

    return ReportRequest(
        report_id="report-001",
        session_id="session-001",
        attempt_ids=("attempt-001",),
        purpose="연습 결과 확인",
    )


@pytest.fixture
def policy():

    return ReportPolicy(
        policy_version="report-policy-test.v1",
    )


@pytest.fixture
def reference():

    return ReportEvidenceReference(
        evidence_ref="snapshot-001",
        evidence_kind="practice_snapshot",
        session_id="session-001",
        attempt_ids=("attempt-001",),
    )


@pytest.fixture
def bundle(reference):

    return EvidenceBundle(
        session_id="session-001",
        attempt_ids=("attempt-001",),
        references=(reference,),
    )


@pytest.fixture
def claim():

    return ReportClaim(
        claim_id="claim-001",
        claim_type="numeric_fact",
        section="observations",
        statement="평가 가능한 음표의 일치율은 80%입니다.",
        session_id="session-001",
        attempt_ids=("attempt-001",),
        evidence_refs=("snapshot-001",),

        metric_name="matched_note_ratio",
        value=0.8,
        unit="ratio",
        denominator=10,
        excluded_count=2,
    )


@pytest.fixture
def draft(claim, policy):

    return ReportDraft(
        report_id="report-001",
        session_id="session-001",
        attempt_ids=("attempt-001",),
        policy_version=policy.policy_version,

        summary="연습 결과를 정리했습니다.",
        observations=(claim.statement,),
        uncertainties=("일부 음표는 평가에서 제외되었습니다.",),

        actual_actions=(),
        changes=(),
        next_practice=(),

        claims=(claim,),
        evidence_refs=("snapshot-001",),
    )


@pytest.fixture
def verified_report(claim, policy):

    finding = VerificationFinding(
        claim_id=claim.claim_id,
        status="supported",
        reason_codes=("NUMERIC_CLAIM_MATCHED",),
        evidence_refs=claim.evidence_refs,
    )

    section = RenderedSection(
        section="observations",
        title="연습 결과",
        lines=(claim.statement,),
        claim_ids=(claim.claim_id,),
        evidence_refs=claim.evidence_refs,
    )

    return VerifiedReport(
        report_id="report-001",
        session_id="session-001",
        attempt_ids=("attempt-001",),
        policy_version=policy.policy_version,

        verified_claims=(claim,),
        omitted_claims=(),
        verification_findings=(finding,),
        rendered_sections=(section,),

        evidence_refs=("snapshot-001",),

        delivery_state="not_attempted",
    )


def rebuild(model, **changes):
    """
    Revalidate the complete model after changing fields.

    model_copy(update=...) alone does not validate changes.
    """

    data = model.model_dump()
    data.update(changes)

    return type(model).model_validate(data)


# --------------------------------------------------
# 2. ReportRequest
# --------------------------------------------------


def test_valid_report_request(report_request):

    assert report_request.report_id == "report-001"

    assert report_request.attempt_ids == (
        "attempt-001",
    )


def test_empty_attempt_scope_rejected(report_request):

    with pytest.raises(
        ValidationError,
        match="EMPTY_REPORT_ATTEMPT_SCOPE",
    ):

        rebuild(
            report_request,
            attempt_ids=(),
        )


def test_duplicate_attempt_rejected(report_request):

    with pytest.raises(
        ValidationError,
        match="DUPLICATE_REPORT_ATTEMPT",
    ):

        rebuild(
            report_request,
            attempt_ids=(
                "attempt-001",
                "attempt-001",
            ),
        )


# --------------------------------------------------
# 3. ReportPolicy
# --------------------------------------------------


def test_default_report_policy(policy):

    assert policy.language == "ko"
    assert policy.generation_mode == "template"

    assert len(policy.included_sections) == 6

    assert policy.require_evidence_refs is True

    assert policy.allow_unverified_contact_claims is False
    assert policy.allow_unverified_ability_claims is False
    assert policy.allow_unverified_causal_claims is False


def test_duplicate_section_rejected(policy):

    with pytest.raises(
        ValidationError,
        match="DUPLICATE_REPORT_SECTION",
    ):

        rebuild(
            policy,
            included_sections=(
                "summary",
                "observations",
                "uncertainties",
                "summary",
            ),
        )


def test_required_section_missing(policy):

    with pytest.raises(
        ValidationError,
        match="MISSING_REQUIRED_REPORT_SECTION",
    ):

        rebuild(
            policy,
            included_sections=(
                "summary",
                "observations",
            ),
        )


@pytest.mark.parametrize(
    "field, value",
    [
        ("require_evidence_refs", False),
        ("allow_unverified_contact_claims", True),
        ("allow_unverified_ability_claims", True),
        ("allow_unverified_causal_claims", True),
    ],
)
def test_unsafe_policy_rejected(
    policy,
    field,
    value,
):

    with pytest.raises(ValidationError):

        rebuild(
            policy,
            **{field: value},
        )


# --------------------------------------------------
# 4. Evidence references and bundles
# --------------------------------------------------


def test_valid_evidence_bundle(bundle):

    assert bundle.schema_version == (
        "report-evidence-bundle.v1"
    )

    assert len(bundle.references) == 1


def test_duplicate_reference_attempt_rejected(reference):

    with pytest.raises(
        ValidationError,
        match="DUPLICATE_EVIDENCE_ATTEMPT",
    ):

        rebuild(
            reference,
            attempt_ids=(
                "attempt-001",
                "attempt-001",
            ),
        )


def test_duplicate_bundle_attempt_rejected(bundle):

    with pytest.raises(
        ValidationError,
        match="DUPLICATE_BUNDLE_ATTEMPT",
    ):

        rebuild(
            bundle,
            attempt_ids=(
                "attempt-001",
                "attempt-001",
            ),
        )


def test_evidence_session_mismatch(
    bundle,
    reference,
):

    invalid_reference = rebuild(
        reference,
        session_id="different-session",
    )

    with pytest.raises(
        ValidationError,
        match="EVIDENCE_SESSION_MISMATCH",
    ):

        rebuild(
            bundle,
            references=(invalid_reference,),
        )


def test_evidence_outside_scope(
    bundle,
    reference,
):

    invalid_reference = rebuild(
        reference,
        attempt_ids=("different-attempt",),
    )

    with pytest.raises(
        ValidationError,
        match="EVIDENCE_OUTSIDE_REPORT_SCOPE",
    ):

        rebuild(
            bundle,
            references=(invalid_reference,),
        )


def test_duplicate_evidence_rejected(
    bundle,
    reference,
):

    with pytest.raises(
        ValidationError,
        match="DUPLICATE_REPORT_EVIDENCE",
    ):

        rebuild(
            bundle,
            references=(
                reference,
                reference,
            ),
        )


def test_empty_evidence_bundle_allowed(bundle):

    empty = rebuild(
        bundle,
        references=(),
    )

    assert empty.references == ()


# --------------------------------------------------
# 5. Structured numeric claims
# --------------------------------------------------


def test_valid_numeric_claim(claim):

    assert claim.value == 0.8
    assert claim.unit == "ratio"
    assert claim.denominator == 10
    assert claim.excluded_count == 2


@pytest.mark.parametrize(
    "field, expected_code",
    [
        (
            "metric_name",
            "MISSING_CLAIM_METRIC",
        ),
        (
            "unit",
            "MISSING_CLAIM_UNIT",
        ),
        (
            "value",
            "MISSING_UNAVAILABLE_REASON",
        ),
    ],
)
def test_required_numeric_field_missing(
    claim,
    field,
    expected_code,
):

    with pytest.raises(
        ValidationError,
        match=expected_code,
    ):

        rebuild(
            claim,
            **{field: None},
        )


def test_unavailable_numeric_value(claim):

    unavailable = rebuild(
        claim,
        value=None,
        unavailable_reason="NO_EVALUABLE_NOTES",
    )

    assert unavailable.value is None

    assert unavailable.unavailable_reason == (
        "NO_EVALUABLE_NOTES"
    )


def test_available_value_with_unavailable_reason(claim):

    with pytest.raises(
        ValidationError,
        match="AVAILABLE_VALUE_HAS_UNAVAILABLE_REASON",
    ):

        rebuild(
            claim,
            unavailable_reason="NO_EVALUABLE_NOTES",
        )


def test_duplicate_claim_attempt(claim):

    with pytest.raises(
        ValidationError,
        match="DUPLICATE_CLAIM_ATTEMPT",
    ):

        rebuild(
            claim,
            attempt_ids=(
                "attempt-001",
                "attempt-001",
            ),
        )


def test_duplicate_claim_evidence(claim):

    with pytest.raises(
        ValidationError,
        match="DUPLICATE_CLAIM_EVIDENCE",
    ):

        rebuild(
            claim,
            evidence_refs=(
                "snapshot-001",
                "snapshot-001",
            ),
        )


@pytest.mark.parametrize(
    "value",
    [
        float("nan"),
        float("inf"),
        float("-inf"),
        "0.8",
    ],
)
def test_invalid_numeric_value_rejected(
    claim,
    value,
):

    with pytest.raises(ValidationError):

        rebuild(
            claim,
            value=value,
        )


@pytest.mark.parametrize(
    "field",
    [
        "denominator",
        "excluded_count",
    ],
)
def test_negative_count_rejected(
    claim,
    field,
):

    with pytest.raises(ValidationError):

        rebuild(
            claim,
            **{field: -1},
        )


# --------------------------------------------------
# 6. ReportDraft
# --------------------------------------------------


def test_valid_report_draft(draft):

    assert draft.schema_version == "report-draft.v1"

    assert len(draft.claims) == 1

    assert draft.actual_actions == ()
    assert draft.changes == ()
    assert draft.next_practice == ()


def test_duplicate_draft_attempt(draft):

    with pytest.raises(
        ValidationError,
        match="DUPLICATE_DRAFT_ATTEMPT",
    ):

        rebuild(
            draft,
            attempt_ids=(
                "attempt-001",
                "attempt-001",
            ),
        )


def test_duplicate_claim_id(draft, claim):

    with pytest.raises(
        ValidationError,
        match="DUPLICATE_CLAIM_ID",
    ):

        rebuild(
            draft,
            claims=(claim, claim),
        )


def test_claim_session_mismatch(draft, claim):

    invalid_claim = rebuild(
        claim,
        session_id="different-session",
    )

    with pytest.raises(
        ValidationError,
        match="CLAIM_SESSION_MISMATCH",
    ):

        rebuild(
            draft,
            claims=(invalid_claim,),
        )


def test_claim_outside_report_scope(draft, claim):

    invalid_claim = rebuild(
        claim,
        attempt_ids=("different-attempt",),
    )

    with pytest.raises(
        ValidationError,
        match="CLAIM_OUTSIDE_REPORT_SCOPE",
    ):

        rebuild(
            draft,
            claims=(invalid_claim,),
        )


# --------------------------------------------------
# 7. VerifiedReport
# --------------------------------------------------


def test_valid_verified_report(verified_report):

    assert verified_report.schema_version == (
        "verified-report.v1"
    )

    assert len(verified_report.verified_claims) == 1

    assert verified_report.omitted_claims == ()

    assert verified_report.delivery_state == (
        "not_attempted"
    )


def test_duplicate_verified_claim(
    verified_report,
    claim,
):

    with pytest.raises(
        ValidationError,
        match="DUPLICATE_VERIFIED_CLAIM",
    ):

        rebuild(
            verified_report,
            verified_claims=(claim, claim),
        )


def test_claim_both_verified_and_omitted(
    verified_report,
    claim,
):

    omitted = OmittedClaim(
        claim=claim,
        reason_codes=("UNSUPPORTED_CLAIM",),
    )

    with pytest.raises(
        ValidationError,
        match="CLAIM_BOTH_VERIFIED_AND_OMITTED",
    ):

        rebuild(
            verified_report,
            omitted_claims=(omitted,),
        )


def test_duplicate_omitted_claim(
    verified_report,
    claim,
):

    omitted = OmittedClaim(
        claim=claim,
        reason_codes=("UNSUPPORTED_CLAIM",),
    )

    with pytest.raises(
        ValidationError,
        match="DUPLICATE_OMITTED_CLAIM",
    ):

        rebuild(
            verified_report,
            verified_claims=(),
            omitted_claims=(omitted, omitted),
        )


def test_missing_verification_finding(
    verified_report,
):

    with pytest.raises(
        ValidationError,
        match="VERIFICATION_FINDING_COVERAGE_MISMATCH",
    ):

        rebuild(
            verified_report,
            verification_findings=(),
        )


def test_duplicate_verification_finding(
    verified_report,
):

    finding = (
        verified_report.verification_findings[0]
    )

    with pytest.raises(
        ValidationError,
        match="DUPLICATE_VERIFICATION_FINDING",
    ):

        rebuild(
            verified_report,
            verification_findings=(
                finding,
                finding,
            ),
        )


def test_unsupported_claim_cannot_be_verified(
    verified_report,
):

    finding = rebuild(
        verified_report.verification_findings[0],
        status="unsupported",
    )

    with pytest.raises(
        ValidationError,
        match="INVALID_VERIFIED_CLAIM_STATUS",
    ):

        rebuild(
            verified_report,
            verification_findings=(finding,),
        )


def test_verified_claim_session_mismatch(
    verified_report,
    claim,
):

    invalid_claim = rebuild(
        claim,
        session_id="different-session",
    )

    with pytest.raises(
        ValidationError,
        match="VERIFIED_CLAIM_SESSION_MISMATCH",
    ):

        rebuild(
            verified_report,
            verified_claims=(invalid_claim,),
        )


def test_verified_claim_scope_mismatch(
    verified_report,
    claim,
):

    invalid_claim = rebuild(
        claim,
        attempt_ids=("different-attempt",),
    )

    with pytest.raises(
        ValidationError,
        match="VERIFIED_CLAIM_SCOPE_MISMATCH",
    ):

        rebuild(
            verified_report,
            verified_claims=(invalid_claim,),
        )


def test_duplicate_rendered_section(
    verified_report,
):

    section = verified_report.rendered_sections[0]

    with pytest.raises(
        ValidationError,
        match="DUPLICATE_RENDERED_SECTION",
    ):

        rebuild(
            verified_report,
            rendered_sections=(
                section,
                section,
            ),
        )


def test_unverified_claim_in_rendered_section(
    verified_report,
):

    section = rebuild(
        verified_report.rendered_sections[0],
        claim_ids=("unverified-claim",),
    )

    with pytest.raises(
        ValidationError,
        match="UNVERIFIED_CLAIM_IN_RENDERED_SECTION",
    ):

        rebuild(
            verified_report,
            rendered_sections=(section,),
        )


def test_valid_omitted_claim(
    verified_report,
    claim,
):

    omitted = OmittedClaim(
        claim=claim,
        reason_codes=("NUMERIC_VALUE_MISMATCH",),
    )

    finding = VerificationFinding(
        claim_id=claim.claim_id,
        status="unsupported",
        reason_codes=("NUMERIC_VALUE_MISMATCH",),
        evidence_refs=claim.evidence_refs,
    )

    result = rebuild(
        verified_report,
        verified_claims=(),
        omitted_claims=(omitted,),
        verification_findings=(finding,),
        rendered_sections=(),
    )

    assert result.verified_claims == ()

    assert len(result.omitted_claims) == 1


def test_supported_claim_cannot_be_omitted(
    verified_report,
    claim,
):

    omitted = OmittedClaim(
        claim=claim,
        reason_codes=("UNSUPPORTED_CLAIM",),
    )

    with pytest.raises(
        ValidationError,
        match="INVALID_OMITTED_CLAIM_STATUS",
    ):

        rebuild(
            verified_report,
            verified_claims=(),
            omitted_claims=(omitted,),
            rendered_sections=(),
        )


# --------------------------------------------------
# 8. Composition request
# --------------------------------------------------


def test_valid_composition_request(
    report_request,
    bundle,
    policy,
):

    request = ReportCompositionRequest(
        report_request=report_request,
        evidence_bundle=bundle,
        policy=policy,
    )

    assert request.report_request == report_request


def test_composition_session_mismatch(
    report_request,
    bundle,
    policy,
):

    invalid_request = rebuild(
        report_request,
        session_id="different-session",
    )

    with pytest.raises(
        ValidationError,
        match="REPORT_BUNDLE_SESSION_MISMATCH",
    ):

        ReportCompositionRequest(
            report_request=invalid_request,
            evidence_bundle=bundle,
            policy=policy,
        )


def test_composition_scope_mismatch(
    report_request,
    bundle,
    policy,
):

    invalid_request = rebuild(
        report_request,
        attempt_ids=("different-attempt",),
    )

    with pytest.raises(
        ValidationError,
        match="REPORT_BUNDLE_SCOPE_MISMATCH",
    ):

        ReportCompositionRequest(
            report_request=invalid_request,
            evidence_bundle=bundle,
            policy=policy,
        )


# --------------------------------------------------
# 9. Verification request
# --------------------------------------------------


def test_valid_verification_request(
    draft,
    bundle,
    policy,
):

    request = ReportVerificationRequest(
        draft=draft,
        evidence_bundle=bundle,
        policy=policy,
    )

    assert request.draft == draft


def test_verification_session_mismatch(
    draft,
    bundle,
    policy,
):

    invalid_bundle = rebuild(
        bundle,
        session_id="different-session",
        references=(),
    )

    with pytest.raises(
        ValidationError,
        match="DRAFT_BUNDLE_SESSION_MISMATCH",
    ):

        ReportVerificationRequest(
            draft=draft,
            evidence_bundle=invalid_bundle,
            policy=policy,
        )


def test_verification_scope_mismatch(
    draft,
    bundle,
    policy,
):

    invalid_bundle = rebuild(
        bundle,
        attempt_ids=("different-attempt",),
        references=(),
    )

    with pytest.raises(
        ValidationError,
        match="DRAFT_BUNDLE_SCOPE_MISMATCH",
    ):

        ReportVerificationRequest(
            draft=draft,
            evidence_bundle=invalid_bundle,
            policy=policy,
        )


def test_verification_policy_version_mismatch(
    draft,
    bundle,
    policy,
):

    changed_policy = rebuild(
        policy,
        policy_version="different-policy.v1",
    )

    with pytest.raises(
        ValidationError,
        match="REPORT_POLICY_VERSION_MISMATCH",
    ):

        ReportVerificationRequest(
            draft=draft,
            evidence_bundle=bundle,
            policy=changed_policy,
        )


# --------------------------------------------------
# 10. Execution and delivery context
# --------------------------------------------------


def test_report_context():

    context = ReportContext(
        session_id="session-001",
        command_epoch=1,
    )

    assert context.command_epoch == 1


def test_delivery_context():

    context = DeliveryContext(
        session_id="session-001",
        command_epoch=1,
        allowed_attempt_ids=("attempt-001",),
    )

    assert context.rendering_target == (
        "structured_report"
    )


def test_negative_command_epoch_rejected():

    with pytest.raises(ValidationError):

        ReportContext(
            session_id="session-001",
            command_epoch=-1,
        )


# --------------------------------------------------
# 11. Immutability and serialization
# --------------------------------------------------


def test_report_claim_is_immutable(claim):

    with pytest.raises(ValidationError):

        claim.value = 0.99


def test_report_draft_is_immutable(draft):

    with pytest.raises(ValidationError):

        draft.summary = "Changed summary"


def test_verified_report_is_immutable(
    verified_report,
):

    with pytest.raises(ValidationError):

        verified_report.delivery_state = "delivered"


def test_nested_claim_is_immutable(
    verified_report,
):

    with pytest.raises(ValidationError):

        verified_report.verified_claims[0].value = 0.99


def test_draft_json_roundtrip(draft):

    restored = ReportDraft.model_validate_json(
        draft.model_dump_json()
    )

    assert restored == draft


def test_verified_report_json_roundtrip(
    verified_report,
):

    restored = VerifiedReport.model_validate_json(
        verified_report.model_dump_json()
    )

    assert restored == verified_report


def test_unknown_field_rejected(claim):

    with pytest.raises(ValidationError):

        rebuild(
            claim,
            unexpected_field="unknown",
        )
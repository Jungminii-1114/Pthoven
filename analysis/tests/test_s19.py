"""Tests for S-19 explanation review and report verification."""

import pytest

from pthoven_analysis.report_contracts import (
    ReportClaim,
    ReportVerificationRequest,
    DeliveryContext,
    VerifiedReport,
)

from pthoven_analysis.report_verification import (
    review_unsupported_explanations,
    verify_and_deliver_report,
)

from pthoven_analysis.report_evidence import (
    assemble_report_evidence,
)

from test_report_evidence import (
    practice_case,
    comparison_case,
    make_reference,
    make_bundle,
    make_comparison_reference,
)

from test_report_numeric_facts import (
    policy,
    rebuild,
)

from test_report_numeric_verification import (
    find_claim,
    replace_claim,
    get_finding,
)

from test_s18 import (
    run_practice,
    make_request,
    make_context,
)

from pthoven_analysis.report import (
    compose_grounded_report,
)


STEPS = (
    "verify_numeric_claims",
    "verify_action_and_scope_claims",
    "review_unsupported_explanations",
    "deliver_verified_sections",
)


# --------------------------------------------------
# 1. Shared fixtures and helpers
# --------------------------------------------------


@pytest.fixture
def s19_case(practice_case, policy):

    result, snapshot, store, composition = run_practice(
        practice_case,
        policy,
        "mixed",
    )

    assert result.status == "success"
    assert result.data is not None

    request = ReportVerificationRequest(
        draft=result.data,
        evidence_bundle=composition.evidence_bundle,
        policy=policy,
    )

    context = DeliveryContext(
        session_id=snapshot.session_id,
        command_epoch=snapshot.command_epoch,
        allowed_attempt_ids=(snapshot.attempt_id,),
    )

    evidence = assemble_report_evidence(
        composition.report_request,
        composition.evidence_bundle,
        store,
    )

    return request, context, store, evidence


def run_case(case, draft=None):

    request, context, store, _ = case

    if draft is not None:

        request = rebuild(
            request,
            draft=draft,
        )

    return verify_and_deliver_report(
        request,
        context,
        store,
    )


def rendered_lines(report):

    return tuple(
        line
        for section in report.rendered_sections
        for line in section.lines
    )


def add_claim(draft, claim):

    return rebuild(
        draft,
        claims=(*draft.claims, claim),
    )


def make_free_text_claim(
    draft,
    claim_type,
    section,
    statement,
):

    return ReportClaim(
        claim_id="unsupported-test-claim",
        claim_type=claim_type,
        section=section,
        statement=statement,
        session_id=draft.session_id,
        attempt_ids=draft.attempt_ids,
        evidence_refs=draft.evidence_refs,
    )


# --------------------------------------------------
# 2. Explanation verification
# --------------------------------------------------


def test_valid_limitations_verified(s19_case):

    request, _, _, evidence = s19_case

    result = review_unsupported_explanations(
        request.draft,
        evidence,
        request.policy,
    )

    expected = tuple(
        claim
        for claim in request.draft.claims
        if claim.claim_type == "uncertainty"
    )

    assert result.verified_claims == expected
    assert result.omitted_claims == ()


def test_modified_limitation_rejected(s19_case):

    request, _, _, evidence = s19_case

    draft = request.draft

    original = next(
        claim
        for claim in draft.claims
        if claim.claim_id == (
            "limitation:PHYSICAL_CONTACT_NOT_VERIFIED"
        )
    )

    modified = rebuild(
        original,
        statement="실제 접촉이 확인되었습니다.",
    )

    invalid = replace_claim(
        draft,
        original,
        modified,
    )

    result = review_unsupported_explanations(
        invalid,
        evidence,
        request.policy,
    )

    finding = get_finding(
        result,
        original.claim_id,
    )

    assert finding.status == "unsupported"

    assert (
        "LIMITATION_CLAIM_MISMATCH"
        in finding.reason_codes
    )


@pytest.mark.parametrize(
    "claim_type, section, statement, reason",
    [
        (
            "observation",
            "observations",
            "손가락 근력이 부족합니다.",
            "UNSUPPORTED_FREE_TEXT_OBSERVATION",
        ),
        (
            "observation",
            "observations",
            "피로가 누적되었습니다.",
            "UNSUPPORTED_FREE_TEXT_OBSERVATION",
        ),
        (
            "hypothesis",
            "uncertainties",
            "손가락 독립성이 부족할 가능성이 있습니다.",
            "HYPOTHESIS_NOT_VERIFIED",
        ),
        (
            "recommendation",
            "next_practice",
            "다음에는 템포를 40 BPM으로 낮추세요.",
            "RECOMMENDATION_EVIDENCE_NOT_RESOLVED",
        ),
        (
            "uncertainty",
            "uncertainties",
            "모든 관측 결과가 정확합니다.",
            "UNKNOWN_LIMITATION_CLAIM",
        ),
    ],
)
def test_unsupported_explanations_rejected(
    s19_case,
    claim_type,
    section,
    statement,
    reason,
):

    request, _, _, evidence = s19_case

    claim = make_free_text_claim(
        request.draft,
        claim_type,
        section,
        statement,
    )

    draft = add_claim(
        request.draft,
        claim,
    )

    result = review_unsupported_explanations(
        draft,
        evidence,
        request.policy,
    )

    finding = get_finding(
        result,
        claim.claim_id,
    )

    assert finding.status == "unverifiable"
    assert reason in finding.reason_codes


# --------------------------------------------------
# 3. Successful S-19 execution
# --------------------------------------------------


def test_s19_verified_report(s19_case):

    result = run_case(s19_case)

    assert result.status == "success"
    assert result.outcome == "verified"

    assert isinstance(
        result.data,
        VerifiedReport,
    )

    assert result.data.omitted_claims == ()


def test_s19_all_steps_success(s19_case):

    result = run_case(s19_case)

    assert set(result.diagnostics) == set(STEPS)

    for step in STEPS:

        assert result.diagnostics[step].status == (
            "success"
        )


def test_s19_common_result_contract(s19_case):

    result = run_case(s19_case)

    assert set(result.model_dump()) == {
        "status",
        "data",
        "diagnostics",
        "outcome",
    }


def test_s19_claim_coverage(s19_case):

    request, _, _, _ = s19_case

    result = run_case(s19_case)

    original = {
        claim.claim_id
        for claim in request.draft.claims
    }

    verified = {
        claim.claim_id
        for claim in result.data.verified_claims
    }

    findings = {
        finding.claim_id
        for finding in result.data.verification_findings
    }

    assert original == verified == findings


def test_s19_delivery_not_claimed(s19_case):

    result = run_case(s19_case)

    assert result.data.delivery_state == (
        "not_attempted"
    )


def test_s19_synthetic_provenance_visible(s19_case):

    result = run_case(s19_case)

    assert any(
        "합성 자료" in line
        for line in rendered_lines(result.data)
    )


# --------------------------------------------------
# 4. Partial report and safe rendering
# --------------------------------------------------


def test_s19_wrong_numeric_claim_omitted(s19_case):

    request, _, _, _ = s19_case

    original = find_claim(
        request.draft,
        "matched_note_ratio",
    )

    modified = rebuild(
        original,
        value=0.99,
        statement="일치율은 99%입니다.",
    )

    draft = replace_claim(
        request.draft,
        original,
        modified,
    )

    result = run_case(
        s19_case,
        draft,
    )

    assert result.status == "success"
    assert result.outcome == "partially_supported"

    assert len(result.data.omitted_claims) == 1

    assert "일치율은 99%입니다." not in (
        rendered_lines(result.data)
    )


def test_s19_raw_draft_text_not_rendered(s19_case):

    request, _, _, _ = s19_case

    fabricated = "모든 음표를 완벽하게 연주했습니다."

    draft = rebuild(
        request.draft,
        summary=fabricated,
        observations=(fabricated,),
        actual_actions=(fabricated,),
        changes=(fabricated,),
        next_practice=(fabricated,),
    )

    result = run_case(
        s19_case,
        draft,
    )

    assert result.status == "success"

    assert fabricated not in (
        rendered_lines(result.data)
    )


def test_s19_unsupported_diagnosis_not_rendered(
    s19_case,
):

    request, _, _, _ = s19_case

    claim = make_free_text_claim(
        request.draft,
        "observation",
        "observations",
        "손가락 근력이 부족합니다.",
    )

    result = run_case(
        s19_case,
        add_claim(request.draft, claim),
    )

    assert result.outcome == "partially_supported"

    assert claim.statement not in (
        rendered_lines(result.data)
    )

    assert any(
        item.claim == claim
        for item in result.data.omitted_claims
    )


def test_s19_unverified_action_not_rendered(
    s19_case,
):

    request, _, _, _ = s19_case

    claim = make_free_text_claim(
        request.draft,
        "actual_action",
        "actual_actions",
        "연습 템포를 40 BPM으로 낮추었습니다.",
    )

    result = run_case(
        s19_case,
        add_claim(request.draft, claim),
    )

    assert result.outcome == "partially_supported"

    assert claim.statement not in (
        rendered_lines(result.data)
    )


def test_s19_rendered_claims_are_verified(s19_case):

    result = run_case(s19_case)

    verified = {
        claim.claim_id
        for claim in result.data.verified_claims
    }

    for section in result.data.rendered_sections:

        assert set(section.claim_ids).issubset(
            verified
        )


# --------------------------------------------------
# 5. Mandatory claim coverage
# --------------------------------------------------


@pytest.mark.parametrize(
    "metric_name",
    [
        "evaluable_note_count",
        "excluded_note_count",
        "unknown_note_count",
        "duration_mae_ms",
    ],
)
def test_s19_missing_mandatory_metric_withheld(
    s19_case,
    metric_name,
):

    request, _, _, _ = s19_case

    draft = rebuild(
        request.draft,
        claims=tuple(
            claim
            for claim in request.draft.claims
            if claim.metric_name != metric_name
        ),
    )

    result = run_case(
        s19_case,
        draft,
    )

    assert result.status == "success"
    assert result.outcome == "withheld_report"

    assert all(
        section.section in (
            "summary",
            "uncertainties",
        )
        for section in result.data.rendered_sections
    )


def test_s19_missing_contact_limitation_withheld(
    s19_case,
):

    request, _, _, _ = s19_case

    draft = rebuild(
        request.draft,
        claims=tuple(
            claim
            for claim in request.draft.claims
            if claim.claim_id != (
                "limitation:PHYSICAL_CONTACT_NOT_VERIFIED"
            )
        ),
    )

    result = run_case(
        s19_case,
        draft,
    )

    assert result.outcome == "withheld_report"


def test_s19_missing_core_metrics_withheld(
    s19_case,
):

    request, _, _, _ = s19_case

    draft = rebuild(
        request.draft,
        claims=tuple(
            claim
            for claim in request.draft.claims
            if claim.metric_name not in (
                "matched_note_ratio",
                "timing_mae_ms",
            )
        ),
    )

    result = run_case(
        s19_case,
        draft,
    )

    assert result.outcome == "withheld_report"


def test_s19_empty_claims_withheld(s19_case):

    request, _, _, _ = s19_case

    draft = rebuild(
        request.draft,
        claims=(),
    )

    result = run_case(
        s19_case,
        draft,
    )

    assert result.status == "success"
    assert result.outcome == "withheld_report"


# --------------------------------------------------
# 6. Empty evidence
# --------------------------------------------------


def test_s19_empty_evidence_report(
    practice_case,
    policy,
):

    _, store, snapshot, request = practice_case()

    composition = make_request(
        request,
        [],
        policy,
    )

    draft_result = compose_grounded_report(
        composition,
        make_context(snapshot),
        store,
    )

    assert draft_result.status == "success"
    assert draft_result.outcome == "limited_report"

    verification_request = ReportVerificationRequest(
        draft=draft_result.data,
        evidence_bundle=composition.evidence_bundle,
        policy=policy,
    )

    context = DeliveryContext(
        session_id=snapshot.session_id,
        command_epoch=snapshot.command_epoch,
        allowed_attempt_ids=(snapshot.attempt_id,),
    )

    result = verify_and_deliver_report(
        verification_request,
        context,
        store,
    )

    assert result.status == "success"
    assert result.outcome == "withheld_report"

    assert not any(
        claim.claim_type == "numeric_fact"
        for claim in result.data.verified_claims
    )


# --------------------------------------------------
# 7. Context and execution errors
# --------------------------------------------------


def test_s19_delivery_session_mismatch(s19_case):

    request, context, store, _ = s19_case

    invalid = rebuild(
        context,
        session_id="different-session",
    )

    result = verify_and_deliver_report(
        request,
        invalid,
        store,
    )

    assert result.status == "error"
    assert result.data is None

    assert result.diagnostics[
        "verify_numeric_claims"
    ].error_code == "DELIVERY_CONTEXT_SESSION_MISMATCH"


def test_s19_delivery_scope_mismatch(s19_case):

    request, context, store, _ = s19_case

    invalid = rebuild(
        context,
        allowed_attempt_ids=("different-attempt",),
    )

    result = verify_and_deliver_report(
        request,
        invalid,
        store,
    )

    assert result.status == "error"
    assert result.data is None

    assert result.diagnostics[
        "verify_numeric_claims"
    ].error_code == "DELIVERY_CONTEXT_SCOPE_MISMATCH"


def test_s19_original_storage_read_again(s19_case):

    _, _, store, _ = s19_case

    # S-18 has succeeded, but original evidence
    # becomes invalid before S-19 executes.

    store.path.write_text(
        "invalid-json\n",
        encoding="utf-8",
    )

    result = run_case(s19_case)

    assert result.status == "error"
    assert result.data is None

    assert result.diagnostics[
        "verify_numeric_claims"
    ].error_code == "REPORT_VERIFICATION_STORAGE_FAILED"


@pytest.mark.parametrize(
    "failed_step",
    STEPS,
)
def test_s19_internal_step_failure(
    s19_case,
    monkeypatch,
    failed_step,
):

    import pthoven_analysis.report_verification as module

    def fail(*args, **kwargs):

        raise ValueError("TEST_VERIFICATION_FAILURE")

    monkeypatch.setattr(
        module,
        failed_step,
        fail,
    )

    result = run_case(s19_case)

    assert result.status == "error"
    assert result.data is None

    assert (
        result.diagnostics[failed_step].status
        == "failed"
    )

    assert (
        result.diagnostics[failed_step].error_code
        == "TEST_VERIFICATION_FAILURE"
    )

    index = STEPS.index(failed_step)

    for step in STEPS[index + 1:]:

        assert result.diagnostics[step].status == (
            "skipped"
        )


# --------------------------------------------------
# 8. Comparison integration
# --------------------------------------------------


def test_s19_comparison_report_integration(
    comparison_case,
    policy,
):

    (
        store,
        comparison_store,
        before,
        after,
        original,
        request,
    ) = comparison_case

    composition = make_request(
        request,
        [
            make_reference(before),
            make_reference(after),
            make_comparison_reference(
                original,
                request,
                "comparability_report",
            ),
            make_comparison_reference(
                original,
                request,
                "intervention_comparison",
            ),
        ],
        policy,
    )

    draft_result = compose_grounded_report(
        composition,
        make_context(after),
        store,
        comparison_store,
    )

    assert draft_result.status == "success"

    verification_request = ReportVerificationRequest(
        draft=draft_result.data,
        evidence_bundle=composition.evidence_bundle,
        policy=policy,
    )

    context = DeliveryContext(
        session_id=after.session_id,
        command_epoch=after.command_epoch,
        allowed_attempt_ids=(
            before.attempt_id,
            after.attempt_id,
        ),
    )

    result = verify_and_deliver_report(
        verification_request,
        context,
        store,
        comparison_store,
    )

    assert result.status == "success"
    assert result.outcome == "verified"

    changes = [
        claim
        for claim in result.data.verified_claims
        if claim.claim_type == "conditional_change"
    ]

    assert len(changes) == 2

    assert not any(
        claim.claim_type == "actual_action"
        for claim in result.data.verified_claims
    )


# --------------------------------------------------
# 9. Determinism and serialization
# --------------------------------------------------


def test_s19_deterministic(s19_case):

    first = run_case(s19_case)
    second = run_case(s19_case)

    assert first == second


def test_s19_original_storage_unchanged(s19_case):

    _, _, store, _ = s19_case

    original = store.path.read_bytes()

    result = run_case(s19_case)

    assert result.status == "success"

    assert store.path.read_bytes() == original


def test_s19_verified_report_json_roundtrip(s19_case):

    result = run_case(s19_case)

    restored = VerifiedReport.model_validate_json(
        result.data.model_dump_json()
    )

    assert restored == result.data
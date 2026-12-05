"""Tests for S-18 explanation generation and classification."""

import pytest

from pthoven_analysis.report import (
    generate_explanations,
    render_numeric_facts,
    separate_facts_and_hypotheses,
)

from pthoven_analysis.report_contracts import ReportClaim

from pthoven_analysis.report_evidence import (
    assemble_report_evidence,
)

from test_report_evidence import (
    practice_case,
    comparison_case,
    make_reference,
    make_bundle,
)

from test_report_numeric_facts import (
    policy,
    rebuild,
    prepare_evidence,
    prepare_comparison_evidence,
)


# --------------------------------------------------
# 1. Shared helpers
# --------------------------------------------------


def generate(evidence, policy):

    numeric = render_numeric_facts(
        evidence,
        policy,
    )

    return generate_explanations(
        numeric,
        evidence,
        policy,
    )


def find_numeric_claim(result, metric_name):

    return next(
        claim
        for claim in result.claims
        if (
            claim.claim_type == "numeric_fact"
            and claim.metric_name == metric_name
        )
    )


@pytest.fixture
def explanations(practice_case, policy):

    evidence, _ = prepare_evidence(
        practice_case,
        "mixed",
    )

    return generate(evidence, policy)


# --------------------------------------------------
# 2. Practice explanations
# --------------------------------------------------


@pytest.mark.parametrize("name", ["clean", "mixed"])
def test_all_numeric_claims_generated(
    practice_case,
    policy,
    name,
):

    evidence, _ = prepare_evidence(
        practice_case,
        name,
    )

    result = generate(evidence, policy)

    claims = [
        claim
        for claim in result.claims
        if claim.claim_type == "numeric_fact"
    ]

    assert len(claims) == 11


def test_ratio_display(explanations):

    claim = find_numeric_claim(
        explanations,
        "matched_note_ratio",
    )

    assert claim.value == pytest.approx(7 / 9)

    assert "77.78%" in claim.statement

    assert "9개" in claim.statement

    assert claim.denominator == 9

    assert claim.excluded_count == 1


def test_timing_display(explanations):

    claim = find_numeric_claim(
        explanations,
        "timing_mae_ms",
    )

    assert claim.value == pytest.approx(345 / 7)

    assert "49.29ms" in claim.statement

    assert "7개" in claim.statement

    assert claim.denominator == 7


def test_count_display(explanations):

    claim = find_numeric_claim(
        explanations,
        "matched_note_count",
    )

    assert "7개" in claim.statement

    assert claim.value == 7

    assert claim.unit == "count"


def test_unknown_is_not_missed(explanations):

    claim = find_numeric_claim(
        explanations,
        "unknown_note_count",
    )

    assert "관측 불가" in claim.statement

    assert "실제 연주 누락과 구분" in claim.statement

    assert claim.value == 1


def test_unavailable_duration_display(explanations):

    claim = find_numeric_claim(
        explanations,
        "duration_mae_ms",
    )

    assert claim.value is None

    assert claim.section == "uncertainties"

    assert "산출 불가" in claim.statement

    assert "0.00ms" not in claim.statement

    assert claim.unavailable_reason == (
        "PRESS_RELEASE_NOT_DEFINED"
    )


def test_zero_timing_is_available(
    practice_case,
    policy,
):

    evidence, _ = prepare_evidence(
        practice_case,
        "clean",
    )

    result = generate(evidence, policy)

    claim = find_numeric_claim(
        result,
        "timing_mae_ms",
    )

    assert claim.value == 0.0

    assert claim.section == "observations"

    assert "0.00ms" in claim.statement

    assert claim.unavailable_reason is None


def test_numeric_claim_preserves_scope(
    practice_case,
    policy,
):

    evidence, snapshot = prepare_evidence(
        practice_case,
    )

    result = generate(evidence, policy)

    claim = find_numeric_claim(
        result,
        "matched_note_ratio",
    )

    assert claim.session_id == snapshot.session_id

    assert claim.attempt_ids == (
        snapshot.attempt_id,
    )

    assert claim.evidence_refs == (
        snapshot.snapshot_id,
    )

    assert snapshot.snapshot_id in claim.statement


def test_synthetic_source_visible(explanations):

    claim = find_numeric_claim(
        explanations,
        "matched_note_ratio",
    )

    assert "합성 자료" in claim.statement

    assert "SYNTHETIC_REPORT_ONLY" in (
        explanations.caveats
    )


# --------------------------------------------------
# 3. Limitations and unsupported information
# --------------------------------------------------


def test_contact_limitation_visible(explanations):

    claim = next(
        claim
        for claim in explanations.claims
        if claim.claim_id == (
            "limitation:PHYSICAL_CONTACT_NOT_VERIFIED"
        )
    )

    assert claim.claim_type == "uncertainty"

    assert "확인되지 않았습니다" in claim.statement


def test_provisional_camera_input_visible(explanations):

    claim = next(
        claim
        for claim in explanations.claims
        if claim.claim_id == (
            "limitation:CAMERA_PROVISIONAL_INPUT"
        )
    )

    assert "잠정 가상 입력" in claim.statement


def test_no_invented_actions_or_recommendations(
    explanations,
):

    assert not any(
        claim.claim_type in (
            "actual_action",
            "recommendation",
            "hypothesis",
        )
        for claim in explanations.claims
    )


def test_missing_evidence_is_explained(
    practice_case,
    policy,
):

    _, store, snapshot, request = practice_case()

    reference = make_reference(
        snapshot,
        ref="missing-snapshot",
    )

    evidence = assemble_report_evidence(
        request,
        make_bundle(request, [reference]),
        store,
    )

    result = generate(evidence, policy)

    claims = [
        claim
        for claim in result.claims
        if claim.claim_id.startswith(
            "missing-evidence:"
        )
    ]

    assert len(claims) == 1

    assert claims[0].claim_type == "uncertainty"

    assert claims[0].evidence_refs == ()

    assert "PRACTICE_SNAPSHOT_NOT_FOUND" in (
        claims[0].statement
    )


def test_empty_evidence_has_no_numeric_claims(
    practice_case,
    policy,
):

    _, store, _, request = practice_case()

    evidence = assemble_report_evidence(
        request,
        make_bundle(request, []),
        store,
    )

    result = generate(evidence, policy)

    assert not any(
        claim.claim_type == "numeric_fact"
        for claim in result.claims
    )


# --------------------------------------------------
# 4. Comparison explanations
# --------------------------------------------------


def test_comparison_claims_generated(
    comparison_case,
    policy,
):

    evidence, _, _, _ = (
        prepare_comparison_evidence(
            comparison_case
        )
    )

    result = generate(evidence, policy)

    claims = [
        claim
        for claim in result.claims
        if claim.claim_type == "conditional_change"
    ]

    assert len(claims) == 2

    assert all(
        claim.section == "changes"
        for claim in claims
    )


def test_comparison_claim_values_preserved(
    comparison_case,
    policy,
):

    evidence, _, _, original = (
        prepare_comparison_evidence(
            comparison_case
        )
    )

    result = generate(evidence, policy)

    deltas = {
        item.metric_name: item
        for item in (
            original.intervention_comparison.metric_deltas
        )
    }

    for claim in result.claims:

        if claim.claim_type != "conditional_change":
            continue

        delta = deltas[claim.metric_name]

        assert claim.value == delta.delta

        assert claim.unit == delta.unit

        assert (
            claim.excluded_count
            == delta.excluded_count
        )


def test_comparison_ability_caveat(
    comparison_case,
    policy,
):

    evidence, _, _, _ = (
        prepare_comparison_evidence(
            comparison_case
        )
    )

    result = generate(evidence, policy)

    claims = [
        claim
        for claim in result.claims
        if claim.claim_type == "conditional_change"
    ]

    assert claims

    for claim in claims:

        assert (
            "실제 연주 능력 향상이나"
            in claim.statement
        )

        assert (
            "인과적 효과를 입증하지 않습니다"
            in claim.statement
        )


def test_comparison_scope_visible(
    comparison_case,
    policy,
):

    evidence, _, _, original = (
        prepare_comparison_evidence(
            comparison_case
        )
    )

    result = generate(evidence, policy)

    scope = (
        original.comparability_report.comparison_scope
    )

    expected = (
        "변경된 연습 조건"
        if scope == "changed_conditions"
        else "비교 정책상 동일 조건"
    )

    claims = [
        claim
        for claim in result.claims
        if claim.claim_type == "conditional_change"
    ]

    assert claims

    assert all(
        expected in claim.statement
        for claim in claims
    )


def test_comparison_does_not_create_actual_action(
    comparison_case,
    policy,
):

    evidence, _, _, _ = (
        prepare_comparison_evidence(
            comparison_case
        )
    )

    result = generate(evidence, policy)

    assert not any(
        claim.claim_type == "actual_action"
        for claim in result.claims
    )

    assert (
        "ORIGINAL_APPLICATION_ACK_NOT_RESOLVED"
        in result.caveats
    )


# --------------------------------------------------
# 5. Invalid numeric evidence
# --------------------------------------------------


def test_modified_numeric_facts_rejected(
    practice_case,
    policy,
):

    evidence, _ = prepare_evidence(
        practice_case,
        "mixed",
    )

    numeric = render_numeric_facts(
        evidence,
        policy,
    )

    facts = list(numeric.practice_facts)

    facts[0] = rebuild(
        facts[0],
        value=999.0,
    )

    invalid = rebuild(
        numeric,
        practice_facts=tuple(facts),
    )

    with pytest.raises(
        ValueError,
        match="EXPLANATION_NUMERIC_FACT_MISMATCH",
    ):

        generate_explanations(
            invalid,
            evidence,
            policy,
        )


def test_explanation_session_mismatch(
    practice_case,
    policy,
):

    evidence, _ = prepare_evidence(
        practice_case,
    )

    numeric = render_numeric_facts(
        evidence,
        policy,
    )

    invalid = rebuild(
        numeric,
        session_id="other-session",
    )

    with pytest.raises(
        ValueError,
        match="EXPLANATION_SESSION_MISMATCH",
    ):

        generate_explanations(
            invalid,
            evidence,
            policy,
        )


def test_explanation_scope_mismatch(
    practice_case,
    policy,
):

    evidence, _ = prepare_evidence(
        practice_case,
    )

    numeric = render_numeric_facts(
        evidence,
        policy,
    )

    invalid = rebuild(
        numeric,
        attempt_ids=("other-attempt",),
    )

    with pytest.raises(
        ValueError,
        match="EXPLANATION_SCOPE_MISMATCH",
    ):

        generate_explanations(
            invalid,
            evidence,
            policy,
        )


# --------------------------------------------------
# 6. Claim classification
# --------------------------------------------------


def test_valid_classification(
    explanations,
    policy,
):

    result = separate_facts_and_hypotheses(
        explanations,
        policy,
    )

    assert result.observations

    assert result.uncertainties

    assert result.actual_actions == ()

    assert result.next_practice == ()

    assert result.claims == explanations.claims


def test_synthetic_summary(
    explanations,
    policy,
):

    result = separate_facts_and_hypotheses(
        explanations,
        policy,
    )

    assert "합성 자료" in result.summary


def test_empty_evidence_summary(
    practice_case,
    policy,
):

    _, store, _, request = practice_case()

    evidence = assemble_report_evidence(
        request,
        make_bundle(request, []),
        store,
    )

    result = separate_facts_and_hypotheses(
        generate(evidence, policy),
        policy,
    )

    assert "판단을 보류" in result.summary

    assert result.observations == ()


def test_duplicate_claim_rejected(
    explanations,
    policy,
):

    invalid = rebuild(
        explanations,
        claims=(
            explanations.claims[0],
            explanations.claims[0],
        ),
    )

    with pytest.raises(
        ValueError,
        match="DUPLICATE_CLASSIFICATION_CLAIM_ID",
    ):

        separate_facts_and_hypotheses(
            invalid,
            policy,
        )


@pytest.mark.parametrize(
    "changes, expected_code",
    [
        (
            {"session_id": "other-session"},
            "CLASSIFICATION_SESSION_MISMATCH",
        ),
        (
            {"attempt_ids": ("other-attempt",)},
            "CLASSIFICATION_SCOPE_MISMATCH",
        ),
        (
            {"section": "actual_actions"},
            "CLAIM_TYPE_SECTION_MISMATCH",
        ),
        (
            {"evidence_refs": ("unauthorized-ref",)},
            "CLASSIFICATION_EVIDENCE_SCOPE_MISMATCH",
        ),
        (
            {"evidence_refs": ()},
            "CLASSIFICATION_EVIDENCE_MISSING",
        ),
        (
            {"section": "uncertainties"},
            "NUMERIC_CLAIM_SECTION_MISMATCH",
        ),
    ],
)
def test_invalid_claim_classification(
    explanations,
    policy,
    changes,
    expected_code,
):

    claim = find_numeric_claim(
        explanations,
        "matched_note_ratio",
    )

    modified = rebuild(
        claim,
        **changes,
    )

    invalid = rebuild(
        explanations,
        claims=(modified,),
    )

    with pytest.raises(
        ValueError,
        match=expected_code,
    ):

        separate_facts_and_hypotheses(
            invalid,
            policy,
        )


def test_recommendation_not_classified_as_action(
    explanations,
    policy,
):

    claim = ReportClaim(
        claim_id="recommendation-test",
        claim_type="recommendation",
        section="actual_actions",
        statement="다음 시도에서 낮은 템포를 고려합니다.",
        session_id=explanations.session_id,
        attempt_ids=explanations.attempt_ids,
        evidence_refs=explanations.evidence_refs,
    )

    invalid = rebuild(
        explanations,
        claims=(claim,),
    )

    with pytest.raises(
        ValueError,
        match="CLAIM_TYPE_SECTION_MISMATCH",
    ):

        separate_facts_and_hypotheses(
            invalid,
            policy,
        )


def test_policy_excludes_changes(
    comparison_case,
    policy,
):

    evidence, _, _, _ = (
        prepare_comparison_evidence(
            comparison_case
        )
    )

    explanations = generate(
        evidence,
        policy,
    )

    restricted = rebuild(
        policy,
        included_sections=(
            "summary",
            "observations",
            "uncertainties",
        ),
    )

    result = separate_facts_and_hypotheses(
        explanations,
        restricted,
    )

    assert result.changes == ()

    assert not any(
        claim.claim_type == "conditional_change"
        for claim in result.claims
    )


def test_generation_is_deterministic(
    practice_case,
    policy,
):

    evidence, _ = prepare_evidence(
        practice_case,
        "mixed",
    )

    first = generate(evidence, policy)

    second = generate(evidence, policy)

    assert first == second


def test_classification_is_deterministic(
    explanations,
    policy,
):

    first = separate_facts_and_hypotheses(
        explanations,
        policy,
    )

    second = separate_facts_and_hypotheses(
        explanations,
        policy,
    )

    assert first == second
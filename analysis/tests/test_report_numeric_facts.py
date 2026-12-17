"""Tests for S-18 numeric report facts."""

import pytest

from pydantic import ValidationError

from pthoven_analysis.report import (
    NumericReportFact,
    NumericReportFacts,
    PRACTICE_METRIC_UNITS,
    render_numeric_facts,
)

from pthoven_analysis.report_contracts import (
    ReportPolicy,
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


# --------------------------------------------------
# 1. Test helpers
# --------------------------------------------------


@pytest.fixture
def policy():

    return ReportPolicy(
        policy_version="numeric-report-test.v1",
    )


def prepare_evidence(
    practice_case,
    name="clean",
):

    _, store, snapshot, request = practice_case(name)

    bundle = make_bundle(
        request,
        [make_reference(snapshot)],
    )

    evidence = assemble_report_evidence(
        request,
        bundle,
        store,
    )

    return evidence, snapshot


def prepare_comparison_evidence(
    comparison_case,
    *,
    include_s16=True,
    include_s17=True,
):

    (
        store,
        comparison_store,
        before,
        after,
        result,
        request,
    ) = comparison_case

    references = [
        make_reference(before),
        make_reference(after),
    ]

    if include_s16:

        references.append(
            make_comparison_reference(
                result,
                request,
                "comparability_report",
            )
        )

    if include_s17:

        references.append(
            make_comparison_reference(
                result,
                request,
                "intervention_comparison",
            )
        )

    evidence = assemble_report_evidence(
        request,
        make_bundle(request, references),
        store,
        comparison_store,
    )

    return evidence, before, after, result


def facts_by_name(facts):

    return {
        fact.metric_name: fact
        for fact in facts.practice_facts
    }


def rebuild(model, **changes):

    data = model.model_dump()
    data.update(changes)

    return type(model).model_validate(data)


# --------------------------------------------------
# 2. Normal numeric fact extraction
# --------------------------------------------------


@pytest.mark.parametrize(
    "name",
    ["clean", "mixed"],
)
def test_extract_all_practice_metrics(
    practice_case,
    policy,
    name,
):

    evidence, snapshot = prepare_evidence(
        practice_case,
        name,
    )

    result = render_numeric_facts(
        evidence,
        policy,
    )

    assert len(result.practice_facts) == 11

    assert {
        fact.metric_name
        for fact in result.practice_facts
    } == set(PRACTICE_METRIC_UNITS)

    assert result.session_id == snapshot.session_id

    assert result.attempt_ids == (
        snapshot.attempt_id,
    )


@pytest.mark.parametrize(
    "name",
    ["clean", "mixed"],
)
def test_all_original_metric_values_preserved(
    practice_case,
    policy,
    name,
):

    evidence, snapshot = prepare_evidence(
        practice_case,
        name,
    )

    result = render_numeric_facts(
        evidence,
        policy,
    )

    original = snapshot.metrics.model_dump()

    for fact in result.practice_facts:

        assert fact.value == original[
            fact.metric_name
        ]


def test_clean_numeric_values(
    practice_case,
    policy,
):

    evidence, _ = prepare_evidence(
        practice_case,
        "clean",
    )

    facts = facts_by_name(
        render_numeric_facts(evidence, policy)
    )

    assert facts["matched_note_count"].value == 10

    assert facts["wrong_note_count"].value == 0

    assert facts["missed_note_count"].value == 0

    assert facts["extra_note_count"].value == 0

    assert facts["unknown_note_count"].value == 0

    assert facts["evaluable_note_count"].value == 10

    assert facts["excluded_note_count"].value == 0

    assert facts["matched_note_ratio"].value == 1.0

    assert facts["timing_mae_ms"].value == 0.0

    assert facts["timing_sample_count"].value == 10


def test_mixed_numeric_values(
    practice_case,
    policy,
):

    evidence, _ = prepare_evidence(
        practice_case,
        "mixed",
    )

    facts = facts_by_name(
        render_numeric_facts(evidence, policy)
    )

    assert facts["matched_note_count"].value == 7

    assert facts["wrong_note_count"].value == 1

    assert facts["missed_note_count"].value == 1

    assert facts["extra_note_count"].value == 1

    assert facts["unknown_note_count"].value == 1

    assert facts["evaluable_note_count"].value == 9

    assert facts["excluded_note_count"].value == 1

    assert facts["matched_note_ratio"].value == pytest.approx(
        7 / 9
    )

    assert facts["timing_mae_ms"].value == pytest.approx(
        345 / 7
    )

    assert facts["timing_sample_count"].value == 7


# --------------------------------------------------
# 3. Units, denominators and original bindings
# --------------------------------------------------


def test_original_metric_bindings_preserved(
    practice_case,
    policy,
):

    evidence, snapshot = prepare_evidence(
        practice_case,
        "mixed",
    )

    result = render_numeric_facts(
        evidence,
        policy,
    )

    original = {
        item.metric_name: item
        for item in snapshot.metric_evidence
    }

    for fact in result.practice_facts:

        binding = original[fact.metric_name]

        assert fact.value == binding.value

        assert fact.unit == binding.unit

        assert fact.denominator == binding.denominator

        assert fact.excluded_count == binding.excluded_count

        assert (
            fact.formula_version
            == binding.formula_version
        )

        assert fact.input_source == binding.input_source

        assert (
            fact.unavailable_reason
            == binding.unavailable_reason
        )


def test_matched_ratio_denominator(
    practice_case,
    policy,
):

    evidence, _ = prepare_evidence(
        practice_case,
        "mixed",
    )

    facts = facts_by_name(
        render_numeric_facts(evidence, policy)
    )

    ratio = facts["matched_note_ratio"]

    assert ratio.unit == "ratio"

    assert ratio.denominator == 9

    assert ratio.excluded_count == 1


def test_timing_denominator(
    practice_case,
    policy,
):

    evidence, _ = prepare_evidence(
        practice_case,
        "mixed",
    )

    facts = facts_by_name(
        render_numeric_facts(evidence, policy)
    )

    timing = facts["timing_mae_ms"]

    assert timing.unit == "ms"

    assert timing.denominator == 7

    assert timing.excluded_count == 3


def test_count_metric_units(
    practice_case,
    policy,
):

    evidence, _ = prepare_evidence(practice_case)

    result = render_numeric_facts(
        evidence,
        policy,
    )

    for fact in result.practice_facts:

        assert fact.unit == (
            PRACTICE_METRIC_UNITS[fact.metric_name]
        )


# --------------------------------------------------
# 4. Unavailable metrics and missing evidence
# --------------------------------------------------


@pytest.mark.parametrize(
    "name",
    ["clean", "mixed"],
)
def test_unavailable_duration_preserved(
    practice_case,
    policy,
    name,
):

    evidence, _ = prepare_evidence(
        practice_case,
        name,
    )

    facts = facts_by_name(
        render_numeric_facts(evidence, policy)
    )

    duration = facts["duration_mae_ms"]

    assert duration.value is None

    assert duration.unit == "ms"

    assert duration.denominator == 0

    assert duration.unavailable_reason == (
        "PRESS_RELEASE_NOT_DEFINED"
    )


def test_zero_is_not_unavailable(
    practice_case,
    policy,
):

    evidence, _ = prepare_evidence(practice_case)

    facts = facts_by_name(
        render_numeric_facts(evidence, policy)
    )

    timing = facts["timing_mae_ms"]

    assert timing.value == 0.0

    assert timing.unavailable_reason is None


def test_empty_evidence_produces_no_numeric_facts(
    practice_case,
    policy,
):

    _, store, _, request = practice_case()

    evidence = assemble_report_evidence(
        request,
        make_bundle(request, []),
        store,
    )

    result = render_numeric_facts(
        evidence,
        policy,
    )

    assert result.practice_facts == ()

    assert result.comparison_facts == ()

    assert result.evidence_refs == ()

    assert (
        "NO_NUMERIC_PRACTICE_FACTS"
        in result.caveats
    )

    assert (
        "NO_NUMERIC_COMPARISON_FACTS"
        in result.caveats
    )


def test_unavailable_value_caveat(
    practice_case,
    policy,
):

    evidence, _ = prepare_evidence(practice_case)

    result = render_numeric_facts(
        evidence,
        policy,
    )

    assert (
        "NUMERIC_FACTS_CONTAIN_UNAVAILABLE_VALUES"
        in result.caveats
    )


# --------------------------------------------------
# 5. Evidence identity and provenance
# --------------------------------------------------


def test_numeric_fact_evidence_references(
    practice_case,
    policy,
):

    evidence, snapshot = prepare_evidence(
        practice_case
    )

    result = render_numeric_facts(
        evidence,
        policy,
    )

    for fact in result.practice_facts:

        assert fact.snapshot_ref == snapshot.snapshot_id

        assert fact.evidence_refs == (
            snapshot.snapshot_id,
        )

        assert fact.attempt_id == snapshot.attempt_id

        assert fact.session_id == snapshot.session_id

    assert result.evidence_refs == (
        snapshot.snapshot_id,
    )


def test_fact_ids_are_unique(
    practice_case,
    policy,
):

    evidence, _ = prepare_evidence(practice_case)

    result = render_numeric_facts(
        evidence,
        policy,
    )

    ids = [
        fact.fact_id
        for fact in result.practice_facts
    ]

    assert len(ids) == len(set(ids))


def test_synthetic_provenance_preserved(
    practice_case,
    policy,
):

    evidence, snapshot = prepare_evidence(
        practice_case
    )

    result = render_numeric_facts(
        evidence,
        policy,
    )

    for fact in result.practice_facts:

        assert fact.evidence_type == (
            "synthetic_contract_fixture"
        )

        assert fact.input_source == snapshot.input_source

    assert "SYNTHETIC_REPORT_ONLY" in result.caveats


def test_original_caveats_preserved(
    practice_case,
    policy,
):

    evidence, _ = prepare_evidence(
        practice_case,
        "mixed",
    )

    result = render_numeric_facts(
        evidence,
        policy,
    )

    assert set(evidence.caveats).issubset(
        result.caveats
    )


def test_unauthorized_snapshot_rejected(
    practice_case,
    policy,
):

    evidence, _ = prepare_evidence(practice_case)

    invalid = rebuild(
        evidence,
        resolved_references=(),
    )

    with pytest.raises(
        ValueError,
        match="UNAUTHORIZED_NUMERIC_SNAPSHOT",
    ):

        render_numeric_facts(
            invalid,
            policy,
        )


def test_snapshot_session_mismatch(
    practice_case,
    policy,
):

    evidence, _ = prepare_evidence(practice_case)

    invalid = rebuild(
        evidence,
        session_id="different-session",
    )

    with pytest.raises(
        ValueError,
        match="NUMERIC_SNAPSHOT_SESSION_MISMATCH",
    ):

        render_numeric_facts(
            invalid,
            policy,
        )


def test_snapshot_attempt_mismatch(
    practice_case,
    policy,
):

    evidence, _ = prepare_evidence(practice_case)

    invalid = rebuild(
        evidence,
        attempt_ids=("different-attempt",),
    )

    with pytest.raises(
        ValueError,
        match="NUMERIC_SNAPSHOT_SCOPE_MISMATCH",
    ):

        render_numeric_facts(
            invalid,
            policy,
        )


# --------------------------------------------------
# 6. Comparison numeric facts
# --------------------------------------------------


def test_extract_comparison_facts(
    comparison_case,
    policy,
):

    evidence, _, _, original = (
        prepare_comparison_evidence(
            comparison_case
        )
    )

    result = render_numeric_facts(
        evidence,
        policy,
    )

    comparison = original.intervention_comparison

    assert comparison is not None

    assert len(result.comparison_facts) == 2

    assert {
        fact.metric_name
        for fact in result.comparison_facts
    } == {
        "matched_note_ratio",
        "timing_mae_ms",
    }


def test_comparison_values_preserved(
    comparison_case,
    policy,
):

    evidence, _, _, original = (
        prepare_comparison_evidence(
            comparison_case
        )
    )

    result = render_numeric_facts(
        evidence,
        policy,
    )

    original_deltas = {
        item.metric_name: item
        for item in (
            original.intervention_comparison.metric_deltas
        )
    }

    for fact in result.comparison_facts:

        delta = original_deltas[fact.metric_name]

        assert fact.before_value == delta.before_value

        assert fact.after_value == delta.after_value

        assert fact.delta == delta.delta

        assert fact.improvement == delta.improvement

        assert fact.unit == delta.unit

        assert (
            fact.before_sample_count
            == delta.before_sample_count
        )

        assert (
            fact.after_sample_count
            == delta.after_sample_count
        )

        assert (
            fact.excluded_count
            == delta.excluded_count
        )

        assert (
            fact.formula_version
            == delta.formula_version
        )

        assert (
            fact.improvement_direction
            == delta.improvement_direction
        )


def test_comparison_conditions_preserved(
    comparison_case,
    policy,
):

    evidence, _, _, original = (
        prepare_comparison_evidence(
            comparison_case
        )
    )

    result = render_numeric_facts(
        evidence,
        policy,
    )

    for fact in result.comparison_facts:

        assert fact.comparison_scope == (
            original.comparability_report.comparison_scope
        )

        assert (
            fact.ability_improvement_confirmed
            is False
        )

        assert (
            fact.causal_effect_confirmed
            is False
        )


def test_comparison_evidence_refs(
    comparison_case,
    policy,
):

    evidence, before, after, original = (
        prepare_comparison_evidence(
            comparison_case
        )
    )

    result = render_numeric_facts(
        evidence,
        policy,
    )

    expected = {
        before.snapshot_id,
        after.snapshot_id,
        original.comparison_id,
    }

    for fact in result.comparison_facts:

        assert set(fact.evidence_refs) == expected

        assert fact.before_snapshot_ref == (
            before.snapshot_id
        )

        assert fact.after_snapshot_ref == (
            after.snapshot_id
        )

        assert fact.before_attempt_id == (
            before.attempt_id
        )

        assert fact.after_attempt_id == (
            after.attempt_id
        )

    assert set(result.evidence_refs) == expected


def test_comparison_provenance_preserved(
    comparison_case,
    policy,
):

    evidence, before, after, _ = (
        prepare_comparison_evidence(
            comparison_case
        )
    )

    result = render_numeric_facts(
        evidence,
        policy,
    )

    for fact in result.comparison_facts:

        assert fact.before_evidence_type == (
            before.evidence_type
        )

        assert fact.after_evidence_type == (
            after.evidence_type
        )

        assert fact.input_source == before.input_source

        assert fact.input_source == after.input_source


@pytest.mark.parametrize(
    "include_s16, include_s17",
    [
        (True, False),
        (False, True),
        (False, False),
    ],
)
def test_comparison_requires_both_authorized_refs(
    comparison_case,
    policy,
    include_s16,
    include_s17,
):

    evidence, _, _, _ = (
        prepare_comparison_evidence(
            comparison_case,
            include_s16=include_s16,
            include_s17=include_s17,
        )
    )

    result = render_numeric_facts(
        evidence,
        policy,
    )

    assert result.comparison_facts == ()

    assert len(result.practice_facts) == 22

    assert (
        "NO_NUMERIC_COMPARISON_FACTS"
        in result.caveats
    )


def test_multiple_snapshots_are_not_aggregated(
    comparison_case,
    policy,
):

    evidence, before, after, _ = (
        prepare_comparison_evidence(
            comparison_case
        )
    )

    result = render_numeric_facts(
        evidence,
        policy,
    )

    assert len(result.practice_facts) == 22

    for snapshot in (before, after):

        selected = [
            fact
            for fact in result.practice_facts
            if fact.snapshot_ref == snapshot.snapshot_id
        ]

        assert len(selected) == 11

        assert all(
            fact.attempt_id == snapshot.attempt_id
            for fact in selected
        )


# --------------------------------------------------
# 7. Report policy
# --------------------------------------------------


def test_changes_section_disabled(
    comparison_case,
    policy,
):

    evidence, _, _, _ = (
        prepare_comparison_evidence(
            comparison_case
        )
    )

    restricted_policy = rebuild(
        policy,
        included_sections=(
            "summary",
            "observations",
            "uncertainties",
        ),
    )

    result = render_numeric_facts(
        evidence,
        restricted_policy,
    )

    assert len(result.practice_facts) == 22

    assert result.comparison_facts == ()


# --------------------------------------------------
# 8. Numeric fact contract validation
# --------------------------------------------------


def test_numeric_fact_requires_evidence(
    practice_case,
    policy,
):

    evidence, _ = prepare_evidence(practice_case)

    result = render_numeric_facts(
        evidence,
        policy,
    )

    fact = result.practice_facts[0]

    with pytest.raises(
        ValidationError,
        match="NUMERIC_FACT_EVIDENCE_MISSING",
    ):

        rebuild(
            fact,
            evidence_refs=(),
        )


def test_unavailable_fact_requires_reason(
    practice_case,
    policy,
):

    evidence, _ = prepare_evidence(practice_case)

    facts = facts_by_name(
        render_numeric_facts(evidence, policy)
    )

    duration = facts["duration_mae_ms"]

    with pytest.raises(
        ValidationError,
        match="NUMERIC_FACT_UNAVAILABLE_REASON_MISSING",
    ):

        rebuild(
            duration,
            unavailable_reason=None,
        )


def test_available_fact_cannot_have_unavailable_reason(
    practice_case,
    policy,
):

    evidence, _ = prepare_evidence(practice_case)

    facts = facts_by_name(
        render_numeric_facts(evidence, policy)
    )

    ratio = facts["matched_note_ratio"]

    with pytest.raises(
        ValidationError,
        match="NUMERIC_FACT_UNAVAILABLE_REASON_CONFLICT",
    ):

        rebuild(
            ratio,
            unavailable_reason="NO_EVALUABLE_NOTES",
        )


# --------------------------------------------------
# 9. Immutability and repeatability
# --------------------------------------------------


def test_numeric_fact_is_immutable(
    practice_case,
    policy,
):

    evidence, _ = prepare_evidence(practice_case)

    result = render_numeric_facts(
        evidence,
        policy,
    )

    with pytest.raises(ValidationError):

        result.practice_facts[0].value = 999.0


def test_numeric_facts_json_roundtrip(
    practice_case,
    policy,
):

    evidence, _ = prepare_evidence(
        practice_case,
        "mixed",
    )

    result = render_numeric_facts(
        evidence,
        policy,
    )

    restored = NumericReportFacts.model_validate_json(
        result.model_dump_json()
    )

    assert restored == result


def test_numeric_fact_extraction_is_deterministic(
    practice_case,
    policy,
):

    evidence, _ = prepare_evidence(practice_case)

    first = render_numeric_facts(
        evidence,
        policy,
    )

    second = render_numeric_facts(
        evidence,
        policy,
    )

    assert first == second


def test_original_evidence_is_not_modified(
    practice_case,
    policy,
):

    evidence, _ = prepare_evidence(
        practice_case,
        "mixed",
    )

    original = evidence.model_dump_json()

    render_numeric_facts(
        evidence,
        policy,
    )

    assert evidence.model_dump_json() == original
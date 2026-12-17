
import pytest

from pydantic import ValidationError

from pthoven_analysis.intervention import (
    InterventionComparison,
    InterventionContext,
    InterventionRequest,
    compute_supported_deltas,
    separate_condition_from_ability,
    evaluate_intervention,
)

from test_alignment import (
    exercise,
    context,
)

from test_s07 import request_factory

from test_common_metrics import (
    attempt_factory,
    comparison_policy,
)

from test_s16 import run_comparison

from test_intervention import evaluation_fixture


def make_request(fixture):

    before, after, report, intervention, review = (
        fixture
    )

    return InterventionRequest(

        comparison_id="comparison-001",

        comparability_report=report,

        before_snapshot=before,

        after_snapshot=after,

        intervention=intervention,

        review=review,
    )


def run_evaluation(request):

    return evaluate_intervention(

        request,

        InterventionContext(

            session_id=(
                request.before_snapshot.session_id
            )
        ),
    )


def test_s17_success(evaluation_fixture):

    request = make_request(
        evaluation_fixture()
    )

    result = run_evaluation(request)

    assert result.status == "success", (
        result.model_dump()
    )

    assert result.outcome == "comparison_ready"

    assert result.data.summary_code == "criteria_met"

    assert result.data.application_confirmed is True

    assert result.data.observed_trend == "improved"

    assert len(result.data.metric_deltas) == 2

    assert len(result.data.criterion_results) == 2


def test_criteria_not_met(evaluation_fixture):

    request = make_request(
        evaluation_fixture(
            after_error=60.0,
        )
    )

    result = run_evaluation(request)

    assert result.status == "success"

    assert result.outcome == "comparison_ready"

    assert result.data.summary_code == "criteria_not_met"

    assert result.data.observed_trend == "improved"

    assert (

        result.data.next_review_signal.signal_code

        == "review_unmet_criteria"
    )


def test_mixed_observed_trend(evaluation_fixture):

    request = make_request(
        evaluation_fixture(

            before_error=30.0,

            after_error=80.0,
        )
    )

    result = run_evaluation(request)

    assert result.status == "success"

    assert result.data.observed_trend == "mixed"

    assert (

        "METRIC_TRADEOFF_PRESENT"

        in result.data.limitations
    )


def test_worsened_observed_trend(evaluation_fixture):

    request = make_request(
        evaluation_fixture(

            before_missed=(),

            after_missed=(0,),

            before_error=30.0,

            after_error=80.0,
        )
    )

    result = run_evaluation(request)

    assert result.status == "success"

    assert result.data.observed_trend == "worsened"

    assert result.data.summary_code == "criteria_not_met"


def test_unchanged_observed_trend(evaluation_fixture):

    request = make_request(
        evaluation_fixture(

            before_missed=(),

            after_missed=(),

            before_error=30.0,

            after_error=30.0,
        )
    )

    result = run_evaluation(request)

    assert result.status == "success"

    assert result.data.observed_trend == "unchanged"


def test_no_ability_or_causal_claim(evaluation_fixture):

    request = make_request(
        evaluation_fixture()
    )

    result = run_evaluation(request)

    assert result.status == "success"

    interpretation = result.data.interpretation

    assert (
        interpretation.ability_improvement_confirmed
        is False
    )

    assert (
        interpretation.causal_effect_confirmed
        is False
    )

    assert (

        "OBSERVED_CHANGE_NOT_CAUSAL_EFFECT"

        in result.data.limitations
    )


def test_changed_conditions_interpretation(
    attempt_factory,
    comparison_policy,
):

    before = attempt_factory(

        1,

        bpm=80.0,

        missed=(0,),

        error_ms=80.0,
    )

    after = attempt_factory(

        2,

        bpm=60.0,

        error_ms=30.0,
    )

    result = run_comparison(

        before,

        after,

        comparison_policy,
    )

    assert result.status == "success"

    report = result.data

    deltas = compute_supported_deltas(
        report
    )

    interpretation = (
        separate_condition_from_ability(

            report,

            deltas,
        )
    )

    assert (

        interpretation.interpretation_scope

        == "changed_condition_observation"
    )

    assert (

        interpretation.original_condition_check_needed

        is True
    )

    assert (

        interpretation.ability_improvement_confirmed

        is False
    )

    assert (

        "ORIGINAL_CONDITION_CHECK_REQUIRED"

        in interpretation.limitations
    )


def test_insufficient_comparison(evaluation_fixture):

    request = make_request(
        evaluation_fixture(

            before_unknown=(0, 1),

            after_unknown=(2, 3),
        )
    )

    result = run_evaluation(request)

    assert result.status == "success"

    assert result.outcome == "insufficient_comparison"

    assert (

        result.data.summary_code

        == "insufficient_comparison"
    )

    assert result.data.metric_deltas == ()

    assert result.data.observed_trend == "unavailable"

    assert (

        result.data.next_review_signal.signal_code

        == "collect_more_evidence"
    )


def test_unconfirmed_application(evaluation_fixture):

    request = make_request(
        evaluation_fixture()
    )

    intervention = request.intervention.model_copy(

        update={

            "lifecycle": "reconciliation_required"
        }
    )

    request = request.model_copy(

        update={

            "intervention": intervention
        }
    )

    result = run_evaluation(request)

    assert result.status == "success"

    assert result.outcome == "criterion_unavailable"

    assert (

        result.data.summary_code

        == "application_unconfirmed"
    )

    assert result.data.application_confirmed is False

    assert (

        result.data.next_review_signal.signal_code

        == "verify_application"
    )

    # Observed changes may still be preserved.

    assert len(result.data.metric_deltas) == 2

    assert (

        "INTERVENTION_ATTRIBUTION_UNAVAILABLE"

        in result.data.limitations
    )


def test_missing_predeclared_review(evaluation_fixture):

    request = make_request(
        evaluation_fixture()
    )

    request = request.model_copy(

        update={

            "review": None
        }
    )

    result = run_evaluation(request)

    assert result.status == "success"

    assert result.outcome == "criterion_unavailable"

    assert (

        result.data.summary_code

        == "criterion_unavailable"
    )

    assert result.data.criterion_results == ()

    assert (

        result.data.next_review_signal.signal_code

        == "review_criteria_availability"
    )


def test_review_signal_cannot_apply_action(
    evaluation_fixture,
):

    request = make_request(
        evaluation_fixture()
    )

    result = run_evaluation(request)

    signal = result.data.next_review_signal

    assert signal.requires_agent_review is True

    assert signal.automatic_action_allowed is False

    assert (

        signal.latest_snapshot_ref

        == request.after_snapshot.snapshot_id
    )


def test_wrong_session_is_error(evaluation_fixture):

    request = make_request(
        evaluation_fixture()
    )

    result = evaluate_intervention(

        request,

        InterventionContext(

            session_id="wrong-session"
        ),
    )

    assert result.status == "error"

    assert result.data is None

    assert result.outcome is None

    assert (

        result.diagnostics[

            "validate_intervention_request"

        ].error_code

        == "SESSION_MISMATCH"
    )


def test_wrong_snapshot_reference(evaluation_fixture):

    request = make_request(
        evaluation_fixture()
    )

    request = request.model_copy(

        update={

            "after_snapshot": request.before_snapshot
        }
    )

    result = run_evaluation(request)

    assert result.status == "error"

    assert result.data is None

    assert (

        result.diagnostics[

            "validate_intervention_request"

        ].error_code

        == "REPORT_SNAPSHOT_MISMATCH"
    )


def test_final_comparison_json_roundtrip(
    evaluation_fixture,
):

    request = make_request(
        evaluation_fixture()
    )

    result = run_evaluation(request)

    assert result.status == "success"

    restored = (
        InterventionComparison.model_validate_json(

            result.data.model_dump_json()
        )
    )

    assert restored == result.data

    required_fields = {

        "metric_deltas",

        "criterion_results",

        "comparison_scope",

        "limitations",

        "next_review_signal",

        "evidence_refs",
    }

    assert required_fields.issubset(

        restored.model_dump()
    )


def test_final_comparison_frozen(evaluation_fixture):

    request = make_request(
        evaluation_fixture()
    )

    result = run_evaluation(request)

    with pytest.raises(ValidationError):

        result.data.summary_code = (
            "criteria_not_met"
        )

    with pytest.raises(ValidationError):

        result.data.next_review_signal.signal_code = (
            "verify_application"
        )


def test_s17_diagnostics(evaluation_fixture):

    request = make_request(
        evaluation_fixture()
    )

    result = run_evaluation(request)

    expected = {

        "compute_supported_deltas",

        "check_predeclared_criteria",

        "separate_condition_from_ability",

        "emit_review_signal",
    }

    assert set(result.diagnostics) == expected

    assert all(

        item.status == "success"

        for item in result.diagnostics.values()
    )


def test_evidence_preserved(evaluation_fixture):

    request = make_request(
        evaluation_fixture()
    )

    result = run_evaluation(request)

    refs = result.data.evidence_refs

    assert request.before_snapshot.snapshot_id in refs

    assert request.after_snapshot.snapshot_id in refs

    assert request.intervention.intervention_id in refs

    assert request.review.declaration_ref in refs

    assert request.before_snapshot.alignment_ref in refs

    assert request.after_snapshot.alignment_ref in refs


def test_deterministic_s17(evaluation_fixture):

    request = make_request(
        evaluation_fixture()
    )

    first = run_evaluation(request)

    second = run_evaluation(request)

    assert first == second


def test_original_request_not_modified(
    evaluation_fixture,
):

    request = make_request(
        evaluation_fixture()
    )

    original = request.model_dump_json()

    run_evaluation(request)

    assert request.model_dump_json() == original

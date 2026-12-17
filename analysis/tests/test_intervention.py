
import pytest

from pydantic import ValidationError

from pthoven_analysis.intervention import (
    MetricDeltaReport,
    ReviewCriterion,
    PredeclaredReview,
    InterventionEvidence,
    compute_supported_deltas,
    check_predeclared_criteria,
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


@pytest.fixture
def evaluation_fixture(
    attempt_factory,
    comparison_policy,
):

    def create(

        before_missed=(0,),

        after_missed=(),

        before_error=80.0,

        after_error=30.0,

        before_unknown=(),

        after_unknown=(),
    ):

        before = attempt_factory(

            1,

            missed=before_missed,

            unknown=before_unknown,

            error_ms=before_error,
        )

        after = attempt_factory(

            2,

            missed=after_missed,

            unknown=after_unknown,

            error_ms=after_error,
        )

        # Synthetic intervention linkage only.
        # This does not represent a real S-15 ACK.

        after_snapshot = after.snapshot.model_copy(

            update={

                "intervention_refs": (
                    "intervention-001",
                ),

                "evidence_refs": tuple(
                    sorted({

                        *after.snapshot.evidence_refs,

                        "intervention-001",
                    })
                ),
            }
        )

        after = after.model_copy(

            update={
                "snapshot": after_snapshot
            }
        )

        result = run_comparison(

            before,

            after,

            comparison_policy,
        )

        assert result.status == "success", (
            result.model_dump()
        )

        report = result.data

        intervention = InterventionEvidence(

            intervention_id="intervention-001",

            command_ref="test-command-001",

            session_id=before.snapshot.session_id,

            baseline_snapshot_ref=(
                before.snapshot.snapshot_id
            ),

            lifecycle="applied",

            effective_attempt_ref=(
                after.snapshot.attempt_id
            ),

            actual_config=(
                after.snapshot.actual_config
            ),

            actual_config_ref=(
                after.snapshot.actual_config_ref
            ),

            applied_at_ms=(
                before.snapshot.end_ms + 100.0
            ),

            applied_clock_id=(
                after.snapshot.clock_id
            ),

            review_declaration_ref=(
                "test-declaration-001"
            ),

            reconciliation_reason=None,

            evidence_refs=(

                "test-command-001",

                "test-ack-001",

                "test-declaration-001",
            ),
        )

        review = PredeclaredReview(

            review_id="review-001",

            intervention_id=(
                intervention.intervention_id
            ),

            baseline_snapshot_ref=(
                before.snapshot.snapshot_id
            ),

            declared_state_version=(
                before.snapshot.state_version
            ),

            declaration_ref=(
                "test-declaration-001"
            ),

            criteria=(

                ReviewCriterion(

                    criterion_id="criterion-ratio",

                    metric_name="matched_note_ratio",

                    operator="min_improvement",

                    threshold=0.1,

                    required=True,
                ),

                ReviewCriterion(

                    criterion_id="criterion-timing",

                    metric_name="timing_mae_ms",

                    operator="min_improvement",

                    threshold=30.0,

                    required=True,
                ),
            ),
        )

        return (

            before.snapshot,

            after.snapshot,

            report,

            intervention,

            review,
        )

    return create


def evaluate(
    fixture,
    *,
    review_override="default",
    intervention_override=None,
):

    before, after, report, intervention, review = (
        fixture
    )

    if review_override != "default":

        review = review_override

    if intervention_override is not None:

        intervention = intervention_override

    deltas = compute_supported_deltas(
        report
    )

    return check_predeclared_criteria(

        deltas,

        review,

        intervention,

        before,

        after,
    )


def test_ratio_delta(evaluation_fixture):

    _, _, report, _, _ = evaluation_fixture()

    result = compute_supported_deltas(report)

    delta = result.metric_deltas[0]

    assert delta.metric_name == "matched_note_ratio"

    assert delta.before_value == 0.75

    assert delta.after_value == 1.0

    assert delta.delta == 0.25

    assert delta.improvement == 0.25

    assert delta.unit == "ratio"

    assert delta.improvement_direction == "improved"


def test_timing_delta(evaluation_fixture):

    _, _, report, _, _ = evaluation_fixture()

    result = compute_supported_deltas(report)

    delta = result.metric_deltas[1]

    assert delta.metric_name == "timing_mae_ms"

    assert delta.before_value == 80.0

    assert delta.after_value == 30.0

    assert delta.delta == -50.0

    assert delta.improvement == 50.0

    assert delta.direction == "decreased"

    assert delta.improvement_direction == "improved"

    assert delta.unit == "ms"


def test_worsening_direction(evaluation_fixture):

    _, _, report, _, _ = evaluation_fixture(

        before_missed=(),

        after_missed=(0,),

        before_error=30.0,

        after_error=80.0,
    )

    result = compute_supported_deltas(report)

    assert result.metric_deltas[0].improvement == -0.25

    assert result.metric_deltas[1].improvement == -50.0

    assert all(

        item.improvement_direction == "worsened"

        for item in result.metric_deltas
    )


def test_unchanged_direction(evaluation_fixture):

    _, _, report, _, _ = evaluation_fixture(

        before_missed=(),

        after_missed=(),

        before_error=30.0,

        after_error=30.0,
    )

    result = compute_supported_deltas(report)

    assert all(

        item.delta == 0.0

        and item.improvement_direction == "unchanged"

        for item in result.metric_deltas
    )


def test_excluded_timing_has_no_delta(
    evaluation_fixture,
):

    _, _, report, _, _ = evaluation_fixture(

        before_missed=(0, 1, 2),
    )

    result = compute_supported_deltas(report)

    assert len(result.metric_deltas) == 1

    assert (

        result.metric_deltas[0].metric_name

        == "matched_note_ratio"
    )

    assert "timing_mae_ms" in result.excluded_axes


def test_not_comparable_has_no_deltas(
    evaluation_fixture,
):

    _, _, report, _, _ = evaluation_fixture(

        before_unknown=(0, 1),

        after_unknown=(2, 3),
    )

    result = compute_supported_deltas(report)

    assert result.comparison_scope == "not_comparable"

    assert result.metric_deltas == ()


def test_all_required_criteria_met(
    evaluation_fixture,
):

    result = evaluate(
        evaluation_fixture()
    )

    assert result.application_confirmed is True

    assert result.evaluation_status == "met"

    assert all(

        item.status == "met"

        for item in result.criterion_results
    )


def test_required_criterion_not_met(
    evaluation_fixture,
):

    result = evaluate(
        evaluation_fixture(
            after_error=60.0,
        )
    )

    assert result.evaluation_status == "not_met"

    assert result.criterion_results[0].status == "met"

    assert result.criterion_results[1].status == "not_met"


def test_unavailable_timing_criterion(
    evaluation_fixture,
):

    result = evaluate(
        evaluation_fixture(
            before_missed=(0, 1, 2),
        )
    )

    assert result.evaluation_status == "unavailable"

    timing = result.criterion_results[1]

    assert timing.status == "unavailable"

    assert timing.observed_value is None

    assert (

        "CRITERION_METRIC_UNAVAILABLE"

        in timing.reason_codes
    )


def test_missing_review(evaluation_fixture):

    result = evaluate(

        evaluation_fixture(),

        review_override=None,
    )

    assert result.evaluation_status == "unavailable"

    assert result.criterion_results == ()

    assert (

        "PREDECLARED_REVIEW_MISSING"

        in result.reason_codes
    )


def test_unconfirmed_application(
    evaluation_fixture,
):

    fixture = evaluation_fixture()

    intervention = fixture[3].model_copy(

        update={
            "lifecycle": "reconciliation_required"
        }
    )

    result = evaluate(

        fixture,

        intervention_override=intervention,
    )

    assert result.application_confirmed is False

    assert result.evaluation_status == "unavailable"

    assert (

        "INTERVENTION_APPLICATION_NOT_CONFIRMED"

        in result.reason_codes
    )


def test_wrong_effective_attempt(
    evaluation_fixture,
):

    fixture = evaluation_fixture()

    intervention = fixture[3].model_copy(

        update={
            "effective_attempt_ref": "wrong-attempt"
        }
    )

    result = evaluate(

        fixture,

        intervention_override=intervention,
    )

    assert result.application_confirmed is False

    assert result.evaluation_status == "unavailable"

    assert (

        "EFFECTIVE_ATTEMPT_MISMATCH"

        in result.reason_codes
    )


def test_late_review_rejected(
    evaluation_fixture,
):

    fixture = evaluation_fixture()

    review = fixture[4].model_copy(

        update={

            "declared_state_version": (
                fixture[1].state_version
            )
        }
    )

    result = evaluate(

        fixture,

        review_override=review,
    )

    assert result.evaluation_status == "unavailable"

    assert (

        "REVIEW_NOT_DECLARED_AT_BASELINE"

        in result.reason_codes
    )


def test_review_declaration_mismatch(
    evaluation_fixture,
):

    fixture = evaluation_fixture()

    review = fixture[4].model_copy(

        update={
            "declaration_ref": "different-declaration"
        }
    )

    result = evaluate(

        fixture,

        review_override=review,
    )

    assert result.evaluation_status == "unavailable"

    assert (

        "REVIEW_DECLARATION_NOT_CONFIRMED"

        in result.reason_codes
    )


@pytest.mark.parametrize(

    "metric_name,operator,threshold",

    [

        (
            "matched_note_ratio",
            "after_at_least",
            0.9,
        ),

        (
            "timing_mae_ms",
            "after_at_most",
            40.0,
        ),

        (
            "matched_note_ratio",
            "max_degradation",
            0.0,
        ),
    ],
)
def test_other_criterion_operators(

    evaluation_fixture,

    metric_name,

    operator,

    threshold,
):

    fixture = evaluation_fixture()

    review = fixture[4].model_copy(

        update={

            "criteria": (

                ReviewCriterion(

                    criterion_id="custom-criterion",

                    metric_name=metric_name,

                    operator=operator,

                    threshold=threshold,

                    required=True,
                ),
            ),
        }
    )

    result = evaluate(

        fixture,

        review_override=review,
    )

    assert result.evaluation_status == "met"


def test_optional_criterion_does_not_block(
    evaluation_fixture,
):

    fixture = evaluation_fixture()

    review = fixture[4].model_copy(

        update={

            "criteria": (

                *fixture[4].criteria,

                ReviewCriterion(

                    criterion_id="optional-timing",

                    metric_name="timing_mae_ms",

                    operator="min_improvement",

                    threshold=100.0,

                    required=False,
                ),
            ),
        }
    )

    result = evaluate(

        fixture,

        review_override=review,
    )

    assert result.evaluation_status == "met"

    assert (

        result.criterion_results[-1].status

        == "not_met"
    )


def test_delta_report_json_roundtrip(
    evaluation_fixture,
):

    _, _, report, _, _ = evaluation_fixture()

    result = compute_supported_deltas(report)

    restored = MetricDeltaReport.model_validate_json(

        result.model_dump_json()
    )

    assert result == restored


def test_delta_report_frozen(
    evaluation_fixture,
):

    _, _, report, _, _ = evaluation_fixture()

    result = compute_supported_deltas(report)

    with pytest.raises(ValidationError):

        result.metric_deltas[0].delta = 999.0


def test_evidence_preserved(
    evaluation_fixture,
):

    fixture = evaluation_fixture()

    result = evaluate(fixture)

    assert (

        "intervention-001"

        in result.evidence_refs
    )

    assert (

        "test-declaration-001"

        in result.evidence_refs
    )

    assert (

        fixture[0].snapshot_id

        in result.evidence_refs
    )

    assert (

        fixture[1].snapshot_id

        in result.evidence_refs
    )


def test_deterministic_evaluation(
    evaluation_fixture,
):

    fixture = evaluation_fixture()

    first = evaluate(fixture)

    second = evaluate(fixture)

    assert first == second


def test_original_report_not_modified(
    evaluation_fixture,
):

    fixture = evaluation_fixture()

    report = fixture[2]

    original = report.model_dump_json()

    evaluate(fixture)

    assert report.model_dump_json() == original

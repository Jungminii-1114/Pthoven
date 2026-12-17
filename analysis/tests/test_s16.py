
import json

import pytest

from pydantic import ValidationError

from pthoven_analysis.comparison import (
    ComparabilityReport,
    ComparisonContext,
    ComparisonRequest,
    compare_attempt_conditions,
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


def make_request(
    before,
    after,
    policy,
):

    return ComparisonRequest(

        before_snapshot=before.snapshot,
        after_snapshot=after.snapshot,

        before_alignment=before.alignment,
        after_alignment=after.alignment,

        policy=policy,
    )


def run_comparison(
    before,
    after,
    policy,
):

    request = make_request(
        before,
        after,
        policy,
    )

    context = ComparisonContext(
        session_id=before.snapshot.session_id
    )

    return compare_attempt_conditions(
        request,
        context,
    )


def test_same_conditions(
    attempt_factory,
    comparison_policy,
):

    before = attempt_factory(1)
    after = attempt_factory(2)

    result = run_comparison(
        before,
        after,
        comparison_policy,
    )

    assert result.status == "success"

    assert result.outcome == "same_conditions"

    assert result.data.comparison_scope == (
        "same_conditions"
    )

    assert result.data.comparable_axes == (
        "matched_note_ratio",
        "timing_mae_ms",
    )


def test_tempo_changed_conditions(
    attempt_factory,
    comparison_policy,
):

    before = attempt_factory(
        1,
        bpm=60.0,
    )

    after = attempt_factory(
        2,
        bpm=80.0,
    )

    result = run_comparison(
        before,
        after,
        comparison_policy,
    )

    assert result.status == "success"

    assert result.outcome == "changed_conditions"

    assert (
        "NO_EQUAL_DIFFICULTY_ASSUMPTION"
        in result.data.caveats
    )


def test_partial_scope_changed_conditions(
    attempt_factory,
    comparison_policy,
):

    before = attempt_factory(
        1,
        start_index=0,
        end_index=3,
    )

    after = attempt_factory(
        2,
        start_index=2,
        end_index=5,
    )

    result = run_comparison(
        before,
        after,
        comparison_policy,
    )

    assert result.status == "success"

    assert result.outcome == "changed_conditions"

    assert (
        result.data.common_metrics.evaluable_note_indices
        == (2, 3)
    )

    assert (
        "COMMON_RANGE_RECOMPUTATION_REQUIRED"
        in result.data.caveats
    )


def test_no_overlap_not_comparable(
    attempt_factory,
    comparison_policy,
):

    before = attempt_factory(
        1,
        start_index=0,
        end_index=1,
    )

    after = attempt_factory(
        2,
        start_index=4,
        end_index=5,
    )

    result = run_comparison(
        before,
        after,
        comparison_policy,
    )

    assert result.status == "success"

    assert result.outcome == "not_comparable"

    assert result.data.common_metrics is None

    assert result.data.comparable_axes == ()

    assert len(result.data.excluded_axes) == 4

    assert (
        "NO_COMMON_NOTE_RANGE"
        in result.data.caveats
    )

    assert (
        result.diagnostics[
            "recompute_common_metrics"
        ].status == "skipped"
    )


def test_no_common_samples_not_comparable(
    attempt_factory,
    comparison_policy,
):

    before = attempt_factory(
        1,
        unknown=(0, 1),
    )

    after = attempt_factory(
        2,
        unknown=(2, 3),
    )

    result = run_comparison(
        before,
        after,
        comparison_policy,
    )

    assert result.status == "success"

    assert result.outcome == "not_comparable"

    assert result.data.common_metrics is not None

    assert (
        result.data.common_metrics.before.matched_note_ratio
        is None
    )

    assert result.data.comparable_axes == ()


def test_only_note_ratio_comparable(
    attempt_factory,
    comparison_policy,
):

    before = attempt_factory(
        1,
        missed=(0, 1, 2),
    )

    after = attempt_factory(2)

    result = run_comparison(
        before,
        after,
        comparison_policy,
    )

    assert result.status == "success"

    assert result.outcome == "same_conditions"

    assert result.data.comparable_axes == (
        "matched_note_ratio",
    )

    assert (
        "timing_mae_ms"
        in result.data.excluded_axes
    )

    axes = {

        axis.metric_name: axis

        for axis in result.data.metric_support.axes
    }

    assert (
        "INSUFFICIENT_TIMING_SAMPLES"
        in axes["timing_mae_ms"].reason_codes
    )


def test_timing_policy_changed(
    attempt_factory,
    comparison_policy,
):

    before = attempt_factory(1)

    after = attempt_factory(
        2,
        timing_policy_version="test-timing.v2",
    )

    result = run_comparison(
        before,
        after,
        comparison_policy,
    )

    assert result.status == "success"

    assert result.outcome == "changed_conditions"

    assert result.data.comparable_axes == (
        "matched_note_ratio",
    )

    assert (
        "TIMING_POLICY_MISMATCH"
        in result.data.caveats
    )


def test_calibration_not_comparable(
    attempt_factory,
    comparison_policy,
):

    before = attempt_factory(1)

    after = attempt_factory(
        2,
        calibration_version=2,
    )

    result = run_comparison(
        before,
        after,
        comparison_policy,
    )

    assert result.status == "success"

    assert result.outcome == "not_comparable"

    assert result.data.comparable_axes == ()

    assert (
        "CALIBRATION_CHANGED"
        in result.data.caveats
    )


def test_wrong_alignment_reference_is_error(
    attempt_factory,
    comparison_policy,
):

    before = attempt_factory(1)
    after = attempt_factory(2)

    request = make_request(
        before,
        after,
        comparison_policy,
    )

    request = request.model_copy(
        update={
            "before_alignment": after.alignment
        }
    )

    result = compare_attempt_conditions(

        request,

        ComparisonContext(
            session_id=before.snapshot.session_id
        ),
    )

    assert result.status == "error"

    assert result.data is None

    assert (
        result.diagnostics[
            "validate_comparison_request"
        ].error_code
        == "ALIGNMENT_REFERENCE_MISMATCH"
    )


def test_wrong_session_is_error(
    attempt_factory,
    comparison_policy,
):

    before = attempt_factory(1)
    after = attempt_factory(2)

    request = make_request(
        before,
        after,
        comparison_policy,
    )

    result = compare_attempt_conditions(

        request,

        ComparisonContext(
            session_id="another-session"
        ),
    )

    assert result.status == "error"

    assert result.data is None

    assert (
        result.diagnostics[
            "validate_comparison_request"
        ].error_code
        == "SESSION_MISMATCH"
    )


def test_same_attempt_is_error(
    attempt_factory,
    comparison_policy,
):

    before = attempt_factory(1)

    result = run_comparison(
        before,
        before,
        comparison_policy,
    )

    assert result.status == "error"

    assert result.data is None


def test_reversed_attempt_order_is_error(
    attempt_factory,
    comparison_policy,
):

    before = attempt_factory(1)
    after = attempt_factory(2)

    result = run_comparison(
        after,
        before,
        comparison_policy,
    )

    assert result.status == "error"

    assert (
        result.diagnostics[
            "validate_comparison_request"
        ].error_code
        == "INVALID_SNAPSHOT_ORDER"
    )


def test_excluded_reasons_preserved(
    attempt_factory,
    comparison_policy,
):

    before = attempt_factory(1)
    after = attempt_factory(2)

    result = run_comparison(
        before,
        after,
        comparison_policy,
    )

    assert result.status == "success"

    report = result.data

    axes = {

        axis.metric_name: axis

        for axis in report.metric_support.axes
    }

    assert (
        "PRESS_RELEASE_NOT_DEFINED"
        in axes["duration_mae_ms"].reason_codes
    )

    assert (
        "EXTRA_EVENT_SCOPE_UNDEFINED"
        in axes["extra_note_count"].reason_codes
    )


def test_report_preserves_evidence_and_policy(
    attempt_factory,
    comparison_policy,
):

    before = attempt_factory(1)
    after = attempt_factory(2)

    result = run_comparison(
        before,
        after,
        comparison_policy,
    )

    report = result.data

    assert report.policy == comparison_policy

    assert (
        before.snapshot.snapshot_id
        in report.evidence_refs
    )

    assert (
        after.snapshot.snapshot_id
        in report.evidence_refs
    )

    assert (
        before.alignment.alignment_id
        in report.evidence_refs
    )

    assert (
        after.alignment.alignment_id
        in report.evidence_refs
    )


def test_report_is_frozen(
    attempt_factory,
    comparison_policy,
):

    before = attempt_factory(1)
    after = attempt_factory(2)

    result = run_comparison(
        before,
        after,
        comparison_policy,
    )

    report = result.data

    with pytest.raises(ValidationError):

        report.comparison_scope = "not_comparable"

    with pytest.raises(ValidationError):

        report.common_metrics.before.matched_note_ratio = 0.0


def test_report_json_roundtrip(
    attempt_factory,
    comparison_policy,
):

    before = attempt_factory(1)
    after = attempt_factory(2)

    result = run_comparison(
        before,
        after,
        comparison_policy,
    )

    serialized = result.data.model_dump_json()

    restored = ComparabilityReport.model_validate_json(
        serialized
    )

    assert restored == result.data

    payload = json.loads(serialized)

    required_fields = {

        "comparison_scope",

        "comparable_axes",

        "condition_differences",

        "excluded_axes",

        "caveats",

        "evidence_refs",
    }

    assert required_fields.issubset(payload)


def test_s16_diagnostics(
    attempt_factory,
    comparison_policy,
):

    before = attempt_factory(1)
    after = attempt_factory(2)

    result = run_comparison(
        before,
        after,
        comparison_policy,
    )

    expected = {

        "match_exercise_scope",

        "compare_actual_conditions",

        "recompute_common_metrics",

        "check_metric_support",

        "classify_comparison_scope",
    }

    assert set(result.diagnostics) == expected

    assert all(

        item.status == "success"

        for item in result.diagnostics.values()
    )


def test_deterministic_s16(
    attempt_factory,
    comparison_policy,
):

    before = attempt_factory(1)
    after = attempt_factory(2)

    first = run_comparison(
        before,
        after,
        comparison_policy,
    )

    second = run_comparison(
        before,
        after,
        comparison_policy,
    )

    assert first == second


def test_original_records_not_modified(
    attempt_factory,
    comparison_policy,
):

    before = attempt_factory(1)
    after = attempt_factory(2)

    original_before = before.model_dump_json()

    original_after = after.model_dump_json()

    run_comparison(
        before,
        after,
        comparison_policy,
    )

    assert before.model_dump_json() == original_before

    assert after.model_dump_json() == original_after

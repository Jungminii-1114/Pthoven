"""Evidence provenance preservation and comparison tests."""

from pathlib import Path

import pytest

from pthoven_analysis.alignment import align_practice_events
from pthoven_analysis.b03 import run_b03

from pthoven_analysis.comparison import (
    ComparisonContext,
    ComparisonPolicy,
    ComparisonRequest,
    compare_actual_conditions,
    compare_attempt_conditions,
    recompute_common_metrics,
)

from pthoven_analysis.contracts import SnapshotRequest

from pthoven_analysis.fixtures import prepare_b03_fixture

from pthoven_analysis.snapshot import build_practice_snapshot

from pthoven_analysis.storage import (
    PracticeRecord,
    PracticeStore,
)


FIXTURE_DIR = Path(__file__).parent / "fixtures" / "b03"

CHART_PATH = FIXTURE_DIR / "pleyel-rondo-m1-4.json"

SYNTHETIC = "synthetic_contract_fixture"


def prepare(name):

    return prepare_b03_fixture(
        FIXTURE_DIR / f"b03-{name}.json",
        CHART_PATH,
    )


def comparison_policy():

    return ComparisonPolicy(
        policy_version="evidence-type-test.v1",
        min_evaluable_notes=2,
        min_timing_samples=2,
        max_excluded_note_ratio=0.5,
        max_timing_excluded_ratio=0.5,
    )


@pytest.fixture
def comparison_pair(tmp_path):

    before = prepare("clean")
    after = prepare("mixed")

    store = PracticeStore(
        tmp_path / "practice_records.jsonl"
    )

    before_result = run_b03(
        before.request,
        before.context,
        store,
    )

    assert before_result.status == "success"
    assert before_result.data is not None

    # Create a controlled same-session synthetic pair.
    # The original JSON fixtures remain unchanged.
    # The two attempts retain distinct browser clocks.

    session_id = before.context.session_id

    after_context = after.context.model_copy(
        deep=True,
        update={"session_id": session_id},
    )

    after_request = after.request.model_copy(
        deep=True
    )

    after_request.state_version = 2

    after_request.previous_snapshot_ref = (
        before_result.data.snapshot.snapshot_id
    )

    alignment_request = after_request.alignment_request

    batch = alignment_request.virtual_inputs

    batch.session_id = session_id

    for event in batch.events:
        event.session_id = session_id

    quality = alignment_request.quality

    quality.session_id = session_id

    if quality.scope.kind == "session":
        quality.scope.target_id = session_id

    for interval in (
        quality.usable_intervals
        + quality.unknown_intervals
    ):

        if interval.scope.kind == "session":
            interval.scope.target_id = session_id

    after_result = run_b03(
        after_request,
        after_context,
        store,
    )

    assert after_result.status == "success"
    assert after_result.data is not None

    return (
        before_result.data,
        after_result.data,
    )


def make_comparison_request(
    pair,
    before_type,
    after_type,
):

    before, after = pair

    before_snapshot = before.snapshot.model_copy(
        update={"evidence_type": before_type}
    )

    after_snapshot = after.snapshot.model_copy(
        update={"evidence_type": after_type}
    )

    before_alignment = before.alignment.model_copy(
        deep=True,
        update={"evidence_type": before_type},
    )

    after_alignment = after.alignment.model_copy(
        deep=True,
        update={"evidence_type": after_type},
    )

    # Type labels are deliberately varied for contract
    # testing. They do not convert synthetic data into
    # real capture evidence.

    return ComparisonRequest(
        before_snapshot=before_snapshot,
        after_snapshot=after_snapshot,
        before_alignment=before_alignment,
        after_alignment=after_alignment,
        policy=comparison_policy(),
    )


# --------------------------------------------------
# 1. Provenance preservation
# --------------------------------------------------


@pytest.mark.parametrize("name", ["clean", "mixed"])
def test_evidence_type_preserved(name, tmp_path):

    prepared = prepare(name)

    assert prepared.context.evidence_type == SYNTHETIC

    path = tmp_path / "practice_records.jsonl"

    result = run_b03(
        prepared.request,
        prepared.context,
        PracticeStore(path),
    )

    assert result.status == "success"
    assert result.data is not None

    alignment = result.data.alignment
    snapshot = result.data.snapshot

    assert alignment.evidence_type == SYNTHETIC
    assert snapshot.evidence_type == SYNTHETIC

    reopened = PracticeStore(path)

    stored_snapshot = reopened.get_snapshot(
        snapshot.snapshot_id,
        session_id=snapshot.session_id,
    )

    stored_alignment = reopened.get_alignment(
        alignment.alignment_id,
        session_id=snapshot.session_id,
    )

    assert stored_snapshot is not None
    assert stored_alignment is not None

    assert stored_snapshot.evidence_type == SYNTHETIC
    assert stored_alignment.evidence_type == SYNTHETIC


def test_unspecified_evidence_is_not_real_capture(
    tmp_path,
):

    prepared = prepare("clean")

    context = prepared.context.model_copy(
        update={"evidence_type": None}
    )

    result = run_b03(
        prepared.request,
        context,
        PracticeStore(
            tmp_path / "practice_records.jsonl"
        ),
    )

    assert result.status == "success"
    assert result.data is not None

    assert result.data.alignment.evidence_type is None
    assert result.data.snapshot.evidence_type is None


# --------------------------------------------------
# 2. Inconsistent provenance rejection
# --------------------------------------------------


def test_s08_rejects_evidence_type_mismatch():

    prepared = prepare("clean")

    result = align_practice_events(
        prepared.request.alignment_request,
        prepared.context,
    )

    assert result.status == "success"
    assert result.data is not None

    invalid_alignment = result.data.model_copy(
        update={"evidence_type": "real_capture"}
    )

    request = SnapshotRequest(
        snapshot_id=prepared.request.snapshot_id,
        state_version=prepared.request.state_version,
        alignment=invalid_alignment,
        quality=prepared.request.alignment_request.quality,
        actual_config=prepared.context.actual_config,
        actual_config_ref=prepared.request.actual_config_ref,
        previous_snapshot_ref=None,
        intervention_refs=[],
    )

    snapshot_result = build_practice_snapshot(
        request,
        prepared.context,
    )

    assert snapshot_result.status == "error"
    assert snapshot_result.data is None


def test_storage_rejects_evidence_type_mismatch(
    tmp_path,
):

    prepared = prepare("clean")

    result = run_b03(
        prepared.request,
        prepared.context,
        PracticeStore(
            tmp_path / "practice_records.jsonl"
        ),
    )

    assert result.status == "success"
    assert result.data is not None

    invalid_alignment = result.data.alignment.model_copy(
        update={"evidence_type": "real_capture"}
    )

    with pytest.raises(ValueError):

        PracticeRecord(
            schema_version="practice-record.v1",
            alignment=invalid_alignment,
            snapshot=result.data.snapshot,
            quality=prepared.request.alignment_request.quality,
        )


def test_s16_rejects_alignment_provenance_mismatch(
    comparison_pair,
):

    request = make_comparison_request(
        comparison_pair,
        SYNTHETIC,
        SYNTHETIC,
    )

    invalid_alignment = request.after_alignment.model_copy(
        update={"evidence_type": "real_capture"}
    )

    request = request.model_copy(
        update={
            "after_alignment": invalid_alignment
        }
    )

    result = compare_attempt_conditions(
        request,
        ComparisonContext(
            session_id=request.before_snapshot.session_id,
        ),
    )

    assert result.status == "error"
    assert result.data is None

    assert (
        result.diagnostics[
            "validate_comparison_request"
        ].error_code
        == "ALIGNMENT_EVIDENCE_TYPE_MISMATCH"
    )


# --------------------------------------------------
# 3. Evidence comparison policy
# --------------------------------------------------


@pytest.mark.parametrize(
    "before_type, after_type, expected_reason",
    [
        (
            "real_capture",
            SYNTHETIC,
            "EVIDENCE_TYPE_MISMATCH",
        ),
        (
            SYNTHETIC,
            "real_capture",
            "EVIDENCE_TYPE_MISMATCH",
        ),
        (
            "real_capture",
            "annotated_capture",
            "EVIDENCE_TYPE_MISMATCH",
        ),
        (
            None,
            "real_capture",
            "EVIDENCE_TYPE_MISMATCH",
        ),
        (
            "real_capture",
            None,
            "EVIDENCE_TYPE_MISMATCH",
        ),
        (
            "replay",
            "replay",
            "REPLAY_PROVENANCE_UNVERIFIED",
        ),
        (
            "real_capture",
            "replay",
            "REPLAY_PROVENANCE_UNVERIFIED",
        ),
    ],
)
def test_incompatible_evidence_types_blocked(
    comparison_pair,
    before_type,
    after_type,
    expected_reason,
):

    request = make_comparison_request(
        comparison_pair,
        before_type,
        after_type,
    )

    result = compare_attempt_conditions(
        request,
        ComparisonContext(
            session_id=request.before_snapshot.session_id,
        ),
    )

    assert result.status == "success"
    assert result.outcome == "not_comparable"
    assert result.data is not None

    report = result.data

    assert report.comparison_scope == "not_comparable"

    assert report.common_metrics is None
    assert report.comparable_axes == ()

    assert expected_reason in (
        report.condition_comparison.blocking_reasons
    )

    assert (
        result.diagnostics[
            "recompute_common_metrics"
        ].status == "skipped"
    )

    for axis in report.metric_support.axes:

        assert axis.comparable is False
        assert axis.before_value is None
        assert axis.after_value is None

        assert expected_reason in axis.reason_codes


@pytest.mark.parametrize(
    "evidence_type, expected_caveat",
    [
        ("real_capture", None),
        ("annotated_capture", None),
        (SYNTHETIC, "SYNTHETIC_COMPARISON_ONLY"),
        (None, "EVIDENCE_TYPE_UNSPECIFIED"),
    ],
)
def test_compatible_evidence_types(
    comparison_pair,
    evidence_type,
    expected_caveat,
):

    request = make_comparison_request(
        comparison_pair,
        evidence_type,
        evidence_type,
    )

    result = compare_attempt_conditions(
        request,
        ComparisonContext(
            session_id=request.before_snapshot.session_id,
        ),
    )

    assert result.status == "success"
    assert result.data is not None

    report = result.data

    assert report.comparison_scope == "same_conditions"

    assert report.common_metrics is not None

    assert report.condition_comparison.blocking_reasons == ()

    assert "matched_note_ratio" in report.comparable_axes

    assert "timing_mae_ms" in report.comparable_axes

    if expected_caveat is not None:
        assert expected_caveat in report.caveats


# --------------------------------------------------
# 4. Direct common-metric computation protection
# --------------------------------------------------


@pytest.mark.parametrize(
    "before_type, after_type, expected_reason",
    [
        (
            "real_capture",
            SYNTHETIC,
            "EVIDENCE_TYPE_MISMATCH",
        ),
        (
            None,
            "real_capture",
            "EVIDENCE_TYPE_MISMATCH",
        ),
        (
            "replay",
            "replay",
            "REPLAY_PROVENANCE_UNVERIFIED",
        ),
    ],
)
def test_direct_recomputation_rejects_provenance(
    comparison_pair,
    before_type,
    after_type,
    expected_reason,
):

    request = make_comparison_request(
        comparison_pair,
        before_type,
        after_type,
    )

    with pytest.raises(
        ValueError,
        match=expected_reason,
    ):

        recompute_common_metrics(
            request.before_snapshot,
            request.after_snapshot,
            request.before_alignment,
            request.after_alignment,
        )


def test_condition_difference_preserves_unknown_value(
    comparison_pair,
):

    request = make_comparison_request(
        comparison_pair,
        None,
        "real_capture",
    )

    conditions = compare_actual_conditions(
        request.before_snapshot,
        request.after_snapshot,
    )

    differences = {
        item.field_name: item
        for item in conditions.differences
    }

    difference = differences["evidence_type"]

    assert difference.before_value is None

    assert difference.after_value == "real_capture"

    assert difference.impact == "comparison_blocker"

    assert (
        difference.reason_code
        == "EVIDENCE_TYPE_MISMATCH"
    )
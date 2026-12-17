"""Integration tests for S-18 grounded report composition."""

import pytest

from pthoven_analysis.report import (
    compose_grounded_report,
)

from pthoven_analysis.report_contracts import (
    ReportCompositionRequest,
    ReportContext,
    ReportDraft,
)

from test_report_evidence import (
    practice_case,
    comparison_case,
    make_reference,
    make_bundle,
    make_comparison_reference,
)

from test_report_numeric_facts import policy


STEPS = (
    "assemble_report_evidence",
    "render_numeric_facts",
    "generate_explanations",
    "separate_facts_and_hypotheses",
)


# --------------------------------------------------
# 1. Shared helpers
# --------------------------------------------------


def make_request(
    request,
    references,
    policy,
):

    return ReportCompositionRequest(
        report_request=request,
        evidence_bundle=make_bundle(
            request,
            references,
        ),
        policy=policy,
    )


def make_context(snapshot):

    return ReportContext(
        session_id=snapshot.session_id,
        command_epoch=snapshot.command_epoch,
    )


def run_practice(
    practice_case,
    policy,
    name="clean",
):

    _, store, snapshot, request = (
        practice_case(name)
    )

    composition = make_request(
        request,
        [make_reference(snapshot)],
        policy,
    )

    result = compose_grounded_report(
        composition,
        make_context(snapshot),
        store,
    )

    return result, snapshot, store, composition


# --------------------------------------------------
# 2. Normal report composition
# --------------------------------------------------


@pytest.mark.parametrize("name", ["clean", "mixed"])
def test_s18_creates_report_draft(
    practice_case,
    policy,
    name,
):

    result, _, _, _ = run_practice(
        practice_case,
        policy,
        name,
    )

    assert result.status == "success"

    assert result.outcome == "draft_ready"

    assert isinstance(
        result.data,
        ReportDraft,
    )


def test_s18_all_diagnostics_success(
    practice_case,
    policy,
):

    result, _, _, _ = run_practice(
        practice_case,
        policy,
    )

    assert set(result.diagnostics) == set(STEPS)

    for step in STEPS:

        assert (
            result.diagnostics[step].status
            == "success"
        )


def test_s18_common_result_contract(
    practice_case,
    policy,
):

    result, _, _, _ = run_practice(
        practice_case,
        policy,
    )

    assert set(result.model_dump()) == {
        "status",
        "data",
        "diagnostics",
        "outcome",
    }


def test_s18_report_identity(
    practice_case,
    policy,
):

    result, snapshot, _, request = run_practice(
        practice_case,
        policy,
    )

    draft = result.data

    assert draft is not None

    assert draft.report_id == (
        request.report_request.report_id
    )

    assert draft.session_id == snapshot.session_id

    assert draft.attempt_ids == (
        snapshot.attempt_id,
    )

    assert (
        draft.policy_version
        == policy.policy_version
    )


def test_s18_preserves_mixed_metrics(
    practice_case,
    policy,
):

    result, _, _, _ = run_practice(
        practice_case,
        policy,
        "mixed",
    )

    claims = {
        claim.metric_name: claim

        for claim in result.data.claims

        if claim.claim_type == "numeric_fact"
    }

    assert claims["matched_note_ratio"].value == (
        pytest.approx(7 / 9)
    )

    assert claims["timing_mae_ms"].value == (
        pytest.approx(345 / 7)
    )

    assert claims["unknown_note_count"].value == 1

    assert claims["duration_mae_ms"].value is None


def test_s18_no_unverified_action(
    practice_case,
    policy,
):

    result, _, _, _ = run_practice(
        practice_case,
        policy,
    )

    assert result.data.actual_actions == ()

    assert result.data.next_practice == ()

    assert any(
        "적용 여부를 독립적으로 확인할 수 없습니다"
        in line

        for line in result.data.uncertainties
    )


def test_s18_synthetic_report_label(
    practice_case,
    policy,
):

    result, _, _, _ = run_practice(
        practice_case,
        policy,
    )

    assert "합성 자료" in result.data.summary

    assert any(
        "실제 연주 성능을 입증하는 자료가 아닙니다"
        in line

        for line in result.data.uncertainties
    )


# --------------------------------------------------
# 3. Limited reports
# --------------------------------------------------


def test_s18_empty_evidence_limited_report(
    practice_case,
    policy,
):

    _, store, snapshot, request = practice_case()

    composition = make_request(
        request,
        [],
        policy,
    )

    result = compose_grounded_report(
        composition,
        make_context(snapshot),
        store,
    )

    assert result.status == "success"

    assert result.outcome == "limited_report"

    assert result.data is not None

    assert result.data.observations == ()

    assert "판단을 보류" in result.data.summary


def test_s18_missing_snapshot_limited_report(
    practice_case,
    policy,
):

    _, store, snapshot, request = practice_case()

    composition = make_request(
        request,
        [
            make_reference(
                snapshot,
                ref="missing-snapshot",
            )
        ],
        policy,
    )

    result = compose_grounded_report(
        composition,
        make_context(snapshot),
        store,
    )

    assert result.status == "success"

    assert result.outcome == "limited_report"

    assert result.data is not None

    assert any(
        "PRACTICE_SNAPSHOT_NOT_FOUND" in line

        for line in result.data.uncertainties
    )


def test_s18_missing_attempt_limited_report(
    practice_case,
    policy,
):

    _, store, snapshot, request = practice_case()

    request = request.model_copy(
        update={
            "attempt_ids": (
                snapshot.attempt_id,
                "missing-attempt",
            ),
        }
    )

    composition = make_request(
        request,
        [make_reference(snapshot)],
        policy,
    )

    result = compose_grounded_report(
        composition,
        make_context(snapshot),
        store,
    )

    assert result.status == "success"

    assert result.outcome == "limited_report"

    assert result.data.observations

    assert any(
        "일부 연습 시도" in line

        for line in result.data.uncertainties
    )


def test_s18_missing_external_evidence(
    practice_case,
    policy,
):

    _, store, snapshot, request = practice_case()

    composition = make_request(
        request,
        [
            make_reference(snapshot),
            make_reference(
                snapshot,
                "application_ack",
                ref="external-ack",
            ),
        ],
        policy,
    )

    result = compose_grounded_report(
        composition,
        make_context(snapshot),
        store,
    )

    assert result.status == "success"

    assert result.outcome == "limited_report"

    assert result.data.observations

    assert result.data.actual_actions == ()


# --------------------------------------------------
# 4. Error handling
# --------------------------------------------------


def test_s18_context_session_mismatch(
    practice_case,
    policy,
):

    _, store, snapshot, request = practice_case()

    composition = make_request(
        request,
        [make_reference(snapshot)],
        policy,
    )

    context = ReportContext(
        session_id="different-session",
        command_epoch=snapshot.command_epoch,
    )

    result = compose_grounded_report(
        composition,
        context,
        store,
    )

    assert result.status == "error"

    assert result.data is None

    assert result.outcome is None

    assert (
        result.diagnostics[
            "assemble_report_evidence"
        ].error_code
        == "REPORT_CONTEXT_SESSION_MISMATCH"
    )

    for step in STEPS[1:]:

        assert (
            result.diagnostics[step].status
            == "skipped"
        )


def test_s18_corrupted_storage_error(
    practice_case,
    policy,
):

    _, store, snapshot, request = practice_case()

    composition = make_request(
        request,
        [make_reference(snapshot)],
        policy,
    )

    store.path.write_text(
        "invalid-json\n",
        encoding="utf-8",
    )

    result = compose_grounded_report(
        composition,
        make_context(snapshot),
        store,
    )

    assert result.status == "error"

    assert result.data is None

    assert (
        result.diagnostics[
            "assemble_report_evidence"
        ].error_code
        == "REPORT_EVIDENCE_STORAGE_FAILED"
    )


@pytest.mark.parametrize(
    "failed_step",
    [
        "render_numeric_facts",
        "generate_explanations",
        "separate_facts_and_hypotheses",
    ],
)
def test_s18_internal_step_failure(
    practice_case,
    policy,
    monkeypatch,
    failed_step,
):

    import pthoven_analysis.report as report_module

    _, store, snapshot, request = practice_case()

    composition = make_request(
        request,
        [make_reference(snapshot)],
        policy,
    )

    def fail(*args, **kwargs):

        raise ValueError("TEST_STEP_FAILURE")

    monkeypatch.setattr(
        report_module,
        failed_step,
        fail,
    )

    result = compose_grounded_report(
        composition,
        make_context(snapshot),
        store,
    )

    assert result.status == "error"

    assert result.data is None

    assert (
        result.diagnostics[failed_step].status
        == "failed"
    )

    assert (
        result.diagnostics[failed_step].error_code
        == "TEST_STEP_FAILURE"
    )

    failed_index = STEPS.index(failed_step)

    for step in STEPS[failed_index + 1:]:

        assert (
            result.diagnostics[step].status
            == "skipped"
        )


# --------------------------------------------------
# 5. B-03 / B-06 integration
# --------------------------------------------------


def test_s18_comparison_report_integration(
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

    result = compose_grounded_report(
        composition,
        make_context(after),
        store,
        comparison_store,
    )

    assert result.status == "success"

    assert result.outcome == "draft_ready"

    assert len(result.data.changes) == 2

    assert result.data.actual_actions == ()

    assert original.comparison_id in (
        result.data.evidence_refs
    )

    assert before.snapshot_id in (
        result.data.evidence_refs
    )

    assert after.snapshot_id in (
        result.data.evidence_refs
    )


def test_s18_comparison_does_not_modify_records(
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

    original_practice = store.path.read_bytes()

    original_comparison = (
        comparison_store.path.read_bytes()
    )

    result = compose_grounded_report(
        composition,
        make_context(after),
        store,
        comparison_store,
    )

    assert result.status == "success"

    assert (
        store.path.read_bytes()
        == original_practice
    )

    assert (
        comparison_store.path.read_bytes()
        == original_comparison
    )


# --------------------------------------------------
# 6. Determinism and serialization
# --------------------------------------------------


def test_s18_deterministic_output(
    practice_case,
    policy,
):

    first, snapshot, store, request = run_practice(
        practice_case,
        policy,
        "mixed",
    )

    second = compose_grounded_report(
        request,
        make_context(snapshot),
        store,
    )

    assert first == second


def test_s18_report_json_roundtrip(
    practice_case,
    policy,
):

    result, _, _, _ = run_practice(
        practice_case,
        policy,
    )

    restored = ReportDraft.model_validate_json(
        result.data.model_dump_json()
    )

    assert restored == result.data


def test_s18_draft_is_not_verified_report(
    practice_case,
    policy,
):

    result, _, _, _ = run_practice(
        practice_case,
        policy,
    )

    fields = result.data.model_dump()

    assert fields["schema_version"] == (
        "report-draft.v1"
    )

    assert "verified_claims" not in fields

    assert "delivery_state" not in fields
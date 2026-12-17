"""Integration tests for B-07 orchestration and persistence."""

import pytest

from pthoven_analysis.b07 import (
    B07Request,
    B07Context,
    B07_GUARD_STAGES,
    run_b07,
)

from pthoven_analysis.execution import ExecutionState

from pthoven_analysis.report_storage import (
    ReportRecord,
    ReportStore,
)

from pthoven_analysis.storage import (
    StorageError,
    StorageConflictError,
)

from test_report_evidence import (
    practice_case,
    comparison_case,
    make_reference,
    make_comparison_reference,
)

from test_report_numeric_facts import (
    policy,
    rebuild,
)

from test_s18 import make_request


# --------------------------------------------------
# 1. Shared fixture
# --------------------------------------------------


@pytest.fixture
def b07_case(practice_case, policy, tmp_path):

    _, practice_store, snapshot, request = (
        practice_case("mixed")
    )

    composition = make_request(
        request,
        [make_reference(snapshot)],
        policy,
    )

    request = B07Request(
        composition=composition,
    )

    context = B07Context(
        session_id=snapshot.session_id,
        command_epoch=snapshot.command_epoch,
        allowed_attempt_ids=(
            snapshot.attempt_id,
        ),
    )

    report_store = ReportStore(
        tmp_path / "report_records.jsonl"
    )

    return (
        request,
        context,
        practice_store,
        report_store,
    )


def valid_state(context):

    return ExecutionState(
        session_id=context.session_id,
        command_epoch=context.command_epoch,
        cancelled=False,
        session_ended=False,
    )


def execute(case, reader=None):

    request, context, practice_store, report_store = (
        case
    )

    if reader is None:

        reader = lambda: valid_state(context)

    return run_b07(
        request,
        context,
        practice_store,
        report_store,
        reader,
    )


# --------------------------------------------------
# 2. Normal B-07 execution
# --------------------------------------------------


def test_b07_verified_report(b07_case):

    result = execute(b07_case)

    assert result.status == "success"
    assert result.outcome == "verified"

    assert result.data is not None

    assert result.data.composition_outcome == (
        "draft_ready"
    )

    assert result.data.verification_outcome == (
        "verified"
    )

    assert result.data.newly_stored is True


def test_b07_report_not_delivered(b07_case):

    result = execute(b07_case)

    assert result.data.report.delivery_state == (
        "not_attempted"
    )


def test_b07_all_guards_executed(b07_case):

    _, context, _, _ = b07_case

    calls = []

    def reader():

        calls.append(True)

        return valid_state(context)

    result = execute(
        b07_case,
        reader,
    )

    assert result.status == "success"

    assert len(calls) == len(
        B07_GUARD_STAGES
    )

    for stage in B07_GUARD_STAGES:

        assert result.diagnostics[stage].status == (
            "success"
        )


def test_b07_node_diagnostics_preserved(b07_case):

    result = execute(b07_case)

    assert result.diagnostics["S-18"].status == (
        "success"
    )

    assert result.diagnostics["S-19"].status == (
        "success"
    )

    assert (
        "S-18.assemble_report_evidence"
        in result.diagnostics
    )

    assert (
        "S-19.verify_numeric_claims"
        in result.diagnostics
    )


def test_b07_common_result_contract(b07_case):

    result = execute(b07_case)

    assert set(result.model_dump()) == {
        "status",
        "data",
        "diagnostics",
        "outcome",
    }


# --------------------------------------------------
# 3. Report storage
# --------------------------------------------------


def test_report_store_empty(b07_case):

    _, context, _, store = b07_case

    assert store.list_reports(
        context.session_id
    ) == []

    assert store.latest_report(
        context.session_id
    ) is None

    assert store.get_report(
        "missing",
        session_id=context.session_id,
    ) is None

    assert store.get_record(
        "missing",
        session_id=context.session_id,
    ) is None


def test_b07_report_persisted(b07_case):

    _, context, _, store = b07_case

    result = execute(b07_case)

    report = result.data.report

    restored = store.get_report(
        report.report_id,
        session_id=context.session_id,
    )

    assert restored == report


def test_b07_report_record_persisted(b07_case):

    _, context, _, store = b07_case

    result = execute(b07_case)

    record = store.get_record(
        result.data.report.report_id,
        session_id=context.session_id,
    )

    assert record.schema_version == (
        "report-record.v1"
    )

    assert record.report == result.data.report

    assert record.composition_outcome == (
        "draft_ready"
    )

    assert record.verification_outcome == (
        "verified"
    )


def test_b07_store_reopen(b07_case):

    _, context, _, store = b07_case

    result = execute(b07_case)

    reopened = ReportStore(store.path)

    assert reopened.get_report(
        result.data.report.report_id,
        session_id=context.session_id,
    ) == result.data.report


def test_b07_list_and_latest_report(b07_case):

    _, context, _, store = b07_case

    result = execute(b07_case)

    assert store.list_reports(
        context.session_id
    ) == [result.data.report]

    assert store.latest_report(
        context.session_id
    ) == result.data.report


def test_b07_other_session_not_exposed(b07_case):

    _, _, _, store = b07_case

    result = execute(b07_case)

    assert store.get_report(
        result.data.report.report_id,
        session_id="other-session",
    ) is None

    assert store.list_reports(
        "other-session"
    ) == []

    assert store.latest_report(
        "other-session"
    ) is None


def test_b07_identical_retry(b07_case):

    _, context, _, store = b07_case

    first = execute(b07_case)
    second = execute(b07_case)

    assert first.status == "success"
    assert second.status == "success"

    assert first.data.newly_stored is True
    assert second.data.newly_stored is False

    assert first.data.report == second.data.report

    assert len(
        store.list_reports(context.session_id)
    ) == 1


def test_report_store_conflict(b07_case):

    _, _, _, store = b07_case

    result = execute(b07_case)

    record = ReportRecord(
        report=result.data.report,
        composition_outcome="limited_report",
        verification_outcome="verified",
    )

    with pytest.raises(
        StorageConflictError,
        match="REPORT_ID_CONFLICT",
    ):

        store.save(record)


def test_b07_practice_storage_unchanged(b07_case):

    _, _, practice_store, _ = b07_case

    original = practice_store.path.read_bytes()

    result = execute(b07_case)

    assert result.status == "success"

    assert practice_store.path.read_bytes() == original


# --------------------------------------------------
# 4. Limited and withheld reports
# --------------------------------------------------


def test_b07_empty_evidence_withheld(b07_case):

    request, context, practice_store, store = (
        b07_case
    )

    composition = request.composition

    bundle = rebuild(
        composition.evidence_bundle,
        references=(),
    )

    composition = rebuild(
        composition,
        evidence_bundle=bundle,
    )

    request = rebuild(
        request,
        composition=composition,
    )

    result = execute(
        (
            request,
            context,
            practice_store,
            store,
        )
    )

    assert result.status == "success"
    assert result.outcome == "withheld_report"

    assert result.data.composition_outcome == (
        "limited_report"
    )

    assert result.data.report.delivery_state == (
        "not_attempted"
    )

    record = store.get_record(
        result.data.report.report_id,
        session_id=context.session_id,
    )

    assert record.verification_outcome == (
        "withheld_report"
    )


def test_b07_missing_external_evidence_partial(
    b07_case,
):

    request, context, practice_store, store = (
        b07_case
    )

    composition = request.composition

    original = composition.evidence_bundle.references[0]

    external_ref = rebuild(
        original,
        evidence_kind="application_ack",
        evidence_ref="missing-original-ack",
    )

    bundle = rebuild(
        composition.evidence_bundle,
        references=(
            original,
            external_ref,
        ),
    )

    composition = rebuild(
        composition,
        evidence_bundle=bundle,
    )

    request = rebuild(
        request,
        composition=composition,
    )

    result = execute(
        (
            request,
            context,
            practice_store,
            store,
        )
    )

    assert result.status == "success"

    assert result.outcome == (
        "partially_supported"
    )

    assert result.data.newly_stored is True


# --------------------------------------------------
# 5. Execution interruption
# --------------------------------------------------


@pytest.mark.parametrize(
    "interrupt_stage",
    B07_GUARD_STAGES,
)
def test_b07_cancel_at_each_boundary(
    b07_case,
    interrupt_stage,
):

    _, context, _, store = b07_case

    calls = []

    interrupt_at = (
        B07_GUARD_STAGES.index(
            interrupt_stage
        ) + 1
    )

    def reader():

        calls.append(True)

        state = valid_state(context)

        if len(calls) >= interrupt_at:

            return state.model_copy(
                update={"cancelled": True}
            )

        return state

    result = execute(
        b07_case,
        reader,
    )

    assert result.status == "error"

    assert result.data is None

    assert result.outcome == (
        "execution_interrupted"
    )

    assert result.diagnostics[
        interrupt_stage
    ].error_code == "EXECUTION_CANCELLED"

    reports = store.list_reports(
        context.session_id
    )

    if interrupt_stage == "before_return":

        assert len(reports) == 1

    else:

        assert reports == []


@pytest.mark.parametrize(
    "changes, expected_code",
    [
        (
            {"session_ended": True},
            "SESSION_ENDED",
        ),
        (
            {"command_epoch": 999},
            "COMMAND_EPOCH_CHANGED",
        ),
        (
            {"session_id": "other-session"},
            "EXECUTION_SESSION_MISMATCH",
        ),
    ],
)
def test_b07_invalidated_execution(
    b07_case,
    changes,
    expected_code,
):

    _, context, _, store = b07_case

    state = valid_state(context).model_copy(
        update=changes
    )

    result = execute(
        b07_case,
        lambda: state,
    )

    assert result.status == "error"
    assert result.data is None

    assert result.outcome == (
        "execution_interrupted"
    )

    assert result.diagnostics[
        "before_s18"
    ].error_code == expected_code

    assert store.list_reports(
        context.session_id
    ) == []


def test_b07_execution_reader_failure(b07_case):

    _, context, _, store = b07_case

    def reader():

        raise RuntimeError(
            "State unavailable"
        )

    result = execute(
        b07_case,
        reader,
    )

    assert result.status == "error"

    assert result.diagnostics[
        "before_s18"
    ].error_code == "EXECUTION_STATE_UNAVAILABLE"

    assert store.list_reports(
        context.session_id
    ) == []


# --------------------------------------------------
# 6. Scope and node errors
# --------------------------------------------------


def test_b07_session_mismatch(b07_case):

    request, context, practice_store, store = (
        b07_case
    )

    context = rebuild(
        context,
        session_id="other-session",
    )

    result = execute(
        (
            request,
            context,
            practice_store,
            store,
        )
    )

    assert result.status == "error"
    assert result.data is None

    assert result.diagnostics[
        "validate_request"
    ].error_code == "B07_SESSION_MISMATCH"


def test_b07_attempt_scope_mismatch(b07_case):

    request, context, practice_store, store = (
        b07_case
    )

    context = rebuild(
        context,
        allowed_attempt_ids=(
            "other-attempt",
        ),
    )

    result = execute(
        (
            request,
            context,
            practice_store,
            store,
        )
    )

    assert result.status == "error"
    assert result.data is None

    assert result.diagnostics[
        "validate_request"
    ].error_code == "B07_ATTEMPT_SCOPE_MISMATCH"


def test_b07_s18_failure_no_report(b07_case):

    _, context, practice_store, store = b07_case

    practice_store.path.write_text(
        "invalid-json\n",
        encoding="utf-8",
    )

    result = execute(b07_case)

    assert result.status == "error"

    assert result.outcome == (
        "report_composition_failed"
    )

    assert result.data is None

    assert result.diagnostics["S-19"].status == (
        "skipped"
    )

    assert store.list_reports(
        context.session_id
    ) == []


def test_b07_s19_failure_no_report(
    b07_case,
    monkeypatch,
):

    import pthoven_analysis.b07 as module

    _, context, practice_store, store = (
        b07_case
    )

    original = module.verify_and_deliver_report

    def fail_verification(*args, **kwargs):

        practice_store.path.write_text(
            "invalid-json\n",
            encoding="utf-8",
        )

        return original(*args, **kwargs)

    monkeypatch.setattr(
        module,
        "verify_and_deliver_report",
        fail_verification,
    )

    result = execute(b07_case)

    assert result.status == "error"

    assert result.outcome == (
        "report_verification_failed"
    )

    assert result.data is None

    assert store.list_reports(
        context.session_id
    ) == []


# --------------------------------------------------
# 7. Report storage failures
# --------------------------------------------------


def test_b07_corrupted_report_storage(b07_case):

    _, _, _, store = b07_case

    store.path.write_text(
        "invalid-json\n",
        encoding="utf-8",
    )

    result = execute(b07_case)

    assert result.status == "error"
    assert result.data is None

    assert result.outcome == "storage_failed"

    assert result.diagnostics[
        "persist_report"
    ].status == "failed"


def test_b07_report_write_failure(
    b07_case,
    monkeypatch,
):

    _, _, _, store = b07_case

    def fail(*args, **kwargs):

        raise StorageError(
            "REPORT_STORAGE_WRITE_FAILED"
        )

    monkeypatch.setattr(
        store,
        "_write_all",
        fail,
    )

    result = execute(b07_case)

    assert result.status == "error"
    assert result.data is None

    assert result.outcome == "storage_failed"

    assert not store.path.exists()


def test_b07_report_conflict_handling(b07_case):

    _, _, _, store = b07_case

    first = execute(b07_case)

    assert first.status == "success"

    # Replace the stored record with a different
    # immutable record using the same report ID.

    conflicting = ReportRecord(
        report=first.data.report,
        composition_outcome="limited_report",
        verification_outcome="verified",
    )

    store.path.write_text(
        conflicting.model_dump_json() + "\n",
        encoding="utf-8",
    )

    original = store.path.read_bytes()

    result = execute(b07_case)

    assert result.status == "error"
    assert result.data is None

    assert result.outcome == "storage_conflict"

    assert store.path.read_bytes() == original


# --------------------------------------------------
# 8. B-03 / B-06 / B-07 integration
# --------------------------------------------------


def test_b07_full_comparison_integration(
    comparison_case,
    policy,
    tmp_path,
):

    (
        practice_store,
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

    request = B07Request(
        composition=composition,
    )

    context = B07Context(
        session_id=after.session_id,
        command_epoch=after.command_epoch,
        allowed_attempt_ids=(
            before.attempt_id,
            after.attempt_id,
        ),
    )

    store = ReportStore(
        tmp_path / "full_report_records.jsonl"
    )

    original_practice = (
        practice_store.path.read_bytes()
    )

    original_comparison = (
        comparison_store.path.read_bytes()
    )

    result = run_b07(
        request,
        context,
        practice_store,
        store,
        lambda: valid_state(context),
        comparison_store,
    )

    assert result.status == "success"

    assert result.outcome == "verified"

    report = result.data.report

    changes = [
        claim
        for claim in report.verified_claims
        if claim.claim_type == "conditional_change"
    ]

    assert len(changes) == 2

    assert report.delivery_state == (
        "not_attempted"
    )

    assert store.get_report(
        report.report_id,
        session_id=context.session_id,
    ) == report

    assert (
        practice_store.path.read_bytes()
        == original_practice
    )

    assert (
        comparison_store.path.read_bytes()
        == original_comparison
    )
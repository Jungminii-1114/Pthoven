"""Tests for B-03 execution lifecycle guards."""

from pathlib import Path

import pytest

from pthoven_analysis.b03 import run_b03

from pthoven_analysis.execution import (
    ExecutionState,
    ExecutionInterrupted,
    check_execution_state,
)

from pthoven_analysis.fixtures import prepare_b03_fixture
from pthoven_analysis.storage import PracticeStore


FIXTURE_DIR = Path(__file__).parent / "fixtures" / "b03"

GUARD_STAGES = (
    "before_s07",
    "after_s07",
    "after_s08",
    "before_persist",
    "before_return",
)


@pytest.fixture
def prepared():

    return prepare_b03_fixture(
        FIXTURE_DIR / "b03-clean.json",
        FIXTURE_DIR / "pleyel-rondo-m1-4.json",
    )


@pytest.fixture
def store(tmp_path):

    return PracticeStore(
        tmp_path / "practice_records.jsonl"
    )


def valid_state(context):

    return ExecutionState(
        session_id=context.session_id,
        command_epoch=context.command_epoch,
        cancelled=False,
        session_ended=False,
    )


# --------------------------------------------------
# 1. Shared execution guard
# --------------------------------------------------


def test_valid_execution_state(prepared):

    context = prepared.context

    check_execution_state(
        context.session_id,
        context.command_epoch,
        lambda: valid_state(context),
    )


@pytest.mark.parametrize(
    "changes, expected_code",
    [
        (
            {"session_id": "different-session"},
            "EXECUTION_SESSION_MISMATCH",
        ),
        (
            {"cancelled": True},
            "EXECUTION_CANCELLED",
        ),
        (
            {"session_ended": True},
            "SESSION_ENDED",
        ),
        (
            {"command_epoch": 999},
            "COMMAND_EPOCH_CHANGED",
        ),
    ],
)
def test_invalid_execution_state(
    prepared,
    changes,
    expected_code,
):

    context = prepared.context

    state = valid_state(context).model_copy(
        update=changes
    )

    with pytest.raises(
        ExecutionInterrupted,
        match=expected_code,
    ):

        check_execution_state(
            context.session_id,
            context.command_epoch,
            lambda: state,
        )


def test_execution_reader_exception(prepared):

    context = prepared.context

    def reader():
        raise RuntimeError("Reader unavailable")

    with pytest.raises(
        ExecutionInterrupted,
        match="EXECUTION_STATE_UNAVAILABLE",
    ):

        check_execution_state(
            context.session_id,
            context.command_epoch,
            reader,
        )


def test_execution_reader_invalid_result(prepared):

    context = prepared.context

    with pytest.raises(
        ExecutionInterrupted,
        match="EXECUTION_STATE_UNAVAILABLE",
    ):

        check_execution_state(
            context.session_id,
            context.command_epoch,
            lambda: None,
        )


def test_execution_reader_invalid_state(prepared):

    context = prepared.context

    invalid_state = valid_state(context).model_copy(
        update={"cancelled": "false"}
    )

    with pytest.warns(
        UserWarning,
        match="Pydantic serializer warnings",
    ):

        with pytest.raises(
            ExecutionInterrupted,
            match="EXECUTION_STATE_UNAVAILABLE",
        ):

            check_execution_state(
                context.session_id,
                context.command_epoch,
                lambda: invalid_state,
            )

# --------------------------------------------------
# 2. Normal B-03 execution
# --------------------------------------------------


def test_b03_all_execution_guards_pass(
    prepared,
    store,
):

    calls = []

    def reader():

        calls.append(True)

        return valid_state(prepared.context)

    result = run_b03(
        prepared.request,
        prepared.context,
        store,
        reader,
    )

    assert result.status == "success"
    assert result.data is not None

    assert len(calls) == len(GUARD_STAGES)

    for stage in GUARD_STAGES:

        assert result.diagnostics[stage].status == "success"

    assert result.data.newly_stored is True

    assert len(
        store.list_snapshots(
            prepared.context.session_id
        )
    ) == 1


def test_b03_offline_compatibility(
    prepared,
    store,
):

    result = run_b03(
        prepared.request,
        prepared.context,
        store,
    )

    assert result.status == "success"
    assert result.data is not None

    for stage in GUARD_STAGES:

        assert stage not in result.diagnostics


# --------------------------------------------------
# 3. Interrupt execution at each boundary
# --------------------------------------------------


@pytest.mark.parametrize(
    "interrupt_stage",
    GUARD_STAGES,
)
def test_b03_cancel_at_each_boundary(
    prepared,
    store,
    interrupt_stage,
):

    interrupt_at = (
        GUARD_STAGES.index(interrupt_stage) + 1
    )

    calls = []

    def reader():

        calls.append(True)

        state = valid_state(prepared.context)

        if len(calls) >= interrupt_at:

            return state.model_copy(
                update={"cancelled": True}
            )

        return state

    result = run_b03(
        prepared.request,
        prepared.context,
        store,
        reader,
    )

    assert result.status == "error"
    assert result.data is None

    assert result.outcome == "execution_interrupted"

    diagnostic = result.diagnostics[interrupt_stage]

    assert diagnostic.status == "failed"

    assert (
        diagnostic.error_code
        == "EXECUTION_CANCELLED"
    )

    assert len(calls) == interrupt_at

    for stage in GUARD_STAGES[:interrupt_at - 1]:

        assert result.diagnostics[stage].status == "success"

    for stage in GUARD_STAGES[interrupt_at:]:

        assert stage not in result.diagnostics

    snapshots = store.list_snapshots(
        prepared.context.session_id
    )

    if interrupt_stage == "before_return":

        # Completed persistence is not rolled back.
        # The result must not be returned to the caller.

        assert len(snapshots) == 1

        assert (
            result.diagnostics["persist_record"].status
            == "success"
        )

    else:

        assert snapshots == []

        assert (
            result.diagnostics["persist_record"].status
            == "skipped"
        )

    if interrupt_stage == "before_s07":

        assert (
            result.diagnostics["S-07"].status
            == "skipped"
        )

        assert (
            result.diagnostics["S-08"].status
            == "skipped"
        )

    elif interrupt_stage == "after_s07":

        assert (
            result.diagnostics["S-07"].status
            == "success"
        )

        assert (
            result.diagnostics["S-08"].status
            == "skipped"
        )

    else:

        assert (
            result.diagnostics["S-07"].status
            == "success"
        )

        assert (
            result.diagnostics["S-08"].status
            == "success"
        )


# --------------------------------------------------
# 4. Other interruption conditions
# --------------------------------------------------


@pytest.mark.parametrize(
    "changes, expected_code",
    [
        (
            {"session_id": "different-session"},
            "EXECUTION_SESSION_MISMATCH",
        ),
        (
            {"session_ended": True},
            "SESSION_ENDED",
        ),
        (
            {"command_epoch": 999},
            "COMMAND_EPOCH_CHANGED",
        ),
    ],
)
@pytest.mark.parametrize(
    "interrupt_stage",
    ["before_s07", "before_persist"],
)
def test_b03_invalidated_execution(
    prepared,
    store,
    changes,
    expected_code,
    interrupt_stage,
):

    interrupt_at = (
        GUARD_STAGES.index(interrupt_stage) + 1
    )

    calls = []

    def reader():

        calls.append(True)

        state = valid_state(prepared.context)

        if len(calls) >= interrupt_at:

            return state.model_copy(
                update=changes
            )

        return state

    result = run_b03(
        prepared.request,
        prepared.context,
        store,
        reader,
    )

    assert result.status == "error"
    assert result.data is None

    assert result.outcome == "execution_interrupted"

    assert (
        result.diagnostics[interrupt_stage].error_code
        == expected_code
    )

    assert store.list_snapshots(
        prepared.context.session_id
    ) == []


# --------------------------------------------------
# 5. Execution state reader failure
# --------------------------------------------------


@pytest.mark.parametrize(
    "interrupt_stage",
    GUARD_STAGES,
)
def test_b03_reader_failure(
    prepared,
    store,
    interrupt_stage,
):

    interrupt_at = (
        GUARD_STAGES.index(interrupt_stage) + 1
    )

    calls = []

    def reader():

        calls.append(True)

        if len(calls) >= interrupt_at:

            raise RuntimeError("State unavailable")

        return valid_state(prepared.context)

    result = run_b03(
        prepared.request,
        prepared.context,
        store,
        reader,
    )

    assert result.status == "error"
    assert result.data is None

    assert result.outcome == "execution_interrupted"

    assert (
        result.diagnostics[interrupt_stage].error_code
        == "EXECUTION_STATE_UNAVAILABLE"
    )

    snapshots = store.list_snapshots(
        prepared.context.session_id
    )

    if interrupt_stage == "before_return":

        assert len(snapshots) == 1

    else:

        assert snapshots == []


# --------------------------------------------------
# 6. Retry and persistence consistency
# --------------------------------------------------


def test_b03_valid_duplicate_execution(
    prepared,
    store,
):

    def reader():

        return valid_state(prepared.context)

    first = run_b03(
        prepared.request,
        prepared.context,
        store,
        reader,
    )

    second = run_b03(
        prepared.request,
        prepared.context,
        store,
        reader,
    )

    assert first.status == "success"
    assert second.status == "success"

    assert first.data is not None
    assert second.data is not None

    assert first.data.newly_stored is True
    assert second.data.newly_stored is False

    assert (
        first.data.snapshot
        == second.data.snapshot
    )

    assert len(
        store.list_snapshots(
            prepared.context.session_id
        )
    ) == 1


def test_b03_cancelled_retry_preserves_record(
    prepared,
    store,
):

    first = run_b03(
        prepared.request,
        prepared.context,
        store,
        lambda: valid_state(prepared.context),
    )

    assert first.status == "success"

    original_bytes = store.path.read_bytes()

    cancelled_state = valid_state(
        prepared.context
    ).model_copy(
        update={"cancelled": True}
    )

    second = run_b03(
        prepared.request,
        prepared.context,
        store,
        lambda: cancelled_state,
    )

    assert second.status == "error"
    assert second.data is None

    assert second.outcome == "execution_interrupted"

    assert (
        second.diagnostics["before_s07"].error_code
        == "EXECUTION_CANCELLED"
    )

    assert store.path.read_bytes() == original_bytes
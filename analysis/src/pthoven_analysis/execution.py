"""Shared execution lifecycle guards for analysis nodes."""

from __future__ import annotations

from typing import Callable

from .contracts import (
    Counter,
    FrozenContract,
    Text,
)


class ExecutionState(FrozenContract):

    session_id: Text
    command_epoch: Counter

    cancelled: bool
    session_ended: bool


ExecutionStateReader = Callable[[], ExecutionState]


class ExecutionInterrupted(RuntimeError):
    """Current execution is no longer valid."""


def check_execution_state(
    session_id: str,
    command_epoch: int,
    read_execution_state: ExecutionStateReader,
) -> None:
    """
    Reject execution when its lifecycle is no longer valid.

    Do not infer a valid execution state when the reader
    is unavailable.
    """

    try:

        raw_state = read_execution_state()

        state = ExecutionState.model_validate(
            raw_state.model_dump()
        )

    except Exception as exc:

        raise ExecutionInterrupted(
            "EXECUTION_STATE_UNAVAILABLE"
        ) from exc

    if state.session_id != session_id:

        raise ExecutionInterrupted(
            "EXECUTION_SESSION_MISMATCH"
        )

    if state.cancelled:

        raise ExecutionInterrupted(
            "EXECUTION_CANCELLED"
        )

    if state.session_ended:

        raise ExecutionInterrupted(
            "SESSION_ENDED"
        )

    if state.command_epoch != command_epoch:

        raise ExecutionInterrupted(
            "COMMAND_EPOCH_CHANGED"
        )
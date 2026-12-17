
import pytest

from pydantic import ValidationError

from pthoven_analysis.contracts import (
    Diagnostic,
    NodeResult,
    NoteIndexRange,
    TimeInterval,
)


def test_success_result():
    result = NodeResult[dict](
        status="success",
        data={"matched": 3},
        diagnostics={
            "align_virtual_events": Diagnostic(
                status="success",
                count=3,
            )
        },
        outcome="aligned",
    )

    assert result.status == "success"
    assert result.data["matched"] == 3

    assert set(result.model_dump()) == {
        "status",
        "data",
        "diagnostics",
        "outcome",
    }


def test_normal_insufficient_result():
    result = NodeResult[dict](
        status="success",
        data=None,
        diagnostics={},
        outcome="insufficient_alignment",
    )

    assert result.status == "success"
    assert result.data is None


def test_error_result():
    result = NodeResult[dict](
        status="error",
        data=None,
        diagnostics={
            "validate_clock": Diagnostic(
                status="failed",
                error_code="CLOCK_MISMATCH",
            )
        },
        outcome="clock_mismatch",
    )

    assert result.data is None


def test_error_with_data_rejected():
    with pytest.raises(ValidationError):
        NodeResult[dict](
            status="error",
            data={"matched": 3},
            diagnostics={},
            outcome="clock_mismatch",
        )


def test_partial_without_data_rejected():
    with pytest.raises(ValidationError):
        NodeResult[dict](
            status="partial",
            data=None,
            diagnostics={},
            outcome="partially_evaluable",
        )


def test_invalid_status_rejected():
    with pytest.raises(ValidationError):
        NodeResult[dict](
            status="unknown",
            data=None,
            diagnostics={},
            outcome=None,
        )


def test_extra_field_rejected():
    with pytest.raises(ValidationError):
        TimeInterval(
            start_ms=1000.0,
            end_ms=2000.0,
            unexpected=True,
        )


def test_half_open_interval():
    interval = TimeInterval(
        start_ms=1000.0,
        end_ms=2000.0,
    )

    assert interval.contains(1000.0)
    assert interval.contains(1999.0)

    assert not interval.contains(999.0)
    assert not interval.contains(2000.0)


def test_open_interval():
    interval = TimeInterval(
        start_ms=1000.0,
        end_ms=None,
    )

    assert interval.contains(1000.0)
    assert interval.contains(5000.0)
    assert not interval.contains(999.0)


@pytest.mark.parametrize(
    "start,end",
    [
        (2000.0, 1000.0),
        (1000.0, 1000.0),
        (-1.0, 1000.0),
        (float("nan"), 1000.0),
        (1000.0, float("inf")),
        (True, 1000.0),
        ("1000", 2000.0),
    ],
)
def test_invalid_interval_rejected(start, end):
    with pytest.raises(ValidationError):
        TimeInterval(
            start_ms=start,
            end_ms=end,
        )


def test_inclusive_note_range():
    note_range = NoteIndexRange(
        start_index=2,
        end_index=5,
    )

    assert note_range.contains(2)
    assert note_range.contains(5)

    assert not note_range.contains(1)
    assert not note_range.contains(6)


def test_invalid_note_range():
    with pytest.raises(ValidationError):
        NoteIndexRange(
            start_index=5,
            end_index=2,
        )


def test_boolean_index_rejected():
    with pytest.raises(ValidationError):
        NoteIndexRange(
            start_index=True,
            end_index=5,
        )

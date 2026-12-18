"""Convert a B-02 input run (b02-input-run.v1) into B-03 inputs.

The attempt is supplied by the caller. This module never creates attempt IDs,
emission times or notes, and never reads the expected score.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from .contracts import (
    AttemptContext,
    QualityAssessment,
    VirtualInputBatch,
)


RUN_SCHEMA = "b02-input-run.v1"


class B02AdapterError(ValueError):
    """The run cannot be attributed to the requested attempt."""


@dataclass(frozen=True)
class B02Inputs:
    batch: VirtualInputBatch
    quality: QualityAssessment
    pending_event_ids: tuple[str, ...]
    outside_attempt_count: int


def _check_identity(run: dict, context: AttemptContext) -> None:
    if run["schema_version"] != RUN_SCHEMA:
        raise B02AdapterError("UNSUPPORTED_RUN_SCHEMA")

    if context.input_source != "camera_pose":
        raise B02AdapterError("INPUT_SOURCE_MISMATCH")

    expected = {
        "session_id": context.session_id,
        "clock_id": context.clock_id,
        "command_epoch": context.command_epoch,
        "calibration_version": context.calibration_version,
        "geometry_version": context.geometry_version,
        "config_version": context.actual_config.config_version,
    }

    for field, value in expected.items():
        if run["start"][field] != value:
            raise B02AdapterError(f"RUN_{field.upper()}_MISMATCH")


def _number(value) -> bool:
    return type(value) in (int, float) and math.isfinite(value)


def _check_rows(rows, name: str, *, open_end: bool = True) -> None:
    """Reject malformed or overlapping intervals instead of counting time twice."""
    if not isinstance(rows, list):
        raise B02AdapterError(f"INVALID_INTERVALS:{name}")

    previous_end = -math.inf
    for row in sorted(rows, key=lambda item: item["start_ms"] if isinstance(item, dict) and _number(item.get("start_ms")) else math.inf):
        if not isinstance(row, dict) or not _number(row.get("start_ms")):
            raise B02AdapterError(f"INVALID_INTERVALS:{name}")
        end = row.get("end_ms")
        reasons = row.get("reasons", [])
        if (
            not ((open_end and end is None) or (_number(end) and end > row["start_ms"]))
            or not isinstance(reasons, list)
            or not all(isinstance(reason, str) for reason in reasons)
        ):
            raise B02AdapterError(f"INVALID_INTERVALS:{name}")
        if row["start_ms"] < previous_end:
            raise B02AdapterError(f"OVERLAPPING_INTERVALS:{name}")
        previous_end = math.inf if end is None else end


def _clip(intervals: list[dict], context: AttemptContext) -> list[dict]:
    """Clip to the attempt, close open intervals and merge equal neighbours."""
    result = []

    for row in sorted(intervals, key=lambda item: item["start_ms"]):
        end = math.inf if row["end_ms"] is None else row["end_ms"]
        start = max(row["start_ms"], context.start_ms)
        end = min(end, context.end_ms)
        if start >= end:
            continue

        reasons = list(row.get("reasons", []))
        if (
            result
            and result[-1]["end_ms"] == start
            and result[-1]["reasons"] == reasons
        ):
            result[-1]["end_ms"] = end
        else:
            result.append({
                "start_ms": start,
                "end_ms": end,
                "reasons": reasons,
            })

    return result


def _uncovered(intervals: list[dict], context: AttemptContext) -> list[dict]:
    """Time without any B-02 record is unknown, never an empty observation."""
    gaps = []
    cursor = context.start_ms

    for row in sorted(intervals, key=lambda item: item["start_ms"]):
        if row["start_ms"] > cursor:
            gaps.append((cursor, row["start_ms"]))
        cursor = max(cursor, row["end_ms"])

    if cursor < context.end_ms:
        gaps.append((cursor, context.end_ms))

    return [
        {"start_ms": start, "end_ms": end, "reasons": ["NOT_OBSERVED"]}
        for start, end in gaps
    ]


def _quality(
    run: dict,
    context: AttemptContext,
    pending: list[dict],
) -> QualityAssessment:
    raw = run["quality"]
    fingers = raw["finger_unknown_intervals"]
    if not isinstance(fingers, dict):
        raise B02AdapterError("INVALID_INTERVALS:finger_unknown_intervals")
    # B-02 closes every usable interval. Only an unknown one may stay open (FRAME_STALLED).
    _check_rows(raw["usable_intervals"], "usable", open_end=False)
    _check_rows(raw["unknown_intervals"], "unknown")
    _check_rows(raw["usable_intervals"] + raw["unknown_intervals"], "session")
    for finger, gaps in fingers.items():
        _check_rows(gaps, f"finger:{finger}")
    session = {"kind": "session", "target_id": context.session_id}
    quality_id = f"quality:{context.attempt_id}"

    usable = _clip(raw["usable_intervals"], context)
    unknown = _clip(raw["unknown_intervals"], context)
    unknown += _uncovered(usable + unknown, context)
    covered = math.fsum(row["end_ms"] - row["start_ms"] for row in usable + unknown)
    if not math.isclose(covered, context.end_ms - context.start_ms):
        raise B02AdapterError("COVERAGE_DOES_NOT_MATCH_ATTEMPT")

    def duration(rows):
        return math.fsum(row["end_ms"] - row["start_ms"] for row in rows)

    def scoped(rows, scope):
        return [
            {**row, "scope": scope, "evidence_refs": [quality_id]}
            for row in rows
        ]

    unknown_intervals = scoped(unknown, session)

    for finger, gaps in fingers.items():
        unknown_intervals += scoped(
            _clip(gaps, context),
            {"kind": "finger", "target_id": finger},
        )

    # A detected note without a browser ACK was neither published nor absent.
    # A point-sized interval keeps B-03 from calling it a missed note.
    for event in pending:
        unknown_intervals += scoped(
            [{
                "start_ms": event["t_ms"],
                "end_ms": math.nextafter(event["t_ms"], math.inf),
                "reasons": ["INPUT_NOT_PUBLISHED"],
            }],
            session,
        )

    counts = raw["denominators"]

    return QualityAssessment.model_validate({
        "quality_id": quality_id,
        "quality_state": "usable_provisional" if usable else "hold_required",
        "policy_version": "b02-run-coverage.v1",
        "session_id": context.session_id,
        "clock_id": context.clock_id,
        "attempt_id": context.attempt_id,
        "window": {
            "start_ms": context.start_ms,
            "end_ms": context.end_ms,
        },
        "command_epoch": context.command_epoch,
        "calibration_version": context.calibration_version,
        "geometry_version": context.geometry_version,
        "config_version": context.actual_config.config_version,
        "scope": session,
        "usable_intervals": scoped(usable, session),
        "unknown_intervals": sorted(
            unknown_intervals,
            key=lambda row: row["start_ms"],
        ),
        "denominators": {
            "processed_frame_count": counts["processed_frame_count"],
            "usable_observation_count": counts["usable_observation_count"],
            "usable_duration_ms": duration(usable),
            "unknown_duration_ms": duration(unknown),
            "duration_scope": "attempt",
            "count_scope": counts["count_scope"],
        },
        "reason_codes": sorted({
            reason
            for row in unknown_intervals
            for reason in row["reasons"]
        }),
        "contact_verified": False,
    })


def convert_input_run(run: dict, context: AttemptContext) -> B02Inputs:
    """Build the B-03 batch and quality for one attempt inside one B-02 run."""
    try:
        _check_identity(run, context)

        def in_attempt(event):
            return context.start_ms <= event["t_ms"] < context.end_ms

        published = run["virtual_inputs"]
        published_ids = {event["event_id"] for event in published}
        pending = [
            event for event in run["proposals"]
            if event["event_id"] not in published_ids and in_attempt(event)
        ]
        events = sorted(
            (event for event in published if in_attempt(event)),
            key=lambda event: (event["t_ms"], event["finger"]),
        )

        batch = VirtualInputBatch.model_validate({
            "session_id": context.session_id,
            "attempt_id": context.attempt_id,
            "clock_id": context.clock_id,
            "source": "camera_pose",
            "events": [
                {**event, "attempt_id": context.attempt_id}
                for event in events
            ],
        })

        return B02Inputs(
            batch=batch,
            quality=_quality(run, context, pending),
            pending_event_ids=tuple(event["event_id"] for event in pending),
            outside_attempt_count=len(published) - len(events),
        )

    except (KeyError, TypeError, AttributeError) as exc:
        raise B02AdapterError(f"INVALID_RUN_STRUCTURE:{exc}") from exc

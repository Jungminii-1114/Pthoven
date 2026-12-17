"""Offline synthetic fixtures for B-03 contract testing."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path

from .b03 import B03Request
from .contracts import (
    AlignmentRequest,
    AppliedPracticeConfig,
    AttemptContext,
    EvaluationWindow,
    ExerciseExcerpt,
    QualityAssessment,
    TimingPolicy,
    VirtualInputBatch,
)


class FixtureValidationError(ValueError):
    """Invalid or inconsistent synthetic fixture."""


@dataclass(frozen=True)
class PreparedB03Fixture:
    fixture_id: str
    evidence_type: str
    practice_version_id: str
    source_path: Path
    chart_path: Path
    context: AttemptContext
    request: B03Request


def _require(condition: bool, reason: str) -> None:
    if not condition:
        raise FixtureValidationError(reason)


def _read_json(path: Path) -> dict:
    with path.open("r", encoding="utf-8-sig") as file:
        data = json.load(file)

    _require(isinstance(data, dict), "INVALID_JSON_ROOT")
    return data


def _same_fields(
    left: dict,
    right: dict,
    fields: tuple[str, ...],
) -> None:

    for field in fields:
        _require(
            field in left and field in right,
            f"MISSING_FIELD:{field}",
        )

        _require(
            left[field] == right[field],
            f"FIELD_MISMATCH:{field}",
        )


def _convert_scope(
    scope: dict,
    session_id: str,
) -> dict:

    _require(
        scope["kind"] == "session",
        "UNSUPPORTED_FIXTURE_SCOPE",
    )

    _require(
        scope["id"] == session_id,
        "SCOPE_SESSION_MISMATCH",
    )

    return {
        "kind": "session",
        "target_id": session_id,
    }


def _convert_quality(
    raw: dict,
    attempt: dict,
) -> QualityAssessment:

    _same_fields(
        raw,
        attempt,
        (
            "session_id",
            "attempt_id",
            "clock_id",
            "command_epoch",
            "calibration_version",
            "geometry_version",
            "config_version",
        ),
    )

    _same_fields(
        raw["window"],
        attempt,
        ("start_ms", "end_ms"),
    )

    quality = dict(raw)


    session_id = attempt["session_id"]

    quality["scope"] = _convert_scope(
        raw["scope"],
        session_id,
    )

    for key in ("usable_intervals", "unknown_intervals"):
        intervals = []

        for raw_interval in raw[key]:
            interval = dict(raw_interval)

            interval["scope"] = _convert_scope(
                raw_interval["scope"],
                session_id,
            )

            _require(
                attempt["start_ms"]
                <= interval["start_ms"]
                < interval["end_ms"]
                <= attempt["end_ms"],
                "QUALITY_INTERVAL_OUTSIDE_ATTEMPT",
            )

            intervals.append(interval)

        quality[key] = intervals

    denominators = dict(raw["denominators"])

    _require(
        denominators["duration_scope"] == "attempt",
        "INVALID_DURATION_SCOPE",
    )

    _require(
        denominators["count_scope"] == "attempt",
        "INVALID_COUNT_SCOPE",
    )

    coverage = []

    for interval_key, duration_key in (
        ("usable_intervals", "usable_duration_ms"),
        ("unknown_intervals", "unknown_duration_ms"),
    ):
        intervals = quality[interval_key]

        duration = sum(
            interval["end_ms"] - interval["start_ms"]
            for interval in intervals
        )

        _require(
            math.isclose(
                duration,
                denominators[duration_key],
                rel_tol=0.0,
                abs_tol=1e-9,
            ),
            f"QUALITY_DURATION_MISMATCH:{duration_key}",
        )

        coverage.extend(
            (
                interval["start_ms"],
                interval["end_ms"],
            )
            for interval in intervals
        )

    cursor = attempt["start_ms"]

    for start, end in sorted(coverage):
        _require(
            start == cursor,
            "QUALITY_COVERAGE_GAP_OR_OVERLAP",
        )
        cursor = end

    _require(
        cursor == attempt["end_ms"],
        "INCOMPLETE_QUALITY_COVERAGE",
    )

    quality["denominators"] = denominators

    return QualityAssessment.model_validate(quality)


def _convert_events(
    raw: dict,
    attempt: dict,
) -> VirtualInputBatch:

    _same_fields(
        raw,
        attempt,
        ("session_id", "attempt_id", "clock_id"),
    )

    _require(
        raw["source"] == attempt["input_source"],
        "INPUT_SOURCE_MISMATCH",
    )

    batch = dict(raw)
    events = []

    for raw_event in raw["events"]:
        event = dict(raw_event)

        _same_fields(
            event,
            attempt,
            (
                "session_id",
                "clock_id",
                "command_epoch",
                "calibration_version",
                "geometry_version",
                "config_version",
            ),
        )

        _require(
            event["source"] == raw["source"],
            "EVENT_SOURCE_MISMATCH",
        )

        _require(
            attempt["start_ms"]
            <= event["t_ms"]
            < attempt["end_ms"],
            "EVENT_OUTSIDE_ATTEMPT",
        )

        if "attempt_id" in event:
            _require(
                event["attempt_id"] == raw["attempt_id"],
                "EVENT_ATTEMPT_MISMATCH",
            )

        event["attempt_id"] = raw["attempt_id"]

        events.append(event)

    batch["events"] = events

    return VirtualInputBatch.model_validate(batch)


def _convert_exercise(
    raw: dict,
    chart: dict,
    attempt: dict,
    config: AppliedPracticeConfig,
    exercise_ref: str,
) -> ExerciseExcerpt:

    _require(
        chart["schema"] == "pthoven-song-chart.v1",
        "UNSUPPORTED_CHART_SCHEMA",
    )

    _same_fields(
        raw,
        attempt,
        ("exercise_ref", "practice_version_id"),
    )

    _require(
        chart["id"] == raw["exercise_ref"],
        "CHART_ID_MISMATCH",
    )

    _require(
        chart["derived_from"]["practice_version_id"]
        == raw["practice_version_id"],
        "CHART_VERSION_MISMATCH",
    )

    _require(
        raw["time_signature"] == chart["time_signature"],
        "TIME_SIGNATURE_MISMATCH",
    )

    _require(
        raw["evaluation_policy"]
        == chart["evaluation_policy"],
        "EVALUATION_POLICY_MISMATCH",
    )

    _require(
        raw["bpm"] == config.bpm,
        "EXERCISE_BPM_MISMATCH",
    )

    _require(
        raw["start_index"] == config.start_index
        and raw["end_index"] == config.end_index,
        "EXERCISE_RANGE_MISMATCH",
    )

    expected_indices = list(
        range(
            config.start_index,
            config.end_index + 1,
        )
    )

    _require(
        [
            note["note_index"]
            for note in raw["notes"]
        ] == expected_indices,
        "INVALID_FIXTURE_NOTE_RANGE",
    )

    quarter_ms = 60000.0 / config.bpm

    converted_notes = []

    for note in raw["notes"]:
        index = note["note_index"]

        _require(
            type(index) is int
            and 0 <= index < len(chart["notes"]),
            "INVALID_CHART_NOTE_INDEX",
        )

        source = chart["notes"][index]

        _same_fields(
            note,
            source,
            (
                "id",
                "source_note_id",
                "midi",
                "key",
                "onset_quarter",
                "duration_quarter",
                "source_measure_id",
            ),
        )

        expected_onset = (
            raw["guide_t0_ms"]
            + note["onset_quarter"] * quarter_ms
        )

        expected_offset = (
            expected_onset
            + note["duration_quarter"] * quarter_ms
        )

        _require(
            math.isclose(
                expected_onset,
                note["expected_onset_ms"],
                rel_tol=0.0,
                abs_tol=1e-9,
            ),
            "EXPECTED_ONSET_MISMATCH",
        )

        _require(
            math.isclose(
                expected_offset,
                note["expected_offset_ms"],
                rel_tol=0.0,
                abs_tol=1e-9,
            ),
            "EXPECTED_OFFSET_MISMATCH",
        )

        converted_notes.append({
            "note_id": note["id"],
            "note_index": index,
            "midi_note": note["midi"],
            "virtual_key": note["key"],
            "onset_quarter": note["onset_quarter"],
            "duration_quarter": note["duration_quarter"],
            "source_measure_id": note["source_measure_id"],
        })

    return ExerciseExcerpt.model_validate({
        "exercise_ref": exercise_ref,
        "notes": converted_notes,
        "time_signature": tuple(raw["time_signature"]),
        "evaluation_policy": raw["evaluation_policy"],
    })


def _build_windows(
    exercise: dict,
    context: AttemptContext,
    association_ms: float,
) -> dict[int, EvaluationWindow]:

    windows = {}

    for note in exercise["notes"]:
        onset = note["expected_onset_ms"]

        start = max(
            context.start_ms,
            onset - association_ms,
        )

        end = min(
            context.end_ms,
            math.nextafter(
                onset + association_ms,
                math.inf,
            ),
        )

        _require(
            start <= onset < end,
            "INVALID_FIXTURE_EVALUATION_WINDOW",
        )

        windows[note["note_index"]] = EvaluationWindow(
            start_ms=start,
            end_ms=end,
        )

    return windows


def prepare_b03_fixture(
    fixture_path: str | Path,
    chart_path: str | Path,
) -> PreparedB03Fixture:
    """
    Convert an offline synthetic fixture into B-03 inputs.

    This adapter is not a live B-02 integration interface.
    """

    fixture_path = Path(fixture_path)
    chart_path = Path(chart_path)

    raw = _read_json(fixture_path)
    chart = _read_json(chart_path)

    try:
        _require(
            raw["fixture_schema"]
            == "pthoven-b03-fixture.v1",
            "UNSUPPORTED_FIXTURE_SCHEMA",
        )

        _require(
            raw["evidence_type"]
            == "synthetic_contract_fixture",
            "INVALID_FIXTURE_EVIDENCE_TYPE",
        )

        _require(
            raw["contact_verified"] is False,
            "INVALID_CONTACT_VERIFICATION",
        )

        fixture_id = raw["fixture_id"]

        attempt = raw["attempt_context"]
        exercise_raw = raw["exercise_excerpt"]

        config = AppliedPracticeConfig.model_validate(
            raw["actual_config"]
        )

        _require(
            attempt["config_version"]
            == config.config_version,
            "ATTEMPT_CONFIG_MISMATCH",
        )

        version = attempt["practice_version_id"]

        # Fixture-only version-qualified exercise reference.
        exercise_ref = (
            f'{attempt["exercise_ref"]}@{version}'
        )

        context = AttemptContext(
            session_id=attempt["session_id"],
            attempt_id=attempt["attempt_id"],
            exercise_ref=exercise_ref,
            clock_id=attempt["clock_id"],
            input_source=attempt["input_source"],
            evidence_type=raw["evidence_type"],
            start_ms=attempt["start_ms"],
            end_ms=attempt["end_ms"],
            calibration_version=attempt[
                "calibration_version"
            ],
            geometry_version=attempt[
                "geometry_version"
            ],
            command_epoch=attempt["command_epoch"],
            actual_config=config,
        )

        exercise = _convert_exercise(
            exercise_raw,
            chart,
            attempt,
            config,
            exercise_ref,
        )

        inputs = _convert_events(
            raw["virtual_input_batch"],
            attempt,
        )

        quality = _convert_quality(
            raw["quality_assessment"],
            attempt,
        )

        windows = _build_windows(
            exercise_raw,
            context,
            association_ms=250.0,
        )

        prefix = (
            f"synthetic_contract_fixture:"
            f"{context.attempt_id}"
        )

        alignment_request = AlignmentRequest(
            alignment_id=f"{prefix}:alignment",
            exercise=exercise,
            virtual_inputs=inputs,
            quality=quality,
            time_origin_ms=exercise_raw["guide_t0_ms"],
            origin_quarter=0.0,
            evaluation_windows=windows,
            alignment_policy_version=(
                "synthetic-fixture-window250.v1"
            ),
            timing_policy=TimingPolicy(
                policy_version=(
                    "synthetic-fixture-timing.v1"
                ),
                time_field="t_ms",
                offset_policy="none",
                offset_ms=0.0,
            ),
        )

        request = B03Request(
            alignment_request=alignment_request,
            snapshot_id=f"{prefix}:snapshot",
            state_version=1,
            actual_config_ref=(
                f"{prefix}:config:"
                f"{config.config_version}"
            ),
            previous_snapshot_ref=None,
            intervention_refs=[],
        )

        return PreparedB03Fixture(
            fixture_id=fixture_id,
            evidence_type=raw["evidence_type"],
            practice_version_id=version,
            source_path=fixture_path,
            chart_path=chart_path,
            context=context,
            request=request,
        )

    except (KeyError, TypeError, IndexError) as exc:
        raise FixtureValidationError(
            f"INVALID_FIXTURE_STRUCTURE:{exc}"
        ) from exc
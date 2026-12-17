"""Integration tests using the B-03 synthetic handoff fixtures."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from pthoven_analysis.alignment import align_practice_events
from pthoven_analysis.b03 import run_b03
from pthoven_analysis.contracts import SnapshotRequest
from pthoven_analysis.fixtures import prepare_b03_fixture
from pthoven_analysis.snapshot import build_practice_snapshot
from pthoven_analysis.storage import PracticeStore


FIXTURE_DIR = Path(__file__).parent / "fixtures" / "b03"

CHART_PATH = FIXTURE_DIR / "pleyel-rondo-m1-4.json"

CHECKS_PATH = FIXTURE_DIR / "expected-checks.json"


def read_json(path: Path) -> dict:
    return json.loads(
        path.read_text(encoding="utf-8-sig")
    )


@pytest.fixture(params=["clean", "mixed"])
def fixture_case(request):
    name = request.param

    prepared = prepare_b03_fixture(
        FIXTURE_DIR / f"b03-{name}.json",
        CHART_PATH,
    )

    expected = read_json(CHECKS_PATH)["cases"][name]

    return prepared, expected


@pytest.fixture
def aligned_case(fixture_case):
    prepared, expected = fixture_case

    result = align_practice_events(
        prepared.request.alignment_request,
        prepared.context,
    )

    assert result.status == "success"
    assert result.data is not None

    return prepared, expected, result


@pytest.fixture
def snapshot_case(aligned_case):
    prepared, expected, alignment_result = aligned_case

    request = SnapshotRequest(
        snapshot_id=prepared.request.snapshot_id,
        state_version=prepared.request.state_version,
        alignment=alignment_result.data,
        quality=prepared.request.alignment_request.quality,
        actual_config=prepared.context.actual_config,
        actual_config_ref=prepared.request.actual_config_ref,
        previous_snapshot_ref=None,
        intervention_refs=[],
    )

    result = build_practice_snapshot(
        request,
        prepared.context,
    )

    assert result.status == "success"
    assert result.data is not None

    return prepared, expected, alignment_result, result


# --------------------------------------------------
# 1. Fixture conversion
# --------------------------------------------------


def test_fixture_conversion(fixture_case):
    prepared, expected = fixture_case

    request = prepared.request.alignment_request
    context = prepared.context

    assert prepared.fixture_id in {"clean", "mixed"}

    assert (
        prepared.evidence_type
        == "synthetic_contract_fixture"
    )

    assert prepared.practice_version_id == "9e33fd3f8116"

    assert (
        context.exercise_ref
        == "pleyel-rondo-m1-4@9e33fd3f8116"
    )

    assert request.exercise.exercise_ref == context.exercise_ref

    assert len(request.exercise.notes) == 10
    assert len(request.virtual_inputs.events) == 10
    assert len(request.evaluation_windows) == 10

    for event in request.virtual_inputs.events:
        assert event.session_id == context.session_id
        assert event.attempt_id == context.attempt_id
        assert event.clock_id == context.clock_id

        assert event.command_epoch == context.command_epoch

        assert (
            event.calibration_version
            == context.calibration_version
        )

        assert (
            event.geometry_version
            == context.geometry_version
        )

        assert (
            event.config_version
            == context.actual_config.config_version
        )

        assert event.contact_verified is False

        assert (
            event.emitted_ms - event.t_ms
            == pytest.approx(45.0)
        )


def test_fixture_evaluation_windows(fixture_case):
    prepared, _ = fixture_case

    request = prepared.request.alignment_request
    context = prepared.context

    assert request.timing_policy.time_field == "t_ms"
    assert request.timing_policy.offset_policy == "none"
    assert request.timing_policy.offset_ms == 0.0

    for note in request.exercise.notes:

        onset = (
            request.time_origin_ms
            + (
                note.onset_quarter
                - request.origin_quarter
            )
            * 60000.0
            / context.actual_config.bpm
        )

        window = request.evaluation_windows[note.note_index]

        assert context.start_ms <= window.start_ms
        assert window.end_ms <= context.end_ms

        assert window.contains(onset)

        assert window.start_ms == pytest.approx(
            max(context.start_ms, onset - 250.0)
        )

        assert window.end_ms == pytest.approx(
            min(context.end_ms, onset + 250.0)
        )

    assert (
        request.evaluation_windows[0].start_ms
        == context.start_ms
    )


# --------------------------------------------------
# 2. S-07 alignment
# --------------------------------------------------


def test_s07_counts_and_outcome(aligned_case):
    _, expected, result = aligned_case

    alignment = result.data

    assert result.outcome == expected["s07_outcome"]

    for field, value in expected["counts"].items():
        assert getattr(alignment, field) == value, field

    assert alignment.contact_verified is False


def test_s07_exact_note_event_pairs(aligned_case):
    _, expected, result = aligned_case

    alignment = result.data

    actual_pairs = {
        pair.target.note_id: pair
        for pair in alignment.pairs
        if pair.target is not None
    }

    assert len(actual_pairs) == 10

    for expected_pair in expected["pairs"]:

        note_id = expected_pair["expected_note_id"]

        actual = actual_pairs[note_id]

        assert (
            actual.classification
            == expected_pair["classification"]
        )

        assert actual.event is not None

        assert (
            actual.event.event_id
            == expected_pair["observed_event_id"]
        )

        delta = (
            actual.event.t_ms
            - actual.target.expected_onset_ms
        )

        assert delta == pytest.approx(
            expected_pair["onset_delta_ms"]
        )

    missed_ids = {
        pair.target.note_id
        for pair in alignment.pairs
        if pair.classification == "missed"
    }

    unknown_ids = {
        pair.target.note_id
        for pair in alignment.pairs
        if pair.classification == "unknown"
    }

    assert missed_ids == set(expected["missed_note_ids"])
    assert unknown_ids == set(expected["unknown_note_ids"])

    for pair in alignment.pairs:
        if pair.classification in {"missed", "unknown"}:
            assert pair.event is None


def test_s07_extra_and_withheld_events(aligned_case):
    _, expected, result = aligned_case

    alignment = result.data

    extra_ids = {
        pair.event.event_id
        for pair in alignment.pairs
        if pair.classification == "extra"
    }

    assert extra_ids == set(expected["extra_event_ids"])

    withheld_ids = {
        event.event_id
        for event in alignment.deferred_events
        if event.input_status == "withheld"
    }

    assert withheld_ids == set(expected["withheld_event_ids"])

    aligned_ids = {
        pair.event.event_id
        for pair in alignment.pairs
        if pair.event is not None
    }

    assert aligned_ids.isdisjoint(withheld_ids)

    for event in alignment.deferred_events:

        if event.input_status == "withheld":
            assert event.midi_note is None
            assert event.virtual_key is None
            assert "KEY_BOUNDARY" in event.quality_flags


def test_s07_timing_samples(aligned_case):
    _, expected, result = aligned_case

    alignment = result.data

    expected_samples = {
        pair["expected_note_id"]: pair
        for pair in expected["pairs"]
        if pair["classification"] == "matched"
    }

    samples = alignment.timing_samples

    assert len(samples) == len(expected_samples)

    assert alignment.timing_available is True

    assert alignment.timing_unavailable_reason is None

    assert {
        sample.note_id
        for sample in samples
    } == set(expected_samples)

    for sample in samples:
        expected_pair = expected_samples[sample.note_id]

        expected_delta = expected_pair["onset_delta_ms"]

        assert sample.event_id == (
            expected_pair["observed_event_id"]
        )

        assert sample.signed_error_ms == pytest.approx(
            expected_delta
        )

        assert sample.absolute_error_ms == pytest.approx(
            abs(expected_delta)
        )

        assert sample.observed_onset_ms == pytest.approx(
            sample.expected_onset_ms + expected_delta
        )

        assert (
            sample.emitted_ms - sample.observed_onset_ms
            == pytest.approx(45.0)
        )


# --------------------------------------------------
# 3. S-08 snapshot and metrics
# --------------------------------------------------


def test_s08_expected_metrics(snapshot_case):
    _, expected, _, result = snapshot_case

    snapshot = result.data

    assert result.outcome == "snapshot_ready"

    for field, value in expected["s08_metrics"].items():

        actual = getattr(snapshot.metrics, field)

        if isinstance(value, float):
            assert actual == pytest.approx(value), field
        else:
            assert actual == value, field

    assert snapshot.contact_verified is False


def test_s08_denominators(snapshot_case):
    _, expected, _, result = snapshot_case

    snapshot = result.data

    counts = expected["counts"]

    assert snapshot.denominators.expected_note_count == 10

    assert (
        snapshot.denominators.evaluable_note_count
        == counts["evaluable_count"]
    )

    assert (
        snapshot.denominators.excluded_note_count
        == counts["excluded_count"]
    )

    assert (
        snapshot.denominators.timing_sample_count
        == expected["s08_metrics"]["timing_sample_count"]
    )

    assert snapshot.denominators.duration_sample_count == 0

    assert (
        snapshot.denominators.evaluable_note_count
        + snapshot.denominators.excluded_note_count
        == snapshot.denominators.expected_note_count
    )


def test_s08_evidence_and_configuration(snapshot_case):
    prepared, _, alignment_result, result = snapshot_case

    snapshot = result.data

    quality = prepared.request.alignment_request.quality

    assert snapshot.session_id == prepared.context.session_id
    assert snapshot.attempt_id == prepared.context.attempt_id
    assert snapshot.clock_id == prepared.context.clock_id

    assert (
        snapshot.exercise_ref
        == prepared.context.exercise_ref
    )

    assert (
        snapshot.actual_config.model_dump()
        == prepared.context.actual_config.model_dump()
    )

    assert snapshot.alignment_ref == (
        alignment_result.data.alignment_id
    )

    assert snapshot.quality_ref == quality.quality_id

    assert snapshot.actual_config_ref == (
        prepared.request.actual_config_ref
    )

    assert snapshot.observation_status == quality.quality_state

    assert snapshot.state_version == 1

    assert set(snapshot.observation_reason_codes) == set(
        quality.reason_codes
    )

    evidence_by_metric = {
        item.metric_name: item
        for item in snapshot.metric_evidence
    }

    metric_values = snapshot.metrics.model_dump()

    assert set(evidence_by_metric) == set(metric_values)

    for name, value in metric_values.items():

        evidence = evidence_by_metric[name]

        assert evidence.value == value

        assert evidence.alignment_ref == snapshot.alignment_ref
        assert evidence.quality_ref == snapshot.quality_ref

        assert (
            evidence.actual_config_ref
            == snapshot.actual_config_ref
        )

        assert evidence.input_source == snapshot.input_source

        assert set(evidence.evidence_refs).issubset(
            snapshot.evidence_refs
        )

    assert (
        evidence_by_metric["matched_note_ratio"].denominator
        == snapshot.metrics.evaluable_note_count
    )

    assert (
        evidence_by_metric["timing_mae_ms"].denominator
        == snapshot.metrics.timing_sample_count
    )


def test_s08_unavailable_duration(snapshot_case):
    _, _, _, result = snapshot_case

    snapshot = result.data

    assert snapshot.metrics.duration_mae_ms is None

    unavailable = {
        item.metric_name: item
        for item in snapshot.unavailable_metrics
    }

    assert "duration_mae_ms" in unavailable

    assert (
        unavailable["duration_mae_ms"].reason_code
        == "PRESS_RELEASE_NOT_DEFINED"
    )


def test_s08_snapshot_immutability(snapshot_case):
    _, _, _, result = snapshot_case

    snapshot = result.data

    original_version = snapshot.state_version

    with pytest.raises(ValidationError):
        snapshot.state_version = original_version + 1

    with pytest.raises(ValidationError):
        snapshot.metrics.matched_note_count = 0

    with pytest.raises(ValidationError):
        snapshot.actual_config.bpm = 90.0

    assert snapshot.state_version == original_version


# --------------------------------------------------
# 4. B-03 orchestration and persistence
# --------------------------------------------------


def test_b03_full_execution(fixture_case, tmp_path):
    prepared, expected = fixture_case

    store = PracticeStore(
        tmp_path / "practice_records.jsonl"
    )

    result = run_b03(
        prepared.request,
        prepared.context,
        store,
    )

    assert result.status == "success"
    assert result.outcome == "snapshot_ready"
    assert result.data is not None

    data = result.data

    assert data.newly_stored is True

    assert data.alignment_outcome == expected["s07_outcome"]

    assert data.snapshot_outcome == "snapshot_ready"

    for field, value in expected["counts"].items():
        assert getattr(data.alignment, field) == value

    for field, value in expected["s08_metrics"].items():

        actual = getattr(data.snapshot.metrics, field)

        if isinstance(value, float):
            assert actual == pytest.approx(value)
        else:
            assert actual == value

    for step in ("S-07", "S-08", "persist_record"):
        assert result.diagnostics[step].status == "success"

    assert data.snapshot.contact_verified is False


def test_b03_persistence_and_retrieval(fixture_case, tmp_path):
    prepared, _ = fixture_case

    path = tmp_path / "practice_records.jsonl"

    store = PracticeStore(path)

    result = run_b03(
        prepared.request,
        prepared.context,
        store,
    )

    assert result.status == "success"
    assert result.data is not None
    assert path.is_file()

    original = result.data

    reopened = PracticeStore(path)

    session_id = prepared.context.session_id

    snapshot = reopened.get_snapshot(
        original.snapshot.snapshot_id,
        session_id=session_id,
    )

    alignment = reopened.get_alignment(
        original.alignment.alignment_id,
        session_id=session_id,
    )

    quality = reopened.get_quality(
        original.snapshot.quality_ref,
        session_id=session_id,
    )

    latest = reopened.latest_snapshot(session_id)

    assert snapshot is not None
    assert alignment is not None
    assert quality is not None
    assert latest is not None

    assert snapshot == original.snapshot
    assert alignment == original.alignment

    assert quality == (
        prepared.request.alignment_request.quality
    )

    assert latest == original.snapshot

    assert len(reopened.list_snapshots(session_id)) == 1


def test_b03_duplicate_execution(fixture_case, tmp_path):
    prepared, _ = fixture_case

    path = tmp_path / "practice_records.jsonl"

    store = PracticeStore(path)

    first = run_b03(
        prepared.request,
        prepared.context,
        store,
    )

    assert first.status == "success"
    assert first.data is not None
    assert first.data.newly_stored is True

    original_content = path.read_bytes()

    second = run_b03(
        prepared.request,
        prepared.context,
        store,
    )

    assert second.status == "success"
    assert second.data is not None

    assert second.data.newly_stored is False

    assert second.data.snapshot == first.data.snapshot
    assert second.data.alignment == first.data.alignment

    assert path.read_bytes() == original_content

    assert len(
        store.list_snapshots(prepared.context.session_id)
    ) == 1


# --------------------------------------------------
# 5. Invalid fixture rejection
# --------------------------------------------------


@pytest.mark.parametrize(
    "field_path, invalid_value",
    [
        (
            ("fixture_schema",),
            "unsupported-fixture.v2",
        ),
        (
            ("evidence_type",),
            "real_capture",
        ),
        (
            ("contact_verified",),
            True,
        ),
        (
            ("virtual_input_batch", "clock_id"),
            "wrong-clock",
        ),
        (
            ("virtual_input_batch", "events", 0, "attempt_id"),
            "wrong-attempt",
        ),
        (
            ("virtual_input_batch", "events", 0, "config_version"),
            999,
        ),
        (
            ("quality_assessment", "session_id"),
            "wrong-session",
        ),
        (
            (
                "quality_assessment",
                "denominators",
                "usable_duration_ms",
            ),
            999,
        ),
        (
            (
                "exercise_excerpt",
                "notes",
                0,
                "expected_onset_ms",
            ),
            10500.0,
        ),
        (
            ("exercise_excerpt", "practice_version_id"),
            "wrong-version",
        ),
        (
            (
                "quality_assessment",
                "usable_intervals",
                0,
                "end_ms",
            ),
            23000,
        ),
        (
            ("actual_config", "bpm"),
            90,
        ),
    ],
)
def test_invalid_fixture_rejected(
    tmp_path,
    field_path,
    invalid_value,
):
    raw = read_json(
        FIXTURE_DIR / "b03-clean.json"
    )

    target = raw

    for key in field_path[:-1]:
        target = target[key]

    target[field_path[-1]] = invalid_value

    invalid_path = tmp_path / "invalid_fixture.json"

    invalid_path.write_text(
        json.dumps(raw, ensure_ascii=False),
        encoding="utf-8",
    )

    with pytest.raises(ValueError):
        prepare_b03_fixture(
            invalid_path,
            CHART_PATH,
        )


def test_duplicate_event_rejected(tmp_path):
    raw = read_json(
        FIXTURE_DIR / "b03-clean.json"
    )

    events = raw["virtual_input_batch"]["events"]

    events.append(dict(events[0]))

    invalid_path = tmp_path / "duplicate_event.json"

    invalid_path.write_text(
        json.dumps(raw),
        encoding="utf-8",
    )

    with pytest.raises(ValueError):
        prepare_b03_fixture(
            invalid_path,
            CHART_PATH,
        )


def test_missing_required_field_rejected(tmp_path):
    raw = read_json(
        FIXTURE_DIR / "b03-clean.json"
    )

    del raw["virtual_input_batch"]["events"][0]["t_ms"]

    invalid_path = tmp_path / "missing_field.json"

    invalid_path.write_text(
        json.dumps(raw),
        encoding="utf-8",
    )

    with pytest.raises(ValueError):
        prepare_b03_fixture(
            invalid_path,
            CHART_PATH,
        )
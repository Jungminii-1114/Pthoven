"""Tests for S-18 report evidence resolution."""

from pathlib import Path

import pytest

from pthoven_analysis.b03 import run_b03

from pthoven_analysis.b06 import (
    B06Context,
    B06Request,
    B06ExecutionState,
    run_b06,
)

from pthoven_analysis.comparison import ComparisonPolicy
from pthoven_analysis.comparison_storage import ComparisonStore

from pthoven_analysis.intervention import InterventionEvidence

from pthoven_analysis.fixtures import prepare_b03_fixture

from pthoven_analysis.storage import (
    PracticeStore,
    StorageError,
)

from pthoven_analysis.report_contracts import (
    ReportRequest,
    ReportEvidenceReference,
    EvidenceBundle,
)

from pthoven_analysis.report_evidence import (
    EvidenceResolutionError,
    assemble_report_evidence,
)


FIXTURE_DIR = Path(__file__).parent / "fixtures" / "b03"


# --------------------------------------------------
# 1. Independent test fixtures
# --------------------------------------------------


@pytest.fixture
def practice_case(tmp_path):

    def create(name="clean"):

        prepared = prepare_b03_fixture(
            FIXTURE_DIR / f"b03-{name}.json",
            FIXTURE_DIR / "pleyel-rondo-m1-4.json",
        )

        store = PracticeStore(
            tmp_path / "practice_records.jsonl"
        )

        result = run_b03(
            prepared.request,
            prepared.context,
            store,
        )

        assert result.status == "success"
        assert result.data is not None

        snapshot = result.data.snapshot

        request = ReportRequest(
            report_id="report-evidence-001",
            session_id=snapshot.session_id,
            attempt_ids=(snapshot.attempt_id,),
            purpose="연습 결과 확인",
        )

        return prepared, store, snapshot, request

    return create


def make_reference(
    snapshot,
    kind="practice_snapshot",
    ref=None,
):

    default_refs = {
        "practice_snapshot": snapshot.snapshot_id,
        "alignment_result": snapshot.alignment_ref,
        "quality_assessment": snapshot.quality_ref,
    }

    return ReportEvidenceReference(
        evidence_ref=(
            ref if ref is not None
            else default_refs[kind]
        ),
        evidence_kind=kind,
        session_id=snapshot.session_id,
        attempt_ids=(snapshot.attempt_id,),
    )


def make_bundle(request, references):

    return EvidenceBundle(
        session_id=request.session_id,
        attempt_ids=request.attempt_ids,
        references=tuple(references),
    )


def resolve(case, references):

    _, store, _, request = case

    bundle = make_bundle(request, references)

    return assemble_report_evidence(
        request,
        bundle,
        store,
    )


# --------------------------------------------------
# 2. Normal practice evidence resolution
# --------------------------------------------------


@pytest.mark.parametrize("name", ["clean", "mixed"])
def test_resolve_snapshot(practice_case, name):

    case = practice_case(name)

    _, _, snapshot, _ = case

    reference = make_reference(snapshot)

    evidence = resolve(case, [reference])

    assert evidence.snapshots == (snapshot,)

    assert len(evidence.alignments) == 1
    assert len(evidence.quality_assessments) == 1

    assert evidence.resolved_references == (
        reference,
    )

    assert evidence.unavailable_evidence == ()


def test_resolve_all_practice_references(practice_case):

    case = practice_case()

    _, _, snapshot, _ = case

    references = [
        make_reference(snapshot),
        make_reference(snapshot, "alignment_result"),
        make_reference(snapshot, "quality_assessment"),
    ]

    evidence = resolve(case, references)

    assert len(evidence.snapshots) == 1
    assert len(evidence.alignments) == 1
    assert len(evidence.quality_assessments) == 1

    assert len(evidence.resolved_references) == 3

    assert evidence.unavailable_evidence == ()


def test_reference_order_independent(practice_case):

    case = practice_case()

    _, _, snapshot, _ = case

    references = [
        make_reference(snapshot, "quality_assessment"),
        make_reference(snapshot, "alignment_result"),
        make_reference(snapshot),
    ]

    evidence = resolve(case, references)

    assert len(evidence.resolved_references) == 3

    assert evidence.unavailable_evidence == ()


def test_original_metric_values_preserved(practice_case):

    case = practice_case("mixed")

    _, _, snapshot, _ = case

    evidence = resolve(
        case,
        [make_reference(snapshot)],
    )

    restored = evidence.snapshots[0]

    assert restored.metrics == snapshot.metrics

    assert restored.denominators == snapshot.denominators

    assert restored.metric_evidence == snapshot.metric_evidence

    assert restored.metrics.matched_note_ratio == pytest.approx(
        7 / 9
    )

    assert restored.metrics.timing_mae_ms == pytest.approx(
        345 / 7
    )

    assert restored.metrics.duration_mae_ms is None


def test_alignment_and_quality_links(practice_case):

    case = practice_case()

    _, _, snapshot, _ = case

    evidence = resolve(
        case,
        [make_reference(snapshot)],
    )

    alignment = evidence.alignments[0]
    quality = evidence.quality_assessments[0]

    assert alignment.alignment_id == snapshot.alignment_ref

    assert quality.quality_id == snapshot.quality_ref

    assert alignment.quality_ref == quality.quality_id

    assert alignment.clock_id == snapshot.clock_id

    assert quality.clock_id == snapshot.clock_id


# --------------------------------------------------
# 3. Missing evidence
# --------------------------------------------------


def test_empty_evidence_bundle(practice_case):

    case = practice_case()

    evidence = resolve(case, [])

    assert evidence.snapshots == ()
    assert evidence.alignments == ()
    assert evidence.quality_assessments == ()

    assert evidence.resolved_references == ()

    assert (
        "NO_RESOLVED_PRACTICE_EVIDENCE"
        in evidence.caveats
    )

    assert (
        "PRACTICE_ATTEMPT_EVIDENCE_MISSING"
        in evidence.caveats
    )


def test_missing_snapshot(practice_case):

    case = practice_case()

    _, _, snapshot, _ = case

    reference = make_reference(
        snapshot,
        ref="missing-snapshot",
    )

    evidence = resolve(case, [reference])

    assert evidence.snapshots == ()

    assert len(evidence.unavailable_evidence) == 1

    assert (
        evidence.unavailable_evidence[0].reason_code
        == "PRACTICE_SNAPSHOT_NOT_FOUND"
    )


@pytest.mark.parametrize(
    "kind, expected_code",
    [
        (
            "alignment_result",
            "ALIGNMENT_NOT_LINKED_TO_RESOLVED_SNAPSHOT",
        ),
        (
            "quality_assessment",
            "QUALITY_NOT_LINKED_TO_RESOLVED_SNAPSHOT",
        ),
    ],
)
def test_supporting_reference_without_snapshot(
    practice_case,
    kind,
    expected_code,
):

    case = practice_case()

    _, _, snapshot, _ = case

    evidence = resolve(
        case,
        [make_reference(snapshot, kind)],
    )

    assert evidence.snapshots == ()

    assert len(evidence.unavailable_evidence) == 1

    assert (
        evidence.unavailable_evidence[0].reason_code
        == expected_code
    )


def test_missing_attempt_evidence(practice_case):

    _, store, snapshot, request = practice_case()

    request = request.model_copy(
        update={
            "attempt_ids": (
                snapshot.attempt_id,
                "missing-attempt",
            ),
        }
    )

    bundle = make_bundle(
        request,
        [make_reference(snapshot)],
    )

    evidence = assemble_report_evidence(
        request,
        bundle,
        store,
    )

    assert len(evidence.snapshots) == 1

    assert (
        "PRACTICE_ATTEMPT_EVIDENCE_MISSING"
        in evidence.caveats
    )


# --------------------------------------------------
# 4. Scope validation
# --------------------------------------------------


def test_request_bundle_session_mismatch(practice_case):

    _, store, _, request = practice_case()

    bundle = EvidenceBundle(
        session_id="different-session",
        attempt_ids=request.attempt_ids,
        references=(),
    )

    with pytest.raises(
        EvidenceResolutionError,
        match="REPORT_BUNDLE_SESSION_MISMATCH",
    ):

        assemble_report_evidence(
            request,
            bundle,
            store,
        )


def test_request_bundle_attempt_mismatch(practice_case):

    _, store, _, request = practice_case()

    bundle = EvidenceBundle(
        session_id=request.session_id,
        attempt_ids=("different-attempt",),
        references=(),
    )

    with pytest.raises(
        EvidenceResolutionError,
        match="REPORT_BUNDLE_SCOPE_MISMATCH",
    ):

        assemble_report_evidence(
            request,
            bundle,
            store,
        )


def test_snapshot_reference_wrong_attempt(practice_case):

    _, store, snapshot, request = practice_case()

    request = request.model_copy(
        update={
            "attempt_ids": ("different-attempt",),
        }
    )

    reference = ReportEvidenceReference(
        evidence_ref=snapshot.snapshot_id,
        evidence_kind="practice_snapshot",
        session_id=request.session_id,
        attempt_ids=request.attempt_ids,
    )

    bundle = make_bundle(request, [reference])

    with pytest.raises(
        EvidenceResolutionError,
        match="EVIDENCE_ATTEMPT_SCOPE_MISMATCH",
    ):

        assemble_report_evidence(
            request,
            bundle,
            store,
        )


def test_other_session_snapshot_not_exposed(practice_case):

    _, store, snapshot, request = practice_case()

    request = request.model_copy(
        update={
            "session_id": "different-session",
        }
    )

    reference = ReportEvidenceReference(
        evidence_ref=snapshot.snapshot_id,
        evidence_kind="practice_snapshot",
        session_id=request.session_id,
        attempt_ids=request.attempt_ids,
    )

    evidence = assemble_report_evidence(
        request,
        make_bundle(request, [reference]),
        store,
    )

    assert evidence.snapshots == ()

    assert (
        evidence.unavailable_evidence[0].reason_code
        == "PRACTICE_SNAPSHOT_NOT_FOUND"
    )


# --------------------------------------------------
# 5. Evidence provenance and limitations
# --------------------------------------------------


def test_synthetic_source_preserved(practice_case):

    case = practice_case()

    _, _, snapshot, _ = case

    evidence = resolve(
        case,
        [make_reference(snapshot)],
    )

    assert (
        evidence.snapshots[0].evidence_type
        == "synthetic_contract_fixture"
    )

    assert "SYNTHETIC_REPORT_ONLY" in evidence.caveats


def test_contact_and_ability_limitations(practice_case):

    case = practice_case()

    _, _, snapshot, _ = case

    evidence = resolve(
        case,
        [make_reference(snapshot)],
    )

    required = {
        "PHYSICAL_CONTACT_NOT_VERIFIED",
        "ABILITY_IMPROVEMENT_NOT_ESTABLISHED",
        "CAUSAL_EFFECT_NOT_ESTABLISHED",
        "CAMERA_PROVISIONAL_INPUT",
        "ORIGINAL_APPLICATION_ACK_NOT_RESOLVED",
    }

    assert required.issubset(evidence.caveats)

    assert evidence.snapshots[0].contact_verified is False


def test_observation_exclusion_preserved(practice_case):

    case = practice_case("mixed")

    _, _, snapshot, _ = case

    evidence = resolve(
        case,
        [make_reference(snapshot)],
    )

    assert (
        "OBSERVATION_EXCLUSIONS_PRESENT"
        in evidence.caveats
    )

    assert (
        evidence.snapshots[0].metrics.excluded_note_count
        == 1
    )


def test_unavailable_metrics_preserved(practice_case):

    case = practice_case()

    _, _, snapshot, _ = case

    evidence = resolve(
        case,
        [make_reference(snapshot)],
    )

    assert (
        "UNAVAILABLE_METRICS_PRESENT"
        in evidence.caveats
    )

    unavailable = {
        item.metric_name: item.reason_code
        for item in evidence.snapshots[0].unavailable_metrics
    }

    assert unavailable["duration_mae_ms"] == (
        "PRESS_RELEASE_NOT_DEFINED"
    )


# --------------------------------------------------
# 6. External evidence limitations
# --------------------------------------------------


@pytest.mark.parametrize(
    "kind",
    [
        "intervention_record",
        "application_ack",
        "execution_failure",
        "recommendation",
    ],
)
def test_unconnected_external_evidence(
    practice_case,
    kind,
):

    case = practice_case()

    _, _, snapshot, _ = case

    reference = make_reference(
        snapshot,
        kind,
        ref=f"external-{kind}",
    )

    evidence = resolve(
        case,
        [
            make_reference(snapshot),
            reference,
        ],
    )

    assert len(evidence.snapshots) == 1

    assert len(evidence.unavailable_evidence) == 1

    assert (
        evidence.unavailable_evidence[0].reason_code
        == "EXTERNAL_EVIDENCE_RESOLVER_NOT_CONNECTED"
    )

    assert (
        "REPORT_EVIDENCE_INCOMPLETE"
        in evidence.caveats
    )


def test_comparison_store_not_provided(practice_case):

    case = practice_case()

    _, _, snapshot, _ = case

    reference = make_reference(
        snapshot,
        "comparability_report",
        ref="comparison-001",
    )

    evidence = resolve(
        case,
        [reference],
    )

    assert evidence.comparisons == ()

    assert (
        evidence.unavailable_evidence[0].reason_code
        == "COMPARISON_STORE_NOT_PROVIDED"
    )


def test_comparison_record_not_found(
    practice_case,
    tmp_path,
):

    _, store, snapshot, request = practice_case()

    comparison_store = ComparisonStore(
        tmp_path / "comparison_records.jsonl"
    )

    reference = make_reference(
        snapshot,
        "comparability_report",
        ref="missing-comparison",
    )

    evidence = assemble_report_evidence(
        request,
        make_bundle(request, [reference]),
        store,
        comparison_store,
    )

    assert evidence.comparisons == ()

    assert (
        evidence.unavailable_evidence[0].reason_code
        == "COMPARISON_RECORD_NOT_FOUND"
    )


# --------------------------------------------------
# 7. Original evidence integrity
# --------------------------------------------------


def test_missing_linked_alignment(
    practice_case,
    monkeypatch,
):

    case = practice_case()

    _, store, snapshot, _ = case

    monkeypatch.setattr(
        store,
        "get_alignment",
        lambda *args, **kwargs: None,
    )

    with pytest.raises(
        EvidenceResolutionError,
        match="SNAPSHOT_ALIGNMENT_NOT_FOUND",
    ):

        resolve(case, [make_reference(snapshot)])


def test_missing_linked_quality(
    practice_case,
    monkeypatch,
):

    case = practice_case()

    _, store, snapshot, _ = case

    monkeypatch.setattr(
        store,
        "get_quality",
        lambda *args, **kwargs: None,
    )

    with pytest.raises(
        EvidenceResolutionError,
        match="SNAPSHOT_QUALITY_NOT_FOUND",
    ):

        resolve(case, [make_reference(snapshot)])


def test_modified_metric_binding_rejected(
    practice_case,
    monkeypatch,
):

    case = practice_case()

    _, store, snapshot, _ = case

    bindings = list(snapshot.metric_evidence)

    index = next(
        i
        for i, binding in enumerate(bindings)
        if binding.metric_name == "matched_note_ratio"
    )

    original = bindings[index]

    bindings[index] = original.model_copy(
        update={
            "denominator": original.denominator + 1,
        }
    )

    modified = snapshot.model_copy(
        update={
            "metric_evidence": tuple(bindings),
        }
    )

    monkeypatch.setattr(
        store,
        "get_snapshot",
        lambda *args, **kwargs: modified,
    )

    with pytest.raises(
        ValueError,
        match="STORED_METRIC_BINDING_MISMATCH",
    ):

        resolve(case, [make_reference(snapshot)])


def test_corrupted_practice_storage(practice_case):

    case = practice_case()

    _, store, snapshot, _ = case

    store.path.write_text(
        "invalid-json\n",
        encoding="utf-8",
    )

    with pytest.raises(StorageError):

        resolve(case, [make_reference(snapshot)])


def test_practice_storage_remains_unchanged(practice_case):

    case = practice_case("mixed")

    _, store, snapshot, _ = case

    original = store.path.read_bytes()

    resolve(
        case,
        [
            make_reference(snapshot),
            make_reference(snapshot, "alignment_result"),
            make_reference(snapshot, "quality_assessment"),
        ],
    )

    assert store.path.read_bytes() == original


def test_deterministic_evidence_resolution(practice_case):

    case = practice_case()

    _, _, snapshot, _ = case

    references = [make_reference(snapshot)]

    first = resolve(case, references)
    second = resolve(case, references)

    assert first == second


# --------------------------------------------------
# 8. B-06 comparison evidence integration
# --------------------------------------------------


@pytest.fixture
def comparison_case(practice_case, tmp_path):

    prepared, practice_store, before, _ = practice_case()

    after_context = prepared.context.model_copy(
        update={
            "attempt_id": "report-attempt-002",
            "clock_id": "report-clock-002",
        },
        deep=True,
    )

    alignment_request = (
        prepared.request.alignment_request.model_copy(
            deep=True
        )
    )

    batch = alignment_request.virtual_inputs

    events = [
        event.model_copy(
            update={
                "event_id": f"report-event-{index}",
                "candidate_id": f"report-tap-{index}",
                "attempt_id": after_context.attempt_id,
                "clock_id": after_context.clock_id,
            }
        )
        for index, event in enumerate(
            batch.events,
            start=1,
        )
    ]

    batch = batch.model_copy(
        update={
            "attempt_id": after_context.attempt_id,
            "clock_id": after_context.clock_id,
            "events": events,
        }
    )

    quality = alignment_request.quality.model_copy(
        update={
            "quality_id": "report-quality-002",
            "attempt_id": after_context.attempt_id,
            "clock_id": after_context.clock_id,
        }
    )

    alignment_request = alignment_request.model_copy(
        update={
            "alignment_id": "report-alignment-002",
            "virtual_inputs": batch,
            "quality": quality,
        }
    )

    after_request = prepared.request.model_copy(
        update={
            "alignment_request": alignment_request,
            "snapshot_id": "report-snapshot-002",
            "state_version": before.state_version + 1,
            "actual_config_ref": "report-config-002",
            "previous_snapshot_ref": before.snapshot_id,
            "intervention_refs": [
                "report-intervention-001"
            ],
        }
    )

    after_result = run_b03(
        after_request,
        after_context,
        practice_store,
    )

    assert after_result.status == "success"
    assert after_result.data is not None

    after = after_result.data.snapshot

    # Synthetic intervention evidence only.
    # Not a real application acknowledgement.

    intervention = InterventionEvidence(
        intervention_id="report-intervention-001",
        command_ref="report-command-001",
        session_id=before.session_id,
        baseline_snapshot_ref=before.snapshot_id,
        lifecycle="applied",
        effective_attempt_ref=after.attempt_id,
        actual_config=after.actual_config,
        actual_config_ref=after.actual_config_ref,
        applied_at_ms=after.start_ms,
        applied_clock_id=after.clock_id,
        review_declaration_ref=None,
        reconciliation_reason=None,
        evidence_refs=("report-command-001",),
    )

    b06_request = B06Request(
        comparison_id="report-comparison-001",
        review_event_id="report-review-event-001",
        before_snapshot_ref=before.snapshot_id,
        after_snapshot_ref=after.snapshot_id,
        intervention=intervention,
        review=None,
        policy=ComparisonPolicy(
            policy_version="report-comparison-policy.v1",
            min_evaluable_notes=2,
            min_timing_samples=2,
            max_excluded_note_ratio=0.5,
            max_timing_excluded_ratio=0.5,
        ),
    )

    context = B06Context(
        session_id=before.session_id,
        command_epoch=after.command_epoch,
    )

    comparison_store = ComparisonStore(
        tmp_path / "comparison_records.jsonl"
    )

    result = run_b06(
        b06_request,
        context,
        practice_store,
        lambda: B06ExecutionState(
            session_id=context.session_id,
            command_epoch=context.command_epoch,
            cancelled=False,
            session_ended=False,
        ),
        comparison_store,
    )

    assert result.status == "success"
    assert result.data is not None

    assert result.data.intervention_comparison is not None

    request = ReportRequest(
        report_id="report-comparison-test",
        session_id=before.session_id,
        attempt_ids=(
            before.attempt_id,
            after.attempt_id,
        ),
        purpose="개입 전후 비교 확인",
    )

    return (
        practice_store,
        comparison_store,
        before,
        after,
        result.data,
        request,
    )


def make_comparison_reference(
    result,
    request,
    kind="comparability_report",
):

    return ReportEvidenceReference(
        evidence_ref=result.comparison_id,
        evidence_kind=kind,
        session_id=request.session_id,
        attempt_ids=request.attempt_ids,
    )


def test_resolve_comparison_report(comparison_case):

    store, comparison_store, before, after, result, request = (
        comparison_case
    )

    references = [
        make_reference(before),
        make_reference(after),
        make_comparison_reference(result, request),
    ]

    evidence = assemble_report_evidence(
        request,
        make_bundle(request, references),
        store,
        comparison_store,
    )

    assert evidence.snapshots == (before, after)

    assert evidence.comparisons == (result,)

    assert len(evidence.resolved_references) == 3

    assert evidence.unavailable_evidence == ()


def test_resolve_intervention_comparison(comparison_case):

    store, comparison_store, before, after, result, request = (
        comparison_case
    )

    references = [
        make_reference(before),
        make_reference(after),
        make_comparison_reference(
            result,
            request,
            "intervention_comparison",
        ),
    ]

    evidence = assemble_report_evidence(
        request,
        make_bundle(request, references),
        store,
        comparison_store,
    )

    assert len(evidence.comparisons) == 1

    assert (
        evidence.comparisons[0].intervention_comparison
        == result.intervention_comparison
    )


def test_comparison_reference_deduplication(comparison_case):

    store, comparison_store, before, after, result, request = (
        comparison_case
    )

    references = [
        make_reference(before),
        make_reference(after),
        make_comparison_reference(result, request),
        make_comparison_reference(
            result,
            request,
            "intervention_comparison",
        ),
    ]

    evidence = assemble_report_evidence(
        request,
        make_bundle(request, references),
        store,
        comparison_store,
    )

    assert len(evidence.comparisons) == 1

    assert len(evidence.resolved_references) == 4


def test_comparison_requires_both_snapshots(comparison_case):

    store, comparison_store, before, _, result, request = (
        comparison_case
    )

    references = [
        make_reference(before),
        make_comparison_reference(result, request),
    ]

    with pytest.raises(
        EvidenceResolutionError,
        match="COMPARISON_SNAPSHOT_NOT_RESOLVED",
    ):

        assemble_report_evidence(
            request,
            make_bundle(request, references),
            store,
            comparison_store,
        )


def test_comparison_wrong_attempt_scope(comparison_case):

    store, comparison_store, before, after, result, request = (
        comparison_case
    )

    reference = ReportEvidenceReference(
        evidence_ref=result.comparison_id,
        evidence_kind="comparability_report",
        session_id=request.session_id,
        attempt_ids=(before.attempt_id,),
    )

    references = [
        make_reference(before),
        make_reference(after),
        reference,
    ]

    with pytest.raises(
        EvidenceResolutionError,
        match="EVIDENCE_ATTEMPT_SCOPE_MISMATCH",
    ):

        assemble_report_evidence(
            request,
            make_bundle(request, references),
            store,
            comparison_store,
        )


def test_comparison_storage_unchanged(comparison_case):

    store, comparison_store, before, after, result, request = (
        comparison_case
    )

    original_practice = store.path.read_bytes()

    original_comparison = comparison_store.path.read_bytes()

    references = [
        make_reference(before),
        make_reference(after),
        make_comparison_reference(result, request),
    ]

    assemble_report_evidence(
        request,
        make_bundle(request, references),
        store,
        comparison_store,
    )

    assert store.path.read_bytes() == original_practice

    assert (
        comparison_store.path.read_bytes()
        == original_comparison
    )


def test_comparison_does_not_prove_application_ack(
    comparison_case,
):

    store, comparison_store, before, after, result, request = (
        comparison_case
    )

    references = [
        make_reference(before),
        make_reference(after),
        make_comparison_reference(result, request),
    ]

    evidence = assemble_report_evidence(
        request,
        make_bundle(request, references),
        store,
        comparison_store,
    )

    assert (
        "ORIGINAL_APPLICATION_ACK_NOT_RESOLVED"
        in evidence.caveats
    )

    assert all(
        ref.evidence_kind != "application_ack"
        for ref in evidence.resolved_references
    )
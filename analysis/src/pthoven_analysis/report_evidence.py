"""Resolve and validate original evidence for B-07 reports."""

from __future__ import annotations

from .contracts import (
    AlignmentResult,
    FrozenContract,
    PracticeSnapshot,
    QualityAssessment,
    Text,
)

from .storage import (
    PracticeRecord,
    PracticeStore,
    StorageError,
)

from .comparison_storage import ComparisonStore

from .b06 import B06Result

from .snapshot import (
    compute_supported_metrics,
    mark_unavailable_metrics,
    bind_metric_evidence,
)

from .report_contracts import (
    EvidenceBundle,
    EvidenceKind,
    ReportEvidenceReference,
    ReportRequest,
)


# --------------------------------------------------
# 1. Internal evidence resolution contracts
# --------------------------------------------------


class EvidenceResolutionError(ValueError):
    """Invalid report evidence or report scope."""


class UnavailableReportEvidence(FrozenContract):

    evidence_ref: Text

    evidence_kind: EvidenceKind

    attempt_ids: tuple[Text, ...]

    reason_code: Text


class AssembledReportEvidence(FrozenContract):
    """
    Internal resolved evidence.

    The original records remain in their respective stores.
    This model does not generate new observations or metrics.
    """

    session_id: Text

    attempt_ids: tuple[Text, ...]

    snapshots: tuple[PracticeSnapshot, ...]

    alignments: tuple[AlignmentResult, ...]

    quality_assessments: tuple[QualityAssessment, ...]

    comparisons: tuple[B06Result, ...]

    resolved_references: tuple[
        ReportEvidenceReference, ...
    ]

    unavailable_evidence: tuple[
        UnavailableReportEvidence, ...
    ]

    caveats: tuple[Text, ...]


# --------------------------------------------------
# 2. Shared scope validation
# --------------------------------------------------


def _validate_reference_scope(
    reference: ReportEvidenceReference,
    *,
    session_id: str,
    attempt_ids: tuple[str, ...],
) -> None:

    if reference.session_id != session_id:

        raise EvidenceResolutionError(
            "EVIDENCE_SESSION_MISMATCH"
        )

    if set(reference.attempt_ids) != set(attempt_ids):

        raise EvidenceResolutionError(
            "EVIDENCE_ATTEMPT_SCOPE_MISMATCH"
        )


# --------------------------------------------------
# 3. Validate stored practice evidence
# --------------------------------------------------


def _load_practice_record(
    snapshot: PracticeSnapshot,
    store: PracticeStore,
) -> PracticeRecord:

    alignment = store.get_alignment(
        snapshot.alignment_ref,
        session_id=snapshot.session_id,
    )

    quality = store.get_quality(
        snapshot.quality_ref,
        session_id=snapshot.session_id,
    )

    if alignment is None:

        raise EvidenceResolutionError(
            "SNAPSHOT_ALIGNMENT_NOT_FOUND"
        )

    if quality is None:

        raise EvidenceResolutionError(
            "SNAPSHOT_QUALITY_NOT_FOUND"
        )

    record = PracticeRecord(
        schema_version="practice-record.v1",

        snapshot=snapshot,

        alignment=alignment,

        quality=quality,
    )

    # Recheck the stored metric bindings using the
    # existing S-08 functions, without changing values.

    computation = compute_supported_metrics(
        record.alignment
    )

    unavailable = mark_unavailable_metrics(
        computation,
        record.alignment,
    )

    expected_bindings = bind_metric_evidence(
        computation,
        record.alignment,
        unavailable,
        actual_config_ref=(
            snapshot.actual_config_ref
        ),
    )

    if snapshot.metric_evidence != expected_bindings:

        raise EvidenceResolutionError(
            "STORED_METRIC_BINDING_MISMATCH"
        )

    expected_unavailable = {

        (
            item.metric_name,
            item.reason_code,
            item.input_source,
            tuple(sorted(set(item.evidence_refs))),
        )

        for item in unavailable
    }

    stored_unavailable = {

        (
            item.metric_name,
            item.reason_code,
            item.input_source,
            tuple(sorted(set(item.evidence_refs))),
        )

        for item in snapshot.unavailable_metrics
    }

    if expected_unavailable != stored_unavailable:

        raise EvidenceResolutionError(
            "STORED_UNAVAILABLE_METRIC_MISMATCH"
        )

    if set(snapshot.observation_reason_codes) != set(
        quality.reason_codes
    ):

        raise EvidenceResolutionError(
            "STORED_OBSERVATION_REASON_MISMATCH"
        )

    return record


# --------------------------------------------------
# 4. Validate comparison references
# --------------------------------------------------


def _validate_comparison_scope(
    result: B06Result,
    reference: ReportEvidenceReference,
    snapshots_by_id: dict[str, PracticeSnapshot],
    request: ReportRequest,
) -> None:

    report = result.comparability_report

    if result.comparison_id != reference.evidence_ref:

        raise EvidenceResolutionError(
            "COMPARISON_REFERENCE_MISMATCH"
        )

    if report.session_id != request.session_id:

        raise EvidenceResolutionError(
            "COMPARISON_SESSION_MISMATCH"
        )

    actual_attempt_ids = (
        report.before_attempt_id,
        report.after_attempt_id,
    )

    _validate_reference_scope(
        reference,
        session_id=report.session_id,
        attempt_ids=actual_attempt_ids,
    )

    if not set(actual_attempt_ids).issubset(
        request.attempt_ids
    ):

        raise EvidenceResolutionError(
            "COMPARISON_OUTSIDE_REPORT_SCOPE"
        )

    before = snapshots_by_id.get(
        report.before_snapshot_ref
    )

    after = snapshots_by_id.get(
        report.after_snapshot_ref
    )

    if before is None or after is None:

        raise EvidenceResolutionError(
            "COMPARISON_SNAPSHOT_NOT_RESOLVED"
        )

    if (
        before.attempt_id != report.before_attempt_id

        or after.attempt_id != report.after_attempt_id
    ):

        raise EvidenceResolutionError(
            "COMPARISON_ATTEMPT_MISMATCH"
        )

    if (
        before.session_id != report.session_id

        or after.session_id != report.session_id
    ):

        raise EvidenceResolutionError(
            "COMPARISON_SNAPSHOT_SESSION_MISMATCH"
        )

    if before.state_version >= after.state_version:

        raise EvidenceResolutionError(
            "COMPARISON_STATE_VERSION_MISMATCH"
        )

    event = result.reassessment_event

    if event.state_version != after.state_version:

        raise EvidenceResolutionError(
            "COMPARISON_EVENT_STATE_VERSION_MISMATCH"
        )

    if report.exercise_ref is not None:

        if (
            before.exercise_ref != report.exercise_ref

            or after.exercise_ref != report.exercise_ref
        ):

            raise EvidenceResolutionError(
                "COMPARISON_EXERCISE_MISMATCH"
            )


# --------------------------------------------------
# 5. S-18: Assemble report evidence
# --------------------------------------------------


def assemble_report_evidence(
    request: ReportRequest,
    evidence_bundle: EvidenceBundle,
    practice_store: PracticeStore,
    comparison_store: ComparisonStore | None = None,
) -> AssembledReportEvidence:
    """
    Resolve only explicitly allowed evidence references.

    Missing evidence remains unavailable.
    Invalid or inconsistent records are not treated
    as verified facts.

    This function performs no report delivery,
    coaching execution or new metric estimation.
    """

    request = ReportRequest.model_validate(
        request.model_dump()
    )

    evidence_bundle = EvidenceBundle.model_validate(
        evidence_bundle.model_dump()
    )

    if request.session_id != evidence_bundle.session_id:

        raise EvidenceResolutionError(
            "REPORT_BUNDLE_SESSION_MISMATCH"
        )

    if set(request.attempt_ids) != set(
        evidence_bundle.attempt_ids
    ):

        raise EvidenceResolutionError(
            "REPORT_BUNDLE_SCOPE_MISMATCH"
        )

    snapshots_by_id = {}

    alignments_by_id = {}

    quality_by_id = {}

    comparisons_by_id = {}

    resolved = []

    unavailable = []

    caveats = {
        "PHYSICAL_CONTACT_NOT_VERIFIED",
        "ABILITY_IMPROVEMENT_NOT_ESTABLISHED",
        "CAUSAL_EFFECT_NOT_ESTABLISHED",
    }

    references = evidence_bundle.references

    def mark_unavailable(
        reference: ReportEvidenceReference,
        reason_code: str,
    ):

        unavailable.append(
            UnavailableReportEvidence(

                evidence_ref=reference.evidence_ref,

                evidence_kind=reference.evidence_kind,

                attempt_ids=reference.attempt_ids,

                reason_code=reason_code,
            )
        )

    # --------------------------------------------------
    # Pass 1: Resolve practice snapshots
    # --------------------------------------------------

    for reference in references:

        if reference.evidence_kind != (
            "practice_snapshot"
        ):

            continue

        snapshot = practice_store.get_snapshot(
            reference.evidence_ref,
            session_id=request.session_id,
        )

        if snapshot is None:

            mark_unavailable(
                reference,
                "PRACTICE_SNAPSHOT_NOT_FOUND",
            )

            continue

        _validate_reference_scope(
            reference,
            session_id=snapshot.session_id,
            attempt_ids=(snapshot.attempt_id,),
        )

        if snapshot.attempt_id not in request.attempt_ids:

            raise EvidenceResolutionError(
                "SNAPSHOT_OUTSIDE_REPORT_SCOPE"
            )

        record = _load_practice_record(
            snapshot,
            practice_store,
        )

        snapshots_by_id[snapshot.snapshot_id] = snapshot

        alignments_by_id[
            record.alignment.alignment_id
        ] = record.alignment

        quality_by_id[
            record.quality.quality_id
        ] = record.quality

        resolved.append(reference)

        if snapshot.evidence_type is None:

            caveats.add(
                "EVIDENCE_TYPE_UNSPECIFIED"
            )

        elif snapshot.evidence_type == (
            "synthetic_contract_fixture"
        ):

            caveats.add(
                "SYNTHETIC_REPORT_ONLY"
            )

        elif snapshot.evidence_type == "replay":

            caveats.add(
                "REPLAY_PROVENANCE_UNVERIFIED"
            )

        if snapshot.input_source == "camera_pose":

            caveats.add(
                "CAMERA_PROVISIONAL_INPUT"
            )

        if snapshot.metrics.excluded_note_count > 0:

            caveats.add(
                "OBSERVATION_EXCLUSIONS_PRESENT"
            )

        if snapshot.unavailable_metrics:

            caveats.add(
                "UNAVAILABLE_METRICS_PRESENT"
            )

    # --------------------------------------------------
    # Pass 2: Resolve explicitly requested supporting
    # alignment and quality references
    # --------------------------------------------------

    for reference in references:

        if reference.evidence_kind == "alignment_result":

            alignment = alignments_by_id.get(
                reference.evidence_ref
            )

            if alignment is None:

                mark_unavailable(
                    reference,
                    "ALIGNMENT_NOT_LINKED_TO_RESOLVED_SNAPSHOT",
                )

                continue

            _validate_reference_scope(
                reference,
                session_id=alignment.session_id,
                attempt_ids=(alignment.attempt_id,),
            )

            resolved.append(reference)

        elif reference.evidence_kind == "quality_assessment":

            quality = quality_by_id.get(
                reference.evidence_ref
            )

            if quality is None:

                mark_unavailable(
                    reference,
                    "QUALITY_NOT_LINKED_TO_RESOLVED_SNAPSHOT",
                )

                continue

            linked_attempts = tuple(sorted({

                snapshot.attempt_id

                for snapshot in snapshots_by_id.values()

                if snapshot.quality_ref
                == quality.quality_id

            }))

            _validate_reference_scope(
                reference,
                session_id=quality.session_id,
                attempt_ids=linked_attempts,
            )

            resolved.append(reference)

    # --------------------------------------------------
    # Pass 3: Resolve comparison records
    # --------------------------------------------------

    for reference in references:

        if reference.evidence_kind not in (
            "comparability_report",
            "intervention_comparison",
        ):

            continue

        if comparison_store is None:

            mark_unavailable(
                reference,
                "COMPARISON_STORE_NOT_PROVIDED",
            )

            continue

        result = comparison_store.get_result(
            reference.evidence_ref,
            session_id=request.session_id,
        )

        if result is None:

            mark_unavailable(
                reference,
                "COMPARISON_RECORD_NOT_FOUND",
            )

            continue

        _validate_comparison_scope(
            result,
            reference,
            snapshots_by_id,
            request,
        )

        if (
            reference.evidence_kind
            == "intervention_comparison"

            and result.intervention_comparison is None
        ):

            mark_unavailable(
                reference,
                "INTERVENTION_COMPARISON_UNAVAILABLE",
            )

            continue

        comparisons_by_id[
            result.comparison_id
        ] = result

        resolved.append(reference)

        caveats.update(
            result.comparability_report.caveats
        )

        if result.intervention_comparison is not None:

            caveats.update(
                result.intervention_comparison.limitations
            )

    # --------------------------------------------------
    # Pass 4: Unsupported external evidence
    # --------------------------------------------------

    supported_kinds = {
        "practice_snapshot",
        "alignment_result",
        "quality_assessment",
        "comparability_report",
        "intervention_comparison",
    }

    for reference in references:

        if reference.evidence_kind in supported_kinds:

            continue

        mark_unavailable(
            reference,
            "EXTERNAL_EVIDENCE_RESOLVER_NOT_CONNECTED",
        )

    # --------------------------------------------------
    # Pass 5: Preserve missing information
    # --------------------------------------------------

    resolved_attempts = {

        snapshot.attempt_id

        for snapshot in snapshots_by_id.values()
    }

    missing_attempts = (
        set(request.attempt_ids)
        - resolved_attempts
    )

    if missing_attempts:

        caveats.add(
            "PRACTICE_ATTEMPT_EVIDENCE_MISSING"
        )

    if not snapshots_by_id:

        caveats.add(
            "NO_RESOLVED_PRACTICE_EVIDENCE"
        )

    if not comparisons_by_id:

        caveats.add(
            "NO_RESOLVED_COMPARISON_EVIDENCE"
        )

    if unavailable:

        caveats.add(
            "REPORT_EVIDENCE_INCOMPLETE"
        )

    # A stored comparison is not an original client ACK.

    caveats.add(
        "ORIGINAL_APPLICATION_ACK_NOT_RESOLVED"
    )

    return AssembledReportEvidence(

        session_id=request.session_id,

        attempt_ids=request.attempt_ids,

        snapshots=tuple(
            sorted(
                snapshots_by_id.values(),
                key=lambda item: item.state_version,
            )
        ),

        alignments=tuple(
            alignments_by_id[key]
            for key in sorted(alignments_by_id)
        ),

        quality_assessments=tuple(
            quality_by_id[key]
            for key in sorted(quality_by_id)
        ),

        comparisons=tuple(
            comparisons_by_id[key]
            for key in sorted(comparisons_by_id)
        ),

        resolved_references=tuple(resolved),

        unavailable_evidence=tuple(unavailable),

        caveats=tuple(sorted(caveats)),
    )
"""S-08: deterministic practice snapshot construction."""

from __future__ import annotations

import math
from .alignment import _validate_quality_context

from .contracts import (
    AlignmentResult,
    AttemptContext,
    Diagnostic,
    FrozenMetricDenominators,
    FrozenPracticeConfig,
    FrozenPracticeMetrics,
    FrozenTimingPolicy,
    FrozenUnavailableMetric,
    MetricComputation,
    MetricDenominators,
    MetricEvidence,
    MetricUnavailable,
    NodeResult,
    PracticeMetrics,
    PracticeSnapshot,
    SnapshotRequest,
)


METRIC_FORMULA_VERSION = "practice-metrics.v1"


# --------------------------------------------------
# Step 1: Compute supported metrics
# --------------------------------------------------

def compute_supported_metrics(
    alignment: AlignmentResult,
) -> MetricComputation:
    """
    Compute supported practice metrics from S-07 evidence.

    Unknown targets are excluded from the note ratio.
    Only validated timing samples are used for timing MAE.
    """

    # Revalidate mutable input models at the boundary.
    alignment = AlignmentResult.model_validate(
        alignment.model_dump()
    )

    matched_ratio = None

    if alignment.evaluable_count > 0:

        matched_ratio = (
            alignment.matched
            / alignment.evaluable_count
        )

    timing_sample_count = len(
        alignment.timing_samples
    )

    timing_mae_ms = None

    # Confirm that timing samples agree with
    # their original aligned note and event.
    matched_pairs = {
        pair.event.event_id: pair
        for pair in alignment.pairs
        if (
            pair.classification == "matched"
            and pair.event is not None
            and pair.target is not None
        )
    }

    for sample in alignment.timing_samples:

        pair = matched_pairs.get(sample.event_id)

        if pair is None:
            raise ValueError("INVALID_TIMING_EVIDENCE")

        if (
            sample.note_id != pair.target.note_id
            or sample.note_index != pair.target.note_index
            or sample.expected_onset_ms
            != pair.target.expected_onset_ms
            or sample.observed_onset_ms != pair.event.t_ms
            or sample.emitted_ms != pair.event.emitted_ms
        ):
            raise ValueError("TIMING_EVIDENCE_MISMATCH")

        if sample.clock_id != alignment.clock_id:
            raise ValueError("CLOCK_MISMATCH")

        if sample.input_source != alignment.input_source:
            raise ValueError("INPUT_SOURCE_MISMATCH")

        expected_error = (
            sample.observed_onset_ms
            - sample.expected_onset_ms
            - alignment.timing_policy.offset_ms
        )

        if (
            sample.signed_error_ms != expected_error
            or sample.absolute_error_ms != abs(expected_error)
        ):
            raise ValueError("TIMING_ERROR_MISMATCH")

    if timing_sample_count > 0:

        timing_mae_ms = math.fsum(
            sample.absolute_error_ms
            for sample in alignment.timing_samples
        ) / timing_sample_count

    metrics = PracticeMetrics(

        evaluable_note_count=alignment.evaluable_count,
        excluded_note_count=alignment.excluded_count,

        matched_note_count=alignment.matched,
        wrong_note_count=alignment.wrong,
        missed_note_count=alignment.missed,
        extra_note_count=alignment.extra,
        unknown_note_count=alignment.unknown,

        matched_note_ratio=matched_ratio,

        timing_mae_ms=timing_mae_ms,
        timing_sample_count=timing_sample_count,

        duration_mae_ms=None,
    )

    denominators = MetricDenominators(

        expected_note_count=(
            alignment.evaluable_count
            + alignment.excluded_count
        ),

        evaluable_note_count=alignment.evaluable_count,
        excluded_note_count=alignment.excluded_count,

        timing_sample_count=timing_sample_count,

        duration_sample_count=0,
    )

    return MetricComputation(

        alignment_ref=alignment.alignment_id,

        input_source=alignment.input_source,

        formula_version=METRIC_FORMULA_VERSION,

        timing_policy=alignment.timing_policy,

        metrics=metrics,
        denominators=denominators,

    ).model_copy(deep=True)


# --------------------------------------------------
# Step 2: Mark unavailable metrics
# --------------------------------------------------

def mark_unavailable_metrics(
    computation: MetricComputation,
    alignment: AlignmentResult,
) -> list[MetricUnavailable]:
    """
    Explain unavailable metrics without replacing
    missing values with zero.
    """

    if computation.alignment_ref != alignment.alignment_id:
        raise ValueError("ALIGNMENT_REFERENCE_MISMATCH")

    if computation.input_source != alignment.input_source:
        raise ValueError("INPUT_SOURCE_MISMATCH")

    expected = compute_supported_metrics(alignment)

    if computation != expected:
        raise ValueError("METRIC_EVIDENCE_MISMATCH")

    metrics = computation.metrics

    unavailable = []

    evidence_refs = sorted({
        alignment.alignment_id,
        alignment.quality_ref,
    })

    def add_unavailable(metric_name, reason_code):

        unavailable.append(
            MetricUnavailable(

                metric_name=metric_name,
                reason_code=reason_code,

                input_source=alignment.input_source,

                evidence_refs=evidence_refs.copy(),
            )
        )

    if metrics.matched_note_ratio is None:

        add_unavailable(
            "matched_note_ratio",
            "NO_EVALUABLE_NOTES",
        )

    if metrics.timing_mae_ms is None:

        reason = alignment.timing_unavailable_reason

        if reason is None:
            raise ValueError("MISSING_TIMING_REASON")

        add_unavailable(
            "timing_mae_ms",
            reason,
        )

    if metrics.duration_mae_ms is None:

        add_unavailable(
            "duration_mae_ms",
            "PRESS_RELEASE_NOT_DEFINED",
        )

    return unavailable


# --------------------------------------------------
# Step 3: Bind metric evidence
# --------------------------------------------------

def bind_metric_evidence(
    computation: MetricComputation,
    alignment: AlignmentResult,
    unavailable: list[MetricUnavailable],
    *,
    actual_config_ref: str,
) -> tuple[MetricEvidence, ...]:
    """
    Bind each metric to its original evidence.

    Preserve the denominator, unit, formula version,
    input source, and contributing note/event references.
    """

    expected = compute_supported_metrics(alignment)

    if computation != expected:
        raise ValueError("METRIC_EVIDENCE_MISMATCH")

    expected_unavailable = mark_unavailable_metrics(
        computation,
        alignment,
    )

    if unavailable != expected_unavailable:
        raise ValueError("UNAVAILABLE_METRIC_MISMATCH")

    unavailable_by_name = {
        item.metric_name: item
        for item in unavailable
    }

    common_refs = {
        alignment.alignment_id,
        alignment.quality_ref,
        actual_config_ref,
    }

    all_targets = [
        pair
        for pair in alignment.pairs
        if pair.target is not None
    ]

    evaluable_pairs = [
        pair
        for pair in all_targets
        if pair.classification in (
            "matched",
            "wrong",
            "missed",
        )
    ]

    unknown_pairs = [
        pair
        for pair in all_targets
        if pair.classification == "unknown"
    ]

    metrics = computation.metrics

    count_labels = {
        "matched_note_count": "matched",
        "wrong_note_count": "wrong",
        "missed_note_count": "missed",
        "extra_note_count": "extra",
        "unknown_note_count": "unknown",
    }

    bindings = []

    for name, value in metrics.model_dump().items():

        refs = set(common_refs)

        note_indices = set()
        event_ids = set()

        denominator = None
        excluded_count = None

        unit = "count"

        selected_pairs = []

        if name == "matched_note_ratio":

            unit = "ratio"

            denominator = metrics.evaluable_note_count
            excluded_count = metrics.excluded_note_count

            selected_pairs = all_targets

        elif name == "evaluable_note_count":

            denominator = (
                computation.denominators.expected_note_count
            )

            excluded_count = metrics.excluded_note_count

            selected_pairs = all_targets

        elif name == "excluded_note_count":

            denominator = (
                computation.denominators.expected_note_count
            )

            excluded_count = metrics.excluded_note_count

            selected_pairs = unknown_pairs

        elif name in count_labels:

            label = count_labels[name]

            selected_pairs = [
                pair
                for pair in alignment.pairs
                if pair.classification == label
            ]

            if label in ("matched", "wrong", "missed"):

                denominator = len(evaluable_pairs)

                excluded_count = len(unknown_pairs)

            elif label == "unknown":

                denominator = len(all_targets)

                excluded_count = len(unknown_pairs)

        elif name in (
            "timing_mae_ms",
            "timing_sample_count",
        ):

            unit = (
                "ms"
                if name == "timing_mae_ms"
                else "count"
            )

            denominator = metrics.timing_sample_count

            excluded_count = (
                len(all_targets)
                - metrics.timing_sample_count
            )

            for sample in alignment.timing_samples:

                note_indices.add(sample.note_index)
                event_ids.add(sample.event_id)

                refs.update(sample.evidence_refs)

            # Include exclusion evidence so a consumer
            # can inspect why other notes were omitted.
            for pair in all_targets:
                refs.update(pair.evidence_refs)

        elif name == "duration_mae_ms":

            unit = "ms"

            denominator = 0
            excluded_count = len(all_targets)

        else:

            raise ValueError("UNSUPPORTED_METRIC_NAME")

        for pair in selected_pairs:

            refs.update(pair.evidence_refs)

            if pair.target is not None:
                note_indices.add(pair.target.note_index)

            if pair.event is not None:
                event_ids.add(pair.event.event_id)

        reason = None

        if name in unavailable_by_name:

            item = unavailable_by_name[name]

            reason = item.reason_code

            refs.update(item.evidence_refs)

        bindings.append(
            MetricEvidence(

                metric_name=name,
                value=value,

                unit=unit,

                formula_version=computation.formula_version,

                input_source=alignment.input_source,

                denominator=denominator,
                excluded_count=excluded_count,

                alignment_ref=alignment.alignment_id,
                quality_ref=alignment.quality_ref,

                actual_config_ref=actual_config_ref,

                note_indices=tuple(sorted(note_indices)),

                event_ids=tuple(sorted(event_ids)),

                evidence_refs=tuple(sorted(refs)),

                unavailable_reason=reason,
            )
        )

    return tuple(bindings)


# --------------------------------------------------
# Snapshot input validation
# --------------------------------------------------

def _validate_snapshot_context(
    request: SnapshotRequest,
    context: AttemptContext,
) -> None:

    alignment = request.alignment
    quality = request.quality

    _validate_quality_context(quality, context)

    for field in (
        "session_id",
        "attempt_id",
        "exercise_ref",
        "clock_id",
        "input_source",
        "evidence_type",
        "command_epoch",
        "calibration_version",
        "geometry_version",
    ):

        if (
            getattr(alignment, field)
            != getattr(context, field)
        ):
            raise ValueError(
                f"ALIGNMENT_{field.upper()}_MISMATCH"
            )

    for field in (
        "session_id",
        "clock_id",
        "command_epoch",
        "calibration_version",
        "geometry_version",
    ):

        if (
            getattr(quality, field)
            != getattr(context, field)
        ):
            raise ValueError(
                f"QUALITY_{field.upper()}_MISMATCH"
            )

    if alignment.quality_ref != quality.quality_id:
        raise ValueError("QUALITY_REFERENCE_MISMATCH")

    if (
        quality.config_version
        != context.actual_config.config_version
    ):
        raise ValueError("QUALITY_CONFIG_MISMATCH")

    if request.actual_config != context.actual_config:
        raise ValueError("ACTUAL_CONFIG_MISMATCH")

    if alignment.actual_config != request.actual_config:
        raise ValueError("ALIGNMENT_CONFIG_MISMATCH")

    if request.previous_snapshot_ref == request.snapshot_id:
        raise ValueError("SELF_REFERENCING_SNAPSHOT")


# --------------------------------------------------
# Step 4: Freeze coach snapshot
# --------------------------------------------------

def freeze_coach_snapshot(
    request: SnapshotRequest,
    context: AttemptContext,
    computation: MetricComputation,
    unavailable: list[MetricUnavailable],
    bindings: tuple[MetricEvidence, ...],
) -> PracticeSnapshot:
    """
    Create an immutable snapshot at a coaching boundary.

    The execution layer provides snapshot identity,
    state version, and confirmed configuration references.
    """

    request = SnapshotRequest.model_validate(
        request.model_dump()
    )

    context = AttemptContext.model_validate(
        context.model_dump()
    )

    _validate_snapshot_context(
        request,
        context,
    )

    alignment = request.alignment
    quality = request.quality

    expected_bindings = bind_metric_evidence(
        computation,
        alignment,
        unavailable,
        actual_config_ref=request.actual_config_ref,
    )

    if bindings != expected_bindings:
        raise ValueError("METRIC_BINDING_MISMATCH")

    evidence_refs = {

        alignment.alignment_id,
        quality.quality_id,

        request.actual_config_ref,

        *alignment.evidence_refs,
        *request.intervention_refs,
    }

    if request.previous_snapshot_ref is not None:

        evidence_refs.add(
            request.previous_snapshot_ref
        )

    for binding in bindings:

        evidence_refs.update(
            binding.evidence_refs
        )

    for item in unavailable:

        evidence_refs.update(
            item.evidence_refs
        )

    return PracticeSnapshot(

        schema_version="practice-snapshot.v1",

        snapshot_id=request.snapshot_id,
        state_version=request.state_version,

        session_id=context.session_id,
        attempt_id=context.attempt_id,

        exercise_ref=context.exercise_ref,
        clock_id=context.clock_id,

        input_source=context.input_source,
        evidence_type=context.evidence_type,

        start_ms=context.start_ms,
        end_ms=context.end_ms,

        actual_config=FrozenPracticeConfig(
            **request.actual_config.model_dump()
        ),

        actual_config_ref=request.actual_config_ref,

        calibration_version=context.calibration_version,
        geometry_version=context.geometry_version,

        command_epoch=context.command_epoch,

        observation_status=quality.quality_state,

        observation_policy_version=quality.policy_version,

        observation_reason_codes=tuple(
            sorted(set(quality.reason_codes))
        ),

        contact_verified=False,

        metrics=FrozenPracticeMetrics(
            **computation.metrics.model_dump()
        ),

        denominators=FrozenMetricDenominators(
            **computation.denominators.model_dump()
        ),

        formula_version=computation.formula_version,

        alignment_policy_version=(
            alignment.alignment_policy_version
        ),

        timing_policy=FrozenTimingPolicy(
            **computation.timing_policy.model_dump()
        ),

        alignment_ref=alignment.alignment_id,
        quality_ref=quality.quality_id,

        metric_evidence=tuple(bindings),

        unavailable_metrics=tuple(
            FrozenUnavailableMetric(

                metric_name=item.metric_name,
                reason_code=item.reason_code,

                input_source=item.input_source,

                evidence_refs=tuple(
                    sorted(set(item.evidence_refs))
                ),
            )
            for item in unavailable
        ),

        previous_snapshot_ref=(
            request.previous_snapshot_ref
        ),

        intervention_refs=tuple(
            request.intervention_refs
        ),

        evidence_refs=tuple(
            sorted(evidence_refs)
        ),
    )


# --------------------------------------------------
# S-08 entry point
# --------------------------------------------------

def build_practice_snapshot(
    request: SnapshotRequest,
    context: AttemptContext,
) -> NodeResult[PracticeSnapshot]:
    """
    S-08 entry point.

    Build an immutable practice snapshot.
    Do not select coaching strategies or execute commands.
    """

    steps = (
        "compute_supported_metrics",
        "mark_unavailable_metrics",
        "bind_metric_evidence",
        "freeze_coach_snapshot",
    )

    diagnostics = {
        step: Diagnostic(
            status="skipped",
            reason="NOT_EXECUTED",
        )
        for step in steps
    }

    current_step = steps[0]

    try:

        # Revalidate incoming data.

        request = SnapshotRequest.model_validate(
            request.model_dump()
        )

        context = AttemptContext.model_validate(
            context.model_dump()
        )

        _validate_snapshot_context(
            request,
            context,
        )

        # Step 1: Compute metrics

        computation = compute_supported_metrics(
            request.alignment
        )

        diagnostics[current_step] = Diagnostic(
            status="success",
            count=len(
                computation.metrics.model_dump()
            ),
        )

        # Step 2: Mark unavailable metrics

        current_step = steps[1]

        unavailable = mark_unavailable_metrics(
            computation,
            request.alignment,
        )

        diagnostics[current_step] = Diagnostic(
            status="success",
            count=len(unavailable),
        )

        # Step 3: Bind metric evidence

        current_step = steps[2]

        bindings = bind_metric_evidence(
            computation,
            request.alignment,
            unavailable,
            actual_config_ref=(
                request.actual_config_ref
            ),
        )

        diagnostics[current_step] = Diagnostic(
            status="success",
            count=len(bindings),
        )

        # Step 4: Freeze snapshot

        current_step = steps[3]

        snapshot = freeze_coach_snapshot(
            request,
            context,
            computation,
            unavailable,
            bindings,
        )

        diagnostics[current_step] = Diagnostic(
            status="success",
            count=1,
        )

        if (
            snapshot.metrics.matched_note_ratio is None
            or snapshot.metrics.timing_mae_ms is None
        ):

            outcome = "insufficient_metrics"

        else:

            outcome = "snapshot_ready"

        return NodeResult[PracticeSnapshot](

            status="success",

            data=snapshot,

            diagnostics=diagnostics,

            outcome=outcome,
        )

    except ValueError as exc:

        message = str(exc)

        error_code = (
            message
            if message.isupper()
            and len(message) <= 100
            else "SNAPSHOT_VALIDATION_FAILED"
        )

        diagnostics[current_step] = Diagnostic(

            status="failed",

            error_code=error_code,

            reason="Snapshot input or evidence validation failed.",

            retryable=False,
        )

        return NodeResult[PracticeSnapshot](

            status="error",

            data=None,

            diagnostics=diagnostics,

            outcome="inconsistent_evidence",
        )

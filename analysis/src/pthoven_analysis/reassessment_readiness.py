"""Preflight only. The existing B-06 owns comparison, persistence and execution guards."""
from __future__ import annotations

from typing import Literal

from pydantic import ValidationError

from .b06 import B06Context, B06Request, B06Result, ExecutionStateReader, run_b06
from .comparison import ComparisonPolicy, _validate_alignment_evidence
from .comparison_storage import ComparisonStore
from .evaluation_links import EvaluationSources
from .contracts import FrozenContract, NodeResult, Text
from .execution import ExecutionInterrupted, check_execution_state
from .intervention import InterventionEvidence, PredeclaredReview
from .intervention_adapter import Adaptation, adapt_intervention
from .storage import PracticeStore, StorageError


class ComparisonInputs(FrozenContract):
    comparison_id: Text
    review_event_id: Text
    policy: ComparisonPolicy
    context: B06Context


class Readiness(FrozenContract):
    status: Literal["no_command", "awaiting_confirmation", "not_applied", "unresolved",
                    "action_only", "evidence_conflict", "applied_evidence_pending",
                    "awaiting_followup", "ready_for_comparison"]
    blockers: tuple[str, ...]
    adaptation: Adaptation
    request: B06Request | None = None


def check_readiness(packet: dict, *, store: PracticeStore,
                    after_snapshot_ref: str | None = None,
                    review: PredeclaredReview | None = None,
                    inputs: ComparisonInputs | None = None,
                    reconciliation_closed: bool = False) -> Readiness:
    """Review must be independently supplied. Never manufacture it from the proposal."""
    d = adapt_intervention(packet, reconciliation_closed=reconciliation_closed)
    # A disputed application can still have independently diagnosable missing
    # records. Collect those too, but never approve the disputed projection.
    if not d.fields:
        return Readiness(status=d.stage, blockers=d.blockers, adaptation=d)

    f, b = d.fields, d.baseline
    conflicts = list(d.conflicts)
    pending = [code for code in d.blockers if code not in conflicts]
    followup = []
    if review is None:
        pending.append("PREDECLARED_REVIEW_MISSING")
    else:
        try:
            review = PredeclaredReview.model_validate(review.model_dump())
        except ValidationError:
            conflicts.append("INVALID_REVIEW_DECLARATION")
            review = None
    if review is not None:
        if (review.declaration_ref != f["review_declaration_ref"]
                or review.intervention_id != f["intervention_id"]
                or review.baseline_snapshot_ref != b.snapshot_id):
            conflicts.append("REVIEW_LINK_MISMATCH")
        if review.declared_state_version > b.state_version:
            conflicts.append("LATE_DECLARATION")
        if review.criteria != d.supported:
            conflicts.append("REVIEW_CRITERIA_MISMATCH")
        target = review.target_range
        if target is not None and f["actual_config"] is not None:
            cfg = f["actual_config"]
            if not (cfg.start_index <= target.start_index <= target.end_index <= cfg.end_index):
                conflicts.append("REVIEW_TARGET_OUTSIDE_CONFIG")
            for change in packet["command_ticket"]["change_set"]:
                if change["operation"] == "set_practice_range":
                    if (target.start_index, target.end_index) != (cfg.start_index, cfg.end_index):
                        conflicts.append("REVIEW_TARGET_MISMATCH")

    if d.test_attempt:
        followup.append("TEST_ATTEMPT_ONLY")
    if not d.after_available:
        followup.append("AFTER_PRACTICE_UNAVAILABLE")
    if not after_snapshot_ref:
        followup.append("FOLLOWUP_SNAPSHOT_REF_MISSING")
    after = None
    try:
        before = store.get_snapshot(b.snapshot_id, session_id=b.session_id)
        if before is None:
            pending.append("BASELINE_RECORD_MISSING")
        elif before != b:
            conflicts.append("BASELINE_RECORD_MISMATCH")
        if after_snapshot_ref:
            after = store.get_snapshot(after_snapshot_ref, session_id=b.session_id)
            if after is None:
                followup.append("FOLLOWUP_SNAPSHOT_NOT_FOUND")
        for snapshot in (before, after):
            if snapshot is None:
                continue
            alignment = store.get_alignment(snapshot.alignment_ref, session_id=b.session_id)
            if alignment is None:
                pending.append(f"ALIGNMENT_MISSING:{snapshot.snapshot_id}")
                continue
            # Reuse S-16's own per-event/version checks without comparing attempts.
            try:
                _validate_alignment_evidence(snapshot, alignment)
            except ValueError as exc:
                conflicts.append(f"INVALID_ALIGNMENT:{snapshot.snapshot_id}:{exc}")
    except StorageError:
        pending.append("PRACTICE_STORE_UNAVAILABLE")

    if after:
        if (after.attempt_id != f["effective_attempt_ref"] or after.exercise_ref != b.exercise_ref
                or after.state_version <= b.state_version
                or after.previous_snapshot_ref not in (None, b.snapshot_id)):
            conflicts.append("FOLLOWUP_SCOPE_MISMATCH")
        if after.intervention_refs != (f["intervention_id"],):
            conflicts.append("FOLLOWUP_INTERVENTION_MISMATCH")
        if (after.actual_config != f["actual_config"] or
                (f["actual_config_ref"] and after.actual_config_ref != f["actual_config_ref"])):
            conflicts.append("FOLLOWUP_CONFIG_MISMATCH")
        if (after.clock_id != f["applied_clock_id"] or f["applied_at_ms"] is None
                or after.start_ms < f["applied_at_ms"]):
            conflicts.append("FOLLOWUP_CLOCK_MISMATCH")
        for name in ("calibration_version", "geometry_version", "command_epoch"):
            if not d.versions or getattr(after, name) != getattr(d.versions, name):
                conflicts.append(f"FOLLOWUP_VERSION_MISMATCH:{name}")

    if inputs is not None:
        if (not d.versions or inputs.context.session_id != b.session_id
                or inputs.context.command_epoch != d.versions.command_epoch):
            conflicts.append("EXECUTION_CONTEXT_MISMATCH")
    blockers = conflicts + pending + followup
    if inputs is None:
        blockers.append("COMPARISON_INPUTS_MISSING")
    request = None
    if conflicts:
        status = "evidence_conflict"
    elif pending:
        status = "applied_evidence_pending"
    elif followup:
        status = "awaiting_followup"
    elif not inputs:
        status = "applied_evidence_pending"
    else:
        try:
            intervention = InterventionEvidence.model_validate(f)
            request = B06Request(comparison_id=inputs.comparison_id,
                                 review_event_id=inputs.review_event_id,
                                 before_snapshot_ref=b.snapshot_id,
                                 after_snapshot_ref=after.snapshot_id,
                                 intervention=intervention, review=review, policy=inputs.policy)
            status = "ready_for_comparison"
        except ValidationError:
            status = "evidence_conflict"
            blockers.append("INVALID_B06_INPUT")
    return Readiness(status=status, blockers=tuple(blockers), adaptation=d, request=request)


def run_b06_if_ready(packet: dict, *, store: PracticeStore, inputs: ComparisonInputs,
                     read_execution_state: ExecutionStateReader,
                     after_snapshot_ref: str | None = None,
                     review: PredeclaredReview | None = None,
                     reconciliation_closed: bool = False,
                     evaluation_sources: EvaluationSources | None = None,
                     comparison_store: ComparisonStore | None = None
                     ) -> tuple[Readiness, NodeResult[B06Result] | None]:
    ready = check_readiness(packet, store=store, inputs=inputs, review=review,
                            after_snapshot_ref=after_snapshot_ref,
                            reconciliation_closed=reconciliation_closed)
    if ready.request is None:
        return ready, None
    ctx = inputs.context
    try:
        check_execution_state(ctx.session_id, ctx.command_epoch, read_execution_state)
    except ExecutionInterrupted as exc:
        return Readiness(status="evidence_conflict", blockers=(str(exc),),
                         adaptation=ready.adaptation), None
    return ready, run_b06(ready.request, ctx, store, read_execution_state, comparison_store,
                          evaluation_sources=evaluation_sources)

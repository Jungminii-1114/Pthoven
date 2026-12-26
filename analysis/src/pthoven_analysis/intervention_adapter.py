"""Read-only projections of SE handoff JSON. No reference allocation or persistence."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from .contracts import (Counter, FrozenContract, FrozenPracticeConfig, Milliseconds,
                        PracticeSnapshot, Text)
from .intervention import ReviewCriterion


def read_handoff(directory: Path) -> dict:
    packet = {}
    for name in ("baseline_snapshot", "execution_context", "coach_plan", "validated_plan",
                 "command_ticket", "application_ack", "intervention_record"):
        path = directory / f"{name}.json"
        if path.is_file():
            packet[name] = json.loads(path.read_text(encoding="utf-8-sig"))
    return packet


class _Projection(BaseModel):
    # SE owns the other fields. Never write a projection back to the source.
    model_config = ConfigDict(strict=True, extra="ignore")


class Versions(FrozenContract):
    config_version: Counter
    command_epoch: Counter
    calibration_version: Counter
    geometry_version: Counter


class _Live(_Projection):
    session_id: Text
    attempt_id: Text
    exercise_ref: Text
    clock_id: Text
    phase: Text
    actual_config: FrozenPracticeConfig
    versions: Versions


class _Context(_Projection):
    schema_version: Literal["b04-b05-handoff-context.v1"]
    session_id: Text
    exercise_ref: Text
    baseline_snapshot_ref: Text
    baseline_attempt_ref: Text
    baseline_actual_config_ref: Text
    initial_live: _Live
    final_live: _Live | None = None
    applied_actual_config_ref: Text | None = None
    review_declaration_ref: Text | None = None
    applied_clock_id: Text | None = None
    effective_attempt_ref: Text | None = None
    effective_attempt_is_test_identifier: bool
    after_practice_data_available: bool
    clock_domains: dict[str, str]


class _Change(_Projection):
    proposal_id: Text
    snapshot_ref: Text
    operation: Text
    arguments: dict
    lifecycle: Literal["selected"]
    actual_setting_changed: Literal[False]


class _Plan(_Projection):
    action: Literal["keep_current", "observe_more", "recalibrate", "intervene",
                    "pause", "resume", "finish"]
    decision_id: Text
    snapshot_ref: Text
    evidence_refs: list[Text]
    proposal_refs: list[Text]
    review_criteria: list[dict]


class _Command(_Projection):
    session_id: Text
    attempt_ref: Text
    exercise_ref: Text
    clock_id: Text
    snapshot_ref: Text
    proposal_refs: list[Text]
    change_set: list[_Change]
    expected_versions: Versions
    expected_phase: Text
    apply_at: Literal["next_segment", "paused"]
    expires_at: Milliseconds


class _Validated(_Command):
    plan_ref: Text


class _Ticket(_Command):
    command_id: Text
    decision_id: Text
    command_epoch: Counter
    issued_at: Milliseconds
    deadline: Milliseconds
    lifecycle: Literal["queued"]


class _Outcome(_Projection):
    effective_attempt_ref: Text | None
    actual_versions: Versions | None
    applied_at_ms: Milliseconds | None


class _Ack(_Outcome):
    actual_versions: Versions
    session_id: Text
    command_id: Text
    client_clock_id: Text
    result: Literal["applied", "rejected", "application_unknown"]
    applied_values: dict | None
    reason_code: Text


class _Record(_Outcome):
    command_ref: Text
    intervention_id: Text
    requested_values: list[dict]
    actual_values: dict | None
    lifecycle: Literal["confirmed_applied", "confirmed_not_applied", "reconciliation_required"]
    reconciliation_reason: Text


class _Packet(_Projection):
    baseline_snapshot: PracticeSnapshot
    execution_context: _Context
    coach_plan: _Plan
    validated_plan: _Validated | None = None
    command_ticket: _Ticket | None = None
    application_ack: _Ack | None = None
    intervention_record: _Record | None = None


class Adaptation(FrozenContract):
    stage: Literal["no_command", "awaiting_confirmation", "unresolved", "not_applied",
                   "action_only", "confirmed_applied", "evidence_conflict"]
    blockers: tuple[str, ...]
    conflicts: tuple[str, ...] = ()
    phase: str | None = None
    # Partial fields only. Never deserialize this output as a trusted S-17 input.
    fields: dict = {}
    supported: tuple[ReviewCriterion, ...] = ()
    versions: Versions | None = None
    baseline: PracticeSnapshot | None = None
    test_attempt: bool = False
    after_available: bool = False


_CONTROLS = {"pause_practice": "paused", "finish_practice": "finished",
             "request_recalibration": "calibrating", "resume_practice": "running"}
_SETTINGS = {"set_tempo": {"bpm": "bpm"}, "set_hint_level": {"hint_level": "level"},
             "set_practice_range": {"start_index": "start_index", "end_index": "end_index"}}


def _criteria(rows, problems, conflicts):
    supported, seen = [], set()
    for row in rows:
        key = row.get("criterion_id")
        if not isinstance(key, str) or not key or key in seen:
            conflicts.append("INVALID_OR_DUPLICATE_CRITERION_ID")
            continue
        seen.add(key)
        try:
            supported.append(ReviewCriterion.model_validate(row))
        except ValidationError:
            problems.append(f"UNCONVERTIBLE_CRITERION:{key}")
    return tuple(supported)


def adapt_intervention(packet: dict, *, reconciliation_closed: bool = False) -> Adaptation:
    """Accept JSON objects only. Closure is an explicit harness decision, never a timeout."""
    try:
        p = _Packet.model_validate_json(json.dumps(packet, allow_nan=False))
    except ValidationError as exc:
        errors = tuple(f"{e['type']}:{'.'.join(map(str, e['loc']))}" for e in exc.errors())
        return Adaptation(stage="evidence_conflict", blockers=errors, conflicts=errors)
    except (TypeError, ValueError):
        return Adaptation(stage="evidence_conflict", blockers=("INVALID_JSON_INPUT",),
                          conflicts=("INVALID_JSON_INPUT",))

    b, c, plan = p.baseline_snapshot, p.execution_context, p.coach_plan
    t, a, r = p.command_ticket, p.application_ack, p.intervention_record
    initial, final = c.initial_live, c.final_live
    problems, conflicts, fields = [], [], {}
    phase, supported = None, ()

    def check(ok, code):
        if not ok:
            conflicts.append(code)

    def finish(stage):
        return Adaptation(stage="evidence_conflict" if conflicts else stage,
                          blockers=tuple(dict.fromkeys(conflicts + problems)),
                          conflicts=tuple(dict.fromkeys(conflicts)),
                          phase=phase, fields=fields, supported=supported, baseline=b,
                          versions=r.actual_versions if r else None,
                          test_attempt=c.effective_attempt_is_test_identifier,
                          after_available=c.after_practice_data_available)

    check(b.session_id == c.session_id == initial.session_id, "SESSION_MISMATCH")
    check(b.attempt_id == c.baseline_attempt_ref == initial.attempt_id, "BASELINE_ATTEMPT_MISMATCH")
    check(b.exercise_ref == c.exercise_ref == initial.exercise_ref, "EXERCISE_MISMATCH")
    check(b.snapshot_id == c.baseline_snapshot_ref == plan.snapshot_ref, "BASELINE_MISMATCH")
    check(initial.clock_id == b.clock_id, "CLOCK_MISMATCH")
    check(initial.actual_config == b.actual_config and
          c.baseline_actual_config_ref == b.actual_config_ref, "BASELINE_CONFIG_MISMATCH")
    versions = Versions(config_version=b.actual_config.config_version, command_epoch=b.command_epoch,
                        calibration_version=b.calibration_version, geometry_version=b.geometry_version)
    check(initial.versions == versions, "INITIAL_VERSION_MISMATCH")
    v = p.validated_plan
    passive = plan.action in ("keep_current", "observe_more")
    if not t:
        check(passive and not (a or r or plan.proposal_refs or (v and v.change_set)), "MISSING_TICKET")
        return finish("no_command")
    check(t.session_id == b.session_id, "SESSION_MISMATCH")
    check(t.attempt_ref == b.attempt_id, "BASELINE_ATTEMPT_MISMATCH")
    check(t.clock_id == b.clock_id, "CLOCK_MISMATCH")
    check(t.exercise_ref == b.exercise_ref, "EXERCISE_MISMATCH")
    check(t.snapshot_ref == b.snapshot_id, "BASELINE_MISMATCH")
    check(t.decision_id == plan.decision_id, "DECISION_MISMATCH")
    check(t.expected_versions == versions and t.command_epoch == b.command_epoch,
          "EXPECTED_VERSION_MISMATCH")
    check(t.expected_phase == initial.phase, "INITIAL_PHASE_MISMATCH")
    # ACK timeout is independent of the command's expiry.
    check(t.issued_at <= t.deadline and t.issued_at < t.expires_at, "COORDINATOR_TIME_ORDER")
    for key, prefix in (("issued_at", "coordinator monotonic milliseconds"),
                        ("deadline", "coordinator monotonic milliseconds"),
                        ("expires_at", "coordinator monotonic milliseconds"),
                        ("applied_at_ms", "client clock_id milliseconds")):
        check(c.clock_domains.get(key, "").startswith(prefix), f"CLOCK_DOMAIN_MISMATCH:{key}")
    if v:
        check(v.plan_ref == t.decision_id, "VALIDATION_DECISION_MISMATCH")
        for key in _Command.model_fields:
            check(getattr(v, key) == getattr(t, key), f"VALIDATION_MISMATCH:{key}")
    check([x.proposal_id for x in t.change_set] == t.proposal_refs == plan.proposal_refs
          and len(set(t.proposal_refs)) == len(t.proposal_refs), "PROPOSAL_MISMATCH")
    if not t.change_set:
        check(passive and not (a or r), "INVALID_EMPTY_COMMAND")
        return finish("no_command")
    check(not passive, "UNEXPECTED_COMMAND")

    projected = b.actual_config.model_dump()
    projected["config_version"] += 1
    projected["phase"] = initial.phase
    operations = set()
    for x in t.change_set:
        check(x.snapshot_ref == b.snapshot_id, "CHANGE_SNAPSHOT_MISMATCH")
        check(x.operation not in operations, "DUPLICATE_OPERATION")
        operations.add(x.operation)
        if x.operation in _CONTROLS:
            projected["phase"] = _CONTROLS[x.operation]
        elif x.operation in _SETTINGS:
            for target, key in _SETTINGS[x.operation].items():
                projected[target] = x.arguments.get(key)
                allowed = (int, float) if target == "bpm" else (int,)
                check(type(projected[target]) in allowed, f"INVALID_ARGUMENT:{key}")
        else:
            conflicts.append("UNKNOWN_OPERATION")
    if a:
        check(a.session_id == b.session_id, "SESSION_MISMATCH")
        check(a.command_id == t.command_id, "ACK_COMMAND_MISMATCH")
        check(a.client_clock_id == b.clock_id, "ACK_CLOCK_MISMATCH")
        if a.result == "rejected":
            # JS may echo the unchanged client settings even on rejection.
            check(a.applied_at_ms is None and a.effective_attempt_ref is None,
                  "REJECTED_WITH_APPLICATION")
            check(not c.applied_actual_config_ref and not c.effective_attempt_ref,
                  "REJECTED_WITH_EFFECTIVE_CONTEXT")
    if r:
        check(r.command_ref == t.command_id, "RECORD_COMMAND_MISMATCH")
        check(r.requested_values == [dict(operation=x.operation, arguments=x.arguments)
                                     for x in t.change_set], "REQUEST_MISMATCH")
        if a:
            expected = {"applied": "confirmed_applied", "rejected": "confirmed_not_applied",
                        "application_unknown": "reconciliation_required"}
            check(r.lifecycle == expected[a.result], "OUTCOME_MISMATCH")
            check(r.reconciliation_reason == a.reason_code, "REASON_MISMATCH")
            check(r.actual_values == a.applied_values, "ACK_VALUES_MISMATCH")
            for key in _Outcome.model_fields:
                check(getattr(a, key) == getattr(r, key), f"ACK_MISMATCH:{key}")
    if not a:
        problems.append("ACK_MISSING")
    if not r:
        problems.append("INTERVENTION_RECORD_MISSING")
    if not a or not r or r.lifecycle == "reconciliation_required":
        problems.append("APPLICATION_UNCONFIRMED")
        return finish("unresolved" if reconciliation_closed else "awaiting_confirmation")
    if r.lifecycle == "confirmed_not_applied":
        problems.append(f"NOT_APPLIED:{a.reason_code}")
        return finish("not_applied")

    values = dict(r.actual_values or {})
    check(values == projected, "APPLIED_VALUES_MISMATCH")
    phase = values.pop("phase", None)
    if not isinstance(phase, str):
        conflicts.append("INVALID_PHASE")
        phase = None
    try:
        config = FrozenPracticeConfig.model_validate(values)
    except ValidationError:
        config = None
        conflicts.append("INVALID_ACTUAL_CONFIG")
    epoch = b.command_epoch + int(bool(operations.intersection(_CONTROLS)))
    check(r.actual_versions == versions.model_copy(update={
        "config_version": projected["config_version"], "command_epoch": epoch}),
        "ACTUAL_VERSION_MISMATCH")
    check(c.applied_clock_id == a.client_clock_id, "APPLICATION_CLOCK_MISMATCH")
    check(r.applied_at_ms is not None and r.applied_at_ms >= b.end_ms, "APPLICATION_TIME_INVALID")
    check(c.effective_attempt_ref == r.effective_attempt_ref, "EFFECTIVE_ATTEMPT_MISMATCH")
    if final:
        check(final.session_id == b.session_id and final.exercise_ref == b.exercise_ref,
              "FINAL_SCOPE_MISMATCH")
        check(final.clock_id == b.clock_id, "FINAL_CLOCK_MISMATCH")
        check(final.actual_config == config and final.phase == phase, "FINAL_CONFIG_MISMATCH")
        check(final.versions == r.actual_versions, "FINAL_VERSION_MISMATCH")
        if r.effective_attempt_ref:
            check(final.attempt_id == r.effective_attempt_ref, "FINAL_ATTEMPT_MISMATCH")
    if not operations.intersection(_SETTINGS) and "resume_practice" not in operations:
        return finish("action_only")

    check(r.effective_attempt_ref != b.attempt_id, "BASELINE_REUSED")
    check(c.applied_actual_config_ref != b.actual_config_ref, "BASELINE_CONFIG_REF_REUSED")
    if not r.effective_attempt_ref:
        problems.append("EFFECTIVE_ATTEMPT_MISSING")
    if not c.applied_actual_config_ref:
        problems.append("ACTUAL_CONFIG_REF_MISSING")
    if not c.review_declaration_ref:
        problems.append("REVIEW_DECLARATION_REF_MISSING")
    if not plan.review_criteria:
        problems.append("REVIEW_CRITERIA_MISSING")
    if b.snapshot_id not in plan.evidence_refs:
        problems.append("PLAN_BASELINE_EVIDENCE_MISSING")
    supported = _criteria(plan.review_criteria, problems, conflicts)
    fields.update(intervention_id=r.intervention_id, command_ref=t.command_id,
                  session_id=b.session_id, baseline_snapshot_ref=b.snapshot_id,
                  lifecycle=r.lifecycle, effective_attempt_ref=r.effective_attempt_ref,
                  actual_config=config, actual_config_ref=c.applied_actual_config_ref,
                  applied_at_ms=r.applied_at_ms, applied_clock_id=c.applied_clock_id,
                  review_declaration_ref=c.review_declaration_ref,
                  reconciliation_reason=r.reconciliation_reason,
                  evidence_refs=tuple(dict.fromkeys([*plan.evidence_refs, t.command_id,
                                                     r.intervention_id])))
    return finish("confirmed_applied")

"""Independent synthetic S-15 cases. No Mixed data or identifiers used here."""
from copy import deepcopy
import json
import os
from pathlib import Path

import pytest

from test_b06 import (attempt_factory, b06_fixture, comparison_policy, context,
                      evaluation_fixture, exercise, request_factory)
from pthoven_analysis.intervention_adapter import adapt_intervention
from pthoven_analysis.reassessment_readiness import (
    ComparisonInputs, check_readiness, run_b06_if_ready,
)
from pthoven_analysis.storage import PracticeRecord, PracticeStore


@pytest.fixture
def case(b06_fixture, tmp_path):
    req, ctx, original, state = b06_fixture()
    # Existing B06 fixture uses v1 twice. Build an independent v1 -> v2 fixture.
    store = PracticeStore(tmp_path / "synthetic.jsonl")
    before, after = [json.loads(line) for line in original.path.read_text(
        encoding="utf-8").splitlines()]
    for section in ("alignment", "snapshot"):
        after[section]["actual_config"].update(config_version=2, hint_level=1)
    after["quality"]["config_version"] = 2
    for pair in after["alignment"]["pairs"]:
        if pair["event"]:
            pair["event"]["config_version"] = 2
    for row in (before, after):
        store.save(PracticeRecord.model_validate_json(json.dumps(row)))
    b, end = before["snapshot"], after["snapshot"]
    e = req.intervention
    versions = {k: b[k] for k in ("command_epoch", "geometry_version", "calibration_version")}
    old, new = dict(versions, config_version=1), dict(versions, config_version=2)
    live = dict(session_id=b["session_id"], exercise_ref=b["exercise_ref"], clock_id=b["clock_id"],
                phase="running", attempt_id=b["attempt_id"], actual_config=b["actual_config"],
                versions=old)
    c = dict(schema_version="b04-b05-handoff-context.v1", session_id=ctx.session_id,
             exercise_ref=b["exercise_ref"], baseline_snapshot_ref=b["snapshot_id"],
             baseline_attempt_ref=b["attempt_id"], baseline_actual_config_ref=b["actual_config_ref"],
             initial_live=live, final_live=dict(live, versions=new, attempt_id=end["attempt_id"],
                                               actual_config=end["actual_config"]),
             effective_attempt_ref=end["attempt_id"], applied_clock_id=b["clock_id"],
             effective_attempt_is_test_identifier=False, after_practice_data_available=True,
             applied_actual_config_ref=e.actual_config_ref, review_declaration_ref=e.review_declaration_ref,
             clock_domains=dict.fromkeys(["issued_at", "expires_at", "deadline"],
                                         "coordinator monotonic milliseconds")
                           | {"applied_at_ms": "client clock_id milliseconds"})
    plan = dict(action="intervene", decision_id="decision", snapshot_ref=b["snapshot_id"], proposal_refs=["hint"],
                evidence_refs=[b["snapshot_id"]], review_criteria=req.review.model_dump(mode="json")["criteria"])
    change = dict(operation="set_hint_level", arguments={"level": 1, "reason": "test"})
    t = dict(command_id=e.command_ref, decision_id="decision", session_id=ctx.session_id,
             attempt_ref=b["attempt_id"], exercise_ref=b["exercise_ref"], clock_id=b["clock_id"],
             snapshot_ref=b["snapshot_id"], proposal_refs=["hint"], expected_versions=old,
             change_set=[dict(change, proposal_id="hint", snapshot_ref=b["snapshot_id"],
                              lifecycle="selected", actual_setting_changed=False)],
             expected_phase="running", command_epoch=b["command_epoch"], apply_at="next_segment",
             issued_at=100, deadline=150, expires_at=300, lifecycle="queued")
    shared = dict(effective_attempt_ref=end["attempt_id"], actual_versions=new,
                  applied_at_ms=e.applied_at_ms)
    values = dict(end["actual_config"], phase="running")
    a = dict(shared, session_id=ctx.session_id, command_id=e.command_ref, result="applied",
             applied_values=values, client_clock_id=b["clock_id"], reason_code="APPLIED")
    r = dict(shared, command_ref=e.command_ref, intervention_id=e.intervention_id,
             actual_values=values, requested_values=[change], lifecycle="confirmed_applied",
             reconciliation_reason="APPLIED")
    packet = dict(baseline_snapshot=b, coach_plan=plan, execution_context=c,
                  command_ticket=t, application_ack=a, intervention_record=r)
    inputs = ComparisonInputs(comparison_id=req.comparison_id, review_event_id=req.review_event_id,
                              context=ctx, policy=req.policy)
    return json.loads(json.dumps(packet)), dict(inputs=inputs, store=store, review=req.review,
                                                after_snapshot_ref=end["snapshot_id"]), state


def test_real_b06_synthetic(case):
    packet, args, state = case
    original = deepcopy(packet)
    ready, result = run_b06_if_ready(packet, **args, read_execution_state=lambda: state)
    assert ready.status == "ready_for_comparison", ready.blockers
    assert not ready.blockers and ready.request is not None
    assert ready.adaptation.phase == "running"
    assert "phase" not in ready.request.intervention.actual_config.model_dump()
    assert result.status == "success" and result.outcome == "comparison_ready", result.model_dump_json()
    assert result.data.intervention_comparison.application_confirmed
    assert result.data.reassessment_event.event_type == "intervention_review_ready"
    assert packet == original
    if path := os.getenv("PHASE1_SYNTHETIC_OUTPUT"):
        Path(path).write_text(json.dumps(dict(source="independent DH test fixture",
            readiness=ready.model_dump(mode="json", exclude={"adaptation": {"baseline"}}),
            result=result.model_dump(mode="json")), indent=2) + "\n", encoding="utf-8")


@pytest.mark.parametrize("section,key,value", [
    ("application_ack", "session_id", "other"),
    ("application_ack", "command_id", "other"),
    ("command_ticket", "attempt_ref", "other"),
    ("command_ticket", "clock_id", "other"),
    ("command_ticket", "command_epoch", 4),
    ("command_ticket", "deadline", 90),
    ("application_ack", "client_clock_id", "wrong"),
    ("intervention_record", "command_ref", "wrong"),
    ("intervention_record", "applied_at_ms", 10),
    ("intervention_record", "requested_values", []),
    ("execution_context", "effective_attempt_ref", "other"),
    ("execution_context", "applied_actual_config_ref", "other"),
    ("execution_context", "review_declaration_ref", "other"),
    ("execution_context", "clock_domains", {}),
    ("coach_plan", "decision_id", "other"),
])
def test_conflict(case, section, key, value):
    p, args, state = case
    p[section][key] = value
    ready, result = run_b06_if_ready(p, **args, read_execution_state=lambda: pytest.fail("called"))
    assert ready.status == "evidence_conflict" and ready.blockers
    assert ready.request is result is None


def test_version(case):
    p, args, _ = case
    for name in ("intervention_record", "application_ack"):
        p[name]["actual_versions"]["config_version"] = 3
    assert "ACTUAL_VERSION_MISMATCH" in check_readiness(p, **args).blockers


def test_missing(case):
    p, args, _ = case
    args.update(review=None, after_snapshot_ref=None)
    p["execution_context"].update(applied_actual_config_ref=None, review_declaration_ref=None,
                                  after_practice_data_available=False)
    ready = check_readiness(p, **args)
    assert ready.status == "applied_evidence_pending" and ready.request is None
    assert set(ready.blockers) == {"ACTUAL_CONFIG_REF_MISSING", "REVIEW_DECLARATION_REF_MISSING",
        "PREDECLARED_REVIEW_MISSING", "AFTER_PRACTICE_UNAVAILABLE", "FOLLOWUP_SNAPSHOT_REF_MISSING"}


@pytest.mark.parametrize("ref", [None, "missing"])
def test_followup(case, ref):
    p, args, _ = case
    args["after_snapshot_ref"] = ref
    ready = check_readiness(p, **args)
    assert ready.status == "awaiting_followup" and ready.request is None


def test_no_command(case):
    p, args, _ = case
    for key in ("command_ticket", "intervention_record", "application_ack"):
        del p[key]
    p["coach_plan"]["proposal_refs"] = []
    p["coach_plan"]["action"] = "observe_more"
    assert check_readiness(p, **args).status == "no_command"


def test_no_ack(case):
    p, args, _ = case
    del p["application_ack"]
    assert check_readiness(p, **args).status == "awaiting_confirmation"
    assert check_readiness(p, reconciliation_closed=True, **args).status == "unresolved"


@pytest.mark.parametrize("result,lifecycle,status", [
    ("rejected", "confirmed_not_applied", "not_applied"),
    ("application_unknown", "reconciliation_required", "awaiting_confirmation"),
    ("rejected", "confirmed_applied", "evidence_conflict"),
])
def test_non_application(case, result, lifecycle, status):
    p, args, _ = case
    c = p["execution_context"]
    c.update(effective_attempt_ref=None, applied_actual_config_ref=None, applied_clock_id=None,
             final_live=c["initial_live"], after_practice_data_available=False)
    common = dict(effective_attempt_ref=None, applied_at_ms=None, actual_versions=c["initial_live"]["versions"])
    p["application_ack"].update(common, result=result, applied_values=None, reason_code="TEST")
    p["intervention_record"].update(common, lifecycle=lifecycle, actual_values=None,
                                    reconciliation_reason="TEST")
    if result == "rejected":
        echo = dict(c["initial_live"]["actual_config"], phase="running")
        p["intervention_record"]["actual_values"] = p["application_ack"]["applied_values"] = echo
    ready = check_readiness(p, **args)
    assert ready.status == status and ready.request is None


def test_no_partial_review(case):
    p, args, _ = case
    p["coach_plan"]["review_criteria"].append(dict(criterion_id="q", metric_name="unknown_note_count",
                                                  operator="after_at_most", threshold=0, required=True))
    ready = check_readiness(p, **args)
    assert "REVIEW_CRITERIA_MISMATCH" in ready.blockers and ready.request is None


def test_late(case):
    p, args, _ = case
    args["review"] = args["review"].model_copy(update={"declared_state_version": 99})
    assert "LATE_DECLARATION" in check_readiness(p, **args).blockers


def test_cancel(case):
    p, args, state = case
    ready, result = run_b06_if_ready(p, **args, read_execution_state=lambda:
                                     state.model_copy(update={"cancelled": True}))
    assert ready.blockers == ("EXECUTION_CANCELLED",) and result is ready.request is None


def test_invalid_packet():
    assert adapt_intervention({}).stage == "evidence_conflict"


def test_joint_conflict_and_missing_evidence(case):
    p, args, _ = case
    p["application_ack"]["command_id"] = "unrelated"
    p["execution_context"]["applied_actual_config_ref"] = None
    args.update(review=None, after_snapshot_ref=None)
    ready = check_readiness(p, **args)
    assert ready.status == "evidence_conflict" and ready.request is None
    assert {"ACK_COMMAND_MISMATCH", "ACTUAL_CONFIG_REF_MISSING",
            "PREDECLARED_REVIEW_MISSING", "FOLLOWUP_SNAPSHOT_REF_MISSING"} <= set(ready.blockers)


def test_test_identifier_cannot_authorize_comparison(case):
    p, args, _ = case
    p["execution_context"]["effective_attempt_is_test_identifier"] = True
    ready = check_readiness(p, **args)
    assert ready.blockers == ("TEST_ATTEMPT_ONLY",) and ready.request is None


def test_ack_deadline_after_expiry(case):
    p, args, _ = case
    p["command_ticket"]["deadline"] = 900
    assert check_readiness(p, **args).status == "ready_for_comparison"


def test_event_version_mismatch(case):
    packet, args, _ = case
    path = args["store"].path
    rows = [json.loads(line) for line in path.read_text(encoding="utf8").splitlines()]
    rows[1]["alignment"]["pairs"][0]["event"]["config_version"] = 1
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf8")
    ready = check_readiness(packet, **args)
    assert ready.status == "evidence_conflict" and ready.request is None
    assert any(code.endswith("EVENT_CONFIG_MISMATCH") for code in ready.blockers)

"""Independent synthetic S-18/S-19 tests. No access to local Mixed files."""
import json
from copy import deepcopy

import pytest

from test_intervention_adapter import (attempt_factory, b06_fixture, case, comparison_policy,
                                        context, evaluation_fixture, exercise, request_factory)
from pthoven_analysis.b07 import B07Context, B07Request, run_b07
from pthoven_analysis.report_contracts import (EvidenceBundle, ReportCompositionRequest,
    ReportEvidenceReference, ReportRequest, ReportPolicy)
from pthoven_analysis.report_external import KEYS, OfflineEvidenceReader
from pthoven_analysis.report_storage import ReportStore
from pthoven_analysis.report_verification import recheck_external_claims


@pytest.fixture
def scenario(case, tmp_path):
    packet, args, state = case
    t = packet["command_ticket"]
    packet["validated_plan"] = dict(deepcopy(t), validation_id="validation", plan_ref=t["decision_id"])
    c = packet["execution_context"]
    c["after_practice_data_available"] = False
    b = packet["baseline_snapshot"]
    scope = dict(session_id=b["session_id"], attempt_ids=(b["attempt_id"],))
    ids = {kind: packet[kind][key] for kind, key in KEYS.items() if key}
    ids["practice_snapshot"] = b["snapshot_id"]
    context = B07Context(session_id=state.session_id, allowed_attempt_ids=scope["attempt_ids"],
                         command_epoch=state.command_epoch)

    def execute(reader=None):
        for k, v in packet.items():
            (tmp_path / f"{k}.json").write_text(json.dumps(v), encoding="utf8")
        refs = tuple(ReportEvidenceReference(evidence_kind=k, evidence_ref=v, **scope)
                     for k, v in ids.items())
        composition = ReportCompositionRequest(
            report_request=ReportRequest(report_id="synthetic-report", purpose="test", **scope),
            evidence_bundle=EvidenceBundle(references=refs, **scope),
            policy=ReportPolicy(policy_version="test.v1"))
        reports = ReportStore(tmp_path / "reports.jsonl")
        result = run_b07(B07Request(composition=composition), context, args["store"], reports,
                         lambda: state, external_reader=reader or OfflineEvidenceReader(tmp_path))
        assert result.status == "success", result.model_dump_json()
        stored = reports.get_report("synthetic-report", session_id=state.session_id)
        assert stored == result.data.report
        return stored, composition, args["store"]
    return packet, ids, execute


def labels(report):
    return {c.claim_id.split(":")[1] for c in report.verified_claims
            if c.claim_id.startswith("external:")}


def test_applied_no_persistent_refs(scenario):
    packet, _, run = scenario
    packet["execution_context"].update(applied_actual_config_ref=None, review_declaration_ref=None)
    report, _, _ = run()
    assert labels(report) == {"issued", "applied", "readiness"}
    assert not any(c.claim_type == "conditional_change" for c in report.verified_claims)
    assert any("미측정" in c.statement for c in report.verified_claims)


@pytest.mark.parametrize("key", ["application_ack", "intervention_record"])
def test_missing_observation(scenario, key):
    packet, _, run = scenario
    del packet[key]
    report, _, _ = run()
    assert labels(report) == {"issued", "pending", "readiness"}
    assert not report.omitted_claims


@pytest.mark.parametrize("key", ["validated_plan", "command_ticket", "execution_context", "coach_plan"])
def test_missing_chain(scenario, key):
    packet, _, run = scenario
    del packet[key]
    report, _, _ = run()
    assert not labels(report)
    assert any(c.metric_name == "matched_note_ratio" for c in report.verified_claims)


def test_rejected(scenario):
    packet, _, run = scenario
    c = packet["execution_context"]
    c.update(applied_actual_config_ref=None, effective_attempt_ref=None, applied_clock_id=None,
             final_live=c["initial_live"])
    common = dict(applied_at_ms=None, effective_attempt_ref=None,
                  actual_versions=c["initial_live"]["versions"])
    echo = dict(c["initial_live"]["actual_config"], phase="running")
    packet["application_ack"].update(common, result="rejected", applied_values=echo, reason_code="TEST")
    packet["intervention_record"].update(common, lifecycle="confirmed_not_applied",
                                         actual_values=echo, reconciliation_reason="TEST")
    report, _, _ = run()
    assert labels(report) == {"issued", "rejected", "readiness"}


@pytest.mark.parametrize("key,field,value", [
    ("command_ticket", "attempt_ref", "another"),
    ("command_ticket", "session_id", "another"),
    ("validated_plan", "plan_ref", "another"),
    ("intervention_record", "command_ref", "another"),
    ("intervention_record", "actual_values", {}),
    ("application_ack", "command_id", "another"),
    ("application_ack", "session_id", "another"),
    ("application_ack", "applied_values", {}),
    ("application_ack", "client_clock_id", "another"),
])
def test_conflict(scenario, key, field, value):
    packet, _, run = scenario
    packet[key][field] = value
    report, _, _ = run()
    assert "applied" not in labels(report)
    assert "rejected" not in labels(report)
    if key in ("application_ack", "intervention_record"):
        assert "issued" in labels(report)


def test_no_implicit_ack_lookup(scenario):
    _, ids, run = scenario
    del ids["application_ack"], ids["intervention_record"]
    report, _, _ = run()
    assert labels(report) == {"issued"}


def test_s19_reopens_evidence(scenario, tmp_path):
    class ChangedReader(OfflineEvidenceReader):
        count = 0

        def read(self, reference):
            row = super().read(reference)
            if reference.evidence_kind == "application_ack":
                self.count += 1
                if self.count == 2:
                    row["applied_values"]["hint_level"] = 9
            return row

    reader = ChangedReader(tmp_path)
    report, _, _ = scenario[2](reader)
    assert reader.count == 2
    assert "applied" not in labels(report)
    assert any("EXTERNAL_ACTION_CHANGED_OR_MISSING" in o.reason_codes for o in report.omitted_claims)
    assert all("명령 적용이 확인" not in line for s in report.rendered_sections for line in s.lines)


def test_persisted_audit_detects_even_unquoted_changes(scenario, tmp_path):
    packet, _, run = scenario
    report, composition, store = run()
    reader = OfflineEvidenceReader(tmp_path)

    def audit():
        return {f.claim_id.split(":")[1]: f.status for f in
                recheck_external_claims(report, composition, store, reader)}

    assert audit() == dict.fromkeys(["issued", "applied", "readiness"], "supported")
    packet["application_ack"]["extra"] = "revision"
    (tmp_path / "application_ack.json").write_text(json.dumps(packet["application_ack"]), encoding="utf8")
    assert audit() == dict(issued="supported", applied="unverifiable", readiness="unverifiable")
    assert ReportStore(tmp_path / "reports.jsonl").get_report(
        report.report_id, session_id=report.session_id) == report


@pytest.mark.parametrize("fault", [None, "wrong_count", "pair", "scope", "window", "unit", "missing"])
def test_coach_evidence_separate_from_application(scenario, case, fault):
    packet, ids, run = scenario
    b = packet["baseline_snapshot"]
    sid = b["snapshot_id"]
    t = packet["command_ticket"]
    plan = packet["coach_plan"]
    cfg = b["actual_config"]
    limits = dict(start_index=cfg["start_index"], end_index=cfg["end_index"])
    change = dict(operation="set_practice_range", arguments=dict(limits, reason="test"))
    packet["intervention_record"]["requested_values"].append(change)
    plan["proposal_refs"].append("range")
    for command in (t, packet["validated_plan"]):
        command["proposal_refs"].append("range")
        command["change_set"].append(dict(change, proposal_id="range", snapshot_ref=sid,
            lifecycle="selected", actual_setting_changed=False))
    alignment = case[1]["store"].get_alignment(b["alignment_ref"], session_id=b["session_id"])
    pairs = alignment.model_dump(mode="json")["pairs"]
    window = dict(start_ms=pairs[0]["target"]["expected_onset_ms"],
                  end_ms=pairs[-1]["target"]["expected_offset_ms"])
    common = dict(source_snapshot_ref=sid, source_attempt_id=b["attempt_id"],
                  quality_ref=b["quality_ref"], query_snapshot_ref=sid,
                  query_state_version=b["state_version"])
    index = {}
    for ref, kind, values in [
        (sid, "analysis_snapshot", dict(source_snapshot=b)),
        ("segment", "get_segment_evidence", dict(common, alignment_ref=b["alignment_ref"],
            pairs=pairs, range=limits, wrong_count=0, missed_count=1, evaluable_count=4, unknown_count=0)),
        ("tracking", "get_tracking_summary", dict(common, window=window, clock_id=b["clock_id"],
                                                  unknown_intervals=[])),
    ]:
        index[ref] = dict(evidence_ref=ref, kind=kind, session_id=b["session_id"],
                          attempt_id=b["attempt_id"], exercise_ref=b["exercise_ref"],
                          versions=t["expected_versions"],
                          values={k: dict(value=v, unit=None) for k, v in values.items()})
    plan["evidence_refs"] = list(index)
    plan["claims"] = []
    for ref, fields in [("segment", ("range", "wrong_count", "missed_count", "unknown_count",
                                      "evaluable_count")), ("tracking", ("unknown_intervals",))]:
        for field in fields:
            plan["claims"].append(dict(evidence_ref=ref, field=field, **index[ref]["values"][field]))
    ids["evidence_index"] = sid
    if fault != "missing":
        packet["evidence_index"] = index
    if fault == "wrong_count":
        index["segment"]["values"]["wrong_count"]["value"] = 2
        plan["claims"][1]["value"] = 2
    if fault == "pair":
        pairs[0]["classification"] = "wrong"
    if fault == "scope":
        index["tracking"]["session_id"] = "other"
    if fault == "window":
        window["start_ms"] = 0
    if fault == "unit":
        plan["claims"][1]["unit"] = "ms"
    report, _, _ = run()
    assert "applied" in labels(report)
    assert ("focus" in labels(report)) == (fault is None)

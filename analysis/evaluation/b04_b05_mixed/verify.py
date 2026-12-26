"""Read-only integration probes. No command dispatch, new evidence IDs or follow-up."""
import hashlib
import io
import json
import sys
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

from pydantic import ValidationError
from pthoven_analysis.b06 import B06Context, B06Request, run_b06
from pthoven_analysis.b07 import B07Context, B07Request, run_b07
from pthoven_analysis.contracts import FrozenPracticeConfig, PracticeSnapshot
from pthoven_analysis.execution import ExecutionState
from pthoven_analysis.intervention import InterventionEvidence, PredeclaredReview, ReviewCriterion
from pthoven_analysis.report_contracts import (
    EvidenceBundle, ReportCompositionRequest, ReportEvidenceReference, ReportPolicy, ReportRequest,
)
from pthoven_analysis.report_evidence import assemble_report_evidence
from pthoven_analysis.report_storage import ReportStore
from pthoven_analysis.storage import PracticeStore

OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[1]
LOCAL = Path(sys.argv[1])
SE = "81ca8a9553843f2b67aa713ded73e640e67c71f3"
PREFIX = "vision/examples/outputs/b04_b05_mixed/"
EX = ROOT / "examples"
sha = lambda data: hashlib.sha256(data).hexdigest()


def read_folder(files):
    manifest = json.loads(files["manifest.json"])
    for item in manifest["files"]:
        data = files[item["path"]]
        assert (len(data), sha(data)) == (item["bytes"], item["sha256"])
    packet = json.loads(files["mixed_execution.json"])
    assert len(manifest["files"]) == 11
    assert set(files) == {"manifest.json", "README.md"} | {i["path"] for i in manifest["files"]}
    for name in files.keys() - {"README.md", "manifest.json", "mixed_execution.json"}:
        assert packet[name[:-5]] == json.loads(files[name])
    assert packet["execution_context"]["source_execution_sha256"] == manifest["source_execution_sha256"]
    return packet, manifest


def inputs():
    local = {p.name: p.read_bytes() for p in LOCAL.iterdir() if p.is_file()}
    local_zip = LOCAL.parents[1] / "b04_b05_mixed.zip"
    if local_zip.exists():
        with zipfile.ZipFile(local_zip) as archive:
            assert {Path(k).name:archive.read(k) for k in archive.namelist()} == local
    with zipfile.ZipFile(ROOT/"build/se-handoff-readonly.zip") as z:
        assert z.comment.decode() == SE
        remote = {k[len(PREFIX):]: z.read(k) for k in z.namelist()
                  if k.startswith(PREFIX) and not k.endswith("/")}
        packet, lm = read_folder(local)
        with zipfile.ZipFile(io.BytesIO(z.read(PREFIX[:-1]+".zip"))) as archive:
            assert {Path(k).name:archive.read(k) for k in archive.namelist()} == remote
        other, rm = read_folder(remote)
        assert local.keys() == remote.keys()
        source = z.read(packet["execution_context"]["source_execution_file"])
    assert sha(source) == rm["source_execution_sha256"]
    assert sha(source.replace(b"\n", b"\r\n")) == lm["source_execution_sha256"]
    differences = {}
    for name in sorted(local):
        a, b = local[name], remote[name]
        differences[name] = dict(local_sha256=sha(a), se_sha256=sha(b), identical=a == b,
                                 equal_after_lf=a.replace(b"\r\n", b"\n") == b)
    for key in packet:
        if key == "execution_context":
            assert {k for k in packet[key] if packet[key][k] != other[key][k]} == {
                "exported_at", "source_execution_sha256"}
        else:
            assert packet[key] == other[key]
    run = json.loads(source)
    assert run["b04"]["data"] == packet["validated_plan"]
    assert run["b05"]["data"] == packet["command_ticket"]
    assert run["client"] == packet["application_results"]
    assert run["reconciliation"]["data"] == packet["intervention_record"]
    assert any(t["node"] == "S-11" and t["result"]["data"] == packet["coach_plan"]
               for t in run["b04_trace"])
    for k in ("final_live", "initial_live"):
        assert run[k] == packet["execution_context"][k]
    assert run["next_attempt_config"] == packet["next_attempt_config"]
    return packet, dict(se_commit=SE, files=differences, manifest_entries_checked_each=11,
                        local_zip_checked=local_zip.exists(), se_zip_checked=True,
                        source_matches_after_crlf=True, local_export=packet["execution_context"]["exported_at"],
                        se_export=other["execution_context"]["exported_at"],
                        execution_outcomes={k:run[k]["outcome"] for k in ("b04","b05","reconciliation")})


def errors(model, data):
    try:
        model.model_validate(data)
    except ValidationError as exc:
        return [dict(field=".".join(map(str, e["loc"])), type=e["type"], message=e["msg"])
                for e in exc.errors()]
    return []


def links(p):
    c, v, t, ack, r, x, client = [p[k] for k in (
        "coach_plan", "validated_plan", "command_ticket", "application_ack",
        "intervention_record", "execution_context", "application_results")]
    s = PracticeSnapshot.model_validate_json(json.dumps(p["baseline_snapshot"]))
    before, after = x["initial_live"], x["final_live"]
    assert s.snapshot_id == c["snapshot_ref"] == t["snapshot_ref"] == x["baseline_snapshot_ref"]
    assert s.actual_config_ref == x["baseline_actual_config_ref"]
    assert s.session_id == t["session_id"] == ack["session_id"] == x["session_id"]
    assert s.attempt_id == t["attempt_ref"] == x["baseline_attempt_ref"] == before["attempt_id"]
    assert s.exercise_ref == x["exercise_ref"] == t["exercise_ref"]
    assert s.clock_id == t["clock_id"] == x["applied_clock_id"] == ack["client_clock_id"]
    for live in (before, after, client["state"]):
        assert (live["session_id"],live["clock_id"],live["exercise_ref"]) == (
            s.session_id,s.clock_id,s.exercise_ref)
    assert c["decision_id"] == v["plan_ref"] == t["decision_id"]
    assert c["proposal_refs"] == t["proposal_refs"] == [a["proposal_id"] for a in t["change_set"]]
    assert all(v[k] == t[k] for k in v.keys() & t.keys())
    assert t["issued_at"] <= t["deadline"] <= t["expires_at"]
    assert t["command_id"] == ack["command_id"] == r["command_ref"]
    assert t["lifecycle"] == "queued" and ack["result"] == "applied" and r["lifecycle"] == "confirmed_applied"
    assert t["expected_versions"] == before["versions"]
    for key in ("command_epoch","calibration_version","geometry_version"):
        assert getattr(s,key) == before["versions"][key] == after["versions"][key]
    assert s.actual_config.config_version == before["versions"]["config_version"] == 1
    assert after["versions"]["config_version"] == 2
    assert t["expected_phase"] == before["phase"] == "running"
    assert t["apply_at"] == "next_segment" and c["action"] == "intervene"
    assert s.actual_config.model_dump() == before["actual_config"]
    assert s.command_epoch == t["command_epoch"] == before["versions"]["command_epoch"]
    assert ack["actual_versions"] == r["actual_versions"] == after["versions"]
    assert ack["applied_at_ms"] == r["applied_at_ms"] >= s.end_ms
    assert after["attempt_id"] == ack["effective_attempt_ref"] == r["effective_attempt_ref"] == x["effective_attempt_ref"]
    assert x["effective_attempt_is_test_identifier"] and not x["after_practice_data_available"]
    assert x["applied_actual_config_ref"] is x["review_declaration_ref"] is None
    assert r["requested_values"] == [{k:a[k] for k in ("operation","arguments")} for a in t["change_set"]]
    assert t["change_set"][0]["snapshot_ref"] == s.snapshot_id
    assert client["waiting"]["data"] is None and client["waiting"]["outcome"] == "wait_for_boundary"
    assert client["commits"] == 1 and client["restored_commits"] == 0
    assert client["applied"]["outcome"] == "applied"
    assert client["duplicate"]["outcome"] == client["restored_duplicate"]["outcome"] == "duplicate_ack"
    assert all(client[k]["data"] == ack for k in ("applied","duplicate","restored_duplicate"))
    assert client["probe"]["command_ack"] == ack
    assert client["state"] == dict(after, attempt_id=s.attempt_id)
    raw = r["actual_values"]
    assert raw == ack["applied_values"] == p["next_attempt_config"]
    config = {k:raw[k] for k in FrozenPracticeConfig.model_fields}
    assert FrozenPracticeConfig.model_validate(config).model_dump() == after["actual_config"]
    assert raw["phase"] == after["phase"] and config["config_version"] == after["versions"]["config_version"]
    assert all(config[k] == t["change_set"][0]["arguments"][k] for k in ("start_index","end_index"))
    index = p["evidence_index"]
    for ref, item in index.items():
        assert (item["evidence_ref"],item["session_id"],item["attempt_id"],item["exercise_ref"],
                item["versions"]) == (ref,s.session_id,s.attempt_id,s.exercise_ref,before["versions"])
        if ref != s.snapshot_id:
            assert item["values"]["query_snapshot_ref"]["value"] == s.snapshot_id
    assert index[s.snapshot_id]["values"]["source_snapshot"]["value"] == p["baseline_snapshot"]
    assert set(c["evidence_refs"]) <= index.keys()
    for claim in c["claims"]:
        assert claim["evidence_ref"] in c["evidence_refs"]
        assert index[claim["evidence_ref"]]["values"][claim["field"]] == {
            "value":claim["value"],"unit":claim["unit"]}
    segment = next(i["values"] for i in index.values() if i["kind"]=="get_segment_evidence"
                   and i["values"]["range"]["value"]=={"start_index":4,"end_index":5})
    a,b = segment["pairs"]["value"]
    assert a["target"]["midi_note"] == 64 and a["event"]["midi_note"] == 67
    assert a["classification"] == "wrong" and b["classification"] == "missed"
    assert [i["target"]["note_index"] for i in (a,b)] == [4,5]
    assert s.metrics.matched_note_ratio == 7/9 and s.metrics.timing_mae_ms == 345/7
    return s, config, dict(context=x, command=t["command_id"], intervention=r["intervention_id"],
        decision=c["decision_id"], validation=v["validation_id"], claims_checked=len(c["claims"]),
        references_checked=len(c["evidence_refs"]), index_checked=len(index),
        outcomes={k:client[k]["outcome"] for k in ("waiting","applied","duplicate","restored_duplicate")},
        commits=client["commits"], restored_commits=client["restored_commits"],
        state_attempt=client["state"]["attempt_id"], applied_values=raw, applied_at_ms=ack["applied_at_ms"])


def probe_b06(p, s, config, store, state):
    r, x = p["intervention_record"], p["execution_context"]
    criteria = p["coach_plan"]["review_criteria"]
    partial = {k:r[k] for k in r.keys() & InterventionEvidence.model_fields.keys()}
    partial.update(session_id=x["session_id"], baseline_snapshot_ref=x["baseline_snapshot_ref"],
                   actual_config=config, applied_clock_id=x["applied_clock_id"],
                   actual_config_ref=x["applied_actual_config_ref"],
                   review_declaration_ref=x["review_declaration_ref"],
                   evidence_refs=(r["command_ref"],s.snapshot_id))
    # Negative test only. Do not supply missing identifiers. run_b06 revalidates
    # the envelope before reading any records. No validation in DH is changed.
    invalid = B06Request.model_construct(before_snapshot_ref=s.snapshot_id,
        intervention=InterventionEvidence.model_construct(**dict(partial,
            actual_config=FrozenPracticeConfig.model_validate(config))), review=None)
    response = run_b06(invalid, B06Context(session_id=s.session_id,command_epoch=s.command_epoch),
                       store, state)
    assert response.status == "error" and response.data is None
    return dict(raw_record_errors=errors(InterventionEvidence,r),
        config_errors=errors(FrozenPracticeConfig,r["actual_values"]),
        joined_probe_errors=errors(InterventionEvidence,partial),
        review_errors=errors(PredeclaredReview,dict(criteria=tuple(criteria))),
        criteria={c["criterion_id"]:errors(ReviewCriterion,c) for c in criteria},
        request_errors=errors(B06Request,invalid.model_dump()),
        api_negative_probe=response.model_dump(mode="json"),valid_request_available=False,
        effect=None)


def probe_b07(p, s, store, reports, state, external):
    prior = json.loads((EX/"report_outputs/mixed_report.json").read_bytes())
    assert prior["session_id"] == s.session_id and prior["attempt_ids"] == [s.attempt_id]
    scope = dict(session_id=s.session_id,attempt_ids=(s.attempt_id,))
    refs = [ReportEvidenceReference(evidence_kind="practice_snapshot", evidence_ref=s.snapshot_id, **scope)]
    # Probe external lookups with the original identifiers only. command_id
    # is an ACK lookup key for this test, not a newly assigned ACK ID.
    if external:
        for kind, key in (("intervention_record",p["intervention_record"]["intervention_id"]),
                          ("application_ack",p["application_ack"]["command_id"])):
            refs.append(ReportEvidenceReference(evidence_kind=kind,evidence_ref=key,
                                               session_id=s.session_id,attempt_ids=()))
    bundle = EvidenceBundle(references=tuple(refs),**scope)
    req = ReportRequest(report_id=prior["report_id"], purpose="synthetic_example",**scope)
    evidence = assemble_report_evidence(req,bundle,store)
    request = B07Request(composition=ReportCompositionRequest(report_request=req,
        evidence_bundle=bundle,policy=ReportPolicy(policy_version=prior["policy_version"])))
    ctx = B07Context(session_id=s.session_id, command_epoch=s.command_epoch,
                     allowed_attempt_ids=(s.attempt_id,))
    result = run_b07(request,ctx,store,reports,state)
    if result.data:
        report = result.data.report
        assert reports.get_report(report.report_id,session_id=s.session_id) == report
        for claim in report.verified_claims:
            if claim.claim_type == "numeric_fact":
                assert claim.value == getattr(s.metrics,claim.metric_name)
                assert s.snapshot_id in claim.evidence_refs
            assert claim.claim_type not in ("actual_action","conditional_change")
        if not external:
            assert report.model_dump(mode="json") == prior
    return dict(unavailable=[v.model_dump(mode="json") for v in evidence.unavailable_evidence],
                caveats=evidence.caveats,api=result.model_dump(mode="json"))


def main():
    if not __debug__:
        raise RuntimeError("Run without -O")
    packet, provenance = inputs()
    s, config, identities = links(packet)
    original = PracticeStore(EX/"outputs/practice_records.jsonl")
    assert original.get_snapshot(s.snapshot_id,session_id=s.session_id) == s
    def state():
        return ExecutionState(session_id=s.session_id,command_epoch=s.command_epoch,
                              cancelled=False,session_ended=False)
    with TemporaryDirectory() as temp:
        path = Path(temp)
        output = dict(source=provenance,links=identities,
            coach_plan_reference_errors=errors(ReportEvidenceReference,dict(
                evidence_kind="coach_plan",evidence_ref=packet["coach_plan"]["decision_id"],
                session_id=s.session_id,attempt_ids=(s.attempt_id,))),
            b06=probe_b06(packet,s,config,original,state))
        for label, store, external in (
                ("without_dh_record", PracticeStore(path/"empty.jsonl"),True),
                ("dh_baseline",original,False), ("dh_with_external_refs",original,True)):
            item = probe_b07(packet,s,store,ReportStore(path/f"{label}.jsonl"),state,external)
            assert item["api"]["outcome"] == {
                "without_dh_record":"withheld_report","dh_baseline":"verified",
                "dh_with_external_refs":"partially_supported"}[label]
            output[label] = item
            print(label,item["api"]["status"],item["api"]["outcome"],
                  [u["reason_code"] for u in item["unavailable"]])
    (OUT/"results.json").write_text(json.dumps(output,ensure_ascii=False,indent=2,
                                               allow_nan=False)+"\n",encoding="utf8")
    print(output["b06"]["api_negative_probe"])


if __name__ == "__main__":
    main()

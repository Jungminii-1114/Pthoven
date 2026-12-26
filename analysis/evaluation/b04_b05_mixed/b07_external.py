"""Replay the original offline packet without creating any intervention references."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from pthoven_analysis.b07 import B07Request, B07Context, run_b07
from pthoven_analysis.execution import ExecutionState
from pthoven_analysis.intervention_adapter import read_handoff
from pthoven_analysis.reassessment_readiness import check_readiness
from pthoven_analysis.report_contracts import (EvidenceBundle, ReportCompositionRequest,
    ReportEvidenceReference, ReportPolicy, ReportRequest)
from pthoven_analysis.report_external import KEYS, OfflineEvidenceReader
from pthoven_analysis.report_storage import ReportStore
from pthoven_analysis.report_verification import recheck_external_claims
from pthoven_analysis.storage import PracticeStore


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    here = Path(__file__).resolve().parent
    packet = read_handoff(args.directory)
    store = PracticeStore(here.parents[1] / "examples/outputs/practice_records.jsonl")
    ready = check_readiness(packet, store=store)
    b = ready.adaptation.baseline
    assert ready.status == "applied_evidence_pending" and ready.request is None
    scope = dict(session_id=b.session_id, attempt_ids=(b.attempt_id,))
    ids = {kind: packet[kind][key] if key else b.snapshot_id for kind, key in KEYS.items()}
    ids["practice_snapshot"] = b.snapshot_id
    refs = tuple(ReportEvidenceReference(evidence_ref=value, evidence_kind=kind, **scope)
                 for kind, value in ids.items())
    request = B07Request(composition=ReportCompositionRequest(
        report_request=ReportRequest(report_id="mixed-b07-external-v1", purpose="offline", **scope),
        evidence_bundle=EvidenceBundle(references=refs, **scope),
        policy=ReportPolicy(policy_version="offline-b07.v1")))
    context = B07Context(session_id=b.session_id, command_epoch=b.command_epoch,
                         allowed_attempt_ids=(b.attempt_id,))
    state = ExecutionState(session_id=b.session_id, command_epoch=b.command_epoch,
                           cancelled=False, session_ended=False)
    with TemporaryDirectory(dir=here) as temp:
        path = Path(temp) / "reports.jsonl"
        def run():
            return run_b07(request, context, store, ReportStore(path), lambda: state,
                           external_reader=OfflineEvidenceReader(args.directory))
        result = run()
        assert result.status == "success", result.model_dump_json()
        report = result.data.report
        for section in report.rendered_sections:
            print(section.title, *section.lines, sep="\n")
        assert result.outcome == "verified" and result.data.newly_stored
        assert {c.claim_id.split(":")[1] for c in report.verified_claims
                if c.claim_id.startswith("external:")} == {"issued", "focus", "applied", "readiness"}
        assert all(f.status == "supported" for f in report.verification_findings)
        assert not any(c.claim_type == "conditional_change" for c in report.verified_claims)
        saved = ReportStore(path).get_report(report.report_id, session_id=b.session_id)
        assert saved == report
        audit = recheck_external_claims(saved, request.composition, store,
                                        OfflineEvidenceReader(args.directory))
        assert len(audit) == 4 and all(f.status == "supported" for f in audit)
        retry = run()
        assert retry.data.report == report and not retry.data.newly_stored
        output = dict(source="original b04_b05_mixed", request=request.model_dump(mode="json"),
                      readiness=ready.status, blockers=ready.blockers, effect=None,
                      reloaded=True, identical_retry=True, api=result.model_dump(mode="json"),
                      stored_audit=[f.model_dump(mode="json") for f in audit])
        (here / "b07_external.json").write_text(
            json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (here / "b07_external.jsonl").write_bytes(path.read_bytes())
        lines = ["# Mixed 연습 보고서", ""]
        for section in report.rendered_sections:
            lines.extend([f"## {section.title}", "", *(f"- {s}" for s in section.lines), ""])
        lines.extend(["## S-19 주장별 검증 결과", "", "| 주장 ID | 판정 | 근거 코드 |",
                      "|---|---|---|"])
        for f in report.verification_findings:
            lines.append(f"| {f.claim_id} | {f.status} | {', '.join(f.reason_codes)} |")
        (here / "B07_MIXED_REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()

"""Read the original, separate Clean and Mixed sessions. Never load supplemental hands."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from pthoven_analysis.b07 import B07Request, B07Context, run_b07
from pthoven_analysis.evaluation_links import EvaluationSources
from pthoven_analysis.execution import ExecutionState
from pthoven_analysis.fixtures import prepare_b03_fixture
from pthoven_analysis.hand_storage import HandEvaluationStore
from pthoven_analysis.report_contracts import (ReportEvidenceReference, ReportCompositionRequest,
    ReportRequest, ReportPolicy, EvidenceBundle)
from pthoven_analysis.report_storage import ReportStore
from pthoven_analysis.storage import PracticeStore
from pthoven_analysis.tempo_contracts import TempoEvaluationResult
from pthoven_analysis.tempo_storage import TempoEvaluationStore

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def main():
    fixtures = ROOT / "tests/fixtures/b03"
    practice = PracticeStore(ROOT / "examples/outputs/practice_records.jsonl")
    for name in ("clean", "mixed"):
        case = prepare_b03_fixture(fixtures / f"b03-{name}.json", fixtures / "pleyel-rondo-m1-4.json")
        sid, key = case.context.session_id, case.request.snapshot_id
        scope = dict(session_id=sid, attempt_ids=(case.context.attempt_id,))
        with TemporaryDirectory(dir=HERE) as tmp:
            path = Path(tmp)
            tempo = TempoEvaluationStore(path / "tempo")
            original = ROOT / "examples/tempo_outputs" / f"{name}.json"
            tempo.save(TempoEvaluationResult.model_validate_json(original.read_bytes()))
            inputs = {(sid, key): case.request}
            sources = EvaluationSources(lambda session, ref: inputs.get((session, ref)),
                                        HandEvaluationStore(path / "empty"), tempo)
            references = tuple(ReportEvidenceReference(evidence_kind=k, evidence_ref=key, **scope)
                               for k in ("practice_snapshot", "hand_evaluation", "tempo_evaluation"))
            request = B07Request(composition=ReportCompositionRequest(
                report_request=ReportRequest(report_id=f"{name}-metrics", purpose="offline", **scope),
                policy=ReportPolicy(policy_version="offline.v1"),
                evidence_bundle=EvidenceBundle(references=references, **scope)))
            ctx = B07Context(session_id=sid, command_epoch=case.context.command_epoch,
                             allowed_attempt_ids=scope["attempt_ids"])
            state = ExecutionState(session_id=sid, command_epoch=ctx.command_epoch,
                                   cancelled=False, session_ended=False)
            reports = ReportStore(path / "report.jsonl")
            node = run_b07(request, ctx, practice, reports, lambda: state, evaluation_sources=sources)
            assert node.outcome == "partially_supported", node.model_dump_json()
            report = node.data.report
            assert reports.get_report(report.report_id, session_id=sid) == report
            assert any(c.claim_id.startswith("evaluation:tempo:") for c in report.verified_claims)
            assert any("HAND_EVALUATION_MISSING" in c.statement for c in report.verified_claims)
            assert not any(c.claim_type == "conditional_change" for c in report.verified_claims)
            output = dict(source=f"original B03 {name}", hands=None,
                          tempo=tempo.get_by_snapshot(key, session_id=sid).metrics.model_dump(mode="json"),
                          api=node.model_dump(mode="json"))
            (HERE / f"{name}.json").write_text(json.dumps(output, ensure_ascii=False, indent=2)+"\n",
                                               encoding="utf8")
            lines = [f"# {name.title()} 연주 보고서", ""]
            for section in report.rendered_sections:
                lines.extend([f"## {section.title}", "", *("- "+line for line in section.lines), ""])
            (HERE / f"{name}.md").write_text("\n".join(lines), encoding="utf8")
            print(name, node.outcome, output["tempo"]["estimated_bpm"])


if __name__ == "__main__":
    main()

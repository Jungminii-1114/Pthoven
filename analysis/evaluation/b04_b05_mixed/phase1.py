"""Replay only original inputs. No fabricated references or runtime IDs."""
import argparse
import hashlib
import json
from pathlib import Path

from pthoven_analysis.intervention_adapter import read_handoff
from pthoven_analysis.reassessment_readiness import check_readiness
from pthoven_analysis.storage import PracticeStore


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    packet = read_handoff(args.directory)
    here = Path(__file__).resolve().parent
    store = PracticeStore(here.parents[1] / "examples/outputs/practice_records.jsonl")
    result = check_readiness(packet, store=store)
    assert result.status == "applied_evidence_pending" and result.request is None
    assert result.adaptation.stage == "confirmed_applied"
    assert result.adaptation.phase == "running"
    assert result.adaptation.fields["actual_config"].config_version == 2
    assert set(result.blockers) == {
        "ACTUAL_CONFIG_REF_MISSING", "REVIEW_DECLARATION_REF_MISSING",
        "PREDECLARED_REVIEW_MISSING", "TEST_ATTEMPT_ONLY", "AFTER_PRACTICE_UNAVAILABLE",
        "FOLLOWUP_SNAPSHOT_REF_MISSING", "COMPARISON_INPUTS_MISSING",
    }
    assert len(result.adaptation.supported) == 3
    output = dict(source="original b04_b05_mixed (synthetic baseline, offline client)",
                  sha256={k: hashlib.sha256((args.directory / f"{k}.json").read_bytes()).hexdigest()
                          for k in packet},
                  readiness=result.model_dump(mode="json", exclude={"adaptation": {"baseline"}}),
                  b06_called=False, result=None)
    print(result.status, *result.blockers, sep="\n")
    (here / "phase1_mixed.json").write_text(
        json.dumps(output, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()

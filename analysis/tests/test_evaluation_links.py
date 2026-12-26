"""DH-only synthetic intervention. Neither original handoff session is used."""
from dataclasses import replace
import json
import os
from pathlib import Path

import pytest

from test_alignment import context, exercise
from test_s07 import request_factory
from test_event_alignment import make_event
from test_quality_masking import make_interval, make_quality

from pthoven_analysis.b03 import run_b03, B03Request
from pthoven_analysis.b06 import B06Context, B06ExecutionState, B06Request, run_b06
from pthoven_analysis.b07 import B07Context, B07Request, run_b07
from pthoven_analysis.comparison import ComparisonPolicy
from pthoven_analysis.comparison_storage import ComparisonStore
from pthoven_analysis.contracts import EvaluationWindow
from pthoven_analysis.evaluation_links import EvaluationSources
from pthoven_analysis.hand_contracts import Assignment, Observation, HandInputs, HandQuality, Gap
from pthoven_analysis.hand_evaluation import run_hand_evaluation
from pthoven_analysis.hand_storage import HandEvaluationStore
from pthoven_analysis.intervention import InterventionEvidence
from pthoven_analysis.report_contracts import (EvidenceBundle, ReportCompositionRequest,
    ReportEvidenceReference, ReportPolicy, ReportRequest)
from pthoven_analysis.report_storage import ReportStore
from pthoven_analysis.storage import PracticeStore
from pthoven_analysis.tempo_evaluation import run_tempo_evaluation
from pthoven_analysis.tempo_contracts import TempoPolicy
from pthoven_analysis.tempo_storage import TempoEvaluationStore


@pytest.fixture
def session(tmp_path, request_factory, context):
    def build(end=7, fault=None, bpm=75, drift=0, hand_minimum=1):
        practice = PracticeStore(tmp_path / "practice.jsonl")
        comparisons = ComparisonStore(tmp_path / "comparisons.jsonl")
        hands, tempo = HandEvaluationStore(tmp_path / "h"), TempoEvaluationStore(tmp_path / "t")
        inputs, snapshots = {}, []
        for step in (0, 1):
            start = step
            target = bpm if step else 60
            shift = step * 20000
            ctx = context.model_copy(deep=True)
            ctx.session_id = "dh-synthetic-sidecars"
            ctx.attempt_id = f"test-{step}"
            ctx.evidence_type = "synthetic_contract_fixture"
            ctx.start_ms += shift
            ctx.end_ms += shift
            ctx.actual_config = ctx.actual_config.model_copy(update=dict(
                start_index=start, end_index=end, bpm=float(target), config_version=step+1))
            source = request_factory().model_copy(deep=True)
            source.alignment_id = f"align-{step}"
            source.exercise.notes = [source.exercise.notes[i%4].model_copy(update=dict(
                note_index=i, note_id=f"n{i}", onset_quarter=float(i))) for i in range(8)]
            if step and fault == "score":
                source.exercise.time_signature = (3, 4)
            source.virtual_inputs.session_id = ctx.session_id
            source.virtual_inputs.attempt_id = ctx.attempt_id
            source.virtual_inputs.events = []
            source.time_origin_ms += shift
            source.origin_quarter = float(start)
            source.evaluation_windows = {}
            q = make_quality([make_interval(ctx.start_ms, ctx.end_ms)], [])
            q.quality_id, q.config_version = f"quality-{step}", step+1
            q.session_id, q.clock_id, q.attempt_id = ctx.session_id, ctx.clock_id, ctx.attempt_id
            source.quality = q
            assignments, observations = [], []
            quality = {h: HandQuality(quality_id=f"{h}-{step}", evidence_refs=[f"track-{step}"],
                usable_intervals=[EvaluationWindow(start_ms=ctx.start_ms, end_ms=ctx.end_ms)],
                unknown_intervals=[]) for h in ("left", "right")}
            for i in range(start, end+1):
                onset = source.time_origin_ms + (i-start)*60000/target
                window = EvaluationWindow(start_ms=onset-200, end_ms=onset+200)
                source.evaluation_windows[i] = window
                hand = "right" if i%2 else "left"
                if step and i == 2:
                    quality["left"].unknown_intervals.append(Gap(**window.model_dump(), reasons=["GAP"]))
                if step and i == 1 and fault == "assignment":
                    hand = "left"
                assignments.append(Assignment(note_id=f"n{i}", expected_hand=hand, source="test"))
                if not step and i == 7:
                    continue
                note = source.exercise.notes[i]
                event = make_event(event_id=f"e-{step}-{i}", session_id=ctx.session_id,
                    attempt_id=ctx.attempt_id, config_version=step+1, clock_id=ctx.clock_id,
                    t_ms=onset + ((i-start)*drift if step else 100 if i == 2 else 0),
                    midi_note=67 if not step and i == 4 else note.midi_note)
                source.virtual_inputs.events.append(event)
                actual = "left" if not step and i == 5 else hand
                if step and i == 3:
                    actual = None
                observations.append(Observation(event_id=event.event_id, track_id=event.track_id,
                    observed_hand=actual, evidence_refs=[event.event_id]))
            req = B03Request(alignment_request=source, snapshot_id=f"snapshot-{step}",
                state_version=step+1, actual_config_ref=f"actual-{step}",
                previous_snapshot_ref="snapshot-0" if step else None,
                intervention_refs=["test-link"] if step else [])
            inputs[(ctx.session_id, req.snapshot_id)] = req
            node = run_b03(req, ctx, practice)
            assert node.data, node.model_dump_json()
            snapshot = node.data.snapshot
            snapshots.append(snapshot)
            side = HandInputs(schema_version="hand-inputs.v1", session_id=ctx.session_id,
                attempt_id=ctx.attempt_id, clock_id=ctx.clock_id, exercise_ref=ctx.exercise_ref,
                alignment_ref=source.alignment_id, session_quality_ref=q.quality_id,
                command_epoch=1, calibration_version=1, geometry_version=1, config_version=step+1,
                quality_policy_version="q1", assignment_version="a1",
                identity_policy_version="i2" if step and fault=="hand_policy" else "i1",
                assignments=assignments, observations=observations, quality=quality)
            h = run_hand_evaluation(req, ctx, node.data, side)
            policy = TempoPolicy(accuracy_penalty=2 if step and fault=="tempo_policy" else 1)
            t = run_tempo_evaluation(req, ctx, node.data, policy)
            if step and fault == "hand_ref":
                h.inputs.alignment_ref = "different"
            if step and fault == "tempo_ref":
                t.quality_ref = "different"
            if step and fault == "tempo_note":
                t.intervals[0].start_note_ids = ["unrelated"]
            hands.save(h)
            tempo.save(t)

        a, b = snapshots
        evidence = InterventionEvidence(intervention_id="test-link", command_ref="test-command",
            session_id=a.session_id, baseline_snapshot_ref=a.snapshot_id, lifecycle="confirmed_applied",
            effective_attempt_ref=b.attempt_id, actual_config=b.actual_config,
            actual_config_ref=b.actual_config_ref, applied_at_ms=a.end_ms+100, applied_clock_id=b.clock_id,
            review_declaration_ref=None, reconciliation_reason=None, evidence_refs=("test-command",))
        policy = ComparisonPolicy(policy_version="sidecar-test", min_evaluable_notes=hand_minimum,
            min_timing_samples=hand_minimum, max_excluded_note_ratio=1, max_timing_excluded_ratio=1)
        request = B06Request(comparison_id="sidecar-comparison", review_event_id="test-event",
            before_snapshot_ref=a.snapshot_id, after_snapshot_ref=b.snapshot_id,
            intervention=evidence, review=None, policy=policy)
        ctx6 = B06Context(session_id=a.session_id, command_epoch=1)
        state = B06ExecutionState(**ctx6.model_dump(), cancelled=False, session_ended=False)
        sources = EvaluationSources(lambda sid, ref: inputs.get((sid, ref)), hands, tempo)
        args = request, ctx6, practice, lambda: state
        original = run_b06(*args)
        node = run_b06(*args, comparison_store=comparisons, evaluation_sources=sources)
        assert node.status == "success", node.model_dump_json()
        assert original.data.reassessment_event == node.data.reassessment_event
        assert original.data.intervention_comparison == node.data.intervention_comparison
        assert original.data.comparability_report == node.data.comparability_report
        assert "evaluation_comparison" not in original.data.model_dump()
        return node, practice, comparisons, sources, state, snapshots
    return build


def report(session_data, path, sources=None):
    node, practice, comparisons, original, state, snapshots = session_data
    scope = dict(session_id=state.session_id, attempt_ids=tuple(s.attempt_id for s in snapshots))
    refs = [ReportEvidenceReference(session_id=s.session_id, attempt_ids=(s.attempt_id,),
        evidence_ref=s.snapshot_id, evidence_kind=kind) for s in snapshots
        for kind in ("practice_snapshot", "hand_evaluation", "tempo_evaluation")]
    refs.append(ReportEvidenceReference(**scope, evidence_ref=node.data.comparison_id,
                                       evidence_kind="evaluation_comparison"))
    req = B07Request(composition=ReportCompositionRequest(
        report_request=ReportRequest(report_id="sidecar-report", purpose="test", **scope),
        policy=ReportPolicy(policy_version="sidecar-test"),
        evidence_bundle=EvidenceBundle(references=tuple(refs), **scope)))
    ctx = B07Context(session_id=state.session_id, command_epoch=1, allowed_attempt_ids=scope["attempt_ids"])
    out = run_b07(req, ctx, practice, ReportStore(path), lambda: state,
                  ComparisonStore(comparisons.path), evaluation_sources=sources or original)
    assert out.status == "success", out.model_dump_json()
    assert ReportStore(path).get_report("sidecar-report", session_id=state.session_id) == out.data.report
    return out


def test_common_evidence(session, tmp_path):
    data = session()
    ext = data[0].data.evaluation_comparison
    assert not ext.hand_issues and not ext.tempo_issues, ext
    assert "TEMPO_CHANGED" in ext.changed_conditions and "PRACTICE_RANGE_CHANGED" in ext.changed_conditions
    metrics = {x.metric: x for x in (*ext.hand_changes, *ext.tempo_changes)}
    assert metrics["left.pitch_accuracy_ratio"].sample_ids == (("n4",), ("n6",))
    assert metrics["left.pitch_accuracy_ratio"].delta == 0.5
    assert metrics["left.timing_mae_ms"].sample_ids == (("n6",),)
    assert metrics["right.hand_compliance_ratio"].sample_ids == (("n1",), ("n5",))
    assert metrics["right.hand_compliance_ratio"].delta == 0.5
    assert metrics["right.strict_hand_accuracy_ratio"].denominator == 3
    assert metrics["right.strict_hand_accuracy_ratio"].before == pytest.approx(1/3)
    assert metrics["estimated_bpm"].sample_ids == (("n1", "n2"), ("n2", "n3"), ("n5", "n6"))
    assert metrics["estimated_bpm"].before == 60 and metrics["estimated_bpm"].after == 75
    assert metrics["tempo_cv"].before == pytest.approx((0.02/3)**0.5)
    assert metrics["tempo_stability_ratio"].after == 1
    assert metrics["tempo_error_ratio"].delta == metrics["tempo_accuracy_ratio"].delta == 0
    out = report(data, tmp_path / "report.jsonl")
    assert out.outcome == "verified", out.data.report.omitted_claims
    claims = out.data.report.verified_claims
    assert len([c for c in claims if c.claim_type == "conditional_change"]) == 13
    assert any("동일 조건" in c.statement for c in claims)
    assert not any("비교 수치가 없습니다" in c.statement for c in claims)
    if dest := os.getenv("B06_EVALUATION_OUTPUT"):
        directory = Path(dest)
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "evaluation.json").write_text(json.dumps(dict(source="DH synthetic only",
            b06=data[0].model_dump(mode="json"), b07=out.model_dump(mode="json")),
            ensure_ascii=False, indent=2)+"\n", encoding="utf8")
        lines = ["# 독립 합성 연습 비교", ""]
        for section in out.data.report.rendered_sections:
            lines.extend([f"## {section.title}", "", *("- "+s for s in section.lines), ""])
        (directory / "report.md").write_text("\n".join(lines), encoding="utf8")


@pytest.mark.parametrize("end,n", [(2, 1), (3, 2)])
def test_short(session, end, n):
    ext = session(end=end, bpm=60)[0].data.evaluation_comparison
    assert "TEMPO_CHANGED" not in ext.changed_conditions
    assert len(ext.tempo_changes) == 5
    for item in ext.tempo_changes:
        assert item.denominator == n
        if n == 1 or item.metric in ("tempo_cv", "tempo_stability_ratio"):
            assert item.delta is item.before is item.after is None
        else:
            assert item.before is not None and item.after is not None


@pytest.mark.parametrize("fault", ["assignment", "hand_policy", "tempo_policy", "hand_ref",
                                    "tempo_ref", "tempo_note"])
def test_incompatible(session, fault):
    ext = session(fault=fault)[0].data.evaluation_comparison
    if fault.startswith("tempo"):
        assert ext.tempo_issues and not ext.tempo_changes and ext.hand_changes
    else:
        assert ext.hand_issues and not ext.hand_changes and ext.tempo_changes


def test_source_not_found(session, tmp_path):
    data = session()
    node = report(data, tmp_path / "report.jsonl", replace(data[3], read_request=lambda s, r: None))
    assert node.outcome == "partially_supported"
    assert not any(c.claim_type == "conditional_change" for c in node.data.report.verified_claims)


def test_corrupt_comparison(session, tmp_path):
    data = session()
    path = data[2].path
    row = json.loads(path.read_text(encoding="utf8"))
    row["result"]["evaluation_comparison"]["hand_changes"][0]["delta"] = -0.5
    path.write_text(json.dumps(row)+"\n", encoding="utf8")
    node = report(data, tmp_path / "report.jsonl")
    assert node.outcome == "partially_supported"
    assert not any(c.claim_type == "conditional_change" for c in node.data.report.verified_claims)
    assert any(c.claim_id.startswith("evaluation:left:") for c in node.data.report.verified_claims)


def test_hand_minimum_by_axis(session):
    ext = session(hand_minimum=2)[0].data.evaluation_comparison
    values = {c.metric: c for c in ext.hand_changes}
    assert values["left.pitch_accuracy_ratio"].delta == 0.5
    timing = values["left.timing_mae_ms"]
    assert timing.denominator == 1 and timing.delta is timing.before is timing.after is None


def test_score_mismatch_even_with_same_exercise_id(session):
    ext = session(fault="score")[0].data.evaluation_comparison
    assert ext.hand_issues == ext.tempo_issues == ("SCORE_POLICY_MISMATCH",)
    assert not ext.hand_changes and not ext.tempo_changes


def test_same_bpm_different_speed(session):
    values = {x.metric: x for x in session(bpm=60, drift=20)[0].data.evaluation_comparison.tempo_changes}
    assert values["estimated_bpm"].after == pytest.approx(60000/1020)
    assert values["tempo_error_ratio"].delta == pytest.approx(1/51)
    assert values["tempo_accuracy_ratio"].delta == pytest.approx(-1/51)
    assert values["tempo_cv"].after == 0


def test_reopen_for_s19(session, tmp_path):
    data = session()
    original = data[3].tempo

    class ChangedTempo(TempoEvaluationStore):
        reads = 0

        def get_by_snapshot(self, snapshot_id, *, session_id):
            saved = super().get_by_snapshot(snapshot_id, session_id=session_id)
            if snapshot_id == "snapshot-1":
                self.reads += 1
                # Each stage reads the attempt and the pair separately.
                if self.reads > 2:
                    saved.alignment_ref = "changed-after-s18"
            return saved

    reader = ChangedTempo(original.directory)
    node = report(data, tmp_path / "report.jsonl", replace(data[3], tempo=reader))
    assert reader.reads == 4
    assert node.data.report.omitted_claims
    assert not any(c.claim_type == "conditional_change" for c in node.data.report.verified_claims)


def test_short_report(session, tmp_path):
    node = report(session(end=2), tmp_path / "report.jsonl")
    assert any("추정 BPM 변화 미측정" in c.statement for c in node.data.report.verified_claims)
    assert not any(c.metric_name == "estimated_bpm" for c in node.data.report.verified_claims)

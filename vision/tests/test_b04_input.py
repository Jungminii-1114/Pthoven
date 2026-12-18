"""B-02 연주 -> B-03 채점 -> B-04 코칭 입력. 모델은 대본으로 대신한다(논리만 확인)."""
import unittest

from pthoven_vision.b04_input import B04InputError, coaching_inputs
from pthoven_vision.coaching import dump, run_b04
from pthoven_vision.coaching_contracts import LiveControlState
import test_b03_handoff
from test_coaching import fixture


class B04InputTests(unittest.TestCase):
    def scored(self, **play):
        handoff = test_b03_handoff.HandoffTests("test_played_notes_are_matched")
        converted, counts = handoff.score(*handoff.play(**play))
        return handoff.result.data.snapshot, converted.quality, counts

    def runtime(self, snapshot, evidence, plan):
        ctx, _, _, _ = fixture()
        live = LiveControlState.model_validate(dict(session_id=snapshot.session_id, attempt_id=snapshot.attempt_id,
            exercise_ref=snapshot.exercise_ref, clock_id=snapshot.clock_id, phase="running",
            actual_config=dump(snapshot.actual_config), versions=dump(snapshot.versions()),
            observation_status=snapshot.observation_status, calibration_valid=True,
            user_resume_requested=False, finish_authorized=False))
        ctx.snapshot, ctx.evidence, ctx.live, ctx.current_state = snapshot, evidence, live, lambda: live
        ctx.model = lambda payload, **kw: {"tokens_used": 10, "plan": plan}
        trigger = dict(trigger_id="t1", kind="segment_end", session_id=snapshot.session_id,
                       attempt_id=snapshot.attempt_id, clock_id=snapshot.clock_id, t_ms=100)
        return run_b04(trigger, ctx)

    def plan(self, snapshot, claims):
        return dict(decision_id="d1", snapshot_ref=snapshot.snapshot_id, evidence_refs=snapshot.evidence_refs,
            action="keep_current", proposal_refs=[], claims=claims,
            rationale={"observation": "", "hypothesis": "", "reason": ""},
            review_criteria=[{"metric": "timing_sample_count", "minimum": 1}], user_message="계속 연습하세요")

    def test_b03_result_reaches_coaching_with_matching_claims(self):
        b03, quality, counts = self.scored()
        snapshot, evidence = coaching_inputs(b03, quality)
        self.assertEqual(snapshot.metrics["matched_note_count"], counts[0])
        metrics_ref, quality_ref = snapshot.evidence_refs
        claims = [dict(evidence_ref=metrics_ref, field="matched_note_count", value=counts[0], unit="count"),
                  dict(evidence_ref=quality_ref, field="unknown_interval_count", value=len(quality.unknown_intervals), unit="count")]
        out = self.runtime(snapshot, evidence, self.plan(snapshot, claims))
        self.assertEqual(out["outcome"], "validated", out)

    def test_wrong_claim_and_filled_unknown_are_rejected(self):
        b03, quality, _ = self.scored()
        snapshot, evidence = coaching_inputs(b03, quality)
        metrics_ref = snapshot.evidence_refs[0]
        self.assertIn("duration_mae_ms", evidence[metrics_ref].values["unavailable_reasons"])
        for claim in (dict(field="matched_note_count", value=99, unit="count"),
                      dict(field="duration_mae_ms", value=0.0, unit="ms")):
            with self.subTest(claim["field"]):
                out = self.runtime(snapshot, evidence, self.plan(snapshot, [dict(evidence_ref=metrics_ref, **claim)]))
                self.assertEqual(out["diagnostics"]["verify_evidence_bindings"]["status"], "failed", out)

    def test_unobserved_attempt_stops_at_quality_hold(self):
        b03, quality, _ = self.scored(lost=(0, 1, 2))
        snapshot, evidence = coaching_inputs(b03, quality)
        self.assertEqual(snapshot.observation_status, "hold_required")
        self.assertIsNone(evidence[snapshot.evidence_refs[0]].values["timing_mae_ms"]["value"])
        self.assertTrue(snapshot.unknown_intervals)
        out = self.runtime(snapshot, evidence, self.plan(snapshot, []))
        failed = [d["error_code"] for d in out["diagnostics"].values() if d.get("status") == "failed"]
        self.assertIn("SYSTEM_QUALITY_HOLD_REQUIRED", failed)

    def test_quality_from_another_attempt_is_rejected(self):
        b03, quality, _ = self.scored()
        for change, code in ((dict(quality_id="other"), "QUALITY_REF_MISMATCH"),
                             (dict(command_epoch=99), "QUALITY_COMMAND_EPOCH_MISMATCH")):
            with self.subTest(code), self.assertRaisesRegex(B04InputError, code):
                coaching_inputs(b03, quality.model_copy(update=change))


if __name__ == "__main__":
    unittest.main()

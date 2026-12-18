"""B-02 session -> adapter -> B-03 scoring, with synthetic hands only."""
import json
import math
import tempfile
import unittest
from pathlib import Path

import test_b02
from pthoven_analysis.b02_adapter import B02AdapterError, convert_input_run
from pthoven_analysis.b03 import B03Request, run_b03
from pthoven_analysis.contracts import AlignmentRequest, AttemptContext, ExerciseExcerpt, TimingPolicy
from pthoven_analysis.storage import PracticeStore

CYCLE = [0]*10 + [.4, 1, 1, 1, .4] + [0]*10  # 25 frames * 40 ms = one quarter at 60 BPM


class HandoffTests(unittest.TestCase):
    def play(self, cycles=3, *, skip=(), lost=(), hidden_ring=(), unacked=()):
        fingers = ["index", "ring"] if hidden_ring else ["index"]
        f = test_b02.B02SessionTests()
        f.setUp(fingers=fingers)
        f.calibrate(tuple(fingers))
        f.start()
        start = f.t
        for n in range(cycles):
            for lift in CYCLE:
                hands = [] if n in lost else f.hand({"index": 0 if n in skip else lift})
                if n in hidden_ring:
                    hands[0]["image_xy"][16][0] = 1.1
                proposals = f.send(hands=hands)["data"]["input"]["proposals"]
                if proposals and n not in unacked:
                    f.s.run.acknowledge(proposals[0]["decision_ref"],
                                        [{"event_id": p["event_id"], "emitted_ms": f.t+30.} for p in proposals], "clock-a")
        f.send()
        self.fixture = f
        self.notes = cycles
        # The browser export is JSON, so the adapter must work on its round trip.
        return json.loads(json.dumps(f.s.run.export())), start

    def context(self, start, **change):
        s = self.fixture.s
        return AttemptContext(**{**dict(
            session_id=s.session_id, attempt_id="attempt-1", exercise_ref="three-f4", clock_id="clock-a",
            input_source="camera_pose", evidence_type="synthetic_contract_fixture",
            start_ms=start, end_ms=start+1000*self.notes,
            calibration_version=s.calibration_version, geometry_version=s.geometry_version, command_epoch=s.epoch,
            actual_config=dict(bpm=60., start_index=0, end_index=self.notes-1, hint_level=0, config_version=1)), **change})

    def score(self, run, start, key="F4", midi=65):
        context = self.context(start)
        converted = convert_input_run(run, context)
        origin = start+600.  # The fixture returns to rest 15 frames into each cycle.
        notes = [dict(note_id=f"n{i}", note_index=i, midi_note=midi, virtual_key=key, onset_quarter=float(i),
                      duration_quarter=1., source_measure_id="m1") for i in range(self.notes)]
        request = B03Request(
            alignment_request=AlignmentRequest(
                alignment_id="alignment-1",
                exercise=ExerciseExcerpt(exercise_ref="three-f4", notes=notes, time_signature=(4, 4),
                    evaluation_policy=dict(assess_onsets=True, assess_duration=False, assess_velocity=False,
                                           observations_must_not_be_snapped_to_reference=True)),
                virtual_inputs=converted.batch, quality=converted.quality, time_origin_ms=origin, origin_quarter=0.,
                evaluation_windows={i: dict(start_ms=origin+1000*i-250, end_ms=origin+1000*i+250) for i in range(self.notes)},
                alignment_policy_version="test-window250.v1",
                timing_policy=TimingPolicy(policy_version="test.v1", time_field="t_ms", offset_policy="none", offset_ms=0.)),
            snapshot_id="snapshot-1", state_version=1, actual_config_ref="config-1",
            previous_snapshot_ref=None, intervention_refs=[])
        with tempfile.TemporaryDirectory() as folder:
            result = run_b03(request, context, PracticeStore(Path(folder) / "records.jsonl"))
        self.assertNotEqual(result.status, "error", result)
        self.result = result
        a = result.data.alignment
        return converted, (a.matched, a.wrong, a.missed, a.extra, a.unknown)

    def test_played_notes_are_matched(self):
        converted, counts = self.score(*self.play())
        self.assertEqual(counts, (3, 0, 0, 0, 0))
        self.assertEqual(converted.pending_event_ids, ())
        self.assertEqual({e.attempt_id for e in converted.batch.events}, {"attempt-1"})

    def test_visible_hand_without_tap_is_missed(self):
        self.assertEqual(self.score(*self.play(skip=(1,)))[1], (2, 0, 1, 0, 0))

    def test_lost_hand_is_unknown_not_missed(self):
        matched, _, missed, _, unknown = self.score(*self.play(lost=(1,)))[1]
        self.assertEqual((missed, unknown), (0, 1))
        self.assertEqual(matched, 2)

    def test_unacknowledged_note_is_unknown_not_missed(self):
        converted, counts = self.score(*self.play(unacked=(1,)))
        self.assertEqual(len(converted.pending_event_ids), 1)
        self.assertEqual((counts[0], counts[2], counts[4]), (2, 0, 1))

    def test_finger_gap_keeps_its_scope_and_is_never_a_mistake(self):
        converted, counts = self.score(*self.play(hidden_ring=(1,)))
        scopes = {(i.scope.kind, i.scope.target_id) for i in converted.quality.unknown_intervals}
        self.assertIn(("finger", "ring"), scopes)
        self.assertNotIn(("finger", "index"), scopes)
        self.assertEqual(len(converted.batch.events), 3)
        # Current B-03 policy excludes every target near any finger gap.
        self.assertEqual((counts[1], counts[2]), (0, 0))

    def test_unrecorded_time_is_unknown(self):
        run, start = self.play()
        quality = convert_input_run(run, self.context(start, end_ms=start+9000)).quality
        tail = quality.unknown_intervals[-1]
        self.assertEqual((tail.end_ms, tail.reasons), (start+9000, ["NOT_OBSERVED"]))
        total = quality.denominators.usable_duration_ms + quality.denominators.unknown_duration_ms
        self.assertTrue(math.isclose(total, 9000))

    def test_events_outside_the_attempt_are_left_out(self):
        run, start = self.play()
        converted = convert_input_run(run, self.context(start+1000, end_ms=start+3000))
        self.assertEqual((len(converted.batch.events), converted.outside_attempt_count), (2, 1))

    def test_gaps_before_the_attempt_are_dropped(self):
        run, start = self.play(hidden_ring=(0,))
        quality = convert_input_run(run, self.context(start+2000, end_ms=start+3000)).quality
        self.assertEqual(quality.unknown_intervals, [])

    def test_run_from_other_context_is_rejected(self):
        run, start = self.play()
        good = self.context(start)
        for field in ("session_id", "clock_id", "command_epoch", "calibration_version", "geometry_version"):
            value = getattr(good, field)
            bad = good.model_copy(update={field: value+1 if isinstance(value, int) else "other"})
            with self.subTest(field), self.assertRaisesRegex(B02AdapterError, "MISMATCH"):
                convert_input_run(run, bad)
        with self.assertRaisesRegex(B02AdapterError, "INVALID_RUN_STRUCTURE"):
            convert_input_run({k: v for k, v in run.items() if k != "quality"}, good)

    def test_malformed_or_overlapping_quality_is_rejected(self):
        run, start = self.play()
        context = self.context(start)
        usable = run["quality"]["usable_intervals"]
        cases = [
            ("OVERLAPPING_INTERVALS:usable", {"usable_intervals": usable + usable[:1]}),
            ("OVERLAPPING_INTERVALS:session", {"unknown_intervals": [{**usable[0], "reasons": ["TRACKING_GAP"]}]}),
            ("INVALID_INTERVALS:usable", {"usable_intervals": [{"start_ms": float("nan"), "end_ms": 1.}]}),
            ("INVALID_INTERVALS:usable", {"usable_intervals": usable[:-1] + [{**usable[-1], "end_ms": None}]}),
            ("INVALID_INTERVALS:finger_unknown_intervals", {"finger_unknown_intervals": None}),
            ("INVALID_INTERVALS:finger:index", {"finger_unknown_intervals": {"index": [{"start_ms": 5., "end_ms": 5.}]}}),
        ]
        for code, change in cases:
            with self.subTest(code), self.assertRaisesRegex(B02AdapterError, code):
                convert_input_run({**run, "quality": {**run["quality"], **change}}, context)

    def test_coverage_survives_a_long_run(self):
        from pthoven_vision.quality import QualityTimeline
        timeline = QualityTimeline(200)
        for i in range(5000):
            timeline.observe(i*33., True, [])
        self.assertEqual(timeline.snapshot()["usable_intervals"], [{"start_ms": 0., "end_ms": 4999*33.}])


if __name__ == "__main__":
    unittest.main()

"""Cross-check the lab and the practice server with synthetic landmarks only."""
import json
import unittest

import numpy as np

import test_b02
from pthoven_tap import calibrate
from pthoven_tap.geometry import THUMB_ELEVATION_SPACE
from pthoven_vision.contracts import CaptureRequest
from pthoven_vision.policy import Policy
from pthoven_vision.pose import assess_pose, fit_template
from pthoven_vision.replay import replay_export, replay_input_run


def fixture(*fingers):
    f = test_b02.B02SessionTests()
    f.setUp(fingers=list(fingers))
    return f


def rotate_thumb(f, degrees):
    hands = f.hand({})
    xyz = np.asarray(hands[0]["world_landmarks"])
    axis = xyz[1] - xyz[0]
    axis /= np.linalg.norm(axis)
    v = xyz[2:5] - xyz[1]
    theta = np.deg2rad(degrees)
    xyz[2:5] = (xyz[1] + v*np.cos(theta) + np.cross(axis, v)*np.sin(theta)
                + np.outer(v @ axis, axis)*(1-np.cos(theta)))
    hands[0].update(world_landmarks=xyz.tolist(), image_xy=(.5+xyz[:, :2]*.1).tolist())
    return hands


class RuleRegressionTests(unittest.TestCase):
    def test_cadence_boundary_and_irregular_sampling(self):
        for intervals in [(33,), (40,), (50,), (53,), (54,), (56,), (67,), (80,), (40, 75, 60, 83)]:
            with self.subTest(intervals=intervals):
                f = fixture("index")
                f.calibrate()
                f.start()
                t = i = 0
                events = []
                while t < 4000:
                    dt = intervals[i % len(intervals)]
                    lift = 1 if t < 3000 and 500 <= t % 1000 < 800 else 0
                    result = f.send(lift, dt=dt)["data"]["input"]
                    events.extend(result["proposals"])
                    t += dt
                    i += 1
                self.assertEqual(len(events), 3)
                self.assertTrue(all(e["virtual_key"] == "F4" for e in events))
                self.assertAlmostEqual(result["summary"]["observation_fps"], 1000/np.mean(intervals), delta=1)

    def test_sparse_or_interrupted_samples_do_not_arm(self):
        f = fixture("index")
        f.calibrate()
        f.start()
        for dt in (140, 140, 140, 140, 140, 250, 40, 40):
            output = f.send(dt=dt)["data"]["input"]
            self.assertEqual(output["summary"]["finger_states"]["index"]["code"], "waiting_for_neutral")
            self.assertFalse(output["proposals"])

    def test_rotation_survives_capture_assessment_detection_and_replay(self):
        f = fixture("thumb")
        for phase, degrees in [("rest", 0), ("lift", 50)]:
            f.send(hands=rotate_thumb(f, degrees))
            req = CaptureRequest(command_epoch=f.s.epoch, phase=phase, finger="thumb")
            cid = f.engine.start_capture(f.sid, req)["data"]["capture_id"]
            for _ in range(14):
                f.send(hands=rotate_thumb(f, degrees), capture=cid)
            response = f.engine.finish_capture(f.sid, cid, f.s.epoch)
            self.assertEqual(response["outcome"], "rest_saved" if phase == "rest" else "calibrated")
        export = json.loads(json.dumps(f.engine.export(f.sid, f.s.epoch)["data"], allow_nan=False))
        rest, lift = export["rest_frames"], export["captures"][-1]["frames"]
        lab = calibrate(rest, lift, "thumb")
        game = export["calibration"]["per_finger_templates"]["thumb"]
        self.assertEqual(game["feature_space"], THUMB_ELEVATION_SPACE)
        self.assertEqual(game["groups"], lab["groups"])
        self.assertAlmostEqual(assess_pose(lift[0], game, {})["angles"]["score"], 1)
        self.assertTrue(replay_export(export)["results"]["thumb"]["same_model_parameters"])
        for _ in range(10):  # 검출기 정지 확인 + 준비 유지
            f.send(hands=rotate_thumb(f, 0))
        f.engine.ready(f.sid, f.s.epoch)
        f.start()
        for angle in [0]*10 + [50]*7 + [0]*8:
            f.send(hands=rotate_thumb(f, angle))
        run = f.s.run.export()
        self.assertEqual(len(run["candidates"]), 1)
        self.assertTrue(replay_input_run(run, f.s.geometry)["same_candidates"])

    def test_shared_noisy_rgb_calibration(self):
        f = fixture("ring")
        def frames(lift):
            result = []
            for i in range(60):
                hand = f.hand({"ring": lift}, noise=.002)[0]
                result.append(dict(t_ms=i*25, world_landmarks=hand["world_landmarks"],
                                   landmarks=hand["image_xy"]))
            return result
        args = frames(0), frames(.7), "ring"
        lab = calibrate(*args)
        game = fit_template(*args, {})
        self.assertEqual(game["groups"], lab["groups"])
        self.assertEqual(game["diagnostics"]["phases"]["lift"]["quality_filter"], "causal_feature_median")

    def test_temporary_lift_and_recovery_after_explicit_ready(self):
        f = fixture("index")
        f.calibrate()
        f.send(1)
        self.assertEqual(f.s.device["input"], "blocked")
        self.assertEqual(f.engine.start_input(f.sid, f.s.epoch)["outcome"], "hold_required")
        f.send()
        self.assertEqual(f.s.device["input"], "blocked")
        for _ in range(9):  # 검출기 정지 재확인 + 준비 유지
            f.send()
        self.assertEqual(f.s.device["input"], "ready")
        f.start()

    def test_loss_requires_explicit_recheck(self):
        f = fixture("index")
        f.calibrate()
        f.send(hands=[])
        result = f.engine.ready(f.sid, f.s.epoch)
        self.assertEqual(result["outcome"], "hold_required")
        self.assertIn("HAND_NOT_OBSERVED", result["diagnostics"]["ready"]["blockers"])
        for _ in range(6):
            f.send()
        self.assertEqual(f.engine.start_input(f.sid, f.s.epoch)["outcome"], "hold_required")

    def test_partial_visibility_is_not_a_global_gap(self):
        f = fixture("index", "ring")
        f.calibrate(("index", "ring"))
        f.start()
        events = []
        for x in [0]*10 + [1]*6 + [0]*9:
            hands = f.hand({"index": x})
            hands[0]["image_xy"][16][0] = 1.1
            data = f.send(hands=hands)["data"]
            events += data["input"]["proposals"]
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["virtual_key"], "F4")
        t = events[0]["t_ms"]
        def covered(spans):
            return any(row["start_ms"] <= t < row["end_ms"] for row in spans)
        q = data["quality"]
        self.assertEqual(q["quality_state"], "usable_provisional")
        self.assertFalse(covered(q["unknown_intervals"]))
        self.assertFalse(covered(q["finger_unknown_intervals"]["index"]))
        self.assertTrue(covered(q["finger_unknown_intervals"]["ring"]))
        self.assertEqual(q["unavailable_fingers"], ["ring"])
        f.send(hands=[])
        t = f.t
        lost = f.send(hands=[])["data"]["quality"]
        self.assertEqual(lost["quality_state"], "hold_required")
        self.assertTrue(covered(lost["unknown_intervals"]))
        for finger in ("index", "ring"):
            self.assertTrue(covered(lost["finger_unknown_intervals"][finger]))
        exported = f.engine.export(f.sid, f.s.epoch)["data"]["input_runs"][-1]
        self.assertEqual(exported["quality"]["finger_unknown_intervals"], lost["finger_unknown_intervals"])
        self.assertEqual(replay_input_run(exported, f.s.geometry)["replay"]["quality"], exported["quality"])

    def test_no_partial_start_and_no_implicit_ready_after_loss(self):
        f = fixture("index", "ring")
        f.calibrate(("index", "ring"))
        f.send(1)
        hands = f.hand({})
        hands[0]["image_xy"][16][0] = 1.2
        for _ in range(6):
            f.send(hands=hands)
        self.assertEqual(f.engine.ready(f.sid, f.s.epoch)["outcome"], "hold_required")
        for _ in range(10):  # 검출기 정지 확인(5관측·160ms) + 준비 유지
            f.send()
        self.assertEqual(f.engine.start_input(f.sid, f.s.epoch)["outcome"], "hold_required")
        self.assertEqual(f.engine.ready(f.sid, f.s.epoch)["outcome"], "ready_for_observation")

    def test_first_frame_missing_and_stalled_run(self):
        f = fixture("index", "ring")
        f.calibrate(("index", "ring"))
        f.start()
        first = f.send(hands=[])["data"]["quality"]
        self.assertEqual(first["unavailable_fingers"], ["index", "ring"])
        first_ms = f.t
        q = f.send()["data"]["quality"]
        for name in ("index", "ring"):
            self.assertEqual(q["finger_unknown_intervals"][name][0]["start_ms"], first_ms)
        f.time[0] += 1
        status = f.engine.snapshot(f.sid)["data"]
        self.assertEqual(status["lifecycle_phase"], "hold")
        run = f.s.run_history[-1]
        for quality in (status["quality"], run["quality"]):
            self.assertIsNone(quality["unknown_intervals"][-1]["end_ms"])
            for name in ("index", "ring"):
                gaps = quality["finger_unknown_intervals"][name]
                self.assertIsNone(gaps[-1]["end_ms"])
                self.assertEqual(gaps[-1]["reasons"], ["FRAME_STALLED"])
        self.assertEqual(replay_input_run(run, f.s.geometry)["replay"]["quality"], run["quality"])

    def test_stationary_at_low_rate_and_gap_between_half_cycles(self):
        f = fixture("index")
        f.calibrate()
        f.start()
        for _ in range(50):
            self.assertFalse(f.send(dt=80, noise=.002)["data"]["input"]["proposals"])
        for _ in range(4):
            f.send(1, dt=80)
        before_gap = f.t
        f.send(dt=350)
        for _ in range(8):
            f.send(dt=80)
        run = f.s.run.export()
        self.assertFalse(run["candidates"])
        gap = run["quality"]["finger_unknown_intervals"]["index"][-1]
        self.assertEqual((gap["start_ms"], gap["end_ms"]), (before_gap+200, before_gap+350))

    def test_game_separation_gates_follow_the_spec(self):
        # TECHNICAL_SPEC: SNR >= 2.5, separation >= 3. Sharing the estimator must not loosen them.
        policy = Policy()
        self.assertEqual((policy.min_snr, policy.min_separation), (2.5, 3.0))

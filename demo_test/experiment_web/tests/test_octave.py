"""Synthetic motion and temporary records only. No real-camera accuracy claim."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from octave import Octave, View, key_at, catalog, LAYOUT
from pthoven_vision import session_report


def hand(x=0.25, lift=0.0, side="right", offset=0, finger=1):
    p = [[offset, 0, 0] for _ in range(21)]
    p[5] = [offset + 0.04, 0.05, 0]
    p[17] = [offset - 0.04, 0.05, 0]
    p[9] = [offset, 0.08, 0]
    p[8] = [offset + 0.04, 0.12, 0]
    p[4 * (finger + 1)] = [*p[4 * (finger + 1)][:2], -lift]
    xy = [[x, 0.85] for _ in p]
    xy[5], xy[17] = [x - 0.08, 0.75], [x + 0.08, 0.75]
    xy[4 * (finger + 1)][1] -= lift
    return dict(
        handedness=side,
        handedness_score=0.95,
        world_landmarks=p,
        image_xy=xy,
    )


class TestOctave(unittest.TestCase):
    def setUp(self):
        d = TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.s = Octave(Path(d.name))
        self.view = (0.54, False, False)

    def frame(self, t, *hands):
        return self.s.frame(t, hands, self.view)

    def test_right_hand_is_independent_of_display(self):
        for mx in (False, True):
            for my in (False, True):
                view = (0.54, mx, my)
                result = self.s.frame(50, [hand(0.75, side="left"), hand(0.25)], view)
                x, y = result["points"][8]
                self.assertAlmostEqual(x, 0.75 if mx else 0.25)
                self.assertAlmostEqual(y, 0.15 if my else 0.85)
                self.assertEqual(
                    self.s.frame(100, [hand(side="left")], view)["points"], []
                )

    def test_vertical_key_geometry(self):
        for width, inset in [(0.18, 0.30), (0.27, 0.04), (0.44, 0)]:
            view = View(0.54, False, False, width, inset)
            for k in LAYOUT:
                x = 1 - inset - width + width * k["height"] * 0.8
                y = 0.96 - 0.92 * (k["left"] + k["width"] / 2)
                self.assertEqual(key_at(*view.keyboard(x, y)), k["key"])
            for x, y in [(0, 0.5), (0.9, 0), (0.9, 1)]:
                self.assertIsNone(key_at(*view.keyboard(x, y)))
        with self.assertRaises(ValueError):
            View.parse(dict(top=0.54, vertical=True, width=0, inset=0.04))

    def test_sharps_and_white_fronts(self):
        view = View(0.54, False, False, 0.27, 0.04, False)
        for boundary, sharp, white in [
            (1, "C#4", "D4"),
            (2, "D#4", "E4"),
            (4, "F#4", "G4"),
            (5, "G#4", "A4"),
            (6, "A#4", "B4"),
        ]:
            y = 0.96 - 0.92 * (boundary + 0.1) / 8
            self.assertEqual(key_at(*view.keyboard(0.73, y)), sharp)
            self.assertEqual(key_at(*view.keyboard(0.92, y)), white)

    def test_vertical_top_to_bottom(self):
        view = View(0.54, False, False, 0.27)
        white = [
            key_at(*view.keyboard(0.92, 0.04 + 0.92 * (i + 0.5) / 8)) for i in range(8)
        ]
        self.assertEqual(white, "C5 B4 A4 G4 F4 E4 D4 C4".split())
        black = [key_at(*view.keyboard(0.73, 0.04 + 0.92 * i / 8)) for i in range(1, 8)]
        self.assertEqual([k for k in black if "#" in k], "A#4 G#4 F#4 D#4 C#4".split())

    def test_vertical_rotation_and_mirror(self):
        for mx in [False, True]:
            for my in [False, True]:
                view = View(0.54, mx, my, 0.27, 0.04, True)
                x, y = view.display(0.1, 0.7)
                self.assertAlmostEqual(x, 0.7 if mx else 0.3)
                self.assertAlmostEqual(y, 0.9 if my else 0.1)

    def test_vertical_scale_report(self):
        self.view = View(0.54, False, False, 0.27, 0.04, True)
        score = self.exercise()
        self.assertEqual(score["counts"]["matched"], 8)
        self.assertTrue(score["coach"]["detail_url"])
        self.assertTrue(score["coach"]["report"]["rendered_sections"])

    def test_keys(self):
        for k in LAYOUT:
            self.assertEqual(
                key_at(k["left"] + k["width"] / 2, k["height"] * 0.75), k["key"]
            )
        self.assertIsNone(key_at(-0.01, 0.5))

    def calibrate(self):
        for t in range(700, 2350, 50):
            r = self.frame(t, hand())
        self.assertFalse(r["ready"])
        self.assertEqual(r["calibration"]["phase"], "lift")
        for i in range(5):
            for j in range(10):
                r = self.frame(
                    2350 + i * 500 + j * 50,
                    hand(lift=0.012 + 0.002 * i if j in (2, 3, 4) else 0, finger=i),
                )
                self.assertIsNone(r["key"])
            self.assertEqual(r["calibration"]["completed"], i + 1)
        self.assertTrue(r["ready"])
        self.assertGreater(
            r["calibration"]["thresholds"][4], r["calibration"]["thresholds"][0]
        )

    def test_hand_and_gap(self):
        for t in range(0, 700, 50):
            self.assertFalse(self.frame(t, hand(side="left"))["ready"])
        self.calibrate()
        self.frame(4850, hand(lift=0.02))
        self.assertFalse(self.frame(4900)["ready"])
        self.assertIsNotNone(self.s.motion.base)
        self.assertIsNone(self.frame(4950, hand())["key"])
        self.assertTrue(self.frame(5000, hand())["ready"])
        self.assertFalse(self.frame(5900, hand())["ready"])
        for t in range(5950, 6650, 50):
            r = self.frame(t, hand())
        self.assertTrue(r["ready"])

    def test_must_complete_five_strokes(self):
        for t in range(0, 1700, 50):
            self.frame(t, hand())
        with self.assertRaises(ValueError):
            self.s.start(catalog()["octave-up-v2"], 60, None, 1700)
        for t in range(1700, 2300, 50):
            r = self.frame(t, hand(lift=0.02 if t < 1900 else 0, finger=1))
        self.assertEqual(r["calibration"]["completed"], 0)
        for t in range(2300, 2700, 50):
            r = self.frame(t, hand(lift=0.02 if t == 2350 else 0, finger=0))
        self.assertEqual(r["calibration"]["completed"], 0)
        for t in range(2700, 3300, 50):
            r = self.frame(t, hand(lift=0.02 if 2900 <= t < 3050 else 0, finger=0))
        self.assertEqual(r["calibration"]["completed"], 1)
        self.assertFalse(r["ready"])

    def test_no_example_from_depth_noise_or_whole_hand_translation(self):
        for t in range(0, 1700, 50):
            self.frame(t, hand())
        for t in range(1700, 3100, 50):
            moving = t % 700 < 300
            h = hand(lift=0.02 if moving else 0, finger=0)
            h["image_xy"] = hand(x=0.32 if moving and t >= 2100 else 0.25)["image_xy"]
            c = self.frame(t, h)["calibration"]
            self.assertEqual(c["completed"], 0)
            self.assertEqual(c["phase"], "lift")

    def test_hold_and_return_require_consecutive_observations(self):
        for t in range(0, 1700, 50):
            self.frame(t, hand())
        for t in range(1700, 2000, 50):
            c = self.frame(t, hand(lift=0.02, finger=0))["calibration"]
            self.assertEqual(c["phase"], "hold" if t < 1800 else "return")
        # A one-frame dip, followed by a return in estimated 3D only.
        self.assertEqual(self.frame(2000, hand())["calibration"]["phase"], "confirm")
        for t in range(2050, 2500, 50):
            h = hand()
            h["image_xy"] = hand(lift=0.02, finger=0)["image_xy"]
            c = self.frame(t, h)["calibration"]
            self.assertEqual(c["completed"], 0)
            self.assertEqual(c["phase"], "return")
        for t in (2500, 2550):
            self.assertEqual(self.frame(t, hand())["calibration"]["completed"], 0)
        self.assertEqual(self.frame(2600, hand())["calibration"]["completed"], 1)

    def test_short_lift_and_lost_return_never_pass(self):
        for t in range(0, 2400, 50):
            r = self.frame(t, hand(lift=0.02 if 1700 <= t < 1800 else 0, finger=0))
        self.assertEqual(r["calibration"]["completed"], 0)
        for t in range(2400, 2750, 50):
            self.frame(t, hand(lift=0.02 if t < 2650 else 0, finger=0))
        self.frame(2750)
        for t in range(2800, 3300, 50):
            r = self.frame(t, hand())
        self.assertEqual(r["calibration"]["completed"], 0)

    def after_thumb(self):
        for t in range(0, 1900, 50):
            self.frame(t, hand(lift=0.02 if 1600 <= t < 1750 else 0, finger=0))
        self.assertEqual(self.s.motion.done, 1)

    def test_settle_relearns_rest_without_counting_a_tap(self):
        self.after_thumb()
        motion = self.s.motion
        axis = motion.axes[0].copy()
        threshold = motion.thresholds[0]
        # The thumb now rests farther out. The index has a different resting bend.
        for t in range(1900, 3400, 50):
            h = hand(lift=0.006 + (0.014 if 3000 <= t < 3150 else 0))
            h["world_landmarks"][4][0] += 0.024
            r = self.frame(t, h)
            c = r["calibration"]
            self.assertIsNone(r["key"])
            if t == 2300:
                self.assertEqual(c["phase"], "settle")
                self.assertTrue(0 < c["progress"] < 1)
            if t == 2950:
                self.assertEqual(c["phase"], "lift")
            self.assertEqual(c["completed"], 1 if t < 3250 else 2)
        self.assertEqual(motion.thresholds[0], threshold)
        self.assertEqual(motion.axes[0].tolist(), axis.tolist())

    def test_settle_rejects_motion_and_does_not_bridge_missing_frames(self):
        self.after_thumb()
        for t in range(1900, 3000, 50):
            r = self.frame(t, hand(lift=0.015 if t % 100 else 0.04, finger=0))
        self.assertEqual(r["calibration"]["reason"], "unstable")
        self.assertEqual(r["calibration"]["phase"], "settle")
        self.frame(3000)
        for t in range(3050, 3700, 50):
            c = self.frame(t, hand(lift=0.015, finger=0))["calibration"]
            self.assertEqual(c["phase"], "settle")
        c = self.frame(3700, hand(lift=0.015, finger=0))["calibration"]
        self.assertEqual(c["phase"], "lift")
        self.assertEqual(c["completed"], 1)
        self.assertEqual(c["reason"], "")

    def test_unstable_wrist_stable_tips_then_five_examples_and_play(self):
        # Simulate a noisy wrist depth near the edge of the image.
        def frame(t, finger=0, lift=0):
            h = hand(lift=lift, finger=finger)
            h["world_landmarks"][0][2] = 0.05 if t % 100 else -0.05
            return self.frame(t, h)

        for t in range(0, 3200, 50):
            c = frame(t)["calibration"]
            self.assertEqual(c["phase"], "rest" if t < 1500 else "lift")
            self.assertEqual(c["completed"], 0)
        self.assertEqual(c["reference"], "image_axis")
        for i in range(5):
            for j in range(10):
                r = frame(3200 + 500 * i + 50 * j, i, 0.014 if 2 <= j <= 4 else 0)
                self.assertIsNone(r["key"])
            self.assertEqual(r["calibration"]["completed"], i + 1)
        self.assertTrue(r["ready"])
        keys = [
            frame(5700 + 50 * j, 1, 0.014 if 3 <= j <= 5 else 0)["key"]
            for j in range(10)
        ]
        self.assertEqual(sum(k is not None for k in keys), 1)

    def test_moving_hand_cannot_be_learned_as_rest(self):
        for t in range(0, 2400, 50):
            r = self.frame(t, hand(x=0.25 + t / 10000))
        self.assertEqual(r["calibration"]["phase"], "rest")
        self.assertEqual(r["calibration"]["reason"], "unstable")
        for t in range(2400, 4100, 50):
            r = self.frame(t, hand(x=0.49))
        self.assertEqual(r["calibration"]["phase"], "lift")
        self.assertEqual(r["calibration"]["reference"], "palm")

    def test_noisy_rest_and_view_change(self):
        for t in range(0, 1900, 50):
            r = self.frame(t, hand(lift=0.03 if t % 100 else 0))
        self.assertEqual(r["calibration"]["reason"], "unstable")
        for t in range(1900, 4000, 50):
            r = self.frame(t, hand())
        self.assertEqual(r["calibration"]["phase"], "lift")
        for t in range(4000, 4400, 50):
            r = self.frame(t, hand(lift=0.016 if t < 4200 else 0, finger=0))
        self.view = View(0.54, False, False, 0.27, 0.04, True)
        self.assertEqual(self.frame(4400, hand())["calibration"]["completed"], 1)

    def test_settings_never_teach_a_tap(self):
        for t in range(0, 1700, 50):
            self.frame(t, hand())
        for t in range(1700, 2300, 50):
            r = self.s.frame(
                t,
                [hand(lift=0.02 if t < 1900 else 0, finger=0)],
                self.view,
                preview=True,
            )
            self.assertFalse(r["ready"])
            self.assertIsNone(r["key"])
        self.assertEqual(r["calibration"]["completed"], 0)

    def test_small_individual_taps(self):
        self.calibrate()
        for i in range(5):
            keys = []
            for j in range(10):
                r = self.frame(
                    4850 + i * 500 + j * 50,
                    hand(lift=0.009 + 0.002 * i if j in (3, 4, 5) else 0, finger=i),
                )
                if r["key"]:
                    keys.append(r["key"])
            self.assertEqual(len(keys), 1)

    def test_adaptation_is_bounded_and_local(self):
        self.calibrate()
        before = self.s.motion.thresholds.copy()
        for j in range(400):
            self.frame(4850 + j * 50, hand(lift=0.018 if j % 10 in (3, 4, 5) else 0))
        self.assertGreater(self.s.motion.thresholds[1], before[1])
        self.assertLessEqual(self.s.motion.thresholds[1], before[1] * 1.15 + 1e-8)
        for i in (0, 2, 3, 4):
            self.assertEqual(self.s.motion.thresholds[i], before[i])

    def test_api_calibration_and_reset(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from unittest.mock import Mock, patch
        import numpy as np
        from octave import add_octave

        app = FastAPI()
        tracker = app.state.tracker = Mock()
        tracker.status.return_value = {"state": "ready"}
        with TemporaryDirectory() as folder, patch(
            "octave.decode_image", return_value=np.empty((450, 800, 3), dtype=np.uint8)
        ):
            add_octave(app, Path(folder))
            with TestClient(app) as client:
                sid = client.post("/api/v2/connect", json={}).json()["sid"]

                def send(action, **data):
                    return client.post("/api/v2/" + action, json=dict(sid=sid, **data))

                def post(t, finger=0, lift=0):
                    tracker.infer.return_value = [hand(lift=lift, finger=finger)]
                    return send(
                        "frame",
                        time=t,
                        image="",
                        top=0.54,
                        mx=False,
                        my=False,
                        vertical=True,
                        rotate=True,
                        inset=0.37,
                        width=0.27,
                    ).json()

                for t in range(0, 1700, 50):
                    r = post(t)
                self.assertEqual(r["calibration"]["phase"], "lift")
                self.assertEqual(
                    send("start", time=1700, bpm=60, song="octave-up-v2").status_code,
                    400,
                )
                for i in range(5):
                    for j in range(10):
                        r = post(
                            1750 + 500 * i + 50 * j, i, 0.02 if j in (2, 3, 4) else 0
                        )
                self.assertTrue(r["ready"])
                self.assertEqual(
                    send("start", time=4250, bpm=60, song="octave-up-v2").status_code,
                    200,
                )
                self.assertEqual(send("recalibrate").status_code, 409)
                self.assertEqual(send("cancel").status_code, 200)
                self.assertEqual(send("recalibrate").json()["completed"], 0)
                self.assertFalse(post(4300)["ready"])

    def exercise(self, lost=False, wrong=False):
        self.calibrate()
        self.s.start(catalog()["octave-up-v2"], 60, None, 5000)
        for t in range(1050, 12001, 50):
            i = round((t - 4000) / 1000)
            x = 0.04 + 0.92 * ((0 if wrong else i) + 0.5) / 8
            lift = 0.022 if 0 <= i < 8 and -150 <= t - 4000 - i * 1000 < 0 else 0
            hands = [] if lost else [hand(x, lift)]
            if hands and isinstance(self.view, View) and self.view.rotate:
                # Clockwise rotation maps source x to screen y and 1-y to screen x.
                hands[0]["image_xy"] = [[1 - x, 0.10] for _ in range(21)]
            r = self.frame(t + 4000, *hands)
        return r["score"]

    def test_report(self):
        score = self.exercise()
        self.assertEqual(score["counts"]["matched"], 8)
        self.assertTrue(score["coach"]["report"]["rendered_sections"])
        _, _, session, attempt = score["coach"]["detail_url"].split("/")
        data = session_report.load(self.s.coach.root.parent, session, attempt)
        self.assertEqual(data["title"], catalog()["octave-up-v2"]["title_ko"])
        self.assertFalse(score["contact_verified"])

    def test_wrong(self):
        score = self.exercise(wrong=True)
        self.assertEqual(score["counts"]["wrong"], 7)

    def test_loss(self):
        score = self.exercise(lost=True)
        self.assertEqual(score["counts"]["unknown"], 8)
        self.assertEqual(score["counts"]["missed"], 0)

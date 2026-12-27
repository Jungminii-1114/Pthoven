"""Deterministic RGB + landmark checks, not camera accuracy measurements."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2
import numpy as np

from octave import Octave, View, catalog
from octave_palm import PalmOctave
from models.palm_motion import Detector, Extractor, Profile, Sample


def observation(finger=0, height=0):
    image = np.full((270, 480, 3), 25, np.uint8)
    points = [[240, 244]]
    for x, y in [(147, 189), (193, 161), (227, 149), (262, 155), (296, 168)]:
        points.extend([[x, y - 30 * j] for j in range(4)])
    p = np.asarray(points, dtype=float)
    ids = np.arange(1, 5) + 4 * finger
    p[ids, 1] -= np.linspace(0, 22, 4) * height
    q = np.column_stack(((p - [240, 150]) / 1400, np.zeros(21)))
    q[ids, 2] -= np.linspace(0, 0.022, 4) * height
    for x, y in p[4::4].astype(int):
        cv2.circle(image, (x, y), 7, (210, 180, 150), -1)
        cv2.circle(image, (x - 2, y - 2), 3, (255, 255, 255), -1)
    h = dict(
        handedness="right",
        handedness_score=0.99,
        image_xy=(p / [480, 270]).tolist(),
        world_landmarks=q.tolist(),
    )
    return h, image


def gesture(t):
    return max(0, 1 - abs(t % 1000 - 500) / 250)


class PalmGame(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.game = Octave(Path(folder.name), "palm")
        self.t = 0

    def frame(self, i=0, height=0, preview=False):
        hand, rgb = observation(i, height)
        self.t += 50
        return self.game.frame(
            self.t, [hand], View(0.1, False, False), preview=preview, rgb=rgb
        )

    def train(self, i, amplitude=1):
        for j in range(165):
            r = self.frame(
                i, amplitude * gesture(j * 50) if 1900 <= j * 50 <= 7400 else 0
            )
            self.assertIsNone(r["key"])
            if r["calibration"]["completed"] == i + 1:
                return
        self.fail(str(r["calibration"]))

    def test_compact_thumb_only_and_small_repeated_play(self):
        self.train(0, amplitude=0.25)
        for i in range(1, 5):
            self.train(i)
        self.assertEqual(
            [r.profile.compact_thumb for r in self.game.motion.learned],
            [True, False, False, False, False],
        )
        for _ in range(44):
            self.assertIsNone(self.frame()["key"])
        hits = [self.frame(0, 0.15 * gesture(t))["key"] for t in range(0, 5000, 50)]
        self.assertEqual(sum(k is not None for k in hits), 5)
        self.assertEqual(len(set(hits) - {None}), 1)
        for _ in range(25):
            self.assertIsNone(self.frame()["key"])

    def test_thumb_wait_recovers_only_after_stable_offset(self):
        self.train(0, amplitude=0.4)
        profile = self.game.motion.learned[0].profile

        def sample(t, z, motion=0):
            x = z * profile.amplitude * profile.axis * profile.scale
            return Sample(t, x, motion, np.zeros((4, 2)))

        detector = Detector(profile, [sample(t, 0) for t in range(0, 800, 50)])
        for t in range(800, 1600, 50):
            self.assertFalse(detector.update(sample(t, -1.2, 3))["event"])
        self.assertEqual(detector.state, "wait")
        for t in range(1600, 2350, 50):
            self.assertFalse(detector.update(sample(t, -1.2))["event"])
        self.assertEqual(detector.state, "ready")
        for t in range(2350, 2900, 50):
            # Motion without optical flow cannot become an event.
            self.assertFalse(
                detector.update(sample(t, -0.4 if t < 2600 else -1.2))["event"]
            )

    def test_static_thumb_and_single_spike_rejected(self):
        ext = Extractor("thumb")
        samples = []
        for t in range(0, 6500, 50):
            h, rgb = observation(0, 0.4 if t == 2000 else 0)
            samples.append(
                ext.read(
                    t,
                    cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY),
                    h["image_xy"],
                    h["world_landmarks"],
                )
            )
        with self.assertRaises(ValueError):
            Profile.fit(samples[:17], samples[17:], compact_thumb=True)

    def test_play_longer_than_lab(self):
        for i in range(5):
            self.train(i)
        for _ in range(42):
            r = self.frame()
        self.assertTrue(r["ready"], r["calibration"])
        self.assertIsInstance(self.game.motion, PalmOctave)
        for j in range(225):
            self.assertIsNone(self.frame()["key"])
        for i in range(5):
            hits = [self.frame(i, gesture(j * 50))["key"] for j in range(20)]
            self.assertEqual(sum(k is not None for k in hits), 1, (i, hits))
        self.game.start(catalog()["octave-up-v2"], 60, None, self.t)
        for _ in range(65):
            self.frame()
        for j in range(20):
            self.frame(1, gesture(j * 50))
        self.assertEqual(len(self.game.events), 1)
        self.assertEqual(self.game.events[0]["finger"], "index")
        self.assertEqual(self.game.events[0]["model_ref"], PalmOctave.version)
        for _ in range(185):
            r = self.frame()
            if "score" in r:
                break
        self.assertIn("score", r)
        self.assertTrue(r["score"]["coach"]["report"]["rendered_sections"])

    def test_api_select_and_recalibrate(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from unittest.mock import Mock, patch
        from octave import add_octave

        app = FastAPI()
        app.state.tracker = Mock()
        h, rgb = observation()
        app.state.tracker.status.return_value = {"state": "ready"}
        app.state.tracker.infer.return_value = [h]
        with TemporaryDirectory() as folder, patch(
            "octave.decode_image", return_value=rgb
        ):
            add_octave(app, Path(folder))
            with TestClient(app) as client:
                self.assertEqual(
                    client.post(
                        "/api/v2/connect", json={"mode": "invalid"}
                    ).status_code,
                    400,
                )
                sid = client.post("/api/v2/connect", json={"mode": "palm"}).json()[
                    "sid"
                ]
                for j in range(38):
                    result = client.post(
                        "/api/v2/frame",
                        json=dict(
                            sid=sid,
                            time=100 + j * 50,
                            image="",
                            top=0.54,
                            mx=False,
                            my=False,
                            vertical=True,
                            width=0.27,
                            inset=0.04,
                            rotate=True,
                        ),
                    ).json()
                self.assertEqual(result["calibration"]["phase"], "learn")
                status = client.post("/api/v2/recalibrate", json={"sid": sid}).json()
                self.assertEqual(status["mode"], "palm")
                self.assertEqual(status["completed"], 0)

    def test_partial_retry_and_preview(self):
        self.train(0)
        for _ in range(152):
            r = self.frame()
        self.assertEqual(r["calibration"]["completed"], 1)
        self.assertTrue(r["calibration"]["reason"])
        for j in range(5):
            self.frame(1, gesture(j * 100), preview=True)
        self.assertEqual(len(self.game.motion.learned), 1)
        self.assertIsNone(self.game.motion.training)
        self.train(1)

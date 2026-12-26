"""Synthetic regression tests for the independent prototype, not accuracy tests."""

import unittest

import numpy as np

from models.palm_motion import VERSION, Detector, Extractor, FINGERS, Profile, Sample


def sample(i, value=0.0, motion=1.0, neighbor=0.0):
    x = np.zeros(12)
    x[0] = value * 0.22
    return Sample(i * 33.0, x, motion, np.full((4, 2), neighbor))


class MotionTests(unittest.TestCase):
    def setUp(self):
        self.rest = [sample(i, motion=0.15) for i in range(26)]
        self.demo = [
            sample(i, max(0.0, 1 - abs(i % 24 - 12) / 7)) for i in range(26, 170)
        ]
        self.profile = Profile.fit(self.rest, self.demo)

    def count(self, samples):
        detector = Detector(self.profile, self.rest)
        return sum(detector.update(s)["event"] for s in samples)

    def test_one_event_per_return(self):
        self.assertEqual(self.count(self.demo), 6)
        self.assertEqual(self.count(self.rest), 0)
        self.assertEqual(self.count(self.demo[:11]), 0)

    def test_duplicate_and_missing(self):
        self.assertEqual(self.count([s for s in self.demo for _ in range(2)]), 6)
        self.assertEqual(self.count(self.demo[:11] + [None] + self.demo[14:22]), 0)
        self.assertEqual(self.count(self.demo[:11] + self.demo[17:22]), 0)

    def test_no_optical_motion_or_dominant_neighbor(self):
        self.assertEqual(
            self.count([sample(i, float(6 <= i < 11), motion=0) for i in range(20)]), 0
        )
        self.assertEqual(
            self.count(
                [
                    sample(i, float(6 <= i < 11), neighbor=float(6 <= i < 11))
                    for i in range(20)
                ]
            ),
            0,
        )

    def test_invalid_demo(self):
        with self.assertRaises(ValueError):
            Profile.fit(self.rest, [sample(i) for i in range(26, 180)])
        with self.assertRaises(ValueError):
            Profile.fit(self.rest, self.demo[:35] + self.demo[50:])

    def test_rotation_scale_translation_all_fingers(self):
        rng = np.random.default_rng(12)
        gray = np.zeros((270, 480), np.uint8)
        hand = rng.uniform(-0.09, 0.09, (21, 3))
        hand[[0, 5, 9, 17]] = [[0, -0.1, 0], [-0.07, 0, 0], [0, 0.02, 0], [0.07, 0, 0]]
        rot = np.array([[0, -1, 0], [1, 0, 0], [0, 0, 1]])
        for finger in FINGERS:
            ext = Extractor(finger)
            a = ext.read(0, gray, hand[:, :2] * [1.0, 480 / 270] + 0.5, hand)
            b = ext.read(
                40,
                gray,
                (hand @ rot)[:, :2] * [1.0, 480 / 270] * 0.8 + 0.45,
                hand @ rot,
            )
            np.testing.assert_allclose(a.x, b.x, atol=1e-6)
            self.assertEqual(b.motion, 0)

    def test_bad_geometry(self):
        with self.assertRaises(ValueError):
            Extractor("thumb").read(
                1,
                np.zeros((100, 100), np.uint8),
                np.full((21, 2), 0.5),
                np.zeros((21, 3)),
            )

    def test_tracking_loss_is_not_a_valid_zero(self):
        from motion_lab import Run

        run = Run("Right", "index")
        run.profile = self.profile
        run.begin("test")
        run.rest = self.rest
        run.first = 0.0
        for i in range(26, 330):
            result = run.frame({"time": i * 33})
        self.assertEqual(result["state"], "done")
        self.assertEqual(result["coverage"], 0)
        self.assertFalse(result["contact_verified"])

    def group(self, pairs):
        from motion_lab import Run, MultiTest

        runs = [Run(*key) for key in pairs]
        from models.finger_isolation import TipResponse

        for run in runs:
            run.profile = self.profile
            run.response = TipResponse.learn(run.key[1], self.profile, self.demo)
        return MultiTest(runs)

    def test_distinct_learned_fingers_only(self):
        from motion_lab import Run, MultiTest

        with self.assertRaises(ValueError):
            self.group([("Right", "index")] * 2)
        with self.assertRaises(ValueError):
            MultiTest([Run("Right", "index"), Run("Right", "middle")])

    def test_same_frame_and_alternating(self):
        from unittest.mock import patch

        group = self.group([("Right", "index"), ("Right", "middle"), ("Left", "thumb")])
        for run, starts in zip(group.members.values(), [[40, 70], [40, 85], [70]]):
            run.ext.read = lambda t, g, p, w, starts=starts: sample(
                t // 33, float(any(a <= t // 33 < a + 6 for a in starts))
            )
        hands = {side: dict(points=[], world=[]) for side in ("Right", "Left")}
        with patch(
            "motion_lab.decode_image", return_value=np.zeros((270, 480))
        ) as decode:
            for i in range(330):
                result = group.frame(dict(time=i * 33, image="mock", hands=hands))
        self.assertEqual(decode.call_count, 330)
        self.assertEqual(result["state"], "done")
        self.assertEqual(result["count"], 5)
        self.assertEqual([r["count"] for r in result["members"].values()], [2, 2, 1])
        self.assertEqual(
            result["members"]["Right-index"]["events"][0],
            result["members"]["Right-middle"]["events"][0],
        )
        self.assertFalse(result["contact_verified"])

    def test_one_hand_lost(self):
        from unittest.mock import patch

        group = self.group([("Left", "thumb"), ("Right", "thumb")])
        hand = dict(points=[], world=[])
        with patch("motion_lab.decode_image", return_value=np.zeros((270, 480))):
            for r in group.members.values():
                r.ext.read = lambda t, g, p, w: sample(t // 33)
            self.assertEqual(
                group.frame(dict(time=0, image="mock", hands={"Right": hand}))["state"],
                "missing",
            )
            for r in group.members.values():
                r.ext.read = lambda t, g, p, w: sample(
                    t // 33, float(80 <= t // 33 < 86)
                )
            for i in range(1, 331):
                hands = {"Left": hand, "Right": hand} if i < 50 else {"Right": hand}
                result = group.frame(dict(time=33 * i, image="mock", hands=hands))
        self.assertLess(result["members"]["Left-thumb"]["coverage"], 0.2)
        self.assertGreater(result["members"]["Right-thumb"]["coverage"], 0.98)
        self.assertEqual(result["members"]["Right-thumb"]["count"], 1)
        self.assertEqual(result["members"]["Left-thumb"]["count"], 0)

    def simulate_pair(
        self, peer, other_strength, delay=0, first_strength=1.0, other_hand="Right"
    ):
        from unittest.mock import patch

        group = self.group([("Right", "index"), (other_hand, peer)])
        for run, level, offset in zip(
            group.members.values(), [first_strength, other_strength], [0, delay]
        ):
            run.ext.read = lambda t, g, p, w, v=level, d=offset: sample(
                t // 33, v * float(40 + d <= t // 33 < 47 + d)
            )
        hand = dict(points=[], world=[])
        with patch("motion_lab.decode_image", return_value=np.zeros((270, 480))):
            for i in range(330):
                result = group.frame(
                    dict(time=i * 33, image="mock", hands={"Right": hand, "Left": hand})
                )
        return [(v["count"], v["filtered"]) for v in result["members"].values()]

    def test_passive_middle_or_ring_is_filtered(self):
        for finger in ("middle", "ring"):
            with self.subTest(finger=finger):
                self.assertEqual(self.simulate_pair(finger, 0.42), [(1, 0), (0, 1)])
                self.assertEqual(
                    self.simulate_pair(finger, 0.43, delay=-1), [(1, 0), (0, 1)]
                )
                self.assertEqual(
                    self.simulate_pair(finger, 1.0, first_strength=0.42),
                    [(0, 1), (1, 0)],
                )

    def test_no_global_winner(self):
        self.assertEqual(
            self.simulate_pair("ring", 0.68, first_strength=1.5), [(1, 0), (1, 0)]
        )
        self.assertEqual(
            self.simulate_pair("middle", 0.42, other_hand="Left"), [(1, 0), (1, 0)]
        )
        self.assertEqual(self.simulate_pair("middle", 0.42, delay=8), [(1, 0), (1, 0)])
        self.assertEqual(
            self.simulate_pair("middle", 0.42, first_strength=0), [(0, 0), (1, 0)]
        )

    def test_demo_identifies_specific_follower(self):
        from models.finger_isolation import TipResponse

        for s in self.demo:
            # Sample.others excludes index. Ring is third in the remaining chain.
            s.others[2] = 0.58 * s.x[:2]
        source = TipResponse.learn("index", self.profile, self.demo)
        target = TipResponse.learn("middle", self.profile, self.demo)
        self.assertGreater(source.limit("ring", target), source.limit("middle", target))
        self.assertLessEqual(source.limit("ring", target), 0.74)

    def test_peer_history_does_not_bridge_unknown(self):
        group = self.group([("Right", "index"), ("Right", "middle")])
        isolation = group.isolation
        for t, z in enumerate([0, 0.9, None, 1.0, 1.0]):
            isolation.record(
                t * 33,
                {"Right-index": dict(score=z), "Right-middle": dict(score=t * 0.1)},
            )
        self.assertIsNone(isolation.follower("Right-middle", 99))

    def test_spatial_evidence_protects_unequal_chord(self):
        isolation = self.group([("Right", "index"), ("Right", "ring")]).isolation
        for t, s in enumerate([0.0, 0.0, 0.8, 1.0, 1.0]):
            isolation.record(
                t * 33,
                {
                    "Right-index": dict(score=s * isolation.span["Right-index"]),
                    "Right-ring": dict(score=0.42 * s * isolation.span["Right-ring"]),
                },
                {"Right-index": 0.2 * s, "Right-ring": 0.16 * s},
            )
        self.assertIsNone(isolation.follower("Right-ring", 66))

    def test_export_differentiates_path_and_interference(self):
        import json
        from check_export import check
        from unittest.mock import patch

        group = self.group([("Right", "index"), ("Right", "middle")])
        for run, level in zip(group.members.values(), [1.0, 0.42]):

            def read(t, g, p, w, level=level):
                i = t // 33
                s = sample(i, level * float(40 <= i < 47 or 75 <= i < 82))
                if 75 <= i < 82:
                    s.x[1] = 0.02 * self.profile.amplitude * self.profile.residual * 1.4
                return s

            run.ext.read = read
        frames = []
        hand = dict(points=[], world=[])
        with patch("motion_lab.decode_image", return_value=np.zeros((270, 480))):
            for i in range(330):
                result = group.frame(
                    dict(time=i * 33, image="mock", hands={"Right": hand})
                )
                if result["state"] == "done":
                    break
                frames.append(
                    dict(
                        media_ms=i * 33,
                        t_ms=i * 33 - 850,
                        hands={"Right": {"palm_px": 60}},
                        fingers=result["members"],
                    )
                )
        doc = dict(
            engine=VERSION,
            schema="pthoven.palm-motion.v1",
            fingers=list(group.members),
            results=result["members"],
            frames=frames,
        )
        restored = json.loads(json.dumps(doc, allow_nan=False))
        report = check(restored)
        self.assertEqual(report["mismatches"], 0)
        self.assertEqual(
            report["results"]["Right-index"]["failed_checks"]["path_residual"], 1
        )
        self.assertEqual(report["results"]["Right-middle"]["filtered"], 1)
        self.assertTrue(
            any(
                v["fingers"]["Right-middle"].get("blocked_by") == "Right-index"
                for v in frames
            )
        )
        self.assertEqual(report["results"]["Right-index"]["test_palm_px"], 60)
        restored["results"]["Right-index"]["events"] = []
        self.assertGreater(check(restored)["mismatches"], 0)

    def test_missing_input_and_gap_trace(self):
        trace = {}
        d = Detector(self.profile, self.rest)
        d.update(sample(0), trace=trace)
        self.assertFalse(trace["gap_reset"])
        d.update(sample(7), trace=trace)
        self.assertTrue(trace["gap_reset"])
        d.update(None, trace=trace)
        self.assertEqual(trace["decision"], "missing")

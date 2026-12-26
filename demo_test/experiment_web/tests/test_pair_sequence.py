import json
import unittest

from models.pair_sequence import PairSession, LABELS, replay
from check_export import check


def hand(label, amount):
    pts = [[0.5, 0.82, 0]]
    for finger in range(5):
        move = (
            label == "both"
            and finger in (1, 2)
            or label == "index"
            and finger == 1
            or label == "middle"
            and finger == 2
        )
        for j in range(4):
            pts.append(
                [
                    0.32 + finger * 0.09,
                    0.54 - 0.085 * j + (0.035 * j * amount if move else 0),
                    0,
                ]
            )
    return pts


def run(session, step, labels, *, drop=False, angle=False):
    frames = []
    session.begin(step)
    for i in range(331):
        t = i * 1000 / 30
        s = t - 850
        k = int(s // 1000)
        label = labels[k] if 0 <= k < len(labels) else "rest"
        pts = hand(label, max(0, 1 - abs(s % 1000 - 500) / 300))
        if angle:
            pts = [[1 - y, 0.1 + x * 0.78, z] for x, y, z in pts]
        f = dict(time=t, aspect=1, points=None if drop and 1000 < t < 9500 else pts)
        out = session.frame(f)
        frames.append(dict(f, label=out.get("label"), phase=out.get("phase")))
        if out["state"] in ("trained", "done"):
            return out, frames
    raise AssertionError("session failed to finish")


class TestSequence(unittest.TestCase):
    def trained(self):
        session = PairSession("Right")
        for n, label in enumerate(LABELS[1:]):
            result, _ = run(session, label, [label] * 5)
            self.assertEqual(result["examples"][label], 5)
            self.assertEqual(result["ready"], n == 2)
        return session

    def test_mixed_events_and_replay(self):
        seq = ["index", "both", "middle", "middle", "index", "both"]
        result, frames = run(self.trained(), "test", seq)
        self.assertEqual([e["label"] for e in result["events"]], seq)
        doc = dict(
            result, schema="pthoven.pair-sequence.v1", hand="Right", frames=frames
        )
        self.assertEqual(
            check(json.loads(json.dumps(doc, allow_nan=False)))["mismatches"], 0
        )
        doc["events"] = []
        self.assertGreater(replay(doc)["mismatches"], 0)

    def test_rest_and_missing(self):
        session = self.trained()
        result, _ = run(session, "test", [])
        self.assertEqual(result["events"], [])
        self.assertGreater(result["coverage"], 0.98)
        result, _ = run(session, "test", ["both"] * 8, drop=True)
        self.assertFalse(result["events"])
        self.assertLess(result["coverage"], 0.2)

    def test_held_pose_and_bad_retraining(self):
        session = self.trained()
        previous = session.net
        with self.assertRaises(ValueError):
            run(session, "middle", [])
        self.assertIs(session.net, previous)
        result, _ = run(session, "test", ["index"])
        self.assertEqual(result["counts"]["index"], 1)

    def test_rotation(self):
        result, _ = run(self.trained(), "test", ["index", "middle", "both"], angle=True)
        self.assertEqual(result["counts"], dict(index=1, middle=1, both=1))

    def test_missing_and_duplicate_frames(self):
        session = PairSession("Left")
        with self.assertRaises(ValueError):
            session.begin("test")
        session.begin("index")
        self.assertEqual(session.frame(dict(time=10, aspect=1))["state"], "missing")
        with self.assertRaises(ValueError):
            session.frame(dict(time=10, aspect=1))

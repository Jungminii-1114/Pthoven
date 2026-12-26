"""Synthetic motion and temporary records only. No real-camera accuracy claim."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from octave import Octave, key_at, catalog, LAYOUT
from pthoven_vision import session_report


def hand(x=0.25, lift=0.0, side="right", offset=0):
    p = [[offset, 0, 0] for _ in range(21)]
    p[5] = [offset + 0.04, 0.05, 0]
    p[17] = [offset - 0.04, 0.05, 0]
    p[9] = [offset, 0.08, 0]
    p[8] = [offset + 0.04, 0.12, -lift]
    return dict(
        handedness=side,
        handedness_score=0.95,
        world_landmarks=p,
        image_xy=[[1 - x, 0.85] for _ in p],
    )


class TestOctave(unittest.TestCase):
    def setUp(self):
        d = TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.s = Octave(Path(d.name))
        self.view = (0.54, False, False)

    def frame(self, t, *hands):
        return self.s.frame(t, hands, self.view)

    def test_keys(self):
        for k in LAYOUT:
            self.assertEqual(
                key_at(k["left"] + k["width"] / 2, k["height"] * 0.75), k["key"]
            )
        self.assertIsNone(key_at(-0.01, 0.5))

    def test_hand_and_gap(self):
        for t in range(0, 900, 50):
            self.assertFalse(self.frame(t, hand(side="left"))["ready"])
        for t in range(900, 1800, 50):
            r = self.frame(t, hand(offset=t * 0.0002))
            self.assertIsNone(r["key"])
        self.assertTrue(r["ready"])
        self.frame(1800, hand(lift=0.02))
        self.frame(1850)
        self.assertIsNone(self.frame(1900, hand())["key"])
        self.assertIsNone(self.s.motion.base)

    def exercise(self, lost=False, wrong=False):
        for t in range(0, 1000, 50):
            self.frame(t, hand())
        self.s.start(catalog()["octave-up-v2"], 60, None, 1000)
        for t in range(1050, 12001, 50):
            i = round((t - 4000) / 1000)
            x = 0.04 + 0.92 * ((0 if wrong else i) + 0.5) / 8
            lift = 0.022 if 0 <= i < 8 and -150 <= t - 4000 - i * 1000 < 0 else 0
            hands = [] if lost else [hand(x, lift)]
            r = self.frame(t, *hands)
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

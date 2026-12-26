"""Cross-package integration. Run from the repository with PYTHONPATH as in run_pthoven.py."""

import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from coach_lab import PATTERN, LEAD, add_routes
from pthoven_vision import live_coach, session_report
from pthoven_vision.api import create_app
from pthoven_vision.gemini import GeminiError
from test_pair_sequence import hand

ROOT = Path(__file__).resolve().parents[3]


class LiveDrillTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        app = FastAPI()
        add_routes(app, Path(folder.name))
        self.motion = next(r.endpoint for r in app.routes if r.path == "/motion")
        self.sid = self.motion(dict(action="pair_new", hand="Right", step="index"))["id"]
        self.time = 0
        for label in ("index", "middle", "both"):
            if label != "index":
                self.send(action="pair_begin", step=label)
            self.frames([label] * 5, 60, 700)

    def send(self, **kw):
        result = self.motion(dict(id=self.sid, **kw))
        if not isinstance(result, dict):
            self.fail(result.body.decode())
        return result

    def frames(self, pattern, bpm, lead, lost=False):
        period = 60000 / bpm
        for t in range(0, 11000, 33):
            self.time += 33
            phase = t - 850 - lead + 240
            k = round(phase / period)
            label = pattern[k] if 0 <= k < len(pattern) else "rest"
            pts = hand(label, max(0, 1 - abs(phase - k * period) / 300))
            out = self.send(
                action="frame", points=None if lost and t > 1200 else pts, aspect=1, time=self.time
            )
            if out["state"] in ("done", "trained"):
                return out
        self.fail("Test timed out")

    def test_drill_is_the_first_screen(self):
        client = TestClient(create_app(extra_routes=add_routes))
        page = client.get("/")
        self.assertEqual(str(page.url), "http://testserver/motion-lab.html?mode=pair")
        self.assertIn('href="/index.html"', page.text)
        self.assertIn("연습곡 가이드", client.get("/index.html").text)

    def test_tempo_reassessment(self):
        self.send(action="pair_begin", step="test", guided=True, bpm=60)
        score = self.frames(PATTERN, 60, LEAD)["score"]
        self.assertEqual(score["counts"]["matched"], 8, score["notes"])
        coach = score["coach"]
        self.assertFalse(coach["errors"])
        self.assertTrue(coach["report"]["rendered_sections"])
        cmd = coach["command"]
        req = dict(
            ticket=cmd["ticket"],
            state=cmd["state"],
            policy=cmd["policy"],
            next_attempt=cmd["next_id"],
            client_now_ms=self.time,
            client_expiry_ms=self.time + 5000,
        )
        output = subprocess.check_output(
            ["node", str(ROOT / "vision/examples/dh_command_client.mjs")],
            input=json.dumps(req),
            text=True,
        )
        ack = json.loads(output)["applied"]["data"]
        self.assertEqual(ack["applied_values"]["bpm"], 66)
        self.send(action="pair_begin", step="test", guided=True, bpm=66, coach_ack=ack)
        score = self.frames(PATTERN, 66, LEAD)["score"]
        self.assertEqual(score["attempt_id"], cmd["next_id"])
        self.assertFalse(score["coach"]["errors"])
        self.assertIn("reassessment_event", score["coach"]["comparison"])
        self.assertEqual(score["coach"]["action"], "keep_current")
        _, _, session, attempt = score["coach"]["detail_url"].split("/")
        data = session_report.load(self.folder, session, attempt)
        self.assertEqual([a["bpm"] for a in data["attempts"]], [60, 66])
        self.assertTrue(data["coach"][0]["linked"])

    def test_chord_missing_one_pad(self):
        self.send(action="pair_begin", step="test", guided=True, bpm=60)
        score = self.frames(["index", "middle", "index", "middle", "index", "both"], 60, LEAD)["score"]
        self.assertEqual(score["counts"], dict(matched=7, missed=1, wrong=0, extra=0, unknown=0))
        self.assertEqual(score["coach"]["command"]["ticket"]["change_set"][0]["arguments"]["bpm"], 50)
        self.send(action="pair_begin", step="test", guided=True, bpm=60)
        retry = self.frames(PATTERN, 60, LEAD)["score"]
        self.assertNotIn("comparison", retry["coach"])
        self.assertFalse(retry["coach"]["errors"])
        self.assertIn("command", retry["coach"])

    def drill(self, reply, pattern=PATTERN, **kw):
        calls = []

        def gemini(facts, moves):
            calls.append((facts, moves))
            if isinstance(reply, Exception):
                raise reply
            return reply

        gemini.model = "gemini-test"
        with patch.object(live_coach, "gemini", gemini):
            self.send(action="pair_begin", step="test", guided=True, bpm=60)
            coach = self.frames(pattern, 60, LEAD, **kw)["score"]["coach"]
        self.assertFalse(coach["errors"])
        return coach, calls

    def test_gemini_choice_is_proposed(self):
        # The local rules would speed up after a clean run, so slower can only come from Gemini.
        coach, calls = self.drill(("slower", "천천히 한 번 더 해보세요.", 900))
        self.assertEqual(coach["message"], "천천히 한 번 더 해보세요.")
        self.assertEqual(coach["profile"]["model_id"], "gemini-test")
        self.assertEqual(coach["command"]["ticket"]["change_set"][0]["arguments"]["bpm"], 50)
        facts, moves = calls[0]
        self.assertEqual(moves, dict(keep=60, slower=50, faster=66))
        self.assertEqual(facts["timing"], "on_time")
        self.assertNotIn("attempt-", json.dumps(facts))

    def test_gemini_failure_uses_local_rules(self):
        with self.assertLogs("pthoven_vision.live_coach", "WARNING"):
            coach, _ = self.drill(GeminiError("HTTP 429"))
        self.assertEqual(coach["profile"]["model_id"], "local-policy")
        self.assertEqual(coach["profile"]["fallback_from"], "gemini-test")
        self.assertEqual(coach["command"]["ticket"]["change_set"][0]["arguments"]["bpm"], 66)

    def test_unknown_notes_are_not_sent_to_gemini(self):
        coach, calls = self.drill(("slower", "x", 1), [], lost=True)
        self.assertEqual(calls, [])
        self.assertEqual(coach["profile"]["model_id"], "local-policy")
        self.assertNotIn("command", coach)

    def test_missing_hand(self):
        self.send(action="pair_begin", step="test", guided=True, bpm=60)
        score = self.frames([], 60, LEAD, lost=True)["score"]
        self.assertEqual(score["counts"]["unknown"], 8)
        self.assertNotIn("command", score["coach"])
        self.assertFalse(score["coach"]["errors"])

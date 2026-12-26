import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "analysis/src"), str(ROOT / "vision/examples/report_preview")]

from fastapi.testclient import TestClient  # noqa: E402
from play import ATTEMPTS, practice  # noqa: E402
from pthoven_vision.api import create_app  # noqa: E402
from pthoven_vision.contracts import B01Error  # noqa: E402
from pthoven_vision.session import B01  # noqa: E402
from pthoven_vision.session_report import load  # noqa: E402


class ReportPreviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.folder = folder.name
        cls.play = practice(cls.folder)
        cls.data = load(cls.folder, cls.play.session_id, cls.play.scores[-1]["attempt_id"])

    def test_matches_the_scorer(self):
        for view, score, record in zip(self.data["attempts"], self.play.scores, self.play.records, strict=True):
            for state, count in score["counts"].items():
                self.assertEqual(view[state], count)
            metrics = record["snapshot"]["metrics"]
            self.assertAlmostEqual(view["ratio"], metrics["matched_note_ratio"])
            self.assertAlmostEqual(view["abs"], metrics["timing_mae_ms"])

    def test_finds_the_planted_mistakes(self):
        for view, plan in zip(self.data["attempts"], ATTEMPTS):
            found = {s: [n["i"] + 1 for n in view["notes"] if n["state"] == s] for s in ("missed", "wrong", "unknown")}
            self.assertEqual(found, dict(missed=plan["skip"], wrong=sorted(plan["swap"]), unknown=plan["hidden"]))
        self.assertEqual([(s["i"] + 1, s["failed"]) for s in self.data["spots"]], [(24, 3), (25, 3), (9, 2), (12, 2)])
        self.assertEqual(self.data["mixups"][0], dict(key="솔", heard="파", count=5))
        self.assertEqual([p["measures"] for p in self.data["plan"][:1]], [[7]])

    def test_names_the_weakest_key(self):
        text = next(f for f in self.data["findings"] if f["kind"] == "건반")
        self.assertEqual(text["title"], "가장 자주 막힌 건반은 솔이에요")
        self.assertIn("16번 중 9번", text["text"])

    def test_coach_log_says_which_tempo_was_used(self):
        log = self.data["coach"]
        self.assertEqual([(c["proposed"], c["linked"], c["next"]) for c in log],
                         [(60, True, 60), (50, True, 50), (None, False, 60), (50, False, None)])

    def test_page_opens_from_the_score(self):
        client = TestClient(create_app(engine=B01(records=Path(self.folder))))
        page = client.get(self.play.scores[-1]["coach"]["detail_url"])
        self.assertEqual(page.status_code, 200)
        self.assertIn("text/html", page.headers["content-type"])
        self.assertNotRegex(page.text, r"__(DATA|BASSO|B\d)__")
        self.assertEqual(client.get(f"/report/{self.play.session_id}/attempt-none").status_code, 404)
        with self.assertRaises(B01Error):
            load(self.folder, "../secret", "attempt-none")

    def test_first_attempt_alone_still_makes_a_report(self):
        data = load(self.folder, self.play.session_id, self.play.scores[0]["attempt_id"])
        self.assertEqual((len(data["attempts"]), data["spots"]), (1, []))
        self.assertIn("마디만", data["plan"][0]["title"])

    def test_unknown_is_not_a_mistake(self):
        third = self.data["attempts"][2]
        self.assertEqual((third["total"], third["judged"], third["missed"]), (28, 26, 0))
        self.assertEqual(sum(g["total"] for g in self.data["keys"]), 28 * 4)

    def test_running_ahead_raises_the_played_tempo(self):
        first = self.data["attempts"][0]
        self.assertLess(first["drift"], 0)
        self.assertGreater(first["tempo"], first["bpm"])


if __name__ == "__main__":
    unittest.main()

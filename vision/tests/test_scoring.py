"""연습 시도 API: 화면 가이드 시작부터 B-03 점수까지. 합성 손으로 논리만 확인한다."""
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import test_b02
from pthoven_vision import live_coach
from pthoven_vision.api import PREFIX, create_app
from pthoven_vision.scoring import SONGS, load_chart
from test_b03_handoff import CYCLE

SONG = "pleyel-rondo-m1-4"


class ScoringTests(unittest.TestCase):
    def setUp(self):
        f = self.f = test_b02.B02SessionTests()
        f.setUp(fingers=["index"])
        f.calibrate(("index",))
        f.start()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.records = f.engine.records = Path(folder.name)
        self.http = TestClient(create_app(f.engine))

    def post(self, path, **body):
        return self.http.post(f"{PREFIX}/sessions/{self.f.sid}{path}", json={"command_epoch": self.f.s.epoch, **body})

    def open(self, **change):
        # 합성 손은 주기마다 15번째 프레임(600 ms)에 기준 자세로 돌아온다.
        return self.post("/attempts", **{**dict(clock_id="clock-a", song_id=SONG, bpm=60, guide_t0_ms=self.f.t+600.), **change})

    def tap(self, lift, hands=None):
        proposals = self.f.send(hands=self.f.hand({"index": lift}) if hands is None else hands)["data"]["input"]["proposals"]
        if proposals:
            self.post("/events/ack", decision_ref=proposals[0]["decision_ref"], clock_id="clock-a",
                      events=[{"event_id": p["event_id"], "emitted_ms": self.f.t+30.} for p in proposals])

    def play(self, skip=(), lost=()):
        """첫 네 음(F4, 0~3박)만 치고 곡 끝까지 손을 보인다."""
        for beat in range(13):
            for lift in CYCLE:
                self.tap(lift if beat < 4 and beat not in skip else 0, hands=[] if beat in lost else None)

    def test_song_is_scored_once_and_kept(self):
        aid = self.open().json()["data"]["attempt"]["attempt_id"]
        self.assertEqual(self.post(f"/attempts/{aid}/score").json()["diagnostics"]["boundary"]["error_code"], "ATTEMPT_NOT_FINISHED")
        self.play(skip=(1,), lost=(2,))
        first = self.post(f"/attempts/{aid}/score")
        self.assertEqual(first.status_code, 200, first.text)
        score = first.json()["data"]["score"]
        self.assertEqual([n["classification"] for n in score["notes"][:4]], ["matched", "missed", "unknown", "matched"])
        self.assertEqual(score["counts"], {"matched": 2, "wrong": 0, "missed": 7, "extra": 0, "unknown": 1})
        self.assertLess(abs(score["mean_signed_error_ms"]), 100)
        self.assertIs(score["contact_verified"], False)
        self.assertEqual(self.post(f"/attempts/{aid}/score").json(), first.json())
        self.assertEqual(len((self.records / f"{self.f.sid}.jsonl").read_text().splitlines()), 1)
        exported = self.post("/exports").json()["data"]["attempts"]
        self.assertEqual((len(exported), exported[0]["score"]), (1, score))

    def test_waiting_for_gemini_does_not_block_camera_frames(self):
        aid = self.open().json()["data"]["attempt"]["attempt_id"]
        self.play()
        free = []

        def gemini(facts, moves):
            def frame():
                free.append(self.f.s.lock.acquire(timeout=1))
                if free[0]:
                    self.f.s.lock.release()
            thread = threading.Thread(target=frame)
            thread.start()
            thread.join()
            return "keep", "같은 속도로 한 번 더 해보세요.", 10

        gemini.model = "gemini-test"
        with patch.object(live_coach, "gemini", gemini):
            coach = self.post(f"/attempts/{aid}/score").json()["data"]["score"]["coach"]
        self.assertEqual(free, [True])
        self.assertEqual(coach["profile"]["model_id"], "gemini-test")

    def test_attempts_scored_out_of_order_are_both_saved(self):
        first = self.open().json()["data"]["attempt"]["attempt_id"]
        self.play()
        second = self.open().json()["data"]["attempt"]["attempt_id"]
        self.play()
        for aid in (second, first):
            response = self.post(f"/attempts/{aid}/score")
            self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(len((self.records / f"{self.f.sid}.jsonl").read_text().splitlines()), 2)

    def test_bad_requests_are_rejected(self):
        for change, status in ((dict(song_id="../index"), 404), (dict(clock_id="other"), 422),
                               (dict(guide_t0_ms=1.), 422), (dict(bpm=0), 422), (dict(command_epoch=99), 409)):
            with self.subTest(change):
                self.assertEqual(self.open(**change).status_code, status)
        self.assertEqual(self.post("/attempts/none/score").status_code, 404)
        self.assertEqual(self.f.s.attempts, {})

    def test_paused_attempt_is_not_scored(self):
        aid = self.open().json()["data"]["attempt"]["attempt_id"]
        self.play()
        self.post("/pause")
        self.assertEqual(self.post(f"/attempts/{aid}/score").json()["diagnostics"]["boundary"]["error_code"], "ATTEMPT_INTERRUPTED")
        self.assertEqual(self.open().status_code, 409)

    def test_every_listed_song_opens(self):
        for path in SONGS.glob("*-m*.json"):
            with self.subTest(path.name):
                self.assertEqual(self.open(song_id=path.stem).status_code, 200)
                self.assertTrue(load_chart(path.stem)["notes"])


if __name__ == "__main__":
    unittest.main()

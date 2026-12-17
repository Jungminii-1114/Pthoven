"""RGB 프레임·좌표·라벨 저장 계약 (카메라 없이 임시 폴더에서 HTTP로 확인)."""
import json
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

import server.app
from server.rgb_store import RgbStore

JPEG = b"\xff\xd8synthetic\xff\xd9"
POINTS = [{"x": .5, "y": .5, "z": 0.0}] * 21


class QuietHandler(server.app.PTOVENHandler):
    def log_message(self, *args):
        pass


class RgbStoreTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / "rgb"
        patch = mock.patch.object(server.app, "RGB", RgbStore(self.root))
        patch.start()
        self.addCleanup(patch.stop)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), QuietHandler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def call(self, path, payload=None, expect=200):
        connection = HTTPConnection(*self.server.server_address, timeout=5)
        body = payload if payload is None or isinstance(payload, bytes) else json.dumps(payload)
        connection.request("GET" if payload is None else "POST", "/api/rgb/trials" + path, body)
        response = connection.getresponse()
        data = response.read()
        connection.close()
        self.assertEqual(response.status, expect, data[:300])
        return data if response.getheader("Content-Type") == "image/jpeg" else json.loads(data)

    def trial(self):
        trial_id = self.call("", {})["trial_id"]
        for frame in (0, 2):
            self.call(f"/{trial_id}/frames/{frame}", JPEG + bytes([frame]))
        rows = [{"frame_id": i, "t_ms": i * 16.7, "landmarks": POINTS if i else None} for i in range(4)]
        # 브라우저가 저장됐다고 주장해도 디스크에 없으면 누락이다.
        rows[1]["image_saved"] = True
        summary = self.call(f"/{trial_id}/finish", {"person_id": "p01", "frames": rows})
        self.assertEqual((summary["frames"], summary["missing_images"], summary["missing_landmarks"]), (4, 2, 1))
        return trial_id

    def label(self, trial_id, intervals, reviewer="r01", revision=0, expect=200):
        return self.call(f"/{trial_id}/labels", {"reviewer": reviewer, "base_revision": revision,
                                                 "intervals": intervals}, expect)

    def test_frame_id_links_image_time_and_landmarks(self):
        trial_id = self.trial()
        stored = self.call(f"/{trial_id}")
        self.assertEqual([r["image_saved"] for r in stored["frames"]], [True, False, True, False])
        self.assertFalse(stored["contact_verified"])
        self.assertIsNone(stored["truth"])
        self.assertEqual(self.call(f"/{trial_id}/frames/2"), JPEG + b"\x02")
        self.assertEqual(self.call("")["trials"][0]["trial_id"], trial_id)
        self.call(f"/{trial_id}/frames/1", JPEG, expect=400)

    def test_labels_round_trip_per_finger_and_reviewer(self):
        trial_id = self.trial()
        intervals = [{"finger": "ring", "label": "tap_attempt", "first_frame_id": 0, "last_frame_id": 2},
                     {"finger": "thumb", "label": "non_tap", "first_frame_id": 0, "last_frame_id": 1},
                     {"finger": "thumb", "label": "unknown", "first_frame_id": 2, "last_frame_id": 3}]
        self.label(trial_id, intervals)
        loaded = self.call(f"/{trial_id}/labels?reviewer=r01")
        self.assertEqual([(i["finger"], i["label"], i["last_t_ms"]) for i in loaded["intervals"]],
                         [("ring", "tap_attempt", 33.4), ("thumb", "non_tap", 16.7), ("thumb", "unknown", 16.7 * 3)])
        self.assertFalse(loaded["contact_verified"])
        self.assertEqual(self.call(f"/{trial_id}/labels?reviewer=r02")["intervals"], [])
        self.label(trial_id, [], revision=0, expect=400)
        self.assertEqual(self.label(trial_id, [], revision=1)["revision"], 2)

    def test_invalid_labels_are_rejected(self):
        trial_id = self.trial()
        ok = {"finger": "ring", "label": "non_tap", "first_frame_id": 0, "last_frame_id": 2}
        for change in ({"finger": "index"}, {"label": "contact"}, {"last_frame_id": 4}, {"first_frame_id": True},
                       {"first_frame_id": 3}, {"label": "tap_attempt", "last_frame_id": 1}):
            with self.subTest(change=change):
                self.label(trial_id, [{**ok, **change}], expect=400)
        self.label(trial_id, [ok, {**ok, "first_frame_id": 2, "last_frame_id": 3}], expect=400)
        self.label(trial_id, [], reviewer="../r01", expect=400)

    def test_invalid_frames_and_ids_are_rejected(self):
        trial_id = self.call("", {})["trial_id"]
        self.call(f"/{trial_id}/frames/0", b"not-a-jpeg", expect=400)
        self.call(f"/{trial_id}/frames/0", JPEG)
        self.call(f"/{trial_id}/frames/0", JPEG, expect=400)
        self.call("/../frames/0", JPEG, expect=400)
        for rows in ([], [{"frame_id": 1, "t_ms": 0}], [{"frame_id": 0, "t_ms": 5}, {"frame_id": 1, "t_ms": 5}],
                     [{"frame_id": 0, "t_ms": 0, "landmarks": POINTS[:20]}]):
            with self.subTest(rows=rows):
                self.call(f"/{trial_id}/finish", {"frames": rows}, expect=400)


if __name__ == "__main__":
    unittest.main()

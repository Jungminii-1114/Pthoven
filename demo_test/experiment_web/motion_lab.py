"""Local-only opt-in experiment. Existing Tap Lab routes are not exposed."""

import argparse
import base64
import math
import secrets
import time
from threading import Lock
from http import HTTPStatus
from http.server import ThreadingHTTPServer
from urllib.parse import urlparse

import cv2
import numpy as np

from models.palm_motion import Detector, Extractor, FINGERS, MAX_GAP, Profile, VERSION
from models.pair_sequence import PairSession
from models.finger_isolation import Isolation, TipResponse
from server.app import PTOVENHandler, WEB_ROOT


def decode_image(encoded):
    jpg = base64.b64decode(encoded, validate=True)
    gray = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_GRAYSCALE)
    if gray is None or gray.shape[1] != 480 or gray.shape[0] > 960:
        raise ValueError("카메라 이미지 형식을 확인하세요.")
    return gray


DIAGNOSTICS = "pthoven.palm-motion.v1"


def palm_width(landmarks, shape):
    def xy(p):
        return (p["x"], p["y"]) if isinstance(p, dict) else p[:2]

    a, b = xy(landmarks[5]), xy(landmarks[17])
    return math.hypot((a[0] - b[0]) * shape[1], (a[1] - b[1]) * shape[0])


def observation(sample, issue):
    if sample is None:
        return {"issue": issue}
    # Enough to replay the detector from Sample objects without storing images.
    return dict(x=sample.x.tolist(), flow=float(sample.motion), others=sample.others.tolist())


class Run:
    def __init__(self, hand, finger, *, compact_thumb=False):
        self.compact_thumb = compact_thumb and finger == "thumb"
        if hand not in ("Right", "Left") or finger not in FINGERS:
            raise ValueError("손과 손가락을 다시 선택하세요.")
        self.key = (hand, finger)
        self.profile = None
        self.response = None
        self.demo_widths = []
        self.demo_info = {}
        self.begin("learn")

    def begin(self, mode):
        if mode != "learn" and (mode != "test" or self.profile is None):
            raise ValueError("먼저 시범 동작을 학습하세요.")
        self.mode = mode
        self.ext = Extractor(self.key[1])
        self.rest, self.taps = [], []
        self.detector = None
        self.events = []
        self.first = self.last = None
        self.missing = 0
        self.covered = 0.0
        self.observed_at = None
        self.updated = time.monotonic()

    def frame(self, data, gray=None, *, defer_event=False, continuous=False):
        t = float(data["time"])
        if not math.isfinite(t) or (self.last is not None and t <= self.last):
            raise ValueError("프레임 시각이 올바르지 않아요.")
        self.updated = time.monotonic()
        self.last = t
        sample = None
        issue = "selected_hand_missing"
        if gray is None and data.get("image"):
            gray = decode_image(data["image"])
        if gray is not None:
            try:
                sample = self.ext.read(t, gray, data["points"], data["world"])
            except ValueError as exc:
                issue = str(exc)
            if self.mode == "learn" and sample is not None and data["points"]:
                self.demo_widths.append(palm_width(data["points"], gray.shape))
        if self.first is None:
            if sample is None:
                return dict(state="missing", count=0)
            self.first = t
        elapsed = t - self.first
        learn = self.mode == "learn"
        if sample is None:
            self.ext.previous = None
            if learn or elapsed < 850:
                raise ValueError("손을 놓쳤어요. 선택한 손 전체를 보여 주고 다시 시작하세요.")
            self.missing += 1
        if elapsed < 850:
            self.rest.append(sample)
            result = dict(state="rest", count=0, remaining=850 - elapsed)
            if not learn:
                result["sample"] = observation(sample, issue)
            return result
        if learn:
            self.taps.append(sample)
            if elapsed < 6500:
                return dict(state="learn", count=0, remaining=6500 - elapsed)
            self.profile = Profile.fit(self.rest, self.taps, compact_thumb=self.compact_thumb)
            self.response = TipResponse.learn(self.key[1], self.profile, self.taps)
            self.demo_info = dict(
                rest_frames=len(self.rest),
                tap_frames=len(self.taps),
                palm_px_median=float(np.median(self.demo_widths)) if self.demo_widths else None,
            )
            self.demo_widths.clear()
            self.rest.clear()
            self.taps.clear()
            return dict(state="trained", count=0, threshold=self.profile.threshold)
        if self.detector is None:
            self.detector = Detector(self.profile, self.rest)
        if not continuous and elapsed >= 10850:
            return dict(
                state="done",
                count=len(self.events),
                events=self.events,
                missing=self.missing,
                coverage=round(self.covered / 10000, 3),
                contact_verified=False,
                version=VERSION,
                diagnostics=DIAGNOSTICS,
                calibration=dict(
                    demo=self.demo_info,
                    center=self.detector.center.tolist(),
                    scale=self.profile.scale.tolist(),
                    axis=self.profile.axis.tolist(),
                    amplitude=float(self.profile.amplitude),
                    threshold=float(self.profile.threshold),
                    flow_min=float(self.profile.flow),
                    residual_max=float(self.profile.residual),
                    tip_direction=self.response.direction.tolist() if self.response else None,
                    span=self.response.span if self.response else 1.0,
                ),
                max_gap_ms=MAX_GAP,
            )
        previous_fire = self.detector.fired
        trace = {}
        result = self.detector.update(sample, trace=trace)
        result.update(trace=trace, sample=observation(sample, issue))
        if result["state"] == "unknown":
            self.observed_at = None
        else:
            if self.observed_at is not None and t - self.observed_at <= MAX_GAP:
                self.covered += t - self.observed_at
            self.observed_at = t
        self.tip_position = None
        if defer_event and sample is not None and self.response is not None:
            self.tip_position = float(
                (sample.x[:2] - self.detector.center[:2]) @ self.response.direction
            )
        if defer_event and result["event"]:
            self.detector.fired = previous_fire
        if result["event"] and not defer_event:
            self.events.append(round(elapsed - 850))
        return dict(result, count=len(self.events), remaining=10850 - elapsed)


class MultiTest:
    """One video clock, per-finger state and quality, independent of the learned runs."""

    def __init__(self, profiles):
        if not 2 <= len(profiles) <= 10:
            raise ValueError("손가락을 2~10개 선택하세요.")
        self.members = {}
        self.updated = time.monotonic()
        for src in profiles:
            if not isinstance(src, Run) or src.profile is None:
                raise ValueError("학습이 만료되었어요. 해당 손가락을 다시 학습하세요.")
            hand, finger = src.key
            key = f"{hand}-{finger}"
            if key in self.members:
                raise ValueError("같은 손가락은 한 번만 등록할 수 있어요.")
            src.updated = self.updated
            member = Run(hand, finger)
            member.profile = src.profile
            member.begin("test")
            member.response = src.response
            member.demo_info = src.demo_info
            self.members[key] = member
        self.isolation = Isolation(self.members)

    def frame(self, data, *, gray=None, continuous=False):
        self.updated = time.monotonic()
        hands = data.get("hands", {})
        if not isinstance(hands, dict):
            raise ValueError("양손 좌표 형식을 확인하세요.")
        if gray is None and data.get("image"):
            gray = decode_image(data["image"])
        results = {}
        for key, run in self.members.items():
            hand = hands.get(run.key[0])
            payload = {"time": data["time"]}
            if hand:
                payload.update(points=hand["points"], world=hand["world"])
            results[key] = run.frame(
                payload, gray if hand else None, defer_event=True, continuous=continuous
            )
        states = {r["state"] for r in results.values()}
        # Begin together even if the two hands first enter on different frames.
        if "missing" in states:
            for run in self.members.values():
                run.begin("test")
            return {"state": "missing", "count": 0}
        phase = "done" if states == {"done"} else "rest" if states == {"rest"} else "playing"
        t = float(data["time"])
        if phase == "playing":
            self.isolation.record(t, results, {k: r.tip_position for k, r in self.members.items()})
        for key, result in results.items():
            run = self.members[key]
            if result.get("event"):
                result["isolation"] = {}
                peer = self.isolation.follower(key, run.detector.start, trace=result["isolation"])
                if peer is None:
                    run.detector.fired = t
                    if not continuous:
                        run.events.append(round(t - run.first - 850))
                else:
                    result.update(event=False, blocked_by=peer)
            if phase == "done":
                result["calibration"]["peer_limits"] = self.isolation.limits[key]
            result.update(count=len(run.events), filtered=self.isolation.blocked[key])
        return dict(
            state=phase,
            members=results,
            count=sum(r["count"] for r in results.values()),
            remaining=None if continuous else next(iter(results.values())).get("remaining", 0),
            contact_verified=False,
        )


def dispatch(runs, data):
    for sid, run in list(runs.items()):
        if time.monotonic() - run.updated > 600:
            del runs[sid]
    sid = data.get("id")
    action = data["action"]
    if action in ("new", "multi", "pair_new"):
        if action == "pair_new":
            created = PairSession(data["hand"])
            created.begin(data["step"])
        elif action == "multi":
            ids = data["ids"]
            if not isinstance(ids, list) or not 2 <= len(ids) <= 10:
                raise ValueError("손가락을 2~10개 선택하세요.")
            created = MultiTest([runs.get(item) for item in ids])
        else:
            created = Run(data["hand"], data["finger"])
        if len(runs) >= 32:
            del runs[min(runs, key=lambda k: runs[k].updated)]
        sid = secrets.token_urlsafe(20)
        runs[sid] = created
        return dict(id=sid)
    if sid not in runs:
        raise ValueError("세션이 만료됐어요. 시범부터 다시 시작하세요.")
    run = runs[sid]
    if action == "close":
        del runs[sid]
        return {}
    if action == "pair_begin" and isinstance(run, PairSession):
        run.begin(data["step"])
        return {}
    if action == "test" and isinstance(run, Run):
        run.begin("test")
        return {}
    if action != "frame":
        raise ValueError("잘못된 요청입니다.")
    return run.frame(data)


class Handler(PTOVENHandler):
    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/":
            path = "/motion-lab.html"
        if path in {
            "/motion-lab.html",
            "/motion-lab.mjs",
            "/camera-session.mjs",
            "/tap-live-diagnostics.mjs",
        }:
            return self._serve_file(WEB_ROOT / path[1:])
        if path == "/api/health":
            return self._send_json(
                dict(
                    version=VERSION,
                    pair=True,
                    multi=True,
                    isolation=True,
                    diagnostics=DIAGNOSTICS,
                )
            )
        self.send_error(404)

    def do_POST(self):
        if self.path != "/motion" or self.headers.get_content_type() != "application/json":
            return self.send_error(400)
        try:
            data = self._read_json()
        except ValueError as exc:
            return self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
        with self.server.lock:
            self.process(data)

    def process(self, data):
        try:
            self._send_json(dispatch(self.server.runs, data))
        except (
            ValueError,
            KeyError,
            TypeError,
            IndexError,
            cv2.error,
            np.linalg.LinAlgError,
        ) as exc:
            self._send_json(
                {"error": str(exc) if isinstance(exc, ValueError) else "입력 형식을 확인하세요."},
                HTTPStatus.BAD_REQUEST,
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8771)
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as http:
        http.lock = Lock()
        http.runs = {}
        print(f"Palm Motion · http://127.0.0.1:{http.server_port}/", flush=True)
        http.serve_forever()

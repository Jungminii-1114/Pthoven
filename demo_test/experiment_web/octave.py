"""Single-player right-hand octave. Input detection never sees the score."""

import json
import math
from threading import Lock
from time import monotonic

import numpy as np
from fastapi import HTTPException

from coach_lab import Drill, scoring, TEMPOS, GAP_MS
from pthoven_vision.tracker import decode_image

KEYS = "C4 C#4 D4 D#4 E4 F4 F#4 G4 G#4 A4 A#4 B4 C5".split()
WHITE = [0, 2, 4, 5, 7, 9, 11, 12]
FINGERS = ["thumb", "index", "middle", "ring", "pinky"]
TIPS = np.array([4, 8, 12, 16, 20])
LAYOUT = [
    dict(key=KEYS[k], left=i / 8, width=1 / 8, height=1) for i, k in enumerate(WHITE)
]
for i in (1, 2, 4, 5, 6):
    LAYOUT.append(
        dict(key=KEYS[WHITE[i] - 1], left=(i - 0.29) / 8, width=0.58 / 8, height=0.53)
    )


def key_at(x, y):
    return next(
        (
            k["key"]
            for k in reversed(LAYOUT)
            if k["left"] <= x < k["left"] + k["width"] and 0 <= y <= k["height"]
        ),
        None,
    )


def catalog():
    songs = json.loads((scoring.SONGS / "index.json").read_text())["songs"]
    charts = [scoring.load_chart(s["id"]) for s in songs]
    scale = dict(
        id="octave-up-v2",
        title_ko="도에서 높은 도까지",
        time_signature=[4, 4],
        evaluation_policy=charts[0]["evaluation_policy"],
        attribution="Pthoven · 오른손 음계 연습",
        notes=[
            dict(
                id=f"scale-{i}",
                midi=60 + k,
                key=KEYS[k],
                onset_quarter=i,
                duration_quarter=1,
                source_measure_id=f"m{i//4+1}",
            )
            for i, k in enumerate(WHITE)
        ],
    )
    return {
        c["id"]: c
        for c in [scale] + charts
        if all(n["key"] in KEYS for n in c["notes"])
    }


class Motion:
    """Subtract palm motion, scale by palm width. Learn all resting tips at once."""

    def __init__(self):
        self.samples = []
        self.base = self.last = self.active = None
        self.cool = 0

    def update(self, t, world):
        if world is None or (self.last is not None and t - self.last > GAP_MS):
            self.__init__()
        if world is None:
            return None
        self.last = t
        p = np.asarray(world, dtype=float)
        width = np.linalg.norm(p[5] - p[17])
        if width < 0.015 or not np.isfinite(p).all():
            self.__init__()
            return None
        # Local palm frame keeps rotation and sideways travel out of the lift signal.
        across = (p[5] - p[17]) / width
        normal = np.cross(across, p[9] - p[0])
        size = np.linalg.norm(normal)
        if size < 0.01:
            self.__init__()
            return None
        normal /= size
        if normal[2] > 0:
            normal *= -1
        vec = (p[TIPS] - p[TIPS - 3]) / width
        features = vec @ np.stack([normal, np.cross(normal, across), across]).T
        if self.base is None:
            self.samples.append((t, features))
            if len(self.samples) >= 5 and t - self.samples[0][0] >= 650:
                self.base = np.median([s for _, s in self.samples], axis=0)
                self.samples.clear()
            return None
        delta = features - self.base
        lift = delta[:, 0] - 0.65 * np.median(delta[:, 0])
        # Thumb often opens sideways. Require some height evidence for that motion too.
        lift[0] += min(0.06, abs(delta[0, 2]) * 0.32)
        if self.active is None:
            i = int(np.argmax(lift))
            if t >= self.cool and lift[i] > 0.145:
                self.active = (i, t, float(lift[i]))
            elif max(abs(lift)) < 0.10:
                self.base += delta * 0.04
            return None
        i, start, peak = self.active
        self.active = (i, start, max(peak, float(lift[i])))
        if t - start > 1000:
            self.__init__()
        elif lift[i] < 0.055 and peak - lift[i] > 0.10:
            self.active = None
            self.cool = t + 105
            if t - start >= 35:
                return i
        return None


class Octave(Drill):
    def __init__(self, root):
        super().__init__(root, "right")
        self.motion = Motion()
        self.attempt = None
        self.seen = monotonic()
        self.clock = -1
        self.view = None

    def start(self, chart, bpm, ack, t):
        if self.motion.base is None or t - self.clock > 400 or self.attempt:
            raise ValueError("오른손을 건반 위에 편하게 놓고 다시 시작하세요.")
        self.prepare(bpm, ack)
        self.attempt = scoring.open_attempt(
            self, song_id=chart["id"], bpm=bpm, guide_t0_ms=t + 3000, chart=chart
        )
        try:
            self.coach.apply(ack, self.attempt)
        except Exception:
            self.attempt = None
            raise
        self.config_version = self.attempt["context"].actual_config.config_version
        return dict(
            start=self.attempt["guide_t0_ms"], end=self.attempt["context"].end_ms
        )

    def frame(self, t, hands, view):
        if view != self.view:
            if self.attempt:
                raise ValueError("연주 중에는 화면 설정을 바꿀 수 없어요.")
            self.motion = Motion()
            self.view = view
        self.clock = t
        top, mx, my = view
        # Worker sees a selfie-mirrored frame. Undo that mirror before display transforms.
        right = [
            h
            for h in hands
            if h["handedness"] == "right" and h["handedness_score"] >= 0.65
        ]
        h = right[0] if len(right) == 1 else None
        pts = (
            [[x if mx else 1 - x, 1 - y if my else y] for x, y in h["image_xy"]]
            if h
            else []
        )
        idx = self.motion.update(t, h["world_landmarks"] if h else None)
        ready = self.motion.base is not None
        out = dict(points=pts, ready=ready, key=None)
        if idx is not None:
            x, y = pts[TIPS[idx]]
            u, v = (x - 0.04) / 0.92, (y - top) / 0.41
            out["key"] = key_at(u, v)
        if self.attempt is None:
            return out
        c = self.attempt["context"]
        if t < c.start_ms:
            return out
        self.frames += 1
        if ready:
            self.valid += 1
            if self.previous is not None and t - self.previous <= GAP_MS:
                if self.usable and self.usable[-1]["end_ms"] == self.previous:
                    self.usable[-1]["end_ms"] = t
                else:
                    self.usable.append(dict(start_ms=self.previous, end_ms=t))
            if out["key"] and t < c.end_ms:
                ref = f"{c.attempt_id}-{self.frames}"
                self.events.append(
                    dict(
                        schema_version="virtual-input.v1",
                        event_id="event-" + ref,
                        candidate_id="candidate-" + ref,
                        candidate_frame_id=self.frames,
                        t_ms=t,
                        emitted_ms=t,
                        source="camera_pose",
                        track_id="right",
                        finger=FINGERS[idx],
                        kind="pose_tap_candidate",
                        contact_verified=False,
                        model_ref="palm-octave-v2",
                        policy_version="octave-v2",
                        image_xy_normalized=[x, y],
                        key_space_xy=[u, v],
                        virtual_key=out["key"],
                        midi_note=60 + KEYS.index(out["key"]),
                        input_status="accepted_provisional",
                        quality_flags=[],
                        evidence_refs=[ref],
                    )
                )
        self.previous = t if ready else None
        if t >= c.end_ms:
            try:
                out["score"] = self.finish()
            finally:
                self.attempt = None
        return out


def add_octave(app, records):
    charts = catalog()
    tracker = app.state.tracker
    sessions, lock = {}, Lock()

    @app.get("/api/v2")
    def settings():
        return dict(keys=LAYOUT, charts=list(charts.values()), tempos=TEMPOS)

    @app.post("/api/v2/{action}")
    def action(action: str, data: dict):
        with lock:
            for sid in list(sessions):
                if monotonic() - sessions[sid].seen > 90:
                    tracker.close(sid)
                    del sessions[sid]
            if action == "connect":
                if len(sessions) >= 4:
                    raise HTTPException(409, "열린 연습 창을 닫아 주세요.")
                session = Octave(records)
                sessions[session.session_id] = session
                tracker.prepare()
                return dict(sid=session.session_id)
            sid = data.get("sid")
            if not isinstance(sid, str) or sid not in sessions:
                raise HTTPException(404, "카메라를 다시 연결하세요.")
            s = sessions[sid]
            s.seen = monotonic()
            if action == "close":
                tracker.close(sid)
                del sessions[sid]
                return {}
            if action == "cancel":
                s.attempt = None
                return {}
            try:
                t = float(data["time"])
                if not math.isfinite(t) or t <= s.clock:
                    raise ValueError("카메라 시간이 올바르지 않아요.")
                if action == "start":
                    return s.start(
                        charts[data["song"]], data["bpm"], data.get("ack"), t
                    )
                if action == "frame":
                    status = tracker.status()
                    if status["state"] == "loading":
                        return dict(loading=True)
                    if status["state"] != "ready":
                        raise ValueError(
                            status["error"] or "손 추적 모델을 다시 연결하세요."
                        )
                    top = float(data["top"])
                    if not 0.1 <= top <= 0.58:
                        raise ValueError("건반 위치 오류")
                    rgb = decode_image(data["image"])
                    hands = tracker.infer(sid, np.ascontiguousarray(rgb[:, ::-1]), t)
                    return s.frame(t, hands, (top, bool(data["mx"]), bool(data["my"])))
                raise ValueError("지원하지 않는 동작입니다.")
            except (KeyError, TypeError, ValueError) as exc:
                raise HTTPException(400, str(exc)) from exc

"""Single-player right-hand octave. Input detection never sees the score."""

import json
import math
from threading import Lock
from time import monotonic
from typing import NamedTuple

from fastapi import HTTPException
from fastapi.responses import FileResponse

from coach_lab import Drill, scoring, TEMPOS, GAP_MS
from pthoven_vision.tracker import decode_image
from octave_motion import Motion, TIPS
from octave_palm import PalmOctave

KEYS = "C4 C#4 D4 D#4 E4 F4 F#4 G4 G#4 A4 A#4 B4 C5".split()
WHITE = [0, 2, 4, 5, 7, 9, 11, 12]
FINGERS = ["thumb", "index", "middle", "ring", "pinky"]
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


class View(NamedTuple):
    """Camera to display, then display to the shared C4–C5 keyboard."""
    top: float
    mx: bool
    my: bool
    width: float = 0
    inset: float = 0.04
    rotate: bool = False

    @classmethod
    def parse(cls, data):
        top = float(data["top"])
        if not 0.1 <= top <= 0.58:
            raise ValueError("건반 위치 오류")
        if data.get("vertical"):
            width, inset = float(data["width"]), float(data["inset"])
            if not 0.18 <= width <= 0.44 or not 0 <= inset <= 0.45:
                raise ValueError("세로 건반 크기 또는 위치 오류")
            return cls(top, bool(data["mx"]), bool(data["my"]), width, inset, bool(data["rotate"]))
        return cls(top, bool(data["mx"]), bool(data["my"]))

    def display(self, x, y):
        if self.rotate:
            x, y = 1-y, x
        return [1-x if self.mx else x, 1-y if self.my else y]

    def keyboard(self, x, y):
        if self.width:
            # C5 is at the top and C4 at the bottom. Sharps extend from the incoming tile edge on the left.
            return (0.96 - y) / 0.92, (x - (1 - self.inset - self.width)) / self.width
        return (x - 0.04) / 0.92, (y - self.top) / 0.41


class Octave(Drill):
    def __init__(self, root, mode="quick"):
        super().__init__(root, "right")
        self.motion = PalmOctave() if mode == "palm" else Motion()
        self.attempt = None
        self.seen = monotonic()
        self.clock = -1
        self.view = None

    def start(self, chart, bpm, ack, t):
        if not self.motion.ready or t - self.clock > 400 or self.attempt:
            raise ValueError("오른손을 보여 주고 다섯 손가락 보정을 완료하세요.")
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

    def frame(self, t, hands, view, preview=False, image_size=(1, 1), rgb=None):
        view = View(*view)
        if view != self.view:
            if self.attempt:
                raise ValueError("연주 중에는 화면 설정을 바꿀 수 없어요.")
            # Geometry changes only affect the overlay. Calibration uses raw palm coordinates.
            self.motion.interrupt()
            self.view = view
        self.clock = t
        # Use the same raw camera orientation as Palm Motion. Only mirror display coordinates.
        right = [
            h
            for h in hands
            if h["handedness"] == "right" and h["handedness_score"] >= 0.65
        ]
        h = right[0] if len(right) == 1 else None
        pts = (
            [view.display(x, y) for x, y in h["image_xy"]]
            if h
            else []
        )
        if preview and self.attempt is None:
            # Camera/framing changes are not examples. Preserve completed fingers.
            if isinstance(self.motion, PalmOctave):
                self.motion.interrupt()
            else:
                self.motion.update(t, None)
            return dict(points=pts, ready=False, key=None, calibration=self.motion.status())
        if isinstance(self.motion, PalmOctave):
            idx = self.motion.frame(t, h, rgb)
        else:
            idx = self.motion.update(
                t, h["world_landmarks"] if h else None,
                h["image_xy"] if h else None, image_size,
            )
        ready = self.motion.ready
        out = dict(points=pts, ready=ready, key=None, calibration=self.motion.status())
        if idx is not None:
            x, y = pts[TIPS[idx]]
            u, v = view.keyboard(x, y)
            out["key"] = key_at(u, v)
            if isinstance(self.motion, PalmOctave):
                self.motion.log_hit(t, idx, out["key"])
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
                        model_ref=getattr(self.motion, "version", "palm-octave-hybrid-v1"),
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

    @app.get("/v3.html", include_in_schema=False)
    def vertical_page():
        return FileResponse(scoring.ROOT / "web" / "v2.html")

    @app.get("/api/v2")
    def settings():
        return dict(keys=LAYOUT, charts=list(charts.values()), tempos=TEMPOS, modes=["palm", "quick"])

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
                mode = data.get("mode", "quick")
                if mode not in ("quick", "palm"):
                    raise HTTPException(400, "보정 방식을 확인하세요.")
                session = Octave(records, mode)
                sessions[session.session_id] = session
                tracker.prepare()
                return dict(sid=session.session_id, mode=mode)
            sid = data.get("sid")
            if not isinstance(sid, str) or sid not in sessions:
                raise HTTPException(404, "카메라를 다시 연결하세요.")
            s = sessions[sid]
            s.seen = monotonic()
            if action == "close":
                tracker.close(sid)
                del sessions[sid]
                return {}
            if action == "recalibrate":
                if s.attempt:
                    raise HTTPException(409, "연습을 먼저 중단하세요.")
                s.motion = type(s.motion)()
                s.calibration_version += 1
                return s.motion.status()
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
                    view = View.parse(data)
                    rgb = decode_image(data["image"])
                    hands = tracker.infer(sid, rgb, t)
                    return s.frame(
                        t,
                        hands,
                        view,
                        preview=data.get("preview") is True,
                        image_size=(rgb.shape[1], rgb.shape[0]),
                        rgb=rgb,
                    )
                raise ValueError("지원하지 않는 동작입니다.")
            except (KeyError, TypeError, ValueError) as exc:
                raise HTTPException(400, str(exc)) from exc

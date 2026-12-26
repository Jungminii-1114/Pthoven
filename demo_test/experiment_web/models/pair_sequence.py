"""Personal two-finger classifier. Consumes MediaPipe coordinates only."""

from __future__ import annotations

from collections import deque
import math
from statistics import median
import time
import numpy as np

from pthoven_tap.geometry import points

VERSION = "pair-sequence-1"
SCHEMA = "pthoven.pair-sequence.v1"
LABELS = ("rest", "index", "middle", "both")
REST_MS, DEMO_MS, TEST_MS, GAP_MS = 850, 5650, 10000, 140
STEPS = 12


def features(landmarks, aspect):
    """Orient in palm coordinates and scale by projected MCP width."""
    p = points(landmarks) * [1.0, 1.0 / aspect, 1.0]
    visible = p[[5, 6, 7, 8, 9, 10, 11, 12, 17], :2]
    if np.any(visible < 0) or np.any(visible > [1.0, 1.0 / aspect]):
        raise ValueError("두 손가락과 손바닥을 화면 안에 보여 주세요.")
    u = p[5, :2] - p[17, :2]
    width = np.linalg.norm(u)
    if width < 0.035:
        raise ValueError("손이 너무 작아요. 손이 조금 더 크게 보이도록 해 주세요.")
    u /= width
    v = np.array([-u[1], u[0]])
    if v @ (p[9, :2] - p[0, :2]) < 0:
        v = -v
    q = (p[[8, 12]] - p[[5, 9]]) / width
    distal = (p[[8, 12], :2] - p[[6, 10], :2]) / width
    return np.r_[(q[:, :2] @ np.stack((u, v)).T).ravel(), distal @ v, q[:, 2]]


def quiet_level(rest):
    if len(rest) < 10 or rest[-1][0] - rest[0][0] < 550:
        raise ValueError("손 전체를 보여 주고 시작할 때 잠시 멈춰 주세요.")
    x = np.stack([r[1][:4] for r in rest])
    noise = np.percentile(np.linalg.norm(x - np.median(x, axis=0), axis=1), 85)
    if noise > 0.09:
        raise ValueError(
            "시작 자세가 흔들렸어요. 처음에는 두 손가락을 편하게 내려놓으세요."
        )
    return float(max(0.085, 2.4 * noise))


class Segmenter:
    """One joint rise/return detector. One motion creates at most one window."""

    def __init__(self, threshold, sign=1):
        self.sign = sign
        self.threshold = threshold
        self.clear()

    def clear(self):
        self.history = deque(maxlen=60)
        self.path = []
        self.previous = None
        self.until = -math.inf
        self.state = "wait"

    def push(self, t, x):
        if x is None:
            self.clear()
            return None
        if self.previous is not None:
            dt = t - self.previous[0]
            if dt <= 0:
                return None
            if dt > GAP_MS:
                self.clear()
            else:
                x = x + (self.previous[1] - x) * math.exp(-dt / 24)
        self.previous = t, x
        self.history.append((t, x))
        while self.history[0][0] < t - 185:
            self.history.popleft()
        if not self.path:
            if t < self.until or t - self.history[0][0] < 80 or len(self.history) < 3:
                return None
            self.state = "ready"
            ref = np.median([v for stamp, v in self.history if t - stamp >= 65], axis=0)
            d = x[:4] - ref[:4]
            if (
                np.linalg.norm(d) < self.threshold
                or self.sign * (d[1] + d[3]) < 0.52 * self.threshold
            ):
                return None
            self.anchor = ref
            self.path = [(self.history[0][0], ref)] + list(self.history)[1:]
            self.start = t
            self.peak = d
            self.state = "lift"
            return None
        self.path.append((t, x))
        d = x[:4] - self.anchor[:4]
        if d @ self.peak > self.peak @ self.peak:
            self.peak = d
        if t - self.start > 950:
            self.clear()
            return None
        if d @ self.peak > 0.45 * (self.peak @ self.peak):
            return None
        path = self.path
        self.path = []
        self.history.clear()
        self.history.append((t, x))
        self.until = t + 115
        self.state = "return"
        if t - self.start < 55:
            return None
        return path


def window(path):
    """Resample a completed motion. No future frames or absolute hand position."""
    ts = np.array([r[0] for r in path])
    x = np.stack([r[1] for r in path])
    grid = np.linspace(ts[0], ts[-1], STEPS)
    seq = np.stack([np.interp(grid, ts, col) for col in x.T], axis=1)
    return seq - seq[0]


def describe(seq):
    # Keep relative amplitude, direction, distal extension, depth and relative timing.
    norm = np.linalg.norm(seq[:, :4], axis=1)
    peak = int(np.argmax(norm))
    scale = max(0.09, norm[peak])
    z = seq / scale
    z = z * np.array([0.8, 1, 0.8, 1, 0.6, 0.6, 0.18, 0.18])
    vel = np.diff(z[:, :4], axis=0)
    strength = np.linalg.norm(z[:, :4].reshape(STEPS, 2, 2), axis=2).max(axis=0)
    return np.r_[
        z.ravel() * 0.25,
        vel.ravel() * 0.15,
        z[peak],
        strength,
        strength[0] - strength[1],
        min(1.2, norm[peak]) * 1.5,
    ]


class SequenceNet:
    """A small supervised neural network over ordered samples, trained locally."""

    def __init__(self, demos):
        rng = np.random.default_rng(731)
        xs, ys = [], []
        for label in range(4):
            for seq in demos[label]:
                for warp, gain in ((1, 1), (0.88, 1.12), (1.12, 0.88)):
                    t = np.linspace(0, 1, STEPS)
                    warped = np.stack(
                        [np.interp(t**warp, t, col) for col in seq.T], axis=1
                    )
                    xs.append(describe(warped * gain))
                    ys.append(label)
        x = np.stack(xs)
        y = np.eye(4)[ys]
        weights = 1 / np.bincount(ys)[ys] / 4
        self.center = x.mean(axis=0)
        x = x - self.center
        a = rng.normal(0, 0.32, (x.shape[1], 20))
        b = np.zeros(20)
        c = rng.normal(0, 0.2, (20, 4))
        e = np.zeros(4)
        for _ in range(260):
            h = np.tanh(x @ a + b)
            err = (self.softmax(h @ c + e) - y) * weights[:, None]
            dh = (err @ c.T) * (1 - h * h)
            a -= 0.18 * (x.T @ dh + 0.002 * a)
            b -= 0.18 * dh.sum(axis=0)
            c -= 0.18 * (h.T @ err + 0.002 * c)
            e -= 0.18 * err.sum(axis=0)
        self.params = a, b, c, e

    @staticmethod
    def softmax(logits):
        ex = np.exp(logits - logits.max(axis=-1, keepdims=True))
        return ex / ex.sum(axis=-1, keepdims=True)

    def predict(self, seq):
        a, b, c, e = self.params
        scores = self.softmax(np.tanh((describe(seq) - self.center) @ a + b) @ c + e)
        label = int(np.argmax(scores))
        if scores[label] < 0.53:
            label = 0
        return LABELS[label], scores


def fit_demo(rest, rows):
    threshold = quiet_level(rest)
    valid = [x for _, x in rows if x is not None]
    if len(valid) < 35 or len(valid) < 0.8 * len(rows):
        raise ValueError("손 추적이 자주 끊겼어요. 이번 시범만 다시 해 주세요.")
    base = np.median([x[1] + x[3] for _, x in rest])
    lo, hi = np.percentile([x[1] + x[3] - base for x in valid], [10, 90])
    sign = 1 if hi >= -lo else -1
    seg = Segmenter(threshold, sign)
    for t, x in rest:
        seg.push(t, x)
    windows = []
    for t, x in rows:
        path = seg.push(t, x)
        if path is not None:
            windows.append(window(path))
    if len(windows) < 3 or len(windows) > 12:
        raise ValueError(
            f"완성된 동작 {len(windows)}회. 손을 내린 뒤 잠깐 쉬면서 5번 두드려 주세요."
        )
    return dict(
        windows=np.stack(windows).tolist(),
        rest=window(rest).tolist(),
        sign=sign,
        threshold=threshold,
    )


def train(demos):
    arrays = {i: np.array(demos[k]["windows"]) for i, k in enumerate(LABELS) if i}
    arrays[0] = np.array([demos[k]["rest"] for k in LABELS[1:]])
    return SequenceNet(arrays)


class PairSession:
    """One camera hand and three independent, replaceable demonstrations."""

    def __init__(self, hand):
        if hand not in ("Left", "Right"):
            raise ValueError("손 선택을 확인하세요.")
        self.hand = hand
        self.demos = {}
        self.net = None
        self.updated = time.monotonic()
        self.mode = None

    def begin(self, mode):
        if mode not in (*LABELS[1:], "test"):
            raise ValueError("시범 종류를 선택하세요.")
        if mode == "test" and self.net is None:
            raise ValueError("세 가지 시범을 모두 학습하세요.")
        self.updated = time.monotonic()
        self.mode = mode
        self.rest = []
        self.rows = []
        self.events = []
        self.segment = None
        self.last = self.first = self.observed = None
        self.covered = 0.0
        self.missing = 0

    def counts(self):
        return {
            label: sum(e["label"] == label for e in self.events) for label in LABELS[1:]
        }

    def _learn(self):
        demo = fit_demo(self.rest, self.rows)
        pending = {**self.demos, self.mode: demo}
        net = train(pending) if len(pending) == 3 else None
        self.demos = pending
        self.net = net
        self.rest.clear()
        self.rows.clear()
        self.mode = None
        return dict(
            state="trained",
            examples={k: len(v["windows"]) for k, v in pending.items()},
            ready=net is not None,
        )

    def frame(self, data):
        if self.mode is None:
            raise ValueError("시범 또는 테스트를 시작하세요.")
        self.updated = time.monotonic()
        t = float(data["time"])
        aspect = float(data["aspect"])
        if (
            not math.isfinite(t)
            or not 0.3 <= aspect <= 4
            or (self.last is not None and t <= self.last)
        ):
            raise ValueError("프레임 시간과 화면 비율을 확인하세요.")
        self.last = t
        x = None
        if data.get("points") is not None:
            try:
                x = features(data["points"], aspect)
            except ValueError:
                pass
        if self.first is None:
            if x is None:
                return dict(state="missing")
            self.first = t
        elapsed = t - self.first
        if elapsed < REST_MS:
            if x is None or (self.rest and t - self.rest[-1][0] > GAP_MS):
                raise ValueError(
                    "시작 자세를 놓쳤어요. 손을 보여 주고 다시 시작하세요."
                )
            self.rest.append((t, x))
            return dict(state="rest", remaining=REST_MS - elapsed)
        dt = elapsed - REST_MS
        if self.mode != "test":
            if dt >= DEMO_MS:
                return self._learn()
            self.rows.append((t, x))
            return dict(state="learn", remaining=DEMO_MS - dt)
        if self.segment is None:
            # Each trial gets a fresh rest baseline. Learned windows stay fixed.
            level = quiet_level(self.rest)
            self.segment = Segmenter(
                level, median([d["sign"] for d in self.demos.values()])
            )
            for stamp, vec in self.rest:
                self.segment.push(stamp, vec)
        if dt >= TEST_MS:
            self.mode = None
            return dict(
                state="done",
                events=self.events,
                counts=self.counts(),
                coverage=round(self.covered / TEST_MS, 3),
                missing=self.missing,
                contact_verified=False,
                engine=VERSION,
                calibration=self.demos,
                threshold=self.segment.threshold,
            )
        if x is None:
            self.missing += 1
            self.observed = None
        else:
            if self.observed is not None and t - self.observed <= GAP_MS:
                self.covered += t - self.observed
            self.observed = t
        path = self.segment.push(t, x)
        info = dict(
            state="playing",
            phase=self.segment.state if x is not None else "unknown",
            remaining=TEST_MS - dt,
            label="rest",
            counts=self.counts(),
        )
        if path is not None:
            label, scores = self.net.predict(window(path))
            info.update(label=label, scores=dict(zip(LABELS, scores.tolist())))
            if label != "rest":
                self.events.append(dict(t_ms=round(dt), label=label))
                info["counts"] = self.counts()
        return info


def replay(report):
    """Re-evaluate the exact submitted coordinates and fitted windows."""
    if report.get("schema") != SCHEMA or report.get("engine") != VERSION:
        raise ValueError("검지·중지 시계열 진단 형식을 확인하세요.")
    session = PairSession(report["hand"])
    session.demos = report["calibration"]
    session.net = train(session.demos)
    session.begin("test")
    mismatch = 0
    for frame in report["frames"]:
        result = session.frame(frame)
        mismatch += int(
            result.get("label") != frame.get("label")
            or result.get("phase") != frame.get("phase")
        )
    if result["state"] != "done":
        raise ValueError("테스트 종료 프레임이 없어요.")
    for key in ("events", "counts", "coverage", "missing"):
        mismatch += int(report[key] != result[key])
    return dict(mismatches=mismatch, counts=result["counts"], events=result["events"])

"""Personal, causal RGB + landmark tap classifier. No contact ground truth."""

from collections import deque
from dataclasses import dataclass
import logging

import cv2
import numpy as np

from pthoven_tap.geometry import FINGERS, points, unit

LOG = logging.getLogger("pthoven.palm")
VERSION = "palm-motion-1"
MAX_GAP = 140  # ms. Never join gestures across loss of tracking.


@dataclass
class Sample:
    t: float
    x: np.ndarray
    motion: float
    others: np.ndarray


class Extractor:
    """Coordinates and optical flow in the moving hand's frame."""

    def __init__(self, finger):
        self.ids = FINGERS[finger]
        self.previous = None

    def read(self, t, gray, image, world):
        h, w = gray.shape
        p = points(image, 2) * [w, h]
        q = points(world)
        a, b, c, tip = self.ids
        if np.any(p[[a, b, c, tip]] < 1) or np.any(p[[a, b, c, tip]] >= [w - 1, h - 1]):
            raise ValueError("손끝이 화면 밖에 있어요.")
        width = np.linalg.norm(p[5] - p[17])
        base = np.linalg.norm(q[5] - q[17])
        if width < 18 or base < 1e-4:
            raise ValueError("손바닥을 더 크게 보여 주세요.")
        u = unit(p[5] - p[17])
        v = np.array([-u[1], u[0]])
        if v @ (p[9] - p[0]) < 0:
            v = -v
        # Warp before flow so a whole-hand slide is not itself a tap.
        mat = np.stack([u, v]) * (64 / width)
        affine = np.column_stack((mat, [144, 80] - mat @ p[9]))
        plane = cv2.warpAffine(gray, affine, (288, 256))
        rel = (p - p[9]) @ mat.T / 64
        center = rel[tip] * 64 + [144, 80]
        motion = 0.0
        if self.previous is not None:
            last, old, xy = self.previous
            if 0 < t - last <= MAX_GAP:
                grid = np.array([(i, j) for i in (-5, 0, 5) for j in (-5, 0, 5)])
                origin = np.float32(grid + xy)
                end, ok, err = cv2.calcOpticalFlowPyrLK(
                    old, plane, origin, None, winSize=(13, 13), maxLevel=2
                )
                good = (ok.ravel() == 1) & (err.ravel() < 28)
                if good.sum() >= 3:
                    speed = np.linalg.norm(end[good] - origin[good], axis=1)
                    motion = float(np.median(speed) / 64 * 1000 / (t - last))
        self.previous = t, plane, center
        across = unit(q[5] - q[17])
        normal = unit(np.cross(across, q[9] - q[0]))
        basis = np.stack([across, np.cross(normal, across), normal])
        bones = [unit(q[j] - q[i]) for i, j in zip(self.ids, self.ids[1:])]
        # Use a separate chain for thumb (CMC, MCP, IP, TIP).
        features = np.r_[
            rel[tip] - rel[a],
            rel[tip] - rel[b],
            basis @ (q[tip] - q[a]) / base,
            basis @ bones[-1],
            bones[0] @ bones[1],
            bones[1] @ bones[2],
        ]
        others = np.array(
            [rel[j] - rel[i] for i, _, _, j in FINGERS.values() if j != tip]
        )
        return Sample(t, features, motion, others)


# Prevent very quiet channels from acquiring unbounded weights.
FLOOR = np.array([0.02] * 4 + [0.04] * 3 + [0.08] * 3 + [0.04] * 2)


def quiet(samples, *, compact_thumb=False):
    if len(samples) < 10 or samples[-1].t - samples[0].t < 550:
        raise ValueError("정지 구간이 짧아요. 손을 1초간 편하게 두세요.")
    x = np.stack([s.x for s in samples])
    center = np.median(x, axis=0)
    spread = 1.4826 * np.median(abs(x - center), axis=0)
    if np.median(spread / FLOOR) > 2:
        raise ValueError("정지 구간에서 손이 움직였어요.")
    # A short thumb arc produces smaller displacements. Never scale below
    # this user's measured jitter, even for the compact thumb profile.
    return center, np.maximum(spread, FLOOR * 0.6 if compact_thumb else FLOOR)


@dataclass
class Profile:
    scale: np.ndarray
    axis: np.ndarray
    amplitude: float
    threshold: float
    residual: float
    flow: float
    compact_thumb: bool = False

    @classmethod
    def fit(cls, rest, taps, *, compact_thumb=False):
        """Learn a noise-normalized motion subspace from unsegmented demonstrations."""
        center, scale = quiet(rest, compact_thumb=compact_thumb)
        if len(taps) < 30 or taps[-1].t - taps[0].t < 1700:
            raise ValueError("시범 구간이 짧아요.")
        ts = np.array([s.t for s in rest + taps])
        if np.any(np.diff(ts) <= 0) or np.max(np.diff(ts)) > MAX_GAP:
            raise ValueError("시범 중 추적이 끊겼어요. 손 전체를 보여 주세요.")
        x = (np.stack([s.x for s in taps]) - center) / scale
        # Learn from ~160 ms displacements, not absolute pose or frame index.
        t = ts[len(rest) :]
        earlier = np.searchsorted(t, t - 160)
        delta = x - x[earlier]
        lengths = np.linalg.norm(delta, axis=1)
        delta *= np.minimum(
            1.0, np.percentile(lengths, 90) / np.maximum(lengths, 1e-6)
        )[:, None]
        axis = np.linalg.svd(delta, full_matrices=False)[2][0]
        scores = x @ axis
        if -np.percentile(scores, 10) > np.percentile(scores, 90):
            axis = -axis
            scores = -scores
        amp = float(np.percentile(abs(delta @ axis), 90))
        noise = (np.stack([s.x for s in rest]) - center) / scale @ axis
        # Use the same time constant as inference for measuring rest noise.
        for i, dt in enumerate(np.diff(ts[: len(rest)]), 1):
            noise[i] += np.exp(-dt / (45 if compact_thumb else 29)) * (
                noise[i - 1] - noise[i]
            )
        threshold = max(
            0.25 if compact_thumb else 0.33, 3.5 * np.std(noise) / max(amp, 0.01)
        )
        if compact_thumb:
            LOG.debug(
                "thumb demo amplitude=%.2f noise_ratio=%.3f threshold=%.3f",
                amp,
                np.std(noise) / max(amp, 0.01),
                threshold,
            )
        # Reject static demos, one-off repositioning and poor separation.
        if amp < 3 or threshold > 0.75 or np.percentile(scores, 90) < 0.45 * amp:
            if compact_thumb:
                raise ValueError(
                    "엄지 움직임이 잘 구분되지 않아요. 손목을 편하게 두고 같은 자리에서 짧게 반복해 주세요."
                )
            raise ValueError(
                "들림 신호가 약해요. 평소보다 조금 또렷하게 두드려 주세요."
            )
        residual = np.linalg.norm(x - np.outer(scores, axis), axis=1) / amp
        limit = np.clip(np.percentile(residual, 85) * 1.5, 0.58, 0.92)
        flow = np.clip(np.percentile([s.motion for s in rest], 65) * 0.55, 0.12, 0.9)
        profile = cls(
            scale, axis, amp, float(threshold), float(limit), float(flow), compact_thumb
        )
        check = Detector(profile, rest)
        accepted = sum(check.update(s)["event"] for s in taps)
        if compact_thumb:
            LOG.debug("thumb demo completed=%d", accepted)
        if accepted < 2:
            raise ValueError(
                "두 번 이상의 들림과 복귀가 필요해요. 손을 처음 위치로 되돌려 주세요."
            )
        return profile


class Detector:
    def __init__(self, profile, rest):
        self.profile = profile
        self.center, _ = quiet(rest)
        self.rest_window = deque(maxlen=90) if profile.compact_thumb else None
        self.last = -np.inf
        self.fired = -np.inf
        self.clear()

    def clear(self):
        self.state = "wait"
        self.z = None
        self.stable = 0

    def _recover_thumb(self, sample):
        # A shifted neutral thumb can be outside both the rest band and the
        # score range. Only relearn the offset, never the demonstration axis.
        window = self.rest_window
        if window is None:
            return False
        if self.state != "wait" or sample.motion > max(0.5, 2.5 * self.profile.flow):
            window.clear()
            return False
        window.append(sample)
        while len(window) > 1 and sample.t - window[1].t >= 450:
            window.popleft()
        if len(window) < 6 or sample.t - window[0].t < 450:
            return False
        x = np.stack([s.x for s in window])
        center = np.median(x, axis=0)
        deviation = x - center
        if np.max(np.linalg.norm(deviation[:, :2], axis=1)) > 0.035:
            return False
        z = (
            (deviation / self.profile.scale)
            @ self.profile.axis
            / self.profile.amplitude
        )
        if np.percentile(abs(z), 90) > 0.22 or abs(z[-1]) > 0.2:
            return False
        self.center = center
        window.clear()
        self.clear()
        LOG.debug("t=%d thumb neutral recentered", sample.t)
        return True

    def update(self, sample, *, trace=None):
        # Optional evidence for replay. The public detector result is unchanged.
        if trace is not None:
            trace.update(before=self.state, decision="missing")
        out = dict(event=False, contact_verified=False)
        if sample is None:
            if self.rest_window is not None:
                self.rest_window.clear()
            self.clear()
            return dict(out, state="unknown")
        t = sample.t
        if trace is not None:
            trace.update(
                gap_reset=bool(np.isfinite(self.last) and t - self.last > MAX_GAP),
                decision="duplicate",
            )
        if t <= self.last:
            return dict(out, state="duplicate")
        if t - self.last > MAX_GAP:
            if self.rest_window is not None:
                self.rest_window.clear()
            self.clear()
        dt = t - self.last
        self.last = t
        if self._recover_thumb(sample):
            if trace is not None:
                trace["decision"] = "recenter"
            return dict(out, state="wait")
        p = self.profile
        x = (sample.x - self.center) / p.scale / p.amplitude
        raw = x @ p.axis
        residual = np.linalg.norm(x - raw * p.axis)
        if trace is not None:
            trace.update(
                raw=float(raw),
                residual=float(residual),
                decision="off_axis" if residual > 2.7 * p.residual else "score_outlier",
            )
        if residual > 2.7 * p.residual or abs(raw) > 3:
            self.clear()
            return dict(out, state="unknown")
        alpha = 1 - np.exp(-dt / (45 if p.compact_thumb else 29))
        z = self.z = float(raw if self.z is None else self.z + alpha * (raw - self.z))
        low = min(0.24, p.threshold * 0.52)
        if trace is not None:
            trace.update(decision="waiting_rest", low=float(low))
        if self.state == "wait":
            self.stable = (
                self.stable + 1 if abs(z) < low and residual < p.residual else 0
            )
            if self.stable >= 2:
                self.state = "ready"
                self.floor = z
                self.anchor = sample
        elif self.state == "ready":
            self.floor = max(-0.45, min(z, self.floor + 0.00035 * dt))
            if z <= self.floor or t - self.anchor.t > 500:
                self.anchor = sample
            if trace is not None:
                trace.update(
                    floor=float(self.floor),
                    rise=float(z - self.floor),
                    decision=(
                        "below_lift"
                        if z < low or z - self.floor < p.threshold
                        else "cooldown"
                    ),
                )
            if z >= low and z - self.floor >= p.threshold and t - self.fired >= 105:
                if trace is not None:
                    trace["decision"] = "lift_started"
                self.state = "up"
                self.start = t
                self.target = self.other = 0.0
                self.peak = z
                self.fit_errors = [residual]
                self.flow = sample.motion
                self.n = 1
        else:
            self.target = max(
                self.target, np.linalg.norm(sample.x[:2] - self.anchor.x[:2])
            )
            self.other = max(
                self.other,
                np.max(np.linalg.norm(sample.others - self.anchor.others, axis=1)),
            )
            self.fit_errors.append(residual)
            self.flow = max(self.flow, sample.motion)
            self.peak = max(self.peak, z)
            if trace is not None:
                trace.update(
                    decision="waiting_return",
                    duration_ms=float(t - self.start),
                    peak=float(self.peak),
                    return_below=float(
                        min(0.45, self.floor + 0.45 * (self.peak - self.floor))
                    ),
                    target=float(self.target),
                    other=float(self.other),
                    peak_flow=float(self.flow),
                )
            if t - self.start > 1200:
                if trace is not None:
                    trace["decision"] = "lift_timeout"
                self.clear()
            elif z < self.floor + 0.45 * (self.peak - self.floor) and z < 0.45:
                median_error = float(np.median(self.fit_errors))
                gates = {
                    "short_lift": self.n >= 2 and t - self.start >= 45,
                    "weak_flow": self.flow >= p.flow,
                    "neighbor_dominant": self.other < max(0.12, 1.7 * self.target),
                    "path_residual": median_error <= p.residual,
                    "weak_return": self.peak - z >= 0.65 * p.threshold,
                }
                if trace is not None:
                    trace.update(
                        decision=(
                            "candidate" if all(gates.values()) else "return_rejected"
                        ),
                        failed=[k for k, ok in gates.items() if not ok],
                        median_error=median_error,
                    )
                if all(gates.values()):
                    out["event"] = True
                    self.fired = t
                self.state = "ready"
                self.floor = z
                self.anchor = sample
            else:
                self.n += 1
        return dict(
            out, state=self.state, score=round(z, 3), residual=round(float(residual), 3)
        )

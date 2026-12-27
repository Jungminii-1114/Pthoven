"""Right-hand, single-note detector. Never uses expected notes as evidence."""

from dataclasses import dataclass

import numpy as np

from models.pair_sequence import GAP_MS

TIPS = np.array([4, 8, 12, 16, 20])
REST_MS = 1500
LOST_MS = 700
DEMO_HOLD_MS = 100
DEMO_RETURN_MS = 100


def features(world, image_axis=None):
    if world is None:
        return None
    p = np.asarray(world, dtype=float)
    if p.shape != (21, 3) or not np.isfinite(p).all():
        return None
    if image_axis is not None:
        # A foreshortened 3D palm can magnify noise in both the scale and normal.
        # Keep 3D tip-to-knuckle vectors, but track rotation in the image plane.
        length = np.linalg.norm(p[9] - p[0])
        width = np.linalg.norm(image_axis)
        if length < 0.025 or width < 1e-6:
            return None
        x, y = image_axis / width
        basis = np.array([[0, y, x], [0, -x, y], [-1, 0, 0]])
        return (p[TIPS] - p[TIPS - 3]) @ basis / (0.8 * length)
    width = np.linalg.norm(p[5] - p[17])
    if width < 0.015:
        return None
    across = (p[5] - p[17]) / width
    normal = np.cross(across, p[9] - p[0])
    size = np.linalg.norm(normal)
    if size < 0.01:
        return None
    normal /= size
    if normal[2] > 0:
        normal *= -1
    # Express tips relative to their own bases, in palm-width units.
    vec = (p[TIPS] - p[TIPS - 3]) / width
    return vec @ np.stack([normal, np.cross(normal, across), across]).T


def relative(delta):
    # Remove common lift. Keep some extension/sideways evidence, especially for the thumb.
    out = delta.copy()
    out[..., 0] -= 0.65 * np.median(delta[..., 0], axis=-1, keepdims=True)
    out[..., 1:] *= 0.35
    out[..., 0, 2] *= 2
    return out


def stable_pose(rows):
    base = np.median(rows, axis=0)
    spans = np.linalg.norm(relative(rows - base), axis=-1)
    noise = np.percentile(spans, 90, axis=0)
    if np.max(noise) > 0.105 or np.max(spans[-1]) > 0.12:
        return None
    return base, noise


@dataclass
class Stroke:
    finger: int
    start: float
    vector: np.ndarray
    peak: float
    peer: float
    frames: int = 1


@dataclass
class Example(Stroke):
    lifted: bool = False
    returning: float | None = None
    return_frames: int = 0
    image_peak: float = 0.0


def tip_offsets(tips, origin):
    # Compensate for hand translation in the source image, before any UI flip.
    delta = tips - origin
    return np.linalg.norm(delta - np.median(delta, axis=-2, keepdims=True), axis=-1)


class Motion:
    """A stable rest window, then one complete lift/return per finger."""

    def __init__(self):
        self.samples = []
        self.image_axis = False
        self.last = self.base = self.active = None
        self.noise = np.zeros(5)
        self.tip_base = None
        self.tip_noise = np.zeros(5)
        self.axes = np.zeros((5, 3))
        self.peaks = np.zeros(5)
        self.thresholds = np.zeros(5)
        self.gain = np.ones(5)
        self.done = 0
        self.cool = 0
        self.visible = False
        self.armed = False
        self.reason = ""
        self.progress = 0.0

    @property
    def ready(self):
        return self.visible and self.base is not None and self.done == 5

    def status(self):
        if not self.visible:
            phase = "lost"
        elif self.base is None:
            phase = "rest"
        elif self.done == 5:
            phase = "ready"
        elif self.active:
            if not self.active.lifted:
                phase = "hold"
            else:
                phase = "confirm" if self.active.returning is not None else "return"
        else:
            phase = "lift" if self.armed else "settle"
        return dict(
            phase=phase,
            completed=self.done,
            reference="image_axis" if self.image_axis else "palm",
            progress=self.progress,
            reason=self.reason,
            thresholds=self.thresholds.round(4).tolist(),
        )

    def interrupt(self):
        self.armed = False
        self.active = None
        self.samples.clear()
        self.progress = 0.0

    def _rest(self, t, f, tips, width, alternative=None):
        settling = self.base is not None
        duration = 650 if settling or self.done else REST_MS
        self.samples.append((t, f, tips, alternative))
        while len(self.samples) > 1 and t - self.samples[1][0] >= duration:
            self.samples.pop(0)
        self.progress = min(1.0, (t - self.samples[0][0]) / duration)
        if self.progress < 1 or len(self.samples) < 6:
            return
        _, rows, tip_rows, alternatives = zip(*self.samples)
        pose = stable_pose(np.stack(rows))
        if self.done < 5:
            tip_rows = np.stack(tip_rows)
            tip_base = np.median(tip_rows, axis=0)
            # Check whole-hand drift separately so a jittering pinky cannot
            # veto a stable palm. Require each tip to be quiet for the fallback.
            displacement = tip_rows - tip_base
            trying_alternative = pose is None and all(
                a is not None for a in alternatives
            )
            if not trying_alternative:
                displacement = np.median(displacement, axis=1)
            drift = np.linalg.norm(displacement, axis=-1)
            if (
                np.max(np.percentile(drift, 90, axis=0)) > 0.05 * width
                or np.max(drift[-1]) > 0.06 * width
            ):
                self.reason = "unstable"
                self.progress = 0.9
                return
            if trying_alternative:
                # Choose only at initial rest. Never mix axes across learned examples.
                pose = stable_pose(np.stack(alternatives))
                if pose is not None:
                    self.image_axis = True
        if pose is None:
            self.reason = "geometry" if not self.done else "unstable"
            self.progress = 0.9
            return
        base, noise = pose
        if self.done < 5:
            self.tip_base = tip_base
            self.tip_noise = np.percentile(
                tip_offsets(tip_rows, self.tip_base), 90, axis=0
            )
        self.base = base
        # Recenter between examples without retuning completed fingers.
        if settling:
            self.noise[self.done :] = noise[self.done :]
        else:
            self.noise = noise
            self._thresholds()
        self.samples.clear()
        self.reason = ""
        self.armed = True

    def _thresholds(self):
        # Keep a noise floor and limit the influence of a single exaggerated demonstration.
        self.thresholds[: self.done] = np.maximum(
            np.clip(
                0.48 * self.peaks[: self.done] * self.gain[: self.done], 0.044, 0.19
            ),
            1.45 * self.noise[: self.done],
        )

    def _demo(self, t, f, delta, move, tips, width):
        i = self.done
        amounts = np.linalg.norm(move, axis=1)
        amplitude = float(amounts[i])
        peer = float(np.max(np.delete(amounts, i)))
        onset = max(0.072, 2.1 * self.noise[i])
        rest = max(0.032, 1.2 * self.noise[i])
        offsets = tip_offsets(tips, self.tip_base)
        distance = offsets[i]
        image_onset = max(0.04 * width, 1.8 * self.tip_noise[i])
        if not self.armed:
            if t < self.cool:
                return
            # Resume immediately at the old pose. If the wrist or a resting
            # finger moved, learn the new neutral pose before the next lift.
            if amplitude < rest and peer < 0.125 and distance < image_onset:
                self.samples.clear()
                self.armed = True
                if self.reason in ("unstable", "geometry"):
                    self.reason = ""
            else:
                self._rest(t, f, tips, width)
            return
        if self.active is None:
            if amplitude < onset or distance < image_onset:
                if peer > max(0.15, 1.6 * amplitude):
                    self.reason = "neighbor"
                elif amplitude >= onset:
                    self.reason = "still"
                if max(amounts) < 0.055 and distance < image_onset:
                    self.base += 0.025 * delta
                    self.tip_base += 0.025 * (tips - self.tip_base)
                return
            self.reason = ""
            self.active = Example(
                i, t, move[i].copy(), amplitude, peer, image_peak=distance
            )
            return

        stroke = self.active
        stroke.peer = max(stroke.peer, peer)
        aligned = np.dot(stroke.vector, move[i]) > 0.5 * stroke.peak * amplitude
        if (
            not stroke.lifted
            and not aligned
            and amplitude >= onset
            and distance >= image_onset
        ):
            # A changing direction starts a new hold, never adds to the previous one.
            self.active = Example(
                i, t, move[i].copy(), amplitude, peer, image_peak=distance
            )
            return
        if stroke.returning is None and aligned:
            stroke.image_peak = max(stroke.image_peak, distance)
            if amplitude > stroke.peak:
                stroke.peak, stroke.vector = amplitude, move[i].copy()
        if t - stroke.start > 2200:
            self.reason = "timeout"
        elif not stroke.lifted:
            # A jump in estimated depth or a single noisy image cannot teach an axis.
            if amplitude >= onset * 0.75 and distance >= image_onset * 0.75 and aligned:
                stroke.frames += 1
                stroke.lifted = stroke.frames >= 3 and t - stroke.start >= DEMO_HOLD_MS
                return
            self.reason = "brief"
        else:
            # Require a sustained return in both channels, not a single baseline crossing.
            near = amplitude <= max(rest, min(0.11, stroke.peak * 0.35))
            image_rest = max(
                0.025 * width,
                1.5 * self.tip_noise[i],
                min(0.10 * width, 0.5 * stroke.image_peak),
            )
            if not near or distance > image_rest:
                stroke.returning = None
                stroke.return_frames = 0
                return
            if stroke.returning is None:
                stroke.returning = t
            stroke.return_frames += 1
            if stroke.return_frames < 3 or t - stroke.returning < DEMO_RETURN_MS:
                return
            if stroke.peak > 1.6 or stroke.peer > stroke.peak * 1.18:
                self.reason = "neighbor"
            else:
                self.axes[i] = stroke.vector / stroke.peak
                self.peaks[i] = stroke.peak
                self.done += 1
                self._thresholds()
                self.reason = ""
        self.interrupt()
        self.cool = t + 130

    def update(self, t, world, image_xy=None, image_size=(1, 1)):
        axis = tips = alternative = None
        width = 0.0
        if world is not None and (self.done < 5 or self.image_axis):
            xy = np.asarray(image_xy, dtype=float)
            if xy.shape != (21, 2) or not np.isfinite(xy).all():
                world = None
            else:
                xy = xy * image_size
                tips = xy[TIPS]
                axis = xy[5] - xy[17]
                width = np.linalg.norm(axis)
                if width < 1e-6:
                    world = None
        f = features(world, axis if self.image_axis else None)
        self.visible = f is not None
        gap = t - self.last if self.last is not None else 0
        if f is None or gap > GAP_MS:
            self.interrupt()
        if gap > LOST_MS:
            self.base = None
        if f is None:
            return None
        self.last = t
        if self.base is None:
            if not self.done and not self.image_axis:
                alternative = features(world, axis)
            self._rest(t, f, tips, width, alternative)
            return None
        delta = f - self.base
        move = relative(delta)
        if self.done < 5:
            self._demo(t, f, delta, move, tips, width)
            return None  # Never feed the final example into practice.
        signal = np.sum(move * self.axes, axis=1)
        scores = signal / self.thresholds
        if self.active is None:
            if t < self.cool:
                return None
            if np.max(scores) < 0.75 and np.min(scores) > -1.5:
                self.armed = True
                self.base += 0.025 * delta
            i = int(np.argmax(scores))
            if self.armed and scores[i] >= 1:
                self.active = Stroke(
                    i, t, move[i], float(signal[i]), float(np.partition(scores, -2)[-2])
                )
            return None
        stroke = self.active
        i = stroke.finger
        stroke.peak = max(stroke.peak, float(signal[i]))
        stroke.peer = max(stroke.peer, float(np.max(np.delete(scores, i))))
        if scores[i] >= 1:
            stroke.frames += 1
        if t - stroke.start > 1100:
            self.interrupt()
        elif scores[i] < 0.42:
            self.interrupt()
            self.cool = t + 105
            if t - stroke.start >= 35 and scores[i] > -1.5:
                # Only isolated, complete strokes can refine the initial scale.
                # Never use a song's expected note or change another finger's gain.
                ratio = stroke.peak / self.peaks[i]
                if (
                    stroke.frames >= 2
                    and stroke.peer < 0.8
                    and abs(scores[i]) < 0.4
                    and 0.7 <= ratio <= 1.35
                    and 70 <= t - stroke.start <= 650
                ):
                    self.gain[i] = np.clip(
                        0.94 * self.gain[i] + 0.06 * ratio, 0.85, 1.15
                    )
                    self._thresholds()
                return i
        return None

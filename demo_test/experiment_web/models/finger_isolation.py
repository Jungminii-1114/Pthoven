"""Same-hand co-motion rejection. Operates only on multi-finger candidates."""

from collections import deque
from dataclasses import dataclass

import numpy as np
from models.palm_motion import FINGERS, MAX_GAP


@dataclass
class TipResponse:
    # One column per finger in FINGERS order, in the rotating palm frame.
    direction: np.ndarray
    excursion: float
    changes: np.ndarray
    span: float

    @classmethod
    def learn(cls, finger, profile, taps):
        # Reuse landmarks already present during the solo demonstration. Retain
        # only high-signal displacements, never RGB or the original pose stream.
        axis = profile.axis[:2] / profile.scale[:2]
        if np.linalg.norm(axis) < 1e-6:
            return None
        direction = axis / np.linalg.norm(axis)
        t = np.array([s.t for s in taps])
        index = list(FINGERS).index(finger)
        tips = np.stack([np.insert(s.others, index, s.x[:2], axis=0) for s in taps])
        delta = tips - tips[np.searchsorted(t, t - 160)]
        motion = delta[:, index] @ direction
        amplitude = float(np.percentile(abs(motion), 90))
        if amplitude < 0.04:
            return None
        use = abs(motion) >= 0.7 * amplitude
        # Normalize by signed movement so lifts and returns agree.
        changes = delta[use] / motion[use, None, None] * amplitude
        # The detector scales speed over 160 ms. A slow full lift can thus
        # have a peak well above 1; compare fractions of complete solo lifts.
        scores = (
            (np.stack([s.x for s in taps]) / profile.scale)
            @ profile.axis
            / profile.amplitude
        )
        span = float(
            np.clip(np.percentile(scores, 90) - np.percentile(scores, 10), 1.0, 2.0)
        )
        return cls(direction, amplitude, changes, span)

    def limit(self, finger, target):
        index = list(FINGERS).index(finger)
        coupling = (self.changes[:, index] @ target.direction) / target.excursion
        # Require more independent evidence when the solo demonstration already
        # moved this finger. Bound the effect of noisy or contaminated demos.
        return float(np.clip(np.percentile(coupling, 75) + 0.16, 0.50, 0.74))


class Isolation:
    """Compare synchronized rises, without requiring simultaneous event times."""

    def __init__(self, members):
        self.history = {k: deque(maxlen=240) for k in members}
        self.span = {
            k: (run.response.span if run.response else 1.0)
            for k, run in members.items()
        }
        self.limits = {}
        self.blocked = {k: 0 for k in members}
        for key, target in members.items():
            self.limits[key] = {}
            for peer, source in members.items():
                if peer == key or source.key[0] != target.key[0]:
                    continue
                limit = 0.50
                if source.response is not None and target.response is not None:
                    limit = source.response.limit(target.key[1], target.response)
                self.limits[key][peer] = limit

    def record(self, t, results, positions=None):
        for key, result in results.items():
            history = self.history[key]
            score = result.get("score")
            if score is None or (history and t - history[-1][0] > MAX_GAP):
                history.clear()
            if score is not None:
                history.append((t, score / self.span[key], (positions or {}).get(key)))

    def excursion(self, key, start, peak_t):
        recent = [
            (t, y)
            for t, _, y in self.history[key]
            if start - 220 <= t <= peak_t and y is not None
        ]
        if len(recent) < 3:
            return 0.0
        return np.mean([y for t, y in recent if peak_t - t <= 55]) - np.percentile(
            [y for t, y in recent], 10
        )

    def follower(self, key, start, *, trace=None):
        # Compare the other fingers at the candidate's peak, not at return.
        # A finger that finished a previous tap should not suppress the next.
        own = self.history[key]
        if not own:
            return None
        peak_t, peak, _ = max((v for v in own if v[0] >= start), key=lambda v: v[1])
        floor = min(z for t, z, _ in own if start - 220 <= t <= peak_t)
        rise = peak - floor
        # A peer twice as strong as its demo must not demand twice the
        # evidence from a softer, independently lifted chord member.
        if trace is not None:
            trace.update(rise=float(rise), peak_media_ms=float(peak_t), peers={})
        if rise >= 0.74:
            return None
        for peer, limit in self.limits[key].items():
            window = [
                (t, z) for t, z, _ in self.history[peer] if start - 220 <= t <= peak_t
            ]
            if len(window) < 3 or window[-1][0] != peak_t:
                continue
            # Average a short peak neighborhood to reject a one-frame spike.
            level = np.mean([z for t, z in window if peak_t - t <= 55])
            other = level - min(z for _, z in window)
            if trace is not None:
                trace["peers"][peer] = dict(
                    rise=float(other), limit=float(limit * min(other, 1.1))
                )
            if other >= 0.60 and rise < limit * min(other, 1.1):
                # Preserve chords with unequal classifier scores if both
                # fingertips show comparably large, independent excursions.
                a = self.excursion(key, start, peak_t)
                b = self.excursion(peer, start, peak_t)
                # Match the base detector's 1.7x neighbor dominance rule.
                if trace is not None:
                    trace["peers"][peer].update(target_tip=float(a), peer_tip=float(b))
                if a >= 0.06 and 1.7 * a >= b:
                    continue
                self.blocked[key] += 1
                return peer
        return None

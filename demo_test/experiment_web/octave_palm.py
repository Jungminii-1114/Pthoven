"""Use the Palm Motion lab's per-finger demonstrations for continuous octave play."""

import logging

import cv2

from models.palm_motion import FINGERS, MAX_GAP, VERSION
from motion_lab import MultiTest, Run

LOG = logging.getLogger("pthoven.palm")
NAMES = tuple(FINGERS)
PREP_MS = 900


class PalmOctave:
    version = VERSION + "-compact-thumb-v1"

    def __init__(self):
        self.learned = []
        self.last = None
        self.interrupt()

    def interrupt(self):
        # Drop partial samples, detector history and optical flow, never learned profiles.
        self.training = self.player = None
        self.begin = None
        self.reason = ""
        self.phase = "lost"
        self.progress = 0.0
        self.remaining = 0
        self.last_hit = float("-inf")

    @property
    def ready(self):
        return self.phase == "ready"

    def log_hit(self, t, idx, key):
        LOG.debug("t=%d finger=%s key=%s", t, NAMES[idx], key or "outside")

    def status(self):
        return dict(
            mode="palm",
            phase=self.phase,
            completed=len(self.learned),
            reason=self.reason,
            progress=self.progress,
            remaining=self.remaining,
            thresholds=[run.profile.threshold for run in self.learned],
        )

    def frame(self, t, hand, rgb):
        if hand is None or rgb is None:
            self.interrupt()
            return None
        if self.last is not None and t - self.last > MAX_GAP:
            self.interrupt()
        self.last = t
        if self.begin is None:
            self.begin = t
        if t - self.begin < PREP_MS:
            self.phase = "prepare"
            self.remaining = PREP_MS - (t - self.begin)
            self.progress = 0
            return None

        points = dict(points=hand["image_xy"], world=hand["world_landmarks"])
        gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        try:
            if len(self.learned) < len(NAMES):
                self._learn(t, points, gray)
                return None
            return self._play(t, points, gray)
        except ValueError as error:
            self.interrupt()
            self.phase = "prepare"
            self.reason = str(error)
            self.begin = t + 1200
            LOG.debug("retry completed=%s reason=%s", len(self.learned), error)
            return None

    def _learn(self, t, points, gray):
        if self.training is None:
            self.training = Run("Right", NAMES[len(self.learned)], compact_thumb=True)
        r = self.training.frame(dict(time=t, **points), gray)
        if r["state"] == "missing":
            raise ValueError("손목과 해당 손끝이 화면에 들어오도록 해 주세요.")
        self.reason = ""
        if r["state"] == "trained":
            LOG.debug("learned %s threshold=%.3f", self.training.key[1], r["threshold"])
            # Do not retain a demo frame after training.
            self.training.ext.previous = None
            self.learned.append(self.training)
            self.training = None
            self.begin = t
            self.phase = "prepare"
            self.progress = 0
            self.remaining = PREP_MS
        else:
            self.phase = r["state"]
            self.remaining = r["remaining"]
            self.progress = 1 - self.remaining / (850 if self.phase == "rest" else 5650)

    def _play(self, t, points, gray):
        if self.player is None:
            self.player = MultiTest(self.learned)
        r = self.player.frame(
            dict(time=t, hands={"Right": points}), gray=gray, continuous=True
        )
        if r["state"] == "missing":
            raise ValueError("손목과 다섯 손끝을 모두 보여 주세요.")
        self.reason = ""
        if r["state"] == "rest":
            self.phase = "rest"
            self.remaining = next(iter(r["members"].values()))["remaining"]
            self.progress = 1 - self.remaining / 850
            return None

        results = r["members"]
        self.phase = (
            "ready"
            if any(v.get("score") is not None for v in results.values())
            else "lost"
        )
        if LOG.isEnabledFor(logging.DEBUG):
            trace = results["Right-thumb"]["trace"]
            if trace["decision"] in ("return_rejected", "candidate"):
                LOG.debug("t=%d thumb return %s", t, trace)
        candidates = [k for k, v in results.items() if v.get("event")]
        selected = None
        if candidates and t - self.last_hit >= 105:
            # The octave game accepts one note. Compare completed rises, not
            # the first finger that happened to cross a threshold on the way up.
            selected = max(
                candidates,
                key=lambda k: results[k]["trace"]["peak"]
                / self.player.isolation.span[k],
            )
            self.last_hit = t
        if LOG.isEnabledFor(logging.DEBUG):
            LOG.debug(
                "t=%d selected=%s %s",
                t,
                selected,
                [
                    (
                        k,
                        v.get("score"),
                        v["trace"]["decision"],
                        v["trace"].get("failed"),
                        v.get("blocked_by"),
                    )
                    for k, v in results.items()
                ],
            )
        return NAMES.index(self.player.members[selected].key[1]) if selected else None

"""Bounded event-time coverage, with explicit intervals for unobserved time."""
from collections import deque


class QualityTimeline:
    def __init__(self, max_age_ms=200, capacity=1200):
        self.max_age = max_age_ms
        self.intervals = deque(maxlen=capacity)
        self.last_t = None
        self.last_valid = False
        self.last_reasons = []
        self.processed = self.usable_count = 0

    def _append(self, start, end, usable, reasons):
        # Merge per-frame rows: at 30 FPS the capacity would otherwise cover only 40 seconds.
        last = self.intervals[-1] if self.intervals else None
        if last and last["end_ms"] == start and last["usable"] == usable and last["reasons"] == reasons:
            last["end_ms"] = end
        else:
            self.intervals.append({"start_ms": start, "end_ms": end, "usable": usable, "reasons": reasons})

    def observe(self, t_ms, valid, reasons):
        if self.last_t is not None:
            if t_ms <= self.last_t:
                raise ValueError("품질 시각은 증가해야 합니다.")
            split = min(t_ms, self.last_t+self.max_age) if self.last_valid else self.last_t
            if split > self.last_t:
                self._append(self.last_t, split, True, [])
            if t_ms > split:
                self._append(split, t_ms, False, ["TRACKING_GAP"] if self.last_valid else self.last_reasons[:])
        self.last_t, self.last_valid, self.last_reasons = t_ms, valid, list(reasons)
        self.processed += 1
        self.usable_count += int(valid)

    def snapshot(self, *, stalled=False):
        records = list(self.intervals)
        if stalled and self.last_t is not None:
            if self.last_valid:
                records.append({"start_ms": self.last_t, "end_ms": self.last_t+self.max_age, "usable": True, "reasons": []})
            records.append({"start_ms": self.last_t+self.max_age if self.last_valid else self.last_t,
                            "end_ms": None, "usable": False, "reasons": ["FRAME_STALLED"]})
        usable = [{k: r[k] for k in ["start_ms", "end_ms"]} for r in records if r["usable"]]
        unknown = [{k: r[k] for k in ["start_ms", "end_ms", "reasons"]} for r in records if not r["usable"]]
        duration = lambda flag: sum(r["end_ms"]-r["start_ms"] for r in records if r["usable"] == flag and r["end_ms"] is not None)
        return {"usable_intervals": usable, "unknown_intervals": unknown,
                "denominators": {"processed_frame_count": self.processed,
                    "usable_observation_count": self.usable_count,
                    "usable_duration_ms": duration(True), "unknown_duration_ms": duration(False),
                    "duration_scope": "retained_intervals", "count_scope": "session"}}


class InputCoverage:
    """Run-local coverage. An unavailable finger never erases a visible peer."""

    def __init__(self, fingers, max_age_ms):
        self.global_timeline = QualityTimeline(max_age_ms)
        self.fingers = {finger: QualityTimeline(max_age_ms) for finger in fingers}
        self.unavailable = []

    def observe(self, t_ms, states):
        self.unavailable = []
        for finger, timeline in self.fingers.items():
            state = states[finger]
            valid = state["usable"]
            if not valid:
                self.unavailable.append(finger)
            timeline.observe(t_ms, valid, [] if valid else state.get("blockers") or [state["code"]])
        any_valid = len(self.unavailable) < len(self.fingers)
        self.global_timeline.observe(t_ms, any_valid, [] if any_valid else ["NO_USABLE_FINGER"])

    def finger_gaps(self, *, stalled=False):
        # Only transmit unavailable spans. Coalesce adjacent identical causes.
        result = {}
        for finger, timeline in self.fingers.items():
            spans = result[finger] = []
            for row in timeline.intervals:
                if row["usable"]:
                    continue
                if (spans and spans[-1]["end_ms"] == row["start_ms"]
                        and spans[-1]["reasons"] == row["reasons"]):
                    spans[-1]["end_ms"] = row["end_ms"]
                else:
                    spans.append({"start_ms": row["start_ms"], "end_ms": row["end_ms"],
                                  "reasons": row["reasons"][:]})
            if stalled and timeline.last_t is not None:
                spans.append({"start_ms": timeline.last_t + (timeline.max_age if timeline.last_valid else 0),
                              "end_ms": None, "reasons": ["FRAME_STALLED"]})
        return result

    def snapshot(self, *, stalled=False):
        result = self.global_timeline.snapshot(stalled=stalled)
        result["denominators"]["count_scope"] = "input_run"
        result["finger_unknown_intervals"] = self.finger_gaps(stalled=stalled)
        result["unavailable_fingers"] = list(self.fingers) if stalled else self.unavailable[:]
        return result

"""Score the current rule engine on the same labels and splits as TapNet."""
from dataclasses import replace

import numpy as np

from .. import ENGINE_REVISION, PoseTapDetector
from . import LABEL_FINGERS
from .data import summary
from .scoring import metrics, score


def replay_rule(trial, raw, mode):
    """Replay one trial from a fresh detector. An uncalibrated finger stays silent."""
    saved = raw.get("calibration") or {}
    detector = PoseTapDetector({f: saved[f] for f in trial.fingers if f in saved}, mode=mode)
    usable = np.zeros_like(trial.seq.usable)
    found = []
    for i, row in enumerate(raw["frames"]):
        result = detector.update(row["t_ms"], row.get("world_landmarks"), row.get("landmarks"))
        for f, name in enumerate(trial.fingers):
            usable[i, f] = bool(result["signals"].get(name, {}).get("valid"))
        found.extend(result["events"])
    frame_at = {t: i for i, t in enumerate(trial.seq.times)}
    candidates = [dict(candidate_frame_id=frame_at[e["t_ms"]], t_ms=e["t_ms"], finger=e["finger"],
                       decision_latency_ms=e["decision_latency_ms"], contact_verified=False) for e in found]
    # Coverage must describe this engine's own observations, not TapNet's window.
    return replace(trial, seq=replace(trial.seq, usable=usable)), candidates, set(detector.models)


def score_rule(rows):
    """rows: (trial, candidates, calibrated fingers). Calibration failures count as misses in overall."""
    result = score([(t, c) for t, c, _ in rows])
    result["calibrated_only"], result["calibrated_trials"], result["decision_latency_median_ms"] = {}, {}, {}
    for name in (rows[0][0].fingers if rows else LABEL_FINGERS):
        own = [(t, c) for t, c, models in rows if name in models]
        delays = [e["decision_latency_ms"] for _, c in own for e in c if e["finger"] == name]
        result["calibrated_trials"][name] = {"calibrated": len(own), "total": len(rows)}
        result["calibrated_only"][name] = metrics(own)[name] if own else None
        result["decision_latency_median_ms"][name] = float(np.median(delays)) if delays else None
    return result


def rule_report(groups, raws, *, mode, by):
    report = dict(kind="rule", engine_revision=ENGINE_REVISION, mode=mode, split_by=by,
                  splits={key: [summary(t) for t in ts] for key, ts in groups.items()})
    for key in ("validation", "test"):
        if groups[key]:
            report[key] = score_rule([replay_rule(t, raws[t.meta["trial_id"]], mode) for t in groups[key]])
    return report

"""Replay the stored detector inputs from a Palm Motion JSON, without camera images."""

import argparse
from collections import Counter
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from models.palm_motion import Detector, Profile, Sample, VERSION
from models.finger_isolation import Isolation


def sample_at(frame, key):
    raw = frame["fingers"][key]["sample"]
    if "issue" in raw:
        return None
    return Sample(
        frame["media_ms"], np.asarray(raw["x"]), raw["flow"], np.asarray(raw["others"])
    )


def check(trial):
    if trial.get("schema") == "pthoven.pair-sequence.v1":
        from models.pair_sequence import replay

        return replay(trial)
    if (
        trial.get("schema") != "pthoven.palm-motion.v1"
        or trial.get("engine") != VERSION
    ):
        raise ValueError("현재 버전의 Palm Motion 진단 파일이 필요합니다.")
    keys = trial["fingers"]
    config = {k: trial["results"][k]["calibration"] for k in keys}
    # Pair thresholds are in the file. Reuse them instead of fitting new demos.
    isolation = Isolation(
        {k: SimpleNamespace(key=k.split("-"), response=None) for k in keys}
    )
    rest = [f for f in trial["frames"] if f["t_ms"] < 0]
    detectors = {}
    events = {k: [] for k in keys}
    reasons = {k: Counter() for k in keys}
    for k, c in config.items():
        isolation.span[k] = c["span"]
        isolation.limits[k] = c.get("peer_limits", {})
        profile = Profile(
            np.asarray(c["scale"]),
            np.asarray(c["axis"]),
            c["amplitude"],
            c["threshold"],
            c["residual_max"],
            c["flow_min"],
        )
        detectors[k] = Detector(profile, [sample_at(f, k) for f in rest])
    mismatch = 0
    for f in trial["frames"][len(rest) :]:
        t = f["media_ms"]
        results, positions, previous = {}, {}, {}
        for k, d in detectors.items():
            s = sample_at(f, k)
            previous[k] = d.fired
            results[k] = d.update(s)
            direction = config[k]["tip_direction"]
            if direction is not None and s is not None:
                positions[k] = float((s.x[:2] - d.center[:2]) @ direction)
            reasons[k].update(f["fingers"][k]["trace"].get("failed", []))
        isolation.record(t, results, positions)
        for k, d in detectors.items():
            peer = None
            if results[k]["event"]:
                peer = isolation.follower(k, d.start)
                if peer:
                    d.fired = previous[k]
                else:
                    events[k].append(round(t - rest[0]["media_ms"] - 850))
            expected = f["fingers"][k]
            if (
                expected.get("blocked_by") != peer
                or expected["count"] != len(events[k])
                or expected["state"] != results[k]["state"]
            ):
                mismatch += 1
    summary = {}
    for k, r in trial["results"].items():
        side = k.split("-")[0]
        widths = [
            f["hands"][side]["palm_px"]
            for f in trial["frames"]
            if f["t_ms"] >= 0 and f["hands"][side]
        ]
        if events[k] != r["events"] or isolation.blocked[k] != r.get("filtered", 0):
            mismatch += 1
        summary[k] = dict(
            events_ms=events[k],
            filtered=isolation.blocked[k],
            failed_checks=dict(reasons[k]),
            coverage=r["coverage"],
            demo_palm_px=config[k]["demo"].get("palm_px_median"),
            test_palm_px=float(np.median(widths)) if widths else None,
        )
    return dict(mismatches=mismatch, results=summary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("json", type=Path)
    args = parser.parse_args()
    report = check(json.loads(args.json.read_text(encoding="utf-8")))
    print(json.dumps(report, ensure_ascii=False, indent=2))
    raise SystemExit(int(bool(report["mismatches"])))

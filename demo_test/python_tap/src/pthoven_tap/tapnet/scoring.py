"""Observation-time events, per-finger matching and coverage-aware metrics."""
import numpy as np

from . import FINGERS
from .data import NEGATIVE
from .features import MAX_GAP_MS

TOLERANCE = 100.


def events(seq, scores, high=(.7, .7), low=(.3, .3), cooldown=100.):
    high, low = np.asarray(high), np.asarray(low)
    if not ((low >= 0) & (low < high) & (high <= 1)).all() or not 0 <= cooldown < np.inf:
        raise ValueError("require 0 <= low < high <= 1 and finite cooldown >= 0")
    if scores.shape != seq.usable.shape or not np.isfinite(scores).all():
        raise ValueError("invalid scores")
    armed = [False, False]
    fired = [-np.inf, -np.inf]
    out = []
    for i, t in enumerate(seq.times):
        for f, name in enumerate(FINGERS):
            if not seq.usable[i, f] or not i or seq.segments[i] != seq.segments[i-1]:
                armed[f] = False
                continue
            score = float(scores[i, f])
            if score <= low[f]:
                armed[f] = True
            elif armed[f] and score >= high[f]:
                armed[f] = False
                if t - fired[f] >= cooldown:
                    fired[f] = t
                    out.append(dict(candidate_frame_id=i, t_ms=float(t), finger=name,
                                    score=score, contact_verified=False))
    return out


def distance(t, interval):
    return max(0., interval[0] - t, t - interval[1])


def match(times, intervals):
    """Ordered one-to-one matching. Maximize hits, then minimize total absolute error."""
    n, m = len(times), len(intervals)
    action = np.zeros((n + 1, m + 1), np.int8)
    prev = [(0, 0.)] * (m + 1)
    for i, time in enumerate(times, 1):
        row = [(0, 0.)]
        for j, span in enumerate(intervals, 1):
            options = [prev[j], row[-1]]
            error = distance(time, span)
            if error <= TOLERANCE:
                hits, cost = prev[j-1]
                options.append((hits + 1, cost - error))
            best = max(options)
            row.append(best)
            action[i, j] = options.index(best)
        prev = row
    matched = {}
    while n and m:
        step = action[n, m]
        if step == 2:
            matched[n-1] = distance(times[n-1], intervals[m-1])
        n -= int(step != 1)
        m -= int(step != 0)
    return matched


def metrics(pairs):
    """Evaluate within each trial. Do not turn unreviewed time into negatives."""
    result = {}
    fingers = pairs[0][0].fingers if pairs else FINGERS
    for f, name in enumerate(fingers):
        tp = fp = fn = ignored = duplicate = reviewed = usable = negative_fp = 0
        negative_ms = 0.
        errors = []
        for trial, predictions in pairs:
            seq, labels, truth = trial.seq, trial.labels[:, f], trial.taps[f]
            reviewed += int((labels >= 0).sum())
            usable += int(((labels >= 0) & seq.usable[:, f]).sum())
            delta = np.diff(seq.times)
            negative = labels == NEGATIVE
            negative_ms += float(delta[negative[:-1] & negative[1:] & (delta <= MAX_GAP_MS)].sum())
            selected = [e for e in predictions if e["finger"] == name]
            times = [e["t_ms"] for e in selected if labels[e["candidate_frame_id"]] >= 0]
            ignored += len(selected) - len(times)
            matched = match(times, truth)
            errors.extend(matched.values())
            tp += len(matched)
            fn += len(truth) - len(matched)
            fp += len(times) - len(matched)
            for k, t in enumerate(times):
                if k not in matched:
                    duplicate += int(any(distance(t, span) <= TOLERANCE for span in truth))
                    negative_fp += int(negative[np.searchsorted(seq.times, t)])
        result[name] = dict(
            tp=tp, fp=fp, fn=fn, duplicates=duplicate, ignored=ignored,
            precision=tp/(tp+fp) if tp+fp else None, recall=tp/(tp+fn) if tp+fn else None,
            f1=2*tp/(2*tp+fp+fn) if tp+fp+fn else None,
            coverage=usable/reviewed if reviewed else None, reviewed_frames=reviewed,
            negative_ms=negative_ms, fp_per_negative_min=60000*negative_fp/negative_ms if negative_ms else None,
            error_median_ms=float(np.median(errors)) if errors else None,
            error_p95_ms=float(np.percentile(errors, 95)) if errors else None)
    return result


def score(pairs):
    return {"overall": metrics(pairs), "by_scenario": {
        s: metrics([(t, e) for t, e in pairs if t.meta["scenario"] == s])
        for s in sorted({t.meta["scenario"] for t, _ in pairs})}}

"""Strict reader for RGBStore v1. No engine decisions or inferred negatives."""
import json
import re
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

import numpy as np

from . import FINGERS, LABEL_FINGERS
from .features import STEP_MS, Sequence, encode

UNREVIEWED, UNKNOWN, NEGATIVE, POSITIVE = -2, -1, 0, 1


@dataclass
class Trial:
    meta: dict
    seq: Sequence
    labels: np.ndarray
    taps: list
    mask: np.ndarray
    fingers: tuple = FINGERS


def read_trial(path: Path, reviewer: str | None = None, fingers: tuple = FINGERS):
    raw = path.read_bytes()
    trial = json.loads(raw)
    if (trial.get("kind") != "pthoven_rgb_trial" or trial.get("schema_version") != 1
            or trial["trial_id"] != path.parent.name or trial["hand_side"] != "Right"):
        raise ValueError(f"{path}: expected right-hand RGBStore v1 trial")
    meta = {k: trial[k] for k in ("person_id", "session_id", "setup_id", "scenario", "trial_id")}
    if not all(isinstance(v, str) and v.strip() == v and v for v in meta.values()):
        raise ValueError(f"{path}: missing or padded ID")
    meta["sha256"] = sha256(raw).hexdigest()
    seq = encode(trial, fingers)
    frames = trial["frames"]
    # Changing session metadata or the clock origin must not turn one replay
    # into independent evidence. Hash only the observation stream, not labels.
    stream = [(round(float(r["t_ms"] - seq.times[0]), 4), r.get("landmarks"),
               r.get("world_landmarks")) for r in frames]
    meta["observation_sha256"] = sha256(json.dumps(
        stream, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()
    saved = np.array([r["image_saved"] is True for r in frames])
    meta["missing_images"] = int((~saved).sum())
    labels = np.full((len(frames), len(fingers)), UNREVIEWED, np.int8)
    taps = [[] for _ in fingers]
    guard = np.zeros_like(labels, bool)
    if reviewer is not None:
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,40}", reviewer):
            raise ValueError("invalid reviewer")
        target = path.parent / "labels" / f"{reviewer}.json"
        if not target.is_file():
            raise ValueError(f"{target}: missing reviewer labels")
        payload = target.read_bytes()
        record = json.loads(payload)
        if (record.get("kind") != "pthoven_rgb_labels" or record.get("schema_version") != 1
                or record["trial_id"] != meta["trial_id"] or record["reviewer"] != reviewer
                or record["evidence"] != "rgb_review" or record["contact_verified"] is not False):
            raise ValueError(f"{target}: label contract mismatch")
        meta.update(reviewer=reviewer, revision=record["revision"], label_sha256=sha256(payload).hexdigest())
        for item in record["intervals"]:
            if item["finger"] not in LABEL_FINGERS:
                raise ValueError("unknown label finger")
            if item["finger"] not in fingers:
                continue  # labelled for another finger set, e.g. index for rule scoring
            f = fingers.index(item["finger"])
            a, b = item["first_frame_id"], item["last_frame_id"]
            if type(a) is not int or type(b) is not int or not 0 <= a <= b < len(frames):
                raise ValueError("invalid label frame range")
            if (labels[a:b+1, f] != UNREVIEWED).any():
                raise ValueError("overlapping labels")
            start, end = seq.times[[a, b]]
            if item["first_t_ms"] != start or item["last_t_ms"] != end:
                raise ValueError("label/frame timestamp mismatch")
            label = {"tap_attempt": POSITIVE, "non_tap": NEGATIVE, "unknown": UNKNOWN}[item["label"]]
            labels[a:b+1, f] = label
            if label == POSITIVE:
                if not saved[a] or not saved[b]:
                    raise ValueError("missing RGB evidence at tap endpoint")
                taps[f].append((start, end))
                guard[:, f] |= (seq.times >= start - STEP_MS) & (seq.times <= end + STEP_MS)
    labels[(~saved)[:, None] & (labels >= 0)] = UNKNOWN
    mask = seq.usable & ((labels == POSITIVE) | ((labels == NEGATIVE) & ~guard))
    return Trial(meta, seq, labels, [sorted(events) for events in taps], mask, tuple(fingers))


def split(trials, by, validation, test=()):
    """Use explicit IDs so new recordings cannot silently reshuffle a split."""
    if by not in ("person_id", "session_id"):
        raise ValueError("invalid split key")
    val, test = set(validation), set(test)
    ids = {t.meta[by] for t in trials}
    if not val or val & test or not (val | test) <= ids:
        raise ValueError("check validation/test IDs and overlap")
    groups = {"train": [], "validation": [], "test": []}
    seen = {}
    for t in trials:
        fingerprint = t.meta["observation_sha256"]
        if fingerprint in seen:
            raise ValueError(f"duplicate observations: {seen[fingerprint]} and {t.meta['trial_id']}")
        seen[fingerprint] = t.meta["trial_id"]
        key = t.meta[by]
        groups["validation" if key in val else "test" if key in test else "train"].append(t)
    if not groups["train"]:
        raise ValueError("no separate training group")
    return groups


def summary(t):
    return {**t.meta, "frames": len(t.labels), "fingers": {
        name: {"taps": len(t.taps[f]), "usable": int(t.seq.usable[:, f].sum()),
               "positive": int((t.mask[:, f] & (t.labels[:, f] == POSITIVE)).sum()),
               "negative": int((t.mask[:, f] & (t.labels[:, f] == NEGATIVE)).sum()),
               "unknown": int((t.labels[:, f] == UNKNOWN).sum()),
               "unreviewed": int((t.labels[:, f] == UNREVIEWED).sum())}
        for f, name in enumerate(t.fingers)}}

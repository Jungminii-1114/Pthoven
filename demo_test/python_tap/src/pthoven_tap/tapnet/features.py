"""Causal feature extraction shared by training and offline replay."""
from dataclasses import dataclass

import numpy as np

from ..geometry import FINGERS, THUMB_ELEVATION_SPACE, extract_features, points, unit

STEP_MS = 1000 / 60
MAX_GAP_MS = 60
BINS = 31
CHANNELS = 99
CONTINUOUS = 77
TARGETS = [0, 3]  # thumb, ring in geometry.FINGERS order
PAIRS = ((0, 1), (3, 2), (3, 4))


def _pose(row, size):
    """Local coordinates. Image bounds are checked before pixel aspect correction."""
    tracking = row.get("tracking") or {}
    if tracking.get("reason", "ok") != "ok":
        return None
    try:
        world = points(row["world_landmarks"])
        image = points(row["landmarks"], 2)
        q = image * size
        x = unit(q[5] - q[17])
        forward = q[9] - q[0]
        y = unit(forward - x * (forward @ x))
        projection = np.stack((x, y)).T / np.linalg.norm(q[5] - q[17])
    except (ValueError, TypeError, KeyError):
        return None
    visible = ((image >= 0) & (image <= 1)).all(axis=1)
    if not visible[[0, 5, 9, 17]].all():
        return None
    pose = np.zeros((5, 8))
    slopes = np.zeros(3)
    valid = np.zeros(5, bool)
    for f, (name, indices) in enumerate(FINGERS.items()):
        if not visible[list(indices)].all():
            continue
        try:
            vector = extract_features(world, name)["vector"]
            if name == "thumb":
                slopes = extract_features(world, name, feature_space=THUMB_ELEVATION_SPACE)["vector"][3:6]
        except ValueError:
            continue
        pose[f, :6] = vector[:6]
        pose[f, 6:] = (q[indices[-1]] - q[indices[0]]) @ projection
        valid[f] = True
    return pose, slopes, valid


@dataclass
class Sequence:
    times: np.ndarray
    segments: np.ndarray
    values: np.ndarray
    valid: np.ndarray
    flags: np.ndarray
    grid: np.ndarray
    usable: np.ndarray

    def windows(self, mean, scale):
        # Normalize once per original frame. Sentinel row for left padding.
        normalized = np.where(self.valid, (self.values - mean) / scale, 0)
        base = np.column_stack((normalized, self.flags))
        history = np.pad(base, ((0, 1), (0, 0)))[self.grid]
        fresh = (self.grid != np.pad(self.grid[:, :-1], ((0, 0), (1, 0)), constant_values=-1))
        age = self.times[:, None] - np.arange(BINS - 1, -1, -1) * STEP_MS - self.times[self.grid]
        age = np.where(self.grid >= 0, np.maximum(0, age) / MAX_GAP_MS, 0)
        batch = np.concatenate((history, fresh[..., None], age[..., None]), axis=2)
        return np.ascontiguousarray(batch.transpose(0, 2, 1), dtype=np.float32)


def encode(trial, fingers=None):
    targets = TARGETS if fingers is None else [list(FINGERS).index(f) for f in fingers]
    rows = trial["frames"]
    size = np.array([trial["frame_width"], trial["frame_height"]], dtype=float)
    times = np.array([r["t_ms"] for r in rows], dtype=float)
    if not np.isfinite(size).all() or min(size) <= 0:
        raise ValueError("invalid image size")
    if not len(rows) or not np.isfinite(times).all() or (np.diff(times) <= 0).any():
        raise ValueError("strictly increasing frame times required")
    if any(row["frame_id"] != i for i, row in enumerate(rows)):
        raise ValueError("non-contiguous frame_id")
    n = len(rows)
    values = np.zeros((n, CONTINUOUS), np.float64)
    valid = np.zeros_like(values, bool)
    flags = np.zeros((n, 5, 4), bool)
    segments = np.zeros(n, int)
    previous = None
    for i, row in enumerate(rows):
        current = _pose(row, size)
        tracking = row.get("tracking") or {}
        identity = (row.get("track_id", tracking.get("track_id")), tracking.get("selected_side"))
        if i and (current is None or previous is None or identity != last_id
                  or times[i] - times[i-1] > MAX_GAP_MS):
            segments[i] = segments[i-1] + 1
            previous = None
        elif i:
            segments[i] = segments[i-1]
        last_id = identity
        if current is None:
            previous = None
            continue
        pose, slopes, ok = current
        values[i, :40] = pose.ravel()
        valid[i, :40] = ok.repeat(8)
        values[i, 40:43] = slopes
        valid[i, 40:43] = ok[0]
        flags[i, :, :2] = ok[:, None]
        if previous is not None:
            both = previous[2] & ok
            delta = (pose - previous[0])[:, [0, 1, 2, 6, 7]]
            values[i, 43:68] = delta.ravel() * (1000 / (times[i] - times[i-1]))
            valid[i, 43:68] = both.repeat(5)
            flags[i, :, 2:] = both[:, None]
        for j, (a, b) in enumerate(PAIRS):
            section = slice(68 + j*3, 71 + j*3)
            values[i, section] = pose[a, :3] - pose[b, :3]
            valid[i, section] = ok[a] and ok[b]
        previous = current

    # No interpolation. A gap, explicit loss or changed ID starts an empty history.
    bins = times[:, None] - np.arange(BINS - 1, -1, -1) * STEP_MS
    grid = np.searchsorted(times, bins, side="right") - 1
    grid[(grid < 0) | (segments[grid] != segments[:, None])] = -1
    last = grid[:, -10:]  # 0..150 ms inclusive
    target_ok = flags[:, targets, 0]
    present = np.pad(target_ok, ((0, 1), (0, 0)))[last]
    distinct = np.diff(last, axis=1, prepend=-1) > 0
    usable = target_ok & (present.sum(axis=1) >= 8) & ((present & distinct[..., None]).sum(axis=1) >= 3)
    return Sequence(times, segments, values, valid, flags.reshape(n, -1), grid, usable)


def fit_scaler(sequences):
    """Only original valid observations, never replicated bins or held-out trials."""
    count = np.zeros(CONTINUOUS)
    total = np.zeros(CONTINUOUS)
    squares = np.zeros(CONTINUOUS)
    for seq in sequences:
        x = np.where(seq.valid, seq.values, 0)
        count += seq.valid.sum(axis=0)
        total += x.sum(axis=0)
        squares += np.square(x).sum(axis=0)
    mean = total / np.maximum(count, 1)
    variance = squares / np.maximum(count, 1) - mean**2
    return mean, np.where(variance > 1e-8, np.sqrt(variance.clip(min=0)), 1)

"""Synthetic motion tests. No camera accuracy or contact labels are implied."""
import importlib.util
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import numpy as np

from pthoven_tap import ENGINE_REVISION, calibrate
from pthoven_tap.examples import analytic_hand
from pthoven_tap.tapnet.data import read_trial, split
from pthoven_tap.tapnet.features import encode, fit_scaler
from pthoven_tap.tapnet.scoring import events, match, metrics

STORE_FILE = Path(__file__).resolve().parents[2] / "experiment_web/server/rgb_store.py"
spec = importlib.util.spec_from_file_location("lab_store", STORE_FILE)
store = importlib.util.module_from_spec(spec)
spec.loader.exec_module(store)


def trial(session="s01", n=45):
    frames = []
    for i in range(n):
        lift = {f: max(0., 1 - abs(i - stop + 4) / 4) for f, stop in [("thumb", 18), ("ring", 32)]}
        pts = analytic_hand(lift)
        image = [[.5 + x * .12, .5 - y * .19] for x, y, _ in pts]
        frames.append(dict(frame_id=i, t_ms=i * 16, landmarks=image, world_landmarks=pts,
                           tracking={"reason": "ok", "selected_side": "Right"}))
    return dict(person_id="p01", session_id=session, setup_id="c01", hand_side="Right",
                frame_width=1600, frame_height=1000, scenario="synthetic", frames=frames)


def record(root, session="s01", offset=0):
    db = store.RgbStore(root)
    uid = db.start()["trial_id"]
    payload = trial(session)
    for row in payload["frames"]:
        # Vary timing across synthetic trials, even when IDs alone would differ.
        row["t_ms"] += row["frame_id"] * offset
    for i in range(len(payload["frames"])):
        if i != 12:
            db.save_frame(uid, i, b"\xff\xd8stub")
    db.finish(uid, payload)
    labels = []
    for name, stop in [("thumb", 18), ("ring", 32)]:
        for kind, a, b in [("non_tap", 0, stop-1), ("tap_attempt", stop, stop),
                           ("non_tap", stop+1, 38), ("unknown", 39, 40)]:
            labels.append(dict(finger=name, first_frame_id=a, last_frame_id=b, label=kind))
    db.save_labels(uid, dict(reviewer="r01", base_revision=0, intervals=labels))
    return root / uid / "trial.json"


class InputTests(unittest.TestCase):
    def test_prefix_independent_and_no_future_velocity(self):
        seq = encode(trial())
        prefix = encode(trial(n=21))
        scaler = fit_scaler([prefix])
        x = seq.windows(*scaler)
        self.assertEqual(x.shape, (45, 99, 31))
        np.testing.assert_array_equal(x[:21], prefix.windows(*scaler))
        self.assertTrue(np.isfinite(x).all())
        self.assertFalse(seq.valid[0, 43:68].any())
        self.assertFalse(seq.usable[:7].any())
        self.assertTrue(seq.usable[12:].all())

    def test_pose_axes_and_aspect(self):
        payload = trial(n=2)
        a = encode(payload)
        for row in payload["frames"]:
            row["world_landmarks"] = [[3*y+1, -3*x-2, 3*z] for x, y, z in row["world_landmarks"]]
            row["landmarks"] = [[x/2, y] for x, y in row["landmarks"]]
        payload["frame_width"] *= 2
        np.testing.assert_allclose(encode(payload).values, a.values, atol=1e-10)

    def test_dropped_track_gap_id_and_single_finger(self):
        payload = trial()
        frames = payload["frames"]
        frames[10]["landmarks"][4][0] = 1.25
        frames[15]["tracking"]["reason"] = "no_hand_detected"
        for row in frames[25:]:
            row["track_id"] = 2
        for row in frames[35:]:
            row["t_ms"] += 80
        seq = encode(payload)
        self.assertEqual(seq.usable[10].tolist(), [False, True])
        for i in (16, 25, 35):
            self.assertFalse(seq.usable[i].any())
            self.assertFalse(seq.valid[i, 43:68].any())
            self.assertTrue((seq.grid[i, :-1] == -1).all())

    def test_irregular_clock(self):
        p = trial()
        for i, row in enumerate(p["frames"]):
            row["t_ms"] = 37 * i
        seq = encode(p)
        self.assertTrue(seq.usable[-1].all())
        self.assertLess(seq.windows(*fit_scaler([seq]))[-1, 97].sum(), 20)
        p["frames"][1]["t_ms"] = 0
        with self.assertRaises(ValueError):
            encode(p)

    def test_store_contract_and_mask(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = record(Path(tmp))
            t = read_trial(path, "r01")
            self.assertTrue(t.mask[18].all())
            self.assertEqual(t.labels[18].tolist(), [1, 0])
            self.assertFalse(t.mask[[12, 39, 44]].any())
            self.assertEqual(t.mask[17].tolist(), [False, True])
            self.assertFalse(read_trial(path).mask.any())
            label_path = path.parent / "labels/r01.json"
            label = json.loads(label_path.read_text())
            label["intervals"][0]["last_t_ms"] += 1
            label_path.write_text(json.dumps(label))
            with self.assertRaisesRegex(ValueError, "timestamp"):
                read_trial(path, "r01")

    def test_splits(self):
        with tempfile.TemporaryDirectory() as tmp:
            ts = [read_trial(record(Path(tmp), s, i), "r01") for i, s in enumerate(("a", "b", "b", "c"))]
            groups = split(ts, "session_id", ["b"], ["c"])
            self.assertEqual([len(groups[k]) for k in ("train", "validation", "test")], [1, 2, 1])
            with self.assertRaises(ValueError):
                split(ts, "session_id", ["c"], ["c"])
            with self.assertRaises(ValueError):
                split(ts, "person_id", ["p01"])

    def test_duplicate_capture_rejected_even_if_renamed(self):
        with tempfile.TemporaryDirectory() as tmp:
            ts = [read_trial(record(Path(tmp), s), "r01") for s in ("a", "b")]
            with self.assertRaisesRegex(ValueError, "duplicate observations"):
                split(ts, "session_id", ["b"])

    def test_scaler_counts_observations_and_sparse_channels(self):
        seq = encode(trial())
        seq.valid[:, 0] = False
        seq.valid[2:4, 0] = True
        seq.values[2:4, 0] = (3, 7)
        mean, scale = fit_scaler([seq])
        self.assertEqual((mean[0], scale[0]), (5, 2))
        self.assertEqual(seq.windows(mean, scale)[-1, 0, -1], 0)

    def test_rearm_reacquire_and_simultaneous(self):
        seq = encode(trial())
        scores = np.zeros((45, 2))
        scores[14:19] = .9
        scores[20:24] = .9
        seq.usable[25] = False
        scores[26:30] = .9
        scores[31] = .95
        out = events(seq, scores)
        self.assertEqual([e["candidate_frame_id"] for e in out], [14, 14, 31, 31])
        self.assertTrue(all(not e["contact_verified"] for e in out))

    def test_event_matching_and_review_boundaries(self):
        self.assertEqual(len(match([90, 130], [(0, 0), (100, 100)])), 2)
        self.assertEqual(match([100, 120], [(120, 121)]), {1: 0})
        with tempfile.TemporaryDirectory() as tmp:
            t = read_trial(record(Path(tmp)), "r01")
            hits = [dict(finger="thumb", candidate_frame_id=i, t_ms=i*16) for i in (17, 18, 41)]
            stats = metrics([(t, hits)])
            self.assertEqual([stats["thumb"][k] for k in ("tp", "fp", "duplicates", "ignored")], [1, 1, 1, 1])
            self.assertEqual(stats["ring"]["fn"], 1)


class RuleTests(unittest.TestCase):
    """Rule engine scored through the same labels, split and metrics as TapNet."""

    def taps(self, session, calibrated, offset=0., stops=None):
        """Thumb and ring lift 2x each; label the frame where the fingertip is back down."""
        stops, n = stops or {"thumb": (60, 120), "ring": (90, 150)}, 190
        payload = trial(session, n)
        for i, row in enumerate(payload["frames"]):
            lift = {f: max(0., 1 - abs(i - stop + 10) / 10) for f, ends in stops.items()
                    for stop in ends if abs(i - stop + 10) < 10}
            points = analytic_hand(lift)
            row.update(t_ms=i * (16 + offset), world_landmarks=points,
                       landmarks=[[.5 + x * .12, .5 - y * .19] for x, y, _ in points])
        payload["calibration"] = {f: calibrate([analytic_hand()] * 20, [analytic_hand({f: 1})] * 20, f)
                                  for f in calibrated}
        payload["detector_mode"] = "fixed"
        labels = []
        for f, ends in stops.items():
            start = 0
            for stop in ends:
                labels += [dict(finger=f, label="non_tap", first_frame_id=start, last_frame_id=stop - 1),
                           dict(finger=f, label="tap_attempt", first_frame_id=stop, last_frame_id=stop)]
                start = stop + 1
            labels.append(dict(finger=f, label="non_tap", first_frame_id=start, last_frame_id=n - 1))
        db = store.RgbStore(self.root)
        uid = db.start()["trial_id"]
        for i in range(n):
            db.save_frame(uid, i, b"\xff\xd8stub")
        db.finish(uid, payload)
        db.save_labels(uid, dict(reviewer="r01", base_revision=0, intervals=labels))

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / "rgb"

    def run_rule(self, *extra):
        from pthoven_tap.tapnet.__main__ import main
        args = ["tapnet", "rule", self.root, "--reviewer", "r01", "--validation", "b", *extra]
        with patch("sys.argv", list(map(str, args))), redirect_stdout(io.StringIO()) as buf:
            main()
        return json.loads(buf.getvalue())

    def test_detects_labelled_taps_and_counts_missing_calibration(self):
        self.taps("a", ("thumb", "ring"))
        self.taps("b", ("thumb", "ring"), .1)
        self.taps("c", ("thumb",), .2)
        out = self.root.parent / "rule"
        report = self.run_rule("--test", "c", "--out", out)
        self.assertEqual(json.loads((out / "report.json").read_text()), report)
        self.assertEqual((report["engine_revision"], report["mode"]), (ENGINE_REVISION, "local_baseline"))
        for name in ("thumb", "ring"):
            found = report["validation"]["overall"][name]
            self.assertEqual((found["tp"], found["fp"], found["fn"]), (2, 0, 0), found)
            self.assertGreater(report["validation"]["decision_latency_median_ms"][name], 0)
        # No ring template: the misses stay in overall and are separated from calibrated trials.
        test = report["test"]
        self.assertEqual((test["overall"]["ring"]["fn"], test["overall"]["ring"]["coverage"]), (2, 0))
        self.assertIsNone(test["calibrated_only"]["ring"])
        self.assertEqual(test["calibrated_trials"]["ring"], {"calibrated": 0, "total": 1})
        self.assertEqual(test["calibrated_only"]["thumb"], test["overall"]["thumb"])

    def test_index_labels_are_scored_but_not_used_for_training(self):
        # Existing captures are index/middle. Rule scoring must read those labels too.
        index = {"index": (60, 120)}
        self.taps("a", ("index",), stops=index)
        self.taps("b", ("index",), .1, stops=index)
        report = self.run_rule("--out", self.root.parent / "rule")
        found = report["validation"]["overall"]["index"]
        self.assertEqual((found["tp"], found["fp"], found["fn"]), (2, 0, 0), found)
        # Unlabelled fingers stay unreviewed, not negative.
        self.assertEqual(report["validation"]["overall"]["thumb"]["reviewed_frames"], 0)
        path = next(self.root.glob("*/trial.json"))
        model_view = read_trial(path, "r01")
        self.assertEqual(model_view.fingers, ("thumb", "ring"))
        self.assertFalse(model_view.mask.any())


@unittest.skipUnless(importlib.util.find_spec("torch"), "optional PyTorch training environment")
class ModelTests(unittest.TestCase):
    def test_architecture_causality_and_gradient(self):
        import torch
        from pthoven_tap.tapnet.model import TapNet, loss
        model = TapNet()
        self.assertEqual(sum(p.numel() for p in model.parameters()), 15682)
        x = torch.randn(3, 99, 31)
        with torch.no_grad():
            torch.testing.assert_close(model(x[:, :, :14]), model.layers(x)[:, :, 13])
        logits = model(x)
        logits.retain_grad()
        loss(logits, torch.ones(3, 2), torch.tensor([[1., 0.]]*3)).backward()
        self.assertEqual(logits.grad[:, 1].abs().sum().item(), 0.)
        self.assertGreater(logits.grad[:, 0].abs().sum().item(), 0.)

    def test_cli_training_and_replay(self):
        from pthoven_tap.tapnet.__main__ import main
        from pthoven_tap.tapnet.training import restore, predict

        def call(*args):
            with patch("sys.argv", ["tapnet", *map(str, args)]), redirect_stdout(io.StringIO()) as buf:
                main()
                return json.loads(buf.getvalue())

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = [record(root, s, i) for i, s in enumerate(("a", "b", "c"))]
            self.assertEqual(call("audit", root, "--reviewer", "r01")["count"], 3)
            t = read_trial(paths[2])
            for kind in ("cnn", "linear"):
                out = root / kind
                report = call("train", root, "--reviewer", "r01", "--validation", "b", "--test", "c",
                              "--out", out, "--epochs", 3, "--model", kind)
                self.assertIn("test", report)
                self.assertEqual(json.loads((out / "report.json").read_text()), report)
                ckpt = out / "model.pt"
                replay = call("replay", ckpt, paths[2])
                model, scaler, policy = restore(ckpt)
                scores, candidates = predict(model, scaler, t, policy)
                self.assertEqual(candidates, replay["candidates"])
                self.assertIsNone(replay["frames"][0]["thumb"])
                self.assertAlmostEqual(replay["frames"][-1]["ring"], float(scores[-1, 1]))
                self.assertEqual(len(replay["frames"]), 45)

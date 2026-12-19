"""python -m pthoven_tap.tapnet {audit,train,rule,replay}"""
import argparse
import json
from pathlib import Path

from . import FINGERS, LABEL_FINGERS, VERSION
from .data import read_trial, split, summary


def dumps(value):
    return json.dumps(value, indent=2, allow_nan=False, ensure_ascii=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    audit = commands.add_parser("audit", help="check local RGBStore trials, no torch needed")
    train = commands.add_parser("train", help="fit a CNN or linear model on reviewed trials")
    rule = commands.add_parser("rule", help="score the current rule engine on the same split, no torch needed")
    for p in (audit, train, rule):
        p.add_argument("root", type=Path)
        p.add_argument("--reviewer", required=True)
        p.add_argument("--include", nargs="+", help="only these trial IDs, otherwise all")
    for p in (train, rule):
        p.add_argument("--by", choices=["session_id", "person_id"], default="session_id")
        p.add_argument("--validation", nargs="+", required=True)
        p.add_argument("--test", nargs="+", default=[])
        p.add_argument("--out", type=Path, required=True, help="new output directory")
    rule.add_argument("--mode", choices=["local_baseline", "fixed"], default="local_baseline")
    train.add_argument("--model", choices=["cnn", "linear"], default="cnn")
    train.add_argument("--epochs", type=int, default=20)
    train.add_argument("--seed", type=int, default=42)
    train.add_argument("--high", type=float, nargs=2, default=[.7, .7], metavar=("THUMB", "RING"))
    train.add_argument("--low", type=float, nargs=2, default=[.3, .3], metavar=("THUMB", "RING"))
    train.add_argument("--cooldown", type=float, default=100., help="milliseconds")
    replay = commands.add_parser("replay", help="score one trial without labels or calibration")
    replay.add_argument("checkpoint", type=Path)
    replay.add_argument("trial", type=Path)
    args = parser.parse_args()
    try:
        if args.command != "replay":
            if not args.root.is_dir():
                raise ValueError(f"RGB root not found: {args.root}")
            paths = sorted(args.root.glob("*/trial.json"))
            if args.include:
                wanted = set(args.include)
                paths = [path for path in paths if path.parent.name in wanted]
                if len(paths) != len(wanted):
                    raise ValueError("unknown trial ID in --include")
            trials, issues = [], []
            for path in paths:
                try:
                    # TapNet trains on its own two fingers; audit and rule see all five.
                    fingers = FINGERS if args.command == "train" else LABEL_FINGERS
                    trials.append(read_trial(path, args.reviewer, fingers))
                except (ValueError, TypeError, KeyError, OSError) as exc:
                    issues.append(f"{path}: {exc}")
            if args.command == "audit":
                print(dumps({"count": len(paths), "issues": issues, "trials": list(map(summary, trials))}))
                return
            if issues or not trials:
                raise ValueError("need reviewed right-hand trials. Run audit first. " + " ".join(issues))
            groups = split(trials, args.by, args.validation, args.test)
            if args.out.exists():
                raise ValueError("use a new output directory")
        if args.command == "rule":
            from .rule import rule_report
            raws = {path.parent.name: json.loads(path.read_bytes()) for path in paths}
            report = dumps(rule_report(groups, raws, mode=args.mode, by=args.by))
            args.out.mkdir(parents=True, exist_ok=False)
            (args.out / "report.json").write_text(report + "\n", encoding="utf-8")
            print(report)
            return
        import torch
        from .training import fit, predict, restore
        torch.set_num_threads(1)
        if args.command == "train":
            policy = dict(high=args.high, low=args.low, cooldown=args.cooldown)
            bundle = fit(groups, kind=args.model, epochs=args.epochs, seed=args.seed, policy=policy, by=args.by)
            report = dumps(bundle["report"])
            args.out.mkdir(parents=True, exist_ok=False)
            torch.save(bundle, args.out / "model.pt")
            (args.out / "report.json").write_text(report + "\n", encoding="utf-8")
            print(report)
        else:
            trial = read_trial(args.trial)
            model, scaler, policy = restore(args.checkpoint)
            scores, found = predict(model, scaler, trial, policy)
            frames = [{"frame_id": i, "t_ms": float(t), **{
                name: float(scores[i, f]) if trial.seq.usable[i, f] else None
                for f, name in enumerate(FINGERS)}} for i, t in enumerate(trial.seq.times)]
            print(dumps(dict(version=VERSION, trial_id=trial.meta["trial_id"],
                             contact_verified=False, frames=frames, candidates=found)))
    except (ValueError, OSError, KeyError, TypeError, ImportError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()

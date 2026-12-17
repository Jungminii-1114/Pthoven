"""Offline training, checkpoint provenance, and candidate-only replay."""
from copy import deepcopy
from pathlib import Path

import numpy as np
import torch

from . import FINGERS, VERSION
from .data import summary
from .features import fit_scaler
from .model import MODELS, loss
from .scoring import events, score


def samples(trials, scaler):
    chunks, labels, masks, scenarios = [], [], [], []
    for t in trials:
        take = t.mask.any(axis=1)
        chunks.append(t.seq.windows(*scaler)[take])
        labels.append(t.labels[take])
        masks.append(t.mask[take])
        scenarios.extend([t.meta["scenario"]] * int(take.sum()))
    x = np.concatenate(chunks)
    y = np.concatenate(labels).astype(np.float32)
    mask = np.concatenate(masks)
    weights = np.zeros_like(y)
    scenarios = np.asarray(scenarios, dtype=str)
    for f, name in enumerate(FINGERS):
        for label in (0, 1):
            use = mask[:, f] & (y[:, f] == label)
            unique = np.unique(scenarios[use])
            if not len(unique):
                raise ValueError(f"{name}: need usable reviewed class {label} in this split")
            # Equal mass per finger, then class, then scenario in that class.
            for scenario in unique:
                group = use & (scenarios == scenario)
                weights[group, f] = len(x) / (4 * len(unique) * group.sum())
    return tuple(torch.from_numpy(a) for a in (x, y, weights))


@torch.inference_mode()
def predict(model, scaler, trial, policy):
    x = torch.from_numpy(trial.seq.windows(*scaler))
    scores = torch.cat([model(chunk).sigmoid() for chunk in x.split(256)]).numpy()
    return scores, events(trial.seq, scores, **policy)


def evaluate(model, scaler, trials, policy):
    return score([(t, predict(model, scaler, t, policy)[1]) for t in trials])


def fit(groups, *, kind, epochs, seed, policy, by):
    if epochs < 1:
        raise ValueError("epochs must be positive")
    torch.manual_seed(seed)
    scaler = fit_scaler(t.seq for t in groups["train"])
    x, y, w = samples(groups["train"], scaler)
    vx, vy, vw = samples(groups["validation"], scaler)
    model = MODELS[kind]()
    optimizer = torch.optim.AdamW(model.parameters(), lr=.001, weight_decay=.0001)
    history = []
    best = float("inf")
    for epoch in range(1, epochs + 1):
        model.train()
        for indices in torch.randperm(len(x)).split(128):
            optimizer.zero_grad(set_to_none=True)
            # Preserve the full-dataset class balance across unequal minibatches.
            batch_loss = loss(model(x[indices]), y[indices], w[indices])
            batch_loss = batch_loss * (w[indices].sum() / len(indices))
            batch_loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1., error_if_nonfinite=True)
            optimizer.step()
        model.eval()
        with torch.no_grad():
            logits = torch.cat([model(chunk) for chunk in vx.split(256)])
            val_loss = loss(logits, vy, vw).item()
        if not np.isfinite(val_loss):
            raise ValueError("non-finite validation loss")
        history.append(val_loss)
        if val_loss < best:
            best, chosen, state = val_loss, epoch, deepcopy(model.state_dict())
    model.load_state_dict(state)
    report = dict(version=VERSION, kind=kind, seed=seed, policy=policy, split_by=by,
                  torch=str(torch.__version__), numpy=np.__version__, best_epoch=chosen,
                  validation_loss=history, parameters=sum(p.numel() for p in model.parameters()),
                  splits={key: [summary(t) for t in ts] for key, ts in groups.items()})
    for key in ("validation", "test"):
        if groups[key]:
            report[key] = evaluate(model, scaler, groups[key], policy)
    return {"version": VERSION, "kind": kind, "model": state, "policy": policy,
            "scaler": [a.tolist() for a in scaler], "report": report}


def restore(path: Path):
    bundle = torch.load(path, map_location="cpu", weights_only=True)
    if bundle["version"] != VERSION:
        raise ValueError("unsupported checkpoint")
    model = MODELS[bundle["kind"]]()
    model.load_state_dict(bundle["model"])
    return model.eval(), tuple(np.asarray(x) for x in bundle["scaler"]), bundle["policy"]

"""v8 step 2: train the value model and compare it with v7's heuristic (docs/strategy/v8.md).

Runs on Railway (scikit-learn is in the run image, never in the submission):
  python tools/fetch_runs.py get <run id> logs && \
  python tools/train_value_model.py runs/<run id>/logs/value_data/v8_train.npz

Split: by episode / match id (a stable hash, --val-frac held out), never by turn, so states of
one match never sit on both sides. On the held-out set it reports AUC, log loss and Brier
score for:
  h7     v7's 6-term evaluate() score (log loss and Brier after a 1-feature logistic fit on train)
  logreg logistic regression on the features
  gbdt   HistGradientBoosting (the tree ceiling the MLP is measured against)
  mlp    the MLP that ships (--hidden, default 64,32), pure-numpy exportable
by game phase (turns 1-6, 7-14, 15+) and source (Kaggle, bucket). The MLP's weights go to
reports/artifacts/value_weights.npz with a check that agent/value_model.py's numpy forward
pass gives the same probabilities as scikit-learn; the report to
reports/artifacts/value_model_report.md. Both get private links after upload, so a Claude
session can download the weights and commit them to agent/.
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "agent"))
import value_features as vf
import value_model

OUT = ROOT / "reports" / "artifacts"
PHASES = [("turns 1-6", 1, 6), ("turns 7-14", 7, 14), ("turns 15+", 15, 999)]


def val_mask(ep: np.ndarray, frac: float) -> np.ndarray:
    """Stable per-episode split (Knuth multiplicative hash of the id)."""
    h = (ep.astype(np.uint64) * np.uint64(2654435761)) % np.uint64(2**32)
    return (h.astype(np.float64) / 2**32) < frac


def metrics(y: np.ndarray, p: np.ndarray, score: np.ndarray | None = None) -> dict:
    from sklearn.metrics import brier_score_loss, log_loss, roc_auc_score
    if len(np.unique(y)) < 2:
        return {"n": len(y)}
    pc = np.clip(p, 1e-6, 1 - 1e-6)
    return {"n": len(y), "auc": round(float(roc_auc_score(y, p if score is None else score)), 4),
            "logloss": round(float(log_loss(y, pc)), 4), "brier": round(float(brier_score_loss(y, pc)), 4)}


def export_mlp(mlp, mean: np.ndarray, std: np.ndarray, path: Path) -> dict:
    arrays = {"mean": mean.astype(np.float32), "std": std.astype(np.float32), "names": np.array(vf.NAMES)}
    for i, (W, b) in enumerate(zip(mlp.coefs_, mlp.intercepts_, strict=True)):
        arrays[f"W{i}"] = W.astype(np.float32)
        arrays[f"b{i}"] = b.astype(np.float32)
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(path, **arrays)
    return arrays


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("data", nargs="+", help="npz files from tools/extract_value_features.py")
    ap.add_argument("--val-frac", type=float, default=0.15)
    ap.add_argument("--hidden", default="64,32")
    ap.add_argument("--alpha", type=float, default=1e-4, help="MLP L2 penalty")
    ap.add_argument("--bucket-weight", type=float, default=1.0, help="sample weight for local (bucket) states")
    ap.add_argument("--seed", type=int, default=8)
    args = ap.parse_args()

    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.neural_network import MLPClassifier

    parts = [np.load(p) for p in args.data]
    for d in parts:
        if [str(n) for n in d["names"]] != vf.NAMES:
            sys.exit("training data was extracted with other features than value_features.NAMES")
    X = np.concatenate([d["X"] for d in parts]).astype(np.float64)
    cols = {c: np.concatenate([d[c] for d in parts]) for c in ("y", "h7", "turn", "ep", "src")}
    y, h7, turn, ep, src = (cols[c] for c in ("y", "h7", "turn", "ep", "src"))
    va = val_mask(ep, args.val_frac)
    tr = ~va
    print(f"{len(y)} samples ({int((src == 0).sum())} Kaggle, {int((src == 1).sum())} bucket), "
          f"{len(np.unique(ep))} episodes; train {int(tr.sum())}, held out {int(va.sum())} "
          f"({len(np.unique(ep[va]))} episodes); win rate {y.mean():.3f}", flush=True)
    w = np.where(src == 1, args.bucket_weight, 1.0)

    mean, std = X[tr].mean(0), X[tr].std(0)
    std[std < 1e-6] = 1.0
    Z = (X - mean) / std

    preds = {}
    cal = LogisticRegression().fit(h7[tr].reshape(-1, 1) / 1000, y[tr], sample_weight=w[tr])
    preds["h7"] = (cal.predict_proba(h7.reshape(-1, 1) / 1000)[:, 1], h7)
    lr = LogisticRegression(max_iter=2000).fit(Z[tr], y[tr], sample_weight=w[tr])
    preds["logreg"] = (lr.predict_proba(Z)[:, 1], None)
    gb = HistGradientBoostingClassifier(max_iter=400, learning_rate=0.05, early_stopping=True,
                                        random_state=args.seed).fit(X[tr], y[tr], sample_weight=w[tr])
    preds["gbdt"] = (gb.predict_proba(X)[:, 1], None)
    hidden = tuple(int(h) for h in args.hidden.split(","))
    mlp = MLPClassifier(hidden_layer_sizes=hidden, alpha=args.alpha, early_stopping=True, max_iter=300,
                        n_iter_no_change=15, random_state=args.seed)
    if args.bucket_weight != 1.0:  # MLPClassifier takes no sample weights: repeat-sample instead
        rng = np.random.default_rng(args.seed)
        idx = np.flatnonzero(tr)
        p_ = w[idx] / w[idx].sum()
        idx = rng.choice(idx, size=len(idx), p=p_)
        mlp.fit(Z[idx], y[idx])
    else:
        mlp.fit(Z[tr], y[tr])
    preds["mlp"] = (mlp.predict_proba(Z)[:, 1], None)
    print(f"MLP {hidden}: {mlp.n_iter_} epochs, best validation score {mlp.best_validation_score_:.4f}", flush=True)

    weights = OUT / "value_weights.npz"
    export_mlp(mlp, mean, std, weights)
    model = value_model.ValueModel.load(weights)
    diff = float(np.abs(model.predict(X[va][:5000]) - preds["mlp"][0][va][:5000]).max())
    print(f"numpy forward pass vs scikit-learn, max |dp| on 5,000 held-out states: {diff:.2e}", flush=True)

    report = {"samples": len(y), "train": int(tr.sum()), "held_out": int(va.sum()), "hidden": hidden,
              "alpha": args.alpha, "bucket_weight": args.bucket_weight, "numpy_vs_sklearn": diff,
              "weights_bytes": weights.stat().st_size, "data": args.data, "overall": {}, "phase": {}, "source": {}}
    for name, (p, score) in preds.items():
        report["overall"][name] = metrics(y[va], p[va], None if score is None else score[va])
        for label, lo, hi in PHASES:
            m = va & (turn >= lo) & (turn <= hi)
            report["phase"].setdefault(label, {})[name] = metrics(y[m], p[m], None if score is None else score[m])
        for label, code in (("kaggle", 0), ("bucket", 1)):
            m = va & (src == code)
            report["source"].setdefault(label, {})[name] = metrics(y[m], p[m], None if score is None else score[m])

    lines = ["# v8 value model: held-out results", "",
             (f"{report['samples']} states; train {report['train']}, held out {report['held_out']} "
              f"(split by episode). MLP {hidden}, alpha {args.alpha}, bucket weight {args.bucket_weight}. "
              f"Weights {report['weights_bytes']} bytes; numpy vs scikit-learn max |dp| {diff:.1e}."), "",
             "| Model | AUC | Log loss | Brier |", "|---|---|---|---|"]
    lines += [f"| {k} | {v.get('auc')} | {v.get('logloss')} | {v.get('brier')} |" for k, v in report["overall"].items()]
    for group in ("phase", "source"):
        lines += ["", f"By {group} (AUC):", "", "| | " + " | ".join(preds) + " | n |",
                  "|---|" + "---|" * (len(preds) + 1)]
        for label, row in report[group].items():
            n = next(iter(row.values())).get("n")
            lines.append(f"| {label} | " + " | ".join(str(row[k].get("auc")) for k in preds) + f" | {n} |")
    text = "\n".join(lines) + "\n"
    (OUT / "value_model_report.md").write_text(text)
    (OUT / "value_model_report.json").write_text(json.dumps(report, indent=1))
    print(text, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())

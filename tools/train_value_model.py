"""v8 step 2: train the value model and compare it with v7's heuristic (docs/strategy/v8.md).

Runs on Railway (scikit-learn is in the run image, never in the submission):
  python tools/fetch_runs.py get <run id> logs && \\
  python tools/train_value_model.py runs/<run id>/logs/value_data/v8_train.npz [--ablation]

Split: by episode / match id (a stable hash, --val-frac held out), never by turn, so states of
one match never sit on both sides. On the held-out set it reports AUC, log loss and Brier
score for:
  h7     v7's 6-term evaluate() score (log loss and Brier after a 1-feature logistic fit on train)
  logreg logistic regression on the features
  gbdt   HistGradientBoosting (the tree ceiling the MLP is measured against)
  mlp    the MLP that ships (--hidden, default 64,32), pure-numpy exportable
by game phase (turns 1-6, 7-14, 15+) and source (Kaggle, bucket).

Features: without boards, the base set stored in the npz. With <name>_boards.jsonl.gz next to
each npz (extract_value_features.py writes it), features are computed from the compact boards
(needs agent/card_table.json), and --ablation runs the owner's one-pass ladder (2026-12-15):
base, then +g1, +g2, each kept only if the MLP's held-out AUC rises by at least --min-gain;
then the card-identity slot: g3 (Pokémon counts), g4 (deck archetypes) and g3+g4 are tried on
top and the best one kept if it clears --min-gain. --groups picks a set directly. The g3
vocabulary (the --vocab most common Pokémon in play) comes from the training split only; g4's
archetypes are clusters of the real 60-card decks in the training split's replays
(deck_archetypes: as many as are actually played, up to --archetypes; decks leading clusters by frequency, signatures = each cluster's core cards
that few clusters share), or of agent/deck_prior.json if the boards carry no decks. The decks
only define the archetypes: features read the cards a player has shown, never the hidden deck.

Writes reports/artifacts/value_weights.npz (MLP weights, feature names, groups, vocab; checked:
agent/value_model.py's numpy forward pass gives the same probabilities as scikit-learn, and with
boards also end to end from a raw board) and value_model_report.md / .json. Both get private
links after upload, so a Claude session can download the weights and commit them to agent/.
"""

import argparse
import collections
import gzip
import json
import sys
import time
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


def boards_path(npz: Path) -> Path:
    return npz.with_name(npz.stem + "_boards.jsonl.gz")


def load_boards(paths: list[Path]) -> list[dict] | None:
    files = [boards_path(p) for p in paths]
    if not all(f.exists() for f in files):
        return None
    out = []
    for f in files:
        with gzip.open(f, "rt") as fh:
            out += [json.loads(ln) for ln in fh if ln.strip()]
    return out


def board_me(b: dict) -> int:
    return int(b["current"]["yourIndex"])


def make_vocab(boards: list[dict], mask: np.ndarray, n: int) -> list[int]:
    """The n Pokémon ids seen in play most often in the masked (training) boards."""
    c: collections.Counter = collections.Counter()
    for b, use in zip(boards, mask, strict=True):
        if use:
            for pl in b["current"]["players"]:
                c.update(m["id"] for m in (pl.get("active") or []) + (pl.get("bench") or [])
                         if m and m.get("id") is not None)
    return sorted(int(cid) for cid, _ in c.most_common(n))


def deck_archetypes(decks: list[list[int]], k: int = 48, threshold: float = 0.4, core: float = 0.5,
                    max_share: int = 2, min_decks: int = 10, min_frac: float = 0.003,
                    report: dict | None = None) -> list[tuple[int, ...]]:
    """Archetype signatures from real decks. Distinct decks, most played first, each join the
    first cluster leader they overlap (Jaccard of card sets) by `threshold`, else lead a new one
    (no single-linkage chaining). Every cluster played enough (at least `min_decks` decks and
    `min_frac` of all decks; at most k, a safety cap, not a target) keeps
    their core cards (in at least `core` of their decks), minus cards in more than `max_share`
    of those clusters' cores."""
    counts = collections.Counter(tuple(sorted(d)) for d in decks if d)
    leaders: list[dict] = []
    for deck, n in counts.most_common():
        s = set(deck)
        for lead in leaders:
            if len(lead["set"] & s) / len(lead["set"] | s) >= threshold:
                lead["members"].append((s, n))
                lead["n"] += n
                break
        else:
            leaders.append({"set": s, "members": [(s, n)], "n": n})
    min_decks = max(min_decks, int(min_frac * sum(counts.values())))
    ranked = sorted(leaders, key=lambda x: -x["n"])
    top = [lead for lead in ranked if lead["n"] >= min_decks][:k]
    if report is not None:
        total = sum(counts.values())
        report.update(clusters=len(ranked), kept=len(top), min_decks=min_decks,
                      coverage=round(sum(lead["n"] for lead in top) / total, 3) if total else 0.0,
                      sizes=[lead["n"] for lead in ranked[:60]])
    cores = []
    for lead in top:
        frac: collections.Counter = collections.Counter()
        for s, n in lead["members"]:
            frac.update({c: n for c in s})
        cores.append({c for c, w in frac.items() if w >= core * lead["n"]})
    share = collections.Counter(c for cr in cores for c in cr)
    sigs = [tuple(sorted(c for c in cr if share[c] <= max_share)) for cr in cores]
    return [sig for sig in sigs if sig]


def board_decks(boards: list[dict], mask: np.ndarray, ep: np.ndarray, game: np.ndarray) -> list[list[int]]:
    """Each masked game's two decks once (not once per sampled turn)."""
    out, seen = [], set()
    for b, use, e, g in zip(boards, mask, ep, game, strict=True):
        if use and b.get("decks") and (int(e), int(g)) not in seen:
            seen.add((int(e), int(g)))
            out += [list(d) for d in b["decks"]]
    return out


def decks_match_board(boards: list[dict], n: int = 2000) -> float:
    """Share of boards whose shown cards all sit in the player's logged deck (checks decks[p] is
    player p's deck)."""
    got = [b for b in boards if b.get("decks")][:n]
    ok = sum(all(c in set(b["decks"][0]) for c in vf.visible_ids(b["current"]["players"][board_me(b)])
                 if c is not None) for b in got)
    return ok / len(got) if got else float("nan")


def prior_archetypes() -> list[tuple[int, ...]]:
    decks = json.loads((ROOT / "agent" / "deck_prior.json").read_text())["decks"]
    return vf.archetypes([d["ids"] for d in decks])


def featurize(boards: list[dict], vocab: list[int], arch) -> np.ndarray:
    t0 = time.perf_counter()
    sets = [frozenset(a) for a in arch]
    X = np.array([vf.extract(b, board_me(b), vf.GROUPS, vocab, sets) for b in boards], dtype=np.float64)
    print(f"Computed {X.shape[1]} features for {len(boards)} boards in {time.perf_counter() - t0:.0f} s", flush=True)
    return X


def standardize(X: np.ndarray, tr: np.ndarray):
    mean, std = X[tr].mean(0), X[tr].std(0)
    std[std < 1e-6] = 1.0
    return (X - mean) / std, mean, std


def fit_mlp(Z, y, tr, w, args):
    from sklearn.neural_network import MLPClassifier
    hidden = tuple(int(h) for h in args.hidden.split(","))
    mlp = MLPClassifier(hidden_layer_sizes=hidden, alpha=args.alpha, early_stopping=True, max_iter=300,
                        n_iter_no_change=15, random_state=args.seed)
    idx = np.flatnonzero(tr)
    if args.bucket_weight != 1.0:  # MLPClassifier takes no sample weights: resample instead
        rng = np.random.default_rng(args.seed)
        idx = rng.choice(idx, size=len(idx), p=w[idx] / w[idx].sum())
    return mlp.fit(Z[idx], y[idx])


def export_mlp(mlp, mean, std, groups, vocab, arch, path: Path) -> None:
    arrays = {"mean": mean.astype(np.float32), "std": std.astype(np.float32),
              "names": np.array(vf.names(groups, vocab, arch)),
              "groups": np.array(list(groups), dtype=str), "vocab": np.array(list(vocab), dtype=np.int64),
              "arch": value_model.pack_arch(arch)}
    for i, (W, b) in enumerate(zip(mlp.coefs_, mlp.intercepts_, strict=True)):
        arrays[f"W{i}"] = W.astype(np.float32)
        arrays[f"b{i}"] = b.astype(np.float32)
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(path, **arrays)


def anchor_masks(spec: str, boards: list[dict] | None) -> dict[str, np.ndarray]:
    """'metagross=639,641;excadrill=1387,1406' -> one mask per name over the rows: the player's
    logged deck (boards' decks[0]) holds every id."""
    if boards is None:
        sys.exit("--report-anchors needs <name>_boards.jsonl.gz next to each npz")
    out = {}
    for part in spec.split(";"):
        name, _, ids = part.partition("=")
        want = {int(a) for a in ids.split(",") if a.strip()}
        out[name.strip()] = np.array([want <= set((b.get("decks") or [[]])[0]) for b in boards], dtype=bool)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("data", nargs="+", help="npz files from tools/extract_value_features.py")
    ap.add_argument("--val-frac", type=float, default=0.15)
    ap.add_argument("--hidden", default="64,32")
    ap.add_argument("--alpha", type=float, default=1e-4, help="MLP L2 penalty")
    ap.add_argument("--bucket-weight", type=float, default=1.0, help="sample weight for local (bucket) states")
    ap.add_argument("--ablation", action="store_true", help="base, +g1, +g2, +g3: keep a group if AUC rises")
    ap.add_argument("--groups", default="", help="comma-separated groups to train on directly (needs boards)")
    ap.add_argument("--min-gain", type=float, default=0.002, help="held-out AUC a group must add to stay")
    ap.add_argument("--vocab", type=int, default=64, help="g3: number of Pokémon ids")
    ap.add_argument("--archetypes", type=int, default=48,
                    help="g4: cap on archetypes; every cluster played by >= 0.3%% of decks (and 10) is kept up to it")
    ap.add_argument("--report-anchors", default="",
                    help="also report held-out metrics per deck: 'name=id,id;name=id' (states whose player's "
                         "deck holds every id), e.g. 'metagross=639,641;excadrill=1387,1406' (needs boards)")
    ap.add_argument("--baseline", default="", help="weights file to score on the same held-out states (e.g. agent/value_weights.npz)")
    ap.add_argument("--seed", type=int, default=8)
    args = ap.parse_args()

    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.linear_model import LogisticRegression

    paths = [Path(p) for p in args.data]
    parts = [np.load(p) for p in paths]
    cols = {c: np.concatenate([d[c] for d in parts]) for c in ("y", "h7", "turn", "ep", "src", "game")}
    y, h7, turn, ep, src, game = (cols[c] for c in ("y", "h7", "turn", "ep", "src", "game"))
    va = val_mask(ep, args.val_frac)
    tr = ~va
    w = np.where(src == 1, args.bucket_weight, 1.0)
    print(f"{len(y)} samples ({int((src == 0).sum())} Kaggle, {int((src == 1).sum())} bucket), "
          f"{len(np.unique(ep))} episodes; train {int(tr.sum())}, held out {int(va.sum())} "
          f"({len(np.unique(ep[va]))} episodes); win rate {y.mean():.3f}", flush=True)

    arch_info: dict = {}
    want_boards = args.ablation or bool(args.groups)
    boards = load_boards(paths) if want_boards else None
    if want_boards and boards is None:
        sys.exit("--ablation / --groups need <name>_boards.jsonl.gz next to each npz")
    if boards is not None:
        if len(boards) != len(y):
            sys.exit(f"{len(boards)} boards for {len(y)} rows")
        real = board_decks(boards, tr, ep, game)
        if real:
            print(f"{len(real)} real decks in the training split; shown cards inside the player's own "
                  f"logged deck on {decks_match_board(boards):.1%} of boards", flush=True)
        vocab = make_vocab(boards, tr, args.vocab)
        arch = deck_archetypes(real, k=args.archetypes, report=arch_info) if real else prior_archetypes()
        if arch_info:
            print(f"Archetypes: {arch_info['clusters']} deck clusters in total; kept {arch_info['kept']} played by "
                  f">= {arch_info['min_decks']} decks, covering {arch_info['coverage']:.1%} of decks; "
                  f"largest cluster sizes {arch_info['sizes']}", flush=True)
        print(f"g3 vocabulary {len(vocab)} Pokémon; g4 {len(arch)} archetypes "
              f"(signature sizes {[len(a) for a in arch]})", flush=True)
        X_all = featurize(boards, vocab, arch)
        all_names = vf.names(vf.GROUPS, vocab, arch)
        if "X" in parts[0]:  # the stored base features must match what the boards give
            stored = np.concatenate([d["X"] for d in parts]).astype(np.float64)
            gap = float(np.abs(stored - X_all[:, :len(vf.NAMES)]).max())
            print(f"Base features from boards vs stored rows, max |dx|: {gap:.2e}", flush=True)
    else:
        for d in parts:
            if [str(n) for n in d["names"]] != vf.NAMES:
                sys.exit("training data was extracted with other base features than value_features.NAMES")
        vocab, arch, all_names = [], [], list(vf.NAMES)
        X_all = np.concatenate([d["X"] for d in parts]).astype(np.float64)
    col = {n: i for i, n in enumerate(all_names)}

    def used(groups):
        return (vocab if "g3" in groups else []), (arch if "g4" in groups else [])

    def subset(groups):
        return X_all[:, [col[n] for n in vf.names(groups, *used(groups))]]

    def mlp_auc(groups) -> float:
        Z, _, _ = standardize(subset(groups), tr)
        return metrics(y[va], fit_mlp(Z, y, tr, w, args).predict_proba(Z[va])[:, 1])["auc"]

    ladder = []
    if args.ablation:
        kept: tuple = ()
        best = mlp_auc(kept)
        ladder.append({"features": "base", "auc": best, "kept": True})
        print(f"ablation base: MLP AUC {best}", flush=True)
        for g in ("g1", "g2"):
            label = "+".join(("base", *kept, g))
            auc = mlp_auc((*kept, g))
            keep = auc >= best + args.min_gain
            ladder.append({"features": label, "auc": auc, "gain": round(auc - best, 4), "kept": keep})
            print(f"ablation {label}: MLP AUC {auc} ({auc - best:+.4f}) {'kept' if keep else 'dropped'}", flush=True)
            if keep:
                kept, best = (*kept, g), auc
        # card identity: Pokémon counts vs deck archetypes vs both, the best one if it clears the bar
        tries = [(opt, mlp_auc((*kept, *opt))) for opt in (("g3",), ("g4",), ("g3", "g4"))]
        win, win_auc = max(tries, key=lambda t: t[1])
        for opt, auc in tries:
            keep = opt == win and auc >= best + args.min_gain
            label = "+".join(("base", *kept, *opt))
            ladder.append({"features": label, "auc": auc, "gain": round(auc - best, 4), "kept": keep})
            print(f"ablation {label}: MLP AUC {auc} ({auc - best:+.4f}) {'kept' if keep else 'dropped'}", flush=True)
        if win_auc >= best + args.min_gain:
            kept = (*kept, *win)
        groups = kept
    else:
        groups = tuple(g for g in args.groups.split(",") if g)
        bad = [g for g in groups if g not in vf.GROUPS]
        if bad:
            sys.exit(f"unknown groups {bad}; known: {vf.GROUPS}")
    vocab_out, arch_out = used(groups)
    X = subset(groups)
    names = vf.names(groups, vocab_out, arch_out)
    Z, mean, std = standardize(X, tr)

    preds = {}
    cal = LogisticRegression().fit(h7[tr].reshape(-1, 1) / 1000, y[tr], sample_weight=w[tr])
    preds["h7"] = (cal.predict_proba(h7.reshape(-1, 1) / 1000)[:, 1], h7)
    lr = LogisticRegression(max_iter=2000).fit(Z[tr], y[tr], sample_weight=w[tr])
    preds["logreg"] = (lr.predict_proba(Z)[:, 1], None)
    gb = HistGradientBoostingClassifier(max_iter=400, learning_rate=0.05, early_stopping=True,
                                        random_state=args.seed).fit(X[tr], y[tr], sample_weight=w[tr])
    preds["gbdt"] = (gb.predict_proba(X)[:, 1], None)
    if args.baseline:  # an existing weights file on the same held-out states (needs boards)
        if boards is None:
            sys.exit("--baseline needs <name>_boards.jsonl.gz next to each npz")
        base = value_model.ValueModel.load(Path(args.baseline))
        pb = np.full(len(y), 0.5)
        for i in np.flatnonzero(va):
            pb[i] = base.value(boards[i], board_me(boards[i]))
        preds["baseline"] = (pb, None)
        print(f"Baseline {args.baseline} scored on {int(va.sum())} held-out states", flush=True)
    mlp = fit_mlp(Z, y, tr, w, args)
    preds["mlp"] = (mlp.predict_proba(Z)[:, 1], None)
    feat_label = "+".join(("base", *groups))
    print(f"MLP {args.hidden} on {feat_label} ({len(names)} features): {mlp.n_iter_} epochs", flush=True)

    weights = OUT / "value_weights.npz"
    export_mlp(mlp, mean, std, groups, vocab_out, arch_out, weights)
    model = value_model.ValueModel.load(weights)
    diff = float(np.abs(model.predict(X[va][:5000]) - preds["mlp"][0][va][:5000]).max())
    if boards is not None:  # end to end: the model's own extract on raw boards
        sample = np.flatnonzero(va)[:300]
        e2e = max((abs(model.value(boards[i], board_me(boards[i])) - preds["mlp"][0][i]) for i in sample), default=0.0)
        diff = max(diff, float(e2e))
    print(f"numpy forward pass vs scikit-learn, max |dp| on held-out states: {diff:.2e}", flush=True)

    deck_masks = anchor_masks(args.report_anchors, boards) if args.report_anchors else {}
    report = {"samples": len(y), "train": int(tr.sum()), "held_out": int(va.sum()), "hidden": args.hidden,
              "alpha": args.alpha, "bucket_weight": args.bucket_weight, "groups": list(groups),
              "features": len(names), "vocab": len(vocab_out), "archetypes": len(arch_out), "archetype_clusters": arch_info, "ablation": ladder, "numpy_vs_sklearn": diff,
              "weights_bytes": weights.stat().st_size, "data": args.data, "overall": {}, "phase": {}, "source": {}, "deck": {}}
    for name, (p, score) in preds.items():
        report["overall"][name] = metrics(y[va], p[va], None if score is None else score[va])
        for label, lo, hi in PHASES:
            m = va & (turn >= lo) & (turn <= hi)
            report["phase"].setdefault(label, {})[name] = metrics(y[m], p[m], None if score is None else score[m])
        for label, code in (("kaggle", 0), ("bucket", 1)):
            m = va & (src == code)
            report["source"].setdefault(label, {})[name] = metrics(y[m], p[m], None if score is None else score[m])
        for label, m in deck_masks.items():
            report["deck"].setdefault(label, {})[name] = metrics(y[va & m], p[va & m], None if score is None else score[va & m])

    lines = ["# v8 value model: held-out results", "",
             (f"{report['samples']} states; train {report['train']}, held out {report['held_out']} "
              f"(split by episode). Features: {feat_label} ({len(names)}). MLP {args.hidden}, alpha {args.alpha}, "
              f"bucket weight {args.bucket_weight}. Weights {report['weights_bytes']} bytes; "
              f"numpy vs scikit-learn max |dp| {diff:.1e}."), ""]
    if ladder:
        lines += [f"Ablation (MLP held-out AUC; a group stays if it adds at least {args.min_gain}):", "",
                  "| Features | AUC | Gain | Kept |", "|---|---|---|---|"]
        lines += [f"| {r['features']} | {r['auc']} | {r.get('gain', '')} | {'yes' if r['kept'] else 'no'} |"
                  for r in ladder]
        lines.append("")
    lines += ["| Model | AUC | Log loss | Brier |", "|---|---|---|---|"]
    lines += [f"| {k} | {v.get('auc')} | {v.get('logloss')} | {v.get('brier')} |" for k, v in report["overall"].items()]
    for group in ("phase", "source", "deck"):
        if not report[group]:
            continue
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

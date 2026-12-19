"""Stage a private copy of the Battery release with matched reply telemetry."""

from pathlib import Path

import battery_release


def replace_once(source, before, after):
    if source.count(before) != 1:
        raise ValueError(f"Unexpected release source at {before}")
    return source.replace(before, after)


def stage(folder):
    battery_release.stage(folder)
    path = folder / "battery_v114_search.py"
    # MAIN is always answered by the turn owner, even when firstPlayer
    # is absent. This affects only labeling, never the rollout horizon.
    code = replace_once(
        path.read_text(),
        'if turn_player(self.obs["current"]) != self.me:',
        'if self.obs["select"].get("context") != X_MAIN and turn_player(self.obs["current"]) != self.me:',
    )
    code = replace_once(
        code,
        "            outs = []",
        """            capped_before = self.stats["reply_generic"]
            errors_before = self.stats["policy_errors"] + self.stats["leaf_errors"]
            outs = []""",
    )
    code = replace_once(
        code,
        "            out = win, pred",
        """            if self.stats["reply_generic"] != capped_before:
                pred["_exclude"] = "cap"
            elif self.stats["policy_errors"] + self.stats["leaf_errors"] != errors_before:
                pred["_exclude"] = "model_error"
            elif "sampled_reply_prizes" not in pred or "greedy_reply_prizes" not in pred:
                pred["_exclude"] = "missing_line"
            elif not missed and v11_features is not None:
                pred["goal_reply_prizes"] = pred["greedy_reply_prizes"]
            out = win, pred""",
    )
    code = replace_once(
        code,
        '    info["chosen"] = cands[j]',
        """    info["chosen"] = cands[j]
    matched = []
    excluded = {}
    for g in use:
        if j not in g:
            continue
        pred = g[j][1]
        keys = ("greedy_reply_prizes", "goal_reply_prizes", "sampled_reply_prizes", "reply_turn_prizes")
        reason = pred.get("_exclude")
        if reason is None and all(k in pred for k in keys):
            matched.append([pred[k] for k in keys])
        else:
            reason = reason or "no_complete_reply"
            excluded[reason] = excluded.get(reason, 0) + 1
    info["reply_audit"] = {"action": cands[j], "used": len(matched), "excluded": excluded,
                           "values": [sum(col)/len(matched) for col in zip(*matched)]}""",
    )
    compile(code, str(path), "exec")
    path.write_text(code)
    path = folder / "main.py"
    code = replace_once(
        path.read_text(),
        'LAST_SEARCH = {"cands": info.get("cands")',
        'LAST_SEARCH = {"reply_audit": info.get("reply_audit"), "cands": info.get("cands")',
    )
    compile(code, str(path), "exec")
    path.write_text(code)


if __name__ == "__main__":
    stage(Path("dist/battery-observer"))

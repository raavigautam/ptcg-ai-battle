"""Build a private V11.5 confirmation experiment from the frozen Battery release."""

import inspect
from pathlib import Path

import battery_release
from battery_observer import replace_once


def guard(obs, candidates, worlds, original, info):
    """Only veto an existing override. Keep the same paired worlds for both arms."""
    import statistics

    pairs = [w for w in worlds if 0 in w and 1 in w]
    gains = [w[1][0] - w[0][0] for w in pairs]
    n = len(gains)
    gain = statistics.mean(gains) if n else None
    se = statistics.stdev(gains) / n**0.5 if n > 1 else None
    sel = obs["select"]
    challenger = candidates[1]
    passing = (
        sel.get("context") == 0
        and len(challenger) == 1
        and sel["option"][challenger[0]]["type"] == 14
    )
    minimum = 24 if passing else 12
    threshold = None if se is None else max(0.02, 1.96 * se + (0.02 if passing else 0))
    if info.get("policy_errors") or info.get("leaf_errors"):
        reason = "model error"
    elif info.get("errors"):
        reason = "simulation error"
    elif n < minimum:
        reason = "too few pairs"
    elif not original:
        reason = "baseline declined"
    elif not gain > threshold:
        reason = "insufficient gain"
    else:
        reason = "accepted"
    info["guard"] = {
        "default": candidates[0],
        "challenger": challenger,
        "passing": passing,
        "original": original,
        "pairs": n,
        "minimum": minimum,
        "gain": gain,
        "se": se,
        "threshold": threshold,
        "reason": reason,
    }
    return original if reason == "accepted" else 0


def fix_option_owner(folder):
    """Match policy_features._player for nullable engine fields, preserving seat 0."""
    path = folder / "v11_features.py"
    code = path.read_text()
    before = 'p = o.get("playerIndex", me)'
    if code.count(before) != 2:
        raise ValueError("Unexpected V11 option owner lookups")
    code = code.replace(
        before, 'p = me if o.get("playerIndex") is None else o["playerIndex"]'
    )
    compile(code, str(path), "exec")
    path.write_text(code)


def stage(folder):
    battery_release.stage(folder)
    fix_option_owner(folder)
    path = folder / "battery_v114_search.py"
    code = replace_once(
        path.read_text(),
        '    info["chosen"] = cands[j]',
        """    if fresh:
        j = guard(obs, cands, use, j, info)
        info["guard"]["forecasts"] = [
            _avg([w[i][1] for w in use if 0 in w and 1 in w]) for i in (0, 1)
        ]
    elif info.get("errors") or info.get("policy_errors") or info.get("leaf_errors"):
        j = 0
    info["chosen"] = cands[j]""",
    )
    code += "\n\n" + inspect.getsource(guard)
    compile(code, str(path), "exec")
    path.write_text(code)
    main = folder / "main.py"
    code = replace_once(
        main.read_text(),
        'LAST_SEARCH = {"cands": info.get("cands")',
        'LAST_SEARCH = {"guard": info.get("guard"), "reason": reason, "cands": info.get("cands")',
    )
    compile(code, str(main), "exec")
    main.write_text(code)


if __name__ == "__main__":
    stage(Path("dist/battery-guard"))

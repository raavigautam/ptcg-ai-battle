"""Stage candidate D, with optional private Railway weights."""

import shutil
import sys
from pathlib import Path

import battery_damage
from battery_observer import replace_once


def stage(folder, weights=None):
    battery_damage.stage(folder)
    shutil.copyfile("agents/battery/utility_policy.py", folder / "utility_policy.py")
    target = folder / "battery-utility.json"
    target.unlink(missing_ok=True)
    if weights:
        shutil.copyfile(weights, target)
    path = folder / "battery_v114_search.py"
    code = replace_once(
        path.read_text(),
        'damage_mode = obs["select"].get("context") == 0',
        "damage_mode = True",
    )
    code = replace_once(
        code,
        "if why is None and len(cands) < 2:",
        """if why is None and getattr(ctx, "prior", None):
            cands = [default] + [c for c in ctx.prior["choices"] if c != default]
        if why is None and len(cands) < 2:""",
    )
    code = replace_once(
        code,
        "engine = SimpleNamespace(MAX_STEPS",
        "engine = SimpleNamespace(shared=True, MAX_STEPS",
    )
    compile(code, str(path), "exec")
    path.write_text(code)
    main = folder / "main.py"
    code = replace_once(
        main.read_text(),
        "    new_game(obs)\n    return policy_choice(obs)",
        """    global ROOT_PRIOR
    ROOT_PRIOR = None
    new_game(obs)
    default, reason = policy_choice(obs)
    if utility_policy.model and turn_searchable(obs) and turn_search.searchable(obs) is None:
        try:
            move, ROOT_PRIOR = utility_policy.propose(obs, default, policy_rank(obs), turn_search, policy_features)
            if ROOT_PRIOR and is_valid(move, obs["select"]):
                return move, "battery utility"
        except Exception:
            ROOT_PRIOR = None
            return default, "utility unavailable"
    return default, reason""",
    )
    code = replace_once(
        code,
        "import engine_plan as battery_plan",
        "import utility_policy\nROOT_PRIOR = None\nimport engine_plan as battery_plan",
    )
    code = replace_once(
        code,
        "found, info = turn_search.decide(obs, ctx, budget)",
        'ctx.prior = ROOT_PRIOR\n    found, info = turn_search.decide(obs, ctx, budget)\n    info["prior"] = ROOT_PRIOR',
    )
    code = replace_once(
        code,
        'LAST_SEARCH = {"damage_arms":',
        'LAST_SEARCH = {"prior": ROOT_PRIOR, "damage_arms":',
    )
    code = replace_once(
        code, '"base": choice[0],', '"base": choice[0] if len(choice)==1 else choice,'
    )
    compile(code, str(main), "exec")
    main.write_text(code)


if __name__ == "__main__":
    stage(Path("dist/battery-shared"), *sys.argv[1:])

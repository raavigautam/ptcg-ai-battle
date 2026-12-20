"""Stage a four-turn challenger without editing either baseline."""

import shutil
from pathlib import Path

import battery_expert
from battery_observer import replace_once


def stage(folder):
    battery_expert.stage(folder)
    shutil.copyfile("agents/battery/damage_search.py", folder / "damage_search.py")
    path = folder / "battery_v114_search.py"
    source = path.read_text()
    for old, new in [
        (
            "import release_search",
            "import release_search\nimport damage_search\nfrom types import SimpleNamespace",
        ),
        (
            "s.fresh = fresh",
            """s.fresh = fresh
    damage_mode = obs["select"].get("context") == 0
    if damage_mode:
        info["objective"] = "effective_damage_4"
        engine = SimpleNamespace(MAX_STEPS=MAX_STEPS, T_ATTACK=T_ATTACK, _cur=_cur,
                                 _to_dict=_to_dict, OutOfTime=OutOfTime)""",
        ),
        (
            "if fresh:\n                if len(kept)",
            "if fresh or damage_mode:\n                if len(kept)",
        ),
        (
            "if fresh:\n                    s.rng",
            "if fresh or damage_mode:\n                    s.rng",
        ),
        (
            "got[j] = s.segment(st, WIDE_NODES, [])",
            """got[j] = (damage_search.rollout(s, st, cands[j], engine) if damage_mode
                          else s.segment(st, WIDE_NODES, []))""",
        ),
        (
            "if fresh and (cut or refused",
            "if damage_mode and cut:\n            break\n        if fresh and (cut or refused",
        ),
        ("if not fresh and t_end", "if not damage_mode and not fresh and t_end"),
        (
            '    info["chosen"] = cands[j]',
            """    if damage_mode:
        info["damage_arms"] = {str(i): _avg([w[i][1] for w in use if i in w])
                               for i in range(len(cands))}
    info["chosen"] = cands[j]""",
        ),
    ]:
        source = replace_once(source, old, new)
    compile(source, str(path), "exec")
    path.write_text(source)
    main = folder / "main.py"
    main.write_text(
        replace_once(
            main.read_text(),
            'LAST_SEARCH = {"guard":',
            'LAST_SEARCH = {"damage_arms": info.get("damage_arms"), "guard":',
        )
    )


if __name__ == "__main__":
    stage(Path("dist/battery-damage"))

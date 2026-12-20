"""Stage V11.6 without changing V11.5."""

import shutil
from pathlib import Path

import battery_guard
from battery_observer import replace_once


def stage(folder):
    battery_guard.stage(folder)
    shutil.copyfile("agents/battery/engine_plan.py", folder / "engine_plan.py")
    p = folder / "main.py"
    code = replace_once(
        p.read_text(),
        "import battery_plan\n_donor_choice",
        "import engine_plan as battery_plan\n_donor_choice",
    )
    compile(code, str(p), "exec")
    p.write_text(code)


if __name__ == "__main__":
    stage(Path("dist/battery-expert"))

"""v11.2 (docs/strategy/v11.2.md): the agent imports nothing from before v11. Runs on CI (no data/)."""

import ast
from pathlib import Path

AGENT = Path(__file__).resolve().parents[1] / "agent"
PRE_V11 = {"search_core", "policy_features", "policy_model", "value_features", "value_model"}


def imports(path: Path) -> set:
    out = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            out |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            out.add(node.module.split(".")[0])
    return out


def test_agent_reaches_no_pre_v11_module():
    seen, todo = set(), ["main"]
    while todo:
        name = todo.pop()
        if name in seen or not (AGENT / f"{name}.py").exists():
            continue
        seen.add(name)
        todo += list(imports(AGENT / f"{name}.py"))
    assert seen & PRE_V11 == set(), seen & PRE_V11
    assert {"v11_core", "v11_features", "v11_move_model", "v11_value", "cards", "chain", "turn_search"} <= seen

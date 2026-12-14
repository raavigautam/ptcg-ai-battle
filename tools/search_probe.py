"""Probe the engine's forward model (search_begin / search_step) before building a search pilot.

Prints to the run log only (Railway; needs data/):
1. Every callable in the `cg` package with its signature and docstring, and the Python source
   of the search functions (the log is private; never commit it).
2. Lines of the engine's C++ export that mention search, for the input/output format.
3. The shape of an observation's `search_begin_input`.
4. Experiments in a real game: does a search call work with the observation's input, what
   does it return, how long does a step take, is it deterministic (same input, same moves,
   same result), and is the live game untouched afterwards (state isolation)?

  python tools/search_probe.py [--games 3]
"""

import argparse
import importlib
import inspect
import json
import pkgutil
import re
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import run_matches

CPP = ROOT / "data" / "ptcg_engine_playground" / "ptcgProgram 22"


def short(v, n=1200) -> str:
    try:
        s = json.dumps(v, ensure_ascii=False, separators=(",", ":"), default=str)
    except (TypeError, ValueError):
        s = repr(v)
    return s if len(s) <= n else s[:n] + f"...(+{len(s) - n})"


def shape(v, depth=0):
    if isinstance(v, dict):
        return {k: shape(x, depth + 1) for k, x in v.items()} if depth < 3 else f"dict[{len(v)}]"
    if isinstance(v, (list, tuple)):
        return [f"len={len(v)}", shape(v[0], depth + 1)] if v else []
    return type(v).__name__


def introspect():
    print("== 1. cg package")
    import cg

    mods = {"cg": cg}
    for m in pkgutil.iter_modules(cg.__path__):
        try:
            mods[f"cg.{m.name}"] = importlib.import_module(f"cg.{m.name}")
        except Exception as e:  # noqa: BLE001 - probe: report and go on
            print(f"  import cg.{m.name} failed: {e}")
    search_fns = {}
    for name, mod in mods.items():
        for attr, val in vars(mod).items():
            if attr.startswith("_") or not callable(val) or getattr(val, "__module__", name) != name:
                continue
            try:
                sig = str(inspect.signature(val))
            except (TypeError, ValueError):
                sig = "(?)"
            doc = (inspect.getdoc(val) or "").replace("\n", " ")[:300]
            print(f"  {name}.{attr}{sig}  {doc}")
            if "search" in attr.lower():
                search_fns[f"{name}.{attr}"] = val
    for full, fn in search_fns.items():
        print(f"-- source {full}")
        try:
            print("\n".join(inspect.getsource(fn).splitlines()[:80]))
        except (OSError, TypeError) as e:
            print(f"   no source: {e}")
    return mods, search_fns


def cpp_lines(limit=220):
    print("== 2. C++ lines mentioning search")
    n = 0
    for f in sorted(CPP.glob("*.cpp")) + sorted(CPP.glob("*.h")):
        lines = f.read_text(errors="replace").splitlines()
        for i, ln in enumerate(lines):
            if re.search(r"search", ln, re.IGNORECASE) and n < limit:
                print(f"  {f.name}:{i + 1}: {ln.strip()[:200]}")
                n += 1
    print(f"  ({n} lines shown)")


def try_calls(fn, inp):
    """Try likely ways to call a search function; return (result, how) or (None, errors)."""
    errors = []
    attempts = [("f(inp)", lambda: fn(inp))]
    if isinstance(inp, dict):
        attempts.append(("f(**inp)", lambda: fn(**inp)))
    attempts.append(("f(json)", lambda: fn(json.dumps(inp))))
    for how, call in attempts:
        try:
            return call(), how
        except Exception as e:  # noqa: BLE001 - probe: report and go on
            errors.append(f"{how}: {type(e).__name__}: {str(e)[:200]}")
    return None, errors


def experiments(game, search_fns, games):
    print("== 3/4. experiments")
    begin = next((f for k, f in search_fns.items() if k.endswith("search_begin")), None)
    step = next((f for k, f in search_fns.items() if k.endswith("search_step")), None)
    end = next((f for k, f in search_fns.items() if k.endswith("search_end")), None)
    if begin is None or step is None:
        print(f"  search functions not found: {list(search_fns)}")
        return
    deck = list(run_matches.STARTER_DECK)
    shown = False
    for g in range(games):
        obs, start = game.battle_start(deck, deck, False)
        if obs is None:
            print(f"  battle_start failed: {start}")
            return
        tried = 0
        try:
            while obs["current"]["result"] < 0 and tried < 4:
                sel = obs["select"]
                inp = obs.get("search_begin_input")
                if not shown:
                    print(f"  search_begin_input type={type(inp).__name__} shape={short(shape(inp), 1500)}")
                    print(f"  search_begin_input sample={short(inp, 1500)}")
                    shown = True
                interesting = obs["current"]["turn"] >= 3 and len(sel["option"]) >= 3
                if inp is not None and interesting:
                    tried += 1
                    probe_one(begin, step, end, obs, inp, show=(g == 0 and tried <= 2))
                obs = game.battle_select(list(range(sel["maxCount"])))
        except Exception:  # noqa: BLE001 - probe
            print(traceback.format_exc())
        finally:
            game.battle_finish()


def probe_one(begin, step, end, obs, inp, show):
    live_before = short(obs["current"], 100000)
    t0 = time.perf_counter()
    res, how = try_calls(begin, inp)
    t_begin = time.perf_counter() - t0
    if res is None:
        print(f"  search_begin failed every way: {how}")
        return
    if show:
        print(f"  search_begin via {how}: {t_begin * 1000:.2f} ms, type={type(res).__name__}")
        print(f"  result shape={short(shape(res), 1500)}")
        print(f"  result sample={short(res, 2000)}")
    # step with the first legal option(s) until the turn ends or 60 steps
    times, path, cur = [], [], res
    for _ in range(60):
        sel = cur.get("select") if isinstance(cur, dict) else None
        if not sel:
            break
        choice = list(range(sel.get("maxCount", 1)))
        t0 = time.perf_counter()
        nxt, how2 = try_calls(lambda c, _s=cur: step(c), choice)
        if nxt is None:
            # maybe step takes (state, choice)
            try:
                nxt = step(cur, choice)
                how2 = "f(state, choice)"
            except Exception as e:  # noqa: BLE001 - probe
                print(f"  search_step failed: {how2}; f(state, choice): {e}")
                return
        times.append(time.perf_counter() - t0)
        path.append(choice)
        if show and len(times) == 1:
            print(f"  search_step via {how2}: shape={short(shape(nxt), 1200)}")
        cur = nxt
        cr = cur.get("current") if isinstance(cur, dict) else None
        if cr and cr.get("result", -1) >= 0:
            break
    if times:
        print(f"  steps={len(times)} mean={sum(times) / len(times) * 1000:.3f} ms max={max(times) * 1000:.3f} ms")
    # determinism: same input, same moves -> same end state?
    res2, _ = try_calls(begin, inp)
    cur2 = res2
    for choice in path:
        try:
            cur2 = step(choice)
        except Exception:  # noqa: BLE001 - probe
            cur2 = step(cur2, choice)
    same = short(cur2, 100000) == short(cur, 100000)
    print(f"  deterministic replay of {len(path)} steps: {same}")
    if end is not None:
        try:
            end()
        except Exception as e:  # noqa: BLE001 - probe
            print(f"  search_end: {e}")
    live_after = short(obs["current"], 100000)
    print(f"  live observation unchanged: {live_before == live_after}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--games", type=int, default=3)
    args = ap.parse_args()
    game = run_matches.load_engine()
    _, search_fns = introspect()
    if CPP.exists():
        cpp_lines()
    experiments(game, search_fns, args.games)
    print("== probe done")


if __name__ == "__main__":
    main()

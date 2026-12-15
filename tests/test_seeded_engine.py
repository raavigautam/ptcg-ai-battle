"""Seeded local engine (tools/seeded_engine.py, tools/engine_seed/rd_shim.c). Runs on CI.

The real engine isn't available on CI, so the shim is checked on a stand-in C++ library
that draws from std::random_device the way the engine does (seed + direct shuffles).
"""

import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import seeded_engine

FAKE = textwrap.dedent("""
    #include <random>
    #include <algorithm>
    #include <vector>
    extern "C" int top_card() {
        std::random_device rd; std::mt19937 g(rd());
        std::vector<int> v(60); for (int i = 0; i < 60; i++) v[i] = i;
        std::shuffle(v.begin(), v.end(), std::random_device());
        return v[0] * 1000 + int(g() % 1000);
    }
""")


def test_both_matches_of_a_pair_share_seeds_and_games_differ():
    s = seeded_engine.game_seed
    assert s(7, 3, 0) == s(7, 3, 0)  # matches 6 and 7 -> pair 3
    seeds = {s(7, p, g) for p in range(50) for g in range(3)}
    assert len(seeds) == 150
    assert s(7, 0, 0) != s(8, 0, 0)


def test_paired_stats():
    # pair 0: A wins both; pair 1: split; pair 2: B wins both; match 6 has no partner
    st = seeded_engine.paired_stats({0: 1, 1: 1, 2: 1, 3: 0, 4: 0, 5: 0, 6: 1})
    assert st["pairs"] == 3 and st["rate"] == 0.5
    assert (st["a_both"], st["split"], st["b_both"]) == (1, 1, 1)
    assert st["margin95"] > 0
    assert seeded_engine.paired_stats({0: 1}) is None


def test_gate_is_open_only_inside_battle_calls():
    calls = []

    class Shim:
        def cgseed_gate(self, on):
            calls.append(("gate", on))

        def cgseed_set(self, v):
            calls.append(("seed", v))

    class Game:
        def battle_start(self, *a):
            calls.append("start")
            return "obs", None

        def battle_select(self, *a):
            raise ValueError("bad pick")

        def battle_finish(self):
            calls.append("finish")

    g = seeded_engine.SeededGame(Game(), Shim())
    g.seed(5)
    g.battle_start([1], [2], False)
    with pytest.raises(ValueError):
        g.battle_select([0])
    g.battle_finish()
    assert calls == [("seed", 5), ("gate", 1), "start", ("gate", 0), ("gate", 1), ("gate", 0), "finish"]


@pytest.mark.skipif(not (shutil.which("gcc") and shutil.which("g++")), reason="needs gcc and g++")
def test_shim_seeds_random_device_in_a_loaded_library(tmp_path):
    shim_so, fake_so, fake_cpp = tmp_path / "rd_shim.so", tmp_path / "libfake.so", tmp_path / "fake.cpp"
    fake_cpp.write_text(FAKE)
    subprocess.run(["gcc", "-O2", "-shared", "-fPIC", "-o", shim_so, ROOT / "tools/engine_seed/rd_shim.c"],
                   check=True)
    subprocess.run(["g++", "-O2", "-shared", "-fPIC", "-o", fake_so, fake_cpp], check=True)
    # A fresh interpreter: the shim must be loaded before the library, as in run_matches.py.
    code = textwrap.dedent(f"""
        import ctypes
        shim = ctypes.CDLL({str(shim_so)!r}, mode=ctypes.RTLD_GLOBAL)
        shim.cgseed_set.argtypes = [ctypes.c_uint64]
        lib = ctypes.CDLL({str(fake_so)!r})
        def run(seed):
            shim.cgseed_set(seed); shim.cgseed_gate(1)
            try:
                return [lib.top_card() for _ in range(6)]
            finally:
                shim.cgseed_gate(0)
        a, b, c = run(7), run(7), run(8)
        free = [[lib.top_card() for _ in range(6)] for _ in range(2)]
        print(a == b, a != c, free[0] != free[1])
    """)
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.split() == ["True", "True", "True"]

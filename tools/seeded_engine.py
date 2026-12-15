"""Seeded games for local evals: same seed, same shuffles and coin flips (never submitted).

The official libcg.so draws every battle's randomness from std::random_device and its
Python API takes no seed (engine source: ApiBattleStart sets a random seed and
deviceRand = true). tools/engine_seed/rd_shim.c replaces std::random_device::_M_getval()
when loaded with RTLD_GLOBAL before the engine; this module loads it, opens its gate only
around battle_start / battle_select, and checks that seeding really works before a run.

Paired games (CLAUDE.md eval stage 2): with run_matches.py --engine-seed S, matches 2k and
2k+1 use the same seeds with seats swapped, so both agents get the same draws and luck
mostly cancels. paired_stats() gives the win rate with a margin from the pairs.

Agents' own searches run outside the gate (real entropy), so a searching agent and a
non-searching one see the same game randomness for the same moves.
"""

import ctypes
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHIM = ROOT / "data" / "local" / "rd_shim.so"

_shim = None


def load_shim(path: Path = SHIM):
    """Load the shim with RTLD_GLOBAL. Must run before the engine (cg) is imported."""
    global _shim
    if _shim is None:
        if not Path(path).exists():
            raise FileNotFoundError(
                f"{path} not found: build it with scripts/build_engine.sh (needs gcc), or "
                "gcc -O2 -shared -fPIC -o data/local/rd_shim.so tools/engine_seed/rd_shim.c")
        lib = ctypes.CDLL(str(path), mode=ctypes.RTLD_GLOBAL)
        lib.cgseed_set.argtypes = [ctypes.c_uint64]
        lib.cgseed_gate.argtypes = [ctypes.c_int]
        lib.cgseed_gated_draws.restype = ctypes.c_uint64
        _shim = lib
    return _shim


def game_seed(base: int, pair: int, game: int) -> int:
    """Seed of game `game` in pair `pair` (matches 2*pair and 2*pair + 1) of a run."""
    return ((base * 1_000_003 + pair) * 8 + game) & 0xFFFFFFFFFFFFFFFF


class SeededGame:
    """The engine's game module with seeded battle randomness; other calls pass through."""

    def __init__(self, game, shim):
        self._game, self._shim = game, shim

    def __getattr__(self, name):
        return getattr(self._game, name)

    def _gated(self, fn, *args):
        self._shim.cgseed_gate(1)
        try:
            return fn(*args)
        finally:
            self._shim.cgseed_gate(0)

    def seed(self, value: int) -> None:
        self._shim.cgseed_set(value)

    def battle_start(self, *args):
        return self._gated(self._game.battle_start, *args)

    def battle_select(self, *args):
        return self._gated(self._game.battle_select, *args)


def _trace(game: SeededGame, seed: int, decks, max_steps: int = 400) -> list[str]:
    """Play first-options vs first-options under `seed`; the boards and options seen."""
    game.seed(seed)
    obs, _start = game.battle_start(decks[0], decks[1], False)
    out = []
    try:
        for _ in range(max_steps):
            if obs is None or obs["current"]["result"] >= 0:
                break
            out.append(json.dumps([obs["current"], obs["select"]], sort_keys=True))
            obs = game.battle_select(list(range(obs["select"]["maxCount"])))
        if obs is not None:
            out.append(json.dumps(obs["current"], sort_keys=True))
    finally:
        game.battle_finish()
    return out


def check_seeding(game: SeededGame, decks) -> str:
    """Raise unless the same seed replays the same game and another seed changes it."""
    before = game._shim.cgseed_gated_draws()
    a, b, c = _trace(game, 12345, decks), _trace(game, 12345, decks), _trace(game, 54321, decks)
    draws = game._shim.cgseed_gated_draws() - before
    if draws == 0:
        raise RuntimeError("engine seeding failed: the shim saw no random_device draws "
                           "(was the engine loaded before the shim?)")
    if a != b:
        step = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
        raise RuntimeError(f"engine seeding failed: same seed diverged at step {step}")
    if a == c:
        raise RuntimeError("engine seeding failed: two seeds gave the same game")
    return f"engine seeding OK: same seed replays ({len(a)} steps), {draws} seeded draws"


def paired_stats(scores: dict[int, float]) -> dict | None:
    """A's win rate from complete pairs (matches 2k, 2k+1), with a pair-based 95% margin.

    `scores[m]` is A's match score in match m: 1 win, 0.5 draw, 0 loss.
    """
    pairs = [(scores[2 * k], scores[2 * k + 1]) for k in range(max(scores, default=0) // 2 + 1)
             if 2 * k in scores and 2 * k + 1 in scores]
    if not pairs:
        return None
    means = [(x + y) / 2 for x, y in pairs]
    n = len(means)
    mean = sum(means) / n
    var = sum((p - mean) ** 2 for p in means) / (n - 1) if n > 1 else 0.0
    return {"pairs": n, "rate": round(mean, 4), "margin95": round(1.96 * math.sqrt(var / n), 4),
            "a_both": sum(1 for x, y in pairs if x == 1 and y == 1),
            "b_both": sum(1 for x, y in pairs if x == 0 and y == 0),
            "split": sum(1 for x, y in pairs if not (x == y and x in (0, 1)))}

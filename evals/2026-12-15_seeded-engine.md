# Seeded local engine and paired matches (v7 step 1, 2026-12-15)

Strategy: [docs/strategy/v7.md](../docs/strategy/v7.md), step 1. How it runs:
[docs/architecture.md](../docs/architecture.md) §3 and §5 (stage 2).

## Why

CLAUDE.md's stage 2 is a **paired** test: both agents play the same shuffle seeds with seats
swapped. Until now the engine couldn't be seeded, so every A/B was unpaired and a 2,000-match
run carried about ±2.1%. A v7 search agent costs far more per game than v6, so evals need
every reduction in sample size they can get, and exact reruns help debugging.

## What the engine does (source read on Railway, runs `90bb1697`, `9a78e9a7`)

- Each game has a seeded `std::mt19937`, but `ApiBattleStart` (the only battle start the
  Python API exposes, `BattleStart(cards)`) sets a random seed itself and `deviceRand = true`.
  With that flag, every shuffle and coin flip calls `std::random_device` directly.
- Searches run on the agent-side engine state (`AgentStart`), with its own generator and
  `deviceRand` off: they never draw from the battle's randomness.
- `libcg.so` links `libstdc++.so.6` dynamically. The run image had no C compiler.

## What was built (local evals only, never in a submission)

- `tools/engine_seed/rd_shim.c`: replaces `std::random_device::_M_getval()` when loaded with
  `RTLD_GLOBAL` before the engine. Seeded draws only while its gate is open; real entropy
  otherwise. Built by `scripts/build_engine.sh` (the run image now installs `gcc libc6-dev`).
- `tools/seeded_engine.py`: opens the gate only around `battle_start` / `battle_select`;
  `check_seeding()` replays a game twice under one seed and once under another, and stops the
  run unless the first two match and the third differs; `paired_stats()`.
- `tools/run_matches.py --engine-seed S`: matches 2k and 2k+1 get the same per-game seeds with
  seats swapped; the summary adds the paired rate, a pair-based 95% margin and the counts of
  pairs A won both / B won both / split.
- Test-only `SEARCH_BUDGET_SCALE` in `agent/search_core.py` scales search budgets (Kaggle never
  sets it).
- `tests/test_seeded_engine.py`: seeds, pairing maths, the gate, and the shim on a stand-in
  C++ library that draws like the engine.

## Validation (run `20261215-062553_5f9bc79c-3939-4d`, commit `8474073`, 8 CPUs, data of 2026-12-14)

| # | Run (2,000 BO3 matches each) | Result | Paired |
|---|---|---|---|
| 1 | v6 vs v5, `--seed 1 --engine-seed 1` | 1258–742 (62.9% ± 2.1%), games 2930–2068 | 62.9% ± 2.0%; A both 364, B both 106, split 530 |
| 2 | Run 1 again | **1258–742, games 2930–2068** | **identical** |
| 3 | `agent/` (v6's moves + search probes, `SEARCH_BUDGET_SCALE=0.2`) vs v5, same seeds | **1258–742, games 2930–2068**; 22.3 ms/move, 1,046 s | **identical** |
| 4 | v6 vs v5, unseeded | 1208–792 (60.4% ± 2.1%) | — |
| 5 | v6 vs v6, `--seed 2 --engine-seed 2` | 1000–1000 | 50.0% ± 0.0%; 1,000 of 1,000 pairs split |

Every worker's self-check passed on the official `libcg.so` (586 seeded draws per check).
0 errors and 0 fallbacks in every run.

**Reading:**
- **Seeding works end to end:** a seeded run reproduces exactly (1 = 2), and with identical
  agents every seat-swapped pair is the same game mirrored (5).
- **Searches don't move the game's randomness:** `agent/` searched on every eligible decision
  yet played exactly v6's games (3 = 1). So a search agent and v6 can be compared on the same
  seeds, and paired games stay paired whatever an agent searches.
- **Pairing barely narrows a v6 vs v5 margin** (±2.0% paired, ±2.1% unpaired; 53% of pairs
  split). v5 and v6 play different decks: a seed fixes the random numbers, not the cards they
  become, so the two seats get unrelated hands. Seeded and unseeded rates agree within noise
  (62.9% vs 60.4%; v6's record 60.5%).
- **Same deck is where pairing should pay:** run 5 is the extreme case (identical agents,
  margin 0). For v7 vs v6 (same deck, same moves wherever search agrees with v6), every pair
  where both play alike splits exactly and adds no noise, so only the decisions that differ
  count. To be measured on the first v7 A/B.
- **Search A/Bs are expensive even when small:** run 3 took 1,046 s against 15 s for v6 (70×) at
  22 ms per move with a fifth of the probe budget. A full-budget v7 (60–120 s per game) over
  2,000 matches would take days on 8 CPUs. So A/Bs run at a small `SEARCH_BUDGET_SCALE` with
  pairing, and the full-budget confirmation stays at 200–400 paired games (owner, 2026-12-15).

**Not done:** a seeded build for an Intel Mac (its locally compiled `libcg.dylib` uses libc++,
which this shim doesn't cover); the SPRT stopping rule; seeding in `scripts/ladder.sh` and
`scripts/rule_buildup.sh` (they can pass `--engine-seed` through to `run_matches.py` later).

**Next (v7 step 2):** stateless v6 (decide from a copy of its memory; per-game memory reset on
a new round) and a generic rollout policy in the shared core.

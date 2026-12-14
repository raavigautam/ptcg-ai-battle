# Search pilot: a deck-agnostic opponent for the ladder (2026-12-14)

## Why

The first ladder (see [v3 record](2026-12-14_v3-run.md#stage-4-first-ladder-run-20261214-074356_6a725d54-27fc-46-commit-2c4f641))
had every pool deck played by `agents/pilot`, which takes the first option. v2 beat 22 of
30 decks 96–100% there but went 8–17 against the same decks on Kaggle, so the ladder
can't rank agents the way the leaderboard does.

- **Kaggle's simulator doesn't fix this.** It runs the same engine as our runner (stage 3
  agreed within noise) and only ships `random` and `first`. Other teams' agents are never
  shared, only their replays and deck lists.
- **Hand-written rules don't scale.** Our rules were written for one deck. A Crustle,
  Alakazam or Ogerpon player wants a different plan, and we can't write 30 rulebooks.

## Spec and success check

- **Pilot:** at each decision, try every option in the engine's forward model (`cg.api`
  search, see [game-rules.md](../docs/game-rules.md#how-the-rules-reach-the-agent)), finish
  the turn with fast default play, and score the result with board terms that hold for any
  deck:
  - prize difference;
  - damage on the opponent's Active and knockouts available;
  - powered or nearly powered attackers;
  - bench size, with a floor when our Active is in knockout range;
  - hand size;
  - risk of a knockout on our Active next turn (more for a 3-prize or unpowered Active).
- **Hidden cards** are filled from the known deck lists (the ladder knows both decks).
  Average 2–3 different guesses at important decisions, so one lucky draw or coin flip
  doesn't decide the move (Perfect Information Monte Carlo).
- **Multi-step choices** (Ultra Ball, discard and search picks) use a fast default inside
  rollouts, so a turn stays cheap.
- **Calibration (success check):** with this pilot, v2 should lose on the ladder to
  roughly the decks it lost to on Kaggle (25 real games, 8–17). Only then is the ladder
  used to judge v3 against v2.
- **Hard limits:** 0 errors and fallbacks; time per move well inside the 600 s per game
  budget (the pilot runs only in evals, but the same core is meant for our next agent).

## Step 1: probe the forward model

Things to measure before building:
1. **Isolation:** a search must not change the live game.
2. **Randomness:** do the same guesses give the same result, and do coin flips and
   shuffles inside a search vary?
3. **Cost:** time per step and per whole-turn rollout, and branching every root option
   from one state.

| Run | Result |
|---|---|
| deployment `5213b652` (commit `c493ede`) | API read from the package (now in game-rules.md). The experiments called `search_begin` with the wrong arguments (a guess), so none ran |
| next run | pending |

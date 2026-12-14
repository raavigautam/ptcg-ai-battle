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
| deployment `311d1c91` (commit `eb944e3`) | 3 games, 18 searches, our deck vs itself, our turn played with first options (table below) |

| Check | Result |
|---|---|
| Live game untouched | Yes, 18 of 18. All 3 games finished normally after the searches, in the same process |
| Speed | 0.08–0.33 ms per step; a whole turn (1–14 steps) 0.3–2.7 ms |
| Branching | Every root option stepped from one state in 0.4–2.4 ms (3–14 options). Twice 0 ok: multi-pick choices (`minCount` > 1), which the probe skipped; the pilot must answer those with a full pick |
| Same guesses twice | Same end in 12 of the 16 checks the log returned. The engine still draws its own randomness inside a search (shuffles, coin flips) |
| New guesses | End changed in 7 of 16 |

**What it means for the pilot:**
- Fast enough for real search: about 1,000 whole-turn rollouts cost about 1–2 seconds.
- A search must be averaged. The engine's own randomness and the hidden-card guesses both
  change results, so each option gets several rollouts with fresh guesses (Perfect
  Information Monte Carlo, PIMC). `manual_coin=True` can fix coin flips where that helps.
- Rollouts here stop when our turn ends. Scoring knockout risk needs the opponent's reply
  simulated too (the search plays both sides).


## Step 2: the pilot (`agents/search_pilot`)

- One pick with 2+ options, from turn 1: each option gets `SEARCH_ROLLOUTS` (3) simulations
  with fresh hidden-card guesses (the same guess for every option in a round, so options are
  compared on the same draws). Each simulation takes the option, then both players take first
  options to the start of our next turn, so the opponent's reply is counted.
- Score (deck-independent): 300 per prize lead; each Pokémon in play 40 + half its HP + 25
  per attached energy, ours minus theirs; −80 with no bench (+40 if the opponent has none);
  +3 per card in hand up to 8; −30 per card under 6 left in the deck; ±10,000 for a win or
  loss.
- Hidden cards come from the pool deck (`deck.csv`) and our agent's deck (`opp_deck.csv`,
  copied in by `ladder.sh`): the ladder knows both lists, a real opponent wouldn't.
- Setup, multi-card picks and any error take the first options; a decision stops adding
  rollouts after `SEARCH_BUDGET` (0.5 s) once every option has one.

## Step 3: calibration against Kaggle

`decks/pool/pool.json` now records `kaggle_v2`, sub-v1's real result against each real
deck (8 won, 17 lost; from run `20261214-074356_6a725d54-27fc-46`).
`tools/ladder_calibration.py` compares the ladder with it. **Pass:** for v2, the mean
ladder win rate over the 23 real decks lands near its Kaggle 32% (between 20% and 50%),
and decks it beat on Kaggle rank above decks it lost to (AUC 0.65 or more; 0.5 = no
signal). With the first-option pilot: about 82% (8 hard decks from the first ladder, the other 15 at 96–100%).

| Run | Pilot | v2 mean on real decks | AUC | Verdict |
|---|---|---|---|---|
| `20261214-074356_6a725d54-27fc-46` | first option | 82% (computed from the first ladder) | — | fails |

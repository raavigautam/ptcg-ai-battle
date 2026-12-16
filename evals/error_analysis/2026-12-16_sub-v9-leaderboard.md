# sub-v9 on the leaderboard: what went wrong (2026-12-16)

sub-v9 (ref 59971994, Ogerpon / Kangaskhan deck, learned policy + v8 search, no card rules) fell
to 331 after its first episodes (sub-v8 462, sub-v7 472). Owner: "something did not go through".

## Did the submission run as built? Yes

- Archive: all agent files, retrained policy weights (sha `9372d761`), value weights, card table.
- Leaderboard health (run `20261216-154929_609f3561-a667-4c`): 0 errors, 0 timeouts, no problem
  lines in our agent's logs; worst game used < 80 s of 600; slowest move 1.4 s.
- The policy played (`tools/policy_agreement.py`, run `20261216-155520_0326aa9c-cffe-4b`, 19 games):
  multi-card picks matched the policy 87/87 (fallback 45%); single picks 65% policy, 30% fallback
  (the rest are search overrides). A missing policy would reverse those numbers.

## Results so far

2–6 on public episodes (lost 0–2 to four teams, 1–2 to two, won 2–1 and 2–0); 10 of 11 losses
ended on prizes, we took 3.4 prizes on average before losing; we attacked on 62% of our turns.

## Hand read of the losses (19 games, viewer pages)

- Turns without a plan: Boss's Orders, then a retreat and no attack; energy on the Active, then a
  retreat into a 0-energy Pokémon; a second Boss's Orders on a harmless target. Against a Kangaskhan
  deck we skipped 4 of 6 turns and lost with 4 prizes left.
- Crustle (blocks damage from Pokémon ex) walled us for 9 turns in one game: almost every attacker
  in this deck is an ex.
- Nearly every benched Pokémon is a 2-prize ex, so strong decks win in three knockouts.

## Model vs top players, turn by turn (owner's question)

`tools/compare_top_players.py` (run `20261216-163246_90f9015f-ad00-4d`): every decision of top-half
seats playing our deck in the 2026-12-14/15 daily datasets, against the v9 policy's top pick.

| decisions | held-out episodes | training episodes |
|---|---|---|
| main step | 21,708: 49.2% same | 9,419: 49.0% same |
| to hand (search) | 62.9% | 68.3% |
| switch | 70.8% | 70.3% |
| discard (exact set) | 40.7% | 46.7% |
| promote | 66.4% | 70.2% |

- **The model reproduces its training games no better than unseen ones** (main step 49.0% vs
  49.2%). Training is not overfitting, and it is not learning more from more of the same data: the
  features can't tell the main-step options apart much better than this.
- The disagreements are spread thin: no single "they did X, we'd do Y" is above 2% of main
  decisions. The largest are order swaps within a turn (they attach energy, the model uses the
  energy ability first), which cost nothing. "They attacked, we'd end the turn or retreat" is not in
  the top 20. Per decision, the policy looks like a top player.
- **Our own games: the search changed 46% of main-step picks** (54.4% same as the policy; promote
  51%, switch 68%; every multi-card pick was the policy's). The most common change: the policy
  wanted the energy ability, the search played something else first; 8 times in losses it ended
  the turn instead.

## What this means

The weak part is not a missing file and not the per-decision policy. It is how a turn is put
together: the search overrides the policy on half the main-step picks, and neither the policy (one
decision at a time) nor the search (short rollouts with v8's value model, which never saw this
deck's turns) plans a whole turn. Local tests (vs `first`, vs v8, both at a third of the search
budget) never showed this; real opponents punish it.

## Next (owner to choose)

1. Measure the search against real opponents: submit v9 with the search off (policy + fallback
   only) as a leaderboard test, or finish the pool run (v9 / v9 no-search / v8).
2. Turn guards (no retreat of a powered Active into an unpowered one; no Boss's Orders without an
   attack after it), each with a saved-position test.
3. Learn whole turns: Mode B self-play distillation, or a per-turn target from top players.
4. Fall back to v8's Metagross deck for submissions while this is fixed.

# sub-v3 and sub-v4 on the leaderboard: what loses games (2026-12-14)

Owner's request: an error analysis of sub-v4's real leaderboard games, checked against
sub-v3's, done by reading the games (no Gemini review in this run).

**Data.** Run `20261214-202436_2c06ad8e-fb33-4f` (commit `8705367`) downloaded every
finished episode of both submissions with `tools/kaggle_episodes.py`. Validation
self-play is left out. Our agent ended every episode normally: 0 errors, 0 timeouts.

| Submission | Agent | Score at 20:24 UTC | Matches (Bo3) | Games won–lost |
|---|---|---|---|---|
| sub-v3 (59878555) | v3 + `mega_pivot`, v3 deck | 420.3 | 33–27 (55%) | 81–63 |
| sub-v4 (59885345) | v4.1 + `drilling`, v4.1 deck | 416.6 | 3–5 (38%) | 8–10 |

sub-v4 has only 8 matches so far. Its 95% margin is about ±34 points per match. **The
leaderboard can't tell sub-v3 and sub-v4 apart yet.** sub-v1 (440.7) and sub-v2 (417.9)
are on the same board.

**Method.**
- I read all 10 of sub-v4's lost games turn by turn, plus 25 of sub-v3's 63 losses, picked
  across opponent decks. That is 35 hand-read losses in total.
- Each pattern I found was then counted by a script over all 162 games, wins and losses.
  A pattern counts as a cause only if it is much more common in losses.
- The game data came from the run's replay viewer pages. The scripts are session scratch.
  Game ids (`ep<episode>_g<game>`) reopen any game in the viewer.

## Results by opponent deck

The deck is named after its main attacker. A "Mega Kangaskhan ex" deck here is
Kangaskhan + Crustle.

| Opponent deck | sub-v3 games W–L | sub-v4 games W–L |
|---|---|---|
| Mega Abomasnow ex | 35–7 | 2–0 |
| Hydrapple ex (+ Teal Mask Ogerpon ex) | 10–8 | — |
| Dragapult ex (some with Blaziken ex) | 7–8 | 2–4 |
| Alakazam | 5–9 | 3–2 |
| Mega Kangaskhan ex + Crustle | 5–8 (0–6 when Crustle was in the deck) | 0–2 |
| Mega Lucario ex | 7–4 | 1–2 |
| Teal Mask Ogerpon ex (4 copies, Hero's Cape) | 3–6 | — |
| Others (11 decks, 1–3 games each) | 9–13 | — |

Most of our wins come from one deck, Mega Abomasnow ex (35 of sub-v3's 81 game wins).
Against the decks that stronger players bring, both submissions lose more than they win.

## Finding 1 (both submissions): we can't beat Crustle, and keep attacking it for 0

Crustle's ability (Mysterious Rock Inn) stops all damage from Pokémon ex. Every attacker in
our deck is an ex except Beldum (30), Metang (70), Drilbur and, in sub-v4, Deoxys.

| | sub-v3 | sub-v4 |
|---|---|---|
| Games against a deck with Crustle | 0–6 | 0–2 |
| Our ex attacks into Crustle (all for 0 damage) | 41, all in losses | 11, all in losses |
| Same in wins | 0 | 0 |

- **sub-v4, `ep130599991_g0`:** a fully powered Deoxys (Psychic ×3 plus 2 more) sat on
  the bench from turn 8 to the end. Metagross ex, with the 3 energies its retreat costs,
  stayed Active and attacked Crustle for 0 on all 8 of those turns.
  - **Why (code):** `score_retreat` only retreats a *ready* Active when the retreat is free:
    `their_dmg > my_dmg and (cost == 0 or not ready(a))`.
  - A Metagross ex that does 0 damage counts as "ready". Its retreat costs 3, so the agent
    never pays it, even with the 3 energies attached.
- **sub-v4, `ep130599991_g1`:** lost by **running out of cards** on turn 26, with neither
  side having taken a prize. In the last turns, with 10 or fewer cards left in the deck,
  we still played Lillie's Determination and two Ultra Balls (deck 10 → 3 → 0).
  - Deoxys never had energy that game.
  - Mega Excadrill ex (an ex: no damage to Crustle) got 5 energies on the bench.
  - `Lillie's Determination` / Ultra Ball at 8 or fewer cards: 3 plays in losses and 0 in
    wins, in each submission.
- **sub-v3, `ep130586603_g0`:** Metagross ex attacked Crustle for 0 on 12 turns.
  - We held Boss's Orders for 8 turns, then discarded it to Ultra Ball.
  - No Boss target existed: their bench held only Crustle and Dwebble.
  - The v3 deck has no attacker for this matchup.
- **sub-v3, `ep130601577_g0`:** Metang hit Crustle for 70. We then evolved it into
  Metagross ex, which can't hurt Crustle.

## Finding 2 (sub-v4): the two new attackers never attacked in a lost game

| | In play (games) | Attacks in wins | Attacks in losses |
|---|---|---|---|
| Mega Excadrill ex | 9 (4 wins, 5 losses) | 7 | **0** |
| Deoxys | 7 (3 wins, 4 losses) | 0 | **0** |

**Deoxys gets Metal energy it can't use.** Its attack needs three Psychic energies.

| Game | Turns | What happened |
|---|---|---|
| `ep130600923_g0` (vs Mega Lucario ex) | T7, T11 | Deoxys was promoted with 0 energy. X-Boot put a Metal energy on it each turn. It was knocked out without attacking |
| `ep130600923_g2` (vs Mega Lucario ex) | T7, T13, T15 | The same thing on three turns |

- **Why (code):** the X-Boot target choice (`X_ATTACH_TARGET` in `choose_other`) never looks
  at the energy's type.
- `active_can_attack_soon` gives a 0-energy Deoxys Active a +700 bonus, because it is a
  Psychic Pokémon 3 energies short.
- v4.1's strategy doc asked for exactly this rule (§3.1, item 2: no Metal on Deoxys). It was
  never built.
- Mega Lucario ex is weak to Psychic, so these are the games Deoxys is in the deck for.

**Mega Excadrill ex gets Psychic energy and stays on the bench.** Maximum Drilling needs
three Metal energies plus two more.

| Game | Energies on Excadrill | Result |
|---|---|---|
| `ep130599991_g1` | Metal ×2, Psychic ×3 | Never Active; Crustle walled it anyway |
| `ep130600616_g0` | Psychic, Metal, Psychic | Never Active |
| `ep130602164_g0` (a win) | Metal ×2, Psychic ×3 | Never attacked |
| `ep130600923_g1` (a win) | Metal ×3 + 2 (it had been Active since T6) | It attacked |

- X-Boot fetches the energies by `primary_attacker`'s need (`X_PICK_FROM_DECK`), then places
  them without regard to type.
- A benched Excadrill gets +150 for any energy.
- The agent also never retreats into a charged Excadrill. The retreat rule needs
  `ready(...)`, and a benched Excadrill with the wrong types isn't ready.

## Finding 3 (both): we lose the prize trade to one-hit-knockout decks

| Prizes per knockout (all games) | sub-v3 | sub-v4 |
|---|---|---|
| Opponent, on our Pokémon | 1.85 | 1.83 |
| Us, on theirs | 1.46 | 1.05 |

- Most of our Pokémon are worth 2 prizes. Metagross ex does 200; the threats we lose to
  have 210–440 HP after Hero's Cape or stadiums, so each needs two hits.
- Their attackers knock out one of ours every turn:
  - Dragapult ex: 200 + 60 spread on the bench;
  - Alakazam: damage grows with their hand size;
  - Mega Lucario ex: one hit on anything we have;
  - Teal Mask Ogerpon ex: damage grows with the energy in play;
  - Mega Excadrill ex mirror: 330.
- This was the second-largest group in the [sub-v1/sub-v2 read](2026-12-14_ladder-losses-hand-read.md)
  too ("outpaced by one-hit KOs"). It is mostly a deck and matchup problem, not one bad move.
- Two play mistakes make it worse:
  - **Dragapult ex: a bench full of 2-prize ex.** In all 4 of sub-v4's losses to Dragapult
    decks, our bench held two or more of Latias ex, Genesect ex and Clefairy ex, and spread damage plus Boss's
    Orders picked them off.
    - Latias ex was knocked out 10 times in sub-v4's losses and once in its wins.
    - Examples: `ep130600303_g1`, `ep130600616_g0` and `g1`.
    - The `SPREAD` rule exists, but it only limits extra *support* ex. Trolley and Ultra
      Ball still bench Latias ex and a second Genesect ex.
  - **Alakazam: Judge is a 1-of.** We played Judge in 2 of 19 Alakazam games. In the
    losses it was rarely in hand, and we discarded it to Ultra Ball twice
    (`ep130600927_g0`, `ep130602164_g2`). Too few cases to call a cause.

## Finding 4 (sub-v3 only): the 3-prize Skarmory problem is smaller, but still there

- `mega_pivot` shipped in sub-v3. Mega Skarmory ex still gave up 3 prizes in **8 of 63
  losses, against 1 of 81 wins**.

| How it came to be Active | Losses |
|---|---|
| We promoted it | 4 |
| The opponent used Boss's Orders on it | 2 |
| We opened with it | 1 |
| Unknown | 1 |

- Compare: before `mega_pivot`, sub-v2 gave up a 3-prize knockout in 48% of losses
  ([earlier read](2026-12-14_ladder-losses-hand-read.md)); sub-v3 does in 13%. The pivot
  helped.
- sub-v4's deck has no Skarmory: one 3-prize knockout in 18 games, on Mega Excadrill ex
  in a game we won.
- Meowth ex, which has no rules entry and is still in sub-v3's deck, was knocked out
  about 14 times in losses and 4 in wins. That count is rough, as the script can't always
  tell which Pokémon a knockout took.

## Not causes, or not enough data

- **Going first.**

  | | Going first | Going second |
  |---|---|---|
  | sub-v3 | 48–27 (64%) | 33–36 (48%) |
  | sub-v4 | 3–6 | 5–4 |

  sub-v3 does better first, and we already choose to go first.
- **Mistake tags from `analyze_losses.py`** (attacked with a Basic left in hand, no
  Supporter played; 54% and 40% of sub-v3's losses) didn't decide any loss I read. They
  weren't counted in wins this time.
- **Time and errors:** 0 errors or timeouts in 70 episodes.

## What is shared between sub-v3 and sub-v4

| Problem | sub-v3 | sub-v4 |
|---|---|---|
| Crustle wall, ex attacks for 0 | Yes (0–6) | Yes (0–2) |
| Loses one-hit-KO prize trades (Dragapult, Alakazam, Lucario, Ogerpon) | Yes | Yes |
| Bench of 2-prize ex against Dragapult's spread | Yes | Yes |
| 3-prize Skarmory given up | Yes (8 losses) | No (not in deck) |
| Meowth ex with no rules entry | Yes | No (not in deck) |
| New attackers powered with the wrong energy type | — | Yes (Deoxys, Excadrill) |
| Never pays a retreat cost to reach a bench attacker | Yes (code is the same) | Yes, cost a game vs Crustle |

## Proposed fixes, most costly first

Each fix gets a saved-position test from the game named, then its own A/B on its own
(`AGENT_OFF` switch), as CLAUDE.md requires. These are proposals. None is built yet.

1. **Retreat (paying the cost) when the Active does 0 damage and a bench Pokémon can attack.**
   - In `score_retreat`, allow `cost > 0` when `hits(active) == 0` and the bench attacker
     does damage.
   - Test: `ep130599991_g0` T8. The right move is to retreat Metagross ex into Deoxys,
     which then attacks.
   - Helps both decks against Crustle, and any Active that is walled.
2. **X-Boot puts each energy where its type counts.**
   - Remember which energy each pick fetched. Give a target that can't use that type
     (`needs_type` false and not an Excadrill extra) a large penalty.
   - Count Excadrill's first three energies as Metal only.
   - Tests: `ep130600923_g2` T7 (no Metal on Deoxys); `ep130600616_g0` T9 (Metal, not
     Psychic, on Excadrill while it has fewer than 3 Metal).
3. **No deck-thinning draws when the deck is low.**
   - Don't play Lillie's Determination or Ultra Ball with ≤ 8 cards left unless it wins
     the game or saves a knockout this turn.
   - Test: `ep130599991_g1` T23.
4. **Against Crustle, keep a non-ex attacker:** power Deoxys first. In the v3 deck, don't
   evolve the last Metang (the strategy doc's own §3.2). Test: `ep130601577_g0` T6.
5. **Against Dragapult ex, bench as few 2-prize ex as possible:** extend `SPREAD` to Trolley
   and Ultra Ball picks. Test from `ep130600616_g0` T5. The A/B can't show this (v2 has no
   spread); judge it by its test and the leaderboard.

Finding 3 is mostly about the deck. A deck change is the owner's call, with a strategy
doc for it first.

## Limits

- sub-v4 has 18 games. Its findings are confirmed in the code, but its win rates are not
  meaningful yet.
- The per-Pokémon knockout counts come from board differences and can be off by a few.
  The 3-prize counts come from the prize piles and are exact.
- The replay viewer links for this run are private and valid until 2026-12-21. They are
  in the session log, not in git.

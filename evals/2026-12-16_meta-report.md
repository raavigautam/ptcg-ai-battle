# Playground meta report: which decks win (2026-12-16)

Owner's question: which deck wins most in the daily logs, and can we learn from its players?
Run `20261216-020208_0656ef68-5c36-43` (commit `d52abf6`, `tools/meta_report.py --days 7`):
2026-12-09 to 2026-12-15, 12,999 episodes, 25,994 seats, 3 skipped (not DONE). Archetype = the
deck's main attacker (most prizes, then copies, then stage), so a label names a deck's biggest
Pokémon, not always its plan. Win rate = Bo3 match wins per seat, vs the whole field.

| Main attacker (label) | Seats | Share | Win rate | Top-half seats | Top-half win rate | Teams | Lists |
|---|---|---|---|---|---|---|---|
| Mega Kangaskhan ex (756): an Ogerpon ex / Kangaskhan toolbox | 6,370 | 24.5% | **57.3% ± 1.2%** | 4,711 | 54.5% ± 1.4% | 15 | 7 |
| Mega Lopunny ex (849) | 619 | 2.4% | 56.2% ± 3.9% | 587 | **57.4% ± 4.0%** | 18 | 4 |
| Thwackey (90) | 203 | 0.8% | 54.2% ± 6.9% | 38 | 28.9% ± 14.4% | 5 | 2 |
| Lillie's Clefairy ex (272): mixed (Banette, Alakazam) | 2,272 | 8.7% | 54.1% ± 2.1% | 1,196 | 48.3% ± 2.8% | 6 | 3 |
| Teal Mask Ogerpon ex (96): Hydrapple / Meganium | 1,359 | 5.2% | 53.0% ± 2.6% | 745 | 53.6% ± 3.6% | 8 | 2 |
| Fezandipiti ex (140): Alakazam / Dusknoir | 880 | 3.4% | 48.9% ± 3.3% | 424 | 51.6% ± 4.8% | 27 | 15 |
| Dragapult ex (121) | 5,521 | 21.2% | 47.2% ± 1.3% | 2,855 | 47.2% ± 1.8% | 40 | 18 |
| Mega Lucario ex (678) | 7,457 | 28.7% | 46.6% ± 1.1% | 2,341 | 42.7% ± 2.0% | 31 | 9 |
| **Mega Excadrill ex (1406): our deck's label** | 1,313 | 5.1% | **32.9% ± 2.5%** | 99 | 36.4% ± 9.5% | 34 | 11 |

## Reading it

- **Deck and pilot are mixed.** A win rate here is deck plus the agents that play it. The
  Kangaskhan/Ogerpon list is played by only 15 teams, and one exact list fills 3,728 of its 6,370
  seats: strong teams may simply prefer it. Mega Lopunny ex is the cleaner signal: 18 teams, one list
  in 578 of 619 seats, and its win rate holds in the top half (57.4%).
- **Our deck's archetype is the weakest on the ladder**: 32.9% over 1,313 seats (our sub-v1 to v8
  plus other teams' Excadrill/Metal lists), and only 99 seats in the top half.
- **Mode A can clone the Kangaskhan/Ogerpon list**: 4,711 top-half seats in 7 days, against 0 for ours.
  Lopunny: 587. With anchor matching, either gives far more labelled decisions than Mode B's self-play.
- Most common lists (card ids, ready for `deck.csv`; the run log's `DECK meta-<id>` lines):
  - meta-756: `1×11 16×4 31 96×4 108 112 140 184×2 230 272×2 756×2 1071×2 1080 1094×3 1097×2 1116×4 1121×4 1127×2 1182×3 1188 1221 1227×4 1250×3`
  - meta-849: `3×2 11×4 13 66×4 174×2 305×4 848×3 849×3 860 861 1086×4 1121×4 1124×3 1152×4 1174×3 1182×2 1225×4 1227×4 1229×4 1264×3`

A deck change is the owner's decision and needs a strategy doc and `docs/deck.md` first (CLAUDE.md);
v6's rules don't know these decks, so the fallback for a new deck is weak (v9 strategy, correction 9).

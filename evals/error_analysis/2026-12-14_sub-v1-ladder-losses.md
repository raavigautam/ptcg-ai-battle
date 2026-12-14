# sub-v1 (agent v2) on the Kaggle leaderboard: why we lost to netaro and destbreso

Data: Railway run `20261214-062715_338f1fac-aec2-44` (`tools/kaggle_episodes.py 59849224`),
4 public episodes: won vs Artigent 2-1 and DavideSanta 2-0, lost vs netaro 1-2 and
destbreso 0-2. 0 errors or timeouts. Read game by game in the replay viewer. Only 4 lost
games against these two, so these are leads, not counts.

## Opponents' decks (new to us; we only ever tested against `first`)

- **destbreso:** Psychic single-prize swarm: 4 Dhelmise, 4 Shuppet/Banette, 4
  Poltchageist/Sinistcha, Legacy Energy. Dhelmise hits for 170 and gives up 1 prize, 0 with
  Legacy Energy attached.
- **netaro:** Grass: 4 Teal Mask Ogerpon ex, 2 Hydrapple ex, Meganium, Bug Catching Set,
  Forest of Vitality. Ogerpon ex and Fezandipiti ex have 210 HP; Ogerpon hit 240.

## What went wrong

| Game | Turn | What happened | Tag |
|---|---|---|---|
| destbreso g0 | T5–T13 | Boss's Orders sat in hand 5 turns, never played | unused Boss's Orders |
| destbreso g0 | T7 | Retreated Latias ex (200 HP) to attack with a 70-HP Beldum for 30; it was KO'd | wrong attacker |
| destbreso g0 | T11, T13 | Ended the turn without attacking | no attack |
| destbreso g0 | whole game | Our 2-prize exes traded into 0–1 prize Dhelmise: they needed 3 KOs, we took 1 prize | prize trade |
| destbreso g1 | T1–T7 | Lone Beldum start, bench never above 1, no Pokémon left on T7 | thin board |
| netaro g0 | T1 | Ended with an empty bench while holding Fezandipiti ex | thin board |
| netaro g0 | T9–T10 | Left an unpowered Mega Kangaskhan ex Active and didn't attack; KO'd for **3 prizes** | prize trade |
| netaro g0 | T7 | Metagross ex hit Ogerpon ex (210) for 200: left at 10 HP | 10 short |
| netaro g2 | T13, T15 | Same: Ogerpon ex and Fezandipiti ex left at 10 HP by a 200 hit | 10 short |
| netaro g2 | T14 | Damaged Genesect ex (40 HP) left on the bench, sniped for 2 prizes | prize trade |
| netaro g2 | T16 | Unpowered Latias ex on the bench, pulled up with Boss's Orders for the last 2 prizes | prize trade |

## Themes, most costly first

1. **The rules ignore prizes.** We put 2- and 3-prize Pokémon (Mega ex = 3) in harm's way
   with no energy, while the opponents give up 0–1 prize per KO. The rules never ask
   "how many prizes does this Pokémon give up, and can it hit back?"
2. **200 damage vs 210-HP exes.** Metagross ex's attack left a 210-HP ex at 10 HP three
   times in one match. We need +10 damage, or to finish damaged Pokémon (gust them up, or
   spread damage).
3. **Boss's Orders is never played.** Not even with a 10-HP Ogerpon ex on the bench.
4. **Turns end without an attack**, and a weak attacker is sometimes swapped in.
5. **Thin opening board** (an old cause, see 2026-12-11), still costing games going second.

## Next

Turn the rows above into saved-position tests, then fix 1–3 in the rules. Test against
stand-in decks like these two, not only `first` (stage 4's pool needs them anyway).

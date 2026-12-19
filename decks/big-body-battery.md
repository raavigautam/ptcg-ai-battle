# Big-body battery — Steven's Metagross ex with two Mega finishers

Owner's TCG Live reference deck. The export below is the source of truth.
The playbook records the owner's strategy and matchup expectations. The competition engine accepted the mapped deck. Individual effects remain untested. The active
V11.x deck remains unchanged.

## TCG Live export

```text
Pokémon: 12
1 Heatran TWM 123
2 Steven's Metang DRI 144
1 Latias ex SSP 76
2 Drilbur PBL 46
1 Genesect ex BLK 67
1 Kirlia MEG 59
3 Steven's Beldum DRI 143
3 Steven's Metagross ex DRI 145
1 Lillie's Clefairy ex JTG 56
2 Mega Excadrill ex PBL 65
2 Mega Gardevoir ex MEG 60
2 Ralts MEG 58

Trainer: 13
1 Jamming Tower TWM 153
2 Buddy-Buddy Poffin TEF 144
2 Lillie's Determination MEG 119
1 Boss's Orders MEG 114
2 Energy Recycler DRI 164
1 Night Stretcher SFA 61
1 Ultra Ball MEG 131
2 Judge POR 76
3 Team Rocket's Petrel DRI 176
1 Precious Trolley SSP 185
1 Boss's Orders PAL 172
3 Rare Candy MEG 125
1 Switch SSH 183

Energy: 2
8 Basic {M} Energy MEE 8
10 Basic {P} Energy MEE 5

Total Cards: 60
```

The headings count entries. The deck has **21 Pokémon, 21 Trainers and 18 Energy**.
The two printings of Boss's Orders count as two copies.

**Switch replaced Salvatore** to give the deck a flexible way to swap the
Active Pokémon with a Benched Pokémon without paying the retreat cost.
This is especially useful when an Evolution gets stranded Active and
Latias ex's Skyliner cannot help.

## Railway validation

Run `20261219-081037_1096afe8-7fe5-4b` on commit `639f37a` resolved all
60 cards and passed the competition engine's battle_start check against the
starter deck. Heatran TWM (118) and Drilbur PBL (1387) matched by expansion.
The engine uses PAL for both Boss's Orders, SVI for Switch, Rare Candy,
Judge and Ultra Ball, and SVE for both Basic Energy types. Counts stayed
unchanged. The validator did not recognize the Collection No. column,
so exact collector numbers remain unverified. No games were played.

## Win condition

Use Steven's Metagross ex as the Energy source for two high-HP attackers.
Aim for two three-Prize knockouts or three two-Prize knockouts. Before
committing, work out what the opponent takes in return and who attacks next.

| Attacker | When to choose it |
|---|---|
| Mega Excadrill ex (340 HP) | Default attacker. Maximum Drilling aims for 330 with three Metal plus two extra Energy, including Psychic, without discarding. This covers an unmodified 320 HP Dragapult ex or 300 HP Mega Kangaskhan ex. |
| Mega Gardevoir ex (360 HP) | Late-game closer. Mega Symphonia costs one Psychic and scales by 50 per Psychic Energy across the board. Six gives 300 and eight gives 400 before modifiers. |
| Steven's Metagross ex | Metal Stomp for 200 to clean up damaged targets or exposed two-Prize Pokémon. Check remaining HP first. |
| Lillie's Clefairy ex | Fairy Zone opens a Psychic weakness route against Dragons. |
| Heatran | Single-Prize attacker against Crustle and other walls. Count Metal Energy needed for Steel Burst and plan how to replace it. |

## Opening

**Prefer going second.** Turn numbers here count our own turns.

1. **Build the board.** Use Team Rocket's Petrel for Precious Trolley when
   needed. Buddy-Buddy Poffin can find pairs from the Beldum, Drilbur and
   Ralts lines. Aim for two Steven's Beldum, Drilbur, Ralts and Genesect ex
   across Active and Bench, preserving a spot for Latias ex, Clefairy or
   Heatran. With Drilbur Active and no Trolley, consider Call for Family
   for two Basics. Lillie's Determination can draw eight with all six
   Prizes left. Choose between it and Petrel for the turn's Supporter.
2. **Start X-Boot.** Use Genesect ex's Metallic Signal to find up to two Metal
   Evolutions, typically Steven's Metagross ex and Mega Excadrill ex. Pair
   Metagross with Rare Candy from hand or Petrel. Evolve Drilbur before
   trying to target it with X-Boot. Accelerate Metal and Psychic Energy.
   Choose between Undermine for 90 and milling two cards, Overflowing Wishes
   to develop the Bench, or Maximum Drilling when fully powered.

Genesect's Metal search cannot find Kirlia or Mega Gardevoir ex.
Plan the Psychic evolution line separately.

## Key sequences

- **Overflowing Wishes into dual threats.** With five Benched Pokémon and
  enough Basic Psychic Energy in deck, attach one to each, including Metal
  Pokémon. Five extra Psychic add 250 to Mega Symphonia and can also supply
  the extra Energy on Excadrill.
- **Double X-Boot.** With two Metagross available, plan for up to two Metal
  and two Psychic each turn. Use Energy Recycler to return up to five Basic
  Energy before accelerating. Count actual attachments and the manual
  attachment before promising another full attack.
- **Petrel toolbox.** Search for Rare Candy, Recycler or Jamming Tower as
  needed. A fetched Judge or Boss's Orders must wait for a later Supporter
  opportunity. Plan gust and disruption a turn ahead.
- **Basic pivot.** With Latias ex's Skyliner available, promote a Basic
  after a knockout, power the next attacker, then retreat for free.
  Skyliner does not rescue a stranded Evolution.

## Matchup notes

| Opponent | Owner's plan |
|---|---|
| Dragapult ex | Use Fairy Zone with Clefairy or Gardevoir. Four Psychic can reach 400 after Weakness. Excadrill can reach 330. Protect small Basics from Phantom Dive spread. |
| Basic Box / Mega Kangaskhan ex | Set up Excadrill for a three-Prize knockout. Account for coin flips, Weakness and Tools before assuming survival. |
| Grass / Crustle | Use Metal resistance where applicable. Keep Heatran and Jamming Tower available. Three Metal aim for 150. Check actual HP and modifiers before committing. |
| Fire / Blaziken | Favor Gardevoir and limit exposed Fire-weak Metal Pokémon. |
| N's Zoroark ex / Darkness | Favor Excadrill. Consider skipping the Psychic line and minimize vulnerable gust targets. |
| Slowking SCR 58 | Judge can disrupt Seek Inspiration setup. Trade with Heatran or Metagross to limit three-Prize exposure. |

## Traps to check before ending a turn

- Use Switch to free a stranded Evolution or bring up a ready attacker. Budget four retreat
  Energy for Excadrill and three for Metagross before promoting or evolving.
- Count the opponent's 2 + 3 + 1 Prize path. Avoid a second exposed Mega
  unless it can survive or trade immediately. Bench Latias, Genesect,
  Clefairy and Heatran only when their value justifies the target.
- Reserve Night Stretcher for Heatran against Crustle, Clefairy against
  Dragons or a missing Evolution piece. Check remaining deck resources
  before using either Recycler.
- Time Jamming Tower for the attack turn. It suppresses Hero's Cape while
  in play. Replacing the Stadium can restore the Tool's HP bonus.

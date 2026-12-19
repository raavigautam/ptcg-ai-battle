# Big-body battery training data feasibility

Railway eval-runs completed with exit 0. Private aggregate at
`runs/20261219-081530_61bf5748-8858-4f/logs/battery-audit.json`.

Kaggle daily episodes covered 75 dates from Sep 29 to Dec 18, 2026.
131,979 unique completed matches were usable. 124 incomplete episodes and
two JSON failures were excluded. The unit below is one player's deck per
match. Groups overlap. IDs follow the validated [deck](../decks/big-body-battery.md).

| Cards required | Matches | Wins | Teams | Non-forced decisions |
|---|---:|---:|---:|---:|
| Mega Excadrill ex (1406) | 42,399 | 19,192 (45.3%) | 64 | 7,668,355 |
| Steven's Metagross ex (641) with Excadrill | 56 | 16 (28.6%) | 1 | 9,153 |
| Mega Gardevoir ex (747) | 0 | — | 0 | 0 |

All Metagross observations included Excadrill. No triple, exact list or
54-card match appeared. Maximum overlap among decks containing a core card
was 40/60 including Energy. These counts apply to mapped IDs in this sample.

The pair won 43/134 individual games. Its match results included Dragapult ex
9/20, Crustle 0/3, Mega Kangaskhan ex 0/3 and Mega Lopunny ex 1/1.
One team's choices and small samples prevent generalizing to the owner's list.
Of 9,153 decisions, 4,621 were main actions. Counts measure opportunities,
not correct labels. The newest sampled date had no pair examples.

Keep V11.3 frozen. First benchmark the existing policy on the exact deck
against fixed opponents with balanced seats. Track setup by turn two,
attacks, Prize trades, match wins and timeouts. Inspect 1,000 sampled
decisions from independent simulations before deciding whether to train.
Reserve separate seeds for evaluation. Public matches alone cannot test
the Gardevoir line. No training or simulated matches ran in this audit.

Scanning took 6,056 seconds and 29,732 CPU seconds (8.26 CPU hours).
At $0.000463 per vCPU minute this implies about $0.23 CPU only, excluding
memory, storage and network. Measure simulation throughput separately.

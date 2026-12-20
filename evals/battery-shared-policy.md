# V11.6 D — shared utility training

Railway eval-runs 20261220-072334_e68f4ec1-7756-46 on a5245c3, exit 0.
Six files uploaded privately, including logs/battery-utility.json,
logs/battery-validation.json and logs/battery-targets.jsonl.
V11.5 submission 60139876 supplied 14 public matches. Excluded the
reviewed match. Of 340 sampled decisions, 23 had fewer than four complete
worlds and six had one choice. Retained 179 MAIN and 132 other decisions.
Fit on 234 decisions in 11 matches. Held out 77 decisions in three matches
(131233604, 131234894, 131238447).

| Metric | Expert | Trained prior |
|---|---:|---:|
| Highest simulated utility, ties allowed | 29/77 | 27/77 |
| Mean loss relative to best simulated choice | 0.06913 | 0.08016 |

Changed 48/77 choices. Mean absolute utility error was 0.13870. Keep
the expert. These are noisy screen labels under frozen continuations,
not independently confirmed improvements or game outcomes. Test within-root
utility differences and retention of the expert on ambiguous moves next.
Use new held-out matches before promotion.

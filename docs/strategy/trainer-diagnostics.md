# Trainer Desk decision criteria

Keep V11.3 frozen. The release question is whether search improves match score
against fixed opponents under paired seeds and swapped seats. Follow the existing
evaluation gates. Independent ladder snapshots describe performance, and cannot
answer that causal question. Display public completed matches, W/L/D, Wilson
95% intervals for win proportion, exclusions and runtime failures. Inspect
any incomplete agent status before attributing a loss to strategy.

Measure attack availability passes in both losses and wins, zero prizes and
deck-outs per saved loss. Count games once per signal. Compare against the
previous snapshot and inspect legal options and the next reply before judging.
A saved game is not a match. Missing forecasts remain unknown. Keep model
reruns separate, including sample source and time horizon. Assess calibration
against zero average forecast error on held-out comparable positions. Search
selection bias and unseen draw sensitivity need independent paired experiments.

Default to the reviewed Dec 19 snapshot. Other ladder runs have their own
scorecard. Never add overlapping downloads. A review records a hypothesis,
not a verified counterfactual or a training label.

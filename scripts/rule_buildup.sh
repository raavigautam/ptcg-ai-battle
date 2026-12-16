#!/usr/bin/env bash
# Build-up A/B for v3's switchable rules (AGENT_OFF in agent/main.py, test-only).
# Plays agent vs agents/v2 with every rule off, then with each rule on by itself, then
# with all on. A rule is worth keeping only if switching it on alone doesn't lose to v2.
#   N=2000 ./scripts/rule_buildup.sh            (on Railway: --workers 0 uses all CPUs)
#   RULES="judge stretcher" ./scripts/rule_buildup.sh
#   AGENT=/tmp/v3deck ./scripts/rule_buildup.sh  (a folder with main.py + deck.csv, e.g. another deck)
#   SET="xboot_type paid_retreat low_deck crustle_keep" ./scripts/rule_buildup.sh
#   SET="seen_wall keep_nonex recycler_type attack_lock" ./scripts/rule_buildup.sh   (v6)
#     (only these rules are switched; every other rule stays on: v5's fixes on top of v4.1)
set -euo pipefail
cd "$(dirname "$0")/.."
ALL="${SET:-kanga_pivot kanga_promote retreat_ko lock fez_ko keep judge gross_promote spread_bench stretcher mega_pivot excadrill psychic_ko engine_first priority_fix active_first drilling xboot_type paid_retreat low_deck crustle_keep seen_wall keep_nonex recycler_type attack_lock}"
RULES="${RULES:-$ALL}"
N="${N:-2000}"
OPP="${OPP:-agents/v2}"
AGENT="${AGENT:-agents/v8}"  # v9: agent/ has no rule switches (docs/strategy/v9.md)
play() { python tools/run_matches.py "$AGENT" "$OPP" -n "$N" --workers 0 --replays none; }

all_off=$(echo $ALL | tr ' ' ,)
echo "== ON: none (AGENT_OFF=$all_off)"
AGENT_OFF=$all_off play
for r in $RULES; do
  off=$(for x in $ALL; do if [ "$x" != "$r" ]; then echo -n "$x,"; fi; done)
  echo "== ON: $r"
  AGENT_OFF=${off%,} play
done
echo "== ON: all"
AGENT_OFF= play

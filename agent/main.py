"""PTCG agent entry point.

Placeholder until the official sample is copied in. After running
scripts/download_data.sh, replace this file with the sample main.py from data/
(it defines the exact function signature and observation format the cabt engine
calls), then move strategy logic into separate modules under agent/.
"""

import random


def agent(observation, configuration=None):
    """Return one of the legal actions offered by the engine.

    The engine only ever offers legal moves, so picking at random is a valid
    (if weak) baseline. Field names below are placeholders; match them to the
    sample agent once it's downloaded.
    """
    legal = observation.get("legal_actions") if isinstance(observation, dict) else None
    if not legal:
        return 0
    return random.choice(range(len(legal)))

"""Root-only Battery utility regression. Rollout policy stays frozen."""

import json
from pathlib import Path

path = Path(__file__).with_name("battery-utility.json")
model = json.loads(path.read_text()) if path.is_file() else None


def encode(obs, choices, features):
    state, options = features.features(obs)
    turn = min(1, obs["current"]["turn"] / 12)
    rows = []
    for choice in choices:
        pooled = [
            sum(options[i][k] for i in choice) / max(1, len(choice))
            for k in range(len(options[0]))
        ]
        rows.append([1.0, len(choice), *state, *pooled, *(turn * x for x in pooled)])
    return rows


def predict(rows, weights):
    return [
        min(1.0, max(0.0, sum(x * w for x, w in zip(row, weights, strict=True))))
        for row in rows
    ]


def propose(obs, default, ranking, search, features):
    from types import SimpleNamespace

    choices = search.candidates(obs, SimpleNamespace(ranking=ranking), default)
    for route in search.release_search.winning_routes(obs, search.v11_features.cards):
        if route not in choices:
            choices.append(route)
    if len(choices) < 2:
        return default, None
    scores = predict(encode(obs, choices, features), model["weights"])
    best = max(range(len(scores)), key=scores.__getitem__)
    return choices[best], {"choices": choices, "utility": scores}

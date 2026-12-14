"""Probe the engine's forward model (cg.api.search_begin / search_step) for a search pilot.

Plays a few games and, at some decisions, starts a search from the observation with the
hidden cards (our deck and prizes, the opponent's deck, prizes and hand) filled in from the
known deck lists. Prints to the run log: time per step and per whole-turn rollout, whether
the same guesses give the same result (determinism), whether new guesses change it, whether
every root option can be branched from one state, and whether the live game is untouched.

  python tools/search_probe.py [--games 3]

Needs data/ (runs on Railway). How the API is called is in docs/game-rules.md (Lookahead).
"""

import argparse
import json
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import run_matches


def guesses(obs, decks, rng):
    """Fill hidden zones from the known deck lists: cards not visible to us, shuffled."""
    cur = obs["current"]
    me = cur["yourIndex"]

    def visible(p):
        pl = cur["players"][p]
        ids = [c["id"] for c in pl["discard"]]
        for mon in [*pl["active"], *pl["bench"]]:
            if mon:
                ids += [mon["id"]] + [c["id"] for c in mon["energyCards"] + mon["tools"] + mon["preEvolution"]]
        ids += [c["id"] for c in pl["prize"] if c]
        if p == me:
            ids += [c["id"] for c in pl["hand"] or []]
        ids += [c["id"] for c in cur.get("stadium") or [] if c.get("playerIndex") == p]
        return ids

    def unseen(p):
        left = list(decks[p])
        for i in visible(p):
            if i in left:
                left.remove(i)
        rng.shuffle(left)
        return left

    mine, opp = unseen(me), unseen(1 - me)
    mp, op = cur["players"][me], cur["players"][1 - me]
    n_mp = sum(1 for c in mp["prize"] if c is None)
    n_op = sum(1 for c in op["prize"] if c is None)
    your_prize, mine = mine[:n_mp], mine[n_mp:]
    opp_hand, opp = opp[: op["handCount"]], opp[op["handCount"]:]
    opp_prize, opp = opp[:n_op], opp[n_op:]
    opp_deck = opp[: op["deckCount"]]
    your_deck = mine[: mp["deckCount"]]
    return your_deck, your_prize, opp_deck, opp_prize, opp_hand


def experiments(game, api, games):
    import random

    print("== 3/4. experiments")
    rng = random.Random(1)
    deck = list(run_matches.STARTER_DECK)
    decks = [deck, deck]
    for g in range(games):
        obs, start = game.battle_start(deck, deck, False)
        if obs is None:
            print(f"  battle_start failed: {start}")
            return
        tried = 0
        try:
            while obs["current"]["result"] < 0:
                sel = obs["select"]
                if obs["current"]["turn"] >= 3 and len(sel["option"]) >= 3 and tried < 6:
                    tried += 1
                    try:
                        probe_one(api, obs, decks, rng, show=(g == 0 and tried == 1))
                    except Exception:  # noqa: BLE001 - probe
                        print(traceback.format_exc()[-1500:])
                obs = game.battle_select(list(range(sel["maxCount"])))
            print(f"  game {g}: live game finished normally after searches, result={obs['current']['result']}")
        except Exception:  # noqa: BLE001 - probe
            print(traceback.format_exc()[-1500:])
        finally:
            game.battle_finish()


def rollout(api, root_obs_cls, guess, policy, max_steps=200):
    """Begin a search from the observation and play `policy` until our turn ends."""
    st = api.search_begin(root_obs_cls, *guess, [])
    me = root_obs_cls.current.yourIndex
    turn = root_obs_cls.current.turn
    path, times = [], []
    for _ in range(max_steps):
        o = st.observation
        if o.current.result >= 0 or o.select is None or o.current.turn != turn:
            break
        choice = policy(o)
        t0 = time.perf_counter()
        st = api.search_step(st.searchId, choice)
        times.append(time.perf_counter() - t0)
        path.append(choice)
    o = st.observation
    return o, path, times, me


def summary(o, me):
    c = o.current
    pl = c.players
    return (c.turn, c.result, [len([x for x in p.prize]) for p in pl],
            [(m.id, m.hp) for p in pl for m in [*p.active, *p.bench] if m])


def probe_one(api, obs, decks, rng, show):
    obs_cls = api.to_observation_class(obs)
    live_before = json.dumps(obs, sort_keys=True, default=str)
    guess = guesses(obs, decks, rng)
    t0 = time.perf_counter()
    o, path, times, me = rollout(api, obs_cls, guess, lambda o: list(range(o.select.maxCount)))
    total = time.perf_counter() - t0
    if show:
        print(f"  guess sizes: {[len(x) for x in guess]}")
        print(f"  end of rollout: turn {o.current.turn}, select={o.select and (o.select.type, o.select.context)}")
    mean = sum(times) / len(times) * 1000 if times else 0
    print(f"  rollout: {len(path)} steps, whole turn {total * 1000:.2f} ms, step mean {mean:.3f} ms"
          f" max {max(times, default=0) * 1000:.3f} ms")
    # determinism: same guesses, same moves -> same end state?
    o2, path2, _, _ = rollout(api, obs_cls, guess, lambda o: list(range(o.select.maxCount)))
    print(f"  same guesses twice -> same end: {summary(o, me) == summary(o2, me)} (steps {len(path)}/{len(path2)})")
    # different guesses (another shuffle) -> does the result change?
    o3, _, _, _ = rollout(api, obs_cls, guesses(obs, decks, rng), lambda o: list(range(o.select.maxCount)))
    print(f"  new guesses -> same end: {summary(o, me) == summary(o3, me)}")
    # branching: one search per root option, release each
    t0 = time.perf_counter()
    root = api.search_begin(obs_cls, *guess, [])
    kids = []
    for i in range(len(root.observation.select.option)):
        if root.observation.select.minCount <= 1:
            try:
                kids.append(api.search_step(root.searchId, [i]))
            except ValueError as e:
                print(f"  option {i} refused: {e}")
    print(f"  branch all {len(root.observation.select.option)} root options from one state:"
          f" {len(kids)} ok in {(time.perf_counter() - t0) * 1000:.2f} ms")
    api.search_end()
    print(f"  live observation unchanged: {json.dumps(obs, sort_keys=True, default=str) == live_before}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--games", type=int, default=3)
    args = ap.parse_args()
    game = run_matches.load_engine()
    from cg import api

    experiments(game, api, args.games)
    print("== probe done")


if __name__ == "__main__":
    main()

"""Build the isolated V11.4 submission folder without changing either benchmark arm."""

import shutil
from pathlib import Path

import battery_challenge
import battery_pilot


def search_source(source):
    """Fail the build on any mismatch with the frozen V11.3 search."""
    changes = [
        ("import json", "import json\nimport release_search"),
        (
            "if why is None and len(cands) < 2:",
            """if why is None and v11_features is not None:
            for route in release_search.winning_routes(obs, v11_features.cards):
                if route not in cands:
                    cands.append(route)
        if why is None and len(cands) < 2:""",
        ),
        (
            "return _run(obs, ctx, cands, t0, t_end, rng, info)",
            "return release_search.confirm(_run, obs, ctx, cands, t0, t_end, rng, info)",
        ),
        (
            "s = _Search(obs, ctx, t_end)",
            """s = _Search(obs, ctx, t_end)
    fresh = info.get("confirmation") == "fresh"
    s.fresh = fresh
    s.rng = rng""",
        ),
        (
            "if t_end - time.perf_counter() >= MIN_WIDE_WORLDS",
            "if not fresh and t_end - time.perf_counter() >= MIN_WIDE_WORLDS",
        ),
        (
            "for j in order:\n                if j in refused:",
            """if fresh:
                if len(kept) % 2:
                    order.reverse()
                reply_seed = rng.getrandbits(128)
            for j in order:
                if fresh:
                    s.rng = random.Random(reply_seed)
                if j in refused:""",
        ),
        (
            "live = [j for j in range(len(cands)) if j not in refused]",
            """if fresh and (cut or refused or len(got) != 2):
            break
        live = [j for j in range(len(cands)) if j not in refused]""",
        ),
        (
            'self.stats["reply_generic"] += 1',
            """self.stats["reply_generic"] += 1
                if self.fresh:
                    raise OutOfTime""",
        ),
        ("self._check_time(GRACE_S)", "self._check_time()"),
        (
            "return self.score(st), missed",
            """win, pred = self.score(st)
        self.last_reply_leaf = _to_dict(st.observation)
        return (win, pred), missed""",
        ),
        (
            "key = None\n        if res",
            """key = None
        boundary = _to_dict(o)
        if res""",
        ),
        (
            "out = self.score(st)\n        else:",
            """win, pred = self.score(st)
            out = win, self.split(pred, boundary, boundary)
        else:""",
        ),
        (
            'outs.append(("greedy", greedy))',
            """outs.append(("greedy", (greedy[0], self.split(greedy[1], boundary, self.last_reply_leaf))))""",
        ),
        (
            'outs.append(("goal", self.reply(st, "goal")[0]))',
            """outs.append(("goal", self.measured_reply(st, "goal", boundary)))""",
        ),
        (
            'outs.append(("sampled", self.reply(st, "sampled")[0]))',
            """outs.append(("sampled", self.measured_reply(st, "sampled", boundary)))""",
        ),
        (
            'self.stats[f"worst_{kind}"] += 1',
            """self.stats[f"worst_{kind}"] += 1
            win, pred = out
            pred = dict(pred)
            for name, (_, details) in outs:
                if "reply_turn_prizes" in details:
                    pred[name + "_reply_prizes"] = details["reply_turn_prizes"]
            out = win, pred""",
        ),
        (
            "    def reply(self, st, mode: str)",
            """    def split(self, pred, boundary, leaf):
        if turn_player(self.obs["current"]) != self.me:
            return pred
        return release_search.split_prizes(pred, self.obs, boundary, leaf, self.me)

    def measured_reply(self, st, mode, boundary):
        (win, pred), _ = self.reply(st, mode)
        return win, self.split(pred, boundary, self.last_reply_leaf)

    def reply(self, st, mode: str)""",
        ),
        (
            'info["default_prediction"] = _avg',
            """info["turn_metrics"] = {k:v for k,v in info["prediction"].items()
                            if k.endswith("_prizes") or k == "turn_prizes"}
    info["default_prediction"] = _avg""",
        ),
    ]
    for before, after in changes:
        if source.count(before) != 1:
            raise ValueError(f"Unexpected search source at {before}")
        source = source.replace(before, after)
    compile(source, "turn_search.py", "exec")
    return source


def stage(folder):
    battery_pilot.prepare(folder, False)
    battery_challenge.install(folder, {"spread": 1078, "damage": 1079})
    shutil.copyfile("agents/battery/release_search.py", folder / "release_search.py")
    path = folder / "turn_search.py"
    path.write_text(search_source(path.read_text()))


if __name__ == "__main__":
    stage(Path("dist/battery-playbook"))

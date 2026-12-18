"""Interactive page for tools/model_replay.py's output: what the agent predicted vs what happened.

    python tools/model_replay_view.py logs/model_replay/<name>.jsonl [-o reports/artifacts/model_replay/<name>.html]

One self-contained HTML file (no network, no libraries): calibration of the chain's win and knockout
predictions (click a bin to select its turns), predicted vs actual prizes, reply prizes and damage
(drag to select), a match explorer (each game's predicted win chance and knockout chance turn by turn
against what happened; click a turn to see its decisions: the move played, the policy's pick, the
re-run's pick and the whole-turn search's candidates with their mean win chance), and a table of the
biggest misses. Numbers and move kinds only: no card names, so the page carries no licensed data.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

OPTION = {0: "number", 1: "yes", 2: "no", 3: "card", 4: "tool", 5: "energy card", 6: "energy", 7: "play",
          8: "attach", 9: "evolve", 10: "ability", 11: "discard", 12: "retreat", 13: "attack", 14: "end turn",
          15: "skill", 16: "condition"}
CONTEXT = {0: "main", 1: "setup active", 2: "setup bench", 3: "switch", 4: "to active", 5: "to bench",
           7: "to hand", 8: "discard", 22: "attach to", 21: "attach from", 35: "attack", 41: "go first",
           42: "mulligan", 43: "activate"}
# Card art is not embedded: the replay viewer Kaggle links to asks not to reprint its images, so each
# match links to Kaggle's own episode viewer instead.
COMPETITION = "the-pokemon-company-ptcg-ai-battle-challenge-playground"
KEEP_TS = ("cands", "means", "chosen", "changed", "worlds", "diff", "se", "errors", "skipped", "budget", "ms")


def compact(r: dict) -> dict:
    ts = r.get("turn_search") or {}
    pred = r.get("prediction") or {}
    act = r.get("actual") or {}
    return {
        "e": r.get("episode"), "g": r.get("game"), "t": r.get("turn"), "w": int(bool(r.get("won"))),
        "mw": int(bool(r.get("match_won"))), "c": r.get("context"), "m": int(bool(r.get("multi"))),
        "p": r.get("played"), "n": r.get("now"), "pt": r.get("policy_top"),
        "sn": int(bool(r.get("same_now"))), "sp": int(bool(r.get("same_policy"))),
        "ty": r.get("opt_types"), "r": (r.get("reason") or "")[:90], "x": r.get("secs"),
        "f": int(bool(r.get("turn_first_main"))),
        "pr": {k: round(float(v), 3) for k, v in pred.items() if isinstance(v, (int, float))},
        "a": {k: act.get(k) for k in ("prizes_taken", "prizes_lost", "reply_prizes", "damage", "kos", "own_kos",
                                      "attacked", "retreated", "reply_damage", "gust_no_attack", "switch_dead",
                                      "bench_empty_end") if k in act},
        "ts": {k: ts[k] for k in KEEP_TS if k in ts},
    }


def build(path: str) -> str:
    with open(path) as fh:
        recs = [json.loads(x) for x in fh if x.strip()]
    data = {"source": Path(path).name, "competition": COMPETITION, "option": OPTION, "context": CONTEXT, "d": [compact(r) for r in recs]}
    blob = json.dumps(data, separators=(",", ":")).replace("</", "<\\/")
    return TEMPLATE.replace("__DATA__", blob)


def load_data(path: str) -> dict:
    """The page's data from a model_replay .jsonl, or from a page this tool built earlier (its embedded JSON)."""
    if path.endswith(".html"):
        text = Path(path).read_text()
        i = text.index("const D=") + len("const D=")
        j = text.index(";\nconst $=", i)
        return json.loads(text[i:j])
    with open(path) as fh:
        recs = [json.loads(x) for x in fh if x.strip()]
    return {"source": Path(path).name, "competition": COMPETITION, "option": OPTION, "context": CONTEXT,
            "d": [compact(r) for r in recs]}


LOADER = """<script>
(async()=>{const src=document.getElementById("src"),pick=document.getElementById("dsPick");
 try{const m=await(await fetch("datasets.json",{cache:"no-store"})).json();const want=location.hash.slice(1);
  const ds=m.sets.find(x=>x.id===want)||m.sets.find(x=>x.id===m.default)||m.sets[0];
  for(const x of m.sets){const o=document.createElement("option");o.value=x.id;o.textContent=x.label;o.selected=x===ds;pick.appendChild(o)}
  pick.onchange=()=>{location.hash=pick.value};addEventListener("hashchange",()=>location.reload());
  src.textContent="loading "+ds.label+"…";const d=await(await fetch(ds.file)).json();d.source=ds.note||ds.label;window.__D=d;
  const s=document.createElement("script");s.src="lab.js";document.body.appendChild(s)}
 catch(e){src.textContent="could not load the data: "+e.message}})()
</script></body></html>"""


def lab(folder: str, add: str, ds_id: str, label: str, note: str = "") -> None:
    """A Trainer Lab that keeps every analysis: index.html + lab.js (the same page) + datasets.json + data/<id>.json.
    Adding a dataset writes its data file and its manifest entry (replacing one with the same id); the newest is
    the default. Publish the folder as one artifact so its link stays the same (docs/architecture.md 6.5)."""
    d = Path(folder)
    (d / "data").mkdir(parents=True, exist_ok=True)
    data = load_data(add)
    (d / "data" / f"{ds_id}.json").write_text(json.dumps(data, separators=(",", ":")))
    mpath = d / "datasets.json"
    m = json.loads(mpath.read_text()) if mpath.exists() else {"sets": []}
    m["sets"] = [x for x in m["sets"] if x["id"] != ds_id] + [
        {"id": ds_id, "label": label, "note": note or label, "file": f"data/{ds_id}.json", "decisions": len(data["d"])}]
    m["default"] = ds_id
    mpath.write_text(json.dumps(m, indent=1))
    head, script = TEMPLATE.split("<script>\nconst D=__DATA__;", 1)
    script = "const D=window.__D;" + script.rsplit("</script>", 1)[0]
    head = head.replace("<title>Trainer Lab · model vs match</title>", "<title>Trainer Lab</title>\n"
                        '<meta name="claude:search" content="Trainer Lab: a dashboard for debugging a card-game AI\'s '
                        "leaderboard matches. Pick a dataset, then compare the agent's forecasts with what happened, "
                        'browse fault cards, replay matches turn by turn and read the miss log. Dark stadium theme.">')
    head = head.replace('<small id="src"></small></div>', '<small id="src"></small>'
                        '<select id="dsPick" aria-label="dataset"></select></div>')
    head = head.replace("</style>", "#dsPick{margin-left:10px;font:inherit;color:var(--ink);background:var(--night2);"
                        "border:1px solid var(--faint);border-radius:8px;padding:6px 8px;min-height:36px}</style>")
    (d / "index.html").write_text(head + LOADER)
    (d / "lab.js").write_text(script)
    print(f"Trainer Lab in {d}: {[x['id'] for x in m['sets']]}, default {ds_id}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("jsonl", help="model_replay .jsonl (or, with --lab, a page this tool built)")
    ap.add_argument("-o", "--out", default="")
    ap.add_argument("--lab", default="", help="add the data to the multi-dataset Trainer Lab in this folder")
    ap.add_argument("--id", default="", help="--lab: dataset id (letters, digits, hyphens)")
    ap.add_argument("--label", default="", help="--lab: name shown in the picker")
    ap.add_argument("--note", default="", help="--lab: line shown next to the title")
    args = ap.parse_args()
    if args.lab:
        lab(args.lab, args.jsonl, args.id or Path(args.jsonl).stem, args.label or args.id, args.note)
        return 0
    out = Path(args.out or ROOT / "reports" / "artifacts" / "model_replay" / f"{Path(args.jsonl).stem}.html")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(build(args.jsonl))
    print(f"Wrote {out}")
    return 0


TEMPLATE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Trainer Lab · model vs match</title>
<style>
:root{
 --night:#0d1020;--night2:#151a33;--ink:#f4f1e8;--dim:#a3a8c3;--faint:#5b6186;
 --fire:#f08030;--water:#6890f0;--grass:#78c850;--light:#f8d030;--psy:#f85888;--fight:#c03028;--dark:#705848;--metal:#b8b8d0;--color:#a8a878;
 --card:#fdf7e3;--cardink:#1d1a14;--frame:#e9c84a;
 --disp:"Avenir Next Condensed","Arial Narrow","Roboto Condensed",system-ui,sans-serif;
 --body:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;--mono:ui-monospace,Menlo,Consolas,monospace}
*{box-sizing:border-box}
html,body{margin:0;color:var(--ink);font:14px/1.45 var(--body);background:var(--night)}
body{background:
 radial-gradient(1200px 600px at 85% -10%,rgba(104,144,240,.22),transparent 60%),
 radial-gradient(900px 500px at -10% 30%,rgba(248,88,136,.14),transparent 60%),
 radial-gradient(800px 600px at 50% 120%,rgba(248,208,48,.10),transparent 60%),var(--night);min-height:100vh}
button{font:inherit;color:inherit}
.wrap{max-width:1280px;margin:0 auto;padding:0 20px 80px}
/* ---------- top bar */
.top{position:sticky;top:0;z-index:20;backdrop-filter:blur(10px);background:rgba(13,16,32,.78);border-bottom:1px solid rgba(255,255,255,.06)}
.top .wrap{display:flex;gap:16px;align-items:center;flex-wrap:wrap;padding-top:10px;padding-bottom:10px}
.brand{display:flex;align-items:center;gap:10px;font:700 18px/1 var(--disp);letter-spacing:.06em;text-transform:uppercase}
.orbs{display:flex;gap:3px}.orbs i{width:10px;height:10px;border-radius:50%;display:block;box-shadow:0 0 8px currentColor;background:currentColor}
.brand small{font:500 11px var(--mono);color:var(--dim);letter-spacing:0;text-transform:none}
.switch{display:inline-flex;background:rgba(255,255,255,.06);border-radius:999px;padding:3px}
.switch button{border:0;background:none;padding:5px 14px;border-radius:999px;cursor:pointer;color:var(--dim);font-size:12px;font-weight:600}
.switch button.on{background:var(--ink);color:var(--night)}
.turnf{display:flex;align-items:center;gap:8px;font-size:12px;color:var(--dim)}
input[type=range]{accent-color:var(--light);width:110px}
.focus{display:none;align-items:center;gap:8px;padding:4px 6px 4px 12px;border-radius:999px;background:var(--psy);color:#fff;font-size:12px;font-weight:600}
.focus.show{display:inline-flex}.focus button{border:0;background:rgba(0,0,0,.25);border-radius:50%;width:20px;height:20px;cursor:pointer}
/* ---------- section titles */
.sec{margin-top:34px}
.kicker{font:700 11px var(--mono);letter-spacing:.2em;text-transform:uppercase;color:var(--light)}
.sec h2{font:700 28px/1.1 var(--disp);margin:4px 0 4px;letter-spacing:.01em}
.sec .lede{color:var(--dim);max-width:720px;margin:0 0 14px}
/* ---------- coach's read */
.read{display:grid;grid-template-columns:1.35fr 1fr;gap:22px;align-items:stretch;margin-top:26px}
@media(max-width:900px){.read{grid-template-columns:1fr}}
.verdict{font:600 clamp(22px,3vw,36px)/1.15 var(--disp);letter-spacing:.005em}
.verdict b{color:var(--light)}.verdict em{font-style:normal;color:var(--water)}.verdict u{text-decoration:none;color:var(--psy)}
.verdict-sub{color:var(--dim);margin-top:12px;font-size:13px}
.badges{display:flex;gap:10px;margin-top:16px;flex-wrap:wrap}
.badge{display:flex;align-items:center;gap:10px;padding:8px 12px 8px 8px;border-radius:14px;background:rgba(255,255,255,.05);border:1px solid rgba(255,255,255,.07)}
.badge .hex{width:34px;height:38px;clip-path:polygon(50% 0,100% 25%,100% 75%,50% 100%,0 75%,0 25%);display:grid;place-items:center;font:700 11px var(--mono);color:#111}
.badge .t{font-size:11px;color:var(--dim);line-height:1.2}.badge .t b{display:block;color:var(--ink);font-size:15px}
/* trainer card */
.tcard{background:linear-gradient(135deg,#fff8dc,#f3e5b3 60%,#fff2c6);color:var(--cardink);border-radius:18px;padding:12px;
 border:7px solid var(--frame);box-shadow:0 20px 50px rgba(0,0,0,.45),inset 0 0 0 2px rgba(0,0,0,.08);position:relative;overflow:hidden}
.tcard::after{content:"";position:absolute;inset:0;background:linear-gradient(115deg,transparent 35%,rgba(255,255,255,.55) 48%,transparent 60%);
 transform:translateX(-120%);animation:sheen 6s ease-in-out infinite;pointer-events:none}
@keyframes sheen{0%,70%{transform:translateX(-120%)}100%{transform:translateX(120%)}}
.tcard .hd{display:flex;justify-content:space-between;align-items:baseline;font:700 18px var(--disp)}
.tcard .hd span{font:700 12px var(--mono)}
.tcard .art{height:70px;border-radius:8px;margin:6px 0 10px;background:
 radial-gradient(circle at 20% 60%,rgba(248,208,48,.9) 0 10px,transparent 11px),
 radial-gradient(circle at 45% 40%,rgba(104,144,240,.9) 0 14px,transparent 15px),
 radial-gradient(circle at 75% 65%,rgba(248,88,136,.9) 0 12px,transparent 13px),
 linear-gradient(180deg,#273069,#121633);border:2px solid #c9a93a;display:grid;place-items:center;color:#fff;font:600 11px var(--mono);letter-spacing:.15em}
.sense{display:grid;grid-template-columns:96px 1fr 48px;align-items:center;gap:8px;margin:7px 0;font-size:12px}
.sense .nm{font-weight:700}.hp{height:12px;border-radius:999px;background:#d9cfae;overflow:hidden;border:1px solid rgba(0,0,0,.15)}
.hp i{display:block;height:100%;border-radius:999px;transition:width .5s}
.sense .v{font:700 12px var(--mono);text-align:right}
.tcard .ft{border-top:1px solid rgba(0,0,0,.15);margin-top:8px;padding-top:6px;font-size:11px;color:#5a5240;font-style:italic}
/* ---------- fault hand */
.hand{display:flex;gap:0;overflow-x:auto;padding:30px 40px 40px 24px;scroll-snap-type:x mandatory}
.fc{flex:0 0 210px;margin-right:-26px;scroll-snap-align:start;cursor:pointer;transition:transform .2s,margin .2s;transform-origin:50% 120%;position:relative}
.fc:hover{transform:translateY(-16px) rotate(0)!important;z-index:5;margin-right:6px}
.fc.on{transform:translateY(-22px) rotate(0)!important;z-index:6;margin-right:6px}
.fc .face{background:var(--card);color:var(--cardink);border-radius:14px;border:6px solid var(--t);padding:10px;height:290px;display:flex;flex-direction:column;
 box-shadow:0 14px 30px rgba(0,0,0,.5)}
.fc.on .face{box-shadow:0 0 0 3px #fff,0 0 28px var(--t)}
.fc .nm{display:flex;justify-content:space-between;align-items:start;gap:6px;font:700 15px/1.1 var(--disp)}
.fc .hpv{font:800 22px/1 var(--disp);color:var(--fight);white-space:nowrap}.fc .hpv small{font:700 9px var(--mono);color:#6b6252}
.fc .pic{height:74px;margin:8px 0;border-radius:6px;background:linear-gradient(160deg,var(--t),#1b1f3b);position:relative;overflow:hidden;border:2px solid rgba(0,0,0,.2)}
.fc .pic svg{position:absolute;inset:0;width:100%;height:100%}
.fc .atk{font-size:11.5px;line-height:1.35;flex:1}
.fc .atk b{display:flex;justify-content:space-between;font-size:12px;margin-bottom:2px}
.fc .wr{display:flex;justify-content:space-between;border-top:1px solid rgba(0,0,0,.15);padding-top:5px;font:600 10px var(--mono);color:#5a5240}
.fc .wr .lift{color:var(--fight)}
.energy{display:inline-block;width:14px;height:14px;border-radius:50%;background:var(--t);box-shadow:inset 0 -2px 0 rgba(0,0,0,.25);vertical-align:-2px}
/* ---------- instinct */
.instinct{display:grid;grid-template-columns:1fr 1fr;gap:18px}
@media(max-width:900px){.instinct{grid-template-columns:1fr}}
.pad{background:linear-gradient(180deg,rgba(255,255,255,.05),rgba(255,255,255,.02));border:1px solid rgba(255,255,255,.08);border-radius:20px;padding:16px;position:relative}
.pad h3{margin:0;font:700 16px var(--disp);letter-spacing:.02em}.pad .q{color:var(--dim);font-size:12px;margin-bottom:6px}
.etabs{display:flex;gap:6px;margin:6px 0 4px;flex-wrap:wrap}
.etab{display:flex;align-items:center;gap:6px;border:1px solid rgba(255,255,255,.1);background:none;border-radius:999px;padding:4px 10px 4px 5px;cursor:pointer;font-size:12px;color:var(--dim)}
.etab.on{color:var(--ink);border-color:var(--t);background:color-mix(in srgb,var(--t) 18%,transparent)}
svg{display:block;width:100%;height:auto;overflow:visible}
svg text{fill:var(--dim);font:10px var(--mono)}
/* ---------- battle */
.battle{display:grid;grid-template-columns:240px 1fr;gap:18px}
@media(max-width:900px){.battle{grid-template-columns:1fr}}
.roster{display:grid;grid-template-columns:repeat(auto-fill,minmax(62px,1fr));gap:8px;align-content:start;max-height:640px;overflow:auto;padding:4px}
.ball{aspect-ratio:1;border-radius:50%;cursor:pointer;position:relative;display:grid;place-items:center;font:700 10px var(--mono);color:#fff;
 background:linear-gradient(180deg,var(--top) 0 46%,#20243f 46% 54%,#e8e4d8 54%);border:2px solid #20243f;transition:transform .15s}
.ball::after{content:"";position:absolute;width:30%;height:30%;border-radius:50%;background:#f4f1e8;border:3px solid #20243f;top:35%;left:35%}
.ball span{position:absolute;bottom:-15px;font-size:9px;color:var(--dim);font-weight:500}
.ball:hover{transform:scale(1.08)}.ball.on{box-shadow:0 0 0 3px var(--light),0 0 18px var(--light)}
.rosterwrap{display:flex;flex-direction:column;gap:8px}
.rosterwrap input{background:rgba(255,255,255,.06);border:1px solid rgba(255,255,255,.1);color:var(--ink);border-radius:10px;padding:7px 10px;font:12px var(--mono)}
.mat{border-radius:22px;padding:16px;background:
 radial-gradient(ellipse at center,rgba(120,200,80,.10),transparent 70%),
 repeating-linear-gradient(90deg,rgba(255,255,255,.025) 0 1px,transparent 1px 60px),#121a2a;border:1px solid rgba(255,255,255,.08);position:relative}
.mat::before{content:"";position:absolute;left:50%;top:16px;bottom:16px;width:1px;background:rgba(255,255,255,.05)}
.gtabs{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:10px}
.gtab{border:1px solid rgba(255,255,255,.12);background:none;border-radius:10px;padding:5px 10px;cursor:pointer;font-size:12px}
.gtab.on{background:var(--ink);color:var(--night)}
.watch{margin-left:auto;display:inline-flex;align-items:center;gap:6px;padding:5px 12px;border-radius:10px;background:var(--light);color:#1d1a14;font-weight:700;font-size:12px;text-decoration:none}
.race{display:grid;grid-template-columns:70px 1fr;gap:6px 10px;align-items:center;margin:4px 0 10px;font:600 11px var(--mono);color:var(--dim)}
.prizes{display:flex;gap:5px}.prize{width:22px;height:30px;border-radius:4px;background:linear-gradient(135deg,#2c3a7a,#1a2150);border:2px solid #c9a93a;transition:transform .4s}
.prize.taken{transform:rotateY(180deg);background:#f4f1e8;border-color:var(--light);box-shadow:0 0 10px var(--light)}
.prize.lost{transform:rotateY(180deg);background:#f4f1e8;border-color:var(--psy);box-shadow:0 0 10px var(--psy)}
.track{display:flex;gap:8px;overflow-x:auto;padding:6px 2px 10px}
.tk{flex:0 0 74px;border-radius:12px;padding:8px 6px;background:rgba(255,255,255,.04);border:1px solid rgba(255,255,255,.07);cursor:pointer;text-align:center;transition:transform .15s,border-color .15s}
.tk:hover{transform:translateY(-3px);border-color:rgba(255,255,255,.25)}.tk.on{border-color:var(--light);background:rgba(248,208,48,.08)}
.tk.flag{box-shadow:inset 0 0 0 2px var(--psy)}
.tk .tn{font:700 10px var(--mono);color:var(--dim)}
.orb{width:46px;height:46px;border-radius:50%;margin:6px auto;position:relative;overflow:hidden;border:2px solid rgba(255,255,255,.2);background:#0b0e1c}
.orb i{position:absolute;left:0;right:0;bottom:0;background:linear-gradient(180deg,#ffe38a,var(--fire))}
.orb b{position:absolute;inset:0;display:grid;place-items:center;font:700 11px var(--mono);color:#fff;text-shadow:0 1px 2px #000}
.pips{display:flex;justify-content:center;gap:4px;min-height:14px}
.pip{width:12px;height:12px;border-radius:50%;border:2px solid var(--water)}
.pip.hit{background:var(--water);box-shadow:0 0 8px var(--water)}.pip.ok{border-color:var(--grass);background:var(--grass)}
.dmg{font:600 10px var(--mono);color:var(--dim);margin-top:3px}
.reply{display:flex;justify-content:center;gap:2px;margin-top:4px;min-height:8px}.reply i{width:8px;height:8px;background:var(--psy);border-radius:2px}
.stack{display:flex;gap:12px;overflow-x:auto;padding:10px 2px 6px}
.dc{flex:0 0 250px;background:var(--card);color:var(--cardink);border-radius:12px;border:5px solid var(--t);padding:9px;font-size:12px}
.dc .h{display:flex;justify-content:space-between;font:700 13px var(--disp);text-transform:capitalize}
.dc .h span{font:600 10px var(--mono);color:#6b6252}
.line{display:flex;justify-content:space-between;gap:6px;padding:3px 0;border-bottom:1px dashed rgba(0,0,0,.12)}
.line .k{font:700 10px var(--mono);color:#6b6252;text-transform:uppercase}
.line .ok{color:#2f7d32}.line .no{color:var(--fight)}
.cand{display:grid;grid-template-columns:1fr 60px 34px;gap:6px;align-items:center;font-size:11px;margin:3px 0}
.cand .bar{height:8px;border-radius:999px;background:#ddd2ad;overflow:hidden}.cand .bar i{display:block;height:100%;background:#8f8770}
.cand.ch .bar i{background:var(--fire)}.cand.ch{font-weight:700}
.why{font-size:10px;color:#6b6252;margin-top:6px;font-style:italic}
.empty{color:var(--dim);font-size:13px;padding:14px}
.turnhead{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-top:6px}
.chip{font:600 11px var(--mono);padding:3px 9px;border-radius:999px;background:rgba(255,255,255,.07)}
.chip.bad{background:rgba(248,88,136,.2);color:#ffc2d4}.chip.good{background:rgba(120,200,80,.2);color:#cdf3b6}
/* ---------- log */
.log{display:flex;flex-direction:column;gap:6px;max-height:480px;overflow:auto}
.row{display:grid;grid-template-columns:120px 70px 1fr 1fr 1fr 1fr;gap:10px;align-items:center;padding:8px 12px;border-radius:12px;background:rgba(255,255,255,.03);cursor:pointer;font-size:12px}
.row:hover{background:rgba(255,255,255,.08)}
.row .m{font:11px var(--mono);color:var(--dim)}
.mini{display:flex;align-items:center;gap:6px}.mini .bar{flex:1;height:6px;border-radius:999px;background:rgba(255,255,255,.08);position:relative}
.mini .bar i{position:absolute;top:-3px;width:3px;height:12px;border-radius:2px}
.sorts{display:flex;gap:6px;margin-bottom:8px;flex-wrap:wrap}
#tip{position:fixed;pointer-events:none;z-index:50;background:#fdf7e3;color:#1d1a14;border:3px solid var(--frame);border-radius:10px;padding:8px 10px;
 font-size:12px;max-width:300px;opacity:0;transition:opacity .12s;white-space:pre-line;box-shadow:0 10px 30px rgba(0,0,0,.5)}
.foot{color:var(--faint);font-size:11px;margin-top:40px}
kbd{font:600 10px var(--mono);border:1px solid var(--faint);border-radius:4px;padding:0 4px}
</style></head><body>
<div class="top"><div class="wrap">
 <div class="brand"><span class="orbs"><i style="color:var(--fire)"></i><i style="color:var(--water)"></i><i style="color:var(--grass)"></i><i style="color:var(--light)"></i></span>Trainer Lab <small id="src"></small></div>
 <div class="switch" id="fWon"><button data-v="all" class="on">All games</button><button data-v="lost">Losses</button><button data-v="won">Wins</button></div>
 <div class="turnf">turns 1–<b id="fTurnV"></b><input type="range" id="fTurn" min="1" value="40"></div>
 <div class="focus" id="focus"><span id="focusT"></span><button id="focusX" title="clear">✕</button></div>
</div></div>
<div class="wrap">
 <section class="read">
  <div><div class="kicker">Coach's read</div><div class="verdict" id="verdict"></div><div class="verdict-sub" id="verdictSub"></div><div class="badges" id="badges"></div></div>
  <div class="tcard"><div class="hd">Agent's instincts <span id="tcN"></span></div><div class="art">HOW WELL IT READS THE GAME</div><div id="senses"></div>
   <div class="ft">Bars fill when the agent's own forecast matches what happened. A full bar is a perfect read; an empty bar is a coin flip or worse.</div></div>
 </section>

 <section class="sec"><div class="kicker">Step 1 · pick a fault</div><h2>Your hand of faults</h2>
  <p class="lede">Each card is a pattern the agent shows in turns. The big number is how often it happened in losses; the lift says how much more often than in wins. Play a card to light up its turns everywhere below.</p>
  <div class="hand" id="hand"></div></section>

 <section class="sec"><div class="kicker">Step 2 · check the instincts</div><h2>Did it see it coming?</h2>
  <p class="lede">Left: when the agent said a chance was X, how often it happened. Right: every turn's forecast against the result. Click a bar, or drag a box, to focus those turns.</p>
  <div class="instinct">
   <div class="pad"><h3>Forecast vs reality</h3><div class="etabs" id="calTab"></div><svg id="cal" viewBox="0 0 440 280"></svg></div>
   <div class="pad"><h3>Every turn, one dot</h3><div class="etabs" id="scTab"></div><svg id="sc" viewBox="0 0 440 280"></svg></div>
  </div></section>

 <section class="sec"><div class="kicker">Step 3 · replay the battle</div><h2>The battle, turn by turn</h2>
  <p class="lede">Pick a match. The orb is the agent's win forecast at the start of the turn, the blue pip its knockout forecast (filled = knockout came), pink tiles the prizes their reply took. Pink outline = in your focus. Click a turn to open its decisions. <kbd>←</kbd> <kbd>→</kbd> step through turns.</p>
  <div class="battle">
   <div class="rosterwrap"><input id="epQ" placeholder="find a match…"><div class="roster" id="roster"></div></div>
   <div class="mat"><div class="gtabs" id="gtabs"></div>
    <div class="race"><span>US</span><div class="prizes" id="pz0"></div><span>THEM</span><div class="prizes" id="pz1"></div></div>
    <div class="track" id="track"></div><div id="turnInfo"></div><div class="stack" id="stack"></div></div>
  </div></section>

 <section class="sec"><div class="kicker">Step 4 · the miss log</div><h2>Where the read was most wrong</h2>
  <p class="lede">Turns ranked by the size of the miss. Each mini-bar: amber tick = forecast, white tick = what happened.</p>
  <div class="sorts etabs" id="sorts"></div><div class="log" id="log"></div></section>
 <div class="foot" id="foot"></div>
</div>
<div id="tip"></div>
<script>
const D=__DATA__;
const $=s=>document.querySelector(s),NS="http://www.w3.org/2000/svg";
const el=(t,a={},p)=>{const e=document.createElementNS(NS,t);for(const k in a)e.setAttribute(k,a[k]);if(p)p.appendChild(e);return e};
const fmt=(v,d=2)=>v==null||isNaN(v)?"–":(+v).toFixed(d), pc=v=>v==null||isNaN(v)?"–":Math.round(100*v)+"%";
const mean=xs=>xs.length?xs.reduce((a,b)=>a+b,0)/xs.length:NaN;
const brier=ps=>ps.length?mean(ps.map(([p,y])=>(p-y)**2)):NaN;
const OPT=D.option,CTX=D.context;
const T={fire:"var(--fire)",water:"var(--water)",grass:"var(--grass)",light:"var(--light)",psy:"var(--psy)",fight:"var(--fight)",dark:"var(--dark)",metal:"var(--metal)",color:"var(--color)"};
const CTX_T={0:T.fire,7:T.water,8:T.dark,3:T.grass,4:T.grass,5:T.grass,21:T.light,22:T.light,35:T.fight};
$("#src").textContent=D.source;
// ---------- data
const decsBy={},all=[];
for(const r of D.d){const k=r.e+"|"+r.g+"|"+r.t;(decsBy[k]=decsBy[k]||[]).push(r);
 if(r.f&&r.pr&&r.a&&Object.keys(r.a).length)all.push({k,e:r.e,g:r.g,t:r.t,w:r.w,mw:r.mw,pr:r.pr,a:r.a,ko:r.a.kos>0?1:0})}
const M={win:{n:"Win",t:T.light,p:t=>t.pr.win,y:t=>t.w,prob:1},ko:{n:"Knockout",t:T.water,p:t=>t.pr.ko,y:t=>t.ko,prob:1},
 prizes:{n:"Prizes",t:T.grass,p:t=>t.pr.prizes,y:t=>t.a.prizes_taken},reply_prizes:{n:"Their reply",t:T.psy,p:t=>t.pr.reply_prizes,y:t=>t.a.reply_prizes},
 damage:{n:"Damage",t:T.fire,p:t=>t.pr.damage,y:t=>t.a.damage}};
for(const t of all){t.err={};for(const k in M){const p=M[k].p(t),y=M[k].y(t);t.err[k]=p==null||y==null?null:Math.abs(p-y)}}
const S={won:"all",maxT:99,cal:"win",sc:"reply_prizes",focus:null,focusName:"",fault:null,ep:null,game:null,turn:null,sort:"ko",q:""};
const maxTurn=Math.max(1,...all.map(t=>t.t));S.maxT=maxTurn;$("#fTurn").max=maxTurn;$("#fTurn").value=maxTurn;$("#fTurnV").textContent=maxTurn;
const turns=()=>all.filter(t=>(S.won=="all"||(S.won=="won")==!!t.w)&&t.t<=S.maxT);
const decs=()=>D.d.filter(r=>(S.won=="all"||(S.won=="won")==!!r.w)&&(r.t??0)<=S.maxT);
const inFocus=t=>!S.focus||S.focus.has(t.k);
const tip=$("#tip");const showTip=(ev,s)=>{tip.textContent=s;tip.style.opacity=1;tip.style.left=Math.min(innerWidth-310,ev.clientX+16)+"px";tip.style.top=(ev.clientY+16)+"px"};const hideTip=()=>tip.style.opacity=0;
function setFocus(keys,name,fault=null){S.focus=keys&&keys.length?new Set(keys):null;S.focusName=name;S.fault=S.focus?fault:null;
 $("#focus").classList.toggle("show",!!S.focus);$("#focusT").textContent=S.focus?`${name} · ${S.focus.size} turns`:"";render()}
$("#focusX").onclick=()=>setFocus(null,"");
// ---------- faults
const FAULTS=[
 {id:"koMiss",n:"Phantom Knockout",t:T.water,f:t=>(t.pr.ko??0)>=.6&&!t.ko,txt:"Forecast a knockout (60%+) and none came.",fix:"KO layer is too sure: what blocked it? walls, energy, gust"},
 {id:"blind",n:"Blindside",t:T.psy,f:t=>(t.pr.reply_prizes??0)<.5&&(t.a.reply_prizes??0)>=2,txt:"Expected a quiet reply; they took 2+ prizes.",fix:"Their reply is under-read: move model or gust"},
 {id:"overconf",n:"False Dawn",t:T.light,f:t=>(t.pr.win??0)>=.7&&!t.w,txt:"Rated the game 70%+ won, then lost it.",fix:"Leaf value saturates: retrain or recalibrate"},
 {id:"noAtk",n:"Idle Turn",t:T.color,f:t=>t.t>=3&&!t.a.attacked,txt:"From turn 3 on, ended the turn without attacking.",fix:"Setup worth it? compare race next turn"},
 {id:"override",n:"Second Guess",t:T.fire,f:t=>(decsBy[t.k]||[]).some(r=>r.ts&&r.ts.changed)&&(t.a.reply_prizes??0)>=2,txt:"Search overrode the policy, then the reply took 2+ prizes.",fix:"Search's world sample or leaf misjudged"},
 {id:"wobble",n:"Coin Flip",t:T.metal,f:t=>(decsBy[t.k]||[]).some(r=>r.c==0&&!r.sn),txt:"Re-running the same position picks a different main move.",fix:"Near-ties: more worlds or a tie rule"},
 {id:"wasted",n:"Wasted Switch",t:T.grass,f:t=>t.a.switch_dead||t.a.gust_no_attack,txt:"Switched or gusted, then did not attack.",fix:"Gust/switch only on a reachable KO"},
 {id:"bare",n:"Empty Bench",t:T.dark,f:t=>t.a.bench_empty_end,txt:"Ended the turn with nothing on the bench.",fix:"One KO from losing: keep a backup"}];
function pokeArt(F,hits){const w=200,h=74;let s=`<svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="none">`;
 const b=Array(10).fill(0);for(const t of hits)b[Math.min(9,Math.floor((t.t-1)/Math.max(1,maxTurn)*10))]++;const m=Math.max(1,...b);
 b.forEach((v,i)=>{const bh=v/m*(h-16);s+=`<rect x="${8+i*18.5}" y="${h-6-bh}" width="13" height="${bh}" rx="3" fill="rgba(255,255,255,.85)"/>`});
 s+=`<text x="8" y="12" style="fill:rgba(255,255,255,.8);font:9px ui-monospace">when in the game →</text></svg>`;return s}
function hand(){const T0=turns(),L=T0.filter(t=>!t.w),W=T0.filter(t=>t.w);
 const cards=FAULTS.map(F=>{const hl=L.filter(F.f),hw=W.filter(F.f);const rl=hl.length/Math.max(1,L.length),rw=hw.length/Math.max(1,W.length);
  return {F,hl,hw,lift:rw>0?rl/rw:(rl>0?Infinity:0),rl,rw}}).sort((a,b)=>(b.lift===Infinity?99:b.lift)-(a.lift===Infinity?99:a.lift)||b.hl.length-a.hl.length);
 $("#hand").innerHTML=cards.map(({F,hl,hw,lift,rl,rw},i)=>`<div class="fc${S.fault==F.id?" on":""}" data-id="${F.id}" style="--t:${F.t};transform:rotate(${(i-cards.length/2)*1.6}deg)">
  <div class="face"><div class="nm">${F.n}<span class="hpv"><small>LOST</small> ${hl.length}</span></div>
  <div class="pic">${pokeArt(F,[...hl,...hw])}</div>
  <div class="atk"><b><span><span class="energy"></span> ${F.txt.split(".")[0]}</span></b>${F.fix}.</div>
  <div class="wr"><span>${pc(rl)} of lost turns · ${pc(rw)} of won</span><span class="lift">${lift===Infinity?"only in losses":"×"+fmt(lift,1)}</span></div></div></div>`).join("");
 document.querySelectorAll(".fc").forEach(c=>c.onclick=()=>{const F=FAULTS.find(x=>x.id==c.dataset.id);
  if(S.fault==F.id){setFocus(null,"");return}setFocus(turns().filter(F.f).map(t=>t.k),F.n,F.id)})}
// ---------- coach's read
function read(){const T0=turns(),L=T0.filter(t=>!t.w),W=T0.filter(t=>t.w),X=decs();
 if(!T0.length){$("#verdict").textContent="No forecasts under these filters.";return}
 const kp=mean(L.map(t=>t.pr.ko??0)),ka=mean(L.map(t=>t.ko)),rp=mean(L.map(t=>t.pr.reply_prizes??0)),ra=mean(L.filter(t=>t.a.reply_prizes!=null).map(t=>t.a.reply_prizes));
 const wl=mean(L.map(t=>t.pr.win??.5));
 $("#verdict").innerHTML=L.length?`In the games we lost, the agent still rated its chances <b>${pc(wl)}</b> on average. It expected a knockout on <b>${pc(kp)}</b> of turns and landed <em>${pc(ka)}</em>; it expected their reply to take <b>${fmt(rp,1)}</b> prizes and they took <u>${fmt(ra,1)}</u>.`:"No lost games under these filters.";
 $("#verdictSub").textContent=`${new Set(X.map(r=>r.e)).size} matches · ${X.length} decisions · ${L.length} turns in losses, ${W.length} in wins`;
 const sr=X.filter(r=>r.ts&&r.ts.means);
 const B=[["Re-run agrees",pc(mean(X.map(r=>r.sn))),T.grass,"same move as on Kaggle"],["Policy agrees",pc(mean(X.map(r=>r.sp))),T.water,"played = policy's pick"],
  ["Search overrides",pc(mean(sr.map(r=>r.ts.changed?1:0))),T.fire,`of ${sr.length} searched`],["Slowest move",fmt(Math.max(0,...X.map(r=>r.x||0)),1)+"s",T.metal,"re-run, full budget"]];
 $("#badges").innerHTML=B.map(([n,v,c,s])=>`<div class="badge"><div class="hex" style="background:${c}">${n.split(" ")[0].slice(0,3).toUpperCase()}</div><div class="t"><b>${v}</b>${n} · ${s}</div></div>`).join("");
 const sense=(n,c,score,txt)=>`<div class="sense"><span class="nm">${n}</span><div class="hp"><i style="width:${Math.max(2,100*Math.max(0,Math.min(1,score)))}%;background:${c}"></i></div><span class="v">${txt}</span></div>`;
 const bw=brier(T0.filter(t=>t.pr.win!=null).map(t=>[t.pr.win,t.w])),bk=brier(T0.filter(t=>t.pr.ko!=null).map(t=>[t.pr.ko,t.ko]));
 const mr=mean(T0.filter(t=>t.a.reply_prizes!=null&&t.pr.reply_prizes!=null).map(t=>Math.abs(t.pr.reply_prizes-t.a.reply_prizes)));
 const mp=mean(T0.filter(t=>t.pr.prizes!=null).map(t=>Math.abs(t.pr.prizes-(t.a.prizes_taken??0))));
 $("#senses").innerHTML=sense("Win sense",T.light,1-bw/.25,fmt(bw,3))+sense("KO sense",T.water,1-bk/.25,fmt(bk,3))+sense("Prize sense",T.grass,1-mp/1.5,"±"+fmt(mp,1))+sense("Reply sense",T.psy,1-mr/1.5,"±"+fmt(mr,1));
 $("#tcN").textContent=T0.length+" turns"}
// ---------- instinct charts
function etabs(id,keys,key,cb){$(id).innerHTML=keys.map(k=>`<button class="etab${S[key]==k?" on":""}" data-v="${k}" style="--t:${M[k].t}"><span class="energy" style="--t:${M[k].t}"></span>${M[k].n}</button>`).join("");
 $(id).querySelectorAll("button").forEach(b=>b.onclick=()=>{S[key]=b.dataset.v;cb()})}
function cal(){etabs("#calTab",["win","ko"],"cal",cal);const svg=$("#cal");svg.innerHTML="";const m=M[S.cal];
 const x0=40,y0=10,w=380,h=220,T0=turns().filter(t=>m.p(t)!=null);const bins=[...Array(10)].map(()=>[]);
 for(const t of T0)bins[Math.min(9,Math.floor(m.p(t)*10))].push(t);const nmax=Math.max(1,...bins.map(b=>b.length));
 [0,.25,.5,.75,1].forEach(v=>{el("line",{x1:x0,x2:x0+w,y1:y0+h-v*h,y2:y0+h-v*h,stroke:"rgba(255,255,255,.06)"},svg);el("text",{x:x0-6,y:y0+h-v*h+3,"text-anchor":"end"},svg).textContent=pc(v)});
 bins.forEach((b,i)=>{const bx=x0+i*w/10+4,bw=w/10-8;el("text",{x:bx+bw/2,y:y0+h+14,"text-anchor":"middle"},svg).textContent=i*10+"%";
  if(!b.length)return;const ex=mean(b.map(m.p)),ob=mean(b.map(m.y));const on=S.focus&&b.every(inFocus);
  el("rect",{x:bx,y:y0+h-ex*h,width:bw,height:ex*h,rx:4,fill:"none",stroke:m.t,"stroke-dasharray":"3 3"},svg);
  const r=el("rect",{x:bx+3,y:y0+h-ob*h,width:bw-6,height:Math.max(2,ob*h),rx:4,fill:on?"var(--psy)":m.t,"fill-opacity":.35+.6*b.length/nmax,style:"cursor:pointer"},svg);
  const gap=ob-ex;if(Math.abs(gap)>.1)el("text",{x:bx+bw/2,y:y0+h-Math.max(ob,ex)*h-5,"text-anchor":"middle",style:`fill:${gap<0?"var(--psy)":"var(--grass)"};font-weight:700`},svg).textContent=(gap>0?"+":"")+Math.round(100*gap);
  r.onmousemove=ev=>showTip(ev,`Forecast ${i*10}–${i*10+10}%: ${b.length} turns\nforecast ${pc(ex)} · happened ${pc(ob)}\n${b.filter(t=>!t.w).length} in lost games · click to focus`);r.onmouseleave=hideTip;
  r.onclick=()=>setFocus(b.map(t=>t.k),`${m.n} forecast ${i*10}–${i*10+10}%`)});
 el("text",{x:x0+w,y:y0+h+30,"text-anchor":"end"},svg).textContent="dashed = forecast, filled = happened";}
function sc(){etabs("#scTab",["prizes","reply_prizes","damage","win","ko"],"sc",sc);const svg=$("#sc");svg.innerHTML="";const m=M[S.sc];
 const x0=40,y0=10,w=380,h=220,T0=turns().filter(t=>m.p(t)!=null&&m.y(t)!=null);
 const mx=m.prob?1:Math.max(S.sc=="damage"?100:2,...T0.map(t=>Math.max(m.p(t),m.y(t))))*1.05;
 [0,.5,1].forEach(v=>{el("line",{x1:x0,x2:x0+w,y1:y0+h-v*h,y2:y0+h-v*h,stroke:"rgba(255,255,255,.06)"},svg);el("text",{x:x0-6,y:y0+h-v*h+3,"text-anchor":"end"},svg).textContent=+(v*mx).toFixed(mx<5?1:0);
  el("text",{x:x0+v*w,y:y0+h+14,"text-anchor":"middle"},svg).textContent=+(v*mx).toFixed(mx<5?1:0)});
 el("line",{x1:x0,y1:y0+h,x2:x0+w,y2:y0,stroke:m.t,"stroke-dasharray":"4 4","stroke-opacity":.6},svg);
 el("text",{x:x0+w,y:y0+h+30,"text-anchor":"end"},svg).textContent="forecast →   ↑ happened";
 const pos=[];for(const t of T0){const hs=[...t.k].reduce((a,c)=>(a*31+c.charCodeAt(0))%9973,7);
  const jy=m.prob||S.sc!="damage"?((hs%100)/100-.5)*.07*mx:0,jx=((hs*7%100)/100-.5)*.01*mx;
  const cx=x0+(m.p(t)+jx)/mx*w,cy=y0+h-Math.max(0,m.y(t)+jy)/mx*h;pos.push([t,cx,cy]);const on=S.focus&&inFocus(t);
  const c=el("circle",{cx,cy,r:on?4.5:3,fill:on?"var(--psy)":t.w?"var(--grass)":"var(--fire)","fill-opacity":S.focus&&!on?.15:.75,stroke:on?"#fff":"none"},svg);
  c.onmousemove=ev=>showTip(ev,`Match ${t.e} · game ${t.g+1} · turn ${t.t}\n${m.n}: forecast ${fmt(m.p(t))} · happened ${fmt(m.y(t))}\nGame ${t.w?"won":"lost"} · click to replay`);c.onmouseleave=hideTip;c.onclick=()=>openTurn(t)}
 const br=el("rect",{fill:"var(--psy)","fill-opacity":.12,stroke:"var(--psy)",width:0,height:0,rx:6},svg);let st=null;
 const pt=ev=>{const b=svg.getBoundingClientRect();return[(ev.clientX-b.left)*440/b.width,(ev.clientY-b.top)*280/b.height]};
 svg.onpointerdown=ev=>{if(ev.target.tagName=="circle")return;st=pt(ev);svg.setPointerCapture(ev.pointerId)};
 svg.onpointermove=ev=>{if(!st)return;const p=pt(ev);br.setAttribute("x",Math.min(st[0],p[0]));br.setAttribute("y",Math.min(st[1],p[1]));br.setAttribute("width",Math.abs(p[0]-st[0]));br.setAttribute("height",Math.abs(p[1]-st[1]))};
 svg.onpointerup=ev=>{if(!st)return;const p=pt(ev),a=Math.min(st[0],p[0]),b=Math.max(st[0],p[0]),c=Math.min(st[1],p[1]),d=Math.max(st[1],p[1]);st=null;
  if(b-a<5&&d-c<5){br.setAttribute("width",0);return}setFocus(pos.filter(([t,x,y])=>x>=a&&x<=b&&y>=c&&y<=d).map(([t])=>t.k),`${m.n} box`)}}
// ---------- battle
function roster(){const eps={};for(const r of decs())(eps[r.e]=eps[r.e]||{mw:r.mw,f:0});
 for(const t of turns())if(S.focus&&S.focus.has(t.k)&&eps[t.e])eps[t.e].f++;
 let keys=Object.keys(eps).filter(e=>!S.q||e.includes(S.q));keys.sort((a,b)=>(eps[b].f-eps[a].f)||(eps[a].mw-eps[b].mw)||a.localeCompare(b));
 if(!keys.includes(S.ep))S.ep=keys[0]??null;
 $("#roster").innerHTML=keys.map(e=>`<div class="ball${e==S.ep?" on":""}" data-e="${e}" style="--top:${eps[e].mw?"var(--grass)":"var(--fight)"}" title="match ${e}">${eps[e].f?`<b style="position:absolute;top:-6px;right:-6px;background:var(--psy);border-radius:999px;padding:1px 5px;z-index:2">${eps[e].f}</b>`:""}<span>${e.slice(-4)}</span></div>`).join("");
 document.querySelectorAll(".ball").forEach(b=>b.onclick=()=>{S.ep=b.dataset.e;S.game=null;S.turn=null;battle();roster()})}
function battle(){const gt=$("#gtabs");gt.innerHTML="";$("#track").innerHTML="";$("#stack").innerHTML="";$("#turnInfo").innerHTML="";
 if(S.ep==null){$("#track").innerHTML='<div class="empty">No match under these filters.</div>';return}
 const games=[...new Set(D.d.filter(r=>r.e==S.ep).map(r=>r.g))].sort((a,b)=>a-b);if(S.game==null||!games.includes(S.game))S.game=games[0];
 for(const g of games){const w=D.d.find(r=>r.e==S.ep&&r.g==g).w;const b=document.createElement("button");b.className="gtab"+(g==S.game?" on":"");
  b.innerHTML=`Game ${g+1} <span style="color:${g==S.game?"inherit":w?"var(--grass)":"var(--psy)"}">${w?"won":"lost"}</span>`;b.onclick=()=>{S.game=g;S.turn=null;battle()};gt.appendChild(b)}
 if(/^\d+$/.test(S.ep)){const a=document.createElement("a");a.className="watch";a.target="_blank";a.rel="noopener";
  a.href=`https://www.kaggle.com/competitions/${D.competition}/leaderboard?dialog=episodes-episode-${S.ep}`;a.textContent="▶ Watch with card art on Kaggle";gt.appendChild(a)}
 const T0=all.filter(t=>t.e==S.ep&&t.g==S.game).sort((a,b)=>a.t-b.t);
 let us=0,them=0;const upto=S.turn??Infinity;for(const t of T0){if(t.t<=upto){us+=t.a.prizes_taken||0;them+=(t.a.prizes_lost||0)+(t.a.reply_prizes||0)}}
 $("#pz0").innerHTML=[...Array(6)].map((_,i)=>`<div class="prize${i<us?" taken":""}"></div>`).join("");
 $("#pz1").innerHTML=[...Array(6)].map((_,i)=>`<div class="prize${i<them?" lost":""}"></div>`).join("");
 if(!T0.length){$("#track").innerHTML='<div class="empty">No forecast turns in this game.</div>';return}
 $("#track").innerHTML=T0.map(t=>{const w=t.pr.win??0,ko=t.pr.ko??0;return `<div class="tk${S.turn==t.t?" on":""}${S.focus&&S.focus.has(t.k)?" flag":""}" data-t="${t.t}">
  <div class="tn">T${t.t}</div><div class="orb"><i style="height:${100*w}%"></i><b>${pc(w)}</b></div>
  <div class="pips"><span class="pip${t.ko?" hit":""}" style="opacity:${.35+.65*ko}" title="KO forecast ${pc(ko)}"></span>${t.a.prizes_taken?`<span class="pip ok"></span>`.repeat(Math.min(3,t.a.prizes_taken)):""}</div>
  <div class="dmg">${fmt(t.pr.damage,0)}→${t.a.damage??"–"}</div><div class="reply">${"<i></i>".repeat(Math.min(6,t.a.reply_prizes||0))}</div></div>`}).join("")+
  `<div class="tk" style="cursor:default;flex-basis:90px;display:grid;place-items:center;font:700 13px var(--disp);color:${T0[0].w?"var(--grass)":"var(--psy)"}">${T0[0].w?"VICTORY":"DEFEAT"}</div>`;
 document.querySelectorAll(".tk[data-t]").forEach(n=>{const t=T0.find(x=>x.t==+n.dataset.t);
  n.onclick=()=>{S.turn=t.t;battle();log()};n.onmousemove=ev=>showTip(ev,`Turn ${t.t}\nwin forecast ${pc(t.pr.win)}\nKO forecast ${pc(t.pr.ko)} → ${t.ko?"knockout":"no knockout"}\nprizes ${fmt(t.pr.prizes,1)} → ${t.a.prizes_taken}\ntheir reply ${fmt(t.pr.reply_prizes,1)} → ${t.a.reply_prizes??"–"}`);n.onmouseleave=hideTip});
 if(S.turn!=null)stack(T0.find(t=>t.t==S.turn))}
const opt=(r,i)=>OPT[r.ty?r.ty[i]:null]??("#"+i);
const ch=(r,c)=>Array.isArray(c)?c.map(i=>`${opt(r,i)}<sub>${i}</sub>`).join(" + "):String(c);
function stack(t){const rs=decsBy[S.ep+"|"+S.game+"|"+S.turn]||[];
 const flags=FAULTS.filter(F=>t&&F.f(t));
 $("#turnInfo").innerHTML=t?`<div class="turnhead"><span class="chip">Turn ${t.t}</span><span class="chip">win ${pc(t.pr.win)}</span><span class="chip ${t.ko?"good":(t.pr.ko??0)>=.5?"bad":""}">KO ${pc(t.pr.ko)} → ${t.ko?"yes":"no"}</span><span class="chip">prizes ${fmt(t.pr.prizes,1)} → ${t.a.prizes_taken}</span><span class="chip ${(t.a.reply_prizes??0)>=2?"bad":""}">their reply ${fmt(t.pr.reply_prizes,1)} → ${t.a.reply_prizes??"–"}</span>${flags.map(F=>`<span class="chip bad" style="background:color-mix(in srgb,${F.t} 30%,transparent);color:#fff">${F.n}</span>`).join("")}</div>`:"";
 $("#stack").innerHTML=rs.map((r,i)=>{const ts=r.ts||{};let c="";
  if(ts.means&&ts.cands){const ms=Object.entries(ts.means).map(([j,v])=>[+j,v]).sort((a,b)=>b[1]-a[1]);const lo=Math.min(...ms.map(x=>x[1])),hi=Math.max(...ms.map(x=>x[1]));
   c=`<div class="line"><span class="k">search · ${ts.worlds} worlds</span><span>${ts.changed?'<b style="color:var(--fire)">overrode</b>':"agreed"}</span></div>`+
   ms.slice(0,6).map(([j,v])=>{const chosen=JSON.stringify(ts.cands[j])==JSON.stringify(ts.chosen);
    return `<div class="cand${chosen?" ch":""}"><span>${j==0?"★ ":""}${ch(r,ts.cands[j])}</span><span class="bar"><i style="width:${hi>lo?10+90*(v-lo)/(hi-lo):100}%"></i></span><span>${pc(v)}</span></div>`}).join("")}
  else if(ts.skipped||ts.errors)c=`<div class="why">search: ${ts.skipped||JSON.stringify(ts.errors)}</div>`;
  return `<div class="dc" style="--t:${CTX_T[r.c]||"var(--metal)"}"><div class="h">${i+1}. ${CTX[r.c]??r.c}${r.m?" (multi)":""}<span>${fmt(r.x,1)}s</span></div>
   <div class="line"><span class="k">played</span><span>${ch(r,r.p)}</span></div>
   <div class="line"><span class="k">policy</span><span class="${r.sp?"ok":"no"}">${r.pt?ch(r,r.pt):"–"} ${r.sp?"✓":"✗"}</span></div>
   <div class="line"><span class="k">re-run</span><span class="${r.sn?"ok":"no"}">${ch(r,r.n)} ${r.sn?"✓":"✗"}</span></div>${c}
   <div class="why">${(r.r||"").replace(/</g,"&lt;")}</div></div>`}).join("")||'<div class="empty">No decisions recorded.</div>'}
function openTurn(t){S.ep=t.e;S.game=t.g;S.turn=t.t;roster();battle();log();$(".mat").scrollIntoView({behavior:"smooth",block:"start"})}
// ---------- log
function log(){const keys=["ko","win","reply_prizes","prizes","damage"];
 $("#sorts").innerHTML=keys.map(k=>`<button class="etab${S.sort==k?" on":""}" data-v="${k}" style="--t:${M[k].t}"><span class="energy" style="--t:${M[k].t}"></span>${M[k].n} miss</button>`).join("");
 $("#sorts").querySelectorAll("button").forEach(b=>b.onclick=()=>{S.sort=b.dataset.v;log()});
 const T0=turns().filter(inFocus).filter(t=>t.err[S.sort]!=null).sort((a,b)=>b.err[S.sort]-a.err[S.sort]).slice(0,200);
 const mini=(k,t)=>{const m=M[k],p=m.p(t),y=m.y(t);if(p==null||y==null)return '<span class="m">–</span>';const mx=m.prob?1:k=="damage"?Math.max(300,p,y):Math.max(3,p,y);
  return `<div class="mini"><span class="m" style="width:30px">${{win:"WIN",ko:"KO",reply_prizes:"REPLY",damage:"DMG",prizes:"PRZ"}[k]}</span><div class="bar"><i style="left:${100*p/mx}%;background:var(--light)"></i><i style="left:${100*y/mx}%;background:#fff"></i></div></div>`};
 $("#log").innerHTML=T0.map(t=>`<div class="row" data-k="${t.k}"><span class="m">match ${t.e}<br>game ${t.g+1} · T${t.t}</span><span style="color:${t.w?"var(--grass)":"var(--psy)"};font-weight:700">${t.w?"WON":"LOST"}</span>${mini("win",t)}${mini("ko",t)}${mini("reply_prizes",t)}${mini("damage",t)}</div>`).join("")||'<div class="empty">Nothing here.</div>';
 document.querySelectorAll(".row").forEach(r=>r.onclick=()=>openTurn(all.find(t=>t.k==r.dataset.k)))}
function render(){read();hand();cal();sc();roster();battle();log();
 $("#foot").textContent=`${D.source} · numbers and move kinds only, no card data · generated by tools/model_replay_view.py`}
$("#fWon").querySelectorAll("button").forEach(b=>b.onclick=()=>{$("#fWon").querySelectorAll("button").forEach(x=>x.classList.toggle("on",x==b));S.won=b.dataset.v;S.ep=null;render()});
$("#fTurn").oninput=e=>{S.maxT=+e.target.value;$("#fTurnV").textContent=S.maxT;render()};
$("#epQ").oninput=e=>{S.q=e.target.value.trim();roster();battle()};
addEventListener("keydown",e=>{if(e.target.tagName=="INPUT"||S.ep==null)return;if(e.key!="ArrowRight"&&e.key!="ArrowLeft")return;
 const ts=all.filter(t=>t.e==S.ep&&t.g==S.game).map(t=>t.t).sort((a,b)=>a-b);if(!ts.length)return;let i=ts.indexOf(S.turn);
 i=e.key=="ArrowRight"?Math.min(ts.length-1,i+1):Math.max(0,i<0?0:i-1);S.turn=ts[i];battle();e.preventDefault()});
render();
</script></body></html>
"""




if __name__ == "__main__":
    raise SystemExit(main())

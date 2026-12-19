"""Build phone-friendly replay pages for a run: an index of every game and one page per game.

  python tools/replay_pages.py replays/<run>                 # -> reports/<run>/
  python tools/replay_pages.py replays/<run> --out somewhere

Each game page shows the result and how the game ended, both 60-card decks, and a
step-through of every decision: both boards, the acting player's hand, the legal moves,
the move chosen with the agent's reason, and mistake tags from tools/analyze_losses.py at
the end of A's turns. The index lists every game (won and lost) with filters.

Pages are self-contained HTML (no network). They show card names from data/, which is
licensed: keep them private (git-ignored here, private bucket on Railway).
Writes <out>/index.html, <out>/games/<replay>.html and <out>/games.json (used by
railway/upload_results.py to build an index with private links).
"""

import argparse
import collections
import gzip
import html
import json
import sys
from pathlib import Path

import narrate  # same folder: card names and option descriptions

try:  # needs data/ for card types; without it, pages are built without mistake tags
    import analyze_losses
except (OSError, ImportError):  # pragma: no cover - only when data/ is missing
    analyze_losses = None

ROOT = Path(__file__).resolve().parents[1]
ENERGY = narrate.ENERGY


def card_type(card_id) -> str:
    row = narrate.CARDS.get(card_id)
    return row.get("Stage (Pokémon)/Type (Energy and Trainer)", "") if row else ""


def mon(p) -> dict | None:
    if not p:
        return None
    return {"n": narrate.name(p.get("id")), "hp": p.get("hp"), "max": p.get("maxHp"),
            "e": "".join(ENERGY[x] if 0 <= x < len(ENERGY) else "?" for x in p.get("energies", []))}


def side(pl: dict, with_hand: bool) -> dict:
    out = {"active": mon((pl.get("active") or [None])[0]), "bench": [mon(b) for b in pl.get("bench") or []],
           "benchMax": pl.get("benchMax"), "prizes": len(pl.get("prize") or []),
           "hand": pl.get("handCount"), "deck": pl.get("deckCount")}
    if with_hand and pl.get("hand"):
        out["handCards"] = [narrate.name(c.get("id")) if c else "?" for c in pl["hand"]]
    return out


def deck_list(ids: list[int]) -> list[dict]:
    counts = collections.Counter(ids)
    rows = [{"n": narrate.name(i), "t": card_type(i), "c": c} for i, c in counts.items()]
    order = {"Basic Pokémon": 0, "Stage 1": 1, "Stage 2": 2}

    def key(r):
        t = r["t"]
        group = 0 if ("Pokémon" in t or t in order or t.startswith("Stage") or "ex" in t) else (
            2 if "Energy" in t else 1)
        return group, order.get(t, 9), -r["c"], r["n"]

    return sorted(rows, key=key)


def build_game(path: Path) -> dict:
    """Read one replay into the data a game page needs."""
    with gzip.open(path, "rt") as fh:
        lines = [json.loads(x) for x in fh]
    res = next((ln for ln in reversed(lines) if ln.get("event") == "result"), {})
    a = res.get("a_seat")
    agents = res.get("agents") or ["?", "?"]
    start = next((ln for ln in lines if ln.get("event") == "start"), None)
    game = {"file": path.name, "a_seat": a, "agents": agents, "winner": res.get("winner"),
            "decks": None, "steps": [], "end": "unknown", "prizes": None, "turns": 0,
            "first": None, "problems": []}
    if start:
        game["decks"] = [deck_list(d) for d in start["decks"]]
    for ln in lines:
        ev = ln.get("event")
        if ev == "decision":
            obs, p = ln["obs"], ln["player"]
            st, sel = obs["current"], obs["select"]
            opts = [narrate.describe_option(o, st, p) for o in sel["option"]]
            ctx = narrate.CONTEXT.get(sel.get("context"), str(sel.get("context")))
            step = {"t": st.get("turn"), "p": p, "ctx": ctx, "opts": opts, "ch": ln.get("choice", []),
                    "why": ln.get("reason", ""), "ms": ln.get("ms"),
                    "b": [side(pl, i == p) for i, pl in enumerate(st.get("players", []))]}
            if ctx == "MAIN" and game["first"] is None:
                game["first"] = p
            chosen = [sel["option"][i]["type"] for i in ln.get("choice", []) if i < len(sel["option"])]
            if (analyze_losses and p == a and sel.get("context") == 0 and chosen
                    and chosen[0] in (analyze_losses.END, analyze_losses.ATTACK)):
                step["tags"] = analyze_losses.turn_end_tags(obs, chosen[0])
            game["turns"] = max(game["turns"], st.get("turn") or 0)
            game["steps"].append(step)
        elif ev == "final":
            st = ln["obs"]["current"]
            for lg in ln["obs"].get("logs", []):
                if lg.get("type") == 23:
                    game["end"] = (analyze_losses.END_REASON.get(lg.get("reason"), str(lg.get("reason")))
                                   if analyze_losses else str(lg.get("reason")))
            game["prizes"] = [len(pl.get("prize") or []) for pl in st.get("players", [])]
            game["final"] = [side(pl, False) for pl in st.get("players", [])]
            w = (next((ln for ln in reversed(lines) if ln.get("event") == "result"), {})).get("winner")
            verdict = "Draw" if w == 2 else ("We won" if w == a else "We lost")
            game["steps"].append({"t": st.get("turn"), "p": -1, "ctx": "GAME OVER",
                                  "opts": [f"{verdict}: {game['end']}"], "ch": [0], "why": "", "ms": None,
                                  "b": game["final"]})
        elif ev in ("exception", "invalid"):
            game["problems"].append({k: v for k, v in ln.items() if k != "obs"})
    return game


def summary(game: dict, stem: str) -> dict:
    a, w = game["a_seat"], game["winner"]
    result = "draw" if w == 2 else ("won" if w == a else ("lost" if w is not None else "error"))
    tags = collections.Counter(t for s in game["steps"] for t in s.get("tags", []))
    return {"stem": stem, "file": game["file"], "result": result, "end": game["end"],
            "turns": game["turns"], "a_seat": a, "first": game["first"], "prizes": game["prizes"],
            "tags": dict(tags), "mistakes": sum(tags.values()), "agents": game["agents"]}


def _json(data) -> str:
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")


CSS = """
:root{--bg:#f6f7f9;--card:#fff;--ink:#1d232b;--mute:#69737f;--line:#dde1e6;--us:#1f6feb;--them:#b5472c;
--ok:#1a7f37;--bad:#c62828;--chip:#eef1f4;--hl:#e7f3e9}
@media (prefers-color-scheme:dark){:root{--bg:#111418;--card:#1a1f25;--ink:#e6e9ec;--mute:#98a2ad;
--line:#2c333b;--chip:#252c34;--hl:#1d3324;--us:#58a6ff;--them:#f0886b;--ok:#3fb950;--bad:#f85149}}
*{box-sizing:border-box}body{margin:0;font:15px/1.4 -apple-system,system-ui,Segoe UI,Roboto,sans-serif;
background:var(--bg);color:var(--ink);overflow-x:hidden;overflow-wrap:anywhere}main{max-width:760px;margin:0 auto;padding:12px 12px 96px}
h1{font-size:18px;margin:4px 0 10px}h2{font-size:15px;margin:14px 0 6px;color:var(--mute);
text-transform:uppercase;letter-spacing:.04em}.card{background:var(--card);border:1px solid var(--line);
border-radius:12px;padding:10px 12px;margin:8px 0}.mute{color:var(--mute)}.won{color:var(--ok)}
.lost{color:var(--bad)}.chip{display:inline-block;background:var(--chip);border-radius:999px;padding:2px 9px;
margin:2px 4px 2px 0;font-size:13px;max-width:100%;overflow-wrap:anywhere}.chip.bad{background:var(--bad);color:#fff}
.nowrap{white-space:nowrap}
a{color:var(--us)}button,select{font:inherit;color:var(--ink);background:var(--card);border:1px solid var(--line);
border-radius:10px;padding:8px 10px;min-height:40px}button.on{background:var(--us);color:#fff;border-color:var(--us)}
details summary{cursor:pointer;font-weight:600}table{border-collapse:collapse;width:100%}
td{padding:3px 4px;border-bottom:1px solid var(--line)}td.n{text-align:right;width:2.5em;font-variant-numeric:tabular-nums}
"""

GAME_JS = r"""
const G = JSON.parse(document.getElementById('data').textContent);
const A = G.a_seat; let only = false, i = 0;
const steps = G.steps.map((s, k) => ({...s, k}));
const focusTag = new URLSearchParams(location.hash.slice(1)).get('flag');
if(focusTag) i = Math.max(0, steps.findIndex(s => (s.tags || []).includes(focusTag)));
const view = () => only ? steps.filter(s => s.p === A || s.p === -1) : steps;
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const who = p => p === A ? 'Us' : (p === -1 ? 'Game over' : 'Opponent');
const E = {C:'#9aa0a6',G:'#3fa34d',R:'#e5533d',W:'#3b8fd9',L:'#e3b505',P:'#9b59b6',F:'#b0703c',D:'#444b55',M:'#8a96a3',N:'#c9a227'};
function pips(e){return [...(e||'')].map(c=>`<span title="${c}" style="display:inline-block;width:12px;height:12px;border-radius:50%;margin-right:2px;background:${E[c]||'#888'}"></span>`).join('')}
function monHtml(m, big){
  if(!m) return `<div class="mute">none</div>`;
  const pct = m.max ? Math.max(0, Math.min(100, 100*m.hp/m.max)) : 0;
  const col = pct > 50 ? 'var(--ok)' : pct > 25 ? '#d29922' : 'var(--bad)';
  return `<div style="${big?'font-weight:600':''}">${esc(m.n)} <span class="mute">${m.hp}/${m.max}</span></div>
   <div style="height:5px;background:var(--chip);border-radius:3px;margin:2px 0 3px"><div style="width:${pct}%;height:5px;background:${col};border-radius:3px"></div></div>
   <div>${pips(m.e)||'<span class="mute" style="font-size:12px">no energy</span>'}</div>`;
}
function sideHtml(b, p){
  if(!b) return '';
  const color = p === A ? 'var(--us)' : 'var(--them)';
  const bench = b.bench.length ? `<div style="display:grid;grid-template-columns:1fr 1fr;gap:6px;margin-top:3px">${b.bench.map(m=>`<div style="background:var(--chip);border-radius:8px;padding:5px 7px;font-size:13px">${monHtml(m)}</div>`).join('')}</div>` : '<div class="mute">empty</div>';
  const hand = b.handCards ? `<details style="margin-top:6px"><summary>Hand (${b.handCards.length})</summary>${b.handCards.map(n=>`<span class="chip">${esc(n)}</span>`).join('')}</details>` : '';
  return `<div class="card" style="border-left:4px solid ${color}">
   <div style="display:flex;justify-content:space-between"><b style="color:${color}">${who(p)} · seat ${p}</b>
   <span class="mute">prizes ${b.prizes} · hand ${b.hand ?? '?'} · deck ${b.deck ?? '?'}</span></div>
   <div style="margin-top:4px"><span class="mute" style="font-size:12px">ACTIVE</span>${monHtml(b.active, true)}</div>
   <div style="margin-top:4px"><span class="mute" style="font-size:12px">BENCH ${b.bench.length}/${b.benchMax ?? 5}</span>${bench}</div>${hand}</div>`;
}
function render(){
  const v = view(); if(!v.length){document.getElementById('step').innerHTML='<div class="card mute">No decisions.</div>';return;}
  i = Math.max(0, Math.min(i, v.length-1)); const s = v[i];
  const opp = 1 - A;
  const opts = s.opts.map((o,k)=>{const c = s.ch.includes(k);
    return `<div style="padding:6px 8px;border-radius:8px;margin:3px 0;${c?'background:var(--hl);font-weight:600':''}">${c?'✓ ':''}${esc(o)}</div>`}).join('');
  const tags = (s.tags||[]).map(t=>`<span class="chip bad">${esc(t)}</span>`).join('');
  document.getElementById('step').innerHTML = `
   <div class="card"><div style="display:flex;justify-content:space-between;flex-wrap:wrap;gap:4px">
     <b>Turn ${s.t} · <span style="color:${s.p===A?'var(--us)':(s.p===-1?'var(--ink)':'var(--them)')}">${who(s.p)}</span>${s.p===-1?'':' · '+esc(s.ctx)}</b>
     <span class="mute">step ${i+1}/${v.length}${s.ms!=null?' · '+s.ms+' ms':''}</span></div>
     ${tags?`<div style="margin-top:6px">${tags}</div>`:''}
     <div style="margin-top:8px">${opts}</div>
     ${s.why?`<div class="mute" style="margin-top:6px">Reason: ${esc(s.why)}</div>`:''}</div>
   ${sideHtml(s.b[opp], opp)}${sideHtml(s.b[A], A)}`;
  document.getElementById('slider').max = v.length-1; document.getElementById('slider').value = i;
}
function go(d){i += d; render(); window.scrollTo({top: document.getElementById('step').offsetTop - 70});}
function turn(d){const v=view(); const t=v[i].t; let j=i; while(j+d>=0&&j+d<v.length&&v[j+d].t===t) j+=d; j+=d;
  if(j>=0&&j<v.length){const t2=v[j].t; if(d<0) while(j-1>=0&&v[j-1].t===t2) j--; i=j; render();}}
function mistake(){const v=view(); for(let j=i+1;j<v.length;j++) if((v[j].tags||[]).length){i=j;render();return;}
  for(let j=0;j<=i;j++) if((v[j].tags||[]).length){i=j;render();return;}
  document.getElementById('note').textContent = 'No flagged mistakes in this game.'; setTimeout(()=>document.getElementById('note').textContent='', 2500);}
document.getElementById('only').onclick = e => {const cur = view()[i]; only = !only; e.target.classList.toggle('on', only);
  const v = view(); i = Math.max(0, v.findIndex(s => s.k >= (cur?cur.k:0))); render();};
document.getElementById('slider').oninput = e => {i = +e.target.value; render();};
document.addEventListener('keydown', e => {if(e.key==='ArrowRight') go(1); if(e.key==='ArrowLeft') go(-1);});
render();
"""


def game_page(game: dict, info: dict) -> str:
    a = game["a_seat"]
    res = info["result"]
    agents = game["agents"]
    us = agents[a] if a is not None and a < len(agents) else "A"
    them = agents[1 - a] if a is not None and 1 - a < len(agents) else "B"
    prizes = game["prizes"] or [None, None]

    def deck_html(seat: int, label: str) -> str:
        if not game["decks"]:
            return f"<details class='card'><summary>{label}</summary><p class='mute'>Not recorded in this replay (replays from before 2026-12-14).</p></details>"
        rows = "".join(f"<tr><td class='n'>{r['c']}</td><td>{html.escape(r['n'])}</td><td class='mute'>{html.escape(r['t'])}</td></tr>"
                       for r in game["decks"][seat])
        total = sum(r["c"] for r in game["decks"][seat])
        return f"<details class='card'><summary>{label} ({total} cards)</summary><table>{rows}</table></details>"

    problems = "".join(f"<div class='card lost'>{html.escape(json.dumps(p)[:600])}</div>" for p in game["problems"])
    first = "us" if game["first"] == a else ("opponent" if game["first"] is not None else "?")
    tag_chips = "".join(f"<span class='chip bad'>{html.escape(t)} ×{n}</span>" for t, n in info["tags"].items())
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{html.escape(info['stem'])} · {res}</title>
<style>{CSS}</style></head><body><main>
<div class="mute"><a href="javascript:history.back()">← all games</a></div>
<h1>{html.escape(info['stem'])} · <span class="{res}">{res.upper()}</span></h1>
<div class="card">
 <div><b>{html.escape(str(us))}</b> (us, seat {a}) vs <b>{html.escape(str(them))}</b> (seat {1 - a if a is not None else '?'})</div>
 <div class="mute">Ended: {html.escape(game['end'])} · {game['turns']} turns · went first: {first}</div>
 <div class="mute">Prizes left: us {prizes[a] if a is not None and prizes[0] is not None else '?'}, opponent {prizes[1 - a] if a is not None and prizes[0] is not None else '?'}</div>
 {f'<div style="margin-top:6px">{tag_chips}</div>' if tag_chips else ''}
</div>
{problems}
{deck_html(a, 'Our deck') if a is not None else ''}
{deck_html(1 - a, 'Opponent deck') if a is not None else ''}
<h2>Step through</h2>
<div style="display:grid;grid-template-columns:repeat(4,1fr);gap:6px;font-size:14px">
 <button id="only">Ours only</button><button onclick="mistake()">Mistake ▶</button>
 <button onclick="turn(-1)">◀ Turn</button><button onclick="turn(1)">Turn ▶</button>
</div><div id="note" class="mute" style="min-height:1.2em"></div>
<div id="step"></div>
</main>
<div style="position:fixed;left:0;right:0;bottom:0;z-index:10;background:var(--card);border-top:1px solid var(--line);padding:8px 12px">
 <div style="max-width:760px;margin:0 auto;display:flex;gap:8px;align-items:center">
  <button onclick="go(-1)" aria-label="previous step">◀</button>
  <input id="slider" type="range" min="0" value="0" style="flex:1">
  <button onclick="go(1)" aria-label="next step">▶</button></div></div>
<script type="application/json" id="data">{_json(game)}</script>
<script>{GAME_JS}</script></body></html>"""


INDEX_JS = r"""
const D = JSON.parse(document.getElementById('data').textContent);
let res = 'all', tag = '';
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
function render(){
  const g = D.games.filter(x => (res==='all' || x.result===res) && (!tag || x.tags[tag]));
  document.getElementById('count').textContent = `${g.length} of ${D.games.length} games`;
  document.getElementById('list').innerHTML = g.map(x => `<a href="${esc(D.links[x.stem] + (tag ? "#flag=" + encodeURIComponent(tag) : ""))}" style="text-decoration:none;color:inherit">
   <div class="card" style="display:flex;justify-content:space-between;gap:8px;align-items:center">
    <div><b>${esc(x.stem)}</b> <span class="${x.result}">${x.result}</span>
     <div class="mute" style="font-size:13px">${esc(x.end)} · ${x.turns} turns · went ${x.first===x.a_seat?'first':'second'}</div></div>
    <div>${x.mistakes?`<span class="chip bad nowrap">${x.mistakes} flagged</span>`:''}</div></div></a>`).join('');
}
document.querySelectorAll('[data-r]').forEach(b => b.onclick = () => {res = b.dataset.r;
  document.querySelectorAll('[data-r]').forEach(x => x.classList.toggle('on', x === b)); render();});
document.querySelectorAll('[data-flag]').forEach(b => b.onclick = () => {
  document.getElementById('tag').value = tag = b.dataset.flag;
  document.querySelector('[data-r="lost"]').click();
});
document.getElementById('tag').onchange = e => {tag = e.target.value; render();};
render();
"""


def index_page(run: str, games: list[dict], links: dict[str, str], run_summary: dict | None) -> str:
    n = collections.Counter(g["result"] for g in games)
    tags = collections.Counter()
    for g in games:
        tags.update({t: 1 for t in g["tags"]})
    options = "".join(f"<option value='{html.escape(t)}'>{html.escape(t)} ({c} games)</option>" for t, c in tags.most_common())
    ends = collections.Counter(g["end"] for g in games if g["result"] == "lost")
    head = ""
    if run_summary:
        s = run_summary
        head = (f"<div><b>{html.escape(str(s.get('a')))}</b> vs <b>{html.escape(str(s.get('b')))}</b>: matches "
                f"{s.get('match_w')}-{s.get('match_l')}-{s.get('match_d')} (match score {100 * s.get('match_win_rate', 0):.1f}%)</div>"
                f"<div class='mute'>errors A/B {s.get('errors_a')}/{s.get('errors_b')} · fallbacks {s.get('fallbacks_a')} · "
                f"avg {s.get('avg_ms_a')} ms/move (max {s.get('max_ms_a')}) · {s.get('workers', 1)} workers · {s.get('seconds')} s</div>")
    loss_ends = " · ".join(f"{html.escape(e)} {c}" for e, c in ends.most_common())
    flags = collections.Counter(t for g in games if g["result"] == "lost" for t in g["tags"])
    buttons = "".join(
        f'<button data-flag="{html.escape(t)}">{html.escape(t)} · {c}/{n["lost"]}</button>'
        for t,c in flags.most_common(3))
    review = (f'<div class="card"><b>Review saved losses</b><p>Each count shows games with this flag. '
              f'Open a game to jump to the first matching decision. Check whether the play was justified.</p>'
              f'<div style="display:flex;gap:6px;flex-wrap:wrap">{buttons}</div></div>' if buttons else "")
    data = {"games": games, "links": links}
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{html.escape(run)}</title>
<style>{CSS}</style></head><body><main>
<h1>{html.escape(run)}</h1>
<div class="card">{head}
 <div>Saved games: <span class="won">{n['won']} won</span> · <span class="lost">{n['lost']} lost</span>{f" · {n['draw']} drawn" if n['draw'] else ''}{f" · {n['error']} errors" if n['error'] else ''}</div>
 {f"<div class='mute'>Losses ended by: {loss_ends}</div>" if loss_ends else ''}</div>
<div style="display:flex;gap:6px;flex-wrap:wrap;margin:8px 0">
 <button data-r="all" class="on">All</button><button data-r="won">Won</button><button data-r="lost">Lost</button>
 <select id="tag" style="flex:1;min-width:180px"><option value="">Any mistake</option>{options}</select></div>
{review}
<div id="count" class="mute"></div><div id="list"></div></main>
<script type="application/json" id="data">{_json(data)}</script>
<script>{INDEX_JS}</script></body></html>"""


def find_summary(replay_dir: Path) -> dict | None:
    runs = ROOT / "logs" / "runs.jsonl"
    if not runs.exists():
        return None
    for line in runs.read_text().splitlines():
        try:
            s = json.loads(line)
        except ValueError:
            continue
        if s.get("run") == replay_dir.name:
            return s
    return None


def build(replay_dir: Path, out: Path) -> list[dict]:
    (out / "games").mkdir(parents=True, exist_ok=True)
    games = []
    for path in sorted(replay_dir.glob("*.jsonl.gz")):
        stem = path.name.removesuffix(".jsonl.gz")
        try:
            game = build_game(path)
        except Exception as e:  # noqa: BLE001 - one bad replay must not stop the rest
            print(f"skipped {path.name}: {type(e).__name__}: {e}", file=sys.stderr)
            continue
        info = summary(game, stem)
        (out / "games" / f"{stem}.html").write_text(game_page(game, info), encoding="utf-8")
        games.append(info)
    (out / "games.json").write_text(json.dumps({"run": replay_dir.name, "summary": find_summary(replay_dir),
                                                "games": games}), encoding="utf-8")
    write_index(out, {g["stem"]: f"games/{g['stem']}.html" for g in games})
    return games


def write_index(out: Path, links: dict[str, str], name: str = "index.html") -> Path:
    meta = json.loads((out / "games.json").read_text(encoding="utf-8"))
    path = out / name
    path.write_text(index_page(meta["run"], meta["games"], links, meta["summary"]), encoding="utf-8")
    return path


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("replays", help="a run's replay folder, e.g. replays/<run>")
    ap.add_argument("--out", help="output folder (default reports/<run>)")
    args = ap.parse_args()
    src = Path(args.replays)
    out = Path(args.out) if args.out else ROOT / "reports" / src.name
    games = build(src, out)
    print(f"Replay pages: {len(games)} games -> {out / 'index.html'}")


if __name__ == "__main__":
    main()

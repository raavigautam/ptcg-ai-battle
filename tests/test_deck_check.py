"""deck_check.py: deck list parsing and resolving against a stand-in card list (no data/ needed)."""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("deck_check", ROOT / "tools" / "deck_check.py")
dc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dc)

CSV = """Card ID,Card Name,Set Code,Collector Number
1,Alpha ex,AAA,10
2,Alpha ex,BBB,20
3,Beta,AAA,11
4,Basic {M} Energy,,
5,Beta’s Tool,AAA,12
"""


def cards(tmp_path):
    p = tmp_path / "cards.csv"
    p.write_text(CSV, encoding="utf-8")
    return dc.load_cards(p)


def test_parse_list():
    e = dc.parse_list("# c\n3 Steven's Beldum (DRI 143)\n6 Basic Metal Energy\nalt 1 Genesect ex (BLK 67)\n"
                      "2 Mega Kangaskhan ex (MEG 182) – note\n")
    assert [(x["count"], x["name"], x["set"], x["number"], x["alt"]) for x in e] == [
        (3, "Steven's Beldum", "DRI", "143", False), (6, "Basic Metal Energy", None, None, False),
        (1, "Genesect ex", "BLK", "67", True), (2, "Mega Kangaskhan ex", "MEG", "182", False)]


def test_resolve(tmp_path, capsys):
    header, by_name = cards(tmp_path)
    assert dc.find_columns(header) == ("Set Code", "Collector Number")
    entries = dc.parse_list("4 Alpha ex (BBB 20)\n4 Beta\n2 Beta's Tool\n50 Basic Metal Energy\nalt 1 Gamma\n")
    ids, ok = dc.check(entries, header, by_name)
    assert ok and len(ids) == 60
    assert ids[:4] == [2] * 4 and ids[4:8] == [3] * 4 and ids[8:10] == [5] * 2 and set(ids[10:]) == {4}
    out = capsys.readouterr().out
    assert "AMBIGUOUS" in out and "MISSING   alt 1 Gamma" in out


def test_rejects_bad_decks(tmp_path):
    header, by_name = cards(tmp_path)
    assert not dc.check(dc.parse_list("5 Beta\n55 Basic Metal Energy\n"), header, by_name)[1]
    assert not dc.check(dc.parse_list("1 Nope\n59 Basic Metal Energy\n"), header, by_name)[1]
    assert not dc.check(dc.parse_list("4 Beta\n50 Basic Metal Energy\n"), header, by_name)[1]

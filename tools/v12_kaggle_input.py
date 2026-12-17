"""v12: step 3a's data functions read Kaggle's mounted daily datasets instead of downloading zips.

Inside a Kaggle notebook (docs/strategy/v12.md sections 4, 5), the daily episode datasets attach as
read-only folders under /kaggle/input. Step 3a's code (tools/opponent_model.py) reads them through three
functions of tools/extract_value_features.py: `csv_file` (manifests), `day_zip` (a whole day) and
`zip_member` (one replay). `install()` swaps those three for folder readers and leaves everything else as
it is, so the notebook's decision rows are step 3a's own:

    import v12_kaggle_input
    v12_kaggle_input.install(days, "/kaggle/input")   # days: [{"date", "daily_dataset_slug"}], newest first

- `csv_file(INDEX, ...)` returns `days` (the notebook carries the day list; the index dataset isn't attached).
- `csv_file("kaggle/<slug>", name)` reads `<slug folder>/<name>`.
- `day_zip("kaggle/<slug>")` returns the slug's folder (opponent_model keeps it as the day's "zip" path).
- `zip_member(folder, name)` reads replay `name` from any subfolder (a folder index per process, as the
  zip reader's name map), and still reads real zips, so tests and Railway paths keep working.

Pool workers must start by fork (the default on Linux; `install` sets it), so they carry the patched module.
"""

import csv
import multiprocessing
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import extract_value_features as evf

_folders: dict = {}  # folder -> {file name: path}
_orig_member = evf.zip_member


def find_slug(root: Path, slug: str, depth: int = 4) -> Path:
    """The mounted folder of dataset `slug` under root (Kaggle has used /kaggle/input/<slug> and deeper
    owner/slug layouts; the first folder named slug, breadth first)."""
    level = [root]
    for _ in range(depth):
        nxt = []
        for d in level:
            try:
                subs = sorted(p for p in d.iterdir() if p.is_dir())
            except OSError:
                continue
            for p in subs:
                if p.name == slug:
                    return p
            nxt += subs
        level = nxt
    raise FileNotFoundError(f"dataset {slug} is not mounted under {root}")


def folder_member(folder: str, name: str) -> bytes:
    names = _folders.get(folder)
    if names is None:
        names = {}
        for dirpath, _, files in os.walk(folder):
            for f in files:
                names.setdefault(f, os.path.join(dirpath, f))
        _folders[folder] = names
    if name not in names:
        raise KeyError(f"{name} not in {Path(folder).name}")
    with open(names[name], "rb") as f:
        return f.read()


def install(days: list[dict], root: str = "/kaggle/input") -> dict:
    """Patch extract_value_features to read mounted folders; returns {slug: folder} for the days found."""
    base = Path(root)
    found = {}
    for d in days:
        slug = d["daily_dataset_slug"]
        try:
            found[slug] = find_slug(base, slug)
        except FileNotFoundError:
            pass  # reported as a failed day by opponent_model, as a day Kaggle doesn't serve

    def slug_of(ref: str) -> str:
        return ref.rsplit("/", 1)[-1]

    def csv_file(ref: str, name: str) -> list[dict]:
        if ref == evf.INDEX:
            return [dict(d) for d in days]
        folder = found.get(slug_of(ref))
        if folder is None:
            raise FileNotFoundError(f"{ref}: not found (not mounted)")
        with open(folder / name, encoding="utf-8-sig") as f:
            return list(csv.DictReader(f))

    def day_zip(ref: str, waits=None) -> Path:
        folder = found.get(slug_of(ref))
        if folder is None:
            raise RuntimeError(f"whole-day read of {ref}: not found (not mounted)")
        return folder

    def zip_member(path: str, name: str) -> bytes:
        return folder_member(str(path), name) if os.path.isdir(path) else _orig_member(path, name)

    evf.csv_file, evf.day_zip, evf.zip_member = csv_file, day_zip, zip_member
    try:
        multiprocessing.set_start_method("fork", force=True)
    except (RuntimeError, ValueError):
        pass
    return {s: str(p) for s, p in found.items()}

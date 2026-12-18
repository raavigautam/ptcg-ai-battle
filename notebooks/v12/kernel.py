"""v12 Kaggle notebook (private script kernel): one stage of docs/strategy/v12.md section 5.

Built by tools/v12_notebook.py, which fills BUNDLE (a base64 tar.gz of the repo's agent/ and tools/
code at a pinned commit, plus the numbers-only card table) and CONFIG (the stage, its days and checks).
Unpacks the code to /tmp/v12/repo, runs tools/v12_stage.py, and leaves its outputs (stage<N>.json,
artifacts: numbers and card ids only) in /kaggle/working/v12, which `kaggle kernels output` fetches.
"""

import base64
import io
import json
import subprocess
import sys
import tarfile
from pathlib import Path

BUNDLE = "__BUNDLE__"
CONFIG = json.loads(r'''__CONFIG__''')

repo = Path("/tmp/v12/repo")
repo.mkdir(parents=True, exist_ok=True)
with tarfile.open(fileobj=io.BytesIO(base64.b64decode(BUNDLE)), mode="r:gz") as tar:
    tar.extractall(repo)
out = Path(CONFIG.get("out") or "/kaggle/working/v12")
out.mkdir(parents=True, exist_ok=True)
cfg_path = out / f"config{CONFIG['stage']}.json"
cfg_path.write_text(json.dumps(CONFIG, indent=1))
print(f"V12 kernel: stage {CONFIG['stage']}, commit {CONFIG.get('commit')}, {len(CONFIG['days'])} days", flush=True)
rc = subprocess.call([sys.executable, str(repo / "tools" / "v12_stage.py"), str(cfg_path)], cwd=str(repo))
print(f"V12 kernel: exit {rc}", flush=True)

"""Shared helpers for the HandPaint tests (standard library only)."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = ROOT / "examples"
PY = os.environ.get("HP_PYTHON") or sys.executable
SLOW = os.environ.get("HP_SLOW") == "1"


def hp(*argv, stdin=None, timeout=900):
    """Run `hp ...` and return (exit code, parsed JSON)."""
    env = dict(os.environ, PYTHONUTF8="1", PYTHONPATH=str(ROOT))
    r = subprocess.run([PY, "-m", "handpaint.cli", *map(str, argv)], cwd=tempfile.gettempdir(),
                       env=env, input=stdin, capture_output=True, text=True, timeout=timeout,
                       encoding="utf-8")
    out = r.stdout.strip()
    try:
        data = json.loads(out) if out else {}
    except json.JSONDecodeError:
        raise AssertionError(f"hp {' '.join(map(str, argv))} printed no JSON:\n{out[-800:]}\n{r.stderr[-800:]}")
    return r.returncode, data


def ok(*argv, **kw):
    code, data = hp(*argv, **kw)
    if code != 0 or not data.get("ok", True):
        raise AssertionError(f"hp {' '.join(map(str, argv))} failed: {json.dumps(data)[:800]}")
    return data


def copy_example(name: str, into: Path) -> Path:
    src = EXAMPLES / f"{name}.hpp"
    dst = into / f"{name}.hpp"
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns("export", "locks"))
    return dst


def sha(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def first_set(project: Path) -> str:
    return sorted(p.name for p in (project / "sets").iterdir() if p.is_dir())[0]


def stack_json(project: Path) -> dict:
    return json.loads((project / "sets" / first_set(project) / "stack.json").read_text("utf-8"))

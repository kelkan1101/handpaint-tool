"""Check the HandPaint Python environment, and find one to reuse.

Standard library only, so it also runs with a bare Python 3.11 before anything is installed:

    python -m handpaint.envcheck                 # report on the Python that runs it
    python -m handpaint.envcheck --missing       # print only the pip specs still missing (one per line)
    python -m handpaint.envcheck --deep          # also load Blender (import bpy) to be sure it works
    python -m handpaint.envcheck --find-old      # print the best old HandPaint .venv found on this computer
    python -m handpaint.envcheck --json          # the report as JSON

The shared environment lives outside every HandPaint version folder, so a new version reuses it and
never downloads bpy (about 350 MB) again:
    Windows        %LOCALAPPDATA%\\HandPaint\\venv-py311-bpy42
    Linux, macOS   ~/.local/share/handpaint/venv-py311-bpy42   (or $XDG_DATA_HOME/handpaint/...)
HP_VENV overrides that folder; HP_PYTHON overrides the Python itself.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

PY_NEEDED = (3, 11)
# name -> pip spec; bpy 4.2 only exists for Python 3.11
REQUIREMENTS = {
    "bpy": "bpy==4.2.0",
    "numpy": "numpy",
    "Pillow": "pillow",
    "scipy": "scipy",
    "jsonschema": "jsonschema",
}
VENV_NAME = "venv-py311-bpy42"


def shared_venv() -> Path:
    if os.environ.get("HP_VENV"):
        return Path(os.environ["HP_VENV"]).expanduser()
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "HandPaint"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "handpaint"
    return base / VENV_NAME


def venv_python(venv: Path) -> Path:
    return venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def _version_ok(name: str, have: str) -> bool:
    spec = REQUIREMENTS[name]
    if "==" in spec:
        return have == spec.split("==", 1)[1]
    return True


def report(deep: bool = False) -> dict:
    """What the running Python has and lacks."""
    import importlib.metadata as md

    out = {"python": sys.executable, "python_version": ".".join(map(str, sys.version_info[:3])),
           "python_ok": tuple(sys.version_info[:2]) == PY_NEEDED, "packages": {}, "missing": [],
           "in_venv": sys.prefix != getattr(sys, "base_prefix", sys.prefix), "prefix": sys.prefix,
           "shared_venv": str(shared_venv())}
    for name, spec in REQUIREMENTS.items():
        try:
            have = md.version(name)
        except md.PackageNotFoundError:
            have = None
        ok = have is not None and _version_ok(name, have)
        out["packages"][name] = {"version": have, "ok": ok, "need": spec}
        if not ok:
            out["missing"].append(spec)
    if deep and not out["missing"]:
        # load Blender in a child process: a broken bpy must not take this check down with it
        r = subprocess.run([sys.executable, "-c", "import bpy, sys; sys.stdout.write(bpy.app.version_string)"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
        out["blender"] = r.stdout.strip().splitlines()[-1] if r.returncode == 0 and r.stdout.strip() else None
        if out["blender"] is None:
            out["blender_error"] = "\n".join((r.stderr or "").strip().splitlines()[-6:])
    out["ok"] = out["python_ok"] and not out["missing"] and (not deep or bool(out.get("blender")))
    return out


def _venv_info(venv: Path) -> dict | None:
    """A venv with Python 3.11 and bpy 4.2.0 installed (read from its files, nothing is run)."""
    cfg = venv / "pyvenv.cfg"
    if not cfg.is_file() or not venv_python(venv).is_file():
        return None
    txt = cfg.read_text(encoding="utf-8", errors="replace")
    m = re.search(r"^\s*version(?:_info)?\s*=\s*(\d+)\.(\d+)", txt, re.M)
    if not m or (int(m.group(1)), int(m.group(2))) != PY_NEEDED:
        return None
    site = [venv / "Lib" / "site-packages", *sorted((venv / "lib").glob("python3.11/site-packages"))]
    for sp in site:
        if (sp / "bpy-4.2.0.dist-info").is_dir() and (sp / "bpy").is_dir():
            return {"venv": str(venv), "mtime": (sp / "bpy").stat().st_mtime}
    return None


def find_old(extra_roots=()) -> list:
    """Old HandPaint .venv folders that already hold bpy 4.2: in the usual download places, a few levels deep."""
    home = Path.home()
    roots = [*map(Path, extra_roots)]
    here = Path(__file__).resolve().parent.parent       # this HandPaint folder
    roots += [here.parent, here.parent.parent]
    for d in ("Downloads", "Desktop", "Documents", "HandPaint", "OneDrive/Desktop", "OneDrive/Documents"):
        roots.append(home / d)
    seen, found = set(), []
    for r in roots:
        try:
            r = r.resolve()
        except OSError:
            continue
        if r in seen or not r.is_dir():
            continue
        seen.add(r)
        # <root>/.venv, <root>/*/.venv, <root>/*/*/.venv, <root>/*/*/*/.venv
        for depth in range(4):
            pat = "/".join(["*"] * depth + [".venv"]) if depth else ".venv"
            try:
                for v in r.glob(pat):
                    v = v.resolve()
                    if v in seen:
                        continue
                    seen.add(v)
                    info = _venv_info(v)
                    if info:
                        found.append(info)
            except OSError:
                continue
    found.sort(key=lambda x: -x["mtime"])
    return found


def _print_report(rep: dict):
    print(f"  Python: {rep['python_version']} ({rep['python']})" + ("" if rep["python_ok"] else "  -> can Python 3.11"))
    for name, p in rep["packages"].items():
        state = "OK" if p["ok"] else ("THIEU" if p["version"] is None else f"SAI BAN (can {p['need']})")
        print(f"  {name:<11} {p['version'] or '-':<10} {state}")
    if "blender" in rep:
        print(f"  Blender: {rep['blender'] or 'KHONG NAP DUOC'}")
        if rep.get("blender_error"):
            print("    " + rep["blender_error"].replace("\n", "\n    "))
    print("  => " + ("Moi truong san sang." if rep["ok"] else "Moi truong chua du."))


def main(argv=None):
    import argparse

    ap = argparse.ArgumentParser(prog="python -m handpaint.envcheck")
    ap.add_argument("--missing", action="store_true", help="print only the pip specs still missing")
    ap.add_argument("--deep", action="store_true", help="also load Blender (import bpy)")
    ap.add_argument("--find-old", action="store_true", help="print the best old .venv with bpy 4.2")
    ap.add_argument("--venv-path", action="store_true", help="print the shared environment folder")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--root", action="append", default=[], help="extra folder to search with --find-old")
    a = ap.parse_args(argv)
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    if a.venv_path:
        print(shared_venv())
        return 0
    if a.find_old:
        old = [o for o in find_old(a.root) if Path(o["venv"]) != shared_venv().resolve()]
        if a.json:
            print(json.dumps(old, ensure_ascii=False, indent=2))
        elif old:
            print(old[0]["venv"])
        return 0 if old else 1
    rep = report(deep=a.deep)
    if a.missing:
        for m in rep["missing"]:
            print(m)
        return 0
    if a.json:
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    else:
        _print_report(rep)
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())

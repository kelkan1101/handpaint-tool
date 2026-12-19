"""Locking a material ("chốt"): only a person does it, from the web UI or `hp lock` in a terminal.

Lock = evaluate every set once more, keep a numbered snapshot of everything that made the texture
(locks/NNN/), copy the final textures to export/, and mark the project locked. While locked every
write command fails with `locked`. Unlock puts the project back to draft; the snapshot stays.
"""
from __future__ import annotations

import json
import shutil

from .project import HPError, Project, now


def _next_number(p: Project) -> int:
    d = p.root / "locks"
    d.mkdir(exist_ok=True)
    nums = [int(x.name) for x in d.iterdir() if x.is_dir() and x.name.isdigit()]
    return max(nums, default=0) + 1


def lock(p: Project, by: str, note: str = "") -> dict:
    """by: 'web' or 'terminal', the place where a person confirmed it."""
    if p.data["state"] == "locked":
        return {"ok": True, "state": "locked", "note": "already locked", "lock": p.data.get("lock")}
    from .cli import _evaluate
    from .stack import Stack

    n = _next_number(p)
    snap = p.root / "locks" / f"{n:03d}"
    snap.mkdir(parents=True)
    exports = {}
    (p.root / "export").mkdir(exist_ok=True)
    for set_name in p.set_names():
        st = Stack(p, set_name)
        if st.data is None:
            continue
        albedo, _ = _evaluate(p, st, flat=True)
        flat = p.root / "cache" / set_name / "albedo_flat.png"
        sdir = p.root / "sets" / set_name
        if sdir.exists():
            shutil.copytree(sdir, snap / "sets" / set_name)
        shutil.copy2(albedo, snap / f"{set_name}_albedo.png")
        if flat.exists():  # for the cel shader mode, so a later mode switch keeps the locked paint
            shutil.copy2(flat, snap / f"{set_name}_albedo_flat.png")
        out = p.root / "export" / f"{p.name}_{set_name}_albedo.png"
        shutil.copy2(albedo, out)
        exports[set_name] = str(out)
    if not exports:
        shutil.rmtree(snap, ignore_errors=True)
        raise HPError("nothing_to_lock", "no set has a layer stack yet")
    info = {"n": n, "time": now(), "by": by, "note": note, "snapshot": f"locks/{n:03d}", "exports": exports}
    (snap / "lock.json").write_text(json.dumps(
        {**info, "style": p.data.get("style"), "project": p.name}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    p.data["state"] = "locked"
    p.data["locked_at"] = info["time"]
    p.data["lock"] = info
    p.data.pop("lock_request", None)
    p.data.setdefault("lock_log", []).append({"action": "lock", "n": n, "time": info["time"], "by": by})
    p.save()
    return {"ok": True, "state": "locked", "lock": info}


def unlock(p: Project, by: str) -> dict:
    if p.data["state"] != "locked":
        return {"ok": True, "state": p.data["state"], "note": "not locked"}
    t = now()
    p.data["state"] = "draft"
    p.data.setdefault("lock_log", []).append({"action": "unlock", "n": (p.data.get("lock") or {}).get("n"),
                                              "time": t, "by": by})
    p.data.pop("lock", None)
    p.data.pop("locked_at", None)
    p.save()
    return {"ok": True, "state": "draft", "unlocked_at": t}

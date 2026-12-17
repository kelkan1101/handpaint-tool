"""Export a project for a game.

`hp export web`   → <name>.glb, one albedo PNG per texture set, <name>.handpaint.json, hp_material.js
`hp export unity` → Assets/HandPaint/... folder (and a zip) with the FBX, albedo PNGs, the URP shader,
                    the editor import script and <name>.handpaint.json that drives it.

The albedo is the locked one when the project is locked (the numbered snapshot), otherwise the
current draft is evaluated and the manifest says state "draft".
"""
from __future__ import annotations

import json
import shutil
import zipfile
from pathlib import Path

from . import shader as shader_mod
from .project import HPError, Project

HERE = Path(__file__).resolve().parent


def _albedos(p: Project) -> tuple[dict, str, int | None]:
    """{set: (png path, materials)}, state, lock number."""
    from .cli import _evaluate
    from .stack import Stack

    sets = {s["name"]: s.get("materials", []) for s in p.data.get("sets", [])}
    cel = shader_mod.get(p)["light_mode"] == "cel"
    out = {}
    locked = p.data.get("state") == "locked" and p.data.get("lock")
    if locked:
        snap = p.root / p.data["lock"]["snapshot"]
        for name, mats in sets.items():
            f = snap / f"{name}_albedo.png"
            if cel:
                f = snap / f"{name}_albedo_flat.png"
                if not f.exists():
                    raise HPError("no_flat_snapshot", f"lock {p.data['lock'].get('n')} has no flat paint for the cel "
                                  "shader mode (it was locked before cel mode existed); unlock and lock again")
            if f.exists():
                out[name] = (f, mats)
        return out, "locked", p.data["lock"].get("n")
    for name, mats in sets.items():
        st = Stack(p, name)
        if st.data is None:
            continue
        final = Path(_evaluate(p, st, flat=cel)[0])
        out[name] = (final.with_name("albedo_flat.png") if cel else final, mats)
    return out, "draft", None


def _albedo_name(p, set_name) -> str:
    cel = shader_mod.get(p)["light_mode"] == "cel"
    return f"{p.name}_{set_name}_albedo{'_flat' if cel else ''}.png"


def _manifest(p, sets, state, lock_n, mesh_name, fmt):
    sh = shader_mod.get(p)
    man = {
        "format": fmt, "version": 1, "name": p.name, "model" if fmt == "handpaint-unity" else "mesh": mesh_name,
        "state": state, "lock_n": lock_n or 0,
        "sets": [{"name": n, "albedo": a, "materials": m} for n, (a, m) in sets.items()],
        "shader": sh,
    }
    if sh.get("light_mode") == "cel":
        raw = shader_mod.cel_materials(p)
        man["light_mode"] = "cel"
        man["cel"] = raw  # per material, raw palette data: hp_material.js resolves it with the shader settings
        man["cel_resolved"] = [{"material": m, **shader_mod.cel_resolve(r, sh)} for m, r in raw.items()]  # Unity
    return man


def export_web(p: Project, out_dir: Path) -> dict:
    albedos, state, lock_n = _albedos(p)
    if not albedos:
        raise HPError("nothing_to_export", "no set has a layer stack yet")
    out_dir.mkdir(parents=True, exist_ok=True)
    mesh_name = f"{p.name}.glb"
    shutil.copy2(p.mesh_path, out_dir / mesh_name)
    sets = {}
    materials = {}
    for name, (src, mats) in albedos.items():
        f = _albedo_name(p, name)
        shutil.copy2(src, out_dir / f)
        sets[name] = (f, mats)
        for m in mats:
            materials[m] = f
    man = _manifest(p, sets, state, lock_n, mesh_name, "handpaint-web")
    man["albedo"] = next(iter(sets.values()))[0]   # one-set loaders
    man["materials"] = materials                   # material name → albedo file
    mf = out_dir / f"{p.name}.handpaint.json"
    mf.write_text(json.dumps(man, indent=2, ensure_ascii=False) + "\n")
    shutil.copy2(HERE / "web" / "hp_material.js", out_dir / "hp_material.js")
    return {"ok": True, "target": "web", "state": state, "lock_n": lock_n, "dir": str(out_dir),
            "files": sorted(x.name for x in out_dir.iterdir()),
            "note": None if state == "locked" else "project is not locked: this is the current draft"}


def export_unity(p: Project, out_dir: Path, make_zip: bool = True) -> dict:
    from . import blender_ops as bo

    albedos, state, lock_n = _albedos(p)
    if not albedos:
        raise HPError("nothing_to_export", "no set has a layer stack yet")
    root = out_dir / "Assets" / "HandPaint"
    asset_dir = root / "Assets" / p.name
    if asset_dir.exists():
        shutil.rmtree(asset_dir)
    asset_dir.mkdir(parents=True)
    (root / "Shaders").mkdir(parents=True, exist_ok=True)
    (root / "Editor").mkdir(parents=True, exist_ok=True)
    shutil.copy2(HERE / "unity" / "HandPaintPainted.shader", root / "Shaders" / "HandPaintPainted.shader")
    shutil.copy2(HERE / "unity" / "HandPaintPostprocessor.cs", root / "Editor" / "HandPaintPostprocessor.cs")

    fbx = asset_dir / f"{p.name}.fbx"
    info = bo.export_fbx(p.mesh_path, fbx, p.name)
    sets = {}
    for name, (src, mats) in albedos.items():
        f = _albedo_name(p, name)
        shutil.copy2(src, asset_dir / f)
        sets[name] = (f, mats)
    missing = sorted({m for _, (_, ms) in sets.items() for m in ms} - set(info["materials"]))
    man = _manifest(p, sets, state, lock_n, fbx.name, "handpaint-unity")
    (asset_dir / f"{p.name}.handpaint.json").write_text(json.dumps(man, indent=2, ensure_ascii=False) + "\n")

    res = {"ok": True, "target": "unity", "state": state, "lock_n": lock_n, "dir": str(out_dir),
           "asset_dir": str(asset_dir), "fbx": info,
           "files": sorted(str(x.relative_to(out_dir)) for x in out_dir.rglob("*") if x.is_file()),
           "how": "copy the Assets folder into the Unity project (URP); the import script makes the "
                  "materials and a prefab. Menu Tools > HandPaint > Set Up All Assets redoes it.",
           "note": None if state == "locked" else "project is not locked: this is the current draft"}
    if missing:
        res["warning"] = f"materials not found in the FBX: {missing}"
    if make_zip:
        z = out_dir / f"{p.name}_unity.zip"
        with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
            for x in sorted((out_dir / "Assets").rglob("*")):
                if x.is_file():
                    zf.write(x, x.relative_to(out_dir))
        res["zip"] = str(z)
    return res

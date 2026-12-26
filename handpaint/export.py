"""Export a project for a game.

`hp export web`   → <name>.glb, one albedo PNG per texture set, <name>.handpaint.json, hp_material.js
`hp export unity` → Assets/HandPaint/... folder (and a zip) with the FBX, albedo PNGs, the URP shader,
                    the editor import script and <name>.handpaint.json that drives it.

The albedo is the locked one when the project is locked (the numbered snapshot), otherwise the
current draft is evaluated and the manifest says state "draft".
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from . import shader as shader_mod
from . import wrap as wrap_mod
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
    mf.write_text(json.dumps(man, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    shutil.copy2(HERE / "web" / "hp_material.js", out_dir / "hp_material.js")
    return {"ok": True, "target": "web", "state": state, "lock_n": lock_n, "dir": str(out_dir),
            "files": sorted(x.name for x in out_dir.iterdir()),
            "note": None if state == "locked" else "project is not locked: this is the current draft"}


UNITY_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_\-]{0,63}$")
TARGETS_FILE = "unity_targets.json"
FBX_KEY = "fbx-v1"   # bump when the FBX export settings change, so the model is written again


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def unity_project_root(d) -> Path:
    d = Path(d).expanduser().resolve()
    if not (d / "Assets").is_dir() or not (d / "ProjectSettings" / "ProjectVersion.txt").is_file():
        raise HPError("not_unity_project", f"{d} is not a Unity project folder: it needs Assets and "
                      "ProjectSettings/ProjectVersion.txt. Give the project folder, not its Assets folder.")
    return d


def check_asset_id(asset_id: str) -> str:
    if not UNITY_ID_RE.match(asset_id or ""):
        raise HPError("bad_asset_id", "the asset id is letters, digits, _ or - (up to 64), e.g. market_stall")
    return asset_id


# ------------------------------------------------------------------ linked Unity targets
def read_targets(p: Project) -> dict:
    f = p.root / TARGETS_FILE
    if not f.exists():
        return {}
    try:
        return json.loads(f.read_text("utf-8")).get("targets", {})
    except json.JSONDecodeError:
        return {}


def _write_targets(p: Project, targets: dict):
    f = p.root / TARGETS_FILE
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps({"targets": targets}, indent=2, ensure_ascii=False) + "\n", "utf-8")
    os.replace(tmp, f)


def link_target(p: Project, unity, asset_id: str | None = None, force: bool = False) -> dict:
    base = unity_project_root(unity)
    asset_id = check_asset_id(asset_id or p.name)
    targets = read_targets(p)
    cur = targets.get(asset_id)
    if cur and Path(cur["unity"]) != base and not force:
        raise HPError("id_linked_elsewhere", f"asset id '{asset_id}' already goes to {cur['unity']}; "
                      "unlink it first or pass --force")
    _check_owner(p, base, asset_id, force)
    targets[asset_id] = {"unity": str(base), "linked": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    _write_targets(p, targets)
    return {"ok": True, "project": str(p.root), "id": asset_id, "unity": str(base),
            "asset_dir": str(base / "Assets" / "HandPaint" / "Assets" / asset_id), "targets": targets}


def unlink_target(p: Project, asset_id: str) -> dict:
    targets = read_targets(p)
    if asset_id not in targets:
        raise HPError("no_target", f"no Unity target '{asset_id}'", known=sorted(targets))
    del targets[asset_id]
    _write_targets(p, targets)
    return {"ok": True, "removed": asset_id, "targets": targets,
            "note": "files already exported into Unity stay where they are"}


def _check_owner(p: Project, base: Path, asset_id: str, force: bool):
    """A Unity asset folder belongs to the HandPaint project that first wrote it."""
    mf = base / "Assets" / "HandPaint" / "Assets" / asset_id / f"{asset_id}.handpaint.json"
    if not mf.exists() or force:
        return
    try:
        prev = json.loads(mf.read_text("utf-8"))
    except json.JSONDecodeError:
        return
    src = (prev.get("source") or {}).get("project")
    if src and Path(src).resolve() != p.root.resolve():
        raise HPError("target_taken", f"Assets/HandPaint/Assets/{asset_id} in that Unity project was exported from "
                      f"another HandPaint project ({src}). Pick another asset id, or pass --force to take it over.",
                      other_project=src)


# ------------------------------------------------------------------ Unity export
def export_unity(p: Project, out_dir: Path | None = None, make_zip: bool = True, unity=None,
                 asset_id: str | None = None, target: str | None = None, force: bool = False) -> dict:
    """Write or update Assets/HandPaint/... in a Unity project (unity=...) or a plain folder (out_dir).

    Safe to run again and again on the same Unity project:
      - every file keeps its name and its .meta (so its GUID): Unity reimports it in place and scenes,
        prefabs and materials that use it keep working; files whose content did not change are not touched;
      - everything is built and checked in a staging folder first; if anything fails, the Unity project is
        left exactly as it was;
      - the asset folder remembers which HandPaint project wrote it, and another project cannot overwrite it.
    """
    from . import blender_ops as bo

    if target:
        t = read_targets(p).get(target)
        if not t:
            raise HPError("no_target", f"no Unity target '{target}'; link one with hp unity link",
                          known=sorted(read_targets(p)))
        unity, asset_id = t["unity"], target
    if unity is not None:
        base = unity_project_root(unity)
        make_zip = False
        stage_parent = base / "Temp"          # outside Assets: Unity never imports it
    else:
        if out_dir is None:
            raise HPError("no_target", "give --unity <Unity project folder> (or --target <id>, or --out <folder>)")
        base = Path(out_dir)
        base.mkdir(parents=True, exist_ok=True)
        stage_parent = base
    asset_id = check_asset_id(asset_id or p.name)
    _check_owner(p, base, asset_id, force)

    rel_root = Path("Assets") / "HandPaint"
    rel_asset = rel_root / "Assets" / asset_id
    mf_rel = rel_asset / f"{asset_id}.handpaint.json"
    prev = {}
    if (base / mf_rel).exists():
        try:
            prev = json.loads((base / mf_rel).read_text("utf-8"))
        except json.JSONDecodeError:
            prev = {}

    albedos, state, lock_n = _albedos(p)
    if not albedos:
        raise HPError("nothing_to_export", "no set has a layer stack yet")

    stage_parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=f"hp_{asset_id}_", dir=stage_parent))
    try:
        files = {}                                   # relative path -> staged file
        def put(rel: Path, src: Path):
            dst = stage / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            files[rel] = dst

        put(rel_root / "Shaders" / "HandPaintPainted.shader", HERE / "unity" / "HandPaintPainted.shader")
        put(rel_root / "Editor" / "HandPaintPostprocessor.cs", HERE / "unity" / "HandPaintPostprocessor.cs")

        fbx_rel = rel_asset / f"{asset_id}.fbx"
        mesh_key = f"{FBX_KEY}:{asset_id}:{_sha(p.mesh_path)}"
        if prev.get("mesh_key") == mesh_key and (base / fbx_rel).exists() and prev.get("fbx_materials") is not None:
            put(fbx_rel, base / fbx_rel)             # same mesh: keep the FBX byte for byte (no model reimport)
            fbx_mats, fbx_info = prev["fbx_materials"], {"reused": True, "materials": prev["fbx_materials"]}
        else:
            dst = stage / fbx_rel
            fbx_info = bo.export_fbx(p.mesh_path, dst, asset_id)
            files[fbx_rel] = dst
            fbx_mats = fbx_info["materials"]

        sets = {}
        for name, (src, mats) in albedos.items():
            fname = f"{asset_id}_{name}_albedo.png"   # one name whatever the light mode, so its GUID stays
            put(rel_asset / fname, src)
            sets[name] = (fname, mats)

        man = _manifest(p, sets, state, lock_n, fbx_rel.name, "handpaint-unity")
        wraps = wrap_mod.of_project(p, albedos)
        for s in man["sets"]:
            s["wrap_u"], s["wrap_v"] = wraps[s["name"]]
        man["name"] = asset_id
        man["id"] = asset_id
        man["source"] = {"project": str(p.root.resolve()), "name": p.name}
        man["mesh_key"] = mesh_key
        man["fbx_materials"] = fbx_mats
        man["files"] = sorted(str(r).replace(os.sep, "/") for r in [*files, mf_rel])
        dst = stage / mf_rel
        dst.write_text(json.dumps(man, indent=2, ensure_ascii=False) + "\n", "utf-8")
        files[mf_rel] = dst

        _validate_stage(files, sets, rel_asset, stage)

        # ---- commit: replace file by file, the manifest last (it is what starts the Unity set-up)
        added, updated, unchanged = [], [], []
        order = sorted(files, key=lambda r: (r == mf_rel, str(r)))
        for rel in order:
            target_f = base / rel
            if target_f.exists() and _sha(target_f) == _sha(files[rel]):
                unchanged.append(str(rel).replace(os.sep, "/"))
                continue
            (added if not target_f.exists() else updated).append(str(rel).replace(os.sep, "/"))
            target_f.parent.mkdir(parents=True, exist_ok=True)
            os.replace(files[rel], target_f)
        # files this tool wrote last time and no longer writes (with their .meta)
        removed = []
        keep = set(man["files"])
        for old in prev.get("files", []):
            if old in keep or not old.startswith(str(rel_asset).replace(os.sep, "/") + "/"):
                continue
            f = base / old
            if f.is_file():
                f.unlink()
                meta = f.with_name(f.name + ".meta")
                if meta.exists():
                    meta.unlink()
                removed.append(old)
    finally:
        shutil.rmtree(stage, ignore_errors=True)

    missing = sorted({m for _, (_, ms) in sets.items() for m in ms} - set(fbx_mats))
    res = {"ok": True, "target": "unity", "time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "state": state, "lock_n": lock_n,
           "project": str(p.root), "unity": str(base) if unity is not None else None, "dir": str(base),
           "id": asset_id, "asset_dir": str(base / rel_asset), "fbx": fbx_info,
           "added": added, "updated": updated, "unchanged": unchanged, "removed": removed,
           "wrap": {n: {"u": u, "v": v} for n, (u, v) in wraps.items()},
           "how": "Unity picks the changes up when its window gets focus. Materials, prefab and scene objects "
                  "keep their links; material values you changed by hand in Unity are kept.",
           "note": None if state == "locked" else "project is not locked: this is the current draft"}
    if missing:
        res["warning"] = f"materials not found in the FBX: {missing}"
    if make_zip:
        z = base / f"{asset_id}_unity.zip"
        with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
            for x in sorted((base / "Assets").rglob("*")):
                if x.is_file() and not x.name.endswith(".meta"):
                    zf.write(x, x.relative_to(base))
        res["zip"] = str(z)
    return res


def _validate_stage(files: dict, sets: dict, rel_asset: Path, stage: Path):
    from PIL import Image
    for rel, f in files.items():
        if not f.exists() or f.stat().st_size == 0:
            raise HPError("export_failed", f"{rel} was not written; nothing in the Unity project was changed")
    sizes = set()
    for name, (fname, _) in sets.items():
        f = stage / rel_asset / fname
        try:
            with Image.open(f) as im:
                im.verify()
            with Image.open(f) as im:
                sizes.add(im.size)
        except Exception as e:  # noqa: BLE001
            raise HPError("export_failed", f"albedo {fname} is not a readable PNG ({e}); "
                          "nothing in the Unity project was changed")
    with open(stage / rel_asset / f"{rel_asset.name}.fbx", "rb") as fh:
        head = fh.read(23)
    if not head.startswith(b"Kaydara FBX Binary"):
        raise HPError("export_failed", "the FBX is not valid; nothing in the Unity project was changed")

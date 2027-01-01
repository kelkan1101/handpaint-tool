"""`hp` command line. Every command prints one JSON object on stdout; progress goes to stderr.

Step 1 commands: new, info, check, bake, bake-import, render --bakes, validate.
Step 2 commands: stack init, layer, mask set, palette, history, undo, evaluate, render.
Step 6 commands: material list/show/apply/save-from, palette extract.
Step 3 commands: lineart, pattern, region, inspect, render --regions.
Step 4 commands: style get/set/save-preset; layer types color_variation, contact_shadow, wear, brush_breakup.
Step 5 commands: status, paint (layer type paint), preview, inspect --screen/--layers, undo --steps,
request-lock, lock, unlock, mcp.
Step 7 commands: serve (web editor); region, ink line, pattern and style edits are now in undo.
"""
from __future__ import annotations

import argparse
import json
import math
import shutil
import sys
from pathlib import Path

from .project import BAKE_MAPS, HPError, Project, copy_into, now

VERSION = "0.1.14"


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def _bl():
    from . import blender_ops
    return blender_ops


def _pattern_types():
    """Pattern names for --help; None (no check) when numpy is missing, so `hp doctor` still runs."""
    try:
        from .lineart import PATTERN_TYPES
        return list(PATTERN_TYPES)
    except ImportError:
        return None


# argument names that hold a file or folder: made absolute against the folder `hp` was started in,
# before anything changes the working directory (Blender runs from a temp folder)
PATH_ARGS = ("project", "mesh", "high", "out", "image", "file", "dir", "albedo", "ao", "height", "normal",
             "roughness", "metallic", "unity", "path", "reference", "workspace")


def _absolute_paths(a):
    import os
    for k in PATH_ARGS:
        v = getattr(a, k, None)
        if isinstance(v, str) and v and not v.startswith(("http://", "https://")) and k != "texture":
            setattr(a, k, os.path.abspath(os.path.expanduser(v)))


# --------------------------------------------------------------------------- commands
def cmd_new(a):
    mesh = Path(a.mesh).resolve()
    high = Path(a.high).resolve() if a.high else None
    name = a.name or mesh.stem
    out = Path(a.out).resolve() if a.out else mesh.parent / f"{name}.hpp"
    if not mesh.exists():
        raise HPError("missing_file", f"{mesh} does not exist")
    if high and not high.exists():
        raise HPError("missing_file", f"{high} does not exist")
    _clear_unfinished(out, getattr(a, "force", False))
    p = Project.create(out, name, mesh, a.size, high)
    try:
        bl = _bl()
        bl.reset_scene()
        obj = bl.import_as_single_mesh(mesh, bl.LOWPOLY, require_uv=True)
        info = bl.mesh_info(obj)
        if not info["uv_layers"]:
            raise HPError("no_uv", "the lowpoly has no UV map; unwrap it (non-overlapping UV0) before hp new")
        bl.export_glb(obj, p.mesh_path)
        if high:
            bl.reset_scene()
            hobj = bl.import_as_single_mesh(high, bl.HIGHPOLY)
            bl.export_glb(hobj, p.highpoly_path)
            from .standard import store_pieces
            pieces = store_pieces(p, high)
        # radii from the largest object, so props laid out apart in one file bake like each one alone;
        # --bevel / --ao-distance / --curv-distance set them in metres
        diag = info.get("largest_part_diagonal") or math.dist(info["bbox_min"], info["bbox_max"])
        b = p.data["bake"]
        auto = {"bevel_radius": 0.012 * diag, "ao_distance": 0.3 * diag, "curv_distance": 0.03 * diag}
        radius_from = "largest object diagonal" if info.get("largest_part_diagonal") else "mesh diagonal"
        if high and pieces:
            # a wall of stones or a tiled roof: radii that suit one stone, or every joint fills up
            info["high_pieces"] = pieces
            w = pieces["width"]
            auto = {"bevel_radius": min(auto["bevel_radius"], 0.025 * w), "ao_distance": min(auto["ao_distance"], 1.2 * w),
                    "curv_distance": min(auto["curv_distance"], 0.08 * w)}
            radius_from = f"highpoly pieces ({pieces['count']}, about {w:.2f} m wide)"
        b["bevel_radius"] = round(a.bevel if a.bevel is not None else auto["bevel_radius"], 4)
        b["ao_distance"] = round(a.ao_distance if a.ao_distance is not None else auto["ao_distance"], 4)
        b["curv_distance"] = round(a.curv_distance if a.curv_distance is not None else auto["curv_distance"], 4)
        b["radius_from"] = "arguments" if None not in (a.bevel, a.ao_distance, a.curv_distance) else radius_from
        if high:
            b["maps"].append("normal_ts")
        p.data["mesh"].update(info)
        p.data["sets"] = [{"name": a.set_name, "materials": [m for m in info["materials"] if m]}]
        p.save()
    except BaseException:
        # a failed `new` leaves nothing behind, so the same command can simply be run again
        shutil.rmtree(out, ignore_errors=True)
        raise
    rep = _run_check(p, obj_already=None)
    out = {"ok": True, "project": str(p.root), "mesh": info, "bake_settings": b, "check": rep}
    if getattr(a, "ready", False):
        out["ready"] = _make_ready(p.root, a.preset, getattr(a, "look", None))
    return out


_PROJECT_DIRS = {"mesh", "bakes", "sets", "history", "locks", "cache", "export"}


def _clear_unfinished(out: Path, force: bool):
    """A folder an earlier `hp new` left half made (no project.json) is removed: automatically when it
    holds only HandPaint's own empty folders, with --force otherwise. A real project is never removed."""
    if not out.exists() or not any(out.iterdir()):
        return
    if (out / "project.json").exists():
        raise HPError("exists", f"{out} is already a HandPaint project; pick another --out "
                      "(hp new never replaces a project)")
    names = {x.name for x in out.iterdir()}
    only_ours = names <= _PROJECT_DIRS and not any(f.is_file() for d in out.iterdir() if d.is_dir()
                                                   for f in d.rglob("*"))
    if only_ours or force:
        shutil.rmtree(out)
        log(f"removed the unfinished folder {out.name} left by an earlier hp new")
        return
    raise HPError("exists", f"{out} already exists, is not empty and is not a HandPaint project; "
                  "pass --force to replace it, or pick another --out")


def cmd_doctor(a):
    """Environment report: Python 3.11, bpy 4.2.0, numpy, Pillow, scipy, jsonschema, and Blender loading."""
    from . import envcheck

    rep = envcheck.report(deep=not a.quick)
    rep["handpaint"] = VERSION
    rep["handpaint_folder"] = str(Path(__file__).resolve().parent.parent)
    log("HandPaint " + VERSION)
    envcheck._print_report(rep)
    if not rep["ok"]:
        raise HPError("environment", "the HandPaint Python is not complete; run setup.cmd (Windows) or setup.sh",
                      report=rep)
    return rep


def _default_look():
    f = Path(__file__).resolve().parent.parent / "settings.json"
    try:
        return json.loads(f.read_text(encoding="utf-8")).get("default_look") or "none"
    except (OSError, ValueError):
        return "none"


def _make_ready(root, preset="basic", look=None):
    """bake, ink lines, the preset stack and a first texture, so the editor opens on a painted asset"""
    steps = {}
    for argv in (["bake", str(root)], ["lineart", "generate", str(root)],
                 ["stack-init", str(root), "--preset", preset], ["evaluate", str(root)]):
        log(f"hp {' '.join(argv[:2])} …")
        sa = build_parser().parse_args(argv)
        r = sa.fn(sa)
        steps[argv[0] if argv[0] != "lineart" else "lineart"] = {k: r.get(k) for k in ("ok", "seconds", "file", "files")
                                                                  if isinstance(r, dict) and k in r}
        if argv[0] == "stack-init" and preset == "basic":
            lk = look or _default_look()
            if lk and lk != "none":
                from . import looks
                log(f"hp look apply {lk} …")
                looks.apply(Project.open(root), lk)
                steps["look"] = lk
    return steps


def cmd_info(a):
    return Project.open(a.project).summary()


def cmd_validate(a):
    p = Project.open(a.project)
    missing = [str(f) for f in [p.mesh_path, p.highpoly_path] if f and not f.exists()]
    if missing:
        raise HPError("missing_file", "project files are missing", files=missing)
    return {"ok": True, "project": str(p.root)}


def _run_check(p: Project, obj_already=None):
    bl = _bl()
    bl.reset_scene()
    obj = bl.import_as_single_mesh(p.mesh_path, bl.LOWPOLY)
    rep = bl.check(obj, p.data["texture_size"])
    label = rep.pop("_label")
    layout = p.root / "cache" / "uv_layout.png"
    layout.parent.mkdir(exist_ok=True)
    bl.save_uv_layout(obj, layout, min(p.data["texture_size"], 1024), label=label)
    rep["uv_layout"] = str(layout)
    (p.root / "cache" / "check.json").write_text(json.dumps(rep, indent=2) + "\n", encoding="utf-8")
    return rep


def cmd_check(a):
    p = Project.open(a.project)
    return _run_check(p)


def cmd_bake(a):
    p = Project.open(a.project)
    p.require_draft()
    set_name = p.resolve_set(a.set)
    s = dict(p.data["bake"])
    if a.samples:
        s["samples"] = a.samples
    for key, val in (("bevel_radius", a.bevel), ("ao_distance", getattr(a, "ao_distance", None)),
                     ("curv_distance", getattr(a, "curv_distance", None))):
        if val is not None:
            if val <= 0:
                raise HPError("bad_args", f"{key} must be more than 0 (metres)")
            s[key] = val
            p.data["bake"][key] = val
    maps = a.maps.split(",") if a.maps else s["maps"]
    bad = [m for m in maps if m not in BAKE_MAPS]
    if bad:
        raise HPError("unknown_map", f"unknown map(s): {', '.join(bad)}", known=list(BAKE_MAPS))
    size = a.size or p.data["texture_size"]
    # relief and part come from the position bake, so asking for them means baking position
    extra = {"relief", "part"} & set(maps)
    maps = [m for m in maps if m not in extra]
    if extra and "position" not in maps:
        maps.append("position")
    _check_bake_size(p, set_name, size, maps)
    try:   # cracks drawn by 0.1.12 or before stay where they are on the new bake
        from .generators import keep_crack_paths
        keep_crack_paths(p, set_name)
    except (HPError, OSError, KeyError) as e:
        log(f"crack paths not kept: {e}")
    done = _bl().bake_maps(p.mesh_path, p.bake_dir(set_name), size, s, maps,
                           high_path=p.highpoly_path, log=log)
    if "relief" in done:
        from .standard import write_parts
        n = write_parts(p, set_name)
        if n:
            done["part"] = {"file": str(p.bake_path(set_name, "part")), "bits": 16, "from_highpoly": True, "pieces": n}
    used = {k: s.get(k) for k in ("bevel_radius", "ao_distance", "curv_distance", "samples")}
    _record_bakes(p, set_name, size, {m: {**r, "size": size, "settings_used": used} for m, r in done.items()}, used)
    p.save()
    log("bake radii (metres): " + ", ".join(f"{k}={v}" for k, v in used.items()))
    regenerated = []
    try:   # image layers made from the bakes (smart materials) follow the new bake
        from .generators import regen
        from .stack import Stack
        if Stack(p, set_name).data is not None:
            regenerated = regen(p, set_name)
    except HPError as e:
        log(f"generated layers not remade: {e}")
    return {"ok": True, "set": set_name, "size": size, "maps": done, "settings_used": used,
            **({"regenerated_layers": [r["layer"] for r in regenerated]} if regenerated else {}),
            "note": "ao_distance is used by the ao and thickness maps; curv_distance by curvature, which the "
                    "cavity and edge_highlight layers both read; bevel_radius rounds normals for ao, curvature, normal_os"}


def _check_bake_size(p, set_name, size, maps):
    """All maps of a set are read together, so they share one size: stop before a partial bake breaks that."""
    from PIL import Image

    other = {}
    new = {*maps, *(("relief", "part") if "position" in maps else ())}      # those two are remade with position
    for m in BAKE_MAPS:
        f = p.bake_path(set_name, m)
        if m not in new and f.exists():
            with Image.open(f) as im:
                if im.size[0] != size:
                    other[m] = im.size[0]
    if other:
        raise HPError("mixed_bake_size", f"this bakes at {size} px but set '{set_name}' already has "
                      + ", ".join(f"{m} at {n}" for m, n in other.items())
                      + f"; bake all maps at {size}, or leave out --size", have=other, asked=size)


def _record_bakes(p, set_name, size, maps, used=None):
    """Merge the records of `maps` into project.json; the other maps keep theirs. Files are kept relative."""
    rec = p.data.setdefault("bakes", {}).setdefault(set_name, {})
    rec["size"] = size
    recs = rec.setdefault("maps", {})
    recs.update(maps)
    for m in [m for m in recs if not p.bake_path(set_name, m).exists()]:
        del recs[m]
    for m, r in recs.items():
        r["file"] = p.bake_path(set_name, m).relative_to(p.root).as_posix()
    if used is not None:
        rec["settings_used"] = used


def cmd_bake_import(a):
    from PIL import Image

    p = Project.open(a.project)
    p.require_draft()
    set_name = p.resolve_set(a.set)
    if a.map not in BAKE_MAPS:
        raise HPError("unknown_map", f"unknown map '{a.map}'", known=list(BAKE_MAPS))
    src = Path(a.file).resolve()
    if not src.exists():
        raise HPError("missing_file", f"{src} does not exist")
    with Image.open(src) as im:
        w, h = im.size
    size = p.data["texture_size"]
    if (w, h) != (size, size) and not a.any_size:
        raise HPError("wrong_size", f"{src.name} is {w}x{h}, project textures are {size}x{size}")
    dst = p.bake_path(set_name, a.map)
    if src.suffix.lower() == ".png":
        copy_into(src, dst)
    else:
        dst.parent.mkdir(parents=True, exist_ok=True)
        Image.open(src).convert("RGB").save(dst)
    _record_bakes(p, set_name, p.data.get("bakes", {}).get(set_name, {}).get("size", size),
                  {a.map: {"imported_from": src.name, "size": w}})
    p.save()
    return {"ok": True, "set": set_name, "map": a.map, "file": str(dst)}


def cmd_render(a):
    p = Project.open(a.project)
    set_name = p.resolve_set(a.set)
    from .sheet import contact_sheet
    if not a.bakes:
        return _render_stack(a, p, set_name)

    bdir = p.bake_dir(set_name)
    maps = [m for m in BAKE_MAPS if (bdir / f"{m}.png").exists()]
    if not maps:
        raise HPError("no_bakes", f"set '{set_name}' has no baked maps; run hp bake first")
    cams = a.camera.split(",")
    _saved_cameras(p, cams)
    vdir = p.root / "cache" / "preview"
    views = {}
    for cam in cams:
        views[cam] = _bl().render_maps_on_mesh(p.mesh_path, bdir, maps, vdir, camera=cam,
                                               res=a.res, log=log)
    check_file = p.root / "cache" / "check.json"
    chk = json.loads(check_file.read_text(encoding="utf-8")) if check_file.exists() else None
    notes = [f"{p.name}  ·  {p.data['mesh'].get('triangles', '?')} tris  ·  "
             f"texture {p.data['texture_size']} px  ·  set '{set_name}'  ·  bevel "
             f"{p.data['bake']['bevel_radius']} m"]
    if chk:
        notes.append(f"UV: {chk['uv_islands']} islands, {int(chk['uv_used'] * 100)}% used, "
                     f"min padding {chk['min_padding_px']} px, overlap {chk['uv_overlap_px']} px, "
                     f"{'no problems' if chk['ok'] else '; '.join(chk['problems'])}"
                     + (f"; note: {'; '.join(chk['warnings'])}" if chk.get('warnings') else ""))
    rows = [("Bake maps (UV space)", [(m, bdir / f"{m}.png") for m in maps])]
    for cam in cams:
        rows.append((f"On the mesh, camera {cam}", [(m, Path(views[cam][m])) for m in maps]))
    if chk and Path(chk["uv_layout"]).exists():
        rows[0][1].append(("uv layout", Path(chk["uv_layout"])))
    out = Path(a.out).resolve() if a.out else p.root / "cache" / f"bakes_{set_name}.png"
    contact_sheet(f"HandPaint bake check: {p.name}", rows, out, tile=a.tile, notes=notes)
    return {"ok": True, "sheet": str(out), "views": views}


def _render_stack(a, p, set_name):
    from .sheet import contact_sheet
    from .stack import Stack

    st = Stack(p, set_name)
    st.ensure()
    final, steps = _evaluate(p, st, keep_steps=True)
    cams = a.camera.split(",")
    _saved_cameras(p, cams)
    vdir = p.root / "cache" / "preview"
    bl = _bl()
    imgs = {"final": final}
    if a.steps:
        imgs.update({f"{i + 1:02d}_{l['id']}": f for i, (l, f) in enumerate(steps)})
    extra = _region_images(p, st) if getattr(a, "regions", False) else {}
    imgs.update(extra)
    views = bl.render_textures(p.mesh_path, imgs, vdir, cameras=cams, res=a.res,
                               lighting="flat", log=log)
    game = bl.render_textures(p.mesh_path, {"final": final}, vdir, cameras=cams[:1], res=a.res,
                              lighting="game", log=log) if a.game else {}
    rows = []
    if a.steps:
        rows.append(("Layer by layer (each picture adds one layer, bottom of the stack first)",
                     [(f"+ {l['id']} {l['name']} ({l['blend']}, {l['opacity']:.2f})",
                       Path(views[cams[0]][f"{i + 1:02d}_{l['id']}"])) for i, (l, f) in enumerate(steps)]))
    if extra:
        rows.append(("Regions (one colour per region) and ink alone",
                     [("regions on mesh", Path(views[cams[0]]["regions"])),
                      ("ink on mesh", Path(views[cams[0]]["ink"])),
                      ("regions (UV)", extra["regions"]), ("ink (UV)", extra["ink"])]))
    finals = [(f"{c}, unlit", Path(views[c]["final"])) for c in cams]
    if game:
        finals.append((f"{cams[0]}, game light", Path(game[cams[0]]["final"])))
    finals.append(("albedo (UV)", final))
    rows.append(("Result", finals))
    pal = st.data["palettes"]
    notes = [f"{p.name}  ·  set '{set_name}'  ·  {len(st.data['layers'])} layers  ·  state {p.data['state']}"]
    for m, roles in pal.items():
        notes.append(f"{m}: " + "  ".join(f"{r} {c}" for r, c in roles.items()))
    out = Path(a.out).resolve() if a.out else p.root / "cache" / f"stack_{set_name}.png"
    contact_sheet(f"HandPaint stack preview: {p.name}", rows, out, tile=a.tile, notes=notes)
    return {"ok": True, "sheet": str(out), "albedo": str(final), "views": views, "game": game}


# --------------------------------------------------------------------------- step 2: stack
def _stack(a, need=True):
    from .stack import Stack

    p = Project.open(a.project)
    st = Stack(p, p.resolve_set(getattr(a, "set", None)))
    if need:
        st.ensure()
    return p, st


def _json_arg(txt, what):
    if txt is None:
        return None
    if txt == "none":
        return "none"
    try:
        return json.loads(txt)
    except json.JSONDecodeError as e:
        raise HPError("bad_json", f"--{what} is not valid JSON: {e}") from None


def _layer_view(l):
    out = {k: l[k] for k in ("id", "name", "type", "enabled", "opacity", "blend", "mask", "params")}
    if l.get("carve"):
        out["carve"] = l["carve"]
    if l.get("material_params"):
        out["material_params"] = l["material_params"]
    return out


def cmd_stack_init(a):
    p, st = _stack(a, need=False)
    st.init(a.preset, force=a.force)
    return {"ok": True, "set": st.set, "palettes": st.data["palettes"],
            "layers": [_layer_view(l) for l in st.data["layers"]]}


def cmd_layer(a):
    p, st = _stack(a)
    act = a.layer_cmd
    if act == "list":
        return {"ok": True, "set": st.set, "state": p.data["state"],
                "layers": [_layer_view(l) for l in st.data["layers"]], "bottom_first": True}
    if act == "add":
        params = _json_arg(a.params, "params")
        if a.type == "image" and isinstance(params, dict) and params.get("recipe"):
            from .generators import GENERATORS
            g = params["recipe"].get("gen") if isinstance(params["recipe"], dict) else None
            if g in GENERATORS:
                params.setdefault("kind", GENERATORS[g][0])
        l = st.add(a.type, name=a.name, params=params, blend=a.blend,
                   opacity=a.opacity, mask=_json_arg(a.mask, "mask") if a.mask != "none" else None,
                   index=a.index)
        out = {"ok": True, "layer": _layer_view(l)}
        if l["type"] == "image" and l["params"].get("recipe"):
            from .generators import regen
            out["generated"] = regen(p, st.set, only=[l["id"]], new=[l["id"]])
            from .stack import Stack
            out["layer"] = _layer_view(Stack(p, st.set).find(l["id"])[1])
        return out
    if act == "update":
        enabled = None if a.enabled is None else a.enabled == "true"
        params = _json_arg(a.params, "params")
        l = st.update(a.layer, params=params, name=a.name, blend=a.blend,
                      opacity=a.opacity, enabled=enabled, mask=_json_arg(a.mask, "mask"))
        out = {"ok": True, "layer": _layer_view(l)}
        if l["type"] == "image" and l["params"].get("recipe") and isinstance(params, dict) and "recipe" in params:
            from .generators import regen
            out["generated"] = regen(p, st.set, only=[l["id"]])
        return out
    if act == "remove":
        return {"ok": True, "removed": _layer_view(st.remove(a.layer))}
    if act == "move":
        st.move(a.layer, a.to)
        return {"ok": True, "layers": [l["id"] for l in st.data["layers"]]}
    raise HPError("bad_command", act)


def cmd_mask_set(a):
    p, st = _stack(a)
    l = st.update(a.layer, mask=_json_arg(a.mask, "mask"))
    return {"ok": True, "layer": _layer_view(l)}


def cmd_palette(a):
    if a.palette_cmd == "extract":
        return cmd_palette_extract(a)
    p, st = _stack(a)
    if a.palette_cmd == "set":
        st.set_palette(a.material, a.role, a.color)
    elif a.palette_cmd == "tint":
        st.tint_palette(a.material, a.color)
    return {"ok": True, "set": st.set, "palettes": st.data["palettes"]}


# --------------------------------------------------------------------------- step 6: library
def _crop_arg(txt):
    if not txt:
        return None
    try:
        v = [int(float(x)) for x in txt.split(",")]
        assert len(v) == 4 and v[2] > v[0] and v[3] > v[1]
        return v
    except (ValueError, AssertionError):
        raise HPError("bad_args", "--crop is x0,y0,x1,y1 in pixels") from None


def cmd_palette_extract(a):
    from .palette_extract import extract, swatch
    from .stack import Stack

    img = Path(a.image)
    if not img.exists():
        raise HPError("not_found", f"no image at {img}")
    crop = _crop_arg(a.crop)
    res = extract(img, k=a.k, crop=crop)
    out = {"ok": True, "image": str(img), **res}
    if a.out:
        out["swatch"] = swatch(res, Path(a.out).resolve(), ref_path=img, crop=crop)
    if a.project:
        if not a.material:
            raise HPError("bad_args", "--project needs --material: which material gets the palette")
        p = Project.open(a.project)
        st = Stack(p, p.resolve_set(a.set))
        st.ensure()
        p.require_draft()
        if a.material not in st.data["palettes"]:
            raise HPError("unknown_material", f"no material '{a.material}'", known=list(st.data["palettes"]))
        import copy
        prev = copy.deepcopy(st.data)
        st.data["palettes"][a.material] = dict(res["palette"])
        st._save(f"palette extract {img.name} -> {a.material}", prev)
        out["applied_to"] = {"set": st.set, "material": a.material}
    if a.save_as:
        from . import library

        e = {"schema_version": library.LIB_VERSION, "name": a.save_as, "group": a.group or "stone",
             "label": a.save_as.replace("_", " "),
             "description": f"Palette trích từ ảnh {img.name}", "source": "saved",
             "saved_from": {"image": img.name, "time": now()},
             "palette": res["palette"], "pattern": {"type": "none"}, "layer_params": {}}
        if a.group:
            base = library.load(a.group) if a.group in library.BUILTINS else {}
            if base:
                e["pattern"], e["layer_params"] = base["pattern"], base["layer_params"]
        library.ensure_builtins()
        f = library._mat_dir() / f"{a.save_as}.json"
        if f.exists() and not a.force:
            raise HPError("exists", f"library already has '{a.save_as}'; pass --force to replace it")
        library.validate(e)
        f.write_text(json.dumps(e, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        out["saved"] = a.save_as
    return out


def cmd_material(a):
    from . import library

    c = a.material_cmd
    if c == "list":
        rows = library.list_all(a.group)
        return {"ok": True, "library": str(library.lib_dir()), "count": len(rows), "materials": rows}
    if c == "show":
        return {"ok": True, "material": library.load(a.name)}
    if c == "apply":
        p = Project.open(a.project)
        set_name = p.resolve_set(a.set)
        from .stack import Stack
        mats = Stack(p, set_name).materials()
        targets = mats if a.material in (None, "all") and len(mats) == 1 else (
            mats if a.material == "all" else [m for m in (a.material or "").split(",") if m])
        if not targets:
            raise HPError("bad_args", "this set has several materials; pass --material NAME (or all)",
                          known=mats)
        return library.apply(p, set_name, a.name, targets)
    if c == "save-from":
        p = Project.open(a.project)
        return library.save_from(p, p.resolve_set(a.set), a.material, a.as_name, group=a.group,
                                 label=a.label, description=a.description, force=a.force)
    raise HPError("bad_command", c)


def _map_arg(txt):
    if not txt:
        return None
    out = {}
    for part in txt.split(","):
        if "=" not in part:
            raise HPError("bad_args", "--map is slot=material,slot=material")
        k, v = part.split("=", 1)
        out[k.strip()] = v.strip()
    return out


def cmd_smart(a):
    """Smart materials: save a whole layer stack, put it on another model after import + bake."""
    from . import smart

    c = a.smart_cmd
    if c == "list":
        rows = smart.list_all()
        return {"ok": True, "library": str(smart.smart_dir()), "count": len(rows), "smart_materials": rows}
    if c == "show":
        return {"ok": True, "smart_material": smart.load(a.name)}
    if c == "generators":
        from .generators import describe
        return {"ok": True, "generators": describe()}
    if c == "delete":
        return smart.delete(a.name)
    p = Project.open(a.project)
    set_name = p.resolve_set(a.set)
    if c == "save-from":
        return smart.save_from(p, set_name, a.as_name, label=a.label, description=a.description,
                               keep_uv=a.keep_uv, force=a.force)
    if c == "apply":
        out = smart.apply(p, set_name, a.name, mapping=_map_arg(a.map), keep_style=a.keep_style, scale=a.scale,
                          to=[x.strip() for x in (a.to or "").split(",") if x.strip()] or None)
        if not a.no_evaluate:
            from .stack import Stack
            p = Project.open(a.project)
            final, _ = _evaluate(p, Stack(p, set_name))
            out["albedo"] = str(final)
        return out
    if c == "regen":
        from .generators import regen
        p.require_draft()
        only = [x for x in (a.layer or "").split(",") if x] or None
        done = regen(p, set_name, only)
        out = {"ok": True, "set": set_name, "generated": done}
        if done and not a.no_evaluate:
            from .stack import Stack
            final, _ = _evaluate(p, Stack(p, set_name))
            out["albedo"] = str(final)
        return out
    raise HPError("bad_command", c)


def cmd_ref(a):
    """Reference picture -> smart material: analyze, draft a stack, compare the result (handpaint/reference.py)."""
    from . import reference

    crop = [int(v) for v in a.crop.split(",")] if getattr(a, "crop", None) else None
    img = str(Path(a.image).expanduser().resolve())
    if a.ref_cmd == "analyze":
        return reference.analyze(img, crop=crop, size_m=a.size_m, sheet_out=a.out)
    p = Project.open(a.project)
    set_name = p.resolve_set(a.set)
    if a.ref_cmd == "draft":
        out = reference.draft(p, set_name, a.material, image=img, crop=crop, size_m=a.size_m,
                              replace=a.replace, max_accents=a.max_accents, save_as=a.save_as,
                              label=a.label, force=a.force, fit_steps=a.fit_steps)
        if not a.no_evaluate:
            from .stack import Stack
            p = Project.open(a.project)
            final, _ = _evaluate(p, Stack(p, set_name))
            out["albedo"] = str(final)
        return out
    if a.ref_cmd == "compare":
        out_png = a.out or str(p.root / "cache" / set_name / f"ref_compare_{a.material}.png")
        return reference.compare(p, set_name, a.material, img, crop=crop, size_m=a.size_m, out_png=out_png,
                                 evaluate=not a.no_evaluate)
    raise HPError("bad_command", a.ref_cmd)


def cmd_history(a):
    p, st = _stack(a, need=False)
    return {"ok": True, "set": st.set, "history": st.history()}


def cmd_undo(a):
    p, st = _stack(a, need=False)
    ops = []
    for _ in range(max(1, a.steps)):
        try:
            ops.append(st.undo())
        except HPError as e:
            if e.code == "nothing_to_undo" and ops:
                break
            raise
    return {"ok": True, "set": st.set, "undone": ops if len(ops) > 1 else ops[0],
            "remaining_history": len(st.history())}


def _evaluate(p, st, keep_steps=False, flat=False):
    from .evaluate import evaluate, save_rgb
    from .maps import Bakes

    bakes = Bakes(p.bake_dir(st.set), st.materials())
    for need in ("id", "normal_os", "ao", "curvature", "position"):
        if not bakes.has(need):
            raise HPError("no_bakes", f"map '{need}' is not baked for set '{st.set}'; run hp bake")
    ctx = _ctx(p, st.set)
    rgb, steps = evaluate(st.data, bakes, st.materials(), keep_steps=keep_steps, ctx=ctx)
    out_dir = p.root / "cache" / st.set
    out_dir.mkdir(parents=True, exist_ok=True)
    final = out_dir / "albedo.png"
    save_rgb(rgb, final)
    from . import shader as shader_mod

    if flat or shader_mod.get(p)["light_mode"] == "cel":
        # cel mode: the same paint without the form light layer; the game shader lights it
        flat_rgb, _ = evaluate(st.data, bakes, st.materials(), ctx={**ctx, "skip_types": ("form_light",)})
        save_rgb(flat_rgb, out_dir / "albedo_flat.png")
    step_files = []
    for i, (layer, img) in enumerate(steps):
        f = out_dir / f"step_{i + 1:02d}_{layer['id']}.png"
        save_rgb(img, f)
        step_files.append((layer, f))
    return final, step_files


def warm_caches(root) -> None:
    """Decode the bakes and build the noise images for every set, writing nothing.
    The editor server calls this when a project opens, so the first edit is quick too."""
    from .evaluate import evaluate
    from .maps import Bakes
    from .stack import Stack

    p = Project.open(Path(root))
    for name in p.set_names():
        try:
            st = Stack(p, name)
            bakes = Bakes(p.bake_dir(name), st.materials())
            if all(bakes.has(n) for n in ("id", "normal_os", "ao", "curvature", "position")):
                evaluate(st.data, bakes, st.materials(), ctx=_ctx(p, name))
        except Exception:  # a project that can't evaluate yet just stays cold
            pass


def cmd_evaluate(a):
    import time

    p, st = _stack(a)
    t0 = time.time()
    final, _ = _evaluate(p, st, flat=getattr(a, "flat", False))
    out = {"ok": True, "set": st.set, "albedo": str(final), "seconds": round(time.time() - t0, 2)}
    flat = p.root / "cache" / st.set / "albedo_flat.png"
    from . import shader as shader_mod
    if flat.exists() and (getattr(a, "flat", False) or shader_mod.get(p)["light_mode"] == "cel"):
        out["albedo_flat"] = str(flat)
    return out


# --------------------------------------------------------------------------- images: base colour, frozen light
def _images_dir(p, set_name):
    d = p.root / "sets" / set_name / "images"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _next_image_name(d, stem):
    n = 1
    while (d / f"{stem}_{n:02d}.png").exists():
        n += 1
    return f"{stem}_{n:02d}.png"


def _is_imported_basecolor(layer):
    return layer["type"] == "image" and str(layer["params"].get("file", "")).startswith("images/basecolor_")


def cmd_basecolor_import(a):
    """Put a picture (PNG, JPG, TGA...) made for this mesh's UVs into the stack as the base colour."""
    from PIL import Image

    from .stack import Stack

    p = Project.open(a.project)
    p.require_draft()
    set_name = p.resolve_set(a.set)
    st = Stack(p, set_name)
    st.ensure()
    src = Path(a.image)
    if not src.exists():
        raise HPError("no_file", f"{src} not found")
    try:
        im = Image.open(src)
        im.load()
    except Exception as e:
        raise HPError("bad_image", f"cannot read {src.name} as an image: {e}")
    size = p.data["bakes"].get(set_name, {}).get("size", p.data["texture_size"])
    has_alpha = im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info)
    im = im.convert("RGBA" if has_alpha else "RGB")
    if a.flip_v:
        im = im.transpose(Image.FLIP_TOP_BOTTOM)
    resized = im.size != (size, size)
    if resized:
        im = im.resize((size, size), Image.LANCZOS)
    d = _images_dir(p, set_name)
    name = _next_image_name(d, "basecolor")
    im.save(d / name)
    mask = None
    if a.material:
        mats = [m.strip() for m in a.material.split(",") if m.strip()]
        mask = {"material": mats if len(mats) > 1 else mats[0]}
    layers = st.data["layers"]
    if a.index is not None:
        index = a.index
    else:
        # above the palette and region colours, below every lighting, wear and ink layer
        idx = [i for i, l in enumerate(layers) if l["type"] in ("fill", "base_palette", "region_fill")]
        index = (max(idx) + 1) if idx else 0
        while index < len(layers) and _is_imported_basecolor(layers[index]):
            index += 1                      # pictures imported one after another stack in that order
    spec = {"ltype": "image", "name": a.name or f"base color ({src.name})",
            "params": {"file": f"images/{name}", "kind": "rgba" if has_alpha else "color"},
            "opacity": a.opacity, "mask": mask}
    layer = st.insert_many(f"basecolor import {name}", [spec], index)[0]
    final, _ = _evaluate(p, st)
    out = {"ok": True, "set": set_name, "layer": _layer_view(layer), "index": index, "file": str(d / name),
           "size": size, "albedo": str(final)}
    if resized:
        out["note"] = f"image resized to {size}x{size} to match the bakes"
    return out


def _pbr_files(a):
    from .pbr import ROLES, scan_dir

    files = {}
    if a.dir:
        d = Path(a.dir)
        if not d.is_dir():
            raise HPError("no_file", f"{d} is not a folder")
        files.update(scan_dir(d))
    for r in ROLES:
        v = getattr(a, r, None)
        if v:
            files[r] = Path(v)
    return files


def cmd_pbr_import(a):
    """Turn a PBR texture set made for this mesh's UVs into hand-painted layers: the albedo as the base
    colour, and AO, normal/height, roughness and metallic as tone layers that paint shadow, light, edge
    highlights and shine into the albedo in flat steps. The maps never reach the game shader."""
    import numpy as np

    from . import pbr
    from .stack import Stack

    p = Project.open(a.project)
    p.require_draft()
    set_name = p.resolve_set(a.set)
    st = Stack(p, set_name)
    st.ensure()
    files = {}
    texture = getattr(a, "texture", None)
    if texture:
        from . import assets
        files.update(assets.texture_files(texture))
    files.update(_pbr_files(a))
    only = [r.strip() for r in (getattr(a, "only", None) or "").split(",") if r.strip()]
    if only:
        bad = [r for r in only if r not in pbr.ROLES]
        if bad:
            raise HPError("unknown_pbr_map", f"unknown map(s) {bad}", known=list(pbr.ROLES))
        files = {k: v for k, v in files.items() if k in only}
    if not files:
        raise HPError("no_pbr_maps", "give --texture, --dir with the maps or at least one of --albedo --ao "
                      "--height --normal --roughness --metallic (names like *_AO.png, *_Normal.png are found by --dir)")
    slot = pbr.check_slot(getattr(a, "slot", None))
    size = p.data["bakes"].get(set_name, {}).get("size", p.data["texture_size"])
    set_dir = p.root / "sets" / set_name
    projection = getattr(a, "projection", None) or ("triplanar" if texture else "uv")
    sampler, info = None, {"mode": "uv"}
    if projection == "triplanar":
        from .maps import Bakes
        bk = Bakes(p.root / "bakes" / set_name, p.data["mesh"]["materials"])
        if not bk.has("position") or not bk.has("normal_os"):
            raise HPError("missing_map", "triplanar needs the position and normal_os bakes; run hp bake first")
        bmin = np.array(p.data["mesh"]["bbox_min"], np.float32)
        bsize = np.array(p.data["mesh"].get("bbox_size") or p.data["mesh"]["size"], np.float32)
        pos_m = bk.raw("position")[..., :3] * bsize + bmin
        tile = float(getattr(a, "tile", None) or 1.0)
        if tile <= 0:
            raise HPError("bad_value", "--tile is a length in metres above 0")
        sampler = pbr.triplanar_sampler(pos_m, bk.normal(), tile)
        info = {"mode": "triplanar", "tile_m": tile, "texture": texture}
        if pos_m.shape[0] != size:
            size = pos_m.shape[0]
    res = pbr.import_maps(set_dir, files, size, flip_v=a.flip_v, normal_format=a.normal_format, slot=slot,
                          sampler=sampler, info=info)
    have = set(pbr.read_manifest(set_dir, slot)["maps"])
    out = {"ok": True, "set": set_name, "maps": {r: str(Path(f).name) for r, f in files.items()},
           "stored": res["maps"], "normal_format": res["normal_format"], "notes": res["notes"],
           "projection": info, "slot": slot}
    if a.no_layers:
        out["layers"] = []
        return out
    mask = None
    if a.material:
        mats = [m.strip() for m in a.material.split(",") if m.strip()]
        mask = {"material": mats if len(mats) > 1 else mats[0]}
    specs = []
    if "albedo" in have and not a.keep_base:
        d = _images_dir(p, set_name)
        name = _next_image_name(d, "pbr_albedo")
        import shutil
        shutil.copyfile(pbr.pbr_dir(set_dir, slot) / "albedo.png", d / name)
        specs.append({"ltype": "image", "name": f"{pbr.layer_prefix(slot)} màu nền (albedo)",
                      "params": {"file": f"images/{name}", "kind": "color"}, "opacity": 1.0, "mask": mask})
    for spec in pbr.recipe(have, a.strength, slot):
        spec["mask"] = mask
        specs.append(spec)
    # one undo step: drop the layers of an earlier import, then add the new ones above the palette layers
    import copy
    prev = copy.deepcopy(st.data)
    layers = st.data["layers"]
    old = [l["id"] for l in layers if str(l.get("name", "")).startswith(pbr.layer_prefix(slot))]
    st.data["layers"] = [l for l in layers if l["id"] not in old]
    layers = st.data["layers"]
    if a.index is not None:
        index = a.index
    else:
        idx = [i for i, l in enumerate(layers) if l["type"] in ("fill", "base_palette", "region_fill", "color_variation")
               or (l["type"] == "image" and l.get("params", {}).get("kind") == "color")]
        index = (max(idx) + 1) if idx else 0
    made = [st._new_layer(index=index + k, **spec) for k, spec in enumerate(specs)]
    # the albedo brings its own stone joints: switch off the tool's own pattern ink so lines don't double
    switched = []
    if "albedo" in have and not a.keep_base and not a.keep_pattern_ink and mask is None and not slot:
        for l in st.data["layers"]:
            if l["type"] == "lineart" and l.get("enabled", True) and \
                    set(l["params"].get("sources") or []) == {"pattern"}:
                l["enabled"] = False
                switched.append(l["id"])
    # with a material: the albedo brings its own joints there, so that material's own pattern goes off
    pattern_off = []
    if "albedo" in have and not a.keep_base and not a.keep_pattern_ink and mask is not None:
        try:
            from .lineart import LineArt
            la = LineArt(p, set_name)
            if la.regions is not None:
                mats = mask["material"] if isinstance(mask["material"], list) else [mask["material"]]
                todo = [m for m in mats if (la.regions["patterns"].get(m) or {}).get("type", "none") != "none"]
                if todo:
                    before = _texts(p, [f"sets/{set_name}/regions.json"])
                    for m in todo:
                        la.set_pattern(m, "none", {})
                    _record(p, set_name, f"pattern {','.join(todo)}=none (pbr albedo)", texts=before)
                    pattern_off = todo
        except HPError:
            pass
    st._save(f"pbr import ({', '.join(sorted(have))})", prev)
    final, _ = _evaluate(p, st)
    out.update({"layers": [_layer_view(l) for l in made], "replaced": old, "index": index, "albedo": str(final),
                "switched_off": switched, "pattern_off": pattern_off})
    if pattern_off:
        out["note"] = (f"the tool's own stone pattern on {', '.join(pattern_off)} was set to none (the albedo has "
                       "its own joints); undo twice to bring it back, or hp pattern set to choose another")
    if switched:
        out["note"] = "the tool's own stone-pattern ink was switched off (the albedo has its own joints); " \
                      "turn it back on with layer update --enabled true"
    return out


def cmd_pbr_maps(a):
    from . import pbr

    p = Project.open(a.project)
    set_name = p.resolve_set(a.set)
    sd = p.root / "sets" / set_name
    slot = pbr.check_slot(getattr(a, "slot", None))
    man = pbr.read_manifest(sd, slot)
    slots = sorted(d.name for d in pbr.pbr_dir(sd).iterdir() if d.is_dir()) if pbr.pbr_dir(sd).is_dir() else []
    at = f"@{slot}" if slot else ""
    return {"ok": True, "set": set_name, "slot": slot, "slots": slots, "maps": man.get("maps", {}),
            "normal_format": man.get("normal_format", "gl"), "projection": man.get("projection", {"mode": "uv"}),
            "derived": [f"pbr_{n}{at}" for n in ("ao", "occlusion", "height", "roughness", "gloss", "metallic",
                                                 "shine", "ridge", "groove", "lit", "shade")]}


def cmd_assets_list(a):
    from . import assets
    out = {"ok": True}
    if a.kind in (None, "alpha"):
        out["alphas"] = assets.list_alphas()
    if a.kind in (None, "texture"):
        out["textures"] = assets.list_textures()
    out["user_dir"] = str(assets.user_assets())
    return out


def cmd_assets_add(a):
    from . import assets
    return assets.add(a.path, a.kind, a.name, a.license, a.source, a.url, a.author, a.label or "",
                      a.max_size, a.force)


def cmd_assets_sheet(a):
    from . import assets
    return assets.sheet(Path(a.out))


def cmd_light_bake(a):
    """Freeze a color_light layer into image layers: the light as one picture (multiplied over the
    layers below) and, if it has one, the hand-drawn light/shadow line as another. The color_light
    layer is switched off, not removed, so it can be tuned and baked again."""
    import numpy as np
    from PIL import Image

    from .evaluate import _noise_ctx, color_light_parts, role_image
    from .maps import Bakes
    from .stack import Stack
    from .style import effective_params

    p = Project.open(a.project)
    p.require_draft()
    set_name = p.resolve_set(a.set)
    st = Stack(p, set_name)
    i, layer = st.find(a.layer)
    if layer["type"] != "color_light":
        raise HPError("wrong_layer_type", f"layer {layer['id']} is {layer['type']}; only color_light layers bake")
    bakes = Bakes(p.bake_dir(set_name), st.materials())
    ctx = _ctx(p, set_name)
    prm = effective_params(layer, ctx["knobs"])
    mid = bakes.material_index()
    role = lambda r: role_image(st.data, st.materials(), mid, r)
    H = W = bakes.size
    _noise_ctx(ctx, bakes)
    ratio, line_a, line_rgb = color_light_parts(prm, bakes, role, ctx, H, W)
    d = _images_dir(p, set_name)
    light_name = _next_image_name(d, f"light_{layer['id']}")
    Image.fromarray((np.clip(ratio / 2.0, 0, 1) * 255 + 0.5).astype(np.uint8)).save(d / light_name)
    specs = [{"ltype": "image", "name": f"{layer['name']} (đã chốt)",
              "params": {"file": f"images/{light_name}", "kind": "light"},
              "opacity": layer.get("opacity", 1.0), "mask": layer.get("mask")}]
    files = [str(d / light_name)]
    if float(line_a.max()) > 0:
        line_name = _next_image_name(d, f"line_{layer['id']}")
        rgba = np.concatenate([np.broadcast_to(line_rgb, (H, W, 3)), line_a[..., None]], -1)
        Image.fromarray((np.clip(rgba, 0, 1) * 255 + 0.5).astype(np.uint8), "RGBA").save(d / line_name)
        specs.append({"ltype": "image", "name": f"{layer['name']}: viền (đã chốt)",
                      "params": {"file": f"images/{line_name}", "kind": "rgba"},
                      "opacity": layer.get("opacity", 1.0), "mask": layer.get("mask")})
        files.append(str(d / line_name))
    new = st.insert_many(f"light bake {layer['id']}", specs, i + 1, disable=layer["id"])
    final, _ = _evaluate(p, st)
    return {"ok": True, "set": set_name, "baked_from": layer["id"], "layers": [_layer_view(l) for l in new],
            "files": files, "albedo": str(final),
            "note": f"{layer['id']} is switched off; turn it back on (and remove the baked layers) to tune it again"}


# --------------------------------------------------------------------------- step 3: line art, regions
def _px_per_m(p):
    chk = p.root / "cache" / "check.json"
    if chk.exists():
        try:
            return float(json.loads(chk.read_text(encoding="utf-8"))["texel_density"]["px_per_m_median"])
        except Exception:
            pass
    return 200.0


def _bbox(p, la=None):
    """Mesh bounding box in metres, kept in project.json once known."""
    m = p.data["mesh"]
    if "bbox_size" not in m:
        if la is not None and la.data is not None:
            m["bbox_min"], m["bbox_size"] = la.data["bbox_min"], la.data["bbox_size"]
        else:
            bl = _bl()
            bl.reset_scene()
            info = bl.mesh_info(bl.import_as_single_mesh(p.mesh_path, bl.LOWPOLY))
            m["bbox_min"], m["bbox_size"] = info["bbox_min"], [max(x, 1e-6) for x in info["size"]]
        p.save()
    return m["bbox_min"], m["bbox_size"]


def _ctx(p, set_name):
    from .lineart import LineArt
    from . import style

    la = LineArt(p, set_name)
    bmin, bsize = _bbox(p, la)
    size = p.data["bakes"].get(set_name, {}).get("size", p.data["texture_size"])
    return {"lineart": la if la.data is not None else None, "bbox_min": bmin, "bbox_size": bsize,
            "px_per_m": _px_per_m(p) * size / p.data["texture_size"], "knobs": style.get(p)["knobs"],
            "set_dir": str(p.root / "sets" / set_name)}


def _la(a, need=True):
    from .lineart import LineArt

    p = Project.open(a.project)
    la = LineArt(p, p.resolve_set(getattr(a, "set", None)))
    if need:
        la.ensure()
    return p, la


def _regions(p, la):
    from .maps import Bakes
    from .lineart import region_map

    bakes = Bakes(p.bake_dir(la.set), la.materials())
    for need in ("id", "normal_os", "position"):
        if not bakes.has(need):
            raise HPError("no_bakes", f"map '{need}' is not baked for set '{la.set}'; run hp bake")
    from . import style

    reg, dist = region_map(bakes, la, la.materials(), la.data["bbox_min"], la.data["bbox_size"],
                           style.pattern_scale(style.get(p)["knobs"]))
    return bakes, reg, dist


def _region_images(p, st):
    """Region colours and ink alone, as UV images, for the preview sheet."""
    import numpy as np
    from .evaluate import gen_layer, save_rgb
    from .lineart import region_colors_preview

    ctx = _ctx(p, st.set)
    if ctx["lineart"] is None:
        raise HPError("no_lineart", "run hp lineart generate first")
    bakes, reg, dist = _regions(p, ctx["lineart"])
    ctx["regions"], ctx["joint_dist"] = reg, dist
    out_dir = p.root / "cache" / st.set
    rp = out_dir / "regions_preview.png"
    save_rgb(region_colors_preview(reg), rp)
    ink_layers = [l for l in st.data["layers"] if l["type"] == "lineart" and l.get("enabled", True)]
    ip = out_dir / "ink_preview.png"
    if ink_layers:
        a = np.zeros(reg.shape, np.float32)
        for l in ink_layers:
            _, al = gen_layer(l, st.data, bakes, st.materials(), None, ctx)
            a = np.maximum(a, al * float(l.get("opacity", 1.0)))
        img = np.ones(a.shape + (3,), np.float32) * (1 - a[..., None] * 0.85)
        img[reg < 0] = 0.12
        save_rgb(img, ip)
    else:
        save_rgb(np.ones(reg.shape + (3,), np.float32), ip)
    return {"regions": rp, "ink": ip}


def cmd_style(a):
    from . import style

    p = Project.open(a.project)
    if a.style_cmd == "get":
        cur = style.get(p)
        return {"ok": True, **cur, "knobs_help": style.KNOBS, "presets": style.list_presets()}
    if a.style_cmd == "set":
        kv = {}
        for item in a.knobs:
            if "=" not in item:
                raise HPError("bad_args", f"write knobs as name=value, got '{item}'")
            k, v = item.split("=", 1)
            try:
                kv[k.strip()] = float(v)
            except ValueError:
                raise HPError("bad_value", f"knob {k} needs a number from 0 to 1") from None
        import copy as _copy
        style_before = _copy.deepcopy(p.data.get("style"))
        cur = style.set_knobs(p, kv, a.preset)
        for set_name in p.set_names():
            _record(p, set_name, "style " + " ".join(f"{k}={v:g}" for k, v in kv.items())
                    + (f" preset {a.preset}" if a.preset else ""), style_before=style_before or {})
        note = ("detail_density changes stone sizes; each recoloured stone keeps its colour on the stone now "
                "at the same spot (older edits made before anchors were stored stay on their old id)"
                if "detail_density" in kv else None)
        return {"ok": True, **cur, **({"note": note} if note else {})}
    if a.style_cmd == "save-preset":
        f = style.save_preset(a.name, style.get(p)["knobs"], a.note or "")
        return {"ok": True, "preset": a.name, "file": f}
    raise HPError("bad_command", a.style_cmd)


def cmd_shader(a):
    from . import shader

    p = Project.open(a.project)
    if a.shader_cmd == "get":
        return {"ok": True, "shader": shader.get(p), "help": shader.help_table(), "cel": shader.cel_materials(p)}
    if a.shader_cmd == "set":
        before = _texts(p, [shader.FILE])
        kv, cur = shader.set_values(p, a.values)
        for set_name in p.set_names():
            _record(p, set_name, "shader " + " ".join(f"{k}={v}" for k, v in kv.items()), texts=before)
        return {"ok": True, "changed": kv, "shader": cur}
    raise HPError("bad_command", a.shader_cmd)


def cmd_look(a):
    from . import looks

    if a.look_cmd == "list":
        return {"ok": True, "looks": looks.list_looks()}
    if a.look_cmd == "show":
        return {"ok": True, "look": looks.load(a.name)}
    if a.look_cmd == "apply":
        p = Project.open(a.project)
        res = looks.apply(p, a.name, [p.resolve_set(a.set)] if a.set else None, a.only)
        nxt = "hp preview --light game shows it" if res["only"] == "display" else "run hp evaluate to see it"
        return {"ok": True, **res, "next": nxt + "; hp undo takes the look back"}
    raise HPError("bad_command", a.look_cmd)


def _record(p, set_name, op, rel_files=(), style_before=None, texts=None):
    """History entry for an edit outside the stack (see Stack.record)."""
    from .stack import Stack
    st = Stack(p, set_name)
    st.record(op, files_before=texts if texts is not None else None, style_before=style_before)


def _texts(p, rels):
    out = {}
    for rel in rels:
        f = p.root / rel
        out[rel] = f.read_text(encoding="utf-8") if f.exists() else None
    return out


def cmd_lineart(a):
    import collections

    if a.la_cmd == "generate":
        p, la = _la(a, need=False)
        p.require_draft()
        size = p.data["bakes"].get(la.set, {}).get("size", p.data["texture_size"])
        ex = _bl().extract_lineart(p.mesh_path, size, a.angle)
        la.generate(ex)
        c = collections.Counter(k for s in la.data["strokes"] for k in s["kinds"])
        return {"ok": True, "set": la.set, "strokes": len(la.data["strokes"]), "by_kind": dict(c),
                "face_groups": len(la.data["groups"]), "angle_deg": a.angle,
                "patterns": la.regions["patterns"], "file": str(la.path)}
    p, la = _la(a)
    if a.la_cmd == "list":
        r3 = lambda v: [round(float(x), 3) for x in v]
        rows = [{"id": s["id"], "kinds": s["kinds"], "convex": s["convex"], "enabled": s.get("enabled", True),
                 "width": s.get("width", 1.0), "length": round(s["length"], 3),
                 "from": r3(s["pos"][0]), "to": r3(s["pos"][1])} for s in la.data["strokes"]
                if (not a.kind or a.kind in s["kinds"])]
        off = max(0, a.offset or 0)
        page = rows[off:off + a.limit] if a.limit else rows[off:]
        out = {"ok": True, "set": la.set, "count": len(rows), "offset": off, "returned": len(page), "strokes": page}
        if off + len(page) < len(rows):
            out["next_offset"] = off + len(page)
        return out
    if a.la_cmd == "edit":
        p.require_draft()
        ids = set(a.stroke.split(","))
        known = {s["id"] for s in la.data["strokes"]}
        bad = sorted(ids - known)
        if bad:
            raise HPError("unknown_stroke", f"no stroke(s) {bad}", hint="hp lineart list")
        before = _texts(p, [f"sets/{la.set}/lineart.json"])
        for s in la.data["strokes"]:
            if s["id"] in ids:
                if a.enabled is not None:
                    s["enabled"] = a.enabled == "true"
                if a.width is not None:
                    s["width"] = a.width
        la.save()
        what = ", ".join(x for x in [f"enabled={a.enabled}" if a.enabled else "", f"width={a.width}" if a.width is not None else ""] if x)
        _record(p, la.set, f"ink lines {','.join(sorted(ids))[:60]} {what}".strip(), texts=before)
        return {"ok": True, "set": la.set, "edited": sorted(ids)}
    raise HPError("bad_command", a.la_cmd)


def cmd_pattern(a):
    p, la = _la(a)
    if a.pattern_cmd == "get":
        from .lineart import PATTERN_TYPES
        return {"ok": True, "set": la.set, "patterns": la.regions["patterns"], "types": PATTERN_TYPES}
    p.require_draft()
    params = _json_arg(a.params, "params") if a.params else {}
    before = _texts(p, [f"sets/{la.set}/regions.json"])
    new = la.set_pattern(a.material, a.type, params)
    _record(p, la.set, f"pattern {a.material}={a.type}", texts=before)
    return {"ok": True, "set": la.set, "material": a.material, "pattern": new}


def cmd_region(a):
    from .lineart import region_list

    p, la = _la(a)
    if a.region_cmd == "list":
        bakes, reg, _ = _regions(p, la)
        rows = region_list(reg, bakes, la.materials(), la.data["bbox_min"], la.data["bbox_size"])
        if a.material:
            rows = [r for r in rows if r["material"] == a.material]
        ov = la.overrides()
        for r in rows:
            if r["id"] in ov:
                r["override"] = ov[r["id"]]
        return {"ok": True, "set": la.set, "count": len(rows), "regions": rows[: a.limit] if a.limit else rows}
    if a.region_cmd == "update":
        p.require_draft()
        bakes, reg, joint = _regions(p, la)
        import numpy as np

        present = {f"R{int(x):x}" for x in np.unique(reg[reg >= 0])}
        ids = a.region.split(",")
        bad = [r for r in ids if r not in present]
        if bad:
            raise HPError("unknown_region", f"no region(s) {bad}", hint="hp region list or hp inspect")
        if a.merge_into and a.merge_into not in present:
            raise HPError("unknown_region", f"no region {a.merge_into}")
        if a.merge_into and a.merge_into in ids:
            raise HPError("bad_args", "a region cannot merge into itself")
        if a.color:
            from .stack import parse_hex
            parse_hex(a.color)
        if a.role:
            from .stack import ROLES
            if a.role not in ROLES:
                raise HPError("unknown_role", a.role, known=list(ROLES))
        from .lineart import region_anchor

        before = _texts(p, [f"sets/{la.set}/regions.json"])
        # store overrides under the ids of the current pattern, each with an anchor point,
        # so they follow their stone when the stone size or pattern changes later
        ov = {k: dict(v) for k, v in la.overrides().items()}
        for rid in ids:
            if a.clear:
                ov.pop(rid, None)
                continue
            o = ov.setdefault(rid, {})
            if a.color:
                o["color"] = a.color; o.pop("role", None)
            if a.role:
                o["role"] = a.role; o.pop("color", None)
            if a.merge_into:
                o["merge_into"] = a.merge_into
                o["merge_anchor_uv"] = region_anchor(reg, joint, int(a.merge_into[1:], 16))
            if "anchor_uv" not in o or a.color or a.role:
                o["anchor_uv"] = region_anchor(reg, joint, int(rid[1:], 16))
        la.regions["overrides"] = ov
        la.save_regions()
        what = "clear" if a.clear else (a.color or (f"role {a.role}" if a.role else "") or (f"merge into {a.merge_into}" if a.merge_into else ""))
        _record(p, la.set, f"region {','.join(ids)[:60]} {what}".strip(), texts=before)
        return {"ok": True, "set": la.set, "updated": ids, "overrides": {r: ov.get(r) for r in ids}}
    raise HPError("bad_command", a.region_cmd)


def cmd_inspect(a):
    """What is at a point: material, region, joint distance, baked values."""
    import numpy as np
    from .lineart import region_name

    p, la = _la(a)
    bakes, reg, dist = _regions(p, la)
    N = bakes.size
    if a.uv:
        u, v = (float(x) for x in a.uv.split(","))
        y, x = int(np.clip((1 - v) * N, 0, N - 1)), int(np.clip(u * N, 0, N - 1))
    elif a.screen:
        sx, sy = (float(v) for v in a.screen.split(","))
        _, _, _, sm = _screen_map(p, la.set, la.materials(), a.camera, a.res)
        hit = sm.lookup(sx, sy)
        if hit is None:
            return {"ok": True, "inside": False, "screen": [sx, sy], "camera": a.camera}
        (y, x), _w = hit
    elif a.pos:
        q = np.array([float(x) for x in a.pos.split(",")], np.float32)
        P = bakes.raw("position")[..., :3] * np.array(la.data["bbox_size"], np.float32) + np.array(la.data["bbox_min"], np.float32)
        d = np.linalg.norm(P - q, axis=-1)
        d[reg < 0] = np.inf
        y, x = np.unravel_index(int(np.argmin(d)), d.shape)
    else:
        raise HPError("bad_args", "give --uv u,v, --pos x,y,z or --screen x,y --camera C --res N")
    if reg[y, x] < 0:
        return {"ok": True, "uv": [x / N, 1 - y / N], "inside": False}
    mats = la.materials()
    mi = int(bakes.material_index()[y, x])
    P = bakes.raw("position")[y, x, :3] * np.array(la.data["bbox_size"]) + np.array(la.data["bbox_min"])
    return {"ok": True, "inside": True, "uv": [round((x + .5) / N, 4), round(1 - (y + .5) / N, 4)],
            "pos": [round(float(c), 3) for c in P], "material": mats[mi] if mi < len(mats) else "?",
            "region": region_name(reg[y, x]),
            "joint_dist_m": None if not np.isfinite(dist[y, x]) else round(float(dist[y, x]), 4),
            "ao": round(float(bakes.scalar("ao")[y, x]), 3),
            "curvature": round(float(bakes.scalar("curvature")[y, x]), 3),
            "override": la.overrides().get(region_name(reg[y, x])),
            **(_layer_contrib(p, la.set, y, x) if a.layers else {})}


def _layer_contrib(p, set_name, y, x):
    """Colour at one texel after each layer, and how much each layer changed it."""
    from .evaluate import evaluate
    from .maps import Bakes
    from .stack import Stack

    st = Stack(p, set_name)
    st.ensure()
    bakes = Bakes(p.bake_dir(set_name), st.materials())
    rgb, steps = evaluate(st.data, bakes, st.materials(), keep_steps=True, ctx=_ctx(p, set_name))
    hexc = lambda c: "#" + "".join(f"{int(round(float(v) * 255)):02x}" for v in c)
    prev = [0.5, 0.5, 0.5]
    rows = []
    for layer, img in steps:
        c = img[y, x]
        rows.append({"layer": layer["id"], "name": layer["name"], "type": layer["type"], "color": hexc(c),
                     "change": round(float(sum(abs(float(c[i]) - prev[i]) for i in range(3)) / 3), 4)})
        prev = [float(v) for v in c]
    return {"final_color": hexc(rgb[y, x]), "layers": rows}



# --------------------------------------------------------------------------- step 5: agent commands
def _read_json_or_file(txt, what):
    if txt and txt.startswith("@"):
        f = Path(txt[1:])
        if not f.exists():
            raise HPError("missing_file", f"--{what} file not found", file=str(f))
        txt = f.read_text(encoding="utf-8")
    return _json_arg(txt, what)


def cmd_status(a):
    """Everything an agent needs to pick up a project: sets, bakes, stack, ink, regions, style, lock."""
    from .lineart import LineArt
    from .stack import Stack
    from . import style

    p = Project.open(a.project)
    sets = []
    problems = []
    for name in p.set_names():
        st = Stack(p, name)
        la = LineArt(p, name)
        bdir = p.bake_dir(name)
        baked = sorted(f.stem for f in bdir.glob("*.png")) if bdir.exists() else []
        missing = [m for m in ("id", "normal_os", "ao", "curvature", "position") if m not in baked]
        if missing:
            problems.append(f"set '{name}': not baked: {', '.join(missing)} (hp bake)")
        if st.data is None:
            problems.append(f"set '{name}': no layer stack (hp stack init)")
        if la.data is None:
            problems.append(f"set '{name}': no line art (hp lineart generate)")
        hist = st.history() if st.hist_dir.exists() else []
        albedo = p.root / "cache" / name / "albedo.png"
        sets.append({
            "name": name, "materials": st.materials(), "baked": baked,
            "layers": [{"id": l["id"], "name": l["name"], "type": l["type"], "enabled": l["enabled"],
                        "opacity": l["opacity"]} for l in (st.data or {}).get("layers", [])],
            "lineart_strokes": len(la.data["strokes"]) if la.data else 0,
            "patterns": (la.regions or {}).get("patterns", {}) if la.data else {},
            "region_overrides": len((la.regions or {}).get("overrides", {})) if la.data else 0,
            "edits": len(hist), "last_edit": hist[-1] if hist else None,
            "albedo": str(albedo) if albedo.exists() else None,
        })
    return {"ok": True, "project": str(p.root), "name": p.name, "state": p.data["state"],
            "locked": p.data["state"] == "locked", "lock_request": p.data.get("lock_request"),
            "lock": p.data.get("lock"), "lock_log": p.data.get("lock_log", [])[-10:],
            "texture_size": p.data["texture_size"], "style": style.get(p), "sets": sets,
            "problems": problems}


def _bake_positions(p, set_name, materials):
    import numpy as np
    from .maps import Bakes

    bakes = Bakes(p.bake_dir(set_name), materials)
    for need in ("id", "position"):
        if not bakes.has(need):
            raise HPError("no_bakes", f"map '{need}' is not baked for set '{set_name}'; run hp bake")
    bmin, bsize = _bbox(p)
    P = bakes.raw("position")[..., :3] * np.array(bsize, np.float32) + np.array(bmin, np.float32)
    valid = bakes.raw("id")[..., :3].sum(-1) > 0.02
    return bakes, P, valid


def _screen_map(p, set_name, materials, camera, res):
    from .picking import ScreenMap, camera_info

    bakes, P, valid = _bake_positions(p, set_name, materials)
    cam = camera_info(p, [camera], res)[camera]
    return bakes, P, valid, ScreenMap(P, valid, cam)


def _screen_to_pos(p, st, stroke):
    """Turn a screen stroke into a pos stroke (points on the mesh, radius in metres)."""
    import numpy as np
    from .picking import px_per_metre

    cam_name = stroke.get("camera", "iso_game")
    res = int(stroke.get("res", 512))
    bakes, P, valid, sm = _screen_map(p, st.set, st.materials(), cam_name, res)
    # follow the surface: sample the screen line every few pixels, so a line across a curved
    # surface does not become a chord through the inside of the mesh
    src = [(float(x), float(y)) for x, y in stroke["points"]]
    step = max(1.5, min(6.0, float(stroke["radius"]) * 0.5))
    dense = [src[0]]
    for (x0, y0), (x1, y1) in zip(src, src[1:]):
        n = max(1, int(math.ceil(math.hypot(x1 - x0, y1 - y0) / step)))
        dense += [(x0 + (x1 - x0) * k / n, y0 + (y1 - y0) * k / n) for k in range(1, n + 1)]
    pts, ws, dropped = [], [], 0
    for x, y in dense:
        hit = sm.lookup(float(x), float(y))
        if hit is None:
            dropped += 1
            continue
        (r_, c_), w = hit
        pts.append([round(float(v), 4) for v in P[r_, c_]])
        ws.append(w)
    if not pts:
        raise HPError("off_mesh", "no point of the screen stroke lands on the mesh",
                      camera=cam_name, res=res)
    if len(pts) > 2:  # drop points that add nothing (nearly on the line through their neighbours)
        keep = [pts[0]]
        for i in range(1, len(pts) - 1):
            a, b, c = (np.array(keep[-1]), np.array(pts[i]), np.array(pts[i + 1]))
            ac = c - a
            L = float(ac @ ac)
            dev = np.linalg.norm(b - a) if L < 1e-12 else np.linalg.norm((b - a) - ac * ((b - a) @ ac) / L)
            if dev > 0.002 or np.linalg.norm(b - keep[-1]) > 0.25:
                keep.append(pts[i])
        keep.append(pts[-1])
        pts = keep
    dropped = int(round(dropped * len(src) / max(len(dense), 1)))
    out = {k: v for k, v in stroke.items() if k not in ("space", "points", "radius", "camera", "res")}
    out.update({"space": "pos", "points": pts,
                "radius": round(float(stroke["radius"]) / px_per_metre(sm.cam, sum(ws) / len(ws)), 4)})
    return out, dropped


def cmd_paint(a):
    from .paint import validate_stroke

    p, st = _stack(a)
    carve = bool(getattr(a, "carve", None))
    strokes = _read_json_or_file(a.strokes, "strokes") if a.strokes else []
    if isinstance(strokes, dict):
        strokes = [strokes]
    if not isinstance(strokes, list):
        raise HPError("bad_stroke", "--strokes must be a stroke object or a list of strokes")
    if getattr(a, "brush", None):
        strokes = [dict({"brush": a.brush}, **s) if isinstance(s, dict) else s for s in strokes]
    stored, notes = [], []
    for i, s in enumerate(strokes):
        if carve and isinstance(s, dict) and not s.get("erase") and not s.get("restore"):
            s = dict(s, erase=True)
        validate_stroke(s, carve=carve, project_root=p.root)
        if s.get("space") == "screen":
            s, dropped = _screen_to_pos(p, st, s)
            if dropped:
                notes.append(f"stroke {i}: {dropped} point(s) were off the mesh and were dropped")
        stored.append(s)
    if carve:
        _, layer = st.find(a.carve)
        new = ([] if a.clear else list(layer.get("carve") or [])) + stored
        layer = st.update(layer["id"], carve=new)
        return {"ok": True, "layer": layer["id"], "carve_added": len(stored),
                "carve_total": len(layer.get("carve") or []), "added": stored, "notes": notes}
    if a.layer:
        _, layer = st.find(a.layer)
        if layer["type"] != "paint":
            raise HPError("not_paint_layer", f"layer {layer['id']} is a {layer['type']} layer, not paint",
                          hint="to cut holes in any layer use hp paint --carve <layer>")
        new = ([] if a.clear else list(layer["params"].get("strokes", []))) + stored
        layer = st.update(layer["id"], params={"strokes": new})
    else:
        if a.clear:
            raise HPError("bad_args", "--clear needs --layer or --carve")
        ink = [i for i, l in enumerate(st.data["layers"]) if l["type"] == "lineart"]
        layer = st.add("paint", name=a.name or "paint", params={"strokes": stored},
                       index=ink[0] if ink else None)
    return {"ok": True, "layer": layer["id"], "strokes_added": len(stored),
            "strokes_total": len(layer["params"]["strokes"]), "added": stored, "notes": notes}


def _saved_cameras(p, names=()):
    """Let Blender renders use the project's own cameras; a wrong name is told before Blender starts."""
    from .refcam import load_all
    bl = _bl()
    bl.SAVED_CAMERAS.clear()
    bl.SAVED_CAMERAS.update(load_all(p))
    bad = [c for c in names if c not in bl.CAMERAS and c not in bl.SAVED_CAMERAS]
    if bad:
        raise HPError("unknown_camera", f"no camera {bad}", known=list(bl.CAMERAS) + list(bl.SAVED_CAMERAS))


def cmd_camera_solve(a):
    """Camera of a reference picture from point pairs; saved in the project, usable wherever a camera is named."""
    from PIL import Image
    from . import refcam

    p = Project.open(a.project)
    refcam.check_name(a.name, ("iso_game", "front", "three_quarter", "top", "back"))
    img = Path(a.image)
    if not img.is_file():
        raise HPError("missing_file", "reference picture not found", file=str(img))
    try:
        size = max(Image.open(img).size)
    except OSError:
        raise HPError("bad_image", "the reference picture cannot be read", file=str(img)) from None
    cam = refcam.solve(_read_json_or_file(a.pairs, "pairs"), size)
    cam["pairs"] = _read_json_or_file(a.pairs, "pairs")
    f = refcam.save(p, a.name, cam, img)
    out = {"ok": True, "camera": a.name, "file": str(f), "image": cam["image"], "res": cam["res"],
           "mean_error_px": cam["mean_error_px"], "error_px": cam["error_px"]}
    if cam["mean_error_px"] > 0.006 * size:
        worst = int(max(range(len(cam["error_px"])), key=lambda i: cam["error_px"][i]))
        out["notes"] = [f"the fit is loose; check pair {worst + 1} first ({cam['error_px'][worst]} px off)"]
    return out


def cmd_camera_list(a):
    from . import refcam

    p = Project.open(a.project)
    return {"ok": True, "cameras": [{"name": n, "res": c["res"], "image": c.get("image"), "pairs": len(c["error_px"]),
                                     "mean_error_px": c["mean_error_px"]} for n, c in refcam.load_all(p).items()],
            "built_in": ["iso_game", "front", "three_quarter", "top", "back"]}


def cmd_camera_remove(a):
    from . import refcam

    refcam.remove(Project.open(a.project), a.name)
    return {"ok": True, "removed": a.name}


def _crack_layer(st, lid=None, need=True):
    if lid:
        _, layer = st.find(lid)
        if layer["type"] != "crack_lines":
            raise HPError("not_crack_layer", f"layer {layer['id']} is a {layer['type']} layer, not crack_lines")
        return layer
    have = [x for x in st.data["layers"] if x["type"] == "crack_lines"]
    if not have and need:
        raise HPError("no_crack_layer", "this set has no crack_lines layer; hp crack add makes one")
    return have[-1] if have else None


def cmd_crack_add(a):
    """Add crack lines (points in metres, or pixels on a picture seen from --camera) to a crack_lines layer."""
    from . import cracks, refcam

    p, st = _stack(a)
    known = cracks.brushes(p.root)
    lines = _read_json_or_file(a.lines, "lines")
    new, notes = [], []
    if a.camera:
        from .border import model_scale
        from .picking import camera_info, ray_points, thin
        res = a.res or (refcam.load(p, a.camera) or {}).get("res") or 512
        cam, off = camera_info(p, [a.camera], res)[a.camera], 0.002 * model_scale(p)
    for i, l in enumerate(lines if isinstance(lines, list) else [lines]):
        if not isinstance(l, dict) or not isinstance(l.get("points"), list) or len(l["points"]) < 2:
            raise HPError("bad_line", f"line {i} must be an object with points (2 or more)")
        l = dict(l)
        if l.setdefault("brush", a.brush) not in known:
            raise HPError("unknown_brush", f"no crack brush '{l['brush']}'", known=list(known))
        l.setdefault("seed", i + 1)
        if not a.camera:
            new.append(l)
            continue
        try:
            pieces, missed = ray_points(p, st.materials(), cam, l["points"])
        except (TypeError, ValueError):
            raise HPError("bad_line", f"line {i}: with --camera the points are [px, py]") from None
        if not pieces:
            raise HPError("off_mesh", f"line {i} does not land on the mesh", camera=a.camera, res=res)
        if missed or len(pieces) > 1:
            notes.append(f"line {i}: " + ", ".join(([f"{missed} sample(s) missed the mesh"] if missed else [])
                         + ([f"cut into {len(pieces)} where it jumps to a surface further away"] if len(pieces) > 1 else [])))
        for q in pieces:
            new.append({**{k: v for k, v in l.items() if k != "id"}, "points": thin(q, off).tolist()})
    layer = None if a.new else _crack_layer(st, a.layer, need=False)
    if layer:
        old = [] if a.clear else layer["params"]["lines"]
        cracks.new_ids(new, old)
        layer = st.update(layer["id"], params={"lines": old + new})
    else:
        ink = [i for i, l in enumerate(st.data["layers"]) if l["type"] == "lineart"]
        lv = cracks.LEVELS[a.level or "vua"]
        cracks.new_ids(new, [])
        layer = st.add("crack_lines", name=a.name or "Vết nứt", index=ink[0] if ink else None, opacity=lv["opacity"],
                       params={"lines": new, "width_scale": lv["width_scale"]},
                       mask={"material": a.material} if a.material else None)
    return {"ok": True, "layer": layer["id"], "added": [l["id"] for l in new],
            "lines_total": len(layer["params"]["lines"]), "notes": notes}


def cmd_crack_list(a):
    p, st = _stack(a)
    out = []
    for x in st.data["layers"]:
        if x["type"] == "crack_lines":
            out.append({"layer": x["id"], "name": x["name"], "opacity": x["opacity"],
                        "width_scale": x["params"]["width_scale"],
                        "lines": [{k: l.get(k) for k in ("id", "brush", "width", "strength", "seed")}
                                  | {"start": l["points"][0], "end": l["points"][-1], "points": len(l["points"])}
                                  for l in x["params"]["lines"]]})
    return {"ok": True, "layers": out}


def cmd_crack_remove(a):
    p, st = _stack(a)
    layer = _crack_layer(st, a.layer)
    ids = [x for x in a.ids.split(",") if x]
    have = [l["id"] for l in layer["params"]["lines"]]
    bad = [x for x in ids if x not in have]
    if bad:
        raise HPError("unknown_line", f"no crack line {bad} on layer {layer['id']}", known=have)
    layer = st.update(layer["id"], params={"lines": [l for l in layer["params"]["lines"] if l["id"] not in ids]})
    return {"ok": True, "layer": layer["id"], "removed": ids, "lines_total": len(layer["params"]["lines"])}


def cmd_crack_level(a):
    from .cracks import LEVELS

    p, st = _stack(a)
    lv = LEVELS[a.level]
    layer = st.update(_crack_layer(st, a.layer)["id"], params={"width_scale": lv["width_scale"]}, opacity=lv["opacity"])
    return {"ok": True, "layer": layer["id"], "level": a.level, **lv}


def cmd_crack_brushes(a):
    from .cracks import brushes

    root = Path(a.project).resolve() if a.project else None
    return {"ok": True, "brushes": [dict(name=k, **v) for k, v in brushes(root).items()]}


def cmd_brush_list(a):
    from .paint import presets, tip_names

    root = Path(a.project).resolve() if getattr(a, "project", None) else None
    pre = presets(root)
    return {"ok": True, "brushes": [dict(name=k, **v) for k, v in pre.items()], "tips": tip_names(root)}


def cmd_brush_import(a):
    """Add a picture as a brush tip (white or opaque = paint), and optionally a preset using it."""
    import re
    import numpy as np
    from PIL import Image
    from .paint import BRUSH_DIR

    src = Path(a.image)
    if not src.is_file():
        raise HPError("no_file", f"no file {src}")
    import unicodedata
    name = (a.name or src.stem).lower().replace("đ", "d")
    name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    name = re.sub(r"[^a-z0-9_]+", "_", name).strip("_") or "tip"
    try:
        im = Image.open(src)
        im.load()
    except Exception as e:
        raise HPError("bad_image", f"cannot read {src.name}: {e}")
    if im.mode in ("RGBA", "LA", "P") and "A" in im.convert("RGBA").getbands():
        al = np.asarray(im.convert("RGBA"))[..., 3]
        g = al if al.min() < 250 else np.asarray(im.convert("L"))
    else:
        g = np.asarray(im.convert("L"))
    g = g.astype(np.float32)
    if a.invert:
        g = 255 - g
    # crop to the drawn part, make square, 256 px
    ys, xs = np.nonzero(g > 8)
    if len(ys):
        g = g[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    h, w = g.shape
    side = max(h, w)
    sq = np.zeros((side, side), np.float32)
    sq[(side - h) // 2:(side - h) // 2 + h, (side - w) // 2:(side - w) // 2 + w] = g
    out = Image.fromarray(sq.clip(0, 255).astype(np.uint8), "L").resize((256, 256), Image.LANCZOS)
    bdir = (Path(a.project).resolve() / "brushes") if getattr(a, "project", None) else BRUSH_DIR
    if getattr(a, "project", None) and not (Path(a.project) / "project.json").is_file():
        raise HPError("no_project", f"{a.project} is not a HandPaint project")
    tips = bdir / "tips"
    tips.mkdir(parents=True, exist_ok=True)
    dest = tips / f"{name}.png"
    if dest.exists() and not a.force:
        raise HPError("exists", f"a tip named '{name}' already exists", hint="use --name or --force")
    out.save(dest)
    res = {"ok": True, "tip": name, "file": str(dest)}
    if a.preset:
        pf = bdir / "presets.json"
        data = json.loads(pf.read_text(encoding="utf-8")) if pf.is_file() else {"brushes": {}}
        data.setdefault("brushes", {})[name] = {"label": a.label or name, "tip": name, "hardness": 0.7,
                                                 "spacing": 0.3, "flow": 1.0, "angle_jitter": 1.0}
        pf.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        res["preset"] = name
    return res


def _cel_preview_inputs(p, st, sh):
    """Flat albedo, plus a UV image of material numbers and the resolved cel data per material,
    for the Blender stand-in of the cel game shader."""
    from PIL import Image
    import numpy as np
    from . import shader as shader_mod
    from . import style
    from .maps import Bakes

    _evaluate(p, st, flat=True)
    out_dir = p.root / "cache" / st.set
    mats = st.materials()
    mid = Bakes(p.bake_dir(st.set), mats).material_index()
    n = max(len(mats), 1)
    img = np.round((np.clip(mid, 0, n - 1) + 0.5) / n * 255).astype(np.uint8)
    mid_png = out_dir / "cel_mid.png"
    Image.fromarray(img, "L").convert("RGB").save(mid_png)
    from .looks import display_stack
    data, knobs = display_stack(p, st.data, style.get(p)["knobs"])
    raw = shader_mod.cel_raw(data, mats, knobs)
    return out_dir / "albedo_flat.png", {"mid_png": mid_png, "mats": [shader_mod.cel_resolve(raw[m], sh) for m in mats]}


def _channel_image(p, st, channel):
    """A UV image for the preview: final, upto:<layer>, solo:<layer>, regions, ink, bake:<map>."""
    from .evaluate import evaluate, save_rgb
    from .maps import Bakes

    out_dir = p.root / "cache" / st.set
    if channel == "final":
        return _evaluate(p, st)[0]
    if channel == "flat":
        _evaluate(p, st, flat=True)
        return out_dir / "albedo_flat.png"
    if channel in ("regions", "ink"):
        return _region_images(p, st)[channel]
    if channel.startswith("bake:"):
        f = p.bake_dir(st.set) / f"{channel[5:]}.png"
        if not f.exists():
            raise HPError("no_bakes", f"map '{channel[5:]}' is not baked",
                          baked=[x.stem for x in p.bake_dir(st.set).glob("*.png")])
        return f
    kind, _, lid = channel.partition(":")
    if kind in ("upto", "solo") and lid:
        _, layer = st.find(lid)
        bakes = Bakes(p.bake_dir(st.set), st.materials())
        if kind == "solo":
            rgb, _ = evaluate(st.data, bakes, st.materials(), solo=[layer["id"]], ctx=_ctx(p, st.set))
        else:
            idx = [l["id"] for l in st.data["layers"]].index(layer["id"])
            data = dict(st.data, layers=st.data["layers"][:idx + 1])
            rgb, _ = evaluate(data, bakes, st.materials(), ctx=_ctx(p, st.set))
        f = out_dir / f"channel_{kind}_{layer['id']}.png"
        out_dir.mkdir(parents=True, exist_ok=True)
        save_rgb(rgb, f)
        return f
    raise HPError("bad_channel", f"unknown channel '{channel}'",
                  known=["final", "flat", "upto:<layer>", "solo:<layer>", "regions", "ink", "bake:<map>"])


def cmd_texture(a):
    """Write the UV texture of one channel (no Blender render): for the web editor and scripts."""
    p, st = _stack(a)
    f = Path(_channel_image(p, st, a.channel))
    if a.out:
        out = Path(a.out).resolve()
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, out)
        f = out
    return {"ok": True, "set": st.set, "channel": a.channel, "file": str(f)}


def cmd_preview(a):
    """One picture for an agent: the mesh from one or more cameras, side by side."""
    from PIL import Image, ImageDraw

    p, st = _stack(a)
    tex = Path(_channel_image(p, st, a.channel))
    if a.overlay == "regions" and a.channel != "regions":
        reg = Image.open(_region_images(p, st)["regions"]).convert("RGB")
        base = Image.open(tex).convert("RGB")
        tex = tex.with_name(tex.stem + "_ov.png")
        Image.blend(base, reg.resize(base.size), 0.45).save(tex)
    elif a.overlay == "ink" and a.channel != "ink":
        from PIL import ImageChops
        ink = Image.open(_region_images(p, st)["ink"]).convert("RGB")
        base = Image.open(tex).convert("RGB")
        tex = tex.with_name(tex.stem + "_ink.png")
        ImageChops.multiply(base, ink.resize(base.size)).save(tex)
    cams = a.camera.split(",")
    _saved_cameras(p, cams)
    if a.light == "game":
        # what the game shader shows: painted colour, tinted cast shadows, silhouette outline
        from . import shader as shader_mod
        sh = shader_mod.get(p)
        cel = None
        if sh["light_mode"] == "cel" and a.channel == "final" and not a.overlay:
            tex, cel = _cel_preview_inputs(p, st, sh)
        views = _bl().render_game_view(p.mesh_path, tex, p.root / "cache" / "preview", sh,
                                       cameras=cams, res=a.size, log=log, cel=cel)
        views = {c: {"view": v} for c, v in views.items()}
    else:
        views = _bl().render_textures(p.mesh_path, {"view": tex}, p.root / "cache" / "preview",
                                      cameras=cams, res=a.size, lighting="flat", log=log)
    tiles = [Image.open(views[c]["view"]).convert("RGB") for c in cams]
    if a.with_uv:
        tiles.append(Image.open(tex).convert("RGB").resize((a.size, a.size)))
    W = a.size * len(tiles)
    sheet = Image.new("RGB", (W, a.size), (40, 40, 44))
    d = ImageDraw.Draw(sheet)
    for i, t in enumerate(tiles):
        sheet.paste(t, (i * a.size, 0))
        d.text((i * a.size + 6, 4), cams[i] if i < len(cams) else "uv", fill=(230, 230, 230))
    out = Path(a.out).resolve() if a.out else p.root / "cache" / f"preview_{st.set}.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out)
    return {"ok": True, "image": str(out), "channel": a.channel, "cameras": cams, "size": a.size,
            "light": a.light,
            "pick": f"pixel x,y in tile i maps to hp inspect --screen x,y --camera <cams[i]> --res {a.size} "
                    f"(subtract i*{a.size} from x)"}


def cmd_request_lock(a):
    from .project import now

    p = Project.open(a.project)
    p.require_draft()
    set_name = p.resolve_set(a.set)
    p.data["lock_request"] = {"set": set_name, "note": a.note or "", "time": now()}
    p.save()
    return {"ok": True, "lock_request": p.data["lock_request"],
            "note": "the set waits for the artist to lock it; agents cannot lock or unlock"}


def _confirm_typed(p, verb):
    if not sys.stdin.isatty():
        raise HPError("needs_person", f"hp {verb} asks a person to type the project name; "
                      "it does not run from a script or an agent")
    sys.stderr.write(f"Type the project name ({p.name}) to {verb} it: ")
    sys.stderr.flush()
    if input().strip() != p.name:
        raise HPError("not_confirmed", f"{verb} cancelled")


def cmd_lock(a):
    from .lock import lock

    p = Project.open(a.project)
    if p.data["state"] == "locked":
        return {"ok": True, "state": "locked", "note": "already locked", "lock": p.data.get("lock")}
    _confirm_typed(p, "lock")
    return lock(p, by="terminal", note=a.note or "")


def cmd_unlock(a):
    from .lock import unlock

    p = Project.open(a.project)
    if p.data["state"] != "locked":
        return {"ok": True, "state": p.data["state"], "note": "not locked"}
    _confirm_typed(p, "unlock")
    return unlock(p, by="terminal")


def cmd_export(a):
    from . import export

    p = Project.open(a.project)
    if a.target == "web":
        out = Path(a.out).resolve() if a.out else p.root / "export" / a.target
        return export.export_web(p, out)
    if a.unity or a.unity_target:
        return export.export_unity(p, unity=a.unity, asset_id=a.id, target=a.unity_target, force=a.force)
    out = Path(a.out).resolve() if a.out else p.root / "export" / a.target
    return export.export_unity(p, out, make_zip=not a.no_zip, asset_id=a.id, force=a.force)


def cmd_unity(a):
    from . import export

    p = Project.open(a.project)
    if a.action == "link":
        if not a.unity:
            raise HPError("no_target", "give --unity <Unity project folder>")
        return export.link_target(p, a.unity, a.id, force=a.force)
    if a.action == "unlink":
        if not a.id:
            raise HPError("no_target", "give --id")
        return export.unlink_target(p, a.id)
    t = export.read_targets(p)
    return {"ok": True, "project": str(p.root), "targets": [{"id": k, **v} for k, v in sorted(t.items())]}


def cmd_serve(a):
    from .server import serve

    serve(a.project, host=a.host, port=a.port, open_browser=a.open, workspace=a.workspace)
    return None


def cmd_selftest(a):
    """Run the test suite in tests/ with this same Python."""
    import os
    import unittest

    tests = Path(__file__).resolve().parent.parent / "tests"
    if not tests.is_dir():
        raise HPError("no_tests", f"no tests folder at {tests}")
    os.environ["HP_PYTHON"] = sys.executable
    if a.slow:
        os.environ["HP_SLOW"] = "1"
    sys.path.insert(0, str(tests))
    suite = unittest.defaultTestLoader.discover(str(tests), pattern=a.pattern)
    res = unittest.TextTestRunner(stream=sys.stderr, verbosity=2).run(suite)
    return {"ok": res.wasSuccessful(), "ran": res.testsRun,
            "failed": [str(t) for t, _ in res.failures + res.errors],
            "skipped": len(res.skipped),
            "note": "" if a.slow else "slow import test skipped; add --slow to run it"}


def cmd_mcp(a):
    from .mcp_server import serve

    serve(default_project=a.project)
    return None


# --------------------------------------------------------------------------- parser
def build_parser():
    ap = argparse.ArgumentParser(prog="hp", description="HandPaint: hand-painted texturing for agents and artists",
                                 epilog="Two-word forms work too: `hp stack init` = `hp stack-init`, "
                                        "`hp bake import` = `hp bake-import`, `hp mask set` = `hp mask-set`. "
                                        "`hp stack init` on a set that already has a stack needs --force.")
    ap.add_argument("--version", action="version", version=VERSION)
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("new", help="create a .hpp project from a lowpoly mesh with UVs")
    s.add_argument("mesh")
    s.add_argument("--out", help="project folder (default: <mesh name>.hpp next to the mesh)")
    s.add_argument("--name")
    s.add_argument("--high", help="optional highpoly mesh for baking")
    s.add_argument("--size", type=int, default=1024, choices=[256, 512, 1024, 2048, 4096])
    s.add_argument("--set-name", default="main")
    s.add_argument("--bevel", type=float, help="bake bevel radius in metres (default 0.012 x largest object diagonal)")
    s.add_argument("--ao-distance", type=float, dest="ao_distance",
                   help="AO and thickness ray length in metres (default 0.3 x largest object diagonal)")
    s.add_argument("--curv-distance", type=float, dest="curv_distance",
                   help="curvature ray length in metres (default 0.03 x largest object diagonal)")
    s.add_argument("--ready", action="store_true",
                   help="also bake, generate ink lines, init the layer stack and evaluate (about 1 minute)")
    s.add_argument("--preset", default="basic", help="layer preset used with --ready")
    s.add_argument("--look", help="look applied with --ready (default: default_look in settings.json; 'none' for no look)")
    s.add_argument("--force", action="store_true",
                   help="replace a non-empty --out folder that is not a HandPaint project (never a real project)")
    s.set_defaults(fn=cmd_new)

    s = sub.add_parser("doctor", help="check the Python environment (bpy 4.2, numpy, Pillow, scipy, jsonschema)")
    s.add_argument("--quick", action="store_true", help="do not load Blender")
    s.set_defaults(fn=cmd_doctor)

    s = sub.add_parser("info", help="show project settings and what is baked")
    s.add_argument("project")
    s.set_defaults(fn=cmd_info)

    s = sub.add_parser("validate", help="check project.json against its schema and that files exist")
    s.add_argument("project")
    s.set_defaults(fn=cmd_validate)

    s = sub.add_parser("check", help="check mesh and UVs (overlap, padding, out of bounds, density)")
    s.add_argument("project")
    s.set_defaults(fn=cmd_check)

    s = sub.add_parser("bake", help="bake maps with Blender")
    s.add_argument("project")
    s.add_argument("--set")
    s.add_argument("--maps", help="comma list, default from project: " + ",".join(BAKE_MAPS))
    s.add_argument("--samples", type=int)
    s.add_argument("--size", type=int)
    s.add_argument("--bevel", type=float, help="bevel radius in metres (saved to the project)")
    s.add_argument("--ao-distance", type=float, dest="ao_distance", help="AO and thickness ray length in metres (saved)")
    s.add_argument("--curv-distance", type=float, dest="curv_distance", help="curvature ray length in metres (saved)")
    s.set_defaults(fn=cmd_bake)

    s = sub.add_parser("bake-import", help="`hp bake import`: use a map baked elsewhere (Substance, Marmoset, Blender)")
    s.add_argument("project")
    s.add_argument("--map", required=True)
    s.add_argument("--file", required=True)
    s.add_argument("--set")
    s.add_argument("--any-size", action="store_true")
    s.set_defaults(fn=cmd_bake_import)

    s = sub.add_parser("stack-init", help="`hp stack init`: create the layer stack for a set (preset basic, maintex or empty); --force to replace one")
    s.add_argument("project"); s.add_argument("--set")
    s.add_argument("--preset", default="basic"); s.add_argument("--force", action="store_true")
    s.set_defaults(fn=cmd_stack_init)

    s = sub.add_parser("layer", help="list, add, update, remove, move layers")
    ls = s.add_subparsers(dest="layer_cmd", required=True)
    x = ls.add_parser("list"); x.add_argument("project"); x.add_argument("--set")
    x = ls.add_parser("add"); x.add_argument("project"); x.add_argument("--set")
    x.add_argument("--type", required=True, help="fill, base_palette, region_fill, color_variation, form_light, "
                   "contact_shadow, cavity, edge_highlight, wear, brush_breakup, lineart, paint, color_light, image, gradient_map, thickness_glow, slope_blur, stylize, "
                   "final_pass")
    x.add_argument("--name"); x.add_argument("--params", help="JSON object")
    x.add_argument("--blend"); x.add_argument("--opacity", type=float)
    x.add_argument("--mask", help="JSON mask"); x.add_argument("--index", type=int, help="0 = bottom")
    x = ls.add_parser("update"); x.add_argument("project"); x.add_argument("layer"); x.add_argument("--set")
    x.add_argument("--params", help="JSON object, merged"); x.add_argument("--name")
    x.add_argument("--blend"); x.add_argument("--opacity", type=float)
    x.add_argument("--enabled", choices=["true", "false"]); x.add_argument("--mask", help="JSON mask or none")
    x = ls.add_parser("remove"); x.add_argument("project"); x.add_argument("layer"); x.add_argument("--set")
    x = ls.add_parser("move"); x.add_argument("project"); x.add_argument("layer"); x.add_argument("--set")
    x.add_argument("--to", type=int, required=True, help="new index, 0 = bottom")
    s.set_defaults(fn=cmd_layer)

    s = sub.add_parser("mask-set", help="`hp mask set`: set a layer mask (JSON) or none")
    s.add_argument("project"); s.add_argument("layer"); s.add_argument("--mask", required=True); s.add_argument("--set")
    s.set_defaults(fn=cmd_mask_set)

    s = sub.add_parser("palette", help="show or set palette colours per material")
    ps = s.add_subparsers(dest="palette_cmd", required=True)
    x = ps.add_parser("get"); x.add_argument("project"); x.add_argument("--set")
    x = ps.add_parser("set"); x.add_argument("project"); x.add_argument("--set")
    x.add_argument("--material", required=True); x.add_argument("--role", required=True); x.add_argument("--color", required=True)
    x = ps.add_parser("tint", help="recolour a whole material palette from one new base colour")
    x.add_argument("project"); x.add_argument("--set")
    x.add_argument("--material", required=True); x.add_argument("--color", required=True)
    x = ps.add_parser("extract", help="pull a 7-role palette from a reference picture")
    x.add_argument("image"); x.add_argument("--crop", help="x0,y0,x1,y1 pixels to read")
    x.add_argument("--k", type=int, default=12, help="colours to group into (default 12)")
    x.add_argument("--out", help="write a swatch picture here")
    x.add_argument("--project", help="also put the palette on a material of this project")
    x.add_argument("--set"); x.add_argument("--material")
    x.add_argument("--save-as", dest="save_as", help="also save it as a library material")
    x.add_argument("--group", help="library group to borrow joints and layer settings from")
    x.add_argument("--force", action="store_true")
    s.set_defaults(fn=cmd_palette)

    s = sub.add_parser("material", help="Material Library: list, show, apply, save-from")
    ms = s.add_subparsers(dest="material_cmd", required=True)
    x = ms.add_parser("list"); x.add_argument("--group")
    x = ms.add_parser("show"); x.add_argument("name")
    x = ms.add_parser("apply", help="put a library material on materials of a texture set")
    x.add_argument("name"); x.add_argument("project"); x.add_argument("--set")
    x.add_argument("--material", help="material name(s), comma list, or all (default when the set has one)")
    x = ms.add_parser("save-from", help="store one material of a set as a library entry")
    x.add_argument("project"); x.add_argument("--set"); x.add_argument("--material", required=True)
    x.add_argument("--as", dest="as_name", required=True); x.add_argument("--group"); x.add_argument("--label")
    x.add_argument("--description"); x.add_argument("--force", action="store_true")
    s.set_defaults(fn=cmd_material)

    s = sub.add_parser("smart", help="smart materials: save a whole layer stack, apply it to a new model after bake")
    ss = s.add_subparsers(dest="smart_cmd", required=True)
    ss.add_parser("list")
    x = ss.add_parser("show"); x.add_argument("name")
    ss.add_parser("generators", help="list the generators an image layer recipe can use")
    x = ss.add_parser("delete"); x.add_argument("name")
    x = ss.add_parser("save-from", help="save the whole stack of a texture set as a smart material")
    x.add_argument("project"); x.add_argument("--set"); x.add_argument("--as", dest="as_name", required=True)
    x.add_argument("--label"); x.add_argument("--description")
    x.add_argument("--keep-uv", action="store_true",
                   help="also keep pictures and hand strokes made for this mesh's UVs (only right on a model with the same UVs)")
    x.add_argument("--force", action="store_true")
    x = ss.add_parser("apply", help="replace a set's stack with a smart material and make its generated layers")
    x.add_argument("name"); x.add_argument("project"); x.add_argument("--set")
    x.add_argument("--map", help="slot=material,... (default: by name, else in order)")
    x.add_argument("--to", help="put it on these materials only and keep the layers of the others "
                                "(a one-slot smart material can go on several: --to Wall,Tower)")
    x.add_argument("--keep-style", action="store_true", help="keep this project's style knobs")
    x.add_argument("--scale", default="auto",
                   help="scale the generated layers' sizes in metres (cracks, patches, rims): auto (default) = by "
                        "this model's size against the one it was saved from; 1 = metres as saved; or a number")
    x.add_argument("--no-evaluate", action="store_true")
    x = ss.add_parser("regen", help="make the generated image layers again from the current bakes and mesh")
    x.add_argument("project"); x.add_argument("--set"); x.add_argument("--layer", help="layer ids or names, comma list")
    x.add_argument("--no-evaluate", action="store_true")
    s.set_defaults(fn=cmd_smart)

    s = sub.add_parser("ref", help="reference picture -> smart material: analyze, draft, compare")
    rs_ = s.add_subparsers(dest="ref_cmd", required=True)
    x = rs_.add_parser("analyze", help="palette, value drift, grain and accent colours (rust, moss...) of a picture")
    x.add_argument("image"); x.add_argument("--out", help="write a sheet picture here")
    x = rs_.add_parser("draft", help="put a first layer stack for one material from a picture (one undo step)")
    x.add_argument("project"); x.add_argument("--image", required=True); x.add_argument("--material", required=True)
    x.add_argument("--set"); x.add_argument("--replace", action="store_true",
                                            help="first drop the layers masked to this material")
    x.add_argument("--max-accents", type=int, default=3)
    x.add_argument("--fit-steps", type=int, default=2, help="fit the palette to the picture this many times (0 off)")
    x.add_argument("--save-as", help="also save the set's stack as this smart material")
    x.add_argument("--label"); x.add_argument("--force", action="store_true")
    x.add_argument("--no-evaluate", action="store_true")
    x = rs_.add_parser("compare", help="score the material's texture against the picture, with hints and a picture")
    x.add_argument("project"); x.add_argument("--image", required=True); x.add_argument("--material", required=True)
    x.add_argument("--set"); x.add_argument("--out"); x.add_argument("--no-evaluate", action="store_true")
    for x in rs_.choices.values():
        x.add_argument("--crop", help="x0,y0,x1,y1 in picture pixels")
        x.add_argument("--size-m", type=float, default=1.0, help="metres the picture shows across (default 1)")
    s.set_defaults(fn=cmd_ref)

    s = sub.add_parser("history", help="list edits of a set's stack")
    s.add_argument("project"); s.add_argument("--set"); s.set_defaults(fn=cmd_history)
    s = sub.add_parser("undo", help="undo the last stack edit(s)")
    s.add_argument("project"); s.add_argument("--set"); s.add_argument("--steps", type=int, default=1)
    s.set_defaults(fn=cmd_undo)

    s = sub.add_parser("evaluate", help="compute the albedo texture from the stack")
    s.add_argument("project"); s.add_argument("--set")
    s.add_argument("--flat", action="store_true", help="also write albedo_flat.png (paint without the form light, for cel mode)")
    s.set_defaults(fn=cmd_evaluate)

    s = sub.add_parser("basecolor", help="base colour from a picture")
    bs = s.add_subparsers(dest="bc_cmd", required=True)
    x = bs.add_parser("import", help="add a picture made for the mesh's UVs as a base colour layer")
    x.add_argument("project"); x.add_argument("image"); x.add_argument("--set")
    x.add_argument("--material", help="only on these materials (comma separated)")
    x.add_argument("--opacity", type=float, default=1.0)
    x.add_argument("--name")
    x.add_argument("--index", type=int, help="layer position (0 = bottom); default above the palette layers")
    x.add_argument("--flip-v", action="store_true", help="flip the picture top to bottom (V up textures)")
    x.set_defaults(fn=cmd_basecolor_import)

    s = sub.add_parser("pbr", help="PBR texture set -> hand-painted layers")
    ps_ = s.add_subparsers(dest="pbr_cmd", required=True)
    x = ps_.add_parser("import", help="import albedo/AO/height/normal/roughness/metallic and build tone layers")
    x.add_argument("project"); x.add_argument("--set")
    x.add_argument("--dir", help="folder with the maps; roles are found from file names (_AO, _Normal, _Roughness...)")
    for r in ("albedo", "ao", "height", "normal", "roughness", "metallic"):
        x.add_argument(f"--{r}", help=f"{r} map (overrides --dir)")
    x.add_argument("--normal-format", choices=["gl", "dx"], help="normal map convention (default from the name, else gl)")
    x.add_argument("--flip-v", action="store_true", help="flip the maps top to bottom (V up textures)")
    x.add_argument("--strength", type=float, default=1.0, help="scale every tone layer's amount")
    x.add_argument("--material", help="only on these materials (comma separated)")
    x.add_argument("--keep-base", action="store_true", help="do not add the albedo as the base colour")
    x.add_argument("--keep-pattern-ink", action="store_true", help="keep the tool's own stone-pattern ink on")
    x.add_argument("--no-layers", action="store_true", help="only store the maps")
    x.add_argument("--index", type=int, help="layer position of the first new layer")
    x.add_argument("--texture", help="a tiling texture set from the asset library (hp assets list)")
    x.add_argument("--projection", choices=["uv", "triplanar"],
                   help="uv: maps made for this mesh (default); triplanar: wrap a tiling set around the mesh "
                        "(default with --texture)")
    x.add_argument("--tile", type=float, help="triplanar: metres one repeat of the picture covers (default 1)")
    x.add_argument("--slot", help="keep this set apart from others on the same mesh (e.g. stone, metal); "
                                  "its layers are named 'PBR <slot>:' and read pbr_*@<slot>")
    x.add_argument("--only", help="use only these maps, comma separated (e.g. albedo or ao,height)")
    x.set_defaults(fn=cmd_pbr_import)
    x = ps_.add_parser("maps", help="list the PBR maps stored for a set")
    x.add_argument("project"); x.add_argument("--set"); x.add_argument("--slot")
    x.set_defaults(fn=cmd_pbr_maps)

    s = sub.add_parser("assets", help="asset library: brush alphas and tiling PBR texture sets")
    as_ = s.add_subparsers(dest="assets_cmd", required=True)
    x = as_.add_parser("list", help="list alphas and texture sets with their source and licence")
    x.add_argument("--kind", choices=["alpha", "texture"])
    x.set_defaults(fn=cmd_assets_list)
    x = as_.add_parser("add", help="add a downloaded alpha picture or PBR set (folder, zip or picture); "
                                   "only pictures are copied")
    x.add_argument("path"); x.add_argument("--kind", required=True, choices=["alpha", "texture"])
    x.add_argument("--license", required=True, help="e.g. CC0-1.0")
    x.add_argument("--name"); x.add_argument("--label"); x.add_argument("--source", default="")
    x.add_argument("--url", default=""); x.add_argument("--author", default="")
    x.add_argument("--max-size", type=int, default=2048); x.add_argument("--force", action="store_true")
    x.set_defaults(fn=cmd_assets_add)
    x = as_.add_parser("sheet", help="one picture showing every alpha and texture set")
    x.add_argument("--out", required=True)
    x.set_defaults(fn=cmd_assets_sheet)

    s = sub.add_parser("light", help="coloured light layers")
    ls_ = s.add_subparsers(dest="light_cmd", required=True)
    x = ls_.add_parser("bake", help="freeze a color_light layer into image layers")
    x.add_argument("project"); x.add_argument("layer"); x.add_argument("--set")
    x.set_defaults(fn=cmd_light_bake)

    s = sub.add_parser("lineart", help="ink lines from mesh edges: generate, list, edit")
    ls = s.add_subparsers(dest="la_cmd", required=True)
    x = ls.add_parser("generate"); x.add_argument("project"); x.add_argument("--set")
    x.add_argument("--angle", type=float, default=30.0, help="edges sharper than this get ink (degrees)")
    x = ls.add_parser("list"); x.add_argument("project"); x.add_argument("--set")
    x.add_argument("--kind", choices=["hard_edge", "material_border", "open_edge"])
    x.add_argument("--limit", type=int, help="at most this many strokes (default all)")
    x.add_argument("--offset", type=int, default=0, help="skip this many strokes (paging)")
    x = ls.add_parser("edit"); x.add_argument("project"); x.add_argument("--set")
    x.add_argument("--stroke", required=True, help="stroke id(s), comma list")
    x.add_argument("--enabled", choices=["true", "false"]); x.add_argument("--width", type=float, help="width factor, 1 = layer width")
    s.set_defaults(fn=cmd_lineart)

    s = sub.add_parser("pattern", help="stone pattern per material: get, set")
    ps = s.add_subparsers(dest="pattern_cmd", required=True)
    x = ps.add_parser("get"); x.add_argument("project"); x.add_argument("--set")
    x = ps.add_parser("set"); x.add_argument("project"); x.add_argument("--set")
    x.add_argument("--material", required=True); x.add_argument("--type", required=True,
                   choices=_pattern_types())
    x.add_argument("--params", help='JSON, e.g. {"cell":0.5,"jitter":0.7}')
    s.set_defaults(fn=cmd_pattern)

    s = sub.add_parser("region", help="regions enclosed by ink: list, update colour / role / merge")
    rs = s.add_subparsers(dest="region_cmd", required=True)
    x = rs.add_parser("list"); x.add_argument("project"); x.add_argument("--set")
    x.add_argument("--material"); x.add_argument("--limit", type=int)
    x = rs.add_parser("update"); x.add_argument("project"); x.add_argument("region", help="region id(s), comma list"); x.add_argument("--set")
    x.add_argument("--color", help="#rrggbb"); x.add_argument("--role", help="palette role of the region's material")
    x.add_argument("--merge-into", help="region id to join"); x.add_argument("--clear", action="store_true")
    s.set_defaults(fn=cmd_region)

    s = sub.add_parser("style", help="style knobs 0..1: light_dark, edge_emphasis, cleanliness, detail_density, warmth")
    ss = s.add_subparsers(dest="style_cmd", required=True)
    x = ss.add_parser("get"); x.add_argument("project")
    x = ss.add_parser("set"); x.add_argument("project"); x.add_argument("knobs", nargs="*", help="name=value ...")
    x.add_argument("--preset", help="start from a saved preset")
    x = ss.add_parser("save-preset"); x.add_argument("project"); x.add_argument("name"); x.add_argument("--note")
    s.set_defaults(fn=cmd_style)

    s = sub.add_parser("look", help="ready-made art directions (style knobs + layers + palette + game shader in one step)")
    ss = s.add_subparsers(dest="look_cmd", required=True)
    x = ss.add_parser("list")
    x = ss.add_parser("show"); x.add_argument("name")
    x = ss.add_parser("apply"); x.add_argument("project"); x.add_argument("name"); x.add_argument("--set")
    x.add_argument("--only", choices=["auto", "display", "all"], default="auto",
                   help="display: game light and outline only, the painted texture stays as it is; all: also knobs, layers "
                        "and palettes; auto (default): display when the project shows an imported picture, else all")
    s.set_defaults(fn=cmd_look)

    s = sub.add_parser("export", help="export for a game: web (glb + albedo + three.js material) or unity (FBX + URP shader + import script)")
    s.add_argument("target", choices=["web", "unity"]); s.add_argument("project"); s.add_argument("--out")
    s.add_argument("--no-zip", action="store_true", help="unity: do not write the zip")
    s.add_argument("--unity", help="unity: write straight into this Unity project folder (updates in place)")
    s.add_argument("--target", dest="unity_target", help="unity: a target linked with `hp unity link`")
    s.add_argument("--id", help="unity: asset id, the folder under Assets/HandPaint/Assets (default: project name)")
    s.add_argument("--force", action="store_true", help="unity: take over an asset folder another project wrote")
    s.set_defaults(fn=cmd_export)
    s = sub.add_parser("unity", help="Unity targets: link a Unity project folder and an asset id to this project")
    s.add_argument("action", choices=["link", "unlink", "targets"]); s.add_argument("project")
    s.add_argument("--unity", help="the Unity project folder (the one with Assets and ProjectSettings)")
    s.add_argument("--id", help="asset id, the folder under Assets/HandPaint/Assets (default: project name)")
    s.add_argument("--force", action="store_true", help="relink an id, or take over a folder another project wrote")
    s.set_defaults(fn=cmd_unity)
    s = sub.add_parser("shader", help="game shader settings: cast shadow tint, silhouette outline")
    ss = s.add_subparsers(dest="shader_cmd", required=True)
    x = ss.add_parser("get"); x.add_argument("project")
    x = ss.add_parser("set"); x.add_argument("project"); x.add_argument("values", nargs="+", help="name=value ...")
    s.set_defaults(fn=cmd_shader)

    s = sub.add_parser("inspect", help="what is at a point: material, region, joint, bake values")
    s.add_argument("project"); s.add_argument("--set")
    s.add_argument("--uv", help="u,v in 0..1"); s.add_argument("--pos", help="x,y,z in metres (object space, Z up)")
    s.add_argument("--screen", help="x,y pixel on a preview picture (with --camera and --res)")
    s.add_argument("--camera", default="iso_game"); s.add_argument("--res", type=int, default=512)
    s.add_argument("--layers", action="store_true", help="add the colour after each layer at that point")
    s.set_defaults(fn=cmd_inspect)

    s = sub.add_parser("render", help="render previews: the stack (default) or --bakes")
    s.add_argument("project")
    s.add_argument("--bakes", action="store_true", help="show the baked maps flat and on the mesh")
    s.add_argument("--set")
    s.add_argument("--camera", default="iso_game", help="iso_game, front, three_quarter, top (comma list)")
    s.add_argument("--res", type=int, default=512)
    s.add_argument("--tile", type=int, default=300)
    s.add_argument("--steps", action="store_true", help="add one picture per layer")
    s.add_argument("--game", action="store_true", help="add a picture with game-like light and shadow")
    s.add_argument("--regions", action="store_true", help="add a row with regions and ink alone")
    s.add_argument("--out")
    s.set_defaults(fn=cmd_render)

    s = sub.add_parser("status", help="sets, bakes, layers, ink, regions, style and lock state in one answer")
    s.add_argument("project"); s.set_defaults(fn=cmd_status)

    s = sub.add_parser("paint", help="add hand strokes to a paint layer (pos, uv or screen strokes)")
    s.add_argument("project"); s.add_argument("--set")
    s.add_argument("--strokes", help="JSON stroke or list of strokes, or @file.json")
    s.add_argument("--layer", help="paint layer to add to (default: a new paint layer under the ink)")
    s.add_argument("--name"); s.add_argument("--clear", action="store_true", help="drop the layer's old strokes")
    s.add_argument("--carve", metavar="LAYER", help="cut (or with restore: true, put back) the alpha of any layer")
    s.add_argument("--brush", help="brush preset for strokes that name none (hp brush list)")
    s.set_defaults(fn=cmd_paint)

    s = sub.add_parser("camera", help="cameras solved from a reference picture")
    cs = s.add_subparsers(dest="camera_cmd", required=True)
    x = cs.add_parser("solve", help="work out the camera of a picture from 6 or more point pairs and save it")
    x.add_argument("project"); x.add_argument("--image", required=True)
    x.add_argument("--pairs", required=True, help="[[px, py, x, y, z], ...] or @file: pixel on the picture, point in metres")
    x.add_argument("--name", default="anh_mau"); x.set_defaults(fn=cmd_camera_solve)
    x = cs.add_parser("list"); x.add_argument("project"); x.set_defaults(fn=cmd_camera_list)
    x = cs.add_parser("remove"); x.add_argument("project"); x.add_argument("name"); x.set_defaults(fn=cmd_camera_remove)

    s = sub.add_parser("crack", help="cracks: lines on the model drawn with a crack brush")
    cs = s.add_subparsers(dest="crack_cmd", required=True)
    x = cs.add_parser("add", help="add crack lines to the crack layer (made when missing)")
    x.add_argument("project"); x.add_argument("--set")
    x.add_argument("--lines", required=True, help='[{"points": [[x,y,z],...], "brush", "width", "strength", "seed"}, ...] '
                   "or @file; with --camera the points are [px, py] on that camera's picture. First point = the open end")
    x.add_argument("--brush", default="nut_chinh", help="for lines that name none (hp crack brushes)")
    x.add_argument("--camera"); x.add_argument("--res", type=int, help="picture size the pixels are measured on")
    x.add_argument("--layer"); x.add_argument("--new", action="store_true", help="on a new layer")
    x.add_argument("--clear", action="store_true", help="replace the layer's lines")
    x.add_argument("--material", help="new layer: only on this material"); x.add_argument("--name")
    x.add_argument("--level", choices=["vua", "nhat"], help="new layer: normal, or 30%% fainter at half width")
    x.set_defaults(fn=cmd_crack_add)
    x = cs.add_parser("list"); x.add_argument("project"); x.add_argument("--set"); x.set_defaults(fn=cmd_crack_list)
    x = cs.add_parser("remove"); x.add_argument("project"); x.add_argument("ids", help="c1,c4")
    x.add_argument("--set"); x.add_argument("--layer"); x.set_defaults(fn=cmd_crack_remove)
    x = cs.add_parser("level", help="how strongly all cracks show: vua, or nhat (30%% fainter, half width)")
    x.add_argument("project"); x.add_argument("level", choices=["vua", "nhat"])
    x.add_argument("--set"); x.add_argument("--layer"); x.set_defaults(fn=cmd_crack_level)
    x = cs.add_parser("brushes"); x.add_argument("project", nargs="?"); x.set_defaults(fn=cmd_crack_brushes)

    s = sub.add_parser("brush", help="brush presets and alpha tips")
    bs = s.add_subparsers(dest="brush_cmd", required=True)
    x = bs.add_parser("list", help="brush presets and tip pictures")
    x.add_argument("project", nargs="?", help="also list the project's own brushes/")
    x.set_defaults(fn=cmd_brush_list)
    x = bs.add_parser("import", help="add a picture as an alpha tip (white = paint)")
    x.add_argument("image"); x.add_argument("--name"); x.add_argument("--label")
    x.add_argument("--invert", action="store_true", help="black = paint")
    x.add_argument("--preset", action="store_true", help="also add a brush preset with this tip")
    x.add_argument("--force", action="store_true")
    x.add_argument("--project", help="keep the tip inside this project (travels with it) instead of the tool")
    x.set_defaults(fn=cmd_brush_import)

    s = sub.add_parser("preview", help="one picture of the mesh for an agent (cameras side by side)")
    s.add_argument("project"); s.add_argument("--set")
    s.add_argument("--camera", default="iso_game", help="iso_game, front, three_quarter, top, back (comma list)")
    s.add_argument("--light", default="flat", choices=["flat", "game"])
    s.add_argument("--channel", default="final",
                   help="final, upto:<layer>, solo:<layer>, regions, ink, bake:<map>")
    s.add_argument("--overlay", choices=["regions", "ink"])
    s.add_argument("--size", type=int, default=512)
    s.add_argument("--with-uv", action="store_true", help="add the UV texture as the last tile")
    s.add_argument("--out")
    s.set_defaults(fn=cmd_preview)

    s = sub.add_parser("texture", help="write the UV texture of one channel (final, upto:L, solo:L, regions, ink, bake:map)")
    s.add_argument("project"); s.add_argument("--set"); s.add_argument("--channel", default="final")
    s.add_argument("--out")
    s.set_defaults(fn=cmd_texture)
    s = sub.add_parser("request-lock", help="ask the artist to lock a set (agents cannot lock)")
    s.add_argument("project"); s.add_argument("--set"); s.add_argument("--note")
    s.set_defaults(fn=cmd_request_lock)
    s = sub.add_parser("lock", help="lock the material (a person types the project name)")
    s.add_argument("project"); s.add_argument("--note"); s.set_defaults(fn=cmd_lock)
    s = sub.add_parser("unlock", help="unlock the material (a person types the project name)")
    s.add_argument("project"); s.set_defaults(fn=cmd_unlock)

    s = sub.add_parser("serve", help="open the web editor (http://127.0.0.1:8765); import meshes in the page")
    s.add_argument("project", nargs="?", help="project to open (default: newest in the workspace)")
    s.add_argument("--workspace", help="folder for imported projects (default ~/HandPaint or HP_WORKSPACE)")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8765)
    s.add_argument("--open", action="store_true", help="open it in the default browser")
    s.set_defaults(fn=cmd_serve)
    s = sub.add_parser("mcp", help="run the MCP server on stdio")
    s.add_argument("--project", help="project to open at start")
    s.set_defaults(fn=cmd_mcp)
    s = sub.add_parser("selftest", help="run the test suite (about 1 minute; --slow adds a full import)")
    s.add_argument("--slow", action="store_true", help="also import a mesh from scratch")
    s.add_argument("--pattern", default="test_*.py")
    s.set_defaults(fn=cmd_selftest)
    return ap


# Commands that never start Blender, a test run or a long-lived server. The editor
# server and MCP run these inside their own process: no new Python process, and the
# bakes and noise already decoded stay in memory between edits.
_SUBPROCESS_ONLY = {"new", "bake", "bake-import", "render", "preview", "check", "check-uvs",
                    "export", "selftest", "mcp", "serve", "batch"}


def in_process_ok(argv) -> bool:
    argv = list(argv)
    if not argv or argv[0] in _SUBPROCESS_ONLY:
        return False
    if argv[:2] == ["lineart", "generate"]:
        return False
    return True


def run_in_process(argv) -> dict:
    """Run one command here and return its JSON result (same as the CLI prints)."""
    argv = list(argv)
    joined = {("bake", "import"): "bake-import", ("stack", "init"): "stack-init", ("mask", "set"): "mask-set"}
    if tuple(argv[:2]) in joined:
        argv = [joined[tuple(argv[:2])]] + argv[2:]
    ap = build_parser()
    try:
        a, extra = ap.parse_known_args(argv)
    except SystemExit:
        return {"ok": False, "error": "invalid_params", "message": "could not read the command: " + " ".join(argv[:3])}
    if extra:
        if getattr(a, "style_cmd", None) == "set" and all("=" in e and not e.startswith("-") for e in extra):
            a.knobs = list(a.knobs) + extra
        else:
            return {"ok": False, "error": "invalid_params", "message": "unrecognized arguments: " + " ".join(extra)}
    import contextlib

    try:
        # stdout may be a protocol channel (MCP); anything a command prints goes to stderr
        with contextlib.redirect_stdout(sys.stderr):
            res = a.fn(a)
    except HPError as e:
        res = e.as_dict()
    except SystemExit as e:
        res = {"ok": False, "error": "invalid_params", "message": f"command stopped ({e.code})"}
    # round-trip through JSON so callers get the same plain values the CLI prints
    return json.loads(json.dumps(res, ensure_ascii=False, default=str))


def _utf8_streams():
    """Text on stdin/stdout/stderr is UTF-8 whatever the console code page, also under `python -I`
    (which ignores PYTHONUTF8): Vietnamese names and messages must not raise UnicodeEncodeError."""
    for s in (sys.stdin, sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass


def main(argv=None):
    _utf8_streams()
    argv = list(sys.argv[1:] if argv is None else argv)
    # `hp bake import ...` is spelled with a space in the spec
    joined = {("bake", "import"): "bake-import", ("stack", "init"): "stack-init", ("mask", "set"): "mask-set"}
    if tuple(argv[:2]) in joined:
        argv = [joined[tuple(argv[:2])]] + argv[2:]
    ap = build_parser()
    a, extra = ap.parse_known_args(argv)
    if extra:
        # `hp style set P --preset x warmth=0.6`: knobs after an option land here
        if getattr(a, "style_cmd", None) == "set" and all("=" in e and not e.startswith("-") for e in extra):
            a.knobs = list(a.knobs) + extra
        else:
            ap.error("unrecognized arguments: " + " ".join(extra))
    _absolute_paths(a)
    if a.cmd in ("mcp", "serve"):
        a.fn(a)  # mcp speaks JSON-RPC on stdout; serve runs until stopped
        return 0
    # Blender writes its own messages to fd 1; keep stdout for our one JSON result.
    import os
    sys.stdout.flush()
    real_out = os.dup(1)
    os.dup2(2, 1)
    try:
        res = a.fn(a)
        code = 0
    except HPError as e:
        res, code = e.as_dict(), 2
    except ImportError as e:
        name = getattr(e, "name", None) or str(e)
        res = {"ok": False, "error": "environment",
               "message": f"the Python running HandPaint lacks the package '{name}' ({sys.executable}); "
                          "run `hp doctor` to see what is missing, then setup.cmd (Windows) or setup.sh to install it",
               "missing": name, "python": sys.executable}
        code = 2
    except KeyboardInterrupt:
        res, code = {"ok": False, "error": "interrupted", "message": "stopped by the user"}, 130
    except Exception as e:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        res = {"ok": False, "error": "internal_error",
               "message": f"{type(e).__name__}: {e} (a HandPaint bug; the traceback is on stderr)"}
        code = 3
    sys.stdout.flush()
    os.write(real_out, (json.dumps(res, indent=2, ensure_ascii=False, default=str) + "\n").encode())
    return code


def _quiet_exit(rc: int):
    """Leave without bpy's exit handlers: they can crash once a scene was reset, and on Windows
    bpy's DLL still prints "Error: Not freed memory blocks ..." while the process ends (a leak
    report of Blender's own, harmless, but it reads like a failure). The work and the JSON result
    are already written, so stdout and stderr are pointed at the null device first."""
    import os
    try:
        sys.stdout.flush()
        sys.stderr.flush()
    except Exception:  # noqa: BLE001
        pass
    try:
        null = os.open(os.devnull, os.O_WRONLY)
        os.dup2(null, 1)
        os.dup2(null, 2)
    except OSError:
        pass
    os._exit(rc)


if __name__ == "__main__":
    _quiet_exit(main())

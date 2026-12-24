"""HandPaint project folder (.hpp): layout, project.json, validation.

Layout (spec "Định dạng file project"):
    <name>.hpp/
      project.json
      mesh/<name>.glb            lowpoly, transforms applied, one UV set
      mesh/<name>_high.glb       optional highpoly
      bakes/<set>/*.png          ao, curvature, normal_os, position, id, thickness (+ normal_ts)
      sets/<set>/stack.json ...  (step 2+)
      history/  locks/  cache/  export/
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import shutil
from pathlib import Path

SCHEMA_VERSION = 1

BAKE_MAPS = {
    # name: (bit depth, description)
    "ao": (8, "ambient occlusion, 1 = open, 0 = closed"),
    "curvature": (16, "0.5 flat, >0.5 convex edge, <0.5 concave crease"),
    "normal_os": (16, "object-space normal, rgb = n*0.5+0.5, softened by bevel"),
    "position": (16, "object position normalised to the mesh bounding box"),
    "id": (8, "flat colour per material slot (hp_id)"),
    "thickness": (8, "1 = thin, 0 = thick"),
    "part": (16, "loose piece of the highpoly (stone, tile, plank), (index + 1) / 65535; made with position"),
    "relief": (16, "height of the highpoly over the low face, 0.5 = level; made with position"),
    "normal_ts": (16, "tangent-space normal, highpoly only"),
}

PROJECT_SCHEMA = {
    "type": "object",
    "required": ["schema_version", "name", "mesh", "texture_size", "sets", "bake", "state"],
    "properties": {
        "schema_version": {"const": SCHEMA_VERSION},
        "name": {"type": "string", "minLength": 1},
        "texture_size": {"enum": [256, 512, 1024, 2048, 4096]},
        "state": {"enum": ["draft", "locked"]},
        "mesh": {"type": "object", "required": ["file"]},
        "sets": {"type": "array", "minItems": 1, "items": {
            "type": "object", "required": ["name", "materials"]}},
        "bake": {"type": "object", "required": ["bevel_radius", "ao_distance", "curv_distance",
                                                 "samples", "margin_px"]},
    },
}


class HPError(Exception):
    """Error with a stable code, reported by the CLI as JSON."""

    def __init__(self, code: str, message: str, **extra):
        super().__init__(message)
        self.code = code
        self.extra = extra

    def as_dict(self):
        return {"ok": False, "error": self.code, "message": str(self), **self.extra}


def now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat()


class Project:
    def __init__(self, root: Path):
        self.root = Path(root).resolve()
        self.data: dict = {}

    # ---- paths
    @property
    def json_path(self) -> Path:
        return self.root / "project.json"

    @property
    def name(self) -> str:
        return self.data["name"]

    @property
    def mesh_path(self) -> Path:
        return self.root / self.data["mesh"]["file"]

    @property
    def highpoly_path(self) -> Path | None:
        f = self.data["mesh"].get("highpoly")
        return self.root / f if f else None

    def bake_dir(self, set_name: str) -> Path:
        return self.root / "bakes" / set_name

    def bake_path(self, set_name: str, map_name: str) -> Path:
        return self.bake_dir(set_name) / f"{map_name}.png"

    def set_names(self) -> list[str]:
        return [s["name"] for s in self.data["sets"]]

    def resolve_set(self, set_name: str | None) -> str:
        names = self.set_names()
        if set_name is None:
            return names[0]
        if set_name not in names:
            raise HPError("unknown_set", f"no texture set '{set_name}'", sets=names)
        return set_name

    # ---- io
    @classmethod
    def open(cls, path: str | os.PathLike) -> "Project":
        p = cls(Path(path))
        if not p.json_path.exists():
            raise HPError("not_a_project", f"{p.root} has no project.json")
        p.data = json.loads(p.json_path.read_text(encoding="utf-8"))
        p.validate()
        return p

    def save(self):
        self.data["modified"] = now()
        tmp = self.json_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(self.data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(tmp, self.json_path)

    def validate(self):
        import jsonschema
        try:
            jsonschema.validate(self.data, PROJECT_SCHEMA)
        except jsonschema.ValidationError as e:
            raise HPError("invalid_project", f"project.json: {e.message}",
                          path="/".join(str(x) for x in e.absolute_path)) from None

    def require_draft(self):
        if self.data.get("state") == "locked":
            raise HPError("locked", "this material is locked; only the owner can unlock it in the app or with hp unlock")

    @classmethod
    def create(cls, root: Path, name: str, mesh_src: Path, texture_size: int,
               highpoly_src: Path | None = None) -> "Project":
        root = Path(root).resolve()
        if root.exists() and any(root.iterdir()):
            raise HPError("exists", f"{root} already exists and is not empty")
        for d in ("mesh", "bakes", "sets", "history", "locks", "cache", "export"):
            (root / d).mkdir(parents=True, exist_ok=True)
        p = cls(root)
        p.data = {
            "schema_version": SCHEMA_VERSION,
            "name": name,
            "created": now(),
            "state": "draft",
            "texture_size": texture_size,
            "mesh": {"source": str(mesh_src), "file": f"mesh/{name}.glb"},
            "sets": [],
            "bake": {
                "bevel_radius": None,       # filled from mesh size on import
                "ao_distance": None,
                "curv_distance": None,
                "samples": 16,
                "node_samples": 16,
                "smooth_px": 1.2,
                "margin_px": 8,
                "cage_extrusion": 0.02,
                "maps": ["ao", "curvature", "normal_os", "position", "id", "thickness"],
            },
            "bakes": {},
        }
        if highpoly_src:
            p.data["mesh"]["highpoly_source"] = str(highpoly_src)
            p.data["mesh"]["highpoly"] = f"mesh/{name}_high.glb"
        return p

    def summary(self) -> dict:
        d = self.data
        bakes = {}
        for s in self.set_names():
            bakes[s] = sorted(f.stem for f in self.bake_dir(s).glob("*.png")) if self.bake_dir(s).exists() else []
        return {
            "ok": True,
            "project": str(self.root),
            "name": d["name"],
            "state": d["state"],
            "texture_size": d["texture_size"],
            "mesh": d["mesh"],
            "sets": d["sets"],
            "bake_settings": d["bake"],
            "bakes": bakes,
            "last_bake": d.get("bakes", {}),
        }


def copy_into(src: Path, dst: Path):
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)

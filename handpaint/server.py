"""HandPaint web editor server: `hp serve [path/to/asset.hpp]` then open http://127.0.0.1:8765

Without a project it opens the newest one in the workspace (~/HandPaint, or HP_WORKSPACE), or a
start screen where a person imports a lowpoly OBJ/FBX/glTF (and an optional highpoly).

Every edit the page makes runs the same `hp` command an agent or a script would run (in its own
process, like the MCP server), so the UI, the CLI and MCP never drift apart. After each edit the
server evaluates the texture once and the page reloads it.

The page polls /api/rev, so edits made at the same time by an agent (MCP) or in a terminal show up
in the page within about two seconds.

Locking ("Chốt") is only here and in `hp lock` in a terminal. It needs the per-run token that is
written into the page and the project name typed by a person. MCP has no lock tool.
Plain Python standard library; binds to 127.0.0.1 by default.
"""
from __future__ import annotations

import json
import mimetypes
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .project import HPError, Project

ROOT = Path(__file__).resolve().parent.parent
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".tga", ".bmp", ".webp", ".tif", ".tiff"}
WEB = Path(__file__).resolve().parent / "web"

# commands the page may run; the project path is put in by the server
WRITE_CMDS = {
    ("layer", "add"), ("layer", "update"), ("layer", "remove"), ("layer", "move"),
    ("mask-set",), ("palette", "set"), ("palette", "tint"), ("material", "apply"), ("material", "save-from"),
    ("smart", "apply"), ("smart", "save-from"), ("smart", "regen"),
    ("region", "update"), ("lineart", "edit"), ("pattern", "set"), ("style", "set"),
    ("paint",), ("undo",), ("request-lock",), ("shader", "set"), ("look", "apply"),
    ("light", "bake"), ("crack", "add"), ("crack", "remove"), ("crack", "level"),
}
READ_CMDS = {
    ("status",), ("layer", "list"), ("palette", "get"), ("history",), ("style", "get"),
    ("lineart", "list"), ("pattern", "get"), ("region", "list"), ("inspect",), ("shader", "get"),
    ("crack", "list"), ("crack", "brushes"),
    ("unity", "targets"), ("unity", "link"), ("unity", "unlink"),   # only unity_targets.json in the project
}
# export: writes only into the project's own export folder; the page passes no arguments
EXPORT_CMDS = {("export", "web"), ("export", "unity")}
NO_PROJECT = {("smart", "list"), ("smart", "show"), ("smart", "generators"), ("material", "list"), ("material", "show"), ("look", "list"), ("look", "show"), ("assets", "list")}
# how many leading words are the command (the rest of `cmd` are positionals before the project)
CMD_WORDS = {"layer": 2, "palette": 2, "material": 2, "smart": 2, "region": 2, "lineart": 2, "pattern": 2,
             "style": 2, "shader": 2, "look": 2, "export": 2, "light": 2, "basecolor": 2, "pbr": 2, "assets": 2,
             "unity": 2, "crack": 2}


_THUMBS: dict = {}


def _thumb(f: Path, size=128) -> bytes:
    import io
    from PIL import Image
    key = (str(f), f.stat().st_mtime_ns)
    if key not in _THUMBS:
        im = Image.open(f).convert("RGB")
        im.thumbnail((size, size))
        b = io.BytesIO()
        im.save(b, "PNG")
        _THUMBS[key] = b.getvalue()
    return _THUMBS[key]


class Busy:
    """One write or evaluate at a time; reads wait for writes to finish."""
    lock = threading.RLock()


_INPROC = threading.Lock()  # in-process commands run one at a time (they share caches)


def run_hp(argv: list[str], timeout=600) -> dict:
    from .cli import in_process_ok, run_in_process

    if in_process_ok(argv):
        try:
            with _INPROC:
                return run_in_process(argv)
        except Exception as e:  # keep the editor alive; report like a failed command
            import traceback
            return {"ok": False, "error": "hp_failed", "message": str(e),
                    "log": "\n".join(traceback.format_exc().strip().splitlines()[-12:])}
    return _run_hp_subprocess(argv, timeout)


def _run_hp_subprocess(argv: list[str], timeout=600) -> dict:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    env["PYTHONUTF8"] = "1"   # UTF-8 files and pipes even on a Windows code page
    try:
        r = subprocess.run([sys.executable, "-m", "handpaint.cli", *argv],
                           cwd="/tmp" if os.path.isdir("/tmp") else None, env=env,
                           capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=timeout, encoding="utf-8", errors="replace")
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "timeout", "message": f"hp {' '.join(argv[:2])} took too long"}
    try:
        out = json.loads(r.stdout) if r.stdout.strip() else None
    except json.JSONDecodeError:
        out = None
    if out is None:
        tail = "\n".join(r.stderr.strip().splitlines()[-12:])
        out = {"ok": False, "error": "hp_failed", "message": f"hp exited with {r.returncode}", "log": tail}
    return out


MESH_EXT = {".obj", ".fbx", ".glb", ".gltf"}
SIDE_EXT = {".mtl", ".bin", ".png", ".jpg", ".jpeg"}   # files an OBJ/glTF may point to
SAMPLES = ROOT / "examples" / "meshes"
UPLOAD_LIMIT = 300 * 1024 * 1024


def _safe_name(t: str, fallback="asset") -> str:
    t = re.sub(r"[^A-Za-z0-9_\-]+", "_", (t or "").strip()).strip("_")[:60]
    return t or fallback


def default_workspace() -> Path:
    return Path(os.environ.get("HP_WORKSPACE") or (Path.home() / "HandPaint")).resolve()


class App:
    def __init__(self, project: str | None, workspace: str | None = None):
        self.workspace = Path(workspace).resolve() if workspace else default_workspace()
        self.workspace.mkdir(parents=True, exist_ok=True)
        self.token = secrets.token_urlsafe(18)
        self.last_ui_rev = None
        self.p = None
        self.root = None
        self.job = None              # the running or last import
        if project:
            self.open(project, check_place=False)
        else:
            found = self.list_projects()
            if found:
                self.open(found[0]["path"], check_place=False)

    # ------------------------------------------------------------------ projects
    def _places(self):
        return [self.workspace, (ROOT / "examples").resolve()]

    def list_projects(self) -> list:
        out = []
        for place in self._places():
            if not place.is_dir():
                continue
            for d in place.glob("*.hpp"):
                f = d / "project.json"
                if not f.is_file():
                    continue
                try:
                    data = json.loads(f.read_text(encoding="utf-8"))
                except Exception:  # noqa: BLE001
                    continue
                out.append({"name": data.get("name", d.stem), "path": str(d.resolve()),
                            "state": data.get("state"), "mtime": f.stat().st_mtime,
                            "example": place != self.workspace,
                            "current": self.root is not None and d.resolve() == self.root})
        out.sort(key=lambda x: (x["example"], -x["mtime"]))
        return out

    def open(self, project: str, check_place=True) -> dict:
        d = Path(project).resolve()
        if check_place and not any(pl in d.parents for pl in self._places()):
            raise HPError("not_allowed", "the editor opens projects in its workspace or the examples only")
        if not (d / "project.json").is_file():
            raise HPError("not_found", f"no HandPaint project at {d}")
        with Busy.lock:
            self.p = Project.open(d)
            self.root = self.p.root
            self.last_ui_rev = None
        self._warm(self.root)
        return {"ok": True, "project": str(self.root), "name": self.p.name}

    @staticmethod
    def _warm(root):
        """Load the bakes and noise in the background so the first edit is quick."""
        def go():
            from .cli import warm_caches
            try:
                with _INPROC:
                    warm_caches(root)
            except Exception:
                pass
        threading.Thread(target=go, daemon=True).start()

    def require(self):
        if self.p is None:
            raise HPError("no_project", "no project is open; import a mesh or open a project first")

    def samples(self) -> list:
        if not SAMPLES.is_dir():
            return []
        out = []
        for f in sorted(SAMPLES.glob("*_low.*")):
            if f.suffix.lower() not in MESH_EXT:
                continue
            base = f.name[: -len("_low" + f.suffix)]
            high = next((h for h in SAMPLES.glob(base + "_high.*") if h.suffix.lower() in MESH_EXT), None)
            out.append({"name": base, "low": f.name, "high": high.name if high else None})
        return out

    # ------------------------------------------------------------------ import
    def save_upload(self, batch: str, filename: str, data: bytes) -> dict:
        batch = _safe_name(batch, "")
        if not batch:
            raise HPError("bad_request", "missing upload batch id")
        name = Path(filename or "").name
        ext = Path(name).suffix.lower()
        if ext not in MESH_EXT | SIDE_EXT:
            raise HPError("bad_mesh_format", f"'{name}' is not a mesh the editor takes (.obj, .fbx, .glb, .gltf, plus .mtl)")
        safe = _safe_name(Path(name).stem, "mesh") + ext
        d = self.workspace / "_uploads" / batch
        d.mkdir(parents=True, exist_ok=True)
        (d / safe).write_bytes(data)
        return {"ok": True, "batch": batch, "file": safe, "bytes": len(data)}

    def start_import(self, body: dict) -> dict:
        if self.job and self.job.get("running"):
            raise HPError("busy", "an import is already running")
        size = int(body.get("size") or 1024)
        if size not in (512, 1024, 2048):
            raise HPError("bad_request", "texture size must be 512, 1024 or 2048")
        if body.get("sample"):
            smp = next((x for x in self.samples() if x["name"] == body["sample"]), None)
            if not smp:
                raise HPError("not_found", "no such sample mesh")
            low = SAMPLES / smp["low"]
            high = SAMPLES / smp["high"] if smp["high"] and body.get("use_high", True) else None
            default_name = smp["name"]
        else:
            d = self.workspace / "_uploads" / _safe_name(body.get("batch") or "", "x")
            low = d / Path(str(body.get("low") or "")).name
            high = d / Path(str(body.get("high"))).name if body.get("high") else None
            if not low.is_file() or low.suffix.lower() not in MESH_EXT:
                raise HPError("bad_request", "upload the lowpoly mesh first")
            if high is not None and (not high.is_file() or high.suffix.lower() not in MESH_EXT):
                raise HPError("bad_request", "the highpoly file did not upload")
            default_name = low.stem.removesuffix("_low")
        name = _safe_name(body.get("name") or default_name)
        out = self.workspace / f"{name}.hpp"
        if out.exists():
            n = 2
            while (self.workspace / f"{name}_{n}.hpp").exists():
                n += 1
            name = f"{name}_{n}"
            out = self.workspace / f"{name}.hpp"
        argv = ["new", str(low), "--name", name, "--out", str(out), "--size", str(size), "--ready"]
        if high is not None:
            argv += ["--high", str(high)]
        self.job = {"running": True, "name": name, "project": str(out), "started": time.time(),
                    "step": "Đang nhập mesh, bake map và tạo lớp (khoảng 1–2 phút)…"}

        def work():
            res = run_hp(argv, timeout=1800)
            job = dict(self.job)
            job["running"] = False
            job["seconds"] = round(time.time() - job["started"], 1)
            job["result"] = res
            if res.get("ok"):
                try:
                    self.open(str(out), check_place=False)
                    job["opened"] = True
                except HPError as e:
                    job["result"] = e.as_dict()
            elif out.exists() and not (out / "project.json").exists():
                shutil.rmtree(out, ignore_errors=True)
            self.job = job

        threading.Thread(target=work, daemon=True).start()
        return {"ok": True, "job": self.job}

    def job_status(self) -> dict:
        j = dict(self.job or {})
        if j.get("running"):
            j["elapsed"] = round(time.time() - j["started"], 1)
        return {"ok": True, "job": j or None}

    # ------------------------------------------------------------------ state
    def _inputs(self, set_name=None):
        files = [self.root / "project.json"]
        sets = [set_name] if set_name else [d.name for d in (self.root / "sets").iterdir() if d.is_dir()]
        for s in sets:
            files += [self.root / "sets" / s / n for n in ("stack.json", "lineart.json", "regions.json")]
        return files

    def rev(self) -> str:
        """Changes whenever an edit lands, from the page, an agent or a terminal."""
        if self.root is None:
            return "none"
        parts = []
        for f in self._inputs():
            try:
                parts.append(f"{f.stat().st_mtime_ns}")
            except FileNotFoundError:
                parts.append("-")
        hist = self.root / "history"
        n = sum(1 for _ in hist.rglob("*.json")) if hist.exists() else 0
        return f"{hash(tuple(parts)) & 0xFFFFFFFF:08x}-{n}"

    def albedo(self, set_name: str) -> Path:
        """The final texture, evaluated again if any input is newer than it."""
        f = self.root / "cache" / set_name / "albedo.png"
        newest = max((x.stat().st_mtime for x in self._inputs(set_name) if x.exists()), default=0)
        if not f.exists() or f.stat().st_mtime < newest:
            with Busy.lock:
                if not f.exists() or f.stat().st_mtime < newest:
                    r = run_hp(["evaluate", str(self.root), "--set", set_name])
                    if not r.get("ok"):
                        raise HPError(r.get("error", "evaluate_failed"), r.get("message", ""))
        return f

    def flat(self, set_name: str) -> Path:
        """Paint without the form light layer, for the cel shader; cached like albedo."""
        f = self.root / "cache" / set_name / "albedo_flat.png"
        newest = max((x.stat().st_mtime for x in self._inputs(set_name) if x.exists()), default=0)
        if not f.exists() or f.stat().st_mtime < newest:
            with Busy.lock:
                if not f.exists() or f.stat().st_mtime < newest:
                    r = run_hp(["evaluate", str(self.root), "--set", set_name, "--flat"])
                    if not r.get("ok"):
                        raise HPError(r.get("error", "evaluate_failed"), r.get("message", ""))
        return f

    def channel(self, set_name: str, channel: str) -> Path:
        if channel == "final":
            return self.albedo(set_name)
        if channel == "flat":
            return self.flat(set_name)
        with Busy.lock:
            out = self.root / "cache" / set_name / "web" / (channel.replace(":", "_") + ".png")
            r = run_hp(["texture", str(self.root), "--set", set_name, "--channel", channel, "--out", str(out)])
        if not r.get("ok"):
            raise HPError(r.get("error", "texture_failed"), r.get("message", ""))
        return Path(r["file"])

    # ------------------------------------------------------------------ commands
    def build_argv(self, cmd: list, args: list) -> tuple[list, bool]:
        if not cmd or not all(isinstance(x, str) for x in cmd + args):
            raise HPError("bad_request", "cmd and args must be lists of strings")
        nw = CMD_WORDS.get(cmd[0], 1)
        key = tuple(cmd[:nw])
        if key in NO_PROJECT:
            return [*cmd, *args], False
        if key in EXPORT_CMDS:
            if len(cmd) != 2:
                raise HPError("not_allowed", "bad export command")
            # Unity: only into a target linked to this project (hp unity link), named by its id
            if key == ("export", "unity") and len(args) == 2 and args[0] == "--target":
                return [*cmd, str(self.root), *args], False
            if args:
                raise HPError("not_allowed", "the editor exports to the project's export folder or a linked Unity target")
            return [*cmd, str(self.root)], False
        if key not in WRITE_CMDS and key not in READ_CMDS:
            raise HPError("not_allowed", f"the editor does not run 'hp {' '.join(key)}'")
        for x in args:
            if x in ("--project",):
                raise HPError("not_allowed", "the editor works on its own project only")
        return [*cmd, str(self.root), *args], key in WRITE_CMDS

    def run(self, cmd: list, args: list, set_name: str | None) -> dict:
        if not (cmd and tuple(cmd[:2]) in NO_PROJECT):
            self.require()
        argv, is_write = self.build_argv(cmd, args)
        if tuple(cmd[:2]) in EXPORT_CMDS:
            with Busy.lock:  # not while an edit is evaluating the texture
                return run_hp(argv)
        if not is_write:
            return run_hp(argv)
        with Busy.lock:
            t0 = time.time()
            res = run_hp(argv)
            out = {"result": res}
            if res.get("ok") and set_name and cmd[0] != "request-lock" and not res.get("albedo"):
                ev = run_hp(["evaluate", str(self.root), "--set", set_name])
                out["evaluate"] = ev
            out["seconds"] = round(time.time() - t0, 2)
            out["rev"] = self.rev()
            self.last_ui_rev = out["rev"]
            out["ok"] = bool(res.get("ok"))
            return out

    def import_tip(self, filename, data, name=""):
        """A picture from the page becomes an alpha tip with a preset of the same name."""
        import tempfile
        ext = Path(filename).suffix.lower()
        if ext not in IMAGE_EXT:
            raise HPError("bad_image", f"pick a picture ({', '.join(sorted(IMAGE_EXT))})")
        with tempfile.TemporaryDirectory() as td:
            f = Path(td) / ("tip" + ext)
            f.write_bytes(data)
            argv = ["brush", "import", str(f), "--preset", "--force", "--name", name or Path(filename).stem,
                    "--label", (name or Path(filename).stem)[:40]]
            with Busy.lock:
                return run_hp(argv)

    def import_basecolor(self, filename: str, data: bytes, set_name: str | None, material: str) -> dict:
        """The page sends the picture's bytes; it is kept under cache/ and added as a base colour layer."""
        self.require()
        name = Path(filename or "").name
        ext = Path(name).suffix.lower()
        if ext not in IMAGE_EXT:
            raise HPError("bad_image_format", f"'{name}' is not a picture the editor takes (png, jpg, tga, bmp, webp, tif)")
        d = self.root / "cache" / "_upload_img"
        d.mkdir(parents=True, exist_ok=True)
        f = d / (_safe_name(Path(name).stem, "image") + ext)
        f.write_bytes(data)
        args = [str(f)]
        if material:
            args += ["--material", material]
        if set_name:
            args += ["--set", set_name]
        argv = ["basecolor", "import", str(self.root)] + args
        with Busy.lock:
            t0 = time.time()
            res = run_hp(argv)
            out = {"result": res, "ok": bool(res.get("ok")), "seconds": round(time.time() - t0, 2)}
            out["rev"] = self.rev()
            self.last_ui_rev = out["rev"]
        try:
            f.unlink()
        except OSError:
            pass
        return out

    def solve_camera(self, filename: str, data: bytes, name: str, pairs: str) -> dict:
        """The page sends a reference picture and point pairs; the camera is saved in the project's cameras/."""
        self.require()
        ext = Path(Path(filename or "").name).suffix.lower()
        if ext not in (".png", ".jpg", ".jpeg", ".webp"):
            raise HPError("bad_image_format", "a reference picture must be png, jpg or webp")
        d = self.root / "cache" / "_upload_img"
        d.mkdir(parents=True, exist_ok=True)
        f = d / f"ref_{_safe_name(name, 'anh_mau')}{ext}"
        f.write_bytes(data)
        try:
            with Busy.lock:
                res = run_hp(["camera", "solve", str(self.root), "--image", str(f), "--name", name,
                              "--pairs", json.dumps(json.loads(pairs or "[]"))])
        finally:
            f.unlink(missing_ok=True)
        return {"ok": True, "result": res} if res.get("ok") else res

    def pbr_texture(self, body: dict) -> dict:
        """Wrap a tiling texture set from the asset library around the mesh and paint it in."""
        self.require()
        from .assets import NAME_RE
        name = str(body.get("texture") or "")
        if not NAME_RE.match(name):
            raise HPError("bad_request", "pick a texture from the library")
        argv = ["pbr", "import", str(self.root), "--texture", name]
        if body.get("set"):
            argv += ["--set", str(body["set"])]
        for k, flag in (("tile", "--tile"), ("strength", "--strength")):
            if body.get(k) is not None:
                argv += [flag, str(float(body[k]))]
        if body.get("material"):
            argv += ["--material", str(body["material"])[:200]]
        if body.get("slot"):
            argv += ["--slot", str(body["slot"])[:32]]
        if body.get("keep_base"):
            argv.append("--keep-base")
        with Busy.lock:
            t0 = time.time()
            res = run_hp(argv)
            out = {"result": res, "ok": bool(res.get("ok")), "seconds": round(time.time() - t0, 2)}
            out["rev"] = self.rev()
            self.last_ui_rev = out["rev"]
        return out

    def save_pbr_file(self, batch: str, filename: str, data: bytes) -> dict:
        """One map of a PBR set; kept under cache/_upload_pbr/<batch>/ until pbr_import runs."""
        self.require()
        name = Path(filename or "").name
        ext = Path(name).suffix.lower()
        if ext not in IMAGE_EXT:
            raise HPError("bad_image_format", f"'{name}' is not a picture the editor takes (png, jpg, tga, bmp, webp, tif)")
        d = self.root / "cache" / "_upload_pbr" / _safe_name(batch, "x")
        d.mkdir(parents=True, exist_ok=True)
        (d / (_safe_name(Path(name).stem, "map") + ext)).write_bytes(data)
        return {"ok": True}

    def pbr_import(self, body: dict) -> dict:
        self.require()
        import shutil
        d = self.root / "cache" / "_upload_pbr" / _safe_name(str(body.get("batch") or ""), "x")
        if not d.is_dir():
            raise HPError("bad_request", "upload the maps first")
        argv = ["pbr", "import", str(self.root), "--dir", str(d)]
        if body.get("set"):
            argv += ["--set", str(body["set"])]
        if body.get("strength") is not None:
            argv += ["--strength", str(float(body["strength"]))]
        if body.get("normal_format") in ("gl", "dx"):
            argv += ["--normal-format", body["normal_format"]]
        for k in ("keep_base", "keep_pattern_ink", "flip_v"):
            if body.get(k):
                argv.append("--" + k.replace("_", "-"))
        with Busy.lock:
            t0 = time.time()
            try:
                res = run_hp(argv)
            finally:
                shutil.rmtree(d, ignore_errors=True)
            out = {"result": res, "ok": bool(res.get("ok")), "seconds": round(time.time() - t0, 2)}
            out["rev"] = self.rev()
            self.last_ui_rev = out["rev"]
        return out

    def lock(self, name: str, note: str) -> dict:
        self.require()
        from .lock import lock
        with Busy.lock:
            p = Project.open(self.root)
            if name.strip() != p.name:
                raise HPError("not_confirmed", "the project name does not match; nothing was locked")
            res = lock(p, by="web", note=note)
            self.p = p
            res["rev"] = self.last_ui_rev = self.rev()
            return res

    def unlock(self, name: str) -> dict:
        self.require()
        from .lock import unlock
        with Busy.lock:
            p = Project.open(self.root)
            if name.strip() != p.name:
                raise HPError("not_confirmed", "the project name does not match; nothing was unlocked")
            res = unlock(p, by="web")
            self.p = p
            res["rev"] = self.last_ui_rev = self.rev()
            return res

    def dismiss_request(self) -> dict:
        self.require()
        with Busy.lock:
            p = Project.open(self.root)
            req = p.data.pop("lock_request", None)
            p.save()
            return {"ok": True, "dismissed": req, "rev": self.rev()}


LOCAL_NAMES = {"127.0.0.1", "localhost", "::1", "[::1]"}


def _host_name(value: str) -> str:
    """'127.0.0.1:8765' -> '127.0.0.1', '[::1]:8765' -> '::1', 'http://x:1/' -> 'x' (lower case)."""
    v = (value or "").strip().lower()
    if "://" in v:
        v = urlparse(v).netloc
    if v.startswith("["):
        return v[1:v.find("]")] if "]" in v else v
    return v.rsplit(":", 1)[0] if v.count(":") == 1 else v


def make_handler(app: App, bind_host: str = "127.0.0.1"):
    # Only names that really point at this server are accepted in Host (and Origin), so a web page
    # cannot reach the editor through a domain re-pointed at 127.0.0.1 (DNS rebinding) and read the token.
    allowed = set(LOCAL_NAMES)
    open_to_network = bind_host in ("0.0.0.0", "", "::")
    if not open_to_network:
        allowed.add(_host_name(bind_host))

    class H(BaseHTTPRequestHandler):
        server_version = "HandPaint"

        def log_message(self, fmt, *a):  # quiet; errors still go to stderr below
            pass

        def _host_ok(self) -> bool:
            if open_to_network:      # the user chose --host 0.0.0.0: any name may reach it
                return True
            host = _host_name(self.headers.get("Host", ""))
            if host not in allowed:
                return False
            origin = self.headers.get("Origin")
            if origin and origin != "null" and _host_name(origin) not in allowed:
                return False
            return True

        def _refuse_host(self):
            self._send(421, json.dumps({"ok": False, "error": "bad_host",
                                        "message": "open the editor at http://127.0.0.1:<port>/"}).encode())

        # ------------------------------------------------------------ replies
        def _send(self, code, body: bytes, ctype="application/json; charset=utf-8", cache=False):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "max-age=3600" if cache else "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, code=200):
            self._send(code, json.dumps(obj, ensure_ascii=False, default=str).encode())

        def _file(self, f: Path, cache=False):
            ctype = mimetypes.guess_type(str(f))[0] or "application/octet-stream"
            if f.suffix == ".js":
                ctype = "text/javascript; charset=utf-8"
            self._send(200, f.read_bytes(), ctype, cache=cache)

        def _png_bytes(self, data: bytes):
            self._send(200, data, "image/png", cache=True)

        def _err(self, e: Exception, code=400):
            if isinstance(e, HPError):
                self._json(e.as_dict(), code)
            else:
                sys.stderr.write(f"[hp serve] {type(e).__name__}: {e}\n")
                self._json({"ok": False, "error": "server_error", "message": str(e)}, 500)

        # ------------------------------------------------------------ GET
        def do_GET(self):
            if not self._host_ok():
                return self._refuse_host()
            u = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            path = u.path
            try:
                if path in ("/", "/index.html"):
                    html = (WEB / "index.html").read_text(encoding="utf-8")
                    html = html.replace("__HP_TOKEN__", app.token).replace("__HP_MODE__", "live")
                    return self._send(200, html.encode(), "text/html; charset=utf-8")
                if path.startswith("/web/"):
                    f = (WEB / path[5:]).resolve()
                    if WEB.resolve() not in f.parents or not f.is_file():
                        return self._json({"ok": False, "error": "not_found"}, 404)
                    return self._file(f, cache="/vendor/" in path)
                if path == "/api/projects":
                    return self._json({"ok": True, "workspace": str(app.workspace),
                                       "projects": app.list_projects(), "samples": app.samples()})
                if path == "/api/job":
                    return self._json(app.job_status())
                if path == "/api/brushes":
                    from .paint import presets, tip_names
                    root = app.p.root if app.p is not None else None
                    return self._json({"ok": True, "brushes": [dict(name=k, **v) for k, v in presets(root).items()],
                                       "tips": tip_names(root)})
                if path == "/api/brush-tip":
                    from .paint import tip_path
                    name = (parse_qs(u.query).get("name") or [""])[0]
                    f = tip_path(name, app.p.root if app.p is not None else None) if name.replace("_", "").isalnum() else None
                    if f is None:
                        return self._json({"ok": False, "error": "unknown_tip"}, 404)
                    return self._file(f)
                if path == "/api/asset-thumb":
                    from . import assets as _assets
                    from .pbr import scan_dir
                    name = (parse_qs(u.query).get("name") or [""])[0]
                    if not _assets.NAME_RE.match(name or ""):
                        return self._json({"ok": False, "error": "unknown_texture"}, 404)
                    try:
                        f = scan_dir(_assets.texture_dir(name)).get("albedo")
                    except HPError:
                        f = None
                    if f is None:
                        return self._json({"ok": False, "error": "unknown_texture"}, 404)
                    return self._png_bytes(_thumb(f))
                if path == "/api/info" and app.p is None:
                    return self._json({"ok": True, "empty": True, "mode": "live", "workspace": str(app.workspace)})
                if path == "/api/rev" and app.p is None:
                    return self._json({"rev": "none", "state": None, "empty": True})
                if path.startswith("/api/") and path not in ("/api/rev", "/api/info") and app.p is None:
                    raise HPError("no_project", "no project is open")
                if path == "/api/rev":
                    p = Project.open(app.root)
                    return self._json({"rev": app.rev(), "state": p.data["state"],
                                       "lock_request": p.data.get("lock_request"),
                                       "from_ui": app.rev() == app.last_ui_rev})
                if path == "/api/cameras":
                    from .refcam import load_all
                    return self._json({"ok": True, "cameras": [dict(name=k, **v) for k, v in load_all(app.p).items()]})
                if path == "/api/camera-picture":
                    from .refcam import load
                    c = load(app.p, q.get("name", ""))
                    f = app.p.root / "cameras" / Path(c["image"]).name if c and c.get("image") else None
                    if f is None or not f.is_file() or f.suffix.lower() not in IMAGE_EXT:
                        return self._json({"ok": False, "error": "unknown_camera"}, 404)
                    return self._file(f)
                if path == "/api/mesh":
                    return self._file(app.p.mesh_path)
                if path == "/api/texture":
                    set_name = app.p.resolve_set(q.get("set"))
                    return self._file(app.channel(set_name, q.get("channel", "final")))
                if path == "/api/info":
                    p = Project.open(app.root)
                    return self._json({"ok": True, "name": p.name, "mode": "live", "project_path": str(p.root),
                                       "sets": p.set_names(), "bbox_min": p.data["mesh"].get("bbox_min"),
                                       "bbox_size": p.data["mesh"].get("bbox_size"),
                                       "texture_size": p.data["texture_size"]})
                return self._json({"ok": False, "error": "not_found"}, 404)
            except Exception as e:  # noqa: BLE001
                return self._err(e)

        # ------------------------------------------------------------ POST
        def do_POST(self):
            if not self._host_ok():
                return self._refuse_host()
            u = urlparse(self.path)
            try:
                n = int(self.headers.get("Content-Length") or 0)
                # every POST carries the per-run token, so other web pages cannot post here
                if self.headers.get("X-HP-Token") != app.token:
                    return self._json({"ok": False, "error": "bad_token",
                                       "message": "reload the page (the server was restarted)"}, 403)
                # each page says which project it shows; another tab may have opened a different one since
                from urllib.parse import unquote as _unq
                page_proj = _unq(self.headers.get("X-HP-Project", ""))
                if (page_proj and app.root is not None and u.path not in ("/api/open", "/api/import", "/api/upload")
                        and Path(page_proj).resolve() != Path(app.root).resolve()):
                    return self._json({"ok": False, "error": "project_changed",
                                       "message": f"this page shows {Path(page_proj).name}, but the editor now has "
                                                  f"{Path(app.root).name} open (another tab opened it); reload the page",
                                       "page_project": page_proj, "open_project": str(app.root)}, 409)
                if u.path == "/api/upload":
                    if n > UPLOAD_LIMIT:
                        raise HPError("too_large", "a mesh file can be up to 300 MB")
                    from urllib.parse import unquote
                    return self._json(app.save_upload(self.headers.get("X-HP-Batch", ""),
                                                      unquote(self.headers.get("X-HP-Filename", "")),
                                                      self.rfile.read(n)))
                if u.path == "/api/basecolor":
                    if n > 80_000_000:
                        raise HPError("too_large", "a picture can be up to 80 MB")
                    from urllib.parse import unquote
                    return self._json(app.import_basecolor(unquote(self.headers.get("X-HP-Filename", "")),
                                                           self.rfile.read(n), self.headers.get("X-HP-Set") or None,
                                                           unquote(self.headers.get("X-HP-Material", ""))))
                if u.path == "/api/camera":
                    if n > 80_000_000:
                        raise HPError("too_large", "a picture can be up to 80 MB")
                    from urllib.parse import unquote
                    return self._json(app.solve_camera(unquote(self.headers.get("X-HP-Filename", "")), self.rfile.read(n),
                                                       unquote(self.headers.get("X-HP-Name", "")),
                                                       self.headers.get("X-HP-Pairs", "")))
                if u.path == "/api/pbr-file":
                    if n > 80_000_000:
                        raise HPError("too_large", "a picture can be up to 80 MB")
                    from urllib.parse import unquote
                    return self._json(app.save_pbr_file(self.headers.get("X-HP-Batch", ""),
                                                        unquote(self.headers.get("X-HP-Filename", "")),
                                                        self.rfile.read(n)))
                if u.path == "/api/brush-tip":
                    if n > 30_000_000:
                        raise HPError("too_large", "a picture can be up to 30 MB")
                    from urllib.parse import unquote
                    return self._json(app.import_tip(unquote(self.headers.get("X-HP-Filename", "")),
                                                     self.rfile.read(n), unquote(self.headers.get("X-HP-Name", ""))))
                if n > 4_000_000:
                    raise HPError("too_large", "request body is too large")
                body = json.loads(self.rfile.read(n) or b"{}")
                if u.path == "/api/import":
                    return self._json(app.start_import(body))
                if u.path == "/api/open":
                    return self._json(app.open(str(body.get("project", ""))))
                if u.path == "/api/run":
                    return self._json(app.run(body.get("cmd") or [], body.get("args") or [], body.get("set")))
                if u.path == "/api/pbr-import":
                    return self._json(app.pbr_import(body))
                if u.path == "/api/pbr-texture":
                    return self._json(app.pbr_texture(body))
                if u.path == "/api/lock":
                    return self._json(app.lock(str(body.get("name", "")), str(body.get("note", ""))[:300]))
                if u.path == "/api/unlock":
                    return self._json(app.unlock(str(body.get("name", ""))))
                if u.path == "/api/dismiss-request":
                    return self._json(app.dismiss_request())
                return self._json({"ok": False, "error": "not_found"}, 404)
            except Exception as e:  # noqa: BLE001
                return self._err(e)

    return H


def serve(project: str | None = None, host="127.0.0.1", port=8765, open_browser=False, workspace=None):
    app = App(project, workspace)
    httpd = ThreadingHTTPServer((host, port), make_handler(app, host))
    url = f"http://{'127.0.0.1' if host in ('0.0.0.0', '') else host}:{port}/"
    what = app.p.name if app.p else "no project yet (import a mesh in the page)"
    sys.stderr.write(f"HandPaint editor, {what}: {url}  (Ctrl+C to stop)\n")
    sys.stderr.write(f"workspace: {app.workspace}\n")
    if host not in ("127.0.0.1", "localhost"):
        sys.stderr.write("note: listening beyond this computer; anyone who can open the page can edit\n")
    sys.stderr.flush()
    if open_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()

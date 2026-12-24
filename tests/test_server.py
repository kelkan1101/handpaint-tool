"""Web editor server: page loads, writes need the page's token, lock needs the typed name."""
from __future__ import annotations

import json
import os
import re
import shutil
import socket
import subprocess
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path

from _common import PY, ROOT, copy_example


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="hp_srv_"))
        cls.P = copy_example("sample_block", cls.tmp)
        cls.port = free_port()
        env = dict(os.environ, PYTHONUTF8="1", PYTHONPATH=str(ROOT))
        cls.proc = subprocess.Popen([PY, "-m", "handpaint.cli", "serve", str(cls.P), "--port", str(cls.port)],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                    cwd=tempfile.gettempdir(), env=env)
        cls.base = f"http://127.0.0.1:{cls.port}"
        for _ in range(120):
            try:
                cls.html = urllib.request.urlopen(cls.base + "/", timeout=2).read().decode("utf-8")
                break
            except OSError:
                time.sleep(0.5)
        else:
            raise RuntimeError("server did not start")
        m = re.search(r"""["']([A-Za-z0-9_\-]{20,})["']""", cls.html.split("__HP_TOKEN__")[0]
                      if "__HP_TOKEN__" in cls.html else cls.html)
        cls.token = cls._find_token(cls.html)

    @staticmethod
    def _find_token(html):
        m = re.search(r"""HP_TOKEN\s*=\s*["']([^"']+)["']""", html) or \
            re.search(r"""token["']?\s*[:=]\s*["']([A-Za-z0-9_\-]{16,})["']""", html)
        return m.group(1) if m else None

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        try:
            cls.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            cls.proc.kill()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def post(self, path, body, token=None):
        req = urllib.request.Request(self.base + path, data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json",
                                              **({"X-HP-Token": token} if token else {})})
        try:
            return json.loads(urllib.request.urlopen(req, timeout=300).read())
        except urllib.error.HTTPError as e:
            return json.loads(e.read() or b"{}")

    def test_reference_camera_and_cracks(self):
        import io
        import sys
        sys.path.insert(0, str(ROOT))
        from PIL import Image
        from test_blend_crack import ref_camera
        pairs, size = ref_camera(self.P)
        b = io.BytesIO()
        Image.new("RGB", (size, size), (80, 80, 80)).save(b, "PNG")

        def send(token, name="goc_web", fn="anh.png"):
            req = urllib.request.Request(self.base + "/api/camera", data=b.getvalue(), headers={
                "X-HP-Filename": fn, "X-HP-Name": name, "X-HP-Pairs": json.dumps(pairs), **({"X-HP-Token": token} if token else {})})
            try:
                return json.loads(urllib.request.urlopen(req, timeout=120).read())
            except urllib.error.HTTPError as e:
                return json.loads(e.read() or b"{}")
        self.assertEqual(send(None)["error"], "bad_token")
        self.assertEqual(send(self.token, name="../x")["error"], "bad_name")
        self.assertEqual(send(self.token, fn="a.exe")["error"], "bad_image_format")
        self.assertLess(send(self.token)["result"]["mean_error_px"], 1)
        cams = json.loads(urllib.request.urlopen(self.base + "/api/cameras").read())["cameras"]
        self.assertEqual([c["name"] for c in cams], ["goc_web"])
        self.assertEqual(urllib.request.urlopen(self.base + "/api/camera-picture?name=goc_web").read()[:4], b"\x89PNG")
        with self.assertRaises(urllib.error.HTTPError):
            urllib.request.urlopen(self.base + "/api/camera-picture?name=../project")
        line = json.dumps([{"points": [[-0.3, -0.5, 0.9], [0.2, -0.5, 0.7]]}])
        r = self.post("/api/run", {"cmd": ["crack", "add"], "args": ["--set", "main", "--lines", line]}, self.token)
        self.assertEqual(r["result"]["added"], ["c1"])
        r = self.post("/api/run", {"cmd": ["crack", "list"], "args": []}, self.token)
        self.assertEqual(len(r["layers"][0]["lines"]), 1)

    def get_with_host(self, host, origin=None):
        req = urllib.request.Request(self.base + "/", headers={"Host": host, **({"Origin": origin} if origin else {})})
        try:
            return urllib.request.urlopen(req, timeout=10).status
        except urllib.error.HTTPError as e:
            return e.code

    def test_other_host_names_refused(self):
        # DNS rebinding: a page on evil.example re-pointed at 127.0.0.1 must not get the page or the token
        self.assertEqual(self.get_with_host("evil.example:%d" % self.port), 421)
        self.assertEqual(self.get_with_host("127.0.0.1:%d" % self.port, origin="http://evil.example"), 421)
        self.assertEqual(self.get_with_host("localhost:%d" % self.port), 200)
        self.assertEqual(self.get_with_host("127.0.0.1:%d" % self.port), 200)

    def test_page_loads(self):
        self.assertIn("<html", self.html.lower())

    def test_post_without_token_refused(self):
        r = self.post("/api/run", {"cmd": ["status"], "args": []})
        self.assertEqual(r.get("error"), "bad_token")

    def test_read_with_token(self):
        self.assertTrue(self.token, "page carries no token")
        r = self.post("/api/run", {"cmd": ["status"], "args": []}, self.token)
        self.assertTrue(r.get("ok", True), r)

    def test_lock_needs_project_name(self):
        r = self.post("/api/lock", {"name": "wrong-name"}, self.token)
        self.assertFalse(r.get("ok"), r)
        state = json.loads((self.P / "project.json").read_text("utf-8"))["state"]
        self.assertNotEqual(state, "locked")

    def test_export_from_page(self):
        r = self.post("/api/run", {"cmd": ["export", "web"], "args": []}, self.token)
        self.assertTrue(r.get("ok"), r)
        self.assertTrue(str(r.get("dir", "")).startswith(str(self.P)), r)
        bad = self.post("/api/run", {"cmd": ["export", "web"], "args": ["--out", "/tmp/elsewhere"]}, self.token)
        self.assertFalse(bad.get("ok"), bad)

    def test_brushes_and_tips(self):
        d = json.loads(urllib.request.urlopen(self.base + "/api/brushes", timeout=10).read())
        self.assertIn("crack", d["tips"])
        r = urllib.request.urlopen(self.base + "/api/brush-tip?name=moss", timeout=10)
        self.assertEqual(r.headers.get_content_type(), "image/png")
        with self.assertRaises(urllib.error.HTTPError):
            urllib.request.urlopen(self.base + "/api/brush-tip?name=../x", timeout=10)

    def test_pbr_upload_and_import(self):
        from test_pbr import make_set
        d = make_set(self.tmp / "srv_maps", 128)
        batch = "t1"
        for f in sorted(d.iterdir()):
            req = urllib.request.Request(self.base + "/api/pbr-file", data=f.read_bytes(),
                                         headers={"X-HP-Token": self.token, "X-HP-Batch": batch,
                                                  "X-HP-Filename": f.name})
            self.assertTrue(json.loads(urllib.request.urlopen(req, timeout=60).read()).get("ok"))
        r = self.post("/api/pbr-import", {"batch": batch, "strength": 0.8}, self.token)
        self.assertTrue(r.get("ok"), r)
        self.assertGreaterEqual(len(r["result"]["layers"]), 5)
        self.assertFalse((self.P / "cache" / "_upload_pbr" / batch).exists())

    def test_editor_refuses_other_commands(self):
        r = self.post("/api/run", {"cmd": ["lock"], "args": []}, self.token)
        self.assertFalse(r.get("ok"), r)


if __name__ == "__main__":
    unittest.main()

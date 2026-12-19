"""Files are read and written as UTF-8 whatever the system code page (also under `python -I`, which
ignores PYTHONUTF8), and scripts that use HandPaint and bpy in-process exit with their own code."""
from __future__ import annotations

import ast
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from _common import PY, ROOT, copy_example


def text_io_without_encoding(path: Path) -> list:
    """Calls that would use the system code page: read_text(), write_text(x), open(f) / open(f, 'r'|'w'|'a')."""
    bad = []
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for n in ast.walk(tree):
        if not isinstance(n, ast.Call) or any(k.arg == "encoding" for k in n.keywords):
            continue
        f = n.func
        if isinstance(f, ast.Attribute) and f.attr == "read_text" and not n.args:
            bad.append(n.lineno)
        elif isinstance(f, ast.Attribute) and f.attr == "write_text" and len(n.args) == 1:
            bad.append(n.lineno)
        elif isinstance(f, ast.Name) and f.id == "open":
            mode = n.args[1].value if len(n.args) > 1 and isinstance(n.args[1], ast.Constant) else None
            mode = next((k.value.value for k in n.keywords if k.arg == "mode" and isinstance(k.value, ast.Constant)),
                        mode)
            if len(n.args) > 1 and not isinstance(n.args[1], ast.Constant):
                continue
            if mode is None or "b" not in mode:
                bad.append(n.lineno)
    return bad


class Encoding(unittest.TestCase):
    def test_every_text_file_call_names_utf8(self):
        found = {}
        for f in sorted((ROOT / "handpaint").rglob("*.py")):
            b = text_io_without_encoding(f)
            if b:
                found[str(f.relative_to(ROOT))] = b
        self.assertEqual(found, {}, "read_text/write_text/open without encoding='utf-8'")

    def test_material_apply_on_an_ascii_code_page(self):
        # the library files hold Vietnamese text; on a non-UTF-8 code page they used to fail to decode
        tmp = Path(tempfile.mkdtemp(prefix="hp_enc_"))
        try:
            P = copy_example("sample_block", tmp)
            env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTHON", "LC_", "LANG"))}
            env.update(LC_ALL="C", PYTHONCOERCECLOCALE="0", PYTHONPATH=str(ROOT))
            r = subprocess.run([PY, "-X", "utf8=0", "-m", "handpaint.cli", "material", "apply", "wood", str(P)],
                               capture_output=True, env=env, cwd=tempfile.gettempdir(), timeout=600)
            out = r.stdout.decode("utf-8", "replace")
            self.assertEqual(r.returncode, 0, out[-600:] + r.stderr.decode("utf-8", "replace")[-600:])
            self.assertIn('"ok": true', out)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


SCRIPT = """
import sys
sys.path.insert(0, {root!r})
from handpaint import blender_ops as bo
bo.reset_scene()
print("DONE", flush=True)
{tail}
"""


class InProcessExit(unittest.TestCase):
    def run_script(self, tail):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "job.py"
            f.write_text(SCRIPT.format(root=str(ROOT), tail=tail), encoding="utf-8")
            r = subprocess.run([PY, "-I", str(f)], capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=300)
        return r

    def test_normal_end_is_zero(self):
        r = self.run_script("")
        self.assertIn("DONE", r.stdout)
        self.assertEqual(r.returncode, 0, r.stderr[-500:])
        self.assertNotIn("Not freed memory blocks", r.stdout + r.stderr)

    def test_own_codes_kept(self):
        self.assertEqual(self.run_script("sys.exit(3)").returncode, 3)
        self.assertEqual(self.run_script("raise RuntimeError('boom')").returncode, 1)
        self.assertEqual(self.run_script("import handpaint; handpaint.shutdown(7)").returncode, 7)


if __name__ == "__main__":
    unittest.main()

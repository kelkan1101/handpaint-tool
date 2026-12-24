"""MCP server: tool list, edits through MCP, and that agents cannot lock."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from _common import PY, ROOT, copy_example, stack_json


class Mcp:
    def __init__(self):
        env = dict(os.environ, PYTHONUTF8="1", PYTHONPATH=str(ROOT))
        self.p = subprocess.Popen([PY, "-m", "handpaint.cli", "mcp"], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                                  encoding="utf-8", cwd=tempfile.gettempdir(), env=env)
        self.n = 0
        self.rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                "clientInfo": {"name": "hp-test", "version": "0"}})
        self.p.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n")
        self.p.stdin.flush()

    def rpc(self, method, params=None):
        self.n += 1
        self.p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": self.n, "method": method,
                                       "params": params or {}}) + "\n")
        self.p.stdin.flush()
        msg = json.loads(self.p.stdout.readline())
        if "error" in msg:
            raise AssertionError(msg["error"])
        return msg["result"]

    def tool(self, name, **args):
        r = self.rpc("tools/call", {"name": name, "arguments": args})
        text = next(c["text"] for c in r["content"] if c["type"] == "text")
        if r.get("isError"):
            raise AssertionError(f"{name}: {text[:600]}")
        return json.loads(text) if text.startswith("{") else {"text": text}

    def close(self):
        self.p.stdin.close()
        self.p.wait(timeout=20)


class McpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="hp_mcp_"))
        cls.P = copy_example("sample_block", cls.tmp)
        cls.m = Mcp()

    @classmethod
    def tearDownClass(cls):
        cls.m.close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_tools_listed_and_no_lock_tool(self):
        names = {t["name"] for t in self.m.rpc("tools/list")["tools"]}
        for need in ("project_open", "layer_update", "evaluate", "look_apply", "region_update",
                     "export_web", "export_unity", "history_undo", "request_lock",
                     "brush_list", "basecolor_import", "light_bake", "pbr_import", "pbr_maps",
                     "unity_link", "unity_targets", "palette_tint", "camera_solve", "crack_add"):
            self.assertIn(need, names)
        self.assertFalse({"lock", "unlock", "material_lock", "project_lock"} & names,
                         "agents must not have a lock tool")

    def test_edit_and_undo_through_mcp(self):
        self.m.tool("project_open", path=str(self.P))
        before = stack_json(self.P)
        layer = before["layers"][0]["id"]
        self.m.tool("layer_update", layer_id=layer, opacity=0.3)
        self.assertNotEqual(before, stack_json(self.P))
        self.m.tool("history_undo")
        self.assertEqual(before, stack_json(self.P))

    def test_cracks_through_mcp(self):
        self.m.tool("project_open", path=str(self.P))
        before = stack_json(self.P)
        self.m.tool("crack_brush_list")
        self.m.tool("crack_add", lines=[{"points": [[-0.3, -0.5, 0.9], [0.2, -0.5, 0.7]], "brush": "khia_mep"}], level="nhat")
        l = [x for x in stack_json(self.P)["layers"] if x["type"] == "crack_lines"][0]
        self.assertEqual((l["opacity"], l["params"]["lines"][0]["id"]), (0.7, "c1"))
        self.m.tool("crack_level", level="vua")
        self.m.tool("crack_list")
        self.m.tool("camera_list")
        self.m.tool("crack_remove", ids=["c1"])
        self.m.tool("history_undo", steps=3)
        self.assertEqual(before, stack_json(self.P))

    def test_request_lock_leaves_draft(self):
        self.m.tool("project_open", path=str(self.P))
        self.m.tool("request_lock", note="test")
        state = json.loads((self.P / "project.json").read_text("utf-8"))["state"]
        self.assertNotEqual(state, "locked")


if __name__ == "__main__":
    unittest.main()

class McpArgumentChecks(unittest.TestCase):
    """Missing or wrong arguments get a readable tool error, never a JSON-RPC -32603 KeyError."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="hp_mcp_args_"))
        cls.P = copy_example("sample_block", cls.tmp)
        cls.m = Mcp()
        cls.m.tool("project_open", path=str(cls.P))

    @classmethod
    def tearDownClass(cls):
        cls.m.close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def err(self, name, **args):
        r = self.m.rpc("tools/call", {"name": name, "arguments": args})
        self.assertTrue(r.get("isError"), r)
        return r["content"][0]["text"]

    def test_missing_wrong_and_unknown(self):
        self.assertIn("'layer_id' is required", self.err("layer_update"))
        self.assertIn("must be one of", self.err("palette_set", material="M", role="nope", color="#000000"))
        self.assertIn("should be integer", self.err("lineart_list", limit="5"))
        self.assertIn("unknown argument 'projct'", self.err("project_status", projct="x"))
        self.assertIn("unknown_tool", self.err("no_such_tool"))

    def test_lineart_list_is_paged_and_compact(self):
        r = self.m.rpc("tools/call", {"name": "lineart_list", "arguments": {"limit": 5}})
        text = r["content"][0]["text"]
        self.assertNotIn("\n", text, "tool results are compact JSON")
        d = json.loads(text)
        if d.get("ok"):
            self.assertLessEqual(len(d["strokes"]), 5)
            if d["count"] > 5:
                self.assertEqual(d["next_offset"], 5)


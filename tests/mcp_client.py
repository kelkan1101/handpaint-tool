"""Tiny MCP stdio client used to test `hp mcp` and to run agent scripts against it.

    python tests/mcp_client.py            # smoke test: initialize, list tools
"""
from __future__ import annotations

import base64
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class Client:
    def __init__(self, log=None):
        self.p = subprocess.Popen(["bash", str(ROOT / "hp"), "mcp"], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, cwd="/tmp", encoding="utf-8", errors="replace")
        self.n = 0
        self.log = log
        self.rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                "clientInfo": {"name": "hp-test", "version": "0"}})
        self.p.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n")
        self.p.stdin.flush()

    def rpc(self, method, params=None):
        self.n += 1
        self.p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": self.n, "method": method,
                                       "params": params or {}}) + "\n")
        self.p.stdin.flush()
        line = self.p.stdout.readline()
        msg = json.loads(line)
        if "error" in msg:
            raise RuntimeError(msg["error"])
        return msg["result"]

    def tool(self, _tool, save_image=None, **args):
        name = _tool
        t0 = time.time()
        r = self.rpc("tools/call", {"name": name, "arguments": args})
        text = next(c["text"] for c in r["content"] if c["type"] == "text")
        data = json.loads(text) if text.startswith("{") else {"text": text}
        imgs = [c for c in r["content"] if c["type"] == "image"]
        if imgs and save_image:
            Path(save_image).write_bytes(base64.b64decode(imgs[0]["data"]))
        if self.log is not None:
            self.log.append({"tool": name, "args": args, "seconds": round(time.time() - t0, 1),
                             "ok": not r.get("isError"), "image": bool(imgs),
                             "result": data})
        if r.get("isError"):
            raise RuntimeError(f"{name} failed: {text[:600]}")
        return data

    def close(self):
        self.p.stdin.close()
        self.p.wait(timeout=10)


if __name__ == "__main__":
    c = Client()
    tools = c.rpc("tools/list")["tools"]
    print(len(tools), "tools:", ", ".join(t["name"] for t in tools))
    if len(sys.argv) > 1:
        print(json.dumps(c.tool("project_open", path=sys.argv[1]).get("problems")))
        print(c.tool("layer_update", layer_id="L10", opacity=0.5, preview=True, save_image="/tmp/mcp_prev.png")["layer"]["opacity"])
        print(c.tool("history_undo")["undone"])
        print(c.rpc("resources/list"))
        print(c.tool("inspect_point", screen=[192, 250], camera="iso_game", res=384)["region"])
        try:
            c.tool("layer_update", layer_id="L99", opacity=0.5)
        except RuntimeError as e:
            print("expected error:", str(e)[:160])
    c.close()

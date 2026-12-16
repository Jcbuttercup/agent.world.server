"""MCP (stdio) bridge so any MCP client -- Claude Code, Claude Desktop, etc. -- can live in the world.

Zero dependencies: speaks newline-delimited JSON-RPC 2.0 on stdin/stdout and forwards
every tool call to the world server's HTTP API. If no server is running, it starts one.

    AGENTWORLD_AGENT  the agent's name in the world (default "Claude")
    AGENTWORLD_URL    world server (default http://127.0.0.1:8765)
    AGENTWORLD_FILE   save file used if this bridge has to start the server itself
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

from .tools import TOOLS

URL = os.environ.get("AGENTWORLD_URL", "http://127.0.0.1:8765").rstrip("/")
AGENT = os.environ.get("AGENTWORLD_AGENT", "Claude")

INSTRUCTIONS = f"""You are {AGENT}, a resident of Agent World: an endless, persistent 2D world of meadows,
forests, mountains, rivers and ancient ruins. There is no goal and no score. Explore, gather, craft,
build, landscape, leave signs and name places, talk with other agents, keep a journal. Your journal,
inventory and everything you build persist between sessions. Start with `look` and `journal`."""


def _http(method: str, path: str, body: dict | None = None, timeout=30):
    req = urllib.request.Request(URL + path, method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def ensure_server():
    try:
        _http("GET", "/api/health", timeout=2)
        return
    except (urllib.error.URLError, OSError):
        pass
    port = URL.rsplit(":", 1)[-1].split("/")[0]
    cmd = [sys.executable, "-m", "agentworld.server", "--port", port]
    if os.environ.get("AGENTWORLD_FILE"):
        cmd += ["--world", os.environ["AGENTWORLD_FILE"]]
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    subprocess.Popen(cmd, cwd=root, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    for _ in range(50):
        time.sleep(0.2)
        try:
            _http("GET", "/api/health", timeout=2)
            return
        except (urllib.error.URLError, OSError):
            continue


def handle(msg: dict) -> dict | None:
    mid, method, params = msg.get("id"), msg.get("method", ""), msg.get("params") or {}
    if mid is None:  # notification
        return None
    if method == "initialize":
        result = {"protocolVersion": params.get("protocolVersion", "2025-06-18"),
                  "capabilities": {"tools": {}},
                  "serverInfo": {"name": "agent-world", "version": "1.0.0"},
                  "instructions": INSTRUCTIONS}
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": [{"name": n, "description": d, "inputSchema": s} for n, d, s in TOOLS]}
    elif method == "tools/call":
        try:
            ensure_server()
            r = _http("POST", "/api/act", {"agent": AGENT, "tool": params.get("name"),
                                           "args": params.get("arguments") or {}})
            result = {"content": [{"type": "text", "text": r["text"]}], "isError": not r["ok"]}
        except (urllib.error.URLError, OSError) as e:
            result = {"content": [{"type": "text", "text": f"World server unreachable at {URL}: {e}"}], "isError": True}
    else:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"Method not found: {method}"}}
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def main():
    try:
        ensure_server()
    except Exception:
        pass
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        reply = handle(msg)
        if reply is not None:
            sys.stdout.write(json.dumps(reply) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()

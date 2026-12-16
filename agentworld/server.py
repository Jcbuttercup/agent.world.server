"""HTTP server: hosts the world, a JSON API for agents, and the live web viewer."""
from __future__ import annotations

import argparse
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from .tools import TOOLS, dispatch
from .world import World

VIEWER = os.path.join(os.path.dirname(__file__), "viewer.html")


def make_handler(world: World):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):  # keep the console quiet
            pass

        def _send(self, code: int, body, ctype="application/json"):
            data = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            u = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            if u.path in ("/", "/index.html"):
                with open(VIEWER, "rb") as f:
                    return self._send(200, f.read(), "text/html; charset=utf-8")
            if u.path == "/api/view":
                return self._send(200, world.view(int(q.get("x0", -40)), int(q.get("y0", -25)),
                                                  int(q.get("w", 80)), int(q.get("h", 50))))
            if u.path == "/api/tools":
                return self._send(200, [{"name": n, "description": d, "input_schema": s} for n, d, s in TOOLS])
            if u.path == "/api/health":
                return self._send(200, {"ok": True, "seed": world.seed, "tick": world.tick})
            self._send(404, {"error": "not found"})

        def do_POST(self):
            u = urlparse(self.path)
            if u.path != "/api/act":
                return self._send(404, {"error": "not found"})
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                agent = str(body["agent"]).strip()[:32]
                if not agent:
                    raise ValueError("empty agent name")
            except (ValueError, KeyError) as e:
                return self._send(400, {"ok": False, "text": f"Bad request: {e}"})
            ok, text = dispatch(world, agent, body.get("tool", ""), body.get("args") or {})
            self._send(200, {"ok": ok, "text": text})

    return Handler


def main(argv=None):
    p = argparse.ArgumentParser(description="Run the Agent World server + live viewer.")
    p.add_argument("--world", default=os.environ.get("AGENTWORLD_FILE", "world.json"), help="save file")
    p.add_argument("--seed", type=int, help="seed for a brand-new world")
    p.add_argument("--creative", action="store_true", help="infinite materials (pure building mode)")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=int(os.environ.get("AGENTWORLD_PORT", 8765)))
    args = p.parse_args(argv)

    world = World(args.world, seed=args.seed, creative=args.creative)
    if args.creative:
        world.creative = True
    world.save()

    # The world keeps turning even when nobody acts: a slow ambient clock.
    def ambient():
        while True:
            time.sleep(5)
            with world.lock:
                world.tick += 1
    threading.Thread(target=ambient, daemon=True).start()

    srv = ThreadingHTTPServer((args.host, args.port), make_handler(world))
    print(f"Agent World (seed {world.seed}{', creative' if world.creative else ''}) saved to {os.path.abspath(args.world)}")
    print(f"Watch it live at http://{args.host}:{args.port}/")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        world.save()
        print("\nWorld saved. Goodbye.")


if __name__ == "__main__":
    main()

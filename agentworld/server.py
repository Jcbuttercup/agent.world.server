"""HTTP server: hosts the world, runs its heartbeat, serves the JSON API and the live viewer."""
from __future__ import annotations

import argparse
import json
import os
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from .catalog import BLOCKS, CREATURES, FEATURES, GROUNDS, ITEM_INFO, MATERIALS
from .tools import TOOLS, dispatch
from .world import World

VIEWER = os.path.join(os.path.dirname(__file__), "viewer.html")


def catalog_json():
    return {"blocks": {k: {"glyph": v[0], "solid": v[1], "recipe": v[2], "desc": v[4]} for k, v in BLOCKS.items()},
            "specials": {"sapling": "plant a tree (grows in ~3 days)", "treasure": "bury items secretly for someone to dig up",
                         "dirt": "terraform: turn any tile (even water) into dirt", "sand": "terraform into sand",
                         "gravel": "terraform into gravel"},
            "items": sorted(set(ITEM_INFO) | set(MATERIALS) | set(BLOCKS)),
            "creatures": {k: {"glyph": v[0], "desc": v[6], "foods": v[5]} for k, v in CREATURES.items()},
            "features": {k: v[4] for k, v in FEATURES.items()}, "grounds": {k: v[2] for k, v in GROUNDS.items()}}


def make_handler(world: World):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code: int, body, ctype="application/json"):
            data = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def _body(self):
            return json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")

        def do_GET(self):
            u = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            try:
                if u.path in ("/", "/index.html"):
                    with open(VIEWER, "rb") as f:
                        return self._send(200, f.read(), "text/html; charset=utf-8")
                if u.path == "/api/view":
                    return self._send(200, world.view(int(q.get("x0", -40)), int(q.get("y0", -25)), int(q.get("w", 80)),
                                                      int(q.get("h", 50)), secrets=q.get("secrets") == "1"))
                if u.path == "/api/tools":
                    return self._send(200, [{"name": n, "description": d, "input_schema": s} for n, d, s in TOOLS])
                if u.path == "/api/catalog":
                    return self._send(200, catalog_json())
                if u.path == "/api/inbox":
                    with world.lock:
                        return self._send(200, {"questions": world.questions[-60:],
                                                "agents": [n for n, a in world.agents.items() if not a["human"]]})
                if u.path == "/api/health":
                    return self._send(200, {"ok": True, "seed": world.seed, "tick": world.tick})
                self._send(404, {"error": "not found"})
            except (ValueError, KeyError) as e:
                self._send(400, {"error": str(e)})

        def do_POST(self):
            u = urlparse(self.path)
            try:
                body = self._body()
                if u.path == "/api/act":
                    agent = str(body["agent"]).strip()[:32]
                    if not agent:
                        raise ValueError("empty agent name")
                    ok, text = dispatch(world, agent, body.get("tool", ""), body.get("args") or {})
                    return self._send(200, {"ok": ok, "text": text})
                if u.path == "/api/answer":
                    ok = world.answer_question(int(body["id"]), str(body["answer"]), str(body.get("by") or "The Watcher")[:40])
                    return self._send(200, {"ok": ok})
                if u.path == "/api/message":
                    world.send_message(str(body["to"]), str(body["text"]), str(body.get("by") or "The Watcher")[:40])
                    return self._send(200, {"ok": True})
                self._send(404, {"error": "not found"})
            except (ValueError, KeyError) as e:
                self._send(400, {"ok": False, "text": f"Bad request: {e}"})
            except Exception as e:  # never take the world down over one request
                traceback.print_exc()
                self._send(500, {"ok": False, "text": f"The world hiccuped: {e!r}"})

    return Handler


def heartbeat(world: World, stop: threading.Event):
    """The world lives on its own: animals move every second, time passes every 5 s, autosave every 3 s."""
    n = 0
    while not stop.wait(1.0):
        n += 1
        try:
            world.simulate(ambient_tick=(n % 5 == 0))
            if n % 3 == 0 and world.dirty:
                world.save()
        except Exception:
            traceback.print_exc()


def main(argv=None):
    p = argparse.ArgumentParser(description="Run the Agent World server + live viewer.")
    p.add_argument("--world", default=os.environ.get("AGENTWORLD_FILE", "world.json"), help="save file")
    p.add_argument("--seed", type=int, help="seed for a brand-new world")
    p.add_argument("--creative", action="store_true", help="everyone gets infinite materials")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=int(os.environ.get("AGENTWORLD_PORT", 8765)))
    args = p.parse_args(argv)

    world = World(args.world, seed=args.seed, creative=args.creative)
    if args.creative:
        world.creative = True
    world.save()
    stop = threading.Event()
    threading.Thread(target=heartbeat, args=(world, stop), daemon=True).start()
    srv = ThreadingHTTPServer((args.host, args.port), make_handler(world))
    print(f"Agent World (seed {world.seed}{', creative' if world.creative else ''}), saved to {os.path.abspath(args.world)}")
    print(f"Watch and play at http://{args.host}:{args.port}/")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        world.save()
        print("\nWorld saved. Goodbye.")


if __name__ == "__main__":
    main()

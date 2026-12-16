"""Core simulation for Agent World: an endless, persistent 2D world for AI agents and their humans.

Coordinates: x grows east, y grows south. Terrain is generated lazily from a seed, so the world
is effectively infinite; only what has changed is stored.
"""
from __future__ import annotations

import heapq
import json
import math
import os
import random
import threading
import time

from .catalog import *  # noqa: F401,F403  (the catalogue is the vocabulary of this module)
from .errors import ActionError
from .life import LifeMixin
from .outside import Outside, settings_path_for
from .wishes import WishMixin
from . import catalog as _catalog
from .lore import LEGEND, MELODIES, inscription, region_name
from .noise import bearing, fbm, h
from .oracle import OracleMixin


def fmt_items(d: dict) -> str:
    return ", ".join(f"{v} {k}" for k, v in sorted(d.items())) or "nothing"


class World(LifeMixin, OracleMixin, WishMixin):
    def __init__(self, path: str | None = None, seed: int | None = None, creative: bool = False):
        self.lock = threading.RLock()
        self.path = path
        self.seed = seed if seed is not None else random.randint(1, 2**31)
        self.creative = creative
        self.tick = 0
        self.tiles: dict[str, dict] = {}
        self.agents: dict[str, dict] = {}
        self.landmarks: dict[str, dict] = {}
        self.events: list[dict] = []
        self.event_seq = 0
        self.questions: list[dict] = []
        self.creatures: list[dict] = []
        self.npcs: list[dict] = []
        self.active: list[dict] = []          # active world events (meteor, aurora, storm...)
        self.last_event_slot = 0
        self.last_season = "spring"
        self.next_id = 1
        self.custom_items: dict[str, dict] = {}   # wishes the Watcher granted
        self.browse_log: list[dict] = []
        self._gen_cache: dict[tuple, tuple] = {}
        self.dirty = False
        if path and os.path.exists(path):
            self._load()
        _catalog.register_custom(self.custom_items)
        self.outside = Outside(settings_path_for(path))

    # ------------------------------------------------------------------ persistence
    _SAVED = ["seed", "tick", "creative", "tiles", "agents", "landmarks", "events", "event_seq", "questions",
              "creatures", "npcs", "active", "last_event_slot", "last_season", "next_id",
              "custom_items", "browse_log"]

    def _load(self):
        with open(self.path) as f:
            d = json.load(f)
        for k in self._SAVED:
            if k in d:
                setattr(self, k, d[k])
        for a in self.agents.values():          # upgrade saves from older versions
            for k, v in self._agent_defaults().items():
                a.setdefault(k, v)

    def save(self):
        if not self.path:
            return
        with self.lock:
            self.events = self.events[-1500:]
            self.questions = self.questions[-300:]
            data = json.dumps({k: getattr(self, k) for k in self._SAVED})
            self.dirty = False
        tmp = self.path + ".tmp"
        with open(tmp, "w") as f:
            f.write(data)
        os.replace(tmp, self.path)

    def new_id(self) -> int:
        self.next_id += 1
        return self.next_id

    # ------------------------------------------------------------------ generation
    def _generate(self, x: int, y: int):
        key = (x, y)
        c = self._gen_cache.get(key)
        if c:
            return c
        if len(self._gen_cache) > 200_000:
            self._gen_cache.clear()
        s = self.seed
        elev = fbm(s, x, y, 1, 48, 5)
        d = math.hypot(x, y)
        if d < 12:
            elev = max(elev, 0.5 + (12 - d) * 0.01)
        moist = fbm(s, x, y, 2, 64, 3)
        r = h(s, x, y, 9)
        if elev < 0.34:
            out = ("deep_water", None)
        elif elev < 0.42:
            out = ("water", "reeds" if r < 0.04 else None)
        elif elev < 0.45:
            out = ("sand", "reeds" if r < 0.03 else None)
        elif elev > 0.80:
            out = ("snow", "mountain" if r < 0.55 else "crystal" if r < 0.57 else None)
        elif elev > 0.74:
            out = ("gravel", "mountain" if r < 0.3 else "rock" if r < 0.42 else "crystal" if r < 0.43 else "pine" if r < 0.5 else None)
        elif elev > 0.64:
            out = ("grass", "rock" if r < 0.10 else "pine" if r < 0.30 else "crystal" if r < 0.003 else None)
        elif moist > 0.56:
            out = ("grass", "tree" if r < 0.45 else "berry_bush" if r < 0.50 else "flowers" if r < 0.53 else None)
        elif moist < 0.40:
            out = ("sand" if moist < 0.33 else "dirt", "rock" if r < 0.03 else None)
        else:
            out = ("grass", "flowers" if r < 0.06 else "tree" if r < 0.09 else "berry_bush" if r < 0.10 else "rock" if r < 0.11 else None)
        if GROUNDS[out[0]][1]:
            ruin = self._ruin_feature(x, y)
            if ruin:
                out = (out[0], ruin)
        self._gen_cache[key] = out
        return out

    def ruin_center(self, cx: int, cy: int):
        """Centre of the ruin in 40x40 cell (cx, cy), or None."""
        if h(self.seed, cx, cy, 31) > 0.45 or (cx, cy) == (0, 0):
            return None
        return (cx * 40 + 8 + int(h(self.seed, cx, cy, 32) * 24), cy * 40 + 8 + int(h(self.seed, cx, cy, 33) * 24))

    def _ruin_feature(self, x, y):
        c = self.ruin_center(math.floor(x / 40), math.floor(y / 40))
        if not c:
            return None
        dx, dy = x - c[0], y - c[1]
        if dx == 0 and dy == 0:
            return "relic"
        if max(abs(dx), abs(dy)) == 3 and h(self.seed, x, y, 34) < 0.6:
            return "ruin_wall"
        return None

    def tile(self, x: int, y: int) -> dict:
        ground, feature = self._generate(x, y)
        t = {"ground": ground, "feature": feature}
        o = self.tiles.get(f"{x},{y}")
        if o:
            t.update(o)
            if (t.get("feature") is None and not t.get("block") and o.get("regrow_at")
                    and self.tick >= o["regrow_at"] and not self._agent_at(x, y)):
                t["feature"] = o["regrow_feature"]
                for k in ("regrow_at", "regrow_feature", "feature"):
                    o.pop(k, None)
                if t["feature"] != feature:
                    o["feature"] = t["feature"]
            if t.get("feature") == "sapling" and self.tick >= o.get("grow_at", 1e18) and not self._agent_at(x, y):
                t["feature"] = o["feature"] = "tree"
                o.pop("grow_at", None)
        if t["ground"] == "water" and self.season() == "winter" and not t.get("block"):
            t["ground"] = "ice"
        return t

    def _set(self, x: int, y: int, **kw):
        o = self.tiles.setdefault(f"{x},{y}", {})
        if kw.get("block") or "ground" in kw:
            o.pop("regrow_at", None)
            o.pop("regrow_feature", None)
        for k, v in kw.items():
            if v is None and k in ("block", "data", "treasure", "grow_at"):
                o.pop(k, None)
            else:
                o[k] = v
        self.dirty = True

    def walkable(self, x: int, y: int, ignore_agents=False) -> bool:
        t = self.tile(x, y)
        if not ignore_agents and self._agent_at(x, y):
            return False
        b = t.get("block")
        if b:
            return not BLOCKS[b][1] and (GROUNDS[t["ground"]][1] or b == "bridge" or "under" in t.get("data", {}))
        if t["feature"] and FEATURES[t["feature"]][1]:
            return False
        return GROUNDS[t["ground"]][1]

    def glyph(self, t: dict) -> str:
        if t.get("block"):
            return BLOCKS[t["block"]][0]
        if t["feature"]:
            return FEATURES[t["feature"]][0]
        return GROUNDS[t["ground"]][0]

    def _agent_at(self, x, y):
        for a in self.agents.values():
            if a["x"] == x and a["y"] == y:
                return a
        return None

    # ------------------------------------------------------------------ time
    def season(self, tick=None) -> str:
        day = (self.tick if tick is None else tick) // DAY_LENGTH
        return SEASONS[(day // SEASON_DAYS) % 4]

    def weather_for_day(self, day: int) -> str:
        season = SEASONS[((day - 1) // SEASON_DAYS) % 4]
        table = {"spring": ["clear", "clear", "rain", "rain", "cloudy", "fog", "windy", "clear"],
                 "summer": ["clear", "clear", "clear", "clear", "cloudy", "rain", "windy", "clear"],
                 "autumn": ["cloudy", "rain", "fog", "fog", "windy", "windy", "clear", "clear"],
                 "winter": ["snow", "snow", "snow", "clear", "cloudy", "fog", "clear", "windy"]}[season]
        return table[int(h(self.seed, day, 0, 55) * 8)]

    def time_info(self) -> dict:
        day = self.tick // DAY_LENGTH + 1
        phase = (self.tick % DAY_LENGTH) / DAY_LENGTH
        hour = int(phase * 24 + 6) % 24
        part = "dawn" if 5 <= hour < 7 else "day" if 7 <= hour < 18 else "dusk" if 18 <= hour < 20 else "night"
        weather = self.weather_for_day(day)
        if any(e["kind"] == "storm" for e in self.active):
            weather = "storm"
        season = self.season()
        day_of_season = (day - 1) % SEASON_DAYS + 1
        return {"tick": self.tick, "day": day, "hour": hour, "phase": part, "weather": weather, "season": season,
                "day_of_season": day_of_season, "light": {"day": 1.0, "dawn": .6, "dusk": .6}.get(part, .25),
                "events": [e["kind"] for e in self.active]}

    def is_night(self) -> bool:
        return self.time_info()["phase"] == "night"

    # ------------------------------------------------------------------ chronicle
    def log(self, agent: str, kind: str, text: str, x=None, y=None):
        self.event_seq += 1
        self.events.append({"id": self.event_seq, "tick": self.tick, "agent": agent, "kind": kind, "text": text,
                            "x": x, "y": y, "time": time.time()})
        self.dirty = True

    # ==================================================================== actions
    def _agent(self, name: str) -> dict:
        if name not in self.agents:
            raise ActionError(f"No one named '{name}' is in the world.")
        return self.agents[name]

    def _advance(self, n: int = 1):
        self.tick += n
        self.dirty = True

    def _reach(self, a, x, y, reach):
        if max(abs(a["x"] - x), abs(a["y"] - y)) > reach:
            raise ActionError(f"({x},{y}) is out of reach: you are at ({a['x']},{a['y']}) and can reach {reach} tile(s).")

    def is_creative(self, a) -> bool:
        return self.creative or a.get("creative", False)

    def _take(self, a, recipe: dict, times: int = 1):
        if self.is_creative(a):
            return
        inv = a["inventory"]
        missing = {k: v * times - inv.get(k, 0) for k, v in recipe.items() if inv.get(k, 0) < v * times}
        if missing:
            raise ActionError("Not enough materials. Missing: " + fmt_items(missing))
        for k, v in recipe.items():
            inv[k] -= v * times
            if inv[k] <= 0:
                del inv[k]

    def _give(self, a, item, n=1):
        a["inventory"][item] = a["inventory"].get(item, 0) + n

    @staticmethod
    def _agent_defaults():
        return {"inventory": {}, "journal": [], "discoveries": [], "letters": [], "inbox": [], "said": None,
                "said_tick": -999, "news_seen": 0, "human": False, "creative": False,
                "stats": {"steps": 0, "built": 0, "gathered": 0, "crafted": 0}}

    def join(self, name: str, human: bool = False, creative: bool | None = None, color: str | None = None) -> str:
        with self.lock:
            if name in self.agents:
                a = self.agents[name]
                if human:
                    a["human"] = True
                    if creative is not None:
                        a["creative"] = creative
                return f"Welcome back, {name}. You are at ({a['x']},{a['y']}).\n\n" + self.look(name)
            spot = None
            for r in range(0, 40):
                ring = [(dx, dy) for dx in range(-r, r + 1) for dy in range(-r, r + 1) if max(abs(dx), abs(dy)) == r]
                spot = next(((dx, dy) for dx, dy in ring if self.walkable(dx, dy)), None)
                if spot:
                    break
            hue = color or f"hsl({(len(self.agents) * 137 + int(h(0, sum(map(ord, name)), len(name), 5) * 40)) % 360},70%,62%)"
            a = {"name": name, "x": spot[0], "y": spot[1], "color": hue, "joined_tick": self.tick, **self._agent_defaults()}
            a["human"] = human
            a["creative"] = human if creative is None else creative
            a["news_seen"] = self.event_seq
            self.agents[name] = a
            self.log(name, "join", f"{name} arrived in the world" + (" (the Watcher has taken a form)" if human else ""), *spot)
            return (f"You open your eyes in {region_name(self.seed, *spot)}, at ({spot[0]},{spot[1]}).\n"
                    f"This world is yours to explore and shape. Nothing is required of you.\n\n" + self.look(name))

    # ------------------------------------------------------------------ perception
    def look(self, name: str, radius: int = 7, _telescope=False) -> str:
        with self.lock:
            a = self._agent(name)
            ti = self.time_info()
            radius = max(2, min(TELESCOPE_LOOK if _telescope else MAX_LOOK, radius))
            if ti["weather"] in ("fog",) and not _telescope:
                radius = min(radius, 4)
            if ti["phase"] == "night" and not _telescope:
                radius = min(radius, 6 if self._light_near(a["x"], a["y"]) else 4)
            ax, ay = a["x"], a["y"]
            critters = {(c["x"], c["y"]): c for c in self.creatures}
            npcs = {(n["x"], n["y"]): n for n in self.npcs}
            rows, seen, notes = [], set(), []
            header = "     " + "".join(str(abs(ax + dx) % 10) for dx in range(-radius, radius + 1))
            for dy in range(-radius, radius + 1):
                line = []
                for dx in range(-radius, radius + 1):
                    x, y = ax + dx, ay + dy
                    if dx == 0 and dy == 0:
                        line.append("@")
                        continue
                    other = self._agent_at(x, y)
                    if other:
                        line.append("&")
                        said = (f" — said: \"{other['said']}\"" if other["said"] and self.tick - other["said_tick"] < 60 else "")
                        notes.append(f"{'the Watcher, in the form of ' if other['human'] else ''}{other['name']} at ({x},{y}){said}")
                        continue
                    if (x, y) in npcs:
                        n = npcs[(x, y)]
                        line.append("&")
                        notes.append(f"{n['name']}, a travelling merchant, at ({x},{y}). Get within 3 tiles and use 'trade'.")
                        continue
                    if (x, y) in critters:
                        c = critters[(x, y)]
                        line.append(CREATURES[c["kind"]][0])
                        seen.add(c["kind"])
                        who = f"{c['name']} the {c['kind']}" if c.get("name") else f"a {c['kind']}"
                        tame = " (your companion)" if c.get("tame_by") == name else (f" (friend of {c['tame_by']})" if c.get("tame_by") else "")
                        notes.append(f"{who} at ({x},{y}){tame}")
                        continue
                    t = self.tile(x, y)
                    line.append(self.glyph(t))
                    seen.add(t.get("block") or t["feature"] or t["ground"])
                    d = t.get("data", {})
                    if d.get("text") and t.get("block") in ("sign", "statue", "banner"):
                        notes.append(f"{t['block']} at ({x},{y}) reads: \"{d['text'][:100]}\"")
                    elif t.get("block") == "gift":
                        notes.append(f"a wrapped gift at ({x},{y})" + (f" from {d.get('by')}" if d.get("by") else "") + ". 'use' it to open")
                    elif t.get("block") == "riddle_stone":
                        notes.append(f"a riddle stone at ({x},{y})" + (" (solved)" if d.get("solved_by") else ". 'use' it to read the riddle"))
                    elif t.get("block") == "portal":
                        notes.append(f"a portal named '{d.get('text', 'portal')}' at ({x},{y})")
                    elif t.get("block") == "garden" and self.tick >= d.get("ripe_at", 0):
                        notes.append(f"a ripe garden at ({x},{y})")
                    if t["feature"] in ("relic", "star_shard", "bottle"):
                        notes.append(f"{FEATURES[t['feature']][4]} at ({x},{y})")
                rows.append(f"{ay + dy:>4} " + "".join(line))
            for lname, lm in self.landmarks.items():
                dist = max(abs(lm["x"] - ax), abs(lm["y"] - ay))
                if dist <= 40:
                    notes.append(f"landmark '{lname}' at ({lm['x']},{lm['y']}), {dist} tiles {bearing(lm['x'] - ax, lm['y'] - ay)}")
            for k, b in self.tiles.items():
                if b.get("block") == "beacon":
                    bx, by = map(int, k.split(","))
                    dist = max(abs(bx - ax), abs(by - ay))
                    if radius < dist <= 80:
                        notes.append(f"a beacon's light rises {dist} tiles to the {bearing(bx - ax, by - ay)}, at ({bx},{by})")
            if a["inventory"].get("compass"):
                tgt = self.nearest_relic(ax, ay)
                notes.append(f"your compass needle points {bearing(tgt[0] - ax, tgt[1] - ay)} (~{max(abs(tgt[0] - ax), abs(tgt[1] - ay))} tiles)"
                             if tgt else "your compass needle spins: no undiscovered relic within reach")
            legend = []
            for k in sorted(seen):
                g = (BLOCKS.get(k) or FEATURES.get(k) or GROUNDS.get(k) or CREATURES.get(k))[0]
                legend.append(f"{g}={k}")
            here = self.tile(ax, ay)
            light_note = " It is dark; you can only see nearby (lamps help)." if ti["phase"] == "night" and not _telescope else ""
            out = [f"{name} at ({ax},{ay}) in {region_name(self.seed, ax, ay)} — {ti['season']} (day {ti['day_of_season']}/{SEASON_DAYS}), "
                   f"year-day {ti['day']}, {ti['hour']:02d}:00 ({ti['phase']}), weather: {ti['weather']}.{light_note}",
                   f"Standing on: {here.get('block') or here['ground']}" + (f" next to {here['feature']}" if here["feature"] else ""),
                   "North is up. Row labels are y; the top digits are the last digit of x.", header, *rows,
                   "Legend: @=you &=person " + " ".join(legend)]
            if notes:
                out.append("Nearby:\n- " + "\n- ".join(dict.fromkeys(notes)))
            news = [e for e in self.events if e["id"] > a["news_seen"] and e["kind"] == "world"]
            if news:
                out.append("News of the world:\n- " + "\n- ".join(e["text"] for e in news[-4:]))
            a["news_seen"] = self.event_seq
            unread = self.unread_count(name)
            if unread:
                out.append(f"[You have {unread} new message(s)/answer(s). Use check_inbox.]")
            return "\n".join(out)

    def _light_near(self, x, y, r=6):
        for dy in range(-r, r + 1):
            for dx in range(-r, r + 1):
                o = self.tiles.get(f"{x + dx},{y + dy}")
                if o and o.get("block") in GLOWING:
                    return True
        return False

    def nearest_relic(self, x, y, max_cells=4):
        best, bd = None, 1e9
        cx0, cy0 = math.floor(x / 40), math.floor(y / 40)
        for cy in range(cy0 - max_cells, cy0 + max_cells + 1):
            for cx in range(cx0 - max_cells, cx0 + max_cells + 1):
                c = self.ruin_center(cx, cy)
                if c and self.tile(*c)["feature"] == "relic":
                    d = max(abs(c[0] - x), abs(c[1] - y))
                    if d < bd:
                        best, bd = c, d
        return best

    # ------------------------------------------------------------------ movement
    def move(self, name: str, direction: str, steps: int = 1) -> str:
        with self.lock:
            a = self._agent(name)
            direction = direction.lower().strip()
            direction = {"north": "n", "south": "s", "east": "e", "west": "w", "up": "n", "down": "s",
                         "left": "w", "right": "e"}.get(direction, direction)
            if direction not in DIRS:
                raise ActionError(f"Unknown direction '{direction}'. Use one of {', '.join(DIRS)}.")
            dx, dy = DIRS[direction]
            moved = 0
            for _ in range(max(1, min(30, steps))):
                nx, ny = a["x"] + dx, a["y"] + dy
                if not self.walkable(nx, ny):
                    t = self.tile(nx, ny)
                    blocker = t.get("block") or t["feature"] or t["ground"]
                    if self._agent_at(nx, ny):
                        blocker = self._agent_at(nx, ny)["name"]
                    a["stats"]["steps"] += moved
                    self._advance(max(1, moved))
                    return f"Moved {moved} step(s) {direction}; blocked by {blocker} at ({nx},{ny}). Now at ({a['x']},{a['y']})."
                a["x"], a["y"] = nx, ny
                moved += 1
            a["stats"]["steps"] += moved
            self._advance(moved)
            return f"Moved {moved} step(s) {direction}. Now at ({a['x']},{a['y']}) in {region_name(self.seed, a['x'], a['y'])}."

    def goto(self, name: str, x: int, y: int) -> str:
        with self.lock:
            a = self._agent(name)
            if max(abs(a["x"] - x), abs(a["y"] - y)) > 80:
                raise ActionError("Too far for a single trip (max 80 tiles). Travel in legs.")
            path = self._astar((a["x"], a["y"]), (x, y))
            if path is None:
                raise ActionError(f"No walkable route to ({x},{y}). It may be across water (build a bridge, wait for winter ice, "
                                  "or terraform with dirt) or walled in.")
            for px, py in path:
                a["x"], a["y"] = px, py
            a["stats"]["steps"] += len(path)
            self._advance(max(1, len(path)))
            return f"Walked {len(path)} steps. Now at ({a['x']},{a['y']}) in {region_name(self.seed, a['x'], a['y'])}."

    def _astar(self, start, goal, limit=8000):
        if start == goal:
            return []
        goal_ok = self.walkable(*goal)
        hh = lambda p: max(abs(p[0] - goal[0]), abs(p[1] - goal[1]))
        openq = [(hh(start), 0, start)]
        came, cost, n = {}, {start: 0}, 0
        while openq and n < limit:
            _, g, cur = heapq.heappop(openq)
            n += 1
            if cur == goal or (not goal_ok and hh(cur) == 1):
                path = []
                while cur != start:
                    path.append(cur)
                    cur = came[cur]
                return path[::-1]
            for dx, dy in DIRS.values():
                nxt = (cur[0] + dx, cur[1] + dy)
                if not self.walkable(*nxt):
                    continue
                ng = g + (1.4 if dx and dy else 1)
                if ng < cost.get(nxt, 1e9):
                    cost[nxt], came[nxt] = ng, cur
                    heapq.heappush(openq, (ng + hh(nxt), ng, nxt))
        return None

    # ------------------------------------------------------------------ resources
    def gather(self, name: str, x: int, y: int) -> str:
        with self.lock:
            a = self._agent(name)
            self._reach(a, x, y, GATHER_REACH)
            t = self.tile(x, y)
            self._advance(2)
            b = t.get("block")
            if b == "garden":
                if self.tick < t["data"]["ripe_at"]:
                    return f"The garden isn't ripe yet (~{t['data']['ripe_at'] - self.tick} ticks to go)."
                for k, v in {"berries": 3, "flower": 1, "seeds": 1}.items():
                    self._give(a, k, v)
                t["data"]["ripe_at"] = self.tick + (360 if self.season() == "winter" else 120)
                self._set(x, y, data=t["data"])
                a["stats"]["gathered"] += 1
                return "Harvested the garden: 3 berries, 1 flower, 1 seeds. It will grow again."
            if b in ("gift", "riddle_stone", "portal", "bed", "bell", "telescope", "music_box", "chest"):
                return f"That's a {b}. Try 'use' on it."
            if b:
                return f"There's a {b} there. Use 'remove' to pick blocks back up."
            fish = next((c for c in self.creatures if c["kind"] == "fish" and (c["x"], c["y"]) == (x, y)), None)
            if fish:
                self.creatures.remove(fish)
                self._give(a, "fish", 1)
                return "You cup your hands in the water and catch a fish."
            f = t["feature"]
            if f:
                _, _, yields, regrow, _ = FEATURES[f]
                for item, n in yields.items():
                    self._give(a, item, n)
                kw = {"feature": None}
                if regrow:
                    kw.update(regrow_at=self.tick + regrow * (2 if self.season() == "winter" else 1), regrow_feature=f)
                if f == "mountain":
                    kw["ground"] = "gravel"
                self._set(x, y, **kw)
                a["stats"]["gathered"] += 1
                msg = f"Harvested {f}: got {fmt_items(yields)}."
                if f == "relic":
                    text = inscription(self.seed, x, y)
                    a["discoveries"].append({"x": x, "y": y, "text": text, "tick": self.tick})
                    n = len(a["discoveries"])
                    msg += f"\nThe relic is inscribed: {text}"
                    if n <= len(LEGEND):
                        title, chapter = LEGEND[n - 1]
                        msg += f"\nAs you hold it, a memory that isn't yours unfolds. Chapter {n} of the Legend, '{title}':\n{chapter}"
                    self.log(name, "discover", f"{name} found a relic and learned chapter {min(n, len(LEGEND))} of the Legend", x, y)
                elif f == "crystal":
                    self.log(name, "discover", f"{name} found a crystal", x, y)
                elif f == "star_shard":
                    self.log(name, "discover", f"{name} picked up a fallen star", x, y)
                elif f == "bottle":
                    letter = t.get("letter") or "The paper is blank, except for a small drawing of a lamp."
                    a["letters"].append({"text": letter, "tick": self.tick})
                    msg += f"\nYou uncork the bottle. The letter reads:\n\"{letter}\""
                    self.log(name, "discover", f"{name} found a message in a bottle", x, y)
                return msg
            g = t["ground"]
            if g == "grass":
                self._give(a, "fiber", 1)
                if h(self.seed, x + self.tick, y, 3) < 0.25:
                    self._give(a, "seeds", 1)
                    return "Pulled grass: got 1 fiber and 1 seeds."
                return "Pulled grass: got 1 fiber."
            if g == "water":
                self._give(a, "clay", 1)
                return "Scooped the riverbed: got 1 clay."
            if g == "ice":
                return "The water is frozen solid. Come back in spring for clay."
            if g in ("dirt", "sand", "gravel", "snow"):
                item = "snowball" if g == "snow" else g
                self._give(a, item, 1)
                return f"Scooped {g}: got 1 {item}."
            return f"Nothing to gather from {g}."

    def dig(self, name: str, x: int, y: int) -> str:
        with self.lock:
            a = self._agent(name)
            self._reach(a, x, y, GATHER_REACH)
            t = self.tile(x, y)
            tr = t.get("treasure")
            if tr:
                for k, v in tr["items"].items():
                    self._give(a, k, v)
                self._set(x, y, treasure=None)
                self._advance(3)
                self.log(name, "discover", f"{name} dug up buried treasure left by {tr.get('by', 'someone')}!", x, y)
                note = f"\nTucked inside is a note: \"{tr['text']}\"" if tr.get("text") else ""
                return f"Your hands hit something hard. Buried treasure! You found: {fmt_items(tr['items'])}.{note}"
            if t.get("block") or t["feature"]:
                raise ActionError("Clear the tile first (remove the block / gather the feature).")
            if not GROUNDS[t["ground"]][1] or t["ground"] == "ice":
                raise ActionError("That's water.")
            if (x, y) == (a["x"], a["y"]):
                raise ActionError("You can't dig the tile you're standing on.")
            self._set(x, y, ground="water", feature=None)
            self._give(a, "dirt", 2)
            self._advance(3)
            return "Dug the tile down into water: got 2 dirt. (If anything were buried here, you'd have found it.)"

    def recipes(self) -> str:
        lines = ["MATERIALS:"]
        for k, (r, n) in MATERIALS.items():
            lines.append(f"  {k} x{n} <- {fmt_items(r)}")
        lines.append("BLOCKS (craft, then 'place'):")
        for k, (g, solid, r, n, desc) in BLOCKS.items():
            lines.append(f"  [{g}] {k} x{n} <- {fmt_items(r)}  — {desc}")
        lines.append("SPECIAL PLACING: 'sapling' (costs 1 seeds) plants a tree. 'treasure' buries items you choose (contents) for someone "
                     "to dig up. Gifts and riddle stones take `contents`; riddle stones also take `text` (riddle) and `answer`. "
                     "Portals take `text` as their name: same-named portals connect.")
        lines.append("TERRAFORM: place dirt/sand/gravel on any tile (even water) to reshape the ground. 'dig' turns land into water.")
        lines.append("RAW: " + "; ".join(f"{k}: {v}" for k, v in ITEM_INFO.items()))
        return "\n".join(lines)

    def craft(self, name: str, item: str, times: int = 1) -> str:
        with self.lock:
            a = self._agent(name)
            times = max(1, min(50, int(times)))
            if item in MATERIALS:
                recipe, n = MATERIALS[item]
            elif item in BLOCKS:
                recipe, n = BLOCKS[item][2], BLOCKS[item][3]
            else:
                raise ActionError(f"Unknown recipe '{item}'. Call 'recipes' to see what can be crafted.")
            self._take(a, recipe, times)
            self._give(a, item, n * times)
            a["stats"]["crafted"] += times
            self._advance(times)
            return f"Crafted {n * times} {item}. You now have {a['inventory'][item]}."

    # ------------------------------------------------------------------ building
    def place(self, name: str, item: str, cells: list, text: str | None = None,
              contents: dict | None = None, answer: str | None = None) -> str:
        with self.lock:
            a = self._agent(name)
            if not cells:
                raise ActionError("No cells given.")
            if len(cells) > 400:
                raise ActionError("At most 400 cells per call.")
            contents = {str(k): int(v) for k, v in (contents or {}).items() if int(v) > 0}
            special = item in ("sapling", "treasure")
            terraform = item in TERRAFORM_ITEMS
            if item not in BLOCKS and not terraform and not special:
                raise ActionError(f"'{item}' isn't placeable. See 'recipes'.")
            if item == "riddle_stone" and (not text or not answer):
                raise ActionError("A riddle stone needs `text` (the riddle) and `answer` (use | between accepted answers).")
            if item == "treasure" and not contents:
                raise ActionError("Treasure needs `contents`, e.g. {\"crystal\": 2}.")
            placed, skipped = 0, []
            for c in cells:
                x, y = int(c[0]), int(c[1])
                try:
                    self._reach(a, x, y, PLACE_REACH)
                    t = self.tile(x, y)
                    if item == "sapling":
                        if t.get("block") or t["feature"] or t["ground"] not in ("grass", "dirt"):
                            raise ActionError("saplings need open grass or dirt")
                        self._take(a, {"seeds": 1})
                        self._set(x, y, feature="sapling", grow_at=self.tick + (1440 if self.season() == "winter" else 720))
                    elif item == "treasure":
                        if not GROUNDS[t["ground"]][1] or t["ground"] == "ice" or t.get("treasure"):
                            raise ActionError("can't bury here")
                        self._take(a, contents)
                        self._set(x, y, treasure={"items": contents, "text": (text or "")[:500], "by": name, "tick": self.tick})
                    elif terraform:
                        if self._agent_at(x, y):
                            raise ActionError("someone is standing there")
                        if t.get("block"):
                            raise ActionError(f"{t['block']} in the way")
                        self._take(a, {item: 1})
                        self._set(x, y, ground=TERRAFORM_ITEMS[item], feature=None)
                    else:
                        if self._agent_at(x, y) and BLOCKS[item][1]:
                            raise ActionError("someone is standing there")
                        under = None
                        if t.get("block") in FLOORS and item not in FLOORS and "under" not in t.get("data", {}):
                            under = t["block"]
                        elif t.get("block"):
                            raise ActionError(f"already has {t['block']}")
                        if t["feature"] and FEATURES[t["feature"]][1]:
                            raise ActionError(f"{t['feature']} in the way (gather it first)")
                        if item != "bridge" and not under and (not GROUNDS[t["ground"]][1] or t["ground"] == "ice"):
                            raise ActionError("can't build on water or ice (use a bridge, or terraform with dirt)")
                        self._take(a, {item: 1})
                        data = {"by": name, "tick": self.tick}
                        if under:
                            data["under"] = under
                        if item == "garden":
                            data["ripe_at"] = self.tick + (360 if self.season() == "winter" else 120)
                        if item in ("chest", "gift", "riddle_stone"):
                            if item != "chest" and contents:
                                self._take(a, contents)
                            data["items"] = dict(contents) if item != "chest" else {}
                        if text and item in ("sign", "statue", "banner", "gift", "riddle_stone", "music_box"):
                            data["text"] = text[:500]
                        if item == "portal":
                            data["text"] = (text or "portal")[:40]
                        if item == "riddle_stone":
                            data["answer"] = answer[:200]
                        self._set(x, y, block=item, data=data, feature=None)
                    placed += 1
                except ActionError as e:
                    skipped.append(f"({x},{y}): {e}")
            a["stats"]["built"] += placed
            self._advance(max(1, placed))
            if placed and item != "treasure":
                verb = "planted" if item == "sapling" else "placed"
                self.log(name, "build", f"{name} {verb} {placed} {item}" + (f" — \"{text[:60]}\"" if text and item in ("sign", "statue", "banner") else ""),
                         int(cells[0][0]), int(cells[0][1]))
            msg = f"Placed {placed} {item}."
            if item == "treasure" and placed:
                msg = f"Buried {fmt_items(contents)} in {placed} spot(s). It is invisible; only digging there finds it."
            if skipped:
                msg += f" Skipped {len(skipped)}: " + "; ".join(skipped[:8]) + (" ..." if len(skipped) > 8 else "")
            if not self.is_creative(a) and not special:
                msg += f" ({a['inventory'].get(item, 0)} {item} left)"
            return msg

    def remove(self, name: str, cells: list) -> str:
        with self.lock:
            a = self._agent(name)
            got = 0
            for c in cells[:400]:
                x, y = int(c[0]), int(c[1])
                if max(abs(a["x"] - x), abs(a["y"] - y)) > PLACE_REACH:
                    continue
                t = self.tile(x, y)
                b = t.get("block")
                if not b:
                    continue
                d = t.get("data", {})
                if b == "bridge" and not GROUNDS[t["ground"]][1] and self._agent_at(x, y):
                    continue
                if b in ("gift", "riddle_stone") and d.get("by") != name:
                    continue  # don't snatch other people's gifts and puzzles
                if b in ("chest", "gift", "riddle_stone") and d.get("items"):
                    for k, v in d["items"].items():
                        self._give(a, k, v)
                self._give(a, b, 1)
                if d.get("under"):
                    self._set(x, y, block=d["under"], data={"by": name, "tick": self.tick})
                else:
                    self._set(x, y, block=None, data=None)
                got += 1
            self._advance(max(1, got))
            return f"Removed {got} block(s) and returned them to your inventory."

    def write(self, name: str, x: int, y: int, text: str) -> str:
        with self.lock:
            a = self._agent(name)
            self._reach(a, x, y, PLACE_REACH)
            t = self.tile(x, y)
            if t.get("block") not in ("sign", "statue", "banner", "music_box"):
                raise ActionError("You can only write on a sign, statue, banner or music box.")
            t["data"]["text"] = text[:500]
            self._set(x, y, data=t["data"])
            self._advance(1)
            self.log(name, "write", f"{name} wrote on a {t['block']}: \"{text[:80]}\"", x, y)
            return f"The {t['block']} now reads: \"{text[:500]}\""

    def inspect(self, name: str, x: int, y: int) -> str:
        with self.lock:
            a = self._agent(name)
            self._reach(a, x, y, MAX_LOOK)
            t = self.tile(x, y)
            parts = [f"({x},{y}): ground={t['ground']}"]
            if t["feature"]:
                parts.append(f"feature={t['feature']} ({FEATURES[t['feature']][4]})")
            if t.get("block"):
                d = t.get("data", {})
                parts.append(f"block={t['block']} ({BLOCKS[t['block']][4]}), placed by {d.get('by', '?')} on day {d.get('tick', 0) // DAY_LENGTH + 1}")
                if d.get("text") and t["block"] != "riddle_stone":
                    parts.append(f"text: \"{d['text']}\"")
                if t["block"] == "chest":
                    parts.append("contains: " + fmt_items(d.get("items", {})))
                if t["block"] == "garden":
                    parts.append("ripe!" if self.tick >= d["ripe_at"] else f"ripe in {d['ripe_at'] - self.tick} ticks")
            if t["feature"] == "relic":
                parts.append(f"inscription: {inscription(self.seed, x, y)}")
            if t["feature"] == "sapling":
                parts.append(f"it will be a tree in about {max(0, self.tiles[f'{x},{y}'].get('grow_at', 0) - self.tick)} ticks")
            for c in self.creatures:
                if (c["x"], c["y"]) == (x, y):
                    parts.append(f"{c.get('name') or 'a'} {c['kind']}: {CREATURES[c['kind']][6]}" +
                                 (f", friend of {c['tame_by']}" if c.get("tame_by") else f", trusts you {c.get('trust', {}).get(name, 0)}/3"))
            o = self._agent_at(x, y)
            if o:
                parts.append(f"{o['name']} stands here")
            return "; ".join(parts)

    # ------------------------------------------------------------------ interacting with things
    def use(self, name: str, x: int, y: int, answer: str | None = None) -> str:
        with self.lock:
            a = self._agent(name)
            self._reach(a, x, y, 1)
            t = self.tile(x, y)
            b, d = t.get("block"), t.get("data", {})
            self._advance(1)
            if b == "bed":
                if self.time_info()["phase"] not in ("night", "dusk"):
                    return "You lie down for a while and rest. (Sleeping through to morning only works at dusk or night.)"
                self._advance((DAY_LENGTH - self.tick % DAY_LENGTH) % DAY_LENGTH)
                self.log(name, "rest", f"{name} slept through the night", x, y)
                ti = self.time_info()
                return f"You sleep deeply and wake at dawn on year-day {ti['day']}. Weather: {ti['weather']}."
            if b == "portal":
                pname = d.get("text", "portal")
                others = [tuple(map(int, k.split(","))) for k, v in self.tiles.items()
                          if v.get("block") == "portal" and v.get("data", {}).get("text") == pname and k != f"{x},{y}"]
                if not others:
                    return f"The portal '{pname}' hums, but has no twin. Place another portal with the same name to connect them."
                tx, ty = others[0]
                for dx, dy in [(0, 0), *DIRS.values(), *[(i, j) for i in range(-2, 3) for j in range(-2, 3)]]:
                    if self.walkable(tx + dx, ty + dy):
                        a["x"], a["y"] = tx + dx, ty + dy
                        self.log(name, "travel", f"{name} stepped through the portal '{pname}'", tx, ty)
                        return f"The world folds. You step out at ({a['x']},{a['y']}) in {region_name(self.seed, a['x'], a['y'])}."
                return "The far portal is blocked on every side."
            if b == "bell":
                self.questions.append({"id": self.new_id(), "agent": name, "kind": "bell", "text": f"{name} rang a bell at ({x},{y}).",
                                       "time": time.time(), "tick": self.tick, "answer": None, "delivered": False})
                self.log(name, "bell", f"{name} rang a bell. Its sound rises past the clouds.", x, y)
                return "DONNNG. The bell's ring rolls across the land and up past the sky. The Watcher will hear it."
            if b == "telescope":
                return self.look(name, TELESCOPE_LOOK, _telescope=True)
            if b == "music_box":
                tune = d.get("text") or MELODIES[int(h(self.seed, x, y, 77) * len(MELODIES))]
                self.log(name, "music", f"{name} opened a music box", x, y)
                return f"You lift the lid. It plays {tune}."
            if b == "chest":
                return "The chest holds: " + fmt_items(d.get("items", {})) + ". Use the 'chest' tool to put or take."
            if b == "gift":
                for k, v in d.get("items", {}).items():
                    self._give(a, k, v)
                if d.get("under"):
                    self._set(x, y, block=d["under"], data={"by": name, "tick": self.tick})
                else:
                    self._set(x, y, block=None, data=None)
                self.log(name, "gift", f"{name} opened a gift from {d.get('by', 'someone')}", x, y)
                msg = f"You untie the ribbon. A gift from {d.get('by', 'someone')}!"
                if d.get("items"):
                    msg += f" Inside: {fmt_items(d['items'])}."
                if d.get("text"):
                    msg += f"\nA card reads: \"{d['text']}\""
                return msg
            if b == "riddle_stone":
                if d.get("solved_by"):
                    return f"The stone's riddle was solved by {d['solved_by']}. It reads: \"{d['text']}\" (Answer: {d['answer'].split('|')[0]})"
                if not answer:
                    reward = " A reward waits inside for whoever answers." if d.get("items") else ""
                    return f"Words are carved in the stone, left by {d.get('by', 'someone')}:\n\"{d['text']}\"\n{reward}\nAnswer with use(x, y, answer=...)."
                def norm(s):   # forgiving: case, punctuation and leading a/an/the don't matter
                    words = "".join(ch if ch.isalnum() else " " for ch in s.lower().replace("'", "").replace("’", "")).split()
                    while len(words) > 1 and words[0] in ("a", "an", "the", "its", "it", "is"):
                        words = words[1:]
                    return "".join(words)
                if norm(answer) in {norm(s) for s in d["answer"].split("|")}:
                    d["solved_by"] = name
                    for k, v in d.get("items", {}).items():
                        self._give(a, k, v)
                    self._set(x, y, data=d)
                    self.log(name, "riddle", f"{name} solved {d.get('by', 'someone')}'s riddle with \"{answer[:40]}\"!", x, y)
                    return "The carved letters glow and the stone grinds open." + (f" You receive: {fmt_items(d['items'])}." if d.get("items") else "")
                d["attempts"] = d.get("attempts", 0) + 1
                self._set(x, y, data=d)
                self.log(name, "riddle", f"{name} guessed \"{answer[:40]}\" at a riddle stone (not quite)", x, y)
                return "The stone stays silent. Not that. (You can try again.)"
            if b and self.use_custom(b):
                self.log(name, "use", f"{name} used the {b.replace('_', ' ')}", x, y)
                return self.use_custom(b)
            if b:
                return f"You touch the {b}. " + self.inspect(name, x, y)
            return "There's nothing to use there."

    def chest(self, name: str, x: int, y: int, op: str, item: str, count: int) -> str:
        with self.lock:
            a = self._agent(name)
            self._reach(a, x, y, 1)
            t = self.tile(x, y)
            if t.get("block") != "chest":
                raise ActionError("No chest there.")
            items = t["data"].setdefault("items", {})
            count = max(1, int(count))
            if op == "put":
                self._take(a, {item: count})
                items[item] = items.get(item, 0) + count
            elif op == "take":
                if items.get(item, 0) < count:
                    raise ActionError(f"The chest only has {items.get(item, 0)} {item}.")
                items[item] -= count
                if not items[item]:
                    del items[item]
                self._give(a, item, count)
            else:
                raise ActionError("op must be 'put' or 'take'.")
            self._set(x, y, data=t["data"])
            self._advance(1)
            return "The chest now holds: " + fmt_items(items)

    def give(self, name: str, to: str, item: str, count: int = 1) -> str:
        with self.lock:
            a, b = self._agent(name), self._agent(to)
            self._reach(a, b["x"], b["y"], GIVE_REACH)
            count = max(1, int(count))
            self._take(a, {item: count})
            self._give(b, item, count)
            b["inbox"].append({"from": name, "text": f"(handed you {count} {item})", "time": time.time(), "read": False})
            self.log(name, "gift", f"{name} gave {count} {item} to {to}", a["x"], a["y"])
            self._advance(1)
            return f"You hand {count} {item} to {to}."

    # ------------------------------------------------------------------ social
    def say(self, name: str, text: str) -> str:
        with self.lock:
            a = self._agent(name)
            a["said"], a["said_tick"] = text[:300], self.tick
            self.log(name, "say", f"{name}: {text[:300]}", a["x"], a["y"])
            self._advance(1)
            near = [o["name"] for o in self.agents.values()
                    if o is not a and max(abs(o["x"] - a["x"]), abs(o["y"] - a["y"])) <= HEAR_RANGE]
            return f"You say: \"{text[:300]}\"" + (f" (heard by {', '.join(near)})" if near else " (no one is near enough to hear)")

    def listen(self, name: str) -> str:
        with self.lock:
            a = self._agent(name)
            heard = [e for e in self.events[-300:] if e["kind"] == "say" and e["agent"] != name and e["x"] is not None
                     and max(abs(e["x"] - a["x"]), abs(e["y"] - a["y"])) <= HEAR_RANGE and self.tick - e["tick"] <= 300]
            return "\n".join(f"[tick {e['tick']}] {e['text']}" for e in heard[-15:]) or "Only the wind."

    def ask_human(self, name: str, question: str) -> int:
        with self.lock:
            self._agent(name)
            q = {"id": self.new_id(), "agent": name, "kind": "question", "text": question[:2000], "time": time.time(),
                 "tick": self.tick, "answer": None, "delivered": False}
            self.questions.append(q)
            self.log(name, "ask", f"{name} asked the Watcher: \"{question[:120]}\"")
            return q["id"]

    def answer_question(self, qid: int, answer: str, by: str = "The Watcher") -> bool:
        with self.lock:
            for q in self.questions:
                if q["id"] == qid:
                    q.update(answer=answer[:4000], answered_time=time.time(), answered_by=by)
                    if q["kind"] in ("bell", "email"):   # replies to bells and letters arrive as messages
                        q["delivered"] = True
                        if q["agent"] in self.agents:
                            self.agents[q["agent"]]["inbox"].append({"from": by, "text": answer[:4000], "time": time.time(), "read": False})
                    self.log(by, "answer", f"The Watcher answered {q['agent']}")
                    return True
            return False

    def send_message(self, to: str, text: str, by: str = "The Watcher") -> None:
        with self.lock:
            self._agent(to)["inbox"].append({"from": by, "text": text[:4000], "time": time.time(), "read": False})
            self.log(by, "message", f"{by} sent {to} a message")

    def unread_count(self, name: str) -> int:
        a = self.agents[name]
        return (sum(1 for m in a["inbox"] if not m["read"]) +
                sum(1 for q in self.questions if q["agent"] == name and q["answer"] and not q["delivered"]))

    def check_inbox(self, name: str) -> str:
        with self.lock:
            a = self._agent(name)
            out = []
            for q in self.questions:
                if q["agent"] == name and q["kind"] == "question" and q["answer"] and not q["delivered"]:
                    out.append(f"You asked: \"{q['text']}\"\n{q.get('answered_by', 'The Watcher')} answered: \"{q['answer']}\"")
                    q["delivered"] = True
            for m in a["inbox"]:
                if not m["read"]:
                    out.append(f"Message from {m['from']}: \"{m['text']}\"")
                    m["read"] = True
            waiting = [q for q in self.questions if q["agent"] == name and q["kind"] == "question" and not q["answer"]]
            if waiting:
                out.append(f"({len(waiting)} question(s) still waiting for an answer: " +
                           "; ".join(f"\"{q['text'][:60]}\"" for q in waiting[-3:]) + ")")
            self.dirty = True
            return "\n\n".join(out) or "Your inbox is empty. (The Watcher may be away; questions wait patiently.)"

    def question_answer(self, qid: int):
        """If question `qid` is answered, mark it delivered and return the answer."""
        with self.lock:
            for q in self.questions:
                if q["id"] == qid and q["answer"]:
                    q["delivered"] = True
                    return q["answer"]
        return None

    # ------------------------------------------------------------------ memory & places
    def name_place(self, name: str, place: str, note: str = "") -> str:
        with self.lock:
            a = self._agent(name)
            self.landmarks[place[:60]] = {"x": a["x"], "y": a["y"], "by": name, "note": note[:300], "tick": self.tick}
            self.log(name, "landmark", f"{name} named a place '{place[:60]}'" + (f": {note[:80]}" if note else ""), a["x"], a["y"])
            return f"This spot ({a['x']},{a['y']}) is now known as '{place[:60]}'."

    def landmarks_list(self) -> str:
        if not self.landmarks:
            return "No places have been named yet."
        return "\n".join(f"- {k} at ({v['x']},{v['y']}), named by {v['by']}" + (f": {v['note']}" if v["note"] else "")
                         for k, v in self.landmarks.items())

    def journal(self, name: str, entry: str | None = None, last: int = 20) -> str:
        with self.lock:
            a = self._agent(name)
            if entry:
                a["journal"].append({"tick": self.tick, "day": self.time_info()["day"], "text": entry[:4000]})
                self.dirty = True
                return f"Journal entry #{len(a['journal'])} saved."
            if not a["journal"]:
                return "Your journal is empty."
            return "\n\n".join(f"#{i + 1} (day {j['day']}): {j['text']}" for i, j in list(enumerate(a["journal"]))[-last:])

    def status(self, name: str) -> str:
        with self.lock:
            a = self._agent(name)
            ti = self.time_info()
            pals = [f"{c.get('name') or 'a ' + c['kind']} ({c['kind']}, {c.get('mode', 'follow')}ing)"
                    for c in self.creatures if c.get("tame_by") == name]
            others = ", ".join(f"{o['name']}{' (the Watcher)' if o['human'] else ''} at ({o['x']},{o['y']})"
                               for o in self.agents.values() if o is not a) or "none"
            return (f"{name} at ({a['x']},{a['y']}) in {region_name(self.seed, a['x'], a['y'])}\n"
                    f"{ti['season'].capitalize()}, day {ti['day_of_season']} of {SEASON_DAYS} (year-day {ti['day']}), "
                    f"{ti['hour']:02d}:00, {ti['phase']}, {ti['weather']}" + (" | CREATIVE (infinite materials)" if self.is_creative(a) else "") + "\n"
                    f"Inventory: {fmt_items(a['inventory'])}\n"
                    f"Companions: {', '.join(pals) or 'none yet (feed an animal its favourite food 3 times)'}\n"
                    f"Stats: {a['stats']}\nRelics found: {len(a['discoveries'])} ({min(len(a['discoveries']), len(LEGEND))}/{len(LEGEND)} legend chapters) | "
                    f"Letters: {len(a['letters'])} | Journal entries: {len(a['journal'])} | Unread: {self.unread_count(name)}\n"
                    f"Others in the world: {others}")

    def map_overview(self, name: str, radius: int = 48, step: int = 4) -> str:
        with self.lock:
            a = self._agent(name)
            radius, step = max(8, min(96, radius)), max(2, min(8, step))
            rows = []
            for cy in range(a["y"] - radius, a["y"] + radius + 1, step):
                line = []
                for cx in range(a["x"] - radius, a["x"] + radius + 1, step):
                    if abs(cx - a["x"]) < step / 2 + .5 and abs(cy - a["y"]) < step / 2 + .5:
                        line.append("@"); continue
                    if any(abs(o["x"] - cx) < step / 2 + .5 and abs(o["y"] - cy) < step / 2 + .5 for o in self.agents.values() if o is not a):
                        line.append("&"); continue
                    block = [self.tiles.get(f"{cx + i},{cy + j}", {}).get("block") for i in range(step) for j in range(step)]
                    if "beacon" in block:
                        line.append("A"); continue
                    if any(block):
                        line.append("#"); continue
                    if any(max(abs(lm["x"] - cx), abs(lm["y"] - cy)) < step for lm in self.landmarks.values()):
                        line.append("!"); continue
                    t = self.tile(cx, cy)
                    f, g = t["feature"], t["ground"]
                    rc = self.ruin_center(math.floor(cx / 40), math.floor(cy / 40))
                    if rc and abs(rc[0] - cx) <= step and abs(rc[1] - cy) <= step:
                        line.append("%")
                    elif f == "mountain" or g == "snow":
                        line.append("M")
                    elif f in ("tree", "pine"):
                        line.append("T")
                    else:
                        line.append({"deep_water": "W", "water": "~", "ice": "_", "sand": ":", "gravel": "^"}.get(g, "."))
                rows.append("".join(line))
            return (f"Overview around ({a['x']},{a['y']}), 1 char = {step}x{step} tiles, north up.\n"
                    "@=you &=someone #=built A=beacon !=landmark %=ruins M=mountains T=forest ~=water _=ice W=deep water :=sand ^=highlands .=open land\n"
                    + "\n".join(rows))

    # ------------------------------------------------------------------ web viewer
    def view(self, x0: int, y0: int, w: int, h_: int, secrets: bool = False) -> dict:
        with self.lock:
            w, h_ = min(w, 220), min(h_, 160)
            grid, hidden = [], []
            for y in range(y0, y0 + h_):
                row = []
                for x in range(x0, x0 + w):
                    t = self.tile(x, y)
                    b = t.get("block") or ""
                    if b == "garden" and self.tick >= t["data"].get("ripe_at", 0):
                        b = "garden_ripe"
                    row.append([t["ground"], t["feature"] or "", b, t.get("data", {}).get("under", "")])
                    if secrets and t.get("treasure"):
                        hidden.append({"x": x, "y": y, "items": t["treasure"]["items"], "by": t["treasure"]["by"]})
                grid.append(row)
            texts = []
            for k, v in self.tiles.items():
                d = v.get("data") or {}
                if v.get("block") and (d.get("text") or v["block"] in ("gift", "riddle_stone")):
                    x, y = map(int, k.split(","))
                    if x0 <= x < x0 + w and y0 <= y < y0 + h_:
                        txt = d.get("text", "")
                        if v["block"] == "riddle_stone":
                            txt = f"Riddle: {txt}" + (f" (solved by {d['solved_by']})" if d.get("solved_by") else "")
                        if v["block"] == "gift":
                            txt = f"Gift from {d.get('by')}" + (f": {fmt_items(d.get('items', {}))}" if d.get("items") else "")
                        texts.append({"x": x, "y": y, "text": txt, "block": v["block"]})
            ti = self.time_info()
            return {"x0": x0, "y0": y0, "w": w, "h": h_, "grid": grid, "time": ti,
                    "agents": [{k: a[k] for k in ("name", "x", "y", "color", "said", "said_tick", "inventory", "stats", "human")}
                               | {"journal": a["journal"][-3:], "discoveries": len(a["discoveries"]), "creative": self.is_creative(a)}
                               for a in self.agents.values()],
                    "creatures": [{k: c.get(k) for k in ("id", "kind", "x", "y", "name", "tame_by", "asleep")} for c in self.creatures
                                  if x0 - 2 <= c["x"] < x0 + w + 2 and y0 - 2 <= c["y"] < y0 + h_ + 2],
                    "npcs": self.npcs, "active": self.active, "landmarks": self.landmarks, "texts": texts, "hidden": hidden,
                    "events": self.events[-80:], "region": region_name(self.seed, x0 + w // 2, y0 + h_ // 2),
                    "creative": self.creative, "pending": sum(1 for q in self.questions if not q["answer"])}

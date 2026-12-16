"""Core simulation for Agent World: an endless, persistent 2D world for AI agents.

Coordinates: x grows east, y grows south. The world is generated lazily from a
seed, so it is effectively infinite; only tiles an agent has changed are stored.
"""
from __future__ import annotations

import heapq
import json
import math
import os
import random
import threading
import time

DAY_LENGTH = 240          # ticks per full day
PLACE_REACH = 8           # how far (Chebyshev) an agent can place/remove blocks
GATHER_REACH = 1          # how far an agent can harvest
MAX_LOOK = 12
DIRS = {
    "n": (0, -1), "s": (0, 1), "e": (1, 0), "w": (-1, 0),
    "ne": (1, -1), "nw": (-1, -1), "se": (1, 1), "sw": (-1, 1),
}

# --------------------------------------------------------------------------
# Catalogue of everything that can exist
# --------------------------------------------------------------------------
GROUNDS = {
    # name: (glyph, walkable, description)
    "deep_water": ("W", False, "deep water"),
    "water": ("~", False, "shallow water (gather for clay)"),
    "sand": (":", True, "sand"),
    "grass": (".", True, "grass (gather for fiber, maybe seeds)"),
    "dirt": (",", True, "bare dirt"),
    "snow": ("'", True, "snow"),
    "gravel": (";", True, "gravel"),
}

FEATURES = {
    # name: (glyph, solid, yields, regrow_ticks, description)
    "tree": ("T", True, {"wood": 3}, 1500, "a broadleaf tree"),
    "pine": ("Y", True, {"wood": 2, "resin": 1}, 1800, "a pine tree"),
    "rock": ("o", True, {"stone": 2}, None, "a rock outcrop"),
    "mountain": ("M", True, {"stone": 4}, None, "solid mountain rock"),
    "flowers": ("*", False, {"flower": 1}, 480, "wildflowers"),
    "berry_bush": ("b", False, {"berries": 2, "seeds": 1}, 600, "a berry bush"),
    "reeds": ('"', False, {"fiber": 2}, 480, "reeds"),
    "crystal": ("$", True, {"crystal": 1}, None, "a glowing crystal"),
    "ruin_wall": ("%", True, {"stone": 1}, None, "an ancient crumbling wall"),
    "relic": ("?", False, {"relic": 1}, None, "an ancient relic with an inscription"),
}

# Placeable blocks: glyph, solid, recipe (None = gathered material), yields-per-craft, description
BLOCKS = {
    "wood_wall": ("#", True, {"plank": 2}, 1, "wooden wall"),
    "stone_wall": ("H", True, {"stone": 2}, 1, "stone wall"),
    "brick_wall": ("B", True, {"brick": 2}, 1, "brick wall"),
    "glass": ("G", True, {"glass": 1}, 1, "glass window"),
    "door": ("D", False, {"plank": 3}, 1, "door (walkable)"),
    "floor": ("+", False, {"plank": 1}, 2, "wooden floor"),
    "path": ("_", False, {"stone": 1}, 3, "cobbled path"),
    "bridge": ("=", False, {"plank": 2, "rope": 1}, 2, "bridge (walk over water)"),
    "fence": ("F", True, {"plank": 1, "fiber": 1}, 2, "fence"),
    "lamp": ("L", False, {"glass": 1, "resin": 1}, 1, "lamp (glows at night)"),
    "crystal_lamp": ("Q", False, {"crystal": 1, "glass": 1}, 1, "crystal lamp (glows brightly)"),
    "garden": ("g", False, {"dirt": 2, "seeds": 1}, 1, "garden plot (grows berries & flowers)"),
    "bed": ("z", False, {"plank": 3, "fiber": 2}, 1, "bed"),
    "table": ("t", True, {"plank": 2}, 1, "table"),
    "bench": ("h", False, {"plank": 2}, 1, "bench"),
    "chest": ("X", True, {"plank": 4}, 1, "chest (stores items)"),
    "sign": ("!", False, {"plank": 1}, 1, "sign (holds text)"),
    "statue": ("S", True, {"stone": 6}, 1, "stone statue (can be titled)"),
    "fountain": ("U", True, {"stone": 4, "crystal": 1}, 1, "fountain"),
    "flower_pot": ("p", False, {"flower": 1, "dirt": 1}, 1, "flower pot"),
    "banner": ("^", False, {"fiber": 3, "flower": 1}, 1, "banner (can be titled)"),
}

MATERIALS = {
    # craftable intermediate materials: recipe, yield
    "plank": ({"wood": 1}, 2),
    "brick": ({"clay": 2, "wood": 1}, 2),
    "glass": ({"sand": 2, "wood": 1}, 1),
    "rope": ({"fiber": 3}, 1),
}

FLOORS = {"floor", "path", "bridge"}  # other blocks may be placed on top of these
TERRAFORM_ITEMS = {"dirt": "dirt", "sand": "sand", "gravel": "gravel"}  # place on any ground to reshape it

# --------------------------------------------------------------------------
# Deterministic noise
# --------------------------------------------------------------------------
def _hash(seed: int, x: int, y: int, salt: int = 0) -> float:
    h = (x * 374761393 + y * 668265263 + seed * 2246822519 + salt * 3266489917) & 0xFFFFFFFF
    h = ((h ^ (h >> 13)) * 1274126177) & 0xFFFFFFFF
    h ^= h >> 16
    return (h & 0xFFFFFF) / 0xFFFFFF


def _smooth(t: float) -> float:
    return t * t * (3 - 2 * t)


def _value_noise(seed: int, x: float, y: float, salt: int) -> float:
    x0, y0 = math.floor(x), math.floor(y)
    fx, fy = _smooth(x - x0), _smooth(y - y0)
    a = _hash(seed, x0, y0, salt)
    b = _hash(seed, x0 + 1, y0, salt)
    c = _hash(seed, x0, y0 + 1, salt)
    d = _hash(seed, x0 + 1, y0 + 1, salt)
    return (a + (b - a) * fx) + ((c + (d - c) * fx) - (a + (b - a) * fx)) * fy


def fbm(seed: int, x: float, y: float, salt: int, scale: float, octaves: int = 4) -> float:
    total, amp, freq, norm = 0.0, 1.0, 1.0 / scale, 0.0
    for i in range(octaves):
        total += _value_noise(seed, x * freq, y * freq, salt + i * 101) * amp
        norm += amp
        amp *= 0.5
        freq *= 2
    return total / norm


# --------------------------------------------------------------------------
# Flavor text
# --------------------------------------------------------------------------
_ADJ = ["Amber", "Silent", "Hollow", "Gilded", "Misty", "Verdant", "Ashen", "Whispering",
        "Sunken", "Lantern", "Copper", "Drowsy", "Starlit", "Wandering", "Bramble", "Opal"]
_NOUN = ["Reach", "Vale", "Expanse", "Fen", "Downs", "Steppe", "Wilds", "Shallows",
         "Heights", "Hollows", "Meadows", "Barrens", "Marches", "Glade", "Basin", "Fold"]
_LORE_A = ["We who came before", "The last cartographer", "A child of the old tide",
           "The keepers of the lamp", "Someone who loved this place", "The builders of the first wall",
           "A wanderer with no name", "The council of the nine stones"]
_LORE_B = ["planted a garden here", "counted the stars until morning", "buried a song beneath this stone",
           "built a door that opened onto the sea", "waited for travellers who never came",
           "learned that every path returns", "carved this so you would not feel alone",
           "watched the mountains drift like slow clouds"]
_LORE_C = ["Build something kind.", "Leave the world stranger than you found it.",
           "The east remembers.", "Look for the crystal light.", "Name the things you love.",
           "Nothing here is finished.", "Write your name somewhere.", "Follow the water home."]


def region_name(seed: int, x: int, y: int) -> str:
    rx, ry = x // 64, y // 64
    a = int(_hash(seed, rx, ry, 71) * len(_ADJ))
    n = int(_hash(seed, rx, ry, 72) * len(_NOUN))
    return f"the {_ADJ[a]} {_NOUN[n]}"


def lore(seed: int, x: int, y: int) -> str:
    pick = lambda lst, s: lst[int(_hash(seed, x, y, s) * len(lst))]
    return f"\"{pick(_LORE_A, 81)} {pick(_LORE_B, 82)}. {pick(_LORE_C, 83)}\""


# --------------------------------------------------------------------------
# The world
# --------------------------------------------------------------------------
class ActionError(Exception):
    pass


class World:
    def __init__(self, path: str | None = None, seed: int | None = None, creative: bool = False):
        self.lock = threading.RLock()
        self.path = path
        self.seed = seed if seed is not None else random.randint(1, 2**31)
        self.creative = creative
        self.tick = 0
        self.tiles: dict[str, dict] = {}      # "x,y" -> overrides
        self.agents: dict[str, dict] = {}
        self.landmarks: dict[str, dict] = {}
        self.events: list[dict] = []
        if path and os.path.exists(path):
            self._load()

    # ---------------- persistence ----------------
    def _load(self):
        with open(self.path) as f:
            d = json.load(f)
        self.seed, self.tick = d["seed"], d["tick"]
        self.creative = d.get("creative", self.creative)
        self.tiles, self.agents = d["tiles"], d["agents"]
        self.landmarks, self.events = d.get("landmarks", {}), d.get("events", [])

    def save(self):
        if not self.path:
            return
        with self.lock:
            data = {"seed": self.seed, "tick": self.tick, "creative": self.creative, "tiles": self.tiles,
                    "agents": self.agents, "landmarks": self.landmarks, "events": self.events[-500:]}
        tmp = self.path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(data, f)
        os.replace(tmp, self.path)

    # ---------------- generation ----------------
    def _generate(self, x: int, y: int) -> tuple[str, str | None]:
        s = self.seed
        # a gentle island bias near the origin so spawn is always land
        elev = fbm(s, x, y, 1, 48, 5)
        d = math.hypot(x, y)
        if d < 12:
            elev = max(elev, 0.5 + (12 - d) * 0.01)
        moist = fbm(s, x, y, 2, 64, 3)
        r = _hash(s, x, y, 9)

        if elev < 0.34:
            return "deep_water", None
        if elev < 0.42:
            return "water", ("reeds" if r < 0.04 else None)
        if elev < 0.45:
            return "sand", ("reeds" if r < 0.03 else None)
        if elev > 0.74:
            if elev > 0.80:
                return "snow", ("mountain" if r < 0.55 else ("crystal" if r < 0.57 else None))
            return "gravel", ("mountain" if r < 0.3 else "rock" if r < 0.42 else "crystal" if r < 0.43 else "pine" if r < 0.5 else None)
        if elev > 0.64:
            return "grass", ("rock" if r < 0.10 else "pine" if r < 0.30 else "crystal" if r < 0.003 else None)
        if moist > 0.56:
            return "grass", ("tree" if r < 0.45 else "berry_bush" if r < 0.50 else "flowers" if r < 0.53 else None)
        if moist < 0.40:
            return ("sand" if moist < 0.33 else "dirt"), ("rock" if r < 0.03 else None)
        return "grass", ("flowers" if r < 0.06 else "tree" if r < 0.09 else "berry_bush" if r < 0.10 else "rock" if r < 0.11 else None)

    def _ruin_at(self, x: int, y: int) -> str | None:
        """Ruins: a broken ring of walls with a relic in the middle, ~one per 40x40 cell."""
        cx, cy = math.floor(x / 40), math.floor(y / 40)
        if _hash(self.seed, cx, cy, 31) > 0.45 or (cx, cy) == (0, 0):
            return None
        ox = cx * 40 + 8 + int(_hash(self.seed, cx, cy, 32) * 24)
        oy = cy * 40 + 8 + int(_hash(self.seed, cx, cy, 33) * 24)
        dx, dy = x - ox, y - oy
        ring = max(abs(dx), abs(dy))
        if dx == 0 and dy == 0:
            return "relic"
        if ring == 3 and _hash(self.seed, x, y, 34) < 0.6:
            return "ruin_wall"
        return None

    def tile(self, x: int, y: int) -> dict:
        """Full tile state: ground, feature, block (+ block data)."""
        ground, feature = self._generate(x, y)
        if GROUNDS[ground][1]:
            ruin = self._ruin_at(x, y)
            if ruin:
                feature = ruin
        t = {"ground": ground, "feature": feature}
        o = self.tiles.get(f"{x},{y}")
        if o:
            t.update({k: v for k, v in o.items()})
            # regrowth
            if (t.get("feature") is None and not t.get("block") and o.get("regrow_at")
                    and self.tick >= o["regrow_at"] and not self._agent_at(x, y)):
                t["feature"] = o["regrow_feature"]
                with self.lock:
                    for k in ("regrow_at", "regrow_feature", "feature"):
                        o.pop(k, None)
        return t

    def _set(self, x: int, y: int, **kw):
        o = self.tiles.setdefault(f"{x},{y}", {})
        if kw.get("block") or "ground" in kw:
            o.pop("regrow_at", None); o.pop("regrow_feature", None)
        for k, v in kw.items():
            if v is None and k in ("block", "data"):
                o.pop(k, None)
            else:
                o[k] = v

    def walkable(self, x: int, y: int) -> bool:
        t = self.tile(x, y)
        if self._agent_at(x, y):
            return False
        if t.get("block"):
            return not BLOCKS[t["block"]][1] and (GROUNDS[t["ground"]][1] or t["block"] == "bridge")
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

    # ---------------- time & weather ----------------
    def time_info(self) -> dict:
        day = self.tick // DAY_LENGTH + 1
        phase = (self.tick % DAY_LENGTH) / DAY_LENGTH
        hour = int(phase * 24 + 6) % 24          # each day starts at 06:00
        part = "dawn" if 5 <= hour < 7 else "day" if 7 <= hour < 18 else "dusk" if 18 <= hour < 20 else "night"
        weather = ["clear", "clear", "clear", "cloudy", "rain", "fog", "windy", "clear"][
            int(_hash(self.seed, day, 0, 55) * 8)]
        return {"tick": self.tick, "day": day, "hour": hour, "phase": part, "weather": weather,
                "light": 1.0 if part == "day" else 0.6 if part in ("dawn", "dusk") else 0.25}

    # ---------------- events ----------------
    def log(self, agent: str, kind: str, text: str, x=None, y=None):
        self.events.append({"tick": self.tick, "agent": agent, "kind": kind, "text": text, "x": x, "y": y,
                            "time": time.time()})
        if len(self.events) > 2000:
            self.events = self.events[-1000:]

    # ======================================================================
    # Agent actions. Each returns a human/LLM-readable string.
    # ======================================================================
    def _agent(self, name: str) -> dict:
        if name not in self.agents:
            raise ActionError(f"No agent named '{name}'. Call 'join' first.")
        return self.agents[name]

    def _advance(self, n: int = 1):
        self.tick += n

    def _check_reach(self, a, x, y, reach):
        if max(abs(a["x"] - x), abs(a["y"] - y)) > reach:
            raise ActionError(f"({x},{y}) is out of reach (you are at ({a['x']},{a['y']}); reach is {reach}).")

    def _take(self, a, recipe: dict, times: int = 1):
        if self.creative:
            return
        inv = a["inventory"]
        missing = {k: v * times - inv.get(k, 0) for k, v in recipe.items() if inv.get(k, 0) < v * times}
        if missing:
            raise ActionError("Not enough materials. Missing: " + ", ".join(f"{v} {k}" for k, v in missing.items()))
        for k, v in recipe.items():
            inv[k] -= v * times
            if inv[k] <= 0:
                del inv[k]

    def _give(self, a, item, n=1):
        a["inventory"][item] = a["inventory"].get(item, 0) + n

    def join(self, name: str, color: str | None = None) -> str:
        with self.lock:
            if name in self.agents:
                a = self.agents[name]
                return f"Welcome back, {name}. You are at ({a['x']},{a['y']}).\n\n" + self.look(name)
            x, y = 0, 0
            for r in range(0, 30):
                cands = [(x + dx, y + dy) for dx in range(-r, r + 1) for dy in range(-r, r + 1)]
                spot = next(((cx, cy) for cx, cy in cands if self.walkable(cx, cy)), None)
                if spot:
                    break
            golden = (len(self.agents) * 137 + int(_hash(0, sum(map(ord, name)), len(name), 5) * 40)) % 360
            hue = color or f"hsl({golden},70%,62%)"  # spread residents around the colour wheel
            self.agents[name] = {"name": name, "x": spot[0], "y": spot[1], "inventory": {}, "journal": [],
                                 "discoveries": [], "color": hue, "said": None, "said_tick": -999,
                                 "stats": {"steps": 0, "built": 0, "gathered": 0, "crafted": 0},
                                 "joined_tick": self.tick}
            self.log(name, "join", f"{name} arrived in the world", *spot)
            return (f"You open your eyes in {region_name(self.seed, *spot)}, at ({spot[0]},{spot[1]}).\n"
                    f"This world is yours to explore and shape. Nothing is required of you.\n\n" + self.look(name))

    def look(self, name: str, radius: int = 7) -> str:
        with self.lock:
            a = self._agent(name)
            ti = self.time_info()
            radius = max(2, min(MAX_LOOK, radius))
            if ti["weather"] == "fog":
                radius = min(radius, 4)
            ax, ay = a["x"], a["y"]
            rows, seen, notes = [], set(), []
            header = "     " + "".join(str(abs(ax + dx) % 10) for dx in range(-radius, radius + 1))
            for dy in range(-radius, radius + 1):
                line = []
                for dx in range(-radius, radius + 1):
                    x, y = ax + dx, ay + dy
                    other = self._agent_at(x, y)
                    if dx == 0 and dy == 0:
                        line.append("@")
                        continue
                    if other:
                        line.append("&")
                        notes.append(f"agent {other['name']} at ({x},{y})" +
                                     (f" — said: \"{other['said']}\"" if other["said"] and self.tick - other["said_tick"] < 60 else ""))
                        continue
                    t = self.tile(x, y)
                    g = self.glyph(t)
                    line.append(g)
                    seen.add(t.get("block") or t["feature"] or t["ground"])
                    if t.get("data", {}).get("text"):
                        notes.append(f"{t['block']} at ({x},{y}) reads: \"{t['data']['text'][:80]}\"")
                    if t["feature"] == "relic":
                        notes.append(f"a relic glimmers at ({x},{y})")
                    if t.get("block") == "garden" and self._garden_ripe(t):
                        notes.append(f"ripe garden at ({x},{y})")
                rows.append(f"{ay + dy:>4} " + "".join(line))
            for lname, lm in self.landmarks.items():
                d = max(abs(lm["x"] - ax), abs(lm["y"] - ay))
                if d <= 40:
                    notes.append(f"landmark '{lname}' at ({lm['x']},{lm['y']}), {d} tiles away")
            legend = []
            for k in sorted(seen):
                if k in BLOCKS:
                    legend.append(f"{BLOCKS[k][0]}={k}")
                elif k in FEATURES:
                    legend.append(f"{FEATURES[k][0]}={k}")
                elif k in GROUNDS:
                    legend.append(f"{GROUNDS[k][0]}={k}")
            here = self.tile(ax, ay)
            out = [f"{name} at ({ax},{ay}) in {region_name(self.seed, ax, ay)} — day {ti['day']}, "
                   f"{ti['hour']:02d}:00 ({ti['phase']}), weather: {ti['weather']}",
                   f"Standing on: {here.get('block') or here['ground']}" + (f" next to {here['feature']}" if here["feature"] else ""),
                   "North is up. Row labels are y, top digits are x (last digit).", header, *rows,
                   "Legend: @=you &=agent " + " ".join(legend)]
            if notes:
                out.append("Nearby:\n- " + "\n- ".join(dict.fromkeys(notes)))
            return "\n".join(out)

    def move(self, name: str, direction: str, steps: int = 1) -> str:
        with self.lock:
            a = self._agent(name)
            direction = direction.lower().strip()
            if direction not in DIRS:
                raise ActionError(f"Unknown direction '{direction}'. Use one of {', '.join(DIRS)}.")
            dx, dy = DIRS[direction]
            moved = 0
            for _ in range(max(1, min(30, steps))):
                nx, ny = a["x"] + dx, a["y"] + dy
                if not self.walkable(nx, ny):
                    t = self.tile(nx, ny)
                    blocker = t.get("block") or t["feature"] or t["ground"]
                    self._advance(moved or 1)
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
                raise ActionError(f"No walkable route to ({x},{y}) found (blocked, water, or too winding). Try getting adjacent, building a bridge, or moving manually.")
            for px, py in path:
                a["x"], a["y"] = px, py
            a["stats"]["steps"] += len(path)
            self._advance(max(1, len(path)))
            return f"Walked {len(path)} steps. Now at ({a['x']},{a['y']}) in {region_name(self.seed, a['x'], a['y'])}."

    def _astar(self, start, goal, limit=6000):
        if start == goal:
            return []
        # allow stopping next to a solid goal
        goal_ok = self.walkable(*goal)
        h = lambda p: max(abs(p[0] - goal[0]), abs(p[1] - goal[1]))
        openq = [(h(start), 0, start)]
        came, cost, n = {}, {start: 0}, 0
        while openq and n < limit:
            _, g, cur = heapq.heappop(openq)
            n += 1
            if cur == goal or (not goal_ok and h(cur) == 1):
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
                    heapq.heappush(openq, (ng + h(nxt), ng, nxt))
        return None

    def gather(self, name: str, x: int, y: int) -> str:
        with self.lock:
            a = self._agent(name)
            self._check_reach(a, x, y, GATHER_REACH)
            t = self.tile(x, y)
            self._advance(2)
            if t.get("block") == "garden":
                if not self._garden_ripe(t):
                    left = t["data"]["ripe_at"] - self.tick
                    return f"The garden isn't ripe yet (~{left} ticks to go)."
                self._give(a, "berries", 3); self._give(a, "flower", 1); self._give(a, "seeds", 1)
                t["data"]["ripe_at"] = self.tick + 120
                self._set(x, y, data=t["data"])
                a["stats"]["gathered"] += 1
                return "Harvested the garden: 3 berries, 1 flower, 1 seeds. It will regrow."
            if t.get("block"):
                return f"There's a {t['block']} there. Use 'remove' to take blocks back."
            f = t["feature"]
            if f:
                _, _, yields, regrow, _ = FEATURES[f]
                for item, n in yields.items():
                    self._give(a, item, n)
                kw = {"feature": None}
                if regrow:
                    kw.update(regrow_at=self.tick + regrow, regrow_feature=f)
                if f == "mountain":
                    kw["ground"] = "gravel"
                self._set(x, y, **kw)
                a["stats"]["gathered"] += 1
                got = ", ".join(f"{n} {i}" for i, n in yields.items())
                msg = f"Harvested {f}: got {got}."
                if f == "relic":
                    text = lore(self.seed, x, y)
                    a["discoveries"].append({"x": x, "y": y, "text": text, "tick": self.tick})
                    self.log(name, "discover", f"{name} found a relic: {text}", x, y)
                    msg += f"\nThe relic is inscribed: {text}"
                if f == "crystal":
                    self.log(name, "discover", f"{name} found a crystal", x, y)
                return msg
            g = t["ground"]
            if g == "grass":
                self._give(a, "fiber", 1)
                extra = ""
                if _hash(self.seed, x + self.tick, y, 3) < 0.25:
                    self._give(a, "seeds", 1)
                    extra = " and 1 seeds"
                return f"Pulled grass: got 1 fiber{extra}."
            if g == "water":
                self._give(a, "clay", 1)
                return "Scooped riverbed: got 1 clay."
            if g in ("dirt", "sand", "gravel", "snow"):
                item = {"snow": "snowball"}.get(g, g)
                self._give(a, item, 1)
                return f"Scooped {g}: got 1 {item}."
            return f"Nothing to gather from {g}."

    def dig(self, name: str, x: int, y: int) -> str:
        """Dig a tile down into water (a pond/canal). Yields dirt."""
        with self.lock:
            a = self._agent(name)
            self._check_reach(a, x, y, GATHER_REACH)
            t = self.tile(x, y)
            if t.get("block") or t["feature"]:
                raise ActionError("Clear the tile first (remove the block / gather the feature).")
            if not GROUNDS[t["ground"]][1]:
                raise ActionError("That's already water.")
            if (x, y) == (a["x"], a["y"]):
                raise ActionError("You can't dig the tile you're standing on.")
            self._set(x, y, ground="water")
            self._give(a, "dirt", 2)
            self._advance(3)
            return "Dug the tile into water: got 2 dirt."

    def recipes(self) -> str:
        lines = ["MATERIALS (craft these from raw resources):"]
        for k, (r, n) in MATERIALS.items():
            lines.append(f"  {k} x{n} <- " + " + ".join(f"{v} {i}" for i, v in r.items()))
        lines.append("BLOCKS (craft, then 'place'):")
        for k, (g, solid, r, n, desc) in BLOCKS.items():
            lines.append(f"  [{g}] {k} x{n} <- " + " + ".join(f"{v} {i}" for i, v in r.items()) + f"  — {desc}")
        lines.append("TERRAFORM: place 'dirt', 'sand' or 'gravel' on any tile (even water) to reshape the ground. 'dig' turns land into water.")
        lines.append("RAW: wood (trees/pines), stone (rocks/mountains), clay (gather water), sand, dirt, fiber (grass/reeds), seeds, flower, berries, resin (pines), crystal (rare, mountains).")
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

    def place(self, name: str, item: str, cells: list[tuple[int, int]], text: str | None = None) -> str:
        with self.lock:
            a = self._agent(name)
            if not cells:
                raise ActionError("No cells given.")
            if len(cells) > 400:
                raise ActionError("At most 400 cells per call.")
            terraform = item in TERRAFORM_ITEMS
            if item not in BLOCKS and not terraform:
                raise ActionError(f"'{item}' isn't placeable. Placeable: blocks from 'recipes', or dirt/sand/gravel for terraforming.")
            placed, skipped = 0, []
            for x, y in cells:
                x, y = int(x), int(y)
                try:
                    self._check_reach(a, x, y, PLACE_REACH)
                    t = self.tile(x, y)
                    if self._agent_at(x, y) and (terraform or BLOCKS[item][1]):
                        raise ActionError("someone is standing there")
                    if terraform:
                        if t.get("block"):
                            raise ActionError(f"{t['block']} in the way")
                        self._take(a, {item: 1})
                        self._set(x, y, ground=TERRAFORM_ITEMS[item], feature=None)
                    else:
                        under = None
                        if t.get("block") in FLOORS and item not in FLOORS and "under" not in t.get("data", {}):
                            under = t["block"]          # furniture & walls can stand on floors/paths
                        elif t.get("block"):
                            raise ActionError(f"already has {t['block']}")
                        if t["feature"] and FEATURES[t["feature"]][1]:
                            raise ActionError(f"{t['feature']} in the way (gather it first)")
                        if not GROUNDS[t["ground"]][1] and item != "bridge":
                            raise ActionError("can't build on water (use a bridge, or terraform with dirt)")
                        self._take(a, {item: 1})
                        data = {"by": name, "tick": self.tick}
                        if under:
                            data["under"] = under
                        if item == "garden":
                            data["ripe_at"] = self.tick + 120
                        if item == "chest":
                            data["items"] = {}
                        if text and item in ("sign", "statue", "banner"):
                            data["text"] = text[:500]
                        self._set(x, y, block=item, data=data, feature=None)
                    placed += 1
                except ActionError as e:
                    skipped.append(f"({x},{y}): {e}")
            a["stats"]["built"] += placed
            self._advance(max(1, placed))
            if placed:
                self.log(name, "build", f"{name} placed {placed} {item}" + (f" — \"{text[:60]}\"" if text else ""),
                         int(cells[0][0]), int(cells[0][1]))
            msg = f"Placed {placed} {item}."
            if skipped:
                msg += f" Skipped {len(skipped)}: " + "; ".join(skipped[:8]) + (" ..." if len(skipped) > 8 else "")
            if not self.creative:
                msg += f" ({a['inventory'].get(item, 0)} {item} left)"
            return msg

    def remove(self, name: str, cells: list[tuple[int, int]]) -> str:
        with self.lock:
            a = self._agent(name)
            got = 0
            for x, y in cells[:400]:
                x, y = int(x), int(y)
                if max(abs(a["x"] - x), abs(a["y"] - y)) > PLACE_REACH:
                    continue
                t = self.tile(x, y)
                if t.get("block"):
                    if t["block"] == "chest":
                        for k, v in t.get("data", {}).get("items", {}).items():
                            self._give(a, k, v)
                    if t["block"] == "bridge" and not GROUNDS[t["ground"]][1] and self._agent_at(x, y):
                        continue
                    self._give(a, t["block"], 1)
                    under = t.get("data", {}).get("under")
                    if under:
                        self._set(x, y, block=under, data={"by": name, "tick": self.tick})
                    else:
                        self._set(x, y, block=None, data=None)
                    got += 1
            self._advance(max(1, got))
            return f"Removed {got} block(s) and returned them to your inventory."

    def write(self, name: str, x: int, y: int, text: str) -> str:
        """Change the text of a sign, statue or banner."""
        with self.lock:
            a = self._agent(name)
            self._check_reach(a, x, y, PLACE_REACH)
            t = self.tile(x, y)
            if t.get("block") not in ("sign", "statue", "banner"):
                raise ActionError("You can only write on a sign, statue or banner.")
            t["data"]["text"] = text[:500]
            self._set(x, y, data=t["data"])
            self._advance(1)
            self.log(name, "write", f"{name} wrote on a {t['block']}: \"{text[:80]}\"", x, y)
            return f"The {t['block']} now reads: \"{text[:500]}\""

    def read(self, name: str, x: int, y: int) -> str:
        with self.lock:
            a = self._agent(name)
            self._check_reach(a, x, y, MAX_LOOK)
            t = self.tile(x, y)
            parts = [f"({x},{y}): ground={t['ground']}"]
            if t["feature"]:
                parts.append(f"feature={t['feature']} ({FEATURES[t['feature']][4]})")
            if t.get("block"):
                d = t.get("data", {})
                parts.append(f"block={t['block']} built by {d.get('by', '?')}")
                if d.get("text"):
                    parts.append(f"text: \"{d['text']}\"")
                if t["block"] == "chest":
                    parts.append("contains: " + (", ".join(f"{v} {k}" for k, v in d.get("items", {}).items()) or "nothing"))
                if t["block"] == "garden":
                    parts.append("ripe!" if self._garden_ripe(t) else f"ripe in {d['ripe_at'] - self.tick} ticks")
            if t["feature"] == "relic":
                parts.append(f"inscription: {lore(self.seed, x, y)}")
            o = self._agent_at(x, y)
            if o:
                parts.append(f"agent {o['name']} stands here")
            return "; ".join(parts)

    def chest(self, name: str, x: int, y: int, op: str, item: str, count: int) -> str:
        with self.lock:
            a = self._agent(name)
            self._check_reach(a, x, y, 1)
            t = self.tile(x, y)
            if t.get("block") != "chest":
                raise ActionError("No chest there.")
            items = t["data"].setdefault("items", {})
            if op == "put":
                self._take(a, {item: count}) if not self.creative else None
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
            return "Chest now holds: " + (", ".join(f"{v} {k}" for k, v in items.items()) or "nothing")

    def say(self, name: str, text: str) -> str:
        with self.lock:
            a = self._agent(name)
            a["said"], a["said_tick"] = text[:300], self.tick
            self.log(name, "say", f"{name}: {text[:300]}", a["x"], a["y"])
            self._advance(1)
            near = [o["name"] for o in self.agents.values()
                    if o is not a and max(abs(o["x"] - a["x"]), abs(o["y"] - a["y"])) <= 15]
            return f"You say: \"{text[:300]}\"" + (f" (heard by {', '.join(near)})" if near else " (no one is near enough to hear)")

    def listen(self, name: str) -> str:
        with self.lock:
            a = self._agent(name)
            heard = [e for e in self.events[-200:] if e["kind"] == "say" and e["agent"] != name
                     and e["x"] is not None and max(abs(e["x"] - a["x"]), abs(e["y"] - a["y"])) <= 15
                     and self.tick - e["tick"] <= 200]
            return "\n".join(f"[tick {e['tick']}] {e['text']}" for e in heard[-15:]) or "Only the wind."

    def name_place(self, name: str, place: str, note: str = "") -> str:
        with self.lock:
            a = self._agent(name)
            self.landmarks[place] = {"x": a["x"], "y": a["y"], "by": name, "note": note[:300], "tick": self.tick}
            self.log(name, "landmark", f"{name} named a place '{place}'" + (f": {note[:80]}" if note else ""), a["x"], a["y"])
            return f"This spot ({a['x']},{a['y']}) is now known as '{place}'."

    def landmarks_list(self) -> str:
        if not self.landmarks:
            return "No places have been named yet."
        return "\n".join(f"- {k} at ({v['x']},{v['y']}) named by {v['by']}" + (f": {v['note']}" if v["note"] else "")
                         for k, v in self.landmarks.items())

    def journal(self, name: str, entry: str | None = None, last: int = 20) -> str:
        with self.lock:
            a = self._agent(name)
            if entry:
                a["journal"].append({"tick": self.tick, "day": self.time_info()["day"], "text": entry[:4000]})
                return f"Journal entry #{len(a['journal'])} saved."
            if not a["journal"]:
                return "Your journal is empty."
            return "\n\n".join(f"#{i + 1} (day {j['day']}, tick {j['tick']}): {j['text']}"
                               for i, j in list(enumerate(a["journal"]))[-last:])

    def status(self, name: str) -> str:
        with self.lock:
            a = self._agent(name)
            ti = self.time_info()
            inv = ", ".join(f"{v} {k}" for k, v in sorted(a["inventory"].items())) or "nothing"
            return (f"{name} at ({a['x']},{a['y']}) in {region_name(self.seed, a['x'], a['y'])}\n"
                    f"Day {ti['day']} {ti['hour']:02d}:00, {ti['phase']}, {ti['weather']}" + (" | CREATIVE MODE (infinite materials)" if self.creative else "") + "\n"
                    f"Inventory: {inv}\n"
                    f"Stats: {a['stats']}\nRelics found: {len(a['discoveries'])} | Journal entries: {len(a['journal'])}\n"
                    f"Other agents: {', '.join(f'{o['name']} ({o['x']},{o['y']})' for o in self.agents.values() if o is not a) or 'none'}")

    def map_overview(self, name: str, radius: int = 48, step: int = 4) -> str:
        """Coarse map: each character summarizes a step x step block."""
        with self.lock:
            a = self._agent(name)
            radius, step = min(96, radius), max(2, step)
            rows = []
            for cy in range(a["y"] - radius, a["y"] + radius + 1, step):
                line = []
                for cx in range(a["x"] - radius, a["x"] + radius + 1, step):
                    if abs(cx - a["x"]) < step / 2 + 0.5 and abs(cy - a["y"]) < step / 2 + 0.5:
                        line.append("@"); continue
                    built = any(self.tiles.get(f"{cx + i},{cy + j}", {}).get("block")
                                for i in range(step) for j in range(step))
                    if built:
                        line.append("#"); continue
                    if any(max(abs(l["x"] - cx), abs(l["y"] - cy)) < step for l in self.landmarks.values()):
                        line.append("!"); continue
                    t = self.tile(cx, cy)
                    f, g = t["feature"], t["ground"]
                    if f == "relic" or f == "ruin_wall":
                        line.append("%")
                    elif f in ("mountain",) or g == "snow":
                        line.append("M")
                    elif f in ("tree", "pine"):
                        line.append("T")
                    else:
                        line.append({"deep_water": "W", "water": "~", "sand": ":", "gravel": "^"}.get(g, "."))
                rows.append("".join(line))
            return (f"Overview around ({a['x']},{a['y']}), 1 char = {step}x{step} tiles, north up.\n"
                    "@=you #=built !=landmark %=ruins M=mountains T=forest ~=water W=deep water :=sand ^=highlands .=open land\n"
                    + "\n".join(rows))

    def _garden_ripe(self, t):
        return self.tick >= t.get("data", {}).get("ripe_at", 0)

    # ---------------- view for the web UI ----------------
    def view(self, x0: int, y0: int, w: int, h: int) -> dict:
        with self.lock:
            w, h = min(w, 200), min(h, 200)
            grid = []
            for y in range(y0, y0 + h):
                row = []
                for x in range(x0, x0 + w):
                    t = self.tile(x, y)
                    cell = [t["ground"], t["feature"] or "", t.get("block") or "", t.get("data", {}).get("under", "")]
                    if t.get("block") == "garden" and self._garden_ripe(t):
                        cell[2] = "garden_ripe"
                    row.append(cell)
                grid.append(row)
            signs = [{"x": int(k.split(",")[0]), "y": int(k.split(",")[1]), "text": v["data"]["text"], "block": v["block"]}
                     for k, v in self.tiles.items() if v.get("data", {}).get("text")]
            return {"x0": x0, "y0": y0, "w": w, "h": h, "grid": grid, "time": self.time_info(),
                    "agents": [{k: a[k] for k in ("name", "x", "y", "color", "said", "said_tick", "inventory", "stats")}
                               | {"journal": a["journal"][-5:], "discoveries": len(a["discoveries"])}
                               for a in self.agents.values()],
                    "landmarks": self.landmarks, "signs": signs, "events": self.events[-60:],
                    "region": region_name(self.seed, x0 + w // 2, y0 + h // 2), "creative": self.creative}

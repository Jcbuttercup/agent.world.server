"""The living world: creatures, seasons, events and travelling merchants.

`simulate()` is called about once a second by the server, so the world moves on its own
even while every agent is thinking.
"""
from __future__ import annotations

import math
import random

from .catalog import CREATURES, DAY_LENGTH, DIRS, GROUNDS, SEASONS, TAMEABLE
from .errors import ActionError
from .lore import BOTTLE_LETTERS, MERCHANT_NAMES
from .noise import bearing, h

TARGET_CREATURES = 12          # around each person
SPAWN_MIN, SPAWN_MAX = 12, 28
DESPAWN = 50
EVENT_SLOT = 40                # ticks between chances of a world event
MERCHANT_STAY = 300            # ticks

MERCHANT_POOL = [
    ({"berries": 5}, {"moonflower_seeds": 2}),
    ({"wood": 10}, {"compass": 1}),
    ({"stone": 8}, {"crystal": 1}),
    ({"fiber": 6}, {"rope": 3}),
    ({"flower": 3}, {"star_shard": 1}),
    ({"plank": 6}, {"glass": 3}),
    ({"letter": 1}, {"map_fragment": 1}),
    ({"berries": 4}, {"map_fragment": 1}),
    ({"clay": 6}, {"brick": 6}),
    ({"snowball": 3}, {"pie": 1}),
    ({"fish": 2}, {"crystal": 2}),
    ({"seeds": 4}, {"moonflower_seeds": 1}),
    ({"resin": 2}, {"glass": 2}),
    ({"relic": 1}, {"star_shard": 2}),
]


def _dist(a, b):
    return max(abs(a[0] - b[0]), abs(a[1] - b[1]))


class LifeMixin:
    # ------------------------------------------------------------------ habitats
    def _habitat_ok(self, kind, x, y) -> bool:
        hab = CREATURES[kind][1]
        if hab == "air":
            return True
        t = self.tile(x, y)
        if t.get("block") and t["block"] != "bridge" and t["block"] not in ("floor", "path", "garden", "door"):
            return False
        g = t["ground"]
        if hab == "water":
            return g in ("water", "deep_water") and not t.get("block")
        if hab == "shore":
            return g in ("sand", "water") and not t.get("block") and not (t["feature"] and t["feature"] in ("rock", "mountain"))
        return self.walkable(x, y, ignore_agents=True) and g not in ("water", "deep_water")

    def _pick_kind(self, x, y, night: bool, season: str):
        t = self.tile(x, y)
        g, r = t["ground"], random.random()
        if g in ("water", "deep_water"):
            return "fish" if r < .8 else ("turtle" if g == "water" else None)
        if g == "sand":
            return "turtle" if r < .3 else "bird" if r < .6 and not night else None
        if g == "ice":
            return None
        if not self.walkable(x, y, ignore_agents=True):
            return None
        trees = sum(1 for dx in (-2, 0, 2) for dy in (-2, 0, 2) if self.tile(x + dx, y + dy)["feature"] in ("tree", "pine"))
        if night:
            return "owl" if trees >= 2 and r < .4 else "fox" if r < .7 else None
        if trees >= 3:
            return "deer" if r < .45 else "bird" if r < .7 else "fox" if r < .8 else "rabbit"
        return "rabbit" if r < .45 else "bird" if r < .7 else "fox" if r < .8 else "deer" if season != "winter" else None

    def _spawn(self, kind, x, y, **extra):
        c = {"id": self.new_id(), "kind": kind, "x": x, "y": y, "home": [x, y], "trust": {}, **extra}
        self.creatures.append(c)
        return c

    # ------------------------------------------------------------------ the heartbeat
    def simulate(self, ambient_tick: bool = False):
        with self.lock:
            if ambient_tick:
                self.tick += 1
            ti = self.time_info()
            night = ti["phase"] == "night"
            season = ti["season"]
            self._season_change(season)
            self._expire()
            slot = self.tick // EVENT_SLOT
            if slot > self.last_event_slot:
                self.last_event_slot = slot
                self._roll_event(slot, ti)
            people = [(a["x"], a["y"]) for a in self.agents.values()]
            self._populate(people, night, season)
            self._move_creatures(people, night)
            self._move_npcs()

    def _season_change(self, season):
        if season == self.last_season:
            return
        prev, self.last_season = self.last_season, season
        text = {"spring": "Spring arrives. The ice groans and breaks; the lakes are water again.",
                "summer": "Summer arrives: long golden days, and the gardens grow fat.",
                "autumn": "Autumn arrives. The leaves turn copper and the fog comes in from the water.",
                "winter": "Winter arrives! The lakes are freezing over: you can walk across the ice until spring."}[season]
        self.log("world", "world", text)
        if prev == "winter":
            for a in self.agents.values():
                if not self.walkable(a["x"], a["y"], ignore_agents=True):
                    spot = self._nearest_walkable(a["x"], a["y"])
                    if spot:
                        a["x"], a["y"] = spot
                        a["inbox"].append({"from": "the world", "text": "The ice cracked beneath you and you scrambled ashore.",
                                           "time": 0, "read": False})

    def _nearest_walkable(self, x, y, r=30):
        for d in range(1, r):
            for dx in range(-d, d + 1):
                for dy in range(-d, d + 1):
                    if max(abs(dx), abs(dy)) == d and self.walkable(x + dx, y + dy):
                        return x + dx, y + dy
        return None

    def _expire(self):
        self.active = [e for e in self.active if e["until"] > self.tick]
        gone = [n for n in self.npcs if n["until"] <= self.tick]
        for n in gone:
            self.log("world", "world", f"{n['name']} packed up their cart and moved on.")
        self.npcs = [n for n in self.npcs if n["until"] > self.tick]

    # ------------------------------------------------------------------ events
    def _random_person(self, slot):
        names = sorted(n for n, a in self.agents.items() if not a.get("human")) or sorted(self.agents)
        return self.agents[names[int(h(self.seed, slot, 1, 601) * len(names))]] if names else None

    def _spot_near(self, a, rmin, rmax, test, tries=60):
        for _ in range(tries):
            ang, r = random.random() * math.tau, random.uniform(rmin, rmax)
            x, y = a["x"] + round(math.cos(ang) * r), a["y"] + round(math.sin(ang) * r)
            if test(x, y):
                return x, y
        return None

    def _open_land(self, x, y):
        t = self.tile(x, y)
        return GROUNDS[t["ground"]][1] and t["ground"] != "ice" and not t["feature"] and not t.get("block")

    def _roll_event(self, slot, ti):
        a = self._random_person(slot)
        if not a:
            return
        r = h(self.seed, slot, 0, 600)
        night, season = ti["phase"] == "night", ti["season"]
        if night and r < .30:
            n = 1 + int(h(self.seed, slot, 2, 602) * 3)
            for _ in range(n):
                spot = self._spot_near(a, 10, 30, self._open_land)
                if spot:
                    self._set(*spot, feature="star_shard")
                    self.active.append({"kind": "meteor", "x": spot[0], "y": spot[1], "until": self.tick + 12})
            if any(e["kind"] == "meteor" for e in self.active):
                e = self.active[-1]
                self.log("world", "world", f"Stars are falling! A shard landed about {_dist((e['x'], e['y']), (a['x'], a['y']))} tiles "
                                           f"{bearing(e['x'] - a['x'], e['y'] - a['y'])} of {a['name']}, at ({e['x']},{e['y']}).",
                         e["x"], e["y"])
        elif r < .38 and not self.npcs:
            spot = self._spot_near(a, 5, 10, self._open_land)   # open ground, never inside a home
            if spot:
                pool = list(range(len(MERCHANT_POOL)))
                random.Random(self.seed + slot).shuffle(pool)
                name = MERCHANT_NAMES[int(h(self.seed, slot, 3, 603) * len(MERCHANT_NAMES))]
                self.npcs.append({"id": self.new_id(), "kind": "merchant", "name": name, "x": spot[0], "y": spot[1],
                                  "until": self.tick + MERCHANT_STAY, "offers": [MERCHANT_POOL[i] for i in pool[:4]]})
                self.log("world", "world", f"{name}, a travelling merchant, has arrived near {a['name']} at ({spot[0]},{spot[1]}). "
                                           f"They'll stay about a day.", *spot)
        elif r < .46:
            spot = self._spot_near(a, 6, 40, lambda x, y: self.tile(x, y)["ground"] == "sand" and not self.tile(x, y)["feature"]
                                   and not self.tile(x, y).get("block"), tries=200)
            if spot:
                letter = BOTTLE_LETTERS[int(h(self.seed, slot, 4, 604) * len(BOTTLE_LETTERS))]
                self._set(*spot, feature="bottle", letter=letter)
                self.log("world", "world", f"A bottle with a message inside has washed ashore at ({spot[0]},{spot[1]}).", *spot)
        elif r < .56 and season == "spring":
            n = 0
            for p in self.agents.values():
                for _ in range(14):
                    s = self._spot_near(p, 2, 16, lambda x, y: self._open_land(x, y) and self.tile(x, y)["ground"] == "grass")
                    if s:
                        self._set(*s, feature="flowers")
                        n += 1
            if n:
                self.log("world", "world", "A warm wind blows and wildflowers burst open across the land.")
        elif r < .62 and season != "winter":
            ang = random.random() * math.tau
            sx, sy = a["x"] + round(math.cos(ang) * 22), a["y"] + round(math.sin(ang) * 22)
            vx, vy = -round(math.cos(ang)), -round(math.sin(ang))
            herd = 0
            for i in range(5):
                x, y = sx + random.randint(-2, 2), sy + random.randint(-2, 2)
                if self._habitat_ok("deer", x, y):
                    self._spawn("deer", x, y, travel=[vx or 1, vy], travel_until=self.tick + 80)
                    herd += 1
            if herd:
                self.log("world", "world", f"A herd of {herd} deer is migrating past {a['name']}, coming from the "
                                           f"{bearing(sx - a['x'], sy - a['y'])}.")
        elif r < .74 and season == "winter" and night:
            self.active.append({"kind": "aurora", "until": self.tick + 60})
            self.log("world", "world", "Ribbons of green and violet light ripple across the night sky: an aurora.")
        elif r < .79 and not any(e["kind"] == "storm" for e in self.active):
            self.active.append({"kind": "storm", "until": self.tick + 50})
            self.log("world", "world", "Thunder rolls in. A storm is passing over: a good time to be indoors.")

    # ------------------------------------------------------------------ creatures
    def _populate(self, people, night, season):
        if not people:
            return
        keep = []
        for c in self.creatures:
            near = min(_dist((c["x"], c["y"]), p) for p in people)
            active = CREATURES[c["kind"]][4]
            if c.get("tame_by"):
                keep.append(c)
            elif near > DESPAWN:
                continue
            elif c["kind"] == "wisp" and not night:
                continue
            elif c["kind"] == "owl" and not night and near > 10:
                continue
            elif c["kind"] == "fish" and self.tile(c["x"], c["y"])["ground"] == "ice":
                continue
            else:
                keep.append(c)
        self.creatures = keep
        for px, py in people:
            around = sum(1 for c in self.creatures if _dist((c["x"], c["y"]), (px, py)) <= SPAWN_MAX)
            if around >= TARGET_CREATURES:
                continue
            for _ in range(3):
                ang, r = random.random() * math.tau, random.uniform(SPAWN_MIN, SPAWN_MAX)
                x, y = px + round(math.cos(ang) * r), py + round(math.sin(ang) * r)
                kind = self._pick_kind(x, y, night, season)
                if kind and self._habitat_ok(kind, x, y):
                    self._spawn(kind, x, y)
                    break
            if night:   # wisps gather at ruins after dark
                cx0, cy0 = math.floor(px / 40), math.floor(py / 40)
                for cy in range(cy0 - 1, cy0 + 2):
                    for cx in range(cx0 - 1, cx0 + 2):
                        rc = self.ruin_center(cx, cy)
                        if rc and _dist(rc, (px, py)) < 45 and not any(c["kind"] == "wisp" and _dist((c["x"], c["y"]), rc) < 12
                                                                      for c in self.creatures):
                            self._spawn("wisp", rc[0] + random.randint(-2, 2), rc[1] + random.randint(-2, 2))

    def _step_toward(self, c, tx, ty, away=False):
        best, bd = None, None
        for dx, dy in DIRS.values():
            nx, ny = c["x"] + dx, c["y"] + dy
            if not self._habitat_ok(c["kind"], nx, ny):
                continue
            d = math.hypot(nx - tx, ny - ty)
            if bd is None or (d > bd if away else d < bd):
                best, bd = (nx, ny), d
        if best:
            c["x"], c["y"] = best

    def _move_creatures(self, people, night):
        humans_and_agents = list(self.agents.values())
        for c in self.creatures:
            kind = c["kind"]
            _, _, shy, speed, active, _, _ = CREATURES[kind]
            asleep = (active == "day" and night) or (active == "night" and not night)
            c["asleep"] = asleep and not c.get("tame_by")
            if c["asleep"] or random.random() > speed:
                continue
            owner = self.agents.get(c.get("tame_by") or "")
            if owner:
                if c.get("mode", "follow") == "follow" and _dist((c["x"], c["y"]), (owner["x"], owner["y"])) > 2:
                    if _dist((c["x"], c["y"]), (owner["x"], owner["y"])) > 25:   # lost track: catch up
                        spot = self._nearest_walkable(owner["x"], owner["y"], 4)
                        if spot:
                            c["x"], c["y"] = spot
                    else:
                        self._step_toward(c, owner["x"], owner["y"])
                elif c.get("mode") == "stay" or random.random() < .3:
                    dx, dy = random.choice(list(DIRS.values()))
                    if c.get("mode") != "stay" and self._habitat_ok(kind, c["x"] + dx, c["y"] + dy):
                        c["x"], c["y"] = c["x"] + dx, c["y"] + dy
                continue
            if c.get("travel") and self.tick < c.get("travel_until", 0):
                vx, vy = c["travel"]
                if self._habitat_ok(kind, c["x"] + vx, c["y"] + vy):
                    c["x"], c["y"] = c["x"] + vx, c["y"] + vy
                    continue
            if shy:
                threats = [p for p in humans_and_agents if c.get("trust", {}).get(p["name"], 0) < 2
                           and _dist((c["x"], c["y"]), (p["x"], p["y"])) <= shy]
                if threats:
                    p = threats[0]
                    self._step_toward(c, p["x"], p["y"], away=True)
                    continue
            if kind == "wisp":
                near = [p for p in humans_and_agents if _dist((c["x"], c["y"]), (p["x"], p["y"])) <= 8]
                rel = self.nearest_relic(c["x"], c["y"], 1)
                if near and rel and _dist(rel, (c["x"], c["y"])) > 1:
                    self._step_toward(c, *rel)   # it wants to show you something
                    continue
            hx, hy = c.get("home", [c["x"], c["y"]])
            if _dist((c["x"], c["y"]), (hx, hy)) > 10:
                self._step_toward(c, hx, hy)
            else:
                dx, dy = random.choice(list(DIRS.values()))
                if self._habitat_ok(kind, c["x"] + dx, c["y"] + dy):
                    c["x"], c["y"] = c["x"] + dx, c["y"] + dy

    def _move_npcs(self):
        for n in self.npcs:
            if random.random() < .05:
                dx, dy = random.choice(list(DIRS.values()))
                if self.walkable(n["x"] + dx, n["y"] + dy):
                    n["x"], n["y"] = n["x"] + dx, n["y"] + dy

    # ------------------------------------------------------------------ interacting with life
    def creature_action(self, name: str, x: int, y: int, action: str, nickname: str | None = None) -> str:
        from .world import fmt_items  # noqa: F401  (avoid import cycle at load time)
        with self.lock:
            a = self._agent(name)
            cands = [c for c in self.creatures if _dist((c["x"], c["y"]), (x, y)) <= 1]
            if not cands:
                raise ActionError(f"There's no creature at or next to ({x},{y}). Animals move; 'look' again.")
            c = min(cands, key=lambda c: _dist((c["x"], c["y"]), (x, y)))
            if _dist((c["x"], c["y"]), (a["x"], a["y"])) > 2:
                raise ActionError(f"The {c['kind']} is at ({c['x']},{c['y']}). Get within 2 tiles.")
            kind = c["kind"]
            who = c.get("name") or f"the {kind}"
            foods = CREATURES[kind][5]
            trust = c.setdefault("trust", {})
            self._advance(1)
            if action == "feed":
                food = next((f for f in foods if a["inventory"].get(f) or self.is_creative(a)), None)
                if not foods:
                    return f"{who.capitalize()} doesn't eat. It flickers, amused."
                if not food:
                    return f"{who.capitalize()} sniffs your empty hands. It likes: {', '.join(foods)}."
                self._take(a, {food: 1})
                trust[name] = trust.get(name, 0) + 1
                if kind in TAMEABLE and trust[name] >= 3 and not c.get("tame_by"):
                    c["tame_by"], c["mode"] = name, "follow"
                    self.log(name, "friend", f"{name} befriended a {kind}!", c["x"], c["y"])
                    return (f"You offer {food}. {who.capitalize()} eats from your hand, then looks up at you and decides you're family. "
                            f"It will follow you now. Name it with action='name'.")
                return f"You offer {food}. {who.capitalize()} eats it happily. (trust {trust[name]}/3)"
            if action == "pet":
                if trust.get(name, 0) >= 1 or c.get("tame_by") == name:
                    return {"rabbit": f"{who.capitalize()} flops over, completely content.",
                            "deer": f"{who.capitalize()} leans its warm head against you.",
                            "fox": f"{who.capitalize()} pretends not to enjoy it, and enjoys it.",
                            "bird": f"{who.capitalize()} hops onto your finger and sings a short song.",
                            "turtle": f"{who.capitalize()} blinks slowly. You feel deeply approved of.",
                            "owl": f"{who.capitalize()} hoots softly and fluffs up."}.get(kind, f"{who.capitalize()} seems to like that.")
                if shy := CREATURES[kind][2]:
                    self._step_toward(c, a["x"], a["y"], away=True)
                    return f"{who.capitalize()} startles and backs away. Try feeding it first."
                return f"{who.capitalize()} tolerates it."
            if action in ("name", "follow", "stay", "release"):
                if c.get("tame_by") != name:
                    raise ActionError(f"{who.capitalize()} isn't your companion (yet). Feed it its favourite foods: {', '.join(foods) or 'none'}.")
                if action == "name":
                    if not nickname:
                        raise ActionError("Give a `name`.")
                    c["name"] = nickname[:30]
                    self.log(name, "friend", f"{name} named their {kind} '{c['name']}'", c["x"], c["y"])
                    return f"The {kind} is now called {c['name']}. It seems to like that."
                if action == "release":
                    c.pop("tame_by", None)
                    c["home"] = [c["x"], c["y"]]
                    return f"{who.capitalize()} looks back once, then wanders free. It still trusts you."
                c["mode"] = action
                return f"{who.capitalize()} will {'follow you' if action == 'follow' else 'stay here'}."
            raise ActionError("action must be feed, pet, name, follow, stay or release.")

    def trade(self, name: str, offer: int | None = None) -> str:
        from .world import fmt_items
        with self.lock:
            a = self._agent(name)
            near = [n for n in self.npcs if _dist((n["x"], n["y"]), (a["x"], a["y"])) <= 3]
            if not near:
                where = "; ".join(f"{n['name']} at ({n['x']},{n['y']})" for n in self.npcs)
                raise ActionError("No merchant within 3 tiles." + (f" Currently in the world: {where}." if where else
                                                                    " Merchants visit now and then. Watch the news."))
            m = near[0]
            if offer is None:
                lines = [f"{m['name']} spreads out a cloth of curiosities:"]
                for i, (give, get) in enumerate(m["offers"], 1):
                    lines.append(f"  {i}. your {fmt_items(give)}  ->  their {fmt_items(get)}")
                lines.append("Use trade(offer=N). They leave in about " + str(m["until"] - self.tick) + " ticks.")
                return "\n".join(lines)
            if not 1 <= offer <= len(m["offers"]):
                raise ActionError(f"Pick an offer from 1 to {len(m['offers'])}.")
            give, get = m["offers"][offer - 1]
            self._take(a, give)
            for k, v in get.items():
                self._give(a, k, v)
            self._advance(1)
            msg = f"{m['name']} grins. You trade {fmt_items(give)} for {fmt_items(get)}."
            if "map_fragment" in get:
                rel = self.nearest_relic(a["x"], a["y"], 6)
                if rel:
                    msg += (f"\nThe map fragment shows ruins about {_dist(rel, (a['x'], a['y']))} tiles to the "
                            f"{bearing(rel[0] - a['x'], rel[1] - a['y'])}, at ({rel[0]},{rel[1]}).")
            if "compass" in get:
                msg += "\nThe compass needle swings and settles: it points at undiscovered relics. 'look' will show where."
            self.log(name, "trade", f"{name} traded with {m['name']}", a["x"], a["y"])
            return msg

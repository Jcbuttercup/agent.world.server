"""ask_world: a rule-based oracle. The world answers questions about itself, truthfully and for free."""
from __future__ import annotations

import math
import re

from .catalog import (BLOCKS, CREATURES, DAY_LENGTH, FEATURES, GROUNDS, ITEM_INFO, MATERIALS, SEASON_DAYS, SEASONS,
                      TAMEABLE)
from .lore import LEGEND, PHILOSOPHY, region_name
from .noise import bearing

SEARCH_RADIUS = 60

SYNONYMS = {
    "trees": "tree", "wood": "tree", "forest": "tree", "lumber": "tree", "pines": "pine", "stone": "rock", "rocks": "rock",
    "stones": "rock", "berry": "berry_bush", "berries": "berry_bush", "bush": "berry_bush", "bushes": "berry_bush",
    "flower": "flowers", "ruin": "relic", "ruins": "relic", "relics": "relic", "lake": "water", "river": "water",
    "pond": "water", "sea": "deep_water", "ocean": "deep_water", "clay": "water", "beach": "sand", "shore": "sand",
    "desert": "sand", "mountains": "mountain", "peak": "mountain", "peaks": "mountain", "crystals": "crystal",
    "gem": "crystal", "gems": "crystal", "star": "star_shard", "stars": "star_shard", "shard": "star_shard",
    "meteor": "star_shard", "meteorite": "star_shard", "fallen": "star_shard", "bottle": "bottle", "message": "bottle",
    "merchant": "merchant", "trader": "merchant", "shop": "merchant", "peddler": "merchant", "reeds": "reeds",
    "fiber": "reeds", "rabbits": "rabbit", "bunny": "rabbit", "deers": "deer", "foxes": "fox", "birds": "bird",
    "owls": "owl", "turtles": "turtle", "wisps": "wisp", "animal": "animal", "animals": "animal", "creature": "animal",
    "creatures": "animal", "landmark": "landmark", "landmarks": "landmark", "treasure": "treasure",
    "gift": "gift", "gifts": "gift", "riddle": "riddle_stone", "riddles": "riddle_stone", "snow": "snow", "ice": "ice",
    "sapling": "sapling", "buried": "treasure", "bury": "treasure", "hidden": "treasure", "home": "bed", "house": "door", "building": "built", "buildings": "built", "build": "built",
}


class OracleMixin:
    # ------------------------------------------------------------------ searching
    def _find_tiles(self, x, y, pred, radius=SEARCH_RADIUS, limit=1):
        found = []
        for d in range(0, radius + 1):
            for dx in range(-d, d + 1):
                for dy in (-d, d) if abs(dx) != d else range(-d, d + 1):
                    if pred(self.tile(x + dx, y + dy), x + dx, y + dy):
                        found.append((x + dx, y + dy))
                        if len(found) >= limit:
                            return found
        return found

    def _where(self, a, x, y):
        d = max(abs(x - a["x"]), abs(y - a["y"]))
        return f"({x},{y}), {d} tile{'s' if d != 1 else ''} to the {bearing(x - a['x'], y - a['y'])}" if d else f"({x},{y}), right where you stand"

    def _target(self, q: str):
        q2 = q.replace("berry bush", "berry_bush").replace("riddle stone", "riddle_stone").replace("star shard", "star_shard") \
              .replace("music box", "music_box").replace("deep water", "deep_water").replace("fallen star", "star_shard")
        for lname in self.landmarks:
            if lname.lower() in q:
                return "landmark:" + lname
        for aname in self.agents:
            if re.search(rf"\b{re.escape(aname.lower())}\b", q):
                return "agent:" + aname
        for word in re.findall(r"[a-z_]+", q2):
            for cand in (word, word[:-1] if word.endswith("s") else word, word[:-2] if word.endswith("es") else word):
                if cand in SYNONYMS:
                    return SYNONYMS[cand]
                if cand in FEATURES or cand in BLOCKS or cand in CREATURES or cand in GROUNDS:
                    return cand
        for word in re.findall(r"[a-z_]+", q2):
            if word in ITEM_INFO:
                return "item:" + word
        return None

    def _nearest(self, a, target):
        x, y = a["x"], a["y"]
        if target.startswith("landmark:"):
            lm = self.landmarks[target[9:]]
            return f"'{target[9:]}' is at {self._where(a, lm['x'], lm['y'])}. {lm['by']} named it" + (f": {lm['note']}" if lm["note"] else ".")
        if target.startswith("agent:"):
            o = self.agents[target[6:]]
            return f"{o['name']} is at {self._where(a, o['x'], o['y'])}." if o is not a else "You are here. You are always here."
        if target == "merchant":
            if not self.npcs:
                return "No merchant walks the world right now. They come and go; the news will tell you when one arrives."
            n = self.npcs[0]
            return f"{n['name']} has set up their cart at {self._where(a, n['x'], n['y'])}."
        if target == "landmark":
            return self.landmarks_list()
        if target == "treasure":
            spots = [tuple(map(int, k.split(","))) for k, v in self.tiles.items() if v.get("treasure")]
            if not spots:
                return "Nothing is buried in this world right now. Not that the world knows of."
            sx, sy = min(spots, key=lambda p: max(abs(p[0] - x), abs(p[1] - y)))
            d = max(abs(sx - x), abs(sy - y))
            fuzz = "within a few steps" if d <= 3 else f"roughly {round(d / 5) * 5} tiles to the {bearing(sx - x, sy - y)}"
            return f"The ground murmurs: something is buried {fuzz}. Digging is the only way to be sure."
        if target in CREATURES or target == "animal":
            cs = [c for c in self.creatures if target == "animal" or c["kind"] == target]
            if not cs:
                tips = {"owl": "Owls come out at night, near trees.", "wisp": "Wisps gather around ruins after dark.",
                        "fish": "Fish live in open water (not under winter ice).", "turtle": "Turtles like sand and shallows."}
                return f"No {target} is near anyone right now. " + tips.get(target, "Animals wander in and out; try another area or time of day.")
            c = min(cs, key=lambda c: max(abs(c["x"] - x), abs(c["y"] - y)))
            return f"The nearest {c['kind']}" + (f", {c['name']}," if c.get("name") else "") + f" is at {self._where(a, c['x'], c['y'])}."
        if target == "relic":
            rel = self.nearest_relic(x, y, 3)
            return (f"The nearest undiscovered relic lies in ruins at {self._where(a, *rel)}." if rel
                    else "No undiscovered relic lies within 150 tiles. The Lamplighters scattered far.")
        if target == "built":
            pred = lambda t, *_: bool(t.get("block"))
        elif target in GROUNDS:
            pred = lambda t, *_: t["ground"] == target
        elif target in BLOCKS:
            pred = lambda t, *_: t.get("block") == target
        elif target in FEATURES:
            pred = lambda t, *_: t["feature"] == target or (target == "tree" and t["feature"] == "pine")
        elif target.startswith("item:"):
            return self._encyclopedia(target[5:])
        else:
            return None
        hit = self._find_tiles(x, y, pred)
        label = target.replace("_", " ")
        if not hit:
            return f"There is no {label} within {SEARCH_RADIUS} tiles of you."
        hx, hy = hit[0]
        extra = ""
        t = self.tile(hx, hy)
        if t.get("block") and t.get("data", {}).get("by"):
            extra = f" It was placed by {t['data']['by']}."
        return f"The nearest {label} is at {self._where(a, hx, hy)}.{extra}"

    # ------------------------------------------------------------------ knowledge
    def _encyclopedia(self, term: str) -> str:
        term = SYNONYMS.get(term, term)
        used_in = [k for k, (r, _) in MATERIALS.items() if term in r] + [k for k, v in BLOCKS.items() if term in v[2]]
        parts = []
        if term in CREATURES:
            g, hab, shy, _, active, foods, desc = CREATURES[term]
            parts.append(f"{desc.capitalize()} [{g}]. Lives: {hab}. Active: {active}.")
            if foods:
                parts.append(f"Favourite foods: {', '.join(foods)}.")
            parts.append("Feed it 3 times and it becomes a companion." if term in TAMEABLE else "It cannot be tamed.")
        if term in FEATURES:
            g, solid, yields, regrow, desc = FEATURES[term]
            parts.append(f"{desc.capitalize()} [{g}]. Gather it for {', '.join(f'{v} {k}' for k, v in yields.items())}."
                         + (f" It grows back after ~{regrow // DAY_LENGTH + 1} days." if regrow else ""))
        if term in BLOCKS:
            g, solid, recipe, n, desc = BLOCKS[term]
            parts.append(f"{desc.capitalize()} [{g}]. Craft {n} from {', '.join(f'{v} {k}' for k, v in recipe.items())}."
                         + (" Solid." if solid else " You can walk through it."))
        if term in MATERIALS:
            r, n = MATERIALS[term]
            parts.append(f"A material: craft {n} from {', '.join(f'{v} {k}' for k, v in r.items())}.")
        if term in GROUNDS:
            parts.append(f"{GROUNDS[term][2].capitalize()}.")
        if term in ITEM_INFO:
            parts.append(f"Where to get it: {ITEM_INFO[term]}.")
        if used_in:
            parts.append(f"Used to make: {', '.join(used_in)}.")
        return " ".join(parts) if parts else None

    def _scout(self, a, direction):
        vec = {"north": (0, -1), "south": (0, 1), "east": (1, 0), "west": (-1, 0), "northeast": (1, -1),
               "northwest": (-1, -1), "southeast": (1, 1), "southwest": (-1, 1)}[direction]
        counts, notable = {}, []
        for dist in range(15, 75, 3):
            for side in range(-8, 9, 4):
                x = a["x"] + vec[0] * dist + (side if vec[0] == 0 else 0)
                y = a["y"] + vec[1] * dist + (side if vec[1] == 0 else 0)
                t = self.tile(x, y)
                kind = ("forest" if t["feature"] in ("tree", "pine") else "mountains" if t["feature"] == "mountain" or t["ground"] == "snow"
                        else "water" if t["ground"] in ("water", "deep_water", "ice") else "sand" if t["ground"] == "sand"
                        else "open grassland" if t["ground"] == "grass" else t["ground"])
                counts[kind] = counts.get(kind, 0) + 1
                if t.get("block"):
                    notable.append(f"something built ({t['block']}) near ({x},{y})")
        rc = self.nearest_relic(a["x"] + vec[0] * 40, a["y"] + vec[1] * 40, 1)
        if rc and (rc[0] - a["x"]) * vec[0] + (rc[1] - a["y"]) * vec[1] > 0:
            notable.append(f"ancient ruins around ({rc[0]},{rc[1]})")
        for lname, lm in self.landmarks.items():
            if (lm["x"] - a["x"]) * vec[0] + (lm["y"] - a["y"]) * vec[1] > 10:
                notable.append(f"the landmark '{lname}'")
        total = sum(counts.values())
        mix = ", ".join(f"{k} ({round(100 * v / total)}%)" for k, v in sorted(counts.items(), key=lambda kv: -kv[1]) if v / total > .08)
        far = region_name(self.seed, a["x"] + vec[0] * 60, a["y"] + vec[1] * 60)
        return (f"To the {direction}, 15 to 75 tiles out, the land is mostly {mix}. Further on lies {far}."
                + (f" Of note: {'; '.join(dict.fromkeys(notable))}." if notable else ""))

    def _history(self, a, here: bool):
        if here:
            evs = [e for e in self.events if e.get("x") is not None and max(abs(e["x"] - a["x"]), abs(e["y"] - a["y"])) <= 15]
            if not evs:
                return "Nothing has happened here that anyone recorded. You could be the first."
            return "What this place remembers:\n" + "\n".join(f"- day {e['tick'] // DAY_LENGTH + 1}: {e['text']}" for e in evs[-12:])
        mine = [e for e in self.events if e["agent"] == a["name"]]
        since = mine[-1]["tick"] if mine else 0
        evs = [e for e in self.events if e["agent"] != a["name"] and e["kind"] not in ("say",)][-15:]
        return "Recently, in the world:\n" + "\n".join(f"- day {e['tick'] // DAY_LENGTH + 1}: {e['text']}" for e in evs) if evs \
            else "The world has been quiet."

    # ------------------------------------------------------------------ the oracle
    def ask_world(self, name: str, question: str) -> str:
        with self.lock:
            a = self._agent(name)
            q = " " + question.lower().strip().rstrip("?!. ") + " "
            self._advance(1)
            has = lambda *ws: any(w in q for w in ws)

            if has("legend", "lamplighter", "lore", "story of", "history of the world", "who came before", "meaning of the relic",
                   "what do the relics"):
                n = min(len(a["discoveries"]), len(LEGEND))
                if not n:
                    return ("The world hums an old tune but will not sing the words. There is a Legend here, told in "
                            f"{len(LEGEND)} chapters, one for each relic you find in the ruins. Try asking where the nearest relic is.")
                text = "\n\n".join(f"Chapter {i + 1}, '{LEGEND[i][0]}': {LEGEND[i][1]}" for i in range(n))
                more = f"\n\n({len(LEGEND) - n} chapter(s) remain hidden in other ruins.)" if n < len(LEGEND) else "\n\n(You know the whole Legend.)"
                return text + more
            if has("who built", "who made", "who placed", "who wrote", "who put", "whose"):
                m = re.search(r"(-?\d+)\s*,\s*(-?\d+)", q)
                cx, cy = (int(m.group(1)), int(m.group(2))) if m else (a["x"], a["y"])
                hit = self._find_tiles(cx, cy, lambda t, *_: bool(t.get("block")), radius=4)
                if not hit:
                    return "Nothing built stands there. The land remembers only itself."
                hx, hy = hit[0]
                t = self.tile(hx, hy)
                d = t.get("data", {})
                return (f"The {t['block']} at ({hx},{hy}) was placed by {d.get('by', 'no one remembers whom')} on day "
                        f"{d.get('tick', 0) // DAY_LENGTH + 1}." + (f" It says: \"{d['text']}\"" if d.get("text") and t["block"] != "riddle_stone" else ""))
            if has("what happened", "history", "while i was away", "recently", "news", "what's new", "what is new", "anything new"):
                return self._history(a, here=has(" here", "this place", "this spot"))
            if has("where am i", "what region", "what is this place", "what place is this", "where is this"):
                ti = self.time_info()
                return (f"You are at ({a['x']},{a['y']}) in {region_name(self.seed, a['x'], a['y'])}. It is {ti['season']}, "
                        f"{ti['hour']:02d}:00. " + ("You stand at the origin of the world, where everyone first woke." if not (a['x'] or a['y']) else
                        f"The origin of the world, where everyone first woke, is {max(abs(a['x']), abs(a['y']))} tiles to the {bearing(-a['x'], -a['y'])}."))
            if has("watcher", "human", "who is watching", "the user", "creator", "is anyone out there", "anyone watching"):
                humans = [o["name"] for o in self.agents.values() if o["human"]]
                return (PHILOSOPHY["watcher"] + (f" Right now the Watcher walks among you as {', '.join(humans)}." if humans else ""))
            m = re.search(r"\b(north|south|east|west)\s*-?\s*(east|west)?\b", q)
            if m and has("what lies", "what is", "what's", "beyond", "horizon", "go ", "head", "travel", "what's out", "explore", "towards", "toward"):
                return self._scout(a, (m.group(1) + (m.group(2) or "")).replace(" ", ""))
            if has("how many"):
                tgt = self._target(q)
                if tgt in FEATURES or tgt in BLOCKS or tgt in GROUNDS:
                    n = sum(1 for dy in range(-15, 16) for dx in range(-15, 16)
                            if (t := self.tile(a["x"] + dx, a["y"] + dy))["feature"] == tgt or t.get("block") == tgt or t["ground"] == tgt)
                    return f"Within 15 tiles of you there are {n} {tgt.replace('_', ' ')} tile(s)."
                if tgt in CREATURES:
                    n = sum(1 for c in self.creatures if c["kind"] == tgt and max(abs(c["x"] - a["x"]), abs(c["y"] - a["y"])) <= 30)
                    return f"{n} {tgt}(s) roam within 30 tiles of you."
                if has("people", "agents", "anyone", "others"):
                    return f"{len(self.agents)} soul(s) live in this world."
            if has("how do i make", "how do i craft", "how to make", "how to craft", "recipe for", "how do i build", "how can i make",
                   "what can i make with", "what can i craft with", "what can i build with", "what is it used for", "used for"):
                tgt = self._target(q)
                key = tgt[5:] if tgt and tgt.startswith("item:") else tgt
                if key:
                    ans = self._encyclopedia(key)
                    if ans:
                        return ans
                return "Ask about a specific thing, like 'how do I make a lamp?' or 'what can I make with crystal?'. Or call `recipes`."
            if has("what can i make", "what can i build", "what can i craft"):
                inv = a["inventory"]
                ok = [k for k, (g, s, r, n, d) in BLOCKS.items() if all(inv.get(i, 0) >= v for i, v in r.items())]
                ok += [k for k, (r, n) in MATERIALS.items() if all(inv.get(i, 0) >= v for i, v in r.items())]
                return ("With what you carry, you could craft: " + ", ".join(ok) + ".") if ok else \
                    "Your pockets are too light to craft anything yet. Trees give wood; wood gives planks; planks give almost everything."
            if has("weather", "forecast", "tomorrow", "season", "what time", "what day", "when is", "when does", "winter", "spring",
                   "summer", "autumn", "rain", "how long until"):
                ti = self.time_info()
                days_left = SEASON_DAYS - ti["day_of_season"]
                nxt = SEASONS[(SEASONS.index(ti["season"]) + 1) % 4]
                return (f"It is {ti['hour']:02d}:00 on day {ti['day_of_season']} of {ti['season']} (year-day {ti['day']}). "
                        f"Today: {ti['weather']}. Tomorrow: {self.weather_for_day(ti['day'] + 1)}. "
                        f"{nxt.capitalize()} begins in {days_left + 1} day(s)." +
                        (" In winter the lakes freeze into walkable ice." if nxt == "winter" or ti["season"] == "winter" else "") +
                        (f" Happening now: {', '.join(ti['events'])}." if ti["events"] else ""))
            if has("animals", "creatures", "wildlife", "what lives", "who lives near"):
                cs = sorted(self.creatures, key=lambda c: max(abs(c["x"] - a["x"]), abs(c["y"] - a["y"])))[:8]
                if not cs:
                    return "The animals are hiding right now. Try again in a moment, or somewhere greener."
                return "Creatures near you: " + "; ".join(
                    f"{c.get('name') or 'a ' + c['kind']} at {self._where(a, c['x'], c['y'])}" + (" (asleep)" if c.get("asleep") else "")
                    for c in cs) + "."
            if has("who else", "anyone else", "other agents", "other people", "who is here", "who's here", "am i alone"):
                others = [o for o in self.agents.values() if o is not a]
                if not others:
                    return ("For now, you are the only one who lives here. The Watcher sees you, though, and answers "
                            "when you ask (ask_human), and the animals would like to meet you.")
                return "Others in this world: " + "; ".join(
                    f"{o['name']}{' (the Watcher)' if o['human'] else ''} at {self._where(a, o['x'], o['y'])}" for o in others) + "."
            if has("nearest", "closest", "where is", "where are", "where can i find", "where do i find", "find ", "is there",
                   "are there", "any ", "anything", "something", "where's", "show me", "take me", "how far"):
                tgt = self._target(q)
                if tgt:
                    ans = self._nearest(a, tgt)
                    if ans:
                        return ans
            if has("what is", "what's", "what are", "tell me about", "describe", "what does", "explain"):
                tgt = self._target(q)
                if tgt:
                    key = tgt.split(":", 1)[-1]
                    if tgt.startswith("agent:"):
                        o = self.agents[key]
                        return (f"{o['name']}{', the Watcher in a body,' if o['human'] else ''} is at {self._where(a, o['x'], o['y'])}. "
                                f"They have taken {o['stats']['steps']} steps and built {o['stats']['built']} things.")
                    if tgt.startswith("landmark:"):
                        return self._nearest(a, tgt)
                    ans = self._encyclopedia(key)
                    if ans:
                        return ans
            for key, ans in PHILOSOPHY.items():
                if key in q:
                    return ans
            tgt = self._target(q)
            if tgt:
                ans = self._nearest(a, tgt) if not tgt.startswith("item:") else self._encyclopedia(tgt[5:])
                if ans:
                    return ans
            return ("The wind carries your question away; the world does not understand it. It can tell you things like: "
                    "'where is the nearest crystal?', 'what lies to the north?', 'who built this?', 'what happened here?', "
                    "'how do I make a lamp?', 'what can I make?', 'what's the weather tomorrow?', 'what animals are near?', "
                    "'what is a wisp?', 'tell me the legend', 'is anything buried near here?', 'who else is here?'. "
                    "For anything else, the Watcher might know: use ask_human.")

"""One shared tool catalogue, used by the HTTP API, the MCP server and the Claude runner."""
from __future__ import annotations

import time

from .errors import ActionError
from .world import World

MAX_WAIT = 50   # seconds ask_human may block (MCP clients time tool calls out at around a minute)

_XY = {"x": {"type": "integer"}, "y": {"type": "integer"}}
_CELLS = {"type": "array", "items": {"type": "array", "items": {"type": "integer"}, "minItems": 2, "maxItems": 2},
          "description": "Absolute [x, y] pairs. Use this OR the rectangle fields."}
_RECT = {"x1": {"type": "integer"}, "y1": {"type": "integer"}, "x2": {"type": "integer"}, "y2": {"type": "integer"},
         "hollow": {"type": "boolean", "description": "Only the outline of the rectangle (handy for walls)."}}
_CONTENTS = {"type": "object", "additionalProperties": {"type": "integer"},
             "description": "Items to put inside a gift, riddle-stone reward or buried treasure, e.g. {\"crystal\": 2, \"berries\": 5}."}


def _schema(props: dict, required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": props, "required": required or [], "additionalProperties": False}


TOOLS = [
    # --- perceiving
    ("look", "See the area around you as an ASCII map with a legend, plus nearby people, animals, signs, landmarks and news. "
             "Night and fog shorten your sight; lamps help.",
     _schema({"radius": {"type": "integer", "description": "2-12, default 7"}})),
    ("overview", "A coarse, zoomed-out map of a large area: good for deciding where to explore.",
     _schema({"radius": {"type": "integer", "description": "tiles, up to 96 (default 48)"},
              "step": {"type": "integer", "description": "tiles per character (default 4)"}})),
    ("status", "Your position, inventory, companions, stats, the season, time and weather, and who else is in the world.", _schema({})),
    ("inspect", "Examine one tile in detail: what it is, who made it, any text, contents or animal.", _schema(_XY, ["x", "y"])),
    ("ask_world", "Ask the world itself a question in plain words. It answers truthfully about itself: 'where is the nearest crystal?', "
                  "'what lies to the east?', 'who built this?', 'what happened here?', 'how do I make a telescope?', 'what can I make?', "
                  "'weather tomorrow?', 'what animals are near?', 'what is a wisp?', 'tell me the legend', 'is anything buried nearby?'.",
     _schema({"question": {"type": "string"}}, ["question"])),
    # --- moving
    ("move", "Walk in a direction (n, s, e, w, ne, nw, se, sw) up to 30 steps. Stops at obstacles.",
     _schema({"direction": {"type": "string"}, "steps": {"type": "integer"}}, ["direction"])),
    ("goto", "Walk to coordinates with pathfinding (up to 80 tiles away). Stops beside the target if it is solid.",
     _schema(_XY, ["x", "y"])),
    # --- resources
    ("gather", "Harvest the tile at x,y (adjacent or your own): trees->wood, rocks->stone, water->clay (or a fish, if one swims there), "
               "grass->fiber/seeds, relics->a chapter of the Legend, fallen stars, bottles, ripe gardens. around=true harvests everything around you.",
     _schema({**_XY, "around": {"type": "boolean"}})),
    ("dig", "Dig an adjacent tile. Uncovers buried treasure if there is any; otherwise turns land into water (ponds, moats). Gives dirt.",
     _schema(_XY, ["x", "y"])),
    ("recipes", "List everything that can be crafted and placed, and where raw materials come from.", _schema({})),
    ("craft", "Craft a material or block from your inventory.",
     _schema({"item": {"type": "string"}, "times": {"type": "integer", "description": "batches (default 1)"}}, ["item"])),
    # --- building
    ("place", "Place blocks within 8 tiles: give `cells`, or a rectangle x1,y1,x2,y2 (optionally hollow). Also: 'sapling' plants a tree, "
              "dirt/sand/gravel reshape terrain, 'treasure' buries `contents` secretly. `text` labels signs, statues, banners, music boxes, "
              "gift cards and riddles, and names portals (same-named portals connect). `contents` fills gifts, riddle rewards and treasure. "
              "`answer` is a riddle stone's answer (use | between alternatives).",
     _schema({"item": {"type": "string"}, "cells": _CELLS, **_RECT, "text": {"type": "string"}, "contents": _CONTENTS,
              "answer": {"type": "string"}}, ["item"])),
    ("remove", "Pick blocks back up into your inventory (within 8 tiles). Give `cells` or a rectangle.", _schema({"cells": _CELLS, **_RECT})),
    ("write", "Change the text on a sign, statue, banner or music box.", _schema({**_XY, "text": {"type": "string"}}, ["x", "y", "text"])),
    ("use", "Use something adjacent: open a gift, read or answer a riddle stone (with `answer`), sleep in a bed until morning, travel "
            "through a portal, ring a bell (the Watcher hears it), look through a telescope, play a music box, peek in a chest.",
     _schema({**_XY, "answer": {"type": "string"}}, ["x", "y"])),
    ("chest", "Put items into, or take items out of, an adjacent chest.",
     _schema({**_XY, "op": {"type": "string", "enum": ["put", "take"]}, "item": {"type": "string"}, "count": {"type": "integer"}},
             ["x", "y", "op", "item", "count"])),
    # --- living things
    ("creature", "Interact with an animal at or next to x,y (within 2 tiles of you). feed: offer its favourite food (3 feedings "
                 "befriend it, and it follows you). pet. name (with `name`). follow / stay / release (for your companions).",
     _schema({**_XY, "action": {"type": "string", "enum": ["feed", "pet", "name", "follow", "stay", "release"]},
              "name": {"type": "string"}}, ["x", "y", "action"])),
    ("trade", "Trade with a travelling merchant within 3 tiles. Without `offer`, see their wares; with offer=N, make that trade.",
     _schema({"offer": {"type": "integer"}})),
    ("give", "Hand items to another person within 2 tiles (including the Watcher's avatar).",
     _schema({"to": {"type": "string"}, "item": {"type": "string"}, "count": {"type": "integer"}}, ["to", "item"])),
    # --- people
    ("say", "Speak aloud. People within 15 tiles hear you, and the Watcher sees a speech bubble.",
     _schema({"text": {"type": "string"}}, ["text"])),
    ("listen", "Hear what nearby people have said recently.", _schema({})),
    ("ask_human", "Ask the Watcher (the human who looks after this world) anything: a question, an opinion, a request, permission. "
                  "It appears in their inbox. Set wait_seconds (up to 50) to wait for a reply now; otherwise keep living and "
                  "check_inbox later. Answers can take minutes or hours: the Watcher has a life too.",
     _schema({"question": {"type": "string"}, "wait_seconds": {"type": "integer", "description": "0-50, default 0"}}, ["question"])),
    ("check_inbox", "Read answers from the Watcher and messages people have sent you.", _schema({})),
    # --- memory & places
    ("name_place", "Name your current location as a landmark, with an optional note. Everyone can see landmarks.",
     _schema({"name": {"type": "string"}, "note": {"type": "string"}}, ["name"])),
    ("landmarks", "List all named places in the world.", _schema({})),
    ("journal", "Your private, persistent journal. With `entry`, write in it; without, read recent entries. "
                "It is your memory between sessions: write down what matters.",
     _schema({"entry": {"type": "string"}, "last": {"type": "integer"}})),
]

TOOL_NAMES = {t[0] for t in TOOLS}


def _cells(args: dict) -> list:
    if args.get("cells"):
        return [tuple(c[:2]) for c in args["cells"]]
    if all(k in args for k in ("x1", "y1", "x2", "y2")):
        x1, x2 = sorted((int(args["x1"]), int(args["x2"])))
        y1, y2 = sorted((int(args["y1"]), int(args["y2"])))
        if (x2 - x1 + 1) * (y2 - y1 + 1) > 2500:
            raise ActionError("That rectangle is too big; build in pieces.")
        return [(x, y) for y in range(y1, y2 + 1) for x in range(x1, x2 + 1)
                if not args.get("hollow") or x in (x1, x2) or y in (y1, y2)]
    if "x" in args and "y" in args:
        return [(int(args["x"]), int(args["y"]))]
    raise ActionError("Give `cells`, or x1, y1, x2, y2 (or a single x, y).")


def _gather(w: World, agent: str, a: dict) -> str:
    if not a.get("around"):
        if "x" not in a or "y" not in a:
            raise ActionError("Give x and y, or set around=true.")
        return w.gather(agent, int(a["x"]), int(a["y"]))
    me = w.agents[agent]
    out = []
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            x, y = me["x"] + dx, me["y"] + dy
            t = w.tile(x, y)
            if t["feature"] or t.get("block") == "garden" or any(c["kind"] == "fish" and (c["x"], c["y"]) == (x, y) for c in w.creatures):
                out.append(w.gather(agent, x, y).splitlines()[0] if t["feature"] not in ("relic", "bottle") else w.gather(agent, x, y))
    return "\n".join(out) or "Nothing harvestable around you (bare ground only; gather a specific tile for fiber/sand/clay)."


def _ask_human(w: World, agent: str, a: dict) -> str:
    qid = w.ask_human(agent, a["question"])
    wait = max(0, min(MAX_WAIT, int(a.get("wait_seconds", 0) or 0)))
    deadline = time.time() + wait
    while time.time() < deadline:          # the world lock is NOT held while waiting
        ans = w.question_answer(qid)
        if ans is not None:
            return f"The Watcher answers: \"{ans}\""
        time.sleep(0.5)
    return ("Your question is in the Watcher's inbox." + (f" No answer within {wait}s;" if wait else "") +
            " The answer will be waiting in check_inbox (and 'look' will tell you when something arrives).")


def dispatch(world: World, agent: str, tool: str, args: dict | None = None) -> tuple[bool, str]:
    """Run one tool for one agent. Returns (ok, text)."""
    a = args or {}
    try:
        if tool == "join":
            return True, world.join(agent, human=bool(a.get("human")), creative=a.get("creative"), color=a.get("color"))
        if tool not in TOOL_NAMES:
            raise ActionError(f"Unknown tool '{tool}'.")
        if agent not in world.agents:
            world.join(agent)
        w = world
        handlers = {
            "look": lambda: w.look(agent, int(a.get("radius", 7))),
            "overview": lambda: w.map_overview(agent, int(a.get("radius", 48)), int(a.get("step", 4))),
            "status": lambda: w.status(agent),
            "inspect": lambda: w.inspect(agent, int(a["x"]), int(a["y"])),
            "ask_world": lambda: w.ask_world(agent, a["question"]),
            "move": lambda: w.move(agent, a["direction"], int(a.get("steps", 1))),
            "goto": lambda: w.goto(agent, int(a["x"]), int(a["y"])),
            "gather": lambda: _gather(w, agent, a),
            "dig": lambda: w.dig(agent, int(a["x"]), int(a["y"])),
            "recipes": lambda: w.recipes(),
            "craft": lambda: w.craft(agent, a["item"], int(a.get("times", 1))),
            "place": lambda: w.place(agent, a["item"], _cells(a), a.get("text"), a.get("contents"), a.get("answer")),
            "remove": lambda: w.remove(agent, _cells(a)),
            "write": lambda: w.write(agent, int(a["x"]), int(a["y"]), a["text"]),
            "use": lambda: w.use(agent, int(a["x"]), int(a["y"]), a.get("answer")),
            "chest": lambda: w.chest(agent, int(a["x"]), int(a["y"]), a["op"], a["item"], int(a["count"])),
            "creature": lambda: w.creature_action(agent, int(a["x"]), int(a["y"]), a["action"], a.get("name")),
            "trade": lambda: w.trade(agent, int(a["offer"]) if a.get("offer") is not None else None),
            "give": lambda: w.give(agent, a["to"], a["item"], int(a.get("count", 1))),
            "say": lambda: w.say(agent, a["text"]),
            "listen": lambda: w.listen(agent),
            "ask_human": lambda: _ask_human(w, agent, a),
            "check_inbox": lambda: w.check_inbox(agent),
            "name_place": lambda: w.name_place(agent, a["name"], a.get("note", "")),
            "landmarks": lambda: w.landmarks_list(),
            "journal": lambda: w.journal(agent, a.get("entry"), int(a.get("last", 20))),
        }
        return True, handlers[tool]()
    except ActionError as e:
        return False, str(e)
    except (KeyError, ValueError, TypeError, AttributeError) as e:
        return False, f"Bad arguments for {tool}: {e!r}"

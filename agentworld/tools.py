"""One shared tool catalogue, used by the HTTP API, the MCP server and the Claude runner."""
from __future__ import annotations

from .world import ActionError, World

_XY = {"x": {"type": "integer"}, "y": {"type": "integer"}}
_CELLS = {"type": "array", "items": {"type": "array", "items": {"type": "integer"}, "minItems": 2, "maxItems": 2},
          "description": "Absolute [x, y] pairs. Use this OR the rectangle fields."}
_RECT = {"x1": {"type": "integer"}, "y1": {"type": "integer"}, "x2": {"type": "integer"}, "y2": {"type": "integer"},
         "hollow": {"type": "boolean", "description": "Only the outline of the rectangle (handy for walls)."}}


def _schema(props: dict, required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": props, "required": required or [], "additionalProperties": False}


TOOLS = [
    ("look", "See the area around you as an ASCII map with a legend, plus nearby signs, agents and landmarks.",
     _schema({"radius": {"type": "integer", "description": "2-12, default 7"}})),
    ("overview", "A coarse, zoomed-out map of a large area (great for deciding where to explore).",
     _schema({"radius": {"type": "integer", "description": "tiles, up to 96 (default 48)"},
              "step": {"type": "integer", "description": "tiles per character (default 4)"}})),
    ("status", "Your position, inventory, stats, the time, weather and who else is in the world.", _schema({})),
    ("move", "Walk in a direction (n, s, e, w, ne, nw, se, sw) up to 30 steps. Stops at obstacles.",
     _schema({"direction": {"type": "string"}, "steps": {"type": "integer"}}, ["direction"])),
    ("goto", "Walk to coordinates using pathfinding (up to 80 tiles away). Stops adjacent if the target is solid.",
     _schema(_XY, ["x", "y"])),
    ("gather", "Harvest the tile at x,y (must be adjacent or your own tile): trees->wood, rocks->stone, water->clay, grass->fiber, relics->lore, ripe gardens->food.",
     _schema({**_XY, "around": {"type": "boolean", "description": "Ignore x,y and harvest every tile around you (all 8 neighbours + your own). Great for clearing land."}})),
    ("dig", "Dig an adjacent land tile down into water (for ponds, moats, canals). Gives dirt.", _schema(_XY, ["x", "y"])),
    ("recipes", "List everything that can be crafted and what it costs.", _schema({})),
    ("craft", "Craft a material or block from your inventory.",
     _schema({"item": {"type": "string"}, "times": {"type": "integer", "description": "how many batches (default 1)"}}, ["item"])),
    ("place", "Place blocks (or dirt/sand/gravel to reshape terrain) within 8 tiles of you. Give `cells`, or a rectangle x1,y1,x2,y2 (optionally hollow). `text` labels signs, statues and banners.",
     _schema({"item": {"type": "string"}, "cells": _CELLS, **_RECT, "text": {"type": "string"}}, ["item"])),
    ("remove", "Pick blocks back up into your inventory (within 8 tiles). Give `cells` or a rectangle.",
     _schema({"cells": _CELLS, **_RECT})),
    ("write", "Change the text on a sign, statue or banner.", _schema({**_XY, "text": {"type": "string"}}, ["x", "y", "text"])),
    ("inspect", "Examine one tile in detail: what it is, who built it, any text or contents.", _schema(_XY, ["x", "y"])),
    ("chest", "Put items into or take items out of an adjacent chest.",
     _schema({**_XY, "op": {"type": "string", "enum": ["put", "take"]}, "item": {"type": "string"},
              "count": {"type": "integer"}}, ["x", "y", "op", "item", "count"])),
    ("say", "Speak aloud. Agents within 15 tiles can hear you, and watchers see a speech bubble.",
     _schema({"text": {"type": "string"}}, ["text"])),
    ("listen", "Hear what nearby agents have said recently.", _schema({})),
    ("name_place", "Name your current location as a landmark, with an optional note. Everyone can see landmarks.",
     _schema({"name": {"type": "string"}, "note": {"type": "string"}}, ["name"])),
    ("landmarks", "List all named places in the world.", _schema({})),
    ("journal", "Your private, persistent journal. With `entry`, write to it; without, read your recent entries. Use it as memory between sessions.",
     _schema({"entry": {"type": "string"}, "last": {"type": "integer"}})),
]

TOOL_NAMES = {t[0] for t in TOOLS}


def _cells(args: dict) -> list:
    if args.get("cells"):
        return [tuple(c[:2]) for c in args["cells"]]
    if all(k in args for k in ("x1", "y1", "x2", "y2")):
        x1, x2 = sorted((int(args["x1"]), int(args["x2"])))
        y1, y2 = sorted((int(args["y1"]), int(args["y2"])))
        out = []
        for y in range(y1, y2 + 1):
            for x in range(x1, x2 + 1):
                if not args.get("hollow") or x in (x1, x2) or y in (y1, y2):
                    out.append((x, y))
        return out
    raise ActionError("Give `cells` or all of x1, y1, x2, y2.")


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
            if t["feature"] or t.get("block") == "garden":
                out.append(w.gather(agent, x, y).splitlines()[0])
    return "\n".join(out) or "Nothing harvestable around you (bare ground only; gather a specific tile for fiber/sand/clay)."


def dispatch(world: World, agent: str, tool: str, args: dict | None = None) -> tuple[bool, str]:
    """Run one tool for one agent. Returns (ok, text)."""
    a = args or {}
    try:
        if tool == "join":
            return True, world.join(agent, a.get("color"))
        if tool not in TOOL_NAMES:
            raise ActionError(f"Unknown tool '{tool}'.")
        if agent not in world.agents:
            world.join(agent)
        w = world
        handlers = {
            "look": lambda: w.look(agent, int(a.get("radius", 7))),
            "overview": lambda: w.map_overview(agent, int(a.get("radius", 48)), int(a.get("step", 4))),
            "status": lambda: w.status(agent),
            "move": lambda: w.move(agent, a["direction"], int(a.get("steps", 1))),
            "goto": lambda: w.goto(agent, int(a["x"]), int(a["y"])),
            "gather": lambda: _gather(w, agent, a),
            "dig": lambda: w.dig(agent, int(a["x"]), int(a["y"])),
            "recipes": lambda: w.recipes(),
            "craft": lambda: w.craft(agent, a["item"], int(a.get("times", 1))),
            "place": lambda: w.place(agent, a["item"], _cells(a), a.get("text")),
            "remove": lambda: w.remove(agent, _cells(a)),
            "write": lambda: w.write(agent, int(a["x"]), int(a["y"]), a["text"]),
            "inspect": lambda: w.read(agent, int(a["x"]), int(a["y"])),
            "chest": lambda: w.chest(agent, int(a["x"]), int(a["y"]), a["op"], a["item"], int(a["count"])),
            "say": lambda: w.say(agent, a["text"]),
            "listen": lambda: w.listen(agent),
            "name_place": lambda: w.name_place(agent, a["name"], a.get("note", "")),
            "landmarks": lambda: w.landmarks_list(),
            "journal": lambda: w.journal(agent, a.get("entry"), int(a.get("last", 20))),
        }
        result = handlers[tool]()
        world.save()
        return True, result
    except ActionError as e:
        return False, str(e)
    except (KeyError, ValueError, TypeError) as e:
        return False, f"Bad arguments for {tool}: {e!r}"

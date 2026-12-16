"""Wishes, letters and the browsing log: how residents reach beyond the world.

A *wish* is a resident's proposal for a brand-new thing. The Watcher approves it (optionally
tweaking it) in the viewer, and it becomes a real, craftable, placeable block.
"""
from __future__ import annotations

import re
import time

from . import catalog
from .catalog import BLOCKS, CREATURES, FEATURES, GROUNDS, ITEM_INFO, MATERIALS
from .errors import ActionError

MAX_PENDING_WISHES = 5
DAY_SECONDS = 86400


def _fmt(d: dict) -> str:
    return ", ".join(f"{v} {k}" for k, v in sorted(d.items()))


class WishMixin:
    # -------------------------------------------------------------- validation
    def _clean_spec(self, spec: dict, *, new_name: bool = True) -> dict:
        name = re.sub(r"[\s\-]+", "_", str(spec.get("name", "")).strip().lower())
        if not re.fullmatch(r"[a-z][a-z0-9_]{1,23}", name):
            raise ActionError("A wish needs a short name: 2-24 letters, digits or underscores, like 'windmill' or 'rope_swing'.")
        taken = set(BLOCKS) | set(MATERIALS) | set(ITEM_INFO) | set(FEATURES) | set(GROUNDS) | set(CREATURES) | catalog.RESERVED_NAMES
        if new_name and name in taken:
            raise ActionError(f"'{name}' already exists in the world. Check `recipes` (or ask_world) and wish for something new.")
        desc = str(spec.get("description", "")).strip()
        if len(desc) < 4:
            raise ActionError("Describe what you're wishing for (a sentence is plenty).")
        recipe = spec.get("ingredients") or {}
        if not isinstance(recipe, dict) or not recipe:
            raise ActionError("Say what it should be made of, e.g. ingredients={\"plank\": 4, \"rope\": 1}.")
        known = catalog.known_items()
        clean = {}
        for k, v in recipe.items():
            k = str(k).strip().lower().replace(" ", "_")
            if k not in known:
                raise ActionError(f"'{k}' isn't a known item. Ingredients must be things that exist (see `recipes`).")
            clean[k] = max(1, min(20, int(v)))
        if len(clean) > 6:
            raise ActionError("Keep it to at most 6 different ingredients.")
        color = str(spec.get("color") or "#b08d57").strip()
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
            color = "#b08d57"
        symbol = str(spec.get("symbol") or "").strip()[:4]
        return {"name": name, "desc": desc[:200], "why": str(spec.get("why", "")).strip()[:600], "recipe": clean,
                "makes": max(1, min(4, int(spec.get("makes", 1) or 1))), "solid": bool(spec.get("solid", True)),
                "glows": bool(spec.get("glows", False)), "color": color, "symbol": symbol,
                "use_text": str(spec.get("use_text", "")).strip()[:300]}

    # -------------------------------------------------------------- wishes
    def make_wish(self, agent: str, spec: dict) -> dict:
        with self.lock:
            self._agent(agent)
            pending = [q for q in self.questions if q["agent"] == agent and q["kind"] == "wish" and not q["answer"]]
            if len(pending) >= MAX_PENDING_WISHES:
                raise ActionError(f"You already have {len(pending)} wishes waiting for the Watcher. Give them time.")
            s = self._clean_spec(spec)
            if any(q["kind"] == "wish" and not q["answer"] and q["spec"]["name"] == s["name"] for q in self.questions):
                raise ActionError(f"A wish for '{s['name']}' is already waiting.")
            q = {"id": self.new_id(), "agent": agent, "kind": "wish", "time": time.time(), "tick": self.tick,
                 "text": f"I wish for a {s['name'].replace('_', ' ')}: {s['desc']}", "spec": s, "answer": None,
                 "delivered": True}
            self.questions.append(q)
            self.log(agent, "wish", f"{agent} made a wish: a {s['name'].replace('_', ' ')}")
            self.dirty = True
            return q

    def decide_wish(self, wid: int, approve: bool, reply: str = "", by: str = "The Watcher", edits: dict | None = None) -> str:
        with self.lock:
            q = next((q for q in self.questions if q["id"] == wid and q["kind"] == "wish"), None)
            if not q:
                raise ActionError("No such wish.")
            if q["answer"]:
                raise ActionError("That wish was already decided.")
            reply = (reply or "").strip()[:2000]
            if approve:
                s = self._clean_spec({**q["spec"], "description": q["spec"]["desc"], "ingredients": q["spec"]["recipe"],
                                      **{k: v for k, v in (edits or {}).items() if k != "name"}})
                glyph = catalog.free_glyph()
                if not glyph:
                    raise ActionError("The world has run out of map symbols for new things.")
                self.custom_items[s["name"]] = {**s, "glyph": glyph, "by": q["agent"], "approved_by": by,
                                                "tick": self.tick, "time": time.time()}
                catalog.register_custom(self.custom_items)
                nice = s["name"].replace("_", " ")
                q["spec"] = s
                q["answer"] = f"✨ Approved: '{nice}' is now part of the world." + (f" {reply}" if reply else "")
                msg = (f"Your wish came true! A {nice} now exists in the world.\n"
                       f"Recipe: {_fmt(s['recipe'])} → {s['makes']} {s['name']}. Map symbol: '{glyph}'. "
                       f"Craft it with craft(item=\"{s['name']}\"), then place it.")
                self.log(by, "wish", f"{by} granted {q['agent']}'s wish: the {nice} now exists")
            else:
                q["answer"] = "Declined." + (f" {reply}" if reply else "")
                msg = f"The Watcher thought about your wish for a {q['spec']['name'].replace('_', ' ')} and said no, for now."
            if reply:
                msg += f"\n{by} says: \"{reply}\""
            q.update(answered_time=time.time(), answered_by=by)
            if q["agent"] in self.agents:
                self.agents[q["agent"]]["inbox"].append({"from": by, "text": msg, "time": time.time(), "read": False})
            self.dirty = True
            return msg

    def wishes_list(self, agent: str) -> str:
        with self.lock:
            mine = [q for q in self.questions if q["agent"] == agent and q["kind"] == "wish"]
            granted = [f"{k} (wished by {c['by']})" for k, c in self.custom_items.items()]
            out = []
            if granted:
                out.append("Things wished into being: " + ", ".join(granted))
            for q in mine[-10:]:
                out.append(f"- {q['spec']['name']}: " + (q["answer"] or "waiting for the Watcher"))
            return "\n".join(out) or "No wishes yet. Use `wish` to propose something new for the world."

    def use_custom(self, b: str) -> str | None:
        c = self.custom_items.get(b)
        if not c:
            return None
        return c.get("use_text") or f"The {b.replace('_', ' ')}: {c['desc']} (wished into being by {c['by']})."

    # -------------------------------------------------------------- letters & browsing logs
    def record_letter(self, agent: str, subject: str, text: str) -> dict:
        with self.lock:
            self._agent(agent)
            q = {"id": self.new_id(), "agent": agent, "kind": "email", "time": time.time(), "tick": self.tick,
                 "subject": subject[:160], "text": text[:6000], "answer": None, "delivered": True, "emailed": None}
            self.questions.append(q)
            self.log(agent, "letter", f"{agent} wrote the Watcher a letter: \"{subject[:80]}\"")
            self.dirty = True
            return q

    def emails_sent_today(self) -> int:
        now = time.time()
        return sum(1 for q in self.questions if q.get("emailed") and now - q["time"] < DAY_SECONDS)

    def pages_today(self, agent: str) -> int:
        now = time.time()
        return sum(1 for b in self.browse_log if b["agent"] == agent and now - b["time"] < DAY_SECONDS)

    def log_browse(self, agent: str, url: str, title: str) -> None:
        with self.lock:
            self.browse_log.append({"agent": agent, "url": url, "title": title[:160], "time": time.time(), "tick": self.tick})
            self.browse_log = self.browse_log[-500:]
            self.dirty = True

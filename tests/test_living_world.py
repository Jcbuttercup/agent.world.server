"""Tests for the v2 'living world': creatures, oracle, inbox, things the human leaves, portals, seasons, events."""
import threading, time
from agentworld.world import World
from agentworld.tools import dispatch
from agentworld.catalog import DAY_LENGTH, TAMEABLE


def setup():
    w = World(None, seed=42)
    A = lambda tool, **k: dispatch(w, "Wren", tool, k)
    H = lambda tool, **k: dispatch(w, "Jax", tool, k)
    assert A("join")[0] and H("join", human=True)[0]
    return w, A, H


def free_tiles(w, x, y, r=4):
    return [(x + dx, y + dy) for dx in range(-r, r + 1) for dy in range(-r, r + 1)
            if (dx, dy) != (0, 0) and w.walkable(x + dx, y + dy) and not w.tile(x + dx, y + dy)["feature"]
            and not any(a["x"] == x + dx and a["y"] == y + dy for a in w.agents.values())]


def stand_by(w, who, p):
    """Put an agent on a free tile next to p (gifts, stones and portals are solid)."""
    a = w.agents[who]
    a["x"], a["y"] = next(q for q in free_tiles(w, p[0], p[1], 1) if max(abs(q[0] - p[0]), abs(q[1] - p[1])) == 1)


def test_human_is_creative_agent_is_not():
    w, A, H = setup()
    assert w.agents["Jax"]["human"] and w.agents["Jax"]["creative"]
    assert not w.agents["Wren"]["creative"]


def test_oracle_understands_and_falls_back():
    w, A, H = setup()
    for q, needle in [("how do I make a telescope?", "telescope"),
                      ("tell me the legend", "legend"),
                      ("where am I", ""),
                      ("what is a fox?", "fox")]:
        ok, t = A("ask_world", question=q)
        assert ok and t.strip(), q
        assert needle.lower() in t.lower(), (q, t)
    ok, t = A("ask_world", question="blorp")
    assert ok and "?" in t  # fallback suggests questions


def test_creatures_spawn_and_can_be_tamed():
    w, A, H = setup()
    for _ in range(30): w.simulate()
    assert w.creatures, "living world should spawn creatures near people"
    c = next(c for c in w.creatures if c["kind"] in TAMEABLE)
    me = w.agents["Wren"]
    me["inventory"].update({"berries": 10, "seeds": 5, "fish": 3, "flower": 3, "crystal": 3, "star_shard": 3})
    me["x"], me["y"] = c["x"], c["y"]
    for _ in range(3):
        ok, t = A("creature", x=c["x"], y=c["y"], action="feed"); assert ok, t
    assert c.get("tame_by") == "Wren"
    ok, t = A("creature", x=c["x"], y=c["y"], action="name", name="Pemberton"); assert ok, t
    assert c.get("name") == "Pemberton"


def test_gift_riddle_and_treasure_from_the_human():
    w, A, H = setup()
    wren = w.agents["Wren"]
    spots = free_tiles(w, wren["x"], wren["y"])
    g, r, t = spots[0], spots[1], spots[2]
    assert "Placed 1" in H("place", item="gift", cells=[g], text="Welcome!", contents={"crystal": 2})[1]
    assert "Placed 1" in H("place", item="riddle_stone", cells=[r], text="What has keys but can't open locks?",
                           answer="piano", contents={"star_shard": 1})[1]
    assert "Buried" in H("place", item="treasure", cells=[t], contents={"compass": 1})[1]

    stand_by(w, "Wren", g); ok, txt = A("use", x=g[0], y=g[1])
    assert ok and wren["inventory"].get("crystal", 0) >= 2, txt

    stand_by(w, "Wren", r)
    A("use", x=r[0], y=r[1], answer="a door")
    assert not wren["inventory"].get("star_shard"), "wrong answer must not pay out"
    ok, txt = A("use", x=r[0], y=r[1], answer="A Piano!")
    assert ok and wren["inventory"].get("star_shard", 0) >= 1, txt

    # the hidden treasure is not visible to the agent's look, but digging finds it
    A("goto", x=t[0], y=t[1]); ok, txt = A("dig", x=t[0], y=t[1])
    assert ok and wren["inventory"].get("compass", 0) >= 1, txt


def test_ask_human_waits_for_answer():
    w, A, H = setup()
    def answer():
        for _ in range(50):
            if w.questions: break
            time.sleep(0.05)
        time.sleep(0.2)
        w.answer_question(w.questions[-1]["id"], "A lighthouse!")
    threading.Thread(target=answer).start()
    ok, t = A("ask_human", question="What should I build?", wait_seconds=5)
    assert ok and "lighthouse" in t.lower(), t


def test_async_question_and_messages_reach_inbox():
    w, A, H = setup()
    ok, _ = A("ask_human", question="Do you like rabbits?")
    assert ok
    w.answer_question(w.questions[-1]["id"], "Very much.")
    w.send_message("Wren", "Good morning!")
    assert w.unread_count("Wren") >= 1
    ok, t = A("check_inbox")
    assert "Very much" in t and "Good morning" in t, t
    assert w.unread_count("Wren") == 0


def test_portals_link_by_name():
    w, A, H = setup()
    wren = w.agents["Wren"]; wren["creative"] = True
    a, b = free_tiles(w, wren["x"], wren["y"])[:2]
    assert "Placed 1" in A("place", item="portal", cells=[a], text="home")[1]
    assert "Placed 1" in A("place", item="portal", cells=[b], text="home")[1]
    stand_by(w, "Wren", b)
    ok, t = A("use", x=b[0], y=b[1]); assert ok, t
    assert abs(wren["x"] - a[0]) <= 1 and abs(wren["y"] - a[1]) <= 1


def test_seasons_freeze_and_thaw():
    w, A, H = setup()
    w.tick = DAY_LENGTH * 18 + 10; w.simulate()
    assert w.season() == "winter"
    w.tick = DAY_LENGTH * 24 + 10; w.simulate()
    assert w.season() == "spring"


def test_events_make_news():
    w, A, H = setup()
    w.tick = DAY_LENGTH + 200
    for s in range(1, 40):
        w.last_event_slot = 0; w._roll_event(s, w.time_info())
    assert any(e["kind"] == "world" for e in w.events)


def test_save_and_reload_keeps_living_state(tmp_path):
    p = str(tmp_path / "w.json")
    w = World(p, seed=7)
    dispatch(w, "Wren", "join", {}); dispatch(w, "Jax", "join", {"human": True})
    dispatch(w, "Wren", "ask_human", {"question": "hello?"})
    for _ in range(10): w.simulate()
    w.save()
    w2 = World(p)
    assert w2.questions and w2.questions[-1]["text"] == "hello?"
    assert w2.agents["Jax"]["human"]

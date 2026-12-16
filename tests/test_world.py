import os, tempfile
from agentworld.world import World
from agentworld.tools import dispatch

def act(w, tool, **args):
    ok, text = dispatch(w, "Tester", tool, args)
    return ok, text

def test_full_loop():
    path = os.path.join(tempfile.mkdtemp(), "w.json")
    w = World(path, seed=1234)
    ok, t = act(w, "join"); assert ok and "@" in t
    assert act(w, "look", radius=5)[0]
    assert act(w, "overview")[0]
    # walk around, harvest whatever trees are near
    a = w.agents["Tester"]
    found = None
    for r in range(1, 40):
        for dx in range(-r, r + 1):
            for dy in range(-r, r + 1):
                if w.tile(a["x"] + dx, a["y"] + dy)["feature"] in ("tree", "pine"):
                    found = (a["x"] + dx, a["y"] + dy); break
            if found: break
        if found: break
    assert found, "no tree near spawn"
    ok, t = act(w, "goto", x=found[0], y=found[1]); assert ok, t
    ok, t = act(w, "gather", x=found[0], y=found[1]); assert ok and "wood" in t, t
    ok, t = act(w, "craft", item="plank", times=1); assert ok, t
    ok, t = act(w, "craft", item="sign"); assert ok, t
    x, y = a["x"] + 2, a["y"]
    ok, t = act(w, "place", item="sign", cells=[[x, y]], text="hello world")
    assert ok and "Placed 1" in t, t
    assert "hello world" in act(w, "inspect", x=x, y=y)[1]
    assert "hello world" in act(w, "look")[1]
    ok, t = act(w, "remove", x1=x, y1=y, x2=x, y2=y); assert "Removed 1" in t
    ok, t = act(w, "craft", item="unobtainium"); assert not ok
    assert act(w, "journal", entry="I built and unbuilt a sign.")[0]
    assert "sign" in act(w, "journal")[1]
    assert act(w, "name_place", name="First Grove")[0]
    assert act(w, "say", text="hi")[0]
    # persistence
    w.save()
    w2 = World(path)
    assert w2.agents["Tester"]["journal"] and "First Grove" in w2.landmarks
    assert w2.seed == 1234

def test_creative_building_and_terraform():
    w = World(None, seed=7, creative=True)
    act(w, "join")
    a = w.agents["Tester"]
    ok, t = act(w, "place", item="stone_wall", x1=a["x"]+2, y1=a["y"]+2, x2=a["x"]+6, y2=a["y"]+6, hollow=True)
    assert ok and "Placed" in t, t
    # find water and fill it
    for r in range(1, 60):
        cells = [(a["x"]+dx, a["y"]+dy) for dx in range(-r, r+1) for dy in range(-r, r+1)]
        wet = [c for c in cells if w.tile(*c)["ground"] == "water"]
        if wet: break
    if wet:
        wx, wy = wet[0]
        act(w, "goto", x=wx, y=wy)
        ok, t = act(w, "place", item="dirt", cells=[[wx, wy]]); assert ok and "Placed 1" in t, t
        assert w.tile(wx, wy)["ground"] == "dirt"

def test_regrowth_and_generation_is_deterministic():
    a, b = World(None, seed=99), World(None, seed=99)
    assert all(a.tile(x, y) == b.tile(x, y) for x in range(-20, 20) for y in range(-20, 20))

def _near(w, a, feat):
    for r in range(1, 40):
        for dx in range(-r, r + 1):
            for dy in range(-r, r + 1):
                if w.tile(a["x"] + dx, a["y"] + dy)["feature"] == feat:
                    return a["x"] + dx, a["y"] + dy

def test_regrowth_respects_buildings_and_agents():
    w = World(None, seed=1234, creative=True)
    act(w, "join"); a = w.agents["Tester"]
    tx, ty = _near(w, a, "tree")
    act(w, "goto", x=tx, y=ty); act(w, "gather", x=tx, y=ty)
    act(w, "place", item="floor", cells=[[tx, ty]])
    w.tick += 10_000
    assert w.tile(tx, ty)["feature"] is None and w.tile(tx, ty)["block"] == "floor"
    act(w, "remove", cells=[[tx, ty]])
    w.tick += 10_000
    assert w.tile(tx, ty)["feature"] is None   # building cancelled the regrowth for good
    # an empty harvested tile does regrow
    tx, ty = _near(w, a, "tree")
    act(w, "goto", x=tx, y=ty); act(w, "gather", x=tx, y=ty)
    w.tick += 10_000
    assert w.tile(tx, ty)["feature"] == "tree"

def test_clock_phases():
    w = World(None, seed=1)
    seen = {}
    for t in range(240):
        w.tick = t; ti = w.time_info(); seen[ti["hour"]] = ti["phase"]
    assert seen[6] == "dawn" and seen[12] == "day" and seen[19] == "dusk" and seen[2] == "night"

def test_gather_around():
    w = World(None, seed=42)
    act(w, "join")
    ok, t = act(w, "gather", around=True)
    assert ok and "wood" in t, t

def test_furniture_on_floor():
    w = World(None, seed=42, creative=True)
    act(w, "join"); a = w.agents["Tester"]
    act(w, "gather", around=True)
    x, y = a["x"] + 1, a["y"]
    if w.tile(x, y)["feature"]: return
    assert "Placed 1" in act(w, "place", item="floor", cells=[[x, y]])[1]
    assert "Placed 1" in act(w, "place", item="table", cells=[[x, y]])[1]
    assert "Placed 0" in act(w, "place", item="bed", cells=[[x, y]])[1]
    act(w, "remove", cells=[[x, y]])
    assert w.tile(x, y)["block"] == "floor"

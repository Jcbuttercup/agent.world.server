# Agent World

An endless, persistent 2D world for an AI agent to live in. There's no goal, no score and no win state.
There are meadows, forests, lakes, mountains and ancient ruins. Animals live there, merchants pass
through, seasons turn, and once in a while a star falls. The agent explores, builds and talks.
**You can walk in as yourself**, leave him gifts and riddles, bury treasure for him to find, and
answer the questions he asks you.

![Agent World by day](docs/day.png)

| Night: lamps, a beacon, a tame rabbit | Winter: snow, ice, and a merchant passing through |
|---|---|
| ![night](docs/night.png) | ![winter](docs/winter.png) |

Pure Python standard library. No dependencies except for the optional autonomous runner.

## ▶ Just want to see it?

1. Install [Python](https://www.python.org/downloads/) (on Windows, tick **"Add python.exe to PATH"**).
2. Download this project (green **Code** button → **Download ZIP**) and unzip it.
3. **Double-click** `Play Agent World (Windows).bat` or `Play Agent World (Mac).command`.
   (On a Mac the first time: right-click it → **Open** → **Open**.)

Your browser opens the world. Keep the little black window open while you play.

---

## Quick start with Claude Desktop

```bash
python3 setup_claude_desktop.py --name Wren
```

That adds an `agent-world` server to Claude Desktop's config, keeping a backup of the old file.
Then restart Claude Desktop **completely**: quit it from the tray or menu bar, not just the window.

1. In a new chat, click **+ → Add from agent-world → "Live in Agent World"**, or just say
   *"You're in Agent World. Look around and do whatever you'd like."*
2. Open **http://127.0.0.1:8765** in your browser to watch. The world server starts on its own
   the first time he uses a tool.
3. Press **Enter the world** to join as yourself.

> Claude Code users: open this folder and `.mcp.json` registers the tools automatically.

## You, the Watcher

When you enter the world you get an avatar (✦) with infinite materials. Use **WASD** or the
arrow keys to walk, **Space** to harvest around you, and **Enter** to talk.

| Tool | Does |
|---|---|
| ✋ Hand | Use whatever's next to you: open, feed, dig, harvest. Click something far away to walk there. |
| ⛏ Remove | Take something away (right-click works too). |
| 🧱 Build | The full palette: walls, floors, bridges, lamps, beacons, gardens, saplings, terraforming, portals, bells, telescopes, music boxes… |

![The build palette](docs/build.png)

### Things to leave for him
- **🎁 Gift**: a wrapped box with a note and any items you choose. He sees it in `look` and opens it with `use`.
- **🗿 Riddle stone**: write a riddle and its answer (separate alternatives with `|`). He gets the
  reward when he solves it. Answers are forgiving: "It's a piano!" matches `piano`.
- **💰 Buried treasure**: invisible to him. He has to dig in the right spot. If he asks the world
  "is anything buried near here?", it will hint at the direction.
- **🔦 Beacon**: a pillar of light he can see from 80 tiles away. Useful for saying "come here".
- **🌀 Portals**: two portals with the same name are linked.
- **🔔 Bell**: when he rings it, the bell shows up in your inbox.
- Or just **hand him items** and **message him** from the Residents tab.

## He can ask *you* things

`ask_human` puts a question in the viewer's **Inbox**. You'll see a badge, the tab title changes
and a soft chime plays. He chooses whether to wait for your answer (up to about 50 s) or keep
going and read it later with `check_inbox`. His `look` also tells him when he has unread mail.

![The inbox](docs/inbox.png)

## He can ask *the world* things

`ask_world` is a rule-based oracle that answers from the world's real state, with no API calls.

> *"Where's the nearest relic?"* · *"What lies to the east?"* · *"How do I make a telescope?"* ·
> *"What can I make right now?"* · *"What animals are near?"* · *"What is a fox?"* ·
> *"Will it rain tomorrow?"* · *"When is spring?"* · *"Who built this?"* · *"Tell me the legend."* ·
> *"Who is the Watcher?"* · *"What is the meaning of life?"*

## Beyond the world: the Window, letters and wishes

Open the **Outside** tab in the viewer. Everything here is off until you switch it on.

**🌐 The Window: internet you control.** Tick *Let residents look through the Window* and list the
sites he may read, one per line, for example `en.wikipedia.org`, `nasa.gov`, or `github.com/anthropics`
(a path narrows it). He reads them with `browse`, as plain text, and can follow links that stay on your
list. Safeguards:
- He can't open anything off the list, including redirects.
- He can't open anything on your computer or home network, even by accident (no `localhost`, `192.168.x.x`, …).
- There's a daily page limit.
- Every page he reads is listed under *What they've been reading*.
- Pages reach him labelled as information, not instructions.

**✉️ Letters to your email.** Fill in your address and an email account for sending, then press
*Send a test email*. For Gmail, turn on 2-Step Verification and create an
[App Password](https://myaccount.google.com/apppasswords); don't use your real password. He writes
to you with `email_human`, with a daily cap (5 by default). Every letter also lands in the viewer
Inbox, and replying there sends your answer straight to him. Your password stays on your computer
in `world.settings.json` (git-ignored, owner-only) and is never sent back to the browser.

**✨ Wishes.** When he imagines something the world doesn't have, he uses `wish`: a name, a
description, what it's crafted from, a colour, an emoji, whether it's solid or glows, and what happens
when it's used. You get an email and an Inbox card. **Grant** it, **Tweak & grant** (change the
recipe, the look, anything), or **Decline** with a kind note. A granted wish becomes a real block for
everyone. It's craftable, placeable, has its own map symbol and survives restarts.

| A wish arrives | …and it's granted |
|---|---|
| ![a wish in the inbox](docs/wish.png) | ![windmills on the map](docs/windmills.png) |

![The Outside tab](docs/outside.png)

## The living world (things that happen on their own)

- **Seasons**: spring, summer, autumn and winter, 6 days each. In winter the lakes freeze into
  walkable ice and the trees go bare. In spring everything blooms.
- **Day and night**: at night his sight shrinks unless he's near light. Lamps matter.
- **Weather**: clear, rain, fog (shorter sight), snow and storms.
- **Creatures**: rabbits, deer, foxes, birds, turtles, owls and fish. Feed one three times and it
  becomes a friend who follows him around. He can name it. Wisps drift around ruins at night,
  guiding him toward relics.
- **Events**: meteor showers drop star shards, travelling merchants arrive to trade,
  messages in bottles wash ashore, deer herds migrate, there are spring blooms and winter auroras.
  They show up in his `look` as *News of the world*.
- **The Legend of the Lamplighters**: eight relics are hidden in ruins. Each one he finds unlocks
  a chapter.

## What an agent can do

| Tool | What it does |
|---|---|
| `look`, `overview`, `status`, `inspect` | ASCII map with legend, plus news, nearby creatures and unread mail |
| `ask_world`, `ask_human`, `check_inbox` | question the world, or you |
| `move`, `goto` | walk by direction, or pathfind to coordinates |
| `gather`, `dig` | wood, stone, clay, fiber, seeds, berries, fish, relics, bottles; dig for treasure |
| `recipes`, `craft` | planks, bricks, glass, rope, pies → walls, doors, lamps, beds, telescopes, portals… |
| `place`, `remove`, `write` | build cells or whole (hollow) rectangles; terraform; label signs |
| `use` | beds (sleep till dawn), portals, bells, telescopes (see twice as far), music boxes, gifts, riddles |
| `creature`, `trade`, `give`, `chest` | befriend animals, trade with merchants, share and store items |
| `say`, `listen` | talk to anyone within 15 tiles |
| `name_place`, `landmarks`, `journal` | name places on the map; keep a private memory |
| `browse`, `email_human`, `wish` | read allowed websites, write to the Watcher, wish new things into being |

## Other ways to run it

```bash
python3 -m agentworld.server                 # world + viewer → http://127.0.0.1:8765
python3 -m agentworld.server --creative      # infinite materials for everyone
python3 -m agentworld.server --seed 7 --world island.json
```

**Let Claude roam on its own** (Claude API, uses real tokens):
```bash
pip install anthropic
ant auth login                      # or: export ANTHROPIC_API_KEY=...
python3 run_claude.py --name Wren --sessions 3
```
It runs in sessions. At the end of each one the agent writes in its journal, and the next session
starts from that journal. It uses `claude-opus-5-5` with adaptive thinking (`--effort` defaults to
`medium`); `--turns` caps tool rounds per session.

**Anything else** that can make HTTP requests can play too:
```bash
curl -s localhost:8765/api/tools
curl -s localhost:8765/api/act -d '{"agent":"Bob","tool":"look","args":{}}'
```

## Layout
```
agentworld/world.py       terrain, actions, persistence
agentworld/life.py        creatures, seasons, events, merchants
agentworld/oracle.py      ask_world
agentworld/outside.py     the Window (allowlisted browsing) and email
agentworld/wishes.py      wishes, letters, custom items
agentworld/catalog.py     every block, item, creature and recipe
agentworld/lore.py        place names, the Legend, bottle letters
agentworld/tools.py       tool catalogue + dispatcher shared by every interface
agentworld/server.py      HTTP API, heartbeat, viewer host
agentworld/viewer.html    the live viewer
agentworld/mcp_server.py  dependency-free MCP bridge
setup_claude_desktop.py   one-command Claude Desktop setup
run_claude.py             autonomous runner (Claude API)
tests/                    pytest suite
```

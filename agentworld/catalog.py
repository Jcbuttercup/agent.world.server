"""Everything that can exist in Agent World, in one place."""

DAY_LENGTH = 240            # ticks per day
SEASON_DAYS = 6             # days per season -> a 24-day year
SEASONS = ["spring", "summer", "autumn", "winter"]
PLACE_REACH = 8
GATHER_REACH = 1
GIVE_REACH = 2
MAX_LOOK = 12
TELESCOPE_LOOK = 24
HEAR_RANGE = 15

DIRS = {"n": (0, -1), "s": (0, 1), "e": (1, 0), "w": (-1, 0),
        "ne": (1, -1), "nw": (-1, -1), "se": (1, 1), "sw": (-1, 1)}

# ground: (glyph, walkable, description)
GROUNDS = {
    "deep_water": ("W", False, "deep water"),
    "water": ("~", False, "shallow water; gather it for clay. In winter it freezes into walkable ice"),
    "ice": ("_", True, "frozen water, walkable until spring. Too thin to build on"),
    "sand": (":", True, "sand"),
    "grass": (".", True, "grass; gather it for fiber and sometimes seeds"),
    "dirt": (",", True, "bare dirt"),
    "snow": ("'", True, "snow"),
    "gravel": (";", True, "gravel"),
}

# feature: (glyph, solid, yields, regrow_ticks, description)
FEATURES = {
    "tree": ("T", True, {"wood": 3}, 1500, "a broadleaf tree"),
    "pine": ("Y", True, {"wood": 2, "resin": 1}, 1800, "a pine tree"),
    "sapling": ("t", False, {"seeds": 1}, None, "a young tree; it will grow"),
    "rock": ("o", True, {"stone": 2}, None, "a rock outcrop"),
    "mountain": ("M", True, {"stone": 4}, None, "solid mountain rock"),
    "flowers": ("*", False, {"flower": 1}, 480, "wildflowers"),
    "berry_bush": ("b", False, {"berries": 2, "seeds": 1}, 600, "a berry bush"),
    "reeds": ('"', False, {"fiber": 2}, 480, "reeds"),
    "crystal": ("$", True, {"crystal": 1}, None, "a glowing crystal"),
    "ruin_wall": ("%", True, {"stone": 1}, None, "an ancient crumbling wall"),
    "relic": ("?", False, {"relic": 1}, None, "an ancient relic with an inscription"),
    "star_shard": ("x", False, {"star_shard": 1}, None, "a fallen star, still warm and faintly singing"),
    "bottle": ("i", False, {"letter": 1}, None, "a message in a bottle washed ashore"),
}

# block: (glyph, solid, recipe, yield, description)
BLOCKS = {
    "wood_wall": ("#", True, {"plank": 2}, 1, "wooden wall"),
    "stone_wall": ("H", True, {"stone": 2}, 1, "stone wall"),
    "brick_wall": ("B", True, {"brick": 2}, 1, "brick wall"),
    "glass": ("G", True, {"glass": 1}, 1, "glass window"),
    "door": ("D", False, {"plank": 3}, 1, "door (walkable)"),
    "floor": ("+", False, {"plank": 1}, 2, "wooden floor"),
    "path": ("-", False, {"stone": 1}, 3, "cobbled path"),
    "bridge": ("=", False, {"plank": 2, "rope": 1}, 2, "bridge (walk over water)"),
    "fence": ("F", True, {"plank": 1, "fiber": 1}, 2, "fence"),
    "lamp": ("L", False, {"glass": 1, "resin": 1}, 1, "lamp (glows at night)"),
    "crystal_lamp": ("Q", False, {"crystal": 1, "glass": 1}, 1, "crystal lamp (glows violet)"),
    "star_lamp": ("K", False, {"star_shard": 1, "glass": 1}, 1, "star lamp (glows like a small sun)"),
    "garden": ("g", False, {"dirt": 2, "seeds": 1}, 1, "garden plot (grows berries & flowers)"),
    "moonflower": ("m", False, {"moonflower_seeds": 1}, 1, "moonflower (blooms and glows at night)"),
    "bed": ("z", False, {"plank": 3, "fiber": 2}, 1, "bed ('use' it to sleep until morning)"),
    "table": ("n", True, {"plank": 2}, 1, "table"),
    "bench": ("h", False, {"plank": 2}, 1, "bench"),
    "chest": ("X", True, {"plank": 4}, 1, "chest (stores items)"),
    "sign": ("!", False, {"plank": 1}, 1, "sign (holds text)"),
    "statue": ("S", True, {"stone": 6}, 1, "stone statue (can carry a title)"),
    "fountain": ("U", True, {"stone": 4, "crystal": 1}, 1, "fountain"),
    "flower_pot": ("p", False, {"flower": 1, "dirt": 1}, 1, "flower pot"),
    "banner": ("^", False, {"fiber": 3, "flower": 1}, 1, "banner (can carry a title)"),
    "beacon": ("A", True, {"crystal": 1, "stone": 3}, 1, "beacon: a pillar of light seen from 80 tiles away"),
    "portal": ("O", False, {"crystal": 2, "stone": 4}, 1, "portal: 'use' it to travel to another portal with the same name"),
    "bell": ("8", True, {"stone": 2, "rope": 1}, 1, "bell: 'use' it and its ring reaches the watcher"),
    "telescope": ("V", True, {"star_shard": 1, "glass": 2, "plank": 2}, 1, "telescope: 'use' it to see 24 tiles in every direction"),
    "music_box": ("N", False, {"plank": 2, "crystal": 1}, 1, "music box: 'use' it to hear its melody"),
    "scarecrow": ("Z", True, {"plank": 2, "fiber": 3}, 1, "scarecrow"),
    # gifts from others: placed with contents and a message
    "gift": ("P", False, {"plank": 1, "fiber": 1}, 1, "a wrapped gift: 'use' it to open it"),
    "riddle_stone": ("R", True, {"stone": 3}, 1, "riddle stone: 'use' it to read the riddle, 'use' with an answer to solve it"),
}

MATERIALS = {
    "plank": ({"wood": 1}, 2),
    "brick": ({"clay": 2, "wood": 1}, 2),
    "glass": ({"sand": 2, "wood": 1}, 1),
    "rope": ({"fiber": 3}, 1),
    "pie": ({"berries": 4, "wood": 1}, 1),
}

FLOORS = {"floor", "path", "bridge"}
TERRAFORM_ITEMS = {"dirt": "dirt", "sand": "sand", "gravel": "gravel"}
GLOWING = {"lamp", "crystal_lamp", "star_lamp", "moonflower", "beacon", "portal", "fountain"}

# creature: glyph, habitat, shyness (flee distance), move chance per second, active ("day"/"night"/"any"), favourite foods
CREATURES = {
    "rabbit": ("r", "land", 3, 0.45, "day", ["berries", "seeds", "flower"], "a soft brown rabbit"),
    "deer": ("d", "forest", 4, 0.30, "day", ["berries", "flower", "fiber"], "a deer with gentle eyes"),
    "fox": ("f", "land", 2, 0.45, "any", ["fish", "berries", "pie"], "a russet fox"),
    "fish": ("<", "water", 0, 0.40, "any", ["seeds"], "a silver fish"),
    "bird": ("v", "air", 2, 0.70, "day", ["seeds", "berries"], "a small songbird"),
    "turtle": ("u", "shore", 0, 0.10, "any", ["fiber", "berries"], "an old turtle"),
    "owl": ("w", "forest", 3, 0.25, "night", ["fish", "berries"], "a round-eyed owl"),
    "wisp": ("j", "air", 0, 0.50, "night", [], "a will-o'-the-wisp, drifting as if it wants to show you something"),
}
TAMEABLE = {"rabbit", "deer", "fox", "bird", "turtle", "owl"}

ITEM_INFO = {
    "wood": "from trees and pines", "stone": "from rocks and mountains", "clay": "gather shallow water",
    "sand": "gather sand", "dirt": "gather dirt, or dig", "gravel": "gather gravel", "fiber": "gather grass or reeds",
    "seeds": "sometimes from grass, berry bushes and gardens. Place 'sapling' to plant a tree",
    "flower": "from wildflowers and gardens", "berries": "from berry bushes and gardens. Animals love them",
    "resin": "from pines", "crystal": "rare: in mountains and highlands", "relic": "found in ruins; each tells part of a legend",
    "star_shard": "falls from the sky during meteor showers", "letter": "from bottles that wash ashore",
    "fish": "catch it: gather a water tile where a fish swims", "pie": "crafted; foxes adore it",
    "moonflower_seeds": "sold by the travelling merchant", "compass": "sold by the merchant; points at the nearest undiscovered relic",
    "snowball": "gather snow. Purely for fun",
}


# ---------------------------------------------------------------- wished-for things
# Residents can wish for new things; when the Watcher approves a wish it becomes a real block,
# registered here at runtime (and saved with the world in `custom_items`).
RESERVED_NAMES = {"sapling", "treasure", "join"}
_GLYPH_POOL = "abcefijklmoqsuxyCEIJMTWY0123456789$%*;:?/\\|~`'\"(){}[]<>"
_CUSTOM: set[str] = set()


def used_glyphs() -> set[str]:
    return ({v[0] for v in GROUNDS.values()} | {v[0] for v in FEATURES.values()} | {v[0] for v in BLOCKS.values()}
            | {v[0] for v in CREATURES.values()} | {"@", "&", " ", "."})


def free_glyph() -> str | None:
    used = used_glyphs()
    return next((g for g in _GLYPH_POOL if g not in used), None)


def known_items() -> set[str]:
    return set(ITEM_INFO) | set(MATERIALS) | set(BLOCKS)


def register_custom(items: dict) -> None:
    """Make exactly this world's approved wishes exist (forgetting any from a previously loaded world)."""
    for k in _CUSTOM:
        BLOCKS.pop(k, None)
        GLOWING.discard(k)
    _CUSTOM.clear()
    for k, c in items.items():
        BLOCKS[k] = (c["glyph"], bool(c["solid"]), dict(c["recipe"]), int(c.get("makes", 1)), c["desc"])
        if c.get("glows"):
            GLOWING.add(k)
        _CUSTOM.add(k)


def is_custom(k: str) -> bool:
    return k in _CUSTOM

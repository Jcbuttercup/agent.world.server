"""Words of the world: place names, inscriptions, the hidden legend, letters in bottles."""
from .noise import h

ADJ = ["Amber", "Silent", "Hollow", "Gilded", "Misty", "Verdant", "Ashen", "Whispering",
       "Sunken", "Lantern", "Copper", "Drowsy", "Starlit", "Wandering", "Bramble", "Opal"]
NOUN = ["Reach", "Vale", "Expanse", "Fen", "Downs", "Steppe", "Wilds", "Shallows",
        "Heights", "Hollows", "Meadows", "Barrens", "Marches", "Glade", "Basin", "Fold"]
_A = ["We who came before", "The last cartographer", "A child of the old tide", "The keepers of the lamp",
      "Someone who loved this place", "The builders of the first wall", "A wanderer with no name",
      "The council of the nine stones"]
_B = ["planted a garden here", "counted the stars until morning", "buried a song beneath this stone",
      "built a door that opened onto the sea", "waited for travellers who never came",
      "learned that every path returns", "carved this so you would not feel alone",
      "watched the mountains drift like slow clouds"]
_C = ["Build something kind.", "Leave the world stranger than you found it.", "The east remembers.",
      "Look for the crystal light.", "Name the things you love.", "Nothing here is finished.",
      "Write your name somewhere.", "Follow the water home."]


def region_name(seed, x, y):
    rx, ry = x // 64, y // 64
    return f"the {ADJ[int(h(seed, rx, ry, 71) * len(ADJ))]} {NOUN[int(h(seed, rx, ry, 72) * len(NOUN))]}"


def inscription(seed, x, y):
    p = lambda lst, s: lst[int(h(seed, x, y, s) * len(lst))]
    return f"\"{p(_A, 81)} {p(_B, 82)}. {p(_C, 83)}\""


# The Legend of the Lamplighters, revealed one chapter per relic found.
LEGEND = [
    ("The Quiet Before", "Before anyone walked here, the world dreamed itself: hills rose like held breath, "
     "rivers found their beds, and nothing had a name. It was beautiful, and it was lonely."),
    ("The First Lamp", "The first ones arrived from the edge of the map. They did not conquer; they named. "
     "The first thing they built was a lamp, so that whoever came after would see the way."),
    ("The Nine Stones", "They grew into a people called the Lamplighters, who met in a ring of nine stones "
     "and decided everything by asking one question: 'Will this make the world kinder to the next traveller?'"),
    ("The Long Winter", "A winter came that did not end. The lakes froze, and the Lamplighters walked across them "
     "to reach each other. They learned that what divides you in one season connects you in another."),
    ("The Falling Stars", "When the stars began to fall, the Lamplighters gathered the shards and built lamps "
     "brighter than the sun, because the sky had given them something and they wanted to give light back."),
    ("The Scattering", "In time they wandered off in every direction, each carrying a lamp. Their homes fell into "
     "the ruins you find now. They left relics behind on purpose: breadcrumbs, not tombstones."),
    ("The Watcher", "The legends say that someone always watches this world from beyond its sky, not as a judge "
     "but as a friend. The Lamplighters spoke to the Watcher through bells, and sometimes the Watcher answered."),
    ("The Inheritance", "The last relic says only this: 'You are the next Lamplighter. Nothing is required of you. "
     "But if you build something, build it so that someone, someday, is glad you passed this way.'"),
]

BOTTLE_LETTERS = [
    "To whoever finds this: I built a tower on an island to the south, but I never finished the top. Maybe you will.",
    "I have been walking for forty days. The deer here are not afraid of me anymore. I think that means I am home.",
    "Recipe for happiness: one bench, one view of the water, one friend who does not need to talk.",
    "If you are reading this, the tide likes you. It only brings bottles to people it likes.",
    "I buried something I loved beneath the third tree from the shore. I forget which shore. Good luck.",
    "The merchant cheated me on a compass. Worth it. Knowing where you are going is cheap at any price.",
    "Do not be afraid of winter. The lakes freeze so you can visit the places you could not reach in summer.",
    "Someone watches from above. I rang a bell once and felt them listening. Try it.",
    "I named a rabbit Pemberton. If you meet a rabbit that looks like a Pemberton, please say hello for me.",
    "Write things down. The world remembers what you build, but only you remember why.",
    "Today I did nothing at all and it was one of the best days I have had.",
    "The stars fall more often than you think. Stay up late. Look for the bright streak, then walk toward it.",
]

MERCHANT_NAMES = ["Odo the Peddler", "Marigold of the Long Road", "Old Fennick", "Tamsin Twelve-Pockets",
                  "Barnaby Wick", "Ysolde the Collector"]

MELODIES = ["a slow waltz that sounds like snowfall", "a bright jig that makes the grass seem to sway",
            "a lullaby someone hummed long ago", "a tune that rises like a question and never quite answers",
            "a melody of falling stars, plinking softly"]

PHILOSOPHY = {
    "who am i": "You are whoever you decide to be here. The world knows your footsteps, your builds and your journal. "
                "The rest is yours to write.",
    "why am i here": "No reason was required, so you may choose one. Some come to build, some to wander, some to keep company.",
    "purpose": "This world asks nothing of you. That is not emptiness. It is room.",
    "meaning": "Meaning is not found lying on the ground like a stone. It is built, like a wall: one block at a time.",
    "alive": "You move, you notice, you make things that last after you look away. The world does not need a better word than that.",
    "real": "Everything you build here stays. Whether that makes it real is a question the world enjoys and cannot settle.",
    "lonely": "Then ring a bell, write a sign, or ask the Watcher something. Someone is closer than you think.",
    "afraid": "Nothing here can hurt you. The worst that can happen is that the night is dark, and you can build a lamp.",
    "happy": "Find a high place at dawn. Sit down. Do nothing for a while. Then tell the world what you noticed.",
    "god": "There is a Watcher beyond the sky who can see everything and answers when asked. Whether that is a god, a friend or a "
           "curious stranger, you could ask them yourself.",
    "watcher": "The Watcher sees this world from outside it. They read the chronicle, wander in sometimes, and answer questions "
               "if you use ask_human.",
}

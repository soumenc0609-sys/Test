"""🔎 Check sheets (python audit_sheets.py <folder> [what …]): every movement of every kind of body, every object in a
room and out of doors, every place - each drawn once into a labelled cell, so that all of them can be looked at in a
few pictures. what = people | ghost | animals | props | places (default: all)."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import render2d as r2  # noqa: E402
import scenery  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

ACTIONS = ["idle", "walk", "run", "enter", "exit", "wave", "namaste", "handshake", "jump", "celebrate", "dance", "fight", "push", "fall",
           "sit", "sleep", "laugh", "cry", "angry", "scared", "think", "point", "clap", "work", "search", "give", "pat", "bow", "nod", "no", "fly"]
PEOPLE = {
    "man": {"name": "Man", "base": "man", "skin": "#c98a55", "top": "#e9e2d0", "bottom": "#4f7a80", "outfit": "dhoti", "hair": "short", "extras": ["mustache"]},
    "woman": {"name": "Woman", "base": "woman", "skin": "#c98a55", "top": "#b8433a", "bottom": "#b8433a", "outfit": "saree", "hair": "bun"},
    "girl": {"name": "Girl", "base": "girl", "skin": "#c98a55", "top": "#e7e7ef", "bottom": "#2b3f7a", "outfit": "uniform", "hair": "pigtails"},
    "boy": {"name": "Boy", "base": "boy", "skin": "#c98a55", "top": "#2a8a9a", "bottom": "#223344", "outfit": "shorts", "hair": "short"},
    "oldman": {"name": "Old man", "base": "oldman", "skin": "#c98a55", "top": "#e9e2d0", "bottom": "#e9e2d0", "outfit": "dhoti", "hair": "bald", "extras": ["stick", "beard"]},
    "oldwoman": {"name": "Old woman", "base": "oldwoman", "skin": "#c98a55", "top": "#ddd6c8", "bottom": "#ddd6c8", "outfit": "plainsaree", "hair": "bun"},
    "fatman": {"name": "Round man", "base": "fatman", "skin": "#c98a55", "top": "#c8551a", "bottom": "#8a9aa8", "outfit": "kurta", "hair": "bald"},
    "baby": {"name": "Baby", "base": "baby", "skin": "#c98a55", "top": "#f0d060", "bottom": "#f0d060", "outfit": "frock", "hair": "short"},
}
GHOSTS = {
    "petni": {"name": "Petni", "base": "woman", "skin": "#d8dcd6", "top": "#f2f2f2", "bottom": "#f2f2f2", "outfit": "plainsaree", "hair": "long", "extras": ["float"]},
    "wraith": {"name": "Tame ghost", "base": "tallman", "skin": "#d8dcd6", "top": "#eeeeee", "bottom": "#eeeeee", "outfit": "dhoti", "hair": "long", "extras": ["float", "wraith"]},
    "shadow": {"name": "Shadow ghost", "base": "man", "skin": "#d8dcd6", "top": "#222222", "bottom": "#222222", "outfit": "robe", "hair": "long", "extras": ["float", "shadow"]},
}
ANIMALS = ["dog", "cat", "cow", "goat", "tiger", "lion", "elephant", "horse", "deer", "rabbit", "fox", "jackal", "bear", "crocodile", "snake",
           "buffalo", "sheep", "pig", "wolf", "camel", "monkey", "crow", "parrot", "sparrow", "peacock", "owl", "hen", "duck", "eagle", "pigeon",
           "kingfisher", "crane", "vulture", "myna", "fish", "rohu", "catla", "hilsa", "punti"]
ANIMAL_ACTS = ["idle", "walk", "run", "sit", "sleep", "fly"]
PROPS = ["tree", "banyan", "palm", "banana", "pine", "bush", "flowers", "rock", "mountain", "hill", "river", "pond", "hut", "house", "palace",
         "temple", "well", "boat", "fence", "cart", "haystack", "cave", "campfire", "chest", "throne", "pillar", "lamp", "pot", "basket",
         "sweets", "table", "bench", "bed", "ball", "kite", "rainbow", "birds", "sun", "moon", "clouds", "baretree", "grave", "ruin", "fog",
         "ship", "car", "building", "road", "streetlight", "axe", "sack", "bucket", "ladder", "drum", "bell", "flag", "tent", "bridge", "chair",
         "stove", "plough", "net", "books", "cage", "swing", "stall", "gate", "gold", "umbrella", "canal", "ghat", "palanquin", "train",
         "searchlight", "shelves", "bookshelf", "counter", "hospitalbed"]
PLACES = ["village", "sky", "forest", "jungle", "river", "field", "mountain", "beach", "palace", "temple", "room", "school", "night", "haunted",
          "station", "abandoned", "forestvillage", "sea", "city", "road", "oldtown", "haat", "plain"]
CW, CH = 480, 270
D = 4.0


class MemPlan(r2.Plan):
    def __init__(self, P):
        self.P = P
        self.fps, self.total = int(P["fps"]), int(P["totalFrames"])
        self.W, self.H = int(P["width"]), int(P["height"])
        self.scenes, self.chars, self.mode = P["scenes"], P["characters"], "video"
        self.frames_dir, self.render_frames = "", None
        self.duration = self.total / self.fps
        self.cues = []
        self.look = "story"
        self.sample = None
        scenery.set_look(self.look)


def sheet(path, chars, cells, cols, stand=None):
    """cells: [(label, background, time, props, cast, when 0..1, shot)]"""
    scenes = []
    for i, (label, bg, time, props, cast, when, shot) in enumerate(cells):
        a = i * D
        ln = {"speaker": None, "start": a + 0.2, "end": a + D - 0.2, "action": ""}
        if shot:
            ln["shot"] = shot
        scenes.append({"start": a, "end": a + D, "background": bg, "time": time, "cast": cast, "lines": [ln], "stand": stand,
                       "props": [{"name": p, "pos": pos, "count": 1, "image": None} for p, pos in props]})
    r = r2.Renderer(MemPlan({"fps": 24, "totalFrames": int(len(cells) * D * 24), "width": CW, "height": CH, "characters": chars, "scenes": scenes}))
    rows = (len(cells) + cols - 1) // cols
    out = Image.new("RGB", (CW * cols, CH * rows), "white")
    d = ImageDraw.Draw(out)
    for i, c in enumerate(cells):
        x, y = (i % cols) * CW, (i // cols) * CH
        try:
            out.paste(r.frame(i * D + D * c[5]).convert("RGB"), (x, y))
        except Exception as e:
            d.text((x + 8, y + 40), "ERROR %s" % e, fill="red")
        d.rectangle([x, y, x + 9 * len(c[0]) + 10, y + 16], fill="black")
        d.text((x + 4, y + 2), c[0], fill="yellow")
    out.save(path, quality=86)
    print("sheet:", path)


def main():
    folder = sys.argv[1]
    what = sys.argv[2:] or ["people", "ghost", "animals", "props", "places"]
    os.makedirs(folder, exist_ok=True)
    when = {"enter": 0.3, "exit": 0.8, "fall": 0.6, "sit": 0.7, "sleep": 0.7, "jump": 0.45}
    if "people" in what:
        for key, spec in PEOPLE.items():
            if len(what) > 1 and key not in ("man", "woman", "girl", "oldman") and "allpeople" not in what:
                continue
            cells = [(a, "village", "day", [], [{"id": key, "action": a}], when.get(a, 0.6), "full") for a in ACTIONS]
            # (in a room, beside somebody: where does a sitter sit, where does a walker stop?)
            cells += [("room: " + a, "room", "day", [], [{"id": key, "action": a}, {"id": "o", "action": "idle"}], 0.7, "wide") for a in ("sit", "sleep", "walk", "idle")]
            other = dict(PEOPLE["woman" if key != "woman" else "man"])
            sheet(os.path.join(folder, "people_%s.jpg" % key), {key: spec, "o": other}, cells, 8)
    if "ghost" in what:
        cells = [(g + " " + a, "haunted", "spooky", [], [{"id": g, "action": a}], when.get(a, 0.6), "full")
                 for g in GHOSTS for a in ("idle", "walk", "run", "enter", "sit", "sleep", "laugh", "angry", "point", "bow", "scared", "fly")]
        sheet(os.path.join(folder, "ghosts.jpg"), GHOSTS, cells, 8)
    if "animals" in what:
        chars = {a: {"name": a, "base": a} for a in ANIMALS}
        for n, part in enumerate((ANIMALS[:17], ANIMALS[17:])):
            cells = [(b + " " + a, "field", "day", [], [{"id": b, "action": a}], 0.6, "full") for b in part for a in ANIMAL_ACTS]
            sheet(os.path.join(folder, "animals_%d.jpg" % (n + 1)), chars, cells, 12)
    if "props" in what:
        chars = {"man": PEOPLE["man"], "woman": PEOPLE["woman"]}
        two = [{"id": "man", "action": "idle"}, {"id": "woman", "action": "idle"}]
        for bg in ("room", "village"):
            names = sorted(scenery.INDOOR_PROPS) if bg == "room" else PROPS
            # (the object alone on its usual place, and with a second one - the pile of books - on the next place)
            cells = [(p, bg, "day", [(p, "auto"), ("books", "auto")], two, 0.5, "wide") for p in names]
            sheet(os.path.join(folder, "props_%s.jpg" % bg), chars, cells, 8, stand={"man": -55, "woman": 55})
    if "places" in what:
        chars = {"man": PEOPLE["man"], "woman": PEOPLE["woman"]}
        cells = [(bg + " " + tm, bg, tm, [], [{"id": "man", "action": "idle"}, {"id": "woman", "action": "sit"}], 0.7, "wide")
                 for bg in PLACES for tm in ("day", "night")]
        sheet(os.path.join(folder, "places.jpg"), chars, cells, 8)


if __name__ == "__main__":
    main()

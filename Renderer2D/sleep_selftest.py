"""🛏 Self-test of the sleeper (python sleep_selftest.py [sheet.jpg]): somebody asleep must LIE DOWN - on a charpai
indoors (and where the scene has a bed), on a mat on the open ground - and not sit with closed eyes.
Measured on rendered frames: the sleeper's drawing is much wider than it is high; the standing one beside it is not."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import render2d as r2  # noqa: E402
import scenery  # noqa: E402
from PIL import Image, ImageChops  # noqa: E402

CHARS = {
    "r": {"name": "Raju", "base": "boy", "skin": "#c98a55", "top": "#d9a03a", "bottom": "#4f6a80", "outfit": "shorts", "hair": "short"},
    "m": {"name": "Maa", "base": "woman", "skin": "#c98a55", "top": "#b8433a", "bottom": "#b8433a", "outfit": "saree", "hair": "bun"},
    "f": {"name": "Farmer", "base": "oldman", "skin": "#c98a55", "top": "#e9e2d0", "bottom": "#4f7a80", "outfit": "dhoti", "hair": "bald",
          "extras": ["mustache"]},
}


def scene(bg, time, props, cast, a, b):
    return {"start": a, "end": b, "background": bg, "time": time, "props": props, "cast": cast,
            "lines": [{"speaker": None, "start": a + 0.5, "end": b - 0.5, "action": "", "shot": "wide"}]}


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


SCENES = [
    # at home at night, mother beside the bed
    scene("room", "night", [{"name": "bed", "pos": "auto", "count": 1, "image": None}],
          [{"id": "r", "action": "sleep"}, {"id": "m", "action": "idle"}], 0, 6),
    # under a tree by day: no bed, a mat on the ground
    scene("field", "day", [{"name": "tree", "pos": "left", "count": 1, "image": None}], [{"id": "f", "action": "sleep"}], 6, 12),
    # the same room with nobody asleep: the scene's own bed is painted as before
    scene("room", "day", [{"name": "bed", "pos": "auto", "count": 1, "image": None}], [{"id": "m", "action": "idle"}], 12, 18),
]
P = {"fps": 24, "totalFrames": 18 * 24, "width": 960, "height": 540, "characters": CHARS, "scenes": SCENES}
r = r2.Renderer(MemPlan(P))
failed = 0


def check(ok, text):
    global failed
    failed += 0 if ok else 1
    print(("  ok   " if ok else "  FAIL ") + text)


lying = {}
real = r.draw_sleeper


def watched(dst, st, act, *a, **k):
    """the sleeper's own layer: its box must be much wider than high"""
    before = dst.copy()
    ok = real(dst, st, act, *a, **k)
    box = ImageChops.difference(before.convert("RGB"), dst.convert("RGB")).getbbox()
    lying[act.cid] = (ok, (box[2] - box[0], box[3] - box[1]) if box else (0, 0))
    return ok


r.draw_sleeper = watched
for t, cid, name in ((3.0, "r", "the boy asleep at home"), (9.0, "f", "the old man asleep in the field")):
    r.frame(t)
    ok, (w, h) = lying.get(cid, (False, (0, 0)))
    check(ok and w > 1.8 * h, "%s lies down (what is drawn of him and his bed is %d wide, %d high)" % (name, w, h))
check("m" not in lying, "the mother beside the bed stands")
check(r.stages[0].own_bed and not r.stages[1].own_bed and not r.stages[2].own_bed,
      "a bed of his own only where somebody sleeps indoors / with a bed in the scene")

if len(sys.argv) > 1:
    times = (3.0, 9.0, 15.0)
    sheet = Image.new("RGB", (960 * len(times), 540), "white")
    for i, t in enumerate(times):
        sheet.paste(r.frame(t).convert("RGB"), (960 * i, 0))
    sheet.save(sys.argv[1], quality=90)
    print("sheet:", sys.argv[1])
print("FAILED: %d" % failed if failed else "all checks passed")
sys.exit(1 if failed else 0)

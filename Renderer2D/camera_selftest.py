"""
Self-test of the 2D camera and staging (docs/ARCHITECTURE.md, Phase 6):

    python camera_selftest.py

Builds a small story in memory (no files written) and checks the framing frame by frame:
  * a 12 s walk outdoors stays in the picture all the way (the background repeats; it used to end at +-2600)
  * two oxen next to a farmer stand with room for their bodies (a fixed 560 apart put them on top of each other)
  * a ghost who speaks after the farmer comes in just before its own line, and a wide shot shows it coming in
  * a scared line gets the extreme close-up; indoors a walker stops before the wall
  * the repeated background has no seam (the mirrored copy continues the edge pixels)
  * the camera has no jumps inside a shot; the frames are the same however they are rendered (stateless)
Prints "camera selftest: N failed".
"""
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import render2d as r2  # noqa: E402
import scenery  # noqa: E402
from PIL import Image, ImageChops, ImageStat  # noqa: E402

CHARS = {
    "ramu": {"name": "Ramu", "base": "man", "top": "#e9e2cf", "bottom": "#f4f1e8", "outfit": "kurta", "hair": "short"},
    "ox": {"name": "Ox", "base": "cow"},
    "ox2": {"name": "Ox 2", "base": "cow", "top": "#8a6a4a"},
    "ghost": {"name": "Ghost", "base": "ghost"},
}
SCENES = [
    {"start": 0, "end": 12, "background": "forest", "time": "night", "props": [],
     "cast": [{"id": "ramu", "action": "walk"}, {"id": "ox", "action": "walk"}, {"id": "ox2", "action": "walk"}], "lines": []},
    {"start": 12, "end": 22, "background": "forest", "time": "night", "props": [],
     "cast": [{"id": "ramu", "action": "idle"}, {"id": "ghost", "action": "enter"}],
     "lines": [{"speaker": "ramu", "start": 12.6, "end": 14.8, "action": "scared"},
               {"speaker": "ghost", "start": 17.5, "end": 20.0, "action": "talk"}]},
    {"start": 22, "end": 30, "background": "room", "time": "day", "props": [],
     "cast": [{"id": "ramu", "action": "walk"}], "lines": []},
]


class MemPlan(r2.Plan):
    def __init__(self, P):          # the same as Plan, without reading a file
        self.P = P
        self.fps, self.total = int(P["fps"]), int(P["totalFrames"])
        self.W, self.H = int(P["width"]), int(P["height"])
        self.scenes, self.chars, self.mode = P["scenes"], P["characters"], P.get("mode", "video")
        self.frames_dir, self.render_frames = P.get("framesDir", ""), None
        self.duration = self.total / self.fps
        self.cues = []
        self.look = "story"
        scenery.set_look(self.look)


failed = 0


def check(name, ok, info=""):
    global failed
    if not ok:
        failed += 1
    print(("ok    " if ok else "FAIL  ") + name + ("" if ok else "  " + str(info)))


def framed(r, st, t):
    cx, cy, vh, sh = r.camera(st, t)
    vw = vh * r.W / r.H
    if not r.tiles(st):
        cx = min(max(cx, scenery.X0 + vw / 2 + 1), scenery.X1 - vw / 2 - 1)
    return cx, vw, sh


def main():
    P = {"fps": 24, "totalFrames": 30 * 24, "width": 640, "height": 360, "scenes": SCENES, "characters": CHARS,
         "mode": "video", "style": "bangla2d"}
    r = r2.Renderer(MemPlan(P))
    walk, ghost_sc, room = r.stages

    # 1. the long walk stays in the picture
    out = []
    t = 0.0
    while t < 12:
        cx, vw, sh = framed(r, walk, t)
        for a in walk.actors.values():
            x = r.actor_x(walk, a, t)
            if abs(x - cx) + a.w * 0.25 > vw / 2:
                out.append((round(t, 2), a.cid))
        t += 0.25
    far = r.actor_x(walk, walk.actors["ramu"], 11.9)
    check("12 s walk outdoors: everybody stays in the picture", not out, out[:5])
    check("the walk goes past the end of the painted background", far > scenery.X1, far)

    # 2. side by side with room for their bodies
    acts = sorted(walk.actors.values(), key=lambda a: a.x)
    gaps = [(b.x - a.x) - (a.w + b.w) / 2 for a, b in zip(acts, acts[1:])]
    check("farmer and two oxen don't overlap", min(gaps) > 50, gaps)
    for t in (3.0, 9.0):
        xs = sorted((r.actor_x(walk, a, t), a.w) for a in walk.actors.values())
        g = min((x2 - w2 / 2) - (x1 + w1 / 2) for (x1, w1), (x2, w2) in zip(xs, xs[1:]))
        check("still apart while walking at %.0f s" % t, g > 50, g)

    # 3. the ghost comes in before its own line, on a wide shot
    g = ghost_sc.actors["ghost"]
    check("ghost waits off stage while Ramu talks", g.offstage(13.0) and not g.offstage(16.0))
    enter = [(a, b) for a, b, ac in g.segments if ac == "enter"]
    check("ghost enters just before its line", enter and 14.5 < enter[0][0] < 17.5 and enter[0][1] <= 17.5, g.segments)
    kinds = {round(t, 1): ghost_sc.shot_at(t)[2] for t in (15.5, 16.5, 17.2)}
    check("a wide shot shows the entrance", all(k == "wide" for k in kinds.values()), kinds)
    check("the scared line gets the extreme close-up", ghost_sc.shot_at(14.0)[2] == "ecu", ghost_sc.shots)
    check("ghost not drawn before it comes in", g.action_at(13.0)[0] == "offstage")

    # 4. indoors the walker stops before the wall
    x_end = r.actor_x(room, room.actors["ramu"], 29.9)
    check("indoors the walk stops before the wall", abs(x_end) <= r2.WALL_X, x_end)
    cx, vw, _ = framed(r, room, 29.9)
    check("... and stays in the picture", abs(x_end - cx) < vw / 2, (x_end, cx, vw))

    # 5. the repeated background has no seam
    bg = r.background(walk)
    w = bg["back"].width
    y0, y1 = bg["back"].height * 0.3, bg["back"].height * 0.6
    across = r.sample_bg(bg, "back", (w - 40, y0, w + 40, y1), True).resize((80, 40)).convert("L")
    left_half = ImageStat.Stat(ImageChops.difference(across.crop((0, 0, 40, 40)),
                                                     across.crop((40, 0, 80, 40)).transpose(Image.FLIP_LEFT_RIGHT))).mean[0]
    check("the background continues as a mirror across its edge", left_half < 6, left_half)
    inside = r.sample_bg(bg, "back", (100, y0, 300, y1), True)
    plain = bg["back"].resize((r.W, r.H), Image.BILINEAR, box=(100, y0, 300, y1))
    check("inside the painting nothing changes", ImageChops.difference(inside.convert("RGB"), plain.convert("RGB")).getbbox() is None)

    # 6. no camera jumps inside a shot; the camera is the same however the frames are ordered
    jumps = []
    for st in (walk, ghost_sc, room):
        prev = None
        t = st.a0
        while t < st.b0 - 0.01:
            cx, cy, vh, sh = r.camera(st, t)
            if prev and prev[3] == sh:
                d = math.hypot(cx - prev[0], cy - prev[1]) / vh + abs(vh - prev[2]) / vh
                if d > 0.03:
                    jumps.append((round(t, 2), round(d, 3)))
            prev = (cx, cy, vh, sh)
            t += 1 / 24
    check("no camera jumps inside a shot", not jumps, jumps[:6])
    r_b = r2.Renderer(MemPlan(P))
    same = all(r_b.camera(r_b.stages[1], t)[:3] == r.camera(ghost_sc, t)[:3] for t in (21.0, 16.2, 13.1))
    check("the camera is stateless (same result in another renderer, any order)", same)

    print("camera selftest: %d failed" % failed)
    return failed


if __name__ == "__main__":
    sys.exit(1 if main() else 0)

"""
🎬 Self-test of the storyboard (the shots set by hand):  python storyboard_selftest.py [sheet.jpg]

  * a line's "shot" is the camera from that line until the next one, on the one it names (else the speaker)
  * the other lines keep the shots the computer plans
  * "stand" puts a character where the user said, and everybody faces the others
  * "acts" makes somebody else move during a line
  * a scene without any of it is planned exactly as before

With a file name it also saves a contact sheet of the storyboard scene (one picture per shot).
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import render2d as r2  # noqa: E402
import scenery  # noqa: E402
from PIL import Image  # noqa: E402

CHARS = {
    "v": {"name": "Villager", "base": "oldman", "skin": "#c98a55", "top": "#e9e2d0", "bottom": "#4f7a80", "outfit": "lungi",
          "hair": "bald", "extras": ["gamchha", "mustache"]},
    "l": {"name": "Lakshmi", "base": "man", "top": "#c8551a", "bottom": "#8a9aa8", "outfit": "kurta", "hair": "short"},
}
LINES = [
    {"speaker": None, "start": 0.5, "end": 3.0, "action": ""},
    {"speaker": "v", "start": 3.3, "end": 6.0, "action": ""},
    {"speaker": "l", "start": 6.3, "end": 9.0, "action": ""},
    {"speaker": "v", "start": 11.0, "end": 13.5, "action": ""},
]


def scene(board):
    lines = [dict(ln) for ln in LINES]
    s = {"start": 0, "end": 14, "background": "village", "time": "day", "props": [],
         "cast": [{"id": "v", "action": "idle"}, {"id": "l", "action": "idle"}], "lines": lines}
    if board:
        lines[0].update(shot="wide")
        lines[1].update(shot="close", shotTarget="l", acts=[{"id": "l", "action": "namaste"}])   # the listener's face
        lines[2].update(shot="ecu")                                                             # the speaker (nobody named)
        s["stand"] = {"v": -100, "l": 40}
    return s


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


failed = 0


def check(name, ok, info=""):
    global failed
    if not ok:
        failed += 1
    print(("ok    " if ok else "FAIL  ") + name + ("" if ok else "  " + str(info)))


def main():
    P = {"fps": 24, "totalFrames": 28 * 24, "width": 640, "height": 360, "characters": CHARS, "mode": "video", "style": "bangla2d",
         "scenes": [scene(True), dict(scene(False), start=14, end=28,
                                      lines=[dict(ln, start=ln["start"] + 14, end=ln["end"] + 14) for ln in LINES])]}
    r = r2.Renderer(MemPlan(P))
    board, plain = r.stages
    at = lambda t: board.shot_at(t)
    check("line 1: everybody (wide) from the start of the scene", at(0.1)[2] == "wide" and at(2.9)[2] == "wide", at(0.1))
    check("line 2: close-up on the one named by hand (the listener)", at(4.0)[2:4] == ("close", "l"), at(4.0))
    check("... held until the next line starts", at(6.0)[2:4] == ("close", "l"), at(6.0))
    check("line 3: extreme close-up on the speaker", at(7.0)[2:4] == ("ecu", "l"), at(7.0))
    check("... and through the silence after it", at(10.5)[2:4] == ("ecu", "l"), at(10.5))
    check("line 4 (nothing set): the computer's own shot", at(12.0)[2] != "ecu" and at(12.0)[0] >= 10.8, at(12.0))
    check("the shots follow each other without a gap",
          all(abs(a[1] - b[0]) < 1e-6 for a, b in zip(board.shots, board.shots[1:])) and board.shots[0][0] == 0 and board.shots[-1][1] == 14,
          board.shots)
    v, l = board.actors["v"], board.actors["l"]
    check("Villager stands far left, Lakshmi right of the middle", abs(v.x + r2.STAND_X) < 1 and abs(l.x - 0.4 * r2.STAND_X) < 1, (v.x, l.x))
    check("they face each other", v.facing == 1 and l.facing == -1, (v.facing, l.facing))
    check("Lakshmi does namaste while the Villager speaks", l.action_at(4.5)[0] == "namaste" and l.action_at(7.0)[0] != "namaste",
          (l.action_at(4.5), l.action_at(7.0)))
    # the same scene without a storyboard is planned as before
    ref = r2.Renderer(MemPlan(dict(P, totalFrames=14 * 24, scenes=[scene(False)]))).stages[0]
    check("without a storyboard: the same shots as before", [sh[2:] for sh in plain.shots] == [sh[2:] for sh in ref.shots], plain.shots)
    check("without a storyboard: the same places as before", [a.x for a in plain.actors.values()] == [a.x for a in ref.actors.values()])
    if len(sys.argv) > 1:
        ts = [1.5, 4.5, 7.5, 12.5]
        sheet = Image.new("RGB", (len(ts) * 640, 360))
        for i, t in enumerate(ts):
            sheet.paste(r.frame(t).convert("RGB"), (i * 640, 0))
        sheet.save(sys.argv[1], quality=90)
    print("storyboard selftest: %d failed" % failed)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

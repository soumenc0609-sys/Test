"""
Animated Video Studio - 2D story-cartoon renderer ("Bengali 2D" style).

    python render2d.py plan.json

Reads the same plan.json as the Blender script and writes frames/frame_00001.png ... (one line
"Saved: <file>" per frame so the website can show progress). Needs only Python 3 + Pillow.

How a video is made (like the hand-made story channels):
  * every character is a cut-out puppet: front view for talking, side view for walking
  * the camera cuts between a wide establishing shot, waist-up and chest-up shots of whoever
    speaks, and over-the-shoulder shots in two-person dialogue; it slowly pushes in during a shot, eases after
    moving characters, tracks long walks (the outdoor background repeats), opens a new place with a pan or a
    push-in, shows late entrances on a wide shot and gives a scared / shouted line an extreme close-up
  * lip-sync from Rhubarb (or the voice loudness), blinking, head tilts, eye looks, breathing,
    hand gestures while talking, and the scene's action (wave, namaste, cry, angry, sit, walk ...)
  * painted, slightly soft backgrounds; night colour grade; soft character shadow on walls;
    warm rim light near lamps; ghosts float, glow and fade in; dissolves between scenes; vignette
"""
import json
import math
import multiprocessing as mp
import os
import random
import sys
import time
import wave
import array
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from PIL import Image, ImageChops, ImageDraw, ImageFilter  # noqa: E402

import scenery  # noqa: E402
import water  # noqa: E402
import wind  # noqa: E402
from draw import mix  # noqa: E402
from people import Person  # noqa: E402
from rig import R, S, T, mul, apply, blit, cloth_hang, draw_person  # noqa: E402

TRAVEL = {"walk", "run", "enter", "exit", "chase", "fly", "swim", "ride", "drive", "cross", "approach"}     # (🚲 ride a cycle, 🚗 drive: 2026-11-22)
# 🔄 turning between the front view and the side view (see Renderer.turn_k): how narrow each drawing gets, and how long
# (2026-11-29: ONE quick turn of about 0.3 s. The front drawing narrows to 0.62 at most, the drawing is switched, the
# side drawing opens from 0.78; the front part takes TURN_TIME, the side part TURN_SIDE_TIME, and the head goes
# TURN_HEAD_LEAD seconds ahead of the body. It was 0.2 s + 0.2 s with the side view hardly moving - 0.9 - so the
# turn read as "front picture squeezed, then another picture".)
TURN_MIN_FRONT, TURN_MIN_SIDE, TURN_TIME = 0.62, 0.78, 0.18
TURN_SIDE_TIME, TURN_HEAD_LEAD = 0.12, 0.06
ENTER_FROM = 1900.0    # … and from how far to the side of their mark they start (stage units; outside a wide shot)
ENTER_T = 2.9          # seconds somebody takes to walk in from the edge of the picture (or out of the house door)
NAMASTE_ARMS = (0.84, 0.66)   # joined palms: how much of the upper arm / forearm is seen (they point toward the viewer)
ROADSIDE_X = 640.0     # on the road picture: how far from its middle the grass verge begins (stage units)
FRONT_WALK = {"walk", "enter", "exit", "run", "chase", "approach"}          # front-view walk: only for somebody carrying a thing (see side_walk)
GROUP_TRAVEL = {"walk", "run", "chase"}      # several people doing these move together in one direction
# walking speed in stage units per second: with the stride of profile2d this gives about 1.2 steps a second
# (330 gave 0.8 steps a second - a slow-motion shuffle)
SPEED = {"cross": 470, "walk": 470, "approach": 470, "run": 800, "enter": 500, "exit": 500, "chase": 850, "fly": 360, "swim": 260, "ride": 760, "drive": 1150}
STRONG = {"cry", "angry", "scared", "laugh", "shout"}
NOD_DY, NOD_TILT, NOD_LEN = 9.0, 0.05, 0.36   # head nod on a stressed syllable: down (body units), tilt, seconds
ECU_H, ECU_TOP = 0.32, 0.0 # extreme close-up: view height and its top edge, in parts of the character height
MANUAL_SHOTS = ("wide", "full", "medium", "close", "ecu", "ots")     # 🎬 the camera a storyboard line can ask for
STAND_X = 1500        # 🎬 storyboard: "far left" / "far right" stand this far from the middle (stage units)
WALL_X = 1950        # indoors a walker stops this far from the middle of the room (the painted room is +-2600)
BIG_MOVES = {"jump", "celebrate", "dance", "fight", "fall", "push", "pull", "bow", "clap"}
ANIMAL_BASES = {"dog", "cat", "cow", "goat", "tiger", "lion", "elephant", "horse", "deer", "rabbit", "fox", "jackal", "bear",
                "crocodile", "crow", "parrot", "sparrow", "peacock", "owl", "hen", "duck", "ghost",
                "snake", "buffalo", "sheep", "pig", "wolf", "camel",
                "eagle", "pigeon", "kingfisher", "crane", "vulture", "myna",
                "fish", "rohu", "catla", "hilsa", "punti"}          # 🐟 (fish2d.py, 2026-11-23)
# little people move slower (a baby crawls, a toddler toddles)
SPEED_K = {"baby": 0.32, "toddler": 0.55, "snake": 0.6}
# actions where the hands are busy (they let go of a steering wheel)
ARM_ACTIONS = {"wave", "namaste", "handshake", "jump", "celebrate", "dance", "fight", "push", "pull", "fall", "cry", "scared", "think", "point",
               "clap", "angry", "laugh", "eat", "drink", "cook", "call", "knock"}
# 🤲 hands that TOUCH what they use (2026-11-29): the actions done WITH a thing. Stage._stations puts the person at the
# thing (the stove, the planks, the plate of sweets, the house door) and Renderer.use_pose brings the hand to it.
USE_ACTIONS = {"eat", "drink", "cook", "knock"}          # ("work" too, where the scene has the planks with the saw)
USE_SEATED = {"cook", "saw"}                             # done sitting on the ground beside the thing
USE_PROPS = {"cook": ("stove", "pot"), "saw": ("wood",), "eat": ("sweets", "basket"), "drink": ("pot",)}


def log(msg):
    print("CARTOON: " + msg, flush=True)


def ease(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


PUNCH_CYCLE = 1.0


def punch_phase(lt, seed=0.0):
    """where a fighter is in a punch (like the reference's punches: a quick wind-up, a fast straight punch, a hold
    on the hit, the fist pulled back to the guard). Returns (wind-up 0..1, strike 0..1, impact True/False)."""
    u = ((lt + seed * 0.37) % PUNCH_CYCLE) / PUNCH_CYCLE
    if u < 0.30:
        return 0.0, 0.0, False
    if u < 0.45:
        return ease((u - 0.30) / 0.15), 0.0, False
    if u < 0.53:
        x = (u - 0.45) / 0.08
        return 1.0 - x, 1.0 - (1.0 - x) ** 3, False          # fast out (ease-out)
    if u < 0.66:
        return 0.0, 1.0, True                               # held on the hit
    if u < 0.86:
        return 0.0, 1.0 - ease((u - 0.66) / 0.20), False
    return 0.0, 0.0, False


def drift(t, phase=0.0):
    """smooth, never-repeating wander in -1..1 (three waves with unrelated periods): idle motion without a beat"""
    a = 2 * math.pi * (t + phase * 13.0)
    return (0.5 * math.sin(a / 2.9) + 0.3 * math.sin(a / 1.73 + 1.3) + 0.2 * math.sin(a / 1.13 + 2.1))


def back_ease(t, s=1.4):
    """0..1 with a small overshoot at the end (a gesture arrives, goes a touch too far and settles)"""
    t = max(0.0, min(1.0, t)) - 1.0
    return 1.0 + t * t * ((s + 1.0) * t + s)


def spring_taps(freq, damping, step=0.05, span=1.0):
    """
    Follow-through as a weight on a spring: what hangs from a body (hair, cloth) goes after it late, swings past
    where the body stopped and settles in a few smaller swings. The frames are drawn in any order by several
    processes, so nothing can be carried from frame to frame; instead the place the hanging end has reached is
    worked out from where the body WAS during the last second: a sum of those places, each with the weight a
    damped spring gives it (its response to a push that long ago).
    freq: swings a second, damping: 0 = swings for ever … 1 = creeps after without swinging.
    Returns [(seconds ago, weight)], the weights adding up to 1.
    """
    w = 2 * math.pi * freq
    wd = w * math.sqrt(max(1e-6, 1.0 - damping * damping))
    taps = []
    n = int(round(span / step))
    for i in range(n):
        tau = step * (i + 0.5)
        taps.append((tau, math.exp(-damping * w * tau) * math.sin(wd * tau)))
    total = sum(g for _, g in taps) or 1.0
    return [(tau, g / total) for tau, g in taps]


# hair is light and swings quickly; cloth is heavier, slower and comes to rest sooner
HAIR_TAPS = spring_taps(1.5, 0.30)
CLOTH_TAPS = spring_taps(1.1, 0.45)
CLOTH_FROM = 0.4      # clothes drawn with the body count as hanging cloth when they reach this far down the leg (rig.cloth_hang)


def osc(t, period, phase=0.0):
    return math.sin((t / period + phase) * 2 * math.pi)


def shash(s):
    """a hash that is the same in every process. Python's built-in hash of a string changes from process to process,
    and the frames are rendered by several worker processes in turn - with it every next frame got another
    background layout and other blink / gesture timings, so the picture jumped from frame to frame"""
    return zlib.crc32(str(s).encode("utf-8"))


# ============================================================================ plan
class Plan:
    def __init__(self, path):
        with open(path, encoding="utf-8-sig") as fh:
            P = json.load(fh)
        self.P = P
        self.fps = int(P["fps"])
        self.total = int(P["totalFrames"])
        self.W, self.H = int(P["width"]), int(P["height"])
        self.scenes = P.get("scenes", [])
        self.chars = P.get("characters", {})
        self.mode = P.get("mode", "video")
        self.frames_dir = P["framesDir"]
        self.render_frames = P.get("renderFrames")
        self.duration = self.total / self.fps
        self.cues = load_cues(P)
        # the look of the video (every render process reads the plan, so every worker gets it):
        #   bangla2d = night / village story channels, folktale2d = bright folk tale, comic2d = comic caricature
        self.look = {"folktale2d": "folktale", "comic2d": "comic"}.get((P.get("style") or "").lower(), "story")
        import draw as _draw
        import people as _people
        _people.LOOK = self.look
        _draw.INK_K = 1.6 if self.look == "comic" else 1.0      # the comic look draws with thick ink lines
        # 🎞 the sample video of this type of cartoon (measured by style_match.py): its line weight and colours
        self.sample = P.get("sampleLook") or None
        if self.sample:
            import style_match as _sm
            _draw.INK_K *= _sm.ink_k(self.sample)
        scenery.set_look(self.look)
        # 🎞 how often the characters get a new drawing (reference4 / reference6 are drawn on twos: a new drawing
        # every 2nd frame; the others on ones). The camera always moves on every frame.
        self.anim_step = 2 if (P.get("animStep") or "ones") == "twos" else 1
        # 🏷 the channel's own logo in one corner of every frame (None: no mark)
        self.logo = P.get("logo") or None


def load_cues(P):
    path = P.get("cuesPath")
    if path and os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as fh:
                return [(float(c["start"]), c.get("value", "X")) for c in json.load(fh).get("mouthCues", [])]
        except Exception:
            pass
    audio = P.get("audioPath")
    if not audio or not os.path.exists(audio):
        return []
    try:
        w = wave.open(audio, "rb")
        n, rate, ch, sw = w.getnframes(), w.getframerate(), w.getnchannels(), w.getsampwidth()
        data = w.readframes(n)
        w.close()
    except Exception:
        return []
    if sw != 2:
        return []
    a = array.array("h")
    a.frombytes(data)
    if sys.byteorder == "big":
        a.byteswap()
    step = max(1, int(rate / 25) * ch)
    levels = []
    for i in range(0, len(a), step):
        seg = a[i:i + step:4]
        if not seg:
            break
        levels.append(math.sqrt(sum(x * x for x in seg) / len(seg)))
    if not levels:
        return []
    ref = max(1.0, sorted(levels)[int(len(levels) * 0.95)])
    out, last = [], None
    for i, lv in enumerate(levels):
        x = lv / ref
        v = "X" if x < 0.06 else "B" if x < 0.25 else ("C" if (i // 3) % 2 else "E") if x < 0.55 else "D"
        if v != last:
            out.append((i / 25.0, v))
            last = v
    return out


def mouth_at(cues, t):
    """binary search the mouth shape at time t"""
    lo, hi = 0, len(cues) - 1
    if hi < 0 or t < cues[0][0]:
        return "X"
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if cues[mid][0] <= t:
            lo = mid
        else:
            hi = mid - 1
    return cues[lo][1]


def time_of(s):
    t = (s.get("time") or "").lower()
    if s.get("background") == "night":
        return "night" if t != "spooky" else "spooky"
    if s.get("background") in ("haunted", "abandoned") and t not in ("night", "evening"):
        return "spooky"
    return t if t in ("night", "evening", "spooky") else "day"


# ============================================================================ staging
class Actor:
    """one character in one scene: where it stands, what it does when"""

    def __init__(self, cid, spec, x, facing, segments, talk, seed):
        self.cid = cid
        self.spec = spec
        self.x = x
        self.facing = facing          # +1 looks to the right, -1 to the left
        self.segments = segments      # [(start, end, action)]
        self.talk = talk              # [(start, end)]
        self.rnd = random.Random(seed)
        self.blinks = []
        t = self.rnd.uniform(0.5, 2.0)
        while t < 100000 and len(self.blinks) < 4000:
            self.blinks.append(t)
            t += self.rnd.uniform(2.2, 4.8)
            if t > 3600:
                break
        self.gestures = []
        self.w = 420.0                # how wide the character is on the stage (set by the Stage)
        self.door = None              # 🚪 (x, depth) of the house door this one comes out of / goes back into (None: the side)
        self.reads = []               # 📖 (start, end) of the stretches spent reading a book
        self.depth = 0.0              # 👥 0 = on the front line, 1 = at the back of a ring of people (set by the Stage)
        self.uses = []                # 🤲 (start, end, kind) of the stretches spent USING a thing: eat / drink / cook / saw / knock
        self.station = {}             # 🤲 kind -> the thing used: {"x", "base", "s", "side", "name"} in stage units (Stage._stations)
        self.seat = None              # 🪑 the chair / bench / bed this one sits ON: {"name", "x", "base", "s", "top"} (Stage._seats)
        # when the character is first seen: after an "offstage" wait (an entrance timed to their first line)
        self.on_at = next((a for a, b, act in segments if act != "offstage"), segments[0][0] if segments else 0.0)

    def offstage(self, t):
        return any(a <= t < b and act == "offstage" for a, b, act in self.segments)

    def action_at(self, t):
        for a, b, act in self.segments:
            if a <= t < b:
                return act, t - a, b - a
        if self.segments:
            a, b, act = self.segments[-1]
            return act, t - a, b - a
        return "idle", t, 1.0

    def talking(self, t):
        return any(a - 0.05 <= t <= b + 0.05 for a, b in self.talk)

    def reading(self, t):
        return any(a <= t < b for a, b in self.reads)

    def use_at(self, t):
        """🤲 (kind, seconds into it, its length) of the thing this one is using at time t, or None"""
        for a, b, kind in self.uses:
            if a <= t < b:
                return kind, t - a, b - a
        return None

    def blink(self, t):
        for b in self.blinks:
            if b > t:
                break
            if t - b < 0.07:
                return "half"
            if t - b < 0.14:
                return "closed"
            if t - b < 0.2:
                return "half"
        return None


class Stage:
    def __init__(self, plan, si, width_of=None):
        self.plan = plan
        self.si = si
        s = plan.scenes[si]
        self.s = s
        self.a0, self.b0 = float(s["start"]), float(s["end"])
        self.bg = s.get("background") or "village"
        self.time = time_of(s)
        # 📐 a reference picture: the scene is drawn by the studio, but in the picture's time of day (unless the
        # time was chosen by hand), with mist when the picture is misty, and in its light and colours (render_scene)
        self.ref = None
        if s.get("refImage") and os.path.isfile(s["refImage"]):
            import linepics
            self.ref = linepics.reference(s["refImage"])
            if self.ref:
                if s.get("autoTime", True) and self.time != "spooky" and self.bg not in ("night", "image"):
                    self.time = self.ref["time"]
                if self.ref["mist"] > 0.45 and self.bg not in scenery.INTERIORS and self.bg != "image" \
                        and not any((p.get("name") or "") == "fog" for p in s.get("props", [])):
                    s.setdefault("props", []).append({"name": "fog", "pos": "auto", "count": 1, "image": None})
        # 🌐 reference pictures found for the sentences of this scene (redrawn as cartoon): each is the place behind
        # the characters from its start to its end (Services/ReferenceFinder.cs)
        self.ref_shots = [x for x in (s.get("shots") or []) if x.get("file") and os.path.isfile(x["file"])]
        self.shot_image = None
        # ✏ the studio's own drawing in time with the words: stretches of the scene, each with its place and which
        # objects are there already (the others come in when their word is spoken) - VideoPipeline.SetTimes
        self.sets = [x for x in (s.get("sets") or []) if x.get("background")]
        self.cast_ids = [c["id"] for c in s.get("cast", []) if c["id"] in plan.chars]
        self.lines = [ln for ln in s.get("lines", [])]
        self.beats = s.get("beats") or []
        # 🛏 somebody sleeps in this scene: a person lies down on a bed of their own (a charpai with a pillow and a
        # sheet, drawn under them - Renderer.draw_sleeper) when the scene is indoors or has a bed among its objects;
        # that bed IS the scene's bed, so the one painted into the background is left out. Out of doors with no bed
        # they lie on a mat on the ground.
        drawn = lambda cid: cid in plan.chars and (plan.chars[cid].get("base") or "") not in ANIMAL_BASES  # noqa: E731
        sleepers = {c["id"] for c in s.get("cast", []) if (c.get("action") or "") == "sleep" and drawn(c.get("id"))}
        for ln in self.lines:
            if ln.get("action") == "sleep" and drawn(ln.get("speaker")):
                sleepers.add(ln["speaker"])
            sleepers.update(a["id"] for a in (ln.get("acts") or []) if a.get("action") == "sleep" and drawn(a.get("id")))
        # 📖 somebody reads in this scene: the book is in the reader's hands (draw_book) - the word "book" of the same
        # sentence does not also lay a pile of books on the ground beside them (a picture given for it stays)
        if any((c.get("action") or "").lower() == "read" for c in s.get("cast", []))                 or any((ln.get("action") or "").lower() == "read" for ln in s.get("lines", [])):
            s["props"] = [p for p in s.get("props", []) if (p.get("name") or "") != "books" or p.get("image")]
        self.own_bed = bool(sleepers) and (self.bg in scenery.INTERIORS or any((p.get("name") or "") == "bed" for p in s.get("props", [])))
        # 🚲🚗 somebody rides the cycle / drives the car in this scene: the vehicle goes with them - the same one is
        # not left standing parked at the side as well
        riders = {(a.get("action") or "") for a in s.get("cast", [])} | {(ln.get("action") or "") for ln in self.lines} \
            | {(a.get("action") or "") for ln in self.lines for a in (ln.get("acts") or [])}
        for word, vehicle in (("ride", "bicycle"), ("drive", "car")):
            if word in riders:
                for p in list(s.get("props", [])) + [q for x in self.sets for q in (x.get("props") or [])]:
                    if (p.get("name") or "") == vehicle:
                        p["hidden"] = True
        # 🛣 … and it goes on a ROAD, not over the grass (2026-11-22, the user: "a car always runs on a road"): out of
        # doors, a road is laid across the ground the characters travel on - a tarred road in a town or city, a
        # village dirt road anywhere else - in every stretch of the scene, unless the place has its own road
        if riders & {"ride", "drive"} and self.bg not in scenery.INTERIORS and self.bg not in ("road", "image", "plain", "sky", "sea", "river"):
            kind = "road" if self.bg in ("city", "town", "market", "busstop", "station") else "dirtroad"
            for lst in [s.setdefault("props", [])] + [x.setdefault("props", []) for x in self.sets]:
                if not any((q.get("name") or "") in ("road", "dirtroad") for q in lst):
                    lst.insert(0, {"name": kind, "pos": "stage", "count": 1, "image": None})
        if self.own_bed:
            # (… in every stretch of the scene: the objects of a scene can come in word by word, each stretch with
            # its own list)
            for p in list(s.get("props", [])) + [q for x in self.sets for q in (x.get("props") or [])]:
                if (p.get("name") or "") == "bed":
                    p["hidden"] = True
        n = len(self.cast_ids)
        # side by side with room for each one's width: a fixed 560 apart put two oxen (960 long each) on top of
        # each other. Two people keep their talking distance of 560.
        widths = [float(width_of(c)) if width_of else 420.0 for c in self.cast_ids]
        people = [not width_of or (plan.chars[c].get("base") or "") not in ANIMAL_BASES or plan.chars[c].get("base") == "ghost"
                  for c in self.cast_ids]
        xs = [0.0]
        for i in range(1, n):
            gap = widths[i - 1] / 2 + widths[i] / 2 + (140 if people[i - 1] and people[i] else 100)
            if people[i - 1] and people[i]:
                gap = max(gap, 560.0)
            xs.append(xs[-1] + gap)
        # 👥 a gathering ("formation": "circle"): the people stand round in a ring and talk among themselves - seen
        # from the side that is an arc: the ones at the two ends stand nearest, the ones in the middle further back
        # (a little higher up and smaller), closer together than people in a row, and everybody faces the middle
        cast_specs = [c for c in s.get("cast", []) if c["id"] in plan.chars]
        self.gather = ((s.get("formation") or "") == "circle" and n >= 2 and all(people)
                       and all((c.get("action") or "idle").lower() not in TRAVEL and (c.get("action") or "idle").lower() not in ("enter", "exit", "sit", "sleep", "dance")
                               for c in cast_specs))
        depths = [0.0] * n
        if self.gather and n >= 3:
            xs = [0.0]
            for i in range(1, n):
                xs.append(xs[-1] + max(330.0, widths[i - 1] / 2 + widths[i] / 2 - 40))
            half = (xs[-1] - xs[0]) / 2 or 1.0
            cmid = (xs[0] + xs[-1]) / 2
            for i in range(n):
                u = (xs[i] - cmid) / half                 # -1 … +1 across the ring
                depths[i] = max(0.0, 1.0 - u * u) ** 0.5  # the back of the ring in the middle
        mid = (xs[0] + xs[-1]) / 2 if xs else 0.0
        xs = [x - mid for x in xs]
        # 🛣 nobody sits down, reads or sleeps in the middle of a road (2026-11-23, the user: "sitting in a road and
        # reading … it must think where"): on the road picture such a group is at the roadside, on the grass under
        # the trees - the carriageway stays free.
        down = ("sit", "read", "sleep")
        if xs and (s.get("background") or "") == "road" and (
                any((c.get("action") or "").lower() in down for c in cast_specs)
                or any((ln.get("action") or "").lower() in down or any((ac.get("action") or "").lower() in down for ac in (ln.get("acts") or []))
                       for ln in s.get("lines", []))):
            off = -(ROADSIDE_X + xs[-1])
            xs = [x + off for x in xs]
        # 🎬 storyboard: where somebody stands, set by hand (-100 = far left … 100 = far right of the acting area).
        # The others keep the place the computer gave them; everybody then faces the middle of the others.
        stand = {k: float(v) for k, v in (s.get("stand") or {}).items() if k in self.cast_ids}
        for i, c in enumerate(self.cast_ids):
            if c in stand:
                xs[i] = max(-100.0, min(100.0, stand[c])) / 100.0 * STAND_X
                depths[i] = 0.0
        # 👣 the second each one comes into the scene (0 = there from its first frame): at the word that first names
        # them, or just before their own first line (VideoPipeline.AppearTime)
        self.appear = {c["id"]: float(c.get("from") or 0.0) for c in s.get("cast", [])}
        self.actors = {}
        # (somebody walking WITH an animal - the farmer and his oxen, a boy and his dog - goes the animal's way,
        # to the side, body turned: an animal has no front view to come toward the camera in)
        beside = any((c.get("action") or "").lower() in GROUP_TRAVEL and (plan.chars[c["id"]].get("base") or "") in ANIMAL_BASES | {"baby", "toddler"}
                     for c in s.get("cast", []) if c["id"] in plan.chars)
        for i, c in enumerate([c for c in s.get("cast", []) if c["id"] in plan.chars]):
            cid = c["id"]
            x = xs[i]
            facing = 1 if (x < 0 or (n == 1)) else -1
            if n > 1 and abs(x) < 1:
                facing = 1
            if stand and n > 1:
                rest_x = [xs[j] for j in range(n) if j != i]
                facing = 1 if x <= sum(rest_x) / len(rest_x) else -1
            base = (c.get("action") or "idle").lower()
            talk = [(float(ln["start"]), float(ln["end"])) for ln in self.lines if ln.get("speaker") == cid]
            segs = self._segments(cid, base, x)
            # 📖 reading is done sitting, the open book in both hands (draw_actor): for everything else it is a "sit"
            reads = [(a, b) for (a, b, ac) in segs if ac == "read"]
            if reads:
                merged = []
                for (a, b, ac) in segs:
                    ac = "sit" if ac == "read" else ac
                    if merged and merged[-1][2] == ac == "sit" and abs(merged[-1][1] - a) < 0.06:
                        merged[-1] = (merged[-1][0], b, ac)
                    else:
                        merged.append((a, b, ac))
                segs = merged
            if plan.look != "comic" and (plan.chars[cid].get("base") or "") not in ANIMAL_BASES | {"baby", "toddler"} and segs:
                # 🚶 a walk that takes somebody OUT at the end of the scene ("went to the bus stop") is going away into
                # the place, and a walk that brings them in at its very start is coming in from the back of it - not
                # sliding sideways across the picture (2026-11-22). (A walk in the middle of the scene stays a walk.)
                a, b, act0 = segs[-1]
                if act0 == "walk" and b >= self.b0 - 0.05 and b - a >= 1.4 and len(segs) > 1:
                    segs[-1] = (a, b, "exit")
                a, b, act0 = segs[0]
                if act0 == "walk" and a <= self.a0 + 0.05 and not beside:
                    # 🚶 (2026-11-23, the user: "they walk like aliens, right to left or left to right, not the front way
                    # normal people walk") a walk that opens the scene - also one that lasts the whole scene - is seen
                    # from the FRONT: the person comes up the path toward the viewer, step by step, from further back
                    # in the place. Facing the camera and sliding sideways across the picture is gone.
                    segs[0] = (a, b, "enter" if (len(segs) > 1 and b - a <= 4.0) else "approach")
            self.actors[cid] = Actor(cid, plan.chars[cid], x, facing, segs, talk, shash(cid) % 1000 + si * 7)
            self.actors[cid].w = widths[i]
            self.actors[cid].reads = reads
            # 🚪 "from home": the nearest door of a house painted into this place (none there: from the side)
            doors = scenery.DOORS.get(self.bg) if (c.get("via") or "") == "home" else None
            if doors and not s.get("image"):
                dx_, dy_ = min(doors, key=lambda d: abs(d[0] - x))
                self.actors[cid].door = (dx_, -dy_ / 165.0)
            self.actors[cid].depth = depths[i]
            if self.gather and n >= 3 and abs(x) < 1 and not stand:
                self.actors[cid].facing = 1 if i % 2 == 0 else -1
            # head nods on the stressed syllables of this character's lines (found in the voice by the pipeline)
            self.actors[cid].nods = sorted(float(n) for ln in self.lines if ln.get("speaker") == cid for n in (ln.get("nods") or []))
        # several people walking / running together go the same way (each faced the middle of the group, so two
        # runners ran into each other, stopped at once and stood frozen in the running pose, arms out like a
        # handshake). They all face the direction the leftmost one faces - away from the middle, to the right.
        group = [a for a in self.actors.values() if any(ac in GROUP_TRAVEL for (_, _, ac) in a.segments)]
        if len(group) >= 2:
            for a in group:
                a.facing = 1
        try:
            self._stations()
        except Exception as ex:           # (a scene is never lost over this: the people then act where they stand)
            log("stations: %s" % ex)
        try:
            self._seats()
        except Exception as ex:           # (… nor over this: they then sit on the ground, as before)
            log("seats: %s" % ex)
        self.shots = self._plan_shots()

    # ------------------------------------------------------------------ 🪑 sitting ON a seat
    # (how high the top of each seat is above its base, and how wide the place to sit is - objects.py, at scale 1)
    SEATS = {"chair": (280.0, 0.0, 0.0), "bench": (200.0, 300.0, 0.0), "bed": (254.0, 250.0, 60.0)}

    def _seats(self):
        """🪑 Somebody who sits in a scene that has a chair, a bench or a bed sits ON it: put at the seat (its place,
        its depth) for the scene - as _stations puts a cook at the stove - and drawn with the hips at the seat's
        height, the thighs forward, the shins down, the feet on the ground (Renderer.pose / draw_actor read
        Actor.seat). The others of the scene move along, so the group stays together. Without a seat in the scene
        people sit on the ground, as before. A bed somebody sleeps in is left to the sleeper."""
        s = self.s
        if self.plan.mode == "preview" or self.bg in ("image", "plain", "sky", "sea") or self.sets or self.ref_shots:
            return
        sitters = [c for c in self.cast_ids if (self.plan.chars[c].get("base") or "") not in ANIMAL_BASES | {"baby", "toddler", "monkey", "ghost"}
                   and not self.plan.chars[c].get("photo") and "float" not in (self.plan.chars[c].get("extras") or [])
                   and not self.actors[c].station and not self.actors[c].uses and self.actors[c].door is None
                   and any(ac == "sit" for (_, _, ac) in self.actors[c].segments)
                   and not any(ac == "sleep" for (_, _, ac) in self.actors[c].segments)]
        if not sitters:
            return
        spots = [q for q in self.prop_spots(s.get("props", []), self.bg) if q[0] in self.SEATS
                 and not (q[0] == "bed" and getattr(self, "own_bed", False))]
        if not spots:
            return
        room = {id(q): (2 if q[0] in ("bench", "bed") else 1) for q in spots}
        moved = any(a.station for a in self.actors.values())
        for cid in sorted(sitters, key=lambda c: self.actors[c].x):
            act = self.actors[cid]
            free = [q for q in spots if room[id(q)] > 0]
            if not free:
                break
            q = min(free, key=lambda q: abs(q[1] - act.x))
            name, px, base, sc, _ = q
            top, half, off = self.SEATS[name]
            n_here = 2 - room[id(q)] if name in ("bench", "bed") else 0
            room[id(q)] -= 1
            # (two on a bench / on the edge of a bed sit side by side; one alone sits in its middle)
            sx = px + off * sc + ((-0.5 + n_here) * half * sc if name in ("bench", "bed") and len(sitters) > 1 else 0.0)
            # (a little in front of the seat's front edge: the feet stand on the ground before it)
            ground = base + 16.0 * sc
            if not moved:
                for o in self.actors.values():
                    if o is not act and o.cid not in sitters:
                        o.x += sx - act.x
                moved = True
            act.x, act.depth = sx, max(0.0, -ground / 165.0)
            act.seat = {"name": name, "x": sx, "base": float(base), "s": float(sc), "top": top * sc + (ground - base)}

    # ------------------------------------------------------------------ 🤲 hands that touch what they use
    @staticmethod
    def prop_spots(props, bg):
        """where scenery._paint stands the drawn objects of a scene: [(name, x, base, depth scale, prop)] in stage
        units - the same rules as its loop over the props (PROP_X / PROP_DEPTH / AUTO_SLOTS / BIG_PROPS), kept in
        step with it by hand. Hidden and imported objects and the ones in front of the people are left out."""
        out, auto_n = [], 0
        indoors = bg in scenery.WALLED
        props = list(props or [])
        props = [pr for pr in props if pr.get("name") in ("road", "dirtroad")] + [pr for pr in props if pr.get("name") not in ("road", "dirtroad")]
        for pr in props:
            name = pr.get("name", "")
            pos = pr.get("pos", "auto") or "auto"
            count = max(1, min(6, int(pr.get("count", 1) or 1)))
            base, s = scenery.PROP_DEPTH.get(pos, scenery.PROP_DEPTH["auto"])
            front = pos == "front"
            if indoors and not pr.get("image") and name not in scenery.INDOOR_PROPS:
                continue
            if indoors and not front:
                base, s = max(base, -34), max(s, 0.85)
            elif not pr.get("image") and name in scenery.BIG_PROPS and pos != "far":
                base, s = base - scenery.BIG_PROPS[name][1], s * scenery.BIG_PROPS[name][0]
            for k in range(count):
                px = scenery.PROP_X.get(pos)
                if px is None:
                    px = scenery.AUTO_SLOTS[auto_n % len(scenery.AUTO_SLOTS)] + (auto_n // len(scenery.AUTO_SLOTS)) * 140
                    auto_n += 1
                else:
                    px += (k - (count - 1) / 2) * 520 * s
                if front or pr.get("hidden") or pr.get("image") or pos == "far":
                    continue
                out.append((name, float(px), float(base), float(s), pr))
        return out

    def _stations(self):
        """🤲 (2026-11-29: "hands that really touch what they use") Somebody who cooks, saws the planks, eats from the
        plate of sweets, drinks from the pot or knocks at a door is put AT that thing - beside it, at its depth,
        turned to it - for the scene, and the stretches in which they use it are listed (Actor.uses); the hand is
        then brought to the thing itself (Renderer.use_pose) instead of acting in empty air in the middle of the
        picture. Cooking and sawing are done sitting on the ground, as in a village. A cook with no stove in the
        scene gets one (as a rider gets a road). The others of the scene move along, so the group stays together."""
        s = self.s
        if self.plan.mode == "preview" or self.bg in ("image", "plain", "sky", "sea") or self.sets or self.ref_shots:
            return
        people = [c for c in self.cast_ids if (self.plan.chars[c].get("base") or "") not in ANIMAL_BASES | {"baby", "toddler"}
                  and not self.plan.chars[c].get("photo")]
        base_of = {c["id"]: (c.get("action") or "idle").lower() for c in s.get("cast", [])}
        want = {}
        for cid in people:
            kinds = [ac for (_, _, ac) in self.actors[cid].segments if ac in USE_ACTIONS or ac == "work"]
            if kinds:
                want[cid] = kinds
        if not want:
            return
        if any("cook" in k for k in want.values()) and not any((p.get("name") or "") in USE_PROPS["cook"] for p in s.get("props", [])):
            s.setdefault("props", []).append({"name": "stove", "pos": "auto", "count": 1, "image": None})
        spots = self.prop_spots(s.get("props", []), self.bg)
        doors = [] if s.get("image") else list(scenery.DOORS.get(self.bg) or [])
        taken, moved = set(), False
        for cid in people:
            if cid not in want:
                continue
            act = self.actors[cid]
            uses, segs = [], []
            for (a, b, ac) in act.segments:
                kind = "saw" if ac == "work" else ac if ac in USE_ACTIONS else None
                if kind is None:
                    segs.append((a, b, ac))
                    continue
                st = act.station.get(kind)
                if st is None and kind == "knock" and doors:
                    dx_, dy_ = min(doors, key=lambda d: abs(d[0] - act.x))
                    st = {"x": float(dx_), "base": float(dy_), "s": 1.0, "name": "door", "side": 1 if dx_ < 0 else -1}
                elif st is None and kind in USE_PROPS:
                    for nm in USE_PROPS[kind]:
                        near = [q for q in spots if q[0] == nm and id(q[4]) not in taken]
                        if near:
                            q = min(near, key=lambda q: abs(q[1] - act.x))
                            taken.add(id(q[4]))
                            st = {"x": q[1], "base": q[2], "s": q[3], "name": nm, "side": 1 if q[1] < 0 else -1}
                            if nm == "wood":
                                q[4]["inUse"] = True          # (the saw is then in the worker's hand: things.wood leaves it out)
                            break
                if st is None and kind in ("saw",):
                    segs.append((a, b, ac))                  # (no planks here: the old hammering, where they stand)
                    continue
                if st is not None:
                    act.station[kind] = st
                seated = st is not None and (kind in USE_SEATED or st["name"] != "door")
                if kind == "eat" and st is None:
                    # (no plate standing in the scene: a bowl in the hand - sitting down to it when the meal is long
                    # enough or they sit anyway, else eaten standing)
                    seated = base_of.get(cid) in ("sit", "read", "eat") or b - a >= 2.5
                if kind == "drink" and st is None:
                    seated = base_of.get(cid) in ("sit", "read", "eat")
                uses.append((a, b, kind))
                segs.append((a, b, "sit" if seated else ac))
            if not uses:
                continue
            merged = []
            for (a, b, ac) in segs:
                if merged and merged[-1][2] == ac == "sit" and abs(merged[-1][1] - a) < 0.06:
                    merged[-1] = (merged[-1][0], b, ac)
                else:
                    merged.append((a, b, ac))
            act.segments, act.uses = merged, uses
            # where they sit / stand for it: at the first thing they use (one place for the scene - nobody jumps)
            first = next((act.station[k] for (_, _, k) in uses if k in act.station), None)
            if first is None:
                continue
            size = float(self.plan.chars[cid].get("size") or 1.0)
            depth = max(0.0, -first["base"] / 165.0)
            dk = 1.0 - 0.13 * min(4.0, depth)
            gap = {"stove": 330.0, "pot": 250.0, "wood": 300.0, "sweets": 310.0, "basket": 290.0}.get(first["name"], 300.0)
            if first["name"] == "door":
                # (the size the hut was painted at - Painter.hut: its threshold is 60 of its units above its base)
                hs = 2.0
                for _ in range(4):
                    hs = scenery.true_scale("hut", first["base"] + 60.0 * hs, 0.69)
                first["s"] = hs
                gap = 70.0 * hs + 165.0 * size * dk          # (an arm's reach from the door's edge: the elbow stays low)
            else:
                gap = (gap - 150.0) * first["s"] / 0.85 + 150.0 * size * dk
            nx = first["x"] + first["side"] * gap
            if not moved:
                # (the others come along, and stand on the side AWAY from the thing - never on it or beyond it;
                # beside a thing on the ground they stand as far back in the place as the one who sits at it)
                for o in self.actors.values():
                    if o is not act and not o.station and not o.door:
                        o.x = nx + first["side"] * max(360.0, abs(o.x - act.x))
                        if first["name"] != "door" and (self.plan.chars[o.cid].get("base") or "") not in ANIMAL_BASES:
                            o.depth = max(o.depth, depth)
                moved = True
            act.x, act.depth, act.facing = nx, depth, -first["side"]
            for o in self.actors.values():
                if o is not act and not o.station and len(self.actors) == 2:
                    o.facing = 1 if act.x >= o.x else -1

    def _segments(self, cid, base, x):
        a0, b0 = self.a0, self.b0
        mine = [ln for ln in self.lines if ln.get("speaker") == cid and ln.get("action")]
        # 🎬 storyboard: what this one does while somebody else's line is spoken ("{do:Name=bow}")
        # … and what this one does while speaking a sentence of the TELLING that is about them ("Raja: মোটা রাজা
        # দৌড়াল …", 2026-11-21: the king spoke of his running and stood still - a movement of the speaker's own was
        # thrown away here). The movement chosen for the line itself ("Raja (bow): …") still comes first.
        for ln in self.lines:
            for ac in (ln.get("acts") or []):
                if ac.get("id") == cid and ac.get("action") and (ln.get("speaker") != cid or not ln.get("action")):
                    # ⏱ (2026-11-29) a movement that belongs to ONE sentence of the line carries its own "start" /
                    # "end" (video seconds, VideoPipeline.TimeActs): it is played from that sentence on. Times that
                    # are missing, not numbers, outside the line or shorter than 0.3 s are not used - the movement
                    # then takes the whole line, as every movement did before.
                    a0_, b0_ = float(ln["start"]), float(ln["end"])
                    try:
                        a1_ = float(ac["start"]) if ac.get("start") is not None else a0_
                        b1_ = float(ac["end"]) if ac.get("end") is not None else b0_
                    except (TypeError, ValueError):
                        a1_, b1_ = a0_, b0_
                    a1_, b1_ = max(a0_, min(b0_, a1_)), max(a0_, min(b0_, b1_))
                    if b1_ - a1_ < 0.3:
                        a1_, b1_ = a0_, b0_
                    mine.append({"start": a1_, "end": b1_, "action": ac["action"]})
        mine.sort(key=lambda l: float(l["start"]))
        segs, cur = [], a0
        rest = "idle" if base in ("enter", "exit") else base
        if rest in GROUP_TRAVEL:
            # people (and animals) who travel together stay together: when one of them stops for what they do
            # while speaking - celebrates, points, cries - the others stop and wait too. Before, the dog walked on
            # out of the picture while its master stood and cheered.
            walkers = [c["id"] for c in self.s.get("cast", [])
                       if c["id"] in self.plan.chars and (c.get("action") or "idle").lower() in GROUP_TRAVEL]
            if len(walkers) >= 2:
                for ln in self.lines:
                    sp = ln.get("speaker")
                    if sp and sp != cid and sp in walkers and ln.get("action") and ln["action"].lower() not in TRAVEL:
                        mine.append({"start": ln["start"], "end": ln["end"], "action": "idle"})
                mine.sort(key=lambda l: float(l["start"]))
        if base == "enter":
            # someone else in the scene talks first: come in just before your own first line (not at the very
            # start of the scene, standing there through the other one's talk)
            es = a0
            own = [float(ln["start"]) for ln in self.lines if ln.get("speaker") == cid]
            others = [float(ln["start"]) for ln in self.lines if ln.get("speaker") in self.cast_ids and ln.get("speaker") != cid]
            if own and others and min(others) < min(own) - 1.0:
                es = min(max(a0, min(own) - ENTER_T), b0 - 0.5)
            if es - a0 > 0.3:
                segs.append((a0, es, "offstage"))
            else:
                es = a0
            need = min(b0 - es, ENTER_T)
            segs.append((es, es + need, "enter"))
            cur = es + need
        elif base not in TRAVEL and base != "exit" and self.plan.mode != "preview":
            # 👣 not in the scene yet: they come in when the words reach them (the narrator names them, or their own
            # first line is next) - until then the picture belongs to the ones the story is telling of
            come = float(getattr(self, "appear", {}).get(cid) or 0.0)
            come = max(a0, come - (ENTER_T - 2.2)) if come - a0 > 0.3 else come      # (set off earlier: there on the word)
            if come - a0 > 0.3 and b0 - come > 1.0:
                need = min(b0 - come, ENTER_T)
                segs.append((a0, come, "offstage"))
                segs.append((come, come + need, "enter"))
                cur = come + need
        for ln in mine:
            ls, le = max(float(ln["start"]), cur), min(float(ln["end"]), b0)
            if le - ls < 0.4:
                continue
            if ls - cur > 0.05:
                segs.append((cur, ls, rest))
            segs.append((ls, le, ln["action"].lower()))
            cur = le
        if base == "exit":
            need = min(b0 - cur, 2.4)
            if b0 - need - cur > 0.05:
                segs.append((cur, b0 - need, "idle"))
            segs.append((b0 - need, b0, "exit"))
        elif b0 - cur > 0.01:
            segs.append((cur, b0, rest))
        return segs

    # ------------------------------------------------------------------ shots (camera plan)
    def _plan_shots(self):
        """the camera plan: the computer's own shots, with the shots set by hand in the storyboard laid over them"""
        shots = self._auto_shots()
        if self.plan.mode == "preview":
            return shots
        a0, b0 = self.a0, self.b0
        ids = self.cast_ids
        lines = sorted(self.lines, key=lambda l: float(l["start"]))
        for i, ln in enumerate(lines):
            kind = (ln.get("shot") or "").lower()
            if kind not in MANUAL_SHOTS:
                continue
            # the shot lasts from this line to the next one (the first line's from the start of the scene, the last
            # one's to its end): the pause after the line belongs to its picture
            s_ = a0 if i == 0 else max(a0, float(ln["start"]) - 0.15)
            e_ = b0 if i == len(lines) - 1 else min(b0, float(lines[i + 1]["start"]) - 0.15)
            if e_ - s_ < 0.1:
                continue
            target = ln.get("shotTarget") if ln.get("shotTarget") in self.actors else None
            if target is None and ln.get("speaker") in self.actors:
                target = ln["speaker"]
            if target is None and kind != "wide":
                # a narrator's line with nobody named: the first one who is on screen then
                target = next((c for c in ids if not self.actors[c].offstage(s_ + 0.05)), ids[0] if ids else None)
            if kind == "wide" or target is None:
                new = (s_, e_, "wide", None, None)
            else:
                other = next((o for o in ids if o != target and not self.actors[o].offstage(s_ + 0.05)), None)
                if kind == "ots" and other is None:
                    kind = "medium"            # nobody's shoulder to look over
                new = (s_, e_, kind, target, other)
            cut = []
            for sh in shots:
                if sh[1] <= s_ or sh[0] >= e_:
                    cut.append(sh)
                    continue
                if sh[0] < s_:
                    cut.append((sh[0], s_) + sh[2:])
                if sh[1] > e_:
                    cut.append((e_, sh[1]) + sh[2:])
            cut.append(new)
            shots = sorted(cut, key=lambda x: x[0])
        return shots

    def _auto_shots(self):
        """list of (start, end, kind, target_id, other_id)"""
        a0, b0 = self.a0, self.b0
        ids = self.cast_ids
        n = len(ids)
        shots = []
        travel = any(act in TRAVEL for a in self.actors.values() for (_, _, act) in a.segments)
        if n == 0:
            return [(a0, b0, "wide", None, None)]
        if self.plan.mode == "preview":
            return [(a0, b0, "full", ids[0], None)]
        if travel and all(any(act in TRAVEL for (_, _, act) in self.actors[i].segments) for i in ids):
            return [(a0, b0, "wide", None, None)]
        spoken = [ln for ln in self.lines if ln.get("speaker") in self.actors]
        first = float(spoken[0]["start"]) if spoken else b0
        t = a0
        est = min(b0, max(a0 + 1.6, first + 0.6)) if (n >= 2 or self.si == 0 or travel) else min(b0, a0 + 0.01)
        if est - a0 > 0.3:
            shots.append((a0, est, "wide" if n >= 2 or travel else "full", ids[0] if n == 1 else None, None))
            t = est
        k = 0
        ecu_used = False
        comic = getattr(self.plan, "look", "") == "comic"
        for li, ln in enumerate(spoken):
            sp = ln["speaker"]
            ls, le = float(ln["start"]), float(ln["end"])
            if le <= t + 0.4:
                continue
            start = max(t, ls - 0.15)
            act = (ln.get("action") or "").lower()
            other = next((o for o in ids if o != sp and not self.actors[o].offstage(ls)), None)
            if act in TRAVEL:
                kind = "wide"
            elif act in BIG_MOVES:
                kind = "full"            # whole body in frame for jumps, falls, dances, fights
            elif act in ("scared", "shout") and not ecu_used and le - ls >= 1.0 \
                    and (self.plan.chars[sp].get("base") or "") not in ANIMAL_BASES:
                kind = "ecu"             # the big moment: eyes and mouth fill the screen (once a scene)
                ecu_used = True
            elif n >= 2 and other is not None and le - ls < 3.0 and act not in STRONG and not comic:
                # a quick exchange is held on the two-shot that shows them both (the reference cuts about every
                # 9 s; a cut on every short line was far too busy)
                kind = "wide"
            elif act in STRONG or (k % 3 == 2):
                kind = "close"
            elif n == 2 and k % 2 == 1 and other is not None:
                kind = "ots"
            else:
                kind = "medium"
            if shots and start - shots[-1][1] > 0.01:
                # fill the gap with the previous shot
                ps = shots[-1]
                shots[-1] = (ps[0], start, ps[2], ps[3], ps[4])
            shots.append((start, le, kind, sp, other))
            t = le
            k += 1
        if not shots:
            # (one person and only the narrator speaking: the whole figure - from the waist up, the ball at his feet and
            # whatever he does with his legs were out of the picture)
            shots.append((a0, b0, "full" if n == 1 else "wide", ids[0] if n == 1 else None, None))
        # stretch the last shot to the scene end, the first to the start
        ls = shots[-1]
        shots[-1] = (ls[0], b0, ls[2], ls[3], ls[4])
        fs = shots[0]
        shots[0] = (a0, fs[1], fs[2], fs[3], fs[4])
        # somebody comes in later in the scene: show it - a wide shot while they walk in (a close-up of the other
        # one held through the gap hid the entrance completely)
        for ac in self.actors.values():
            for (ea, eb, eact) in ac.segments:
                if eact == "enter" and ea > a0 + 0.3:
                    # (somebody who walks in from the side is outside the picture for the first moment of the way:
                    # the shot on the one speaking is held until they reach its edge)
                    s_, e_ = max(a0, ea - 0.3 if ac.door else ea + 0.25), min(b0, eb + 0.4)
                    cut = []
                    for sh in shots:
                        if sh[1] <= s_ or sh[0] >= e_:
                            cut.append(sh)
                            continue
                        if sh[0] < s_:
                            cut.append((sh[0], s_) + sh[2:])
                        if sh[1] > e_:
                            cut.append((e_, sh[1]) + sh[2:])
                    cut.append((s_, e_, "wide", None, None))
                    shots = sorted(cut, key=lambda x: x[0])
        if comic:
            # the comic look cuts like reference4 (about every 3 s): a long line is not held on one picture - the
            # speaker, then the face of the one listening (a reaction shot), then the speaker again, closer
            cut = []
            for (s0, e0, kind, tg, ot) in shots:
                d = e0 - s0
                if tg is not None and ot is not None and d > 4.4 and kind in ("medium", "close", "ots"):
                    a = s0 + d * 0.42
                    b = min(e0 - 1.2, a + 1.7)
                    cut += [(s0, a, kind, tg, ot), (a, b, "close", ot, tg), (b, e0, "medium" if kind == "close" else "close", tg, ot)]
                elif tg is not None and d > 5.5 and kind in ("medium", "close"):
                    cut += [(s0, s0 + d * 0.5, kind, tg, ot), (s0 + d * 0.5, e0, "medium" if kind == "close" else "close", tg, ot)]
                else:
                    cut.append((s0, e0, kind, tg, ot))
            shots = cut
        # 🎬 a stretch told by the narrator alone was one picture from its first second to its last (12 s of the
        # same wide shot). The reference films never hold that long: while the narrator tells, they show the place,
        # then go closer to the person the story is about, then the face, then the place again - a new picture
        # about every 4 s. The cuts fall where the scene's picture changes with the words (🌐 / ✏), so word,
        # picture and cut come together.
        # (people who walk through the scene are followed by the camera as before; somebody who only comes in or
        # goes out during the scene does not stop the cuts)
        walking = any(act in TRAVEL and act not in ("enter", "exit", "approach") for a in self.actors.values() for (_, _, act) in a.segments)
        if not walking and self.plan.mode != "preview":
            marks_all =sorted({float(x["start"]) for x in (list(getattr(self, "ref_shots", [])) + list(getattr(self, "sets", [])))})
            # (the people the story is about first; a ghost is looked at from a little further away - its face is
            # two dark eyes, not a picture to fill the screen with)
            ghost = lambda i: (self.plan.chars[i].get("base") or "") == "ghost"
            people = [i for i in ids if (self.plan.chars[i].get("base") or "") not in ANIMAL_BASES] \
                or [i for i in ids if ghost(i)][:1] or list(ids)
            # how long a picture is held: measured on the reference films - the night stories hold a shot about 7 s
            # (reference1: 6.5 cuts a minute), the comic ones about 3-4 s (reference4)
            # (the bright folk tales cut as quickly as the comic ones: reference3 3.9 s, reference5 3.5 s a shot)
            # (2026-11-29, cut detection on the whole night-story reference 1.mp4: 84 shots, median 11.4 s, a tenth
            # shorter than 4.5 s, a tenth longer than 39 s - it holds longer than the 7 s used here; 9 s keeps the
            # dialogue cuts and lets the place be seen)
            hold = 3.8 if comic else 3.6 if getattr(self.plan, "look", "") == "folktale" else 9.0
            # (a shot that starts with a long stretch of narration and ends on somebody's line - the opening picture
            # held until the first speaker - is taken apart: the narrated part gets its own pictures)
            parted = []
            for (s0, e0, kind, tg, ot) in shots:
                starts = [float(l["start"]) for l in spoken if min(e0, float(l["end"])) - max(s0, float(l["start"])) > 0.3]
                ts = min(starts) - 0.3 if starts else None
                if ts is not None and ts - s0 > hold * 1.45 and e0 - ts > 0.9 and kind in ("wide", "full", "medium"):
                    parted += [(s0, ts, kind, tg, ot), (ts, e0, kind, tg, ot)]
                else:
                    parted.append((s0, e0, kind, tg, ot))
            shots = parted
            cut, turn = [], 0
            for (s0, e0, kind, tg, ot) in shots:
                d = e0 - s0
                talk = any(min(e0, float(l["end"])) - max(s0, float(l["start"])) > 0.3 for l in spoken)
                if talk or d <= hold * 1.45 or kind not in ("wide", "full", "medium"):
                    cut.append((s0, e0, kind, tg, ot))
                    continue
                marks = [s0]
                for c in marks_all:
                    if c - marks[-1] >= hold * 0.6 and e0 - c >= hold * 0.5:
                        marks.append(c)
                marks.append(e0)
                pieces = []
                for a, b in zip(marks, marks[1:]):
                    m = max(1, int(round((b - a) / hold)))
                    pieces += [(a + (b - a) * j / m, a + (b - a) * (j + 1) / m) for j in range(m)]
                for j, (a, b) in enumerate(pieces):
                    step = ("medium", "close", "wide")[(j - 1) % 3]
                    # (only somebody who is in the scene by then - and stays in it through this picture)
                    here = [p for p in people if not self.actors[p].offstage(a) and not self.actors[p].offstage(b - 0.05)
                            and self.actors[p].action_at(a)[0] != "enter"]
                    who = here[turn % len(here)] if here else None
                    if step == "medium" and who is not None and any(
                            o != who and not self.actors[o].offstage(a) and not self.actors[o].offstage(b - 0.05) for o in ids):
                        step = "close"             # with a neighbour beside them a waist-up shot cuts that one in half
                    # (the moment the scene's picture changes with a word - the canal, the ghat - is shown wide: a
                    # close-up there would hide the very thing the narrator is naming)
                    named_now = any(a - 0.05 <= c < b - 1.0 for c in marks_all) and a > s0 + 0.05
                    if j == 0:
                        cut.append((a, b, kind, tg, ot))
                    elif step == "wide" or who is None or named_now:
                        cut.append((a, b, "wide" if n >= 2 else "full", ids[0] if n == 1 else None, None))
                    else:
                        cut.append((a, b, "medium" if ghost(who) else step, who, None))
                        turn += 1                  # the next closer look goes to the next person
            shots = cut
        # merge too-short shots, and the same two-shot following itself (one held shot, not cut-cut to the same
        # picture)
        out = []
        for sh in shots:
            if out and (sh[1] - sh[0] < 0.9 or (sh[2] == "wide" and out[-1][2] == "wide")):
                p = out[-1]
                out[-1] = (p[0], sh[1], p[2], p[3], p[4])
            else:
                out.append(sh)
        return out

    def shot_at(self, t):
        for sh in self.shots:
            if sh[0] <= t < sh[1]:
                return sh
        return self.shots[-1]


def _layout(raqm):
    L = getattr(ImageFont_mod(), "Layout", None)
    if L is not None:
        return L.RAQM if raqm else L.BASIC
    return 1 if raqm else 0          # (older Pillow: LAYOUT_RAQM = 1, LAYOUT_BASIC = 0)


def ImageFont_mod():
    from PIL import ImageFont
    return ImageFont


def make_logo(logo, size):
    """the corner mark: the user's logo picture scaled to about 7 % of the frame's height, or (without a picture)
    the channel's name in a dark rounded pill. None when neither can be drawn."""
    W, H = size
    h = max(24, int(H * 0.07))
    path = (logo or {}).get("path") or ""
    if path and os.path.exists(path):
        try:
            im = Image.open(path).convert("RGBA")
            k = h / float(im.height)
            im = im.resize((max(1, int(im.width * k)), h), Image.LANCZOS)
            im.putalpha(im.getchannel("A").point(lambda v: int(v * 0.88)))
            return im
        except Exception:
            pass
    text = ((logo or {}).get("text") or "").strip()
    if not text:
        return None
    from PIL import ImageDraw, ImageFont, features
    # (Bengali / Hindi letters join only with the raqm text layout; without it only a Latin name is drawn)
    raqm = features.check("raqm")
    if not raqm and any(ord(c) > 0x2FF for c in text):
        return None
    font = None
    for f in ("C:/Windows/Fonts/Nirmala.ttc", "C:/Windows/Fonts/NirmalaB.ttf", "C:/Windows/Fonts/arialbd.ttf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"):
        if os.path.exists(f):
            try:
                font = ImageFont.truetype(f, int(h * 0.5), layout_engine=_layout(raqm))
                break
            except Exception:
                font = None
    font = font or ImageFont.load_default()
    probe = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
    bx = probe.textbbox((0, 0), text, font=font)
    tw, th = bx[2] - bx[0], bx[3] - bx[1]
    pad = int(h * 0.3)
    im = Image.new("RGBA", (tw + 2 * pad, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, im.width - 1, h - 1), radius=h // 2, fill=(0, 0, 0, 120))
    d.text((pad - bx[0], (h - th) // 2 - bx[1]), text, font=font, fill=(255, 235, 120, 235))
    return im


# ============================================================================ renderer
def ghost_wisps(g, t, k=1.0):
    """👻 a ghost has no feet: the lowest part of the figure fades out and is torn into drifting tails (four or five
    points that sway slowly), so it hangs in the air like the bhoots of the story cartoons instead of standing in a
    sari or lungi with a straight hem. Works on the finished figure (RGBA), in place."""
    box = g.getbbox()
    if not box:
        return
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    if w < 8 or h < 30:
        return
    fade = int(h * 0.30)                                # the part that thins out
    top = y1 - fade
    mask = Image.new("L", (w, h), 255)
    d = ImageDraw.Draw(mask)
    for yy in range(fade):                              # fading towards the bottom
        v = int(255 * (1.0 - (yy / fade) ** 1.6))
        d.line([(0, top - y0 + yy), (w, top - y0 + yy)], fill=v)
    # the gaps between the tails: from the bottom up to a ragged edge
    n = 5
    pts = [(0, h)]
    for i in range(n * 2 + 1):
        fx = i / (n * 2)
        sway = math.sin(t * 1.7 + i * 1.3) * w * 0.025
        if i % 2 == 0:                                   # a tail's point, low down
            yy = h - fade * (0.05 + 0.08 * abs(math.sin(i * 2.1 + t * 0.9)))
        else:                                            # the torn notch between two tails, high up
            yy = h - fade * (0.55 + 0.25 * abs(math.sin(i * 1.7 + t * 0.7)))
        pts.append((fx * w + sway, yy))
    pts.append((w, h))
    d.polygon(pts, fill=0)
    mask = mask.filter(ImageFilter.GaussianBlur(max(1.5, 3 * k)))
    region = g.crop(box)
    a = ImageChops.multiply(region.getchannel("A"), mask)
    region.putalpha(a)
    g.paste(region, box)


class Renderer:
    def __init__(self, plan):
        self.plan = plan
        W, H = plan.W, plan.H
        self.W, self.H = W, H
        self.k_wide = H / 1750.0
        # sprites are drawn sharp enough for close-ups
        # (2.8: soft lines in the close shots. 4.2 was tried on 2026-11-29 and took 2.25 times the memory for every
        # character drawing in every worker - a 51-minute video stopped with MemoryError on a 14 GB PC. 3.2 = 1.3 times.)
        self.sprite_ppu = min(2.4, self.k_wide * 3.2)
        self.persons = {}
        self.profiles = {}
        self.animals = {}
        self.backs = {}
        self.bgs = {}
        self.stages = [Stage(plan, i, self.stage_width) for i in range(len(plan.scenes))]
        self.vignette = self._vignette()

    def stage_width(self, cid):
        """how much room a character takes side by side on the stage (stage units)"""
        spec = self.plan.chars[cid]
        size = float(spec.get("size") or 1.0)
        if self.is_animal(cid) and spec.get("base") != "ghost":
            try:
                return self.animal(cid).width * size
            except Exception:
                return 900.0 * size
        return 420.0 * size

    # ------------------------------------------------------------------ cached builders
    def person(self, cid):
        p = self.persons.get(cid)
        if p is None:
            spec = self.plan.chars[cid]
            if spec.get("bodyImage") and spec.get("bodyInfo") and os.path.exists(spec["bodyImage"]) \
                    and os.path.exists(spec["bodyInfo"]):
                try:
                    from photo_person import PhotoPerson
                    p = PhotoPerson(spec, self.sprite_ppu)
                    log("%s: whole body from the photo" % (spec.get("name") or cid))
                except Exception as e:  # unusable photo -> the drawn character
                    log("%s: the body photo could not be used (%s) - drawn character instead" % (spec.get("name") or cid, e))
                    p = None
            if p is None:
                p = Person(spec, self.sprite_ppu)
                # people stand three-quarters turned toward the one they talk to (the drawing is mirrored for the
                # other direction), like the story-channel videos - not square to the camera like a cardboard cut-out
                if spec.get("base") not in ("baby",):
                    # (2026-11-29, the night-story reference: nobody stands square to the camera - the story look turns
                    # the body further, 0.8; the bright folk tale keeps 0.5)
                    p.apply_turn(0.25 if self.plan.look == "comic" else 0.8 if self.plan.look == "story" else 0.5)
            self.persons[cid] = p
        return p

    def is_photo(self, cid):
        return type(self.person(cid)).__name__ == "PhotoPerson"

    STOOL_DROP = 0.42   # a stool sitter's hips go down by this part of the leg length

    def seat_hips(self, act, p):
        """🪑 how high the hips of somebody sitting on their seat (Actor.seat, set by Stage._seats) are above the ground,
        in the body's own units - None for somebody who sits on the ground. The seat's own height decides, within
        what a body can do (a low bench: the knees come up; a high bed: the legs nearly straight). Makes the seated
        legs of this person the first time (people.Person.seat_legs)."""
        seat = getattr(act, "seat", None)
        if not seat or type(p).__name__ != "Person":
            return None
        try:
            if not p.seat_legs():
                return None
            prem = getattr(p, "_prem", None)
            if prem is not None:
                for n in ("sitlap", "sitleg_L", "sitleg_R"):
                    if n not in prem:
                        prem[n] = p.parts[n].img.convert("RGBa")
        except Exception:
            return None
        size = float(act.spec.get("size") or 1.0) * (1.0 - 0.13 * act.depth)
        L = p.leg_len
        return max(0.46 * L, min(0.72 * L, seat["top"] / max(0.2, size) + 0.05 * L))

    def stool_sitter(self, cid):
        return self.is_photo(cid) and ("shin_L" in self.person(cid).parts or "skirt" in self.person(cid).parts)

    def photo_stool_sit(self, dst, p, pose, rdy, sx, sy_ground, scale):
        """sitting on a stool, seen from the front: the thighs come towards the viewer (short on screen), the shins
        hang down to the floor, the hips rest on a wooden stool drawn behind the person. Returns (pose, rdy)."""
        k = max(0.0, min(1.0, rdy / max(1.0, 0.8 * p.leg_len)))   # 0 standing .. 1 seated (the 2D sit timing)
        if k <= 0.01:
            return pose, rdy
        pose = dict(pose)
        pose["sit"] = False
        drop = self.STOOL_DROP * p.leg_len * k
        if "skirt" in p.parts:
            # saree / long dress: the skirt drapes over the knees to the floor -> shorter by the drop
            pose["skirt_sy"] = max(0.3, (p.leg_len - drop) / max(1.0, p.leg_len))
        else:
            thigh = abs(p.parts["shin_L"].offset[1])             # hip -> knee, body units
            sy_t = max(0.12, 1.0 - drop / max(1.0, thigh))
            for side, sg in (("L", 1), ("R", -1)):
                pose["leg_" + side] = sg * 0.06 * k
                pose["leg_" + side + "_sy"] = sy_t
                pose["shin_" + side] = -sg * 0.06 * k
                pose["shin_" + side + "_sy"] = 1.0 / sy_t       # the shin keeps its full length
        # the stool: seat just under the lowered hips, legs to the floor (drawn first = behind the person)
        if k > 0.15:
            d = ImageDraw.Draw(dst)
            hip_y = sy_ground + (-p.leg_len + drop) * scale
            half = 0.2 * p.H * scale
            th = max(3.0, 0.035 * p.H * scale)
            wood, dark, ink = (150, 95, 52, 255), (105, 64, 34, 255), (40, 26, 16, 255)
            lw = max(2.0, 0.022 * p.H * scale)
            for fx in (-0.78, 0.0, 0.78):
                x = sx + fx * half
                d.rectangle((x - lw, hip_y + th * 0.5, x + lw, sy_ground - (2 if fx == 0 else 0)), fill=dark,
                            outline=ink, width=1)
            d.ellipse((sx - half, hip_y - th * 0.4, sx + half, hip_y + th * 1.4), fill=wood, outline=ink,
                      width=max(1, int(th * 0.25)))
        return pose, drop

    @staticmethod
    def photo_knees(p, pose, rdy):
        """photo people with knees: when an action lowers the body (crouch before a jump, landing, dance bounce,
        falling) the knees bend so the feet stay on the ground - seen from the front the knees go outward and the
        shins come back in, like a real squat"""
        if "shin_L" not in p.parts or pose.get("sit") or rdy <= 0.5:
            return pose
        c = max(0.5, 1.0 - rdy / max(1.0, p.leg_len))
        b = math.acos(c)
        pose = dict(pose)
        for side, sg in (("L", 1), ("R", -1)):
            pose["leg_" + side] = pose.get("leg_" + side, 0.0) + sg * b
            pose["shin_" + side] = pose.get("shin_" + side, 0.0) - sg * 2 * b
        return pose

    @staticmethod
    def with_rest(p, pose):
        """photo people: add their natural arm / leg angles from the photo"""
        bias = getattr(p, "rest_bias", None)
        if not bias:
            return pose
        pose = dict(pose)
        for k, v in bias.items():
            pose[k] = pose.get(k, 0.0) + v
        return pose

    def photo_walk_pose(self, p, action, dist, t):
        """a photo person walks in front view (there is no side view of a front photo): legs and arms swing,
        the body bobs; with long clothes only the body sways"""
        run = action in ("run", "chase")
        stride = max(1.0, p.leg_len * (1.5 if run else 1.1))
        ph = 2 * math.pi * dist / stride
        amp = 0.5 if run else 0.3
        s = math.sin(ph)
        pose = {"head": 0.03 * math.sin(ph * 2), "head_dy": 0.0}
        if "shin_L" in p.parts:
            # side-view walk across the screen (the drawing is mirrored so +x is the walking direction):
            # legs swing forward / back, the leg swinging forward bends at the knee, the standing leg stays
            # straight, arms swing against the legs, the body dips as the legs spread (feet stay on the ground)
            A = 0.55 if run else 0.38
            c = math.cos(ph)
            pose["leg_L"], pose["leg_R"] = -A * s, A * s
            kmax = 1.3 if run else 0.75
            pose["shin_L"] = kmax * max(0.0, c) ** 1.5
            pose["shin_R"] = kmax * max(0.0, -c) ** 1.5
            arm = 0.55 if run else 0.35
            pose["uarm_L"], pose["uarm_R"] = arm * s, -arm * s
            elbow = 0.9 if run else 0.35
            pose["larm_L"], pose["larm_R"] = -elbow, -elbow
            spread = abs(A * s)
            rdy = p.leg_len * (1.0 - math.cos(spread)) + (p.leg_len * 0.03 * abs(c) if run else 0.0)
            pose["torso"] = 0.12 if run else 0.04   # lean into the walk
            return pose, rdy, 0.0
        if "leg_L" in p.parts:
            # seen from the front: each leg in turn lifts (knee up, tucked under the body) and swings a little
            lift = p.leg_len * (0.12 if run else 0.07)
            pose["leg_L"], pose["leg_R"] = 0.1 * s, 0.1 * s
            pose["leg_L_dy"] = -lift * max(0.0, s)
            pose["leg_R_dy"] = -lift * max(0.0, -s)
            rrot = 0.012 * s
        else:
            rrot = 0.035 * s
            if "skirt" in p.parts:
                # saree / long dress: the skirt trails behind the walk (the drawing is mirrored, so behind = -x,
                # a + angle), swings like a pendulum a quarter step after the body, and flares a little at the hem
                trail = 0.09 if run else 0.05
                pose["skirt"] = trail + (0.09 if run else 0.06) * math.sin(ph - math.pi / 2) - rrot * 0.6
                pose["skirt_sx"] = 1.0 + (0.07 if run else 0.04) * abs(math.sin(ph))
        pose["uarm_L"], pose["uarm_R"] = 0.06 - amp * 0.8 * s, -0.06 - amp * 0.8 * s
        pose["larm_L"], pose["larm_R"] = -0.3 - 0.2 * max(0.0, s), 0.3 + 0.2 * max(0.0, -s)
        rdy = -abs(math.cos(ph)) * p.leg_len * (0.05 if action in ("run", "chase") else 0.025)
        return pose, rdy, rrot

    @staticmethod
    def front_walk_pose(p, action, dist, speed01):
        """
        A drawn character walking like the reference's people: seen from the front / three-quarters (not in side
        profile), short steps, one foot lifting while the other carries the weight, the body dipping when both feet
        are down and rising as the legs pass, arms swinging against the legs with soft elbows, a little hip sway.
        The legs have no knee joint: the swinging leg is lifted and shortened a touch, which reads as a bent knee.
        Returns (pose, root_dy, root_rot). speed01: 0 standing … 1 full pace (the stride fades in and out).
        """
        L = getattr(p, "leg_len", 120.0)
        if action in ("run", "chase"):
            return Renderer.front_run_pose(p, dist, speed01)
        stride = max(1.0, L * 1.3)                        # body units walked per full cycle (two steps)
        ph = 2 * math.pi * dist / stride
        s, c = math.sin(ph), math.cos(ph)
        g = max(0.0, min(1.0, speed01))                    # starting / stopping: smaller steps
        # 🚶 (2026-11-21, the user: "every time characters move side by side, not like front walking" and the legs swung
        # like a compass) seen from the front a step goes FORWARD, toward the camera - the leg hardly turns sideways;
        # the stepping leg bends at the knee, which from the front shows as the leg lifted and shorter, while the
        # other leg stands straight and carries the weight. (A was 0.34 rad: the legs scissored out to the sides.)
        A = 0.05 * g
        if Renderer.legs_in_cloth(p):
            A = 0.03 * g          # lungi / saree / robe: the legs stay inside the cloth, only the feet step
        pose = {"head": 0.0, "head_dy": 0.0}
        if "leg_L" in p.parts:
            # +x is the walking direction (the drawing is mirrored); a negative angle swings the foot forward
            pose["leg_L"], pose["leg_R"] = -A * s, A * s
            # the leg moving forward (L while cos > 0) is in the air mid-way: lifted and "bent"
            for side, sw in (("L", max(0.0, c)), ("R", max(0.0, -c))):
                k = sw ** 1.6 * g
                pose["leg_%s_dy" % side] = -L * 0.12 * k        # the foot comes off the ground
                pose["leg_%s_sy" % side] = 1.0 - 0.22 * k       # the knee bends toward the camera
        if "skirt" in p.parts:
            # 👗 the cloth goes with the legs: it swings to the side of the stepping leg a moment after the step, and
            # opens and closes at the hem with every stride (it used to hang nearly still while the feet moved under
            # it - "the cloth sticks in its place and the legs move")
            pose["skirt"] = 0.03 * g + 0.13 * g * math.sin(ph - 0.9)
            pose["skirt_sx"] = 1.0 + 0.10 * g * abs(s)
        # seen from the front an arm swinging forward / back barely moves sideways: the arms hang by the sides
        # and sway a little against the legs, the forearm trailing (bent forearms swung the hands together in
        # front of the body)
        B = 0.20 * g
        pose["uarm_R"], pose["uarm_L"] = -0.08 - B * s, 0.08 - B * s
        pose["larm_R"] = 0.20 + 0.16 * g * math.sin(ph - 0.6)
        pose["larm_L"] = -0.20 + 0.16 * g * math.sin(ph - 0.6)
        Renderer.carry_arm(p, pose, s * g)
        pose["carry_swing"] = 0.10 * g * math.sin(ph - 0.9)     # the carried bag lags behind the arm
        # down when both feet are on the ground (legs apart), up as they pass; the head nods with each step
        rdy = L * 0.05 * g * (s * s)
        pose["head_dy"] = 2.2 * g * (s * s)
        pose["head"] = -0.015 * g * c
        pose["torso"] = 0.03 * g + 0.035 * g * s            # a slight lean into the walk, the body turning with each step
        return pose, rdy, 0.012 * g * s

    @staticmethod
    def legs_in_cloth(p):
        """Long cloth hangs over this one's legs (lungi, saree, robe, a king's long dress): walking and running in front
        view the legs stay inside it. The royal dress and the robe are drawn as one piece with the body - not as a
        separate "skirt" part - so they were missed here, and a running king's bare legs swung out beside the cloth
        (2026-11-21, the user: "his leg and apron clearly separate, his leg skin is visible")."""
        return "skirt" in p.parts or getattr(p, "outfit", "") in ("saree", "royal", "robe", "lungi")

    @staticmethod
    def front_run_pose(p, dist, speed01):
        """
        Running in the same three-quarter front view as the walk: longer, quicker steps with a short moment in the
        air (the body is highest between steps), the knee of the swinging leg comes up high, the elbows are bent
        and the fists pump in front of the body against the legs, the body leans into the run.
        """
        L = getattr(p, "leg_len", 120.0)
        stride = max(1.0, L * 1.55)
        ph = 2 * math.pi * dist / stride
        s, c = math.sin(ph), math.cos(ph)
        g = max(0.0, min(1.0, speed01))
        pose = {}
        A = (0.05 if Renderer.legs_in_cloth(p) else 0.09) * g      # (forward, not out to the sides; see front_walk_pose)
        if "leg_L" in p.parts:
            pose["leg_L"], pose["leg_R"] = -A * s, A * s
            for side, sw in (("L", max(0.0, c)), ("R", max(0.0, -c))):
                k = sw ** 1.5 * g
                pose["leg_%s_dy" % side] = -L * 0.20 * k        # knee up
                pose["leg_%s_sy" % side] = 1.0 - 0.26 * k
        if "skirt" in p.parts:
            pose["skirt"] = 0.10 * g + 0.08 * g * math.sin(ph - math.pi / 2)
            pose["skirt_sx"] = 1.0 + 0.07 * g * abs(s)
        # bent arms, fists in front of the body, pumping against the legs
        pose["uarm_R"] = -0.16 * g - 0.18 * g * s
        pose["uarm_L"] = 0.16 * g - 0.18 * g * s
        pose["larm_R"] = 0.22 + (1.25 + 0.30 * s) * g
        pose["larm_L"] = -0.22 - (1.25 - 0.30 * s) * g
        # the push-off lifts the body: lowest when a foot lands (legs apart), highest in between
        rdy = L * g * (0.06 * s * s - 0.05)
        pose["head_dy"] = 2.5 * g * (s * s)
        pose["head"] = 0.05 * g - 0.02 * g * c
        pose["torso"] = 0.09 * g
        return pose, rdy, 0.02 * g * s

    def profile(self, cid):
        p = self.profiles.get(cid)
        if p is None:
            import profile2d
            p = profile2d.ProfilePerson(self.plan.chars[cid], self.sprite_ppu * 0.8)
            self.profiles[cid] = p
        return p

    def animal(self, cid):
        a = self.animals.get(cid)
        if a is None:
            import animals2d
            a = animals2d.Animal(self.plan.chars[cid], self.sprite_ppu * 0.8)
            self.animals[cid] = a
        return a

    def is_animal(self, cid):
        return (self.plan.chars[cid].get("base") or "") in ANIMAL_BASES

    def breeze(self, st, x, t):
        """🍃 living places: out of doors the open hair stirs a little in the same breeze that moves the trees (an
        angle, added to the swing the hair already has from the head's own movement)"""
        if not scenery.WIND or st.bg in scenery.INTERIORS or st.bg in ("plain", "image", "studio"):
            return 0.0
        return 0.035 * wind.sway("bamboo", x, t)

    def background(self, st):
        # a scene at one of your imported places brings its own picture (else the video's uploaded picture)
        # (🌐 a scene with reference pictures: the one of this moment - set by shot_at)
        image = getattr(st, "shot_image", None) or st.s.get("bgImage") or self.plan.P.get("bgImage")
        key = (st.bg, st.time, json.dumps(st.s.get("props", []), sort_keys=True), image if st.bg == "image" else None)
        b = self.bgs.get(key)
        if b is not None and len(self.bgs) > 4:
            self.bgs[key] = self.bgs.pop(key)          # (used now: it goes to the end of the line)
        if b is None:
            # (painted places are big: only the last few stay in memory - the others are loaded again from the kept
            # places when their sentence comes)
            pics = [k for k in self.bgs if k[3] is not None]
            for old in pics[:-3]:
                self.bgs.pop(old, None)
            for old in list(self.bgs)[:-7]:
                self.bgs.pop(old, None)
            # painted sharp enough for the closer shots too (at wide-shot resolution the close-ups blew it up 3-4x
            # into a blur; the reference keeps its backgrounds clear, only a little soft)
            ppu = max(0.25, self.k_wide * 1.7)
            args = (st.bg, st.time, st.s.get("props", []), ppu, self.plan.P.get("bgColor") or "#8ecae6", image,
                    11 + (shash(st.bg) % 50))
            b = self.bg_from_gallery(args)
            if b is None:
                # 🤲 planks somebody saws in this scene are painted without their saw (it is in the worker's hand)
                import things as _things
                _things.NO_SAW_AT = {int(round(q[1])) for q in Stage.prop_spots(args[2], st.bg) if q[0] == "wood" and q[4].get("inUse")}
                try:
                    b = scenery.paint(*args[:6], seed=args[6])
                finally:
                    _things.NO_SAW_AT = set()
                self.bg_to_gallery(args, b)
            self._bg_uid = getattr(self, "_bg_uid", 0) + 1
            b["_uid"] = "bg%d" % self._bg_uid
            self.bgs[key] = b
        return b

    # ------------------------------------------------------------------ painted places are kept for next time
    # A place painted once (the same place, time of day, objects, picture size and drawing code) is kept as a file
    # in App_Data/cache/places and loaded instead of being painted again - by every render process of this video
    # and by every later video. Like a cache: the first time it is made, afterwards it is used. Deleting the
    # folder (or one file) only means that place is painted once more.
    def _bg_gallery_file(self, args):
        try:
            frames = self.plan.P.get("framesDir") or ""
            root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(frames)))) if frames else ""
            if not root or os.path.basename(root).lower() != "app_data":
                return None
            folder = os.path.join(root, "cache", "places")
            here = os.path.dirname(os.path.abspath(__file__))
            code = [(n, os.path.getsize(os.path.join(here, n)), int(os.path.getmtime(os.path.join(here, n))))
                    for n in ("scenery.py", "draw.py")]
            image = args[5]
            stamp = [os.path.getsize(image), int(os.path.getmtime(image))] if image and os.path.exists(image) else None
            import draw as _draw
            sig = json.dumps([args, code, stamp, scenery.LOOK, round(getattr(_draw, "INK_K", 1.0), 4)] +
                             (["water"] if scenery.WATER else []) + (["wind"] if scenery.WIND else []),
                             sort_keys=True, default=str)
            import hashlib
            import re
            name = "%s-%s-%s" % (re.sub(r"[^a-z0-9]", "", str(args[0]).lower())[:20] or "place", args[1],
                                 hashlib.sha1(sig.encode("utf-8")).hexdigest()[:16])
            return os.path.join(folder, name)
        except Exception:
            return None

    def bg_from_gallery(self, args):
        base = self._bg_gallery_file(args)
        if not base or not os.path.exists(base + ".json") or not os.path.exists(base + ".back.png"):
            return None
        try:
            with open(base + ".json", encoding="utf-8") as fh:
                info = json.load(fh)
            back = Image.open(base + ".back.png")
            back.load()
            front = None
            if info.pop("has_front", False):
                front = Image.open(base + ".front.png")
                front.load()
            info["water_mask"] = None
            if info.pop("has_water", False):                 # 🌊 where the painted water moves
                wm = Image.open(base + ".water.png")
                wm.load()
                info["water_mask"] = wm.convert("L")
            info["movers"], info["clouds"], info["sky_mask"] = [], None, None
            if info.pop("has_wind", False):                  # 🍃 what sways and drifts in this place
                wind.load(base + ".wind.zip", info)
            info["lights"] = [tuple(tuple(v) if isinstance(v, list) else v for v in li) for li in info.get("lights", [])]
            info["back"], info["front"] = back.convert("RGBA"), (front.convert("RGBA") if front is not None else None)
            os.utime(base + ".json", None)            # "used now": the oldest unused ones are cleared first
            if mp.current_process().name == "MainProcess" and (args[0], args[1]) not in self.__dict__.setdefault("_bg_said", set()):
                self._bg_said.add((args[0], args[1]))        # (said once, not by every render process)
                log("Place '%s' (%s): painted before - used from the kept places instead of painting it again" % (args[0], args[1]))
            return info
        except Exception:
            return None                               # an unreadable file: paint it again

    def bg_to_gallery(self, args, b):
        base = self._bg_gallery_file(args)
        if not base:
            return
        try:
            os.makedirs(os.path.dirname(base), exist_ok=True)
            tmp = "%s.%d.tmp" % (base, os.getpid())
            b["back"].save(tmp + ".back.png", compress_level=1)
            if b.get("front") is not None:
                b["front"].save(tmp + ".front.png", compress_level=1)
            if b.get("water_mask") is not None:
                b["water_mask"].save(tmp + ".water.png", compress_level=1)
            has_wind = bool(b.get("movers")) or b.get("clouds") is not None
            if has_wind:
                wind.save(tmp + ".wind.zip", b)
            info = {k: v for k, v in b.items()
                    if k not in ("back", "front", "water_mask", "movers", "clouds", "sky_mask") and not k.startswith("_")}
            info["has_front"] = b.get("front") is not None
            info["has_water"] = b.get("water_mask") is not None
            info["has_wind"] = has_wind
            with open(tmp + ".json", "w", encoding="utf-8") as fh:
                json.dump(info, fh)
            # (several render processes paint the same place at once the first time: whole files are swapped in)
            for ext in (".back.png", ".front.png", ".water.png", ".wind.zip", ".json"):
                if os.path.exists(tmp + ext):
                    os.replace(tmp + ext, base + ext)
            files = sorted((f for f in os.listdir(os.path.dirname(base)) if f.endswith(".json")),
                           key=lambda f: os.path.getmtime(os.path.join(os.path.dirname(base), f)))
            for old in files[:-200]:                  # keep the 200 used last
                for ext in (".json", ".back.png", ".front.png", ".water.png", ".wind.zip"):
                    try:
                        os.remove(os.path.join(os.path.dirname(base), old[:-5] + ext))
                    except OSError:
                        pass
        except Exception:
            pass                                      # no gallery file: the place is simply painted next time too

    @staticmethod
    def wall_x(st):
        """how far from the middle somebody may walk where the place does not go on: a room's wall, or the edge
        of a picture background (beyond it there is only its blurred filler)"""
        if st.bg == "image":
            return scenery.image_extent()[1] - 300
        return WALL_X

    @staticmethod
    def tiles(st):
        """outdoors the painted background repeats sideways (mirrored, so the seams match), so somebody walking
        a long way stays in the picture; a room or an uploaded picture has edges"""
        return st.bg not in scenery.INTERIORS and st.bg != "image"

    def place(self, bg, box, tile, t, keep=True):
        """the camera's picture (RGBA) of the part `box` of a painted place at moment t - with what moves in it:
        🌊 the waves in its water, 🍃 its drifting clouds and swaying trees. `keep`: remember the still picture for
        the next frame (the place being shown; not one that is only fading out)."""
        live = wind.alive(bg)
        if live:
            wind.prepare(bg)                      # (once: the swaying things come out of the still picture)
        if bg.get("water"):
            water.apply(bg, t)                    # the waves of this moment, in the painted water
        img = self.sample_bg(bg, "back", box, tile) if keep else self._sample_bg(bg["back"], bg, "back", box, tile)
        img = img.convert("RGBA")
        if live:
            wind.draw(img, bg, t, box, tile)
        return img

    def sample_bg(self, bg, layer, box, tile):
        """the part `box` (painted-image pixels) of a background layer, scaled to the frame. Outside the painted
        width it continues with mirrored copies: ... | mirror | painting | mirror | painting | ..."""
        img = bg[layer]
        W, H = self.W, self.H
        x0, y0, x1, y1 = box
        w = img.width
        # speed: while the camera stands still the scaled background is the same picture - keep the last one
        # (each painted place has its own number: one that left the memory must not be mistaken for a new one)
        key = (bg.get("_uid") or id(img), layer, round(x0, 2), round(y0, 2), round(x1, 2), round(y1, 2), tile,
               bg.get("_water_i") if layer == "back" else None)        # (🌊 moving water: a new picture of the place)
        cache = self.__dict__.setdefault("_bg_cache", {})
        hit = cache.get(layer)
        if hit is not None and hit[0] == key:
            return hit[1].copy()
        out = self._sample_bg(img, bg, layer, box, tile)
        cache[layer] = (key, out)
        return out.copy()

    def _sample_bg(self, img, bg, layer, box, tile):
        W, H = self.W, self.H
        x0, y0, x1, y1 = box
        w = img.width
        if not tile or (x0 >= 0 and x1 <= w):
            return img.resize((W, H), Image.BILINEAR, box=box, reducing_gap=2.0)
        mir = bg.get(layer + "_mirror")
        if mir is None:
            mir = img.transpose(Image.FLIP_LEFT_RIGHT)
            bg[layer + "_mirror"] = mir
        iy0, iy1 = max(0, int(math.floor(y0))), min(img.height, int(math.ceil(y1)) + 1)
        ix0, ix1 = int(math.floor(x0)), int(math.ceil(x1)) + 1
        strip = Image.new(img.mode, (ix1 - ix0, iy1 - iy0))
        u = ix0
        while u < ix1:
            m = u % (2 * w)
            if m < w:
                src, sx, n = img, m, min(w - m, ix1 - u)
            else:
                src, sx, n = mir, m - w, min(2 * w - m, ix1 - u)
            strip.paste(src.crop((sx, iy0, sx + n, iy1)), (u - ix0, 0))
            u += n
        return strip.resize((W, H), Image.BILINEAR, box=(x0 - ix0, y0 - iy0, x1 - ix0, y1 - iy0))

    # the colour grade of the finished frame, by the time of day - measured against reference.mp4's night frames
    # (60 frames): ours had lifted blacks (p2 0.070 vs 0.038), dull highlights (p98 0.40 vs 0.54), too little
    # contrast (0.088 vs 0.124), a bit too much colour (0.47 vs 0.41) and an orange cast (R-B +4.8 vs +1.3).
    # (black point, white point, gamma, saturation, red, green, blue gains)
    GRADES = {
        "night":   (0.035, 0.80, 1.08, 0.88, 0.99, 0.98, 1.00),
        # rooms at night: the reference's are dark, greyish and grimy (ours were bright warm brown: luma 0.31, R-B +19)
        "night_in": (0.07, 0.80, 1.18, 0.72, 0.95, 0.99, 1.05),
        "spooky":  (0.035, 0.82, 1.08, 0.85, 0.97, 0.99, 1.03),
        "evening": (0.030, 0.92, 1.03, 0.95, 1.00, 0.99, 1.00),
        # (2026-11-29, the user: "real colours - not reddish, greenish, yellow": the day had a warm push - red up 2 %,
        # green and blue down - and a hard black point that deepened every colour. Daylight is neutral now.)
        "day":     (0.060, 0.98, 1.00, 1.00, 1.00, 1.00, 1.00),
    }

    def grade(self, img, time):
        g = self.GRADES.get(time)
        if g is not None and getattr(self.plan, "look", "") == "comic":
            # measured against reference4.mp4: our comic pictures were stronger in colour (63 against 48) and warmer
            # (red over blue 25 against 16) - a little less colour, a touch cooler
            b0_, w0_, gam_, sat_, kr_, kg_, kb_ = g
            g = (b0_, w0_, gam_, sat_ * 0.84, kr_ * 0.975, kg_, kb_ * 1.045)
        if g is None or img is None:
            return img
        b0, w0, gam, sat, kr, kg, kb = g
        luts = []
        for k in (kr, kg, kb):
            lut = []
            for v in range(256):
                x = max(0.0, min(1.0, (v / 255.0 - b0) / max(0.05, w0 - b0)))
                x = x ** gam
                lut.append(int(max(0, min(255, round(x * k * 255)))))
            luts += lut
        out = img.point(luts)
        if abs(sat - 1.0) > 1e-3:
            from PIL import ImageEnhance
            out = ImageEnhance.Color(out).enhance(sat)
        return out

    def sample_matrix(self, si, tm):
        sample = getattr(self.plan, "sample", None)
        if not sample:
            return None
        cache = self.__dict__.setdefault("_sample_mx", {})
        if si not in cache:
            if self.__dict__.get("_sample_busy"):
                return None                                  # (the picture being measured: as it is)
            import style_match
            sc = self.plan.scenes[si]
            t0, t1 = float(sc.get("start", 0.0)), float(sc.get("end", 0.0))
            self._sample_busy = True
            try:
                own = self.render_scene(si, t0 + min(1.0, max(0.0, t1 - t0) / 2))
                cache[si] = style_match.matrix_for(own.convert("RGB").resize((192, 108), Image.BILINEAR), sample, day=(tm == "day"))
            except Exception:
                cache[si] = None                             # the scene keeps the type's own colours
            finally:
                self._sample_busy = False
        return cache[si]

    def _vignette(self):
        W, H = self.W, self.H
        small = Image.new("L", (160, 90), 0)
        d = ImageDraw.Draw(small)
        for i in range(40):
            k = i / 40
            d.ellipse((-40 + k * 60, -30 + k * 34, 200 - k * 60, 120 - k * 34), fill=int(255 * (k ** 1.6) * 0.0 + 0))
        # simple radial: darker at the corners
        v = Image.radial_gradient("L").resize((W, H), Image.BILINEAR)
        # (mild, like the reference: the corners only a little darker - it was nearly half dark in the corners)
        alpha = v.point(lambda x: int(max(0, (x - 140)) * 0.5))
        out = Image.new("RGBA", (W, H), (0, 0, 0, 255))
        out.putalpha(alpha)
        return out

    # ------------------------------------------------------------------ camera
    def camera(self, st, t):
        """where the camera looks (centre x, centre y, view height, shot). The raw framing follows the
        characters exactly; here it is smoothed like a camera operator would - it eases after a character who
        starts or stops instead of jumping with them. Every frame is still worked out on its own (the frames are
        drawn by several processes in any order): the smoothing is a weighted look back over the last half
        second of the same shot, so a cut stays a clean cut."""
        cx, cy, vh, sh = self.camera_raw(st, t)
        if self.plan.mode == "preview":
            return cx, cy, vh, sh
        sw, sx, sy, sv = 1.0, cx, cy, vh
        for i in range(1, 6):
            tt = t - 0.1 * i
            if tt < sh[0]:
                break
            c2 = self.camera_raw(st, tt)
            if c2[3] != sh:
                break
            w = math.exp(-0.1 * i / 0.2)
            sw += w
            sx += c2[0] * w
            sy += c2[1] * w
            sv += c2[2] * w
        cx, cy, vh = sx / sw, sy / sw, sv / sw
        # locked off like the reference's camera: its shots hold perfectly still (the slow, eased moves are the
        # establishing pan at a new place and following people who walk) - the hand-held wobble is gone
        return cx, cy, vh, sh

    def new_place(self, st):
        """the first scene, or the story moved somewhere else / to another time of day"""
        if st.si == 0:
            return True
        p = self.stages[st.si - 1]
        return p.bg != st.bg or p.time != st.time

    def camera_raw(self, st, t):
        sh = st.shot_at(t)
        a, b, kind, target, other = sh
        prog = (t - a) / max(0.01, b - a)
        gv = self.give_at(st, t)
        if gv and gv[3] > 0 and gv[0] in st.actors and gv[1] in st.actors:
            # 🎁 something is handed over: the picture holds the one who gives and the one who gets it (a close-up
            # of the giver showed an arm leaving the picture)
            ga, gb = st.actors[gv[0]], st.actors[gv[1]]
            xa, xb = self.actor_x(st, ga, t), self.actor_x(st, gb, t)
            hmax = max(self.char_height(gv[0]), self.char_height(gv[1]))
            span = abs(xa - xb) + 620
            vh = max(hmax * 0.78, span * self.plan.H / self.plan.W)
            return (xa + xb) / 2, -hmax + 0.42 * vh, vh, sh
        if kind in ("wide",) or target is None or target not in st.actors:
            # frame everyone who is in the scene; somebody coming in is framed on the spot they walk to, so
            # the picture waits for them and they walk into it (not a camera that already shows them far off)
            xs, movers = [], []
            for c, ac in st.actors.items():
                cur, clt, _ = ac.action_at(t)
                if cur == "offstage":
                    if ac.on_at < b:
                        xs.append(ac.x)      # comes in during this shot: keep the spot free for them
                    continue
                if cur in ("enter", "exit"):
                    # (… and somebody walking out is not followed: the picture stays and they leave it)
                    xs.append(ac.x)
                    continue
                x_, _, v_ = self.actor_motion(st, ac, t)
                xs.append(x_)
                if cur in TRAVEL and cur != "exit" and v_ > 1:
                    # the camera lets them get going, then slowly gives them room ahead
                    movers.append(ac.facing * min(1.0, v_ / SPEED.get(cur, 470)) * ease(clt / 1.6))
            xs = xs or [0]
            cx = (min(xs) + max(xs)) / 2
            span = (max(xs) - min(xs)) + 900
            vh = max(1500, min(2800, span * 9 / 16 + 600))
            if self.plan.H > self.plan.W:
                vh = max(vh, (span + 500) * self.plan.H / self.plan.W)
            cy = -vh / 2 + 140
            if not st.actors:
                # nobody on screen (the narrator describes a place): show the place itself - the ground with what
                # lies on it (a canal, a ghat, a cart), not the air above where people would stand
                vh = 2000.0
                cy = -vh / 2 + 330
            # 🏠 a room with things standing on its floor (a pile of books, a stove, a chair): the wide shot shows the
            # floor - framed from the knees up, everything on the floor was cut off at the bottom edge of the picture
            floor_things = st.bg in scenery.WALLED and any(
                not p.get("hidden") and (p.get("image") or (p.get("name") or "") in scenery.INDOOR_PROPS) for p in st.s.get("props", []))
            # 👶 … and so does a scene with a small child or a baby in it: from the adults' knees up, the baby was a
            # head at the bottom edge
            heights = [self.char_height(c) for c in st.actors if not self.is_animal(c)]
            small = bool(heights) and min(heights) < 0.6 * max(heights)
            # 📏 out of doors the wide shot shows the people whole, standing among the houses and trees at their real
            # size (2026-11-29, the user: "they look like monsters, taller than a house or a tree"): framed from the
            # knees up at 75 % of the picture's height a person towered over everything behind. As reference.mp4's
            # village shots: a grown-up about half the picture high.
            outdoor = st.bg not in scenery.INTERIORS and st.bg not in ("plain", "studio", "image", "sky")
            if outdoor and heights and self.plan.W >= self.plan.H:
                vh = max(vh, 2.15 * max(heights))      # (2.15: room for the houses' roofs above the heads)
                cy = -vh / 2 + 140
            # 🏠 an object the story names stands beside the acting area: with one or two people the picture is wide
            # enough to show it (it used to be a sliver at the edge, or outside the picture)
            beside = [p for p in st.s.get("props", []) if not p.get("hidden") and (p.get("pos") or "auto") in ("auto", "left", "right")
                      and (p.get("name") or "") not in ("sun", "moon", "clouds", "rainbow", "birds", "kite", "fog", "river", "road", "mountain", "hill", "canal")]
            if beside and len(st.actors) <= 2 and st.bg not in scenery.WALLED and self.plan.W >= self.plan.H:
                vh = max(vh, 2100.0)
                floor_things = True
            if self.plan.W >= self.plan.H and st.actors and not floor_things and not small and not any(self.is_animal(c) for c in st.actors):
                # people standing and talking: framed from the knees up like the reference's two-shots (the whole
                # body small in the middle of a lot of ground looked far away). How tight = the share of the last
                # second of this shot in which everybody stood: the framing eases in over a second when the last
                # walker stops and out again when somebody starts (worked out per frame - the camera stays stateless)
                looks = [t - 0.1 * i for i in range(11)]
                q = sum(self.all_standing(st, max(tt, a)) for tt in looks) / len(looks)
                if q > 0:
                    q = ease(q)
                    # (out of doors only a little closer: the place and its real sizes stay in the picture)
                    tight, rise = (0.07, 110) if outdoor else (0.2, 300)
                    vh *= 1 - tight * q
                    cy = -vh / 2 + 140 - rise * q      # the bottom edge rises toward the knees
            vw = vh * self.plan.W / self.plan.H
            if movers:
                # travelling: the camera tracks them with more room ahead than behind (where they are going)
                cx += sum(movers) / len(movers) * min(vw * 0.12, max(0.0, vw / 2 - span / 2 + 250))
            cx, vh = self.opening_move(st, sh, t, cx, vh, vw)
            return cx, cy, vh, sh
        act = st.actors[target]
        H = self.char_height(target)
        x = self.actor_x(st, act, t)
        cur, clt, _ = act.action_at(t)
        if cur in BIG_MOVES and kind in ("medium", "close", "ots"):
            kind = "full"
        if self.is_animal(target) and (act.spec.get("base") == "snake") and (cur in ("sleep", "sit") or cur in TRAVEL):
            kind = "full"            # a snake lying on the ground: show all of it
        sit_drop = 0.0
        baby = not self.is_animal(target) and getattr(self.person(target), "base", "") == "baby" and self.baby_sits(cur)
        if (cur in ("sit", "sleep") or baby) and not self.is_animal(target):
            # the camera follows the character down when they sit
            # (by exactly as far as the body goes down in the sit pose - the old fixed 0.8 of the leg was further
            # than a body that rests on its folded legs sinks, so a seated close-up cut the head off at the top)
            pt = self.person(target)
            Lg = pt.leg_len
            down = Lg * 0.8 if (baby or cur == "sleep") else max(Lg * 0.25, Lg - getattr(pt, "lap_h", Lg * 0.2) * 0.94)
            if cur == "sit" and not baby and getattr(act, "seat", None):
                seat_h_ = self.seat_hips(act, pt)                 # 🪑 on a seat the body goes down to the seat only
                if seat_h_:
                    down = Lg - seat_h_
            sit_drop = down * (1.0 if baby else ease(clt / 0.6)) * float(act.spec.get("size") or 1.0)
            if cur == "sit" and self.stool_sitter(target):   # on a stool the body goes down less
                sit_drop *= self.STOOL_DROP / 0.8
        if cur == "sleep" and not baby and not self.is_animal(target) and not self.is_photo(target) and not self.is_ghost(act):
            # 🛏 somebody lying asleep is as long as they are tall: the shot shows the whole of them on the bed (a
            # shot framed for a standing body showed a pillow and a stretch of blanket)
            vh = max(H * 0.8, H * 1.6 * self.plan.H / self.plan.W)
            return x, -vh * 0.34, vh, sh
        if kind == "full":
            vh = H * 1.35 if cur != "fall" else H * 1.6
            cy = -H * 0.52
            if cur in ("jump", "celebrate", "dance"):
                vh, cy = vh * 1.22, cy - 0.13 * H        # (room above the head for the jump)
            # 👥 somebody taller stands close by (a child speaks, the mother beside it): the shot takes in their head too
            # - framed on the child alone, the adult was a body without a head
            near = [self.char_height(c) for c, o in st.actors.items()
                    if c != target and o.action_at(t)[0] != "offstage" and abs(self.actor_x(st, o, t) - x) < 760 and not self.is_animal(c)]
            if near and max(near) > H * 1.12:
                tall = max(near)
                vh, cy = max(vh, tall * 1.3), -tall * 0.5
            if self.is_animal(target):
                an = self.animal(target)
                vh = max(vh, an.width * 1.15 * self.H / self.W)
                cy = -vh * 0.42
                x += an.width * 0.12 * act.facing
        elif kind == "ecu":
            # extreme close-up: the face from the hair line to the chin fills the screen
            vh = max(300, H * ECU_H)
            cy = -H + ECU_TOP * H + vh / 2
        elif kind == "close":
            # (🔎 2026-11-29, the user: in the close shots the faces were "not clear", the lines seemed to move, a palm
            # looked bigger than natural: at 0.46 of the body the head filled more than half the picture, so the
            # drawing and the place behind it were enlarged 2-3 times past what they were painted for, and every small
            # movement of the head became a large one. Head and shoulders with room round them, as the reference.)
            vh = max(430, H * 0.58)
            cy = -H - 0.07 * vh + vh / 2
        else:   # medium / ots: waist up like the reference
            vh = H * 0.62
            cy = -H - 0.06 * vh + vh / 2
        if kind in ("close", "medium", "ots") and H < 600:
            cy -= 0.11 * vh          # babies / toddlers: their hair tuft sticks out above the head, keep it in frame
        cy += sit_drop
        # keep the face a little off-centre toward where the character looks
        cx = x + act.facing * vh * (0.06 if kind != "ecu" else 0.03)
        if kind == "ots" and other in st.actors:
            cx = x - act.facing * vh * 0.12
        # the reference's shots hold still; only the extreme close-up keeps its dramatic creep toward the face
        zoom = 1 + (0.025 * ease(prog) if kind == "ecu" else 0.0)     # (0.06: the slow creep toward the face read as "hypnotising")
        if kind == "full":
            cx, vh = self.opening_move(st, sh, t, cx, vh, vh * self.plan.W / self.plan.H)
        if kind != "ecu":
            cx = self.clean_edges(st, t, target, other if kind == "ots" else None, x, cx, vh / zoom)
        return cx, cy, vh / zoom, sh

    def draw_moving_props(self, dst, bg, st, t, k, to_screen, front):
        """🎞 the moving objects of this place (scenery.paint lists them in bg["anim"]), each at its spot, as tall as
        any imported object at that depth, in the light of the time of day - turned / moved / brightened for this
        moment by motion.frame (the same function the asset maker's previews use)"""
        todo = [a for a in (bg.get("anim") or []) if bool(a.get("front")) == front]
        if not todo:
            return
        import motion as _motion
        cache = self.__dict__.setdefault("_moving", {})
        tint = {"evening": (0.95, 0.82, 0.72), "night": (0.57, 0.62, 0.72), "spooky": (0.52, 0.58, 0.62)}.get(bg.get("time", st.time))
        for a in todo:
            try:
                key = (a["image"], bg.get("time", st.time))
                src = cache.get(key)
                if src is None:
                    src = Image.open(a["image"]).convert("RGBA")
                    if tint and front is False:          # (the ones in front are graded with the characters)
                        r, g, b, al = src.split()
                        src = Image.merge("RGBA", (r.point(lambda v: int(v * tint[0])), g.point(lambda v: int(v * tint[1])),
                                                   b.point(lambda v: int(v * tint[2])), al))
                    cache[key] = src
                w_units, h_units = scenery.image_prop_size(src, a["image"], a["s"])
                pw, ph = max(2, int(round(w_units * k))), max(2, int(round(h_units * k)))
                if pw > 4 * self.W or ph > 4 * self.H:
                    continue
                skey = (a["image"], bg.get("time", st.time), pw, ph)
                small = cache.get(skey)
                if small is None:
                    if len(cache) > 40:
                        cache.clear()
                    small = cache[skey] = src.resize((pw, ph), Image.LANCZOS)
                pic, dx, dy = _motion.frame(small, a["motion"], t + a.get("phase", 0.0), a.get("amount", 1.0), a.get("speed", 1.0))
                pad = (pic.width - pw) // 2
                sx, sy = to_screen(a["x"], a["base"])
                # a soft contact shadow where it stands (it does not move with a bounce or a float)
                sh = Image.new("RGBA", (max(4, int(pw * 0.9)), max(4, int(pw * 0.14))), (0, 0, 0, 0))
                ImageDraw.Draw(sh).ellipse((0, 0, sh.width - 1, sh.height - 1), fill=(0, 0, 0, 60))
                self._paste(dst, sh.filter(ImageFilter.GaussianBlur(max(1, 6 * k))), int(sx + dx * pw * 0.5 - sh.width / 2), int(sy - sh.height / 2))
                self._paste(dst, pic, int(round(sx - pw / 2 - pad + dx * pw)), int(round(sy - ph - pad + dy * ph)))
            except Exception:
                continue        # a picture that cannot be read is left out, like a still one

    @staticmethod
    def _paste(dst, img, left, top):
        """alpha-composites img onto dst at (left, top); what lies outside dst is cut off"""
        x0, y0 = max(0, left), max(0, top)
        x1, y1 = min(dst.width, left + img.width), min(dst.height, top + img.height)
        if x1 <= x0 or y1 <= y0:
            return
        dst.alpha_composite(img, (x0, y0), (x0 - left, y0 - top, x1 - left, y1 - top))

    def half_width(self, c, ac):
        """half of how wide a character is in the picture (stage units), arms and all - what must be wholly in the
        frame or wholly out of it"""
        if self.is_animal(c):
            return self.animal(c).width * float(ac.spec.get("size") or 1.0) * 0.5
        if (ac.spec.get("base") or "") == "ghost" or self.is_ghost(ac):
            return self.char_height(c) * 0.3          # a ghost is wide, not a slim body
        return self.char_height(c) * 0.13

    def clean_edges(self, st, t, target, keep, x, cx, vh):
        """a shot on one character must not slice a neighbour in half at the edge of the picture: the camera
        slides sideways (the target stays well inside) until every neighbour is either out of the picture or in
        it. `keep` = the over-the-shoulder partner, who is meant to be cut by the edge."""
        vw = vh * self.plan.W / self.plan.H
        spans = []
        low = (not self.is_animal(target)) and st.actors[target].action_at(t)[0] in ("sit", "sleep")
        for c, ac in st.actors.items():
            if c == target or c == keep:
                continue
            cur = ac.action_at(t)[0]
            if cur == "offstage" or cur in TRAVEL:
                continue
            hw = self.half_width(c, ac)
            ox = self.actor_x(st, ac, t)
            # next to a seated target a standing neighbour would be a body without a head: keep them out entirely
            headless = low and cur not in ("sit", "sleep") and not self.is_animal(c)
            spans.append((ox - hw, ox + hw, headless))
        if not spans:
            return cx

        def cut(c0):
            l, r = c0 - vw / 2, c0 + vw / 2
            n = 0
            for a0, b0, headless in spans:
                inside = max(0.0, min(b0, r) - max(a0, l)) / max(1.0, b0 - a0)
                if 0.04 < inside < (2.0 if headless else 0.96):
                    n += 1
            return n

        best, best_n = cx, cut(cx)
        if best_n == 0:
            return cx
        # the target keeps at least a quarter of the picture's width on each side
        lo, hi = x - vw * 0.25, x + vw * 0.25
        step = vw * 0.02
        for i in range(1, 26):
            for c1 in (cx + i * step, cx - i * step):
                if lo <= c1 <= hi:
                    n = cut(c1)
                    if n < best_n:
                        best, best_n = c1, n
            if best_n == 0:
                break
        return best

    NOT_STANDING = TRAVEL | {"offstage", "fall", "sit", "sleep", "jump", "dance", "fight"}

    def all_standing(self, st, t):
        """1 when everybody in the scene just stands (talks, gestures) at time t, else 0"""
        return 0 if any(ac.action_at(t)[0] in self.NOT_STANDING for ac in st.actors.values()) else 1

    def opening_move(self, st, sh, t, cx, vh, vw):
        """the first shot at a new place starts with a camera move that shows the place, then settles on the
        characters: outdoors a slow pan across the scenery (to the right in one scene, to the left in the next),
        indoors a slow push in from a wider view of the room"""
        if self.plan.mode == "preview" or not st.shots or sh is not st.shots[0] or not self.new_place(st):
            return cx, vh
        a, b = sh[0], sh[1]
        if b - a < 2.4:
            return cx, vh
        if any(ac.action_at(a)[0] in TRAVEL for ac in st.actors.values()):
            return cx, vh          # somebody is already on the move: the camera travels with them instead
        p = ease((t - a) / min(3.2, 0.75 * (b - a)))
        if self.tiles(st):
            side = 1 if st.si % 2 == 0 else -1
            cx -= side * (1 - p) * vw * 0.4
        else:
            vh *= 1 + 0.28 * (1 - p)
        return cx, vh

    def char_height(self, cid):
        if self.is_animal(cid):
            return self.animal(cid).height * float(self.plan.chars[cid].get("size") or 1.0)
        p = self.person(cid)
        return getattr(p, "frame_h", p.H) * float(self.plan.chars[cid].get("size") or 1.0)

    # ------------------------------------------------------------------ positions
    @staticmethod
    def _travel(action, dt, dur, k=1.0):
        """(distance along the facing direction, current speed) dt seconds into a travel segment"""
        spd = SPEED[action] * k
        if action == "enter":
            # walk in at a steady pace and slow down to a stop on the mark
            D = min(ENTER_FROM * k, spd * max(0.6, dur - 0.25))
            w = 0.55
            Tt = min(max(0.6, dur - 0.1), D / spd + w / 2)
            v = D / max(0.3, Tt - w / 2)
            if dt <= Tt - w:
                return v * dt - D, v
            tau = min(w, dt - (Tt - w))
            return v * (Tt - w) + v * (tau - tau * tau / (2 * w)) - D, max(0.0, v * (1 - tau / w))
        ta = 0.45 if action not in ("run", "chase") else 0.35       # speed up from standing
        if dt < ta:
            return spd * dt * dt / (2 * ta), spd * dt / ta
        return spd * (dt - ta / 2), spd

    # 🚶 coming in and going out the natural way (2026-11-22, the user: "when coming or going they move sideways -
    # only if the words say so, else it should move the proper way so that it looks natural"): a PERSON comes
    # from the back of the place toward the camera - small and far, then nearer and bigger - to their mark, on a
    # slight diagonal; going out they turn their back and walk away into the place, smaller and smaller, and fade.
    # Crossing the picture sideways is kept for "cross" (পার হয়ে / पार किया / passed by) and for animals.
    DEPTH_IN, DEPTH_OUT, DIAG = 2.6, 3.2, 240.0

    def depth_walker(self, act):
        """🚪 2026-11-23, the user: "they come from the middle of the frame - they should come from the left or right
        side, walking forwards … mother comes from home: from the home only". So people walk in from the SIDE of the
        picture and out to it, body turned the way they go (side view, real steps). Up from / away into the depth
        of the place go only: somebody who comes out of the house door or goes back in (act.door), and somebody
        the side view cannot draw (a turban, a sword … see side_walk) - for whom the other choice would be the body
        facing the camera while it slides sideways."""
        if self.plan.look == "comic" or self.is_photo(act.cid) or self.is_animal(act.cid):
            return False
        if (act.spec.get("base") or "") in ("baby", "toddler"):
            return False
        return act.door is not None or not self.side_walk(act.cid)

    def _io_time(self, action, a, b):
        if action == "approach":
            return min(self.APPROACH_T, max(0.6, b - a))
        return min(ENTER_T if action == "enter" else 2.6, max(0.6, b - a))

    # 🚶 a walk seen from the front: from how far back it starts (the longer the walk, the further), and how the way
    # is covered - at a steady walking pace, slowing down over the last steps
    APPROACH_T, APPROACH_D = 6.5, 2.8

    def _approach(self, a, b, t):
        """(0..1 of the way come, depth it started at)"""
        Tt = self._io_time("approach", a, b)
        u = max(0.0, min(1.0, (t - a) / Tt))
        return 1.0 - (1.0 - u) ** 1.35, min(self.APPROACH_D, 0.75 + 0.36 * Tt)

    def depth_state(self, st, act, t):
        """(extra depth, how visible 0..1, seen from behind) of a person coming in / going out at time t"""
        state = (0.0, 1.0, False)
        if not self.depth_walker(act):
            return state
        for a, b, action in act.segments:
            if a > t:
                break
            if action == "enter":
                u = min(1.0, (t - a) / self._io_time(action, a, b))
                e = u * u * (3 - 2 * u)
                D = act.door[1] if act.door else self.DEPTH_IN      # (out of the door: from where the house stands)
                state = (D * (1 - e), min(1.0, u / 0.12), False) if t <= b else (0.0, 1.0, False)
            elif action == "approach" and self.tiles(st):
                e, D = self._approach(a, b, t)
                state = (D * (1 - e), min(1.0, (t - a) / 0.3), False) if t <= b else (0.0, 1.0, False)
            elif action == "exit":
                u = min(1.0, (t - a) / self._io_time(action, a, b))
                if act.door:
                    # back into the house: to the door, and gone through it
                    e = u * u * (3 - 2 * u)
                    state = (act.door[1] * e, max(0.0, 1.0 - max(0.0, (u - 0.86) / 0.14)), True)
                else:
                    state = (self.DEPTH_OUT * u * u * (1.6 - 0.6 * u), max(0.0, 1.0 - max(0.0, (u - 0.62) / 0.38)), True)
            else:
                state = (0.0, 1.0, False)
        return state

    def actor_motion(self, st, act, t):
        """(x position, distance walked so far, current speed) at time t"""
        return self.actor_state(st, act, t)[:3]

    def actor_way(self, st, act, t):
        """the way somebody faces while going at time t (+1 right, -1 left): the way they set off, turned round at
        every wall they have reached since"""
        return self.actor_state(st, act, t)[3]

    def actor_state(self, st, act, t):
        """(x position, distance walked so far, current speed, way) at time t.

        🔁 One walk goes on where the last one ended (2026-11-21, the user: "in the same frame it is rewinding the
        scene … if there is no place make it round the room"). Every walk or run used to start again from the place
        the character had at the start of the scene - the king ran, and with the next sentence he was back at his
        throne and ran the same stretch again. And in a room the runner stopped dead at the wall and ran on the
        spot. Now: each stretch starts where the one before ended, and where the place has walls the runner turns
        round at the wall and comes back - round the room, as long as the words keep him running."""
        x = act.x
        way = act.facing
        dist = 0.0
        speed = 0.0
        k = SPEED_K.get(act.spec.get("base") or "", 1.0)
        walled = not self.tiles(st)
        limit = max(0.0, self.wall_x(st) - act.w / 2) if walled else None
        for a, b, action in act.segments:
            if a > t:
                break
            if action not in TRAVEL:
                continue
            dt = min(t, b) - a
            if action == "approach" and not (self.depth_walker(act) and self.tiles(st)):
                # (an animal, a baby, a photo person: the plain walk. And a room has no depth to come out of - its
                # floor is a strip along the wall: there a walk crosses the room, the body turned the way it goes)
                action = "walk"
            if action in ("enter", "exit", "approach") and self.depth_walker(act):
                # (into / out of the depth: only a short diagonal across - see depth_state)
                Tt = self._io_time(action, a, b)
                u = min(1.0, dt / Tt)
                e = u * u * (3 - 2 * u)
                spd = SPEED["walk"] * k
                if action == "approach":
                    e, D = self._approach(a, b, min(t, b))
                    way = act.facing
                    nx = act.x - way * self.DIAG * 0.6 * (D / self.DEPTH_IN) * (1 - e)
                    v = spd * min(1.0, (1.0 - u) / 0.12) if u < 1 else 0.0
                elif action == "enter" and act.door:
                    way = 1 if act.x >= act.door[0] else -1
                    nx = act.door[0] + (act.x - act.door[0]) * e
                    v = spd * (1.0 - max(0.0, (u - 0.8) / 0.2)) if u < 1 else 0.0
                elif action == "exit" and act.door:
                    way = 1 if act.door[0] >= x else -1
                    nx = x + (act.door[0] - x) * e
                    v = spd if u < 1 else 0.0
                elif action == "enter":
                    way = act.facing
                    nx = act.x - way * self.DIAG * (1 - e)
                    v = spd * (1.0 - max(0.0, (u - 0.8) / 0.2)) if u < 1 else 0.0
                else:
                    way = self.way_out(st, act)
                    nx = x + way * self.DIAG * e
                    v = spd if u < 1 else 0.0
                dist += spd * min(dt, Tt)
                speed = v if t < b else 0.0
                if t >= b:
                    x = act.x if action in ("enter", "approach") else nx
                    continue
                return nx, dist, speed, way
            if action == "cross":
                action = "walk"          # (crossing the picture: a plain walk to the side, nobody stops it)
            d, v = self._travel(action, dt, b - a, k)
            if action in ("enter", "exit"):
                # (coming in ends on the character's own mark; going out starts from where they stand now)
                if action == "exit":
                    way = self.way_out(st, act)
                    nx = x + way * d
                else:
                    way = act.facing
                    nx = act.x + way * d
                dist += abs(d) if action != "enter" else abs(d + min(ENTER_FROM * k, SPEED[action] * k * max(0.6, (b - a) - 0.25)))
                speed = v if t < b else 0.0
                if t >= b:
                    x = act.x if action == "enter" else nx
                else:
                    return nx, dist, speed, way
                continue
            # stop in front of the person ahead (a walk lasts the whole scene: before, the walker went straight
            # into the other character and on through them) - counted from where this one stands now
            # (only a WALK stops there: somebody who RUNS - a chase, a flight - runs on past and round the room; and
            # nobody stops for a small animal or a bird on the floor: before, a sparrow standing ahead held the
            # running king and his dog on the spot)
            cap = None
            if action == "walk" and way == act.facing:
                cap = self._room_ahead(st, act)
                if cap is not None:
                    cap = max(0.0, cap - (x - act.x) * act.facing)
            if cap is not None:
                soft = 90.0
                if d > cap - soft:
                    over = d - (cap - soft)
                    d = cap - soft * math.exp(-over / soft)
                    v *= math.exp(-over / soft)
            nx, nway = x, way
            if limit is not None and limit > 1.0:
                # a place with walls: at the wall the runner turns round and goes back (round the room)
                left = max(0.0, d)
                guard = 0
                while left > 1e-6 and guard < 64:
                    guard += 1
                    room = limit - nx * nway
                    if room >= left:
                        nx += nway * left
                        left = 0.0
                    else:
                        nx += nway * max(0.0, room)
                        left -= max(0.0, room)
                        nway = -nway
            else:
                # outdoors the background goes on (it repeats): the walker keeps going and the camera goes along
                nx = x + way * d
            dist += abs(d)
            speed = v if t < b else 0.0
            if t >= b:
                x, way = nx, nway
            else:
                return nx, dist, speed, nway
        return x, dist, speed, way

    @staticmethod
    def way_out(st, act):
        """🚪 the way somebody leaves the scene: away from the others, toward their own side of the picture. (They used
        to leave the way they faced - toward the people they talk to - and so walked straight through them.)"""
        others = [o.x for o in st.actors.values() if o is not act]
        if not others:
            return act.facing
        return -1 if act.x <= sum(others) / len(others) else 1

    @staticmethod
    def _room_ahead(st, act):
        """how far `act` can walk forward before standing a talking distance in front of the nearest other
        character ahead (None = nobody ahead: walk on)"""
        ahead = [o for o in st.actors.values() if o is not act and (o.x - act.x) * act.facing > 1
                 and ((o.spec.get("base") or "") not in ANIMAL_BASES or (act.spec.get("base") or "") in ANIMAL_BASES)]
        if not ahead:
            return None
        o = min(ahead, key=lambda a_: abs(a_.x - act.x))
        # ~ a talking distance between two people; an animal keeps its body length clear
        need = max(390.0, act.w / 2 + o.w / 2 + 60.0)
        if o.facing == act.facing and any(ac in GROUP_TRAVEL for (_, _, ac) in o.segments):
            # the one ahead goes the same way: they travel together. When the leader stops (at someone standing
            # further on) the follower stops behind it instead of walking into it.
            lead = Renderer._room_ahead(st, o)
            if lead is None:
                return None
            return lead + max(0.0, abs(o.x - act.x) - need)
        room = max(0.0, abs(o.x - act.x) - need)
        # both walking toward each other: each takes half of the room
        if o.facing == -act.facing and any(ac in ("walk", "run") for (_, _, ac) in o.segments):
            room /= 2.0
        return room

    def actor_x(self, st, act, t):
        return self.actor_motion(st, act, t)[0]

    # ------------------------------------------------------------------ one frame
    def frame(self, t, layers=False):
        """the finished frame; layers=True: (finished frame, background layer RGB, characters layer RGBA) - the
        layers for editing in DaVinci Resolve (background + characters on a see-through layer, no vignette)"""
        si = self.scene_index(t)
        img, bgl, top = self.render_scene(si, t, True) if layers else (self.render_scene(si, t), None, None)
        # scene changes are hard cuts, like every change of place / time in the reference (a dissolve laid the two
        # scenes over each other like ghosts); D = 0 switches the old dissolve off
        st = self.stages[si]
        D = 0.0
        other, k_mix = None, None
        if D > 0 and si + 1 < len(self.stages) and st.b0 - t < D and self.plan.mode != "preview":
            k = 1 - (st.b0 - t) / D
            # the next scene is shown frozen at its first moment (not "before" it starts: a character who walks
            # in was standing on its mark during the dissolve and then jumped back off-screen)
            other, k_mix, first = (si + 1, self.stages[si + 1].a0), k * 0.5, True
        elif D > 0 and si > 0 and t - st.a0 < D and self.plan.mode != "preview":
            k = (t - st.a0) / D
            other, k_mix, first = (si - 1, self.stages[si - 1].b0 - 1e-3), 0.5 + k * 0.5, False
        if other is not None:
            o = self.render_scene(other[0], other[1], layers)
            o_img, o_bg, o_top = o if layers else (o, None, None)
            if first:
                img = Image.blend(img, o_img, k_mix)
                if layers:
                    bgl, top = Image.blend(bgl, o_bg, k_mix), Image.blend(top, o_top, k_mix)
            else:
                img = Image.blend(o_img, img, k_mix)
                if layers:
                    bgl, top = Image.blend(o_bg, bgl, k_mix), Image.blend(o_top, top, k_mix)
        # fade in at the very start, fade out at the end
        if self.plan.mode != "preview":
            fade = 1.0
            if t < 0.4:
                fade = t / 0.4
            if self.plan.duration - t < 0.5:
                fade = min(fade, max(0.0, (self.plan.duration - t) / 0.5))
            if fade < 1.0:
                img = Image.blend(Image.new("RGB", img.size, (0, 0, 0)), img, fade)
                if layers:
                    # both layers go dark the same way (their colour, not their see-through-ness): put together
                    # again they give exactly the faded frame
                    bgl = Image.blend(Image.new("RGB", bgl.size, (0, 0, 0)), bgl, fade)
                    a = top.getchannel("A")
                    top = Image.blend(Image.new("RGBA", top.size, (0, 0, 0, 0)), top, fade)
                    top.putalpha(a)
        if getattr(self.plan, "logo", None) and self.plan.mode != "preview":
            img = self.stamp_logo(img)
        return (img, bgl, top) if layers else img

    def anim_time(self, t):
        """🎞 the time the characters are drawn at: t itself on ones; on twos the time of the first frame of each
        pair of frames, so one drawing is held for two frames (the frame-exact rule of hand-drawn TV cartoons)"""
        n = getattr(self.plan, "anim_step", 1)
        if n <= 1 or self.plan.mode == "preview":
            return t
        f = int(round(t * self.plan.fps))
        return (f - f % n) / float(self.plan.fps)

    def stamp_logo(self, img):
        """🏷 the channel's own logo (or its name) small in one corner, about 7 % of the picture high and a little
        see-through, as every reference video carries its channel's mark"""
        mark = getattr(self, "_logo_img", None)
        if mark is None:
            mark = self._logo_img = make_logo(self.plan.logo, img.size) or False
        if not mark:
            return img
        W, H = img.size
        m = int(H * 0.025)
        corner = self.plan.logo.get("corner") or "top-left"
        x = m if "left" in corner else W - mark.width - m
        y = m if "top" in corner else H - mark.height - m
        out = img.convert("RGBA")
        out.alpha_composite(mark, (x, y))
        return out.convert("RGB")

    def scene_index(self, t):
        for i, st in enumerate(self.stages):
            if st.a0 <= t < st.b0:
                return i
        return len(self.stages) - 1 if t >= (self.stages[-1].b0 if self.stages else 0) else 0

    def render_scene(self, si, t, layers=False):
        """the frame - and, for a scene with a 📐 reference picture, brought to that picture's light and colours"""
        out = self._render_scene(si, t, layers)
        st = self.stages[si]
        ref = getattr(st, "ref", None)
        if not ref or self.insert_at(st, t):
            return out
        try:
            import linepics
            luts = self.__dict__.setdefault("_ref_luts", {})
            if si not in luts:
                # one colour change for the whole scene, measured on its opening picture (the same in every render
                # process, so the colours do not change from frame to frame)
                first = self._render_scene(si, min(st.b0 - 0.01, st.a0 + 0.4), False)
                luts[si] = linepics.grade_lut(ref, first.convert("RGB").resize((96, 54), Image.BILINEAR))

            def grade(im):
                if im.mode == "RGBA":
                    a = im.getchannel("A")
                    g = im.convert("RGB").point(luts[si])
                    g.putalpha(a)
                    return g
                return im.convert("RGB").point(luts[si])
            if isinstance(out, tuple):
                return (grade(out[0]), grade(out[1])) + tuple(out[2:])
            return grade(out)
        except Exception:
            return out

    def _render_scene(self, si, t, layers=False):
        st = self.stages[si]
        W, H = self.W, self.H
        # ✏ the drawing of this moment: its place, and the objects whose word has been spoken
        set_now, set_before, set_w = self.set_at(st, t)
        if set_now is not None:
            st.bg, st.s["props"] = set_now["background"], set_now.get("props") or []
        ins = self.insert_at(st, t)
        if ins:
            # ✨ a cut-away: the picture of what is being spoken of fills the screen for those words
            try:
                img = self.insert_frame(st, ins, t)
                return (img, img.copy(), Image.new("RGBA", img.size, (0, 0, 0, 0))) if layers else img
            except Exception:
                pass                          # no cut-away: the scene itself is shown
        cx, cy, vh, shot = self.camera(st, t)
        # keep the view inside the painted background
        # (a picture background: inside the picture - outside it there is only its blurred filler)
        ex0, ex1, ey0, ey1 = scenery.image_extent() if st.bg == "image" else (scenery.X0, scenery.X1, scenery.Y0, scenery.Y1)
        max_h = (ey1 - ey0) * 0.97
        max_w = (ex1 - ex0) * 0.97
        vh = min(vh, max_h, max_w * H / W)
        k = H / vh
        vw = W / k
        tile = self.tiles(st)
        if not tile:
            cx = min(max(cx, ex0 + vw / 2 + 1), ex1 - vw / 2 - 1)
        cy = min(max(cy, ey0 + vh / 2 + 1), ey1 - vh / 2 - 1)
        # 🌐 the reference picture of this sentence is the place now; it changes softly into the next one
        shot_now, shot_before, shot_w = self.shot_at(st, t)
        st.shot_image = shot_now
        bg = self.background(st)
        bppu, bx0, by0 = bg["ppu"], bg["x0"], bg["y0"]
        box = ((cx - vw / 2 - bx0) * bppu, (cy - vh / 2 - by0) * bppu, (cx + vw / 2 - bx0) * bppu, (cy + vh / 2 - by0) * bppu)
        frame = self.place(bg, box, tile, t)
        if shot_before is not None:
            try:
                st.shot_image = shot_before
                old = self.background(st)
                frame = Image.blend(self.place(old, box, tile, t, False), frame, shot_w)
            except Exception:
                pass                              # a hard cut to the new picture
            finally:
                st.shot_image = shot_now
        if set_before is not None:
            # ✏ what the word names comes softly into the drawing (the drawing before it fades into this one)
            try:
                st.bg, st.s["props"] = set_before["background"], set_before.get("props") or []
                old = self.background(st)
                frame = Image.blend(self.place(old, box, tile, t, False), frame, set_w)
            except Exception:
                pass
            finally:
                st.bg, st.s["props"] = set_now["background"], set_now.get("props") or []
        # depth of field: close shots soften the background a little (the reference: still clearly readable)
        if shot[2] in ("close", "medium", "ots", "ecu"):
            # (less than before - 1.1 / 1.6 / 0.6: with the place already enlarged for a close shot, that much on top
            # made it a blur behind sharp people)
            # (🔎 clear: only the two closest shots soften the place, and only a little - a blur on every medium shot
            # made the whole video look out of focus)
            soft = {"close": 0.25, "ecu": 0.5}.get(shot[2], 0.0)
            if soft > 0:
                frame = frame.filter(ImageFilter.GaussianBlur(soft))

        def to_screen(x, y):
            return ((x - cx) * k + W / 2, (y - cy) * k + H / 2)

        if st.time in ("night", "spooky") and st.bg not in scenery.INTERIORS and st.bg not in ("plain", "image", "studio"):
            self.fireflies(frame, si, t, k, to_screen, cx)
        bg_layer = frame.convert("RGB") if layers else None            # the place alone (layer 1)
        top = Image.new("RGBA", (W, H), (0, 0, 0, 0)) if layers else None   # shadow + characters + front (layer 2)

        # 🎞 the objects that move (assets made with "🎨 Create an asset": a swaying flag, a bobbing boat …) are drawn
        # anew in every frame - behind the people here, the ones standing in front after them
        self.draw_moving_props(frame, bg, st, t, k, to_screen, front=False)

        # 🌙 (2026-11-29, measured on the night-story reference 1.mp4: its night places average 37-40 of 255 and are
        # neutral to slightly blue - R 36-40, G 36-39, B 35-44; ours averaged 71-85 and were a warm brown, R 30 over B.)
        # The PLACE of an outdoor night is brought down and cooled before the people are put into it, so the people
        # stay readable against it as they are in the reference; what is bright in the place - lit windows, lamps,
        # the moon - keeps its light. The story look only; day, evening and rooms are not touched.
        if self.plan.look == "story" and st.time in ("night", "spooky") and st.bg not in scenery.INTERIORS                 and st.bg not in ("plain", "studio", "image"):
            lut = self.__dict__.get("_night_lut")
            if lut is None:
                lut = self._night_lut = ([int(round(v * 0.56)) for v in range(256)] + [int(round(v * 0.62)) for v in range(256)]
                                         + [int(round(v * 0.74)) for v in range(256)],
                                        [int(max(0, min(255, (v - 120) * 255 / 90.0))) for v in range(256)])
            rgb = frame.convert("RGB")
            # (what is BRIGHT in the place keeps its own colour: by its brightness, not colour by colour - cooled
            # colour by colour, a lamp-lit doorway turned from warm yellow to red)
            keep = rgb.convert("L").point(lut[1])
            # (measured with shot_compare.py against the reference's 74 night shots: colour strength 79 against 110,
            # contrast 30 against 37 - darkening alone washed the night out. The darkened place gets its colour and a
            # little contrast back; the brightness stays where it was measured to match.)
            from PIL import ImageEnhance
            deep = ImageEnhance.Contrast(ImageEnhance.Color(rgb.point(lut[0])).enhance(1.35)).enhance(1.12)
            dark = Image.composite(rgb, deep, keep)
            if frame.mode == "RGBA":
                a_ = frame.getchannel("A")
                frame = dark.convert("RGBA")
                frame.putalpha(a_)
            else:
                frame = dark
        chars = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        # 🎞 on twos (comic2d, like reference4 / reference6) the characters are drawn at the time of the frame
        # before every 2nd frame - one drawing held for two frames - while the camera above keeps moving smoothly
        t = self.anim_time(t)
        # (the ones at the back of a ring of people first, so the nearer ones stand in front of them)
        order = sorted(st.actors.values(), key=lambda a: (-round(a.depth + self.depth_state(st, a, t)[0], 3), a.cid == shot[3], a.x))
        for act in order:
            if self.is_ghost(act) and not self.is_animal(act.cid):
                # a ghost is see-through and glows faintly (pale cyan halo round the body)
                g = Image.new("RGBA", (W, H), (0, 0, 0, 0))
                self._whole_alpha = 1.0
                try:
                    self.draw_actor(g, st, act, t, k, to_screen, shot)
                    gfade = self._whole_alpha
                finally:
                    self._whole_alpha = None
                if g.getbbox():
                    ghost_wisps(g, t, k)
                    if gfade < 0.999:
                        g.putalpha(g.getchannel("A").point(lambda v: int(v * max(0.0, gfade))))
                    a = g.getchannel("A")
                    # (a thin, faint rim of light: a wide bright one wrapped the figure in white, like a sheet)
                    halo = a.filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.GaussianBlur(max(2, 7 * k)))
                    hl = Image.new("RGBA", (W, H), (190, 235, 230, 0))
                    hl.putalpha(halo.point(lambda v: int(v * 0.3)))
                    chars.alpha_composite(hl)
                    chars.alpha_composite(g)
                continue
            self.draw_actor(chars, st, act, t, k, to_screen, shot)
        self.draw_moving_props(chars, bg, st, t, k, to_screen, front=True)

        # soft shadow on the wall behind (interiors, like the lamp-lit rooms in the reference)
        if bg.get("wall") is not None and chars.getbbox():
            a = chars.getchannel("A")
            sw = int(W * 0.06)
            sm = a.resize((W // 4, H // 4), Image.BILINEAR)
            sm = sm.filter(ImageFilter.GaussianBlur(9))
            sm = sm.resize((W, H), Image.BILINEAR)
            shadow = Image.new("RGBA", (W, H), (10, 6, 4, 0))
            # a soft, faint shadow (the reference's rooms hardly show one; a dark sharp double of every person looked
            # like a second figure on the wall)
            shadow.putalpha(sm.point(lambda v: int(v * 0.26)))
            frame.alpha_composite(shadow, (-sw, -int(H * 0.02)))
            if layers:
                top.alpha_composite(shadow, (-sw, -int(H * 0.02)))
        # night / evening colour grade on the characters (backgrounds are painted already graded)
        grade = scenery.CHAR_GRADE.get(bg.get("time", st.time), (1, 1, 1))
        if grade != (1.0, 1.0, 1.0):
            r, g, b, a = chars.split()
            r = r.point(lambda v: int(v * grade[0]))
            g = g.point(lambda v: int(v * grade[1]))
            b = b.point(lambda v: int(v * grade[2]))
            chars = Image.merge("RGBA", (r, g, b, a))
        # warm rim light from a lamp / fire in the scene: only on the side of each figure that faces the light and
        # fading with the distance to it (all round every figure it looked like an orange outline drawn on them)
        if bg.get("lights") and st.time != "day" and chars.getbbox():
            a = chars.getchannel("A")
            d = max(1, int(round(2 * k)))       # (a hair of light on the edge: the wide one read as a pale line drawn round the figure)
            right_edge = ImageChops.subtract(a, ImageChops.offset(a, -d, 0))   # pixels whose right neighbour is empty
            left_edge = ImageChops.subtract(a, ImageChops.offset(a, d, 0))
            sw, sh = W // 8, H // 8
            reach = Image.new("L", (sw, sh), 0)      # how strongly each place is lit (small, scaled up)
            side = Image.new("L", (sw, sh), 0)       # 255 where the light is to the right
            px, ps = reach.load(), side.load()
            lamps = [to_screen(lx, ly) for (lx, ly, _c, _r) in bg["lights"]]
            for yy in range(sh):
                for xx in range(sw):
                    best, bx = 0.0, 0.0
                    for (lx, ly) in lamps:
                        dist = math.hypot(xx * 8 - lx, (yy * 8 - ly) * 0.7) / (0.55 * W)
                        v = max(0.0, 1.0 - dist)
                        if v > best:
                            best, bx = v, lx
                    px[xx, yy] = int(255 * best)
                    ps[xx, yy] = 255 if bx > xx * 8 else 0
            reach = reach.resize((W, H), Image.BILINEAR)
            side = side.resize((W, H), Image.BILINEAR)
            edge = Image.composite(right_edge, left_edge, side)
            edge = ImageChops.multiply(edge, reach)
            rim = Image.new("RGBA", (W, H), (255, 176, 84, 0))
            rim.putalpha(edge.point(lambda v: int(v * 0.3)))
            chars.alpha_composite(rim)
        frame.alpha_composite(chars)
        if layers:
            top.alpha_composite(chars)
            # depth facts of this frame for the 🎥 Blender depth & light stage: where the floor line and the
            # characters' feet are on screen, and the painted lamps / fires (they become real lights there)
            fy = to_screen(0, bg.get("floor", -520))[1]
            cb = chars.getbbox()
            lights = []
            for (lx, ly, col, r) in bg.get("lights") or []:
                sx, sy = to_screen(lx, ly)
                if -0.2 * W < sx < 1.2 * W and -0.2 * H < sy < 1.2 * H:
                    lights.append([round(sx / W, 4), round(sy / H, 4), [int(c) for c in col[:3]], round(r * k / H, 4)])
            self.last_depth = {"scene": si, "floor": round(fy / H, 4), "feet": round(cb[3] / H, 4) if cb else None,
                               "left": round(cb[0] / W, 4) if cb else None, "right": round(cb[2] / W, 4) if cb else None,
                               "interior": bool(bg.get("interior")), "time": bg.get("time", st.time), "shot": shot[2],
                               "lights": lights[:8]}
        if bg.get("front") is not None:
            fr = self.sample_bg(bg, "front", box, tile)
            frame.alpha_composite(fr)
            if layers:
                top.alpha_composite(fr.convert("RGBA"))
        frame.alpha_composite(self.vignette)
        tm = bg.get("time", st.time)
        if bg.get("interior") and tm in ("night", "spooky", "evening"):
            tm = "night_in"
        out = self.grade(frame.convert("RGB"), tm)
        # 🎞 towards the sample video of this type: one colour matrix per scene (worked out from one finished picture
        # of the scene, the same one in every render process - so it never changes inside a scene)
        sm = self.sample_matrix(si, tm)
        if sm is not None:
            out = out.convert("RGB", sm)
        if layers:
            bg_layer = self.grade(bg_layer, tm) if bg_layer is not None else None
            if sm is not None and bg_layer is not None:
                bg_layer = bg_layer.convert("RGB", sm)
            if top is not None:
                a = top.getchannel("A")
                top = self.grade(top.convert("RGB"), tm)
                top = (top.convert("RGB", sm) if sm is not None else top).convert("RGBA")
                top.putalpha(a)
        return (out, bg_layer, top) if layers else out

    # ------------------------------------------------------------------ night effects
    def fireflies(self, frame, si, t, k, to_screen, cx=0.0):
        """little yellow-green lights drifting and blinking over the grass at night (as in the reference)"""
        rnd = random.Random(1000 + si * 31)
        lay = Image.new("RGBA", frame.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(lay)
        r = max(1.6, 7 * k)
        P = 5600.0           # they repeat every P units sideways, so a long walk keeps meeting new ones
        for _ in range(34):
            x0, y0 = rnd.uniform(-P / 2, P / 2), rnd.uniform(-900, 150)
            x0 += round((cx - x0) / P) * P
            ph = rnd.uniform(0, 6.28)
            sp = rnd.uniform(0.25, 0.55)
            x = x0 + 70 * math.sin(t * sp + ph) + 25 * math.sin(t * 1.7 + ph * 2)
            y = y0 + 45 * math.sin(t * sp * 1.3 + ph * 1.5)
            on = max(0.0, math.sin(t * rnd.uniform(1.2, 2.4) + ph)) ** 2
            if on < 0.05:
                continue
            sx, sy = to_screen(x, y)
            if -20 < sx < frame.width + 20 and -20 < sy < frame.height + 20:
                d.ellipse((sx - r * 3, sy - r * 3, sx + r * 3, sy + r * 3), fill=(190, 255, 110, int(70 * on)))
                d.ellipse((sx - r, sy - r, sx + r, sy + r), fill=(240, 255, 170, int(255 * on)))
        frame.alpha_composite(lay.filter(ImageFilter.GaussianBlur(max(0.8, r * 0.6))))
        frame.alpha_composite(lay)

    @staticmethod
    def is_ghost(act):
        return "float" in (act.spec.get("extras") or []) or act.spec.get("base") == "ghost"

    def shiver_lines(self, dst, p, x, y, k, t, size, to_screen):
        """little tremble strokes round a frightened character, flickering like hand-drawn ones"""
        d = ImageDraw.Draw(dst)
        Hh = p.H * size
        half = (p.sw + 190) * size          # outside the raised arms
        flick = int(t / 0.25) % 2
        w = max(2, int(round(4 * k)))
        for side in (-1, 1):
            for j, hy in enumerate((0.88, 0.70, 0.52, 0.34)):
                if (j + flick) % 2:
                    continue
                cx_, cy_ = to_screen(x + side * (half + 18 * j), y - Hh * hy)
                L = 34 * k * size
                d.line([(cx_, cy_ - L), (cx_ + side * 9 * k, cy_), (cx_, cy_ + L)], fill=(235, 238, 240, 230), width=w)
        # two small strokes above the head
        for dx in (-0.35, 0.35):
            if flick:
                hx, hy_ = to_screen(x + dx * p.sw * size, y - Hh - 40 * size)
                d.line([(hx - 6 * k, hy_ - 26 * k), (hx + 6 * k, hy_)], fill=(235, 238, 240, 230), width=w)

    @staticmethod
    def turn_k(act, t, travel, lead=0.0):
        """the turn where a side-view walk meets standing: x scale of the drawing, TURN_MIN … 1.
        A body that turns never gets thinner than it is deep: seen from the front it narrows to about six tenths of
        its width, there the drawing is switched, and the side view - the narrow view - opens from about 0.78.
        (The drawing used to narrow to a sliver, 0.12, and open again: a paper puppet turned on its stick.)
        The whole turn is short: TURN_TIME on the front drawing + TURN_SIDE_TIME on the side drawing.
        lead (seconds): the same turn that much AHEAD - the head turns first, the body follows."""
        segs = act.segments
        low = TURN_MIN_SIDE if travel else TURN_MIN_FRONT
        T_ = TURN_SIDE_TIME if travel else TURN_TIME
        door = getattr(act, "door", None) is not None

        def other(x):
            if door and (ac if travel else x) in ("enter", "exit", "approach"):
                return False        # (in / out through the house door is walked in FRONT view: nothing to turn)
            return x is not None and x != "offstage" and ((x in TRAVEL) != travel)
        for i, (a, b, ac) in enumerate(segs):
            if a <= t < b:
                k = 1.0
                if i > 0 and other(segs[i - 1][2]):
                    k = min(k, ease((t - a + lead) / T_))
                if i + 1 < len(segs) and other(segs[i + 1][2]):
                    k = min(k, ease((b - t - lead) / T_))
                return low + (1.0 - low) * k
        return 1.0

    def side_walk(self, cid):
        """Drawn people walk and run in side view: the body faces the way they go, the legs have knees, and under a
        lungi / saree / robe only the feet step out from the hem. (Walking in front view they slid sideways across
        the picture facing the camera, and the bare legs swung out of the cloth.) Only somebody carrying a thing in
        the hand keeps the front view - the side view has no drawing of the carried thing."""
        if self.is_photo(cid):
            return False
        if self.plan.look == "comic":
            return True
        p = self.person(cid)
        if p.carried() if hasattr(p, "carried") else None:
            return False
        # 👗 … and so does anybody whose look the side view cannot draw: it has no pot on the head, sword, shoulder bag,
        # shawl, flute or turban, no long beard, no loincloth, no ghagra or salwar with its dupatta, no curly or
        # (on a man) long hair - walking, such a person lost the thing or turned into somebody else. Staying the same
        # person comes before the better walk.
        spec = self.plan.chars.get(cid) or {}
        extras = set(spec.get("extras") or [])
        # (👑 the crown is drawn in side view since 2026-11-21: a king walks and runs like everybody else)
        if extras & {"pot", "sword", "bag", "shawl", "flute", "turban", "longbeard"}:
            return False
        if (spec.get("outfit") or "") in ("loincloth", "ghagra", "salwar"):
            return False
        hair = spec.get("hair") or ""
        if hair in ("curly", "spiky") or (hair == "long" and not getattr(p, "female", False)):
            return False
        return True

    # ------------------------------------------------------------------ 🛏 asleep
    LIE_DOWN = 1.6       # seconds of sitting down before somebody who goes to sleep lies down

    def falls_asleep_here(self, st, act, t):
        """True: this person's sleep begins in this scene (they were awake before it in this scene, or were not
        asleep - or not there - in the scene before); False: they were asleep already and just go on sleeping."""
        before = [seg for seg in act.segments if seg[1] <= t and seg[2] != "sleep"]
        if before:
            return True
        if st.si == 0:
            return True
        prev = self.plan.scenes[st.si - 1]
        was = [c for c in prev.get("cast", []) if c.get("id") == act.cid]
        return not was or (was[0].get("action") or "idle") != "sleep"

    def draw_sleeper(self, dst, st, act, p, t, ks, to_screen, x, y_off, alpha, talking, bed_only=False):
        """Somebody asleep lies down. The figure is drawn as it stands (arms at the sides, eyes closed), turned to lie
        flat and laid on what it sleeps on: a charpai - the rope-strung village cot - with a pillow and a cotton
        sheet up to the chest when the scene is indoors or has a bed, else a straw mat on the ground. The chest
        rises and falls with the breath. False = could not be drawn that way (the caller draws the old pose)."""
        try:
            pose, face, _, _, _ = self.natural_pose(st, act, p, t, "idle", 9.0, 99.0, False)
            pose = dict(pose)
            for key in list(pose):
                if key.startswith(("uarm_", "larm_", "hand_")) or key in ("head", "head_dy", "torso", "_give", "_far_busy"):
                    pose.pop(key)
            face = dict(face)
            face.update({"eyes": "closed", "expr": "neutral", "mouth": mouth_at(self.plan.cues, t) if talking else "X", "look": (0.0, 0.0)})
            side = max(64, min(2600, int(1500 * ks)))
            tmp = Image.new("RGBA", (side, side), (0, 0, 0, 0))
            draw_person(tmp, p, mul(T(side / 2.0, side - 8.0), S(ks, ks)), self.with_rest(p, pose), face, 1.0)
            box = tmp.getbbox()
            if not box or box[3] - box[1] < 12:
                return False
            fig = tmp.crop(box)
        except Exception as e:
            if not getattr(self, "_sleep_warned", False):
                self._sleep_warned = True
                log("a sleeper could not be drawn lying down (%s) - drawn sitting" % e)
            return False
        head_left = act.facing > 0                       # (the feet point the way the person was facing)
        fig = fig.rotate(90 if head_left else -90, expand=True, resample=Image.BICUBIC)
        breath = 1.0 + 0.018 * math.sin(2 * math.pi * t / 4.2 + (shash(act.cid) % 7))
        fig = fig.resize((fig.width, max(4, int(fig.height * breath))), Image.BICUBIC)
        fw, fh = fig.size
        gx, gy = to_screen(x, y_off)                     # the ground under the middle of the sleeper
        gx, gy = int(gx), int(gy)
        d = ImageDraw.Draw(dst)
        ink = (58, 40, 28, 255)
        lw = max(2, int(5 * ks))
        night = st.time in ("night", "spooky")
        if st.own_bed:
            # the charpai: four turned legs, a wooden frame, the woven rope bed seen from the side
            bed_h = int(0.34 * fh + 60 * ks)             # how high the lying surface is above the floor
            half = int(fw * 0.56 + 30 * ks)
            top = gy - bed_h
            thick = max(6, int(34 * ks))
            leg_w = max(5, int(26 * ks))
            wood, wood_dk, rope = (150, 104, 62, 255), (112, 74, 44, 255), (214, 190, 140, 255)
            for lx in (gx - half + leg_w, gx + half - 2 * leg_w):
                d.rectangle([lx, top - int(26 * ks), lx + leg_w, gy], fill=wood_dk, outline=ink, width=lw)
                d.ellipse([lx - lw, top - int(40 * ks), lx + leg_w + lw, top - int(12 * ks)], fill=wood, outline=ink, width=lw)
            d.rounded_rectangle([gx - half, top, gx + half, top + thick], radius=thick // 3, fill=wood, outline=ink, width=lw)
            d.rectangle([gx - half + leg_w * 2, top - max(3, int(10 * ks)), gx + half - leg_w * 2, top + lw], fill=rope, outline=ink, width=max(1, lw // 2))
            step = max(6, int(22 * ks))
            for rx in range(gx - half + leg_w * 2 + step, gx + half - leg_w * 2, step):
                d.line([rx, top - max(3, int(10 * ks)), rx - step // 2, top + lw], fill=(170, 146, 100, 255), width=max(1, lw // 3))
            # (a soft shadow on the floor under the bed)
            sh = Image.new("RGBA", dst.size, (0, 0, 0, 0))
            ImageDraw.Draw(sh).ellipse([gx - half, gy - int(14 * ks), gx + half, gy + int(22 * ks)], fill=(0, 0, 0, 70))
            dst.alpha_composite(sh.filter(ImageFilter.GaussianBlur(max(2, int(10 * ks)))))
            d = ImageDraw.Draw(dst)
            lie = top - max(3, int(10 * ks))             # the body rests on the ropes
            # the pillow under the head
            px0 = gx - fw // 2 - int(20 * ks) if head_left else gx + fw // 2 - int(0.20 * fw)
            d.rounded_rectangle([px0, lie - int(0.42 * fh), px0 + int(0.20 * fw) + int(20 * ks), lie + lw], radius=max(4, int(0.14 * fh)),
                                fill=(236, 228, 208, 255), outline=ink, width=lw)
        else:
            # a straw mat on the ground
            half = int(fw * 0.55 + 20 * ks)
            d.rounded_rectangle([gx - half, gy - max(4, int(16 * ks)), gx + half, gy + max(3, int(10 * ks))], radius=max(2, int(8 * ks)),
                                fill=(196, 168, 104, 255), outline=ink, width=lw)
            for rx in range(gx - half + int(30 * ks), gx + half, max(8, int(46 * ks))):
                d.line([rx, gy - max(4, int(16 * ks)), rx, gy + max(3, int(10 * ks))], fill=(160, 132, 76, 255), width=max(1, lw // 2))
            lie = gy - max(2, int(8 * ks))
        if bed_only:
            # (going to bed: only the bed / mat now - how far above the ground its top is, for the one sitting on it)
            return max(1, int((gy - lie) * 0.85)) if st.own_bed else 1
        # the sleeper, lying on it
        layer = Image.new("RGBA", dst.size, (0, 0, 0, 0))
        fx, fy = gx - fw // 2, lie - fh + int(0.06 * fh)
        layer.paste(fig, (fx, fy), fig)
        if st.own_bed:
            # the sheet: from the chest to the feet, following the body, hanging a little over the edge of the bed
            cloth = (150, 62, 52, 255) if not night else (128, 58, 56, 255)
            band = (222, 196, 120, 255)
            c0, c1 = (fx + int(0.30 * fw), fx + fw + int(8 * ks)) if head_left else (fx - int(8 * ks), fx + int(0.70 * fw))
            body = fig.split()[3].crop((c0 - fx if c0 > fx else 0, 0, min(fw, c1 - fx), fh))
            col = body.getbbox()
            y_top = fy + (col[1] if col else int(0.2 * fh)) - int(6 * ks)
            ld = ImageDraw.Draw(layer)
            ld.rounded_rectangle([c0, y_top, c1, lie + int(30 * ks)], radius=max(4, int(0.22 * fh)), fill=cloth, outline=ink, width=lw)
            edge = c0 if head_left else c1 - max(6, int(26 * ks))
            ld.rectangle([edge + (lw if head_left else 0), y_top + lw * 2, edge + max(6, int(26 * ks)) - (0 if head_left else lw), lie + int(30 * ks) - lw * 2], fill=band)
            for fold in (0.35, 0.62):
                fx2 = int(c0 + (c1 - c0) * fold)
                ld.line([fx2, y_top + int(0.2 * fh), fx2 + int(18 * ks), lie + int(20 * ks)], fill=(112, 44, 38, 255), width=max(1, lw // 2))
        if alpha < 1.0:
            layer.putalpha(layer.split()[3].point(lambda v: int(v * alpha)))
        dst.alpha_composite(layer)
        if not talking and int(t / 2.6 + (shash(act.cid) % 5)) % 2 == 0:
            # "z z" drifting up from the head, as the picture books show sleep
            hx = fx + (int(0.06 * fw) if head_left else int(0.94 * fw))
            ph = (t / 2.6) % 1.0
            for i, sz in enumerate((1.0, 0.72)):
                zs = max(5, int(34 * ks * sz))
                zx, zy = hx + int((20 + 46 * i) * ks + 30 * ks * ph), fy - int((30 + 70 * i) * ks + 60 * ks * ph)
                a = int(230 * (1.0 - ph))
                zl = Image.new("RGBA", dst.size, (0, 0, 0, 0))
                ImageDraw.Draw(zl).line([zx, zy, zx + zs, zy, zx, zy + zs, zx + zs, zy + zs], fill=(250, 250, 250, a), width=max(2, int(6 * ks * sz)))
                dst.alpha_composite(zl)
        return True

    # ------------------------------------------------------------------ characters
    def draw_actor(self, dst, st, act, t, k, to_screen, shot):
        cid = act.cid
        action, lt, ld = act.action_at(t)
        if action == "offstage":
            return                     # not come in yet
        if action in ("walk", "run", "chase") and lt > 0.6:
            # 🚶 somebody who cannot go on - the wall of the room, another person in the way - STANDS: breathing, blinking,
            # looking about. The walk used to go on for the whole scene, so two people stood frozen in mid-stride, one
            # on top of the other, for as long as the scene lasted.
            try:
                if abs(self.actor_motion(st, act, t)[2]) < 15:
                    action, lt = "idle", max(0.0, lt - 0.6)
            except Exception:
                pass
        x = self.actor_x(st, act, t)
        spec = act.spec
        size = float(spec.get("size") or 1.0)
        ghost = self.is_ghost(act)
        alpha = 1.0
        y_off = 0.0
        if act.depth > 0:
            # 👥 further back in the ring: a little higher on the ground and a little smaller
            y_off = -165.0 * act.depth
            size *= 1.0 - 0.13 * act.depth
        dz, seen, from_behind = self.depth_state(st, act, t)
        if seen <= 0.01:
            return                     # (walked away into the place: gone)
        if dz > 0:
            y_off += -165.0 * dz
            size *= (1.0 - 0.13 * min(4.0, act.depth + dz)) / max(0.3, 1.0 - 0.13 * act.depth)
        if ghost:
            y_off += -40 - 18 * osc(t, 2.6)
            alpha = (0.88 if st.time not in ("spooky", "night") else 0.62 + 0.08 * osc(t, 1.9)) * seen
            if st.time in ("spooky", "night"):
                # fade in at the start of the scene (or when it comes in later)
                alpha *= ease((t - max(st.a0, act.on_at)) / 1.2)
            if getattr(self, "_whole_alpha", None) is not None:
                # (the caller fades the finished figure as ONE picture: faded part by part, the see-through arms,
                # body and legs added up where they overlap - pale discs at the elbows, a bright band at the waist)
                self._whole_alpha, alpha = alpha, 1.0
        if not ghost:
            alpha *= seen
        sx, sy = to_screen(x, y_off)
        if shot[2] in ("close", "medium", "ecu", "ots") and shot[3] is not None and cid != shot[3] \
                and not (shot[2] == "ots" and cid == shot[4]) and action not in TRAVEL:
            # a shot on ONE character: somebody else of whom only a sliver would stick into the picture - a ghost's
            # fingers, half a shoulder at the edge - is left out of it completely. (The camera already slides to
            # keep neighbours wholly in or out; this is for when it has no room to.) Whoever is mostly in the
            # picture stays. (Wholly in = at least nine tenths: half a ghost cut off by the edge is no better than
            # its fingers.)
            hw = self.half_width(cid, act) * size
            x0, x1 = to_screen(x - hw, 0)[0], to_screen(x + hw, 0)[0]
            if x0 > x1:
                x0, x1 = x1, x0
            seen = max(0.0, min(x1, self.W) - max(x0, 0)) / max(1.0, x1 - x0)
            if seen < 0.9:
                return
        if shot[2] == "ots" and cid == shot[4]:
            # the listener's back, big in the foreground at the frame edge
            self.draw_back(dst, act, k, to_screen, shot, x)
            return
        talking = act.talking(t)
        if self.is_animal(cid):
            an = self.animal(cid)
            _, an_dist, an_speed = self.actor_motion(st, act, t)
            moving = action in TRAVEL and an_speed > 1
            face_dir = self.actor_way(st, act, t)      # (the way it goes - turned round at a wall - and then stands)
            if getattr(an, "kind", "") == "fish":
                # 🐟 a fish is shown IN the water of the place - the river, the pond - under the surface, rising and
                # sinking a little as it swims; where the place has no water it lies on the ground (a caught fish)
                import fish2d
                wy = None
                try:
                    wy = fish2d.water_y(self.background(st), x)
                except Exception:
                    wy = None
                an.in_water = wy is not None
                if wy is not None:
                    sx, sy = to_screen(x, wy + 10 * math.sin(t * 1.3 + shash(cid) % 7))
                    size *= 0.62                   # (out in the river, further off than the people on the bank)
            elif action == "swim" and getattr(an, "bk", "") == "duck":
                # 🦆 a duck that swims floats on the water of the place
                try:
                    import fish2d
                    wy = fish2d.water_y(self.background(st), x)
                    an.in_water = wy is not None        # (no water in this place: it walks)
                    if wy is not None:
                        sx, sy = to_screen(x, wy)
                except Exception:
                    an.in_water = False
            root = mul(T(sx, sy), S(k * size * face_dir, k * size))
            an.draw(dst, root, t, moving, talking, mouth_at(self.plan.cues, t) if talking else "X", alpha, dist=an_dist,
                    action=action)
            return
        if action in ("ride", "drive"):
            # 🚲 riding a cycle / 🚗 driving a car (2026-11-22, the user: "going by cycle" showed no cycle, then a
            # cycle standing while he walked): the person sits on it and goes - side view, legs on the pedals / hands
            # on the steering wheel. A photo person, a baby, a ghost or an animal walks (or crawls, glides) instead.
            base = getattr(self.person(cid), "base", "") if not self.is_animal(cid) else ""
            if ghost or self.is_photo(cid) or self.is_animal(cid) or base in ("baby", "toddler"):
                action = "walk"
            else:
                pr = self.profile(cid)
                _, dist, speed = self.actor_motion(st, act, t)
                way = self.actor_way(st, act, t)
                gx, gy = to_screen(x, y_off)
                root = mul(T(gx, gy), S(k * size * way, k * size))
                mouth = mouth_at(self.plan.cues, t) if talking else "X"
                (pr.ride if action == "ride" else pr.drive)(dst, root, t, talking, mouth, alpha, dist=dist,
                                                            speed=speed / SPEED.get(action, 1))
                return
        if ghost and action in TRAVEL:
            # 👻 a ghost in a person's shape (Petni and her kind) does not walk: it GLIDES - the hovering figure as it
            # stands, carried along above the ground, hair and cloth trailing. (It used to step along on its feet, in
            # shoes, like the living people beside it.)
            action = "idle"
        if action in TRAVEL and self.is_photo(cid):
            p = self.person(cid)
            _, dist, speed = self.actor_motion(st, act, t)
            pose, rdy, rrot = self.photo_walk_pose(p, action, dist if speed > 1 else 0.0, t)
            mouth = mouth_at(self.plan.cues, t) if talking else "X"
            face = {"eyes": act.blink(t) or "open", "mouth": mouth, "expr": "neutral", "look": (2.5, 0.0)}
            sx, sy = to_screen(x, y_off + rdy)
            flip = -1 if self.actor_way(st, act, t) < 0 else 1
            # card-flip turn when the walk starts and ends (a flat photo has no side view to turn to)
            turn = 0.3 + 0.7 * ease(min(lt, max(0.0, ld - lt)) / 0.18)
            # the face turns towards the walking direction (three-quarter view; the drawing is mirrored, so +)
            face["turn"] = 0.5 * ease(min(lt, max(0.0, ld - lt)) / 0.3)
            root = mul(T(sx, sy), mul(S(k * size * flip * turn, k * size), self.rot(rrot, p)))
            draw_person(dst, p, root, self.with_rest(p, pose), face, alpha)
            return
        # 🚶 walking (and coming in / going out) is the cartoon's three-quarter front walk for every drawn person
        # (2026-11-21, the user: always side by side, "not like front walking"); running and chasing stay in side view,
        # where the long fast strides read best - unless the side view cannot draw this person (side_walk)
        # 🚶 (2026-11-23) … but only where the person really comes TOWARD the viewer or goes away from him: coming in,
        # going out, and the walk that opens a scene ("approach"). A walk in the middle of a scene goes to the side -
        # to the person beside them - and there the body turns the way it goes (side view, recorded human steps):
        # facing the camera while sliding sideways was the walk the user called "alien".
        if action == "approach" and not (self.depth_walker(act) and self.tiles(st)):
            action = "walk"
        front_by_default = action in ("enter", "exit", "approach") and self.depth_walker(act)
        if action == "cross":
            action, front_by_default = "walk", False      # 🚶 crossing the picture: the side view, on purpose
        if action in FRONT_WALK and getattr(self.person(cid), "base", "") not in ("baby",) and (front_by_default or not self.side_walk(cid) or getattr(self.person(cid), "base", "") == "monkey"):
            # walking like the reference's people: three-quarter front view, the face toward the way they go
            p = self.person(cid)
            _, dist, speed = self.actor_motion(st, act, t)
            g = min(1.0, speed / max(1.0, SPEED.get(action, 1)))
            pose, rdy, rrot = self.front_walk_pose(p, action, dist, g)
            if "hair_back" in p.parts:
                # the hair trails behind the walk and swings with every step
                pose["hair"] = self.sway(st, act, p, t, x, 0.0, 0.0)[0] + 0.02 * g * math.sin(4 * math.pi * dist / max(1.0, getattr(p, "leg_len", 120.0) * 1.3)) + self.breeze(st, x, t)
            mouth = mouth_at(self.plan.cues, t) if talking else "X"
            face = {"eyes": act.blink(t) or "open", "mouth": mouth, "expr": "neutral", "look": (3.0, 0.2), "back": from_behind}
            sx, sy = to_screen(x, y_off + rdy)
            flip = -1 if self.actor_way(st, act, t) < 0 else 1
            root = mul(T(sx, sy), mul(S(k * size * flip, k * size), self.rot(rrot, p)))
            frames = draw_person(dst, p, root, pose, face, alpha)
            self.draw_carry(dst, p, frames, act, st, t, pose.get("carry_swing", 0.0), alpha)
            return
        if action in TRAVEL:
            pr = self.profile(cid)
            _, dist, speed = self.actor_motion(st, act, t)
            tk = self.turn_k(act, t, True) if self.side_walk(cid) else 1.0
            way = self.actor_way(st, act, t)
            root = mul(T(sx, sy), S(k * size * way * tk, k * size))
            # 👣 (the steps are counted in the body's own measure: somebody drawn smaller - a child given size 0.8,
            # a person further back - covers the same ground with more steps. Counted in stage units, their planted
            # feet slid over the ground: 28% of the leg's length at size 0.8.)
            pr.draw(dst, root, t, action, talking, mouth_at(self.plan.cues, t) if talking else "X", alpha,
                    dist=dist / max(0.2, size), speed=speed / SPEED.get(action, 1), starting=lt < 0.5 * ld)
            return
        p = self.person(cid)
        if action == "sleep" and not ghost and not self.is_photo(cid) and getattr(p, "base", "") != "baby":
            # 🛏 GOING to sleep (2026-11-21, the user: "suddenly he sits and closes his eyes" / is suddenly lying there):
            # somebody who falls asleep in this scene - awake earlier in it, or awake in the scene before - first sits
            # down on the bed / mat (the knees bend, the body lowers) and then lies down; only somebody who was
            # already asleep in the scene before is lying there from the start.
            if lt < self.LIE_DOWN and self.falls_asleep_here(st, act, t):
                # (the bed / mat is there already; the person sits on its edge - lifted to the height of the bed)
                lift = self.draw_sleeper(dst, st, act, p, t, k * size, to_screen, x, y_off, alpha, talking, bed_only=True)
                action, lt = "sit", lt
                if isinstance(lift, (int, float)) and not isinstance(lift, bool) and lift > 0:
                    # (standing beside it at first, up onto the bed as the knees bend - never standing on the bed)
                    u = min(1.0, lt / (self.LIE_DOWN * 0.55))
                    lift = lift * u * u * (3 - 2 * u)
                    _ts = to_screen
                    to_screen = lambda ux, uy, _ts=_ts, _l=lift: (_ts(ux, uy)[0], _ts(ux, uy)[1] - _l)  # noqa: E731
            # 🛏 asleep = lying down (on the bed, or on a mat on the ground) - not sitting with closed eyes
            elif self.draw_sleeper(dst, st, act, p, t, k * size, to_screen, x, y_off, alpha, talking):
                return
        pose, face, root_dx, root_dy, root_rot = self.natural_pose(st, act, p, t, action, lt, ld, talking)
        if self.is_photo(cid):
            if face.get("eyes") == "open":
                face["eyes"] = act.blink(t) or "open"
            if action == "sit" and ("shin_L" in p.parts or "skirt" in p.parts):
                gx, gy = to_screen(x + root_dx, y_off)
                pose, root_dy = self.photo_stool_sit(dst, p, pose, root_dy, gx, gy, k * size)
            else:
                pose = self.photo_knees(p, pose, root_dy)
        self.hand_life(st, act, p, t, pose)
        if act.depth > 0 and any(o.station for o in st.actors.values()):
            # 🤲 somebody at the thing they use, further back in the place: the body's own movement (sitting down)
            # is as much smaller as the body is drawn - so they sit ON the ground there and the hand meets the thing
            dk_ = 1.0 - 0.13 * min(4.0, act.depth)
            root_dx, root_dy = root_dx * dk_, root_dy * dk_
        seat_sy = None
        if pose.get("seat") and type(p).__name__ == "Person" and not ghost and getattr(p, "seat_h", None):
            # 🪑 on a seat (or sitting down on it / getting up from it): the hips are root_dy lower than standing, and
            # the feet stay on the ground. Past the first part of the way down the SEATED legs are drawn (thighs
            # toward us, shins down), as long as what is left between the hips and the ground; before that the
            # standing legs, shorter (the knees give). No mat, no folded lap.
            Lb = p.leg_len
            left = max(0.2 * Lb, Lb - root_dy)                    # hips above the ground, body units
            pose = dict(pose)
            if root_dy >= 0.45 * (Lb - pose["seat"]):
                pose["sit"] = True
                seat_sy = max(0.6, min(1.6, left / p.seat_h))
                for n_ in ("sitlap", "sitleg_L", "sitleg_R"):
                    pose[n_ + "_sy"] = seat_sy
            else:
                pose["sit"] = False
                pose["leg_L_sy"] = pose["leg_R_sy"] = pose["skirt_sy"] = left / Lb
            root_dy *= size                                          # (the drop is the body's own: as big as it is drawn)
        sx, sy = to_screen(x + root_dx, y_off + root_dy)
        flip = -1 if act.facing < 0 else 1
        tk = self.turn_k(act, t, False) if self.side_walk(cid) else 1.0
        root = mul(T(sx, sy), mul(S(k * size * flip * tk, k * size), self.rot(root_rot, p)))
        tool = pose.get("_tool")
        if tool and tool[0] in ("ladle", "saw") and tool[1] > 0.3 and not self.is_photo(cid):
            # 🤲 the ladle / the saw, at the working hand (drawn first: the fist closes over its handle)
            try:
                self.draw_tool(dst, tool, apply(root, *self.hand_at(p, pose, "R")), k, to_screen, alpha * ease((tool[1] - 0.3) / 0.3),
                               st.time in ("night", "spooky"))
            except Exception:
                pass
        # ✋ both arms are drawn in front of the body. (Standing three-quarters turned, the far arm used to be tucked
        # BEHIND the body when it hung still - one hand in front of the shirt, the other peeping out from behind it:
        # "one hand shows in front and the other at the back".)
        pose["_far_busy"] = True
        if False and getattr(p, "turned", 0) and not pose.get("sit"):
            # the far arm may only tuck behind the body when it hangs still a moment before AND after this frame:
            # then it cannot flip in front / behind from one frame to the next while a hand moves
            try:
                # (0.7 s each way: two gestures close together count as one, the arm stays in front between them)
                for dt in (-0.7, -0.35, 0.35, 0.7):
                    tt = max(st.a0, min(st.b0 - 1e-3, t + dt))
                    a2, lt2, ld2 = act.action_at(tt)
                    if a2 == "offstage" or a2 in TRAVEL:
                        continue
                    q = self.pose(st, act, p, tt, a2, lt2, ld2, act.talking(tt))[0]
                    if abs(q.get("uarm_R", -0.06) + 0.06) >= 0.12 or abs(q.get("larm_R", 0.22) - 0.22) >= 0.2 \
                            or q.get("hand_R") or q.get("_give"):
                        pose["_far_busy"] = True
                        break
            except Exception:
                pose["_far_busy"] = True
        if pose.get("sit") and not self.is_photo(cid) and not ghost and seat_sy is None:
            # 🪑 somebody sitting on the ground sits ON something: a woven mat (madur) spread under them, with their
            # shadow on it. Sitting straight on bare earth or a bare floor, the folded legs looked cut off at the
            # ground line - "the sitting is not right".
            try:
                mx, my = to_screen(x + root_dx, y_off)
                half = max(40.0, self.half_width(cid, act) * size * k * 1.25)
                th = max(3.0, 26.0 * k * size)
                mat = Image.new("RGBA", dst.size, (0, 0, 0, 0))
                md = ImageDraw.Draw(mat)
                dark = st.time in ("night", "spooky")
                straw = (150, 128, 84, 255) if dark else (206, 178, 112, 255)
                edge = (96, 60, 48, 255) if dark else (150, 62, 48, 255)
                md.rounded_rectangle([mx - half, my - th * 0.55, mx + half, my + th * 0.75], radius=max(2, int(th * 0.45)),
                                     fill=straw, outline=(70, 48, 30, 255), width=max(1, int(2.4 * k)))
                for sxm in (-1, 1):
                    md.rectangle([mx + sxm * half * 0.9 - th * 0.12, my - th * 0.45, mx + sxm * half * 0.9 + th * 0.12, my + th * 0.65], fill=edge)
                step = max(5, int(22 * k))
                for wx in range(int(mx - half * 0.84), int(mx + half * 0.84), step):
                    md.line([wx, my - th * 0.4, wx, my + th * 0.6], fill=(170, 142, 86, 255) if not dark else (120, 100, 66, 255), width=max(1, int(1.4 * k)))
                md.ellipse([mx - half * 0.6, my - th * 0.25, mx + half * 0.6, my + th * 0.45], fill=(30, 22, 14, 70))
                if alpha < 1.0:
                    mat.putalpha(mat.split()[3].point(lambda v: int(v * alpha)))
                dst.alpha_composite(mat)
            except Exception:
                pass
        order = self.part_order(action, pose, p)
        posed = self.with_rest(p, pose)
        if seat_sy is not None:
            # 🪑 on the seat: the body down to a little under the hips (a long kurta, a saree's skirt would hang through
            # the seat), then the seated legs, then head and arms
            tmp = Image.new("RGBA", dst.size, (0, 0, 0, 0))
            draw_person(tmp, p, root, posed, face, alpha, order=["hair_back", "torso"])
            hx_, hy_ = apply(root, 0.0, p.hip_y + 0.11 * p.leg_len)
            cut = int(hy_)
            if cut < tmp.height:
                tmp.paste((0, 0, 0, 0), (0, max(0, cut), tmp.width, tmp.height))
            dst.alpha_composite(tmp)
            frames = draw_person(dst, p, root, posed, face, alpha,
                                 order=list(p.seat_order) + ["head", "wheel", "uarm_R", "uarm_L", "larm_R", "larm_L"])
        elif pose.get("sit") and "lap" in p.parts and getattr(p, "lap_h", None) and order and not self.is_photo(cid):
            # sitting: what hangs below the hips of the standing drawing (a saree's skirt, a long kurta) would reach
            # under the ground - the body is drawn down to the ground line only, then the folded legs on top of it
            tmp = Image.new("RGBA", dst.size, (0, 0, 0, 0))
            draw_person(tmp, p, root, posed, face, alpha, order=[n for n in order if n in ("hair_back", "torso")])
            gx, gy = to_screen(x + root_dx, y_off)
            cut = int(gy - 0.05 * p.lap_h * k * size)
            if cut < tmp.height:
                tmp.paste((0, 0, 0, 0), (0, max(0, cut), tmp.width, tmp.height))
            dst.alpha_composite(tmp)
            frames = draw_person(dst, p, root, posed, face, alpha, order=[n for n in order if n not in ("hair_back", "torso")])
        elif tk < 0.999 and not self.is_photo(cid) and "head" in p.parts:
            # 🔄 turning: the head goes first - it is already wider (nearer the front) than the body on the way to the
            # front, already narrower on the way to the side. Head and hair with their own width, the rest as it is.
            import rig as _rig
            seq = list(order or _rig.ORDER)
            tkh = self.turn_k(act, t, False, TURN_HEAD_LEAD)
            root_h = mul(T(sx, sy), mul(S(k * size * flip * tkh, k * size), self.rot(root_rot, p)))
            ih = seq.index("head") if "head" in seq else len(seq)
            frames = {}
            for grp, rt in (([n for n in seq if n == "hair_back"], root_h), ([n for n in seq[:ih] if n != "hair_back"], root),
                            (seq[ih:ih + 1], root_h), (seq[ih + 1:], root)):
                if grp:
                    fr = draw_person(dst, p, rt, posed, face, alpha, order=grp)
                    if rt is root:
                        frames.update(fr)
        else:
            frames = draw_person(dst, p, root, posed, face, alpha, order=order)
        if not pose.get("sit"):
            self.draw_carry(dst, p, frames, act, st, t, 0.03 * drift(t * 0.8, 0.3), alpha)
        if pose.get("_book", 0) > 0.6 and frames:
            self.draw_book(dst, p, frames, alpha, st.time in ("night", "spooky"))
        if frames and "stick" in (getattr(p, "extras", None) or ()) and not self.is_photo(cid):
            self.draw_stick(dst, p, frames, root, alpha, st.time in ("night", "spooky"), bool(pose.get("sit")))
        if tool and tool[0] in ("bowl", "glass") and tool[1] > 0.3 and frames:
            self.draw_held(dst, p, frames, tool, flip, alpha * ease((tool[1] - 0.3) / 0.3), st.time in ("night", "spooky"))
        gv = self.give_at(st, t)
        if gv and frames:
            if gv[2] == "giving" and gv[0] == cid and pose.get("_give") and ("larm_" + pose["_give"]) in frames and gv[3] > 0.25:
                self.draw_gift(dst, p, frames["larm_" + pose["_give"]], alpha)
            elif gv[2] == "held" and gv[1] == cid and "larm_R" in frames and hasattr(p, "arm_len"):
                self.draw_gift(dst, p, frames["larm_R"], alpha)
        if action == "fight" and lt > 0.3 and frames and "larm_R" in frames:
            # the reference's hit: a red star bursts at the fist while the punch lands
            _, kk, hit = punch_phase(lt, (shash(cid) % 100) / 100.0)
            if hit:
                self.impact_star(dst, p, frames["larm_R"], lt)
        if action == "scared" and not ghost:
            self.shiver_lines(dst, p, x + root_dx, y_off + root_dy, k, t, size, to_screen)

    def hand_life(self, st, act, p, t, pose):
        """✋ what makes a hand move like a hand (pose "palm_R" / "palm_L" = the bend at the wrist):
          * follow-through - the hand is loose on the wrist: while the forearm swings the hand hangs back a little
            behind it, and when the forearm stops the hand arrives a moment later (the arm's speed is read from the
            pose just before this moment);
          * an in-between - a hand never changes shape from one frame to the next: in the moment between two shapes
            (hanging -> open, open -> pointing, fist -> open …) the fingers are loose and half bent;
          * a hand held up to explain something is bent back a little at the wrist, a hanging one turns in toward
            the leg.
        Nothing is remembered between frames: the same frame is the same picture in every worker."""
        if "palm_R" not in p.parts and "palm_L" not in p.parts:
            return
        dt = 0.07

        def at(tt):
            tt = max(st.a0, min(st.b0 - 1e-3, tt))
            a2, lt2, ld2 = act.action_at(tt)
            if a2 == "offstage" or a2 in TRAVEL:
                return None
            return self.natural_pose(st, act, p, tt, a2, lt2, ld2, act.talking(tt))[0]
        try:
            before, after = at(t - dt), at(t + dt)
        except Exception:
            before = after = None
        for sd, ru, rl in (("R", -0.06, 0.22), ("L", 0.06, -0.22)):
            pn = "palm_" + sd
            if pn not in p.parts:
                continue
            ua, la = pose.get("uarm_" + sd, ru), pose.get("larm_" + sd, rl)
            cur = ua + la
            shape = pose.get("hand_" + sd)
            w = pose.get(pn, 0.0)
            if before is not None:
                vel = (cur - (before.get("uarm_" + sd, ru) + before.get("larm_" + sd, rl))) / dt
                w += max(-0.42, min(0.42, -0.085 * vel))
            # how the hand sits on a resting arm: a hanging hand turns in toward the leg; a raised open hand bends back
            out = 1 if sd == "R" else -1
            lifted = min(1.0, abs(cur - (ru + rl)) / 1.2)
            if shape is None:
                w += out * 0.10 * (1.0 - lifted)
            elif shape == "open":
                w += -out * 0.14 * lifted
            pose[pn] = w
            around = [q.get("hand_" + sd) for q in (before, after) if q is not None]
            if shape != "pray" and "pray" not in around and any(s != shape for s in around):
                pose["hand_" + sd] = "half"

    @staticmethod
    def rot(a, p):
        if abs(a) < 1e-4:
            return (1, 0, 0, 0, 1, 0)
        c, s_ = math.cos(a), math.sin(a)
        return (c, -s_, 0, s_, c, 0)

    @staticmethod
    def part_order(action, pose, p):
        if pose.get("sit") and "lap" in p.parts:
            return ["hair_back", "torso", "lap", "head", "wheel", "uarm_R", "uarm_L", "larm_R", "larm_L"]
        if getattr(p, "turned", 0) and abs(pose.get("uarm_R", -0.06) + 0.06) < 0.12 and abs(pose.get("larm_R", 0.22) - 0.22) < 0.2 \
                and not pose.get("hand_R") and not pose.get("_give") and not pose.get("_far_busy"):
            # three-quarter view: the far arm hangs behind the body - only while it really hangs at rest. As soon
            # as it starts to move it is in front and stays there for the whole gesture. (The old limits were wide:
            # a hand moving while its owner talks crossed them again and again, so the arm jumped behind the body
            # and in front of it in the middle of a gesture.)
            return ["hair_back", "shin_L", "shin_R", "leg_L", "leg_R", "skirt", "uarm_R", "larm_R", "torso", "head", "wheel",
                    "uarm_L", "larm_L"]
        return None

    ANGLES = ("uarm_L", "larm_L", "uarm_R", "larm_R", "head", "leg_L", "leg_R", "torso", "head_dy", "head_dx")

    def _hangs_from(self, st, act, p, tt):
        """where the body was at time tt, for what hangs from it: (place on the stage, lean of the body, turn of the head)"""
        tt = max(st.a0, tt)                           # (before the scene began: standing as at its start)
        x = self.actor_x(st, act, tt)
        a, lt, ld = act.action_at(tt)
        if a == "offstage" or a in TRAVEL:
            return x, 0.0, 0.0
        q, _, dx, _, rot = self.pose(st, act, p, tt, a, lt, ld, act.talking(tt))
        return x + dx, rot, q.get("head", 0.0)

    def sway(self, st, act, p, t, x, rot, head):
        """
        (hair swing, cloth swing) in radians at time t for a body that is now at stage place x, leaning by rot, its
        head turned by head: the spring follow-through (spring_taps) of where it was during the last second. Walking
        on leaves the hair and the hem trailing behind; stopping lets them swing forward past the body and settle;
        a nod or a turn of the head makes the hair swing after it. Outdoors a light wind never lets them hang dead.
        """
        try:
            past = [self._hangs_from(st, act, p, t - tau) for tau, _ in HAIR_TAPS]
        except Exception:
            return 0.0, 0.0
        flip = -1.0 if act.facing < 0 else 1.0
        size = max(0.3, float(act.spec.get("size") or 1.0))
        hair = cloth = 0.0
        hp = p.parts.get("hair_back")
        if hp is not None:
            hang = max(110.0, (hp.img.size[1] - hp.pivot[1]) / hp.ppu)       # how far the hair hangs below the neck
            moved = sum(g * (px - x) for (_, g), (px, _, _) in zip(HAIR_TAPS, past)) * flip / size
            turned = sum(g * ((pr + ph) - (rot + head)) for (_, g), (_, pr, ph) in zip(HAIR_TAPS, past))
            hair = max(-0.24, min(0.24, 0.9 * turned - 0.8 * moved / hang))
        if "skirt" in p.parts or cloth_hang(p) >= CLOTH_FROM:
            hang = max(110.0, getattr(p, "leg_len", 150.0))
            moved = sum(g * (px - x) for (_, g), (px, _, _) in zip(CLOTH_TAPS, past)) * flip / size
            turned = sum(g * (pr - rot) for (_, g), (_, pr, _) in zip(CLOTH_TAPS, past))
            cloth = max(-0.10, min(0.10, 0.8 * turned - 0.6 * moved / hang))
        if self.tiles(st) and self.plan.look != "comic":
            # outdoors: a light, uneven wind (the same for the hair and the hem of one person, another for the next)
            ph = (shash(act.cid) % 97) / 97.0
            gust = 0.5 + 0.5 * drift(t * 0.21, ph + 0.4)
            hair += flip * 0.035 * gust * (0.6 + 0.4 * drift(t * 0.9, ph))
            cloth += flip * 0.018 * gust * (0.6 + 0.4 * drift(t * 0.6, ph + 0.2))
        return hair, cloth

    def natural_pose(self, st, act, p, t, action, lt, ld, talking):
        """the pose, made natural: blends between actions, follow-through and a little weight shift"""
        pose, face, rdx, rdy, rrot = self.pose(st, act, p, t, action, lt, ld, talking)
        # 1. blend from the previous action (no sudden snapping)
        BL = 0.38
        if lt < BL:
            prev = None
            for a, b, ac in act.segments:
                if b <= t - lt + 1e-6 and b > t - lt - 0.05:
                    prev = (a, b, ac)
            if prev and prev[2] not in TRAVEL:
                pa, pb, pac = prev
                ppose, _, pdx, pdy, prot = self.pose(st, act, p, t, pac, t - pa, pb - pa, talking)
                w = ease(lt / BL)
                for k2 in self.ANGLES:
                    pose[k2] = ppose.get(k2, 0.0) * (1 - w) + pose.get(k2, 0.0) * w
                rdx = pdx * (1 - w) + rdx * w
                rdy = pdy * (1 - w) + rdy * w
                rrot = prot * (1 - w) + rrot * w
                if ppose.get("sit") and w < 0.5:
                    pose["sit"] = True
                if ppose.get("seat") and not pose.get("seat"):
                    pose["seat"] = ppose["seat"]          # 🪑 (getting up from a seat: the feet stay where they stand)
        # 2. follow-through: forearms trail the upper arms, the head trails the body
        lag = 0.12
        if t > lag:
            back, _, _, bdy, brot = self.pose(st, act, p, t - lag, action, max(0.0, lt - lag), ld, talking)
            for side in ("L", "R"):
                d = back.get("uarm_" + side, 0) - pose.get("uarm_" + side, 0)
                pose["larm_" + side] = pose.get("larm_" + side, 0) + 0.45 * d
            pose["head"] = pose.get("head", 0) + 0.3 * (brot - rrot) - 0.15 * (bdy - rdy) / 100.0
        # … and what hangs from the body swings after it and settles: the hair from the head, the cloth from the waist
        if "hair_back" in p.parts or "skirt" in p.parts or cloth_hang(p) >= CLOTH_FROM:
            hair, cloth = self.sway(st, act, p, t, self.actor_x(st, act, t) + rdx, rrot, pose.get("head", 0.0))
            if "hair_back" in p.parts:
                pose["hair"] = hair + self.breeze(st, self.actor_x(st, act, t), t)
            if not pose.get("sit"):
                if "skirt" in p.parts:
                    pose["skirt"] = pose.get("skirt", 0.0) + cloth
                if cloth_hang(p) >= CLOTH_FROM:
                    pose["cloth"] = cloth
        # 3. standing weight shift (people never stand perfectly still)
        if action in ("idle", "think", "point", "angry", "cry", "laugh", "namaste", "handshake", "wave", "clap", "work", "search", "give", "pat", "nod", "no", "yes", "shake"):
            ws = osc(t, 5.6, (shash(act.cid) % 50) / 50.0)
            if self.plan.look == "comic":
                ws *= 0.35       # reference4's people hold still: only the mouth, the eyes and a gesture move
            rdx += 5 * ws
            rrot += 0.01 * ws
            pose["head"] = pose.get("head", 0) - 0.008 * ws
        return pose, face, rdx, rdy, rrot

    def draw_back(self, dst, act, k, to_screen, shot, x):
        """over-the-shoulder: back of the listener's head and shoulders, out of focus at the frame edge"""
        p = self.person(act.cid)
        key = act.cid
        img = self.backs.get(key)
        if img is None:
            img = p.back_image()
            self.backs[key] = img
        W, H = self.W, self.H
        scale = H * 0.95 / img.height
        w2, h2 = int(img.width * scale), int(img.height * scale)
        im = img.resize((max(1, w2), max(1, h2)), Image.BILINEAR).filter(ImageFilter.GaussianBlur(3))
        side = 1 if act.facing > 0 else -1   # listener looks right -> stands at the left edge
        px = int(-w2 * 0.38) if side > 0 else int(W - w2 * 0.62)
        py = int(H - h2 * 0.92)
        dst.alpha_composite(im, (px, py)) if px >= 0 else self._paste_clip(dst, im, px, py)

    @staticmethod
    def _paste_clip(dst, im, px, py):
        x0 = max(0, -px)
        y0 = max(0, -py)
        crop = im.crop((x0, y0, im.width, im.height))
        dst.alpha_composite(crop, (max(0, px), max(0, py)))

    # ------------------------------------------------------------------ poses (front view)
    @staticmethod
    def nod_at(act, t):
        """0..1: how far down a head nod is at time t (a smooth dip starting a little before the stressed syllable)"""
        for n in getattr(act, "nods", ()):
            d = t - (n - 0.08)
            if d < 0:
                break
            if d < NOD_LEN:
                return math.sin(math.pi * d / NOD_LEN) ** 2
        return 0.0

    def pose(self, st, act, p, t, action, lt, ld, talking):
        """returns (pose angles, face, root_dx, root_dy, root_rot)"""
        rnd_phase = (shash(act.cid) % 100) / 100.0
        # 🧍 standing at ease (2026-11-21, against reference1.mp4: "hands close to the body, not natural"): the arms hang
        # a little AWAY from the body, the elbows barely bent, the hands beside the thighs - as people stand. They
        # were bent in at the elbows with both hands meeting in front of the body, like a soldier at a parade. Each
        # person holds them a little differently, and they sway a little with the breath.
        ap = (shash(act.cid) % 7) / 7.0
        sway = 0.018 * drift(t * 0.6, rnd_phase + 0.2)
        pose = {"uarm_L": 0.13 + 0.03 * ap + sway, "larm_L": -0.07 - 0.03 * ap, "uarm_R": -0.14 - 0.02 * ap + sway, "larm_R": 0.06 + 0.04 * ap,
                "head": 0.0, "leg_L": 0.0, "leg_R": 0.0}
        face = {"eyes": "open", "mouth": "X", "expr": "neutral", "look": (2.5, 0.0)}
        rdx = rdy = rrot = 0.0
        # breathing + gentle head motion (every character is always a little alive)
        calm = 0.4 if self.plan.look == "comic" else 1.0
        pose["head_dy"] = 1.6 * calm * drift(t * 0.9, rnd_phase)
        pose["head"] = 0.025 * calm * drift(t * 0.7, rnd_phase + 0.5)
        # who to look at: the current speaker, else the nearest character
        speaker = None
        for ln in st.lines:
            if float(ln["start"]) - 0.2 <= t <= float(ln["end"]) and ln.get("speaker") in st.actors:
                speaker = ln["speaker"]
        target = speaker if speaker and speaker != act.cid else None
        if target is None:
            others = [a for a in st.actors.values() if a.cid != act.cid]
            target = min(others, key=lambda a: abs(a.x - act.x)).cid if others else None
        if target is not None:
            tx = st.actors[target].x
            # the drawing is mirrored for facing -1, so "toward" is always +x in the drawing
            face["look"] = (3.0 if (tx - act.x) * act.facing >= 0 else -3.0, 0.0)
        else:
            face["look"] = (0.5 + 1.5 * osc(t, 5.3, rnd_phase), 0.0)
        if getattr(st, "gather", False) and not talking and speaker is None and len(st.cast_ids) >= 2:
            # 👥 murmuring: while nobody of the group has a line (the narrator tells, or a pause), they talk low among
            # themselves - every couple of seconds another pair takes it up: one mutters (small mouth shapes, a
            # little nodding), the neighbour leans the head towards them and answers now and then
            ids = st.cast_ids
            me = ids.index(act.cid)
            slot = int((t - st.a0) / 2.3)
            hh = shash("murmur|%d|%d" % (st.si, slot))
            a_i = hh % len(ids)
            b_i = (a_i + 1 + (hh // 7) % (len(ids) - 1)) % len(ids)
            u = ((t - st.a0) / 2.3) % 1.0
            if me == a_i or (me == b_i and u > 0.55):
                loud = max(0.0, math.sin(math.pi * (u if me == a_i else (u - 0.55) / 0.45))) ** 0.5
                step = int((t - st.a0) * 9.0 + me * 3)
                shape = "XBCBXCBDBX"[shash("m|%s|%d" % (act.cid, step)) % 10]
                face["mouth"] = shape if loud > 0.25 else "X"
                pose["head"] += 0.035 * loud * drift(t * 2.1, rnd_phase)
                pose["head_dy"] += 1.4 * loud * drift(t * 2.9, rnd_phase + 0.3)
            partner = ids[b_i] if me == a_i else ids[a_i] if me == b_i else ids[a_i]
            if partner != act.cid and partner in st.actors:
                face["look"] = (3.0 if (st.actors[partner].x - act.x) * act.facing >= 0 else -3.0, 0.0)
        if talking:
            face["mouth"] = mouth_at(self.plan.cues, t)
            # the head drifts a little, never on a beat (a steady up-down on fixed waves looked like a metronome);
            # the real movement comes from the nods on the stressed syllables below, like the reference
            pose["head"] = calm * (0.03 * drift(t, rnd_phase) + 0.012 * drift(t * 2.3, rnd_phase + 0.37))
            pose["head_dy"] = 1.1 * calm * drift(t * 1.4, rnd_phase + 0.71)
            if self.plan.look == "comic":
                # pose to pose, like the reference: with every phrase (about 2.4 s) the head takes a new small tilt
                # and lean, moves there quickly (0.2 s) and HOLDS it - not a constant drift
                ln0 = next((float(l["start"]) for l in st.lines if l.get("speaker") == act.cid
                            and float(l["start"]) - 0.2 <= t <= float(l["end"]) + 0.3), None)
                if ln0 is not None:
                    seg = 2.4
                    ci = int(max(0.0, t - ln0) / seg)
                    tilts = (-0.07, 0.0, 0.06, 0.09, -0.04, 0.03)
                    leans = (0.0, 3.0, -2.0, 4.0, 0.0, -3.0)

                    def pick(i):
                        hh = shash("%s|%.2f|%d" % (act.cid, ln0, i))
                        return tilts[hh % 6], leans[(hh // 7) % 6]
                    cur_t, cur_l = pick(ci)
                    prv_t, prv_l = pick(ci - 1) if ci > 0 else (0.0, 0.0)
                    u = back_ease(min(1.0, (t - (ln0 + ci * seg)) / 0.2))
                    pose["head"] += prv_t + (cur_t - prv_t) * u
                    pose["head_dx"] = pose.get("head_dx", 0) + prv_l + (cur_l - prv_l) * u
            # a nod on a stressed syllable: the head dips and comes back up (0.36 s), slightly forward
            nod = self.nod_at(act, t)
            if nod > 0:
                pose["head_dy"] += NOD_DY * nod
                pose["head"] += NOD_TILT * nod
            # talking gestures like the reference's people: the body stays still and the arms hang most of the
            # time; on a stressed word of a line one hand comes up - an open palm held out toward the listener, a
            # finger raised ("listen!"), a point at the listener, or a hand to the chest - holds while the phrase
            # goes on and goes back down. (Before, a gesture came every 3.6 s like clockwork.)
            photo = type(p).__name__ == "PhotoPerson"
            g_kind, k = self.talk_gesture(st, act, t)
            if k > 0.0 and g_kind is not None:
                can_ik = not photo and hasattr(p, "shoulders") and hasattr(p, "arm_len")
                # the hand holds its pose and gives a small flick on each stressed word (a steady sine wobble
                # looked like a machine shaking its hand)
                beat = -0.11 * self.nod_at(act, t)
                if g_kind.startswith("sign:") and can_ik:
                    sign = g_kind[5:]
                    sx0, sy0 = p.shoulders["R"]
                    A_ = p.arm_len
                    hu = p._hu(p.aw) if hasattr(p, "_hu") else getattr(p, "aw", 25)
                    shape, wrist = "open", 0.0
                    if sign in ("one", "two", "three", "four", "five"):
                        # the number shown beside the face, fingers up
                        hx, hy = sx0 + 0.07 * A_, sy0 - 0.08 * A_
                        shape = {"one": "point", "five": "open"}.get(sign, sign)
                    elif sign == "quiet":
                        # the raised finger across the lips
                        hx, hy = 0.5 * hu, getattr(p, "chin_y", sy0 - 0.2 * A_) + 1.25 * hu
                        shape = "point"
                    elif sign == "thumb":
                        hx, hy = sx0 + 0.20 * A_, sy0 + 0.10 * A_      # (beside the shoulder, the forearm standing up from the elbow)
                        shape = "thumb"
                    elif sign == "stop":
                        # the flat hand held up in front, fingers up, palm to the other person
                        hx, hy = sx0 + 0.34 * A_, sy0 + 0.02 * A_
                        wrist = -0.55
                    else:
                        # "come": the hand held out palm up, the fingers curling in again and again
                        hx, hy = sx0 + 0.42 * A_, sy0 + 0.34 * A_
                        beck = math.sin(2 * math.pi * t / 0.55)
                        shape = "half" if beck > 0.1 else "open"
                        wrist = 0.28 * beck
                    try:
                        # (💪 the elbow stays at the side, the forearm folds up to the sign - see arm_nat)
                        if not self.arm_nat(p, pose, "R", hx, hy, k, beat if sign not in ("quiet", "come") else 0.0):
                            raise ValueError
                        pose["palm_R"] = wrist * k
                        if k > 0.4:
                            pose["hand_R"] = shape
                    except (ValueError, ZeroDivisionError):
                        pass
                elif g_kind == "palm":
                    # forearm forward and up, open palm toward the listener (the arm toward the other person)
                    # (💪 2026-11-29: the arm was one straight stick held out sideways from the shoulder. A person who
                    # explains keeps the elbow by the ribs and lifts the forearm: the open hand at chest height.)
                    pose["uarm_R"] = -0.06 + (-0.42 + 0.06) * k
                    pose["larm_R"] = 0.22 + (-1.58 + beat - 0.22) * k
                    if k > 0.4:
                        pose["hand_R"] = "open"
                elif g_kind == "finger" and can_ik:
                    sx0, sy0 = p.shoulders["R"]
                    try:
                        if not self.arm_nat(p, pose, "R", sx0 + 0.05 * p.arm_len, sy0 - 0.10 * p.arm_len, k, beat):
                            raise ValueError
                        if k > 0.4:
                            pose["hand_R"] = "point"
                    except (ValueError, ZeroDivisionError):
                        pass
                elif g_kind == "point":
                    # (💪 pointing at someone: the upper arm lifts half way, the forearm goes on to the finger - a bent
                    # elbow, not a rod from the shoulder)
                    pose["uarm_R"] = -0.06 + (-0.72 + 0.06) * k
                    pose["larm_R"] = 0.22 + (-0.72 + beat - 0.22) * k
                    if k > 0.4:
                        pose["hand_R"] = "point"
                elif g_kind == "chest" and can_ik:
                    (lx, ly), (rx, ry) = p.shoulders["L"], p.shoulders["R"]
                    try:
                        # (the hand on the CHEST, the forearm slanting up to it from the elbow at the side - at 0.56 of the arm's
                        # length below the shoulders it lay flat across the belly)
                        if not self.arm_nat(p, pose, "R", (lx + rx) / 2.0 + 0.10 * (rx - lx), (ly + ry) / 2.0 + 0.14 * p.arm_len, k):
                            raise ValueError
                        # (✋ the palm lies ON the chest, so we see the BACK of the hand - the resting hand's drawing,
                        # knuckles and nails - with the fingers toward the other shoulder. The open-palm drawing
                        # showed the palm to us: a hand held up in front of the chest the wrong way round.)
                        if k > 0.4:
                            pose["hand_R"] = "four"      # (the straight fingers seen from the back, nails showing)
                        pose["palm_R"] = 0.5 * k
                    except (ValueError, ZeroDivisionError):
                        pass
                pose["head"] = pose.get("head", 0) + 0.03 * k * (1 if g_kind in ("finger", "point") else -1)
        e = {"laugh": "happy", "cry": "cry", "angry": "angry", "scared": "scared", "think": "think", "sad": "sad"}.get(action)
        if e:
            face["expr"] = e
        else:
            # the face follows the feeling of the line (🎭 tone): the speaker shows it, a listener reacts to it -
            # smiles at a happy line, looks worried at an angry one. Before, every face stayed blank unless the
            # action itself was "laugh" / "cry" …
            mood = self.face_mood(st, act, t)
            if mood:
                face["expr"] = mood
            elif talking:
                if self.plan.look == "comic":
                    # the face acts with every phrase like the reference's: plain, brows up, a smile - held for the
                    # phrase (a face that only moves its mouth looks like a mask)
                    ln0 = next((float(l["start"]) for l in st.lines if l.get("speaker") == act.cid
                                and float(l["start"]) - 0.2 <= t <= float(l["end"]) + 0.3), None)
                    if ln0 is not None:
                        hh = shash("%s|%.2f|%d|e" % (act.cid, ln0, int(max(0.0, t - ln0) / 2.4)))
                        face["expr"] = ("neutral", "brows", "happy", "neutral", "brows", "happy")[hh % 6]
                # the eyebrows lift a little on every other stressed word (people talk with their brows)
                for i, n in enumerate(getattr(act, "nods", ())):
                    if i % 2 == 0 and abs(t - n) < 0.16:
                        face["expr"] = "brows"
                        break

        A = action
        if A == "wave":
            # like the reference: the upper arm goes out to the side (a little above the shoulder), the elbow bends,
            # the forearm stands up and the open palm rocks from the elbow. The arm comes up quickly, overshoots a
            # touch and settles (no slow mechanical swing of a straight arm)
            k = back_ease(min(1.0, lt / 0.28)) * ease((ld - lt) / 0.35)
            sway = 0.30 * math.sin(2 * math.pi * lt / 0.42) * ease(min(1.0, max(0.0, (lt - 0.2) / 0.2)))
            pose["uarm_R"] = -0.06 - 1.69 * k
            pose["larm_R"] = 0.22 + (-1.61 + sway) * k
            pose["hand_R"] = "open" if k > 0.25 else None
            pose["head"] = pose.get("head", 0) - 0.04 * k
            face["expr"] = "happy" if not talking else face["expr"]
        elif A == "namaste":
            # palms together in front of the chest, elbows out (the hands are placed there with the arm solver –
            # fixed angles crossed the arms over the chest)
            k = ease(lt / 0.4) * ease((ld - lt) / 0.4)
            # the joined palms at the top of the chest, so the elbows hang low and the forearms rise to them (lower
            # hands could only be reached with the forearms flat across the chest - it looked like folded arms)
            # (2026-11-23: at the breastbone, a hand's length under the chin - they were up at the chin - and the
            # arms foreshortened, so the elbows are held beside the ribs instead of sagging out to the sides)
            if not self.hands_to(p, pose, k, 0.16, 0.0, rest=(-0.10, 0.08, 0.10, -0.08), short=NAMASTE_ARMS):
                pose["uarm_R"] = -0.10 + 0.45 * k
                pose["larm_R"] = 0.08 + 1.20 * k
                pose["uarm_L"] = 0.10 - 0.45 * k
                pose["larm_L"] = -0.08 - 1.20 * k
            pose["head"] += 0.12 * k
            rrot = 0.04 * k
            if k > 0.5:
                # joined palms, fingers up (two open hands on crossing forearms were an X on the chest)
                pose["hand_R"] = pose["hand_L"] = "pray"
        elif A == "handshake":
            # 🤝 shaking hands: the arm on the other person's side comes forward at waist height, the hand open with
            # the thumb up, and pumps up and down three times from the elbow; a small bow of the head, a smile
            k = ease(lt / 0.35) * ease((ld - lt) / 0.35)
            if type(p).__name__ != "PhotoPerson" and hasattr(p, "shoulders") and hasattr(p, "arm_len"):
                others = [o for o in st.actors.values() if o.cid != act.cid and (self.plan.chars[o.cid].get("base") or "") not in ANIMAL_BASES]
                other = min(others, key=lambda o: abs(o.x - act.x)) if others else None
                toward = 1 if other is None or (other.x - act.x) * act.facing > 0 else -1
                side = "R" if toward > 0 else "L"
                sx0, sy0 = p.shoulders[side]
                pump = 0.035 * math.sin(2 * math.pi * (lt - 0.45) / 0.36) if 0.45 < lt < 0.45 + 3 * 0.36 else 0.0
                try:
                    ua, la = self.arm_ik(p, side, sx0 + toward * 0.56 * p.arm_len, sy0 + (0.6 + pump) * p.arm_len)
                    rest_u, rest_l = (-0.06, 0.22) if side == "R" else (0.06, -0.22)
                    pose["uarm_" + side] = rest_u + (ua - rest_u) * k
                    pose["larm_" + side] = rest_l + (la - rest_l) * k
                    if k > 0.3:
                        pose["hand_" + side] = "open"
                except (ValueError, ZeroDivisionError, KeyError):
                    pass
            pose["head"] = pose.get("head", 0) + 0.05 * k
            face["expr"] = "happy" if not talking else face["expr"]
        elif A in ("jump", "celebrate"):
            # a real jump: crouch (the knees give, the arms swing back) -> push off (the arms swing up) -> a
            # ballistic arc (fast up, a short hang at the top, fast down) with the legs tucked -> land on bent knees
            # -> straighten up. The legs have no knee joint: they shorten while the body sinks so the feet stay on
            # the ground (it reads as bent knees).
            L = getattr(p, "leg_len", 120.0)
            cyc = 1.15
            n_jumps = max(1, min(3, int(min(ld, 3.6) / cyc)))
            u = (lt % cyc) / cyc if lt < n_jumps * cyc else 1.0
            celebrate = A == "celebrate"
            crouch, air, h, arms_up = 0.0, False, 0.0, 0.0
            if u < 0.26:                                   # anticipation
                c = ease(u / 0.26)
                crouch = 0.17 * c
                arms_up = -0.55 * c                        # arms swing back
            elif u < 0.74:                                 # in the air
                v = (u - 0.26) / 0.48
                air = True
                h = 4 * v * (1 - v)                        # parabola: 0 -> 1 -> 0 (slow at the top)
                arms_up = (1.0 - 0.55 * v) if not celebrate else 1.0
                if v < 0.12:
                    crouch = 0.10 * (1 - v / 0.12)         # the legs push the last bit
            elif u < 0.92:                                 # landing: the knees absorb, then straighten
                w = (u - 0.74) / 0.18
                crouch = 0.14 * math.sin(math.pi * min(1.0, w * 1.4)) if w < 0.72 else 0.04 * (1 - ease((w - 0.72) / 0.28))
                arms_up = 0.35 * (1 - w)
            rdy = crouch * L - h * L * (0.62 if not celebrate else 0.72)
            if crouch > 0:
                pose["leg_L_sy"] = pose["leg_R_sy"] = 1.0 - crouch
                pose["head"] = pose.get("head", 0) + 0.6 * crouch   # looks down a little before the push
            if air:
                tuck = math.sin(math.pi * min(1.0, h * 1.2))
                pose["leg_L_sy"] = pose["leg_R_sy"] = min(pose.get("leg_L_sy", 1.0), 1.0 - 0.10 * tuck)
                pose["leg_L"], pose["leg_R"] = 0.10 * tuck, -0.10 * tuck
                pose["leg_L_dy"] = pose["leg_R_dy"] = -L * 0.05 * tuck
            if arms_up >= 0:
                up = arms_up
                # a jump: the arms lift out and a little up with soft elbows (not straight out like a "T");
                # celebrate: both arms high, open hands
                pose["uarm_R"] = -0.06 - (2.6 if celebrate else 0.72) * up
                pose["uarm_L"] = 0.06 + (2.6 if celebrate else 0.72) * up
                # (cheering: on the way up and down the elbows are bent and the hands lead - with straight elbows the
                # arms passed through a stiff "T" every time they came down)
                fold = 1.05 * math.sin(math.pi * max(0.0, min(1.0, up))) if celebrate else 0.0
                pose["larm_R"] = 0.22 + ((-0.45 if celebrate else -0.55) - 0.22) * up - fold
                pose["larm_L"] = -0.22 + ((0.45 if celebrate else 0.55) + 0.22) * up + fold
                if celebrate and up > 0.4:
                    pose["hand_R"] = pose["hand_L"] = "open"
            else:
                back = -arms_up
                # both arms swing behind the body (behind = -x in the drawing: a + angle for both arms)
                pose["uarm_R"] = -0.06 + 0.5 * back
                pose["uarm_L"] = 0.06 + 0.5 * back
            face["expr"] = "happy"
        elif A == "dance":
            # a folk-dance step on the beat: the weight steps from side to side (step-touch), the knees give on every
            # beat, the hips sway with the step, one arm curves up with an open hand while the other rests at the
            # waist - they change over every two beats, smoothly - and the head tilts toward the raised hand.
            # (Before: both arms jerked up and down together on every beat, like a puppet.)
            L = getattr(p, "leg_len", 120.0)
            beat = 0.5
            if st.beats:
                prev = [b for b in st.beats if b <= t]
                ph = 0.0
                if prev:
                    nb = next((b for b in st.beats if b > t), prev[-1] + 0.5)
                    ph = (t - prev[-1]) / max(0.1, nb - prev[-1])
                n = len(prev)
            else:
                ph = (lt % beat) / beat
                n = int(lt / beat)
            pos = math.sin(math.pi * (n + ph))                # -1 … 1 over two beats: the weight from side to side
            dip = 0.5 + 0.5 * math.cos(2 * math.pi * ph)      # 1 on the beat: knees give
            k_in = ease(lt / 0.5)
            rdx = 26 * pos * k_in
            rdy = L * 0.055 * dip * k_in
            pose["leg_L_sy"] = pose["leg_R_sy"] = 1.0 - 0.055 * dip * k_in
            lift = math.sin(math.pi * ph) * 0.035 * L * k_in
            if pos > 0:
                pose["leg_R_dy"] = -lift
            else:
                pose["leg_L_dy"] = -lift
            rrot = 0.045 * pos * k_in
            # which hand is up (4-beat phrase); the change-over is quick (about half a beat) - a slow cross-fade passed
            # through both arms straight out sideways, like a "T"
            up_r = (0.5 + 0.5 * math.tanh(4.0 * math.sin(math.pi * (n + ph) / 2.0))) * k_in
            up_l = (1.0 - up_r / max(1e-6, k_in)) * k_in
            flick = 0.15 * math.sin(2 * math.pi * ph)
            # raised: the hand high above the shoulder, a little out (open hand); down: the hand on the waist. The hand
            # travels in a straight line between the two (the arm solver bends the arm): it comes down in front of
            # the body, never sweeping out sideways through a "T"
            done_ik = False
            if hasattr(p, "shoulders") and hasattr(p, "arm_len") and type(p).__name__ != "PhotoPerson":
                try:
                    for side, upk, sg in (("R", up_r, 1), ("L", up_l, -1)):
                        sx0, sy0 = p.shoulders[side]
                        hip_y = sy0 + 0.80 * p.arm_len
                        ux, uy = sx0 + sg * 0.30 * p.arm_len, sy0 - 0.78 * p.arm_len + 0.06 * p.arm_len * math.sin(2 * math.pi * ph)
                        wx, wy = sx0 + sg * 0.05 * p.arm_len, hip_y
                        ua, la = self.arm_ik(p, side, wx + (ux - wx) * upk, wy + (uy - wy) * upk)
                        pose["uarm_" + side], pose["larm_" + side] = ua, la
                    done_ik = True
                except (ValueError, ZeroDivisionError):
                    done_ik = False
            if not done_ik:
                pose["uarm_R"] = -0.55 + (-2.35 + 0.55) * up_r
                pose["larm_R"] = 1.5 + (-0.75 + flick - 1.5) * up_r
                pose["uarm_L"] = 0.55 + (2.35 - 0.55) * up_l
                pose["larm_L"] = -1.5 + (0.75 - flick + 1.5) * up_l
            pose["hand_R"] = "open" if up_r > 0.45 else None
            pose["hand_L"] = "open" if up_l > 0.45 else None
            pose["head"] = 0.10 * (up_r - up_l) + 0.03 * dip
            face["expr"] = "happy"
        elif A == "fight":
            # like the reference's punch: fists up in a guard (elbows low, knees bent, bouncing lightly), then a quick
            # wind-up, a fast straight punch at the other's face, a hold on the hit (a star bursts there) and the
            # fist pulled back. (Before: a straight arm swung up and down like a pump handle.)
            L = getattr(p, "leg_len", 120.0)
            seed = (shash(act.cid) % 100) / 100.0
            wu, k, hit = punch_phase(lt, seed)
            k_in = ease(lt / 0.3)
            # guard: fists up by the chin, elbows down in front of the body
            self.hands_to(p, pose, k_in, -0.12, 1.7)
            pose["hand_R"] = pose["hand_L"] = "fist"
            bounce = 0.5 + 0.5 * math.sin(2 * math.pi * lt / 0.5)
            rdy = L * (0.05 + 0.02 * bounce) * k_in
            pose["leg_L_sy"] = pose["leg_R_sy"] = 1.0 - (0.05 + 0.02 * bounce) * k_in
            # the punching arm: pulled back a little on the wind-up, then straight out at head height
            # step in to arm's reach of the one in front (they stood a talking distance apart, so the fist hit air)
            # and aim at the face: higher for a taller opponent (a boy's straight punch landed on a man's shoulder)
            ahead = [o for o in st.actors.values() if o is not act and (o.x - act.x) * act.facing > 0]
            close_in = 0.0
            aim = -1.50
            if ahead:
                o = min(ahead, key=lambda a_: abs(a_.x - act.x))
                reach = getattr(p, "arm_len", 200) * 1.05 + 70
                close_in = max(0.0, abs(o.x - act.x) - reach) * k_in
                try:
                    mine = self.char_height(act.cid)
                    theirs = self.char_height(o.cid)
                    rise = 0.90 * theirs - 0.80 * mine          # face height above my shoulder
                    aim = -(math.pi / 2 + math.atan2(rise, max(1.0, reach)))
                    aim = max(-2.3, min(-1.3, aim))
                except (KeyError, AttributeError, TypeError):
                    pass
            gu, gl = pose["uarm_R"], pose["larm_R"]
            gu += 0.25 * wu
            pose["uarm_R"] = gu + (aim - gu) * k
            pose["larm_R"] = gl + (-0.05 - gl) * k
            rrot = -0.05 * wu + 0.06 * k
            rdx = close_in - 10 * wu + 34 * k
            pose["head"] = pose.get("head", 0) - 0.05 * k
            face["expr"] = "angry"
        elif A == "push":
            # a push goes ONE way - both hands toward the one who is pushed (the way the character faces), the body
            # leaning into it, shove after shove. (Both arms used to be spread out sideways like a scarecrow: no push
            # at all - "as if holding up two walls".)
            shove = 0.75 + 0.25 * math.sin(2 * math.pi * lt / 0.9)
            k = ease(lt / 0.4) * shove
            pose["uarm_R"] = -1.45 * k
            pose["larm_R"] = 0.22 - 0.2 * k
            pose["uarm_L"] = -1.05 * k
            pose["larm_L"] = -0.22 - 0.45 * k
            pose["hand_R"] = pose["hand_L"] = "open"
            rrot = 0.16 * k
            # (stepping in to arm's reach of the one in front: from a talking distance the hands pushed at air)
            ahead_ = [o for o in st.actors.values() if o is not act and (o.x - act.x) * act.facing > 0]
            if ahead_:
                near_ = min(abs(o.x - act.x) for o in ahead_)
                rdx = max(0.0, near_ - (getattr(p, "arm_len", 200) * 1.0 + 60)) * ease(lt / 0.4)
            face["expr"] = "angry"
        elif A == "pull":
            # 🪢 (2026-11-29, the user: "pulling somebody or a thing") a pull goes the other way than a push: both fists
            # out in front holding on, the body leaning BACK, heave after heave - on each heave the arms bend and the
            # body goes back a little further
            heave = 0.5 + 0.5 * math.sin(2 * math.pi * lt / 1.0)
            k = ease(lt / 0.4)
            pose["uarm_R"] = (-1.25 + 0.35 * heave) * k
            pose["larm_R"] = 0.22 + (-0.25 - 0.55 * heave) * k
            pose["uarm_L"] = (-0.95 + 0.30 * heave) * k
            pose["larm_L"] = -0.22 + (-0.35 - 0.45 * heave) * k
            pose["hand_R"] = pose["hand_L"] = "fist"
            rrot = -(0.10 + 0.08 * heave) * k
            # (stepping in to arm's reach of the one - or the thing - in front, so the hands hold on to them)
            ahead_ = [o for o in st.actors.values() if o is not act and (o.x - act.x) * act.facing > 0]
            near_ = min((abs(o.x - act.x) for o in ahead_), default=0.0)
            step_in = max(0.0, near_ - (getattr(p, "arm_len", 200) * 0.95 + 40)) * k if ahead_ else 0.0
            rdx = step_in - (8 + 16 * heave) * k
            pose["leg_L_sy"] = pose["leg_R_sy"] = 1.0 - 0.05 * k
            face["expr"] = "angry"
        elif A == "fall":
            # like the reference: the legs give way, the person drops backwards onto the floor (accelerating like
            # gravity), bumps once and ends up sitting, leaning back on both hands, dazed. (Before, the whole
            # stiff body tipped over sideways like a falling plank.)
            L = getattr(p, "leg_len", 120.0)
            if lt < 0.18:                                  # the knees give
                u = ease(lt / 0.18)
                rdy = L * 0.18 * u
                pose["leg_L_sy"] = pose["leg_R_sy"] = 1.0 - 0.18 * u
                arms = 0.4 * u
                face["eyes"] = "wide"
            elif lt < 0.5:                                 # dropping (faster and faster)
                u = (lt - 0.18) / 0.32
                rdy = L * (0.18 + 0.62 * u * u)
                if u > 0.55:
                    pose["sit"] = True
                else:
                    pose["leg_L_sy"] = pose["leg_R_sy"] = 0.82 - 0.3 * u
                rrot = 0.10 * u                            # leaning back
                arms = 0.4 + 0.6 * u                       # the arms go out to catch the fall
                face["eyes"] = "wide"
            else:                                          # on the floor: a small bump, then sitting propped up
                w = lt - 0.5
                bump = math.exp(-w * 9) * math.sin(w * 22) * 0.04
                rdy = L * (0.80 - bump)
                pose["sit"] = True
                rrot = 0.10 + 0.02 * osc(lt, 3.1)
                arms = 1.0
                face["eyes"] = "half" if w < 1.2 else "open"
                face["expr"] = "sad" if w < 1.2 else face.get("expr", "neutral")
                pose["head"] = pose.get("head", 0) + 0.07 * math.sin(w * 2.2) * math.exp(-w * 0.6)   # shaking it off
            # the hands reach down and out to the floor beside the hips (propping the body up)
            pose["uarm_R"], pose["uarm_L"] = -0.06 - 0.55 * arms, 0.06 + 0.55 * arms
            pose["larm_R"], pose["larm_L"] = 0.22 - 0.25 * arms, -0.22 + 0.25 * arms
            if arms > 0.6:
                pose["hand_R"] = pose["hand_L"] = "open"
        elif A in ("sit", "sleep"):
            # sits down cross-legged like the reference's people in the boat: the knees bend and the body lowers
            # (a little lean forward on the way down, a soft settle at the bottom), then sits breathing with the
            # hands on the knees; while talking one hand comes up with a raised finger / an open palm, as they do.
            baby = getattr(p, "base", "") == "baby"
            L = p.leg_len
            # 🪑 on a chair / a bench / the edge of a bed (Stage._seats): down to the SEAT only, in about half a second;
            # the legs are then the seated ones - thighs forward, shins down, feet on the ground (draw_actor)
            seat_h = self.seat_hips(act, p) if A == "sit" and not baby else None
            T_sit = 0.5 if seat_h else 0.7
            if baby:
                k = 1.0
            elif lt < T_sit:
                k = ease(lt / T_sit)
            else:
                k = 1.0 + (0.02 if seat_h else 0.04) * math.exp(-(lt - T_sit) * 8) * math.sin((lt - T_sit) * 18)   # settles
            # (down until the folded legs rest on the ground: the hips stay a lap's height above it)
            down = max(L * 0.25, L - getattr(p, "lap_h", L * 0.2) * 0.94) if not baby else L * 0.8
            if seat_h:
                down = L - seat_h
                pose["seat"] = seat_h
            rdy = down * min(1.0, k) + down * (k - 1.0 if k > 1.0 else 0.0)
            if k < 0.55:
                pose["leg_L_sy"] = pose["leg_R_sy"] = 1.0 - 0.8 * k      # the knees give (feet stay down)
            else:
                pose["sit"] = True
            lean = math.sin(math.pi * min(1.0, k)) if lt < 0.7 else 0.0
            pose["head"] = pose.get("head", 0) + 0.10 * lean
            rrot = 0.03 * lean
            kk = min(1.0, k)
            pose["uarm_L"] = 0.06 + 0.32 * kk
            pose["larm_L"] = -0.22 - 0.85 * kk
            pose["uarm_R"] = -0.06 - 0.32 * kk
            pose["larm_R"] = 0.22 + 0.85 * kk
            # ...the hands rest on the knees, elbows a little out (the lap says where its knees are). Both forearms
            # used to fold in across the lap, the hands crossed in the middle - every seated person the same "X".
            knee = getattr(p, "knee", None)
            if seat_h and getattr(p, "seat_knee", None):
                knee = p.seat_knee                    # (🪑 on a seat the knees are in front of the hips, not out to the sides)
            if knee and hasattr(p, "shoulders") and hasattr(p, "arm_len") and type(p).__name__ != "PhotoPerson" and A == "sit":
                # (not everybody sits the same way: a man's hands lie on his knees; a woman's are folded in her lap,
                # one over the other; an old person keeps one on the knee and one in the lap)
                lap = getattr(p, "lap_rest", knee)
                if seat_h and getattr(p, "seat_lap", None):
                    lap = p.seat_lap
                spot = {"R": knee, "L": knee}
                if getattr(p, "female", False) and not getattr(p, "child", False):
                    spot = {"R": lap, "L": (lap[0] * 0.4, lap[1] + getattr(p, "aw", 25) * 0.5)}
                elif getattr(p, "old", False):
                    spot = {"R": knee, "L": lap}
                try:
                    for sd, sg in (("R", 1), ("L", -1)):
                        ua, la = self.arm_ik(p, sd, sg * spot[sd][0], spot[sd][1])
                        rest_u, rest_l = (-0.06, 0.22) if sd == "R" else (0.06, -0.22)
                        pose["uarm_" + sd] = rest_u + (ua - rest_u) * kk
                        pose["larm_" + sd] = rest_l + (la - rest_l) * kk
                except (ValueError, ZeroDivisionError, KeyError):
                    pass
            if A == "sit" and act.reading(t) and hasattr(p, "shoulders") and hasattr(p, "arm_len") and type(p).__name__ != "PhotoPerson":
                # 📖 reading: the open book held in both hands in front of the chest, elbows low, the head bowed over
                # it and the eyes on the page; now and then one hand turns a page
                try:
                    turn = max(0.0, math.sin(2 * math.pi * (lt / 6.5 + rnd_phase))) ** 24
                    # (LOW, over the lap - where a seated reader holds a book: the arms hang nearly straight, the elbows
                    # a little bent beside the body. Held up at the chest the elbows stood out sideways like wings.)
                    # (📖 2026-11-29, the user: "reading position" - the book stood up in the air above two hands
                    # clasped on the lap: the hands now hold it by its two sides, a book's width apart)
                    # (held low over the lap and seen a little foreshortened - the forearms come toward us - so the
                    # elbows stay at the sides instead of standing out like wings)
                    # (📖 later that day, the user's reading reference: a reader holds the open book UP in front of the
                    # chest, where the eyes can reach it - not down on the lap at arm's length. The upper arms hang
                    # by the ribs, the forearms come up and toward us (foreshortened) to the book's two sides, the
                    # head bows to the page. The same for every body: man, woman, child, old.)
                    (blx, bly), (brx, bry) = p.shoulders["L"], p.shoulders["R"]
                    bmid, bhy = (blx + brx) / 2.0, (bly + bry) / 2.0 + (0.40 - 0.04 * turn) * p.arm_len
                    bhalf = 0.5 * (4.2 - 1.2 * turn) * getattr(p, "aw", 25)
                    # (arm_nat: the elbows stay by the ribs - with the plain IK they stood out like wings)
                    if not (self.arm_nat(p, pose, "R", bmid + bhalf, bhy, kk, near=0.3)
                            and self.arm_nat(p, pose, "L", bmid - bhalf, bhy, kk, near=0.3)):
                        raise ValueError
                    pose["head_dy"] = pose.get("head_dy", 0) + 9.0 * kk
                    face["eyes"] = "half"
                    face["look"] = (0.6 * math.sin(2 * math.pi * lt / 2.8), 3.2)      # along the lines, down the page
                    pose["_book"] = kk
                except (ValueError, ZeroDivisionError, KeyError):
                    pass
            elif lt >= 0.7 and A == "sit":
                # breathing, a slow sway of the seated body
                pose["head_dy"] = pose.get("head_dy", 0) + 1.2 * math.sin(2 * math.pi * lt / 3.6)
                rrot += 0.012 * drift(lt * 0.6, rnd_phase)
                if talking and hasattr(p, "shoulders") and hasattr(p, "arm_len") and type(p).__name__ != "PhotoPerson":
                    g = osc(t, 4.2, rnd_phase)
                    if g > 0.1:
                        kg = ease((g - 0.1) / 0.4)
                        sx0, sy0 = p.shoulders["R"]
                        try:
                            # the hand up by the chin with the elbow low (a hand at chest height could only be reached with the
                            # forearm lying flat across the chest - the robot pose again)
                            ua, la = self.arm_ik(p, "R", sx0 - 0.10 * p.arm_len, sy0 - 0.06 * p.arm_len)
                            pose["uarm_R"] += (ua - pose["uarm_R"]) * kg
                            pose["larm_R"] += (la - pose["larm_R"]) * kg + 0.08 * osc(t, 0.6, rnd_phase) * kg
                            if kg > 0.5:
                                pose["hand_R"] = "point" if int(t / 4.2 + rnd_phase) % 2 == 0 else "open"
                        except (ValueError, ZeroDivisionError):
                            pass
            if A == "sleep":
                face["eyes"] = "closed"
                pose["head"] = 0.25
        elif A == "laugh":
            # laughing in bursts like a person (and the reference's villain): "ha-ha-ha-ha" - the head tips back and
            # the shoulders bob with each "ha", then a breath, and the body folds forward a little at the end of a
            # burst. (Before: one even wobble that never stopped.)
            cyc = 1.9
            # A laugh is a burst at the start of what is said ("हा हा हा! …"), not a way of standing: after two
            # bursts it dies down and the rest of the line is simply spoken with a smile. (It went on in the same
            # loop for the whole line - nine seconds of a man rocking with one hand on his belly while talking.)
            lk = 1.0 if ld <= 4.2 else max(0.0, min(1.0, (3.9 - lt) / 0.6))
            u = ((lt + 0.15) % cyc) / cyc
            if u < 0.62:
                v = u / 0.62
                ha = abs(math.sin(math.pi * v * 4))                      # four "ha"s
                env = math.sin(math.pi * v)
                back = env
            else:
                ha, env = 0.0, 0.0
                back = -0.5 * math.sin(math.pi * (u - 0.62) / 0.38)     # folds forward, breathes in
            ha, env, back = ha * lk, env * lk, back * lk
            # (the head goes well back and the shoulders shake visibly: at half this size it read as a nod)
            pose["head"] = pose.get("head", 0) - 0.2 * back + 0.05 * ha * env
            pose["head_dy"] = pose.get("head_dy", 0) - 6 * ha * env
            rdy = 9 * ha * env
            rrot = -0.05 * back
            if lk > 0.3:
                face["eyes"] = "happy"
            if lk > 0.3 and (not talking or env > 0.35):
                face["mouth"] = "laugh" if env > 0.15 else face.get("mouth", "X")
            if lk <= 0.02:
                face["expr"] = "happy"
            # a hand on the belly while laughing: the arm solver puts it there with the elbow hanging naturally
            # (fixed angles laid the forearm dead flat across the body)
            ik = None
            if type(p).__name__ != "PhotoPerson" and hasattr(p, "shoulders") and hasattr(p, "arm_len"):
                (lx, ly), (rx2, ry2) = p.shoulders["L"], p.shoulders["R"]
                try:
                    ik = self.arm_ik(p, "R", (lx + rx2) / 2.0 + 0.12 * (rx2 - lx),
                                     (ly + ry2) / 2.0 + (0.78 + 0.02 * osc(lt, 0.3)) * p.arm_len)
                except (ValueError, ZeroDivisionError):
                    ik = None
            # (the hand goes to the belly with the laugh and comes away again when the laugh is over)
            r_u, r_l = (ik if ik else (0.2, 1.4))
            pose["uarm_R"] = -0.06 + (r_u + 0.06) * lk
            pose["larm_R"] = 0.22 + (r_l - 0.22) * lk
            # the other hand opens toward the one they laugh with / at, moving with the "ha"s
            pose["uarm_L"] = 0.06 + 0.45 * env
            pose["larm_L"] = -0.22 - (0.55 + 0.10 * ha) * env
            if env > 0.4:
                pose["hand_L"] = "open"
        elif A == "cry":
            # like the reference's crying woman: the head bowed, the body hunched, the shoulders heaving in sobs -
            # bursts of three quick heaves, then a breath. The open hands cover the eyes; now and then one hand wipes
            # an eye while the other rests on the chest.
            k = ease(lt / 0.5)
            cyc = 1.7
            u = ((lt + rnd_phase) % cyc) / cyc
            sob = abs(math.sin(math.pi * (u / 0.5) * 3)) if u < 0.5 else 0.0
            sob *= k
            # the head bows down into the hands (the hands stay low with the elbows down; hands raised to the eyes
            # pushed the elbows out sideways at face height)
            pose["head"] = pose.get("head", 0) + 0.20 * k + 0.03 * sob
            pose["head_dy"] = pose.get("head_dy", 0) + 14 * k + 3 * sob
            rdy = 5 * k + 4 * sob
            rrot = 0.025 * k
            wipe = int((lt + rnd_phase * 5) / 3.4) % 2 == 1
            done = False
            if not wipe:
                done = self.hands_to(p, pose, k, -0.06 + 0.02 * sob, 2.3)
                if done:
                    pose["hand_R"] = pose["hand_L"] = "open"
            elif hasattr(p, "shoulders") and hasattr(p, "arm_len") and type(p).__name__ != "PhotoPerson":
                (lx, ly), (rx2, ry2) = p.shoulders["L"], p.shoulders["R"]
                mid, sy0 = (lx + rx2) / 2.0, (ly + ry2) / 2.0
                aw = getattr(p, "aw", 25)
                try:
                    ua, la = self.arm_ik(p, "L", mid - 1.0 * aw + 0.5 * aw * math.sin(2 * math.pi * lt / 0.7), sy0 - 0.07 * p.arm_len)
                    pose["uarm_L"], pose["larm_L"] = ua, la
                    ua, la = self.arm_ik(p, "R", mid + 0.6 * aw, sy0 + 0.58 * p.arm_len)
                    pose["uarm_R"], pose["larm_R"] = ua, la
                    pose["hand_L"] = "open"
                    done = True
                except (ValueError, ZeroDivisionError):
                    done = False
            if not done:
                pose["uarm_R"], pose["larm_R"] = 0.25, 2.3
                pose["uarm_L"], pose["larm_L"] = -0.25, -2.3
            if not talking:
                face["mouth"] = "cry"
            face["eyes"] = "half"
        elif A == "angry":
            # fists on the hips, elbows out
            sw = (p.shoulders["R"][0] - p.shoulders["L"][0]) if hasattr(p, "shoulders") else 0
            if not (sw and self.hands_to(p, pose, 1.0, 0.80, sw / getattr(p, "aw", 25) + 0.9)):
                # (photo people) upper arm out, forearm bent back in to the hip – the old values bent it further
                # outward, which looked like a shrug
                pose["uarm_R"], pose["larm_R"] = -0.55, 1.5
                pose["uarm_L"], pose["larm_L"] = 0.55, -1.5
            pose["head"] = -0.05
            # like the reference: an angry finger pointed at the other person, wagging on the words (the other hand
            # stays on the hip)
            k_pt = ease(lt / 0.25)
            wag = 0.12 * math.sin(2 * math.pi * lt / 0.5) if talking else 0.04 * osc(lt, 1.3)
            pose["uarm_R"] = -0.06 + (-0.95 - (-0.06)) * k_pt
            pose["larm_R"] = 0.22 + (-0.95 + wag - 0.22) * k_pt
            if k_pt > 0.5:
                pose["hand_R"] = "point"
            if not talking:
                face["mouth"] = "frown"
        elif A == "scared":
            # a gentle tremble (a fast back-and-forth every 3 frames looked like a broken video)
            rdx = 2.2 * osc(lt, 0.28) + 0.8 * osc(lt, 0.45, 0.3)
            # nervous hands clasped together in front of the belly, head pulled in (like the reference). Hands up at
            # the face made the flat arm solver push the elbows straight out sideways at shoulder height - a robot
            # pose (a real forearm would point at the camera there, which a flat arm can't do)
            pose["head"] = pose.get("head", 0) + 0.06
            rdy = rdy + 6
            # like the reference: both hands come up to the mouth / chin, elbows close to the body, and tremble
            k_up = ease(lt / 0.35)
            if not self.hands_to(p, pose, k_up, -0.10 + 0.015 * osc(lt, 0.2), 2.4):
                pose["uarm_R"], pose["larm_R"] = 0.3, 2.2
                pose["uarm_L"], pose["larm_L"] = -0.3, -2.2
            elif k_up > 0.6:
                pose["hand_R"] = pose["hand_L"] = "open"
            face["eyes"] = "wide"
            if not talking:
                face["mouth"] = "o"
        elif A == "think":
            # thinking: a finger on the chin, the other arm across the waist holding that elbow, the head tilted,
            # the eyes up and to the side (looking now one way, now the other), now and then the finger taps
            k = ease(lt / 0.45)
            done = False
            if hasattr(p, "shoulders") and hasattr(p, "arm_len") and type(p).__name__ != "PhotoPerson":
                (lx, ly), (rx, ry) = p.shoulders["L"], p.shoulders["R"]
                mid, sy0 = (lx + rx) / 2.0, (ly + ry) / 2.0
                aw = getattr(p, "aw", 25)
                tap = 0.06 * max(0.0, math.sin(2 * math.pi * lt / 0.35)) if int(lt / 2.6) % 2 == 1 else 0.0
                try:
                    # ☝ (2026-11-29, the user's pictures: the finger beside the cheek with the hand cut off from its arm,
                    # the other hand a pale glove floating at the waist) the finger now really rests on the CHIN - the
                    # hand goes to the chin's own height, a little to the side - and the other hand comes to the
                    # thinking arm's ELBOW and closes round it (where the IK puts that elbow), not to an empty spot.
                    chin = getattr(p, "chin_y", sy0 - 0.12 * p.arm_len)
                    # (the IK places the grip of the hand and the raised index finger reaches above it: the grip just
                    # under the jaw and off to its side, so the fingertip rests on the side of the chin - not across
                    # the mouth - and the forearm stands upright under it. Lower than this, a flat arm can only
                    # reach with the elbow thrown out sideways and the forearm lying across the chest.)
                    # (💪 the thinking arm's elbow stays at the side of the ribs and the forearm folds up to the chin -
                    # arm_nat; the other forearm lies across the waist, its hand under that elbow)
                    if not self.arm_nat(p, pose, "R", mid + 2.0 * aw, chin + 1.1 * aw, k, tap):
                        raise ValueError
                    ua = pose["uarm_R"] if k > 0.999 else None
                    a_up = p.arm_len * 0.48 - 4
                    ua_full = ua if ua is not None else pose["uarm_R"]
                    ex_ = p.shoulders["R"][0] - a_up * math.sin(ua_full)
                    ey_ = p.shoulders["R"][1] + a_up * math.cos(ua_full)
                    if not self.arm_nat(p, pose, "L", ex_ - 0.9 * aw, ey_ + 0.2 * aw, k):
                        raise ValueError
                    if k > 0.5:
                        pose["hand_R"] = "point"
                        pose["hand_L"] = "fist"          # (closed round the elbow: it holds it)
                    done = True
                except (ValueError, ZeroDivisionError):
                    done = False
            if not done:
                pose["uarm_R"] = 0.35
                pose["larm_R"] = 2.5
            side = 1 if int((lt + rnd_phase * 4) / 3.1) % 2 == 0 else -1
            pose["head"] = pose.get("head", 0) + 0.09 * k + 0.02 * drift(lt * 0.5, rnd_phase)
            face["look"] = (1.8 * side, -3.0)
            if not talking:
                face["mouth"] = "X"
        elif A == "point":
            # the arm comes out fast and settles with a small overshoot; the elbow keeps a little bend and the index
            # finger points (a dead-straight arm with a closed hand looked like a stick)
            k = back_ease(min(1.0, lt / 0.3)) * ease((ld - lt) / 0.4)
            pose["uarm_R"] = -0.06 - 1.24 * k
            pose["larm_R"] = 0.22 - 0.52 * k
            pose["hand_R"] = "point" if k > 0.3 else None
            pose["head"] = pose.get("head", 0) - 0.03 * k
        elif A == "clap":
            ph = math.sin(lt * math.pi * 2 / 0.4)
            # the hands meet in front of the chest and open again (gap in hand widths)
            # claps in front of the chest with the elbows down (same reason as namaste); the hands meet sharply and
            # open softly - a clap is quick on the way in
            snap = 0.5 + 0.5 * math.copysign(abs(ph) ** 0.6, ph)
            if not self.hands_to(p, pose, 1.0, 0.08, 0.15 + 1.3 * snap):
                pose["uarm_R"] = 0.4
                pose["larm_R"] = 1.0 + 0.25 * ph
                pose["uarm_L"] = -0.4
                pose["larm_L"] = -1.0 - 0.25 * ph
            pose["hand_R"] = pose["hand_L"] = "open"
            face["expr"] = "happy"
        elif A == "work":
            # 🔨 working with the hands (making, hammering, sawing, fixing): the head bent over the work, one hand
            # holding it steady in front of the body, the other lifted slowly and brought down quickly, again and
            # again - a blow every 0.7 s
            ph = (lt % 0.7) / 0.7
            up = ease(ph / 0.6) if ph < 0.6 else max(0.0, 1.0 - (ph - 0.6) / 0.12)
            pose["uarm_R"] = -0.5 - 0.4 * up
            pose["larm_R"] = 0.35 - 1.5 * up
            pose["uarm_L"] = -0.15
            pose["larm_L"] = -0.7
            pose["head"] = pose.get("head", 0) + 0.11
            pose["head_dy"] = pose.get("head_dy", 0.0) + 7
            face["look"] = (0.0, 3.0)
        elif A == "search":
            # 🔎 looking for something: a hand up at the head (puzzled, scratching it), the head and the eyes going slowly from one side to
            # the other, the body leaning after them - and a puzzled face
            sw = math.sin(2 * math.pi * lt / 2.4)
            k = ease(min(1.0, lt / 0.35)) * ease((ld - lt) / 0.35)
            pose["uarm_R"] = -1.15 * k
            pose["larm_R"] = -2.55 * k
            pose["head"] = pose.get("head", 0) + 0.10 * sw * k
            pose["head_dy"] = pose.get("head_dy", 0.0) + 3 * k
            face["look"] = (2.6 * sw, 1.2)
            face["expr"] = "worried" if not talking else face["expr"]
        elif A == "give":
            # 🤲 handing something over: the arm comes out toward the other one at chest height with the palm open,
            # holds, and goes back
            k = back_ease(min(1.0, lt / 0.4)) * ease((ld - lt) / 0.45)
            pose["uarm_R"] = -0.06 - 0.92 * k
            pose["larm_R"] = 0.22 - 0.3 * k
            pose["hand_R"] = "open" if k > 0.3 else None
            pose["head"] = pose.get("head", 0) - 0.04 * k
            face["expr"] = "happy" if not talking else face["expr"]
        elif A == "pat":
            # 🫶 stroking somebody's head, patting a shoulder: the arm reaches out and a little down toward the
            # other one, and the open hand moves gently up and down
            k = ease(min(1.0, lt / 0.45)) * ease((ld - lt) / 0.45)
            stroke = 0.09 * math.sin(2 * math.pi * lt / 0.9)
            pose["uarm_R"] = -0.06 - (0.98 + stroke) * k
            pose["larm_R"] = 0.22 - (0.1 - stroke) * k
            pose["hand_R"] = "open" if k > 0.3 else None
            pose["head"] = pose.get("head", 0) + 0.06 * k
            face["expr"] = "happy" if not talking else face["expr"]
        elif A == "bow":
            # a bow toward the viewer: the head goes down, the body dips, hands joined (tilting the torso turned it
            # into a sideways lean that looked like falling over)
            k = ease(lt / 0.5) * ease((ld - lt) / 0.5)
            # 🙏 pranam: the palms joined at the chest with the elbows low (as in namaste), the head bowed deep over
            # them, the eyes lowered, the body dipping a little. (The hands used to be clasped at the belly with both
            # elbows straight out to the sides - a stiff, square pose nobody bows in.)
            pose["head_dy"] = pose.get("head_dy", 0.0) + 14 * k
            pose["head"] = pose.get("head", 0) + 0.2 * k
            rdy = 0.07 * getattr(p, "leg_len", 120) * k
            if self.hands_to(p, pose, k, 0.16, 0.0, rest=(-0.06, 0.22, 0.06, -0.22), short=NAMASTE_ARMS) and k > 0.5:
                pose["hand_R"] = pose["hand_L"] = "pray"
            if k > 0.6:
                face["eyes"] = "half"
        elif A in ("nod", "yes"):
            # nodding like a person agreeing: two quick, firm nods (down fast, up softer), a pause, again
            cyc = 1.9
            u = ((lt + rnd_phase) % cyc) / cyc
            v = u / 0.42 if u < 0.42 else 1.0
            nod = 0.0
            if v < 1.0:
                q = (v * 2) % 1.0                           # two nods
                nod = math.sin(math.pi * q) ** 2 if q < 1.0 else 0.0
            pose["head_dy"] += 8 * nod
            pose["head"] += 0.10 * nod
            face["eyes"] = "half" if nod > 0.7 else face.get("eyes", "open")
        elif A in ("no", "shake"):
            # shaking the head: two or three turns, slowing down, then a pause
            cyc = 2.2
            u = ((lt + rnd_phase) % cyc) / cyc
            sh = math.sin(2 * math.pi * u * 3 / 0.6) * (1 - u / 0.6) if u < 0.6 else 0.0
            pose["head"] += 0.15 * sh
            pose["head_dx"] = pose.get("head_dx", 0) + 3 * sh
        elif A in ("call", "shout"):
            # 📣 calling out to somebody far off / calling them over: one hand cupped beside the mouth, the other arm
            # up, its hand beckoning ("come here"), the head a little back, the mouth wide open with every call
            k = back_ease(min(1.0, lt / 0.3)) * ease((ld - lt) / 0.35)
            cry = ((lt + 0.15) % 2.0) < 1.25                       # a long call, a breath, again
            beck = math.sin(2 * math.pi * lt / 0.62)
            pose["uarm_R"] = -0.06 - 1.55 * k
            pose["larm_R"] = 0.22 + (-1.25 - 0.55 * max(0.0, beck)) * k
            if k > 0.25:
                pose["hand_R"] = "half" if beck > 0.15 else "open"
            if hasattr(p, "shoulders") and hasattr(p, "arm_len") and type(p).__name__ != "PhotoPerson":
                (lx, ly), (rx, ry) = p.shoulders["L"], p.shoulders["R"]
                aw = getattr(p, "aw", 25)
                chin = getattr(p, "chin_y", (ly + ry) / 2.0 - 0.12 * p.arm_len)
                if self.arm_nat(p, pose, "L", (lx + rx) / 2.0 - 1.9 * aw, chin + 1.3 * aw, k) and k > 0.4:
                    pose["hand_L"] = "four"
            pose["head"] = pose.get("head", 0) - 0.05 * k
            pose["head_dy"] = pose.get("head_dy", 0.0) - 5 * k
            if not talking:
                face["mouth"] = "D" if (cry and k > 0.5) else "X"
                face["expr"] = "brows" if cry else face["expr"]
        # 🤲 using a thing - eating, drinking, stirring the pot, sawing, knocking: the hand goes TO it (use_pose)
        if act.uses and type(p).__name__ != "PhotoPerson" and hasattr(p, "shoulders") and hasattr(p, "arm_len"):
            use = act.use_at(t)
            if use is not None:
                try:
                    rdx, rdy, rrot = self.use_pose(st, act, p, t, use, pose, face, talking, rdx, rdy, rrot)
                except (ValueError, ZeroDivisionError, KeyError):
                    pass
        # hit by someone's punch (like the reference: the head is knocked back, the eyes shut, a hand to the chest)
        r = self.hit_by(st, act, t)
        if r > 0.01:
            pose["head"] = pose.get("head", 0) - 0.18 * r
            pose["head_dx"] = pose.get("head_dx", 0) - 6 * r
            rdx -= 24 * r
            rrot -= 0.04 * r
            face["eyes"] = "closed" if r > 0.5 else face.get("eyes", "open")
            face["expr"] = "sad"
            if A not in ("fight",) and hasattr(p, "shoulders") and type(p).__name__ != "PhotoPerson":
                (lx, ly), (rx2, ry2) = p.shoulders["L"], p.shoulders["R"]
                try:
                    ua, la = self.arm_ik(p, "R", (lx + rx2) / 2.0 + 0.15 * (rx2 - lx), (ly + ry2) / 2.0 + 0.45 * p.arm_len)
                    pose["uarm_R"] += (ua - pose["uarm_R"]) * min(1.0, 2 * r)
                    pose["larm_R"] += (la - pose["larm_R"]) * min(1.0, 2 * r)
                except (ValueError, ZeroDivisionError):
                    pass
        # 🤼 pushed or pulled by somebody (2026-11-29): the one in front of a pusher rocks back with every shove; the one
        # a puller holds is drawn toward them with every heave - unless they do something of their own (fall, fight …)
        if A not in ("fall", "fight", "push", "pull", "sleep", "sit", "run", "walk"):
            sh = self.shoved_by(st, act, t)
            if abs(sh) > 0.01:
                away = 1.0 if sh > 0 else -1.0
                rrot += -0.09 * abs(sh) * away
                rdx += -30 * abs(sh) * away
                pose["head"] = pose.get("head", 0) - 0.06 * abs(sh) * away
                if sh > 0.5 and not talking:
                    face["expr"] = "scared"
        base = getattr(p, "base", "")
        if base == "baby" and self.baby_sits(A):
            # a baby can't stand on its own: it sits on the ground (legs folded into the lap)
            rdy = p.leg_len * 0.8
            pose["sit"] = True
            if A in ("idle", "talk", "nod", "yes", "no", "shake") and not talking:
                pose["uarm_L"], pose["larm_L"] = 0.3, -0.9
                pose["uarm_R"], pose["larm_R"] = -0.3, 0.9 + 0.15 * osc(t, 1.3, rnd_phase)
        # something carried in the left hand (bag, pot, torch, lantern): that arm keeps holding it (a left-hand
        # gesture would swing the bag up), unless the action needs both hands
        # (two-hand actions - crying, clapping, namaste - are then done with the free hand; a lantern held up at the
        # face floated in front of the chest)
        if A not in ("sit", "sleep", "fall", "dance", "jump", "celebrate") and not pose.get("sit"):
            self.carry_arm(p, pose, 0.0)
        # someone holding a long thing in the right hand (walking stick, oar, gun, sword) keeps it down: a gesture
        # of the right hand moves to the left hand (mirrored), and two-hand actions use only the left hand
        # (before, an old man crying lifted his walking stick up to his face with his hand)
        held = set(getattr(p, "extras", ()) or ()) & {"stick", "oar", "gun", "sword", "flute"}
        if held and A not in TRAVEL and not pose.get("sit"):
            ur, lr = pose.get("uarm_R", -0.06), pose.get("larm_R", 0.22)
            ul, ll = pose.get("uarm_L", 0.06), pose.get("larm_L", -0.22)
            r_moved = abs(ur + 0.06) > 0.15 or abs(lr - 0.22) > 0.3
            l_rest = abs(ul - 0.06) < 0.15 and abs(ll + 0.22) < 0.3
            if r_moved and l_rest:
                pose["uarm_L"], pose["larm_L"] = -ur, -lr
                pose["hand_L"] = pose.get("hand_R")
            pose["uarm_R"], pose["larm_R"] = -0.06, 0.22
            pose["hand_R"] = None
            if "stick" in held and type(p).__name__ != "PhotoPerson" and hasattr(p, "shoulders"):
                # 🦯 (2026-11-29, the user: "standing with his stick he is not holding his lathi as it should be")
                # standing, the stick is planted beside the foot and the hand rests on its top: the hand a little out
                # from the hip and just above it, the elbow bent at the side, the fingers closed round the wood
                sx_, sy_ = p.shoulders["R"]
                aw_ = getattr(p, "aw", 25)
                if self.arm_nat(p, pose, "R", sx_ + 1.5 * aw_, p.hip_y - 0.04 * p.leg_len, 1.0):
                    pose["hand_R"] = "fist"
                    pose["_stick"] = True
        wheel = getattr(p, "wheel", None)
        if wheel and A not in ARM_ACTIONS:
            # both hands on the rim of the steering wheel (10 and 2 o'clock), the wheel turns a little
            cx, cy, r = wheel
            turn = 0.12 * osc(t, 3.2, rnd_phase)
            pose["wheel"] = turn
            for side, sg in (("L", -1), ("R", 1)):
                a = -math.pi / 2 + sg * 1.0 + turn
                hx, hy = cx + math.cos(a) * r * 0.92, cy + math.sin(a) * r * 0.92
                ua, la = self.arm_ik(p, side, hx, hy)
                pose["uarm_" + side], pose["larm_" + side] = ua, la
        # 🎁 handing something over ("यह लो इनाम", "take this", "এই নাও"): the arm on the receiver's side reaches out
        # to them with an open hand - draw_actor puts the gift in it, and afterwards in the receiver's hand
        gv = self.give_at(st, t)
        if gv and gv[3] > 0 and gv[0] == act.cid and not pose.get("sit") \
                and type(p).__name__ != "PhotoPerson" and hasattr(p, "shoulders") and hasattr(p, "arm_len"):
            other = st.actors.get(gv[1])
            if other is not None:
                toward = 1 if (other.x - act.x) * act.facing > 0 else -1
                side = "R" if toward > 0 else "L"
                sx, sy = p.shoulders[side]
                try:
                    ua, la = self.arm_ik(p, side, sx + toward * 0.8 * p.arm_len, sy + 0.2 * p.arm_len)
                    kq = gv[3]
                    pose["uarm_" + side] = pose["uarm_" + side] + (ua - pose["uarm_" + side]) * kq
                    pose["larm_" + side] = pose["larm_" + side] + (la - pose["larm_" + side]) * kq
                    pose["hand_" + side] = "open"
                    pose["_give"] = side
                except (ValueError, ZeroDivisionError, KeyError):
                    pass
        # ✋ a bent arm never shows the limp hanging hand (2026-11-22, the user: the hand "front or back not
        # understandable"): drawn for an arm hanging by the side, it turned into a flat paddle on the hip, under the
        # chin, at the brow. A bent arm with no hand shape gets one that reads: a fist (its back and knuckles to the
        # viewer) on the hip and under the chin, four straight fingers (nails showing) shading the eyes, else a
        # loosely open hand (the light palm).
        for side in ("L", "R"):
            if pose.get("hand_" + side) is None and not pose.get("_give") and not pose.get("sit_hands"):
                bent = abs(pose.get("larm_" + side, 0.0)) > 0.8 or abs(pose.get("uarm_" + side, 0.0)) > 1.0
                if action == "work" and (abs(pose.get("larm_" + side, 0.0)) > 0.35 or abs(pose.get("uarm_" + side, 0.0)) > 0.3):
                    pose["hand_" + side] = "fist"          # (working hands hold the tool / the work)
                elif bent:
                    pose["hand_" + side] = ("fist" if action in ("angry", "think", "fight", "scared")
                                            else "four" if action == "search" else "half")
        # 🫃 a fat body's arms rest on the OUTSIDE of the belly (2026-11-21: hanging straight down from the shoulders
        # they lay across the belly and hid it - only a lump showed behind one arm, like a backpack). Only arms that
        # hang (a raised, pointing or holding arm keeps its exact angle); the forearm turns back in to the hip.
        if getattr(p, "base", "") in ("fatman", "fatwoman") and not pose.get("sit"):
            for side, out in (("L", 1.0), ("R", -1.0)):
                ua = pose.get("uarm_" + side)
                if ua is not None and abs(ua) < 0.45 and "_give" not in pose:
                    pose["uarm_" + side] = ua + out * 0.24
                    pose["larm_" + side] = pose.get("larm_" + side, 0.0) - out * 0.12
        return pose, face, rdx, rdy, rrot

    # ------------------------------------------------------------------ 🎁 gifts and ✨ cut-away pictures
    def give_at(self, st, t):
        """(giver, receiver, "giving" | "held", 0..1) when a line of this scene hands something over: "giving"
        while the hand is held out (from the words to just after the line), "held" afterwards (the receiver has
        it until the scene ends); None otherwise"""
        if self.plan.mode == "preview":
            return None
        for ln in st.lines:
            g = ln.get("give")
            giver = ln.get("speaker")
            if not g or giver not in st.actors:
                continue
            a, b = float(ln["start"]), float(ln["end"])
            g0 = max(a, a + float(g.get("at", 0.6)) * (b - a) - 0.25)
            g1 = b + 0.6
            if t < g0:
                continue
            to = g.get("to")
            if to not in st.actors or to == giver:
                others = [o for o in st.actors.values() if o.cid != giver and (self.plan.chars[o.cid].get("base") or "") not in ANIMAL_BASES]
                if not others:
                    continue
                to = min(others, key=lambda o: abs(o.x - st.actors[giver].x)).cid
            # the purse changes hands just before the giver's arm comes down again (else it went down with the arm,
            # as if taken back); the last number is how far the giver's arm is held out
            k_arm = ease((t - g0) / 0.4) * ease((g1 - t) / 0.4) if t < g1 else 0.0
            return giver, to, ("giving" if t < g1 - 0.5 else "held"), k_arm
        return None

    @staticmethod
    def draw_gift(dst, p, m, alpha=1.0):
        """a small tied cloth purse of coins at the end of a forearm (m = that forearm's frame)"""
        from PIL import ImageDraw
        lo = p.arm_len * 0.52
        aw = getattr(p, "aw", 25)
        cx, cy = apply(m, 0, lo + aw * 2.3)
        ex, ey = apply(m, 0, lo + aw * 2.3 + 100)
        unit = math.hypot(ex - cx, ey - cy) / 100.0
        r = aw * 1.45 * unit
        if r < 2:
            return
        d = ImageDraw.Draw(dst)
        ink = (44, 22, 18, 255)
        w = max(1, int(r * 0.12))
        d.polygon([(cx - r * 0.42, cy - r * 0.75), (cx + r * 0.42, cy - r * 0.75), (cx + r * 0.78, cy - r * 1.55),
                   (cx - r * 0.78, cy - r * 1.55)], fill=(176, 44, 40, 255), outline=ink)
        d.ellipse((cx - r, cy - r * 0.9, cx + r, cy + r * 1.1), fill=(190, 48, 42, 255), outline=ink, width=w)
        d.ellipse((cx - r * 0.72, cy - r * 0.2, cx - r * 0.1, cy + r * 0.75), fill=(150, 34, 34, 255))     # the shadow side
        d.line([(cx - r * 0.5, cy - r * 0.8), (cx + r * 0.5, cy - r * 0.8)], fill=(240, 196, 60, 255), width=max(2, int(r * 0.24)))
        d.ellipse((cx - r * 0.3, cy - r * 0.02, cx + r * 0.3, cy + r * 0.58), fill=(248, 206, 70, 255), outline=(150, 100, 20, 255))

    @staticmethod
    def set_at(st, t):
        """✏ (the drawn stretch of the scene at time t, the one before it while the two change over, how far the
        change is 0..1) - (None, None, 1) in a scene that is one drawing from start to end"""
        sets = getattr(st, "sets", None)
        if not sets:
            return None, None, 1.0
        # 🎬 (2026-11-29, the user's pictures: trees and a house half see-through, the field's lines running through
        # the trunks) the drawing of the place no longer melts from one into the other - during those 0.7 s two
        # drawings lay on top of each other at half strength. Like reference.mp4 it changes in one clean cut, on the
        # camera's own cut when one falls within 0.8 s of the word, else on the word.
        i = 0
        for j, x in enumerate(sets):
            if t >= Renderer._cut_time(st, float(x["start"])):
                i = j
        return sets[i], None, 1.0

    @staticmethod
    def shot_at(st, t):
        """🌐 (the reference picture that is the place at time t, the one before it while the two change over, how
        far the change is 0..1) - (None, None, 1) in a scene without reference pictures"""
        shots = getattr(st, "ref_shots", None)
        if not shots:
            return None, None, 1.0
        i = 0
        for j, x in enumerate(shots):
            if t >= Renderer._cut_time(st, float(x["start"])):
                i = j
        # (🎬 one clean cut, no two pictures on top of each other - see set_at)
        return shots[i]["file"], None, 1.0

    @staticmethod
    def _cut_time(st, t0):
        """🎬 when a change of the drawing at t0 is shown: on the nearest cut of the camera within 0.8 s (a new
        drawing then comes with a new shot, as in an edited film), else at t0 itself"""
        best = None
        for sh in getattr(st, "shots", None) or []:
            c = float(sh[0])
            if abs(c - t0) <= 0.8 and (best is None or abs(c - t0) < abs(best - t0)):
                best = c
        return t0 if best is None else best

    def insert_at(self, st, t):
        """(kind, start, end) while a cut-away picture is shown: a line that speaks of the stars / the moon in a
        place where they cannot be seen (a palace hall, a room, by day) cuts to the night sky for those words"""
        if self.plan.mode == "preview":
            return None
        for ln in st.lines:
            ins = ln.get("insert")
            if not ins:
                continue
            a, b = float(ln["start"]), float(ln["end"])
            if ins.get("kind") == "image":
                # 📎 the pictures attached to this line: shown for the whole line (to the start of the next one) -
                # the same spans and the same camera as for the other cartoon types (linepics.py)
                import linepics
                for s0, s1, files, camera in self.__dict__.setdefault("_picspans", {}).setdefault(st.si, linepics.spans(st.s)):
                    if s0 <= t < s1:
                        return ("image", tuple(files), camera), s0, s1
                continue
            s0 = max(a + 0.3, a + float(ins.get("at", 0.5)) * (b - a) - 0.3)
            s1 = min(st.b0, max(s0 + 1.8, min(b + 0.25, s0 + 3.4)))
            if s1 - s0 >= 1.2 and s0 <= t < s1:
                return ins.get("kind") or "stars", s0, s1
        return None

    def _line_picture(self, path):
        """an attached picture, ready for the screen: (the whole picture fitted into the frame on a clear canvas, a
        soft dark blurred copy that fills the frame behind it). The picture itself is never cropped or redrawn."""
        cache = self.__dict__.setdefault("_linepics", {})
        if path in cache:
            return cache[path]
        from PIL import ImageOps, ImageEnhance
        W, H = self.W, self.H
        src = Image.open(path)
        src = ImageOps.exif_transpose(src)            # a phone photo the way it was taken
        if src.mode in ("RGBA", "LA", "P"):
            rgba = src.convert("RGBA")
            flat = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
            flat.alpha_composite(rgba)
            src = flat.convert("RGB")
        else:
            src = src.convert("RGB")
        k = min(W / src.width, H / src.height)
        fw, fh = max(1, int(round(src.width * k))), max(1, int(round(src.height * k)))
        fit = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        fit.paste(src.resize((fw, fh), Image.LANCZOS), ((W - fw) // 2, (H - fh) // 2))
        kc = max(W / src.width, H / src.height) * 1.12
        cover = src.resize((max(W, int(src.width * kc)), max(H, int(src.height * kc))), Image.BILINEAR)
        l, tp = (cover.width - W) // 2, (cover.height - H) // 2
        cover = cover.crop((l, tp, l + W, tp + H)).resize((W // 8, H // 8), Image.BILINEAR)
        cover = cover.filter(ImageFilter.GaussianBlur(6)).resize((W, H), Image.BILINEAR)
        cover = ImageEnhance.Brightness(cover).enhance(0.55)
        if len(cache) > 6:
            cache.clear()
        cache[path] = (fit, cover)
        return cache[path]

    def _line_picture_frame(self, path, idx, prog):
        """one attached picture with a slow camera move: it grows gently towards the full frame (or settles back
        from it) and drifts a little - the whole picture stays visible all the time"""
        fit, cover = self._line_picture(path)
        W, H = self.W, self.H
        e = ease(max(0.0, min(1.0, prog)))
        grow = idx % 2 == 0
        z = (0.94 + 0.06 * e) if grow else (1.0 - 0.06 * e)        # 94 % … 100 % of the frame
        drift = (1.0 - z) * (0.5 if idx % 4 < 2 else -0.5)            # only inside the free margin
        dx = W * drift * 0.5
        # the blurred backdrop moves the other way, slowly (depth)
        bz = 1.06 - 0.04 * e
        out = cover.transform((W, H), Image.AFFINE, (1 / bz, 0, W * (1 - 1 / bz) / 2 + dx * 0.3, 0, 1 / bz, H * (1 - 1 / bz) / 2),
                              resample=Image.BILINEAR).convert("RGBA")
        moved = fit.transform((W, H), Image.AFFINE, (1 / z, 0, W * (1 - 1 / z) / 2 - dx / z, 0, 1 / z, H * (1 - 1 / z) / 2),
                              resample=Image.BICUBIC)
        out.alpha_composite(moved)
        return out.convert("RGB")

    def insert_frame(self, st, ins, t):
        kind, s0, s1 = ins
        if isinstance(kind, tuple) and kind[0] == "image":
            import linepics
            pics = self.__dict__.get("_pics")
            if pics is None:
                pics = self._pics = linepics.Pictures(self.W, self.H)
            return pics.frame(list(kind[1]), s0, s1, t, kind[2])
        if isinstance(kind, tuple):
            files = kind[1]
            n = len(files)
            seg = (s1 - s0) / n
            i = min(n - 1, int((t - s0) / seg))
            fade = min(0.6, seg * 0.3)
            a = s0 + i * seg
            # (each picture keeps moving through the soft change to the next one)
            img = self._line_picture_frame(files[i], i, (t - a + (fade if i > 0 else 0)) / (seg + fade))
            if i + 1 < n and t > a + seg - fade:
                nxt = self._line_picture_frame(files[i + 1], i + 1, (t - (a + seg - fade)) / (seg + fade))
                img = Image.blend(img, nxt, ease((t - (a + seg - fade)) / fade))
            return img
        args = ("sky", "night", [], max(0.25, self.k_wide * 1.7), "#0b1030", None, 37)
        b = self.__dict__.setdefault("_inserts", {}).get(kind)
        if b is None:
            b = self.bg_from_gallery(args)
            if b is None:
                b = scenery.paint(*args[:6], seed=args[6])
                self.bg_to_gallery(args, b)
            self._inserts[kind] = b
        back, ppu = b["back"], b["ppu"]
        wind.bake_clouds(b)                       # (🍃 this sky is shown as painted: its clouds where they start)
        W, H = self.W, self.H
        # the upper sky, moon and stars, with a slow push in
        prog = (t - s0) / max(0.1, s1 - s0)
        zoom = 1.0 + 0.07 * ease(prog)
        top = scenery.Y0 + 30
        vh = min(1250.0, (-600) - top) / zoom
        vw = vh * W / H
        if vw > (scenery.X1 - scenery.X0) * 0.96:
            vw = (scenery.X1 - scenery.X0) * 0.96
            vh = vw * H / W
        cxw = 0.0
        cyw = top + (min(1250.0, (-600) - top)) * 0.5
        box = ((cxw - vw / 2 - b["x0"]) * ppu, (cyw - vh / 2 - b["y0"]) * ppu, (cxw + vw / 2 - b["x0"]) * ppu, (cyw + vh / 2 - b["y0"]) * ppu)
        return back.convert("RGB").resize((W, H), Image.BILINEAR, box=box)

    @staticmethod
    def face_mood(st, act, t):
        """the expression from the tone of the line being said (speaker) or heard (listener), or None"""
        SPEAK = {"angry": "angry", "shout": "angry", "happy": "happy", "excited": "happy", "sad": "sad", "scared": "scared"}
        HEAR = {"angry": "sad", "shout": "scared", "happy": "happy", "excited": "happy", "sad": "sad", "scared": "scared"}
        for ln in st.lines:
            tone = (ln.get("tone") or "").lower()
            if not tone:
                continue
            a, b = float(ln["start"]), float(ln["end"])
            if ln.get("speaker") == act.cid:
                if a - 0.15 <= t <= b + 0.6 and tone in SPEAK:
                    return SPEAK[tone]
            elif a + 0.5 <= t <= b + 0.8 and tone in HEAR:
                return HEAR[tone]
        return None

    @staticmethod
    def carry_arm(p, pose, swing):
        """the left arm carrying something: a bag / pot / lantern pulls it straight down (it swings only a little
        when walking); a torch is held in front, pointing the way"""
        what = p.carried() if hasattr(p, "carried") else None
        if not what:
            return
        if what == "torch":
            pose["uarm_L"] = 0.18 + 0.03 * swing
            pose["larm_L"] = -1.25
        else:
            pose["uarm_L"] = 0.10 + 0.05 * swing
            pose["larm_L"] = -0.04
        pose["hand_L"] = None

    @staticmethod
    def draw_stick(dst, p, frames, root, alpha=1.0, dark=False, seated=False):
        """🦯 the walking stick of somebody who faces us: from a knob just above the hand straight down to the ground
        beside the foot (a hair outward at the foot), wood with an ink outline; the fingers are drawn closed over it"""
        if "larm_R" not in frames or not hasattr(p, "arm_len"):
            return
        aw = getattr(p, "aw", 25)
        grip = p.arm_len * 0.52 + aw * 0.5
        gx, gy = apply(frames["larm_R"], 0, grip)
        ex, ey = apply(frames["larm_R"], 0, grip + 100)
        unit = math.hypot(ex - gx, ey - gy) / 100.0
        cx, cy = apply(root, 0, 0)                       # the ground under the body
        if unit <= 0 or cy - gy < 20 * unit:
            return                                       # (the hand is at the ground - lying, fallen: no stick stood up)
        out = 1.0 if gx >= cx else -1.0
        L = getattr(p, "leg_len", 480)
        top = (gx, gy - 0.10 * L * unit)
        tip = (gx + out * 0.05 * L * unit, cy)
        if seated:
            # (sitting, the hand is low: the stick leans in the hand, its foot on the ground a little out to the side
            # and its top standing up past the hand)
            top = (gx - out * 0.10 * L * unit, gy - 0.55 * L * unit)
            tip = (gx + out * 0.07 * L * unit, gy + 0.38 * L * unit)
        w = max(2, int(round(0.034 * L * unit)))
        wood, lite, ink = ((92, 62, 34), (118, 84, 48), (26, 18, 12)) if dark else ((126, 84, 44), (160, 112, 62), (40, 26, 16))
        lay = Image.new("RGBA", dst.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(lay)
        d.line([top, tip], fill=ink + (255,), width=w + max(2, w // 3))
        d.line([top, tip], fill=wood + (255,), width=w)
        d.line([(top[0] + w * 0.2, top[1]), (tip[0] + w * 0.2, tip[1])], fill=lite + (255,), width=max(1, w // 3))
        r = w * 0.9
        d.ellipse((top[0] - r, top[1] - r, top[0] + r, top[1] + r), fill=wood + (255,), outline=ink + (255,), width=max(1, w // 4))
        # the fingers closed round the wood
        skin = tuple(getattr(p, "skin", (200, 140, 100)))[:3]
        fw, fh = max(3.0, aw * unit * 0.95), max(3.0, aw * unit * 0.8)
        for k in range(3):
            y = gy - fh * 0.9 + k * fh * 0.62
            d.rounded_rectangle((gx - fw, y, gx + fw, y + fh * 0.6), radius=fh * 0.28, fill=skin + (255,), outline=ink + (255,),
                                width=max(1, w // 5))
        if alpha < 1.0:
            lay.putalpha(lay.getchannel("A").point(lambda v: int(v * alpha)))
        dst.alpha_composite(lay)

    @staticmethod
    def draw_book(dst, p, frames, alpha=1.0, dark=False):
        """📖 the open book in a reader's two hands. The reader faces us, so we see the book from behind: its two
        cloth covers opened in a shallow V, the spine between them, the white edge of the pages along the top."""
        if "larm_L" not in frames or "larm_R" not in frames or not hasattr(p, "arm_len"):
            return
        grip = p.arm_len * 0.52 + getattr(p, "aw", 25) * 0.5
        (lx, ly), (rx, ry) = apply(frames["larm_L"], 0, grip), apply(frames["larm_R"], 0, grip)
        ex, ey = apply(frames["larm_R"], 0, grip + 100)
        unit = math.hypot(ex - rx, ey - ry) / 100.0
        if unit <= 0:
            return
        if lx > rx:
            (lx, ly), (rx, ry) = (rx, ry), (lx, ly)
        # 📖 the hands hold the book by its two sides, a little below the middle (2026-11-29: the book stood on top of
        # the hands, its bottom edge at the grips, so it seemed to float in front of the chest): the covers reach
        # just past the grips and the book's foot hangs a third below them; the thumbs lie over the covers
        half = max((rx - lx) * 0.5 + getattr(p, "aw", 25) * unit * 0.35, p.arm_len * unit * 0.26)
        h = half * 1.42          # (a book is taller than one of its pages is wide)
        cx, by = (lx + rx) / 2.0, (ly + ry) / 2.0 + h * 0.36
        lay = Image.new("RGBA", dst.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(lay)
        cover, cover2, page = ((96, 34, 30), (74, 26, 24), (196, 190, 170)) if dark else ((150, 46, 38), (118, 34, 30), (246, 240, 222))
        ink = (40, 24, 20, 255)
        w = max(1, int(unit * 2.6))
        # (the pages show as a pale band above the covers and at the outer edges)
        d.polygon([(cx - half * 1.02, by - h * 1.03), (cx, by - h * 0.94), (cx + half * 1.02, by - h * 1.03),
                   (cx + half * 1.02, by - h * 0.90), (cx, by - h * 0.80), (cx - half * 1.02, by - h * 0.90)], fill=page + (255,), outline=ink)
        for sg, col in ((-1, cover), (1, cover2)):
            d.polygon([(cx, by + h * 0.04), (cx + sg * half, by - h * 0.06), (cx + sg * half, by - h * 0.98), (cx, by - h * 0.88)],
                      fill=col + (255,), outline=ink)
        d.line([(cx, by + h * 0.04), (cx, by - h * 0.88)], fill=ink, width=w)
        for sg in (-1, 1):       # a gold line round each cover
            d.line([(cx + sg * half * 0.16, by - h * 0.10), (cx + sg * half * 0.84, by - h * 0.17), (cx + sg * half * 0.84, by - h * 0.84),
                    (cx + sg * half * 0.16, by - h * 0.76), (cx + sg * half * 0.16, by - h * 0.10)], fill=(214, 170, 80, 255), width=max(1, w // 2))
        # the two thumbs over the covers' edges, so the hands are seen holding it
        skin = tuple(getattr(p, "skin", (200, 140, 100)))[:3]
        tr = max(2.0, getattr(p, "aw", 25) * unit * 0.36)
        for gx, gy, sg in ((lx, ly, 1), (rx, ry, -1)):
            tx = gx + sg * tr * 0.9
            d.ellipse((tx - tr * 0.75, gy - tr * 1.35, tx + tr * 0.75, gy + tr * 0.45), fill=skin + (255,), outline=ink,
                      width=max(1, w // 2))
        if alpha < 1.0:
            lay.putalpha(lay.split()[3].point(lambda v: int(v * alpha)))
        dst.alpha_composite(lay)

    def draw_carry(self, dst, p, frames, act, st, t, swing=0.0, alpha=1.0):
        """hangs the carried thing from the left hand: it stays upright (gravity) and swings a little behind the
        arm; at night the torch throws a beam ahead onto the ground and the lantern glows (like the reference)"""
        what = p.carried() if hasattr(p, "carried") else None
        if not what or not frames or "larm_L" not in frames or what not in getattr(p, "carry", {}):
            return
        img, (px, py), ppu = p.carry[what]
        prem = getattr(p, "_carry_prem", None)
        if prem is None:
            prem = p._carry_prem = img.convert("RGBa")
        m = frames["larm_L"]
        grip = p.arm_len * 0.52 - 6 + getattr(p, "aw", 25) * 0.9
        gx, gy = apply(m, 0, grip)
        ex, ey = apply(m, 0, grip + 100)
        unit = math.hypot(ex - gx, ey - gy) / 100.0
        if unit <= 0:
            return
        sc = unit / ppu
        flip = 1 if act.facing > 0 else -1
        ang = 0.12 * flip if what == "torch" else swing
        M = mul(T(gx, gy), mul(R(ang), mul(S(sc * flip, sc), T(-px, -py))))
        blit(dst, prem, M, alpha)
        dark = st.time in ("night", "spooky", "evening", "dusk")
        if what == "torch" and dark:
            from PIL import Image as _Im, ImageDraw as _Dr
            u = p.H / 900.0
            lx, ly = apply(M, *[v for v in (px + 101 * u * ppu, py)])  # the lens (image pixels)
            Hs = p.H * unit
            L = Hs * 2.4
            ov = _Im.new("RGBA", dst.size, (0, 0, 0, 0))
            d = _Dr.Draw(ov)
            base_a = math.atan2(0.42, 1.0)                  # aimed ahead and down to the road
            for k, a in ((1.0, 34), (0.75, 30), (0.5, 26), (0.3, 24)):
                half = 0.16 * k + 0.04
                pts = [(lx, ly)]
                for s_ in (-1, 1):
                    aa = base_a + s_ * half
                    pts.append((lx + flip * L * math.cos(aa), ly + L * math.sin(aa)))
                d.polygon([pts[0], pts[1], pts[2]], fill=(255, 246, 205, a))
            gx2, gy2 = lx + flip * L * 0.92 * math.cos(base_a), ly + L * 0.92 * math.sin(base_a)
            d.ellipse((gx2 - Hs * 0.45, gy2 - Hs * 0.10, gx2 + Hs * 0.45, gy2 + Hs * 0.10), fill=(255, 246, 210, 60))
            dst.alpha_composite(ov)
        if what == "lantern":
            from PIL import Image as _Im, ImageDraw as _Dr
            u = p.H / 900.0
            fx, fy = apply(M, px, py + 118 * u * ppu)
            r0 = p.H * unit * (0.30 if dark else 0.10)
            ov = _Im.new("RGBA", dst.size, (0, 0, 0, 0))
            d = _Dr.Draw(ov)
            flick = 1.0 + 0.05 * math.sin(t * 17) + 0.03 * math.sin(t * 7.3)
            for k in range(6, 0, -1):
                r = r0 * flick * k / 6.0
                d.ellipse((fx - r, fy - r, fx + r, fy + r), fill=(255, 190, 90, int((36 if dark else 18) / k * 2)))
            dst.alpha_composite(ov)

    @staticmethod
    def talk_gesture(st, act, t):
        """
        (kind, 0..1) of the hand gesture `act` makes while speaking at time t, or (None, 0). A long line is taken
        in phrases of about 3 s; most phrases get one gesture, starting on its first stressed syllable (a nod time)
        and held for up to 1.9 s - like the reference's people, who gesture with a phrase and then let the arm
        hang again. Short lines (under 1.3 s) get none.
        """
        for ln in st.lines:
            if ln.get("speaker") != act.cid:
                continue
            a, b = float(ln["start"]), float(ln["end"])
            sign = ln.get("sign")
            if not (a <= t <= b + 0.5) or b - a < (0.5 if sign else 1.3):
                continue
            chunk = 3.2
            c = int(max(0.0, t - a) / chunk)
            c0 = a + c * chunk
            h = shash("%s|%.2f|%d" % (act.cid, a, c))
            if sign and c == 0:
                # ✋ the words of the line ask for a sign of the hand ("চুপ!" - a finger on the lips, "তিনটে" - three
                # fingers …: Services/HandSigns.cs): made on the first phrase, held a little longer than a gesture
                start = a + 0.12
                end = min(start + 2.4, b + 0.3)
                if t < start:
                    continue
                k = back_ease(min(1.0, (t - start) / 0.3)) * ease(max(0.0, min(1.0, (end - t) / 0.35)))
                return ("sign:" + str(sign), max(0.0, k)) if k > 0 else (None, 0.0)
            if h % 10 >= 7:                                 # some phrases are said with the arms down
                continue
            start = c0 + 0.3
            for n in getattr(act, "nods", ()):
                if c0 + 0.2 <= n <= c0 + 1.0:
                    start = n - 0.12
                    break
            end = min(start + 1.9, min(b, c0 + chunk) + 0.25)
            if end - start < 0.7 or t < start:
                continue
            kind = ("palm", "palm", "palm", "palm", "finger", "finger", "point", "point", "chest", "chest")[(h // 10) % 10]
            k = back_ease(min(1.0, (t - start) / 0.28)) * ease(max(0.0, min(1.0, (end - t) / 0.35)))
            return (kind, max(0.0, k)) if k > 0 else (None, 0.0)
        return None, 0.0

    @staticmethod
    def impact_star(dst, p, m, lt):
        """a small red-and-yellow burst at the fist (in the forearm's frame: the fist is at the end of the forearm)"""
        from PIL import ImageDraw
        lo = p.arm_len * 0.52
        aw = getattr(p, "aw", 25)
        cx, cy = apply(m, 0, lo + aw * 1.2)
        ex, ey = apply(m, 0, lo + aw * 1.2 + 100)
        unit = math.hypot(ex - cx, ey - cy) / 100.0       # screen pixels per body unit
        r = aw * 4.2 * unit
        if r < 3:
            return
        pulse = 1.0 + 0.15 * math.sin(lt * 40)
        d = ImageDraw.Draw(dst)
        for rr, col, n in ((r * 1.25 * pulse, (230, 30, 30, 235), 10), (r * 0.6 * pulse, (255, 214, 60, 240), 8)):
            pts = []
            for i in range(n * 2):
                a = math.pi * i / n + 0.3
                q = rr if i % 2 == 0 else rr * 0.45
                pts.append((cx + q * math.cos(a), cy + q * math.sin(a)))
            d.polygon(pts, fill=col)

    @staticmethod
    def shoved_by(st, act, t):
        """how hard `act` is being pushed (+, 0..1) or pulled (-, 0..-1) at time t by somebody who faces it within
        reach - the same shove / heave rhythm as the pusher's and the puller's own poses"""
        best = 0.0
        for o in st.actors.values():
            if o is act:
                continue
            a_o, lt_o, _ = o.action_at(t)
            if a_o not in ("push", "pull") or lt_o < 0.15:
                continue
            if (act.x - o.x) * o.facing <= 0 or abs(act.x - o.x) > 820:
                continue
            if a_o == "push":
                v = ease(lt_o / 0.4) * (0.5 + 0.5 * math.sin(2 * math.pi * lt_o / 0.9))
            else:
                v = -ease(lt_o / 0.4) * (0.5 + 0.5 * math.sin(2 * math.pi * lt_o / 1.0))
            if abs(v) > abs(best):
                best = v
        return best

    @staticmethod
    def hit_by(st, act, t):
        """0..1: how hard `act` is being hit at time t by a fighter in front of it (facing it, at arm's reach)"""
        best = 0.0
        for o in st.actors.values():
            if o is act:
                continue
            a_o, lt_o, _ = o.action_at(t)
            if a_o != "fight" or lt_o < 0.3:
                continue
            if (act.x - o.x) * o.facing <= 0 or abs(act.x - o.x) > 760:
                continue
            _, k, hit = punch_phase(lt_o, (shash(o.cid) % 100) / 100.0)
            best = max(best, k ** 2 if (hit or k > 0.85) else k ** 3 * 0.6)
        return best

    @staticmethod
    def baby_sits(action):
        return action not in TRAVEL and action not in ("jump", "celebrate", "dance", "fall", "fight", "push")

    # ------------------------------------------------------------------ 🤲 hands that touch what they use
    @staticmethod
    def to_body(act, X, Y, rdx, rdy):
        """a spot of the stage (X, Y - Y up is negative) in the body's own drawing units, for somebody standing at
        their place (act.x, act.depth) with the body moved by (rdx, rdy): what the arm solver needs to reach it"""
        dk = 1.0 - 0.13 * min(4.0, act.depth) if act.depth > 0 else 1.0
        sz = max(0.2, float(act.spec.get("size") or 1.0) * dk)
        flip = -1.0 if act.facing < 0 else 1.0
        return (X - act.x - rdx * dk) * flip / sz, (Y + 165.0 * act.depth - rdy * dk) / sz

    @staticmethod
    def hand_at(p, pose, side):
        """where the grip of a hand is (body units) for these arm angles - the arm solver's own measures"""
        sx, sy = p.shoulders[side]
        aw = getattr(p, "aw", 25)
        fu = pose.get("uarm_" + side + "_sy", 1.0)
        a = (p.arm_len * 0.48 - 4) * fu
        b = (p.arm_len * 0.52 - 6 + aw * 0.9) * fu * pose.get("larm_" + side + "_sy", 1.0)
        out = -1.0 if side == "R" else 1.0
        ua = pose.get("uarm_" + side, 0.06 * out)
        la = ua + pose.get("larm_" + side, -0.22 * out)
        ex, ey = sx - a * math.sin(ua), sy + a * math.cos(ua)
        return ex - b * math.sin(la), ey + b * math.cos(la)

    def use_pose(self, st, act, p, t, use, pose, face, talking, rdx, rdy, rrot):
        """🤲 the arms of somebody USING a thing (2026-11-29, "hands that really touch what they use"): the hand is
        solved onto the thing itself - the ladle over the pot of the stove they sit at, the grip of the saw in the
        planks, the plate of sweets, the edge of the house door - or onto the bowl / tumbler in their own hand, and
        from there to the mouth and back. The near arm (the one on the side they face) does the work. What is held
        (ladle, saw, bowl, tumbler) is drawn by draw_actor at the hand: pose["_tool"]. Returns (rdx, rdy, rrot)."""
        kind, lu, ln = use
        sm = act.station.get(kind)
        k = ease(lu / 0.45) * ease((ln - lu) / 0.4)
        (lx, ly), (rx, ry) = p.shoulders["L"], p.shoulders["R"]
        mid, sy0 = (lx + rx) / 2.0, (ly + ry) / 2.0
        aw, A_ = getattr(p, "aw", 25), p.arm_len
        chin = getattr(p, "chin_y", sy0 - 0.12 * A_)

        def reach(X, Y):
            """the near arm with its hand on a spot of the stage"""
            bx, by = self.to_body(act, X, Y, rdx, rdy)
            ua, la = self.arm_ik(p, "R", bx, by)
            return {"uarm_R": ua, "larm_R": la}

        def fold(side, bx, by):
            """an arm folded up in front of the body, the elbow at the side (arm_nat)"""
            q = {}
            if not self.arm_nat(p, q, side, bx, by, 1.0, near=0.3):
                raise ValueError
            return q

        def put(side, qa, qb=None, m=0.0):
            """lays the arm between two solved places (m: 0 = qa, 1 = qb), blended in by k"""
            out = -1.0 if side == "R" else 1.0
            for key, rest in (("uarm_" + side, 0.06 * out), ("larm_" + side, -0.22 * out), ("larm_" + side + "_sy", 1.0), ("palm_" + side + "_sy", 1.0)):
                if key not in qa and (qb is None or key not in qb):
                    continue
                dflt = 1.0 if key.endswith("_sy") else rest
                a = qa.get(key, dflt)
                v = a + ((qb.get(key, dflt) if qb is not None else a) - a) * m
                cur = pose.get(key, dflt)
                pose[key] = cur + (v - cur) * k

        def there_and_back(u, a0, a1, b0, b1):
            """0 at the thing, 1 at the mouth: up between a0 and a1 of the cycle, down between b0 and b1"""
            if u < a0 or u >= b1:
                return 0.0
            return ease((u - a0) / (a1 - a0)) if u < a1 else 1.0 if u < b0 else 1.0 - ease((u - b0) / (b1 - b0))

        if kind == "cook":
            # 🍲 stirring: the ladle goes round in the pot, the hand above it goes round with it
            if sm is None:
                return rdx, rdy, rrot
            top, rad = (240.0, 52.0) if sm["name"] == "stove" else (142.0, 20.0)
            s_, side = sm["s"], sm["side"]
            ph = 2 * math.pi * lu / 1.5
            tx, ty = sm["x"] + rad * s_ * math.cos(ph), sm["base"] - top * s_ + (10.0 + 6.0 * math.sin(ph)) * s_
            put("R", reach(tx + side * 108.0 * s_, ty - 128.0 * s_))
            if k > 0.4:
                pose["hand_R"] = "fist"
            pose["_tool"] = ("ladle", k, (tx, ty), sm["base"] - top * s_, s_)
            pose["head"] = pose.get("head", 0) + 0.07 * k
            pose["head_dy"] = pose.get("head_dy", 0.0) + 5 * k
            face["look"] = (2.6, 2.2)
        elif kind == "saw":
            # 🪚 sawing: the hand on the saw's grip, pushing it down through the cut and drawing it back - the saw
            # slides along its own blade, about one stroke and a quarter a second
            s_, side = sm["s"], sm["side"]
            ang = math.radians(38.0)
            go = (150.0 - 52.0 * math.sin(2 * math.pi * lu / 0.8) * k) * s_          # grip to the cut, along the blade
            cx, cy = sm["x"] + side * 40.0 * s_, sm["base"] - 118.0 * s_
            put("R", reach(cx + side * math.cos(ang) * go, cy - math.sin(ang) * go))
            if k > 0.4:
                pose["hand_R"] = "fist"
            pose["_tool"] = ("saw", k, (-side * math.cos(ang), math.sin(ang)), cy, s_)
            pose["head"] = pose.get("head", 0) + 0.08 * k
            pose["head_dy"] = pose.get("head_dy", 0.0) + 6 * k
            face["look"] = (2.4, 2.4)
        elif kind == "eat":
            # 🍚 eating: the fingers take a bite from the plate / the bowl and carry it to the mouth, which opens
            # as the hand arrives - then chews while the hand goes back for the next (a bite every 1.6 s)
            u = (lu % 1.6) / 1.6
            m = there_and_back(u, 0.12, 0.42, 0.58, 0.88)
            by0 = sy0 + 0.50 * A_
            if sm is not None:
                top = 44.0 if sm["name"] == "sweets" else 150.0
                qa = reach(sm["x"] + sm["side"] * 34.0 * sm["s"], sm["base"] - top * sm["s"])
            else:
                put("L", fold("L", mid - 2.3 * aw, by0))
                pose["hand_L"] = "half" if k > 0.4 else pose.get("hand_L")
                pose["_tool"] = ("bowl", k)
                qa = fold("R", mid + 1.3 * aw, by0 - 0.9 * aw)
            # (the grip of the hand stops under the chin: the fingertips reach the lips, the open mouth stays in sight)
            put("R", qa, fold("R", mid + 1.0 * aw, chin + 1.5 * aw), m)
            if k > 0.4:
                pose["hand_R"] = "half"
            pose["head_dy"] = pose.get("head_dy", 0.0) + 3 * m * k
            face["look"] = (0.4, 2.4 * (1.0 - m))
            if not talking:
                face["mouth"] = "D" if (m > 0.86 and u < 0.58) else "X" if 0.12 <= u < 0.58 else ("B" if int(lu * 6) % 2 == 0 else "X")
        elif kind == "drink":
            # 🥛 drinking: the tumbler comes up to the lips, is tipped and held there, and goes down again
            u = (lu % 2.6) / 2.6
            m = there_and_back(u, 0.08, 0.27, 0.62, 0.81)
            if sm is not None:
                qa = reach(sm["x"] + sm["side"] * 6.0 * sm["s"], sm["base"] - 176.0 * sm["s"])       # (dipped into the pot's mouth)
            else:
                qa = fold("R", mid + 2.6 * aw, sy0 + 0.48 * A_)
            put("R", qa, fold("R", mid + 1.5 * aw, chin + 1.5 * aw), m)
            if k > 0.4:
                pose["hand_R"] = "fist"
            pose["_tool"] = ("glass", k, m)
            pose["head_dy"] = pose.get("head_dy", 0.0) - 4 * m * k
            if m > 0.8:
                face["eyes"] = "half"
            if not talking:
                face["mouth"] = "X"
        elif kind == "knock":
            # 🚪 knocking: the fist at the edge of the door, at the height of the chest - three raps, a wait, again
            tt = lu % 1.7
            rap = abs(math.sin(math.pi * tt / 0.22)) if tt < 0.66 else 0.0
            if sm is not None:
                hs, side = sm["s"], sm["side"]
                # (the arm is solved onto the door once; a rap swings the forearm off it from the elbow and back)
                put("R", reach(sm["x"] + side * 60.0 * hs, sm["base"] - 132.0 * hs))
                pose["larm_R"] = pose.get("larm_R", 0.22) + 0.3 * rap * k
            else:
                put("R", {"uarm_R": -0.55, "larm_R": -1.25 - 0.3 * rap})
            if k > 0.4:
                pose["hand_R"] = "fist"
            pose["head"] = pose.get("head", 0) - 0.04 * k
            face["look"] = (3.0, 0.0)
        return rdx, rdy, rrot

    @staticmethod
    def draw_tool(dst, tool, hand, unit, to_screen, alpha=1.0, dark=False):
        """🤲 what a working hand holds, drawn at the hand (screen place `hand` of its grip): the ladle whose bowl is
        in the pot, or the saw whose blade is in the cut of the planks (`unit` = screen pixels per stage unit).
        These two are drawn BEFORE the person, so the fist closes over the handle."""
        lay = Image.new("RGBA", dst.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(lay)
        ink = (40, 26, 20, 255)
        hx, hy = hand
        if tool[0] == "ladle":
            (tx, ty), rim, s_ = tool[2], tool[3], tool[4]
            u = unit * s_
            px, py = to_screen(tx, ty)
            ln = max(1.0, math.hypot(px - hx, py - hy))
            ux, uy = (px - hx) / ln, (py - hy) / ln
            x0, y0 = hx - ux * 46 * u, hy - uy * 46 * u           # (the end of the handle stands out above the fist)
            wood = (110, 78, 50, 255) if dark else (150, 104, 62, 255)
            d.line([(x0, y0), (px, py)], fill=ink, width=max(3, int(round(15 * u))))
            d.line([(x0, y0), (px, py)], fill=wood, width=max(1, int(round(9 * u))))
            r = 24 * u
            d.ellipse((px - r, py - r * 0.7, px + r, py + r * 0.9), fill=(70, 66, 66, 255) if dark else (96, 92, 92, 255), outline=ink)
            cut = int(to_screen(tx, rim)[1] + 3 * u)             # (what is below the rim is inside the pot)
            if 0 <= cut < lay.height:
                lay.paste((0, 0, 0, 0), (0, cut, lay.width, lay.height))
        elif tool[0] == "saw":
            (dx, dy), cut_y, s_ = tool[2], tool[3], tool[4]
            u = unit * s_
            nx, ny = (dy, -dx) if -dx < 0 else (-dy, dx)          # (across the blade, upward)
            steel = (104, 110, 122, 255) if dark else (182, 188, 198, 255)
            wood = (96, 68, 46, 255) if dark else (132, 90, 54, 255)

            def at(al, ac):
                return hx + dx * al * u + nx * ac * u, hy + dy * al * u + ny * ac * u
            lay2 = Image.new("RGBA", dst.size, (0, 0, 0, 0))
            d2 = ImageDraw.Draw(lay2)
            d2.polygon([at(26, 34), at(300, 6), at(300, -16), at(26, -30)], fill=steel, outline=ink)
            n = 24
            for i in range(n):
                a0, a1 = 26 + 274.0 * i / n, 26 + 274.0 * (i + 1) / n
                c0, c1 = -30 + 14.0 * i / n, -30 + 14.0 * (i + 1) / n
                d2.polygon([at(a0, c0), at(a1, c1), at((a0 + a1) / 2, (c0 + c1) / 2 - 11)], fill=steel, outline=ink)
            d2.line([at(40, 22), at(290, 0)], fill=(226, 230, 236, 220) if not dark else (140, 146, 158, 220), width=max(1, int(3 * u)))
            cut = int(to_screen(0, cut_y)[1] + 2 * u)             # (below the top of the plank the blade is in the wood)
            if 0 <= cut < lay2.height:
                lay2.paste((0, 0, 0, 0), (0, cut, lay2.width, lay2.height))
            lay.alpha_composite(lay2)
            # the wooden grip round the hand
            d.polygon([at(30, 44), at(-34, 40), at(-52, 0), at(-34, -42), at(30, -40)], fill=wood, outline=ink)
        if alpha < 1.0:
            lay.putalpha(lay.split()[3].point(lambda v: int(v * alpha)))
        dst.alpha_composite(lay)

    @staticmethod
    def draw_held(dst, p, frames, tool, flip, alpha=1.0, dark=False):
        """🤲 what an eating / drinking hand holds, drawn at the hand AFTER the person: the bowl of rice in the left
        hand (the right hand's fingers dip behind its rim), the brass tumbler in the right fist - tipped at the lips"""
        side = "L" if tool[0] == "bowl" else "R"
        if ("larm_" + side) not in frames or not hasattr(p, "arm_len"):
            return
        aw = getattr(p, "aw", 25)
        m_ = frames["larm_" + side]
        grip = p.arm_len * 0.52 - 6 + aw * 0.9
        gx, gy = apply(m_, 0, grip)
        ex, ey = apply(m_, 100, grip)          # (across the forearm: its length may be drawn foreshortened)
        unit = math.hypot(ex - gx, ey - gy) / 100.0
        if unit <= 0:
            return
        lay = Image.new("RGBA", dst.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(lay)
        ink = (40, 26, 20, 255)
        w = max(1, int(unit * 2.4))
        brass = (150, 116, 52) if dark else (214, 170, 80)
        skin = tuple(getattr(p, "skin", (200, 140, 100)))[:3]
        if tool[0] == "bowl":
            # (the left hand is under its outer side: the bowl reaches from the hand in over the middle of the body)
            r = aw * 2.1 * unit
            cx, cy = gx + flip * r * 0.8, gy - r * 0.42
            d.pieslice((cx - r, cy - r * 0.95, cx + r, cy + r * 0.95), 0, 180, fill=brass + (255,), outline=ink, width=w)
            d.ellipse((cx - r * 0.66, cy - r * 0.62, cx + r * 0.66, cy + r * 0.2), fill=(236, 232, 214, 255) if not dark else (176, 172, 158, 255), outline=ink, width=w)
            d.ellipse((cx - r, cy - r * 0.26, cx + r, cy + r * 0.26), outline=ink, width=w)
            d.pieslice((cx - r, cy - r * 0.26, cx + r, cy + r * 0.26), 0, 180, fill=tuple(int(c * 0.86) for c in brass) + (255,), outline=ink, width=w)
            tr = aw * unit * 0.4                                   # the thumb over the rim
            tx = gx + flip * tr * 0.6
            d.ellipse((tx - tr * 0.8, gy - r * 0.42 - tr * 1.1, tx + tr * 0.8, gy - r * 0.42 + tr * 0.9), fill=skin + (255,), outline=ink, width=max(1, w // 2))
        else:
            # the tumbler stands up out of the fist; at the lips it is tipped toward the face
            tilt = 0.5 * tool[2] * tool[1]
            hw, up, dn = aw * 0.9 * unit, aw * 2.6 * unit, aw * 1.0 * unit
            c, s_ = math.cos(-flip * tilt), math.sin(-flip * tilt)

            def at(x, y):
                return gx + x * c - y * s_, gy + x * s_ + y * c
            d.polygon([at(-hw, -up), at(hw, -up), at(hw * 0.8, dn), at(-hw * 0.8, dn)], fill=brass + (255,), outline=ink)
            d.line([at(-hw, -up), at(hw, -up)], fill=ink, width=max(1, w))
            d.line([at(-hw * 0.5, -up * 0.8), at(-hw * 0.45, dn * 0.7)], fill=(250, 226, 150, 230) if not dark else (190, 160, 96, 230), width=max(1, w))
            # the fingers closed round it
            fh = aw * 0.34 * unit
            for i in range(3):
                yy = (-0.55 + i * 0.62) * aw * unit
                d.rounded_rectangle((min(at(-hw * 1.1, yy)[0], at(hw * 1.1, yy)[0]), at(0, yy)[1] - fh, max(at(-hw * 1.1, yy)[0], at(hw * 1.1, yy)[0]), at(0, yy)[1] + fh),
                                    radius=max(1, int(fh)), fill=skin + (255,), outline=ink, width=max(1, w // 2))
        if alpha < 1.0:
            lay.putalpha(lay.split()[3].point(lambda v: int(v * alpha)))
        dst.alpha_composite(lay)

    def hands_to(self, p, pose, k, down, gap, rest=(-0.06, 0.22, 0.06, -0.22), short=None):
        """both hands in front of the body: `down` = how far below the shoulders (part of the arm length), `gap` =
        space between the palms (in hand widths). Blends from the resting arms by k. False when this body has no
        arm measurements (photo people) – the caller then uses fixed angles."""
        if type(p).__name__ == "PhotoPerson" or not hasattr(p, "shoulders") or not hasattr(p, "arm_len"):
            return False
        (lx, ly), (rx, ry) = p.shoulders["L"], p.shoulders["R"]
        mid, hy = (lx + rx) / 2.0, (ly + ry) / 2.0 + down * p.arm_len
        half = 0.5 * gap * getattr(p, "aw", 25)
        # 💪 short = (upper arm, forearm) drawn that much shorter: hands held in FRONT of the chest come toward the
        # viewer, so the arms are seen foreshortened. Drawn at full length, the only way the hands could meet at the
        # chest was with both elbows far out and low - arms that hung like a tired man's (2026-11-23, the user).
        fu = fl = 1.0
        if short:
            fu, fl = 1.0 + (short[0] - 1.0) * k, 1.0 + (short[1] - 1.0) * k
        try:
            ur, lr = self.arm_ik(p, "R", mid + half, hy, fu, fl)
            ul, ll = self.arm_ik(p, "L", mid - half, hy, fu, fl)
        except (ValueError, ZeroDivisionError):
            return False
        if short:
            for sd in ("R", "L"):
                pose["uarm_" + sd + "_sy"] = fu
                pose["larm_" + sd + "_sy"] = fl / fu
                if ("palm_" + sd) in p.parts:
                    pose["palm_" + sd + "_sy"] = 1.0 / fl       # (the hand itself keeps its size)
        r_u, r_l, l_u, l_l = rest
        pose["uarm_R"], pose["larm_R"] = r_u + (ur - r_u) * k, r_l + (lr - r_l) * k
        pose["uarm_L"], pose["larm_L"] = l_u + (ul - l_u) * k, l_l + (ll - l_l) * k
        return True

    def arm_nat(self, p, pose, side, hx, hy, k=1.0, extra=0.0, near=0.55):
        """💪 a hand brought in front of the body (chin, chest, lips, a sign shown at the shoulder) the way a real
        arm does it (2026-11-29, the user: "fix the folding forearm"): the ELBOW stays at the side of the body, a
        little out from the ribs, and the FOREARM folds up from it to the hand - seen a little foreshortened when
        the hand is nearer than the forearm is long, because it comes toward us. The plain 2-bone IK at full length
        could only reach such a spot with the elbow in front of the chest, so the forearm seemed to grow out of the
        middle of the body with no upper arm. Blends by k; returns False when this body cannot do it (the caller
        keeps its own pose)."""
        if type(p).__name__ == "PhotoPerson" or not hasattr(p, "shoulders") or not hasattr(p, "arm_len"):
            return False
        sx, sy = p.shoulders[side]
        out = 1.0 if side == "R" else -1.0
        aw = getattr(p, "aw", 25)
        a = p.arm_len * 0.48 - 4
        b = p.arm_len * 0.52 - 6 + aw * 0.9
        found = None
        th = 0.10
        while th <= 1.25:
            ex, ey = sx + out * a * math.sin(th), sy + a * math.cos(th)
            d = math.hypot(hx - ex, hy - ey)
            if near * b <= d <= b:
                found = (th, ex, ey, d / b)
                break
            th += 0.05
        if found is None:
            try:
                ua, la = self.arm_ik(p, side, hx, hy)
            except (ValueError, ZeroDivisionError):
                return False
            kb = 1.0
        else:
            th, ex, ey, kb = found
            ua = -out * th
            la = math.atan2(-(hx - ex), hy - ey) - ua
            while la > math.pi:
                la -= 2 * math.pi
            while la < -math.pi:
                la += 2 * math.pi
        u0, l0 = pose.get("uarm_" + side, -0.06 * out), pose.get("larm_" + side, 0.22 * out)
        pose["uarm_" + side] = u0 + (ua - u0) * k
        pose["larm_" + side] = l0 + (la + extra - l0) * k
        if kb < 0.999:
            f = 1.0 + (kb - 1.0) * k
            pose["larm_" + side + "_sy"] = f
            if ("palm_" + side) in p.parts:
                pose["palm_" + side + "_sy"] = 1.0 / f       # (the hand itself keeps its size)
        return True

    @staticmethod
    def arm_ik(p, side, hx, hy, ka=1.0, kb=1.0):
        """front view 2-bone IK: (upper arm angle, forearm angle) that put the grip of the hand on (hx, hy);
        the elbow bends outward, away from the body"""
        sx, sy = p.shoulders[side]
        a = (p.arm_len * 0.48 - 4) * ka
        aw = getattr(p, "aw", 25)
        b = (p.arm_len * 0.52 - 6) * kb + aw * 0.9
        dx, dy = hx - sx, hy - sy
        d = max(abs(a - b) + 1.0, min(a + b - 1.0, math.hypot(dx, dy)))
        base = math.atan2(dy, dx)
        al = math.acos(max(-1.0, min(1.0, (a * a + d * d - b * b) / (2 * a * d))))
        best = None
        for s_ in (1, -1):
            ex, ey = sx + a * math.cos(base + s_ * al), sy + a * math.sin(base + s_ * al)
            # elbows hang down and a little out, like a person's (the most-outward elbow put short arms' elbows
            # straight out at shoulder height: a robot's pose for namaste / clapping / hands on the chest)
            score = 0.5 * (ex if side == "R" else -ex) + ey
            if best is None or score > best[0]:
                best = (score, ex, ey)
        _, ex, ey = best
        tx, ty = sx + d * math.cos(base), sy + d * math.sin(base)
        ua = math.atan2(-(ex - sx), ey - sy)
        la = math.atan2(-(tx - ex), ty - ey) - ua
        return ua, la


def free_memory_gb():
    """the PC's free memory in GB (Windows: GlobalMemoryStatusEx; elsewhere /proc/meminfo), or None when unknown"""
    try:
        if os.name == "nt":
            import ctypes

            class _Mem(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong),
                            ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong),
                            ("ullAvailPageFile", ctypes.c_ulonglong), ("ullTotalVirtual", ctypes.c_ulonglong),
                            ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            m = _Mem()
            m.dwLength = ctypes.sizeof(_Mem)
            if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
                return None
            return m.ullAvailPhys / float(1 << 30)
        with open("/proc/meminfo") as fh:
            for line in fh:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) / float(1 << 20)
    except Exception:
        pass
    return None


# ============================================================================ sound effect moments
def collect_sfx(plan):
    """
    The exact moments of the natural sound effects, worked out from the same motion the frames show (written to
    sfx.json next to the plan; the website turns them into the effects track): a footstep on every footfall of a
    walk / run (dirt outdoors, a floor indoors), the swish + landing of a jump, the swish + body thump of a fall,
    punch hits (or a swish when nobody is in reach), claps, sitting down, steps on the beat while dancing.
    """
    r = Renderer(plan)
    ev = []
    for st in r.stages:
        indoor = st.bg in scenery.INTERIORS
        # 😱 an eerie swell where the place itself is frightening (a spooky night, a haunted or abandoned place)
        if st.time == "spooky" or st.bg in ("haunted", "abandoned"):
            t = st.a0 + 0.4
            while t < st.b0 - 2.0:
                ev.append((t, "eerie"))
                t += 9.0
        for act in st.actors.values():
            if r.is_animal(act.cid):
                continue
            for (a, b, action) in act.segments:
                # 😴 somebody asleep breathes heavily / snores softly, in time with the breath the picture shows;
                # 😱 somebody frightened: a heartbeat for the first seconds of the fright
                if action == "sleep" and not Renderer.is_ghost(act):
                    t = a + 1.2
                    while t < b - 1.0:
                        ev.append((t, "snore"))
                        t += 4.2
                elif action == "scared":
                    t = a + 0.3
                    while t < min(b, a + 5.0) - 0.5:
                        ev.append((t, "heartbeat"))
                        t += 0.86
            seed = (shash(act.cid) % 100) / 100.0
            for (a, b, action) in act.segments:
                if action in FRONT_WALK or action in ("walk", "run", "chase", "enter", "exit"):
                    try:
                        p = r.person(act.cid)
                    except Exception:
                        continue
                    run = action in ("run", "chase")
                    stride = p.leg_len * (1.55 if run else 1.3)
                    prev = None
                    t = a
                    while t < b:
                        _, dist, speed = r.actor_motion(st, act, t)
                        n = math.floor(2 * dist / stride - 0.5)
                        if prev is not None and n > prev and speed > 40:
                            ev.append((t, ("run_" if run else "") + ("step_in" if indoor else "step")))
                        prev = n
                        t += 0.02
                elif action in ("jump", "celebrate"):
                    cyc = 1.15
                    n_j = max(1, min(3, int(min(b - a, 3.6) / cyc)))
                    for k in range(n_j):
                        ev.append((a + k * cyc + 0.27 * cyc, "swish"))
                        ev.append((a + k * cyc + 0.74 * cyc, "land"))
                elif action == "fall":
                    ev.append((a + 0.2, "swish"))
                    ev.append((a + 0.5, "body"))
                elif action == "sit":
                    ev.append((a + 0.55, "sit"))
                elif action == "fight":
                    ahead = [o for o in st.actors.values() if o is not act and (o.x - act.x) * act.facing > 0]
                    k = 0
                    while True:
                        lt = 0.53 - (seed * 0.37) % 1.0 + k
                        k += 1
                        if lt < 0.3:
                            continue
                        if a + lt >= b:
                            break
                        ev.append((a + lt, "hit" if ahead else "swish"))
                elif action == "work":
                    t = a + 0.5                        # (the blow of the hammer)
                    while t < b:
                        ev.append((t, "thud"))
                        t += 0.7
                elif action == "clap":
                    t = a + 0.3
                    while t < b:
                        ev.append((t, "clap"))
                        t += 0.4
                elif action == "dance":
                    beats = [x for x in (st.beats or []) if a <= x < b] or [a + 0.5 * i for i in range(int((b - a) / 0.5))]
                    for x in beats:
                        ev.append((x, "step_in" if indoor else "step"))
    ev.sort()
    return [{"t": round(t, 3), "kind": k} for t, k in ev]


# ============================================================================ main
def frames_to_render(plan):
    if plan.render_frames:
        return [int(f) for f in plan.render_frames]
    return list(range(1, plan.total + 1))


def water_setup(plan, make):
    """🌊 moving water for the rivers and the sea of this video: the folder of the wave loop, or "" (still water).
    `make`: let Blender make the loop if it is not there yet (a whole video only - a preview never waits for it)."""
    if not plan.P.get("water", True):
        return ""
    places = json.dumps(plan.P.get("scenes") or [])
    if '"river"' not in places and '"sea"' not in places:
        return ""
    folder = water._folder(plan.frames_dir)
    if not water.ready(folder):
        folder = water.ensure(plan.frames_dir, os.environ.get("AVS_BLENDER"), log) if make else None
    return folder or ""


def worker(args):
    plan_path, frames, wid = args
    plan = Plan(plan_path)
    scenery.WATER = water.use(os.environ.get("AVS_WATER") or "")
    scenery.WIND = bool(plan.P.get("water", True))        # 🍃 living places (the same switch as the moving water)
    r = Renderer(plan)
    os.makedirs(plan.frames_dir, exist_ok=True)
    # "layers": also the background and the characters (see-through PNG) of every frame, for DaVinci Resolve
    layers = bool(plan.P.get("layers")) and plan.mode != "preview"
    # 🧍 "cutout": the picture of a character for the gallery - the characters alone on a see-through sheet (no place
    # behind them), trimmed to what is drawn
    cutout = bool(plan.P.get("cutout"))
    for f in frames:
        t = (f - 1) / plan.fps
        if cutout:
            img = r.frame(t, True)[2]
            box = img.getchannel("A").point(lambda v: 255 if v > 8 else 0).getbbox()
            if box:
                pad = 12
                img = img.crop((max(0, box[0] - pad), max(0, box[1] - pad), min(img.width, box[2] + pad), min(img.height, box[3] + pad)))
        elif layers:
            img, bgl, top = r.frame(t, True)
            # (the layers first: a frame counts as done only when its finished picture is there)
            bgl.save(os.path.join(plan.frames_dir, "bg_%05d.jpg" % f), quality=93)
            top.save(os.path.join(plan.frames_dir, "ch_%05d.png" % f), compress_level=1)
            if plan.P.get("depth") and getattr(r, "last_depth", None):
                with open(os.path.join(plan.frames_dir, "dp_%05d.json" % f), "w", encoding="utf-8") as fh:
                    json.dump(dict(r.last_depth, t=round(t, 4)), fh)
        else:
            img = r.frame(t)
        out = os.path.join(plan.frames_dir, "frame_%05d.png" % f)
        img.save(out, compress_level=1)   # fastest PNG (the frames are temporary)
        print("Saved: '%s'" % out, flush=True)
    return len(frames)


def main():
    if len(sys.argv) < 2:
        raise SystemExit("usage: python render2d.py plan.json [workers]")
    plan_path = sys.argv[1]
    plan = Plan(plan_path)
    frames = frames_to_render(plan)
    if plan.mode != "preview" and not plan.render_frames:
        # the natural sound effects at the exact moments the frames show (only for a whole video)
        try:
            ev = collect_sfx(plan)
            with open(os.path.join(os.path.dirname(os.path.abspath(plan_path)), "sfx.json"), "w", encoding="utf-8") as fh:
                json.dump(ev, fh)
            log("%d sound effect moment(s)" % len(ev))
        except Exception as e:  # never stop the video for the effects
            log("sound effect moments skipped (%s)" % e)
    os.environ["AVS_WATER"] = water_setup(plan, plan.mode != "preview" and not plan.render_frames)
    if os.environ["AVS_WATER"]:
        log("Moving water: the rivers and the sea of this video move (wave movement from Blender, drawn in the "
            "painter's own colours)")
    log("2D story cartoon: %d frames at %dx%d, %d scenes" % (len(frames), plan.W, plan.H, len(plan.scenes)))
    # 🧾 exactly what draws this video (2026-11-29: a site once drew two videos with a stale copy of this file)
    try:
        import PIL
        me = os.path.abspath(__file__)
        log("Renderer: %s (changed %s) | Python %s (%s) | Pillow %s | look %s, %d fps, drawings on %s | numpy %s"
            % (me, time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(os.path.getmtime(me))), sys.version.split()[0], sys.executable,
               PIL.__version__, getattr(plan, "look", "?"), plan.fps, "twos" if getattr(plan, "anim_step", 1) == 2 else "ones",
               "yes" if __import__("importlib").util.find_spec("numpy") else "no"))
    except Exception:
        pass
    if plan.mode != "preview" and not plan.render_frames:
        # 🔎 every character's movements are measured before a frame is drawn (motion_check.py)
        try:
            import motion_check
            motion_check.report(plan, log)
        except Exception as e:  # the review never stops the video
            log("Movement review skipped (%s)" % e)
    workers = int(sys.argv[2]) if len(sys.argv) > 2 else max(1, min(16, (os.cpu_count() or 2) - 1))
    if len(frames) < 48:
        workers = 1
    if workers <= 1:
        worker((plan_path, frames, 0))
    else:
        # the workers are new Python processes: give them all the same string hashing so that anything that
        # depends on it (set order, seeds) is identical in every worker and frames rendered by different
        # workers match exactly
        os.environ["PYTHONHASHSEED"] = "0"
        # 🧠 not more workers than the free memory carries (about 0.9 GB each with a long story's characters and
        # places loaded; 1.5 GB is left for the rest of the PC). 2026-11-29: 11 workers on a 14 GB PC ran out of memory
        # after 2281 of 3066 frames and the whole video stopped.
        free = free_memory_gb()
        if free is not None:
            fit = max(1, int((free - 1.5) / 0.9))
            if fit < workers:
                log("Memory: %.1f GB free - drawing with %d worker(s) instead of %d" % (free, fit, workers))
                workers = fit
        todo = frames
        while True:
            try:
                if workers <= 1:
                    worker((plan_path, todo, 0))
                else:
                    chunks = [todo[i::workers] for i in range(workers)]
                    with mp.Pool(workers) as pool:
                        pool.map(worker, [(plan_path, c, i) for i, c in enumerate(chunks)])
                break
            except MemoryError:
                # (the frames already drawn are kept; the missing ones are drawn again with half the workers)
                if workers <= 1:
                    raise
                done = set(os.listdir(plan.frames_dir)) if os.path.isdir(plan.frames_dir) else set()
                todo = [f for f in todo if ("frame_%05d.png" % f) not in done]
                workers = max(1, workers // 2)
                log("Memory ran short - %d frame(s) left, drawing them with %d worker(s)" % (len(todo), workers))
                if not todo:
                    break
    log("Render finished")


if __name__ == "__main__":
    mp.freeze_support()
    main()

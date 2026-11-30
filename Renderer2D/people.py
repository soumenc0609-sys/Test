"""
People for the 2D story-cartoon style, built from the website's character settings
(base, skin, top, bottom, accent, hairColor, outfit, hair, extras, size).

Body units: feet at (0, 0), up is negative y. An adult woman is about 1000 units tall.
A character is a set of cut-out parts (sprites) that the animator rotates around joints:

    hair_back -> legs -> torso -> head (+ swappable eyes / brows / mouth) -> arms (upper, lower)
"""
import math
import random

from PIL import Image

from draw import INK, Canvas, bezier, catmull, ellipse_pts, hex_rgb, light, mix, rgba, shade
import face as F

GOLD = (232, 172, 42)
WHITE_CLOTH = (246, 243, 232)

# base -> body measurements
BODY = {
    #            height head  shoulder waist hip   bust  female old  child
    "woman":    (1000, 1.00, 90,  58,  84, 1.0, True,  False, False),
    "man":      (1060, 1.00, 110, 80,  82, 0.0, False, False, False),
    "girl":     (640,  1.00, 58,  50,  54, 0.0, True,  False, True),
    "boy":      (660,  1.00, 62,  54,  56, 0.0, False, False, True),
    "oldman":   (990,  1.00, 96,  72,  74, 0.0, False, True,  False),
    "oldwoman": (940,  0.98, 86,  70,  84, 0.6, True,  True,  False),
    # 🫃 FAT (2026-11-21, the user: "when saying mota raja it should display a fatty king but it's not"): a round belly
    # that is wider than the shoulders, the arms resting on its sides, a full round face. (They were broad shoulders
    # over a straight body with the belly kept inside the line of the shoulders - a big strong man, not a fat one.)
    "fatman":   (1000, 1.00, 122, 142, 126, 0.0, False, False, False),
    "fatwoman": (960,  0.95, 100, 122, 128, 1.2, True,  False, False),
    "tallman":  (1150, 0.98, 100, 64,  70, 0.0, False, False, False),
    "monkey":   (600,  1.00, 60,  56,  54, 0.0, False, False, True),
    # little ones: big heads, short legs (a baby is about a third of an adult, a toddler about half)
    "baby":     (350,  0.70, 52,  56,  54, 0.0, False, False, True),
    "toddler":  (500,  0.84, 56,  52,  52, 0.0, False, False, True),
    # teenagers: nearly adult height and proportions, slim
    "teenboy":  (960,  0.97, 96,  64,  68, 0.0, False, False, False),
    "teengirl": (900,  0.96, 80,  52,  74, 0.4, True,  False, False),
}
LITTLE = {"baby", "toddler"}            # bare feet, chubby, slow
TEENS = {"teenboy", "teengirl"}
HUMAN_BASES = set(BODY) - {"monkey"}
# hip height as a part of the body height (babies and toddlers have short legs)
HIP_K = {"baby": 0.36, "toddler": 0.40, "monkey": 0.33}       # (a monkey: short legs, a long body)

DEFAULT_OUTFIT = {"woman": "saree", "girl": "frock", "oldwoman": "saree", "fatwoman": "saree",
                  "boy": "shorts", "monkey": "none", "baby": "jhabla", "toddler": "shorts", "teenboy": "shirt",
                  "teengirl": "salwar"}
DEFAULT_HAIR = {"woman": "bun", "girl": "pigtails", "oldwoman": "bun", "fatwoman": "bun", "man": "short", "boy": "short",
                "oldman": "bald", "fatman": "short", "tallman": "short", "monkey": "none", "baby": "tuft", "toddler": "short",
                "teenboy": "short", "teengirl": "braid"}

SKIN_DEFAULT = (217, 160, 102)

# the drawing look of the whole video (render2d sets it from the plan's style):
#   "story"    - realistic grown-up proportions (the Bengali story channels)
#   "folktale" - the same people, bright folk-tale colours (the scenery does most of it)
#   "comic"    - classic comic caricature: a big head (drawn bigger, growing up from the neck), a big round nose,
#                big round eyes, chubby cheeks, thick ink lines (set in draw.INK_K)
LOOK = "story"
PRAY_BEND = 0.8      # how far the namaste hands are bent back at the wrist (radians, mirrored for the other hand)
COMIC_HEAD = 2.05       # (reference4: the head is about a third of the whole figure)


class Part:
    def __init__(self, name, img, pivot_px, ppu, parent, offset, z):
        self.name = name
        self.img = img
        self.pivot = pivot_px        # pixel in img that sits on the joint
        self.ppu = ppu               # pixels per body unit of img
        self.parent = parent         # parent part name or None (= root)
        self.offset = offset         # joint position in the parent's units
        self.z = z


def _c(spec, key, fallback):
    v = spec.get(key) or ""
    return hex_rgb(v, fallback) if v else fallback


# clear comic cloth colours (reference4: yellow, orange, blue, green, red, violet - one strong colour per person)
COMIC_CLOTH = [(246, 202, 62), (82, 140, 214), (232, 124, 62), (104, 172, 96), (204, 84, 80), (156, 112, 196), (70, 168, 170),
               (238, 160, 176)]


def _vivid(c, pick=0):
    """the comic look paints clothes in clear strong colours: a strong colour keeps its hue at full strength; a dull,
    brownish or greyish one becomes one of the comic cloth colours (`pick` - from the character's name, so everybody
    gets their own); white, near-white and near-black cloth stay as they are"""
    import colorsys
    h, s, v = colorsys.rgb_to_hsv(c[0] / 255.0, c[1] / 255.0, c[2] / 255.0)
    if s < 0.10 or v < 0.2:
        return c
    if s < 0.5:
        return COMIC_CLOTH[pick % len(COMIC_CLOTH)]
    r, g, b = colorsys.hsv_to_rgb(h, max(s, 0.66), max(v, 0.84))      # (reference4: clear but not neon)
    return (int(r * 255), int(g * 255), int(b * 255))


def _muted(c, k):
    """the colour moved k of the way towards its own grey (same lightness, less colour)"""
    grey = int(0.3 * c[0] + 0.59 * c[1] + 0.11 * c[2])
    return tuple(int(round(v + (grey - v) * k)) for v in c[:3])


def _limb(pts, w0, w1):
    """the outline of a limb: a smooth curve through pts, w0 thick (half-width) at its start, w1 at its end"""
    mid = catmull(pts, False, 8)
    n = len(mid)
    a, b = [], []
    for i, (x, y) in enumerate(mid):
        x0, y0 = mid[max(0, i - 1)]
        x1, y1 = mid[min(n - 1, i + 1)]
        dx, dy = x1 - x0, y1 - y0
        ln = math.hypot(dx, dy) or 1.0
        w = w0 + (w1 - w0) * i / (n - 1)
        a.append((x - dy / ln * w, y + dx / ln * w))
        b.append((x + dy / ln * w, y - dx / ln * w))
    return a + b[::-1]


class Person:
    """Builds every sprite of one character. ppu = pixels per body unit (decided by the video size)."""

    def __init__(self, spec, ppu, build=True):
        self.spec = spec
        b = spec.get("base") or "boy"
        self.base = b if b in BODY else "boy"
        H, hs, sw, ww, hw, bust, female, old, child = BODY[self.base]
        if LOOK == "comic" and not child and self.base not in LITTLE:
            # caricature body: round - a wide waist and hips under the shoulders (the belly is pushed out in _torso).
            # The fat bodies are round already: they get only a little more (else they became balloons)
            fat = self.base in ("fatman", "fatwoman")
            # (reference4: the body is as wide as the big head or wider - round from the shoulders down)
            ww *= 1.22 if fat else (1.50 if female else 1.78)
            hw *= 1.28 if fat else 1.34
            sw *= 1.24 if fat else 1.30
        story_adult = LOOK == "story" and not child and self.base not in LITTLE and self.base not in TEENS \
            and self.base != "monkey"
        if story_adult and self.base == "tallman":
            # the reference's lean men are tall but not stick-like (7.7 heads tall with a 64-wide waist read as a
            # stick figure): a little shorter and fuller
            H, ww, hw = H * 0.95, ww * 1.12, hw * 1.1
        size = float(spec.get("size") or 1.0)
        self.size = size
        self.H, self.hs, self.sw, self.ww, self.hw, self.bust = H, hs, sw, ww, hw, bust
        self.female, self.old, self.child = female, old, child
        self.little = self.base in LITTLE
        self.teen = self.base in TEENS
        # caricature: the head is drawn this much bigger (the body keeps its size)
        self.head_k = COMIC_HEAD if (LOOK == "comic" and not self.little) else 1.0
        if story_adult:
            # the story channels draw grown-ups about 6.5 heads tall with readable faces (ours were 7–7.7 heads, the
            # faces too small to read in a two-shot)
            self.head_k = 1.12
        self.story_adult = story_adult
        self.ppu = ppu
        extras = set(spec.get("extras") or [])
        self.extras = extras
        self.ghost = "float" in extras
        self.outfit = spec.get("outfit") or DEFAULT_OUTFIT.get(self.base, "kurta")
        if self.outfit == "none" and self.base not in ("monkey",):
            self.outfit = "loincloth"
        # Costumes of village / small-town India around 1960 that are a way of wearing a garment the drawing code
        # already has (so legs, sleeves, sitting and walking all work): self.wear says which way.
        #   rags       - a beggar's clothes: a man's vest + lungi / a woman's saree, faded, patched and frayed
        #   ghagra     - ghagra-choli (a girl's / young woman's long flared skirt, short blouse, odhni)
        #   plainsaree - a plain cotton saree with a thin border: everyday / widow's wear, no gold
        self.wear = ""
        if self.outfit in ("rags", "ghagra", "plainsaree"):
            self.wear = self.outfit
            self.outfit = ("saree" if female else "lungi") if self.wear == "rags" else "saree"
        self.hair = spec.get("hair") or DEFAULT_HAIR.get(self.base, "short")
        self.skin = _c(spec, "skin", SKIN_DEFAULT)
        if self.base == "monkey":
            self.skin = _c(spec, "skin", (138, 90, 51))
        self.top = _c(spec, "top", (58, 142, 230) if not female else (210, 40, 50))
        self.bottom = _c(spec, "bottom", WHITE_CLOTH if not female else self.top)
        self.accent = _c(spec, "accent", (240, 190, 60))
        if LOOK == "story":
            # the night story look (reference.mp4) paints clothes in muted, lived-in colours - teal, slate, grey,
            # maroon - never shop-new purple / green: pull every cloth colour a third of the way to its own grey
            # (measured colour strength 49.7 % → the reference's 39.5 %)
            self.top, self.bottom = _muted(self.top, 0.32), _muted(self.bottom, 0.32)
            self.accent = _muted(self.accent, 0.2)
        elif LOOK == "comic":
            pick = sum(ord(ch) for ch in (spec.get("name") or self.base))
            self.top, self.bottom, self.accent = _vivid(self.top, pick), _vivid(self.bottom, pick + 3), _vivid(self.accent, pick + 5)
        if self.wear == "rags":
            # washed-out, dirty cloth whatever colour it once had
            dull = lambda col, base: mix(_muted(col, 0.75), base, 0.55)
            self.top, self.bottom = dull(self.top, (150, 138, 120)), dull(self.bottom, (128, 112, 94))
            self.accent = dull(self.accent, (110, 96, 84))
        elif self.wear == "plainsaree":
            self.accent = mix(self.accent, self.bottom, 0.35)
        self.haircol = _c(spec, "hairColor", (20, 15, 13))
        if self.old and not spec.get("hairColor"):
            self.haircol = (232, 230, 224)
        if LOOK == "comic" and self.base != "monkey" and not self.ghost:
            self.skin = mix(self.skin, (250, 214, 178), 0.55)
        if self.ghost:
            self.skin = mix(self.skin, (215, 225, 222), 0.55)

        # key heights (body units, up = negative)
        self.head_c = (4, -H + 86 * hs)                       # head centre
        self.chin_y = self.head_c[1] + 64 * hs
        self.neck = (2, self.chin_y - 6 * hs)                 # head pivot
        self.sh_y = self.chin_y + 32 * hs * (0.55 if child else 1.0)   # shoulder line
        # (story-look grown-ups: legs a little shorter, the body a little longer - like the reference's men)
        self.hip_y = -H * HIP_K.get(self.base, (0.47 if story_adult else 0.50) if not child else 0.44)
        self.waist_y = self.sh_y + (self.hip_y - self.sh_y) * 0.62
        self.arm_len = (self.hip_y - self.sh_y) * 0.96 + 16
        if self.base == "monkey":
            self.arm_len *= 1.35          # 🐒 a monkey's long arms reach below its knees
        self.shoulders = {"L": (-sw + 26, self.sh_y + 20), "R": (sw - 22, self.sh_y + 20)}
        self.hips = {"L": (-hw * 0.48, self.hip_y), "R": (hw * 0.5, self.hip_y)}
        self.leg_len = -self.hip_y
        self.stubby = LOOK == "comic" and not child and not self.little
        if self.stubby:
            # caricature: short stubby legs. Everything above the hips moves down by what the legs lose, so the
            # torso, the arms and the head keep their size - the character just stands lower (changing only the hip
            # height would have stretched the torso and the arms instead)
            d = 0.40 * self.leg_len
            self.head_c = (self.head_c[0], self.head_c[1] + d)
            self.chin_y += d
            self.neck = (self.neck[0], self.neck[1] + d)
            self.sh_y += d
            self.hip_y += d
            self.waist_y += d
            self.shoulders = {s: (x, y + d) for s, (x, y) in self.shoulders.items()}
            self.hips = {s: (x, y + d) for s, (x, y) in self.hips.items()}
            self.leg_len = -self.hip_y
            self.H = H - d
        self.aw = 25 if not child else 20                      # arm width (also used to find the grip of the hand)
        if self.base in ("fatman", "fatwoman"):
            self.aw *= 1.3
        if self.stubby:
            self.aw *= 1.32      # caricature: soft thick arms on the round body (thin arms looked like sticks)
        if self.base == "baby":
            self.aw = 16.5
        elif story_adult:
            self.aw *= 1.16      # grown-up arms with some flesh on them (thin arms read as a stick puppet)
            # (a little shorter too: hanging down they reached the middle of the thigh)
            self.arm_len *= 0.95
        # steering wheel held in front with both hands: (centre x, centre y, radius) in body units
        self.wheel = None
        if "steering" in extras:
            self.wheel = (0.0, self.hip_y - 0.04 * H, 0.13 * H)
        self.parts = {}
        self.face = self._face_params()
        self._head_cache = {}
        if build:
            self.build()

    # ------------------------------------------------------------------ face params
    def _face_params(self):
        f = dict(skin=self.skin, hair=self.haircol, w=1.0, jaw=1.0, chin=0, gold=GOLD)
        if not self.female:
            f.update(male=True, w=1.04, jaw=1.06, chin=2, brow=4.4, show_ear=True)
        else:
            f.update(show_ear=self.hair in ("bun", "braid", "pigtails", "short", "bald", "tiki", "spiky", "curly"))
        if self.child:
            f.update(w=1.06, jaw=0.94, chin=-6, nose=0.82, mouth_w=0.85, brow=3.0, blush=True)
        if self.base == "baby":
            f.update(w=1.14, jaw=0.84, chin=-12, nose=0.6, mouth_w=0.7, brow=2.2, blush=True, kajal_dot=True)
        elif self.base == "toddler":
            f.update(w=1.10, jaw=0.88, chin=-9, nose=0.7, mouth_w=0.78, brow=2.6, blush=True)
        elif self.teen:
            f.update(chin=f.get("chin", 0) - 2)
        if self.old:
            f.update(old=True, small_eyes=True)
        if self.base in ("fatman", "fatwoman"):
            # (a full round face: wide cheeks and a broad soft jaw - at 1.15 the face stayed thin on the round body)
            f.update(w=1.06, jaw=1.08, chin=6, jowls=1.1)
        if self.base == "tallman":
            f.update(w=0.94, chin=6, nose=1.1)
        if getattr(self, "story_adult", False) and not self.female:
            # story look: heavy brows and the lines of a grown man's face (like the reference's villagers)
            # (+ a longer, clearer nose and smaller, darker eyes - the reference's men have small dark irises under a
            # heavy upper lid, not big light-brown doll eyes)
            f.update(brow=5.6, story_lines=True, nose=1.18, iris_k=0.8, iris=(52, 32, 22))
        if LOOK == "comic":
            # caricature face: big round eyes with small pupils, a big bulb nose, chubby cheeks + jaw, a wide mouth,
            # heavy brows
            f.update(eye_k=1.6, bulb_nose=True, flat=True, ear_k=1.6, w=f.get("w", 1.0) * 1.06, jaw=f.get("jaw", 1.0) * 1.08,
                     mouth_w=f.get("mouth_w", 1.0) * 1.8, mouth_h=1.3, brow=f.get("brow", 3.6) * 1.35)
        if "horns" in self.extras:
            # 👹 a demon's stare: yellow eyes under heavy brows
            f.update(iris=(226, 182, 36), brow=8.0)
        ex = self.extras
        f["glasses"] = "glasses" in ex
        f["bindi"] = "bindi" in ex or (self.female and self.outfit == "saree" and not self.old and "tilak" not in ex)
        f["sindoor"] = (self.female and self.outfit == "saree" and not self.old and not self.ghost and not self.child
                        and not self.teen and not self.wear)        # (a widow's plain saree, rags, a girl's ghagra: none)
        f["tilak"] = "tilak" in ex
        f["earrings"] = "earrings" in ex or (self.female and not self.child)
        if self.ghost:
            f["lip"] = (90, 40, 50)
            f["iris"] = (140, 20, 20)
        if self.base == "monkey":
            f.update(male=True, show_ear=True)
        return f

    # ------------------------------------------------------------------ helpers
    def canvas(self, bbox, ss=3):
        return Canvas(bbox, self.ppu, ss)

    def add(self, name, c, pivot_units, parent, offset, z):
        img = c.result()
        px = c.origin_px(*pivot_units)
        self.parts[name] = Part(name, img, px, self.ppu, parent, offset, z)

    # ------------------------------------------------------------------ build all parts
    def build(self):
        self._lap()
        self._legs()
        self._torso()
        self._hair_back()
        self._arms()
        self._wheel()
        self._carry_sprites()

    # ------------------------------------------------------------------ things carried in the left hand
    CARRY = ("handbag", "handi", "torch", "lantern")

    def carried(self):
        """the thing carried in the left hand (like the reference's people: a cloth bag, a clay pot, a torch …)"""
        for k in self.CARRY:
            if k in self.extras:
                return k
        return None

    def _carry_sprites(self):
        """the carried thing as its own picture, hung from the grip at (0, 0): the renderer hangs it from the hand
        with gravity (it stays upright and swings a little behind the arm), so it is not drawn on the forearm"""
        self.carry = {}
        what = self.carried()
        if not what or self.base == "monkey":
            return
        H = self.H
        u = H / 900.0
        if what == "handbag":
            # a cloth / plastic carry bag: two loop handles from the hand, a soft bag below (red, like the reference)
            col = hex_rgb(self.spec.get("bagColor") or "", (205, 40, 50))
            c = self.canvas((-90 * u, -20 * u, 90 * u, 200 * u))
            for sx in (-1, 1):
                c.line(catmull([(0, 0), (sx * 22 * u, 18 * u), (sx * 30 * u, 52 * u)], False, 6), rgba(shade(col, 0.8)), 5 * u)
            body = catmull([(-52 * u, 50 * u), (52 * u, 50 * u), (60 * u, 120 * u), (55 * u, 185 * u), (0, 192 * u), (-55 * u, 185 * u),
                            (-60 * u, 120 * u)], True, 8)
            c.poly(body, col, INK, 2.0)
            c.clipped(body, lambda l: l.poly([(-200 * u, 0), (-14 * u, 0), (-8 * u, 260 * u), (-200 * u, 260 * u)], shade(col, 0.8), None, 0))
            c.line(catmull([(-20 * u, 70 * u), (-24 * u, 120 * u), (-16 * u, 170 * u)], False, 5), rgba(shade(col, 0.6)), 1.4)
            c.poly(catmull([(-22 * u, 95 * u), (22 * u, 95 * u), (22 * u, 130 * u), (-22 * u, 130 * u)], True, 3),
                   light(col, 0.45), None, 0)
        elif what == "handi":
            # a round clay pot held by its rim (the reference's man carried one like this)
            clay = (176, 96, 58)
            c = self.canvas((-110 * u, -20 * u, 110 * u, 210 * u))
            c.ellipse(0, 8 * u, 40 * u, 10 * u, shade(clay, 0.8), INK, 1.8)
            pot = catmull([(-38 * u, 12 * u), (38 * u, 12 * u), (46 * u, 30 * u), (88 * u, 90 * u), (80 * u, 150 * u), (0, 190 * u),
                           (-80 * u, 150 * u), (-88 * u, 90 * u), (-46 * u, 30 * u)], True, 10)
            c.poly(pot, clay, INK, 2.0)
            c.clipped(pot, lambda l: l.poly([(-300 * u, 0), (-20 * u, 0), (-10 * u, 300 * u), (-300 * u, 300 * u)], shade(clay, 0.78), None, 0))
            c.line(catmull([(-70 * u, 70 * u), (0, 82 * u), (70 * u, 70 * u)], False, 8), rgba((235, 225, 210)), 3 * u)
            c.ellipse(28 * u, 60 * u, 10 * u, 22 * u, light(clay, 0.4), None, 0)
        elif what == "torch":
            # a metal torch (flashlight) held like the reference's - the beam is drawn by the renderer at night
            c = self.canvas((-40 * u, -60 * u, 140 * u, 60 * u))
            c.poly([(-10 * u, -12 * u), (70 * u, -12 * u), (70 * u, 12 * u), (-10 * u, 12 * u)], (70, 74, 82), INK, 1.6)
            c.poly([(70 * u, -18 * u), (100 * u, -24 * u), (100 * u, 24 * u), (70 * u, 18 * u)], (150, 155, 165), INK, 1.6)
            c.ellipse(101 * u, 0, 4 * u, 22 * u, (255, 246, 200), INK, 1.2)
            c.line([(10 * u, -12 * u), (40 * u, -12 * u)], rgba((140, 145, 155)), 2 * u)
        else:  # lantern
            # a hurricane lantern hanging from its wire handle, the flame glows (more at night, by the renderer)
            c = self.canvas((-70 * u, -10 * u, 70 * u, 190 * u))
            metal = (60, 64, 70)
            c.line(catmull([(-30 * u, 60 * u), (0, 0), (30 * u, 60 * u)], False, 8), rgba(metal), 3 * u)
            c.poly([(-34 * u, 58 * u), (34 * u, 58 * u), (28 * u, 72 * u), (-28 * u, 72 * u)], metal, INK, 1.4)
            glass = catmull([(-26 * u, 72 * u), (26 * u, 72 * u), (36 * u, 115 * u), (26 * u, 150 * u), (-26 * u, 150 * u), (-36 * u, 115 * u)], True, 8)
            c.poly(glass, (255, 214, 120), INK, 1.4)
            c.ellipse(0, 118 * u, 8 * u, 16 * u, (255, 250, 220), None, 0)
            c.poly([(-40 * u, 150 * u), (40 * u, 150 * u), (44 * u, 178 * u), (-44 * u, 178 * u)], (180, 40, 36), INK, 1.6)
        img = c.result()
        self.carry[what] = (img, c.origin_px(0, 0), self.ppu)

    # ------------------------------------------------------------------ three-quarter view
    turned = 0.0

    def apply_turn(self, t=0.5):
        """Turns the whole body three-quarters toward +x (the way the face already looks; the drawing is mirrored
        when the character faces left), like the people in the story-channel videos who stand angled toward the
        one they talk to instead of square to the camera. A puppet-animator's turn on the finished parts:
          * torso / lap / skirt: the near half (x < 0) a little wider, the far half (x > 0) clearly narrower, so the
            centre line of the shirt (placket, buttons) moves toward the far edge
          * the shoulder, hip and neck joints move with that squeeze
          * the far arm and the far leg get a little narrower (they are farther away, seen more from the side)"""
        if self.turned or t <= 0:
            return
        a, b = 0.07 * t, 0.32 * t

        def wx(x):
            return x * (1 + a) if x < 0 else x * (1 - b)

        def squeeze(part):
            img = part.img
            w, h = img.size
            px = int(round(part.pivot[0]))
            if not 0 < px < w:
                return
            l2, r2 = max(1, int(round(px * (1 + a)))), max(1, int(round((w - px) * (1 - b))))
            out = Image.new("RGBA", (l2 + r2, h), (0, 0, 0, 0))
            out.paste(img.crop((0, 0, px, h)).resize((l2, h), Image.LANCZOS), (0, 0))
            out.paste(img.crop((px, 0, w, h)).resize((r2, h), Image.LANCZOS), (l2, 0))
            part.img = out
            part.pivot = (l2, part.pivot[1])

        def narrow(part, k):
            img = part.img
            w, h = img.size
            w2 = max(1, int(round(w * k)))
            part.img = img.resize((w2, h), Image.LANCZOS)
            part.pivot = (part.pivot[0] * k, part.pivot[1])

        for name in ("torso", "lap", "skirt"):
            if name in self.parts and abs(self.parts[name].offset[0]) < 1e-6:
                squeeze(self.parts[name])
        for name, part in self.parts.items():
            if part.parent in (None, "torso") and name not in ("torso", "lap", "skirt"):
                x0 = part.offset[0]
                # the far arm hangs a little outside the squeezed body edge: pulled in as far as the torso it vanished
                # behind a wide body (a big man seen three-quarters had only one arm)
                part.offset = ((x0 * (1 - b * 0.45) if (name == "uarm_R" and x0 > 0) else wx(x0)), part.offset[1])
        for name, k in (("leg_R", 1 - b * 0.55), ("shin_R", 1 - b * 0.55), ("leg_L", 1 + a * 0.5), ("shin_L", 1 + a * 0.5),
                        ("uarm_R", 1 - b * 0.45), ("larm_R", 1 - b * 0.45), ("larm_R@open", 1 - b * 0.45), ("larm_R@point", 1 - b * 0.45), ("larm_R@fist", 1 - b * 0.45)):
            if name in self.parts:
                narrow(self.parts[name], k)
        self.shoulders = {s: ((x * (1 - b * 0.45) if (s == "R" and x > 0) else wx(x)), y) for s, (x, y) in self.shoulders.items()}
        self.hips = {s: (wx(x), y) for s, (x, y) in self.hips.items()}
        self.turned = t

    # ------------------------------------------------------------------ head (drawn on demand, cached per face state)
    def back_head_image(self):
        """🔙 the head seen from BEHIND (2026-11-22, the user: going away they moved sideways - "it should move the
        proper way"): somebody walking away from the camera shows the back of the head - the skull, both ears at the
        sides and the hair over the back (short hair down to the nape, long hair / a bun / a braid for women, the
        side fringe and the tiki of a bald man), with the crown, turban or cap they wear. No face."""
        img = self._head_cache.get("__back__")
        if img is not None:
            return img
        c = Canvas((-95, -self.head_top, 95, 125), self.ppu * self.hs, 3)
        f = self.face
        skin = self.skin
        col = self.haircol
        hair = self.hair
        outline = F.face_outline(f)
        if self.base == "monkey":
            c.poly(outline, skin, INK, 2.2)
            c.clipped(outline, lambda l: [l.line(catmull([(x, -80), (x * 0.9, -30), (x * 0.8, 40)], False, 5), rgba(shade(skin, 0.8)), 1.3)
                                          for x in range(-40, 41, 10)])
        else:
            for sx in (-1, 1):                      # both ears stick out at the sides
                ear = catmull([(sx * 50, -12), (sx * 61, -16), (sx * 67, -4), (sx * 65, 12), (sx * 59, 24), (sx * 50, 26)], True, 8)
                c.poly(ear, shade(skin, 0.92), INK, 1.8)
            c.poly(outline, skin, INK, 2.2)
            if hair in ("bald", "tiki", "none"):
                c.clipped(outline, lambda l: l.ellipse(-18, -50, 26, 18, light(skin, 0.18), None, 0))     # the shine on the crown
                self._hair_front(c)                 # (the fringe round the ears and the tiki read the same from behind)
            else:
                hl = light(col, 0.22) if sum(col) < 200 else shade(col, 0.82)
                long_ = self.female or hair in ("long", "bun", "braid", "pigtails")
                low = 62 if long_ else 30            # how far down the back of the head the hair goes
                cap = catmull([(0, -94), (36, -88), (58, -64), (66, -24), (64, low * 0.6), (54, low), (24, low + 10), (0, low + 12),
                               (-24, low + 10), (-54, low), (-64, low * 0.6), (-66, -24), (-58, -64), (-36, -88)], True, 8)
                c.poly(cap, col, INK, 2.0)
                for x in range(-40, 41, 16):         # the strands
                    c.brush(catmull([(x * 0.3, -88), (x * 0.9, -40), (x, low - 6)], False, 6), 0.3, 0.3, 1.8, hl)
                if hair == "bun" or (self.female and self.old):
                    c.circle(0, low - 18, 26, col, INK, 2.0)
                    c.line(catmull([(-20, low - 26), (0, low - 32), (20, low - 26)], False, 5), rgba(hl), 1.6)
                if not long_:
                    # the short hair ends in a neat line at the nape, the neck's skin below it
                    c.line(catmull([(-44, low - 2), (0, low + 8), (44, low - 2)], False, 6), rgba(shade(col, 0.7)), 1.2)
        self._head_extras(c)
        img = c.result()
        self._head_cache["__back__"] = img
        return img

    def head_image(self, eyes="open", mouth="X", expr="neutral", look=(2.0, 0.0)):
        key = (eyes, mouth, expr, round(look[0]), round(look[1]))
        img = self._head_cache.get(key)
        if img is not None:
            return img
        hs = self.hs
        c = Canvas((-95, -self.head_top, 95, 125), self.ppu * hs, 3)
        f = self.face
        hair = self.hair
        if self.base == "monkey":
            self._monkey_face(c, eyes, mouth, expr)
        else:
            F.draw_face_base(c, f)
            mood = {"happy": "smile", "laugh": "smile", "sad": "sad", "cry": "sad", "angry": "angry"}.get(expr, "neutral")
            F.draw_eye(c, f, "L", eyes, look, expr)
            F.draw_eye(c, f, "R", eyes, look, expr)
            F.draw_brow(c, f, "L", expr)
            F.draw_brow(c, f, "R", expr)
            if self.ghost and eyes in ("open", "wide"):
                # 👁 the eyes burn: a red glow round each pupil and a hot bright core (a bhoot's stare)
                for side in ("L", "R"):
                    cx, cy, _ = F.EYES[side]
                    c.circle(cx + look[0], cy - 1, 11.0, rgba((255, 40, 20), 70), None, 0)
                    c.circle(cx + look[0], cy - 1, 6.5, (220, 30, 20), None, 0)
                    c.circle(cx + look[0], cy - 1, 3.0, (255, 236, 170), None, 0)
            if mouth == "X" and expr in ("happy", "laugh"):
                mouth = "smile"
            if mouth == "X" and expr in ("sad", "cry"):
                mouth = "frown"
            F.draw_mouth(c, f, mouth, mood)
            if "horns" in self.extras:
                # 👹 a rakshas's tusks: two ivory fangs rising from the lower jaw past the lips, open mouth or shut
                mx, my = F.MOUTH_C
                for sx in (-1, 1):
                    bx = mx + sx * 15
                    c.poly(catmull([(bx - 4.5, my + 7), (bx + 4.5, my + 7), (bx + sx * 3, my - 9), (bx + sx * 1.5, my - 14)], True, 5),
                           (246, 240, 222), INK, 1.3)
            if "mustache" in self.extras or (self.base == "oldman" and "beard" not in self.extras and "longbeard" not in self.extras
                                             and "mustache" in self.extras):
                F.draw_mustache(c, f, self.haircol, "mustache")
            for k in ("beard", "longbeard"):
                if k in self.extras:
                    F.draw_mustache(c, f, self.haircol, k)
            F.draw_marks(c, f)
            if f.get("kajal_dot"):
                # the black "nazar" dot Bengali mothers put on a baby's forehead
                c.circle(-34, -46, 5.5, (22, 18, 18), None, 0)
            if expr == "cry":
                for x in (F.EYES["L"][0] - 4, F.EYES["R"][0] + 2):
                    c.poly(catmull([(x, 6), (x - 3, 18), (x, 24), (x + 3, 18)], True, 4), (150, 210, 245), (60, 120, 170, 255), 0.8)
            if expr == "angry":
                c.brush([(-4, -24), (-1, -16)], 1.2, 0.4, color=mix(INK, self.skin, 0.4))
            if expr == "scared":
                c.poly(catmull([(44, -40), (41, -30), (44, -26), (47, -30)], True, 4), (190, 225, 245), (60, 120, 170, 255), 0.8)
        self._hair_front(c)
        self._head_extras(c)
        if f.get("glasses"):
            F.draw_glasses(c, f)
        img = c.result()
        self._head_cache[key] = img
        return img

    def head_pivot_px(self):
        """pixel in head_image() that sits on the neck joint, and the head's px-per-body-unit"""
        hs = self.hs
        ppu = self.ppu * hs
        # neck joint in head units: chin area
        nx, ny = (self.neck[0] - self.head_c[0]) / hs, (self.neck[1] - self.head_c[1]) / hs
        return ((nx + 95) * ppu, (ny + self.head_top) * ppu), self.head_ppu()

    @property
    def head_top(self):
        """how far above the head's centre its drawing reaches (a rakshas's tall horns need more room than hair)"""
        return 170 if "horns" in getattr(self, "extras", ()) else 125

    def head_ppu(self):
        """pixels per body unit when the head sprites are drawn. Babies / toddlers get a truly smaller head (head unit =
        hs body units); the other bases keep their head drawn at the full size they always had."""
        return (self.ppu if self.little else self.ppu * self.hs) / getattr(self, "head_k", 1.0)

    @property
    def frame_h(self):
        """the height the camera frames: the body + how much a caricature's bigger head sticks up above it"""
        head_above_neck = self.neck[1] - (-self.H)
        return self.H + (getattr(self, "head_k", 1.0) - 1.0) * head_above_neck

    # ------------------------------------------------------------------ hair
    def _hair_back(self):
        """long hair / bun / braid behind the head (rotates with the head)"""
        hair = self.hair
        hs = self.hs
        if hair == "curly" and not self.female:
            return     # a man's curly hair is a close cap (in _hair_front): the big ring behind looked like a woman's puff
        if hair not in ("long", "bun", "braid", "pigtails", "curly") and not (self.female and hair not in ("bald", "none", "short",
                                                                                                          "spiky", "tiki")):
            return
        col = self.haircol
        hl = light(col, 0.18) if sum(col) < 200 else shade(col, 0.85)
        ln = (-self.head_c[1] - 0) / hs   # head units down to the feet
        c = Canvas((-130, -125, 130, 520), self.ppu * hs, 3)
        if hair == "long" or (hair not in ("bun", "braid", "pigtails", "curly") and self.female):
            # big open wavy hair (like the story channels): wide around the head, falling to the waist
            down = min(430, (self.waist_y - self.head_c[1]) / hs + 30)
            if self.ghost:
                # a woman's ghost: loose hair down to the hips. A man's: wild hair to the shoulders only - hair down to
                # the knees round a pale body made one big shape, like a figure under a sheet
                down = min(560, (self.hip_y - self.head_c[1]) / hs + 60) if self.female else min(230, (self.waist_y - self.head_c[1]) / hs * 0.45 + 40)
            wild = (1.25 if self.female else 1.05) if self.ghost else 1.0
            rnd = __import__("random").Random(7)
            pts = []
            n = 34
            for i in range(n):
                t = i / n
                ang = math.pi * 2 * t
                # outline: an egg around the head that hangs down the back
                x = math.sin(ang) * (82 + 30 * max(0, math.cos(ang) * -1)) * wild
                y = -math.cos(ang) * 92
                if y > 0:
                    y = y / 92 * down
                    x *= 1.0 + 0.25 * (y / down)
                wav = math.sin(t * 40) * 7 * wild + rnd.uniform(-3, 3)
                pts.append((x + (wav if x > 0 else -wav), y - 8))
            poly = catmull(pts, True, 6)
            c.poly(poly, col, INK, 2.2)
            for x0 in (-70, -48, -22, 22, 48, 70):
                k = 1 if x0 > 0 else -1
                c.brush(catmull([(x0 * 0.7, 20), (x0 * 0.95 + k * 6, down * 0.35), (x0 * 0.9 - k * 6, down * 0.65), (x0, down - 30)],
                                False, 6), 0.4, 0.3, 2.2, hl)
        elif hair == "bun":
            c.circle(-6, -70, 40, col, INK, 2.0)
            c.brush(catmull([(-30, -82), (-6, -100), (20, -84)], False, 6), 0.5, 0.5, 2.2, hl)
            if self.female and not self.old:
                for k in range(5):
                    a = -2.6 + k * 0.42
                    c.circle(-6 + 40 * math.cos(a), -70 + 40 * math.sin(a), 6, (250, 250, 245), (180, 180, 170, 255), 0.6)
        elif hair == "braid":
            c.poly(catmull([(-60, -60), (60, -60), (66, 30), (-66, 30)], True, 6), col, INK, 2.0)
            y = 40
            while y < 260:
                c.ellipse(-60, y, 18, 20, col, INK, 1.6)
                y += 30
            c.ellipse(-60, y + 8, 10, 16, self.accent, INK, 1.2)
        elif hair == "pigtails":
            for sx in (-1, 1):
                c.circle(sx * 74, 10, 16, self.accent, INK, 1.4)
                c.poly(catmull([(sx * 76, 16), (sx * 98, 60), (sx * 92, 120), (sx * 74, 150), (sx * 72, 90), (sx * 70, 30)], True, 6),
                       col, INK, 1.8)
        elif hair == "curly":
            for k in range(9):
                a = math.pi * (1.05 + k * 0.11)
                c.circle(72 * math.cos(a) * 1.05, -10 + 80 * math.sin(a) * 1.0, 26, col, INK, 1.6)
        pivot_head_units = ((self.neck[0] - self.head_c[0]) / hs, (self.neck[1] - self.head_c[1]) / hs)
        self.parts["hair_back"] = Part("hair_back", c.result(), c.origin_px(*pivot_head_units), self.head_ppu(), "torso",
                                       self.neck, 0)

    def _hair_front(self, c):
        hair, col = self.hair, self.haircol
        hl = light(col, 0.22) if sum(col) < 200 else shade(col, 0.82)
        if self.base == "monkey" or hair == "none":
            return
        if hair in ("bald", "tiki"):
            # side fringe of hair around the ears
            # (a fluffy, tufted fringe like the reference's old men - smooth ovals looked like white earmuffs)
            rnd = random.Random(7)
            for sx in (-1, 1):
                pts = [(sx * 46, -40)]
                for k in range(7):
                    y = -36 + k * 9.5
                    pts.append((sx * (60 + (5 if k % 2 == 0 else -1) + rnd.uniform(-1.5, 1.5)), y))
                pts += [(sx * 50, 30), (sx * 44, 10), (sx * 46, -18)]
                c.poly(catmull(pts, True, 5), col, INK, 1.4)
                for k in range(4):
                    y = -28 + k * 13
                    c.line(catmull([(sx * 49, y), (sx * 55, y + 4), (sx * 58, y + 9)], False, 4), shade(col, 0.8), 0.8)
            if hair == "tiki":
                c.poly(catmull([(-8, -86), (-14, -104), (-4, -118), (4, -104), (2, -86)], True, 5), col, INK, 1.4)
            return
        if self.female or hair in ("long", "bun", "braid", "pigtails"):
            # centre parting, hair covering the top of the head and framing the face
            part_x = 4
            left = [(part_x, -92), (-26, -90), (-50, -76), (-62, -48), (-66, -10), (-66, 30), (-62, 76), (-52, 46),
                    (-50, 0), (-46, -30), (-36, -52), (-16, -62), (part_x - 1, -64)]
            right = [(part_x, -92), (30, -90), (54, -74), (64, -46), (66, -10), (64, 30), (60, 70), (50, 36),
                     (50, -6), (46, -34), (34, -54), (16, -62), (part_x + 1, -64)]
            if hair in ("bun", "braid", "pigtails") or self.old:
                left = [(x, min(y, 30)) for x, y in left]
                right = [(x, min(y, 24)) for x, y in right]
                left[6:9] = [(-56, 22), (-52, 14), (-50, 0)]
                right[6:9] = [(54, 18), (50, 10), (50, -6)]
            for side in (left, right):
                c.poly(catmull(side, True, 8), col, INK, 2.0)
            for x0, x1 in ((-14, -48), (-30, -56), (20, 48), (36, 56)):
                c.brush(catmull([(x0 * 0.4, -86), (x0, -74), (x1, -40)], False, 6), 0.3, 0.3, 2.0, hl)
            return
        # men / boys
        if hair == "tuft":
            # a baby's thin, soft hair: a light cap on top and one curl standing up
            cap = [(-50, -40), (-52, -66), (-34, -88), (0, -96), (34, -88), (52, -66), (50, -40), (40, -60), (16, -72), (-12, -72),
                   (-36, -62)]
            c.poly(catmull(cap, True, 8), col, INK, 1.6)
            c.brush(catmull([(-2, -92), (-8, -112), (6, -122), (14, -110), (4, -104)], False, 6), 5.0, 1.0, 6.0, col)
            c.brush(catmull([(-24, -84), (0, -90), (24, -84)], False, 6), 0.3, 0.3, 1.6, hl)
            return
        if hair == "spiky":
            # tousled short hair: a few soft tufts up front (big cartoon spikes looked like a crown)
            pts = [(-54, -24), (-58, -60), (-46, -82), (-30, -92), (-18, -104), (-6, -94), (8, -106), (20, -96), (36, -100),
                   (46, -84), (58, -60), (56, -24), (48, -46), (30, -60), (12, -56), (-8, -62), (-26, -56), (-42, -46)]
            c.poly(catmull(pts, True, 5), col, INK, 2.0)
            c.brush(catmull([(-28, -84), (0, -92), (28, -86)], False, 6), 0.4, 0.4, 2.2, hl)
            for x0 in (-20, 4, 26):
                c.brush(catmull([(x0, -60), (x0 + 3, -76), (x0 + 6, -92)], False, 4), 0.3, 0.3, 1.1, shade(col, 0.6))
            return
        if hair == "curly":
            # close-cropped curly hair: a short cap that hugs the head, its edge and top broken into small curls
            # (a ring of big balls looked like a woman's puffed hairdo)
            cap = [(-52, -12), (-58, -48), (-46, -80), (-14, -98), (22, -96), (50, -80), (60, -48), (56, -14), (48, -38),
                   (34, -56), (12, -62), (-12, -58), (-30, -60), (-44, -40)]
            c.poly(catmull(cap, True, 8), col, INK, 2.0)
            # the curls are little arcs drawn inside the cap - the outline stays close to the head
            for (x, y) in ((-34, -66), (-14, -80), (8, -84), (30, -78), (46, -60), (-44, -44), (-22, -64), (0, -70),
                           (22, -66), (40, -44)):
                c.brush(catmull([(x - 6, y + 3), (x - 2, y - 4), (x + 5, y - 3), (x + 6, y + 3)], False, 4), 0.3, 0.3, 1.3,
                        shade(col, 0.55) if sum(col) > 120 else hl)
            return
        # short side-parted hair
        pts = [(-52, -10), (-56, -50), (-44, -80), (-14, -96), (22, -94), (48, -78), (58, -50), (56, -18), (50, -40),
               (36, -58), (12, -64), (-12, -58), (-26, -66), (-40, -48), (-44, -20)]
        c.poly(catmull(pts, True, 8), col, INK, 2.0)
        c.brush(catmull([(-30, -82), (0, -90), (30, -84)], False, 6), 0.4, 0.4, 2.4, hl)
        c.brush(catmull([(-12, -58), (-24, -76), (-20, -90)], False, 5), 0.3, 0.3, 1.2, shade(col, 0.6))

    def _head_extras(self, c):
        ex = self.extras
        acc = self.accent
        if "turban" in ex:
            pts = [(-60, -40), (-64, -80), (-40, -110), (0, -120), (40, -112), (64, -82), (60, -40), (30, -56), (0, -60), (-30, -56)]
            c.poly(catmull(pts, True, 8), acc, INK, 2.0)
            for k in range(3):
                c.line(catmull([(-58, -50 - k * 18), (0, -70 - k * 18), (58, -50 - k * 18)], False, 6), shade(acc, 0.7), 1.2)
            c.circle(4, -76, 7, (230, 60, 60), INK, 1.0)
        if "crown" in ex:
            pts = [(-46, -70), (-50, -118), (-30, -96), (-14, -130), (4, -100), (22, -130), (36, -96), (54, -118), (50, -70)]
            c.poly(pts, GOLD, INK, 1.8)
            c.line([(-48, -78), (52, -78)], rgba(shade(GOLD, 0.7)), 2.0)
            for x in (-28, 4, 34):
                c.circle(x, -88, 4.5, (200, 30, 60), INK, 0.8)
        if "cap" in ex:
            c.poly(catmull([(-56, -50), (-52, -88), (0, -104), (52, -88), (56, -50)], True, 6), acc, INK, 2.0)
            # the peak: a real shape (it was one thin spike that read as a stray line beside the head)
            c.poly(catmull([(30, -52), (74, -52), (82, -47), (74, -42), (30, -44)], True, 5), shade(acc, 0.85), INK, 1.8)
        if "horns" in ex:
            # 👹 big curved horns rising out of the hair and bending outward, ridged, dark at the root and ivory at the
            # tip (they were two thin spikes that hardly showed)
            for sx in (-1, 1):
                horn = catmull([(sx * 22, -74), (sx * 44, -78), (sx * 70, -112), (sx * 78, -150), (sx * 66, -160),
                                (sx * 58, -124), (sx * 38, -98), (sx * 18, -88)], True, 8)
                c.poly(horn, (232, 220, 196), INK, 2.0)
                c.clipped(horn, lambda l, sx=sx: l.poly([(sx * 10, -60), (sx * 60, -60), (sx * 62, -100), (sx * 30, -100)], (120, 92, 70), None, 0))
                for k in range(4):
                    y = -92 - k * 14
                    c.line([(sx * (40 + k * 7), y + 6), (sx * (56 + k * 5), y - 2)], rgba(shade((232, 220, 196), 0.6)), 1.4)
        if "flower" in ex:
            for k in range(5):
                a = k * 1.256
                c.circle(-50 + 9 * math.cos(a), -60 + 9 * math.sin(a), 6, (250, 250, 250), INK, 0.8)
            c.circle(-50, -60, 4, (250, 200, 40), INK, 0.6)
        if "bandana" in ex:
            # dacoit cloth tied over the nose and mouth: a triangle hanging below the chin, knot tails at the sides
            dk = shade(acc, 0.72)
            for sx in (-1, 1):
                c.poly(catmull([(sx * 50, 8), (sx * 70, 2), (sx * 84, 14), (sx * 76, 30), (sx * 62, 22), (sx * 50, 22)], True, 5),
                       dk, INK, 1.4)
            band = catmull([(-56, 4), (-20, 10), (4, 11), (30, 9), (58, 3), (54, 30), (40, 56), (20, 82), (4, 96), (-14, 82),
                            (-34, 58), (-50, 32)], True, 8)
            c.poly(band, acc, INK, 2.0)
            c.clipped(band, lambda l: l.poly(catmull([(-70, -10), (-16, 0), (-24, 50), (-6, 110), (-70, 110)], True, 6), dk, None, 0))
            for k in range(3):
                c.line(catmull([(-30 + k * 22, 18), (-24 + k * 18, 50), (-8 + k * 8, 80)], False, 6), shade(acc, 0.55), 1.0)
            # nose bump under the cloth + a few white dots (gamchha print)
            c.brush(catmull([(-2, 12), (4, 24), (12, 30)], False, 5), 0.6, 0.6, 1.4, shade(acc, 0.5))
            for (x, y) in ((-34, 30), (24, 26), (-10, 60), (10, 72), (36, 40)):
                c.circle(x, y, 2.6, light(acc, 0.7), None, 0)
        if "pot" in ex:
            c.ellipse(4, -118, 46, 32, (186, 96, 52), INK, 1.8)
            c.ellipse(4, -146, 20, 6, shade((186, 96, 52), 0.7), INK, 1.2)

    def _monkey_face(self, c, eyes, mouth, expr):
        """🐒 a monkey's face (2026-11-21; it was a human face in a brown hood, like a person in a costume): the Indian
        rhesus macaque - a furry head with fluffy cheeks, round ears low on the sides, a bare pink face shaped like a
        heart round the close-set eyes under a heavy brow, and a short muzzle that sticks out with two nostrils and a
        wide thin mouth across it"""
        fur = self.skin
        dfur = shade(fur, 0.78)
        bare = (232, 176, 150)                       # the bare skin of the face
        muz = (240, 196, 172)
        # the ears: round, low at the sides (at eye level), pink inside
        for sx, r in ((-1, 21), (1, 19)):
            c.circle(sx * 62, -4, r, bare, INK, 1.8)
            c.circle(sx * 62, -4, r * 0.55, shade(bare, 0.82), None, 0)
        # the furry head with fluffy cheeks
        head = catmull([(0, -84), (34, -80), (54, -58), (60, -26), (68, 4), (60, 22), (66, 36), (50, 52), (28, 66), (0, 70),
                        (-28, 66), (-50, 52), (-66, 36), (-60, 22), (-68, 4), (-60, -26), (-54, -58), (-34, -80)], True, 8)
        c.poly(head, fur, INK, 2.2)
        for k in range(9):                           # fur strokes on the crown, swept back
            x = -40 + k * 10
            c.line(catmull([(x, -78 + abs(x) * 0.3), (x * 0.9, -64 + abs(x) * 0.25), (x * 0.8 + 2, -52)], False, 5),
                   rgba(dfur), 1.3)
        # the bare face: two lobes round the eyes meeting in the muzzle (heart-shaped)
        face = catmull([(0, -40), (20, -50), (40, -38), (44, -12), (36, 12), (30, 36), (16, 56), (0, 60), (-16, 56), (-30, 36),
                        (-36, 12), (-44, -12), (-40, -38), (-20, -50)], True, 8)
        c.poly(face, bare, shade(bare, 0.7), 1.4)
        # the heavy brow ridge: a band of darker skin over the eyes
        c.brush(catmull([(-38, -30), (-18, -38), (0, -32), (18, -38), (38, -30)], False, 6), 9, 6, color=shade(bare, 0.72))
        # the eyes: close together, round and dark with a light catch, closed as a curved line
        for sx in (-1, 1):
            ex, ey = sx * 17, -16
            if eyes in ("closed", "blink", "sleep"):
                c.line(catmull([(ex - 9, ey), (ex, ey + 4), (ex + 9, ey)], False, 5), rgba(INK), 2.0)
            else:
                big = 1.25 if eyes == "wide" or expr == "scared" else 1.0
                c.ellipse(ex, ey, 9 * big, 8 * big, (250, 244, 232), INK, 1.4)
                c.circle(ex + 2, ey + 1, 6 * big, (70, 42, 24), None, 0)
                c.circle(ex + 2, ey + 1, 3 * big, (12, 8, 6), None, 0)
                c.circle(ex + 4, ey - 2, 1.6, (255, 255, 255), None, 0)
        # the muzzle: short, sticking out, with two nostril slits
        snout = catmull([(-24, 14), (0, 4), (24, 14), (28, 34), (18, 52), (0, 58), (-18, 52), (-28, 34)], True, 8)
        c.poly(snout, muz, shade(bare, 0.6), 1.4)
        for sx in (-1, 1):
            c.ellipse(sx * 6, 20, 3, 4.5, (90, 50, 44), None, 0, rot=sx * 0.4)
        # the mouth: a wide thin line across the muzzle; open for speaking (dark, with a hint of teeth)
        op = {"X": 0, "A": 0, "B": 0.35, "C": 0.6, "D": 1.0, "E": 0.55, "F": 0.25, "G": 0.3, "H": 0.6,
              "smile": 0, "frown": 0}.get(mouth, 0.5)
        if expr == "scared":
            op = max(op, 0.7)
        if op <= 0.05:
            curve = -5 if (mouth == "smile" or expr in ("happy", "laugh")) else (4 if expr in ("sad", "cry", "angry") else 0)
            c.line(catmull([(-20, 38), (-8, 41 - curve * 0.6), (8, 41 - curve * 0.6), (20, 38 - curve * 0.2)], False, 6),
                   rgba(shade(bare, 0.35)), 2.2)
        else:
            mo = catmull([(-19, 36), (0, 34), (19, 36), (14, 38 + 16 * op), (0, 41 + 18 * op), (-14, 38 + 16 * op)], True, 8)
            c.poly(mo, (70, 24, 28), INK, 1.6)
            c.clipped(mo, lambda l: l.poly([(-16, 30), (16, 30), (14, 39), (-14, 39)], (246, 240, 226), None, 0))

    # ------------------------------------------------------------------ torso (with lower clothes)
    def _torso(self):
        H = self.H
        sw, ww, hw = self.sw, self.ww, self.hw
        sh, wy, hy = self.sh_y, self.waist_y, self.hip_y
        # 🧍 (2026-11-21, against reference1.mp4: "the neck looks big compared to the dress's neck") a neck is clearly
        # narrower than the jaw and sits IN the collar - it was nearly as wide as the face
        neck_w = 18.5 * self.hs + (3.5 if not self.female else 0)
        c = self.canvas((-hw - 220, -H - 60, hw + 220, 40))
        skin, top, bot, acc = self.skin, self.top, self.bottom, self.accent
        o = self.outfit
        long_skirt = o in ("saree", "royal", "robe") or (o == "kurta" and False)

        if self.base == "monkey":
            # 🐒 the long tail (it had none): from the lower back out to one side, curling up at the tip
            tail = catmull([(hw * 0.3, hy - 10), (hw + 60, hy + 20), (hw + 150, hy - 20), (hw + 190, hy - 130), (hw + 170, hy - 230),
                            (hw + 120, hy - 250)], False, 8)
            c.brush(tail, 19, 11, color=INK)
            c.brush(tail, 15, 8, color=shade(skin, 0.92))
        # neck
        neck = [(-neck_w, self.chin_y - 20), (neck_w + 4, self.chin_y - 20), (neck_w + 6, sh + 4), (-neck_w - 2, sh + 4)]
        c.poly(neck, skin, INK, 2.0)
        # the jaw's shadow on the neck: a soft curve that follows the chin (2026-11-29: a hard dark box across the
        # neck read as a collar / a separate piece in the close-ups) - a lighter outer band, a darker one under the chin
        c.clipped(neck, lambda l: (
            l.poly(catmull([(-70, self.chin_y - 22), (70, self.chin_y - 22), (70, self.chin_y + 2), (0, self.chin_y + 20),
                            (-70, self.chin_y + 2)], True, 8), shade(skin, 0.9), None, 0),
            l.poly(catmull([(-70, self.chin_y - 22), (70, self.chin_y - 22), (60, self.chin_y - 6), (0, self.chin_y + 8),
                            (-60, self.chin_y - 6)], True, 8), shade(skin, 0.8), None, 0)))

        belly = 1.0 if self.base != "fatman" else 1.35
        if self.base == "baby":
            belly = 1.12
        if LOOK == "comic" and not self.child and not self.little:
            # a caricature's big round belly, pushed out toward the side the body is turned to
            belly *= 1.05 if self.base in ("fatman", "fatwoman") else (1.12 if self.female else 1.34)
        q = min(1.0, (wy - sh) / 120.0)       # short torsos (babies, toddlers): chest points move up
        # upper body silhouette
        # sloping shoulders (the reference's men: the line falls from the neck to a rounded shoulder - square
        # corners read as shoulder pads)
        chest = [(-neck_w - 4, sh - 8), (-sw + 32, sh + 12), (-sw + 2, sh + 46 * q), (-sw + 6, sh + 92 * q), (-ww * 1.02, wy),
                 (-hw, hy + 10), (hw, hy + 10), (ww * 1.04 * belly, wy - 10), (sw - 4, sh + 92 * q), (sw, sh + 40 * q), (sw - 22, sh + 10),
                 (neck_w + 6, sh - 6)]
        if self.base in ("fatman", "fatwoman"):
            # the belly: widest a little below the waist, round on both sides
            chest[4] = (-ww * 1.3, wy + 14)
            chest[7] = (ww * 1.3, wy + 4)
        torso_poly = catmull(chest, True, 8)

        lower_y = 0 if o in ("saree", "royal", "robe") else (hy + (0 - hy) * 0.55 if o in ("kurta", "salwar") else hy + 40)

        def cel(poly, color, pts):
            if LOOK == "comic":
                return
            c.clipped(poly, lambda l: l.poly(catmull(pts, True, 6), shade(color, 0.8), None, 0))

        left_shadow = [(-hw - 60, sh - 40), (-sw + 30, sh - 40), (-ww + 24, wy), (-hw + 30, 60), (-hw - 60, 60)]

        if o == "saree":
            # skirt part (to the ankles, slightly flared) with border
            hem = -8
            wear = self.wear
            fl = 1.5 if wear == "ghagra" else 1.0          # a ghagra flares out wide from the waist
            skirt = catmull([(-hw * 0.98, wy + 20), (hw * 1.0, wy + 20), (hw * 1.05 * (1 + (fl - 1) * 0.5), hy + 40),
                             (hw * 1.22 * fl, hem - 30), (hw * 1.24 * fl, hem), (-hw * 1.2 * fl, hem),
                             (-hw * 1.18 * fl, hem - 30), (-hw * 1.02 * (1 + (fl - 1) * 0.5), hy + 40)], True, 8)
            c.poly(skirt, bot, INK, 2.2)
            cel(skirt, bot, left_shadow)
            band = 34 if not wear else (12 if wear in ("plainsaree", "rags") else 44)    # a plain saree: a thin border
            c.clipped(skirt, lambda l: l.poly([(-600, hem - band), (600, hem - band), (600, 40), (-600, 40)], acc, None, 0))
            c.clipped(skirt, lambda l: l.line([(-600, hem - band), (600, hem - band)], INK, 1.4))
            if wear == "ghagra":
                # a second band higher up and a row of mirror-work dots between them
                c.clipped(skirt, lambda l: l.poly([(-600, hem - 96), (600, hem - 96), (600, hem - 80), (-600, hem - 80)], acc, None, 0))
                c.clipped(skirt, lambda l: [l.circle(x, hem - 62, 5, light(acc, 0.7), INK, 0.6) for x in range(-560, 561, 34)])
                for k in range(-4, 5):                     # gathers falling from the waist
                    c.line(catmull([(k * hw * 0.2, wy + 30), (k * hw * 0.3 * fl, hy + 120), (k * hw * 0.29 * fl, hem - 100)], False, 6),
                           shade(bot, 0.66), 1.2)
            # pleats in front
            # (three soft folds: five thin dark lines down a white saree broke up into dashes in the finished video
            # and read as scratches lying over the figure)
            for k in range(3):
                x = hw * 0.12 + k * 22
                c.line(catmull([(x - 6, wy + 40), (x - 2, hy + 120), (x + 6, hem - 36)], False, 6), shade(bot, 0.84), 2.2)
            # midriff skin on the left
            mid = [(-ww * 1.0, wy - 36), (-ww * 0.2, wy - 30), (-ww * 0.1, wy + 22), (-ww * 0.98, wy + 22)]
            # blouse
            blouse = catmull([(-neck_w - 4, sh - 8), (-sw + 26, sh + 4), (-sw, sh + 34), (-sw + 8, sh + 90), (-ww * 1.0, wy - 30),
                              (ww * 1.0, wy - 30), (sw - 6, sh + 90), (sw, sh + 34), (sw - 24, sh + 4), (neck_w + 6, sh - 8)], True, 8)
            c.poly(catmull(mid + [(-ww * 1.02, wy - 30)], True, 4), skin, INK, 1.6)
            c.poly(blouse, top, INK, 2.2)
            cel(blouse, top, left_shadow)
            # V neckline skin
            c.poly(catmull([(-neck_w - 2, sh - 4), (neck_w + 4, sh - 4), (neck_w * 0.6, sh + 46), (2, sh + 64),
                            (-neck_w * 0.6, sh + 46)], True, 6), skin, INK, 1.6)
            # pallu: from the right waist up over the left shoulder
            pw = 74 if not self.child else 50
            pallu = [(ww * 1.06, wy + 34), (ww * 1.06 + 8, wy - 30), (-sw + 26 + pw * 0.2, sh - 14), (-sw + 8, sh + 8),
                     (-sw + 6, sh + 40), (ww * 0.1, wy + 10)]
            pallu = [(ww * 1.02, wy + 40), (ww * 0.98, wy - 50), (-sw * 0.3, sh + 30), (-sw + 30, sh - 10), (-sw - 2, sh + 24),
                     (-sw * 0.2, sh + 110), (ww * 0.1, wy + 30)]
            pp = catmull(pallu, True, 8)
            pcol = bot if wear != "ghagra" else light(acc, 0.35)     # ghagra-choli: the odhni is a cloth of its own colour
            c.poly(pp, pcol, INK, 2.2)
            c.clipped(pp, lambda l: l.poly(catmull([(-sw - 80, sh - 40), (-sw * 0.1, sh - 40), (-sw * 0.5, sh + 200),
                                                    (-sw - 80, sh + 200)], True, 4), shade(pcol, 0.8), None, 0))
            # border along the upper edge of the pallu + gold beads
            edge = catmull([(ww * 0.98, wy - 50), (-sw * 0.3, sh + 30), (-sw + 30, sh - 10)], False, 10)
            ew = (14 if not self.child else 9) if wear not in ("plainsaree", "rags") else 5
            c.line(edge, rgba(acc), ew, caps=False)
            c.line([(x, y + ew * 0.45) for x, y in edge], INK, 1.2, caps=False)
            c.line([(x, y - ew * 0.45) for x, y in edge], INK, 1.2, caps=False)
            if not self.old and wear not in ("plainsaree", "rags"):
                for i, (x, y) in enumerate(edge[::3]):
                    c.circle(x, y + 11, 3.2, GOLD, INK, 0.6)
            for k in range(3):
                c.line(catmull([(ww * 0.6 - k * 20, wy - 10), (-sw * 0.2 - k * 14, sh + 70 + k * 6), (-sw + 10, sh + 30 + k * 6)],
                               False, 6), shade(bot, 0.62), 1.2)
        elif o in ("frock",):
            dress = catmull([(-neck_w - 4, sh - 6), (-sw + 14, sh), (-sw, sh + 24), (-ww, wy), (-hw * 1.7, hy + 120),
                             (hw * 1.7, hy + 120), (ww, wy), (sw, sh + 24), (sw - 14, sh), (neck_w + 6, sh - 6)], True, 8)
            c.poly(dress, top, INK, 2.2)
            cel(dress, top, left_shadow)
            c.clipped(dress, lambda l: l.poly([(-400, hy + 100), (400, hy + 100), (400, hy + 140), (-400, hy + 140)], acc, None, 0))
            c.line([(-ww, wy), (ww, wy)], rgba(acc), 8)
            c.poly(catmull([(-neck_w, sh - 4), (neck_w + 2, sh - 4), (0, sh + 26)], True, 4), skin, INK, 1.2)
        else:
            # lower garment first
            if o in ("royal", "robe"):
                gown = catmull([(-hw, wy + 10), (hw, wy + 10), (hw * 1.15, -40), (hw * 1.2, -6), (-hw * 1.2, -6), (-hw * 1.15, -40)], True, 8)
                c.poly(gown, bot, INK, 2.2)
                cel(gown, bot, left_shadow)
                if o == "royal":
                    c.clipped(gown, lambda l: l.poly([(-400, -50), (400, -50), (400, 40), (-400, 40)], acc, None, 0))
            elif o == "loincloth":
                cloth = catmull([(-hw, hy - 10), (hw, hy - 10), (hw * 0.95, hy + 70), (0, hy + 90), (-hw * 0.95, hy + 70)], True, 6)
                c.poly(cloth, bot if self.spec.get("bottom") else (200, 160, 110), INK, 2.0)
            elif o == "lungi":
                self._lungi_front(c, wy, hy, hw, bot, left_shadow, cel)
            # upper garment
            bare = o in ("loincloth", "none") or (o == "dhoti" and self.base in ("oldman",) and False)
            if o == "robe":
                # saffron robe over one shoulder, chest partly bare
                c.poly(torso_poly, skin, INK, 2.2)
                cel(torso_poly, skin, left_shadow)
                robe = catmull([(sw - 10, sh - 2), (sw, sh + 30), (ww, wy), (hw, hy + 20), (-hw, hy + 20), (-ww, wy),
                                (-sw * 0.3, sh + 70), (neck_w, sh + 10)], True, 8)
                c.poly(robe, top, INK, 2.2)
                cel(robe, top, left_shadow)
            elif bare:
                c.poly(torso_poly, skin, INK, 2.2)
                cel(torso_poly, skin, left_shadow)
                c.line(catmull([(-sw * 0.5, sh + 60), (-10, sh + 74), (sw * 0.45, sh + 58)], False, 6), shade(skin, 0.6), 1.2)
                c.line([(0, wy - 20), (0, wy - 10)], shade(skin, 0.5), 1.6)
                if self.base == "monkey":
                    # the paler belly fur
                    c.clipped(torso_poly, lambda l: l.poly(catmull([(-ww * 0.6, sh + 50), (ww * 0.6, sh + 50), (ww * 0.5, hy + 10),
                                                                   (-ww * 0.5, hy + 10)], True, 6), light(skin, 0.28), None, 0))
            else:
                # (story look: a shirt ends at the hip like the reference's - longer it hung like a tunic)
                ln = {"kurta": hy + (0 - hy) * 0.42, "salwar": hy + (0 - hy) * 0.46, "royal": hy + 60,
                      "shirt": hy + (2 if getattr(self, "story_adult", False) else 30), "vest": hy + 6,
                      "shorts": hy + 20, "uniform": hy + 20, "dhoti": hy + 6, "lungi": hy - 6,
                      "jhabla": hy + (0 - hy) * 0.12}.get(o, hy + 20)
                flare = 1.12 if o in ("kurta", "salwar", "royal") else (1.3 if o == "jhabla" else 1.02)
                if self.base in ("fatman", "fatwoman") and o in ("kurta", "salwar"):
                    # a big man's kurta follows his round body and ends above the knee (a long flared one looked like
                    # a sack / a dress)
                    flare = 0.9   # the hem tucks in under the belly
                    ln = hy + (0 - hy) * 0.30
                shirt = [(-neck_w - 4, sh - 8), (-sw + 26, sh + 4), (-sw, sh + 34 * q), (-sw + 10, sh + 90 * q), (-ww * 0.96, wy),
                         (-hw * flare, ln), (hw * flare, ln), (ww * 0.98 * belly, wy - 10), (sw - 8, sh + 90 * q), (sw, sh + 26 * q),
                         (sw - 16, sh), (neck_w + 6, sh - 6)]
                if o == "lungi":
                    # sleeveless vest (genji): narrow straps over the shoulders
                    shirt[1] = (-sw + 34, sh + 2)
                    shirt[2] = (-sw + 16, sh + 40 * q)
                    shirt[-3] = (sw - 4, sh + 34 * q)
                    shirt[-2] = (sw - 24, sh)
                if self.base in ("fatman", "fatwoman"):
                    # the cloth goes round the belly: out past the shoulders, widest a little below the waist
                    shirt[4] = (-ww * 1.28, wy + 14)
                    shirt[7] = (ww * 1.28, wy + 4)
                sp = catmull(shirt, True, 8)
                tcol = acc if o == "vest" else top      # vest: the T-shirt underneath has the accent colour
                c.poly(sp, tcol, INK, 2.2)
                if self.base in ("fatman", "fatwoman"):
                    # the roundness of the belly, seen from the front: the light on its top, and the fold under it
                    # where the cloth turns in (without it a wide body is only a wide flat shape)
                    by = min(ln - 14, wy + 62)
                    c.clipped(sp, lambda l: l.ellipse(-ww * 0.12, wy - 6, ww * 0.62, 58, rgba(light(tcol, 0.16), 150), None, 0))
                    c.clipped(sp, lambda l: l.line(catmull([(-ww * 1.05, by - 34), (-ww * 0.55, by + 2), (0, by + 12),
                                                            (ww * 0.55, by + 2), (ww * 1.05, by - 34)], False, 8),
                                                   rgba(shade(tcol, 0.62)), 3.2))
                cel(sp, tcol, left_shadow)
                if o == "vest":
                    self._vest(c, sp, top, neck_w, sh, wy, ln, sw, ww, hw, q, cel, left_shadow)
                if o in ("kurta", "salwar", "royal"):
                    # placket / neckline
                    c.poly([(-6, sh - 4), (8, sh - 4), (6, sh + 90), (-4, sh + 90)], shade(tcol, 0.85), INK, 1.2)
                    for y in (sh + 20, sh + 46, sh + 72):
                        c.circle(1, y, 3.0, light(tcol, 0.4) if o != "royal" else GOLD, INK, 0.6)
                    if o in ("kurta", "royal"):
                        c.clipped(sp, lambda l: l.poly([(-400, ln - 18), (400, ln - 18), (400, ln + 10), (-400, ln + 10)],
                                                       acc if o == "royal" else shade(tcol, 0.9), None, 0))
                    if o == "salwar":
                        # dupatta over the shoulders
                        d = catmull([(-sw - 6, sh + 4), (-sw + 20, sh - 10), (0, sh + 50), (sw - 20, sh - 10), (sw + 6, sh + 4),
                                     (sw * 0.6, sh + 60), (0, sh + 90), (-sw * 0.6, sh + 60)], True, 8)
                        c.poly(d, acc, INK, 1.8)
                elif o in ("shirt", "uniform", "shorts"):
                    c.poly([(-neck_w - 2, sh - 6), (0, sh + 30), (neck_w + 4, sh - 6), (neck_w + 10, sh + 10), (0, sh + 34),
                            (-neck_w - 8, sh + 10)], light(tcol, 0.25), INK, 1.4)
                    c.line([(1, sh + 30), (1, ln - 6)], shade(tcol, 0.6), 1.2)
                    for y in range(int(sh + 50), int(ln - 10), 46):
                        c.circle(1, y, 2.8, light(tcol, 0.5), INK, 0.5)
                    if o == "shirt" and getattr(self, "story_adult", False):
                        # 👔 (2026-11-29, the night-story reference: every man's shirt has a chest pocket with a flap
                        # and a seam across the shoulders - ours was a plain cloth with a button line) a patch pocket on
                        # the wearer's left chest, a shade darker than the cloth, its flap and stitch line, and the
                        # shoulder seam on both sides of the collar
                        pk_x, pk_y, pk_w, pk_h = sw * 0.20, sh + 58, sw * 0.42, 58
                        c.clipped(sp, lambda l: (
                            l.poly(catmull([(pk_x, pk_y), (pk_x + pk_w, pk_y), (pk_x + pk_w, pk_y + pk_h * 0.82),
                                            (pk_x + pk_w * 0.5, pk_y + pk_h), (pk_x, pk_y + pk_h * 0.82)], True, 3),
                                   shade(tcol, 0.93), shade(tcol, 0.5), 1.1),
                            l.poly([(pk_x - 2, pk_y - 2), (pk_x + pk_w + 2, pk_y - 2), (pk_x + pk_w + 2, pk_y + 13),
                                    (pk_x + pk_w * 0.5, pk_y + 19), (pk_x - 2, pk_y + 13)], shade(tcol, 0.86), shade(tcol, 0.5), 1.0),
                            l.line([(-sw * 0.92, sh + 8), (-neck_w - 10, sh - 2)], rgba(shade(tcol, 0.6), 190), 1.2),
                            l.line([(neck_w + 12, sh - 2), (sw * 0.92, sh + 8)], rgba(shade(tcol, 0.6), 190), 1.2)))
                    if o == "uniform":
                        c.poly([(-6, sh + 30), (6, sh + 30), (8, sh + 110), (0, sh + 124), (-8, sh + 110)], self.bottom, INK, 1.0)
                elif o == "lungi":
                    # rib lines, deep round neck of the vest
                    c.clipped(sp, lambda l: [l.line([(x, sh - 20), (x + 4, ln + 10)], rgba(shade(tcol, 0.88)), 1.2)
                                             for x in range(int(-sw), int(sw), 18)])
                    c.poly(catmull([(-neck_w - 6, sh - 6), (neck_w + 8, sh - 6), (neck_w * 0.9, sh + 40 * q), (2, sh + 58 * q),
                                    (-neck_w * 0.9, sh + 40 * q)], True, 6), skin, INK, 1.5)
                elif o == "jhabla":
                    # baby smock: round neck with a frill, trim at the hem
                    c.poly(catmull([(-neck_w - 2, sh - 4), (neck_w + 4, sh - 4), (neck_w * 0.6, sh + 18 * q),
                                    (-neck_w * 0.6, sh + 18 * q)], True, 4), skin, INK, 1.2)
                    c.line(catmull([(-neck_w - 6, sh - 2), (0, sh + 22 * q), (neck_w + 8, sh - 2)], False, 6), rgba(acc), 4)
                    c.clipped(sp, lambda l: l.poly([(-400, ln - 14), (400, ln - 14), (400, ln + 10), (-400, ln + 10)], acc, None, 0))
                    for k in range(-2, 3):
                        c.circle(k * hw * 0.45, ln - 7, 3.0, light(acc, 0.6), None, 0)
                elif o == "dhoti":
                    # vest / fatua: round neck, short; or bare chest for an old man without a top colour
                    c.poly(catmull([(-neck_w - 2, sh - 4), (neck_w + 4, sh - 4), (neck_w * 0.5, sh + 22), (-neck_w * 0.5, sh + 22)],
                                   True, 4), skin, INK, 1.4)
                    c.line([(1, sh + 22), (1, sh + 80)], shade(tcol, 0.6), 1.2)
            if "janeu" in self.extras:
                c.line(catmull([(-sw + 30, sh + 4), (-10, wy - 30), (ww, hy - 10)], False, 6), rgba((250, 248, 236)), 2.6)
        # 👔 the neck comes OUT of the dress: where it passes the top edge of the cloth there is skin, not the straight
        # ink line of that edge (it lay across the throat like a bar). A dress that is closed at the throat (kurta …)
        # gets a shallow round collar line under it instead.
        if not self.ghost and self.base != "monkey":
            c.poly([(-neck_w + 2.2, sh - 13), (neck_w + 1.8, sh - 13), (neck_w + 3.6, sh - 3), (neck_w * 0.62, sh + 5), (1, sh + 8),
                    (-neck_w * 0.62, sh + 5), (-neck_w + 0.4, sh - 3)], skin, None, 0)
            if o in ("kurta", "salwar", "royal"):
                c.line(catmull([(-neck_w - 1.5, sh - 6), (-neck_w * 0.62, sh + 5), (1, sh + 9), (neck_w * 0.62, sh + 5), (neck_w + 4.5, sh - 5)], False, 6), INK, 1.6)
        if self.wear == "rags":
            # patches sewn on with big stitches, and threads hanging from the worn hem
            rnd = random.Random(sum(ord(ch) for ch in (self.spec.get("name") or self.base)) + 7)
            spots = [(-ww * 0.45, sh + 70 * q, 0.9), (ww * 0.3, wy - 40, 0.8), (-hw * 0.5, hy + 70, 1.1), (hw * 0.35, hy + 170, 1.0),
                     (-hw * 0.1, hy + 280, 0.9)]
            tones = [shade(self.top, 0.72), light(self.bottom, 0.25), shade(self.bottom, 0.7), light(self.top, 0.2), shade(self.accent, 0.8)]
            for k, (px, py, ps) in enumerate(spots):
                if py > -40:
                    continue
                w_, h_ = 34 * ps + rnd.uniform(0, 12), 28 * ps + rnd.uniform(0, 12)
                quad = [(px - w_ / 2 + rnd.uniform(-5, 5), py - h_ / 2), (px + w_ / 2, py - h_ / 2 + rnd.uniform(-6, 6)),
                        (px + w_ / 2 + rnd.uniform(-5, 5), py + h_ / 2), (px - w_ / 2, py + h_ / 2 + rnd.uniform(-6, 6))]
                c.poly(quad, tones[k % len(tones)], INK, 1.2)
                for (ax, ay), (bx, by) in zip(quad, quad[1:] + quad[:1]):       # stitches along every side
                    for t in (0.25, 0.5, 0.75):
                        mx, my = ax + (bx - ax) * t, ay + (by - ay) * t
                        c.line([(mx - 3, my - 3), (mx + 3, my + 3)], rgba((60, 50, 44)), 1.2)
            if o == "saree":
                for k in range(9):
                    x = -hw * 1.1 + k * hw * 0.27 + rnd.uniform(-8, 8)
                    c.line([(x, -10), (x + rnd.uniform(-5, 5), 4 + rnd.uniform(0, 10))], rgba(shade(self.bottom, 0.7)), 1.4)
        # accessories on the body
        ex = self.extras
        if "necklace" in ex or (self.female and o == "saree" and not self.old and self.wear not in ("plainsaree", "rags")):
            for k, r in enumerate((52, 70, 90)):
                if self.child and k > 0:
                    break
                pts = bezier((-neck_w - 6 - k * 4, sh - 2), (-neck_w * 0.6, sh + r * 0.9), (neck_w * 0.8, sh + r * 0.9),
                             (neck_w + 8 + k * 4, sh - 2), 30)
                for (x, y) in pts[1:-1]:
                    c.circle(x, y, 3.4 if k == 0 else 2.8, GOLD, (120, 70, 10, 255), 0.5)
            if not self.child:
                c.poly(catmull([(-2, sh + 50), (6, sh + 46), (12, sh + 56), (5, sh + 70)], True, 4), GOLD, INK, 0.8)
        if "gamchha" in ex:
            g = catmull([(-sw + 6, sh + 6), (-sw + 30, sh - 12), (-neck_w, sh - 10), (-sw * 0.2, sh + 40), (-sw * 0.5, sh + 140),
                         (-sw * 0.8, sh + 140), (-sw + 4, sh + 50)], True, 8)
            c.poly(g, (226, 70, 60), INK, 1.8)
            c.clipped(g, lambda l: [l.line([(-400, y), (400, y)], rgba((250, 240, 230)), 3) for y in range(int(sh), int(sh + 150), 16)])
        if "shawl" in ex:
            # a folded cloth round the neck, its two ends hanging down the chest (like the reference's uttariya) -
            # it used to be one wide bib across the whole chest
            col = shade(self.accent, 0.95)
            for sgn in (-1, 1):
                strip = catmull([(sgn * (sw - 8), sh - 2), (sgn * neck_w * 0.9, sh - 14), (sgn * sw * 0.26, sh + 60),
                                 (sgn * sw * 0.30, sh + 190), (sgn * sw * 0.70, sh + 190), (sgn * sw * 0.74, sh + 70)], True, 8)
                c.poly(strip, col, INK, 1.8)
                c.line([(sgn * sw * 0.34, sh + 172), (sgn * sw * 0.66, sh + 172)], rgba(light(col, 0.5)), 3)
        if "bag" in ex:
            c.line([(-sw + 20, sh), (hw * 0.9, hy - 20)], rgba((110, 70, 40)), 5)
            c.poly(catmull([(hw * 0.6, hy - 40), (hw * 1.3, hy - 40), (hw * 1.25, hy + 40), (hw * 0.65, hy + 40)], True, 4),
                   (150, 100, 55), INK, 1.6)
        self.add("torso", c, (0, self.hip_y), None, (0, self.hip_y), 2)

    def _lungi_front(self, c, wy, hy, hw, bot, left_shadow, cel):
        """lungi: a checked tube of cloth from the waist to just above the ankles, rolled and tucked at the waist.
        The part below the hips is a separate "skirt" sprite (hidden when sitting: the folded lap shows instead)."""
        hem = -34
        dark = shade(bot, 0.7)
        lite = light(bot, 0.3)

        def checks(l):
            for x in range(-300, 300, 34):
                l.line([(x, wy - 40), (x, 40)], rgba(dark, 150), 5)
                l.line([(x + 12, wy - 40), (x + 12, 40)], rgba(lite, 120), 1.6)
            for y in range(int(wy), 40, 34):
                l.line([(-400, y), (400, y)], rgba(dark, 150), 5)
                l.line([(-400, y + 12), (400, y + 12)], rgba(lite, 120), 1.6)

        def tube_on(cv, top_only):
            tube = catmull([(-hw * 1.0, wy + 6), (hw * 1.02, wy + 6), (hw * 1.08, hy + 30), (hw * 1.14, hem - 40), (hw * 1.16, hem),
                            (-hw * 1.12, hem), (-hw * 1.1, hem - 40), (-hw * 1.04, hy + 30)], True, 8)
            if top_only:
                # the same cloth down to just below the hips, outlined on the sides only (it joins the skirt seamlessly)
                side = catmull([(-hw * 1.05, hy + 60), (-hw * 1.04, hy + 30), (-hw * 1.0, wy + 6), (hw * 1.02, wy + 6), (hw * 1.08, hy + 30),
                                (hw * 1.09, hy + 60)], False, 8)
                cv.poly(side, bot, None, 0)
                cv.clipped(side, checks)
                cv.clipped(side, lambda l: l.poly(catmull(left_shadow, True, 6), shade(bot, 0.8), None, 0))
                cv.line(side, INK, 2.2)
                return
            cv.poly(tube, bot, INK, 2.2)
            cv.clipped(tube, checks)
            cv.clipped(tube, lambda l: l.poly(catmull(left_shadow, True, 6), shade(bot, 0.8), None, 0))
            # a darker border band at the hem
            cv.clipped(tube, lambda l: l.poly([(-400, hem - 22), (400, hem - 22), (400, 40), (-400, 40)], shade(bot, 0.6), None, 0))
            # long folds where the cloth overlaps in front
            for k, x in enumerate((hw * 0.15, hw * 0.4)):
                cv.line(catmull([(x, wy + 40), (x + 6, hy + 160), (x + 14 + k * 6, hem - 4)], False, 6), shade(bot, 0.5), 1.4)

        sk = self.canvas((-hw - 220, wy - 60, hw + 220, 40))
        tube_on(sk, False)
        self.add("skirt", sk, (0, hy), None, (0, hy), 1)
        tube_on(c, True)
        # rolled waist band with the tuck knot
        roll = catmull([(-hw * 1.04, wy - 2), (hw * 1.06, wy - 2), (hw * 1.08, wy + 24), (-hw * 1.06, wy + 24)], True, 4)
        c.poly(roll, shade(bot, 0.85), INK, 1.8)
        c.poly(catmull([(hw * 0.05, wy + 4), (hw * 0.4, wy + 2), (hw * 0.3, wy + 46), (hw * 0.12, wy + 40)], True, 5),
               shade(bot, 0.78), INK, 1.4)

    def _wheel(self):
        """a round steering wheel held in front of the body (both hands grip the rim)"""
        if not self.wheel:
            return
        cx, cy, r = self.wheel
        c = self.canvas((cx - r * 1.3, cy - r * 1.3, cx + r * 1.3, cy + r * 1.3))
        rim = (36, 34, 38)
        ring_o = ellipse_pts(cx, cy, r, r, 64)
        ring_i = ellipse_pts(cx, cy, r * 0.82, r * 0.82, 64)
        c.poly(ring_o, rim, INK, 2.0)
        # cut the hole: draw the inner disc transparent
        c.d.polygon(c.P(ring_i), fill=(0, 0, 0, 0))
        c.poly(ring_i, None, INK, 1.6)
        c.brush(catmull([(cx - r * 0.66, cy - r * 0.6), (cx, cy - r * 0.92), (cx + r * 0.66, cy - r * 0.6)], False, 8), 1.0, 1.0, 3.0,
                (110, 110, 118))
        for a in (math.pi * 0.5, math.pi * 1.15, math.pi * 1.85):
            x1, y1 = cx + math.cos(a) * r * 0.84, cy + math.sin(a) * r * 0.84
            ang = a + math.pi / 2
            w = r * 0.07
            c.poly([(cx + math.cos(ang) * w, cy + math.sin(ang) * w), (x1 + math.cos(ang) * w, y1 + math.sin(ang) * w),
                    (x1 - math.cos(ang) * w, y1 - math.sin(ang) * w), (cx - math.cos(ang) * w, cy - math.sin(ang) * w)],
                   (70, 70, 76), INK, 1.4)
        c.circle(cx, cy, r * 0.22, (60, 60, 66), INK, 1.8)
        c.circle(cx, cy, r * 0.1, (180, 40, 40), INK, 1.0)
        self.add("wheel", c, (0, self.hip_y), "torso", (0, self.hip_y), 3)

    # ------------------------------------------------------------------ folded legs for sitting
    def _lap(self):
        hw, L = self.hw, self.leg_len
        o = self.outfit
        if self.base == "baby" and o in ("jhabla", "shorts", "none", "loincloth", "frock", "shirt"):
            # a baby sits with chubby legs spread forward, soles of the feet towards us
            c = self.canvas((-hw * 2.6, -60, hw * 2.6, L * 0.6))
            skin = self.skin
            for sx in (-1, 1):
                leg = catmull([(sx * hw * 0.2, -20), (sx * hw * 1.2, -18), (sx * hw * 1.95, L * 0.22), (sx * hw * 1.9, L * 0.4),
                               (sx * hw * 1.3, L * 0.42), (sx * hw * 0.3, L * 0.26)], True, 8)
                c.poly(leg, skin, INK, 2.0)
                c.clipped(leg, lambda l, sx=sx: l.poly([(-hw * 3, L * 0.25), (hw * 3, L * 0.25), (hw * 3, L), (-hw * 3, L)],
                                                       shade(skin, 0.82), None, 0))
                c.line(catmull([(sx * hw * 1.0, L * 0.02), (sx * hw * 1.15, L * 0.14), (sx * hw * 1.05, L * 0.26)], False, 5),
                       shade(skin, 0.6), 1.2)
                # sole + toes
                c.ellipse(sx * hw * 1.95, L * 0.36, hw * 0.34, L * 0.15, light(skin, 0.15), INK, 1.6, rot=sx * 0.3)
                for k in range(4):
                    c.circle(sx * hw * (1.75 + k * 0.13), L * 0.22 - k * 2 + (3 if k == 0 else 0), hw * 0.07, light(skin, 0.15), INK, 0.7)
            bot = self.bottom if o in ("jhabla", "shorts", "shirt") else (self.top if o == "frock" else skin)
            nap = catmull([(-hw * 0.95, -30), (hw * 0.95, -30), (hw * 0.75, L * 0.16), (0, L * 0.24), (-hw * 0.75, L * 0.16)], True, 6)
            c.poly(nap, bot, INK, 2.0)
            c.clipped(nap, lambda l: l.poly([(-hw * 3, -80), (-hw * 0.3, -80), (-hw * 0.3, L), (-hw * 3, L)], shade(bot, 0.85), None, 0))
            self.add("lap", c, (0, 0), None, (0, self.hip_y), 2)
            return
        # Sitting cross-legged on the ground, seen from the front: the two knees stand out wide to the sides, the
        # thighs come forward from the hips, the shins cross in front and a foot shows under each knee. (It used to
        # be one small flat cushion of cloth: the body went down and the legs were simply gone - the person looked
        # sunk into a hole.) The size comes from the hips and shoulders, not from the leg length: the comic look's
        # short legs still fold into a full-size lap.
        W = max(hw * 2.25, self.sw * 1.45)             # half the width, knee to knee
        Hh = W * 0.50                                  # from the hips down to the ground
        self.lap_h = Hh
        c = self.canvas((-W - 30, -70, W + 30, Hh + 24))
        cloth = self.bottom if o in ("saree", "royal", "robe", "dhoti", "kurta", "salwar", "shirt", "uniform", "lungi", "vest") else \
            (self.top if o == "frock" else self.skin)
        bare_feet = self.skin
        lap = catmull([(-hw * 0.95, -30), (hw * 0.95, -30), (W * 0.74, -12), (W, Hh * 0.36), (W * 0.93, Hh * 0.80),
                       (W * 0.46, Hh), (0, Hh * 0.93), (-W * 0.46, Hh), (-W * 0.93, Hh * 0.80), (-W, Hh * 0.36),
                       (-W * 0.74, -12)], True, 8)
        # a soft shadow on the ground under the folded legs: the body rests ON the ground
        c.ellipse(0, Hh * 0.97, W * 1.04, Hh * 0.16, (0, 0, 0, 46), None, 0)
        c.poly(lap, cloth, INK, 2.2)
        dark = shade(cloth, 0.8)
        if not getattr(self, "flat_look", LOOK == "comic"):
            c.clipped(lap, lambda l: l.poly([(-W * 2, -80), (-W * 0.35, -80), (-W * 0.5, Hh * 1.2), (-W * 2, Hh * 1.2)], dark, None, 0))
        # under each knee the cloth is in shadow (the thigh is above the shin)
        c.clipped(lap, lambda l: [l.poly(catmull([(sx * W * 1.1, Hh * 0.62), (sx * W * 0.45, Hh * 0.72), (sx * W * 0.1, Hh * 1.1),
                                                  (sx * W * 1.1, Hh * 1.1)], True, 6), shade(cloth, 0.72), None, 0) for sx in (-1, 1)])
        if o in ("saree", "royal"):
            c.clipped(lap, lambda l: l.poly([(-W * 2, Hh * 0.84), (W * 2, Hh * 0.84), (W * 2, Hh * 1.3), (-W * 2, Hh * 1.3)], self.accent, None, 0))
        if o == "lungi":
            dk, lt = shade(cloth, 0.7), light(cloth, 0.3)

            def checks(l):
                for x in range(int(-W * 1.2), int(W * 1.2), 34):
                    l.line([(x, -80), (x, Hh * 1.2)], rgba(dk, 150), 5)
                    l.line([(x + 12, -80), (x + 12, Hh * 1.2)], rgba(lt, 120), 1.6)
                for y in range(-60, int(Hh * 1.2), 30):
                    l.line([(-W * 1.2, y), (W * 1.2, y)], rgba(dk, 150), 5)
            c.clipped(lap, checks)
        fold = mix(INK[:3], cloth, 0.25)
        covered = o in ("saree", "royal", "robe", "lungi", "dhoti", "frock")
        self.knee = (W * 0.74, self.hip_y + Hh * 0.30 - self._hu(self.aw) * 0.5)
        # … and the other places a seated person's hands rest (right side; the grip of the hand):
        self.lap_rest = (hw * 0.28, self.hip_y + Hh * 0.42 - self._hu(self.aw) * 0.5)       # in the lap, one over the other
        self.ground_rest = (W * 1.04, self.hip_y + Hh * 0.92 - self._hu(self.aw) * 0.9)     # on the ground beside the knee   # the grip of a hand that lies on the knee (right side)
        if covered:
            # a long cloth lies over the folded legs: their shape shows as folds
            for sx in (-1, 1):
                # the thigh: from the hip out to the knee; the shin: from the knee across to the other side
                c.brush(catmull([(sx * hw * 0.35, -4), (sx * W * 0.55, Hh * 0.20), (sx * W * 0.86, Hh * 0.56)], False, 8), 1.2, 2.4, 2.0, fold)
                c.brush(catmull([(sx * W * 0.86, Hh * 0.60), (sx * W * 0.30, Hh * 0.66), (-sx * W * 0.20, Hh * 0.80)], False, 8), 2.4, 1.0, 2.0, fold)
                # the round of the knee
                c.brush(catmull([(sx * W * 0.80, Hh * 0.12), (sx * W * 0.97, Hh * 0.36), (sx * W * 0.90, Hh * 0.62)], False, 6), 0.8, 0.8, 1.6,
                        mix(INK[:3], cloth, 0.45))
            # the feet come out from under the cloth, each in front of the other knee
            for sx in (-1, 1):
                self._lying_foot(c, sx * W * 0.12, Hh * 0.84, sx, W * 0.38, Hh * 0.34, bare_feet)
        else:
            # trousers, shorts, bare legs: the two legs are drawn as legs. The thighs come forward from the hips to
            # the knees at the sides; the shins lie on the ground from each knee across to the other side, one in
            # front of the other, and each foot shows beyond the other shin. (One flat cushion of cloth with two
            # small feet stuck to its front edge did not read as a person's legs at all.)
            c2 = self.canvas((-W - 30, -70, W + 30, Hh + 24))
            c2.ellipse(0, Hh * 0.97, W * 1.04, Hh * 0.16, (0, 0, 0, 46), None, 0)
            trousers = o in ("kurta", "salwar", "shirt", "uniform", "vest")
            thigh_col = self.bottom if (trousers or o in ("shorts", "jhabla")) else self.skin
            shin_col = self.bottom if trousers else self.skin
            # the seat between the thighs
            c2.poly(catmull([(-hw * 1.05, -30), (hw * 1.05, -30), (hw * 1.1, Hh * 0.5), (0, Hh * 0.72), (-hw * 1.1, Hh * 0.5)], True, 6),
                    thigh_col, INK, 2.0)
            for sx in (-1, 1):
                thigh = _limb([(sx * hw * 0.2, -Hh * 0.02), (sx * W * 0.48, Hh * 0.16), (sx * W * 0.8, Hh * 0.56)], Hh * 0.34, Hh * 0.27)
                c2.poly(thigh, thigh_col, INK, 2.0)
                c2.clipped(thigh, lambda l, sx=sx: l.poly(catmull([(sx * W * 0.1, Hh * 0.5), (sx * W * 0.5, Hh * 0.42), (sx * W * 1.1, Hh * 0.75),
                                                                  (sx * W * 1.1, Hh * 1.2), (sx * W * 0.1, Hh * 1.2)], True, 5), shade(thigh_col, 0.8), None, 0))
            # (the join of thighs and seat: one colour, no line)
            c2.poly(catmull([(-hw * 0.9, -24), (hw * 0.9, -24), (hw * 0.95, Hh * 0.4), (0, Hh * 0.5), (-hw * 0.95, Hh * 0.4)], True, 6),
                    thigh_col, None, 0)
            for sx in (1, -1):                      # (the left shin lies in front of the right one)
                kx, ky = sx * W * 0.8, Hh * 0.6
                ax, ay = -sx * W * 0.22, Hh * 0.8
                # the foot of this leg, beyond the ankle, toes toward the other knee: the front leg's foot lies in
                # front of the other knee; the back leg's foot shows under the front leg's knee
                if sx == -1:
                    self._lying_foot(c2, ax, ay + Hh * 0.02, -sx, W * 0.38, Hh * 0.34, self.skin)
                shin = _limb([(kx, ky), (sx * W * 0.3, Hh * 0.74), (ax, ay)], Hh * 0.25, Hh * 0.15)
                c2.poly(shin, shin_col, INK, 2.0)
                c2.clipped(shin, lambda l, sx=sx: l.poly([(-W * 2, Hh * 0.84), (W * 2, Hh * 0.84), (W * 2, Hh * 1.4), (-W * 2, Hh * 1.4)],
                                                          shade(shin_col, 0.82), None, 0))
                if trousers:                        # the trouser's hem at the ankle
                    c2.line([(ax + sx * W * 0.03, ay - Hh * 0.15), (ax + sx * W * 0.05, ay + Hh * 0.15)], shade(shin_col, 0.5), 1.6)
                # the knee: the round where thigh and shin meet (no line between them on the inside)
                c2.circle(kx, ky - Hh * 0.02, Hh * 0.27, thigh_col, None, 0)
                c2.line([(kx + sx * Hh * 0.27 * math.cos(q), ky - Hh * 0.02 + Hh * 0.27 * math.sin(q)) for q in
                         [-1.25 + i * 2.6 / 12 for i in range(13)]], INK, 2.0)
                c2.line(catmull([(kx - sx * Hh * 0.2, ky + Hh * 0.02), (kx - sx * Hh * 0.05, ky + Hh * 0.1), (kx + sx * Hh * 0.12, ky + Hh * 0.08)],
                                False, 5), shade(thigh_col, 0.6), 1.3)
            self._lying_foot(c2, -W * 0.42, Hh * 0.9, -1, W * 0.36, Hh * 0.3, self.skin)
            c = c2
        self.add("lap", c, (0, 0), None, (0, self.hip_y), 2)

    def _lying_foot(self, c, ax, ay, d, fl, fh, skin):
        """a bare foot lying on the ground, seen from the front of a seated person: heel at (ax, ay), toes toward
        d (+1 right / -1 left); the sole is turned half up, so its paler skin and all five toes show"""
        sole = light(skin, 0.14)
        foot = catmull([(ax - d * fl * 0.05, ay), (ax + d * fl * 0.1, ay - fh * 0.36), (ax + d * fl * 0.5, ay - fh * 0.44),
                        (ax + d * fl * 0.8, ay - fh * 0.5), (ax + d * fl * 0.9, ay - fh * 0.05), (ax + d * fl * 0.8, ay + fh * 0.44),
                        (ax + d * fl * 0.45, ay + fh * 0.36), (ax + d * fl * 0.1, ay + fh * 0.34)], True, 6)
        # the toes: the big toe at the top, each next one smaller and a little further back
        for i in range(4, -1, -1):
            r = fh * (0.2 if i == 0 else 0.15 - i * 0.01)
            tx = ax + d * fl * (0.97 - i * 0.03)
            ty = ay - fh * 0.42 + i * fh * 0.215 + (0 if i else -fh * 0.03)
            c.ellipse(tx, ty, r * 1.3, r, sole, INK, 1.2)
        c.poly(foot, sole, INK, 1.8)
        # the top of the foot (the skin's own colour) along the upper edge; the arch; the ball of the foot
        c.clipped(foot, lambda l: l.poly(catmull([(ax - d * fl * 0.2, ay - fh), (ax + d * fl * 1.1, ay - fh), (ax + d * fl * 1.1, ay - fh * 0.3),
                                                  (ax + d * fl * 0.5, ay - fh * 0.14), (ax - d * fl * 0.2, ay - fh * 0.2)], True, 5), skin, None, 0))
        c.line(catmull([(ax + d * fl * 0.2, ay + fh * 0.1), (ax + d * fl * 0.45, ay - fh * 0.02), (ax + d * fl * 0.68, ay + fh * 0.1)], False, 5),
               shade(skin, 0.66), 1.0)
    # ------------------------------------------------------------------ feet
    def footwear(self):
        """what this person wears on the feet (India around 1960): "bare" | "chappal" (open sandal, the toes show) |
        "shoe" (closed) | "juti" (the embroidered slipper with a turned-up toe)"""
        o = self.outfit
        if "shoes" in self.extras or o == "uniform":
            return "shoe"
        if "barefoot" in self.extras or self.little or o in ("saree", "robe", "loincloth", "none", "jhabla") or self.ghost:
            return "bare"
        if o == "royal":
            return "juti"
        return "chappal"

    def _front_foot(self, c, lw, L, out):
        """a foot seen from the front, as it is when a person faces us: the toes toward the viewer and turned a
        little outward (out = -1 left foot / +1 right foot), the big toe on the inside, five toes, or the footwear
        over them. (Both feet used to be one brown wedge pointing to the right - a side view stuck on a front view.)"""
        skin = self.skin
        kind = self.footwear()
        o_ = out

        def P(x, y):
            return (o_ * x * lw, L + y * lw / 30.0)
        body = catmull([P(-0.62, -19), P(0.62, -19), P(1.08, -9), P(1.34, 0), P(1.0, 5), P(0.2, 6), P(-0.62, 5), P(-0.8, -2), P(-0.72, -10)], True, 6)
        toes = [(-0.5, 5.5, 0.25), (-0.02, 6.5, 0.19), (0.36, 6.0, 0.175), (0.7, 5.0, 0.16), (1.02, 3.2, 0.145)]   # big toe … little toe
        if kind in ("shoe", "juti"):
            col = (38, 34, 34) if kind == "shoe" else (mix(self.accent, (150, 40, 40), 0.5) if self.accent else (150, 40, 40))
            if kind == "shoe" and self.outfit != "uniform":
                col = (96, 56, 32)
            shoe = catmull([P(-0.7, -19), P(0.7, -19), P(1.2, -9), P(1.46, 1), P(1.2, 9), P(0.3, 12), P(-0.6, 10), P(-0.9, 1), P(-0.8, -10)], True, 6)
            if kind == "juti":
                shoe = catmull([P(-0.7, -19), P(0.7, -19), P(1.2, -9), P(1.42, 1), P(1.1, 8), P(0.45, 11), P(0.2, 17), P(-0.05, 11),
                                P(-0.6, 9), P(-0.9, 1), P(-0.8, -10)], True, 6)
            c.poly(shoe, col, INK, 1.8)
            # the sole's edge along the front, the opening at the ankle, a shine on the toe cap
            c.clipped(shoe, lambda l: l.poly([P(-2, 7.5), P(2.5, 7.5), P(2.5, 30), P(-2, 30)], shade(col, 0.55), None, 0))
            c.line(catmull([P(-0.6, -14), P(0, -10), P(0.6, -14)], False, 5), shade(col, 0.5), 1.4)
            c.line(catmull([P(0.0, 1), P(0.45, 2.5), P(0.9, 0.5)], False, 5), rgba(light(col, 0.45), 190), 1.6)
            if kind == "juti":
                c.line(catmull([P(-0.55, -4), P(0.2, 0), P(1.05, -5)], False, 5), rgba(GOLD), 2.0)
            return
        if kind == "chappal":
            # the sole shows as a rim all round the foot
            sole = catmull([P(-0.75, -12), P(0.75, -14), P(1.3, -8), P(1.56, 2), P(1.25, 10), P(0.25, 13.5), P(-0.7, 11.5), P(-0.98, 2)], True, 6)
            c.poly(sole, (98, 60, 36), INK, 1.6)
        for x, y, r in toes[::-1]:
            c.ellipse(o_ * x * lw, L + y * lw / 30.0, r * lw, r * lw * 0.9, skin, INK, 1.2)
            # the nail
            c.ellipse(o_ * x * lw, L + (y + 1.2) * lw / 30.0, r * lw * 0.5, r * lw * 0.34, light(skin, 0.28), None, 0)
        c.poly(body, skin, INK, 1.8)
        c.poly([P(-0.6, 0), P(1.0, -1), P(0.95, 4), P(-0.55, 4.5)], skin, None, 0)       # (no ink line between foot and toes)
        c.clipped(body, lambda l: l.poly([P(-o_ * 3, -30), P(-o_ * 0.3, -30), P(-o_ * 0.25, 20), P(-o_ * 3, 20)], shade(skin, 0.84), None, 0))
        # the ankle bones
        c.line(catmull([P(-0.66, -15), P(-0.76, -12), P(-0.68, -9)], False, 4), shade(skin, 0.6), 1.0)
        c.line(catmull([P(0.64, -16), P(0.76, -13), P(0.68, -10)], False, 4), shade(skin, 0.6), 1.0)
        if kind == "chappal":
            strap = (70, 40, 24)
            c.line(catmull([P(-0.24, 5), P(-0.5, -1), P(-0.8, -5)], False, 5), rgba(strap), max(2.4, lw * 0.13))
            c.line(catmull([P(-0.24, 5), P(0.45, -1), P(1.24, -5)], False, 5), rgba(strap), max(2.4, lw * 0.13))
        elif self.female and not self.child and not self.old and self.outfit == "saree":
            # alta: the red line a married woman paints round the edge of her feet
            c.line(catmull([P(-0.8, -3), P(-0.66, 4.5), P(0.2, 6.5), P(1.0, 5.2), P(1.34, 0)], False, 6), rgba((196, 26, 40)), 2.2)
    # ------------------------------------------------------------------ legs
    def _legs(self):
        o = self.outfit
        hy = self.hip_y
        L = self.leg_len
        skin = self.skin
        for side, z in (("L", 1), ("R", 1)):
            hx, _ = self.hips[side]
            c = self.canvas((-120, -40, 140, L + 60))
            lw = 30 if not self.child else 22
            if self.base in ("fatman", "fatwoman"):
                lw *= 1.6           # (thick legs under the big belly: at 1.3 they looked like sticks)
            if self.base == "baby":
                lw = 24
            if getattr(self, "stubby", False):
                lw *= 1.25          # caricature: short, chunky legs with big feet
            # foot (pointing right), slipper
            foot = catmull([(-lw * 0.8, L - 14), (lw * 0.4, L - 22), (lw * 1.9, L - 10), (lw * 2.1, L + 2), (-lw * 0.9, L + 2)], True, 6)
            if self.little:
                foot = catmull([(-lw * 0.8, L - 18), (lw * 0.5, L - 24), (lw * 1.5, L - 10), (lw * 1.5, L + 2), (-lw * 0.9, L + 2)], True, 6)
            leg = catmull([(-lw, 0), (lw, 0), (lw * 0.92, L * 0.5), (lw * 0.7, L - 14), (-lw * 0.7, L - 14), (-lw * 0.85, L * 0.5)], True, 6)
            if self.base == "baby":
                # chubby baby legs: round thighs, a crease at the knee
                leg = catmull([(-lw * 1.1, 0), (lw * 1.15, 0), (lw * 1.2, L * 0.35), (lw * 0.95, L * 0.55), (lw * 0.85, L - 14),
                               (-lw * 0.8, L - 14), (-lw * 0.95, L * 0.55), (-lw * 1.15, L * 0.35)], True, 6)
            covered = o in ("saree", "royal", "robe", "lungi")
            trousers = o in ("kurta", "salwar", "shirt", "uniform", "vest")
            if self.ghost:
                # ghosts float: no feet, the clothes fade into a wisp
                c.poly(catmull([(-lw, 0), (lw, 0), (lw * 0.7, L * 0.6), (0, L * 0.8), (-lw * 0.7, L * 0.6)], True, 6),
                       self.bottom, None, 0)
            else:
                pcol = self.bottom if trousers else skin
                c.poly(leg, pcol, INK, 2.0)
                c.clipped(leg, lambda l: l.poly([(-200, -50), (-lw * 0.3, -50), (-lw * 0.2, L), (-200, L)], shade(pcol, 0.8), None, 0))
                if o == "dhoti":
                    cloth = catmull([(-lw * 1.7, 0), (lw * 1.7, 0), (lw * 1.6, L * 0.72), (-lw * 1.5, L * 0.76)], True, 6)
                    c.poly(cloth, self.bottom, INK, 2.0)
                    c.line(catmull([(0, 30), (lw * 0.4, L * 0.4), (-lw * 0.2, L * 0.7)], False, 6), shade(self.bottom, 0.7), 1.2)
                if o in ("shorts", "uniform") and not trousers:
                    pass
                if o in ("shorts",):
                    shorts = catmull([(-lw * 1.4, 0), (lw * 1.4, 0), (lw * 1.4, L * 0.38), (-lw * 1.3, L * 0.38)], True, 4)
                    c.poly(shorts, self.bottom, INK, 2.0)
                if o == "uniform":
                    c.poly(catmull([(-lw * 1.4, 0), (lw * 1.4, 0), (lw * 1.4, L * 0.4), (-lw * 1.3, L * 0.4)], True, 4),
                           self.bottom, INK, 2.0)
                    c.poly([(-lw * 0.75, L * 0.8), (lw * 0.75, L * 0.8), (lw * 0.72, L - 14), (-lw * 0.72, L - 14)], (250, 250, 250), INK, 1.4)
                if o == "jhabla":
                    # nappy / small pants peeking under the smock
                    c.poly(catmull([(-lw * 1.5, -6), (lw * 1.5, -6), (lw * 1.45, L * 0.22), (-lw * 1.3, L * 0.24)], True, 4),
                           self.bottom, INK, 1.8)
                if self.base == "baby":
                    c.line(catmull([(-lw * 0.6, L * 0.52), (0, L * 0.56), (lw * 0.6, L * 0.52)], False, 5), shade(skin, 0.6), 1.2)
                self._front_foot(c, lw, L, -1 if side == "L" else 1)
            self.add("leg_" + side, c, (0, 0), None, (hx, hy), z)

    def seat_legs(self):
        """🪑 The legs of somebody sitting ON a seat (a chair, a bench, the edge of a bed), seen from the front: the
        thighs come toward the viewer - short on the picture, ending in the round knees - the shins go straight down
        from the knees, the feet stand on the ground. Three parts, made the first time they are needed (the renderer
        asks): "sitlap" (the hips between the thighs; for a saree / lungi / robe / dhoti / frock the cloth that
        hangs from the knees), "sitleg_L", "sitleg_R". seat_h = from the hips down to the ground in this drawing,
        seat_knee = where a hand rests on the right knee, seat_order = the order to draw them in.
        Returns False for a body that has no such legs (a baby, a monkey, a ghost)."""
        if "sitlap" in self.parts:
            return True
        if self.base in ("baby", "monkey") or self.ghost or "leg_L" not in self.parts:
            return False
        o, L, hw, hy = self.outfit, self.leg_len, self.hw, self.hip_y
        skin = self.skin
        lw = 30 if not self.child else 22
        if self.base in ("fatman", "fatwoman"):
            lw *= 1.6
        if getattr(self, "stubby", False):
            lw *= 1.25
        Hs = 0.60 * L                    # hips -> ground
        Kd = 0.17 * L                    # hips -> knees, as the picture shows the thighs (seen from a little above)
        trousers = o in ("kurta", "salwar", "shirt", "uniform", "vest")
        long_cloth = o in ("saree", "royal", "robe", "lungi")
        cloth = self.bottom if (trousers or long_cloth or o in ("dhoti", "shorts")) else (self.top if o == "frock" else skin)
        hem = Hs - 26 if long_cloth else (Hs * 0.66 if o == "dhoti" else (Kd + (Hs - Kd) * 0.34 if o == "frock" else None))
        hx0 = max(abs(self.hips["L"][0]), abs(self.hips["R"][0]), 1.0)
        kx = max(lw * 1.5, hw * 0.8)      # (the knees a little apart, as a seated person's are)
        for side in ("L", "R"):
            hx = self.hips[side][0]
            c = self.canvas((-lw * 2.8 - 10, -60, lw * 2.8 + 10, Hs + 50))
            pcol = self.bottom if trousers else skin
            shin = catmull([(-lw * 0.95, Kd - lw * 0.2), (lw * 0.95, Kd - lw * 0.2), (lw * 0.84, Kd + (Hs - Kd) * 0.55), (lw * 0.7, Hs - 14),
                            (-lw * 0.7, Hs - 14), (-lw * 0.84, Kd + (Hs - Kd) * 0.55)], True, 6)
            c.poly(shin, pcol, INK, 2.0)
            c.clipped(shin, lambda l, pcol=pcol: l.poly([(-200, -80), (-lw * 0.3, -80), (-lw * 0.2, Hs + 40), (-200, Hs + 40)], shade(pcol, 0.8), None, 0))
            if o == "uniform":
                c.poly([(-lw * 0.75, Hs * 0.72), (lw * 0.75, Hs * 0.72), (lw * 0.72, Hs - 14), (-lw * 0.72, Hs - 14)], (250, 250, 250), INK, 1.4)
            self._front_foot(c, lw, Hs, -1 if side == "L" else 1)
            # the thigh, coming toward us: broad at the hip, the round knee at its end, a shadow under the knee
            tcol = self.bottom if (trousers or o in ("shorts", "uniform")) else skin
            thigh = catmull([(-lw * 1.22, -26), (lw * 1.22, -26), (lw * 1.34, Kd * 0.55), (lw * 1.14, Kd + lw * 0.5), (0, Kd + lw * 0.86),
                             (-lw * 1.14, Kd + lw * 0.5), (-lw * 1.34, Kd * 0.55)], True, 6)
            c.poly(thigh, tcol, INK, 2.0)
            c.clipped(thigh, lambda l, tcol=tcol: l.poly(catmull([(-lw * 2, Kd + lw * 0.1), (0, Kd + lw * 0.5), (lw * 2, Kd + lw * 0.1),
                                                                  (lw * 2, Kd + lw * 2), (-lw * 2, Kd + lw * 2)], True, 5), shade(tcol, 0.72), None, 0))
            # (the top of the thigh faces up: it catches the light - that is what tells it from the shin below it)
            c.clipped(thigh, lambda l, tcol=tcol: l.poly(catmull([(-lw * 0.75, -40), (lw * 0.75, -40), (lw * 0.82, Kd * 0.55), (0, Kd * 0.8),
                                                                  (-lw * 0.82, Kd * 0.55)], True, 5), light(tcol, 0.16), None, 0))
            c.line(catmull([(-lw * 1.14, Kd + lw * 0.5), (0, Kd + lw * 0.86), (lw * 1.14, Kd + lw * 0.5)], False, 5), INK, 2.2)
            self.add("sitleg_" + side, c, (0, 0), None, (hx / hx0 * kx, hy), 1)
        W = kx + lw * 1.7
        c = self.canvas((-W - 20, -70, W + 20, Hs + 30))
        if hem is None:
            # the hips between the two thighs (trousers, shorts, bare legs)
            lap = catmull([(-hw * 0.95, -30), (hw * 0.95, -30), (kx + lw * 1.0, -8), (kx + lw * 0.6, Kd * 0.55), (0, Kd * 0.8),
                           (-kx - lw * 0.6, Kd * 0.55), (-kx - lw * 1.0, -8)], True, 6)
            c.poly(lap, cloth, INK, 2.0)
            self.seat_order = ["sitlap", "sitleg_L", "sitleg_R"]
        else:
            # the cloth lies over the thighs and hangs from the knees: only the shins below its hem and the feet show
            lap = catmull([(-hw * 0.95, -30), (hw * 0.95, -30), (kx + lw * 1.5, Kd * 0.35), (kx + lw * 1.42, Kd + lw * 0.9),
                           (kx + lw * 1.2, hem), (0, hem + 7), (-kx - lw * 1.2, hem), (-kx - lw * 1.42, Kd + lw * 0.9),
                           (-kx - lw * 1.5, Kd * 0.35)], True, 6)
            c.poly(lap, cloth, INK, 2.2)
            dark = shade(cloth, 0.8)
            c.clipped(lap, lambda l: l.poly([(-W * 2, -80), (-kx - lw * 0.6, -80), (-kx - lw * 0.5, Hs * 1.2), (-W * 2, Hs * 1.2)], dark, None, 0))
            # the knees show through the cloth; between them it sags, and folds run down from each knee
            c.clipped(lap, lambda l: l.poly(catmull([(-kx * 0.4, Kd * 0.9), (0, Kd * 1.25), (kx * 0.4, Kd * 0.9), (kx * 0.34, hem + 20),
                                                     (-kx * 0.34, hem + 20)], True, 6), shade(cloth, 0.84), None, 0))
            fold = mix(INK[:3], cloth, 0.3)
            for sx in (-1, 1):
                c.line(catmull([(sx * (kx - lw * 0.9), Kd + lw * 0.5), (sx * kx, Kd + lw * 0.86), (sx * (kx + lw * 0.9), Kd + lw * 0.5)], False, 5), fold, 1.6)
                c.line(catmull([(sx * (kx - lw * 0.75), Kd + lw), (sx * (kx - lw * 0.65), (Kd + hem) / 2), (sx * (kx - lw * 0.8), hem - 6)], False, 5), fold, 1.3)
            if o in ("saree", "royal") and self.accent:
                c.clipped(lap, lambda l: l.poly([(-W * 2, hem - 16), (W * 2, hem - 16), (W * 2, hem + 40), (-W * 2, hem + 40)], self.accent, None, 0))
            self.seat_order = ["sitleg_L", "sitleg_R", "sitlap"]
        self.add("sitlap", c, (0, 0), None, (0, hy), 2)
        self.seat_h = Hs
        self.seat_knee = (kx, hy + Kd - self._hu(self.aw) * 0.5)
        self.seat_lap = (hw * 0.25, hy + Kd * 0.55 - self._hu(self.aw) * 0.5)
        return True

    def _vest(self, c, sp, col, neck_w, sh, wy, ln, sw, ww, hw, q, cel, left_shadow):
        """the sleeveless vest (koti / bandi) the reference's villagers wear over a T-shirt: two front panels open
        down the middle, deep armholes that show the T-shirt, a pocket on each side; the round T-shirt neck shows"""
        # round neck of the T-shirt
        c.poly(catmull([(-neck_w - 2, sh - 6), (neck_w + 4, sh - 6), (neck_w * 0.7, sh + 26 * q), (2, sh + 32 * q),
                        (-neck_w * 0.7, sh + 26 * q)], True, 6), self.skin, INK, 1.4)
        gap = neck_w * 0.55
        for s in (-1, 1):
            panel = catmull([(s * (neck_w + 2), sh - 8), (s * (sw - 34), sh - 2), (s * (sw - 16), sh + 46 * q),
                             (s * (sw - 18), sh + 100 * q), (s * ww * 1.0, wy), (s * hw * 1.04, ln + 4), (s * gap, ln + 4),
                             (s * gap, wy), (s * neck_w * 0.75, sh + 60 * q)], True, 8)
            if s < 0:
                c.poly(panel, col, INK, 2.0)
                cel(panel, col, left_shadow)
            else:
                c.poly(panel, col, INK, 2.0)
                c.clipped(panel, lambda l: l.poly([(sw * 0.75, sh - 40), (400, sh - 40), (400, ln + 40), (ww * 0.7, ln + 40)],
                                                  shade(col, 0.88), None, 0))
            # a welt pocket at the waist and a few stitches along the front edge
            px = s * (gap + (hw - gap) * 0.5)
            c.line([(px - 18, wy + 14), (px + 18, wy + 10)], shade(col, 0.55), 2.0)
            for k in range(3):
                y = sh + (70 + k * 70) * q
                c.circle(s * (gap + 7), y, 2.6, light(col, 0.35), INK, 0.5)

    # ------------------------------------------------------------------ arms (upper arm + forearm with hand)
    def _arms(self):
        o = self.outfit
        sleeve_col = {"saree": self.top, "frock": self.top, "robe": None, "loincloth": None, "none": None}.get(o, self.top)
        if o == "vest":
            sleeve_col = self.accent          # the T-shirt's half sleeve under the vest
        if o == "dhoti":
            sleeve_col = self.top
        if o in ("robe", "lungi"):
            sleeve_col = None
        long_sleeve = o in ("kurta", "salwar", "royal", "uniform") and not self.child
        up = self.arm_len * 0.48
        lo = self.arm_len * 0.52
        aw = self.aw
        skin = self.skin
        H = self.H
        held = self.extras & {"oar", "gun", "stick", "sword", "flute"}
        for side in ("L", "R"):
            # upper arm: hangs down from the shoulder (pivot 0,0), round elbow cap. The top follows the slope of the
            # shoulder (high on the outside, tucked in on the body side) - a round cap on top looked like a puffed
            # sleeve / a doll's ball joint
            out = -1 if side == "L" else 1
            # the top of the arm follows a sloping shoulder: high on the body side, rounding down on the outside
            # (high on the outside stuck up past the shoulder line like a shoulder pad)
            yl, yr = (14, -6) if out < 0 else (-6, 14)
            c = self.canvas((-90, -70, 90, up + 50))
            r = aw * 0.86
            arm = catmull([(-aw, yl), (-out * aw * 0.3, -8), (aw, yr), (aw * 0.93, up * 0.5), (r, up)], False, 6) + \
                [(r * math.cos(t), up + r * math.sin(t)) for t in [k * math.pi / 12 for k in range(13)]] + \
                catmull([(-r, up), (-aw * 0.9, up * 0.5), (-aw, yl)], False, 6)
            c.poly(arm, skin, INK, 2.0)
            if sleeve_col is not None:
                if o in ("saree",):
                    # small gathered puff sleeve like a blouse
                    puff = catmull([(-aw * 1.15, -24), (0, -36), (aw * 1.15, -24), (aw * 1.5, up * 0.22), (aw * 1.25, up * 0.42),
                                    (0, up * 0.38), (-aw * 1.25, up * 0.42), (-aw * 1.45, up * 0.22)], True, 8)
                    c.poly(puff, sleeve_col, INK, 2.0)
                    c.clipped(puff, lambda l: l.poly([(-200, -60), (-aw * 0.3, -60), (-aw * 0.5, up), (-200, up)],
                                                     shade(sleeve_col, 0.8), None, 0))
                    for x in (-aw * 0.55, 0, aw * 0.55):
                        c.line(catmull([(x * 0.6, -18), (x * 1.1, up * 0.15), (x * 1.2, up * 0.36)], False, 4), shade(sleeve_col, 0.65), 1.0)
                    c.line(catmull([(-aw * 1.22, up * 0.41), (0, up * 0.37), (aw * 1.22, up * 0.41)], False, 6), rgba(self.accent), 3)
                else:
                    # a fitted sleeve: follows the shoulder slope at the top, hugs the arm, opens a little at the end
                    # 👕 (2026-11-21, against reference1.mp4: "body and dress look robotic, the shoulder ends
                    # somewhere") the reference's shirts are ONE cloth: the shoulder runs on into a wide, loose half
                    # sleeve that the arm comes out of. Ours was a tight tube in a darker shade with a line round it -
                    # a box strapped to the shoulder. Now: the shirt's own colour, wide at the top so it covers the
                    # join with the body, flaring to a loose hem, a little longer; inked on its outer side and hem only.
                    sl = up + 6 if long_sleeve else up * 0.64
                    fl = 1.12 if long_sleeve else 1.42          # how far the hem stands off the arm
                    sleeve = catmull([(-aw * 1.22, yl - 3), (-out * aw * 0.3, -11), (aw * 1.22, yr - 3), (aw * (1.0 + fl) / 2 * 1.06, sl * 0.6),
                                      (aw * fl, sl), (-aw * fl, sl), (-aw * (1.0 + fl) / 2 * 1.06, sl * 0.6)], True, 6)
                    # inked only down the sides and along the hem: an outline across the top sat on the shoulder like
                    # the lid of a box (shoulder pads); the sleeve now continues the shirt
                    c.poly(sleeve, sleeve_col, None, 0)
                    mid = aw * (1.0 + fl) / 2 * 1.06
                    # (the outer side from the shoulder down; the body side only its lower half - above, the sleeve
                    # runs into the shirt with no line between them)
                    c.line(catmull([(out * aw * 1.22, (yr if out > 0 else yl) - 3), (out * mid, sl * 0.6), (out * aw * fl, sl)], False, 6), INK, 2.0)
                    c.line(catmull([(-out * mid, sl * 0.6), (-out * aw * fl, sl)], False, 4), INK, 2.0)
                    c.line(catmull([(-aw * fl, sl), (0, sl + 3), (aw * fl, sl)], False, 6), INK, 2.0)
                    # the dark of the sleeve's opening round the arm
                    c.line(catmull([(-aw * 0.86, sl - 3), (0, sl - 1), (aw * 0.86, sl - 3)], False, 5), rgba(shade(sleeve_col, 0.6), 200), 2.4)
                    # cel shadow on the side away from the light + one fold crease from the armpit
                    # (not in the flat comic look: on a white sleeve the strip was a grey box on the arm)
                    # (no darker strip down the sleeve: it made the sleeve a box of another colour. One soft fold
                    # from the armpit is all the reference draws.)
                    c.line(catmull([(-out * aw * 0.7, sl * 0.3), (-out * aw * 0.45, sl * 0.58), (-out * aw * 0.62, sl * 0.86)],
                                   False, 5), rgba(shade(sleeve_col, 0.7), 170), 1.1)
            self.add("uarm_" + side, c, (0, 0), "torso", self.shoulders[side], 3 if side == "L" else 3)
            # forearm + hand (pivot at the elbow); the right hand may hold a long thing -> a bigger canvas.
            # Besides the relaxed hand, an open palm (waving, explaining, clapping) and a pointing hand are drawn as
            # their own forearm pictures ("larm_R@open", "larm_R@point"); the pose picks one with hand_R / hand_L.
            for shape in ("relaxed", "open", "point", "fist", "pray"):
                if shape != "relaxed" and (self.base == "monkey" or (side == "R" and held)):
                    continue
                self._forearm(side, shape, lo, aw, up, skin, H, held, long_sleeve, sleeve_col)
            # ✋ the hand is a part of its own, jointed at the wrist ("palm_R" / "palm_L", pose angle of the same name):
            # it bends at the wrist, lags a little behind a moving forearm and settles after it, and it has loose
            # in-between finger positions ("half") for the moments between two hand shapes. (Hand and forearm were
            # one stiff picture: the hand could not move at the wrist, and it jumped from one shape to the next.)
            # A hand that holds something (stick, oar …) stays one picture with its forearm.
            if self.base != "monkey" and not (side == "R" and held):
                for shape in ("relaxed", "open", "half", "point", "fist", "pray", "two", "three", "four", "thumb"):
                    c = self.canvas((-120, -50, 120, self._hu(aw) * 3.1 + 24))
                    c.circle(0, 2, aw * 0.6, skin, None, 0)                 # the wrist: no gap when the hand bends
                    self._hand_shape(c, shape, 0, 0, aw, side)
                    self.add("palm_" + side + ("" if shape == "relaxed" else "@" + shape), c, (0, 0), "larm_" + side, (0, lo - 6), 4)

    def _forearm(self, side, shape, lo, aw, up, skin, H, held, long_sleeve, sleeve_col):
        """one forearm picture with the given hand shape (relaxed / open / point)"""
        if True:
            if side == "R" and held:
                c = self.canvas((-160, -40 - 0.66 * H, 200, lo + 90 + 0.5 * H))
            else:
                c = self.canvas((-110, -40, 110, lo + 40 + self._hu(aw) * 3.0))
            grip = lo - 6 + aw * 0.9
            if side == "R" and shape == "relaxed":
                self._held_behind(c, grip, aw)
            # (💪 2026-11-29: the forearm's round top must cover the upper arm's inked elbow - the upper arm's cap is
            # aw * 0.86 with a 2-unit ink line; the forearm's cap was smaller, so a thin ring of ink showed round every
            # elbow, a seam where the two pieces meet)
            # (later that day: + 2.4 made a child's thin forearm a fifth wider than the upper arm - a square step at
            # every elbow in the close-ups. A hair wider than the upper arm's end is enough to cover its ink.)
            r = aw * 0.9
            # (the forearm is thickest a third of the way down and narrows to the wrist - straight sides made it a plank)
            fore = catmull([(-r, 0), (-aw * 0.9, lo * 0.3), (-aw * 0.74, lo * 0.68), (-aw * 0.6, lo - 6), (aw * 0.6, lo - 6),
                            (aw * 0.74, lo * 0.68), (aw * 0.9, lo * 0.3), (r, 0)], False, 6)
            cap = [(r * math.cos(t), r * math.sin(t)) for t in [math.pi + k * math.pi / 12 for k in range(13)]]
            c.poly(cap + fore, skin, None, 0)
            if LOOK == "story":
                # 🎨 (2026-11-29, the reference: an arm is two tones - the skin and a darker band down the side away from
                # the light, the same side as the shadow on the face) the shadow side of the forearm
                c.poly(catmull([(-r, 0), (-aw * 0.9, lo * 0.3), (-aw * 0.74, lo * 0.68), (-aw * 0.6, lo - 6), (-aw * 0.22, lo - 6),
                                (-aw * 0.34, lo * 0.68), (-aw * 0.44, lo * 0.3), (-r * 0.5, 0)], True, 5), shade(skin, 0.86), None, 0)
            c.line(fore[:len(fore) // 2], INK, 2.0)
            c.line(fore[len(fore) // 2:], INK, 2.0)
            if long_sleeve and sleeve_col is not None:
                sc = [(aw * 1.12 * math.cos(t), aw * 1.12 * math.sin(t)) for t in [math.pi + k * math.pi / 12 for k in range(13)]]
                c.poly(sc + [(aw * 0.86, lo - 34), (-aw * 0.86, lo - 34)], sleeve_col, None, 0)
                c.line([(-aw * 1.12, 0), (-aw * 0.86, lo - 34), (aw * 0.86, lo - 34), (aw * 1.12, 0)], INK, 2.0)
            # bangles: white shakha + red pola for married women, gold for others
            if self.female and not self.child and not self.ghost:
                cols = [(250, 250, 245), (200, 24, 36)] if self.outfit == "saree" and not self.old and not self.teen else [GOLD, GOLD]
                if self.old and self.outfit == "saree":
                    cols = [(250, 250, 245)]
                for k, colr in enumerate(cols):
                    y = lo - 22 - k * 9
                    c.poly(catmull([(-aw * 0.74, y - 4), (aw * 0.74, y - 4), (aw * 0.74, y + 4), (-aw * 0.74, y + 4)], True, 2),
                           colr, INK, 1.0)
            if self.base == "monkey" or (side == "R" and held):
                self._hand_shape(c, shape, 0, lo - 6, aw, side)      # (else the hand is the part "palm_…")
            if side == "R" and shape == "relaxed":
                # (🦯 the walking stick is drawn by the renderer for each frame, from the hand straight down to the ground
                # - render2d.draw_stick. Drawn into the hand here it hung along the slanting forearm, a short twig that
                # pointed in between the feet and did not reach the ground.)
                if "sword" in self.extras:
                    c.poly([(16, lo - 10), (24, lo - 10), (30, lo - 240), (20, lo - 270), (12, lo - 240)], (210, 215, 225), INK, 1.4)
                    c.poly([(0, lo - 6), (40, lo - 6), (40, lo + 2), (0, lo + 2)], GOLD, INK, 1.0)
                if "flute" in self.extras:
                    c.line([(-60, lo + 6), (80, lo - 20)], rgba((150, 90, 40)), 8)
            self.add("larm_" + side + ("" if shape == "relaxed" else "@" + shape), c, (0, 0), "uarm_" + side, (0, up - 4), 4)

    # ------------------------------------------------------------------ things held in the right hand
    def _held_behind(self, c, g, aw):
        """drawn before the hand, so the fingers close over it. g = y of the grip in forearm units (hanging arm: down = +y)"""
        H = self.H
        wood = (150, 98, 52)
        if "oar" in self.extras:
            # boat oar: long round pole, flat wide blade at the bottom end
            pw = max(7.0, 0.0105 * H)
            top, bot = g - 0.42 * H, g + 0.30 * H
            pole = [(4 - pw, top), (4 + pw, top), (-2 + pw, bot), (-2 - pw, bot)]
            c.poly(pole, wood, INK, 1.8)
            c.line([(4 + pw * 0.3, top + 10), (-2 + pw * 0.3, bot - 10)], rgba(light(wood, 0.35)), max(1.5, pw * 0.4))
            bw = 0.045 * H
            b0, b1 = g + 0.26 * H, g + 0.46 * H
            blade = catmull([(-2 - pw, b0), (-2 + pw, b0), (-2 + bw, b0 + 0.06 * H), (-2 + bw * 1.05, b1 - 0.03 * H), (-2, b1),
                             (-2 - bw * 1.05, b1 - 0.03 * H), (-2 - bw, b0 + 0.06 * H)], True, 6)
            c.poly(blade, shade(wood, 0.92), INK, 1.8)
            c.clipped(blade, lambda l: l.poly([(-400, b0 - 20), (-2, b0 - 20), (-2, b1 + 20), (-400, b1 + 20)], shade(wood, 0.75), None, 0))
            c.line([(-2, b0 + 10), (-2, b1 - 14)], rgba(shade(wood, 0.6)), 1.4)
            c.ellipse(4, top + 4, pw * 1.1, pw * 0.5, shade(wood, 0.8), INK, 1.2)
        if "gun" in self.extras:
            # old long-barrel musket carried upright: wooden butt below the hand, barrel up past the shoulder
            x = aw * 0.15
            metal, dmetal = (92, 96, 104), (54, 56, 62)
            wood = (126, 72, 38)
            stock = catmull([(x - 0.012 * H, g - 0.02 * H), (x + 0.014 * H, g - 0.02 * H), (x + 0.02 * H, g + 0.06 * H),
                             (x + 0.045 * H, g + 0.2 * H), (x + 0.02 * H, g + 0.235 * H), (x - 0.03 * H, g + 0.225 * H),
                             (x - 0.018 * H, g + 0.1 * H)], True, 6)
            c.poly(stock, wood, INK, 1.8)
            c.clipped(stock, lambda l: l.poly([(x - 300, g - 300), (x - 0.004 * H, g - 300), (x - 0.004 * H, g + 0.4 * H),
                                               (x - 300, g + 0.4 * H)], shade(wood, 0.75), None, 0))
            c.line([(x - 0.028 * H, g + 0.215 * H), (x + 0.03 * H, g + 0.228 * H)], rgba(dmetal), max(2.0, 0.006 * H))
            # wooden fore-stock and the barrel on top of it
            c.poly([(x - 0.011 * H, g - 0.02 * H), (x + 0.012 * H, g - 0.02 * H), (x + 0.009 * H, g - 0.42 * H), (x - 0.009 * H, g - 0.42 * H)],
                   wood, INK, 1.6)
            c.poly([(x - 0.004 * H, g - 0.06 * H), (x + 0.012 * H, g - 0.06 * H), (x + 0.010 * H, g - 0.6 * H), (x - 0.002 * H, g - 0.6 * H)],
                   metal, INK, 1.4)
            c.line([(x + 0.004 * H, g - 0.08 * H), (x + 0.004 * H, g - 0.58 * H)], rgba(light(metal, 0.4)), 1.2)
            for k in (0.16, 0.3, 0.41):
                c.poly([(x - 0.013 * H, g - k * H - 4), (x + 0.014 * H, g - k * H - 4), (x + 0.014 * H, g - k * H + 4),
                        (x - 0.013 * H, g - k * H + 4)], dmetal, INK, 0.8)
            c.circle(x + 0.004 * H, g - 0.6 * H + 2, 0.007 * H, dmetal, INK, 0.8)
            # lock + hammer + trigger guard by the hand
            c.poly([(x + 0.01 * H, g - 0.045 * H), (x + 0.03 * H, g - 0.05 * H), (x + 0.032 * H, g - 0.02 * H), (x + 0.012 * H, g - 0.016 * H)],
                   dmetal, INK, 1.0)
            c.line(catmull([(x + 0.028 * H, g - 0.048 * H), (x + 0.042 * H, g - 0.07 * H), (x + 0.036 * H, g - 0.08 * H)], False, 4),
                   rgba(dmetal), max(2.0, 0.005 * H))
            c.line(catmull([(x - 0.012 * H, g + 0.03 * H), (x - 0.03 * H, g + 0.05 * H), (x - 0.014 * H, g + 0.075 * H)], False, 4),
                   rgba(dmetal), max(1.6, 0.004 * H))
    # ------------------------------------------------------------------ hands
    # A hand is drawn to the measure of a real one: about a tenth of the body's height long (the palm a little
    # longer than it is wide, the middle finger as long as the palm, the little finger three quarters of it), each
    # finger tapering to a round tip with the two creases of its joints, the thumb set low on the side of the palm
    # and reaching the first joint of the index finger. Before, a hand was about half that size - a quarter of the
    # forearm - with four short pegs for fingers, and the pointing hand was a block with a spike.
    def _hu(self, aw):
        """the hand's unit of measure (half the palm's width): from the body's height, never thinner than the wrist"""
        # (✋ 2026-11-29, the user: "the palm looks bigger than natural" - half a palm was 3.7 % of the body's height,
        # a hand as long as the whole face and wider than the cheek. A real palm is about 5 % of the height across.)
        return max(aw * 0.86, min(aw * 1.3, 0.030 * self.H))

    def _finger(self, c, bx, by, tx, ty, w0, w1, skin, creases=(0.42, 0.72)):
        """one finger from its root (bx, by) to its tip (tx, ty): w0 wide at the root, w1 at the tip, a round tip,
        a short crease across it at each joint"""
        dx, dy = tx - bx, ty - by
        ln = math.hypot(dx, dy) or 1.0
        ux, uy = dx / ln, dy / ln
        nx, ny = -uy, ux
        mid = (bx + dx * 0.6, by + dy * 0.6)
        wm = w0 + (w1 - w0) * 0.55
        tip = [(tx + nx * w1 * math.cos(a) + ux * w1 * math.sin(a), ty + ny * w1 * math.cos(a) + uy * w1 * math.sin(a))
               for a in [k * math.pi / 8 for k in range(9)]]
        shape = [(bx + nx * w0, by + ny * w0), (mid[0] + nx * wm, mid[1] + ny * wm)] + tip + \
                [(mid[0] - nx * wm, mid[1] - ny * wm), (bx - nx * w0, by - ny * w0)]
        c.poly(shape, skin, INK, 1.3)
        for q in creases:
            cx, cy = bx + dx * q, by + dy * q
            ww = (w0 + (w1 - w0) * q) * 0.62
            c.line([(cx - nx * ww, cy - ny * ww), (cx + nx * ww, cy + ny * ww)], shade(skin, 0.62), 0.8)

    def _hand_shape(self, c, shape, x, y, aw, side):
        """one hand of the given shape with its wrist at (x, y), fingers along +y"""
        if shape == "open":
            self._open_hand(c, x, y, aw, side)
        elif shape == "half":
            self._open_hand(c, x, y, aw, side, curl=0.55)
        elif shape == "point":
            self._point_hand(c, x, y, aw, side)
        elif shape == "fist":
            self._point_hand(c, x, y, aw, side, finger=False)
        elif shape in ("two", "three", "four"):
            self._point_hand(c, x, y, aw, side, up={"two": 2, "three": 3, "four": 4}[shape])
        elif shape == "thumb":
            self._point_hand(c, x, y, aw, side, up=0, thumb="up")
        elif shape == "pray":
            self._pray_hand(c, x, y, aw, side)
        else:
            self._hand(c, x, y, aw, side)

    # ✋ Hands, redrawn (2026-11-21). The old hands read as a ball with sticks: a round palm wider than long, four
    # thin fingers of one width each with its own outline, a thumb pegged to the top corner, and nothing that told
    # the palm from the back. Now, as the reference's hands are drawn:
    #  • one silhouette - palm, fingers and thumb are inked as ONE outline (no line where a finger joins the palm)
    #  • real proportions - the palm a little longer than wide, the middle finger as long as the palm is wide,
    #    fingers that taper, the thumb growing from a fleshy pad low on the side of the palm
    #  • the side shows - the back of the hand has nails and knuckle marks, the palm has its lines and no nails
    #  • a hanging hand is seen from the SIDE (thumb in front, fingers curling in toward the leg), not flat to the camera
    def _hand_dims(self, aw):
        """(palm width, palm length, finger half-width) of this body's hand"""
        pw = max(0.048 * self.H, aw * 1.9)
        return pw, pw * 1.12, pw * 0.14

    @staticmethod
    def _fpoly(bx, by, tx, ty, w0, w1, bend=0.0, n=8):
        """a finger as a closed outline: from its root (bx, by) to its tip (tx, ty), w0 / w1 = half-width at root / tip,
        a round tip; bend bows it sideways (+ = to its left) by that part of its length"""
        dx, dy = tx - bx, ty - by
        ln = math.hypot(dx, dy) or 1.0
        ux, uy = dx / ln, dy / ln
        nx, ny = -uy, ux
        left, right = [], []
        for i in range(n + 1):
            t = i / float(n)
            off = bend * ln * 4 * t * (1 - t)
            cx, cy = bx + dx * t + nx * off, by + dy * t + ny * off
            w = w0 + (w1 - w0) * t + (0.06 * w0 if 0.3 < t < 0.6 else 0.0)
            left.append((cx + nx * w, cy + ny * w))
            right.append((cx - nx * w, cy - ny * w))
        ex, ey = right[-1][0] - right[-2][0], right[-1][1] - right[-2][1]
        el = math.hypot(ex, ey) or 1.0
        ux, uy = ex / el, ey / el
        nx, ny = -uy, ux
        cx, cy = (left[-1][0] + right[-1][0]) / 2, (left[-1][1] + right[-1][1]) / 2
        cap = [(cx + nx * w1 * math.cos(a) + ux * w1 * math.sin(a), cy + ny * w1 * math.cos(a) + uy * w1 * math.sin(a))
               for a in [k * math.pi / 8 for k in range(9)]]
        return left + cap + right[::-1]

    def _union(self, c, polys, fill, lw=1.7):
        """draws the shapes as ONE figure: a thick outline under every shape, then every fill on top - the lines inside
        the figure are covered and only its outer edge stays inked"""
        for pts in polys:
            c.poly(pts, None, INK, lw * 2.0)
        for pts in polys:
            c.poly(pts, fill, None, 0)

    def _nail(self, c, tx, ty, ux, uy, w):
        """a fingernail just inside the tip (tx, ty) of a finger pointing along (ux, uy) - shows the back of the finger"""
        cx, cy = tx - ux * w * 1.15, ty - uy * w * 1.15
        ang = math.atan2(uy, ux) - math.pi / 2
        c.ellipse(cx, cy, w * 0.62, w * 0.82, light(self.skin, 0.32), rgba(shade(self.skin, 0.62)), 0.7, rot=ang)

    def _open_hand(self, c, x, y, aw, side, curl=0.0):
        """an open hand, PALM to the viewer, fingers along +y, apart a little (waving, explaining, giving). The thumb is
        on the `out` side. curl 0 … 1: the fingers bend in toward the palm (the loose hand between two shapes)."""
        skin = self.skin
        pw, pl, fw = self._hand_dims(aw)
        out = 1 if side == "R" else -1
        wr = aw * 0.6
        # the palm: narrow at the wrist, the ball of the thumb bulging on the thumb side, the edge of the little finger
        # side straighter; the knuckle line a little curved (index and little finger set lower than the middle)
        palm = catmull([(x - out * wr, y - 2), (x + out * wr, y - 2),
                        (x + out * pw * 0.5, y + pl * 0.3), (x + out * pw * 0.5, y + pl * 0.8), (x + out * pw * 0.4, y + pl * 1.0),
                        (x - out * pw * 0.42, y + pl * 0.98), (x - out * pw * 0.5, y + pl * 0.72), (x - out * pw * 0.45, y + pl * 0.3)], True, 6)
        # palm drawn with x mirrored by out: build the list in hand space, then mirror where needed
        k = 1.0 - 0.42 * curl
        fingers = []
        # index, middle, ring, little: root x (from the thumb side), root y, length, spread angle
        for rx, ry, ln, ang in ((0.36, 0.99, 0.88, 0.10), (0.12, 1.02, 0.98, 0.02), (-0.12, 1.0, 0.92, -0.06), (-0.35, 0.93, 0.72, -0.16)):
            bx, by = x + out * rx * pw, y + ry * pl
            a = out * ang * (1.0 - 0.7 * curl)
            L = ln * pw * k
            fingers.append(((bx, by), (bx + math.sin(a) * L, by + math.cos(a) * L)))
        polys = [palm]
        for (b0, t0) in fingers:
            polys.append(self._fpoly(b0[0], b0[1] - fw * 0.8, t0[0], t0[1], fw, fw * 0.82))
        # the thumb: from a fleshy pad low on the side of the palm, out and down to the height of the index finger's root
        tb = (x + out * pw * 0.38, y + pl * 0.28)
        tt = (x + out * pw * (0.98 - 0.4 * curl), y + pl * (0.95 + 0.1 * curl))
        thumb = self._fpoly(tb[0], tb[1], tt[0], tt[1], fw * 1.35, fw * 1.0, bend=-out * 0.08)
        polys.append(thumb)
        # 🖐 the PALM is lighter than the back of the hand (2026-11-22, the user: "whether it's front or back is not
        # understandable") - on brown skin clearly so, a warm pinkish light; the back (fist, pointing, counting
        # hands) keeps the skin's own colour with knuckles and nails
        # (✋ 2026-11-29, the user's pictures: "a pale glove on the arm" - at 0.42 toward pink the hand was a different
        # colour from its own wrist. The reference's palms are the arm's skin with only a touch of warmth; the palm
        # lines and the missing nails already tell the palm from the back.)
        palm_col = mix(skin, (248, 212, 192), 0.10)
        self._union(c, polys, palm_col)
        skin = palm_col
        line = rgba(shade(skin, 0.6))
        # palm lines: round the ball of the thumb, and the one across under the fingers
        c.line(catmull([(x + out * pw * 0.05, y + pl * 0.18), (x + out * pw * 0.02, y + pl * 0.5), (x + out * pw * 0.3, y + pl * 0.8)], False, 6), line, 0.9)
        c.line(catmull([(x - out * pw * 0.4, y + pl * 0.72), (x - out * pw * 0.05, y + pl * 0.66), (x + out * pw * 0.22, y + pl * 0.76)], False, 6), line, 0.8)
        # each finger: the crease where it meets the palm (the palm side shows them, not the back)
        for (b0, t0) in fingers:
            dx, dy = t0[0] - b0[0], t0[1] - b0[1]
            ln = math.hypot(dx, dy) or 1.0
            ux, uy = dx / ln, dy / ln
            for q in ((0.5,) if curl < 0.3 else ()):
                cx, cy = b0[0] + dx * q, b0[1] + dy * q
                c.line([(cx + uy * fw * 0.55, cy - ux * fw * 0.55), (cx - uy * fw * 0.55, cy + ux * fw * 0.55)], line, 0.7)
        if curl > 0.3:
            c.line(catmull([(x - out * pw * 0.4, y + pl * 1.02), (x, y + pl * 1.1), (x + out * pw * 0.4, y + pl * 1.02)], False, 5),
                   rgba(shade(skin, 0.55)), 1.1)
        if self.female and not self.child and not self.old:
            c.ellipse(x, y + pl * 0.55, pw * 0.07, pw * 0.05, (190, 20, 40), None, 0)

    def _point_hand(self, c, x, y, aw, side, finger=True, up=None, thumb="across"):
        """a closed hand with `up` fingers held out along the forearm (+y) - 1 = pointing, 2 / 3 / 4 = a number,
        0 = a fist. The closed fingers are curled under (a row of rounded finger-ends), the thumb lies across them in
        front with its nail showing, or stands out ("up": thumbs-up)."""
        skin = self.skin
        pw, pl, fw = self._hand_dims(aw)
        out = 1 if side == "R" else -1
        wr = aw * 0.6
        if up is None:
            up = 1 if finger else 0
        fist_w = pw * 0.92
        # the back of the fist: wrist → knuckles, a little narrower than the open palm (the hand is closed)
        body = catmull([(x - out * wr, y - 2), (x + out * wr, y - 2), (x + out * fist_w * 0.52, y + pl * 0.35), (x + out * fist_w * 0.5, y + pl * 0.9),
                        (x - out * fist_w * 0.48, y + pl * 0.9), (x - out * fist_w * 0.5, y + pl * 0.35)], True, 6)
        polys = [body]
        slots = [0.36, 0.12, -0.12, -0.36]             # index … little finger, from the thumb side
        ext = []
        lens = (0.95, 1.0, 0.94, 0.76)
        for i in range(up):
            bx = x + out * slots[i] * fist_w
            fan = out * (i - (up - 1) / 2.0) * 0.12 if up > 1 else 0.0
            L = lens[i] * pw * (1.02 if up == 1 else 0.95)
            ext.append(((bx, y + pl * 0.85), (bx + math.sin(fan) * L, y + pl * 0.85 + math.cos(fan) * L)))
            polys.append(self._fpoly(bx, y + pl * 0.8, ext[-1][1][0], ext[-1][1][1], fw, fw * 0.82))
        # the curled fingers: each folds under into a rounded end below the knuckles
        curled = []
        for i in range(up, 4):
            kx = x + out * slots[i] * fist_w
            r = fw * (1.08 if i < 3 else 0.95)
            cy = y + pl * 0.95 + r * 0.55
            curled.append((kx, cy, r))
            polys.append(catmull([(kx - r, y + pl * 0.8), (kx + r, y + pl * 0.8), (kx + r, cy), (kx, cy + r), (kx - r, cy)], True, 5))
        self._union(c, polys, skin)
        line = rgba(shade(skin, 0.58))
        # the gaps between the curled fingers
        for j in range(len(curled) - 1):
            gx = (curled[j][0] + curled[j + 1][0]) / 2
            c.line([(gx, y + pl * 0.98), (gx, curled[j][1] + curled[j][2] * 0.7)], line, 0.9)
        # the knuckles on the back of the fist
        for i in range(4):
            kx = x + out * slots[i] * fist_w
            c.line(catmull([(kx - fw * 0.5, y + pl * 0.74), (kx, y + pl * 0.7), (kx + fw * 0.5, y + pl * 0.74)], False, 4), rgba(shade(skin, 0.7)), 0.8)
        # the fingers held out show their nails (the back of the hand faces the viewer)
        for b0, t0 in ext:
            dx, dy = t0[0] - b0[0], t0[1] - b0[1]
            ln = math.hypot(dx, dy) or 1.0
            self._nail(c, t0[0], t0[1], dx / ln, dy / ln, fw * 0.82)
        if thumb == "up":
            # 👍 the thumb stands out from the fist, away from the fingers
            tb, tt = (x + out * fist_w * 0.42, y + pl * 0.5), (x + out * pw * 0.92, y + pl * 0.02)
        elif up < 4:
            # the thumb folded across the front of the closed fingers, from the thumb side
            tb, tt = (x + out * fist_w * 0.45, y + pl * 0.45), (x + out * fist_w * (0.02 - 0.12 * max(0, up - 1)), y + pl * 1.02)
        else:
            tb, tt = (x + out * fist_w * 0.45, y + pl * 0.45), (x + out * fist_w * 0.05, y + pl * 0.82)
        th = self._fpoly(tb[0], tb[1], tt[0], tt[1], fw * 1.3, fw * 1.0)
        c.poly(th, skin, INK, 1.5)
        # (the root of the thumb melts into the side of the fist)
        c.ellipse(tb[0], tb[1], fw * 1.1, fw * 1.0, skin, None, 0)
        dx, dy = tt[0] - tb[0], tt[1] - tb[1]
        ln = math.hypot(dx, dy) or 1.0
        self._nail(c, tt[0], tt[1], dx / ln, dy / ln, fw * 0.95)

    def _hand(self, c, x, y, aw, side="R"):
        """the relaxed hand of a hanging arm, seen from the SIDE as the reference draws it: the thumb in front, the
        fingers together and curling in toward the leg, the back of the hand on the outer edge. Narrow - a hand
        hanging at the side is never seen flat."""
        skin = self.skin
        if self.base == "monkey":
            c.circle(x, y + aw * 0.8, aw * 0.9, skin, INK, 1.6)
            return
        pw, pl, fw = self._hand_dims(aw)
        m = -1 if side == "R" else 1                 # toward the body (the right hand is on the +x side)
        wr = aw * 0.6
        w = max(wr * 0.95, pw * 0.36)               # how wide the hand shows from the side (half of it)
        L = pl + pw * 0.78                           # wrist to the bend of the fingers
        # outer edge (back of the hand) straight down, the fingers rounding in at the bottom, the front edge (the
        # index finger) coming back up a little: one mitten-like silhouette, as the reference draws a hanging hand
        hand = catmull([(x - m * wr, y - 2), (x - m * w * 1.02, y + pl * 0.55), (x - m * w * 0.98, y + pl * 1.0),
                        (x - m * w * 0.78, y + L * 0.92), (x - m * w * 0.15, y + L * 1.04), (x + m * w * 0.55, y + L * 0.9),
                        (x + m * w * 0.88, y + L * 0.7), (x + m * w * 0.95, y + pl * 0.75), (x + m * wr, y - 2)], True, 7)
        self._union(c, [hand], skin)
        line = rgba(shade(skin, 0.6))
        # the fingers lying one behind the other: two soft curves where the curled fingertips overlap
        c.line(catmull([(x - m * w * 0.7, y + L * 0.74), (x - m * w * 0.2, y + L * 0.86), (x + m * w * 0.45, y + L * 0.8)], False, 6), line, 0.9)
        c.line(catmull([(x - m * w * 0.8, y + L * 0.6), (x - m * w * 0.25, y + L * 0.7), (x + m * w * 0.3, y + L * 0.66)], False, 6), line, 0.7)
        # the knuckle of the index finger on the front edge
        c.line(catmull([(x + m * w * 0.9, y + pl * 0.98), (x + m * w * 0.62, y + pl * 1.04), (x + m * w * 0.5, y + pl * 1.16)], False, 5), line, 0.8)
        # the thumb in front, from its pad near the wrist down and in toward the leg, its nail showing
        tb, tt = (x + m * w * 0.3, y + pl * 0.22), (x + m * w * 0.62, y + pl * 1.0)
        th = self._fpoly(tb[0], tb[1], tt[0], tt[1], fw * 1.25, fw * 0.95, bend=m * 0.06)
        c.poly(th, skin, INK, 1.5)
        c.ellipse(tb[0], tb[1], fw * 1.05, fw * 0.95, skin, None, 0)
        dx, dy = tt[0] - tb[0], tt[1] - tb[1]
        ln = math.hypot(dx, dy) or 1.0
        self._nail(c, tt[0], tt[1], dx / ln, dy / ln, fw * 0.9)
        if self.female and not self.child and not self.old:
            c.ellipse(x - m * w * 0.3, y + L * 0.97, pw * 0.05, pw * 0.04, (190, 20, 40), None, 0)

    def _pray_hand(self, c, x, y, aw, side):
        """a flat hand with the fingers together, bent back at the wrist so it points up when the forearm comes in
        from below and outside - the two of them side by side are the joined palms of a namaste (two open hands
        on forearms that cross made an X in front of the chest)"""
        skin = self.skin
        out = 1 if side == "R" else -1
        b = PRAY_BEND * out
        cb, sb = math.cos(b), math.sin(b)

        def rot(px, py):
            dx, dy = px - x, py - y
            return x + dx * cb - dy * sb, y + dx * sb + dy * cb

        # 🙏 (2026-11-23, the user: "when they fold their hands the fingers and palm are not right") Joined palms are
        # seen from their EDGE: each hand is a narrow blade - the side of the palm and of the little finger - the two
        # pressed flat together along the middle, fingertips up and meeting in a point, the thumbs lying toward the
        # chest. It was drawn as two whole hands, backs to the viewer, held up side by side.
        ln, w = aw * 3.0, aw * 0.40
        inner = -out           # the side on which the other hand lies
        hand = [(x - inner * w * 0.9, y - 4), (x - inner * w * 1.12, y + ln * 0.30), (x - inner * w * 1.0, y + ln * 0.62),
                (x - inner * w * 0.55, y + ln * 0.90), (x + inner * w * 0.62, y + ln * 1.0),
                (x + inner * w * 0.80, y + ln * 0.60), (x + inner * w * 0.80, y + ln * 0.20), (x + inner * w * 0.74, y - 4)]
        c.poly(catmull([rot(*p) for p in hand], True, 6), skin, INK, 1.6)
        # the little finger's edge, and where the fingers begin
        c.line([rot(x - inner * w * 0.42, y + ln * 0.50), rot(x - inner * w * 0.10, y + ln * 0.93)], shade(skin, 0.55), 0.9)
        c.line([rot(x - inner * w * 1.02, y + ln * 0.50), rot(x - inner * w * 0.30, y + ln * 0.47)], shade(skin, 0.6), 0.8)
        # the thumb, laid against the forefinger on the chest side - a short dark line near the base
        c.line([rot(x + inner * w * 0.30, y + ln * 0.10), rot(x + inner * w * 0.52, y + ln * 0.40)], shade(skin, 0.5), 1.3)

    # ------------------------------------------------------------------ back view (over-the-shoulder shots)
    def back_image(self):
        """back of the head + shoulders, used big and blurred in the foreground of over-the-shoulder shots"""
        hs = self.hs
        top = self.head_c[1] - 110 * hs
        bottom = self.waist_y + 40
        c = Canvas((-self.sw - 120, top, self.sw + 120, bottom), max(0.5, self.ppu * 0.6), 2)
        hx, hy = self.head_c
        sh = self.sh_y
        back = catmull([(-26 * hs, self.chin_y - 10), (26 * hs, self.chin_y - 10), (self.sw - 20, sh + 4), (self.sw + 8, sh + 60),
                        (self.sw * 0.9, bottom), (-self.sw * 0.9, bottom), (-self.sw - 8, sh + 60), (-self.sw + 20, sh + 4)], True, 8)
        col = self.top if self.outfit not in ("loincloth", "none", "robe") else self.skin
        c.poly(back, col, INK, 2.4)
        if self.outfit == "saree":
            c.poly(catmull([(-self.sw - 6, sh + 30), (-self.sw * 0.2, sh - 4), (self.sw * 0.5, bottom), (-self.sw * 0.9, bottom)], True, 6),
                   self.bottom, INK, 2.2)
        c.poly([(-22 * hs, hy + 30 * hs), (22 * hs, hy + 30 * hs), (24 * hs, sh + 6), (-24 * hs, sh + 6)], shade(self.skin, 0.85), INK, 2.0)
        hair = self.haircol if self.hair not in ("bald", "none") else self.skin
        open_hair = self.female and self.hair not in ("bun", "braid", "pigtails", "short", "bald", "tiki", "spiky", "curly")
        if open_hair:
            hl = [(hx + x * hs, hy + y * hs) for x, y in catmull([(0, -96), (70, -70), (86, 20), (96, 160), (60, 300), (0, 320), (-60, 300),
                                                                 (-96, 160), (-86, 20), (-70, -70)], True, 8)]
            c.poly(hl, hair, INK, 2.4)
            for x0 in (-50, -20, 20, 50):
                c.line([(hx + x0 * 0.3 * hs, hy - 60 * hs), (hx + x0 * hs, hy + 280 * hs)], light(hair, 0.15), 1.6)
        else:
            c.poly([(hx + x * hs, hy + y * hs) for x, y in ellipse_pts(0, -10, 62, 80, 48)], hair, INK, 2.4)
            if self.hair == "bun":
                c.circle(hx, hy + 24 * hs, 34 * hs, shade(hair, 0.92), None, 0)
                c.line(catmull([(hx - 30 * hs, hy + 20 * hs), (hx, hy + 6 * hs), (hx + 30 * hs, hy + 20 * hs)], False, 6), shade(hair, 0.7), 1.4)
            if self.hair in ("bald", "tiki"):
                c.poly([(hx + x * hs, hy + y * hs) for x, y in ellipse_pts(0, 10, 64, 30, 30)], self.haircol, INK, 1.6)
        return c.result()

"""
Animals and birds for the 2D story-cartoon style (side view, like most folk-tale cartoons),
plus the friendly sheet ghost. Body units: feet on y = 0, facing right.
"""
import math

from draw import INK, Canvas, catmull, ellipse_pts, hex_rgb, light, mix, rgba, shade
from rig import R, S, T, blit, mul

#            body colour       size  leg   neck  snout ears      extra
QUAD = {
    "dog":       ((150, 100, 60), 0.9, 0.9, 0.5, 1.0, "floppy", ""),
    "cat":       ((228, 140, 60), 0.6, 0.8, 0.3, 0.6, "pointy", "stripes"),
    "cow":       ((240, 236, 226), 1.5, 1.1, 0.4, 1.0, "side", "horns,spots"),
    "goat":      ((236, 226, 210), 0.95, 1.0, 0.5, 1.0, "side", "horns,beard"),
    # (big cats stand hip-high beside a man - at 1.4 the tiger looked like a house cat next to the people)
    "tiger":     ((236, 140, 40), 1.75, 1.1, 0.3, 0.9, "round", "stripes"),
    "lion":      ((220, 170, 90), 1.75, 1.1, 0.3, 0.9, "round", "mane"),
    "elephant":  ((150, 150, 158), 2.2, 1.2, 0.0, 0.0, "big", "trunk,tusks"),
    "horse":     ((150, 90, 50), 1.7, 1.4, 1.0, 1.3, "pointy", "mane2"),
    "deer":      ((200, 140, 80), 1.1, 1.3, 0.8, 1.0, "pointy", "spots2,antlers"),
    "rabbit":    ((236, 232, 226), 0.45, 0.34, 0.2, 0.5, "long", ""),       # (low: short front legs, see beasts._body)
    "fox":       ((226, 110, 40), 0.75, 0.8, 0.4, 1.2, "pointy", "whitetip"),
    "jackal":    ((176, 140, 96), 0.8, 0.9, 0.4, 1.2, "pointy", ""),
    "bear":      ((90, 62, 44), 1.5, 0.8, 0.3, 0.8, "round", ""),
    "crocodile": ((92, 130, 70), 1.6, 0.35, 0.0, 2.2, "none", "scales"),
    "buffalo":   ((60, 60, 66), 1.65, 1.0, 0.15, 1.0, "side", "bhorns,tufttail"),
    "sheep":     ((240, 234, 218), 0.85, 0.72, 0.35, 0.8, "side", "wool"),
    "pig":       ((242, 172, 170), 0.95, 0.55, 0.05, 0.55, "pigear", "pigsnout,curltail"),
    "wolf":      ((130, 130, 136), 1.0, 1.0, 0.45, 1.35, "pointy", "bushy,belly,ruff"),
    "camel":     ((206, 164, 110), 1.55, 1.75, 2.2, 1.2, "small", "hump,camelneck,tufttail"),
}
# leg colour / leg thickness for some animals
LEG_COL = {"sheep": (66, 56, 52)}
LEG_W = {"camel": 0.72, "sheep": 0.62, "pig": 0.95, "wolf": 0.85}

# the newer birds are drawn with a richer bird rig (folded wing, tail, own head shapes, flying when moving)
#   body, wing, head, belly, beak, legs, size, leg length, neck, beak length, tail length, tilt, flap rate, special
BIRD2 = {
    "eagle":      dict(body=(112, 72, 40), wing=(88, 56, 32), head=(246, 244, 236), belly=(126, 84, 48), beak=(244, 196, 40),
                       legs=(244, 196, 40), size=0.95, leg=0.9, neck=0.3, beak_len=0.62, tail=1.0, tail_col=(246, 244, 236),
                       tilt=-0.45, flap=1.3, eye=(250, 206, 60), kind="raptor"),
    "pigeon":     dict(body=(150, 156, 172), wing=(132, 138, 156), head=(118, 124, 142), belly=(150, 156, 172), beak=(70, 64, 66),
                       legs=(214, 96, 96), size=0.42, leg=0.75, neck=0.35, beak_len=0.42, tail=0.85, tail_col=(96, 100, 116),
                       tilt=-0.25, flap=4.0, eye=(236, 120, 40), kind="pigeon"),
    "kingfisher": dict(body=(28, 132, 212), wing=(22, 104, 182), head=(30, 124, 204), belly=(236, 126, 40), beak=(36, 30, 30),
                       legs=(224, 80, 50), size=0.32, leg=0.45, neck=0.1, beak_len=1.35, tail=0.6, tail_col=(22, 96, 170),
                       tilt=-0.7, flap=5.0, eye=(30, 20, 18), kind="kingfisher"),
    "crane":      dict(body=(248, 248, 244), wing=(232, 232, 228), head=(248, 248, 244), belly=(248, 248, 244), beak=(236, 190, 44),
                       legs=(40, 40, 42), size=0.95, leg=2.5, neck=2.2, beak_len=1.25, tail=0.6, tail_col=(240, 240, 236),
                       tilt=-0.15, flap=2.0, eye=(244, 220, 60), kind="crane"),
    "vulture":    dict(body=(72, 52, 38), wing=(56, 40, 30), head=(226, 160, 150), belly=(88, 64, 46), beak=(110, 104, 98),
                       legs=(130, 124, 116), size=1.0, leg=0.9, neck=0.5, beak_len=0.6, tail=0.8, tail_col=(50, 36, 28),
                       tilt=-0.15, flap=1.2, eye=(40, 24, 20), kind="vulture"),
    "myna":       dict(body=(124, 82, 52), wing=(104, 68, 44), head=(30, 26, 26), belly=(136, 92, 60), beak=(248, 204, 40),
                       legs=(248, 204, 40), size=0.38, leg=0.8, neck=0.2, beak_len=0.45, tail=0.8, tail_col=(36, 30, 30),
                       tilt=-0.35, flap=4.5, eye=(40, 24, 20), kind="myna"),
    # 🐦 the common birds of the stories, now on the same rig with their own real marks (2026-11-21; before they were a
    # round blob on two stick legs): the house crow with its grey neck, the house sparrow with its black bib, the
    # rose-ringed parakeet, the spotted owlet facing you, the desi hen, the white village duck and the peacock's train
    "crow":       dict(body=(116, 116, 122), wing=(30, 30, 36), head=(28, 28, 34), belly=(98, 98, 106), beak=(26, 26, 30),
                       legs=(36, 36, 40), size=0.46, leg=0.8, neck=0.4, beak_len=0.62, tail=0.9, tail_col=(28, 28, 34),
                       tilt=-0.3, flap=3.2, eye=(40, 24, 20), kind="crow"),
    "sparrow":    dict(body=(156, 112, 72), wing=(132, 88, 54), head=(130, 126, 126), belly=(216, 208, 192), beak=(54, 46, 44),
                       legs=(196, 150, 120), size=0.27, leg=0.55, neck=0.15, beak_len=0.34, tail=0.7, tail_col=(110, 78, 52),
                       tilt=-0.35, flap=6.0, eye=(30, 20, 18), kind="sparrow"),
    "parrot":     dict(body=(92, 188, 70), wing=(68, 156, 54), head=(98, 196, 76), belly=(150, 212, 110), beak=(212, 40, 44),
                       legs=(130, 130, 140), size=0.4, leg=0.45, neck=0.25, beak_len=0.5, tail=2.0, tail_col=(70, 164, 150),
                       tilt=-0.8, flap=5.0, eye=(244, 236, 190), kind="parrot"),
    "owl":        dict(body=(136, 104, 72), wing=(116, 86, 58), head=(140, 108, 76), belly=(232, 222, 202), beak=(180, 170, 120),
                       legs=(214, 200, 170), size=0.44, leg=0.4, neck=0.0, beak_len=0.3, tail=0.45, tail_col=(110, 82, 56),
                       tilt=-1.2, flap=3.0, eye=(250, 212, 60), kind="owl"),
    "hen":        dict(body=(178, 98, 52), wing=(150, 78, 40), head=(184, 104, 58), belly=(196, 128, 72), beak=(236, 196, 80),
                       legs=(232, 192, 70), size=0.62, leg=0.6, neck=0.55, beak_len=0.38, tail=1.0, tail_col=(36, 58, 48),
                       tilt=-0.12, flap=5.0, eye=(232, 140, 40), kind="hen"),
    "duck":       dict(body=(246, 246, 240), wing=(226, 226, 220), head=(248, 248, 244), belly=(240, 240, 234), beak=(240, 150, 40),
                       legs=(240, 140, 40), size=0.6, leg=0.32, neck=0.65, beak_len=0.6, tail=0.4, tail_col=(236, 236, 230),
                       tilt=0.05, flap=5.0, eye=(30, 20, 18), kind="duck"),
    "peacock":    dict(body=(26, 94, 186), wing=(176, 140, 94), head=(30, 104, 204), belly=(22, 66, 140), beak=(206, 196, 176),
                       legs=(150, 140, 130), size=0.95, leg=1.3, neck=1.5, beak_len=0.42, tail=3.2, tail_col=(40, 124, 64),
                       tilt=-0.1, flap=2.2, eye=(30, 20, 18), kind="peacock"),
}
# the birds that walk on the ground when they move (the others fly)
WALKERS = {"hen", "duck", "peacock"}


def stroke(c, pts, w0, w1, col, wmid=None, ink=2.4):
    """an outlined tapered stroke (ink brush slightly wider underneath)"""
    c.brush(pts, w0 + ink, w1 + ink, None if wmid is None else wmid + ink, INK)
    c.brush(pts, w0, w1, wmid, col)


def tube(pts, widths):
    """polygon around a polyline with a width per point"""
    n = len(pts)
    left, right = [], []
    for i, (x, y) in enumerate(pts):
        a = pts[max(0, i - 1)]
        b = pts[min(n - 1, i + 1)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        ln = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / ln, dx / ln
        w = widths[i] / 2
        left.append((x + nx * w, y + ny * w))
        right.append((x - nx * w, y - ny * w))
    return left + right[::-1]
BIRD = {
    "crow": ((30, 30, 36), 0.5, ""), "parrot": ((60, 170, 70), 0.5, "redbeak"), "sparrow": ((150, 110, 70), 0.35, ""),
    "peacock": ((30, 90, 170), 0.8, "fan"), "owl": ((140, 110, 80), 0.6, "owl"), "hen": ((236, 230, 220), 0.6, "comb"),
    "duck": ((246, 246, 240), 0.6, "duckbill"),
}


class Animal:
    def __init__(self, spec, ppu):
        self.spec = spec
        self.base = spec.get("base") or "dog"
        self.ppu = ppu
        self.sprites = {}
        top = spec.get("top") or ""
        if self.base == "ghost":
            self.kind = "ghost"
            self.height = 960
            # (its reaching arms and long fingers count: at 520 - the old sheet - the fingers stuck into a close-up of
            # the person beside it after the camera had cut away from the ghost)
            self.width = 840
            # 👻 which ghost (an extra of the character): the skeletal bhoot (the usual one), a dark shadow with no face
            # but two burning eyes, a tall thin wraith with over-long arms, or a veiled one whose hair hides the face
            ex = spec.get("extras") or []
            self.ghost_kind = next((k for k in ("shadow", "wraith", "veiled") if k in ex), "skeleton")
            if self.ghost_kind == "wraith":
                self.height = 1120
            self._ghost()
        elif self.base == "snake":
            self.kind = "snake"
            self.col = hex_rgb(top, (104, 84, 46)) if top else (104, 84, 46)
            self.belly = (230, 208, 150)
            self.height = 520          # raised hood: the head is about this high
            self.width = 1000
            import snake2d             # 🐍 the cobra drawn from its real build (snake2d.py, 2026-11-23)
            snake2d.setup(self, hex_rgb(top, (116, 94, 58)) if top else (116, 94, 58), (232, 212, 160))
        elif __import__("fish2d").handles(self.base):
            # 🐟 the fishes of river and pond (fish2d.py, 2026-11-23); in_water is set by the stage when the place has water
            self.kind = "fish"
            self.in_water = False
            __import__("fish2d").setup(self)
        elif __import__("birds2d").handles(self.base):
            # 🐦 birds drawn from their real build, a picture per pose (birds2d.py, 2026-11-23)
            self.kind = "avian"
            __import__("birds2d").setup(self)
        elif self.base in BIRD2:
            self.kind = "bird2"
            b = dict(BIRD2[self.base])
            if top:
                b["body"] = hex_rgb(top, b["body"])
                b["wing"] = shade(b["body"], 0.82)
            self.b = b
            self.size = b["size"]
            self.height = 480 * self.size * (1.5 if self.base == "crane" else 1.0)
            self.width = 760 * self.size
            self._bird2()
        elif self.base in BIRD:
            self.kind = "bird"
            col, size, extra = BIRD[self.base]
            self.col = hex_rgb(top, col) if top else col
            self.size = size
            self.extra = extra
            self.extras = set(x.strip() for x in extra.split(",") if x.strip())
            self.height = 480 * size
            self.width = 700 * size
            self._bird()
        else:
            self.kind = "quad"
            col, size, leg, neck, snout, ears, extra = QUAD.get(self.base, QUAD["dog"])
            self.col = hex_rgb(top, col) if top else col
            self.size, self.leg, self.neck, self.snout, self.ears, self.extra = size, leg, neck, snout, ears, extra
            # (the extras as a set of words: "mane" in "mane2" gave the horse a lion's mane, "spots" in "spots2" the
            # deer a cow's black patches)
            self.extras = set(x.strip() for x in extra.split(",") if x.strip())
            import beasts
            import fauna
            if fauna.handles(self.base):
                # 🐎 natural animals, drawn from their anatomy with jointed legs and a real gait (fauna.py, 2026-11-22)
                self.kind = "fauna"
                fauna.setup(self)
                return
            if beasts.handles(self.base):
                beasts.build(self)          # 🐾 each animal its own shape (beasts.py, 2026-11-21)
            else:
                self._quad()
            self.height = self.L + 90 * size * 1.6 + 58 * size ** 0.7 * (2.2 + self.neck)
            self.width = self.bl * 2.2 + 58 * size ** 0.7 * (1.7 if self.base == "elephant" else 1.0) * 3.5

    def _add(self, name, c, pivot):
        self.sprites[name] = (c.result().convert("RGBa"), c.origin_px(*pivot), c.ppu)

    # ------------------------------------------------------------------ four-legged animals
    def _quad(self):
        s = self.size
        col = self.col
        dark = shade(col, 0.72)
        L = 150 * self.leg * s ** 0.5
        bl, bh = 210 * s, 90 * s * (1.2 if self.base in ("elephant", "bear", "cow", "buffalo") else 1.0)
        if self.base == "pig":
            bl, bh = 190 * s, 112 * s
        if self.base == "sheep":
            bh = 104 * s
        if self.base == "camel":
            bl, bh = 190 * s, 96 * s
        body_y = -L - bh * 0.4
        self.L, self.bl, self.body_y = L, bl, body_y
        # legs
        lw = 19 * s ** 0.6 * (1.6 if self.base == "elephant" else 1.0) * LEG_W.get(self.base, 1.0)
        lcol = LEG_COL.get(self.base, col)
        hoof = (40, 34, 32) if self.base in ("buffalo", "sheep", "pig", "goat", "cow", "deer", "horse") else shade(dark, 1.0)
        # dogs, cats and their wild cousins are drawn like the animals in the reference cartoons: a deep chest and a
        # tucked-up belly, rounded shoulder and haunch, legs that are strong at the top and fine at the paw (they
        # were a flat sausage on four equal sticks)
        lithe = self.base in ("dog", "wolf", "fox", "jackal", "tiger", "lion", "cat")
        # (2026-11-22, the user: the animals looked "horrible" - stiff tubes and jointed sticks with knobs. Each leg is
        # now ONE shape that grows out of the body - outlined only below the belly, so no box shows over it - in the
        # build of its animal)
        from beasts import _limb
        for name, k in (("leg_far", 0.78), ("leg_near", 1.0)):
            c = Canvas((-140, -40, 140, L + 60), self.ppu, 3)
            lc = shade(lcol, k)
            cut = L * 0.16
            b = self.base
            if lithe:
                pts = [(-lw * 1.45, -14), (0, -36), (lw * 1.45, -14), (lw * 1.2, L * 0.3), (lw * 0.62, L * 0.62), (lw * 0.6, L - 8),
                       (-lw * 0.55, L - 8), (-lw * 0.5, L * 0.62), (-lw * 1.1, L * 0.3)]
                _limb(c, catmull(pts, True, 8), lc, cut)
                c.ellipse(lw * 0.45, L - 5, lw * 1.25, lw * 0.5, lc, INK, 1.6)                 # the paw, toes forward
                for tx in (0.2, 0.8):
                    c.line([(lw * (tx + 0.3), L - 9), (lw * (tx + 0.42), L - 1)], rgba(shade(lcol, k * 0.6)), 1.0)
            elif b == "elephant":
                # a pillar: thick all the way, a little wider at the round foot, three pale toenails in front
                pts = [(-lw * 1.15, -14), (0, -40), (lw * 1.15, -14), (lw * 1.0, L * 0.5), (lw * 1.12, L - 6), (-lw * 1.1, L - 6), (-lw * 1.0, L * 0.5)]
                _limb(c, catmull(pts, True, 8), lc, cut)
                for j in range(4):
                    c.line(catmull([(-lw * 0.9, L * (0.3 + 0.12 * j)), (0, L * (0.32 + 0.12 * j)), (lw * 0.9, L * (0.3 + 0.12 * j))], False, 5),
                           rgba(shade(lcol, k * 0.75), 140), 1.0)            # the wrinkles
                for tx in (-0.5, 0.15, 0.8):
                    c.ellipse(lw * tx, L - 9, lw * 0.26, lw * 0.18, (236, 228, 210), INK, 0.9)
            elif b == "camel":
                # long and thin with the knobbly knee in its outline and a wide soft foot pad
                pts = [(-lw * 1.3, -14), (0, -36), (lw * 1.3, -14), (lw * 0.75, L * 0.35), (lw * 1.0, L * 0.5), (lw * 0.6, L * 0.62),
                       (lw * 0.5, L - 10), (-lw * 0.5, L - 10), (-lw * 0.55, L * 0.62), (-lw * 0.95, L * 0.5), (-lw * 0.7, L * 0.35)]
                _limb(c, catmull(pts, True, 8), lc, cut)
                c.ellipse(lw * 0.35, L - 6, lw * 1.5, lw * 0.5, shade(lcol, k * 0.85), INK, 1.4)
            else:
                # buffalo, sheep, pig, crocodile: strong at the top, tapering to the foot
                top = 1.35 if b in ("buffalo", "pig") else 1.2
                pts = [(-lw * top, -14), (0, -34), (lw * top, -14), (lw * 0.95, L * 0.45), (lw * 0.72, L - 8), (-lw * 0.72, L - 8), (-lw * 0.9, L * 0.45)]
                _limb(c, catmull(pts, True, 8), lc, cut)
                foot = shade(hoof if b in ("buffalo", "sheep", "pig") else dark, k)
                if b in ("buffalo", "sheep", "pig"):
                    c.poly([(-lw * 0.72, L - 12), (lw * 0.72, L - 12), (lw * 0.9, L), (-lw * 0.8, L)], foot, INK, 1.4)
                    c.line([(lw * 0.08, L - 12), (lw * 0.12, L)], rgba((20, 16, 14)), 1.3)       # the split hoof
                else:
                    c.ellipse(lw * 0.3, L - 4, lw * 1.2, lw * 0.45, foot, INK, 1.4)
            self._add(name, c, (0, 0))
        # body
        c = Canvas((-bl - 300, body_y - bh - 260, bl + 300, 40), self.ppu, 3)
        body = catmull([(-bl * 0.9, body_y - bh * 0.3), (-bl * 0.6, body_y - bh * 0.9), (bl * 0.5, body_y - bh * 0.95), (bl * 0.95, body_y - bh * 0.4),
                        (bl * 0.9, body_y + bh * 0.6), (0, body_y + bh * 0.85), (-bl * 0.85, body_y + bh * 0.6)], True, 8)
        if self.base == "pig":
            body = catmull([(-bl * 0.95, body_y - bh * 0.1), (-bl * 0.7, body_y - bh * 0.85), (bl * 0.4, body_y - bh * 0.95),
                            (bl * 0.95, body_y - bh * 0.3), (bl * 0.9, body_y + bh * 0.55), (0, body_y + bh * 0.85),
                            (-bl * 0.8, body_y + bh * 0.65)], True, 8)
        # tail
        if self.base == "crocodile":
            c.poly(catmull([(-bl * 0.8, body_y - bh * 0.3), (-bl * 1.8, body_y + bh * 0.3), (-bl * 0.8, body_y + bh * 0.5)], True, 6), col, INK, 2.0)
        elif self.base == "pig":
            # curly tail
            pts = [(-bl * 0.9 - 20 * s * math.cos(a) * (1 - a / 14) - a * 3 * s, body_y - bh * 0.35 - 20 * s * math.sin(a) * (1 - a / 14))
                   for a in [k * 0.4 for k in range(26)]]
            c.line(pts, INK, 7 * s ** 0.6)
            c.line(pts, rgba(col), 4 * s ** 0.6)
        elif self.base == "wolf":
            stroke(c, catmull([(-bl * 0.85, body_y - bh * 0.4), (-bl * 1.2, body_y - bh * 0.1), (-bl * 1.35, body_y + bh * 0.7),
                               (-bl * 1.3, body_y + bh * 1.3)], False, 8), 30 * s, 10 * s, col, wmid=48 * s)
            c.brush(catmull([(-bl * 1.32, body_y + bh * 0.9), (-bl * 1.3, body_y + bh * 1.3)], False, 4), 26 * s, 6 * s, color=(236, 234, 228))
        elif self.base == "sheep":
            c.ellipse(-bl * 0.95, body_y + bh * 0.05, 26 * s, 44 * s, col, INK, 2.0, rot=0.3)
        elif self.base in ("buffalo", "camel"):
            c.brush(catmull([(-bl * 0.88, body_y - bh * 0.4), (-bl * 1.0, body_y - bh * 0.1), (-bl * 1.04, body_y + bh * 0.9)], False, 8),
                    11 * s ** 0.6, 6 * s ** 0.6, color=col)
            c.ellipse(-bl * 1.04, body_y + bh * 1.0, 10 * s, 26 * s, shade(col, 0.5), INK, 1.2)
        elif self.base not in ("rabbit", "bear", "goat", "deer"):
            c.brush(catmull([(-bl * 0.85, body_y - bh * 0.3), (-bl * 1.1, body_y - bh * 0.1), (-bl * 1.25, body_y + bh * 0.6)], False, 8),
                    22 * s ** 0.6, 8 * s ** 0.6, color=col)
        if "hump" in self.extras:
            hump = catmull([(-bl * 0.62, body_y - bh * 0.6), (-bl * 0.4, body_y - bh * 1.25), (-bl * 0.1, body_y - bh * 1.55),
                            (bl * 0.2, body_y - bh * 1.3), (bl * 0.42, body_y - bh * 0.7)], True, 8)
            c.poly(hump, col, INK, 2.2)
        if "wool" in self.extras:
            # a cloud of wool: bumpy outline around the body
            rnd_pts = []
            for k in range(22):
                a = k / 22 * 2 * math.pi
                rnd_pts.append((math.cos(a) * bl * 1.0, body_y + math.sin(a) * bh * 1.0 - bh * 0.05))
            for (x, y) in rnd_pts:
                c.circle(x, y, 40 * s, col, INK, 2.0)
            c.ellipse(0, body_y - bh * 0.05, bl * 1.0, bh * 1.0, col, None, 0)
            for k in range(14):
                a = k * 2.4
                x, y = math.cos(a) * bl * 0.7 * ((k % 3 + 1) / 3), body_y + math.sin(a) * bh * 0.6 * ((k % 3 + 1) / 3)
                c.line(catmull([(x - 14 * s, y), (x - 4 * s, y - 10 * s), (x + 10 * s, y - 6 * s)], False, 4), rgba(shade(col, 0.75)), 1.6)
            c.clipped(ellipse_pts(0, body_y - bh * 0.05, bl * 1.3, bh * 1.35),
                      lambda l: l.poly([(-2000, body_y + bh * 0.45), (2000, body_y + bh * 0.45), (2000, 200), (-2000, 200)],
                                       rgba(shade(col, 0.82), 140), None, 0))
            self._add("body", c, (0, 0))
            for mouth in ("X", "open"):
                self._quad_head(mouth)
            return
        if lithe:
            body = catmull([(-bl * 0.92, body_y - bh * 0.35), (-bl * 0.55, body_y - bh * 0.88), (bl * 0.3, body_y - bh * 0.92),
                            (bl * 0.9, body_y - bh * 0.6), (bl * 1.0, body_y + bh * 0.2), (bl * 0.6, body_y + bh * 0.98),
                            (-bl * 0.2, body_y + bh * 0.42), (-bl * 0.82, body_y + bh * 0.62)], True, 10)
        c.poly(body, col, INK, 2.2)
        c.clipped(body, lambda l: l.poly([(-2000, body_y + bh * 0.25), (2000, body_y + bh * 0.25), (2000, 100), (-2000, 100)], dark, None, 0))
        if lithe:
            pale = light(col, 0.45)
            # a lighter chest and belly, then the haunch and the shoulder as rounded muscles over the body
            c.clipped(body, lambda l: l.ellipse(bl * 0.72, body_y + bh * 0.55, bl * 0.34, bh * 0.6, pale, None, 0))
            c.ellipse(-bl * 0.6, body_y + bh * 0.12, bl * 0.3, bh * 0.78, col, None, 0)
            c.line(catmull([(-bl * 0.84, body_y - bh * 0.3), (-bl * 0.6, body_y - bh * 0.66), (-bl * 0.34, body_y - bh * 0.2),
                            (-bl * 0.32, body_y + bh * 0.4)], False, 8), rgba(shade(col, 0.6)), 1.8)
            c.line(catmull([(bl * 0.36, body_y - bh * 0.5), (bl * 0.52, body_y - bh * 0.1), (bl * 0.46, body_y + bh * 0.5)], False, 6),
                   rgba(shade(col, 0.6)), 1.6)
        if "belly" in self.extras:
            c.clipped(body, lambda l: l.ellipse(bl * 0.1, body_y + bh * 0.85, bl * 0.75, bh * 0.45, (226, 222, 214), None, 0))
            c.clipped(body, lambda l: l.ellipse(-bl * 0.1, body_y - bh * 1.0, bl * 0.8, bh * 0.4, shade(col, 0.7), None, 0))
        if self.base == "buffalo":
            c.clipped(body, lambda l: l.ellipse(-bl * 0.2, body_y - bh * 0.55, bl * 0.5, bh * 0.16, light(col, 0.18), None, 0))
            for k in range(3):
                c.line(catmull([(bl * (0.3 + k * 0.12), body_y - bh * 0.1), (bl * (0.35 + k * 0.12), body_y + bh * 0.3),
                                (bl * (0.3 + k * 0.12), body_y + bh * 0.6)], False, 5), rgba(shade(col, 0.6)), 1.4)
        if self.base == "pig":
            c.clipped(body, lambda l: l.ellipse(-bl * 0.2, body_y - bh * 0.5, bl * 0.5, bh * 0.2, light(col, 0.3), None, 0))
            c.line(catmull([(bl * 0.55, body_y - bh * 0.6), (bl * 0.62, body_y), (bl * 0.55, body_y + bh * 0.5)], False, 5),
                   rgba(shade(col, 0.7)), 1.6)
        if self.base == "camel":
            c.clipped(body, lambda l: l.ellipse(0, body_y + bh * 0.9, bl * 0.9, bh * 0.35, shade(col, 0.85), None, 0))
        if "stripes" in self.extras:
            for k in range(6):
                x = -bl * 0.6 + k * bl * 0.25
                c.clipped(body, lambda l, x=x: l.brush([(x, body_y - bh), (x + 20 * s, body_y + bh * 0.2)], 18 * s, 2 * s, color=(30, 22, 18)))
        if "spots" in self.extras:
            for k, (x, y) in enumerate(((-0.4, -0.3), (0.2, 0.1), (0.5, -0.5))):
                c.clipped(body, lambda l, x=x, y=y: l.ellipse(bl * x, body_y + bh * y, 60 * s, 40 * s, (50, 40, 36), None, 0))
        if "spots2" in self.extras:
            for k in range(8):
                c.circle(-bl * 0.5 + k * bl * 0.14, body_y - bh * 0.4 + (k % 2) * 30, 9 * s, (250, 240, 220), None, 0)
        if "scales" in self.extras:
            for k in range(9):
                c.poly([(-bl * 0.7 + k * bl * 0.18, body_y - bh * 0.85), (-bl * 0.62 + k * bl * 0.18, body_y - bh * 1.15),
                        (-bl * 0.54 + k * bl * 0.18, body_y - bh * 0.85)], dark, INK, 1.2)
        self._add("body", c, (0, 0))
        # head (pivot at the neck), mouth closed / open
        for mouth in ("X", "open"):
            self._quad_head(mouth)

    def _new_head(self, mouth):
        """heads of buffalo, sheep, pig, wolf and camel (pivot at the neck, facing right)"""
        s = self.size
        b = self.base
        col, dark = self.col, shade(self.col, 0.72)
        hr = 58 * s ** 0.7
        c = Canvas((-hr * 4, -hr * 4.6, hr * 5, hr * 3), self.ppu, 3)
        red = (96, 30, 32)

        def eye(x, y, r, iris=(30, 20, 16), lid=False):
            c.ellipse(x, y, r * 0.85, r, (252, 252, 250), INK, 1.2)
            c.circle(x + r * 0.2, y + r * 0.05, r * 0.55, iris, None, 0)
            c.circle(x + r * 0.3, y + r * 0.08, r * 0.28, (16, 12, 10), None, 0)
            c.circle(x + r * 0.05, y - r * 0.3, r * 0.18, (255, 255, 255), None, 0)
            if lid:
                c.brush(catmull([(x - r, y - r * 0.2), (x, y - r * 0.9), (x + r, y - r * 0.3)], False, 5), 1.0, 1.0, 3.2)

        if b == "buffalo":
            hx, hy = hr * 0.95, -hr * 0.1
            c.poly(catmull([(-hr * 0.8, -hr * 0.9), (hx - hr * 0.2, hy - hr * 0.7), (hx, hy + hr * 0.6), (-hr * 0.5, hr * 0.9)], True, 6),
                   col, INK, 2.0)
            horn = (150, 142, 128)
            # far horn first (darker), then the near horn after the head
            far = [(hx + hr * 0.05, hy - hr * 0.8), (hx - hr * 0.5, hy - hr * 1.3), (hx - hr * 1.3, hy - hr * 1.45),
                   (hx - hr * 1.9, hy - hr * 1.8), (hx - hr * 2.0, hy - hr * 2.3)]
            stroke(c, catmull(far, False, 8), hr * 0.4, hr * 0.05, shade(horn, 0.75))
            c.ellipse(hx - hr * 0.75, hy - hr * 0.25, hr * 0.42, hr * 0.17, dark, INK, 1.6, rot=0.35)   # ear
            if mouth == "open":
                from beasts import open_jaw
                open_jaw(c, (hx + hr * 0.6, hy + hr * 0.74), (hx + hr * 1.38, hy + hr * 0.62), col, hr, gape=0.28, thick=0.2)
            head = catmull([(hx - hr * 0.7, hy - hr * 0.55), (hx - hr * 0.2, hy - hr * 0.85), (hx + hr * 0.45, hy - hr * 0.6),
                            (hx + hr * 1.3, hy + hr * 0.15), (hx + hr * 1.4, hy + hr * 0.62), (hx + hr * 0.8, hy + hr * 0.78),
                            (hx - hr * 0.2, hy + hr * 0.6), (hx - hr * 0.75, hy + hr * 0.2)], True, 8)
            c.poly(head, col, INK, 2.2)
            c.clipped(head, lambda l: l.ellipse(hx + hr * 1.15, hy + hr * 0.45, hr * 0.42, hr * 0.38, (104, 104, 110), None, 0))
            c.circle(hx + hr * 1.22, hy + hr * 0.36, hr * 0.07, (20, 18, 18), None, 0)
            near = [(hx - hr * 0.15, hy - hr * 0.7), (hx - hr * 0.8, hy - hr * 1.15), (hx - hr * 1.7, hy - hr * 1.25),
                    (hx - hr * 2.35, hy - hr * 1.6), (hx - hr * 2.5, hy - hr * 2.2)]
            stroke(c, catmull(near, False, 8), hr * 0.5, hr * 0.06, horn)
            for k in range(5):
                p0 = catmull(near, False, 8)[4 + k * 6]
                c.line([(p0[0] - hr * 0.04, p0[1] - hr * 0.14), (p0[0] + hr * 0.06, p0[1] + hr * 0.12)], rgba(shade(horn, 0.6)), 1.2)
            eye(hx + hr * 0.3, hy - hr * 0.2, hr * 0.12)
        elif b == "sheep":
            hx, hy = hr * 0.9, -hr * 0.95
            face = (62, 54, 52)
            c.poly(catmull([(-hr * 0.7, hr * 0.2), (hr * 0.2, -hr * 0.2), (hx, hy), (hx - hr * 0.2, hy + hr * 0.9), (-hr * 0.4, hr * 1.0)],
                           True, 6), col, INK, 2.0)
            c.ellipse(hx - hr * 0.5, hy - hr * 0.05, hr * 0.42, hr * 0.15, face, INK, 1.6, rot=0.35)   # ear
            if mouth == "open":
                from beasts import open_jaw
                open_jaw(c, (hx + hr * 0.35, hy + hr * 0.62), (hx + hr * 1.05, hy + hr * 0.55), face, hr, gape=0.3, thick=0.16)
            head = catmull([(hx - hr * 0.5, hy - hr * 0.3), (hx, hy - hr * 0.6), (hx + hr * 0.6, hy - hr * 0.3), (hx + hr * 1.15, hy + hr * 0.35),
                            (hx + hr * 0.9, hy + hr * 0.7), (hx + hr * 0.2, hy + hr * 0.6), (hx - hr * 0.45, hy + hr * 0.3)], True, 8)
            c.poly(head, face, INK, 2.2)
            for k in range(5):
                c.circle(hx - hr * 0.35 + k * hr * 0.2, hy - hr * 0.55 - (k % 2) * hr * 0.08, hr * 0.22, col, INK, 1.4)
            c.circle(hx + hr * 1.02, hy + hr * 0.3, hr * 0.06, (20, 16, 16), None, 0)
            eye(hx + hr * 0.4, hy - hr * 0.1, hr * 0.11)
        elif b == "pig":
            hx, hy = hr * 0.75, -hr * 0.3
            if mouth == "open":
                from beasts import open_jaw
                open_jaw(c, (hx + hr * 0.45, hy + hr * 0.72), (hx + hr * 1.1, hy + hr * 0.48), shade(col, 0.92), hr, gape=0.3, thick=0.18)
            head = catmull([(hx - hr * 0.9, hy - hr * 0.2), (hx - hr * 0.4, hy - hr * 0.8), (hx + hr * 0.4, hy - hr * 0.6),
                            (hx + hr * 1.1, hy - hr * 0.2), (hx + hr * 1.15, hy + hr * 0.45), (hx + hr * 0.4, hy + hr * 0.75),
                            (hx - hr * 0.6, hy + hr * 0.6)], True, 8)
            c.poly(head, col, INK, 2.2)
            c.clipped(head, lambda l: l.ellipse(hx - hr * 0.2, hy + hr * 0.75, hr * 1.2, hr * 0.35, shade(col, 0.85), None, 0))
            # snout: a flat pink disc with two nostrils
            c.ellipse(hx + hr * 1.18, hy + hr * 0.12, hr * 0.16, hr * 0.32, light(col, 0.2), INK, 1.8)
            c.ellipse(hx + hr * 1.2, hy + hr * 0.0, hr * 0.05, hr * 0.08, shade(col, 0.45), None, 0)
            c.ellipse(hx + hr * 1.2, hy + hr * 0.24, hr * 0.05, hr * 0.08, shade(col, 0.45), None, 0)
            c.line(catmull([(hx + hr * 0.55, hy + hr * 0.5), (hx + hr * 0.8, hy + hr * 0.56), (hx + hr * 0.98, hy + hr * 0.48)], False, 5),
                   INK, 1.2)
            # floppy ear folding forward over the eye
            c.poly(catmull([(hx - hr * 0.45, hy - hr * 0.55), (hx - hr * 0.1, hy - hr * 1.15), (hx + hr * 0.45, hy - hr * 0.95),
                            (hx + hr * 0.35, hy - hr * 0.55), (hx - hr * 0.05, hy - hr * 0.45)], True, 6), shade(col, 0.92), INK, 1.8)
            eye(hx + hr * 0.42, hy - hr * 0.22, hr * 0.1, lid=True)
            c.circle(hx - hr * 0.1, hy + hr * 0.2, hr * 0.14, mix(col, (240, 110, 120), 0.4), None, 0)
        elif b == "wolf":
            sn = self.snout
            hx, hy = hr * 0.75, -hr * (0.6 + self.neck)
            c.poly(catmull([(-hr * 0.5, hr * 0.5), (hr * 0.3, hr * 0.4), (hx + hr * 0.2, hy + hr * 0.3), (hx - hr * 0.5, hy)], True, 6), col, INK, 2.0)
            # neck ruff
            ruff = [(-hr * 0.5, hr * 0.5), (-hr * 0.7, hr * 0.1), (-hr * 0.55, -hr * 0.3), (-hr * 0.75, -hr * 0.6), (-hr * 0.4, -hr * 0.8),
                    (-hr * 0.5, -hr * 1.1), (hx - hr * 0.6, hy + hr * 0.5), (hx - hr * 0.1, hy + hr * 0.8), (hr * 0.35, hr * 0.2),
                    (hr * 0.1, hr * 0.6)]
            c.poly(ruff, shade(col, 0.88), INK, 1.8)
            ex, ey = hx - hr * 0.3, hy - hr * 0.7
            c.poly([(ex - hr * 0.35, ey + hr * 0.25), (ex - hr * 0.05, ey - hr * 0.75), (ex + hr * 0.3, ey + hr * 0.2)], col, INK, 1.8)
            c.poly([(ex - hr * 0.2, ey + hr * 0.15), (ex - hr * 0.05, ey - hr * 0.45), (ex + hr * 0.12, ey + hr * 0.12)], (90, 70, 70), None, 0)
            if mouth == "open":
                from beasts import open_jaw
                open_jaw(c, (hx + hr * 0.25, hy + hr * 0.56), (hx + hr * (0.58 + sn * 0.8), hy + hr * 0.3), (226, 222, 214), hr,
                         gape=0.4, thick=0.2, fangs=True)
            head = catmull([(hx - hr, hy), (hx - hr * 0.6, hy - hr * 0.8), (hx + hr * 0.3, hy - hr * 0.7), (hx + hr * (0.6 + sn * 0.8), hy - hr * 0.05),
                            (hx + hr * (0.6 + sn * 0.8), hy + hr * 0.3), (hx + hr * 0.2, hy + hr * 0.6), (hx - hr * 0.8, hy + hr * 0.55)], True, 8)
            c.poly(head, col, INK, 2.2)
            c.clipped(head, lambda l: l.ellipse(hx + hr * 0.7, hy + hr * 0.5, hr * 1.0, hr * 0.28, (226, 222, 214), None, 0))
            c.clipped(head, lambda l: l.ellipse(hx - hr * 0.1, hy - hr * 0.95, hr * 0.9, hr * 0.35, shade(col, 0.75), None, 0))
            c.circle(hx + hr * (0.6 + sn * 0.8), hy + hr * 0.02, hr * 0.12, (30, 24, 22), None, 0)
            eye(hx + hr * 0.2, hy - hr * 0.3, hr * 0.13, iris=(214, 170, 40))
            c.brush(catmull([(hx + hr * 0.02, hy - hr * 0.5), (hx + hr * 0.25, hy - hr * 0.52), (hx + hr * 0.42, hy - hr * 0.4)], False, 5),
                    1.0, 1.0, 3.0)
        else:   # camel
            hx, hy = hr * 2.0, -hr * 2.75
            neck = catmull([(-hr * 0.4, hr * 0.4), (hr * 0.7, hr * 0.55), (hr * 1.35, -hr * 0.1), (hr * 1.55, -hr * 1.4),
                            (hx - hr * 0.45, hy + hr * 0.2)], False, 10)
            stroke(c, neck, hr * 1.15, hr * 0.5, col, wmid=hr * 0.62)
            c.brush(neck[len(neck) // 3:], hr * 0.3, hr * 0.1, color=shade(col, 0.82))
            c.circle(hx - hr * 0.62, hy - hr * 0.35, hr * 0.16, col, INK, 1.4)                         # small round ear
            if mouth == "open":
                from beasts import open_jaw
                open_jaw(c, (hx + hr * 0.4, hy + hr * 0.42), (hx + hr * 1.04, hy + hr * 0.38), shade(col, 0.88), hr, gape=0.3, thick=0.18)
            head = catmull([(hx - hr * 0.75, hy - hr * 0.05), (hx - hr * 0.45, hy - hr * 0.5), (hx + hr * 0.2, hy - hr * 0.45),
                            (hx + hr * 0.9, hy - hr * 0.12), (hx + hr * 1.12, hy + hr * 0.18), (hx + hr * 1.0, hy + hr * 0.42),
                            (hx + hr * 0.4, hy + hr * 0.42), (hx - hr * 0.5, hy + hr * 0.3)], True, 8)
            c.poly(head, col, INK, 2.2)
            # droopy lower lip, nostril slit
            if mouth != "open":
                c.poly(catmull([(hx + hr * 0.45, hy + hr * 0.36), (hx + hr * 0.95, hy + hr * 0.4), (hx + hr * 0.85, hy + hr * 0.6),
                                (hx + hr * 0.5, hy + hr * 0.56)], True, 5), shade(col, 0.88), INK, 1.4)
            c.line([(hx + hr * 0.92, hy - hr * 0.02), (hx + hr * 1.04, hy + hr * 0.08)], INK, 1.6)
            eye(hx + hr * 0.05, hy - hr * 0.18, hr * 0.12, lid=True)
            for k in range(3):
                c.line([(hx - hr * 0.05 + k * hr * 0.08, hy - hr * 0.3), (hx - hr * 0.08 + k * hr * 0.1, hy - hr * 0.42)], INK, 1.0)
        self._add("head_" + mouth, c, (0, 0))

    def _quad_head(self, mouth):
        if self.base in ("buffalo", "sheep", "pig", "wolf", "camel"):
            return self._new_head(mouth)
        s = self.size
        col, dark = self.col, shade(self.col, 0.72)
        hr = 58 * s ** 0.7 * (1.7 if self.base == "elephant" else 1.0)
        sn = self.snout
        c = Canvas((-hr * 3, -hr * 3.5, hr * 4, hr * 3), self.ppu, 3)
        # head sits up and forward of the neck pivot
        hx, hy = hr * 0.7, -hr * (0.6 + self.neck)
        if self.neck > 0.3:
            c.poly(catmull([(-hr * 0.4, hr * 0.4), (hr * 0.3, hr * 0.4), (hx + hr * 0.2, hy + hr * 0.3), (hx - hr * 0.5, hy)], True, 6), col, INK, 2.0)
        if self.ears in ("pointy", "round", "long", "floppy", "side", "big"):
            ex, ey = hx - hr * 0.3, hy - hr * 0.7
            if self.ears == "pointy":
                c.poly([(ex - hr * 0.3, ey + hr * 0.2), (ex, ey - hr * 0.6), (ex + hr * 0.3, ey + hr * 0.2)], col, INK, 1.8)
            elif self.ears == "round":
                c.circle(ex, ey + hr * 0.1, hr * 0.3, col, INK, 1.8)
            elif self.ears == "long":
                c.ellipse(ex - hr * 0.1, ey - hr * 0.7, hr * 0.18, hr * 0.7, col, INK, 1.8, rot=-0.2)
            elif self.ears == "big":
                c.ellipse(hx - hr * 0.6, hy + hr * 0.2, hr * 0.9, hr * 1.1, dark, INK, 2.0)
            else:
                c.ellipse(ex - hr * 0.2, ey + hr * 0.6, hr * 0.2, hr * 0.5, dark, INK, 1.8, rot=0.4)
        if "mane" in self.extras:
            for k in range(12):
                a = k / 12 * 2 * math.pi
                c.circle(hx - hr * 0.2 + math.cos(a) * hr * 0.9, hy + math.sin(a) * hr * 0.9, hr * 0.45, (170, 100, 40), INK, 1.4)
        head = catmull([(hx - hr, hy), (hx - hr * 0.6, hy - hr * 0.8), (hx + hr * 0.3, hy - hr * 0.8), (hx + hr * (0.6 + sn * 0.8), hy - hr * 0.1),
                        (hx + hr * (0.6 + sn * 0.8), hy + hr * 0.35), (hx + hr * 0.2, hy + hr * 0.7), (hx - hr * 0.8, hy + hr * 0.5)], True, 8)
        if mouth == "open" and self.base != "elephant":
            from beasts import open_jaw
            open_jaw(c, (hx + hr * 0.2, hy + hr * 0.66), (hx + hr * (0.58 + sn * 0.8), hy + hr * 0.35), col, hr, gape=0.36, thick=0.2,
                     fangs=self.base in ("jackal", "crocodile", "fox", "dog", "wolf", "tiger", "lion", "cat", "bear"))
        c.poly(head, col, INK, 2.2)
        if "trunk" in self.extras:
            c.brush(catmull([(hx + hr * 0.5, hy + hr * 0.1), (hx + hr * 1.1, hy + hr * 0.6), (hx + hr * 1.1, hy + hr * 1.6),
                             (hx + hr * (1.4 if mouth == "open" else 1.3), hy + hr * 2.0)], False, 8), hr * 0.45, hr * 0.2, color=col)
        if "tusks" in self.extras:
            c.brush(catmull([(hx + hr * 0.4, hy + hr * 0.6), (hx + hr * 0.8, hy + hr * 0.9), (hx + hr * 1.0, hy + hr * 0.7)], False, 6),
                    hr * 0.12, hr * 0.04, color=(250, 248, 236))
        if "horns" in self.extras:
            c.brush(catmull([(hx - hr * 0.1, hy - hr * 0.7), (hx - hr * 0.3, hy - hr * 1.3), (hx - hr * 0.6, hy - hr * 1.5)], False, 6),
                    hr * 0.16, hr * 0.04, color=(236, 226, 200))
        if "antlers" in self.extras:
            for k in range(3):
                c.line([(hx - hr * 0.1, hy - hr * 0.7), (hx - hr * (0.2 + k * 0.3), hy - hr * (1.6 - k * 0.2))], rgba((150, 110, 70)), 6)
        if "beard" in self.extras:
            c.poly([(hx + hr * 0.6, hy + hr * 0.6), (hx + hr * 0.9, hy + hr * 0.6), (hx + hr * 0.7, hy + hr * 1.2)], (236, 230, 220), INK, 1.4)
        if "whitetip" in self.extras:
            c.ellipse(hx + hr * 0.6, hy + hr * 0.45, hr * 0.5, hr * 0.2, (250, 245, 236), None, 0)
        # nose + eye
        c.circle(hx + hr * (0.6 + sn * 0.8), hy, hr * 0.12, (30, 24, 22), None, 0)
        c.ellipse(hx + hr * 0.2, hy - hr * 0.3, hr * 0.16, hr * 0.2, (252, 252, 250), INK, 1.2)
        c.circle(hx + hr * 0.25, hy - hr * 0.28, hr * 0.09, (30, 20, 16), None, 0)
        c.circle(hx + hr * 0.22, hy - hr * 0.33, hr * 0.03, (255, 255, 255), None, 0)
        self._add("head_" + mouth, c, (0, 0))

    # ------------------------------------------------------------------ birds
    def _bird(self):
        s = self.size
        col = self.col
        dark = shade(col, 0.7)
        c = Canvas((-420 * s, -700 * s, 420 * s, 40), self.ppu, 3)
        by = -260 * s
        if "fan" in self.extras:
            for k in range(13):
                a = math.pi * (0.95 + k * 0.085)
                ex, ey = -60 * s + math.cos(a) * 380 * s, by + math.sin(a) * 380 * s
                c.brush([(-60 * s, by), (ex, ey)], 18 * s, 50 * s, color=(30, 120, 80))
                c.circle(ex, ey, 18 * s, (40, 70, 160), INK, 1.0)
                c.circle(ex, ey, 8 * s, (220, 180, 40), None, 0)
        for leg in (-20, 20):
            c.line([(leg * s, by + 60 * s), (leg * s, -10)], rgba((210, 140, 50)), 6 * s)
            c.line([(leg * s, -6), (leg * s + 30 * s, -2)], rgba((210, 140, 50)), 5 * s)
        body = catmull([(-170 * s, by - 10 * s), (-60 * s, by - 90 * s), (90 * s, by - 80 * s), (140 * s, by), (60 * s, by + 80 * s), (-90 * s, by + 60 * s)],
                       True, 8)
        c.brush([(-120 * s, by), (-260 * s, by + 60 * s)], 60 * s, 20 * s, color=dark)
        c.poly(body, col, INK, 2.0)
        self._add("body", c, (0, 0))
        for mouth in ("X", "open"):
            c = Canvas((-200 * s, -300 * s, 300 * s, 120 * s), self.ppu, 3)
            hx, hy = 40 * s, -120 * s
            c.circle(hx, hy, 80 * s, col, INK, 2.0)
            beak = (240, 170, 40) if "redbeak" not in self.extra else (220, 50, 40)
            if "duckbill" in self.extras:
                c.ellipse(hx + 100 * s, hy + 20 * s, 50 * s, 20 * s, beak, INK, 1.4)
            else:
                c.poly([(hx + 60 * s, hy - 15 * s), (hx + 140 * s, hy + 10 * s), (hx + 60 * s, hy + 25 * s)], beak, INK, 1.4)
            if mouth == "open":
                c.poly([(hx + 60 * s, hy + 12 * s), (hx + 130 * s, hy + 30 * s), (hx + 60 * s, hy + 34 * s)], beak, INK, 1.2)
            if "comb" in self.extras:
                c.poly(catmull([(hx - 20 * s, hy - 70 * s), (hx, hy - 120 * s), (hx + 30 * s, hy - 80 * s), (hx + 40 * s, hy - 110 * s),
                                (hx + 50 * s, hy - 60 * s)], True, 4), (220, 40, 40), INK, 1.2)
            if "owl" in self.extras:
                for dx in (-25, 35):
                    c.circle(hx + dx * s, hy, 26 * s, (250, 230, 160), INK, 1.4)
                    c.circle(hx + dx * s, hy, 12 * s, (20, 16, 14), None, 0)
            else:
                c.circle(hx + 30 * s, hy - 20 * s, 14 * s, (252, 252, 250), INK, 1.0)
                c.circle(hx + 34 * s, hy - 20 * s, 7 * s, (20, 16, 14), None, 0)
            self._add("head_" + mouth, c, (0, 0))

    # ------------------------------------------------------------------ richer birds (drawn in "bird units": size 1, scaled at draw time)
    def _bird2(self):
        b = self.b
        s = self.size
        ppu = self.ppu * s
        kind = b["kind"]
        body, wing, belly = b["body"], b["wing"], b["belly"]
        Lg = 120 * b["leg"]
        by = -Lg - 80
        self.b_by = by
        self.b_Lg = Lg
        tilt = b["tilt"]
        # ---- legs (pivot at the hip; drawn standing)
        c = Canvas((-120, -40, 160, Lg + 40), ppu, 3)
        lc = b["legs"]
        for dx, k in ((-14, 0.8), (14, 1.0)):
            col = shade(lc, k)
            c.line([(dx, 0), (dx + 4, Lg - 6)], INK, 9 if kind != "crane" else 8)
            c.line([(dx, 0), (dx + 4, Lg - 6)], rgba(col), 6 if kind != "crane" else 5)
            if kind == "crane":
                c.circle(dx + 2, Lg * 0.5, 6, col, INK, 1.2)            # the backward "knee" (ankle) joint
            if kind == "duck":
                # a webbed foot: a flat orange paddle
                c.poly([(dx + 4, Lg - 8), (dx + 46, Lg - 4), (dx + 40, Lg + 2), (dx + 4, Lg)], col, INK, 1.4)
                continue
            for ang in ((-0.25, 0.25, 3.0) if kind != "parrot" else (-0.3, 2.9)):
                tx, ty = dx + 4 + math.cos(ang) * 34, Lg - 4 + math.sin(ang) * 6
                c.line([(dx + 4, Lg - 6), (tx, ty)], INK, 6)
                c.line([(dx + 4, Lg - 6), (tx, ty)], rgba(col), 3.5)
            if kind == "hen":
                for k in range(4):                                       # the scales on the shank
                    yy = Lg * (0.35 + k * 0.14)
                    c.line([(dx - 2, yy), (dx + 8, yy + 4)], rgba(shade(col, 0.7)), 1.0)
            if kind in ("raptor", "vulture"):
                for ang in (-0.25, 0.25):
                    c.poly([(dx + 4 + math.cos(ang) * 34, Lg - 8), (dx + 4 + math.cos(ang) * 44, Lg - 2), (dx + 4 + math.cos(ang) * 34, Lg)],
                           (30, 26, 24), None, 0)
        if kind == "owl":
            c.poly(catmull([(-34, -10), (34, -10), (30, Lg * 0.7), (-28, Lg * 0.75)], True, 6), b["belly"], INK, 1.6)
        if kind == "raptor":
            # feathered "trousers"
            c.poly(catmull([(-40, -10), (36, -10), (30, Lg * 0.45), (-30, Lg * 0.5)], True, 6), shade(belly, 0.9), INK, 1.8)
        self._add("b_legs", c, (0, 0))
        # ---- body (pivot at the body centre), tail, folded wing
        c = Canvas((-460 - (420 if kind == "peacock" else 0), -280, 300, 240), ppu, 3)
        rx, ry = 150, 82
        if kind in ("hen", "duck"):
            rx, ry = 150, 96                                            # plump
        if kind == "owl":
            rx, ry = 120, 96
        if kind == "sparrow":
            rx, ry = 130, 84
        if kind in ("raptor", "vulture"):
            rx, ry = 165, 95
        if kind == "kingfisher":
            rx, ry = 120, 78
        tl = 170 * b["tail"]
        ta = tilt
        ca, sa = math.cos(ta), math.sin(ta)

        def rot(x, y):
            return (x * ca - y * sa, x * sa + y * ca)
        tail = [rot(-rx * 0.7, -ry * 0.25), rot(-rx * 0.9 - tl, -ry * 0.05 + 10), rot(-rx * 0.95 - tl, ry * 0.25 + 22),
                rot(-rx * 0.6, ry * 0.45)]
        if kind == "kingfisher":
            tail = [rot(-rx * 0.7, -ry * 0.1), rot(-rx * 0.8 - tl, ry * 0.15), rot(-rx * 0.8 - tl, ry * 0.4), rot(-rx * 0.6, ry * 0.4)]
        if kind == "peacock":
            # 🦚 the train: a long sweep of green feathers trailing behind, covered in eye-spots
            tr = [rot(-rx * 0.6, -ry * 0.4), rot(-rx - tl * 0.5, -ry * 0.2), rot(-rx - tl, ry * 0.5), rot(-rx - tl * 1.02, ry * 1.1),
                  rot(-rx - tl * 0.6, ry * 1.15), rot(-rx * 0.6, ry * 0.5)]
            trp = catmull(tr, True, 8)
            c.poly(trp, b["tail_col"], INK, 2.0)

            def eyes(l):
                for k in range(26):
                    u = (k % 13) / 12.0
                    row = k // 13
                    ex, ey = rot(-rx * 0.8 - tl * (0.12 + 0.86 * u), ry * (0.0 + 0.5 * row + 0.35 * u))
                    sc = 0.6 + 0.6 * u
                    l.ellipse(ex, ey, 26 * sc, 18 * sc, (176, 140, 40), None, 0)
                    l.ellipse(ex, ey, 18 * sc, 12 * sc, (40, 168, 150), None, 0)
                    l.ellipse(ex + 2 * sc, ey, 10 * sc, 8 * sc, (24, 54, 140), None, 0)
                    l.ellipse(ex + 3 * sc, ey, 5 * sc, 4 * sc, (14, 20, 60), None, 0)
                for k in range(30):
                    a0 = rot(-rx * 0.7, ry * (0.1 + k * 0.025))
                    a1 = rot(-rx - tl * (0.9 + 0.1 * math.sin(k)), ry * (0.0 + k * 0.04))
                    l.line([a0, a1], rgba(shade(b["tail_col"], 0.7), 120), 1.0)
            c.clipped(trp, eyes)
        elif kind == "hen":
            # the cock-tail of a desi hen: dark green-black feathers arching up and over
            for k in range(5):
                h = 1.5 + 0.18 * k
                stroke(c, catmull([rot(-rx * 0.65, -ry * 0.2), rot(-rx * (0.9 + 0.05 * k), -ry * h), rot(-rx * (1.25 + 0.08 * k), -ry * (h - 0.4)),
                                   rot(-rx * (1.35 + 0.08 * k), -ry * (0.2 - 0.1 * k))], False, 6), 26, 6, shade(b["tail_col"], 1.0 + 0.08 * k),
                       wmid=22, ink=1.4)
        else:
            c.poly(tail, b["tail_col"], INK, 2.0)
        for k in range(3 if kind not in ("peacock", "hen") else 0):
            p0 = rot(-rx * 0.8, ry * (0.05 + k * 0.15))
            p1 = rot(-rx * 0.85 - tl * 0.95, ry * (0.0 + k * 0.17) + 14)
            c.line([p0, p1], rgba(shade(b["tail_col"], 0.7)), 1.2)
        bod = [rot(x, y) for x, y in ellipse_pts(0, 0, rx, ry, 48)]
        if kind == "vulture":
            # hunched: a high rounded back
            bod = [rot(x, y) for x, y in catmull([(-rx, ry * 0.1), (-rx * 0.6, -ry * 1.05), (rx * 0.3, -ry * 1.25), (rx * 0.95, -ry * 0.4),
                                                  (rx * 0.8, ry * 0.6), (0, ry * 0.95), (-rx * 0.7, ry * 0.7)], True, 8)]
        c.poly(bod, body, INK, 2.2)
        c.clipped(bod, lambda l: l.ellipse(rx * 0.25 * ca, ry * 0.55, rx * 0.8, ry * 0.65, belly, None, 0, rot=ta))
        c.clipped(bod, lambda l: l.ellipse(0, ry * 1.05, rx * 1.2, ry * 0.45, shade(belly, 0.8), None, 0))
        if kind == "kingfisher":
            c.clipped(bod, lambda l: l.ellipse(rx * 0.5, -ry * 0.5, rx * 0.3, ry * 0.25, (250, 250, 246), None, 0))
        if kind == "owl":
            # white spots on the back, brown bars across the pale front
            def owlmarks(l):
                for k in range(7):
                    l.line([rot(rx * 0.05, -ry * 0.1 + k * 22 - 40), rot(rx * 0.9, -ry * 0.1 + k * 22 - 30)], rgba(shade(b["body"], 0.9)), 5)
                for k in range(16):
                    l.circle(*rot(-rx * 0.6 + (k % 4) * 34, -ry * 0.6 + (k // 4) * 32), 6, (240, 232, 214), None, 0)
            c.clipped(bod, owlmarks)
        if kind == "crow":
            # the house crow: black back half, grey breast and neck
            c.clipped(bod, lambda l: l.poly([rot(-500, -300), rot(-rx * 0.1, -300), rot(-rx * 0.3, 300), rot(-500, 300)], b["head"], None, 0))
        # folded wing: a long leaf from the shoulder back past the body
        wl = rx * (1.55 if kind in ("raptor", "vulture") else 1.35)
        wpts = [rot(rx * 0.55, -ry * 0.55), rot(rx * 0.1, -ry * 0.85), rot(-rx * 0.6, -ry * 0.6), rot(-wl, ry * 0.15),
                rot(-rx * 0.5, ry * 0.45), rot(rx * 0.3, ry * 0.25)]
        wp = catmull(wpts, True, 8)
        c.poly(wp, wing, INK, 2.0)
        c.clipped(wp, lambda l: l.poly([rot(-500, -10), rot(300, -10), rot(300, 300), rot(-500, 300)], shade(wing, 0.82), None, 0))
        for k in range(4):
            a0 = rot(-rx * 0.1 - k * rx * 0.18, -ry * 0.1 + k * 6)
            a1 = rot(-wl * (0.62 + k * 0.1), ry * (0.1 + k * 0.05))
            c.line([a0, a1], rgba(shade(wing, 0.6)), 1.3)
        if kind == "pigeon":
            for k in range(2):
                c.clipped(wp, lambda l, k=k: l.brush([rot(-rx * (0.05 + k * 0.25), -ry * 0.6), rot(-rx * (0.15 + k * 0.25), ry * 0.3)],
                                                     14, 10, color=(50, 50, 60)))
        if kind == "myna":
            c.ellipse(*rot(-wl * 0.75, ry * 0.12), 22, 12, (250, 250, 246), INK, 1.0, rot=ta)
        if kind == "sparrow":
            def streaks(l):
                for k in range(7):
                    l.brush([rot(-rx * (0.0 + k * 0.17), -ry * 0.55), rot(-rx * (0.15 + k * 0.17), ry * 0.2)], 9, 4, color=(54, 38, 30))
                l.brush([rot(rx * 0.2, -ry * 0.25), rot(-rx * 0.6, -ry * 0.05)], 8, 5, color=(244, 240, 230))     # the white wing-bar
            c.clipped(wp, streaks)
        if kind == "peacock":
            # barred brown wing coverts
            def bars(l):
                for k in range(9):
                    l.line([rot(rx * 0.4 - k * 30, -ry * 0.8), rot(rx * 0.2 - k * 30, ry * 0.4)], rgba((70, 50, 30)), 4)
            c.clipped(wp, bars)
        if kind == "parrot":
            c.clipped(wp, lambda l: l.poly([rot(-500, ry * 0.05), rot(-wl * 0.55, ry * 0.05), rot(-wl * 0.55, 300), rot(-500, 300)],
                                           (40, 110, 150), None, 0))       # blue-green flight feathers
        if kind == "kingfisher":
            for k in range(6):
                c.circle(*rot(-rx * 0.1 - k * 18, -ry * 0.35 + (k % 2) * 12), 5, (120, 210, 250), None, 0)
        if kind == "crane":
            c.clipped(wp, lambda l: l.ellipse(*rot(-wl * 0.9, ry * 0.15), 50, 30, (60, 60, 62), None, 0))
        self._add("b_body", c, (0, 0))
        self.b_hip = (0, by + ry * 0.7)
        # ---- spread wing for flying (pivot at the shoulder, pointing up)
        span = {"raptor": 520, "vulture": 560, "crane": 480, "pigeon": 360, "myna": 320, "kingfisher": 300, "crow": 380, "sparrow": 260,
                "parrot": 330, "owl": 400, "hen": 300, "duck": 340, "peacock": 440}.get(kind, 380)
        c = Canvas((-span * 0.9, -span - 60, span * 0.5, 80), ppu, 3)
        tipc = (40, 34, 30) if kind in ("raptor", "vulture", "crane") else shade(wing, 0.7)
        # primary feathers fanning out at the tip (separate "fingers" for the big birds)
        nf = 6 if kind in ("raptor", "vulture", "crane") else 5
        for k in range(nf):
            u = k / (nf - 1)
            base = (-span * (0.02 + 0.16 * u), -span * (0.62 - 0.1 * u))
            tip = (-span * (0.0 + 0.3 * u) + span * 0.04, -span * (1.0 - 0.18 * u))
            stroke(c, [base, ((base[0] + tip[0]) / 2 - 6, (base[1] + tip[1]) / 2), tip], span * 0.09, span * 0.025, tipc,
                   wmid=span * 0.1, ink=2.0)
        # the arm part of the wing: leading edge up from the shoulder, scalloped trailing edge
        wpts = [(26, 12), (34, -span * 0.3), (12, -span * 0.66), (-span * 0.12, -span * 0.72), (-span * 0.24, -span * 0.6),
                (-span * 0.32, -span * 0.42), (-span * 0.34, -span * 0.24), (-span * 0.26, -span * 0.06), (-60, 22)]
        wp = catmull(wpts, True, 6)
        c.poly(wp, wing, INK, 2.0)
        c.clipped(wp, lambda l: l.poly(catmull([(40, 20), (40, -span * 0.75), (-span * 0.06, -span * 0.75), (-span * 0.05, 20)], True, 4),
                                       light(wing, 0.18), None, 0))
        for k in range(5):
            y = -span * (0.1 + k * 0.12)
            c.line(catmull([(-span * 0.05, y + 10), (-span * 0.18, y + 4), (-span * 0.3, y + 12)], False, 4), rgba(shade(wing, 0.6)), 1.3)
        if kind == "pigeon":
            c.brush([(-10, -span * 0.25), (-span * 0.3, -span * 0.3)], 12, 8, color=(50, 50, 60))
        if kind == "kingfisher":
            c.clipped(wp, lambda l: l.poly([(40, 20), (40, -span), (-span * 0.08, -span), (-span * 0.08, 20)], (60, 170, 240), None, 0))
        self._add("b_wing", c, (0, 0))
        self.b_sh = rot(rx * 0.25, -ry * 0.6)
        # ---- head + neck (pivot at the neck base on the body)
        for mouth in ("X", "open"):
            self._bird2_head(mouth)
            if kind == "crane":
                self._bird2_head(mouth, fly=True)
        self.b_neck = rot(rx * 0.8, -ry * 0.55)
        if kind == "vulture":
            self.b_neck = rot(rx * 0.9, -ry * 0.2)

    def _bird2_head(self, mouth, fly=False):
        b = self.b
        kind = b["kind"]
        c = Canvas((-200, -520, 560, 160), self.ppu * self.size, 3)
        head = b["head"]
        hr = {"raptor": 52, "vulture": 40, "crane": 30, "pigeon": 44, "myna": 46, "kingfisher": 52, "crow": 44, "sparrow": 42,
              "parrot": 50, "owl": 84, "hen": 40, "duck": 44, "peacock": 30}.get(kind, 46)
        if kind == "owl":
            self._owl_head(c, b, hr, mouth)
            self._add(("headfly_" if fly else "head_") + mouth, c, (0, 0))
            return
        nl = 70 * b["neck"]
        if kind == "crane" and fly:
            # flying: the long neck stretched forward
            neck = catmull([(-10, 10), (90, -20), (200, -30), (300, -44)], False, 10)
            hx, hy = neck[-1][0] + 14, neck[-1][1] - 4
            stroke(c, neck, 42, 24, b["body"], wmid=28)
        elif kind == "crane":
            neck = catmull([(-10, 10), (30, -90), (-20, -190), (0, -290), (24, -nl * 0.8 - 230)], False, 10)
            hx, hy = neck[-1][0] + 14, neck[-1][1] - 6
            stroke(c, neck, 42, 24, b["body"], wmid=28)
        elif kind == "vulture":
            # bald pink head on a bare neck coming out of a pale feather ruff
            hx, hy = 150, -80
            stroke(c, catmull([(-10, 0), (70, -40), (hx - 30, hy + 20)], False, 8), 34, 22, head)
            c.poly(catmull([(-50, 40), (-60, -40), (0, -70), (60, -50), (70, 10), (20, 50)], True, 8), (214, 200, 176), INK, 2.0)
            for k in range(6):
                c.line([(-40 + k * 18, -50 + (k % 2) * 10), (-30 + k * 18, 20)], rgba((176, 160, 136)), 1.2)
        else:
            hx, hy = 40 + nl * 0.4, -60 - nl
            c.poly(catmull([(-60, 40), (-30, -40), (hx - hr * 0.6, hy), (hx + hr * 0.5, hy + hr * 0.4), (60, 40)], True, 6),
                   b["body"] if kind != "myna" else b["head"], INK, 2.0)
            if kind == "pigeon":
                c.poly(catmull([(-40, 20), (-20, -30), (hx - hr * 0.3, hy + hr * 0.6), (hx + hr * 0.3, hy + hr * 0.9), (50, 30)], True, 6),
                       (96, 150, 120), None, 0)
                c.poly(catmull([(-20, 10), (0, -10), (hx, hy + hr * 1.0), (40, 30)], True, 6), (150, 96, 160), None, 0)
            if kind == "raptor":
                c.poly(catmull([(-60, 40), (-30, -40), (hx - hr * 0.6, hy), (hx + hr * 0.5, hy + hr * 0.4), (60, 40)], True, 6),
                       head, INK, 2.0)
        bl = 100 * b["beak_len"]
        beak = b["beak"]
        # beak (upper and lower), drawn before the head so the head overlaps its base
        if kind == "duck":
            # a broad flat bill
            up = catmull([(hx + hr * 0.5, hy - hr * 0.2), (hx + hr * 0.6 + bl * 0.9, hy - hr * 0.05), (hx + hr * 0.6 + bl, hy + hr * 0.15),
                          (hx + hr * 0.5 + bl * 0.6, hy + hr * 0.2), (hx + hr * 0.5, hy + hr * 0.18)], True, 6)
            lo = [(hx + hr * 0.5, hy + hr * 0.2), (hx + hr * 0.5 + bl * 0.85, hy + hr * 0.24 + (bl * 0.12 if mouth == "open" else 0)),
                  (hx + hr * 0.5, hy + hr * 0.36)]
            c.poly(lo, shade(beak, 0.85), INK, 1.4)
            c.poly(up, beak, INK, 1.6)
            c.circle(hx + hr * 0.6 + bl * 0.35, hy - hr * 0.02, 3, shade(beak, 0.5), None, 0)          # the nostril
        elif kind in ("raptor", "vulture", "parrot"):
            if kind == "parrot":
                bl *= 0.8
            up = catmull([(hx + hr * 0.4, hy - hr * 0.35), (hx + hr * 0.4 + bl * 0.7, hy - hr * 0.3), (hx + hr * 0.4 + bl, hy + hr * 0.05),
                          (hx + hr * 0.4 + bl * 0.85, hy + hr * 0.5), (hx + hr * 0.4 + bl * 0.75, hy + hr * 0.18), (hx + hr * 0.4, hy + hr * 0.25)],
                         True, 6)
            lo = [(hx + hr * 0.4, hy + hr * 0.25), (hx + hr * 0.4 + bl * 0.7, hy + hr * 0.22), (hx + hr * 0.45, hy + hr * 0.45)]
            if mouth == "open":
                lo = [(x, y + (x - hx - hr * 0.4) * 0.35) for x, y in lo]
            c.poly(lo, shade(beak, 0.85), INK, 1.4)
            c.poly(up, beak, INK, 1.6)
            if kind == "raptor":
                c.poly(catmull([(hx + hr * 0.3, hy - hr * 0.4), (hx + hr * 0.55, hy - hr * 0.42), (hx + hr * 0.55, hy + hr * 0.25),
                                (hx + hr * 0.3, hy + hr * 0.25)], True, 4), (250, 214, 70), INK, 1.2)   # yellow cere
        else:
            thick = {"kingfisher": 0.22, "crane": 0.2, "pigeon": 0.2, "myna": 0.3, "crow": 0.34, "sparrow": 0.36, "hen": 0.28}.get(kind, 0.22) * hr
            gap = 0.12 if mouth == "open" else 0.0
            up = [(hx + hr * 0.6, hy - thick), (hx + hr * 0.6 + bl, hy - thick * 0.1 - bl * gap * 0.3), (hx + hr * 0.6, hy + thick * 0.3)]
            lo = [(hx + hr * 0.6, hy + thick * 0.2), (hx + hr * 0.6 + bl * 0.94, hy + thick * 0.15 + bl * gap), (hx + hr * 0.6, hy + thick)]
            c.poly(lo, shade(beak, 0.85), INK, 1.4)
            c.poly(up, beak, INK, 1.6)
            if kind == "pigeon":
                c.ellipse(hx + hr * 0.75, hy - thick * 0.7, hr * 0.18, hr * 0.12, (240, 236, 230), INK, 0.8)   # white cere
        # head
        hp = ellipse_pts(hx, hy, hr * 1.02, hr * 0.92, 40)
        if kind == "raptor":
            hp = catmull([(hx - hr, hy + hr * 0.2), (hx - hr * 0.7, hy - hr * 0.8), (hx + hr * 0.3, hy - hr * 0.95), (hx + hr * 0.75, hy - hr * 0.4),
                          (hx + hr * 0.6, hy + hr * 0.5), (hx - hr * 0.2, hy + hr * 0.8)], True, 8)
        c.poly(hp, head, INK, 2.0)
        if kind == "kingfisher":
            c.clipped(hp, lambda l: l.ellipse(hx + hr * 0.1, hy + hr * 0.35, hr * 0.75, hr * 0.28, b["belly"], None, 0))
            c.clipped(hp, lambda l: l.ellipse(hx - hr * 0.6, hy + hr * 0.7, hr * 0.4, hr * 0.35, (250, 250, 246), None, 0))
            for k in range(5):
                c.circle(hx - hr * 0.5 + k * hr * 0.22, hy - hr * 0.55 + (k % 2) * 6, 4, (120, 210, 250), None, 0)
        if kind == "crane":
            c.brush([(hx - hr * 0.6, hy - hr * 0.3), (hx - hr * 2.4, hy - hr * 0.1)], 6, 1, color=(240, 240, 236))   # breeding plume
        if kind == "sparrow":
            def face(l):
                l.ellipse(hx + hr * 0.1, hy + hr * 0.35, hr * 0.7, hr * 0.32, (240, 236, 228), None, 0)      # pale cheek
                l.brush([(hx - hr * 0.9, hy - hr * 0.1), (hx + hr * 0.1, hy - hr * 0.25)], hr * 0.22, hr * 0.12, color=(130, 74, 40))  # chestnut stripe
            c.clipped(hp, face)
            c.poly(catmull([(hx + hr * 0.35, hy + hr * 0.45), (hx + hr * 0.6, hy + hr * 0.6), (hx + hr * 0.2, hy + hr * 1.5),
                            (hx - hr * 0.2, hy + hr * 1.1)], True, 6), (26, 24, 24), None, 0)                   # the black bib
        if kind == "hen":
            # red comb on top, red wattle under the beak, a red face
            comb = [(hx - hr * 0.6, hy - hr * 0.7)]
            for k in range(4):
                comb += [(hx - hr * 0.45 + k * hr * 0.3, hy - hr * (1.5 if k % 2 == 0 else 1.25)), (hx - hr * 0.3 + k * hr * 0.3, hy - hr * 0.85)]
            comb += [(hx + hr * 0.6, hy - hr * 0.7)]
            c.poly(catmull(comb, True, 4), (214, 36, 36), INK, 1.6)
            c.poly(catmull([(hx + hr * 0.55, hy + hr * 0.35), (hx + hr * 0.85, hy + hr * 0.6), (hx + hr * 0.7, hy + hr * 1.2),
                            (hx + hr * 0.45, hy + hr * 0.9)], True, 6), (214, 36, 36), INK, 1.4)
            c.clipped(hp, lambda l: l.ellipse(hx + hr * 0.35, hy - hr * 0.1, hr * 0.45, hr * 0.38, (228, 80, 70), None, 0))
        if kind == "peacock":
            # the crest: a fan of bare shafts with blue tips, and white lines across the face
            for k in range(6):
                a = -1.9 + k * 0.16
                tx, ty = hx - hr * 0.1 + math.cos(a) * hr * 2.0, hy - hr * 0.6 + math.sin(a) * hr * 2.0
                c.line([(hx - hr * 0.1, hy - hr * 0.7), (tx, ty)], rgba((40, 50, 60)), 2.0)
                c.circle(tx, ty, hr * 0.16, (30, 110, 210), INK, 0.8)
            c.clipped(hp, lambda l: l.line([(hx - hr * 0.2, hy - hr * 0.45), (hx + hr * 0.6, hy - hr * 0.35)], rgba((250, 250, 250)), 4))
            c.clipped(hp, lambda l: l.line([(hx - hr * 0.1, hy + hr * 0.2), (hx + hr * 0.6, hy + hr * 0.1)], rgba((250, 250, 250)), 4))
        if kind == "parrot":
            # the rose-ringed parakeet: a black and pink ring round the neck
            ring = catmull([(hx - hr * 0.9, hy + hr * 0.4), (hx - hr * 0.3, hy + hr * 1.05), (hx + hr * 0.45, hy + hr * 0.75)], False, 6)
            c.line(ring, rgba((24, 22, 26)), 7)
            c.line([(x + 2, y + 7) for x, y in ring], rgba((236, 120, 150)), 5)
        if kind == "vulture":
            c.clipped(hp, lambda l: l.ellipse(hx - hr * 0.2, hy - hr * 0.9, hr, hr * 0.4, (60, 46, 36), None, 0))   # dark down on the crown
        # eye
        ex, ey = hx + hr * 0.3, hy - hr * 0.2
        if kind == "myna":
            c.poly(catmull([(ex - hr * 0.35, ey), (ex, ey - hr * 0.3), (ex + hr * 0.4, ey - hr * 0.05), (ex + hr * 0.1, ey + hr * 0.35),
                            (ex - hr * 0.3, ey + hr * 0.25)], True, 6), (248, 204, 40), None, 0)
        er = hr * (0.24 if kind in ("raptor", "pigeon", "myna") else 0.2)
        if kind == "parrot":
            c.circle(ex, ey, er * 1.5, (214, 80, 70), None, 0)                                     # the red eye-ring
        c.circle(ex, ey, er, b["eye"] if kind in ("raptor", "pigeon", "crane", "parrot", "hen") else (252, 252, 250), INK, 1.2)
        c.circle(ex + er * 0.2, ey, er * 0.55, (16, 12, 10), None, 0)
        c.circle(ex - er * 0.1, ey - er * 0.35, er * 0.22, (255, 255, 255), None, 0)
        if kind == "raptor":
            # fierce brow ridge
            c.brush(catmull([(ex - er * 1.6, ey - er * 1.3), (ex, ey - er * 1.5), (ex + er * 1.8, ey - er * 0.7)], False, 5), 2.0, 1.0, 5.0)
        self._add(("headfly_" if fly else "head_") + mouth, c, (0, 0))

    def _owl_head(self, c, b, hr, mouth):
        """🦉 an owl looks at you: a big round head turned to the front, a pale facial disc round two large yellow
        eyes, a small hooked beak between them (the spotted owlet of Indian villages: white spots on the crown)"""
        hx, hy = 30, -hr * 0.55
        head = b["head"]
        c.ellipse(hx, hy, hr * 1.05, hr * 0.95, head, INK, 2.2)
        c.clipped(ellipse_pts(hx, hy, hr * 1.05, hr * 0.95, 40), lambda l: [l.circle(hx - hr * 0.7 + k * hr * 0.28, hy - hr * 0.72 + (k % 2) * 10,
                                                                                   5, (240, 232, 214), None, 0) for k in range(6)])
        for side in (-1, 1):
            ex = hx + side * hr * 0.42
            ey = hy + hr * 0.02
            c.ellipse(ex, ey, hr * 0.44, hr * 0.42, (234, 222, 196), shade(head, 0.7), 1.2)       # the facial disc
            c.circle(ex, ey, hr * 0.27, b["eye"], INK, 1.6)
            c.circle(ex, ey + 1, hr * 0.15, (14, 10, 8), None, 0)
            c.circle(ex - hr * 0.06, ey - hr * 0.08, hr * 0.05, (255, 255, 255), None, 0)
        # the white "eyebrows" meeting above the beak
        c.line(catmull([(hx - hr * 0.8, hy - hr * 0.3), (hx, hy - hr * 0.42), (hx + hr * 0.8, hy - hr * 0.3)], False, 6), rgba((248, 244, 236)), 5)
        open_ = mouth == "open"
        c.poly([(hx - hr * 0.1, hy + hr * 0.25), (hx + hr * 0.1, hy + hr * 0.25), (hx, hy + hr * (0.6 if not open_ else 0.5))],
               b["beak"], INK, 1.2)
        if open_:
            c.poly([(hx - hr * 0.08, hy + hr * 0.55), (hx + hr * 0.08, hy + hr * 0.55), (hx, hy + hr * 0.68)], shade(b["beak"], 0.8), INK, 1.0)

    def _bird2_draw(self, dst, root, t, moving, talking, mouth, alpha, mk):
        b = self.b
        s = self.size
        kind = b["kind"]
        rootb = mul(root, S(s))

        def put(name, m, sy=1.0):
            img, (px, py), ppu = self.sprites[name]
            mm = m if sy == 1.0 else mul(m, S(1.0, sy))
            blit(dst, img, mul(mm, mul(S(1.0 / ppu), T(-px, -py))), alpha)

        by = self.b_by
        if moving and self.base in WALKERS:
            # 🐔 walking on the ground: the body rocks and bobs with each step (a duck waddles), the head jerks forward
            st = t * (3.2 if kind != "peacock" else 2.0)
            rock = (0.09 if kind == "duck" else 0.04) * math.sin(2 * math.pi * st)
            bob = 6 * abs(math.sin(2 * math.pi * st))
            put("b_legs", mul(rootb, mul(T(0, -self.b_Lg), R(0.18 * math.sin(2 * math.pi * st)))))
            body = mul(rootb, mul(T(0, by - bob), R(rock)))
            put("b_body", body)
            nx, ny = self.b_neck
            jerk = 10 * max(0.0, math.sin(2 * math.pi * st)) if kind == "hen" else 0.0
            put(mk, mul(body, T(nx + jerk, ny)))
            return
        if moving:
            # flying: up in the air, body tilted level, wings flapping (big birds glide between flaps)
            f = b["flap"]
            ph = t * f
            if kind in ("raptor", "vulture"):
                u = (ph % 2.0) / 2.0
                flap = math.sin(2 * math.pi * u * 2) if u < 0.5 else 0.25 * math.sin(t * 2.0)
            else:
                flap = math.sin(2 * math.pi * ph)
            lift = -(220 + 0.5 * self.b_Lg) - 20 * math.sin(2 * math.pi * ph + 1.2)
            body = mul(rootb, mul(T(0, by + lift), R(0.18 - b["tilt"] * 0.7)))
            sx, sy = self.b_sh
            wk = 0.35 + 0.75 * flap      # +1.1 up .. -0.4 down (flipped)
            put("b_wing", mul(body, mul(T(sx - 30, sy), R(-0.15))), sy=max(-0.75, min(1.1, wk)) * 0.9)
            if kind == "crane":
                # long legs trail behind in flight
                put("b_legs", mul(body, mul(T(-60, 60), R(1.45))))
            put("b_body", body)
            nx, ny = self.b_neck
            hm = mul(body, mul(T(nx, ny), R(-0.12)))
            put(("headfly_" + mk[5:]) if kind == "crane" else mk, hm)
            put("b_wing", mul(body, mul(T(sx, sy), R(-0.05))), sy=max(-0.85, min(1.1, wk)))
            return
        bob = 3 * math.sin(t * 2.2)
        put("b_legs", mul(rootb, T(0, -self.b_Lg)))
        body = mul(rootb, mul(T(0, by + bob * 0.3), R(0.02 * math.sin(t * 1.3))))
        put("b_body", body)
        nx, ny = self.b_neck
        # head: small bob, an occasional quick look around, nodding while talking
        look = 0.12 * math.sin(t * 0.9) * (1 if int(t / 2.7) % 2 else -1) if kind != "crane" else 0.04 * math.sin(t * 0.7)
        nod = 0.08 * math.sin(t * 9) if talking else 0.0
        put(mk, mul(body, mul(T(nx, ny + bob), R(look + nod))))

    def _snake_draw(self, dst, root, t, moving, talking, mouth, alpha, dist, action):
        """cobra: S-curves on the ground; front raised with the hood spread when standing still, slithering when moving"""
        col, belly = self.col, self.belly
        dark = shade(col, 0.6)
        ss = 2
        c = Canvas((-700, -560, 520, 80), self.ppu, ss)
        n = 70
        raised = not moving and action not in ("sleep", "sit")
        pts, ws = [], []
        Ls = 1000.0
        if not raised:
            d = dist if (moving and dist is not None) else t * 40
            lam = 420.0
            for i in range(n):
                u = i / (n - 1)                     # 0 tail .. 1 head
                x = -560 + 900 * u
                amp = 46 * (0.4 + 0.6 * math.sin(math.pi * min(1.0, u * 1.25))) * (1 - 0.7 * max(0.0, u - 0.85) / 0.15)
                y = amp * math.sin(2 * math.pi * (x + d) / lam)
                w = 6 + 40 * math.sin(math.pi * min(1.0, u ** 0.8)) ** 0.7
                if u > 0.9:
                    w = max(w, 28)
                pts.append((x, -w * 0.5 - 4 + y * 0.55))
                ws.append(w)
            head_ang = math.atan2(pts[-1][1] - pts[-4][1], pts[-1][0] - pts[-4][0])
        else:
            sway = 14 * math.sin(t * 1.6) + (10 * math.sin(t * 7) if talking else 0.0)
            ground = int(n * 0.62)
            for i in range(ground):
                u = i / (ground - 1)
                x = -520 + 470 * u
                y = 55 * math.sin(2 * math.pi * (u * 1.35) + 0.6) * (0.5 + 0.5 * u)
                w = 6 + 38 * math.sin(math.pi * 0.5 * min(1.0, u * 1.6))
                pts.append((x, -w * 0.5 - 4 + y * 0.5))
                ws.append(w)
            x0, y0 = pts[-1]
            rise = n - ground
            for i in range(1, rise + 1):
                u = i / rise
                x = x0 + 70 * math.sin(math.pi * 0.5 * u) + sway * u * u
                y = y0 - 360 * (u ** 0.9)
                w = 44 - 10 * u
                pts.append((x, y))
                ws.append(w)
            head_ang = 0.0
        tp = tube(pts, ws)
        # ink outline, then the body, the cream belly side, dark bands
        c.poly(tp, col, INK, 2.4)
        c.clipped(tp, lambda l: l.poly(tube([(x, y + w * 0.32) if not raised or i < int(n * 0.62) else (x + w * 0.3, y)
                                             for i, ((x, y), w) in enumerate(zip(pts, ws))], [w * 0.45 for w in ws]),
                                       belly, None, 0))
        c.clipped(tp, lambda l: l.poly(tube([(x, y - w * 0.3) for (x, y), w in zip(pts, ws)], [w * 0.3 for w in ws]),
                                       light(col, 0.15), None, 0))

        def bands(l):
            for i in range(4, len(pts) - 6, 5):
                (x0, y0), (x1, y1) = pts[i - 1], pts[i + 1]
                dx, dy = x1 - x0, y1 - y0
                ln = math.hypot(dx, dy) or 1.0
                nx, ny = -dy / ln, dx / ln
                w = ws[i] * 0.7
                x, y = pts[i]
                l.line([(x - nx * w, y - ny * w), (x + nx * w, y + ny * w)], rgba(dark, 200), max(3.0, ws[i] * 0.22))
        c.clipped(tp, bands)
        hx, hy = pts[-1]
        if raised:
            # the spread hood (seen from the front), with the throat bands, then the head on top, looking right
            hood = catmull([(hx - 8, hy + 150), (hx - 66, hy + 80), (hx - 74, hy - 10), (hx - 40, hy - 70), (hx + 8, hy - 84),
                            (hx + 56, hy - 70), (hx + 86, hy - 10), (hx + 72, hy + 80), (hx + 18, hy + 150)], True, 8)
            c.poly(hood, col, INK, 2.4)
            inner = catmull([(hx + 2, hy + 140), (hx - 44, hy + 74), (hx - 48, hy - 6), (hx + 8, hy - 60), (hx + 62, hy - 6),
                             (hx + 54, hy + 74)], True, 8)
            c.poly(inner, belly, None, 0)
            for k in range(3):
                yy = hy + 20 + k * 34
                c.clipped(inner, lambda l, yy=yy: l.brush([(hx - 60, yy), (hx + 70, yy - 6)], 9, 9, color=shade(col, 0.75)))
            c.line(catmull([(hx - 66, hy + 80), (hx - 40, hy - 50), (hx + 8, hy - 78)], False, 6), rgba(dark), 2.0)
            hx2, hy2 = hx + 16, hy - 92
            ang = -0.05 + 0.06 * math.sin(t * 1.6)
        else:
            hx2, hy2 = hx + 20 * math.cos(head_ang), hy + 20 * math.sin(head_ang) - 4
            ang = head_ang * 0.6
        ca, sa = math.cos(ang), math.sin(ang)

        def H(x, y):
            return (hx2 + x * ca - y * sa, hy2 + x * sa + y * ca)
        # tongue flick (or open mouth with fangs while talking / hissing)
        if talking and mouth not in ("X", "A") and int(t * 8) % 2 == 0:
            c.poly([H(10, 6), H(64, 4), H(52, 26), H(10, 18)], (150, 40, 50), INK, 1.4)
            c.poly([H(46, 6), H(50, 18), H(54, 6)], (250, 248, 240), None, 0)
        elif (t % 1.6) < 0.35:
            fl = 30 + 16 * math.sin((t % 1.6) / 0.35 * math.pi)
            c.line([H(56, 8), H(56 + fl, 8)], rgba((200, 30, 50)), 3)
            c.line([H(56 + fl, 8), H(66 + fl, 0)], rgba((200, 30, 50)), 2.4)
            c.line([H(56 + fl, 8), H(66 + fl, 16)], rgba((200, 30, 50)), 2.4)
        headp = catmull([H(-34, -6), H(-10, -24), H(30, -22), H(62, -6), H(64, 8), H(36, 18), H(-10, 20), H(-34, 10)], True, 8)
        c.poly(headp, col, INK, 2.2)
        c.clipped(headp, lambda l: l.poly([H(-60, 8), H(80, 6), H(80, 40), H(-60, 40)], belly, None, 0))
        c.ellipse(*H(26, -8), 8, 7, (236, 200, 60), INK, 1.0, rot=ang)
        c.ellipse(*H(27, -8), 2.0, 5.5, (16, 12, 10), None, 0, rot=ang)
        c.brush([H(10, -18), H(36, -16)], 1.0, 2.0, color=INK)          # brow scale: a stern look
        c.circle(*H(56, -2), 2.0, (20, 16, 14), None, 0)
        blit(dst, c.result(), mul(root, mul(S(1.0 / self.ppu), T(*[-v for v in c.origin_px(0, 0)]))), alpha)

    # ------------------------------------------------------------------ ghost (bhoot)
    def _ghost(self):
        """A ghost of the old ghost stories, not a bed sheet with two holes (it looked like an apron hung up to dry):
        a gaunt, pale figure in a torn shroud that ends in drifting wisps instead of legs, a skull-thin face with
        hollow eye sockets and glowing pupils, a wide mouth with teeth, long wild hair, and two bony arms with long
        fingers reaching forward. Pieces: body, arm (drawn once, used for both arms), head with the mouth shut / open."""
        gk = getattr(self, "ghost_kind", "skeleton")
        pale, dusk = {"shadow": ((30, 34, 48), (16, 18, 28)), "wraith": ((190, 212, 196), (128, 156, 140)),
                      "veiled": ((232, 234, 228), (176, 184, 186))}.get(gk, ((214, 226, 228), (150, 170, 180)))
        hair = (26, 30, 38) if gk != "shadow" else (14, 16, 24)
        hollow = (16, 18, 26) if gk != "shadow" else (6, 8, 14)
        glow = {"shadow": (170, 226, 255), "wraith": (190, 255, 170)}.get(gk, (255, 232, 140))
        edge = INK if gk != "shadow" else (8, 10, 16, 255)        # a shadow has no drawn outline: it is one dark shape
        # ---- body: narrow shoulders, sunken chest, the shroud torn into tails that thin out into mist
        c = Canvas((-300, -700, 300, 60), self.ppu, 3)
        for k, (x0, w0, y1, dx) in enumerate(((-130, 70, 10, -70), (-30, 90, 30, -10), (80, 76, -10, 60))):
            c.poly(catmull([(x0 - w0 / 2, -260), (x0 + w0 / 2, -260), (x0 + w0 * 0.3 + dx * 0.5, -130), (x0 + dx, y1),
                            (x0 - w0 * 0.3 + dx * 0.4, -130)], True, 8), rgba(pale, 150), None, 0)        # the wisps
        robe = [(-96, -650), (100, -650), (150, -560), (120, -420), (150, -300), (176, -214), (120, -236), (84, -170), (40, -230),
                (-6, -160), (-50, -226), (-100, -166), (-140, -232), (-186, -206), (-150, -310), (-126, -430), (-150, -560)]
        body = catmull(robe, True, 6)
        c.poly(body, pale, edge, 2.2)
        c.clipped(body, lambda l: l.poly([(-320, -700), (-70, -700), (-40, -420), (-90, -150), (-320, -150)], dusk, None, 0))
        if gk == "shadow":
            # darkness clings to it: soft dark mist round the lower body instead of cloth folds and ribs
            for (mx, my, mr) in ((-150, -230, 90), (120, -210, 96), (-20, -150, 110), (70, -320, 70), (-110, -360, 64), (10, -60, 80)):
                c.circle(mx, my, mr, rgba(dusk, 44), None, 0)
        for (xa, ya, xb, yb) in ():         # (the folds of the cloth are drawn below, for the ghosts that wear one)
            c.brush(catmull([(xa, ya), ((xa + xb) / 2 + 10, (ya + yb) / 2), (xb, yb)], False, 6), 1.2, 0.6, color=shade(dusk, 0.8))   # folds
        for k in range(4 if gk in ("skeleton", "wraith") else 0):                  # the ribs showing through the cloth
            c.brush(catmull([(-46, -590 + k * 30), (4, -578 + k * 30), (54, -590 + k * 30)], False, 5), 0.8, 0.8, color=shade(dusk, 0.72))
        if gk != "shadow":
            for (xa, ya, xb, yb) in ((-40, -560, -20, -330), (30, -600, 50, -300), (90, -540, 96, -340), (-96, -480, -110, -300)):
                c.brush(catmull([(xa, ya), ((xa + xb) / 2 + 10, (ya + yb) / 2), (xb, yb)], False, 6), 1.2, 0.6, color=shade(dusk, 0.8))   # folds
        self._add("body", c, (0, 0))
        # ---- an arm: thin upper arm, sharp elbow, long forearm, a hand with long bony fingers (pivot at the shoulder)
        c = Canvas((-60, -200, 330, 160), self.ppu, 3)
        stroke(c, [(0, 0), (60, 60), (120, 96)], 30, 22, pale)
        stroke(c, [(120, 96), (190, 40), (236, -30)], 22, 16, pale)
        c.circle(120, 96, 14, dusk, INK, 1.4)
        for k, (fx, fy) in enumerate(((300, -110), (318, -70), (320, -28), (300, 10))):
            stroke(c, [(236, -30), ((236 + fx) / 2 + 6, (-30 + fy) / 2 - 8), (fx, fy)], 9, 3, pale, ink=1.8)
        stroke(c, [(236, -30), (250, -84), (240, -126)], 9, 3, pale, ink=1.8)       # the thumb
        self._add("arm", c, (0, 0))
        # ---- head: long hair behind, a thin skull-like face, hollow eyes that glow, the jaw dropping when it speaks
        for mouth in ("X", "open"):
            c = Canvas((-250, -330, 250, 330), self.ppu, 3)
            strands = [(-150, 300, -70), (-112, 250, -40), (-70, 318, -18), (96, 270, 30), (136, 316, 60), (170, 240, 84), (-180, 210, -96)]
            for (hx, hy, lean) in strands:
                c.poly(catmull([(hx * 0.5 - 26, -150), (hx * 0.5 + 26, -150), (hx + 22, hy * 0.45), (hx + lean * 0.5, hy),
                                (hx - 20, hy * 0.5)], True, 6), hair, None, 0)
            c.poly(catmull([(-150, -120), (-120, -230), (-30, -280), (70, -268), (140, -200), (156, -90), (150, 60), (-150, 70)], True, 8),
                   hair, INK, 2.0)
            drop = 26 if mouth == "open" else 0
            face = catmull([(-96, -150), (-40, -196), (50, -196), (104, -150), (112, -40), (86, 44), (52, 104 + drop), (0, 124 + drop),
                            (-50, 104 + drop), (-84, 44), (-104, -40)], True, 8)
            c.poly(face, pale, edge, 2.2)
            c.clipped(face, lambda l: l.poly([(-200, -220), (-52, -220), (-36, 40), (-64, 160), (-200, 160)], dusk, None, 0))
            if gk == "shadow":
                # no face at all - only two burning eyes in the dark (and a thin glowing slit when it speaks)
                for ex in (-44, 50):
                    c.circle(ex + 4, -58, 34, rgba(glow, 46), None, 0)
                    c.ellipse(ex + 4, -58, 22, 13, glow, None, 0, rot=0.22 if ex < 0 else -0.22)
                    c.ellipse(ex + 4, -58, 9, 6, (255, 255, 255), None, 0)
                if mouth == "open":
                    c.poly(catmull([(-40, 70), (0, 64), (40, 70), (0, 92)], True, 5), rgba(glow, 190), None, 0)
                self._add("head_" + mouth, c, (0, 0))
                continue
            if gk == "veiled":
                # the face is hidden: long wet hair hangs over it like a veil - one eye looks out between the strands
                c.circle(50, -56, 24, rgba(glow, 80), None, 0)
                c.ellipse(50, -56, 16, 12, glow, None, 0)
                c.circle(52, -55, 4, (120, 20, 20), None, 0)
                for (vx, vw, vy) in ((-92, 44, 150), (-52, 40, 190), (-14, 42, 170), (20, 22, 120), (84, 36, 180)):
                    c.poly(catmull([(vx, -190), (vx + vw, -190), (vx + vw + 6, vy * 0.5), (vx + vw * 0.5, vy + drop), (vx - 6, vy * 0.5)], True, 6),
                           hair, None, 0)
                if mouth == "open":
                    c.poly(catmull([(-30, 78), (0, 72), (30, 78), (0, 104)], True, 5), hollow, None, 0)
                self._add("head_" + mouth, c, (0, 0))
                continue
            for sx in (-1, 1):                                                     # sunken cheeks
                c.brush(catmull([(sx * 78, 6), (sx * 50, 44), (sx * 44, 86 + drop * 0.5)], False, 5), 1.4, 0.6, color=shade(dusk, 0.7))
            for ex in (-44, 50):
                c.ellipse(ex, -62, 34, 40, hollow, INK, 1.6, rot=0.18 if ex < 0 else -0.18)
                c.circle(ex + 6, -56, 20, rgba(glow, 70), None, 0)
                c.circle(ex + 6, -56, 9, glow, None, 0)
                c.circle(ex + 6, -56, 3.4, (150, 40, 20), None, 0)
                c.brush([(ex - 40, -112 - (10 if ex > 0 else 0)), (ex + 34, -100 + (12 if ex < 0 else -4))], 4.0, 1.4, color=hair)   # heavy brows
            c.poly([(-6, -8), (12, -8), (22, 26), (4, 34), (-14, 26)], hollow, None, 0)                # the nose hole
            mw, mh = (56, 30 + drop) if mouth == "open" else (60, 12)
            mpts = catmull([(-mw, 62), (0, 56), (mw, 62), (mw * 0.8, 62 + mh), (0, 68 + mh), (-mw * 0.8, 62 + mh)], True, 6)
            c.poly(mpts, hollow, INK, 1.6)
            for k in range(-3, 4):                                                 # the teeth
                tx = k * mw * 0.24
                c.poly([(tx - 6, 61), (tx + 6, 61), (tx + 3, 61 + (14 if mouth == "open" else 7)), (tx - 3, 61 + (14 if mouth == "open" else 7))],
                       (236, 232, 214), None, 0)
                if mouth == "open":
                    c.poly([(tx - 5, 66 + mh), (tx + 5, 66 + mh), (tx + 2, 54 + mh), (tx - 2, 54 + mh)], (226, 222, 204), None, 0)
            self._add("head_" + mouth, c, (0, 0))

    # ------------------------------------------------------------------ draw
    def draw(self, dst, root, t, moving, talking, mouth, alpha=1.0, dist=None, action=None):
        mk = "head_open" if talking and mouth not in ("X", "A") and int(t * 8) % 2 == 0 else "head_X"

        def put(name, m):
            img, (px, py), ppu = self.sprites[name]
            blit(dst, img, mul(m, mul(S(1.0 / ppu), T(-px, -py))), alpha)

        if self.kind == "fauna":
            import fauna
            img, (px, py), ppu = fauna.frame(self, t, moving, talking, mouth, dist, action)
            blit(dst, img, mul(root, mul(S(1.0 / ppu), T(-px, -py))), alpha)
            return
        if self.kind == "avian":
            import birds2d
            img, (px, py), ppu = birds2d.frame(self, t, moving, talking, mouth, dist, action)
            blit(dst, img, mul(root, mul(S(1.0 / ppu), T(-px, -py))), alpha)
            return
        if self.kind == "snake":
            import snake2d
            img, (px, py), ppu = snake2d.frame(self, t, moving, talking, mouth, dist, action)
            blit(dst, img, mul(root, mul(S(1.0 / ppu), T(-px, -py))), alpha)
            return
        if self.kind == "fish":
            import fish2d
            wet = bool(getattr(self, "in_water", False))
            img, (px, py), ppu = fish2d.frame(self, t, moving, talking, mouth, dist, action, in_water=wet)
            # (in the water it hangs under the surface; out of it, it lies on the ground)
            lift = 0.0 if wet else -self.fishs["D"] * 0.95
            blit(dst, img, mul(root, mul(T(0, lift), mul(S(1.0 / ppu), T(-px, -py)))), alpha)
            return
        if self.kind == "bird2":
            self._bird2_draw(dst, root, t, moving, talking, mouth, alpha, mk)
            return
        if self.kind == "ghost":
            # it hangs in the air and drifts: the body sways slowly, the arms reach and sink in turn, the head tilts
            # (and jerks a little when it speaks), the hair and wisps follow the sway
            gk = getattr(self, "ghost_kind", "skeleton")
            # (unnatural proportions: the wraith is drawn out tall and thin with over-long arms, the shadow has long
            # arms too and sways more, like smoke)
            bw, bh = {"wraith": (0.8, 1.2), "shadow": (1.0, 1.04)}.get(gk, (1.0, 1.0))
            arm_k = {"wraith": 1.4, "shadow": 1.22}.get(gk, 1.0)
            sway = 0.09 if gk == "shadow" else 0.05
            fl = mul(root, mul(T(0, -70 - 30 * math.sin(t * 2.0)), mul(R(sway * math.sin(t * 1.1)), S(bw, bh))))
            reach = 0.5 if action in ("angry", "scared", "fight", "point") or talking else 0.0
            put("arm", mul(fl, mul(T(-70, -600), mul(R(0.10 - reach * 0.5 + 0.10 * math.sin(t * 1.4 + 1.2)), S(arm_k / bw, arm_k / bh)))))   # the far arm, behind
            put("body", fl)
            put(mk, mul(fl, mul(T(10, -740), mul(R(0.07 * math.sin(t * 0.9 + 0.6) + (0.04 * math.sin(t * 11) if talking else 0.0)),
                                                 S(1.0 / bw * (0.92 if gk == "wraith" else 1.0), 1.0 / bh * (1.18 if gk == "wraith" else 1.0))))))
            put("arm", mul(fl, mul(T(60, -610), mul(R(0.28 - reach * 0.55 + 0.12 * math.sin(t * 1.4)), S(arm_k / bw, arm_k / bh)))))
            return
        if self.kind == "bird":
            if action == "fly" and moving:
                # 🐦 flying is done in the air: the bird is up above the ground, tipped forward, rising and sinking a
                # little, its body beating with the wings. (A "flying" crow used to hop along the ground on its legs.)
                s = self.size
                up = -430 * s - 36 * math.sin(t * 2.2)
                beat = 1.0 + 0.11 * math.sin(t * 15)
                put("body", mul(root, mul(T(0, up), mul(R(-0.14), S(1.0, beat)))))
                put(mk, mul(root, mul(T(104 * s, -206 * s + up), R(-0.08))))
                return
            hop = -abs(math.sin(t * 9)) * 30 if moving else 0
            put("body", mul(root, T(0, hop)))
            s = self.size
            put(mk, mul(root, mul(T(110 * s, -190 * s + hop + 6 * math.sin(t * 3)), R(0.06 * math.sin(t * 2.3)))))
            return
        # legs move with the distance travelled, so paws don't slide on the ground
        if moving and dist is not None:
            ph = (dist / max(60.0, self.bl * 1.5)) % 1.0 * 2 * math.pi
        else:
            period = 0.6 if moving else 1.0
            ph = (t % period) / period * 2 * math.pi
        amp = 0.45 if moving else 0.0
        bl, L, by = self.bl, self.L, self.body_y
        if action in ("sleep", "sit") and not moving:
            # 🐄 an animal that sits or sleeps LIES DOWN: the body sinks onto the ground, the legs are folded forward
            # along it; asleep the head rests low on the forelegs, sitting it stays up and looks about. (It used to
            # stand exactly as when awake - a "sleeping" cow stood in the field.)
            drop = L * 0.80
            breath = 3.0 * math.sin(t * 1.5)
            for x in (-bl * 0.55, bl * 0.55):
                put("leg_far", mul(root, mul(T(x + 20, -L + drop + L * 0.86), R(-1.32))))
            put("body", mul(root, T(0, drop + breath)))
            for x in (-bl * 0.6, bl * 0.6):
                put("leg_near", mul(root, mul(T(x, -L + drop + L * 0.9), R(-1.36))))
            if action == "sleep":
                put("head_X", mul(root, mul(T(bl * 0.86, by + drop + L * 0.42 + breath * 0.5), R(0.42))))
            else:
                put(mk, mul(root, mul(T(bl * 0.8, by - 20 + drop + breath), R(0.05 * math.sin(t * (6 if talking else 1.2))))))
            return
        bob = -abs(math.sin(ph)) * 10 if moving else 2 * math.sin(t * 2)
        for (x, name, sgn) in ((-bl * 0.55, "leg_far", 1), (bl * 0.55, "leg_far", -1)):
            put(name, mul(root, mul(T(x + 20, -L + bob), R(amp * sgn * math.sin(ph)))))
        put("body", mul(root, T(0, bob)))
        for (x, name, sgn) in ((-bl * 0.6, "leg_near", -1), (bl * 0.6, "leg_near", 1)):
            put(name, mul(root, mul(T(x, -L + bob), R(amp * sgn * math.sin(ph)))))
        nod = 0.05 * math.sin(t * (6 if talking else 1.5))
        put(mk, mul(root, mul(T(bl * 0.8, by - 20 + bob), R(nod))))

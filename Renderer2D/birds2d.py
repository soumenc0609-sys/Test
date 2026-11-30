"""
🐦 Birds drawn from their real build (2026-11-23, the user: "all the animals and birds structure not good … look at
the real pictures, then write the code so that it draws them right").

Every bird here was laid out against photographs of the Indian species the stories mean - the house crow with its
grey neck, the rose-ringed parakeet, the house sparrow, the Indian peafowl, the spotted owlet, the desi hen (and the
rooster), the white village duck, the white-throated kingfisher (মাছরাঙা), the great egret (বক), the white-rumped
vulture, the common myna, the rock pigeon and a brown eagle. The photographs were only looked at; nothing of them is
in here - each bird is built from its own measurements:

  * the body is an egg carried at the angle that bird carries it (a duck level like a boat, a parakeet upright)
  * neck and head in their true proportion, each with its own beak (cone, dagger, hook, flat bill)
  * the folded wing with its rows of coverts and long flight feathers, the tail of that bird
  * legs with the feathered thigh, the bare shank bending BACK at the ankle, three toes forward and one behind
    (a web between them on the duck, talons on the birds of prey)
  * it stands and looks about in quick jerks (as birds do), pecks at the ground, walks or hops with stepping feet,
    sits down on its folded legs, sleeps with the head drawn in or tucked back, and flies with the wings going up
    and down - bending at the tip, seen from below when raised and from above when lowered

One picture is drawn per pose and kept (like fauna.py), so a walk or a wing-beat is drawn once.
Bird units: the generic body is 300 long; ground at y = 0, facing right. Stage units = bird units x size.
"""
import math
import zlib

from PIL import Image, ImageChops, ImageDraw

from draw import INK, Canvas, catmull, ellipse_pts, light, mix, rgba, shade

OW = 2.6

WHITE = (248, 248, 244)


def _hex(top, default):
    try:
        t = top.lstrip("#")
        return tuple(int(t[i:i + 2], 16) for i in (0, 2, 4))
    except Exception:
        return default


# ------------------------------------------------------------------------------------------------ the birds
#   rx, ry      half length / half depth of the body          tilt     angle the body is carried at (- = head up)
#   neck        (length, width at the body, width at the head, bend of the S-curve)
#   hr          head radius; hs = (longer, flatter)           beak     (kind, length, depth, arch, hook)
#   tail        (kind, length, width, angle to the body)      wing     length of the folded wing in body half-lengths
#   tib, tars   feathered thigh / bare shank                  hipx     where the legs come out (in rx, - = further back)
#   span        length of one open wing                       flap     wing-beats a second
#   moves       "walk" / "hop" on the ground, or "fly" (it takes to the air whenever it goes anywhere)
SPEC = {
    "crow": dict(size=0.46, rx=150, ry=78, tilt=-0.26, neck=(34, 118, 78, 0.0), hr=45, hs=(1.12, 0.9),
                 beak=("std", 70, 23, 7, 0.16), tail=("fan", 185, 56, 0.10), wing=1.62, tib=62, tars=72, hipx=-0.05, toe=44,
                 span=400, flap=3.2, moves="fly", peck=True,
                 col=dict(back=(34, 34, 42), breast=(120, 120, 128), belly=(58, 58, 66), neck=(134, 134, 142), head=(26, 26, 32),
                          wing=(30, 30, 40), flight=(18, 18, 26), under=(60, 60, 70), tail=(22, 22, 30), beak=(26, 26, 30),
                          legs=(34, 34, 38), eye=(40, 26, 20), thigh=(60, 60, 68))),
    "sparrow": dict(size=0.27, rx=132, ry=86, tilt=-0.36, neck=(8, 140, 84, 0.0), hr=44, hs=(1.04, 0.95),
                    beak=("std", 34, 24, 3, 0.0), tail=("fan", 130, 40, 0.02), wing=1.36, tib=30, tars=50, hipx=-0.1, toe=38,
                    span=250, flap=7.0, moves="fly", hops=True, peck=True,
                    col=dict(back=(150, 102, 62), breast=(206, 198, 186), belly=(222, 216, 204), neck=(178, 150, 122), head=(126, 124, 126),
                             wing=(146, 96, 56), flight=(74, 54, 42), under=(196, 180, 160), tail=(96, 72, 54), beak=(46, 42, 44),
                             legs=(206, 160, 132), eye=(24, 18, 16), thigh=(206, 198, 186))),
    "parrot": dict(size=0.42, rx=138, ry=66, tilt=-0.78, neck=(10, 110, 84, 0.0), hr=47, hs=(1.02, 1.0),
                   beak=("parrot", 40, 40, 0, 1.0), tail=("long", 400, 30, 0.05), wing=1.45, tib=34, tars=36, hipx=-0.2, toe=40,
                   span=320, flap=5.5, moves="fly",
                   col=dict(back=(104, 184, 62), breast=(150, 208, 96), belly=(164, 214, 108), neck=(118, 194, 70), head=(112, 192, 66),
                            wing=(84, 168, 52), flight=(52, 128, 60), under=(190, 214, 110), tail=(92, 176, 128), beak=(214, 44, 48),
                            legs=(150, 144, 150), eye=(250, 244, 214), thigh=(150, 208, 96))),
    "peacock": dict(size=0.95, rx=150, ry=84, tilt=-0.24, neck=(205, 58, 28, 0.9), hr=29, hs=(1.1, 0.92),
                    beak=("std", 38, 14, 3, 0.1), tail=("train", 620, 110, 0.36), wing=1.2, tib=92, tars=128, hipx=-0.05, toe=56,
                    span=430, flap=2.4, moves="walk", peck=True,
                    col=dict(back=(40, 120, 96), breast=(24, 88, 184), belly=(18, 56, 120), neck=(26, 98, 200), head=(28, 104, 206),
                             wing=(226, 214, 190), flight=(158, 96, 52), under=(160, 120, 80), tail=(40, 128, 72), beak=(196, 186, 168),
                             legs=(156, 146, 132), eye=(40, 24, 18), thigh=(60, 52, 60))),
    "owl": dict(size=0.44, rx=118, ry=92, tilt=-1.22, neck=(0, 150, 130, 0.0), hr=84, hs=(1.06, 0.94),
                beak=("owl", 0, 0, 0, 0), tail=("fan", 78, 50, -0.05), wing=1.3, tib=30, tars=24, hipx=-0.62, toe=36,
                span=380, flap=3.0, moves="fly",
                col=dict(back=(128, 108, 92), breast=(238, 232, 220), belly=(240, 234, 224), neck=(140, 118, 100), head=(132, 112, 96),
                         wing=(122, 102, 86), flight=(92, 76, 64), under=(226, 216, 200), tail=(110, 92, 78), beak=(196, 190, 130),
                         legs=(232, 224, 206), eye=(250, 206, 50), thigh=(236, 230, 218))),
    "hen": dict(size=0.62, rx=150, ry=106, tilt=-0.10, neck=(84, 122, 62, 0.35), hr=37, hs=(1.0, 1.0),
                beak=("std", 36, 19, 5, 0.25), tail=("hen", 150, 120, -0.95), wing=1.02, tib=44, tars=66, hipx=-0.08, toe=50,
                span=290, flap=6.0, moves="walk", peck=True,
                col=dict(back=(196, 124, 62), breast=(210, 146, 78), belly=(222, 170, 104), neck=(170, 84, 40), head=(176, 88, 44),
                         wing=(184, 112, 54), flight=(120, 68, 36), under=(214, 160, 100), tail=(86, 52, 34), beak=(232, 196, 96),
                         legs=(226, 196, 104), eye=(226, 132, 40), thigh=(214, 156, 90))),
    "duck": dict(size=0.6, rx=168, ry=86, tilt=-0.06, neck=(92, 96, 56, 0.55), hr=42, hs=(1.08, 0.9),
                 beak=("duck", 66, 22, 0, 0), tail=("duck", 86, 54, -0.30), wing=1.22, tib=22, tars=40, hipx=-0.22, toe=54,
                 span=350, flap=5.5, moves="walk", peck=True, web=True,
                 col=dict(back=(246, 246, 240), breast=(250, 250, 246), belly=(236, 236, 230), neck=(250, 250, 246), head=(250, 250, 246),
                          wing=(240, 240, 234), flight=(226, 226, 220), under=(250, 250, 246), tail=(246, 246, 240), beak=(240, 152, 36),
                          legs=(238, 132, 34), eye=(26, 20, 18), thigh=(240, 240, 234))),
    "eagle": dict(size=0.95, rx=165, ry=94, tilt=-0.62, neck=(24, 150, 96, 0.0), hr=50, hs=(1.1, 0.9),
                  beak=("raptor", 58, 34, 8, 1.0), tail=("fan", 180, 78, 0.05), wing=1.6, tib=70, tars=44, hipx=-0.3, toe=58,
                  span=540, flap=1.5, moves="fly", glide=True, fingers=6, talons=True, trousers=True,
                  col=dict(back=(96, 64, 40), breast=(134, 92, 54), belly=(126, 86, 52), neck=(170, 124, 70), head=(178, 132, 76),
                           wing=(92, 60, 38), flight=(46, 34, 28), under=(150, 110, 72), tail=(60, 44, 34), beak=(60, 54, 52),
                           legs=(244, 200, 44), eye=(236, 190, 60), thigh=(124, 84, 50))),
    "pigeon": dict(size=0.42, rx=150, ry=90, tilt=-0.24, neck=(46, 120, 66, 0.2), hr=38, hs=(1.04, 0.96),
                   beak=("std", 34, 12, 2, 0.12), tail=("fan", 140, 58, 0.06), wing=1.42, tib=30, tars=40, hipx=-0.05, toe=42,
                   span=360, flap=5.0, moves="fly", peck=True,
                   col=dict(back=(168, 176, 192), breast=(150, 158, 178), belly=(160, 168, 186), neck=(92, 112, 124), head=(104, 112, 132),
                            wing=(176, 184, 200), flight=(70, 74, 88), under=(214, 218, 228), tail=(120, 128, 146), beak=(60, 56, 60),
                            legs=(208, 84, 88), eye=(238, 130, 40), thigh=(160, 168, 186))),
    "kingfisher": dict(size=0.34, rx=124, ry=78, tilt=-0.80, neck=(4, 136, 104, 0.0), hr=56, hs=(1.08, 0.92),
                       beak=("std", 138, 36, 2, 0.0), tail=("fan", 112, 44, 0.04), wing=1.3, tib=20, tars=22, hipx=-0.42, toe=34,
                       span=290, flap=6.0, moves="fly",
                       col=dict(back=(26, 150, 226), breast=(250, 250, 246), belly=(122, 58, 32), neck=(122, 58, 32), head=(118, 54, 30),
                                wing=(26, 146, 224), flight=(30, 34, 50), under=(240, 240, 236), tail=(22, 120, 206), beak=(214, 50, 40),
                                legs=(216, 66, 50), eye=(26, 18, 16), thigh=(122, 58, 32))),
    "crane": dict(size=0.95, rx=150, ry=76, tilt=-0.16, neck=(330, 56, 22, 1.0), hr=27, hs=(1.25, 0.82),
                  beak=("std", 120, 18, 0, 0.0), tail=("fan", 70, 60, 0.25), wing=1.25, tib=150, tars=190, hipx=-0.1, toe=64,
                  span=500, flap=2.2, moves="walk", trail=True,
                  col=dict(back=(250, 250, 246), breast=(250, 250, 246), belly=(238, 238, 234), neck=(250, 250, 246), head=(250, 250, 246),
                           wing=(244, 244, 240), flight=(232, 232, 228), under=(250, 250, 246), tail=(244, 244, 240), beak=(238, 190, 40),
                           legs=(44, 44, 46), eye=(246, 222, 70), thigh=(244, 244, 240))),
    "vulture": dict(size=1.0, rx=170, ry=100, tilt=-0.62, neck=(118, 62, 34, -0.7), hr=37, hs=(1.2, 0.86),
                    beak=("raptor", 62, 34, 6, 0.9), tail=("fan", 120, 70, 0.1), wing=1.5, tib=64, tars=56, hipx=-0.36, toe=56,
                    span=580, flap=1.3, moves="fly", glide=True, fingers=7, talons=True,
                    col=dict(back=(54, 48, 50), breast=(62, 56, 56), belly=(56, 50, 50), neck=(150, 140, 142), head=(140, 130, 134),
                             wing=(48, 44, 48), flight=(26, 24, 28), under=(214, 210, 204), tail=(30, 28, 32), beak=(96, 92, 90),
                             legs=(140, 134, 128), eye=(36, 24, 20), thigh=(60, 54, 54))),
    "myna": dict(size=0.38, rx=146, ry=84, tilt=-0.34, neck=(16, 122, 82, 0.0), hr=45, hs=(1.06, 0.94),
                 beak=("std", 46, 17, 4, 0.08), tail=("fan", 132, 50, 0.08), wing=1.38, tib=44, tars=66, hipx=-0.06, toe=44,
                 span=320, flap=5.0, moves="fly", peck=True,
                 col=dict(back=(122, 80, 54), breast=(140, 96, 68), belly=(170, 130, 104), neck=(44, 36, 36), head=(30, 26, 28),
                          wing=(112, 72, 48), flight=(40, 32, 32), under=(240, 238, 232), tail=(34, 28, 30), beak=(248, 204, 40),
                          legs=(244, 200, 44), eye=(60, 40, 30), thigh=(150, 108, 80))),
}
ALIASES = {"rooster": "hen", "cock": "hen", "chick": "hen", "dove": "pigeon", "egret": "crane", "heron": "crane", "stork": "crane",
           "kite": "eagle", "hawk": "eagle", "parakeet": "parrot", "raven": "crow", "goose": "duck", "swan": "duck"}
ROOSTER_WORDS = ("rooster", "cock", "morog", "murga", "মোরগ", "मुर्गा", "मुरगा")


def handles(base):
    return base in SPEC or base in ALIASES


def _seed(a):
    return zlib.crc32(str(a.spec.get("name") or a.spec.get("id") or a.base).encode("utf-8"))


def setup(a):
    """prepare bird a (an animals2d.Animal): its look and what the stage reads of it"""
    kind = a.base if a.base in SPEC else ALIASES[a.base]
    sp = dict(SPEC[kind])
    col = dict(sp["col"])
    top = a.spec.get("top") or ""
    if top:
        c = _hex(top, col["back"])
        if kind in ("duck", "crane", "pigeon", "hen", "sparrow", "eagle"):
            # (a bird of another colour: a brown duck, a white hen, a white pigeon)
            col.update(back=c, wing=shade(c, 0.92), breast=light(c, 0.12), belly=light(c, 0.2), thigh=light(c, 0.12),
                       under=light(c, 0.3), tail=shade(c, 0.85), flight=shade(c, 0.7))
            if kind in ("duck", "crane", "pigeon", "hen"):
                col.update(neck=c, head=c)
        else:
            col.update(back=c, wing=shade(c, 0.88))
    sp["col"] = col
    name = str(a.spec.get("name") or "").lower()
    a.rooster = kind == "hen" and (a.base in ("rooster", "cock") or any(w in name for w in ROOSTER_WORDS))
    if a.rooster:
        sp.update(tilt=-0.34, neck=(104, 118, 60, 0.35), tail=("sickle", 250, 120, -0.9), tib=56, tars=82, size=sp["size"] * 1.08)
        col.update(back=(150, 60, 34), breast=(40, 44, 46), belly=(34, 36, 40), neck=(222, 138, 44), head=(196, 80, 36),
                   wing=(140, 54, 32), flight=(60, 40, 34), tail=(26, 56, 50), thigh=(40, 44, 46))
    if a.base == "chick":
        sp.update(size=sp["size"] * 0.45, tail=("fan", 30, 40, -0.4), neck=(30, 120, 80, 0.1), hr=52)
        col.update(back=(246, 214, 90), breast=(250, 224, 110), belly=(250, 228, 130), neck=(248, 218, 96), head=(248, 218, 96),
                   wing=(240, 204, 80), flight=(226, 188, 70), tail=(240, 204, 80), thigh=(250, 224, 110))
    a.bk = kind
    a.bs = sp
    a.size = sp["size"]
    a.height = 480 * a.size * (1.5 if kind == "crane" else 1.0)
    a.width = (1350 if kind == "peacock" else 760) * a.size
    a._fcache = {}


# ------------------------------------------------------------------------------------------------ small helpers
def _rot(x, y, g):
    c, s = math.cos(g), math.sin(g)
    return (x * c - y * s, x * s + y * c)


def _tube(pts, widths):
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


def _poly(c, pts, fill):
    c.d.polygon(c.P(pts), fill=rgba(fill) if len(fill) == 3 else fill)


def _ink(c, pts, w=OW):
    pp = c.P(pts)
    c.d.polygon(pp, fill=INK)
    c.d.line(pp + [pp[0]], fill=INK, width=c.W(w * 2), joint="curve")


def _shape(c, pts, fill, w=OW):
    _ink(c, pts, w)
    _poly(c, pts, fill)


def _clip(c, pts, fn):
    c.clipped(pts, fn)


def _limb(c, a, b, w0, w1, col, ink=OW):
    """a bare shank / toe: a tapered stroke with its outline"""
    c.brush([a, b], w0 + ink * 1.6, w1 + ink * 1.6, None, INK)
    c.brush([a, b], w0, w1, None, col)


def _ik(k, f, l1, l2, back=True):
    """the ankle between knee k and foot f (two bones l1, l2); the bird's ankle bends backward (toward the tail)"""
    dx, dy = f[0] - k[0], f[1] - k[1]
    d = math.hypot(dx, dy) or 1e-6
    d = min(d, (l1 + l2) * 0.999)
    d = max(d, abs(l1 - l2) * 1.001 + 1e-6)
    a = (l1 * l1 - l2 * l2 + d * d) / (2 * d)
    h = math.sqrt(max(0.0, l1 * l1 - a * a))
    ux, uy = dx / (math.hypot(dx, dy) or 1e-6), dy / (math.hypot(dx, dy) or 1e-6)
    mx, my = k[0] + ux * a, k[1] + uy * a
    # the two answers lie either side of the line knee -> foot; take the one further back (-x)
    p1 = (mx - uy * h, my + ux * h)
    p2 = (mx + uy * h, my - ux * h)
    return (p1 if p1[0] < p2[0] else p2) if back else (p1 if p1[0] > p2[0] else p2)


# ------------------------------------------------------------------------------------------------ the pose
class _Pose:
    pass


def _pose(a, mode, u, var):
    """where everything is: mode stand / peck / walk / hop / sit / sleep / fly / glide / swim / display"""
    sp = a.bs
    rx, ry = sp["rx"], sp["ry"]
    tib, tars = sp["tib"], sp["tars"]
    P = _Pose()
    P.mode = mode
    P.tilt = sp["tilt"]
    P.pitch = 0.0
    P.head_ang = 0.0
    P.neck_k = 1.0            # how far the neck is stretched (1 = as it stands)
    P.neck_ang = 0.0          # the neck leaning forward (+) / back (-)
    P.tuck = False
    P.legs = True
    P.wing_phi = None
    P.feet = []
    P.sink = 0.0
    leg = (tib + tars) * 0.90
    hip_local = (sp["hipx"] * rx, ry * 0.48)
    hx, hy = _rot(hip_local[0], hip_local[1], P.tilt)
    P.cy = -(leg + hy)       # the body centre above the ground, standing
    P.cx = -hx - 4           # … and so that the feet stand under the middle
    sx = 13                   # the near and the far leg, a little apart
    if mode in ("stand", "peck", "display"):
        P.feet = [(-sx - 2, 0.0, 0.0), (sx + 4, 0.0, 0.0)]
        if mode == "peck":
            k = var                      # 0..1 how far down
            P.pitch = (0.44 if sp["neck"][0] < 60 else 0.36) * k
            P.neck_ang = (1.25 if sp["neck"][0] < 150 else 1.9) * k
            P.head_ang = 0.75 * k
            P.neck_k = 1.0 + 0.25 * k
        else:
            P.head_ang = (0.0, -0.2, 0.16, -0.08, 0.3)[int(var) % 5]
            P.neck_ang = (0.0, -0.08, 0.1, 0.0, 0.16)[int(var) % 5]
    elif mode == "walk":
        A = min(tars * 0.62, 62)
        P.A = A
        for i, off in enumerate((0.0, 0.5)):
            v = (u + off) % 1.0
            if v < 0.6:                                   # on the ground, going back under the body
                fx, lift, toe = A - 2 * A * (v / 0.6), 0.0, 0.0
            else:                                         # lifted, toes hanging, swung forward
                w = (v - 0.6) / 0.4
                fx = -A + 2 * A * (w * w * (3 - 2 * w))
                lift = math.sin(math.pi * w) * tars * 0.42
                toe = math.sin(math.pi * w) * 0.9
            P.feet.append((fx + (-sx if i == 0 else sx), -lift, toe))
        P.cy += 5 * math.cos(4 * math.pi * u)
        P.pitch = 0.03 * math.sin(4 * math.pi * u)
        # the head is thrust forward and held while the body catches up (the walk of a hen, a pigeon, a peacock)
        w = (u * 2) % 1.0
        P.neck_ang = 0.22 * (w if w < 0.5 else 1.0 - w) * 2 - 0.05
        if a.bk == "duck":
            P.pitch += 0.07 * math.sin(2 * math.pi * u)     # the waddle
    elif mode == "hop":
        h = math.sin(math.pi * u)
        P.cy -= 46 * h
        P.pitch = -0.12 * h
        P.feet = [(-sx - 14 * h, -40 * h, 0.7 * h), (sx + 6 - 14 * h, -40 * h, 0.7 * h)]
        if u < 0.12 or u > 0.9:
            P.cy += 10                                     # the crouch before and after
    elif mode in ("sit", "sleep"):
        P.legs = False
        P.tilt = sp["tilt"] * 0.45 if a.bk != "owl" else sp["tilt"]
        ext = max(abs(_rot(math.cos(g) * rx, math.sin(g) * ry, P.tilt)[1]) for g in [k * 0.2 for k in range(32)])
        P.cy = -ext * 0.93
        P.cx = 0.0
        if a.bk == "owl":
            P.legs = True
            P.cy = -(leg + hy)
            P.cx = -hx - 4
            P.feet = [(-sx - 2, 0.0, 0.0), (sx + 4, 0.0, 0.0)]
        if mode == "sleep":
            P.tuck = sp["neck"][0] >= 80
            P.neck_k = 0.45
            P.head_ang = 0.32
            P.neck_ang = 0.3
        else:
            P.neck_k = 0.9
            P.head_ang = (0.0, -0.14, 0.1, 0.0, 0.0)[int(var) % 5]
        P.cy += 1.5 * math.sin(2 * math.pi * u)            # breathing
    elif mode == "swim":
        P.legs = False
        P.tilt = sp["tilt"] * 0.5
        P.cy = -ry * 0.42
        P.cx = 0.0
        P.sink = ry * 0.5
        P.pitch = 0.03 * math.sin(2 * math.pi * u)
        P.head_ang = (0.0, -0.1, 0.1, 0.0, 0.0)[int(var) % 5]
    else:                                                  # fly / glide
        P.legs = False
        P.tilt = -0.10 if not sp.get("trail") else -0.04
        P.cx = 0.0
        amp = 0.62 if sp.get("glide") else (0.8 if sp["span"] > 340 else 0.95)
        if mode == "glide":
            P.wing_phi = 0.16 + 0.05 * math.sin(2 * math.pi * u)
            P.wing_flex = 0.22
            P.wing_depth = 0.46                              # (soaring: seen a little from above, the near wing toward us)
        else:
            ph = 2 * math.pi * u
            P.wing_phi = 0.16 + amp * math.sin(ph)
            P.wing_flex = -0.55 * math.cos(ph)             # the tip follows the arm: bent down going up, up going down
            P.pitch = -0.03 * math.cos(ph)
        # (an egret flies with its neck drawn back in an S, a vulture with its head held forward and low)
        P.neck_k = 0.42 if a.bk == "crane" else 1.05
        P.neck_ang = {"crane": 1.05, "owl": 0.2, "vulture": 0.15}.get(a.bk, 0.75)
        P.head_ang = 0.12
    return P


# ------------------------------------------------------------------------------------------------ the drawing
def _bbox(a):
    sp = a.bs
    tl = sp["tail"][1]
    R = sp["span"]
    left = -(sp["rx"] * max(1.0, sp["wing"]) + tl + 140)
    if sp["tail"][0] == "train":
        left = min(left, -900)
    right = sp["rx"] + sp["neck"][0] + sp["hr"] * 2 + sp["beak"][1] + 120
    top = -(sp["tib"] + sp["tars"] + sp["ry"] * 2.4 + max(R, sp["neck"][0] + sp["hr"] * 2.6) + 120)
    if sp["tail"][0] == "train":
        top = min(top, -1000)
    return (left, top, right, R * 0.95 + 60)


def _render(a, mode, u, var, open_k, blink):
    sp = a.bs
    kind = a.bk
    col = sp["col"]
    rx, ry = sp["rx"], sp["ry"]
    P = _pose(a, mode, u, var)
    ang = P.tilt + P.pitch
    bx, by = P.cx, P.cy
    c = Canvas(_bbox(a), a.ppu * a.size, 3)

    def B(x, y):
        """a point of the body (x along it toward the head, y down, in rx / ry) on the picture"""
        px, py = _rot(x * rx, y * ry, ang)
        return (bx + px, by + py)

    flying = P.wing_phi is not None
    # ---------------------------------------------------------------- the far wing, open (behind everything)
    if flying:
        _open_wing(a, c, B, P, far=True)
    # ---------------------------------------------------------------- legs
    hip = B(sp["hipx"], 0.48)
    if P.legs:
        _leg(a, c, (hip[0] - 10, hip[1]), P.feet[0], True)
        if not sp.get("web") and sp["tib"] <= 100:
            _shape(c, _thigh(a, (hip[0] - 10, hip[1]), P.feet[0]), shade(col["thigh"], 0.8), OW * 0.8)
    elif flying:
        _flight_feet(a, c, B, True)
    # ---------------------------------------------------------------- tail
    _tail(a, c, B, P, ang)
    # ---------------------------------------------------------------- body, neck, head as one outlined figure
    body = [B(x, y) for x, y in catmull([(-1.0, -0.06), (-0.55, -0.74), (0.2, -0.98), (0.74, -0.76), (1.0, -0.08), (0.74, 0.72),
                                         (0.05, 1.0), (-0.66, 0.56)], True, 10)]
    if kind == "vulture":
        body = [B(x, y) for x, y in catmull([(-1.0, 0.0), (-0.6, -0.92), (0.25, -1.18), (0.86, -0.72), (1.0, -0.05), (0.74, 0.72),
                                             (0.05, 1.0), (-0.66, 0.56)], True, 10)]
    nl, nw0, nw1, nbend = sp["neck"]
    hr = sp["hr"]
    base_dir = -1.02 if nl >= 60 else -0.72                 # the way the neck leaves the body (up and forward)
    if kind == "owl":
        base_dir = -1.5
    if kind == "vulture":
        base_dir = -0.35
    if kind == "duck":
        base_dir = -1.15
    nb = B(0.74, -0.44)                                     # where the neck grows out of the body
    gdir = base_dir + P.neck_ang + (ang - sp["tilt"]) * 0.5
    reach = (nl + hr * 0.55) * P.neck_k
    hc = (nb[0] + math.cos(gdir) * reach, nb[1] + math.sin(gdir) * reach)
    if P.tuck:
        hc = B(0.05, -1.02)                                 # the head laid back on the shoulders
        hc = (hc[0], hc[1] - hr * 0.5)
    start = B(0.42, -0.1)
    if nl >= 60 and not P.tuck:
        # a long neck: an S between the body and the head
        mx, my = (nb[0] + hc[0]) / 2, (nb[1] + hc[1]) / 2
        px, py = -(hc[1] - nb[1]), hc[0] - nb[0]
        ln = math.hypot(px, py) or 1.0
        k = nbend * nl * 0.2 * (1.0 if P.neck_k > 0.8 else 2.2)
        q1 = (nb[0] + (hc[0] - nb[0]) * 0.3 + px / ln * k, nb[1] + (hc[1] - nb[1]) * 0.3 + py / ln * k)
        q2 = (nb[0] + (hc[0] - nb[0]) * 0.72 - px / ln * k * 0.8, nb[1] + (hc[1] - nb[1]) * 0.72 - py / ln * k * 0.8)
        npath = catmull([start, nb, q1, q2, hc], False, 8)
    elif P.tuck:
        mid = B(0.62, -1.1)
        npath = catmull([start, nb, mid, hc], False, 8)
    else:
        npath = catmull([start, nb, hc], False, 8)
    n = len(npath)
    widths = []
    for i in range(n):
        v = i / (n - 1)
        widths.append(nw0 + (nw1 - nw0) * min(1.0, v * 1.5) ** 0.8 if nl >= 60 else nw0 + (nw1 - nw0) * v)
    neck = _tube(npath, widths)
    hang = P.head_ang + (0.0 if not P.tuck else 0.0)
    flip = -1.0 if P.tuck else 1.0                          # (tucked: the head looks back, the beak into the feathers)

    def Hd(x, y):
        """a point of the head (in head radii: +x toward the beak, +y down)"""
        px, py = _rot(x * hr * flip, y * hr, hang * flip)
        return (hc[0] + px, hc[1] + py)

    hsx, hsy = sp["hs"]
    head = [Hd(math.cos(g) * hsx, math.sin(g) * hsy) for g in [2 * math.pi * k / 40 for k in range(40)]]
    feathered = P.legs and not sp.get("web") and sp["tib"] <= 100
    # ink first, then the fills: one outline round the whole bird
    if kind == "peacock" and mode == "display":
        _fan(a, c, B)
    _ink(c, body)
    _ink(c, neck)
    if kind != "owl":
        _ink(c, head)
    _beak(a, c, Hd, open_k, flip)
    _poly(c, body, col["breast"])
    _body_marks(a, c, body, B, P)
    _poly(c, neck, col["neck"])
    _neck_marks(a, c, neck, npath, widths, B, Hd)
    if kind == "owl":
        _owl_head(a, c, hc, hr, open_k, blink or mode == "sleep")
    else:
        _poly(c, head, col["head"])
        _head_marks(a, c, head, Hd)
        _eye(a, c, Hd, blink or mode == "sleep")
    # ---------------------------------------------------------------- the near leg in front of the body
    if P.legs:
        _leg(a, c, (hip[0] + 10, hip[1]), P.feet[1], False)
        if feathered:
            _shape(c, _thigh(a, (hip[0] + 10, hip[1]), P.feet[1]), col["thigh"], OW * 0.8)
    # ---------------------------------------------------------------- the wing
    if flying:
        _open_wing(a, c, B, P, far=False)
        _flight_feet(a, c, B, False)
    else:
        _folded_wing(a, c, B, P)
    if mode == "swim":
        _water_line(a, c, B, P)
    img = c.result().convert("RGBa")
    return img, c.origin_px(0, 0), a.ppu


# ------------------------------------------------------------------------------------------------ parts
def _thigh(a, hip, foot):
    """the feathered thigh: a drumstick from the body down to the ankle"""
    sp = a.bs
    ank = _ik(hip, (foot[0], foot[1]), sp["tib"], sp["tars"])
    w = max(18, sp["ry"] * (0.62 if sp.get("trousers") else 0.4))
    path = [hip, ((hip[0] + ank[0]) / 2, (hip[1] + ank[1]) / 2), ank]
    return _tube(catmull(path, False, 5), [w * 1.5] + [w * (1.3 - 0.1 * i) for i in range(1, 10)] + [max(9, w * 0.3)])


def _leg(a, c, hip, foot, far):
    """the bare shank from the ankle to the foot, and the toes"""
    sp = a.bs
    col = sp["col"]["legs"]
    if far:
        col = shade(col, 0.74)
    fx, fy, toe_ang = foot
    f = (fx, fy)
    ank = _ik(hip, f, sp["tib"], sp["tars"])
    lw = max(7.0, sp["tars"] * 0.13) * (1.5 if sp.get("talons") else 1.0) * (0.75 if a.bk == "crane" else 1.0)
    if sp.get("web") or sp["tib"] > 100:
        # (the thigh of a duck is inside the body; a wading bird's is long and bare)
        _limb(c, hip, ank, lw * (1.5 if sp["tib"] <= 100 else 1.15), lw, col)
        if sp["tib"] > 100:
            c.circle(ank[0], ank[1], lw * 0.72, col, INK, 1.2)
    _limb(c, ank, f, lw, lw * 0.9, col)
    if a.bk == "hen" or sp.get("talons"):
        for k in range(4):
            v = 0.25 + 0.17 * k
            x, y = ank[0] + (f[0] - ank[0]) * v, ank[1] + (f[1] - ank[1]) * v
            c.line([(x - lw * 0.4, y), (x + lw * 0.45, y + lw * 0.2)], rgba(shade(col, 0.66)), 1.1)
    if a.rooster:
        _limb(c, (ank[0] + (f[0] - ank[0]) * 0.62, ank[1] + (f[1] - ank[1]) * 0.62),
              (ank[0] + (f[0] - ank[0]) * 0.62 - lw * 2.4, ank[1] + (f[1] - ank[1]) * 0.62 - lw * 0.5), lw * 0.6, 1.0, col, 1.2)
    _toes(a, c, f, toe_ang, lw, col)


def _toes(a, c, f, hang, lw, col):
    """three toes forward and one behind, flat on the ground (hanging when the foot is lifted)"""
    sp = a.bs
    tl = sp["toe"]
    dark = (34, 28, 26)
    if sp.get("web"):
        # the web: a paddle between the toes
        tips = [_rot(tl, -tl * 0.12, hang), _rot(tl * 1.05, tl * 0.02, hang), _rot(tl * 0.8, tl * 0.2, hang)]
        tips = [(f[0] + x, f[1] + y) for x, y in tips]
        web = [(f[0] - lw * 0.3, f[1] - lw * 0.4)] + tips + [(f[0] - lw * 0.3, f[1] + lw * 0.3)]
        _shape(c, web, col, OW * 0.8)
        for tp in tips:
            c.line([f, tp], rgba(shade(col, 0.72)), 1.3)
        return
    for g, k in ((2.95, 0.5), (-0.2, 0.82), (0.0, 1.0), (0.16, 0.78)):
        x, y = _rot(math.cos(g) * tl * k, math.sin(g) * tl * k * 0.35, hang if abs(g) < 1 else -hang * 0.3)
        tip = (f[0] + x, f[1] + y)
        _limb(c, f, tip, lw * 0.74, lw * 0.42, col, OW * 0.8)
        cl = lw * (1.5 if sp.get("talons") else 0.8)
        d = 1 if abs(g) < 1 else -1
        c.poly([(tip[0] - d * cl * 0.2, tip[1] - cl * 0.28), (tip[0] + d * cl * 0.9, tip[1] + cl * 0.3), (tip[0] - d * cl * 0.1, tip[1] + cl * 0.3)],
               dark, None, 0)
    c.circle(f[0], f[1], lw * 0.5, col, None, 0)


def _flight_feet(a, c, B, far):
    """in the air the legs are drawn up under the tail (a wading bird's trail out behind)"""
    sp = a.bs
    col = sp["col"]["legs"] if not far else shade(sp["col"]["legs"], 0.74)
    lw = max(6.0, sp["tars"] * 0.11)
    if sp.get("trail"):
        p0 = B(-0.55, 0.42 if far else 0.5)
        p1 = (p0[0] - sp["tib"] * 0.9 - sp["tars"], p0[1] + (10 if far else 22))
        _limb(c, p0, p1, lw, lw * 0.8, col)
        for g in (-0.25, 0.1, 0.4):
            _limb(c, p1, (p1[0] - 46 * math.cos(g), p1[1] + 46 * math.sin(g)), lw * 0.6, lw * 0.35, col, 1.4)
        return
    if far:
        return
    p0 = B(-0.42, 0.72)
    k = 0.6 if sp.get("talons") else 0.42
    for dx in (0, 16):
        f = (p0[0] - sp["toe"] * k + dx, p0[1] + sp["toe"] * 0.34)
        _limb(c, (p0[0] + dx, p0[1] - 6), f, lw, lw * 0.8, col, 1.6)
        for g in (2.5, 2.9, 3.3):
            _limb(c, f, (f[0] + math.cos(g) * sp["toe"] * 0.5, f[1] + math.sin(g) * sp["toe"] * 0.5), lw * 0.6, lw * 0.3, col, 1.2)


def _tail(a, c, B, P, ang):
    sp = a.bs
    kind_t, tl, tw, ta = sp["tail"]
    rx, ry = sp["rx"], sp["ry"]
    col = sp["col"]["tail"]
    flying = P.wing_phi is not None
    root = B(-0.86, -0.04)
    g = ang - ta + math.pi                                    # the way the tail points (ta + = carried low)
    if flying and kind_t in ("fan", "duck", "hen", "sickle"):
        g = ang + math.pi + 0.04
        tw = tw * 1.5
    if not flying and kind_t in ("fan", "long", "train"):
        # (the tail lies along the ground, it does not go into it)
        room = -(root[1] + tw * 0.6 + 6)
        reach = tl * (1.04 if kind_t == "train" else 1.0)
        if math.sin(g) * reach > room:
            g = math.pi - math.asin(max(-1.0, min(1.0, room / reach)))

    def Tp(along, across):
        x, y = _rot(along, across, g)
        return (root[0] + x, root[1] + y)

    if kind_t == "train":
        if P.mode == "display":
            return
        # 🦚 the train: a long sweep of loose green feathers, each ending in an eye
        tr = catmull([Tp(-rx * 0.5, -tw * 0.42), Tp(tl * 0.45, -tw * 0.5), Tp(tl * 0.95, -tw * 0.2), Tp(tl * 1.04, tw * 0.3),
                      Tp(tl * 0.6, tw * 0.62), Tp(-rx * 0.4, tw * 0.5)], True, 10)
        _shape(c, tr, col)

        def eyes(l):
            for k in range(46):
                l.line([Tp(-rx * 0.3, -tw * 0.3 + k * tw * 0.018), Tp(tl * (0.96 + 0.06 * math.sin(k * 1.7)), -tw * 0.4 + k * tw * 0.022)],
                       rgba(shade(col, 0.72), 150), 1.2)
            for k in range(30):
                v = ((k * 7) % 30) / 29.0
                row = (k % 3) - 1
                e = Tp(tl * (0.2 + 0.8 * v), row * tw * (0.16 + 0.12 * v) + tw * 0.08)
                s = 0.7 + 0.5 * v
                l.ellipse(e[0], e[1], 26 * s, 19 * s, (190, 150, 50), None, 0, rot=g)
                l.ellipse(e[0], e[1], 19 * s, 13 * s, (36, 170, 160), None, 0, rot=g)
                l.ellipse(e[0], e[1], 11 * s, 9 * s, (26, 50, 150), None, 0, rot=g)
                l.ellipse(e[0], e[1], 5 * s, 4.5 * s, (12, 16, 50), None, 0, rot=g)
        _clip(c, tr, eyes)
        return
    if kind_t == "long":
        # the parakeet's tail: long, narrow, graduated to a point - the middle feathers bluish
        outer = [Tp(-20, -tw), Tp(tl * 0.45, -tw * 0.8), Tp(tl * 0.62, -tw * 0.2), Tp(tl * 0.5, tw * 0.6), Tp(-20, tw)]
        _shape(c, catmull(outer, True, 6), shade(col, 0.86))
        mid = [Tp(-20, -tw * 0.6), Tp(tl * 0.6, -tw * 0.42), Tp(tl, 0), Tp(tl * 0.6, tw * 0.36), Tp(-20, tw * 0.5)]
        _shape(c, catmull(mid, True, 6), col, OW * 0.8)
        c.line([Tp(0, 0), Tp(tl * 0.96, 0)], rgba(shade(col, 0.6)), 1.4)
        return
    if kind_t in ("hen", "sickle"):
        if kind_t == "sickle" and not flying:
            # 🐓 the rooster's sickles: long glossy feathers arching up, over and down
            for k in range(7):
                v = k / 6.0
                top = Tp(tl * (0.5 + 0.12 * v), -tw * (0.1 + 0.5 * v))
                end = (top[0] - tl * (0.5 + 0.3 * v), top[1] + tl * (0.25 + 0.75 * v))
                path = catmull([Tp(-10, tw * (0.3 - 0.5 * v)), Tp(tl * 0.3, -tw * 0.1 * v), top,
                                ((top[0] + end[0]) / 2 - tl * 0.1, (top[1] + end[1]) / 2 - tl * 0.2), end], False, 8)
                fc = mix(col, (40, 110, 90), 0.5 * (k % 2))
                c.brush(path, 30 + OW * 2, 6 + OW * 2, 26 + OW * 2, INK)
                c.brush(path, 30, 6, 26, fc)
            return
        # the hen's tail: a short fan of stiff feathers carried up
        for k in range(6):
            v = k / 5.0
            tip = Tp(tl * (0.82 + 0.18 * math.sin(math.pi * v)), tw * (v - 0.5) * 1.1)
            base = Tp(-24, tw * (v - 0.5) * 0.5)
            path = [base, ((base[0] + tip[0]) / 2, (base[1] + tip[1]) / 2), tip]
            c.brush(path, 40 + OW * 2, 22 + OW * 2, 46 + OW * 2, INK)
        for k in range(6):
            v = k / 5.0
            tip = Tp(tl * (0.82 + 0.18 * math.sin(math.pi * v)), tw * (v - 0.5) * 1.1)
            base = Tp(-24, tw * (v - 0.5) * 0.5)
            path = [base, ((base[0] + tip[0]) / 2, (base[1] + tip[1]) / 2), tip]
            c.brush(path, 40, 22, 46, shade(col, 0.9 + 0.06 * k))
            c.line([base, tip], rgba(shade(col, 0.6)), 1.1)
        return
    if kind_t == "duck":
        pts = [Tp(-30, -tw * 0.7), Tp(tl * 0.7, -tw * 0.55), Tp(tl, -tw * 0.2), Tp(tl * 0.7, tw * 0.3), Tp(-30, tw * 0.8)]
        tp = catmull(pts, True, 6)
        _shape(c, tp, col)
        for k in range(3):
            c.line([Tp(-10, -tw * 0.3 + k * tw * 0.3), Tp(tl * 0.86, -tw * 0.3 + k * tw * 0.18)], rgba(shade(col, 0.8)), 1.2)
        return
    # a fan of straight tail feathers, the outer ones a little shorter, the end rounded
    n = 5
    feathers = []
    for k in range(n):
        v = k / (n - 1)
        off = (v - 0.5) * tw
        ln = tl * (0.86 + 0.14 * math.sin(math.pi * v))
        fw = tw * 0.36
        feathers.append(catmull([Tp(-rx * 0.25, off * 0.45 - fw * 0.5), Tp(ln * 0.6, off * 0.9 - fw * 0.55), Tp(ln, off), Tp(ln * 0.6, off * 0.9 + fw * 0.55),
                                 Tp(-rx * 0.25, off * 0.45 + fw * 0.5)], True, 5))
    for f in feathers:
        _ink(c, f)
    for k, f in enumerate(feathers):
        _poly(c, f, shade(col, 0.86 + 0.07 * k) if col[0] < 200 else shade(col, 0.94 + 0.012 * k))
    for k in range(n):
        v = k / (n - 1)
        off = (v - 0.5) * tw
        ln = tl * (0.86 + 0.14 * math.sin(math.pi * v))
        c.line([Tp(0, off * 0.5), Tp(ln * 0.94, off)], rgba(shade(col, 0.62), 170), 1.1)
    tip_col = {"myna": WHITE, "pigeon": (52, 54, 66), "eagle": (30, 24, 22)}.get(a.bk)
    if tip_col:
        for k, f in enumerate(feathers):
            v = k / (n - 1)
            ln = tl * (0.86 + 0.14 * math.sin(math.pi * v))
            _clip(c, f, lambda l, ln=ln: l.poly([Tp(ln * 0.8, -tw * 2), Tp(ln * 1.2, -tw * 2), Tp(ln * 1.2, tw * 2), Tp(ln * 0.8, tw * 2)], tip_col, None, 0))


def _fan(a, c, B):
    """🦚 the peacock dancing: the train raised into a great fan behind it"""
    col = a.bs["col"]["tail"]
    o = B(-0.35, 0.0)
    R = 640
    fan = [(o[0] + math.cos(g) * R, o[1] + math.sin(g) * R * 1.02) for g in [math.pi * (1.02 + 0.96 * k / 40) for k in range(41)]]
    fan = [(o[0] + 120, o[1] + 60)] + fan + [(o[0] - 120, o[1] + 60)]
    _shape(c, fan, col)

    def eyes(l):
        for k in range(33):
            g = math.pi * (1.03 + 0.94 * k / 32)
            l.line([o, (o[0] + math.cos(g) * R, o[1] + math.sin(g) * R)], rgba(shade(col, 0.66), 200), 1.6)
        for ring, (rr, cnt) in enumerate(((0.92, 17), (0.72, 15), (0.52, 11), (0.34, 7))):
            for k in range(cnt):
                g = math.pi * (1.06 + 0.88 * (k + 0.5 * (ring % 2)) / cnt)
                e = (o[0] + math.cos(g) * R * rr, o[1] + math.sin(g) * R * rr)
                s = 0.75 + 0.5 * rr
                l.ellipse(e[0], e[1], 30 * s, 24 * s, (196, 156, 50), None, 0, rot=g)
                l.ellipse(e[0], e[1], 22 * s, 17 * s, (36, 170, 160), None, 0, rot=g)
                l.ellipse(e[0], e[1], 13 * s, 11 * s, (26, 50, 150), None, 0, rot=g)
                l.ellipse(e[0], e[1], 6 * s, 5 * s, (12, 16, 50), None, 0, rot=g)
    _clip(c, fan, eyes)


def _body_marks(a, c, body, B, P):
    sp = a.bs
    col = sp["col"]
    kind = a.bk
    rx, ry = sp["rx"], sp["ry"]

    def back(l):
        # the back: the colour of the upper side, running down to the flank
        l.poly(catmull([B(-1.5, -1.7), B(1.5, -1.7), B(1.3, -0.3), B(0.3, -0.05), B(-0.6, 0.1), B(-1.5, 0.3)], True, 6), col["back"], None, 0)
    _clip(c, body, back)
    if col["belly"] != col["breast"]:
        _clip(c, body, lambda l: l.ellipse(*B(-0.62, 0.95), rx * 0.95, ry * 0.85, col["belly"], None, 0, rot=P.tilt))
    # light from above: the underside in shade
    under = shade(col["belly"], 0.84)
    _clip(c, body, lambda l: l.poly(catmull([B(-1.1, 0.75), B(0.0, 0.66), B(0.9, 0.5), B(1.2, 1.5), B(-1.2, 1.5)], True, 6), rgba(under, 200), None, 0))
    if kind == "crow":
        _clip(c, body, lambda l: l.ellipse(*B(-0.95, 0.2), rx * 0.9, ry * 1.5, col["belly"], None, 0, rot=P.tilt))
    if kind == "kingfisher":
        _clip(c, body, lambda l: l.ellipse(*B(0.82, 0.0), rx * 0.42, ry * 0.7, WHITE, None, 0, rot=P.tilt))
    if kind == "owl":
        def bars(l):
            for k in range(8):
                for j in range(5):
                    p = B(0.75 - k * 0.2, 0.15 + j * 0.2 + (k % 2) * 0.08)
                    l.ellipse(p[0], p[1], 15, 6, (140, 112, 92), None, 0, rot=P.tilt + 1.57)
        _clip(c, body, bars)
    if kind == "peacock":
        _clip(c, body, lambda l: l.poly([B(-1.4, -1.6), B(-0.1, -1.6), B(-0.3, 0.2), B(-1.4, 0.3)], col["back"], None, 0))
        _clip(c, body, lambda l: l.poly([B(0.0, -1.6), B(1.4, -1.6), B(1.4, 1.5), B(0.25, 1.5)], col["breast"], None, 0))
    if kind == "hen" and not a.rooster:
        def scal(l):
            for k in range(26):
                p = B(0.8 - (k % 7) * 0.22, -0.1 + (k // 7) * 0.3 + (k % 2) * 0.1)
                l.line(catmull([(p[0] - 14, p[1] - 6), (p[0], p[1] + 8), (p[0] + 14, p[1] - 6)], False, 4), rgba(shade(col["breast"], 0.74), 170), 1.5)
        _clip(c, body, scal)
    if kind == "myna":
        _clip(c, body, lambda l: l.ellipse(*B(-0.72, 0.5), rx * 0.34, ry * 0.4, (236, 230, 220), None, 0))
    if kind == "vulture":
        _clip(c, body, lambda l: l.ellipse(*B(-0.55, -0.5), rx * 0.42, ry * 0.5, (228, 224, 216), None, 0, rot=P.tilt))
    if kind == "pigeon":
        _clip(c, body, lambda l: l.ellipse(*B(-0.7, -0.35), rx * 0.3, ry * 0.4, (226, 230, 238), None, 0))
    if kind == "sparrow":
        _clip(c, body, lambda l: l.ellipse(*B(0.86, 0.1), rx * 0.2, ry * 0.5, (40, 36, 36), None, 0, rot=P.tilt))


def _neck_marks(a, c, neck, npath, widths, B, Hd):
    sp = a.bs
    kind = a.bk
    col = sp["col"]
    n = len(npath)
    if kind == "hen":
        # the hackles: long narrow neck feathers, streaked
        def hack(l):
            for i in range(2, n - 1, 1):
                x, y = npath[i]
                w = widths[i]
                for j in (-0.3, 0.0, 0.3):
                    l.line([(x + j * w, y - 8), (x + j * w - 3, y + 12)], rgba(shade(col["neck"], 0.62) if not a.rooster else (250, 214, 110), 190), 1.6)
        _clip(c, neck, hack)
    if kind == "pigeon":
        # the shimmer on a pigeon's neck: green above, purple below
        def sheen(l):
            a0, a1 = npath[int(n * 0.35)], npath[int(n * 0.75)]
            l.ellipse(a1[0], a1[1], widths[0] * 0.7, widths[0] * 0.3, (70, 150, 120), None, 0)
            l.ellipse(a0[0], a0[1], widths[0] * 0.8, widths[0] * 0.3, (140, 96, 160), None, 0)
        _clip(c, neck, sheen)
    if kind == "vulture":
        # the white ruff where the bare neck comes out of the feathers
        p = npath[int(n * 0.3)]
        ruff = [(p[0] + math.cos(g) * 58 + (6 * math.sin(g * 7)), p[1] + math.sin(g) * 40 + 6 * math.cos(g * 9)) for g in [k * 0.2618 for k in range(24)]]
        _shape(c, ruff, (238, 234, 226), OW * 0.8)
        for k in range(7):
            c.line([(p[0] - 42 + k * 14, p[1] - 22 + (k % 2) * 6), (p[0] - 36 + k * 14, p[1] + 20)], rgba((190, 184, 172)), 1.2)
        # (the neck again above the ruff)
        hi = _tube(npath[int(n * 0.36):], widths[int(n * 0.36):])
        if len(hi) >= 3:
            _poly(c, hi, col["neck"])
    if kind == "peacock":
        def scale(l):
            for i in range(3, n - 2, 2):
                x, y = npath[i]
                w = widths[i]
                l.line(catmull([(x - w * 0.4, y - 4), (x, y + 5), (x + w * 0.4, y - 4)], False, 4), rgba((70, 150, 230), 150), 1.4)
        _clip(c, neck, scale)
    if kind == "parrot":
        # the rose ring: black from the chin round the cheek, a pink band behind it on the nape
        ring = catmull([Hd(0.62, 0.55), Hd(0.1, 0.98), Hd(-0.6, 0.9), Hd(-1.0, 0.45)], False, 8)
        c.line(ring, rgba((24, 22, 26)), 6.5)
        c.line([(x - 5, y + 7) for x, y in ring[len(ring) // 2:]], rgba((236, 120, 150)), 5)
    if kind == "crane" and len(npath) > 6:
        c.line(npath[4:-3], rgba((214, 214, 208), 160), 1.4)


def _head_marks(a, c, head, Hd):
    sp = a.bs
    kind = a.bk
    col = sp["col"]
    if kind == "crow":
        # black face, crown and throat; the grey of the neck comes up over the nape
        _clip(c, head, lambda l: l.ellipse(*Hd(-1.05, 0.25), sp["hr"] * 0.75, sp["hr"] * 1.0, col["neck"], None, 0))
        _clip(c, head, lambda l: l.line(catmull([Hd(-0.6, -0.8), Hd(0.2, -0.86), Hd(0.8, -0.5)], False, 5), rgba((70, 76, 110), 160), 3))
    if kind == "sparrow":
        hr = sp["hr"]
        _clip(c, head, lambda l: l.poly(catmull([Hd(-1.2, -0.25), Hd(-0.2, -0.3), Hd(0.25, -0.12), Hd(0.2, 0.2), Hd(-0.6, 0.55), Hd(-1.3, 0.5)], True, 6),
                                        (146, 84, 44), None, 0))                                   # chestnut from the eye to the nape
        _clip(c, head, lambda l: l.ellipse(*Hd(-0.1, 0.5), hr * 0.56, hr * 0.36, (214, 208, 198), None, 0))     # the pale cheek
        _clip(c, head, lambda l: l.poly(catmull([Hd(0.3, -0.2), Hd(1.1, -0.2), Hd(1.1, 0.5), Hd(0.75, 1.2), Hd(0.2, 1.2), Hd(0.38, 0.5)], True, 6),
                                        (30, 28, 28), None, 0))                                    # black lores and bib
    if kind == "kingfisher":
        _clip(c, head, lambda l: l.poly(catmull([Hd(0.2, 0.42), Hd(1.2, 0.3), Hd(1.1, 1.2), Hd(0.0, 1.3)], True, 6), WHITE, None, 0))
    if kind == "myna":
        # the bare yellow skin behind and under the eye
        c.poly(catmull([Hd(0.12, -0.2), Hd(0.5, -0.1), Hd(0.3, 0.3), Hd(-0.3, 0.36), Hd(-0.52, 0.08), Hd(-0.2, -0.12)], True, 6), (248, 204, 40), None, 0)
    if kind == "peacock":
        hr = sp["hr"]
        for k in range(7):                                      # the crest: bare shafts, each with a blue tuft
            g = -1.95 + k * 0.13
            tip = Hd(-0.15 + math.cos(g) * 2.3, -0.7 + math.sin(g) * 2.3)
            c.line([Hd(-0.15, -0.75), tip], rgba((30, 40, 60)), 1.6)
            c.ellipse(tip[0], tip[1], hr * 0.2, hr * 0.15, (30, 120, 220), INK, 0.8)
        _clip(c, head, lambda l: l.brush(catmull([Hd(-0.5, -0.5), Hd(0.2, -0.56), Hd(0.8, -0.34)], False, 5), 5, 3, color=WHITE))
        _clip(c, head, lambda l: l.brush(catmull([Hd(-0.5, 0.42), Hd(0.2, 0.34), Hd(0.75, 0.2)], False, 5), 9, 4, color=WHITE))
    if kind == "hen":
        hr = sp["hr"]
        big = 1.7 if a.rooster else 1.0
        comb = [Hd(-0.5, -0.75)]
        for k in range(4):
            comb += [Hd(-0.35 + k * 0.34, -0.95 - (0.5 if k % 2 == 0 else 0.34) * big - 0.1 * big), Hd(-0.18 + k * 0.34, -0.9)]
        comb += [Hd(0.95, -0.55), Hd(0.3, -0.6)]
        _shape(c, catmull(comb, True, 4), (212, 34, 38), OW * 0.7)
        _shape(c, catmull([Hd(0.5, 0.5), Hd(0.86, 0.62), Hd(0.8, 0.9 + 0.6 * big), Hd(0.52, 1.0 + 0.6 * big), Hd(0.36, 0.8)], True, 6), (212, 34, 38), OW * 0.7)
        _clip(c, head, lambda l: l.ellipse(*Hd(0.38, 0.06), hr * 0.52, hr * 0.46, (226, 70, 62), None, 0))
        _clip(c, head, lambda l: l.ellipse(*Hd(-0.3, 0.42), hr * 0.2, hr * 0.26, (240, 232, 220), None, 0))    # the ear lobe
    if kind == "vulture":
        _clip(c, head, lambda l: l.ellipse(*Hd(-0.2, -0.9), sp["hr"] * 1.0, sp["hr"] * 0.42, (84, 76, 78), None, 0))
    if kind == "eagle":
        _clip(c, head, lambda l: l.ellipse(*Hd(-0.9, 0.1), sp["hr"] * 0.7, sp["hr"] * 1.0, light(col["head"], 0.2), None, 0))
    if kind == "duck" and col["head"] == SPEC["duck"]["col"]["head"]:
        pass
    if kind == "crane":
        c.poly(catmull([Hd(0.4, -0.2), Hd(1.0, -0.12), Hd(1.0, 0.3), Hd(0.5, 0.2)], True, 4), (190, 206, 110), None, 0)       # the bare lores


def _eye(a, c, Hd, closed):
    sp = a.bs
    kind = a.bk
    hr = sp["hr"]
    ex, ey = {"duck": (0.3, -0.3), "crane": (0.35, -0.12), "parrot": (0.26, -0.18), "kingfisher": (0.3, -0.16), "vulture": (0.3, -0.2),
              "peacock": (0.25, -0.1)}.get(kind, (0.32, -0.2))
    e = Hd(ex, ey)
    er = hr * {"eagle": 0.22, "pigeon": 0.2, "sparrow": 0.17, "owl": 0.3, "crane": 0.26, "peacock": 0.24, "vulture": 0.2, "hen": 0.2}.get(kind, 0.18)
    if closed:
        c.line(catmull([(e[0] - er, e[1]), (e[0], e[1] + er * 0.6), (e[0] + er, e[1])], False, 5), rgba((20, 16, 14)), 1.8)
        return
    if kind == "parrot":
        c.circle(e[0], e[1], er * 1.5, (232, 120, 60), None, 0)
    if kind == "pigeon":
        c.circle(e[0], e[1], er * 1.35, (200, 204, 214), None, 0)
    iris = sp["col"]["eye"]
    c.circle(e[0], e[1], er, iris, INK, 1.1)
    if sum(iris) > 200:
        c.circle(e[0] + er * 0.1, e[1], er * 0.56, (14, 10, 8), None, 0)
    c.circle(e[0] - er * 0.25, e[1] - er * 0.32, er * 0.26, (255, 255, 255), None, 0)
    if kind in ("eagle",):
        c.brush(catmull([Hd(ex - 0.42, ey - 0.26), Hd(ex, ey - 0.36), Hd(ex + 0.46, ey - 0.16)], False, 5), 3.0, 1.2, 6.0)     # the brow


def _beak(a, c, Hd, open_k, flip):
    sp = a.bs
    kind_b, bl, th, arch, hook = sp["beak"]
    hr = sp["hr"]
    col = sp["col"]["beak"]
    if kind_b == "owl":
        return
    L, T, A = bl / hr, th / hr, arch / hr
    b0 = sp["hs"][0] * 0.72
    gape = 0.16 * open_k
    low = shade(col, 0.84)
    if kind_b == "parrot":
        # the parakeet's beak: short and deep, the upper half a round hook over the small lower one
        up = catmull([Hd(b0 - 0.1, -0.5), Hd(b0 + 0.45, -0.52), Hd(b0 + 0.84, -0.1), Hd(b0 + 0.74, 0.5 - gape), Hd(b0 + 0.56, 0.74 - gape),
                      Hd(b0 + 0.5, 0.3), Hd(b0 + 0.1, 0.24)], True, 6)
        lo = catmull([Hd(b0 - 0.05, 0.26), Hd(b0 + 0.44, 0.34 + gape), Hd(b0 + 0.4, 0.62 + gape * 1.6), Hd(b0 + 0.05, 0.68)], True, 5)
        _shape(c, lo, (60, 40, 40) if not a.spec.get("beak") else low, OW * 0.8)
        _shape(c, up, col, OW * 0.8)
        return
    if kind_b == "duck":
        # the flat bill: broad, level, round at the end, a little nail at the tip
        up = catmull([Hd(b0 - 0.05, -0.34), Hd(b0 + L * 0.45, -0.16), Hd(b0 + L * 0.95, -0.12), Hd(b0 + L * 1.02, 0.1), Hd(b0 + L * 0.9, 0.24),
                      Hd(b0 + L * 0.4, 0.2), Hd(b0 - 0.05, 0.26)], True, 6)
        lo = catmull([Hd(b0 - 0.05, 0.2), Hd(b0 + L * 0.85, 0.22 + gape * 2.2), Hd(b0 + L * 0.8, 0.36 + gape * 2.2), Hd(b0 - 0.05, 0.46)], True, 5)
        _shape(c, lo, low, OW * 0.8)
        _shape(c, up, col, OW * 0.8)
        c.circle(*Hd(b0 + L * 0.3, -0.1), 2.6, shade(col, 0.5), None, 0)
        c.ellipse(*Hd(b0 + L * 0.96, 0.08), hr * 0.08, hr * 0.1, shade(col, 0.7), None, 0)
        return
    if kind_b == "raptor":
        up = catmull([Hd(b0 - 0.2, -0.46), Hd(b0 + L * 0.5, -0.44), Hd(b0 + L * 0.95, -0.12), Hd(b0 + L * 1.0, 0.3), Hd(b0 + L * 0.84, 0.62 - gape),
                      Hd(b0 + L * 0.74, 0.22), Hd(b0 - 0.2, 0.2)], True, 6)
        lo = catmull([Hd(b0 - 0.2, 0.18), Hd(b0 + L * 0.66, 0.24 + gape * 2), Hd(b0 + L * 0.5, 0.46 + gape * 2), Hd(b0 - 0.2, 0.5)], True, 5)
        _shape(c, lo, low, OW * 0.8)
        _shape(c, up, col, OW * 0.8)
        cere = (250, 210, 60) if a.bk == "eagle" else (150, 144, 140)
        c.poly(catmull([Hd(b0 - 0.24, -0.5), Hd(b0 + L * 0.3, -0.48), Hd(b0 + L * 0.34, 0.2), Hd(b0 - 0.24, 0.22)], True, 4), cere, INK, 1.0)
        c.circle(*Hd(b0 + L * 0.16, -0.2), 2.4, (40, 30, 26), None, 0)
        if a.bk == "vulture":
            c.poly(catmull([Hd(b0 + L * 0.5, -0.4), Hd(b0 + L * 0.95, -0.1), Hd(b0 + L * 0.84, 0.5), Hd(b0 + L * 0.7, 0.1)], True, 4), (206, 204, 196), None, 0)
        return
    # the common beak: a wedge with an arched top edge and, on some, a small hook at the tip
    up = catmull([Hd(b0 - 0.1, -T * 0.92), Hd(b0 + L * 0.5, -T * 0.62 - A), Hd(b0 + L, T * 0.1 + hook * T), Hd(b0 + L * 0.9, T * 0.2),
                  Hd(b0 - 0.1, T * 0.16)], True, 6)
    lo = catmull([Hd(b0 - 0.1, T * 0.08), Hd(b0 + L * 0.88, T * 0.16 + gape * (2.0 if L < 1.6 else 1.0) + 0.02), Hd(b0 + L * 0.5, T * 0.72 + gape * 1.2),
                  Hd(b0 - 0.1, T * 0.9)], True, 5)
    lcol = low
    if a.bk == "sparrow":
        lcol = (90, 80, 76)
    _shape(c, lo, lcol, OW * 0.8)
    _shape(c, up, col, OW * 0.8)
    if a.bk == "pigeon":
        c.ellipse(*Hd(b0 + 0.1, -T * 0.9), hr * 0.2, hr * 0.13, (240, 238, 232), INK, 0.8)
    if a.bk == "crow":
        c.line([Hd(b0, -T * 0.5), Hd(b0 + L * 0.5, -T * 0.34)], rgba((90, 90, 104), 160), 1.4)
        for k in range(3):                                                                      # the bristles over the nostril
            c.line([Hd(b0 - 0.05, -T * 0.7 + k * 0.08), Hd(b0 + 0.36, -T * 0.6 + k * 0.08)], rgba((20, 20, 24)), 1.2)
    if a.bk == "crane":
        c.line([Hd(b0, T * 0.12), Hd(b0 + L * 0.9, T * 0.16)], rgba(shade(col, 0.6)), 1.0)
    if a.bk == "kingfisher":
        c.line([Hd(b0, T * 0.12), Hd(b0 + L * 0.9, T * 0.16)], rgba(shade(col, 0.62)), 1.2)


def _owl_head(a, c, hc, hr, open_k, closed):
    """🦉 the spotted owlet looks at you: a round head with no ear tufts, white brows over two big yellow eyes"""
    sp = a.bs
    col = sp["col"]
    hx, hy = hc[0] + 6, hc[1] + hr * 0.08
    hp = ellipse_pts(hx, hy, hr * 1.08, hr * 0.94, 44)
    _poly(c, hp, col["head"])
    c.line(hp + [hp[0]], INK, OW)

    def spots(l):
        for k in range(22):
            g = k * 2.4
            r = hr * (0.55 + 0.4 * ((k * 5) % 7) / 7)
            l.circle(hx + math.cos(g) * r, hy - abs(math.sin(g)) * r * 0.9 - hr * 0.05, 4.5, (240, 234, 220), None, 0)
        l.ellipse(hx, hy + hr * 0.62, hr * 0.75, hr * 0.3, (238, 232, 220), None, 0)                 # the white throat band
    _clip(c, hp, spots)
    for side in (-1, 1):
        ex, ey = hx + side * hr * 0.42, hy + hr * 0.02
        c.ellipse(ex, ey, hr * 0.44, hr * 0.42, (226, 216, 198), None, 0)                              # the facial disc
        c.line(catmull([(ex - side * hr * 0.4, ey + hr * 0.3), (ex + side * hr * 0.28, ey + hr * 0.42), (ex + side * hr * 0.5, ey)], False, 6),
               rgba((120, 100, 84)), 1.6)
        if closed:
            c.line(catmull([(ex - hr * 0.24, ey), (ex, ey + hr * 0.1), (ex + hr * 0.24, ey)], False, 5), rgba((30, 22, 18)), 2.2)
        else:
            c.circle(ex, ey, hr * 0.27, col["eye"], INK, 1.5)
            c.circle(ex, ey + 1, hr * 0.14, (14, 10, 8), None, 0)
            c.circle(ex - hr * 0.07, ey - hr * 0.09, hr * 0.05, (255, 255, 255), None, 0)
    c.brush(catmull([(hx - hr * 0.84, hy - hr * 0.2), (hx - hr * 0.4, hy - hr * 0.46), (hx, hy - hr * 0.26)], False, 6), 3, 7, 9, (250, 248, 240))
    c.brush(catmull([(hx + hr * 0.84, hy - hr * 0.2), (hx + hr * 0.4, hy - hr * 0.46), (hx, hy - hr * 0.26)], False, 6), 3, 7, 9, (250, 248, 240))
    tip = 0.56 if not open_k else 0.5
    c.poly(catmull([(hx - hr * 0.1, hy + hr * 0.16), (hx + hr * 0.1, hy + hr * 0.16), (hx + hr * 0.05, hy + hr * 0.4), (hx, hy + hr * tip),
                    (hx - hr * 0.05, hy + hr * 0.4)], True, 4), col["beak"], INK, 1.1)
    if open_k:
        c.poly([(hx - hr * 0.07, hy + hr * 0.52), (hx + hr * 0.07, hy + hr * 0.52), (hx, hy + hr * 0.66)], shade(col["beak"], 0.8), INK, 1.0)


def _folded_wing(a, c, B, P):
    """the wing folded against the body: small coverts at the shoulder, a row of greater coverts, then the long
    flight feathers lying over one another to the tip"""
    sp = a.bs
    kind = a.bk
    col = sp["col"]
    wl = sp["wing"]
    wing = col["wing"]
    sink = 0.0
    pts = [B(0.52, -0.52), B(0.1, -0.9), B(-0.5, -0.74), B(-wl * 0.8, -0.3), B(-wl, 0.06 + sink), B(-wl * 0.72, 0.3), B(-0.3, 0.44), B(0.3, 0.3)]
    wp = catmull(pts, True, 8)
    _shape(c, wp, wing, OW * 0.85)
    fl = col["flight"]

    def feathers(l):
        # the flight feathers: the rear part of the wing, darker, each feather a long line to the tip
        l.poly([B(-0.22, -1.2), B(-0.36, 0.0), B(-0.2, 0.8), B(-wl - 0.4, 0.8), B(-wl - 0.4, -1.2)], fl, None, 0)
        for k in range(6):
            l.line([B(-0.3 - k * 0.03, -0.5 + k * 0.17), B(-wl * (0.98 - 0.045 * k), 0.04 + k * 0.05)], rgba(shade(fl, 0.6) if sum(fl) > 150 else light(fl, 0.22), 200), 1.4)
        # the greater coverts: a row of rounded feather ends
        for k in range(6):
            p = B(-0.2 - 0.02 * k, -0.62 + k * 0.19)
            l.ellipse(p[0] + 10, p[1], sp["rx"] * 0.17, sp["ry"] * 0.115, shade(wing, 0.9), None, 0, rot=P.tilt + P.pitch)
            l.line(catmull([(p[0] - sp["rx"] * 0.1, p[1] - sp["ry"] * 0.1), (p[0] - sp["rx"] * 0.17, p[1]), (p[0] - sp["rx"] * 0.1, p[1] + sp["ry"] * 0.1)], False, 4),
                   rgba(shade(wing, 0.6), 190), 1.3)
        # the small coverts at the shoulder
        for k in range(8):
            p = B(0.34 - (k % 4) * 0.13, -0.5 + (k // 4) * 0.3 + (k % 2) * 0.08)
            l.line(catmull([(p[0] - 9, p[1] - 9), (p[0] - 16, p[1]), (p[0] - 9, p[1] + 9)], False, 4), rgba(shade(wing, 0.66), 150), 1.2)
    _clip(c, wp, feathers)
    if kind == "sparrow":
        def streaks(l):
            for k in range(8):
                l.brush([B(0.3 - k * 0.14, -0.84), B(0.18 - k * 0.16, 0.2)], 8, 4, color=(50, 36, 30))
            l.brush([B(0.36, -0.2), B(-0.26, -0.02)], 9, 6, color=(246, 242, 232))
        _clip(c, wp, streaks)
    if kind == "pigeon":
        for k in range(2):
            _clip(c, wp, lambda l, k=k: l.brush([B(-0.2 - k * 0.3, -0.7), B(-0.34 - k * 0.3, 0.42)], 16, 12, color=(44, 46, 58)))
    if kind == "myna":
        _clip(c, wp, lambda l: l.ellipse(*B(-0.42, 0.2), sp["rx"] * 0.2, sp["ry"] * 0.13, WHITE, None, 0, rot=P.tilt))
    if kind == "kingfisher":
        _clip(c, wp, lambda l: l.ellipse(*B(0.3, -0.42), sp["rx"] * 0.36, sp["ry"] * 0.36, (104, 46, 28), None, 0, rot=P.tilt))
        _clip(c, wp, lambda l: l.ellipse(*B(0.0, -0.1), sp["rx"] * 0.3, sp["ry"] * 0.26, (28, 30, 44), None, 0, rot=P.tilt))
    if kind == "peacock":
        def bars(l):
            for k in range(13):
                l.line(catmull([B(0.48 - k * 0.07, -0.86), B(0.4 - k * 0.07, -0.3), B(0.44 - k * 0.07, 0.36)], False, 5), rgba((112, 98, 86)), 2.0)
        _clip(c, wp, lambda l: bars(l))
        _clip(c, wp, lambda l: l.poly([B(-0.42, -1.2), B(-0.52, 0.8), B(-wl - 0.4, 0.8), B(-wl - 0.4, -1.2)], fl, None, 0))
    if kind == "parrot":
        _clip(c, wp, lambda l: l.ellipse(*B(0.36, -0.5), sp["rx"] * 0.14, sp["ry"] * 0.12, (150, 60, 70), None, 0))      # (the male's maroon shoulder)
    if kind == "crow":
        _clip(c, wp, lambda l: l.line(catmull([B(0.4, -0.6), B(-0.2, -0.76), B(-0.8, -0.5)], False, 5), rgba((84, 92, 140), 150), 4))
    if kind == "duck" and col["wing"][0] > 200:
        c.line(catmull([B(-0.3, 0.42), B(-wl * 0.7, 0.3), B(-wl, 0.06)], False, 5), rgba((200, 200, 196)), 1.4)


def _open_wing(a, c, B, P, far):
    """a wing spread in flight. Seen from the side it stands above the body when raised (its underside to us, for
    the near wing) and hangs below when lowered (its upper side); the tip trails behind the arm."""
    sp = a.bs
    col = sp["col"]
    R = sp["span"]
    C = sp["rx"] * 1.0                                       # the chord at the body
    sh = B(0.36, -0.42)
    phi, flex = P.wing_phi, getattr(P, "wing_flex", 0.0)
    side = -1.0 if far else 1.0
    if far:
        sh = (sh[0] + 14, sh[1] - 8)
        phi = phi * 0.94 + 0.05

    def Wp(cx, r):
        f = phi + flex * r * r
        near = 0.84 if (math.sin(phi) < 0 and not far) else 1.0      # (lowered toward us: a little foreshortened)
        y = -r * R * near * math.sin(f) + side * r * R * getattr(P, "wing_depth", 0.2) * abs(math.cos(f))
        x = cx * C * (1.0 - 0.25 * r) - r * R * 0.16 - r * r * R * 0.06 * (1.0 - math.sin(f))
        return (sh[0] + x, sh[1] + y)

    upper_side = (math.sin(phi) < 0.12) != far                # which face of the wing we see
    base = col["wing"] if upper_side else col["under"]
    flight = col["flight"] if upper_side else mix(col["under"], col["flight"], 0.45)
    if far:
        base, flight = shade(base, 0.84), shade(flight, 0.84)
    nf = sp.get("fingers", 0)
    # the long primaries of the big soaring birds stand apart like fingers
    if nf:
        for k in range(nf):
            v = k / (nf - 1)
            b0 = Wp(0.46 - 0.6 * v, 0.64)
            tip = Wp(0.5 - 0.8 * v, 1.04 - 0.24 * v * v)
            mid = Wp(0.5 - 0.72 * v, 0.86 - 0.1 * v)
            path = [b0, mid, tip]
            c.brush(path, R * 0.085 + OW * 2, R * 0.03 + OW * 2, R * 0.09 + OW * 2, INK)
            c.brush(path, R * 0.085, R * 0.03, R * 0.09, flight)
    lead = [(0.5, 0.0), (0.62, 0.18), (0.66, 0.42), (0.6, 0.7), (0.5, 0.9), (0.36, 1.0)]
    trail = [(0.16, 0.97), (-0.08, 0.86), (-0.3, 0.7), (-0.46, 0.5), (-0.56, 0.28), (-0.52, 0.0)]
    if nf:
        lead = [(0.5, 0.0), (0.62, 0.18), (0.66, 0.42), (0.58, 0.68)]
        trail = [(-0.2, 0.72), (-0.44, 0.54), (-0.56, 0.34), (-0.6, 0.16), (-0.52, 0.0)]
    outline = [Wp(x, r) for x, r in catmull(lead + trail, True, 6)]
    _shape(c, outline, base, OW * 0.85)

    def feathers(l):
        # the flight feathers: a band along the rear edge, every feather's edge drawn
        band = [Wp(x, r) for x, r in catmull([(0.5, 1.15), (0.3, 0.8), (0.24, 0.5), (0.12, 0.2), (0.0, -0.1), (-1.0, -0.1), (-1.0, 1.15)], True, 5)]
        l.poly(band, flight, None, 0)
        fl_ink = rgba(shade(flight, 0.62) if sum(flight) > 200 else light(flight, 0.2), 190)
        for k in range(13):
            r = 0.06 + k * 0.072
            l.line([Wp(0.3 - 0.3 * (1 - r) - 0.04, r * 0.96), Wp(-0.62 + 0.9 * r * r, r + 0.07)], fl_ink, 1.3)
        # a row of coverts over their bases
        for k in range(10):
            r = 0.06 + k * 0.08
            p = Wp(0.3 - 0.3 * (1 - r), r * 0.96)
            l.circle(p[0], p[1], R * 0.04, shade(base, 0.9), None, 0)
    _clip(c, outline, feathers)
    kind = a.bk
    if kind == "myna":
        _clip(c, outline, lambda l: l.poly(catmull([Wp(0.34, 0.56), Wp(0.34, 0.74), Wp(-0.02, 0.8), Wp(-0.3, 0.66), Wp(-0.2, 0.52)], True, 5), WHITE, None, 0))
    if kind == "pigeon" and upper_side:
        for k in range(2):
            _clip(c, outline, lambda l, k=k: l.brush([Wp(-0.2 - k * 0.2, 0.05), Wp(-0.16 - k * 0.2, 0.5)], 14, 10, color=(44, 46, 58)))
    if kind == "kingfisher":
        _clip(c, outline, lambda l: l.poly(catmull([Wp(0.4, 0.5), Wp(0.36, 0.74), Wp(-0.1, 0.78), Wp(-0.36, 0.6), Wp(-0.2, 0.46)], True, 5), WHITE if not upper_side else (120, 200, 250), None, 0))
    if kind == "vulture" and not upper_side:
        _clip(c, outline, lambda l: l.poly([Wp(0.6, -0.1), Wp(0.5, 0.7), Wp(0.14, 0.7), Wp(0.1, -0.1)], (236, 232, 224), None, 0))
    c.line([Wp(x, r) for x, r in catmull(lead, False, 6)], rgba(shade(base, 0.6)), 2.0)


def _water_line(a, c, B, P):
    """afloat: the water closes over the lower body, a ripple either side"""
    sp = a.bs
    y = 0.0
    x0, x1 = B(-1.3, 0)[0], B(1.25, 0)[0]
    # (rub out what is under the water)
    box = c.P([(c.x0, y + 2), (c.x1, c.y1)])
    c.d.rectangle([box[0], box[1]], fill=(0, 0, 0, 0))
    for k, (w, al) in enumerate(((1.0, 230), (1.25, 150))):
        mx = (x0 + x1) / 2
        hw = (x1 - x0) / 2 * w
        pts = catmull([(mx - hw, y + 3 + k * 9), (mx - hw * 0.5, y + 7 + k * 9), (mx, y + 4 + k * 9), (mx + hw * 0.5, y + 7 + k * 9), (mx + hw, y + 3 + k * 9)], False, 6)
        c.line(pts, (236, 246, 250, al), 3.0)


# ------------------------------------------------------------------------------------------------ one frame
def frame(a, t, moving, talking, mouth, dist, action):
    """the bird's picture at time t: (image, the pixel of the ground point under it, pixels per stage unit)"""
    sp = a.bs
    action = action or "idle"
    seed = _seed(a) % 97
    lift = 0.0
    var = 0
    walker = sp["moves"] in ("walk",)
    afloat = action == "swim" and a.bk == "duck" and getattr(a, "in_water", True)
    if afloat and a.bk == "duck":
        mode, u = "swim", int((t / 2.0) % 1.0 * 8) / 8.0
        var = int(t / 1.3 + seed) % 5
    elif moving and (action == "fly" or not (walker or (sp.get("hops") and action in ("walk", "hop")))):
        # in the air
        f = sp["flap"]
        if sp.get("glide"):
            cyc = (t * f / 3.2) % 1.0                    # some beats, then a long glide on spread wings
            if cyc < 0.4:
                mode, u = "fly", int(((cyc / 0.4) * 2 % 1.0) * 12) / 12.0
            else:
                mode, u = "glide", int(((cyc - 0.4) / 0.6) * 6) / 6.0
        else:
            mode, u = "fly", int(((t * f) % 1.0) * 12) / 12.0
        lift = -(250 + 0.5 * (sp["tib"] + sp["tars"])) - 22 * math.sin(2 * math.pi * t * (f if not sp.get("glide") else 0.4) + 1.2)
    elif moving and sp.get("hops"):
        mode, u = "hop", int(((t * 3.2) % 1.0) * 10) / 10.0
    elif moving:
        A = min(sp["tars"] * 0.62, 62)
        cyc = max(30.0, 2 * A / 0.6 * a.size * (1.5 if action in ("run", "chase", "flee") else 1.0))
        u = ((dist / cyc) % 1.0) if dist is not None else ((t * 2.2) % 1.0)
        mode, u = "walk", int(u * 16) % 16 / 16.0
    elif action in ("sleep", "dead", "die"):
        mode, u = "sleep", int((t / 3.0) % 1.0 * 6) / 6.0
    elif action in ("sit", "lie", "rest"):
        mode, u = "sit", int((t / 3.0) % 1.0 * 6) / 6.0
        var = int(t / 1.7 + seed) % 5
    elif a.bk == "peacock" and action in ("dance", "celebrate", "jump"):
        mode, u = "display", 0.0
        var = int(t / 0.8 + seed) % 5
    else:
        mode, u = "stand", 0.0
        var = int(t / 1.15 + seed) % 5                   # a bird looks about in quick jerks, holding still between
        if sp.get("peck") and not talking and (t > 2.2 or action == "eat") and action in ("idle", "eat", "work", "search", ""):
            cyc = (t + seed * 0.37) % 6.5
            if cyc < 1.6 or action == "eat":
                # pecking at the ground: down, up, down
                k = abs(math.sin(math.pi * (cyc if action != "eat" else t * 1.3) / 0.8))
                mode, var = "peck", int(k * 4 + 0.5) / 4.0
                if var == 0:
                    mode, var = "stand", 0
    open_k = 1.0 if talking and mouth not in ("X", "A") and int(t * 8) % 2 == 0 else 0.0
    blink = mode not in ("sleep",) and ((t + seed * 0.1) % 4.1) < 0.1
    key = (mode, u, var, open_k, blink)
    got = a._fcache.get(key)
    if got is None:
        if len(a._fcache) > 140:
            a._fcache.clear()
        got = _render(a, mode, u, var, open_k, blink)
        a._fcache[key] = got
    if lift:
        img, (px, py), ppu = got
        return img, (px, py - lift * a.size * a.ppu), ppu
    return got

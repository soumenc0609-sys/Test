"""
Faces in the Indian 2D story-cartoon style: near-front view turned slightly to the right
(the whole character is mirrored when it faces left). Head units: head centre (0, 0),
crown about y=-82, chin about y=+64.

Every feature (eyes, brows, mouth) is drawn separately so it can be swapped while animating:
blinking, lip-sync mouth shapes and expressions.
"""
from draw import INK, bezier, catmull, ellipse_pts, light, mix, rgba, shade

LIP = (150, 38, 62)
LIP_MALE_K = 0.55          # men: lips close to the skin colour
MOUTH_IN = (70, 18, 22)
TONGUE = (205, 92, 100)
TEETH = (250, 248, 240)
SCLERA = (252, 252, 250)
IRIS = (72, 44, 28)


def face_outline(f):
    """f: face params. Returns the closed outline of the face/skull (narrow oval, high cheekbones, tapered chin)."""
    w = f["w"]          # width multiplier
    jaw = f["jaw"]      # 1 = soft female jaw, >1 square male jaw
    ch = f["chin"]
    if f.get("flat"):
        # comic caricature (reference4): a round, chubby head - full cheeks and a wide soft jaw instead of a tapered chin
        c2 = ch * 0.4
        return catmull([
            (2, -86), (33 * w, -80), (49 * w, -57), (53 * w, -24), (54 * w, 8), (50 * w, 32), (39 * w, 52 + c2),
            (21, 64 + c2), (6, 68 + c2), (-6, 68 + c2), (-23, 63 + c2), (-41 * w, 50 + c2), (-51 * w, 30), (-54 * w, 4),
            (-52 * w, -22), (-48 * w, -54), (-30 * w, -78),
        ], True, 10)
    if f.get("jowls"):
        # 🫃 a fat face (2026-11-21): the skull as usual, the lower half full and round - soft jowls as wide as the
        # cheekbones and a heavy rounded chin (making the whole face wider put square corners on the jaw that stuck
        # out past the ears and hair like a flap)
        j = f["jowls"]
        return catmull([
            (2, -86), (33 * w, -80), (49 * w, -57), (52 * w, -24), (54 * w * j, 4), (52 * w * j, 26), (44 * j, 48 + ch * 0.4),
            (27 * j, 64 + ch), (8, 71 + ch), (-8, 71 + ch), (-27 * j, 63 + ch), (-44 * j, 46 + ch * 0.3), (-53 * w * j, 22),
            (-54 * w * j, 0), (-51 * w, -22), (-48 * w, -54), (-30 * w, -78),
        ], True, 10)
    pts = [
        (2, -86), (33 * w, -80), (49 * w, -57), (52 * w, -24), (50 * w, 4), (45 * w * jaw, 27), (34 * jaw, 46 + ch * 0.4),
        (18 * jaw ** 0.5, 61 + ch), (6, 66 + ch), (-6, 65 + ch), (-21 * jaw ** 0.5, 57 + ch), (-37 * jaw, 40 + ch * 0.3),
        (-47 * w * jaw, 14), (-51 * w, -18), (-48 * w, -54), (-30 * w, -78),
    ]
    return catmull(pts, True, 10)


def draw_face_base(c, f):
    """skin, ears, cheek shading, nose, wrinkles/beard stubble. c: Canvas (head units)."""
    skin = f["skin"]
    sk_dark = shade(skin, 0.80)
    outline = face_outline(f)

    # ear (left side, visible unless long hair covers it). The comic caricature has big ears sticking out (ear_k),
    # and the far ear peeks out behind the other side of the head.
    if f.get("show_ear", True):
        k = f.get("ear_k", 1.0)

        def ek(pts, mirror=False, kk=k):
            out = [(-50 + (x + 50) * kk, 7 + (y - 7) * kk) for x, y in pts]
            return [(4 - x, y) for x, y in out] if mirror else out

        shape = [(-50, -12), (-60, -16), (-66, -4), (-64, 12), (-58, 24), (-50, 26)]
        fold = [(-56, -6), (-61, 2), (-58, 14)]
        if k > 1.0:
            far = catmull(ek(shape, True, k * 0.85), True, 8)
            c.poly(far, shade(skin, 0.86), INK, 1.8)
            c.line(catmull(ek(fold, True, k * 0.85), False, 6), INK, 1.0)
        ear = catmull(ek(shape), True, 8)
        c.poly(ear, skin, INK, 1.8)
        c.line(catmull(ek(fold), False, 6), INK, 1.0)
        if k > 1.0:
            c.clipped(ear, lambda l: l.poly(catmull(ek([(-52, -6), (-58, -8), (-60, 4), (-56, 18), (-51, 16)]), True, 6),
                                            mix(skin, (210, 110, 100), 0.25), None, 0))
        if f.get("earrings"):
            c.circle(-58, 32, 4.2, f["gold"], INK, 1.0)
            c.circle(-58, 40, 3.0, f["gold"], INK, 0.8)

    c.poly(outline, skin, INK, 2.2)
    if f.get("jowls"):
        # the second chin: a soft fold under the jaw line
        ch = f["chin"]
        c.line(catmull([(-30, 58 + ch), (-14, 66 + ch), (0, 68 + ch), (14, 66 + ch), (30, 58 + ch)], False, 8),
               rgba(shade(skin, 0.62)), 2.0)

    # cel shade on the shadow side + under the chin
    def sh(l):
        l.poly(catmull([(-70, -90), (-36, -88), (-42, -40), (-40, 0), (-30, 34), (-12, 62), (-30, 82), (-80, 60)], True, 8),
               sk_dark, None, 0)
        l.poly(catmull([(-30, 58), (0, 66), (30, 58), (28, 80), (-28, 80)], True, 6), sk_dark, None, 0)
    flat = f.get("flat")          # comic caricature (reference4): flat colour inside thick ink, no shading
    if not flat:
        c.clipped(outline, sh)

    def sockets(l):
        for (ex, ey, hw) in ((-21, -4, 13.5), (23, -4, 12.6)):
            l.ellipse(ex, ey - 6, hw + 3, 8, mix(skin, sk_dark, 0.45), None, 0)
    if not flat:
        c.clipped(outline, sockets)

    # blush
    if f.get("blush"):
        def bl(l):
            l.ellipse(-28, 22, 11, 6, mix(skin, (230, 110, 110), 0.35), None, 0)
            l.ellipse(32, 22, 8, 5, mix(skin, (230, 110, 110), 0.30), None, 0)
        c.clipped(outline, bl)

    # nose like the story-channel style: one line from the brow down the shadow side, nostrils, soft tip shadow
    nk = f.get("nose", 1.0)
    nc = mix(INK, sk_dark, 0.25)
    if f.get("bulb_nose"):
        # comic caricature: a big droopy nose in the face's own colour - a narrow bridge from between the eyes that
        # swells into a big rounded tip - inked, with a cel shadow on the shadow side and two nostril curves
        nose = catmull([(-2, -14), (4, -14), (10, -3), (18, 9), (21, 21), (14, 32), (1, 35), (-13, 31), (-19, 19),
                        (-13, 6), (-6, -3)], True, 8)
        if f.get("flat"):
            # like reference4: the nose is a big round tip under the eyes, inked only around its sides and
            # bottom. The closed outline ran up between the eyes and joined them like the bridge of spectacles.
            c.poly(nose, skin, None, 0)
            c.line(catmull([(13, 3), (18, 10), (21, 21), (14, 32), (1, 35), (-13, 31), (-19, 19), (-15, 9), (-10, 3)],
                           False, 8), INK, 2.0)
        else:
            c.poly(nose, skin, INK, 2.0)
        if not f.get("flat"):
            c.clipped(nose, lambda l: l.poly(catmull([(-30, -20), (0, -20), (-2, 10), (-4, 34), (-30, 34)], True, 4),
                                             mix(skin, sk_dark, 0.8), None, 0))
        c.ellipse(7, 14, 3.6, 2.4, light(skin, 0.45), None, 0)
        c.brush(catmull([(-11, 27), (-7, 31), (-2, 31)], False, 4), 0.6, 0.6, 1.4)
        c.brush(catmull([(5, 31), (10, 31), (14, 27)], False, 4), 0.6, 0.6, 1.4)
        if f.get("male"):
            c.brush(catmull([(-6, 57 + f["chin"]), (2, 59 + f["chin"]), (10, 57 + f["chin"])], False, 4), 0.6, 0.6, 1.4,
                    mix(INK, skin, 0.5))
        nk = None
    if nk is not None:
        _plain_nose(c, f, skin, sk_dark, nk, nc)
    _age_and_stubble(c, f, skin, sk_dark, outline)


def _plain_nose(c, f, skin, sk_dark, nk, nc):
    # the bridge line starts between the brows (a grown man's long nose, like the reference's) and thickens to the tip
    top = -24 if nk >= 1.1 else -14
    c.brush(catmull([(-1, top), (-3, -6), (-5, 6), (-6, 14 * nk), (-4, 20 * nk)], False, 6), 0.4, 1.7 if nk >= 1.1 else 1.4, color=nc)
    if nk >= 1.1:
        # a rounder tip with a highlight and a fuller nostril wing
        c.ellipse(3, 21 * nk, 6.5, 4.5, mix(skin, (255, 235, 215), 0.18), None, 0)
        c.brush(catmull([(10, 16 * nk), (14, 21 * nk), (12, 26 * nk)], False, 5), 0.4, 0.4, 1.3, mix(INK, sk_dark, 0.4))
    c.brush(catmull([(-7, 21 * nk + 2), (-9, 24 * nk + 2), (-5, 27 * nk + 2), (0, 27 * nk + 2)], False, 5), 1.0, 0.6, 1.8)
    c.brush(catmull([(6, 27 * nk + 2), (11, 27 * nk + 2), (14, 24 * nk + 2), (12, 21 * nk + 2)], False, 5), 0.6, 1.0, 1.6)
    c.ellipse(-1, 25.5 * nk + 2, 1.9, 1.0, shade(skin, 0.5), None, 0)
    c.ellipse(7, 25.5 * nk + 2, 1.9, 1.0, shade(skin, 0.5), None, 0)
    c.poly(catmull([(-6, 16 * nk), (-2, 22 * nk), (-6, 28 * nk), (-10, 24 * nk)], True, 4), mix(skin, sk_dark, 0.7), None, 0)

    # philtrum + chin hint
    c.line([(3, 33 * nk), (3, 37)], mix(INK, skin, 0.6), 0.8)
    if f.get("male"):
        c.brush(catmull([(-6, 57 + f["chin"]), (2, 59 + f["chin"]), (10, 57 + f["chin"])], False, 4), 0.6, 0.6, 1.4,
                mix(INK, skin, 0.5))


def _age_and_stubble(c, f, skin, sk_dark, outline):
    # age lines
    if f.get("old"):
        lc = mix(INK, sk_dark, 0.45)
        for y in (-48, -42):
            c.brush(catmull([(-28, y), (0, y - 3), (30, y)], False, 6), 0.4, 0.4, 1.2, lc)
        c.brush(catmull([(-8, 30), (-14, 42), (-12, 52)], False, 5), 0.4, 0.4, 1.4, lc)
        c.brush(catmull([(26, 30), (31, 42), (29, 52)], False, 5), 0.4, 0.4, 1.4, lc)
        for x0, s in ((-34, -1), (40, 1)):
            for k in range(3):
                c.line([(x0, -10 + k * 4), (x0 + s * 6, -12 + k * 5)], lc, 0.6)

    if f.get("story_lines") and not f.get("old"):
        # the grown men of the story channels: a line under each eye, the fold from the nose wing down past the
        # mouth corner and a shadow under the cheekbone - a lived-in face instead of a smooth doll's face
        # (no line under the eyes: on the younger men it read as tired bags; the reference's faces are clean there)
        lc = mix(INK, sk_dark, 0.65)
        c.brush(catmull([(-10, 26), (-17, 36), (-17, 46)], False, 6), 0.3, 0.8, 1.2, lc)
        c.brush(catmull([(17, 26), (24, 36), (24, 45)], False, 6), 0.3, 0.8, 1.1, lc)

        def cheek(l):
            l.poly(catmull([(-46, 14), (-34, 22), (-30, 40), (-40, 46), (-50, 34)], True, 6), mix(skin, sk_dark, 0.55), None, 0)
        c.clipped(outline, cheek)

    if f.get("stubble"):
        def stub(l):
            l.poly(catmull([(-46, 22), (-30, 46), (8, 68), (40, 46), (50, 20), (38, 40), (8, 58), (-24, 40)], True, 6),
                   mix(skin, f["hair"], 0.22), None, 0)
        c.clipped(outline, stub)


# ----------------------------------------------------------------------------- eyes
EYES = {"L": (-21, -4, 13.5), "R": (23, -4, 12.6)}   # centre x, y, half-width (far eye is narrower)


def _eye_shape(cx, cy, hw, side, open_k=1.0, female=True, up=0.0):
    """upper and lower lid curves (inner corner toward the nose)"""
    inner = 1 if side == "L" else -1          # direction to the nose
    xi, xo = cx + inner * hw, cx - inner * hw
    lift = 2.0 if female else 0.8             # outer corner raised a bit
    h_up = 8.5 * open_k
    h_lo = 4.8 * open_k
    upper = bezier((xi, cy + 1), (cx + inner * hw * 0.35, cy - h_up - 2 - up), (cx - inner * hw * 0.55, cy - h_up - up),
                   (xo, cy - lift), 18)
    lower = bezier((xo, cy - lift), (cx - inner * hw * 0.45, cy + h_lo), (cx + inner * hw * 0.4, cy + h_lo + 0.5),
                   (xi, cy + 1), 18)
    return upper, lower


def draw_eye(c, f, side, state="open", look=(2.0, 0.0), expr="neutral"):
    cx, cy, hw = EYES[side]
    female = not f.get("male")
    if f.get("old"):
        cy += 1
    k_open = {"open": 1.0, "wide": 1.3, "half": 0.45, "closed": 0.0, "happy": 0.0}.get(state, 1.0)
    if expr == "angry" and state == "open":
        k_open = 0.8
    if f.get("small_eyes"):
        k_open *= 0.85
        hw *= 0.92
    if f.get("eye_k"):     # comic caricature: big round eyes (the iris keeps its size -> a small dark pupil)
        hw *= f["eye_k"]
        k_open *= f["eye_k"] * 1.1
        cx += -5 if side == "L" else 6      # a little apart, so the bigger eyes don't run into the nose
        cy -= 5
    if k_open <= 0.05:
        # closed: a curved lid line with lashes (happy = upward arch)
        if state == "happy":
            pts = bezier((cx - hw, cy + 1), (cx - hw * 0.4, cy - 7), (cx + hw * 0.4, cy - 7), (cx + hw, cy + 1), 14)
        else:
            pts = bezier((cx - hw, cy - 1), (cx - hw * 0.4, cy + 5), (cx + hw * 0.4, cy + 5), (cx + hw, cy - 1), 14)
        c.brush(pts, 1.0, 1.4, 2.6)
        if female:
            outer = -1 if side == "L" else 1
            ox = cx + outer * hw
            for k in range(1):
                c.brush([(ox - outer * k * 4, cy + 1 + k * 0.6), (ox - outer * k * 4 + outer * 3, cy + 5 + k)], 1.2, 0.3)
        return
    if f.get("flat"):
        # comic caricature (reference4): big round white eyes in thick ink with a small iris and pupil; the upper lid
        # comes down as a flat skin-coloured cover (half closed, angry) instead of an almond shape
        rx = hw * 0.76
        ry = rx * (1.16 if state != "wide" else 1.3)
        ball = ellipse_pts(cx, cy, rx, ry, 44)
        c.poly(ball, SCLERA, None, 0)
        cover = {"half": 0.5, "wide": 0.0}.get(state, 0.12)
        if expr == "angry":
            cover = max(cover, 0.3)
        inner_s = 1 if side == "L" else -1

        def inside(l):
            ix, iy = cx + look[0] * 1.5 + inner_s * rx * 0.12, cy + ry * 0.12 + look[1] * 1.5
            r = rx * 0.40
            l.circle(ix, iy, r, f.get("iris", IRIS), INK, 0.9)
            l.circle(ix, iy, r * 0.55, (12, 8, 8), None, 0)
            l.circle(ix - r * 0.3, iy - r * 0.35, r * 0.24, (255, 255, 255), None, 0)
            if cover > 0.01:
                # the lid: straight, tilted down to the nose when angry
                tilt = ry * 0.45 if expr == "angry" else 0.0
                yo, yi = cy - ry + 2 * ry * cover - tilt * 0.5, cy - ry + 2 * ry * cover + tilt * 0.5
                xo, xi = cx - inner_s * (rx + 4), cx + inner_s * (rx + 4)
                l.poly([(xo, cy - ry - 6), (xi, cy - ry - 6), (xi, yi), (xo, yo)], f["skin"], None, 0)
                l.line([(xo, yo), (xi, yi)], INK, 1.8)
        c.clipped(ball, inside)
        c.poly(ball, None, INK, 1.7)
        return
    upper, lower = _eye_shape(cx, cy, hw, side, k_open, female)
    sclera = upper + lower[1:-1]
    c.poly(sclera, SCLERA, None, 0)

    def iris(l):
        ix, iy = cx + look[0], cy - 1 + look[1]
        r = (7.6 if side == "L" else 6.9) * f.get("iris_k", 1.0)
        if state == "wide":
            r *= 0.85
        l.circle(ix, iy, r, f.get("iris", IRIS), INK, 0.9)
        l.circle(ix, iy, r * 0.48, (12, 8, 8), None, 0)
        l.circle(ix - r * 0.35, iy - r * 0.4, r * 0.24, (255, 255, 255), None, 0)
        # lid shadow on the eyeball
        l.poly(upper + [(cx + 20, cy - 30), (cx - 20, cy - 30)], (200, 190, 196), None, 0)
        l.poly([(p[0], p[1] + 1.6) for p in upper] + [(cx + 20, cy - 30), (cx - 20, cy - 30)], (0, 0, 0, 0), None, 0)
    lay = c.__class__((c.x0, c.y0, c.x1, c.y1), c.ppu, c.ss)
    iris(lay)
    c.clipped(sclera, lambda l: l.paste(lay))

    # upper lid: thick ink, thicker toward the outer corner, + lash flick
    if side == "L":
        c.brush(upper, 1.1, 3.4 if female else 2.6, 2.8 if female else 2.2)
    else:
        c.brush(upper, 1.1, 3.0 if female else 2.3, 2.5 if female else 2.0)
    outer = -1 if side == "L" else 1
    ox, oy = upper[-1]
    if female:
        c.brush([(ox - outer * 1.0, oy + 0.6), (ox + outer * 2.5, oy - 1.6), (ox + outer * 5.0, oy - 4.0)], 3.0, 0.4)

    c.brush(lower[2:-3], 0.4, 0.4, 1.1, mix(INK, f["skin"], 0.35))
    # crease
    crease = [(p[0], p[1] - 4.8) for p in upper[3:-3]]
    c.brush(crease, 0.3, 0.3, 1.0, mix(INK, f["skin"], 0.45))
    if f.get("glasses"):
        pass


def draw_brow(c, f, side, expr="neutral"):
    cx, cy, hw = EYES[side]
    inner = 1 if side == "L" else -1
    y = cy - 18
    if f.get("eye_k"):
        cx += -5 if side == "L" else 6
        hw *= f["eye_k"]
        y -= 5 + 15 * (f["eye_k"] - 1)
    raise_in = {"neutral": 0, "angry": 5, "sad": -5, "surprised": -6, "scared": -6, "happy": -1, "think": -2, "brows": -5}.get(expr, 0)
    raise_out = {"surprised": -5, "scared": -3, "angry": -2, "sad": 2, "brows": -4}.get(expr, 0)
    xi, xo = cx + inner * (hw * 0.95), cx - inner * (hw * 1.25)
    if expr == "think" and side == "R":
        raise_in, raise_out = -5, -6
    pts = bezier((xi, y + raise_in), (cx + inner * hw * 0.2, y - 6 + raise_in * 0.5),
                 (cx - inner * hw * 0.6, y - 6.5 + raise_out * 0.6), (xo, y - 1 + raise_out), 16)
    thick = f.get("brow", 3.6)
    c.brush(pts, thick, 0.7, thick * 0.95, f.get("brow_color", f["hair"] if f["hair"] != (240, 240, 236) else (200, 200, 196)))


# ----------------------------------------------------------------------------- mouths
MOUTH_C = (3, 44)

# Rhubarb shapes -> (open height, half width, roundness, teeth, tongue)
SHAPES = {
    "X": (0.0, 13, 0.0, False, False),
    "A": (0.0, 12, 0.0, False, False),
    "B": (3.5, 13, 0.0, True, False),
    "C": (7.5, 13.5, 0.15, True, False),
    "D": (12.0, 14.5, 0.25, True, True),
    "E": (8.0, 11, 0.55, False, True),
    "F": (5.0, 7.5, 0.9, False, False),
    "G": (3.0, 13, 0.0, True, False),
    "H": (8.0, 12.5, 0.2, True, True),
    "smile": (0.0, 15, 0.0, False, False),
    "grin": (6.0, 16, 0.0, True, False),
    "frown": (0.0, 12, 0.0, False, False),
    "laugh": (13.0, 16, 0.1, True, True),
    "cry": (9.0, 14, 0.2, True, False),
    "shout": (14.0, 13, 0.4, True, True),
    "o": (10.0, 8, 0.9, False, False),
}


# The comic caricature's talking mouths (reference4): each sound has its own clearly different, big shape - a wide
# toothy grin for "ee / s", a tall open mouth for "aa", a small round one for "oo", the tongue up for "l" …
COMIC_SHAPES = {
    "B": (6.0, 16.5, 0.0, True, False),
    "C": (10.5, 17.0, 0.10, True, True),
    "D": (16.5, 17.5, 0.20, True, True),
    "E": (11.0, 11.0, 0.60, False, True),
    "F": (8.0, 6.5, 0.95, False, False),
    "G": (4.5, 12.0, 0.0, True, False),
    "H": (12.0, 13.5, 0.30, True, True),
}


def draw_mouth(c, f, shape="X", mood="neutral"):
    h, hw, rnd, teeth, tongue = SHAPES.get(shape, SHAPES["X"])
    if f.get("flat") and shape in COMIC_SHAPES:
        h, hw, rnd, teeth, tongue = COMIC_SHAPES[shape]
        if mood not in ("angry", "sad", "cry", "scared"):
            mood = "happy"          # the corners of a talking mouth go up (a friendly face, like the reference's)
    cx, cy = MOUTH_C
    male = f.get("male")
    lip = f.get("lip") or (mix(f["skin"], LIP, LIP_MALE_K) if male else LIP)
    lip_dark = shade(lip, 0.72)
    hw *= f.get("mouth_w", 1.0)
    h *= f.get("mouth_h", 1.0)
    curve = {"smile": -3.5, "grin": -3.0, "laugh": -2.5, "happy": -2.0, "frown": 3.5, "cry": 3.0, "sad": 2.5,
             "angry": 1.5}.get(shape if shape in ("smile", "grin", "frown", "laugh", "cry") else mood, 0.0)
    xl, xr = cx - hw, cx + hw
    if h <= 0.5:
        # closed: upper lip with cupid's bow + fuller lower lip
        mid = [(xl, cy + curve * 0.6), (cx - hw * 0.5, cy - 0.3), (cx, cy + 0.4), (cx + hw * 0.5, cy - 0.3),
               (xr, cy + curve * 0.6)]
        if shape == "A":
            mid = [(x, y + 0.2) for x, y in mid]
        upper = [(xl, cy + curve * 0.6), (cx - hw * 0.45, cy - 4.2), (cx - 1.5, cy - 3.4), (cx, cy - 2.6), (cx + 1.5, cy - 3.4),
                 (cx + hw * 0.45, cy - 4.2), (xr, cy + curve * 0.6)]
        lower = [(xr, cy + curve * 0.6), (cx + hw * 0.4, cy + 5.5 - curve * 0.2), (cx - hw * 0.4, cy + 5.5 - curve * 0.2),
                 (xl, cy + curve * 0.6)]
        if male:
            upper = [(x, cy + (y - cy) * 0.55) for x, y in upper]
            lower = [(x, cy + (y - cy) * 0.6) for x, y in lower]
        up_poly = catmull(upper, False, 6) + catmull(mid[::-1], False, 6)
        lo_poly = catmull(mid, False, 6) + catmull(lower, False, 6)
        c.poly(lo_poly, lip, None, 0)
        c.poly(up_poly, lip_dark, None, 0)
        if not male:
            c.ellipse(cx + 2, cy + 3, hw * 0.35, 1.2, light(lip, 0.35), None, 0)
        c.brush(catmull(mid, False, 6), 1.0, 1.0, 1.7)
        if not male:
            c.brush(catmull(lower, False, 6), 0.3, 0.3, 0.7, shade(lip, 0.55))
        # mouth corners
        for x in (xl, xr):
            c.brush([(x, cy + curve * 0.6), (x + (1 if x < cx else -1) * -1.5, cy + curve * 0.6 - 1.0 - (curve < 0) * 1.0)],
                    1.0, 0.3)
        return
    # open mouth
    rh = h
    top = cy - 1.5 - rnd * 1.5
    bot = cy + rh
    hw2 = hw * (1 - rnd * 0.35)
    inner = catmull([(cx - hw2, cy + curve * 0.5), (cx - hw2 * 0.55, top), (cx + hw2 * 0.55, top), (cx + hw2, cy + curve * 0.5),
                     (cx + hw2 * 0.6, bot), (cx - hw2 * 0.6, bot)], True, 8)
    outer = catmull([(cx - hw2 - 2, cy + curve * 0.5), (cx - hw2 * 0.5, top - 4.0), (cx, top - 2.8), (cx + hw2 * 0.5, top - 4.0),
                     (cx + hw2 + 2, cy + curve * 0.5), (cx + hw2 * 0.65, bot + 5.0), (cx - hw2 * 0.65, bot + 5.0)], True, 8)
    if male:
        outer = [(x, cy + (y - cy) * 0.92) for x, y in outer]
    c.poly(outer, lip, None, 0)
    c.poly(inner, MOUTH_IN, INK, 1.4)

    def insides(l):
        if teeth:
            l.poly([(cx - hw2 - 2, top - 5), (cx + hw2 + 2, top - 5), (cx + hw2 + 2, top + min(3.5, rh * 0.35)),
                    (cx - hw2 - 2, top + min(3.5, rh * 0.35))], TEETH, None, 0)
            if rh > 9:
                l.poly([(cx - hw2, bot - 2.2), (cx + hw2, bot - 2.2), (cx + hw2, bot + 3), (cx - hw2, bot + 3)], TEETH, None, 0)
        if tongue:
            l.ellipse(cx + 1, bot + 1, hw2 * 0.6, rh * 0.38, TONGUE, None, 0)
    c.clipped(inner, insides)
    c.brush(catmull([(cx - hw2 - 1, cy + curve * 0.5 + 0.5), (cx - hw2 * 0.6, bot + 5.3), (cx + hw2 * 0.6, bot + 5.3),
                     (cx + hw2 + 1, cy + curve * 0.5 + 0.5)], False, 6), 0.3, 0.3, 0.9, shade(lip, 0.55))


# ----------------------------------------------------------------------------- hair, marks, extras on the face
def draw_marks(c, f):
    if f.get("sindoor"):
        c.brush([(5, -58), (4, -70), (3, -84)], 3.6, 2.0, color=(196, 20, 30))
    if f.get("bindi"):
        c.circle(5, -34, 4.2, (200, 18, 34), (120, 10, 20), 0.8)
    if f.get("tilak"):
        c.brush([(5, -30), (5, -44), (5, -62)], 2.6, 1.4, 3.4, (226, 120, 30))
        c.brush([(3, -42), (5, -60)], 0.8, 0.5, color=(200, 24, 24))
    if f.get("tika"):
        c.brush([(5, -50), (5, -62)], 2.2, 0.6, color=(200, 18, 34))
    if f.get("nosering"):
        c.poly(ellipse_pts(20, 27, 4.0, 4.6, 24), None, rgba(f["gold"]), 1.2)


def draw_mustache(c, f, color, kind="mustache"):
    cx, cy = MOUTH_C
    if kind in ("beard", "longbeard"):
        pts = [(-44, 18), (-40, 40), (-26, 58), (-6, 68), (10, 70), (30, 60), (44, 38), (48, 16), (40, 30), (26, 50),
               (8, 56), (-14, 50), (-32, 34)]
        if kind == "longbeard":
            pts = [(-44, 18), (-42, 46), (-30, 80), (-10, 110), (10, 116), (28, 104), (42, 70), (48, 16), (40, 30),
                   (26, 50), (8, 58), (-14, 50), (-32, 34)]
        c.poly(catmull(pts, True, 6), color, INK, 1.8)
        for k in range(5):
            x = -24 + k * 12
            c.line(catmull([(x, 50), (x + 2, 62 if kind == "beard" else 82), (x, 72 if kind == "beard" else 100)], False, 4),
                   shade(color, 0.75), 0.8)
    # a thick, bushy village moustache like the reference's men: full under the nose, drooping past the mouth
    # corners, with hair strokes (the thin line before looked pencilled on)
    m = catmull([(cx - 2, cy - 12), (cx - 12, cy - 13), (cx - 22, cy - 8), (cx - 28, cy + 1), (cx - 27, cy + 7),
                 (cx - 21, cy + 2), (cx - 12, cy - 1), (cx, cy - 2.5), (cx + 12, cy - 1), (cx + 21, cy + 2), (cx + 26, cy + 7),
                 (cx + 27, cy + 1), (cx + 22, cy - 8), (cx + 12, cy - 13)], True, 6)
    c.poly(m, color, INK, 1.5)
    hl = mix(color, (255, 255, 255), 0.18) if sum(color[:3]) < 200 else shade(color, 0.8)
    for k in range(-5, 6):
        x = cx + k * 4.4
        c.line([(x, cy - 10 + abs(k) * 0.5), (x + k * 0.5, cy - 3 + abs(k) * 0.6)], hl, 0.6)


def draw_glasses(c, f):
    rim = (60, 40, 30)
    for side in ("L", "R"):
        cx, cy, hw = EYES[side]
        c.ellipse(cx, cy - 1, hw + 5, 10.5, None, rgba(rim), 1.6)
    c.line(catmull([(EYES["L"][0] + 18, -6), (3, -9), (EYES["R"][0] - 15, -6)], False, 4), rgba(rim), 1.4)
    c.line([(EYES["L"][0] - 18, -5), (-54, -8)], rgba(rim), 1.4)

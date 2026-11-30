"""
💧 Water as an object in a scene (2026-11-21), drawn by code. Water lies IN the ground and is seen in perspective:
the far side is a thin line, its bank shows as a strip of earth above the water, the water mirrors the sky (pale)
far away and is darker close by, ripples are short and flat. (The old river and pond were the same flat oval - a
puddle - and the canal a grey strip.)

    river_band - a river crossing the scene from side to side: wavy banks, the far bank's earth and reeds, ripples,
                 reflections, stones and grass on the near bank
    pond       - a village pond: an uneven grassy rim, the mud bank inside, lily pads and lotus flowers, reeds
    canal      - an irrigation canal running straight away from the viewer to the horizon between raised mud bunds,
                 green paddy beside it
"""
import math
import random

from draw import INK, catmull, light, mix, rgba, shade

HORIZON = -545          # (a little under the painted horizon at -560: where far things meet the ground)


def _rng(seed):
    return random.Random(seed * 131 + 17)


def _colours(p):
    day = p.time == "day"
    water = (68, 124, 152) if day else (22, 34, 48)
    if p.time == "evening":
        water = (96, 110, 130)
    return day, water, light(water, 0.42 if day else 0.18), shade(water, 0.66)


def _gradient(lay, poly, top, bottom, far_col, near_col, steps=24):
    """fill poly with water that is pale (the sky in it) far away and darker close by"""
    def bands(l):
        for k in range(steps):
            y0 = top + (bottom - top) * k / steps
            y1 = top + (bottom - top) * (k + 1) / steps + 2
            l.poly([(-9000, y0), (9000, y0), (9000, y1), (-9000, y1)], mix(far_col, near_col, k / (steps - 1.0)), None, 0)
    lay.clipped(poly, bands)


def _reeds(p, lay, x, y, s, rnd, n=6, h=150):
    for b in range(n):
        hh = rnd.uniform(0.6, 1.0) * h * s
        lean = rnd.uniform(-30, 30) * s
        bx = x + (b - n / 2) * 7 * s
        lay.brush([(bx, y), (bx + lean * 0.4, y - hh * 0.6), (bx + lean, y - hh)], 7 * s, 1 * s, color=shade(p.fol, rnd.uniform(0.6, 1.05)))
    if rnd.random() < 0.5:                                    # a bulrush head
        lay.ellipse(x + 4 * s, y - h * s * 0.8, 5 * s, 18 * s, p.dim((110, 70, 40)), None, 0)


def _stones(p, lay, pts, s, rnd, n):
    for _ in range(n):
        x, y = pts[rnd.randrange(len(pts))]
        lay.ellipse(x + rnd.uniform(-20, 20) * s, y + rnd.uniform(-4, 8) * s, rnd.uniform(14, 34) * s, rnd.uniform(8, 16) * s,
                    shade(p.dim((150, 146, 138)), rnd.uniform(0.7, 1.0)), shade(p.dim((70, 66, 60)), 0.8), 1.0)


def _ripples(lay, x0, x1, top, bottom, col, s, rnd, n):
    for _ in range(n):
        u = rnd.random() ** 0.8
        y = top + (bottom - top) * u
        ln = (24 + 120 * u) * s
        x = rnd.uniform(x0, x1 - ln)
        lay.line([(x, y), (x + ln, y)], rgba(col, rnd.randint(80, 160)), max(1.0, (1.2 + 2.4 * u) * s))


# ------------------------------------------------------------------------------------------------ river
def river_band(p, lay, x, base, s, seed):
    """a river crossing the whole scene from side to side at this depth"""
    rnd = _rng(seed)
    day, water, sky, deep = _colours(p)
    earth = shade(p.grnd, 0.72)
    half = 150 * s                                          # half the river's width, seen from the bank
    span = 5600
    xs = [x - span / 2 + k * span / 22 for k in range(23)]
    far = catmull([(xx, base - half + rnd.uniform(-16, 16) * s) for xx in xs], False, 4)
    near = catmull([(xx, base + half + rnd.uniform(-22, 22) * s) for xx in xs], False, 4)
    bank_h = 22 * s                                         # the far bank's earth seen above the water
    lay.poly(far + [(xx, yy + 40 * s) for xx, yy in reversed(near)], shade(p.grnd, 0.86), None, 0)     # the worn ground round it
    lay.poly([(xx, yy - bank_h) for xx, yy in far] + list(reversed(far)), earth, None, 0)
    body = far + list(reversed(near))
    _gradient(lay, body, base - half, base + half, sky, deep)
    # the far bank and its grass mirrored, a dark wet line where the water meets the earth
    lay.poly(far + [(xx, yy + 26 * s) for xx, yy in reversed(far)], rgba(shade(p.fol, 0.55), 110), None, 0)
    lay.line(far, rgba(shade(earth, 0.6)), max(1.0, 3 * s))
    _ripples(lay, x - span / 2, x + span / 2, base - half * 0.7, base + half * 0.9, sky, s, rnd, 60)
    lay.line(near, rgba(shade(earth, 0.55)), max(1.0, 4 * s))
    for k in range(18):                                     # reeds on both banks
        px, py = far[rnd.randrange(len(far))]
        _reeds(p, lay, px, py - bank_h * 0.6, s * 0.6, rnd, 5, 120)
    for k in range(12):
        px, py = near[rnd.randrange(len(near))]
        if abs(px - x) > 500 * s:                           # (the middle of the near bank stays open)
            _reeds(p, lay, px, py + 8 * s, s, rnd, 6, 170)
    _stones(p, lay, near, s, rnd, 14)


# ------------------------------------------------------------------------------------------------ pond
def pond(p, lay, x, base, s, seed):
    """a village pond seen from its bank: an uneven oval sunk into the ground"""
    rnd = _rng(seed)
    day, water, sky, deep = _colours(p)
    rx, ry = 820 * s, 150 * s
    pts = []
    for k in range(18):
        a = 2 * math.pi * k / 18
        r = rnd.uniform(0.9, 1.06)
        pts.append((x + math.cos(a) * rx * r, base + math.sin(a) * ry * r))
    shore = catmull(pts, True, 5)
    grass = mix(p.grnd, p.fol, 0.55 if day else 0.3)
    lay.poly([(x + (px - x) * 1.12, base + (py - base) * 1.3 + 10 * s) for px, py in shore], shade(grass, 0.85), None, 0)   # the grassy rim
    earth = shade(p.grnd, 0.7)
    lay.poly(shore, earth, None, 0)                          # the mud bank inside the rim
    # the water sits lower than the rim: its far edge lies under the far bank (the earth shows there)
    surface = [(px, py + (14 * s if py < base else -6 * s)) for px, py in shore]
    surface = [(x + (px - x) * 0.96, base + (py - base) * 0.9 + 6 * s) for px, py in surface]
    _gradient(lay, surface, base - ry, base + ry, sky, deep)
    lay.clipped(surface, lambda l: l.poly([(x - rx * 1.2, base - ry * 1.2), (x + rx * 1.2, base - ry * 1.2),
                                            (x + rx * 1.2, base - ry * 0.55), (x - rx * 1.2, base - ry * 0.55)],
                                           rgba(shade(p.fol, 0.5), 90), None, 0))          # the far bank mirrored
    lay.line(surface + surface[:1], rgba(shade(earth, 0.55)), max(1.0, 3 * s))
    _ripples(lay, x - rx * 0.7, x + rx * 0.7, base - ry * 0.4, base + ry * 0.5, sky, s, rnd, 12)
    # lily pads (flat ellipses with a notch), some with a lotus
    leaf = p.dim((70, 138, 64))
    for k in range(9):
        lx = x + rnd.uniform(-0.6, 0.6) * rx
        ly = base + rnd.uniform(-0.25, 0.6) * ry
        depth = 0.55 + 0.45 * (ly - (base - ry)) / (2 * ry)
        lw, lh = 46 * s * depth, 14 * s * depth
        lay.ellipse(lx, ly, lw, lh, shade(leaf, rnd.uniform(0.85, 1.1)), shade(leaf, 0.5), 0.9)
        lay.poly([(lx, ly), (lx + lw * 0.9, ly - lh * 0.4), (lx + lw * 0.9, ly + lh * 0.1)], mix(water, deep, 0.5), None, 0)
        if k % 3 == 0:
            pink = p.dim((240, 160, 190))
            for pt in (-1, 0, 1):
                lay.ellipse(lx + pt * 9 * s * depth, ly - 20 * s * depth, 8 * s * depth, 16 * s * depth, pink, shade(pink, 0.6), 0.7, rot=pt * 0.5)
            lay.circle(lx, ly - 14 * s * depth, 4 * s * depth, (250, 214, 90), None, 0)
    # reeds at both ends, grass and stones along the near edge
    for side in (-1, 1):
        for k in range(3):
            _reeds(p, lay, x + side * rx * rnd.uniform(0.75, 0.98), base + rnd.uniform(-0.2, 0.4) * ry, s, rnd, 7, 190)
    near = [pt for pt in shore if pt[1] > base]
    _stones(p, lay, near, s, rnd, 8)
    for _ in range(26):
        gx, gy = near[rnd.randrange(len(near))]
        for b in range(3):
            lay.brush([(gx + b * 6 * s, gy + 10 * s), (gx + b * 6 * s + rnd.uniform(-12, 12) * s, gy - rnd.uniform(30, 70) * s)],
                      5 * s, 1 * s, color=shade(p.fol, rnd.uniform(0.7, 1.05)))


# ------------------------------------------------------------------------------------------------ canal
def canal(p, lay, x, base, s, seed):
    """an irrigation canal running straight away to the horizon between raised mud bunds"""
    rnd = _rng(seed)
    day, water, sky, deep = _colours(p)
    earth = p.dim((150, 112, 74))
    paddy = p.dim((96, 160, 72))
    near_y = 900                                             # (it runs out of the bottom of the picture toward the viewer)
    far_y = HORIZON
    s = s * 1.6                                              # (the near end is closer than the object's own place)
    vx = x * 0.55                                            # (the far end leans toward the middle of the picture)
    wn, wf = 260 * s, 6                                      # half the water's width near / far
    bn, bf = 110 * s, 3                                      # the bund's width near / far

    def at(t, off):
        """a point t of the way to the horizon (0 near, 1 far), `off` = across, in near-end units scaled by distance"""
        return (x + (vx - x) * t + off * (1 - t), near_y + (far_y - near_y) * t)

    # green paddy on both sides of the bunds
    for side in (-1, 1):
        lay.poly([at(0, side * (wn + bn)), at(0, side * (wn + bn + 900 * s)), at(1, side * 260), at(1, side * (wf + bf))], shade(paddy, 0.92), None, 0)
        for k in range(1, 12):                               # rows of the young rice
            t = 1 - (1 - k / 12.0) ** 2
            a, b = at(t, side * (wn + bn + 20 * s * (1 - t))), at(t, side * (wn + bn + 1500 * s))
            lay.line([a, b], rgba(shade(paddy, 0.7), 120), max(1.0, 3 * s * (1 - t)))
    # the bunds: a flat lit top and a darker slope down to the water
    for side in (-1, 1):
        top = [at(0, side * (wn + bn)), at(1, side * (wf + bf)), at(1, side * wf), at(0, side * wn)]
        lay.poly(top, light(earth, 0.1), shade(earth, 0.5), 1.0)
        slope = [at(0, side * (wn + bn * 0.12)), at(1, side * (wf + 1)), at(1, side * wf), at(0, side * wn)]
        lay.poly(slope, shade(earth, 0.7), None, 0)
        for k in range(18):                                  # grass tufts along the top of the bund
            t = rnd.random() ** 1.5
            gx, gy = at(t, side * (wn + bn * rnd.uniform(0.3, 0.9)))
            hh = (40 - 34 * t) * s
            lay.brush([(gx, gy), (gx + rnd.uniform(-6, 6) * s, gy - hh)], max(1.0, 5 * s * (1 - t)), 1, color=shade(p.fol, rnd.uniform(0.7, 1.05)))
    # the water: pale far away, darker near, its edges straight lines meeting at the horizon
    body = [at(0, -wn), at(1, -wf), at(1, wf), at(0, wn)]
    _gradient(lay, body, far_y, near_y, sky, deep, 30)
    for k in range(26):                                      # ripples across it, closer together far away
        t = 1 - (1 - (k + 0.5) / 26.0) ** 1.6
        a, b = at(t, -wn * rnd.uniform(0.2, 0.7)), at(t, wn * rnd.uniform(0.1, 0.6))
        lay.line([a, b], rgba(sky, 120), max(1.0, 2.4 * s * (1 - t)))
    lay.line([at(0, -wn), at(1, -wf)], rgba(shade(earth, 0.5)), max(1.0, 2 * s))
    lay.line([at(0, wn), at(1, wf)], rgba(shade(earth, 0.5)), max(1.0, 2 * s))
    # a small wooden sluice gate across the canal, a third of the way along
    t = 0.28
    a, b = at(t, -wn - bn * 0.2), at(t, wn + bn * 0.2)
    wood = p.dim((110, 76, 46))
    for px, py in (a, b):
        lay.poly([(px - 8 * s, py), (px + 8 * s, py), (px + 8 * s, py - 70 * s), (px - 8 * s, py - 70 * s)], wood, INK, 1.0)
    lay.line([(a[0], a[1] - 60 * s), (b[0], b[1] - 60 * s)], rgba(wood), max(1.0, 7 * s))

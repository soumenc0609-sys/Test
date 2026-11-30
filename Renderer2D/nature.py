"""
🌳 Nature painted the way it grows - used by scenery.py (all made by this code: no photographs, no AI).

  far_trees   the far edge of a wood: single trees of different kind, height and green, each with its trunk, a lobed
              crown, a dark underside and sunlit leaves (it was a band of round green discs - "bubbles")
  mountains   rock: a broken ridge with peaks and saddles, a sunlit and a shadow face to every peak, gullies, snow
              above the snow line, forest on the lower slopes and haze at the foot (it was a smooth green wave)
  hills       wooded hills: an uneven ridge with tree tops standing out of it, folds in shadow, leaf texture
  canopy      the roof of a forest: the crowns close overhead, the sky only shows through gaps
  tall_trunk  a forest tree whose crown is up in the canopy: a tall trunk with bark, buttress roots, limbs, creepers
  fern        undergrowth: arching fronds with leaflets
  leaf / blob the pointed leaf and the uneven outline everything above is built from
"""
import math
import random

from draw import bezier, catmull, light, mix, rgba, shade

TAU = math.tau


def _rng(seed):
    return random.Random(seed)


def leaf(lay, x, y, ln, wd, ang, col):
    """one leaf: broad near the stalk, pointed at the tip"""
    c, s = math.cos(ang), math.sin(ang)
    px, py = -s * wd, c * wd
    bx, by = x - c * ln * 0.25, y - s * ln * 0.25
    lay.poly([(x - c * ln, y - s * ln), (bx + px, by + py), (x + c * ln, y + s * ln), (bx - px, by - py)], col, None, 0)


def blob(cx, cy, rx, ry, rnd, n=14, jag=0.2):
    """an uneven, lobed outline (a crown, a bough, a rock) - never a circle"""
    p1, p2 = rnd.uniform(0, TAU), rnd.uniform(0, TAU)
    pts = []
    for i in range(n):
        a = i / n * TAU
        k = 1 + jag * (0.55 * math.sin(3 * a + p1) + 0.45 * math.sin(5 * a + p2)) + rnd.uniform(-jag, jag) * 0.45
        pts.append((cx + math.cos(a) * rx * k, cy + math.sin(a) * ry * k))
    return catmull(pts, True, 3)


def ridge(x0, x1, y, height, rnd, span, lo=(0.3, 0.55), hi=(0.7, 1.0), amp=0.1, rough=0.55, levels=4):
    """a skyline: peaks and saddles in turn, broken up finer and finer. Returns (points, peaks)."""
    ctrl = []
    x = x0 - span[1] * 0.5
    up = rnd.random() < 0.5
    while x < x1 + span[1]:
        ctrl.append((x, y - height * rnd.uniform(*(hi if up else lo)), up))
        up = not up
        x += rnd.uniform(*span)
    pts = [(cx, cy) for cx, cy, _ in ctrl]
    a = height * amp
    for _ in range(levels):
        out = [pts[0]]
        for (ax, ay), (bx, by) in zip(pts, pts[1:]):
            out.append(((ax + bx) / 2 + rnd.uniform(-0.15, 0.15) * (bx - ax), (ay + by) / 2 + rnd.uniform(-a, a)))
            out.append((bx, by))
        pts = out
        a *= rough
    return pts, [(cx, cy) for cx, cy, u in ctrl if u]


# ---------------------------------------------------------------------------------------------- the far wood
def _far_tree(p, lay, x, base, h, col, rnd):
    day = p.time == "day"
    # every tree its own green: some yellower (young leaves, sal), some bluer and darker (mango, jackfruit)
    c = mix(col, (150, 170, 84) if rnd.random() < 0.5 else (40, 92, 84), rnd.uniform(0.0, 0.24))
    c = shade(c, rnd.uniform(0.84, 1.06))
    wood = mix(shade(c, 0.5), (74, 54, 40), 0.45)
    kind = rnd.random()
    if kind < 0.1:
        # a palm standing over the others: a thin leaning stem and a head of drooping fronds
        top = (x + rnd.uniform(-0.12, 0.12) * h, base - h * 1.18)
        lay.brush([(x, base), ((x + top[0]) / 2 + rnd.uniform(-0.03, 0.03) * h, base - h * 0.6), top], h * 0.03, h * 0.018, color=wood)
        for k in range(9):
            a = -math.pi + k * math.pi / 8 + rnd.uniform(-0.12, 0.12)
            ln = h * rnd.uniform(0.24, 0.32)
            end = (top[0] + math.cos(a) * ln, top[1] + math.sin(a) * ln * 0.45 + ln * 0.42)
            mid = (top[0] + math.cos(a) * ln * 0.55, top[1] - ln * 0.2)
            lay.brush(bezier(top, mid, end, steps=8), h * 0.012, h * 0.004, h * 0.03, color=shade(c, 0.78 if k % 2 else 0.95))
        return
    tall = kind > 0.72                          # a tall narrow crown (sal, eucalyptus) between the broad ones
    rx, ry = (h * rnd.uniform(0.15, 0.2), h * rnd.uniform(0.3, 0.38)) if tall else (h * rnd.uniform(0.26, 0.36), h * rnd.uniform(0.22, 0.3))
    cy = base - h * (0.64 if tall else 0.7)
    lean = rnd.uniform(-0.05, 0.05) * h
    # trunk and two limbs into the crown
    lay.brush([(x, base), (x + lean * 0.5, base - h * 0.3), (x + lean, cy)], h * 0.04, h * 0.02, color=wood)
    for sx in (-1, 1):
        lay.brush([(x + lean * 0.6, base - h * 0.36), (x + lean + sx * rx * 0.5, cy - ry * 0.1)], h * 0.02, h * 0.008, color=wood)
    # the crown: a few uneven masses - first their shadow, then the leaves in the light
    parts = [(x + lean + rnd.uniform(-0.55, 0.55) * rx, cy + rnd.uniform(-0.5, 0.45) * ry, rnd.uniform(0.5, 0.72)) for _ in range(rnd.randint(4, 6))]
    parts.append((x + lean, cy, 0.8))
    dark = mix(shade(c, 0.56), (18, 42, 46), 0.3)
    for bx, by, k in parts:
        lay.poly(blob(bx + rx * 0.05, by + ry * 0.1, rx * k, ry * k, rnd, 12, 0.24), dark, None, 0)
    for bx, by, k in parts:
        lay.poly(blob(bx - rx * 0.04, by - ry * 0.08, rx * k * 0.86, ry * k * 0.8, rnd, 12, 0.3), c, None, 0)
    sun = mix(light(c, 0.22), (198, 214, 104), 0.4) if day else light(c, 0.1)
    lf = h * 0.03
    for _ in range(26):
        bx, by, k = parts[rnd.randrange(len(parts))]
        a, d = rnd.uniform(0, TAU), math.sqrt(rnd.random())
        lx, ly = bx + math.cos(a) * d * rx * k, by + math.sin(a) * d * ry * k
        lit = 0.5 - 0.5 * ((lx - bx) / max(1.0, rx * k) * 0.5 + (ly - by) / max(1.0, ry * k) * 0.85)
        tone = dark if lit < 0.38 else sun if lit > 0.62 else shade(c, rnd.uniform(0.8, 1.1))
        leaf(lay, lx, ly, lf * rnd.uniform(0.9, 1.5), lf * rnd.uniform(0.45, 0.7), rnd.uniform(-0.5, 1.2), tone)


def far_trees(p, y, depth, seed, height=260, col=None):
    from scenery import X0, X1
    rnd = _rng(seed)
    col = p.haze(col or p.fol, depth)
    lay = p.layer()
    # the dusk between the trunks, and the shadow at the foot of the wood
    lay.poly([(X0, y - height * 0.34), (X1, y - height * 0.34), (X1, y + 60), (X0, y + 60)], shade(col, 0.66), None, 0)
    for row, (tone, lo, hi) in enumerate(((0.3, 0.72, 1.0), (0.0, 0.5, 0.86))):
        c = mix(col, p.haze(col, 0.6), tone)          # the row behind is paler
        x = X0 - rnd.uniform(0, height * 0.3)
        trees = []
        while x < X1 + height * 0.3:
            trees.append((x, height * rnd.uniform(lo, hi)))
            x += height * rnd.uniform(0.2, 0.42)
        rnd.shuffle(trees)
        for tx, th in trees:
            _far_tree(p, lay, tx, y + 34 - row * 8, th, c, rnd)
    p.put(lay, blur=2.0)
    foot = p.layer()
    foot.poly([(X0, y + 4), (X1, y + 4), (X1, y + 64), (X0, y + 64)], rgba(shade(col, 0.6), 110), None, 0)
    p.put(foot, blur=4.0)


# ---------------------------------------------------------------------------------------------- mountains, hills
ROCK = {"day": (122, 124, 136), "evening": (128, 98, 108), "night": (40, 48, 66), "spooky": (36, 46, 54)}
SNOW = {"day": (246, 249, 253), "evening": (255, 220, 196), "night": (128, 142, 170), "spooky": (112, 128, 138)}


def mountains(p, y, depth, seed, height=1300, snow=True, span=(760, 1250)):
    from scenery import X0, X1, Y0
    rnd = _rng(seed)
    rock = p.haze(ROCK.get(p.time, ROCK["day"]), depth)
    white = p.haze(SNOW.get(p.time, SNOW["day"]), depth * 0.45)
    wood = p.haze(shade(p.fol, 0.8), depth * 0.75)
    pts, peaks = ridge(X0, X1, y, height, rnd, span, lo=(0.26, 0.5), hi=(0.6, 1.0), amp=0.075, rough=0.56, levels=4)
    poly = [(X0 - 50, y + 260)] + pts + [(X1 + 50, y + 260)]
    lay = p.layer()
    lay.poly(poly, rock, None, 0)
    w = (span[0] + span[1]) / 2

    def faces(l):
        # snow above the snow line: its lower edge runs in tongues down the gullies
        if snow:
            sl = y - height * 0.64
            edge = []
            x = X0 - 60
            while x < X1 + 60:
                edge.append((x, sl + rnd.uniform(-0.07, 0.03) * height))
                if rnd.random() < 0.55:                    # a tongue of snow lying in a gully, long or short
                    tx = x + rnd.uniform(30, 90)
                    edge.append((tx, sl + rnd.uniform(0.03, 0.2) * height))
                    edge.append((tx + rnd.uniform(14, 50), sl + rnd.uniform(-0.03, 0.04) * height))
                x += rnd.uniform(90, 300)
            l.poly([(X0 - 60, Y0), (X1 + 60, Y0)] + edge[::-1], white, None, 0)
            # bare rock showing through the snow
            for _ in range(46):
                rx_, ry_ = rnd.uniform(X0, X1), sl - rnd.uniform(0.0, 0.3) * height
                l.poly(blob(rx_, ry_, rnd.uniform(14, 44), rnd.uniform(8, 22), rnd, 8, 0.4), rgba(rock, 215), None, 0)

    def shadows(l):
        # every peak: the face away from the sun in shadow, along a broken line running down from the summit
        for px, py in peaks:
            zig = [(px, py - 40)]
            n = 7
            for t in range(1, n + 1):
                zig.append((px + w * 0.05 * t + rnd.uniform(-0.07, 0.07) * w, py + (y + 260 - py) * t / n))
            l.poly(zig + [(px + w * 1.05, y + 260), (px + w * 0.8, py - 40)], rgba(mix(shade(rock, 0.56), (40, 52, 84), 0.3), 150), None, 0)
            # gullies and ribs: dark on the shadow side, a thin light edge on the sunny side
            for k in range(9):
                sx = -1 if k % 2 else 1
                gx, gy = px + sx * w * rnd.uniform(0.04, 0.55), py + (y - py) * rnd.uniform(0.08, 0.5)
                line = [(gx, gy)]
                for _ in range(rnd.randint(4, 7)):
                    gx += sx * rnd.uniform(10, 46) + rnd.uniform(-14, 14)
                    gy += rnd.uniform(46, 110)
                    line.append((gx, gy))
                l.line(line, rgba(shade(rock, 0.62), 110), rnd.uniform(3.0, 6.0))
                l.line([(qx - 7, qy) for qx, qy in line], rgba(light(rock, 0.14), 55), 3.0)
        # ledges: short level strokes of light and dark across the faces
        for _ in range(90):
            lx, ly = rnd.uniform(X0, X1), y - rnd.uniform(0.12, 0.95) * height
            ln = rnd.uniform(30, 120)
            l.line([(lx, ly), (lx + ln, ly + rnd.uniform(-10, 16))], rgba(shade(rock, 0.74) if rnd.random() < 0.6 else light(rock, 0.12), 70), rnd.uniform(2.0, 4.0))

    def woods(l):
        # forest on the lower slopes, thinning out upwards
        top = []
        x = X0 - 60
        while x < X1 + 60:
            top.append((x, y - height * rnd.uniform(0.12, 0.2)))
            x += rnd.uniform(50, 130)
        l.poly([(X0 - 60, y + 260)] + top + [(X1 + 60, y + 260)], shade(wood, 0.86), None, 0)
        for _ in range(2600):
            # (thick on the foot of the mountain, single trees climbing a little way up the rock - not dots all over it)
            k = rnd.random()
            fx = rnd.uniform(X0, X1)
            fy = y + 200 - k * (height * 0.2 + 200) if rnd.random() < 0.94 else y - height * (0.15 + 0.1 * rnd.random() ** 2.4)
            r = rnd.uniform(10, 24) * (0.6 + height / 2600)
            l.poly(blob(fx, fy, r, r * 0.8, rnd, 7, 0.3), rgba(shade(wood, rnd.uniform(0.7, 1.08)), 205), None, 0)
    lay.clipped(poly, faces)
    lay.clipped(poly, shadows)        # (its own sheet: the shadow lies OVER the snow and tints it blue)
    lay.clipped(poly, woods)
    # the haze lying at the foot (each veil on its own sheet: a see-through shape drawn onto a sheet REPLACES what is
    # under it there - it does not mix with it)
    hz = p.horizon_c if p.time in ("day", "evening") else p.fogc
    for k, f in enumerate((0.34, 0.22, 0.1)):
        lay.clipped(poly, lambda l, f=f, k=k: l.poly([(X0, y - height * f), (X1, y - height * f), (X1, y + 260), (X0, y + 260)], rgba(hz, 22 + k * 8), None, 0))
    p.put(lay, blur=1.4)


def hills(p, y, depth, seed, height=420, col=None):
    from scenery import X0, X1
    rnd = _rng(seed)
    col = p.haze(col or mix(p.fol, (90, 110, 120), 0.4), depth)
    pts, peaks = ridge(X0, X1, y, height, rnd, (420, 820), lo=(0.3, 0.55), hi=(0.62, 1.0), amp=0.045, rough=0.5, levels=3)
    pts = catmull(pts, False, 3)
    poly = [(X0 - 50, y + 220)] + pts + [(X1 + 50, y + 220)]
    lay = p.layer()
    k = max(0.6, height / 300.0)
    # tree tops standing out of the skyline
    for qx, qy in pts[::2]:
        lay.poly(blob(qx + rnd.uniform(-8, 8), qy + 3 * k, rnd.uniform(11, 22) * k, rnd.uniform(9, 17) * k, rnd, 8, 0.3), shade(col, 0.94), None, 0)
    lay.poly(poly, col, None, 0)

    def cover(l):
        # the folds of the hills: the side away from the sun a little darker
        for px, py in peaks:
            zig = [(px, py - 30)]
            for t in range(1, 6):
                zig.append((px + rnd.uniform(0.0, 0.12) * 600 * t / 5, py + (y + 220 - py) * t / 5))
            l.poly(zig + [(px + 560, y + 220), (px + 430, py - 30)], rgba(shade(col, 0.8), 120), None, 0)
        # the woods on them: small crowns, dark and light
        lit = light(col, 0.12) if p.time == "day" else light(col, 0.05)
        for _ in range(int(900 * k)):
            fx, fy = rnd.uniform(X0, X1), y + 200 - rnd.random() * (height + 200)
            r = rnd.uniform(8, 19) * k
            tone = shade(col, rnd.uniform(0.78, 0.96)) if rnd.random() < 0.6 else lit
            l.poly(blob(fx, fy, r * 1.2, r * 0.8, rnd, 7, 0.3), rgba(tone, 150), None, 0)
    lay.clipped(poly, cover)
    hz = p.horizon_c if p.time in ("day", "evening") else p.fogc
    lay.clipped(poly, lambda l: l.poly([(X0, y - height * 0.2), (X1, y - height * 0.2), (X1, y + 220), (X0, y + 220)], rgba(hz, 40), None, 0))
    p.put(lay, blur=1.6)


# ---------------------------------------------------------------------------------------------- the forest
def canopy(p, seed, edge=-1420):
    """the roof of the forest: crowns closing overhead, their lower boughs hanging into the picture"""
    from scenery import X0, X1, Y0
    rnd = _rng(seed)
    col = shade(p.fol, 0.86)
    deep = mix(shade(col, 0.4), (14, 36, 40), 0.35)
    lay = p.layer()
    low = []
    x = X0 - 100
    while x < X1 + 200:
        low.append((x, edge + rnd.uniform(-220, 60)))
        x += rnd.uniform(140, 260)
    lay.poly([(X0 - 100, Y0), (X1 + 200, Y0)] + low[::-1], deep, None, 0)
    # gaps where the sky shows through
    skyc = light(p.horizon_c, 0.25) if p.time == "day" else p.horizon_c
    # the boughs higher up, in the shade of the roof (so the top is leaves, not one dark sheet)
    x = X0 + rnd.uniform(0, 200)
    k = 100
    while x < X1:
        r = rnd.uniform(260, 360)
        p.foliage_clump(lay, x, edge - 520 + rnd.uniform(-120, 80), r, shade(col, rnd.uniform(0.6, 0.74)), seed * 7 + k)
        x += r * rnd.uniform(1.0, 1.4)
        k += 1
    for _ in range(22):
        gx, gy = rnd.uniform(X0, X1), edge - rnd.uniform(260, 700)
        for _ in range(rnd.randint(2, 4)):
            leaf(lay, gx + rnd.uniform(-30, 30), gy + rnd.uniform(-22, 22), rnd.uniform(8, 18), rnd.uniform(4, 9), rnd.uniform(0, TAU), rgba(skyc, 150))
    # the hanging boughs along its edge, leaf by leaf
    x = X0 + rnd.uniform(0, 200)
    k = 0
    while x < X1:
        r = rnd.uniform(230, 330)
        p.foliage_clump(lay, x, edge - 150 + rnd.uniform(-90, 60), r, shade(col, rnd.uniform(0.85, 1.05)), seed * 7 + k)
        x += r * rnd.uniform(1.25, 1.7)
        k += 1
    p.put(lay, blur=1.4)


def tall_trunk(p, lay, x, base, s, seed, top=-1700, creepers=True):
    """a forest tree: its crown is up in the canopy - what one sees is the trunk"""
    rnd = _rng(seed)
    day = p.time == "day"
    wood = mix((98, 72, 50), (70, 78, 60), rnd.uniform(0.0, 0.4)) if day else shade((70, 54, 40), 0.6)
    w = 64 * s * rnd.uniform(0.8, 1.25)
    bend = rnd.uniform(-70, 70) * s
    h = base - top
    left = [(x - w * 1.5, base + 6), (x - w * 0.9, base - h * 0.08), (x - w * 0.78 + bend * 0.5, base - h * 0.5), (x - w * 0.6 + bend, top)]
    right = [(x + w * 0.6 + bend, top), (x + w * 0.8 + bend * 0.5, base - h * 0.5), (x + w * 0.95, base - h * 0.08), (x + w * 1.7, base + 6)]
    poly = catmull(left, False, 6) + catmull(right, False, 6)
    p.ground_shadow(lay, x + 70 * s, base + 10 * s, 330 * s, 28 * s, 70 if day else 44)
    # buttress roots running out over the ground
    for sx in (-1, 1):
        for k in range(2):
            ex = x + sx * w * rnd.uniform(2.2, 3.6)
            lay.brush([(x + sx * w * 0.5, base - h * rnd.uniform(0.05, 0.1)), (x + sx * w * 1.5, base - 14 * s), (ex, base + rnd.uniform(0, 14) * s)],
                      w * 0.7, w * 0.12, color=shade(wood, 0.9 if sx < 0 else 0.7))
    lay.poly(poly, wood, None, 0)

    def bark(l):
        l.poly([(x + w * 0.15 + bend * 0.3, base + 10), (x + w * 3, base + 10), (x + w * 3 + bend, top), (x + w * 0.1 + bend, top)], shade(wood, 0.66), None, 0)
        for _ in range(16):
            bx, yy = x + rnd.uniform(-w, w), base
            line = [(bx, yy)]
            while yy > top:
                yy -= rnd.uniform(50, 120) * s
                bx += rnd.uniform(-7, 7) * s + bend * 0.04
                line.append((bx, yy))
            l.line(line, rgba(shade(wood, rnd.uniform(0.42, 0.62)), 200), max(1.0, rnd.uniform(1.6, 3.4) * s))
        l.line([(x - w * 0.82, base - h * 0.06), (x - w * 0.66 + bend * 0.5, base - h * 0.5), (x - w * 0.5 + bend, top)], rgba(light(wood, 0.24), 200), max(1.0, 5 * s))
        # moss up the foot, lichen patches higher
        moss = mix(p.fol, (120, 150, 70), 0.3) if day else shade(p.fol, 0.9)
        for _ in range(26):
            my = base - rnd.random() ** 2 * h * 0.5
            l.poly(blob(x + rnd.uniform(-w, w * 0.4), my, rnd.uniform(8, 26) * s, rnd.uniform(6, 16) * s, rnd, 7, 0.4), rgba(moss, 150), None, 0)
        for _ in range(3):
            l.ellipse(x + rnd.uniform(-w * 0.4, w * 0.4) + bend * 0.4, base - rnd.uniform(0.2, 0.6) * h, 10 * s, 15 * s, shade(wood, 0.45), None, 0)
    lay.clipped(poly, bark)
    # a limb or two leaving the trunk high up
    for _ in range(rnd.randint(1, 2)):
        sx = rnd.choice((-1, 1))
        ly = base - h * rnd.uniform(0.62, 0.8)
        lay.brush([(x + bend * 0.7, ly), (x + bend * 0.7 + sx * 170 * s, ly - 150 * s), (x + bend + sx * 380 * s, top - 40)], w * 0.5, w * 0.2, color=shade(wood, 0.78))
    if creepers:
        vine = mix(p.fol, (60, 96, 40), 0.4) if day else shade(p.fol, 0.8)
        for _ in range(rnd.randint(1, 3)):
            vx = x + rnd.uniform(-w * 3.5, w * 3.5) + bend
            ln = rnd.uniform(0.25, 0.6) * h
            pts = [(vx + math.sin(t * 2.1) * 14 * s, top + ln * t / 8) for t in range(9)]
            lay.line(pts, rgba(shade(vine, 0.7)), max(1.0, 2.4 * s))
            for qx, qy in pts[1:]:
                for sx in (-1, 1):
                    leaf(lay, qx + sx * 12 * s, qy + 8 * s, 15 * s, 7 * s, 1.2 if sx > 0 else 1.9, shade(vine, rnd.uniform(0.8, 1.15)))


def fern(p, lay, x, base, s, seed):
    rnd = _rng(seed)
    g = mix(p.fol, (86, 150, 60), 0.4) if p.time == "day" else shade(p.fol, 0.85)
    for k in range(rnd.randint(7, 10)):
        a = -math.pi * rnd.uniform(0.12, 0.88)
        ln = rnd.uniform(150, 250) * s
        tip = (x + math.cos(a) * ln, base + math.sin(a) * ln * 0.75 + ln * 0.22)
        mid = (x + math.cos(a) * ln * 0.5, base + math.sin(a) * ln * 0.95)
        rib = bezier((x, base), mid, tip, steps=11)
        tone = shade(g, rnd.uniform(0.66, 1.08))
        lay.line(rib, rgba(shade(tone, 0.7)), max(1.0, 2.0 * s))
        for i in range(1, len(rib) - 1):
            (ax, ay), (bx, by) = rib[i], rib[i + 1]
            d = math.atan2(by - ay, bx - ax)
            sz = (1.0 - i / len(rib)) * 30 * s + 6 * s
            for sgn in (-1, 1):
                leaf(lay, ax + math.cos(d + sgn * 1.25) * sz * 0.8, ay + math.sin(d + sgn * 1.25) * sz * 0.8, sz, sz * 0.26, d + sgn * 1.05, tone)


# ---------------------------------------------------------------------------------------------- living ground, river, paddy
def turf(p, seed, horizon=-520, cover=0.6):
    """the ground of a village is not bare earth: grass grows over it in patches - thick and green away from where
    people walk, worn thin in between - and single blades stand in it"""
    from scenery import X0, X1, Y1
    rnd = _rng(seed * 3 + 1)
    day = p.time == "day"
    green = mix(p.grnd, p.fol, 0.5 if day else 0.3)
    lay = p.layer()
    spots = []
    for _ in range(int(300 * cover)):
        f = rnd.random() ** 0.8
        k = 0.22 + 0.9 * f
        tone = mix(green, p.fol, rnd.uniform(0.0, 0.25)) if rnd.random() < 0.7 else mix(green, (196, 184, 96) if day else p.grnd, 0.3)
        spots.append((rnd.uniform(X0, X1), horizon + 14 + f * (Y1 - horizon), rnd.uniform(120, 420) * k, rnd.uniform(14, 44) * k,
                      shade(tone, rnd.uniform(0.9, 1.06)), rnd.randrange(1 << 30)))
    # (a patch thins out into the earth: first every patch's thin outer growth, then the thick middles on top.
    # Blurring a see-through sheet instead left a dark rim round every patch - they looked like stains.)
    for x, y, rx, ry, tone, sd in spots:
        lay.poly(blob(x, y, rx, ry, _rng(sd), 12, 0.34), rgba(mix(p.grnd, tone, 0.45)), None, 0)
    for x, y, rx, ry, tone, sd in spots:
        lay.poly(blob(x, y, rx * 0.72, ry * 0.66, _rng(sd + 1), 11, 0.34), rgba(tone), None, 0)
    blade = shade(p.fol, 0.9) if day else shade(p.fol, 0.8)
    for x, y, rx, ry, tone, sd in spots:              # the blades stand thickest where the grass is
        k = ry / 30.0
        for _ in range(int(6 + rx / 22)):
            bx, by = x + rnd.uniform(-rx, rx), y + rnd.uniform(-ry, ry) * 0.8
            lay.line([(bx, by), (bx + rnd.uniform(-5, 5) * k, by - rnd.uniform(9, 24) * k)], rgba(shade(blade, rnd.uniform(0.78, 1.15))), max(1.0, 2.0 * k))
    p.put(lay, blur=0.8)

def reeds(p, lay, x, base, s, seed, n=14):
    """a clump of reeds at the water's edge: thin upright stalks bending at the tip, some with a brown head"""
    rnd = _rng(seed)
    g = mix(p.fol, (120, 150, 70), 0.4) if p.time == "day" else shade(p.fol, 0.85)
    for _ in range(n):
        bx = x + rnd.uniform(-60, 60) * s
        h = rnd.uniform(120, 250) * s
        lean = rnd.uniform(-40, 40) * s
        pts = bezier((bx, base), (bx + lean * 0.3, base - h * 0.6), (bx + lean, base - h), steps=6)
        lay.brush(pts, 5 * s, 1.2 * s, color=shade(g, rnd.uniform(0.7, 1.1)))
        if rnd.random() < 0.3:
            lay.ellipse(pts[-1][0], pts[-1][1] + 14 * s, 5 * s, 16 * s, (120, 84, 50) if p.time == "day" else (60, 46, 34), None, 0)


def country_boat(p, lay, x, y, s):
    """a Bengal country boat (nouka): a long curved hull with raised ends, plank lines, a thatched hood amidships and
    a bamboo pole - sitting IN the water, with its reflection"""
    day = p.time == "day"
    wood = (112, 76, 46) if day else (54, 40, 30)
    L, H = 360 * s, 64 * s
    lay.ellipse(x, y + 20 * s, L * 0.98, 16 * s, rgba((18, 30, 40), 80), None, 0)                   # its dark reflection
    hull = catmull([(x - L, y - H * 1.25), (x - L * 0.72, y - H * 0.25), (x - L * 0.3, y + H * 0.32), (x + L * 0.3, y + H * 0.32),
                    (x + L * 0.72, y - H * 0.25), (x + L, y - H * 1.25), (x + L * 0.62, y - H * 0.62), (x, y - H * 0.5), (x - L * 0.62, y - H * 0.62)], True, 6)
    lay.poly(hull, wood, (30, 22, 16), 1.6)
    lay.clipped(hull, lambda l: (
        l.poly([(x - L, y + H * 0.02), (x + L, y + H * 0.02), (x + L, y + H), (x - L, y + H)], rgba(shade(wood, 0.66), 230), None, 0),
        [l.line(catmull([(x - L, y - H * (1.0 - k * 0.3)), (x, y - H * (0.3 - k * 0.3)), (x + L, y - H * (1.0 - k * 0.3))], False, 8), rgba(shade(wood, 0.55), 220), max(1.0, 2 * s)) for k in (0, 1)]))
    lay.line(catmull([(x - L * 0.98, y - H * 1.22), (x - L * 0.62, y - H * 0.62), (x, y - H * 0.5), (x + L * 0.62, y - H * 0.62), (x + L * 0.98, y - H * 1.22)], False, 8),
             rgba(light(wood, 0.25), 230), max(1.0, 4 * s))
    # the hood (chhoi): a low arch of matting
    mat = (186, 156, 90) if day else (92, 80, 54)
    hood = catmull([(x - L * 0.34, y - H * 0.5), (x - L * 0.3, y - H * 1.5), (x, y - H * 1.95), (x + L * 0.3, y - H * 1.5), (x + L * 0.34, y - H * 0.5)], False, 8)
    lay.poly(hood, mat, (40, 30, 20), 1.4)
    lay.clipped(hood, lambda l: [l.line([(x - L * 0.4 + k * L * 0.1, y - H * 2), (x - L * 0.4 + k * L * 0.1 + 20 * s, y - H * 0.4)], rgba(shade(mat, 0.7), 200), max(1.0, 1.6 * s)) for k in range(9)])
    lay.ellipse(x, y - H * 0.95, L * 0.18, H * 0.42, shade(mat, 0.36), None, 0)                   # the dark opening
    lay.line([(x + L * 0.6, y - H * 0.6), (x + L * 0.95, y - H * 3.4)], rgba((190, 170, 110) if day else (96, 88, 60)), max(1.0, 5 * s))


def paddy(p, seed, top=-545, stand=(-36, 60)):
    """rice fields as they lie round a Bengal village: plots divided by raised earth bunds running away to the
    horizon, each plot its own stage - young green, deep green, ripening gold, one just flooded and mirroring the sky -
    the rice standing in rows. People stand on the broad bund (stand) in the middle."""
    from scenery import X0, X1, Y1
    rnd = _rng(seed * 5 + 2)
    day = p.time == "day"
    dim = (lambda c: c) if day else (lambda c: mix(shade(c, 0.42), p.grnd, 0.25))
    earth = dim((150, 118, 76))
    vx, vy = rnd.uniform(-300, 300), top - 30
    rows = [top, top + 60, top + 150, top + 290, stand[0], stand[1], stand[1] + 280, Y1 + 40]
    cols = [-26000 + k * 1150 + rnd.uniform(-120, 120) for k in range(46)]        # (at the bottom edge: they fan out from the far point)

    def xa(xb, y):
        return vx + (xb - vx) * (y - vy) / (Y1 + 40 - vy)
    lay = p.layer()
    for r in range(len(rows) - 1):
        y0, y1 = rows[r], rows[r + 1]
        if (y0, y1) == stand:
            continue
        depth = (y1 - top) / (Y1 - top)
        for c in range(len(cols) - 1):
            quad = [(xa(cols[c], y0), y0), (xa(cols[c + 1], y0), y0), (xa(cols[c + 1], y1), y1), (xa(cols[c], y1), y1)]
            kind = rnd.random()
            if max(q[0] for q in quad) < X0 or min(q[0] for q in quad) > X1:
                continue
            if kind < 0.2:
                base, stalk = (186, 166, 92), (214, 196, 118)            # ripe
            elif kind < 0.3:
                base, stalk = mix(p.sky_top, (120, 150, 140), 0.5), (70, 150, 64)   # flooded, seedlings in the water
            elif kind < 0.65:
                base, stalk = (78, 150, 58), (112, 184, 70)             # young
            else:
                base, stalk = (50, 122, 52), (78, 152, 60)              # full grown
            base, stalk = dim(base), dim(stalk)
            lay.poly(quad, base, None, 0)

            def crop(l, quad=quad, stalk=stalk, base=base, depth=depth, y0=y0, y1=y1, c=c):
                step = 9 + 34 * depth
                yy = y0 + step * 0.6
                while yy < y1:
                    h = (10 + 40 * depth) * rnd.uniform(0.8, 1.2)
                    xl, xr = max(X0, xa(cols[c], yy)), min(X1, xa(cols[c + 1], yy))
                    xx = xl + rnd.uniform(0, step)
                    while xx < xr:
                        l.line([(xx, yy), (xx + rnd.uniform(-5, 5) * depth, yy - h)], rgba(shade(stalk, rnd.uniform(0.8, 1.12)), 235), max(1.0, 1.2 + 2.4 * depth))
                        xx += step * rnd.uniform(0.7, 1.3)
                    l.line([(xl, yy + 2), (xr, yy + 2)], rgba(shade(base, 0.8), 120), max(1.0, 3 * depth))
                    yy += step
            crop(lay)                           # (the rows are cut to the plot by their own ends: no mask needed)
    # the bunds: earth ridges with grass on them, wider the nearer they are
    grass = dim((96, 140, 62))
    for r in range(1, len(rows) - 1):
        y = rows[r]
        if y in stand:
            continue
        w = 5 + 26 * (y - top) / (Y1 - top)
        lay.poly([(X0, y - w), (X1, y - w), (X1, y + w), (X0, y + w)], earth, None, 0)
        lay.line([(X0, y - w), (X1, y - w)], rgba(grass), max(1.0, w * 0.5))
    for c in range(len(cols)):
        w0, w1 = 4, 34
        if xa(cols[c], top) < X0 - 200 and xa(cols[c], Y1 + 40) < X0 - 200 or xa(cols[c], top) > X1 + 200 and xa(cols[c], Y1 + 40) > X1 + 200:
            continue
        lay.poly([(xa(cols[c], top) - w0, top), (xa(cols[c], top) + w0, top), (xa(cols[c], Y1 + 40) + w1, Y1 + 40), (xa(cols[c], Y1 + 40) - w1, Y1 + 40)], earth, None, 0)
    # the broad bund people walk and stand on
    lay.poly([(X0, stand[0]), (X1, stand[0]), (X1, stand[1]), (X0, stand[1])], earth, None, 0)
    for _ in range(260):
        gx, gy = rnd.uniform(X0, X1), rnd.uniform(stand[0], stand[1])
        if abs(gy - (stand[0] + stand[1]) / 2) < 22 and rnd.random() < 0.8:
            continue                                    # (the trodden middle stays bare)
        lay.line([(gx, gy), (gx + rnd.uniform(-6, 6), gy - rnd.uniform(12, 30))], rgba(shade(grass, rnd.uniform(0.8, 1.15))), 2.6)
    p.put(lay, blur=0.5)

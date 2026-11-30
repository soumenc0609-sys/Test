"""
🏠 The studio's own buildings for the 2D story-cartoon style (2026-11-21). Every shape here is drawn by code - no
picture of anybody else's is copied or traced; the buildings follow the common architectural styles of Bengal and
India, not any one drawing:

    village_house  - a Bengali mud house: plastered mud walls on a raised plinth, a curved thatched "chala" roof, a
                     verandah on bamboo posts, a tulsi stand in front, clay pots (ruined=True: the abandoned one)
    town_house     - a two-storey small-town house: coloured plaster, cornice bands, an iron-railed balcony, green
                     louvered shutters, a parapet with a water tank
    rajbari        - the king's palace: a red-sandstone front with rows of cusped arches, small domed pavilions
                     (chhatris) along the roof, two domed side pavilions, a tall central gate tower with a big dome
    zamindar_bari  - the zamindar's mansion: a two-storey colonial house, a portico of tall white columns under a
                     pediment, arched green-shuttered windows, a balustraded parapet with urns, wide steps
    bhuter_bari    - the haunted house: the same kind of mansion long abandoned - plaster fallen off the bricks, black
                     damp streaks, empty or hanging shutters, a broken parapet, a broken column, a fig tree growing
                     out of the roof with its roots down the wall, weeds, and a faint light in one window at night

All of them: a lit front, a side wall in shade going back (a building has depth, it is not a flat card), a soft
contact shadow, painted texture, and their colours darkened for evening / night (p.dim). Called from
scenery.draw_prop with (painter, layer, x, ground y, scale, seed).
"""
import math
import random

from draw import INK, catmull, light, mix, rgba, shade


# ----------------------------------------------------------------------------------------------- small helpers
def _rng(seed):
    return random.Random(seed * 7919 + 13)


def _dark(p):
    return p.time != "day"


def _shadow(p, lay, x, base, w, s):
    lay.ellipse(x + 40 * s, base + 10 * s, w * 0.62, 34 * s, rgba((16, 20, 12), 70 if p.time == "day" else 40), None, 0)


def _rect(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def _side(lay, x1, base, top, dx, dy, col, ink=1.4):
    """the side wall going back to the right (in shade)"""
    pts = [(x1, base), (x1 + dx, base - dy), (x1 + dx, top - dy), (x1, top)]
    lay.poly(pts, shade(col, 0.72), shade(col, 0.42), ink)
    return pts


def _plaster(lay, poly, col, rnd, x0, x1, top, base, s, n=24, streaks=16):
    """lime plaster with age: soft patches, rain streaks from the top, a damp band along the foot"""
    def tex(l):
        for _ in range(n):
            l.ellipse(rnd.uniform(x0, x1), rnd.uniform(top, base), rnd.uniform(40, 130) * s, rnd.uniform(18, 60) * s,
                      rgba(shade(col, rnd.uniform(0.88, 1.04)), 110), None, 0)
        for _ in range(streaks):
            px = rnd.uniform(x0, x1)
            l.line([(px, top), (px + rnd.uniform(-4, 4) * s, top + (base - top) * rnd.uniform(0.15, 0.45))],
                   rgba(shade(col, 0.74), 90), max(1.0, rnd.uniform(2, 5) * s))
        l.poly(_rect(x0 - 10, base - 60 * s, x1 + 10, base + 10), rgba(shade(col, 0.72), 100), None, 0)
    lay.clipped(poly, tex)


def _bricks(lay, cx, cy, rx, ry, s, rnd, col=(150, 68, 50)):
    """an oval patch where the plaster has fallen off: rows of red bricks with mortar between"""
    bh, bl = 16 * s, 42 * s
    lay.ellipse(cx, cy, rx * 1.06, ry * 1.08, shade(col, 0.55), None, 0)
    rows = int(2 * ry / bh)
    for r in range(rows):
        y = cy - ry + r * bh
        off = (bl / 2) if r % 2 else 0
        x = cx - rx - off
        while x < cx + rx:
            mx, my = x + bl / 2, y + bh / 2
            if ((mx - cx) / rx) ** 2 + ((my - cy) / ry) ** 2 < 0.92:
                lay.poly(_rect(x + 1.5 * s, y + 1.5 * s, x + bl - 1.5 * s, y + bh - 1.5 * s), shade(col, rnd.uniform(0.82, 1.08)), None, 0)
            x += bl


def _louver_window(lay, cx, y_top, y_bot, hw, frame, shutter, s, arch=False, open_=False, glow=None, ink=1.2):
    """a tall window: a frame, two louvered shutters (or open: the dark room / a lit room), an arched fanlight"""
    top = y_top + (hw if arch else 0)
    lay.poly(_rect(cx - hw - 10 * s, top, cx + hw + 10 * s, y_bot + 8 * s), frame, shade(frame, 0.5), ink)
    if arch:
        lay.poly([(cx - hw - 10 * s, top)] + [(cx + math.cos(a) * (hw + 10 * s), top - math.sin(a) * (hw + 10 * s))
                                               for a in [math.pi - k * math.pi / 16 for k in range(17)]], frame, shade(frame, 0.5), ink)
        fan = [(cx - hw, top)] + [(cx + math.cos(a) * hw, top - math.sin(a) * hw) for a in [math.pi - k * math.pi / 16 for k in range(17)]]
        lay.poly(fan, glow or shade(shutter, 0.7), None, 0)
        for k in range(1, 5):
            a = math.pi * k / 5
            lay.line([(cx, top), (cx + math.cos(a) * hw, top - math.sin(a) * hw)], rgba(shade(frame, 0.7)), max(1.0, 2 * s))
    inner = _rect(cx - hw, top, cx + hw, y_bot)
    if open_ or glow:
        lay.poly(inner, glow or (30, 26, 24), None, 0)
        return
    for sx in (-1, 1):
        sh = _rect(cx + (sx * hw if sx < 0 else 0), top, cx + (0 if sx < 0 else hw), y_bot)
        lay.poly(sh, shutter, shade(shutter, 0.5), max(0.8, ink * 0.8))
        n = max(4, int((y_bot - top) / (14 * s)))
        for k in range(1, n):
            yy = top + (y_bot - top) * k / n
            lay.line([(cx + sx * hw * 0.92, yy), (cx + sx * hw * 0.08, yy)], rgba(shade(shutter, 0.62)), max(1.0, 1.4 * s))


def _column(lay, cx, base, top, r, col, s):
    """a round white column: base, shaft lit on the left and shaded on the right, a capital"""
    lay.poly(_rect(cx - r * 1.45, base - 26 * s, cx + r * 1.45, base), shade(col, 0.9), shade(col, 0.5), 1.2)
    lay.poly(_rect(cx - r * 1.25, base - 40 * s, cx + r * 1.25, base - 26 * s), col, shade(col, 0.5), 1.0)
    shaft = [(cx - r, base - 40 * s), (cx + r, base - 40 * s), (cx + r * 0.9, top + 34 * s), (cx - r * 0.9, top + 34 * s)]
    lay.poly(shaft, col, shade(col, 0.5), 1.2)
    lay.poly([(cx + r * 0.25, base - 40 * s), (cx + r, base - 40 * s), (cx + r * 0.9, top + 34 * s), (cx + r * 0.22, top + 34 * s)],
             shade(col, 0.8), None, 0)
    lay.line([(cx - r * 0.55, base - 46 * s), (cx - r * 0.5, top + 40 * s)], rgba(light(col, 0.5), 160), max(1.0, 3 * s))
    for k in (-0.3, 0.05):                      # flutes
        lay.line([(cx + k * r, base - 46 * s), (cx + k * r * 0.92, top + 40 * s)], rgba(shade(col, 0.82), 140), max(1.0, 1.2 * s))
    lay.poly(_rect(cx - r * 1.3, top + 18 * s, cx + r * 1.3, top + 34 * s), col, shade(col, 0.5), 1.0)
    lay.poly(_rect(cx - r * 1.55, top, cx + r * 1.55, top + 18 * s), light(col, 0.1), shade(col, 0.5), 1.0)


def _balustrade(lay, x0, x1, y, h, col, s, gaps=()):
    """a parapet of little turned balusters between a top rail and a base; gaps = (xa, xb) stretches left out"""
    def inside_gap(x):
        return any(a <= x <= b for a, b in gaps)
    lay.poly(_rect(x0, y - 12 * s, x1, y), shade(col, 0.85), shade(col, 0.5), 1.0)
    x = x0 + 14 * s
    while x < x1 - 10 * s:
        if not inside_gap(x):
            lay.poly(catmull([(x - 6 * s, y - 12 * s), (x - 9 * s, y - h * 0.45), (x - 4 * s, y - h * 0.75), (x + 4 * s, y - h * 0.75),
                              (x + 9 * s, y - h * 0.45), (x + 6 * s, y - 12 * s)], True, 3), col, shade(col, 0.55), 0.8)
        x += 24 * s
    xs = [x0]
    for a, b in sorted(gaps):
        xs += [a, b]
    xs.append(x1)
    for i in range(0, len(xs), 2):
        if xs[i + 1] - xs[i] > 4:
            lay.poly(_rect(xs[i], y - h - 12 * s, xs[i + 1], y - h * 0.75), light(col, 0.08), shade(col, 0.5), 1.0)


def _onion_dome(lay, cx, base, w, h, col, s, finial=(214, 170, 60)):
    """a bulbous dome on a short drum, lit on the left, with a lotus band at its foot and a finial"""
    lay.poly(_rect(cx - w * 0.42, base - 28 * s, cx + w * 0.42, base), shade(col, 0.86), shade(col, 0.45), 1.2)
    pts = catmull([(cx - w * 0.4, base - 26 * s), (cx - w * 0.56, base - h * 0.38), (cx - w * 0.36, base - h * 0.76), (cx, base - h),
                   (cx + w * 0.36, base - h * 0.76), (cx + w * 0.56, base - h * 0.38), (cx + w * 0.4, base - 26 * s)], True, 8)
    lay.poly(pts, col, shade(col, 0.45), 1.4)
    lay.clipped(pts, lambda l: (l.poly(_rect(cx + w * 0.08, base - h - 10, cx + w, base), rgba(shade(col, 0.72), 150), None, 0),
                                l.ellipse(cx - w * 0.2, base - h * 0.5, w * 0.1, h * 0.26, rgba(light(col, 0.35), 120), None, 0)))
    for k in range(-3, 4):                      # petals round the foot of the dome
        px = cx + k * w * 0.12
        lay.poly(catmull([(px - w * 0.06, base - 26 * s), (px, base - 26 * s - h * 0.12), (px + w * 0.06, base - 26 * s)], True, 3),
                 light(col, 0.1), shade(col, 0.5), 0.7)
    fx = cx
    lay.line([(fx, base - h), (fx, base - h - 60 * s)], rgba(shade(finial, 0.7)), max(1.0, 5 * s))
    for k, r in ((14, 9), (30, 7), (44, 5)):
        lay.circle(fx, base - h - k * s, r * s, finial, shade(finial, 0.5), 0.8)


def _chhatri(lay, cx, base, w, col, dome, s):
    """a small open pavilion on the roof: a platform, slim pillars, a little dome"""
    h = w * 0.9
    lay.poly(_rect(cx - w * 0.55, base - 14 * s, cx + w * 0.55, base), shade(col, 0.85), shade(col, 0.45), 1.0)
    lay.poly(_rect(cx - w * 0.45, base - h, cx + w * 0.45, base - 14 * s), (40, 26, 22), None, 0)          # the open inside
    for k in (-0.4, 0.0, 0.4):
        lay.poly(_rect(cx + k * w - 6 * s, base - h, cx + k * w + 6 * s, base - 14 * s), col, shade(col, 0.5), 0.8)
    lay.poly(_rect(cx - w * 0.58, base - h - 14 * s, cx + w * 0.58, base - h), light(col, 0.08), shade(col, 0.45), 1.0)
    _onion_dome(lay, cx, base - h - 14 * s, w * 0.95, w * 0.85, dome, s * 0.7)


def _cusped_arch(cx, top, bottom, hw):
    """a Mughal-style arch: straight sides, a head of small lobes rising to a point at the top"""
    spring = top + hw * 0.95                      # where the curve of the head begins
    left = [(cx - hw, bottom), (cx - hw, spring)]
    for k in range(1, 7):
        t = k / 7.0
        a = math.pi - t * math.pi / 2              # from the side round to the top
        bump = 0.9 if k % 2 else 1.0               # the lobes: in, out, in …
        left.append((cx + math.cos(a) * hw * bump, spring - math.sin(a) * hw * 0.95 * bump - t * t * hw * 0.25))
    right = [(2 * cx - px, py) for px, py in reversed(left)]
    return left + [(cx, top)] + right


# ----------------------------------------------------------------------------------------------- village house
def village_house(p, lay, x, base, s, seed, ruined=False):
    """🛖 a Bengali mud house with a curved thatched roof and a verandah"""
    rnd = _rng(seed)
    dk = _dark(p)
    # (2026-11-29, the user: "in some scenes the colours are very reddish" - at its real size the house fills the
    # picture behind the people, and its orange-brown mud wall, plinth and terracotta pots made whole scenes orange-red.
    # A real mud wall is a pale, greyish clay; the pots a dull brown-red.)
    wall = p.dim((198, 170, 136))
    plinth = p.dim((166, 138, 110))
    thatch = p.dim((198, 164, 98) if not ruined else (150, 128, 88))
    bamboo = p.dim((176, 150, 96))
    w, h = 560 * s, 320 * s
    dx, dy = 170 * s, 70 * s                       # the side wall goes back this far
    x0, x1 = x - w / 2, x + w / 2
    top = base - 60 * s - h
    _shadow(p, lay, x + dx * 0.4, base, w + dx, s)
    # the raised mud plinth with its verandah in front
    lay.poly([(x0 - 70 * s, base), (x1 + 50 * s, base), (x1 + 50 * s + dx * 0.9, base - dy * 0.9 - 10 * s), (x1 + dx, base - 60 * s - dy),
              (x0 - 40 * s, base - 60 * s)], shade(plinth, 0.9), shade(plinth, 0.45), 1.4)
    lay.poly(_rect(x0 - 70 * s, base - 60 * s, x1 + 50 * s, base), plinth, shade(plinth, 0.45), 1.4)
    lay.line([(x0 - 66 * s, base - 56 * s), (x1 + 46 * s, base - 56 * s)], rgba(light(plinth, 0.25), 150), max(1.0, 3 * s))
    # walls
    side = _side(lay, x1, base - 60 * s, top, dx, dy, wall)
    front = _rect(x0, top, x1, base - 60 * s)
    lay.poly(front, wall, shade(wall, 0.45), 1.4)
    _plaster(lay, front, wall, rnd, x0, x1, top, base - 60 * s, s, 28, 14)
    # the white-and-red painted border along the foot of the wall (a village custom)
    lay.poly(_rect(x0, base - 60 * s - 34 * s, x1, base - 60 * s), p.dim((214, 190, 160)), None, 0)
    lay.line([(x0, base - 60 * s - 34 * s), (x1, base - 60 * s - 34 * s)], rgba(p.dim((156, 78, 58))), max(1.0, 2.5 * s))
    if ruined:
        # a chunk of the wall fallen away at the corner
        gap = [(x1 + 2 * s, top - 4 * s), (x1 - 90 * s, top - 4 * s), (x1 - 70 * s, top + 40 * s), (x1 - 110 * s, top + 90 * s),
               (x1 - 60 * s, top + 150 * s), (x1 - 40 * s, top + 210 * s), (x1 + 2 * s, top + 230 * s)]
        lay.poly(gap, p.dim((40, 30, 24)), shade(wall, 0.4), 1.2)
        lay.line(gap[1:-1], rgba(light(wall, 0.15)), max(1.0, 3 * s))
        for k in range(10):
            lay.ellipse(x1 + rnd.uniform(-60, 80) * s, base - rnd.uniform(0, 30) * s, rnd.uniform(14, 30) * s, rnd.uniform(8, 16) * s,
                        shade(wall, rnd.uniform(0.6, 0.9)), shade(wall, 0.4), 0.8)
    # door: a plank door ajar, the dark room inside
    dx0, dx1 = x - 70 * s, x + 70 * s
    dtop = base - 60 * s - 230 * s
    lay.poly(_rect(dx0 - 12 * s, dtop - 12 * s, dx1 + 12 * s, base - 60 * s), p.dim((110, 76, 48)), INK, 1.4)
    lay.poly(_rect(dx0, dtop, dx1, base - 60 * s), (26, 20, 18), None, 0)
    if not ruined:
        leaf = [(dx0, dtop), (dx0 + 70 * s, dtop + 14 * s), (dx0 + 70 * s, base - 60 * s - 6 * s), (dx0, base - 60 * s)]
        lay.poly(leaf, p.dim((128, 88, 54)), INK, 1.2)
        for k in range(1, 3):
            lay.line([(dx0 + k * 23 * s, dtop + 5 * s * k), (dx0 + k * 23 * s, base - 64 * s)], rgba(p.dim((90, 60, 38))), max(1.0, 1.6 * s))
    if dk and not ruined:
        lay.poly(_rect(dx0 + 72 * s, dtop + 6 * s, dx1, base - 60 * s), (226, 150, 70), None, 0)
        p.lights.append((x + 30 * s, base - 160 * s, (255, 170, 70), 170 * s))
    # small barred window
    wx = x + 170 * s if seed % 2 else x - 170 * s
    win = _rect(wx - 46 * s, top + 70 * s, wx + 46 * s, top + 150 * s)
    lit = dk and not ruined and seed % 3 != 1
    lay.poly(_rect(wx - 56 * s, top + 60 * s, wx + 56 * s, top + 160 * s), p.dim((110, 76, 48)), INK, 1.2)
    lay.poly(win, (236, 176, 86) if lit else (30, 24, 20), None, 0)
    for k in (-2, -1, 0, 1, 2):
        lay.line([(wx + k * 18 * s, top + 70 * s), (wx + k * 18 * s, top + 150 * s)], rgba(bamboo), max(1.0, 4 * s))
    if lit:
        p.lights.append((wx, top + 110 * s, (255, 170, 70), 100 * s))
    # 🏠 (2026-11-29, the user: "between the house the background is visible") the roof's front edge curves UP in
    # the middle, 50 units above the top of the wall - and nothing was drawn between them: the sky and the trees
    # behind the house showed through a slit under the thatch. The wall now goes on up into the roof, in the roof's
    # own shadow.
    lay.poly(_rect(x0, top - 64 * s, x1, top + 2 * s), shade(wall, 0.62), None, 0)
    lay.line([(x0, top - 64 * s), (x0, top)], rgba(shade(wall, 0.45)), max(1.0, 1.4 * s))
    # the verandah posts (bamboo) in front of the wall
    for px in (x0 - 40 * s, x - 260 * s * 0.0 + (x0 + x1) / 2 - x, x1 + 30 * s):
        if ruined and px > x:
            continue
        lay.poly(_rect(px - 9 * s, top - 30 * s, px + 9 * s, base - 60 * s), bamboo, shade(bamboo, 0.45), 1.1)
        for k in range(1, 4):
            lay.line([(px - 9 * s, top - 30 * s + k * 90 * s), (px + 9 * s, top - 30 * s + k * 90 * s)], rgba(shade(bamboo, 0.6)), max(1.0, 2 * s))
    # the curved "chala" roof: the eave sags at the corners (the Bengal curve), thick thatch, the hip going back
    ex0, ex1 = x0 - 120 * s, x1 + 100 * s
    eave = top - 20 * s
    ridge = top - 300 * s
    front_roof = catmull([(ex0, eave + 40 * s), (x, eave - 30 * s), (ex1, eave + 40 * s)], False, 10)
    if ruined:
        front_roof = catmull([(ex0, eave + 40 * s), (x - 100 * s, eave - 10 * s), (x + 80 * s, eave + 10 * s), (ex1 - 120 * s, eave + 60 * s)], False, 10)
        ridge_pts = [(ex1 - 160 * s, ridge + 120 * s), (x + 40 * s, ridge + 60 * s), (x0 + 60 * s, ridge)]
    else:
        ridge_pts = [(x1 - 40 * s, ridge), (x0 + 60 * s, ridge)]
    roof = front_roof + ridge_pts
    hip = [(ex1, eave + 40 * s), (ex1 + dx * 0.85, eave + 40 * s - dy), (x1 - 40 * s + dx * 0.5, ridge - dy * 0.5), (x1 - 40 * s, ridge)]
    if not ruined:
        lay.poly(hip, shade(thatch, 0.62), shade(thatch, 0.35), 1.4)
        for k in range(1, 9):                  # straw on the hip too
            t = k / 9.0
            a = (ex1 + dx * 0.85 * t, eave + 40 * s - dy * t)
            b = (x1 - 40 * s + dx * 0.5 * t, ridge - dy * 0.5 * t)
            # (☁ 2026-11-29, the user: "cloud showing on the house roof" - these straw lines were drawn see-through, and a
            # see-through line on this layer cut a see-through slit into the roof: the sky and its drifting clouds showed
            # through the hip. Solid lines in the darker straw colour.)
            lay.line([a, b], rgba(shade(thatch, 0.55)), max(1.0, 2 * s))
    lay.poly(roof, thatch, shade(thatch, 0.4), 1.6)

    def straw(l):
        for k in range(170):
            t = k / 169.0
            ex, ey = front_roof[int(t * (len(front_roof) - 1))]
            rx = x0 + 60 * s + (x1 - 40 * s - x0 - 60 * s) * t
            tone = rnd.uniform(0.62, 1.14)
            colr = shade(thatch, tone) if tone <= 1.0 else light(thatch, (tone - 1.0) * 1.6)
            l.line([(ex, ey + 6 * s), (rx + rnd.uniform(-10, 10) * s, ridge)], rgba(colr, 190), max(1.0, rnd.uniform(1.3, 2.8) * s))
        for row in range(4):                   # the bands of tied thatch
            yy = ridge + (eave - ridge) * (row + 1) / 5
            l.line(catmull([(ex0, yy + 24 * s), (x, yy - 14 * s), (ex1, yy + 24 * s)], False, 8), rgba(shade(thatch, 0.66), 160), max(1.0, 3 * s))
        l.poly([(x + 60 * s, ridge - 20), (ex1 + 40, ridge - 20), (ex1 + 40, eave + 80 * s), (x + 120 * s, eave + 80 * s)],
               rgba(shade(thatch, 0.6), 70), None, 0)
        if ruined:
            for _ in range(3):                 # holes in the thatch: the bamboo frame shows through
                hx, hy = rnd.uniform(x0 + 40 * s, x1 - 140 * s), rnd.uniform(ridge + 80 * s, eave - 60 * s)
                r = rnd.uniform(40, 70) * s
                hole = catmull([(hx + math.cos(a) * r * rnd.uniform(0.6, 1.1), hy + math.sin(a) * r * 0.55 * rnd.uniform(0.6, 1.1))
                                for a in [k * math.pi / 4 for k in range(8)]], True, 4)
                l.poly(hole, p.dim((58, 40, 28)), None, 0)
                for k in range(-1, 2):
                    l.line([(hx - r * 1.1, hy + k * r * 0.3 - 6 * s), (hx + r * 1.1, hy + k * r * 0.3 + 6 * s)], rgba(shade(bamboo, 0.8)), max(1.0, 4 * s))
                for _ in range(10):            # loose straw hanging over the edge of the hole
                    a = rnd.uniform(0, 2 * math.pi)
                    ex_, ey_ = hx + math.cos(a) * r, hy + math.sin(a) * r * 0.55
                    l.line([(ex_, ey_), (ex_ + rnd.uniform(-8, 8) * s, ey_ + rnd.uniform(10, 24) * s)], rgba(shade(thatch, 0.75)), max(1.0, 2 * s))
    lay.clipped(roof, straw)
    # the thick edge of the thatch and its ragged fringe
    lay.line(front_roof, rgba(shade(thatch, 0.5)), max(1.0, 10 * s))
    for k in range(40):
        ex, ey = front_roof[int(k / 39 * (len(front_roof) - 1))]
        lay.line([(ex, ey), (ex + rnd.uniform(-6, 6) * s, ey + rnd.uniform(12, 28) * s)], rgba(shade(thatch, 0.6)), max(1.0, 2.2 * s))
    # the deep shadow under the eave on the wall
    lay.clipped(front + side, lambda l: l.poly(catmull([(ex0, eave + 40 * s), (x, eave - 30 * s), (ex1 + dx, eave + 40 * s)], False, 8)
                                               + [(ex1 + dx, eave + 110 * s), (ex0, eave + 110 * s)], rgba(shade(wall, 0.45), 170), None, 0))
    if not ruined:
        # a tulsi stand on the left in front, and clay pots by the wall
        tx, tb = x0 - 150 * s, base + 30 * s
        tc = p.dim((222, 206, 178))
        lay.poly(_rect(tx - 50 * s, tb - 150 * s, tx + 50 * s, tb), tc, shade(tc, 0.45), 1.2)
        lay.poly(_rect(tx - 60 * s, tb - 170 * s, tx + 60 * s, tb - 150 * s), light(tc, 0.1), shade(tc, 0.45), 1.0)
        lay.poly(_rect(tx - 50 * s, tb - 110 * s, tx + 50 * s, tb - 96 * s), p.dim((190, 70, 50)), None, 0)
        leaf = p.dim((70, 130, 60))
        for k in range(14):
            a = -math.pi / 2 + rnd.uniform(-1.1, 1.1)
            ln = rnd.uniform(40, 90) * s
            lay.line([(tx, tb - 170 * s), (tx + math.cos(a) * ln, tb - 170 * s + math.sin(a) * ln)], rgba(shade(leaf, 0.8)), max(1.0, 3 * s))
            lay.ellipse(tx + math.cos(a) * ln, tb - 170 * s + math.sin(a) * ln, 12 * s, 7 * s, leaf, shade(leaf, 0.5), 0.6, rot=a)
        clay = p.dim((166, 112, 82))
        for k, (px, r) in enumerate(((x1 - 60 * s, 34), (x1 - 120 * s, 26))):
            lay.ellipse(px, base - 60 * s - r * s, r * s, r * s * 0.9, clay, shade(clay, 0.45), 1.0)
            lay.ellipse(px, base - 60 * s - r * 1.8 * s, r * 0.5 * s, r * 0.16 * s, shade(clay, 0.6), shade(clay, 0.4), 0.8)


# ----------------------------------------------------------------------------------------------- town house
TOWN_COLOURS = [(236, 206, 128), (226, 164, 150), (178, 206, 170), (170, 196, 214), (234, 220, 190), (214, 150, 110)]


def town_house(p, lay, x, base, s, seed):
    """🏘 a two-storey small-town house of India: coloured plaster, cornices, an iron balcony, louvered shutters"""
    rnd = _rng(seed)
    dk = _dark(p)
    col = p.dim(TOWN_COLOURS[seed % len(TOWN_COLOURS)])
    trim = p.dim((240, 236, 226))
    green = p.dim(rnd.choice([(46, 110, 80), (60, 96, 120), (120, 70, 50)]))
    iron = p.dim((40, 42, 46))
    w, fh = 600 * s, 270 * s
    dx, dy = 150 * s, 60 * s
    x0, x1 = x - w / 2, x + w / 2
    top = base - 2 * fh - 30 * s
    _shadow(p, lay, x + dx * 0.4, base, w + dx, s)
    side = _side(lay, x1, base, top, dx, dy, col)
    front = _rect(x0, top, x1, base)
    lay.poly(front, col, shade(col, 0.45), 1.5)
    _plaster(lay, front, col, rnd, x0, x1, top, base, s, 30, 20)
    # plinth, the band between the floors, the cornice under the roof
    lay.poly(_rect(x0 - 10 * s, base - 40 * s, x1 + 10 * s, base), shade(col, 0.7), shade(col, 0.4), 1.2)
    for yy in (base - fh - 10 * s, top + 10 * s):
        lay.poly(_rect(x0 - 16 * s, yy - 14 * s, x1 + 16 * s, yy + 8 * s), trim, shade(trim, 0.5), 1.2)
        lay.poly(_rect(x0 - 10 * s, yy + 8 * s, x1 + 10 * s, yy + 16 * s), rgba(shade(col, 0.5), 150), None, 0)
        lay.poly([(x1 + 16 * s, yy - 14 * s), (x1 + 16 * s + dx, yy - 14 * s - dy), (x1 + 16 * s + dx, yy + 8 * s - dy), (x1 + 16 * s, yy + 8 * s)],
                 shade(trim, 0.7), shade(trim, 0.45), 1.0)
    # the parapet with a water tank and a drain pipe
    _balustrade(lay, x0 - 6 * s, x1 + 6 * s, top - 4 * s, 70 * s, trim, s)
    tk = p.dim((60, 62, 68))
    lay.poly(_rect(x1 - 170 * s, top - 160 * s, x1 - 50 * s, top - 74 * s), tk, INK, 1.2)
    lay.ellipse(x1 - 110 * s, top - 160 * s, 60 * s, 12 * s, shade(tk, 0.8), INK, 1.0)
    lay.line([(x0 + 24 * s, top + 20 * s), (x0 + 24 * s, base - 30 * s)], rgba(shade(col, 0.5)), max(1.0, 7 * s))
    # ground floor: a door with two steps, a window with a grille
    lay.poly(_rect(x - 220 * s - 60 * s, base - 40 * s, x - 220 * s + 60 * s, base - 260 * s), shade(green, 0.85), INK, 1.4)
    for k, yy in enumerate((base - 240 * s, base - 140 * s)):
        lay.poly(_rect(x - 270 * s, yy, x - 225 * s, yy + 90 * s), light(green, 0.1), shade(green, 0.5), 0.9)
        lay.poly(_rect(x - 215 * s, yy, x - 170 * s, yy + 90 * s), light(green, 0.1), shade(green, 0.5), 0.9)
    lay.poly(_rect(x - 300 * s, base - 40 * s, x - 140 * s, base - 20 * s), shade(col, 0.8), shade(col, 0.4), 1.0)
    lay.poly(_rect(x - 320 * s, base - 20 * s, x - 120 * s, base), shade(col, 0.75), shade(col, 0.4), 1.0)
    gx = x + 140 * s
    glow = (238, 180, 90) if dk and seed % 2 == 0 else None
    _louver_window(lay, gx, base - 230 * s, base - 80 * s, 70 * s, trim, green, s, open_=False, glow=glow)
    for k in range(-3, 4):
        lay.line([(gx + k * 20 * s, base - 230 * s), (gx + k * 20 * s, base - 80 * s)], rgba(iron), max(1.0, 2.4 * s))
    if glow:
        p.lights.append((gx, base - 150 * s, (255, 180, 80), 120 * s))
    # first floor: two tall arched windows behind a balcony
    uy = base - fh - 30 * s
    for k, wx in enumerate((x - 150 * s, x + 150 * s)):
        g2 = (240, 184, 96) if dk and (seed + k) % 3 != 0 else None
        _louver_window(lay, wx, uy - 210 * s, uy - 10 * s, 62 * s, trim, green, s, arch=True, glow=g2)
        if g2:
            p.lights.append((wx, uy - 110 * s, (255, 180, 80), 120 * s))
    # the balcony: a slab on brackets and an iron railing
    bx0, bx1 = x - 260 * s, x + 260 * s
    lay.poly(_rect(bx0, uy - 6 * s, bx1, uy + 16 * s), trim, shade(trim, 0.45), 1.2)
    for bx in (bx0 + 30 * s, x, bx1 - 30 * s):
        lay.poly([(bx - 14 * s, uy + 16 * s), (bx + 14 * s, uy + 16 * s), (bx, uy + 60 * s)], shade(trim, 0.85), shade(trim, 0.45), 0.9)
    lay.line([(bx0, uy - 100 * s), (bx1, uy - 100 * s)], rgba(iron), max(1.0, 5 * s))
    lay.line([(bx0, uy - 20 * s), (bx1, uy - 20 * s)], rgba(iron), max(1.0, 3 * s))
    xx = bx0
    while xx <= bx1:
        lay.line([(xx, uy - 100 * s), (xx, uy - 6 * s)], rgba(iron), max(1.0, 2.2 * s))
        lay.ellipse(xx + 11 * s, uy - 60 * s, 7 * s, 16 * s, None, rgba(iron), max(0.6, 1.2 * s))
        xx += 22 * s
    # a potted plant on the balcony
    leaf = p.dim((60, 130, 70))
    lay.poly(_rect(bx1 - 70 * s, uy - 50 * s, bx1 - 30 * s, uy - 6 * s), p.dim((176, 96, 60)), INK, 1.0)
    for k in range(9):
        a = -math.pi / 2 + rnd.uniform(-1.0, 1.0)
        lay.ellipse(bx1 - 50 * s + math.cos(a) * 30 * s, uy - 60 * s + math.sin(a) * 30 * s, 14 * s, 8 * s, leaf, shade(leaf, 0.5), 0.6, rot=a)
    # a window on the side wall
    sx = x1 + dx * 0.5
    lay.poly([(sx - 30 * s, uy - 200 * s - dy * 0.0), (sx + 30 * s, uy - 212 * s), (sx + 30 * s, uy - 70 * s), (sx - 30 * s, uy - 58 * s)],
             shade(green, 0.7), INK, 1.0)


# ----------------------------------------------------------------------------------------------- rajbari (palace)
def rajbari(p, lay, x, base, s, seed):
    """👑 the king's palace: red sandstone, rows of cusped arches, roof pavilions, domes, a tall gate tower"""
    rnd = _rng(seed)
    dk = _dark(p)
    stone = p.dim((200, 108, 72))
    trim = p.dim((236, 176, 126))
    dome = p.dim((226, 150, 120))
    gold = p.dim((222, 176, 70))
    void = (52, 30, 26) if not dk else (30, 18, 16)
    W, H = 1900 * s, 560 * s
    x0, x1 = x - W / 2, x + W / 2
    top = base - 70 * s - H
    _shadow(p, lay, x, base, W, s)
    # the terrace and the steps up to the gate
    lay.poly(_rect(x0 - 40 * s, base - 70 * s, x1 + 40 * s, base), shade(stone, 0.82), shade(stone, 0.45), 1.4)
    for k in range(4):
        sw = (300 - k * 30) * s
        lay.poly(_rect(x - sw, base - (k + 1) * 18 * s, x + sw, base - k * 18 * s), light(trim, 0.05 * k), shade(trim, 0.45), 1.0)
    # the long two-storey wings
    body = _rect(x0, top, x1, base - 70 * s)
    lay.poly(body, stone, shade(stone, 0.45), 1.6)
    _plaster(lay, body, stone, rnd, x0, x1, top, base - 70 * s, s, 40, 10)
    mid = top + H * 0.5
    for yy in (mid, top + 18 * s):
        lay.poly(_rect(x0 - 10 * s, yy - 16 * s, x1 + 10 * s, yy + 6 * s), trim, shade(trim, 0.45), 1.1)
    # rows of cusped arches: an arcade below, smaller windows above (lit at night)
    for row, (ya, yb, hw) in enumerate(((mid + 34 * s, base - 70 * s, 46 * s), (top + 60 * s, mid - 26 * s, 34 * s))):
        n = 13 if row == 0 else 15
        for k in range(n):
            cx = x0 + W * (k + 0.5) / n
            if abs(cx - x) < 200 * s:
                continue
            arch = _cusped_arch(cx, ya, yb, hw)
            lay.poly([(px + (6 * s if px > cx else -6 * s), py - 6 * s) for px, py in arch], trim, None, 0)
            lit = dk and rnd.random() < (0.35 if row else 0.5)
            lay.poly(arch, (240, 176, 90) if lit else void, shade(stone, 0.4), 1.0)
            if lit and rnd.random() < 0.4:
                p.lights.append((cx, (ya + yb) / 2, (255, 180, 80), 110 * s))
            if row == 0:
                lay.poly(_rect(cx - hw - 4 * s, yb - 8 * s, cx + hw + 4 * s, yb), shade(stone, 0.8), None, 0)
    # the roof line: a band of merlons, small pavilions on it
    k = 0
    xx = x0
    while xx < x1:
        lay.poly(catmull([(xx, top), (xx + 6 * s, top - 26 * s), (xx + 20 * s, top - 34 * s), (xx + 34 * s, top - 26 * s), (xx + 40 * s, top)], True, 3),
                 trim, shade(trim, 0.45), 0.8)
        xx += 44 * s
    for cx in [x0 + W * f for f in (0.08, 0.17, 0.3, 0.7, 0.83, 0.92)]:
        _chhatri(lay, cx, top, 90 * s, stone, dome, s)
    # the two domed side pavilions
    for sx in (-1, 1):
        cx = x + sx * W * 0.25
        pw_, ph = 240 * s, 200 * s
        lay.poly(_rect(cx - pw_ / 2, top - ph, cx + pw_ / 2, top), stone, shade(stone, 0.45), 1.4)
        for j in (-1, 0, 1):
            a = _cusped_arch(cx + j * 70 * s, top - ph + 50 * s, top - 20 * s, 24 * s)
            lay.poly(a, void if not dk else (230, 160, 80), shade(stone, 0.4), 0.9)
        lay.poly(_rect(cx - pw_ / 2 - 12 * s, top - ph - 18 * s, cx + pw_ / 2 + 12 * s, top - ph), trim, shade(trim, 0.45), 1.0)
        _onion_dome(lay, cx, top - ph - 18 * s, pw_ * 0.9, 260 * s, dome, s)
    # the corner towers
    for cx in (x0 + 40 * s, x1 - 40 * s):
        lay.poly(_rect(cx - 70 * s, top - 160 * s, cx + 70 * s, base - 70 * s), shade(stone, 0.94), shade(stone, 0.45), 1.4)
        for yy in (top - 120 * s, mid, base - 200 * s):
            lay.poly(_cusped_arch(cx, yy, yy + 80 * s, 22 * s), void, shade(stone, 0.4), 0.8)
        _chhatri(lay, cx, top - 160 * s, 130 * s, stone, dome, s)
    # the central gate tower: tall, with balconies, a great arch, the big dome and a flag
    tw, th = 400 * s, H + 420 * s
    ty = base - 70 * s - th
    tower = _rect(x - tw / 2, ty, x + tw / 2, base - 70 * s)
    lay.poly(tower, light(stone, 0.04), shade(stone, 0.45), 1.6)
    _plaster(lay, tower, stone, rnd, x - tw / 2, x + tw / 2, ty, base - 70 * s, s, 10, 6)
    lay.poly(_rect(x + tw * 0.28, ty, x + tw / 2, base - 70 * s), rgba(shade(stone, 0.7), 120), None, 0)
    gate = _cusped_arch(x, base - 70 * s - 340 * s, base - 70 * s, 110 * s)
    lay.poly([(px + (14 * s if px > x else -14 * s), py - 14 * s) for px, py in gate], trim, shade(trim, 0.45), 1.2)
    lay.poly(gate, p.dim((120, 70, 40)), INK, 1.4)
    for j in range(-2, 3):                    # the studded wooden gate
        lay.line([(x + j * 40 * s, base - 70 * s - 280 * s), (x + j * 40 * s, base - 72 * s)], rgba(p.dim((80, 46, 28))), max(1.0, 2 * s))
    for j in range(-2, 3):
        for i in range(4):
            lay.circle(x + j * 40 * s + 20 * s, base - 70 * s - (60 + i * 60) * s, 4 * s, gold, None, 0)
    for lvl, yy in enumerate((ty + 300 * s, ty + 560 * s)):
        lay.poly(_rect(x - tw / 2 - 20 * s, yy, x + tw / 2 + 20 * s, yy + 20 * s), trim, shade(trim, 0.45), 1.1)
        for j in (-1, 0, 1):
            a = _cusped_arch(x + j * 110 * s, yy - 190 * s, yy - 10 * s, 38 * s)
            lit = dk and (j + lvl) % 2 == 0
            lay.poly(a, (240, 176, 90) if lit else void, shade(stone, 0.4), 1.0)
            if lit:
                p.lights.append((x + j * 110 * s, yy - 100 * s, (255, 180, 80), 120 * s))
        # a hanging balcony (jharokha) under each row
        lay.poly([(x - 150 * s, yy + 20 * s), (x + 150 * s, yy + 20 * s), (x + 110 * s, yy + 60 * s), (x - 110 * s, yy + 60 * s)],
                 shade(trim, 0.9), shade(trim, 0.45), 1.0)
    lay.poly(_rect(x - tw / 2 - 24 * s, ty - 24 * s, x + tw / 2 + 24 * s, ty), trim, shade(trim, 0.45), 1.2)
    for cx in (x - tw / 2 + 10 * s, x + tw / 2 - 10 * s):
        _chhatri(lay, cx, ty - 24 * s, 100 * s, stone, dome, s)
    _onion_dome(lay, x, ty - 24 * s, 330 * s, 400 * s, dome, s)
    fy = ty - 24 * s - 400 * s - 60 * s
    lay.line([(x, fy), (x, fy - 160 * s)], rgba(shade(gold, 0.6)), max(1.0, 4 * s))
    flag = p.dim((236, 120, 30))
    lay.poly(catmull([(x, fy - 160 * s), (x + 70 * s, fy - 150 * s), (x + 130 * s, fy - 130 * s), (x + 60 * s, fy - 118 * s), (x, fy - 110 * s)], True, 4),
             flag, shade(flag, 0.5), 1.0)
    if dk:
        # lamps along the terrace
        for k in range(-4, 5):
            if k == 0:
                continue
            lx = x + k * 200 * s
            lay.ellipse(lx, base - 80 * s, 10 * s, 14 * s, (255, 210, 120), None, 0)
            p.lights.append((lx, base - 84 * s, (255, 190, 90), 140 * s))


# ----------------------------------------------------------------------------------------------- zamindar / haunted
def _mansion(p, lay, x, base, s, seed, decay=False):
    """the colonial mansion of a zamindar - and, with decay=True, the same house abandoned for fifty years"""
    rnd = _rng(seed)
    dk = _dark(p)
    if decay:
        wall = p.dim(mix((136, 84, 66), (92, 100, 86), 0.5))
        trim = p.dim((176, 172, 154))
        green = p.dim((56, 72, 60))
    else:
        wall = p.dim(rnd.choice([(178, 74, 56), (214, 168, 96), (190, 96, 70)]))
        trim = p.dim((240, 232, 212))
        green = p.dim((48, 112, 78))
    W, fh = 1500 * s, 300 * s
    dx, dy = 200 * s, 80 * s
    x0, x1 = x - W / 2, x + W / 2
    st = 80 * s                                       # the raised base with its steps
    top = base - st - 2 * fh - 20 * s
    _shadow(p, lay, x + dx * 0.4, base, W + dx, s)
    # base, side wall, front
    lay.poly(_rect(x0 - 20 * s, base - st, x1 + 20 * s, base), shade(trim, 0.8), shade(trim, 0.45), 1.4)
    _side(lay, x1, base - st, top, dx, dy, wall)
    front = _rect(x0, top, x1, base - st)
    lay.poly(front, wall, shade(wall, 0.45), 1.6)
    _plaster(lay, front, wall, rnd, x0, x1, top, base - st, s, 50 if decay else 34, 40 if decay else 16)
    if decay:
        # the plaster fallen off the bricks in patches, and black damp running down from every ledge
        for _ in range(14):
            _bricks(lay, rnd.uniform(x0 + 80 * s, x1 - 80 * s), rnd.uniform(top + 60 * s, base - st - 60 * s),
                    rnd.uniform(50, 120) * s, rnd.uniform(30, 70) * s, s, rnd, p.dim((150, 72, 54)))

        def damp(l):
            for _ in range(46):
                px = rnd.uniform(x0, x1)
                y0 = rnd.choice([top, top + fh + 20 * s, base - st - fh])
                l.brush([(px, y0), (px + rnd.uniform(-6, 6) * s, y0 + rnd.uniform(80, 260) * s)], rnd.uniform(10, 30) * s, 2 * s,
                        color=rgba((24, 28, 22), rnd.randint(60, 130)))
            for _ in range(10):               # cracks
                cx, cy = rnd.uniform(x0, x1), rnd.uniform(top, base - st)
                pts = [(cx, cy)]
                for _ in range(5):
                    cx, cy = cx + rnd.uniform(-20, 20) * s, cy + rnd.uniform(14, 34) * s
                    pts.append((cx, cy))
                l.line(pts, rgba((30, 24, 20)), max(1.0, 2.2 * s))
        lay.clipped(front, damp)
    # cornices: between the floors and under the parapet
    mid = top + fh + 20 * s
    for yy in (mid, top + 20 * s):
        lay.poly(_rect(x0 - 18 * s, yy - 18 * s, x1 + 18 * s, yy + 8 * s), trim, shade(trim, 0.45), 1.2)
        lay.poly(_rect(x0 - 10 * s, yy + 8 * s, x1 + 10 * s, yy + 18 * s), rgba(shade(wall, 0.45), 150), None, 0)
    # the windows of both floors in the wings (arched upstairs, square below)
    pw_ = 560 * s                                     # the portico's width
    n = 4
    for side_ in (-1, 1):
        for k in range(n):
            cx = x + side_ * (pw_ / 2 + 70 * s + (W / 2 - pw_ / 2 - 120 * s) * (k + 0.5) / n)
            for floor, (ya, yb, arch) in enumerate(((mid + 50 * s, base - st - 40 * s, False), (top + 70 * s, mid - 40 * s, True))):
                glow = None
                hang = False
                open_ = False
                if decay:
                    r = rnd.random()
                    open_ = r < 0.55                       # the shutters are gone: a black hole
                    hang = 0.55 <= r < 0.75                # one shutter hangs crooked
                    if dk and floor == 1 and side_ == 1 and k == 1:
                        glow = (150, 190, 140)             # 👻 a faint light where nobody lives
                elif dk and rnd.random() < 0.55:
                    glow = (240, 182, 94)
                _louver_window(lay, cx, ya, yb, 46 * s, trim, green, s, arch=arch, open_=open_ or hang, glow=glow)
                if hang:
                    lay.poly([(cx - 46 * s, ya + (46 * s if arch else 0)), (cx - 4 * s, ya + 20 * s + (46 * s if arch else 0)),
                              (cx - 30 * s, yb + 30 * s), (cx - 70 * s, yb + 6 * s)], green, shade(green, 0.4), 1.0)
                if glow:
                    p.lights.append((cx, (ya + yb) / 2, glow if decay else (255, 180, 80), (90 if decay else 120) * s))
                # a little pediment over each lower window
                if not arch:
                    lay.poly([(cx - 64 * s, ya - 4 * s), (cx + 64 * s, ya - 4 * s), (cx, ya - 34 * s)], trim, shade(trim, 0.45), 1.0)
    # the portico: steps, a deep verandah, tall columns, an entablature and a pediment
    px0, px1 = x - pw_ / 2, x + pw_ / 2
    lay.poly(_rect(px0, top + 20 * s, px1, base - st), shade(wall, 0.5), shade(wall, 0.35), 1.2)        # the shade inside
    for floor_y in (mid,):
        lay.poly(_rect(px0, floor_y - 10 * s, px1, floor_y + 10 * s), shade(trim, 0.7), None, 0)
    door = _rect(x - 70 * s, base - st - 260 * s, x + 70 * s, base - st)
    lay.poly(door, p.dim((90, 56, 34)) if not decay else (22, 18, 16), INK, 1.4)
    lay.poly([(x - 70 * s, base - st - 260 * s)] + [(x + math.cos(a) * 70 * s, base - st - 260 * s - math.sin(a) * 70 * s)
                                                     for a in [math.pi - k * math.pi / 12 for k in range(13)]],
             shade(trim, 0.85), INK, 1.2)
    if not decay:
        lay.line([(x, base - st - 256 * s), (x, base - st - 4 * s)], rgba(p.dim((60, 36, 22))), max(1.0, 3 * s))
        if dk:
            lay.poly(_rect(x - 66 * s, base - st - 250 * s, x - 4 * s, base - st - 4 * s), (240, 182, 94), None, 0)
            p.lights.append((x, base - st - 130 * s, (255, 180, 80), 200 * s))
    for k in range(5):
        sw = pw_ / 2 + 40 * s - k * 6 * s
        yy = base - k * st / 5
        steps = _rect(x - sw, yy - st / 5, x + sw, yy)
        lay.poly(steps, light(trim, 0.02 * k) if not decay else shade(trim, 0.85 + 0.02 * k), shade(trim, 0.45), 1.0)
    cols = 6
    broken = rnd.randrange(cols) if decay else -1
    for k in range(cols):
        cx = px0 + 34 * s + (pw_ - 68 * s) * k / (cols - 1)
        if k == broken:
            # a fallen column: a stump with a jagged top, its pieces on the steps
            _column(lay, cx, base - st, base - st - 160 * s, 24 * s, trim, s)
            lay.poly([(cx - 22 * s, base - st - 150 * s), (cx - 8 * s, base - st - 196 * s), (cx + 6 * s, base - st - 170 * s),
                      (cx + 22 * s, base - st - 186 * s), (cx + 22 * s, base - st - 150 * s)], trim, shade(trim, 0.45), 1.0)
            lay.poly([(cx + 40 * s, base - 8 * s), (cx + 150 * s, base - 30 * s), (cx + 156 * s, base - 4 * s), (cx + 46 * s, base + 14 * s)],
                     shade(trim, 0.85), shade(trim, 0.45), 1.0)
            continue
        _column(lay, cx, base - st, top + 40 * s, 24 * s, trim, s)
    lay.poly(_rect(px0 - 20 * s, top - 10 * s, px1 + 20 * s, top + 40 * s), trim, shade(trim, 0.45), 1.4)
    lay.line([(px0 - 20 * s, top + 20 * s), (px1 + 20 * s, top + 20 * s)], rgba(shade(trim, 0.6)), max(1.0, 2 * s))
    ped = [(px0 - 30 * s, top - 10 * s), (x, top - 200 * s), (px1 + 30 * s, top - 10 * s)]
    if decay:
        ped = [(px0 - 30 * s, top - 10 * s), (x - 40 * s, top - 170 * s), (x - 10 * s, top - 150 * s), (x + 30 * s, top - 190 * s),
               (px1 + 30 * s, top - 10 * s)]
    lay.poly(ped, trim, shade(trim, 0.45), 1.6)
    lay.poly([(px0 + 30 * s, top - 22 * s), (x, top - 170 * s), (px1 - 30 * s, top - 22 * s)], shade(trim, 0.88), None, 0)
    # the round crest in the pediment (a clock in the town houses of the old zamindars)
    lay.circle(x, top - 80 * s, 46 * s, light(trim, 0.1) if not decay else shade(trim, 0.7), shade(trim, 0.4), 1.2)
    if not decay:
        lay.line([(x, top - 80 * s), (x, top - 112 * s)], rgba(INK), max(1.0, 3 * s))
        lay.line([(x, top - 80 * s), (x + 20 * s, top - 74 * s)], rgba(INK), max(1.0, 3 * s))
    # the parapet with urns (broken away in places on the haunted house)
    gaps = []
    if decay:
        for _ in range(3):
            a = rnd.uniform(x0 + 60 * s, x1 - 260 * s)
            gaps.append((a, a + rnd.uniform(90, 220) * s))
    for xa, xb in ((x0 - 10 * s, px0 - 20 * s), (px1 + 20 * s, x1 + 10 * s)):
        _balustrade(lay, xa, xb, top - 10 * s, 80 * s, trim, s, gaps=[g for g in gaps if xa < g[0] < xb])
    for k, ux in enumerate((x0, px0 - 20 * s, px1 + 20 * s, x1)):
        if decay and k == 3:
            continue
        lay.poly(_rect(ux - 22 * s, top - 110 * s, ux + 22 * s, top - 10 * s), trim, shade(trim, 0.45), 1.0)
        lay.poly(catmull([(ux - 16 * s, top - 110 * s), (ux - 26 * s, top - 150 * s), (ux - 10 * s, top - 180 * s), (ux + 10 * s, top - 180 * s),
                          (ux + 26 * s, top - 150 * s), (ux + 16 * s, top - 110 * s)], True, 4), light(trim, 0.05), shade(trim, 0.45), 1.0)
    if decay:
        _overgrowth(p, lay, x, x0, x1, top, base, st, s, rnd, dk)


def _overgrowth(p, lay, x, x0, x1, top, base, st, s, rnd, dk):
    """the fig tree on the roof with its roots over the wall, creepers, weeds and rubble at the foot"""
    root = p.dim((96, 84, 70))
    leaf = p.dim((58, 92, 52))
    rx = x1 - 140 * s
    # roots running down the wall from the roof
    for k in range(7):
        x_ = rx + rnd.uniform(-90, 90) * s
        pts = [(x_, top - 20 * s)]
        yy = top
        while yy < base - st - 40 * s:
            yy += rnd.uniform(60, 120) * s
            x_ += rnd.uniform(-30, 30) * s
            pts.append((x_, min(yy, base - st - 20 * s)))
        lay.brush(catmull(pts, False, 4), rnd.uniform(10, 18) * s, 3 * s, color=root)
    # the tree itself standing on the roof
    trunk = [(rx - 30 * s, top - 10 * s), (rx - 20 * s, top - 160 * s), (rx + 24 * s, top - 170 * s), (rx + 40 * s, top - 10 * s)]
    lay.poly(catmull(trunk, True, 4), root, shade(root, 0.45), 1.4)
    for k in range(5):
        a = -math.pi / 2 + rnd.uniform(-1.0, 1.0)
        lay.brush([(rx, top - 150 * s), (rx + math.cos(a) * 180 * s, top - 150 * s + math.sin(a) * 110 * s)], 18 * s, 4 * s, color=root)
    if hasattr(p, "foliage_clump"):
        for k in range(4):
            p.foliage_clump(lay, rx + rnd.uniform(-200, 160) * s, top - rnd.uniform(150, 260) * s, rnd.uniform(100, 160) * s,
                            shade(leaf, rnd.uniform(0.8, 1.05)), int(rnd.random() * 1000))
    else:
        for k in range(10):
            lay.circle(rx + rnd.uniform(-220, 220) * s, top - rnd.uniform(240, 420) * s, rnd.uniform(60, 110) * s, shade(leaf, rnd.uniform(0.8, 1.05)), None, 0)
    # creepers hanging from the cornices on the left
    for k in range(16):
        cx = rnd.uniform(x0 + 40 * s, x1 - 60 * s)
        y0 = top + 20 * s
        ln = rnd.uniform(120, 360) * s
        pts = [(cx, y0), (cx + rnd.uniform(-20, 20) * s, y0 + ln * 0.5), (cx + rnd.uniform(-30, 30) * s, y0 + ln)]
        lay.line(catmull(pts, False, 4), rgba(shade(leaf, 0.7)), max(1.0, 2.4 * s))
        for t in range(int(ln / (24 * s))):
            yy = y0 + t * 24 * s
            lay.ellipse(cx + rnd.uniform(-14, 14) * s, yy, 10 * s, 6 * s, shade(leaf, rnd.uniform(0.75, 1.1)), None, 0)
    # weeds and rubble along the foot
    dry = p.dim((120, 110, 70))
    for k in range(70):
        wx = rnd.uniform(x0 - 60 * s, x1 + 200 * s)
        wy = base + rnd.uniform(-10, 20) * s
        for j in range(5):
            a = -math.pi / 2 + rnd.uniform(-0.8, 0.8)
            ln = rnd.uniform(30, 90) * s
            lay.line([(wx, wy), (wx + math.cos(a) * ln, wy + math.sin(a) * ln)], rgba(shade(dry if k % 3 else leaf, rnd.uniform(0.7, 1.1))), max(1.0, 2 * s))
    for k in range(14):
        lay.ellipse(rnd.uniform(x0, x1), base - rnd.uniform(0, 20) * s, rnd.uniform(14, 34) * s, rnd.uniform(8, 16) * s,
                    p.dim((140, 80, 60)) if k % 2 else p.dim((150, 146, 130)), INK, 0.8)
    if dk:
        # bats over the roof
        for k in range(4):
            bx, by = x + rnd.uniform(-600, 600) * s, top - rnd.uniform(300, 600) * s
            b = 26 * s
            lay.poly([(bx, by), (bx - b, by - b * 0.5), (bx - b * 0.6, by - b * 0.1), (bx - b * 1.2, by - b * 0.2), (bx, by + b * 0.4),
                      (bx + b * 1.2, by - b * 0.2), (bx + b * 0.6, by - b * 0.1), (bx + b, by - b * 0.5)], (20, 18, 22), None, 0)


def zamindar_bari(p, lay, x, base, s, seed):
    _mansion(p, lay, x, base, s, seed, decay=False)


def bhuter_bari(p, lay, x, base, s, seed):
    """👻 the haunted house has its own drawing now (haunted.py): crooked, a leaning tower, boarded windows, a dead
    tree - the old abandoned mansion stays here as old_bhuter_bari"""
    import haunted
    haunted.bhuter_bari(p, lay, x, base, s, seed)


def old_bhuter_bari(p, lay, x, base, s, seed):
    _mansion(p, lay, x, base, s, seed, decay=True)

"""
👻 The bhuter bari - the haunted house of the ghost-story cartoons (2026-11-21), the studio's own drawing: built here
from simple shapes in code, following the common look of a cartoon haunted house (no picture of anybody's is copied
or traced):

  * the whole house leans and sags - nothing in it is straight any more
  * a steep roof whose ridge has sunk, tiles gone in holes that show the rafters, a crooked chimney
  * a tall tower on one side, leaning the other way, with a bent spire and a round attic window
  * windows boarded with crossed planks, broken panes with jagged holes, a shutter hanging by one hinge
  * at night two windows glow a sickly yellow-green - and in one of them stands a dark figure
  * the door ajar on black, a sagging verandah on crooked posts, cobwebs in its corners, cracked steps
  * a dead tree with bare claw-like branches, a broken gate between two pillars, dry weeds
  * bats and mist at night; a crow sits on the roof by day and night

Called as haunted.bhuter_bari(painter, layer, x, ground y, scale, seed) - the same footprint as the other big houses.
"""
import math
import random

from draw import INK, catmull, light, mix, rgba, shade


def _rng(seed):
    return random.Random(seed * 104729 + 31)


def _rect(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def bhuter_bari(p, lay, x, base, s, seed):
    rnd = _rng(seed)
    dk = p.time != "day"
    lean = 0.035                                            # the house leans to the left as it goes up

    def L(pts, k=lean):
        return [(px + (base - py) * k, py) for px, py in pts]

    def Lx(px, py, k=lean):
        return px + (base - py) * k

    wall = p.dim((118, 104, 116))                          # faded mauve-grey plaster
    wall2 = p.dim((96, 86, 98))
    wood = p.dim((78, 62, 52))
    roofc = p.dim((58, 50, 62))
    trim = p.dim((150, 140, 132))
    void = (14, 12, 16)
    glow = (196, 214, 120)                                  # the sickly lamp light

    W = 1180 * s
    x0, x1 = x - W / 2, x + W / 2
    st = 50 * s                                             # the plinth
    fh = 260 * s                                            # one storey
    top = base - st - 2 * fh                                # the eaves
    ridge = top - 330 * s

    # the shadow on the ground
    lay.ellipse(x + 60 * s, base + 12 * s, W * 0.7, 40 * s, rgba((10, 10, 14), 60 if not dk else 40), None, 0)

    # ---------------------------------------------------------------- the dead tree (behind the house, on the left)
    _dead_tree(p, lay, x0 - 120 * s, base, s, rnd)

    # ---------------------------------------------------------------- the tower (right, leaning the other way)
    tl = -0.05
    tx0, tx1 = x1 - 120 * s, x1 + 130 * s
    ttop = top - 420 * s

    def T(pts):
        return L(pts, tl)

    lay.poly(T(_rect(tx0, ttop, tx1, base - st)), wall2, shade(wall2, 0.45), 1.6)
    _plaster(lay, T(_rect(tx0, ttop, tx1, base - st)), wall2, rnd, tx0, tx1, ttop, base - st, s, 18)
    # its windows: a slit, and a round attic window high up
    for (ya, yb, boarded) in ((top - 260 * s, top - 120 * s, False), (top + 60 * s, top + 220 * s, True)):
        _window(p, lay, (tx0 + tx1) / 2, ya, yb, 50 * s, trim, s, rnd, T, kind="boarded" if boarded else "broken",
                lit=False)
    rx, ry = Lx((tx0 + tx1) / 2, ttop + 80 * s, tl), ttop + 80 * s
    lay.circle(rx, ry, 46 * s, trim, shade(trim, 0.4), 1.4)
    lay.circle(rx, ry, 34 * s, glow if dk else void, None, 0)
    if dk:
        p.lights.append((rx, ry, glow, 120 * s))
    for a in (0, math.pi / 2):
        lay.line([(rx - math.cos(a) * 34 * s, ry - math.sin(a) * 34 * s), (rx + math.cos(a) * 34 * s, ry + math.sin(a) * 34 * s)],
                 rgba(shade(trim, 0.5)), max(1.0, 3 * s))
    # the spire: steep, its tip bent over, a crooked weather-vane
    sp = catmull([(tx0 - 30 * s, ttop + 4 * s), (tx0 + 40 * s, ttop - 160 * s), ((tx0 + tx1) / 2 - 10 * s, ttop - 330 * s),
                  ((tx0 + tx1) / 2 + 60 * s, ttop - 400 * s), ((tx0 + tx1) / 2 + 30 * s, ttop - 280 * s), (tx1 - 20 * s, ttop - 150 * s),
                  (tx1 + 30 * s, ttop + 4 * s)], False, 5)
    sp = T(sp)
    lay.poly(sp, roofc, shade(roofc, 0.4), 1.6)
    _shingles(lay, sp, roofc, rnd, tx0 - 30 * s, tx1 + 30 * s, ttop - 400 * s, ttop, s)
    vx, vy = Lx((tx0 + tx1) / 2 + 60 * s, ttop - 400 * s, tl), ttop - 400 * s
    lay.line([(vx, vy), (vx + 20 * s, vy - 70 * s)], rgba(INK), max(1.0, 3 * s))
    lay.poly([(vx + 14 * s, vy - 54 * s), (vx + 60 * s, vy - 40 * s), (vx + 18 * s, vy - 40 * s)], (30, 26, 30), None, 0)

    # ---------------------------------------------------------------- the main house
    front = L(_rect(x0, top, x1 - 120 * s, base - st))
    lay.poly(L(_rect(x0 - 16 * s, base - st, x1 - 100 * s, base)), shade(trim, 0.7), shade(trim, 0.4), 1.4)   # the plinth
    lay.poly(front, wall, shade(wall, 0.45), 1.8)
    _plaster(lay, front, wall, rnd, x0, x1 - 120 * s, top, base - st, s, 40)

    def damp(l):
        # black damp from the eaves, cracks, the bricks showing where plaster fell
        for _ in range(30):
            px = rnd.uniform(x0, x1)
            l.brush([(px, top), (px + rnd.uniform(-8, 8) * s, top + rnd.uniform(80, 240) * s)], rnd.uniform(12, 30) * s, 2 * s,
                    color=rgba((20, 18, 24), rnd.randint(60, 120)))
        for _ in range(7):
            bx, by = rnd.uniform(x0 + 60 * s, x1 - 220 * s), rnd.uniform(top + 40 * s, base - st - 60 * s)
            w_, h_ = rnd.uniform(50, 110) * s, rnd.uniform(26, 60) * s
            l.ellipse(Lx(bx, by), by, w_, h_, p.dim((128, 66, 54)), shade(wall, 0.5), 1.0)
            for r in range(-2, 3):
                yy = by + r * 14 * s
                l.line([(Lx(bx, yy) - w_ * 0.8, yy), (Lx(bx, yy) + w_ * 0.8, yy)], rgba(p.dim((90, 48, 40))), max(1.0, 1.4 * s))
        for _ in range(8):
            cx, cy = rnd.uniform(x0, x1), rnd.uniform(top, base - st)
            pts = [(cx, cy)]
            for _ in range(6):
                cx, cy = cx + rnd.uniform(-22, 22) * s, cy + rnd.uniform(14, 34) * s
                pts.append((cx, cy))
            l.line(pts, rgba((26, 22, 26)), max(1.0, 2.2 * s))
    lay.clipped(front, damp)

    # the band between the floors, broken in one place
    mid = top + fh
    gap = rnd.uniform(x0 + 200 * s, x1 - 500 * s)
    for (a, b) in ((x0 - 14 * s, gap), (gap + 90 * s, x1 - 110 * s)):
        lay.poly(L(_rect(a, mid - 14 * s, b, mid + 6 * s)), trim, shade(trim, 0.45), 1.2)

    # the windows: three upstairs, two downstairs beside the door
    usable = (x1 - 120 * s) - x0
    up = [x0 + usable * f for f in (0.17, 0.5, 0.83)]
    kinds = ["boarded", "broken", "hanging"]
    rnd.shuffle(kinds)
    lit_up = rnd.randrange(3)
    figure_at = None
    for k, cx in enumerate(up):
        lit = dk and k == lit_up
        _window(p, lay, cx, top + 60 * s, mid - 40 * s, 56 * s, trim, s, rnd, L, kind="lit" if lit else kinds[k], lit=lit, arch=True)
        if lit:
            figure_at = (cx, top + 60 * s, mid - 40 * s)
    down = [x0 + usable * 0.17, x0 + usable * 0.83]
    for k, cx in enumerate(down):
        lit = dk and k == 1
        _window(p, lay, cx, mid + 60 * s, base - st - 50 * s, 56 * s, trim, s, rnd, L,
                kind="lit" if lit else ("boarded" if k == 0 else "broken"), lit=lit)
    if figure_at:
        # 👤 somebody stands at the lit window where nobody lives
        cx, ya, yb = figure_at
        hy = ya + (yb - ya) * 0.42
        fx = Lx(cx, hy)
        lay.circle(fx, hy, 20 * s, (24, 26, 22), None, 0)
        lay.poly([(fx - 34 * s, yb), (fx - 26 * s, hy + 26 * s), (fx, hy + 16 * s), (fx + 26 * s, hy + 26 * s), (fx + 34 * s, yb)],
                 (24, 26, 22), None, 0)

    # the door: tall, arched, ajar on darkness
    dx0, dx1 = x - 80 * s + (x1 - 120 * s - x1) / 2, x + 80 * s + (x1 - 120 * s - x1) / 2
    dtop = base - st - 300 * s
    arch = [(dx0, dtop)] + [((dx0 + dx1) / 2 + math.cos(a) * (dx1 - dx0) / 2, dtop - math.sin(a) * (dx1 - dx0) / 2)
                            for a in [math.pi - k * math.pi / 14 for k in range(15)]] + [(dx1, base - st), (dx0, base - st)]
    lay.poly(L(arch), void, INK, 1.6)
    # the door leaf swung half in, a plank hanging loose
    leaf = [(dx1 - 70 * s, dtop + 10 * s), (dx1 - 6 * s, dtop - 20 * s), (dx1 - 6 * s, base - st), (dx1 - 70 * s, base - st - 16 * s)]
    lay.poly(L(leaf), wood, shade(wood, 0.4), 1.2)
    for k in range(1, 4):
        xx = dx1 - 70 * s + 64 * s * k / 4
        lay.line(L([(xx, dtop), (xx, base - st - 10 * s)]), rgba(shade(wood, 0.6)), max(1.0, 1.4 * s))
    if dk:
        # two eyes in the dark doorway
        ey = dtop + 70 * s
        for ex in (-14, 14):
            lay.ellipse(Lx((dx0 + dx1) / 2 - 20 * s + ex * s, ey), ey, 6 * s, 4 * s, (230, 220, 120), None, 0)

    # the verandah: a sagging roof on crooked posts, cobwebs in its corners, cracked steps
    vx0, vx1 = dx0 - 170 * s, dx1 + 170 * s
    vy = dtop - 70 * s
    sag = 26 * s
    for k, px in enumerate((vx0 + 14 * s, vx1 - 14 * s)):
        tilt = (-1 if k == 0 else 1) * rnd.uniform(6, 16) * s
        lay.poly(L([(px - 9 * s, base - st), (px + 9 * s, base - st), (px + 9 * s + tilt, vy + 10 * s), (px - 9 * s + tilt, vy + 10 * s)]),
                 wood, shade(wood, 0.4), 1.2)
    vroof = catmull([(vx0 - 40 * s, vy + 20 * s), ((vx0 + vx1) / 2, vy + sag), (vx1 + 40 * s, vy + 30 * s)], False, 6)
    vroof = vroof + [(vx1 + 20 * s, vy - 40 * s), (vx0 - 20 * s, vy - 50 * s)]
    lay.poly(L(vroof), roofc, shade(roofc, 0.4), 1.4)
    for (cx, side) in ((vx0 + 24 * s, 1), (vx1 - 24 * s, -1)):
        _cobweb(lay, Lx(cx, vy + 24 * s), vy + 24 * s, 90 * s, side, s)
    for k in range(4):
        sw = (vx1 - vx0) / 2 - k * 20 * s
        yy = base - k * st / 4
        step = L([(x - sw, yy - st / 4), (x + sw, yy - st / 4), (x + sw, yy), (x - sw, yy)])
        lay.poly(step, shade(trim, 0.75 + 0.04 * k), shade(trim, 0.4), 1.0)
    cxk = x + rnd.uniform(-80, 80) * s
    lay.line([(cxk, base), (cxk + 20 * s, base - 16 * s), (cxk + 6 * s, base - 30 * s), (cxk + 30 * s, base - st)], rgba((30, 26, 28)), max(1.0, 2 * s))

    # ---------------------------------------------------------------- the roof: steep, its ridge sunk in the middle
    rl, rr = x0 - 60 * s, x1 - 60 * s
    rtop_l, rtop_r = x0 + 260 * s, x1 - 360 * s
    roof = [(rl, top + 10 * s)] + catmull([(rtop_l, ridge + 20 * s), ((rtop_l + rtop_r) / 2, ridge + 70 * s), (rtop_r, ridge)], False, 6) \
        + [(rr, top + 16 * s)]
    roof = L(roof)
    lay.poly(roof, roofc, shade(roofc, 0.4), 1.8)
    _shingles(lay, roof, roofc, rnd, rl, rr, ridge, top, s)

    def holes(l):
        # tiles gone: dark holes with the rafters across them
        for _ in range(3):
            hx, hy = rnd.uniform(rl + 200 * s, rr - 200 * s), rnd.uniform(ridge + 120 * s, top - 60 * s)
            hw, hh = rnd.uniform(60, 110) * s, rnd.uniform(36, 60) * s
            pts = [(Lx(hx + math.cos(a) * hw * rnd.uniform(0.7, 1.1), hy), hy + math.sin(a) * hh * rnd.uniform(0.7, 1.1))
                   for a in [k * math.pi / 5 for k in range(10)]]
            l.poly(pts, void, (40, 34, 38), 1.0)
            for r in (-0.4, 0.3):
                l.line([(Lx(hx - hw, hy) - 6 * s, hy + r * hh), (Lx(hx + hw, hy) + 6 * s, hy + r * hh - 10 * s)], rgba(wood), max(1.0, 5 * s))
    lay.clipped(roof, holes)
    # the eaves board, sagging
    lay.line(L(catmull([(rl, top + 10 * s), ((rl + rr) / 2, top + 26 * s), (rr, top + 16 * s)], False, 6)), rgba(shade(wood, 0.8)), max(1.0, 8 * s))
    # the gable window under the ridge (round, cracked)
    gx, gy = (rtop_l + rtop_r) / 2, ridge + 210 * s
    lay.circle(Lx(gx, gy), gy, 50 * s, trim, shade(trim, 0.4), 1.4)
    lay.circle(Lx(gx, gy), gy, 38 * s, void, None, 0)
    lay.line([(Lx(gx, gy) - 30 * s, gy - 20 * s), (Lx(gx, gy) + 4 * s, gy + 6 * s), (Lx(gx, gy) + 26 * s, gy - 10 * s)],
             rgba(shade(trim, 0.7)), max(1.0, 2 * s))
    # a crooked chimney
    cx = rtop_l - 40 * s
    cy = ridge + 120 * s
    lay.poly(L([(cx - 30 * s, cy + 40 * s), (cx + 30 * s, cy + 30 * s), (cx + 40 * s, cy - 120 * s), (cx - 20 * s, cy - 130 * s)], lean * 2),
             p.dim((120, 70, 60)), shade(p.dim((120, 70, 60)), 0.4), 1.2)
    # 🐦 a crow on the ridge
    _crow(lay, Lx(rtop_r - 40 * s, ridge + 6 * s), ridge + 6 * s, 32 * s)

    # ---------------------------------------------------------------- the front yard: a broken gate, weeds, mist
    _gate(p, lay, x - 40 * s, base + 150 * s, s, rnd)
    dry = p.dim((116, 104, 74))
    grn = p.dim((70, 84, 56))
    for k in range(90):
        wx = rnd.uniform(x0 - 200 * s, x1 + 220 * s)
        wy = base + rnd.uniform(-6, 40) * s
        for j in range(5):
            a = -math.pi / 2 + rnd.uniform(-0.9, 0.9)
            ln = rnd.uniform(26, 90) * s
            lay.line([(wx, wy), (wx + math.cos(a) * ln, wy + math.sin(a) * ln)], rgba(shade(dry if k % 3 else grn, rnd.uniform(0.7, 1.1))),
                     max(1.0, 2 * s))
    if dk:
        for k in range(5):                                  # bats against the sky
            bx, by = x + rnd.uniform(-700, 700) * s, ridge - rnd.uniform(40, 360) * s
            _bat(lay, bx, by, rnd.uniform(20, 34) * s, rnd)
        for k in range(70):                                 # mist creeping along the ground: many soft wisps
            mx = rnd.uniform(x0 - 400 * s, x1 + 400 * s)
            my = base + rnd.uniform(-30, 70) * s
            lay.ellipse(mx, my, rnd.uniform(60, 160) * s, rnd.uniform(10, 26) * s, rgba((196, 206, 216), rnd.randint(6, 16)), None, 0)


# --------------------------------------------------------------------------------------------- the parts
def _plaster(lay, poly, col, rnd, x0, x1, top, base, s, n=24):
    def tex(l):
        for _ in range(n):
            cx, cy = rnd.uniform(x0, x1), rnd.uniform(top, base)
            l.ellipse(cx, cy, rnd.uniform(30, 90) * s, rnd.uniform(16, 40) * s,
                      rgba(shade(col, rnd.uniform(0.8, 0.95)) if rnd.random() < 0.6 else light(col, 0.06), rnd.randint(40, 90)), None, 0)
    lay.clipped(poly, tex)


def _shingles(lay, poly, col, rnd, x0, x1, top, base, s):
    """rows of wooden shingles, some missing or slipped"""
    def rows(l):
        y = top
        r = 0
        while y < base:
            y += 30 * s
            xx = x0 - (r % 2) * 22 * s
            while xx < x1:
                w_ = 44 * s
                if rnd.random() < 0.08:
                    l.poly(_rect(xx, y - 30 * s, xx + w_, y), shade(col, 0.55), None, 0)       # a slipped one
                else:
                    l.line([(xx, y), (xx + w_, y + rnd.uniform(-3, 3) * s)], rgba(shade(col, 0.6)), max(1.0, 1.6 * s))
                    l.line([(xx + w_, y - 30 * s), (xx + w_, y)], rgba(shade(col, 0.7)), max(1.0, 1.2 * s))
                xx += w_
            r += 1
    lay.clipped(poly, rows)


def _window(p, lay, cx, ya, yb, hw, frame, s, rnd, L, kind="broken", lit=False, arch=False):
    """one window of the house; kind: boarded, broken, hanging (one shutter hangs by a hinge), lit (the eerie light)"""
    glow = (196, 214, 120)
    void = (14, 12, 16)
    wood = p.dim((92, 72, 58))
    top = ya + (hw if arch else 0)
    outline = _rect(cx - hw - 12 * s, top, cx + hw + 12 * s, yb + 10 * s)
    lay.poly(L(outline), frame, shade(frame, 0.45), 1.2)
    if arch:
        lay.poly(L([(cx - hw - 12 * s, top)] + [(cx + math.cos(a) * (hw + 12 * s), top - math.sin(a) * (hw + 12 * s))
                                                for a in [math.pi - k * math.pi / 14 for k in range(15)]]), frame, shade(frame, 0.45), 1.2)
    pane = [(cx - hw, yb), (cx - hw, top)]
    if arch:
        pane += [(cx + math.cos(a) * hw, top - math.sin(a) * hw) for a in [math.pi - k * math.pi / 14 for k in range(15)]]
    pane += [(cx + hw, top), (cx + hw, yb)]
    pane = L(pane)
    lay.poly(pane, glow if lit else void, None, 0)
    if lit:
        mx = sum(q[0] for q in pane) / len(pane)
        p.lights.append((mx, (ya + yb) / 2, glow, 170 * s))
    # the glazing bars
    bar = rgba(shade(frame, 0.55))
    lay.line(L([(cx, top - (hw if arch else 0)), (cx, yb)]), bar, max(1.0, 3 * s))
    lay.line(L([(cx - hw, (top + yb) / 2), (cx + hw, (top + yb) / 2)]), bar, max(1.0, 3 * s))
    if kind == "broken" or kind == "lit":
        # what is left of the glass: pale jagged shards in the corners
        for (qx, qy, sx, sy) in ((cx - hw, top, 1, 1), (cx + hw, yb, -1, -1)):
            shard = [(qx, qy), (qx + sx * hw * 0.8, qy), (qx + sx * hw * 0.35, qy + sy * (yb - top) * 0.18),
                     (qx + sx * hw * 0.5, qy + sy * (yb - top) * 0.3), (qx, qy + sy * (yb - top) * 0.45)]
            lay.poly(L(shard), rgba((170, 190, 200), 80 if not lit else 50), rgba((200, 210, 220), 120), 0.8)
    if kind == "boarded":
        for k in range(3):
            a = -0.35 + 0.35 * k + rnd.uniform(-0.1, 0.1)
            yy = top + (yb - top) * (0.22 + 0.28 * k)
            half = hw + 28 * s
            pts = [(cx - half, yy - math.sin(a) * half - 13 * s), (cx + half, yy + math.sin(a) * half - 13 * s),
                   (cx + half, yy + math.sin(a) * half + 13 * s), (cx - half, yy - math.sin(a) * half + 13 * s)]
            lay.poly(L(pts), shade(wood, rnd.uniform(0.85, 1.1)), shade(wood, 0.4), 1.0)
            for nx in (cx - half + 12 * s, cx + half - 12 * s):
                ny = yy + (1 if nx > cx else -1) * math.sin(a) * (half - 12 * s)
                q = L([(nx, ny)])[0]
                lay.circle(q[0], q[1], 3 * s, (40, 36, 34), None, 0)
    if kind == "hanging":
        # the left shutter still in place, the right one hanging by its top hinge
        lay.poly(L(_rect(cx - hw, top, cx, yb)), wood, shade(wood, 0.4), 1.0)
        for k in range(1, 7):
            yy = top + (yb - top) * k / 7
            lay.line(L([(cx - hw + 6 * s, yy), (cx - 6 * s, yy)]), rgba(shade(wood, 0.6)), max(1.0, 1.4 * s))
        hx, hy = cx + hw, top
        ln = yb - top
        hang = [(hx, hy), (hx + hw * 0.95, hy + 14 * s), (hx + hw * 0.95 + ln * 0.42, hy + ln * 0.92), (hx + ln * 0.42, hy + ln * 0.86)]
        lay.poly(L(hang), wood, shade(wood, 0.4), 1.0)


def _cobweb(lay, cx, cy, r, side, s):
    """a corner web: threads out from the corner and sagging arcs across them"""
    col = rgba((220, 224, 230), 150)
    angs = [side * a for a in (0.0, 0.4, 0.8, 1.2, 1.57)]
    for a in angs:
        lay.line([(cx, cy), (cx + math.cos(a) * r * (1 if side > 0 else -1) * side, cy + math.sin(abs(a)) * r)], col, max(1.0, 1.0 * s))
    for k in (0.35, 0.6, 0.85):
        pts = []
        for j in range(len(angs) - 1):
            for t in (0.0, 0.5):
                a = angs[j] + (angs[j + 1] - angs[j]) * t
                rr = r * k * (0.86 if t == 0.5 else 1.0)
                pts.append((cx + math.cos(a) * rr * (1 if side > 0 else -1) * side, cy + math.sin(abs(a)) * rr))
        lay.line(pts, col, max(1.0, 0.9 * s))


def _dead_tree(p, lay, x, base, s, rnd):
    """a dead tree: a twisted trunk and bare branches ending in claws"""
    bark = p.dim((62, 52, 50))

    def branch(x0, y0, ang, ln, w, depth):
        bend = rnd.uniform(-0.5, 0.5)
        mx, my = x0 + math.cos(ang + bend) * ln * 0.5, y0 + math.sin(ang + bend) * ln * 0.5
        x1, y1 = x0 + math.cos(ang) * ln, y0 + math.sin(ang) * ln
        lay.brush(catmull([(x0, y0), (mx, my), (x1, y1)], False, 4), w, max(1.2 * s, w * 0.55), color=bark)
        if depth == 0:
            for k in range(3):                              # the claws
                a = ang + (k - 1) * 0.5 + rnd.uniform(-0.2, 0.2)
                lay.brush([(x1, y1), (x1 + math.cos(a) * ln * 0.3, y1 + math.sin(a) * ln * 0.3)], w * 0.5, 0.8 * s, color=bark)
            return
        for k in range(rnd.choice((2, 2, 3))):
            branch(x1, y1, ang + rnd.uniform(-0.75, 0.75), ln * rnd.uniform(0.6, 0.75), w * 0.62, depth - 1)

    trunk = catmull([(x - 70 * s, base), (x - 30 * s, base - 200 * s), (x + 20 * s, base - 360 * s), (x - 10 * s, base - 520 * s),
                     (x + 30 * s, base - 520 * s), (x + 60 * s, base - 360 * s), (x + 30 * s, base - 180 * s), (x + 80 * s, base)], False, 5)
    lay.poly(trunk, bark, shade(bark, 0.4), 1.6)
    lay.ellipse(x + 34 * s, base - 300 * s, 16 * s, 26 * s, (20, 16, 18), None, 0)            # a hollow in the trunk
    for (ang, ln) in ((-2.2, 300), (-1.3, 340), (-0.7, 280), (-2.7, 240)):
        branch(x + 10 * s, base - 500 * s, ang, ln * s, 30 * s, 3)
    for (ang, ln) in ((-0.3, 220), (-2.9, 200)):
        branch(x + 20 * s, base - 300 * s, ang, ln * s, 24 * s, 2)


def _gate(p, lay, x, y, s, rnd):
    """two brick gate pillars, a low broken wall, and one iron gate leaf hanging askew"""
    brick = p.dim((140, 82, 66))
    iron = p.dim((40, 38, 42))
    for k, px in enumerate((x - 330 * s, x + 330 * s)):
        h = 300 * s if k == 0 else 230 * s                   # the right pillar has lost its top
        lay.poly(_rect(px - 40 * s, y - h, px + 40 * s, y), brick, shade(brick, 0.45), 1.4)
        for r in range(int(h / (24 * s))):
            yy = y - r * 24 * s
            lay.line([(px - 40 * s, yy), (px + 40 * s, yy)], rgba(shade(brick, 0.6)), max(1.0, 1.2 * s))
        if k == 0:
            lay.poly(_rect(px - 50 * s, y - h - 24 * s, px + 50 * s, y - h), shade(brick, 0.85), shade(brick, 0.4), 1.2)
            lay.circle(px, y - h - 50 * s, 26 * s, shade(brick, 0.9), shade(brick, 0.4), 1.2)
        else:
            lay.poly([(px - 40 * s, y - h), (px - 10 * s, y - h - 30 * s), (px + 16 * s, y - h - 10 * s), (px + 40 * s, y - h - 26 * s), (px + 40 * s, y - h)],
                     brick, shade(brick, 0.45), 1.0)
        # a stub of the old boundary wall, broken off a little way out
        sx = -1 if k == 0 else 1
        stub = [(px + sx * 40 * s, y - 90 * s), (px + sx * 110 * s, y - 90 * s), (px + sx * 130 * s, y - 50 * s),
                (px + sx * 160 * s, y - 40 * s), (px + sx * 175 * s, y), (px + sx * 40 * s, y)]
        lay.poly(stub, shade(brick, 0.9), shade(brick, 0.45), 1.2)
        for r in range(1, 4):
            yy = y - r * 22 * s
            lay.line([(px + sx * 40 * s, yy), (px + sx * 120 * s, yy)], rgba(shade(brick, 0.6)), max(1.0, 1.2 * s))
    # the left gate leaf, hanging from its lower hinge, fallen outwards
    gx0, gx1 = x - 290 * s, x - 40 * s
    g = [(gx0, y - 220 * s), (gx1, y - 150 * s), (gx1 + 20 * s, y + 10 * s), (gx0, y - 10 * s)]
    lay.line(g + [g[0]], rgba(iron), max(1.0, 6 * s))
    for k in range(1, 8):
        t = k / 8
        a = (g[0][0] + (g[1][0] - g[0][0]) * t, g[0][1] + (g[1][1] - g[0][1]) * t)
        b = (g[3][0] + (g[2][0] - g[3][0]) * t, g[3][1] + (g[2][1] - g[3][1]) * t)
        lay.line([a, b], rgba(iron), max(1.0, 3 * s))
        lay.poly([(a[0] - 6 * s, a[1]), (a[0], a[1] - 22 * s), (a[0] + 6 * s, a[1])], iron, None, 0)        # spear tips


def _crow(lay, x, y, r):
    blk = (22, 20, 26)
    lay.ellipse(x, y - r * 0.6, r * 0.9, r * 0.55, blk, None, 0)
    lay.circle(x + r * 0.8, y - r * 1.05, r * 0.38, blk, None, 0)
    lay.poly([(x + r * 1.1, y - r * 1.1), (x + r * 1.6, y - r * 0.98), (x + r * 1.1, y - r * 0.9)], (60, 56, 50), None, 0)
    lay.poly([(x - r * 0.7, y - r * 0.7), (x - r * 1.6, y - r * 0.35), (x - r * 0.8, y - r * 0.35)], blk, None, 0)
    lay.circle(x + r * 0.92, y - r * 1.12, r * 0.07, (220, 200, 90), None, 0)
    for lx in (-0.15, 0.2):
        lay.line([(x + lx * r, y - r * 0.15), (x + lx * r, y)], rgba((40, 36, 30)), max(1.0, r * 0.06))


def _bat(lay, x, y, b, rnd):
    up = rnd.uniform(-0.3, 0.4)
    pts = [(x, y - b * 0.2), (x - b * 0.5, y - b * (0.6 + up)), (x - b * 0.9, y - b * (0.35 + up)), (x - b * 1.3, y - b * (0.5 + up)),
           (x - b * 1.1, y), (x - b * 0.7, y - b * 0.05), (x - b * 0.4, y + b * 0.15), (x, y + b * 0.3),
           (x + b * 0.4, y + b * 0.15), (x + b * 0.7, y - b * 0.05), (x + b * 1.1, y), (x + b * 1.3, y - b * (0.5 + up)),
           (x + b * 0.9, y - b * (0.35 + up)), (x + b * 0.5, y - b * (0.6 + up))]
    lay.poly(pts, (18, 16, 22), None, 0)

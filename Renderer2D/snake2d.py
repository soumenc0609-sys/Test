"""
🐍 The snake: an Indian cobra (গোখরো / नाग), drawn from its real build (2026-11-23; before it was a thin string).

  * a thick body that tapers to the tail, the scales drawn as a net over the back, the pale belly plates under it
  * at rest it lies coiled in a pile, the front third raised straight up with the hood spread: the pale throat with
    its dark band, the small flat head on top, the tongue flicking
  * going somewhere it slithers flat in S-curves that travel down the body as it moves over the ground
  * asleep (or sitting) it is one coil with the head resting on top

Stage units, ground at y = 0, facing right. A picture per pose is kept (animals2d.Animal._fcache).
"""
import math

from draw import INK, Canvas, catmull, light, rgba, shade

OW = 2.6
BBOX = (-720, -600, 560, 90)


def setup(a, col, belly):
    a.col, a.belly = col, belly
    a.height = 520
    a.width = 1000
    a._fcache = {}


def _sides(pts, widths):
    n = len(pts)
    left, right = [], []
    for i, (x, y) in enumerate(pts):
        p0, p1 = pts[max(0, i - 1)], pts[min(n - 1, i + 1)]
        dx, dy = p1[0] - p0[0], p1[1] - p0[1]
        ln = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / ln, dx / ln
        w = widths[i] / 2
        left.append((x + nx * w, y + ny * w))
        right.append((x - nx * w, y - ny * w))
    return left, right


def _body(c, a, pts, widths, belly_side=1.0, scales=True):
    """a stretch of the snake's body: outlined along both sides (not across its ends, so stretches join without a
    seam), the back with its net of scales, the pale belly along the lower side"""
    if len(pts) < 3:
        return
    col, belly = a.col, a.belly
    left, right = _sides(pts, widths)
    poly = left + right[::-1]
    for side in (left, right):
        c.line(side, INK, OW * 2 + 1.0)
    # (the outline lies half under the body)
    c.d.polygon(c.P(poly), fill=rgba(col))

    def marks(l):
        n = len(pts)
        # the belly plates: a paler band along one side, crossed by fine lines
        lo = [(x + (rx - x) * 0.0, y) for (x, y), (rx, _) in zip(right, right)] if belly_side > 0 else left
        mid = [((p[0] * 0.42 + q[0] * 0.58), (p[1] * 0.42 + q[1] * 0.58)) for p, q in zip(pts, lo)]
        l.poly(lo + mid[::-1], belly, None, 0)
        for i in range(1, n - 1, 2):
            l.line([lo[i], mid[i]], rgba(shade(belly, 0.72), 170), 1.0)
        # a light line along the back
        hi = left if belly_side > 0 else right
        top = [((p[0] * 0.5 + q[0] * 0.5), (p[1] * 0.5 + q[1] * 0.5)) for p, q in zip(pts, hi)]
        l.line(top, rgba(light(col, 0.22), 150), max(2.0, widths[n // 2] * 0.14))
        if scales:
            # the scales: two sets of slanting lines crossing each other
            dark = rgba(shade(col, 0.62), 150)
            for i in range(0, n - 2, 1):
                a0, a1 = hi[i], mid[min(n - 1, i + 2)]
                b0, b1 = mid[i], hi[min(n - 1, i + 2)]
                l.line([a0, a1], dark, 1.0)
                l.line([b0, b1], dark, 1.0)
    c.clipped(poly, marks)


def _width(u, wmax):
    """how thick the body is at u (0 = tail tip .. 1 = neck)"""
    if u < 0.5:
        return 5 + (wmax - 5) * math.sin(math.pi * u) ** 0.8
    return wmax - (wmax * 0.2) * max(0.0, (u - 0.8) / 0.2)


def _head(c, a, at, ang, t_flick, open_k, closed):
    """the cobra's head: small, flat and blunt, the eye well forward, the forked tongue"""
    col, belly = a.col, a.belly
    ca, sa = math.cos(ang), math.sin(ang)

    def H(x, y):
        return (at[0] + x * ca - y * sa, at[1] + x * sa + y * ca)
    if open_k:
        c.poly([H(14, 8), H(70, 6), H(58, 34), H(12, 22)], (150, 40, 50), INK, 1.4)
        c.poly([H(52, 7), H(55, 20), H(58, 7)], (250, 248, 240), None, 0)
        c.poly([H(40, 7), H(43, 17), H(46, 7)], (250, 248, 240), None, 0)
    elif t_flick is not None:
        fl = 34 + 20 * math.sin(t_flick * math.pi)
        c.line([H(62, 8), H(62 + fl, 9)], rgba((196, 30, 50)), 3)
        c.line([H(62 + fl, 9), H(74 + fl, 0)], rgba((196, 30, 50)), 2.4)
        c.line([H(62 + fl, 9), H(74 + fl, 18)], rgba((196, 30, 50)), 2.4)
    headp = catmull([H(-36, -10), H(-8, -27), H(34, -25), H(64, -9), H(70, 4), H(56, 15), H(20, 20), H(-12, 20), H(-36, 12)], True, 8)
    c.poly(headp, col, INK, OW)
    c.clipped(headp, lambda l: l.poly([H(-60, 9), H(90, 7), H(90, 40), H(-60, 40)], belly, None, 0))
    c.line(catmull([H(-10, 9), H(30, 8), H(66, 6)], False, 5), rgba(shade(col, 0.5)), 1.4)         # the mouth line
    for k in range(3):                                                                              # the big head plates
        c.line(catmull([H(-20 + k * 18, -22), H(-12 + k * 18, -12), H(-18 + k * 18, -2)], False, 4), rgba(shade(col, 0.66), 170), 1.1)
    e = H(30, -8)
    if closed:
        c.line([H(22, -7), H(38, -7)], rgba((20, 16, 14)), 2.0)
    else:
        c.ellipse(e[0], e[1], 8.5, 7.5, (226, 180, 50), INK, 1.1, rot=ang)
        c.circle(e[0] + 1, e[1], 3.6, (14, 10, 8), None, 0)
        c.circle(e[0] - 2, e[1] - 2.4, 1.6, (255, 255, 255), None, 0)
    c.brush([H(14, -19), H(42, -16)], 1.0, 2.2, color=INK)                                          # the brow scale
    c.circle(*H(61, -3), 2.0, (20, 16, 14), None, 0)


def _coil(a, c, cx, turns, r0, wmax, lift=0.0):
    """the body lying in a flat pile of loops (seen from the side: wide ovals), from the tail outside to the middle;
    returns the point where the body leaves the pile"""
    n = int(46 * turns)
    pts, ws = [], []
    for i in range(n + 1):
        v = i / n
        th = math.pi * 0.15 + 2 * math.pi * turns * v
        r = r0 * (1.0 - 0.62 * v)
        x = cx + math.cos(th) * r
        y = -wmax * 0.5 - 3 - math.sin(th) * r * 0.24 - v * wmax * (0.75 + lift)
        pts.append((x, y))
        ws.append(_width(0.02 + 0.5 * v, wmax) if v < 0.9 else wmax)
    # in stretches, the far side of each loop first
    step = 6
    for i in range(0, n, step):
        seg = pts[max(0, i - 1): i + step + 2]
        sw = ws[max(0, i - 1): i + step + 2]
        _body(c, a, seg, sw, 1.0 if seg[-1][0] >= seg[0][0] else -1.0)
    return pts[-1]


def _render(a, mode, u, var, open_k, flick, closed):
    c = Canvas(BBOX, a.ppu, 2)
    col, belly = a.col, a.belly
    W = 58.0
    if mode == "slither":
        n = 80
        lam = 430.0
        pts, ws = [], []
        for i in range(n):
            v = i / (n - 1)
            x = -600 + 900 * v
            amp = 62 * (0.35 + 0.65 * math.sin(math.pi * min(1.0, v * 1.2))) * (1.0 - 0.75 * max(0.0, v - 0.84) / 0.16)
            y = amp * math.sin(2 * math.pi * (x / lam + u))
            w = _width(v, W)
            pts.append((x, -w * 0.5 - 4 - 30 + y * 0.5))
            ws.append(w)
        # the stretches going away from us first, the ones coming toward us over them
        step = 8
        for i in range(0, n - 1, step):
            seg, sw = pts[max(0, i - 1): i + step + 2], ws[max(0, i - 1): i + step + 2]
            _body(c, a, seg, sw, 1.0)
        ang = math.atan2(pts[-1][1] - pts[-5][1], pts[-1][0] - pts[-5][0]) * 0.7
        _head(c, a, (pts[-1][0] + 4, pts[-1][1]), ang, flick, open_k, False)
    elif mode == "coiled":
        end = _coil(a, c, -40, 2.3, 250, W)
        _head(c, a, (end[0] + 10, end[1] - 8 + 2 * math.sin(2 * math.pi * u)), 0.12, None, 0, True)
    else:
        # raised: the coil on the ground, the front of the body straight up out of it, the hood spread
        end = _coil(a, c, -120, 1.8, 250, W, lift=-0.2)
        sway = (0.0, 16.0, 0.0, -14.0)[int(var) % 4] + 8 * math.sin(2 * math.pi * u)
        n = 26
        pts, ws = [], []
        for i in range(n + 1):
            v = i / n
            x = end[0] + 70 * math.sin(math.pi * 0.5 * v) + sway * v * v
            y = end[1] - 370 * v ** 0.92
            hood = math.exp(-((v - 0.72) / 0.2) ** 2)             # the hood: the neck spread flat below the head
            pts.append((x, y))
            ws.append(50 - 6 * v + 112 * hood)
        left, right = _sides(pts, ws)
        poly = left + right[::-1]
        c.line(left, INK, OW * 2 + 1.0)
        c.line(right, INK, OW * 2 + 1.0)
        c.d.polygon(c.P(poly), fill=rgba(col))

        def front(l):
            # we see the throat side: pale, crossed by the belly plates, with the dark band and two spots of the cobra
            inner = [((p[0] * 0.3 + q[0] * 0.7), (p[1] * 0.3 + q[1] * 0.7)) for p, q in zip(pts, left)]
            inner2 = [((p[0] * 0.3 + q[0] * 0.7), (p[1] * 0.3 + q[1] * 0.7)) for p, q in zip(pts, right)]
            l.poly(inner + inner2[::-1], belly, None, 0)
            for i in range(1, n, 1):
                l.line([inner[i], inner2[i]], rgba(shade(belly, 0.74), 190), 1.2)
            k = int(n * 0.6)
            l.poly(inner[k - 2:k + 1] + inner2[k - 2:k + 1][::-1], shade(col, 0.5), None, 0)
            for q, r in ((inner, 0.36), (inner2, 0.36)):
                j = int(n * 0.74)
                mx = (pts[j][0] * (1 - r) + q[j][0] * r), (pts[j][1] * (1 - r) + q[j][1] * r)
                l.circle(mx[0], mx[1], 9, shade(col, 0.45), None, 0)
        c.clipped(poly, front)
        # the folds of the spread hood
        for q in (left, right):
            edge = [((p[0] * 0.14 + s[0] * 0.86), (p[1] * 0.14 + s[1] * 0.86)) for p, s in zip(pts, q)][int(n * 0.45):int(n * 0.95)]
            c.line(edge, rgba(shade(col, 0.6), 200), 1.6)
        _head(c, a, (pts[-1][0] + 14, pts[-1][1] - 6), 0.1 + 0.03 * math.sin(2 * math.pi * u), flick, open_k, closed)
    return c.result().convert("RGBa"), c.origin_px(0, 0), a.ppu


def frame(a, t, moving, talking, mouth, dist, action):
    action = action or "idle"
    open_k = 1 if talking and mouth not in ("X", "A") and int(t * 8) % 2 == 0 else 0
    fl = (t % 1.7) / 0.36
    flick = int(fl * 4) / 4.0 if fl < 1.0 and not open_k else None
    if moving:
        d = dist if dist is not None else t * 300.0
        mode, u, var = "slither", int(((-d / 430.0) % 1.0) * 20) / 20.0, 0
    elif action in ("sleep", "sit", "lie", "rest", "dead", "die"):
        mode, u, var, flick, open_k = "coiled", int((t / 3.0) % 1.0 * 6) / 6.0, 0, None, 0
    else:
        mode, u, var = "raised", int((t / 2.4) % 1.0 * 12) / 12.0, int(t / 2.4) % 4
    closed = ((t + 0.7) % 5.3) < 0.1
    key = (mode, u, var, open_k, flick, closed)
    got = a._fcache.get(key)
    if got is None:
        if len(a._fcache) > 120:
            a._fcache.clear()
        got = _render(a, mode, u, var, open_k, flick, closed)
        a._fcache[key] = got
    return got

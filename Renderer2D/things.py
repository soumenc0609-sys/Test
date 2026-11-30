"""
🔨 Things people make and work with, drawn by this code (used by scenery.py): a wooden toy cart on its string, a
hammer with nails, planks of wood with a saw, a wooden wheel, a pencil, a reel of thread.
Each painter: (p, lay, x, base, s, seed) - p the Painter, x / base where it stands on the ground, s its depth scale.
Small things are drawn a little larger than life, the way a cartoon shows what the story is about.
"""
import math
import random

from draw import INK, catmull, light, mix, rgba, shade


NO_SAW_AT = set()      # 🤲 x of the plank piles whose saw is in a worker's hand (set by render2d just before a place is painted)


def _wood(p, k=1.0):
    c = (176, 128, 78) if p.time == "day" else (104, 80, 56)
    return shade(c, k) if k <= 1 else light(c, k - 1)


def _shadow(lay, x, base, rx, s):
    lay.ellipse(x, base + 6 * s, rx, 16 * s, rgba((14, 18, 12), 70), None, 0)


def _grain(l, x0, x1, y0, y1, col, rnd, n):
    for _ in range(n):
        yy = rnd.uniform(y0, y1)
        xa = rnd.uniform(x0, x1)
        l.line([(xa, yy), (min(x1, xa + rnd.uniform(30, 120)), yy + rnd.uniform(-2, 2))], rgba(col, 170), 1.6)


def _spoked_wheel(lay, cx, cy, r, s, wood):
    lay.circle(cx, cy, r, shade(wood, 0.72), INK, 1.8)
    lay.circle(cx, cy, r * 0.74, light(wood, 0.12), INK, 1.2)
    for k in range(6):
        a = k * math.pi / 3 + 0.3
        lay.line([(cx, cy), (cx + math.cos(a) * r * 0.74, cy + math.sin(a) * r * 0.74)], rgba(shade(wood, 0.6)), max(1.0, 5 * s))
    lay.circle(cx, cy, r * 0.2, shade(wood, 0.55), INK, 1.2)
    lay.circle(cx - r * 0.06, cy - r * 0.06, r * 0.07, light(wood, 0.3), None, 0)


def toycart(p, lay, x, base, s, seed):
    """a child's pull-along cart: a small open box of planks on four wooden wheels, with a string to pull it by"""
    rnd = random.Random(seed)
    wood = _wood(p)
    w, h, r = 300 * s, 110 * s, 52 * s
    top = base - r * 1.5 - h
    _shadow(lay, x, base, w * 0.75, s)
    for wx in (x - w * 0.33, x + w * 0.33):                      # the far wheels
        _spoked_wheel(lay, wx + 16 * s, base - r - 6 * s, r * 0.94, s, shade(wood, 0.8))
    body = [(x - w / 2, top + h), (x + w / 2, top + h), (x + w / 2 + 14 * s, top), (x - w / 2 - 14 * s, top)]
    lay.poly(body, wood, INK, 2.0)
    lay.clipped(body, lambda l: (
        [l.line([(x - w, top + h * k / 3), (x + w, top + h * k / 3)], rgba(shade(wood, 0.62)), max(1.0, 2.4 * s)) for k in (1, 2)],
        _grain(l, x - w / 2, x + w / 2, top, top + h, shade(wood, 0.8), rnd, 18),
        l.poly([(x - w, top), (x + w, top), (x + w, top + 12 * s), (x - w, top + 12 * s)], rgba(light(wood, 0.25), 200), None, 0)))
    for nx in (x - w * 0.42, x + w * 0.42):                      # nail heads
        for ny in (top + h * 0.18, top + h * 0.5, top + h * 0.82):
            lay.circle(nx, ny, 4 * s, (70, 70, 76), None, 0)
    lay.line([(x - w * 0.4, base - r), (x + w * 0.4, base - r)], rgba(shade(wood, 0.5)), max(1.0, 7 * s))   # the axle
    for wx in (x - w * 0.33, x + w * 0.33):
        _spoked_wheel(lay, wx, base - r, r, s, wood)
    # the string, lying in a curve on the ground with a little wooden toggle at its end
    sx, sy = x + w / 2 + 10 * s, top + h * 0.5
    cord = catmull([(sx, sy), (sx + 70 * s, sy + 60 * s), (sx + 150 * s, base - 14 * s), (sx + 230 * s, base - 4 * s)], False, 8)
    lay.line(cord, rgba((226, 214, 190) if p.time == "day" else (150, 144, 130)), max(1.0, 3.2 * s))
    lay.ellipse(cord[-1][0] + 12 * s, cord[-1][1], 16 * s, 7 * s, shade(wood, 0.8), INK, 1.0)


def hammer(p, lay, x, base, s, seed):
    """a carpenter's hammer lying across a short board, with a few nails beside it"""
    rnd = random.Random(seed)
    wood = _wood(p)
    steel = (128, 132, 142) if p.time == "day" else (86, 90, 100)
    _shadow(lay, x, base, 190 * s, s)
    board = [(x - 180 * s, base - 4 * s), (x + 180 * s, base - 4 * s), (x + 160 * s, base - 34 * s), (x - 160 * s, base - 34 * s)]
    lay.poly(board, _wood(p, 1.12), INK, 1.6)
    lay.clipped(board, lambda l: _grain(l, x - 180 * s, x + 180 * s, base - 34 * s, base - 4 * s, shade(wood, 0.78), rnd, 9))
    # the handle, leaning on the board
    a = -0.42
    hx, hy = x - 120 * s, base - 30 * s
    ex, ey = hx + math.cos(a) * 250 * s, hy + math.sin(a) * 250 * s
    nx, ny = -math.sin(a), math.cos(a)
    lay.poly([(hx + nx * 13 * s, hy + ny * 13 * s), (ex + nx * 10 * s, ey + ny * 10 * s), (ex - nx * 10 * s, ey - ny * 10 * s), (hx - nx * 13 * s, hy - ny * 13 * s)],
             shade(wood, 0.84), INK, 1.6)
    lay.line([(hx + nx * 4 * s, hy + ny * 4 * s), (ex + nx * 3 * s, ey + ny * 3 * s)], rgba(light(wood, 0.3), 190), max(1.0, 3 * s))
    # the head: a block of steel across the end of the handle, a flat face and a claw
    cx, cy = ex, ey
    dx, dy = nx, ny
    head = [(cx + dx * 62 * s - math.cos(a) * 20 * s, cy + dy * 62 * s - math.sin(a) * 20 * s),
            (cx + dx * 62 * s + math.cos(a) * 24 * s, cy + dy * 62 * s + math.sin(a) * 24 * s),
            (cx - dx * 58 * s + math.cos(a) * 24 * s, cy - dy * 58 * s + math.sin(a) * 24 * s),
            (cx - dx * 74 * s, cy - dy * 74 * s - 6 * s),
            (cx - dx * 58 * s - math.cos(a) * 20 * s, cy - dy * 58 * s - math.sin(a) * 20 * s)]
    lay.poly(head, steel, INK, 1.8)
    lay.line([head[0], head[4]], rgba(light(steel, 0.4), 220), max(1.0, 4 * s))
    # nails: three lying, one standing half driven into the board
    for k in range(3):
        px, py = x + (30 + k * 46) * s + rnd.uniform(-8, 8) * s, base - 38 * s
        ang = rnd.uniform(-0.5, 0.5)
        qx, qy = px + math.cos(ang) * 46 * s, py + math.sin(ang) * 10 * s
        lay.line([(px, py), (qx, qy)], rgba(shade(steel, 0.8)), max(1.0, 4 * s))
        lay.ellipse(px, py, 5 * s, 9 * s, steel, INK, 0.8)
    lay.line([(x - 40 * s, base - 34 * s), (x - 40 * s, base - 76 * s)], rgba(shade(steel, 0.8)), max(1.0, 5 * s))
    lay.ellipse(x - 40 * s, base - 78 * s, 13 * s, 5 * s, steel, INK, 0.8)


def wood(p, lay, x, base, s, seed):
    """sawn planks stacked for the work, a hand saw standing in the cut of the top one, sawdust on the ground"""
    rnd = random.Random(seed)
    wd = _wood(p)
    _shadow(lay, x, base, 250 * s, s)
    for k in range(4):
        y1 = base - k * 30 * s
        off = rnd.uniform(-26, 26) * s
        ln = rnd.uniform(200, 240) * s
        pl = [(x - ln + off, y1), (x + ln + off, y1), (x + ln + off + 14 * s, y1 - 28 * s), (x - ln + off + 14 * s, y1 - 28 * s)]
        tone = _wood(p, rnd.uniform(0.9, 1.14))
        lay.poly(pl, tone, INK, 1.6)
        lay.clipped(pl, lambda l, pl=pl, tone=tone: _grain(l, pl[0][0], pl[1][0], pl[2][1], pl[0][1], shade(tone, 0.76), rnd, 7))
        # the end grain: rings on the cut face
        ex = x + ln + off + 7 * s
        lay.ellipse(ex, y1 - 14 * s, 9 * s, 13 * s, light(tone, 0.2), INK, 1.0)
        lay.ellipse(ex, y1 - 14 * s, 4 * s, 7 * s, shade(tone, 0.8), None, 0)
    # the saw: a steel blade with teeth along its lower edge, a wooden grip
    steel = (176, 182, 192) if p.time == "day" else (104, 110, 122)
    # (🪚 2026-11-29: the blade's toothed edge was 64 units ABOVE the top plank - the saw hung in the air over the wood.
    # Its teeth now sit in the cut of the top plank.)
    top = base - 4 * 30 * s + 60 * s
    if int(round(x)) in NO_SAW_AT:
        # 🤲 somebody is sawing these planks in this scene: the saw is in their hand, drawn by the renderer in every
        # frame (render2d.Renderer.draw_saw) - only the planks and the sawdust are painted into the place
        for _ in range(26):
            lay.ellipse(x + rnd.uniform(-240, 240) * s, base + rnd.uniform(-2, 16) * s, rnd.uniform(4, 9) * s, 3 * s, light(wd, 0.3), None, 0)
        return
    bx0, bx1 = x - 150 * s, x + 110 * s
    blade = [(bx0, top - 92 * s), (bx1, top - 150 * s), (bx1, top - 60 * s), (bx0, top - 64 * s)]
    lay.poly(blade, steel, INK, 1.4)
    n = 22
    for k in range(n):
        tx = bx0 + (bx1 - bx0) * k / n
        ty = top - 64 * s + (4 * s) * k / n
        lay.poly([(tx, ty), (tx + (bx1 - bx0) / n, ty), (tx + (bx1 - bx0) / n * 0.5, ty + 12 * s)], steel, INK, 0.8)
    lay.line([(bx0 + 10 * s, top - 86 * s), (bx1 - 10 * s, top - 138 * s)], rgba(light(steel, 0.5), 200), max(1.0, 3 * s))
    grip = catmull([(bx1 - 4 * s, top - 160 * s), (bx1 + 70 * s, top - 150 * s), (bx1 + 84 * s, top - 96 * s), (bx1 + 60 * s, top - 52 * s), (bx1 - 4 * s, top - 54 * s)], True, 6)
    lay.poly(grip, shade(wd, 0.7), INK, 1.6)
    lay.ellipse(bx1 + 38 * s, top - 104 * s, 20 * s, 30 * s, rgba((0, 0, 0, 0)) if False else shade(wd, 0.42), INK, 1.0)
    for _ in range(26):
        lay.ellipse(x + rnd.uniform(-240, 240) * s, base + rnd.uniform(-2, 16) * s, rnd.uniform(4, 9) * s, 3 * s, light(wd, 0.3), None, 0)


def wheel(p, lay, x, base, s, seed):
    """a wooden wheel for the cart, standing on its rim"""
    r = 96 * s
    _shadow(lay, x, base, r * 1.1, s)
    _spoked_wheel(lay, x, base - r, r, s, _wood(p))


def pencil(p, lay, x, base, s, seed):
    """a pencil lying on a sheet of paper (drawn large: it is what the story looks for)"""
    paper = (244, 240, 226) if p.time == "day" else (150, 148, 140)
    _shadow(lay, x, base, 170 * s, s)
    sheet = [(x - 160 * s, base - 2 * s), (x + 130 * s, base - 2 * s), (x + 170 * s, base - 40 * s), (x - 120 * s, base - 40 * s)]
    lay.poly(sheet, paper, INK, 1.2)
    for k in range(3):
        yy = base - (12 + k * 9) * s
        lay.line([(x - 120 * s + k * 10 * s, yy), (x + 60 * s, yy)], rgba((120, 130, 150), 150), 1.4)
    yellow = (240, 190, 50) if p.time == "day" else (160, 130, 50)
    a = -0.16
    x0, y0 = x - 130 * s, base - 30 * s
    c, sn = math.cos(a), math.sin(a)
    def pt(d, o):
        return (x0 + c * d - sn * o, y0 + sn * d + c * o)
    L, W = 250 * s, 13 * s
    lay.poly([pt(0, -W), pt(L, -W), pt(L, W), pt(0, W)], yellow, INK, 1.4)
    lay.line([pt(0, -W * 0.3), pt(L, -W * 0.3)], rgba(light(yellow, 0.45), 220), max(1.0, 3 * s))
    lay.poly([pt(-26 * s, -W), pt(0, -W), pt(0, W), pt(-26 * s, W)], (226, 120, 130), INK, 1.2)          # the rubber
    lay.poly([pt(-6 * s, -W), pt(0, -W), pt(0, W), pt(-6 * s, W)], (170, 174, 184), None, 0)             # its metal band
    lay.poly([pt(L, -W), pt(L + 44 * s, 0), pt(L, W)], (232, 200, 150), INK, 1.2)                        # the sharpened wood
    lay.poly([pt(L + 30 * s, -W * 0.32), pt(L + 44 * s, 0), pt(L + 30 * s, W * 0.32)], (40, 40, 44), None, 0)   # the lead


def thread(p, lay, x, base, s, seed):
    """a wooden reel wound with white thread, a loose end curling away over the ground"""
    wood = _wood(p)
    yarn = (238, 232, 214) if p.time == "day" else (156, 152, 140)
    _shadow(lay, x, base, 90 * s, s)
    w, h = 62 * s, 120 * s
    lay.ellipse(x, base - 6 * s, w * 1.2, 14 * s, shade(wood, 0.8), INK, 1.4)
    body = [(x - w, base - 14 * s), (x + w, base - 14 * s), (x + w, base - h), (x - w, base - h)]
    lay.poly(body, yarn, INK, 1.4)
    lay.clipped(body, lambda l: [l.line([(x - w, base - 14 * s - k * 7 * s), (x + w, base - 20 * s - k * 7 * s)], rgba(shade(yarn, 0.74), 200), max(1.0, 1.8 * s)) for k in range(16)])
    lay.ellipse(x, base - h, w * 1.2, 14 * s, light(wood, 0.1), INK, 1.4)
    lay.ellipse(x, base - h, w * 0.3, 5 * s, shade(wood, 0.5), None, 0)
    end = catmull([(x + w, base - 40 * s), (x + w + 60 * s, base - 30 * s), (x + w + 110 * s, base - 6 * s), (x + w + 170 * s, base - 16 * s), (x + w + 220 * s, base)], False, 8)
    lay.line(end, rgba(yarn), max(1.0, 3 * s))

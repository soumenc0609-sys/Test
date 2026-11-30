"""
🐟 Fishes of the rivers and ponds of Bengal (2026-11-23, the user: "search … all the animals birds fishes real
picture … so that it can draw perfect images"). Laid out against photographs; nothing of the photographs is in here.

  rohu   (রুই)     the long carp: dark olive back, silvery sides, large scales, reddish fins, a small blunt head
  catla  (কাতলা)   deep-bodied and grey with a very big head and a wide mouth turned upward
  hilsa  (ইলিশ)    bright silver, flat-sided and deep, a blue-green back, a pointed head, the tail deeply forked
  punti  (পুঁটি)   a small silver barb with a black spot before the tail and orange fins
  fish   (মাছ)     any fish: a small river carp

Every fish has its body in that fish's outline, the gill cover, the eye and mouth, rows of scales, the fins in
their places (back, breast, belly, vent) and the forked tail. Swimming, a wave runs down the body to the tail and
the fins work; lying out of the water it flaps now and then.

Stage units; the fish is drawn round its middle (it has no feet on the ground), facing right. water_y() finds the
water of a painted place so that a fish is shown in the river / pond and not on the bank.
"""
import math
import zlib

from draw import INK, Canvas, catmull, light, mix, rgba, shade

OW = 2.4

#   L length, D greatest half-depth, head = share of the length, profile = where the body is deepest (0 snout .. 1 tail)
SPEC = {
    "rohu": dict(L=430, D=60, head=0.2, deep=0.36, fork=0.5, mouth=0.0, scale=20,
                 back=(92, 100, 84), side=(196, 198, 190), belly=(236, 234, 226), fin=(196, 96, 76), eye=(232, 196, 110)),
    "catla": dict(L=470, D=88, head=0.3, deep=0.34, fork=0.45, mouth=-0.5, scale=24,
                  back=(84, 90, 96), side=(176, 182, 188), belly=(232, 232, 228), fin=(86, 86, 92), eye=(226, 214, 190)),
    "hilsa": dict(L=340, D=63, head=0.22, deep=0.42, fork=0.85, mouth=-0.15, scale=11,
                  back=(72, 122, 140), side=(222, 228, 232), belly=(246, 246, 244), fin=(170, 180, 186), eye=(236, 236, 230)),
    "punti": dict(L=170, D=33, head=0.24, deep=0.4, fork=0.55, mouth=0.0, scale=10,
                  back=(120, 132, 110), side=(216, 220, 214), belly=(244, 242, 236), fin=(232, 140, 60), eye=(240, 220, 150), spot=True),
    "fish": dict(L=300, D=49, head=0.22, deep=0.38, fork=0.55, mouth=0.0, scale=15,
                 back=(104, 116, 96), side=(204, 208, 198), belly=(240, 238, 230), fin=(206, 120, 80), eye=(236, 206, 120)),
}
ALIASES = {"rui": "rohu", "ilish": "hilsa", "katla": "catla", "carp": "rohu", "barb": "punti"}


def handles(base):
    return base in SPEC or base in ALIASES


def _hex(top, default):
    try:
        t = top.lstrip("#")
        return tuple(int(t[i:i + 2], 16) for i in (0, 2, 4))
    except Exception:
        return default


def setup(a):
    kind = a.base if a.base in SPEC else ALIASES[a.base]
    sp = dict(SPEC[kind])
    top = a.spec.get("top") or ""
    if top:
        c = _hex(top, sp["back"])
        sp.update(back=shade(c, 0.7), side=c, belly=light(c, 0.45))
    a.fishk, a.fishs = kind, sp
    a.size = sp["L"] / 600.0
    a.height = sp["L"] * 0.9           # (the room the stage and the asset pictures give it: its whole length)
    a.width = sp["L"] * 1.15
    a._fcache = {}


def _render(a, wave, flap, out):
    """wave 0..1: where the swimming wave is; flap: the breast fin; out: lying on its side out of the water"""
    sp = a.fishs
    L, D = sp["L"], sp["D"]
    c = Canvas((-L * 0.9, -D * 2.8, L * 0.72, D * 2.8), a.ppu, 3)
    amp = D * (0.42 if not out else 0.2)
    ph = 2 * math.pi * wave

    def mid(u):
        """the middle line of the body at u (0 snout .. 1 the root of the tail): the wave grows toward the tail"""
        return (L * (0.5 - u), amp * (u ** 1.8) * math.sin(ph - 3.2 * u))

    def half(u):
        """half the depth of the body at u"""
        dk = sp["deep"]
        if u < dk:
            v = u / dk
            return D * (0.22 + 0.78 * math.sin(math.pi * 0.5 * v) ** 0.75)
        v = (u - dk) / (1.0 - dk)
        return D * (1.0 - 0.8 * v ** 1.25)

    def at(u, s):
        """a point of the body: u along it, s across it (-1 back .. +1 belly)"""
        x, y = mid(u)
        x2, y2 = mid(min(1.0, u + 0.02))
        x1, y1 = mid(max(0.0, u - 0.02))
        dx, dy = x2 - x1, y2 - y1
        ln = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / ln, dx / ln                # (across the body, pointing down when it swims level to the right)
        if ny < 0:
            nx, ny = -nx, -ny
        h = half(u) * (0.92 if s < 0 else 1.0)
        return (x + nx * s * h, y + ny * s * h)

    n = 30
    top = [at(i / n, -1.0) for i in range(n + 1)]
    bot = [at(i / n, 1.0) for i in range(n + 1)]
    snout = at(0.0, 0.0)
    snout = (snout[0] + D * 0.16, snout[1] + sp["mouth"] * D * 0.16)
    body = [snout] + top[1:] + bot[1:][::-1]
    body = catmull(body[::2], True, 4)
    fin = sp["fin"]

    def finpoly(pts, col, rays=5):
        p = catmull(pts, True, 5)
        c.poly(p, col, INK, OW * 0.8)

        def lines(l):
            a0, a1 = pts[0], pts[-1]
            for k in range(1, rays + 1):
                v = k / (rays + 1.0)
                b = (a0[0] + (a1[0] - a0[0]) * v, a0[1] + (a1[1] - a0[1]) * v)
                tip = pts[len(pts) // 2]
                far = pts[max(1, min(len(pts) - 2, int(1 + v * (len(pts) - 2))))]
                l.line([b, ((far[0] * 0.8 + tip[0] * 0.2), (far[1] * 0.8 + tip[1] * 0.2))], rgba(shade(col, 0.66), 190), 1.1)
        c.clipped(p, lines)

    # ---- the tail fin: two lobes, swinging with the end of the wave
    r0, r1 = at(1.0, -1.0), at(1.0, 1.0)
    rm = mid(1.0)
    rprev = mid(0.9)
    tx, ty = rm[0] - rprev[0], rm[1] - rprev[1]
    tl = math.hypot(tx, ty) or 1.0
    tx, ty = tx / tl, ty / tl
    swing = 0.55 * math.sin(ph - 3.6) * (1.0 if not out else 0.4)
    tx, ty = tx * math.cos(swing) - ty * math.sin(swing), tx * math.sin(swing) + ty * math.cos(swing)
    px, py = -ty, tx
    if py < 0:
        px, py = -px, -py
    TL = L * 0.24
    fork = sp["fork"]
    spread = D * 1.25
    tail = [r0, (rm[0] + tx * TL * 0.5 - px * spread * 0.62, rm[1] + ty * TL * 0.5 - py * spread * 0.62),
            (rm[0] + tx * TL - px * spread, rm[1] + ty * TL - py * spread),
            (rm[0] + tx * TL * (1.0 - fork * 0.62) - px * spread * 0.3, rm[1] + ty * TL * (1.0 - fork * 0.62) - py * spread * 0.3),
            (rm[0] + tx * TL * (1.0 - fork), rm[1] + ty * TL * (1.0 - fork)),
            (rm[0] + tx * TL * (1.0 - fork * 0.62) + px * spread * 0.3, rm[1] + ty * TL * (1.0 - fork * 0.62) + py * spread * 0.3),
            (rm[0] + tx * TL + px * spread, rm[1] + ty * TL + py * spread),
            (rm[0] + tx * TL * 0.5 + px * spread * 0.62, rm[1] + ty * TL * 0.5 + py * spread * 0.62), r1]
    tp = catmull(tail, True, 6)
    c.poly(tp, fin, INK, OW * 0.85)

    def rays(l):
        for k in range(11):
            v = (k - 5) / 5.0
            l.line([rm, (rm[0] + tx * TL * 1.1 + px * spread * v, rm[1] + ty * TL * 1.1 + py * spread * v)], rgba(shade(fin, 0.64), 190), 1.1)
    c.clipped(tp, rays)
    # ---- the back fin, the vent fin and the belly fin (behind the body's outline)
    d0, d1 = (0.36, 0.56) if a.fishk != "hilsa" else (0.38, 0.52)
    hgt = D * (0.62 if a.fishk in ("rohu", "catla", "fish") else 0.46)
    a0, a1 = at(d0, -0.9), at(d1, -0.9)
    finpoly([a0, (a0[0] - L * 0.02, a0[1] - hgt), (a0[0] - L * 0.08, a0[1] - hgt * 0.92), ((a0[0] + a1[0]) / 2 - L * 0.04, a0[1] - hgt * 0.5), a1], fin, 6)
    v0, v1 = at(0.7, 0.9), at(0.82, 0.9)
    finpoly([v0, (v0[0] - L * 0.02, v0[1] + D * 0.5), (v0[0] - L * 0.08, v0[1] + D * 0.44), v1], fin, 4)
    b0, b1 = at(0.45, 0.92), at(0.53, 0.92)
    finpoly([b0, (b0[0] - L * 0.03, b0[1] + D * 0.5), (b0[0] - L * 0.1, b0[1] + D * 0.42), b1], shade(fin, 0.9), 4)
    # ---- the body
    c.poly(body, sp["side"], INK, OW)
    hd = sp["head"]

    def paint(l):
        # dark along the back, shading down into the silver sides; the belly pale
        bk = [at(i / n, -1.3) for i in range(n + 1)] + [at(i / n, -0.42) for i in range(n, -1, -1)]
        l.poly(bk, sp["back"], None, 0)
        mdl = [at(i / n, -0.5) for i in range(n + 1)] + [at(i / n, -0.12) for i in range(n, -1, -1)]
        l.poly(mdl, rgba(mix(sp["back"], sp["side"], 0.55), 255), None, 0)
        bl = [at(i / n, 0.5) for i in range(n + 1)] + [at(i / n, 1.3) for i in range(n, -1, -1)]
        l.poly(bl, sp["belly"], None, 0)
        # the scales: rows of small arcs, each row set half a scale off the last
        s = sp["scale"]
        rows = max(4, int(2 * D / s))
        ink = rgba(shade(sp["side"], 0.62), 150)
        for r in range(rows + 1):
            sv = -0.92 + 1.84 * r / rows
            cols = int(L * (1.0 - hd) / s)
            for k in range(cols):
                u = hd + 0.012 + (k + 0.5 * (r % 2)) * s / L
                if u > 0.97:
                    continue
                p0, p1, p2 = at(u, sv - 0.9 / rows), at(u + 0.4 * s / L, sv), at(u, sv + 0.9 / rows)
                l.line(catmull([p0, p1, p2], False, 3), ink if sv > -0.42 else rgba(shade(sp["back"], 0.7), 170), 1.0)
        # the lateral line
        l.line([at(hd + i * (0.97 - hd) / 16, -0.02 + 0.06 * math.sin(i * 0.2)) for i in range(17)], rgba(shade(sp["side"], 0.55), 150), 1.4)
        if a.fishk == "hilsa":
            for k in range(5):                               # the row of dusky blotches on a hilsa's shoulder
                p = at(hd + 0.06 + k * 0.09, -0.3)
                l.circle(p[0], p[1], D * (0.09 - 0.012 * k), rgba(shade(sp["back"], 0.7), 150), None, 0)
        if sp.get("spot"):
            p = at(0.86, 0.0)
            l.circle(p[0], p[1], D * 0.2, (26, 26, 30), None, 0)
        # the head: smooth (no scales), a little darker above
        edge = [at(hd * (1.12 - 0.2 * s2 * s2), s2) for s2 in (-1.2, -0.8, -0.4, 0.0, 0.4, 0.8, 1.2)]       # (along the gill cover)
        head = [(snout[0] + 40, snout[1] - D * 2)] + [at(hd * 0.9 * i / 8.0, -1.4) for i in range(9)] + edge +             [at(hd * 0.9 * i / 8.0, 1.4) for i in range(8, -1, -1)] + [(snout[0] + 40, snout[1] + D * 2)]
        l.poly(head, mix(sp["side"], sp["back"], 0.14), None, 0)
        crown = [(snout[0] + 40, snout[1] - D * 2)] + [at(hd * i / 8.0, -1.4) for i in range(9)] + [at(hd * i / 8.0, -0.42) for i in range(8, -1, -1)]
        l.poly(crown, mix(sp["back"], sp["side"], 0.25), None, 0)
    c.clipped(body, paint)
    # ---- the gill cover, the eye, the mouth
    gill = catmull([at(hd * 0.98, -0.78), at(hd * 1.12, -0.3), at(hd * 1.1, 0.3), at(hd * 0.9, 0.8)], False, 6)
    c.line(gill, rgba(shade(sp["side"], 0.45)), 2.0)
    c.line(catmull([at(hd * 0.74, -0.5), at(hd * 0.84, 0.0), at(hd * 0.74, 0.6)], False, 5), rgba(shade(sp["side"], 0.6), 180), 1.3)
    e = at(hd * (0.42 if a.fishk != "catla" else 0.36), -0.34 if a.fishk != "catla" else -0.2)
    er = D * (0.15 if a.fishk != "punti" else 0.2)
    c.circle(e[0], e[1], er, sp["eye"], INK, 1.2)
    c.circle(e[0] + er * 0.08, e[1], er * 0.55, (14, 12, 12), None, 0)
    c.circle(e[0] - er * 0.2, e[1] - er * 0.26, er * 0.2, (255, 255, 255), None, 0)
    m0 = (snout[0] - 2, snout[1] + D * 0.03)
    m1 = at(hd * 0.3, 0.3 + sp["mouth"] * 0.5)
    c.line(catmull([m0, ((m0[0] + m1[0]) / 2, (m0[1] + m1[1]) / 2 + D * 0.03), m1], False, 5), INK, 1.7)
    if a.fishk in ("rohu", "fish"):
        c.line([(snout[0] - 4, snout[1] + D * 0.1), (snout[0] + 4, snout[1] + D * 0.3)], rgba(shade(sp["side"], 0.5)), 1.4)     # the small barbel
    # ---- the breast fin over the body, fanning as it swims
    p0 = at(hd * 1.14, 0.42)
    g = 0.5 + 0.5 * flap
    finpoly([p0, (p0[0] - L * 0.1, p0[1] + D * (0.1 + 0.5 * g)), (p0[0] - L * 0.15, p0[1] + D * (0.3 + 0.35 * g)), (p0[0] - L * 0.05, p0[1] + D * 0.06)],
            light(fin, 0.12), 4)
    img = c.result()
    if not out:
        img = _under_water(img)
    return img.convert("RGBa"), c.origin_px(0, 0), a.ppu


def _under_water(img):
    """seen through the water: the colours cooled toward the water's blue, the back near the surface clear, the belly
    fading into the depth; two ripples where its back breaks the surface"""
    from PIL import Image, ImageDraw
    box = img.getbbox()
    if not box:
        return img
    w, h = img.size
    tint = Image.new("RGBA", img.size, (70, 122, 160, 255))
    cool = Image.blend(img.convert("RGBA"), tint, 0.22)
    grad = Image.new("L", (1, h), 255)
    y0, y1 = box[1], box[3]
    for y in range(h):
        v = (y - y0) / max(1.0, (y1 - y0))
        grad.putpixel((0, y), int(255 * (1.0 if v < 0.3 else max(0.34, 1.0 - (v - 0.3) * 1.05))))
    from PIL import ImageChops
    alpha = ImageChops.multiply(img.getchannel("A"), grad.resize((w, h)))
    cool.putalpha(alpha)
    d = ImageDraw.Draw(cool)
    cx = (box[0] + box[2]) // 2
    yy = y0 + int((y1 - y0) * 0.2)
    for k, half in enumerate((int((box[2] - box[0]) * 0.34), int((box[2] - box[0]) * 0.2))):
        d.arc([cx - half, yy - 5 + k * 9, cx + half, yy + 7 + k * 9], 200, 340, fill=(232, 244, 250, 200 - 60 * k), width=max(1, h // 160))
    return cool


def frame(a, t, moving, talking, mouth, dist, action, in_water=True):
    """(picture, the pixel of the fish's middle, pixels per unit)"""
    seed = zlib.crc32(str(a.spec.get("name") or a.base).encode("utf-8")) % 13
    if not in_water:
        # out of the water: lying still, a flap of the tail now and then
        cyc = (t + seed) % 3.4
        wave = int(((t * 3.0) % 1.0) * 8) / 8.0 if cyc < 0.9 else 0.0
        key = ("out", wave)
        flap = 0.0
    else:
        rate = 2.4 if moving else 0.9
        wave = int(((t * rate + seed * 0.1) % 1.0) * 14) / 14.0
        flap = int((0.5 + 0.5 * math.sin(t * 5.0)) * 3) / 3.0
        key = ("swim", wave, flap)
    got = a._fcache.get(key)
    if got is None:
        if len(a._fcache) > 80:
            a._fcache.clear()
        got = _render(a, wave, flap, not in_water)
        a._fcache[key] = got
    return got


# ------------------------------------------------------------------------------------------------ where the water is
def water_y(bg, x):
    """the world height (y) of the water of a painted place under stage position x - a little below its far edge, where
    a fish shows well - or None when the place has no water there"""
    w = bg.get("water") if isinstance(bg, dict) else None
    mask = bg.get("water_mask") if isinstance(bg, dict) else None
    if not w or mask is None:
        return None
    cache = bg.setdefault("_fish_y", {})
    kx = int(round(x / 60.0))
    if kx in cache:
        return cache[kx]
    ppu, X0, Y0 = bg["ppu"], bg["x0"], bg["y0"]
    px = int((x - X0) * ppu)
    W = mask.width
    px = px % (2 * W)
    if px >= W:
        px = 2 * W - 1 - px
    y0 = int(w["y0"])                      # (the mask is the strip of the picture between the water's top and bottom)
    out = None
    try:
        col = mask.crop((px, 0, px + 1, mask.height)).tobytes()
        # the longest run of open water in this column
        best, start, run = (0, 0), None, 0
        for i, v in enumerate(col + b"\x00"):
            if v > 128:
                if start is None:
                    start = i
                run += 1
            else:
                if start is not None and run > best[0]:
                    best = (run, start)
                start, run = None, 0
        if best[0] * 1.0 / ppu >= 50:
            out = Y0 + (y0 + best[1] + best[0] * 0.55) / ppu
    except Exception:
        out = None
    cache[kx] = out
    return out

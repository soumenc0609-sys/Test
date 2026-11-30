"""
🪑 Better drawings of everyday objects (2026-11-22, the user: "reverify all the animals, birds, objects … so that it
looks natural"). Each is the studio's own drawing from simple shapes:

  temple   a Bengal village temple: plinth and steps, a terracotta shrine with a cusped arched doorway and panels
           of terracotta tiles, a tall curved ribbed spire (rekha deul), the ribbed disc and the golden kalash on top,
           a saffron flag                                    (it was a cream box with an egg on it)
  boat     a Bengal country boat (nouka): a long hull curving up at both ends, plank lines, the woven bamboo canopy
           (chhoi) in the middle, the boatman's long pole, on a patch of water          (it looked like a straw hat)
  throne   a royal throne (singhasan): steps, a gold frame with a tall arched back of tufted red velvet and a crest,
           armrests ending in lions' heads, carved legs, a footstool           (it was a red blob on a yellow box)
  chair    a wooden chair in three-quarter view: seat with thickness, slatted back, four legs
  bed      a wooden bed: headboard, footboard, thick mattress, coloured bedsheet, pillow
  table    a wooden table with a thick top seen a little from above, an apron with a drawer, four legs
  bench    a long wooden bench with thickness, four legs and a stretcher
                                                      (chair, bed, table and bench were thin flat sticks)

All take (p, lay, x, base, s) like the rest of scenery: p the Painter (p.dim for the night, p.time, p.lights).
"""
import math

from draw import INK, catmull, light, rgba, shade


def _c(p, col):
    return p.dim(col) if hasattr(p, "dim") else col


# ------------------------------------------------------------------------------------------------ temple
def temple(p, lay, x, base, s):
    s *= 0.72                                                # drawn big; the temple prop is already scaled up
    terra = _c(p, (188, 94, 60))
    terra_l = _c(p, (210, 124, 86))
    stone = _c(p, (206, 196, 176))
    gold = _c(p, (232, 184, 72))
    # the plinth: two steps
    for k, (w, h) in enumerate(((360, 44), (320, 44))):
        y0 = base - k * 44 * s
        lay.poly([(x - w * s, y0), (x + w * s, y0), (x + w * s, y0 - h * s), (x - w * s, y0 - h * s)], shade(stone, 0.92 + 0.06 * k), INK, 1.6)
    sb = base - 88 * s                                       # the shrine's floor
    st = sb - 330 * s                                        # its top
    hw = 240 * s
    lay.poly([(x - hw, sb), (x + hw, sb), (x + hw, st), (x - hw, st)], terra, INK, 2.0)
    # the cornice: a curved (Bengal "chala") roof edge over the shrine
    lay.poly(catmull([(x - hw - 30 * s, st + 10 * s), (x, st - 40 * s), (x + hw + 30 * s, st + 10 * s), (x + hw + 30 * s, st + 34 * s),
                      (x, st - 12 * s), (x - hw - 30 * s, st + 34 * s)], True, 8), shade(terra, 0.85), INK, 1.8)
    # terracotta panels: rows of small tiles either side of the door
    for side in (-1, 1):
        for r in range(4):
            for q in range(3):
                cx = x + side * (120 + q * 38) * s
                cy = sb - (60 + r * 62) * s
                lay.poly([(cx - 15 * s, cy - 22 * s), (cx + 15 * s, cy - 22 * s), (cx + 15 * s, cy + 22 * s), (cx - 15 * s, cy + 22 * s)],
                         terra_l, rgba(shade(terra, 0.6)), 1.0)
                lay.circle(cx, cy - 4 * s, 7 * s, shade(terra_l, 0.85), None, 0)
    # the doorway: a cusped arch, dark inside, a lamp glowing within at night
    dw, dh = 78 * s, 230 * s
    door = [(x - dw, sb), (x - dw, sb - dh * 0.7)]
    for k in range(9):
        a = math.pi - k * math.pi / 8
        bump = 1.0 + 0.08 * math.cos(a * 6)
        door.append((x + math.cos(a) * dw * bump, sb - dh * 0.7 - math.sin(a) * dw * 1.1 * bump))
    door += [(x + dw, sb - dh * 0.7), (x + dw, sb)]
    lay.poly(door, (40, 22, 16), INK, 1.8)
    lay.line(door[1:-1], rgba(gold), 3 * s)
    if p.time != "day":
        p.lights.append((x, sb - 60 * s, (255, 190, 90), 260 * s))
        lay.ellipse(x, sb - 40 * s, 10 * s, 16 * s, (255, 210, 120), None, 0)
    # the spire: curved sides, ribbed in tiers, a lighter central band
    top = st - 640 * s
    spire = catmull([(x - 190 * s, st - 20 * s), (x - 185 * s, st - 260 * s), (x - 140 * s, st - 480 * s), (x - 60 * s, top + 10 * s),
                     (x + 60 * s, top + 10 * s), (x + 140 * s, st - 480 * s), (x + 185 * s, st - 260 * s), (x + 190 * s, st - 20 * s)], True, 10)
    lay.poly(spire, terra, INK, 2.2)

    def ribs(l):
        l.poly([(x - 50 * s, st), (x + 50 * s, st), (x + 26 * s, top), (x - 26 * s, top)], terra_l, None, 0)
        for k in range(1, 11):
            yy = st - 20 * s - k * 58 * s
            l.line([(x - 220 * s, yy), (x + 220 * s, yy)], rgba(shade(terra, 0.6)), max(1.0, 2.2 * s))
            l.line([(x - 220 * s, yy + 6 * s), (x + 220 * s, yy + 6 * s)], rgba(light(terra, 0.25), 140), max(1.0, 1.2 * s))
        l.poly([(x + 60 * s, st), (x + 240 * s, st), (x + 240 * s, top), (x + 50 * s, top)], rgba(shade(terra, 0.7), 90), None, 0)
    lay.clipped(spire, ribs)
    # the ribbed disc (amalaka), the golden kalash and the flag
    lay.ellipse(x, top - 6 * s, 82 * s, 26 * s, shade(terra, 0.9), INK, 1.8)
    for k in range(-3, 4):
        lay.line([(x + k * 22 * s, top - 26 * s), (x + k * 24 * s, top + 14 * s)], rgba(shade(terra, 0.6)), 1.2)
    kal = catmull([(x - 14 * s, top - 30 * s), (x - 36 * s, top - 62 * s), (x - 18 * s, top - 92 * s), (x - 8 * s, top - 104 * s),
                   (x + 8 * s, top - 104 * s), (x + 18 * s, top - 92 * s), (x + 36 * s, top - 62 * s), (x + 14 * s, top - 30 * s)], True, 6)
    lay.poly(kal, gold, INK, 1.6)
    lay.line([(x, top - 104 * s), (x, top - 300 * s)], rgba((90, 70, 50)), max(1.0, 4 * s))
    lay.poly(catmull([(x, top - 300 * s), (x + 130 * s, top - 268 * s), (x + 100 * s, top - 250 * s), (x, top - 232 * s)], True, 5),
             _c(p, (240, 120, 30)), INK, 1.4)


# ------------------------------------------------------------------------------------------------ boat
def boat(p, lay, x, base, s):
    wood = _c(p, (128, 82, 48))
    wood_d = shade(wood, 0.7)
    bamboo = _c(p, (196, 160, 96))
    water = _c(p, (74, 136, 170))
    # a patch of water it floats on, with ripples
    lay.ellipse(x, base - 4 * s, 640 * s, 60 * s, rgba(water, 200), None, 0)
    for k in range(6):
        wx = x - 520 * s + k * 200 * s
        lay.line(catmull([(wx, base + 18 * s), (wx + 50 * s, base + 10 * s), (wx + 100 * s, base + 18 * s)], False, 5),
                 rgba(light(water, 0.45), 180), max(1.0, 2 * s))
    # the hull: long, low in the middle, both ends sweeping up to a point
    hull = catmull([(x - 480 * s, base - 200 * s), (x - 400 * s, base - 70 * s), (x - 260 * s, base - 8 * s), (x + 260 * s, base - 8 * s),
                    (x + 410 * s, base - 80 * s), (x + 500 * s, base - 220 * s),
                    (x + 430 * s, base - 150 * s), (x + 300 * s, base - 100 * s), (x - 300 * s, base - 96 * s), (x - 420 * s, base - 140 * s)], True, 10)
    lay.poly(hull, wood, INK, 2.2)

    def planks(l):
        for k in range(1, 4):
            f = k / 4.0
            l.line(catmull([(x - 470 * s, base - 196 * s + f * 120 * s), (x - 300 * s, base - 96 * s + f * 84 * s),
                            (x + 300 * s, base - 100 * s + f * 88 * s), (x + 490 * s, base - 214 * s + f * 130 * s)], False, 8),
                   rgba(shade(wood, 0.62)), max(1.0, 1.8 * s))
        l.poly([(x - 600 * s, base - 30 * s), (x + 600 * s, base - 30 * s), (x + 600 * s, base + 20 * s), (x - 600 * s, base + 20 * s)],
               rgba(wood_d, 140), None, 0)
    lay.clipped(hull, planks)
    # the dark inside of the boat seen over the near side
    lay.poly(catmull([(x - 420 * s, base - 140 * s), (x - 300 * s, base - 96 * s), (x + 300 * s, base - 100 * s), (x + 430 * s, base - 150 * s),
                      (x + 300 * s, base - 116 * s), (x - 300 * s, base - 112 * s)], True, 8), shade(wood, 0.45), INK, 1.2)
    # the canopy (chhoi): a woven bamboo half-cylinder, its open end dark
    cx0, cx1, cy = x - 170 * s, x + 190 * s, base - 104 * s
    hood = catmull([(cx0, cy), (cx0 + 10 * s, cy - 90 * s), (x + 10 * s, cy - 130 * s), (cx1 - 10 * s, cy - 90 * s), (cx1, cy)], False, 10)
    lay.poly(hood + [(cx1, cy), (cx0, cy)], bamboo, INK, 2.0)

    def weave(l):
        for k in range(-10, 11):
            l.line([(x + k * 20 * s, cy - 200 * s), (x + k * 20 * s + 40 * s, cy)], rgba(shade(bamboo, 0.75)), 1.0)
            l.line([(x + k * 20 * s, cy - 200 * s), (x + k * 20 * s - 40 * s, cy)], rgba(shade(bamboo, 0.85)), 1.0)
        for k in range(1, 5):
            l.line(catmull([(cx0, cy - k * 30 * s), (x + 10 * s, cy - 170 * s + k * 4 * s), (cx1, cy - k * 30 * s)], False, 8),
                   rgba(shade(bamboo, 0.6)), max(1.0, 2 * s))
    lay.clipped(hood + [(cx1, cy), (cx0, cy)], weave)
    lay.poly(catmull([(cx1 - 6 * s, cy), (cx1 - 16 * s, cy - 76 * s), (cx1 - 56 * s, cy - 104 * s), (cx1 - 40 * s, cy - 30 * s)], True, 6),
             (36, 28, 22), None, 0)
    # the boatman's long bamboo pole (lagi) leaning into the water at the stern
    lay.line([(x - 380 * s, base - 520 * s), (x - 470 * s, base + 30 * s)], INK, max(2.0, 9 * s))
    lay.line([(x - 380 * s, base - 520 * s), (x - 470 * s, base + 30 * s)], rgba(bamboo), max(1.5, 6 * s))


# ------------------------------------------------------------------------------------------------ throne
def throne(p, lay, x, base, s):
    gold = _c(p, (228, 182, 72))
    gold_d = shade(gold, 0.72)
    red = _c(p, (168, 28, 44))
    # the steps
    for k, w in enumerate((420, 380)):
        y0 = base - k * 40 * s
        lay.poly([(x - w * s, y0), (x + w * s, y0), (x + w * s, y0 - 40 * s), (x - w * s, y0 - 40 * s)], red if k == 1 else gold_d, INK, 1.6)
    fl = base - 80 * s
    # the tall arched back: a gold frame, red tufted velvet inside, a crest on top
    back = catmull([(x - 230 * s, fl - 300 * s), (x - 240 * s, fl - 720 * s), (x - 150 * s, fl - 900 * s), (x, fl - 950 * s),
                    (x + 150 * s, fl - 900 * s), (x + 240 * s, fl - 720 * s), (x + 230 * s, fl - 300 * s)], True, 10)
    lay.poly(back, gold, INK, 2.2)
    inner = catmull([(x - 175 * s, fl - 320 * s), (x - 185 * s, fl - 700 * s), (x - 110 * s, fl - 850 * s), (x, fl - 885 * s),
                     (x + 110 * s, fl - 850 * s), (x + 185 * s, fl - 700 * s), (x + 175 * s, fl - 320 * s)], True, 10)
    lay.poly(inner, red, INK, 1.6)

    def tufts(l):
        for r in range(8):
            for q in range(-4, 5):
                cx = x + q * 46 * s + (23 * s if r % 2 else 0)
                cy = fl - 360 * s - r * 66 * s
                l.line([(cx, cy - 33 * s), (cx + 23 * s, cy), (cx, cy + 33 * s), (cx - 23 * s, cy), (cx, cy - 33 * s)], rgba(shade(red, 0.62)), 1.2)
                l.circle(cx, cy, 4 * s, gold, None, 0)
        l.ellipse(x - 60 * s, fl - 720 * s, 70 * s, 160 * s, rgba(light(red, 0.25), 90), None, 0)
    lay.clipped(inner, tufts)
    crest = catmull([(x - 90 * s, fl - 930 * s), (x - 60 * s, fl - 1010 * s), (x - 30 * s, fl - 970 * s), (x, fl - 1060 * s),
                     (x + 30 * s, fl - 970 * s), (x + 60 * s, fl - 1010 * s), (x + 90 * s, fl - 930 * s)], True, 6)
    lay.poly(crest, gold, INK, 1.6)
    lay.circle(x, fl - 990 * s, 16 * s, _c(p, (40, 140, 90)), INK, 1.2)            # a jewel
    # the seat: a gold box, a red cushion on it
    lay.poly([(x - 260 * s, fl), (x + 260 * s, fl), (x + 260 * s, fl - 250 * s), (x - 260 * s, fl - 250 * s)], gold, INK, 2.0)
    for k in range(3):
        lay.line([(x - 240 * s, fl - (60 + k * 60) * s), (x + 240 * s, fl - (60 + k * 60) * s)], rgba(gold_d), 1.4)
    lay.poly(catmull([(x - 250 * s, fl - 250 * s), (x - 240 * s, fl - 310 * s), (x + 240 * s, fl - 310 * s), (x + 250 * s, fl - 250 * s)], True, 6),
             red, INK, 1.8)
    # the armrests ending in lions' heads
    for side in (-1, 1):
        ax = x + side * 300 * s
        lay.poly(catmull([(x + side * 230 * s, fl - 500 * s), (ax + side * 20 * s, fl - 470 * s), (ax + side * 50 * s, fl - 330 * s),
                          (ax + side * 40 * s, fl - 250 * s), (x + side * 240 * s, fl - 250 * s)], True, 6), gold, INK, 1.8)
        hx, hy = ax + side * 50 * s, fl - 400 * s
        for k in range(10):                                           # the mane
            a = k / 10 * 2 * math.pi
            lay.circle(hx + math.cos(a) * 34 * s, hy + math.sin(a) * 34 * s, 16 * s, gold_d, INK, 1.0)
        lay.circle(hx, hy, 32 * s, gold, INK, 1.4)
        lay.circle(hx - 10 * s, hy - 6 * s, 4 * s, INK, None, 0)
        lay.circle(hx + 10 * s, hy - 6 * s, 4 * s, INK, None, 0)
        lay.ellipse(hx, hy + 12 * s, 12 * s, 8 * s, shade(gold, 0.6), None, 0)
    # carved legs and the footstool
    for side in (-1, 1):
        lx = x + side * 220 * s
        lay.poly(catmull([(lx - 22 * s, fl), (lx - 34 * s, fl + 20 * s), (lx - 16 * s, fl + 50 * s), (lx + 16 * s, fl + 50 * s),
                          (lx + 34 * s, fl + 20 * s), (lx + 22 * s, fl)], True, 5), gold_d, INK, 1.2)
    lay.poly(catmull([(x - 120 * s, base - 10 * s), (x - 110 * s, base - 70 * s), (x + 110 * s, base - 70 * s), (x + 120 * s, base - 10 * s)], True, 6),
             red, INK, 1.6)


# ------------------------------------------------------------------------------------------------ furniture
def _box3(lay, x0, y0, x1, y1, dep, col, w=1.6):
    """a block seen a little from above and from the right: front face, top face, side face"""
    dx, dy = dep * 0.55, -dep * 0.45
    lay.poly([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], col, INK, w)
    lay.poly([(x0, y0), (x0 + dx, y0 + dy), (x1 + dx, y0 + dy), (x1, y0)], light(col, 0.16), INK, w)
    lay.poly([(x1, y0), (x1 + dx, y0 + dy), (x1 + dx, y1 + dy), (x1, y1)], shade(col, 0.78), INK, w)


def chair(p, lay, x, base, s):
    wood = _c(p, (140, 88, 50))
    seat_y = base - 280 * s
    dep = 120 * s
    dx, dy = dep * 0.55, -dep * 0.45
    for lx, k in ((x - 120 * s + dx, 0.75), (x + 120 * s + dx, 0.75)):            # the back legs (behind)
        lay.poly([(lx - 10 * s, base + dy), (lx + 10 * s, base + dy), (lx + 10 * s, seat_y + dy), (lx - 10 * s, seat_y + dy)], shade(wood, k), INK, 1.2)
    # the back: two posts rising from the back legs, three slats, a top rail
    bt = seat_y - 330 * s
    for lx in (x - 120 * s + dx, x + 120 * s + dx):
        lay.poly([(lx - 12 * s, seat_y + dy), (lx + 12 * s, seat_y + dy), (lx + 14 * s, bt + dy), (lx - 10 * s, bt + dy)], shade(wood, 0.9), INK, 1.4)
    for k in (-1, 0, 1):
        sx = x + dx + k * 60 * s
        lay.poly([(sx - 14 * s, seat_y - 20 * s + dy), (sx + 14 * s, seat_y - 20 * s + dy), (sx + 14 * s, bt + 60 * s + dy), (sx - 14 * s, bt + 60 * s + dy)],
                 shade(wood, 0.92), INK, 1.2)
    lay.poly(catmull([(x - 140 * s + dx, bt + 70 * s + dy), (x - 140 * s + dx, bt + 10 * s + dy), (x + dx, bt - 10 * s + dy),
                      (x + 140 * s + dx, bt + 10 * s + dy), (x + 140 * s + dx, bt + 70 * s + dy)], True, 6), wood, INK, 1.6)
    _box3(lay, x - 140 * s, seat_y, x + 140 * s, seat_y + 34 * s, dep, wood)       # the seat
    for lx in (x - 120 * s, x + 120 * s):                                           # the front legs
        lay.poly([(lx - 12 * s, base), (lx + 12 * s, base), (lx + 12 * s, seat_y + 34 * s), (lx - 12 * s, seat_y + 34 * s)], wood, INK, 1.4)
    lay.line([(x - 120 * s, base - 90 * s), (x + 120 * s, base - 90 * s)], INK, max(2.0, 6 * s))       # the stretcher
    lay.line([(x - 120 * s, base - 90 * s), (x + 120 * s, base - 90 * s)], rgba(shade(wood, 0.85)), max(1.0, 3.5 * s))


def table(p, lay, x, base, s):
    wood = _c(p, (134, 84, 48))
    top_y = base - 330 * s
    w, dep = 360 * s, 220 * s
    dx, dy = dep * 0.55, -dep * 0.45
    for lx in (x - w + 30 * s + dx, x + w - 30 * s + dx):                           # the back legs
        lay.poly([(lx - 14 * s, base + dy), (lx + 14 * s, base + dy), (lx + 14 * s, top_y + dy), (lx - 14 * s, top_y + dy)], shade(wood, 0.7), INK, 1.2)
    _box3(lay, x - w, top_y, x + w, top_y + 40 * s, dep, wood, 1.8)               # the thick top
    lay.poly([(x - w + 20 * s, top_y + 40 * s), (x + w - 20 * s, top_y + 40 * s), (x + w - 20 * s, top_y + 110 * s), (x - w + 20 * s, top_y + 110 * s)],
             shade(wood, 0.9), INK, 1.4)                                            # the apron
    lay.poly([(x - 110 * s, top_y + 52 * s), (x + 110 * s, top_y + 52 * s), (x + 110 * s, top_y + 100 * s), (x - 110 * s, top_y + 100 * s)],
             shade(wood, 0.82), INK, 1.2)                                           # the drawer
    lay.circle(x, top_y + 76 * s, 8 * s, _c(p, (220, 180, 80)), INK, 1.0)
    for lx in (x - w + 30 * s, x + w - 30 * s):                                     # the front legs, a little turned
        lay.poly(catmull([(lx - 16 * s, top_y + 110 * s), (lx + 16 * s, top_y + 110 * s), (lx + 12 * s, base - 30 * s), (lx + 16 * s, base - 14 * s),
                          (lx + 12 * s, base), (lx - 12 * s, base), (lx - 16 * s, base - 14 * s), (lx - 12 * s, base - 30 * s)], True, 4), wood, INK, 1.4)


def bench(p, lay, x, base, s):
    wood = _c(p, (140, 92, 52))
    top_y = base - 200 * s
    w, dep = 440 * s, 90 * s
    dx, dy = dep * 0.55, -dep * 0.45
    for lx in (x - w + 40 * s + dx, x + w - 40 * s + dx):
        lay.poly([(lx - 12 * s, base + dy), (lx + 12 * s, base + dy), (lx + 12 * s, top_y + dy), (lx - 12 * s, top_y + dy)], shade(wood, 0.7), INK, 1.2)
    _box3(lay, x - w, top_y, x + w, top_y + 34 * s, dep, wood, 1.6)
    for lx in (x - w + 40 * s, x + w - 40 * s):
        lay.poly([(lx - 14 * s, base), (lx + 14 * s, base), (lx + 14 * s, top_y + 34 * s), (lx - 14 * s, top_y + 34 * s)], wood, INK, 1.4)
    lay.line([(x - w + 40 * s, base - 70 * s), (x + w - 40 * s, base - 70 * s)], INK, max(2.0, 7 * s))
    lay.line([(x - w + 40 * s, base - 70 * s), (x + w - 40 * s, base - 70 * s)], rgba(shade(wood, 0.85)), max(1.0, 4 * s))


def bed(p, lay, x, base, s):
    wood = _c(p, (122, 76, 44))
    sheet = _c(p, (88, 120, 180))
    white = _c(p, (244, 242, 236))
    w = 460 * s
    frame_y = base - 170 * s
    # the headboard (left) and the footboard (right)
    lay.poly(catmull([(x - w - 10 * s, base), (x - w - 10 * s, frame_y - 300 * s), (x - w + 30 * s, frame_y - 360 * s), (x - w + 70 * s, frame_y - 300 * s),
                      (x - w + 70 * s, base)], True, 6), wood, INK, 2.0)
    lay.poly([(x + w - 60 * s, base), (x + w + 10 * s, base), (x + w + 10 * s, frame_y - 120 * s), (x + w - 60 * s, frame_y - 120 * s)], wood, INK, 2.0)
    # the frame and the legs
    lay.poly([(x - w + 60 * s, frame_y), (x + w - 60 * s, frame_y), (x + w - 60 * s, frame_y + 60 * s), (x - w + 60 * s, frame_y + 60 * s)], shade(wood, 0.9), INK, 1.6)
    for lx in (x - w + 100 * s, x + w - 100 * s):
        lay.poly([(lx - 16 * s, base), (lx + 16 * s, base), (lx + 16 * s, frame_y + 60 * s), (lx - 16 * s, frame_y + 60 * s)], shade(wood, 0.85), INK, 1.2)
    # the mattress, the bedsheet hanging over its side, the pillow
    lay.poly([(x - w + 60 * s, frame_y), (x - w + 64 * s, frame_y - 76 * s), (x - w + 80 * s, frame_y - 84 * s), (x + w - 76 * s, frame_y - 84 * s),
              (x + w - 60 * s, frame_y - 76 * s), (x + w - 60 * s, frame_y)], white, INK, 1.6)
    lay.poly([(x - w + 240 * s, frame_y - 86 * s), (x + w - 72 * s, frame_y - 86 * s), (x + w - 58 * s, frame_y - 72 * s), (x + w - 58 * s, frame_y + 36 * s),
              (x + w - 200 * s, frame_y + 42 * s), (x - w + 240 * s, frame_y + 30 * s)], sheet, INK, 1.4)
    for k in range(4):                                                         # the sheet's printed pattern
        lay.circle(x - w + 320 * s + k * 150 * s, frame_y - 20 * s, 14 * s, light(sheet, 0.35), None, 0)
    lay.line([(x - w + 240 * s, frame_y - 84 * s), (x + w - 72 * s, frame_y - 84 * s)], rgba(light(sheet, 0.3)), max(1.0, 3 * s))
    lay.poly(catmull([(x - w + 80 * s, frame_y - 76 * s), (x - w + 90 * s, frame_y - 150 * s), (x - w + 230 * s, frame_y - 160 * s), (x - w + 250 * s, frame_y - 84 * s)], True, 8),
             white, INK, 1.6)
    lay.line(catmull([(x - w + 140 * s, frame_y - 120 * s), (x - w + 170 * s, frame_y - 110 * s), (x - w + 200 * s, frame_y - 122 * s)], False, 5),
             rgba(shade(white, 0.75)), 1.2)

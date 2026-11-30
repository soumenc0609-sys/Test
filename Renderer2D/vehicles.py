"""
🚲 Small vehicles of the 2D story-cartoon style, drawn by code (2026-11-21).

    bicycle - the black roadster of every Indian village and town: two big spoked wheels, a diamond frame, a sprung
              saddle, swept-back handlebars with a bell, a chain guard, a carrier over the back wheel, mudguards,
              standing on its stand
"""
import math

from draw import INK, catmull, light, rgba, shade


def bicycle(p, lay, x, base, s, seed=0, facing=1):
    """a bicycle seen from the side, standing at x on the ground at base (facing=1: the front to the right)"""
    f = facing
    frame = p.dim((34, 36, 40) if seed % 3 else (40, 70, 110))
    metal = p.dim((188, 190, 196))
    tyre = p.dim((26, 26, 28))
    leather = p.dim((86, 52, 32))
    r = 118 * s                                     # wheel radius
    wb = 430 * s                                    # between the wheel centres
    cy = base - r
    rx, fx = x - f * wb / 2, x + f * wb / 2         # rear and front wheel centres
    lay.ellipse(x, base + 6 * s, wb * 0.75, 18 * s, rgba((16, 20, 12), 70 if p.time == "day" else 40), None, 0)

    def wheel(cx):
        lay.circle(cx, cy, r, None, rgba(tyre), max(1.0, 14 * s))                 # the tyre
        lay.circle(cx, cy, r - 9 * s, None, rgba(metal), max(1.0, 3 * s))         # the rim
        for k in range(18):                                                         # spokes
            a = k * math.pi / 9 + (0.08 if k % 2 else 0)
            lay.line([(cx + math.cos(a) * 12 * s, cy + math.sin(a) * 12 * s), (cx + math.cos(a + 0.35) * (r - 10 * s), cy + math.sin(a + 0.35) * (r - 10 * s))],
                     rgba(metal, 200), max(1.0, 1.1 * s))
        lay.circle(cx, cy, 13 * s, metal, INK, 1.0)
    wheel(rx)
    wheel(fx)
    # mudguards over both wheels
    for cx, a0, a1 in ((rx, math.pi * 1.05, math.pi * 1.95), (fx, math.pi * 1.1, math.pi * 1.9)):
        pts = [(cx + math.cos(a) * (r + 12 * s), cy + math.sin(a) * (r + 12 * s)) for a in [a0 + (a1 - a0) * k / 14 for k in range(15)]]
        lay.line(pts, rgba(frame), max(1.0, 7 * s))
    # the frame: seat tube, top tube, down tube, chain and seat stays, the fork
    bb = (x - f * 30 * s, cy + 10 * s)                                              # bottom bracket (pedals)
    seat = (x - f * 70 * s, cy - 190 * s)
    head_top, head_bot = (fx - f * 70 * s, cy - 200 * s), (fx - f * 52 * s, cy - 140 * s)
    w = max(1.0, 11 * s)
    for a, b in ((bb, seat), (seat, head_top), (bb, head_bot), (bb, (rx, cy)), (seat, (rx, cy)), (head_top, head_bot)):
        lay.line([a, b], rgba(frame), w)
    lay.line([head_bot, (fx, cy)], rgba(frame), max(1.0, 9 * s))                    # fork
    # chain guard and chain wheel
    lay.poly(catmull([(bb[0] + f * 40 * s, bb[1] - 26 * s), (rx, cy - 22 * s), (rx, cy + 14 * s), (bb[0] + f * 40 * s, bb[1] + 30 * s)], True, 5),
             p.dim((30, 32, 36)), INK, 1.0)
    lay.circle(bb[0], bb[1], 34 * s, metal, INK, 1.2)
    lay.circle(bb[0], bb[1], 10 * s, shade(metal, 0.7), None, 0)
    # pedals
    for k in (-1, 1):
        px, py = bb[0] + k * 46 * s, bb[1] + k * 40 * s
        lay.line([bb, (px, py)], rgba(metal), max(1.0, 6 * s))
        lay.poly([(px - 26 * s, py - 6 * s), (px + 26 * s, py - 6 * s), (px + 26 * s, py + 6 * s), (px - 26 * s, py + 6 * s)], tyre, None, 0)
    # the sprung saddle on its post
    post = (seat[0] - f * 8 * s, seat[1] - 40 * s)
    lay.line([seat, post], rgba(metal), max(1.0, 7 * s))
    lay.poly(catmull([(post[0] - f * 60 * s, post[1] - 4 * s), (post[0] - f * 40 * s, post[1] - 24 * s), (post[0] + f * 50 * s, post[1] - 18 * s),
                      (post[0] + f * 52 * s, post[1] - 6 * s), (post[0] - f * 50 * s, post[1] + 8 * s)], True, 4), leather, INK, 1.2)
    for k in (-1, 1):
        lay.line([(post[0] + k * 22 * s, post[1] + 6 * s), (post[0] + k * 18 * s, post[1] + 22 * s)], rgba(metal), max(1.0, 2.5 * s))
    # the carrier over the back wheel
    cr0, cr1 = (seat[0] - f * 10 * s, seat[1] + 10 * s), (rx - f * 70 * s, cy - r - 30 * s)
    lay.line([(cr0[0], cr1[1]), cr1], rgba(frame), max(1.0, 6 * s))
    lay.line([cr1, (rx, cy)], rgba(frame), max(1.0, 4 * s))
    lay.line([(cr0[0], cr1[1]), (rx - f * 10 * s, cy - 20 * s)], rgba(frame), max(1.0, 4 * s))
    # handlebars swept back, grips, a bell
    stem = (head_top[0] + f * 6 * s, head_top[1] - 50 * s)
    lay.line([head_top, stem], rgba(metal), max(1.0, 7 * s))
    bar = catmull([(stem[0] - f * 10 * s, stem[1] + 6 * s), (stem[0] + f * 30 * s, stem[1] - 12 * s), (stem[0] - f * 50 * s, stem[1] - 20 * s)], False, 5)
    lay.line(bar, rgba(metal), max(1.0, 7 * s))
    lay.line([bar[-1], (bar[-1][0] - f * 34 * s, bar[-1][1] + 2 * s)], rgba(tyre), max(1.0, 11 * s))
    lay.circle(stem[0] + f * 16 * s, stem[1] - 2 * s, 11 * s, light(metal, 0.2), INK, 0.9)
    # the stand under the back wheel
    lay.line([(rx + f * 30 * s, cy + 10 * s), (rx + f * 60 * s, base)], rgba(frame), max(1.0, 5 * s))
    # a lamp on the front fork
    lay.ellipse(head_bot[0] + f * 22 * s, head_bot[1] + 6 * s, 16 * s, 14 * s, p.dim((230, 230, 220)) if p.time == "day" else (255, 230, 150), INK, 1.0)
    if p.time != "day":
        p.lights.append((head_bot[0] + f * 22 * s, head_bot[1] + 6 * s, (255, 220, 140), 80 * s))


def bus_stop(p, lay, x, base, s, seed=0):
    """🚏 a roadside bus stop of a small Indian town: a shelter of two posts, a sloping tin roof, a back wall with an old
    poster, a long bench, and a post with a round sign showing a bus"""
    paint = p.dim((70, 120, 150) if seed % 2 else (200, 120, 50))
    tin = p.dim((168, 172, 176))
    post = p.dim((80, 84, 90))
    wall = p.dim((214, 206, 186))
    w, h = 560 * s, 420 * s
    x0, x1 = x - w / 2, x + w / 2
    lay.ellipse(x, base + 8 * s, w * 0.62, 26 * s, rgba((16, 20, 12), 70 if p.time == "day" else 40), None, 0)
    lay.poly([(x0 - 30 * s, base), (x1 + 30 * s, base), (x1 + 30 * s, base - 24 * s), (x0 - 30 * s, base - 24 * s)], p.dim((150, 146, 136)), INK, 1.2)
    # the back wall with a faded poster
    lay.poly([(x0 + 10 * s, base - 24 * s), (x1 - 10 * s, base - 24 * s), (x1 - 10 * s, base - h + 40 * s), (x0 + 10 * s, base - h + 40 * s)], wall, INK, 1.4)
    lay.poly([(x0 + 60 * s, base - 300 * s), (x0 + 200 * s, base - 300 * s), (x0 + 200 * s, base - 140 * s), (x0 + 60 * s, base - 140 * s)],
             p.dim((220, 180, 90)), shade(wall, 0.5), 1.0)
    for k in range(4):
        lay.line([(x0 + 76 * s, base - (270 - k * 32) * s), (x0 + (184 - 30 * (k % 2)) * s, base - (270 - k * 32) * s)], rgba(p.dim((150, 70, 50))), max(1.0, 4 * s))
    # the posts and the sloping tin roof with its ribs
    for px in (x0, x1):
        lay.poly([(px - 9 * s, base), (px + 9 * s, base), (px + 9 * s, base - h), (px - 9 * s, base - h)], post, INK, 1.2)
    roof = [(x0 - 50 * s, base - h + 10 * s), (x1 + 50 * s, base - h + 10 * s), (x1 + 30 * s, base - h - 60 * s), (x0 - 30 * s, base - h - 60 * s)]
    lay.poly(roof, tin, shade(tin, 0.45), 1.4)
    for k in range(1, 14):
        rx = x0 - 50 * s + (w + 100 * s) * k / 14
        lay.line([(rx, base - h + 10 * s), (rx - 2 * s, base - h - 60 * s)], rgba(shade(tin, 0.7)), max(1.0, 2 * s))
    lay.poly([(x0 - 50 * s, base - h + 10 * s), (x1 + 50 * s, base - h + 10 * s), (x1 + 50 * s, base - h + 24 * s), (x0 - 50 * s, base - h + 24 * s)], paint, INK, 1.0)
    # the bench
    wood = p.dim((140, 96, 58))
    lay.poly([(x0 + 40 * s, base - 140 * s), (x1 - 40 * s, base - 140 * s), (x1 - 40 * s, base - 116 * s), (x0 + 40 * s, base - 116 * s)], wood, INK, 1.2)
    for bx in (x0 + 70 * s, x - 10 * s, x1 - 80 * s):
        lay.poly([(bx, base - 116 * s), (bx + 12 * s, base - 116 * s), (bx + 12 * s, base - 24 * s), (bx, base - 24 * s)], shade(wood, 0.7), INK, 1.0)
    # the sign post with a round sign: a little bus on it
    sx = x1 + 110 * s
    lay.poly([(sx - 7 * s, base), (sx + 7 * s, base), (sx + 7 * s, base - 520 * s), (sx - 7 * s, base - 520 * s)], post, INK, 1.0)
    lay.circle(sx, base - 560 * s, 60 * s, p.dim((240, 240, 236)), p.dim((200, 40, 40)), max(1.0, 3.0 * s))
    lay.poly([(sx - 34 * s, base - 540 * s), (sx + 34 * s, base - 540 * s), (sx + 34 * s, base - 590 * s), (sx - 30 * s, base - 590 * s), (sx - 34 * s, base - 578 * s)],
             p.dim((40, 90, 160)), INK, 0.8)
    for wx in (-20, 0, 20):
        lay.poly([(sx + wx * s - 7 * s, base - 582 * s), (sx + wx * s + 7 * s, base - 582 * s), (sx + wx * s + 7 * s, base - 568 * s), (sx + wx * s - 7 * s, base - 568 * s)],
                 p.dim((220, 236, 250)), None, 0)
    for wx in (-20, 20):
        lay.circle(sx + wx * s, base - 538 * s, 8 * s, (30, 30, 30), None, 0)

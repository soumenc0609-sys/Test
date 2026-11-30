"""
🐾 Real-looking four-legged animals for the 2D story cartoon (2026-11-21), drawn by code - no picture copied.

Before, every animal was the same template (a box body, a box head, four sticks) in another colour: the cat was a small
tiger, the rabbit a white box with ears, the goat a little cow, the horse wore a lion's mane. Here each animal has
what makes it that animal, after the animals of Bengal and India:

    cat      a house cat - round head, big eyes, whisker pads, tall ears, a long tail held up; a coat of its own
             (grey tabby, ginger-and-white, black-and-white, calico - chosen by its name), never tiger stripes
    tiger    the Bengal tiger - broad head, white cheeks, thin tapering stripes on body, legs and tail
    lion     tawny, a shaggy dark mane round head and neck, a tufted tail
    dog      the Indian street dog - lean, tan with a white chest and socks, pricked ears, a tail curled over the back
    fox      the Bengal fox - grey-brown, big ears, a long bushy black-tipped tail
    jackal   golden with a grizzled dark saddle, a bushy hanging tail
    cow      the Indian (zebu) cow - a hump over the shoulders, a hanging dewlap, short upturned horns, a tasselled tail
    goat     the Black Bengal goat - black, a narrow head with a beard, horns swept back, a short upturned tail
    horse    a long head with a white blaze, a mane along the neck, a long hair tail, single hooves
    deer     the chital - orange-brown with rows of white spots, a white belly, big ears, small antlers
    rabbit   a round crouching body, long ears, a puff tail, big hind feet
    bear     the sloth bear - shaggy black, a cream V on the chest, a long pale snout

Every animal keeps the rig of animals2d.Animal (the same anchor points: legs under the body at ±0.55 bl, the head at
the neck), so walking, running, sitting and sleeping work as before. Called from Animal._quad.
"""
import math
import zlib

from draw import INK, Canvas, catmull, ellipse_pts, light, mix, rgba, shade

# body: half length, half height (× size), belly tuck, rise at the withers, hump; legs: paw / hoof / cloven
LOOK = {
    "cat":    dict(bl=185, bh=74, tuck=0.4, withers=0.0, rump=0.12, legs="paw", tail="cat", head="feline", hr=1.0),
    "tiger":  dict(bl=215, bh=86, tuck=0.35, withers=0.05, rump=0.05, legs="paw", tail="tiger", head="bigcat", hr=1.0),
    "lion":   dict(bl=215, bh=88, tuck=0.35, withers=0.05, rump=0.05, legs="paw", tail="lion", head="lion", hr=1.0),
    "dog":    dict(bl=200, bh=78, tuck=0.5, withers=0.05, rump=0.0, legs="paw", tail="curl", head="dog", hr=0.95),
    "fox":    dict(bl=200, bh=66, tuck=0.35, withers=0.0, rump=0.0, legs="paw", tail="brush", head="fox", hr=0.85),
    "jackal": dict(bl=205, bh=72, tuck=0.4, withers=0.05, rump=0.0, legs="paw", tail="hang", head="fox", hr=0.9),
    "cow":    dict(bl=220, bh=100, tuck=0.05, withers=0.1, rump=0.05, legs="cloven", tail="switch", head="cow", hr=1.05, hump=0.32),
    "goat":   dict(bl=200, bh=84, tuck=0.15, withers=0.05, rump=0.08, legs="cloven", tail="flick", head="goat", hr=0.9),
    # (2026-11-22, the user: "a horse - horse or what, difficult to understand": a short body with high withers,
    # a deep chest and a round rump, and a big head on a long arched neck - see _horse_head)
    "horse":  dict(bl=200, bh=104, tuck=0.22, withers=0.32, rump=0.24, legs="hoof", tail="horse", head="horse", hr=1.5),
    "deer":   dict(bl=205, bh=80, tuck=0.25, withers=0.05, rump=0.12, legs="cloven", tail="deer", head="deer", hr=0.9),
    "rabbit": dict(bl=190, bh=120, tuck=0.0, withers=-0.25, rump=0.45, legs="paw", tail="puff", head="rabbit", hr=1.2),
    "bear":   dict(bl=215, bh=110, tuck=0.0, withers=0.12, rump=0.05, legs="paw", tail="none", head="bear", hr=1.05),
}

# the cat's coats: (main, second patch colour or None, white parts, tabby stripes)
CAT_COATS = [((132, 128, 122), None, True, True),           # grey tabby with a white bib
             ((224, 150, 78), None, True, True),            # ginger-and-white (faint, thin stripes - not a tiger)
             ((44, 42, 44), None, True, False),             # black-and-white
             ((246, 242, 234), (224, 140, 60), False, False)]   # calico: white with ginger and black patches

DEFAULT_COL = {
    "cat": (132, 128, 122), "tiger": (232, 132, 38), "lion": (214, 168, 98), "dog": (198, 146, 88), "fox": (176, 132, 96),
    "jackal": (186, 150, 102), "cow": (238, 232, 218), "goat": (48, 46, 48), "horse": (150, 92, 54), "deer": (204, 128, 66),
    "rabbit": (240, 236, 228), "bear": (36, 32, 32),
}


def handles(base):
    return base in LOOK


def _seed(a):
    return zlib.crc32((a.spec.get("name") or a.spec.get("id") or a.base).encode("utf-8"))


def build(a):
    """draws body, legs and heads of animal a (an animals2d.Animal) - sets a.L, a.bl, a.body_y as _quad did"""
    lk = LOOK[a.base]
    s = a.size
    a.lk = lk
    top = a.spec.get("top") or ""
    a.second, a.white, a.tabby = None, a.base in ("dog", "cat"), a.base in ("cat",)
    if not top:
        a.col = DEFAULT_COL[a.base]
        if a.base == "cat":
            main, second, white, tabby = CAT_COATS[_seed(a) % len(CAT_COATS)]
            a.col, a.second, a.white, a.tabby = main, second, white, tabby
    L = 150 * a.leg * s ** 0.5
    bl, bh = lk["bl"] * s, lk["bh"] * s
    by = -L - bh * 0.4
    if a.base == "rabbit":
        by = -L - bh * 0.2
    a.L, a.bl, a.body_y = L, bl, by
    _legs(a, L, s)
    _body(a, bl, bh, by, s)
    for mouth in ("X", "open"):
        _head(a, mouth)


# ------------------------------------------------------------------------------------------------ legs
def _limb(c, path, col, cut, width=2.0):
    """a limb that grows out of the body: filled whole, but outlined only below `cut` (y) - its top lies inside the
    body, where an outline drew a box over the belly (2026-11-22: the animals' legs looked like robot joints)"""
    c.poly(path, col, None, 0)
    run = []
    for pt in path + path[:1]:
        if pt[1] >= cut:
            run.append(pt)
        else:
            if len(run) > 1:
                c.line(run, INK, width)
            run = []
    if len(run) > 1:
        c.line(run, INK, width)


def _legs(a, L, s):
    lk = a.lk
    col = a.col
    lw = 19 * s ** 0.6 * (1.25 if a.base in ("bear", "lion", "tiger") else 0.85 if a.base in ("deer", "goat", "cat", "fox") else 1.0)
    if a.base == "rabbit":
        lw = 22 * s ** 0.6
    for name, k in (("leg_far", 0.78), ("leg_near", 1.0)):
        c = Canvas((-130, -40, 130, L + 60), a.ppu, 3)
        lc = shade(col, k)
        if lk["legs"] == "paw":
            pts = [(-lw * 1.45, -14), (0, -36), (lw * 1.45, -14), (lw * 1.15, L * 0.32), (lw * 0.62, L * 0.62), (lw * 0.6, L - 8),
                   (-lw * 0.55, L - 8), (-lw * 0.5, L * 0.62), (-lw * 1.1, L * 0.32)]
            if a.base == "bear":
                pts = [(-lw * 1.4, -14), (0, -36), (lw * 1.4, -14), (lw * 1.2, L * 0.5), (lw * 1.05, L - 8), (-lw * 1.0, L - 8), (-lw * 1.15, L * 0.5)]
            _limb(c, catmull(pts, True, 8), lc, L * 0.16)
            sock = light(col, 0.8) if (a.white and a.base in ("dog", "cat")) else None
            if a.base == "fox":
                sock = shade(col, 0.45)                                   # dark stockings
            if sock is not None:
                c.clipped(catmull(pts, True, 8), lambda l: l.poly([(-200, L * 0.72), (200, L * 0.72), (200, L + 40), (-200, L + 40)], shade(sock, k), None, 0))
            if a.base == "tiger":
                for j in range(3):
                    y = L * (0.18 + j * 0.2)
                    c.clipped(catmull(pts, True, 8), lambda l, y=y: l.brush([(-lw * 1.5, y), (lw * 0.2, y + 10 * s), (lw * 1.5, y + 4 * s)], 9 * s, 2 * s, color=(28, 20, 16)))
            paw_w = lw * (1.6 if a.base == "rabbit" else 1.25)
            pcol = shade(sock if sock is not None else col, k)
            c.ellipse(lw * 0.45, L - 5, paw_w, lw * 0.5, pcol, INK, 1.6)
            for tx in (0.15, 0.55, 0.95):
                c.line([(lw * (tx + 0.1), L - 9), (lw * (tx + 0.2), L - 1)], rgba(shade(pcol, 0.6)), 1.0)
            if a.base == "bear":
                for tx in (0.6, 1.0, 1.4):
                    c.line([(lw * tx, L - 4), (lw * (tx + 0.35), L + 2)], rgba((236, 230, 220)), 2.0)   # the long claws
        else:
            # hoofed: a muscled top, a slim cannon bone, a knobbly knee and fetlock, a dark hoof
            # (the top a dome that tucks into the body: flat corners stuck out under the belly like box joints)
            pts = [(-lw * 1.45, -14), (0, -36), (lw * 1.4, -14), (lw * 1.0, L * 0.38), (lw * 0.62, L * 0.5), (lw * 0.55, L * 0.56), (lw * 0.45, L * 0.8),
                   (lw * 0.6, L * 0.88), (lw * 0.5, L - 14), (-lw * 0.5, L - 14), (-lw * 0.55, L * 0.88), (-lw * 0.42, L * 0.8),
                   (-lw * 0.5, L * 0.56), (-lw * 0.6, L * 0.5), (-lw * 1.1, L * 0.38)]
            lcol = lc
            _limb(c, catmull(pts, True, 6), lcol, L * 0.16)
            if a.base == "horse":
                c.clipped(catmull(pts, True, 6), lambda l: l.poly([(-200, L * 0.6), (200, L * 0.6), (200, L + 40), (-200, L + 40)], shade((40, 30, 26), k), None, 0))
            if a.base == "cow":
                c.clipped(catmull(pts, True, 6), lambda l: l.poly([(-200, L * 0.1), (200, L * 0.1), (200, L * 0.4), (-200, L * 0.4)], rgba(shade(col, 0.88), 120), None, 0))
            hoof = [(-lw * 0.62, L - 16), (lw * 0.62, L - 16), (lw * 0.85, L), (-lw * 0.7, L)]
            c.poly(hoof, (46, 38, 34), INK, 1.4)
            if lk["legs"] == "cloven":
                c.line([(lw * 0.1, L - 15), (lw * 0.15, L)], rgba((20, 16, 14)), 1.4)
        a._add(name, c, (0, 0))


# ------------------------------------------------------------------------------------------------ body + tail
def _body(a, bl, bh, by, s):
    lk = a.lk
    col = a.col
    c = Canvas((-bl - 420, by - bh - 420, bl + 320, 40), a.ppu, 3)
    t, w, r = lk["tuck"], lk["withers"], lk["rump"]
    pts = [(-bl * 0.98, by - bh * 0.1), (-bl * 0.8, by - bh * (0.82 + r)), (-bl * 0.2, by - bh * 0.86), (bl * 0.45, by - bh * (0.92 + w)),
           (bl * 0.95, by - bh * 0.5), (bl * 1.02, by + bh * 0.2), (bl * 0.7, by + bh * 0.85), (bl * 0.1, by + bh * (0.8 - t)),
           (-bl * 0.45, by + bh * (0.62 - t * 0.6)), (-bl * 0.85, by + bh * 0.62)]
    if a.base == "rabbit":
        pts = [(-bl * 1.0, by + bh * 0.1), (-bl * 0.85, by - bh * 0.75), (-bl * 0.3, by - bh * 1.05), (bl * 0.3, by - bh * 0.8),
               (bl * 0.85, by - bh * 0.25), (bl * 0.8, by + bh * 0.5), (bl * 0.2, by + bh * 0.75), (-bl * 0.7, by + bh * 0.8)]
    body = catmull(pts, True, 10)
    _tail(a, c, bl, bh, by, s, behind=True)
    if lk.get("hump"):
        # 🐂 the zebu hump over the shoulders, and the loose dewlap under the neck
        hp = lk["hump"]
        c.poly(catmull([(bl * 0.38, by - bh * 0.82), (bl * 0.5, by - bh * (1.0 + hp)), (bl * 0.68, by - bh * (1.0 + hp * 0.9)),
                        (bl * 0.82, by - bh * 0.6)], True, 8), shade(col, 0.88), INK, 2.0)
        c.poly(catmull([(bl * 0.8, by + bh * 0.2), (bl * 0.98, by + bh * 0.3), (bl * 0.9, by + bh * 0.8), (bl * 0.74, by + bh * 0.75)], True, 8),
               shade(col, 0.9), INK, 1.6)
    if a.base == "bear":
        # shaggy fur: the outline broken into tufts of hair pointing back and down
        ring = []
        for i, (x, y) in enumerate(body[::3]):
            ring.append((x, y))
            dx, dy = x - 0.0, y - by
            d = math.hypot(dx, dy) or 1.0
            ring.append((x + dx / d * 16 * s - 8 * s, y + dy / d * 16 * s + 6 * s))
        body = ring
    c.poly(body, col, INK, 2.2)
    if a.base == "rabbit":
        # 🐇 the big hind leg folded under the body: a round haunch at the back and the long hind foot flat on the
        # ground in front of it (with only straight legs it stood on four poles like a little table)
        ground = -a.L + a.L          # (y 0 = the ground)
        c.poly(catmull([(-bl * 0.95, ground - 4), (-bl * 0.2, ground - 12), (-bl * 0.05, ground - 2), (-bl * 0.95, ground + 2)], True, 6),
               shade(col, 0.92), INK, 1.8)
        c.ellipse(-bl * 0.48, by + bh * 0.22, bl * 0.46, bh * 0.62, shade(col, 0.96), INK, 1.8)
        c.line(catmull([(-bl * 0.8, by - bh * 0.1), (-bl * 0.55, by - bh * 0.3), (-bl * 0.2, by - bh * 0.05)], False, 6),
               rgba(shade(col, 0.75)), 1.4)
    dark = shade(col, 0.74)
    # the light from above: the back lit, the belly side in shade
    c.clipped(body, lambda l: l.poly([(-2000, by + bh * 0.3), (2000, by + bh * 0.3), (2000, 200), (-2000, 200)], rgba(dark, 150), None, 0))
    c.clipped(body, lambda l: l.ellipse(-bl * 0.1, by - bh * 0.62, bl * 0.7, bh * 0.2, rgba(light(col, 0.22), 110), None, 0))
    # the haunch and the shoulder as rounded muscles
    if a.base not in ("rabbit", "bear"):
        c.line(catmull([(-bl * 0.84, by - bh * 0.3), (-bl * 0.6, by - bh * 0.66), (-bl * 0.34, by - bh * 0.2), (-bl * 0.32, by + bh * 0.4)], False, 8),
               rgba(shade(col, 0.6)), 1.6)
        c.line(catmull([(bl * 0.36, by - bh * 0.5), (bl * 0.52, by - bh * 0.1), (bl * 0.46, by + bh * 0.5)], False, 6), rgba(shade(col, 0.6)), 1.4)
    _markings(a, c, body, bl, bh, by, s)
    _tail(a, c, bl, bh, by, s, behind=False)
    a._add("body", c, (0, 0))


def _markings(a, c, body, bl, bh, by, s):
    b = a.base
    col = a.col
    white = (246, 242, 234)
    if a.white and b in ("cat", "dog"):
        c.clipped(body, lambda l: l.ellipse(bl * 0.75, by + bh * 0.55, bl * 0.35, bh * 0.75, white, None, 0))      # chest
        c.clipped(body, lambda l: l.ellipse(bl * 0.1, by + bh * 0.95, bl * 0.6, bh * 0.3, white, None, 0))         # belly
    if b == "cat" and a.second is not None:
        for (x, y, rx, ry, cc) in ((-0.45, -0.3, 0.32, 0.45, a.second), (0.2, -0.45, 0.3, 0.35, (40, 36, 36)), (0.55, 0.0, 0.18, 0.3, a.second)):
            c.clipped(body, lambda l, x=x, y=y, rx=rx, ry=ry, cc=cc: l.ellipse(bl * x, by + bh * y, bl * rx, bh * ry, cc, None, 0))
    if b == "cat" and a.tabby:
        # tabby: thin soft darker bands - a house cat's, not a tiger's black slashes
        for k in range(7):
            x = -bl * 0.75 + k * bl * 0.22
            c.clipped(body, lambda l, x=x: l.brush([(x, by - bh * 1.0), (x + 10 * s, by - bh * 0.4), (x + 4 * s, by + bh * 0.1)], 9 * s, 2 * s,
                                                  color=rgba(shade(col, 0.68), 170)))
    if b == "tiger":
        c.clipped(body, lambda l: l.ellipse(bl * 0.1, by + bh * 0.9, bl * 0.85, bh * 0.35, white, None, 0))
        c.clipped(body, lambda l: l.ellipse(bl * 0.8, by + bh * 0.5, bl * 0.25, bh * 0.55, white, None, 0))
        for k in range(11):
            x = -bl * 0.85 + k * bl * 0.17
            ln = bh * (0.9 + 0.35 * ((k * 7) % 3) / 2.0)
            c.clipped(body, lambda l, x=x, ln=ln: l.brush(catmull([(x, by - bh * 1.05), (x + 14 * s, by - bh * 1.05 + ln * 0.5), (x + 4 * s, by - bh * 1.05 + ln)], False, 5),
                                                          13 * s, 1.5 * s, color=(26, 18, 14)))
            if k % 2:
                c.clipped(body, lambda l, x=x: l.brush([(x + 30 * s, by - bh * 1.0), (x + 38 * s, by - bh * 0.5)], 8 * s, 1 * s, color=(26, 18, 14)))
    if b in ("lion", "dog", "fox", "deer", "goat", "horse", "jackal"):
        pale = light(col, 0.5) if b != "goat" else shade(col, 1.0)
        if b != "goat":
            c.clipped(body, lambda l: l.ellipse(bl * 0.05, by + bh * 0.95, bl * 0.7, bh * 0.28, pale, None, 0))
    if b == "jackal":
        c.clipped(body, lambda l: l.ellipse(-bl * 0.1, by - bh * 0.85, bl * 0.75, bh * 0.35, rgba((70, 60, 54), 170), None, 0))
    if b == "deer":
        c.clipped(body, lambda l: l.poly([(-bl * 1.2, by - bh * 0.88), (bl * 1.2, by - bh * 0.88), (bl * 1.2, by - bh * 1.3), (-bl * 1.2, by - bh * 1.3)],
                                         shade(col, 0.6), None, 0))
        for row in range(3):
            for k in range(8 - row):
                x = -bl * 0.7 + k * bl * 0.2 + row * bl * 0.08
                y = by - bh * (0.6 - row * 0.28)
                c.circle(x, y, 7 * s, (250, 244, 226), None, 0)
    if b == "bear":
        c.poly([(bl * 0.62, by - bh * 0.1), (bl * 0.82, by + bh * 0.35), (bl * 0.98, by - bh * 0.05), (bl * 0.92, by - bh * 0.1),
                (bl * 0.82, by + bh * 0.15), (bl * 0.7, by - bh * 0.12)], (232, 222, 196), None, 0)         # the V on the chest
    if b == "cow":
        c.clipped(body, lambda l: l.ellipse(bl * 0.45, by - bh * 0.6, bl * 0.4, bh * 0.4, rgba(shade(col, 0.82), 140), None, 0))   # grey shoulders
    if b == "horse":
        pass


def _tail(a, c, bl, bh, by, s, behind):
    kind = a.lk["tail"]
    col = a.col
    root = (-bl * 0.92, by - bh * 0.55)
    if kind == "none":
        return
    if behind:
        if kind == "horse":
            hair = (38, 28, 24)
            for j in range(5):
                c.brush(catmull([root, (-bl * 1.15, by - bh * 0.2 + j * 6 * s), (-bl * 1.25 - j * 6 * s, by + bh * 0.9), (-bl * 1.2 - j * 8 * s, by + bh * 1.8)], False, 8),
                        26 * s, 4 * s, color=shade(hair, 0.9 + j * 0.04))
        if kind in ("brush", "hang"):
            tip = (34, 30, 30) if kind == "brush" else (60, 52, 48)
            pts = catmull([root, (-bl * 1.25, by - bh * 0.3), (-bl * 1.5, by + bh * (0.3 if kind == "brush" else 0.8)), (-bl * 1.6, by + bh * (0.6 if kind == "brush" else 1.4))], False, 10)
            c.brush(pts, 36 * s, 12 * s, wmid=54 * s, color=shade(col, 0.95))
            c.brush(pts[-6:], 26 * s, 6 * s, color=tip)
        return
    if kind == "cat":
        pts = catmull([root, (-bl * 1.2, by - bh * 0.5), (-bl * 1.38, by - bh * 1.2), (-bl * 1.32, by - bh * 2.0), (-bl * 1.12, by - bh * 2.35)], False, 10)
        c.brush(pts, 18 * s, 10 * s, color=INK)
        c.brush(pts, 14 * s, 7 * s, color=col if a.second is None else a.second)
        if a.tabby:
            for j in range(2, len(pts) - 2, 7):
                x, y = pts[j]
                c.circle(x, y, 6 * s, shade(col, 0.66), None, 0)
    elif kind in ("tiger", "lion"):
        pts = catmull([root, (-bl * 1.25, by - bh * 0.1), (-bl * 1.4, by + bh * 0.9), (-bl * 1.55, by + bh * 1.2), (-bl * 1.7, by + bh * 0.8)], False, 10)
        c.brush(pts, 20 * s, 12 * s, color=INK)
        c.brush(pts, 15 * s, 9 * s, color=col)
        if kind == "tiger":
            for j in range(4, len(pts) - 1, 6):
                x, y = pts[j]
                c.circle(x, y, 8 * s, (26, 18, 14), None, 0)
            c.circle(pts[-1][0], pts[-1][1], 9 * s, (26, 18, 14), None, 0)
        else:
            c.ellipse(pts[-1][0], pts[-1][1], 16 * s, 22 * s, (90, 56, 30), INK, 1.4)
    elif kind == "curl":
        pts = catmull([root, (-bl * 1.1, by - bh * 1.2), (-bl * 0.95, by - bh * 1.75), (-bl * 0.65, by - bh * 1.55), (-bl * 0.7, by - bh * 1.15)], False, 10)
        c.brush(pts, 24 * s, 10 * s, color=INK)
        c.brush(pts, 19 * s, 7 * s, color=col)
    elif kind == "switch":
        pts = catmull([root, (-bl * 1.05, by - bh * 0.1), (-bl * 1.1, by + bh * 1.2), (-bl * 1.08, by + bh * 1.9)], False, 10)
        c.brush(pts, 10 * s, 6 * s, color=INK)
        c.brush(pts, 7 * s, 4 * s, color=col)
        c.ellipse(pts[-1][0], pts[-1][1] + 12 * s, 11 * s, 26 * s, (52, 44, 40), INK, 1.2)
    elif kind == "flick":
        c.poly(catmull([root, (-bl * 1.05, by - bh * 1.05), (-bl * 0.98, by - bh * 1.15), (-bl * 0.85, by - bh * 0.7)], True, 5), shade(col, 0.9), INK, 1.4)
    elif kind == "deer":
        c.poly(catmull([root, (-bl * 1.12, by - bh * 0.5), (-bl * 1.12, by - bh * 0.1), (-bl * 0.95, by - bh * 0.2)], True, 5), (250, 246, 236), INK, 1.4)
        c.poly(catmull([root, (-bl * 1.12, by - bh * 0.55), (-bl * 1.06, by - bh * 0.42)], True, 4), shade(col, 0.5), None, 0)
    elif kind == "puff":
        c.circle(-bl * 0.98, by - bh * 0.25, 34 * s, (250, 248, 244), INK, 1.6)


# ------------------------------------------------------------------------------------------------ heads
def _eye(c, x, y, r, iris, pupil="round", lid=0.0):
    c.ellipse(x, y, r, r * 0.9, (252, 250, 244), INK, 1.4)
    c.ellipse(x + r * 0.12, y, r * 0.7, r * 0.72, iris, None, 0)
    if pupil == "slit":
        c.ellipse(x + r * 0.14, y, r * 0.16, r * 0.6, (16, 12, 10), None, 0)
    elif pupil == "bar":
        c.ellipse(x + r * 0.14, y, r * 0.5, r * 0.16, (16, 12, 10), None, 0)
    else:
        c.circle(x + r * 0.14, y, r * 0.38, (16, 12, 10), None, 0)
    c.circle(x - r * 0.12, y - r * 0.3, r * 0.18, (255, 255, 255), None, 0)
    if lid:
        c.poly([(x - r * 1.1, y - r * 1.1), (x + r * 1.1, y - r * 1.1), (x + r * 1.1, y - r + 2 * r * lid), (x - r * 1.1, y - r + 2 * r * lid)], None, None, 0)


def _whiskers(c, x, y, hr, col=(250, 250, 246)):
    for k in (-1, 0, 1):
        c.line(catmull([(x, y + k * hr * 0.06), (x + hr * 0.5, y + k * hr * 0.12 - hr * 0.03), (x + hr * 0.95, y + k * hr * 0.22)], False, 4),
               rgba(col, 220), 1.1)


def open_jaw(c, hinge, tip, col, hr, gape=0.36, thick=0.2, fangs=False):
    """👄 an animal's open mouth (2026-11-22, the user: when the dog barks "something red" hangs beside its mouth -
    the open mouth was only a dark red patch stuck under the head, with no jaw round it). Now the LOWER JAW itself
    drops, turning about the corner of the mouth: in the animal's own colour with its outline, the dark of the mouth
    only in the gap between the jaws, the tongue lying inside on the lower jaw, and the canine teeth of the meat
    eaters. Called BEFORE the head is drawn, so the head (the upper jaw) lies over the joint.
    hinge: the corner of the mouth, on the head's lower edge; tip: the front of the upper lip."""
    (x0, y0), (x1, y1) = hinge, tip
    ln = math.hypot(x1 - x0, y1 - y0) or 1.0
    cx_, cy_ = (x1 - x0) / ln, (y1 - y0) / ln              # along the closed mouth
    a = math.atan2(y1 - y0, x1 - x0) + gape
    ux, uy = math.cos(a), math.sin(a)                      # along the dropped jaw
    nx, ny = -uy, ux                                       # … and down from it
    L = ln * 0.94
    th = thick * hr
    tl = (x0 + ux * L, y0 + uy * L)
    back = (x0 - ux * ln * 0.25, y0 - uy * ln * 0.25)      # (under the head)
    gap = [back, (x1, y1), tl]
    c.poly(gap, (96, 28, 34), INK, 1.2)
    # the tongue: on the lower jaw, inside the mouth
    c.clipped(gap, lambda l: l.ellipse(x0 + ux * L * 0.56 - nx * th * 0.2, y0 + uy * L * 0.56 - ny * th * 0.2, L * 0.36,
                                       max(th * 0.45, math.sin(gape) * L * 0.2), (236, 122, 132), INK, 0.9, rot=a))
    if fangs:
        f = min(hr * 0.2, math.sin(gape) * L * 0.5)
        px, py = x1 - cx_ * L * 0.16, y1 - cy_ * L * 0.16                       # upper canine, pointing down
        c.poly([(px - cx_ * f * 0.3, py - cy_ * f * 0.3), (px + cx_ * f * 0.3, py + cy_ * f * 0.3), (px - cy_ * f, py + cx_ * f)],
               (250, 248, 240), INK, 0.8)
        qx, qy = tl[0] - ux * L * 0.24, tl[1] - uy * L * 0.24                   # lower canine, pointing up
        c.poly([(qx - ux * f * 0.28, qy - uy * f * 0.28), (qx + ux * f * 0.28, qy + uy * f * 0.28), (qx - nx * f * 0.8, qy - ny * f * 0.8)],
               (250, 248, 240), INK, 0.8)
    jaw = catmull([back, (tl[0] - nx * th * 0.05, tl[1] - ny * th * 0.05), (tl[0] + ux * th * 0.2 + nx * th * 0.5, tl[1] + uy * th * 0.2 + ny * th * 0.5),
                   (tl[0] - ux * L * 0.3 + nx * th, tl[1] - uy * L * 0.3 + ny * th), (back[0] + nx * th * 1.1, back[1] + ny * th * 1.1)], True, 6)
    c.poly(jaw, col, INK, 1.8)


def _head(a, mouth):
    kind = a.lk["head"]
    s = a.size
    col = a.col
    dark = shade(col, 0.72)
    hr = 58 * s ** 0.7 * a.lk["hr"]
    c = Canvas((-hr * 3.2, -hr * 4.2, hr * 4.4, hr * 3.2), a.ppu, 3)
    neck = a.neck
    hx, hy = hr * 0.7, -hr * (0.6 + neck)
    if kind == "rabbit":
        hx, hy = hr * 0.35, -hr * 0.55
    # the neck from the body to the head (a horse's long with its mane, a deer's slender, the others short)
    if kind == "horse":
        _horse_head(a, c, hr, col, mouth)
        a._add("head_" + mouth, c, (0, 0))
        return
    if kind in ("horse", "deer", "goat", "cow", "dog", "fox", "bigcat", "lion", "feline", "bear"):
        nw = {"horse": 0.75, "deer": 0.5, "goat": 0.55, "cow": 0.8, "bear": 0.9, "lion": 0.85, "bigcat": 0.85}.get(kind, 0.6)
        neck_pts = catmull([(-hr * 0.6, hr * 0.5), (hr * 0.3, hr * 0.55), (hx + hr * 0.1, hy + hr * 0.45), (hx - hr * nw, hy - hr * 0.1)], True, 6)
        c.poly(neck_pts, col, INK, 2.0)
        if kind == "horse":
            for k in range(9):
                u = k / 8.0
                mx, my = -hr * 0.5 + (hx - hr * 0.6 + hr * 0.5) * u, hr * 0.3 + (hy - hr * 0.2 - hr * 0.3) * u
                c.brush([(mx, my), (mx - hr * 0.35, my + hr * 0.35)], hr * 0.22, hr * 0.04, color=(40, 30, 26))
        if kind == "cow":
            c.poly(catmull([(hr * 0.1, hr * 0.5), (hx + hr * 0.1, hy + hr * 0.6), (hx - hr * 0.2, hy + hr * 1.5), (-hr * 0.1, hr * 1.1)], True, 6),
                   shade(col, 0.95), INK, 1.6)                                    # the dewlap
    if kind in ("feline", "bigcat", "lion"):
        big = kind != "feline"
        if kind == "lion":
            mane = (120, 74, 36)
            for k in range(16):
                ang = k / 16 * 2 * math.pi
                c.ellipse(hx - hr * 0.25 + math.cos(ang) * hr * 0.95, hy + hr * 0.1 + math.sin(ang) * hr * 1.0, hr * 0.42, hr * 0.62,
                          shade(mane, 0.9 + 0.1 * (k % 2)), INK, 1.2, rot=ang)
        ew = hr * (0.3 if big else 0.42)
        for ex in (hx - hr * 0.55, hx - hr * 0.05):
            pts = [(ex - ew, hy - hr * 0.6), (ex - ew * 0.2, hy - hr * (1.2 if not big else 1.0)), (ex + ew * 0.7, hy - hr * 0.62)]
            if big:
                c.circle(ex, hy - hr * 0.75, hr * 0.28, col, INK, 1.6)
                c.circle(ex, hy - hr * 0.72, hr * 0.14, (30, 22, 18), None, 0)
            else:
                c.poly(pts, col, INK, 1.6)
                c.poly([(ex - ew * 0.55, hy - hr * 0.66), (ex - ew * 0.15, hy - hr * 1.05), (ex + ew * 0.4, hy - hr * 0.68)], (236, 170, 170), None, 0)
        head = catmull([(hx - hr * 0.95, hy + hr * 0.1), (hx - hr * 0.8, hy - hr * 0.62), (hx, hy - hr * 0.78), (hx + hr * 0.62, hy - hr * 0.45),
                        (hx + hr * (0.95 if big else 0.78), hy + hr * 0.05), (hx + hr * 0.7, hy + hr * 0.55), (hx, hy + hr * 0.72),
                        (hx - hr * 0.75, hy + hr * 0.5)], True, 8)
        if mouth == "open":
            open_jaw(c, (hx + hr * 0.15, hy + hr * 0.64), (hx + hr * 0.84, hy + hr * 0.42),
                     (250, 248, 240) if (big or a.white) else light(col, 0.35), hr, gape=0.42, thick=0.2, fangs=True)
        c.poly(head, col, INK, 2.2)
        if a.base == "cat" and a.second is not None:
            c.clipped(head, lambda l: l.ellipse(hx - hr * 0.5, hy - hr * 0.4, hr * 0.5, hr * 0.45, (40, 36, 36), None, 0))
        if a.base == "cat" and a.tabby:
            for k in range(3):                                            # the "M" lines on the forehead
                x = hx - hr * 0.35 + k * hr * 0.18
                c.line([(x, hy - hr * 0.72), (x + hr * 0.03, hy - hr * 0.42)], rgba(shade(col, 0.62)), 1.6)
        if a.base == "tiger":
            for (x0, y0, x1, y1) in ((-0.6, -0.7, -0.45, -0.35), (-0.3, -0.78, -0.25, -0.5), (-0.85, -0.1, -0.5, 0.0), (-0.85, 0.2, -0.55, 0.25)):
                c.brush([(hx + hr * x0, hy + hr * y0), (hx + hr * x1, hy + hr * y1)], hr * 0.1, hr * 0.02, color=(26, 18, 14))
        # the whisker pads, white cheeks on the big cats, the nose, the mouth line
        cheek = (250, 248, 240) if (big or a.white) else light(col, 0.35)
        c.ellipse(hx + hr * 0.45, hy + hr * 0.3, hr * 0.38, hr * 0.26, cheek, None, 0)
        c.ellipse(hx + hr * 0.75, hy + hr * 0.3, hr * 0.26, hr * 0.22, cheek, None, 0)
        nose = (232, 140, 150) if a.base == "cat" else (60, 40, 36)
        c.poly([(hx + hr * 0.7, hy + hr * 0.02), (hx + hr * 0.92, hy + hr * 0.02), (hx + hr * 0.82, hy + hr * 0.18)], nose, INK, 1.0)
        c.line(catmull([(hx + hr * 0.82, hy + hr * 0.18), (hx + hr * 0.78, hy + hr * 0.36), (hx + hr * 0.6, hy + hr * 0.42)], False, 4), INK, 1.2)
        _eye(c, hx + hr * 0.15, hy - hr * 0.25, hr * (0.2 if big else 0.24), (150, 190, 70) if a.base == "cat" else (220, 160, 40), "slit" if a.base == "cat" else "round")
        _whiskers(c, hx + hr * 0.75, hy + hr * 0.28, hr)
    elif kind in ("dog", "fox"):
        fox = kind == "fox"
        ear_h = hr * (1.15 if fox else 0.85)
        for ex in (hx - hr * 0.55, hx - hr * 0.2):
            c.poly([(ex - hr * 0.28, hy - hr * 0.5), (ex - hr * 0.05, hy - hr * 0.5 - ear_h), (ex + hr * 0.25, hy - hr * 0.55)], col, INK, 1.6)
            c.poly([(ex - hr * 0.16, hy - hr * 0.56), (ex - hr * 0.05, hy - hr * 0.45 - ear_h * 0.85), (ex + hr * 0.12, hy - hr * 0.58)],
                   (40, 32, 30) if fox else shade(col, 0.6), None, 0)
        sn = 1.15 if fox else 1.0
        head = catmull([(hx - hr * 0.9, hy + hr * 0.15), (hx - hr * 0.75, hy - hr * 0.55), (hx, hy - hr * 0.6), (hx + hr * 0.35, hy - hr * 0.3),
                        (hx + hr * (1.1 * sn), hy - hr * 0.05), (hx + hr * (1.2 * sn), hy + hr * 0.18), (hx + hr * 0.4, hy + hr * 0.45),
                        (hx - hr * 0.5, hy + hr * 0.55)], True, 8)
        if mouth == "open":
            open_jaw(c, (hx + hr * 0.35, hy + hr * 0.45), (hx + hr * (1.16 * sn), hy + hr * 0.2),
                     (250, 248, 240) if (fox or a.white) else col, hr, gape=0.4, thick=0.2, fangs=True)
        c.poly(head, col, INK, 2.2)
        white = (250, 248, 240)
        if fox or a.white:
            c.clipped(head, lambda l: l.ellipse(hx + hr * 0.5, hy + hr * 0.45, hr * 0.75, hr * 0.28, white, None, 0))
        c.circle(hx + hr * (1.17 * sn), hy + hr * 0.04, hr * 0.13, (24, 20, 20), None, 0)
        c.line(catmull([(hx + hr * (1.12 * sn), hy + hr * 0.2), (hx + hr * 0.75, hy + hr * 0.3), (hx + hr * 0.45, hy + hr * 0.25)], False, 4), INK, 1.2)
        _eye(c, hx + hr * 0.05, hy - hr * 0.2, hr * 0.18, (110, 70, 30) if not fox else (200, 140, 40))
    elif kind in ("cow", "goat", "horse", "deer"):
        long_ = {"cow": 1.15, "goat": 1.05, "horse": 1.45, "deer": 1.05}[kind]
        deep = {"cow": 0.5, "goat": 0.38, "horse": 0.42, "deer": 0.34}[kind]
        if kind == "cow":
            for k in (-1, 1):                                             # short horns curving up
                c.brush(catmull([(hx - hr * 0.35, hy - hr * 0.55), (hx - hr * (0.45 + 0.1 * k), hy - hr * 0.95), (hx - hr * (0.3 + 0.12 * k), hy - hr * 1.25)], False, 5),
                        hr * 0.14, hr * 0.04, color=(226, 214, 186) if k > 0 else (206, 194, 166))
        if kind == "goat":
            c.brush(catmull([(hx - hr * 0.3, hy - hr * 0.5), (hx - hr * 0.6, hy - hr * 1.0), (hx - hr * 1.05, hy - hr * 1.05)], False, 6),
                    hr * 0.14, hr * 0.03, color=(90, 84, 76))
        if kind == "deer":
            ant = (196, 170, 130)
            c.line([(hx - hr * 0.25, hy - hr * 0.55), (hx - hr * 0.45, hy - hr * 1.6)], rgba(ant), max(2.0, hr * 0.07))
            c.line([(hx - hr * 0.33, hy - hr * 0.95), (hx - hr * 0.05, hy - hr * 1.25)], rgba(ant), max(2.0, hr * 0.06))
            c.line([(hx - hr * 0.42, hy - hr * 1.4), (hx - hr * 0.2, hy - hr * 1.7)], rgba(ant), max(2.0, hr * 0.05))
        # ears: the cow's and goat's out to the side (the goat's drooping), the horse's and deer's up
        if kind in ("cow", "goat"):
            droop = 0.5 if kind == "goat" else 0.0
            c.ellipse(hx - hr * 0.75, hy - hr * (0.3 - droop * 0.6), hr * 0.42, hr * 0.15, shade(col, 0.85), INK, 1.4, rot=0.3 + droop)
        else:
            big = 0.5 if kind == "deer" else 0.32
            c.ellipse(hx - hr * 0.45, hy - hr * 0.8, hr * big * 0.5, hr * big * 1.1, col, INK, 1.4, rot=-0.3)
            if kind == "deer":
                c.ellipse(hx - hr * 0.45, hy - hr * 0.8, hr * big * 0.3, hr * big * 0.8, (236, 196, 180), None, 0, rot=-0.3)
        head = catmull([(hx - hr * 0.75, hy + hr * 0.25), (hx - hr * 0.6, hy - hr * 0.55), (hx, hy - hr * 0.55), (hx + hr * long_ * 0.65, hy - hr * 0.2),
                        (hx + hr * long_, hy + hr * 0.15), (hx + hr * long_ * 0.95, hy + hr * (0.15 + deep)), (hx + hr * long_ * 0.55, hy + hr * (0.2 + deep)),
                        (hx - hr * 0.3, hy + hr * 0.55)], True, 8)
        if mouth == "open":
            open_jaw(c, (hx + hr * long_ * 0.5, hy + hr * (0.2 + deep)), (hx + hr * long_ * 0.97, hy + hr * (0.14 + deep)),
                     shade(col, 0.95), hr, gape=0.3, thick=0.17)
        c.poly(head, col, INK, 2.2)
        muzzle = {"cow": (206, 150, 150), "goat": (60, 56, 56), "horse": (70, 52, 46), "deer": (40, 34, 32)}[kind]
        c.clipped(head, lambda l: l.ellipse(hx + hr * long_ * 0.95, hy + hr * (0.15 + deep * 0.5), hr * 0.32, hr * (0.25 + deep * 0.6), muzzle, None, 0))
        c.ellipse(hx + hr * long_ * 0.9, hy + hr * 0.18, hr * 0.07, hr * 0.05, (20, 16, 16), None, 0)          # the nostril
        if kind == "horse":
            c.clipped(head, lambda l: l.poly([(hx - hr * 0.2, hy - hr * 0.6), (hx + hr * 0.05, hy - hr * 0.6), (hx + hr * long_ * 0.8, hy + hr * 0.05),
                                              (hx + hr * long_ * 0.7, hy + hr * 0.1)], (250, 248, 240), None, 0))         # the blaze
            c.brush([(hx - hr * 0.35, hy - hr * 0.7), (hx + hr * 0.1, hy - hr * 0.3)], hr * 0.2, hr * 0.04, color=(40, 30, 26))   # forelock
        if kind == "goat":
            c.poly([(hx + hr * long_ * 0.55, hy + hr * (0.15 + deep)), (hx + hr * long_ * 0.8, hy + hr * (0.15 + deep)), (hx + hr * long_ * 0.6, hy + hr * (0.75 + deep))],
                   shade(col, 0.8), INK, 1.2)                                                                 # the beard
        if kind == "deer":
            c.clipped(head, lambda l: l.ellipse(hx + hr * long_ * 0.6, hy + hr * (0.25 + deep), hr * 0.35, hr * 0.15, (250, 246, 236), None, 0))
        _eye(c, hx + hr * 0.05, hy - hr * 0.2, hr * 0.17, (90, 56, 30) if kind != "goat" else (220, 170, 60), "bar" if kind == "goat" else "round")
        if kind == "cow":
            for k in range(3):
                c.line([(hx - hr * 0.08 + k * hr * 0.07, hy - hr * 0.36), (hx - hr * 0.12 + k * hr * 0.09, hy - hr * 0.46)], INK, 1.0)   # lashes
    elif kind == "rabbit":
        for k, ex in enumerate((hx - hr * 0.35, hx - hr * 0.1)):
            ear = catmull([(ex - hr * 0.16, hy - hr * 0.45), (ex - hr * 0.22, hy - hr * 1.4), (ex - hr * 0.05, hy - hr * 1.75), (ex + hr * 0.12, hy - hr * 1.4), (ex + hr * 0.12, hy - hr * 0.5)], True, 6)
            c.poly(ear, shade(col, 0.9 if k == 0 else 1.0), INK, 1.6)
            c.poly(catmull([(ex - hr * 0.07, hy - hr * 0.6), (ex - hr * 0.12, hy - hr * 1.35), (ex - hr * 0.03, hy - hr * 1.6), (ex + hr * 0.05, hy - hr * 1.35)], True, 5),
                   (240, 180, 186), None, 0)
        head = catmull([(hx - hr * 0.6, hy + hr * 0.2), (hx - hr * 0.5, hy - hr * 0.45), (hx + hr * 0.1, hy - hr * 0.55), (hx + hr * 0.6, hy - hr * 0.15),
                        (hx + hr * 0.68, hy + hr * 0.25), (hx + hr * 0.3, hy + hr * 0.5), (hx - hr * 0.3, hy + hr * 0.5)], True, 8)
        if mouth == "open":
            open_jaw(c, (hx + hr * 0.28, hy + hr * 0.48), (hx + hr * 0.66, hy + hr * 0.3), col, hr, gape=0.36, thick=0.11)
        c.poly(head, col, INK, 2.2)
        c.poly([(hx + hr * 0.55, hy + hr * 0.0), (hx + hr * 0.7, hy + hr * 0.0), (hx + hr * 0.63, hy + hr * 0.1)], (236, 140, 156), None, 0)
        _eye(c, hx + hr * 0.12, hy - hr * 0.15, hr * 0.17, (40, 26, 20))
        _whiskers(c, hx + hr * 0.62, hy + hr * 0.1, hr * 0.7, (90, 80, 76))
    elif kind == "bear":
        for ex in (hx - hr * 0.6, hx - hr * 0.15):
            c.circle(ex, hy - hr * 0.6, hr * 0.22, col, INK, 1.6)
        head = catmull([(hx - hr * 0.85, hy + hr * 0.3), (hx - hr * 0.8, hy - hr * 0.5), (hx, hy - hr * 0.62), (hx + hr * 0.5, hy - hr * 0.25),
                        (hx + hr * 1.15, hy + hr * 0.0), (hx + hr * 1.2, hy + hr * 0.3), (hx + hr * 0.4, hy + hr * 0.55), (hx - hr * 0.5, hy + hr * 0.6)], True, 8)
        if mouth == "open":
            open_jaw(c, (hx + hr * 0.45, hy + hr * 0.54), (hx + hr * 1.18, hy + hr * 0.3), (206, 186, 160), hr, gape=0.38, thick=0.2, fangs=True)
        c.poly(head, col, INK, 2.2)
        c.clipped(head, lambda l: l.ellipse(hx + hr * 0.85, hy + hr * 0.15, hr * 0.5, hr * 0.33, (206, 186, 160), None, 0))   # the pale snout
        c.circle(hx + hr * 1.15, hy + hr * 0.08, hr * 0.13, (20, 16, 16), None, 0)
        _eye(c, hx + hr * 0.1, hy - hr * 0.2, hr * 0.13, (60, 36, 20))
    a._add("head_" + mouth, c, (0, 0))


# ------------------------------------------------------------------------------------------------ the horse's head
def _horse_head(a, c, hr, col, mouth):
    """🐎 a horse you know at a glance (2026-11-22, the user: "horse or what, difficult to understand"): a thick
    neck rising high from the shoulders in an arch, the mane falling along its crest; the long face carried
    pointing down and forward (about 50° from level) with the broad round cheek at the top, the muzzle soft and
    darker, the nostril and the mouth line at the end; two pointed ears standing up, a forelock between them, a
    white blaze down the face, a large dark eye under a brow"""
    dark = shade(col, 0.7)
    mane_c = (42, 30, 26)
    # the neck: from the withers and the chest (wide) up and forward to the poll (narrow) - an arched crest on top
    base_top, base_bot = (-hr * 0.9, -hr * 0.1), (hr * 0.55, hr * 0.75)
    poll = (hr * 0.75, -hr * 2.05)
    throat = (hr * 1.25, -hr * 1.35)
    crest = catmull([base_top, (-hr * 0.55, -hr * 1.0), (hr * 0.05, -hr * 1.75), poll], False, 8)
    front = catmull([throat, (hr * 1.05, -hr * 0.55), base_bot], False, 8)
    neck = crest + front
    # (filled without an outline - it grows out of the body; only the crest and the throat get a line)
    c.poly(neck, col, None, 0)
    c.clipped(neck, lambda l: l.poly([(hr * 0.2, -hr * 3), (hr * 3, -hr * 3), (hr * 3, hr * 2), (hr * 0.65, hr * 2)], rgba(dark, 90), None, 0))
    c.line(crest, INK, 2.2)
    c.line(front[:-max(1, len(front) // 3)], INK, 2.0)
    # the face: a long wedge in its own frame - along = down the face, across = from the forehead to the jaw
    ang = 0.92                                       # (pointing down-forward)
    ca, sa = math.cos(ang), math.sin(ang)
    ox, oy = poll[0] + hr * 0.05, poll[1] + hr * 0.12

    def Q(u, v):                                     # u along the face (0 = poll, 1 = muzzle), v across (+ = forehead side)
        L, W = hr * 1.75, hr * 0.62
        x, y = u * L, -v * W
        return (ox + x * ca + y * sa, oy + x * sa - y * ca)
    face = catmull([Q(-0.05, 0.2), Q(0.1, 0.45), Q(0.45, 0.42), Q(0.8, 0.36), Q(1.0, 0.25), Q(1.04, -0.05), Q(0.98, -0.35),
                    Q(0.75, -0.42), Q(0.45, -0.55), Q(0.22, -0.95), Q(0.0, -0.7)], True, 8)
    # the ears (behind the face): two tall points at the poll, the far one darker
    for k, (u, v) in enumerate(((0.02, 0.25), (0.06, 0.05))):
        bx, by = Q(u, v)
        tip = (bx - hr * 0.05, by - hr * 0.75)
        ear = catmull([(bx - hr * 0.16, by + hr * 0.05), tip, (bx + hr * 0.16, by + hr * 0.05)], True, 6)
        c.poly(ear, shade(col, 0.85 if k == 0 else 1.0), INK, 1.6)
        if k == 1:
            c.poly(catmull([(bx - hr * 0.08, by), (tip[0], tip[1] + hr * 0.2), (bx + hr * 0.08, by)], True, 5), shade(col, 0.6), None, 0)
    if mouth == "open":
        c.poly(catmull([Q(0.84, -0.2), Q(1.0, -0.05), Q(0.98, -0.42), Q(0.84, -0.42)], True, 5), (110, 40, 44), INK, 1.2)
    c.poly(face, col, INK, 2.2)

    def shades(l):
        l.ellipse(*Q(0.3, -0.55), hr * 0.42, hr * 0.32, rgba(dark, 120), None, 0, rot=ang)        # the round cheek
        l.ellipse(*Q(0.98, -0.1), hr * 0.32, hr * 0.36, (78, 58, 52), None, 0, rot=ang)           # the dark soft muzzle
        l.poly([Q(0.05, 0.05), Q(0.05, 0.22), Q(0.85, 0.2), Q(0.85, 0.05)], (250, 248, 240), None, 0)  # the white blaze
    c.clipped(face, shades)
    c.line(catmull([Q(0.22, -0.95), Q(0.45, -0.62), Q(0.62, -0.5)], False, 6), rgba(shade(col, 0.55)), 1.4)    # the jaw line
    nx, ny = Q(0.92, 0.1)
    c.ellipse(nx, ny, hr * 0.1, hr * 0.06, (20, 16, 16), None, 0, rot=ang)                       # the nostril
    c.line([Q(0.9, -0.32), Q(1.0, -0.3)], INK, 1.4)                                               # the mouth line
    # the eye: large and dark, high on the side of the face, under a brow
    ex, ey = Q(0.22, -0.05)
    _eye(c, ex, ey, hr * 0.16, (60, 36, 22))
    c.line(catmull([(ex - hr * 0.2, ey - hr * 0.16), (ex, ey - hr * 0.24), (ex + hr * 0.18, ey - hr * 0.14)], False, 5), INK, 1.3)
    # the mane: a dark band ON the crest, from the poll to the withers, with its locks falling a little down the
    # near side and its edge ragged (it was drawn as stripes across the neck - a zebra)
    band_top = crest[::-1]
    band_bot = [(x + hr * 0.16, y + hr * 0.30) for x, y in crest]
    c.poly(band_top + band_bot, mane_c, INK, 1.4)
    for k in range(1, len(crest) - 1, 2):
        x, y = crest[k]
        c.poly(catmull([(x + hr * 0.05, y + hr * 0.2), (x + hr * 0.28, y + hr * 0.42), (x + hr * 0.2, y + hr * 0.62), (x + hr * 0.12, y + hr * 0.3)], True, 5),
               mane_c, None, 0)
    for k in range(0, len(crest), 3):
        x, y = crest[k]
        c.line([(x + hr * 0.04, y + hr * 0.04), (x + hr * 0.12, y + hr * 0.24)], rgba((90, 70, 60)), 1.0)
    fx, fy = Q(0.04, 0.12)
    c.brush(catmull([(fx, fy - hr * 0.05), (fx + hr * 0.2, fy + hr * 0.2), (fx + hr * 0.18, fy + hr * 0.45)], False, 5), hr * 0.17, hr * 0.03, color=mane_c)

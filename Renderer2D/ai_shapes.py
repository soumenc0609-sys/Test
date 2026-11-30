"""
🤖 An object the optional AI DESIGNED, drawn by the studio's own code.

The AI (⚙ Settings → 🤖 AI, only while a key is saved there) never sends a picture: it answers with a list of plain
shapes - where each part of the thing is, and its colour. This file draws those shapes with the studio's own hand:
smooth edges, an ink line round every part in a darker tone of its colour, anti-aliased. So the finished drawing is
made here, by this code, like every other drawing of the studio.

    drawing = {"shapes": [
        {"t": "poly",    "pts": [[x, y], ...], "fill": "#8a5a2b", "smooth": true, "line": true, "a": 1.0},
        {"t": "ellipse", "c": [x, y], "r": [rx, ry], "rot": 0, "fill": "#f1c40f"},
        {"t": "line",    "pts": [[x, y], ...], "w": 10, "color": "#3a2a1a", "smooth": false}]}

The sheet is 1000 x 1000, x to the right, y DOWN; the shapes are painted in the order given (back to front).
Anything that cannot be read is left out - a bad shape never stops the drawing.
"""
import math
import re

from PIL import Image, ImageDraw

SHEET = 1000
MAX_SHAPES = 200
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def _colour(v, fallback=None):
    if isinstance(v, str) and _HEX.match(v.strip()):
        v = v.strip()
        return (int(v[1:3], 16), int(v[3:5], 16), int(v[5:7], 16))
    return fallback


def _num(v, lo, hi, fallback=None):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return fallback
    if f != f or f in (float("inf"), float("-inf")):
        return fallback
    return max(lo, min(hi, f))


def _points(v, least, far=SHEET):
    out = []
    if not isinstance(v, list):
        return None
    for p in v[:400]:
        if not isinstance(p, (list, tuple)) or len(p) < 2:
            continue
        x, y = _num(p[0], -300, far + 300), _num(p[1], -300, far + 300)
        if x is None or y is None:
            continue
        if not out or (abs(out[-1][0] - x) > 1e-6 or abs(out[-1][1] - y) > 1e-6):
            out.append((x, y))
    return out if len(out) >= least else None


def _spline(pts, closed, steps=10):
    """a smooth curve through the points (Catmull-Rom)"""
    n = len(pts)
    if n < 3:
        return list(pts)
    out = []
    last = n if closed else n - 1
    for i in range(last):
        if closed:
            p0, p1, p2, p3 = pts[(i - 1) % n], pts[i], pts[(i + 1) % n], pts[(i + 2) % n]
        else:
            p0, p1, p2, p3 = pts[max(0, i - 1)], pts[i], pts[i + 1], pts[min(n - 1, i + 2)]
        for s in range(steps):
            t = s / float(steps)
            t2, t3 = t * t, t * t * t
            out.append(tuple(
                0.5 * ((2 * p1[k]) + (-p0[k] + p2[k]) * t + (2 * p0[k] - 5 * p1[k] + 4 * p2[k] - p3[k]) * t2
                       + (-p0[k] + 3 * p1[k] - 3 * p2[k] + p3[k]) * t3) for k in (0, 1)))
    if not closed:
        out.append(pts[-1])
    return out


def _ink(rgb):
    """the line round a part: a much darker tone of its own colour (never plain black)"""
    return (int(rgb[0] * 0.34 + 8), int(rgb[1] * 0.30 + 6), int(rgb[2] * 0.30 + 6))


def render(drawing, ss=2, ink_width=5.0, size=None, max_shapes=MAX_SHAPES):
    """the drawing on a see-through sheet (RGBA, SHEET x SHEET); None when nothing could be drawn.
    `size` = (width, height): a wider sheet, for a whole place (🏞 a background the AI designed) - its shapes use
    x 0..width, y 0..height; `max_shapes`: how many shapes are painted at most (a place has many more than a thing)"""
    shapes = drawing.get("shapes") if isinstance(drawing, dict) else None
    if not isinstance(shapes, list):
        return None
    W, H = (int(size[0]), int(size[1])) if size else (SHEET, SHEET)
    FAR = max(W, H)
    S = (W * ss, H * ss)
    sheet = Image.new("RGBA", S, (0, 0, 0, 0))
    drawn = 0

    def up(pts):
        return [(x * ss, y * ss) for x, y in pts]

    for sh in shapes[:max_shapes]:
        if not isinstance(sh, dict):
            continue
        kind = str(sh.get("t") or "").lower()
        alpha = int(round(255 * (_num(sh.get("a"), 0.05, 1.0, 1.0))))
        outline = None
        width = 0
        if kind == "ellipse":
            c, r = sh.get("c"), sh.get("r")
            if not (isinstance(c, list) and isinstance(r, list) and len(c) >= 2 and len(r) >= 2):
                continue
            cx, cy = _num(c[0], -300, FAR + 300), _num(c[1], -300, FAR + 300)
            rx, ry = _num(r[0], 1, FAR), _num(r[1], 1, FAR)
            if None in (cx, cy, rx, ry):
                continue
            rot = math.radians(_num(sh.get("rot"), -360, 360, 0.0))
            co, si = math.cos(rot), math.sin(rot)
            pts = []
            for i in range(72):
                a = 2 * math.pi * i / 72
                ex, ey = rx * math.cos(a), ry * math.sin(a)
                pts.append((cx + ex * co - ey * si, cy + ex * si + ey * co))
            fill = _colour(sh.get("fill"))
            closed = True
        elif kind in ("poly", "polygon"):
            pts = _points(sh.get("pts"), 3, FAR)
            if pts is None:
                continue
            if sh.get("smooth"):
                pts = _spline(pts, True)
            fill = _colour(sh.get("fill"))
            closed = True
        elif kind in ("line", "polyline"):
            pts = _points(sh.get("pts"), 2, FAR)
            if pts is None:
                continue
            if sh.get("smooth"):
                pts = _spline(pts, False)
            fill = None
            outline = _colour(sh.get("color")) or _colour(sh.get("fill")) or (40, 30, 26)
            width = _num(sh.get("w"), 1, 120, 6.0)
            closed = False
        else:
            continue
        if closed:
            if fill is None:
                continue
            if sh.get("line", True) is not False and alpha > 200:
                outline = _ink(fill)
                width = ink_width
        # (a part that is partly see-through is painted on a sheet of its own and laid over the rest)
        target = sheet if alpha == 255 else Image.new("RGBA", S, (0, 0, 0, 0))
        d = ImageDraw.Draw(target)
        P = up(pts)
        if closed:
            d.polygon(P, fill=fill + (255,))
        if outline is not None and width > 0:
            w = max(1, int(round(width * ss)))
            d.line(P + [P[0]] if closed else P, fill=outline + (255,), width=w, joint="curve")
            if not closed:                                   # round ends, like a brush
                for x, y in (P[0], P[-1]):
                    d.ellipse((x - w / 2, y - w / 2, x + w / 2, y + w / 2), fill=outline + (255,))
        if target is not sheet:
            target.putalpha(target.getchannel("A").point(lambda v: v * alpha // 255))
            sheet.alpha_composite(target)
        drawn += 1
    if drawn == 0:
        return None
    out = sheet.resize((W, H), Image.LANCZOS)
    return out if out.getbbox() is not None else None

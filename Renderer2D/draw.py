"""
Small vector-drawing toolkit on top of Pillow (no other libraries needed).

Everything is drawn super-sampled (several pixels per unit) and shrunk at the end, which gives smooth,
anti-aliased ink lines like a hand-drawn 2D cartoon.
"""
import math

from PIL import Image, ImageChops, ImageDraw, ImageFilter

INK = (24, 16, 14, 255)
# outline width factor for the whole video (the comic caricature look draws with thick ink lines)
INK_K = 1.0


# ----------------------------------------------------------------------------- colours
def hex_rgb(h, fallback=(200, 140, 90)):
    try:
        h = (h or "").lstrip("#")
        if len(h) != 6:
            return fallback
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    except Exception:
        return fallback


def rgba(c, a=255):
    return (int(c[0]), int(c[1]), int(c[2]), a)


def mix(a, b, t):
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


def shade(c, k=0.78, cool=True):
    """cel-shade colour: darker and a little cooler (looks painted, not grey)"""
    r, g, b = c[:3]
    d = (r * k, g * k * 0.98, b * k * (1.06 if cool else 1.0))
    return tuple(max(0, min(255, int(v))) for v in d)


def light(c, k=0.25):
    return mix(c, (255, 250, 240), k)


# ----------------------------------------------------------------------------- geometry
def catmull(points, closed=True, steps=10):
    """smooth curve through the points"""
    pts = list(points)
    n = len(pts)
    if n < 3:
        return pts
    out = []
    rng = range(n) if closed else range(n - 1)
    for i in rng:
        p0 = pts[(i - 1) % n] if closed else pts[max(i - 1, 0)]
        p1 = pts[i]
        p2 = pts[(i + 1) % n] if closed else pts[min(i + 1, n - 1)]
        p3 = pts[(i + 2) % n] if closed else pts[min(i + 2, n - 1)]
        for s in range(steps):
            t = s / steps
            t2, t3 = t * t, t * t * t
            x = 0.5 * ((2 * p1[0]) + (-p0[0] + p2[0]) * t + (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2 +
                       (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3)
            y = 0.5 * ((2 * p1[1]) + (-p0[1] + p2[1]) * t + (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2 +
                       (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3)
            out.append((x, y))
    if not closed:
        out.append(pts[-1])
    return out


def bezier(p0, p1, p2, p3=None, steps=16):
    out = []
    for s in range(steps + 1):
        t = s / steps
        if p3 is None:
            x = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t * t * p2[0]
            y = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t * t * p2[1]
        else:
            x = (1 - t) ** 3 * p0[0] + 3 * (1 - t) ** 2 * t * p1[0] + 3 * (1 - t) * t * t * p2[0] + t ** 3 * p3[0]
            y = (1 - t) ** 3 * p0[1] + 3 * (1 - t) ** 2 * t * p1[1] + 3 * (1 - t) * t * t * p2[1] + t ** 3 * p3[1]
        out.append((x, y))
    return out


def ellipse_pts(cx, cy, rx, ry, n=48, rot=0.0):
    c, s = math.cos(rot), math.sin(rot)
    out = []
    for i in range(n):
        a = 2 * math.pi * i / n
        x, y = rx * math.cos(a), ry * math.sin(a)
        out.append((cx + x * c - y * s, cy + x * s + y * c))
    return out


def taper(points, w0, w1, wmid=None):
    """a brush stroke: polygon around a polyline whose width goes w0 -> (wmid) -> w1"""
    n = len(points)
    if n < 2:
        return []
    left, right = [], []
    for i, (x, y) in enumerate(points):
        if i == 0:
            dx, dy = points[1][0] - x, points[1][1] - y
        elif i == n - 1:
            dx, dy = x - points[i - 1][0], y - points[i - 1][1]
        else:
            dx, dy = points[i + 1][0] - points[i - 1][0], points[i + 1][1] - points[i - 1][1]
        ln = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / ln, dx / ln
        t = i / (n - 1)
        if wmid is None:
            w = w0 + (w1 - w0) * t
        else:
            w = w0 + (wmid - w0) * (t * 2) if t < 0.5 else wmid + (w1 - wmid) * ((t - 0.5) * 2)
        left.append((x + nx * w / 2, y + ny * w / 2))
        right.append((x - nx * w / 2, y - ny * w / 2))
    return left + right[::-1]


def offset_poly(points, dx, dy):
    return [(x + dx, y + dy) for x, y in points]


def scale_poly(points, cx, cy, sx, sy=None):
    sy = sx if sy is None else sy
    return [(cx + (x - cx) * sx, cy + (y - cy) * sy) for x, y in points]


# ----------------------------------------------------------------------------- canvas
class Canvas:
    """A drawing surface in 'units'. bbox = (x0, y0, x1, y1) in units; ppu = final pixels per unit."""

    def __init__(self, bbox, ppu, ss=3):
        self.x0, self.y0, self.x1, self.y1 = bbox
        self.ppu = ppu
        self.ss = ss
        self.k = ppu * ss
        self.w = max(2, int(math.ceil((self.x1 - self.x0) * self.k)))
        self.h = max(2, int(math.ceil((self.y1 - self.y0) * self.k)))
        self.img = Image.new("RGBA", (self.w, self.h), (0, 0, 0, 0))
        self.d = ImageDraw.Draw(self.img)

    # unit -> super-sampled pixel
    def P(self, pts):
        return [((x - self.x0) * self.k, (y - self.y0) * self.k) for x, y in pts]

    def W(self, w):
        return max(1, int(round(w * self.k * INK_K)))

    def poly(self, pts, fill=None, ink=INK, width=2.0):
        if len(pts) < 3:
            return
        pp = self.P(pts)
        if fill is not None:
            self.d.polygon(pp, fill=rgba(fill) if len(fill) == 3 else fill)
        if ink is not None and width > 0:
            self.d.line(pp + [pp[0]], fill=ink, width=self.W(width), joint="curve")
            r = self.W(width) / 2
            for x, y in pp[:1]:
                self.d.ellipse((x - r, y - r, x + r, y + r), fill=ink)

    def line(self, pts, ink=INK, width=2.0, caps=True):
        if len(pts) < 2:
            return
        pp = self.P(pts)
        self.d.line(pp, fill=ink, width=self.W(width), joint="curve")
        if caps:
            r = self.W(width) / 2
            for x, y in (pp[0], pp[-1]):
                self.d.ellipse((x - r, y - r, x + r, y + r), fill=ink)

    def brush(self, pts, w0, w1, wmid=None, color=INK):
        poly = taper(pts, w0, w1, wmid)
        if poly:
            self.d.polygon(self.P(poly), fill=rgba(color) if len(color) == 3 else color)

    def circle(self, cx, cy, r, fill=None, ink=INK, width=1.5):
        self.poly(ellipse_pts(cx, cy, r, r, 40), fill, ink, width)

    def ellipse(self, cx, cy, rx, ry, fill=None, ink=INK, width=1.5, rot=0.0):
        self.poly(ellipse_pts(cx, cy, rx, ry, 48, rot), fill, ink, width)

    def clipped(self, clip_pts, draw_fn):
        """draw something (draw_fn(canvas)) but only where clip_pts is (for cel shading / patterns)"""
        layer = Canvas((self.x0, self.y0, self.x1, self.y1), self.ppu, self.ss)
        draw_fn(layer)
        mask = Image.new("L", (self.w, self.h), 0)
        ImageDraw.Draw(mask).polygon(self.P(clip_pts), fill=255)
        a = ImageChops.multiply(layer.img.getchannel("A"), mask)
        layer.img.putalpha(a)
        self.img.alpha_composite(layer.img)

    def paste(self, other):
        self.img.alpha_composite(other.img)

    def result(self):
        """final anti-aliased image (RGBA) at ppu pixels per unit"""
        w = max(1, int(round(self.w / self.ss)))
        h = max(1, int(round(self.h / self.ss)))
        prem = self.img.convert("RGBa").resize((w, h), Image.LANCZOS)
        return prem.convert("RGBA")

    def origin_px(self, x, y):
        """where unit point (x, y) lands in result() pixels"""
        return ((x - self.x0) * self.ppu, (y - self.y0) * self.ppu)


def soft(img, radius):
    return img.filter(ImageFilter.GaussianBlur(radius))

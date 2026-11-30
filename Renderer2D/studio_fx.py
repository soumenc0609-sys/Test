"""
Procedural effects for the 🎞 Editing Studio: drawn fresh for every frame from the time alone (no state), so a
still in the preview and the same moment in the exported video are identical.

Each effect: fn(img, t, p, ctx) -> img
    img  float32 RGB 0..1 (H, W, 3)          t    seconds since the effect clip started
    p    the clip's settings: intensity 0..1, x / y 0..1 (where), size 0..1, color "#rrggbb", speed, seed, angle
    ctx  {"fps", "dur" (the clip's length), "prev" (callable: the picture under the effect a moment earlier)}
"""
import math

import cv2
import numpy as np

LUMA = np.array([0.2126, 0.7152, 0.0722], np.float32)


# ---------------------------------------------------------------- helpers
def h32(a):
    """integer hash (numpy uint32 arrays) - the same in every run"""
    a = np.atleast_1d(np.asarray(a, dtype=np.uint32))
    with np.errstate(over="ignore"):
        a = (a ^ np.uint32(61)) ^ (a >> np.uint32(16))
        a = a * np.uint32(9)
        a = a ^ (a >> np.uint32(4))
        a = a * np.uint32(0x27d4eb2d)
        a = a ^ (a >> np.uint32(15))
    return a


def rnd(seed, i, k=0):
    """deterministic random 0..1 for particle i (array), stream k"""
    scalar = np.ndim(i) == 0
    i = np.atleast_1d(np.asarray(i, dtype=np.int64))
    v = (h32((i * 7919 + k * 104729 + int(seed) * 15485863) & 0xffffffff) & np.uint32(0xffffff)).astype(np.float64) / float(0x1000000)
    return float(v[0]) if scalar else v


def color(p, default):
    c = (p.get("color") or default).lstrip("#")
    try:
        return np.array([int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)], np.float32) / 255.0
    except Exception:
        c = default.lstrip("#")
        return np.array([int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)], np.float32) / 255.0


def P(p, key, default):
    v = p.get(key)
    try:
        return float(v) if v is not None and v != "" else default
    except (TypeError, ValueError):
        return default


def screen(img, light):
    return 1 - (1 - img) * (1 - np.clip(light, 0, 1))


def over(img, rgb, alpha):
    """rgb over img by alpha – img + (rgb − img)·a, worked in place on one new picture (was three)"""
    a = np.clip(alpha, 0, 1).astype(np.float32, copy=False)
    if a.ndim == 2:
        a = a[..., None]
    out = np.subtract(rgb, img, dtype=np.float32)
    if out.shape != np.broadcast_shapes(np.shape(img), np.shape(rgb), a.shape):
        out = np.ascontiguousarray(np.broadcast_to(out, np.broadcast_shapes(np.shape(img), np.shape(rgb), a.shape)))
    out *= a
    out += img
    return out


_grid_cache = {}


def grid(h, w):
    key = (h, w)
    if key not in _grid_cache:
        y, x = np.mgrid[0:h, 0:w].astype(np.float32)
        _grid_cache[key] = (x, y)
        if len(_grid_cache) > 6:
            _grid_cache.pop(next(iter(_grid_cache)))
    return _grid_cache[key]


def radial(h, w, cx, cy, r):
    """1 at (cx, cy) falling to 0 at distance r (pixels), smooth"""
    x, y = grid(h, w)
    d = np.sqrt((x - cx) ** 2 + (y - cy) ** 2) / max(1.0, r)
    v = np.clip(1 - d, 0, 1)
    return v * v * (3 - 2 * v)


def glow_layer(h, w, scale=0.5):
    """a black low-resolution buffer to draw light into (blurred and scaled up later)"""
    return np.zeros((max(2, int(h * scale)), max(2, int(w * scale)), 3), np.float32)


def up(buf, h, w, blur=0.0):
    if blur > 0:
        buf = cv2.GaussianBlur(buf, (0, 0), blur)
    return cv2.resize(buf, (w, h), interpolation=cv2.INTER_LINEAR)


def tup(c):
    return tuple(float(v) for v in c)


_noise_cache = {}


def noise_tex(h, w, seed, cells=(6, 11), octaves=3):
    """smooth cloudy noise, twice as wide as the picture (it drifts sideways), values 0..1"""
    key = (h, w, seed, cells, octaves)
    if key in _noise_cache:
        return _noise_cache[key]
    rng = np.random.default_rng(seed)
    tex = np.zeros((h, w * 2), np.float32)
    amp, tot = 1.0, 0.0
    ch, cw = cells
    for o in range(octaves):
        small = rng.random((ch * (2 ** o) + 1, cw * 2 * (2 ** o) + 1)).astype(np.float32)
        # make it wrap sideways
        small[:, -1] = small[:, 0]
        tex += cv2.resize(small, (w * 2, h), interpolation=cv2.INTER_CUBIC) * amp
        tot += amp
        amp *= 0.5
    tex = np.clip(tex / tot, 0, 1)
    tex = (tex - tex.min()) / max(1e-6, tex.max() - tex.min())
    _noise_cache[key] = tex
    if len(_noise_cache) > 6:
        _noise_cache.pop(next(iter(_noise_cache)))
    return tex


def drift(tex, w, offset):
    off = int(offset) % w
    return tex[:, off:off + w] if off + w <= tex.shape[1] else np.concatenate([tex[:, off:], tex[:, :off + w - tex.shape[1]]], axis=1)


def env(t, dur, fin=0.4, fout=0.4):
    """effect strength over the clip: soft start and end"""
    a = 1.0
    if fin > 0:
        a = min(a, max(0.0, t / fin))
    if fout > 0 and dur > 0:
        a = min(a, max(0.0, (dur - t) / fout))
    return a


# ---------------------------------------------------------------- environment
def fx_rain(img, t, p, ctx, darken=True):
    h, w = img.shape[:2]
    s = h / 1080
    k = P(p, "intensity", 0.6)
    seed = int(P(p, "seed", 7))
    n = int(120 + 900 * k)
    ang = math.radians(P(p, "angle", 12))
    i = np.arange(n)
    speed = (1.6 + rnd(seed, i, 1) * 1.0) * h * P(p, "speed", 1.0)       # pixels per second
    length = (28 + rnd(seed, i, 2) * 40) * s
    span = h + length + 80 * s
    y = (rnd(seed, i, 3) * span + t * speed) % span - length
    x = rnd(seed, i, 4) * (w * 1.3) - w * 0.15 + (y + length) * math.tan(ang)
    dx, dy = math.sin(ang), math.cos(ang)
    layer = np.zeros((h, w), np.float32)
    bright = 0.25 + 0.5 * rnd(seed, i, 5)
    th = max(1, int(round(1.4 * s)))
    for xi, yi, li, bi in zip(x, y, length, bright):
        cv2.line(layer, (int(xi), int(yi)), (int(xi + dx * li), int(yi + dy * li)), float(bi), th, cv2.LINE_AA)
    layer = cv2.GaussianBlur(layer, (0, 0), 0.6 * s + 0.3)
    out = img
    if darken:
        out = out * (1 - 0.22 * k) + np.array([0.02, 0.04, 0.08], np.float32) * 0.22 * k
    c = color(p, "#c8d6e6")
    return over(out, c, layer * (0.55 + 0.25 * k))


def fx_snow(img, t, p, ctx):
    h, w = img.shape[:2]
    s = h / 1080
    k = P(p, "intensity", 0.6)
    seed = int(P(p, "seed", 11))
    n = int(80 + 600 * k)
    i = np.arange(n)
    depth = rnd(seed, i, 1)
    speed = (0.06 + 0.12 * depth) * h * P(p, "speed", 1.0)
    span = h + 40 * s
    y = (rnd(seed, i, 2) * span + t * speed) % span - 20 * s
    x = (rnd(seed, i, 3) * w + np.sin(t * (0.6 + rnd(seed, i, 4)) + rnd(seed, i, 5) * 6.28) * 30 * s
         + t * P(p, "wind", 0.0) * 60 * s) % w
    r = (1.5 + 3.5 * depth) * s
    layer = np.zeros((h, w), np.float32)
    for xi, yi, ri, di in zip(x, y, r, depth):
        cv2.circle(layer, (int(xi), int(yi)), max(1, int(round(ri))), float(0.55 + 0.45 * di), -1, cv2.LINE_AA)
    layer = cv2.GaussianBlur(layer, (0, 0), 0.8 * s + 0.4)
    return over(img, color(p, "#ffffff"), layer)


def fx_fog(img, t, p, ctx, thin=False):
    h, w = img.shape[:2]
    k = P(p, "intensity", 0.5)
    tex = noise_tex(h, w, int(P(p, "seed", 3)), (4, 7), 3)
    tex2 = noise_tex(h, w, int(P(p, "seed", 3)) + 1, (3, 5), 2)
    sp = P(p, "speed", 1.0)
    n = drift(tex, w, t * w * 0.02 * sp) * 0.6 + drift(tex2, w, -t * w * 0.012 * sp + w * 0.4) * 0.4
    yy = np.linspace(0, 1, h, dtype=np.float32)[:, None]
    base = P(p, "y", 0.75 if thin else 0.6)
    if thin:        # mist: a band near the ground
        band = np.exp(-((yy - base) / 0.18) ** 2)
    else:           # fog: heavier towards the bottom, still some at the top
        band = np.clip(0.35 + (yy - (base - 0.6)) * 0.9, 0.2, 1.0)
    m = np.clip((n * 1.3 - 0.15), 0, 1) * band * k * (0.55 if thin else 0.85)
    return over(img, color(p, "#d7dde3"), m)


def fx_mist(img, t, p, ctx):
    return fx_fog(img, t, p, ctx, thin=True)


def fx_fire(img, t, p, ctx):
    """flames: tongues of fire (each a tapering, flickering teardrop) rising from a base, white-yellow at the
    bottom → orange → red at the tips, glowing, with sparks; the fire also lights its surroundings"""
    fh, fw = img.shape[:2]
    size = P(p, "size", 0.4)
    gcx, gcy = P(p, "x", 0.5) * fw, P(p, "y", 0.85) * fh
    # only the part of the frame the fire and its light reach
    reach = size * fh * 1.5
    x0, x1 = max(0, int(gcx - reach)), min(fw, int(gcx + reach))
    y0, y1 = max(0, int(gcy - reach * 1.2)), min(fh, int(gcy + reach * 0.6))
    if x1 - x0 < 4 or y1 - y0 < 4:
        return img
    out = img.copy()
    out[y0:y1, x0:x1] = _fire(np.ascontiguousarray(img[y0:y1, x0:x1]), t, p, gcx - x0, gcy - y0, fh)
    return out


def _fire(img, t, p, cx, cy, fh):
    h, w = img.shape[:2]
    k = P(p, "intensity", 0.7)
    size = P(p, "size", 0.4)
    seed = int(P(p, "seed", 5))
    sc = 0.5
    H_ = size * fh * (0.45 + 0.35 * k)           # flame height
    W_ = size * fh * 0.32                         # base width
    hh, ww = max(2, int(h * sc)), max(2, int(w * sc))
    heat = np.zeros((hh, ww), np.float32)
    n = int(9 + 10 * k)
    for j in range(n):
        u = (j + 0.5) / n
        bx = cx + (u - 0.5) * W_ * (0.9 + 0.2 * math.sin(t * 1.3 + j))
        centre = 1 - abs(u - 0.5) * 2               # middle tongues are the tallest
        life = 0.45 + 0.25 * float(rnd(seed, j, 1))
        ph = (t / life + float(rnd(seed, j, 2))) % 1.0
        # each tongue grows, licks up and breaks off; flicker by noise
        fl = 0.65 + 0.35 * math.sin(t * (9 + 5 * float(rnd(seed, j, 3))) + j * 2.1)
        ht = H_ * (0.35 + 0.65 * centre) * (0.75 + 0.35 * math.sin(ph * math.pi)) * fl
        wd = W_ / n * (1.6 + 0.8 * centre)
        sway = math.sin(t * 3.1 + j * 0.9) * wd * 0.6
        pts = []
        steps = 10
        for sidx in (1, -1):
            rng_ = range(steps + 1) if sidx == 1 else range(steps, -1, -1)
            for q in rng_:
                v = q / steps
                half = wd * (1 - v) ** 0.8 * (0.6 + 0.4 * math.sin(v * math.pi + 0.3)) * (1.0 if v < 0.9 else 0.5)
                x = bx + sway * v * v + math.sin(v * 5 - t * 8 + j) * wd * 0.25 * v + sidx * half
                y = cy - v * ht
                pts.append((x * sc, y * sc))
        cv2.fillPoly(heat, [np.array(pts, np.int32)], float(0.55 + 0.45 * centre), cv2.LINE_AA)
    # rising flakes that break off the tips
    for j in range(int(10 + 25 * k)):
        life = 0.6 + 0.5 * float(rnd(seed, j, 11))
        ph = (t / life + float(rnd(seed, j, 12))) % 1.0
        x = cx + (float(rnd(seed, j * 7 + int(t / life), 13)) - 0.5) * W_ * 0.8 + math.sin(ph * 6 + j) * W_ * 0.1
        y = cy - H_ * (0.4 + 0.9 * ph)
        r = max(1.0, W_ * 0.05 * (1 - ph)) * sc
        cv2.circle(heat, (int(x * sc), int(y * sc)), int(r), float(0.5 * (1 - ph)), -1, cv2.LINE_AA)
    heat = cv2.GaussianBlur(heat, (0, 0), max(1.0, W_ * sc * 0.04))
    # hotter at the bottom of the fire
    yy = (np.arange(hh, dtype=np.float32)[:, None] / sc)
    hot = np.clip(1 - (cy - yy) / max(1.0, H_), 0, 1)
    tempr = np.clip(heat * (0.55 + 0.6 * hot), 0, 1.2)
    # temperature → colour (black body-ish)
    r_ = np.clip(tempr * 2.2, 0, 1)
    g_ = np.clip(tempr * 1.6 - 0.35, 0, 1)
    b_ = np.clip(tempr * 2.0 - 1.35, 0, 1)
    flame = np.dstack([r_, g_, b_])
    a = np.clip(heat * 2.4, 0, 1)
    glow_s = cv2.resize(flame, (max(2, ww // 2), max(2, hh // 2)), interpolation=cv2.INTER_AREA)
    glow = cv2.resize(cv2.GaussianBlur(glow_s, (0, 0), max(1.0, W_ * 0.25 * sc / 2)), (w, h), interpolation=cv2.INTER_LINEAR)
    flame = cv2.resize(flame, (w, h), interpolation=cv2.INTER_LINEAR)
    a = cv2.resize(a, (w, h), interpolation=cv2.INTER_LINEAR)[..., None]
    out = img * (1 - a * 0.85) + flame * a
    out = out + glow * 0.55 * k
    # the fire lights its surroundings (flickering)
    fl = 0.8 + 0.2 * math.sin(t * 17.0) * math.sin(t * 7.3 + 1.0)
    out = out + radial(h, w, cx, cy - H_ * 0.3, size * fh * 1.5)[..., None] * np.array([1.0, 0.45, 0.12], np.float32) * 0.2 * k * fl
    return np.clip(out, 0, 1)


def particles_plume(img, t, p, ctx, fire=False):
    """smoke (grey, slow, growing) or fire (hot colours, fast, shrinking) rising from (x, y)"""
    h, w = img.shape[:2]
    k = P(p, "intensity", 0.7)
    size = P(p, "size", 0.4)
    seed = int(P(p, "seed", 5 if fire else 9))
    cx, cy = P(p, "x", 0.5) * w, P(p, "y", 0.85) * h
    sc = 0.5
    buf = glow_layer(h, w, sc)
    alpha = np.zeros(buf.shape[:2], np.float32)
    n = int((90 + 160 * k) if fire else (35 + 70 * k))
    life = (0.55 + 0.35 * (1 - k)) if fire else 3.2
    i = np.arange(n)
    ph = rnd(seed, i, 1)
    cyc = np.floor(t / life + ph)
    u = (t / life + ph) - cyc
    ri = lambda kk: rnd(seed, i * 31 + cyc.astype(np.int64) % 1000, kk)
    base_w = size * h * (0.16 if fire else 0.1)
    rise = size * h * (0.55 if fire else 1.1)
    x0 = cx + (ri(2) - 0.5) * base_w * (1 - u * (0.6 if fire else -0.8))
    wob = np.sin(u * (7 if fire else 3) + ri(3) * 6.28 + t * (3 if fire else 0.6)) * (base_w * (0.25 if fire else 0.6)) * u
    xs = x0 + wob + (u * u * size * h * 0.25 * P(p, "wind", 0.0))
    ys = cy - u * rise * (0.7 + 0.5 * ri(4))
    if fire:
        rad = base_w * (0.42 - 0.3 * u) * (0.7 + 0.6 * ri(5))
    else:
        rad = base_w * (0.35 + 1.4 * u) * (0.7 + 0.6 * ri(5))
    for j in np.argsort(-u):        # oldest first: young ones on top
        uu = float(u[j])
        x, y, r = float(xs[j]) * sc, float(ys[j]) * sc, max(1.0, float(rad[j]) * sc)
        if fire:
            # white-yellow core → orange → red → dark red
            if uu < 0.18:
                c = (1.0, 0.95, 0.7)
            elif uu < 0.45:
                c = (1.0, 0.62, 0.16)
            elif uu < 0.75:
                c = (0.95, 0.28, 0.05)
            else:
                c = (0.45, 0.08, 0.02)
            a = (1 - uu) ** 1.3 * min(1.0, uu * 12)
            cv2.circle(buf, (int(x), int(y)), int(r), tuple(v * a * 0.55 for v in c), -1, cv2.LINE_AA)
        else:
            # soft puffs that add up (each one drawn into its own small patch)
            a = (1 - uu) * min(1.0, uu * 5) * 0.55
            ri_ = int(r) + 2
            x0, y0 = int(x) - ri_, int(y) - ri_
            xa, ya = max(0, x0), max(0, y0)
            xb, yb = min(alpha.shape[1], int(x) + ri_ + 1), min(alpha.shape[0], int(y) + ri_ + 1)
            if xb <= xa or yb <= ya:
                continue
            patch = np.zeros((yb - ya, xb - xa), np.float32)
            cv2.circle(patch, (int(x) - xa, int(y) - ya), int(r), a, -1, cv2.LINE_AA)
            reg = alpha[ya:yb, xa:xb]
            alpha[ya:yb, xa:xb] = reg + patch * (1 - reg)
    if fire:
        light = up(buf, h, w, blur=2.0 * h / 1080 * sc + 1.5)
        core = up(buf, h, w, blur=0.6)
        out = img + light * (0.9 * k) + core * 0.6
        # the fire lights its surroundings (flickering)
        fl = 0.75 + 0.25 * math.sin(t * 17.0) * math.sin(t * 7.3 + 1.0)
        out = out + radial(h, w, cx, cy - rise * 0.25, size * h * 1.4)[..., None] * np.array([1.0, 0.5, 0.15], np.float32) * 0.22 * k * fl
        return np.clip(out, 0, 1)
    a = up(alpha, h, w, blur=6.0 * sc * h / 1080 + 2)
    a = np.clip(a * (0.8 + 0.6 * k), 0, 0.92)
    return over(img, color(p, "#8a8a8a"), a)


def fx_smoke(img, t, p, ctx):
    return particles_plume(img, t, p, ctx, fire=False)


def fx_dust(img, t, p, ctx):
    h, w = img.shape[:2]
    s = h / 1080
    k = P(p, "intensity", 0.5)
    seed = int(P(p, "seed", 13))
    n = int(60 + 220 * k)
    i = np.arange(n)
    x = (rnd(seed, i, 1) * w + t * (8 + 30 * rnd(seed, i, 2)) * s * P(p, "speed", 1.0)
         + np.sin(t * 0.7 + rnd(seed, i, 3) * 6.28) * 20 * s) % w
    y = (rnd(seed, i, 4) * h + np.sin(t * 0.5 + rnd(seed, i, 5) * 6.28) * 25 * s) % h
    layer = np.zeros((h, w), np.float32)
    for xi, yi, bi in zip(x, y, rnd(seed, i, 6)):
        cv2.circle(layer, (int(xi), int(yi)), max(1, int(1.6 * s)), float(0.3 + 0.6 * bi), -1, cv2.LINE_AA)
    layer = cv2.GaussianBlur(layer, (0, 0), 0.9 * s + 0.3)
    c = color(p, "#f2d9a6")
    out = img * (1 - 0.06 * k) + c * 0.06 * k     # a warm haze
    return over(out, c, layer * 0.8)


def fx_wind(img, t, p, ctx):
    h, w = img.shape[:2]
    s = h / 1080
    k = P(p, "intensity", 0.5)
    seed = int(P(p, "seed", 17))
    n = int(15 + 50 * k)
    i = np.arange(n)
    span = w * 1.6
    x = (rnd(seed, i, 1) * span + t * (900 + 600 * rnd(seed, i, 2)) * s * P(p, "speed", 1.0)) % span - w * 0.3
    y = rnd(seed, i, 3) * h
    ln = (120 + 220 * rnd(seed, i, 4)) * s
    layer = np.zeros((h, w), np.float32)
    for xi, yi, li in zip(x, y, ln):
        pts = np.array([[xi + d, yi + math.sin((xi + d) / (90 * s)) * 6 * s] for d in np.linspace(0, li, 8)], np.int32)
        cv2.polylines(layer, [pts], False, 0.35, max(1, int(1.2 * s)), cv2.LINE_AA)
    layer = cv2.GaussianBlur(layer, (0, 0), 1.2 * s + 0.4)
    out = over(img, color(p, "#ffffff"), layer * k)
    if k > 0.3:
        out = fx_leaves(out, t, dict(p, intensity=k * 0.5, speed=3.0, wind=1.0), ctx)
    return out


def fx_leaves(img, t, p, ctx):
    h, w = img.shape[:2]
    s = h / 1080
    k = P(p, "intensity", 0.5)
    seed = int(P(p, "seed", 19))
    n = int(8 + 40 * k)
    i = np.arange(n)
    sp = P(p, "speed", 1.0)
    span = h + 80 * s
    y = (rnd(seed, i, 1) * span + t * (60 + 60 * rnd(seed, i, 2)) * s * sp) % span - 40 * s
    x = (rnd(seed, i, 3) * w + np.sin(t * (1.2 + rnd(seed, i, 4)) + rnd(seed, i, 5) * 6.28) * 60 * s
         + t * P(p, "wind", 0.2) * 220 * s * sp) % (w + 60 * s) - 30 * s
    rot = (t * (90 + 160 * rnd(seed, i, 6)) + rnd(seed, i, 7) * 360) % 360
    palette = [(0.85, 0.45, 0.1), (0.75, 0.25, 0.05), (0.55, 0.6, 0.12), (0.9, 0.7, 0.15), (0.35, 0.5, 0.12)]
    out = img.copy()
    for j in range(n):
        c = palette[int(rnd(seed, j, 8) * len(palette)) % len(palette)]
        a = (int(14 * s * (0.7 + 0.6 * rnd(seed, j, 9))), int(6 * s * (0.7 + 0.6 * rnd(seed, j, 10))))
        squash = abs(math.cos(math.radians(rot[j] * 2)))
        cv2.ellipse(out, (int(x[j]), int(y[j])), (max(2, a[0]), max(1, int(a[1] * (0.3 + 0.7 * squash)))), float(rot[j]), 0, 360,
                    c, -1, cv2.LINE_AA)
        cv2.ellipse(out, (int(x[j]), int(y[j])), (max(2, a[0]), max(1, int(a[1] * (0.3 + 0.7 * squash)))), float(rot[j]), 0, 360,
                    tuple(v * 0.5 for v in c), max(1, int(s)), cv2.LINE_AA)
    return out


def fx_insects(img, t, p, ctx):
    h, w = img.shape[:2]
    s = h / 1080
    k = P(p, "intensity", 0.5)
    seed = int(P(p, "seed", 23))
    n = int(6 + 30 * k)
    cx, cy, sz = P(p, "x", 0.5) * w, P(p, "y", 0.4) * h, P(p, "size", 0.3) * h
    out = img.copy()
    c = tup(color(p, "#141414"))
    for j in range(n):
        f1, f2 = 0.7 + rnd(seed, j, 1) * 1.6, 0.9 + rnd(seed, j, 2) * 1.8
        x = cx + math.sin(t * f1 * 2.1 + rnd(seed, j, 3) * 6.28) * sz * 0.8 + math.sin(t * 9.0 + j) * 4 * s
        y = cy + math.sin(t * f2 * 1.7 + rnd(seed, j, 4) * 6.28) * sz * 0.4 + math.cos(t * 11.0 + j) * 4 * s
        cv2.circle(out, (int(x), int(y)), max(1, int(2.0 * s)), c, -1, cv2.LINE_AA)
        # wings: a faint blur flicker
        if int(t * 30 + j) % 2:
            cv2.circle(out, (int(x), int(y - 2 * s)), max(1, int(3 * s)), tuple(0.5 * v + 0.25 for v in c), 1, cv2.LINE_AA)
    return out


def fx_fireflies(img, t, p, ctx):
    h, w = img.shape[:2]
    s = h / 1080
    k = P(p, "intensity", 0.6)
    seed = int(P(p, "seed", 29))
    n = int(10 + 50 * k)
    sc = 0.5
    buf = glow_layer(h, w, sc)
    c = color(p, "#d8ff6a")
    for j in range(n):
        bx, by = rnd(seed, j, 1) * w, (0.35 + 0.6 * rnd(seed, j, 2)) * h
        x = bx + math.sin(t * (0.3 + 0.4 * rnd(seed, j, 3)) + j) * 60 * s
        y = by + math.sin(t * (0.25 + 0.4 * rnd(seed, j, 4)) + j * 1.7) * 35 * s
        b = max(0.0, math.sin(t * (1.2 + 1.5 * rnd(seed, j, 5)) + rnd(seed, j, 6) * 6.28)) ** 3
        if b < 0.02:
            continue
        cv2.circle(buf, (int(x * sc), int(y * sc)), max(1, int(3.5 * s * sc)), tup(c * b), -1, cv2.LINE_AA)
    glow = up(buf, h, w, blur=5 * s * sc + 1)
    core = up(buf, h, w, blur=0.5)
    return np.clip(img + glow * 2.2 + core * 1.2, 0, 1)


def lightning_times(seed, dur):
    """when the strikes happen in a clip of this length"""
    times, tt, j = [], 0.35, 0
    while tt < dur and j < 200:
        times.append(tt)
        tt += 2.2 + 3.5 * float(rnd(seed, j, 1))
        j += 1
    return times


def bolt(layer, x0, y0, y1, seed, s, depth=0):
    rng = np.random.default_rng(seed)
    pts = [(x0, y0)]
    x, y = x0, y0
    steps = 14
    for _ in range(steps):
        y += (y1 - y0) / steps
        x += rng.normal(0, 22 * s)
        pts.append((x, y))
        if depth < 2 and rng.random() < 0.18:
            bolt(layer, x, y, y + (y1 - y) * 0.5, int(rng.integers(1 << 30)), s, depth + 1)
    cv2.polylines(layer, [np.array(pts, np.int32)], False, 1.0 if depth == 0 else 0.6, max(1, int((3 - depth) * s)), cv2.LINE_AA)


def fx_lightning(img, t, p, ctx):
    h, w = img.shape[:2]
    s = h / 1080
    k = P(p, "intensity", 0.7)
    seed = int(P(p, "seed", 31))
    for j, st in enumerate(lightning_times(seed, max(ctx.get("dur", 5), 0.5))):
        dt = t - st
        if 0 <= dt < 0.45:
            # two quick flashes
            f = math.exp(-dt * 14) + (0.7 * math.exp(-(dt - 0.12) * 16) if dt > 0.12 else 0)
            out = img * (1 + 1.6 * f * k) + np.array([0.75, 0.82, 1.0], np.float32) * 0.35 * f * k
            if dt < 0.25:
                layer = np.zeros((h, w), np.float32)
                x0 = (0.15 + 0.7 * float(rnd(seed, j, 2))) * w if p.get("x") is None else P(p, "x", 0.5) * w
                bolt(layer, x0, -5, h * (0.45 + 0.25 * float(rnd(seed, j, 3))), seed * 100 + j, s)
                g = cv2.GaussianBlur(layer, (0, 0), 6 * s + 1)
                fade = 1 - dt / 0.25
                out = out + (g[..., None] * np.array([0.6, 0.7, 1.0], np.float32) * 1.5 + layer[..., None]) * fade * k
            return np.clip(out, 0, 1)
    return img


def fx_thunderstorm(img, t, p, ctx):
    k = P(p, "intensity", 0.7)
    out = img * (1 - 0.3 * k)
    out = fx_rain(out, t, dict(p, intensity=min(1.0, k + 0.2), angle=P(p, "angle", 18)), ctx, darken=False)
    return fx_lightning(out, t, p, ctx)


# ---------------------------------------------------------------- lighting
def fx_sunlight(img, t, p, ctx):
    h, w = img.shape[:2]
    k = P(p, "intensity", 0.6)
    c = color(p, "#ffd28a")
    cx, cy = P(p, "x", 0.12) * w, P(p, "y", 0.02) * h
    r = radial(h, w, cx, cy, max(w, h) * (0.6 + 0.6 * P(p, "size", 0.5)))[..., None]
    out = img * (1 + 0.08 * k * np.array([1.0, 0.6, -0.3], np.float32))
    out = screen(out, r * c * 0.75 * k)
    return fx_lightrays(np.clip(out, 0, 1), t, dict(p, intensity=k * 0.5, x=P(p, "x", 0.12), y=P(p, "y", 0.02)), ctx)


def fx_moonlight(img, t, p, ctx):
    h, w = img.shape[:2]
    k = P(p, "intensity", 0.6)
    c = color(p, "#b8ccff")
    l = (img @ LUMA)[..., None]
    out = img * (1 - 0.35 * k) + (l * c - img) * 0.35 * k      # darker and bluer
    cx, cy = P(p, "x", 0.8) * w, P(p, "y", 0.1) * h
    r = radial(h, w, cx, cy, max(w, h) * (0.5 + 0.5 * P(p, "size", 0.5)))[..., None]
    return np.clip(screen(out, r * c * 0.35 * k), 0, 1)


_ray_cache = {}


def fx_lightrays(img, t, p, ctx):
    h, w = img.shape[:2]
    k = P(p, "intensity", 0.6)
    c = color(p, "#fff1c9")
    cx, cy = P(p, "x", 0.2) * w, P(p, "y", 0.0) * h
    sc = 0.25
    hh, ww = max(2, int(h * sc)), max(2, int(w * sc))
    key = (hh, ww, round(cx), round(cy))
    if key not in _ray_cache:
        x, y = np.mgrid[0:hh, 0:ww].astype(np.float32)[::-1]
        ang = np.arctan2(y - cy * sc, x - cx * sc)
        d = np.sqrt((x - cx * sc) ** 2 + (y - cy * sc) ** 2) / max(hh, ww)
        _ray_cache[key] = (ang, d)
        if len(_ray_cache) > 6:
            _ray_cache.pop(next(iter(_ray_cache)))
    ang, d = _ray_cache[key]
    sp = P(p, "speed", 1.0)
    rays = (0.5 + 0.5 * np.sin(ang * 23 + t * 0.25 * sp)) * (0.5 + 0.5 * np.sin(ang * 37 - t * 0.17 * sp + 1.3)) \
        * (0.6 + 0.4 * np.sin(ang * 11 + t * 0.1 * sp))
    rays = np.clip(rays * 1.6 - 0.35, 0, 1) * np.clip(1 - d * 1.15, 0, 1) ** 1.6
    rays = cv2.GaussianBlur(rays.astype(np.float32), (0, 0), 1.5)
    light = cv2.resize(rays, (w, h), interpolation=cv2.INTER_LINEAR)[..., None] * c
    return np.clip(screen(img, light * 0.65 * k), 0, 1)


def fx_lensflare(img, t, p, ctx):
    h, w = img.shape[:2]
    k = P(p, "intensity", 0.6)
    c = color(p, "#ffe6b0")
    cx, cy = P(p, "x", 0.78) * w, P(p, "y", 0.18) * h
    sc = 0.5
    buf = glow_layer(h, w, sc)
    S = h * sc / 1080
    cv2.circle(buf, (int(cx * sc), int(cy * sc)), int(40 * S), tup(c * 1.0), -1, cv2.LINE_AA)
    cv2.circle(buf, (int(cx * sc), int(cy * sc)), int(140 * S), tup(c * 0.25), int(6 * S), cv2.LINE_AA)
    # streak
    cv2.line(buf, (int((cx - w * 0.4) * sc), int(cy * sc)), (int((cx + w * 0.4) * sc), int(cy * sc)), tup(c * 0.35), max(1, int(3 * S)), cv2.LINE_AA)
    # ghosts on the line through the middle
    mx, my = w / 2, h / 2
    ghosts = [(-0.4, 30, (0.6, 0.8, 1.0)), (-0.75, 18, (0.7, 1.0, 0.7)), (-1.1, 55, (1.0, 0.7, 0.9)), (0.35, 12, (1.0, 0.9, 0.6))]
    wob = 1 + 0.05 * math.sin(t * 1.3)
    for f, r, gc in ghosts:
        gx, gy = mx + (cx - mx) * f * wob, my + (cy - my) * f * wob
        cv2.circle(buf, (int(gx * sc), int(gy * sc)), int(r * S * 2), tuple(v * 0.18 for v in gc), -1, cv2.LINE_AA)
    light = up(buf, h, w, blur=6 * S + 1)
    return np.clip(screen(img, light * 1.4 * k), 0, 1)


def fx_glow(img, t, p, ctx):
    h, w = img.shape[:2]
    k = P(p, "intensity", 0.6)
    thr = 0.55 + 0.3 * (1 - P(p, "size", 0.5))
    l = img @ LUMA
    bright = img * np.clip((l - thr) / max(0.05, 1 - thr), 0, 1)[..., None]
    small = cv2.resize(bright, (max(2, w // 4), max(2, h // 4)), interpolation=cv2.INTER_AREA)
    small = cv2.GaussianBlur(small, (0, 0), max(2.0, h / 4 / 60))
    bloom = cv2.resize(small, (w, h), interpolation=cv2.INTER_LINEAR)
    tint = color(p, "#ffffff")
    return np.clip(screen(img, bloom * tint * 1.6 * k), 0, 1)


def fx_flash(img, t, p, ctx):
    k = P(p, "intensity", 0.8)
    f = math.exp(-t * 7.0) if t >= 0 else 0
    return np.clip(img + color(p, "#ffffff") * f * k, 0, 1)


def fx_shadow(img, t, p, ctx):
    """a soft dark patch (a shadow on the ground / a shadowed corner)"""
    h, w = img.shape[:2]
    k = P(p, "intensity", 0.6)
    cx, cy = P(p, "x", 0.5) * w, P(p, "y", 0.9) * h
    sz = P(p, "size", 0.3)
    m = np.zeros((h, w), np.float32)
    cv2.ellipse(m, (int(cx), int(cy)), (int(sz * w * 0.5), int(sz * h * 0.12)), 0, 0, 360, 1.0, -1, cv2.LINE_AA)
    m = cv2.GaussianBlur(m, (0, 0), max(2.0, sz * h * 0.05))
    return over(img, color(p, "#000000"), m * 0.75 * k)


def flicker(t, seed, amount):
    return 1 - amount * (0.5 + 0.5 * math.sin(t * 11.0 + seed) * math.sin(t * 5.7 + seed * 2) * math.sin(t * 23.0))


def fx_candlelight(img, t, p, ctx, fire=False):
    h, w = img.shape[:2]
    k = P(p, "intensity", 0.6)
    c = color(p, "#ffb35c" if not fire else "#ff8a3c")
    cx, cy = P(p, "x", 0.5) * w, P(p, "y", 0.65 if not fire else 1.0) * h
    f = flicker(t, P(p, "seed", 3), 0.25 if not fire else 0.35)
    r = radial(h, w, cx, cy, max(w, h) * (0.35 + 0.6 * P(p, "size", 0.5)) * (0.97 + 0.03 * f))[..., None]
    out = img * (1 - 0.45 * k * (1 - r))                         # dark away from the light
    out = out * (1 + r * (c - 0.5) * 0.9 * k * f)                # warm near it
    return np.clip(screen(out, r * c * 0.25 * k * f), 0, 1)


def fx_firelight(img, t, p, ctx):
    return fx_candlelight(img, t, p, ctx, fire=True)


def fx_reflection(img, t, p, ctx):
    """water: the picture above the line y mirrored below it, with ripples"""
    h, w = img.shape[:2]
    k = P(p, "intensity", 0.6)
    y0 = int(np.clip(P(p, "y", 0.7), 0.2, 0.98) * h)
    rows = h - y0
    if rows <= 1:
        return img
    yy = np.arange(rows, dtype=np.float32)
    src_y = np.clip(y0 - 1 - yy, 0, h - 1)
    x, _ = grid(rows, w)
    rip = np.sin(yy[:, None] * 0.35 * 1080 / h * (1 + yy[:, None] / rows) - t * 4.0) * (2 + 6 * yy[:, None] / rows) * h / 1080
    map_x = (x + rip).astype(np.float32)
    map_y = np.repeat(src_y[:, None], w, axis=1).astype(np.float32)
    refl = cv2.remap(img, map_x, map_y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    tint = color(p, "#2a4a6a")
    refl = refl * 0.7 + tint * 0.3
    a = (k * 0.75 * (1 - yy / rows * 0.6))[:, None, None]
    out = img.copy()
    out[y0:] = img[y0:] * (1 - a) + refl * a
    return out


# ---------------------------------------------------------------- cinematic
def fx_motionblur(img, t, p, ctx):
    prev = ctx.get("prev")
    if prev is None:
        return img
    k = P(p, "intensity", 0.6)
    acc, n = img.copy(), 1
    for j in (1, 2):
        pi = prev(j * 0.5 / max(1, ctx.get("fps", 30)) * (0.5 + k))
        if pi is not None:
            acc += pi
            n += 1
    return acc / n


def fx_dof(img, t, p, ctx):
    """depth of field: sharp around (x, y), blurred away from it"""
    h, w = img.shape[:2]
    k = P(p, "intensity", 0.6)
    cx, cy = P(p, "x", 0.5) * w, P(p, "y", 0.55) * h
    sz = P(p, "size", 0.4)
    small = cv2.resize(img, (max(2, w // 3), max(2, h // 3)), interpolation=cv2.INTER_AREA)
    blur = cv2.resize(cv2.GaussianBlur(small, (0, 0), 2 + 6 * k * h / 1080), (w, h), interpolation=cv2.INTER_LINEAR)
    x, y = grid(h, w)
    d = np.sqrt(((x - cx) / (w * (0.25 + 0.6 * sz))) ** 2 + ((y - cy) / (h * (0.25 + 0.6 * sz))) ** 2)
    m = np.clip((d - 0.6) / 0.6, 0, 1)[..., None]
    return img * (1 - m) + blur * m


def fx_blur(img, t, p, ctx):
    h, w = img.shape[:2]
    k = P(p, "intensity", 0.5)
    return cv2.GaussianBlur(img, (0, 0), 0.5 + 18 * k * h / 1080)


def shake_offset(t, k, seed, h):
    a = h * 0.012 * k
    dx = (math.sin(t * 13.1 + seed) + 0.6 * math.sin(t * 29.3 + seed * 2) + 0.3 * math.sin(t * 47.0)) * a
    dy = (math.sin(t * 11.7 + seed * 3) + 0.6 * math.sin(t * 31.1 + seed) + 0.3 * math.sin(t * 53.0)) * a
    rot = math.sin(t * 9.1 + seed) * 0.6 * k
    return dx, dy, rot


def fx_shake(img, t, p, ctx):
    h, w = img.shape[:2]
    k = P(p, "intensity", 0.5)
    dx, dy, rot = shake_offset(t * P(p, "speed", 1.0), k, P(p, "seed", 1), h)
    m = cv2.getRotationMatrix2D((w / 2, h / 2), rot, 1 + 0.03 * k)
    m[0, 2] += dx
    m[1, 2] += dy
    return cv2.warpAffine(img, m, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)


def fx_grain(img, t, p, ctx):
    import studio_color
    return np.clip(studio_color.grain(img, P(p, "intensity", 0.5), int(t * 1000) + 7), 0, 1)


def fx_vignette(img, t, p, ctx):
    import studio_color
    k = P(p, "intensity", 0.5)
    return img * (1 - studio_color.vignette_mask(*img.shape[:2]) * k * 0.9)


_lens_cache = {}


def fx_lensdistort(img, t, p, ctx):
    h, w = img.shape[:2]
    k = P(p, "intensity", 0.5) * 0.25
    key = (h, w, round(k, 3))
    if key not in _lens_cache:
        x, y = grid(h, w)
        nx, ny = (x - w / 2) / (w / 2), (y - h / 2) / (h / 2)
        r2 = nx * nx + ny * ny
        f = (1 + k * r2) / (1 + k * 2)
        _lens_cache[key] = ((nx * f * w / 2 + w / 2).astype(np.float32), (ny * f * h / 2 + h / 2).astype(np.float32))
        if len(_lens_cache) > 4:
            _lens_cache.pop(next(iter(_lens_cache)))
    mx, my = _lens_cache[key]
    return cv2.remap(img, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)


def scale_about_center(ch, s):
    h, w = ch.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2, h / 2), 0, s)
    return cv2.warpAffine(ch, m, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)


def fx_chromatic(img, t, p, ctx):
    k = P(p, "intensity", 0.5)
    a = 0.006 * k
    out = img.copy()
    out[..., 0] = scale_about_center(np.ascontiguousarray(img[..., 0]), 1 + a)
    out[..., 2] = scale_about_center(np.ascontiguousarray(img[..., 2]), 1 - a)
    return out


def fx_glitch(img, t, p, ctx):
    h, w = img.shape[:2]
    k = P(p, "intensity", 0.6)
    seed = int(P(p, "seed", 37))
    slot = int(t * 12)
    if float(rnd(seed, slot, 1)) > 0.25 + 0.5 * k:
        return img
    rng = np.random.default_rng(seed * 1000 + slot)
    out = img.copy()
    for _ in range(int(3 + 10 * k)):
        y0 = int(rng.integers(0, h - 2))
        hh = int(rng.integers(2, max(3, int(h * 0.08))))
        shift = int(rng.normal(0, w * 0.04 * k))
        out[y0:y0 + hh] = np.roll(out[y0:y0 + hh], shift, axis=1)
    sh = int(w * 0.006 * k * (1 + rng.random()))
    out[..., 0] = np.roll(out[..., 0], sh, axis=1)
    out[..., 2] = np.roll(out[..., 2], -sh, axis=1)
    return out


def fx_slowzoom(img, t, p, ctx):
    h, w = img.shape[:2]
    k = P(p, "intensity", 0.5)
    dur = max(0.1, ctx.get("dur", 5))
    u = min(1.0, max(0.0, t / dur))
    u = u * u * (3 - 2 * u)
    z = 1 + 0.25 * k * (u if P(p, "direction", 1) >= 0 else 1 - u)
    cx, cy = P(p, "x", 0.5) * w, P(p, "y", 0.45) * h
    m = cv2.getRotationMatrix2D((cx, cy), 0, z)
    return cv2.warpAffine(img, m, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)


def fx_fade(img, t, p, ctx):
    dur = max(0.1, ctx.get("dur", 3))
    ln = min(dur / 2, 0.4 + 1.6 * P(p, "intensity", 0.5))
    a = min(1.0, t / ln, (dur - t) / ln)
    return img * max(0.0, a) + color(p, "#000000") * (1 - max(0.0, a))


def fx_lightleak(img, t, p, ctx):
    """film light leaks: big soft warm glows drifting in from the edges, pulsing (screen blend)"""
    h, w = img.shape[:2]
    k = P(p, "intensity", 0.5)
    seed = int(P(p, "seed", 67))
    sp = P(p, "speed", 1.0)
    sc = 0.2
    hh, ww = max(2, int(h * sc)), max(2, int(w * sc))
    x, y = grid(hh, ww)
    light = np.zeros((hh, ww, 3), np.float32)
    base = color(p, "#ff8a3c")
    tints = [base, np.clip(base * np.array([1.0, 1.3, 1.6], np.float32), 0, 1), np.clip(base * np.array([1.0, 0.6, 1.2], np.float32), 0, 1)]
    for j in range(3):
        side = int(rnd(seed, j, 1) * 4)                     # which edge it leaks in from
        u = (t * (0.05 + 0.05 * rnd(seed, j, 2)) * sp + rnd(seed, j, 3)) % 1.0
        frac = 0.5 + 0.45 * math.sin(u * 2 * math.pi + j)   # where along that edge (0..1)
        if side < 2:            # left / right edge: moves up and down
            cx, cy = (-0.05 * ww if side == 0 else 1.05 * ww), frac * hh
        else:                   # top / bottom edge: moves sideways
            cx, cy = frac * ww, (-0.05 * hh if side == 2 else 1.05 * hh)
        r = (0.45 + 0.35 * rnd(seed, j, 4)) * max(hh, ww)
        pulse = 0.55 + 0.45 * math.sin(t * (0.7 + 0.5 * rnd(seed, j, 5)) * sp + j * 2.0)
        d = np.sqrt((x - cx) ** 2 + (y - cy) ** 2) / r
        light += np.clip(1 - d, 0, 1)[..., None] ** 1.6 * tints[j] * pulse
    light = cv2.GaussianBlur(light, (0, 0), max(1.0, hh * 0.05))
    light = cv2.resize(light, (w, h), interpolation=cv2.INTER_LINEAR)
    return np.clip(screen(img, np.clip(light, 0, 1.2) * 1.1 * k), 0, 1)


def fx_letterbox(img, t, p, ctx):
    h, w = img.shape[:2]
    k = P(p, "intensity", 1.0)
    bar = int(max(0, (h - w / 2.39) / 2) * k * min(1.0, t / 0.6 if t < 0.6 else 1.0))
    if bar <= 0:
        return img
    out = img.copy()
    out[:bar] = 0
    out[h - bar:] = 0
    return out


def fx_oldfilm(img, t, p, ctx):
    h, w = img.shape[:2]
    k = P(p, "intensity", 0.6)
    l = (img @ LUMA)[..., None]
    sep = l * np.array([1.07, 0.92, 0.72], np.float32)
    out = img * (1 - k) + sep * k
    out = out * (1 - 0.06 * k * abs(math.sin(t * 37.0) * math.sin(t * 13.0)))
    rng = np.random.default_rng(int(t * 24))
    for _ in range(int(2 * k + rng.random() * 2)):
        x = int(rng.integers(0, w))
        cv2.line(out, (x, 0), (x + int(rng.normal(0, 8)), h), (0.85, 0.8, 0.7), 1, cv2.LINE_AA)
    out = fx_vignette(out, t, {"intensity": 0.6 * k}, ctx)
    return fx_grain(out, t, {"intensity": 0.4 * k}, ctx)


# ---------------------------------------------------------------- fantasy
def fx_magicglow(img, t, p, ctx):
    h, w = img.shape[:2]
    k = P(p, "intensity", 0.6)
    c = color(p, "#b58cff")
    cx, cy = P(p, "x", 0.5) * w, P(p, "y", 0.55) * h
    pulse = 0.8 + 0.2 * math.sin(t * 3.0)
    r = radial(h, w, cx, cy, h * (0.25 + 0.6 * P(p, "size", 0.5)) * pulse)[..., None]
    out = fx_glow(img, t, {"intensity": 0.4 * k, "color": p.get("color") or "#e8d8ff"}, ctx)
    return np.clip(screen(out, r * c * 0.7 * k), 0, 1)


def star(buf, x, y, r, c, th):
    cv2.line(buf, (int(x - r), int(y)), (int(x + r), int(y)), c, th, cv2.LINE_AA)
    cv2.line(buf, (int(x), int(y - r)), (int(x), int(y + r)), c, th, cv2.LINE_AA)
    cv2.circle(buf, (int(x), int(y)), max(1, int(r * 0.18)), c, -1, cv2.LINE_AA)


def fx_sparkles(img, t, p, ctx):
    h, w = img.shape[:2]
    s = h / 1080
    k = P(p, "intensity", 0.6)
    seed = int(P(p, "seed", 41))
    c = color(p, "#fff6c8")
    cx, cy, sz = P(p, "x", 0.5) * w, P(p, "y", 0.5) * h, P(p, "size", 0.35) * h
    n = int(10 + 50 * k)
    buf = np.zeros_like(img)
    for j in range(n):
        period = 0.8 + 1.2 * float(rnd(seed, j, 1))
        ph = (t / period + float(rnd(seed, j, 2))) % 1.0
        cyc = int(t / period + float(rnd(seed, j, 2)))
        b = math.sin(ph * math.pi) ** 2
        ang = float(rnd(seed, j * 97 + cyc, 3)) * 6.283
        dist = math.sqrt(float(rnd(seed, j * 97 + cyc, 4))) * sz
        x, y = cx + math.cos(ang) * dist * 1.4, cy + math.sin(ang) * dist
        star(buf, x, y, (6 + 14 * float(rnd(seed, j, 5))) * s * b, tup(c * b), max(1, int(1.5 * s)))
    glow = cv2.GaussianBlur(buf, (0, 0), 3 * s + 0.5)
    return np.clip(img + buf + glow * 1.5, 0, 1)


def fx_magicdust(img, t, p, ctx):
    h, w = img.shape[:2]
    s = h / 1080
    k = P(p, "intensity", 0.6)
    seed = int(P(p, "seed", 43))
    c = color(p, "#ffd76a")
    n = int(40 + 160 * k)
    sc = 0.5
    buf = glow_layer(h, w, sc)
    cx, cy = P(p, "x", 0.5) * w, P(p, "y", 0.5) * h
    for j in range(n):
        u = (t * (0.18 + 0.12 * float(rnd(seed, j, 1))) * P(p, "speed", 1.0) + float(rnd(seed, j, 2))) % 1.0
        # a curved stream across (x, y)
        x = cx + (u - 0.5) * w * 0.9
        y = cy - math.sin(u * math.pi) * h * 0.18 + (float(rnd(seed, j, 3)) - 0.5) * h * 0.12 + math.sin(t * 2 + j) * 6 * s
        b = math.sin(u * math.pi) * (0.5 + 0.5 * math.sin(t * 7 + j * 1.3))
        cv2.circle(buf, (int(x * sc), int(y * sc)), max(1, int(2.5 * s * sc)), tup(c * max(0.0, b)), -1, cv2.LINE_AA)
    return np.clip(img + up(buf, h, w, blur=3 * s * sc + 0.5) * 2.0 + up(buf, h, w, blur=0.4), 0, 1)


def fx_energywaves(img, t, p, ctx):
    h, w = img.shape[:2]
    s = h / 1080
    k = P(p, "intensity", 0.6)
    c = color(p, "#7fe0ff")
    cx, cy = P(p, "x", 0.5) * w, P(p, "y", 0.5) * h
    period = 0.9 / max(0.2, P(p, "speed", 1.0))
    maxr = h * (0.3 + 0.7 * P(p, "size", 0.5))
    sc = 0.5
    buf = glow_layer(h, w, sc)
    for j in range(4):
        u = (t / period + j / 4.0) % 1.0
        r = u * maxr
        a = (1 - u) ** 1.5
        cv2.circle(buf, (int(cx * sc), int(cy * sc)), max(1, int(r * sc)), tup(c * a), max(1, int(6 * s * sc)), cv2.LINE_AA)
    return np.clip(img + up(buf, h, w, blur=4 * s * sc + 0.5) * 1.6 * k + up(buf, h, w) * 0.6 * k, 0, 1)


def fx_lightparticles(img, t, p, ctx):
    h, w = img.shape[:2]
    s = h / 1080
    k = P(p, "intensity", 0.5)
    seed = int(P(p, "seed", 47))
    c = color(p, "#fff0d0")
    n = int(15 + 60 * k)
    sc = 0.5
    buf = glow_layer(h, w, sc)
    for j in range(n):
        sp = (20 + 40 * float(rnd(seed, j, 1))) * s * P(p, "speed", 1.0)
        y = (float(rnd(seed, j, 2)) * (h + 100 * s) - t * sp) % (h + 100 * s) - 50 * s
        x = float(rnd(seed, j, 3)) * w + math.sin(t * 0.4 + j) * 30 * s
        r = (6 + 22 * float(rnd(seed, j, 4))) * s
        b = 0.25 + 0.25 * math.sin(t * 1.5 + j)
        cv2.circle(buf, (int(x * sc), int(y * sc)), max(1, int(r * sc)), tup(c * b), -1, cv2.LINE_AA)
    return np.clip(screen(img, up(buf, h, w, blur=2.5 * s * sc + 0.5) * k * 1.4), 0, 1)


def fx_portal(img, t, p, ctx):
    h, w = img.shape[:2]
    k = P(p, "intensity", 0.7)
    c = color(p, "#8a5cff")
    cx, cy = P(p, "x", 0.5) * w, P(p, "y", 0.5) * h
    R = h * (0.12 + 0.35 * P(p, "size", 0.5))
    open_ = min(1.0, t / 0.8)
    x, y = grid(h, w)
    dx, dy = (x - cx) / (R * 0.75), (y - cy) / R
    r = np.sqrt(dx * dx + dy * dy) + 1e-4
    th = np.arctan2(dy, dx)
    swirl = 0.5 + 0.5 * np.sin(th * 5 + np.log(r) * 9 - t * 5.0)
    ring = np.exp(-((r - 0.85 * open_) / 0.22) ** 2) * (0.5 + 0.5 * swirl)
    inside = np.clip(1 - r / max(0.05, 0.85 * open_), 0, 1)
    light = ring[..., None] * c * 1.6 + inside[..., None] * (c * 0.5 + 0.25) * swirl[..., None] * 0.8
    out = img * (1 - inside[..., None] * 0.6 * k)
    return np.clip(screen(out, light * k), 0, 1)


# ---------------------------------------------------------------- sky objects
def fx_sun(img, t, p, ctx):
    h, w = img.shape[:2]
    k = P(p, "intensity", 0.8)
    c = color(p, "#ffe08a")
    cx, cy, r = P(p, "x", 0.8) * w, P(p, "y", 0.15) * h, h * (0.04 + 0.12 * P(p, "size", 0.4))
    out = screen(img, radial(h, w, cx, cy, r * 6)[..., None] * c * 0.5 * k)
    m = np.zeros((h, w), np.float32)
    cv2.circle(m, (int(cx), int(cy)), int(r), 1.0, -1, cv2.LINE_AA)
    return np.clip(over(out, np.minimum(1, c * 1.15), m * k), 0, 1)


def fx_moon(img, t, p, ctx):
    h, w = img.shape[:2]
    k = P(p, "intensity", 0.9)
    c = color(p, "#f3f0dc")
    cx, cy, r = P(p, "x", 0.8) * w, P(p, "y", 0.16) * h, h * (0.035 + 0.1 * P(p, "size", 0.4))
    out = screen(img, radial(h, w, cx, cy, r * 5)[..., None] * np.array([0.7, 0.78, 0.95], np.float32) * 0.35 * k)
    m = np.zeros((h, w), np.float32)
    cv2.circle(m, (int(cx), int(cy)), int(r), 1.0, -1, cv2.LINE_AA)
    disc = np.zeros_like(img) + c
    for (fx, fy, fr) in ((-0.3, -0.2, 0.22), (0.25, 0.1, 0.15), (-0.05, 0.35, 0.12), (0.35, -0.3, 0.09)):
        cv2.circle(disc, (int(cx + fx * r), int(cy + fy * r)), max(1, int(fr * r)), tup(c * 0.86), -1, cv2.LINE_AA)
    phase = P(p, "phase", 0.0)          # 0 = full moon, 0.6 = crescent
    if phase > 0:
        cut = np.zeros((h, w), np.float32)
        cv2.circle(cut, (int(cx + r * (1.6 - phase * 1.4)), int(cy - r * 0.15)), int(r), 1.0, -1, cv2.LINE_AA)
        m = m * (1 - cut)
    return np.clip(over(out, disc, m * k), 0, 1)


def cloud_shape(m, cx, cy, wd, ht, seed):
    rng = np.random.default_rng(seed)
    n = 6
    for j in range(n):
        u = j / (n - 1)
        r = ht * (0.45 + 0.35 * math.sin(u * math.pi)) * (0.85 + 0.3 * rng.random())
        cv2.circle(m, (int(cx - wd / 2 + u * wd), int(cy - r * 0.35)), int(r), 1.0, -1, cv2.LINE_AA)
    cv2.ellipse(m, (int(cx), int(cy)), (int(wd * 0.55), int(ht * 0.35)), 0, 0, 360, 1.0, -1, cv2.LINE_AA)


def fx_clouds(img, t, p, ctx):
    h, w = img.shape[:2]
    k = P(p, "intensity", 0.8)
    seed = int(P(p, "seed", 53))
    c = color(p, "#ffffff")
    n = int(2 + 5 * P(p, "size", 0.5))
    m = np.zeros((h, w), np.float32)
    shade = np.zeros((h, w), np.float32)
    for j in range(n):
        wd = (0.12 + 0.12 * float(rnd(seed, j, 1))) * w
        ht = wd * 0.32
        sp = (0.004 + 0.01 * float(rnd(seed, j, 2))) * w * P(p, "speed", 1.0)
        x = (float(rnd(seed, j, 3)) * (w + wd * 2) + t * sp) % (w + wd * 2) - wd
        y = (P(p, "y", 0.15) + 0.12 * (float(rnd(seed, j, 4)) - 0.5)) * h
        cloud_shape(m, x, y, wd, ht, seed + j)
        cv2.ellipse(shade, (int(x), int(y + ht * 0.15)), (int(wd * 0.5), int(ht * 0.3)), 0, 0, 360, 1.0, -1, cv2.LINE_AA)
    m = cv2.GaussianBlur(m, (0, 0), 1.2 * h / 1080 + 0.5)
    shade = cv2.GaussianBlur(shade * m, (0, 0), 6 * h / 1080 + 1)
    out = over(img, c, m * k)
    return over(out, c * 0.82, shade * 0.5 * k)


def fx_birds(img, t, p, ctx):
    h, w = img.shape[:2]
    s = h / 1080
    k = P(p, "intensity", 0.6)
    seed = int(P(p, "seed", 59))
    c = tup(color(p, "#1a1a1a"))
    n = int(3 + 12 * k)
    dur = max(1.0, ctx.get("dur", 6))
    out = img.copy()
    direction = 1 if P(p, "direction", 1) >= 0 else -1
    for j in range(n):
        u = (t / dur * (0.85 + 0.3 * float(rnd(seed, j, 1))) + float(rnd(seed, j, 2)) * 0.15)
        x = (-0.1 + 1.2 * u) * w if direction > 0 else (1.1 - 1.2 * u) * w
        x += (float(rnd(seed, j, 3)) - 0.5) * w * 0.12
        y = (P(p, "y", 0.22) + (float(rnd(seed, j, 4)) - 0.5) * 0.12) * h + math.sin(t * 1.3 + j) * 8 * s
        span = (10 + 10 * P(p, "size", 0.5)) * s * (0.7 + 0.6 * float(rnd(seed, j, 5)))
        flap = math.sin(t * (8 + 3 * float(rnd(seed, j, 6))) + j)
        wy = flap * span * 0.6
        pts = np.array([[x - span, y - wy], [x - span * 0.45, y - wy * 0.3 - span * 0.1], [x, y],
                        [x + span * 0.45, y - wy * 0.3 - span * 0.1], [x + span, y - wy]], np.int32)
        cv2.polylines(out, [pts], False, c, max(1, int(2.2 * s)), cv2.LINE_AA)
    return out


def fx_stars(img, t, p, ctx):
    h, w = img.shape[:2]
    s = h / 1080
    k = P(p, "intensity", 0.6)
    seed = int(P(p, "seed", 61))
    n = int(40 + 200 * k)
    top = P(p, "y", 0.45)
    buf = np.zeros_like(img)
    for j in range(n):
        x, y = float(rnd(seed, j, 1)) * w, float(rnd(seed, j, 2)) ** 1.4 * top * h
        b = 0.5 + 0.5 * math.sin(t * (1 + 3 * float(rnd(seed, j, 3))) + j)
        r = 1 + int(1.5 * s * float(rnd(seed, j, 4)))
        cv2.circle(buf, (int(x), int(y)), r, (b, b, b * 0.95 + 0.05), -1, cv2.LINE_AA)
    return np.clip(screen(img, cv2.GaussianBlur(buf, (0, 0), 0.6 * s + 0.2)), 0, 1)


# ---------------------------------------------------------------- catalogue
EFFECTS = {
    # lighting
    "sunlight": fx_sunlight, "moonlight": fx_moonlight, "lightrays": fx_lightrays, "lensflare": fx_lensflare,
    "glow": fx_glow, "flash": fx_flash, "shadow": fx_shadow, "reflection": fx_reflection,
    "candlelight": fx_candlelight, "firelight": fx_firelight,
    # environment
    "rain": fx_rain, "snow": fx_snow, "fog": fx_fog, "mist": fx_mist, "smoke": fx_smoke, "fire": fx_fire,
    "dust": fx_dust, "wind": fx_wind, "leaves": fx_leaves, "insects": fx_insects, "fireflies": fx_fireflies,
    "lightning": fx_lightning, "thunderstorm": fx_thunderstorm,
    # cinematic
    "motionblur": fx_motionblur, "dof": fx_dof, "blur": fx_blur, "shake": fx_shake, "grain": fx_grain,
    "vignette": fx_vignette, "lensdistort": fx_lensdistort, "chromatic": fx_chromatic, "glitch": fx_glitch,
    "slowzoom": fx_slowzoom, "fade": fx_fade, "letterbox": fx_letterbox, "oldfilm": fx_oldfilm, "lightleak": fx_lightleak,
    # fantasy
    "magicglow": fx_magicglow, "sparkles": fx_sparkles, "magicdust": fx_magicdust, "energywaves": fx_energywaves,
    "lightparticles": fx_lightparticles, "portal": fx_portal,
    # sky / scene objects
    "sun": fx_sun, "moon": fx_moon, "clouds": fx_clouds, "birds": fx_birds, "stars": fx_stars,
}


def apply(name, img, t, p, ctx):
    fn = EFFECTS.get(name)
    if fn is None:
        return img
    out = fn(img, t, p or {}, ctx)
    op = P(p or {}, "opacity", 1.0) * env(t, ctx.get("dur", 0), P(p or {}, "fadeIn", 0.0), P(p or {}, "fadeOut", 0.0))
    if op < 0.999:
        out = img * (1 - op) + out * op
    return np.clip(out, 0, 1).astype(np.float32, copy=False)

"""
Colour and lighting for the 🎞 Editing Studio (every slider is one of these numbers; 0 = unchanged).

    exposure   -2..2 stops          brightness -1..1      contrast  -1..1
    highlights -1..1                shadows    -1..1      whites    -1..1     blacks -1..1
    gamma      -1..1 (mid tones)    saturation -1..1      vibrance  -1..1
    temperature -1..1 (cool..warm)  tint       -1..1 (green..magenta)        hue -180..180 degrees
    fade        0..1 (lifted blacks) sharpness -1..1 (soften..sharpen)       vignette 0..1   grain 0..1
    balance {shadows:[r,g,b], mids:[...], highs:[...]}  each -1..1 (lift / gamma / gain colour wheels)
    curves  {master:[[x,y],...], r:[...], g:[...], b:[...]}  points 0..1

The presets are plain slider values (the website shows them in the sliders, so every preset can be changed after).
All functions work on float32 RGB 0..1 arrays (H, W, 3).
"""
import json
import math
import os

import cv2
import numpy as np

KEYS = ("exposure", "brightness", "contrast", "highlights", "shadows", "whites", "blacks", "gamma", "saturation",
        "vibrance", "temperature", "tint", "hue", "fade", "sharpness", "vignette", "grain")

# ---------------------------------------------------------------- one-click looks (= slider values)
# shared with the website (it shows them in the sliders): studio_presets.json
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "studio_presets.json"), encoding="utf-8") as _fh:
    PRESETS = {k: v["values"] for k, v in json.load(_fh).items()}

LUMA = np.array([0.2126, 0.7152, 0.0722], np.float32)


def is_identity(c):
    if not c:
        return True
    for k in KEYS:
        if abs(float(c.get(k) or 0)) > 1e-4:
            return False
    b = c.get("balance") or {}
    if any(abs(float(v)) > 1e-4 for arr in b.values() for v in (arr or [])):
        return False
    cu = c.get("curves") or {}
    for pts in cu.values():
        if pts and any(abs(float(x) - float(y)) > 1e-4 for x, y in pts):
            return False
    return True


def smoothstep(e0, e1, x):
    t = np.clip((x - e0) / max(1e-6, e1 - e0), 0, 1)
    return t * t * (3 - 2 * t)


def curve_lut(points):
    """a smooth curve through the points (monotone cubic) as 1024 values"""
    pts = sorted((min(1.0, max(0.0, float(x))), min(1.0, max(0.0, float(y)))) for x, y in points)
    if not pts or pts[0][0] > 0:
        pts.insert(0, (0.0, pts[0][1] if pts and pts[0][0] < 0.02 else 0.0))
    if pts[-1][0] < 1:
        pts.append((1.0, 1.0 if pts[-1][0] < 0.98 else pts[-1][1]))
    xs = np.array([p[0] for p in pts]); ys = np.array([p[1] for p in pts])
    # remove equal x
    keep = np.concatenate([[True], np.diff(xs) > 1e-6])
    xs, ys = xs[keep], ys[keep]
    grid = np.linspace(0, 1, 1024)
    if len(xs) < 3:
        return np.interp(grid, xs, ys).astype(np.float32)
    # Fritsch-Carlson monotone cubic
    h = np.diff(xs); d = np.diff(ys) / h
    m = np.zeros_like(xs)
    m[0], m[-1] = d[0], d[-1]
    for i in range(1, len(xs) - 1):
        m[i] = 0 if d[i - 1] * d[i] <= 0 else 3 * (h[i - 1] + h[i]) / ((2 * h[i] + h[i - 1]) / d[i - 1] + (h[i] + 2 * h[i - 1]) / d[i])
    idx = np.clip(np.searchsorted(xs, grid) - 1, 0, len(xs) - 2)
    t = (grid - xs[idx]) / h[idx]
    t2, t3 = t * t, t * t * t
    y = ((2 * t3 - 3 * t2 + 1) * ys[idx] + (t3 - 2 * t2 + t) * h[idx] * m[idx] + (-2 * t3 + 3 * t2) * ys[idx + 1]
         + (t3 - t2) * h[idx] * m[idx + 1])
    return np.clip(y, 0, 1).astype(np.float32)


def apply_lut(x, lut):
    i = np.clip((x * 1023).astype(np.int32), 0, 1023)
    return lut[i]


def hue_matrix(deg):
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    # rotation around the grey axis
    k = 1 / 3.0
    sq = math.sqrt(k)
    return np.array([
        [c + (1 - c) * k, k * (1 - c) - sq * s, k * (1 - c) + sq * s],
        [k * (1 - c) + sq * s, c + k * (1 - c), k * (1 - c) - sq * s],
        [k * (1 - c) - sq * s, k * (1 - c) + sq * s, c + k * (1 - c)]], np.float32)


_vig_cache = {}


def vignette_mask(h, w):
    key = (h, w)
    if key not in _vig_cache:
        y, x = np.ogrid[0:h, 0:w]
        d = np.sqrt(((x - w / 2) / (w / 2)) ** 2 + ((y - h / 2) / (h / 2)) ** 2) / math.sqrt(2)
        _vig_cache[key] = smoothstep(0.35, 1.0, d).astype(np.float32)[..., None]
        if len(_vig_cache) > 8:
            _vig_cache.pop(next(iter(_vig_cache)))
    return _vig_cache[key]


def grain(img, amount, seed):
    h, w = img.shape[:2]
    rng = np.random.default_rng(seed & 0xffffffff)
    # grain a little bigger than one pixel at 1080p (looks like film, not like digital noise)
    sh, sw = max(2, int(h / 1.6)), max(2, int(w / 1.6))
    n = rng.standard_normal((sh, sw), dtype=np.float32)
    n = cv2.resize(n, (w, h), interpolation=cv2.INTER_LINEAR)[..., None]
    l = (img @ LUMA)[..., None]
    # strongest in the mid tones
    return img + n * amount * 0.09 * (0.4 + 0.6 * (1 - np.abs(l - 0.5) * 2))


def apply(img, c, seed=0):
    """img float32 RGB 0..1 → graded copy"""
    if is_identity(c):
        return img
    g = lambda k: float(c.get(k) or 0)
    # one working copy, changed in place step by step (the same sums as before, far fewer full-size pictures)
    x = np.array(img, np.float32, copy=True)
    if g("exposure"):
        x *= np.float32(2.0 ** g("exposure"))
    wb_r, wb_g, wb_b = 1 + 0.18 * g("temperature"), 1 - 0.1 * g("tint"), 1 - 0.18 * g("temperature")
    if (wb_r, wb_g, wb_b) != (1, 1, 1):
        x *= np.array([wb_r, wb_g, wb_b], np.float32)
    # levels: blacks / whites move the black / white points
    bp, wp = -0.12 * g("blacks"), 1 - 0.18 * g("whites")
    if bp or wp != 1:
        x -= np.float32(bp)
        x *= np.float32(1 / max(0.2, wp - bp))
    if g("brightness"):
        t = np.clip(x, 0, 1)
        t *= np.float32(-0.35)
        t += np.float32(1)
        t *= np.float32(0.22 * g("brightness"))
        x += t
    if g("contrast"):
        k = 1 + g("contrast") * (1.0 if g("contrast") > 0 else 0.8)
        x -= np.float32(0.45)
        x *= np.float32(k)
        x += np.float32(0.45)
    if g("highlights") or g("shadows"):
        l = (np.clip(x, 0, 1) @ LUMA)[..., None]
        if g("highlights"):
            x = x + 0.3 * g("highlights") * smoothstep(0.45, 1.0, l)
        if g("shadows"):
            x = x + 0.3 * g("shadows") * (1 - smoothstep(0.0, 0.55, l))
    if g("gamma"):
        gm = 2.0 ** (-g("gamma"))       # +1 = brighter mid tones
        np.clip(x, 0, None, out=x)
        np.power(x, np.float32(gm), out=x)
    bal = c.get("balance") or {}
    if bal:
        l = (np.clip(x, 0, 1) @ LUMA)[..., None]
        for name, lo, hi in (("shadows", None, None), ("mids", None, None), ("highs", None, None)):
            v = bal.get(name)
            if not v or not any(abs(float(t)) > 1e-4 for t in v):
                continue
            v = np.array([float(t) for t in v[:3]], np.float32) * 0.25
            w = (1 - smoothstep(0.0, 0.5, l)) if name == "shadows" else smoothstep(0.5, 1.0, l) if name == "highs" \
                else (1 - np.abs(l - 0.5) * 2).clip(0, 1)
            x = x + v * w
    s, vib = g("saturation"), g("vibrance")
    if s or vib:
        l = (x @ LUMA)[..., None]
        k = 1 + s
        if vib:
            mx, mn = x.max(axis=2, keepdims=True), x.min(axis=2, keepdims=True)
            sat = (mx - mn) / np.maximum(mx, 1e-4)
            k = k + vib * (1 - np.clip(sat, 0, 1))
        x -= l
        x *= np.float32(k) if np.isscalar(k) else k.astype(np.float32, copy=False)
        x += l
    if g("hue"):
        x = x @ hue_matrix(g("hue")).T
    cu = c.get("curves") or {}
    if cu.get("master") and len(cu["master"]) >= 2:
        x = apply_lut(np.clip(x, 0, 1), curve_lut(cu["master"]))
    for i, ch in enumerate("rgb"):
        if cu.get(ch) and len(cu[ch]) >= 2:
            x = x.copy() if x is img else x
            x[..., i] = apply_lut(np.clip(x[..., i], 0, 1), curve_lut(cu[ch]))
    if g("fade"):
        f = g("fade") * 0.28
        # x·(1 − f) + f·0.5·(1 − x·0.5)  =  x·(1 − 1.25 f) + 0.5 f
        x *= np.float32(1 - 1.25 * f)
        x += np.float32(0.5 * f)
    x = np.clip(x, 0, 1, out=x) if x.dtype == np.float32 and x.flags.writeable and x is not img else np.clip(x, 0, 1)
    if g("sharpness"):
        blur = cv2.GaussianBlur(x, (0, 0), 1.6 if g("sharpness") > 0 else 2.2)
        if g("sharpness") > 0:
            x = np.clip(x + (x - blur) * g("sharpness") * 1.5, 0, 1)
        else:
            x = x + (blur - x) * min(1.0, -g("sharpness"))
    if g("vignette"):
        x = x * (1 - vignette_mask(*x.shape[:2]) * min(1.0, g("vignette")) * 0.8)
    if g("grain"):
        x = np.clip(grain(x, g("grain"), seed), 0, 1)
    return x.astype(np.float32, copy=False)

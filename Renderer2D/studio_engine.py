"""
🎞 Editing Studio engine: turns an editing project (tracks, clips, keyframes, colour, effects, text, audio) into
pictures and videos. The preview stills and the export run the same code, so what the preview shows is what the
exported video contains.

    python studio_engine.py serve                         one JSON request per line on stdin (stills), one reply per line
    python studio_engine.py render spec.json out.mp4 [--w 1920 --h 1080 --fps 30 --crf 18 --preview]
    python studio_engine.py removebg in.png out.png        cut the background out of a picture (plain or busy)
    python studio_engine.py track spec.json media t0 t1 x y w h out.json   follow a thing in a video

spec.json = {"project": {...}, "media": {id: {"file", "proxy", "kind", "alpha", "duration", "width", "height", "fps",
             "hasAudio"}}, "ffmpeg": path, "cache": folder, "fonts": {name: file}}
The original media files are only read, never changed.
"""
import hashlib
import json
import math
import os
import subprocess
import sys
import time

import cv2
import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import studio_color as COL  # noqa: E402
import studio_fx as FX  # noqa: E402
import studio_nodes as NODES  # noqa: E402
import studio_matte as MATTE  # noqa: E402

try:
    import av
except ImportError:          # the studio installs it into App_Data/pylibs
    av = None

cv2.setNumThreads(max(1, (os.cpu_count() or 2) - 1))

WORLD_ROLES = None           # every video track except text / subtitles moves with the camera
SCREEN_ROLES = ("text", "subtitle")


def log(*a):
    print(*a, file=sys.stderr, flush=True)


# ============================================================================ keyframes
def ease(u, kind):
    u = min(1.0, max(0.0, u))
    if kind == "linear":
        return u
    if kind == "in":
        return u * u
    if kind == "out":
        return 1 - (1 - u) * (1 - u)
    if kind == "hold":
        return 0.0
    if kind == "back":            # a little overshoot
        c = 1.7
        u -= 1
        return 1 + u * u * ((c + 1) * u + c)
    return u * u * (3 - 2 * u)    # "inout" (default)


def kf(clip, prop, lt, default):
    """the value of a property at clip-local time lt (keyframes win over the plain value)"""
    ks = (clip.get("keyframes") or {}).get(prop)
    if not ks:
        return default
    ks = sorted(ks, key=lambda k: float(k.get("t", 0)))
    if lt <= float(ks[0]["t"]):
        return float(ks[0]["v"])
    if lt >= float(ks[-1]["t"]):
        return float(ks[-1]["v"])
    for a, b in zip(ks, ks[1:]):
        ta, tb = float(a["t"]), float(b["t"])
        if ta <= lt <= tb:
            u = (lt - ta) / max(1e-6, tb - ta)
            e = ease(u, a.get("ease") or "inout")
            return float(a["v"]) + (float(b["v"]) - float(a["v"])) * e
    return default


def num(d, k, default):
    try:
        v = d.get(k)
        return float(v) if v is not None and v != "" else default
    except (TypeError, ValueError, AttributeError):
        return default


def hex_rgb(s, default=(0, 0, 0)):
    try:
        s = (s or "").lstrip("#")
        return (int(s[0:2], 16) / 255.0, int(s[2:4], 16) / 255.0, int(s[4:6], 16) / 255.0)
    except Exception:
        return default


# ============================================================================ media
ALPHA_FMTS = ("yuva", "rgba", "argb", "bgra", "abgr", "gbrap", "ya8", "ya16", "rgba64", "bgra64")


class VideoSrc:
    def __init__(self, path):
        self.path = path
        self.c = av.open(path)
        self.s = self.c.streams.video[0]
        self.s.thread_type = "AUTO"
        self.tb = float(self.s.time_base)
        pf = (self.s.codec_context.pix_fmt or "").lower()
        self.alpha = pf.startswith(ALPHA_FMTS)
        self.fps = float(self.s.average_rate or self.s.guessed_rate or 30) or 30.0
        self.t0 = float(self.s.start_time * self.tb) if self.s.start_time is not None else 0.0
        if self.s.duration:
            self.duration = float(self.s.duration * self.tb)
        elif self.c.duration:
            self.duration = float(self.c.duration) / 1e6
        else:
            self.duration = 1e9
        self.gen = None
        self.cur = None            # (time, av frame)
        self.recent = []           # [(time, array)] the last few converted frames
        self.w, self.h = self.s.codec_context.width, self.s.codec_context.height

    def _seek(self, t):
        self.c.seek(max(0, int((t + self.t0) / self.tb)), stream=self.s, backward=True, any_frame=False)
        self.gen = self.c.decode(self.s)
        self.cur = None

    def _conv(self, fr):
        if self.alpha:
            a = fr.to_ndarray(format="rgba")
            return a[..., :3], a[..., 3]
        return fr.to_ndarray(format="rgb24"), None

    def frame(self, t):
        half = 0.5 / self.fps
        t = max(0.0, min(t, self.duration - half))
        for ft, arr in self.recent:
            if abs(ft - t) <= half + 1e-6:
                return arr
        if self.gen is None or self.cur is None or t < self.cur[0] - 1e-6 or t > self.cur[0] + 2.5:
            self._seek(t)
        last = self.cur
        while True:
            try:
                fr = next(self.gen)
            except (StopIteration, av.error.EOFError if av else Exception):
                fr = None
            except Exception:
                fr = None
            if fr is None:
                if last is None:
                    return None
                return self._keep(last)
            ft = float(fr.pts * self.tb) - self.t0 if fr.pts is not None else (last[0] + 1 / self.fps if last else 0)
            last = self.cur = (ft, fr)
            if ft + half > t:
                return self._keep(last)

    def _keep(self, cur):
        ft, fr = cur
        for t, arr in self.recent:
            if t == ft:
                return arr
        arr = self._conv(fr)
        self.recent.append((ft, arr))
        if len(self.recent) > 3:
            self.recent.pop(0)
        return arr

    def close(self):
        try:
            self.c.close()
        except Exception:
            pass


class ImageSrc:
    def __init__(self, path):
        im = Image.open(path)
        im = im.convert("RGBA")
        a = np.asarray(im)
        self.rgb = np.ascontiguousarray(a[..., :3])
        al = a[..., 3]
        self.a = None if al.min() == 255 else np.ascontiguousarray(al)
        self.w, self.h = im.size
        self.duration = 1e9
        self.alpha = self.a is not None

    def frame(self, t):
        return self.rgb, self.a

    def close(self):
        pass


class Sources:
    def __init__(self):
        self.cache = {}

    def get(self, path, kind, owner=""):
        # every clip reads its video with its own decoder: two clips of the same file (a dissolve between them)
        # would otherwise make one decoder jump back and forth on every frame
        key = (path, kind, owner if kind != "image" else "")
        s = self.cache.get(key)
        if s is None:
            if not path or not os.path.exists(path):
                return None
            s = ImageSrc(path) if kind == "image" else VideoSrc(path)
            self.cache[key] = s
            if len(self.cache) > 24:
                k0 = next(iter(self.cache))
                self.cache.pop(k0).close()
        return s


SOURCES = Sources()


# ============================================================================ text
FONT_DIR = os.path.join(os.environ.get("WINDIR", "C:\\Windows"), "Fonts")


def ff_escape_path(p):
    return p.replace("\\", "/").replace(":", "\\:").replace("'", "\\'")


def text_image(spec, tx, out_h):
    """the text as a see-through picture (ffmpeg drawtext: Bengali / Hindi letters are joined correctly), cached"""
    size = max(4, int(round(num(tx, "size", 64) * out_h / 1080)))
    text = str(tx.get("text") or "").replace("\r\n", "\n")
    if not text.strip():
        return None
    fonts = spec.get("fonts") or {}
    font = fonts.get(tx.get("font") or "") or fonts.get("Nirmala UI") or os.path.join(FONT_DIR, "Nirmala.ttc")
    key = json.dumps([text, font, size, tx.get("color"), tx.get("outline"), tx.get("outlineColor"), tx.get("shadow"),
                      tx.get("shadowColor"), tx.get("box"), tx.get("boxColor"), tx.get("boxOpacity"), tx.get("align"),
                      tx.get("lineSpacing"), tx.get("opacity")], sort_keys=True)
    hsh = hashlib.sha1(key.encode("utf-8")).hexdigest()[:20]
    cache = os.path.join(spec.get("cache") or ".", "text")
    os.makedirs(cache, exist_ok=True)
    png = os.path.join(cache, hsh + ".png")
    if not os.path.exists(png):
        tf = os.path.join(cache, hsh + ".txt")
        with open(tf, "w", encoding="utf-8") as fh:
            fh.write(text)
        lines = text.count("\n") + 1
        longest = max(len(l) for l in text.split("\n"))
        cw = int(min(8000, max(64, longest * size * 1.1 + size * 2)))
        ch = int(min(4000, lines * size * (1.6 + num(tx, "lineSpacing", 0) / max(1, size)) + size * 2))
        col = (tx.get("color") or "#ffffff").lstrip("#")
        ow = int(round(num(tx, "outline", 0) * out_h / 1080))
        parts = ["fontfile='%s'" % ff_escape_path(font), "textfile='%s'" % ff_escape_path(tf), "fontsize=%d" % size,
                 "fontcolor=0x%s" % col, "x=(w-text_w)/2", "y=(h-text_h)/2",
                 "line_spacing=%d" % int(num(tx, "lineSpacing", 0) * out_h / 1080),
                 "text_align=%s" % {"left": "L", "right": "R"}.get(tx.get("align") or "center", "C")]
        if ow > 0:
            parts += ["borderw=%d" % ow, "bordercolor=0x%s" % (tx.get("outlineColor") or "#000000").lstrip("#")]
        sh = num(tx, "shadow", 0)
        if sh > 0:
            d = max(1, int(round(sh * out_h / 1080)))
            parts += ["shadowx=%d" % d, "shadowy=%d" % d, "shadowcolor=0x%s@0.75" % (tx.get("shadowColor") or "#000000").lstrip("#")]
        if tx.get("box"):
            parts += ["box=1", "boxcolor=0x%s@%.2f" % ((tx.get("boxColor") or "#000000").lstrip("#"), num(tx, "boxOpacity", 0.6)),
                      "boxborderw=%d" % max(2, int(size * 0.35))]
        vf = "drawtext=" + ":".join(parts)
        cmd = [spec.get("ffmpeg") or "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi",
               "-i", "color=c=black@0.0:s=%dx%d,format=rgba" % (cw, ch), "-frames:v", "1", "-vf", vf, png]
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode != 0 or not os.path.exists(png):
            log("drawtext failed:", r.stderr[-400:])
            return None
    im = np.asarray(Image.open(png).convert("RGBA"))
    a = im[..., 3]
    ys, xs = np.nonzero(a > 2)
    if len(ys) == 0:
        return None
    pad = 2
    y0, y1 = max(0, ys.min() - pad), min(im.shape[0], ys.max() + pad + 1)
    x0, x1 = max(0, xs.min() - pad), min(im.shape[1], xs.max() + pad + 1)
    im = im[y0:y1, x0:x1]
    return np.ascontiguousarray(im[..., :3]), np.ascontiguousarray(im[..., 3])


def text_anim(clip, lt, dur):
    """what the in / out animation does at this moment: (opacity, dx, dy, scale, reveal 0..1)"""
    tx = clip.get("text") or {}
    op, dx, dy, sc, rev = 1.0, 0.0, 0.0, 1.0, 1.0
    for which, kind, d in (("in", tx.get("animIn") or tx.get("anim") or "none", num(tx, "animDur", 0.6)),
                           ("out", tx.get("animOut") or "none", num(tx, "animOutDur", num(tx, "animDur", 0.6)))):
        if kind == "none" or d <= 0:
            continue
        u = lt / d if which == "in" else (dur - lt) / d
        if u >= 1:
            continue
        u = max(0.0, u)
        e = ease(u, "out")
        if kind == "fade":
            op *= u
        elif kind == "slideup":
            dy += (1 - e) * 0.08
            op *= u
        elif kind == "slidedown":
            dy -= (1 - e) * 0.08
            op *= u
        elif kind == "slideleft":
            dx += (1 - e) * 0.15
            op *= u
        elif kind == "slideright":
            dx -= (1 - e) * 0.15
            op *= u
        elif kind == "pop":
            sc *= ease(u, "back") if which == "in" else e
            op *= min(1.0, u * 3)
        elif kind == "zoom":
            sc *= 0.4 + 0.6 * e
            op *= u
        elif kind == "typewriter" or kind == "wipe":
            rev = min(rev, u if kind == "typewriter" else e)
        elif kind == "bounce":
            dy -= math.sin(u * math.pi * 3) * (1 - u) * 0.05
            op *= min(1.0, u * 4)
    return op, dx, dy, sc, rev


# ============================================================================ layers
SPEED_STEP = 1 / 120.0
_SPEED_TABLES = {}


def src_used(clip, lt):
    """source seconds the clip has played by clip-local time lt: its speed, or the ⏱ speed curve (keyframed "speed")
    added up in 1/120 s steps — the editor (srcMap in editor.js) adds it up the same way"""
    sp = num(clip, "speed", 1.0) or 1.0
    ks = (clip.get("keyframes") or {}).get("speed")
    if not ks:
        return lt * sp
    if lt <= 0:
        return 0.0
    key = (json.dumps(ks, sort_keys=True), sp)
    tab = _SPEED_TABLES.get(key)
    need = int(math.ceil(max(lt, num(clip, "dur", 1.0)) / SPEED_STEP)) + 2
    if tab is None or len(tab) < need:
        if len(_SPEED_TABLES) > 64:
            _SPEED_TABLES.clear()
        cum = [0.0]
        prev = kf(clip, "speed", 0, sp)
        for i in range(1, need + 1):
            cur = max(0.0, kf(clip, "speed", i * SPEED_STEP, sp))
            cum.append(cum[-1] + (prev + cur) / 2 * SPEED_STEP)
            prev = cur
        tab = _SPEED_TABLES[key] = cum
    u = lt / SPEED_STEP
    i = min(int(u), len(tab) - 2)
    return tab[i] + (tab[i + 1] - tab[i]) * (u - i)


def src_time(clip, lt, media_dur):
    """the moment of the source file shown at clip-local time lt (speed, reverse, freeze, loop, speed curves)"""
    t_in = num(clip, "in", 0.0)
    dur = num(clip, "dur", 1.0)
    if clip.get("freeze"):
        return t_in
    local = src_used(clip, lt)
    if clip.get("reverse"):
        local = src_used(clip, dur) - local - 1e-3
    t = t_in + local
    if clip.get("loop") and media_dur and media_dur < 1e8:
        span = max(0.04, media_dur - t_in)
        t = t_in + ((t - t_in) % span)
    return t


def chroma_key(rgb, alpha, key):
    """green / blue screen, a colour (e.g. the sky), or brightness → see-through"""
    kind = key.get("type") or "none"
    if kind == "none":
        return alpha
    f = rgb.astype(np.float32) / 255.0
    a = np.ones(f.shape[:2], np.float32) if alpha is None else alpha.astype(np.float32) / 255.0
    sim, smooth = num(key, "similarity", 0.25), max(0.01, num(key, "smooth", 0.1))
    if kind in ("chroma", "color"):
        kc = np.array(hex_rgb(key.get("color") or "#00ff00"), np.float32)
        ycoef = np.array([0.299, 0.587, 0.114], np.float32)

        def cbcr(x):
            y = x @ ycoef
            return np.stack([(x[..., 2] - y) * 0.564, (x[..., 0] - y) * 0.713], -1)
        d = np.linalg.norm(cbcr(f) - cbcr(kc[None, None, :])[0, 0], axis=-1)
        if kind == "color":       # also by brightness (skies of one colour)
            d = np.sqrt(d * d + ((0.35 * (f - kc)) ** 2).sum(-1))
        k = np.clip((d - sim * 0.5) / (smooth * 0.5), 0, 1)
        if kind == "color" and key.get("limitY") is not None:
            h = f.shape[0]
            lim = int(np.clip(num(key, "limitY", 1.0), 0, 1) * h)
            k[lim:] = 1.0
        a = a * k
        sp = num(key, "spill", 0.5 if kind == "chroma" else 0)
        if sp > 0 and kind == "chroma":
            ci = int(np.argmax(kc))
            others = [i for i in range(3) if i != ci]
            lim = np.maximum(f[..., others[0]], f[..., others[1]])
            f[..., ci] = f[..., ci] - np.clip(f[..., ci] - lim, 0, None) * sp
            rgb[...] = np.clip(f * 255, 0, 255).astype(np.uint8)
    elif kind == "luma":
        l = f @ COL.LUMA
        lo, hi = num(key, "low", 0.1), num(key, "high", 1.0)
        a = a * np.clip((l - lo) / smooth, 0, 1) * np.clip((hi - l) / smooth + 1, 0, 1) if not key.get("invert") \
            else a * (1 - np.clip((l - lo) / smooth, 0, 1))
    return (np.clip(a, 0, 1) * 255).astype(np.uint8)


def layer_fx_before(rgbf, af, fxs, lt):
    """effects on the clip's own picture before it is placed: blur, black & white, haze (depth)"""
    for e in fxs:
        k = num(e, "intensity", 0.5)
        typ = e.get("type")
        if typ == "blur" and k > 0:
            s = 0.5 + 25 * k * rgbf.shape[0] / 1080
            # blur with the see-through edges kept clean (premultiplied)
            pm = rgbf * af[..., None]
            pm = cv2.GaussianBlur(pm, (0, 0), s)
            af2 = cv2.GaussianBlur(af, (0, 0), s) if e.get("edges") else af
            rgbf = np.where(af2[..., None] > 1e-4, pm / np.maximum(cv2.GaussianBlur(af, (0, 0), s), 1e-4)[..., None], rgbf)
            af = af2
        elif typ == "bw":
            l = (rgbf @ COL.LUMA)[..., None]
            rgbf = rgbf * (1 - k) + l * k
        elif typ == "haze":
            c = np.array(hex_rgb(e.get("color") or "#c9d6e6"), np.float32)
            rgbf = rgbf * (1 - 0.6 * k) + c * 0.6 * k
        elif typ == "fxlib" and e.get("name") in FX.EFFECTS:
            rgbf = FX.apply(e["name"], rgbf, lt, e, {"fps": 30, "dur": 1e9})
    return rgbf, af


def fx_margin(fxs, W, H):
    """how far the effects around a picture reach past it (pixels), and whether it reaches to the bottom"""
    s = H / 1080
    m, bottom = 2, False
    for e in fxs or []:
        typ = e.get("type")
        if typ == "shadow":
            m = max(m, int(abs(num(e, "dx", 0.012)) * W + abs(num(e, "dy", 0.02)) * H + 3 * (1 + num(e, "blur", 0.5) * 18 * s)) + 2)
        elif typ == "glow":
            m = max(m, int(3 * (2 + num(e, "size", 0.5) * 30 * s)) + 2)
        elif typ == "outline":
            m = max(m, int(num(e, "size", 0.3) * 12 * s) + 3)
        elif typ == "reflection":
            bottom = True
    return m, bottom


def layer_fx_after(rgb, a, fxs, s, W, H):
    """effects around the placed picture: drop shadow, outer glow, outline, reflection under it"""
    under = []
    over_ = []
    for e in fxs:
        typ = e.get("type")
        k = num(e, "intensity", 0.6)
        if typ == "shadow":
            dx, dy = num(e, "dx", 0.012) * W, num(e, "dy", 0.02) * H
            m = np.float32([[1, 0, dx], [0, 1, dy]])
            sa = cv2.warpAffine(a, m, (a.shape[1], a.shape[0]))
            sa = cv2.GaussianBlur(sa, (0, 0), 1 + num(e, "blur", 0.5) * 18 * s)
            under.append((np.array(hex_rgb(e.get("color") or "#000000"), np.float32), sa * min(1.0, k)))
        elif typ == "glow":
            ga = cv2.GaussianBlur(a, (0, 0), 2 + num(e, "size", 0.5) * 30 * s)
            under.append((np.array(hex_rgb(e.get("color") or "#ffe9a8"), np.float32), np.clip(ga * 1.6 * k, 0, 1)))
        elif typ == "outline":
            r = max(1, int(num(e, "size", 0.3) * 12 * s))
            oa = cv2.dilate(a, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1)))
            under.append((np.array(hex_rgb(e.get("color") or "#ffffff"), np.float32), oa * min(1.0, k * 1.5)))
        elif typ == "reflection":
            ys, xs = np.nonzero(a > 0.05)
            if len(ys):
                bottom = int(ys.max())
                fl = cv2.flip(rgb, 0)
                fa = cv2.flip(a, 0)
                h = a.shape[0]
                shift = 2 * bottom - h + 2
                m = np.float32([[1, 0, 0], [0, 1, shift]])
                fl = cv2.warpAffine(fl, m, (a.shape[1], h))
                fa = cv2.warpAffine(fa, m, (a.shape[1], h))
                fade = np.clip(1 - (np.arange(h, dtype=np.float32) - bottom) / max(1, (h - bottom) * 0.8 + 1), 0, 1)
                fade[:bottom] = 0
                over_.append((fl, fa * fade[:, None] * 0.45 * k))
    return under, over_


def place_matrix(sw, sh, W, H, clip, lt, fit, extra_scale=1.0, dx=0.0, dy=0.0):
    tr = clip.get("transform") or {}
    x = kf(clip, "x", lt, num(tr, "x", 0.5)) + dx
    y = kf(clip, "y", lt, num(tr, "y", 0.5)) + dy
    sc = kf(clip, "scale", lt, num(tr, "scale", 1.0)) * extra_scale
    rot = kf(clip, "rotation", lt, num(tr, "rotation", 0.0))
    if fit == "fill":
        base = max(W / sw, H / sh)
    elif fit == "none":
        base = H / 1080.0
    elif fit == "text":
        base = 1.0
    else:
        base = min(W / sw, H / sh)
    s = base * sc
    fx = -1 if tr.get("flipH") else 1
    fy = -1 if tr.get("flipV") else 1
    c, si = math.cos(math.radians(-rot)), math.sin(math.radians(-rot))
    # canvas = T(x,y) · R · S · T(-centre)
    a, b = c * s * fx, -si * s * fy
    d, e = si * s * fx, c * s * fy
    tx = x * W - (a * sw / 2 + b * sh / 2)
    ty = y * H - (d * sw / 2 + e * sh / 2)
    return np.float32([[a, b, tx], [d, e, ty]]), s


class Ctx:
    def __init__(self, spec, W, H, fps, use_proxy, mode="edited"):
        self.spec = spec
        self.P = spec["project"]
        self.media = spec.get("media") or {}
        self.W, self.H, self.fps = W, H, fps
        self.use_proxy = use_proxy
        self.mode = mode
        self.tracks = {t["id"]: t for t in self.P.get("tracks", [])}
        self.prev_canvas = None


def media_frame(ctx, clip, T):
    m = ctx.media.get(clip.get("media") or "")
    if not m:
        return None
    kind = "image" if m.get("kind") == "image" else "video"
    path = m.get("proxy") if ctx.use_proxy and m.get("proxy") and os.path.exists(m.get("proxy")) else m.get("file")
    src = SOURCES.get(path, kind, clip.get("id") or "")
    if src is None:
        return None
    lt = T - num(clip, "start", 0)
    st = src_time(clip, lt, num(m, "duration", src.duration))
    if kind == "video" and clip.get("smooth") and (num(clip, "speed", 1) < 0.99 or (clip.get("keyframes") or {}).get("speed")):
        return smooth_frame(src, st)
    fr = src.frame(st)
    if fr is None:
        return None
    rgb, a = fr
    return rgb.copy(), (None if a is None else a.copy())


_dis = None


def smooth_frame(src, st):
    """slow motion with in-between pictures worked out from the movement (optical flow) instead of repeated frames"""
    global _dis
    fps = src.fps
    f0t = math.floor(st * fps + 1e-6) / fps
    u = st * fps - math.floor(st * fps + 1e-6)
    a = src.frame(f0t)
    if a is None:
        return None
    if u < 0.05:
        return a[0].copy(), (None if a[1] is None else a[1].copy())
    b = src.frame(f0t + 1 / fps)
    if b is None:
        return a[0].copy(), a[1]
    if _dis is None:
        _dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_FAST)
    g0 = cv2.cvtColor(a[0], cv2.COLOR_RGB2GRAY)
    g1 = cv2.cvtColor(b[0], cv2.COLOR_RGB2GRAY)
    flow = _dis.calc(g0, g1, None)
    h, w = g0.shape
    xs, ys = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    w0 = cv2.remap(a[0], xs - flow[..., 0] * u, ys - flow[..., 1] * u, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    back = _dis.calc(g1, g0, None)
    w1 = cv2.remap(b[0], xs - back[..., 0] * (1 - u), ys - back[..., 1] * (1 - u), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    out = cv2.addWeighted(w0, 1 - u, w1, u, 0)
    return out, (None if a[1] is None else a[1].copy())


def clip_source(ctx, clip, T):
    """the clip's own picture at time T: (rgb uint8, alpha uint8|None, fit)"""
    typ = clip.get("type") or "video"
    lt = T - num(clip, "start", 0)
    if typ in ("video", "image", "character"):
        fr = media_frame(ctx, clip, T)
        if fr is None:
            return None
        return fr[0], fr[1], clip.get("fit") or "fit"
    if typ == "text":
        ti = text_image(ctx.spec, clip.get("text") or {}, ctx.H)
        if ti is None:
            return None
        return ti[0].copy(), ti[1].copy(), "text"
    if typ == "color":
        # a colour (or top-to-bottom gradient) background; "color" stays the clip's colour grading
        fill = clip.get("fill") or (clip.get("color") if isinstance(clip.get("color"), str) else None) or "#000000"
        c = np.array(hex_rgb(fill), np.float32) * 255
        grad = clip.get("fill2") or clip.get("color2")
        if grad:      # a top-to-bottom gradient (a sky)
            c2 = np.array(hex_rgb(grad), np.float32) * 255
            u = np.linspace(0, 1, ctx.H, dtype=np.float32)[:, None, None]
            col = c * (1 - u) + c2 * u
        else:
            col = c[None, None, :]
        rgb = np.ascontiguousarray(np.broadcast_to(col, (ctx.H, ctx.W, 3)).astype(np.uint8))
        return rgb, None, "fill"
    return None


def render_layer(ctx, clip, T, track=None):
    """one clip placed on the canvas: (rgb float32 HxWx3, alpha float32 HxW) or None"""
    W, H = ctx.W, ctx.H
    lt = T - num(clip, "start", 0)
    dur = num(clip, "dur", 1)
    src = clip_source(ctx, clip, T)
    if src is None:
        return None
    rgb, a, fit = src
    edited = ctx.mode != "original"
    if edited and clip.get("key") and (clip["key"].get("type") or "none") != "none":
        a = chroma_key(rgb, a, clip["key"])
    if edited and clip.get("matte") and (clip["matte"].get("on", True) is not False):
        am = matte_alpha(ctx, clip, lt, rgb.shape[:2])
        if am is not None:
            a = am if a is None else np.minimum(a, am)
    sh, sw = rgb.shape[:2]
    # text animation
    op_anim, dxa, dya, sca, reveal = (1, 0, 0, 1, 1)
    if clip.get("type") == "text":
        op_anim, dxa, dya, sca, reveal = text_anim(clip, lt, dur)
    M, s = place_matrix(sw, sh, W, H, clip, lt, fit, sca, dxa, dya)
    if fit == "text":
        # text pictures are made at the output size already
        pass
    # shrink big pictures first (faster, and a cleaner result than warping down by a lot)
    if s < 0.7:
        nw, nh = max(1, int(sw * s * 1.05)), max(1, int(sh * s * 1.05))
        k = nw / sw
        rgb = cv2.resize(rgb, (nw, nh), interpolation=cv2.INTER_AREA)
        if a is not None:
            a = cv2.resize(a, (nw, nh), interpolation=cv2.INTER_AREA)
        M = M.copy()
        M[:, 0] /= k
        M[:, 1] /= (nh / sh)
        sw, sh = nw, nh
    rgbf = np.multiply(rgb, np.float32(1 / 255.0), dtype=np.float32)
    # an opaque picture (most videos) has no see-through map at all (af None) until something needs one: it is then
    # placed without the premultiply / divide over every pixel (see "place" below)
    cr = (clip.get("transform") or {}).get("crop") or {}
    crop_on = any(num(cr, k, 0) > 0 for k in ("l", "t", "r", "b"))
    nodes_on = edited and NODES.active(clip)
    if a is not None:
        af = np.multiply(a, np.float32(1 / 255.0), dtype=np.float32)
    elif nodes_on or crop_on or reveal < 1 or (edited and clip.get("fx")):
        af = np.ones((sh, sw), np.float32)
    else:
        af = None
    # 🔗 the clip's node graph builds its picture (at the size it is placed at)
    if nodes_on:
        rgbf, af = NODES.run(sys.modules[__name__], ctx, clip, lt, rgbf, af)
    # crop (the cut-away part becomes see-through)
    if crop_on:
        l, t_, r, b = (int(num(cr, k, 0) * n) for k, n in (("l", sw), ("t", sh), ("r", sw), ("b", sh)))
        af[:, :l] = 0
        af[:t_, :] = 0
        if r > 0:
            af[:, sw - r:] = 0
        if b > 0:
            af[sh - b:, :] = 0
    if reveal < 1:
        cut = int(sw * reveal)
        af[:, cut:] = 0
    if edited:
        c = dict(clip.get("color")) if isinstance(clip.get("color"), dict) else {}
        for k_ in COL.KEYS:
            if (clip.get("keyframes") or {}).get("color." + k_):
                c[k_] = kf(clip, "color." + k_, lt, num(c, k_, 0))
        if not COL.is_identity(c):
            rgbf = COL.apply(rgbf, c, seed=int(T * 1000))
        fxs = clip.get("fx") or []
        if fxs:
            rgbf, af = layer_fx_before(rgbf, af, fxs, lt)
    # place - only the part of the frame the picture (and its shadow / glow) covers is worked on
    fxs_after = (clip.get("fx") or []) if edited else []
    margin, to_bottom = fx_margin(fxs_after, W, H)
    corners = M @ np.float32([[0, 0, 1], [sw, 0, 1], [0, sh, 1], [sw, sh, 1]]).T
    x0 = max(0, int(math.floor(corners[0].min())) - margin)
    y0 = max(0, int(math.floor(corners[1].min())) - margin)
    x1 = min(W, int(math.ceil(corners[0].max())) + margin)
    y1 = H if to_bottom else min(H, int(math.ceil(corners[1].max())) + margin)
    if x1 <= x0 or y1 <= y0:
        return None
    M2 = M.copy()
    M2[0, 2] -= x0
    M2[1, 2] -= y0
    if af is None:
        prgb, pa = place_opaque(rgbf, M2, x1 - x0, y1 - y0)
    else:
        four = np.dstack([rgbf * af[..., None], af])       # premultiplied: clean edges when scaled / rotated
        placed = cv2.warpAffine(four, M2, (x1 - x0, y1 - y0), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT,
                                borderValue=(0, 0, 0, 0))
        pa = placed[..., 3]
        prgb = placed[..., :3] / np.maximum(pa, 1e-4)[..., None]
    tr = clip.get("transform") or {}
    op = kf(clip, "opacity", lt, num(tr, "opacity", 1.0)) * op_anim
    if edited and clip.get("fade"):
        fi, fo = num(clip["fade"], "in", 0), num(clip["fade"], "out", 0)
        if fi > 0:
            op *= min(1.0, max(0.0, lt / fi))
        if fo > 0:
            op *= min(1.0, max(0.0, (dur - lt) / fo))
    pa = pa * max(0.0, min(1.0, op))
    if fxs_after:
        under, over_ = layer_fx_after(prgb, pa, fxs_after, H / 1080, W, H)
        if under or over_:
            base_rgb, base_a = np.zeros_like(prgb), np.zeros_like(pa)
            for col, ua in under:
                base_rgb, base_a = composite(base_rgb, base_a, np.broadcast_to(col, prgb.shape), ua)
            for orgb, oa in over_:
                base_rgb, base_a = composite(base_rgb, base_a, orgb, oa)
            prgb, pa = composite(base_rgb, base_a, prgb, pa)
    return Layer(prgb.astype(np.float32, copy=False), pa.astype(np.float32, copy=False), x0, y0)


def matte_alpha(ctx, clip, lt, shape):
    """🪄 the clip's AI cut-out (made once, Renderer2D/studio_matte.py) at this moment, at the picture's size; None when
    it is missing or does not cover this moment (the picture then shows whole)"""
    mt = clip["matte"]
    key = str(mt.get("key") or "")
    mdir = ctx.spec.get("matteDir")
    if not key or not mdir or "/" in key or "\\" in key or ".." in key:
        return None
    path = os.path.join(mdir, key + ".mkv")
    info = MATTE.info_of(path)
    if not info:
        return None
    m = ctx.media.get(clip.get("media") or "") or {}
    t = src_time(clip, lt, num(m, "duration", 1e9))
    rel = t - float(info.get("t0", 0))
    fps = float(info.get("fps", 30)) or 30.0
    n = int(info.get("frames", 0))
    if rel < -0.5 / fps or rel > (n - 0.5) / fps + 1e-6:
        return None
    src = SOURCES.get(path, "video", "%s:matte" % clip.get("id"))
    fr = src.frame(max(0.0, rel)) if src is not None else None
    if fr is None:
        return None
    a = fr[0][..., 0]
    h, w = shape
    if a.shape != (h, w):
        a = cv2.resize(a, (w, h), interpolation=cv2.INTER_LINEAR)
    return MATTE.adjust(np.ascontiguousarray(a), mt, h)


def place_opaque(rgbf, M, w, h):
    """an opaque picture placed by M into a w×h region: (straight colour, coverage). The same result as warping the
    premultiplied colour + alpha, but cheaper: a picture sitting exactly on whole pixels is only cut out (no warp at
    all), otherwise only the colour is warped and the coverage comes from warping a plain mask."""
    sh, sw = rgbf.shape[:2]
    lin = M[:, :2]
    if abs(lin[0, 0] - 1) < 1e-6 and abs(lin[1, 1] - 1) < 1e-6 and abs(lin[0, 1]) < 1e-6 and abs(lin[1, 0]) < 1e-6 \
            and abs(M[0, 2] - round(M[0, 2])) < 1e-4 and abs(M[1, 2] - round(M[1, 2])) < 1e-4:
        dx, dy = int(round(M[0, 2])), int(round(M[1, 2]))
        # region pixel (x, y) shows source pixel (x - dx, y - dy)
        sx0, sy0 = max(0, -dx), max(0, -dy)
        rx0, ry0 = max(0, dx), max(0, dy)
        cw, ch = min(sw - sx0, w - rx0), min(sh - sy0, h - ry0)
        if rx0 == 0 and ry0 == 0 and cw == w and ch == h:
            return rgbf[sy0:sy0 + h, sx0:sx0 + w], np.ones((h, w), np.float32)
        prgb = np.zeros((h, w, 3), np.float32)
        pa = np.zeros((h, w), np.float32)
        if cw > 0 and ch > 0:
            prgb[ry0:ry0 + ch, rx0:rx0 + cw] = rgbf[sy0:sy0 + ch, sx0:sx0 + cw]
            pa[ry0:ry0 + ch, rx0:rx0 + cw] = 1
        return prgb, pa
    prgb = cv2.warpAffine(rgbf, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0))
    pa = cv2.warpAffine(np.ones((sh, sw), np.float32), M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    # the warped colour is premultiplied by the coverage: straighten only the edge pixels
    edge = (pa > 1e-4) & (pa < 0.9999)
    if edge.any():
        prgb[edge] /= pa[edge][:, None]
    return prgb, pa


class Layer:
    """a placed picture: straight-alpha colour + alpha of the part of the frame it covers, from (x0, y0)"""
    __slots__ = ("rgb", "a", "x0", "y0")

    def __init__(self, rgb, a, x0=0, y0=0):
        self.rgb, self.a, self.x0, self.y0 = rgb, a, x0, y0

    def full(self, W, H):
        if self.x0 == 0 and self.y0 == 0 and self.a.shape == (H, W):
            return self.rgb, self.a
        rgb = np.zeros((H, W, 3), np.float32)
        a = np.zeros((H, W), np.float32)
        h, w = self.a.shape
        rgb[self.y0:self.y0 + h, self.x0:self.x0 + w] = self.rgb
        a[self.y0:self.y0 + h, self.x0:self.x0 + w] = self.a
        return rgb, a


def blend_onto(canvas, layer, mode="normal"):
    """a layer over the (opaque) canvas, only where it is"""
    h, w = layer.a.shape
    reg = canvas[layer.y0:layer.y0 + h, layer.x0:layer.x0 + w]
    top = layer.rgb
    if mode == "screen":
        top = 1 - (1 - reg) * (1 - top)
    elif mode == "add":
        top = np.minimum(1, reg + top)
    elif mode == "multiply":
        top = reg * top
    elif mode == "overlay":
        top = np.where(reg < 0.5, 2 * reg * top, 1 - 2 * (1 - reg) * (1 - top))
    elif mode == "lighten":
        top = np.maximum(reg, top)
    elif mode == "darken":
        top = np.minimum(reg, top)
    a = layer.a
    if a.min() >= 0.999:
        reg[...] = top
    else:
        reg += (top - reg) * a[..., None]
    return canvas


def composite(brgb, ba, trgb, ta, mode="normal"):
    """top (straight alpha) over bottom; returns straight-alpha result"""
    t = ta[..., None]
    if mode == "normal":
        mixed = trgb
    elif mode == "screen":
        mixed = 1 - (1 - brgb) * (1 - trgb)
    elif mode == "add":
        mixed = np.minimum(1, brgb + trgb)
    elif mode == "multiply":
        mixed = brgb * trgb
    elif mode == "overlay":
        mixed = np.where(brgb < 0.5, 2 * brgb * trgb, 1 - 2 * (1 - brgb) * (1 - trgb))
    elif mode == "lighten":
        mixed = np.maximum(brgb, trgb)
    elif mode == "darken":
        mixed = np.minimum(brgb, trgb)
    else:
        mixed = trgb
    out_a = ta + ba * (1 - ta)
    num_ = mixed * t + brgb * ba[..., None] * (1 - t)
    out = np.where(out_a[..., None] > 1e-5, num_ / np.maximum(out_a, 1e-5)[..., None], 0)
    return out.astype(np.float32, copy=False), out_a.astype(np.float32, copy=False)


# ============================================================================ transitions
TRANSITIONS = ("dissolve", "fadeblack", "fadewhite", "wipeleft", "wiperight", "wipeup", "wipedown", "slideleft",
               "slideright", "push", "zoom", "circle", "blur")


def prev_clip(ctx, clip):
    tid = clip.get("track")
    st = num(clip, "start", 0)
    best = None
    for c in ctx.P.get("clips", []):
        if c is clip or c.get("track") != tid or c.get("disabled"):
            continue
        end = num(c, "start", 0) + num(c, "dur", 0)
        if num(c, "start", 0) < st and end <= st + 1e-3 + num((clip.get("transition") or {}), "dur", 0):
            if best is None or end > num(best, "start", 0) + num(best, "dur", 0):
                best = c
    return best


def transition_mix(ctx, clip, T, layer):
    tr = clip.get("transition") or {}
    typ, d = tr.get("type") or "none", num(tr, "dur", 0)
    lt = T - num(clip, "start", 0)
    if typ == "none" or d <= 0 or lt >= d or layer is None:
        return layer
    u = max(0.0, min(1.0, lt / d))
    pc = prev_clip(ctx, clip)
    A = None
    if pc is not None:
        # the outgoing clip continues past its end for the transition (or holds its last frame)
        A = render_layer(ctx, pc, T)
    W, H = ctx.W, ctx.H
    brgb, ba = layer.full(W, H)
    argb, aa = A.full(W, H) if A is not None else (np.zeros_like(brgb), np.zeros_like(ba))
    out = _transition(typ, u, W, H, argb, aa, brgb, ba)
    return layer if out is None else Layer(out[0].astype(np.float32, copy=False), np.clip(out[1], 0, 1).astype(np.float32, copy=False))


def _transition(typ, u, W, H, argb, aa, brgb, ba):
    x, y = FX.grid(H, W)
    soft = 0.04

    def mask_mix(m):
        m = m.astype(np.float32)
        return argb * (1 - m[..., None]) + brgb * m[..., None], aa * (1 - m) + ba * m

    if typ == "dissolve":
        return argb * (1 - u) + brgb * u, aa * (1 - u) + ba * u
    if typ in ("fadeblack", "fadewhite"):
        col = 0.0 if typ == "fadeblack" else 1.0
        if u < 0.5:
            k = u * 2
            return argb * (1 - k) + col * k, np.maximum(aa, k)
        k = (u - 0.5) * 2
        return brgb * k + col * (1 - k), np.maximum(ba, 1 - k)
    if typ.startswith("wipe"):
        if typ == "wipeleft":
            v = 1 - x / W
        elif typ == "wiperight":
            v = x / W
        elif typ == "wipeup":
            v = 1 - y / H
        else:
            v = y / H
        return mask_mix(np.clip((u * (1 + soft) - v) / soft, 0, 1))
    if typ in ("slideleft", "slideright", "push"):
        sgn = -1 if typ in ("slideleft", "push") else 1
        e = ease(u, "inout")
        off = (1 - e) * W * (-sgn)
        mB = np.float32([[1, 0, off], [0, 1, 0]])
        bb = cv2.warpAffine(np.dstack([brgb * ba[..., None], ba]), mB, (W, H))
        if typ == "push":
            mA = np.float32([[1, 0, off - W * (-sgn)], [0, 1, 0]])
            A4 = cv2.warpAffine(np.dstack([argb * aa[..., None], aa]), mA, (W, H))
        else:
            A4 = np.dstack([argb * aa[..., None], aa])
        b_a = bb[..., 3]
        out_a = b_a + A4[..., 3] * (1 - b_a)
        out = (bb[..., :3] + A4[..., :3] * (1 - b_a[..., None])) / np.maximum(out_a, 1e-5)[..., None]
        return out, out_a
    if typ == "zoom":
        e = ease(u, "out")
        m = cv2.getRotationMatrix2D((W / 2, H / 2), 0, 0.6 + 0.4 * e)
        bb = cv2.warpAffine(np.dstack([brgb * ba[..., None], ba]), m, (W, H))
        b_a = bb[..., 3] * u
        out_a = b_a + aa * (1 - b_a)
        out = (bb[..., :3] * u + argb * aa[..., None] * (1 - b_a[..., None])) / np.maximum(out_a, 1e-5)[..., None]
        return out, out_a
    if typ == "circle":
        r = np.sqrt((x - W / 2) ** 2 + (y - H / 2) ** 2) / (math.hypot(W, H) / 2)
        return mask_mix(np.clip((u * (1 + soft) - r) / soft, 0, 1))
    if typ == "blur":
        k = 1 - abs(u - 0.5) * 2
        s = 0.5 + 18 * k * H / 1080
        r_ = argb * (1 - u) + brgb * u
        return cv2.GaussianBlur(r_, (0, 0), s), aa * (1 - u) + ba * u
    return None


# ============================================================================ frame
def active(clip, T):
    st = num(clip, "start", 0)
    return not clip.get("disabled") and st - 1e-6 <= T < st + num(clip, "dur", 0) - 1e-6


def camera_matrix(ctx, T):
    cam = ctx.P.get("camera") or {}
    W, H = ctx.W, ctx.H
    z = kf(cam, "zoom", T, num(cam, "zoom", 1.0))
    x = kf(cam, "x", T, num(cam, "x", 0.5))
    y = kf(cam, "y", T, num(cam, "y", 0.5))
    rot = kf(cam, "rotation", T, num(cam, "rotation", 0.0))
    shake = num(cam, "shake", 0.0)
    if abs(z - 1) < 1e-4 and abs(x - 0.5) < 1e-4 and abs(y - 0.5) < 1e-4 and abs(rot) < 1e-4 and shake <= 0:
        return None
    z = max(0.1, z)
    m = cv2.getRotationMatrix2D((x * W, y * H), rot, z)
    # keep the point (x, y) of the picture in the middle of the frame
    m[0, 2] += W / 2 - x * W
    m[1, 2] += H / 2 - y * H
    if shake > 0:
        dx, dy, r2 = FX.shake_offset(T, shake, 3, H)
        m[0, 2] += dx
        m[1, 2] += dy
    return m


def track_list(ctx):
    vt = [t for t in ctx.P.get("tracks", []) if (t.get("kind") or "video") == "video"]
    return vt


def render_frame(ctx, T, world_only=False):
    W, H = ctx.W, ctx.H
    bg = np.array(hex_rgb((ctx.P.get("settings") or {}).get("background") or "#000000"), np.float32)
    canvas = np.empty((H, W, 3), np.float32)
    canvas[:] = bg
    ca = None              # the canvas is always opaque (the project's background colour under everything)
    edited = ctx.mode != "original"
    tracks = track_list(ctx)
    clips = [c for c in ctx.P.get("clips", []) if active(c, T)]
    by_track = {}
    for c in clips:
        by_track.setdefault(c.get("track"), []).append(c)

    def do_track(tr, canvas, ca):
        if tr.get("hidden"):
            return canvas, ca
        role = tr.get("role") or "video"
        if not edited and role in ("effects", "adjust", "text", "subtitle"):
            return canvas, ca
        for c in sorted(by_track.get(tr["id"], []), key=lambda c: num(c, "start", 0)):
            typ = c.get("type")
            lt = T - num(c, "start", 0)
            if typ == "effect":
                fx = c.get("effect") or {}
                p = dict(fx)
                if (c.get("keyframes") or {}).get("intensity"):
                    p["intensity"] = kf(c, "intensity", lt, num(fx, "intensity", 0.6))
                p.setdefault("fadeIn", 0.25)
                p.setdefault("fadeOut", 0.25)
                p["seed"] = p.get("seed") or (int(hashlib.md5(c.get("id", "x").encode()).hexdigest()[:6], 16) % 1000)
                fctx = {"fps": ctx.fps, "dur": num(c, "dur", 1), "prev": None}
                if fx.get("name") == "motionblur":
                    fctx["prev"] = lambda dt, T=T: render_frame(ctx, max(0.0, T - dt), world_only=True)[0] if T - dt >= 0 else None
                canvas = FX.apply(fx.get("name") or "", canvas, lt, p, fctx)
                continue
            if typ == "adjust":
                col = dict(c.get("color") or {})
                for k_ in COL.KEYS:
                    if (c.get("keyframes") or {}).get("color." + k_):
                        col[k_] = kf(c, "color." + k_, lt, num(col, k_, 0))
                op = num(c, "opacity", 1.0)
                g = COL.apply(canvas, col, seed=int(T * 1000))
                for e in c.get("fx") or []:
                    if e.get("type") == "fxlib" and e.get("name") in FX.EFFECTS:
                        g = FX.apply(e["name"], g, lt, e, {"fps": ctx.fps, "dur": num(c, "dur", 1)})
                canvas = canvas * (1 - op) + g * op if op < 0.999 else g
                continue
            layer = render_layer(ctx, c, T, tr)
            if edited:
                layer = transition_mix(ctx, c, T, layer)
            if layer is None:
                continue
            canvas = blend_onto(canvas, layer, (c.get("blend") or "normal") if edited else "normal")
        return canvas, ca

    world = [t for t in tracks if (t.get("role") or "video") not in SCREEN_ROLES]
    screen_ = [t for t in tracks if (t.get("role") or "video") in SCREEN_ROLES]
    for tr in world:
        canvas, ca = do_track(tr, canvas, ca)
    if edited:
        cm = camera_matrix(ctx, T)
        if cm is not None:
            canvas = cv2.warpAffine(canvas, cm, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    if world_only:
        return canvas, ca
    for tr in screen_:
        canvas, ca = do_track(tr, canvas, ca)
    if edited:
        master = (ctx.P.get("color") or {})
        if not COL.is_identity(master):
            canvas = COL.apply(canvas, master, seed=int(T * 1000))
    canvas = np.ascontiguousarray(canvas, np.float32)
    if not canvas.flags.writeable or canvas.base is not None:
        canvas = canvas.copy()
    return np.clip(canvas, 0, 1, out=canvas), ca


def project_duration(P):
    end = 0.0
    for c in P.get("clips", []):
        if not c.get("disabled"):
            end = max(end, num(c, "start", 0) + num(c, "dur", 0))
    return end


# ============================================================================ audio
def atempo_chain(sp):
    parts = []
    while sp > 2.0:
        parts.append("atempo=2.0")
        sp /= 2.0
    while sp < 0.5:
        parts.append("atempo=0.5")
        sp /= 0.5
    if abs(sp - 1) > 1e-3:
        parts.append("atempo=%.5f" % sp)
    return parts


def audio_chain(au, dur):
    f = []
    g = num(au, "gain", 0.0)
    if abs(g) > 1e-3:
        f.append("volume=%.2fdB" % g)
    if num(au, "denoise", 0) > 0:
        k = num(au, "denoise", 0)
        f.append("afftdn=nr=%.1f:nf=-%d:tn=1" % (6 + 30 * k, int(30 + 20 * k)))
        if k > 0.6:
            f.append("anlmdn=s=%.5f" % (0.00005 + 0.0004 * k))
    if au.get("isolate"):
        f += ["highpass=f=120", "lowpass=f=7500", "afftdn=nr=20:nf=-35"]
    if au.get("voiceClear"):
        f += ["highpass=f=85", "equalizer=f=250:width_type=o:width=1.2:g=-2", "equalizer=f=3200:width_type=o:width=1.4:g=4",
              "acompressor=threshold=-20dB:ratio=3:attack=8:release=180:makeup=2"]
    eq = au.get("eq") or {}
    if num(eq, "low", 0):
        f.append("bass=g=%.1f:f=110" % num(eq, "low", 0))
    if num(eq, "mid", 0):
        f.append("equalizer=f=1200:width_type=o:width=1.5:g=%.1f" % num(eq, "mid", 0))
    if num(eq, "high", 0):
        f.append("treble=g=%.1f:f=5000" % num(eq, "high", 0))
    if au.get("compressor"):
        f.append("acompressor=threshold=-18dB:ratio=%.1f:attack=10:release=220:makeup=2" % (2 + 4 * num(au, "compAmount", 0.5)))
    if num(au, "reverb", 0) > 0:
        k = num(au, "reverb", 0)
        f.append("aecho=0.8:0.88:40|67|97|131:%.3f|%.3f|%.3f|%.3f" % (0.32 * k, 0.26 * k, 0.2 * k, 0.15 * k))
    if num(au, "echo", 0) > 0:
        k = num(au, "echo", 0)
        f.append("aecho=0.85:0.9:%d|%d:%.3f|%.3f" % (int(280 + 200 * k), int(560 + 400 * k), 0.45 * k, 0.25 * k))
    pan = num(au, "pan", 0)
    if abs(pan) > 1e-3:
        l, r = min(1.0, 1 - pan), min(1.0, 1 + pan)
        f.append("pan=stereo|c0=%.3f*c0|c1=%.3f*c1" % (l, r))
    if au.get("limiter"):
        f.append("alimiter=limit=0.9:level=disabled")
    fi, fo = num(au, "fadeIn", 0), num(au, "fadeOut", 0)
    if fi > 0:
        f.append("afade=t=in:st=0:d=%.3f" % min(fi, dur))
    if fo > 0:
        f.append("afade=t=out:st=%.3f:d=%.3f" % (max(0, dur - fo), min(fo, dur)))
    return f


def build_audio(spec, out_wav, total):
    """mixes every audible clip (cut, speed, effects, placed in time) per track, ducks the music under the
    dialogue, and makes the master; returns True when there was any sound"""
    P = spec["project"]
    media = spec.get("media") or {}
    tracks = {t["id"]: t for t in P.get("tracks", [])}
    solo = [t["id"] for t in P.get("tracks", []) if t.get("solo")]
    inputs, chains, per_track = [], [], {}
    for c in P.get("clips", []):
        if c.get("disabled") or c.get("freeze"):
            continue
        tr = tracks.get(c.get("track"))
        if tr is None or tr.get("muted") or (solo and tr["id"] not in solo):
            continue
        m = media.get(c.get("media") or "")
        if not m or not m.get("hasAudio"):
            continue
        typ = c.get("type")
        au = c.get("audio") or {}
        if typ not in ("audio", "video") or au.get("mute"):
            continue
        dur = num(c, "dur", 0)
        if dur <= 0.02:
            continue
        sp = num(c, "speed", 1.0) or 1.0
        t_in = num(c, "in", 0)
        idx = len(inputs) // 2
        inputs += ["-i", m["file"]]
        if (c.get("keyframes") or {}).get("speed") and not c.get("loop"):
            # ⏱ speed curve: short pieces, each at its own speed (pitch kept), joined back together
            pieces = int(min(160, max(1, math.ceil(dur / 0.2))))
            used = src_used(c, dur)
            seg = dur / pieces
            names = ["p%d_%d" % (idx, k) for k in range(pieces)]
            parts = ["[%d:a]asplit=%d%s" % (idx, pieces, "".join("[%s]" % n for n in names))] if pieces > 1 else []
            for k in range(pieces):
                a, b = src_used(c, k * seg), src_used(c, (k + 1) * seg)
                if c.get("reverse"):
                    a, b = used - b, used - a
                ln = max(1e-3, b - a)
                pf = ["atrim=start=%.4f:end=%.4f" % (t_in + a, t_in + a + ln), "asetpts=PTS-STARTPTS", "aresample=48000"]
                if c.get("reverse"):
                    pf.append("areverse")
                pf += atempo_chain(ln / seg)
                pf += ["aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo",
                       "apad=whole_dur=%.4f" % seg, "atrim=end=%.4f" % seg]
                src_lab = ("[%s]" % names[k]) if pieces > 1 else ("[%d:a]" % idx)
                parts.append("%s%s[%s_o]" % (src_lab, ",".join(pf), names[k]))
            lab = "c%d" % idx
            joined = "".join("[%s_o]" % n for n in names)
            f = ["aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo"] + audio_chain(au, dur)
            delay = int(round(num(c, "start", 0) * 1000))
            f.append("adelay=%d|%d" % (delay, delay))
            chains.append(";".join(parts) + ";%sconcat=n=%d:v=0:a=1,%s[%s]" % (joined, pieces, ",".join(f), lab))
            per_track.setdefault(tr["id"], []).append(lab)
            continue
        if c.get("loop") and num(m, "duration", 0) > 0:
            # a short sound repeated for the whole clip
            f = ["atrim=start=%.4f" % t_in, "asetpts=PTS-STARTPTS", "aresample=48000",
                 "aloop=loop=-1:size=%d" % int(max(0.05, num(m, "duration", 1) - t_in) * 48000),
                 "atrim=start=0:end=%.4f" % (dur * sp), "asetpts=PTS-STARTPTS"]
        else:
            f = ["atrim=start=%.4f:end=%.4f" % (t_in, t_in + dur * sp), "asetpts=PTS-STARTPTS", "aresample=48000"]
        if c.get("reverse"):
            f.append("areverse")
        f += atempo_chain(sp)
        f.append("aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo")
        f += audio_chain(au, dur)
        delay = int(round(num(c, "start", 0) * 1000))
        f.append("adelay=%d|%d" % (delay, delay))
        lab = "c%d" % idx
        chains.append("[%d:a]%s[%s]" % (idx, ",".join(f), lab))
        per_track.setdefault(tr["id"], []).append(lab)
    if not chains:
        return False
    track_out = {}
    for tid, labs in per_track.items():
        tr = tracks[tid]
        v = num(tr, "volume", 0.0)
        lab = "t_" + tid.replace("-", "_")
        src = "".join("[%s]" % l for l in labs)
        mix = ("%samix=inputs=%d:normalize=0:dropout_transition=0" % (src, len(labs))) if len(labs) > 1 else (src + "anull")
        # every track lasts the whole video: the ducking reads the voices as its side input, and a side input that
        # ends early would stop the music with it
        chains.append("%s,volume=%.2fdB,apad=whole_dur=%.3f[%s]" % (mix, v, total, lab))
        track_out[tid] = lab
    dialogue = [track_out[t] for t in track_out if (tracks[t].get("role") or "") in ("dialogue", "narration", "voice")]
    ducked = [t for t in track_out if tracks[t].get("duck") and (tracks[t].get("role") or "") not in ("dialogue", "narration", "voice")]
    finals = [track_out[t] for t in track_out if t not in ducked]
    if dialogue and ducked:
        # the voices push the music down while they speak
        n = len(ducked)
        dsrc = "".join("[%s]" % l for l in dialogue)
        if len(dialogue) > 1:
            chains.append("%samix=inputs=%d:normalize=0,asplit=%d%s" % (dsrc, len(dialogue), n + 1,
                                                                         "".join("[sc%d]" % i for i in range(n + 1))))
        else:
            chains.append("%sasplit=%d%s" % (dsrc, n + 1, "".join("[sc%d]" % i for i in range(n + 1))))
        finals = [l for l in finals if l not in dialogue] + ["sc%d" % n]
        for i, t in enumerate(ducked):
            amt = num(tracks[t], "duckAmount", 0.6)
            chains.append("[%s][sc%d]sidechaincompress=threshold=%.4f:ratio=%.1f:attack=25:release=450:makeup=1[d%d]"
                          % (track_out[t], i, 0.02, 2 + 8 * amt, i))
            finals.append("d%d" % i)
    else:
        finals += [track_out[t] for t in ducked]
    master = P.get("master") or {}
    src = "".join("[%s]" % l for l in finals)
    mix = ("%samix=inputs=%d:normalize=0:dropout_transition=0" % (src, len(finals))) if len(finals) > 1 else (src + "anull")
    tail = ["apad=whole_dur=%.3f" % total, "atrim=0:%.3f" % total]
    if master.get("normalize", True):
        tail.insert(0, "loudnorm=I=%.1f:TP=-1.5:LRA=11" % num(master, "loudness", -14))
        tail.insert(1, "aresample=48000")
    tail.append("alimiter=limit=0.95:level=disabled")
    if abs(num(master, "gain", 0)) > 1e-3:
        tail.insert(0, "volume=%.2fdB" % num(master, "gain", 0))
    chains.append("%s,%s[out]" % (mix, ",".join(tail)))
    fc = os.path.join(os.path.dirname(out_wav), "audio_graph.txt")
    with open(fc, "w", encoding="utf-8") as fh:
        fh.write(";\n".join(chains))
    cmd = [spec.get("ffmpeg") or "ffmpeg", "-hide_banner", "-loglevel", "error", "-y"] + inputs + \
          ["-/filter_complex", fc, "-map", "[out]", "-ac", "2", "-ar", "48000", "-c:a", "pcm_s16le", out_wav]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError("audio mix failed: " + r.stderr[-1500:])
    return True


# ============================================================================ commands
def to_u8(canvas):
    """0..1 floats → 0..255 bytes, rounded (OpenCV: one fast pass instead of numpy's three)"""
    c = np.ascontiguousarray(canvas, np.float32)
    if c.ndim == 3 and c.shape[2] > 4:
        return (np.clip(c, 0, 1) * 255 + 0.5).astype(np.uint8)
    return cv2.convertScaleAbs(cv2.max(c, 0.0), alpha=255.0)


def still(spec, T, w, out, mode="edited", quality=86):
    P = spec["project"]
    s = P.get("settings") or {}
    PW, PH = int(num(s, "width", 1920)), int(num(s, "height", 1080))
    w = int(min(max(64, w), 3840))
    h = int(round(PH * w / PW / 2) * 2)
    ctx = Ctx(spec, w, h, num(s, "fps", 30), use_proxy=w <= 960, mode=mode)
    img, _ = render_frame(ctx, T)
    bgr = cv2.cvtColor(to_u8(img), cv2.COLOR_RGB2BGR)
    if out.lower().endswith(".png"):
        cv2.imwrite(out, bgr)
    else:
        cv2.imwrite(out, bgr, [cv2.IMWRITE_JPEG_QUALITY, int(quality)])


def serve():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        rid = None
        try:
            req = json.loads(line)
            rid = req.get("id")
            cmd = req.get("cmd")
            if cmd == "ping":
                print(json.dumps({"id": rid, "ok": True}), flush=True)
                continue
            if cmd == "still":
                with open(req["spec"], encoding="utf-8-sig") as fh:
                    spec = json.load(fh)
                t0 = time.time()
                still(spec, float(req.get("t", 0)), int(req.get("w", 640)), req["out"], req.get("mode") or "edited")
                print(json.dumps({"id": rid, "ok": True, "ms": int((time.time() - t0) * 1000)}), flush=True)
                continue
            if cmd == "quit":
                break
            print(json.dumps({"id": rid, "ok": False, "error": "unknown command"}), flush=True)
        except Exception as e:  # keep serving
            import traceback
            log(traceback.format_exc())
            print(json.dumps({"id": rid, "ok": False, "error": str(e)[:400]}), flush=True)


def arg(name, default):
    if name in sys.argv:
        i = sys.argv.index(name)
        if i + 1 < len(sys.argv):
            return sys.argv[i + 1]
    return default


def render(spec_path, out):
    with open(spec_path, encoding="utf-8-sig") as fh:
        spec = json.load(fh)
    P = spec["project"]
    s = P.get("settings") or {}
    PW, PH = int(num(s, "width", 1920)), int(num(s, "height", 1080))
    W = int(arg("--w", PW))
    H = int(arg("--h", 0)) or int(round(PH * W / PW / 2) * 2)
    W -= W % 2
    H -= H % 2
    fps = float(arg("--fps", num(s, "fps", 30)))
    crf = int(arg("--crf", 18))
    preview = "--preview" in sys.argv
    total = project_duration(P)
    if total <= 0:
        raise SystemExit("The timeline is empty.")
    n = max(1, int(math.ceil(total * fps - 1e-6)))
    work = os.path.dirname(os.path.abspath(out))
    wav = os.path.join(work, os.path.splitext(os.path.basename(out))[0] + ".mix.wav")
    log("PHASE audio")
    has_audio = build_audio(spec, wav, n / fps)
    ff = spec.get("ffmpeg") or "ffmpeg"
    codec = arg("--codec", "h264")
    gpu, why = pick_encoder(codec, arg("--encoder", "cpu"), ff, spec.get("gpuCache") or spec.get("cache"))
    workers = int(arg("--workers", max(1, min(6, (os.cpu_count() or 2) // 2))))
    if n < 90:
        workers = 1
    log("PHASE video")
    t0 = time.time()
    segs = []
    seg_ext = ".mov"        # exact frame timing (MKV's millisecond clock makes 30 fps "30.01")
    stem = os.path.join(work, os.path.splitext(os.path.basename(out))[0])

    def encode_all(vargs):
        del segs[:]
        if workers <= 1:
            seg = stem + ".part0" + seg_ext
            segs.append(seg)
            render_chunk((spec_path, 0, n, W, H, fps, preview, vargs, seg, ff, None))
            return
        import multiprocessing as mp
        bounds = [round(n * k / workers) for k in range(workers + 1)]
        counter = mp.Value("i", 0)
        jobs = []
        for k in range(workers):
            seg = stem + ".part%d" % k + seg_ext
            segs.append(seg)
            jobs.append((spec_path, bounds[k], bounds[k + 1], W, H, fps, preview, vargs, seg, ff, None))
        with mp.Pool(workers, initializer=_init_worker, initargs=(counter,)) as pool:
            res = pool.map_async(render_chunk, jobs)
            while not res.ready():
                res.wait(1.0)
                print("PROGRESS %d %d %.1f" % (min(n, counter.value), n, time.time() - t0), flush=True)
            res.get()

    try:
        if gpu:
            print("ENCODER gpu %s %s" % (gpu, why), flush=True)
            try:
                encode_all(video_args(codec, crf, preview, gpu))
            except (RuntimeError, OSError) as e:
                # the card refused (too many sessions, driver trouble …): the whole video again on the processor
                lines = [ln for ln in str(e).strip().splitlines() if ln.strip()] or ["?"]
                why_not = next((ln for ln in lines if gpu in ln), lines[-1])      # the encoder's own complaint first
                log("GPU encoding failed (%s) – encoding on the processor instead" % why_not.strip()[:300])
                print("ENCODER cpu-fallback %s" % gpu, flush=True)
                for f in segs:
                    try:
                        os.remove(f)
                    except OSError:
                        pass
                t0 = time.time()
                encode_all(video_args(codec, crf, preview))
        else:
            print("ENCODER cpu %s" % why, flush=True)
            encode_all(video_args(codec, crf, preview))
        # join the parts (no re-encoding) and add the sound
        lst = stem + ".parts.txt"
        with open(lst, "w", encoding="utf-8") as fh:
            for sg in segs:
                fh.write("file '%s'\n" % sg.replace("\\", "/").replace("'", "'\\''"))
        cmd = [ff, "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst]
        if has_audio:
            cmd += ["-i", wav, "-map", "0:v", "-map", "1:a"]
        cmd += ["-c:v", "copy"]
        if has_audio:
            cmd += ["-c:a", "pcm_s16le" if codec in ("prores", "dnxhr") else "aac", "-b:a", "192k"]
        if codec == "h265":
            cmd += ["-tag:v", "hvc1"]
        if out.lower().endswith(".mp4"):
            cmd += ["-movflags", "+faststart"]
        cmd += [out]
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode != 0:
            raise SystemExit("joining the parts failed: " + r.stderr[-1500:])
    finally:
        for f in segs + [wav, stem + ".parts.txt"]:
            try:
                if os.path.exists(f):
                    os.remove(f)
            except OSError:
                pass
    print("PROGRESS %d %d %.1f" % (n, n, time.time() - t0), flush=True)
    print("DONE %d frames %.1fs" % (n, time.time() - t0), flush=True)


# ============================================================================ ⚡ graphics-card (GPU) encoding
# Drawing the frames stays on the processor (on this kind of PC OpenCL / GPU decoding were measured slower, because the
# pictures must go to the card and back); the encoding of H.264 / H.265 moves to the graphics card's own video encoder
# (NVIDIA NVENC, AMD AMF, Intel Quick Sync), which frees the processor for drawing. Which one works is found out once by a
# tiny test encode and remembered; if the card fails during an export, the export is made again on the processor.
GPU_CANDIDATES = {
    "h264": [("h264_nvenc", "NVIDIA NVENC"), ("h264_amf", "AMD AMF"), ("h264_qsv", "Intel Quick Sync")],
    "h265": [("hevc_nvenc", "NVIDIA NVENC"), ("hevc_amf", "AMD AMF"), ("hevc_qsv", "Intel Quick Sync")],
}


def gpu_encoders(ff, cache_dir=None, fresh=False):
    """{"h264": [name, vendor] | None, "h265": …} – the graphics-card encoders that really work on this PC"""
    key = None
    path = None
    try:
        st = os.stat(ff) if os.path.isabs(ff) and os.path.exists(ff) else None
        key = "%s|%s|%s" % (ff, st.st_size if st else 0, int(st.st_mtime) if st else 0)
    except OSError:
        pass
    if cache_dir:
        path = os.path.join(cache_dir, "gpu_encoders.json")
        if not fresh and os.path.exists(path):
            try:
                with open(path, encoding="utf-8") as fh:
                    d = json.load(fh)
                if d.get("key") == key and time.time() - d.get("at", 0) < 7 * 86400:
                    return d["found"]
            except (OSError, ValueError, KeyError):
                pass
    found = {}
    for codec, cands in GPU_CANDIDATES.items():
        found[codec] = None
        for name, vendor in cands:
            cmd = [ff, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=0.5",
                   ] + gpu_args(name, 20, False) + ["-f", "null", "-"]
            try:
                r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
                if r.returncode == 0:
                    found[codec] = [name, vendor]
                    break
            except (OSError, subprocess.TimeoutExpired):
                pass
    if path:
        try:
            os.makedirs(cache_dir, exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                json.dump({"key": key, "at": time.time(), "found": found}, fh)
        except OSError:
            pass
    return found


def gpu_args(name, crf, preview):
    """encoder settings for about the same quality as the processor's x264 / x265 at this crf. AMF was measured on this
    project's PC (Radeon RX 550): qp crf+3 / +5 / +7 ≈ x264 crf's quality (PSNR 44.7 vs 44.4 dB at crf 18) with a ~20 %
    bigger file; NVENC / Quick Sync use the makers' usual equivalents (not measured here: no such card)"""
    if name.endswith("_nvenc"):
        return ["-c:v", name, "-preset", "p2" if preview else "p5", "-tune", "hq", "-rc", "vbr", "-cq", str(crf + 2), "-b:v", "0",
                "-pix_fmt", "yuv420p"]
    if name.endswith("_amf"):
        return ["-c:v", name, "-usage", "transcoding", "-quality", "speed" if preview else "quality", "-rc", "cqp",
                "-qp_i", str(crf + 3), "-qp_p", str(crf + 5), "-qp_b", str(crf + 7), "-pix_fmt", "yuv420p"]
    if name.endswith("_qsv"):
        return ["-c:v", name, "-preset", "faster" if preview else "medium", "-global_quality", str(crf + 3), "-pix_fmt", "nv12"]
    raise ValueError(name)


def pick_encoder(codec, mode, ff, cache_dir):
    """mode auto / gpu / cpu → (gpu encoder name, vendor) or (None, why not)"""
    if mode == "cpu":
        return None, "the processor was chosen"
    if codec not in GPU_CANDIDATES:
        return None, "%s is made on the processor (graphics cards have no %s encoder)" % (codec.upper(), codec.upper())
    found = gpu_encoders(ff, cache_dir).get(codec)
    if not found:
        return None, "no graphics-card %s encoder works on this PC" % codec.upper()
    return found[0], found[1]


def video_args(codec, crf, preview, gpu=None):
    if gpu:
        return gpu_args(gpu, crf, preview)
    if codec == "prores":
        return ["-c:v", "prores_ks", "-profile:v", "3", "-pix_fmt", "yuv422p10le"]
    if codec == "dnxhr":
        return ["-c:v", "dnxhd", "-profile:v", "dnxhr_hq", "-pix_fmt", "yuv422p"]
    if codec == "h265":
        return ["-c:v", "libx265", "-preset", "medium", "-crf", str(crf + 2), "-pix_fmt", "yuv420p"]
    return ["-c:v", "libx264", "-preset", "veryfast" if preview else "medium", "-crf", str(crf), "-pix_fmt", "yuv420p"]


_counter = None


def _init_worker(counter):
    global _counter
    _counter = counter
    cv2.setNumThreads(2)


def render_chunk(job):
    """frames [a, b) into one video part (its own encoder)"""
    spec_path, a, b, W, H, fps, preview, vargs, seg, ff, _ = job
    with open(spec_path, encoding="utf-8-sig") as fh:
        spec = json.load(fh)
    cmd = [ff, "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "%dx%d" % (W, H),
           "-r", "%g" % fps, "-i", "-"] + vargs + ["-frames:v", str(b - a), seg]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    ctx = Ctx(spec, W, H, fps, use_proxy=preview and W <= 960)
    t0 = time.time()
    try:
        for i in range(a, b):
            img, _ = render_frame(ctx, i / fps)
            proc.stdin.write(to_u8(img).tobytes())
            if _counter is not None:
                with _counter.get_lock():
                    _counter.value += 1
            elif (i - a) % 5 == 0 or i == b - 1:
                print("PROGRESS %d %d %.1f" % (i + 1, b, time.time() - t0), flush=True)
        proc.stdin.close()
    except OSError:          # the encoder stopped (Windows says "Invalid argument" for a closed pipe): its own message below
        pass
    err = proc.stderr.read().decode("utf-8", "replace")
    if proc.wait() != 0:
        raise RuntimeError("encoding failed: " + err[-1500:])
    return b - a


def removebg(src, dst):
    """cuts the background out of a picture: a plain background by its colour from the edges, a busy one with
    GrabCut (the thing is assumed to be in the middle). Keeps the existing see-through parts."""
    im = Image.open(src).convert("RGBA")
    a0 = np.asarray(im)
    rgb = np.ascontiguousarray(a0[..., :3])
    h, w = rgb.shape[:2]
    border = np.concatenate([rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]]).astype(np.float32)
    med = np.median(border, axis=0)
    spread = np.median(np.abs(border - med).sum(1))
    if spread < 40:
        # plain: flood from every edge pixel that matches the background colour
        lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB).astype(np.float32)
        mc = cv2.cvtColor(med.astype(np.uint8)[None, None], cv2.COLOR_RGB2LAB).astype(np.float32)[0, 0]
        d = np.linalg.norm(lab - mc, axis=2)
        cand = (d < 18 + spread * 0.6).astype(np.uint8)
        n, labels = cv2.connectedComponents(cand, connectivity=4)
        edge_labels = set(np.unique(np.concatenate([labels[0], labels[-1], labels[:, 0], labels[:, -1]]))) - {0}
        bgmask = np.isin(labels, list(edge_labels))
        fg = (~bgmask).astype(np.uint8) * 255
        method = "plain"
    else:
        mask = np.zeros((h, w), np.uint8)
        rect = (int(w * 0.03), int(h * 0.03), int(w * 0.94), int(h * 0.94))
        bgd, fgd = np.zeros((1, 65), np.float64), np.zeros((1, 65), np.float64)
        scale = min(1.0, 800 / max(h, w))
        small = cv2.resize(rgb, (int(w * scale), int(h * scale))) if scale < 1 else rgb
        m2 = np.zeros(small.shape[:2], np.uint8)
        r2 = tuple(int(v * scale) for v in rect)
        cv2.grabCut(cv2.cvtColor(small, cv2.COLOR_RGB2BGR), m2, r2, bgd, fgd, 5, cv2.GC_INIT_WITH_RECT)
        fg_small = np.where((m2 == cv2.GC_FGD) | (m2 == cv2.GC_PR_FGD), 255, 0).astype(np.uint8)
        fg = cv2.resize(fg_small, (w, h), interpolation=cv2.INTER_LINEAR) if scale < 1 else fg_small
        method = "grabcut"
    # tidy: biggest parts only, soft edge
    fg = cv2.morphologyEx(fg, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
    alpha = cv2.GaussianBlur(fg, (0, 0), 0.8)
    alpha = np.minimum(alpha, a0[..., 3])
    out = np.dstack([rgb, alpha])
    Image.fromarray(out, "RGBA").save(dst)
    print(json.dumps({"ok": True, "method": method, "kept": round(float((alpha > 128).mean()), 3)}))


def track(spec_path, media_id, t0, t1, x, y, w, h, out):
    """follows the boxed thing from t0 to t1; writes [[t, cx, cy], ...] (0..1 of the picture)"""
    with open(spec_path, encoding="utf-8-sig") as fh:
        spec = json.load(fh)
    m = spec["media"][media_id]
    src = VideoSrc(m["file"])
    fps = src.fps
    first = src.frame(t0)
    if first is None:
        raise SystemExit("no picture at that moment")
    sw, sh = src.w, src.h
    box = (int(x * sw), int(y * sh), max(4, int(w * sw)), max(4, int(h * sh)))
    tr = cv2.TrackerMIL_create() if hasattr(cv2, "TrackerMIL_create") else cv2.TrackerMIL.create()
    tr.init(cv2.cvtColor(first[0], cv2.COLOR_RGB2BGR), box)
    pts = [[t0, (box[0] + box[2] / 2) / sw, (box[1] + box[3] / 2) / sh]]
    step = max(1, int(round(fps / 15)))
    t = t0
    lost = 0
    while t < t1:
        t += step / fps
        fr = src.frame(t)
        if fr is None:
            break
        ok, b = tr.update(cv2.cvtColor(fr[0], cv2.COLOR_RGB2BGR))
        if ok:
            pts.append([round(t, 3), round((b[0] + b[2] / 2) / sw, 4), round((b[1] + b[3] / 2) / sh, 4)])
            lost = 0
        else:
            lost += 1
            if lost > 15:
                break
    # smooth the path a little
    if len(pts) > 4:
        arr = np.array(pts)
        for k in (1, 2):
            arr[:, k] = np.convolve(np.pad(arr[:, k], 2, mode="edge"), np.ones(5) / 5, mode="valid")
        pts = arr.round(4).tolist()
    with open(out, "w", encoding="utf-8") as fh:
        json.dump({"points": pts, "lostAt": None if t >= t1 else round(t, 3)}, fh)
    print(json.dumps({"ok": True, "points": len(pts)}))


def alphabox(frames_dir):
    """the box (over all frames) that holds everything drawn on the see-through character frames"""
    files = sorted(f for f in os.listdir(frames_dir) if f.startswith("ch_") and f.endswith(".png"))
    if not files:
        raise SystemExit("no character frames")
    x0 = y0 = 1 << 30
    x1 = y1 = -1
    step = max(1, len(files) // 60)
    for f in files[::step] + [files[-1]]:
        a = np.asarray(Image.open(os.path.join(frames_dir, f)).getchannel("A"))
        ys, xs = np.nonzero(a > 8)
        if len(ys):
            x0, y0, x1, y1 = min(x0, xs.min()), min(y0, ys.min()), max(x1, xs.max()), max(y1, ys.max())
    if x1 < 0:
        raise SystemExit("nothing was drawn")
    h, w = a.shape
    pad = 12
    x0, y0 = max(0, x0 - pad), max(0, y0 - pad)
    x1, y1 = min(w - 1, x1 + pad), min(h - 1, y1 + pad)
    bw, bh = (x1 - x0 + 1) // 2 * 2, (y1 - y0 + 1) // 2 * 2
    print("BOX %d %d %d %d" % (x0, y0, bw, bh), flush=True)


def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    cmd = sys.argv[1]
    if cmd == "alphabox":
        return alphabox(sys.argv[2])
    if cmd == "serve":
        serve()
    elif cmd == "render":
        render(sys.argv[2], sys.argv[3])
    elif cmd == "still":
        with open(sys.argv[2], encoding="utf-8-sig") as fh:
            spec = json.load(fh)
        still(spec, float(sys.argv[3]), int(arg("--w", 640)), sys.argv[4], arg("--mode", "edited"))
    elif cmd == "gpu":
        # python studio_engine.py gpu <ffmpeg> <cache dir> [--fresh] → which graphics-card encoders work
        print(json.dumps(gpu_encoders(sys.argv[2], sys.argv[3], "--fresh" in sys.argv)), flush=True)
    elif cmd == "removebg":
        # --model people / object / detail / both = the 🪄 AI cut-out (studio_matte.py); without it: plain colour / GrabCut
        if arg("--model", ""):
            MATTE.picture(sys.argv[2], sys.argv[3], arg("--model", "people"), arg("--models", "."))
        else:
            removebg(sys.argv[2], sys.argv[3])
    elif cmd == "matte":
        # python studio_engine.py matte spec.json <media id> <t0> <t1> <model> <out.mkv> <models dir>
        with open(sys.argv[2], encoding="utf-8-sig") as fh:
            spec = json.load(fh)
        m = (spec.get("media") or {}).get(sys.argv[3]) or {}
        if not m.get("file") or not os.path.exists(m["file"]):
            raise SystemExit("No such video.")
        MATTE.video(m["file"], sys.argv[7], sys.argv[6], sys.argv[8], float(sys.argv[4]), float(sys.argv[5]), spec.get("ffmpeg") or "ffmpeg")
    elif cmd == "track":
        track(sys.argv[2], sys.argv[3], *(float(v) for v in sys.argv[4:10]), sys.argv[10])
    else:
        raise SystemExit("unknown command " + cmd)


if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    main()

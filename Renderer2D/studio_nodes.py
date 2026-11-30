"""
🔗 Node compositor of the Editing Studio: a clip can carry a small node graph ("comp") that builds its picture -
like the Fusion page of DaVinci Resolve. Every node takes pictures in and gives one picture out; the "out" node is
what the clip shows on the timeline (it is then placed, coloured and animated like any clip).

    clip["comp"] = {"on": true, "nodes": [{"id", "type", "x", "y", "p": {params}, "in": {port: node id}}]}

Pictures are (rgb float32 HxWx3 straight colour 0..1, alpha float32 HxW) at the clip's picture size. A numeric
parameter can be animated with the clip's keyframes, named "n.<node id>.<param>" (clip-local time).
The node types and their parameters are listed for the website in Services/EditCatalog.cs (NodeTypes).
"""
import hashlib
import math

import cv2
import numpy as np

import studio_color as COL
import studio_fx as FX

LUMA = np.array([0.2126, 0.7152, 0.0722], np.float32)
TYPES = ("in", "media", "solid", "mask", "merge", "transform", "crop", "key", "matte", "grade", "blur", "glow",
         "invert", "fx", "out")


def active(clip):
    comp = clip.get("comp") or {}
    return bool(comp.get("nodes")) and comp.get("on", True) is not False


class Graph:
    def __init__(self, E, ctx, clip, lt, rgbf, af):
        self.E, self.ctx, self.clip, self.lt = E, ctx, clip, lt
        self.src = (rgbf, af)
        self.h, self.w = af.shape
        self.nodes = {n.get("id"): n for n in (clip.get("comp") or {}).get("nodes") or [] if n.get("id")}
        self.memo = {}

    # ---- parameters (keyframes win)
    def pv(self, n, k, d):
        return self.E.kf(self.clip, "n.%s.%s" % (n["id"], k), self.lt, self.E.num(n.get("p") or {}, k, d))

    def ps(self, n, k, d):
        v = (n.get("p") or {}).get(k)
        return d if v is None or v == "" else v

    def pb(self, n, k):
        return bool((n.get("p") or {}).get(k))

    def empty(self):
        return np.zeros((self.h, self.w, 3), np.float32), np.zeros((self.h, self.w), np.float32)

    # ---- evaluation (each node once per frame; a loop in the wiring gives nothing)
    def get(self, nid, depth=0):
        if not nid or nid not in self.nodes or depth > 64:
            return None
        if nid in self.memo:
            return self.memo[nid]
        self.memo[nid] = None
        n = self.nodes[nid]
        fn = getattr(self, "n_" + str(n.get("type")), None)
        r = None
        if fn is not None:
            try:
                r = fn(n, lambda port: self.get((n.get("in") or {}).get(port), depth + 1))
            except Exception as e:      # one bad node must not stop the export
                self.E.log("node %s (%s): %s" % (nid, n.get("type"), e))
                r = None
        if r is not None:
            rgb, a = r
            r = (np.ascontiguousarray(rgb, np.float32), np.ascontiguousarray(a, np.float32))
        self.memo[nid] = r
        return r

    def result(self):
        out = next((n for n in self.nodes.values() if n.get("type") == "out"), None)
        if out is None:
            return self.src
        r = self.get((out.get("in") or {}).get("img"))
        return self.src if r is None else r

    # ---- helpers
    @staticmethod
    def mask_of(m):
        """a mask picture → 0..1 weights (its shape × its brightness)"""
        if m is None:
            return None
        return np.clip(m[1] * (m[0] @ LUMA), 0, 1)

    def limit(self, orig, new, m):
        """new only where the mask is"""
        if m is None:
            return new
        k = self.mask_of(m)
        return orig[0] + (new[0] - orig[0]) * k[..., None], orig[1] + (new[1] - orig[1]) * k

    def warp(self, img, x, y, sc, rot, flip=False):
        if abs(x - 0.5) < 1e-5 and abs(y - 0.5) < 1e-5 and abs(sc - 1) < 1e-5 and abs(rot) < 1e-5 and not flip:
            return img
        w, h = self.w, self.h
        m = cv2.getRotationMatrix2D((w / 2, h / 2), rot, max(0.01, sc))     # + = anticlockwise, like a clip's Rotate
        if flip:      # mirrored about the centre first: A·F, and the centre stays where it is
            m[:, 0] = -m[:, 0]
            m[:, 2] = np.array([w / 2, h / 2]) - m[:, :2] @ np.array([w / 2, h / 2])
        m[0, 2] += (x - 0.5) * w
        m[1, 2] += (y - 0.5) * h
        rgb, a = img
        four = np.dstack([rgb * a[..., None], a])
        p = cv2.warpAffine(four, m, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))
        pa = p[..., 3]
        return p[..., :3] / np.maximum(pa, 1e-4)[..., None], pa

    def sigma(self, k):
        return 0.5 + 40 * k * self.h / 1080

    # ---- sources
    def n_in(self, n, inp):
        return self.src[0].copy(), self.src[1].copy()

    def n_media(self, n, inp):
        E, ctx = self.E, self.ctx
        m = ctx.media.get(self.ps(n, "media", ""))
        if not m:
            return None
        kind = "image" if m.get("kind") == "image" else "video"
        if m.get("kind") == "audio":
            return None
        path = m.get("proxy") if ctx.use_proxy and m.get("proxy") else m.get("file")
        src = E.SOURCES.get(path, kind, "%s:%s" % (self.clip.get("id"), n["id"]))
        if src is None:
            return None
        t = max(0.0, self.lt + self.pv(n, "offset", 0))
        dur = E.num(m, "duration", src.duration) or src.duration
        if self.pb(n, "loop") and kind == "video" and dur and dur < 1e8:
            t = t % max(0.04, dur)
        fr = src.frame(t)
        if fr is None:
            return None
        rgb, a = fr
        return self.fit(rgb, a, self.ps(n, "fit", "fill"))

    def fit(self, rgb, a, mode):
        w, h = self.w, self.h
        sh, sw = rgb.shape[:2]
        af = np.ones((sh, sw), np.float32) if a is None else a.astype(np.float32) / 255
        rgbf = rgb.astype(np.float32) / 255
        if mode == "stretch":
            return cv2.resize(rgbf, (w, h), interpolation=cv2.INTER_AREA), cv2.resize(af, (w, h), interpolation=cv2.INTER_AREA)
        s = max(w / sw, h / sh) if mode == "fill" else min(w / sw, h / sh)
        nw, nh = max(1, int(round(sw * s))), max(1, int(round(sh * s)))
        interp = cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR
        r2, a2 = cv2.resize(rgbf, (nw, nh), interpolation=interp), cv2.resize(af, (nw, nh), interpolation=interp)
        out_rgb, out_a = self.empty()
        # centre it (crop what is too big, leave see-through what is too small)
        ox, oy = (w - nw) // 2, (h - nh) // 2
        sx0, sy0 = max(0, -ox), max(0, -oy)
        dx0, dy0 = max(0, ox), max(0, oy)
        cw, ch = min(nw - sx0, w - dx0), min(nh - sy0, h - dy0)
        out_rgb[dy0:dy0 + ch, dx0:dx0 + cw] = r2[sy0:sy0 + ch, sx0:sx0 + cw]
        out_a[dy0:dy0 + ch, dx0:dx0 + cw] = a2[sy0:sy0 + ch, sx0:sx0 + cw]
        return out_rgb, out_a

    def n_solid(self, n, inp):
        c = np.array(self.E.hex_rgb(self.ps(n, "color", "#1e3c72")), np.float32)
        c2 = self.ps(n, "color2", "")
        if c2:
            u = np.linspace(0, 1, self.h, dtype=np.float32)[:, None, None]
            rgb = c * (1 - u) + np.array(self.E.hex_rgb(c2), np.float32) * u
            rgb = np.ascontiguousarray(np.broadcast_to(rgb, (self.h, self.w, 3)))
        else:
            rgb = np.empty((self.h, self.w, 3), np.float32)
            rgb[:] = c
        return rgb, np.full((self.h, self.w), np.clip(self.pv(n, "opacity", 1), 0, 1), np.float32)

    # ---- masks
    def n_mask(self, n, inp):
        w, h = self.w, self.h
        x, y = FX.grid(h, w)
        cx, cy = self.pv(n, "x", 0.5) * w, self.pv(n, "y", 0.5) * h
        ang = math.radians(self.pv(n, "angle", 0))
        ca, sa = math.cos(ang), math.sin(ang)
        dx, dy = x - cx, y - cy
        u, v = dx * ca + dy * sa, -dx * sa + dy * ca
        rx, ry = max(1.0, self.pv(n, "w", 0.5) * w / 2), max(1.0, self.pv(n, "h", 0.5) * h / 2)
        soft = max(1e-3, self.pv(n, "soft", 0.2))
        shape = self.ps(n, "shape", "ellipse")
        if shape == "linear":
            # bright on the left of the line through the centre (turned by the angle), fading over the softness
            m = np.clip(0.5 - u / (soft * max(w, h)), 0, 1)
        else:
            r = np.sqrt((u / rx) ** 2 + (v / ry) ** 2) if shape == "ellipse" else np.maximum(np.abs(u) / rx, np.abs(v) / ry)
            m = np.clip((1 - r) / soft, 0, 1)
            m = m * m * (3 - 2 * m)
        if self.pb(n, "invert"):
            m = 1 - m
        other = self.mask_of(inp("mask"))
        if other is not None:
            mode = self.ps(n, "combine", "multiply")
            m = np.maximum(m, other) if mode == "add" else other * (1 - m) if mode == "subtract" else m * other
        return np.ones((h, w, 3), np.float32), m.astype(np.float32)

    def n_matte(self, n, inp):
        img = inp("img")
        mk = inp("mask")
        if img is None:
            return None
        if mk is None:
            return img
        m = np.clip(mk[1] * (mk[0] @ LUMA) if self.ps(n, "source", "alpha") == "luma" else mk[1], 0, 1).astype(np.float32)
        if self.pb(n, "invert"):
            m = 1 - m
        g = self.pv(n, "grow", 0)
        if abs(g) > 0.005:
            r = max(1, int(abs(g) * 30 * self.h / 1080))
            el = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))
            m = cv2.dilate(m, el) if g > 0 else cv2.erode(m, el)
        s = self.pv(n, "soft", 0)
        if s > 0.005:
            m = cv2.GaussianBlur(m, (0, 0), self.sigma(s * 0.5))
        return img[0], img[1] * m

    def n_key(self, n, inp):
        img = inp("img")
        if img is None:
            return None
        rgb8 = (np.clip(img[0], 0, 1) * 255).astype(np.uint8)
        a8 = (np.clip(img[1], 0, 1) * 255).astype(np.uint8)
        typ = self.ps(n, "type", "chroma")
        key = {"type": typ, "color": self.ps(n, "color", "#00ff00"), "similarity": self.pv(n, "similarity", 0.25),
               "smooth": self.pv(n, "smooth", 0.1), "spill": self.pv(n, "spill", 0.5), "low": self.pv(n, "low", 0.1)}
        a2 = self.E.chroma_key(rgb8, a8, key)          # (also takes the green fringes out of rgb8)
        return rgb8.astype(np.float32) / 255 if typ == "chroma" else img[0], a2.astype(np.float32) / 255

    # ---- combine / shape
    def n_merge(self, n, inp):
        bg, fg = inp("bg"), inp("fg")
        if bg is None and fg is None:
            return None
        if bg is None:
            bg = self.empty()
        if fg is None:
            return bg
        fg = self.warp(fg, self.pv(n, "x", 0.5), self.pv(n, "y", 0.5), self.pv(n, "scale", 1), self.pv(n, "rotation", 0))
        ta = fg[1] * np.clip(self.pv(n, "opacity", 1), 0, 1)
        m = self.mask_of(inp("mask"))
        if m is not None:
            ta = ta * m
        return self.E.composite(bg[0], bg[1], fg[0], ta, self.ps(n, "blend", "normal"))

    def n_transform(self, n, inp):
        img = inp("img")
        if img is None:
            return None
        return self.warp(img, self.pv(n, "x", 0.5), self.pv(n, "y", 0.5), self.pv(n, "scale", 1), self.pv(n, "rotation", 0),
                         self.pb(n, "flipH"))

    def n_crop(self, n, inp):
        img = inp("img")
        if img is None:
            return None
        a = img[1].copy()
        w, h = self.w, self.h
        l, r = int(self.pv(n, "l", 0) * w), int(self.pv(n, "r", 0) * w)
        t, b = int(self.pv(n, "t", 0) * h), int(self.pv(n, "b", 0) * h)
        a[:, :max(0, l)] = 0
        a[:max(0, t), :] = 0
        if r > 0:
            a[:, w - r:] = 0
        if b > 0:
            a[h - b:, :] = 0
        return img[0], a

    # ---- colour / filters (each only where the mask is)
    def n_grade(self, n, inp):
        img = inp("img")
        if img is None:
            return None
        c = {k: self.pv(n, k, 0) for k in ("exposure", "contrast", "saturation", "temperature", "tint", "highlights", "shadows", "hue")}
        if COL.is_identity(c):
            return img
        return self.limit(img, (COL.apply(img[0], c, seed=int(self.lt * 1000)), img[1]), inp("mask"))

    def n_blur(self, n, inp):
        img = inp("img")
        if img is None:
            return None
        k = self.pv(n, "size", 0.3)
        if k <= 0.001:
            return img
        s = self.sigma(k)
        rgb, a = img
        pm = cv2.GaussianBlur(rgb * a[..., None], (0, 0), s)
        ab = cv2.GaussianBlur(a, (0, 0), s)
        out = (np.where(ab[..., None] > 1e-4, pm / np.maximum(ab, 1e-4)[..., None], rgb), ab)
        return self.limit(img, out, inp("mask"))

    def n_glow(self, n, inp):
        img = inp("img")
        if img is None:
            return None
        rgb, a = img
        thr = self.pv(n, "threshold", 0.6)
        l = rgb @ LUMA
        bright = rgb * (np.clip((l - thr) / max(0.02, 1 - thr), 0, 1) * a)[..., None]
        g = cv2.GaussianBlur(bright, (0, 0), self.sigma(self.pv(n, "size", 0.4) * 0.8 + 0.02))
        g = g * np.array(self.E.hex_rgb(self.ps(n, "color", "#ffffff")), np.float32) * self.pv(n, "strength", 0.8)
        out = 1 - (1 - rgb) * (1 - np.clip(g, 0, 1))
        ga = np.clip(g @ LUMA * 1.5, 0, 1)
        return self.limit(img, (out, np.maximum(a, ga)), inp("mask"))

    def n_invert(self, n, inp):
        img = inp("img")
        if img is None:
            return None
        return self.limit(img, (1 - img[0], img[1]), inp("mask"))

    def n_fx(self, n, inp):
        img = inp("img")
        if img is None:
            return None
        name = self.ps(n, "name", "fog")
        if name not in FX.EFFECTS:
            return img
        p = {"intensity": self.pv(n, "intensity", 0.6), "x": self.pv(n, "x", 0.5), "y": self.pv(n, "y", 0.5),
             "size": self.pv(n, "size", 0.4),
             # the same in every export worker (Python's hash() is not)
             "seed": int(hashlib.md5(("%s/%s" % (self.clip.get("id"), n["id"])).encode()).hexdigest()[:6], 16) % 1000}
        col = self.ps(n, "color", "")
        if col:
            p["color"] = col
        out = FX.apply(name, img[0], self.lt, p, {"fps": self.ctx.fps, "dur": self.E.num(self.clip, "dur", 1), "prev": None})
        return self.limit(img, (out, img[1]), inp("mask"))


def run(E, ctx, clip, lt, rgbf, af):
    """the clip's picture through its node graph"""
    return Graph(E, ctx, clip, lt, rgbf, af).result()

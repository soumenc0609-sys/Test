"""📎 The pictures attached to a dialogue line, brought to the screen.

The video shows exactly the user's own files (never redrawn). What moves is the camera and a little air:
  camera "auto"  - angles: the whole picture first, then the camera glides in on the parts of the picture where
                   most is to be seen (found by contrast and colour - plain arithmetic, no AI), cuts to another part
                   on long lines, and comes back to the whole picture at the end
  camera "whole" - the whole picture all the time, growing gently towards the full frame
  camera "in" / "out" / "left" / "right" - one slow move: push in, pull back, travel to the left / right
A few specks of dust (bright pictures) or sparks (dark ones) drift through and the light breathes a little.

Used by render2d.py (the 2D types) and, run by itself, for every other type:
    python linepics.py plan.json      → overwrites the frames of the lines that carry pictures
"""
import json
import math
import os
import sys
import zlib

from PIL import Image, ImageEnhance, ImageFilter, ImageOps, ImageStat


def _ease(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def _h(s):
    return zlib.crc32(str(s).encode("utf-8"))


class Pictures:
    def __init__(self, W, H):
        self.W, self.H = int(W), int(H)
        self.cache = {}
        self.live = {}

    # ------------------------------------------------------------------ loading
    def load(self, path):
        """(the picture, big enough for a close view; its blurred dark copy filling the frame; the two places the
        camera goes to; True when the picture is dark)"""
        if path in self.cache:
            return self.cache[path]
        W, H = self.W, self.H
        src = ImageOps.exif_transpose(Image.open(path))          # a phone photo the way it was taken
        if src.mode in ("RGBA", "LA", "P"):
            rgba = src.convert("RGBA")
            flat = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
            flat.alpha_composite(rgba)
            src = flat.convert("RGB")
        else:
            src = src.convert("RGB")
        # kept at up to twice the size it has when it fills the frame: enough for the close angles
        k = min(W / src.width, H / src.height)
        ks = min(1.0, k * 2.0)
        work = src if ks >= 1.0 else src.resize((max(1, int(src.width * ks)), max(1, int(src.height * ks))), Image.LANCZOS)
        kc = max(W / src.width, H / src.height) * 1.12
        cover = src.resize((max(W, int(src.width * kc)), max(H, int(src.height * kc))), Image.BILINEAR)
        l, tp = (cover.width - W) // 2, (cover.height - H) // 2
        cover = cover.crop((l, tp, l + W, tp + H)).resize((W // 8, H // 8), Image.BILINEAR)
        cover = cover.filter(ImageFilter.GaussianBlur(6)).resize((W, H), Image.BILINEAR)
        cover = ImageEnhance.Brightness(cover).enhance(0.5)
        lum = sum(ImageStat.Stat(src.resize((32, 32))).mean) / 3
        dark = lum < 95
        spots = self.interest(src)
        if len(self.cache) > 6:
            self.cache.clear()
            self.live.clear()
        self.live[path] = self.read_life(src, lum)
        self.cache[path] = (work, cover, spots, dark)
        return self.cache[path]

    # ------------------------------------------------------------------ what in the picture can move
    GW, GH = 96, 54

    def read_life(self, src, lum):
        """Looks at the colours of the picture (plain arithmetic, no AI) for the things that move in real life:
          leaves / grass / fields (green)  → sway in the wind
          water (blue / cyan, smooth)      → ripples
          fire, lamps, glowing things      → flicker (in pictures that are not bright daylight)
          a dark or misty picture          → mist drifts across the ground
        Returns (sway weights, ripple weights, the glow mask, mist strength)."""
        gw, gh = self.GW, self.GH
        small = src.resize((gw, gh), Image.BILINEAR)
        hsv = small.convert("HSV")
        raw = small.tobytes()
        rgb = [(raw[i], raw[i + 1], raw[i + 2]) for i in range(0, len(raw), 3)]
        hs = list(hsv.getchannel("H").tobytes())
        ss = list(hsv.getchannel("S").tobytes())
        vs = list(hsv.getchannel("V").tobytes())
        edge = list(small.convert("L").filter(ImageFilter.FIND_EDGES).tobytes())
        sway, ripple, glow = [0.0] * (gw * gh), [0.0] * (gw * gh), bytearray(gw * gh)
        for i, (r, g, b) in enumerate(rgb):
            h, s, v = hs[i], ss[i], vs[i]
            if 34 <= h <= 110 and s > 55 and v > 40 and g >= b and g >= r * 0.85:
                sway[i] = min(1.0, (s - 55) / 90.0 + 0.35)
            elif lum >= 100 and i // gw > gh * 0.35 and 115 <= h <= 175 and s > 50 and v > 60 and edge[i] < 26:
                ripple[i] = min(1.0, (s - 50) / 110.0 + 0.3)        # (a teal night mist is not water)
            if lum < 135 and v > 175 and s > 110 and (h <= 34 or h >= 244):
                glow[i] = 255
        # in a picture that is not dark only small lights flicker (a sunset sky is not a fire)
        if lum >= 80 and sum(glow) / 255.0 > gw * gh * 0.06:
            glow = bytearray(gw * gh)
        # soft edges, so nothing moves with a hard border
        def soft(vals):
            im = Image.frombytes("L", (gw, gh), bytes(int(max(0.0, min(1.0, x)) * 255) for x in vals)).filter(ImageFilter.GaussianBlur(1.6))
            return [x / 255.0 for x in im.tobytes()]
        glow_im = Image.frombytes("L", (gw, gh), bytes(glow)).filter(ImageFilter.GaussianBlur(2.2))
        if sum(glow) / 255.0 > gw * gh * 0.45:
            glow_im = glow_im.point(lambda x: int(x * 0.45))       # a picture that glows all over: only a gentle pulse
        mist = max(0.0, min(1.0, (100 - lum) / 40.0))
        return soft(sway), soft(ripple), glow_im, mist

    def weight(self, vals, u, v):
        if u < 0 or u > 1 or v < 0 or v > 1:
            return 0.0
        return vals[min(self.GH - 1, int(v * self.GH)) * self.GW + min(self.GW - 1, int(u * self.GW))]

    def alive(self, img, path, t, s, ox, oy, pw, ph):
        """moves what can move: img is the camera's view (frame pixel x shows picture pixel ox + s·x)"""
        sway, ripple, glow, mist = self.live[path]
        W, H = self.W, self.H
        # 1. wind in the leaves, ripples on water: the view is pulled a few pixels this way and that, more where the
        #    picture is green / water - a grid of points, each moved by slow waves
        if max(sway) > 0.15 or max(ripple) > 0.15:
            step = max(40, W // 28)
            nx, ny = W // step + 1, H // step + 1
            amp = W * 0.0042 / max(0.6, s * 1.0) * min(1.0, s + 0.4)
            pts = []
            for j in range(ny + 1):
                row = []
                for i in range(nx + 1):
                    x, y = i * step, j * step
                    u, v = (ox + s * x) / pw, (oy + s * y) / ph
                    ws, wr = self.weight(sway, u, v), self.weight(ripple, u, v)
                    dx = amp * ws * (math.sin(t * 1.25 + u * 11.0 + v * 6.0) + 0.5 * math.sin(t * 2.3 + u * 23.0))
                    dy = amp * 0.35 * ws * math.sin(t * 1.7 + u * 7.0 + v * 13.0)
                    dx += amp * 0.6 * wr * math.sin(t * 1.9 + v * 60.0)
                    dy += amp * 0.5 * wr * math.sin(t * 2.6 + v * 45.0 + u * 9.0)
                    if i == 0 or j == 0 or x >= W or y >= H:
                        dx = dy = 0.0                    # the frame's edges stay where they are
                    row.append((x + dx, y + dy))
                pts.append(row)
            mesh = []
            for j in range(ny):
                for i in range(nx):
                    a, b, c, d = pts[j][i], pts[j + 1][i], pts[j + 1][i + 1], pts[j][i + 1]
                    mesh.append(((i * step, j * step, (i + 1) * step, (j + 1) * step),
                                 (a[0], a[1], b[0], b[1], c[0], c[1], d[0], d[1])))
            img = img.transform((W, H), Image.MESH, mesh, resample=Image.BILINEAR)
        # 2. fire and lamps flicker
        if glow.getbbox():
            k = W / 8.0
            g = glow.transform((W // 8, H // 8), Image.AFFINE,
                               (s * 8 * self.GW / pw, 0, ox * self.GW / pw, 0, s * 8 * self.GH / ph, oy * self.GH / ph),
                               resample=Image.BILINEAR).resize((W, H), Image.BILINEAR)
            f = 0.5 + 0.5 * (0.55 * math.sin(t * 9.1) + 0.3 * math.sin(t * 15.7 + 1.3) + 0.15 * math.sin(t * 23.3 + 0.4))
            bright = ImageEnhance.Brightness(img).enhance(1.10 + 0.32 * f)
            img = Image.composite(bright, img, g)
        # 3. mist drifting low over the ground
        if mist > 0.05:
            fog = self.fog()
            fw = fog.width
            off = int((t * W * 0.03) % fw)
            band = Image.new("L", (W, H))
            band.paste(fog.crop((off, 0, min(fw, off + W), H)), (0, 0))
            if off + W > fw:
                band.paste(fog.crop((0, 0, off + W - fw, H)), (fw - off, 0))
            veil = Image.new("RGB", (W, H), (205, 214, 222))
            img = Image.composite(veil, img, band.point(lambda x: int(x * 0.45 * mist)))
        return img

    def fog(self):
        """a wide soft cloud picture that joins at its ends (made once): thick near the ground, none at the top"""
        f = self.__dict__.get("_fog")
        if f is None:
            import random
            W, H = self.W, self.H
            rnd = random.Random(11)
            sw, sh = 96, 27
            base = Image.new("L", (sw, sh))
            base.putdata([rnd.randint(0, 255) for _ in range(sw * sh)])
            wide = Image.new("L", (sw * 2, sh))
            wide.paste(base, (0, 0))
            wide.paste(base, (sw, 0))
            wide = wide.filter(ImageFilter.GaussianBlur(3.2)).crop((sw // 2, 0, sw // 2 + sw, sh))   # seamless ends
            wide = wide.point(lambda x: max(0, min(255, int((x - 96) * 4.2))))
            f = wide.resize((W * 2, H), Image.BICUBIC)
            ramp = Image.linear_gradient("L").resize((W * 2, H))                  # 0 at the top … 255 at the bottom
            ramp = ramp.point(lambda x: 0 if x < 96 else min(255, int((x - 96) * 1.9)))
            f = Image.composite(f, Image.new("L", f.size, 0), ramp)
            self._fog = f
        return f

    @staticmethod
    def interest(src):
        """the two parts of the picture with most to see, as (x, y) in 0..1: where neighbouring points differ most
        (edges, faces, lights) and the colours are strongest - weighed towards the middle, apart from each other"""
        gw, gh = 48, 27
        small = src.resize((gw * 2, gh * 2), Image.BILINEAR)
        edges = small.convert("L").filter(ImageFilter.FIND_EDGES).resize((gw, gh), Image.BOX)
        sat = small.convert("HSV").getchannel("S").resize((gw, gh), Image.BOX)
        e, s = list(edges.tobytes()), list(sat.tobytes())
        score = []
        for y in range(gh):
            for x in range(gw):
                u, v = (x + 0.5) / gw, (y + 0.5) / gh
                mid = 1.0 - 0.55 * (abs(u - 0.5) * 2) ** 2 - 0.55 * (abs(v - 0.5) * 2) ** 2
                score.append((e[y * gw + x] + 0.35 * s[y * gw + x]) * max(0.1, mid))
        # the sum over a window the size of a close view
        ww, wh = gw // 3, gh // 3
        best = []
        for y in range(0, gh - wh + 1):
            for x in range(0, gw - ww + 1):
                tot = 0.0
                for yy in range(y, y + wh, 2):
                    row = yy * gw
                    tot += sum(score[row + x:row + x + ww:2])
                best.append((tot, (x + ww / 2) / gw, (y + wh / 2) / gh))
        best.sort(reverse=True)
        a = best[0]
        b = next((c for c in best if abs(c[1] - a[1]) > 0.28 or abs(c[2] - a[2]) > 0.28), None)
        if b is None or b[0] < a[0] * 0.45:
            b = (0, 1.0 - a[1], a[2])                    # nothing else stands out: the other side of the picture
        return [(a[1], a[2]), (b[1], b[2])]

    # ------------------------------------------------------------------ the camera
    def views(self, path, idx, dur, camera):
        """key views [(time 0..1, centre x, centre y, zoom, cut?)]: zoom 1 = the whole picture fills the frame as far
        as its shape allows; centre in picture parts 0..1"""
        _, _, spots, _ = self.load(path)
        (ax, ay), (bx, by) = spots
        whole0, whole1 = (0.5, 0.5, 0.95), (0.5, 0.5, 1.0)
        cam = (camera or "auto").lower()
        if cam == "whole":
            a, b = (whole0, whole1) if idx % 2 == 0 else (whole1, whole0)
            return [(0.0,) + a + (False,), (1.0,) + b + (False,)]
        if cam == "in":
            return [(0.0,) + whole1 + (False,), (1.0, ax, ay, 1.7, False)]
        if cam == "out":
            return [(0.0, ax, ay, 1.7, False), (1.0,) + whole1 + (False,)]
        if cam in ("left", "right"):
            x0, x1 = (0.72, 0.28) if cam == "left" else (0.28, 0.72)
            return [(0.0, x0, 0.5, 1.5, False), (1.0, x1, 0.5, 1.5, False)]
        # auto: angles. Short lines: whole → in on the main part. Longer: … → across to the second part →
        # (a cut on long lines) → back to the whole picture
        if dur < 3.2:
            return [(0.0,) + whole1 + (False,), (1.0, ax, ay, 1.35, False)]
        if dur < 6.5:
            return [(0.0,) + whole1 + (False,), (0.22,) + whole1 + (False,), (0.72, ax, ay, 1.6, False), (1.0, ax, ay, 1.72, False)]
        if dur < 11:
            return [(0.0,) + whole1 + (False,), (0.14,) + whole1 + (False,), (0.42, ax, ay, 1.65, False), (0.52, ax, ay, 1.7, False),
                    (0.80, bx, by, 1.65, False), (1.0,) + whole1 + (False,)]
        return [(0.0,) + whole1 + (False,), (0.10,) + whole1 + (False,), (0.30, ax, ay, 1.7, False), (0.42, ax, ay, 1.8, False),
                (0.42, bx, by, 1.9, True), (0.62, bx, by, 1.6, False), (0.80, (ax + bx) / 2, (ay + by) / 2, 1.3, False),
                (1.0,) + whole1 + (False,)]

    @staticmethod
    def view_at(keys, u):
        u = max(0.0, min(1.0, u))
        prev = keys[0]
        for k in keys[1:]:
            if u < k[0] or k is keys[-1]:
                if k[4] and u < k[0]:
                    return prev[1:4]
                span = k[0] - prev[0]
                w = _ease((u - prev[0]) / span) if span > 1e-6 else 1.0
                return tuple(prev[i] + (k[i] - prev[i]) * w for i in (1, 2, 3))
            prev = k
        return keys[-1][1:4]

    def shot(self, path, idx, u, dur, camera, t):
        """one frame of one picture at part u (0..1) of its time"""
        work, cover, _, dark = self.load(path)
        W, H = self.W, self.H
        cx, cy, z = self.view_at(self.views(path, idx, dur, camera), u)
        # picture pixels per frame pixel at this zoom (zoom 1: the whole picture fits the frame)
        fit = min(W / work.width, H / work.height)
        s = 1.0 / (fit * z)
        # keep the view inside the picture when it is closer than the whole picture
        vw, vh = W * s, H * s
        px = cx * work.width
        py = cy * work.height
        if vw <= work.width:
            px = max(vw / 2, min(work.width - vw / 2, px))
        else:
            px = work.width / 2
        if vh <= work.height:
            py = max(vh / 2, min(work.height - vh / 2, py))
        else:
            py = work.height / 2
        out = cover.copy()
        need_back = vw > work.width + 1 or vh > work.height + 1
        moved = work.transform((W, H), Image.AFFINE, (s, 0, px - W * s / 2, 0, s, py - H * s / 2),
                               resample=Image.BICUBIC, fillcolor=None)
        if need_back:
            # where the picture does not reach (its shape is not the frame's): its own soft dark copy shows
            mask = Image.new("L", work.size, 255).transform((W, H), Image.AFFINE, (s, 0, px - W * s / 2, 0, s, py - H * s / 2),
                                                             resample=Image.BILINEAR)
            out.paste(moved, (0, 0), mask)
        else:
            out = moved
        try:
            out = self.alive(out, path, t, s, px - W * s / 2, py - H * s / 2, work.width, work.height)
        except Exception:
            pass                                   # the picture is shown without its moving parts
        return self.air(out, path, t, dark)

    def air(self, img, path, t, dark):
        """a little life: the light breathes, specks of dust / sparks drift through"""
        W, H = self.W, self.H
        img = ImageEnhance.Brightness(img).enhance(1.0 + 0.018 * math.sin(t * 1.3) + 0.008 * math.sin(t * 3.7 + 1.0))
        layer = Image.new("RGBA", (W // 2, H // 2), (0, 0, 0, 0))
        px = layer.load()
        seed = _h(path)
        col = (255, 190, 110) if dark else (255, 250, 235)
        n = 46 if dark else 30
        lw, lh = layer.size
        for i in range(n):
            hh = _h("%d|%d" % (seed, i))
            life = 5.0 + (hh % 500) / 100.0
            ph = ((t + (hh // 7 % 1000) / 100.0) / life) % 1.0
            x = ((hh // 13 % 1000) / 1000.0 + 0.04 * math.sin(t * 0.6 + i) + (0.05 if dark else 0.02) * ph) % 1.0
            y = ((hh // 31 % 1000) / 1000.0 - (0.22 if dark else 0.07) * ph) % 1.0
            a = math.sin(math.pi * ph) * (0.75 if dark else 0.45) * (0.6 + 0.4 * math.sin(t * 4.0 + i * 1.7))
            if a <= 0.03:
                continue
            xi, yi = int(x * (lw - 3)) + 1, int(y * (lh - 3)) + 1
            r = 2 if hh % 5 == 0 else 1
            for dy in range(-r, r + 1):
                for dx in range(-r, r + 1):
                    if 0 <= xi + dx < lw and 0 <= yi + dy < lh:
                        fall = 1.0 - (abs(dx) + abs(dy)) / (2.0 * r + 1)
                        px[xi + dx, yi + dy] = col + (int(255 * a * fall),)
        layer = layer.filter(ImageFilter.GaussianBlur(0.8)).resize((W, H), Image.BILINEAR)
        out = img.convert("RGBA")
        out.alpha_composite(layer)
        return out.convert("RGB")

    # ------------------------------------------------------------------ a line's pictures
    def frame(self, files, s0, s1, t, camera="auto"):
        """the frame at time t of a line that shows `files` from s0 to s1 (seconds)"""
        n = len(files)
        # where each picture begins: equal shares - or, for pictures that belong to spoken words (🌐 reference
        # pictures), the second each word is said (CUTS, filled by spans)
        cuts = CUTS.get((round(s0, 3), tuple(files)))
        if cuts and len(cuts) == n:
            b = [s0] + [min(s1, max(s0, float(c))) for c in cuts[1:]] + [s1]
            for k in range(1, n + 1):
                b[k] = max(b[k], b[k - 1] + 0.05)
        else:
            b = [s0 + k * (s1 - s0) / n for k in range(n + 1)]
        i = 0
        for k in range(n):
            if t >= b[k]:
                i = k
        a, seg = b[i], b[i + 1] - b[i]
        fade = min(0.6, seg * 0.25) if n > 1 else 0.0
        if i + 1 < n:
            fade = min(fade, (b[i + 2] - b[i + 1]) * 0.25)
        lead = min(0.6, seg * 0.25) if i > 0 else 0.0
        tail = fade if i + 1 < n else 0.0
        img = self.shot(files[i], i, (t - a + lead) / (seg + lead + tail), seg + lead + tail, camera, t)
        if i + 1 < n and fade > 0 and t > a + seg - fade:
            nseg = b[i + 2] - b[i + 1]
            nlen = nseg + fade + (min(0.6, nseg * 0.25) if i + 2 < n else 0.0)
            nxt = self.shot(files[i + 1], i + 1, (t - (a + seg - fade)) / nlen, nlen, camera, t)
            img = Image.blend(img, nxt, _ease((t - (a + seg - fade)) / fade))
        return img


_REF = {}


def reference(path):
    """📐 What a reference picture tells about its scene (colour arithmetic, no AI):
    {"time": night / evening / day, "mist": 0..1, "mean": (r, g, b), "std": (r, g, b)} - or None"""
    if path in _REF:
        return _REF[path]
    out = None
    try:
        im = ImageOps.exif_transpose(Image.open(path)).convert("RGB").resize((64, 36), Image.BILINEAR)
        st = ImageStat.Stat(im)
        r, g, b = st.mean
        lum = (r + g + b) / 3
        sat = ImageStat.Stat(im.convert("HSV").getchannel("S")).mean[0]
        # the upper third (the sky, when there is one): warm and not bright = sunrise / sunset
        top = ImageStat.Stat(im.crop((0, 0, 64, 12))).mean
        warm_top = top[0] > top[2] * 1.25 and top[0] > 120
        if lum < 82:
            time = "night"
        elif lum < 150 and (warm_top or (r > b * 1.35 and lum < 125)):
            time = "evening"
        else:
            time = "day"
        mist = max(0.0, min(1.0, (100 - lum) / 40.0)) * (1.0 if sat < 150 else 0.6)
        out = {"time": time, "mist": mist, "mean": tuple(st.mean), "std": tuple(max(8.0, x) for x in st.stddev)}
    except Exception:
        out = None
    _REF[path] = out
    return out


def grade_lut(ref, frame_small, k=0.6):
    """the colour change that brings a drawn frame towards the reference picture's light and colours: for each of
    red / green / blue the frame's average and spread are moved k of the way to the picture's (a table of 3 × 256)"""
    # 🎨 (2026-11-29, the user: "it was reddish, now it is greenish - make the colour real, not reddish, greenish,
    # yellow or any other") Red, green and blue were each moved toward the reference picture's own average: a picture
    # full of trees turned the whole scene green, a sunset or a mud wall turned it red, a lamp-lit room yellow. Only
    # the picture's LIGHT is taken now - how bright it is and how strong its contrast - and the same change is given
    # to all three colours, so every colour of the drawing stays what it was painted as. And less of it (k * 0.6).
    st = ImageStat.Stat(frame_small.convert("RGB"))

    def luma(v):
        return 0.299 * v[0] + 0.587 * v[1] + 0.114 * v[2]
    ms, ss = luma(st.mean), max(8.0, luma(st.stddev))
    rm, rs = luma(ref["mean"]), max(8.0, luma(ref["std"]))
    gain = max(0.8, min(1.3, rs / ss))
    # (never a dark day: a dim photograph must not make a daylight scene murky)
    target = max(ms - 30.0, min(ms + 30.0, rm))
    k = k * 0.6
    one = [int(max(0, min(255, round(x * (1 - k) + ((x - ms) * gain + target) * k)))) for x in range(256)]
    return one + one + one


def spans(scene):
    """[(start, end, files, camera)] of the lines of a plan scene that carry pictures: each for its whole line, up
    to the start of the next line"""
    out = []
    lines = scene.get("lines") or []
    a0, b0 = float(scene["start"]), float(scene["end"])
    for ln in lines:
        ins = ln.get("insert") or {}
        if ins.get("kind") != "image":
            continue
        files = [f for f in (ins.get("files") or []) if f and os.path.isfile(f)]
        if not files:
            continue
        a, b = float(ln["start"]), float(ln["end"])
        later = [float(x["start"]) for x in lines if float(x["start"]) > a + 0.01]
        # (a scene's first line shows its picture from the scene's first frame, its last one to the last frame)
        first = not any(float(x["start"]) < a - 0.01 for x in lines)
        s0 = a0 if first else max(a0, a - 0.2)
        s1 = min(b0, min(later)) if later else b0
        if s1 - s0 > 0.2:
            out.append((s0, s1, files, ins.get("camera") or "auto"))
            cuts = ins.get("cuts")
            if cuts and len(cuts) == len(ins.get("files") or []) == len(files):
                CUTS[(round(s0, 3), tuple(files))] = [float(c) for c in cuts]
    return out


# 🌐 pictures that come in at the second their word is spoken: (start of the line's span, its files) → the second
# each file begins (the first one begins with the span). Filled by spans(), read by Pictures.frame().
CUTS = {}


def toon(src_path, out_path):
    """🎨 Redraws a picture as a cartoon drawing - the whole picture, so nothing in it is lost: every area becomes a
    flat colour (the fine grain of a photo / painting is smoothed away and the colours are brought down to a few
    dozen), and dark ink lines are drawn where one thing ends and the next begins. Plain picture arithmetic (no AI)."""
    src = ImageOps.exif_transpose(Image.open(src_path))
    if src.mode in ("RGBA", "LA", "P"):
        rgba = src.convert("RGBA")
        flat = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        flat.alpha_composite(rgba)
        src = flat
    src = src.convert("RGB")
    # The drawing is made 3840 wide, with hard-edged flat colour areas and thin ink lines - as clear as the characters
    # in front of it. (Before, the colours and lines were worked out on a copy 640 wide and blown up: behind crisp
    # characters the place looked like a smudged page, and a close-up enlarged the smudge four times more.)
    WORK, OUT = 1920.0, 3840
    k = WORK / max(src.size)
    work = src.resize((max(1, int(round(src.width * k))), max(1, int(round(src.height * k)))), Image.LANCZOS)
    # 1. the grain of the photo goes, the shapes stay (a median keeps borders where they are)
    smooth = work.filter(ImageFilter.MedianFilter(7)).filter(ImageFilter.MedianFilter(5))
    smooth = ImageEnhance.Color(smooth).enhance(1.2)
    smooth = ImageEnhance.Contrast(smooth).enhance(1.06)
    scale = OUT / float(max(smooth.size))
    size = (max(1, int(round(smooth.width * scale))), max(1, int(round(smooth.height * scale))))
    big = smooth.resize(size, Image.BICUBIC)
    # 2. flat areas with hard edges: the colours are brought down to a few dozen at the FULL size, so every border
    # between two colours is a clean line of pixels however much the picture was enlarged
    fills = big.quantize(colors=56, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).convert("RGB")
    fills = fills.filter(ImageFilter.MedianFilter(5))                    # single stray pixels go
    # (a little of the smooth picture stays, so a sky keeps its soft change of light instead of bands)
    fills = Image.blend(fills, big, 0.16)
    # 3. no ink lines: the place is a painted backdrop - clean flat colours with hard edges - like the painted sets of
    # the story cartoons, and the people in front of it carry the lines. (Lines found in a photo outlined every gap
    # between the leaves of a tree: black and grey spots all over it, the "smudged page" look.)
    out = fills.filter(ImageFilter.UnsharpMask(radius=2, percent=60, threshold=2))
    out.save(out_path, compress_level=4)
    return out


def main(plan_path):
    with open(plan_path, encoding="utf-8-sig") as fh:
        P = json.load(fh)
    fps, total = int(P["fps"]), int(P["totalFrames"])
    pics = Pictures(int(P["width"]), int(P["height"]))
    frames_dir = P["framesDir"]
    done = 0
    for sc in P.get("scenes", []):
        for s0, s1, files, camera in spans(sc):
            f0, f1 = max(1, int(math.ceil(s0 * fps - 1e-6)) + 1), min(total, int(math.ceil(s1 * fps - 1e-6)))
            for f in range(f0, f1 + 1):
                t = (f - 1) / fps
                if not (s0 <= t < s1):
                    continue
                pics.frame(files, s0, s1, t, camera).save(os.path.join(frames_dir, "frame_%05d.png" % f), compress_level=3)
                done += 1
                if done % 24 == 0:
                    print("Pictures: %d" % done, flush=True)
    print("PICTURES: %d frame(s) show the attached pictures" % done, flush=True)


if __name__ == "__main__":
    if len(sys.argv) >= 4 and sys.argv[1] == "toon":
        toon(sys.argv[2], sys.argv[3])
        print("TOON: ok", flush=True)
    else:
        main(sys.argv[1])

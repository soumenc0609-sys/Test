"""
🎁 Clips made by the studio's own code (no stock files, no logos of other companies):

    python clips.py subscribe job.json      a "Subscribe · Like · Share" animation to put on your videos
    python clips.py text job.json           a video of your text (title + sentences, timed to a voice-over)

Every picture is drawn here (shapes, icons, sparkles) and every sound is synthesised here (pops, clicks, a sweet
chime, a bell) - nothing is copied from anywhere, so the clips are the studio's own work. The YouTube logo is not
used (it is a trademark); the button and icons are generic.

job.json (subscribe): {"out": dir, "ffmpeg": exe, "fps": 30, "width": 1920, "height": 1080, "seconds": 6,
  "channel": "...", "tagline": "...", "logo": png|null, "accent": "#e53935", "labels": {...}, "position": "bottom-left",
  "parts": {"bell": true, "like": true, "share": true}, "sound": "sweet|soft|fun|none", "volume": 100,
  "extraSounds": [{"file": ..., "start": 1.5, "volume": 100}], "font": ttf}
job.json (text): {"out": dir, "ffmpeg": exe, "fps": 30, "width": 1920, "height": 1080, "title": "...",
  "sentences": [{"text": ..., "seconds": 2.4}], "theme": "tutorial|notice|warm|night", "font": ttf, "audio": wav|null}
Prints "CLIP <percent>" while working and "CLIP-DONE {json}" at the end.
"""
import hashlib
import json
import math
import os
import subprocess
import sys
import wave

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

SR = 44100


def log(*a):
    print(*a, flush=True)


def ease_out_back(t, k=1.70158):
    t = max(0.0, min(1.0, t)) - 1
    return t * t * ((k + 1) * t + k) + 1


def ease(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def hex_rgb(h, fb=(229, 57, 53)):
    try:
        h = (h or "").lstrip("#")
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    except Exception:
        return fb


def shade(c, k):
    return tuple(max(0, min(255, int(v * k))) for v in c[:3])


# ----------------------------------------------------------------------------- text (ffmpeg drawtext: joins Bengali / Hindi letters)
def text_png(job, text, size, color="#ffffff", bold=False, cache=None):
    """the text as a see-through RGBA picture, cropped tight"""
    cache = cache or os.path.join(job["out"], "_text")
    os.makedirs(cache, exist_ok=True)
    font = job.get("fontBold") if bold and job.get("fontBold") else job.get("font")
    key = hashlib.sha1(json.dumps([text, size, color, font]).encode("utf-8")).hexdigest()[:16]
    png = os.path.join(cache, key + ".png")
    if not os.path.exists(png):
        tf = os.path.join(cache, key + ".txt")
        with open(tf, "w", encoding="utf-8") as fh:
            fh.write(text)
        lines = text.count("\n") + 1
        w = int(min(7000, max(64, max(len(l) for l in text.split("\n")) * size * 1.1 + size * 2)))
        h = int(min(3000, lines * size * 1.7 + size * 2))

        def esc(p):
            return p.replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
        vf = ":".join(["drawtext=fontfile='%s'" % esc(font), "textfile='%s'" % esc(tf), "fontsize=%d" % size,
                       "fontcolor=0x%s" % color.lstrip("#"), "x=(w-text_w)/2", "y=(h-text_h)/2", "text_align=C",
                       # (Nirmala UI's own line height is tall: pull the lines together)
                       "line_spacing=%d" % -int(size * 0.55)])
        r = subprocess.run([job["ffmpeg"], "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                            "color=c=black@0.0:s=%dx%d,format=rgba" % (w, h), "-frames:v", "1", "-vf", vf, png],
                           capture_output=True, text=True)
        if r.returncode != 0:
            raise SystemExit("CLIP-ERROR text could not be drawn: " + r.stderr[-300:])
    im = Image.open(png).convert("RGBA")
    bb = im.getchannel("A").getbbox()
    return im.crop(bb) if bb else im


# ----------------------------------------------------------------------------- sound (synthesised here)
def tone(freq, dur, decay, amp=0.3, partials=((1, 1.0),), attack=0.004, sweep=None):
    n = int(dur * SR)
    t = np.arange(n) / SR
    out = np.zeros(n)
    for mult, a in partials:
        f = freq * mult if sweep is None else (freq + (sweep - freq) * np.minimum(1, t / dur)) * mult
        ph = 2 * np.pi * np.cumsum(f) / SR if sweep is not None else 2 * np.pi * freq * mult * t
        out += a * np.sin(ph)
    env = np.minimum(1, t / attack) * np.exp(-t / decay)
    return amp * out * env


def seq(notes, length):
    """notes [(start seconds, samples)] laid into one buffer of `length` seconds"""
    out = np.zeros(int(length * SR))
    for t0, x in notes:
        a = int(t0 * SR)
        b = min(len(out), a + len(x))
        if a < len(out):
            out[a:b] += x[:b - a]
    return out


def noise_burst(dur, amp=0.25, decay=0.004, hp=True, seed=1):
    n = int(dur * SR)
    x = np.random.default_rng(seed).uniform(-1, 1, n)
    if hp:
        x = np.diff(np.concatenate([[0], x]))
    t = np.arange(n) / SR
    return amp * x * np.exp(-t / decay)


SOUNDS = {
    # a soft bubble pop (a quick rising sine)
    "pop": lambda: tone(380, 0.12, 0.035, 0.32, sweep=980),
    "click": lambda: noise_burst(0.03, 0.28, 0.003) + tone(2400, 0.03, 0.006, 0.12),
    # a sweet three-note chime (C6 E6 G6 with bell-like overtones)
    "chime": lambda: seq([(i * 0.075, tone(f, 0.9, 0.32, 0.16, ((1, 1.0), (2.0, 0.25), (3.01, 0.08))))
                          for i, f in enumerate((1046.5, 1318.5, 1568.0))], 1.1),
    # a small bell (inharmonic partials, long ring)
    "bell": lambda: tone(1318.5, 1.3, 0.45, 0.2, ((1, 1.0), (2.76, 0.35), (5.4, 0.12), (8.93, 0.05))),
    # sparkle: tiny high glints
    "sparkle": lambda: seq([(i * 0.045, tone(f, 0.25, 0.05, 0.07)) for i, f in enumerate((2637, 3136, 3520, 4186))], 0.5),
    "whoosh": lambda: _whoosh(),
}


def _whoosh():
    n = int(0.35 * SR)
    x = np.random.default_rng(7).uniform(-1, 1, n)
    out, lp = np.zeros(n), 0.0
    for i in range(n):
        k = 0.02 + 0.25 * math.sin(math.pi * i / n)
        lp += k * (x[i] - lp)
        out[i] = lp
    return 0.5 * out * np.sin(np.pi * np.arange(n) / n)


def write_wav(path, x):
    x = np.clip(x, -1, 1)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((x * 32767).astype(np.int16).tobytes())


def mix_events(events, seconds, volume=1.0):
    out = np.zeros(int((seconds + 0.5) * SR))
    for t0, name, amp in events:
        s = SOUNDS[name]() * amp
        a = int(t0 * SR)
        b = min(len(out), a + len(s))
        if a < len(out):
            out[a:b] += s[:b - a]
    peak = np.abs(out).max()
    if peak > 0.9:
        out *= 0.9 / peak
    return out[:int(seconds * SR)] * volume


# ----------------------------------------------------------------------------- drawing helpers (supersampled)
class Layer:
    def __init__(self, w, h, ss=2):
        self.ss = ss
        self.img = Image.new("RGBA", (int(w * ss), int(h * ss)), (0, 0, 0, 0))
        self.d = ImageDraw.Draw(self.img)

    def S(self, v):
        return v * self.ss

    def rrect(self, x0, y0, x1, y1, r, fill, outline=None, width=0):
        s = self.ss
        self.d.rounded_rectangle((x0 * s, y0 * s, x1 * s, y1 * s), radius=r * s, fill=fill, outline=outline, width=int(width * s))

    def circle(self, cx, cy, r, fill, outline=None, width=0):
        s = self.ss
        self.d.ellipse(((cx - r) * s, (cy - r) * s, (cx + r) * s, (cy + r) * s), fill=fill, outline=outline, width=int(width * s))

    def poly(self, pts, fill, outline=None, width=0):
        s = self.ss
        self.d.polygon([(x * s, y * s) for x, y in pts], fill=fill, outline=outline, width=int(width * s))

    def line(self, pts, fill, width):
        s = self.ss
        self.d.line([(x * s, y * s) for x, y in pts], fill=fill, width=max(1, int(width * s)), joint="curve")

    def paste(self, im, x, y):
        s = self.ss
        im2 = im.resize((max(1, int(im.width * s)), max(1, int(im.height * s))), Image.LANCZOS)
        self.img.alpha_composite(im2, (int(x * s), int(y * s)))

    def result(self):
        return self.img.resize((self.img.width // self.ss, self.img.height // self.ss), Image.LANCZOS)


def bell_icon(L, cx, cy, r, col, ring=0.0):
    """a bell drawn with shapes, rocking by `ring` radians"""
    pts = []
    body = [(-0.55, 0.35), (-0.5, -0.05), (-0.42, -0.4), (-0.2, -0.62), (0, -0.66), (0.2, -0.62), (0.42, -0.4), (0.5, -0.05),
            (0.55, 0.35), (0.7, 0.48), (-0.7, 0.48)]
    ca, sa = math.cos(ring), math.sin(ring)
    for x, y in body:
        y += 0.66
        x, y = x * ca - y * sa, x * sa + y * ca
        pts.append((cx + x * r, cy + (y - 0.66) * r))
    L.poly(pts, col)
    kx, ky = -0.2 * sa + 0.0, 0.62 * ca
    L.circle(cx + (math.sin(ring) * 0.62 * -1 + 0) * r, cy + (0.62 * ca - 0.0) * r, 0.14 * r, col)
    L.circle(cx, cy - 0.74 * r, 0.1 * r, col)


def thumb_icon(L, cx, cy, r, col):
    """a thumbs-up: a rounded fist with the thumb up and a cuff"""
    L.rrect(cx - 0.75 * r, cy - 0.12 * r, cx - 0.42 * r, cy + 0.7 * r, 0.08 * r, col)
    L.poly([(cx - 0.32 * r, cy - 0.1 * r), (cx - 0.05 * r, cy - 0.45 * r), (cx + 0.02 * r, cy - 0.85 * r), (cx + 0.2 * r, cy - 0.82 * r),
            (cx + 0.22 * r, cy - 0.35 * r), (cx + 0.7 * r, cy - 0.3 * r), (cx + 0.78 * r, cy - 0.1 * r), (cx + 0.6 * r, cy + 0.65 * r),
            (cx - 0.32 * r, cy + 0.7 * r)], col)


def share_icon(L, cx, cy, r, col):
    """a curved arrow going out to the right"""
    L.poly([(cx + 0.15 * r, cy - 0.75 * r), (cx + 0.8 * r, cy - 0.15 * r), (cx + 0.15 * r, cy + 0.45 * r), (cx + 0.15 * r, cy + 0.12 * r),
            (cx - 0.25 * r, cy + 0.15 * r), (cx - 0.62 * r, cy + 0.5 * r), (cx - 0.7 * r, cy + 0.12 * r), (cx - 0.4 * r, cy - 0.3 * r),
            (cx + 0.15 * r, cy - 0.42 * r)], col)


def pointer(L, x, y, s, press=0.0):
    """a hand-style arrow cursor with a white edge"""
    k = s * (1 - 0.12 * press)
    arrow = [(0, 0), (0, 1.0), (0.26, 0.76), (0.44, 1.12), (0.6, 1.04), (0.42, 0.68), (0.76, 0.66)]
    pts = [(x + px * k, y + py * k) for px, py in arrow]
    L.poly(pts, (255, 255, 255, 255))
    inner = [(x + (px * 0.86 + 0.05) * k, y + (py * 0.86 + 0.08) * k) for px, py in arrow]
    L.poly(inner, (30, 30, 34, 255))


# ----------------------------------------------------------------------------- 🔔 subscribe
def subscribe(job):
    W, H, fps = int(job.get("width", 1920)), int(job.get("height", 1080)), int(job.get("fps", 30))
    T = max(4.0, min(12.0, float(job.get("seconds", 6))))
    acc = hex_rgb(job.get("accent"), (229, 57, 53))
    parts = job.get("parts") or {}
    lab = {"subscribe": "SUBSCRIBE", "subscribed": "SUBSCRIBED", **(job.get("labels") or {})}
    k = min(W, H) / 1080.0
    ph = 150 * k                         # card height
    # pieces of text
    name_im = text_png(job, job.get("channel") or "My Channel", int(46 * k), "#1d1d22", bold=True)
    tag_im = text_png(job, job["tagline"], int(26 * k), "#5a5a66") if job.get("tagline") else None
    sub_im = text_png(job, lab["subscribe"], int(34 * k), "#ffffff", bold=True)
    subd_im = text_png(job, lab["subscribed"], int(30 * k), "#ffffff", bold=True)
    # logo: your picture in a circle, or initials on the accent colour
    logo_r = 56 * k
    logo = None
    if job.get("logo") and os.path.exists(job["logo"]):
        src = Image.open(job["logo"]).convert("RGBA")
        side = min(src.size)
        src = src.crop(((src.width - side) // 2, (src.height - side) // 2, (src.width + side) // 2, (src.height + side) // 2))
        d = int(logo_r * 2 * 2)
        src = src.resize((d, d), Image.LANCZOS)
        m = Image.new("L", (d, d), 0)
        ImageDraw.Draw(m).ellipse((0, 0, d - 1, d - 1), fill=255)
        src.putalpha(Image.fromarray(np.minimum(np.asarray(src.getchannel("A")), np.asarray(m))))
        logo = src.resize((int(logo_r * 2), int(logo_r * 2)), Image.LANCZOS)
    initials = "".join(w[0] for w in (job.get("channel") or "My Channel").split()[:2]).upper() or "★"
    ini_im = text_png(job, initials, int(48 * k), "#ffffff", bold=True)
    # layout of the card (left to right)
    pad = 18 * k
    tx = pad + logo_r * 2 + 20 * k
    text_w = max(name_im.width, tag_im.width if tag_im else 0)
    btn_w = max(sub_im.width, subd_im.width) + 60 * k
    btn_h = 74 * k
    icons = [n for n in ("bell", "like", "share") if parts.get(n, True)]
    icon_r = 37 * k
    card_w = tx + text_w + 26 * k + btn_w + len(icons) * (icon_r * 2 + 14 * k) + pad + 6 * k
    # where on the screen
    pos = job.get("position") or "bottom-left"
    margin = 60 * k
    cx0 = {"bottom-left": margin, "bottom-right": W - margin - card_w, "top-left": margin, "top-right": W - margin - card_w}.get(pos, (W - card_w) / 2)
    cy0 = {"top-left": margin, "top-right": margin, "center": (H - ph) / 2}.get(pos, H - margin - ph - 40 * k)
    # 📐 "fit": the clip is only as big as the animation itself - the card with its pointer and sparkles and nothing
    # round it - so it can be laid on any video, of any shape, wherever it is wanted. (The whole 16:9 frame with the
    # card in one corner stays as the other choice.) The card is drawn as large as in a Full-HD frame.
    fit = (job.get("frame") or "fit") == "fit"
    if fit:
        W, H = int(card_w + 260 * k) // 2 * 2, int(ph + 260 * k) // 2 * 2
        cx0, cy0 = 130 * k, 130 * k
    seen = None             # the part of the picture anything is ever drawn in (for "fit": the clip is cut to it)
    # the moments (scaled to the length)
    s = T / 6.0
    t_sub = 1.55 * s
    t_bell = 2.35 * s
    t_like = 3.05 * s
    t_share = 3.55 * s
    t_out = T - 0.55
    btn_x = tx + text_w + 26 * k
    icon_x = [btn_x + btn_w + 14 * k + i * (icon_r * 2 + 14 * k) + icon_r for i in range(len(icons))]
    targets = [(t_sub, btn_x + btn_w * 0.62, ph / 2)]
    for n, x in zip(icons, icon_x):
        targets.append(({"bell": t_bell, "like": t_like, "share": t_share}[n], x + icon_r * 0.15, ph / 2 + icon_r * 0.2))
    # sound
    vol = max(0, min(200, int(job.get("volume", 100)))) / 100.0
    mode = job.get("sound") or "sweet"
    ev = []
    if mode != "none":
        soft = 0.6 if mode == "soft" else 1.0
        ev.append((0.05, "pop", 0.9 * soft))
        ev.append((0.5 * s, "whoosh", 0.5 * soft))
        ev.append((t_sub, "click", 1.0 * soft))
        ev.append((t_sub + 0.04, "chime" if mode != "fun" else "pop", 0.9 * soft))
        ev.append((t_sub + 0.1, "sparkle", 0.8 * soft))
        for n in icons:
            tt = {"bell": t_bell, "like": t_like, "share": t_share}[n]
            ev.append((tt, "click", 0.8 * soft))
            ev.append((tt + 0.03, {"bell": "bell", "like": "pop", "share": "whoosh"}[n], 0.8 * soft))
        ev.append((t_out, "whoosh", 0.4 * soft))
    audio = mix_events(ev, T, vol) if ev else np.zeros(int(T * SR))
    wav = os.path.join(job["out"], "sound.wav")
    write_wav(wav, audio)

    # frames
    n = int(round(T * fps))
    rng = np.random.default_rng(3)
    sparks = [(rng.uniform(0, 2 * math.pi), rng.uniform(70, 150) * k, rng.uniform(5, 11) * k) for _ in range(14)]
    master = os.path.join(job["out"], "master.mov")
    ff = subprocess.Popen([job["ffmpeg"], "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgba",
                           "-s", "%dx%d" % (W, H), "-r", str(fps), "-i", "-", "-c:v", "png", master], stdin=subprocess.PIPE)
    blank = np.zeros((H, W, 4), np.uint8)
    for f in range(n):
        t = f / fps
        appear = ease_out_back(t / 0.45)
        leave = ease(min(1.0, max(0.0, (t - t_out) / 0.45)))
        scale = max(0.001, appear * (1 - 0.15 * leave))
        alpha = min(1.0, t / 0.15) * (1 - leave)
        cw, chh = int(card_w + 260 * k), int(ph + 260 * k)
        L = Layer(cw, chh, 2)
        ox, oy = 130 * k, 130 * k                          # the card inside the layer (room for the pointer, sparkles)
        # shadow + white card
        L.rrect(ox + 4 * k, oy + 8 * k, ox + card_w + 4 * k, oy + ph + 8 * k, ph / 2, (0, 0, 0, 70))
        L.rrect(ox, oy, ox + card_w, oy + ph, ph / 2, (255, 255, 255, 250))
        # logo
        lx, ly = ox + pad + logo_r, oy + ph / 2
        L.circle(lx, ly, logo_r + 4 * k, acc + (255,))
        if logo is not None:
            L.paste(logo, lx - logo_r, ly - logo_r)
        else:
            L.circle(lx, ly, logo_r, shade(acc, 0.82) + (255,))
            L.paste(ini_im, lx - ini_im.width / 2, ly - ini_im.height / 2)
        # name + tagline
        if tag_im:
            L.paste(name_im, ox + tx, oy + ph / 2 - name_im.height - 2 * k)
            L.paste(tag_im, ox + tx, oy + ph / 2 + 6 * k)
        else:
            L.paste(name_im, ox + tx, oy + ph / 2 - name_im.height / 2)
        # subscribe button: grows in, pressed, turns grey "subscribed"
        grow = ease_out_back((t - 0.45 * s) / 0.35)
        if grow > 0.01:
            pressed = 1 - min(1.0, abs(t - t_sub) / 0.08) if abs(t - t_sub) < 0.08 else 0.0
            done = t >= t_sub
            bw, bh = btn_w * min(1.0, grow) * (1 - 0.06 * pressed), btn_h * (1 - 0.06 * pressed)
            bx, by = ox + btn_x + (btn_w - bw) / 2, oy + (ph - bh) / 2
            col = (96, 96, 104) if done else acc
            L.rrect(bx, by + 4 * k, bx + bw, by + bh + 4 * k, bh / 2, shade(col, 0.7) + (255,))
            L.rrect(bx, by, bx + bw, by + bh, bh / 2, col + (255,))
            label = subd_im if done else sub_im
            if grow > 0.7:
                tick = 34 * k if done else 0
                lx0 = bx + (bw - label.width - tick) / 2
                L.paste(label, lx0, by + (bh - label.height) / 2)
                if done:   # a drawn tick after "subscribed"
                    tx0, ty0 = lx0 + label.width + 10 * k, by + bh / 2
                    L.line([(tx0, ty0), (tx0 + 8 * k, ty0 + 9 * k), (tx0 + 22 * k, ty0 - 10 * k)], (255, 255, 255, 255), 5 * k)
            if done and t - t_sub < 0.7:            # sparkles burst out of the button
                q = (t - t_sub) / 0.7
                for a, dist, rr in sparks:
                    # (📐 "fit": the sparkles stay on the card - nothing is drawn out into empty space round it)
                    reach = min(dist, (ph - bh) / 2 + 6 * k) if fit else dist
                    px = bx + bw / 2 + math.cos(a) * reach * ease(q) * (2.2 if fit else 1.4)
                    py = by + bh / 2 + math.sin(a) * reach * ease(q)
                    star = [(px + math.cos(a2) * rr * (1 if j % 2 == 0 else 0.4) * (1 - q), py + math.sin(a2) * rr * (1 if j % 2 == 0 else 0.4) * (1 - q))
                            for j, a2 in enumerate([i * math.pi / 4 for i in range(8)])]
                    L.poly(star, (255, 214, 64, int(255 * (1 - q))))
        # icon buttons
        for i, (nme, x) in enumerate(zip(icons, icon_x)):
            tt = {"bell": t_bell, "like": t_like, "share": t_share}[nme]
            g = ease_out_back((t - (0.6 + 0.12 * i) * s) / 0.3)
            if g <= 0.01:
                continue
            on = t >= tt
            pop = 1 + 0.25 * math.sin(math.pi * min(1.0, (t - tt) / 0.25)) if on and t - tt < 0.25 else 1.0
            r = icon_r * min(1.2, g) * pop
            icx, icy = ox + x, oy + ph / 2
            bg = {"bell": (255, 196, 40), "like": (30, 136, 229), "share": (67, 160, 71)}[nme] if on else (236, 236, 242)
            L.circle(icx, icy + 3 * k, r, shade(bg, 0.75) + (255,))
            L.circle(icx, icy, r, bg + (255,))
            ic = (255, 255, 255, 255) if on else (70, 70, 80, 255)
            if nme == "bell":
                ring = 0.45 * math.sin((t - tt) * 22) * math.exp(-(t - tt) * 3.2) if on else 0.0
                bell_icon(L, icx, icy - r * 0.05, r * 0.6, ic, ring)
                if on:
                    L.circle(icx + r * 0.55, icy - r * 0.55, r * 0.2, (229, 57, 53, 255))
            elif nme == "like":
                thumb_icon(L, icx, icy + r * 0.05, r * 0.55, ic)
            else:
                share_icon(L, icx, icy, r * 0.6, ic)
        # the pointer travels from one button to the next and clicks
        if 0.85 * s < t < t_out:
            # (it comes in from outside the card, below on the right - in "fit" from the card's own right end, so the
            # clip needs no empty room for its way in)
            pts = [(0.85 * s, card_w - 30 * k, ph * 0.5) if fit else (0.85 * s, card_w + 90 * k, ph + 90 * k)] + targets
            for (ta, xa, ya), (tb, xb, yb) in zip(pts, pts[1:]):
                if ta <= t <= tb or (tb == pts[-1][0] and t > tb):
                    q = ease((t - ta) / max(0.01, (tb - ta) - 0.12)) if t <= tb else 1.0
                    px, py = xa + (xb - xa) * q, ya + (yb - ya) * q
                    press = max(0.0, 1 - abs(t - tb) / 0.09) if t <= tb + 0.09 else 0.0
                    if t >= tb - 0.02 and t - tb < 0.3:         # a ring where it clicks
                        rr = 10 * k + 70 * k * (t - tb + 0.02)
                        L.circle(ox + xb, oy + yb, rr, None, (255, 255, 255, int(200 * max(0, 1 - (t - tb) / 0.3))), 3 * k)
                    pointer(L, ox + px, oy + py, 44 * k, press)
                    break
        layer = L.result()
        if scale < 0.999:
            layer = layer.resize((max(1, int(layer.width * scale)), max(1, int(layer.height * scale))), Image.LANCZOS)
        if alpha < 0.999:
            layer.putalpha(layer.getchannel("A").point(lambda v: int(v * alpha)))
        frame = Image.fromarray(blank.copy())
        # (the card grows / shrinks around its own centre)
        fx = int(cx0 - ox + (cw - layer.width) / 2)
        fy = int(cy0 - oy + (chh - layer.height) / 2)
        frame.alpha_composite(layer, (max(-layer.width, min(W, fx)), max(-layer.height, min(H, fy))))
        if fit:
            bb = frame.getchannel("A").point(lambda v: 255 if v > 6 else 0).getbbox()
            if bb:
                seen = bb if seen is None else (min(seen[0], bb[0]), min(seen[1], bb[1]), max(seen[2], bb[2]), max(seen[3], bb[3]))
        ff.stdin.write(frame.tobytes())
        if f % 15 == 0:
            log("CLIP %d" % (5 + 80 * f // n))
    ff.stdin.close()
    if ff.wait() != 0:
        raise SystemExit("CLIP-ERROR the frames could not be saved")
    if fit and seen:
        # cut to what was drawn, with a small rim (even numbers: video sizes must be even)
        rim = int(3 * k)
        x0, y0 = max(0, seen[0] - rim) // 2 * 2, max(0, seen[1] - rim) // 2 * 2
        x1, y1 = min(W, seen[2] + rim), min(H, seen[3] + rim)
        job["crop"] = [(x1 - x0) // 2 * 2, (y1 - y0) // 2 * 2, x0, y0]
        job["width"], job["height"] = job["crop"][0], job["crop"][1]
    else:
        job["width"], job["height"] = W, H
    finish(job, master, wav, T, transparent=True)


# ----------------------------------------------------------------------------- 📝 text video
THEMES = {
    "tutorial": ((22, 60, 110), (40, 120, 170), (255, 210, 90)),
    "notice": ((40, 34, 52), (78, 60, 96), (255, 196, 64)),
    "warm": ((120, 52, 40), (196, 110, 60), (255, 236, 180)),
    "night": ((12, 18, 36), (36, 52, 88), (140, 220, 255)),
}


def textvideo(job):
    W, H, fps = int(job.get("width", 1920)), int(job.get("height", 1080)), int(job.get("fps", 30))
    k = min(W, H) / 1080.0          # (portrait Shorts and square videos too)
    c0, c1, accent = THEMES.get(job.get("theme") or "tutorial", THEMES["tutorial"])
    title = (job.get("title") or "").strip()
    sents = [s for s in (job.get("sentences") or []) if (s.get("text") or "").strip()]
    if not sents and not title:
        raise SystemExit("CLIP-ERROR write some text first")
    t_title = 2.4 if title else 0.0
    # each sentence on screen for its spoken length (or a reading time) + a short pause
    plan, t = [], t_title
    for s_ in sents:
        d = float(s_.get("seconds") or 0) or (1.4 + 0.06 * len(s_["text"]))
        plan.append((t, t + d + 0.35, s_["text"]))
        t += d + 0.35
    T = max(3.0, t + 0.8)
    if job.get("audioSeconds"):
        T = max(T, float(job["audioSeconds"]) + 0.6)
    title_im = text_png(job, title, int(78 * k), "#ffffff", bold=True) if title else None
    # wrap a sentence into lines of about 34 letters (drawtext does the joining of the letters)
    def wrap(txt, n=max(14, int(34 * (W / 1920.0) / k))):
        words, lines, cur = txt.split(), [], ""
        for w_ in words:
            if len(cur) + len(w_) + 1 > n and cur:
                lines.append(cur)
                cur = w_
            else:
                cur = (cur + " " + w_).strip()
        if cur:
            lines.append(cur)
        return "\n".join(lines)
    sent_ims = [text_png(job, wrap(txt), int(56 * k), "#ffffff") for _, _, txt in plan]
    # background: a slow diagonal gradient with soft drifting circles (drawn here) - painted at a quarter of the size
    # and scaled up (it is all soft, so nothing is lost; full size took ~0.2 s a frame)
    q4 = 4
    BW, BH = W // q4, H // q4
    gy = np.linspace(0, 1, BH)[:, None]
    gx = np.linspace(0, 1, BW)[None, :]
    rng = np.random.default_rng(11)
    blobs = [(rng.uniform(0, W), rng.uniform(0, H), rng.uniform(80, 260) * k, rng.uniform(-30, 30) * k, rng.uniform(-20, 20) * k)
             for _ in range(14)]
    master = os.path.join(job["out"], "master.mov")
    ff = subprocess.Popen([job["ffmpeg"], "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
                           "-s", "%dx%d" % (W, H), "-r", str(fps), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
                           "-pix_fmt", "yuv420p", master], stdin=subprocess.PIPE)
    n = int(round(T * fps))
    base0 = np.array(c0, np.float32)
    base1 = np.array(c1, np.float32)
    for f in range(n):
        t = f / fps
        mixk = (gx * 0.6 + gy * 0.4 + 0.15 * math.sin(t * 0.35)).clip(0, 1)[..., None]
        bg = base0 * (1 - mixk) + base1 * mixk
        small = Image.fromarray(bg.astype(np.uint8), "RGB").convert("RGBA")
        ov = Image.new("RGBA", (BW, BH), (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        for x, y, r, vx, vy in blobs:
            px, py = ((x + vx * t) % (W + 2 * r) - r) / q4, ((y + vy * t) % (H + 2 * r) - r) / q4
            d.ellipse((px - r / q4, py - r / q4, px + r / q4, py + r / q4), fill=(255, 255, 255, 16))
        small.alpha_composite(ov.filter(ImageFilter.GaussianBlur(18 * k / q4)))
        img = small.resize((W, H), Image.BILINEAR)
        # a thin accent line + the title (big, then small at the top while the sentences play)
        if title_im is not None:
            if t < t_title:
                q = ease(t / 0.6) * (1 - ease((t - (t_title - 0.4)) / 0.4))
                im = title_im
                x, y = (W - im.width) // 2, int(H / 2 - im.height / 2 - 20 * k + (1 - ease(t / 0.6)) * 40 * k)
            else:
                q = ease((t - t_title) / 0.5)
                sc = 0.55
                im = title_im.resize((max(1, int(title_im.width * sc)), max(1, int(title_im.height * sc))), Image.LANCZOS)
                x, y = (W - im.width) // 2, int(70 * k)
            if q > 0:
                im2 = im.copy()
                im2.putalpha(im2.getchannel("A").point(lambda v, q=q: int(v * q)))
                img.alpha_composite(im2, (x, y))
                bar_w = int(min(W * 0.5, im.width) * q)
                ImageDraw.Draw(img).rounded_rectangle(((W - bar_w) // 2, y + im.height + int(18 * k), (W + bar_w) // 2,
                                                       y + im.height + int(26 * k)), radius=int(4 * k), fill=accent + (255,))
        for (a, b, _), im in zip(plan, sent_ims):
            if a - 0.05 <= t <= b + 0.3:
                q = ease((t - a) / 0.35) * (1 - ease((t - b) / 0.3))
                if q <= 0:
                    continue
                # a soft dark panel behind the sentence
                pw, ph = im.width + int(90 * k), im.height + int(70 * k)
                panel = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
                ImageDraw.Draw(panel).rounded_rectangle((0, 0, pw - 1, ph - 1), radius=int(28 * k), fill=(0, 0, 0, int(110 * q)))
                x, y = (W - pw) // 2, int(H * 0.55 - ph / 2 + (1 - q) * 30 * k)
                img.alpha_composite(panel, (x, y))
                im2 = im.copy()
                im2.putalpha(im2.getchannel("A").point(lambda v, q=q: int(v * q)))
                img.alpha_composite(im2, (x + int(45 * k), y + int(35 * k)))
        # fade from / to black at the ends
        edge = min(1.0, t / 0.4, (T - t) / 0.5)
        frame = np.asarray(img.convert("RGB"), np.float32) * max(0.0, edge)
        ff.stdin.write(frame.astype(np.uint8).tobytes())
        if f % 15 == 0:
            log("CLIP %d" % (5 + 80 * f // n))
    ff.stdin.close()
    if ff.wait() != 0:
        raise SystemExit("CLIP-ERROR the frames could not be saved")
    wav = job.get("audio")
    if not wav:
        wav = os.path.join(job["out"], "sound.wav")
        write_wav(wav, mix_events([(0.1, "chime", 0.5)], T, 0.6))      # a soft chime at the start, then quiet
    finish(job, master, wav, T, transparent=False)


# ----------------------------------------------------------------------------- outputs
def finish(job, master, wav, T, transparent):
    out, ffm = job["out"], job["ffmpeg"]
    # your own extra sounds, each at its moment and volume, mixed on top of the studio's sound
    extra = [e for e in (job.get("extraSounds") or []) if e.get("file") and os.path.exists(e["file"])]
    sound = wav
    if extra:
        mixed = os.path.join(out, "sound_mix.wav")
        args = [ffm, "-hide_banner", "-loglevel", "error", "-y", "-i", wav]
        chains, labels = [], ["[0:a]"]
        for i, e in enumerate(extra):
            args += ["-i", e["file"]]
            ms = int(max(0.0, float(e.get("start", 0))) * 1000)
            v = max(0, min(200, int(e.get("volume", 100)))) / 100.0
            chains.append("[%d:a]aformat=sample_rates=44100:channel_layouts=mono,volume=%.2f,adelay=%d:all=1[e%d]" % (i + 1, v, ms, i))
            labels.append("[e%d]" % i)
        graph = ";".join(chains) + ";" + "".join(labels) + "amix=inputs=%d:normalize=0:duration=first,alimiter=limit=0.95[a]" % len(labels)
        r = subprocess.run(args + ["-filter_complex", graph, "-map", "[a]", "-t", "%.3f" % T, mixed], capture_output=True, text=True)
        if r.returncode == 0:
            sound = mixed
        else:
            log("extra sounds could not be mixed:", r.stderr[-300:])
    files = {}

    def run(name, extra_args):
        dst = os.path.join(out, name)
        r = subprocess.run([ffm, "-hide_banner", "-loglevel", "error", "-y", "-i", master, "-i", sound] + extra_args + ["-shortest", dst],
                           capture_output=True, text=True)
        if r.returncode == 0 and os.path.exists(dst):
            files[name.split(".")[-1] if name != "green.mp4" else "green"] = name
        else:
            log("could not make", name, r.stderr[-300:])
    if transparent:
        # see-through: WebM (VP9 + alpha) for editors and browsers, MOV (ProRes 4444) for DaVinci Resolve / Premiere,
        # and an MP4 on green for any editor (key the green out)
        # (📐 "fit": every file is cut to the animation itself - job["crop"] = width, height, x, y)
        crop = job.get("crop")
        cut = ["-vf", "crop=%d:%d:%d:%d" % tuple(crop)] if crop else []
        over = ("[1:v]crop=%d:%d:%d:%d[c];[0:v][c]" % tuple(crop)) if crop else "[0:v][1:v]"
        run("subscribe.webm", cut + ["-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p", "-b:v", "0", "-crf", "30", "-auto-alt-ref", "0",
                                     "-c:a", "libopus", "-b:a", "128k"])
        run("subscribe.mov", cut + ["-c:v", "prores_ks", "-profile:v", "4444", "-pix_fmt", "yuva444p10le", "-c:a", "pcm_s16le"])
        r = subprocess.run([ffm, "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                            "color=c=0x00b140:s=%dx%d:r=%d" % (int(job.get("width", 1920)), int(job.get("height", 1080)), int(job.get("fps", 30))),
                            "-i", master, "-i", sound, "-filter_complex", over + "overlay=shortest=1,format=yuv420p[v]", "-map", "[v]",
                            "-map", "2:a", "-c:v", "libx264", "-crf", "18", "-c:a", "aac", "-b:a", "160k", "-shortest",
                            os.path.join(out, "green.mp4")], capture_output=True, text=True)
        if r.returncode == 0:
            files["green"] = "green.mp4"
    else:
        run("video.mp4", ["-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k"])
    try:
        os.remove(master)
    except OSError:
        pass
    log("CLIP 100")
    print("CLIP-DONE " + json.dumps({"files": files, "seconds": round(T, 2), "width": int(job.get("width", 0)), "height": int(job.get("height", 0))}), flush=True)


def main():
    if len(sys.argv) < 3:
        raise SystemExit("usage: python clips.py subscribe|text job.json")
    with open(sys.argv[2], encoding="utf-8-sig") as fh:
        job = json.load(fh)
    os.makedirs(job["out"], exist_ok=True)
    {"subscribe": subscribe, "text": textvideo}[sys.argv[1]](job)


if __name__ == "__main__":
    main()

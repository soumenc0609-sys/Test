"""🎞 Follow the sample video of a "Type of cartoon" card (plain measuring, no AI).

measure: python style_match.py <sample.mp4> <out.json> --ffmpeg <ffmpeg>
    looks at 20 pictures of the sample and writes what its picture is like:
      luma      how bright (0-255)            contrast  how far light and dark are apart
      sat       how strong the colours are    warm      red over blue (warm / cool)
      ink       share of the picture that is dark outline (thick lines / thin lines / none)

In the renderer (render2d.py): matrix_for() gives the colour change that brings a scene of ours to the sample
(one colour matrix per scene - the same for every frame and every render process, so nothing flickers), and
ink_k() the thickness of the drawn lines.
"""
import json
import os
import subprocess
import sys
import tempfile

from PIL import Image, ImageStat


def stats(img):
    """(luma, contrast, saturation, warmth) of a picture"""
    img = img.convert("RGB")
    r, g, b = ImageStat.Stat(img).mean
    grey = ImageStat.Stat(img.convert("L"))
    sat = ImageStat.Stat(img.convert("HSV").getchannel("S")).mean[0]
    return grey.mean[0], grey.stddev[0], sat, r - b


def ink_share(img):
    """share of dark, colourless pixels (the outlines of a drawn cartoon)"""
    small = img.convert("RGB").resize((320, 180), Image.BILINEAR)
    hsv = small.convert("HSV")
    v = hsv.getchannel("V").point(lambda x: 255 if x < 55 else 0)
    return ImageStat.Stat(v).mean[0] / 255.0


def measure(video, out_json, ffmpeg):
    tmp = tempfile.mkdtemp(prefix="stylematch-")
    try:
        # 30 pictures spread over the whole video (its first seconds are often a title or a logo, not the cartoon)
        import re
        probe = subprocess.run([ffmpeg, "-hide_banner", "-i", video], capture_output=True, text=True, errors="replace", timeout=60)
        dm = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", probe.stderr or "")
        dur = (int(dm.group(1)) * 3600 + int(dm.group(2)) * 60 + float(dm.group(3))) if dm else 20.0
        rate = max(0.02, min(2.0, 30.0 / max(dur, 1.0)))
        subprocess.run([ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", video, "-vf", "fps=%.5f,scale=320:180" % rate,
                        "-frames:v", "30", os.path.join(tmp, "f%03d.png")], check=False, timeout=600)
        rows, inks = [], []
        for name in sorted(os.listdir(tmp)):
            with Image.open(os.path.join(tmp, name)) as im:
                im = im.convert("RGB")
                s = stats(im)
                if s[0] < 12:                      # a black frame (fade, title card) says nothing about the look
                    continue
                rows.append(s)
                if s[0] > 90:                      # outlines are only told apart from darkness in a bright picture
                    inks.append(ink_share(im))
        if not rows:
            result = {"error": "no pictures could be read from the sample"}
        else:
            # the bright pictures decide (the look of a cartoon is set by its daylight scenes; a night scene in the
            # sample must not make every video dark)
            bright = [r for r in rows if r[0] > 90] or rows
            # (the middle value, not the average: one title card or one odd scene does not pull the look away)
            def mid(vals):
                vals = sorted(vals)
                return vals[len(vals) // 2]
            result = {
                "luma": round(mid([r[0] for r in bright]), 1), "contrast": round(mid([r[1] for r in bright]), 1),
                "sat": round(mid([r[2] for r in bright]), 1), "warm": round(mid([r[3] for r in bright]), 1),
                "ink": round(mid(inks), 4) if inks else None, "frames": len(rows),
            }
    finally:
        for name in os.listdir(tmp):
            try:
                os.remove(os.path.join(tmp, name))
            except OSError:
                pass
        try:
            os.rmdir(tmp)
        except OSError:
            pass
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump(result, f)
    return result


def _clamp(x, lo, hi):
    return max(lo, min(hi, x))


def ink_k(sample):
    """line thickness against the type's own (1 = unchanged): no outlines in the sample → thinner, heavy ones → thicker"""
    ink = (sample or {}).get("ink")
    if ink is None:
        return 1.0
    return _clamp(0.78 + ink * 11.0, 0.8, 1.35)


def _matrix(lo, c, b, s, w):
    lr, lg, lb = 0.299, 0.587, 0.114
    rows = []
    for i, warm in enumerate((w, 0.0, -w)):
        row = [(1 - s) * lw * c for lw in (lr, lg, lb)]
        row[i] += s * c
        row.append(lo * (1 - c) + b + warm)
        rows += row
    return tuple(rows)


def matrix_for(own_img, sample, day=True):
    """the 3x4 colour matrix (for Image.convert("RGB", m)) that brings a picture like own_img to the sample's
    brightness, contrast, strength of colour and warmth. None = nothing to change.
    Night / evening scenes keep their darkness: only colour strength and warmth follow, at half.
    The four changes pull on each other (a warmer picture is also a stronger coloured one), so the matrix is tried
    on the picture and corrected a few times until the picture measures like the sample."""
    if not sample or sample.get("luma") is None:
        return None
    own_img = own_img.convert("RGB")
    lo, co, so, wo = stats(own_img)
    # 🎨 SKIN STAYS SKIN (2026-11-21, the user: "faces are looking very reddish, not real skin colour … colours
    # are looking very deeper"). The sample of the type in use measured luma 32 / colour 146 - a dark, heavily
    # coloured video - and the picture was bent 85 % of the way to it: 27 darker, colours up to 1.6 times as strong.
    # A brown face became deep orange. One matrix moves every colour of the picture, faces included, so it may only
    # NUDGE the look: at most a little darker or lighter, colours at most 12 % stronger, a hint warmer or cooler.
    # A sample that is dark all through (no daylight picture in it) says nothing about how bright a day scene is.
    k = 0.5 if day else 0.3                                     # how far towards the sample
    dark_sample = sample["luma"] < 70
    t_l = lo + k * _clamp(sample["luma"] - lo, -14, 18) if day and not dark_sample else lo
    t_c = co * (1 + k * (_clamp(sample["contrast"] / max(co, 8.0), 0.9, 1.15) - 1)) if day and not dark_sample else co
    t_s = so * (1 + k * (_clamp(sample["sat"] / max(so, 8.0), 0.8, 1.2) - 1))
    t_w = wo + k * _clamp(sample["warm"] - wo, -10, 10)
    c, b, s, w = 1.0, 0.0, 1.0, 0.0
    for _ in range(5):
        l1, c1, s1, w1 = stats(own_img.convert("RGB", _matrix(lo, c, b, s, w)))
        c = _clamp(c * t_c / max(c1, 4.0), 0.9, 1.12)
        b = _clamp(b + (t_l - l1), -10, 14)
        s = _clamp(s * t_s / max(s1, 4.0), 0.85, 1.12)
        w = _clamp(w + (t_w - w1) / 2.0, -5, 5)
    if abs(c - 1) < 0.02 and abs(b) < 2 and abs(s - 1) < 0.03 and abs(w) < 1.5:
        return None
    return _matrix(lo, c, b, s, w)


if __name__ == "__main__":
    a = sys.argv[1:]
    ff = a[a.index("--ffmpeg") + 1] if "--ffmpeg" in a else "ffmpeg"
    print(json.dumps(measure(a[0], a[1], ff)))

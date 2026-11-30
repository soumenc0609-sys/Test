"""🌐 Reference pictures found on the internet: choose the best one and redraw it as a cartoon drawing.

    python refpick.py pick <out.png> <time> <picture>|<score> [<picture>|<score> ...]

Each candidate comes with the score its title / description / licence got (Services/ReferenceFinder.cs). Here the
pictures themselves are looked at - plain picture arithmetic, no AI:
  - a wide picture fits the screen; a tall one does not
  - a scan, map, diagram or page of text (mostly white paper, hardly any colours) is not a scene
  - a blurred or tiny picture gives a poor drawing; a black-and-white photo a grey one
The winner is redrawn as a cartoon (linepics.toon: flat colours + ink lines), cut to the shape of the screen and
brought to the scene's time of day (a daylight photo for a night scene is darkened to moonlight).
Prints one line of JSON: {"best": index, "scores": [...], "why": [...]}  (best = -1: none is usable).
"""
import json
import os
import sys

from PIL import Image, ImageFilter, ImageOps, ImageStat

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import linepics  # noqa: E402


BUSY = 24.0       # edge strength of the lower half above which the characters would be lost in it


def look(path, time="day"):
    """(score, why) of one picture from its pixels; score None = cannot be used"""
    try:
        src = ImageOps.exif_transpose(Image.open(path))
        src.load()
    except Exception as ex:
        return None, "cannot be opened (%s)" % type(ex).__name__
    w, h = src.size
    if min(w, h) < 420 or w < 640:
        return None, "too small (%dx%d)" % (w, h)
    rgb = src.convert("RGB").resize((160, max(1, int(160 * h / w))), Image.BILINEAR)
    score, why = 0.0, []
    ratio = w / float(h)
    if ratio < 0.95:
        score -= 2.5
        why.append("tall picture")
    elif ratio < 1.2:
        score -= 0.8
        why.append("nearly square")
    elif ratio > 2.6:
        score -= 1.0
        why.append("very wide strip")
    else:
        score += 1.0
    hsv = rgb.convert("HSV")
    sat = ImageStat.Stat(hsv.getchannel("S")).mean[0]
    if sat < 16:
        score -= 1.6
        why.append("black-and-white")
    elif sat > 60:
        score += 0.5
    # paper: a large part nearly white and without colour = a scan, a map, a diagram, text
    px = list(zip(hsv.getchannel("S").tobytes(), hsv.getchannel("V").tobytes()))
    white = sum(1 for s, v in px if v > 232 and s < 26) / float(len(px))
    if white > 0.42:
        score -= 3.0
        why.append("mostly white paper (%d %%)" % round(white * 100))
    black = sum(1 for s, v in px if v < 22) / float(len(px))
    if black > 0.6:
        score -= 1.5
        why.append("mostly black")
    # a dusk / night photo is nearly black once it is redrawn and brought to the scene's time of day: the studio
    # darkens a daylight picture itself, so a picture taken in good light is wanted
    # (measured on the lower part - the ground and what stands on it: a black silhouette of a village under a bright
    # evening sky is bright on average and still a dark picture)
    gw0, gh0 = rgb.size
    lum = min(ImageStat.Stat(rgb.convert("L")).mean[0],
              ImageStat.Stat(rgb.convert("L").crop((0, int(gh0 * 0.4), gw0, gh0))).mean[0] * 1.15)
    if lum < 85 and time == "day":
        score -= 4.5 if lum < 65 else 3.0            # a day scene must not be shown as a dusk photo
        why.append("dark photo for a day scene")
    elif lum < 70:
        score -= 2.5 if lum < 50 else 1.5
        why.append("dark photo")
    # few different colours with hard edges = a drawing / logo / chart, not a photo of a place
    colours = len(set(rgb.quantize(colors=64, method=Image.Quantize.MEDIANCUT).tobytes()))
    edge = ImageStat.Stat(rgb.convert("L").filter(ImageFilter.FIND_EDGES)).mean[0]
    if colours < 14:
        score -= 2.0
        why.append("flat graphic")
    if edge < 5.0:
        score -= 1.2
        why.append("blurred")
    elif edge > 9.0:
        score += 0.4
    if w >= 1200:
        score += 0.4
    # a place to stand in: the characters are drawn in front of the lower half. A calm ground there (a field, a
    # path, a bank, water) lets them be seen; a crowd, a market or a tangle of detail swallows them
    gw, gh = rgb.size
    low = ImageStat.Stat(rgb.convert("L").filter(ImageFilter.FIND_EDGES).crop((2, gh // 2, gw - 2, gh - 2))).mean[0]
    if low > BUSY:
        score -= min(2.5, (low - BUSY) / 6.0 + 0.5)
        why.append("busy foreground")
    elif low < BUSY * 0.6:
        score += 0.6
    # open air: the top of the picture is sky (bright or blue, calm) - a view of a place, not a wall or a close-up
    top = rgb.crop((0, 0, gw, max(1, gh // 5)))
    tl = sum(ImageStat.Stat(top).mean) / 3.0
    te = ImageStat.Stat(top.convert("L").filter(ImageFilter.FIND_EDGES)).mean[0]
    if tl > 135 and te < 33:
        score += 0.8
    else:
        why.append("no open sky")
    why.append("ground %.0f, top %.0f/%.0f" % (low, tl, te))
    return score, ", ".join(why) or "good"


def to_time(img, time):
    """a daylight picture brought to the scene's time of day (a picture that is already dark stays as it is)"""
    small = img.resize((48, 27))
    lum = sum(ImageStat.Stat(small).mean) / 3.0
    # (a dark tree against a white sky is dark on average, but it is a daylight picture: its bright part counts)
    grey = small.convert("L").tobytes()
    bright = sum(1 for v in grey if v > 170) / float(len(grey))
    if time in ("night", "spooky") and (lum > 88 or bright > 0.06):
        # (the reference films' nights are dark and nearly neutral, a little warm - red over blue +7 measured on
        # reference1; a strong blue tint read as -a cold, different film-)
        k = (0.44, 0.45, 0.54) if time == "night" else (0.40, 0.44, 0.50)
        r, g, b = img.split()
        # moonlight: dark and blue, the brightest parts keep a little of their light
        curve = lambda m: [int(min(255, (v * m) + (max(0, v - 200) * 0.5))) for v in range(256)]
        img = Image.merge("RGB", (r.point(curve(k[0])), g.point(curve(k[1])), b.point(curve(k[2]))))
    elif time == "evening" and (lum > 95 or bright > 0.10):
        r, g, b = img.split()
        img = Image.merge("RGB", (r.point(lambda v: int(min(255, v * 0.98 + 6))), g.point(lambda v: int(v * 0.80)),
                                  b.point(lambda v: int(v * 0.62))))
    # the reference films' sets are flat and soft (contrast 12.6 % measured on reference1; a redrawn photo had 17 %):
    # light and dark are brought a little closer together, so the drawn characters stand out, not the background
    from PIL import ImageEnhance
    return ImageEnhance.Contrast(img).enhance(0.78 if time in ("night", "spooky", "evening") else 0.88)


def to_screen_shape(img, ratio=16.0 / 9.0):
    """cut to the shape of the screen: the middle across, and a little more of the lower part (the ground the people
    stand on) than of the sky"""
    w, h = img.size
    if w / float(h) > ratio:
        nw = int(h * ratio)
        l = (w - nw) // 2
        return img.crop((l, 0, l + nw, h))
    nh = int(w / ratio)
    t = int((h - nh) * 0.6)
    return img.crop((0, t, w, t + nh))


def pick(out_path, time, cands):
    scores, whys = [], []
    for path, meta in cands:
        s, why = look(path, time)
        scores.append(None if s is None else round(s + meta, 2))
        whys.append(why)
    order = sorted((i for i, s in enumerate(scores) if s is not None), key=lambda i: -scores[i])
    best = -1
    for i in order:
        try:
            tmp = out_path + ".tmp.png"
            drawn = linepics.toon(cands[i][0], tmp).convert("RGB")
            drawn = to_time(to_screen_shape(drawn), time)
            drawn.save(out_path, compress_level=4)
            try:
                os.remove(tmp)
            except OSError:
                pass
            best = i
            break
        except Exception as ex:
            whys[i] = "could not be redrawn (%s)" % type(ex).__name__
            scores[i] = None
    print(json.dumps({"best": best, "scores": scores, "why": whys}), flush=True)


if __name__ == "__main__":
    if len(sys.argv) >= 5 and sys.argv[1] == "pick":
        items = []
        for a in sys.argv[4:]:
            p, _, m = a.rpartition("|")
            try:
                items.append((p, float(m)))
            except ValueError:
                items.append((a, 0.0))
        pick(sys.argv[2], sys.argv[3], items)
    else:
        print(__doc__)
        sys.exit(2)

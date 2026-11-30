"""Per-shot STYLE COMPARISON of two videos (deterministic: ffmpeg + Pillow, no AI, no network).

    python shot_compare.py <video A> <video B> <output folder> [--ffmpeg PATH]

What it does, for each of the two videos
  1. finds the shots: ffmpeg scene detection (select='gt(scene,0.30)') on the picture scaled to 854x480, so the
     threshold means the same for both videos. Hard cuts only - a slow dissolve is not seen as a cut.
  2. takes the MIDDLE frame of every shot (piped out of ffmpeg as raw RGB, read with Pillow).
  3. skips black / title frames: very low brightness AND very low detail.
  4. measures, per shot (with the shot's start time):
       brightness  luma mean (0..255)
       contrast    luma standard deviation
       colour      HSV saturation mean (0..255)
       warmth      mean red minus mean blue (+ = warm, - = cold)
       light       day / dusk / night, from brightness alone (night < 75, dusk < 115, else day)
       edges       mean of ImageFilter.FIND_EDGES over the whole frame (how much line / detail there is)
       subject     a ROUGH ESTIMATE of the main subject's box: the largest connected region of the frame that
                   differs from a heavily blurred copy of itself (= the region with fine detail). It is NOT a person
                   detector: a busy background can be taken for the subject and a flat-coloured figure can be missed.
                   The box is drawn on the contact sheets so that it can be judged by eye.
       shot class  from the subject's height as a share of the frame height: wide (< 0.45), medium, close (> 0.8).

Output (in the output folder, which must lie OUTSIDE the project - pictures of a reference video are never stored
in the project):
    shots_A.json, shots_B.json   every shot with its measures
    compare.json, compare.txt    A against B, dimension by dimension, SEPARATELY for night, dusk and day shots:
                                 median and 10th / 90th percentile of each measure, the cut lengths, the share of
                                 wide / medium / close. There is deliberately no single "similarity percent".
    sheet_A.jpg, sheet_B.jpg     contact sheets (up to 24 shots each, time stamped, with the subject box)

numpy is not needed (and not used); everything is Pillow.
"""
import argparse
import json
import os
import re
import subprocess
import sys

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageStat

W, H = 854, 480
SCENE = 0.30            # ffmpeg scene-change score of a cut
MIN_SHOT = 0.5          # seconds: shorter pieces are joined to the shot before (flashes, flicker)
BLACK_LUMA = 22.0       # a black / title frame: darker than this ...
BLACK_EDGES = 3.0       # ... AND with less detail than this
NIGHT, DUSK = 75.0, 115.0
GRID = (61, 34)         # cells of the subject search (14 px each)
MEASURES = ("brightness", "contrast", "colour", "warmth", "edges", "subject_h", "length")
LABEL = {"brightness": "brightness (luma mean)", "contrast": "contrast (luma std)", "colour": "colour strength (S mean)",
         "warmth": "warmth (R - B)", "edges": "edge density", "subject_h": "subject height (share)",
         "length": "cut length (s)"}
BUCKETS = ((0, 2), (2, 4), (4, 8), (8, 15), (15, 1e9))


def find_ffmpeg(arg):
    for p in (arg, os.environ.get("FFMPEG"), r"C:\Tools\ffmpeg\bin\ffmpeg.exe"):
        if p and os.path.isfile(p):
            return p
    return "ffmpeg"


def detect_cuts(ffmpeg, video):
    """(duration in seconds, the times of the cuts)."""
    cmd = [ffmpeg, "-hide_banner", "-nostats", "-i", video, "-an", "-sn",
           "-vf", "scale=%d:%d,select='gt(scene,%.2f)',showinfo" % (W, H, SCENE), "-f", "null", "-"]
    p = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    err = p.stderr.decode("utf-8", "replace")
    if p.returncode != 0:
        raise SystemExit("ffmpeg could not read %s:\n%s" % (video, err[-600:]))
    m = re.search(r"Duration:\s*(\d+):(\d+):([\d.]+)", err)
    dur = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else 0.0
    cuts = sorted(float(x) for x in re.findall(r"pts_time:\s*([\d.]+)", err))
    return dur, cuts


def shots_of(dur, cuts):
    """[(start, end)] - pieces shorter than MIN_SHOT are joined to the shot before."""
    edges = [0.0]
    for c in cuts:
        if c - edges[-1] >= MIN_SHOT and dur - c >= MIN_SHOT:
            edges.append(c)
    edges.append(dur)
    return [(edges[i], edges[i + 1]) for i in range(len(edges) - 1) if edges[i + 1] > edges[i]]


def grab(ffmpeg, video, t):
    """The frame at second t as an 854x480 RGB picture (None when ffmpeg gives nothing)."""
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-ss", "%.3f" % max(0.0, t), "-i", video, "-frames:v", "1",
           "-an", "-vf", "scale=%d:%d" % (W, H), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    if len(p.stdout) < W * H * 3:
        return None
    return Image.frombytes("RGB", (W, H), p.stdout[:W * H * 3])


def subject_box(lum):
    """ROUGH estimate of the subject: the largest connected region that differs from a heavily blurred copy of the
    frame. Returns (x0, y0, x1, y1) as shares of the frame (0..1), or None when the frame has no such region."""
    small = lum.resize((W // 2, H // 2), Image.BILINEAR)
    diff = ImageChops.difference(small, small.filter(ImageFilter.GaussianBlur(14)))
    mask = diff.point(lambda v: 255 if v > 22 else 0)
    gw, gh = GRID
    cells = list(mask.resize(GRID, Image.BOX).tobytes())           # 0..255 = share of detailed pixels in the cell
    ordered = sorted(cells)
    # a cell counts when clearly more detailed than the usual cell of this frame (a textured background is "usual")
    need = max(48, 2.0 * ordered[len(ordered) // 2])
    on = [v >= need for v in cells]
    seen = [False] * len(cells)
    best = None
    for start in range(len(cells)):
        if not on[start] or seen[start]:
            continue
        seen[start] = True
        stack, n = [start], 0
        x0 = x1 = start % gw
        y0 = y1 = start // gw
        while stack:
            i = stack.pop()
            n += 1
            x, y = i % gw, i // gw
            x0, x1, y0, y1 = min(x0, x), max(x1, x), min(y0, y), max(y1, y)
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    xx, yy = x + dx, y + dy
                    if 0 <= xx < gw and 0 <= yy < gh:
                        j = yy * gw + xx
                        if on[j] and not seen[j]:
                            seen[j] = True
                            stack.append(j)
        if best is None or n > best[0]:
            best = (n, x0, y0, x1, y1)
    if best is None or best[0] < 6:
        return None
    _, x0, y0, x1, y1 = best
    return (round(x0 / gw, 3), round(y0 / gh, 3), round((x1 + 1) / gw, 3), round((y1 + 1) / gh, 3))


def measure(img):
    lum = img.convert("L")
    st = ImageStat.Stat(lum)
    rgb = ImageStat.Stat(img).mean
    sat = ImageStat.Stat(img.convert("HSV").getchannel("S")).mean[0]
    # (FIND_EDGES draws a false line on the picture's own border: measured without the outer 2 pixels)
    edges = ImageStat.Stat(lum.filter(ImageFilter.FIND_EDGES).crop((2, 2, W - 2, H - 2))).mean[0]
    bright = st.mean[0]
    box = subject_box(lum)
    sub_h = round(box[3] - box[1], 3) if box else 0.0
    return {
        "brightness": round(bright, 1), "contrast": round(st.stddev[0], 1), "colour": round(sat, 1),
        "warmth": round(rgb[0] - rgb[2], 1), "edges": round(edges, 2),
        "light": "night" if bright < NIGHT else "dusk" if bright < DUSK else "day",
        "subject_box": box, "subject_h": sub_h,
        "shot": "wide" if sub_h < 0.45 else "close" if sub_h > 0.8 else "medium",
    }


def stamp(t):
    return "%d:%02d" % (int(t) // 60, int(t) % 60)


def analyse(ffmpeg, video, tag, out):
    print("[%s] finding the shots of %s ..." % (tag, os.path.basename(video)), flush=True)
    dur, cuts = detect_cuts(ffmpeg, video)
    spans = shots_of(dur, cuts)
    print("[%s] %.1f s, %d cuts, %d shots - measuring the middle frames ..." % (tag, dur, len(cuts), len(spans)), flush=True)
    shots, thumbs, skipped = [], [], 0
    for a, b in spans:
        mid = (a + b) / 2
        img = grab(ffmpeg, video, mid)
        if img is None:
            skipped += 1
            continue
        m = measure(img)
        if m["brightness"] < BLACK_LUMA and m["edges"] < BLACK_EDGES:
            skipped += 1                                            # black / title frame
            continue
        m.update(start=round(a, 3), end=round(b, 3), length=round(b - a, 3), frame_at=round(mid, 3))
        shots.append(m)
        thumbs.append(img.resize((320, 180), Image.BILINEAR))
    data = {"video": os.path.basename(video), "seconds": round(dur, 2), "cuts_found": len(cuts),
            "shots_measured": len(shots), "black_or_title_shots_skipped": skipped,
            "note": "subject_box / subject_h / shot are a rough estimate (largest detailed region), not a person detector",
            "shots": shots}
    with open(os.path.join(out, "shots_%s.json" % tag), "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)
    sheet(shots, thumbs, os.path.join(out, "sheet_%s.jpg" % tag))
    return data


def sheet(shots, thumbs, path, most=24, cols=6):
    if not shots:
        return
    n = min(most, len(shots))
    pick = [round(i * (len(shots) - 1) / max(1, n - 1)) for i in range(n)] if n > 1 else [0]
    pick = sorted(set(pick))
    rows = (len(pick) + cols - 1) // cols
    tw, th, bar = 320, 180, 16
    im = Image.new("RGB", (cols * tw, rows * (th + bar)), (24, 24, 24))
    d = ImageDraw.Draw(im)
    for k, i in enumerate(pick):
        s = shots[i]
        x, y = (k % cols) * tw, (k // cols) * (th + bar)
        im.paste(thumbs[i], (x, y + bar))
        if s["subject_box"]:
            b = s["subject_box"]
            d.rectangle((x + b[0] * tw, y + bar + b[1] * th, x + b[2] * tw - 1, y + bar + b[3] * th - 1), outline=(255, 230, 0))
        d.text((x + 3, y + 2), "%s  %s  luma %.0f  %s %.2f  %.1fs" % (stamp(s["start"]), s["light"], s["brightness"],
                                                                    s["shot"], s["subject_h"], s["length"]), fill=(240, 240, 240))
    im.save(path, quality=88)


def pct(values, p):
    v = sorted(values)
    if not v:
        return None
    k = (len(v) - 1) * p / 100.0
    lo = int(k)
    hi = min(lo + 1, len(v) - 1)
    return round(v[lo] + (v[hi] - v[lo]) * (k - lo), 2)


def summary(shots):
    """The numbers of one group of shots (e.g. the night shots of video A)."""
    n = len(shots)
    res = {"shots": n}
    if n == 0:
        return res
    for k in MEASURES:
        vals = [s[k] for s in shots]
        res[k] = {"median": pct(vals, 50), "p10": pct(vals, 10), "p90": pct(vals, 90)}
    res["shot_share"] = {c: round(sum(1 for s in shots if s["shot"] == c) / n, 3) for c in ("wide", "medium", "close")}
    res["cut_lengths"] = {("%g-%g s" % b if b[1] < 1e8 else "over %g s" % b[0]):
                          round(sum(1 for s in shots if b[0] <= s["length"] < b[1]) / n, 3) for b in BUCKETS}
    return res


def compare(a, b):
    res = {"A": {k: a[k] for k in a if k != "shots"}, "B": {k: b[k] for k in b if k != "shots"},
           "thresholds": {"scene": SCENE, "night_below_luma": NIGHT, "dusk_below_luma": DUSK,
                          "wide_below": 0.45, "close_above": 0.8},
           "note": "No single similarity score on purpose: read each dimension, night and day apart.", "groups": {}}
    for light in ("night", "dusk", "day"):
        ga = [s for s in a["shots"] if s["light"] == light]
        gb = [s for s in b["shots"] if s["light"] == light]
        sa, sb = summary(ga), summary(gb)
        sa["share_of_all_shots"] = round(len(ga) / max(1, len(a["shots"])), 3)
        sb["share_of_all_shots"] = round(len(gb) / max(1, len(b["shots"])), 3)
        sa["share_of_time"] = round(sum(s["length"] for s in ga) / max(1e-9, sum(s["length"] for s in a["shots"])), 3)
        sb["share_of_time"] = round(sum(s["length"] for s in gb) / max(1e-9, sum(s["length"] for s in b["shots"])), 3)
        res["groups"][light] = {"A": sa, "B": sb}
    return res


def text(res):
    L = []
    add = L.append
    add("PER-SHOT STYLE COMPARISON  (A against B; night, dusk and day shots apart - no single score)")
    for t in ("A", "B"):
        v = res[t]
        add("  %s = %s   %.0f s, %d shots measured, %d black / title shots skipped" %
            (t, v["video"], v["seconds"], v["shots_measured"], v["black_or_title_shots_skipped"]))
    add("  light class from brightness: night < %g, dusk < %g, else day.  Numbers: median [10th .. 90th percentile]" % (NIGHT, DUSK))
    add("  subject height / wide-medium-close: a rough estimate (largest detailed region of the frame).")

    def cell(s, k):
        return "%8.2f [%7.2f ..%7.2f]" % (s[k]["median"], s[k]["p10"], s[k]["p90"]) if k in s else "%28s" % "-"

    for light, g in res["groups"].items():
        sa, sb = g["A"], g["B"]
        add("")
        add("=== %s SHOTS ===   A: %d shots (%.0f%% of its shots, %.0f%% of its time)   B: %d shots (%.0f%%, %.0f%%)" %
            (light.upper(), sa["shots"], sa["share_of_all_shots"] * 100, sa["share_of_time"] * 100,
             sb["shots"], sb["share_of_all_shots"] * 100, sb["share_of_time"] * 100))
        if sa["shots"] == 0 and sb["shots"] == 0:
            add("  neither video has %s shots." % light)
            continue
        if sa["shots"] == 0 or sb["shots"] == 0:
            add("  video %s has no %s shots - nothing to compare, the other side's numbers are shown alone." %
                ("A" if sa["shots"] == 0 else "B", light))
        add("  %-26s %-28s %-28s %s" % ("measure", "A", "B", "B - A (medians)"))
        for k in MEASURES:
            d = "%+8.2f" % (sb[k]["median"] - sa[k]["median"]) if k in sa and k in sb else "       -"
            add("  %-26s %s %s %s" % (LABEL[k], cell(sa, k), cell(sb, k), d))
        for title, key in (("shot class", "shot_share"), ("cut lengths", "cut_lengths")):
            keys = list((sa.get(key) or sb.get(key) or {}).keys())
            add("  %s (share of the shots):" % title)
            for c in keys:
                va = "%5.0f%%" % (sa[key][c] * 100) if key in sa else "     -"
                vb = "%5.0f%%" % (sb[key][c] * 100) if key in sb else "     -"
                add("    %-12s A %s    B %s" % (c, va, vb))
    return "\n".join(L) + "\n"


def inside(path, folder):
    try:
        return os.path.commonpath([os.path.normcase(os.path.realpath(path)), os.path.normcase(os.path.realpath(folder))]) \
               == os.path.normcase(os.path.realpath(folder))
    except ValueError:                                             # another drive
        return False


def main():
    ap = argparse.ArgumentParser(description="Per-shot style comparison of two videos (ffmpeg + Pillow).")
    ap.add_argument("video_a")
    ap.add_argument("video_b")
    ap.add_argument("out")
    ap.add_argument("--ffmpeg", default=None)
    args = ap.parse_args()
    project = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if inside(args.out, project):
        raise SystemExit("The output folder must be OUTSIDE the project (%s): pictures of a reference video are "
                         "not stored in the project." % project)
    for v in (args.video_a, args.video_b):
        if not os.path.isfile(v):
            raise SystemExit("Video not found: " + v)
    ffmpeg = find_ffmpeg(args.ffmpeg)
    os.makedirs(args.out, exist_ok=True)
    a = analyse(ffmpeg, args.video_a, "A", args.out)
    b = analyse(ffmpeg, args.video_b, "B", args.out)
    res = compare(a, b)
    with open(os.path.join(args.out, "compare.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, indent=1)
    txt = text(res)
    with open(os.path.join(args.out, "compare.txt"), "w", encoding="utf-8") as f:
        f.write(txt)
    sys.stdout.write(txt)


if __name__ == "__main__":
    main()

"""
🎬 The opening warning card and the ending of a video, as in the night-story reference videos:

  * intro  (reference.mp4 / reference1.mp4 0:00-0:20): a black card, a yellow title ("সংবিধিবদ্ধ সতর্কীকরণ") with a
           thin gold rule under it, and a white paragraph ("all characters, places and events are imaginary …"),
           fading in and out, with a faint low drone.
  * outro  (reference.mp4 30:21, reference1.mp4 20:21): an orange sunset with the sun low over a tree line, a
           pylon with its wires and a flock of birds, the camera drifting slowly; then your channel's own logo and
           name fade in.

Everything is drawn here (no picture from the reference is used). The text is drawn by ffmpeg's drawtext, which
joins Bengali / Hindi letters (the same way Renderer2D/clips.py does).

    python bookends.py job.json

job.json: {"ffmpeg", "font", "fontBold", "w", "h", "fps", "kind": "intro"|"outro", "seconds", "out",
           "title", "text", "name", "logo", "thanks"}
Prints "BOOKEND: <file>" when done.
"""
import json
import math
import os
import random
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFilter


def esc(p):
    return p.replace("\\", "/").replace(":", "\\:").replace("'", "\\'")


def wrap(text, n):
    out = []
    for para in text.split("\n"):
        line = ""
        for w in para.split():
            if line and len(line) + 1 + len(w) > n:
                out.append(line)
                line = w
            else:
                line = (line + " " + w).strip()
        out.append(line)
    return "\n".join(out)


def run(job, args):
    r = subprocess.run([job["ffmpeg"], "-hide_banner", "-loglevel", "error", "-y"] + args, capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit("BOOKEND-ERROR " + r.stderr[-400:])


def text_filter(job, tag, text, size, color, y, bold=False, t_in=0.0):
    """one drawtext filter (text from a file, so any letters and quotes are safe)"""
    tf = os.path.join(job["dir"], tag + ".txt")
    with open(tf, "w", encoding="utf-8") as fh:
        fh.write(text)
    font = job.get("fontBold") if bold and job.get("fontBold") else job.get("font")
    alpha = "1" if t_in <= 0 else "if(lt(t\\,%.2f)\\,0\\,min(1\\,(t-%.2f)/0.8))" % (t_in, t_in)
    return ":".join(["drawtext=fontfile='%s'" % esc(font), "textfile='%s'" % esc(tf), "fontsize=%d" % size,
                     "fontcolor=0x%s" % color.lstrip("#"), "x=(w-text_w)/2", "y=%s" % y, "text_align=C",
                     # (Nirmala UI's own line height is tall: pull its lines together; other fonts get a little air)
                     "line_spacing=%d" % (-int(size * 0.45) if "nirmala" in (font or "").lower() else int(size * 0.35)),
                     "alpha='%s'" % alpha,
                     "shadowcolor=0x000000AA", "shadowx=2", "shadowy=2"])


# ----------------------------------------------------------------------------- intro
def intro(job):
    W, H, T = job["w"], job["h"], float(job.get("seconds") or 6)
    base = Image.new("RGB", (W, H), (0, 0, 0))
    d = ImageDraw.Draw(base)
    # the thin gold rule under the title: bright in the middle, fading to both ends
    y, half = int(H * 0.355), int(W * 0.13)
    for i in range(-half, half + 1):
        a = 1 - abs(i) / half
        d.line([(W // 2 + i, y), (W // 2 + i, y + max(1, H // 360))], fill=(int(235 * a), int(190 * a), int(60 * a)))
    png = os.path.join(job["dir"], "intro_base.png")
    base.save(png)
    ts, ps = max(18, int(H * 0.036)), max(14, int(H * 0.028))
    vf = ",".join([
        text_filter(job, "intro_title", job.get("title") or "", ts, "#ffd54a", "h*0.29", bold=True),
        text_filter(job, "intro_text", wrap(job.get("text") or "", 62), ps, "#f2f2f2", "h*0.42"),
        "fade=t=in:st=0:d=0.6", "fade=t=out:st=%.2f:d=0.7" % max(0.1, T - 0.7), "format=yuv420p"])
    # a faint low drone under the card (two soft low notes), fading in and out
    af = ("[1:a][2:a]amix=inputs=2:normalize=0,volume=0.05,afade=t=in:d=1.2,afade=t=out:st=%.2f:d=1.0,"
          "aformat=sample_rates=48000:channel_layouts=stereo[a]" % max(0.1, T - 1.0))
    run(job, ["-loop", "1", "-framerate", str(job["fps"]), "-t", "%.2f" % T, "-i", png,
              "-f", "lavfi", "-t", "%.2f" % T, "-i", "sine=f=55:r=48000",
              "-f", "lavfi", "-t", "%.2f" % T, "-i", "sine=f=82.4:r=48000",
              "-filter_complex", "[0:v]" + vf + "[v];" + af, "-map", "[v]", "-map", "[a]",
              "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-r", str(job["fps"]),
              "-c:a", "aac", "-b:a", "192k", "-shortest", job["out"]])


# ----------------------------------------------------------------------------- outro
def sunset(W, H, seed=7):
    """an orange evening sky with the sun low over a dark tree line, a pylon with its wires and birds (all drawn)"""
    rnd = random.Random(seed)
    W2 = int(W * 1.08)                      # a little wider than the picture: the camera drifts across it
    img = Image.new("RGB", (W2, H))
    px = img.load()
    top, mid, low = (52, 22, 20), (214, 92, 24), (255, 178, 62)
    for yy in range(H):
        k = yy / (H * 0.78)
        if k < 0.6:
            c = [int(top[i] + (mid[i] - top[i]) * (k / 0.6)) for i in range(3)]
        else:
            q = min(1.0, (k - 0.6) / 0.4)
            c = [int(mid[i] + (low[i] - mid[i]) * q) for i in range(3)]
        for xx in range(W2):
            px[xx, yy] = tuple(c)
    # the sun with a soft glow
    sx, sy, sr = int(W2 * 0.62), int(H * 0.66), int(H * 0.06)
    glow = Image.new("L", (W2, H), 0)
    ImageDraw.Draw(glow).ellipse((sx - sr * 4, sy - sr * 4, sx + sr * 4, sy + sr * 4), fill=140)
    glow = glow.filter(ImageFilter.GaussianBlur(sr * 2))
    img = Image.composite(Image.new("RGB", (W2, H), (255, 214, 120)), img, glow)
    d = ImageDraw.Draw(img)
    d.ellipse((sx - sr, sy - sr, sx + sr, sy + sr), fill=(255, 236, 190))
    sil = (24, 12, 10)
    # the tree line: a row of round crowns on a low hill
    ground = int(H * 0.86)
    d.rectangle((0, ground, W2, H), fill=sil)
    x = -40
    while x < W2 + 40:
        r = rnd.randint(int(H * 0.03), int(H * 0.07))
        cy = ground - r * rnd.uniform(0.4, 0.9)
        for _ in range(5):
            ox, oy, rr = rnd.uniform(-r, r) * 0.7, rnd.uniform(-r, r * 0.3) * 0.6, r * rnd.uniform(0.55, 0.9)
            d.ellipse((x + ox - rr, cy + oy - rr, x + ox + rr, cy + oy + rr), fill=sil)
        x += r * rnd.uniform(1.0, 1.7)
    # the pylon: a tall lattice tower with cross-arms, and wires leaving both sides
    px0, base_w, top_y = int(W2 * 0.30), int(H * 0.10), int(H * 0.16)
    lw = max(2, H // 300)
    left, right = (px0 - base_w // 2, ground), (px0 + base_w // 2, ground)
    apex_l, apex_r = (px0 - base_w // 10, top_y), (px0 + base_w // 10, top_y)
    d.line([left, apex_l], fill=sil, width=lw * 2)
    d.line([right, apex_r], fill=sil, width=lw * 2)
    n = 9
    for i in range(n):
        a, b = i / n, (i + 1) / n
        yl = ground + (top_y - ground) * a
        yh = ground + (top_y - ground) * b
        wl = base_w / 2 + (base_w / 10 - base_w / 2) * a
        wh = base_w / 2 + (base_w / 10 - base_w / 2) * b
        d.line([(px0 - wl, yl), (px0 + wh, yh)], fill=sil, width=lw)
        d.line([(px0 + wl, yl), (px0 - wh, yh)], fill=sil, width=lw)
        d.line([(px0 - wl, yl), (px0 + wl, yl)], fill=sil, width=lw)
    arms = []
    for k, ay in enumerate((top_y + H * 0.04, top_y + H * 0.10, top_y + H * 0.16)):
        span = base_w * (0.9 + 0.25 * k)
        d.line([(px0 - span, ay), (px0 + span, ay)], fill=sil, width=lw * 2)
        arms.append((ay, span))
    for ay, span in arms:
        for side in (-1, 1):
            x0, y0 = px0 + side * span, ay + lw * 3
            x1 = W2 + 40 if side > 0 else -40
            sag = H * 0.06
            pts = [(x0 + (x1 - x0) * s, y0 + (H * 0.02 * side) * s + sag * 4 * s * (1 - s)) for s in [j / 24 for j in range(25)]]
            d.line(pts, fill=sil, width=max(1, lw // 2 + 1))
    # a flock of birds (little "v"s)
    bx, by = W2 * 0.72, H * 0.30
    for i in range(14):
        x, y, s = bx + rnd.uniform(-W2 * 0.12, W2 * 0.12), by + rnd.uniform(-H * 0.06, H * 0.05), rnd.uniform(H * 0.006, H * 0.012)
        d.line([(x - s, y - s * 0.5), (x, y), (x + s, y - s * 0.6)], fill=sil, width=max(1, lw // 2 + 1))
    return img


def outro(job):
    W, H, T = job["w"], job["h"], float(job.get("seconds") or 6)
    png = os.path.join(job["dir"], "outro_base.png")
    sunset(W, H).save(png)
    W2 = int(W * 1.08)
    parts = ["[0:v]crop=%d:%d:x='(iw-%d)*min(1\\,t/%.2f)':y=0" % (W, H, W, T)]
    # (the camera drifts slowly across the sunset, as the reference's closing shot)
    name, thanks = (job.get("name") or "").strip(), (job.get("thanks") or "").strip()
    texts = []
    if thanks:
        texts.append(text_filter(job, "outro_thanks", thanks, max(16, int(H * 0.040)), "#fff3d6", "h*0.20", bold=True, t_in=1.0))
    if name:
        texts.append(text_filter(job, "outro_name", name, max(18, int(H * 0.055)), "#ffd54a",
                                 "h*0.58" if job.get("logo") else "h*0.46", bold=True, t_in=1.6))
    chain = parts[0] + ("," + ",".join(texts) if texts else "")
    args = ["-loop", "1", "-framerate", str(job["fps"]), "-t", "%.2f" % T, "-i", png]
    logo = job.get("logo")
    if logo and os.path.exists(logo):
        lh = int(H * 0.20)
        args += ["-loop", "1", "-framerate", str(job["fps"]), "-t", "%.2f" % T, "-i", logo]
        chain += "[bg];[1:v]scale=-1:%d,format=rgba,fade=t=in:st=1.2:d=0.8:alpha=1[lg];" % lh + \
                 "[bg][lg]overlay=x=(W-w)/2:y=H*0.30[c];[c]"
    else:
        chain += ","
    chain += "fade=t=in:st=0:d=0.5,fade=t=out:st=%.2f:d=0.8,format=yuv420p[v]" % max(0.1, T - 0.8)
    run(job, args + ["-f", "lavfi", "-t", "%.2f" % T, "-i", "anullsrc=r=48000:cl=stereo",
                     "-filter_complex", chain, "-map", "[v]", "-map", "%d:a" % (2 if logo and os.path.exists(logo) else 1),
                     "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-r", str(job["fps"]),
                     "-c:a", "aac", "-b:a", "192k", "-shortest", job["out"]])
    _ = W2


def main():
    with open(sys.argv[1], encoding="utf-8") as fh:
        job = json.load(fh)
    job["dir"] = os.path.dirname(os.path.abspath(job["out"]))
    os.makedirs(job["dir"], exist_ok=True)
    # (a bold font file that is not on this computer would make ffmpeg draw empty boxes: use the plain one)
    if not (job.get("fontBold") and os.path.exists(job["fontBold"])):
        job["fontBold"] = job.get("font")
    (intro if job.get("kind") == "intro" else outro)(job)
    print("BOOKEND: " + job["out"], flush=True)


if __name__ == "__main__":
    main()

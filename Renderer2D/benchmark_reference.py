"""
🎯 The reference benchmark (ProjectUpgrade/REFERENCE_AUDIT_1_VS_2.md, 2026-11-29): one fixed, small story drawn
the way the night-story reference is shown, so every change to the drawing can be judged on the same pictures.

    python benchmark_reference.py <output folder> [--ffmpeg PATH] [--size 854x480] [--fps 30] [--workers N] [--stills]

Nothing is random and nothing is read from the library: two grown men, a lantern, a village at night, then the same
two by day in the fields and at night in a room. What it draws (seconds):

     0 -  3   the village at night, one man waits, the other walks in        (wide)
     3 -  6   he arrives, stops and turns to the first                        (whole bodies)
     6 - 10   they talk: one speaks with his hands, the other listens         (two-shot)
    10 - 13   the listener's face as he answers                               (close)
    13 - 16   the lantern is held up and pointed with                         (whole bodies)
    16 - 20   back to the whole place                                         (wide)
    20 - 24   the fields by day - the colours must be daylight, not night     (wide, then two-shot)
    24 - 28   a room at night                                                 (two-shot, then close)

Written into the output folder: frames/, plan.json, benchmark.mp4 (with --ffmpeg), contact.jpg (one picture of every
stretch), strip_walk.jpg (the walk, frame by frame), report.json (time taken, workers, peak memory of this process
tree where the system tells it, frames drawn). With --stills only the contact-sheet pictures are drawn (seconds).
"""
import json
import math
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))

CHARS = {
    "ramu": {"name": "Ramu", "base": "man", "skin": "#b07a4e", "top": "#2f8f8a", "bottom": "#2a2a30", "accent": "#c0392b",
             "hairColor": "#15100d", "outfit": "shirt", "hair": "short", "extras": ["mustache"], "size": 1, "proportion": "realistic"},
    "gopal": {"name": "Gopal", "base": "man", "skin": "#a8703f", "top": "#4d5f58", "bottom": "#2c2c2c", "accent": "#7d86a8",
              "hairColor": "#1a1410", "outfit": "shirt", "hair": "short", "extras": ["mustache", "lantern"], "size": 1,
              "proportion": "realistic"},
}

# (start, end, speaker, action, shot, acts)
A = [
    (0.0, 3.0, None, "", "wide", None),
    (3.0, 6.0, None, "", "full", None),
    (6.0, 10.0, "ramu", "talk", "medium", [{"id": "gopal", "action": "nod"}]),
    (10.0, 13.0, "gopal", "scared", "close", None),
    (13.0, 16.0, "gopal", "point", "full", None),
    (16.0, 20.0, None, "", "wide", None),
]
B = [(20.0, 22.0, None, "", "wide", None), (22.0, 24.0, "ramu", "talk", "medium", None)]
C = [(24.0, 26.0, "gopal", "talk", "medium", None), (26.0, 28.0, "ramu", "think", "close", None)]
TOTAL = 28.0


def lines(rows):
    return [{"speaker": sp, "start": a, "end": b, "action": act, "nods": [round(a + 0.6, 2)] if sp else [], "tone": "", "sign": None,
             "shot": shot, "shotTarget": None, "acts": acts, "insert": None, "give": None} for a, b, sp, act, shot, acts in rows]


def scene(a, b, bg, tm, rows, cast, props=()):
    return {"start": a, "end": b, "background": bg, "bgImage": None, "shots": None, "sets": None, "time": tm,
            "props": [{"name": n, "pos": pos, "count": 1, "image": None} for n, pos in props], "cast": cast, "lines": lines(rows),
            "music": False, "beats": [], "formation": "", "stand": None, "refImage": None, "autoTime": False}


def cues():
    """mouth shapes for the spoken stretches: a fixed run of shapes, 9 a second, closed between the lines"""
    out, run = [{"start": 0.0, "end": 0.0, "value": "X"}], "DBCEAFDCBXGDBCE"
    for a, b, sp, _, _, _ in A + B + C:
        if not sp:
            continue
        t, k = a + 0.15, 0
        while t < b - 0.25:
            out.append({"start": round(t, 3), "end": round(t + 0.11, 3), "value": run[k % len(run)]})
            t += 0.11
            k += 1
        out.append({"start": round(t, 3), "end": round(b, 3), "value": "X"})
    return {"mouthCues": out}


def plan(out, W, H, fps, frames=None):
    total = int(round(TOTAL * fps))
    return {
        "mode": "video", "fps": fps, "width": W, "height": H, "totalFrames": total, "aspect": "landscape",
        "samples": {"eevee": 48, "cycles": 32}, "cinema": False, "audioPath": None, "cuesPath": os.path.join(out, "cues.json"),
        "framesDir": os.path.join(out, "frames"), "bgColor": "#8ecae6", "bgImage": None, "style": "bangla2d", "sampleLook": None,
        "renderFrames": frames, "layers": False, "water": False, "animStep": "ones", "logo": None, "characters": CHARS,
        "scenes": [
            scene(0.0, 20.0, "village", "night", A,
                  [{"id": "gopal", "action": "idle", "from": 0, "via": None}, {"id": "ramu", "action": "enter", "from": 0, "via": None}]),
            scene(20.0, 24.0, "field", "day", B,
                  [{"id": "gopal", "action": "idle", "from": 0, "via": None}, {"id": "ramu", "action": "idle", "from": 0, "via": None}]),
            scene(24.0, 28.0, "room", "night", C,
                  [{"id": "gopal", "action": "idle", "from": 0, "via": None}, {"id": "ramu", "action": "idle", "from": 0, "via": None}],
                  props=(("lamp", "auto"),)),
        ],
    }


def peak_memory_mb():
    """the most memory this process and the children it has waited for have used, in MB (None when unknown)"""
    try:
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes

            class PMC(ctypes.Structure):
                _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD), ("PeakWorkingSetSize", ctypes.c_size_t),
                            ("WorkingSetSize", ctypes.c_size_t), ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaPagedPoolUsage", ctypes.c_size_t), ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaNonPagedPoolUsage", ctypes.c_size_t), ("PagefileUsage", ctypes.c_size_t),
                            ("PeakPagefileUsage", ctypes.c_size_t)]
            return None if PMC is None else None        # (children are separate processes: see "peakWorkerMb" from the log)
        import resource
        return resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss / 1024.0
    except Exception:
        return None


def main():
    args = sys.argv[1:]
    if not args:
        raise SystemExit(__doc__)
    out = os.path.abspath(args[0])

    def opt(name, default=None):
        return args[args.index(name) + 1] if name in args and args.index(name) + 1 < len(args) else default
    W, H = (int(x) for x in opt("--size", "854x480").lower().split("x"))
    fps = int(opt("--fps", "30"))
    ffmpeg = opt("--ffmpeg")
    workers = opt("--workers")
    stills = "--stills" in args
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "cues.json"), "w", encoding="utf-8") as fh:
        json.dump(cues(), fh)
    # the pictures of the contact sheet: the middle of every stretch; and the walk, every 2nd frame for 1.6 s
    mids = [round((a + b) / 2, 2) for a, b, _, _, _, _ in A + B + C]
    walk = [round(0.6 + k * 2.0 / fps, 3) for k in range(int(1.6 * fps / 2))]
    still_frames = sorted(set(int(round(t * fps)) + 1 for t in mids + walk))
    p = plan(out, W, H, fps, still_frames if stills else None)
    pp = os.path.join(out, "plan.json")
    with open(pp, "w", encoding="utf-8") as fh:
        json.dump(p, fh)
    env = dict(os.environ, PYTHONHASHSEED="0", PYTHONIOENCODING="utf-8")
    cmd = [sys.executable, "-u", os.path.join(HERE, "render2d.py"), pp] + ([workers] if workers else [])
    t0 = time.time()
    r = subprocess.run(cmd, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    took = time.time() - t0
    log = (r.stdout or "") + (r.stderr or "")
    if r.returncode != 0:
        print(log[-3000:])
        raise SystemExit("the renderer stopped (exit code %d)" % r.returncode)
    fdir = p["framesDir"]
    drawn = sorted(f for f in os.listdir(fdir) if f.startswith("frame_") and f.endswith(".png"))
    report = {"size": [W, H], "fps": fps, "frames": len(drawn), "expected": len(still_frames) if stills else p["totalFrames"],
              "seconds": round(took, 1), "framesPerSecond": round(len(drawn) / max(0.1, took), 2), "workers": workers or "auto",
              "rendererLog": [ln for ln in log.splitlines() if "Renderer:" in ln or "Memory" in ln or "worker" in ln][-6:]}

    from PIL import Image, ImageDraw

    def frame(t):
        f = os.path.join(fdir, "frame_%05d.png" % (int(round(t * fps)) + 1))
        return Image.open(f).convert("RGB") if os.path.exists(f) else None
    tiles = [(t, frame(t)) for t in mids]
    tiles = [(t, im) for t, im in tiles if im is not None]
    if tiles:
        tw, th = 640, int(640 * H / W)
        sheet = Image.new("RGB", (tw * 4, th * ((len(tiles) + 3) // 4)), (16, 16, 16))
        for i, (t, im) in enumerate(tiles):
            im = im.resize((tw, th), Image.LANCZOS)
            ImageDraw.Draw(im).text((6, 4), "%.1f s" % t, fill=(255, 235, 90))
            sheet.paste(im, ((i % 4) * tw, (i // 4) * th))
        sheet.save(os.path.join(out, "contact.jpg"), quality=90)
    steps = [frame(t) for t in walk]
    steps = [im for im in steps if im is not None]
    if steps:
        cw = W // 3
        strip = Image.new("RGB", (cw * len(steps), H), (16, 16, 16))
        for i, im in enumerate(steps):
            # (the walker comes in from the side: the third of the picture he is in)
            strip.paste(im.crop((0, 0, cw, H)) if i < 0 else im.resize((cw, int(cw * H / W))), (i * cw, (H - int(cw * H / W)) // 2))
        strip.save(os.path.join(out, "strip_walk.jpg"), quality=90)
    if ffmpeg and not stills:
        mp4 = os.path.join(out, "benchmark.mp4")
        e = subprocess.run([ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-framerate", str(fps), "-i", os.path.join(fdir, "frame_%05d.png"),
                            "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", "-movflags", "+faststart", mp4],
                           capture_output=True, text=True)
        report["video"] = mp4 if e.returncode == 0 and os.path.exists(mp4) else ("ffmpeg failed: " + (e.stderr or "")[-300:])
    with open(os.path.join(out, "report.json"), "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=1)
    print("BENCHMARK: " + json.dumps(report))


if __name__ == "__main__":
    main()

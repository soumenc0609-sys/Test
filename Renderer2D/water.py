"""
🌊 Moving water in the painted places (river, sea).

The movement is made once in Blender (BlenderScripts/water3d.py: a real 3D wave surface seen from the painter's eye)
and kept as a short loop of grey pictures in App_Data/cache/water. Nothing of Blender's own look reaches the video:
here the loop only decides WHERE a wave shows, and the wave is laid on in the painter's colours for that place and
time of day, at the painted picture's size and softness, and only where the painted water is not covered by a boat,
the shore or a tree. So the water moves and the place still looks like the same drawing as the people in it.

Without Blender (or if making the loop fails) the places keep their still painted water, as before.
"""
import os
import shutil
import subprocess

from PIL import Image, ImageChops, ImageFilter

FPS = 12                 # the water changes 12 times a second (the people's mouths: 8-10) - drawn-film movement
RAW, FADE = 60, 12       # Blender pictures made; the last 12 melt into the first -> a 48-picture loop (4 s) with no jump
LOOP_W, LOOP_H = 2600, 300
UNITS = 600.0            # the loop shows the water from the horizon down to this many stage units under it
FAR = 0.14               # the top part of the loop (far away, near the horizon): no waves drawn, the water lies calm

_loop = None             # (folder, number of pictures) in this render process
_frames = {}             # the last pictures used: {index: grey picture}


def _folder(frames_dir):
    """App_Data/cache/water/<stamp of the code that makes it> - or None outside the studio's folders"""
    try:
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(frames_dir)))) if frames_dir else ""
        if not root or os.path.basename(root).lower() != "app_data":
            return None
        here = os.path.dirname(os.path.abspath(__file__))
        stamp = 0
        for f in (script(), os.path.join(here, "water.py")):
            stamp = (stamp * 31 + os.path.getsize(f) + int(os.path.getmtime(f))) % 1000000007
        return os.path.join(root, "cache", "water", "loop-%d" % stamp)
    except OSError:
        return None


def script():
    here = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(os.path.dirname(here), "BlenderScripts", "water3d.py")


def ready(folder):
    return bool(folder) and os.path.exists(os.path.join(folder, "loop_%03d.png" % (RAW - FADE - 1)))


def ensure(frames_dir, blender, log=None):
    """the loop's folder - making the loop first if it is not there yet (once; about three minutes). None: no moving
    water (no Blender, or it failed) - the painted water stays still."""
    folder = _folder(frames_dir)
    if not folder:
        return None
    if ready(folder):
        return folder
    if not blender or not os.path.exists(blender) or not os.path.exists(script()):
        return None
    tmp = "%s.%d.tmp" % (folder, os.getpid())
    try:
        if log:
            log("Moving water: Blender is making the wave movement (once - kept for every later video)")
        r = subprocess.run([blender, "-b", "--factory-startup", "-P", script(), "--", tmp, str(RAW), str(LOOP_W), str(LOOP_H)],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=1800)
        if r.returncode != 0 or not os.path.exists(os.path.join(tmp, "raw_%03d.png" % (RAW - 1))):
            raise RuntimeError("Blender did not finish (%s)" % (r.stdout or b"")[-300:].decode("utf-8", "replace").strip())
        raw = []
        for i in range(RAW):
            im = Image.open(os.path.join(tmp, "raw_%03d.png" % i)).convert("L")
            im.load()
            raw.append(im)
        # the greys spread evenly from dark to light (measured on the first picture, below the far part), so "the
        # lightest fifth" means the same in every picture whatever Blender's brightness was
        hist = raw[0].crop((0, int(LOOP_H * FAR), LOOP_W, LOOP_H)).histogram()
        total, run, lut = float(sum(hist)), 0, []
        for v in range(256):
            run += hist[v]
            lut.append(int(round(255 * run / total)))
        raw = [im.point(lut) for im in raw]
        n = RAW - FADE
        for i in range(n):
            im = raw[i]
            if i < FADE:                       # the loop's first pictures are mixed with the ones after its end
                im = Image.blend(raw[n + i], im, i / float(FADE))
            im.save(os.path.join(tmp, "loop_%03d.png" % i), compress_level=6)
        for i in range(RAW):
            os.remove(os.path.join(tmp, "raw_%03d.png" % i))
        if not ready(folder):                  # (another video may have made it meanwhile)
            if os.path.isdir(folder):
                shutil.rmtree(folder, ignore_errors=True)
            os.replace(tmp, folder)
        if log:
            log("Moving water: wave movement ready (%d pictures, a %d-second loop)" % (n, n // FPS))
        return folder if ready(folder) else None
    except Exception as e:
        if log:
            log("Moving water could not be made (%s) - the painted water stays still" % e)
        return None
    finally:
        if os.path.isdir(tmp):
            shutil.rmtree(tmp, ignore_errors=True)


def use(folder):
    """switch the moving water on for this render process"""
    global _loop
    _loop = (folder, RAW - FADE) if ready(folder) else None
    _frames.clear()
    return _loop is not None


def _frame(i):
    im = _frames.get(i)
    if im is None:
        im = Image.open(os.path.join(_loop[0], "loop_%03d.png" % i)).convert("L")
        im.load()
        if len(_frames) >= 3:
            _frames.pop(next(iter(_frames)))
        _frames[i] = im
    return im


def _ramp(lo, hi, top):
    """0 below lo, rising to `top` at hi (a short slope: a clean brush edge, not a staircase)"""
    return [0 if v <= lo else top if v >= hi else int(top * (v - lo) / float(hi - lo)) for v in range(256)]


def mask_of(back, snap, y0, y1):
    """where the painted water is still to be seen: the part of the finished place that has not changed since the
    water was painted (a boat, the shore, reeds, objects painted later cover it)"""
    box = (0, y0, back.width, y1)
    diff = ImageChops.difference(back.crop(box).convert("RGB"), snap.crop(box).convert("RGB")).convert("L")
    return diff.point(lambda v: 255 if v < 5 else 0).filter(ImageFilter.GaussianBlur(1.6))


def _river(bg, t):
    """🏞 a river FLOWS - it does not roll toward the viewer like the sea. (2026-11-21, the user: the river looked like
    "a waterfall in the ground": the sea's swell, seen from the shore, slid its crests down the picture.) Here short
    ripple strokes drift sideways downstream - slow and thin far away near the far bank, longer and quicker in front -
    and each one glints and fades in its own rhythm. Drawn by the studio itself: no Blender needed."""
    import math
    import random
    from PIL import ImageDraw
    w, mask, back = bg["water"], bg["water_mask"], bg["back"]
    i = int(t * FPS)
    if bg.get("_water_i") == i:
        return False
    y0, y1 = int(w["y0"]), int(w["y1"])
    size = (back.width, max(1, y1 - y0))
    if "_water_base" not in bg:
        bg["_water_base"] = back.crop((0, y0, back.width, y1)).convert("RGB")
        bg["_water_keep"] = mask.resize(size)
        rnd = random.Random(7)
        k = size[0] / 1920.0
        n = max(60, min(420, int(size[0] * size[1] / 5200)))
        strokes = []
        for _ in range(n):
            u = rnd.random() ** 0.7                     # 0 = far (top of the water), 1 = near
            strokes.append((rnd.uniform(0, size[0]), u * (size[1] - 4) + 2, (10 + 80 * u) * k, max(1, int(round((1 + 2.4 * u) * k))),
                            (5 + 34 * u) * k, rnd.random(), 0.25 + 0.35 * rnd.random()))
        bg["_river"] = strokes
    hi = Image.new("L", size, 0)
    lo = Image.new("L", size, 0)
    dh, dl = ImageDraw.Draw(hi), ImageDraw.Draw(lo)
    strength = float(w.get("k", 1.0))
    for x0, y, ln, th, speed, phase, rate in bg["_river"]:
        x = (x0 + speed * t) % (size[0] + ln) - ln
        glint = 0.5 + 0.5 * math.sin(2 * math.pi * (t * rate + phase))
        a = int(170 * glint * strength)
        if a < 12:
            continue
        dh.line([(x, y), (x + ln, y)], fill=a, width=th)
        dl.line([(x + ln * 0.15, y + th + 1), (x + ln * 0.9, y + th + 1)], fill=int(a * 0.55), width=th)
    keep = bg["_water_keep"]
    strip = bg["_water_base"].copy()
    strip.paste(tuple(w["lo"]), mask=ImageChops.multiply(lo, keep))
    strip.paste(tuple(w["hi"]), mask=ImageChops.multiply(hi, keep))
    back.paste(strip, (0, y0))
    mir = bg.get("back_mirror")
    if mir is not None:
        mir.paste(strip.transpose(Image.FLIP_LEFT_RIGHT), (0, y0))
    bg["_water_i"] = i
    return True


def apply(bg, t):
    """lay the waves of moment t into the place's painted water (bg: what scenery.paint returned). True: changed."""
    w = bg.get("water")
    mask = bg.get("water_mask")
    if w and mask is not None and w.get("kind") == "river":
        return _river(bg, t)
    if _loop is None or not w or mask is None:
        return False
    i = int(t * FPS) % _loop[1]
    if bg.get("_water_i") == i:
        return False
    back = bg["back"]
    y0, y1 = int(w["y0"]), int(w["y1"])
    size = (back.width, y1 - y0)
    if "_water_base" not in bg:
        bg["_water_base"] = back.crop((0, y0, back.width, y1)).convert("RGB")
        # far away the water lies calm; the waves come in gently below that
        r0, r1 = w["a"] / UNITS * LOOP_H, w["b"] / UNITS * LOOP_H
        fade = Image.linear_gradient("L").resize((8, LOOP_H)).point(_ramp(int(255 * FAR), int(255 * FAR * 2.6), 255))
        fade = fade.resize(size, Image.BILINEAR, box=(0, r0, 8, r1))
        bg["_water_keep"] = ImageChops.multiply(mask.resize(size), fade)
        bg["_water_rows"] = (r0, r1)
    r0, r1 = bg["_water_rows"]
    wave = _frame(i).resize(size, Image.BILINEAR, box=(0, r0, LOOP_W, r1))
    keep = bg["_water_keep"]
    k = float(w.get("k", 1.0))
    strip = bg["_water_base"].copy()
    # the wave's shaded side first, then its lit crest (two flat tones, like brush strokes)
    dark = _ramp(255 - 52, 255 - 30, int(110 * k))[::-1]          # (the darkest part of the greys)
    strip.paste(tuple(w["lo"]), mask=ImageChops.multiply(wave.point(dark), keep))
    strip.paste(tuple(w["hi"]), mask=ImageChops.multiply(wave.point(_ramp(196, 216, int(165 * k))), keep))
    back.paste(strip, (0, y0))
    mir = bg.get("back_mirror")
    if mir is not None:
        mir.paste(strip.transpose(Image.FLIP_LEFT_RIGHT), (0, y0))
    bg["_water_i"] = i
    return True

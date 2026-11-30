"""
Animated Video Studio - photo analysis for "make the character from a photo".

    python analyze_photo.py <photo> <output folder>

Finds out what the photo shows (just a face, head + shoulders, half body, three-quarter or whole body, how
many people, or no person at all) and reads from it what the character maker needs:

  * skin colour (from the cheeks), hair colour + length (grey/white hair -> elderly), beard / mustache
  * clothes: top colour, bottom colour and the kind of garment (long one-piece like a saree / robe,
    top + trousers, top + shorts, top + long skirt / dhoti)
  * build (slim / normal / heavy) and child / adult (head-to-body ratio, whole-body photos only)
  * face_round.png: the face cut into the oval the cartoon styles use (mouth on the talking line)
  * face_tex.png + eye / mouth positions: the face texture that the "Realistic people" renderer projects
    onto the 3D head

Writes analysis.json into the output folder. The detection uses MediaPipe (pose + segmentation + face mesh,
installed by the website into App_Data/pylibs). Without MediaPipe it still returns the main colours ("basic").
Man / woman is not guessed from the photo: the type chosen in the character maker (or the note) decides.
"""
import json
import math
import os
import sys

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

MAX_SIDE = 1600
ROUND_W, ROUND_H = 430, 512
MOUTH_LINE = 0.34  # must match MOUTH_LINE in app.js and PHOTO_SPLIT in make_cartoon.py
TEX = 1024


# ----------------------------------------------------------------------------- colour helpers
def hexc(rgb):
    return "#%02x%02x%02x" % tuple(int(max(0, min(255, round(c)))) for c in rgb[:3])


def dist(a, b):
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a[:3], b[:3])))


def lum(c):
    return (0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]) / 255.0


def sat(c):
    mx, mn = max(c[:3]), min(c[:3])
    return 0.0 if mx == 0 else (mx - mn) / mx


def median_rgb(pixels):
    if not pixels:
        return None
    out = []
    for ch in range(3):
        v = sorted(p[ch] for p in pixels)
        out.append(v[len(v) // 2])
    return tuple(out)


def dominant(pixels, avoid=(), avoid_dist=48):
    """main colour of a set of pixels (median-cut clusters), skipping clusters close to `avoid` colours"""
    if len(pixels) < 30:
        return None
    im = Image.new("RGB", (len(pixels), 1))
    im.putdata(pixels)
    try:
        q = im.quantize(colors=5, method=Image.Quantize.MEDIANCUT)
    except AttributeError:  # old Pillow
        q = im.quantize(colors=5, method=0)
    pal = q.getpalette()
    counts = sorted(q.getcolors() or [], reverse=True)
    fallback = None
    for n, idx in counts:
        col = tuple(pal[idx * 3:idx * 3 + 3])
        if fallback is None:
            fallback = col
        if n < len(pixels) * 0.08:
            continue
        if any(a is not None and dist(col, a) < avoid_dist for a in avoid):
            continue
        return col
    return fallback


def pixels_of(im):
    """all pixels of an image as a list (Pillow 12+ renamed getdata)"""
    f = getattr(im, "get_flattened_data", None)
    return list(f()) if f else list(im.getdata())


def region_pixels(img, polygon, mask=None, max_side=110):
    """pixels inside a polygon (and inside the person mask), from a downscaled copy for speed"""
    xs = [p[0] for p in polygon]
    ys = [p[1] for p in polygon]
    x0, y0 = max(0, int(min(xs))), max(0, int(min(ys)))
    x1, y1 = min(img.width, int(max(xs)) + 1), min(img.height, int(max(ys)) + 1)
    if x1 - x0 < 3 or y1 - y0 < 3:
        return []
    k = min(1.0, max_side / float(max(x1 - x0, y1 - y0)))
    w, h = max(1, int((x1 - x0) * k)), max(1, int((y1 - y0) * k))
    part = img.crop((x0, y0, x1, y1)).resize((w, h), Image.BILINEAR)
    poly = Image.new("L", (w, h), 0)
    ImageDraw.Draw(poly).polygon([((x - x0) * k, (y - y0) * k) for x, y in polygon], fill=255)
    if mask is not None:
        m = mask.crop((x0, y0, x1, y1)).resize((w, h), Image.BILINEAR)
        poly = ImageChops.multiply(poly, m)
    px = pixels_of(part)
    pm = pixels_of(poly)
    return [px[i] for i in range(len(pm)) if pm[i] > 140]


def patch(img, x, y, r):
    box = (int(x - r), int(y - r), int(x + r) + 1, int(y + r) + 1)
    box = (max(0, box[0]), max(0, box[1]), min(img.width, box[2]), min(img.height, box[3]))
    if box[2] - box[0] < 2 or box[3] - box[1] < 2:
        return []
    return pixels_of(img.crop(box))


def mask_at(mask, x, y):
    if mask is None or not (0 <= x < mask.width and 0 <= y < mask.height):
        return 0
    return mask.getpixel((int(x), int(y)))


# ----------------------------------------------------------------------------- detection (MediaPipe)
def detect(img):
    """-> dict(pose={index: (x, y, visibility)}, mask=L image or None, faces=[{index: (x, y)}], people=int)"""
    import numpy as np  # comes with mediapipe
    import mediapipe as mp

    if not hasattr(mp, "solutions"):
        raise ImportError("this MediaPipe version has no 'solutions' API")
    arr = np.asarray(img)
    W, H = img.size
    out = {"pose": {}, "mask": None, "faces": [], "people": 0}
    with mp.solutions.pose.Pose(static_image_mode=True, model_complexity=2, enable_segmentation=True,
                                min_detection_confidence=0.45) as pose:
        r = pose.process(arr)
        if r.pose_landmarks:
            for i, lm in enumerate(r.pose_landmarks.landmark):
                out["pose"][i] = (lm.x * W, lm.y * H, lm.visibility)
            if r.segmentation_mask is not None:
                m = (np.clip(r.segmentation_mask, 0.0, 1.0) * 255).astype("uint8")
                out["mask"] = Image.fromarray(m, "L")
    if out["mask"] is None:
        with mp.solutions.selfie_segmentation.SelfieSegmentation(model_selection=0) as seg:
            r = seg.process(arr)
            if r.segmentation_mask is not None:
                m = (np.clip(r.segmentation_mask, 0.0, 1.0) * 255).astype("uint8")
                mm = Image.fromarray(m, "L")
                if sum(1 for v in pixels_of(mm.resize((64, 64))) if v > 128) > 64 * 64 * 0.04:
                    out["mask"] = mm
    with mp.solutions.face_mesh.FaceMesh(static_image_mode=True, max_num_faces=6, refine_landmarks=True,
                                         min_detection_confidence=0.45) as fm:
        r = fm.process(arr)
        for f in r.multi_face_landmarks or []:
            out["faces"].append({i: (lm.x * W, lm.y * H) for i, lm in enumerate(f.landmark)})
    with mp.solutions.face_detection.FaceDetection(model_selection=1, min_detection_confidence=0.5) as fd:
        r = fd.process(arr)
        n_det = len(r.detections or [])
    out["people"] = max(n_det, len(out["faces"]), 1 if out["pose"] else 0)
    return out


# ----------------------------------------------------------------------------- face crops
def affine_crop(img, center_in, ux, scale, size, center_out):
    """output pixel (x, y) -> input: center_in + ((x-cx)*ux + (y-cy)*uy) / scale   (uy = ux turned 90 deg)"""
    uy = (-ux[1], ux[0])
    a, b = ux[0] / scale, uy[0] / scale
    d, e = ux[1] / scale, uy[1] / scale
    c = center_in[0] - (center_out[0] * a + center_out[1] * b)
    f = center_in[1] - (center_out[0] * d + center_out[1] * e)
    return img.transform(size, Image.AFFINE, (a, b, c, d, e, f), resample=Image.BICUBIC)


def to_out(p, center_in, ux, scale, center_out):
    uy = (-ux[1], ux[0])
    dx, dy = p[0] - center_in[0], p[1] - center_in[1]
    return (center_out[0] + scale * (dx * ux[0] + dy * ux[1]), center_out[1] + scale * (dx * uy[0] + dy * uy[1]))


def mid(a, b):
    return ((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0)


def face_geometry(f):
    """eye centres (person's left / right), mouth, forehead, chin, sides from MediaPipe face-mesh points"""
    eye_r = mid(f[33], f[133]) if 468 not in f else f[468]   # person's right eye = image left
    eye_l = mid(f[362], f[263]) if 473 not in f else f[473]
    if eye_l[0] < eye_r[0]:  # mirrored selfie etc.: keep "left" on the image right
        eye_l, eye_r = eye_r, eye_l
    mouth = mid(f[13], f[14])
    g = {"eyeL": eye_l, "eyeR": eye_r, "mouth": mouth, "top": f[10], "chin": f[152],
         "sideR": f[234], "sideL": f[454], "cheekR": f[50], "cheekL": f[280],
         "upperLip": f[0], "lipBottom": f[17], "noseTip": f[1]}
    ex, ey = eye_l[0] - eye_r[0], eye_l[1] - eye_r[1]
    n = math.hypot(ex, ey) or 1.0
    g["ux"] = (ex / n, ey / n)
    g["eyeDist"] = n
    uy = (-g["ux"][1], g["ux"][0])
    g["faceLen"] = max(1.0, (f[152][0] - f[10][0]) * uy[0] + (f[152][1] - f[10][1]) * uy[1])
    g["faceWidth"] = math.hypot(f[454][0] - f[234][0], f[454][1] - f[234][1])
    return g


def make_face_round(img, g, path):
    # the mouth sits on the talking line, the face (forehead -> chin) fills ~80% of the oval height
    scale = 0.80 * ROUND_H / g["faceLen"]
    out = affine_crop(img, g["mouth"], g["ux"], scale, (ROUND_W, ROUND_H), (ROUND_W / 2.0, ROUND_H * (1 - MOUTH_LINE)))
    alpha = Image.new("L", (ROUND_W, ROUND_H), 0)
    ImageDraw.Draw(alpha).ellipse((0, 0, ROUND_W - 1, ROUND_H - 1), fill=255)
    alpha = alpha.filter(ImageFilter.GaussianBlur(1.2))
    out = out.convert("RGBA")
    out.putalpha(alpha)
    out.save(path, "PNG", optimize=True)


def make_face_tex(img, g, path):
    # square texture: face in the middle half, level eyes; the 3D renderer aligns the eyes + mouth
    center = mid(mid(g["eyeL"], g["eyeR"]), g["mouth"])
    scale = 0.5 * TEX / g["faceLen"]
    c_out = (TEX / 2.0, TEX / 2.0)
    out = affine_crop(img, center, g["ux"], scale, (TEX, TEX), c_out)
    out.convert("RGB").save(path, "PNG", optimize=True)
    uv = {}
    for k in ("eyeL", "eyeR", "mouth", "top", "chin"):
        x, y = to_out(g[k], center, g["ux"], scale, c_out)
        uv[k] = [round(x / TEX, 5), round(y / TEX, 5)]  # y from the top of the image
    return uv


# ----------------------------------------------------------------------------- analysis
def visible(pose, i, W, H, vmin=0.5):
    p = pose.get(i)
    return p is not None and p[2] >= vmin and -0.02 * W <= p[0] <= 1.02 * W and -0.02 * H <= p[1] <= 1.02 * H


ASSUME_FULL = False   # --assume-full: the picture is known to show a whole figure (video import)


def outline_mask(img):
    """figure mask without segmentation: everything that differs from the colours along the picture's border"""
    small = img.resize((max(1, img.width // 2), max(1, img.height // 2)))
    w, h = small.size
    px = small.load()
    border = [px[x, 0] for x in range(0, w, 4)] + [px[0, y] for y in range(0, h, 4)] + [px[w - 1, y] for y in range(0, h, 4)]
    border += [px[x, h - 1] for x in range(0, w, 4)]
    # a few typical background colours (sky, ground ...)
    q = Image.new("RGB", (len(border), 1))
    q.putdata(border)
    pal = q.quantize(colors=4).convert("RGB")
    bg = list({c for c in pixels_of(pal)})
    m = Image.new("L", (w, h), 0)
    mp_ = m.load()
    for y in range(h):
        for x in range(w):
            c = px[x, y]
            if min(dist(c, b) for b in bg) > 42:
                mp_[x, y] = 255
    m = m.filter(ImageFilter.MedianFilter(5)).resize(img.size)
    return m


def figure_mask(img, seg, g):
    """the whole drawn figure: the outline mask, only the part connected to the face / the body below it,
    together with what the person segmentation found (on drawings it often covers only the face)"""
    o = outline_mask(img).point(lambda v: 255 if v > 128 else 0)
    w, h = o.size
    k = 3
    small = o.resize((max(1, w // k), max(1, h // k)), Image.NEAREST)
    chin = g["chin"]
    fl = g["faceLen"]
    seeds = [(chin[0], chin[1] - 0.4 * fl), (chin[0], chin[1] + 0.5 * fl), (chin[0], chin[1] + 1.2 * fl)]
    for sx, sy in seeds:
        p = (int(sx / k), int(sy / k))
        if 0 <= p[0] < small.width and 0 <= p[1] < small.height and small.getpixel(p) == 255:
            ImageDraw.floodfill(small, p, 128)
    keep = small.point(lambda v: 255 if v == 128 else 0).resize((w, h), Image.NEAREST).filter(ImageFilter.MaxFilter(3))
    if seg is not None:
        keep = ImageChops.lighter(keep, seg.point(lambda v: 255 if v > 128 else 0))
    return keep.filter(ImageFilter.GaussianBlur(1.0))


def _runs(mask, y, x0, x1):
    """[(start, end)] of the figure's pixels on row y"""
    out, x, px = [], int(x0), mask.load()
    y = int(y)
    while x < x1:
        if px[x, y] > 128:
            s = x
            while x < x1 and px[x, y] > 128:
                x += 1
            out.append((s, x - 1))
        x += 1
    return out


def drawn_limbs(img, mask, bb, chin_y, foot, body):
    """A drawn cartoon figure (ink outlines): its arms usually hang against the body, with an ink line between
    arm and body. On every row from the shoulders down the first ink line inside the outline is found on each
    side; where it keeps the same distance from the outline over many rows, that strip is the arm.
    Legs: the rows where the outline splits in two. Returns {"L"/"R": arm (top_y, bottom_y, inner_offset) in
    image-left / image-right, "legs": [(y, left_run, right_run)]} – only what was found."""
    rgb = img.convert("RGB").load()
    x0, x1 = int(bb[0]), int(bb[2])

    def dark(x, y):
        r, g_, b = rgb[x, y]
        return 0.299 * r + 0.587 * g_ + 0.114 * b < 70

    found = {"legs": []}
    y_from, y_to = int(chin_y + 0.05 * body), int(chin_y + 0.70 * body)
    rows = {"L": [], "R": []}
    for y in range(max(0, y_from), min(img.height, y_to), 2):
        runs = _runs(mask, y, x0, x1)
        if not runs:
            continue
        lo, hi = runs[0][0], runs[-1][1]
        width = hi - lo
        if width < 12:
            continue
        for side, start, step in (("L", lo, 1), ("R", hi, -1)):
            # step over the figure's own outline: first its soft (blurred, lighter) outer edge, then the dark ink
            x, n = start, 0
            while 0 <= x < img.width and not dark(x, y) and n < 6:
                x += step
                n += 1
            if not (0 <= x < img.width) or not dark(x, y):
                continue   # no ink outline at this side of the row
            while 0 <= x < img.width and dark(x, y) and n < 14:
                x += step
                n += 1
            limit = int(0.40 * width)
            off = None
            for s in range(n + 2, limit):
                xx = start + step * s
                if not (0 <= xx < img.width) or mask.getpixel((xx, y)) <= 128:
                    break
                if dark(xx, y):
                    off = s
                    break
            if off is not None:
                rows[side].append((y, off))
    if os.environ.get("STUDIO_DEBUG_LIMBS"):
        print("LIMBS rows y %d..%d body %.0f" % (y_from, y_to, body))
        for side in ("L", "R"):
            print("LIMBS", side, rows[side][:60])
    for side in ("L", "R"):
        rs = rows[side]
        if len(rs) < 8:
            continue
        offs = sorted(o for _, o in rs)
        med = offs[len(offs) // 2]
        good = [(y, o) for y, o in rs if abs(o - med) <= max(3, 0.18 * med)]
        if len(good) < 8 or med < 4:
            continue
        # the longest run of rows (allowing small gaps) with that offset = the arm
        best, cur = [], [good[0]]
        for a, b_ in zip(good, good[1:]):
            if b_[0] - a[0] <= 10:
                cur.append(b_)
            else:
                best, cur = (cur if len(cur) > len(best) else best), [b_]
        best = cur if len(cur) > len(best) else best
        if best[-1][0] - best[0][0] < 0.12 * body:
            continue
        found[side] = (best[0][0], best[-1][0], med)
    # legs: two separate runs in the lower part of the figure
    for y in range(int(chin_y + 0.55 * body), int(foot), 3):
        runs = [r for r in _runs(mask, y, x0, x1) if r[1] - r[0] > 3]
        if len(runs) == 2:
            found["legs"].append((y, runs[0], runs[1]))
    # real legs, not just two feet under a long dress: the split must cover a good part of the leg length
    if found["legs"] and found["legs"][-1][0] - found["legs"][0][0] < 0.12 * body:
        found["legs"] = []
    return found


def estimate_pose(mask, g, W, H, img=None):
    """MediaPipe-style pose landmarks {index: (x, y, vis)} for a standing figure, from its face + outline"""
    bb = mask.point(lambda v: 255 if v > 128 else 0).getbbox()
    if not bb:
        return None
    chin = g["chin"]
    foot = bb[3] - 1
    body = foot - chin[1]
    if body < 1.2 * g["faceLen"]:   # no body below the face (cartoon heads can be as tall as the body)
        return None
    cx = chin[0]

    def width_at(y):
        y = int(max(0, min(H - 1, y)))
        xs = [x for x in range(int(bb[0]), int(bb[2])) if mask.getpixel((x, y)) > 128]
        if not xs:
            return cx, cx
        return min(xs), max(xs)

    sy = chin[1] + 0.13 * body
    hy = chin[1] + 0.52 * body
    ky = chin[1] + 0.76 * body
    ay = foot - 0.05 * body
    l0, l1 = width_at(sy)
    h0, h1 = width_at(hy)
    if l1 > l0:
        cx = (l0 + l1) / 2.0   # the body's middle (face points are less exact on drawings)
    sw = max(g["faceWidth"] * 0.8, (l1 - l0) * 0.36)
    hw = max(g["faceWidth"] * 0.45, min(sw * 0.8, (h1 - h0) * 0.24))
    v = 0.9
    # image left = the person's right side (MediaPipe: 12 / 14 / 16 / 24 / 26 / 28 are the right side)
    p = {
        11: (cx + sw, sy, v), 12: (cx - sw, sy, v),
        13: (cx + sw * 1.05, chin[1] + 0.33 * body, v), 14: (cx - sw * 1.05, chin[1] + 0.33 * body, v),
        15: (cx + sw * 1.0, chin[1] + 0.52 * body, v), 16: (cx - sw * 1.0, chin[1] + 0.52 * body, v),
        23: (cx + hw, hy, v), 24: (cx - hw, hy, v),
        25: (cx + hw, ky, v), 26: (cx - hw, ky, v),
        27: (cx + hw, ay, v), 28: (cx - hw, ay, v),
    }
    hand_drop = 0.06 * body
    # drawn figures: the real arm strips and legs from the ink lines / outline (so arms and knees can move)
    p["_drawn"] = {}
    if img is not None:
        try:
            lim = drawn_limbs(img, mask, bb, chin[1], foot, body)
        except Exception:
            lim = {"legs": []}
        # image-left strip = the person's right arm (12 / 14 / 16), image-right = the left arm (11 / 13 / 15)
        for side, (ish, iel, iwr) in (("L", (12, 14, 16)), ("R", (11, 13, 15))):
            if side not in lim:
                continue
            y_top, y_bot, off = lim[side]
            half = off / 2.0
            def strip_x(y):
                runs = _runs(mask, y, bb[0], bb[2])
                if not runs:
                    return None
                return runs[0][0] + half if side == "L" else runs[-1][1] - half
            ys = y_top - 0.6 * off               # the shoulder joint sits a little above the strip's top
            xs = strip_x(max(y_top, ys)) or p[ish][0]
            ye = (y_top + y_bot) / 2.0
            xw_y = y_bot - 0.9 * off              # wrist: about a hand above the strip's end
            p[ish] = (xs, ys, v)
            p[iel] = (strip_x(ye) or xs, ye, v)
            p[iwr] = (strip_x(xw_y) or xs, xw_y, v)
            p["_drawn"]["arm" + side] = off
        hand_drop = None
        legs = lim.get("legs") or []
        if len(legs) >= 3:
            y_split = legs[0][0]
            mid_leg = legs[len(legs) // 2]
            last = legs[-1]
            cxL = lambda r: (r[0] + r[1]) / 2.0
            # image-left leg = the person's right leg (24 / 26 / 28)
            p[24] = (cxL(legs[0][1]), min(hy, y_split - 0.08 * body), v)
            p[23] = (cxL(legs[0][2]), min(hy, y_split - 0.08 * body), v)
            p[26] = (cxL(mid_leg[1]), mid_leg[0], v)
            p[25] = (cxL(mid_leg[2]), mid_leg[0], v)
            p[28] = (cxL(last[1]), last[0] - 0.02 * body, v)
            p[27] = (cxL(last[2]), last[0] - 0.02 * body, v)
            p["_drawn"]["legs"] = True
    for (a, b_, c, d) in ((15, 17, 19, 21), (16, 18, 20, 22)):
        x, y, _ = p[a]
        drop = hand_drop if hand_drop is not None else 0.9 * p["_drawn"].get("arm" + ("R" if a == 15 else "L"), 0.06 * body)
        for k in (b_, c, d):
            p[k] = (x, y + drop, v)
    for (a, heel, toe) in ((27, 29, 31), (28, 30, 32)):
        x, y, _ = p[a]
        p[heel] = (x, y + 0.03 * body, v)
        p[toe] = (x, foot, v)
    p[0] = (g["noseTip"][0], g["noseTip"][1], v)
    return p


def analyse(img, det, outdir):
    W, H = img.size
    pose, mask, faces = det.get("pose") or {}, det.get("mask"), det.get("faces") or []
    res = {"mode": "ml", "kind": "none", "people": det.get("people", 0), "notes": [], "found": []}

    # ---- what does the photo show?
    if visible(pose, 27, W, H) or visible(pose, 28, W, H):
        kind = "full_body"
    elif visible(pose, 25, W, H) or visible(pose, 26, W, H):
        kind = "three_quarter"
    elif visible(pose, 23, W, H) and visible(pose, 24, W, H):
        kind = "half_body"
    elif visible(pose, 11, W, H) and visible(pose, 12, W, H):
        kind = "head_shoulders"
    elif faces:
        kind = "face"
    else:
        kind = "none"
    res["kind"] = kind
    if kind == "none":
        res["notes"].append("No person was found in this picture. If it is an animal or an object, choose the "
                            "Type yourself – only the main colours were taken from the picture.")
        basic_colours(img, res)
        return res
    if res["people"] > 1:
        res["notes"].append("%d people are in the photo – the biggest face / the person in front is used." % res["people"])

    # ---- face
    skin = None
    g = None
    if faces:
        f = max(faces, key=lambda ff: abs(ff[454][0] - ff[234][0]))
        g = face_geometry(f)
        if g["faceWidth"] < 24:
            res["notes"].append("The face is very small in this photo – a closer photo gives a better face.")
        r = max(2.0, g["eyeDist"] * 0.12)
        px = patch(img, *g["cheekL"], r) + patch(img, *g["cheekR"], r) + patch(img, *mid(g["noseTip"], mid(g["eyeL"], g["eyeR"])), r * 0.7)
        skin = median_rgb(px)
        if skin is not None:
            res["skin"] = hexc(skin)
            res["found"].append("skin colour")
        make_face_round(img, g, os.path.join(outdir, "face_round.png"))
        res["faceRound"] = "face_round.png"
        res["tex"] = make_face_tex(img, g, os.path.join(outdir, "face_tex.png"))
        res["faceTex"] = "face_tex.png"
        res["found"].append("face")
        # beard / mustache: clearly darker than the cheeks below the mouth / above the upper lip
        if skin is not None:
            chin_px = patch(img, *mid(g["lipBottom"], g["chin"]), r)
            lip_px = patch(img, *mid(g["upperLip"], g["noseTip"]), r * 0.6)
            sl = lum(skin)
            chin_c, lip_c = median_rgb(chin_px), median_rgb(lip_px)
            if chin_c is not None and lum(chin_c) < sl * 0.62 and dist(chin_c, skin) > 45:
                res["beard"] = True
                res["found"].append("beard")
            if lip_c is not None and lum(lip_c) < sl * 0.62 and dist(lip_c, skin) > 45:
                res["mustache"] = True
                res["found"].append("mustache")
        # face shape helps the build guess
        res["faceRatio"] = round(g["faceWidth"] / g["faceLen"], 3)
    else:
        res["notes"].append("The face could not be read (turned away, covered or too small) – colours and body "
                            "were still taken.")

    # ---- hair: person pixels above the forehead that are not skin
    if g is not None:
        uy = (-g["ux"][1], g["ux"][0])
        top = g["top"]
        fl = g["faceLen"]
        half = g["faceWidth"] * 0.45
        poly = []
        for s, t in ((-half, 0.0), (half, 0.0), (half * 1.1, -0.45 * fl), (-half * 1.1, -0.45 * fl)):
            poly.append((top[0] + s * g["ux"][0] + t * uy[0], top[1] + s * g["ux"][1] + t * uy[1]))
        hair_px = region_pixels(img, poly, mask)
        non_skin = [p for p in hair_px if skin is None or dist(p, skin) > 55]
        if len(hair_px) > 20 and len(non_skin) > len(hair_px) * 0.3:
            hc = median_rgb(non_skin)
            res["hairColor"] = hexc(hc)
            grey = lum(hc) > 0.55 and sat(hc) < 0.18
            res["hairGrey"] = grey
            res["found"].append("hair colour" + (" (grey / white)" if grey else ""))
            # long hair: hair-coloured person pixels beside the neck below the chin
            chin = g["chin"]
            side_px = []
            for side in (-1, 1):
                x0 = chin[0] + side * g["faceWidth"] * 0.55
                x1 = chin[0] + side * g["faceWidth"] * 0.95
                y0, y1 = chin[1], chin[1] + fl * 0.6
                side_px += region_pixels(img, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], mask)
            near = [p for p in side_px if dist(p, hc) < 50]
            res["hairLength"] = "long" if side_px and len(near) > len(side_px) * 0.35 else "short"
        elif len(hair_px) > 20:
            res["hairLength"] = "none"
            res["found"].append("bald / very short hair")

    # ---- cartoon whole-body figures (big head, short body): MediaPipe Pose is made for real proportions and
    # often finds only the face. When the caller knows the picture shows the whole figure (--assume-full, the
    # video import), the joints are estimated from the face and the figure's outline.
    if ASSUME_FULL and kind != "full_body" and g is not None:
        est_mask = figure_mask(img, mask, g)
        est = estimate_pose(est_mask, g, W, H, img)
        if est is not None:
            drawn = est.pop("_drawn", {})
            pose, mask, kind = est, est_mask, "full_body"
            res["kind"] = kind
            res["estimatedJoints"] = True
            if drawn:
                res["drawnLimbs"] = sorted(drawn)   # armL / armR / legs found from the drawing's ink lines
                if drawn.get("legs"):
                    res["drawnLegsApart"] = True
            res["notes"] = [n for n in res["notes"] if "whole body" not in n]

    # ---- clothes
    def P(i):
        return pose[i][0], pose[i][1]

    top_c = bottom_c = None
    sw = 0.0  # shoulder width in pixels (0 = shoulders not visible)
    if visible(pose, 11, W, H, 0.4) and visible(pose, 12, W, H, 0.4):
        ls, rs = P(11), P(12)
        if visible(pose, 23, W, H, 0.3) and visible(pose, 24, W, H, 0.3):
            lh, rh = P(23), P(24)
        else:  # only the chest is in the photo
            down = math.hypot(ls[0] - rs[0], ls[1] - rs[1]) * 0.8
            lh, rh = (ls[0], min(H - 1, ls[1] + down)), (rs[0], min(H - 1, rs[1] + down))
        shrink = 0.18
        cx, cy = (ls[0] + rs[0] + lh[0] + rh[0]) / 4.0, (ls[1] + rs[1] + lh[1] + rh[1]) / 4.0
        torso = [(cx + (x - cx) * (1 - shrink), cy + (y - cy) * (1 - shrink)) for x, y in (ls, rs, rh, lh)]
        # leave out the neck / chin area at the top of the torso
        tp = region_pixels(img, torso, mask)
        top_c = dominant(tp, avoid=(skin,))
        if top_c is not None:
            res["top"] = hexc(top_c)
            res["found"].append("top colour")
        # build: width of the body at the waist (without the arms) vs the shoulders
        sw = math.hypot(ls[0] - rs[0], ls[1] - rs[1])
        wy = (ls[1] + rs[1] + lh[1] + rh[1]) / 4.0 + abs(lh[1] - ls[1]) * 0.15
        wx = (ls[0] + rs[0] + lh[0] + rh[0]) / 4.0
        if mask is not None and sw > 10:
            left = right = 0
            while wx - left > 0 and mask_at(mask, wx - left, wy) > 128 and left < sw * 2:
                left += 1
            while wx + right < W - 1 and mask_at(mask, wx + right, wy) > 128 and right < sw * 2:
                right += 1
            ratio = (left + right) / sw
            if ratio < 1.25:  # otherwise the arms touch the body and the width says nothing
                res["waistRatio"] = round(ratio, 3)

    if visible(pose, 23, W, H) and visible(pose, 24, W, H) and (visible(pose, 25, W, H) or visible(pose, 26, W, H)):
        lh, rh = P(23), P(24)
        lk = P(25) if visible(pose, 25, W, H) else P(26)
        rk = P(26) if visible(pose, 26, W, H) else P(25)
        legs = [lh, rh, rk, lk]
        cx = sum(p[0] for p in legs) / 4.0
        cy = sum(p[1] for p in legs) / 4.0
        legs = [(cx + (x - cx) * 0.8, cy + (y - cy) * 0.8) for x, y in legs]
        bp = region_pixels(img, legs, mask)
        bottom_c = dominant(bp, avoid=(skin,))
        if bottom_c is not None:
            res["bottom"] = hexc(bottom_c)
            res["found"].append("bottom colour")
        # garment kind
        knees_mid = mid(lk, rk)
        gap = mask_at(mask, *knees_mid) > 128 if mask is not None else None
        bare_shins = False
        if (visible(pose, 27, W, H) or visible(pose, 28, W, H)) and skin is not None:
            shin_px = []
            for k_i, a_i in ((25, 27), (26, 28)):
                if visible(pose, k_i, W, H) and visible(pose, a_i, W, H):
                    sx, sy = mid(P(k_i), P(a_i))
                    shin_px += patch(img, sx, sy, max(2.0, sw * 0.05) if sw > 0 else 4.0)
            sc = median_rgb(shin_px)
            bare_shins = sc is not None and dist(sc, skin) < 50
        same = top_c is not None and bottom_c is not None and dist(top_c, bottom_c) < 40
        if bare_shins:
            garment = "top_shorts"
        elif gap:  # legs not separated -> one long piece or a long skirt / dhoti / saree
            garment = "long_one_piece" if same else "top_long_skirt"
        else:
            garment = "top_trousers"
        if res.get("drawnLegsApart") and garment in ("long_one_piece", "top_long_skirt"):
            garment = "top_trousers"   # a drawn figure whose outline splits into two legs
        res["garment"] = garment
        res["found"].append({"top_shorts": "shorts / bare legs", "long_one_piece": "long one-piece dress",
                             "top_long_skirt": "long skirt / saree / dhoti",
                             "top_trousers": "trousers"}[garment])

    # ---- build + age
    fr = res.get("faceRatio")
    wr = res.get("waistRatio")
    build = "normal"
    # shoulder points sit on the joints, so a normal waist is ~0.8-0.95 of that distance
    if (wr is not None and wr > 1.08) or (fr is not None and fr > 1.0):
        build = "heavy"
    elif (wr is not None and wr < 0.72) and (fr is None or fr < 0.9):
        build = "slim"
    res["build"] = build
    age = "unknown"
    if kind == "full_body" and g is not None:
        ank = [P(i) for i in (27, 28) if visible(pose, i, W, H)]
        head_top_y = g["top"][1] - g["faceLen"] * 0.3
        body_h = sum(p[1] for p in ank) / len(ank) - head_top_y
        if body_h > 10:
            ratio = g["faceLen"] * 1.3 / body_h
            res["headRatio"] = round(ratio, 3)
            age = "child" if ratio > 0.16 else "adult"  # adults ~0.13-0.14, an 8-year-old ~0.165
    if res.get("hairGrey"):
        age = "elder"
    res["age"] = age

    # ---- whole body: the person cut out of the photo + joint points -> the 2D style animates the real person
    if kind == "full_body" and mask is not None and g is not None and all(visible(pose, i, W, H, 0.4) for i in (11, 12, 23, 24)):
        try:
            make_body_cut(img, pose, mask, f, g, res, outdir)
        except Exception as e:  # never lose the rest of the analysis
            res["notes"].append("The whole body could not be cut out (%s) – the face and colours are still used." % e)
    elif kind in ("half_body", "three_quarter", "head_shoulders", "face"):
        res["notes"].append("To use the person's own body and clothes, upload a photo that shows the whole body "
                            "(head to feet).")
    return res


BODY_MAX_H = 1400


def make_body_cut(img, pose, mask, f, g, res, outdir):
    """the person on a transparent background (cropped) + every joint and face point in its pixels"""
    hard = mask.point(lambda v: 0 if v < 70 else (255 if v > 185 else int((v - 70) * 255 / 115)))
    hard = hard.filter(ImageFilter.GaussianBlur(0.8))
    bb = hard.point(lambda v: 255 if v > 100 else 0).getbbox()
    if not bb:
        raise ValueError("empty person mask")
    W, H = img.size
    m = int(0.03 * max(bb[2] - bb[0], bb[3] - bb[1]))
    x0, y0, x1, y1 = max(0, bb[0] - m), max(0, bb[1] - m), min(W, bb[2] + m), min(H, bb[3] + m)
    cut = img.crop((x0, y0, x1, y1)).convert("RGBA")
    cut.putalpha(hard.crop((x0, y0, x1, y1)))
    k = min(1.0, BODY_MAX_H / float(y1 - y0))
    if k < 1.0:
        cut = cut.resize((max(1, int(cut.width * k)), max(1, int(cut.height * k))), Image.LANCZOS)

    def tp(p):
        return [round((p[0] - x0) * k, 2), round((p[1] - y0) * k, 2)]

    pts = {str(i): tp(p) + [round(p[2], 3)] for i, p in pose.items()}
    eye_w = lambda a, b: round(math.hypot(f[a][0] - f[b][0], f[a][1] - f[b][1]) * k, 2)
    face = {"eyeL": tp(g["eyeL"]), "eyeR": tp(g["eyeR"]), "mouth": tp(g["mouth"]), "mouthL": tp(f[291]),
            "mouthR": tp(f[61]), "top": tp(g["top"]), "chin": tp(g["chin"]), "faceLen": round(g["faceLen"] * k, 2),
            "faceWidth": round(g["faceWidth"] * k, 2), "eyeLw": eye_w(362, 263), "eyeRw": eye_w(33, 133)}
    # (a drawn figure whose outline splits into two legs has trousers / bare legs, whatever the colours say)
    knees_gap = res.get("garment") not in ("long_one_piece", "top_long_skirt") or bool(res.get("drawnLegsApart"))
    info = {"pose": pts, "face": face, "size": [cut.width, cut.height], "garment": res.get("garment"),
            "legsSeparated": knees_gap, "top": res.get("top"), "bottom": res.get("bottom"), "skin": res.get("skin")}
    cut.save(os.path.join(outdir, "body_cut.png"), "PNG", optimize=True)
    with open(os.path.join(outdir, "body.json"), "w", encoding="utf-8") as fh:
        json.dump(info, fh)
    res["bodyCut"] = "body_cut.png"
    res["found"].append("whole body cut out")
    # the body with the arms taken off (filled with the clothes colour) - the 3D realistic renderer paints the
    # 3D torso from it, so the photo's arms don't end up painted on the 3D chest
    try:
        r2d = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Renderer2D")
        if r2d not in sys.path:
            sys.path.insert(0, r2d)
        from photo_person import PhotoPerson
        pp = PhotoPerson({"bodyImage": os.path.join(outdir, "body_cut.png"), "bodyInfo": os.path.join(outdir, "body.json"),
                          "base": "man"}, ppu=1e6)
        pp.torso_full.save(os.path.join(outdir, "body_torso.png"), "PNG", optimize=True)
        export_parts(pp, outdir)
    except Exception as e:  # optional: the 3D torso then uses the plain cut-out
        res["notes"].append("(3D torso texture not made: %s)" % e)


def export_parts(pp, outdir):
    """the puppet pieces of the 2D photo person (straightened limbs, arms taken off the body, head) + their
    joints, for the 3D cartoon types: bp_<part>.png + bp.json (positions in body units, feet at 0, up = -y)"""
    parts = {}
    for name, part in pp.parts.items():
        if name in ("lap", "skirt") or name.startswith("shin_"):
            continue
        if name == "torso" and getattr(pp, "torso_whole", None) is not None:
            part = pp.torso_whole   # the 3D cartoon types use the whole body piece (saree included)
        if name.startswith("leg_") and name[4:] in getattr(pp, "leg_full", {}):
            part = pp.leg_full[name[4:]]   # the 3D cartoon types split the whole leg at the knee themselves
        fn = "bp_%s.png" % name
        part.img.save(os.path.join(outdir, fn), "PNG", optimize=True)
        parts[name] = {"file": fn, "pivot": [round(v, 2) for v in part.pivot], "ppu": part.ppu, "parent": part.parent,
                       "offset": [round(v, 3) for v in part.offset], "size": list(part.img.size)}
        knee = getattr(pp, "knee_px", {}).get(name[4:]) if name.startswith("leg_") else None
        if knee is not None:
            parts[name]["knee"] = [round(knee[0], 2), round(knee[1], 2)]
    pp.head_img.save(os.path.join(outdir, "bp_head.png"), "PNG", optimize=True)
    # three-quarter head (turned towards +x) for walking; the face slides by turnShift pixels
    turn = 0.5
    pp.head_image("open", "X", turn=turn).save(os.path.join(outdir, "bp_headturn.png"), "PNG", optimize=True)
    turn_shift = 0.85 * math.sin(turn) * pp.head_R
    L = pp.f_local
    info = {"H": pp.H, "hipY": pp.hip_y, "legLen": pp.leg_len, "neck": [round(v, 3) for v in pp.neck],
            "long": bool(pp.long_dress), "rest": {k: round(v, 4) for k, v in pp.rest_bias.items()}, "parts": parts,
            "head": {"file": "bp_head.png", "turnFile": "bp_headturn.png", "turnShift": round(turn_shift, 2),
                     "pivot": [round(v, 2) for v in pp.head_pivot], "ppu": pp.ppu,
                     "size": list(pp.head_img.size), "mouth": [round(v, 2) for v in L.get("mouth", (0, 0))],
                     "mouthW": round(math.hypot(L["mouthL"][0] - L["mouthR"][0], L["mouthL"][1] - L["mouthR"][1]), 2)
                     if "mouthL" in L and "mouthR" in L else 0.0,
                     "chin": [round(v, 2) for v in L.get("chin", (0, 0))],
                     # eye centres + widths in the head picture (eyelids for blinking in the 3D cartoon types)
                     "eyes": [[round(L[k][0], 2), round(L[k][1], 2), round(float(pp.face.get(k + "w") or 0.0), 2)]
                              for k in ("eyeL", "eyeR") if k in L]},
            "skin": "#%02x%02x%02x" % tuple(pp.skin)}
    with open(os.path.join(outdir, "bp.json"), "w", encoding="utf-8") as fh:
        json.dump(info, fh)


def basic_colours(img, res):
    """no detection: main colours of the middle of the picture"""
    W, H = img.size
    mid_px = region_pixels(img, [(W * 0.3, H * 0.35), (W * 0.7, H * 0.35), (W * 0.7, H * 0.75), (W * 0.3, H * 0.75)])
    c = dominant(mid_px)
    if c is not None:
        res["top"] = hexc(c)
        rest = [p for p in mid_px if dist(p, c) > 60]
        c2 = dominant(rest)
        if c2 is not None:
            res["accent"] = hexc(c2)
        res["found"].append("main colours")


def main():
    if len(sys.argv) < 3:
        print("usage: analyze_photo.py <photo> <output folder>")
        return 2
    src, outdir = sys.argv[1], sys.argv[2]
    global ASSUME_FULL
    ASSUME_FULL = "--assume-full" in sys.argv[3:]
    os.makedirs(outdir, exist_ok=True)
    try:
        img = Image.open(src)
        img = ImageOps.exif_transpose(img).convert("RGB")
    except Exception as e:
        json.dump({"error": "This file could not be opened as a picture (%s). Use a JPG, PNG or WEBP photo." % e},
                  open(os.path.join(outdir, "analysis.json"), "w", encoding="utf-8"))
        return 1
    if max(img.size) > MAX_SIDE:
        k = MAX_SIDE / float(max(img.size))
        img = img.resize((max(1, int(img.width * k)), max(1, int(img.height * k))), Image.LANCZOS)
    try:
        det = detect(img)
        res = analyse(img, det, outdir)
    except ImportError as e:
        res = {"mode": "basic", "kind": "unknown", "people": 0, "found": [],
               "notes": ["Photo analysis is not installed yet (%s) – only the main colours were taken." % e]}
        basic_colours(img, res)
    res["size"] = [img.width, img.height]
    with open(os.path.join(outdir, "analysis.json"), "w", encoding="utf-8") as fh:
        json.dump(res, fh, indent=1)
    print("ANALYSIS: " + res.get("kind", "?"))
    return 0


if __name__ == "__main__":
    sys.exit(main())

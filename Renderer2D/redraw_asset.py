"""
✏ Draw our own asset from a photo (or from a picture of a 3D model) - the studio's own redrawing, no AI service.

    python redraw_asset.py <in.png|jpg|webp> <out.png> --kind object|place [--models DIR] [--seed N]

The photo is only a guide for the shapes. Nothing of it is copied into the result: the picture is simplified into a
few flat areas, every area is traced as a smooth vector outline and painted again in the studio's own way -
colours from the studio's muted cartoon palette, a cel shadow and a light on every area, ink lines between areas and
a thick ink outline round an object. So the result is a new drawing in the style of the 2D cartoons (like a
cartoonist drawing from a reference photo), not a filtered copy of the photo.

  object - the thing is cut out (a picture with a see-through background keeps its own outline; otherwise the
           main object is found - the small "object" cut-out model when it is there, else OpenCV GrabCut), drawn with
           6-8 colours and a thick outline, on a see-through background
  place  - the whole picture becomes a painted background with 10-12 colours and thin lines

Prints one JSON line: {"ok":true,"colours":n,"shapes":n,"width":w,"height":h,"cutout":"..."}
"""
import argparse
import json
import math
import os
import sys

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

INK = (24, 16, 14)
SS = 3                      # drawn this many times bigger, then made smaller: smooth edges


def say(msg):
    print("REDRAW " + msg, flush=True)


# ----------------------------------------------------------------------------- the object
def cut_out(rgba, models):
    """→ (mask uint8 0/255, how). Keeps the picture's own transparency when it has some."""
    a = rgba[:, :, 3]
    if (a < 250).mean() > 0.02:
        return (a > 127).astype(np.uint8) * 255, "own transparency"
    rgb = np.ascontiguousarray(rgba[:, :, :3])
    if models:
        try:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import studio_matte as M
            seg = M.Segmenter("object", models, say=lambda *_: None)
            m = seg(rgb)
            m = (m > 0.5).astype(np.uint8) * 255
            if 0.02 < (m > 0).mean() < 0.97:
                return m, "object cut-out"
        except Exception as e:      # no model / no onnxruntime: GrabCut
            say("cut-out model not used (%s)" % e)
    h, w = rgb.shape[:2]
    mask = np.zeros((h, w), np.uint8)
    rect = (int(w * 0.04), int(h * 0.04), int(w * 0.92), int(h * 0.92))
    bg, fg = np.zeros((1, 65), np.float64), np.zeros((1, 65), np.float64)
    cv2.grabCut(cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR), mask, rect, bg, fg, 5, cv2.GC_INIT_WITH_RECT)
    m = np.where((mask == cv2.GC_FGD) | (mask == cv2.GC_PR_FGD), 255, 0).astype(np.uint8)
    return m, "GrabCut"


def biggest_parts(mask, keep=0.04):
    """the main piece(s) of the cut-out, holes filled, edges smoothed"""
    n, lab, stats, _ = cv2.connectedComponentsWithStats((mask > 0).astype(np.uint8), 8)
    if n <= 1:
        return mask
    big = stats[1:, cv2.CC_STAT_AREA].max()
    out = np.zeros_like(mask)
    for i in range(1, n):
        if stats[i, cv2.CC_STAT_AREA] >= big * keep:
            out[lab == i] = 255
    cs, _ = cv2.findContours(out, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    filled = np.zeros_like(out)
    cv2.drawContours(filled, cs, -1, 255, -1)
    k = max(3, int(min(mask.shape) * 0.012) | 1)
    filled = cv2.morphologyEx(filled, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    return filled


# ----------------------------------------------------------------------------- colours
def studio_colour(rgb):
    """a measured colour → the studio's palette: muted, hue in 24 steps, lightness in 7 bands (the drawing never
    carries the photo's exact colours)"""
    hsv = cv2.cvtColor(np.uint8([[rgb]]), cv2.COLOR_RGB2HSV)[0, 0].astype(float)
    h, s, v = hsv
    h = round(h / 7.5) * 7.5 % 180
    s = min(s * 0.92 + 10, 205) if s > 24 else s * 0.6
    v = min(238, max(34, round(v / 24) * 24 + 8))
    out = cv2.cvtColor(np.uint8([[[h, s, v]]]), cv2.COLOR_HSV2RGB)[0, 0]
    return tuple(int(c) for c in out)


def shade(c, k):
    return tuple(max(0, min(255, int(v * k))) for v in c)


def light(c, k):
    return tuple(int(v + (255 - v) * k) for v in c)


def mix(a, b, k):
    return tuple(int(x + (y - x) * k) for x, y in zip(a, b))


# ----------------------------------------------------------------------------- shapes
def chaikin(pts, n=2):
    for _ in range(n):
        out = []
        for i in range(len(pts)):
            p, q = pts[i], pts[(i + 1) % len(pts)]
            out += [(0.75 * p[0] + 0.25 * q[0], 0.75 * p[1] + 0.25 * q[1]), (0.25 * p[0] + 0.75 * q[0], 0.25 * p[1] + 0.75 * q[1])]
        pts = out
    return pts


def shapes_of(mask, eps, min_area):
    """a binary mask → smooth outer outlines (lists of points), small bits dropped"""
    cs, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    out = []
    for c in cs:
        if cv2.contourArea(c) < min_area:
            continue
        ap = cv2.approxPolyDP(c, eps, True)
        if len(ap) < 3:
            continue
        out.append(chaikin([tuple(map(float, p[0])) for p in ap], 2))
    return out


def soft_majority(lab, K, sig, keep=None):
    """every area as a soft (blurred) mask; each pixel goes to the strongest one - calm curved borders. One area at
    a time with a running best (stacking K full-size masks needed ~250 MB for a Full HD place). keep: pixels that
    stay as they are."""
    best = np.full(lab.shape, -1.0, np.float32)
    out = np.zeros(lab.shape, np.uint8)
    for i in range(K):
        s = cv2.GaussianBlur((lab == i).astype(np.float32), (0, 0), sig)
        better = s > best
        best[better], out[better] = s[better], i
    if keep is not None:
        out = np.where(keep, lab, out).astype(np.uint8)
    return out


def clean_labels(lab, k, passes=2):
    """speckles merged into their neighbours: a few majority filters on the colour areas"""
    for _ in range(passes):
        lab = cv2.medianBlur(lab.astype(np.uint8), k)
    return lab


def redraw(rgba, kind, models, seed):
    rnd = np.random.default_rng(seed)
    obj = kind == "object"
    if obj:
        mask, how = cut_out(rgba, models)
        mask = biggest_parts(mask)
        ys, xs = np.nonzero(mask)
        if len(xs) < 50:
            raise SystemExit("REDRAW-ERROR: no object found in the picture - use a photo with one clear object, or a PNG "
                             "with a see-through background")
        pad = int(0.04 * max(np.ptp(xs), np.ptp(ys))) + 4
        x0, y0 = max(0, xs.min() - pad), max(0, ys.min() - pad)
        x1, y1 = min(rgba.shape[1], xs.max() + pad), min(rgba.shape[0], ys.max() + pad)
        rgba, mask = rgba[y0:y1, x0:x1], mask[y0:y1, x0:x1]
    else:
        how = "whole picture"
        mask = np.full(rgba.shape[:2], 255, np.uint8)
    h, w = rgba.shape[:2]
    long_side = 900 if obj else 1920
    sc = long_side / max(w, h)
    W, H = max(8, int(round(w * sc))), max(8, int(round(h * sc)))
    rgb = cv2.resize(np.ascontiguousarray(rgba[:, :, :3]), (W, H), interpolation=cv2.INTER_AREA)
    mask = cv2.resize(mask, (W, H), interpolation=cv2.INTER_NEAREST)

    # 1. simplify: smooth flat areas (edge-preserving)
    sm = cv2.bilateralFilter(rgb, 9, 60, 9)
    sm = cv2.pyrMeanShiftFiltering(cv2.cvtColor(sm, cv2.COLOR_RGB2BGR), 14, 30)
    sm = cv2.cvtColor(sm, cv2.COLOR_BGR2RGB)
    # 2. the PARTS of the thing by their colour (a clay pot, its painted band, the wooden stool …): grouped by hue
    # and colourfulness, the lightness counts only a little - so light and shadow on one part stay one part (grouping
    # with the full lightness turned every soft gradient into stripes)
    lab3 = cv2.cvtColor(sm, cv2.COLOR_RGB2LAB).astype(np.float32)
    feat = np.dstack([lab3[:, :, 0] * 0.3, lab3[:, :, 1] * 1.6, lab3[:, :, 2] * 1.6]).reshape(-1, 3)
    inside = mask.reshape(-1) > 0
    K = 5 if obj else 10
    data = feat[inside]
    if len(data) > 120000:
        data = data[rnd.choice(len(data), 120000, replace=False)]
    crit = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 0.5)
    cv2.setRNGSeed(int(seed))
    _, _, centres = cv2.kmeans(data, K, None, crit, 3, cv2.KMEANS_PP_CENTERS)
    best = np.full(len(feat), np.inf, np.float32)
    labels = np.zeros(len(feat), np.uint8)
    for i, c in enumerate(centres):          # one group at a time (a Full HD place would need ~280 MB at once)
        di = ((feat - c) ** 2).sum(1)
        closer = di < best
        best[closer], labels[closer] = di[closer], i
    # groups of nearly the same hue are one part (light shifts a colour a little between its lit and shaded side)
    root = list(range(K))

    def find(i):
        while root[i] != i:
            i = root[i]
        return i
    for i in range(K):
        for j in range(i + 1, K):
            dab = math.hypot(centres[i][1] - centres[j][1], centres[i][2] - centres[j][2])    # (a, b stored ×1.6)
            dl = abs(centres[i][0] - centres[j][0])                                          # (L stored ×0.3)
            # an object: one hue = one part however it is lit; a place: dim night colours have hardly any hue, so
            # there the lightness must be close too (else the whole night became one grey)
            if (obj and dab < 19) or (not obj and dab < 8 and dl < 6):
                root[find(j)] = find(i)
    remap = np.array([find(i) for i in range(K)], np.uint8)
    labels = remap[labels].reshape(H, W)
    # …and cut apart along the picture's strong edges: the clay pot and the wooden stool under it have the same
    # hue but a hard edge between them; the soft light rolling round the pot has none, so it stays one part
    gray0 = cv2.cvtColor(sm, cv2.COLOR_RGB2GRAY)
    E = cv2.dilate(cv2.Canny(cv2.GaussianBlur(gray0, (0, 0), 1.4), 45, 120), np.ones((3, 3), np.uint8))
    min_part = (0.004 if obj else 0.0012) * W * H     # a place keeps more, smaller parts (walls, fences, people)
    parts = np.full((H, W), -1, np.int32)
    nid = 0
    for g in np.unique(labels):
        gm = ((labels == g) & (mask > 0)).astype(np.uint8)
        n, cc, stats, _ = cv2.connectedComponentsWithStats((gm & (E == 0)).astype(np.uint8), connectivity=4)
        big = [i for i in range(1, n) if stats[i, cv2.CC_STAT_AREA] >= min_part]
        if not big or nid >= 30:
            parts[gm > 0] = nid
            nid += 1
            continue
        for i in big[:30 - nid]:
            parts[cc == i] = nid
            nid += 1
    # the pixels on the edges and in tiny bits join the part they touch most (soft majority, as below)
    K = max(1, nid)
    labels = soft_majority(parts, K, max(2.0, 0.008 * max(W, H)), keep=parts >= 0)
    # calm part borders: every part as a soft mask, blurred, then each pixel goes to the strongest one
    labels = soft_majority(labels, K, max(2.0, 0.012 * max(W, H)))
    # the light as a painter sees it: only the large-scale brightness (the photo's own texture would give blotches)
    lum = cv2.cvtColor(sm, cv2.COLOR_RGB2GRAY).astype(np.float32)
    lum = cv2.GaussianBlur(lum, (0, 0), max(3.0, 0.025 * max(W, H)))

    # 3. paint: an under-painting of the whole silhouette (no gaps), then every part in three cel tones -
    # its base colour, a shadow where the light is low and a light where it is high - as smooth vector shapes
    canvas = Image.new("RGBA", (W * SS, H * SS), (0, 0, 0, 0))
    dr = ImageDraw.Draw(canvas)
    eps = max(1.5, 0.0045 * max(W, H))       # chunky cartoon outlines, not the photo's exact edges
    min_area = 0.0012 * W * H
    order = sorted(range(K), key=lambda i: -int(((labels == i) & (mask > 0)).sum()))
    colours, n_shapes = [], 0
    part_col = {}
    for i in order:
        sel = (labels == i) & (mask > 0)
        if sel.sum() == 0:
            continue
        vals = sm[sel]
        lv = lum[sel]
        mid = vals[(lv > np.percentile(lv, 35)) & (lv < np.percentile(lv, 80))]
        base = np.median(mid if len(mid) > 20 else vals, axis=0)
        part_col[i] = studio_colour(tuple(int(v) for v in base))
    if obj and order:
        for pts in shapes_of(mask, eps, min_area):
            dr.polygon([(x * SS, y * SS) for x, y in pts], fill=part_col.get(order[0], (150, 120, 90)) + (255,))
    for i in order:
        if i not in part_col:
            continue
        col = part_col[i]
        colours.append(col)
        m = ((labels == i) & (mask > 0)).astype(np.uint8) * 255
        for pts in shapes_of(m, eps, min_area):
            dr.polygon([(x * SS, y * SS) for x, y in pts], fill=col + (255,))
            n_shapes += 1
        vals = lum[m > 0]
        if len(vals) > 400:
            lo, hi = np.percentile(vals, 33), np.percentile(vals, 90)
            if hi - lo > 6:      # a flat-lit part stays one flat colour
                dark = ((lum < lo) & (m > 0)).astype(np.uint8) * 255
                for pts in shapes_of(dark, eps * 2.0, min_area * 2):
                    dr.polygon([(x * SS, y * SS) for x, y in pts], fill=shade(col, 0.78) + (255,))
                    n_shapes += 1
                bright = ((lum > hi) & (m > 0)).astype(np.uint8) * 255
                for pts in shapes_of(bright, eps * 2.0, min_area * 2):
                    dr.polygon([(x * SS, y * SS) for x, y in pts], fill=light(col, 0.2) + (255,))
                    n_shapes += 1
        # a thin ink line where this part meets the others
        for pts in shapes_of(m, eps, min_area * 2):
            dr.line([(x * SS, y * SS) for x, y in pts] + [(pts[0][0] * SS, pts[0][1] * SS)],
                    fill=mix(INK, shade(col, 0.45), 0.4) + (170 if obj else 110,), width=max(2, int(SS * 1.6)), joint="curve")
    # 3. ink: the drawing lines a cartoonist would put in - the long, strong edges of the picture (eyes, folds,
    # the edges of parts) as smooth strokes, plus a thick outline round an object
    line_w = max(2, int(round((2.2 if obj else 1.4) * SS * max(W, H) / 900)))
    gray = cv2.cvtColor(sm, cv2.COLOR_RGB2GRAY)
    edges = cv2.Canny(cv2.GaussianBlur(gray, (0, 0), 1.6), 40, 110)
    edges[mask == 0] = 0
    if obj:   # not along the silhouette (it gets its own outline)
        edges[cv2.erode(mask, np.ones((9, 9), np.uint8)) == 0] = 0
    cs, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
    min_len = 0.06 * max(W, H)
    for c in cs:
        if cv2.arcLength(c, False) < min_len:
            continue
        ap = cv2.approxPolyDP(c, eps * 0.8, False)
        pts = [tuple(map(float, p[0])) for p in ap]
        if len(pts) < 2:
            continue
        # a contour of a thin edge runs there and back: keep its first half as one stroke
        pts = pts[: max(2, len(pts) // 2 + 1)]
        dr.line([(x * SS, y * SS) for x, y in pts], fill=INK + (215 if obj else 140,), width=max(2, int(line_w * 0.8)), joint="curve")
    if obj:
        sil = shapes_of(mask, eps, min_area)
        alpha = Image.new("L", canvas.size, 0)
        ad = ImageDraw.Draw(alpha)
        for pts in sil:
            ad.polygon([(x * SS, y * SS) for x, y in pts], fill=255)
            dr.line([(x * SS, y * SS) for x, y in pts] + [(pts[0][0] * SS, pts[0][1] * SS)], fill=INK + (255,),
                    width=int(line_w * 2.2), joint="curve")
        a = canvas.getchannel("A")
        # the outline's outer half stays visible: the alpha is the silhouette grown by half the outline
        grown = alpha.filter(ImageFilter.MaxFilter(int(line_w * 2.2) | 1))
        canvas.putalpha(Image.fromarray(np.minimum(np.asarray(a), np.asarray(grown))))
    else:
        # an under-painting in the studio's colours (a coarse 64×36 grid, softly blended) fills any thin gap
        # between the traced areas
        grid = np.array([[studio_colour(tuple(int(v) for v in sm[y, x])) for x in range(0, W, max(1, W // 64))]
                         for y in range(0, H, max(1, H // 36))], np.uint8)
        under = Image.fromarray(cv2.resize(grid, (W * SS, H * SS), interpolation=cv2.INTER_LINEAR)).convert("RGBA")
        under.alpha_composite(canvas)
        canvas = under
    out = canvas.resize((W, H), Image.LANCZOS)
    return out, dict(colours=len(colours), shapes=n_shapes, width=W, height=H, cutout=how)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("dst")
    ap.add_argument("--kind", choices=("object", "place"), default="object")
    ap.add_argument("--models", default="")
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    img = Image.open(a.src)
    img.load()
    rgba = np.array(img.convert("RGBA"))
    out, info = redraw(rgba, a.kind, a.models, a.seed)
    out.save(a.dst)
    print(json.dumps(dict(ok=True, **info)), flush=True)


if __name__ == "__main__":
    main()

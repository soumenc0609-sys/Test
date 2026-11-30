"""Test of the flexible skin: one character's artwork as ONE mesh, pinned at its joints and bent as rigidly as possible
(the method of Igarashi 2009, as implemented in Meta's AnimatedDrawings, MIT licence), next to the old rig that turns
separate stiff pieces. python flex_skin_test.py [picture.jpg]. NOT yet used by the renderer: a test of the method only."""
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "Renderer2D"))
sys.path.insert(0, os.path.join(ROOT, "App_Data", "pylibs"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np  # noqa: E402
import cv2  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402
import audit_sheets as A  # noqa: E402
import people  # noqa: E402
import rig  # noqa: E402
from arap_skin import ArapSkin as ARAP  # noqa: E402   (this studio's own implementation of the published method)

W, H, K = 760, 980, 0.72
FACE = {"eyes": "open", "mouth": "X", "expr": "neutral", "look": (2, 0)}
REST = {"uarm_R": -0.85, "uarm_L": 0.85, "larm_R": 0.0, "larm_L": 0.0, "leg_L": 0.07, "leg_R": -0.07}


def ap(m, x, y):
    return (m[0] * x + m[1] * y + m[2], m[3] * x + m[4] * y + m[5])


def joints(p, pose):
    """the places of the joints on the picture for a pose (the old rig works them out; nothing is drawn that is kept)"""
    scratch = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    fr = rig.draw_person(scratch, p, rig.mul(rig.T(W / 2, H - 60), rig.S(K, K)), dict(pose), dict(FACE))
    j = {"hips": ap(fr["torso"], 0, 0), "neck": ap(fr["head"], 0, 0), "head": ap(fr["head"], 0, -150), "chinL": ap(fr["head"], -45, -60),
         "chinR": ap(fr["head"], 45, -60), "waist": ap(fr["torso"], 0, -150), "chest": ap(fr["torso"], 0, -300)}
    for s in "LR":
        j["sh" + s] = ap(fr["uarm_" + s], 0, 0)
        j["el" + s] = ap(fr["larm_" + s], 0, 0)
        j["wr" + s] = ap(fr["palm_" + s], 0, 0)
        j["hand" + s] = ap(fr["palm_" + s], 0, 70)
        j["hip" + s] = ap(fr["leg_" + s], 0, 0)
        j["knee" + s] = ap(fr["leg_" + s], 0, p.leg_len * 0.5)
        j["ank" + s] = ap(fr["leg_" + s], 0, p.leg_len * 0.93)
    # pins ALONG the bones too: a limb stays straight and stiff between its joints, the bending happens at the joints
    # (with the joints alone pinned the limbs curved like rubber hoses)
    # the trunk is stiff: pins down both its sides, so a lifted arm pulls at the armpit only and not at the whole shirt
    for y in (-60, -140, -220, -300):
        for side, x in (("a", -78), ("b", 78)):
            j["trunk%s%d" % (side, -y)] = ap(fr["torso"], x, y)
    for a, b in [("hipL", "kneeL"), ("kneeL", "ankL"), ("hipR", "kneeR"), ("kneeR", "ankR"), ("shL", "elL"), ("elL", "wrL"),
                 ("shR", "elR"), ("elR", "wrR"), ("hips", "waist"), ("waist", "chest"), ("chest", "neck")]:
        for t in (0.25, 0.5, 0.75):
            j["%s-%s-%d" % (a, b, int(t * 100))] = (j[a][0] + (j[b][0] - j[a][0]) * t, j[a][1] + (j[b][1] - j[a][1]) * t)
    return j, scratch


BONES = [("legL", "hipL", "ankL"), ("legR", "hipR", "ankR"), ("torso", "hips", "neck"), ("head", "neck", "head"),
         ("armL", "shL", "elL"), ("armL", "elL", "handL"), ("armR", "shR", "elR"), ("armR", "elR", "handR")]
ORDER = ["legL", "legR", "torso", "head", "armL", "armR"]


def seg_dist(pt, a, b):
    ax, ay = a
    bx, by = b
    px, py = pt
    dx, dy = bx - ax, by - ay
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / max(1e-6, dx * dx + dy * dy)))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def build(p):
    j0, art = joints(p, REST)
    alpha = np.array(art.getchannel("A"))
    # the mesh reaches a full cell beyond the outline: the outline itself is then the artwork's own soft edge, not
    # the stair-steps of the mesh
    step = 13
    solid = cv2.dilate((alpha > 20).astype(np.uint8), np.ones((2 * step + 1, 2 * step + 1), np.uint8))
    # … but the two legs are two things: the empty space between them is cut out of the mesh (left in, the legs were
    # joined by a web of skin when they stepped apart)
    # (done below, on the triangles: only those that reach across the line between the legs are taken out, so each
    # leg keeps the full margin round its own outline)
    xa, xb = sorted((j0["ankL"][0], j0["ankR"][0]))
    y_top = max(j0["hipL"][1], j0["hipR"][1]) + 60
    x_mid = (j0["hipL"][0] + j0["hipR"][0]) / 2.0
    idx, verts = {}, []
    for gy in range(0, H, step):
        for gx in range(0, W, step):
            if solid[min(H - 1, gy), min(W - 1, gx)]:
                idx[(gx, gy)] = len(verts)
                verts.append((gx, gy))
    tris = []
    for (gx, gy), a in idx.items():
        b, c, d = idx.get((gx + step, gy)), idx.get((gx, gy + step)), idx.get((gx + step, gy + step))
        if b is not None and c is not None and d is not None:
            tris += [(a, b, d), (a, d, c)]
        elif b is not None and c is not None:
            tris.append((a, b, c))
        elif b is not None and d is not None:
            tris.append((a, b, d))
        elif c is not None and d is not None:
            tris.append((a, d, c))
    def across(t):
        xs = [verts[v][0] for v in t]
        ys = [verts[v][1] for v in t]
        return min(ys) >= y_top and min(xs) <= x_mid < max(xs)
    tris = [t for t in tris if not across(t)]
    used = sorted({v for t in tris for v in t})
    remap = {v: i for i, v in enumerate(used)}
    verts = np.array([verts[v] for v in used], dtype=np.float32)
    tris = [np.array([remap[v] for v in t], dtype=np.int32) for t in tris]
    names = list(j0.keys())
    pins = np.array([j0[n] for n in names], dtype=np.float32)
    solver = ARAP(pins, tris, verts)
    # which limb a triangle belongs to (the nearest bone in the rest pose): the limbs are drawn in order, arms last
    limb = []
    for t in tris:
        c = verts[t].mean(axis=0)
        limb.append(min(BONES, key=lambda bn: seg_dist(c, j0[bn[1]], j0[bn[2]]))[0])
    return {"art": np.array(art), "verts": verts, "tris": tris, "names": names, "solver": solver, "limb": limb}


def skin(sk, p, pose):
    j1, _ = joints(p, pose)
    pins = np.array([j1[n] for n in sk["names"]], dtype=np.float32)
    v1 = sk["solver"].solve(pins).astype(np.float32)
    out = np.zeros((H, W, 4), dtype=np.float32)
    src = sk["art"].astype(np.float32)
    for name in ORDER:
        for t, lb in zip(sk["tris"], sk["limb"]):
            if lb != name:
                continue
            s, d = sk["verts"][t], v1[t]
            x0, y0 = np.floor(d.min(axis=0)).astype(int) - 1
            x1, y1 = np.ceil(d.max(axis=0)).astype(int) + 1
            x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
            if x1 <= x0 or y1 <= y0:
                continue
            m = cv2.getAffineTransform(s, d - np.array([x0, y0], dtype=np.float32))
            patch = cv2.warpAffine(src, m, (x1 - x0, y1 - y0), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
            mask = np.zeros((y1 - y0, x1 - x0), dtype=np.uint8)
            cv2.fillConvexPoly(mask, np.round((d - np.array([x0, y0])) * 8).astype(np.int32), 255, lineType=cv2.LINE_AA, shift=3)
            a = (mask.astype(np.float32) / 255.0 * patch[:, :, 3] / 255.0)[:, :, None]
            out[y0:y1, x0:x1, :3] = out[y0:y1, x0:x1, :3] * (1 - a) + patch[:, :, :3] * a
            out[y0:y1, x0:x1, 3:] = np.maximum(out[y0:y1, x0:x1, 3:], a * 255.0)
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), "RGBA")


POSES = [
    ("arms down", {"uarm_R": -0.06, "uarm_L": 0.06, "larm_R": 0.22, "larm_L": -0.22}),
    ("point", {"uarm_R": -1.5, "uarm_L": 0.06, "larm_R": 0.0, "larm_L": -0.22}),
    ("wave", {"uarm_R": -2.3, "uarm_L": 0.06, "larm_R": -0.7, "larm_L": -0.22}),
    ("both up", {"uarm_R": -2.6, "uarm_L": 2.6, "larm_R": -0.3, "larm_L": 0.3}),
    ("step + lean", {"uarm_R": 0.3, "uarm_L": 0.3, "larm_R": 0.3, "larm_L": -0.1, "leg_L": 0.32, "leg_R": -0.3, "torso": 0.08}),
]


def main():
    spec = dict(A.PEOPLE["man"], outfit="shirt", top="#4f8a68", bottom="#222222")
    p = people.Person(spec, 1.0)
    p.apply_turn(0.5)
    sk = build(p)
    print("mesh: %d points, %d triangles, %d pins" % (len(sk["verts"]), len(sk["tris"]), len(sk["names"])))
    cw = 420
    sheet = Image.new("RGB", (cw * len(POSES), 2 * 560 + 0), (132, 190, 224))
    d = ImageDraw.Draw(sheet)
    import time
    for i, (label, pose) in enumerate(POSES):
        _, old = joints(p, pose)
        t0 = time.time()
        new = skin(sk, p, pose)
        dt = time.time() - t0
        for row, im in enumerate((old, new)):
            box = im.getbbox() or (0, 0, W, H)
            im2 = im.crop((W // 2 - 380, box[1] - 10 if box[1] > 10 else 0, W // 2 + 380, H - 30)).resize((cw, int(cw * (H - 30 - max(0, box[1] - 10)) / 760)))
            sheet.paste(im2, (i * cw, row * 560 + 30), im2)
        d.text((i * cw + 8, 6), "OLD rig: " + label, fill="black")
        d.text((i * cw + 8, 566), "FLEXIBLE SKIN: %s  (%.2f s)" % (label, dt), fill="black")
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "flex_compare.jpg")
    sheet.save(out, quality=92)
    print("saved", out)


if __name__ == "__main__":
    main()

"""
Puts the cut-out parts of a character together at their joints for one pose and draws them.
Matrices are 2x3 affine tuples (a, b, c, d, e, f):  x' = a*x + b*y + c,  y' = d*x + e*y + f
"""
import math

from PIL import Image


def mul(m, n):
    a, b, c, d, e, f = m
    A, B, C, D, E, F = n
    return (a * A + b * D, a * B + b * E, a * C + b * F + c,
            d * A + e * D, d * B + e * E, d * C + e * F + f)


def T(x, y):
    return (1, 0, x, 0, 1, y)


def R(ang):
    c, s = math.cos(ang), math.sin(ang)
    return (c, -s, 0, s, c, 0)


def S(sx, sy=None):
    return (sx, 0, 0, 0, sx if sy is None else sy, 0)


def inv(m):
    a, b, c, d, e, f = m
    det = a * e - b * d
    if abs(det) < 1e-12:
        det = 1e-12
    ia, ib, id_, ie = e / det, -b / det, -d / det, a / det
    return (ia, ib, -(ia * c + ib * f), id_, ie, -(id_ * c + ie * f))


def apply(m, x, y):
    return (m[0] * x + m[1] * y + m[2], m[3] * x + m[4] * y + m[5])


# how sprites are resampled: bilinear (they are drawn super-sampled, so it looks the same as bicubic at about half
# the time - the sprites are most of a frame's work)
RESAMPLE = Image.BILINEAR


def blit(dst, img, m, alpha=1.0):
    """draw RGBA img onto RGBA dst with affine m (image pixels -> dst pixels)"""
    w, h = img.size
    pts = [apply(m, 0, 0), apply(m, w, 0), apply(m, 0, h), apply(m, w, h)]
    x0 = max(0, int(math.floor(min(p[0] for p in pts))))
    y0 = max(0, int(math.floor(min(p[1] for p in pts))))
    x1 = min(dst.size[0], int(math.ceil(max(p[0] for p in pts))))
    y1 = min(dst.size[1], int(math.ceil(max(p[1] for p in pts))))
    if x1 <= x0 or y1 <= y0:
        return
    im = mul(inv(m), T(x0, y0))
    src = img if img.mode == "RGBa" else img.convert("RGBa")
    out = src.transform((x1 - x0, y1 - y0), Image.AFFINE, data=im, resample=RESAMPLE)
    out = out.convert("RGBA")
    if alpha < 0.999:
        a = out.getchannel("A").point(lambda v: int(v * alpha))
        out.putalpha(a)
    dst.alpha_composite(out, (x0, y0))


def blit_bend(dst, img, m, pivot, bend, alpha=1.0, strips=12, power=1.3):
    """
    Soft bending: draw a hanging part (long hair, a saree's skirt, a lungi) that stays fixed where it is attached
    and curves more and more towards its free end - instead of turning as one stiff board round its pivot.

    img / m: as blit (m takes the UNBENT picture to the screen). pivot: (x, y) in picture pixels - everything above
    it is drawn as it is; below it the picture is cut into strips, each turned a little further than the one above
    and hung from the end of that one (a chain of small bones). bend: the angle of the free end in radians (+ = the
    end swings towards -x, as a rotation of the whole part would).
    """
    w, h = img.size
    px, py = pivot
    top = int(max(0, min(h, math.floor(py))))
    length = h - top
    if abs(bend) < 0.004 or length < 12:
        blit(dst, img, m, alpha)
        return
    if alpha < 0.999:
        # (see-through, a ghost: the strips overlap a little, so they are put together first and faded as one)
        tmp = Image.new("RGBA", dst.size, (0, 0, 0, 0))
        blit_bend(tmp, img, m, pivot, bend, 1.0, strips, power)
        tmp.putalpha(tmp.getchannel("A").point(lambda v: int(v * alpha)))
        dst.alpha_composite(tmp)
        return
    if top > 0:
        blit(dst, img.crop((0, 0, w, min(h, top + 3))), m, alpha)      # (3 rows under the first strip: no seam)
    n = max(3, min(strips, length // 8))
    half = max(px, w - px, 1.0)
    jx, jy = float(px), float(top)            # where this strip hangs from (picture pixels, after bending)
    y0 = top
    prev = 0.0
    for i in range(n):
        y1 = h if i == n - 1 else top + int(round(length * (i + 1) / float(n)))
        a = bend * ((i + 0.5) / n) ** power
        # the strip starts a little higher than its joint: that covers the thin wedge that opens on the outside of
        # the curve between two strips turned by different angles
        over = 0 if i == 0 else min(y0 - top, int(math.ceil(half * abs(a - prev))) + 2)
        ys = y0 - over
        if y1 > ys:
            blit(dst, img.crop((0, ys, w, y1)), mul(m, mul(T(jx, jy), mul(R(a), T(-px, ys - y0)))), alpha)
        c, s = math.cos(a), math.sin(a)
        jx, jy = jx - s * (y1 - y0), jy + c * (y1 - y0)
        y0 = y1
        prev = a


# (2026-11-29, the user: "when the hand folds to talk it looks like it is inside the dress" - the parts were drawn one
# whole arm after the other, so the second arm's SLEEVE was painted over the first arm's hand whenever that hand came
# in front of the chest. Both upper arms (with their sleeves) first, then both forearms and hands on top.)
ORDER = ["hair_back", "shin_L", "shin_R", "leg_L", "leg_R", "skirt", "torso", "head", "wheel", "uarm_R", "uarm_L", "larm_R", "larm_L"]


# soft bending (blit_bend): a swing angle becomes this much curve at the free end. A curve moves the end about
# 1/2.3 as far as turning the whole part by the same angle would, so the hem / the hair tips still travel as far
# as before while the top stays where it is attached.
HAIR_STIFF = 0.3      # the part of the swing by which the whole hair still turns with the head
HAIR_BEND = 1.7
SKIRT_BEND = 2.0


def joint_cover(person, name):
    """🔩 The cover of a joint: a disc in the colour of the limb, as wide as the limb is there, drawn on the joint
    just before the limb itself. The body is built of separate drawn pieces that turn about a point; when an arm
    lifts or an elbow bends, a wedge opened between the piece and the one it hangs from and the body or the
    background showed through - a gap at every shoulder, elbow and knee. The disc fills that wedge with the
    sleeve's (or the skin's) own colour. Returns (picture, x of the limb's middle from the joint, radius) in the
    part's own pixels, or None for a part it cannot be worked out for. Kept per person."""
    cache = person.__dict__.setdefault("_joint_covers", {})
    if name in cache:
        return cache[name]
    cov = None
    try:
        from PIL import Image, ImageDraw
        p = person.parts[name]
        img = p.img.convert("RGBA")
        w, h = img.size
        px, py = float(p.pivot[0]), float(p.pivot[1])
        alpha = img.getchannel("A")
        row = int(min(h - 1, max(0, round(py + max(2.0, 0.04 * h)))))        # a little below the joint: inside the limb
        xs = [x for x in range(w) if alpha.getpixel((x, row)) > 200]
        if len(xs) >= 6:
            x0, x1 = xs[0], xs[-1]
            r = (x1 - x0) / 2.0 * 0.99          # (the full width of the limb: at 0.94 the outer elbow kept a corner)
            cx = (x0 + x1) / 2.0
            # the colour of the limb there: the middle one of five places across it (a crease or an ink line is not it)
            cols = sorted((img.getpixel((int(cx + k * r * 0.3), row))[:3] for k in (-2, -1, 0, 1, 2)), key=sum)
            d = int(2 * r) + 2
            disc = Image.new("RGBA", (d, d), (0, 0, 0, 0))
            ImageDraw.Draw(disc).ellipse([0, 0, d - 1, d - 1], fill=cols[2] + (255,))
            # 💪 and its ink rim (2026-11-22, the user: "when a character folds his elbow it's not perfect"): a disc of
            # ink a line's width bigger, drawn BEHIND the upper arm - it shows only where neither piece of the arm
            # covers it, i.e. it becomes the round outline of the elbow's outer corner (no seam across the arm)
            rim = max(1.6, r * 0.075)             # (as thick as the arm's own outline)
            dr = int(2 * (r + rim)) + 2
            ring = Image.new("RGBA", (dr, dr), (0, 0, 0, 0))
            ImageDraw.Draw(ring).ellipse([0, 0, dr - 1, dr - 1], fill=(28, 22, 24, 255))
            person.__dict__.setdefault("_joint_rims", {})[name] = (ring.convert("RGBa"), cx - px, r + rim)
            cov = (disc.convert("RGBa"), cx - px, r)
    except Exception:
        cov = None
    cache[name] = cov
    return cov


def premultiply_parts(person):
    """cache premultiplied copies (faster blits)"""
    if getattr(person, "_prem", None) is None:
        person._prem = {k: p.img.convert("RGBa") for k, p in person.parts.items()}
        person._head_prem = {}
    return person._prem


def draw_person(dst, person, root, pose, face, alpha=1.0, order=None):
    """
    root: matrix body units -> screen pixels (position, scale, mirroring).
    pose: angles in radians: torso, head, uarm_L, larm_L, uarm_R, larm_R, leg_L, leg_R (+ shin_L, shin_R for
          characters with knees), plus optional head_dx/head_dy, <part>_dx/_dy and <part>_sy (shortened along the
          part, e.g. a thigh coming towards the viewer; its children shorten with it).
    face: dict(eyes, mouth, expr, look)
    """
    prem = premultiply_parts(person)
    frames = {}

    def frame_of(name):
        if name in frames:
            return frames[name]
        if name == "head":
            par = frame_of("torso")
            tj = person.parts["torso"].offset
            m = mul(par, mul(T(person.neck[0] - tj[0] + pose.get("head_dx", 0), person.neck[1] - tj[1] + pose.get("head_dy", 0)),
                             R(pose.get("head", 0))))
        else:
            p = person.parts[name]
            par = root if p.parent is None else frame_of(p.parent)
            ox, oy = p.offset
            if p.parent == "torso":
                tj = person.parts["torso"].offset
                ox, oy = ox - tj[0], oy - tj[1]
            m = mul(par, mul(T(ox + pose.get(name + "_dx", 0), oy + pose.get(name + "_dy", 0)), R(pose.get(name, 0))))
            sy = pose.get(name + "_sy", 1.0)
            sx = pose.get(name + "_sx", 1.0)
            if abs(sy - 1.0) > 1e-4 or abs(sx - 1.0) > 1e-4:
                m = mul(m, S(sx, sy))
        frames[name] = m
        return m

    back = bool(face.get("back")) and hasattr(person, "back_head_image")
    for name in (order or ORDER):
        if name == "head" and back:
            # 🔙 walking away: the back of the head - and the long hair / braid hangs over it, not behind it
            hp = person._head_prem.get("__back__")
            if hp is None:
                hp = person.back_head_image().convert("RGBa")
                person._head_prem["__back__"] = hp
            (px, py), ppu = person.head_pivot_px()
            blit(dst, hp, mul(frame_of("head"), mul(S(1.0 / ppu), T(-px, -py))), alpha)
            if "hair_back" in person.parts:
                hb = person.parts["hair_back"]
                swing = pose.get("hair", 0.0)
                m = mul(frame_of("head"), mul(R(HAIR_STIFF * swing), mul(S(1.0 / hb.ppu), T(-hb.pivot[0], -hb.pivot[1]))))
                blit_bend(dst, prem["hair_back"], m, hb.pivot, HAIR_BEND * swing, alpha)
            continue
        if name == "hair_back" and back:
            continue
        if name == "head":
            turn = round(float(face.get("turn", 0.0)), 1) if getattr(person, "turnable", False) else 0.0
            img_key = (face.get("eyes", "open"), face.get("mouth", "X"), face.get("expr", "neutral"),
                       round(face.get("look", (2, 0))[0]), round(face.get("look", (2, 0))[1]), turn)
            hp = person._head_prem.get(img_key)
            if hp is None:
                kw = {"turn": turn} if turn else {}
                hp = person.head_image(*img_key[:3], look=face.get("look", (2.0, 0.0)), **kw).convert("RGBa")
                person._head_prem[img_key] = hp
            (px, py), ppu = person.head_pivot_px()
            m = mul(frame_of("head"), mul(S(1.0 / ppu), T(-px, -py)))
            blit(dst, hp, m, alpha)
            continue
        if name == "hair_back":
            if "hair_back" not in person.parts:
                continue
            p = person.parts["hair_back"]
            # hair hangs from the head and swings after it (pose "hair"): what lies round the head turns only a
            # little, what hangs below the neck curves - most at the tips (soft bending, not a stiff board)
            swing = pose.get("hair", 0.0)
            m = mul(frame_of("head"), mul(R(HAIR_STIFF * swing), mul(S(1.0 / p.ppu), T(-p.pivot[0] + 0, -p.pivot[1]))))
            blit_bend(dst, prem["hair_back"], m, p.pivot, HAIR_BEND * swing, alpha)
            continue
        if name not in person.parts:
            continue
        if name.startswith(("leg_", "shin_", "skirt")) and pose.get("sit"):
            continue
        p = person.parts[name]
        img_name = name
        # a gesturing hand: the same forearm with an open palm / a pointing finger (pose hand_R / hand_L)
        if name.startswith("larm_"):
            shape = pose.get("hand_" + name[-1])
            if shape and (name + "@" + shape) in person.parts:
                img_name = name + "@" + shape
                p = person.parts[img_name]
        if name == "skirt" and abs(pose.get("skirt", 0.0)) >= 0.004:
            # cloth that hangs from the waist (saree, lungi, long dress): it stays at the waist and curves towards
            # the hem (soft bending) instead of turning round the hips as one stiff piece
            ox, oy = p.offset
            m = mul(root, T(ox + pose.get("skirt_dx", 0), oy + pose.get("skirt_dy", 0)))
            sx_, sy_ = pose.get("skirt_sx", 1.0), pose.get("skirt_sy", 1.0)
            if abs(sy_ - 1.0) > 1e-4 or abs(sx_ - 1.0) > 1e-4:
                m = mul(m, S(sx_, sy_))
            frame_of(name)
            blit_bend(dst, prem[img_name], mul(m, mul(S(1.0 / p.ppu), T(-p.pivot[0], -p.pivot[1]))), p.pivot,
                      SKIRT_BEND * pose["skirt"], alpha)
            continue
        m = mul(frame_of(name), mul(S(1.0 / p.ppu), T(-p.pivot[0], -p.pivot[1])))
        if name == "torso" and abs(pose.get("cloth", 0.0)) >= 0.004:
            # a saree, a long kurta, a robe, a frock are drawn with the body: what hangs below the hips (the pivot of
            # this part) curves towards the hem, the body above stays as it is
            blit_bend(dst, prem[img_name], m, p.pivot, SKIRT_BEND * pose["cloth"], alpha)
            continue
        # (the shoulder: only when the arm is really lifted - the sleeve is wide enough now to cover the join while
        # the arm hangs, and the disc stood up over the shoulder line as a hump. And it sits a little lower there.)
        turned = abs(pose.get(name, 0.0))
        if name.startswith("uarm_") and type(person).__name__ != "PhotoPerson" and abs(pose.get("larm_" + name[-1], 0.0)) > 0.25:
            # 💪 a bent elbow: its round ink outline goes down first (see joint_cover), at the elbow of this arm
            lname = "larm_" + name[-1]
            shape = pose.get("hand_" + name[-1])
            lkey = lname + "@" + shape if shape and (lname + "@" + shape) in person.parts else lname
            if lkey in person.parts and joint_cover(person, lkey):
                rim = person.__dict__.get("_joint_rims", {}).get(lkey)
                if rim:
                    ring, dx, rr = rim
                    lp = person.parts[lkey]
                    blit(dst, ring, mul(frame_of(lname), mul(S(1.0 / lp.ppu), T(dx - rr - 1, -rr - 1))), alpha)
        if name.startswith(("uarm_", "larm_", "shin_")) and type(person).__name__ != "PhotoPerson" and turned > (0.5 if name.startswith("uarm_") else 0.12):
            # 🔩 the joint is covered before the limb is drawn (only when the limb is turned: at rest nothing gapes)
            cov = joint_cover(person, img_name if img_name in person.parts else name)
            if cov:
                disc, dx, r = cov
                blit(dst, disc, mul(frame_of(name), mul(S(1.0 / p.ppu), T(dx - r - 1, -r - 1 + (r * 0.45 if name.startswith("uarm_") else 0.0)))), alpha)
        blit(dst, prem[img_name], m, alpha)
        if name.startswith("larm_") and ("palm_" + name[-1]) in person.parts:
            # ✋ the hand on its wrist (pose "palm_R" / "palm_L" = how far it bends there), in the shape the pose asks
            # for (hand_R / hand_L), drawn straight after its forearm
            pn = "palm_" + name[-1]
            shape = pose.get("hand_" + name[-1])
            key = pn + "@" + shape if shape and (pn + "@" + shape) in person.parts else pn
            hp = person.parts[key]
            hm = mul(frame_of(name), mul(T(hp.offset[0], hp.offset[1]), R(pose.get(pn, 0.0))))
            frames[pn] = hm
            blit(dst, prem[key], mul(hm, mul(S(1.0 / hp.ppu), T(-hp.pivot[0], -hp.pivot[1]))), alpha)
    return frames


def cloth_hang(person):
    """how far the clothes drawn with the body hang below the hips, as a part of the leg's length (0 = trousers /
    shorts: nothing hangs; about 1 = a saree or a robe down to the feet). Measured once from the drawing."""
    k = getattr(person, "_cloth_hang", None)
    if k is None:
        k = 0.0
        t = person.parts.get("torso")
        box = t.img.getbbox() if t is not None else None
        if box is not None:
            k = max(0.0, (box[3] - t.pivot[1]) / t.ppu) / max(1.0, getattr(person, "leg_len", 150.0))
        person._cloth_hang = k
    return k

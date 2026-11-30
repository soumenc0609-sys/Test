"""
A person made from a whole-body photo, for the 2D story-cartoon renderer.

The website's photo analysis (PhotoAnalysis/analyze_photo.py, MediaPipe) saves the person cut out of the photo
(<id>.body.png, transparent background) and the joint positions (<id>.body.json). This module cuts that picture
into the same puppet parts the drawn characters have, so every animation of the 2D style works with the real
person, their own clothes and their own face:

    legs (hip -> knee -> ankle -> foot) -> torso (+ neck) -> head -> upper arms -> forearms with hands

Each limb is "straightened" (turned so it hangs straight down from its joint) - the animation then poses it like
any drawn character. Where an arm covered the body in the photo, the body is filled with the clothes colour, so
no "ghost arm" stays behind when the arm moves. Long one-piece clothes (saree, long dress, robe) stay one piece
with the body; then only the body sways when walking.

Talking: the lower face (from the mouth line down) stretches open with a dark mouth inside; blinking: eyelids in
the skin colour cover the eyes. Body units are the same as people.py (feet at 0, up is negative y).
"""
import json
import math

from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter

from people import BODY, Part

# MediaPipe pose points. The drawn rig calls the screen-left side "L"; in a front photo that is the person's right.
SIDE = {
    "L": dict(sh=12, el=14, wr=16, hand=(18, 20, 22), hip=24, knee=26, ank=28, heel=30, toe=32),
    "R": dict(sh=11, el=13, wr=15, hand=(17, 19, 21), hip=23, knee=25, ank=27, heel=29, toe=31),
}
MOUTH_OPEN = {"X": 0.0, "A": 0.0, "B": 0.25, "C": 0.55, "D": 1.0, "E": 0.6, "F": 0.35, "G": 0.2, "H": 0.45,
              "o": 0.7, "laugh": 0.85, "smile": 0.1, "frown": 0.0, "cry": 0.5}


def _hex(h, fallback):
    try:
        h = str(h or "").lstrip("#")
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4)) if len(h) == 6 else fallback
    except ValueError:
        return fallback


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1])


def _len(v):
    return math.hypot(v[0], v[1])


def _lerp(a, b, k):
    return (a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k)


class PhotoBodyError(Exception):
    pass


def turn_head(img, cx, R, theta, strips=48):
    """Turns a front-view head picture by about theta radians towards +x (three-quarter view): the face slides
    towards +x, the far half is squeezed, the near half stretched. The outline of the head stays exactly where it
    is in the photo (the photo has no side of the head to show), so there are no cut edges.
    Output column u (-1 .. 1 across the head) shows source column u - s (1 - u^2)."""
    if abs(theta) < 0.01 or R < 4:
        return img
    W, H = img.size
    s = max(-0.45, min(0.45, 0.85 * math.sin(theta)))

    def src_x(xo):
        u = (xo - cx) / R
        if u < -1.0 or u > 1.0:
            return None
        return cx + R * (u - s * (1.0 - u * u))

    mesh = []
    x0 = max(0.0, cx - R)
    x1 = min(float(W), cx + R)
    step = (x1 - x0) / strips
    for i in range(strips):
        a_, b_ = int(round(x0 + i * step)), int(round(x0 + (i + 1) * step))
        if b_ <= a_:
            continue
        sa, sb = src_x(a_), src_x(b_)
        if sa is None or sb is None:
            continue
        mesh.append(((a_, 0, b_, H), (sa, 0, sa, H, sb, H, sb, 0)))
    if not mesh:
        return img
    out = img.transform((W, H), Image.MESH, mesh, resample=Image.BICUBIC)
    # keep what lies outside the head width (nothing should, but never lose pixels)
    if x0 > 0:
        out.paste(img.crop((0, 0, int(x0), H)), (0, 0))
    if x1 < W:
        out.paste(img.crop((int(x1), 0, W, H)), (int(x1), 0))
    return out


class PhotoPerson:
    def __init__(self, spec, ppu):
        self.spec = spec
        with open(spec["bodyInfo"], encoding="utf-8") as fh:
            info = json.load(fh)
        img = Image.open(spec["bodyImage"]).convert("RGBA")
        pose = {int(k): v for k, v in (info.get("pose") or {}).items()}
        face = info.get("face") or {}
        need = [12, 11, 24, 23]
        if any(i not in pose for i in need) or not face:
            raise PhotoBodyError("the photo has no shoulders / hips / face points")

        base = spec.get("base") or "man"
        self.base = base if base in BODY else "man"
        self.H = BODY[self.base][0]
        self.size = float(spec.get("size") or 1.0)

        # ---- scale: the whole person (head top .. foot bottom) is H body units
        bbox = img.getchannel("A").point(lambda v: 255 if v > 100 else 0).getbbox()
        if not bbox:
            raise PhotoBodyError("the cut-out photo is empty")
        top_y, foot_y = bbox[1], bbox[3]
        u = self.H / float(max(10, foot_y - top_y))  # body units per pixel
        # keep the sprites about as sharp as the drawn characters (smaller = faster)
        want = max(0.4, ppu * 1.2)
        k = want * u if (1.0 / u) > want * 1.15 else 1.0
        if k < 0.999:
            img = img.resize((max(1, int(img.width * k)), max(1, int(img.height * k))), Image.LANCZOS)
            pose = {i: [p[0] * k, p[1] * k, p[2]] for i, p in pose.items()}
            face = {n: ([v[0] * k, v[1] * k] if isinstance(v, list) else v * k) for n, v in face.items()}
            top_y, foot_y = top_y * k, foot_y * k
            u /= k
        self.img = img
        self.u = u
        self.ppu = 1.0 / u  # pixels per body unit of every part image
        self.P = lambda i: (pose[i][0], pose[i][1])
        self.vis = lambda i: i in pose and pose[i][2] >= 0.3 and 0 <= pose[i][0] < img.width and 0 <= pose[i][1] < img.height
        self.face = face
        hipL, hipR = self.P(24), self.P(23)
        self.hip_mid = _lerp(hipL, hipR, 0.5)
        self.cx, self.foot_y = self.hip_mid[0], foot_y
        self.alpha = img.getchannel("A")
        self.long_dress = info.get("garment") in ("long_one_piece", "top_long_skirt") or not info.get("legsSeparated", True)
        self.top_col = _hex(info.get("top"), (120, 120, 120))
        self.bottom_col = _hex(info.get("bottom"), self.top_col)
        self.skin = _hex(info.get("skin"), (205, 150, 110))

        self.leg_len = max(1.0, (self.foot_y - self.hip_mid[1]) * u)
        self.hip_y = -self.leg_len
        self.parts = {}
        self._head_cache = {}
        self._build()

    # ------------------------------------------------------------------ coordinates
    def body(self, p):
        """photo pixel -> body units"""
        return ((p[0] - self.cx) * self.u, (p[1] - self.foot_y) * self.u)

    def width_at(self, a, b, frac=0.5, cap=None, arm=False):
        """width of the person (alpha) across the bone a->b at fraction frac, in pixels"""
        m = _lerp(a, b, frac)
        d = _sub(b, a)
        n = _len(d) or 1.0
        px, py = -d[1] / n, d[0] / n
        cap = cap or n
        runs = []
        for sgn in (-1, 1):
            s = 0
            while s < cap:
                x, y = int(m[0] + sgn * px * s), int(m[1] + sgn * py * s)
                if not (0 <= x < self.img.width and 0 <= y < self.img.height) or self.alpha.getpixel((x, y)) < 100:
                    break
                s += 1
            runs.append(s)
        # an arm touching the body: one side runs on into the body -> trust the shorter side
        # (not for legs: the hip point is off-centre in the leg, and a wider leg piece only takes more trousers)
        w = 2 * min(runs) if arm and max(runs) > 1.6 * max(1, min(runs)) else sum(runs)
        return max(2.0, float(w))

    # ------------------------------------------------------------------ cutting
    def _straight_piece(self, joint, toward, capsules, pad_top, extra_bottom, half_w):
        """piece turned so joint->toward points straight down; capsules = [(a, b, half_width)] in photo px"""
        d = _sub(toward, joint)
        n = _len(d) or 1.0
        dx, dy = d[0] / n, d[1] / n
        # farthest point of the capsules along the bone
        reach = max(((p[0] - joint[0]) * dx + (p[1] - joint[1]) * dy) for a, b, _ in capsules for p in (a, b))
        W = int(2 * half_w + 4)
        H = int(pad_top + reach + extra_bottom + 4)
        pv = (W / 2.0, pad_top)
        # output (x, y) -> photo: joint + M (out - pv), M = [[dy, dx], [-dx, dy]] maps "down" to the bone
        a, b, c = dy, dx, joint[0] - (dy * pv[0] + dx * pv[1])
        e, f, g = -dx, dy, joint[1] - (-dx * pv[0] + dy * pv[1])
        piece = self.img.transform((W, H), Image.AFFINE, (a, b, c, e, f, g), resample=Image.BICUBIC)

        def to_out(p):
            q = _sub(p, joint)
            # inverse of M (rotation): M^T
            return (pv[0] + dy * q[0] - dx * q[1], pv[1] + dx * q[0] + dy * q[1])

        m = Image.new("L", (W, H), 0)
        dr = ImageDraw.Draw(m)
        for pa, pb, hw in capsules:
            oa, ob = to_out(pa), to_out(pb)
            dr.line([oa, ob], fill=255, width=max(1, int(2 * hw)))
            for o in (oa, ob):
                dr.ellipse((o[0] - hw, o[1] - hw, o[0] + hw, o[1] + hw), fill=255)
        m = m.filter(ImageFilter.GaussianBlur(1.0))
        piece.putalpha(ImageChops.multiply(piece.getchannel("A"), m))
        return piece, pv, to_out

    def _capsule_mask(self, capsules, grow=1.0):
        m = Image.new("L", self.img.size, 0)
        dr = ImageDraw.Draw(m)
        for a, b, hw in capsules:
            hw *= grow
            dr.line([a, b], fill=255, width=max(1, int(2 * hw)))
            for o in (a, b):
                dr.ellipse((o[0] - hw, o[1] - hw, o[0] + hw, o[1] + hw), fill=255)
        return m

    def _build(self):
        P, vis = self.P, self.vis
        f = self.face
        chin, top = tuple(f["chin"]), tuple(f["top"])
        fl = float(f.get("faceLen") or _len(_sub(chin, top)))
        fw = float(f.get("faceWidth") or fl * 0.8)
        self.face_len = fl
        sh = {s: P(SIDE[s]["sh"]) for s in SIDE}
        sw = _len(_sub(sh["L"], sh["R"]))

        # ---- arms: upper arm (shoulder -> elbow), forearm + hand (elbow -> hand tip)
        arm_caps = []
        self._arm = {}
        for s, ix in SIDE.items():
            if not (vis(ix["el"]) and vis(ix["wr"])):
                continue
            S, E, Wr = sh[s], P(ix["el"]), P(ix["wr"])
            lu, lf = _len(_sub(E, S)), _len(_sub(Wr, E))
            if lu < 4 or lf < 4:
                continue
            tu = min(max(self.width_at(S, E, 0.55, lu * 0.5, arm=True), lu * 0.16), lu * 0.48)
            tf = min(max(self.width_at(E, Wr, 0.5, lf * 0.5, arm=True), lf * 0.14), lf * 0.45)
            hand_pts = [P(i) for i in ix["hand"] if vis(i)]
            tip = max(hand_pts, key=lambda p: _len(_sub(p, E))) if hand_pts else _lerp(E, Wr, 1.3)
            if _len(_sub(tip, E)) < lf:
                tip = _lerp(E, Wr, 1.3)
            th = min(max(self.width_at(Wr, tip, 0.5, lf * 0.4, arm=True), tf), lf * 0.6)
            caps_u = [(S, E, tu * 0.6)]
            caps_f = [(E, Wr, tf * 0.6), (Wr, tip, th * 0.62)]
            arm_caps += caps_u + caps_f
            self._arm[s] = (S, E, Wr, tip, tu, tf, th, caps_u, caps_f)

        # ---- head: everything above the cut line under the chin
        cut_y = chin[1] + 0.12 * fl
        pivot = (chin[0], chin[1] + 0.32 * fl)
        hx0, hx1 = chin[0] - 1.7 * fw, chin[0] + 1.7 * fw
        head_m = Image.new("L", self.img.size, 0)
        ImageDraw.Draw(head_m).rectangle((hx0, 0, hx1, cut_y), fill=255)
        head_m = head_m.filter(ImageFilter.GaussianBlur(1.5))
        head_m = ImageChops.multiply(head_m, ImageChops.invert(self._capsule_mask(arm_caps, 1.1)))
        hb = (int(max(0, hx0)), 0, int(min(self.img.width, hx1)), int(min(self.img.height, cut_y + 4)))
        head = self.img.crop(hb)
        head.putalpha(ImageChops.multiply(head.getchannel("A"), head_m.crop(hb)))
        self.head_img = head
        self.head_box = hb
        # head turning: a cylinder around the head's middle, as wide as the head (from the cut-out outline)
        hbb = head.getchannel("A").point(lambda v: 255 if v > 100 else 0).getbbox()
        if hbb:
            self.head_cx, self.head_R = (hbb[0] + hbb[2]) / 2.0, (hbb[2] - hbb[0]) / 2.0
        else:
            self.head_cx, self.head_R = head.width / 2.0, head.width / 2.0
        self.head_pivot = (pivot[0] - hb[0], pivot[1] - hb[1])
        self.neck = self.body(pivot)

        # ---- torso (+ neck), arms removed: where an arm lay over the body, fill with the clothes colour
        hipL, hipR = P(SIDE["L"]["hip"]), P(SIDE["R"]["hip"])
        hip_w = _len(_sub(hipL, hipR))
        bottom = self.img.height if self.long_dress else self.hip_mid[1] + 0.12 * (self.foot_y - self.hip_mid[1])
        reg = Image.new("L", self.img.size, 0)
        dr = ImageDraw.Draw(reg)
        dr.rectangle((0, cut_y, self.img.width, bottom), fill=255)
        dr.rectangle((chin[0] - 0.45 * fw, cut_y - 0.2 * fl, chin[0] + 0.45 * fw, cut_y + 1), fill=255)  # neck overlap
        reg = reg.filter(ImageFilter.GaussianBlur(2))
        hull = Image.new("L", self.img.size, 0)
        out = 0.12 * sw
        ImageDraw.Draw(hull).polygon([
            (sh["L"][0] - out, sh["L"][1] - 0.1 * sw), (sh["R"][0] + out, sh["R"][1] - 0.1 * sw),
            (hipR[0] + 0.25 * hip_w, hipR[1]), (hipL[0] - 0.25 * hip_w, hipL[1])], fill=255)
        if self.long_dress:
            ImageDraw.Draw(hull).rectangle((hipL[0] - 0.6 * hip_w, hipL[1], hipR[0] + 0.6 * hip_w, self.img.height), fill=255)
        hull = hull.filter(ImageFilter.GaussianBlur(2))
        arms = self._capsule_mask(arm_caps, 1.15).filter(ImageFilter.GaussianBlur(2))
        arm_in = ImageChops.multiply(arms, hull)          # arm over the body -> fill
        # arm beside the body -> remove (a wider strip: outside the body there is only background to lose)
        arms_wide = self._capsule_mask(arm_caps, 1.6).filter(ImageFilter.GaussianBlur(2))
        arm_out = ImageChops.subtract(arms_wide, hull)
        a = ImageChops.multiply(self.alpha, reg)
        a = ImageChops.subtract(a, arm_out)
        fill_col = self.top_col + (255,)
        rgb = Image.composite(Image.new("RGBA", self.img.size, fill_col), self.img, arm_in)
        torso = rgb.copy()
        torso.putalpha(a)
        # full-size body with the arms taken off (the 3D realistic renderer paints the 3D torso from it)
        self.torso_full = rgb.copy()
        self.torso_full.putalpha(ImageChops.multiply(self.alpha, ImageChops.invert(arm_out)))
        tb = torso.getchannel("A").point(lambda v: 255 if v > 8 else 0).getbbox() or (0, 0, 2, 2)
        torso = torso.crop(tb)
        self.parts["torso"] = Part("torso", torso, (self.hip_mid[0] - tb[0], self.hip_mid[1] - tb[1]), self.ppu, None,
                                   (0.0, self.hip_y), 2)
        self.torso_whole = self.parts["torso"]   # (3D cartoon export uses the whole piece)
        if self.long_dress:
            # saree / long dress: split at the hips, so sitting can shorten the skirt (it drapes over the knees)
            hp = self.parts["torso"].pivot
            cut = int(max(4, min(torso.height - 4, hp[1])))
            over = max(3, int(0.02 * torso.height))
            top0 = max(0, cut - over)
            upper = torso.crop((0, 0, torso.width, min(torso.height, cut + over)))
            lower = torso.crop((0, top0, torso.width, torso.height))
            self.parts["torso"] = Part("torso", upper, hp, self.ppu, None, (0.0, self.hip_y), 2)
            self.parts["skirt"] = Part("skirt", lower, (hp[0], cut - top0), self.ppu, "torso", (0.0, self.hip_y), 2)

        # ---- resting angles: keep how this person naturally holds arms and legs (pieces are straightened, so the
        # animation adds these to its angles; "L" turns outward with +, "R" with -)
        self.rest_bias = {}

        def outward(a, b, sgn, lo, hi):
            d = _sub(b, a)
            ang = math.atan2(-d[0] if sgn > 0 else d[0], max(1e-6, d[1]))
            return sgn * max(lo, min(hi, ang))

        for s, (S, E, *_rest) in self._arm.items():
            sg = 1 if s == "L" else -1
            # the drawn rig already rests arms 0.06 outward
            self.rest_bias["uarm_" + s] = outward(S, E, sg, 0.06, 0.32) - sg * 0.06
        for s, ix in SIDE.items():
            if vis(ix["hip"]) and vis(ix["ank"]):
                sg = 1 if s == "L" else -1
                self.rest_bias["leg_" + s] = outward(P(ix["hip"]), P(ix["ank"]), sg, -0.05, 0.18)

        # ---- arms
        for s, (S, E, Wr, tip, tu, tf, th, caps_u, caps_f) in self._arm.items():
            lu = _len(_sub(E, S))
            up, pv, _ = self._straight_piece(S, E, caps_u, pad_top=0.75 * tu, extra_bottom=0.5 * tu, half_w=0.9 * tu)
            self.parts["uarm_" + s] = Part("uarm_" + s, up, pv, self.ppu, "torso", self.body(S), 3)
            lo, pv2, _ = self._straight_piece(E, Wr, caps_f, pad_top=0.6 * tf, extra_bottom=0.6 * th,
                                              half_w=0.9 * max(tf, th))
            self.parts["larm_" + s] = Part("larm_" + s, lo, pv2, self.ppu, "uarm_" + s, (0.0, lu * self.u), 4)

        # ---- legs (separate legs only; long clothes stay with the body)
        self.knee_px = {}
        self.leg_full = {}
        if not self.long_dress:
            for s, ix in SIDE.items():
                if not (vis(ix["knee"]) and vis(ix["ank"])):
                    continue
                Hp, K, A = P(ix["hip"]), P(ix["knee"]), P(ix["ank"])
                lt, ls = _len(_sub(K, Hp)), _len(_sub(A, K))
                if lt < 4 or ls < 4:
                    continue
                tt = min(max(self.width_at(Hp, K, 0.4, lt * 0.5), lt * 0.2), lt * 0.6)
                ts = min(max(self.width_at(K, A, 0.5, ls * 0.5), ls * 0.14), ls * 0.5)
                caps = [(Hp, K, tt * 0.58), (K, A, ts * 0.6)]
                foot = [P(i) for i in (ix["heel"], ix["toe"]) if vis(i)]
                ext = 0.25 * ts
                if foot:
                    caps.append((A, max(foot, key=lambda p: _len(_sub(p, A))), max(ts * 0.45, 4)))
                    for fp in foot:
                        caps.append((A, fp, max(ts * 0.42, 4)))
                    ext = max(ext, max(fp[1] for fp in foot) - A[1] + ts * 0.3)
                leg, pv, to_out = self._straight_piece(Hp, A, caps, pad_top=0.45 * tt, extra_bottom=ext,
                                                       half_w=0.75 * tt + 0.6 * _len(_sub(foot[0], A)) if foot else 0.75 * tt)
                # where the knee is in the straightened leg picture
                kn = to_out(K)
                self.knee_px[s] = kn
                self.leg_full[s] = Part("leg_" + s, leg, pv, self.ppu, None, self.body(Hp), 1)  # (3D cartoon export)
                # thigh (hip -> a little past the knee) + shin with foot on a knee joint
                ky = int(max(pv[1] + 4, min(leg.height - 4, kn[1])))
                over = max(2, int(0.06 * ts))
                thigh = leg.crop((0, 0, leg.width, min(leg.height, ky + over)))
                shin = leg.crop((0, max(0, ky - over), leg.width, leg.height))
                self.parts["leg_" + s] = Part("leg_" + s, thigh, pv, self.ppu, None, self.body(Hp), 1)
                self.parts["shin_" + s] = Part("shin_" + s, shin, (kn[0], ky - max(0, ky - over)), self.ppu, "leg_" + s,
                                               ((kn[0] - pv[0]) * self.u, (ky - pv[1]) * self.u), 1)

        # ---- folded legs for sitting (the clothes colour)
        lw = max(hip_w * 2.6, 40)
        lh = max(self.leg_len / self.u * 0.2, 12)
        lap = Image.new("RGBA", (int(lw + 8), int(lh + 8)), (0, 0, 0, 0))
        d = ImageDraw.Draw(lap)
        col = self.bottom_col if not self.long_dress else self.top_col
        d.ellipse((4, 4, lw + 4, lh + 4), fill=col + (255,), outline=tuple(int(c * 0.55) for c in col) + (255,), width=2)
        for fx in (0.3, 0.7):
            d.ellipse((lw * fx - lh * 0.25, lh * 0.55, lw * fx + lh * 0.25, lh * 0.95), fill=self.skin + (255,))
        self.parts["lap"] = Part("lap", lap, (lw / 2 + 4, 6), self.ppu, None, (0.0, self.hip_y), 2)

        # ---- face points inside the head image (talking + blinking)
        hb = self.head_box
        self.f_local = {n: (v[0] - hb[0], v[1] - hb[1]) for n, v in f.items() if isinstance(v, list)}

    # ------------------------------------------------------------------ head (talking + blinking)
    turnable = True   # the renderer may pass turn= (three-quarter view while walking)

    def head_image(self, eyes="open", mouth="X", expr="neutral", look=(2.0, 0.0), turn=0.0):
        op = MOUTH_OPEN.get(mouth, 0.3 if mouth not in ("X", "A") else 0.0)
        turn = round(float(turn), 1)
        if abs(turn) >= 0.05:
            key = ("turn", eyes if eyes in ("closed", "half") else "open", round(op, 1), turn)
            img = self._head_cache.get(key)
            if img is None:
                img = turn_head(self.head_image(eyes, mouth, expr, look), self.head_cx, self.head_R, turn)
                self._head_cache[key] = img
            return img
        key = (eyes if eyes in ("closed", "half") else "open", round(op, 1))
        img = self._head_cache.get(key)
        if img is not None:
            return img
        img = self.head_img.copy()
        fl = self.face_len
        L = self.f_local
        if op > 0 and "mouth" in L:
            m = L["mouth"]
            mw = _len(_sub(L.get("mouthL", m), L.get("mouthR", m))) or fl * 0.35
            gap = op * 0.075 * fl
            y0 = int(m[1])
            y1 = int(min(img.height, L["chin"][1] + 0.2 * fl))
            x0 = int(max(0, m[0] - 1.25 * mw))
            x1 = int(min(img.width, m[0] + 1.25 * mw))
            if y1 - y0 > 3 and x1 - x0 > 3:
                jaw = img.crop((x0, y0, x1, y1))
                jaw = jaw.resize((x1 - x0, int(y1 - y0 + gap)), Image.BICUBIC)
                # soft side edges so the stretched part blends into the cheeks
                fade = Image.new("L", jaw.size, 0)
                ImageDraw.Draw(fade).ellipse((0, -jaw.height, jaw.width, jaw.height), fill=255)
                fade = fade.filter(ImageFilter.GaussianBlur(max(1, jaw.width * 0.08)))
                jaw.putalpha(ImageChops.multiply(jaw.getchannel("A"), fade))
                img.alpha_composite(jaw, (x0, y0))
                d = ImageDraw.Draw(img)
                d.ellipse((m[0] - 0.42 * mw, m[1] - 0.15 * gap, m[0] + 0.42 * mw, m[1] + gap * 1.05),
                          fill=(70, 22, 24, 255))
                if op > 0.45:  # upper teeth
                    d.chord((m[0] - 0.3 * mw, m[1] - 0.15 * gap, m[0] + 0.3 * mw, m[1] + gap * 0.5), 180, 360,
                            fill=(235, 230, 220, 255))
        if eyes in ("closed", "half"):
            d = ImageDraw.Draw(img)
            for side in ("eyeL", "eyeR"):
                if side not in L:
                    continue
                c = L[side]
                ew = float(self.face.get(side + "w") or fl * 0.13)
                h = ew * (0.42 if eyes == "closed" else 0.22)
                lid_top = c[1] - ew * 0.35
                d.ellipse((c[0] - ew * 0.62, lid_top, c[0] + ew * 0.62, lid_top + 2 * h + ew * 0.1),
                          fill=self.skin + (255,))
                d.line([(c[0] - ew * 0.55, lid_top + 2 * h), (c[0] + ew * 0.55, lid_top + 2 * h)],
                       fill=(40, 28, 24, 255), width=max(1, int(ew * 0.08)))
        self._head_cache[key] = img
        return img

    def head_pivot_px(self):
        return self.head_pivot, self.ppu

    # ------------------------------------------------------------------ over-the-shoulder shots
    def back_image(self):
        """the listener seen from behind: the upper body as a dark, soft silhouette"""
        y1 = int(min(self.img.height, self.hip_mid[1]))
        up = self.img.crop((0, 0, self.img.width, max(2, y1)))
        dark = ImageEnhance.Brightness(up.convert("RGB")).enhance(0.28).convert("RGBA")
        dark.putalpha(up.getchannel("A"))
        bb = dark.getchannel("A").getbbox()
        return dark.crop(bb) if bb else dark

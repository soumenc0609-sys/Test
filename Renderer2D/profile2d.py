"""
Side view (profile) of a person for walking, running, entering and exiting - like the story channels,
where people walk across the screen in profile. Facing right; the renderer mirrors it.

Natural walking (not a sliding stick):
  * every leg has a thigh, a shin and a foot; the knee bends (2-bone inverse kinematics)
  * the walk cycle is driven by the distance travelled, so a planted foot never slides on the ground
  * heel strike -> foot flat -> heel lifts -> toe off -> swing with the knee lifted
  * the hips bob down at each step and up when the legs pass; the head stays steadier than the body
  * arms swing opposite to the legs with the elbows bending on the forward swing
  * the saree / dhoti / skirt sways with the legs; long hair follows with a small delay
  * running: longer stride, flight phase, forward lean, high knees and bent elbows
"""
import math

from draw import INK, Canvas, catmull, ellipse_pts, light, mix, rgba, shade
import people
from people import GOLD, Person
from rig import R, S, T, apply, blit, mul
import mocap  # 🏃 recorded human movement (the walk and the run): mocap.py

LIP = (150, 38, 62)


def smooth(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def ang_of(vx, vy):
    """rotation (rig convention) that turns the 'down' vector (0, 1) into (vx, vy)"""
    return math.atan2(-vx, vy)


_GROUND = {}


def ground_x(kind, mc):
    """👣 the recorded ankle, forward of the hip (leg lengths), with the foot NAILED to the ground while it stands on it.
    The recording's hips do not travel at one even speed (the pelvis turns, the body slows on every step), but the
    drawn body does: played as recorded, the standing foot crept forward about a tenth of a leg's length under every
    step ("skating"). So from heel strike to toe-off the ankle goes back under the hip exactly as fast as the body
    goes forward, and the swing through the air makes up the difference. Returns (list of N values, first and last
    moment of the contact as phases)."""
    got = _GROUND.get(kind)
    if got is None:
        N = len(mc["ankle"])
        S = mc["stride"]
        u = [a[0] for a in mc["ankle"]]
        v = [a[1] for a in mc["ankle"]]
        foot = mc["foot"]
        flat = [i for i in range(N) if v[i] < 0.012]
        if not flat:
            got = (u, 0.0, 0.0)
        else:
            i0 = i1 = flat[len(flat) // 2]
            while i0 - 1 >= 0 and v[i0 - 1] < 0.012:
                i0 -= 1
            while i1 + 1 < N and v[i1 + 1] < 0.012:
                i1 += 1
            while i0 - 1 >= 0 and v[i0 - 1] < 0.03:              # (the heel is down, the toes still up)
                i0 -= 1
            while i1 + 1 < N - 4 and v[i1 + 1] < 0.085 and foot[i1 + 1] > 0:      # (the heel lifts, the toes still down)
                i1 += 1
            c = sum(u[i] + S * i / N for i in range(i0, i1 + 1)) / (i1 - i0 + 1)
            out = list(u)
            for i in range(i0, i1 + 1):
                out[i] = c - S * i / N
            d1, d0 = out[i1] - u[i1], out[i0] - u[i0]
            n = (i0 + N) - i1
            for j in range(1, n):
                out[(i1 + j) % N] = u[(i1 + j) % N] + d1 + (d0 - d1) * smooth(j / n)
            got = (out, i0 / N, i1 / N)
        _GROUND[kind] = got
    return got


class ProfilePerson:
    def __init__(self, spec, ppu):
        self.p = Person(spec, ppu, build=False)
        self.ppu = ppu
        self.sprites = {}
        p = self.p
        self.L = p.leg_len
        self.thigh = self.L * 0.5
        self.shin = self.L * 0.478          # knee -> ankle
        self.ankle_h = self.L * 0.040
        self.foot_len = self.L * 0.22
        self.upper = p.arm_len * 0.48
        self.fore = p.arm_len * 0.52
        self.covered = p.outfit in ("saree", "royal", "robe", "lungi")
        self.baby = p.base == "baby"
        self.toddler = p.base == "toddler"
        # the comic caricature look in side view (reference4): round belly, big round eye, big nose, flat colours
        self.comic = people.LOOK == "comic" and not p.little
        self._hips = {}
        self._leg_style()
        self._build()

    # ------------------------------------------------------------------ one-piece legs
    def _leg_style(self):
        """colours / widths of the legs. A leg is drawn every frame as ONE smooth shape from the hip over a rounded
        knee to the ankle (before, thigh and shin were two separate pictures and the trousers looked like two
        pieces with a seam and corners at the knee)."""
        p = self.p
        o = p.outfit
        lw = 32 if not p.child else 23
        if p.base in ("fatman", "fatwoman"):
            lw *= 1.3
        if self.comic:
            lw *= 1.25
        self.lw = lw
        trousers = o in ("kurta", "salwar", "shirt", "uniform", "vest")
        self.leg_col = p.bottom if trousers else p.skin
        # cloth over the upper leg: (colour, how far down the leg it reaches 0..1, width factor)
        self.leg_cloth = None
        if o == "shorts":
            self.leg_cloth = (p.bottom, 0.40, 1.12)
        elif o == "dhoti":
            self.leg_cloth = (p.bottom, 0.70, 1.45)
        elif o == "jhabla":
            self.leg_cloth = (p.bottom, 0.22, 1.3)

    @staticmethod
    def _path(pts, n_seg=8):
        out = []
        for i in range(len(pts) - 1):
            (x0, y0), (x1, y1) = pts[i], pts[i + 1]
            for s in range(n_seg):
                t = s / n_seg
                out.append((x0 + (x1 - x0) * t, y0 + (y1 - y0) * t))
        out.append(pts[-1])
        return out

    def _leg_outline(self, hip, knee, ank, wfun, upto=1.0):
        """polygon round the leg centre line hip -> rounded knee -> ankle; wfun(u) = width at u (0 hip .. 1 ankle)"""
        def lerp(a, b, t):
            return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
        ux, uy = knee[0] - hip[0], knee[1] - hip[1]
        ln = math.hypot(ux, uy) or 1.0
        top = (hip[0] - ux / ln * 40, hip[1] - uy / ln * 40)       # starts a little above the hip joint (under the shirt)
        a, c = lerp(hip, knee, 0.78), lerp(knee, ank, 0.22)
        line = self._path([top, a], 8)[:-1]
        from draw import bezier
        line += bezier(a, knee, c, steps=10)[:-1]
        line += self._path([c, ank], 8)
        # arc length parameter
        acc = [0.0]
        for i in range(1, len(line)):
            acc.append(acc[-1] + math.hypot(line[i][0] - line[i - 1][0], line[i][1] - line[i - 1][1]))
        total = acc[-1] or 1.0
        keep = [i for i in range(len(line)) if acc[i] / total <= upto + 1e-6]
        if keep[-1] < len(line) - 1 and upto < 1.0:
            keep.append(keep[-1] + 1)
        left, right = [], []
        for j, i in enumerate(keep):
            x, y = line[i]
            i0, i1 = max(0, i - 1), min(len(line) - 1, i + 1)
            dx, dy = line[i1][0] - line[i0][0], line[i1][1] - line[i0][1]
            l2 = math.hypot(dx, dy) or 1.0
            nx, ny = -dy / l2, dx / l2
            w = wfun(acc[i] / total) / 2
            left.append((x + nx * w, y + ny * w))
            right.append((x - nx * w, y - ny * w))
        return left + right[::-1]

    def _draw_leg(self, dst, root, hip, knee, ank, k, alpha):
        lw = self.lw
        # thigh wide at the top, narrower at the knee, a calf, slim at the ankle
        def w_leg(u):
            if u < 0.5:
                return lw * (2.35 - 0.72 * smooth(u / 0.5))
            if u < 0.74:
                return lw * (1.63 + 0.16 * math.sin(math.pi * (u - 0.5) / 0.24))
            return lw * (1.63 - 0.6 * smooth((u - 0.74) / 0.26))
        pts = [hip, knee, ank]
        pad = lw * 2.5 + 60
        x0, y0 = min(q[0] for q in pts) - pad, min(q[1] for q in pts) - pad
        x1, y1 = max(q[0] for q in pts) + pad, max(q[1] for q in pts) + pad
        scale = max(0.05, math.hypot(root[0], root[3]))
        c = Canvas((x0, y0, x1, y1), scale, 2)
        leg = self._leg_outline(hip, knee, ank, w_leg)
        col = shade(self.leg_col, k)
        c.poly(leg, col, INK, 2.0)
        # a soft fold line behind the knee and a darker back edge (like the cel shading of the other parts)
        if self.leg_col is self.p.bottom:
            c.clipped(leg, lambda l: l.line([knee, (knee[0] - 14, knee[1] + 26)], rgba(shade(col, 0.62)), 2.2))
        if self.leg_cloth:
            ccol, upto, wk = self.leg_cloth
            cloth = self._leg_outline(hip, knee, ank, lambda u: w_leg(u) * wk, upto)
            c.poly(cloth, shade(ccol, k), INK, 2.0)
            if self.p.outfit == "dhoti":
                c.clipped(cloth, lambda l: l.line([(hip[0] + 6, hip[1]), ((hip[0] + knee[0]) / 2 + 10, (hip[1] + knee[1]) / 2),
                                                    (knee[0] + 4, knee[1])], rgba(shade(ccol, 0.6 * k)), 1.3))
        img = c.result().convert("RGBa")
        blit(dst, img, mul(root, mul(T(x0, y0), S(1.0 / scale))), alpha)

    def _draw_frock(self, dst, root, hip_y, legs, turn, run, alpha):
        """👗 the skirt of a frock while its wearer walks or runs, drawn for this moment (2026-11-29, the user: "when she
        runs her frock does not go with her running - it looks fixed, like a banner"): it hangs from the waist of the
        leaning body, its front edge is carried out by the thigh in front, its back edge by the thigh behind, and in a
        run the cloth trails a little behind. (It was one stiff bell that only tilted.)"""
        p = self.p
        col, acc = p.top, p.accent
        lw = self.lw
        dep = max(44, p.sw * 0.58)
        d_w = p.waist_y - p.hip_y
        wx, wy = apply(mul(T(0, hip_y), R(turn)), 0, d_w)             # the waist, on the leaning body
        hem = hip_y + 130.0

        def thigh_x(leg):
            kx, ky = leg[5]
            k = (hem - hip_y) / max(1.0, ky - hip_y)
            return kx * min(1.3, k)
        tx = [thigh_x(legs["near"]), thigh_x(legs["far"])]
        f, b = max(tx), min(tx)
        trail = (0.30 if run else 0.10) * dep
        fx = max(dep * 1.05, f + lw * 1.5) - trail * 0.3
        bx = min(-dep * 1.0, b - lw * 1.5) - trail
        mid = hip_y + (hem - hip_y) * 0.45
        cloth = catmull([(wx - dep * 0.9, wy), (wx + dep * 0.9, wy), ((wx + dep + fx) / 2 + dep * 0.12, mid), (fx, hem - 6),
                         ((fx + bx) / 2, hem + 8), (bx, hem - 2), ((wx - dep + bx) / 2 - dep * 0.10, mid)], True, 6)
        x0, x1 = min(q[0] for q in cloth) - 30, max(q[0] for q in cloth) + 30
        y0, y1 = wy - 30, hem + 40
        scale = max(0.05, math.hypot(root[0], root[3]))
        c = Canvas((x0, y0, x1, y1), scale, 2)
        c.poly(cloth, col, INK, 2.0)
        c.clipped(cloth, lambda l: l.poly([(x0, y0), (wx - dep * 0.3, y0), ((wx + bx) / 2, y1), (x0, y1)], shade(col, 0.84), None, 0))
        c.clipped(cloth, lambda l: l.poly([(x0, hem - 26), (x1, hem - 26), (x1, y1), (x0, y1)], acc, None, 0))
        # two folds from the waist toward the knee in front
        for k in range(2):
            c.clipped(cloth, lambda l, k=k: l.line(catmull([(wx + dep * (0.2 + 0.3 * k), wy + 20), ((wx + fx) / 2 + dep * (0.1 + 0.2 * k), mid),
                                                              (fx - dep * (0.5 - 0.25 * k), hem - 30)], False, 5), rgba(shade(col, 0.7)), 1.3))
        img = c.result().convert("RGBa")
        blit(dst, img, mul(root, mul(T(x0, y0), S(1.0 / scale))), alpha)

    def _draw_lungi(self, dst, root, hip_y, legs, alpha):
        """the lungi of a walker, drawn for this moment: from the waist down round both legs - the front edge follows
        the knee and ankle of the leg in front, the back edge those of the leg behind; checks, a darker hem, the
        rolled waist and two folds running to the front foot, as on the standing drawing"""
        p = self.p
        bot = p.bottom
        lw = self.lw
        dep = max(44, p.sw * 0.58)
        wy = p.waist_y + (hip_y - p.hip_y)
        hy = hip_y
        ankles = [legs["near"][2], legs["far"][2]]
        knees = [legs["near"][5], legs["far"][5]]
        fx, bx = max(a[0] for a in ankles), min(a[0] for a in ankles)
        kf, kb = max(k[0] for k in knees), min(k[0] for k in knees)
        ky = (knees[0][1] + knees[1][1]) / 2
        hem = -46.0
        front = [(dep * 0.92, wy + 6), (dep * 1.0, hy), (max(dep * 0.98, kf + lw * 1.2), ky), (max(dep * 0.85, fx + lw * 1.0), hem)]
        back = [(min(-dep * 0.8, bx - lw * 0.95), hem), (min(-dep * 0.95, kb - lw * 1.15), ky), (-dep * 0.98, hy), (-dep * 0.92, wy + 6)]
        cloth = catmull(front + back, True, 6)
        x0, x1 = min(q[0] for q in cloth) - 40, max(q[0] for q in cloth) + 40
        y0, y1 = wy - 50, hem + 50
        scale = max(0.05, math.hypot(root[0], root[3]))
        c = Canvas((x0, y0, x1, y1), scale, 2)
        c.poly(cloth, bot, INK, 2.2)
        dark, lite = shade(bot, 0.7), light(bot, 0.3)

        def checks(l):
            gx = int(math.floor(x0 / 34.0)) * 34
            for x in range(gx, int(x1) + 34, 34):
                l.line([(x, y0), (x, y1)], rgba(dark, 150), 5)
                l.line([(x + 12, y0), (x + 12, y1)], rgba(lite, 120), 1.6)
            for y in range(int(wy), int(y1), 34):
                l.line([(x0, y), (x1, y)], rgba(dark, 150), 5)
                l.line([(x0, y + 12), (x1, y + 12)], rgba(lite, 120), 1.6)
        c.clipped(cloth, checks)
        # the side away from the light, and the darker hem
        c.clipped(cloth, lambda l: l.poly([(x0, y0), (-dep * 0.25, y0), (bx - lw * 0.2, y1), (x0, y1)], shade(bot, 0.82), None, 0))
        c.clipped(cloth, lambda l: l.poly([(x0, hem - 22), (x1, hem - 22), (x1, y1), (x0, y1)], shade(bot, 0.6), None, 0))
        # two folds from the tuck at the waist towards the foot in front
        for k in range(2):
            c.clipped(cloth, lambda l, k=k: l.line(catmull([(dep * 0.45 + k * 16, wy + 40), ((dep * 0.6 + kf) / 2 + k * 14, ky),
                                                              (fx + lw * 0.3 + k * 12, hem - 8)], False, 6), rgba(shade(bot, 0.5)), 1.3))
        # the rolled waist with its tuck
        c.poly(catmull([(-dep * 0.94, wy - 2), (dep * 0.94, wy - 2), (dep * 0.96, wy + 22), (-dep * 0.96, wy + 22)], True, 4),
               shade(bot, 0.85), INK, 1.8)
        c.poly(catmull([(dep * 0.62, wy + 6), (dep * 0.98, wy + 4), (dep * 0.94, wy + 46), (dep * 0.74, wy + 40)], True, 5),
               shade(bot, 0.78), INK, 1.4)
        img = c.result().convert("RGBa")
        blit(dst, img, mul(root, mul(T(x0, y0), S(1.0 / scale))), alpha)

    def _draw_hem(self, dst, root, hip_y, legs, ph, alpha):
        """👕 the tail of a shirt / kurta on a walker, drawn for this moment. The cloth hangs from the waist and the
        thighs push it: its front edge goes out with the thigh in front, its back edge with the thigh behind, and
        the hem swings a beat after the legs. (It was part of the stiff body picture: a board hanging in front of
        the walking legs, like an apron.)"""
        p = self.p
        o = p.outfit
        tail = {"kurta": 74.0, "salwar": 74.0, "shirt": 34.0, "vest": 34.0, "uniform": 26.0}.get(o)
        if tail is None:
            return
        col = p.top
        lw = self.lw
        dep = max(44, p.sw * 0.58)
        dy = hip_y - p.hip_y
        wy, hy = p.waist_y + dy, hip_y
        hem = hy + tail

        def thigh_x(side):
            knee = legs[side][5]
            return knee[0] * min(1.0, tail / max(1.0, knee[1] - hip_y))
        xs = [thigh_x("near"), thigh_x("far")]
        lag = 0.10 * tail * math.sin(4 * math.pi * ph - 0.9)            # the hem swings a little after the step
        k = 1.12 if o in ("kurta", "salwar") else 1.0
        fx = dep * 0.9 * k + 0.95 * max(0.0, max(xs)) + max(0.0, lag)      # (the thigh in front pushes the cloth out)
        bx = -dep * 0.95 * k + 0.8 * min(0.0, min(xs)) + min(0.0, lag)
        cloth = catmull([(-dep * 0.86, wy), (dep * 0.8, wy - 6), (dep * 0.92, hy - 10), (fx, hem - 4), (fx - 10, hem + 4),
                         ((fx + bx) / 2, hem + 7 + lag * 0.3), (bx + 8, hem + 4), (bx, hem - 6), (-dep * 0.96, hy - 10)], True, 6)
        x0, x1 = min(q[0] for q in cloth) - 30, max(q[0] for q in cloth) + 30
        y0, y1 = wy - 40, hem + 40
        scale = max(0.05, math.hypot(root[0], root[3]))
        c = Canvas((x0, y0, x1, y1), scale, 2)
        c.poly(cloth, col, None, 0)
        # inked round the sides and the hem only: at the waist the cloth is the shirt itself
        c.line(catmull([(dep * 0.92, hy - 10), (fx, hem - 4), (fx - 10, hem + 4), ((fx + bx) / 2, hem + 7 + lag * 0.3), (bx + 8, hem + 4),
                        (bx, hem - 6), (-dep * 0.96, hy - 10)], False, 6), INK, 2.0)
        if not self.comic and o not in ("kurta", "salwar"):
            c.clipped(cloth, lambda l: l.poly([(x0, y0), (-dep * 0.2, y0), (-dep * 0.3, y1), (x0, y1)], shade(col, 0.82), None, 0))
        # the folds the front thigh pulls into the cloth
        for i in range(2):
            c.clipped(cloth, lambda l, i=i: l.line(catmull([(dep * (0.3 + 0.25 * i), wy + 14), ((dep * 0.5 + max(xs)) / 2 + 10 * i, hy + tail * 0.3),
                                                              (max(xs) + lw * (0.3 + 0.45 * i), hem - 2)], False, 5), rgba(shade(col, 0.62)), 1.3))
        img = c.result().convert("RGBa")
        blit(dst, img, mul(root, mul(T(x0, y0), S(1.0 / scale))), alpha)

    def _draw_long_cloth(self, dst, root, hip_y, legs, ph, alpha):
        """👗 a saree / robe on a walker, drawn for this moment: it hangs from the waist and reaches the ground over
        both feet - wide when the legs are apart, narrow as they pass - with the border along the hem, the shaded
        back half and folds pulled toward the foot in front. Only the toes of the front foot show."""
        p = self.p
        col, acc = p.bottom, getattr(p, "accent", p.top)
        dep = max(44, p.sw * 0.58)
        dy = hip_y - p.hip_y
        wy, hy = p.waist_y + dy, hip_y
        ax = [legs["near"][2][0], legs["far"][2][0]]
        lag = 10.0 * math.sin(4 * math.pi * ph - 0.9)                      # the hem swings a beat after the step
        fx = max(dep * 1.25, max(ax) + self.foot_len * 0.42) + max(0.0, lag)
        bx = min(-dep * 1.15, min(ax) - self.foot_len * 0.32) + min(0.0, lag)
        cloth = catmull([(-dep * 0.95, wy + 10), (dep * 0.9, wy + 10), (dep * 1.05, hy), ((fx + dep) / 2, hy * 0.5), (fx - 6, -30), (fx, -6),
                         ((fx + bx) / 2, -2 + abs(lag) * 0.2), (bx, -6), (bx + 6, -30), ((bx - dep) / 2, hy * 0.5), (-dep * 1.02, hy)], True, 8)
        x0, x1 = min(q[0] for q in cloth) - 30, max(q[0] for q in cloth) + 30
        y0, y1 = wy - 30, 30
        scale = max(0.05, math.hypot(root[0], root[3]))
        c = Canvas((x0, y0, x1, y1), scale, 2)
        c.poly(cloth, col, INK, 2.2)
        c.clipped(cloth, lambda l: l.poly([(x0, y0), (-dep * 0.25, y0), ((bx + fx) / 2 - dep * 0.5, y1), (x0, y1)], shade(col, 0.82), None, 0))
        if p.outfit in ("saree", "royal"):
            c.clipped(cloth, lambda l: l.poly([(x0, -46), (x1, -46), (x1, y1), (x0, y1)], acc, None, 0))
            c.clipped(cloth, lambda l: l.line([(x0, -46), (x1, -46)], INK, 1.3))
        for i in range(3):                                                  # folds from the waist toward the front foot
            c.clipped(cloth, lambda l, i=i: l.line(catmull([(dep * (0.2 + 0.2 * i), wy + 30), ((dep * 0.5 + fx) / 2 - 26 + 16 * i, hy * 0.5),
                                                              (fx - 46 + 18 * i, -50)], False, 6), rgba(shade(col, 0.8)), 2.0))
        blit(dst, c.result().convert("RGBa"), mul(root, mul(T(x0, y0), S(1.0 / scale))), alpha)

    def _hip_y(self, ph, run, stride, standing=None):
        """hip height that keeps the leg(s) carrying the weight almost straight (~9 degrees at the knee).
        Before, the hips were a fixed height a little too low for the legs, so the knees were always bent
        15-40 degrees and the person looked as if about to sit down."""
        r = (self.thigh + self.shin) * 0.997
        if standing is not None:
            return max(ay - math.sqrt(max(1.0, r * r - ax * ax)) for ax, ay in standing)
        key = (run, round(stride, 1))
        tab = self._hips.get(key)
        if tab is None:
            N = 160
            raw = []
            for i in range(N):
                lims = []
                for off in (0.0, 0.5):
                    ax, ay, _, planted = self._leg_target((i / N + off) % 1.0, run, stride)
                    # (both legs count, also the one in the air: the hips must already be low enough for the leg
                    # that is about to land to reach its heel strike - else they dropped with a jolt at every step)
                    if planted or not run:
                        lims.append(ay - math.sqrt(max(1.0, r * r - ax * ax)))
                raw.append(max(lims) if lims else None)
            known = [v for v in raw if v is not None]
            low = max(known)
            raw = [low if v is None else v for v in raw]
            # smooth the curve (moving average round the cycle) but never higher than the legs reach
            # (first the lowest the legs allow among the neighbouring moments, then the average of that: smooth AND
            # within reach. Averaging first and cutting at the reach afterwards left a sharp corner at every heel
            # strike - with a real-length stride the hips dropped 1.9% of the leg's length from one moment to the next.)
            w = 5
            dil = [max(raw[(i + j) % N] for j in range(-w, w + 1)) for i in range(N)]
            tab = [sum(dil[(i + j) % N] for j in range(-w, w + 1)) / (2 * w + 1) for i in range(N)]
            self._hips[key] = tab
        N = len(tab)
        f = (ph % 1.0) * N
        i = int(f)
        t = f - i
        return tab[i % N] * (1 - t) + tab[(i + 1) % N] * t

    def _run_hip(self, ph, stride):
        """hip height of a runner: up in the two flight phases of a cycle - but never higher than the leg on the
        ground can reach (it was a fixed curve: the carrying leg was asked to be longer than it is)"""
        L = self.L
        y = -(0.975 * L + 0.045 * L * (1.8 if self.toddler else 1.0) * abs(math.sin(2 * math.pi * ph)))
        r = (self.thigh + self.shin) * 0.997
        for off in (0.0, 0.5):
            ax, ay, _, planted = self._leg_target((ph + off) % 1.0, True, stride)
            if planted:
                y = max(y, ay - math.sqrt(max(1.0, r * r - ax * ax)))
        return y

    def _add(self, name, c, pivot, head=False):
        img = c.result().convert("RGBa")
        self.sprites[name] = (img, c.origin_px(*pivot), head)

    # ------------------------------------------------------------------ parts
    def _build(self):
        p = self.p
        hs = p.hs
        o = p.outfit
        skin, top, bot, acc = p.skin, p.top, p.bottom, p.accent
        hy, wy, sh = p.hip_y, p.waist_y, p.sh_y
        dep = max(44, p.sw * 0.58)
        if p.base in ("fatman", "fatwoman"):
            dep *= 1.18          # (a fat body is thick from the side too, not only in front)
        L = self.L
        bust = 22 if p.female and not p.child else 0
        # (🫃 a fat body from the side: the belly well out in front - 40 was a slim man with a full shirt)
        # (2026-11-21: the round woman got 34 and walked past as a slim woman in side view)
        belly = 92 if p.base == "fatman" else (74 if p.base == "fatwoman" else 0)
        if self.comic and not p.child:
            belly += 34 if p.female else 62       # the caricature's round belly, seen from the side

        # ---- upper body (pivot at the hip joint)
        c = Canvas((-300, -p.H - 40, 320, 60), self.ppu, 3)
        neck = [(-14 * hs, p.chin_y - 16), (16 * hs, p.chin_y - 16), (20 * hs, sh + 6), (-18 * hs, sh + 6)]
        c.poly(neck, skin, INK, 2.0)
        body = catmull([(-dep * 0.7, sh), (dep * 0.6, sh - 4), (dep * 0.95 + bust, sh + 80), (dep * 0.75 + belly, wy - 20),
                        (dep * 0.85 + belly * 1.2, hy - 30), (dep * 0.9, hy + 30), (-dep * 0.95, hy + 30), (-dep * 0.85, wy),
                        (-dep * 0.95, sh + 70)], True, 8)
        bare = o in ("loincloth", "none")
        bcol = skin if bare else (acc if o == "vest" else top)     # vest: the T-shirt underneath has the accent colour
        c.poly(body, bcol, INK, 2.2)
        if not self.comic:
            c.clipped(body, lambda l: l.poly([(-300, -2000), (-dep * 0.2, -2000), (-dep * 0.3, 100), (-300, 100)], shade(bcol, 0.82), None, 0))
        if o == "vest":
            # seen from the side the vest covers the chest in front, the back and everything below the deep armhole;
            # its open front edge shows a strip of the T-shirt
            def vest(l):
                for poly in ([(dep * 0.22, sh - 30), (400, sh - 30), (400, hy + 90), (dep * 0.22, hy + 90)],
                             [(-400, sh + 118), (400, sh + 118), (400, hy + 90), (-400, hy + 90)],
                             [(-400, sh - 30), (-dep * 0.36, sh - 30), (-dep * 0.36, sh + 130), (-400, sh + 130)]):
                    l.poly(poly, top, None, 0)
                l.poly([(-400, -2000), (-dep * 0.2, -2000), (-dep * 0.3, 100), (-400, 100)], shade(top, 0.82), None, 0)
                l.poly([(dep * 0.86, sh + 20), (400, sh + 20), (400, hy + 90), (dep * 0.9, hy + 90)], acc, None, 0)
            c.clipped(body, vest)
            c.line([(dep * 0.84, sh + 26), (dep * 0.9, hy + 24)], INK, 1.6)
            c.line([(dep * 0.22, sh - 4), (dep * 0.22, sh + 116), (-dep * 0.36, sh + 128), (-dep * 0.36, sh - 4)], INK, 1.4)
            c.line([(dep * 0.35, wy + 12), (dep * 0.65, wy + 8)], shade(top, 0.55), 2.0)       # pocket
        if o == "jhabla":
            sm = catmull([(-dep * 0.9, sh + 10), (dep * 0.9, sh + 10), (dep * 1.25, hy + L * 0.1), (-dep * 1.25, hy + L * 0.1)], True, 6)
            c.poly(sm, top, INK, 2.0)
            c.clipped(sm, lambda l: l.poly([(-400, hy + L * 0.1 - 12), (400, hy + L * 0.1 - 12), (400, hy + 200), (-400, hy + 200)],
                                           acc, None, 0))
        if o in ("kurta", "salwar", "royal"):
            kur = catmull([(-dep * 0.95, sh + 60), (dep * 0.95 + bust * 0.5, sh + 60), (dep * 1.05 + belly, hy), (dep * 1.12, hy + 70),
                           (-dep * 1.08, hy + 70), (-dep * 1.0, hy)], True, 6)
            c.poly(kur, top, INK, 2.0)
            c.line([(dep * 0.75, sh + 20), (dep * 0.8, wy)], shade(top, 0.6), 1.4)
        if o == "saree":
            pallu = catmull([(dep * 0.6, sh - 4), (dep * 0.95, sh + 60), (dep * 0.6, wy), (-dep * 1.5, wy + 120), (-dep * 1.35, sh + 120),
                             (-dep * 0.8, sh)], True, 8)
            c.poly(pallu, bot, INK, 2.0)
            c.line(catmull([(dep * 0.6, sh - 4), (-dep * 0.8, sh), (-dep * 1.35, sh + 120), (-dep * 1.5, wy + 120)], False, 8), rgba(acc), 10)
        if "gamchha" in p.extras:
            c.poly(catmull([(-dep * 0.7, sh + 4), (dep * 0.4, sh), (dep * 0.2, sh + 40), (-dep * 0.9, sh + 140), (-dep * 1.1, sh + 120)], True, 6),
                   (226, 70, 60), INK, 1.6)
        self._add("torso", c, (0, hy))

        # ---- skirt / dhoti / kurta tail (pivot at the waist so it can sway with the legs)
        if o == "saree" or o in ("royal", "robe"):
            c = Canvas((-300, wy - 40, 340, 60), self.ppu, 3)
            fb = belly * 0.75 if p.base in ("fatman", "fatwoman") else 0.0     # the cloth goes round a fat belly
            skirt = catmull([(-dep * 0.95, wy + 10), (dep * 0.9 + fb * 0.8, wy + 10), (dep * 1.05 + fb, hy), (dep * 1.32 + fb * 0.4, -24), (dep * 1.4, -4),
                             (-dep * 1.25, -4), (-dep * 1.18, -24), (-dep * 1.02, hy)], True, 8)
            c.poly(skirt, bot, INK, 2.2)
            c.clipped(skirt, lambda l: l.poly([(-400, -2000), (-dep * 0.25, -2000), (-dep * 0.4, 100), (-400, 100)], shade(bot, 0.82), None, 0))
            if o in ("saree", "royal"):
                c.clipped(skirt, lambda l: l.poly([(-400, -44), (400, -44), (400, 40), (-400, 40)], acc, None, 0))
                c.clipped(skirt, lambda l: l.line([(-400, -44), (400, -44)], INK, 1.3))
            # (the folds stay INSIDE the cloth and are soft: four thin dark lines ran out past the edge of the skirt and
            # hung beside the walking figure as loose lines)
            c.clipped(skirt, lambda l: [l.line(catmull([(dep * 0.30 + k * 14, wy + 30), (dep * 0.48 + k * 16, hy + 140), (dep * 0.62 + k * 16, -48)], False, 6),
                                               shade(bot, 0.82), 2.0) for k in range(3)])
            self._add("skirt", c, (0, wy + 10))
        elif o == "lungi":
            c = Canvas((-300, wy - 40, 340, 60), self.ppu, 3)
            skirt = catmull([(-dep * 0.95, wy + 6), (dep * 0.95, wy + 6), (dep * 1.05, hy), (dep * 1.12, -60), (dep * 1.14, -32),
                             (-dep * 1.08, -32), (-dep * 1.06, -60), (-dep * 1.0, hy)], True, 8)
            c.poly(skirt, bot, INK, 2.2)
            dark, lite = shade(bot, 0.7), light(bot, 0.3)

            def checks(l):
                for x in range(-300, 340, 34):
                    l.line([(x, wy - 40), (x, 60)], rgba(dark, 150), 5)
                    l.line([(x + 12, wy - 40), (x + 12, 60)], rgba(lite, 120), 1.6)
                for y in range(int(wy), 60, 34):
                    l.line([(-400, y), (400, y)], rgba(dark, 150), 5)
                    l.line([(-400, y + 12), (400, y + 12)], rgba(lite, 120), 1.6)
            c.clipped(skirt, checks)
            c.clipped(skirt, lambda l: l.poly([(-400, -2000), (-dep * 0.25, -2000), (-dep * 0.4, 100), (-400, 100)], shade(bot, 0.82), None, 0))
            c.clipped(skirt, lambda l: l.poly([(-400, -54), (400, -54), (400, 40), (-400, 40)], shade(bot, 0.6), None, 0))
            c.poly(catmull([(-dep * 1.0, wy - 2), (dep * 1.0, wy - 2), (dep * 1.02, wy + 24), (-dep * 1.02, wy + 24)], True, 4),
                   shade(bot, 0.85), INK, 1.8)
            c.poly(catmull([(dep * 0.7, wy + 6), (dep * 1.05, wy + 4), (dep * 1.0, wy + 50), (dep * 0.8, wy + 44)], True, 5),
                   shade(bot, 0.78), INK, 1.4)
            c.clipped(skirt, lambda l: [l.line(catmull([(dep * 0.4 + k * 16, wy + 40), (dep * 0.55 + k * 16, hy + 140), (dep * 0.66 + k * 14, -60)], False, 6),
                                               shade(bot, 0.6), 1.6) for k in range(2)])
            self._add("skirt", c, (0, wy + 10))
        elif o == "frock":
            c = Canvas((-300, wy - 40, 340, hy + 200), self.ppu, 3)
            fr = catmull([(-dep * 0.9, wy), (dep * 0.9, wy), (dep * 1.7, hy + 130), (-dep * 1.6, hy + 130)], True, 6)
            c.poly(fr, top, INK, 2.0)
            c.clipped(fr, lambda l: l.poly([(-400, hy + 105), (400, hy + 105), (400, hy + 140), (-400, hy + 140)], acc, None, 0))
            self._add("skirt", c, (0, wy))

        # ---- legs: thigh (pivot hip), shin (pivot knee), foot (pivot ankle); near and far
        lw = 32 if not p.child else 23
        if p.base in ("fatman", "fatwoman"):
            lw *= 1.3
        trousers = o in ("kurta", "salwar", "shirt", "uniform", "vest")
        for side, k in (("far", 0.8), ("near", 1.0)):
            # thigh
            c = Canvas((-150, -60, 150, self.thigh + 60), self.ppu, 3)
            th = self.thigh
            if not self.covered:
                col = bot if trousers or o in ("shorts",) else skin
                if o == "dhoti":
                    col = bot
                w0 = lw * (1.55 if o == "dhoti" else 1.0)
                wb = lw * (1.25 if o == "dhoti" else 0.8)
                c.poly(catmull([(-w0, -20), (w0 * 1.05, -20), (w0 * 0.95, th * 0.6), (wb, th + 6), (-wb, th + 6), (-w0 * 0.95, th * 0.6)],
                               True, 6), shade(col, k), INK, 2.0)
                c.circle(0, th, lw * 0.8, shade(col, k), None, 0)
                if o == "jhabla":
                    c.poly(catmull([(-w0 * 1.3, -24), (w0 * 1.35, -24), (w0 * 1.3, th * 0.42), (-w0 * 1.2, th * 0.45)], True, 4),
                           shade(bot, k), INK, 1.8)
                if o == "dhoti":
                    c.line(catmull([(lw * 0.3, 0), (lw * 0.6, th * 0.5), (lw * 0.2, th)], False, 6), shade(bot, 0.6 * k), 1.2)
            self._add("thigh_" + side, c, (0, 0))
            # shin
            c = Canvas((-150, -60, 150, self.shin + 60), self.ppu, 3)
            sn = self.shin
            if not self.covered or True:
                if trousers:
                    col = bot
                else:
                    col = skin
                cw = lw * 0.8
                c.poly(catmull([(-cw, -4), (cw, -4), (cw * 0.95, sn * 0.35), (cw * 0.62, sn), (-cw * 0.62, sn), (-cw * 0.8, sn * 0.4)], True, 6),
                       shade(col, k), INK, 1.9)
                c.circle(0, 0, cw * 0.98, shade(col, k), None, 0)
                if o == "dhoti":
                    # the dhoti covers the upper shin
                    c.poly([(-lw * 1.25, -24), (lw * 1.25, -24), (lw * 1.05, sn * 0.42), (-lw * 1.0, sn * 0.46)], shade(bot, k), INK, 1.8)
                    c.line([(-lw * 0.2, 0), (lw * 0.1, sn * 0.4)], shade(bot, 0.6 * k), 1.0)
                if self.covered and o == "saree":
                    c.circle(0, sn - 18, cw * 0.7, (200, 30, 40), None, 0)   # anklet / alta hint
            self._add("shin_" + side, c, (0, 0))
            # foot (pointing right, pivot at the ankle)
            c = Canvas((-120, -60, self.foot_len + 120, 80), self.ppu, 3)
            fl = self.foot_len
            ah = self.ankle_h
            # 👣 the foot from the side, as feet are: a round heel, the arch, the ball, the toes in front (the big toe
            # with its nail) - bare, in an open chappal (the sole under the foot, a strap over it), or in a shoe.
            # (Every foot was one brown wedge.)
            wear = p.footwear() if hasattr(p, "footwear") else ("bare" if (self.covered or p.little) else "chappal")
            sk = shade(skin, k)
            if wear in ("shoe", "juti"):
                col = (38, 34, 34) if (wear == "shoe" and o == "uniform") else ((96, 56, 32) if wear == "shoe" else (150, 60, 40))
                tip = (fl * 0.95, ah * 0.55) if wear == "shoe" else (fl * 1.02, -ah * 0.25)
                shoe = catmull([(-fl * 0.32, -ah * 0.6), (fl * 0.2, -ah * 1.15), (fl * 0.62, -ah * 0.45), tip, (fl * 0.8, ah),
                                (fl * 0.2, ah), (-fl * 0.34, ah)], True, 6)
                c.poly(shoe, shade(col, k), INK, 1.8)
                c.clipped(shoe, lambda l: l.poly([(-fl, ah * 0.72), (fl * 2, ah * 0.72), (fl * 2, ah * 2), (-fl, ah * 2)], shade(col, k * 0.55), None, 0))
                c.line(catmull([(-fl * 0.2, -ah * 0.75), (fl * 0.05, -ah * 0.5), (fl * 0.3, -ah * 0.85)], False, 4), shade(col, 0.5), 1.4)
                c.line(catmull([(fl * 0.55, -ah * 0.1), (fl * 0.72, ah * 0.1), (fl * 0.8, ah * 0.4)], False, 4), rgba(light(col, 0.4), 170), 1.6)
            else:
                if wear == "chappal":
                    c.poly(catmull([(-fl * 0.36, ah * 0.78), (fl * 0.9, ah * 0.78), (fl * 0.96, ah * 0.95), (fl * 0.9, ah * 1.12),
                                    (-fl * 0.36, ah * 1.12), (-fl * 0.4, ah * 0.95)], True, 4), shade((98, 60, 36), k), INK, 1.4)
                base = ah * (0.8 if wear == "chappal" else 1.0)
                # the small toes behind the big one show as two rounds along the front edge
                for tx, tr in ((fl * 0.76, 0.2), (fl * 0.66, 0.18)):
                    c.ellipse(tx, base - ah * 0.34, fl * 0.07, ah * tr, sk, INK, 1.1)
                foot = catmull([(-fl * 0.26, -ah * 0.5), (fl * 0.22, -ah * 1.1), (fl * 0.52, -ah * 0.42), (fl * 0.74, -ah * 0.02),
                                (fl * 0.8, base - ah * 0.2), (fl * 0.66, base), (fl * 0.38, base), (fl * 0.12, base - ah * 0.2),
                                (-fl * 0.14, base), (-fl * 0.3, base - ah * 0.1), (-fl * 0.34, base - ah * 0.7)], True, 6)
                c.poly(foot, sk, INK, 1.8)
                # the big toe at the front, with its nail; the ankle bone
                c.ellipse(fl * 0.8, base - ah * 0.26, fl * 0.1, ah * 0.3, sk, INK, 1.2)
                c.poly([(fl * 0.6, base - ah * 0.5), (fl * 0.78, base - ah * 0.5), (fl * 0.76, base - ah * 0.06), (fl * 0.6, base - ah * 0.06)], sk, None, 0)
                c.ellipse(fl * 0.84, base - ah * 0.36, fl * 0.04, ah * 0.11, light(sk, 0.3), None, 0)
                c.line(catmull([(-fl * 0.02, -ah * 0.7), (fl * 0.08, -ah * 0.5), (-fl * 0.02, -ah * 0.3)], False, 4), shade(sk, 0.62), 1.0)
                if wear == "chappal":
                    c.line(catmull([(fl * 0.7, base - ah * 0.05), (fl * 0.5, -ah * 0.3), (fl * 0.16, base - ah * 0.05)], False, 5),
                           rgba(shade((70, 40, 24), k)), max(3.0, ah * 0.2))
                elif o == "saree" and not p.old:
                    c.line(catmull([(-fl * 0.3, base - ah * 0.2), (fl * 0.1, base - ah * 0.05), (fl * 0.7, base - ah * 0.05)], False, 5),
                           rgba((196, 26, 40)), 2.4)       # alta along the sole's edge
            self._add("foot_" + side, c, (0, 0))

        # ---- arms: upper arm (pivot shoulder) + forearm with hand (pivot elbow)
        aw = 23 if not p.child else 18
        if self.comic:
            aw *= 1.3
        long_sleeve = o in ("kurta", "salwar", "royal", "uniform") and not p.child
        for side, k in (("far", 0.8), ("near", 1.0)):
            ua = self.upper
            c = Canvas((-120, -70, 120, ua + 60), self.ppu, 3)
            c.poly(catmull([(-aw, -14), (aw, -14), (aw * 0.88, ua), (-aw * 0.88, ua)], True, 4), shade(skin, k), INK, 2.0)
            c.circle(0, ua, aw * 0.86, shade(skin, k), None, 0)
            if o not in ("loincloth", "none", "robe", "lungi"):
                sl = ua + 4 if long_sleeve else ua * 0.5
                if o == "saree":
                    sl = ua * 0.42
                scol = acc if o == "vest" else top          # under a vest the sleeve is the T-shirt's
                c.poly(catmull([(-aw * 1.25, -26), (0, -34), (aw * 1.25, -26), (aw * 1.2, sl), (-aw * 1.2, sl)], True, 6), shade(scol, k), INK, 2.0)
            self._add("uarm_" + side, c, (0, 0))
            fa = self.fore
            holds = side == "near" and ("oar" in p.extras or "gun" in p.extras)
            if holds:
                c = Canvas((-200, -60 - 0.66 * p.H, 220, fa + 90 + 0.5 * p.H), self.ppu, 3)
                p._held_behind(c, fa - 6 + aw * 0.9, aw)
            else:
                c = Canvas((-120, -60, 140, fa + 90), self.ppu, 3)
            c.circle(0, 0, aw * 0.84, shade(skin, k), None, 0)
            c.poly(catmull([(-aw * 0.86, 0), (aw * 0.86, 0), (aw * 0.6, fa - 8), (-aw * 0.6, fa - 8)], True, 4), shade(skin, k), None, 0)
            c.line([(-aw * 0.86, 0), (-aw * 0.6, fa - 8)], INK, 2.0)
            c.line([(aw * 0.86, 0), (aw * 0.6, fa - 8)], INK, 2.0)
            if long_sleeve:
                c.poly(catmull([(-aw * 1.1, -6), (aw * 1.1, -6), (aw * 1.05, fa - 36), (-aw * 1.05, fa - 36)], True, 4), shade(top, k), INK, 1.8)
            if p.female and not p.child and not p.ghost:
                cols = [(250, 250, 245), (200, 24, 36)] if o == "saree" and not p.old else [GOLD]
                for i, colr in enumerate(cols):
                    c.line([(-aw * 0.8, fa - 22 - i * 9), (aw * 0.8, fa - 22 - i * 9)], rgba(shade(colr, k)), 6)
            # ✋ the hand from the side: the back of the hand, the fingers hanging together and curling a little
            # forward (the index finger in front, the others showing behind it), the thumb lying along the palm.
            # (It was a small mitten with a bump.)
            sk = shade(skin, k)
            hu = (p._hu(aw * 1.26) if hasattr(p, "_hu") else aw * 1.2) * 0.78
            y0 = fa - 8
            if hasattr(p, "_finger"):
                for dx, ln, lean in ((-0.34, 0.86, 0.3), (-0.1, 1.0, 0.36), (0.16, 1.04, 0.42)):
                    p._finger(c, dx * hu, y0 + hu * 1.0, dx * hu + lean * hu, y0 + hu * (1.0 + ln), hu * 0.2, hu * 0.15, sk, creases=(0.5,))
            palm = catmull([(-aw * 0.6, y0 - 2), (aw * 0.6, y0 - 2), (hu * 0.62, y0 + hu * 0.5), (hu * 0.56, y0 + hu * 1.12),
                            (-hu * 0.5, y0 + hu * 1.12), (-hu * 0.6, y0 + hu * 0.5)], True, 6)
            c.poly(palm, sk, INK, 1.6)
            c.poly([(-hu * 0.42, y0 + hu * 0.9), (hu * 0.46, y0 + hu * 0.9), (hu * 0.44, y0 + hu * 1.2), (-hu * 0.42, y0 + hu * 1.2)], sk, None, 0)
            if hasattr(p, "_finger"):
                p._finger(c, hu * 0.42, y0 + hu * 0.3, hu * 0.78, y0 + hu * 1.2, hu * 0.23, hu * 0.16, sk, creases=(0.55,))
            # (🦯 the walking stick is no longer part of the hand's drawing - it was a short twig swinging with the arm.
            # It is drawn each frame from the hand down to the ground: see draw())
            self._add("larm_" + side, c, (0, 0))

        # ---- long hair that trails behind (pivot at the neck)
        if p.female and p.hair not in ("bun", "braid", "pigtails", "short", "bald", "tiki", "spiky", "curly"):
            c = Canvas((-200, -140, 80, 420), self.ppu * hs, 3)
            down = min(360, (p.waist_y - p.head_c[1]) / hs)
            hp = catmull([(-10, -96), (30, -86), (6, -40), (-24, 60), (-40, down * 0.6), (-60, down), (-104, down - 20), (-110, down * 0.5),
                          (-96, 40), (-80, -50), (-58, -86)], True, 8)
            c.poly(hp, p.haircol, INK, 2.0)
            for x0 in (-50, -70, -90):
                c.line(catmull([(x0 * 0.5, 0), (x0, down * 0.5), (x0 - 10, down - 30)], False, 6), light(p.haircol, 0.15), 1.6)
            nx, ny = (p.neck[0] - p.head_c[0]) / hs, (p.neck[1] - p.head_c[1]) / hs
            self.sprites["hair_back"] = (c.result().convert("RGBa"), c.origin_px(nx - 8, ny), True)

        for mouth in ("X", "open"):
            self._head(mouth)

    def _head(self, mouth):
        p = self.p
        hs = p.hs
        f = p.face
        c = Canvas((-110, -130, 110, 130), self.ppu * hs, 3)
        skin = p.skin
        hair = p.haircol
        if p.hair == "bun":
            c.circle(-62, -52, 30, hair, INK, 2.0)
        elif p.hair in ("pigtails", "braid"):
            # the tail of hair behind the head, tied with a ribbon (side view: one is seen) - without it a girl with
            # pigtails had short hair as soon as she walked
            long = 122 if p.hair == "braid" else 96
            c.poly(catmull([(-50, -34), (-78, -22), (-92, 30), (-88, long - 20), (-74, long), (-62, long - 30), (-58, 20), (-46, -6)], True, 6),
                   hair, INK, 2.0)
            c.poly([(-84, -14), (-56, -22), (-52, -8), (-80, 0)], (232, 190, 60), INK, 1.4)
        jaw = 8 if f.get("male") else 0
        outline = catmull([(-56, -40), (-46, -76), (-10, -94), (30, -86), (48, -60), (52, -30), (56, -14), (64, 10), (66, 16),
                           (58, 22), (56, 30), (60, 36), (54, 42), (56, 50), (48, 62 + jaw * 0.3), (30, 66 + jaw * 0.5),
                           (10, 62 + jaw * 0.3), (-8, 50), (-30, 40), (-50, 10)], True, 8)
        if self.comic:
            # a round chubby head: full cheek and a soft double chin instead of the lean profile
            outline = catmull([(-58, -36), (-48, -76), (-10, -96), (30, -88), (50, -62), (54, -30), (56, -8), (58, 14),
                               (60, 30), (58, 46), (48, 64), (26, 74), (2, 72), (-22, 62), (-46, 40), (-58, 6)], True, 8)
        c.poly(outline, skin, INK, 2.2)
        if not self.comic:
            c.clipped(outline, lambda l: l.poly(catmull([(-80, -100), (-10, -100), (-20, 0), (0, 70), (-80, 70)], True, 6), shade(skin, 0.82), None, 0))
        c.ellipse(-12, 6, 10 * (1.5 if self.comic else 1), 18 * (1.4 if self.comic else 1), skin, INK, 1.6)
        ex, ey = 30, -6
        brow_col = hair if sum(hair) < 600 else (180, 180, 176)
        lip = mix(skin, LIP, 0.55) if f.get("male") else LIP
        if self.comic:
            # the big round eye of the caricature, a small pupil looking ahead, a heavy brow, and the big nose
            ex, ey = 30, -18
            c.circle(ex, ey, 15, (252, 252, 250), INK, 1.7)
            c.circle(ex + 6, ey + 1, 6, f.get("iris", (60, 36, 24)), INK, 0.9)
            c.circle(ex + 6, ey + 1, 3.2, (12, 8, 8), None, 0)
            c.circle(ex + 4.4, ey - 1, 1.4, (255, 255, 255), None, 0)
            c.brush(catmull([(ex - 16, ey - 20), (ex, ey - 27), (ex + 17, ey - 21)], False, 6), 5.0, 1.2, color=brow_col)
            c.poly(catmull([(50, -6), (62, 0), (78, 12), (82, 24), (74, 34), (60, 34), (52, 26)], True, 6), skin, INK, 2.0)
            c.brush(catmull([(62, 31), (67, 28), (71, 31)], False, 4), 0.6, 0.6, 1.4)
            if mouth == "open":
                c.poly(catmull([(34, 46), (58, 44), (60, 56), (48, 64), (36, 58)], True, 5), (70, 18, 22), INK, 1.4)
                c.poly([(36, 46), (58, 45), (58, 50), (37, 51)], (250, 248, 240), None, 0)
            else:
                c.brush(catmull([(36, 50), (48, 54), (60, 48)], False, 6), 1.2, 1.2, 2.0)
        if not self.comic:
            c.poly(catmull([(ex - 10, ey), (ex - 2, ey - 6), (ex + 9, ey - 3), (ex + 11, ey + 1), (ex + 2, ey + 4)], True, 5), (252, 252, 250), None, 0)
            c.circle(ex + 4, ey - 1, 4.4, (60, 36, 24), None, 0)
            c.circle(ex + 3, ey - 2.4, 1.2, (255, 255, 255), None, 0)
            c.brush(catmull([(ex - 12, ey - 1), (ex - 2, ey - 8), (ex + 10, ey - 4), (ex + 14, ey)], False, 6), 1.0, 2.6, 2.8)
            c.brush(catmull([(ex - 14, ey - 18), (ex, ey - 24), (ex + 14, ey - 20)], False, 6), 3.6, 0.8, color=brow_col)
            c.brush(catmull([(54, 16), (58, 20), (56, 22)], False, 4), 0.8, 0.8)
        if self.comic:
            pass
        elif mouth == "open":
            c.poly(catmull([(50, 32), (58, 31), (57, 40), (50, 41)], True, 4), (70, 18, 22), INK, 1.2)
        else:
            c.poly(catmull([(50, 32), (58, 31), (60, 35), (56, 38), (58, 41), (52, 43)], True, 4), lip, None, 0)
            c.line([(48, 37), (59, 37)], INK, 1.0)
        if p.hair == "tuft":
            c.poly(catmull([(-54, -36), (-50, -74), (-14, -96), (26, -90), (44, -70), (20, -76), (-10, -76), (-36, -56)], True, 8),
                   hair, INK, 1.6)
            c.brush(catmull([(0, -94), (-4, -114), (10, -122), (18, -110), (8, -104)], False, 6), 5.0, 1.0, 6.0, hair)
        elif p.hair not in ("bald", "tiki", "none") and p.base != "monkey":
            c.poly(catmull([(-58, -30), (-54, -76), (-14, -100), (28, -94), (50, -66), (46, -56), (20, -70), (-10, -66), (-30, -40),
                            (-40, -10)], True, 8), hair, INK, 2.0)
        else:
            c.poly(catmull([(-56, -20), (-50, 10), (-36, 4), (-40, -20)], True, 4), hair, INK, 1.4)
        if "mustache" in p.extras:
            if self.comic:
                c.poly(catmull([(40, 36), (62, 34), (68, 42), (44, 46), (34, 44)], True, 5), hair, INK, 1.2)
            else:
                # (a full moustache, as in front view: it was a thin dash that could not be seen in the picture)
                c.poly(catmull([(38, 24), (58, 22), (66, 30), (62, 40), (50, 33), (38, 32)], True, 5), hair, INK, 1.0)
        if any(k in p.extras for k in ("beard", "longbeard")):
            c.poly(catmull([(-6, 40), (54, 44), (56, 70), (30, 90 if "longbeard" in p.extras else 76), (0, 70)], True, 6), hair, INK, 1.6)
        if "bandana" in p.extras:
            acc = p.accent
            dk = shade(acc, 0.72)
            c.poly(catmull([(-50, 4), (-70, -6), (-84, 10), (-76, 34), (-62, 24), (-50, 22)], True, 5), dk, INK, 1.4)
            band = catmull([(-52, 2), (10, 6), (52, 2), (70, 14), (66, 30), (62, 50), (52, 74), (36, 96), (20, 80), (-10, 56),
                            (-40, 34)], True, 8)
            c.poly(band, acc, INK, 2.0)
            c.clipped(band, lambda l: l.poly([(-90, -10), (-6, -10), (0, 120), (-90, 120)], dk, None, 0))
            for k in range(2):
                c.line(catmull([(20 + k * 16, 20), (30 + k * 10, 50), (34 + k * 4, 80)], False, 6), shade(acc, 0.55), 1.0)
            for (x, y) in ((-20, 30), (30, 30), (44, 62), (10, 50)):
                c.circle(x, y, 2.6, light(acc, 0.7), None, 0)
        if f.get("kajal_dot"):
            c.circle(40, -44, 5, (22, 18, 18), None, 0)
        if f.get("sindoor"):
            c.brush([(10, -82), (24, -90)], 3.4, 2.0, color=(196, 20, 30))
        if f.get("bindi"):
            c.circle(50, -36, 3.4, (200, 18, 34), None, 0)
        if f.get("earrings"):
            c.circle(-12, 28, 4, GOLD, INK, 0.8)
        if f.get("glasses"):
            c.ellipse(32, -6, 13, 10, None, rgba((60, 40, 30)), 1.6)
            c.line([(19, -6), (-6, -4)], rgba((60, 40, 30)), 1.4)
        if "crown" in p.extras:
            # 👑 the king's crown seen from the side (2026-11-21): the same crown as in front view - a gold band with
            # points and red stones - so a king can walk and run in side view and stay the king. (It was one round
            # gold lump, and because of that anybody with a crown was kept in front view: running, he slid sideways
            # facing the camera with bare legs swinging out beside the cloth.)
            c.poly([(-52, -58), (-58, -116), (-38, -94), (-22, -128), (-4, -98), (14, -130), (30, -98), (50, -118), (48, -68)], GOLD, INK, 1.8)
            c.line([(-52, -68), (48, -78)], rgba(shade(GOLD, 0.7)), 2.0)
            for jx, jy in ((-30, -80), (-2, -84), (26, -88)):
                c.circle(jx, jy, 4.5, (200, 30, 60), INK, 0.8)
        elif "turban" in p.extras or "cap" in p.extras:
            col = p.accent
            c.poly(catmull([(-60, -40), (-50, -100), (0, -118), (44, -100), (52, -60), (0, -66)], True, 6), col, INK, 2.0)
        if p.hair == "tiki":
            c.poly(catmull([(-30, -88), (-40, -108), (-26, -116), (-20, -92)], True, 4), hair, INK, 1.2)
        nx, ny = (p.neck[0] - p.head_c[0]) / hs, (p.neck[1] - p.head_c[1]) / hs
        self.sprites["head_" + mouth] = (c.result().convert("RGBa"), c.origin_px(nx - 8, ny), True)

    # ------------------------------------------------------------------ walk cycle
    def _leg_target(self, ph, run, stride):
        """ankle position relative to the hip (x forward), foot angle, for leg phase ph in [0, 1)"""
        mc = None if self.toddler else mocap.cycle("run" if run else "walk")
        if mc:
            # 🏃 the recorded leg: where the ankle is under the hip and how the foot tips, at this moment of the stride.
            # Scaled so that the foot covers exactly the ground the body moves over (it must not slide), and - under a
            # saree or a lungi - lifted less, as cloth lets it.
            u, v = mocap.at(mc["ankle"], ph)
            L = self.L
            kx = stride / max(1e-6, mc["stride"] * L)
            low = 0.45 if self.covered else 1.0
            ang = mocap.at(mc["foot"], ph) * (0.7 if self.covered else 0.9)
            return u * L * kx, -self.ankle_h - v * L * low * min(1.0, 0.4 + kx), max(-0.55, min(1.05, ang)), v < 0.012
        stance = 0.36 if run else 0.6
        rng = stride * stance              # how far the foot travels under the body while planted
        L = self.L
        if ph < stance:
            s = ph / stance
            x = rng / 2 - rng * s
            y = -self.ankle_h
            if s < 0.15:
                ang = -0.32 * (1 - s / 0.15)                   # heel strike: toes up
                y -= self.foot_len * 0.28 * math.sin(-ang)      # keep the heel on the ground
            elif s > 0.7:
                lift = (s - 0.7) / 0.3
                ang = 0.75 * lift                                # heel lifts, roll onto the toes
                y -= self.foot_len * 0.55 * math.sin(ang) * 0.62
                x -= self.foot_len * 0.12 * lift
            else:
                ang = 0.0
            return x, y, ang, True
        s = (ph - stance) / (1 - stance)
        e = smooth(s)
        x = -rng / 2 + rng * e
        lift = (0.20 if run else (0.04 if self.covered else 0.075)) * L
        y = -self.ankle_h - lift * math.sin(math.pi * min(1.0, s * 1.15))
        ang = 0.75 * (1 - smooth(s * 2.2)) - 0.32 * smooth((s - 0.6) / 0.4)
        # the swing begins exactly where the foot left the ground (heel up, on its toes) and ends exactly where the
        # heel comes down (toes up): before, the ankle jumped at both ends of every step - found by motion_check.py
        w0 = 1.0 - smooth(min(1.0, s / 0.3))
        y -= self.foot_len * 0.55 * math.sin(0.75) * 0.62 * w0
        x -= self.foot_len * 0.12 * w0
        y -= self.foot_len * 0.28 * math.sin(0.32) * smooth((s - 0.6) / 0.4)
        return x, y, ang, False

    def _nail(self, ph, run, stride):
        """👣 how far the whole leg (hip joint, knee, ankle) sits forward of the body's middle at leg phase ph, so that
        the foot on the ground stays exactly where it stands (see ground_x). The leg keeps its recorded shape; it is
        the hip joint that goes a little forward with the leg in front and back with the leg behind - as a real
        pelvis turns with every step."""
        mc = None if self.toddler else mocap.cycle("run" if run else "walk")
        if not mc:
            return 0.0
        fixed = mocap.at(ground_x("run" if run else "walk", mc)[0], ph)
        return (fixed - mocap.at(mc["ankle"], ph)[0]) * stride / max(1e-6, mc["stride"])

    def _ik(self, hip, ankle):
        """thigh and shin directions for a hip and an ankle point; the knee bends forward (+x)"""
        a, b = self.thigh, self.shin
        dx, dy = ankle[0] - hip[0], ankle[1] - hip[1]
        d = math.hypot(dx, dy)
        d = min(d, (a + b) * 0.999)
        d = max(d, abs(a - b) + 1)
        ux, uy = dx / max(1e-6, math.hypot(dx, dy)), dy / max(1e-6, math.hypot(dx, dy))
        cosA = (a * a + d * d - b * b) / (2 * a * d)
        sinA = math.sqrt(max(0.0, 1 - cosA * cosA))
        # perpendicular pointing forward (+x)
        nx, ny = uy, -ux
        if nx < 0:
            nx, ny = -nx, -ny
        kx = hip[0] + ux * a * cosA + nx * a * sinA
        ky = hip[1] + uy * a * cosA + ny * a * sinA
        ax, ay = hip[0] + ux * d, hip[1] + uy * d
        return (kx, ky), ang_of(kx - hip[0], ky - hip[1]), ang_of(ax - kx, ay - ky), (ax, ay)

    def stride(self, run=False):
        """ground covered in one full cycle (two steps), in this body's own units - the ONE measure for the legs
        (_leg_target), the hips and the review (motion_check): a planted foot stays put only when the body moves
        exactly this far per cycle. (dist given to draw() must be in the same units: stage distance / drawn size.)"""
        L = self.L
        stride = (1.75 if run else (0.62 if self.covered else 0.92)) * L
        if self.toddler:
            stride *= 0.72          # short, quick toddling steps
        # 🏃 a RECORDED person's walk / run (mocap.py): its stride is a real one - nearly two leg lengths, about 1.3
        # steps a second at walking pace. (The hand-made walk took steps half as long, twice as often: a shuffle.)
        mc = None if self.toddler else mocap.cycle("run" if run else "walk")
        if mc:
            stride = mc["stride"] * L * (0.6 if run else (0.5 if self.covered else 0.9))
        if "stick" in (getattr(self.p, "extras", None) or ()) and not run and not self.toddler:
            stride *= 0.8           # 🦯 leaning on a stick: shorter steps
        return stride

    # ------------------------------------------------------------------ draw one frame
    def draw(self, dst, root, t, action, talking, mouth, alpha=1.0, dist=None, speed=1.0, starting=False):
        """(starting: this is the beginning of a walk - while the speed is still low the body is setting off, not
        coming to a stop)"""
        p = self.p
        if self.baby:
            return self._crawl(dst, root, t, action, talking, mouth, alpha, dist, speed)
        run = action in ("run", "chase")
        L = self.L
        mc = None if self.toddler else mocap.cycle("run" if run else "walk")
        self._mc = mc
        stride = self.stride(run)
        # 🦯 (2026-11-29, the user: "when dadu walks with his lathi … an old man or old lady should take the stick this
        # way and walk") Somebody with a walking stick leans on it: the stick is as long as the leg, its foot is put
        # on the ground a little ahead together with the OPPOSITE foot, stays there while the body passes it, and is
        # lifted and carried forward again with that foot's next step; the hand rides on its top, the elbow a little
        # bent behind; the back is bent forward over it and the steps are shorter.
        stick_on = "stick" in (getattr(p, "extras", None) or ()) and not run and not self.toddler
        # (the shorter steps with a stick are part of stride(): the feet and the ground it covers stay one measure)
        if dist is None:
            dist = t * (650 if run else 300)
        ph = (dist / stride) % 1.0
        moving = speed > 0.05
        # 🚶 setting off and stopping: the stride grows out of standing and closes into it again (g: 0 standing … 1 the
        # full stride). The legs used to jump from standing to the full split of a stride in one frame, hold it while
        # the body gathered speed, and at the end freeze in mid-stride and snap together.
        g = smooth(min(1.0, speed / 0.8)) if moving else 0.0

        # hips: lower when both feet are on the ground, higher when the legs pass
        hip_h = (0.975 if run else 1.012) * L
        bob = (0.045 if run else 0.022) * L * (1.8 if self.toddler else 1.0)
        if run:
            hip_off = -bob * abs(math.sin(2 * math.pi * ph))      # flight phases
        else:
            hip_off = bob * 0.5 * (1 + math.cos(4 * math.pi * ph))
        if not moving:
            hip_off = 0
        if run:
            hip_y = self._run_hip(ph, stride) if moving else None
        else:
            hip_y = self._hip_y(ph, run, stride) if moving else None
        hip_stand = self._hip_y(0, False, stride, standing=[(8, -self.ankle_h), (-14, -self.ankle_h)])
        if hip_y is None:
            # standing in profile: legs straight under the body (not knees bent as if about to sit)
            hip_y = hip_stand
        elif g < 1.0:
            hip_y = hip_stand + (hip_y - hip_stand) * g
        lean = (0.17 if run else 0.04) if moving else 0.0
        if mc and moving:
            lean += (mocap.at(mc["lean"], ph) - mc["lean0"]) * 1.2      # the trunk leans and rights itself with every step
        lean *= g if moving else 1.0
        sway = (0.012 if not self.toddler else 0.05) * math.sin(4 * math.pi * ph) if moving else 0.0
        stick = None
        if stick_on:
            lean += 0.10 if moving else 0.06                      # bent forward over the stick
            if moving:
                # (the far foot: the stick goes with it. Ahead of the body nearly the whole step: put down in front, it
                # is lifted again as the body comes level with it - a stick left trailing behind the heel would trip
                # its owner)
                # 👣 … and while it stands on the ground it STANDS: its foot went along at 0.55 of the far foot's way,
                # so it was dragged forward over the ground at nearly half the walker's speed for the whole step.
                # Now: down in front with the far foot's heel, fixed there while the body walks up to it, then lifted
                # and carried forward for the rest of the stride.
                sp = (ph + 0.5) % 1.0
                x0 = 0.42 * L
                hold = min(0.55, 0.5 * L / max(1.0, stride))
                if sp < hold:
                    tip = (x0 - stride * sp, 0.0)
                else:
                    s_ = (sp - hold) / (1.0 - hold)
                    tip = (x0 - stride * hold * (1.0 - smooth(s_)), -0.06 * L * math.sin(math.pi * s_))
                tip = (0.30 * L + (tip[0] - 0.30 * L) * g, tip[1] * g)
            else:
                tip = (0.30 * L, 0.0)
            s_len = 1.0 * L
            hx0, hy0 = 0.27 * L, -0.97 * L                          # where the hand rests: in front of the hip
            vx, vy = hx0 - tip[0], hy0 - tip[1]
            vn = max(1.0, math.hypot(vx, vy))
            hand = (tip[0] + vx / vn * s_len, tip[1] + vy / vn * s_len)
            knob = (tip[0] + vx / vn * (s_len + 0.07 * L), tip[1] + vy / vn * (s_len + 0.07 * L))
            stick = (tip, hand, knob)

        def put(name, m):
            spr = self.sprites.get(name)
            if not spr:
                return
            img, (px, py), head = spr
            ppu = self.ppu * (p.hs if head and not p.little else 1.0) / (getattr(p, "head_k", 1.0) if head else 1.0)
            if head and self.comic:
                ppu /= 1.14         # the side-view head as big as the front-view one it turns into
            blit(dst, img, mul(m, mul(S(1.0 / ppu), T(-px, -py))), alpha)

        hip = (0.0, hip_y)
        legs = {}
        hipx = {}
        for side, off in (("near", 0.0), ("far", 0.5)):
            lph = (ph + off) % 1.0
            if moving:
                ax, ay, fang, planted = self._leg_target(lph, run, stride)
            else:
                ax, ay, fang, planted = (8 if side == "near" else -14), -self.ankle_h, 0.0, True
            nx = self._nail(lph, run, stride) if moving else 0.0      # 👣 (the planted foot stays put)
            if moving and g < 1.0:
                # (the first / the last step: from standing out to the stride and back. The foot that has to travel -
                # the one going out in front when setting off, the one left behind when stopping - is lifted over
                # the ground on its way.)
                sx_ = 8 if side == "near" else -14
                travels = (ax > sx_) if starting else (ax < sx_)
                ax, nx, fang = sx_ + (ax - sx_) * g, nx * g, fang * g
                ay = -self.ankle_h + (ay + self.ankle_h) * g - (0.05 * L * math.sin(math.pi * g) if travels else 0.0)
            knee, a_th, a_sh, ank = self._ik((0.0, hip_y), (ax, ay))
            hipx[side] = nx
            legs[side] = (a_th, a_sh, (ank[0] + nx, ank[1]), fang, lph, (knee[0] + nx, knee[1]))

        body = mul(root, mul(T(0, hip_y), R(lean + sway)))          # (leaning INTO the run: it leaned back)
        upper_y = p.sh_y + 16 - p.hip_y

        def arm(side, behind):
            if stick is not None and side == "near":
                # 🦯 the hand on the top of the stick: shoulder → grip with the elbow bent behind (two-bone reach)
                rot = -(lean + sway)
                gx, gy = stick[1][0], stick[1][1] - hip_y
                bx = gx * math.cos(rot) - gy * math.sin(rot)
                by = gx * math.sin(rot) + gy * math.cos(rot)
                dx, dy = bx, by - upper_y
                a_, b_ = self.upper, self.fore + 0.5 * getattr(p, "aw", 25)
                d_ = max(1.0, min(math.hypot(dx, dy), (a_ + b_) * 0.995))
                open_ = math.acos(max(-1.0, min(1.0, (a_ * a_ + d_ * d_ - b_ * b_) / (2 * a_ * d_))))
                bend = math.pi - math.acos(max(-1.0, min(1.0, (a_ * a_ + b_ * b_ - d_ * d_) / (2 * a_ * b_))))
                m = mul(body, mul(T(0, upper_y), R(ang_of(dx, dy) + open_)))
                put("uarm_" + side, m)
                put("larm_" + side, mul(m, mul(T(0, self.upper - 4), R(-bend))))
                return
            lph = legs["far" if side == "near" else "near"][4]   # arm swings with the opposite leg
            swing = (0.62 if run else 0.36) * math.sin(2 * math.pi * lph) if moving else 0.0
            if mc and moving:
                # the recorded arm: it hangs back a moment longer than the leg, the elbow opening and closing with it
                ua_m = -mocap.at(mc["uarm"], lph) * (1.0 if run else 1.5) - (0.0 if run else 0.1)
                el_m = mocap.at(mc["elbow"], lph) * (1.0 if run else 0.8)
                if not run:
                    # 🚶 (2026-11-29, the user's walk-cycle reference - eight poses of a cartoon walk: the arms are
                    # never straight rods; the elbow is always a little bent, and bends most as the arm comes
                    # FORWARD, the hand rising in front of the hip, then opens again as it swings back.) The recorded
                    # arm hangs almost straight - right for a real person seen small, stiff for a drawn one - so the
                    # drawn elbow keeps a soft bend and adds the forward fold of the reference.
                    fwd = max(0.0, min(1.0, -ua_m / 0.55))
                    el_m = el_m + 0.24 + 0.36 * fwd
                ua_m, el_m = ua_m * g, 0.18 + (el_m - 0.18) * g       # (out of / back to the hanging arm of standing)
                m = mul(body, mul(T(0, upper_y), R(ua_m)))
                put("uarm_" + side, m)
                put("larm_" + side, mul(m, mul(T(0, self.upper - 4), R(-el_m))))
                return
            # a runner's arms: bent at a right angle and pumping - the elbow goes well back behind the body, then the
            # fist comes up in front of the chest. (Both arms used to be held out in front the whole time, like
            # somebody pushing a cart.)
            ua = (-1.1 * swing + 0.2) if run else -swing
            elbow = (1.45 + 0.25 * math.sin(2 * math.pi * lph) if run else 0.18 + 0.32 * max(0.0, math.sin(2 * math.pi * lph)))
            if self.toddler and moving:
                # toddlers hold their arms up and forward for balance
                ua = -0.45 * swing - 0.55
                elbow = 0.7
            m = mul(body, mul(T(0, upper_y), R(ua)))
            put("uarm_" + side, m)
            put("larm_" + side, mul(m, mul(T(0, self.upper - 4), R(-elbow))))

        def leg(side):
            a_th, a_sh, ank, fang, _, knee = legs[side]
            if not self.covered:
                # under a saree / long robe only the feet step out from the hem
                self._draw_leg(dst, root, (hipx.get(side, 0.0), hip_y), knee, ank, 0.8 if side == "far" else 1.0, alpha)
            put("foot_" + side, mul(root, mul(T(ank[0], ank[1]), R(fang))))

        # hair trails behind
        head_m = mul(body, mul(T(p.neck[0], p.neck[1] - p.hip_y), R(lean * 0.6 - sway * 2 + (0.02 * math.sin(4 * math.pi * ph) if moving else 0))))
        trail = (0.10 if run else 0.04) if moving else 0.0
        put("hair_back", mul(head_m, R(trail + 0.03 * math.sin(2 * math.pi * ph + 1.0))))
        arm("far", True)
        leg("far")
        leg("near")
        put("torso", body)
        if moving and "skirt" not in self.sprites:
            # (the cloth hangs from the leaning body: turned with it about the hip)
            self._draw_hem(dst, mul(root, mul(T(0, hip_y), mul(R(lean + sway), T(0, -hip_y)))), hip_y, legs, ph, alpha)
        if "skirt" in self.sprites:
            if p.outfit == "lungi" and moving:
                # a lungi (and a beggar's rags, a ghost's torn cloth - the same garment) is a tube of cloth: while
                # walking it opens with the stride - its front edge goes with the leg in front, its back edge with
                # the leg behind. (It used to be one stiff shape that only tilted a little: the walker looked as if
                # gliding inside a pipe, feet shuffling under it.)
                self._draw_lungi(dst, root, hip_y, legs, alpha)
            else:
                # the skirt swings a little with the stepping legs
                # (… clearly: toward the leg in front a moment after the step, the hem opening with the stride -
                # at 0.05 it hung still while the legs worked under it)
                if moving and self.covered:
                    # 👗 walking in a saree / a long robe: the cloth is drawn for this moment - from the waist down to
                    # BOTH feet, its front edge out with the foot in front, its back edge with the foot behind. (The
                    # skirt was one stiff shape: with real-length steps the back foot stepped out behind it and lay
                    # on the ground by itself - a gap between the cloth and the leg.)
                    self._draw_long_cloth(dst, root, hip_y, legs, ph, alpha)
                elif moving and p.outfit == "frock":
                    self._draw_frock(dst, root, hip_y, legs, lean + sway, run, alpha)
                else:
                    sk = 0.12 * math.sin(2 * math.pi * ph - 0.8) if moving else 0.0
                    wide = 1.0 + (0.10 * abs(math.sin(2 * math.pi * ph)) if moving else 0.0)
                    put("skirt", mul(body, mul(T(0, p.waist_y + 10 - p.hip_y), mul(R(sk), S(wide, 1.0)))))
        mk = "head_open" if talking and mouth not in ("X", "A") else "head_X"
        put(mk, head_m)
        if stick is not None:
            # 🦯 the stick itself: wood from the knob above the hand down to its foot on the ground, an ink outline,
            # a lighter streak along it - drawn before the near arm, so the hand closes over it
            from PIL import Image, ImageDraw
            (x0, y0), (x1, y1) = apply(root, *stick[2]), apply(root, *stick[0])
            ox, oy = apply(root, 0, 0)
            ux, uy = apply(root, 0, 100)
            unit = math.hypot(ux - ox, uy - oy) / 100.0
            w = max(2, int(round(0.036 * L * unit)))
            lay = Image.new("RGBA", dst.size, (0, 0, 0, 0))
            d = ImageDraw.Draw(lay)
            d.line([(x0, y0), (x1, y1)], fill=(40, 26, 16, 255), width=w + max(2, w // 3))
            d.line([(x0, y0), (x1, y1)], fill=(126, 84, 44, 255), width=w)
            d.line([(x0 + w * 0.2, y0), (x1 + w * 0.2, y1)], fill=(160, 112, 62, 255), width=max(1, w // 3))
            r = w * 0.85
            d.ellipse((x0 - r, y0 - r, x0 + r, y0 + r), fill=(126, 84, 44, 255), outline=(40, 26, 16, 255), width=max(1, w // 4))
            if alpha < 0.999:
                lay.putalpha(lay.getchannel("A").point(lambda v: int(v * alpha)))
            dst.alpha_composite(lay)
        arm("near", False)

    # ------------------------------------------------------------------ 🚲 riding a bicycle
    def _bike_sprites(self):
        """the bicycle in this person's own units (built once): the frame with saddle, handlebar and chain-ring, and
        one wheel that turns. Sized to the rider: the saddle at hip height, the hands reaching the bar."""
        if "bike_frame" in self.sprites:
            return self._bike
        L = self.L
        r = 0.40 * L                          # wheel radius
        wb = 1.25 * L                         # between the wheel centres
        rear, front = (-0.42 * L, -r), (-0.42 * L + wb, -r)
        bb = (0.05 * L, -0.36 * L)            # the pedal axle
        seat = (0.0, -0.97 * L)
        bar = (0.66 * L, -1.20 * L)
        steer_lo = (front[0] - 0.12 * L, -0.80 * L)
        p = self.p
        seed = sum(p.top) + 3 * sum(p.skin)
        frame_c = [(30, 32, 36), (40, 70, 120), (130, 30, 30), (30, 90, 60)][seed % 4]
        metal = (190, 192, 198)
        c = Canvas((-1.2 * L, -1.5 * L, 1.4 * L, 0.2 * L), self.ppu, 3)
        w = max(2.0, 0.045 * L)
        def tube(a, b, k=1.0):
            c.line([a, b], INK, w * k + 3)
            c.line([a, b], rgba(frame_c), w * k)
        # mudguards
        for cx, a0, a1 in ((rear[0], math.pi * 1.05, math.pi * 1.9), (front[0], math.pi * 1.1, math.pi * 1.9)):
            pts = [(cx + math.cos(a) * (r + 0.05 * L), rear[1] + math.sin(a) * (r + 0.05 * L)) for a in [a0 + (a1 - a0) * k / 14 for k in range(15)]]
            c.line(pts, rgba(frame_c), w * 0.7)
        tube(rear, bb); tube(rear, (seat[0] - 0.02 * L, seat[1] + 0.12 * L))          # chain stay, seat stay
        tube(bb, (seat[0], seat[1] + 0.06 * L))                                        # seat tube
        tube((seat[0] + 0.02 * L, seat[1] + 0.16 * L), steer_lo)                       # top tube
        tube(bb, steer_lo)                                                             # down tube
        tube(front, steer_lo, 0.9); tube(steer_lo, (bar[0] - 0.06 * L, bar[1] + 0.04 * L), 0.9)   # fork, stem
        c.line([(bar[0] - 0.14 * L, bar[1] - 0.02 * L), (bar[0] + 0.04 * L, bar[1])], INK, w + 5)  # handlebar
        c.line([(bar[0] - 0.14 * L, bar[1] - 0.02 * L), (bar[0] + 0.04 * L, bar[1])], rgba(metal), w + 1)
        # saddle and the chain-ring with the chain
        c.poly(catmull([(seat[0] - 0.13 * L, seat[1] + 0.02 * L), (seat[0] + 0.12 * L, seat[1] - 0.01 * L), (seat[0] + 0.14 * L, seat[1] + 0.04 * L),
                        (seat[0] - 0.12 * L, seat[1] + 0.07 * L)], True, 5), (70, 44, 30), INK, 1.6)
        c.circle(bb[0], bb[1], 0.09 * L, None, rgba(metal), max(1.5, 0.02 * L))
        c.line([(bb[0], bb[1] - 0.09 * L), (rear[0], rear[1] - 0.05 * L)], rgba((60, 60, 64)), max(1.0, 0.012 * L))
        c.line([(bb[0], bb[1] + 0.09 * L), (rear[0], rear[1] + 0.05 * L)], rgba((60, 60, 64)), max(1.0, 0.012 * L))
        # a carrier over the back wheel
        c.line([(rear[0] - 0.12 * L, -0.86 * L), (seat[0] - 0.1 * L, -0.86 * L)], rgba((60, 60, 64)), w * 0.6)
        c.line([(rear[0] - 0.05 * L, -0.86 * L), (rear[0], rear[1])], rgba((60, 60, 64)), w * 0.5)
        self._add("bike_frame", c, (0, 0))
        wc = Canvas((-r - 0.1 * L, -r - 0.1 * L, r + 0.1 * L, r + 0.1 * L), self.ppu, 3)
        wc.circle(0, 0, r, None, INK, 0.075 * L + 2)
        wc.circle(0, 0, r, None, rgba((28, 28, 30)), 0.075 * L)
        wc.circle(0, 0, r - 0.05 * L, None, rgba(metal), max(1.5, 0.015 * L))
        for k in range(16):
            a = k * math.pi / 8
            wc.line([(math.cos(a) * 0.04 * L, math.sin(a) * 0.04 * L), (math.cos(a + 0.3) * (r - 0.05 * L), math.sin(a + 0.3) * (r - 0.05 * L))],
                    rgba(metal, 210), max(1.0, 0.006 * L))
        wc.circle(0, 0, 0.05 * L, metal, INK, 1.0)
        self._add("bike_wheel", wc, (0, 0))
        self._bike = dict(r=r, rear=rear, front=front, bb=bb, seat=seat, bar=bar)
        return self._bike

    def ride(self, dst, root, t, talking, mouth, alpha=1.0, dist=None, speed=1.0):
        """🚲 riding a bicycle in side view (2026-11-22, the user: "going by cycle" - the cycle stood there and the
        rider walked past it): seated on the saddle, the body leaning to the handlebar with both hands on it, the
        feet going round with the pedals (each leg bends at the knee as its pedal comes up), the wheels turning with
        the distance ridden. root: the ground under the saddle."""
        p = self.p
        bk = self._bike_sprites()
        L = self.L
        if dist is None:
            dist = t * 650
        moving = speed > 0.05
        crank = 2 * math.pi * dist / (2.4 * L)            # one turn of the pedals every 2.4 leg lengths
        wheel = dist / bk["r"]

        def put(name, m):
            spr = self.sprites.get(name)
            if not spr:
                return
            img, (px, py), head = spr
            ppu = self.ppu * (p.hs if head and not p.little else 1.0) / (getattr(p, "head_k", 1.0) if head else 1.0)
            if head and self.comic:
                ppu /= 1.14
            blit(dst, img, mul(m, mul(S(1.0 / ppu), T(-px, -py))), alpha)

        bob = 0.006 * L * math.sin(2 * crank) if moving else 0.0
        hip = (bk["seat"][0], bk["seat"][1] - 0.02 * L + bob)
        lean = 0.42                                         # leaning forward to the bar
        body = mul(root, mul(T(hip[0], hip[1]), R(lean)))
        upper_y = p.sh_y + 16 - p.hip_y
        cr = 0.17 * L                                       # crank length
        legs = {}
        for side, off in (("near", 0.0), ("far", math.pi)):
            a = crank + off
            pedal = (bk["bb"][0] + math.cos(a) * cr, bk["bb"][1] + math.sin(a) * cr)
            ank = (pedal[0] - 0.02 * L, pedal[1] - self.ankle_h * 2.2)
            knee, a_th, a_sh, ank = self._ik(hip, ank)
            legs[side] = (knee, ank, pedal)

        def arm(side):
            # the hand on the bar: shoulder → grip with a soft elbow (two-bone reach)
            sh = (0.0, upper_y)
            m0 = mul(body, T(*sh))
            # the grip in body coordinates
            gx, gy = bk["bar"][0] - 0.08 * L - hip[0], bk["bar"][1] - hip[1]
            cl, sl = math.cos(-lean), math.sin(-lean)
            bx, by = gx * cl - gy * sl, gx * sl + gy * cl          # undo the lean
            dx, dy = bx - sh[0], by - sh[1]
            d = max(1.0, min(math.hypot(dx, dy), (self.upper + self.fore) * 0.995))
            a, b = self.upper, self.fore
            base = ang_of(dx, dy)
            open_ = math.acos(max(-1.0, min(1.0, (a * a + d * d - b * b) / (2 * a * d))))
            elbow = math.pi - math.acos(max(-1.0, min(1.0, (a * a + b * b - d * d) / (2 * a * b))))
            ua = base + open_            # (the elbow points down and back)
            m = mul(m0, R(ua))
            put("uarm_" + side, m)
            put("larm_" + side, mul(m, mul(T(0, self.upper - 4), R(-elbow))))

        def wheel_at(cx, cy):
            put("bike_wheel", mul(root, mul(T(cx, cy), R(wheel))))

        def leg(side):
            knee, ank, pedal = legs[side]
            if not self.covered:
                self._draw_leg(dst, root, hip, knee, ank, 0.8 if side == "far" else 1.0, alpha)
            put("foot_" + side, mul(root, mul(T(ank[0], ank[1]), R(0.12))))

        wheel_at(*bk["rear"])
        wheel_at(*bk["front"])
        arm("far")
        leg("far")
        put("bike_frame", root)
        if self.covered and "skirt" in self.sprites:
            # a saree / lungi / robe: the cloth falls from the saddle over the knees
            put("skirt", mul(body, mul(T(0, p.waist_y + 10 - p.hip_y), mul(R(-0.75), S(1.0, 0.72)))))
        leg("near")
        put("torso", body)
        head_m = mul(body, mul(T(p.neck[0], p.neck[1] - p.hip_y), R(-lean * 0.7)))      # the head up, looking ahead
        put("hair_back", mul(head_m, R(0.06 + 0.02 * math.sin(t * 6))))
        put("head_open" if talking and mouth not in ("X", "A") else "head_X", head_m)
        arm("near")

    # ------------------------------------------------------------------ 🚗 driving a car
    def _car_sprites(self):
        """a small rounded family car in this person's units (built once): the inside (seat), the shell with the
        window openings left empty (so the driver shows through), the tinted glass, and one wheel that turns"""
        if "car_shell" in self.sprites:
            return self._car
        L = self.L
        r = 0.36 * L
        x0, x1 = -2.55 * L, 1.75 * L                      # back and front of the car
        rear, front = (x0 + 0.95 * L, -r), (x1 - 0.85 * L, -r)
        belt, roof, bottom = -1.0 * L, -1.95 * L, -0.24 * L         # (tall enough for a seated grown-up's head)
        p = self.p
        seed = sum(p.top) + 3 * sum(p.skin)          # (each driver's own car colour)
        col = [(236, 236, 230), (40, 70, 130), (170, 30, 34), (36, 36, 40), (214, 170, 40)][seed % 5]
        box = (x0 - 0.1 * L, roof - 0.15 * L, x1 + 0.1 * L, 0.15 * L)
        inside = Canvas(box, self.ppu, 3)
        inside.poly([(x0 + 0.6 * L, belt), (x1 - 0.9 * L, belt), (x1 - 1.3 * L, roof + 0.08 * L), (x0 + 1.1 * L, roof + 0.08 * L)], (38, 34, 36), None, 0)
        inside.poly(catmull([(-0.35 * L, belt + 0.05 * L), (-0.30 * L, roof + 0.35 * L), (-0.12 * L, roof + 0.30 * L), (-0.05 * L, belt)], True, 5),
                    (90, 60, 44), INK, 1.4)                                        # the driver's seat back
        self._add("car_inside", inside, (0, 0))
        # the lower body: bonnet, doors, boot, with the wheel arches cut in
        lower = catmull([(x0, belt + 0.08 * L), (x0 + 0.1 * L, belt - 0.02 * L), (x1 - 1.0 * L, belt - 0.02 * L), (x1 - 0.2 * L, belt + 0.12 * L),
                         (x1, belt + 0.35 * L), (x1 + 0.02 * L, bottom - 0.05 * L), (x1 - 0.1 * L, bottom)], False, 6)
        arch = lambda cx: [(cx + math.cos(a) * (r + 0.08 * L), -r + math.sin(a) * (r + 0.08 * L)) for a in [k * math.pi / 12 for k in range(-12, 1)][::-1]]
        body_pts = lower + arch(front[0])[::-1] + arch(rear[0])[::-1] + [(x0 + 0.05 * L, bottom), (x0 - 0.02 * L, bottom - 0.1 * L)]
        # the two side windows
        win_front = [(-0.55 * L + 0.05 * L, belt), (x1 - 1.05 * L, belt), (x1 - 1.45 * L, roof + 0.12 * L), (-0.5 * L, roof + 0.12 * L)]
        win_back = [(x0 + 0.75 * L, belt), (-0.75 * L, belt), (-0.7 * L, roof + 0.12 * L), (x0 + 1.25 * L, roof + 0.12 * L)]
        # the shell with the windows left open, built from the pieces round them
        sh2 = Canvas(box, self.ppu, 3)
        for cx in (rear[0], front[0]):        # the dark wheel wells (a long dress must not show through the arches)
            sh2.circle(cx, -r, r + 0.08 * L, (24, 22, 24), None, 0)
        # the sill between the wheels (the body's lower edge ran from arch to arch at the axle height)
        sh2.poly([(rear[0] + r, -r - 0.06 * L), (front[0] - r, -r - 0.06 * L), (front[0] - r, bottom), (rear[0] + r, bottom)], col, INK, 1.8)
        sh2.poly(body_pts, col, INK, 2.4)
        sh2.poly([(x0 + 0.55 * L, belt), (x0 + 0.75 * L, belt), (x0 + 1.25 * L, roof + 0.12 * L), (x0 + 1.15 * L, roof)], col, INK, 1.8)   # back pillar
        sh2.poly([(-0.75 * L, belt), (-0.5 * L, belt), (-0.45 * L, roof + 0.12 * L), (-0.72 * L, roof + 0.12 * L)], col, INK, 1.8)       # middle pillar
        sh2.poly([(x1 - 1.05 * L, belt), (x1 - 0.85 * L, belt), (x1 - 1.35 * L, roof), (x1 - 1.45 * L, roof + 0.12 * L)], col, INK, 1.8)  # windscreen pillar
        sh2.poly([(x0 + 1.15 * L, roof), (x1 - 1.35 * L, roof), (x1 - 1.45 * L, roof + 0.12 * L), (x0 + 1.25 * L, roof + 0.12 * L)], col, INK, 1.8)  # roof rail
        # door lines, handle, lights, bumpers
        for dx in (-0.6 * L, 0.55 * L):
            sh2.line([(dx, belt), (dx + 0.02 * L, bottom - 0.02 * L)], rgba(shade(col, 0.55)), 1.6)
        sh2.line([(0.2 * L, belt + 0.18 * L), (0.38 * L, belt + 0.18 * L)], rgba(shade(col, 0.45)), 3)
        sh2.ellipse(x1 - 0.06 * L, belt + 0.32 * L, 0.06 * L, 0.09 * L, (250, 240, 190), INK, 1.2)
        sh2.poly([(x0 - 0.02 * L, belt + 0.2 * L), (x0 + 0.08 * L, belt + 0.18 * L), (x0 + 0.08 * L, belt + 0.36 * L), (x0 - 0.02 * L, belt + 0.38 * L)],
                 (200, 40, 40), INK, 1.0)
        for xa, xb in ((x1 - 0.2 * L, x1 + 0.06 * L), (x0 - 0.06 * L, x0 + 0.25 * L)):
            sh2.poly([(xa, bottom - 0.16 * L), (xb, bottom - 0.16 * L), (xb, bottom - 0.04 * L), (xa, bottom - 0.04 * L)], (196, 198, 204), INK, 1.2)
        self._add("car_shell", sh2, (0, 0))
        glass = Canvas(box, self.ppu, 3)
        for w_ in (win_front, win_back):
            glass.poly(w_, rgba((170, 210, 230), 70), None, 0)
            glass.line([(w_[2][0] - 0.1 * L, w_[2][1] + 0.05 * L), (w_[1][0] - 0.25 * L, w_[1][1] - 0.08 * L)], rgba((255, 255, 255), 90), 4)
        self._add("car_glass", glass, (0, 0))
        wc = Canvas((-r - 0.05 * L, -r - 0.05 * L, r + 0.05 * L, r + 0.05 * L), self.ppu, 3)
        wc.circle(0, 0, r, (30, 30, 32), INK, 2.0)
        wc.circle(0, 0, r * 0.58, (190, 192, 198), INK, 1.4)
        for k in range(5):
            a = k * 2 * math.pi / 5
            wc.circle(math.cos(a) * r * 0.33, math.sin(a) * r * 0.33, r * 0.07, (120, 122, 128), None, 0)
        wc.circle(0, 0, r * 0.12, (140, 142, 148), INK, 1.0)
        self._add("car_wheel", wc, (0, 0))
        self._car = dict(r=r, rear=rear, front=front, belt=belt, roof=roof)
        return self._car

    def drive(self, dst, root, t, talking, mouth, alpha=1.0, dist=None, speed=1.0):
        """🚗 driving (2026-11-22): the car goes along with the driver inside - seen through the side window, head and
        shoulders, both hands on the steering wheel; the wheels turn with the distance driven, the car rocks a
        little on the road. root: the ground under the driver's seat."""
        p = self.p
        cs = self._car_sprites()
        L = self.L
        if dist is None:
            dist = t * 1000
        moving = speed > 0.05

        def put(name, m):
            spr = self.sprites.get(name)
            if not spr:
                return
            img, (px, py), head = spr
            ppu = self.ppu * (p.hs if head and not p.little else 1.0) / (getattr(p, "head_k", 1.0) if head else 1.0)
            if head and self.comic:
                ppu /= 1.14
            blit(dst, img, mul(m, mul(S(1.0 / ppu), T(-px, -py))), alpha)

        rock = 0.004 * L * math.sin(dist / (0.9 * L)) if moving else 0.0
        car = mul(root, T(0, rock))
        put("car_inside", car)
        # the driver is drawn on a layer of its own and only down to the window line: below it the car body hides
        # them (a long robe or saree hung out under the car)
        from PIL import Image as _Image
        seat_dst, dst = dst, _Image.new("RGBA", dst.size, (0, 0, 0, 0))
        hip = (0.0, -0.50 * L + rock)
        body = mul(root, mul(T(hip[0], hip[1]), R(-0.06)))
        upper_y = p.sh_y + 16 - p.hip_y
        # both arms forward to the steering wheel (hidden below the window line mostly)
        for side in ("far", "near"):
            m = mul(body, mul(T(0, upper_y), R(-1.05)))
            put("uarm_" + side, m)
            put("larm_" + side, mul(m, mul(T(0, self.upper - 4), R(0.5))))
        put("torso", body)
        head_m = mul(body, mul(T(p.neck[0], p.neck[1] - p.hip_y), R(0.06 + 0.02 * math.sin(t * 1.3))))
        put("hair_back", head_m)
        put("head_open" if talking and mouth not in ("X", "A") else "head_X", head_m)
        cut = int(max(0, min(dst.size[1], root[4] * (cs["belt"] + 0.04 * L) + root[5])))
        if cut > 0:
            seat_dst.alpha_composite(dst.crop((0, 0, dst.size[0], cut)), (0, 0))
        dst = seat_dst
        put("car_glass", car)
        put("car_shell", car)
        ang = dist / cs["r"]
        for cx, cy in (cs["rear"], cs["front"]):
            put("car_wheel", mul(root, mul(T(cx, cy), R(ang))))

    # ------------------------------------------------------------------ a baby crawls on hands and knees
    def _crawl(self, dst, root, t, action, talking, mouth, alpha, dist, speed):
        p = self.p
        moving = speed > 0.05
        stride = 0.85 * self.L
        if dist is None:
            dist = t * 100
        ph = (dist / stride) % 1.0 if moving else 0.15

        def put(name, m):
            spr = self.sprites.get(name)
            if not spr:
                return
            img, (px, py), head = spr
            ppu = self.ppu * (p.hs if head and not p.little else 1.0) / (getattr(p, "head_k", 1.0) if head else 1.0)
            if head and self.comic:
                ppu /= 1.14         # the side-view head as big as the front-view one it turns into
            blit(dst, img, mul(m, mul(S(1.0 / ppu), T(-px, -py))), alpha)

        th, sn = self.thigh, self.shin
        hip_h = th * 0.95
        tl = -(p.sh_y + 16 - p.hip_y)                           # hip -> shoulder along the back
        arm_l = (self.upper + self.fore + 14) * 0.98
        arm_tilt = 0.42                                          # hands are put down a little ahead of the shoulders
        bob = 0.03 * th * math.sin(4 * math.pi * ph) if moving else 0.0
        cos_b = max(0.2, min(0.95, (arm_l * math.cos(arm_tilt) - hip_h) / max(1.0, tl)))
        theta = math.acos(cos_b)                                 # body angle from upright (forward)
        theta += 0.03 * math.sin(4 * math.pi * ph + 1.0) if moving else 0.0
        hip = (0.0, -hip_h + bob)
        body = mul(root, mul(T(*hip), R(theta)))
        sh = (hip[0] + tl * math.sin(theta), hip[1] - tl * math.cos(theta))

        def leg(side):
            off = 0.0 if side == "near" else 0.5
            s = math.sin(2 * math.pi * (ph + off))
            a_th = 0.12 + 0.32 * s if moving else 0.1                 # + = knee back, - = knee forward
            knee = (hip[0] - th * math.sin(a_th), hip[1] + th * math.cos(a_th))
            lift = max(0.0, -math.cos(2 * math.pi * (ph + off))) * 0.08 * th if moving else 0.0
            knee = (knee[0], min(knee[1], -2.0) - lift)
            a_sh = 1.5 + 0.06 * s
            ank = (knee[0] - sn * math.sin(a_sh), knee[1] + sn * math.cos(a_sh))
            hipm = mul(root, mul(T(*hip), R(a_th)))
            put("thigh_" + side, hipm)
            put("shin_" + side, mul(root, mul(T(*knee), R(a_sh))))
            put("foot_" + side, mul(root, mul(T(ank[0], ank[1]), R(math.pi + 0.05))))

        def arm(side):
            off = 0.5 if side == "near" else 0.0                      # an arm moves with the opposite knee
            s = math.sin(2 * math.pi * (ph + off))
            ua = -arm_tilt - (0.28 * s if moving else 0.0)
            m = mul(root, mul(T(*sh), R(ua)))
            put("uarm_" + side, m)
            put("larm_" + side, mul(m, mul(T(0, self.upper - 4), R(-0.12 + (0.2 * max(0.0, s) if moving else 0.0)))))

        arm("far")
        leg("far")
        leg("near")
        put("torso", body)
        # (2026-11-21: a hem line copied here from the walk used the walk's own names - hip_y, lean, sway, legs - and
        # stopped every scene with a crawling baby; a crawling baby's cloth is drawn with the torso, nothing more)
        if "skirt" in self.sprites:
            put("skirt", mul(body, T(0, p.waist_y + 10 - p.hip_y)))
        # the head looks forward (counter-rotated so the face is upright), bobbing a little
        nx, ny = p.neck[0], p.neck[1] - p.hip_y
        neck = (hip[0] + nx * math.cos(theta) - ny * math.sin(theta), hip[1] + nx * math.sin(theta) + ny * math.cos(theta))
        nod = 0.05 * math.sin(4 * math.pi * ph) if moving else 0.04 * math.sin(t * 1.7)
        head_m = mul(root, mul(T(*neck), R(-0.12 + nod)))
        put("hair_back", head_m)
        mk = "head_open" if talking and mouth not in ("X", "A") else "head_X"
        put(mk, head_m)
        arm("near")

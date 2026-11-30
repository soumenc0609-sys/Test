"""
Painted backgrounds for the 2D story-cartoon style (dark, misty, slightly soft like the story channels).

Stage units are the same as character body units: the characters stand on y = 0, up is negative.
A background is painted once per (background, time of day, props) and then panned / zoomed by the camera.
"""
import houses
import objects  # noqa: E402  (🏠 the buildings)
import vehicles  # noqa: E402  (🚲 the bicycle)
import waterways  # noqa: E402  (💧 river, pond, canal objects)
import math
import random

from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter

from draw import INK, Canvas, bezier, catmull, ellipse_pts, hex_rgb, light, mix, rgba, shade

X0, X1 = -2600, 2600          # stage extent painted
Y0, Y1 = -2700, 700

PAL = {
    #           sky top          horizon          foliage          ground           wall             fog
    # day: a clear blue sky down to a light blue horizon and rich greens (the reference's day scenes are bright and
    # clean; the cream horizon + pale fog made ours look foggy and washed out)
    "day":     ((62, 144, 214), (176, 212, 230), (58, 124, 50), (146, 124, 80), (196, 160, 112), (206, 226, 236)),
    "evening": ((58, 54, 102), (242, 156, 88), (64, 82, 46), (112, 88, 56), (170, 120, 80), (250, 200, 160)),
    # night: deep navy sky, dark green-blue foliage, readable ground (like the Bengali horror story channels)
    # (warmer earth than before: measured against reference.mp4 the nights were too blue - warmth -7.4 vs +1.2)
    # (the night haze is darker now: a grey-blue haze greyed the far ground and trees like fog)
    "night":   ((14, 22, 40), (40, 50, 68), (26, 44, 34), (54, 50, 40), (80, 72, 64), (44, 52, 64)),
    "spooky":  ((12, 18, 28), (40, 52, 60), (20, 38, 34), (40, 40, 38), (68, 64, 60), (92, 110, 114)),
}


def set_look(look):
    """the painted look of the whole video (set once per render process from the plan's style):
       story    - the Bengali story channels: muted day, deep navy nights (default)
       folktale - bright village folk tales: vivid cyan sky, lush saturated greens, warm earth paths
       comic    - classic comic cartoons: clean flat light-blue sky, bright simple colours"""
    global LOOK
    LOOK = look
    if look == "folktale":
        PAL["day"] = ((30, 160, 226), (110, 214, 232), (56, 158, 52), (166, 128, 78), (214, 170, 110), (170, 226, 230))
    elif look == "comic":
        # (reference4: clean light-blue sky, fresh green grass under the feet, bright leaf greens)
        PAL["day"] = ((96, 190, 244), (150, 216, 248), (84, 170, 60), (122, 184, 62), (226, 186, 120), (190, 228, 246))
        PAL["evening"] = ((244, 132, 84), (255, 208, 132), (92, 142, 58), (150, 158, 70), (214, 150, 96), (255, 214, 170))


LOOK = "story"
WATER = False        # 🌊 the water of rivers and the sea moves (render2d switches it on when the wave loop is there)
WIND = False         # 🍃 living places: the clouds drift, trees / palms / bamboo / bushes sway (wind.py moves them)


def _same(a, b):
    """255 where two pictures of the same size are alike, 0 where they differ"""
    d = ImageChops.difference(a.convert("RGB"), b.convert("RGB")).convert("L")
    if a.mode == "RGBA" and b.mode == "RGBA":
        d = ImageChops.lighter(d, ImageChops.difference(a.getchannel("A"), b.getchannel("A")))
    return d.point(lambda v: 255 if v < 5 else 0)


# 🛣 the strip of ground a road takes in this picture (top y, bottom y), or None - set while a scene with a road laid
# for a cycle or a car is painted (2026-11-22, the user: trees and the rest "should be beside it", not looking as if
# the car runs over them)
ROAD_BAND = None


def _roadside(fn):
    """a thing that stands on the ground (tree, bush, bamboo, palm, hut, house, well, lamp, pot) whose foot falls on
    the road - or just in front of it, where it would stand over the wheels - stands at the roadside instead: at the
    road's back edge, a little smaller with the distance"""
    def inner(self, lay, x, base, s, *a, **k):
        band = ROAD_BAND
        if band and band[0] - 12 < base < band[1] + 170:
            base, s = band[0] - 6, s * 0.86
        return fn(self, lay, x, base, s, *a, **k)
    inner.__name__ = fn.__name__
    inner.__doc__ = fn.__doc__
    return inner


# 📏 TRUE SIZE (2026-11-29, the user: "the characters look like monsters - they are taller than a house or a tree").
# The people stand on the front line (y = 0) at full size, but the huts and trees of the painted places were drawn
# a third to half of their real size for the depth they stand at: a man beside a hut stood as tall as its roof and
# twice its door, the trees reached his shoulders. A person standing at a depth y is drawn
# 1060 * (1 - 0.13 * (-y / 165)) stage units tall (render2d.draw_actor), so a thing standing there is now never drawn
# smaller than its real proportion to that person: a mud house at least 1.7 times their height (its door then about
# their own height, as in reference.mp4's village), a tree 2.4 times, a palm 2.2 times. Far rows on the horizon and
# the shrinking rows of a road in perspective keep their painted size (true_size=False).
# (2026-11-29, later the same day, the user again after a new video: "still the characters are almost a house's
# height". Measured on the frames: at 1.7 a grown-up's head reached the eave and the door came to their chest. The
# house model's door is 230 of its 602 units, so 2.62 makes the DOOR as tall as a person standing at the house, the
# eave 1.65 times and the ridge about 3 times their height - a real mud house. Trees that stand back among the
# houses 3.3 times a person, palms 3.0; a tree close to the front keeps 2.4, or only its trunk would be in the picture.)
# (2026-11-29, evening, the user on the next video: "the house shapes are very big" - at 2.62 two houses filled the whole
# place and their roofs left the picture. 2.15: the eave a third above the head, the door a little lower than a person
# standing at it, the whole roof in a wide shot.)
TRUE_SIZE = {"hut": (700 * 0.86, 2.15), "tree": (900, 2.4), "palm": (1100, 2.7)}


def person_height_at(base):
    """how tall a grown man standing at depth `base` is drawn (stage units) - the same rule as render2d.draw_actor"""
    return 1060.0 * max(0.45, 1.0 - 0.13 * max(0.0, -float(base)) / 165.0)


def true_scale(kind, base, s):
    """the size factor of a thing of this kind standing at `base`: at least its real proportion to a person there"""
    model_h, ratio = TRUE_SIZE[kind]
    if kind == "tree":
        ratio += 0.6 * max(0.0, min(1.0, (-float(base) - 150.0) / 250.0))
    return max(s, ratio * person_height_at(base) / model_h)


def _sways(kind):
    """🍃 a thing that stands in the breeze (a tree, a palm, a bamboo clump, a bush): painted exactly as before, and
    remembered on its own so that wind.py can bend it a little in every picture"""
    def deco(fn):
        def inner(self, lay, x, base, s, *a, **k):
            if not WIND or self._moving:
                return fn(self, lay, x, base, s, *a, **k)
            own = self.layer()
            self._moving = True
            try:
                out = fn(self, own, x, base, s, *a, **k)
            finally:
                self._moving = False
            # (the shadow the thing throws lies on the ground: painted under it, it does not sway with it)
            for sh in self.__dict__.pop("_ground_shadows", []):
                lay.ellipse(*sh)
            bb = own.img.getchannel("A").getbbox()
            if not bb:
                return out
            pad = int(34 * self.ppu) + 8
            bb = (max(0, bb[0] - pad), max(0, bb[1] - pad), min(own.w, bb[2] + pad), min(own.h, bb[3] + 4))
            before = lay.img.crop(bb)
            lay.img.alpha_composite(own.img.crop(bb), dest=bb[:2])
            if bb[3] - bb[1] >= 70:
                foot = min(bb[3], int((base - Y0) * self.ppu)) - bb[1]
                lay.__dict__.setdefault("movers", []).append(dict(
                    kind=kind, bb=bb, base=foot, x=x, alpha=own.img.crop(bb).getchannel("A"), before=before,
                    after=lay.img.crop(bb)))
            return out
        return inner
    return deco


# colour grade applied to the characters: only slightly cooler at night - in the reference the people keep
# almost their full colours against the dark painted backgrounds
# (neutral, only darker: a blue cast on the people made the whole night picture look cold and tinted)
CHAR_GRADE = {"day": (1.0, 1.0, 1.0), "evening": (1.0, 0.9, 0.8), "night": (0.88, 0.86, 0.85), "spooky": (0.83, 0.84, 0.85)}
INTERIORS = {"room", "school", "palace", "temple_in", "hut", "abandoned", "eatinghouse", "boatcabin"}


def _rng(seed):
    return random.Random(seed)


class Painter:
    def __init__(self, ppu, time, seed=1):
        self.ppu = ppu
        self.time = time if time in PAL else "day"
        self.sky_top, self.horizon_c, self.fol, self.grnd, self.wallc, self.fogc = PAL[self.time]
        self.c = Canvas((X0, Y0, X1, Y1), ppu, 1)
        self.front = Canvas((X0, Y0, X1, Y1), ppu, 1)
        self.rnd = _rng(seed)
        self.lights = []          # (x, y, colour, radius) glowing lamps
        self.pools = []           # (x, radius) pools of lamp light on the ground
        self.wall = None          # y of the wall base for cast shadows (interiors)
        self.horizon = -520
        self.water = None         # 🌊 the painted water that moves: (top y, bottom y, horizon y, crest colour, trough colour)
        self.water_snap = None    # ... and the picture as it was right after the water was painted
        self.movers = []          # 🍃 the things that sway (see _sways), in the order they were painted
        self._moving = False
        self.clouds = None        # 🍃 the clouds on their own sheet (they drift), the sky as painted without them,
        self.sky_base = None      #    and how far down the sky goes (pixels)
        self.sky_rows = 0

    def water_here(self, y_top, y_bottom, horizon, crest, trough, kind="sea"):
        """🌊 the water just painted moves (water.py lays the waves on in these colours); call right after putting
        the water's layer, before anything that stands in or in front of it is painted"""
        # (kind "river": it flows sideways, drawn by water.py itself; "sea": the swell made in Blender)
        self.water = (y_top, y_bottom, horizon, tuple(crest[:3]), tuple(trough[:3]), kind)
        self.water_snap = self.c.img.copy()

    # ------------------------------------------------------------------ atmosphere helpers
    def haze(self, col, depth):
        """mix a colour toward the horizon colour (far things are paler)"""
        return mix(col, self.horizon_c if self.time in ("day", "evening") else self.fogc, depth)

    def sky(self, horizon=-520):
        self.horizon = horizon
        img = self.c.img
        w, h = img.size
        top_px = 0
        hy = int((horizon - Y0) * self.ppu)
        grad = Image.linear_gradient("L").resize((w, max(2, hy)))
        a = Image.new("RGBA", (w, max(2, hy)), rgba(self.sky_top))
        b = Image.new("RGBA", (w, max(2, hy)), rgba(self.horizon_c))
        img.paste(Image.composite(b, a, grad), (0, top_px))
        img.paste(Image.new("RGBA", (w, h - hy), rgba(self.horizon_c)), (0, hy))
        if self.time in ("night", "spooky"):
            # moon glow + stars
            mx, my = 900, -2050
            glow = Image.new("RGBA", img.size, (0, 0, 0, 0))
            gd = ImageDraw.Draw(glow)
            for r, al in ((420, 30), (260, 40), (150, 60)):
                gd.ellipse(self.box(mx, my, r), fill=(200, 220, 230, al))
            glow = glow.filter(ImageFilter.GaussianBlur(40 * self.ppu))
            img.alpha_composite(glow)
            self.c.circle(mx, my, 70, (236, 238, 224), None, 0)
            for _ in range(120 if self.time == "night" else 40):
                x, y = self.rnd.uniform(X0, X1), self.rnd.uniform(Y0, horizon - 500)
                r = self.rnd.uniform(1.5, 4)
                self.c.d.ellipse(self.box(x, y, r), fill=(230, 235, 240, self.rnd.randint(90, 220)))
            # heavy dark clouds drifting round the moon (the moon itself stays clear)
            cl = Image.new("RGBA", img.size, (0, 0, 0, 0))
            cd = ImageDraw.Draw(cl)
            cloud = mix(self.sky_top, (128, 136, 154), 0.32)
            rim = mix(cloud, (190, 200, 214), 0.35)
            n = 0
            while n < 11:
                x, y = self.rnd.uniform(X0, X1), self.rnd.uniform(Y0 + 250, horizon - 450)
                if abs(x - mx) < 380 and abs(y - my) < 260:
                    continue
                n += 1
                puffs = [(x + self.rnd.uniform(-340, 340), y + self.rnd.uniform(-70, 70), self.rnd.uniform(130, 260))
                         for _ in range(8)]
                for (px, py, r) in puffs:      # moon-lit upper edge first, the body slightly lower on top of it
                    cd.ellipse(self.box(px, py - 18, r, 0.5), fill=rgba(rim, 150))
                for (px, py, r) in puffs:
                    cd.ellipse(self.box(px, py + 6, r * 0.97, 0.48), fill=rgba(cloud, 215))
            cl = cl.filter(ImageFilter.GaussianBlur(14 * self.ppu))
            self._put_clouds(img, cl, hy)
        else:
            # soft clouds
            cl = Image.new("RGBA", img.size, (0, 0, 0, 0))
            cd = ImageDraw.Draw(cl)
            ccol = (255, 255, 250, 150) if self.time == "day" else (255, 190, 150, 130)
            for _ in range(10):
                x, y = self.rnd.uniform(X0, X1), self.rnd.uniform(Y0 + 300, horizon - 700)
                for k in range(6):
                    cd.ellipse(self.box(x + self.rnd.uniform(-220, 220), y + self.rnd.uniform(-50, 50), self.rnd.uniform(90, 180),
                                        0.45), fill=ccol)
            cl = cl.filter(ImageFilter.GaussianBlur(30 * self.ppu))
            self._put_clouds(img, cl, hy)
            if self.time == "evening":
                # the low sun: a soft warm glow round a pale disc near the horizon (a hard orange disc behind the
                # trees looked like a blob)
                sun = Image.new("RGBA", img.size, (0, 0, 0, 0))
                sd = ImageDraw.Draw(sun)
                sx, sy = -900, horizon - 90                # low, mostly behind the far trees
                for r, al in ((480, 30), (300, 46), (180, 70)):
                    sd.ellipse(self.box(sx, sy, r), fill=(255, 196, 130, al))
                sun = sun.filter(ImageFilter.GaussianBlur(60 * self.ppu))
                img.alpha_composite(sun)
                self.c.circle(sx, sy, 80, (255, 226, 176), None, 0)
        if self.clouds is not None:
            self.sky_base = img.crop((0, 0, w, self.sky_rows))     # 🍃 the sky as painted, without its clouds

    def _put_clouds(self, img, cl, hy):
        """the clouds into the sky - or, in a living place, onto their own sheet: they drift (wind.py). The sheet
        goes round, so the clouds thin out towards its left and right edge (no cut-off cloud at the join)."""
        if not WIND or hy < 40:
            img.alpha_composite(cl)
            return
        import wind as _wind
        w = img.width
        edge = max(8, int(320 * self.ppu))
        ramp = Image.frombytes("L", (256, 1), bytes(range(256))).resize((edge, 4), Image.BILINEAR)   # dark -> light
        fade = Image.new("L", (w, 4), 255)
        fade.paste(ramp, (0, 0))
        fade.paste(ramp.transpose(Image.FLIP_LEFT_RIGHT), (w - edge, 0))
        cl = cl.crop((0, 0, w, hy))
        cl.putalpha(ImageChops.multiply(cl.getchannel("A"), fade.resize((w, hy))))
        k = _wind.CLOUD_SCALE
        self.clouds = cl.convert("RGBa").resize((max(2, w // k), max(2, hy // k)), Image.BILINEAR)
        self.sky_rows = hy

    def box(self, x, y, r, sy=1.0):
        k = self.ppu
        return ((x - r - X0) * k, (y - r * sy - Y0) * k, (x + r - X0) * k, (y + r * sy - Y0) * k)

    def layer(self):
        return Canvas((X0, Y0, X1, Y1), self.ppu, 1)

    def put(self, lay, blur=0.0, front=False):
        img = lay.img
        rad = 0.0
        if blur > 0:
            rad = blur * self.ppu * ((1.5 if LOOK == "story" else 1.2) if blur >= 4 else (0.22 if LOOK == "story" else 1.3))
        # 🍃 the swaying things of this layer: where each can still be seen in the layer, and the place behind it
        pend = []
        for mv in (getattr(lay, "movers", None) or []) if (WIND and not front) else []:
            bb = mv["bb"]
            keep = _same(lay.img.crop(bb), mv["after"])           # (not painted over later in the same layer)
            alpha, before = mv["alpha"], mv["before"]
            if rad > 0:
                alpha, before = alpha.filter(ImageFilter.GaussianBlur(rad)), before.filter(ImageFilter.GaussianBlur(rad))
            under = self.c.img.crop(bb)
            under.alpha_composite(before)
            pend.append(dict(kind=mv["kind"], bb=bb, base=mv["base"], x=mv["x"], alpha=alpha, keep=keep, under=under))
        if blur > 0:
            # big blurs are atmosphere (fog, glow, clouds) and stay; the small "painted softness" of houses, trees
            # and fences is kept light - the reference backgrounds are clear and detailed, not smeared
            # (the bright folk-tale / comic looks paint even the far hills crisply, like their references)
            # (story: 2.4 - with 4 the far tree lines and hills smeared into shapeless bands)
            # 🔎 CLEAR, not hazy (2026-11-20, on the user's finished video: "the entire scene very hazy, not clear"): the
            # far tree line and hills were smeared bands, every hut and trunk soft-edged. Houses, trees and fences
            # are painted with clean edges now (0.22, was 0.7); only fog, glow and clouds stay soft (1.5, was 2.4).
            big = 1.5 if LOOK == "story" else 1.2
            # (story: small blurs at 0.7 - the painted detail of huts, bark and fences must stay readable; measured
            # line detail 2.3 % against the reference's 4.3 %)
            small = 0.22 if LOOK == "story" else 1.3
            img = img.filter(ImageFilter.GaussianBlur(blur * self.ppu * (big if blur >= 4 else small)))
        (self.front if front else self.c).img.alpha_composite(img)
        for mv in pend:
            mv["after"] = self.c.img.crop(mv["bb"])
            self.movers.append(mv)

    def fog(self, y, height, alpha=90, front=False):
        lay = self.layer()
        lay.d.rectangle((0, (y - height / 2 - Y0) * self.ppu, lay.w, (y + height / 2 - Y0) * self.ppu),
                        fill=rgba(self.fogc, alpha))
        self.put(lay, blur=height / 25, front=front)

    def ground(self, col=None, horizon=None):
        col = col or self.grnd
        hz = self.horizon if horizon is None else horizon
        lay = self.layer()
        hy = int((hz - Y0) * self.ppu)
        h = lay.h - hy
        grad = Image.linear_gradient("L").resize((lay.w, max(2, h)))
        # (by day only a little haze: the far ground went grey-blue)
        far = Image.new("RGBA", (lay.w, max(2, h)), rgba(self.haze(col, 0.45 if self.time != "day" else 0.18)))
        near = Image.new("RGBA", (lay.w, max(2, h)), rgba(shade(col, 0.8)))
        lay.img.paste(Image.composite(near, far, grad), (0, hy))
        # texture strokes
        d = lay.d
        for _ in range(500):
            x = self.rnd.uniform(X0, X1)
            y = self.rnd.uniform(hz + 10, Y1)
            ln = self.rnd.uniform(20, 90) * (0.4 + (y - hz) / (Y1 - hz))
            c2 = shade(col, self.rnd.uniform(0.7, 0.95)) if self.rnd.random() < 0.6 else light(col, 0.12)
            d.line(self.pts([(x, y), (x + ln, y + self.rnd.uniform(-4, 4))]), fill=rgba(c2, 160), width=max(1, int(3 * self.ppu)))
        self.put(lay)

    def pts(self, ps):
        return [((x - X0) * self.ppu, (y - Y0) * self.ppu) for x, y in ps]

    def ground_shadow(self, lay, x, y, rx, ry, alpha):
        """the shadow a tree / a clump throws on the ground. While a swaying thing is being painted it is kept for
        the ground under it (_sways paints it there): as part of the thing it swayed with it, and its soft edge
        left pale curved seams in the picture."""
        sh = (x, y, rx, ry, rgba((10, 24, 14), alpha), None, 0)
        if self._moving:
            self.__dict__.setdefault("_ground_shadows", []).append(sh)
        else:
            lay.ellipse(*sh)

    # ------------------------------------------------------------------ vegetation
    def foliage_clump(self, lay, x, y, r, col, seed, dark=0.75, outline=False):
        """A mass of leaves as a tree carries it - not a ball of green discs. Several boughs of different size make an
        uneven crown; it is lit from the upper left (yellow-green where the sun falls, deep blue-green underneath
        and on the right), built up from hundreds of small leaf dabs in three passes - shadow, body, sunlit - so
        the light is dappled; and its edge is broken up by leaves that stand out of the outline."""
        rnd = _rng(seed)
        boughs = [(x + rnd.uniform(-r * 0.75, r * 0.75), y + rnd.uniform(-r * 0.5, r * 0.42), r * rnd.uniform(0.34, 0.6)) for _ in range(10)]
        boughs.append((x, y + r * 0.1, r * 0.62))
        deep = mix(shade(col, 0.42), (16, 40, 46), 0.35)
        sun = mix(light(col, 0.28), (196, 214, 96), 0.38) if self.time == "day" else light(col, 0.12)
        # 🍃 LEAVES, not dabs (2026-11-21, the user: "leaves should look like real tree leaves"): every leaf is a
        # pointed leaf shape hanging outward and down from its bough, and a bough is an uneven mass, not a disc
        import nature
        for bx, by, br in boughs:
            lay.poly(nature.blob(bx, by, br, br * 0.94, rnd, 12, 0.22), deep, None, 0)
        # the leafy edge: leaves standing out of the outline, pointing away from the bough
        for bx, by, br in boughs:
            for _ in range(int(22 + br / 6)):
                a = rnd.uniform(0, math.tau)
                d = br * rnd.uniform(0.9, 1.12)
                lr = r * rnd.uniform(0.04, 0.07)
                nature.leaf(lay, bx + math.cos(a) * d, by + math.sin(a) * d * 0.92, lr * 1.7, lr * 0.75,
                            a * 0.5 + 0.9 + rnd.uniform(-0.6, 0.6), shade(col, rnd.uniform(0.5, 0.78)))

        def dabs(count, lo, hi, pick, size):
            for _ in range(count):
                bx, by, br = boughs[rnd.randrange(len(boughs))]
                a = rnd.uniform(0, math.tau)
                d = br * math.sqrt(rnd.random())
                lx, ly = bx + math.cos(a) * d, by + math.sin(a) * d * 0.9
                # how much light this spot of its bough gets (upper left = 1, lower right = 0)
                lit = 0.5 - 0.5 * ((lx - bx) * 0.55 + (ly - by) * 0.85) / max(1.0, br)
                if not lo <= lit <= hi:
                    continue
                lr = r * rnd.uniform(*size)
                # (leaves hang: tip outward from the middle of the bough and downward)
                out = -0.5 if lx < bx else 0.5
                nature.leaf(lay, lx, ly, lr * 1.8, lr * 0.8, math.pi / 2 - out * rnd.uniform(0.2, 1.3) + rnd.uniform(-0.35, 0.35), pick(lit))
        many = int(300 + r * 1.1)
        dabs(many, 0.0, 0.62, lambda k: mix(deep, shade(col, 0.72), min(1.0, k * 1.5 + rnd.uniform(0, 0.2))), (0.04, 0.085))
        dabs(many, 0.3, 1.0, lambda k: shade(col, 0.78 + 0.3 * k + rnd.uniform(-0.06, 0.06)), (0.035, 0.075))
        dabs(many // 2, 0.66, 1.0, lambda k: mix(col, sun, min(1.0, (k - 0.6) * 2.4 + rnd.uniform(0, 0.25))), (0.03, 0.06))
        # gaps between the boughs, where one looks into the dark of the crown, and single leaves that catch the sun
        dabs(many // 20, 0.3, 0.75, lambda k: mix(deep, shade(col, 0.6), 0.45), (0.025, 0.045))
        dabs(many // 3, 0.55, 1.0, lambda k: light(sun, rnd.uniform(0.0, 0.25)), (0.012, 0.026))
    @_roadside
    @_sways("tree")
    def tree(self, lay, x, base, s, seed, kind="round", true_size=True):
        if true_size:
            s = true_scale("tree", base, s)          # 📏 never smaller than a real tree beside a person there
        rnd = _rng(seed)
        trunk = mix((86, 60, 40), self.horizon_c, 0.0) if self.time == "day" else shade((70, 52, 38), 0.6)
        col = self.fol
        h = 900 * s
        tw = 46 * s
        tpoly = catmull([(x - tw, base), (x - tw * 0.6, base - h * 0.5), (x - tw * 0.4, base - h * 0.75),
                         (x + tw * 0.45, base - h * 0.75), (x + tw * 0.6, base - h * 0.5), (x + tw * 1.1, base)], True, 6)
        lay.poly(tpoly, trunk, INK, 2.0)

        # bark like the reference's painted trees: a shadow side, long cracked furrows, a lit edge and knots
        def bark(l):
            l.poly([(x + tw * 0.1, base + 10), (x + tw * 2, base + 10), (x + tw * 2, base - h), (x + tw * 0.05, base - h)],
                   shade(trunk, 0.72), None, 0)
            for k in range(9):
                bx = x + rnd.uniform(-tw * 0.8, tw * 0.9)
                pts = [(bx, base)]
                yy = base
                while yy > base - h * 0.78:
                    yy -= rnd.uniform(40, 90) * s
                    bx += rnd.uniform(-6, 6) * s - (bx - x) * 0.04
                    pts.append((bx, yy))
                l.line(pts, rgba(shade(trunk, rnd.uniform(0.45, 0.65))), max(1.0, rnd.uniform(1.6, 3.2) * s))
            l.line([(x - tw * 0.82, base - 10), (x - tw * 0.5, base - h * 0.5), (x - tw * 0.36, base - h * 0.75)],
                   rgba(light(trunk, 0.22)), max(1.0, 4 * s))
            for _ in range(2):
                kx, ky = x + rnd.uniform(-tw * 0.4, tw * 0.4), base - rnd.uniform(0.25, 0.6) * h
                l.ellipse(kx, ky, 9 * s, 13 * s, shade(trunk, 0.5), None, 0)
        lay.clipped(tpoly, bark)
        # roots spreading into the ground
        for sx in (-1, 1):
            lay.poly(catmull([(x + sx * tw * 0.6, base - 60 * s), (x + sx * tw * 1.7, base - 6 * s), (x + sx * tw * 2.4, base + 4 * s),
                              (x + sx * tw * 0.9, base + 6 * s)], True, 5), trunk, INK, 1.4)
        # (🌳 2026-11-29, the user: trees "with hands" - two side branches and four boughs all leaving the trunk at one
        # height, each as thin as the next, made a palm with spread fingers at the top of the trunk. A tree forks:
        # the side branches leave at different heights, start nearly as thick as the trunk there and taper.)
        for k in range(2):
            sx = -1 if k == 0 else 1
            lay.brush([(x, base - h * (0.50 + k * 0.13)), (x + sx * 70 * s, base - h * (0.62 + k * 0.1)),
                       (x + sx * 150 * s, base - h * (0.74 + k * 0.08))], tw * 0.7, 7 * s, color=trunk)
        if kind == "banyan":
            for k in range(6):
                rx = x + rnd.uniform(-300, 300) * s
                lay.line([(rx, base - h * 0.7), (rx + rnd.uniform(-10, 10), base)], rgba(shade(trunk, 0.9)), 5 * s)
        # boughs reaching up into the crown (seen in the gaps of the leaves), and the tree's shadow on the ground
        big = 1.4 if kind == "banyan" else 1.0
        # (the boughs part at different heights - the trunk forks in two, each limb forks again - not four
        # equal fingers from one knuckle)
        for (dx, dy), fy, wd in zip(((-0.62, 0.92), (0.58, 0.96), (-0.2, 1.1), (0.26, 1.06)), (0.66, 0.72, 0.8, 0.86),
                                    (0.62, 0.58, 0.42, 0.4)):
            sx0 = x + (dx * 40 * s if fy > 0.75 else 0.0)
            lay.brush([(sx0, base - h * fy), (x + dx * 150 * s * big, base - h * (fy + 0.12)), (x + dx * 300 * s * big, base - h * dy)],
                      tw * wd * 1.1, 6 * s, color=shade(trunk, 0.82))
        self.ground_shadow(lay, x + 60 * s, base + 10 * s, 380 * s * big, 30 * s, 64 if self.time == "day" else 40)
        # 🌳 the crown as a tree carries it: a mass of leaves at the end of every bough - the lower ones behind and in
        # shadow, the upper ones in the light - with the sky and the branches showing between them. (One round
        # ball of leaves on a straight pole was a drawing-book tree.)
        R = 335 * s * big
        ends = [(-0.62, 0.92), (0.58, 0.96), (-0.2, 1.1), (0.26, 1.06)]
        low = [(x + dx * R * rnd.uniform(1.05, 1.3), base - h * (dy - rnd.uniform(0.1, 0.16)), rnd.uniform(0.5, 0.6)) for dx, dy in ends[:2]]
        high = [(x + dx * R * rnd.uniform(0.9, 1.1), base - h * dy, rnd.uniform(0.56, 0.7)) for dx, dy in ends]
        high.append((x + rnd.uniform(-0.15, 0.15) * R, base - h * rnd.uniform(1.12, 1.2), rnd.uniform(0.6, 0.72)))
        for k, (cx_, cy_, kr) in enumerate(low):
            self.foliage_clump(lay, cx_, cy_, R * kr, shade(col, 0.86), seed * 13 + k)
        # (twigs from the boughs into the upper masses, seen in the gaps)
        for cx_, cy_, kr in high:
            lay.brush([(x, base - h * 0.74), ((x + cx_) / 2, (base - h * 0.74 + cy_) / 2 - 20 * s), (cx_, cy_)], 12 * s, 3 * s, color=shade(trunk, 0.8))
        for k, (cx_, cy_, kr) in enumerate(sorted(high, key=lambda c: -c[1])):
            self.foliage_clump(lay, cx_, cy_, R * kr, col, seed * 13 + 5 + k)
    @_roadside
    @_sways("palm")
    def palm(self, lay, x, base, s, seed, true_size=True):
        if true_size:
            s = true_scale("palm", base, s)          # 📏
        rnd = _rng(seed)
        trunk = (120, 92, 60) if self.time == "day" else (52, 44, 36)
        lean = rnd.uniform(-120, 120) * s
        top = (x + lean, base - 1100 * s)
        stem = catmull([(x, base), (x + lean * 0.3, base - 550 * s), top], False, 8)
        lay.brush(stem, 50 * s, 30 * s, color=trunk)
        for i in range(0, len(stem) - 1, 2):
            lay.line([(stem[i][0] - 20 * s, stem[i][1]), (stem[i][0] + 20 * s, stem[i][1])], rgba(shade(trunk, 0.7)), 2 * s)
        leaf = self.fol
        for k in range(9):
            a = -math.pi + k * math.pi / 8 + rnd.uniform(-0.1, 0.1)
            ln = 420 * s
            end = (top[0] + math.cos(a) * ln, top[1] + math.sin(a) * ln * 0.5 + 160 * s)
            mid = (top[0] + math.cos(a) * ln * 0.5, top[1] - 70 * s)
            pts = bezier(top, mid, end, steps=14)
            lay.brush(pts, 40 * s, 4 * s, 34 * s, color=shade(leaf, 0.9 if k % 2 else 1.0))
            lay.line(pts, rgba(shade(leaf, 0.6)), 2.0 * s)
        for k in range(3):
            lay.circle(top[0] + (k - 1) * 22 * s, top[1] + 30 * s, 20 * s, (110, 80, 40), INK, 1.4)

    @_roadside
    @_sways("bamboo")
    def bamboo(self, lay, x, base, s, seed, n=7):
        """A bamboo clump (bansh jhar) as it stands at the edge of a Bengal village: many culms rising close together
        out of one stool and arching apart at the top under their own weight; each culm jointed - a pale ring and a
        dark line at every node, the joints longer higher up -, green going yellow toward the foot, lit along one
        side; thin side branches from the upper nodes carrying sprays of long drooping leaves; dry sheaths and
        fallen leaves round the foot. (It was seven bare green poles with a few strokes on them.)"""
        rnd = _rng(seed)
        day = self.time == "day"
        green = mix(self.fol, (126, 158, 66), 0.5) if day else shade(self.fol, 0.85)
        straw = (196, 178, 104) if day else shade((150, 140, 96), 0.6)
        leafc = mix(self.fol, (96, 150, 62), 0.4) if day else shade(self.fol, 0.8)
        count = max(13, n * 2 + 3)
        self.ground_shadow(lay, x + 30 * s, base + 8 * s, 300 * s, 26 * s, 60 if day else 36)
        culms = []
        for k in range(count):
            off = rnd.uniform(-1, 1)
            bx = x + off * 105 * s
            h = rnd.uniform(1700, 2700) * s
            lean = (off * rnd.uniform(160, 420) + rnd.uniform(-60, 60)) * s          # they arch apart
            pts = catmull([(bx, base), (bx + lean * 0.08, base - h * 0.35), (bx + lean * 0.36, base - h * 0.7),
                           (bx + lean, base - h * 0.94), (bx + lean * 1.32, base - h * 0.9)], False, 9)
            culms.append((rnd.uniform(0.8, 1.2), pts, rnd.uniform(0.82, 1.08)))
        culms.sort(key=lambda c: c[0])                                        # thin (far) ones first
        sprays = []
        for wk, pts, tone in culms:
            w0 = 30 * s * wk
            body = shade(green, tone)
            lay.brush(pts, w0, w0 * 0.3, color=shade(body, 0.72))             # the shadow side …
            lit = [(px - w0 * 0.14, py) for px, py in pts]
            lay.brush(lit, w0 * 0.62, w0 * 0.16, color=body)                  # … the round of the culm …
            lay.brush([(px - w0 * 0.24, py) for px, py in pts], w0 * 0.16, w0 * 0.05, color=light(body, 0.3))   # … its shine
            # the foot is yellowed, in a dry sheath
            lay.brush(pts[:4], w0 * 1.02, w0 * 0.9, color=mix(body, straw, 0.6))
            # the nodes: joints getting longer up the culm
            i, step = 2, 2.0
            while i < len(pts) - 2:
                px, py = pts[int(i)]
                ww = w0 * (1.0 - 0.7 * i / len(pts)) * 0.62
                lay.line([(px - ww, py + 2 * s), (px + ww, py - 2 * s)], rgba(light(body, 0.34)), max(1.0, 4.5 * s * wk))
                lay.line([(px - ww, py + 6 * s), (px + ww, py + 2 * s)], rgba(shade(body, 0.5)), max(1.0, 2.0 * s * wk))
                if i > len(pts) * 0.36:
                    sprays.append((px, py, 1 if rnd.random() < 0.5 else -1, 1.0 - 0.4 * i / len(pts)))
                i += step
                step += 0.5
            sprays.append((pts[-1][0], pts[-1][1], 1 if pts[-1][0] >= pts[0][0] else -1, 1.1))
        # the leaves: a thin side branch from the node, with a spray of long narrow leaves hanging from it
        for px, py, sx, big in sprays:
            ln = rnd.uniform(120, 260) * s * big
            tip = (px + sx * ln, py + rnd.uniform(-40, 30) * s)
            twig = bezier((px, py), (px + sx * ln * 0.5, py - 40 * s), tip, steps=6)
            lay.line(twig, rgba(shade(green, 0.7)), max(1.0, 2.2 * s))
            for j in range(rnd.randint(6, 9)):
                ax, ay = twig[rnd.randint(1, len(twig) - 1)]
                ll = rnd.uniform(70, 130) * s
                ang = rnd.uniform(0.35, 1.25)                              # hanging down and outward
                bxp, byp = ax + sx * math.cos(ang) * ll, ay + math.sin(ang) * ll
                tone = rnd.uniform(0.62, 1.12)
                colr = shade(leafc, tone) if tone <= 1.0 else mix(leafc, (190, 210, 110), (tone - 1.0) * 2.4)
                lay.brush([(ax, ay), ((ax + bxp) / 2 + sx * 5 * s, (ay + byp) / 2 - 4 * s), (bxp, byp)], 3 * s, 15 * s, 1 * s, color=colr)
        # dry sheaths and fallen leaves round the foot
        for _ in range(16):
            fx = x + rnd.uniform(-190, 190) * s
            lay.ellipse(fx, base + rnd.uniform(-6, 16) * s, rnd.uniform(26, 54) * s, rnd.uniform(5, 9) * s,
                        shade(straw, rnd.uniform(0.62, 1.0)), None, 0, rot=rnd.uniform(-0.4, 0.4))
    def fence(self, lay, x0, x1, base, s, seed):
        """a village fence of split bamboo (bera): uneven slats with cut tops, two rails, a post every few metres"""
        rnd = _rng(seed)
        wood = (150, 124, 84) if self.time == "day" else shade((120, 100, 70), 0.6)
        h = 240 * s
        x = x0
        while x < x1:
            hh = h * rnd.uniform(0.88, 1.06)
            w = rnd.uniform(14, 20) * s
            col = shade(wood, rnd.uniform(0.82, 1.08))
            lay.poly([(x, base), (x + w, base), (x + w, base - hh + 8 * s), (x + w * 0.5, base - hh), (x, base - hh + 8 * s)],
                     col, INK, max(1.0, 1.2 * s))
            lay.line([(x + w * 0.35, base - 6 * s), (x + w * 0.4, base - hh + 14 * s)], rgba(shade(col, 0.7)), max(1.0, 1.2 * s))
            x += w + rnd.uniform(3, 9) * s
        for ry in (0.32, 0.7):
            y = base - h * ry
            lay.poly([(x0 - 10 * s, y - 9 * s), (x1 + 10 * s, y - 7 * s), (x1 + 10 * s, y + 7 * s), (x0 - 10 * s, y + 9 * s)],
                     shade(wood, 0.78), INK, max(1.0, 1.4 * s))
        px = x0
        while px <= x1:
            lay.poly([(px - 13 * s, base + 4 * s), (px + 13 * s, base + 4 * s), (px + 11 * s, base - h * 1.12), (px - 11 * s, base - h * 1.12)],
                     shade(wood, 0.62), INK, max(1.0, 1.6 * s))
            px += 360 * s

    def path(self, seed, x_top, x_bottom, w_top=120, w_bottom=700):
        """a worn dirt footpath running from the far ground toward the camera, lighter than the ground, with
        pebbles and wheel ruts"""
        rnd = _rng(seed + 3)
        hz = self.horizon
        dirt = light(self.grnd, 0.22) if self.time == "day" else mix(self.grnd, (120, 104, 84), 0.35)
        lay = self.layer()
        left = [(x_top - w_top / 2, hz + 20), (x_top - w_top / 2 + (x_bottom - x_top) * 0.4 - 80, (hz + Y1) / 2), (x_bottom - w_bottom / 2, Y1)]
        right = [(x_bottom + w_bottom / 2, Y1), (x_top + w_top / 2 + (x_bottom - x_top) * 0.4 + 80, (hz + Y1) / 2), (x_top + w_top / 2, hz + 20)]
        poly = catmull(left, False, 10) + catmull(right, False, 10)
        lay.poly(poly, dirt, None, 0)

        def marks(l):
            for _ in range(140):
                yy = rnd.uniform(hz + 20, Y1)
                k = (yy - hz) / (Y1 - hz)
                xx = x_top + (x_bottom - x_top) * k + rnd.uniform(-1, 1) * (w_top + (w_bottom - w_top) * k) * 0.45
                r = (3 + 10 * k) * rnd.uniform(0.6, 1.4)
                l.ellipse(xx, yy, r * 1.6, r, shade(dirt, rnd.uniform(0.7, 1.15)), None, 0)
            for sx in (-0.22, 0.22):
                l.line([(x_top + sx * w_top, hz + 30), (x_bottom + sx * w_bottom, Y1)], rgba(shade(dirt, 0.8), 160), 6)
        lay.clipped(poly, marks)
        self.put(lay, blur=0.5)

    def grass(self, y, seed, n=260):
        rnd = _rng(seed + 99)
        lay = self.layer()
        for _ in range(n):
            x = rnd.uniform(X0, X1)
            yy = y + rnd.uniform(-60, 600)
            col = shade(self.fol, rnd.uniform(0.6, 1.05))
            for k in range(4):
                lay.brush([(x + k * 8, yy), (x + k * 8 + rnd.uniform(-30, 30), yy - rnd.uniform(30, 90))], 7, 1, color=col)
        self.put(lay, blur=0.6)

    @_roadside
    @_sways("bush")
    def bush(self, lay, x, base, s, seed, col=None):
        col = col or shade(self.fol, 0.95)
        self.foliage_clump(lay, x, base - 110 * s, 170 * s, col, seed)

    def treeline(self, y, depth, seed, height=260, col=None):
        """🌳 the far edge of a wood, made of single trees (nature.far_trees): trunks, lobed crowns of different kind,
        height and green, palms standing over them. (2026-11-21, the user: "the jungle looks like bubbles" - it
        was a band of round discs with a highlight on each.)"""
        import nature
        return nature.far_trees(self, y, depth, seed, height, col)

    def _treeline_old(self, y, depth, seed, height=260, col=None):
        rnd = _rng(seed)
        col = self.haze(col or self.fol, depth)
        lay = self.layer()
        pts = [(X0, y + 40)]
        x = X0
        while x < X1:
            x += rnd.uniform(60, 160)
            pts.append((x, y - height * rnd.uniform(0.5, 1.0)))
        pts += [(X1, y + 40), (X1, y + 300), (X0, y + 300)]
        lay.poly(catmull(pts[:-2], False, 6) + pts[-2:], col, None, 0)
        for _ in range(40):
            lay.circle(rnd.uniform(X0, X1), y - height * rnd.uniform(0.4, 0.9), rnd.uniform(40, 110), col, None, 0)
        # 🌳 … made of trees: every crown has its lit top and its dark underside, trunks show between them near the
        # ground, and the foot of the wall lies in shadow. (It was one flat green band with a wavy top.)
        lit, dark = light(col, 0.16), shade(col, 0.78)
        for _ in range(int(150 + height / 3)):
            cx, cy = rnd.uniform(X0, X1), y - height * rnd.uniform(0.12, 0.92)
            r = rnd.uniform(34, 92) * (0.7 + 0.3 * (y - cy) / max(1.0, height))
            lay.circle(cx + r * 0.12, cy + r * 0.22, r, rgba(dark, 150), None, 0)
            lay.circle(cx, cy, r * 0.9, rgba(col, 200), None, 0)
            lay.circle(cx - r * 0.24, cy - r * 0.28, r * 0.5, rgba(lit, 150), None, 0)
        for _ in range(60):
            tx = rnd.uniform(X0, X1)
            lay.line([(tx, y + 30), (tx + rnd.uniform(-10, 10), y - height * rnd.uniform(0.12, 0.3))], rgba(shade(col, 0.6), 150), rnd.uniform(4, 9))
        lay.poly([(X0, y - height * 0.16), (X1, y - height * 0.16), (X1, y + 60), (X0, y + 60)], rgba(shade(col, 0.66), 90), None, 0)
        self.put(lay, blur=3.2)      # (the far line of trees / hills: soft, not a smeared band)

    def hills(self, y, depth, seed, height=420, col=None):
        """⛰ wooded hills with an uneven skyline, folds in shadow and the texture of their woods (nature.hills) -
        they were one smooth green wave"""
        import nature
        return nature.hills(self, y, depth, seed, height, col)

    def mountains(self, y, depth, seed, height=1300, snow=True):
        """🏔 rock mountains: peaks, a sunlit and a shadow face, gullies, snow, forest on the lower slopes"""
        import nature
        return nature.mountains(self, y, depth, seed, height, snow)

    def _hills_old(self, y, depth, seed, height=420, col=None):
        rnd = _rng(seed)
        col = self.haze(col or mix(self.fol, (90, 110, 120), 0.4), depth)
        lay = self.layer()
        pts = [(X0, y)]
        x = X0
        while x < X1:
            x += rnd.uniform(500, 900)
            pts.append((x, y - height * rnd.uniform(0.4, 1.0)))
        pts += [(X1, y + 200), (X0, y + 200)]
        lay.poly(catmull(pts, True, 8), col, None, 0)
        self.put(lay, blur=2.4)

    # ------------------------------------------------------------------ buildings + objects
    @_roadside
    def hut(self, lay, x, base, s, seed, ruined=False, true_size=True):
        """🛖 every village hut of every background is the new Bengali mud house (houses.py) - a little smaller than the
        old box hut was wide, so the backgrounds keep their spacing. 📏 Never smaller than a real house beside a person
        standing at its depth (TRUE_SIZE)."""
        s = s * 0.86
        if true_size:
            s = true_scale("hut", base, s)
        houses.village_house(self, lay, x, base, s, seed, ruined=ruined)

    def _hut_old(self, lay, x, base, s, seed, ruined=False):
        wall = (176, 120, 78) if self.time == "day" else shade((150, 110, 76), 0.55)
        roof = (196, 160, 90) if self.time == "day" else shade((170, 140, 80), 0.5)
        w, h = 520 * s, 360 * s
        rnd = _rng(seed)
        body = [(x - w / 2, base), (x + w / 2, base), (x + w / 2, base - h), (x - w / 2, base - h)]
        lay.ellipse(x + 50 * s, base + 10 * s, w * 0.72, 30 * s, rgba((16, 20, 12), 70 if self.time == "day" else 40), None, 0)
        lay.poly(body, wall, shade(wall, 0.45), 1.4)
        # the painted detail of the reference's village huts: a plastered mud wall (patches, cracks, a darker
        # splash band along the foot), corner posts, a plank door in a frame, a small barred window and a deep
        # shadow under the eaves
        def mud(l):
            for _ in range(int(26 * max(1.0, s * 2))):
                px, py = rnd.uniform(x - w / 2, x + w / 2), rnd.uniform(base - h, base - h * 0.2)
                rw, rh = rnd.uniform(20, 70) * s, rnd.uniform(8, 26) * s
                # (hand-smoothed mud: faint, wide patches - strong ones made it a wall of stones)
                l.ellipse(px, py, rw * 1.8, rh * 1.4, rgba(shade(wall, rnd.uniform(0.93, 1.05)), 150), None, 0)
            for _ in range(5):
                px, py = rnd.uniform(x - w * 0.45, x + w * 0.45), rnd.uniform(base - h * 0.9, base - h * 0.35)
                pts = [(px, py)]
                for _ in range(4):
                    px, py = px + rnd.uniform(-14, 14) * s, py + rnd.uniform(10, 26) * s
                    pts.append((px, py))
                l.line(pts, rgba(shade(wall, 0.62)), max(1.0, 2.2 * s))
            # rain streaks running down from the eaves, the wall darker to the right (the side away from the light)
            for _ in range(14):
                px = rnd.uniform(x - w / 2, x + w / 2)
                l.line([(px, base - h), (px + rnd.uniform(-5, 5) * s, base - h * rnd.uniform(0.35, 0.7))], rgba(shade(wall, 0.74), 110), max(1.0, 3 * s))
            l.poly([(x + w * 0.18, base + 10), (x + w, base + 10), (x + w, base - h - 10), (x + w * 0.3, base - h - 10)], rgba(shade(wall, 0.6), 70), None, 0)
            # the deep shadow under the thatch
            l.poly([(x - w, base - h - 40 * s), (x + w, base - h - 40 * s), (x + w, base - h + 58 * s), (x - w, base - h + 58 * s)],
                   shade(wall, 0.5), None, 0)
            l.poly([(x - w, base - h + 58 * s), (x + w, base - h + 58 * s), (x + w, base - h + 84 * s), (x - w, base - h + 84 * s)],
                   rgba(shade(wall, 0.5), 110), None, 0)
        lay.clipped(body, mud)
        lay.poly([(x - w / 2, base - h * 0.15), (x + w / 2, base - h * 0.15), (x + w / 2, base), (x - w / 2, base)],
                 shade(wall, 0.8), INK, 1.5)
        post = shade(wall, 0.5)
        for px in (x - w / 2, x + w / 2):
            lay.poly([(px - 12 * s, base), (px + 12 * s, base), (px + 10 * s, base - h), (px - 10 * s, base - h)], post, INK, 1.4)
        door = [(x - 60 * s, base), (x + 60 * s, base), (x + 60 * s, base - 220 * s), (x - 60 * s, base - 220 * s)]
        lay.poly([(x - 72 * s, base), (x + 72 * s, base), (x + 72 * s, base - 234 * s), (x - 72 * s, base - 234 * s)],
                 shade(wall, 0.62), INK, 1.4)
        lay.poly(door, shade(wall, 0.42), INK, 1.6)
        for k in range(1, 4):
            dx = x - 60 * s + k * 30 * s
            lay.line([(dx, base - 4 * s), (dx, base - 216 * s)], rgba(shade(wall, 0.3)), max(1.0, 1.6 * s))
        wx = x + w * 0.3 if seed % 2 else x - w * 0.3
        win = [(wx - 40 * s, base - h * 0.72), (wx + 40 * s, base - h * 0.72), (wx + 40 * s, base - h * 0.45), (wx - 40 * s, base - h * 0.45)]
        lit = self.time != "day" and seed % 3 != 1        # most windows glow at night, like the reference's villages
        lay.poly(win, (236, 176, 86) if lit else shade(wall, 0.3), INK, 1.6)
        for k in (-1, 0, 1):
            lay.line([(wx + k * 20 * s, base - h * 0.72), (wx + k * 20 * s, base - h * 0.45)], rgba(shade(wall, 0.45)), max(1.0, 3 * s))
        if lit:
            self.lights.append((wx, base - h * 0.58, (255, 170, 70), 90 * s))
        rp = [(x - w * 0.68, base - h + 30 * s), (x, base - h - 280 * s), (x + w * 0.68, base - h + 30 * s)]
        if ruined:
            rp = [(x - w * 0.68, base - h + 30 * s), (x - 60 * s, base - h - 220 * s), (x + 40 * s, base - h - 120 * s),
                  (x + w * 0.6, base - h + 40 * s)]
        lay.poly(rp, roof, shade(roof, 0.4), 1.6)
        # thatch: layered rows of straw, darker toward the eaves, and a ragged straw fringe along the edge
        def thatch(l):
            for row in range(5):
                yy = base - h - 250 * s + row * 60 * s
                l.line([(x - w, yy + 30 * s), (x + w, yy + 30 * s)], rgba(shade(roof, 0.78 - row * 0.03)), max(1.0, 3 * s))
            for k in range(150):
                # every strand of straw, from the ridge down: light ones where the sun lies, dark ones between
                xx = x - w * 0.68 + k * w * 1.36 / 150 + rnd.uniform(-5, 5) * s
                tone = rnd.uniform(0.6, 1.12)
                colr = shade(roof, tone) if tone <= 1.0 else light(roof, (tone - 1.0) * 1.6)
                y1 = base - h - rnd.uniform(40, 270) * s
                l.line([(xx, base - h + 30 * s), (x + (xx - x) * 0.12, y1)], rgba(colr, 200), max(1.0, rnd.uniform(1.2, 2.6) * s))
            # the right slope lies away from the light
            l.poly([(x + w * 0.04, base - h - 300 * s), (x + w, base - h - 300 * s), (x + w, base - h + 60 * s), (x + w * 0.2, base - h + 60 * s)],
                   rgba(shade(roof, 0.55), 80), None, 0)
            # the thick edge of the thatch
            l.poly([(x - w, base - h + 6 * s), (x + w, base - h + 6 * s), (x + w, base - h + 40 * s), (x - w, base - h + 40 * s)],
                   rgba(shade(roof, 0.52), 170), None, 0)
        lay.clipped(rp, thatch)
        for k in range(26):
            t = k / 25
            ex = rp[0][0] + (rp[-1][0] - rp[0][0]) * t
            ey = rp[0][1] + (rp[-1][1] - rp[0][1]) * t
            lay.line([(ex, ey - 4 * s), (ex + rnd.uniform(-6, 6) * s, ey + rnd.uniform(10, 26) * s)],
                     rgba(shade(roof, 0.7)), max(1.0, 2.4 * s))

    @_roadside
    def house(self, lay, x, base, s, seed, wall=(232, 208, 160), roof=(176, 70, 52)):
        """A small-town house of around 1960: lime-washed wall with weather stains, a raised plinth, a tiled roof
        with a thick eave that throws its shadow on the wall, wooden shuttered windows in frames, a panelled door
        with a step. (It was a plain box with a red triangle on it.)"""
        rnd = _rng(seed)
        day = self.time == "day"
        if not day:
            wall, roof = shade(wall, 0.55), shade(roof, 0.55)
        w, h = 620 * s, 460 * s
        wood = (104, 68, 40) if day else (58, 42, 30)
        body = [(x - w / 2, base), (x + w / 2, base), (x + w / 2, base - h), (x - w / 2, base - h)]
        lay.ellipse(x + 60 * s, base + 12 * s, w * 0.7, 32 * s, rgba((16, 20, 12), 70 if day else 40), None, 0)
        lay.poly(body, wall, shade(wall, 0.5), 1.4)

        def weather(l):
            for _ in range(22):                                                # lime wash gone patchy
                l.ellipse(rnd.uniform(x - w / 2, x + w / 2), rnd.uniform(base - h, base), rnd.uniform(40, 120) * s, rnd.uniform(20, 60) * s,
                          rgba(shade(wall, rnd.uniform(0.9, 1.04)), 120), None, 0)
            for _ in range(16):                                                # streaks under the eaves, damp along the foot
                px = rnd.uniform(x - w / 2, x + w / 2)
                l.line([(px, base - h), (px + rnd.uniform(-4, 4) * s, base - h * rnd.uniform(0.5, 0.8))], rgba(shade(wall, 0.72), 100), max(1.0, 3 * s))
            l.poly([(x - w, base - 46 * s), (x + w, base - 46 * s), (x + w, base - 80 * s), (x - w, base - 70 * s)], rgba(shade(wall, 0.7), 90), None, 0)
            l.poly([(x + w * 0.2, base + 10), (x + w, base + 10), (x + w, base - h - 10), (x + w * 0.3, base - h - 10)], rgba(shade(wall, 0.62), 60), None, 0)
            l.poly([(x - w, base - h - 10), (x + w, base - h - 10), (x + w, base - h + 44 * s), (x - w, base - h + 44 * s)], shade(wall, 0.55), None, 0)
        lay.clipped(body, weather)
        # the plinth and the step
        lay.poly([(x - w / 2 - 14 * s, base), (x + w / 2 + 14 * s, base), (x + w / 2 + 14 * s, base - 44 * s), (x - w / 2 - 14 * s, base - 44 * s)],
                 shade(wall, 0.66), shade(wall, 0.4), 1.4)
        lay.poly([(x - 90 * s, base + 8 * s), (x + 90 * s, base + 8 * s), (x + 80 * s, base - 22 * s), (x - 80 * s, base - 22 * s)],
                 shade(wall, 0.78), shade(wall, 0.4), 1.2)
        # windows: a frame, two shutters with slats, a sill
        for dx in (-170, 170):
            cx = x + dx * s
            y0, y1 = base - h * 0.76, base - h * 0.4
            lay.poly([(cx - 62 * s, y0 - 10 * s), (cx + 62 * s, y0 - 10 * s), (cx + 62 * s, y1 + 8 * s), (cx - 62 * s, y1 + 8 * s)], shade(wood, 0.8), shade(wood, 0.5), 1.4)
            glass = (52, 70, 80) if day else (232, 172, 84)
            lay.poly([(cx - 50 * s, y0), (cx + 50 * s, y0), (cx + 50 * s, y1), (cx - 50 * s, y1)], glass, None, 0)
            for sx in (-1, 1):
                sh_ = [(cx + sx * 50 * s, y0), (cx + sx * 16 * s, y0 + 6 * s), (cx + sx * 16 * s, y1 - 6 * s), (cx + sx * 50 * s, y1)]
                lay.poly(sh_, light(wood, 0.16), shade(wood, 0.5), 1.2)
                for k in range(1, 6):
                    yy = y0 + (y1 - y0) * k / 6
                    lay.line([(cx + sx * 46 * s, yy), (cx + sx * 20 * s, yy)], rgba(shade(wood, 0.6)), max(1.0, 1.6 * s))
            lay.poly([(cx - 70 * s, y1 + 6 * s), (cx + 70 * s, y1 + 6 * s), (cx + 66 * s, y1 + 20 * s), (cx - 66 * s, y1 + 20 * s)], shade(wall, 0.8), shade(wall, 0.45), 1.0)
            if not day:
                self.lights.append((cx, base - h * 0.58, (255, 180, 80), 120 * s))
        # the door: a frame, two leaves with panels
        lay.poly([(x - 68 * s, base - 22 * s), (x + 68 * s, base - 22 * s), (x + 68 * s, base - 262 * s), (x - 68 * s, base - 262 * s)], shade(wood, 0.74), shade(wood, 0.45), 1.4)
        lay.poly([(x - 55 * s, base - 22 * s), (x + 55 * s, base - 22 * s), (x + 55 * s, base - 250 * s), (x - 55 * s, base - 250 * s)], wood, None, 0)
        lay.line([(x, base - 24 * s), (x, base - 248 * s)], rgba(shade(wood, 0.5)), max(1.0, 2.4 * s))
        for sx in (-1, 1):
            for (ya, yb) in ((236, 150), (136, 40)):
                lay.poly([(x + sx * 10 * s, base - ya * s), (x + sx * 46 * s, base - ya * s), (x + sx * 46 * s, base - yb * s), (x + sx * 10 * s, base - yb * s)],
                         light(wood, 0.1), shade(wood, 0.55), 1.0)
        # the roof: rows of clay tiles, the right half in shade, a thick eave
        rp = [(x - w * 0.62, base - h + 10 * s), (x, base - h - 270 * s), (x + w * 0.62, base - h + 10 * s)]
        lay.poly(rp, roof, shade(roof, 0.45), 1.6)

        def tiles(l):
            for row in range(9):
                yy = base - h - 262 * s + row * 32 * s
                l.line([(x - w, yy), (x + w, yy)], rgba(shade(roof, 0.66)), max(1.0, 2.4 * s))
                for k in range(-22, 23):
                    xx = x + k * 30 * s + (15 * s if row % 2 else 0)
                    l.line([(xx, yy), (xx, yy + 32 * s)], rgba(shade(roof, 0.74), 170), max(1.0, 1.4 * s))
                    if rnd.random() < 0.18:
                        l.poly([(xx, yy), (xx + 30 * s, yy), (xx + 30 * s, yy + 32 * s), (xx, yy + 32 * s)],
                               rgba(shade(roof, rnd.uniform(0.7, 0.9)) if rnd.random() < 0.6 else light(roof, 0.12), 120), None, 0)
            l.poly([(x + w * 0.04, base - h - 300 * s), (x + w, base - h - 300 * s), (x + w, base - h + 40 * s), (x + w * 0.2, base - h + 40 * s)],
                   rgba(shade(roof, 0.55), 80), None, 0)
        lay.clipped(rp, tiles)
        lay.poly([(x - w * 0.64, base - h + 8 * s), (x + w * 0.64, base - h + 8 * s), (x + w * 0.62, base - h + 30 * s), (x - w * 0.62, base - h + 30 * s)],
                 shade(roof, 0.6), shade(roof, 0.4), 1.2)
    @_roadside
    def temple(self, lay, x, base, s):
        # 🛕 a Bengal village temple (Renderer2D/objects.py); the old cream box with a dome stays below, unused
        return objects.temple(self, lay, x, base, s)
        col = (238, 214, 170) if self.time == "day" else (120, 106, 90)
        lay.poly([(x - 300 * s, base), (x + 300 * s, base), (x + 300 * s, base - 300 * s), (x - 300 * s, base - 300 * s)], col, INK, 2.0)
        lay.poly(catmull([(x - 230 * s, base - 300 * s), (x - 150 * s, base - 700 * s), (x, base - 900 * s), (x + 150 * s, base - 700 * s),
                          (x + 230 * s, base - 300 * s)], True, 8), col, INK, 2.2)
        for k in range(4):
            yy = base - (380 + k * 120) * s
            lay.line([(x - (200 - k * 35) * s, yy), (x + (200 - k * 35) * s, yy)], rgba(shade(col, 0.7)), 2.0)
        lay.poly([(x, base - 900 * s), (x + 80 * s, base - 960 * s), (x, base - 990 * s)], (230, 80, 30), INK, 1.4)
        lay.poly([(x - 70 * s, base), (x + 70 * s, base), (x + 70 * s, base - 200 * s), (x - 70 * s, base - 200 * s)], (70, 40, 30), INK, 1.6)

    def palace(self, lay, x, base, s):
        col = (240, 226, 196) if self.time == "day" else (110, 100, 92)
        for dx in (-700, 700):
            lay.poly([(x + dx * s - 160 * s, base), (x + dx * s + 160 * s, base), (x + dx * s + 160 * s, base - 900 * s),
                      (x + dx * s - 160 * s, base - 900 * s)], col, INK, 2.0)
            lay.poly(catmull([(x + dx * s - 170 * s, base - 900 * s), (x + dx * s, base - 1200 * s), (x + dx * s + 170 * s, base - 900 * s)],
                             True, 8), (226, 180, 80) if self.time == "day" else (110, 90, 50), INK, 2.0)
        lay.poly([(x - 560 * s, base), (x + 560 * s, base), (x + 560 * s, base - 700 * s), (x - 560 * s, base - 700 * s)], col, INK, 2.0)
        for k in range(-3, 4):
            lay.poly(catmull([(x + k * 150 * s - 50 * s, base - 140 * s), (x + k * 150 * s - 50 * s, base - 420 * s), (x + k * 150 * s, base - 480 * s),
                              (x + k * 150 * s + 50 * s, base - 420 * s), (x + k * 150 * s + 50 * s, base - 140 * s)], True, 6),
                     shade(col, 0.6), INK, 1.4)
        lay.poly(catmull([(x - 260 * s, base - 700 * s), (x, base - 1000 * s), (x + 260 * s, base - 700 * s)], True, 8),
                 (226, 180, 80) if self.time == "day" else (110, 90, 50), INK, 2.0)

    @_roadside
    def well(self, lay, x, base, s):
        col = (170, 150, 130) if self.time == "day" else (80, 74, 68)
        lay.poly([(x - 140 * s, base), (x + 140 * s, base), (x + 140 * s, base - 160 * s), (x - 140 * s, base - 160 * s)], col, INK, 2.0)
        lay.ellipse(x, base - 160 * s, 140 * s, 30 * s, shade(col, 0.5), INK, 2.0)
        for dx in (-120, 120):
            lay.line([(x + dx * s, base - 160 * s), (x + dx * s, base - 420 * s)], rgba((90, 60, 40)), 12 * s)
        lay.line([(x - 140 * s, base - 420 * s), (x + 140 * s, base - 420 * s)], rgba((90, 60, 40)), 12 * s)

    @_roadside
    def lamp(self, lay, x, base, s, lantern=True):
        if lantern:
            lay.poly(catmull([(x - 40 * s, base), (x + 40 * s, base), (x + 46 * s, base - 120 * s), (x, base - 150 * s),
                              (x - 46 * s, base - 120 * s)], True, 6), (60, 50, 40), INK, 2.0)
            lay.ellipse(x, base - 75 * s, 30 * s, 45 * s, (255, 210, 110), INK, 1.4)
            lay.line(catmull([(x - 30 * s, base - 150 * s), (x, base - 210 * s), (x + 30 * s, base - 150 * s)], False, 6), INK, 3 * s)
            self.lights.append((x, base - 75 * s, (255, 190, 90), 600 * s))
        else:
            lay.ellipse(x, base - 15 * s, 40 * s, 15 * s, (176, 96, 52), INK, 1.4)
            lay.poly(catmull([(x - 6 * s, base - 28 * s), (x, base - 70 * s), (x + 6 * s, base - 28 * s)], True, 4), (255, 200, 80), None, 0)
            self.lights.append((x, base - 40 * s, (255, 180, 80), 280 * s))

    # ------------------------------------------------------------------ town + sea objects
    def dim(self, col, k=0.55):
        """object colour for the time of day (painted darker at evening / night)"""
        if self.time == "day":
            return col
        if self.time == "evening":
            return shade(mix(col, (255, 170, 110), 0.12), 0.8)
        return shade(col, k)

    def building(self, lay, x, base, s, seed, floors=None, width=None, col=None, glow=True):
        """multi-storey apartment / office block with rows of windows (lit at night), balconies, roof tank"""
        rnd = _rng(seed)
        floors = floors or rnd.randint(4, 7)
        w = (width or rnd.uniform(520, 700)) * s
        fh = 210 * s
        h = floors * fh + 60 * s
        col = col or rnd.choice([(216, 198, 168), (196, 176, 152), (176, 186, 196), (222, 212, 190), (204, 160, 132), (170, 190, 170)])
        wall = self.dim(col)
        x0, x1 = x - w / 2, x + w / 2
        lay.poly([(x0, base), (x1, base), (x1, base - h), (x0, base - h)], wall, INK, 2.0)
        lay.poly([(x0 + w * 0.72, base), (x1, base), (x1, base - h), (x0 + w * 0.72, base - h)], shade(wall, 0.86), None, 0)
        lay.poly([(x0, base), (x1, base), (x1, base - h), (x0, base - h)], None, INK, 2.0)
        # parapet + roof water tank
        lay.poly([(x0 - 10 * s, base - h), (x1 + 10 * s, base - h), (x1 + 10 * s, base - h - 30 * s), (x0 - 10 * s, base - h - 30 * s)],
                 shade(wall, 0.9), INK, 1.6)
        if rnd.random() < 0.7:
            tx = x0 + w * rnd.uniform(0.2, 0.7)
            lay.poly([(tx, base - h - 30 * s), (tx + 110 * s, base - h - 30 * s), (tx + 110 * s, base - h - 130 * s), (tx, base - h - 130 * s)],
                     self.dim((60, 64, 70)), INK, 1.4)
        cols = max(2, int(w / (150 * s)))
        gap = w / cols
        lit_col = (255, 214, 120)
        for f in range(floors):
            fy = base - 60 * s - f * fh
            if f > 0:
                lay.line([(x0, fy), (x1, fy)], rgba(shade(wall, 0.75)), 1.4)
            for k in range(cols):
                wx = x0 + gap * (k + 0.5)
                ww, wh = gap * 0.28, fh * 0.3
                wy = fy - fh * 0.5
                if f == 0 and k == cols // 2:
                    # entrance / shop shutter on the ground floor
                    lay.poly([(wx - gap * 0.38, fy + 60 * s), (wx + gap * 0.38, fy + 60 * s), (wx + gap * 0.38, fy - fh * 0.62),
                              (wx - gap * 0.38, fy - fh * 0.62)], self.dim((90, 96, 104)), INK, 1.6)
                    for j in range(6):
                        yy = fy - fh * 0.6 + j * (fh * 0.62 + 60 * s) / 6
                        lay.line([(wx - gap * 0.36, yy), (wx + gap * 0.36, yy)], rgba(self.dim((60, 64, 70))), 1.0)
                    if self.time != "day":
                        lay.poly([(wx - gap * 0.38, fy - fh * 0.62), (wx + gap * 0.38, fy - fh * 0.62), (wx + gap * 0.38, fy - fh * 0.5),
                                  (wx - gap * 0.38, fy - fh * 0.5)], lit_col, INK, 1.0)
                    continue
                lit = self.time != "day" and rnd.random() < (0.6 if self.time == "night" else 0.45)
                if self.time == "spooky":
                    lit = rnd.random() < 0.15
                glass = lit_col if lit else ((126, 166, 196) if self.time == "day" else self.dim((60, 74, 96), 0.7))
                lay.poly([(wx - ww, wy - wh), (wx + ww, wy - wh), (wx + ww, wy + wh), (wx - ww, wy + wh)], glass, INK, 1.4)
                if not lit:
                    lay.poly([(wx - ww, wy - wh), (wx - ww * 0.2, wy - wh), (wx - ww * 0.9, wy + wh)], light(glass, 0.25), None, 0)
                lay.line([(wx, wy - wh), (wx, wy + wh)], rgba(shade(wall, 0.6)), 1.2)
                if lit and glow and rnd.random() < 0.35:
                    self.lights.append((wx, wy, (255, 190, 100), 90 * s))
                if f > 0 and (k + f) % 3 == 0:
                    # small balcony with a railing
                    lay.poly([(wx - ww * 1.4, wy + wh), (wx + ww * 1.4, wy + wh), (wx + ww * 1.4, wy + wh + 14 * s),
                              (wx - ww * 1.4, wy + wh + 14 * s)], shade(wall, 0.8), INK, 1.2)
                    for j in range(5):
                        bx = wx - ww * 1.3 + j * ww * 0.65
                        lay.line([(bx, wy + wh + 14 * s), (bx, wy + wh - 30 * s)], rgba(shade(wall, 0.55)), 1.2)
                    lay.line([(wx - ww * 1.4, wy + wh - 30 * s), (wx + ww * 1.4, wy + wh - 30 * s)], rgba(shade(wall, 0.55)), 1.6)

    def car(self, lay, x, base, s, col=None, seed=0, facing=1):
        """a small car seen from the side"""
        rnd = _rng(seed)
        col = col or rnd.choice([(200, 40, 40), (240, 200, 60), (60, 110, 180), (236, 236, 230), (60, 150, 90), (40, 40, 44)])
        body = self.dim(col)
        f = facing
        L, H = 560 * s, 150 * s
        r = 62 * s

        def X(u):
            return x + f * u
        lower = catmull([(X(-L / 2), base - 50 * s), (X(-L / 2 - 6 * s), base - H * 0.9), (X(-L * 0.3), base - H), (X(L * 0.42), base - H * 0.95),
                         (X(L / 2 + 6 * s), base - H * 0.6), (X(L / 2), base - 50 * s)], True, 6)
        cab = catmull([(X(-L * 0.36), base - H + 4), (X(-L * 0.24), base - H - 120 * s), (X(L * 0.12), base - H - 124 * s),
                       (X(L * 0.3), base - H + 4)], True, 6)
        lay.poly(cab, body, INK, 2.0)
        glass = (150, 190, 214) if self.time == "day" else (50, 60, 80)
        win1 = [(X(-L * 0.31), base - H - 4 * s), (X(-L * 0.21), base - H - 104 * s), (X(-L * 0.06), base - H - 106 * s), (X(-L * 0.06), base - H - 4 * s)]
        win2 = [(X(-L * 0.01), base - H - 4 * s), (X(-L * 0.01), base - H - 106 * s), (X(L * 0.1), base - H - 104 * s), (X(L * 0.24), base - H - 4 * s)]
        for wp in (win1, win2):
            lay.poly(wp, glass, INK, 1.4)
        lay.poly(lower, body, INK, 2.2)
        lay.clipped(lower, lambda l: l.poly([(x - L, base - H * 0.42), (x + L, base - H * 0.42), (x + L, base), (x - L, base)],
                                            shade(body, 0.75), None, 0))
        lay.line([(X(-L * 0.45), base - H * 0.62), (X(L * 0.45), base - H * 0.62)], rgba(light(body, 0.35)), 2.0)
        lay.line([(X(-L * 0.04), base - H * 0.95), (X(-L * 0.04), base - 50 * s)], INK, 1.2)
        lay.line([(X(L * 0.05), base - H * 0.62), (X(L * 0.12), base - H * 0.62)], INK, 2.4)
        lamp = (255, 236, 160) if self.time != "day" else (250, 246, 220)
        lay.ellipse(X(L / 2 - 4 * s), base - H * 0.7, 12 * s, 16 * s, lamp, INK, 1.2)
        lay.ellipse(X(-L / 2 + 2 * s), base - H * 0.72, 8 * s, 14 * s, (210, 40, 30), INK, 1.0)
        lay.poly([(X(L / 2 - 10 * s), base - 56 * s), (X(L / 2 + 10 * s), base - 56 * s), (X(L / 2 + 10 * s), base - 36 * s),
                  (X(L / 2 - 10 * s), base - 36 * s)], self.dim((170, 170, 176)), INK, 1.0)
        for u in (-L * 0.3, L * 0.3):
            lay.circle(X(u), base - r, r * 1.18, shade(body, 0.4), None, 0)
            lay.circle(X(u), base - r, r, (34, 32, 34), INK, 2.0)
            lay.circle(X(u), base - r, r * 0.5, self.dim((190, 190, 196)), INK, 1.4)
            lay.circle(X(u), base - r, r * 0.16, self.dim((110, 110, 116)), None, 0)
        if self.time in ("night", "evening"):
            self.lights.append((X(L / 2), base - H * 0.7, (255, 230, 160), 160 * s))

    def ship(self, lay, x, base, s, seed=0):
        """a big steamer: dark hull with a red waterline, white decks with windows, a funnel and two masts"""
        L = 1800 * s
        hull_h = 260 * s
        hull = self.dim((44, 50, 62))
        red = self.dim((176, 50, 40))
        white = self.dim((240, 238, 230))
        x0, x1 = x - L / 2, x + L / 2
        hp = catmull([(x0, base - hull_h), (x1 + 120 * s, base - hull_h - 40 * s), (x1, base - hull_h * 0.3), (x1 - 80 * s, base),
                      (x0 + 60 * s, base), (x0 - 20 * s, base - hull_h * 0.5)], True, 6)
        lay.poly(hp, hull, INK, 2.2)
        lay.clipped(hp, lambda l: l.poly([(x0 - 300, base - hull_h * 0.28), (x1 + 300, base - hull_h * 0.28), (x1 + 300, base + 10),
                                          (x0 - 300, base + 10)], red, None, 0))
        lay.clipped(hp, lambda l: l.line([(x0 - 300, base - hull_h * 0.82), (x1 + 300, base - hull_h * 0.86)], rgba(white), 6 * s))
        night = self.time != "day"
        for k in range(14):
            px = x0 + 140 * s + k * (L - 260 * s) / 13
            lay.circle(px, base - hull_h * 0.58, 14 * s, (255, 220, 130) if night and k % 3 else self.dim((170, 190, 205)), INK, 1.0)
        # superstructure: two deck levels + bridge
        d1 = [(x0 + L * 0.2, base - hull_h), (x0 + L * 0.82, base - hull_h), (x0 + L * 0.8, base - hull_h - 170 * s),
              (x0 + L * 0.22, base - hull_h - 170 * s)]
        d2 = [(x0 + L * 0.36, base - hull_h - 170 * s), (x0 + L * 0.74, base - hull_h - 170 * s), (x0 + L * 0.72, base - hull_h - 320 * s),
              (x0 + L * 0.4, base - hull_h - 320 * s)]
        for dk, y0, n in ((d1, base - hull_h - 85 * s, 12), (d2, base - hull_h - 245 * s, 7)):
            lay.poly(dk, white, INK, 2.0)
            xa, xb = dk[0][0] + 50 * s, dk[1][0] - 50 * s
            for k in range(n):
                wx = xa + k * (xb - xa) / max(1, n - 1)
                lay.poly([(wx - 22 * s, y0 - 30 * s), (wx + 22 * s, y0 - 30 * s), (wx + 22 * s, y0 + 26 * s), (wx - 22 * s, y0 + 26 * s)],
                         (255, 214, 120) if night and (k + n) % 2 else self.dim((90, 130, 160)), INK, 1.0)
        lay.line([(x0 + L * 0.2, base - hull_h - 170 * s), (x0 + L * 0.82, base - hull_h - 170 * s)], rgba(self.dim((150, 60, 50))), 5 * s)
        # funnel with smoke
        fx = x0 + L * 0.56
        fn = [(fx - 70 * s, base - hull_h - 320 * s), (fx + 70 * s, base - hull_h - 320 * s), (fx + 90 * s, base - hull_h - 560 * s),
              (fx - 50 * s, base - hull_h - 560 * s)]
        lay.poly(fn, self.dim((200, 60, 40)), INK, 2.0)
        lay.poly([fn[3], fn[2], (fx + 86 * s, base - hull_h - 500 * s), (fx - 54 * s, base - hull_h - 500 * s)], self.dim((30, 30, 34)), INK, 1.6)
        smoke = (200, 200, 200, 150) if self.time == "day" else (110, 110, 120, 140)
        for k in range(6):
            lay.d.ellipse(self.box(fx - 60 * s - k * 90 * s, base - hull_h - 620 * s - k * 46 * s, (46 + k * 18) * s), fill=smoke)
        # masts with lines and flags
        for mx, mh in ((x0 + L * 0.12, 700 * s), (x0 + L * 0.9, 620 * s)):
            lay.line([(mx, base - hull_h), (mx, base - hull_h - mh)], rgba(self.dim((60, 50, 40))), 9 * s)
            lay.line([(mx - 80 * s, base - hull_h - mh * 0.75), (mx + 80 * s, base - hull_h - mh * 0.75)], rgba(self.dim((60, 50, 40))), 6 * s)
            lay.line([(mx, base - hull_h - mh), (fx, base - hull_h - 420 * s)], rgba(self.dim((40, 36, 32))), 1.2)
            lay.poly([(mx, base - hull_h - mh), (mx + 70 * s, base - hull_h - mh + 20 * s), (mx, base - hull_h - mh + 40 * s)],
                     self.dim((40, 140, 70)), INK, 1.0)
        if night and s > 0.3:      # a far-away ship does not light up the characters
            self.lights.append((x0 + L * 0.55, base - hull_h - 160 * s, (255, 200, 110), 600 * s))

    def boat_small(self, lay, x, base, s, sail=True):
        """a Bengal country boat (nouka) with a curved hull and a square sail"""
        wood = self.dim((126, 84, 50))
        hp = catmull([(x - 520 * s, base - 150 * s), (x - 380 * s, base - 10 * s), (x + 380 * s, base - 10 * s), (x + 540 * s, base - 160 * s),
                      (x + 360 * s, base - 80 * s), (x - 360 * s, base - 80 * s)], True, 8)
        lay.poly(hp, wood, INK, 2.0)
        for k in range(3):
            lay.line(catmull([(x - 440 * s, base - 110 * s + k * 26 * s), (x, base - 40 * s + k * 18 * s), (x + 450 * s, base - 116 * s + k * 26 * s)],
                             False, 6), rgba(shade(wood, 0.7)), 1.2)
        lay.poly(catmull([(x - 200 * s, base - 80 * s), (x - 160 * s, base - 220 * s), (x + 120 * s, base - 220 * s), (x + 160 * s, base - 80 * s)],
                         True, 6), self.dim((190, 160, 100)), INK, 1.8)
        if sail:
            lay.line([(x + 40 * s, base - 80 * s), (x + 40 * s, base - 820 * s)], rgba(self.dim((90, 60, 36))), 8 * s)
            sp = [(x + 50 * s, base - 790 * s), (x + 360 * s, base - 760 * s), (x + 380 * s, base - 300 * s), (x + 50 * s, base - 270 * s)]
            lay.poly(sp, self.dim((226, 210, 170)), INK, 1.8)
            for k in range(3):
                lay.line([(x + 50 * s, base - (660 - k * 130) * s), (x + 365 * s, base - (630 - k * 130) * s)], rgba(self.dim((180, 160, 120))), 1.4)

    def streetlight(self, lay, x, base, s, facing=1):
        """a lamp post with a curved arm; glowing at evening / night"""
        pole = self.dim((70, 74, 80))
        h = 1150 * s
        lay.poly([(x - 30 * s, base), (x + 30 * s, base), (x + 22 * s, base - 140 * s), (x - 22 * s, base - 140 * s)], shade(pole, 0.9), INK, 1.6)
        lay.poly([(x - 12 * s, base - 130 * s), (x + 12 * s, base - 130 * s), (x + 9 * s, base - h), (x - 9 * s, base - h)], pole, INK, 1.6)
        arm = catmull([(x, base - h + 10 * s), (x + facing * 40 * s, base - h - 70 * s), (x + facing * 150 * s, base - h - 80 * s),
                       (x + facing * 220 * s, base - h - 50 * s)], False, 8)
        lay.line(arm, INK, 20 * s)
        lay.line(arm, rgba(pole), 13 * s)
        hx, hy = x + facing * 220 * s, base - h - 40 * s
        lay.poly(catmull([(hx - 70 * s, hy), (hx - 40 * s, hy - 34 * s), (hx + 40 * s, hy - 34 * s), (hx + 70 * s, hy)], True, 4),
                 shade(pole, 0.8), INK, 1.6)
        on = self.time in ("evening", "night", "spooky")
        lay.ellipse(hx, hy + 8 * s, 52 * s, 14 * s, (255, 236, 170) if on else self.dim((220, 224, 226)), INK, 1.2)
        if on:
            cone = Image.new("RGBA", lay.img.size, (0, 0, 0, 0))
            cd = ImageDraw.Draw(cone)
            cd.polygon(lay.P([(hx - 46 * s, hy + 12 * s), (hx + 46 * s, hy + 12 * s), (hx + 260 * s, base + 20 * s), (hx - 260 * s, base + 20 * s)]),
                       fill=(255, 220, 140, 40 if self.time != "evening" else 26))
            cone = cone.filter(ImageFilter.GaussianBlur(max(1, 14 * s * self.ppu)))
            lay.img.alpha_composite(cone)
            self.lights.append((hx, hy + 10 * s, (255, 210, 130), 520 * s))

    def pole_lamp(self, lay, x, base, s):
        """a village light: a bamboo pole with a bare bulb under a little tin shade - a warm cone of light and a pool
        on the ground where the characters stand (like the lamps that light the reference's night scenes)"""
        bam = self.dim((120, 96, 54), 0.7)
        h = 980 * s
        lay.poly([(x - 14 * s, base), (x + 14 * s, base), (x + 10 * s, base - h), (x - 10 * s, base - h)], bam, INK, 1.4)
        for k in range(1, 6):
            yy = base - h * k / 6
            lay.line([(x - 12 * s, yy), (x + 12 * s, yy)], rgba(shade(bam, 0.6)), 2 * s)
        lay.line([(x, base - h + 10 * s), (x + 120 * s, base - h - 20 * s)], rgba(bam), 9 * s)
        hx, hy = x + 120 * s, base - h + 20 * s
        lay.poly([(hx - 50 * s, hy - 10 * s), (hx + 50 * s, hy - 10 * s), (hx + 30 * s, hy - 40 * s), (hx - 30 * s, hy - 40 * s)],
                 (70, 74, 80), INK, 1.4)
        on = self.time in ("evening", "night", "spooky")
        lay.circle(hx, hy, 16 * s, (255, 236, 170) if on else (220, 220, 210), INK, 1.0)
        if on:
            cone = Image.new("RGBA", lay.img.size, (0, 0, 0, 0))
            cd = ImageDraw.Draw(cone)
            cd.polygon(lay.P([(hx - 34 * s, hy + 10 * s), (hx + 34 * s, hy + 10 * s), (hx + 420 * s, base + 60 * s),
                              (hx - 420 * s, base + 60 * s)]), fill=(255, 220, 150, 34 if self.time != "evening" else 22))
            cone = cone.filter(ImageFilter.GaussianBlur(max(1, 18 * s * self.ppu)))
            lay.img.alpha_composite(cone)
            # (the glow round the bulb is small: a big glow made a pale foggy disc in the sky; the cone and the pool
            # on the ground carry the light)
            self.lights.append((hx, hy, (255, 205, 130), 300 * s))
            self.pools.append((hx, 700 * s))

    def road_strip(self, lay, base, s, dirt=False):
        """a road running across the stage: asphalt with lane markings and kerbs (or a dirt track)"""
        hw = 120 * s
        y0, y1 = base - hw, base + hw
        if dirt:
            # 🛣 a village road (kancha rasta): packed earth with soft wavy edges, two wheel ruts worn darker, tufts
            # of grass along both sides and down the middle, pebbles (2026-11-22, the user: the car and the cycle
            # went over the grass - "a car always runs on a road")
            col = self.dim((184, 152, 108))
            top = [(x, y0 + 8 * s * math.sin(x / (170 * s)) + 4 * s * math.sin(x / (53 * s))) for x in range(int(X0), int(X1) + 60, 60)]
            bot = [(x, y1 + 9 * s * math.sin(x / (190 * s) + 1.3) + 4 * s * math.sin(x / (61 * s))) for x in range(int(X1) + 60, int(X0) - 60, -60)]
            lay.poly(top + bot, col, None, 0)
            lay.line(top, rgba(shade(col, 0.72), 200), max(1.0, 3 * s))
            for ry in (base - hw * 0.42, base + hw * 0.42):           # the ruts left by cart and car wheels
                lay.brush([(X0, ry), (X1, ry)], 30 * s, 30 * s, color=rgba(shade(col, 0.84), 170))
                lay.line([(X0, ry + 10 * s), (X1, ry + 10 * s)], rgba(shade(col, 0.7), 120), max(1.0, 2 * s))
            for k in range(220):
                xx = self.rnd.uniform(X0, X1)
                yy = self.rnd.uniform(y0, y1)
                lay.line([(xx, yy), (xx + self.rnd.uniform(16, 60), yy)], rgba(shade(col, 0.82), 110), 2)
            for k in range(60):
                xx, yy = self.rnd.uniform(X0, X1), self.rnd.uniform(y0 + 10 * s, y1 - 10 * s)
                lay.ellipse(xx, yy, self.rnd.uniform(4, 9) * s, self.rnd.uniform(3, 6) * s, self.dim((150, 140, 128)), rgba(INK, 90), 0.8)
            grass = self.dim((92, 140, 60))
            for k in range(240):
                edge = self.rnd.random()
                yy = (y0 + self.rnd.uniform(-6, 10) * s) if edge < 0.42 else ((y1 + self.rnd.uniform(-10, 6) * s) if edge < 0.84 else base + self.rnd.uniform(-12, 12) * s)
                xx = self.rnd.uniform(X0, X1)
                for j in range(3):
                    a = -math.pi / 2 + self.rnd.uniform(-0.7, 0.7)
                    ln = self.rnd.uniform(10, 26) * s * (0.6 if edge >= 0.84 else 1.0)
                    lay.line([(xx, yy), (xx + math.cos(a) * ln, yy + math.sin(a) * ln)], rgba(shade(grass, self.rnd.uniform(0.75, 1.1))), max(1.0, 2 * s))
            return
        asphalt = self.dim((84, 86, 92), 0.6)
        lay.poly([(X0, y0), (X1, y0), (X1, y1), (X0, y1)], asphalt, None, 0)
        lay.poly([(X0, y0 - 14 * s), (X1, y0 - 14 * s), (X1, y0), (X0, y0)], self.dim((190, 186, 176)), None, 0)
        lay.poly([(X0, y1), (X1, y1), (X1, y1 + 18 * s), (X0, y1 + 18 * s)], self.dim((200, 196, 186)), None, 0)
        lay.line([(X0, y0), (X1, y0)], INK, 1.4)
        lay.line([(X0, y1), (X1, y1)], INK, 1.4)
        for xx in range(int(X0), int(X1), int(max(60, 300 * s))):
            lay.poly([(xx, base - 6 * s), (xx + 150 * s, base - 6 * s), (xx + 150 * s, base + 6 * s), (xx, base + 6 * s)],
                     self.dim((240, 236, 220)), None, 0)
        for k in range(60):
            xx = self.rnd.uniform(X0, X1)
            yy = self.rnd.uniform(y0, y1)
            lay.line([(xx, yy), (xx + self.rnd.uniform(20, 80), yy)], rgba(shade(asphalt, 0.85), 110), 2)

    @_roadside
    def pot(self, lay, x, base, s, col=(186, 96, 52)):
        if self.time != "day":
            col = shade(col, 0.6)
        lay.poly(catmull([(x - 40 * s, base), (x + 40 * s, base), (x + 80 * s, base - 70 * s), (x + 40 * s, base - 140 * s),
                          (x - 40 * s, base - 140 * s), (x - 80 * s, base - 70 * s)], True, 6), col, INK, 1.8)
        lay.ellipse(x, base - 140 * s, 42 * s, 10 * s, shade(col, 0.6), INK, 1.4)


# ============================================================================ backgrounds
def _outdoor(p, seed, horizon=-520):
    p.sky(horizon)
    p.hills(horizon + 30, 0.7, seed, 300)
    p.treeline(horizon + 40, 0.55, seed + 1, 300)
    if LOOK == "comic" and p.time in ("day", "evening"):
        # reference4's open country: tall palms and round trees standing along the horizon, far huts between them
        rnd = _rng(seed * 31 + 5)
        far = p.layer()
        for k in range(9):
            x = X0 + 200 + k * (X1 - X0 - 400) / 8 + rnd.uniform(-150, 150)
            if k % 3 == 1:
                p.palm(far, x, horizon + 60, rnd.uniform(0.42, 0.56), seed + 40 + k, true_size=False)
            elif k % 3 == 2:
                p.hut(far, x, horizon + 70, rnd.uniform(0.34, 0.42), seed + 60 + k, true_size=False)
            else:
                p.tree(far, x, horizon + 60, rnd.uniform(0.38, 0.5), seed + 50 + k, true_size=False)
        p.put(far, blur=1.6)
    p.ground(horizon=horizon)
    if LOOK != "comic":
        # 🌱 grass grows over the earth (the comic look paints its ground green already)
        import nature
        nature.turf(p, seed, horizon)
    if LOOK == "comic" and p.time in ("day", "evening"):
        # wild flowers and darker tufts in the grass (the flat green ground looked empty)
        rnd = _rng(seed * 17 + 3)
        lay = p.layer()
        cols = [(250, 214, 60), (244, 244, 240), (236, 96, 110), (250, 150, 60)]
        # (a few - reference4's ground is smooth green; 150 of them measured as far more line detail than it has)
        for k in range(45):
            x, y = rnd.uniform(X0, X1), rnd.uniform(horizon + 90, Y1 - 20)
            s = 0.45 + (y - horizon) / (Y1 - horizon) * 0.9
            if k % 3 == 0:
                lay.brush([(x - 16 * s, y), (x - 6 * s, y - 34 * s)], 7 * s, 1.5 * s, color=shade(p.grnd, 0.72))
                lay.brush([(x, y), (x + 2 * s, y - 44 * s)], 7 * s, 1.5 * s, color=shade(p.grnd, 0.72))
                lay.brush([(x + 14 * s, y), (x + 22 * s, y - 30 * s)], 7 * s, 1.5 * s, color=shade(p.grnd, 0.72))
            else:
                lay.line([(x, y), (x, y - 26 * s)], rgba(shade(p.grnd, 0.7)), 4 * s)
                lay.circle(x, y - 30 * s, 9 * s, cols[k % len(cols)], INK, 1.0)
        p.put(lay, blur=0.6)


def bg_village(p, seed):
    _outdoor(p, seed)
    p.path(seed, 150, -350, 260, 2600)        # the worn footpath through the village (like the reference's mud lanes)
    lay = p.layer()
    p.tree(lay, 300, -480, 0.7, seed + 6)
    p.palm(lay, -1700, -420, 0.8, seed + 2)
    # (📏 the two houses at their real size are each about 2400 wide: they stand further apart, a lane between them)
    p.hut(lay, -1200, -380, 0.9, seed + 3)
    p.hut(lay, 1200, -400, 0.8, seed + 4)
    p.put(lay, blur=2.0)
    if p.time in ("night", "spooky", "evening"):
        lay = p.layer()
        p.pole_lamp(lay, -380, -330, 0.85)       # the light the characters stand in at night
        p.put(lay, blur=0.8)
    lay = p.layer()
    # bamboo fences between the huts (the painted village sets are full of them)
    p.fence(lay, -1500, -1150, -330, 0.75, seed + 11)
    p.fence(lay, 1250, 1900, -340, 0.7, seed + 12)
    p.put(lay, blur=1.2)
    lay = p.layer()
    p.bamboo(lay, 1500, -200, 0.8, seed + 5, 9)
    p.bamboo(lay, -1650, -180, 0.7, seed + 9, 6)
    p.put(lay, blur=1.2)
    p.grass(-150, seed)
    near = p.layer()
    p.bush(near, -1400, 80, 1.1, seed + 7)
    p.bush(near, 1500, 100, 1.2, seed + 8)
    p.put(near, blur=1.0)


def bg_sky(p, seed):
    _outdoor(p, seed)
    lay = p.layer()
    for i, x in enumerate((-1700, -700, 900, 1800)):
        p.tree(lay, x, -420 + (i % 2) * 40, 0.75, seed + i)
    p.put(lay, blur=1.5)


def bg_forest(p, seed, dense=False):
    # 🌲 INSIDE a forest (2026-11-21, the user: "should look like a real forest or jungle"): the wood closes in on
    # every side - tall walls of trees behind, the crowns meeting overhead so that the sky only shows in gaps,
    # big trunks whose crowns are up in that roof, creepers, ferns and bushes under them, a green-brown floor
    # of moss and fallen leaves. (It was a row of round trees on bare earth under an open blue sky.)
    import nature
    p.sky(-700)
    p.treeline(-640, 0.62, seed, 1150)
    p.treeline(-500, 0.36, seed + 1, 820)
    floor = mix(p.grnd, p.fol, 0.34) if p.time == "day" else mix(p.grnd, p.fol, 0.22)
    p.ground(col=floor, horizon=-520)
    lay = p.layer()
    rnd = _rng(seed)
    moss = p.layer()
    for _ in range(90):
        mx_, my_ = rnd.uniform(X0, X1), rnd.uniform(-480, 500)
        kk = 0.4 + (my_ + 520) / 1100
        moss.poly(nature.blob(mx_, my_, rnd.uniform(90, 260) * kk, rnd.uniform(14, 40) * kk, rnd, 10, 0.3),
                  rgba(mix(floor, p.fol, rnd.uniform(0.25, 0.6)), 150), None, 0)
    p.put(moss, blur=1.0)
    # 🌲 a forest has depth: behind the big trees a second, smaller and paler row stands further in, with the haze of
    # the wood between; the light falls through in slanting shafts; fallen leaves lie on the ground
    far = p.layer()
    for k in range(13 if not dense else 18):
        x = -2500 + k * (5000 / (13 if not dense else 18)) + rnd.uniform(-120, 120)
        p.tree(far, x, -470 + rnd.uniform(-30, 30), rnd.uniform(0.5, 0.66), seed + 200 + k, true_size=False)
    far.poly([(X0, -1500), (X1, -1500), (X1, -380), (X0, -380)], rgba(p.haze(p.fol, 0.5), 92 if p.time == "day" else 60), None, 0)
    p.put(far, blur=2.6)
    n_big = 8 if not dense else 12
    for k in range(n_big):
        x = -2400 + k * (4800 / n_big) + rnd.uniform(-130, 130)
        if k % 3 == 1:
            p.tree(lay, x, -360 + rnd.uniform(-60, 60), rnd.uniform(0.8, 1.05), seed + 10 + k, "banyan" if k % 2 == 0 else "round")
        else:
            nature.tall_trunk(p, lay, x, -330 + rnd.uniform(-70, 90), rnd.uniform(0.9, 1.45), seed + 10 + k)
    p.put(lay, blur=2.0)
    nature.canopy(p, seed + 77)
    under = p.layer()
    for k in range(16 if not dense else 24):
        fx = rnd.uniform(X0 + 100, X1 - 100)
        fy = rnd.uniform(-400, -150)
        nature.fern(p, under, fx, fy, 0.5 + (fy + 520) / 600, seed + 300 + k)
    p.put(under, blur=1.0)
    if p.time == "day":
        rays = p.layer()
        for k in range(5):
            rx0 = rnd.uniform(X0 + 300, X1 - 300)
            rays.poly([(rx0, -1500), (rx0 + rnd.uniform(90, 200), -1500), (rx0 + 760, 40), (rx0 + 460, 40)], rgba((255, 244, 190), 26), None, 0)
        p.put(rays, blur=8)
    litter = p.layer()
    for _ in range(170):
        lx, ly = rnd.uniform(X0, X1), rnd.uniform(-330, 240)
        litter.ellipse(lx, ly, rnd.uniform(10, 22), rnd.uniform(4, 8), rgba(shade((176, 132, 62), rnd.uniform(0.55, 1.0)) if p.time == "day" else (70, 60, 44), 190),
                       None, 0, rot=rnd.uniform(-0.8, 0.8))
    p.put(litter, blur=0.6)
    lay2 = p.layer()
    p.bamboo(lay2, -1500, -100, 0.9, seed + 30, 9)
    p.bamboo(lay2, 1550, -80, 0.9, seed + 31, 9)
    p.put(lay2, blur=1.5)
    p.grass(-200, seed)
    near = p.layer()
    for x in (-1800, -900, 1100, 1900):
        p.bush(near, x, 120, 1.3, seed + int(x))
    for k, x in enumerate((-2250, -1350, -420, 520, 1500, 2300)):
        nature.fern(p, near, x + rnd.uniform(-90, 90), 150 + rnd.uniform(0, 160), 1.3, seed + 400 + k)
    p.put(near, blur=1.5)
    p.fog(-300, 300, 34)


def bg_river(p, seed):
    # 🌊 a river as it runs past a village (2026-11-21: it was a flat blue band between two strips of bare earth with a
    # brown box for a boat): the far bank a grassy slope with its trees mirrored darkly in the water, the water
    # paler toward the far side, reeds at both edges, a wet sandy shore on this side, a country boat lying in it
    import nature
    _outdoor(p, seed, -560)
    rnd = _rng(seed * 11 + 4)
    day = p.time == "day"
    lay = p.layer()
    water = (70, 120, 150) if day else (24, 34, 48)
    if LOOK == "comic":      # bright flat water, also in the evening
        water = (64, 150, 214) if day else (88, 128, 190) if p.time == "evening" else (30, 48, 86)
    bands = 46        # (fine steps: nine showed as stripes in a close picture)
    for k in range(bands):
        y0, y1 = -470 + 230 * k / bands, -470 + 230 * (k + 1) / bands + 2
        lay.poly([(X0, y0), (X1, y0), (X1, y1), (X0, y1)], mix(light(water, 0.3), shade(water, 0.86), k / (bands - 1)), None, 0)
    # 🏞 the river comes from far away: a bend of it narrows into the distance on the left, out of the trees
    arm_x0, arm_x1, arm_far = -1650, -1020, -1330
    left_edge = catmull([(arm_x0, -468), (arm_x0 + 170, -492), (arm_far - 10, -527)], False, 8)
    right_edge = catmull([(arm_far + 10, -527), (arm_x1 - 120, -494), (arm_x1, -468)], False, 8)
    arm = left_edge + right_edge
    lay.poly(arm, light(water, 0.28), None, 0)
    for k in range(7):                                   # the far water lies flat: a few long pale streaks
        t = (k + 1) / 8.0
        y = -468 - 58 * t
        half = (arm_x1 - arm_x0) / 2 * (1 - t) + 10 * t
        cx = (arm_x0 + arm_x1) / 2 * (1 - t) + arm_far * t
        lay.line([(cx - half * 0.6, y), (cx + half * 0.5, y)], rgba(light(water, 0.5), 110), 1.6)
    # faint still ripples (the moving ones are drawn on them in every picture - water.py)
    for _ in range(60):
        x, y = p.rnd.uniform(X0, X1), p.rnd.uniform(-460, -250)
        ln = 30 + 120 * (y + 470) / 230
        lay.line([(x, y), (x + ln, y)], rgba(light(water, 0.25), 70), 1.4 + 1.6 * (y + 470) / 230)
    p.put(lay, blur=1.0)
    # the far bank and its trees mirrored in the water: soft upright streaks of their colours, not a jagged dark band
    mirror = p.layer()
    for _ in range(70):
        mx = rnd.uniform(X0, X1)
        if arm_x0 - 40 < mx < arm_x1 + 40:
            continue
        mh = rnd.uniform(30, 110)
        mirror.ellipse(mx, -468 + mh / 2, rnd.uniform(22, 70), mh / 2, rgba(shade(p.haze(p.fol, 0.4), rnd.uniform(0.6, 0.85)), 70), None, 0)
    mirror.poly([(X0, -470), (X1, -470), (X1, -452), (X0, -452)], rgba(shade(water, 0.7), 90), None, 0)
    p.put(mirror, blur=6.0)
    # (always: the river flows sideways in every picture - water.py draws it, no Blender needed)
    p.water_here(-528, -240, -560, light(water, 0.32), shade(water, 0.8), kind="river")
    lay = p.layer()
    grass = mix(p.grnd, p.fol, 0.6 if day else 0.3)
    sand = light(p.grnd, 0.2) if day else mix(p.grnd, (120, 110, 96), 0.3)
    # the far bank: a low grassy slope down to the water (left and right of the bend), a dark wet line at its foot
    far = [(X0, -470)]
    x = X0
    while x < X1:
        x += rnd.uniform(90, 220)
        far.append((min(x, X1), -470 + rnd.uniform(-8, 6)))
    left_bank = [(X0, -527)] + [pt for pt in far if pt[0] < arm_x0] + left_edge
    right_bank = right_edge + [pt for pt in far if pt[0] > arm_x1] + [(X1, -470), (X1, -527)]
    for bank in (left_bank, right_bank):
        lay.poly(bank, shade(grass, 0.92), None, 0)
    lay.line([pt for pt in far if pt[0] < arm_x0] + left_edge[:1], rgba(shade(p.grnd, 0.55)), 4)
    lay.line(left_edge, rgba(shade(p.grnd, 0.6)), 2.5)
    lay.line(right_edge, rgba(shade(p.grnd, 0.6)), 2.5)
    lay.line([right_edge[-1]] + [pt for pt in far if pt[0] > arm_x1], rgba(shade(p.grnd, 0.55)), 4)
    for k in range(16):
        rx_ = X0 + 150 + k * (X1 - X0 - 300) / 15 + rnd.uniform(-90, 90)
        if arm_x0 - 60 < rx_ < arm_x1 + 60:
            continue
        nature.reeds(p, lay, rx_, -466, 0.34, seed + 70 + k, 9)
    for k in range(4):                                   # reeds along the bend, smaller further away
        t = (k + 0.5) / 4.0
        nature.reeds(p, lay, left_edge[int(t * (len(left_edge) - 1))][0] - 10, left_edge[int(t * (len(left_edge) - 1))][1] + 2, 0.24 - 0.12 * t, seed + 40 + k, 6)
        nature.reeds(p, lay, right_edge[int((1 - t) * (len(right_edge) - 1))][0] + 10, right_edge[int((1 - t) * (len(right_edge) - 1))][1] + 2, 0.24 - 0.12 * t, seed + 50 + k, 6)
    nature.country_boat(p, lay, rnd.uniform(-520, -260), -372, 1.0)
    # this side: wet sand running into the water in a soft uneven line, then grass
    near = [(X0, -200)]
    x = X0
    while x < X1:
        x += rnd.uniform(110, 260)
        near.append((x, -244 + rnd.uniform(-10, 12)))
    lay.poly(near + [(X1, -200)], sand, None, 0)
    lay.line(near[1:], rgba(shade(sand, 0.7)), 5)
    for _ in range(40):
        lay.ellipse(rnd.uniform(X0, X1), rnd.uniform(-232, -206), rnd.uniform(6, 14), rnd.uniform(3, 6), shade(sand, rnd.uniform(0.7, 0.9)), None, 0)
    for k in range(11):
        rx = X0 + 200 + k * (X1 - X0 - 400) / 10 + rnd.uniform(-160, 160)
        if abs(rx) > 420:                                   # (the middle of the shore stays open: the people stand there)
            nature.reeds(p, lay, rx, -236, 0.8, seed + 90 + k, 13)
    p.put(lay, blur=1.0)
    lay2 = p.layer()
    p.palm(lay2, -2000, -200, 0.8, seed + 4)
    p.bamboo(lay2, 2000, -180, 0.8, seed + 5)
    p.put(lay2, blur=1.5)


def bg_field(p, seed):
    # 🌾 rice fields (2026-11-21: it was a brown plain with straw-coloured scratches): plots between earth bunds running
    # to the horizon - young green, full green, ripe gold, one flooded -, the rice in rows; trees, palms and a hut
    # at the far edge; the people stand on the broad bund in the middle
    import nature
    _outdoor(p, seed, -560)
    nature.paddy(p, seed)
    lay2 = p.layer()
    # (at the far edge of the fields: their painted, distant size)
    p.tree(lay2, -1900, -520, 0.6, seed, true_size=False)
    p.palm(lay2, -1150, -530, 0.5, seed + 2, true_size=False)
    p.palm(lay2, 780, -535, 0.45, seed + 3, true_size=False)
    p.hut(lay2, 1600, -530, 0.55, seed, true_size=False)
    p.put(lay2, blur=2.0)

def bg_mountain(p, seed):
    # 🏔 mountains that are mountains (2026-11-21, the user: "a mountain should look like a mountain"): a far range of
    # rock peaks with snow, a nearer and darker range in front of it, wooded foothills, the edge of a wood, and a
    # high meadow with boulders. (They were two smooth green waves.)
    import nature
    p.sky(-600)
    # (not higher than a wide picture shows: the peaks must be IN the picture behind the people, not above it)
    nature.mountains(p, -560, 0.5, seed, 1080, True, span=(600, 980))
    nature.mountains(p, -540, 0.26, seed + 1, 600, snow=False, span=(380, 660))
    p.hills(-520, 0.14, seed + 3, 380, col=shade(p.fol, 0.8))
    p.treeline(-500, 0.12, seed + 2, 230)
    meadow = mix(p.grnd, p.fol, 0.5) if p.time == "day" else mix(p.grnd, p.fol, 0.25)
    p.ground(col=meadow, horizon=-520)
    rnd = _rng(seed + 9)
    rocks = p.layer()
    stone = (134, 132, 128) if p.time == "day" else shade((104, 104, 108), 0.5)
    for _ in range(26):
        bx, by = rnd.uniform(X0, X1), rnd.uniform(-470, 420)
        if abs(bx) < 900 and by > -150:
            continue                                        # (the acting area stays clear)
        k = 0.35 + (by + 520) / 900
        rx_, ry_ = rnd.uniform(40, 120) * k, rnd.uniform(26, 70) * k
        rocks.ellipse(bx + rx_ * 0.2, by + ry_ * 0.2, rx_ * 1.15, ry_ * 0.3, rgba((14, 22, 14), 70), None, 0)
        body = nature.blob(bx, by - ry_ * 0.7, rx_, ry_, rnd, 9, 0.28)
        rocks.poly(body, shade(stone, rnd.uniform(0.85, 1.05)), None, 0)
        rocks.clipped(body, lambda l, bx=bx, by=by, rx_=rx_, ry_=ry_: (
            l.poly([(bx + rx_ * 0.1, by - ry_ * 2), (bx + rx_ * 2, by - ry_ * 2), (bx + rx_ * 2, by + ry_), (bx - rx_ * 0.2, by + ry_)], rgba(shade(stone, 0.62), 190), None, 0),
            l.line([(bx - rx_ * 0.7, by - ry_ * 1.1), (bx - rx_ * 0.1, by - ry_ * 1.5)], rgba(light(stone, 0.3), 200), 5 * k)))
    p.put(rocks, blur=0.8)
    lay = p.layer()
    for x in (-1900, 1800):
        p.tree(lay, x, -300, 0.9, seed + int(x))
    p.put(lay, blur=1.5)
    p.grass(-200, seed, 150)


def bg_beach(p, seed):
    p.sky(-560)
    lay = p.layer()
    sea = (60, 140, 190) if p.time == "day" else (20, 36, 54)
    lay.poly([(X0, -560), (X1, -560), (X1, -300), (X0, -300)], sea, None, 0)
    for _ in range(60):
        x, y = p.rnd.uniform(X0, X1), p.rnd.uniform(-550, -310)
        lay.line([(x, y), (x + 100, y)], rgba(light(sea, 0.3), 140), 2.5)
    p.put(lay, blur=0.8)
    p.ground((214, 190, 140) if p.time == "day" else (80, 74, 60), horizon=-300)
    lay2 = p.layer()
    p.palm(lay2, -1900, -100, 1.0, seed)
    p.palm(lay2, 2000, -60, 0.9, seed + 1)
    p.put(lay2, blur=1.0)


def bg_haunted(p, seed):
    p.time = "spooky" if p.time not in ("night", "spooky") else p.time
    p.sky(-600)
    p.treeline(-560, 0.5, seed, 520)
    p.ground(horizon=-520)
    lay = p.layer()
    trunk = (40, 36, 34)
    for x, s in ((-1600, 1.2), (1500, 1.0), (300, 0.7)):
        base = -380
        tp = catmull([(x - 60 * s, base), (x - 30 * s, base - 700 * s), (x + 30 * s, base - 700 * s), (x + 70 * s, base)], True, 6)
        lay.poly(tp, trunk, INK, 2.0)
        rnd = _rng(int(x))

        def furrows(l, x=x, s=s, base=base, rnd=rnd):
            # dead bark: deep furrows and a faint moonlit edge
            for k in range(6):
                bx = x + rnd.uniform(-40, 50) * s
                l.line([(bx, base), (bx + rnd.uniform(-10, 10) * s, base - 380 * s), (bx + rnd.uniform(-14, 14) * s, base - 690 * s)],
                       rgba(shade(trunk, 0.55)), max(1.0, 2.4 * s))
            l.line([(x - 52 * s, base - 8), (x - 26 * s, base - 690 * s)], rgba(light(trunk, 0.3)), max(1.0, 3 * s))
        lay.clipped(tp, furrows)
        for k in range(7):
            a0 = (x, base - rnd.uniform(400, 700) * s)
            a1 = (x + rnd.uniform(-420, 420) * s, a0[1] - rnd.uniform(150, 420) * s)
            lay.brush(catmull([a0, ((a0[0] + a1[0]) / 2, a1[1] + 60 * s), a1], False, 6), 24 * s, 3 * s, color=trunk)
    p.hut(lay, -500, -420, 0.7, seed, ruined=True)
    p.put(lay, blur=1.5)
    # a broken fence, dry scrub and stones on the ground: the abandoned, overgrown look of the reference's
    # haunted places (an empty foggy field looked unfinished)
    lay = p.layer()
    rnd = _rng(seed + 21)
    p.fence(lay, 700, 1000, -360, 0.7, seed + 22)
    p.fence(lay, 1130, 1300, -350, 0.7, seed + 23)
    dry = shade((96, 84, 58), 0.6)
    for _ in range(26):
        x, y = rnd.uniform(X0 + 200, X1 - 200), rnd.uniform(-330, 60)
        k = 0.6 + (y + 330) / 400
        for j in range(7):
            a = -math.pi / 2 + rnd.uniform(-0.9, 0.9)
            ln = rnd.uniform(40, 110) * k
            lay.line([(x, y), (x + math.cos(a) * ln, y + math.sin(a) * ln)], rgba(shade(dry, rnd.uniform(0.7, 1.2))), max(1.0, 2.2 * k))
    for _ in range(14):
        x, y = rnd.uniform(X0 + 200, X1 - 200), rnd.uniform(-320, 80)
        r = rnd.uniform(14, 30) * (0.6 + (y + 330) / 400)
        lay.ellipse(x, y, r * 1.5, r, shade((88, 86, 82), rnd.uniform(0.5, 0.8)), INK, 1.2)
    p.put(lay, blur=0.8)
    p.fog(-420, 260, 60)
    p.fog(-150, 200, 34)


def bg_night(p, seed):
    if p.time == "day":
        p.time = "night"
        p.sky_top, p.horizon_c, p.fol, p.grnd, p.wallc, p.fogc = PAL["night"]
    bg_village(p, seed)


def bg_forestvillage(p, seed):
    """village huts on the left, a dense forest on the right and behind"""
    p.sky(-560)
    p.hills(-530, 0.7, seed, 260)
    p.treeline(-520, 0.5, seed + 1, 620)                 # the forest wall behind everything
    p.treeline(-470, 0.3, seed + 2, 380, col=shade(p.fol, 0.85))
    p.ground(horizon=-520)
    rnd = _rng(seed)
    lay = p.layer()
    # forest side (right): many big trees close together, banyan roots, bamboo
    for k in range(9):
        x = 500 + k * 260 + rnd.uniform(-60, 60)
        p.tree(lay, x, -470 + rnd.uniform(-40, 30), rnd.uniform(0.85, 1.15), seed + 40 + k, "banyan" if k % 3 == 1 else "round")
    p.tree(lay, -300, -500, 0.9, seed + 60)
    p.put(lay, blur=2.2)
    lay = p.layer()
    p.palm(lay, -2200, -430, 0.85, seed + 2)
    # (📏 one house at its real size fills the village side; two would stand inside each other)
    p.hut(lay, -1350, -400, 0.9, seed + 3)
    draw_prop(p, lay, "haystack", -2450, -330, 0.6, seed + 5)
    for k in range(5):
        x = 1100 + k * 330 + rnd.uniform(-60, 60)
        p.tree(lay, x, -300 + rnd.uniform(-30, 30), rnd.uniform(0.95, 1.2), seed + 70 + k, "round")
    p.put(lay, blur=1.6)
    lay2 = p.layer()
    p.bamboo(lay2, 2200, -160, 0.9, seed + 31, 10)
    p.bamboo(lay2, -2350, -170, 0.7, seed + 32, 6)
    p.put(lay2, blur=1.2)
    p.grass(-150, seed)
    near = p.layer()
    p.bush(near, -1500, 90, 1.1, seed + 7)
    for x in (1300, 1900, 2400):
        p.bush(near, x, 110, 1.3, seed + x)
    p.put(near, blur=1.2)
    p.fog(-420, 220, 40 if p.time == "day" else 70)


def bg_sea(p, seed):
    """open sea to the horizon with waves, a ship far away and a country boat; the characters stand on a sandy shore"""
    hz = -720
    shore = -170
    p.sky(hz)
    d = p.time == "day"
    far_c = {"day": (122, 176, 206), "evening": (150, 120, 140), "night": (26, 42, 62), "spooky": (24, 44, 46)}[p.time]
    near_c = {"day": (36, 106, 156), "evening": (70, 66, 104), "night": (14, 24, 40), "spooky": (14, 30, 32)}[p.time]
    lay = p.layer()
    h0 = int((hz - Y0) * p.ppu)
    h1 = int((shore + 40 - Y0) * p.ppu)
    grad = Image.linear_gradient("L").resize((lay.w, max(2, h1 - h0)))
    sea = Image.composite(Image.new("RGBA", grad.size, rgba(near_c)), Image.new("RGBA", grad.size, rgba(far_c)), grad)
    lay.img.paste(sea, (0, h0))
    rnd = _rng(seed)
    # sun / moon glitter path on the water
    if p.time in ("evening", "night", "spooky"):
        gx = -900 if p.time == "evening" else 900
        gcol = (255, 190, 120) if p.time == "evening" else (220, 230, 240)
        for _ in range(90):
            y = rnd.uniform(hz + 6, shore - 20)
            k = (y - hz) / (shore - hz)
            x = gx + rnd.gauss(0, 60 + 260 * k)
            lay.line([(x, y), (x + rnd.uniform(20, 90) * (0.3 + k), y)], rgba(gcol, 170), 2 + 3 * k)
    # wave strokes: small and dense far away, bigger near the shore
    wc = light(mix(far_c, near_c, 0.5), 0.35)
    for _ in range(420):
        k = rnd.random() ** 0.7
        y = hz + 8 + k * (shore - hz - 30)
        x = rnd.uniform(X0, X1)
        ln = 30 + 140 * k
        if WATER and k > 0.2:    # 🌊 moving water: only the far, still strokes are painted - the waves move (water.py)
            continue
        lay.line(catmull([(x, y), (x + ln * 0.5, y - 4 - 8 * k), (x + ln, y)], False, 4), rgba(wc, int(90 + 110 * k)), 1.5 + 3 * k)
    p.put(lay, blur=0.6)
    if WATER:
        p.water_here(hz, shore + 40, hz, wc, shade(near_c, 0.82))
    # a ship far away on the horizon, a country boat nearer
    lay = p.layer()
    p.ship(lay, 1100, hz + 12, 0.14, seed)
    p.boat_small(lay, -1250, -430, 0.42)
    p.put(lay, blur=1.0)
    # sandy shore (in front of the water) with foam at the water's edge
    p.ground((214, 192, 142) if d else p.dim((200, 180, 136), 0.45), horizon=shore)
    lay = p.layer()
    wet = p.dim((176, 156, 112), 0.45) if not d else (180, 160, 116)
    lay.poly(catmull([(X0, shore - 4), (-1400, shore + 18), (-200, shore + 6), (900, shore + 26), (X1, shore + 8), (X1, shore + 60),
                      (X0, shore + 60)], False, 6), wet, None, 0)
    foam = (250, 250, 246, 220) if d else (180, 190, 200, 180)
    pts = [(x, shore + 6 * math.sin(x / 140.0) + 4) for x in range(int(X0), int(X1) + 40, 40)]
    lay.line(pts, foam, 9)
    pts = [(x, shore - 30 + 8 * math.sin(x / 110.0 + 1.0)) for x in range(int(X0), int(X1) + 40, 40)]
    lay.line(pts, (foam[0], foam[1], foam[2], 140), 5)
    rock = p.dim((120, 116, 108))
    for (x, y, r) in ((-2100, -60, 1.0), (-1850, -20, 0.6), (2150, 20, 1.1)):
        lay.poly(catmull([(x - 160 * r, y), (x - 120 * r, y - 120 * r), (x, y - 170 * r), (x + 130 * r, y - 110 * r), (x + 170 * r, y)], True, 6),
                 rock, INK, 2.0)
    for _ in range(18):
        x, y = rnd.uniform(X0, X1), rnd.uniform(shore + 80, Y1 - 50)
        lay.ellipse(x, y, rnd.uniform(8, 16), rnd.uniform(4, 7), light(p.dim((214, 192, 142)), 0.3), INK, 0.8)
    p.put(lay, blur=0.8)
    lay2 = p.layer()
    p.palm(lay2, 2350, 0, 1.0, seed + 1)
    p.put(lay2, blur=1.0)


def bg_city(p, seed):
    """a city street: tall buildings with windows, a road with parked cars, street lights, the footpath in front"""
    p.sky(-560)
    rnd = _rng(seed)
    # far skyline silhouettes in the haze
    lay = p.layer()
    x = X0
    far = p.haze(p.dim((150, 156, 170)), 0.55)
    while x < X1:
        w = rnd.uniform(260, 520)
        h = rnd.uniform(700, 1600)
        lay.poly([(x, -560), (x + w, -560), (x + w, -560 - h), (x, -560 - h)], far, None, 0)
        if p.time != "day":
            for _ in range(int(w * h / 40000)):
                wx, wy = rnd.uniform(x + 20, x + w - 20), rnd.uniform(-560 - h + 30, -600)
                lay.poly([(wx, wy), (wx + 18, wy), (wx + 18, wy + 24), (wx, wy + 24)], (240, 200, 120), None, 0)
        x += w + rnd.uniform(-60, 40)
    p.put(lay, blur=5)
    # the street's buildings
    lay = p.layer()
    x = X0 - 100
    i = 0
    while x < X1 + 100:
        w = rnd.uniform(520, 760)
        p.building(lay, x + w / 2, -540, 1.0, seed + 100 + i, floors=rnd.randint(4, 8), width=w)
        x += w + rnd.uniform(10, 50)
        i += 1
    p.put(lay, blur=1.6)
    # far footpath, road, parked cars, near kerb + footpath where the characters stand
    lay = p.layer()
    lay.poly([(X0, -545), (X1, -545), (X1, -500), (X0, -500)], p.dim((176, 172, 164)), INK, 1.2)
    asphalt = p.dim((78, 80, 88), 0.6)
    lay.poly([(X0, -500), (X1, -500), (X1, -250), (X0, -250)], asphalt, None, 0)
    for xx in range(int(X0), int(X1), 340):
        lay.poly([(xx, -382), (xx + 170, -382), (xx + 178, -370), (xx + 8, -370)], p.dim((236, 232, 214)), None, 0)
    for k in range(80):
        xx, yy = rnd.uniform(X0, X1), rnd.uniform(-495, -255)
        lay.line([(xx, yy), (xx + rnd.uniform(20, 80), yy)], rgba(shade(asphalt, 0.85), 110), 2)
    p.put(lay, blur=0.8)
    lay = p.layer()
    for k, cx in enumerate((-2000, -1150, 300, 1700)):
        p.car(lay, cx, -470, 0.62, seed=seed + k, facing=1 if k % 2 else -1)
    p.put(lay, blur=1.2)
    lay = p.layer()
    pave = p.dim((196, 188, 176), 0.5)
    lay.poly([(X0, -250), (X1, -250), (X1, -222), (X0, -222)], p.dim((150, 146, 140)), INK, 1.4)        # kerb stone
    lay.poly([(X0, -222), (X1, -222), (X1, Y1), (X0, Y1)], pave, None, 0)
    y = -222
    row = 0
    while y < Y1:
        hgt = 40 + (y + 222) * 0.22
        lay.line([(X0, y), (X1, y)], rgba(shade(pave, 0.8)), 1.6)
        off = (row % 2) * 0.5
        step = 160 + (y + 222) * 0.5
        xx = X0 + off * step
        while xx < X1:
            lay.line([(xx, y), (xx, y + hgt)], rgba(shade(pave, 0.8)), 1.4)
            xx += step
        y += hgt
        row += 1
    p.put(lay, blur=0.6)
    lay = p.layer()
    for x in (-1500, 1500):
        p.streetlight(lay, x, -232, 1.0, facing=1 if x < 0 else -1)
    # a small tea stall / signboard feel: a bin and a bench far left
    draw_prop(p, lay, "bench", -2250, -230, 0.6, seed)
    p.put(lay, blur=1.0)


def bg_road(p, seed):
    """a country road going straight into the distance between fields and rows of trees"""
    hz = -560
    _outdoor(p, seed, hz)
    rnd = _rng(seed)
    vx = 150.0

    def half(y):
        return 18 + 760 * (y - hz) / (0 - hz)

    # fields on both sides: crop rows running towards the vanishing point
    lay = p.layer()
    crop = p.dim((120, 160, 70), 0.38) if p.time != "evening" else (96, 104, 56)
    lay.poly([(X0, hz + 4), (X1, hz + 4), (X1, Y1), (X0, Y1)], crop, None, 0)
    for k in range(-26, 27):
        ex = vx + k * 260
        lay.line([(vx + k * 4, hz + 6), (vx + (ex - vx) * 3.0, Y1 + 600)], rgba(shade(crop, 0.82), 160), 3)
    for _ in range(700):
        y = hz + 10 + (rnd.random() ** 1.6) * (Y1 - hz)
        k = (y - hz) / (0 - hz)
        x = rnd.uniform(X0, X1)
        if abs(x - vx) < half(y) + 40:
            continue
        lay.brush([(x, y), (x + rnd.uniform(-6, 6) * k, y - (14 + 50 * k))], 2 + 5 * k, 0.5, color=shade(crop, rnd.uniform(0.75, 1.15)))
    p.put(lay, blur=0.6)
    # the road (dusty asphalt) with grassy shoulders and a dashed centre line
    lay = p.layer()
    road = p.dim((128, 124, 118), 0.42)
    edge = p.dim((176, 150, 108), 0.5)
    lay.poly([(vx - 12, hz + 2), (vx + 12, hz + 2), (vx + half(Y1) * 1.18, Y1), (vx - half(Y1) * 1.18, Y1)], edge, None, 0)
    lay.poly([(vx - 9, hz + 2), (vx + 9, hz + 2), (vx + half(Y1), Y1), (vx - half(Y1), Y1)], road, None, 0)
    for sgn in (-1, 1):
        lay.line([(vx + sgn * 9, hz + 2), (vx + sgn * half(Y1), Y1)], rgba(p.dim((220, 214, 196)), 200), 5)
    y = hz + 6
    while y < Y1:
        k = (y - hz) / (0 - hz)
        dl = 14 + 110 * k
        lay.poly([(vx - 1 - 4 * k, y), (vx + 1 + 4 * k, y), (vx + 1 + 4 * k, y + dl), (vx - 1 - 4 * k, y + dl)], p.dim((240, 236, 214)), None, 0)
        y += dl * 2.1
    for _ in range(140):
        y = hz + 10 + rnd.random() * (Y1 - hz)
        x = vx + rnd.uniform(-1, 1) * half(y) * 0.95
        k = (y - hz) / (0 - hz)
        lay.line([(x, y), (x + 20 + 40 * k, y)], rgba(shade(road, 0.82), 120), 1 + 2 * k)
    p.put(lay, blur=0.5)
    # trees lining the road, getting smaller with distance
    lay = p.layer()
    for i, k in enumerate((0.08, 0.13, 0.2, 0.3, 0.45, 0.65)):
        y = hz + (0 - hz) * k
        for sgn in (-1, 1):
            x = vx + sgn * (half(y) + 260 * k + 60)
            if abs(x) > X1 - 50:
                continue
            p.tree(lay, x, y, 0.15 + 0.95 * k, seed + i * 2 + (sgn > 0), true_size=False)   # (the road's perspective row)
    p.put(lay, blur=1.4)
    # (the haze lies along the horizon BEHIND the two near trees - painted after them it ran across their trunks as a
    # see-through band, 2026-11-29)
    p.fog(hz + 10, 120, 60 if p.time == "day" else 80)
    lay = p.layer()
    p.palm(lay, -2200, 40, 1.0, seed + 9)
    p.tree(lay, 2250, 60, 1.05, seed + 10)
    p.put(lay, blur=1.0)


def _interior(p, seed, wall=None, floor=None):
    """mud-wall room like the reference (warm, dark, textured, with a lantern)"""
    # (at night a darker, greyer earth: the reference's rooms at night are dim and grimy, not warm brown)
    # (2026-11-29: the day room was a strong orange-brown from wall to floor - a paler, greyer clay)
    wall = wall or ((190, 164, 132) if p.time == "day" else (88, 76, 64))
    floor = floor or shade(wall, 0.7)
    c = p.c
    c.img.paste(Image.new("RGBA", c.img.size, rgba(wall)))
    p.wall = -60
    lay = p.layer()
    # floor
    lay.poly([(X0, -60), (X1, -60), (X1, Y1), (X0, Y1)], floor, None, 0)
    lay.line([(X0, -60), (X1, -60)], rgba(shade(wall, 0.55)), 6)
    p.put(lay)
    # fine plaster texture + soft darker corners (like a lamp-lit mud wall)
    w, h = c.img.size
    tex = Image.effect_noise((max(8, w // 40), max(8, h // 40)), 40).resize((w, h), Image.BICUBIC)
    tex = ImageEnhance.Contrast(tex).enhance(1.2).filter(ImageFilter.GaussianBlur(3))
    dark = Image.new("RGBA", c.img.size, rgba(shade(wall, 0.72)))
    dark.putalpha(tex.point(lambda v: max(0, min(34, (v - 128) * 0.8))))
    c.img.alpha_composite(dark)
    lite = Image.new("RGBA", c.img.size, rgba(light(wall, 0.18)))
    lite.putalpha(tex.point(lambda v: max(0, min(22, (128 - v) * 0.6))))
    c.img.alpha_composite(lite)
    grain = Image.effect_noise((w, h), 18).point(lambda v: max(0, min(18, abs(v - 128) // 3)))
    gl = Image.new("RGBA", c.img.size, rgba(shade(wall, 0.6)))
    gl.putalpha(grain)
    c.img.alpha_composite(gl)
    lay = p.layer()
    for _ in range(14):
        x = p.rnd.uniform(X0, X1)
        lay.poly([(x, -2600), (x + p.rnd.uniform(40, 140), -2600), (x + p.rnd.uniform(20, 120), -60), (x - 30, -60)],
                 rgba(shade(wall, 0.8), 70), None, 0)
    p.put(lay, blur=30)
    # a worn wall like the reference's rooms: damp stains and patches where the plaster has fallen off and the
    # bricks show
    lay = p.layer()
    rnd = _rng(seed + 404)
    for _ in range(6):
        x, y = rnd.uniform(X0 + 300, X1 - 300), rnd.uniform(-2200, -500)
        lay.ellipse(x, y, rnd.uniform(180, 420), rnd.uniform(120, 300), rgba(shade(wall, 0.84), 70), None, 0)
    p.put(lay, blur=40)
    brick = shade(mix(wall, (150, 70, 50), 0.32), 0.92)
    for k in range(2):
        # small patches, high on the wall and away from the middle (one behind the heads drew the eye away)
        bx = (-1) ** k * rnd.uniform(950, 1900)
        by = rnd.uniform(-1900, -1350)
        bw, bh = rnd.uniform(150, 240), rnd.uniform(100, 160)
        patch = catmull([(bx - bw, by), (bx - bw * 0.4, by - bh), (bx + bw * 0.6, by - bh * 0.8), (bx + bw, by + bh * 0.2),
                         (bx + bw * 0.2, by + bh), (bx - bw * 0.8, by + bh * 0.7)], True, 8)
        lay = p.layer()

        def bricks(l, bx=bx, by=by, bw=bw, bh=bh):
            for row in range(-6, 7):
                yy = by + row * 44
                off = 50 if row % 2 else 0
                for col in range(-6, 7):
                    xx = bx + col * 100 + off
                    l.poly([(xx - 46, yy - 19), (xx + 46, yy - 19), (xx + 46, yy + 19), (xx - 46, yy + 19)],
                           shade(brick, rnd.uniform(0.85, 1.05)), None, 0)
        lay.poly(patch, shade(wall, 0.55), None, 0)
        lay.clipped(patch, bricks)
        lay.line(patch + patch[:1], rgba(light(wall, 0.15)), 4)
        p.put(lay, blur=0.6)
    # lamp-lit at night: the light falls off from the lamp side, the far corners are dark
    if p.time != "day":
        w, h = c.img.size
        g = Image.radial_gradient("L").resize((w, h), Image.BILINEAR)
        dark = Image.new("RGBA", (w, h), (8, 6, 4, 0))
        dark.putalpha(g.point(lambda v: int(max(0, v - 70) * 0.55)))
        c.img.alpha_composite(dark)


def bg_room(p, seed):
    _interior(p, seed)
    lay = p.layer()
    # window with light, shelf, pots, lantern
    lay.poly([(900, -1500), (1400, -1500), (1400, -900), (900, -900)], (50, 36, 24), INK, 2.0)
    win = (150, 190, 220) if p.time == "day" else (30, 40, 70)
    lay.poly([(940, -1460), (1360, -1460), (1360, -940), (940, -940)], win, INK, 1.6)
    for k in range(1, 5):
        lay.line([(940 + k * 84, -1460), (940 + k * 84, -940)], rgba((50, 36, 24)), 10)
    lay.poly([(-1600, -1150), (-900, -1150), (-900, -1110), (-1600, -1110)], (90, 60, 36), INK, 1.6)
    p.pot(lay, -1450, -1150, 0.8)
    p.pot(lay, -1150, -1150, 0.6, (150, 120, 90))
    p.pot(lay, -1900, -60, 1.2)
    p.lamp(lay, 1700, -60, 1.3)
    p.put(lay, blur=1.0)


def bg_school(p, seed):
    _interior(p, seed, wall=(214, 196, 160) if p.time == "day" else (110, 100, 84))
    lay = p.layer()
    lay.poly([(-800, -1600), (800, -1600), (800, -900), (-800, -900)], (60, 40, 28), INK, 2.0)
    lay.poly([(-760, -1560), (760, -1560), (760, -940), (-760, -940)], (40, 70, 52), INK, 1.6)
    for x in (-1800, 1800):
        lay.poly([(x - 300, -300), (x + 300, -300), (x + 300, -260), (x - 300, -260)], (120, 80, 50), INK, 1.6)
        lay.poly([(x - 280, -260), (x + 280, -260), (x + 280, -60), (x - 280, -60)], (100, 66, 40), INK, 1.6)
    p.put(lay, blur=1.0)


def bg_palace(p, seed):
    _interior(p, seed, wall=(226, 206, 170) if p.time == "day" else (100, 88, 70), floor=(150, 60, 60))
    lay = p.layer()
    gold = (220, 180, 80) if p.time == "day" else (110, 90, 40)
    for x in (-1900, -1000, 1000, 1900):
        lay.poly([(x - 90, -60), (x + 90, -60), (x + 90, -2400), (x - 90, -2400)], mix(gold, (255, 255, 255), 0.5), INK, 2.0)
        lay.poly([(x - 120, -2300), (x + 120, -2300), (x + 120, -2200), (x - 120, -2200)], gold, INK, 1.6)
    lay.poly([(-500, -60), (500, -60), (500, -400), (-500, -400)], (140, 30, 40), INK, 2.0)
    lay.poly(catmull([(-300, -400), (-300, -1200), (0, -1400), (300, -1200), (300, -400)], True, 6), gold, INK, 2.0)
    p.put(lay, blur=1.5)


def bg_temple(p, seed):
    _outdoor(p, seed)
    lay = p.layer()
    p.temple(lay, 0, -440, 0.9)
    p.tree(lay, -1500, -420, 0.8, seed, "banyan")
    p.lamp(lay, 600, -300, 1.0, lantern=False)
    p.put(lay, blur=1.5)


def bg_plain(p, seed, color):
    col = hex_rgb(color, (142, 202, 230))
    p.c.img.paste(Image.new("RGBA", p.c.img.size, rgba(col)))
    lay = p.layer()
    lay.poly([(X0, -60), (X1, -60), (X1, Y1), (X0, Y1)], shade(col, 0.85), None, 0)
    p.put(lay, blur=8)
    p.wall = -60


def bg_studio(p, seed):
    bg_plain(p, seed, "#c9b79a")


IMAGE_VIEW, IMAGE_CY = 0.62, -700     # a picture background covers this part of the stage, centred at y = IMAGE_CY


def image_extent():
    """the part of the stage a picture background surely covers (x0, x1, y0, y1) - outside it there is only a blurred
    stretched copy, so the camera and the walkers stay inside"""
    hw, hh = (X1 - X0) * IMAGE_VIEW / 2, (Y1 - Y0) * IMAGE_VIEW / 2
    return -hw, hw, IMAGE_CY - hh, IMAGE_CY + hh


def bg_image(p, path):
    try:
        img = Image.open(path).convert("RGBA")
    except Exception:
        bg_plain(p, 0, "#8ecae6")
        return
    w, h = p.c.img.size
    # cover the area the camera can see (centre of the stage)
    view_w, view_h = int(w * IMAGE_VIEW), int(h * IMAGE_VIEW)
    ia = img.width / img.height
    if ia > view_w / view_h:
        nh = view_h
        nw = int(nh * ia)
    else:
        nw = view_w
        nh = int(nw / ia)
    big = img.resize((nw, nh), Image.LANCZOS)
    ext = big.resize((w, h), Image.BILINEAR).filter(ImageFilter.GaussianBlur(20))
    p.c.img.paste(ext)
    cx = (0 - X0) * p.ppu
    cy = (IMAGE_CY - Y0) * p.ppu
    p.c.img.paste(big, (int(cx - nw / 2), int(cy - nh / 2)))


def _station_lamp(p, lay, x, base, s, pool=False):
    """an old station lamp post (around 1960): a cast-iron post on a block, a cross bar for the lamp man's ladder and
    a four-sided glass lantern under a tin cap; lit at evening / night, a cone of light down to the ground"""
    iron = p.dim((62, 66, 64), 0.7)
    h = 2000 * s
    lay.poly([(x - 40 * s, base), (x + 40 * s, base), (x + 26 * s, base - 150 * s), (x - 26 * s, base - 150 * s)], shade(iron, 0.9), INK, 1.6)
    lay.poly([(x - 15 * s, base - 140 * s), (x + 15 * s, base - 140 * s), (x + 10 * s, base - h), (x - 10 * s, base - h)], iron, INK, 1.6)
    for yy in (base - 150 * s, base - h * 0.5):
        lay.poly([(x - 22 * s, yy), (x + 22 * s, yy), (x + 22 * s, yy - 26 * s), (x - 22 * s, yy - 26 * s)], light(iron, 0.12), INK, 1.2)
    bar = [(x - 90 * s, base - h + 70 * s), (x + 90 * s, base - h + 70 * s)]
    lay.line(bar, INK, 14 * s)
    lay.line(bar, rgba(iron), 8 * s)
    on = p.time in ("evening", "night", "spooky")
    top = base - h
    lay.poly([(x - 34 * s, top), (x + 34 * s, top), (x + 58 * s, top - 170 * s), (x - 58 * s, top - 170 * s)],
             (255, 234, 166) if on else p.dim((208, 216, 212)), INK, 1.6)
    lay.line([(x, top), (x, top - 170 * s)], rgba(iron), 5 * s)
    lay.poly([(x - 76 * s, top - 170 * s), (x + 76 * s, top - 170 * s), (x + 20 * s, top - 250 * s), (x - 20 * s, top - 250 * s)],
             shade(iron, 0.85), INK, 1.6)
    lay.circle(x, top - 264 * s, 14 * s, iron, INK, 1.0)
    if on:
        cone = Image.new("RGBA", lay.img.size, (0, 0, 0, 0))
        cd = ImageDraw.Draw(cone)
        cd.polygon(lay.P([(x - 50 * s, top - 40 * s), (x + 50 * s, top - 40 * s), (x + 520 * s, base + 40 * s), (x - 520 * s, base + 40 * s)]),
                   fill=(255, 220, 150, 36 if p.time != "evening" else 22))
        cone = cone.filter(ImageFilter.GaussianBlur(max(1, 18 * s * p.ppu)))
        lay.img.alpha_composite(cone)
        p.lights.append((x, top - 85 * s, (255, 208, 130), 420 * s))
        if pool:
            p.pools.append((x, 800 * s))


def _station_bench(p, lay, x, base, s):
    """a platform bench: wooden slats for the seat and the back, on two cast-iron ends"""
    wood, iron = p.dim((136, 96, 58), 0.6), p.dim((56, 58, 60), 0.7)
    w, seat, top = 430 * s, base - 280 * s, base - 590 * s
    for ex in (x - w + 46 * s, x + w - 46 * s):
        lay.poly([(ex - 15 * s, base), (ex + 15 * s, base), (ex + 15 * s, top - 14 * s), (ex - 15 * s, top - 14 * s)], iron, INK, 1.4)
    for k in range(3):
        y = top + k * 86 * s
        lay.poly([(x - w, y), (x + w, y), (x + w, y + 60 * s), (x - w, y + 60 * s)], shade(wood, 1.0 - 0.07 * k), INK, 1.2)
    lay.poly([(x - w, seat), (x - w + 20 * s, seat - 56 * s), (x + w - 20 * s, seat - 56 * s), (x + w, seat)], light(wood, 0.16), INK, 1.4)
    lay.poly([(x - w, seat), (x + w, seat), (x + w, seat + 38 * s), (x - w, seat + 38 * s)], wood, INK, 1.4)
    for ex in (x - w + 46 * s, x + w - 46 * s):
        lay.poly([(ex - 15 * s, base), (ex + 15 * s, base), (ex + 15 * s, seat + 38 * s), (ex - 15 * s, seat + 38 * s)], iron, INK, 1.4)
        lay.line([(ex - 34 * s, base), (ex + 34 * s, base)], INK, 10 * s)


def bg_station(p, seed):
    """a small-town railway station around 1960, seen from one platform across the single track: the far platform
    with the low station house (lime-washed walls, a tiled roof, the booking window), the name board (blank - no real
    name), benches, old iron lamp posts and a signal; a picket fence and trees behind (📏 a grown man on the far
    platform is drawn 0.45 of his size - person_height_at(-740) - so the house door there is 560 high)"""
    p.sky(-760)
    p.treeline(-720, 0.5, seed, 460)
    rnd = _rng(seed)
    on = p.time in ("evening", "night", "spooky")
    B, f = -740, 0.45
    lay = p.layer()
    # the picket fence along the back of the far platform, then the platform (stone top, brick face, a pale coping)
    wood = p.dim((126, 106, 82))
    for x in range(X0, X1, 64):
        lay.poly([(x, B), (x + 32, B), (x + 32, B - 190), (x + 16, B - 216), (x, B - 190)], wood, INK, 1.0)
    for y in (B - 60, B - 150):
        lay.line([(X0, y), (X1, y)], rgba(shade(wood, 0.72)), 9)
    far_top, far_edge = p.dim((150, 144, 132)), p.dim((128, 66, 52))
    lay.poly([(X0, B), (X1, B), (X1, -660), (X0, -660)], far_top, None, 0)
    lay.poly([(X0, -660), (X1, -660), (X1, -610), (X0, -610)], far_edge, INK, 1.4)
    for x in range(X0, X1, 90):
        lay.line([(x, -658), (x, -612)], rgba(shade(far_edge, 0.7), 150), 2)
    lay.poly([(X0, -672), (X1, -672), (X1, -656), (X0, -656)], p.dim((206, 200, 184)), INK, 1.0)
    p.put(lay, blur=1.0)
    # the station house
    lay = p.layer()
    hx0, hx1, wt = -2000, -220, B - 700
    wallc, dado, frame = p.dim((224, 210, 180)), p.dim((150, 88, 62)), p.dim((84, 60, 40))
    glass = (255, 214, 130) if on else (58, 52, 46)
    _rect(lay, hx0, wt, hx1, B, wallc, 2.0)
    _rect(lay, hx0, B - 160, hx1, B, dado, 1.4)
    lay.poly([(hx0, wt), (hx1, wt), (hx1, wt + 70), (hx0, wt + 70)], rgba(shade(wallc, 0.5), 110), None, 0)     # the eave's shadow
    _rect(lay, hx0 - 34, B - 26, hx1 + 34, B, p.dim((124, 118, 108)), 1.4)                                    # the plinth
    dx, dw, dt = -1080, 150, B - 26 - 560                                                                     # the door
    _rect(lay, dx - dw - 24, dt - 24, dx + dw + 24, B - 26, frame, 1.8)
    door = p.dim((84, 110, 96))
    for sgn in (-1, 1):
        x0, x1 = (dx - dw, dx - 3) if sgn < 0 else (dx + 3, dx + dw)
        _rect(lay, x0, dt, x1, B - 26, door, 1.4)
        for (ya, yb) in ((dt + 40, dt + 250), (dt + 300, B - 70)):
            _rect(lay, x0 + 26, ya, x1 - 26, yb, shade(door, 0.84), 1.0)
    _rect(lay, dx - 200, wt + 96, dx + 200, wt + 172, p.dim((232, 222, 196)), 1.4)                            # a small board over it (blank)
    bx = -1640                                                                                                # the booking window
    arch = [(bx - 120, B - 300), (bx - 120, B - 520)] + [(bx - 120 * math.cos(a), B - 520 - 90 * math.sin(a))
                                                         for a in [k * math.pi / 10 for k in range(1, 10)]] + [(bx + 120, B - 520), (bx + 120, B - 300)]
    lay.poly(arch, glass, INK, 2.0)
    for k in range(1, 5):
        lay.line([(bx - 120 + k * 48, B - 300), (bx - 120 + k * 48, B - 590)], rgba(frame), 6)
    _rect(lay, bx - 150, B - 300, bx + 150, B - 274, frame, 1.4)
    wx = -560                                                                                                 # a barred window, shutters open
    _rect(lay, wx - 130, B - 560, wx + 130, B - 270, glass, 2.0)
    for k in range(1, 5):
        lay.line([(wx - 130 + k * 52, B - 560), (wx - 130 + k * 52, B - 270)], rgba(frame), 6)
    for sgn in (-1, 1):
        _rect(lay, wx + sgn * 136, B - 566, wx + sgn * 216, B - 264, door, 1.4)
    if on:
        p.lights.append((bx, B - 440, (255, 200, 120), 220))
        p.lights.append((wx, B - 420, (255, 200, 120), 220))
    # its roof of country tiles
    tile = p.dim((172, 90, 60))
    ey, ry = wt + 26, wt - 320
    ex0, ex1, rx0, rx1 = hx0 - 110, hx1 + 110, hx0 + 130, hx1 - 130
    lay.poly([(ex0, ey), (ex1, ey), (rx1, ry), (rx0, ry)], tile, INK, 2.0)
    rows = 8
    for r in range(rows):
        k0, k1 = r / rows, (r + 1) / rows
        ya, yb = ey + (ry - ey) * k0, ey + (ry - ey) * k1
        xa0, xa1 = ex0 + (rx0 - ex0) * k0, ex1 + (rx1 - ex1) * k0
        xb0, xb1 = ex0 + (rx0 - ex0) * k1, ex1 + (rx1 - ex1) * k1
        if r:
            lay.line([(xa0, ya), (xa1, ya)], rgba(shade(tile, 0.62)), 5)
        n = 34
        for j in range(n + 1):
            t = (j + (0.5 if r % 2 else 0.0)) / n
            if t <= 1.0:
                lay.line([(xa0 + (xa1 - xa0) * t, ya), (xb0 + (xb1 - xb0) * t, yb)], rgba(shade(tile, 0.74), 190), 3)
    lay.line([(rx0 - 10, ry), (rx1 + 10, ry)], INK, 26)
    lay.line([(rx0 - 10, ry), (rx1 + 10, ry)], rgba(light(tile, 0.14)), 16)
    lay.line([(ex0, ey), (ex1, ey)], INK, 16)
    lay.line([(ex0, ey), (ex1, ey)], rgba(shade(tile, 0.8)), 9)
    # the name board on two posts (blank: no real station's name), and a signal at the far end of the platform
    for px in (680, 1300):
        _rect(lay, px - 16, B - 560, px + 16, B + 14, p.dim((70, 66, 60)), 1.4)
    _rect(lay, 600, B - 590, 1380, B - 330, p.dim((232, 208, 112)), 2.2)
    _rect(lay, 628, B - 562, 1352, B - 358, p.dim((240, 220, 136)), 1.2)
    sx = 2230
    _rect(lay, sx - 15, B - 1240, sx + 15, B + 14, p.dim((214, 210, 200)), 1.4)
    _rect(lay, sx - 15, B - 220, sx + 15, B + 14, p.dim((48, 48, 50)), 1.4)
    lay.poly([(sx - 14, B - 1190), (sx - 300, B - 1150), (sx - 300, B - 1080), (sx - 14, B - 1120)], p.dim((176, 52, 44)), INK, 1.6)
    lay.poly([(sx - 216, B - 1162), (sx - 252, B - 1157), (sx - 252, B - 1087), (sx - 216, B - 1092)], p.dim((232, 228, 216)), None, 0)
    lay.circle(sx + 34, B - 1150, 24, (220, 60, 50) if on else p.dim((120, 40, 36)), INK, 1.2)
    lay.circle(sx, B - 1250, 18, p.dim((48, 48, 50)), INK, 1.0)
    p.put(lay, blur=1.0)
    lay = p.layer()
    for x in (130, 1840):
        _station_bench(p, lay, x, B + 28, f)
    for x in (-2330, -40, 1560):
        _station_lamp(p, lay, x, B + 40, f)
    p.put(lay, blur=0.6)
    # the track: a gravel bed, wooden sleepers and the two rails
    lay = p.layer()
    bed = p.dim((98, 92, 86))
    lay.poly([(X0, -610), (X1, -610), (X1, -200), (X0, -200)], bed, None, 0)
    for _ in range(1800):
        x, y = rnd.uniform(X0, X1), rnd.uniform(-605, -205)
        c = shade(bed, rnd.uniform(0.6, 1.0)) if rnd.random() < 0.6 else light(bed, 0.2)
        lay.d.ellipse(p.box(x, y, rnd.uniform(3, 7)), fill=rgba(c, 200))
    sleeper = p.dim((96, 74, 56))
    y0, y1 = -530, -270
    for x in range(X0, X1, 170):
        lay.poly([(x, y0), (x + 66, y0), (x + 74, y1), (x, y1)], shade(sleeper, rnd.uniform(0.88, 1.06)), INK, 1.0)
    steel = p.dim((190, 190, 198), 0.75)
    for y, th in ((y0 + 34, 12), (y1 - 36, 17)):
        lay.poly([(X0, y - th), (X1, y - th), (X1, y + th), (X0, y + th)], shade(steel, 0.55), INK, 1.2)
        lay.line([(X0, y - th + 2), (X1, y - th + 2)], rgba(light(steel, 0.45)), 7)
    p.put(lay, blur=0.6)
    # the near platform, where the characters stand: stone flags, a pale stone coping along the edge
    lay = p.layer()
    plat = p.dim((152, 146, 136))
    lay.poly([(X0, -200), (X1, -200), (X1, Y1), (X0, Y1)], plat, None, 0)
    lay.poly([(X0, -200), (X1, -200), (X1, -166), (X0, -166)], p.dim((208, 202, 186)), INK, 1.0)
    for k in range(1, 7):
        y = -166 + k * 130
        lay.line([(X0, y), (X1, y)], rgba(shade(plat, 0.82), 160), 3)
    for x in range(X0, X1, 260):
        lay.line([(x, -166), (x - 60, Y1)], rgba(shade(plat, 0.86), 120), 2)
    p.put(lay)
    p.fog(-680, 220, 55)
    # on the near platform, beside where the people stand: a lamp post and a bench at their real size
    lay = p.layer()
    _station_lamp(p, lay, -1720, -140, 0.9, pool=True)
    _station_bench(p, lay, 1580, -110, 0.8)
    p.put(lay, blur=0.6)


def _hang_lantern(p, lay, x, y, drop, s):
    """a hurricane lantern hanging on a wire from (x, y): tin tank, glass chimney in a wire guard, a cap and a
    carrying handle; alight when it is not day"""
    tin = p.dim((98, 104, 100), 0.7)
    lit = p.time != "day"
    t = y + drop                                    # the top of the lantern's cap
    lay.line([(x, y), (x, t - 40 * s)], INK, 5 * s)
    lay.line(catmull([(x - 62 * s, t + 70 * s), (x - 70 * s, t - 10 * s), (x, t - 44 * s), (x + 70 * s, t - 10 * s), (x + 62 * s, t + 70 * s)], False, 6),
             INK, 6 * s)
    lay.poly([(x - 34 * s, t + 34 * s), (x + 34 * s, t + 34 * s), (x + 22 * s, t), (x - 22 * s, t)], tin, INK, 1.4)
    lay.poly(catmull([(x - 30 * s, t + 36 * s), (x - 52 * s, t + 96 * s), (x - 34 * s, t + 150 * s), (x + 34 * s, t + 150 * s),
                      (x + 52 * s, t + 96 * s), (x + 30 * s, t + 36 * s)], True, 5), (255, 222, 140) if lit else p.dim((206, 214, 208)), INK, 1.4)
    if lit:
        lay.ellipse(x, t + 104 * s, 13 * s, 28 * s, (255, 250, 214), None, 0)
    for sgn in (-1, 1):
        lay.line([(x + sgn * 62 * s, t + 40 * s), (x + sgn * 62 * s, t + 156 * s)], INK, 4 * s)
    lay.poly([(x - 66 * s, t + 150 * s), (x + 66 * s, t + 150 * s), (x + 74 * s, t + 214 * s), (x - 74 * s, t + 214 * s)], tin, INK, 1.4)
    if lit:
        p.lights.append((x, t + 100 * s, (255, 200, 110), 620 * s))


def _lamp_lit_corners(p):
    """an inside place by lamp light: the light falls off towards the corners (as in _interior)"""
    if p.time == "day":
        return
    w, h = p.c.img.size
    g = Image.radial_gradient("L").resize((w, h), Image.BILINEAR)
    dark = Image.new("RGBA", (w, h), (8, 6, 4, 0))
    dark.putalpha(g.point(lambda v: int(max(0, v - 70) * 0.55)))
    p.c.img.alpha_composite(dark)


def bg_eatinghouse(p, seed):
    """a village eating house / small "rice hotel" around 1960, inside: a wall of upright planks, shelves of brass
    pots, plates and tumblers over the wooden counter, pans and ladles on nails, a table with its bench, the open
    doorway (as tall as a grown man and more) and a hurricane lantern hanging from the roof beam"""
    def c(col):
        return p.dim(col, 0.5)
    rnd = _rng(seed * 7 + 2)
    wall, floor = c((160, 132, 102)), c((136, 120, 100))
    p.c.img.paste(Image.new("RGBA", p.c.img.size, rgba(wall)))
    p.wall = -60
    lay = p.layer()
    x = float(X0)
    while x < X1:
        w = rnd.uniform(150, 215)
        lay.poly([(x, Y0), (x + w, Y0), (x + w, -60), (x, -60)], shade(wall, rnd.uniform(0.86, 1.06)), None, 0)
        for _ in range(3):
            gx, gy = x + rnd.uniform(24, w - 24), rnd.uniform(-2300, -500)
            lay.line([(gx, gy), (gx + rnd.uniform(-8, 8), gy + rnd.uniform(180, 460))], rgba(shade(wall, 0.72), 120), 2.5)
        lay.line([(x, Y0), (x, -60)], rgba(shade(wall, 0.5)), 5)
        for ny in (-1730, -330):
            lay.circle(x + 24, ny, 7, shade(wall, 0.42), None, 0)
        x += w
    for y in (-1760, -360):                                                    # the battens the planks are nailed to
        _rect(lay, X0, y, X1, y + 56, shade(wall, 0.78), 1.4)
    # the roof: a heavy beam, the dark underside of the thatch and its bamboo rafters above
    lay.poly([(X0, Y0), (X1, Y0), (X1, -2010), (X0, -2010)], shade(wall, 0.4), None, 0)
    for rx in range(X0, X1 + 1, 330):
        lay.line([(rx, -2010), (rx + 150, Y0)], rgba(shade(wall, 0.66)), 22)
    _rect(lay, X0, -2010, X1, -1900, shade(wall, 0.62), 2.0)
    # the beaten-earth floor
    lay.poly([(X0, -60), (X1, -60), (X1, Y1), (X0, Y1)], floor, None, 0)
    for _ in range(500):
        fx, fy = rnd.uniform(X0, X1), rnd.uniform(-50, Y1)
        lay.d.ellipse(p.box(fx, fy, rnd.uniform(6, 22), 0.3), fill=rgba(shade(floor, rnd.uniform(0.84, 1.1)), 120))
    lay.line([(X0, -60), (X1, -60)], rgba(shade(wall, 0.45)), 7)
    p.put(lay, blur=0.5)
    lay = p.layer()
    wood = c((126, 90, 58))
    brass, copper, iron, clay, tin = c((206, 168, 76)), c((178, 104, 64)), c((66, 66, 68)), c((178, 98, 60)), c((186, 188, 182))
    # the open doorway (right): the lane outside
    d0, d1, dt = 1210, 1650, -1340
    _rect(lay, d0 - 44, dt - 44, d1 + 44, -60, shade(wood, 0.8), 2.2)
    if p.time == "day":
        lay.poly([(d0, dt), (d1, dt), (d1, -60), (d0, -60)], (176, 212, 230), INK, 1.6)
        lay.poly([(d0, -420), (d1, -420), (d1, -60), (d0, -60)], (168, 150, 112), None, 0)
        lay.poly(catmull([(d0, -420), (d0, -560), (d0 + 150, -640), (d0 + 300, -560), (d1, -620), (d1, -420)], True, 5), (86, 136, 74), None, 0)
    else:
        sky = (150, 110, 96) if p.time == "evening" else (20, 28, 46)
        lay.poly([(d0, dt), (d1, dt), (d1, -60), (d0, -60)], sky, INK, 1.6)
        lay.poly([(d0, -420), (d1, -420), (d1, -60), (d0, -60)], shade(sky, 0.7), None, 0)
        lay.poly(catmull([(d0, -420), (d0, -560), (d0 + 150, -640), (d0 + 300, -560), (d1, -620), (d1, -420)], True, 5), shade(sky, 0.5), None, 0)
    lay.line([(d0, dt), (d1, dt), (d1, -60)], INK, 5, caps=False)
    lay.line([(d0, dt), (d0, -60)], INK, 5)
    _rect(lay, d0 - 60, -84, d1 + 60, -52, shade(wood, 0.7), 1.6)                # the threshold
    # the shelves (left) and what stands on them
    s0, s1 = -1460, -840

    def handi(hx, y, r, col):
        lay.ellipse(hx, y - r * 0.7, r, r * 0.7, col, INK, 1.4)
        lay.poly([(hx - r * 0.72, y - r * 1.5), (hx + r * 0.72, y - r * 1.5), (hx + r * 0.62, y - r * 1.3), (hx - r * 0.62, y - r * 1.3)],
                 light(col, 0.18), INK, 1.2)
        lay.line([(hx - r * 0.5, y - r * 0.95), (hx - r * 0.72, y - r * 0.6)], rgba(light(col, 0.4)), 5)

    def plate(px, y, r, col):
        lay.circle(px, y - r, r, col, INK, 1.4)
        lay.circle(px, y - r, r * 0.66, light(col, 0.16), INK, 1.0)

    def tumblers(tx, y, n, col):
        for j in range(n):
            yy = y - j * 34
            lay.poly([(tx - 24, yy), (tx + 24, yy), (tx + 32, yy - 74), (tx - 32, yy - 74)], col, INK, 1.2)

    # (📏 the pictures of a room show it from about the knees to just over the heads - y -1290 … -300 - and about 900
    # to each side of the middle: the shelves, the pans, the lantern all hang below -1300, or they are never seen)
    for sy in (-1240, -960):
        for bx in (s0 + 70, s1 - 110):
            lay.poly([(bx - 9, sy + 30), (bx + 9, sy + 30), (bx + 9, sy + 150), (bx - 9, sy + 150)], shade(wood, 0.7), INK, 1.0)
            lay.line([(bx, sy + 150), (bx + 70, sy + 30)], INK, 5)
    plate(s0 + 110, -1240, 96, brass)
    plate(s0 + 290, -1240, 96, tin)
    handi(s0 + 470, -1240, 72, copper)
    handi(s0 + 110, -960, 84, brass)
    plate(s0 + 290, -960, 86, brass)
    plate(s0 + 400, -960, 86, tin)
    tumblers(s0 + 540, -960, 3, brass)
    for sy in (-1240, -960):
        _rect(lay, s0, sy, s1, sy + 32, wood, 1.6)
    # a pan and two ladles hanging on nails
    for k, hx in enumerate((-735, -615, -535)):
        lay.circle(hx, -1290, 9, iron, INK, 1.0)
        if k == 0:
            lay.line([(hx, -1290), (hx, -1160)], INK, 14)
            lay.line([(hx, -1290), (hx, -1160)], rgba(iron), 8)
            lay.circle(hx, -1085, 85, iron, INK, 1.6)
            lay.circle(hx, -1085, 60, light(iron, 0.12), INK, 1.0)
        else:
            lay.line([(hx, -1290), (hx, -1080)], INK, 10)
            lay.line([(hx, -1290), (hx, -1080)], rgba(brass if k == 1 else tin), 5)
            lay.ellipse(hx, -1050, 32, 38, brass if k == 1 else tin, INK, 1.2)
    # the counter under the shelves: the water pitcher, a tumbler, a stack of plates, the big rice pot
    ct, c0, c1 = -620, -1460, -500
    _rect(lay, c0, ct, c1, -60, shade(wood, 0.9), 2.0)
    for k in range(7):
        px = c0 + 16 + k * 134
        _rect(lay, px, ct + 70, px + 112, -100, shade(wood, 0.76), 1.2)
    _rect(lay, c0 - 40, ct - 44, c1 + 40, ct, light(wood, 0.14), 1.8)
    top = ct - 44
    p.pot(lay, -1290, top, 1.25)
    tumblers(-1110, top, 1, brass)
    for j in range(6):
        lay.ellipse(-950, top - 12 - j * 16, 96, 14, brass, INK, 1.2)
    handi(-675, top, 125, tin)
    lay.ellipse(-675, top - 188, 94, 18, light(tin, 0.2), INK, 1.4)                  # its lid
    lay.circle(-675, top - 210, 15, tin, INK, 1.0)
    # a table with its bench (the eaters sit facing the wall), plates and a tumbler on it
    objects.table(p, lay, 560, -60, 1.25)                    # (its top 0.44 of a grown man's height, as a real table)
    lay.ellipse(460, -522, 96, 22, brass, INK, 1.2)
    lay.ellipse(460, -526, 60, 12, c((236, 232, 220)), None, 0)
    lay.ellipse(770, -536, 96, 22, brass, INK, 1.2)
    tumblers(615, -546, 1, brass)
    objects.bench(p, lay, 560, -14, 1.35)
    _hang_lantern(p, lay, 800, -1900, 600, 1.2)
    p.put(lay, blur=0.6)
    _lamp_lit_corners(p)


def bg_boatcabin(p, seed):
    """inside the cabin (chhoi) of a covered country boat, looking along it to the open end: the arched roof of
    woven bamboo mat on bamboo ribs, the plank deck, and through the opening the fore-deck, the river, the far bank
    and the sky (the stars and the moon at night); a hurricane lantern hangs from a rib"""
    def c(col):
        return p.dim(col, 0.5)
    night = p.time in ("night", "spooky")
    rnd = _rng(seed * 3 + 11)
    vx, vy = 0.0, -380.0                        # everything along the boat runs to this point (eye height, in the opening)
    # (📏 a room is shown from about the knees to just over the heads and some 900 to each side: the opening is only
    # as wide and as high as that leaves the mat roof and its ribs in the picture around the people)
    A, FL, TOP, N, FAR = 700.0, -60.0, -1120.0, 64, 5.5

    def out(pt, k):
        return (vx + k * (pt[0] - vx), vy + k * (pt[1] - vy))

    ring = []                                   # the opening: from the right foot over the top to the left foot
    for i in range(N + 1):
        th = math.pi * i / N
        cs = math.cos(th)
        ring.append((A * (1 if cs >= 0 else -1) * abs(cs) ** 0.7, FL - (FL - TOP) * math.sin(th) ** 0.85))

    def arch(k):
        return [out(q, k) for q in ring]

    mat, bam, deck = c((176, 152, 104)), c((150, 124, 70)), c((134, 104, 74))
    p.c.img.paste(Image.new("RGBA", p.c.img.size, rgba(mat)))
    p.wall = -60
    # the woven mat: strips along the boat and across it, light and dark in turn
    lay = p.layer()
    ks = [1.0]
    while ks[-1] < FAR:
        ks.append(ks[-1] * 1.045)
    for j in range(len(ks) - 1):
        a0, a1 = arch(ks[j]), arch(ks[j + 1])
        for i in range(N):
            if (i + j) % 2:
                lay.poly([a0[i], a0[i + 1], a1[i + 1], a1[i]], shade(mat, 0.9), None, 0)
        lay.line(a0, rgba(shade(mat, 0.62), 170), 2.5 * ks[j])
    for i in range(N + 1):
        lay.line([ring[i], out(ring[i], FAR)], rgba(shade(mat, 0.62), 150), 3)
    p.put(lay, blur=0.5)
    # the deck: planks running along the boat
    lay = p.layer()
    lay.poly([(-A, FL), (A, FL), out((A, FL), FAR), out((-A, FL), FAR)], deck, None, 0)
    for j in range(-4, 4):
        xa, xb = j * 175.0, (j + 1) * 175.0
        if j % 2:
            lay.poly([(xa, FL), (xb, FL), out((xb, FL), FAR), out((xa, FL), FAR)], shade(deck, 0.9), None, 0)
        lay.line([(xa, FL), out((xa, FL), FAR)], rgba(shade(deck, 0.5)), 5)
    for k, (xa, xb) in ((1.5, (-700, -175)), (1.9, (0, 525)), (2.5, (-350, 175)), (1.25, (350, 700))):
        lay.line([out((xa, FL), k), out((xb, FL), k)], rgba(shade(deck, 0.5)), 4)
    p.put(lay, blur=0.5)
    # through the open end: the sky, the far bank, the river, the fore-deck running out to the prow
    lay = p.layer()
    sky_t, sky_h = p.sky_top, p.horizon_c
    water = mix(sky_h, sky_t, 0.5) if p.time != "day" else (104, 156, 186)
    if p.time == "evening":
        water = shade(mix(sky_h, sky_t, 0.45), 0.85)
    hz = -430.0

    def view(l):
        for i in range(26):
            ya, yb = TOP - 40 + (hz - TOP + 40) * i / 26, TOP - 40 + (hz - TOP + 40) * (i + 1) / 26 + 4
            l.poly([(-A - 60, ya), (A + 60, ya), (A + 60, yb), (-A - 60, yb)], mix(sky_t, sky_h, i / 25.0), None, 0)
        if night:
            for _ in range(70):
                l.d.ellipse(p.box(rnd.uniform(-A, A), rnd.uniform(TOP, hz - 120), rnd.uniform(3, 7)), fill=(226, 230, 240, rnd.randint(130, 230)))
            if p.time == "night":
                l.circle(0, -880, 130, (200, 208, 224, 16), None, 0)
                l.circle(0, -880, 92, (200, 208, 224, 22), None, 0)
                l.circle(0, -880, 64, (238, 238, 224), None, 0)
        else:
            for (cx, cy, cw) in ((-330, -900, 200), (300, -780, 170)):
                for dx, dy, r in ((-0.5, 0.1, 0.5), (0, -0.12, 0.62), (0.5, 0.1, 0.46)):
                    l.ellipse(cx + dx * cw, cy + dy * cw, r * cw, r * cw * 0.5, mix(sky_h, (255, 255, 255), 0.6), None, 0)
        bank = shade(p.fol, 0.62)
        pts = [(-A - 60, hz + 6)]
        bx = -A - 60
        while bx < A + 60:
            pts.append((bx, hz - rnd.uniform(34, 78)))
            bx += rnd.uniform(50, 110)
        pts.append((A + 60, hz + 6))
        l.poly(pts, bank, None, 0)
        l.poly([(-A - 60, hz), (A + 60, hz), (A + 60, FL + 10), (-A - 60, FL + 10)], water, None, 0)
        for _ in range(90):
            wy = rnd.uniform(hz + 12, FL - 6)
            kk = (wy - hz) / (FL - hz)
            wx, wl = rnd.uniform(-A, A), 30 + 110 * kk
            l.line([(wx, wy), (wx + wl, wy)], rgba(light(water, 0.3), 120), 2 + 4 * kk)
        if p.time == "night":
            for q in range(14):
                wy = hz + 16 + q * (FL - hz - 30) / 14.0
                wl = 24 + q * 7
                l.line([(0 - wl, wy), (0 + wl, wy)], rgba((226, 228, 214), 150), 5)
        # the fore-deck and the prow, the punt pole standing in its ring
        l.poly([(-500, FL + 10), (500, FL + 10), (190, FL - 130), (0, FL - 170), (-190, FL - 130)], shade(deck, 0.86), INK, 1.8)
        for fx in (-330, -165, 0, 165, 330):
            l.line([(fx, FL + 10), (fx * 0.3, FL - 140)], rgba(shade(deck, 0.5)), 3)
        l.poly([(-22, FL - 155), (22, FL - 155), (16, FL - 290), (-16, FL - 290)], shade(deck, 0.7), INK, 1.6)
        l.line([(-470, FL - 40), (-530, TOP - 80)], INK, 22)
        l.line([(-470, FL - 40), (-530, TOP - 80)], rgba(bam), 13)

    lay.clipped(ring, view)
    p.put(lay, blur=0.5)
    # the bamboo ribs arching overhead, the poles tied along them, the frame of the opening and its sill
    lay = p.layer()
    for i in (6, 18, 32, 46, 58):
        lay.brush([ring[i], out(ring[i], FAR)], 30, 165, color=INK)
        lay.brush([ring[i], out(ring[i], FAR)], 20, 116, color=shade(bam, 0.9))
    for k in (4.6, 3.5, 2.7, 2.05, 1.58, 1.25, 1.0):
        a = arch(k)
        lay.line(a, INK, 44 * k)
        lay.line(a, rgba(bam), 32 * k)
        lay.line([out(q, k * 1.006) for q in ring], rgba(light(bam, 0.22), 170), 8 * k)
        for i in range(3, N, 6):
            lay.line([out(ring[i], k * 0.985), out(ring[i], k * 1.015)], rgba(shade(bam, 0.5)), 7 * k)
    _rect(lay, -A - 60, FL - 26, A + 60, FL + 16, shade(deck, 0.72), 1.8)
    p.put(lay, blur=0.5)
    # the boatman's things along the sides, and the lantern
    lay = p.layer()
    lay.ellipse(-630, -40, 105, 54, c((196, 176, 140)), INK, 1.6)                   # a rolled mat / bedding
    lay.ellipse(-720, -40, 24, 52, c((170, 150, 116)), INK, 1.2)
    p.pot(lay, -790, 60, 1.3)
    tx0, tx1 = 640, 900                                                            # a tin trunk
    _rect(lay, tx0, -190, tx1, 40, c((96, 116, 110)), 1.8)
    _rect(lay, tx0 - 8, -214, tx1 + 8, -176, c((112, 132, 126)), 1.6)
    _rect(lay, (tx0 + tx1) / 2 - 22, -180, (tx0 + tx1) / 2 + 22, -130, c((190, 160, 80)), 1.2)
    _hang_lantern(p, lay, -570, -1640, 370, 1.1)
    p.put(lay, blur=0.6)
    _lamp_lit_corners(p)


def bg_abandoned(p, seed):
    """an abandoned house / old hospital room: dark damp concrete, plaster broken off to the bricks, cracks,
    old green doors, a rusty iron bed and a table of bottles"""
    dark = p.time in ("night", "spooky")
    _interior(p, seed, wall=(70, 70, 68) if dark else (120, 118, 110), floor=(54, 52, 50) if dark else (92, 88, 82))
    rnd = _rng(seed + 5)
    # damp stains
    lay = p.layer()
    for _ in range(18):
        x, y = rnd.uniform(X0, X1), rnd.uniform(-2400, -200)
        lay.d.ellipse(p.box(x, y, rnd.uniform(120, 380), rnd.uniform(0.5, 1.6)), fill=rgba(shade(p.wallc, 0.45), 60))
    for _ in range(10):        # dark streaks running down from the ceiling
        x = rnd.uniform(X0, X1)
        lay.d.rectangle(p.box(x, -2000, rnd.uniform(20, 60), 16), fill=(20, 20, 20, 40))
    p.put(lay, blur=18)
    # plaster broken off: bricks show through
    lay = p.layer()
    brick, mortar = ((116, 58, 44) if dark else (150, 78, 58)), ((60, 52, 48) if dark else (100, 90, 82))
    for (bx, by) in ((-1500, -1500), (-300, -900), (700, -1700), (1900, -1100), (-2100, -600)):
        w, h = rnd.uniform(260, 420), rnd.uniform(160, 300)
        outline = catmull([(bx + w * math.cos(a) * rnd.uniform(0.7, 1.1), by + h * math.sin(a) * rnd.uniform(0.7, 1.1))
                           for a in [i * math.pi / 5 for i in range(10)]], True, 4)
        def bricks(c, bx=bx, by=by, w=w, h=h):
            for row in range(int(-h), int(h), 46):
                off = 0 if (row // 46) % 2 == 0 else 60
                for col in range(int(-w) - 120, int(w), 120):
                    x0, y0 = bx + col + off, by + row
                    c.poly([(x0 + 6, y0 + 6), (x0 + 114, y0 + 6), (x0 + 114, y0 + 40), (x0 + 6, y0 + 40)],
                           shade(brick, rnd.uniform(0.75, 1.1)), None, 0)
        lay.poly(outline, mortar, None, 0)
        lay.clipped(outline, bricks)
        lay.line(outline, rgba(shade(p.wallc, 0.5)), 3)
    # cracks
    for _ in range(9):
        x, y = rnd.uniform(X0, X1), rnd.uniform(-2300, -300)
        pts = [(x, y)]
        for _ in range(6):
            x, y = x + rnd.uniform(-60, 60), y + rnd.uniform(40, 110)
            pts.append((x, y))
        lay.line(pts, rgba((18, 18, 18), 200), 3)
    # two old green double doors
    door = (46, 78, 58) if dark else (70, 120, 88)
    for dx in (-900, 1300):
        lay.poly([(dx - 330, -60), (dx + 330, -60), (dx + 330, -1500), (dx - 330, -1500)], shade(door, 0.5), INK, 2.4)
        for side in (-1, 1):
            x0 = dx + (0 if side > 0 else -300)
            lay.poly([(x0, -70), (x0 + 300, -70), (x0 + 300, -1470), (x0, -1470)], door, INK, 1.8)
            for (ya, yb) in ((-1400, -900), (-800, -160)):
                lay.poly([(x0 + 50, yb), (x0 + 250, yb), (x0 + 250, ya), (x0 + 50, ya)], shade(door, 0.82), INK, 1.2)
    p.put(lay, blur=0.6)
    # rusty iron bed (left) and a small table with bottles (right)
    lay = p.layer()
    iron = (196, 196, 188) if not dark else (150, 150, 144)
    bx = -2050
    lay.poly([(bx - 380, -330), (bx + 380, -330), (bx + 380, -250), (bx - 380, -250)], (220, 220, 214) if not dark else (176, 176, 170), INK, 1.6)
    for x in (bx - 380, bx + 380):
        lay.line([(x, -60), (x, -560 if x < bx else -420)], INK, 16)
        lay.line([(x, -60), (x, -560 if x < bx else -420)], rgba(iron), 10)
    for k in range(5):
        x = bx - 380 + 30 + k * 18
        lay.line([(x, -330), (x, -540)], rgba(iron), 5)
    tx = 2050
    wood = (176, 168, 150) if not dark else (128, 120, 106)
    lay.poly([(tx - 260, -440), (tx + 260, -440), (tx + 260, -400), (tx - 260, -400)], wood, INK, 1.6)
    for x in (tx - 230, tx + 230):
        lay.poly([(x - 14, -400), (x + 14, -400), (x + 14, -60), (x - 14, -60)], wood, INK, 1.2)
    lay.poly([(tx - 230, -200), (tx + 230, -200), (tx + 230, -180), (tx - 230, -180)], wood, INK, 1.0)
    for k in range(5):
        x = tx - 170 + k * 80
        h = rnd.uniform(60, 110)
        lay.poly([(x - 18, -440), (x + 18, -440), (x + 18, -440 - h), (x + 7, -455 - h), (x - 7, -455 - h), (x - 18, -440 - h)],
                 (150, 120, 70) if k % 2 else (120, 140, 120), INK, 1.0)
    p.put(lay, blur=0.6)
    p.fog(-60, 160, 45)


# ============================================================================ comic caricature sets (bright, flat, ornate)
def _cc(p, col):
    """a comic set colour: full and bright by day, darker and a little bluer in the evening / at night"""
    if p.time == "day":
        return col
    k = 0.72 if p.time == "evening" else 0.5
    return mix(shade(col, k), (40, 50, 90), 0.15)


def _comic_room_base(p, wall, floor):
    """a clean, flat-painted room (no mud texture): wall, a darker skirting band, a floor"""
    c = p.c
    c.img.paste(Image.new("RGBA", c.img.size, rgba(_cc(p, wall))))
    p.wall = -60
    lay = p.layer()
    lay.poly([(X0, -60), (X1, -60), (X1, Y1), (X0, Y1)], _cc(p, floor), None, 0)
    lay.line([(X0, -60), (X1, -60)], INK, 5)
    p.put(lay)


def _sunburst(lay, p, cx, base, w, h, colors, star):
    """an ornate arch panel filled with rays of alternating colours around a star - the patterned wall behind a
    comic king's throne"""
    arch = catmull([(cx - w, base), (cx - w, base - h * 0.62), (cx - w * 0.72, base - h * 0.9), (cx, base - h),
                    (cx + w * 0.72, base - h * 0.9), (cx + w, base - h * 0.62), (cx + w, base)], False, 10)
    lay.poly(arch, _cc(p, colors[0]), INK, 4)
    inner = [(cx + (x - cx) * 0.86, base + (y - base) * 0.9) for x, y in arch]
    lay.poly(inner, _cc(p, colors[1]), INK, 3)
    oy = base - h * 0.48
    n = 16
    rays = []
    for k in range(n):
        a0 = -math.pi + math.pi * 2 * k / n
        a1 = -math.pi + math.pi * 2 * (k + 0.5) / n
        r = max(w, h) * 1.4
        rays.append([(cx, oy), (cx + r * math.cos(a0), oy + r * math.sin(a0)), (cx + r * math.cos(a1), oy + r * math.sin(a1))])
    lay.clipped(inner, lambda l: [l.poly(t, _cc(p, colors[2 + (i % 2)]), INK, 2) for i, t in enumerate(rays)])
    # the star in the middle: points + a round jewel
    pts = []
    for k in range(16):
        r = star if k % 2 == 0 else star * 0.45
        a = -math.pi / 2 + math.pi * k / 8
        pts.append((cx + r * math.cos(a), oy + r * math.sin(a)))
    lay.poly(pts, _cc(p, (250, 206, 70)), INK, 3)
    lay.circle(cx, oy, star * 0.32, _cc(p, (60, 170, 110)), INK, 3)


def _curtain(lay, p, x, side, top, bottom, width, col, trim):
    """a heavy drape hanging at the side of a stage / throne room, gathered with a gold tie"""
    tie = top + (bottom - top) * 0.55
    inner = x + side * width
    poly = catmull([(x, top), (inner, top), (inner - side * width * 0.55, tie), (inner - side * width * 0.2, bottom),
                    (x, bottom)], True, 8)
    lay.poly(poly, _cc(p, col), INK, 3)
    lay.clipped(poly, lambda l: [l.line(catmull([(x + side * width * f, top), (x + side * width * (f * 0.6), tie),
                                                    (x + side * width * (f * 0.75), bottom)], False, 6),
                                        rgba(_cc(p, shade(col, 0.7))), 6) for f in (0.25, 0.5, 0.75)])
    lay.line(catmull([(inner, top), (inner - side * width * 0.55, tie), (inner - side * width * 0.2, bottom)], False, 8),
             rgba(_cc(p, trim)), 14)
    lay.ellipse(x + side * width * 0.42, tie, 60, 34, _cc(p, trim), INK, 2.5)


def _pillar(lay, p, x, top, base, w, col):
    """a round golden pillar: shaded sides, rings, a capital and a base"""
    body = [(x - w, top), (x + w, top), (x + w, base), (x - w, base)]
    lay.poly(body, _cc(p, col), INK, 3)
    lay.clipped(body, lambda l: (l.poly([(x - w, top), (x - w * 0.45, top), (x - w * 0.45, base), (x - w, base)],
                                        _cc(p, shade(col, 0.78)), None, 0),
                                 l.poly([(x + w * 0.35, top), (x + w * 0.6, top), (x + w * 0.6, base), (x + w * 0.35, base)],
                                        _cc(p, light(col, 0.4)), None, 0)))
    for y in (top + 120, top + 200, base - 260, base - 180):
        lay.poly([(x - w - 6, y - 16), (x + w + 6, y - 16), (x + w + 6, y + 16), (x - w - 6, y + 16)],
                 _cc(p, shade(col, 0.85)), INK, 2.5)
    lay.poly([(x - w * 1.5, top - 80), (x + w * 1.5, top - 80), (x + w * 1.2, top), (x - w * 1.2, top)], _cc(p, col), INK, 3)
    lay.poly([(x - w * 1.4, base - 60), (x + w * 1.4, base - 60), (x + w * 1.5, base), (x - w * 1.5, base)], _cc(p, col), INK, 3)


def bg_palace_comic(p, seed):
    """a bright comic throne room: saffron walls with a patterned frieze, a sunburst arch behind a gold throne,
    gold pillars, purple curtains with gold trim, a red carpet with a gold border on a cream tiled floor"""
    _comic_room_base(p, (238, 176, 96), (236, 214, 168))
    gold = (232, 178, 56)
    lay = p.layer()
    # floor tiles + the red carpet running to the front
    for i, y in enumerate(range(-60, int(Y1), 110)):
        for j, x in enumerate(range(int(X0), int(X1), 220)):
            if (i + j) % 2:
                lay.poly([(x, y), (x + 220, y), (x + 220, y + 110), (x, y + 110)], _cc(p, (222, 196, 146)), None, 0)
    carpet = [(-380, -60), (380, -60), (720, Y1), (-720, Y1)]
    lay.poly(carpet, _cc(p, (196, 34, 46)), INK, 3)
    for sgn in (-1, 1):
        lay.line([(sgn * 330, -60), (sgn * 640, Y1)], rgba(_cc(p, gold)), 26)
    # frieze band near the ceiling: gold with red diamonds
    lay.poly([(X0, -1640), (X1, -1640), (X1, -1520), (X0, -1520)], _cc(p, gold), INK, 3)
    for x in range(int(X0) + 60, int(X1), 160):
        lay.poly([(x, -1580 - 44), (x + 44, -1580), (x, -1580 + 44), (x - 44, -1580)], _cc(p, (190, 40, 50)), INK, 2)
    # the sunburst arch + dais + throne in the middle
    _sunburst(lay, p, 0, -60, 640, 1420, [gold, (244, 128, 52), (60, 160, 100), (236, 92, 52)], 140)
    lay.poly([(-900, -60), (900, -60), (820, -150), (-820, -150)], _cc(p, (176, 44, 56)), INK, 3)
    lay.poly([(-780, -150), (780, -150), (700, -240), (-700, -240)], _cc(p, gold), INK, 3)
    back = catmull([(-330, -240), (-360, -900), (-220, -1200), (0, -1300), (220, -1200), (360, -900), (330, -240)], True, 8)
    lay.poly(back, _cc(p, gold), INK, 4)
    lay.poly([(x * 0.72, -240 + (y + 240) * 0.82) for x, y in back], _cc(p, (196, 34, 46)), INK, 3)
    lay.poly([(-400, -240), (400, -240), (400, -480), (-400, -480)], _cc(p, gold), INK, 3)
    lay.poly([(-360, -480), (360, -480), (340, -560), (-340, -560)], _cc(p, (196, 34, 46)), INK, 3)
    for sgn in (-1, 1):
        lay.circle(sgn * 380, -560, 46, _cc(p, gold), INK, 3)
    # pillars and curtains at the sides
    for x in (-1080, 1080, -2200, 2200):
        _pillar(lay, p, x, -1520, -60, 85, gold)
    for side, x in ((1, -2300), (-1, 2300)):
        _curtain(lay, p, x, side, -1520, -60, 1000, (120, 48, 150), gold)
    # a swag across the top
    lay.poly(catmull([(X0, -1520), (-1300, -1520), (-650, -1380), (0, -1460), (650, -1380), (1300, -1520), (X1, -1520),
                      (X1, -1440), (1300, -1420), (650, -1290), (0, -1370), (-650, -1290), (-1300, -1420), (X0, -1440)],
                     True, 6), _cc(p, (120, 48, 150)), INK, 3)
    # potted plants beside the dais
    for sgn in (-1, 1):
        x = sgn * 820
        lay.poly([(x - 90, -60), (x + 90, -60), (x + 120, -260), (x - 120, -260)], _cc(p, (200, 120, 60)), INK, 3)
        for k in range(5):
            a = -math.pi / 2 + (k - 2) * 0.5
            lay.poly(catmull([(x, -250), (x + math.cos(a) * 120 - 30, -250 + math.sin(a) * 280), (x + math.cos(a) * 200, -250 + math.sin(a) * 330),
                              (x + math.cos(a) * 120 + 30, -250 + math.sin(a) * 280)], True, 5), _cc(p, (60, 150, 70)), INK, 2)
    p.put(lay, blur=0.4)


def bg_room_comic(p, seed):
    """a bright comic room: warm pink walls, a teal dado band with a painted border, an arched wooden door, a window
    with bars, a wall lamp, a plank floor"""
    _comic_room_base(p, (238, 168, 152), (178, 114, 70))
    lay = p.layer()
    for x in range(int(X0), int(X1), 170):
        lay.line([(x, -60), (x + 60, Y1)], rgba(_cc(p, (150, 92, 56))), 5)
    lay.poly([(X0, -560), (X1, -560), (X1, -60), (X0, -60)], _cc(p, (64, 150, 158)), INK, 3)
    lay.poly([(X0, -620), (X1, -620), (X1, -560), (X0, -560)], _cc(p, (246, 206, 90)), INK, 2.5)
    for x in range(int(X0) + 50, int(X1), 120):
        lay.circle(x, -590, 18, _cc(p, (200, 60, 70)), INK, 2)
    # arched wooden door with panels
    door = catmull([(-1250, -60), (-1250, -1050), (-1050, -1280), (-850, -1050), (-850, -60)], False, 8)
    lay.poly(door + [(-850, -60)], _cc(p, (140, 82, 44)), INK, 4)
    for y0, y1 in ((-1000, -640), (-560, -160)):
        for x0 in (-1210, -1040):
            lay.poly([(x0, y0), (x0 + 150, y0), (x0 + 150, y1), (x0, y1)], _cc(p, (118, 66, 34)), INK, 2.5)
    lay.circle(-900, -600, 18, _cc(p, (232, 178, 56)), INK, 2)
    # window: blue sky / night, wooden frame, bars
    lay.poly([(650, -1350), (1250, -1350), (1250, -800), (650, -800)], _cc(p, (140, 82, 44)), INK, 4)
    sky = (120, 200, 246) if p.time == "day" else (30, 44, 96)
    lay.poly([(700, -1300), (1200, -1300), (1200, -850), (700, -850)], sky, INK, 3)
    for k in range(1, 4):
        lay.line([(700 + k * 125, -1300), (700 + k * 125, -850)], rgba(_cc(p, (90, 52, 30))), 12)
    # a wall lamp and a framed picture
    lay.poly([(-150, -1300), (250, -1300), (250, -1000), (-150, -1000)], _cc(p, (232, 178, 56)), INK, 4)
    lay.poly([(-110, -1260), (210, -1260), (210, -1040), (-110, -1040)], _cc(p, (120, 190, 120)), INK, 2.5)
    lay.circle(50, -1150, 60, _cc(p, (246, 206, 90)), INK, 2)
    lay.poly([(-560, -1060), (-440, -1060), (-470, -920), (-530, -920)], _cc(p, (232, 178, 56)), INK, 3)
    lay.ellipse(-500, -1110, 66, 56, (255, 236, 160), INK, 2.5)
    if p.time != "day":
        p.lights.append((-500, -1110, (255, 220, 140), 520))
    p.put(lay, blur=0.4)


# ============================================================================ India around 1960 (drawn here, no photos)
def _awning(p, lay, x, y, w, drop, col, stripes=True):
    """a cloth awning on two bamboo poles: a sagging sheet, striped, with a scalloped front edge"""
    col = p.dim(col)
    top = [(x - w / 2, y), (x + w / 2, y), (x + w / 2 + 40, y + drop), (x - w / 2 - 40, y + drop)]
    lay.poly(top, col, INK, 1.8)
    if stripes:
        n = max(3, int(w / 90))
        for k in range(n):
            if k % 2:
                a, b = k / n, (k + 1) / n
                lay.poly([(x - w / 2 + w * a, y), (x - w / 2 + w * b, y), (x - w / 2 - 40 + (w + 80) * b, y + drop),
                          (x - w / 2 - 40 + (w + 80) * a, y + drop)], light(col, 0.5), None, 0)
        lay.line(top + [top[0]], INK, 1.8)
    n = max(4, int((w + 80) / 60))
    for k in range(n):
        cx = x - w / 2 - 40 + (w + 80) * (k + 0.5) / n
        lay.poly(catmull([(cx - (w + 80) / n / 2, y + drop), (cx, y + drop + 26), (cx + (w + 80) / n / 2, y + drop)], True, 4),
                 col, INK, 1.2)
    for sx in (-1, 1):
        lay.line([(x + sx * (w / 2 + 30), y + drop), (x + sx * (w / 2 + 30), y + drop + 330)], rgba(p.dim((150, 120, 70))), 9)


def _old_house(p, lay, x, base, w, h, rnd, shop=True):
    """a small-town house of the 1950s-60s: lime-washed wall, clay-tile roof, wooden shutters, a verandah with
    posts; below it a shop front under a cloth awning with a blank painted signboard (no lettering)"""
    walls = [(236, 222, 190), (226, 204, 170), (214, 222, 214), (238, 210, 184), (222, 214, 196)]
    wall = p.dim(walls[rnd.randrange(len(walls))])
    roof = p.dim((170, 84, 54))
    wood = p.dim((98, 66, 40))
    x0, x1 = x - w / 2, x + w / 2
    lay.poly([(x0, base), (x1, base), (x1, base - h), (x0, base - h)], wall, INK, 2.0)
    # damp stains and a plinth line: old plaster, not a new building
    lay.poly([(x0, base), (x1, base), (x1, base - 46), (x0, base - 46)], shade(wall, 0.82), None, 0)
    for _ in range(3):
        sx, sy = rnd.uniform(x0 + 30, x1 - 90), rnd.uniform(base - h + 40, base - 140)
        lay.poly(catmull([(sx, sy), (sx + rnd.uniform(40, 90), sy + 8), (sx + rnd.uniform(30, 70), sy + rnd.uniform(50, 110)),
                          (sx - 10, sy + rnd.uniform(30, 80))], True, 5), rgba(shade(wall, 0.86), 150), None, 0)
    # tiled roof with rows of tiles and an overhang
    rh = 150 + rnd.uniform(0, 60)
    lay.poly([(x0 - 40, base - h), (x1 + 40, base - h), (x1 - 30, base - h - rh), (x0 + 30, base - h - rh)], roof, INK, 2.0)
    for k in range(1, 5):
        yy = base - h - rh * k / 5
        lay.line([(x0 - 40 + 70 * k / 5, yy), (x1 + 40 - 70 * k / 5, yy)], rgba(shade(roof, 0.72)), 1.6)
    # upper floor: shuttered windows
    n = max(2, int(w / 240))
    for k in range(n):
        wx = x0 + w * (k + 0.5) / n
        wy = base - h + 70
        lit = p.time != "day" and rnd.random() < 0.5
        lay.poly([(wx - 44, wy), (wx + 44, wy), (wx + 44, wy + 130), (wx - 44, wy + 130)],
                 (240, 190, 100) if lit else shade(wall, 0.45), INK, 1.6)
        for sx in (-1, 1):                                  # the two wooden shutters, open
            lay.poly([(wx + sx * 44, wy), (wx + sx * 84, wy + 8), (wx + sx * 84, wy + 122), (wx + sx * 44, wy + 130)], wood, INK, 1.4)
            for j in range(1, 5):
                lay.line([(wx + sx * 50, wy + j * 26), (wx + sx * 80, wy + j * 26 + 2)], rgba(shade(wood, 0.7)), 1.0)
        if lit:
            p.lights.append((wx, wy + 65, (255, 190, 100), 150))
    # ground floor
    if shop:
        gy = base - min(300, h * 0.46)
        lay.poly([(x0 + 30, base), (x1 - 30, base), (x1 - 30, gy), (x0 + 30, gy)], shade(wall, 0.42), INK, 1.6)   # the open shop
        for k in range(1, 4):                               # shelves with jars / bundles
            yy = gy + (base - gy) * k / 4
            lay.line([(x0 + 40, yy), (x1 - 40, yy)], rgba(wood), 5)
            for j in range(int(w / 70)):
                jx = x0 + 60 + j * 62 + rnd.uniform(-8, 8)
                if jx < x1 - 60:
                    lay.ellipse(jx, yy - 20, 18, 20, p.dim([(196, 150, 70), (150, 70, 50), (90, 120, 90), (210, 200, 170)][j % 4]), INK, 1.0)
        # a painted wooden signboard without letters (so nothing can be mistaken for a real shop's name)
        sb = p.dim([(40, 90, 120), (140, 40, 40), (40, 100, 70), (120, 90, 30)][rnd.randrange(4)])
        lay.poly([(x0 + 50, gy - 74), (x1 - 50, gy - 74), (x1 - 50, gy - 14), (x0 + 50, gy - 14)], sb, INK, 1.8)
        lay.line([(x0 + 80, gy - 44), (x1 - 80, gy - 44)], rgba(light(sb, 0.6)), 8)
        _awning(p, lay, x, gy - 6, w * 0.8, 70, [(196, 60, 50), (60, 110, 150), (200, 150, 50), (80, 130, 90)][rnd.randrange(4)])
    else:
        # a verandah: posts, a low wall, a plank door
        lay.poly([(x0 - 30, base - 250), (x1 + 30, base - 250), (x1 + 10, base - 290), (x0 - 10, base - 290)], roof, INK, 1.8)
        for k in range(4):
            px = x0 + 20 + (w - 40) * k / 3
            lay.line([(px, base - 250), (px, base)], rgba(wood), 14)
        lay.poly([(x - 60, base), (x + 60, base), (x + 60, base - 220), (x - 60, base - 220)], wood, INK, 1.6)
        lay.line([(x, base), (x, base - 220)], rgba(shade(wood, 0.6)), 2)


def _rickshaw(p, lay, x, base, s):
    """a cycle rickshaw standing at the roadside: big spoked wheels, a hooded seat, the cycle in front"""
    dark = p.dim((40, 36, 34))
    red = p.dim((176, 46, 40))
    hood = p.dim((60, 90, 70))
    for wx in (x - 150 * s, x + 30 * s, x + 330 * s):
        r = 96 * s if wx < x + 100 * s else 84 * s
        lay.circle(wx, base - r, r, None, dark, 5 * s)
        for k in range(8):
            a = k * math.pi / 8
            lay.line([(wx - r * math.cos(a), base - r - r * math.sin(a)), (wx + r * math.cos(a), base - r + r * math.sin(a))],
                     rgba(dark, 190), 1.2)
    lay.poly([(x - 230 * s, base - 150 * s), (x + 90 * s, base - 150 * s), (x + 90 * s, base - 250 * s), (x - 230 * s, base - 250 * s)],
             red, INK, 1.8)                                                              # the seat box
    lay.poly(catmull([(x - 240 * s, base - 250 * s), (x - 250 * s, base - 430 * s), (x - 100 * s, base - 480 * s),
                      (x + 60 * s, base - 440 * s), (x + 40 * s, base - 250 * s)], True, 6), hood, INK, 1.8)   # the hood
    lay.line([(x + 90 * s, base - 200 * s), (x + 330 * s, base - 150 * s)], rgba(dark), 7 * s)        # frame to the front wheel
    lay.line([(x + 250 * s, base - 170 * s), (x + 300 * s, base - 330 * s), (x + 250 * s, base - 340 * s)], rgba(dark), 6 * s)  # handlebar
    lay.ellipse(x + 170 * s, base - 250 * s, 34 * s, 12 * s, dark, None, 0)              # saddle
    lay.line([(x + 170 * s, base - 250 * s), (x + 180 * s, base - 185 * s)], rgba(dark), 6 * s)


def bg_oldtown(p, seed):
    """a small Indian town street around 1960: low lime-washed houses with tiled roofs and wooden shutters, open
    shop fronts under cloth awnings, a dirt road, a cycle rickshaw, a hand pump, a lamp on a wooden pole - no cars,
    no tall buildings, no lettering"""
    p.sky(-560)
    rnd = _rng(seed * 7 + 3)
    p.treeline(-530, 0.5, seed + 1, 240)
    lay = p.layer()
    for k, tx in enumerate((-2300, -700, 900, 2200)):
        (p.palm if k % 2 else p.tree)(lay, tx, -520, 0.75, seed + 20 + k)
    p.put(lay, blur=2.4)
    lay = p.layer()
    x = X0 - 60
    i = 0
    while x < X1 + 60:
        w = rnd.uniform(560, 820)
        _old_house(p, lay, x + w / 2, -470, w, rnd.uniform(520, 720), rnd, shop=i % 3 != 2)
        x += w + rnd.uniform(6, 30)
        i += 1
    p.put(lay, blur=1.3)
    # the road: beaten earth with cart ruts, a raised edge where the characters stand
    lay = p.layer()
    earth = p.dim((176, 146, 104))
    lay.poly([(X0, -470), (X1, -470), (X1, Y1), (X0, Y1)], earth, None, 0)
    for k in range(90):
        xx, yy = rnd.uniform(X0, X1), rnd.uniform(-460, Y1 - 10)
        lay.line([(xx, yy), (xx + rnd.uniform(30, 120), yy + rnd.uniform(-3, 3))], rgba(shade(earth, 0.86), 120), 2)
    for ry in (-380, -330):
        lay.line(catmull([(X0, ry), (X0 / 2, ry + 10), (0, ry - 6), (X1 / 2, ry + 8), (X1, ry)], False, 12), rgba(shade(earth, 0.74), 150), 5)
    p.put(lay, blur=0.8)
    lay = p.layer()
    _rickshaw(p, lay, -1750, -300, 0.8)
    # a cast-iron hand pump on a stone slab
    hx = 1650
    lay.poly([(hx - 110, -292), (hx + 130, -292), (hx + 150, -272), (hx - 130, -272)], p.dim((150, 146, 140)), INK, 1.4)
    lay.line([(hx, -292), (hx, -470)], rgba(p.dim((60, 70, 76))), 20)
    lay.line(catmull([(hx, -450), (hx + 70, -470), (hx + 120, -420)], False, 6), rgba(p.dim((60, 70, 76))), 9)       # spout
    lay.line([(hx - 6, -470), (hx - 120, -540)], rgba(p.dim((60, 70, 76))), 9)                                           # handle
    draw_prop(p, lay, "pot", hx + 150, -276, 0.5, seed + 3)
    p.put(lay, blur=1.0)
    lay = p.layer()
    p.pole_lamp(lay, -420, -330, 0.9)
    draw_prop(p, lay, "bench", 2150, -300, 0.6, seed)
    p.put(lay, blur=0.9)


def bg_haat(p, seed):
    """the weekly village market (haat) around 1960: rows of bamboo-and-cloth stalls with baskets, sacks and
    pots on the ground, a bullock cart, a big shade tree, huts behind"""
    _outdoor(p, seed)
    rnd = _rng(seed * 5 + 1)
    p.path(seed, 0, -300, 420, 3000)
    lay = p.layer()
    p.tree(lay, -150, -500, 1.0, seed + 6)
    p.hut(lay, -2000, -420, 0.75, seed + 3)
    p.hut(lay, 2050, -430, 0.7, seed + 4)
    p.put(lay, blur=2.0)
    # the far row of stalls
    lay = p.layer()
    cols = [(196, 60, 50), (220, 170, 60), (70, 120, 160), (90, 140, 90), (200, 110, 60), (230, 222, 200)]
    for k, sx in enumerate((-1700, -1050, 650, 1300, 1900)):
        _awning(p, lay, sx, -690, 420, 60, cols[k % len(cols)], stripes=k % 2 == 0)
        # the goods on a cloth on the ground
        lay.poly([(sx - 210, -400), (sx + 210, -400), (sx + 240, -360), (sx - 240, -360)], p.dim((214, 200, 170)), INK, 1.2)
        for j in range(5):
            gx = sx - 170 + j * 85
            kind = (k + j) % 3
            if kind == 0:
                lay.ellipse(gx, -392, 36, 14, p.dim((150, 110, 60)), INK, 1.2)                     # a flat basket …
                for q in range(5):
                    lay.circle(gx - 20 + q * 10, -404 - (q % 2) * 6, 9, p.dim([(210, 60, 40), (240, 180, 40), (90, 150, 60)][(j + q) % 3]), INK, 0.8)
            elif kind == 1:
                draw_prop(p, lay, "pot", gx, -372, 0.34, seed + k * 7 + j)
            else:
                draw_prop(p, lay, "sack", gx, -372, 0.4, seed + k * 7 + j)
    p.put(lay, blur=1.3)
    lay = p.layer()
    draw_prop(p, lay, "cart", -2250, -250, 0.8, seed + 9)
    if p.time in ("night", "spooky", "evening"):
        p.pole_lamp(lay, 250, -330, 0.85)
    p.put(lay, blur=1.0)
    p.grass(-150, seed, 120)
    near = p.layer()
    draw_prop(p, near, "basket", 1750, 90, 1.0, seed + 12)
    draw_prop(p, near, "sack", -1650, 100, 1.1, seed + 13)
    p.put(near, blur=1.0)


COMIC_BUILDERS = {"palace": bg_palace_comic, "room": bg_room_comic, "school": bg_room_comic}


BUILDERS = {
    "station": bg_station, "abandoned": bg_abandoned, "eatinghouse": bg_eatinghouse, "boatcabin": bg_boatcabin,
    "village": bg_village, "sky": bg_sky, "forest": bg_forest, "jungle": lambda p, s: bg_forest(p, s, True),
    "river": bg_river, "field": bg_field, "mountain": bg_mountain, "beach": bg_beach, "palace": bg_palace,
    "temple": bg_temple, "room": bg_room, "school": bg_school, "night": bg_night, "haunted": bg_haunted, "studio": bg_studio,
    "forestvillage": bg_forestvillage, "sea": bg_sea, "city": bg_city, "road": bg_road,
    "oldtown": bg_oldtown, "haat": bg_haat,
}


# ============================================================================ props
PROP_X = {"left": -1200, "right": 1200, "center": 0, "front": 0, "back": 0, "far": 0, "auto": None}
# ("stage": the ground the characters stand and travel on - a road laid for a cycle or a car, Renderer2D/render2d.py)
PROP_DEPTH = {"stage": (24, 1.0), "front": (260, 1.15), "back": (-300, 0.7), "far": (-470, 0.42), "center": (-200, 0.8), "left": (-120, 0.9),
              "right": (-120, 0.9), "auto": (-150, 0.85)}


AUTO_SLOTS = (-1300, 1300, -700, 700, -1850, 1850)
# 🏠 the places with walls and a floor, and the things that can stand in them (everything else is of the open air)
# (how much bigger than the common object size, and how much further back)
# (📏 2026-11-29: a hut 2.6 / a town house 2.5 times - its roof about twice a person's height, the door their own -
# and a tree 2.4 times; at 1.9 / 1.5 a man beside them was as tall as the roof, the tree's crown at his shoulder)
# (later that day: buildings half as big again - measured, a grown-up was still as tall as the eave of a named house)
BIG_PROPS = {"hut": (2.6, 90), "house": (3.0, 100), "ruin": (2.9, 90), "zamindarbari": (3.0, 160), "bhuterbari": (3.0, 160), "busstop": (1.9, 40), "temple": (3.4, 130), "palace": (3.2, 170), "building": (3.0, 170),
             "tree": (2.4, 40), "banyan": (2.4, 50), "palm": (2.0, 30), "baretree": (2.2, 40), "tent": (1.5, 60), "stall": (1.25, 30),
             "cart": (1.7, 40), "car": (1.8, 40), "boat": (1.7, 20), "ship": (2.2, 120), "train": (1.5, 80), "bridge": (1.8, 60),
             "haystack": (1.4, 40), "gate": (1.5, 50), "cave": (1.6, 70), "well": (1.2, 20)}
WALLED = {"room", "school", "palace", "abandoned", "eatinghouse", "boatcabin"}
# 🚪 the doors of the houses painted into a place: (x of the door, y of its threshold) in stage units - the huts of
# bg_village / bg_forestvillage (Painter.hut(x, base, s): the door is in the middle of the front wall, on the plinth).
# Somebody who comes "from home" walks out of the nearest one (render2d: Actor.door).
DOORS = {
    "village": [(-1200.0, -380.0 - 60 * true_scale("hut", -380, 0.9 * 0.86)), (1200.0, -400.0 - 60 * true_scale("hut", -400, 0.8 * 0.86))],
    "forestvillage": [(-1350.0, -400.0 - 60 * true_scale("hut", -400, 0.9 * 0.86))],
}
INDOOR_PROPS = {"lamp", "pot", "basket", "sweets", "table", "bench", "bed", "ball", "chest", "throne", "pillar", "sack", "bucket",
                "ladder", "drum", "chair", "stove", "books", "cage", "gold", "umbrella", "shelves", "bookshelf", "counter", "hospitalbed", "axe",
                "net", "flowers", "kite", "flag", "bell", "toycart", "hammer", "wood", "wheel", "pencil", "thread"}      # x of the 1st, 2nd … object placed "auto"

IMAGE_PROP_H = 560         # an imported object stands this tall (stage units, before the depth scale) - about a cart


def image_prop_size(img, path, s):
    """(width, height) in stage units of an imported object at depth scale s: as tall as a cart - or, for an asset
    the studio drew itself (🎨 Create an asset), the height that drawing has (a boat is low and long, a flag pole
    tall and thin: its file says so)"""
    import motion as _motion
    own = _motion.height_of(path)
    h_units = (own if own else IMAGE_PROP_H) * s
    w_units = h_units * img.width / max(1, img.height)
    widest = (1900 if own else 1400) * s             # a very wide picture (a wall, a cart train): limit its width
    if w_units > widest:
        w_units = widest
        h_units = w_units * img.height / max(1, img.width)
    return w_units, h_units


def image_prop(p, lay, path, x, base, s):
    """one of your imported objects: its picture stands on the ground at x (bottom centre), as tall as a cart at
    that depth; see-through parts of a PNG stay see-through. A picture that can't be read is left out."""
    try:
        img = Image.open(path).convert("RGBA")
    except Exception:
        return
    w_units, h_units = image_prop_size(img, path, s)
    pw, ph = max(1, int(w_units * p.ppu)), max(1, int(h_units * p.ppu))
    small = img.resize((pw, ph), Image.LANCZOS)
    if p.time != "day":
        # the painted backgrounds are already darker at evening / night: the picture is graded the same way
        r, g, b, a = small.split()
        k = {"evening": (0.95, 0.82, 0.72), "night": (0.57, 0.62, 0.72), "spooky": (0.52, 0.58, 0.62)}.get(p.time, (1, 1, 1))
        small = Image.merge("RGBA", (r.point(lambda v: int(v * k[0])), g.point(lambda v: int(v * k[1])),
                                     b.point(lambda v: int(v * k[2])), a))
    left = int((x - w_units / 2 - X0) * p.ppu)
    top = int((base - h_units - Y0) * p.ppu)
    # soft contact shadow on the ground so it stands there instead of floating
    sh = Image.new("RGBA", lay.img.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).ellipse(p.box(x, base, w_units * 0.45, 0.12), fill=(0, 0, 0, 70))
    lay.img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(max(1, 10 * p.ppu))))
    lay.img.alpha_composite(small, (max(0, left), max(0, top)), (max(0, -left), max(0, -top)))


def draw_prop(p, lay, name, x, base, s, seed):
    if name in ("tree",):
        p.tree(lay, x, base, s, seed)
    elif name == "banyan":
        p.tree(lay, x, base, s * 1.1, seed, "banyan")
    elif name in ("palm",):
        p.palm(lay, x, base, s, seed)
    elif name == "banana":
        stem = (110, 140, 60) if p.time == "day" else (40, 56, 40)
        lay.brush([(x, base), (x, base - 520 * s)], 40 * s, 30 * s, color=stem)
        for k in range(6):
            a = -math.pi / 2 + (k - 2.5) * 0.45
            end = (x + math.cos(a) * 420 * s, base - 520 * s + math.sin(a) * 300 * s + 120 * s)
            lay.brush(bezier((x, base - 500 * s), (x + math.cos(a) * 200 * s, base - 680 * s), end, steps=12), 8 * s, 4 * s, 110 * s,
                      color=shade(p.fol, 1.05 if k % 2 else 0.9))
    elif name == "pine":
        col = shade(p.fol, 0.8)
        for k in range(4):
            yy = base - 200 * s - k * 220 * s
            w = (320 - k * 60) * s
            lay.poly([(x - w, yy), (x + w, yy), (x, yy - 360 * s)], col, INK, 1.8)
        lay.poly([(x - 30 * s, base), (x + 30 * s, base), (x + 30 * s, base - 200 * s), (x - 30 * s, base - 200 * s)], (80, 56, 36), INK, 1.6)
    elif name == "bush":
        p.bush(lay, x, base, s, seed)
    elif name == "flowers":
        for k in range(14):
            fx = x + (k - 7) * 30 * s
            lay.line([(fx, base), (fx, base - 80 * s)], rgba(shade(p.fol, 0.9)), 3 * s)
            lay.circle(fx, base - 86 * s, 16 * s, [(240, 80, 90), (250, 200, 50), (250, 250, 250)][k % 3], INK, 1.0)
    elif name == "rock":
        col = (130, 126, 118) if p.time == "day" else (60, 60, 58)
        lay.poly(catmull([(x - 160 * s, base), (x - 130 * s, base - 120 * s), (x - 20 * s, base - 180 * s), (x + 120 * s, base - 130 * s),
                          (x + 170 * s, base)], True, 6), col, INK, 2.0)
    elif name in ("mountain", "hill"):
        col = p.haze(mix(p.fol, (100, 110, 120), 0.5), 0.3)
        h = 900 if name == "mountain" else 420
        lay.poly(catmull([(x - 900 * s, base), (x - 300 * s, base - h * 0.7 * s), (x, base - h * s), (x + 400 * s, base - h * 0.6 * s),
                          (x + 900 * s, base)], True, 8), col, INK, 2.0)
    elif name == "river":
        # 💧 water in perspective (waterways.py, 2026-11-21): the river crosses the scene - it was a flat oval puddle
        waterways.river_band(p, lay, x, base, s, seed)
    elif name == "pond":
        waterways.pond(p, lay, x, base, s, seed)
    # 🏠 the buildings (houses.py, 2026-11-21): a Bengali mud house, a town house, the king's palace, the zamindar's
    # mansion and the haunted house - each its own model with depth, texture and night lights
    elif name == "hut":
        # (📏 a house the story names is never smaller than a real one beside a person at its depth - TRUE_SIZE)
        houses.village_house(p, lay, x, base, true_scale("hut", base, s), seed)
    elif name == "ruin":
        houses.village_house(p, lay, x, base, true_scale("hut", base, s), seed, ruined=True)
    elif name == "house":
        houses.town_house(p, lay, x, base, s, seed)
    elif name == "palace":
        houses.rajbari(p, lay, x, base, s * 0.5, seed)
    elif name == "busstop":
        vehicles.bus_stop(p, lay, x, base, s, seed)
    elif name == "bicycle":
        vehicles.bicycle(p, lay, x, base, s, seed, facing=-1 if seed % 2 else 1)
    elif name == "zamindarbari":
        houses.zamindar_bari(p, lay, x, base, s * 0.72, seed)
    elif name == "bhuterbari":
        houses.bhuter_bari(p, lay, x, base, s * 0.72, seed)
    elif name == "temple":
        p.temple(lay, x, base, s)
    elif name == "well":
        p.well(lay, x, base, s)
    elif name == "boat":
        objects.boat(p, lay, x, base, s)          # 🛶 a Bengal country boat (Renderer2D/objects.py)
    elif name == "fence":
        col = (130, 96, 60) if p.time == "day" else (60, 46, 34)
        for k in range(12):
            fx = x - 600 * s + k * 110 * s
            lay.poly([(fx - 14 * s, base), (fx + 14 * s, base), (fx + 14 * s, base - 260 * s), (fx - 14 * s, base - 260 * s)], col, INK, 1.4)
        for yy in (150, 220):
            lay.poly([(x - 620 * s, base - yy * s), (x + 620 * s, base - yy * s), (x + 620 * s, base - (yy - 20) * s),
                      (x - 620 * s, base - (yy - 20) * s)], col, INK, 1.2)
    elif name == "cart":
        col = (140, 96, 56) if p.time == "day" else (60, 44, 30)
        lay.poly([(x - 320 * s, base - 260 * s), (x + 320 * s, base - 260 * s), (x + 320 * s, base - 160 * s), (x - 320 * s, base - 160 * s)],
                 col, INK, 2.0)
        for dx in (-160, 160):
            lay.circle(x + dx * s, base - 130 * s, 130 * s, None, INK, 4.0)
            lay.circle(x + dx * s, base - 130 * s, 20 * s, col, INK, 1.4)
    elif name == "haystack":
        col = (214, 180, 96) if p.time == "day" else (90, 76, 44)
        lay.poly(catmull([(x - 260 * s, base), (x - 230 * s, base - 260 * s), (x, base - 440 * s), (x + 230 * s, base - 260 * s),
                          (x + 260 * s, base)], True, 6), col, INK, 2.0)
        for k in range(12):
            lay.line([(x + (k - 6) * 36 * s, base - 20 * s), (x + (k - 6) * 20 * s, base - 380 * s)], rgba(shade(col, 0.75)), 1.5)
    elif name == "cave":
        col = (110, 104, 96) if p.time == "day" else (50, 48, 46)
        lay.poly(catmull([(x - 600 * s, base), (x - 500 * s, base - 600 * s), (x, base - 800 * s), (x + 500 * s, base - 600 * s),
                          (x + 600 * s, base)], True, 8), col, INK, 2.0)
        lay.poly(catmull([(x - 260 * s, base), (x - 200 * s, base - 360 * s), (x, base - 440 * s), (x + 200 * s, base - 360 * s),
                          (x + 260 * s, base)], True, 8), (16, 14, 14), INK, 1.6)
    elif name == "campfire":
        for k in range(5):
            lay.brush([(x - 100 * s + k * 50 * s, base), (x - 60 * s + k * 30 * s, base - 50 * s)], 22 * s, 18 * s, color=(90, 60, 40))
        lay.poly(catmull([(x - 80 * s, base - 30 * s), (x - 30 * s, base - 200 * s), (x, base - 120 * s), (x + 30 * s, base - 240 * s),
                          (x + 80 * s, base - 30 * s)], True, 6), (250, 150, 40), None, 0)
        lay.poly(catmull([(x - 40 * s, base - 30 * s), (x, base - 140 * s), (x + 40 * s, base - 30 * s)], True, 6), (255, 230, 120), None, 0)
        p.lights.append((x, base - 100 * s, (255, 160, 60), 700 * s))
    elif name == "chest":
        lay.poly([(x - 140 * s, base), (x + 140 * s, base), (x + 140 * s, base - 160 * s), (x - 140 * s, base - 160 * s)], (120, 70, 36), INK, 2.0)
        lay.poly(catmull([(x - 140 * s, base - 160 * s), (x, base - 230 * s), (x + 140 * s, base - 160 * s)], True, 6), (140, 84, 44), INK, 2.0)
        lay.poly([(x - 20 * s, base - 150 * s), (x + 20 * s, base - 150 * s), (x + 20 * s, base - 100 * s), (x - 20 * s, base - 100 * s)],
                 (230, 180, 60), INK, 1.2)
    elif name == "throne":
        objects.throne(p, lay, x, base, s)        # 👑 the royal throne (Renderer2D/objects.py)
    elif name == "pillar":
        col = (230, 220, 200) if p.time == "day" else (100, 96, 90)
        lay.poly([(x - 80 * s, base), (x + 80 * s, base), (x + 80 * s, base - 1400 * s), (x - 80 * s, base - 1400 * s)], col, INK, 2.0)
    elif name == "lamp":
        p.lamp(lay, x, base, s * 1.2, lantern=True)
    elif name == "pot":
        p.pot(lay, x, base, s)
    elif name == "basket":
        lay.poly(catmull([(x - 130 * s, base - 120 * s), (x - 100 * s, base), (x + 100 * s, base), (x + 130 * s, base - 120 * s)], True, 4),
                 (170, 120, 60), INK, 1.8)
        for k, colr in enumerate([(220, 40, 40), (250, 200, 40), (90, 170, 40), (240, 120, 30)]):
            lay.circle(x - 75 * s + k * 50 * s, base - 140 * s, 34 * s, colr, INK, 1.2)
    elif name == "sweets":
        lay.ellipse(x, base - 10 * s, 160 * s, 30 * s, (200, 200, 190), INK, 1.6)
        for k in range(6):
            lay.circle(x - 90 * s + (k % 3) * 90 * s, base - 50 * s - (k // 3) * 50 * s, 34 * s, (246, 170, 40), INK, 1.2)
    elif name in ("table", "bench", "bed"):
        # 🪑 with thickness, a drawer, a mattress and pillow (Renderer2D/objects.py); they were thin flat sticks
        {"table": objects.table, "bench": objects.bench, "bed": objects.bed}[name](p, lay, x, base, s)
    elif name == "__old_furniture__":
        col = (130, 84, 50) if p.time == "day" else (66, 44, 30)
        w = {"table": 340, "bench": 420, "bed": 600}[name] * s
        h = {"table": 300, "bench": 180, "bed": 220}[name] * s
        lay.poly([(x - w, base - h), (x + w, base - h), (x + w, base - h + 40 * s), (x - w, base - h + 40 * s)], col, INK, 1.8)
        for dx in (-w + 30 * s, w - 30 * s):
            lay.poly([(x + dx - 16 * s, base), (x + dx + 16 * s, base), (x + dx + 16 * s, base - h), (x + dx - 16 * s, base - h)], col, INK, 1.4)
        if name == "bed":
            lay.poly([(x - w, base - h - 40 * s), (x + w, base - h - 40 * s), (x + w, base - h), (x - w, base - h)], (230, 200, 120), INK, 1.4)
    elif name == "ball":
        lay.circle(x, base - 60 * s, 60 * s, (230, 60, 60), INK, 1.8)
    elif name == "kite":
        lay.poly([(x, base - 1600 * s), (x + 120 * s, base - 1450 * s), (x, base - 1260 * s), (x - 120 * s, base - 1450 * s)], (240, 80, 60), INK, 1.6)
        lay.line(catmull([(x, base - 1260 * s), (x + 200 * s, base - 800 * s), (x - 100 * s, base - 300 * s)], False, 8), INK, 1.2)
    elif name == "rainbow":
        for k, colr in enumerate([(230, 60, 60), (240, 150, 40), (240, 220, 60), (80, 180, 80), (60, 120, 220), (130, 70, 200)]):
            lay.poly(ellipse_pts(x, base, (1600 - k * 50) * s, (1100 - k * 50) * s, 80)[40:], None, rgba(colr, 150), 50 * s)
    elif name == "birds":
        for k in range(7):
            bx, by = x + p.rnd.uniform(-700, 700) * s, base - 1500 * s + p.rnd.uniform(-200, 200) * s
            lay.line(catmull([(bx - 30, by), (bx - 12, by - 14), (bx, by), (bx + 12, by - 14), (bx + 30, by)], False, 4), INK, 3)
    elif name == "sun":
        lay.circle(x, base - 1800 * s, 140 * s, (255, 200, 70), None, 0)
    elif name == "moon":
        lay.circle(x, base - 1800 * s, 110 * s, (240, 240, 220), None, 0)
        p.lights.append((x, base - 1800 * s, (200, 220, 240), 500 * s))
    elif name == "clouds":
        for k in range(4):
            lay.ellipse(x + (k - 1.5) * 200 * s, base - 1700 * s, 200 * s, 70 * s, (250, 250, 250) if p.time == "day" else (90, 100, 110),
                        None, 0)
    elif name == "baretree":
        trunk = (46, 40, 36)
        lay.poly(catmull([(x - 60 * s, base), (x - 30 * s, base - 800 * s), (x + 30 * s, base - 800 * s), (x + 70 * s, base)], True, 6),
                 trunk, INK, 2.0)
        rnd = _rng(seed)
        for k in range(7):
            a0 = (x, base - rnd.uniform(450, 800) * s)
            a1 = (x + rnd.uniform(-450, 450) * s, a0[1] - rnd.uniform(150, 420) * s)
            lay.brush([a0, a1], 24 * s, 3 * s, color=trunk)
    elif name == "grave":
        col = (130, 130, 126) if p.time == "day" else (70, 72, 70)
        lay.poly(catmull([(x - 90 * s, base), (x - 90 * s, base - 220 * s), (x, base - 280 * s), (x + 90 * s, base - 220 * s),
                          (x + 90 * s, base)], True, 6), col, INK, 2.0)
    elif name == "fog":
        p.fog(base - 100, 300 * s, 90)
    elif name == "bamboo":
        p.bamboo(lay, x, base, s, seed)
    elif name == "ship":
        # a ship sits on its own patch of water
        water = p.dim((60, 120, 160), 0.45)
        lay.ellipse(x, base - 10 * s, 1250 * s, 70 * s, water, None, 0)
        p.ship(lay, x, base - 20 * s, s * 0.8, seed)
        for k in range(10):
            wx = x + (k - 4.5) * 230 * s
            lay.line(catmull([(wx - 60 * s, base - 4 * s), (wx, base - 16 * s), (wx + 60 * s, base - 4 * s)], False, 4),
                     rgba(light(water, 0.4)), 3 * s)
    elif name == "car":
        p.car(lay, x, base, s * 1.1, seed=seed, facing=-1 if x > 0 else 1)
    elif name == "building":
        p.building(lay, x, base, s * 1.1, seed, floors=5 + seed % 3)
    elif name == "road":
        p.road_strip(lay, base, s)
    elif name == "dirtroad":
        p.road_strip(lay, base, s, dirt=True)
    elif name == "streetlight":
        p.streetlight(lay, x, base, s, facing=-1 if x > 0 else 1)
    elif name in STORY_PROPS:
        STORY_PROPS[name](p, lay, x, base, s, seed)


# ---------------------------------------------------------------------------- ✨ story objects (auto design)
# the things a story names that the studio draws itself: (painter, layer, x, ground y, scale, seed)
def _rect(lay, x0, y0, x1, y1, col, w=1.8):
    lay.poly([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], col, INK, w)


def _wood(p, k=1.0):
    return shade(p.dim((140, 96, 56)), k) if k != 1.0 else p.dim((140, 96, 56))


def _sp_axe(p, lay, x, base, s, seed):
    log = p.dim((126, 88, 54))
    _rect(lay, x - 150 * s, base - 110 * s, x + 150 * s, base, log)
    lay.ellipse(x + 150 * s, base - 55 * s, 26 * s, 55 * s, light(log, 0.3), INK, 1.6)
    for k in range(3):
        lay.ellipse(x + 150 * s, base - 55 * s, (7 + k * 6) * s, (16 + k * 12) * s, None, rgba(shade(log, 0.7)), 1.0)
    lay.brush([(x - 30 * s, base - 100 * s), (x + 120 * s, base - 380 * s)], 28 * s, 22 * s, color=p.dim((160, 116, 66)))
    lay.line([(x - 30 * s, base - 100 * s), (x + 120 * s, base - 380 * s)], INK, 1.2)
    lay.poly([(x - 70 * s, base - 150 * s), (x - 10 * s, base - 190 * s), (x + 30 * s, base - 110 * s), (x - 40 * s, base - 70 * s)],
             p.dim((150, 156, 164)), INK, 1.8)


def _sp_sack(p, lay, x, base, s, seed):
    col = p.dim((196, 170, 118))
    for dx, dy, k in ((-110, 0, 1.0), (110, 0, 0.95), (0, -150, 0.9)):
        cx, cy = x + dx * s, base + dy * s
        lay.poly(catmull([(cx - 90 * s * k, cy), (cx - 110 * s * k, cy - 110 * s * k), (cx - 50 * s * k, cy - 190 * s * k),
                          (cx + 50 * s * k, cy - 190 * s * k), (cx + 110 * s * k, cy - 110 * s * k), (cx + 90 * s * k, cy)], True, 6),
                 col, INK, 1.8)
        lay.poly([(cx - 30 * s * k, cy - 190 * s * k), (cx + 30 * s * k, cy - 190 * s * k), (cx + 44 * s * k, cy - 232 * s * k),
                  (cx - 44 * s * k, cy - 232 * s * k)], shade(col, 0.85), INK, 1.4)
        lay.line([(cx - 34 * s * k, cy - 192 * s * k), (cx + 34 * s * k, cy - 192 * s * k)], rgba((120, 70, 40)), 5 * s)


def _sp_bucket(p, lay, x, base, s, seed):
    col = p.dim((150, 158, 166))
    lay.poly([(x - 60 * s, base), (x + 60 * s, base), (x + 84 * s, base - 150 * s), (x - 84 * s, base - 150 * s)], col, INK, 1.8)
    lay.ellipse(x, base - 150 * s, 84 * s, 18 * s, p.dim((70, 120, 150)), INK, 1.4)
    lay.line(catmull([(x - 84 * s, base - 150 * s), (x, base - 250 * s), (x + 84 * s, base - 150 * s)], False, 8), INK, 3 * s)
    lay.line([(x - 76 * s, base - 100 * s), (x + 76 * s, base - 100 * s)], rgba(shade(col, 0.7)), 2.0)


def _sp_ladder(p, lay, x, base, s, seed):
    col = _wood(p)
    for dx in (-70, 70):
        lay.brush([(x + dx * s - 60 * s, base), (x + dx * s + 60 * s, base - 900 * s)], 22 * s, 18 * s, color=col)
        lay.line([(x + dx * s - 60 * s, base), (x + dx * s + 60 * s, base - 900 * s)], INK, 1.0)
    for k in range(8):
        t = (k + 0.6) / 8.6
        yy, xx = base - 900 * s * t, x - 60 * s + 120 * s * t
        lay.line([(xx - 70 * s, yy), (xx + 70 * s, yy)], rgba(shade(col, 0.8)), 12 * s)


def _sp_drum(p, lay, x, base, s, seed):
    body = p.dim((170, 70, 50))
    lay.poly(catmull([(x - 150 * s, base - 30 * s), (x - 170 * s, base - 110 * s), (x - 150 * s, base - 190 * s), (x + 150 * s, base - 190 * s),
                      (x + 170 * s, base - 110 * s), (x + 150 * s, base - 30 * s)], True, 6), body, INK, 1.8)
    for dx in (-150, 150):
        lay.ellipse(x + dx * s, base - 110 * s, 30 * s, 84 * s, p.dim((236, 220, 180)), INK, 1.6)
    for k in range(6):
        x0 = x - 120 * s + k * 48 * s
        lay.line([(x0, base - 188 * s), (x0 + 24 * s, base - 32 * s)], rgba(p.dim((240, 220, 160))), 4 * s)
    lay.brush([(x - 60 * s, base - 200 * s), (x + 40 * s, base - 300 * s)], 10 * s, 7 * s, color=_wood(p, 0.8))


def _sp_bell(p, lay, x, base, s, seed):
    col = _wood(p)
    for dx in (-150, 150):
        _rect(lay, x + dx * s - 16 * s, base - 620 * s, x + dx * s + 16 * s, base, col, 1.4)
    _rect(lay, x - 190 * s, base - 650 * s, x + 190 * s, base - 610 * s, col, 1.4)
    gold = p.dim((214, 170, 60))
    lay.line([(x, base - 610 * s), (x, base - 540 * s)], INK, 2.0)
    lay.poly(catmull([(x - 40 * s, base - 540 * s), (x - 60 * s, base - 420 * s), (x - 100 * s, base - 340 * s), (x + 100 * s, base - 340 * s),
                      (x + 60 * s, base - 420 * s), (x + 40 * s, base - 540 * s)], True, 6), gold, INK, 1.8)
    lay.circle(x, base - 322 * s, 20 * s, shade(gold, 0.7), INK, 1.2)


def _sp_flag(p, lay, x, base, s, seed):
    lay.brush([(x, base), (x, base - 1150 * s)], 22 * s, 14 * s, color=_wood(p, 0.85))
    col = p.dim([(226, 110, 40), (200, 40, 40), (240, 200, 60)][seed % 3])
    lay.poly(catmull([(x, base - 1140 * s), (x + 190 * s, base - 1090 * s), (x + 400 * s, base - 1040 * s), (x + 200 * s, base - 960 * s),
                      (x, base - 900 * s)], True, 5), col, INK, 1.8)
    lay.circle(x, base - 1160 * s, 20 * s, p.dim((214, 170, 60)), INK, 1.2)


def _sp_tent(p, lay, x, base, s, seed):
    cloth = p.dim((214, 196, 150))
    top = (x, base - 520 * s)
    lay.poly([(x - 480 * s, base), top, (x + 480 * s, base)], cloth, INK, 2.0)
    lay.poly([(x - 110 * s, base), top, (x + 110 * s, base)], shade(cloth, 0.45), INK, 1.6)
    lay.poly([(x - 110 * s, base), top, (x - 20 * s, base)], shade(cloth, 0.82), INK, 1.4)
    for dx in (-620, 620):
        lay.line([(x + dx * 0.72 * s, base - 110 * s), (x + dx * s, base)], INK, 1.4)
        lay.line([(x + dx * s, base), (x + dx * s, base - 40 * s)], rgba(_wood(p, 0.7)), 8 * s)
    lay.brush([top, (x, base - 600 * s)], 12 * s, 8 * s, color=_wood(p, 0.7))


def _sp_bridge(p, lay, x, base, s, seed):
    col = _wood(p)
    deck = catmull([(x - 700 * s, base - 40 * s), (x - 350 * s, base - 150 * s), (x, base - 190 * s), (x + 350 * s, base - 150 * s),
                    (x + 700 * s, base - 40 * s)], False, 8)
    lay.ellipse(x, base + 10 * s, 620 * s, 60 * s, p.dim((70, 130, 160), 0.4), None, 0)
    for (px, py) in deck[::4]:
        lay.line([(px, py), (px, base + 10 * s)], rgba(shade(col, 0.7)), 12 * s)
    lay.brush(deck, 44 * s, 44 * s, color=col)
    lay.line(deck, INK, 1.4)
    rail = [(px, py - 190 * s) for (px, py) in deck]
    for (px, py) in deck[::5]:
        lay.line([(px, py), (px, py - 190 * s)], rgba(shade(col, 0.8)), 9 * s)
    lay.line(rail, rgba(shade(col, 0.85)), 12 * s)


def _sp_chair(p, lay, x, base, s, seed):
    return objects.chair(p, lay, x, base, s)      # 🪑 seat with thickness, slatted back (Renderer2D/objects.py)
    col = _wood(p)
    for dx in (-105, 105):                                                   # back posts, then the front legs
        _rect(lay, x + dx * s - 14 * s, base - 560 * s, x + dx * s + 14 * s, base - 250 * s, shade(col, 0.8), 1.4)
    for yy in (330, 420, 510):
        _rect(lay, x - 105 * s, base - (yy + 30) * s, x + 105 * s, base - yy * s, shade(col, 0.9), 1.2)
    for dx in (-120, 120):
        _rect(lay, x + dx * s - 16 * s, base - 250 * s, x + dx * s + 16 * s, base, col, 1.4)
    _rect(lay, x - 140 * s, base - 280 * s, x + 140 * s, base - 240 * s, shade(col, 1.12), 1.6)


def _sp_stove(p, lay, x, base, s, seed):
    mud = p.dim((150, 104, 70))
    lay.poly(catmull([(x - 170 * s, base), (x - 190 * s, base - 110 * s), (x - 110 * s, base - 190 * s), (x + 110 * s, base - 190 * s),
                      (x + 190 * s, base - 110 * s), (x + 170 * s, base)], True, 6), mud, INK, 1.8)
    lay.poly(catmull([(x - 60 * s, base), (x - 56 * s, base - 80 * s), (x, base - 110 * s), (x + 56 * s, base - 80 * s), (x + 60 * s, base)],
                     True, 6), (30, 20, 16), INK, 1.4)
    lay.poly(catmull([(x - 34 * s, base - 4 * s), (x - 10 * s, base - 80 * s), (x + 8 * s, base - 40 * s), (x + 30 * s, base - 4 * s)],
                     True, 5), (252, 160, 50), None, 0)
    lay.ellipse(x, base - 215 * s, 120 * s, 40 * s, p.dim((60, 58, 60)), INK, 1.6)       # the cooking pot on top
    lay.ellipse(x, base - 240 * s, 96 * s, 16 * s, p.dim((90, 88, 90)), INK, 1.2)
    p.lights.append((x, base - 50 * s, (255, 150, 60), 320 * s))


def _sp_plough(p, lay, x, base, s, seed):
    col = _wood(p)
    lay.brush([(x - 420 * s, base - 210 * s), (x + 250 * s, base - 110 * s)], 26 * s, 30 * s, color=col)      # the long beam
    lay.line([(x - 420 * s, base - 210 * s), (x + 250 * s, base - 110 * s)], INK, 1.0)
    lay.brush([(x + 250 * s, base - 110 * s), (x + 330 * s, base - 420 * s)], 30 * s, 20 * s, color=col)      # the handle
    lay.poly([(x + 200 * s, base - 120 * s), (x + 300 * s, base - 110 * s), (x + 120 * s, base + 10 * s)], p.dim((150, 156, 164)), INK, 1.6)
    _rect(lay, x - 460 * s, base - 240 * s, x - 400 * s, base - 180 * s, shade(col, 0.8), 1.4)               # the yoke end


def _sp_net(p, lay, x, base, s, seed):
    pole = _wood(p, 0.8)
    for dx in (-330, 330):
        lay.brush([(x + dx * s, base), (x + dx * s, base - 560 * s)], 20 * s, 14 * s, color=pole)
    rope = rgba(p.dim((224, 214, 186)), 230)
    rows = 6
    for k in range(rows + 1):
        sag = 70 * s * math.sin(math.pi * 0.5) * (1 - k / (rows + 2))
        yy = base - 540 * s + k * 62 * s
        lay.line(catmull([(x - 330 * s, yy), (x, yy + sag), (x + 330 * s, yy)], False, 8), rope, 4 * s)
    for k in range(12):
        xx = x - 330 * s + k * 60 * s
        lay.line([(xx, base - 540 * s + 30 * s * math.sin(k / 11 * math.pi)), (xx + 20 * s, base - 170 * s + 30 * s * math.sin(k / 11 * math.pi))],
                 rope, 3.5 * s)


def _sp_books(p, lay, x, base, s, seed):
    cols = [(170, 50, 50), (50, 90, 150), (60, 130, 80), (200, 150, 50), (120, 70, 130)]
    yy = base
    for k in range(5):
        w = (150 - (k % 2) * 20) * s
        off = ((k * 37) % 30 - 15) * s
        _rect(lay, x - w + off, yy - 44 * s, x + w + off, yy, p.dim(cols[k % len(cols)]), 1.6)
        _rect(lay, x - w + off + 12 * s, yy - 36 * s, x + w + off, yy - 8 * s, p.dim((240, 232, 210)), 0.8)
        yy -= 44 * s


def _sp_bookshelf(p, lay, x, base, s, seed):
    """📚 a bookcase (2026-11-29, the user's bookshelf reference): a tall wooden case taller than a grown-up, five
    shelves packed with books standing upright - spines of many colours, heights and thicknesses, a band or two
    across each spine - here and there a few books leaning against their neighbours, a small pile lying flat, and
    a gap; a cornice on top and a plinth at the foot. (The "shelves" object is a grocer's rack of jars and tins.)"""
    col = _wood(p)
    w, h = 300 * s, 1240 * s
    rnd = _rng(seed + 11)
    tones = [(150, 46, 38), (44, 84, 140), (52, 118, 78), (196, 150, 56), (112, 66, 126), (176, 96, 44), (70, 60, 52),
             (158, 40, 70), (40, 110, 120), (120, 96, 60)]
    _rect(lay, x - w, base - h, x + w, base, shade(col, 0.5), 2.0)                                    # the dark inside
    n = 5
    gap_y = (h - 70 * s) / n
    for r in range(n):
        y = base - 50 * s - r * gap_y                                                                # this shelf's board
        room = gap_y - 34 * s                                                                        # clear height above it
        gx = x - w + 30 * s
        end = x + w - 30 * s
        while gx < end - 20 * s:
            what = rnd.random()
            c = p.dim(tones[rnd.randrange(len(tones))])
            if what < 0.08 and end - gx > 150 * s:
                # a small pile lying flat
                yy = y
                for j in range(rnd.randint(2, 4)):
                    cc = p.dim(tones[rnd.randrange(len(tones))])
                    bw = rnd.uniform(110, 140) * s
                    _rect(lay, gx, yy - 26 * s, gx + bw, yy, cc, 1.0)
                    lay.line([(gx + bw - 10 * s, yy - 22 * s), (gx + bw - 10 * s, yy - 4 * s)], rgba(p.dim((240, 232, 210))), max(1.0, 5 * s))
                    yy -= 26 * s
                gx += 150 * s
            elif what < 0.16:
                gx += rnd.uniform(40, 90) * s                                                         # an empty place
            elif what < 0.28 and end - gx > 90 * s:
                # a book leaning against the next one
                bh, bt = room * rnd.uniform(0.72, 0.9), rnd.uniform(26, 38) * s
                lean = bh * 0.26
                lay.poly([(gx, y), (gx + bt, y), (gx + bt + lean, y - bh * 0.96), (gx + lean, y - bh * 0.96)], c, INK, 1.0)
                lay.line([(gx + lean * 0.3 + 2 * s, y - bh * 0.28), (gx + bt + lean * 0.3 - 2 * s, y - bh * 0.28)],
                         rgba(light(c, 0.45)), max(1.0, 4 * s))
                gx += bt + lean + 6 * s
            else:
                bh, bt = room * rnd.uniform(0.66, 0.97), rnd.uniform(22, 46) * s
                if gx + bt > end:
                    break
                _rect(lay, gx, y - bh, gx + bt, y, c, 1.0)
                # the bands and the title patch on the spine
                lay.line([(gx + 2 * s, y - bh * 0.84), (gx + bt - 2 * s, y - bh * 0.84)], rgba(light(c, 0.45)), max(1.0, 3.5 * s))
                lay.line([(gx + 2 * s, y - bh * 0.16), (gx + bt - 2 * s, y - bh * 0.16)], rgba(light(c, 0.45)), max(1.0, 3.5 * s))
                if bt > 32 * s and rnd.random() < 0.6:
                    _rect(lay, gx + bt * 0.22, y - bh * 0.66, gx + bt * 0.78, y - bh * 0.4, p.dim((226, 206, 150)), 0.6)
                gx += bt + 1.5 * s
        _rect(lay, x - w, y, x + w, y + 24 * s, col, 1.6)
    for dx in (-w, w):
        _rect(lay, x + dx - 22 * s, base - h, x + dx + 22 * s, base, col, 1.6)                          # the two sides
    _rect(lay, x - w - 36 * s, base - h - 46 * s, x + w + 36 * s, base - h, light(col, 0.12), 1.8)      # the cornice
    _rect(lay, x - w - 26 * s, base - 50 * s, x + w + 26 * s, base, shade(col, 0.85), 1.8)              # the plinth


def _sp_cage(p, lay, x, base, s, seed):
    brass = p.dim((196, 156, 70))
    top = base - 520 * s
    lay.poly(catmull([(x - 130 * s, base - 30 * s), (x - 130 * s, top + 110 * s), (x, top), (x + 130 * s, top + 110 * s), (x + 130 * s, base - 30 * s)],
                     True, 8), rgba(light(brass, 0.5), 70), None, 0)
    for k in range(7):
        xx = x - 130 * s + k * (260 / 6) * s
        lay.line(catmull([(xx, base - 30 * s), (xx, top + 110 * s), (x, top)], False, 8), rgba(shade(brass, 0.62)), 7 * s)
    _rect(lay, x - 140 * s, base - 40 * s, x + 140 * s, base, brass, 1.6)
    lay.circle(x, top - 16 * s, 18 * s, None, INK, 2.0)
    lay.ellipse(x, base - 200 * s, 44 * s, 34 * s, p.dim((90, 170, 70)), INK, 1.4)              # the bird inside
    lay.circle(x + 34 * s, base - 236 * s, 22 * s, p.dim((90, 170, 70)), INK, 1.4)
    lay.poly([(x + 52 * s, base - 240 * s), (x + 80 * s, base - 232 * s), (x + 52 * s, base - 226 * s)], p.dim((220, 60, 50)), INK, 1.0)


def _sp_swing(p, lay, x, base, s, seed):
    col = _wood(p, 0.9)
    for dx in (-330, 330):
        lay.brush([(x + dx * s, base), (x + dx * 0.9 * s, base - 900 * s)], 34 * s, 24 * s, color=col)
    lay.brush([(x - 340 * s, base - 890 * s), (x + 340 * s, base - 890 * s)], 30 * s, 30 * s, color=col)
    for dx in (-110, 110):
        lay.line([(x + dx * s, base - 880 * s), (x + dx * s, base - 230 * s)], rgba(p.dim((200, 180, 130))), 7 * s)
    _rect(lay, x - 150 * s, base - 240 * s, x + 150 * s, base - 205 * s, shade(col, 1.1), 1.6)


def _sp_stall(p, lay, x, base, s, seed):
    col = _wood(p)
    for dx in (-330, 330):
        _rect(lay, x + dx * s - 16 * s, base - 700 * s, x + dx * s + 16 * s, base, col, 1.4)
    _rect(lay, x - 360 * s, base - 300 * s, x + 360 * s, base, shade(col, 0.9), 1.8)                 # the counter
    _rect(lay, x - 380 * s, base - 330 * s, x + 380 * s, base - 290 * s, col, 1.6)
    stripes = [(200, 60, 50), (240, 230, 210)]
    for k in range(8):                                                                               # the striped awning
        x0 = x - 420 * s + k * 105 * s
        lay.poly([(x0, base - 760 * s), (x0 + 105 * s, base - 760 * s), (x0 + 105 * s + 12 * s, base - 620 * s), (x0 + 12 * s, base - 620 * s)],
                 p.dim(stripes[k % 2]), INK, 1.2)
    goods = [(220, 60, 40), (250, 200, 50), (90, 170, 50), (240, 130, 40), (150, 80, 160)]
    for k in range(5):                                                                               # pots / fruit on the counter
        gx = x - 260 * s + k * 130 * s
        if k % 2:
            p.pot(lay, gx, base - 330 * s, s * 0.55)
        else:
            for j in range(3):
                lay.circle(gx - 30 * s + j * 30 * s, base - 356 * s - (j % 2) * 30 * s, 26 * s, p.dim(goods[(k + j) % len(goods)]), INK, 1.0)


def _sp_gate(p, lay, x, base, s, seed):
    stone = p.dim((176, 166, 150))
    for dx in (-330, 330):
        _rect(lay, x + dx * s - 60 * s, base - 760 * s, x + dx * s + 60 * s, base, stone, 2.0)
        lay.poly([(x + dx * s - 84 * s, base - 760 * s), (x + dx * s + 84 * s, base - 760 * s), (x + dx * s, base - 860 * s)], shade(stone, 0.85), INK, 1.6)
    iron = (40, 40, 46) if p.time == "day" else (96, 100, 116)
    for k in range(9):
        xx = x - 250 * s + k * 62.5 * s
        h = 600 + 90 * math.sin(k / 8 * math.pi)
        lay.line([(xx, base - 10 * s), (xx, base - h * s)], rgba(iron), 8 * s)
    for yy in (120, 460):
        lay.line([(x - 270 * s, base - yy * s), (x + 270 * s, base - yy * s)], rgba(iron), 10 * s)


def _sp_gold(p, lay, x, base, s, seed):
    gold = (240, 196, 60) if p.time == "day" else (214, 170, 60)
    rnd = _rng(seed)
    lay.poly(catmull([(x - 230 * s, base), (x - 120 * s, base - 110 * s), (x, base - 180 * s), (x + 120 * s, base - 110 * s), (x + 230 * s, base)],
                     True, 6), shade(gold, 0.8), INK, 1.8)
    for k in range(34):
        t = rnd.uniform(-1, 1)
        cy = base - rnd.uniform(0, 170 * (1 - abs(t))) * s - 8 * s
        lay.ellipse(x + t * 205 * s, cy, 26 * s, 11 * s, gold if k % 3 else light(gold, 0.35), INK, 1.0)
    p.lights.append((x, base - 90 * s, (255, 214, 110), 260 * s))


def _sp_umbrella(p, lay, x, base, s, seed):
    col = p.dim([(40, 40, 46), (170, 50, 50), (50, 90, 150)][seed % 3])
    top = base - 760 * s
    lay.line([(x, base - 40 * s), (x, top)], INK, 9 * s)
    lay.line(catmull([(x, base - 40 * s), (x + 10 * s, base - 4 * s), (x + 50 * s, base - 10 * s), (x + 56 * s, base - 44 * s)], False, 6), INK, 9 * s)
    lay.poly(catmull([(x - 380 * s, top + 190 * s), (x - 250 * s, top + 40 * s), (x, top - 30 * s), (x + 250 * s, top + 40 * s),
                      (x + 380 * s, top + 190 * s)], False, 8)
             + [(x + 250 * s, top + 150 * s), (x + 125 * s, top + 190 * s), (x, top + 150 * s), (x - 125 * s, top + 190 * s),
                (x - 250 * s, top + 150 * s)], col, INK, 1.8)
    for dx in (-125, 125):
        lay.line([(x, top - 26 * s), (x + dx * s, top + 190 * s)], rgba(light(col, 0.25)), 1.4)


def _sp_canal(p, lay, x, base, s, seed):
    """an irrigation canal running away to the horizon between mud bunds (waterways.py, 2026-11-21)"""
    return waterways.canal(p, lay, x, base, s, seed)


def _sp_canal_old(p, lay, x, base, s, seed):
    """a narrow village canal (khal): a winding strip of still water between low mud banks, reeds along the edge"""
    water = p.dim((92, 132, 138), 0.45)
    bank = p.dim((120, 96, 66))
    mid = [(x - 1300 * s, base - 30 * s), (x - 700 * s, base + 10 * s), (x - 150 * s, base - 22 * s), (x + 450 * s, base + 14 * s),
           (x + 1300 * s, base - 16 * s)]
    path = catmull(mid, False, 10)
    lay.brush(path, 150 * s, 150 * s, color=bank)
    lay.brush(path, 104 * s, 104 * s, color=water)
    for k, (px, py) in enumerate(path[3::7]):
        lay.line([(px - 40 * s, py - 6 * s), (px + 50 * s, py - 6 * s)], rgba(light(water, 0.5), 150), 2.0)     # a glint
    rnd = _rng(seed + 5)
    for k in range(14):
        px, py = path[rnd.randrange(len(path))]
        ry = py - 66 * s if k % 2 else py + 60 * s
        for j in range(3):
            lay.line([(px + j * 9 * s, ry), (px + j * 9 * s + rnd.uniform(-10, 10) * s, ry - rnd.uniform(50, 90) * s)],
                     rgba(p.dim((96, 124, 60))), 3.0 * s)


def _sp_ghat(p, lay, x, base, s, seed):
    """a bathing ghat: broad worn steps going down into the water, a post at the top - old and half-broken"""
    stone = p.dim((158, 146, 128))
    water = p.dim((92, 132, 138), 0.45)
    lay.ellipse(x, base + 40 * s, 620 * s, 90 * s, water, INK, 1.6)
    for k in range(4):
        w = (520 - k * 70) * s
        y0 = base - 150 * s + k * 48 * s
        lay.poly([(x - w, y0), (x + w, y0), (x + w + 20 * s, y0 + 48 * s), (x - w - 20 * s, y0 + 48 * s)],
                 shade(stone, 1.0 - 0.07 * k), INK, 1.6)
        lay.line([(x - w * 0.5, y0 + 10 * s), (x - w * 0.3, y0 + 40 * s)], rgba(shade(stone, 0.6)), 1.4)        # a crack
    lay.poly([(x + 470 * s, base - 150 * s), (x + 520 * s, base - 150 * s), (x + 512 * s, base - 420 * s), (x + 478 * s, base - 420 * s)],
             shade(stone, 0.85), INK, 1.6)
    for k in range(3):
        lay.line([(x - 300 * s + k * 240 * s, base + 40 * s), (x - 220 * s + k * 240 * s, base + 40 * s)], rgba(light(water, 0.5), 150), 2.0)


def _sp_palanquin(p, lay, x, base, s, seed):
    """a palki: a small closed wooden cabin with a curved roof and cloth curtains, hanging from one long carrying
    pole whose ends rest on two forked stands (the bearers have set it down)"""
    s = s * 1.7                                 # big enough for a person to sit in
    wood = _wood(p)
    dark = shade(wood, 0.6)
    red = p.dim((158, 44, 40))
    gold = p.dim((214, 170, 60))
    floor = base - 150 * s                      # the cabin hangs clear of the ground
    w, h = 300 * s, 250 * s
    # the two stands and the long pole
    pole_y = floor - h - 70 * s
    for dx in (-560, 560):
        lay.line([(x + dx * s, base), (x + dx * s, pole_y + 26 * s)], rgba(dark), 16 * s)
        lay.line([(x + (dx - 34) * s, pole_y - 6 * s), (x + dx * s, pole_y + 30 * s), (x + (dx + 34) * s, pole_y - 6 * s)], rgba(dark), 12 * s)
    lay.brush([(x - 660 * s, pole_y + 8 * s), (x - 200 * s, pole_y - 6 * s), (x + 200 * s, pole_y - 6 * s), (x + 660 * s, pole_y + 8 * s)],
              22 * s, 22 * s, color=wood)
    # the cabin: back wall, floor board, corner posts
    lay.poly([(x - w, floor - h), (x + w, floor - h), (x + w, floor), (x - w, floor)], shade(red, 0.62), INK, 1.6)
    lay.poly([(x - w - 26 * s, floor), (x + w + 26 * s, floor), (x + w + 14 * s, floor + 34 * s), (x - w - 14 * s, floor + 34 * s)], wood, INK, 1.6)
    for dx in (-w, w):
        lay.line([(x + dx, floor - h), (x + dx, floor)], rgba(dark), 14 * s)
    # the curtains, drawn half open, with a gold hem
    for sgn in (-1, 1):
        cur = [(x + sgn * w, floor - h + 6 * s), (x + sgn * 70 * s, floor - h + 6 * s), (x + sgn * 150 * s, floor - h * 0.45),
               (x + sgn * 120 * s, floor - 6 * s), (x + sgn * w, floor - 6 * s)]
        lay.poly(cur, red, INK, 1.4)
        lay.line([cur[3], cur[4]], rgba(gold), 9 * s)
    # the curved roof with its finial, tied to the pole
    roof = catmull([(x - w - 60 * s, floor - h + 10 * s), (x - w * 0.6, floor - h - 62 * s), (x, floor - h - 84 * s),
                    (x + w * 0.6, floor - h - 62 * s), (x + w + 60 * s, floor - h + 10 * s)], False, 8)
    lay.poly(roof + [(x + w + 60 * s, floor - h + 26 * s), (x - w - 60 * s, floor - h + 26 * s)], shade(red, 0.82), INK, 1.8)
    lay.line(roof, rgba(gold), 8 * s)
    for dx in (-150, 150):
        lay.line([(x + dx * s, floor - h - 70 * s), (x + dx * s, pole_y)], rgba(dark), 8 * s)
    lay.ellipse(x, floor - h - 100 * s, 16 * s, 16 * s, gold, INK, 1.2)


def _sp_train(p, lay, x, base, s, seed):
    """a steam engine of the 1960s with its tender and one coach, standing on the rails (seen from the side)"""
    s = s * 1.5
    black = p.dim((52, 54, 60))
    red = p.dim((150, 44, 38))
    brass = p.dim((214, 170, 60))
    coach = p.dim((122, 52, 40))
    night = p.time != "day"
    glass = (255, 226, 150) if night else (176, 204, 214)
    # the track: sleepers and two rails
    for k in range(-13, 14):
        _rect(lay, x + k * 120 * s - 34 * s, base - 16 * s, x + k * 120 * s + 34 * s, base + 6 * s, p.dim((96, 74, 54)), 1.0)
    lay.line([(x - 1640 * s, base - 20 * s), (x + 1640 * s, base - 20 * s)], rgba(p.dim((150, 152, 158))), 9 * s)

    def wheels(xs, r):
        for wx in xs:
            lay.circle(x + wx * s, base - 20 * s - r * s, r * s, black, INK, 1.8)
            lay.circle(x + wx * s, base - 20 * s - r * s, r * 0.72 * s, red, INK, 1.2)
            lay.circle(x + wx * s, base - 20 * s - r * s, r * 0.18 * s, brass, INK, 1.0)

    # the coach (left), the tender, then the engine (right, facing right)
    _rect(lay, x - 1560 * s, base - 520 * s, x - 620 * s, base - 130 * s, coach, 2.0)
    lay.poly(catmull([(x - 1580 * s, base - 520 * s), (x - 1090 * s, base - 590 * s), (x - 600 * s, base - 520 * s)], False, 6)
             + [(x - 600 * s, base - 500 * s), (x - 1580 * s, base - 500 * s)], shade(coach, 0.7), INK, 1.6)
    for k in range(5):
        wx = x - 1500 * s + k * 172 * s
        _rect(lay, wx, base - 440 * s, wx + 120 * s, base - 300 * s, glass, 1.4)
    lay.line([(x - 1560 * s, base - 250 * s), (x - 620 * s, base - 250 * s)], rgba(brass), 6 * s)
    wheels((-1420, -1260, -920, -760), 62)
    _rect(lay, x - 560 * s, base - 430 * s, x - 150 * s, base - 130 * s, black, 2.0)                 # the tender
    lay.poly(catmull([(x - 540 * s, base - 430 * s), (x - 440 * s, base - 480 * s), (x - 300 * s, base - 470 * s), (x - 170 * s, base - 430 * s)],
                     True, 5), shade(black, 0.55), INK, 1.2)                                         # the coal
    wheels((-470, -250), 62)
    for gx in (-610, -140):                                                                         # the couplings
        lay.line([(x + (gx - 20) * s, base - 170 * s), (x + (gx + 30) * s, base - 170 * s)], INK, 12 * s)
    _rect(lay, x - 110 * s, base - 600 * s, x + 190 * s, base - 130 * s, black, 2.0)                 # the cab
    _rect(lay, x - 140 * s, base - 630 * s, x + 220 * s, base - 596 * s, shade(black, 0.8), 1.6)
    _rect(lay, x - 60 * s, base - 540 * s, x + 130 * s, base - 400 * s, glass, 1.4)
    _rect(lay, x + 190 * s, base - 480 * s, x + 900 * s, base - 200 * s, black, 2.0)                 # the boiler
    for bx in (360, 560, 760):
        lay.line([(x + bx * s, base - 480 * s), (x + bx * s, base - 200 * s)], rgba(brass), 7 * s)
    lay.ellipse(x + 900 * s, base - 340 * s, 46 * s, 140 * s, shade(black, 1.25), INK, 1.8)          # the smokebox door
    lay.poly([(x + 700 * s, base - 480 * s), (x + 800 * s, base - 480 * s), (x + 820 * s, base - 700 * s), (x + 680 * s, base - 700 * s)],
             black, INK, 1.8)                                                                        # the chimney
    _rect(lay, x + 664 * s, base - 730 * s, x + 836 * s, base - 696 * s, shade(black, 0.8), 1.4)
    lay.poly(catmull([(x + 400 * s, base - 480 * s), (x + 420 * s, base - 570 * s), (x + 500 * s, base - 570 * s), (x + 520 * s, base - 480 * s)],
                     False, 5), brass, INK, 1.6)                                                     # the steam dome
    _rect(lay, x + 120 * s, base - 200 * s, x + 960 * s, base - 150 * s, red, 1.6)                   # the running board
    lay.poly([(x + 930 * s, base - 150 * s), (x + 1090 * s, base - 30 * s), (x + 930 * s, base - 30 * s)], red, INK, 1.6)   # the cow-catcher
    wheels((60,), 62)
    wheels((330, 560, 790), 92)
    lay.line([(x + 330 * s, base - 112 * s), (x + 790 * s, base - 112 * s)], rgba(p.dim((176, 178, 184))), 14 * s)   # the coupling rod
    lay.circle(x + 950 * s, base - 520 * s, 44 * s, (255, 236, 170) if night else p.dim((230, 226, 206)), INK, 1.8)  # the head lamp
    for k in range(4):                                                                               # the smoke
        lay.circle(x + (740 - k * 120) * s, base - (800 + k * 90) * s, (70 + k * 34) * s, rgba((206, 208, 214), 150 - k * 26), None, 0)
    if night:
        p.lights.append((x + 950 * s, base - 520 * s, (255, 232, 170), 520 * s))


def _sp_searchlight(p, lay, x, base, s, seed):
    """a big lamp on an iron tripod (station yard, police post): a drum-shaped lamp tilted upward, its beam in the dark"""
    iron = p.dim((78, 82, 90))
    night = p.time != "day"
    top = base - 620 * s
    for dx in (-190, 0, 190):
        lay.line([(x + dx * s, base), (x, top)], INK, 22 * s)
        lay.line([(x + dx * s, base), (x, top)], rgba(iron), 14 * s)
    lay.line([(x - 120 * s, base - 240 * s), (x + 120 * s, base - 240 * s)], rgba(iron), 10 * s)
    d = -1 if x > 0 else 1                                            # it points toward the middle of the picture
    body = [(x - d * 150 * s, top - 30 * s), (x + d * 130 * s, top - 190 * s), (x + d * 210 * s, top - 60 * s), (x - d * 70 * s, top + 100 * s)]
    if night:
        lx, ly = x + d * 170 * s, top - 125 * s
        for k, a in ((1.0, 26), (0.66, 30), (0.36, 36)):
            lay.poly([(lx, ly - 60 * s * k), (lx + d * 2300 * s, ly - (1200 + 520 * k) * s), (lx + d * 2300 * s, ly - (1200 - 520 * k) * s),
                      (lx, ly + 60 * s * k)], rgba((255, 244, 200), a), None, 0)
        p.lights.append((lx, ly, (255, 240, 190), 420 * s))
    lay.poly(body, iron, INK, 2.0)
    lay.ellipse(x + d * 170 * s, top - 125 * s, 46 * s, 96 * s, (255, 244, 196) if night else p.dim((214, 222, 226)), INK, 1.8, rot=-d * 0.55)
    lay.circle(x, top, 30 * s, shade(iron, 0.8), INK, 1.6)


def _sp_shelves(p, lay, x, base, s, seed):
    """the shelves of an old grocer's shop: a tall wooden rack with glass jars, tins, cloth bundles and paper packets"""
    col = _wood(p)
    w, h = 330 * s, 900 * s
    _rect(lay, x - w, base - h, x + w, base, shade(col, 0.62), 2.0)                                   # the back board
    rnd = _rng(seed + 3)
    tones = [(196, 150, 70), (170, 60, 50), (70, 120, 90), (220, 200, 150), (90, 110, 160), (210, 120, 50)]
    for r in range(4):
        y = base - 60 * s - r * 215 * s                                                              # the board of this shelf
        gx = x - w + 46 * s
        while gx < x + w - 60 * s:
            kind = rnd.randrange(3)
            c = p.dim(tones[rnd.randrange(len(tones))])
            if kind == 0:                                                                            # a glass jar with a lid
                _rect(lay, gx - 30 * s, y - 120 * s, gx + 30 * s, y, light(c, 0.3), 1.2)
                _rect(lay, gx - 34 * s, y - 138 * s, gx + 34 * s, y - 118 * s, p.dim((150, 60, 40)), 1.0)
                gx += 84 * s
            elif kind == 1:                                                                          # a round tin
                _rect(lay, gx - 38 * s, y - 92 * s, gx + 38 * s, y, c, 1.2)
                lay.line([(gx - 38 * s, y - 46 * s), (gx + 38 * s, y - 46 * s)], rgba(light(c, 0.4)), 5 * s)
                gx += 98 * s
            else:                                                                                    # a folded cloth bundle / packets
                for j in range(3):
                    _rect(lay, gx - 46 * s, y - (j + 1) * 34 * s, gx + 46 * s, y - j * 34 * s, shade(c, 1.0 - 0.12 * j), 1.0)
                gx += 112 * s
        _rect(lay, x - w, y, x + w, y + 22 * s, col, 1.6)
    for dx in (-w, w):
        _rect(lay, x + dx - 20 * s, base - h - 10 * s, x + dx + 20 * s, base, col, 1.6)
    _rect(lay, x - w - 30 * s, base - h - 40 * s, x + w + 30 * s, base - h, shade(col, 1.1), 1.8)


def _sp_counter(p, lay, x, base, s, seed):
    """a shop counter: a long wooden desk with a panelled front, a pair of brass scales, a cash box and a ledger"""
    col = _wood(p)
    brass = p.dim((214, 170, 60))
    w, h = 430 * s, 330 * s
    _rect(lay, x - w, base - h, x + w, base, shade(col, 0.88), 2.0)
    for k in range(4):                                                                               # the panels of the front
        px = x - w + 36 * s + k * 206 * s
        _rect(lay, px, base - h + 60 * s, px + 170 * s, base - 40 * s, shade(col, 0.74), 1.2)
    _rect(lay, x - w - 26 * s, base - h - 34 * s, x + w + 26 * s, base - h, shade(col, 1.12), 1.8)   # the top
    top = base - h - 34 * s
    sx = x - 200 * s                                                                                 # the scales
    lay.line([(sx, top), (sx, top - 230 * s)], INK, 12 * s)
    lay.line([(sx, top), (sx, top - 230 * s)], rgba(brass), 7 * s)
    lay.line([(sx - 130 * s, top - 214 * s), (sx + 130 * s, top - 226 * s)], rgba(brass), 8 * s)
    for d, dy in ((-1, 0), (1, -12)):
        ex = sx + d * 130 * s
        ey = top - (214 - dy) * s
        for dd in (-50, 50):
            lay.line([(ex, ey), (ex + dd * s, ey + 130 * s)], INK, 1.6)
        lay.poly(catmull([(ex - 62 * s, ey + 130 * s), (ex, ey + 166 * s), (ex + 62 * s, ey + 130 * s)], False, 5), brass, INK, 1.4)
    _rect(lay, sx - 60 * s, top - 14 * s, sx + 60 * s, top, shade(brass, 0.8), 1.2)
    _rect(lay, x + 60 * s, top - 90 * s, x + 220 * s, top, p.dim((120, 44, 40)), 1.6)                # the cash box
    lay.circle(x + 140 * s, top - 45 * s, 10 * s, brass, INK, 1.0)
    lay.poly([(x + 270 * s, top - 22 * s), (x + 400 * s, top - 30 * s), (x + 404 * s, top), (x + 266 * s, top)],
             p.dim((236, 228, 204)), INK, 1.2)                                                       # the ledger


def _sp_hospitalbed(p, lay, x, base, s, seed):
    """an old hospital bed: an iron cot with railed ends, a thin mattress, pillow and blanket, a drip bottle on a
    stand beside it"""
    iron = p.dim((214, 216, 212))
    sheet = p.dim((236, 236, 228))
    blanket = p.dim((150, 60, 54))
    w = 420 * s
    for dx, hh in ((-w, 520), (w, 400)):                                                             # the head and foot ends
        for ex in (-1, 1):
            lay.line([(x + dx + ex * 2 * s, base), (x + dx + ex * 2 * s, base - hh * s)], INK, 20 * s)
            lay.line([(x + dx + ex * 2 * s, base), (x + dx + ex * 2 * s, base - hh * s)], rgba(iron), 13 * s)
        lay.circle(x + dx, base - hh * s, 16 * s, iron, INK, 1.4)
    _rect(lay, x - w, base - 250 * s, x + w, base - 220 * s, shade(iron, 0.8), 1.6)                  # the frame
    _rect(lay, x - w + 10 * s, base - 300 * s, x + w - 10 * s, base - 250 * s, sheet, 1.6)           # the mattress
    lay.poly(catmull([(x - w + 30 * s, base - 300 * s), (x - w + 50 * s, base - 356 * s), (x - w + 210 * s, base - 356 * s),
                      (x - w + 230 * s, base - 300 * s)], False, 5), light(sheet, 0.3), INK, 1.4)    # the pillow
    lay.poly([(x - 120 * s, base - 316 * s), (x + w - 14 * s, base - 316 * s), (x + w - 14 * s, base - 236 * s), (x - 120 * s, base - 236 * s)],
             blanket, INK, 1.6)
    lay.line([(x - 120 * s, base - 290 * s), (x + w - 14 * s, base - 290 * s)], rgba(light(blanket, 0.35)), 5 * s)
    dxs = x - w - 150 * s                                                                            # the drip stand
    lay.line([(dxs, base), (dxs, base - 780 * s)], INK, 12 * s)
    lay.line([(dxs, base), (dxs, base - 780 * s)], rgba(iron), 7 * s)
    lay.line([(dxs - 70 * s, base), (dxs + 70 * s, base)], INK, 14 * s)
    lay.line([(dxs, base - 780 * s), (dxs + 60 * s, base - 780 * s)], INK, 8 * s)
    lay.poly(catmull([(dxs + 34 * s, base - 770 * s), (dxs + 86 * s, base - 770 * s), (dxs + 86 * s, base - 660 * s), (dxs + 60 * s, base - 630 * s),
                      (dxs + 34 * s, base - 660 * s)], True, 4), p.dim((206, 226, 232)), INK, 1.4)   # the bottle
    lay.line(catmull([(dxs + 60 * s, base - 630 * s), (dxs + 80 * s, base - 460 * s), (x - w + 120 * s, base - 320 * s)], False, 8), INK, 1.6)


STORY_PROPS = {
    "train": _sp_train, "searchlight": _sp_searchlight, "shelves": _sp_shelves, "bookshelf": _sp_bookshelf, "counter": _sp_counter,
    "hospitalbed": _sp_hospitalbed,
    "canal": _sp_canal, "ghat": _sp_ghat, "palanquin": _sp_palanquin,
    "axe": _sp_axe, "sack": _sp_sack, "bucket": _sp_bucket, "ladder": _sp_ladder, "drum": _sp_drum, "bell": _sp_bell,
    "flag": _sp_flag, "tent": _sp_tent, "bridge": _sp_bridge, "chair": _sp_chair, "stove": _sp_stove, "plough": _sp_plough,
    "net": _sp_net, "books": _sp_books, "cage": _sp_cage, "swing": _sp_swing, "stall": _sp_stall, "gate": _sp_gate,
    "gold": _sp_gold, "umbrella": _sp_umbrella,
    # 🔨 things people make and work with (things.py)
    **{_n: getattr(__import__("things"), _n) for _n in ("toycart", "hammer", "wood", "wheel", "pencil", "thread")},
}


def _paint_grain(img, seed):
    """the texture of a painted background: blotchy brush variation plus a fine grain, laid on with "soft light"
    (it never changes the colours, only gives flat areas the uneven surface of the reference's painted sets -
    measured line detail 2.2 % against the reference's 4.3 %)"""
    return _grain_apply(img, _grain_tex(img.size, seed))


def _grain_tex(size, seed):
    w, h = size
    rnd = random.Random(seed * 7919 + 17)      # the same grain in every render worker (no flicker between frames)

    def noise(sw, sh, amp):
        raw = Image.frombytes("L", (sw, sh), rnd.randbytes(sw * sh))
        return raw.point(lambda v: int(128 + (v - 128) * amp / 128))

    cw, ch = max(8, w // 24), max(8, h // 24)
    fw, fh = max(8, w // 2), max(8, h // 2)
    # (subtle: stronger, it looked like a mottled sponge rather than paint)
    coarse = noise(cw, ch, 36).resize((w, h), Image.BICUBIC)
    fine = noise(fw, fh, 30).resize((w, h), Image.BILINEAR)
    return ImageChops.add(coarse, fine, scale=2.0)           # around mid grey, both kinds of variation


def _grain_apply(img, tex):
    rgb = img.convert("RGB")
    lit = ImageChops.soft_light(rgb, Image.merge("RGB", (tex, tex, tex)))
    out = Image.blend(rgb, lit, 0.14).convert("RGBA")       # (a breath of paper grain: at 0.35 it lay over the place like a veil)
    out.putalpha(img.getchannel("A"))
    return out


# ============================================================================ entry
def paint(background, time, props, ppu, bg_color="#8ecae6", image_path=None, seed=11):
    """returns dict(back, front, ppu, x0, y0, lights, wall). 🛣 With a road laid on the characters' ground (a cycle or a
    car goes along it) the strip it takes is kept clear while painting: trees, bushes and houses stand beside it."""
    global ROAD_BAND
    road = next((pr for pr in (props or []) if (pr.get("name") or "") in ("road", "dirtroad") and (pr.get("pos") or "") == "stage"
                 and not pr.get("hidden")), None)
    if road:
        base, sc = PROP_DEPTH["stage"]
        ROAD_BAND = (base - 120 * sc, base + 120 * sc)
    try:
        return _paint(background, time, props, ppu, bg_color, image_path, seed)
    finally:
        ROAD_BAND = None


def _paint(background, time, props, ppu, bg_color="#8ecae6", image_path=None, seed=11):
    p = Painter(ppu, time, seed)
    if background == "image" and image_path:
        bg_image(p, image_path)
    elif background == "plain":
        bg_plain(p, seed, bg_color)
    elif background == "palace" or (LOOK == "comic" and background in COMIC_BUILDERS):
        # bright, flat, ornate comic sets - and the throne room in every look: the references' palaces all have
        # columns, an arch behind the throne and drapes (the plain story-look palace was a bare wall and a red floor)
        COMIC_BUILDERS[background](p, seed)
    else:
        BUILDERS.get(background, bg_village)(p, seed)
    # props
    used = {}
    props = list(props or [])
    # a road strip lies on the ground: paint it before the things that stand on / beside it
    props = [pr for pr in props if pr.get("name") in ("road", "dirtroad")] + [pr for pr in props if pr.get("name") not in ("road", "dirtroad")]
    auto_n = 0
    anim = []           # 🎞 the objects that move: [{image, x, base, s, front, motion, amount, speed, phase}]
    # 🏠 inside a room: (1) only what can stand in a room is drawn - a mountain, a river, clouds, a tree, a train named
    # by the story's words are not put between four walls; (2) things stand ON THE FLOOR. The places of the open air
    # ("a little behind", "far away": higher up in the picture) lie on the back wall in a room - the floor meets the
    # wall at y = -60 - so a pile of books put "behind" hung in the air half-way up the wall.
    indoors = background in WALLED
    for i, pr in enumerate(props):
        name = pr.get("name", "")
        pos = pr.get("pos", "auto") or "auto"
        count = max(1, min(6, int(pr.get("count", 1) or 1)))
        base, s = PROP_DEPTH.get(pos, PROP_DEPTH["auto"])
        front = pos == "front"
        if indoors and not pr.get("image") and name not in INDOOR_PROPS:
            continue
        if indoors and not front:
            base, s = max(base, -34), max(s, 0.85)
        elif not pr.get("image") and name in BIG_PROPS and pos != "far":
            # 🏠 a house is bigger than a man: the objects were all drawn at one small size, so a hut's roof reached a
            # man's waist, a temple was as tall as he, a cart and a boat knee-high. Buildings and vehicles named by
            # the story stand a little further back and at their real size beside the people.
            base, s = base - BIG_PROPS[name][1], s * BIG_PROPS[name][0]
        lay = p.layer()
        for k in range(count):
            n = used.get(name, 0)
            used[name] = n + 1
            px = PROP_X.get(pos)
            if px is None:
                # "auto": every object gets its own place beside the acting area, left and right in turn (several
                # auto objects used to land on the same spot and cover each other)
                px = AUTO_SLOTS[auto_n % len(AUTO_SLOTS)] + (auto_n // len(AUTO_SLOTS)) * 140
                auto_n += 1
            else:
                px += (k - (count - 1) / 2) * 520 * s
            if front:
                px = (-1500 if k % 2 == 0 else 1500) + k * 120
            if pr.get("hidden"):
                # ✏ an object whose word has not been spoken yet: it keeps its place in the picture (so nothing
                # else moves when it comes in) but is not drawn
                continue
            if pr.get("image"):
                import motion as _motion
                mo, amount, speed = _motion.read(pr["image"])
                if mo != "none":
                    # 🎞 an asset that moves (made with "🎨 Create an asset"): not painted into the still place - the
                    # renderer draws it anew in every frame, where it stands (render2d.draw_moving_props)
                    anim.append({"image": pr["image"], "x": px, "base": base, "s": s, "front": front, "motion": mo,
                                 "amount": amount, "speed": speed, "phase": (seed + i * 13 + k) % 7 * 0.9})
                else:
                    image_prop(p, lay, pr["image"], px, base, s)        # one of your imported objects
            else:
                draw_prop(p, lay, name, px, base, s, seed + i * 13 + k)
        p.put(lay, blur=1.2 if not front else 3.0, front=front)
    back = p.c.img
    water = water_mask = None
    if p.water is not None and p.water_snap is not None:
        # 🌊 where the painted water is still to be seen (not behind a boat, the shore, an object) - the waves move there
        import water as _water
        wy0, wy1, whz, crest, trough = p.water[:5]
        kind = p.water[5] if len(p.water) > 5 else "sea"
        py0, py1 = int((wy0 - Y0) * ppu), int((wy1 - Y0) * ppu)
        water_mask = _water.mask_of(back, p.water_snap, py0, py1)
        # (the comic looks paint flat bright water: gentler waves there)
        water = dict(y0=py0, y1=py1, a=wy0 - whz, b=wy1 - whz, hi=crest, lo=trough, k=0.7 if LOOK == "comic" else 1.0, kind=kind)
        p.water_snap = None
    overlays = []       # soft light laid over the finished painting (the lit ground, the lamps' glow)
    # night outdoors: the ground is lit in soft pools - where the characters stand (the lamp / moonlight on the
    # acting area) and under every big lamp - and stays dark toward the edges, like the reference's night sets
    if p.time in ("night", "spooky", "evening") and p.wall is None and background not in ("image", "plain"):
        pool = Image.new("RGBA", back.size, (0, 0, 0, 0))
        pd = ImageDraw.Draw(pool)
        warm = (255, 226, 170) if p.time != "spooky" else (190, 210, 220)
        a0 = 46 if p.time != "evening" else 30
        for k, al in ((1.0, a0 // 2), (0.7, a0 // 2), (0.4, a0 // 3)):
            pd.ellipse(p.box(0, -40, 1700 * k, 0.2), fill=rgba(warm, al))
        for (x, y, col, r) in p.lights:
            if r >= 400:
                pd.ellipse(p.box(x, -120, r * 0.8, 0.22), fill=rgba(col, 22))
        for (x, r) in p.pools:
            pd.ellipse(p.box(x, -150, r, 0.2), fill=(255, 220, 150, 50))
        pool = pool.filter(ImageFilter.GaussianBlur(50 * ppu))
        overlays.append(pool)
    # night / spooky: blue darkness + soft lamp glows
    if p.lights:
        glow = Image.new("RGBA", back.size, (0, 0, 0, 0))
        gd = ImageDraw.Draw(glow)
        for (x, y, col, r) in p.lights:
            # (a lamp lights what is near it: a smaller, fainter glow - the big one lay over a third of the picture
            # like a patch of orange fog and washed out the people standing in it)
            for k, al in ((0.62, 22), (0.38, 40), (0.18, 80)):
                gd.ellipse(p.box(x, y, r * k), fill=rgba(col, al))
        glow = glow.filter(ImageFilter.GaussianBlur(26 * ppu))
        overlays.append(glow)
    tex = _grain_tex(back.size, seed) if LOOK == "story" and background not in ("image", "plain") else None

    def finish(img, box=None):
        """the last steps of the painting - on the whole place, or on a part of it (`box`), so that a part painted
        on its own (the place behind a swaying tree) comes out exactly like the same spot of the whole"""
        for ov in overlays:
            img = Image.alpha_composite(img, ov if box is None else ov.crop(box))
        # painted softness (the reference backgrounds are slightly out of focus)
        # (very little: at 0.7 the trees, roads and houses looked out of focus behind sharp characters; a picture
        # that is the place gets none - it was already enlarged once)
        if background != "image":
            img = img.filter(ImageFilter.GaussianBlur(max(0.3, 0.35 * ppu)))
        if tex is not None:
            img = _grain_apply(img, tex if box is None else tex.crop(box))
        return img

    painted = back
    back = finish(painted)
    # 🍃 living place: every swaying thing as it stands in the finished place, the place behind it, and where
    # nothing painted later stands in front of it; the clouds on their own sheet and where the sky shows
    movers, sky, clouds, sky_mask = [], None, None, None
    for mv in p.movers:
        bb = mv["bb"]
        allowed = ImageChops.multiply(_same(painted.crop(bb), mv["after"]), mv["keep"])
        m = ImageChops.multiply(mv["alpha"], allowed)
        if m.getextrema()[1] < 128:
            continue                              # (wholly behind something: it cannot be seen moving)
        sprite = back.crop(bb).convert("RGB")
        sprite.putalpha(m)
        movers.append(dict(kind=mv["kind"], bb=list(bb), base=mv["base"], x=mv["x"], sprite=sprite, m=m,
                           hole=finish(mv["under"], bb).convert("RGB"), allowed=allowed))
    if p.clouds is not None and p.sky_base is not None:
        clouds, sky = p.clouds, dict(y1=p.sky_rows)
        sky_mask = _same(painted.crop((0, 0, painted.width, p.sky_rows)), p.sky_base).filter(ImageFilter.GaussianBlur(1.2))
        p.sky_base = None
    p.movers = []
    front = p.front.img
    if front.getbbox() is None:
        front = None
    # floor line (world y): where the ground (or a room's floor) meets the sky / back wall – the 🎥 Blender depth
    # stage stands the far part up there and lays the ground towards the camera below it
    floor = p.wall if p.wall is not None else p.horizon
    return dict(back=back, front=front, ppu=ppu, x0=X0, y0=Y0, lights=p.lights, wall=p.wall, time=p.time,
                floor=floor, interior=p.wall is not None, anim=anim, water=water, water_mask=water_mask,
                movers=movers, sky=sky, clouds=clouds, sky_mask=sky_mask)

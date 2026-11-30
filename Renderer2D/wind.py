"""
🍃 Living places: what can move in a painted place moves a little all the time - the clouds drift across the sky,
trees, palms, bamboo and bushes sway in the breeze.

Nothing new is drawn and nothing gets a different look: the painter (scenery.py) hands over the very pixels it
painted - each tree as it stands in the finished place, the place as it looks behind that tree, the clouds on their
own sheet - and here they are only shifted a little for the moment t. A tree bends from its foot (the trunk hardly,
the crown most), so it never slides over the ground; whatever was painted in front of it (a fence, a hut) stays in
front. Every picture is made from t alone, so the render processes agree and a scene drawn again later is the same.

    prepare(bg)                       once per painted place: the swaying things are taken out of the still picture
    draw(frame, bg, t, box, tile)     the clouds and the swaying things of moment t, onto the camera's picture

The work is done at the size of the camera's picture, not of the whole painted place (which is several times bigger):
measured, moving the place itself cost 0.4 - 1.0 s a picture; this way it is a few hundredths.
"""
import io
import json
import math
import zipfile

from PIL import Image, ImageChops

# how far the top moves (part of the height), seconds per sway, how much the bend grows towards the top
KINDS = {
    "tree":   (0.018, 6.2, 2.0),
    "palm":   (0.032, 5.0, 1.7),
    "bamboo": (0.040, 4.2, 1.6),
    "bush":   (0.015, 3.4, 1.3),
}
BANDS = 8                # a swaying thing is bent in this many strips (smooth to the eye, cheap to draw)
CLOUD_SPEED = 13.0       # stage units a second: a cloud needs about seven minutes to cross the whole painted sky
CLOUD_SCALE = 4          # the clouds are soft shapes: kept at a quarter size


def sway(kind, x, t):
    """-1 .. 1: the breeze at this thing now - a slow swing with a quicker small one on top; neighbours differ"""
    period = KINDS[kind][1]
    ph = x * 0.0031
    return 0.74 * math.sin(2 * math.pi * t / period + ph) + 0.26 * math.sin(2 * math.pi * t / (period * 0.41) + 2.3 * ph + 1.0)


def alive(bg):
    return bool(bg.get("movers")) or bg.get("clouds") is not None


def prepare(bg):
    """once per painted place (in this render process): the still picture loses its swaying things - the place behind
    each is put where it stood - because draw() lays them in anew, bent, in every picture"""
    if bg.get("_wind_ready"):
        return
    back = bg["back"]
    for mv in bg.get("movers") or []:
        back.paste(mv["hole"], tuple(mv["bb"][:2]), mv["m"])
        # (nothing painted later stands in front of it: its picture needs no cutting)
        mv["free"] = ImageChops.multiply(mv["m"], ImageChops.invert(mv["allowed"])).getextrema()[1] < 10
    bg.pop("back_mirror", None)
    bg["_wind_ready"] = True


def bake_clouds(bg):
    """for a picture that is shown without draw(): the clouds painted in where they start (once)"""
    small, mask, sk = bg.get("clouds"), bg.get("sky_mask"), bg.get("sky")
    if small is None or mask is None or not sk or bg.get("_clouds_baked"):
        return
    back = bg["back"]
    hy = int(sk["y1"])
    sheet = small.resize((back.width, hy), Image.BILINEAR).convert("RGBA")
    sheet.putalpha(ImageChops.multiply(sheet.getchannel("A"), mask))
    back.alpha_composite(sheet, (0, 0))
    bg["_clouds_baked"] = True


def _strip(img, bg, name, x0, x1, ya, yb, size, tile):
    """the part x0..x1, ya..yb of a picture as wide as the painted place, scaled to `size`; beyond the painted
    width it repeats mirrored, like the place itself"""
    w = img.width
    if not tile or (x0 >= 0 and x1 <= w):
        return img.resize(size, Image.BILINEAR, box=(max(0.0, x0), ya, min(float(w), x1), yb))
    mir = bg.get("_" + name + "_mirror")
    if mir is None:
        mir = bg["_" + name + "_mirror"] = img.transpose(Image.FLIP_LEFT_RIGHT)
    ix0, ix1 = int(math.floor(x0)), int(math.ceil(x1)) + 1
    iy0, iy1 = int(math.floor(ya)), min(img.height, int(math.ceil(yb)) + 1)
    strip = Image.new(img.mode, (ix1 - ix0, iy1 - iy0))
    u = ix0
    while u < ix1:
        m = u % (2 * w)
        src, sx, n = (img, m, min(w - m, ix1 - u)) if m < w else (mir, m - w, min(2 * w - m, ix1 - u))
        strip.paste(src.crop((sx, iy0, sx + n, iy1)), (u - ix0, 0))
        u += n
    return strip.resize(size, Image.BILINEAR, box=(x0 - ix0, ya - iy0, x1 - ix0, min(float(strip.height), yb - iy0)))


def _clouds(frame, bg, t, box, tile):
    sk, small, mask = bg.get("sky"), bg.get("clouds"), bg.get("sky_mask")
    if not sk or small is None or mask is None:
        return
    W, H = frame.size
    x0, y0, x1, y1 = box
    w, hy = bg["back"].width, int(sk["y1"])
    sx, sy = W / (x1 - x0), H / (y1 - y0)
    ya, yb = max(0.0, y0), min(float(hy), y1)               # the rows of sky the camera sees (painted pixels)
    fy0, fy1 = int(round((ya - y0) * sy)), int(round((yb - y0) * sy))
    if fy1 - fy0 < 2:
        return
    kx, ky = w / float(small.width), hy / float(small.height)        # (the sheet is kept small)
    if "_cl" not in bg:
        # the sheet as colour and cover apart (cheap to lay on); where there is no cloud the colour is the clouds'
        # own average, so a cloud's soft edge does not darken when the sheet is enlarged
        st = small.convert("RGBA")
        a = st.getchannel("A")
        some = a.point(lambda v: 255 if v > 6 else 0)
        from PIL import ImageStat
        mean = ImageStat.Stat(st.convert("RGB"), mask=some).mean if some.getbbox() else [128, 128, 128]
        rgb = Image.composite(st.convert("RGB"), Image.new("RGB", st.size, tuple(int(v) for v in mean)), some)
        # where the sky shows, at the sheet's small size (a touch tighter, so no cloud ever spills onto a roof)
        from PIL import ImageFilter
        bg["_cl"] = (rgb, a, mask.resize(st.size, Image.BILINEAR).filter(ImageFilter.MinFilter(3)))
    rgb, a, seen = bg["_cl"]
    off = CLOUD_SPEED * bg["ppu"] * t
    # the part of the sky the camera sees, first at the sheet's small size (cheap), then enlarged once
    vs = (max(2, int(math.ceil((x1 - x0) / kx))), max(2, int(math.ceil((yb - ya) / ky))))
    colour, cover = None, None
    px = x0                                                 # the sheet of clouds goes round: piece by piece
    while px < x1 - 1e-6:
        s = (px - off) % w
        n = min(x1 - px, w - s)
        u0, u1 = int(round((px - x0) / kx)), int(round((px + n - x0) / kx))
        src = (s / kx, ya / ky, min(float(small.width), (s + n) / kx), min(float(small.height), yb / ky))
        if u1 > u0 and src[2] - src[0] > 0.01 and src[3] - src[1] > 0.01:
            part = a.crop((int(src[0]), int(src[1]), int(math.ceil(src[2])), int(math.ceil(src[3]))))
            if part.getextrema()[1] > 3:                    # (no cloud in this part of the sky now: nothing to do)
                if cover is None:
                    colour, cover = Image.new("RGB", vs), Image.new("L", vs, 0)
                colour.paste(rgb.resize((u1 - u0, vs[1]), Image.BILINEAR, box=src), (u0, 0))
                cover.paste(a.resize((u1 - u0, vs[1]), Image.BILINEAR, box=src), (u0, 0))
        px += max(n, 1e-3)
    if cover is None:
        return
    cover = ImageChops.multiply(cover, _strip(seen, bg, "cl_seen", x0 / kx, x1 / kx, ya / ky, yb / ky, vs, tile))
    bb = cover.point(lambda v: 255 if v > 3 else 0).getbbox()
    if not bb:
        return                                              # (the clouds here are all behind something)
    # only the part of the picture where a cloud is gets touched
    gx, gy = W / float(vs[0]), (fy1 - fy0) / float(vs[1])
    bb = (max(0, bb[0] - 1), max(0, bb[1] - 1), min(vs[0], bb[2] + 1), min(vs[1], bb[3] + 1))
    dst = (int(round(bb[0] * gx)), int(round(bb[1] * gy)), int(round(bb[2] * gx)), int(round(bb[3] * gy)))
    size = (dst[2] - dst[0], dst[3] - dst[1])
    if size[0] < 1 or size[1] < 1:
        return
    frame.paste(colour.crop(bb).resize(size, Image.BILINEAR), (dst[0], fy0 + dst[1]),
                cover.crop(bb).resize(size, Image.BILINEAR))


def _mover(frame, mv, t, box, shift, flipped):
    """one swaying thing, bent for moment t, onto the camera's picture; `shift`: where this copy of the painted
    place begins (0 for the place itself), `flipped`: a mirrored copy"""
    W, H = frame.size
    x0, y0, x1, y1 = box
    sx, sy = W / (x1 - x0), H / (y1 - y0)
    b0, b1, b2, b3 = mv["bb"]
    pw = mv["_w"]                                           # the painted place's width
    left = shift + (pw - b2 if flipped else b0)             # where this copy stands (painted pixels, may be beyond)
    if left >= x1 or left + (b2 - b0) <= x0 or b1 >= y1 or b3 <= y0:
        return
    dx0, dy0 = (left - x0) * sx, (b1 - y0) * sy             # its place in the camera's picture
    cx0, cy0 = max(0, int(math.floor(dx0))), max(0, int(math.floor(dy0)))
    cx1, cy1 = min(W, int(math.ceil(dx0 + (b2 - b0) * sx))), min(H, int(math.ceil(dy0 + (b3 - b1) * sy)))
    cw, ch = cx1 - cx0, cy1 - cy0
    if cw < 2 or ch < 2:
        return
    sp, al = mv["sprite"], mv["allowed"]
    if flipped:
        if "_flip" not in mv:
            mv["_flip"] = (sp.transpose(Image.FLIP_LEFT_RIGHT), al.transpose(Image.FLIP_LEFT_RIGHT))
        sp, al = mv["_flip"]
    # far from the camera the thing is drawn smaller: made small once, smoothly, and kept while the camera stays at
    # this distance (bending a big picture down in one step would make thin leaves shimmer)
    kx = ky = 1.0
    if sx < 0.85:
        key = (round(sx, 4), round(sy, 4), flipped)
        hit = mv.get("_small")
        if hit is None or hit[0] != key:
            size = (max(2, int(round(sp.width * sx))), max(2, int(round(sp.height * sy))))
            hit = mv["_small"] = (key, sp.resize(size, Image.BILINEAR, reducing_gap=2.0))
        kx, ky = hit[1].width / float(sp.width), hit[1].height / float(sp.height)
        sp = hit[1]
    base = float(max(8, min(b3 - b1, int(mv["base"]))))
    amp, _, power = KINDS[mv["kind"]]
    top = amp * base * sway(mv["kind"], mv["x"], t) * (-1.0 if flipped else 1.0)

    def src_y(v):                                           # row of the camera's picture -> row of the thing
        return (cy0 + v - dy0) / sy

    def bend(ys):
        return top * (max(0.0, base - ys) / base) ** power

    xa, xb = (cx0 - dx0) / sx, (cx1 - dx0) / sx             # the columns of the thing that are seen
    mesh = []
    for i in range(BANDS):
        va, vb = ch * i // BANDS, ch * (i + 1) // BANDS
        if vb <= va:
            continue
        ya_, yb_ = src_y(va), src_y(vb)
        da, db = bend(ya_), bend(yb_)
        mesh.append(((0, va, cw, vb), ((xa - da) * kx, ya_ * ky, (xa - db) * kx, yb_ * ky,
                                       (xb - db) * kx, yb_ * ky, (xb - da) * kx, ya_ * ky)))
    bent = sp.transform((cw, ch), Image.MESH, mesh, Image.BILINEAR)
    if not mv.get("free"):
        # what was painted in front of it stays in front (that does not sway)
        src = (max(0.0, xa), max(0.0, src_y(0)), min(float(al.width), xb), min(float(al.height), src_y(ch)))
        if src[2] - src[0] >= 1 and src[3] - src[1] >= 1:
            bent.putalpha(ImageChops.multiply(bent.getchannel("A"), al.resize((cw, ch), Image.BILINEAR, box=src)))
    frame.alpha_composite(bent, (cx0, cy0))


def draw(frame, bg, t, box, tile):
    """the clouds and the swaying things of moment t onto `frame` - the camera's picture of the part `box` (painted
    pixels) of the place, taken from the still picture after prepare(bg). `tile`: the place repeats sideways."""
    _clouds(frame, bg, t, box, tile)
    movers = bg.get("movers")
    if not movers:
        return
    w = bg["back"].width
    first, last = (int(math.floor(box[0] / w)), int(math.floor((box[2] - 1e-6) / w))) if tile else (0, 0)
    for i in range(first, last + 1):
        for mv in movers:
            mv["_w"] = w
            _mover(frame, mv, t, box, i * w, i % 2 == 1)


# ------------------------------------------------------------------------------------------------ kept places
def _png(im):
    buf = io.BytesIO()
    im.save(buf, "PNG", compress_level=1)
    return buf.getvalue()


def save(path, b):
    """the moving parts of a painted place into one file next to its picture"""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as z:
        meta = {"movers": [{k: mv[k] for k in ("kind", "bb", "base", "x")} for mv in b.get("movers") or []],
                "sky": b.get("sky"), "clouds": b.get("clouds") is not None}
        z.writestr("meta.json", json.dumps(meta))
        for i, mv in enumerate(b.get("movers") or []):
            z.writestr("m%d_sprite.png" % i, _png(mv["sprite"]))
            z.writestr("m%d_hole.png" % i, _png(mv["hole"]))
            z.writestr("m%d_allowed.png" % i, _png(mv["allowed"]))
        if b.get("clouds") is not None:
            z.writestr("clouds.png", _png(b["clouds"].convert("RGBA")))
            z.writestr("sky_mask.png", _png(b["sky_mask"]))


def load(path, b):
    with zipfile.ZipFile(path) as z:
        def img(name, mode):
            im = Image.open(io.BytesIO(z.read(name)))
            im.load()
            return im.convert(mode)
        meta = json.loads(z.read("meta.json"))
        movers = []
        for i, mv in enumerate(meta["movers"]):
            mv = dict(mv, sprite=img("m%d_sprite.png" % i, "RGBA"), hole=img("m%d_hole.png" % i, "RGB"),
                      allowed=img("m%d_allowed.png" % i, "L"))
            mv["m"] = mv["sprite"].getchannel("A")
            movers.append(mv)
        b["movers"] = movers
        b["sky"] = meta.get("sky")
        b["clouds"] = img("clouds.png", "RGBa") if meta.get("clouds") else None
        b["sky_mask"] = img("sky_mask.png", "L") if meta.get("clouds") else None

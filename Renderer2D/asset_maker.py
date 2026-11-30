"""
🎨 Create an asset - the drawings to choose from, each with a moving preview:

    python asset_maker.py plan.json

plan.json
    {"outDir": "...", "motion": "sway", "amount": 1.0, "speed": 1.0,
     "names":   ["boat", "tree"],          # drawn from the words: things the studio can draw itself (scenery.py)
     "sources": [{"png": "...", "label": "..."}]}   # … or drawings already made from the user's picture (redraw_asset.py)

For every drawing it writes <n>.png (the object, see-through background - what goes into the library) and <n>.gif
(two seconds of it doing what the user asked for, on a plain ground - the preview). The movement is motion.frame,
the same function the video renderer uses, so the preview is what a video will show.
Prints one line of JSON: {"ok": true, "items": [{"png": "0.png", "gif": "0.gif", "label": "..."}]}.
No AI: the drawings come from the studio's own drawing code, the movement is picture arithmetic. Only when the user
saved an AI key (⚙ Settings → 🤖 AI) the plan may carry "designs": shape lists the AI thought up, drawn here by
ai_shapes.py - still this code's own drawing.
"""
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from PIL import Image, ImageDraw, ImageOps  # noqa: E402

import motion  # noqa: E402
import scenery  # noqa: E402

PREVIEW = (480, 360)
FPS, SECONDS = 12, 2.5


def draw_named(name, seed, time="day", mirror=False):
    """one of the studio's own objects, drawn alone on a see-through sheet and cut to its edges"""
    scenery.set_look("story")
    p = scenery.Painter(0.6, time, seed)
    lay = p.layer()
    scenery.draw_prop(p, lay, name, 0, 0, 1.0, seed)
    img = lay.img
    box = img.getbbox()
    if box is None:
        return None
    img = img.crop((max(0, box[0] - 6), max(0, box[1] - 6), min(img.width, box[2] + 6), min(img.height, box[3] + 6)))
    # (things that lie flat and wide - a canal, a road - are not objects to stand somewhere)
    if img.width > 3100 or img.height < 12:
        return None
    return ImageOps.mirror(img) if mirror else img


# 👻 the ghosts the studio draws itself (animals2d.Animal, base "ghost" + one of these extras)
GHOSTS = {
    "skeleton": "Skeletal ghost – a skull-thin face, hollow glowing eyes, ribs under a torn shroud",
    "shadow": "Dark shadow – no face, only two burning eyes; darkness clings to it; long arms",
    "wraith": "Tall thin wraith – drawn out long and narrow, over-long arms and fingers",
    "veiled": "Veiled ghost – long hair hides the face, one eye looks out",
}


def _ghost(kind):
    import animals2d
    return animals2d.Animal({"base": "ghost", "extras": [] if kind == "skeleton" else [kind]}, 1.4)


def _ghost_frame(an, t, size, talk=False, back=(58, 74, 110)):      # (dusk blue: the dark shadow ghost shows against it)
    """the whole ghost, front view, floating in the dark with mist at its feet"""
    from rig import S, T, mul
    W, H = size
    im = Image.new("RGBA", (W, H), back + (255,))
    d = ImageDraw.Draw(im)
    for k in range(5):                                            # mist along the ground
        d.ellipse((W * (0.02 + k * 0.2) - 60, H * 0.88 - 22, W * (0.02 + k * 0.2) + 150, H * 0.88 + 40), fill=(104, 122, 152, 255))
    k = (H * 0.80) / an.height
    an.draw(im, mul(T(W / 2 - 10, H * 0.93), S(k, k)), t, False, talk, "D" if talk else "X", 1.0, action="idle")
    return im


def ghost_still(kind):
    """the picture of this ghost for the library (see-through background)"""
    from rig import S, T, mul
    an = _ghost(kind)
    W, H = 760, 900
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    k = (H * 0.86) / an.height
    an.draw(im, mul(T(W / 2 - 20, H * 0.97), S(k, k)), 0.0, False, False, "X", 1.0, action="idle")
    return im


def ghost_gif(kind, out):
    """the ghost floating, reaching and speaking for a moment (a looping GIF)"""
    an = _ghost(kind)
    frames = []
    n = int(FPS * 3.0)
    for i in range(n):
        t = i / float(FPS)
        frames.append(_ghost_frame(an, t, (360, 480), talk=1.2 < t < 2.4).convert("P", palette=Image.ADAPTIVE, colors=96))
    frames[0].save(out, save_all=True, append_images=frames[1:], duration=int(1000 / FPS), loop=0, optimize=False, disposal=2)


def ways_of(img):
    """one drawing made from the user's picture, shown a few ways to choose from: as drawn, with a bold outline
    round it, with fewer and flatter colours, with stronger colours"""
    from PIL import ImageEnhance, ImageFilter
    alpha = img.getchannel("A")
    ways = [(img, "as drawn")]
    # a bold dark outline round the whole thing, like a sticker (it stands out from any place)
    w = max(3, int(max(img.size) * 0.008)) | 1
    grown = alpha.filter(ImageFilter.MaxFilter(w * 2 + 1))
    bold = Image.new("RGBA", img.size, (26, 20, 18, 0))
    bold.putalpha(grown)
    bold.alpha_composite(img)
    ways.append((bold, "with a bold outline"))
    # fewer, flatter colours (a simpler, more cartoon-like drawing)
    flat = ImageEnhance.Color(img.convert("RGB")).enhance(1.2).quantize(colors=14, method=Image.Quantize.MEDIANCUT,
                                                                       dither=Image.Dither.NONE).convert("RGBA")
    flat.putalpha(alpha)
    ways.append((flat, "simpler: fewer, flatter colours"))
    # stronger colours
    rich = ImageEnhance.Contrast(ImageEnhance.Color(img.convert("RGB")).enhance(1.45)).enhance(1.08).convert("RGBA")
    rich.putalpha(alpha)
    ways.append((rich, "with stronger colours"))
    return ways


def tinted(img, rgb):
    """the same drawing in the colour the description names ("a red flag", "a blue boat"): its coloured parts take
    that colour, their light and shade stay; white / grey / black parts (a sail, a rope, metal) stay as they are.
    For white, grey and black the coloured parts lose their colour and are made lighter / darker instead."""
    import colorsys
    alpha = img.getchannel("A")
    h, s, v = img.convert("RGB").convert("HSV").split()
    th, ts, tv = colorsys.rgb_to_hsv(rgb[0] / 255.0, rgb[1] / 255.0, rgb[2] / 255.0)
    coloured = s.point(lambda x: 255 if x > 45 else 0)
    if ts < 0.15:
        s2 = Image.composite(s.point(lambda x: int(x * 0.12)), s, coloured)
        k = 1.35 if tv > 0.75 else 0.45 if tv < 0.3 else 0.9
        v2 = Image.composite(v.point(lambda x: int(min(255, x * k))), v, coloured)
        out = Image.merge("HSV", (h, s2, v2)).convert("RGB").convert("RGBA")
    else:
        h2 = Image.composite(Image.new("L", img.size, int(th * 255)), h, coloured)
        s2 = Image.composite(s.point(lambda x: int(min(255, x * 0.5 + ts * 255 * 0.5))), s, coloured)
        k = 0.75 if tv < 0.5 else 1.0
        v2 = Image.composite(v.point(lambda x: int(x * k)), v, coloured)
        out = Image.merge("HSV", (h2, s2, v2)).convert("RGB").convert("RGBA")
    out.putalpha(alpha)
    return out


def preview_gif(img, mo, amount, speed, out):
    """the object doing its movement for a moment, standing on a plain ground (a looping GIF)"""
    W, H = PREVIEW
    ground = int(H * 0.86)
    room_w, room_h = W * 0.62, H * 0.66
    k = min(room_w / img.width, room_h / img.height)
    small = img.resize((max(2, int(img.width * k)), max(2, int(img.height * k))), Image.LANCZOS)
    frames = []
    n = int(FPS * SECONDS)
    for i in range(n):
        # (a whole number of slow cycles in the loop would need another length for every movement: the last frames
        # ease back to the first instead, so the loop does not jump)
        t = i / float(FPS)
        back = Image.new("RGBA", (W, H), (214, 228, 236, 255))
        d = ImageDraw.Draw(back)
        d.rectangle((0, ground, W, H), fill=(196, 178, 142, 255))
        d.line((0, ground, W, ground), fill=(150, 132, 100, 255), width=2)
        pic, dx, dy = motion.frame(small, mo, t, amount, speed)
        pad = (pic.width - small.width) // 2
        d.ellipse((W / 2 + dx * small.width * 0.5 - small.width * 0.42, ground - 7, W / 2 + dx * small.width * 0.5 + small.width * 0.42, ground + 9),
                  fill=(120, 104, 80, 110))
        left = int(round(W / 2 - small.width / 2 - pad + dx * small.width))
        top = int(round(ground - small.height - pad + dy * small.height))
        x0, y0 = max(0, left), max(0, top)
        x1, y1 = min(W, left + pic.width), min(H, top + pic.height)
        if x1 > x0 and y1 > y0:
            back.alpha_composite(pic, (x0, y0), (x0 - left, y0 - top, x1 - left, y1 - top))
        frames.append(back.convert("P", palette=Image.ADAPTIVE, colors=128))
    frames[0].save(out, save_all=True, append_images=frames[1:], duration=int(1000 / FPS), loop=0, optimize=False, disposal=2)


def people_previews(plan, out):
    """
    🧍 Characters made from a description (plan["people"] = [{"spec": the character as a video plan carries it,
    "label": …}]): each is built by the same code that draws the people of a video (people.Person + rig.draw_person)
    and shown MOVING - it stands and breathes, blinks, turns its head a little, lifts a hand and speaks; a spirit
    floats up and down in the dusk with its hair swinging. <n>.png = the character alone (see-through), <n>.gif = the
    moving preview. Numbering starts at plan["startAt"] (other previews may be there already).
    """
    import math
    import people
    import render2d as r2
    from rig import S, T, draw_person, mul
    scenery.set_look("story")
    people.LOOK = "story"
    start = int(plan.get("startAt") or 0)
    items = []
    talk = ["B", "C", "D", "C", "E", "B", "A", "C", "D", "B", "X"]
    for pl in (plan.get("people") or [])[:6]:
        try:
            spec = pl["spec"]
            p = people.Person(spec, 0.62)
            spirit = "float" in (spec.get("extras") or [])
            expr = spec.get("mood") or "neutral"
            tall = float(getattr(p, "frame_h", None) or p.H)

            def frame(t, size, back, speaking=True):
                W, H = size
                im = Image.new("RGBA", (W, H), back)
                if back[3]:
                    d = ImageDraw.Draw(im)
                    if spirit:                      # mist along the ground of a dusk-blue night
                        for k in range(5):
                            d.ellipse((W * (0.02 + k * 0.2) - 60, H * 0.9 - 22, W * (0.02 + k * 0.2) + 150, H * 0.9 + 40), fill=(104, 122, 152, 255))
                    else:                           # a plain warm wall and floor
                        d.rectangle((0, int(H * 0.9), W, H), fill=(176, 158, 128, 255))
                        d.ellipse((W / 2 - 70, H * 0.9 - 8, W / 2 + 70, H * 0.9 + 10), fill=(140, 122, 96, 255))
                k = (H * 0.8) / tall
                bob = (16 + 12 * math.sin(t * 2.4)) if spirit else 1.5 * math.sin(t * 2.0)
                said = speaking and 1.1 < t < 2.5
                lift = max(0.0, min(1.0, (t - 1.0) / 0.35)) * max(0.0, min(1.0, (2.7 - t) / 0.35))     # the hand comes up while speaking
                pose = {"uarm_L": 0.06, "larm_L": -0.22, "uarm_R": -0.06 - 0.35 * lift, "larm_R": 0.22 + 1.1 * lift + 0.12 * lift * math.sin(t * 7),
                        "head": 0.035 * math.sin(t * 1.3) + (0.03 * math.sin(t * 9) if said else 0.0), "leg_L": 0.0, "leg_R": 0.0,
                        "head_dy": 1.4 * math.sin(t * 2.0), "hair": (0.09 if spirit else 0.03) * math.sin(t * 2.4 - 0.8),
                        "cloth": (0.05 if spirit else 0.012) * math.sin(t * 2.4 - 1.2)}
                if "skirt" in p.parts:
                    pose["skirt"] = pose["cloth"]
                if lift > 0.5:
                    pose["hand_R"] = "open"
                eyes = "closed" if 0.62 < t < 0.74 or 2.78 < t < 2.88 else "open"
                face = {"eyes": eyes, "mouth": talk[int((t - 1.1) * 9) % len(talk)] if said else "X", "expr": expr, "look": (2.5, 0.0)}
                tmp = Image.new("RGBA", (W, H), (0, 0, 0, 0))
                draw_person(tmp, p, mul(T(W / 2, H * 0.9 - bob * k), S(k, k)), r2.Renderer.with_rest(p, pose), face)
                if spirit and back[3]:
                    tmp.putalpha(tmp.getchannel("A").point(lambda v: int(v * 0.86)))       # a little see-through, as in a night scene
                im.alpha_composite(tmp)
                return im

            n = start + len(items)
            still = frame(0.0, (760, 900), (0, 0, 0, 0), speaking=False)
            box = still.getbbox()
            if box is None:
                continue
            still.crop(box).save(os.path.join(out, "%d.png" % n), compress_level=4)
            back = (58, 74, 110, 255) if spirit else (214, 200, 176, 255)
            frames = [frame(i / float(FPS), (360, 480), back).convert("P", palette=Image.ADAPTIVE, colors=128) for i in range(int(FPS * 3.2))]
            frames[0].save(os.path.join(out, "%d.gif" % n), save_all=True, append_images=frames[1:], duration=int(1000 / FPS), loop=0, optimize=False, disposal=2)
            items.append({"png": "%d.png" % n, "gif": "%d.gif" % n, "label": pl.get("label") or "", "of": pl.get("of")})
        except Exception as e:
            print("PERSON-SKIPPED %s" % str(e)[:200], flush=True)
            items.append({"png": None, "gif": None, "label": pl.get("label") or "", "of": pl.get("of")})
            start -= 1                              # (its number stays free for the next one)
    print(json.dumps({"ok": True, "items": items, "motion": "none"}), flush=True)


PLACE_SIZE = (1920, 1080)


def paint_places(plan, out):
    """
    🏞 A place described in words: painted by the same renderer that paints the scenes of a video (render2d), so the
    picture is exactly what a video would show there - the place, the time of day and its light, and every thing
    the description names standing in it. One picture for each way the studio can paint it (plan["places"]).
    <n>.png = the whole picture (what goes into the library as a place), <n>.gif = a small still for the page.
    """
    import tempfile
    import thumbs
    tmp = tempfile.mkdtemp(prefix="avs-place-")
    seen, items = set(), []
    for pl in plan.get("places") or []:
        try:
            img = thumbs.render(tmp, pl.get("bg") or "village", pl.get("time") or "day", pl.get("props") or [], [], {}, 0.6,
                                PLACE_SIZE[0], PLACE_SIZE[1]).convert("RGB")
        except Exception as e:
            print("PLACE-SKIPPED %s: %s" % (pl.get("bg"), str(e)[:160]), flush=True)
            continue
        sig = hashlib.sha1(img.resize((96, 54)).tobytes()).hexdigest()
        if sig in seen:
            continue
        seen.add(sig)
        n = len(items)
        img.save(os.path.join(out, "%d.png" % n), compress_level=4)
        img.resize((640, 360), Image.LANCZOS).convert("P", palette=Image.ADAPTIVE, colors=255).save(os.path.join(out, "%d.gif" % n))
        items.append({"png": "%d.png" % n, "gif": "%d.gif" % n, "label": pl.get("label") or pl.get("bg"), "width": img.width,
                      "height": img.height, "units": None})
        if len(items) >= 6:
            break
    print(json.dumps({"ok": True, "items": items, "motion": "none"}), flush=True)


def main():
    with open(sys.argv[1], encoding="utf-8-sig") as fh:
        plan = json.load(fh)
    out = plan["outDir"]
    os.makedirs(out, exist_ok=True)
    if plan.get("places"):
        paint_places(plan, out)
        return
    if plan.get("people"):
        people_previews(plan, out)
        return
    mo = plan.get("motion") or "none"
    amount, speed = float(plan.get("amount") or 1.0), float(plan.get("speed") or 1.0)
    drawings = []
    for src in plan.get("sources") or []:
        try:
            pic = Image.open(src["png"]).convert("RGBA")
            if src.get("vary"):
                # (the studio's drawing of the user's picture: the same drawing a few ways)
                drawings += [(way, "%s – %s" % (src.get("label") or "Drawing", how), src.get("units")) for way, how in ways_of(pic)]
            else:
                drawings.append((pic, src.get("label") or "Drawing", src.get("units")))
        except Exception:
            continue
    # 🤖 designs of the optional AI (a list of shapes, never a picture): drawn here by the studio's own code
    # (ai_shapes.py), each shown as drawn and with a bold outline
    for des in (plan.get("designs") or [])[:3]:
        try:
            import ai_shapes
            pic = ai_shapes.render(des.get("drawing") or des)
            if pic is None:
                continue
            label = "🤖 " + str(des.get("label") or "designed by the AI, drawn by the studio")[:80]
            drawings += [(way, "%s – %s" % (label, how), None) for way, how in ways_of(pic)[:2]]
        except Exception:
            continue
    tint = plan.get("tint")               # the colour the words name: {"rgb": [r, g, b], "name": "red"}
    for name in plan.get("names") or []:
        # the same thing drawn a few ways: another hand (seed), facing the other way, in evening light
        for seed, time, mirror, how in ((7, "day", False, ""), (23, "day", True, "facing the other way"), (41, "day", False, "another drawing"),
                                         (7, "evening", False, "in evening light")):
            try:
                img = draw_named(name, seed, time, mirror)
            except Exception:
                img = None
            if img is not None:
                if tint and time == "day":
                    # the colour the description asks for comes first; the studio's usual colours stay as a choice
                    try:
                        drawings.append((tinted(img, tuple(tint["rgb"])), "%s – %s%s" % (name, tint.get("name") or "in your colour", ", " + how if how else ""), None))
                    except Exception:
                        pass
                    if seed != 7:
                        continue
                    how = (how + ", " if how else "") + "the studio's usual colours"
                # (drawn at 0.6 pixels a stage unit: that is how tall the thing really stands)
                drawings.append((img, name + (" – " + how if how else ""), None))
    # 👻 ghost characters: each kind the studio can draw, floating in the dark (a still + a moving preview)
    for kind in plan.get("ghosts") or []:
        try:
            drawings.append((ghost_still(kind), GHOSTS.get(kind, kind), None))
        except Exception:
            continue
    seen, items = set(), []
    for img, label, units in drawings:
        box = img.getbbox()
        if box is None:
            continue
        img = img.crop(box)
        if units is None and plan.get("names") and not label.startswith("🤖"):
            units = round(img.height / 0.6, 1)
        sig = hashlib.sha1(img.tobytes()).hexdigest()
        if sig in seen:                       # two ways that came out the same: shown once
            continue
        seen.add(sig)
        n = len(items)
        img.save(os.path.join(out, "%d.png" % n), compress_level=4)
        kind_of = next((k for k, v in GHOSTS.items() if v == label), None) if plan.get("ghosts") else None
        if kind_of:
            ghost_gif(kind_of, os.path.join(out, "%d.gif" % n))
        else:
            preview_gif(img, mo, amount, speed, os.path.join(out, "%d.gif" % n))
        items.append({"png": "%d.png" % n, "gif": "%d.gif" % n, "label": label, "width": img.width, "height": img.height, "units": units})
        if len(items) >= 6:
            break
    print(json.dumps({"ok": True, "items": items, "motion": mo}), flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # one line the website can show
        print("MAKER-ERROR " + str(e)[:300], flush=True)
        sys.exit(1)

"""
Thumbnails of the built-in assets (Phase 2), drawn by the real 2D renderer - the picture in the asset library is
exactly what a video shows:

    python thumbs.py jobs.json

jobs.json = [{"id": "animal:cow", "kind": "animal", "key": "cow", "out": "...\\animal_cow.jpg"}, ...]
kinds: animal, bird (standing in a field / village), environment (the place by day), prop (the object on a plain
background), animation (a man doing the movement), effect (a small scene showing it), character (its saved look,
given as "spec" - the same spec a video plan carries).
Prints "THUMB <id>" for every picture made and "FAIL <id> <reason>" for one that could not be drawn.
"""
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import render2d as r2  # noqa: E402

W, H = 320, 180
MAN = {"name": "Man", "base": "man", "skin": "#c98a55", "top": "#2a8f8f", "bottom": "#f4f1e8", "outfit": "kurta",
       "hair": "short", "extras": ["mustache"]}
RIVER_ANIMALS = {"crocodile", "duck", "crane", "kingfisher", "fish", "rohu", "catla", "hilsa", "punti"}


def scene_for(kind, key, spec=None):
    """(background, time, props, cast, characters, t) for one thumbnail"""
    if kind == "character" and spec:
        # a character (its saved look) standing in the village, an animal character in a field
        animal = (spec.get("base") or "") in r2.ANIMAL_BASES
        return ("field" if animal else "village"), "day", [], [{"id": "a", "action": "idle"}], {"a": spec}, 1.0
    if kind in ("animal", "bird"):
        bg = "river" if key in RIVER_ANIMALS else ("field" if kind == "animal" else "village")
        return bg, "day", [], [{"id": "a", "action": "idle"}], {"a": {"name": key, "base": key}}, 1.0
    if kind == "environment":
        return key, "day", [], [], {}, 0.6
    if kind == "prop":
        return "plain", "day", [{"name": key, "pos": "center", "count": 1}], [], {}, 0.6
    if kind == "animation":
        if key == "fly":     # (the pigeon has the bird rig that flies; the older crow drawing only hops)
            return "village", "day", [], [{"id": "a", "action": "fly"}], {"a": {"name": "Pigeon", "base": "pigeon"}}, 1.0
        return "village", "day", [], [{"id": "a", "action": key}], {"a": MAN}, 1.1
    if kind == "effect":
        return {
            "fireflies": ("forest", "night", [], [], {}, 0.6),
            "fog": ("haunted", "spooky", [], [], {}, 0.6),
            "lampglow": ("village", "night", [{"name": "lamp", "pos": "center", "count": 1}], [], {}, 0.6),
            "moonlight": ("sky", "night", [], [], {}, 0.6),
            "ghosthalo": ("forest", "night", [], [{"id": "a", "action": "idle"}], {"a": {"name": "Ghost", "base": "ghost"}}, 1.6),
            "shiver": ("village", "day", [], [{"id": "a", "action": "scared"}], {"a": MAN}, 1.1),
            "sweat": ("village", "day", [], [{"id": "a", "action": "scared"}], {"a": MAN}, 1.1),
            "tears": ("village", "day", [], [{"id": "a", "action": "cry"}], {"a": MAN}, 1.1),
            "campfire": ("village", "night", [{"name": "campfire", "pos": "center", "count": 1}], [], {}, 0.6),
        }.get(key)
    return None


def render(tmp, bg, time, props, cast, chars, t, w=W, h=H):
    plan = {"fps": 24, "totalFrames": 72, "width": w, "height": h, "mode": "preview", "style": "bangla2d",
            "framesDir": tmp, "bgColor": "#e9e2d0",
            "scenes": [{"start": 0, "end": 3, "background": bg, "time": time, "props": props, "cast": cast, "lines": []}],
            "characters": chars}
    path = os.path.join(tmp, "plan.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(plan, fh)
    return r2.Renderer(r2.Plan(path)).frame(t)


def alone(img):
    """a drawing on a see-through sheet, trimmed to what is drawn and set in the middle of an empty W x H sheet -
    the picture of ONE asset: nothing behind it, nothing beside it"""
    from PIL import Image
    box = img.getchannel("A").point(lambda v: 255 if v > 10 else 0).getbbox()
    sheet = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    if not box:
        return sheet
    cut = img.crop(box)
    k = min((W - 16) / cut.width, (H - 10) / cut.height)
    cut = cut.resize((max(1, int(cut.width * k)), max(1, int(cut.height * k))), Image.LANCZOS)
    sheet.alpha_composite(cut, ((W - cut.width) // 2, (H - cut.height) // 2))
    return sheet


def cast_thumb(tmp, time, cast, chars, t):
    """🧍 a character, an animal, a bird (or a man showing a movement) ALONE: only the renderer's character layer -
    no village, no field, no ground behind it. (They used to be shown standing in a place, so every character in the
    gallery looked as if it came with a background.)"""
    plan = {"fps": 24, "totalFrames": 72, "width": W * 3, "height": H * 3, "mode": "preview", "style": "bangla2d",
            "framesDir": tmp, "bgColor": "#ffffff",
            "scenes": [{"start": 0, "end": 3, "background": "plain", "time": time, "props": [], "cast": cast, "lines": []}],
            "characters": chars}
    path = os.path.join(tmp, "plan.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(plan, fh)
    top = r2.Renderer(r2.Plan(path)).frame(t, True)[2]
    # (the soft shadow on the ground and the faint light round a figure belong to a scene, not to the asset)
    top.putalpha(top.getchannel("A").point(lambda v: 0 if v < 90 else v))
    return alone(top)


def prop_thumb(tmp, bg, time, props, t):
    """an object ALONE: drawn on the plain background with and without it - what differs is the object, everything
    else becomes see-through (it used to be shown on a cream card)"""
    from PIL import ImageChops, ImageFilter
    big_w, big_h = W * 3, H * 3
    with_it = render(tmp, bg, time, props, [], {}, t, big_w, big_h)
    without = render(tmp, bg, time, [], [], {}, t, big_w, big_h)
    mask = ImageChops.difference(with_it.convert("RGB"), without.convert("RGB")).convert("L").point(lambda v: 255 if v > 12 else 0)
    if not mask.getbbox():
        if bg == "plain":
            # nothing drawn on the plain day background (a moon, stars …): show it in a night sky instead
            return prop_thumb(tmp, "sky", "night", props, t)
        return with_it.resize((W, H))
    cut = with_it.convert("RGBA")
    # (the small gaps inside the object - between fence posts, in a wheel - stay part of it; the edge is softened)
    cut.putalpha(mask.filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.MinFilter(7)).filter(ImageFilter.GaussianBlur(0.7)))
    return alone(cut)


def main():
    with open(sys.argv[1], encoding="utf-8-sig") as fh:
        jobs = json.load(fh)
    tmp = tempfile.mkdtemp(prefix="avs-thumbs-")
    for job in jobs:
        try:
            spec = scene_for(job["kind"], job["key"], job.get("spec"))
            if spec is None:
                print("FAIL %s no picture for this kind" % job["id"], flush=True)
                continue
            bg, time, props, cast, chars, t = spec
            if job["kind"] == "prop":
                img = prop_thumb(tmp, bg, time, props, t)
            elif job["kind"] in ("character", "animal", "bird", "animation") and cast:
                img = cast_thumb(tmp, time, cast, chars, t)     # the asset alone - never with a place behind it
            else:
                img = render(tmp, bg, time, props, cast, chars, t)
            os.makedirs(os.path.dirname(job["out"]), exist_ok=True)
            if job["out"].lower().endswith(".png"):
                img.save(job["out"])                             # (see-through where nothing is drawn)
            else:
                # (a .jpg cannot be see-through: an empty white sheet takes the place of "nothing")
                from PIL import Image
                card = Image.new("RGBA", img.size, (255, 255, 255, 255))
                card.alpha_composite(img.convert("RGBA"))
                card.convert("RGB").save(job["out"], quality=90)
            print("THUMB %s" % job["id"], flush=True)
        except Exception as e:  # one bad item does not stop the others
            print("FAIL %s %s" % (job["id"], str(e).replace("\n", " ")[:200]), flush=True)


if __name__ == "__main__":
    main()

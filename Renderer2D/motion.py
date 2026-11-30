"""
🎞 What an asset DOES: the small movements an object of the library can have - a flag that sways, a boat that bobs,
a lamp that flickers, a wheel that turns, a bell that swings. Plain picture arithmetic (rotate / move / scale /
brighten the object's picture a little, frame by frame); no AI.

An asset made with "🎨 Create an asset" keeps its movement in a small file next to its picture:
    image.png  +  image.motion.json   {"motion": "sway", "amount": 1.0, "speed": 1.0}
The renderer (render2d.py) draws such an object anew in every frame with frame(); the asset maker uses the same
function for its previews, so the preview is exactly what a video shows.
"""
import json
import math
import os

from PIL import Image, ImageEnhance

# id -> what it looks like (shown to the user)
MOTIONS = {
    "none": "stands still",
    "sway": "sways gently from the ground up (a tree, a plant, a flag pole)",
    "swing": "swings from where it hangs (a bell, a lantern, a swing)",
    "bob": "bobs up and down on the water (a boat, a float)",
    "float": "floats in the air, drifting a little (a kite, a cloud, a spirit)",
    "spin": "turns round and round (a wheel, a fan, a top)",
    "flicker": "flickers and glows (a lamp, a fire, a candle)",
    "pulse": "grows and shrinks a little, like breathing (a glowing thing, a heart)",
    "bounce": "bounces on the ground (a ball)",
    "shake": "shakes / trembles (an engine running, something rattling)",
    "drift": "moves slowly to and fro across the ground (a cart, a boat passing)",
}


def read(image_path):
    """the movement kept next to an asset's picture: (motion id, amount, speed) - ("none", 1, 1) when it has none"""
    try:
        with open(os.path.splitext(image_path)[0] + ".motion.json", encoding="utf-8") as fh:
            d = json.load(fh)
        m = str(d.get("motion") or "none").lower()
        if m not in MOTIONS:
            m = "none"
        return m, max(0.2, min(3.0, float(d.get("amount") or 1.0))), max(0.2, min(3.0, float(d.get("speed") or 1.0)))
    except Exception:
        return "none", 1.0, 1.0


def height_of(image_path):
    """how tall the object stands, in stage units (a person is about 900) - None when its file does not say: then it
    stands as tall as any imported object (scenery.IMAGE_PROP_H)"""
    try:
        with open(os.path.splitext(image_path)[0] + ".motion.json", encoding="utf-8") as fh:
            h = float(json.load(fh).get("height") or 0)
        return h if 20 <= h <= 2400 else None
    except Exception:
        return None


def write(image_path, motion, amount=1.0, speed=1.0, height=None):
    d = {"motion": motion if motion in MOTIONS else "none", "amount": amount, "speed": speed}
    if height:
        d["height"] = height
    with open(os.path.splitext(image_path)[0] + ".motion.json", "w", encoding="utf-8") as fh:
        json.dump(d, fh)


def pad_of(img):
    """room round the picture so that a turned or grown picture is not cut off"""
    return int(max(img.size) * 0.3) + 4


def frame(img, motion, t, amount=1.0, speed=1.0):
    """
    The object's picture at time t (seconds). Returns (picture, dx, dy): the picture (RGBA, padded by pad_of(img) on
    every side - same size at every t) and how far it is moved, as parts of its own width / height (dx > 0 = right,
    dy > 0 = down). The bottom centre of the unpadded picture is where the object stands.
    """
    if motion not in MOTIONS or motion == "none":
        return img, 0.0, 0.0
    w, h = img.size
    pad = pad_of(img)
    big = Image.new("RGBA", (w + 2 * pad, h + 2 * pad), (0, 0, 0, 0))
    big.paste(img, (pad, pad))
    cx, top, bottom, mid = pad + w / 2.0, pad, pad + h, pad + h / 2.0
    a, ph = amount, t * speed
    dx = dy = 0.0
    if motion == "sway":
        ang = 2.2 * a * math.sin(ph * 1.5) + 0.7 * a * math.sin(ph * 3.4 + 1.0)
        big = big.rotate(ang, resample=Image.BICUBIC, center=(cx, bottom))
    elif motion == "swing":
        ang = 9.0 * a * math.sin(ph * 2.2)
        big = big.rotate(ang, resample=Image.BICUBIC, center=(cx, top))
    elif motion == "bob":
        dy = 0.035 * a * math.sin(ph * 1.9)
        big = big.rotate(1.6 * a * math.sin(ph * 1.9 + 1.3), resample=Image.BICUBIC, center=(cx, bottom))
    elif motion == "float":
        dy = -0.05 * a * (1 + math.sin(ph * 1.3)) / 2 - 0.02
        dx = 0.03 * a * math.sin(ph * 0.8)
        big = big.rotate(2.0 * a * math.sin(ph * 1.1), resample=Image.BICUBIC, center=(cx, mid))
    elif motion == "spin":
        big = big.rotate(-(ph * 90.0 * a) % 360.0, resample=Image.BICUBIC, center=(cx, mid))
    elif motion == "flicker":
        k = 1.0 + a * (0.10 * math.sin(ph * 9.0) + 0.07 * math.sin(ph * 23.0 + 0.7) + 0.05 * math.sin(ph * 37.0 + 2.1))
        alpha = big.getchannel("A")
        big = ImageEnhance.Brightness(big.convert("RGB")).enhance(max(0.6, k)).convert("RGBA")
        big.putalpha(alpha)
    elif motion == "pulse":
        k = 1.0 + 0.045 * a * math.sin(ph * 2.4)
        sw, sh = max(1, int(round(big.width * k))), max(1, int(round(big.height * k)))
        grown = big.resize((sw, sh), Image.BICUBIC)
        out = Image.new("RGBA", big.size, (0, 0, 0, 0))
        # (it grows from its foot: the bottom centre stays where it stands; what grows past the edge is in the padding)
        out.paste(grown, (int(round(cx - cx * k)), int(round(bottom - bottom * k))))
        big = out
    elif motion == "bounce":
        dy = -0.45 * a * abs(math.sin(ph * 3.0))
    elif motion == "shake":
        dx = 0.012 * a * math.sin(ph * 31.0)
        dy = 0.010 * a * math.sin(ph * 27.0 + 1.0)
    elif motion == "drift":
        dx = 0.6 * a * math.sin(ph * 0.55)
        dy = 0.01 * a * math.sin(ph * 4.0)
    return big, dx, dy

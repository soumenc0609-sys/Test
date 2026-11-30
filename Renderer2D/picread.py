"""📐 Reads an attached picture: what is in it, as far as colours and layout can tell (plain arithmetic, no AI).

    python picread.py picture.jpg      → one line of JSON

Found: the time of day, the sky and the horizon, green fields, trees, water (and on which side), houses / roofs,
fires, lamps, the moon, mist, a picture that glows red all over. From these: the place (village / field / forest) and
the objects to put into the scene, each on the side where the picture has it. NOT found: who the people are, what they
do, faces, animals, things without a colour of their own - those come from the words of the line and the 🖼 picture
box.
"""
import json
import sys

from PIL import Image, ImageFilter, ImageOps, ImageStat

GW, GH = 96, 54


def blobs(mask):
    """connected groups of marked cells: [(size, mean x 0..1, mean y 0..1, width, height)]"""
    seen, out = set(), []
    for start in [i for i, m in enumerate(mask) if m]:
        if start in seen:
            continue
        stack, cells = [start], []
        seen.add(start)
        while stack:
            c = stack.pop()
            cells.append(c)
            x, y = c % GW, c // GW
            for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                n = ny * GW + nx
                if 0 <= nx < GW and 0 <= ny < GH and mask[n] and n not in seen:
                    seen.add(n)
                    stack.append(n)
        xs, ys = [c % GW for c in cells], [c // GW for c in cells]
        out.append((len(cells), (sum(xs) / len(xs) + 0.5) / GW, (sum(ys) / len(ys) + 0.5) / GH,
                    max(xs) - min(xs) + 1, max(ys) - min(ys) + 1))
    return sorted(out, reverse=True)


def side(x):
    return "left" if x < 0.4 else "right" if x > 0.6 else "center"


def read(path):
    src = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    im = src.resize((GW, GH), Image.BILINEAR)
    raw = im.tobytes()
    rgb = [(raw[i], raw[i + 1], raw[i + 2]) for i in range(0, len(raw), 3)]
    hsv = im.convert("HSV")
    H, S, V = (list(hsv.getchannel(c).tobytes()) for c in "HSV")
    E = list(src.resize((GW * 2, GH * 2), Image.BILINEAR).convert("L").filter(ImageFilter.FIND_EDGES)
             .resize((GW, GH), Image.BOX).tobytes())
    n = GW * GH
    lum = sum(ImageStat.Stat(im).mean) / 3
    sat = sum(S) / n
    dark = lum < 82
    # (a yellow evening sky is not green: green has at least as much green as red in it)
    green_cell = [34 <= H[i] <= 110 and S[i] > 55 and V[i] > 40 and rgb[i][1] >= rgb[i][2] and rgb[i][1] >= rgb[i][0] * 0.85
                  for i in range(n)]
    for i in range(n):                           # (the edge finder marks the picture's own border: not an edge)
        if i < GW or i >= n - GW or i % GW in (0, GW - 1):
            E[i] = 0

    # ---- the sky: from the top of each column down to the first thing that is not smooth, bright air
    sky_h = []
    for x in range(GW):
        y = 0
        while y < GH and not dark:
            i = y * GW + x
            if E[i] > 22 or green_cell[i] or V[i] < 95 or (S[i] > 150 and not (H[i] < 40 or 130 < H[i] < 180)):
                break
            y += 1
        sky_h.append(y)
    sky_frac = sum(sky_h) / n
    has_sky = sky_frac > 0.06
    horizon = sorted(sky_h)[GW // 2] if has_sky else 0
    sky_cells = [y * GW + x for x in range(GW) for y in range(sky_h[x])]
    sky_rgb = tuple(sum(rgb[i][c] for i in sky_cells) / len(sky_cells) for c in range(3)) if sky_cells else (0, 0, 0)
    top = ImageStat.Stat(im.crop((0, 0, GW, GH // 3))).mean
    warm_top = top[0] > top[2] * 1.25 and top[0] > 120
    r, g, b = ImageStat.Stat(im).mean
    time = "night" if dark else "evening" if lum < 150 and (warm_top or (r > b * 1.35 and lum < 125)) else "day"

    below = [i for i in range(n) if (i // GW) >= sky_h[i % GW]]
    nb = max(1, len(below))

    # ---- green: smooth = fields / grass, rough = leaves
    green = sum(1 for i in below if green_cell[i]) / n
    fields = sum(1 for i in below if green_cell[i] and E[i] < 30) / n
    leaves = [green_cell[i] and E[i] >= 30 for i in range(n)]
    canopy = sum(1 for i in range(n) if leaves[i] and has_sky and (i // GW) <= horizon + 8) / n

    # ---- water: smooth, pale, the colour of the sky above it (or blue), under the horizon
    water = [False] * n
    sky_hue = sorted(H[i] for i in sky_cells)[len(sky_cells) // 2] if sky_cells else 0
    if not dark and has_sky:
        for i in below:
            if green_cell[i] or E[i] >= 80 or (i // GW) < horizon + 2:
                continue
            d = sum((rgb[i][c] - sky_rgb[c]) ** 2 for c in range(3)) ** 0.5
            # (the sky seen in the water: paler and a little darker than the sky itself, never strongly coloured)
            if ((d < 110 or abs(H[i] - sky_hue) <= 14) and S[i] < 80 and 95 < V[i] < 235) or (115 <= H[i] <= 175 and 40 < S[i] < 170 and V[i] > 80 and E[i] < 30):
                water[i] = True
    wb = [bl for bl in blobs(water) if bl[0] >= n * 0.008]
    water_frac = sum(bl[0] for bl in wb) / n

    # ---- houses: warm, textured (tiles, thatch, walls) in a picture with daylight
    build = [False] * n
    if not dark:
        for i in below:
            if 5 <= H[i] <= 32 and 55 < S[i] < 215 and V[i] > 85 and E[i] >= 30:
                build[i] = True
    bb = [bl for bl in blobs(build) if bl[0] >= 8]
    build_frac = sum(bl[0] for bl in bb) / n

    # ---- lights in a dark picture: fires (orange / yellow), lamps (red or pale), the moon
    # (a light shines where it is dark around it: a sunlit roof or a sunset sky is not a fire)
    small_v = Image.frombytes("L", (GW, GH), bytes(V)).filter(ImageFilter.BoxBlur(4)).tobytes()
    fire = [lum < 135 and V[i] > 175 and S[i] > 110 and 8 <= H[i] <= 40 and small_v[i] < 105 for i in range(n)]
    red = [V[i] > 120 and S[i] > 150 and (H[i] <= 7 or H[i] >= 244) for i in range(n)]
    red_frac = sum(red) / n
    fires = [bl for bl in blobs(fire) if 1 <= bl[0] <= n * 0.03] if dark and red_frac < 0.25 else []
    lamps = [bl for bl in blobs(red) if 2 <= bl[0] <= n * 0.012] if lum < 135 and red_frac < 0.25 else []
    if len(lamps) >= 2 and len(fires) <= 1:
        lamps, fires = lamps + fires, []               # one more lantern among lanterns, not a fire
    moon = None
    if dark or lum < 110:
        pale = [V[i] > 205 and S[i] < 70 and (i // GW) < GH * 0.45 for i in range(n)]
        for bl in blobs(pale):
            if n * 0.001 <= bl[0] <= n * 0.03 and 0.5 <= bl[3] / max(1, bl[4]) <= 2.0:
                moon = bl
                break
    mist = max(0.0, min(1.0, (100 - lum) / 40.0)) * (1.0 if sat < 150 else 0.6)

    # ---- the place and the objects
    place = None
    if not dark:
        if build_frac >= 0.035:
            place = "village"
        elif green >= 0.45 and fields >= green * 0.5:
            place = "field"
        elif green >= 0.4:
            place = "forest"
    props, seen = [], set()

    def add(name, x=None):
        if name not in seen:
            seen.add(name)
            props.append({"name": name, "pos": side(x) if x is not None else "auto"})

    if wb:
        big = wb[0]
        long_thin = max(big[3], big[4]) >= 2.2 * max(1, min(big[3], big[4])) or water_frac < 0.08
        add("canal" if long_thin and water_frac < 0.14 else "river" if water_frac >= 0.14 else "pond", big[1])
    if canopy >= 0.02:
        tb = [bl for bl in blobs(leaves) if bl[0] >= 6]
        add("tree", tb[0][1] if tb else None)
    if bb and place != "village":
        add("hut", bb[0][1])
    for bl in fires[:1]:
        add("campfire", bl[1])
    if lamps and not fires:
        add("lamp", lamps[0][1])
    if moon:
        add("moon")
    if mist > 0.45:
        add("fog")

    # ---- in words (for the log and the page)
    seen_txt = []
    seen_txt.append({"night": "a dark picture (night)", "evening": "warm low light (evening)", "day": "daylight"}[time])
    if has_sky:
        seen_txt.append("sky over the top %d %%" % round(sky_frac * 100))
    if green >= 0.08:
        seen_txt.append("%d %% green (%s)" % (round(green * 100), "fields / grass" if fields >= green * 0.5 else "leaves, bushes"))
    if wb:
        seen_txt.append("water on the %s" % side(wb[0][1]).replace("center", "middle"))
    if bb:
        seen_txt.append("houses / roofs (%d %% of the picture), most on the %s" % (round(build_frac * 100), side(bb[0][1]).replace("center", "middle")))
    if canopy >= 0.02:
        seen_txt.append("trees against the sky")
    if fires:
        seen_txt.append("%d fire(s) / flame(s)" % len(fires))
    if lamps:
        seen_txt.append("%d red lamp(s)" % len(lamps))
    if moon:
        seen_txt.append("the moon")
    if mist > 0.45:
        seen_txt.append("mist / smoke")
    if red_frac >= 0.25:
        seen_txt.append("glows red all over")
    return {"time": time, "place": place, "props": props, "lum": round(lum, 1), "sky": round(sky_frac, 3),
            "green": round(green, 3), "water": round(water_frac, 3), "buildings": round(build_frac, 3),
            "fires": len(fires), "lamps": len(lamps), "moon": bool(moon), "mist": round(mist, 2), "red": round(red_frac, 3),
            "summary": ", ".join(seen_txt)}


if __name__ == "__main__":
    try:
        print(json.dumps(read(sys.argv[1])), flush=True)
    except Exception as ex:                     # an unreadable picture: nothing is taken from it
        print(json.dumps({"error": str(ex)}), flush=True)

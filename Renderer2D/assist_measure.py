"""
Measurements for the 🩺 video enhancement assistant (rule-based, offline):

    python assist_measure.py jobs.json

jobs.json = {"frames": [{"id": "s0_1", "file": "f.png"}, ...],          finished-video frames
             "layers": [{"id": "s0", "bg": "bg.jpg", "ch": "ch.png"}],  a frame's background + characters (2D)
             "audio":  {"wav": "a.wav", "speech": [[start, end], ...]}}  mono 16-bit, the line times
Prints one JSON object: {"frames": {id: stats}, "layers": {id: stats}, "audio": stats}

frame stats: brightness, contrast, saturation, warmth (red over blue), sharpness (mean |Laplacian| of the brightness),
detail (share of pixels on an edge) - all 0..1.
layer stats: coverage (share of the picture that is character), char / ring brightness and warmth (the ring = the
background right around the characters), contrast between them.
audio stats: speech level and the level between the lines (dBFS, RMS of 50 ms steps).
"""
import array
import json
import math
import sys
import wave

from PIL import Image, ImageChops, ImageFilter, ImageStat


def frame_stats(path):
    im = Image.open(path).convert("RGB")
    if im.width > 640:
        im = im.resize((640, int(im.height * 640 / im.width)))
    r, g, b = im.split()
    lum = im.convert("L")
    st = ImageStat.Stat(lum)
    hsv = im.convert("HSV")
    sat = ImageStat.Stat(hsv.getchannel("S")).mean[0] / 255
    warm = (ImageStat.Stat(r).mean[0] - ImageStat.Stat(b).mean[0]) / 255
    lap = lum.filter(ImageFilter.Kernel((3, 3), (0, 1, 0, 1, -4, 1, 0, 1, 0), scale=1, offset=128))
    sharp = sum(abs(v - 128) * c for v, c in enumerate(lap.histogram())) / (lum.width * lum.height) / 255
    edges = lum.filter(ImageFilter.FIND_EDGES).point(lambda v: 255 if v > 40 else 0)
    detail = ImageStat.Stat(edges).mean[0] / 255
    return {"brightness": round(st.mean[0] / 255, 4), "contrast": round(st.stddev[0] / 255, 4), "saturation": round(sat, 4),
            "warmth": round(warm, 4), "sharpness": round(sharp, 4), "detail": round(detail, 4)}


def masked_mean(img, mask):
    """mean of each band of img where mask is on (None when the mask is empty)"""
    if mask.getbbox() is None:
        return None
    return ImageStat.Stat(img, mask).mean


def layer_stats(bg_path, ch_path):
    bg = Image.open(bg_path).convert("RGB")
    ch = Image.open(ch_path).convert("RGBA")
    if ch.size != bg.size:
        ch = ch.resize(bg.size)
    alpha = ch.getchannel("A")
    mask = alpha.point(lambda v: 255 if v > 160 else 0)
    w, h = mask.size
    cover = ImageStat.Stat(mask).mean[0] / 255
    if cover < 0.002:
        return {"coverage": round(cover, 4)}
    grow = max(3, int(min(w, h) * 0.04)) | 1
    ring = ImageChops.subtract(mask.filter(ImageFilter.MaxFilter(grow)), mask)
    c = masked_mean(ch.convert("RGB"), mask)
    rg = masked_mean(bg, ring) or masked_mean(bg, ImageChops.invert(mask))
    cl = (0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]) / 255
    rl = (0.2126 * rg[0] + 0.7152 * rg[1] + 0.0722 * rg[2]) / 255
    return {"coverage": round(cover, 4), "charBrightness": round(cl, 4), "ringBrightness": round(rl, 4),
            "contrast": round(abs(cl - rl), 4), "charWarmth": round((c[0] - c[2]) / 255, 4),
            "ringWarmth": round((rg[0] - rg[2]) / 255, 4)}


def db(x):
    return 20 * math.log10(max(x, 1e-6) / 32768.0)


def audio_stats(wav_path, speech):
    w = wave.open(wav_path, "rb")
    rate, ch, sw, n = w.getframerate(), w.getnchannels(), w.getsampwidth(), w.getnframes()
    data = w.readframes(n)
    w.close()
    if sw != 2:
        return {}
    a = array.array("h")
    a.frombytes(data)
    if sys.byteorder == "big":
        a.byteswap()
    if ch > 1:
        a = a[::ch]
    step = max(1, rate // 20)        # 50 ms
    levels = []
    for i in range(0, len(a) - step, step):
        seg = a[i:i + step]
        levels.append((i / rate, math.sqrt(sum(x * x for x in seg[::2]) / max(1, len(seg[::2])))))
    in_speech = lambda t: any(s <= t <= e for s, e in speech)
    near_speech = lambda t: any(s - 0.12 <= t <= e + 0.12 for s, e in speech)
    total = len(a) / rate
    sp = sorted(l for t, l in levels if in_speech(t))
    # "between the lines": every moment not right at a line (the music / effects alone), away from the fade in / out
    gaps = sorted(l for t, l in levels if not near_speech(t) and 0.5 < t < total - 0.6)
    med = lambda xs: xs[len(xs) // 2] if xs else 0.0
    return {"speechDb": round(db(med(sp)), 1) if sp else None, "gapDb": round(db(med(gaps)), 1) if gaps else None,
            "gapLoudDb": round(db(gaps[int(len(gaps) * 0.9)]), 1) if gaps else None,
            "speechSteps": len(sp), "gapSteps": len(gaps)}


def read_mono(path, step):
    """every `step`-th sample of the first channel (16-bit WAV) and the rate"""
    w = wave.open(path, "rb")
    rate, ch, sw, n = w.getframerate(), w.getnchannels(), w.getsampwidth(), w.getnframes()
    data = w.readframes(n)
    w.close()
    if sw != 2:
        raise ValueError("not 16-bit")
    a = array.array("h")
    a.frombytes(data)
    if sys.byteorder == "big":
        a.byteswap()
    return a[::ch * step], rate / step


def stems_stats(voices, music, speech):
    """the editing package's separate tracks: the voices' level while they speak and the music's own level (dBFS) -
    the change to the music track is worked out from these, because that is the track the copy changes"""
    step = 4
    vs = [read_mono(v, step) for v in voices]
    rate = vs[0][1]
    n = max(len(v[0]) for v in vs)
    win = max(1, int(rate * 0.05))
    vlev = []
    for i in range(0, n - win, win):
        t = i / rate
        if not any(s <= t <= e for s, e in speech):
            continue
        acc = 0.0
        for v, _ in vs:
            seg = v[i:i + win]
            acc += sum(x * x for x in seg) / max(1, len(seg))
        vlev.append(math.sqrt(acc))
    m, mrate = read_mono(music, step)
    mwin = max(1, int(mrate * 0.05))
    mlev = sorted(math.sqrt(sum(x * x for x in m[i:i + mwin]) / mwin) for i in range(0, len(m) - mwin, mwin))
    mlev = [x for x in mlev if db(x) > -60]
    vlev.sort()
    med = lambda xs: xs[len(xs) // 2] if xs else 0.0
    return {"stemVoiceDb": round(db(med(vlev)), 1) if vlev else None, "stemMusicDb": round(db(med(mlev)), 1) if mlev else None}


def main():
    with open(sys.argv[1], encoding="utf-8-sig") as fh:
        jobs = json.load(fh)
    out = {"frames": {}, "layers": {}, "audio": {}}
    for f in jobs.get("frames", []):
        try:
            out["frames"][f["id"]] = frame_stats(f["file"])
        except Exception as e:
            out["frames"][f["id"]] = {"error": str(e)}
    for l in jobs.get("layers", []):
        try:
            out["layers"][l["id"]] = layer_stats(l["bg"], l["ch"])
        except Exception as e:
            out["layers"][l["id"]] = {"error": str(e)}
    au = jobs.get("audio")
    if au and au.get("wav"):
        try:
            out["audio"] = audio_stats(au["wav"], sorted(tuple(x) for x in au.get("speech", [])))
        except Exception as e:
            out["audio"] = {"error": str(e)}
    st = jobs.get("stems")
    if st and st.get("voices") and st.get("music"):
        try:
            out["audio"].update(stems_stats(st["voices"], st["music"], sorted(tuple(x) for x in (au or {}).get("speech", []))))
        except Exception as e:
            out["audio"]["stemsError"] = str(e)
    print(json.dumps(out))


if __name__ == "__main__":
    main()

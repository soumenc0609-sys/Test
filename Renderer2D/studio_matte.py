"""🪄 Background removal for videos and pictures with small, free models that run on this PC (no internet service, no
account – only a one-time download of the model file):

  people  – MediaPipe selfie segmentation (Apache-2.0). Comes with the MediaPipe the website already installs for photo
            analysis. ~3 ms a frame; finds people and drawn (cartoon) characters.
  object  – U²-Net small, "u2netp" (Apache-2.0, 4.4 MB): the main thing in the picture (a character, an animal, a cart …).
  detail  – ISNet general (DIS, Apache-2.0, 170 MB): the most exact outline, slow (~1 s a frame on this PC).
  both    – people + object together (people the small model misses, objects that are not people).

The model files are the ones the rembg project publishes; they are downloaded once into the website's
App_Data/matting-models and checked by their SHA-256 before use.

The model's soft mask is made firm and then snapped to the picture's own edges with a colour guided filter (He et al.),
and smoothed from frame to frame (not across a cut) so the outline does not flicker. A video's cut-out is made once for
the part of the video a clip uses and kept as a small lossless grey video (FFV1); the export and the preview read it.
"""
import hashlib
import json
import math
import os
import subprocess
import time
import urllib.request

import cv2
import numpy as np

RELEASE = "https://github.com/danielgatis/rembg/releases/download/v0.0.0/"
MODELS = {
    "people": {"kind": "mediapipe", "name": "People & characters (fast)"},
    "object": {"kind": "onnx", "file": "u2netp.onnx", "mb": 4.4, "size": 320, "mean": (0.485, 0.456, 0.406), "std": (0.229, 0.224, 0.225),
               "sha256": "309c8469258dda742793dce0ebea8e6dd393174f89934733ecc8b14c76f4ddd8", "name": "Main object (small model)"},
    "detail": {"kind": "onnx", "file": "isnet-general-use.onnx", "mb": 170, "size": 1024, "mean": (0.5, 0.5, 0.5), "std": (1.0, 1.0, 1.0),
               "sha256": "60920e99c45464f2ba57bee2ad08c919a52bbf852739e96947fbb4358c0d964a", "name": "Detailed objects (big model, slow)"},
    "both": {"kind": "union", "of": ("people", "object"), "name": "People and objects"},
}


def log(*a):
    import sys
    print(*a, file=sys.stderr, flush=True)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def ensure_model(name, models_dir, say=print):
    """the model's file (downloaded once, checked by its SHA-256)"""
    m = MODELS[name]
    path = os.path.join(models_dir, m["file"])
    if os.path.exists(path) and os.path.getsize(path) > 1000:
        return path
    os.makedirs(models_dir, exist_ok=True)
    part = path + ".part"
    say("DOWNLOAD 0 %d" % int(m["mb"] * 1048576))
    req = urllib.request.Request(RELEASE + m["file"], headers={"User-Agent": "AnimatedVideoStudio"})
    with urllib.request.urlopen(req, timeout=60) as r, open(part, "wb") as out:
        total = int(r.headers.get("Content-Length") or m["mb"] * 1048576)
        got, last = 0, 0.0
        while True:
            b = r.read(1 << 20)
            if not b:
                break
            out.write(b)
            got += len(b)
            if time.time() - last > 0.5:
                say("DOWNLOAD %d %d" % (got, total))
                last = time.time()
    if sha256(part) != m["sha256"]:
        os.remove(part)
        raise RuntimeError("the downloaded model %s is not the expected file (checksum) – not used" % m["file"])
    os.replace(part, path)
    say("DOWNLOAD %d %d" % (total, total))
    return path


class Segmenter:
    """frame (RGB uint8) → soft mask 0..1 at the frame's size"""

    def __init__(self, name, models_dir, say=print):
        self.name = name
        self.parts = []
        for n in (MODELS[name]["of"] if MODELS[name]["kind"] == "union" else (name,)):
            k = MODELS[n]["kind"]
            if k == "mediapipe":
                import mediapipe as mp
                self.parts.append(("mp", {0: mp.solutions.selfie_segmentation.SelfieSegmentation(model_selection=0),
                                          1: mp.solutions.selfie_segmentation.SelfieSegmentation(model_selection=1)}))
            else:
                import onnxruntime as ort
                so = ort.SessionOptions()
                so.intra_op_num_threads = max(1, min(8, (os.cpu_count() or 2) - 1))
                so.log_severity_level = 3
                s = ort.InferenceSession(ensure_model(n, models_dir, say), so, providers=["CPUExecutionProvider"])
                self.parts.append(("onnx", (s, s.get_inputs()[0].name, MODELS[n])))

    def __call__(self, rgb):
        h, w = rgb.shape[:2]
        out = None
        for kind, p in self.parts:
            if kind == "mp":
                # the "landscape" model for wide pictures, the square one otherwise
                m = p[1 if w > h * 1.2 else 0].process(np.ascontiguousarray(rgb)).segmentation_mask
                m = cv2.resize(np.asarray(m, np.float32), (w, h), interpolation=cv2.INTER_LINEAR)
            else:
                s, inp, cfg = p
                sz = cfg["size"]
                x = cv2.resize(rgb, (sz, sz), interpolation=cv2.INTER_AREA).astype(np.float32)
                x /= max(float(x.max()), 1e-6)
                x = (x - np.float32(cfg["mean"])) / np.float32(cfg["std"])
                y = s.run(None, {inp: x.transpose(2, 0, 1)[None].astype(np.float32)})[0][0, 0]
                y = (y - y.min()) / max(1e-6, float(y.max() - y.min()))
                m = cv2.resize(y.astype(np.float32), (w, h), interpolation=cv2.INTER_LINEAR)
            out = m if out is None else np.maximum(out, m)
        return np.clip(out, 0, 1)

    def close(self):
        for kind, p in self.parts:
            if kind == "mp":
                for s in p.values():
                    s.close()


def guided(I, p, r, eps):
    """colour guided filter (He, Sun, Tang): the mask p takes the edges of the picture I (float 0..1)"""
    k = (2 * r + 1, 2 * r + 1)
    box = lambda x: cv2.boxFilter(x, -1, k, normalize=True, borderType=cv2.BORDER_REFLECT)
    mI = box(I)
    mp = box(p)
    cov = box(I * p[..., None]) - mI * mp[..., None]
    v = {}
    for i in range(3):
        for j in range(i, 3):
            v[i, j] = box(I[..., i] * I[..., j]) - mI[..., i] * mI[..., j]
    a11, a12, a13 = v[0, 0] + eps, v[0, 1], v[0, 2]
    a22, a23, a33 = v[1, 1] + eps, v[1, 2], v[2, 2] + eps
    i11 = a22 * a33 - a23 * a23
    i12 = a13 * a23 - a12 * a33
    i13 = a12 * a23 - a13 * a22
    i22 = a11 * a33 - a13 * a13
    i23 = a12 * a13 - a11 * a23
    i33 = a11 * a22 - a12 * a12
    det = a11 * i11 + a12 * i12 + a13 * i13
    a0 = (i11 * cov[..., 0] + i12 * cov[..., 1] + i13 * cov[..., 2]) / det
    a1 = (i12 * cov[..., 0] + i22 * cov[..., 1] + i23 * cov[..., 2]) / det
    a2 = (i13 * cov[..., 0] + i23 * cov[..., 1] + i33 * cov[..., 2]) / det
    b = mp - a0 * mI[..., 0] - a1 * mI[..., 1] - a2 * mI[..., 2]
    return box(a0) * I[..., 0] + box(a1) * I[..., 1] + box(a2) * I[..., 2] + box(b)


def refine(rgb, m):
    """the model's soft mask → firm, then snapped to the picture's own edges (a thin band only, so dark hair on a dark
    sky keeps a clean line instead of a smudge)"""
    h = rgb.shape[0]
    u = np.clip((m - 0.4) / 0.2, 0, 1)
    u = u * u * (3 - 2 * u)
    r = max(1, int(round(2 * h / 720)))
    return np.clip(guided(rgb.astype(np.float32) * (1 / 255.0), u.astype(np.float32), r, 1e-4), 0, 1)


def picture(src, dst, model, models_dir):
    """a picture → a see-through PNG (the subject kept)"""
    from PIL import Image
    im = Image.open(src).convert("RGBA")
    a0 = np.asarray(im)
    rgb = np.ascontiguousarray(a0[..., :3])
    seg = Segmenter(model, models_dir)
    try:
        m = refine(rgb, seg(rgb))
    finally:
        seg.close()
    alpha = np.minimum((m * 255 + 0.5).astype(np.uint8), a0[..., 3])
    Image.fromarray(np.dstack([rgb, alpha]), "RGBA").save(dst)
    print(json.dumps({"ok": True, "method": "ai-" + model, "kept": round(float((alpha > 128).mean()), 3)}), flush=True)


def video(src, out, model, models_dir, t0, t1, ff, max_h=1080):
    """the cut-out of a video from t0 to t1 (seconds of the file) → out (.mkv, grey FFV1) + out.json (where it starts)"""
    import av
    c = av.open(src)
    s = c.streams.video[0]
    s.thread_type = "AUTO"
    tb = float(s.time_base)
    st = float(s.start_time * tb) if s.start_time is not None else 0.0
    fps = float(s.average_rate or s.guessed_rate or 30) or 30.0
    n_want = max(1, int(math.ceil((t1 - t0) * fps)))
    seg = Segmenter(model, models_dir)
    c.seek(max(0, int((t0 + st) / tb)), stream=s, backward=True, any_frame=False)
    proc = None
    first, n, prev_m, prev_small = None, 0, None, None
    W = H = 0
    t_start = time.time()
    try:
        for fr in c.decode(s):
            ft = float(fr.pts * tb) - st if fr.pts is not None else (first or t0) + n / fps
            if ft + 0.5 / fps <= t0:
                continue
            if ft > t1 + 0.5 / fps or n >= n_want + 1:
                break
            rgb = fr.to_ndarray(format="rgb24")
            if rgb.shape[0] > max_h:
                rgb = cv2.resize(rgb, (int(round(rgb.shape[1] * max_h / rgb.shape[0])) // 2 * 2, max_h), interpolation=cv2.INTER_AREA)
            if proc is None:
                first = ft
                H, W = rgb.shape[:2]
                proc = subprocess.Popen([ff, "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray",
                                         "-s", "%dx%d" % (W, H), "-r", "%.6f" % fps, "-i", "-", "-c:v", "ffv1", "-level", "3",
                                         "-pix_fmt", "gray", out + ".part.mkv"], stdin=subprocess.PIPE, stderr=subprocess.PIPE)
            m = seg(rgb)
            # steadier outline: lean on the last frame while the picture hardly changes (never across a cut)
            small = cv2.resize(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY), (64, 36), interpolation=cv2.INTER_AREA).astype(np.float32)
            if prev_m is not None and float(np.abs(small - prev_small).mean()) < 12:
                m = 0.65 * m + 0.35 * prev_m
            prev_m, prev_small = m, small
            a = (refine(rgb, m) * 255 + 0.5).astype(np.uint8)
            proc.stdin.write(a.tobytes())
            n += 1
            if n % 5 == 0 or n == 1:
                print("PROGRESS %d %d %.1f" % (n, n_want, time.time() - t_start), flush=True)
        if proc is None:
            raise RuntimeError("no picture in that part of the video")
        proc.stdin.close()
        err = proc.stderr.read().decode("utf-8", "replace")
        if proc.wait() != 0:
            raise RuntimeError("saving the cut-out failed: " + err[-800:])
        proc = None
        os.replace(out + ".part.mkv", out)
    finally:
        seg.close()
        c.close()
        if proc is not None:
            try:
                proc.kill()
            except OSError:
                pass
        if os.path.exists(out + ".part.mkv"):
            try:
                os.remove(out + ".part.mkv")
            except OSError:
                pass
    info = {"t0": round(first, 6), "fps": fps, "frames": n, "w": W, "h": H, "model": model, "source": os.path.basename(src),
            "seconds": round(time.time() - t_start, 1)}
    with open(out + ".json", "w", encoding="utf-8") as fh:
        json.dump(info, fh)
    print("PROGRESS %d %d %.1f" % (n, n, time.time() - t_start), flush=True)
    print("MATTE " + json.dumps(info), flush=True)
    return info


# ---------------------------------------------------------------------------- used by the export / preview
_INFO = {}


def info_of(path):
    v = _INFO.get(path)
    st = os.path.getmtime(path) if os.path.exists(path) else None
    if st is None:
        return None
    if v is None or v[0] != st:
        try:
            with open(path + ".json", encoding="utf-8") as fh:
                v = (st, json.load(fh))
        except (OSError, ValueError):
            return None
        _INFO[path] = v
    return v[1]


def adjust(a, mt, h):
    """the quick settings on a made cut-out: hard edge, grow / shrink, soft edge, keep the other side (uint8 in / out)"""
    hard = min(1.0, max(0.0, float(mt.get("hard", 0) or 0)))
    if hard > 1e-3 or mt.get("invert"):
        # hard edge: 0 = as made, 1 = no in-between at all (the edge's half-way line kept)
        wdt = 255 * (1 - hard)
        lut = np.clip((np.arange(256, dtype=np.float32) - (127.5 - wdt / 2)) / max(1.0, wdt), 0, 1)
        if mt.get("invert"):
            lut = 1 - lut
        a = cv2.LUT(a, (lut * 255 + 0.5).astype(np.uint8))
    g = float(mt.get("grow", 0) or 0)
    if abs(g) > 0.01:
        r = max(1, int(round(abs(g) * 12 * h / 1080)))
        el = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))
        a = cv2.dilate(a, el) if g > 0 else cv2.erode(a, el)
    s = float(mt.get("soft", 0) or 0)
    if s > 0.01:
        a = cv2.GaussianBlur(a, (0, 0), 0.3 + s * 6 * h / 1080)
    return a

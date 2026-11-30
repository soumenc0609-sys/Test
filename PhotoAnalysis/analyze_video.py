"""
Animated Video Studio - video analysis for "copy an existing video".

    python -s analyze_video.py <video> <output folder> [--ffmpeg PATH] [--whisper-model large-v3]
                               [--language auto|hi|bn|en]

Reads an uploaded video and finds what the studio needs to make it again:

  * scenes: hard cuts (jumps of the colour histogram / picture between frames sampled at ~2 fps; scenes
    shorter than ~2 s are merged into a neighbour), and per scene a rough place + time of day
  * people: MediaPipe pose (several runs per frame: the person found is blanked out and the frame is searched
    again, faces found by face detection propose more crops) -> detections are grouped into characters by an
    appearance signature (colour histograms of head / chest / torso / legs). For every character the best
    frame (whole body, big, sharp) is taken again from the ORIGINAL video at full size and cropped ->
    person_<n>.jpg (the website runs analyze_photo.py on these)
  * speech: faster-whisper (if installed) -> lines with times; the speaker of each line is the face whose
    mouth moves most during the line (MediaPipe face mesh), else "Narrator"

Writes <output folder>/video.json and prints progress lines "VIDEO: <percent> <message>".
Everything optional degrades gracefully: without MediaPipe there are no people, without faster-whisper
there are no lines (a note says so). Fatal problems (not a video, no ffmpeg) -> {"error": ...}, exit code 1.
"""
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time

FRAME_FPS = 2.0          # sampling rate for scenes + people
MAX_FRAMES = 1200
MAX_SIDE = 960           # analysis frames are at most this big
MAX_DETECT_FRAMES = 600  # person detection runs on at most this many frames
MIN_SCENE = 2.0          # seconds
MIN_PERSON_H = 0.08      # of the frame height
MAX_PEOPLE = 12
SPEAKER_FPS = 4.0
BACKGROUNDS = ("village", "sky", "forest", "jungle", "river", "field", "mountain", "beach", "sea", "palace",
               "temple", "room", "school", "city", "road", "forestvillage", "night", "haunted")
NO_WINDOW = 0x08000000 if os.name == "nt" else 0

np = None   # numpy / cv2 / mediapipe are imported in main() so a missing package gives a clean error
cv2 = None


def progress(pct, msg):
    print("VIDEO: %d %s" % (int(max(0, min(100, pct))), msg), flush=True)


class Fatal(Exception):
    pass


# ----------------------------------------------------------------------------- ffmpeg helpers
def find_tools(arg):
    cands = []
    if arg:
        cands.append(arg if not os.path.isdir(arg) else os.path.join(arg, "ffmpeg.exe" if os.name == "nt" else "ffmpeg"))
    w = shutil.which("ffmpeg")
    if w:
        cands.append(w)
    cands += [r"C:\Tools\ffmpeg\bin\ffmpeg.exe", "/usr/bin/ffmpeg", "/usr/local/bin/ffmpeg"]
    ffmpeg = next((c for c in cands if c and os.path.isfile(c)), None)
    if ffmpeg is None:
        raise Fatal("ffmpeg was not found - it is needed to read the video.")
    d = os.path.dirname(ffmpeg)
    base = os.path.basename(ffmpeg).lower().replace("ffmpeg", "ffprobe")
    probe = os.path.join(d, base)
    if not os.path.isfile(probe):
        probe = shutil.which("ffprobe")
    return ffmpeg, probe


def run(cmd, timeout=None):
    return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout,
                          creationflags=NO_WINDOW)


def probe_video(ffmpeg, ffprobe, path):
    """-> dict(duration, width, height, audio, fps)"""
    info = {"duration": 0.0, "width": 0, "height": 0, "audio": False, "fps": 0.0}
    has_video = False
    if ffprobe:
        r = run([ffprobe, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", path], 120)
        try:
            j = json.loads(r.stdout.decode("utf-8", "replace") or "{}")
        except ValueError:
            j = {}
        for s in j.get("streams", []):
            if s.get("codec_type") == "video" and not (s.get("disposition") or {}).get("attached_pic"):
                has_video = True
                info["width"], info["height"] = int(s.get("width") or 0), int(s.get("height") or 0)
                try:
                    a, b = (s.get("avg_frame_rate") or "0/1").split("/")
                    info["fps"] = float(a) / float(b) if float(b) else 0.0
                except ValueError:
                    pass
                try:
                    info["duration"] = max(info["duration"], float(s.get("duration") or 0))
                except ValueError:
                    pass
            elif s.get("codec_type") == "audio":
                info["audio"] = True
        try:
            info["duration"] = max(info["duration"], float((j.get("format") or {}).get("duration") or 0))
        except ValueError:
            pass
    else:
        r = run([ffmpeg, "-hide_banner", "-i", path], 120)
        txt = r.stderr.decode("utf-8", "replace")
        m = re.search(r"Duration:\s*(\d+):(\d+):([\d.]+)", txt)
        if m:
            info["duration"] = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
        m = re.search(r"Stream #.*Video:.*?(\d{2,5})x(\d{2,5})", txt)
        if m and "attached pic" not in txt[m.start():m.end() + 80]:
            has_video = True
            info["width"], info["height"] = int(m.group(1)), int(m.group(2))
        info["audio"] = bool(re.search(r"Stream #.*Audio:", txt))
    if not has_video or info["width"] <= 0:
        raise Fatal("This file is not a video (no picture stream was found). Upload an MP4, MOV, MKV, WEBM or AVI video.")
    if info["duration"] <= 0.2:
        raise Fatal("This file is a still picture or too short to be a video (its length could not be read).")
    return info


SCALE = "scale='min(%d,iw)':'min(%d,ih)':force_original_aspect_ratio=decrease" % (MAX_SIDE, MAX_SIDE)


def grab_frame(ffmpeg, path, t, scale=True):
    """one frame at time t as an RGB numpy array (full size if scale=False), or None"""
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-ss", "%.3f" % max(0.0, t), "-i", path, "-frames:v", "1"]
    if scale:
        cmd += ["-vf", SCALE]
    cmd += ["-f", "image2pipe", "-vcodec", "png", "-"]
    r = run(cmd, 120)
    if not r.stdout:
        return None
    im = cv2.imdecode(np.frombuffer(r.stdout, np.uint8), cv2.IMREAD_COLOR)
    return None if im is None else cv2.cvtColor(im, cv2.COLOR_BGR2RGB)


def stream_frames(ffmpeg, path, fps, size, start=None, end=None):
    """yields (index, RGB array) of frames at `fps` scaled to `size` (w, h)"""
    w, h = size
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error"]
    if start is not None:
        cmd += ["-ss", "%.3f" % start]
    cmd += ["-i", path]
    if end is not None:
        cmd += ["-t", "%.3f" % max(0.1, end - (start or 0.0))]
    cmd += ["-an", "-vf", "fps=%.4f,scale=%d:%d" % (fps, w, h), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW,
                         bufsize=w * h * 3 * 2)
    n = w * h * 3
    i = 0
    try:
        while True:
            buf = p.stdout.read(n)
            if not buf or len(buf) < n:
                break
            yield i, np.frombuffer(buf, np.uint8).reshape(h, w, 3)
            i += 1
    finally:
        try:
            p.stdout.close()
        except Exception:
            pass
        try:
            p.kill()
        except Exception:
            pass
        p.wait()


def extract_audio(ffmpeg, path, wav):
    r = run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", path, "-vn", "-ac", "1", "-ar", "16000",
             "-c:a", "pcm_s16le", wav], 1800)
    return os.path.isfile(wav) and os.path.getsize(wav) > 1000


# ----------------------------------------------------------------------------- colour signatures
H_BINS, S_BINS, V_BINS = 12, 3, 3


def hsv_hist(hsv, mask):
    """normalised H x S x V histogram of the masked pixels (None if too few). Dark / grey pixels get their
    own hue-less bins so black / white clothes compare well."""
    if mask is None or int(mask.sum()) < 40:
        return None
    h = hsv[..., 0][mask].astype(np.int32)
    s = hsv[..., 1][mask].astype(np.int32)
    v = hsv[..., 2][mask].astype(np.int32)
    hb = np.minimum(h * H_BINS // 180, H_BINS - 1)
    sb = np.minimum(s * S_BINS // 256, S_BINS - 1)
    vb = np.minimum(v * V_BINS // 256, V_BINS - 1)
    chrom = (s >= 50) & (v >= 45)
    idx = np.where(chrom, (hb * S_BINS + sb) * V_BINS + vb,
                   H_BINS * S_BINS * V_BINS + np.minimum(v * 6 // 256, 5))
    hist = np.bincount(idx, minlength=H_BINS * S_BINS * V_BINS + 6).astype(np.float32)
    return hist / max(1.0, hist.sum())


def hist_dist(a, b):
    """Hellinger distance 0 (same) .. 1"""
    return float(math.sqrt(max(0.0, 1.0 - float(np.sqrt(a * b).sum()))))


PART_W = {"body": 0.3, "head": 0.15, "chest": 0.2, "torso": 0.2, "legs": 0.15}


def sig_dist(a, b):
    num = den = 0.0
    for k, w in PART_W.items():
        if a.get(k) is not None and b.get(k) is not None:
            num += w * hist_dist(a[k], b[k])
            den += w
    if den < 0.3:
        return 1.0
    return num / den


def box_mask(shape, box):
    H, W = shape[:2]
    x0, y0, x1, y1 = [int(round(v)) for v in box]
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
    m = np.zeros((H, W), bool)
    if x1 - x0 >= 2 and y1 - y0 >= 2:
        m[y0:y1, x0:x1] = True
    return m


def poly_mask(shape, pts):
    m = np.zeros(shape[:2], np.uint8)
    cv2.fillPoly(m, [np.array(pts, np.int32)], 1)
    return m.astype(bool)


def face_regions(face):
    """head (hair + face) and chest boxes from a face box (cx, cy, fw, fh)"""
    cx, cy, fw, fh = face
    top = cy - 0.5 * fh
    chin = cy + 0.5 * fh
    head = (cx - 0.65 * fw, top - 0.3 * fh, cx + 0.65 * fw, chin)
    chest = (cx - 0.9 * fw, chin + 0.35 * fh, cx + 0.9 * fw, chin + 1.5 * fh)
    return head, chest


def signature(hsv, face, person_mask=None, torso=None, legs=None):
    def m(b):
        mm = box_mask(hsv.shape, b) if isinstance(b, tuple) else poly_mask(hsv.shape, b)
        if person_mask is not None:
            pm = mm & person_mask
            if pm.sum() > mm.sum() * 0.25:
                mm = pm
        return mm
    sig = {}
    if face is not None:
        head, chest = face_regions(face)
        sig["head"] = hsv_hist(hsv, m(head))
        sig["chest"] = hsv_hist(hsv, m(chest))
    if torso is not None:
        sig["torso"] = hsv_hist(hsv, m(torso))
    if legs is not None:
        sig["legs"] = hsv_hist(hsv, m(legs))
    return sig


def shrink(pts, k):
    cx = sum(p[0] for p in pts) / len(pts)
    cy = sum(p[1] for p in pts) / len(pts)
    return [(cx + (x - cx) * k, cy + (y - cy) * k) for x, y in pts]


# ----------------------------------------------------------------------------- person detection
class Detector:
    def __init__(self, mp):
        self.mp = mp
        self.pose = mp.solutions.pose.Pose(static_image_mode=True, model_complexity=1, enable_segmentation=True,
                                           min_detection_confidence=0.5)
        self.fd = mp.solutions.face_detection.FaceDetection(model_selection=1, min_detection_confidence=0.55)

    def close(self):
        for o in (self.pose, self.fd):
            try:
                o.close()
            except Exception:
                pass

    def run_pose(self, rgb, ox=0, oy=0, full=None):
        """pose on rgb (a crop at offset ox, oy of the full frame) -> person dict in full-frame pixels or None"""
        h, w = rgb.shape[:2]
        if w < 32 or h < 32:
            return None
        r = self.pose.process(np.ascontiguousarray(rgb))
        if not r.pose_landmarks:
            return None
        lm = {i: (p.x * w + ox, p.y * h + oy, p.visibility) for i, p in enumerate(r.pose_landmarks.landmark)}
        mask = None
        if r.segmentation_mask is not None and full is not None:
            mask = np.zeros(full[:2], bool)
            mask[oy:oy + h, ox:ox + w] = r.segmentation_mask > 0.5
        return person_from_pose(lm, mask, full or (h, w))

    def faces(self, rgb):
        H, W = rgb.shape[:2]
        r = self.fd.process(np.ascontiguousarray(rgb))
        out = []
        for d in r.detections or []:
            b = d.location_data.relative_bounding_box
            fw, fh = b.width * W, b.height * H
            if fh < H * 0.025:
                continue
            out.append((b.xmin * W + fw / 2, b.ymin * H + fh / 2, fw, fh * 1.1))
        return out

    def detect(self, rgb):
        """all people in a frame -> list of person dicts"""
        H, W = rgb.shape[:2]
        people = []
        work = rgb.copy()
        fill = np.median(rgb.reshape(-1, 3), axis=0).astype(np.uint8)

        def blank(p):
            x0, y0, x1, y1 = p["box"]
            m = box_mask(work.shape, (x0 - 0.03 * W, y0 - 0.02 * H, x1 + 0.03 * W, y1 + 0.02 * H))
            work[m] = fill

        def add(p):
            if p is None:
                return False
            if p["box"][3] - p["box"][1] < MIN_PERSON_H * H:
                return False
            for q in people:
                if iou(p["box"], q["box"]) > 0.35 or contains(q["box"], p["center"]):
                    return False
            people.append(p)
            return True

        # 1) whole frame, blank the person found, search again (up to 4 people)
        for _ in range(4):
            p = self.run_pose(work, full=(H, W))
            if p is None:
                break
            ok = add(p)
            blank(p)
            if not ok:
                break
        # 2) left / right parts of wide frames (small people beside a big one)
        if W > H * 1.1:
            for x0, x1 in ((0, int(W * 0.55)), (int(W * 0.45), W)):
                p = self.run_pose(work[:, x0:x1], x0, 0, (H, W))
                if add(p):
                    blank(p)
        # 3) faces not covered by a person: crop below the face, else keep the face alone (close-ups)
        faces = self.faces(rgb)
        for f in faces:
            for q in people:
                x0, y0, x1, y1 = q["box"]
                if x0 <= f[0] <= x1 and y0 <= f[1] <= y0 + 0.6 * (y1 - y0):
                    q["faceok"] = True
        for f in faces:
            cx, cy, fw, fh = f
            if any(contains(q["box"], (cx, cy)) for q in people):
                continue
            x0, x1 = int(max(0, cx - 2.6 * fw)), int(min(W, cx + 2.6 * fw))
            y0, y1 = int(max(0, cy - 1.6 * fh)), int(min(H, cy + 9.0 * fh))
            p = self.run_pose(work[y0:y1, x0:x1], x0, y0, (H, W))
            if p is not None and contains(p["box"], (cx, cy)) and add(p):
                blank(p)
                continue
            top = cy - 0.8 * fh
            box = (max(0, cx - 1.6 * fw), max(0, top), min(W, cx + 1.6 * fw), min(H, cy + 3.5 * fh))
            if box[3] - box[1] >= MIN_PERSON_H * H:
                add({"box": box, "center": (cx, cy), "face": f, "full": False, "upper": cy + 2.5 * fh < H,
                     "lm": None, "mask": None, "kind": "face", "vis": 0.6, "faceok": True})
        return people


def iou(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    u = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / u if u > 0 else 0.0


def contains(box, pt):
    return box[0] <= pt[0] <= box[2] and box[1] <= pt[1] <= box[3]


def person_from_pose(lm, mask, shape):
    H, W = shape[:2]

    def vis(i, v=0.5):
        p = lm.get(i)
        return p is not None and p[2] >= v and -0.02 * W <= p[0] <= 1.02 * W and -0.02 * H <= p[1] <= 1.02 * H

    if not (vis(0, 0.5) or (vis(11) and vis(12))):
        return None
    if sum(lm[i][2] for i in (0, 11, 12)) / 3.0 < 0.45:
        return None
    P = lambda i: (lm[i][0], lm[i][1])
    sw = math.hypot(lm[11][0] - lm[12][0], lm[11][1] - lm[12][1])
    # plausible body: head above the shoulders, hips below them, shoulders not a dot
    if vis(11) and vis(12):
        sh_y = (lm[11][1] + lm[12][1]) / 2.0
        if vis(0) and lm[0][1] > sh_y - 0.05 * sw:
            return None
        if sw < H * 0.015:
            return None
        if vis(23) and vis(24) and (lm[23][1] + lm[24][1]) / 2.0 < sh_y + 0.45 * sw:
            return None
    ear = math.hypot(lm[7][0] - lm[8][0], lm[7][1] - lm[8][1])
    eye = math.hypot(lm[2][0] - lm[5][0], lm[2][1] - lm[5][1])
    fw = max(ear * 1.05, eye * 2.6, sw * 0.38, 4.0)
    fh = fw * 1.3
    nose = P(0)
    face = (nose[0], nose[1] - 0.05 * fh, fw, fh)
    pts = [P(i) for i in range(33) if vis(i, 0.35)]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    x0, x1 = min(xs) - 0.25 * fw, max(xs) + 0.25 * fw
    y0 = min(min(ys), nose[1] - 1.0 * fh)
    y1 = max(ys) + 0.15 * fh
    # cartoon characters have big heads: make sure the head above the shoulders is inside the box
    if vis(11) and vis(12):
        sh_y = (lm[11][1] + lm[12][1]) / 2.0
        y0 = min(y0, sh_y - 1.1 * max(sw, fw * 1.6))
    box = [x0, y0, x1, y1]
    fg = 0.0
    if mask is not None:
        mm = mask & box_mask(shape, (x0 - 0.5 * fw, y0 - 0.5 * fh, x1 + 0.5 * fw, y1 + 0.4 * fh))
        bm = box_mask(shape, box)
        fg = float((mm & bm).sum()) / max(1.0, float(bm.sum()))
        if mm.sum() > 200:
            yy, xx = np.nonzero(mm)
            box = [min(x0, float(np.percentile(xx, 0.5))), min(y0, float(np.percentile(yy, 0.3))),
                   max(x1, float(np.percentile(xx, 99.5))), max(y1, float(np.percentile(yy, 99.7)))]
            mask = mm
        else:
            mask = None
    box = [max(0.0, box[0]), max(0.0, box[1]), min(float(W), box[2]), min(float(H), box[3])]
    full = vis(0, 0.5) and vis(27, 0.5) and vis(28, 0.5) and lm[27][1] < H * 0.995 and lm[28][1] < H * 0.995
    upper = vis(11) and vis(12) and (vis(0) or vis(7) or vis(8))
    v = sum(lm[i][2] for i in (0, 11, 12, 23, 24, 27, 28)) / 7.0
    return {"box": box, "center": ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2), "face": face, "full": bool(full),
            "upper": bool(upper), "lm": lm, "mask": mask, "kind": "pose", "vis": v, "fg": fg}


def describe(rgb, hsv, p):
    """adds the appearance signature + sharpness to a detection"""
    lm = p["lm"]
    torso = legs = None
    if lm is not None:
        L = lambda i: (lm[i][0], lm[i][1])
        H = rgb.shape[0]
        if min(lm[i][2] for i in (11, 12)) > 0.5:
            if min(lm[i][2] for i in (23, 24)) > 0.4 and max(lm[23][1], lm[24][1]) < H:
                torso = shrink([L(11), L(12), L(24), L(23)], 0.75)
            if min(lm[i][2] for i in (23, 24, 25, 26)) > 0.5 and max(lm[25][1], lm[26][1]) < H:
                legs = shrink([L(23), L(24), L(26), L(25)], 0.7)
    p["sig"] = signature(hsv, p["face"], p.get("mask"), torso, legs)
    x0, y0, x1, y1 = [int(v) for v in p["box"]]
    # the whole figure (robust when the landmarks of a cartoon are off)
    bw, bh = x1 - x0, y1 - y0
    body = box_mask(hsv.shape, (x0 + 0.2 * bw, y0 + 0.08 * bh, x1 - 0.2 * bw, y1 - 0.05 * bh))
    if p.get("mask") is not None and (body & p["mask"]).sum() > body.sum() * 0.3:
        body = body & p["mask"]
    p["sig"]["body"] = hsv_hist(hsv, body)
    crop = rgb[max(0, y0):y1, max(0, x0):x1]
    sharp = 0.0
    if crop.size:
        g = cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY)
        k = 256.0 / max(1, g.shape[0])
        g = cv2.resize(g, (max(8, int(g.shape[1] * k)), 256))
        sharp = float(cv2.Laplacian(g, cv2.CV_64F).var())
    p["sharp"] = sharp
    p.pop("mask", None)   # keep memory small


# ----------------------------------------------------------------------------- scenes
def frame_features(rgb):
    small = cv2.resize(rgb, (64, 36), interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(small, cv2.COLOR_RGB2HSV)
    h = cv2.calcHist([hsv], [0, 1, 2], None, [16, 4, 4], [0, 180, 0, 256, 0, 256]).flatten()
    h /= max(1.0, h.sum())
    g = cv2.cvtColor(small, cv2.COLOR_RGB2GRAY).astype(np.float32) / 255.0
    return h, g


def find_cuts(feats):
    """indices i where a new scene starts at frame i"""
    n = len(feats)
    if n < 2:
        return []
    hd = [0.0] + [hist_dist(feats[i - 1][0], feats[i][0]) for i in range(1, n)]
    pd = [0.0] + [float(np.abs(feats[i - 1][1] - feats[i][1]).mean()) for i in range(1, n)]
    cuts = []
    for i in range(1, n):
        lo, hi = max(1, i - 6), min(n, i + 7)
        neigh = sorted(hd[j] for j in range(lo, hi) if j != i)
        base = neigh[len(neigh) // 2] if neigh else 0.0
        s = hd[i]
        if (s > 0.42 and pd[i] > 0.06) or (s > 0.22 and s > base * 3.0 + 0.08 and pd[i] > 0.05) or pd[i] > 0.22:
            cuts.append(i)
    return cuts


def refine_cut(ffmpeg, path, ta, tb):
    """exact time of the cut between the sampled frames at ta and tb (biggest change at up to 25 fps)"""
    fps = 25.0
    prev = None
    best = None
    for i, rgb in stream_frames(ffmpeg, path, fps, (64, 36), ta, tb + 0.05):
        g = rgb.astype(np.float32)
        if prev is not None:
            d = float(np.abs(g - prev).mean())
            if best is None or d > best[0]:
                best = (d, ta + i / fps)
        prev = g
    return None if best is None else best[1] - 0.5 / fps


def build_scenes(cuts, times, duration, feats, ffmpeg=None, path=None):
    bounds = [0.0]
    for n, i in enumerate(cuts):
        t = (times[i - 1] + times[i]) / 2.0
        if ffmpeg and n < 250:
            try:
                r = refine_cut(ffmpeg, path, times[i - 1], times[i])
                if r is not None and times[i - 1] < r < times[i] + 0.04:
                    t = r
            except Exception:
                pass
        bounds.append(t)
    bounds.append(duration)
    scenes = [[bounds[k], bounds[k + 1]] for k in range(len(bounds) - 1)]

    def mean_hist(s):
        idx = [i for i, t in enumerate(times) if s[0] <= t < s[1]]
        if not idx:
            return None
        return sum(feats[i][0] for i in idx) / len(idx)

    changed = True
    while changed and len(scenes) > 1:
        changed = False
        for k, s in enumerate(scenes):
            if s[1] - s[0] >= MIN_SCENE:
                continue
            if k == 0:
                j = 1
            elif k == len(scenes) - 1:
                j = k - 1
            else:
                h = mean_hist(s)
                a, b = mean_hist(scenes[k - 1]), mean_hist(scenes[k + 1])
                j = k - 1
                if h is not None and a is not None and b is not None and hist_dist(h, b) < hist_dist(h, a):
                    j = k + 1
            lo, hi = min(k, j), max(k, j)
            scenes[lo] = [scenes[lo][0], scenes[hi][1]]
            del scenes[hi]
            changed = True
            break
    return scenes


def scene_of(scenes, t):
    for k, s in enumerate(scenes):
        if s[0] <= t < s[1]:
            return k
    return len(scenes) - 1


def classify_place(frames):
    """frames: list of RGB arrays of one scene -> (background, time)"""
    votes_bg, votes_t = {}, {}
    for rgb in frames:
        bg, tm = classify_one(rgb)
        votes_bg[bg] = votes_bg.get(bg, 0) + 1
        votes_t[tm] = votes_t.get(tm, 0) + 1
    bg = max(votes_bg.items(), key=lambda kv: kv[1])[0]
    tm = max(votes_t.items(), key=lambda kv: kv[1])[0]
    return bg, tm


def classify_one(rgb):
    small = cv2.resize(rgb, (96, 54), interpolation=cv2.INTER_AREA)
    f = small.astype(np.float32) / 255.0
    hsv = cv2.cvtColor(small, cv2.COLOR_RGB2HSV)
    H, S, V = hsv[..., 0].astype(np.int32), hsv[..., 1] / 255.0, hsv[..., 2] / 255.0
    lum = 0.2126 * f[..., 0] + 0.7152 * f[..., 1] + 0.0722 * f[..., 2]
    L = float(lum.mean())
    R, G, B = [float(f[..., c].mean()) for c in range(3)]
    h3 = small.shape[0] // 3
    top, upper, lower = slice(0, h3), slice(0, small.shape[0] // 2), slice(small.shape[0] // 2, None)

    # time of day
    if L < 0.22 or (L < 0.33 and B > R + 0.02):
        tm = "night"
    elif (L < 0.55 and R > B + 0.1 and R >= G and float(S.mean()) > 0.3 and
          float(f[top, :, 0].mean()) > float(f[top, :, 2].mean()) + 0.12 and float(S[top].mean()) > 0.35):
        tm = "evening"   # warm orange light, also in the upper part of the picture (sky / lamp light)
    else:
        tm = "day"

    green = (H >= 33) & (H <= 85) & (S > 0.22) & (V > 0.15)
    blue = (H >= 90) & (H <= 128) & (S > 0.15) & (V > 0.35)
    sky_px = blue | ((S < 0.12) & (V > 0.85))
    sand = (H >= 10) & (H <= 30) & (S > 0.15) & (S < 0.65) & (V > 0.5)
    gtot = float(green.mean())
    g_up, g_low = float(green[upper].mean()), float(green[lower].mean())
    sky_top = float(sky_px[top].mean())
    blue_top = float(blue[top].mean())
    water_low = float(blue[lower].mean())
    sand_low = float(sand[lower].mean())
    gray = cv2.cvtColor(small, cv2.COLOR_RGB2GRAY)
    gx = np.abs(cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3))
    gy = np.abs(cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3))
    vert = float(((gx > 60) & (gx > 2 * gy))[: small.shape[0] * 2 // 3].mean())
    grey_mid = float(((S < 0.18) & (V > 0.25) & (V < 0.85))[: small.shape[0] * 2 // 3].mean())
    strip = slice(0, max(2, small.shape[0] // 6))
    top_std = min(float(lum[top].std()), float(lum[strip].std()))

    if gtot > 0.35:
        if g_low > 1.8 * g_up and sky_top > 0.25:
            bg = "field"
        elif gtot > 0.6 and L < 0.35:
            bg = "jungle"
        else:
            bg = "forest"
    elif blue_top > 0.25 or sky_top > 0.35:
        if water_low > 0.5:
            bg = "sea"
        elif water_low > 0.12 and sand_low > 0.12:
            bg = "beach"
        elif sand_low > 0.35 and water_low > 0.05:
            bg = "beach"
        elif vert > 0.06 and grey_mid > 0.2:
            bg = "city"
        elif g_low > 0.2:
            bg = "field"
        elif sky_top > 0.85 and float(sky_px.mean()) > 0.75:
            bg = "sky"
        else:
            bg = "village"
    elif tm != "night" and blue_top < 0.05 and top_std < 0.12 and float(S[top].mean()) < 0.6:
        bg = "room"
    elif tm == "night" and gtot > 0.12:
        bg = "forest"
    else:
        bg = "village"
    if tm == "night" and bg == "village" and L < 0.12:
        bg = "night"
    return bg, tm


# ----------------------------------------------------------------------------- clustering into characters
def cluster(dets, frame_scene):
    """dets: list of detection dicts (with 'frame', 'sig', 'center', 'face') in time order -> list of clusters"""
    THR = 0.42
    MERGE_THR = 0.38   # higher merges the same person in different light, but also different people
    clusters = []
    by_frame = {}
    for d in dets:
        by_frame.setdefault(d["frame"], []).append(d)
    for fi in sorted(by_frame):
        ds = by_frame[fi]
        pairs = []
        for di, d in enumerate(ds):
            for ci, c in enumerate(clusters):
                dist = min(sig_dist(d["sig"], c["proto"]), sig_dist(d["sig"], c["last"]["sig"]) + 0.03)
                last = c["last"]
                if frame_scene[last["frame"]] == frame_scene[fi] and fi - last["frame"] <= 3:
                    fw = max(d["face"][2], last["face"][2])
                    if math.hypot(d["face"][0] - last["face"][0], d["face"][1] - last["face"][1]) < 1.5 * fw:
                        dist -= 0.08
                pairs.append((dist, di, ci))
        pairs.sort()
        used_d, used_c = set(), set()
        for dist, di, ci in pairs:
            if di in used_d or ci in used_c or dist > THR:
                continue
            used_d.add(di)
            used_c.add(ci)
            add_to(clusters[ci], ds[di])
        for di, d in enumerate(ds):
            if di not in used_d:
                c = {"dets": [], "proto": {}, "frames": set()}
                add_to(c, d)
                clusters.append(c)
                used_c.add(len(clusters) - 1)
    # merge clusters that look alike and are never in the same frame
    merged = True
    while merged:
        merged = False
        best = None
        for a in range(len(clusters)):
            for b in range(a + 1, len(clusters)):
                ca, cb = clusters[a], clusters[b]
                if ca["frames"] & cb["frames"]:
                    continue
                dd = sig_dist(ca["proto"], cb["proto"])
                if dd < MERGE_THR and (best is None or dd < best[0]):
                    best = (dd, a, b)
        if best:
            _, a, b = best
            for d in clusters[b]["dets"]:
                add_to(clusters[a], d)
            del clusters[b]
            merged = True
    return clusters


def add_to(c, d):
    c["dets"].append(d)
    c["frames"].add(d["frame"])
    c["last"] = d
    n = len(c["dets"])
    for k, h in d["sig"].items():
        if h is None:
            continue
        old = c["proto"].get(k)
        c["proto"][k] = h.copy() if old is None else old + (h - old) / min(n, 30)


# ----------------------------------------------------------------------------- person photos
def save_person_photo(ffmpeg, path, det, t, small_size, outfile, detector):
    """re-takes the frame at full size, refines the person box with pose, crops with 10% margin"""
    img = grab_frame(ffmpeg, path, t, scale=False)
    sw, sh = small_size
    if img is None:
        return None
    H, W = img.shape[:2]
    k = W / float(sw)
    box = [v * k for v in det["box"]]
    full = det["full"]
    if detector is not None and det["kind"] == "pose":
        bw, bh = box[2] - box[0], box[3] - box[1]
        x0, y0 = int(max(0, box[0] - 0.3 * bw)), int(max(0, box[1] - 0.2 * bh))
        x1, y1 = int(min(W, box[2] + 0.3 * bw)), int(min(H, box[3] + 0.2 * bh))
        region = img[y0:y1, x0:x1]
        rk = min(1.0, 1280.0 / max(region.shape[:2]))
        reg = cv2.resize(region, (max(1, int(region.shape[1] * rk)), max(1, int(region.shape[0] * rk)))) if rk < 1 else region
        try:
            p = detector.run_pose(reg, 0, 0, reg.shape[:2])
        except Exception:
            p = None
        if p is not None:
            nb = [p["box"][0] / rk + x0, p["box"][1] / rk + y0, p["box"][2] / rk + x0, p["box"][3] / rk + y0]
            if iou(nb, box) > 0.35:
                box = [min(nb[0], box[0] * 0.3 + nb[0] * 0.7), min(nb[1], box[1] * 0.3 + nb[1] * 0.7),
                       max(nb[2], box[2] * 0.3 + nb[2] * 0.7), max(nb[3], box[3] * 0.3 + nb[3] * 0.7)]
                full = full or p["full"]
    bw, bh = box[2] - box[0], box[3] - box[1]
    m = 0.10 * max(bw, bh)
    x0, y0 = int(max(0, box[0] - m)), int(max(0, box[1] - m))
    x1, y1 = int(min(W, box[2] + m)), int(min(H, box[3] + m))
    if x1 - x0 < 16 or y1 - y0 < 16:
        return None
    from PIL import Image  # unicode-safe saving
    Image.fromarray(img[y0:y1, x0:x1]).save(outfile, "JPEG", quality=93)
    return full


def best_detection(c, frame_h):
    def score(d):
        hgt = (d["box"][3] - d["box"][1]) / float(frame_h)
        s = hgt * 2.0 + min(1.0, d["sharp"] / 400.0) * 0.6 + d["vis"] * 0.5
        if d["full"]:
            s += 3.0
        elif d["upper"]:
            s += 1.0
        if d["kind"] == "face":
            s -= 0.5
        if d.get("faceok"):
            s += 0.8   # the face detector agrees: the landmarks are probably right
        # people touching the left / right frame edge are often cut
        if d["box"][0] <= 1 or d["box"][2] >= d.get("fw", 1e9) - 1:
            s -= 0.4
        if d["box"][1] <= 1:   # head cut by the top of the frame
            s -= 0.8
        return s
    return max(c["dets"], key=score)


# ----------------------------------------------------------------------------- speech
def load_wav_16k(wav):
    """16-bit mono 16 kHz WAV (made by extract_audio) -> float32 samples in -1..1, as faster-whisper wants them"""
    import wave
    import numpy as np
    with wave.open(wav, "rb") as w:
        if w.getsampwidth() != 2:
            raise ValueError("expected 16-bit sound, got %d bytes per sample" % w.getsampwidth())
        rate, channels = w.getframerate(), w.getnchannels()
        data = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
    if channels > 1:
        data = data.reshape(-1, channels).mean(axis=1)
    audio = data.astype(np.float32) / 32768.0
    if rate != 16000 and len(audio) > 1:   # (extract_audio always asks ffmpeg for 16 kHz – just in case)
        n = int(round(len(audio) * 16000 / rate))
        audio = np.interp(np.linspace(0, len(audio) - 1, n), np.arange(len(audio)), audio).astype(np.float32)
    return audio


def vote_language(model, audio, prefer, notes):
    """
    Which language is spoken: Bengali, Hindi or English. The speech model's own guess looks at the first half minute
    only - a title with music, a Hindi song - and then wrote the whole story in the wrong letters. Here five stretches
    spread over the video each give their vote; the language chosen on the page counts a little extra (it is the
    user's own word for what the story is in). None = no clear answer: the model decides as before.
    """
    n = len(audio)
    win = 30 * 16000
    starts = [0] if n <= win else [int((n - win) * k / 4.0) for k in range(5)]
    score = {"bn": 0.0, "hi": 0.0, "en": 0.0}
    for a in starts:
        try:
            _, info = model.transcribe(audio[a:a + win], beam_size=1, vad_filter=True)
            for code, p in (getattr(info, "all_language_probs", None) or [(getattr(info, "language", ""), 1.0)]):
                if code in score:
                    score[code] += float(p)
        except Exception:
            continue
    if prefer in score:
        score[prefer] += 0.15 * len(starts)
    best = max(score, key=score.get)
    if score[best] <= 0.0:
        return None
    notes_lang = {"bn": "Bengali", "hi": "Hindi", "en": "English"}[best]
    if prefer in score and best != prefer:
        notes.append("the page is set to another language, but the video is spoken in %s - the lines are written in %s" % (notes_lang, notes_lang))
    return best


def transcribe(wav, model_size, language, cache_dir, notes, prefer=""):
    try:
        from faster_whisper import WhisperModel
    except Exception:
        notes.append("speech-to-text not installed")
        return [], ""
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    os.makedirs(cache_dir, exist_ok=True)
    # 🗣 the model: "small" missed many Bengali words. The bigger models hear far more; when one cannot be loaded
    # (not enough memory, no internet for the first download) the next smaller one is tried.
    model = None
    for size in model_chain(model_size):
        progress(70, "loading the speech model (%s, the first time it is downloaded)" % size)
        try:
            model = WhisperModel(size, device="cpu", compute_type="int8", download_root=cache_dir,
                                 cpu_threads=max(1, (os.cpu_count() or 4) - 1))
            if size != model_size:
                notes.append("the speech model '%s' could not be loaded - '%s' was used (it may miss more words)" % (model_size, size))
            break
        except Exception as e:
            notes.append("speech model '%s' could not be loaded (%s)" % (size, str(e)[:160]))
    if model is None:
        return [], ""
    lang = None if language in (None, "", "auto") else language
    # the sound is given as samples (the WAV is already 16 kHz mono from ffmpeg): faster-whisper then does not open
    # the file itself with PyAV, whose newer versions broke that ("open() got an unexpected keyword 'metadata_errors'")
    try:
        audio = load_wav_16k(wav)
    except Exception as e:
        notes.append("the sound could not be read for speech-to-text (%s)" % str(e)[:200])
        return [], ""
    if lang is None:
        lang = vote_language(model, audio, prefer, notes)
    try:
        try:
            # long videos: a narrower search (beam 2) - about twice as fast on the CPU, nearly the same words
            beam = 5 if len(audio) < 16000 * 600 else 2
            # (a gentle voice-activity filter: the default one cut speech that plays over background music - the
            # story channels have music under nearly every line. Not carrying the previous text over stops the model
            # from skipping or repeating a stretch once it has misheard one line.)
            segments, info = model.transcribe(audio, language=lang, vad_filter=True, vad_parameters=GENTLE_VAD,
                                              word_timestamps=True, beam_size=beam, condition_on_previous_text=False)
        except TypeError as e:
            if "metadata_errors" in str(e):
                raise
            segments, info = model.transcribe(audio, language=lang)   # an older faster-whisper without these options
    except Exception as e:
        # the scenes and characters are still copied – only the dialogue is missing
        notes.append("speech-to-text failed (%s)" % str(e)[:200])
        return [], ""
    total = float(getattr(info, "duration", 0.0) or 0.0)
    lines = []
    last_pct = -1
    try:
        for seg in segments:
            lines += split_segment(seg)
            if total > 0:
                pct = 72 + 18 * min(1.0, seg.end / total)
                if int(pct) != last_pct:
                    last_pct = int(pct)
                    progress(pct, "speech to text %d%%" % int(100 * min(1.0, seg.end / total)))
    except Exception as e:
        notes.append("speech-to-text stopped early (%s)" % str(e)[:200])
    spoken = lang or (getattr(info, "language", "") or "")
    try:
        lines = fill_gaps(model, audio, lines, spoken, notes)
    except Exception as e:
        notes.append("the gaps between lines could not be listened to again (%s)" % str(e)[:150])
    try:
        lines = hear_again(model, audio, lines, spoken, notes)
    except Exception as e:
        notes.append("the unclear lines could not be listened to again (%s)" % str(e)[:150])
    return lines, spoken


# the voice-activity filter used for speech-to-text: lower threshold + more padding than faster-whisper's default
# (0.5 / 30 ms), so quiet speech and speech over music are kept, and the first / last syllable is not cut off
GENTLE_VAD = {"threshold": 0.25, "min_silence_duration_ms": 700, "speech_pad_ms": 400}
MODEL_ORDER = ["large-v3", "medium", "small", "base"]


def model_chain(first):
    """the model asked for, then the smaller ones (large-v3 -> medium -> small) as fallbacks"""
    first = (first or "large-v3").strip()
    rest = MODEL_ORDER[MODEL_ORDER.index(first) + 1:] if first in MODEL_ORDER else ["small"]
    return [first] + [m for m in rest if m != first]


GAP_MIN = 2.0         # seconds of no line between two lines before the gap is listened to again
GAP_MAX_COUNT = 80    # at most this many gaps (the longest first): each one costs about as much as 30 s of speech
GAP_KEEP = 0.45       # how sure the speech-to-text must be of the words found in a gap to keep them


def fill_gaps(model, audio, lines, language, notes):
    """
    Words the first pass skipped: every stretch of two seconds or more with sound in it but no line is listened to
    again on its own, WITHOUT the voice-activity filter (that filter is what dropped them, mostly speech under
    music). What is found there with enough certainty, in the video's own letters, becomes a new line.
    """
    import numpy as np
    sr = 16000
    total = len(audio) / float(sr)
    if total <= 0:
        return lines
    known = language in SCRIPTS
    spans, t = [], 0.0
    for ln in sorted(lines, key=lambda l: l["start"]):
        if ln["start"] - t >= GAP_MIN:
            spans.append((t, ln["start"]))
        t = max(t, ln["end"])
    if total - t >= GAP_MIN:
        spans.append((t, total))
    # only gaps that are not silent (music or speech): the mean loudness of the gap against the whole sound
    whole = float(np.sqrt(np.mean(np.square(audio)))) if len(audio) else 0.0
    found = []
    # the longest gaps first (most words lost there), then back in time order
    spans = sorted(sorted(spans, key=lambda ab: ab[0] - ab[1])[:GAP_MAX_COUNT])
    for a, b in spans:
        # long gaps are listened to in pieces of at most 25 s
        for x in np.arange(a, b, 25.0):
            y = min(b, x + 25.0)
            ia, ib = max(0, int((x - 0.2) * sr)), min(len(audio), int((y + 0.2) * sr))
            if ib - ia < int(0.8 * sr):
                continue
            chunk = audio[ia:ib]
            core = audio[int(x * sr):int(y * sr)]
            if whole > 0 and (len(core) == 0 or float(np.sqrt(np.mean(np.square(core)))) < whole * 0.15):
                continue
            try:
                segs, _ = model.transcribe(chunk, language=language if known else None, vad_filter=False, beam_size=5,
                                           condition_on_previous_text=False, word_timestamps=True, temperature=[0.0, 0.2])
                segs = list(segs)
            except Exception:
                continue
            for seg in segs:
                words = getattr(seg, "words", None) or []
                text = (seg.text or "").strip()
                if not text or not words:
                    continue
                sure = sum(float(w.probability or 0.0) for w in words) / len(words)
                if sure < GAP_KEEP or (known and script_share(text, language) < 0.6):
                    continue
                s0 = round(ia / float(sr) + words[0].start, 2)
                s1 = round(ia / float(sr) + words[-1].end, 2)
                # (never on top of a line that is already there)
                if any(not (s1 <= l["start"] or s0 >= l["end"]) for l in lines + found):
                    continue
                found.append({"start": s0, "end": s1, "text": text, "heard": round(sure, 2)})
    if found:
        notes.append("%d line(s) that the first listening skipped (speech under music, quiet speech) were found in the gaps - check them" % len(found))
    return sorted(lines + found, key=lambda l: l["start"])


# the letters of a language: a line of a Bengali video is written in Bengali letters - never in Hindi or English ones
SCRIPTS = {"bn": (0x0980, 0x09FF), "hi": (0x0900, 0x097F), "en": (0x0041, 0x007A)}
UNCLEAR_BELOW = 0.55          # how sure the speech-to-text is of a line's words (0 … 1); below this the line is "unclear"


def script_share(text, language):
    """the share of a line's letters that are the language's own letters (1.0 = all of them; no letters = 0)"""
    lo, hi = SCRIPTS.get(language, (0, 0))
    letters = [ch for ch in (text or "") if ch.isalpha() or 0x0900 <= ord(ch) <= 0x09FF]
    if not letters or not hi:
        return 0.0 if hi else 1.0
    return sum(1 for ch in letters if lo <= ord(ch) <= hi) / float(len(letters))


def hear_again(model, audio, lines, language, notes):
    """
    The lines the speech-to-text was not sure of - or wrote in the letters of ANOTHER language - are listened to a
    second time, each on its own, with a wider search and the language fixed. The better hearing is kept. A line that
    is still not in the video's language is not written at all (no Hindi or English line in a Bengali story): it is
    marked "unclear" with an empty text, so the user is asked to write it. Every line gets "heard" (how sure, 0 … 1)
    and "unclear" (true / false).
    """
    known = language in SCRIPTS
    doubtful = [ln for ln in lines if ln.get("heard", 1.0) < UNCLEAR_BELOW or (known and script_share(ln["text"], language) < 0.6)]
    if doubtful:
        progress(90, "listening again to %d unclear line(s)" % len(doubtful))
    better = 0
    for ln in doubtful[:120]:
        a = max(0, int((ln["start"] - 0.35) * 16000))
        b = min(len(audio), int((ln["end"] + 0.35) * 16000))
        if b - a < 4000:
            continue
        try:
            segs, _ = model.transcribe(audio[a:b], language=language if known else None, beam_size=8, best_of=5,
                                       temperature=[0.0, 0.2, 0.4], condition_on_previous_text=False, word_timestamps=True)
            words = [w for s in segs for w in (getattr(s, "words", None) or [])]
        except Exception:
            continue
        text = "".join(w.word for w in words).strip()
        sure = sum(w.probability for w in words) / len(words) if words else 0.0
        right_before = script_share(ln["text"], language) if known else 1.0
        right_now = script_share(text, language) if known else 1.0
        if text and (right_now, sure) > (right_before, ln.get("heard", 0.0)) and right_now >= 0.6:
            ln["text"], ln["heard"] = text, round(sure, 2)
            better += 1
    unclear = 0
    for ln in lines:
        wrong = known and script_share(ln["text"], language) < 0.6
        if wrong:
            ln["text"] = ""          # never a line in another language's letters
        ln["unclear"] = bool(wrong or ln.get("heard", 1.0) < UNCLEAR_BELOW)
        unclear += ln["unclear"]
    if doubtful:
        notes.append("%d line(s) were not heard clearly: listened to again, %d came out better, %d are still unclear - check them"
                     % (len(doubtful), better, unclear))
    return lines


def split_segment(seg):
    """one whisper segment -> lines; long segments are split at pauses / sentence ends (speaker changes)"""
    text = (seg.text or "").strip()
    words = getattr(seg, "words", None) or []

    def sure(ws):
        """how sure the speech-to-text is of these words (their mean probability, 0 … 1)"""
        ps = [float(getattr(w, "probability", 1.0) or 0.0) for w in ws]
        if ps:
            return round(sum(ps) / len(ps), 2)
        return round(min(1.0, max(0.0, math.exp(float(getattr(seg, "avg_logprob", 0.0) or 0.0)))), 2)

    if not words or seg.end - seg.start < 5.0:
        return [{"start": round(seg.start, 2), "end": round(seg.end, 2), "text": text, "heard": sure(words)}] if text else []
    out, cur = [], []
    for i, w in enumerate(words):
        cur.append(w)
        nxt = words[i + 1] if i + 1 < len(words) else None
        gap = (nxt.start - w.end) if nxt is not None else 0.0
        sentence_end = w.word.strip()[-1:] in (".", "?", "!", "\u0964", "\u0965")
        dur = w.end - cur[0].start
        if nxt is None or gap > 0.6 or (sentence_end and dur > 1.5) or dur > 12.0:
            t = "".join(x.word for x in cur).strip()
            if t:
                out.append({"start": round(cur[0].start, 2), "end": round(w.end, 2), "text": t, "heard": sure(cur)})
            cur = []
    return out


# ----------------------------------------------------------------------------- speaker per line
def find_speakers(ffmpeg, path, lines, scenes, people_sigs, cast, small_size, mp, notes):
    """sets line['speaker'] / ['confidence'] from mouth movement of the faces during each line"""
    for ln in lines:
        ln["speaker"], ln["confidence"] = "Narrator", 0.3
    if not lines or mp is None:
        return
    W, H = small_size
    t0 = max(0.0, min(l["start"] for l in lines) - 0.1)
    t1 = max(l["end"] for l in lines) + 0.1
    span = t1 - t0
    fps = min(SPEAKER_FPS, 2400.0 / max(1.0, span))
    # which frames belong to which line
    samples = {i: [] for i in range(len(lines))}
    total = int(span * fps) + 1
    try:
        fm = mp.solutions.face_mesh.FaceMesh(static_image_mode=True, max_num_faces=6, refine_landmarks=False,
                                             min_detection_confidence=0.45)
    except Exception as e:
        notes.append("speaker detection not available (%s)" % e)
        return
    faces_seen = 0
    li = 0
    order = sorted(range(len(lines)), key=lambda i: lines[i]["start"])
    try:
        for fi, rgb in stream_frames(ffmpeg, path, fps, small_size, t0, t1):
            t = t0 + fi / fps
            if fi % 20 == 0:
                progress(90 + 7 * min(1.0, fi / float(max(1, total))), "finding who speaks")
            inside = [i for i in order if lines[i]["start"] <= t <= lines[i]["end"]]
            if not inside:
                continue
            r = fm.process(np.ascontiguousarray(rgb))
            faces = []
            hsv = None
            for f in r.multi_face_landmarks or []:
                P = lambda k: (f.landmark[k].x * W, f.landmark[k].y * H)
                top, chin = P(10), P(152)
                fh = math.hypot(chin[0] - top[0], chin[1] - top[1])
                if fh < H * 0.03:
                    continue
                up, lo = P(13), P(14)
                left, right = P(234), P(454)
                fw = math.hypot(right[0] - left[0], right[1] - left[1])
                cx, cy = (top[0] + chin[0]) / 2, (top[1] + chin[1]) / 2
                if hsv is None:
                    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
                sig = signature(hsv, (cx, cy, max(fw, 4.0), fh * 1.05))
                faces.append({"c": (cx, cy), "fw": max(fw, 4.0), "open": math.hypot(lo[0] - up[0], lo[1] - up[1]) / fh,
                              "sig": sig})
            faces_seen += len(faces)
            for i in inside:
                samples[i].append(faces)
    finally:
        fm.close()
    if faces_seen == 0:
        notes.append("no faces were readable while people talk - all lines are given to the Narrator")
        return
    for i, ln in enumerate(lines):
        ss = samples[i]
        if len(ss) < 2:
            continue
        tracks = []   # [{"c":..., "fw":..., "opens":[...], "sigs":[...]}]
        for faces in ss:
            used = set()
            for f in faces:
                best = None
                for ti, tr in enumerate(tracks):
                    if ti in used:
                        continue
                    d = math.hypot(f["c"][0] - tr["c"][0], f["c"][1] - tr["c"][1])
                    if d < 1.2 * max(f["fw"], tr["fw"]) and (best is None or d < best[0]):
                        best = (d, ti)
                if best is None:
                    tracks.append({"c": f["c"], "fw": f["fw"], "opens": [f["open"]], "sigs": [f["sig"]]})
                    used.add(len(tracks) - 1)
                else:
                    tr = tracks[best[1]]
                    tr["c"], tr["fw"] = f["c"], f["fw"]
                    tr["opens"].append(f["open"])
                    tr["sigs"].append(f["sig"])
                    used.add(best[1])
        need = max(2, int(0.4 * len(ss)))
        scored = []
        for tr in tracks:
            o = tr["opens"]
            if len(o) < need:
                continue
            diffs = [abs(o[k] - o[k - 1]) for k in range(1, len(o))]
            mv = 0.5 * (sum(diffs) / len(diffs)) + 0.5 * float(np.std(o)) + 0.15 * max(0.0, max(o) - min(o))
            scored.append((mv, tr))
        if not scored:
            continue
        scored.sort(key=lambda x: -x[0])
        best_mv, tr = scored[0]
        second = scored[1][0] if len(scored) > 1 else 0.0
        if best_mv < 0.012 or best_mv < 1.6 * second:
            ln["confidence"] = round(0.25 if best_mv < 0.012 else 0.35, 2)
            continue
        # which person is this face?
        sc = scene_of(scenes, (ln["start"] + ln["end"]) / 2)
        votes = {}
        for sg in tr["sigs"]:
            bestp = None
            for pid, psig in people_sigs.items():
                d = sig_dist(sg, psig) - (0.06 if pid in cast.get(sc, set()) else 0.0)
                if bestp is None or d < bestp[0]:
                    bestp = (d, pid)
            if bestp is not None and bestp[0] < 0.5:
                votes[bestp[1]] = votes.get(bestp[1], 0) + 1
        if not votes:
            ln["confidence"] = 0.3
            continue
        pid, nv = max(votes.items(), key=lambda kv: kv[1])
        sep = 1.0 - (second / best_mv if best_mv > 0 else 1.0)
        conf = 0.35 + 0.4 * min(1.0, sep) + 0.25 * (nv / float(len(tr["sigs"])))
        ln["speaker"] = pid
        ln["confidence"] = round(min(0.95, conf), 2)


# ----------------------------------------------------------------------------- main
def scene_plates(ffmpeg, src, scenes, times, dets, det_done, small_size, outdir, scene_out, notes):
    """
    🖼 The PLACE of every scene as one picture, so a copy can stand its own people in front of the same place
    (2026-11-29, the user: "it should remember all the scenes ... house, everything - only the characters are its
    own drawing"). Two steps take the people out:

      1. up to 11 frames spread over the scene are laid over each other and the MIDDLE colour of every point is
         kept (the median): whoever walks, turns or waves is in a different spot in most frames and disappears;
         what never moves - the house, the trees, the room - stays sharp. (With a camera that pans or zooms the
         frames do not lie on each other: then the one frame with the fewest people is taken instead.)
      2. people who stand still the whole scene are still there: every spot a person was found on in at least a
         third of the frames looked at is painted over from its surroundings (OpenCV inpainting).

    Written as scene_<n>.jpg; scene_out[n]["plate"] names it, ["people"] = how much of the picture people stood on
    (0..1), ["size"] = how tall the people stand in the scene (part of the picture's height: the camera's distance).
    A scene that is more than 60 % people gets no picture.
    """
    sw, sh = small_size
    by_frame = {}
    for d in dets:
        by_frame.setdefault(d["frame"], []).append(d)
    for k, (a, b) in enumerate(scenes):
        idx = [i for i, t in enumerate(times) if a <= t < b]
        if not idx:
            continue
        looked = [i for i in idx if i in det_done]
        heights = [max((d["box"][3] - d["box"][1]) / float(sh) for d in by_frame[i]) for i in looked if by_frame.get(i)]
        if heights:
            scene_out[k]["size"] = round(sorted(heights)[len(heights) // 2], 3)
        # where people stood: the share of the looked-at frames each point was covered in
        stay = np.zeros((sh, sw), np.float32)
        for i in looked:
            m = np.zeros((sh, sw), np.uint8)
            for d in by_frame.get(i, []):
                x0, y0, x1, y1 = d["box"]
                # (wider, and further DOWN: the outline found often ends at the knees - long cloth and feet are missed)
                gx, gy = (x1 - x0) * 0.14, (y1 - y0) * 0.06
                cv2.rectangle(m, (int(max(0, x0 - gx)), int(max(0, y0 - gy))),
                              (int(min(sw - 1, x1 + gx)), int(min(sh - 1, y1 + (y1 - y0) * 0.30))), 1, -1)
            stay += m
        if looked:
            stay /= float(len(looked))
        mask = (stay >= 0.34).astype(np.uint8) * 255
        share = float(mask.mean()) / 255.0
        scene_out[k]["people"] = round(share, 3)
        if share > 0.6:
            continue
        # step 1: the middle colour of up to 11 frames (not the first / last 0.3 s: a dissolve mixes two places there)
        t0, t1 = a + min(0.3, (b - a) / 4), b - min(0.3, (b - a) / 4)
        n = int(max(1, min(11, round((t1 - t0) * 2))))
        stack = []
        for j in range(n):
            f = grab_frame(ffmpeg, src, t0 + (t1 - t0) * (j + 0.5) / n, scale=True)
            if f is not None and f.shape[:2] == (sh, sw):
                stack.append(f)
        if not stack:
            continue
        if len(stack) >= 3:
            arr = np.stack(stack).astype(np.int16)
            plate = np.median(arr, axis=0).astype(np.uint8)
            # (a still camera: most points of every frame are close to the middle picture)
            still = float(np.mean(np.abs(arr - plate.astype(np.int16)) < 26))
        else:
            plate, still = stack[len(stack) // 2], 1.0
        if still < 0.80:
            # a moving camera: the one frame with the fewest people (and they are painted out below, where found)
            def cover(i):
                return sum(max(0.0, (d["box"][2] - d["box"][0]) * (d["box"][3] - d["box"][1])) for d in by_frame.get(i, [])) / float(sw * sh)
            best = min(looked or idx, key=lambda i: (round(cover(i), 2), abs(times[i] - (a + b) / 2)))
            f = grab_frame(ffmpeg, src, times[best], scale=True)
            if f is None or f.shape[:2] != (sh, sw):
                continue
            plate = f
            mask = np.zeros((sh, sw), np.uint8)
            for d in by_frame.get(best, []):
                x0, y0, x1, y1 = d["box"]
                gx, gy = (x1 - x0) * 0.08, (y1 - y0) * 0.05
                cv2.rectangle(mask, (int(max(0, x0 - gx)), int(max(0, y0 - gy))), (int(min(sw - 1, x1 + gx)), int(min(sh - 1, y1 + gy))), 255, -1)
            scene_out[k]["moving"] = True
        # step 2: who stood still is painted over from the surroundings
        if mask.any():
            grow = max(3, int(0.014 * max(sw, sh))) | 1
            mask = cv2.dilate(mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (grow, grow)))
            filled = cv2.cvtColor(cv2.inpaint(cv2.cvtColor(plate, cv2.COLOR_RGB2BGR), mask, 9, cv2.INPAINT_TELEA), cv2.COLOR_BGR2RGB)
            soft = cv2.GaussianBlur(mask, (0, 0), max(2.0, grow * 0.6)).astype(np.float32)[..., None] / 255.0
            plate = (plate.astype(np.float32) * (1 - soft) + filled.astype(np.float32) * soft).astype(np.uint8)
        fn = "scene_%d.jpg" % (k + 1)
        if cv2.imwrite(os.path.join(outdir, fn), cv2.cvtColor(plate, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 92]):
            scene_out[k]["plate"] = fn


def parse_args(argv):
    args = {"ffmpeg": None, "whisper": "large-v3", "language": "auto"}
    pos = []
    i = 0
    while i < len(argv):
        a = argv[i]
        # ("--prefer bn" = the language chosen on the page: it counts extra when the spoken language is voted on)
        if a in ("--ffmpeg", "--whisper-model", "--language", "--prefer") and i + 1 < len(argv):
            args[{"--ffmpeg": "ffmpeg", "--whisper-model": "whisper", "--language": "language", "--prefer": "prefer"}[a]] = argv[i + 1]
            i += 2
            continue
        if a.startswith("--ffmpeg="):
            args["ffmpeg"] = a.split("=", 1)[1]
        elif a.startswith("--whisper-model="):
            args["whisper"] = a.split("=", 1)[1]
        elif a.startswith("--language="):
            args["language"] = a.split("=", 1)[1]
        else:
            pos.append(a)
        i += 1
    return pos, args


def write_json(outdir, data):
    tmp = os.path.join(outdir, "video.json.tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, os.path.join(outdir, "video.json"))


def analyse(src, outdir, args):
    global np, cv2
    t_start = time.time()
    notes = []
    try:
        import numpy
        import cv2 as _cv2
        np, cv2 = numpy, _cv2
    except Exception as e:
        raise Fatal("The video analysis is not installed yet (numpy / opencv missing: %s)." % e)
    try:
        cv2.setNumThreads(max(1, (os.cpu_count() or 4) - 1))
    except Exception:
        pass
    if not os.path.isfile(src):
        raise Fatal("The video file was not found.")
    ffmpeg, ffprobe = find_tools(args["ffmpeg"])
    progress(1, "reading the video")
    info = probe_video(ffmpeg, ffprobe, src)
    duration = info["duration"]

    first = grab_frame(ffmpeg, src, 0.0)
    if first is None:
        first = grab_frame(ffmpeg, src, min(1.0, duration / 2))
    if first is None:
        raise Fatal("No picture could be read from this video (unsupported or damaged file).")
    sh, sw = first.shape[:2]
    small_size = (sw, sh)

    mp = detector = None
    os.environ.setdefault("GLOG_minloglevel", "2")
    os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
    try:
        import warnings
        warnings.filterwarnings("ignore")
        import mediapipe as _mp
        if not hasattr(_mp, "solutions"):
            raise ImportError("this MediaPipe version has no 'solutions' API")
        mp = _mp
        detector = Detector(mp)
    except Exception as e:
        notes.append("person detection not installed (%s) - no people were found" % str(e)[:150])
        mp = detector = None

    # ---- 1) frames: scene features + people
    fps = min(FRAME_FPS, MAX_FRAMES / duration)
    n_expect = max(1, int(duration * fps))
    stride = max(1, int(math.ceil(n_expect / float(MAX_DETECT_FRAMES))))
    feats, times, thumbs, dets = [], [], [], []
    det_done = set()          # (the frames people were looked for in - also the ones where nobody was found)
    progress(3, "looking at the frames")
    for fi, rgb in stream_frames(ffmpeg, src, fps, small_size):
        t = fi / fps
        times.append(t)
        feats.append(frame_features(rgb))
        thumbs.append(cv2.resize(rgb, (min(192, sw), max(1, int(sh * min(192, sw) / float(sw)))),
                                 interpolation=cv2.INTER_AREA))
        if detector is not None and fi % stride == 0:
            det_done.add(fi)
            try:
                people = detector.detect(rgb)
            except Exception as e:
                people = []
                if not any(n.startswith("person detection error") for n in notes):
                    notes.append("person detection error (%s)" % str(e)[:150])
            if people:
                hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
                for p in people:
                    describe(rgb, hsv, p)
                    p["frame"] = fi
                    p["t"] = t
                    p["fw"] = rgb.shape[1]
                    dets.append(p)
        if fi % 10 == 0:
            progress(3 + 57 * min(1.0, fi / float(n_expect)), "frames %d / %d, %d person views" % (fi, n_expect, len(dets)))
    if not times:
        raise Fatal("No frames could be read from this video (unsupported or damaged file).")
    if detector is not None and stride > 1:
        notes.append("long video: people were looked for in every %d. frame" % stride)

    # ---- 2) scenes
    progress(61, "finding the scenes")
    scenes = build_scenes(find_cuts(feats), times, duration, feats, ffmpeg, src)
    frame_scene = [scene_of(scenes, t) for t in times]

    # ---- 3) characters
    people_out, people_sigs, cast = [], {}, {}
    if dets:
        progress(63, "grouping people into characters")
        clusters = cluster(dets, frame_scene)
        step = stride / fps
        n_det_frames = len(set(d["frame"] for d in dets))
        min_views = 1 if n_det_frames <= 6 else (2 if n_det_frames <= 30 else 3)
        # a character is seen several times; one-off detections (trees, shadows ...) are dropped, unless the
        # face detector agreed in at least one view
        clusters = [c for c in clusters if len(c["frames"]) >= min_views or
                    (len(c["frames"]) >= 2 and any(d.get("faceok") for d in c["dets"]))]
        clusters.sort(key=lambda c: -len(c["frames"]))
        clusters = clusters[:MAX_PEOPLE]
        for n, c in enumerate(clusters, 1):
            pid = "p%d" % n
            progress(64 + 5 * n / float(len(clusters)), "taking the photo of person %d" % n)
            d = best_detection(c, sh)
            fn = "person_%d.jpg" % n
            try:
                full = save_person_photo(ffmpeg, src, d, d["t"], small_size, os.path.join(outdir, fn), detector)
            except Exception as e:
                notes.append("photo of %s failed (%s)" % (pid, str(e)[:120]))
                full = None
            if full is None:
                if not os.path.isfile(os.path.join(outdir, fn)):
                    fn = None
                full = d["full"]
            sc = sorted(set(frame_scene[x["frame"]] for x in c["dets"]))
            for s in sc:
                cast.setdefault(s, set()).add(pid)
            people_sigs[pid] = c["proto"]
            people_out.append({"id": pid, "photo": fn, "seconds": round(len(c["frames"]) * step, 1),
                               "fullBody": bool(full), "upperBody": bool(d["upper"] or d["full"]), "scenes": sc,
                               "firstSeen": round(min(x["t"] for x in c["dets"]), 2)})
        if not any(p["fullBody"] for p in people_out) and people_out:
            notes.append("no person was seen from head to feet - the photos show the upper body")
    elif detector is not None:
        notes.append("no people were found in the video")
    if detector is not None:
        detector.close()

    # ---- 4) place + time per scene
    progress(70, "places and times of day")
    scene_out = []
    for k, (a, b) in enumerate(scenes):
        idx = [i for i, t in enumerate(times) if a <= t < b] or [min(range(len(times)), key=lambda i: abs(times[i] - (a + b) / 2))]
        pick = sorted(set(idx[int(len(idx) * q)] for q in (0.25, 0.5, 0.75)))
        bg, tm = classify_place([thumbs[i] for i in pick])
        scene_out.append({"start": round(a, 2), "end": round(b, 2), "background": bg, "time": tm,
                          "cast": [], "lines": []})

    # ---- 4b) the place of every scene as a picture (the people taken out of it)
    progress(70, "the places as pictures")
    try:
        scene_plates(ffmpeg, src, scenes, times, dets, det_done, small_size, outdir, scene_out, notes)
    except Exception as e:
        notes.append("the pictures of the places could not be made (%s)" % str(e)[:150])

    # ---- 5) speech
    lines, lang = [], ""
    if info["audio"]:
        wav = os.path.join(outdir, "audio.wav")
        progress(70, "taking out the sound")
        if extract_audio(ffmpeg, src, wav):
            cache = os.environ.get("STUDIO_WHISPER_DIR") or os.path.join(os.path.dirname(os.path.abspath(outdir)), "whisper-models")
            lines, lang = transcribe(wav, args["whisper"], args["language"], cache, notes, args.get("prefer", ""))
        else:
            notes.append("the sound could not be read")
    else:
        notes.append("the video has no sound")
    if lang and lang not in ("bn", "hi", "en"):
        notes.append("the speech language is '%s'" % lang)
    language = lang if lang in ("bn", "hi", "en") else ""

    # ---- 6) who speaks
    if lines:
        progress(90, "finding who speaks")
        try:
            find_speakers(ffmpeg, src, lines, scenes, people_sigs, cast, small_size, mp if people_sigs else None, notes)
        except Exception as e:
            notes.append("speaker detection failed (%s)" % str(e)[:150])
            for ln in lines:
                ln.setdefault("speaker", "Narrator")
                ln.setdefault("confidence", 0.3)
        for ln in lines:
            k = scene_of(scenes, (ln["start"] + ln["end"]) / 2.0)
            scene_out[k]["lines"].append({"speaker": ln["speaker"], "start": ln["start"], "end": ln["end"],
                                          "text": ln["text"], "confidence": ln["confidence"],
                                          "heard": ln.get("heard", 1.0), "unclear": bool(ln.get("unclear"))})
            if ln["speaker"] != "Narrator":
                cast.setdefault(k, set()).add(ln["speaker"])
    order = {p["id"]: i for i, p in enumerate(people_out)}
    for k, s in enumerate(scene_out):
        s["cast"] = sorted(cast.get(k, set()), key=lambda pid: order.get(pid, 99))
        for pid in s["cast"]:
            for p in people_out:
                if p["id"] == pid and k not in p["scenes"]:
                    p["scenes"] = sorted(p["scenes"] + [k])

    result = {"duration": round(duration, 2), "language": language, "notes": notes, "people": people_out,
              "scenes": scene_out, "size": [info["width"], info["height"]],
              "analysisSeconds": round(time.time() - t_start, 1)}
    write_json(outdir, result)
    progress(100, "done: %d scenes, %d people, %d lines" % (len(scene_out), len(people_out), len(lines)))
    return 0


def main():
    pos, args = parse_args(sys.argv[1:])
    if len(pos) < 2:
        print("usage: analyze_video.py <video> <output folder> [--ffmpeg PATH] [--whisper-model large-v3] "
              "[--language auto|hi|bn|en]")
        return 2
    src, outdir = pos[0], pos[1]
    os.makedirs(outdir, exist_ok=True)
    try:
        return analyse(src, outdir, args)
    except Fatal as e:
        write_json(outdir, {"error": str(e)})
        print("VIDEO: ERROR " + str(e), flush=True)
        return 1
    except Exception as e:  # never leave the website without an answer
        import traceback
        traceback.print_exc()
        write_json(outdir, {"error": "The video could not be analysed (%s: %s)." % (type(e).__name__, e)})
        print("VIDEO: ERROR %s" % e, flush=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())

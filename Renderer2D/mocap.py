"""🏃 REAL MOVEMENT for the drawn people: recorded human motion (motion capture) instead of hand-made curves.

The walk and the run of the side-view people (profile2d.py) were worked out by rule: a foot path, a swing of the arms,
a bob of the hips, each a tidy sine. Real walking is not tidy - the heel comes down ahead of the body and rolls, the
knee gives a little under the weight, the arm hangs back a moment longer than the leg, the trunk leans and rights
itself. So the movement is now TAKEN from people who were recorded walking and running, and played on our drawings:

  the recording (a skeleton turning in 3D, 120 pictures a second)
      → the places of its joints in space, picture by picture                     (read_bvh, joints_at)
      → seen from the side, along the way the person goes                          (side view)
      → one full stride cut out of it, from one heel strike to the next            (_one_cycle)
      → as numbers that fit any body: where the ankle is under the hip (in leg lengths), how the foot tips, how
        far the arm swings and the elbow bends, how the trunk leans                (cycle)
  and profile2d asks for those numbers at each moment of a stride (leg, arms, lean).

The recordings are in mocap/*.bvh - from the CMU Graphics Lab Motion Capture Database (mocap.cs.cmu.edu; "free for use
in research and commercial projects worldwide"; created with funding from NSF EIA-0196217), in the BVH conversion by
B. Hahne. See mocap/README.txt. No AI: this is geometry on recorded numbers. If a recording is missing or cannot be
read, cycle() returns None and the drawing falls back to the old hand-made movement."""
import math
import os

HERE = os.path.dirname(os.path.abspath(__file__))
CLIPS = {"walk": "07_01.bvh", "run": "02_03.bvh"}
N = 64                      # moments kept of one stride
_cache = {}


# ------------------------------------------------------------------ reading a recording
def read_bvh(path):
    """→ (joints, frames, frame_time). joints: [{name, parent, offset, channels}], in file order; frames: lists of numbers."""
    with open(path, encoding="ascii", errors="ignore") as fh:
        tokens = fh.read().split()
    joints, stack, i = [], [], 0
    while tokens[i] != "MOTION":
        tk = tokens[i]
        if tk in ("ROOT", "JOINT"):
            joints.append({"name": tokens[i + 1], "parent": stack[-1] if stack else -1, "offset": (0.0, 0.0, 0.0), "channels": []})
            stack.append(len(joints) - 1)
            i += 2
        elif tk == "End":                                  # "End Site { OFFSET x y z }": the tip of a limb, not a joint
            stack.append(-2)
            i += 2
        elif tk == "OFFSET":
            if stack[-1] >= 0:
                joints[stack[-1]]["offset"] = (float(tokens[i + 1]), float(tokens[i + 2]), float(tokens[i + 3]))
            i += 4
        elif tk == "CHANNELS":
            n = int(tokens[i + 1])
            joints[stack[-1]]["channels"] = tokens[i + 2:i + 2 + n]
            i += 2 + n
        elif tk == "}":
            stack.pop()
            i += 1
        else:
            i += 1
    count = int(tokens[tokens.index("Frames:", i) + 1])
    ft = tokens.index("Time:", i)
    frame_time = float(tokens[ft + 1])
    per = sum(len(j["channels"]) for j in joints)
    nums = [float(v) for v in tokens[ft + 2:ft + 2 + count * per]]
    return joints, [nums[k * per:(k + 1) * per] for k in range(len(nums) // per)], frame_time


def _mul(a, b):
    return [[sum(a[r][k] * b[k][c] for k in range(3)) for c in range(3)] for r in range(3)]


def _rot(axis, deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    if axis == "X":
        return [[1, 0, 0], [0, c, -s], [0, s, c]]
    if axis == "Y":
        return [[c, 0, s], [0, 1, 0], [-s, 0, c]]
    return [[c, -s, 0], [s, c, 0], [0, 0, 1]]


def joints_at(joints, frame):
    """where every joint is in space in one picture of the recording: {name: (x, y, z)}  (y = up)"""
    out, world, k = {}, [], 0
    for j in joints:
        pos = list(j["offset"])
        rot = [[1, 0, 0], [0, 1, 0], [0, 0, 1]]
        for ch in j["channels"]:
            v = frame[k]
            k += 1
            if ch.endswith("position"):
                pos["XYZ".index(ch[0])] = v if j["parent"] < 0 else pos["XYZ".index(ch[0])] + v
            else:
                rot = _mul(rot, _rot(ch[0], v))            # (in the order the file names them)
        if j["parent"] >= 0:
            pr, pp = world[j["parent"]]
            pos = [pp[r] + sum(pr[r][c] * pos[c] for c in range(3)) for r in range(3)]
            rot = _mul(pr, rot)
        world.append((rot, pos))
        out[j["name"]] = tuple(pos)
    return out


# ------------------------------------------------------------------ one stride, seen from the side
def _side(frames_pos):
    """every joint as (forward, up) along the way the person goes"""
    a, b = frames_pos[0]["Hips"], frames_pos[-1]["Hips"]
    fx, fz = b[0] - a[0], b[2] - a[2]
    d = math.hypot(fx, fz) or 1.0
    fx, fz = fx / d, fz / d
    return [{n: (p[0] * fx + p[2] * fz, p[1]) for n, p in fp.items()} for fp in frames_pos]


def _one_cycle(side):
    """the pictures of one full stride: from a left heel strike (the left foot furthest in front of the hips) to the next"""
    lead = [f["LeftFoot"][0] - f["Hips"][0] for f in side]
    peaks = [i for i in range(3, len(lead) - 3) if lead[i] == max(lead[i - 3:i + 4]) and lead[i] > 0]
    peaks = [p for k, p in enumerate(peaks) if k == 0 or p - peaks[k - 1] > 20]
    if len(peaks) < 2:
        return None
    # (the stride in the middle of the recording: the first and the last are the start and the stop)
    k = max(0, len(peaks) // 2 - 1)
    return peaks[k], peaks[k + 1]


def _ang(dx, dy):
    """the angle of a limb from hanging straight down, forward = positive"""
    return math.atan2(dx, -dy)


def cycle(kind):
    """One stride of a recorded person as numbers for any body (None = no recording): lists of N moments, from a heel
    strike of the leg to its next one.
      ankle  (forward of the hip, height above its lowest point)  - in leg lengths
      foot   how the foot tips (radians; + = heel up, on the toes; - = toes up)
      uarm / elbow   the arm that swings WITH this leg's opposite: upper arm from hanging (+ = forward), bend of the elbow
      lean   the trunk from upright (+ = forward);   stride  ground covered in one stride, in leg lengths"""
    if kind in _cache:
        return _cache[kind]
    res = None
    try:
        path = os.path.join(HERE, "mocap", CLIPS[kind])
        joints, frames, _ = read_bvh(path)
        side = _side([joints_at(joints, fr) for fr in frames])
        span = _one_cycle(side)
        if span:
            a, b = span
            f0 = side[a]
            leg = (math.dist(f0["LeftUpLeg"], f0["LeftLeg"]) + math.dist(f0["LeftLeg"], f0["LeftFoot"])) or 1.0
            low = min(f["LeftFoot"][1] for f in side[a:b + 1])
            rest = None

            def at(i):
                f = side[i]
                hip, ank, toe = f["LeftUpLeg"], f["LeftFoot"], f["LeftToeBase"]
                sh, el, wr = f["RightArm"], f["RightForeArm"], f["RightHand"]         # the arm of the other side
                up = _ang(el[0] - sh[0], el[1] - sh[1])
                fore = _ang(wr[0] - el[0], wr[1] - el[1])
                return {"ankle": ((ank[0] - hip[0]) / leg, (ank[1] - low) / leg),
                        "foot": math.atan2(ank[1] - toe[1], max(1e-6, toe[0] - ank[0])),
                        "uarm": up, "elbow": max(0.0, fore - up),
                        "lean": math.atan2(f["Neck"][0] - f["Hips"][0], f["Neck"][1] - f["Hips"][1])}
            raw = [at(i) for i in range(a, b + 1)]
            # the foot's tip when it stands flat (the middle of the time it is on the ground) is "0"
            flat = sorted(r["foot"] for r in raw if r["ankle"][1] < 0.02)
            rest = flat[len(flat) // 2] if flat else 0.0

            def sample(key, k):
                x = k / N * (len(raw) - 1)
                i, t = int(x), x - int(x)
                p, q = raw[i][key], raw[min(len(raw) - 1, i + 1)][key]
                if isinstance(p, tuple):
                    return (p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t)
                return p + (q - p) * t
            res = {key: [sample(key, k) for k in range(N)] for key in ("ankle", "foot", "uarm", "elbow", "lean")}
            res["foot"] = [v - rest for v in res["foot"]]
            res["stride"] = abs(side[b]["Hips"][0] - side[a]["Hips"][0]) / leg
            res["lean0"] = sum(res["lean"]) / N
    except Exception as e:                                   # a missing or broken recording: the hand-made movement
        try:
            print("mocap: %s could not be used (%s) - the drawn walk is used" % (kind, e), flush=True)
        except Exception:
            pass
        res = None
    _cache[kind] = res
    return res


def at(curve, phase):
    """a value of a stride at a moment of it (phase 0 … 1), between the kept moments"""
    x = (phase % 1.0) * N
    i, t = int(x) % N, x - int(x)
    p, q = curve[i], curve[(i + 1) % N]
    if isinstance(p, tuple):
        return (p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t)
    return p + (q - p) * t

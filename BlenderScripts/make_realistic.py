"""
Animated Video Studio - "Realistic people" renderer (MPFB = MakeHuman for Blender).

The website runs this automatically:
    blender -b --factory-startup --python-exit-code 1 -P make_realistic.py -- plan.json EEVEE|CYCLES
with the environment variable BLENDER_USER_EXTENSIONS pointing at the shared extensions folder in which
install-tools.ps1 (or the "Install realistic people" button) put MPFB and the free CC0 MakeHuman asset packs.

What it does:
  * builds every character of the plan as a real-looking human (MakeHuman body, realistic skin with
    subsurface scattering, eyes, eyebrows, eyelashes, teeth, hair, clothes, shoes) from the character
    settings: man / woman / boy / girl / old man / ..., skin colour, hair style + colour, clothes colours
  * rigs it ("game engine" skeleton) and animates it procedurally with human motion:
      - breathing, weight shifts, blinking, small head movements while standing
      - a real walking / running gait (heel strike, toe-off, knee bend, arm swing, hip sway) whose speed
        matches the stride, so the feet don't slide
      - talking: lip-sync with real mouth shapes (visemes) from Rhubarb, head nods and hand gestures;
        listeners look at the speaker and nod
      - actions: wave, namaste, point, clap, bow, nod, no, think, laugh, cry, angry, scared, celebrate,
        dance, jump, fight, push, sit (a stool is added), sleep (a mat is added), fall, enter, exit, walk, run
  * real light: a photo sky (HDRI that ships with Blender) per place and time of day, sun, a soft key
    light that follows the camera, depth of field
  * film-like camera: establishing wide shot, then medium / close shots of whoever speaks, cut at the
    start of each line, slow push-in and a little hand-held movement
  * renders PNG frames (frame_00001.png ...) that the website turns into the MP4

Tested against the MPFB 2.0 API with Blender 4.5 LTS; written to also work with 4.2 and 5.x.
"""
import array
import importlib
import json
import math
import os
import random
import re
import sys
import types
import wave
import zlib

import bmesh
import bpy
from mathutils import Matrix, Quaternion, Vector

# ============================================================================ plan
ARGV = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
if not ARGV:
    raise SystemExit("Usage: blender -b -P make_realistic.py -- plan.json [EEVEE|CYCLES]")
with open(ARGV[0], encoding="utf-8-sig") as fh:
    P = json.load(fh)
ENGINE = (ARGV[1] if len(ARGV) > 1 else "EEVEE").upper()

FPS = int(P["fps"])
TOTAL = int(P["totalFrames"])
W, H = int(P["width"]), int(P["height"])
SCENES = sorted(P.get("scenes") or [], key=lambda s: float(s.get("start", 0)))
CHARS = P.get("characters") or {}
PREVIEW = P.get("mode") == "preview"
DURATION = TOTAL / FPS
DRAFT = PREVIEW or max(W, H) <= 960
# "🌟 Cinema" quality: motion blur, more light passes, 2 shadow rays, a shallower depth of field (about 2x slower)
CINEMA = bool(P.get("cinema")) and not DRAFT
SUBDIV = 0 if DRAFT else 1
ONLY_FRAMES = [int(f) for f in (P.get("renderFrames") or []) if 1 <= int(f) <= TOTAL]
# long videos: body keys on every 2nd frame (smooth curves in between); the face always gets every frame
BODY_STEP = 2 if (TOTAL > 3600 and not ONLY_FRAMES) else 1

ANIMAL_IDS = []   # characters that are animals / birds / snakes (built from the 3D cartoon models)
ANIMALS = {"snake", "buffalo", "sheep", "pig", "wolf", "camel", "eagle", "pigeon", "kingfisher", "crane", "vulture", "myna",
           "monkey", "dog", "cat", "cow", "goat", "tiger", "lion", "elephant", "horse", "deer", "rabbit", "fox",
           "jackal", "bear", "crocodile", "crow", "parrot", "sparrow", "peacock", "owl", "hen", "duck"}
TRAVEL = ("walk", "run", "enter", "exit")
KNOWN_ACTIONS = {"idle", "walk", "run", "enter", "exit", "wave", "namaste", "jump", "celebrate", "dance", "fight",
                 "push", "fall", "sit", "sleep", "laugh", "cry", "angry", "scared", "think", "point", "clap", "bow",
                 "nod", "no"}


def log(msg):
    print("REALISTIC: " + msg, flush=True)


def fail(msg):
    log("ERROR: " + msg)
    sys.stdout.flush()
    raise SystemExit(1)


def fr(t):
    """seconds -> frame number (frames start at 1)"""
    return max(1, min(TOTAL, int(round(t * FPS)) + 1))


def clamp(v, a, b):
    return max(a, min(b, v))


def smooth(x):
    x = clamp(x, 0.0, 1.0)
    return x * x * (3.0 - 2.0 * x)


def lerp(a, b, w):
    return a + (b - a) * w


def seeded(text):
    return random.Random(zlib.crc32(str(text).encode("utf-8")))


def norm_name(s):
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


def RX(a):
    return Matrix.Rotation(a, 3, "X")


def RY(a):
    return Matrix.Rotation(a, 3, "Y")


def RZ(a):
    return Matrix.Rotation(a, 3, "Z")


def R3(pitch=0.0, roll=0.0, yaw=0.0):
    """rotation in the body frame: pitch about X (left), roll about Y (back), yaw about Z (up)"""
    return RZ(yaw) @ RY(roll) @ RX(pitch)


IDENT = Matrix.Identity(3)

# ============================================================================ MPFB
def enable_mpfb():
    import addon_utils
    for name in ("bl_ext.user_default.mpfb", "bl_ext.blender_org.mpfb", "mpfb"):
        try:
            if addon_utils.enable(name, default_set=True, handle_error=lambda _e: None):
                return name
        except Exception:
            pass
    # fallback: register the shared extensions folder by hand
    root = os.environ.get("BLENDER_USER_EXTENSIONS", "")
    repo = os.path.join(root, "user_default")
    if root and os.path.isfile(os.path.join(repo, "mpfb", "blender_manifest.toml")):
        try:
            if "bl_ext" not in sys.modules:
                m = types.ModuleType("bl_ext")
                m.__path__ = []
                sys.modules["bl_ext"] = m
            if "bl_ext.user_default" not in sys.modules:
                m = types.ModuleType("bl_ext.user_default")
                m.__path__ = [repo]
                sys.modules["bl_ext.user_default"] = m
                setattr(sys.modules["bl_ext"], "user_default", m)
            if addon_utils.enable("bl_ext.user_default.mpfb", default_set=True, handle_error=lambda _e: None):
                return "bl_ext.user_default.mpfb"
        except Exception as e:
            log("Could not load MPFB from %s: %s" % (repo, e))
    return None


PKG = enable_mpfb()
if not PKG:
    fail("MPFB (MakeHuman for Blender) is not installed. Click \"Install realistic people\" in the status bar of the "
         "website (or run install-tools.ps1), then try again. Extensions folder: %s"
         % (os.environ.get("BLENDER_USER_EXTENSIONS") or "(BLENDER_USER_EXTENSIONS not set)"))
try:
    S = importlib.import_module(PKG + ".services")
except Exception as e:
    fail("MPFB is installed but could not be loaded: %s" % e)
HumanService, AssetService, FaceService, TargetService = S.HumanService, S.AssetService, S.FaceService, S.TargetService
log("MPFB loaded (%s)" % PKG)
try:
    if not AssetService.system_assets_pack_is_installed():
        fail("The MakeHuman system assets (skins, eyes, hair, clothes) are not installed. Click \"Install realistic "
             "people\" in the status bar of the website, then try again.")
except AttributeError:
    pass

# ============================================================================ clean scene
scene = bpy.context.scene
for ob in list(bpy.data.objects):
    bpy.data.objects.remove(ob, do_unlink=True)
scene.frame_start = 1
scene.frame_end = TOTAL
scene.render.fps = FPS
scene.render.fps_base = 1.0
scene.render.resolution_x = W
scene.render.resolution_y = H
scene.render.resolution_percentage = 100
COLL = scene.collection

# ============================================================================ animation helpers
def new_action(idb, name):
    ad = idb.animation_data or idb.animation_data_create()
    act = bpy.data.actions.new(name)
    ad.action = act
    return act


def _fcurve(idb, act, path, index):
    if hasattr(act, "fcurve_ensure_for_datablock"):  # Blender 4.4+ (slotted actions)
        try:
            return act.fcurve_ensure_for_datablock(idb, path, index=index)
        except Exception:
            pass
    fc = act.fcurves.find(path, index=index)
    return fc if fc else act.fcurves.new(path, index=index)


def bake(idb, act, path, index, frames, values, constant=False):
    if not frames:
        return
    fc = _fcurve(idb, act, path, index)
    kp = fc.keyframe_points
    start = len(kp)
    kp.add(len(frames))
    co = [0.0] * (2 * len(kp))
    if start:
        kp.foreach_get("co", co)
    co[2 * start::2] = [float(f) for f in frames]
    co[2 * start + 1::2] = [float(v) for v in values]
    kp.foreach_set("co", co)
    for k in kp:
        k.interpolation = "CONSTANT" if constant else "BEZIER"
        if not constant:
            k.handle_left_type = k.handle_right_type = "AUTO_CLAMPED"
    fc.update()


def compress(frames, values, eps=1e-4):
    """drop keys that lie on a flat line (keeps curves small for long videos)"""
    if len(frames) < 3:
        return frames, values
    fo, vo = [frames[0]], [values[0]]
    for i in range(1, len(frames) - 1):
        if abs(values[i] - values[i - 1]) > eps or abs(values[i + 1] - values[i]) > eps:
            fo.append(frames[i])
            vo.append(values[i])
    fo.append(frames[-1])
    vo.append(values[-1])
    return fo, vo


# ============================================================================ colours + materials
def srgb_to_linear(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def hex_rgb(h, fallback=(0.5, 0.5, 0.5)):
    """'#rrggbb' -> linear rgb"""
    try:
        h = str(h or "").strip().lstrip("#")
        if len(h) == 3:
            h = "".join(ch * 2 for ch in h)
        if len(h) != 6:
            return fallback
        return tuple(srgb_to_linear(int(h[i:i + 2], 16) / 255.0) for i in (0, 2, 4))
    except ValueError:
        return fallback


def hex_srgb(h):
    try:
        h = str(h or "").strip().lstrip("#")
        if len(h) == 3:
            h = "".join(ch * 2 for ch in h)
        if len(h) != 6:
            return None
        return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
    except ValueError:
        return None


def set_input(node, names, value):
    for n in names:
        if n in node.inputs:
            try:
                node.inputs[n].default_value = value
                return True
            except Exception:
                pass
    return False


def pbr(name, rgb, rough=0.6, metal=0.0, emit=None, strength=1.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    b = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if b is None:
        b = nt.nodes.new("ShaderNodeBsdfPrincipled")
    set_input(b, ("Base Color",), (rgb[0], rgb[1], rgb[2], 1.0))
    set_input(b, ("Roughness",), rough)
    set_input(b, ("Metallic",), metal)
    if emit is not None:
        set_input(b, ("Emission Color", "Emission"), (emit[0], emit[1], emit[2], 1.0))
        set_input(b, ("Emission Strength",), strength)
    m.diffuse_color = (rgb[0], rgb[1], rgb[2], 1.0)
    return m


def blended(m, alpha):
    try:
        m.surface_render_method = "BLENDED"  # EEVEE Next (4.2+)
    except Exception:
        try:
            m.blend_method = "BLEND"
        except Exception:
            pass
    b = next((n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if b is not None:
        set_input(b, ("Alpha",), alpha)


def mix_rgb(nt, blend, fac):
    """colour mix node -> (node, input A, input B, output); legacy MixRGB or the newer Mix node"""
    try:
        node = nt.nodes.new("ShaderNodeMixRGB")
        node.blend_type = blend
        node.inputs[0].default_value = fac
        return node, node.inputs[1], node.inputs[2], node.outputs[0]
    except Exception:
        node = nt.nodes.new("ShaderNodeMix")
        node.data_type = "RGBA"
        node.blend_type = blend
        node.inputs[0].default_value = fac
        return node, node.inputs[6], node.inputs[7], node.outputs[2]


def tint_material(m, srgb, amount=0.85):
    """recolour a textured MakeHuman material but keep the fabric / hair detail (COLOR blend)"""
    if m is None or not m.use_nodes or srgb is None:
        return False
    rgb = tuple(srgb_to_linear(c) for c in srgb)
    nt = m.node_tree
    done = False
    for b in [n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"]:
        sock = b.inputs.get("Base Color")
        if sock is None:
            continue
        if sock.is_linked:
            src = sock.links[0].from_socket
            _node, in_a, in_b, out_c = mix_rgb(nt, "COLOR", amount)
            in_b.default_value = (rgb[0], rgb[1], rgb[2], 1.0)
            nt.links.new(src, in_a)
            nt.links.new(out_c, sock)
        else:
            sock.default_value = (rgb[0], rgb[1], rgb[2], 1.0)
        done = True
    return done


# ============================================================================ asset choice
_ASSETS = {}


def assets(subdir, kind="mhclo"):
    key = (subdir, kind)
    if key not in _ASSETS:
        items = []
        try:
            paths = AssetService.list_mhmat_assets(subdir) if kind == "mhmat" else AssetService.list_mhclo_assets(subdir)
            for p in paths or []:
                p = str(p)
                items.append(((os.path.basename(os.path.dirname(p)) + "/" + os.path.splitext(os.path.basename(p))[0]).lower(), p))
        except Exception as e:
            log("Could not list %s: %s" % (subdir, e))
        items.sort()
        _ASSETS[key] = items
    return _ASSETS[key]


def is_female_name(n):
    return "female" in n or "woman" in n or "girl" in n


def is_male_name(n):
    return not is_female_name(n) and ("male" in n or "_man" in n or "boy" in n)


def pick(items, prefer, avoid=(), gender=None, required=True):
    best, best_score = None, -1e9
    for name, path in items:
        s = 0.0
        hit = False
        for i, kw in enumerate(prefer):
            if kw in name:
                s += 20 - i
                hit = True
                break
        if any(a in name for a in avoid):
            s -= 100
        if gender == "f":
            s += 4 if is_female_name(name) else (-8 if is_male_name(name) else 0)
        elif gender == "m":
            s += 4 if is_male_name(name) else (-8 if is_female_name(name) else 0)
        if required and not hit:
            s -= 50
        if s > best_score:
            best, best_score = (name, path), s
    if best is None or (required and best_score < 0):
        return None
    return best


HAIR = {
    "short": ["short02", "short01", "short03", "short"],
    "spiky": ["short04", "short03", "short"],
    "bun": ["bun", "updo", "ponytail"],
    "pigtails": ["pigtail", "braid", "ponytail"],
    "braid": ["braid", "ponytail", "long"],
    "long": ["long", "bob", "ponytail"],
    "curly": ["afro", "curl", "short"],
}
NO_HAIR = ("bald", "tiki", "none", "")
# (male preferences, female preferences)
OUTFIT = {
    "kurta": (["casualsuit", "tshirt", "shirt", "suit"], ["casualsuit", "dress", "suit"]),
    "dhoti": (["shorts", "casualsuit", "tshirt"], ["casualsuit", "dress"]),
    "shirt": (["casualsuit", "worksuit", "shirt", "suit"], ["casualsuit", "shirt", "suit"]),
    "shorts": (["shorts", "casualsuit", "sportsuit"], ["shorts", "sportsuit", "casualsuit"]),
    "uniform": (["worksuit", "casualsuit", "shirt"], ["casualsuit", "worksuit", "dress"]),
    "saree": (["casualsuit"], ["dress", "elegantsuit", "casualsuit"]),
    "salwar": (["casualsuit"], ["casualsuit", "dress", "elegantsuit"]),
    "frock": (["casualsuit"], ["dress", "casualsuit"]),
    "royal": (["elegantsuit", "suit", "casualsuit"], ["elegantsuit", "dress", "casualsuit"]),
    "robe": (["robe", "elegantsuit", "casualsuit"], ["robe", "dress", "elegantsuit"]),
    "loincloth": (["shorts", "casualsuit"], ["casualsuit", "dress"]),
    "lungi": (["shorts", "casualsuit", "tshirt"], ["casualsuit", "dress"]),
    "none": (["casualsuit"], ["casualsuit", "dress"]),
}
NOT_GARMENT = ("shoe", "boot", "sandal", "hat", "fedora", "cap", "glasses", "helmet", "mask", "sock", "beanie",
               "turban", "crown", "scarf", "glove", "bag")
FULL_BODY = ("suit", "dress", "overall", "robe", "gown", "outfit")
EXTRA_KEYS = {
    "glasses": ["glasses"],
    "cap": ["cap", "hat", "fedora", "beanie"],
    "turban": ["turban", "hat", "fedora"],
    "crown": ["crown", "hat"],
    "gamchha": ["scarf"],
    "shawl": ["shawl", "scarf"],
}

# ============================================================================ characters
BASES = {
    "man": dict(gender=1.0, age=0.5, muscle=0.55),
    "woman": dict(gender=0.0, age=0.5),
    # MakeHuman age: 0 = 1 year, 0.1875 = 11 years, 0.5 = 25 years, 1 = 90 years
    "baby": dict(gender=1.0, age=0.0, weight=0.65),
    "toddler": dict(gender=1.0, age=0.05, weight=0.6),
    "boy": dict(gender=1.0, age=0.15),
    "girl": dict(gender=0.0, age=0.15),
    "teenboy": dict(gender=1.0, age=0.28, muscle=0.5),
    "teengirl": dict(gender=0.0, age=0.28),
    "oldman": dict(gender=1.0, age=0.88, weight=0.55, muscle=0.35),
    "oldwoman": dict(gender=0.0, age=0.88, weight=0.55, muscle=0.35),
    "grandfather": dict(gender=1.0, age=0.88, weight=0.55, muscle=0.35),
    "grandmother": dict(gender=0.0, age=0.88, weight=0.55, muscle=0.35),
    "fatman": dict(gender=1.0, age=0.6, weight=0.95, muscle=0.4),
    "fatwoman": dict(gender=0.0, age=0.6, weight=0.95, muscle=0.4),
    "tallman": dict(gender=1.0, age=0.5, height=0.95, weight=0.3),
    "ghost": dict(gender=1.0, age=0.6),
}


def race_from_skin(srgb):
    if srgb is None:
        return {"asian": 0.25, "caucasian": 0.5, "african": 0.25}
    lum = 0.2126 * srgb[0] + 0.7152 * srgb[1] + 0.0722 * srgb[2]
    african = clamp((0.62 - lum) / 0.30, 0.0, 1.0) * 0.85 + 0.05
    caucasian = clamp((lum - 0.42) / 0.33, 0.0, 1.0) * 0.8 + 0.1
    asian = 0.2 + (0.15 if srgb[0] - srgb[2] < 0.25 and lum > 0.5 else 0.0)
    s = african + caucasian + asian
    return {"african": african / s, "caucasian": caucasian / s, "asian": asian / s}


def skin_for(gender, age, race, srgb):
    items = assets("skins", "mhmat")
    if not items:
        return None
    dom = max(race, key=race.get)
    age_kw = "young" if age < 0.62 else ("middleage" if age < 0.82 else "old")
    lum = 0.5 if srgb is None else 0.2126 * srgb[0] + 0.7152 * srgb[1] + 0.0722 * srgb[2]
    tone = ["dark", "brown", "african"] if lum < 0.38 else (["medium", "tan", "brown", "latin", "indian"] if lum < 0.6
                                                         else ["light", "pale", "caucasian"])
    best, best_s = None, -1e9
    for name, path in items:
        s = 0.0
        if any(b in name for b in ("zombie", "alien", "orc", "tattoo", "special", "monster", "default", "litsphere")):
            s -= 40
        if gender == "f":
            s += 6 if is_female_name(name) else (-6 if is_male_name(name) else 0)
        else:
            s += 6 if is_male_name(name) else (-6 if is_female_name(name) else 0)
        if dom in name:
            s += 4
        for r in race:
            if r != dom and r in name:
                s += race[r] * 3
        if age_kw in name:
            s += 2
        if any(t in name for t in tone):
            s += 2
        if s > best_s:
            best, best_s = (name, path), s
    return best


class Char:
    pass


# usual face of a character (the "Mood" in the character maker), as face-unit weights
MOODS = {
    "": {"x_smile": 0.08},
    "happy": {"x_smile": 0.42, "x_squint": 0.12},
    "sad": {"x_frown": 0.38, "x_browup": 0.4},
    "angry": {"x_browdown": 0.6, "x_press": 0.25, "x_sneer": 0.1},
    "serious": {"x_press": 0.15, "x_browdown": 0.1},
    "scared": {"x_browup": 0.5, "x_wide": 0.35},
}


def _smoothstep(a, b, x):
    if b == a:
        return 1.0 if x >= b else 0.0
    t = clamp((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3 - 2 * t)


# game_engine bone -> the MediaPipe pose points of the same bone in the photo ("l" = the person's left)
BODY_BONES = {"upperarm_l": (11, 13), "lowerarm_l": (13, 15), "hand_l": (15, 19),
              "upperarm_r": (12, 14), "lowerarm_r": (14, 16), "hand_r": (16, 20),
              "thigh_l": (23, 25), "calf_l": (25, 27), "thigh_r": (24, 26), "calf_r": (26, 28)}
ALONG_LIMITS = {"upperarm": (-0.15, 1.15), "lowerarm": (-0.1, 1.15), "hand": (-0.1, 1.8), "thigh": (-0.2, 1.1),
                "calf": (-0.1, 1.4)}


def _bone_key(name):
    n = name.lower()
    if n in BODY_BONES:
        return n
    side = "_l" if n.endswith("_l") else ("_r" if n.endswith("_r") else "")
    if n.startswith(("foot", "ball")) and side:
        return "calf" + side
    if n.startswith(("index", "middle", "ring", "pinky", "thumb")) and side:
        return "hand" + side
    if n.startswith(("pelvis", "spine", "clavicle", "neck", "root")):
        return "torso"
    if n == "head":
        return "head"
    return None


def _world_coords(obj, shaped):
    """rest positions of all vertices in world space (basemesh: with its body-shape keys)"""
    me = obj.data
    n = len(me.vertices)
    co = [0.0] * (3 * n)
    me.vertices.foreach_get("co", co)
    if shaped and me.shape_keys is not None:
        basis = list(co)
        for kb in me.shape_keys.key_blocks[1:]:
            if abs(kb.value) < 1e-5 or kb.mute:
                continue
            kc = [0.0] * (3 * n)
            kb.data.foreach_get("co", kc)
            for i in range(3 * n):
                co[i] += kb.value * (kc[i] - basis[i])
    mw = obj.matrix_world
    return [mw @ Vector((co[3 * i], co[3 * i + 1], co[3 * i + 2])) for i in range(n)]


def _photo_mix_nodes(mat, mask_attr, which_attr, uv_name, img_a, img_b):
    """base colour := mix(original, photo, mask * photo alpha); photo = img_a, or img_b where `which` = 1"""
    nt = mat.node_tree
    am = nt.nodes.new("ShaderNodeAttribute")
    am.attribute_name = mask_attr
    aw = nt.nodes.new("ShaderNodeAttribute")
    aw.attribute_name = which_attr
    for a in (am, aw):
        try:
            a.attribute_type = "GEOMETRY"
        except Exception:
            pass
    uvn = nt.nodes.new("ShaderNodeUVMap")
    uvn.uv_map = uv_name
    texs = []
    for im in (img_a, img_b):
        tn = nt.nodes.new("ShaderNodeTexImage")
        tn.image = im
        tn.extension = "CLIP"  # outside the photo = transparent = keep the 3D material
        nt.links.new(uvn.outputs["UV"], tn.inputs["Vector"])
        texs.append(tn)
    cm, ca, cb, co = mix_rgb(nt, "MIX", 0.0)
    nt.links.new(aw.outputs["Fac"], cm.inputs[0])
    nt.links.new(texs[0].outputs["Color"], ca)
    nt.links.new(texs[1].outputs["Color"], cb)
    am_, aa, ab, ao = mix_rgb(nt, "MIX", 0.0)
    nt.links.new(aw.outputs["Fac"], am_.inputs[0])
    nt.links.new(texs[0].outputs["Alpha"], aa)
    nt.links.new(texs[1].outputs["Alpha"], ab)
    mult = nt.nodes.new("ShaderNodeMath")
    mult.operation = "MULTIPLY"
    nt.links.new(ao, mult.inputs[0])
    nt.links.new(am.outputs["Fac"], mult.inputs[1])
    bsdfs = [x for x in nt.nodes if x.type == "BSDF_PRINCIPLED"]
    done = False
    for bsdf in bsdfs:
        sock = bsdf.inputs.get("Base Color")
        if sock is None:
            continue
        node, in_a, in_b, out_c = mix_rgb(nt, "MIX", 0.0)
        if sock.is_linked:
            nt.links.new(sock.links[0].from_socket, in_a)
        else:
            in_a.default_value = sock.default_value
        nt.links.new(co, in_b)
        nt.links.new(mult.outputs[0], node.inputs[0])
        nt.links.new(out_c, sock)
        done = True
    if not done:  # material built from node groups: blend a photo shader at the output
        out = next((x for x in nt.nodes if x.type == "OUTPUT_MATERIAL" and x.is_active_output), None)
        if out is None or not out.inputs["Surface"].is_linked:
            return False
        orig = out.inputs["Surface"].links[0].from_socket
        p2 = nt.nodes.new("ShaderNodeBsdfPrincipled")
        nt.links.new(co, p2.inputs["Base Color"])
        set_input(p2, ("Roughness",), 0.6)
        ms = nt.nodes.new("ShaderNodeMixShader")
        nt.links.new(mult.outputs[0], ms.inputs[0])
        nt.links.new(orig, ms.inputs[1])
        nt.links.new(p2.outputs[0], ms.inputs[2])
        nt.links.new(ms.outputs[0], out.inputs["Surface"])
        done = True
    return done


def apply_photo_body(name, bm, arm, cloth_objs, spec):
    """Paints the whole-body photo onto the 3D person (skin + clothes), bone by bone.

    Every vertex belongs to the bone that moves it most. Limb vertices are placed in the photo by how far along
    the bone they are and how far to the side (scaled from the 3D limb's width to the photo limb's width, so the
    3D silhouette meets the photo silhouette). Torso vertices are placed between the photo's shoulders and hips.
    The head keeps the face projection (apply_photo_face) and the 3D hair. Front and back get the same picture
    (the photo has no back)."""
    import numpy as np

    with open(spec["bodyInfo"], encoding="utf-8") as fh:
        info = json.load(fh)
    pose = {int(k): v for k, v in (info.get("pose") or {}).items()}
    if any(i not in pose for i in (11, 12, 23, 24)):
        return False
    img = bpy.data.images.load(spec["bodyImage"], check_existing=True)
    img.alpha_mode = "STRAIGHT"
    torso_img = img
    if spec.get("bodyTorso") and os.path.exists(spec["bodyTorso"]):
        torso_img = bpy.data.images.load(spec["bodyTorso"], check_existing=True)
        torso_img.alpha_mode = "STRAIGHT"
    W, H = img.size
    if W < 4 or H < 4:
        return False
    pix = np.empty(W * H * 4, dtype=np.float32)
    img.pixels.foreach_get(pix)
    alpha = pix[3::4].reshape(H, W)  # rows from the bottom

    def P(i):
        p = pose.get(i)
        return (p[0], p[1]) if p is not None and (len(p) < 3 or p[2] >= 0.25) else None

    def a_at(x, y):
        xi, yi = int(x), int(H - 1 - y)
        return alpha[yi, xi] if 0 <= xi < W and 0 <= yi < H else 0.0

    def half_width(A, B, arm):
        d = (B[0] - A[0], B[1] - A[1])
        n = math.hypot(*d) or 1.0
        px_, py_ = -d[1] / n, d[0] / n
        m = (A[0] + d[0] * 0.5, A[1] + d[1] * 0.5)
        runs = []
        for sg in (-1, 1):
            s = 0
            while s < n and a_at(m[0] + sg * px_ * s, m[1] + sg * py_ * s) > 0.4:
                s += 1
            runs.append(s)
        # an arm touching the body: one side runs on into the body -> trust the shorter side
        # (not for legs: the hip point is off-centre in the leg)
        half = min(runs) if arm and max(runs) > 1.6 * max(1, min(runs)) else sum(runs) / 2.0
        return clamp(half, 0.08 * n, 0.45 * n if arm else 0.6 * n)

    # body frame (world) from the rest skeleton
    bones = arm.data.bones
    mw = arm.matrix_world

    def bw(b, tail=False):
        return mw @ (bones[b].tail_local if tail else bones[b].head_local)

    X = (bw("upperarm_l") - bw("upperarm_r")).normalized()           # the person's left
    Z = bw("neck_01") - bw("pelvis")
    Z = (Z - X * Z.dot(X)).normalized()                               # up
    F = X.cross(Z).normalized()                                       # forward

    def img_dir(v):
        """a world direction as seen from the front, in photo pixels (x right, y down)"""
        return (v.dot(X), -v.dot(Z))

    # limb bones: mesh axis / side axis and the photo segment + its side direction
    limbs = {}
    for bname, (ia, ib) in BODY_BONES.items():
        A, B = P(ia), P(ib)
        if bname.startswith("hand") and B is None and A is not None and P(ia - 2) is not None:
            E = P(ia - 2)  # elbow -> extend the forearm to the hand
            B = (A[0] + (A[0] - E[0]) * 0.35, A[1] + (A[1] - E[1]) * 0.35)
        if A is None or B is None or bname not in bones:
            continue
        h, t = bw(bname), bw(bname, True)
        ax = t - h
        L = ax.length
        if L < 1e-5:
            continue
        ax.normalize()
        side = ax.cross(F)
        if side.length < 1e-4:
            continue
        side.normalize()
        d = (B[0] - A[0], B[1] - A[1])
        dn = math.hypot(*d) or 1.0
        n1 = (-d[1] / dn, d[0] / dn)
        si = img_dir(side)
        if n1[0] * si[0] + n1[1] * si[1] < 0:
            n1 = (-n1[0], -n1[1])
        is_arm = bname.startswith(("upperarm", "lowerarm", "hand"))
        # long dress: both legs are inside one wide skirt; measured from a leg the skirt runs on across the other
        # leg, so use the shorter (outer) side like for arms - else the leg edge samples outside the dress
        long_dress = info.get("garment") in ("long_one_piece", "top_long_skirt") or not info.get("legsSeparated", True)
        limbs[bname] = dict(h=h, ax=ax, L=L, side=side, A=A, B=B, n=n1, lats=[],
                            wp=half_width(A, B, is_arm or long_dress))

    # torso: between the shoulders and the hips (in the front view)
    shL, shR, hpL, hpR = bw("upperarm_l"), bw("upperarm_r"), bw("thigh_l"), bw("thigh_r")
    zS, zH = (shL.dot(Z) + shR.dot(Z)) / 2, (hpL.dot(Z) + hpR.dot(Z)) / 2
    pS_L, pS_R, pH_L, pH_R = P(11), P(12), P(23), P(24)

    def torso_point(p):
        x, z = p.dot(X), p.dot(Z)
        v = clamp((zS - z) / max(1e-5, zS - zH), -0.7, 1.5)
        xl = shR.dot(X) + (hpR.dot(X) - shR.dot(X)) * v
        xr = shL.dot(X) + (hpL.dot(X) - shL.dot(X)) * v
        u = clamp((x - xl) / (xr - xl) if abs(xr - xl) > 1e-5 else 0.5, -0.45, 1.45)
        top = (pS_R[0] + (pS_L[0] - pS_R[0]) * u, pS_R[1] + (pS_L[1] - pS_R[1]) * u)
        bot = (pH_R[0] + (pH_L[0] - pH_R[0]) * u, pH_R[1] + (pH_L[1] - pH_R[1]) * u)
        return (top[0] + (bot[0] - top[0]) * v, top[1] + (bot[1] - top[1]) * v)

    # pass 1: which bone owns each vertex; limb side offsets (to measure the 3D limb width)
    targets = [bm] + [o for o in cloth_objs if o is not None and o.type == "MESH"]
    per_obj = []
    for obj in targets:
        keymap = {vg.index: _bone_key(vg.name) for vg in obj.vertex_groups}
        coords = _world_coords(obj, shaped=obj is bm)
        owner = []
        for i, v in enumerate(obj.data.vertices):
            best, bwt = None, 0.0
            for g in v.groups:
                k = keymap.get(g.group)
                if k is not None and g.weight > bwt:
                    best, bwt = k, g.weight
            owner.append(best)
            if best in limbs:
                lb = limbs[best]
                limbs[best]["lats"].append(abs((coords[i] - lb["h"]).dot(lb["side"])))
        per_obj.append((obj, coords, owner))
    for lb in limbs.values():
        s = sorted(lb["lats"])
        lb["wm"] = s[int(len(s) * 0.95)] if s else 0.05

    # pass 2: photo position (UV), mask and which picture (limbs: the photo; torso: the photo without arms)
    painted = 0
    for obj, coords, owner in per_obj:
        n = len(coords)
        uv = [0.0] * (2 * n)
        mask = [0.0] * n
        which = [0.0] * n
        for i, p in enumerate(coords):
            k = owner[i]
            q = None
            if k in limbs:
                lb = limbs[k]
                r = p - lb["h"]
                lo, hi = ALONG_LIMITS[k.split("_")[0]]
                s = clamp(r.dot(lb["ax"]) / lb["L"], lo, hi)
                lat = clamp(r.dot(lb["side"]) / max(1e-5, lb["wm"]), -0.97, 0.97)
                A, B = lb["A"], lb["B"]
                q = (A[0] + (B[0] - A[0]) * s + lat * lb["wp"] * lb["n"][0],
                     A[1] + (B[1] - A[1]) * s + lat * lb["wp"] * lb["n"][1])
            elif k == "torso":
                q = torso_point(p)
                which[i] = 1.0
            if q is None:
                continue
            uv[2 * i] = q[0] / W
            uv[2 * i + 1] = 1.0 - q[1] / H
            mask[i] = 1.0
        if not any(mask):
            continue
        me = obj.data
        keep_render = next((u for u in me.uv_layers if u.active_render), None)
        layer = me.uv_layers.get("body_uv") or me.uv_layers.new(name="body_uv")
        if keep_render is not None:
            keep_render.active_render = True
        loop_v = [0] * len(me.loops)
        me.loops.foreach_get("vertex_index", loop_v)
        flat = [0.0] * (2 * len(loop_v))
        for li, vi in enumerate(loop_v):
            flat[2 * li], flat[2 * li + 1] = uv[2 * vi], uv[2 * vi + 1]
        layer.data.foreach_set("uv", flat)
        for aname, vals in (("body_mask", mask), ("body_which", which)):
            at = me.attributes.get(aname) or me.attributes.new(aname, "FLOAT", "POINT")
            at.data.foreach_set("value", vals)
        for slot in obj.material_slots:
            mat = slot.material
            if mat is None or not mat.use_nodes or any(x in mat.name.lower() for x in ("helper", "joint")):
                continue
            if mat.users > 1:
                mat = mat.copy()
                slot.material = mat
            if _photo_mix_nodes(mat, "body_mask", "body_which", "body_uv", img, torso_img):
                painted += 1
    return painted > 0


PALLU_BONES = ("pelvis", "spine_01", "spine_02", "spine_03", "neck_01", "clavicle_l", "upperarm_l", "thigh_l", "thigh_r")


def make_pallu(name, bm, arm, main_srgb, border_srgb):
    """The pallu of a saree: a cloth sash from the right hip across the chest, over the left shoulder and down the
    back. Rigged to the spine / shoulder (follows the body); its hanging end is free for the cloth simulation
    (vertex group cloth_pin: 1 = follows the body, 0 = free cloth)."""
    bpy.context.view_layer.update()
    bones = arm.data.bones
    amw = arm.matrix_world

    def bw(b, tail=False):
        return amw @ (bones[b].tail_local if tail else bones[b].head_local)

    L = (bw("upperarm_l") - bw("upperarm_r")).normalized()
    U = bw("neck_01") - bw("pelvis")
    U = (U - L * U.dot(L)).normalized()
    F = L.cross(U).normalized()
    if "ball_l" in bones and (bw("ball_l") - bw("foot_l")).dot(F) < 0:
        F = -F
    origin = bw("pelvis")
    helper = {vg.index for vg in bm.vertex_groups if vg.name.lower().startswith(("helper", "joint"))}
    pts = []
    for v, p in zip(bm.data.vertices, _world_coords(bm, shaped=True)):
        if helper and any(g.group in helper for g in v.groups):
            continue
        d = p - origin
        pts.append((d.dot(L), d.dot(F), d.dot(U)))

    def surface(c, a, front=True):
        sel = [p[1] for p in pts if abs(p[2] - c) < 0.035 and abs(p[0] - a) < 0.06]
        if not sel:
            return 0.12 if front else -0.12
        return max(sel) if front else min(sel)

    def surface_or_none(c, a, front=True):
        sel = [p[1] for p in pts if abs(p[2] - c) < 0.03 and abs(p[0] - a) < 0.035]
        if not sel:
            return None
        return max(sel) if front else min(sel)

    def body(b):
        d = b - origin
        return d.dot(L), d.dot(U)

    a_rh, c_h = body(bw("thigh_r"))
    c_c = body(bw("spine_03"))[1] + 0.05
    a_s, c_s = body(bw("clavicle_l", True))
    a_s = max(0.1, a_s)
    ctrl = [  # (lateral (+ = left), forward, up) relative to the pelvis
        (a_rh * 1.1, surface(c_h + 0.08, a_rh) + 0.025, c_h + 0.08),
        (0.0, surface(c_c - 0.1, 0.0) + 0.03, c_c - 0.1),
        (a_s * 0.55, surface(c_c + 0.05, a_s * 0.55) + 0.03, c_c + 0.05),
        (a_s * 0.85, 0.0, c_s + 0.06),
        (a_s * 0.85, surface(c_c, a_s * 0.8, False) - 0.03, c_c),
        (a_s * 0.75, surface(c_h + 0.1, a_s * 0.7, False) - 0.05, c_h + 0.05),
        (a_s * 0.7, surface(c_h - 0.2, a_s * 0.6, False) - 0.08, c_h - 0.3),
    ]
    ctrl = [Vector(p) for p in ctrl]

    def cr(p0, p1, p2, p3, t):
        return 0.5 * (2 * p1 + (p2 - p0) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t * t + (3 * p1 - p0 - 3 * p2 + p3) * t ** 3)

    ext = [ctrl[0]] + ctrl + [ctrl[-1]]
    N, M = 56, 7
    path = []
    for i in range(N):
        s = i / (N - 1) * (len(ctrl) - 1)
        k = min(int(s), len(ctrl) - 2)
        path.append(cr(ext[k], ext[k + 1], ext[k + 2], ext[k + 3], s - k))

    def world(p):
        return origin + L * p.x + F * p.y + U * p.z

    bmx = bmesh.new()
    uvl = bmx.loops.layers.uv.new("UVMap")
    rows = []
    for i, p in enumerate(path):
        t = (path[min(N - 1, i + 1)] - path[max(0, i - 1)]).normalized()
        nrm = (p - Vector((0.0, 0.0, min(p.z, c_s - 0.08)))).normalized()
        w = t.cross(nrm)
        if w.length < 1e-4:
            w = Vector((1.0, 0.0, 0.0))
        w.normalize()
        width = 0.26 + 0.1 * (i / (N - 1))
        s_i = i / (N - 1) * (len(ctrl) - 1)        # where along the control points this row is
        row = []
        for j in range(M):
            q = p + w * width * (j / (M - 1) - 0.5)
            # the drape lies on the body: every point of the front part sits just outside the chest / belly below
            # it, every point of the back part just behind the back (it was a flat board from hip to shoulder that
            # stood away from the waist)
            if s_i <= 2.4:
                sf = surface_or_none(q.z, q.x, True)
                if sf is not None:
                    q = Vector((q.x, sf + 0.022, q.z))
            elif 3.6 <= s_i <= 5.2:
                sb = surface_or_none(q.z, q.x, False)
                if sb is not None:
                    q = Vector((q.x, min(q.y, sb - 0.025), q.z))
            row.append(bmx.verts.new(world(q)))
        rows.append(row)
    for i in range(N - 1):
        for j in range(M - 1):
            f = bmx.faces.new((rows[i][j], rows[i][j + 1], rows[i + 1][j + 1], rows[i + 1][j]))
            for loop, (ii, jj) in zip(f.loops, ((i, j), (i, j + 1), (i + 1, j + 1), (i + 1, j))):
                loop[uvl].uv = (ii / (N - 1), jj / (M - 1))
    me = bpy.data.meshes.new(name + ".pallu")
    bmx.to_mesh(me)
    bmx.free()
    for poly in me.polygons:
        poly.use_smooth = True
    ob = bpy.data.objects.new(name + ".pallu", me)
    COLL.objects.link(ob)
    ob.parent = arm
    ob.matrix_parent_inverse = amw.inverted()

    # skin weights: the two nearest bones; pin: front + shoulder follow the body, the hanging end is free
    segs = [(b, bw(b), bw(b, True)) for b in PALLU_BONES if b in bones]
    groups = {b: ob.vertex_groups.new(name=b) for b, _, _ in segs}
    pin = ob.vertex_groups.new(name="cloth_pin")
    for v in me.vertices:
        ds = []
        for b, h, t_ in segs:
            ab = t_ - h
            k = clamp((v.co - h).dot(ab) / max(1e-9, ab.dot(ab)), 0.0, 1.0)
            ds.append(((v.co - (h + ab * k)).length, b))
        ds.sort()
        near = ds[:2]
        ws = [1.0 / max(1e-4, d) ** 2 for d, _ in near]
        tot = sum(ws)
        for (d, b), wv in zip(near, ws):
            groups[b].add([v.index], wv / tot, "REPLACE")
        u = (v.index // M) / (N - 1)
        pin.add([v.index], 1.0 - _smoothstep(0.6, 0.78, u), "REPLACE")
    mod = ob.modifiers.new("Armature", "ARMATURE")
    mod.object = arm
    if SUBDIV > 0:
        sub = ob.modifiers.new("Subdivision", "SUBSURF")
        sub.levels = 0
        sub.render_levels = SUBDIV

    # the saree cloth with a border along both edges
    me.materials.append(saree_material(name + ".pallu", main_srgb, border_srgb, "Y", ((0.0, True), (0.13, False),
                                                                                    (0.87, True))))
    return ob


def saree_material(name, main_srgb, border_srgb, axis, bands):
    """saree fabric: main colour with border bands along the UV axis ("X" or "Y"); bands = [(start, is_border)]"""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = next(x for x in nt.nodes if x.type == "BSDF_PRINCIPLED")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.interpolation = "CONSTANT"
    lin = lambda c: (srgb_to_linear(c[0]), srgb_to_linear(c[1]), srgb_to_linear(c[2]), 1.0)
    els = ramp.color_ramp.elements
    for i, (pos, border) in enumerate(bands):
        e = els[i] if i < len(els) else els.new(pos)
        e.position = pos
        e.color = lin(border_srgb if border else main_srgb)
    nt.links.new(tc.outputs["UV"], sep.inputs[0])
    nt.links.new(sep.outputs[axis], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    set_input(bsdf, ("Roughness",), 0.5)
    set_input(bsdf, ("Sheen Weight", "Sheen"), 0.5)
    return m


def cut_garment_above(obj, z_cut):
    """turns a full dress into the saree's petticoat: removes everything above z_cut (world, rest pose)"""
    bmx = bmesh.new()
    bmx.from_mesh(obj.data)
    mw = obj.matrix_world
    kill = [v for v in bmx.verts if (mw @ v.co).z > z_cut]
    if kill:
        bmesh.ops.delete(bmx, geom=kill, context="VERTS")
    bmx.to_mesh(obj.data)
    bmx.free()
    obj.data.update()


def lengthen_hem(obj, top_z, hem_z):
    """the saree's petticoat reaches the ankles: the free dress that is used ends at the knee (it looked like half
    a saree over bare legs). Everything below top_z (the hips) is stretched down until the hem is at hem_z, and
    flared a little so the cloth clears the shins."""
    mw = obj.matrix_world
    inv = mw.inverted()
    world = [mw @ v.co for v in obj.data.vertices]
    if not world:
        return False
    zmin = min(p.z for p in world)
    if zmin <= hem_z + 0.06 or top_z - zmin < 0.05:
        return False          # long enough already
    k = (top_z - hem_z) / (top_z - zmin)
    low = [p for p in world if p.z < zmin + 0.05]
    cx = sum(p.x for p in low) / len(low)
    cy = sum(p.y for p in low) / len(low)
    for v, p in zip(obj.data.vertices, world):
        if p.z >= top_z:
            continue
        t = (top_z - p.z) / (top_z - zmin)
        flare = 1.0 + 0.16 * t * t
        v.co = inv @ Vector((cx + (p.x - cx) * flare, cy + (p.y - cy) * flare, top_z - (top_z - p.z) * k))
    obj.data.update()
    return True


def unmask_above(bm, z_cut):
    """MPFB hides the body under clothes (MASK modifiers with 'delete' groups): show the skin above z_cut again,
    now that the dress ends at the waist (the midriff is bare in a saree)"""
    groups = [m.vertex_group for m in bm.modifiers
              if m.type == "MASK" and m.invert_vertex_group and m.vertex_group]
    if not groups:
        return
    idx = [i for i, p in enumerate(_world_coords(bm, shaped=True)) if p.z > z_cut]
    for g in groups:
        vg = bm.vertex_groups.get(g)
        if vg is not None and idx:
            vg.remove(idx)


def make_blouse(name, bm, arm, rgb_srgb):
    """A fitted saree blouse: the body's own chest + shoulders + short sleeves, a few millimetres outside the skin,
    ending just below the bust (bare midriff), with a scoop neckline. Weighted like the body, so it moves with it."""
    bpy.context.view_layer.update()
    bones = arm.data.bones
    amw = arm.matrix_world

    def bw(b, tail=False):
        return amw @ (bones[b].tail_local if tail else bones[b].head_local)

    z_bottom = bw("spine_03").z - 0.02                       # just below the bust
    neck = bw("neck_01")
    sleeve = {}
    for sd in ("l", "r"):
        h, t = bw("upperarm_" + sd), bw("upperarm_" + sd, True)
        sleeve[sd] = (h, t - h)
    coords = _world_coords(bm, shaped=True)
    names = {vg.index: vg.name for vg in bm.vertex_groups}
    bone_names = set(bones.keys())
    keep = [False] * len(coords)
    for v in bm.data.vertices:
        gs = [(g.weight, names.get(g.group, "")) for g in v.groups]
        if any(n.lower().startswith(("helper", "joint")) for _, n in gs):
            continue
        dom = max([(w, n) for w, n in gs if n in bone_names] or [(0.0, "")])[1]
        p = coords[v.index]
        if dom.startswith("upperarm_"):
            h, ax = sleeve[dom[-1]]
            keep[v.index] = (p - h).dot(ax) / max(1e-9, ax.dot(ax)) < 0.38          # short sleeve
        elif dom in ("spine_02", "spine_03", "clavicle_l", "clavicle_r"):
            scoop = abs(p.x - neck.x) < 0.075 and p.z > neck.z - 0.07 and (p - neck).y < 0  # front neckline
            keep[v.index] = p.z >= z_bottom and p.z < neck.z + 0.01 and not scoop
    bmx = bmesh.new()
    deform = bmx.verts.layers.deform.verify()
    new_v = {}
    mw3 = bm.matrix_world.to_3x3()
    groups_out = {}
    for v in bm.data.vertices:
        if not keep[v.index]:
            continue
        nrm = (mw3 @ v.normal).normalized()
        nv = bmx.verts.new(coords[v.index] + nrm * 0.004)
        new_v[v.index] = nv
    for poly in bm.data.polygons:
        vs = [new_v.get(i) for i in poly.vertices]
        if all(x is not None for x in vs):
            try:
                bmx.faces.new(vs)
            except ValueError:
                pass
    # skin weights copied from the body
    out_groups = {}
    for vi, nv in new_v.items():
        for g in bm.data.vertices[vi].groups:
            n = names.get(g.group, "")
            if n in bone_names and g.weight > 1e-4:
                gi = out_groups.setdefault(n, len(out_groups))
                nv[deform][gi] = g.weight
    me = bpy.data.meshes.new(name + ".blouse")
    bmx.to_mesh(me)
    bmx.free()
    if not me.polygons:
        raise ValueError("no chest found on the body")
    for poly in me.polygons:
        poly.use_smooth = True
    ob = bpy.data.objects.new(name + ".blouse", me)
    COLL.objects.link(ob)
    for n, gi in sorted(out_groups.items(), key=lambda kv: kv[1]):
        ob.vertex_groups.new(name=n)
    ob.parent = arm
    ob.matrix_parent_inverse = amw.inverted()
    mod = ob.modifiers.new("Armature", "ARMATURE")
    mod.object = arm
    if SUBDIV > 0:
        sub = ob.modifiers.new("Subdivision", "SUBSURF")
        sub.levels = 0
        sub.render_levels = SUBDIV
    m = pbr(name + ".blouse", tuple(srgb_to_linear(c) for c in rgb_srgb), rough=0.42)
    b = next((x for x in m.node_tree.nodes if x.type == "BSDF_PRINCIPLED"), None)
    if b is not None:
        set_input(b, ("Sheen Weight", "Sheen"), 0.6)
    me.materials.append(m)
    return ob


def _basis(p, ax, ay, az):
    """4x4 matrix: local x / y / z = ax / ay / az (scaled vectors), origin p"""
    return Matrix(((ax.x, ay.x, az.x, p.x), (ax.y, ay.y, az.y, p.y), (ax.z, ay.z, az.z, p.z), (0.0, 0.0, 0.0, 1.0)))


def _attach_bone(ob, arm, bone):
    """parents ob to a bone, keeping its current world placement (geometry is built in world coordinates)"""
    mw = ob.matrix_world.copy()
    ob.parent = arm
    ob.parent_type = "BONE"
    ob.parent_bone = bone
    bpy.context.view_layer.update()
    ob.matrix_world = mw


def add_jewellery(name, bm, arm, parts, want, married, hair=None):
    """gold jewellery (+ bindi / tilak, shakha-pola) measured on the character's own body and hung on its bones:
    want = set of "bindi", "tilak", "earrings", "necklace", "bangles" """
    bpy.context.view_layer.update()
    bones = arm.data.bones
    amw = arm.matrix_world

    def bw(b, tail=False):
        return amw @ (bones[b].tail_local if tail else bones[b].head_local)

    L = (bw("upperarm_l") - bw("upperarm_r")).normalized()
    U = bw("neck_01") - bw("pelvis")
    U = (U - L * U.dot(L)).normalized()
    F = L.cross(U).normalized()
    if "ball_l" in bones and (bw("ball_l") - bw("foot_l")).dot(F) < 0:
        F = -F
    gold = pbr(name + ".gold", (0.92, 0.6, 0.18), rough=0.22, metal=1.0)
    made = []

    def mesh_from(nm, build, mat, bone):
        bmx = bmesh.new()
        build(bmx)
        me = bpy.data.meshes.new(nm)
        bmx.to_mesh(me)
        bmx.free()
        for poly in me.polygons:
            poly.use_smooth = True
        me.materials.append(mat)
        ob = bpy.data.objects.new(nm, me)
        COLL.objects.link(ob)
        _attach_bone(ob, arm, bone)
        made.append(nm)
        return ob

    def ring(nm, pts, radius, mat, bone, cyclic=True):
        cu = bpy.data.curves.new(nm, "CURVE")
        cu.dimensions = "3D"
        cu.bevel_depth = radius
        cu.bevel_resolution = 2
        sp = cu.splines.new("POLY")
        sp.points.add(len(pts) - 1)
        for pt, p in zip(sp.points, pts):
            pt.co = (p.x, p.y, p.z, 1.0)
        sp.use_cyclic_u = cyclic
        cu.materials.append(mat)
        ob = bpy.data.objects.new(nm, cu)
        COLL.objects.link(ob)
        _attach_bone(ob, arm, bone)
        made.append(nm)
        return ob

    # body points: (world position, dominant bone)
    names = {vg.index: vg.name for vg in bm.vertex_groups}
    coords = _world_coords(bm, shaped=True)
    dom = []
    for v in bm.data.vertices:
        best, bwt = "", 0.0
        for g in v.groups:
            n = names.get(g.group, "")
            if n.lower().startswith(("helper", "joint")):
                best = ""
                break
            if n in bones and g.weight > bwt:
                best, bwt = n, g.weight
        dom.append(best)
    head_pts = [p for p, d in zip(coords, dom) if d == "head"]

    # puts points onto the OUTER skin (+ gap): looks inward from outside the body, so inner surfaces never count
    from mathutils.bvhtree import BVHTree
    polys = [list(pl.vertices) for pl in bm.data.polygons if all(dom[i] for i in pl.vertices)]
    bvh = BVHTree.FromPolygons(coords, polys) if polys else None

    def lie_on_skin(pts, gap, center):
        if bvh is None:
            return pts
        out = []
        for p in pts:
            r = p - center
            r = r - U * r.dot(U)
            if r.length < 1e-6:
                r = F.copy()
            r = (r.normalized() + U * 0.35).normalized()
            hit, _n, _i, _d = bvh.ray_cast(p + r * 0.5, -r, 0.8)
            if hit is not None and (p - hit).dot(r) < gap:
                p = hit + r * gap
            out.append(p)
        return out

    # eyes (for the face jewellery)
    eyes = parts.get("eyes")
    if eyes is not None and eyes.data.vertices:
        ev = [eyes.matrix_world @ v.co for v in eyes.data.vertices]
        E = sum(ev, Vector()) / len(ev)
        d_e = max(0.03, 2.0 * sum(abs((v - E).dot(L)) for v in ev) / len(ev))
    else:
        h0, h1 = bw("head"), bw("head", True)
        E = h0 + (h1 - h0) * 0.55 + F * 0.08
        d_e = 0.064

    def rel(p):
        r = p - E
        return r.dot(L), r.dot(U), r.dot(F)

    if head_pts and ("bindi" in want or "tilak" in want):
        cand = [p for p in head_pts if abs(rel(p)[0]) < 0.15 * d_e and 0.3 * d_e < rel(p)[1] < 0.75 * d_e]
        if cand:
            top = max(cand, key=lambda p: rel(p)[2]) + F * 0.0012
            if "tilak" in want:
                tl = pbr(name + ".tilak", (0.95, 0.35, 0.02), rough=0.6)
                mesh_from(name + ".tilak", lambda b: bmesh.ops.create_uvsphere(
                    b, u_segments=12, v_segments=8, radius=1.0,
                    matrix=_basis(top + U * 0.006, L * 0.0022, F * 0.0008, U * 0.012)), tl, "head")
            else:
                red = pbr(name + ".bindi", (0.62, 0.0, 0.02), rough=0.35)
                mesh_from(name + ".bindi", lambda b: bmesh.ops.create_uvsphere(
                    b, u_segments=16, v_segments=8, radius=1.0,
                    matrix=_basis(top, L * 0.0045, F * 0.0012, U * 0.0045)), red, "head")

    if head_pts and "earrings" in want:
        for sd, sg in (("l", 1), ("r", -1)):
            cand = [p for p in head_pts if sg * rel(p)[0] > 0 and -1.3 * d_e < rel(p)[1] < -0.1 * d_e
                    and rel(p)[2] < 0.2 * d_e]
            if not cand:
                continue
            mx = max(sg * rel(p)[0] for p in cand)
            outer = [p for p in cand if sg * rel(p)[0] > mx - 0.15 * d_e]
            lobe = min(outer, key=lambda p: rel(p)[1]) + L * (sg * 0.002)
            mesh_from("%s.earring_%s" % (name, sd), lambda b, lobe=lobe: (
                bmesh.ops.create_uvsphere(b, u_segments=10, v_segments=6, radius=0.0032,
                                          matrix=Matrix.Translation(lobe)),
                bmesh.ops.create_cone(b, cap_ends=True, segments=16, radius1=0.0085, radius2=0.0018, depth=0.015,
                                      matrix=_basis(lobe - U * 0.013, L, F, U)),
                bmesh.ops.create_uvsphere(b, u_segments=8, v_segments=6, radius=0.0022,
                                          matrix=Matrix.Translation(lobe - U * 0.023))), gold, "head")

    if head_pts and "nosering" in want and bvh is not None:
        # nose tip = frontmost face point between eye level and the mouth; the ring goes through the person's
        # left nostril wing (found by looking in from the front-left onto the outer skin)
        nose = [p for p in head_pts if abs(rel(p)[0]) < 0.25 * d_e and -1.0 * d_e < rel(p)[1] < -0.25 * d_e]
        if nose:
            tip = max(nose, key=lambda p: rel(p)[2])
            r = (F + L * 0.8).normalized()
            aim = tip + L * (0.24 * d_e) - U * (0.12 * d_e) - F * (0.12 * d_e)
            hit, _n, _i, _d = bvh.ray_cast(aim + r * 0.3, -r, 0.5)
            if hit is not None:
                c = hit + r * 0.0015 - U * 0.0052
                ax = (L * 0.85 + F * 0.15).normalized()       # the ring stands sideways, along the nostril wing
                u = U.copy()
                v = ax.cross(u).normalized()
                rad = 0.0058
                pts = [c + u * (rad * math.cos(2 * math.pi * i / 28)) + v * (rad * math.sin(2 * math.pi * i / 28))
                       for i in range(28)]
                ring(name + ".nosering", pts, 0.00065, gold, "head")
                bead = c - u * rad
                mesh_from(name + ".nosering_bead", lambda b: bmesh.ops.create_uvsphere(
                    b, u_segments=10, v_segments=6, radius=0.0016, matrix=Matrix.Translation(bead)), gold, "head")

    if head_pts and "sindoor" in want and hair is not None and bvh is not None:
        # sindoor: a red line in the centre parting, from the hairline back towards the crown, on top of the hair
        try:
            dg = bpy.context.evaluated_depsgraph_get()
            hair_bvh = BVHTree.FromObject(hair, dg)
        except Exception:
            hair_bvh = None
        if hair_bvh is not None:
            cen = sum(head_pts, Vector()) / len(head_pts)
            cen = cen + L * (E - cen).dot(L)                     # on the midline of the face
            line, run = [], 0.0
            for i in range(90):
                ang = math.radians(10 + i * 1.3)                 # from the forehead up over the top
                d = (F * math.cos(ang) + U * math.sin(ang)).normalized()
                o = cen + d * 0.4
                hh = hair_bvh.ray_cast(o, -d, 0.45)[0]
                sk = bvh.ray_cast(o, -d, 0.45)[0]
                on_hair = hh is not None and (sk is None or (hh - cen).length > (sk - cen).length - 0.001)
                if not on_hair:
                    if line:
                        break                                    # hair ended (shouldn't happen on top)
                    continue
                p = hh + d * 0.0012
                if line:
                    run += (p - line[-1]).length
                line.append(p)
                if run > 0.08:
                    break
            if len(line) >= 3:
                red = pbr(name + ".sindoor", (0.6, 0.01, 0.01), rough=0.7)
                ring(name + ".sindoor", line, 0.0013, red, "head", cyclic=False)

    if "necklace" in want:
        N = bw("neck_01")
        # the neck itself, just above its base (the collarbones would make the chain shoulder-wide)
        band = [p for p, d in zip(coords, dom) if d == "neck_01" and 0.0 < (p - N).dot(U) < 0.035]
        if band:
            lat = [(p - N).dot(L) for p in band]
            fw = [(p - N).dot(F) for p in band]
            rx = max(abs(v) for v in lat) * 1.3
            fr_, bk = max(fw) * 1.3, -min(fw) * 1.3
            pts = []
            for i in range(64):
                th = 2 * math.pi * i / 64             # 0 = front
                c = math.cos(th)
                front = max(0.0, c) ** 2
                ry = fr_ if c > 0 else bk
                pts.append(N + L * (rx * math.sin(th)) + F * (ry * c + 0.03 * front) - U * (0.012 + 0.075 * front))
            pts = lie_on_skin(pts, 0.009, N)   # over the blouse (it is 4 mm outside the skin)
            ring(name + ".necklace", pts, 0.0018, gold, "spine_03")
            low = lie_on_skin([pts[0] - U * 0.009], 0.012, N)[0]
            mesh_from(name + ".pendant", lambda b: bmesh.ops.create_uvsphere(
                b, u_segments=12, v_segments=8, radius=1.0, matrix=_basis(low, L * 0.006, F * 0.003, U * 0.009)),
                gold, "spine_03")

    if "bangles" in want:
        styles = [(pbr(name + ".shakha", (0.85, 0.83, 0.76), rough=0.35), 0.0042),
                  (pbr(name + ".pola", (0.55, 0.01, 0.02), rough=0.3), 0.0042), (gold, 0.0022)] if married \
            else [(gold, 0.0024), (gold, 0.0024), (gold, 0.0024)]
        for sd in ("l", "r"):
            if "hand_" + sd not in bones or "lowerarm_" + sd not in bones:
                continue
            w = bw("hand_" + sd)
            elbow = bw("lowerarm_" + sd)
            ax = (w - elbow).normalized()
            arm_pts = [p for p, d in zip(coords, dom) if d == "lowerarm_" + sd
                       and -0.06 < (p - w).dot(ax) < -0.02]
            r0 = max(((p - w) - ax * (p - w).dot(ax)).length for p in arm_pts) if arm_pts else 0.03
            u = ax.cross(F)
            if u.length < 1e-3:
                u = ax.cross(U)
            u.normalize()
            v = ax.cross(u).normalized()
            pos = 0.0
            for k, (m_, thick) in enumerate(styles):
                pos += thick + 0.0012
                c = w - ax * (0.028 + pos)
                r = r0 * 1.18 + thick
                pts = [c + u * (r * math.cos(2 * math.pi * i / 32)) + v * (r * math.sin(2 * math.pi * i / 32))
                       for i in range(32)]
                ring("%s.bangle_%s%d" % (name, sd, k), pts, thick, m_, "lowerarm_" + sd)
                pos += thick
    return made


HAND_PROPS = ("stick", "sword", "oar", "gun", "flute", "steering")


MADE_OUTFITS = ("royal", "robe", "kurta", "dhoti", "lungi", "vest", "loincloth")


def make_indian_outfit(name, bm, arm, outfit, top_srgb, bottom_srgb, accent_srgb):
    """Men's clothes of the stories, built around the character's own body (the free MakeHuman library has only 20
    western garments - a king, a sadhu and a farmer all came out in a shirt and trousers):
      royal  - a long robe to the ankles with a gold hem, long sleeves
      robe   - the sadhu's long robe
      kurta  - a tunic to the knee over pajama legs
      dhoti  - a short tunic over a white wrap to the calf
      lungi / vest - a short top over a long wrap to the ankle
      loincloth - bare chest, a short wrap
    Each piece is a tube lofted over the body's own outline at every height (so it fits a thin and a fat man) and
    follows the skeleton: spine, hips, and below the hips the leg of its side. Returns the pieces it made."""
    bpy.context.view_layer.update()
    bones = arm.data.bones
    amw = arm.matrix_world

    def bw(b, tail=False):
        return amw @ (bones[b].tail_local if tail else bones[b].head_local)

    L = (bw("upperarm_l") - bw("upperarm_r")).normalized()
    U = bw("neck_01") - bw("pelvis")
    U = (U - L * U.dot(L)).normalized()
    F = L.cross(U).normalized()
    if "ball_l" in bones and (bw("ball_l") - bw("foot_l")).dot(F) < 0:
        F = -F
    o = bw("pelvis")
    names = {vg.index: vg.name for vg in bm.vertex_groups}
    coords = _world_coords(bm, shaped=True)
    trunk, limb = [], {}
    for v in bm.data.vertices:
        best, bwt, helper = "", 0.0, False
        for g in v.groups:
            n = names.get(g.group, "")
            if n.lower().startswith(("helper", "joint")):
                helper = True
                break
            # (only the skeleton's own groups: the body also has groups like "Left" / "body" with full weight,
            # which made every arm vertex count as trunk - the tube then went round the outstretched arms)
            if n in bones and g.weight > bwt:
                best, bwt = n, g.weight
        if helper or not best:
            continue
        d = coords[v.index] - o
        p = (d.dot(L), d.dot(F), d.dot(U))
        if best.startswith(("upperarm", "lowerarm", "hand", "thumb", "index", "middle", "ring", "pinky", "clavicle")):
            limb.setdefault(best, []).append(coords[v.index])
        else:
            trunk.append(p)
            if best.startswith(("thigh", "calf")):
                limb.setdefault(best, []).append(coords[v.index])

    def h(b, tail=False):
        return (bw(b, tail) - o).dot(U)

    z_neck = h("neck_01") + 0.015
    z_sh = h("upperarm_l") + 0.03
    z_hip = h("thigh_l")
    z_knee = h("calf_l")
    z_ankle = h("foot_l") + 0.04
    sh_half = abs((bw("upperarm_l") - o).dot(L)) + 0.035
    made = []

    def outline(c):
        sel = [q for q in trunk if abs(q[2] - c) < 0.03]
        if len(sel) < 6:
            return None
        cl = (max(q[0] for q in sel) + min(q[0] for q in sel)) / 2
        aL = (max(q[0] for q in sel) - min(q[0] for q in sel)) / 2
        cf = (max(q[1] for q in sel) + min(q[1] for q in sel)) / 2
        aF = (max(q[1] for q in sel) - min(q[1] for q in sel)) / 2
        return cl, aL, cf, aF

    def finish(nm, bmx, weights, srgb, hem=False):
        me = bpy.data.meshes.new(nm)
        bmx.to_mesh(me)
        bmx.free()
        for poly in me.polygons:
            poly.use_smooth = True
        ob = bpy.data.objects.new(nm, me)
        COLL.objects.link(ob)
        ob.parent = arm
        ob.matrix_parent_inverse = amw.inverted()
        groups = {}
        for vi, ws in enumerate(weights):
            for b, w in ws:
                if b not in bones or w <= 0:
                    continue
                if b not in groups:
                    groups[b] = ob.vertex_groups.new(name=b)
                groups[b].add([vi], w, "REPLACE")
        ob.modifiers.new("Armature", "ARMATURE").object = arm
        if hem:
            me.materials.append(saree_material(nm, srgb, (0.86, 0.62, 0.16), "Y", ((0.0, True), (0.06, False))))
        else:
            me.materials.append(pbr(nm, tuple(srgb_to_linear(c) for c in srgb), rough=0.85))
        made.append(nm.split(".")[-1])
        return ob

    def body_tube(nm, z_top, z_bot, off, flare, srgb, neck=False, hem=False):
        """a tube over the trunk (and both legs together) from z_top down to z_bot"""
        N, S = max(6, int((z_top - z_bot) / 0.05)), 28
        bmx = bmesh.new()
        uvl = bmx.loops.layers.uv.new("UVMap")
        rows, weights = [], []
        last = None
        for i in range(N + 1):
            c = z_top + (z_bot - z_top) * i / N
            ol = outline(min(c, z_sh - 0.02)) or last
            if ol is None:
                continue
            last = ol
            cl, aL, cf, aF = ol
            if c > z_sh - 0.14:
                # at the shoulders the garment is as wide as the shoulders (the outline of the trunk alone stops
                # at the armpits)
                aL = max(aL, sh_half * clamp((c - (z_sh - 0.14)) / 0.1, 0.0, 1.0))
            below = clamp((z_hip + 0.08 - c) / max(0.05, z_hip + 0.08 - z_bot), 0.0, 1.0)
            ex = off + flare * below
            if neck and c > z_sh - 0.02:
                # from the shoulders up the tube closes in to the neck opening
                k = clamp((c - (z_sh - 0.02)) / max(0.01, z_neck - (z_sh - 0.02)), 0.0, 1.0)
                aL = aL * (1 - k) + 0.075 * k
                aF = aF * (1 - k) + 0.07 * k
            row = []
            for j in range(S):
                a = 2 * math.pi * j / S
                x = cl + (aL + ex) * math.cos(a)
                y = cf + (aF + ex) * math.sin(a)
                row.append(bmx.verts.new(o + L * x + F * y + U * c))
                # which bones carry this point
                if c >= z_hip + 0.12:
                    t = clamp((c - (z_hip + 0.12)) / max(0.05, z_sh - z_hip - 0.12), 0.0, 1.0)
                    ws = [("spine_03", t), ("spine_01", 1 - t)] if t > 0.5 else [("spine_01", 0.5 + t), ("pelvis", 0.5 - t)]
                else:
                    leg = "_l" if x > cl else "_r"
                    low = clamp((z_hip + 0.12 - c) / 0.3, 0.0, 1.0)
                    if c < z_knee:
                        ws = [("calf" + leg, 0.7), ("thigh" + leg, 0.3)]
                    else:
                        ws = [("thigh" + leg, 0.85 * low), ("pelvis", 1 - 0.85 * low)]
                weights.append(ws)
            rows.append((row, i / N))
        for (r0, v0), (r1, v1) in zip(rows, rows[1:]):
            for j in range(S):
                k = (j + 1) % S
                f = bmx.faces.new((r0[j], r0[k], r1[k], r1[j]))
                for loop, (uu, vv) in zip(f.loops, ((j / S, 1 - v0), ((j + 1) / S, 1 - v0), ((j + 1) / S, 1 - v1), (j / S, 1 - v1))):
                    loop[uvl].uv = (uu, vv)
        return finish(name + "." + nm, bmx, weights, srgb, hem)

    def limb_tube(nm, chain, srgb, off=0.018, cut=1.0):
        """a sleeve / trouser leg: a tube along the bones of an arm or a leg"""
        bmx = bmesh.new()
        bmx.loops.layers.uv.new("UVMap")
        rows, weights = [], []
        S = 14
        for bi, b in enumerate(chain):
            if b not in bones:
                continue
            a0, a1 = bw(b), bw(b, True)
            ax = a1 - a0
            ln = ax.length
            if ln < 1e-4:
                continue
            axn = ax / ln
            pts = limb.get(b, [])
            # the arm's / leg's own thickness: the middle value of its points (the largest is the shoulder muscle
            # or the hip, which made sleeves as wide as boxes)
            ds = sorted(((p - a0) - axn * (p - a0).dot(axn)).length for p in pts) or [0.045]
            rad = min(ds[int(len(ds) * 0.7)], 0.085 if b.startswith("thigh") else 0.06) + off
            side = axn.cross(F)
            if side.length < 1e-3:
                side = axn.cross(L)
            side.normalize()
            fwd = side.cross(axn).normalized()
            last_bone = bi == len(chain) - 1
            steps = 4
            for k in range(steps + 1):
                t = k / steps * (cut if last_bone else 1.0)
                if bi > 0 and k == 0:
                    continue
                if bi == 0 and k == 0 and b.startswith("upperarm"):
                    t = -0.22          # the sleeve starts inside the garment's shoulder: no bare gap between them
                c = a0 + ax * t
                rows.append([bmx.verts.new(c + (side * math.cos(2 * math.pi * j / S) + fwd * math.sin(2 * math.pi * j / S)) * rad)
                             for j in range(S)])
                weights.extend([[(b, 1.0)]] * S)
        for r0, r1 in zip(rows, rows[1:]):
            for j in range(S):
                k = (j + 1) % S
                bmx.faces.new((r0[j], r0[k], r1[k], r1[j]))
        if len(rows) < 2:
            bmx.free()
            return None
        return finish(name + "." + nm, bmx, weights, srgb)

    top = top_srgb or (0.8, 0.7, 0.55)
    bottom = bottom_srgb or (0.93, 0.92, 0.88)
    if outfit in ("royal", "robe"):
        body_tube("robe", z_neck, z_ankle, 0.03, 0.09, top, neck=True, hem=outfit == "royal")
        for sd in ("l", "r"):
            limb_tube("sleeve_" + sd, ["upperarm_" + sd, "lowerarm_" + sd], top, off=0.03 if outfit == "royal" else 0.022, cut=0.92)
        if outfit == "royal":      # a sash across the waist in the accent colour
            body_tube("sash", z_hip + 0.2, z_hip + 0.1, 0.04, 0.0, accent_srgb or (0.86, 0.62, 0.16))
    elif outfit == "kurta":
        for sd in ("l", "r"):
            limb_tube("pajama_" + sd, ["thigh_" + sd, "calf_" + sd], bottom, off=0.022, cut=0.95)
        body_tube("kurta", z_neck, z_knee + 0.06, 0.026, 0.05, top, neck=True)
        for sd in ("l", "r"):
            limb_tube("sleeve_" + sd, ["upperarm_" + sd, "lowerarm_" + sd], top, cut=0.9)
    elif outfit == "dhoti":
        body_tube("dhoti", z_hip + 0.16, z_knee - 0.2, 0.03, 0.07, bottom)
        body_tube("kurta", z_neck, z_hip - 0.12, 0.034, 0.03, top, neck=True)
        for sd in ("l", "r"):
            limb_tube("sleeve_" + sd, ["upperarm_" + sd], top, cut=0.7)
    elif outfit in ("lungi", "vest"):
        body_tube("lungi", z_hip + 0.16, z_ankle + 0.04, 0.03, 0.08, bottom)
        body_tube("vest", z_neck, z_hip + 0.06, 0.03, 0.0, top, neck=True)
        if outfit == "vest":
            for sd in ("l", "r"):
                limb_tube("sleeve_" + sd, ["upperarm_" + sd], accent_srgb or top, cut=0.55)
    elif outfit == "loincloth":
        body_tube("wrap", z_hip + 0.14, z_knee + 0.12, 0.03, 0.05, bottom)
    return made


def add_headwear_and_cape(name, bm, arm, extras, outfit, accent_srgb, main_srgb):
    """What tells a king from a villager, built on the character's own head and back (the free MakeHuman clothes
    have none of it, so a king was a man in a shirt): a gold crown with points and red stones ("crown" in the
    extras, or the royal outfit), a wound turban ("turban"), and for the royal outfit a long cape with a gold
    border hanging from the shoulders. Returns what it made."""
    want_crown = "crown" in extras or outfit == "royal"
    want_turban = "turban" in extras and not want_crown
    want_cape = outfit == "royal"
    made = []
    if not (want_crown or want_turban or want_cape):
        return made
    bpy.context.view_layer.update()
    bones = arm.data.bones
    amw = arm.matrix_world

    def bw(b, tail=False):
        return amw @ (bones[b].tail_local if tail else bones[b].head_local)

    L = (bw("upperarm_l") - bw("upperarm_r")).normalized()
    U = bw("neck_01") - bw("pelvis")
    U = (U - L * U.dot(L)).normalized()
    F = L.cross(U).normalized()
    if "ball_l" in bones and (bw("ball_l") - bw("foot_l")).dot(F) < 0:
        F = -F
    names = {vg.index: vg.name for vg in bm.vertex_groups}
    coords = _world_coords(bm, shaped=True)
    head, body = [], []
    for v in bm.data.vertices:
        gs = {names.get(g.group, ""): g.weight for g in v.groups}
        if any(n.lower().startswith(("helper", "joint")) for n in gs):
            continue
        body.append(coords[v.index])
        if gs.get("head", 0.0) > 0.6:
            head.append(coords[v.index])
    if not head:
        return made
    top = max(p.dot(U) for p in head)
    band = [p for p in head if top - 0.11 < p.dot(U) < top - 0.05]          # around the forehead
    if not band:
        band = head
    ctr = sum(band, Vector()) / len(band)
    r = max(0.07, max(((p - ctr) - U * (p - ctr).dot(U)).length for p in band))
    gold = pbr(name + ".crowngold", (0.95, 0.62, 0.16), rough=0.2, metal=1.0)

    def obj(nm, build, mat, bone="head", smooth=True):
        bmx = bmesh.new()
        build(bmx)
        me = bpy.data.meshes.new(nm)
        bmx.to_mesh(me)
        bmx.free()
        for poly in me.polygons:
            poly.use_smooth = smooth
        me.materials.append(mat)
        ob = bpy.data.objects.new(nm, me)
        COLL.objects.link(ob)
        if bone:
            _attach_bone(ob, arm, bone)
        return ob

    if want_crown:
        base = ctr + U * (top - 0.085 - ctr.dot(U))                          # the band sits low on the forehead
        # a head is longer front to back than it is wide: the crown is an oval that fits it (a circle of the
        # longer measure stood out past the ears like a tray)
        rl = max(0.06, max(abs((p - ctr).dot(L)) for p in band)) * 1.05
        rf = max(0.07, max(abs((p - ctr).dot(F)) for p in band)) * 1.05

        def rim(a, k=1.0):
            return L * (math.cos(a) * rl * k) + F * (math.sin(a) * rf * k)

        def crown(b):
            bmesh.ops.create_cone(b, cap_ends=False, segments=32, radius1=1.0, radius2=1.06, depth=0.05,
                                  matrix=_basis(base + U * 0.025, L * rl, F * rf, U))
            for i in range(8):
                a = 2 * math.pi * i / 8
                out = rim(a).normalized()
                side = U.cross(out).normalized()
                h = 0.06 if i % 2 == 0 else 0.04
                bmesh.ops.create_cone(b, cap_ends=True, segments=4, radius1=0.024, radius2=0.0, depth=h,
                                      matrix=_basis(base + rim(a, 1.05) + U * (0.05 + h / 2), side, out * 0.35, U))
        obj(name + ".crown", crown, gold, smooth=False)
        ruby = pbr(name + ".ruby", (0.6, 0.02, 0.04), rough=0.15)

        def stones(b):
            for i in range(8):
                a = 2 * math.pi * i / 8
                bmesh.ops.create_icosphere(b, subdivisions=2, radius=0.01,
                                           matrix=Matrix.Translation(base + rim(a, 1.05) + U * 0.025))
        obj(name + ".crownstones", stones, ruby)
        made.append("crown")

    if want_turban:
        cloth = pbr(name + ".turban", tuple(srgb_to_linear(c) for c in accent_srgb), rough=0.85)
        c0 = ctr + U * (top - 0.045 - ctr.dot(U))

        def turban(b):
            # three wound rolls, each a little smaller and higher, tilted like a tied turban
            for k, (rk, zk, tilt) in enumerate(((1.16, 0.0, 0.10), (1.08, 0.035, -0.12), (0.9, 0.065, 0.06))):
                up = (U + L * tilt).normalized()
                ax = up.cross(F).normalized()
                bmesh.ops.create_uvsphere(b, u_segments=24, v_segments=12, radius=1.0,
                                          matrix=_basis(c0 + U * zk, ax * r * rk, up.cross(ax).normalized() * r * rk, up * 0.052))
        obj(name + ".turban", turban, cloth)
        made.append("turban")

    if want_cape:
        sh_l, sh_r = bw("upperarm_l"), bw("upperarm_r")
        o = bw("pelvis")
        half = (sh_l - sh_r).length * 0.5 * 1.08
        z_top = (bw("neck_01") - o).dot(U) - 0.02
        z_bot = (bw("calf_l") - o).dot(U) * 0.45 if "calf_l" in bones else -0.65
        pts = [((p - o).dot(L), (p - o).dot(F), (p - o).dot(U)) for p in body]

        def back(c, a):
            sel = [q[1] for q in pts if abs(q[2] - c) < 0.04 and abs(q[0] - a) < 0.05]
            return min(sel) if sel else None

        R, C = 22, 9
        bmx = bmesh.new()
        uvl = bmx.loops.layers.uv.new("UVMap")
        rows = []
        last_back = -0.12
        for i in range(R):
            v = i / (R - 1)
            c = z_top + (z_bot - z_top) * v
            row = []
            for j in range(C):
                u = j / (C - 1)
                a = (u - 0.5) * 2 * half * (1.0 + 0.25 * v)                  # widens toward the hem
                bk = back(c, max(-half * 0.8, min(half * 0.8, a)))
                if bk is not None:
                    last_back = bk
                # hangs straight from the shoulder blades: never further in than the back above it
                depth = min(last_back, -0.1) - 0.035 - 0.05 * v + 0.03 * math.cos(u * math.pi * 6) * v
                row.append(bmx.verts.new(o + L * a + F * depth + U * c))
            rows.append(row)
        for i in range(R - 1):
            for j in range(C - 1):
                f = bmx.faces.new((rows[i][j], rows[i + 1][j], rows[i + 1][j + 1], rows[i][j + 1]))
                for loop, (ii, jj) in zip(f.loops, ((i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1))):
                    loop[uvl].uv = (jj / (C - 1), 1.0 - ii / (R - 1))
        me = bpy.data.meshes.new(name + ".cape")
        bmx.to_mesh(me)
        bmx.free()
        for poly in me.polygons:
            poly.use_smooth = True
        cape = bpy.data.objects.new(name + ".cape", me)
        COLL.objects.link(cape)
        cape.parent = arm
        cape.matrix_parent_inverse = amw.inverted()
        chain = [b for b in ("spine_03", "spine_02", "spine_01", "pelvis") if b in bones]
        groups = {b: cape.vertex_groups.new(name=b) for b in chain}
        for vx in me.vertices:
            v = (vx.index // C) / (R - 1)
            k = min(len(chain) - 1, int(v * 1.6 * (len(chain) - 1)))        # shoulders → hips over the upper 60 %
            groups[chain[k]].add([vx.index], 1.0, "REPLACE")
        cape.modifiers.new("Armature", "ARMATURE").object = arm
        me.materials.append(saree_material(name + ".cape", main_srgb, (0.86, 0.62, 0.16), "X",
                                           ((0.0, True), (0.07, False), (0.93, True))))
        made.append("cape")
    return made


def add_role_props(name, bm, arm, parts, extras, accent_srgb):
    """Things a role carries (MakeHuman has none): stick, sword, oar, gun, flute, steering wheel in the right
    hand, and a bandana over the lower face. Built along the hand, so with the arm hanging down a stick or oar
    reaches the ground. Returns the extras it made."""
    bpy.context.view_layer.update()
    bones = arm.data.bones
    amw = arm.matrix_world
    made = []
    if not ({"bandana"} | set(HAND_PROPS)) & extras:
        return made

    def bw(b, tail=False):
        return amw @ (bones[b].tail_local if tail else bones[b].head_local)

    L = (bw("upperarm_l") - bw("upperarm_r")).normalized()
    U = bw("neck_01") - bw("pelvis")
    U = (U - L * U.dot(L)).normalized()
    F = L.cross(U).normalized()
    if "ball_l" in bones and (bw("ball_l") - bw("foot_l")).dot(F) < 0:
        F = -F
    wood = pbr(name + ".wood", (0.2, 0.1, 0.04), rough=0.6)
    steel = pbr(name + ".steel", (0.6, 0.62, 0.66), rough=0.25, metal=1.0)
    dark = pbr(name + ".darkwood", (0.07, 0.035, 0.015), rough=0.5)

    def solid(nm, parts_fn, mat_, bone="hand_r"):
        bmx = bmesh.new()
        parts_fn(bmx)
        me = bpy.data.meshes.new(nm)
        bmx.to_mesh(me)
        bmx.free()
        for poly in me.polygons:
            poly.use_smooth = True
        me.materials.append(mat_)
        ob = bpy.data.objects.new(nm, me)
        COLL.objects.link(ob)
        _attach_bone(ob, arm, bone)
        return ob

    def rod(b, a, c, r, seg=12):
        ax = c - a
        if ax.length < 1e-6:
            return
        q = ax.normalized().to_track_quat("Z", "Y").to_matrix().to_4x4()
        q.translation = (a + c) / 2
        bmesh.ops.create_cone(b, cap_ends=True, segments=seg, radius1=r, radius2=r, depth=ax.length, matrix=q)

    def slab(b, ctr, ax, ay, az):
        bmesh.ops.create_cube(b, size=2.0, matrix=_basis(ctr, ax, ay, az))

    if set(HAND_PROPS) & extras and "hand_r" in bones:
        h0, h1 = bw("hand_r"), bw("hand_r", True)
        d = (h1 - h0).normalized()                        # along the fingers (down when the arm hangs)
        grip = h0 + (h1 - h0) * 0.55
        side = d.cross(F).normalized()
        if side.length < 1e-3:
            side = L.copy()
        flat = d.cross(side).normalized()
        reach = max(0.5, (grip - Vector((grip.x, grip.y, 0.0))).length * 0.75)   # grip height when hanging
        if "stick" in extras:
            solid(name + ".stick", lambda b: rod(b, grip - d * 0.08, grip + d * reach, 0.012), wood)
            made.append("stick")
        if "oar" in extras:
            def oar(b):
                rod(b, grip - d * 0.95, grip + d * reach, 0.016)
                slab(b, grip + d * (reach - 0.2), side * 0.07, flat * 0.008, d * 0.22)
            solid(name + ".oar", oar, wood)
            made.append("oar")
        if "sword" in extras:
            def sword(b):
                slab(b, grip + d * 0.45, side * 0.018, flat * 0.003, d * 0.38)
            solid(name + ".sword", sword, steel)
            solid(name + ".sword_hilt", lambda b: (rod(b, grip - d * 0.06, grip + d * 0.06, 0.014),
                                                   slab(b, grip + d * 0.07, side * 0.07, flat * 0.012, d * 0.012)), dark)
            made.append("sword")
        if "gun" in extras:
            def gun(b):
                rod(b, grip + d * 0.05, grip + d * 0.95, 0.009)
            solid(name + ".gun_barrel", gun, steel)
            solid(name + ".gun_stock", lambda b: slab(b, grip - d * 0.12, side * 0.022, flat * 0.035, d * 0.17), dark)
            made.append("gun")
        if "flute" in extras:
            solid(name + ".flute", lambda b: rod(b, grip - side * 0.18, grip + side * 0.22, 0.011), wood)
            made.append("flute")
        if "steering" in extras:
            def wheel(b):
                c = grip + flat * 0.17
                pts = [c + side * (0.17 * math.cos(2 * math.pi * i / 24)) + d * (0.17 * math.sin(2 * math.pi * i / 24))
                       for i in range(24)]
                for i in range(24):
                    rod(b, pts[i], pts[(i + 1) % 24], 0.012, seg=8)
                rod(b, c - side * 0.17, c + side * 0.17, 0.008, seg=8)
            solid(name + ".steering", wheel, dark)
            made.append("steering")

    if "bandana" in extras:
        # the lower face (below the eyes, front half of the head), a few millimetres outside the skin
        eyes = parts.get("eyes")
        if eyes is not None and eyes.data.vertices:
            ev = [eyes.matrix_world @ v.co for v in eyes.data.vertices]
            E = sum(ev, Vector()) / len(ev)
            names = {vg.index: vg.name for vg in bm.vertex_groups}
            coords = _world_coords(bm, shaped=True)
            mw3 = bm.matrix_world.to_3x3()
            keep = {}
            bmx = bmesh.new()
            deform = bmx.verts.layers.deform.verify()
            for v in bm.data.vertices:
                gs = {names.get(g.group, ""): g.weight for g in v.groups}
                if any(n.lower().startswith(("helper", "joint")) for n in gs):
                    continue
                if max(gs.get("head", 0.0), gs.get("neck_01", 0.0)) < 0.5:
                    continue
                r = coords[v.index] - E
                if r.dot(U) < -0.035 and r.dot(U) > -0.16 and r.dot(F) > -0.06:
                    nv = bmx.verts.new(coords[v.index] + (mw3 @ v.normal).normalized() * 0.004)
                    nv[deform][0] = gs.get("head", 0.0)
                    nv[deform][1] = gs.get("neck_01", 0.0)
                    keep[v.index] = nv
            for poly in bm.data.polygons:
                vs = [keep.get(i) for i in poly.vertices]
                if all(x is not None for x in vs):
                    try:
                        bmx.faces.new(vs)
                    except ValueError:
                        pass
            me = bpy.data.meshes.new(name + ".bandana")
            bmx.to_mesh(me)
            bmx.free()
            if me.polygons:
                for poly in me.polygons:
                    poly.use_smooth = True
                me.materials.append(pbr(name + ".bandana", tuple(srgb_to_linear(c) for c in accent_srgb), rough=0.8))
                ob = bpy.data.objects.new(name + ".bandana", me)
                COLL.objects.link(ob)
                ob.vertex_groups.new(name="head")
                ob.vertex_groups.new(name="neck_01")
                ob.parent = arm
                ob.matrix_parent_inverse = amw.inverted()
                ob.modifiers.new("Armature", "ARMATURE").object = arm
                made.append("bandana")
    return made


def make_pleats(name, bm, arm, garment, main_srgb, border_srgb, n_pleats=8):
    """The pleats of a saree (kuchi): a fan of sharp folds tucked in at the front of the waist, falling to the
    feet just in front of the dress, with the border along the hem. Held at the waist; the lower part is free
    cloth (cloth_pin) that keeps its folds and swings with the legs."""
    bpy.context.view_layer.update()
    bones = arm.data.bones
    amw = arm.matrix_world

    def bw(b, tail=False):
        return amw @ (bones[b].tail_local if tail else bones[b].head_local)

    L = (bw("upperarm_l") - bw("upperarm_r")).normalized()
    U = bw("neck_01") - bw("pelvis")
    U = (U - L * U.dot(L)).normalized()
    F = L.cross(U).normalized()
    if "ball_l" in bones and (bw("ball_l") - bw("foot_l")).dot(F) < 0:
        F = -F
    origin = bw("pelvis")
    c_top = (bw("thigh_l") - origin).dot(U) + 0.13          # navel
    c_bot = (bw("foot_l") - origin).dot(U) - 0.02            # just above the floor
    # the front of the dress (else of the body) along the height, at the middle
    src = garment if garment is not None else bm
    pts = []
    for p in _world_coords(src, shaped=src is bm):
        d = p - origin
        if abs(d.dot(L)) < 0.07:
            pts.append((d.dot(U), d.dot(F)))

    def front(c):
        sel = [f for (cc, f) in pts if abs(cc - c) < 0.03]
        return max(sel) if sel else 0.12

    R, C = 28, 2 * n_pleats + 1
    bmx = bmesh.new()
    uvl = bmx.loops.layers.uv.new("UVMap")
    rows = []
    for i in range(R):
        v = i / (R - 1)                                      # 0 = waist, 1 = hem
        c = c_top + (c_bot - c_top) * v
        width = 0.2 + 0.1 * v
        depth = 0.018 + 0.017 * v
        f0 = front(c) + 0.012
        row = []
        for j in range(C):
            a = (j / (C - 1) - 0.5) * width
            fwd = f0 + (depth if j % 2 else 0.0)
            row.append(bmx.verts.new(origin + L * a + F * fwd + U * c))
        rows.append(row)
    for i in range(R - 1):
        for j in range(C - 1):
            f = bmx.faces.new((rows[i][j], rows[i + 1][j], rows[i + 1][j + 1], rows[i][j + 1]))
            for loop, (ii, jj) in zip(f.loops, ((i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1))):
                loop[uvl].uv = (jj / (C - 1), 1.0 - ii / (R - 1))
    me = bpy.data.meshes.new(name + ".pleats")
    bmx.to_mesh(me)
    bmx.free()
    ob = bpy.data.objects.new(name + ".pleats", me)
    COLL.objects.link(ob)
    ob.parent = arm
    ob.matrix_parent_inverse = amw.inverted()

    gp = ob.vertex_groups.new(name="pelvis")
    gl = ob.vertex_groups.new(name="thigh_l")
    gr = ob.vertex_groups.new(name="thigh_r")
    pin = ob.vertex_groups.new(name="cloth_pin")
    for vx in me.vertices:
        v = (vx.index // C) / (R - 1)
        low = _smoothstep(0.05, 0.45, v)
        gp.add([vx.index], 1.0 - low, "REPLACE")
        side = gl if (vx.co - origin).dot(L) > 0 else gr
        side.add([vx.index], low, "REPLACE")
        pin.add([vx.index], 1.0 - _smoothstep(0.08, 0.35, v), "REPLACE")
    mod = ob.modifiers.new("Armature", "ARMATURE")
    mod.object = arm
    if SUBDIV > 0:
        sub = ob.modifiers.new("Subdivision", "SUBSURF")
        sub.levels = 0
        sub.render_levels = SUBDIV
    # border along the hem (bottom of the UV = the hem)
    me.materials.append(saree_material(name + ".pleats", main_srgb, border_srgb, "Y", ((0.0, True), (0.07, False))))
    return ob


def apply_photo_face(name, bm, arm, parts, spec):
    """Projects the face texture made by the photo analysis onto the basemesh face.

    UVs come from a front projection, aligned so the photo's eyes sit on the 3D eyes and the photo's mouth
    on the 3D mouth. A vertex mask blends the photo in only on the face (not the eye sockets - the real 3D eyes
    and lids stay - and not the sides / back of the head). The texture follows the mesh, so the lips move
    with the visemes."""
    with open(spec["photoInfo"], encoding="utf-8") as fh:
        info = json.load(fh)
    tex = info.get("tex") or {}
    if not all(k in tex for k in ("eyeL", "eyeR", "mouth")):
        return False
    eyes = parts.get("eyes")
    if eyes is None or not eyes.data.vertices:
        log("%s: no 3D eyes - the photo face needs them to line up." % name)
        return False
    bpy.context.view_layer.update()
    inv_b = bm.matrix_world.inverted()
    bones = arm.data.bones
    m = inv_b.to_3x3() @ arm.matrix_world.to_3x3()
    L = (m @ (bones["upperarm_l"].head_local - bones["upperarm_r"].head_local)).normalized()
    U = m @ (bones["head"].tail_local - bones["neck_01"].head_local)
    U = (U - L * U.dot(L)).normalized()
    F = L.cross(U).normalized()  # forward (left x up)

    ev = [inv_b @ (eyes.matrix_world @ v.co) for v in eyes.data.vertices]
    ec = sum(ev, Vector()) / len(ev)
    head_pt = inv_b @ (arm.matrix_world @ bones["head"].head_local)
    if (ec - head_pt).dot(F) < 0:
        F = -F
    el = [v for v in ev if (v - ec).dot(L) > 0]
    er = [v for v in ev if (v - ec).dot(L) <= 0]
    if not el or not er:
        return False
    eL = sum(el, Vector()) / len(el)
    eR = sum(er, Vector()) / len(er)
    emid = (eL + eR) / 2
    d_m = (eL - eR).length
    if d_m < 1e-6:
        return False

    # mouth height: front of the upper teeth, else a typical face
    mouth_b = -1.15 * d_m
    teeth = parts.get("teeth")
    if teeth is not None and teeth.data.vertices:
        tv = [inv_b @ (teeth.matrix_world @ v.co) for v in teeth.data.vertices]
        front = sorted(tv, key=lambda v: (v - emid).dot(F), reverse=True)[:max(4, len(tv) // 6)]
        mouth_b = sum(((v - emid).dot(U) for v in front)) / len(front) - 0.05 * d_m

    eyeL, eyeR, mouth = tex["eyeL"], tex["eyeR"], tex["mouth"]
    u_mid, v_mid = (eyeL[0] + eyeR[0]) / 2, (eyeL[1] + eyeR[1]) / 2
    d_p = math.hypot(eyeL[0] - eyeR[0], eyeL[1] - eyeR[1])
    s_h = d_p / d_m
    s_v = (mouth[1] - v_mid) / max(1e-6, -mouth_b)
    up_ext = (v_mid - tex.get("top", [0, v_mid - 0.19])[1]) / s_v
    dn_ext = (tex.get("chin", [0, v_mid + 0.31])[1] - v_mid) / s_v
    rx = 1.05 * d_m

    # shaped positions (basis + the body-shape keys that are switched on)
    me = bm.data
    n = len(me.vertices)
    co = [0.0] * (3 * n)
    me.vertices.foreach_get("co", co)
    if me.shape_keys is not None:
        basis = list(co)
        for kb in me.shape_keys.key_blocks[1:]:
            if abs(kb.value) < 1e-5 or kb.mute:
                continue
            kc = [0.0] * (3 * n)
            kb.data.foreach_get("co", kc)
            val = kb.value
            for i in range(3 * n):
                co[i] += val * (kc[i] - basis[i])

    uvs = [0.0] * (2 * n)
    mask = [0.0] * n
    for i in range(n):
        p = Vector((co[3 * i], co[3 * i + 1], co[3 * i + 2])) - emid
        a, b, dpt = p.dot(L), p.dot(U), p.dot(F)
        uvs[2 * i] = u_mid + a * s_h
        uvs[2 * i + 1] = 1.0 - (v_mid - b * s_v)
        ex = a / rx
        ey = b / up_ext if b > 0 else -b / dn_ext
        w = 1.0 - _smoothstep(0.72, 1.0, math.sqrt(ex * ex + ey * ey))
        if w <= 0.0:
            continue
        w *= _smoothstep(-0.9 * d_m, -0.45 * d_m, dpt)
        for E in (eL, eR):
            q = p - (E - emid)
            dd = math.hypot(q.dot(L), q.dot(U))
            w *= _smoothstep(0.22 * d_m, 0.38 * d_m, dd)
        mask[i] = w

    keep_render = next((uv for uv in me.uv_layers if uv.active_render), None)
    layer = me.uv_layers.new(name="photo_uv")
    if keep_render is not None:
        keep_render.active_render = True
    loop_v = [0] * len(me.loops)
    me.loops.foreach_get("vertex_index", loop_v)
    flat = [0.0] * (2 * len(loop_v))
    for li, vi in enumerate(loop_v):
        flat[2 * li] = uvs[2 * vi]
        flat[2 * li + 1] = uvs[2 * vi + 1]
    layer.data.foreach_set("uv", flat)
    attr = me.attributes.get("photo_mask") or me.attributes.new("photo_mask", "FLOAT", "POINT")
    attr.data.foreach_set("value", mask)

    img = bpy.data.images.load(spec["photoFace"], check_existing=True)
    done = False
    for slot in bm.material_slots:
        mat = slot.material
        if mat is None or not mat.use_nodes or any(x in mat.name.lower() for x in ("helper", "joint")):
            continue
        if mat.users > 1:  # never change a material another character shares
            mat = mat.copy()
            slot.material = mat
        nt = mat.node_tree
        an = nt.nodes.new("ShaderNodeAttribute")
        an.attribute_name = "photo_mask"
        try:
            an.attribute_type = "GEOMETRY"
        except Exception:
            pass
        uvn = nt.nodes.new("ShaderNodeUVMap")
        uvn.uv_map = "photo_uv"
        tn = nt.nodes.new("ShaderNodeTexImage")
        tn.image = img
        tn.extension = "EXTEND"
        nt.links.new(uvn.outputs["UV"], tn.inputs["Vector"])
        bsdfs = [x for x in nt.nodes if x.type == "BSDF_PRINCIPLED"]
        if bsdfs:
            for bsdf in bsdfs:
                sock = bsdf.inputs.get("Base Color")
                if sock is None:
                    continue
                _node, in_a, in_b, out_c = mix_rgb(nt, "MIX", 0.0)
                if sock.is_linked:
                    nt.links.new(sock.links[0].from_socket, in_a)
                else:
                    in_a.default_value = sock.default_value
                nt.links.new(tn.outputs["Color"], in_b)
                nt.links.new(an.outputs["Fac"], _node.inputs[0])
                nt.links.new(out_c, sock)
                done = True
        else:  # skin built from node groups: blend a photo shader at the output
            out = next((x for x in nt.nodes if x.type == "OUTPUT_MATERIAL" and x.is_active_output), None)
            if out is None or not out.inputs["Surface"].is_linked:
                continue
            orig = out.inputs["Surface"].links[0].from_socket
            p2 = nt.nodes.new("ShaderNodeBsdfPrincipled")
            nt.links.new(tn.outputs["Color"], p2.inputs["Base Color"])
            set_input(p2, ("Roughness",), 0.5)
            set_input(p2, ("Subsurface Weight", "Subsurface"), 0.15)
            ms = nt.nodes.new("ShaderNodeMixShader")
            nt.links.new(an.outputs["Fac"], ms.inputs[0])
            nt.links.new(orig, ms.inputs[1])
            nt.links.new(p2.outputs[0], ms.inputs[2])
            nt.links.new(ms.outputs[0], out.inputs["Surface"])
            done = True
    # the photo has its own eyebrows
    if done and parts.get("eyebrows") is not None:
        parts["eyebrows"].hide_render = True
    return done


CHARACTERS = {}
used = []
for s in SCENES:
    for c in s.get("cast") or []:
        cid = c.get("id")
        if cid in CHARS and cid not in used:
            used.append(cid)


def first_part(subdir, prefer, avoid=(), gender=None):
    items = assets(subdir)
    if not items:
        return None
    hit = pick(items, prefer, avoid, gender, required=True)
    return hit or items[0]


def add_part(bm, subdir, choice, material="MAKESKIN"):
    if choice is None:
        return None
    before = set(bpy.data.objects)
    try:
        HumanService.add_mhclo_asset(choice[1], bm, asset_type=subdir, subdiv_levels=SUBDIV, material_type=material)
    except Exception as e:
        if material != "MAKESKIN":
            return add_part(bm, subdir, choice, "MAKESKIN")
        log("Could not add %s '%s': %s" % (subdir, choice[0], e))
        return None
    new = [o for o in bpy.data.objects if o not in before and o.type == "MESH"]
    return new[0] if new else None


def build_character(cid, spec):
    base = (spec.get("base") or "man").lower()
    name = (spec.get("name") or cid).strip() or cid
    if base in ANIMALS:
        ANIMAL_IDS.append(cid)   # built later from the 3D cartoon animals (MakeHuman only makes people)
        return None
    macro_extra = BASES.get(base, BASES["man"])
    gender = "m" if macro_extra.get("gender", 1.0) >= 0.5 else "f"
    age = macro_extra.get("age", 0.5)
    skin_srgb = hex_srgb(spec.get("skin"))
    race = race_from_skin(skin_srgb)
    macro = TargetService.get_default_macro_info_dict()
    for k, v in macro_extra.items():
        macro[k] = v
    macro["race"] = race
    if gender == "f":
        macro["cupsize"] = 0.5
    log("Building %s (%s, %s skin) ..." % (name, base, spec.get("skin") or "default"))

    bm = HumanService.create_human(mask_helpers=True, detailed_helpers=True, extra_vertex_groups=True,
                                   feet_on_ground=True, scale=0.1, macro_detail_dict=macro)
    bm.name = name + ".body"
    if SUBDIV > 0:
        mod = bm.modifiers.new("Subdivision", "SUBSURF")
        mod.levels = 0
        mod.render_levels = SUBDIV
    arm = HumanService.add_builtin_rig(bm, "game_engine", import_weights=True)
    if arm is None:
        fail("The MPFB 'game_engine' skeleton could not be created for %s." % name)
    arm.name = name + ".rig"

    parts = {}
    eyes = first_part("eyes", ["high", "brown", "eye"])
    parts["eyes"] = add_part(bm, "eyes", eyes, "PROCEDURAL_EYES")
    # dark brown eyes (the procedural eyes come light blue, which looked foreign on the stories' people)
    try:
        for m in (parts["eyes"].data.materials if parts["eyes"] is not None else ()):
            if m is None or not m.use_nodes:
                continue
            for node in m.node_tree.nodes:
                for inp in getattr(node, "inputs", ()):
                    if "iris" in inp.name.lower() and inp.type == "RGBA" and not inp.is_linked:
                        minor = "minor" in inp.name.lower()
                        inp.default_value = (0.045, 0.02, 0.008, 1.0) if minor else (0.09, 0.04, 0.015, 1.0)
    except Exception as e:
        log("%s: the eye colour could not be set (%s)." % (name, e))
    brow = first_part("eyebrows", ["eyebrow001", "eyebrow"] if gender == "m" else ["eyebrow010", "eyebrow009", "eyebrow"])
    parts["eyebrows"] = add_part(bm, "eyebrows", brow)
    lashes = first_part("eyelashes", ["eyelashes02", "eyelashes01", "eyelash"] if gender == "f" else ["eyelashes01", "eyelash"])
    parts["eyelashes"] = add_part(bm, "eyelashes", lashes)
    parts["teeth"] = add_part(bm, "teeth", first_part("teeth", ["teeth_base", "teeth"]))
    parts["tongue"] = add_part(bm, "tongue", first_part("tongue", ["tongue01", "tongue"]))

    hair_kind = (spec.get("hair") or "short").lower()
    hair_obj = None
    if hair_kind not in NO_HAIR:
        prefer = list(HAIR.get(hair_kind, HAIR["short"]))
        if gender == "f" and hair_kind == "short":
            prefer = ["bob", "short"] + prefer
        if base in ("oldman", "grandfather"):
            prefer = ["short04", "short02"] + prefer
        hair = pick(assets("hair"), prefer, gender=gender, required=False) if assets("hair") else None
        hair_obj = add_part(bm, "hair", hair)
        if hair_obj is not None:
            hair_rgb = hex_srgb(spec.get("hairColor")) or (0.08, 0.06, 0.05)
            if base in ("oldman", "oldwoman", "grandfather", "grandmother") and not spec.get("hairColor"):
                hair_rgb = (0.75, 0.75, 0.75)
            for m in hair_obj.data.materials:
                tint_material(m, hair_rgb, 0.9)

    # clothes
    outfit = (spec.get("outfit") or "shirt").lower()
    # costumes the 2D types draw their own way: here the nearest garment (a beggar: a man's lungi / a woman's saree)
    outfit = {"rags": "lungi" if gender == "m" else "saree", "ghagra": "saree", "plainsaree": "saree"}.get(outfit, outfit)
    prefs = OUTFIT.get(outfit, OUTFIT["shirt"])
    prefer = prefs[0] if gender == "m" else prefs[1]
    clothes = assets("clothes")
    garments = [(n, p) for n, p in clothes if not any(x in n for x in NOT_GARMENT)]
    # men's Indian clothes are built on the body (make_indian_outfit) instead of taking a western suit
    made_outfit = gender == "m" and outfit in MADE_OUTFITS and base != "ghost" and not spec.get("bodyInfo")
    top = None if made_outfit else (pick(garments, prefer, gender=gender, required=False) if garments else None)
    worn = []
    if top is not None:
        o = add_part(bm, "clothes", top)
        if o is not None:
            worn.append(("top", o))
        if not any(k in top[0] for k in FULL_BODY):
            bottom = pick(garments, ["shorts"] if outfit in ("shorts", "dhoti", "loincloth") else
                          (["skirt", "pants", "jeans", "trousers"] if gender == "f" else ["pants", "jeans", "trousers"]),
                          gender=gender, required=True)
            if bottom is not None and bottom[1] != top[1]:
                o = add_part(bm, "clothes", bottom)
                if o is not None:
                    worn.append(("bottom", o))
    elif made_outfit:
        try:
            pieces = make_indian_outfit(name, bm, arm, outfit, hex_srgb(spec.get("top")), hex_srgb(spec.get("bottom")),
                                        hex_srgb(spec.get("accent")))
            log("%s: %s made for this body (%s)" % (name, outfit, ", ".join(pieces)))
        except Exception as e:
            log("%s: the %s could not be made (%s)." % (name, outfit, e))
    else:
        log("No clothes were found in the MakeHuman assets - %s is shown in the basic body." % name)
    shoes = pick(clothes, ["shoes", "boot", "sandal"], gender=gender, required=True) if clothes else None
    cloth_objs = [o for _role, o in worn]
    if shoes is not None:
        o = add_part(bm, "clothes", shoes)
        if o is not None:
            cloth_objs.append(o)
    missing_extras = []
    for ex in spec.get("extras") or []:
        ex = str(ex).lower()
        if ex in ("crown", "turban"):
            continue          # made for the character's own head (add_headwear_and_cape), not a western hat
        keys = EXTRA_KEYS.get(ex)
        hit = pick(clothes, keys, required=True) if keys and clothes else None
        if hit is not None:
            add_part(bm, "clothes", hit)
        elif ex not in ("tilak", "bindi", "janeu", "earrings", "necklace", "bandana") + HAND_PROPS:
            missing_extras.append(ex)
    if missing_extras:
        log("%s: not available as realistic assets (left out): %s" % (name, ", ".join(missing_extras)))
    if outfit in ("kurta", "dhoti", "saree", "salwar", "frock", "royal", "robe", "loincloth", "lungi") and not made_outfit:
        log("%s: '%s' is not in the free MakeHuman clothes - the closest outfit is used in your colours." % (name, outfit))

    # long dress (saree, robe, royal robe, or a whole-body photo in a long one-piece / long skirt): the dress gets
    # a cloth simulation later (see setup_cloth). Pin weights: held at the waist / hips, free from mid-thigh down.
    photo_long = False
    if spec.get("bodyInfo") and os.path.exists(spec["bodyInfo"]):
        try:
            with open(spec["bodyInfo"], encoding="utf-8") as fh:
                photo_long = json.load(fh).get("garment") in ("long_one_piece", "top_long_skirt")
        except Exception:
            pass
    dress_obj = None
    is_saree = top is not None and (outfit == "saree" or (photo_long and gender == "f"))
    full_dress = bool(worn) and worn[0][0] == "top" and top is not None and any(k in top[0] for k in FULL_BODY)
    bpy.context.view_layer.update()
    hip_z = max(0.3, (arm.matrix_world @ arm.data.bones["thigh_l"].head_local).z)
    if is_saree and full_dress:
        # saree = petticoat + blouse + drape: the dress ends at the navel, the midriff is bare skin
        navel_z = hip_z + 0.14
        try:
            cut_garment_above(worn[0][1], navel_z)
            unmask_above(bm, navel_z)
        except Exception as e:
            log("%s: the dress could not be cut at the waist (%s)." % (name, e))
        try:
            ankle_z = (arm.matrix_world @ arm.data.bones["foot_l"].head_local).z
            if lengthen_hem(worn[0][1], hip_z, ankle_z - 0.02):
                log("%s: saree skirt lengthened to the ankles." % name)
        except Exception as e:
            log("%s: the saree skirt could not be lengthened (%s)." % (name, e))
    if full_dress and (outfit in ("saree", "robe", "royal") or photo_long) and not PREVIEW:
        dress_obj = worn[0][1]
        vg = dress_obj.vertex_groups.new(name="cloth_pin")
        mw = dress_obj.matrix_world
        for v in dress_obj.data.vertices:
            z = (mw @ v.co).z
            vg.add([v.index], _smoothstep(0.45 * hip_z, 0.95 * hip_z, z), "REPLACE")

    top_rgb = hex_srgb(spec.get("top"))
    bottom_rgb = hex_srgb(spec.get("bottom")) or top_rgb
    # saree colours as in the 2D style: the saree (petticoat, pleats, pallu) in Bottom, the blouse in Top
    saree_rgb = (bottom_rgb or top_rgb or (0.75, 0.1, 0.15)) if is_saree else None
    blouse_rgb = top_rgb or saree_rgb
    for role, o in worn:
        for m in o.data.materials:
            col = saree_rgb if (is_saree and role == "top") else (top_rgb if role == "top" else bottom_rgb)
            tint_material(m, col, 0.8)

    # saree: blouse, pallu over the left shoulder, pleats at the waist (the drape is cloth-simulated)
    cloths = [dress_obj] if dress_obj is not None else []
    if is_saree:
        border = hex_srgb(spec.get("accent")) or (0.86, 0.66, 0.2)
        try:
            make_blouse(name, bm, arm, blouse_rgb)
        except Exception as e:
            log("%s: the blouse could not be made (%s)." % (name, e))
        try:
            pallu = make_pallu(name, bm, arm, saree_rgb, border)
            if not PREVIEW:
                cloths.append(pallu)
        except Exception as e:
            log("%s: the pallu could not be made (%s)." % (name, e))
        try:
            pleats = make_pleats(name, bm, arm, worn[0][1] if worn else None, saree_rgb, border)
            if not PREVIEW:
                cloths.append(pleats)
        except Exception as e:
            log("%s: the saree pleats could not be made (%s)." % (name, e))

    # jewellery: the Extras (earrings, necklace, bindi, tilak) for anyone; a saree woman wears earrings, a
    # necklace and bangles (+ a bindi unless elderly), married-age women shakha-pola - as in the 2D style
    if base != "ghost":
        ex_set = {str(e).lower() for e in spec.get("extras") or []}
        want = ex_set & {"earrings", "necklace", "bindi", "tilak"}
        married = False
        if is_saree and gender == "f":
            want |= {"earrings", "necklace", "bangles"}
            if age < 0.82 and "tilak" not in want:
                want.add("bindi")
            married = 0.3 < age < 0.82
            if age >= 0.3:   # adults: a small gold nose ring (left nostril)
                want.add("nosering")
            if married:      # married-age women: sindoor in the hair parting (as in the 2D style)
                want.add("sindoor")
        if want:
            try:
                add_jewellery(name, bm, arm, parts, want, married, hair=hair_obj)
            except Exception as e:
                log("%s: the jewellery could not be made (%s)." % (name, e))
        try:
            add_role_props(name, bm, arm, parts, ex_set, hex_srgb(spec.get("accent")) or (0.6, 0.1, 0.1))
        except Exception as e:
            log("%s: the things they carry could not be made (%s)." % (name, e))
        try:
            worn_extra = add_headwear_and_cape(name, bm, arm, ex_set, outfit,
                                               hex_srgb(spec.get("accent")) or (0.75, 0.2, 0.1),
                                               hex_srgb(spec.get("accent")) or (0.55, 0.05, 0.08))
            if worn_extra:
                log("%s wears: %s (made for this character)" % (name, ", ".join(worn_extra)))
        except Exception as e:
            log("%s: crown / turban / cape could not be made (%s)." % (name, e))

    # skin (after the clothes, MPFB then hides the body under them correctly)
    skin = skin_for(gender, age, race, skin_srgb)
    if skin is not None:
        try:
            HumanService.set_character_skin(skin[1], bm, skin_type="MAKESKIN" if DRAFT else "ENHANCED_SSS",
                                            material_instances=False)
        except Exception as e:
            log("Could not set the skin '%s': %s" % (skin[0], e))

    # lip-sync + facial expressions
    try:
        has_units = FaceService.is_faceunits01_installed(force_recheck=True)
    except Exception:
        has_units = False
    try:
        FaceService.load_targets(bm, load_microsoft_visemes=True, load_arkit_faceunits=has_units)
        FaceService.interpolate_targets(bm)
    except Exception as e:
        log("%s: lip-sync shapes could not be loaded (%s) - the mouth will not move." % (name, e))

    # whole-body photo: the person's own clothes / skin from the photo, painted onto the 3D body piece by piece
    if spec.get("bodyImage") and spec.get("bodyInfo") and base != "ghost":
        try:
            if apply_photo_body(name, bm, arm, cloth_objs, spec):
                log("%s: body and clothes from the whole-body photo are used on the 3D person." % name)
        except Exception as e:
            log("%s: the whole-body photo could not be put on the 3D body (%s) - normal clothes are used." % (name, e))

    # face from the uploaded photo (projected onto the 3D head, aligned on the eyes and the mouth)
    if spec.get("photoFace") and base != "ghost":
        try:
            if apply_photo_face(name, bm, arm, parts, spec):
                log("%s: face from the photo is used on the 3D head." % name)
        except Exception as e:
            log("%s: the photo face could not be put on the 3D head (%s) - the normal face is used." % (name, e))

    if base == "ghost":
        ghost = pbr("ghost", (0.85, 0.9, 1.0), rough=0.4, emit=(0.6, 0.7, 0.9), strength=0.6)
        blended(ghost, 0.45)
        for o in [bm] + [c for c in bm.children]:
            if o.type == "MESH":
                o.data.materials.clear()
                o.data.materials.append(ghost)

    ch = Char()
    ch.id, ch.name, ch.spec, ch.base = cid, name, spec, base
    ch.body, ch.arm = bm, arm
    ch.size = clamp(float(spec.get("size") or 1.0), 0.6, 1.4)
    ch.ghost = base == "ghost" or "float" in [str(e).lower() for e in spec.get("extras") or []]
    ch.meshes = [o for o in [bm] + list(bm.children) + list(arm.children) if o.type == "MESH"]
    ch.meshes = list(dict.fromkeys(ch.meshes))
    ch.rnd = seeded(cid)
    ch.ph = [ch.rnd.uniform(0, 6.283) for _ in range(12)]
    ch.mood = MOODS.get((spec.get("mood") or "").lower(), MOODS[""])
    ch.cloths = cloths
    return ch


for cid in used:
    try:
        c = build_character(cid, CHARS[cid])
    except SystemExit:
        raise
    except Exception as e:
        fail("Could not build the realistic character '%s': %s" % (CHARS[cid].get("name") or cid, e))
    if c is not None:
        CHARACTERS[cid] = c

# ---------------------------------------------------------------- animals, birds, snakes (3D cartoon models)
ANIMAL_SCALE = 1.75 / 2.64   # a cartoon man is 2.64 units tall, a real one ~1.75 m: animals keep that ratio


def load_cartoon_builders():
    """runs only the shape / material / character-builder part of make_cartoon.py (not its scene clean-up,
    camera or animation) and returns its namespace"""
    here = os.path.dirname(os.path.abspath(globals().get("__file__") or ARGV[0]))
    path = os.path.join(here, "make_cartoon.py")
    if not os.path.exists(path):
        path = os.path.join(os.path.dirname(os.path.abspath(sys.argv[sys.argv.index("-P") + 1])), "make_cartoon.py") \
            if "-P" in sys.argv else path
    src = open(path, encoding="utf-8").read().split("\n")

    def section(title):
        for i, line in enumerate(src):
            if line.startswith("# =====") and title in line:
                return i
        raise ValueError("make_cartoon.py: section '%s' not found" % title)

    helpers_a = next(i for i, line in enumerate(src) if line.startswith("def log("))
    helpers_b = section("clean scene")
    build_a = section("colours + materials")
    build_b = section("the real person from a whole-body photo")
    code = "\n".join(src[helpers_a:helpers_b] + src[build_a:build_b])
    import array as _array
    ns = {"__name__": "cartoon_builders", "bpy": bpy, "bmesh": bmesh, "math": math, "random": random, "os": os,
          "json": json, "sys": sys, "wave": wave, "array": _array, "Vector": Vector, "TOTAL": TOTAL, "FPS": FPS,
          "W": W, "H": H, "P": P, "SCENES": [], "CHARS": {}, "PREVIEW": PREVIEW, "DURATION": DURATION,
          "STYLE": "soft3d", "PBR": True, "INK_SCALE": 0.0, "SEG_K": 1.5, "scene": scene, "COLL": COLL}
    exec(compile(code, path, "exec"), ns)
    return ns


if ANIMAL_IDS:
    try:
        CB = load_cartoon_builders()
    except Exception as e:
        CB = None
        log("Animals could not be loaded from the 3D cartoon models (%s) - they are left out." % e)
    for cid in ANIMAL_IDS:
        if CB is None:
            break
        spec = CHARS[cid]
        name = (spec.get("name") or cid).strip() or cid
        try:
            CB["GROUP"].clear()
            d = CB["build_character"](cid, dict(spec))
        except Exception as e:
            log("%s: the animal could not be built (%s) - left out." % (name, e))
            continue
        a = Char()
        a.id, a.name, a.spec, a.base, a.cartoon, a.kind = cid, name, spec, (spec.get("base") or "").lower(), d, d["kind"]
        a.size = 1.0                                    # char_state() multiplies by this
        a.scale = d["size"] * ANIMAL_SCALE              # the cartoon root carries the size
        a.top_h = d["height"] * ANIMAL_SCALE
        a.walk_speed = 1.1 * ANIMAL_SCALE * (d.get("speed_k") or 1.0)
        a.run_speed = 2.6 * ANIMAL_SCALE * (d.get("speed_k") or 1.0)
        a.rnd = seeded(cid)
        a.ph = [a.rnd.uniform(0, 6.283) for _ in range(12)]
        a.meshes = d.get("meshes") or []
        CHARACTERS[cid] = a
        log("%s: %s (3D cartoon model in the realistic scene)" % (name, d["kind"]))

if not CHARACTERS and not SCENES:
    fail("The plan has no scenes.")
log("%d realistic character(s) built" % len(CHARACTERS))

# ============================================================================ skeleton analysis
LEFT_RIGHT = (("l", 1.0), ("r", -1.0))
FINGERS = ("index", "middle", "ring", "pinky")
FINGER_REST = 0.12                          # smallest curl: a relaxed hand, never a flat board
FINGER_CASCADE = {"index": 0.85, "middle": 1.0, "ring": 1.1, "pinky": 1.2}
FINGER_JOINT = (0.8, 1.8, 2.4)              # added-up bend of joints 1, 2, 3 per unit of curl


def analyse(ch):
    arm = ch.arm
    bones = arm.data.bones
    need = ["pelvis", "spine_01", "spine_02", "spine_03", "neck_01", "head", "upperarm_l", "upperarm_r",
            "lowerarm_l", "lowerarm_r", "hand_l", "hand_r", "thigh_l", "thigh_r", "calf_l", "calf_r", "foot_l", "foot_r"]
    missing = [b for b in need if b not in bones]
    if missing:
        fail("The skeleton of %s is missing bones: %s" % (ch.name, ", ".join(missing)))
    mw = arm.matrix_world.copy()
    m3 = mw.to_3x3()

    left = (bones["upperarm_l"].head_local - bones["upperarm_r"].head_local).normalized()
    up = bones["neck_01"].head_local - bones["pelvis"].head_local
    up = (up - left * up.dot(left)).normalized()
    back = up.cross(left).normalized()
    ch.B = Matrix((left, back, up)).transposed()  # body frame -> armature space
    ch.Bi = ch.B.transposed()

    # world-space measures (MPFB works at scale 0.1, so always measure in world space)
    def wpos(b, tail=False):
        return mw @ (bones[b].tail_local if tail else bones[b].head_local)

    ch.thigh_len = (wpos("calf_l") - wpos("thigh_l")).length
    ch.calf_len = (wpos("foot_l") - wpos("calf_l")).length
    ch.leg_len = ch.thigh_len + ch.calf_len
    ch.head_h = wpos("head").z
    ch.top_h = max(ch.head_h + (wpos("head", True) - wpos("head")).length * 1.2, ch.head_h + 0.12)
    ch.hip_h = wpos("thigh_l").z

    # rest orientation of each bone + parents (hierarchy order)
    ch.order, ch.parent, ch.rest, ch.resti = [], {}, {}, {}

    def walk(b):
        ch.order.append(b.name)
        ch.parent[b.name] = b.parent.name if b.parent else None
        r = b.matrix_local.to_3x3().normalized()
        ch.rest[b.name] = r
        ch.resti[b.name] = r.transposed()
        for c in b.children:
            walk(c)

    for b in bones:
        if b.parent is None:
            walk(b)

    def body_dir(b, tail=True):
        v = (bones[b].tail_local - bones[b].head_local) if tail else bones[b].head_local
        return (ch.Bi @ v).normalized()

    # arms: rotations that take the A-pose arm to "hanging relaxed at the side"
    ch.Hu, ch.Hf, ch.Hh, ch.curl_axis, ch.close_rot, ch.fore_axis, ch.palm0 = {}, {}, {}, {}, {}, {}, {}
    for sd, sg in LEFT_RIGHT:
        target = Vector((sg * 0.17, 0.02, -1.0)).normalized()
        hu = body_dir("upperarm_" + sd).rotation_difference(target).to_matrix()
        hf = (hu @ body_dir("lowerarm_" + sd)).rotation_difference(target).to_matrix() @ hu
        hh = (hf @ body_dir("hand_" + sd)).rotation_difference(target).to_matrix() @ hf
        ch.Hu[sd], ch.Hf[sd], ch.Hh[sd] = hu, hf, hh
        ch.fore_axis[sd] = target   # the forearm's long axis in the "arm hanging" frame (forearm roll turns about it)
        axis = None
        a, b = "index_01_" + sd, "pinky_01_" + sd
        if a in bones and b in bones:
            k = hh @ (ch.Bi @ (bones[a].head_local - bones[b].head_local))
            f = hh @ body_dir(a)
            palm = hh @ Vector((0.0, 0.0, -1.0))  # MakeHuman A-pose: palms face down
            if k.length > 1e-6:
                k.normalize()
                axis = k if k.cross(f).dot(palm) >= 0 else -k
        ch.curl_axis[sd] = axis
        # palm direction with the arm hanging = the side the fingers fold towards when they curl about `axis`
        # (a small turn about the axis moves the finger along axis × finger)
        if axis is not None:
            ch.palm0[sd] = axis.cross(target).normalized()
        else:
            ch.palm0[sd] = (hh @ Vector((0.0, 0.0, -1.0))).normalized()
        # MakeHuman's rest hand has the fingers fanned wide apart (and the thumb sticking out) - a relaxed real hand
        # keeps them almost together: turn every finger most of the way towards the middle finger, the thumb a
        # little towards the index finger (these turns are made in the "arm hanging" frame, like the curl)
        ch.close_rot[sd] = {}
        mid = "middle_01_" + sd
        if mid in bones:
            dm = hh @ body_dir(mid)
            for fn, toward, k in (("index", mid, 0.75), ("ring", mid, 0.75), ("pinky", mid, 0.7),
                                  ("thumb", "index_01_" + sd, 0.3)):
                b1 = fn + "_01_" + sd
                if b1 not in bones or toward not in bones:
                    continue
                df = hh @ body_dir(b1)
                dt = dm if toward == mid else hh @ body_dir(toward)
                ch.close_rot[sd][fn] = df.rotation_difference(df.lerp(dt, k).normalized()).to_matrix()

    # world placement: controller empty under the pelvis, facing the camera (-Y) at yaw 0
    pel = wpos("pelvis")
    arm.location = arm.location - Vector((pel.x, pel.y, 0.0))
    bpy.context.view_layer.update()
    f0 = m3 @ ch.B @ Vector((0.0, -1.0, 0.0))
    ch.yaw0 = -math.pi / 2 - math.atan2(f0.y, f0.x)
    ch.left0 = (m3 @ ch.B @ Vector((1.0, 0.0, 0.0))).normalized()
    ctrl = bpy.data.objects.new(ch.name + ".ctrl", None)
    COLL.objects.link(ctrl)
    ctrl.rotation_mode = "QUATERNION"
    arm.parent = ctrl
    arm.matrix_parent_inverse = Matrix.Identity(4)
    ch.ctrl = ctrl

    for pb in arm.pose.bones:
        pb.rotation_mode = "QUATERNION"
        pb.rotation_quaternion = (1, 0, 0, 0)

    # shape keys on every mesh of the character (body, eyebrows, eyelashes, teeth, tongue, clothes)
    ch.keys = []
    for o in ch.meshes:
        sk = o.data.shape_keys if o.data else None
        if sk is None:
            continue
        ch.keys.append((o, sk, {norm_name(k.name): k.name for k in sk.key_blocks}))

    # walking speed from the leg length (bigger people take longer steps)
    L = ch.leg_len * ch.size
    ch.walk_A, ch.run_A = 0.36, 0.52
    ch.walk_cycle = 4 * L * math.sin(ch.walk_A)  # metres per full cycle (two steps)
    ch.run_cycle = 4 * L * math.sin(ch.run_A) * 1.35
    ch.walk_speed = ch.walk_cycle / (1.1 * math.sqrt(L / 0.88))
    ch.run_speed = ch.run_cycle / (0.72 * math.sqrt(L / 0.88))


for ch in CHARACTERS.values():
    if getattr(ch, "cartoon", None) is None:
        analyse(ch)

# ============================================================================ staging per scene
for s in SCENES:
    a0, b0 = float(s.get("start", 0.0)), float(s.get("end", DURATION))
    s["_a"], s["_b"] = a0, max(a0 + 0.05, b0)
    s["_cast"] = [c for c in (s.get("cast") or []) if c.get("id") in CHARACTERS]
    s["_lines"] = sorted([ln for ln in (s.get("lines") or []) if ln.get("speaker") in CHARACTERS],
                         key=lambda ln: float(ln.get("start", 0)))

warned = set()


def norm_action(a, animal=False):
    a = (a or "idle").lower()
    if animal and a in ("fly", "angry", "fight", "scared", "dance", "celebrate", "sleep", "sit"):
        return a   # animal / bird / snake actions (bake_animal)
    if a not in KNOWN_ACTIONS:
        if a not in warned:
            warned.add(a)
            log("Action '%s' is not available for realistic people - they stand and talk instead." % a)
        return "idle"
    return a


def ramp_len(D):
    return min(0.45, D / 3.0)


UPPER_BODY = {"idle", "wave", "namaste", "point", "clap", "nod", "no", "think", "laugh", "cry", "angry", "scared"}


class Seg:
    def __init__(self, a, b, act, x0, x1=None, dirn=1, r_in=0.0, r_out=0.0, speed=0.0):
        self.a, self.b, self.act = a, b, act
        self.x0, self.x1 = x0, (x0 if x1 is None else x1)
        self.dir, self.r_in, self.r_out, self.v = dirn, r_in, r_out, speed
        self.sit = act == "sit"  # sitting (also while doing an upper-body action on the stool)
        self.run_a, self.run_b = a, b  # start / end of the whole sitting period

    def dist(self, u):
        """distance travelled after u seconds (smooth start / stop)"""
        D, ri, ro, v = self.b - self.a, self.r_in, self.r_out, self.v
        u = clamp(u, 0.0, D)
        d = 0.0
        if ri > 0:
            ui = min(u, ri)
            d += ui * ui / (2 * ri)
        mid_end = D - ro
        d += max(0.0, min(u, mid_end) - ri)
        if ro > 0 and u > mid_end:
            uo = u - mid_end
            d += uo - uo * uo / (2 * ro)
        return v * d

    def speed_factor(self, u):
        D = self.b - self.a
        w = 1.0
        if self.r_in > 0:
            w = min(w, u / self.r_in)
        if self.r_out > 0:
            w = min(w, (D - u) / self.r_out)
        return clamp(w, 0.0, 1.0)

    def x_at(self, t):
        if self.act not in TRAVEL:
            return self.x0
        return self.x0 + self.dir * self.dist(t - self.a)


def travel_seg(ch, a, b, act, x, dirn, r_in=True, r_out=True, v=None):
    D = b - a
    r = ramp_len(D)
    ri, ro = (r if r_in else 0.0), (r if r_out else 0.0)
    if v is None:
        v = ch.run_speed if act == "run" else ch.walk_speed
    seg = Seg(a, b, act, x, dirn=dirn, r_in=ri, r_out=ro, speed=v)
    seg.x1 = x + dirn * seg.dist(D)
    return seg


def cast_entry_ids(cast, cid):
    for c in cast:
        if c["id"] == cid:
            return c
    return None


def lone_walk(ch, a, b, act, x, towards, arrive):
    """one person walks while the others stand (before, the walker went on to the right through them):
    arrive=True – walks up to their place x beside the others (from a little way off), then stands there;
    arrive=False – walks away from the others, then stands. The walking part is at most 3.2 s."""
    D = min(b - a, 3.2)
    if arrive:
        probe = travel_seg(ch, a, a + D, act, 0.0, 1)
        seg = travel_seg(ch, a, a + D, act, x - towards * probe.x1, towards)
        seg.x1 = x
    else:
        seg = travel_seg(ch, a, a + D, act, x, -towards)
    out = [seg]
    if b - (a + D) > 0.05:
        out.append(Seg(a + D, b, "idle", seg.x1))
    return out


for si, s in enumerate(SCENES):
    a0, b0 = s["_a"], s["_b"]
    cast = s["_cast"]
    n = len(cast)
    spacing = 0.95 if n <= 3 else 0.85
    xs = [(i - (n - 1) / 2.0) * spacing for i in range(n)]
    mean_x = 0.0
    s["_slot"] = {}
    for i, c in enumerate(cast):
        ch = CHARACTERS[c["id"]]
        x = xs[i]
        y = 0.12 * abs(x)
        s["_slot"][c["id"]] = (x, y)
        base = norm_action(c.get("action"), getattr(ch, "cartoon", None) is not None)
        face = clamp(-(x - mean_x) * 0.45, -0.6, 0.6) if n > 1 else 0.0
        my_lines = [ln for ln in s["_lines"] if ln["speaker"] == c["id"] and ln.get("action")]
        segs, cur = [], a0
        rest = "idle" if base in ("enter", "exit") else base
        # walking alone among standing people: toward the nearest one (everybody walking = they travel together)
        others_x = [xs[j] for j in range(n) if j != i]
        towards = 1 if not others_x else (1 if min(others_x, key=lambda ox: abs(ox - x)) > x else -1)
        group_walk = n > 1 and all(norm_action(cc.get("action"), getattr(CHARACTERS[cc["id"]], "cartoon", None) is not None)
                                   in ("walk", "run") for cc in cast)
        lone = bool(others_x) and not group_walk
        # Travelling together = staying together: everybody goes at the pace of the slowest (a man and his dog each
        # walked at their own speed and were soon far apart - the camera then showed only one of them), and when
        # one of them stops for what they do while speaking (celebrates, points ...) the others stop with them.
        gv = None
        if group_walk:
            members = [CHARACTERS[cc["id"]] for cc in cast]
            gv = {"walk": min(m.walk_speed for m in members), "run": min(m.run_speed for m in members)}
            mine = {id(ln) for ln in my_lines}
            for ln in s["_lines"]:
                if id(ln) in mine or cast_entry_ids(cast, ln.get("speaker")) is None or not ln.get("action"):
                    continue
                oc = CHARACTERS[ln["speaker"]]
                if norm_action(ln.get("action"), getattr(oc, "cartoon", None) is not None) in ("walk", "run", "exit", "enter"):
                    continue
                my_lines.append({"start": ln["start"], "end": ln["end"], "action": "idle", "speaker": c["id"]})
            my_lines.sort(key=lambda ln: float(ln["start"]))
        if base == "enter":
            dirn = -1 if (n > 1 and x > mean_x + 0.1) else 1
            D = min(b0 - a0, 3.2)
            probe = travel_seg(ch, a0, a0 + D, "enter", 0.0, 1, r_in=False)
            seg = travel_seg(ch, a0, a0 + D, "enter", x - dirn * probe.x1, dirn, r_in=False)
            seg.x1 = x
            segs.append(seg)
            cur = a0 + D
        for ln in my_lines:
            ls, le = max(float(ln["start"]), cur), min(float(ln["end"]), b0)
            if le - ls < 0.4:
                continue
            if ls - cur > 0.05:
                segs.append(Seg(cur, ls, rest, x))
            act = norm_action(ln.get("action"), getattr(ch, "cartoon", None) is not None)
            if act in ("walk", "run") and lone:
                parts = lone_walk(ch, ls, le, act, x, towards, arrive=False)
                segs.extend(parts[:-1])
                seg = parts[-1]
            elif act in ("walk", "run", "exit"):
                dirn = 1 if act != "exit" else (1 if x >= mean_x else -1)
                seg = travel_seg(ch, ls, le, "walk" if act == "exit" else act, x, dirn,
                                 v=gv.get(act) if gv and act in gv else None)
            elif act == "enter":
                seg = Seg(ls, le, "idle", x)
            else:
                seg = Seg(ls, le, act, x)
                if rest == "sit" and act in UPPER_BODY:
                    seg.sit = True  # stays on the stool, does the action with arms + head
            segs.append(seg)
            x = seg.x1
            cur = le
        if base == "exit":
            D = min(b0 - cur, 3.5)
            if b0 - D - cur > 0.05:
                segs.append(Seg(cur, b0 - D, "idle", x))
            dirn = 1 if x >= mean_x else -1
            segs.append(travel_seg(ch, b0 - D, b0, "exit", x, dirn, r_out=False))
        elif b0 - cur > 0.05:
            if rest in ("walk", "run") and lone:
                # at the start of the scene: walk up to the others; later (after talking): walk away from them
                segs.extend(lone_walk(ch, cur, b0, rest, x, towards, arrive=cur <= a0 + 0.05))
            elif rest in ("walk", "run"):
                segs.append(travel_seg(ch, cur, b0, rest, x, 1, v=gv.get(rest) if gv else None))
            else:
                segs.append(Seg(cur, b0, rest, x))
        if not segs:
            segs.append(Seg(a0, b0, "idle", x))
        # connected sitting segments form one sitting period (sit down once, stand up once)
        k = 0
        while k < len(segs):
            if not segs[k].sit:
                k += 1
                continue
            j = k
            while j + 1 < len(segs) and segs[j + 1].sit and abs(segs[j + 1].a - segs[j].b) < 1e-3:
                j += 1
            for m in range(k, j + 1):
                segs[m].run_a, segs[m].run_b = segs[k].a, segs[j].b
            k = j + 1
        c["_segs"], c["_face"], c["_y"] = segs, face, y

        # talking gestures (speaker) and nods (listener), fixed per character + scene
        rnd = seeded("%s|%d" % (c["id"], si))
        gest = []
        for ln in s["_lines"]:
            ls, le = float(ln["start"]), float(ln["end"])
            if ln["speaker"] == c["id"]:
                t = ls + rnd.uniform(0.2, 0.6)
                while t < le - 0.8:
                    d = rnd.uniform(1.2, 2.4)
                    kind = rnd.choices(["none", "right", "left", "both"], [0.25, 0.35, 0.2, 0.2])[0]
                    if kind != "none":
                        gest.append((t, min(le, t + d), kind, rnd.uniform(0.7, 1.0), rnd.uniform(0, 6.28)))
                    t += d + rnd.uniform(0.1, 0.5)
            else:
                t = ls + rnd.uniform(0.8, 2.0)
                while t < le - 0.6:
                    gest.append((t, t + 0.9, "nod", rnd.uniform(0.6, 1.0), 0.0))
                    t += rnd.uniform(2.5, 5.0)
        c["_gest"] = gest

# blink times per character
for ch in CHARACTERS.values():
    r = seeded(ch.id + "|blink")
    t, bl = r.uniform(0.5, 2.0), []
    while t < DURATION:
        bl.append(t)
        if r.random() < 0.15:
            bl.append(t + 0.28)
        t += r.uniform(2.2, 5.5)
    ch.blinks = bl


def scene_at(t):
    hit = None
    for s in SCENES:
        if s["_a"] - 1e-6 <= t < s["_b"]:
            return s
        if t >= s["_a"]:
            hit = s
    if hit is not None and t <= hit["_b"] + 1.0 / FPS:
        return hit
    return None


def cast_entry(s, cid):
    for c in s["_cast"]:
        if c["id"] == cid:
            return c
    return None


def seg_at(c, t):
    segs = c["_segs"]
    for i, sg in enumerate(segs):
        if t < sg.b or i == len(segs) - 1:
            return i, sg
    return len(segs) - 1, segs[-1]


def root_xy(cid, t):
    s = scene_at(t)
    if s is None:
        return None
    c = cast_entry(s, cid)
    if c is None:
        return None
    _, sg = seg_at(c, t)
    return sg.x_at(t), c["_y"]


# ============================================================================ poses
KEYS = ["yaw", "dz", "dlat", "dfwd", "tilt", "lean", "jump",
        "p_pitch", "p_roll", "p_yaw", "s_pitch", "s_roll", "s_yaw", "n_pitch", "n_yaw", "h_pitch", "h_roll", "h_yaw",
        "x_smile", "x_frown", "x_browup", "x_browdown", "x_squint", "x_wide", "x_sneer", "x_press", "x_jaw",
        "x_blink", "x_lookup", "k_namaste", "k_clap"]
for _sd in ("l", "r"):
    KEYS += ["a_lift_" + _sd, "a_swing_" + _sd, "a_elbow_" + _sd, "a_twist_" + _sd, "a_wrist_" + _sd, "a_roll_" + _sd,
             "a_shrug_" + _sd, "f_curl_" + _sd, "f_idx_" + _sd, "l_hip_" + _sd, "l_knee_" + _sd, "l_foot_" + _sd, "l_abd_" + _sd]
ZERO = dict.fromkeys(KEYS, 0.0)


def mix(p, q, w):
    if w <= 0.0:
        return p
    if w >= 1.0:
        return q
    return {k: p[k] + (q[k] - p[k]) * w for k in KEYS}


def arms_relaxed(p, ch, t):
    for sd, sg in LEFT_RIGHT:
        k = ch.ph[1] if sd == "l" else ch.ph[2]
        p["a_lift_" + sd] = 0.06
        p["a_swing_" + sd] = 0.02 + 0.01 * math.sin(0.23 * t + k)
        p["a_elbow_" + sd] = 0.16 + 0.03 * math.sin(0.31 * t + k)
        p["a_twist_" + sd] = 0.05
        p["f_curl_" + sd] = 0.28


def idle_pose(ch, t):
    p = dict(ZERO)
    ph = ch.ph
    br = math.sin(2 * math.pi * 0.26 * t + ph[0])  # breathing
    sway = math.sin(2 * math.pi * 0.06 * t + ph[3]) * 0.7 + 0.3 * math.sin(2 * math.pi * 0.11 * t + ph[4])
    p["s_pitch"] = -0.012 * br
    p["a_shrug_l"] = p["a_shrug_r"] = 0.012 * br
    p["dlat"] = 0.022 * sway
    p["p_roll"] = -0.035 * sway
    p["s_roll"] = 0.045 * sway
    p["h_roll"] = -0.012 * sway + 0.01 * math.sin(0.37 * t + ph[5])
    p["l_knee_r"] = 0.07 * max(0.0, sway)
    p["l_knee_l"] = 0.07 * max(0.0, -sway)
    p["l_abd_l"] = p["l_abd_r"] = 0.04
    p["h_yaw"] = 0.04 * math.sin(0.31 * t + ph[6]) + 0.02 * math.sin(0.73 * t + ph[7])
    p["h_pitch"] = 0.02 * math.sin(0.41 * t + ph[8])
    for k, v in getattr(ch, "mood", MOODS[""]).items():
        p[k] = v
    arms_relaxed(p, ch, t)
    return p


def gait_pose(ch, t, dist, run):
    p = idle_pose(ch, t)
    A = ch.run_A if run else ch.walk_A
    cyc = ch.run_cycle if run else ch.walk_cycle
    ph = (dist / cyc) % 1.0
    hips = {}
    for sd, off in (("l", 0.0), ("r", 0.5)):
        q = (ph + off) % 1.0
        if q < 0.5:  # stance: the foot stays planted while the body passes over it
            sp = q / 0.5
            hip = math.asin(clamp((2 * sp - 1) * math.sin(A), -1.0, 1.0))
            knee = (0.42 * math.sin(math.pi * sp)) if run else (0.16 * math.sin(math.pi * min(1.0, sp / 0.5)))
            if sp < 0.12:
                foot = -0.15 * (1 - sp / 0.12)
            elif sp > 0.65:
                foot = (0.7 if run else 0.55) * ((sp - 0.65) / 0.35) ** 2
            else:
                foot = 0.0
        else:  # swing: knee bends, foot clears the ground, comes forward
            s = (q - 0.5) / 0.5
            hip = A * math.cos(math.pi * s)
            knee = (1.9 if run else 1.05) * math.sin(math.pi * (s ** 0.75))
            foot = 0.35 * (1 - s) ** 2 - 0.12 * s
        hips[sd] = hip
        p["l_hip_" + sd] = hip + (0.08 if run else 0.0)
        p["l_knee_" + sd] = knee
        p["l_foot_" + sd] = foot
        p["l_abd_" + sd] = 0.02
    k_arm = 1.2 if run else 0.9
    for sd, other in (("l", "r"), ("r", "l")):
        swing = -k_arm * hips[sd]
        p["a_swing_" + sd] = swing
        p["a_elbow_" + sd] = (1.45 if run else 0.22) + (0.35 if run else 0.3) * max(0.0, -swing)
        p["a_lift_" + sd] = 0.1 if run else 0.07
        p["f_curl_" + sd] = 0.7 if run else 0.32
    p["p_yaw"] = 0.25 * hips["l"]
    p["s_yaw"] = -1.4 * p["p_yaw"]
    p["h_yaw"] = -0.3 * (p["p_yaw"] + p["s_yaw"])
    w2 = math.sin(2 * math.pi * ph)
    p["p_roll"] = -0.04 * w2
    p["s_roll"] = 0.03 * w2
    p["dlat"] = 0.02 * w2
    p["p_pitch"] = 0.1 if run else 0.03
    p["s_pitch"] = 0.16 if run else 0.04
    p["h_pitch"] = -0.5 * p["s_pitch"]
    if run:
        p["jump"] = 0.05 * abs(math.sin(2 * math.pi * ph))
    return p


def arm_pose(p, sd, lift=None, swing=None, elbow=None, twist=None, wrist=None, curl=None, roll=None):
    for key, v in (("a_lift_", lift), ("a_swing_", swing), ("a_elbow_", elbow), ("a_twist_", twist),
                   ("a_wrist_", wrist), ("f_curl_", curl), ("a_roll_", roll)):
        if v is not None:
            p[key + sd] = v


def osc(t, hz, ph=0.0):
    return math.sin(2 * math.pi * hz * t + ph)


def action_pose(ch, act, u, D, t, ctx):
    """pose for an action, u = seconds since the action started, D = its length"""
    p = idle_pose(ch, t)
    if act == "wave":
        arm_pose(p, "r", lift=1.35, swing=-0.15, elbow=1.45 + 0.35 * osc(u, 1.8), twist=1.45, wrist=0.0, curl=0.05)
        p["h_roll"] += 0.05
        p["x_smile"] = 0.6
    elif act == "namaste":
        # palms pressed together in front of the chest, fingers up, a small bow
        for sd in ("l", "r"):
            arm_pose(p, sd, lift=0.15, swing=-0.35, elbow=1.75, twist=-0.78, wrist=0.0, curl=0.0)
        p["k_namaste"] = 1.0
        bow = smooth(u / 0.6) * (1 - smooth((u - D + 0.6) / 0.6))
        p["s_pitch"] += 0.12 * bow
        p["h_pitch"] += 0.12 * bow
        p["x_smile"] = 0.35
    elif act == "point":
        arm_pose(p, "r", lift=0.2, swing=-1.42, elbow=0.06, twist=-0.2, wrist=0.0, curl=0.95)
        p["f_idx_r"] = -0.93   # the index finger stays straight: it points, the other fingers fold into the palm
        p["s_yaw"] -= 0.15 * ctx.get("dir", 1)
        p["h_yaw"] -= 0.2 * ctx.get("dir", 1)
    elif act == "clap":
        # palms facing each other in front of the chest, fingers forward, the hands meet ~2.6 times a second
        for sd in ("l", "r"):
            arm_pose(p, sd, lift=0.2, swing=-0.75, elbow=1.3, twist=-0.55 - 0.3 * (0.5 + 0.5 * osc(u, 2.6)), curl=0.05)
        p["k_clap"] = 1.0
        p["x_smile"] = 0.6
    elif act == "bow":
        k = smooth(u / 0.8) * (1 - smooth((u - D + 0.8) / 0.8))
        p["p_pitch"] += 0.25 * k
        p["s_pitch"] += 0.5 * k
        p["h_pitch"] += 0.15 * k
        for sd in ("l", "r"):
            arm_pose(p, sd, swing=-0.35 * k)
    elif act == "nod":
        p["h_pitch"] += 0.16 * (0.5 - 0.5 * math.cos(2 * math.pi * 2.0 * u)) * (1 - smooth((u - D + 0.4) / 0.4))
        p["x_smile"] = 0.25
    elif act == "no":
        p["h_yaw"] += 0.3 * osc(u, 2.0)
        p["x_frown"] = 0.25
    elif act == "think":
        arm_pose(p, "r", lift=0.15, swing=-0.95, elbow=2.35, twist=-0.75, wrist=-0.3, curl=0.6)
        arm_pose(p, "l", lift=0.1, swing=-0.45, elbow=1.65, twist=-1.1, curl=0.4)
        p["h_roll"] += 0.1
        p["h_pitch"] -= 0.08
        p["x_browdown"], p["x_press"], p["x_lookup"] = 0.3, 0.3, 0.45
    elif act == "laugh":
        bounce = 0.5 + 0.5 * osc(u, 4.2)
        p["s_pitch"] += 0.06 * bounce - 0.04
        p["h_pitch"] -= 0.12
        p["a_shrug_l"] = p["a_shrug_r"] = 0.05 * bounce
        p["x_smile"], p["x_squint"], p["x_jaw"] = 0.95, 0.5, 0.25 + 0.15 * bounce
        arm_pose(p, "l", swing=-0.5, elbow=1.4, twist=-0.8)
    elif act == "cry":
        p["h_pitch"] += 0.35
        p["s_pitch"] += 0.12
        sob = 0.5 + 0.5 * osc(u, 1.3)
        p["a_shrug_l"] = p["a_shrug_r"] = 0.06 * sob
        arm_pose(p, "r", lift=0.1, swing=-1.05, elbow=2.35, twist=-0.6, wrist=-0.4, curl=0.3)
        arm_pose(p, "l", lift=0.1, swing=-1.0, elbow=2.3, twist=-0.6, wrist=-0.4, curl=0.3)
        p["x_frown"], p["x_browup"], p["x_squint"] = 0.75, 0.9, 0.35
    elif act == "angry":
        for sd in ("l", "r"):
            arm_pose(p, sd, lift=0.28, swing=-0.15, elbow=0.65, twist=-0.3, curl=1.25)
        p["s_pitch"] += 0.08
        p["h_pitch"] -= 0.05
        p["a_shrug_l"] = p["a_shrug_r"] = 0.05
        p["x_browdown"], p["x_sneer"], p["x_press"], p["x_frown"] = 0.9, 0.4, 0.5, 0.2
    elif act == "scared":
        shiver = 0.012 * osc(u, 9.0)
        for sd in ("l", "r"):
            arm_pose(p, sd, lift=0.2, swing=-0.5, elbow=1.9, twist=-0.6, curl=0.5)
        p["a_shrug_l"] = p["a_shrug_r"] = 0.12
        p["s_pitch"] -= 0.08
        p["h_pitch"] += 0.05
        p["h_yaw"] += shiver
        p["s_roll"] += shiver
        p["x_browup"], p["x_wide"], p["x_jaw"] = 0.8, 0.8, 0.2
    elif act == "celebrate":
        hop = max(0.0, osc(u, 1.4))
        for sd in ("l", "r"):
            arm_pose(p, sd, lift=2.65 + 0.12 * osc(u, 2.8), swing=-0.15, elbow=0.3, twist=0.0, curl=0.9)
        p["jump"] = 0.12 * hop
        p["h_pitch"] -= 0.12
        p["x_smile"], p["x_jaw"] = 0.9, 0.3
    elif act == "dance":
        beats = ctx.get("beats") or []
        bt = 0.5
        if len(beats) >= 2:
            bt = clamp((float(beats[-1]) - float(beats[0])) / (len(beats) - 1), 0.3, 1.0)
        b = 2 * math.pi * u / bt
        p["dlat"] = 0.07 * math.sin(b / 2)
        p["p_roll"] = -0.12 * math.sin(b / 2)
        p["s_roll"] = 0.1 * math.sin(b / 2)
        p["l_knee_l"] = p["l_knee_r"] = 0.25 + 0.2 * (0.5 + 0.5 * math.cos(b))
        p["l_hip_l"] = p["l_hip_r"] = -0.12 - 0.08 * (0.5 + 0.5 * math.cos(b))
        p["h_pitch"] = 0.08 * math.cos(b)
        for sd, sg in LEFT_RIGHT:
            arm_pose(p, sd, lift=0.5 + 0.4 * math.sin(b / 2 * sg), swing=-0.6, elbow=1.3 + 0.3 * math.sin(b), twist=-0.4,
                     curl=0.6)
        p["x_smile"] = 0.7
    elif act == "jump":
        cyc = 1.3
        k = (u % cyc) / cyc
        if k < 0.25:
            crouch = smooth(k / 0.25)
            up = 0.0
        elif k < 0.65:
            crouch = 1 - smooth((k - 0.25) / 0.08)
            x = (k - 0.25) / 0.4
            up = 4 * x * (1 - x)
        else:
            x = (k - 0.65) / 0.35  # landing: absorb, then stand up again
            crouch = smooth(x * 2) if x <= 0.5 else 1 - smooth((x - 0.5) * 2)
            up = 0.0
        for sd in ("l", "r"):
            p["l_hip_" + sd] = -0.65 * crouch - 0.2 * up
            p["l_knee_" + sd] = 1.2 * crouch + 0.5 * up
            p["l_foot_" + sd] = 0.0 if up < 0.05 else 0.4 * up
            arm_pose(p, sd, swing=0.6 * crouch - 1.4 * up, elbow=0.3)
        p["p_pitch"] += 0.25 * crouch
        p["s_pitch"] += 0.2 * crouch
        p["jump"] = 0.32 * up * ch.size
        p["x_smile"] = 0.5
    elif act in ("fight", "push"):
        d = ctx.get("dir", 1)
        p["yaw"] = d * 1.1
        p["l_hip_l"], p["l_knee_l"] = -0.35, 0.3
        p["l_hip_r"], p["l_knee_r"], p["l_foot_r"] = 0.3, 0.15, 0.15
        if act == "fight":
            k = (u % 0.9) / 0.9
            punch_r = math.sin(math.pi * clamp(k / 0.45, 0, 1)) if k < 0.45 else 0.0
            punch_l = math.sin(math.pi * clamp((k - 0.45) / 0.45, 0, 1)) if k >= 0.45 else 0.0
            for sd, pn in (("r", punch_r), ("l", punch_l)):
                arm_pose(p, sd, lift=0.25, swing=lerp(-0.7, -1.5, pn), elbow=lerp(2.1, 0.1, pn), twist=-0.7, curl=1.3)
            p["s_yaw"] = 0.25 * (punch_l - punch_r)
            p["s_pitch"] += 0.1
            p["x_browdown"], p["x_press"] = 0.7, 0.5
        else:
            push = smooth(u / 0.5)
            for sd in ("l", "r"):
                arm_pose(p, sd, lift=0.3, swing=-1.35, elbow=lerp(1.2, 0.25, push), twist=-0.2, wrist=-0.6, curl=0.1)
            p["s_pitch"] += 0.22
            p["x_browdown"], p["x_press"] = 0.4, 0.6
    elif act == "sit":
        # upper body only (hands resting on the thighs); the legs are set by apply_sit()
        for sd in ("l", "r"):
            arm_pose(p, sd, lift=0.12, swing=-0.3, elbow=1.05, twist=-0.35, curl=0.35)
        p["s_pitch"] += 0.05
    elif act in ("sleep", "fall"):
        q = dict(p)
        if act == "sleep":
            k = smooth(u / 1.2) * (1 - smooth((u - D + 1.0) / 1.0))
            q["yaw"] = math.pi / 2
            q["tilt"] = -math.pi / 2
            q["dz"] = 0.2 * ch.size
            q["dfwd"] = 0.0
            q["s_pitch"] = -0.012 * math.sin(2 * math.pi * 0.2 * t)
            q["h_pitch"] = -0.12
            q["h_yaw"] = 0.25
            q["x_blink"] = 1.0
            q["x_smile"] = 0.0
            for sd in ("l", "r"):
                q["l_knee_" + sd] = 0.12
                q["l_hip_" + sd] = -0.08
                arm_pose(q, sd, lift=0.14, swing=0.05, elbow=0.12, twist=0.0, curl=0.45)  # arms rest beside the body
            q["dlat"], q["p_roll"], q["s_roll"], q["l_knee_l"], q["l_knee_r"] = 0.0, 0.0, 0.0, 0.12, 0.12
            return mix(p, q, k)
        fall = clamp(u / 0.75, 0.0, 1.0)
        g = fall * fall
        up = 1 - smooth((u - D + 0.8) / 0.8)
        q["tilt"] = -1.5 * g
        q["dz"] = 0.14 * g * ch.size
        q["x_wide"], q["x_jaw"] = 0.6 * (1 - g * 0.5), 0.3 * (1 - g)
        for sd in ("l", "r"):
            arm_pose(q, sd, lift=0.3 + 1.0 * fall * (1 - g * 0.6), swing=-0.6 * fall, elbow=0.5, curl=0.2)
            q["l_knee_" + sd] = 0.4 * fall * (1 - g * 0.7)
        q["dlat"], q["p_roll"], q["s_roll"] = 0.0, 0.0, 0.0
        return mix(p, q, up)
    return p


def apply_sit(p, k):
    """legs of a seated person (k = 0 standing ... 1 seated); the feet-on-ground rule lowers the body"""
    if k <= 0.0:
        return
    for sd in ("l", "r"):
        p["l_hip_" + sd] = lerp(p["l_hip_" + sd], -1.5, k)
        p["l_knee_" + sd] = lerp(p["l_knee_" + sd], 1.5, k)
        p["l_abd_" + sd] = lerp(p["l_abd_" + sd], 0.12, k)
        p["l_foot_" + sd] = lerp(p["l_foot_" + sd], 0.0, k)
    for key in ("dlat", "p_roll", "lean"):
        p[key] *= (1 - k)


def talk_overlay(p, ch, c, t, s, hands=True):
    """speaker: head nods + hand gestures (hands=True only while just standing / sitting and talking);
    listener: look at the speaker + nod"""
    cid = ch.id
    line = None
    for ln in s["_lines"]:
        if float(ln["start"]) - 0.3 <= t <= float(ln["end"]) + 0.4:
            line = ln
            break
    for (g0, g1, kind, mag, gph) in c["_gest"]:
        if g0 <= t <= g1:
            w = smooth((t - g0) / 0.4) * smooth((g1 - t) / 0.45) * mag
            if kind == "nod":
                p["h_pitch"] += 0.12 * w * (0.5 - 0.5 * math.cos(2 * math.pi * 2.2 * (t - g0)))
                continue
            if not hands:
                continue
            beat = 0.12 * math.sin(2 * math.pi * 1.6 * (t - g0) + gph)
            for sd in (("r",) if kind == "right" else ("l",) if kind == "left" else ("l", "r")):
                q = {"a_swing_": -0.5, "a_elbow_": 1.3 + beat, "a_twist_": -0.3, "a_lift_": 0.2, "a_wrist_": -0.25,
                     "f_curl_": 0.15}
                for k, v in q.items():
                    p[k + sd] = lerp(p[k + sd], v, w)
    if line is None:
        return
    ls, le = float(line["start"]), float(line["end"])
    env = smooth((t - ls + 0.3) / 0.3) * smooth((le + 0.4 - t) / 0.4)
    me = root_xy(cid, t)
    if me is None:
        return
    if line["speaker"] == cid:
        p["h_pitch"] += 0.03 * math.sin(2 * math.pi * 2.1 * t + ch.ph[9]) * env
        p["x_browup"] = max(p["x_browup"], 0.18 * max(0.0, math.sin(2 * math.pi * 0.45 * t + ch.ph[10])) * env)
        others = [root_xy(o["id"], t) for o in s["_cast"] if o["id"] != cid]
        others = [o for o in others if o is not None]
        if not others:
            return
        tx, ty = min(others, key=lambda o: abs(o[0] - me[0]))
        k = 0.45
    else:
        sp = root_xy(line["speaker"], t)
        if sp is None:
            return
        tx, ty = sp
        k = 1.0
    want = math.atan2(tx - me[0], -(ty - me[1]))  # yaw that faces the other person
    rel = clamp(want - p["yaw"], -1.0, 1.0) * env * k
    p["yaw"] += 0.25 * rel
    p["s_yaw"] += 0.15 * rel
    p["n_yaw"] += 0.25 * rel
    p["h_yaw"] += 0.35 * rel


def pose_at(ch, t):
    """returns (pose, x, y, hidden, lying)"""
    s = scene_at(t)
    c = cast_entry(s, ch.id) if s is not None else None
    if c is None:
        return None
    i, sg = seg_at(c, t)
    segs = c["_segs"]
    u = t - sg.a
    D = sg.b - sg.a
    face = c["_face"]
    ctx = {"dir": 1, "beats": s.get("beats") or []}
    idle = idle_pose(ch, t)
    idle["yaw"] = face
    x = sg.x_at(t)
    if sg.act in TRAVEL:
        w = sg.speed_factor(u)
        p = gait_pose(ch, t, sg.dist(u), sg.act == "run")
        p["yaw"] = sg.dir * math.pi / 2
        pose = mix(idle, p, w)
        # turn smoothly into the walking direction before the first step
        if sg.r_in > 0 and u < sg.r_in:
            pose["yaw"] = lerp(face, sg.dir * math.pi / 2, smooth(u / max(0.05, sg.r_in)))
    elif sg.act == "idle":
        pose = idle
    else:
        others = [root_xy(o["id"], t) for o in s["_cast"] if o["id"] != ch.id]
        others = [o for o in others if o is not None]
        if others:
            near = min(others, key=lambda o: abs(o[0] - x))
            ctx["dir"] = 1 if near[0] >= x else -1
        p = action_pose(ch, sg.act, u, D, t, ctx)
        if p["yaw"] == 0.0:
            p["yaw"] = face
        blend = 0.6 if sg.act in ("sit", "sleep", "fall") else 0.35
        prev_same = i > 0 and segs[i - 1].act == sg.act and abs(segs[i - 1].b - sg.a) < 1e-3
        next_same = i + 1 < len(segs) and segs[i + 1].act == sg.act and abs(segs[i + 1].a - sg.b) < 1e-3
        w_in = 1.0 if prev_same or sg.act in ("sleep", "fall") else smooth(u / blend)
        w_out = 1.0 if next_same or sg.act in ("sleep", "fall") else smooth((sg.b - t) / blend)
        pose = mix(idle, p, min(w_in, w_out))
    if sg.sit:
        # sit down at the start of the sitting period, stand up at its end (0.9 s each)
        apply_sit(pose, smooth((t - sg.run_a) / 0.9) * (1 - smooth((t - sg.run_b + 0.9) / 0.9)))
    if sg.act not in ("sleep", "fall"):
        talk_overlay(pose, ch, c, t, s, hands=sg.act in ("idle", "sit"))
    lying = sg.act == "sleep" and pose["tilt"] < -1.0 or (sg.act == "fall" and pose["tilt"] < -1.0)
    return pose, x, c["_y"], lying, sg


HAND_UP = Vector((0.0, -0.12, 1.0)).normalized()     # fingers up, a little forward (body frame: x left, y back, z up)
HAND_FWD = Vector((0.0, -1.0, 0.2)).normalized()     # fingers forward, a little up


def _frame(f, n):
    f = f.normalized()
    n = (n - f * n.dot(f)).normalized()
    return Matrix((f, n, f.cross(n))).transposed()


def hand_aim(ch, sd, sg, fdir):
    """the rotation (like wh) that turns the hanging hand so its fingers point along fdir and its palm faces the
    middle of the body (towards the other hand)"""
    return _frame(fdir, Vector((-sg, 0.0, 0.0))) @ _frame(ch.fore_axis[sd], ch.palm0[sd]).transposed()


def bone_targets(ch, p):
    D = {}
    pel = R3(p["p_pitch"], p["p_roll"], p["p_yaw"])
    D["pelvis"] = pel
    sp = (p["s_pitch"] / 3.0, p["s_roll"] / 3.0, p["s_yaw"] / 3.0)
    s1 = pel @ R3(*sp)
    s2 = s1 @ R3(*sp)
    s3 = s2 @ R3(*sp)
    D["spine_01"], D["spine_02"], D["spine_03"] = s1, s2, s3
    neck = s3 @ R3(p["n_pitch"], 0.0, p["n_yaw"])
    D["neck_01"] = neck
    D["head"] = neck @ R3(p["h_pitch"], p["h_roll"], p["h_yaw"])
    for sd, sg in LEFT_RIGHT:
        D["clavicle_" + sd] = s3 @ RY(-sg * p["a_shrug_" + sd])
        wu = s3 @ RX(p["a_swing_" + sd]) @ RY(-sg * p["a_lift_" + sd]) @ RZ(sg * p["a_twist_" + sd])
        D["upperarm_" + sd] = wu @ ch.Hu[sd]
        wf = wu @ RX(-p["a_elbow_" + sd])
        # forearm roll (turning the palm, like turning a door key): the hand turns fully, the forearm half way
        # (its skin twists between elbow and wrist); positive = palm turns outwards / up on both sides
        roll = p["a_roll_" + sd]
        if abs(roll) > 1e-4:
            D["lowerarm_" + sd] = wf @ Matrix.Rotation(-sg * roll * 0.5, 3, ch.fore_axis[sd]) @ ch.Hf[sd]
            wf = wf @ Matrix.Rotation(-sg * roll, 3, ch.fore_axis[sd])
        else:
            D["lowerarm_" + sd] = wf @ ch.Hf[sd]
        wh = wf @ RX(p["a_wrist_" + sd])
        # gestures with an exact hand shape: the arm only brings the wrist there, the hand itself is aimed
        # (palms facing each other – fingers up for namaste, forward for a clap), blended in with k_namaste / k_clap
        for key, fdir in (("k_namaste", HAND_UP), ("k_clap", HAND_FWD)):
            w = clamp(p[key], 0.0, 1.0)
            if w > 1e-3:
                wh = wh.to_quaternion().slerp(hand_aim(ch, sd, sg, fdir).to_quaternion(), w).to_matrix()
        D["hand_" + sd] = wh @ ch.Hh[sd]
        axis = ch.curl_axis.get(sd)
        if axis is not None:
            c = p["f_curl_" + sd]
            close = ch.close_rot.get(sd, {})
            for fn in FINGERS:
                # the index finger can differ from the others (f_idx: e.g. straight while pointing)
                cf = c + (p["f_idx_" + sd] if fn == "index" else 0.0)
                # a real hand is never dead straight: a little resting curl, more towards the little finger
                cf = max(cf, FINGER_REST) * FINGER_CASCADE[fn]
                C = close.get(fn, IDENT)
                for j in (1, 2, 3):
                    # knuckle / middle / tip joints bend about 0.8 : 1.0 : 0.6 (added up from the hand outwards)
                    D["%s_0%d_%s" % (fn, j, sd)] = wh @ Matrix.Rotation(cf * FINGER_JOINT[j - 1], 3, axis) @ C @ ch.Hh[sd]
            Ct = close.get("thumb")
            if Ct is not None:
                # the thumb rests beside the index finger; it folds in further when the hand closes
                tuck = 1.0 + 1.2 * clamp(c - 0.4, 0.0, 0.6)
                if tuck != 1.0:
                    t_axis, t_ang = Ct.to_quaternion().to_axis_angle()
                    Ct = Matrix.Rotation(t_ang * tuck, 3, t_axis)
                for j in (1, 2, 3):
                    D["thumb_0%d_%s" % (j, sd)] = wh @ Ct @ ch.Hh[sd]
        lean = RY(p["lean"])
        abd = RY(-sg * p["l_abd_" + sd])
        hip = p["l_hip_" + sd]
        D["thigh_" + sd] = lean @ RX(hip) @ abd
        D["calf_" + sd] = lean @ RX(hip + p["l_knee_" + sd]) @ abd
        fa = p["l_foot_" + sd]
        D["foot_" + sd] = lean @ RX(fa)
        D["ball_" + sd] = lean @ RX(min(fa, 0.0))
    return D


def local_quats(ch, D):
    A = {}
    out = {}
    B, Bi = ch.B, ch.Bi
    for name in ch.order:
        par = ch.parent[name]
        ap = A.get(par, IDENT) if par else IDENT
        db = D.get(name)
        if db is None:
            A[name] = ap
            continue
        aa = B @ db @ Bi
        A[name] = aa
        out[name] = (ch.resti[name] @ ap.transposed() @ aa @ ch.rest[name]).to_quaternion()
    return out


# ============================================================================ bake characters
HIDE = (10000.0, 10000.0, -500.0)
cues = []
cues_path = P.get("cuesPath")


def cues_from_wav(path):
    """fallback when Rhubarb is not installed: open the mouth by loudness"""
    try:
        w = wave.open(path, "rb")
        n, rate, chn, sw = w.getnframes(), w.getframerate(), w.getnchannels(), w.getsampwidth()
        data = w.readframes(n)
        w.close()
    except Exception as e:
        log("Could not read audio for mouth movement: %s" % e)
        return []
    if sw != 2:
        return []
    a = array.array("h")
    a.frombytes(data)
    if sys.byteorder == "big":
        a.byteswap()
    step = max(1, int(rate / FPS) * chn)
    levels = []
    for i in range(0, len(a), step):
        seg = a[i:i + step:4]
        if not seg:
            break
        levels.append(math.sqrt(sum(x * x for x in seg) / len(seg)))
    if not levels:
        return []
    ref = max(1.0, sorted(levels)[int(len(levels) * 0.95)])
    out, last = [], None
    for i, lv in enumerate(levels):
        x = lv / ref
        v = "X" if x < 0.06 else "B" if x < 0.25 else ("C" if (i // 3) % 2 else "E") if x < 0.55 else "D"
        if v != last:
            out.append({"start": i / FPS, "value": v})
            last = v
    return out


if cues_path and os.path.exists(cues_path):
    with open(cues_path, encoding="utf-8") as fh:
        cues = json.load(fh).get("mouthCues", [])
    log("Lip-sync: %d Rhubarb mouth shapes" % len(cues))
elif P.get("audioPath") and os.path.exists(P.get("audioPath")):
    cues = cues_from_wav(P["audioPath"])
    log("Lip-sync: %d volume-based mouth shapes" % len(cues))
cues = sorted(cues, key=lambda c: float(c["start"]))
CUE_T = [float(c["start"]) for c in cues]

# Rhubarb mouth shape -> Microsoft visemes (MPFB visemes01 pack)
# (+ the jaw: the viseme shapes alone hardly part the lips at the size a face has in the picture, so the open
# sounds also drop the jaw - the mouth is seen to open and close with the voice)
VISEME = {
    "A": (("p_b_m_21", 1.0),),
    "B": (("k_g_ng_20", 0.5), ("s_z_15", 0.5), ("jawOpen", 0.14)),
    "C": (("ey_eh_uh_04", 1.0), ("jawOpen", 0.3)),
    "D": (("aa_02", 1.0), ("jawOpen", 0.5)),
    "E": (("ao_03", 0.7), ("er_05", 0.3), ("jawOpen", 0.34)),
    "F": (("w_uw_07", 1.0), ("jawOpen", 0.12)),
    "G": (("f_v_18", 1.0),),
    "H": (("l_14", 1.0), ("jawOpen", 0.28)),
    "X": (),
}
VIS_CH = sorted({v for vals in VISEME.values() for v, _ in vals})
FACE_UNITS = {
    "x_smile": (("mouthSmileLeft", 1.0), ("mouthSmileRight", 1.0), ("cheekSquintLeft", 0.35), ("cheekSquintRight", 0.35)),
    "x_frown": (("mouthFrownLeft", 1.0), ("mouthFrownRight", 1.0)),
    "x_browup": (("browInnerUp", 1.0), ("browOuterUpLeft", 0.6), ("browOuterUpRight", 0.6)),
    "x_browdown": (("browDownLeft", 1.0), ("browDownRight", 1.0)),
    "x_squint": (("eyeSquintLeft", 1.0), ("eyeSquintRight", 1.0)),
    "x_wide": (("eyeWideLeft", 1.0), ("eyeWideRight", 1.0)),
    "x_sneer": (("noseSneerLeft", 1.0), ("noseSneerRight", 1.0)),
    "x_press": (("mouthPressLeft", 1.0), ("mouthPressRight", 1.0)),
    "x_jaw": (("jawOpen", 1.0),),
    "x_blink": (("eyeBlinkLeft", 1.0), ("eyeBlinkRight", 1.0)),
    "x_lookup": (("eyeLookUpLeft", 1.0), ("eyeLookUpRight", 1.0)),
}


def find_key(names, target):
    t = norm_name(target)
    if t in names:
        return names[t]
    for n, real in names.items():
        if n.endswith(t):
            return real
    return None


def speaking_windows(cid):
    out = []
    for s in SCENES:
        for ln in s["_lines"]:
            if ln["speaker"] == cid:
                out.append((float(ln["start"]), float(ln["end"])))
    return out


def visemes_at(windows, t):
    res = {}
    if not cues:
        return res
    inside = any(a - 0.05 <= t <= b + 0.05 for a, b in windows)
    if not inside:
        return res
    import bisect
    i = bisect.bisect_right(CUE_T, t) - 1
    if i < 0:
        return res
    cur = cues[i]
    alpha = clamp((t - CUE_T[i]) / 0.07, 0.0, 1.0)
    amp = 1.0
    for v, wt in VISEME.get(cur.get("value", "X"), ()):
        res[v] = res.get(v, 0.0) + wt * amp * alpha
    if i > 0 and alpha < 1.0:
        for v, wt in VISEME.get(cues[i - 1].get("value", "X"), ()):
            res[v] = res.get(v, 0.0) + wt * amp * (1 - alpha)
    return res


def blink_at(ch, t):
    import bisect
    i = bisect.bisect_right(ch.blinks, t) - 1
    if i < 0:
        return 0.0
    d = t - ch.blinks[i]
    if d < 0.06:
        return d / 0.06
    if d < 0.09:
        return 1.0
    if d < 0.17:
        return 1 - (d - 0.09) / 0.08
    return 0.0


ALL_FRAMES = list(range(1, TOTAL + 1))
if ONLY_FRAMES:
    # stills: a few frames before each still are enough (and much faster for long plans)
    need = set()
    for f in ONLY_FRAMES:
        need.update(range(max(1, f - 2), min(TOTAL, f + 1) + 1))
    ALL_FRAMES = sorted(need)

for ch in CHARACTERS.values():
    if getattr(ch, "cartoon", None) is not None:
        continue   # animals: see bake_animal below
    log("Animating %s ..." % ch.name)
    windows = speaking_windows(ch.id)
    bone_q = {}
    ctrl_loc = ([], [], [])
    ctrl_rot = ([], [], [], [])
    ctrl_scale = []
    face = {}
    body_frames = []
    track = {}
    last_q = {}
    last_root = None
    for f in ALL_FRAMES:
        t = (f - 1) / FPS
        r = pose_at(ch, t)
        if r is None:
            loc, rot, lying = HIDE, Quaternion(), False
            p = dict(ZERO)
            visible = False
        else:
            p, x, y, lying, sg = r
            yaw = p["yaw"]
            dlat = p["dlat"] * ch.size
            dfwd = p["dfwd"] * ch.size
            lx, ly = math.cos(yaw), math.sin(yaw)  # body left in the world
            fx, fy = math.sin(yaw), -math.cos(yaw)  # body forward in the world
            # feet stay on the ground: the longer leg touches it
            ext = max(ch.thigh_len * math.cos(p["l_hip_" + sd]) + ch.calf_len * math.cos(p["l_hip_" + sd] + p["l_knee_" + sd])
                      for sd in ("l", "r"))
            dz = (ext - ch.leg_len) * ch.size if p["tilt"] > -0.3 else 0.0
            dz += p["dz"] + p["jump"]
            if ch.ghost:
                dz += 0.15 + 0.03 * math.sin(1.5 * t + ch.ph[11])
            if sg.act == "sleep" and p["tilt"] < 0.0:
                # lying on the back along X: the head goes to -X, so move half a body to the right to stay centred
                x = x + 0.5 * ch.top_h * ch.size * (-p["tilt"] / (math.pi / 2))
                dlat, dfwd = 0.0, 0.0
            loc = (x + dlat * lx + dfwd * fx, y + dlat * ly + dfwd * fy, dz)
            p["lean"] = p["lean"] + p["dlat"] / max(0.3, ch.leg_len)
            rot = Quaternion((0.0, 0.0, 1.0), ch.yaw0 + yaw) @ Quaternion(ch.left0, p["tilt"])
            visible = True
        if last_root is not None and last_root.dot(rot) < 0:
            rot = -rot
        last_root = rot
        for i in range(3):
            ctrl_loc[i].append(loc[i])
        for i in range(4):
            ctrl_rot[i].append(rot[i])
        ctrl_scale.append(ch.size)
        track[f] = (loc, visible, lying, p)

        # face every frame
        vals = visemes_at(windows, t) if visible else {}
        for key, units in FACE_UNITS.items():
            v = p[key]
            if key == "x_blink":
                v = max(v, blink_at(ch, t))
            for unit, k in units:
                vals[unit] = vals.get(unit, 0.0) + v * k
        for k in list(face.keys()) + [k for k in vals if k not in face]:
            face.setdefault(k, [0.0] * (len(ctrl_scale) - 1)).append(clamp(vals.get(k, 0.0), 0.0, 1.0))

        if BODY_STEP == 1 or (f - 1) % BODY_STEP == 0 or f == ALL_FRAMES[-1]:
            body_frames.append(f)
            q = local_quats(ch, bone_targets(ch, p)) if visible else {}
            for name in (bone_q.keys() | q.keys()):
                qq = q.get(name, Quaternion())
                lq = last_q.get(name)
                if lq is not None and lq.dot(qq) < 0:
                    qq = -qq
                last_q[name] = qq
                bone_q.setdefault(name, [[1.0] * (len(body_frames) - 1), [0.0] * (len(body_frames) - 1),
                                         [0.0] * (len(body_frames) - 1), [0.0] * (len(body_frames) - 1)])
                for i in range(4):
                    bone_q[name][i].append(qq[i])
    ch.track = track

    act = new_action(ch.ctrl, ch.name + ".move")
    for i in range(3):
        fo, vo = compress(ALL_FRAMES, ctrl_loc[i])
        bake(ch.ctrl, act, "location", i, fo, vo)
    for i in range(4):
        fo, vo = compress(ALL_FRAMES, ctrl_rot[i])
        bake(ch.ctrl, act, "rotation_quaternion", i, fo, vo)
    for i in range(3):
        bake(ch.ctrl, act, "scale", i, [1], [ch.size])
    bact = new_action(ch.arm, ch.name + ".body")
    for name, comps in bone_q.items():
        for i in range(4):
            fo, vo = compress(body_frames, comps[i])
            bake(ch.arm, bact, 'pose.bones["%s"].rotation_quaternion' % name, i, fo, vo)

    # face shape keys on every mesh that has them
    n_face = 0
    for obj, sk, names in ch.keys:
        kact = None
        for unit, vals in face.items():
            real = find_key(names, unit)
            if real is None or max(vals) <= 0.0:
                continue
            if kact is None:
                kact = new_action(sk, obj.name + ".face")
            fo, vo = compress(ALL_FRAMES, vals)
            bake(sk, kact, 'key_blocks["%s"].value' % real, 0, fo, vo)
            n_face += 1
    if windows and n_face == 0:
        log("%s: no lip-sync shapes found on the face (is the visemes01 pack installed?)." % ch.name)


# ---------------------------------------------------------------- animals / birds / snakes
def bake_animal(ch):
    """the 3D cartoon animal moves in the realistic scene: placed / walking like the people (same staging), legs
    swing with the distance walked, birds fly while travelling, the snake slithers, the mouth opens with the voice"""
    d = ch.cartoon
    kind = d["kind"]
    windows = speaking_windows(ch.id)
    S = ch.scale
    keys = {}   # (object, path, index) -> values per frame

    def put(ob, path, idx, f_i, v):
        keys.setdefault((ob, path, idx), [None] * len(ALL_FRAMES))[f_i] = v

    track = {}
    dist_total, last_x = 0.0, None
    facing = 1.0
    seg_rest = [(ob, ob.location.y, ob.location.z) for ob, _bx, _by, _bz in d.get("segs") or []]
    for f_i, f in enumerate(ALL_FRAMES):
        t = (f - 1) / FPS
        s = scene_at(t)
        c = cast_entry(s, ch.id) if s is not None else None
        if c is None:
            loc, visible, act, u = HIDE, False, "idle", 0.0
            last_x = None
        else:
            _i, sg = seg_at(c, t)
            x = sg.x_at(t)
            act, u = sg.act, t - sg.a
            if last_x is not None:
                dist_total += abs(x - last_x)
            last_x = x
            moving = act in TRAVEL and sg.speed_factor(u) > 0.05
            if act in TRAVEL:
                facing = 1.0 if sg.dir >= 0 else -1.0
            else:
                # face the nearest other cast member (else the middle of the scene)
                others = [root_xy(o["id"], t) for o in s["_cast"] if o["id"] != ch.id]
                others = [o for o in others if o is not None]
                tx = min(others, key=lambda o: abs(o[0] - x))[0] if others else 0.0
                if abs(tx - x) > 0.05:
                    facing = 1.0 if tx > x else -1.0
            loc, visible = (x, c["_y"], 0.0), True
        put(d["root"], "location", 0, f_i, loc[0])
        put(d["root"], "location", 1, f_i, loc[1])
        put(d["root"], "location", 2, f_i, loc[2])
        put(d["root"], "scale", 0, f_i, facing * S)
        put(d["root"], "scale", 1, f_i, S)
        put(d["root"], "scale", 2, f_i, S)
        moving = visible and act in TRAVEL
        z = 0.0
        if kind == "quad":
            stride = 0.9 * (1.6 if act == "run" else 1.0)
            ph = 2 * math.pi * dist_total / (stride * S) if moving else 0.0
            sw = (0.7 if act == "run" else 0.45) * d.get("swing_k", 1.0) * (1.0 if moving else 0.0)
            for leg, phase in d["legs"]:
                put(leg, "rotation_euler", 1, f_i, sw * math.sin(ph + (0.0 if phase else math.pi)))
            z = (0.06 if act == "run" else 0.025) * abs(math.sin(ph)) if moving else 0.008 * math.sin(2.2 * t + ch.ph[0])
            if d.get("tail") is not None:
                put(d["tail"], "rotation_euler", 1, f_i, 0.25 * math.sin((9.0 if moving else 2.5) * t + ch.ph[1]))
            put(d["head"], "rotation_euler", 0, f_i, 0.05 * math.sin(0.9 * t + ch.ph[2]))
        elif kind == "bird":
            fly = moving or act in ("fly", "dance", "celebrate")
            up = 1.4 / max(d["size"], 0.1)
            if fly:
                k = min(1.0, u / 0.5)
                z = up * (k * k * (3 - 2 * k)) + 0.08 * math.sin(4.0 * t)
                flap = 1.1 + 0.75 * math.sin(2 * math.pi * 6.0 * t)
            else:
                flap = 2.75
                z = 0.0
            for pv, sxn in d["wings"]:
                put(pv, "rotation_euler", 0, f_i, -sxn * flap)
            put(d["head"], "rotation_euler", 1, f_i, 0.25 if (int(t / 1.3) % 4 == 3 and not fly) else 0.0)
        elif kind == "snake":
            lam, amp, front = d["wave"]
            dd = dist_total / max(S, 1e-3)
            for (ob, by, bz), (_o, bx, _b, _z) in zip(seg_rest, d["segs"]):
                k = min(1.0, (front - bx) / 0.35)
                w = 2 * math.pi * (bx - front + dd) / lam
                put(ob, "location", 1, f_i, by + (amp * k * math.sin(w) if moving else 0.0))
                put(ob, "location", 2, f_i, bz + (0.03 * k * max(0.0, math.sin(2 * w)) if moving else 0.0))
            rear = act in ("angry", "fight", "scared")
            put(d["rise"], "rotation_euler", 1, f_i, 0.45 if moving else (-0.25 if rear else 0.09 * math.sin(1.6 * t)))
        put(d["pose"], "location", 2, f_i, d.get("base_z", 0.0) + z)
        # mouth opens with the voice
        if d.get("mouth") is not None:
            o = visemes_at(windows, t) if visible else {}
            put(d["mouth"], "scale", 2, f_i, 1.0 + 1.6 * min(1.0, sum(o.values())))
        track[f] = (loc, visible, False, {})
    for (ob, path, idx), vals in keys.items():
        act_ = ob.animation_data.action if ob.animation_data and ob.animation_data.action else new_action(ob, ob.name + ".anim")
        fo, vo = compress(ALL_FRAMES, [0.0 if v is None else v for v in vals])
        bake(ob, act_, path, idx, fo, vo)
    ch.track = track


for ch in CHARACTERS.values():
    if getattr(ch, "cartoon", None) is not None:
        log("Animating %s ..." % ch.name)
        bake_animal(ch)

# ============================================================================ environment
HDRI_DIR = os.path.join(bpy.utils.system_resource("DATAFILES") or "", "studiolights", "world")


def hdri_file(name):
    p = os.path.join(HDRI_DIR, name + ".exr")
    return p if os.path.exists(p) else None


INDOOR = {"room", "school", "palace", "temple"}


def env_for(bg, time):
    bg = (bg or "sky").lower()
    time = (time or "day").lower()
    if PREVIEW or bg == "studio":
        return "studio"
    if bg == "plain":
        return "plain"
    if bg in INDOOR:
        # a room stays a room at night (it showed the open night landscape): the same interior, lamp-lit and dim
        return "interior_night" if time in ("night", "spooky") else "interior"
    if time in ("night", "spooky") or bg in ("night", "haunted"):
        return "night"
    if time == "evening":
        return "sunset"
    if bg in ("forest", "jungle"):
        return "forest"
    if bg == "village":
        return "courtyard"
    if bg == "forestvillage":
        return "forest"
    if bg in ("city", "road"):
        return "city"
    if bg == "image":
        return "interior"
    return "sunrise" if bg in ("beach", "sea", "river", "mountain", "field") else "forest" if bg == "sky" else "courtyard"


ENV_SETTINGS = {  # hdri, strength, sun energy, sun colour, ground colour (linear), ground roughness
    "studio": (None, 0.0, 2.0, (1.0, 0.97, 0.93), (0.18, 0.18, 0.19), 0.6),
    "plain": (None, 0.6, 2.5, (1.0, 0.96, 0.9), (0.3, 0.3, 0.3), 0.8),
    "forest": ("forest", 1.0, 3.0, (1.0, 0.95, 0.85), (0.07, 0.11, 0.03), 0.95),
    "courtyard": ("courtyard", 1.0, 3.5, (1.0, 0.95, 0.86), (0.2, 0.16, 0.11), 0.9),
    "city": ("city", 1.0, 3.2, (1.0, 0.95, 0.88), (0.09, 0.09, 0.1), 0.6),
    "sunrise": ("sunrise", 1.0, 3.0, (1.0, 0.86, 0.7), (0.16, 0.14, 0.09), 0.95),
    "sunset": ("sunset", 1.0, 2.2, (1.0, 0.62, 0.38), (0.12, 0.09, 0.06), 0.95),
    "night": ("night", 0.5, 0.25, (0.55, 0.65, 1.0), (0.025, 0.03, 0.04), 0.95),
    "interior": ("interior", 1.0, 1.2, (1.0, 0.93, 0.82), (0.18, 0.09, 0.04), 0.45),
    "interior_night": ("interior", 0.32, 0.9, (1.0, 0.78, 0.52), (0.1, 0.05, 0.025), 0.5),
}

scene_env = []
for s in SCENES:
    e = env_for(s.get("background"), s.get("time"))
    if e in ENV_SETTINGS and ENV_SETTINGS[e][0] and not hdri_file(ENV_SETTINGS[e][0]):
        e = "plain"
    s["_env"] = e
    scene_env.append(e)
envs = list(dict.fromkeys(scene_env)) or ["studio"]

world = bpy.data.worlds.new("RealWorld")
scene.world = world
world.use_nodes = True
wnt = world.node_tree
wnt.nodes.clear()
out = wnt.nodes.new("ShaderNodeOutputWorld")
prev = None
bg_color = hex_rgb(P.get("bgColor"), (0.4, 0.45, 0.5))
for i, e in enumerate(envs):
    hd, strength = ENV_SETTINGS[e][0], ENV_SETTINGS[e][1]
    bgn = wnt.nodes.new("ShaderNodeBackground")
    bgn.name = "bg_" + e
    if hd:
        tex = wnt.nodes.new("ShaderNodeTexEnvironment")
        tex.image = bpy.data.images.load(hdri_file(hd), check_existing=True)
        coord = wnt.nodes.new("ShaderNodeTexCoord")
        mapn = wnt.nodes.new("ShaderNodeMapping")
        mapn.inputs["Rotation"].default_value[2] = math.radians(90 + 37 * i)
        wnt.links.new(coord.outputs["Generated"], mapn.inputs["Vector"])
        wnt.links.new(mapn.outputs["Vector"], tex.inputs["Vector"])
        wnt.links.new(tex.outputs["Color"], bgn.inputs["Color"])
    elif e == "studio":
        bgn.inputs["Color"].default_value = (0.045, 0.047, 0.05, 1.0)
    else:
        bgn.inputs["Color"].default_value = (bg_color[0], bg_color[1], bg_color[2], 1.0)
    bgn.inputs["Strength"].default_value = strength if hd else 1.0
    if prev is None:
        prev = bgn.outputs[0]
    else:
        mx = wnt.nodes.new("ShaderNodeMixShader")
        mx.name = "mix_" + e
        wnt.links.new(prev, mx.inputs[1])
        wnt.links.new(bgn.outputs[0], mx.inputs[2])
        prev = mx.outputs[0]
wnt.links.new(prev, out.inputs["Surface"])

# ground
gm = pbr("Ground", (0.2, 0.2, 0.2), rough=0.9)
gnt = gm.node_tree
gb = next(n for n in gnt.nodes if n.type == "BSDF_PRINCIPLED")
grgb = gnt.nodes.new("ShaderNodeRGB")
grgb.name = "GroundRGB"
noise = gnt.nodes.new("ShaderNodeTexNoise")
noise.inputs["Scale"].default_value = 0.8
try:
    noise.inputs["Detail"].default_value = 8.0
except Exception:
    pass
_gmix, g_in_a, g_in_b, g_out = mix_rgb(gnt, "MULTIPLY", 0.55)
gnt.links.new(grgb.outputs[0], g_in_a)
gnt.links.new(noise.outputs["Color"], g_in_b)
gnt.links.new(g_out, gb.inputs["Base Color"])
ground_me = bpy.data.meshes.new("Ground")
bmg = bmesh.new()
bmesh.ops.create_grid(bmg, x_segments=1, y_segments=1, size=200.0)
bmg.to_mesh(ground_me)
bmg.free()
ground_me.materials.append(gm)
ground = bpy.data.objects.new("Ground", ground_me)
COLL.objects.link(ground)

# sun + moon
sun_data = bpy.data.lights.new("Sun", "SUN")
sun_data.angle = math.radians(2.0)
sun = bpy.data.objects.new("Sun", sun_data)
COLL.objects.link(sun)
sun.rotation_euler = (math.radians(50), 0.0, math.radians(-35))

# per-scene world / ground / sun keys
starts = [fr(s["_a"]) for s in SCENES] or [1]
if not SCENES:
    SCENES_ENV = ["studio"]
else:
    SCENES_ENV = [s["_env"] for s in SCENES]


def key_series(values_per_scene):
    frames, vals = [], []
    for f, v in zip(starts, values_per_scene):
        if frames and frames[-1] == f:
            vals[-1] = v
        else:
            frames.append(f)
            vals.append(v)
    return frames, vals


for e in envs[1:]:
    node = wnt.nodes["mix_" + e]
    idx = envs.index(e)
    vals = [1.0 if envs.index(se) == idx else (0.0 if envs.index(se) < idx else None) for se in SCENES_ENV]
    # mixes later in the chain must be 0 when an earlier environment is used; None = "don't care" -> 0
    vals = [0.0 if v is None else v for v in vals]
    fo, vo = key_series(vals)
    if len(set(vo)) == 1:
        node.inputs[0].default_value = vo[0]
    else:
        bake(wnt, new_action(wnt, "world.anim") if wnt.animation_data is None or wnt.animation_data.action is None
             else wnt.animation_data.action, 'nodes["%s"].inputs[0].default_value' % node.name, 0, fo, vo, constant=True)

g_cols = [ENV_SETTINGS[e][4] for e in SCENES_ENV]
g_rough = [ENV_SETTINGS[e][5] for e in SCENES_ENV]
grgb.outputs[0].default_value = (g_cols[0][0], g_cols[0][1], g_cols[0][2], 1.0)
gb.inputs["Roughness"].default_value = g_rough[0]
if len(set(g_cols)) > 1:
    gact = new_action(gnt, "ground.anim")
    for i in range(3):
        fo, vo = key_series([c[i] for c in g_cols])
        bake(gnt, gact, 'nodes["GroundRGB"].outputs[0].default_value', i, fo, vo, constant=True)
sun_e = [ENV_SETTINGS[e][2] for e in SCENES_ENV]
sun_c = [ENV_SETTINGS[e][3] for e in SCENES_ENV]
sun_data.energy = sun_e[0]
sun_data.color = sun_c[0]
if len(set(sun_e)) > 1 or len(set(sun_c)) > 1:
    sact = new_action(sun_data, "sun.anim")
    fo, vo = key_series(sun_e)
    bake(sun_data, sact, "energy", 0, fo, vo, constant=True)
    for i in range(3):
        fo, vo = key_series([c[i] for c in sun_c])
        bake(sun_data, sact, "color", i, fo, vo, constant=True)

# ---------------------------------------------------------------- props (one set per scene)
def mesh_obj(name, kind, dims, loc, mat, parent, rot=(0.0, 0.0, 0.0), seg=24):
    bmx = bmesh.new()
    if kind == "box":
        bmesh.ops.create_cube(bmx, size=1.0)
    elif kind == "sphere":
        bmesh.ops.create_uvsphere(bmx, u_segments=seg, v_segments=max(8, seg // 2), radius=0.5)
    elif kind == "ico":
        bmesh.ops.create_icosphere(bmx, subdivisions=2, radius=0.5)
    else:  # cylinder / cone
        r2 = 0.5 if kind == "cyl" else 0.0
        bmesh.ops.create_cone(bmx, cap_ends=True, segments=seg, radius1=0.5, radius2=r2, depth=1.0)
    for v in bmx.verts:
        v.co = Vector((v.co.x * dims[0], v.co.y * dims[1], v.co.z * dims[2]))
    me = bpy.data.meshes.new(name)
    bmx.to_mesh(me)
    bmx.free()
    if kind in ("sphere", "ico", "cyl", "cone"):
        for poly in me.polygons:
            poly.use_smooth = True
    me.materials.append(mat)
    ob = bpy.data.objects.new(name, me)
    COLL.objects.link(ob)
    ob.parent = parent
    ob.location = loc
    ob.rotation_euler = rot
    return ob


MAT = {}


def M(key):
    if key not in MAT:
        spec = {
            "wood": ((0.25, 0.13, 0.06), 0.55), "darkwood": ((0.1, 0.05, 0.025), 0.5),
            "cloth": ((0.6, 0.58, 0.55), 0.85), "white": ((0.75, 0.75, 0.73), 0.7),
            "stone": ((0.32, 0.3, 0.28), 0.9), "clay": ((0.45, 0.17, 0.07), 0.75),
            "red": ((0.6, 0.03, 0.02), 0.45), "gold": ((0.8, 0.55, 0.15), 0.3),
            "fruit": ((0.6, 0.25, 0.02), 0.5), "green": ((0.08, 0.25, 0.05), 0.6),
            # the built places (palace hall, village huts, room walls)
            "sand": ((0.62, 0.4, 0.17), 0.8), "plaster": ((0.5, 0.36, 0.24), 0.9), "marble": ((0.6, 0.56, 0.48), 0.35),
            "mud": ((0.34, 0.2, 0.11), 0.95), "thatch": ((0.5, 0.37, 0.13), 0.95), "earth": ((0.24, 0.16, 0.09), 0.95),
            "purple": ((0.25, 0.04, 0.3), 0.6),
        }[key]
        MAT[key] = pbr("m_" + key, spec[0], rough=spec[1], metal=1.0 if key == "gold" else 0.0)
    return MAT[key]


def p_table(n, par, x, y, s):
    mesh_obj(n, "box", (1.2 * s, 0.7 * s, 0.04), (x, y, 0.74), M("wood"), par)
    for dx in (-0.55, 0.55):
        for dy in (-0.3, 0.3):
            mesh_obj(n + "l", "box", (0.05, 0.05, 0.72), (x + dx * s, y + dy * s, 0.36), M("wood"), par)


def p_bench(n, par, x, y, s):
    mesh_obj(n, "box", (1.4 * s, 0.38, 0.05), (x, y, 0.45), M("wood"), par)
    for dx in (-0.6, 0.6):
        mesh_obj(n + "l", "box", (0.06, 0.34, 0.43), (x + dx * s, y, 0.215), M("wood"), par)


def p_stool(n, par, x, y, h):
    mesh_obj(n, "cyl", (0.42, 0.42, 0.05), (x, y, h - 0.025), M("wood"), par)
    for a in range(3):
        ang = a * 2.094
        mesh_obj(n + "l", "cyl", (0.04, 0.04, h - 0.05), (x + 0.14 * math.cos(ang), y + 0.14 * math.sin(ang), (h - 0.05) / 2),
                 M("darkwood"), par, seg=8)


def p_bed(n, par, x, y, s):
    mesh_obj(n, "box", (2.0, 1.0, 0.3), (x, y, 0.15), M("darkwood"), par)
    mesh_obj(n + "m", "box", (1.95, 0.95, 0.18), (x, y, 0.39), M("white"), par)
    mesh_obj(n + "p", "box", (0.4, 0.6, 0.1), (x - 0.75, y, 0.53), M("white"), par)


def p_rock(n, par, x, y, s):
    o = mesh_obj(n, "ico", (0.9 * s, 0.7 * s, 0.55 * s), (x, y, 0.12 * s), M("stone"), par)
    r = seeded(n)
    for v in o.data.vertices:
        v.co *= r.uniform(0.82, 1.15)


def p_pot(n, par, x, y, s):
    mesh_obj(n, "sphere", (0.4 * s, 0.4 * s, 0.36 * s), (x, y, 0.18 * s), M("clay"), par)
    mesh_obj(n + "n", "cyl", (0.2 * s, 0.2 * s, 0.12 * s), (x, y, 0.38 * s), M("clay"), par)


def p_ball(n, par, x, y, s):
    mesh_obj(n, "sphere", (0.22, 0.22, 0.22), (x, y, 0.11), M("red"), par)


def p_chest(n, par, x, y, s):
    mesh_obj(n, "box", (0.8 * s, 0.5 * s, 0.45 * s), (x, y, 0.225 * s), M("wood"), par)
    mesh_obj(n + "b", "box", (0.82 * s, 0.52 * s, 0.05 * s), (x, y, 0.3 * s), M("gold"), par)


def p_lamp(n, par, x, y, s):
    mesh_obj(n, "sphere", (0.14, 0.1, 0.05), (x, y, 0.03), M("clay"), par)
    ld = bpy.data.lights.new(n + "light", "POINT")
    ld.energy = 25.0
    ld.color = (1.0, 0.6, 0.25)
    ld.shadow_soft_size = 0.02
    lo = bpy.data.objects.new(n + "light", ld)
    COLL.objects.link(lo)
    lo.parent = par
    lo.location = (x, y, 0.1)


def p_campfire(n, par, x, y, s):
    for a in range(5):
        ang = a * 1.2566
        mesh_obj(n + "log", "cyl", (0.09, 0.09, 0.7), (x, y, 0.08), M("darkwood"), par,
                 rot=(math.radians(80), 0.0, ang), seg=10)
    mesh_obj(n + "glow", "cone", (0.35, 0.35, 0.45), (x, y, 0.25),
             pbr(n + "fire", (1.0, 0.4, 0.05), emit=(1.0, 0.35, 0.05), strength=12.0), par)
    ld = bpy.data.lights.new(n + "light", "POINT")
    ld.energy = 300.0
    ld.color = (1.0, 0.5, 0.2)
    lo = bpy.data.objects.new(n + "light", ld)
    COLL.objects.link(lo)
    lo.parent = par
    lo.location = (x, y, 0.5)


def p_fence(n, par, x, y, s):
    for i in range(7):
        mesh_obj(n + "p", "box", (0.08, 0.08, 1.0), (x - 1.5 + i * 0.5, y, 0.5), M("wood"), par)
    for z in (0.35, 0.8):
        mesh_obj(n + "r", "box", (3.1, 0.05, 0.08), (x, y, z), M("wood"), par)


def p_well(n, par, x, y, s):
    mesh_obj(n, "cyl", (1.2 * s, 1.2 * s, 0.75), (x, y, 0.375), M("stone"), par, seg=32)
    mesh_obj(n + "w", "cyl", (1.0 * s, 1.0 * s, 0.02), (x, y, 0.7), pbr(n + "water", (0.02, 0.04, 0.05), rough=0.05), par)


def p_pillar(n, par, x, y, s):
    mesh_obj(n, "cyl", (0.45 * s, 0.45 * s, 3.2 * s), (x, y, 1.6 * s), M("stone"), par, seg=24)


def p_throne(n, par, x, y, s):
    mesh_obj(n, "box", (0.8, 0.7, 0.5), (x, y, 0.25), M("gold"), par)
    mesh_obj(n + "b", "box", (0.8, 0.12, 1.3), (x, y + 0.3, 0.9), M("gold"), par)
    mesh_obj(n + "c", "box", (0.7, 0.6, 0.06), (x, y, 0.52), M("red"), par)


def p_basket(n, par, x, y, s):
    mesh_obj(n, "cyl", (0.5, 0.5, 0.25), (x, y, 0.125), M("wood"), par)
    r = seeded(n)
    for i in range(6):
        mesh_obj(n + "f", "sphere", (0.12, 0.12, 0.12), (x + r.uniform(-0.15, 0.15), y + r.uniform(-0.15, 0.15), 0.28),
                 M("fruit"), par, seg=12)


def _wall(n, par, size, loc, mat):
    """a wall / floor slab of a built place: seen, but it throws no shadow over the people (the light of the
    photo sky stays as it is)"""
    o = mesh_obj(n, "box", size, loc, mat, par)
    try:
        o.visible_shadow = False
    except Exception:
        pass
    return o


def build_place(si, s, par):
    """The place of a scene as a simple built set behind the people, so a king stands in a throne hall and a
    villager among huts - before, every place was only one of nine sky photographs (a "palace" was a modern room,
    a "village" a European courtyard). The photo still gives the light and what shows above / between the set.
    Returns the name of the set it built, or None (other places keep the photo alone)."""
    bg = (s.get("background") or "").lower()
    n = "s%d_place" % si
    if bg == "palace":
        _wall(n + "_floor", par, (22.0, 16.0, 0.02), (0.0, 3.0, 0.004), M("marble"))
        _wall(n + "_back", par, (22.0, 0.4, 7.0), (0.0, 8.0, 3.5), M("sand"))
        for sx in (-1, 1):
            _wall(n + "_side", par, (0.4, 16.0, 7.0), (sx * 11.0, 3.0, 3.5), M("sand"))
        _wall(n + "_frieze", par, (22.0, 0.1, 0.5), (0.0, 7.75, 5.4), M("gold"))
        _wall(n + "_drape", par, (22.0, 0.12, 0.9), (0.0, 7.7, 6.2), M("purple"))
        # the arch behind the throne: a dark red niche framed in gold
        _wall(n + "_niche", par, (3.4, 0.1, 4.4), (0.0, 7.75, 2.2), M("red"))
        for sx in (-1, 1):
            _wall(n + "_nframe", par, (0.25, 0.14, 4.6), (sx * 1.85, 7.72, 2.3), M("gold"))
        _wall(n + "_ntop", par, (3.95, 0.14, 0.3), (0.0, 7.72, 4.55), M("gold"))
        # columns down both sides, with gold bases and capitals
        for row, y in enumerate((2.6, 5.2, 7.2)):
            for sx in (-1, 1):
                x = sx * (3.6 + 1.5 * row)
                mesh_obj(n + "_col", "cyl", (0.55, 0.55, 5.2), (x, y, 2.6), M("marble"), par, seg=24)
                mesh_obj(n + "_colb", "cyl", (0.8, 0.8, 0.3), (x, y, 0.15), M("gold"), par, seg=24)
                mesh_obj(n + "_colc", "cyl", (0.85, 0.85, 0.35), (x, y, 5.3), M("gold"), par, seg=24)
        # the dais with the throne, and the red carpet up to it
        mesh_obj(n + "_dais", "box", (4.2, 2.4, 0.3), (0.0, 6.2, 0.15), M("sand"), par)
        mesh_obj(n + "_dais2", "box", (3.2, 1.8, 0.3), (0.0, 6.4, 0.45), M("sand"), par)
        if not any((pr.get("name") or "").lower() == "throne" for pr in (s.get("props") or [])):
            mesh_obj(n + "_seat", "box", (1.2, 0.9, 0.6), (0.0, 6.5, 0.9), M("gold"), par)
            mesh_obj(n + "_seatback", "box", (1.3, 0.16, 2.0), (0.0, 6.95, 1.9), M("gold"), par)
            mesh_obj(n + "_cushion", "box", (1.05, 0.8, 0.1), (0.0, 6.48, 1.25), M("red"), par)
            for sx in (-1, 1):
                mesh_obj(n + "_arm", "box", (0.16, 0.9, 0.5), (sx * 0.62, 6.5, 1.35), M("gold"), par)
                mesh_obj(n + "_knob", "sphere", (0.26, 0.26, 0.26), (sx * 0.62, 6.95, 3.0), M("gold"), par, seg=16)
        _wall(n + "_carpet", par, (2.0, 9.5, 0.02), (0.0, 1.2, 0.016), M("red"))
        return "throne hall"
    if bg in ("village", "forestvillage", "night", "haunted", "field"):
        _wall(n + "_earth", par, (40.0, 30.0, 0.02), (0.0, 8.0, 0.004), M("earth"))
        r = seeded("huts%d" % si)
        spots = [(-6.5, 9.0, 1.0), (-2.2, 12.5, 1.15), (4.2, 10.5, 0.95), (8.5, 13.5, 1.1)]
        if bg == "field":
            spots = spots[1:2]
        for k, (x, y, sc) in enumerate(spots):
            x += r.uniform(-0.6, 0.6)
            mesh_obj(n + "_hut", "cyl", (3.2 * sc, 3.2 * sc, 2.1 * sc), (x, y, 1.05 * sc), M("mud"), par, seg=20)
            mesh_obj(n + "_roof", "cone", (4.6 * sc, 4.6 * sc, 2.0 * sc), (x, y, 3.05 * sc), M("thatch"), par, seg=20)
            mesh_obj(n + "_door", "box", (0.8 * sc, 0.1, 1.5 * sc), (x, y - 1.6 * sc, 0.75 * sc), M("darkwood"), par)
        return "village huts"
    if bg in ("room", "school"):
        _wall(n + "_floor", par, (14.0, 10.0, 0.02), (0.0, 1.5, 0.004), M("earth"))
        _wall(n + "_back", par, (14.0, 0.3, 3.4), (0.0, 4.6, 1.7), M("plaster"))
        for sx in (-1, 1):
            _wall(n + "_side", par, (0.3, 10.0, 3.4), (sx * 7.0, 1.5, 1.7), M("plaster"))
        mesh_obj(n + "_door", "box", (1.0, 0.1, 2.0), (-4.2, 4.42, 1.0), M("darkwood"), par)
        mesh_obj(n + "_shelf", "box", (1.8, 0.3, 0.06), (3.6, 4.35, 1.5), M("wood"), par)
        for k in range(3):
            mesh_obj(n + "_potk", "sphere", (0.28, 0.28, 0.26), (3.0 + 0.6 * k, 4.3, 1.66), M("clay"), par, seg=14)
        return "room walls"
    return None


PROPS = {"table": p_table, "bench": p_bench, "bed": p_bed, "rock": p_rock, "pot": p_pot, "ball": p_ball,
         "chest": p_chest, "lamp": p_lamp, "campfire": p_campfire, "fence": p_fence, "well": p_well,
         "pillar": p_pillar, "throne": p_throne, "basket": p_basket}
POS = {"left": (-2.3, 1.2), "right": (2.3, 1.2), "center": (0.0, 1.9), "front": (-1.7, -0.7), "back": (0.4, 3.2),
       "far": (1.5, 9.0)}
skipped_props = set()
SETS = []
for si, s in enumerate(SCENES):
    par = bpy.data.objects.new("set_%d" % si, None)
    COLL.objects.link(par)
    SETS.append(par)
    auto = [(-2.4, 1.4), (2.4, 1.4), (-1.3, 2.6), (1.4, 2.8), (0.0, 4.0), (-3.2, 3.5), (3.3, 3.6)]
    ai = 0
    for k, pr in enumerate(s.get("props") or []):
        nm = (pr.get("name") or "").lower()
        fn = PROPS.get(nm)
        if fn is None:
            skipped_props.add(nm)
            continue
        cnt = int(clamp(int(pr.get("count") or 1), 1, 6))
        pos = (pr.get("pos") or "auto").lower()
        for j in range(cnt):
            if pos in POS:
                bx, by = POS[pos]
            else:
                bx, by = auto[ai % len(auto)]
                ai += 1
            fn("s%d_%s_%d_%d" % (si, nm, k, j), par, bx + j * 0.9 * (1 if bx >= 0 else -1), by + j * 0.3, 1.0)
    try:
        built = build_place(si, s, par)
        if built:
            log("Scene %d: %s built behind the people" % (si + 1, built))
    except Exception as e:
        log("Scene %d: the place could not be built (%s) - the photo background alone is used." % (si + 1, e))
    # backdrop photo
    if (s.get("background") or "").lower() == "image" and P.get("bgImage") and os.path.exists(P["bgImage"]):
        try:
            img = bpy.data.images.load(P["bgImage"], check_existing=True)
            iw, ih = img.size[0] or 16, img.size[1] or 9
            m = bpy.data.materials.new("backdrop_%d" % si)
            m.use_nodes = True
            nt = m.node_tree
            nt.nodes.clear()
            tex = nt.nodes.new("ShaderNodeTexImage")
            tex.image = img
            em = nt.nodes.new("ShaderNodeEmission")
            o = nt.nodes.new("ShaderNodeOutputMaterial")
            nt.links.new(tex.outputs["Color"], em.inputs["Color"])
            nt.links.new(em.outputs[0], o.inputs["Surface"])
            hgt = 14.0
            wid = hgt * iw / ih
            bd = mesh_obj("backdrop_%d" % si, "box", (wid, 0.01, hgt), (0.0, 9.0, hgt / 2 - 1.0), m, par)
            try:
                bd.visible_shadow = False
            except Exception:
                pass
        except Exception as e:
            log("Could not use the uploaded background image: %s" % e)
if skipped_props:
    log("Objects not made for realistic scenes (the photo background shows the place instead): %s"
        % ", ".join(sorted(skipped_props)))

def timed_holder(name, parent, x, y, a, b):
    """an empty at (x, y) that shows its children only from just before a (seconds) until just after b, so a
    stool / mat is not in the way while people walk through that spot earlier or later in the scene"""
    hold = bpy.data.objects.new(name, None)
    COLL.objects.link(hold)
    hold.parent = parent
    hold.location = (x, y, 0.0)
    keys = {}
    if a - 0.6 > 0:
        keys[fr(a - 0.6)] = 0.001
    keys[max(1, fr(a - 0.3))] = 1.0
    keys[min(TOTAL, fr(b + 0.3))] = 1.0
    if fr(b + 0.6) < TOTAL:
        keys[fr(b + 0.6)] = 0.001
    frames = sorted(keys)
    vals = [keys[f] for f in frames]
    act = new_action(hold, name + ".show")
    for i in range(3):
        bake(hold, act, "scale", i, frames, vals)
    return hold


# stools under sitting people, mats under sleeping people
for si, s in enumerate(SCENES):
    for c in s["_cast"]:
        ch = CHARACTERS[c["id"]]
        if getattr(ch, "cartoon", None) is not None:
            continue   # animals sit / sleep on the ground
        stools = set()
        for k, sg in enumerate(c["_segs"]):
            if sg.sit and (sg.run_a, sg.x0) not in stools:
                stools.add((sg.run_a, sg.x0))
                # seat just under the hip joint of a sitting person (calf + ankle height, minus the buttocks)
                h = max(0.22, (ch.calf_len + (ch.hip_h - ch.leg_len) - 0.09) * ch.size)
                hold = timed_holder("stool_%d_%s_%d" % (si, ch.id, k), SETS[si], sg.x0, c["_y"] + 0.06 * ch.size,
                                    sg.run_a, sg.run_b)
                p_stool("stool_%d_%s_%d_seat" % (si, ch.id, k), hold, 0.0, 0.0, h)
            elif sg.act == "sleep":
                # the sleeper lies along X, centred on its place (see the sleep shift in the bake loop)
                hold = timed_holder("mat_%d_%s_%d" % (si, ch.id, k), SETS[si], sg.x0, c["_y"], sg.a, sg.b)
                mesh_obj("mat_%d_%s_%d_cloth" % (si, ch.id, k), "box", (ch.top_h * ch.size + 0.3, 0.75 * ch.size, 0.08),
                         (0.0, 0.0, 0.04), M("cloth"), hold)

# show each set only during its scene
for si, par in enumerate(SETS):
    frames, vals = [1], [-1000.0]
    a, b = fr(SCENES[si]["_a"]), fr(SCENES[si]["_b"])
    if a <= 1:
        vals[0] = 0.0
    else:
        frames.append(a)
        vals.append(0.0)
    if b < TOTAL and si + 1 < len(SCENES):
        frames.append(fr(SCENES[si + 1]["_a"]))
        vals.append(-1000.0)
    act = new_action(par, par.name + ".show")
    bake(par, act, "location", 2, frames, vals, constant=True)

# ============================================================================ camera
cam_data = bpy.data.cameras.new("Camera")
cam_data.sensor_fit = "VERTICAL"
cam_data.sensor_height = 24.0
cam_data.clip_start = 0.05
cam_data.clip_end = 2000.0
cam = bpy.data.objects.new("Camera", cam_data)
COLL.objects.link(cam)
cam.rotation_mode = "QUATERNION"
scene.camera = cam
use_dof = not DRAFT
try:
    cam_data.dof.use_dof = use_dof
except Exception:
    use_dof = False

key_data = bpy.data.lights.new("KeyLight", "AREA")
key_data.energy = 140.0
key_data.size = 1.2
key_data.color = (1.0, 0.95, 0.9)
key = bpy.data.objects.new("KeyLight", key_data)
COLL.objects.link(key)
key.parent = cam
key.location = (-1.1, 0.7, 0.2)
key.rotation_euler = (0.0, math.radians(-18), 0.0)
if "studio" in envs:
    for nm, loc, en in (("Rim", (2.2, 2.0, 2.4), 260.0), ("Fill", (2.5, -2.5, 1.6), 90.0)):
        ld = bpy.data.lights.new(nm, "AREA")
        ld.energy = en
        ld.size = 1.5
        lo = bpy.data.objects.new(nm, ld)
        COLL.objects.link(lo)
        d = Vector((0, 0, 1.2)) - Vector(loc)
        lo.location = loc
        lo.rotation_mode = "QUATERNION"
        lo.rotation_quaternion = d.to_track_quat("-Z", "Y")

TAN_V_PER_LENS = 12.0  # sensor height / 2
ASPECT = W / float(H)


def frame_dist(lens, h, w):
    tv = TAN_V_PER_LENS / lens
    th = tv * ASPECT
    return max(h / (2 * tv), w / (2 * th))


def char_state(cid, f):
    ch = CHARACTERS.get(cid)
    if ch is None or f not in ch.track:
        return None
    loc, visible, lying, p = ch.track[f]
    if not visible:
        return None
    top = loc[2] + (0.35 if lying else ch.top_h * ch.size)  # top of the head (lower when sitting)
    return Vector(loc), top, ch


def plan_shots(s):
    a0, b0 = s["_a"], s["_b"]
    n = len(s["_cast"])
    if PREVIEW or n == 0:
        return [(a0, b0, "full" if n <= 1 else "wide", None)]
    shots = []
    t = a0
    est = min(2.5, b0 - a0)
    shots.append([a0, a0 + est, "wide", None])
    t = a0 + est
    last_type, last_spk = None, None
    for ln in s["_lines"]:
        ls = max(t, float(ln["start"]) - 0.15)
        le = min(b0, float(ln["end"]) + 0.1)
        if le - ls < 0.6:
            continue
        if ls - t > 1.2:
            shots.append([t, ls, "wide" if n > 2 else "two", None])
        elif shots:
            shots[-1][1] = ls
        spk = ln["speaker"]
        if n == 1:
            typ = "close" if last_type == "med" else "med"
        else:
            typ = "close" if (spk == last_spk and last_type == "med") or (le - ls > 5.0 and last_type == "med") else "med"
        # walking speakers: a following group shot reads better than a tight one
        c = cast_entry(s, spk)
        if c is not None and any(sg.act in TRAVEL and sg.a < le and sg.b > ls for sg in c["_segs"]):
            typ = "two" if n <= 2 else "wide"
        if c is None:
            # the narrator tells: show everybody in the scene (a "medium shot" of nobody fell back to a wide
            # shot around whoever stood in the middle - once the close-up of a dog for a whole line)
            typ = "full" if n == 1 else ("two" if n == 2 else "wide")
            spk = None
        shots.append([ls, le, typ, spk])
        last_type, last_spk = typ, spk
        t = le
    if b0 - t > 0.05:
        if b0 - t < 1.0 and shots:
            shots[-1][1] = b0
        else:
            shots.append([t, b0, "wide" if n > 2 else ("two" if n == 2 else "full"), None])
    # merge very short shots into the previous one
    merged = []
    for sh in shots:
        if merged and sh[1] - sh[0] < 1.0:
            merged[-1][1] = sh[1]
        else:
            merged.append(sh)
    return [tuple(x) for x in merged]


SHOTS = []
for si, s in enumerate(SCENES):
    for sh in plan_shots(s):
        SHOTS.append((si,) + sh)


def shot_at(t):
    hit = SHOTS[-1] if SHOTS else None
    for sh in SHOTS:
        if sh[1] - 1e-6 <= t < sh[2]:
            return sh
    return hit


cam_frames = list(range(1, TOTAL + 1)) if not ONLY_FRAMES else ALL_FRAMES
cl = ([], [], [])
cr = ([], [], [], [])
lens_v, focus_v = [], []
last_q = None
for f in cam_frames:
    t = (f - 1) / FPS
    sh = shot_at(t)
    if sh is None:
        C, T, lens = Vector((0, -6, 1.5)), Vector((0, 0, 1.0)), 35.0
    else:
        si, sa, sb, typ, spk = sh
        s = SCENES[si]
        states = [char_state(c["id"], f) for c in s["_cast"]]
        states = [x for x in states if x is not None]
        prog = clamp((t - sa) / max(0.5, sb - sa), 0.0, 1.0)
        side = 0.1 if si % 2 == 0 else -0.1
        if states:
            # keep people who are walking out of the picture from dragging the camera
            # (the people are the middle of the picture, not an animal that ran ahead; whoever speaks in this shot
            # is always in it; and a small animal alone is not framed like a giant)
            humans = [x for x in states if getattr(x[2], "cartoon", None) is None]
            ref = humans or states
            xs = sorted(x[0].x for x in ref)
            med = xs[len(xs) // 2]
            if spk and char_state(spk, f) is not None:
                med = char_state(spk, f)[0].x
            keep = [x for x in states if abs(x[0].x - med) < 3.5] or states
            cx = sum(x[0].x for x in keep) / len(keep)
            cy = sum(x[0].y for x in keep) / len(keep)
            tallest = max(max(x[2].top_h * x[2].size for x in keep), 1.1)
            spread = (max(x[0].x for x in keep) - min(x[0].x for x in keep))
        else:
            cx, cy, tallest, spread = 0.0, 0.0, 1.75, 0.0
        target_state = char_state(spk, f) if spk else None
        if typ in ("med", "close") and target_state is not None:
            pos, top, ch = target_state
            others = [x for x in states if x[2] is not ch]
            lean = 0.0
            if others:
                o = min(others, key=lambda x: abs(x[0].x - pos.x))
                lean = 1.0 if o[0].x > pos.x else -1.0
            # frame from the top of the head down: waist-up (medium) or head + shoulders (close), small headroom
            if typ == "med":
                lens, h, w, ang = 50.0, 0.95 * ch.size, 0.9 * ch.size, 0.38 * lean
            else:
                lens, h, w, ang = 75.0, 0.5 * ch.size, 0.42 * ch.size, 0.3 * lean
            zt = top + 0.07 * ch.size - h / 2
            T = Vector((pos.x, pos.y, zt))
            elev = 0.03
        elif typ == "full":
            lens = 40.0
            h = tallest * 1.18
            w = spread + 1.1
            T = Vector((cx, cy, tallest * 0.52))
            ang, elev = 0.12 if not PREVIEW else 0.18, 0.05
        elif typ == "two":
            lens = 35.0
            h = tallest * 0.8
            w = spread + 1.0
            T = Vector((cx, cy, tallest * 0.62))
            ang, elev = side, 0.04
        else:  # wide
            lens = 28.0
            h = tallest * 1.35
            w = spread + 1.8
            T = Vector((cx, cy, tallest * 0.5))
            ang, elev = side * 1.5, 0.08
        dist = frame_dist(lens, h, w) * (1.0 - 0.06 * smooth(prog))
        d = Vector((math.sin(ang) * math.cos(elev), -math.cos(ang) * math.cos(elev), math.sin(elev)))
        C = T + d * dist
        if typ in ("med", "close", "two"):
            C += Vector((0.006 * math.sin(1.3 * t) + 0.004 * math.sin(2.9 * t + 1.0), 0.0,
                         0.005 * math.sin(1.7 * t + 2.0) + 0.003 * math.sin(3.3 * t)))
        C.z = max(C.z, 0.25)
    q = (T - C).to_track_quat("-Z", "Y")
    if last_q is not None and last_q.dot(q) < 0:
        q = -q
    last_q = q
    for i in range(3):
        cl[i].append(C[i])
    for i in range(4):
        cr[i].append(q[i])
    lens_v.append(lens)
    focus_v.append((T - C).length)

cact = new_action(cam, "camera.move")
for i in range(3):
    bake(cam, cact, "location", i, cam_frames, cl[i])
for i in range(4):
    bake(cam, cact, "rotation_quaternion", i, cam_frames, cr[i])
dact = new_action(cam_data, "camera.lens")
bake(cam_data, dact, "lens", 0, cam_frames, lens_v)
if use_dof:
    cam_data.dof.aperture_fstop = 2.0 if CINEMA else 2.8   # cinema: softer background, the speaker stands out
    bake(cam_data, dact, "dof.focus_distance", 0, cam_frames, focus_v)
log("Camera: %d shots" % len(SHOTS))

# ============================================================================ cloth simulation (saree / long dress)
def _move_modifier(ob, mod, index):
    try:
        ob.modifiers.move(len(ob.modifiers) - 1, index)
        return
    except Exception:
        pass
    try:
        with bpy.context.temp_override(object=ob, active_object=ob):
            bpy.ops.object.modifier_move_to_index(modifier=mod.name, index=index)
    except Exception:
        pass


def _cloth_on(ob, a, b):
    """cloth modifier right after the armature (before any subdivision), simulated from frame a to b"""
    m = ob.modifiers.new("Saree cloth", "CLOTH")
    arm_i = max([i for i, x in enumerate(ob.modifiers) if x.type == "ARMATURE"] or [-1])
    _move_modifier(ob, m, arm_i + 1)
    s = m.settings
    # the pallu and the pleats: stiff against bending, so they hang as sheets / keep their folds
    pallu = any(ob.name.endswith(x) or (x + ".") in ob.name for x in (".pallu", ".pleats"))
    # the pallu: one light layer that hangs as a sheet (stiffer against bending) instead of crumpling
    for attr, val in (("vertex_group_mass", "cloth_pin"), ("quality", 6), ("mass", 0.15 if pallu else 0.25),
                      ("air_damping", 2.0 if pallu else 1.5),
                      ("tension_stiffness", 8.0), ("compression_stiffness", 8.0), ("shear_stiffness", 4.0),
                      ("bending_stiffness", 2.5 if pallu else 0.25), ("pin_stiffness", 2.0), ("tension_damping", 5.0),
                      ("compression_damping", 5.0), ("bending_damping", 0.5)):
        try:
            setattr(s, attr, val)
        except Exception:
            pass
    cs = m.collision_settings
    for attr, val in (("use_collision", True), ("distance_min", 0.006), ("use_self_collision", False),
                      ("collision_quality", 3)):
        try:
            setattr(cs, attr, val)
        except Exception:
            pass
    m.point_cache.frame_start = a
    m.point_cache.frame_end = b
    return m


def hide_offstage():
    """Speed, same picture: somebody who is not in the scene being drawn was only parked far away, and Blender still
    worked out the whole body (skeleton, skin smoothing, clothes, face shapes) for every frame - with 7 people in a
    story and 2 on screen, most of each frame's time. Their meshes are now switched off (for the render and for
    the cloth simulation) for exactly the frames in which they are off stage."""
    if ONLY_FRAMES:
        return
    n_obj = 0
    for ch in CHARACTERS.values():
        track = getattr(ch, "track", None)
        root = getattr(ch, "ctrl", None)
        if not track or root is None:
            continue
        keyf, keyv, prev = [], [], None
        try:
            for f in sorted(track):
                hid = 0.0 if track[f][1] else 1.0
                if hid != prev:
                    keyf.append(f)
                    keyv.append(hid)
                    prev = hid
        except Exception:
            continue
        if not keyf or all(v == 0.0 for v in keyv):
            continue
        cloth_pieces = set(getattr(ch, "cloths", None) or ())   # the saree pieces are shown / hidden per scene by setup_cloth
        for o in bpy.data.objects:
            if o.type != "MESH" or o in cloth_pieces:
                continue
            p = o
            while p is not None and p != root:
                p = p.parent
            if p is None:
                continue
            ad = o.animation_data
            act = ad.action if ad and ad.action else new_action(o, o.name + ".show")
            for path in ("hide_render", "hide_viewport"):
                bake(o, act, path, 0, keyf, keyv, constant=True)
            n_obj += 1
    if n_obj:
        log("Faster: people who are not in a scene are left out of its frames (%d parts switched per scene)" % n_obj)


def setup_cloth():
    dressed = [ch for ch in CHARACTERS.values() if getattr(ch, "cloths", None)]
    if not dressed:
        return
    import time
    t0 = time.time()
    # several processes share the video ("renderRange"): the cloth only needs simulating up to this process's last
    # frame - and not at all for scenes that are over before its first frame
    _rng = P.get("renderRange") or []
    last_needed = max(ONLY_FRAMES) if ONLY_FRAMES else (int(_rng[1]) if len(_rng) == 2 else TOTAL)
    first_needed = min(ONLY_FRAMES) if ONLY_FRAMES else (int(_rng[0]) if len(_rng) == 2 else 1)
    # what the dress collides with: the bodies (after their armature) and the ground
    for ch in CHARACTERS.values():
        if getattr(ch, "body", None) is None:
            continue
        if not any(x.type == "COLLISION" for x in ch.body.modifiers):
            ch.body.modifiers.new("Collision", "COLLISION")
            try:
                ch.body.collision.thickness_outer = 0.008
                ch.body.collision.damping = 0.6
            except Exception:
                pass
    try:
        ground.modifiers.new("Collision", "COLLISION")
    except Exception:
        pass
    n_sims = 0
    for ch in dressed:
        # one simulation per scene the character is in: people jump to a new place at every scene cut, which a
        # single cloth simulation can't follow (it would fly apart)
        spans = []
        for s in SCENES:
            if cast_entry(s, ch.id) is None:
                continue
            a, b = fr(s["_a"]), min(fr(s["_b"]), TOTAL, last_needed)
            if b - a >= 1 and min(fr(s["_b"]), TOTAL) >= first_needed:
                spans.append((a, b))
        if not spans:
            continue
        objs = []
        for piece in ch.cloths:
            for i, (a, b) in enumerate(spans):
                ob = piece if i == 0 else piece.copy()
                if i > 0:
                    COLL.objects.link(ob)
                _cloth_on(ob, a, b)
                objs.append((ob, a, b))
                n_sims += 1
        # each piece shows only during its own scene - also when there is just one: after its scene the simulated
        # cloth stayed where it was while the body left (a dress / suit without a head standing in the next scene)
        if objs:
            for ob, a, b in objs:
                frames, vals = [1], [1.0]
                if a > 1:
                    frames.append(a)
                    vals.append(0.0)
                else:
                    vals[0] = 0.0
                if b < TOTAL:
                    frames.append(b + 1)
                    vals.append(1.0)
                act = ob.animation_data.action if ob.animation_data and ob.animation_data.action else new_action(ob, ob.name + ".show")
                bake(ob, act, "hide_render", 0, frames, vals, constant=True)
    log("Saree cloth: simulating %d piece(s) (dress / pallu / pleats) ..." % n_sims)
    try:
        with bpy.context.temp_override(scene=scene):
            bpy.ops.ptcache.bake_all(bake=True)
        log("Saree cloth simulated in %.0f s" % (time.time() - t0))
    except Exception as e:
        log("Cloth simulation could not be baked ahead (%s) - it is computed while rendering." % e)


try:
    hide_offstage()        # (before the cloth: its simulation steps through the frames too)
except Exception as e:
    log("People off stage could not be left out (%s) - the video is drawn as before, only slower." % e)
setup_cloth()

# ============================================================================ render settings
for vt in ("AgX", "Filmic"):
    try:
        scene.view_settings.view_transform = vt
        break
    except Exception:
        continue
for look in ("AgX - Medium High Contrast", "Medium High Contrast"):
    try:
        scene.view_settings.look = look
        break
    except Exception:
        continue

# smoothing (subdivision) is recomputed for every frame on one processor core: on 3 people it cost about 1 s of each
# Full HD frame. It stays where it shows – the skin (round heads, cheeks, hands in close-ups) and the simulated
# saree – and is left out on clothes, shoes, teeth, tongue, eyebrows and lashes (no visible difference at Full HD).
# 🌟 Cinema and 4K keep it everywhere.
FULL_SMOOTH = CINEMA or max(W, H) > 1920
if SUBDIV > 0 and not FULL_SMOOTH:
    _off = 0
    for _ob in bpy.data.objects:
        if _ob.type != "MESH" or _ob.name.endswith(".body") or any(m.type == "CLOTH" for m in _ob.modifiers):
            continue
        for _md in _ob.modifiers:
            if _md.type == "SUBSURF" and _md.render_levels > 0:
                _md.render_levels = 0
                _off += 1
    log("Smoothing kept on skin and saree cloth (%d other parts drawn without it – faster)" % _off)

samples = P.get("samples", {})
if ENGINE == "CYCLES":
    scene.render.engine = "CYCLES"
    cy = scene.cycles
    cy.device = "CPU"
    cy.samples = max(16, int(samples.get("cycles", 64)))
    for attr, val in (("use_adaptive_sampling", True), ("use_denoising", True), ("max_bounces", 6),
                      ("diffuse_bounces", 3), ("glossy_bounces", 2), ("transmission_bounces", 4),
                      ("transparent_max_bounces", 16), ("sample_clamp_indirect", 6.0)):
        try:
            setattr(cy, attr, val)
        except Exception:
            pass
    try:
        scene.render.use_persistent_data = True
    except Exception:
        pass
else:
    for eng in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):
        try:
            scene.render.engine = eng
            break
        except TypeError:
            continue
    ee = scene.eevee
    try:
        # light passes per frame (Full HD 6, HD 6, 4K 8, quick test 4, Cinema 48). Measured on a Radeon RX 550 at
        # Full HD: 24 passes + ray tracing 5.9 s per frame, 8 passes without ray tracing 2.8 s, 6 passes + the
        # lighter smoothing / shadows below 1.6 s – the faces look the same side by side
        ee.taa_render_samples = 48 if CINEMA else max(4 if DRAFT else 6, min(12, int(samples.get("eevee", 32)) // 8))
    except Exception:
        pass
    # screen-space ray tracing (reflections / bounce light) only for 🌟 Cinema: on a small graphics card it costs
    # about 20 % of every frame for a difference that is hard to see on skin and clothes. Below 🌟 Cinema / 4K:
    # half-resolution shadow maps and fewer shadow steps (soft shadows stay soft, about 8 % faster).
    for attr, val in (("use_shadows", True), ("use_raytracing", CINEMA), ("shadow_ray_count", 2 if CINEMA else 1),
                      ("shadow_step_count", 4 if FULL_SMOOTH else 2), ("use_gtao", True), ("use_soft_shadows", True),
                      ("shadow_resolution_scale", 1.0 if FULL_SMOOTH else 0.5),
                      ("use_ssr", not DRAFT), ("use_bloom", False), ("use_volumetric_shadows", False)):
        try:
            setattr(ee, attr, val)
        except Exception:
            pass
    try:
        ee.ray_tracing_method = "SCREEN"
    except Exception:
        pass
try:
    scene.render.film_transparent = False
except Exception:
    pass
if CINEMA and not ONLY_FRAMES:
    # natural motion blur like a real camera (180° shutter): moving hands / walking legs are no longer "stuttery"
    try:
        scene.render.use_motion_blur = True
        scene.render.motion_blur_shutter = 0.5
    except Exception as e:
        log("Motion blur not available (%s)" % e)
    log("Cinema quality: motion blur, %s, 2 shadow rays, f/2.0 depth of field" %
        ("48 EEVEE passes" if ENGINE != "CYCLES" else "%d Cycles samples" % scene.cycles.samples))

frames_dir = P["framesDir"]
os.makedirs(frames_dir, exist_ok=True)
img = scene.render.image_settings
img.file_format = "PNG"
img.color_mode = "RGB"
try:
    img.compression = 15
except Exception:
    pass
scene.render.filepath = os.path.join(frames_dir, "frame_#####")
scene.render.use_file_extension = True
scene.render.use_overwrite = True
if P.get("keepFrames") and not ONLY_FRAMES:
    # continuing after a try that stopped half-way: the frames already in the folder are whole (checked by the
    # website) and are not drawn again
    scene.render.use_overwrite = False
    log("Continuing: frames that are already drawn are skipped")

if ONLY_FRAMES:
    log("Rendering %d still frame(s) at %dx%d with %s" % (len(ONLY_FRAMES), W, H, scene.render.engine))
    for f in ONLY_FRAMES:
        scene.frame_set(f)
        scene.render.filepath = os.path.join(frames_dir, "frame_%05d" % f)
        bpy.ops.render.render(write_still=True)
        print("Saved: frame %d" % f, flush=True)
else:
    # "renderRange": several Blender processes share one video (each builds the same animation, draws its part)
    rng = P.get("renderRange") or []
    if len(rng) == 2 and 1 <= int(rng[0]) <= int(rng[1]) <= TOTAL:
        scene.frame_start, scene.frame_end = int(rng[0]), int(rng[1])
    log("Rendering %d frames at %dx%d, %d fps with %s (%d people)" % (scene.frame_end - scene.frame_start + 1, W, H, FPS,
                                                                     scene.render.engine, len(CHARACTERS)))
    bpy.ops.render.render(animation=True)
log("Render finished")

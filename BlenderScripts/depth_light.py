"""
🎥 Depth & light for the 2D story cartoon, in Blender (2.5D):

    blender -b --factory-startup -P depth_light.py -- job.json [EEVEE|CYCLES]

The 2D renderer keeps drawing the characters and places (that look stays exactly as it is). Per frame it has written
the place (bg_NNNNN.jpg), the characters on a see-through layer (ch_NNNNN.png) and depth facts (dp_NNNNN.json: the floor
line, the characters' feet, the painted lamps / fires). Here each frame becomes a small 3D set:

  • the place is projected onto a bent card: above the floor line it stands far away (sky, back wall), below it the
    ground comes towards the camera - from the original camera position it looks exactly like the drawing;
  • the characters stand on their own card at the depth of their feet (the ground under their feet is never in front);
  • a slow camera move per scene (push in / drift / rise) then shows real parallax between near and far;
  • lighting: a key light coloured by the time of day, the painted lamps and fires as real point lights that light the
    characters near them, haze in the air (far things fade into it - aerial perspective, light glows in it) and a
    gentle depth of field focused on the characters.

job.json: {"framesDir", "outDir", "width", "height", "fps", "from", "to", "scenes": [{"start", "end", "time"}],
           "options": {"move": "auto|push|drift|rise|none", "strength": 0..1, "haze": 0..1, "dof": 0..1, "lamps": bool,
                       "light": 0..1}}
Prints "Saved: <file>" per frame.
"""
import json
import math
import os
import sys

import bpy

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
with open(argv[0], encoding="utf-8-sig") as fh:
    J = json.load(fh)
ENGINE = (argv[1] if len(argv) > 1 else "EEVEE").upper()
O = J.get("options") or {}
W, H, FPS = int(J["width"]), int(J["height"]), float(J["fps"])
FR, OUT = J["framesDir"], J["outDir"]
os.makedirs(OUT, exist_ok=True)
SCENES = J.get("scenes") or []
STRENGTH = max(0.0, min(1.0, float(O.get("strength", 0.5))))
HAZE = max(0.0, min(1.0, float(O.get("haze", 0.5))))
DOF = max(0.0, min(1.0, float(O.get("dof", 0.4))))
LIGHT = max(0.0, min(1.0, float(O.get("light", 0.5))))
LAMPS = bool(O.get("lamps", True))
MOVE = O.get("move", "auto")


def log(*a):
    print("DEPTH:", *a, flush=True)


# ------------------------------------------------------------------------------------------------ scene setup
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
if ENGINE == "CYCLES":
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 24
    scene.cycles.use_denoising = True
else:
    for eng in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):
        try:
            scene.render.engine = eng
            break
        except TypeError:
            continue
    ee = scene.eevee
    for attr, val in (("taa_render_samples", 16), ("use_gtao", False), ("use_bloom", False), ("use_raytracing", False),
                      ("use_shadows", True), ("shadow_ray_count", 1), ("shadow_step_count", 4),
                      ("volumetric_start", 0.5), ("volumetric_end", 80.0), ("volumetric_tile_size", "8"),
                      ("volumetric_samples", 48), ("volumetric_sample_distribution", 0.8),
                      ("use_volumetric_shadows", False), ("volumetric_light_clamp", 0.0)):
        try:
            setattr(ee, attr, val)
        except Exception:
            pass
r = scene.render
r.resolution_x, r.resolution_y, r.resolution_percentage = W, H, 100
r.fps = int(round(FPS))
r.film_transparent = False
r.image_settings.file_format = "PNG"
r.image_settings.color_mode = "RGB"
r.image_settings.compression = 15
# the drawing's own colours: no film curve
scene.view_settings.view_transform = "Standard"
try:
    scene.view_settings.look = "None"
except Exception:
    pass
scene.view_settings.exposure = 0.0
scene.view_settings.gamma = 1.0
scene.unit_settings.system = "METRIC"

# camera: at the origin looking along +Y, Z up
FOV = math.radians(50.0)
W1 = 2 * math.tan(FOV / 2)            # frame width at depth 1
H1 = W1 * H / W
cam_data = bpy.data.cameras.new("cam")
cam_data.sensor_fit = "HORIZONTAL"
cam_data.lens_unit = "FOV"
MARGIN = 1.03 + 0.07 * STRENGTH        # a little closer than the drawing, so a moving camera never sees an edge
cam_data.angle = 2 * math.atan(math.tan(FOV / 2) / MARGIN)
cam_data.clip_start, cam_data.clip_end = 0.05, 500
cam = bpy.data.objects.new("cam", cam_data)
scene.collection.objects.link(cam)
scene.camera = cam
cam.rotation_euler = (math.pi / 2, 0, 0)
cam_data.dof.use_dof = DOF > 0.01
cam_data.dof.aperture_fstop = 4.5 - 3.6 * DOF


def image(name):
    img = bpy.data.images.new(name, 4, 4, alpha=True)
    img.source = "FILE"
    return img


SCALES = []
LIT = 0.45 * LIGHT                     # share of the picture that the 3D lights shade


def material(name, img, alpha):
    """the drawing as it is (emission) plus a share that the lights in the scene shade"""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = img
    tex.extension = "EXTEND"
    tex.interpolation = "Linear"
    em = nt.nodes.new("ShaderNodeEmission")
    nt.links.new(tex.outputs["Color"], em.inputs["Color"])
    em.inputs["Strength"].default_value = 1.0 - LIT
    dif = nt.nodes.new("ShaderNodeBsdfDiffuse")
    # the lit share: scaled so that the usual light of the scene gives back the drawing's own brightness
    # (set per time of day in apply_look); brighter where the key light falls, lamps add on top
    sc = nt.nodes.new("ShaderNodeVectorMath")
    sc.operation = "SCALE"
    nt.links.new(tex.outputs["Color"], sc.inputs[0])
    nt.links.new(sc.outputs[0], dif.inputs["Color"])
    SCALES.append(sc)
    add = nt.nodes.new("ShaderNodeAddShader")
    nt.links.new(em.outputs[0], add.inputs[0])
    nt.links.new(dif.outputs[0], add.inputs[1])
    if alpha:
        tr = nt.nodes.new("ShaderNodeBsdfTransparent")
        mix = nt.nodes.new("ShaderNodeMixShader")
        nt.links.new(tex.outputs["Alpha"], mix.inputs["Fac"])
        nt.links.new(tr.outputs[0], mix.inputs[1])
        nt.links.new(add.outputs[0], mix.inputs[2])
        nt.links.new(mix.outputs[0], out.inputs["Surface"])
        for attr, val in (("surface_render_method", "BLENDED"), ("blend_method", "BLEND")):
            try:
                setattr(m, attr, val)
            except Exception:
                pass
        for attr, val in (("use_transparent_shadow", True), ("shadow_method", "HASHED")):
            try:
                setattr(m, attr, val)
            except Exception:
                pass
    else:
        nt.links.new(add.outputs[0], out.inputs["Surface"])
    return m


def grid(name, nu, nv, mat):
    """a (nu+1) × (nv+1) grid; vertex positions are set per frame"""
    verts, faces, uvs = [], [], []
    for j in range(nv + 1):
        for i in range(nu + 1):
            verts.append((0.0, 0.0, 0.0))
    for j in range(nv):
        for i in range(nu):
            a = j * (nu + 1) + i
            faces.append((a, a + 1, a + nu + 2, a + nu + 1))
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.uv_layers.new(name="uv")
    ob = bpy.data.objects.new(name, me)
    ob.data.materials.append(mat)
    scene.collection.objects.link(ob)
    return ob


EXT = 0.14                                  # the cards reach this far past the frame (moving camera)
NU, NV = 16, 96
US = [-0.5 - EXT + (1 + 2 * EXT) * i / NU for i in range(NU + 1)]
VS = [-0.5 - EXT + (1 + 2 * EXT) * j / NV for j in range(NV + 1)]
bg_img, ch_img = image("bg"), image("ch")
bg_ob = grid("place", NU, NV, material("place", bg_img, False))
ch_ob = grid("characters", 2, 2, material("characters", ch_img, True))
CU = [-0.5 - EXT, 0.0, 0.5 + EXT]


def set_uv(ob, us, vs):
    uv = ob.data.uv_layers["uv"].data
    nu = len(us) - 1
    for poly in ob.data.polygons:
        for li in poly.loop_indices:
            vi = ob.data.loops[li].vertex_index
            i, j = vi % (nu + 1), vi // (nu + 1)
            uv[li].uv = (us[i] + 0.5, 0.5 - vs[j])


set_uv(bg_ob, US, VS)
set_uv(ch_ob, CU, CU)


def point(u, v, depth):
    """the 3D point seen at screen position (u, v) (−0.5..0.5, v downwards) at this depth from the original camera"""
    return (u * W1 * depth, depth, -v * H1 * depth)


# ------------------------------------------------------------------------------------------------ world + lights
world = bpy.data.worlds.new("world")
scene.world = world
world.use_nodes = True
wn = world.node_tree
for n in list(wn.nodes):
    wn.nodes.remove(n)
wout = wn.nodes.new("ShaderNodeOutputWorld")
wbg = wn.nodes.new("ShaderNodeBackground")
wn.links.new(wbg.outputs[0], wout.inputs["Surface"])
vol = wn.nodes.new("ShaderNodeVolumePrincipled")
wn.links.new(vol.outputs[0], wout.inputs["Volume"])

# per time of day: key light colour / strength / direction, ambient, haze colour / density
LOOKS = {
    "day":     dict(key=(1.0, 0.96, 0.88), ks=2.2, amb=(0.75, 0.82, 0.95), haze=(0.82, 0.88, 0.96), dens=0.006, elev=50, az=-35),
    "evening": dict(key=(1.0, 0.68, 0.38), ks=2.0, amb=(0.7, 0.6, 0.62), haze=(0.95, 0.75, 0.6), dens=0.008, elev=14, az=-60),
    "night":   dict(key=(0.62, 0.74, 1.0), ks=1.2, amb=(0.32, 0.38, 0.55), haze=(0.45, 0.55, 0.75), dens=0.010, elev=40, az=30),
    "spooky":  dict(key=(0.58, 0.8, 0.82), ks=1.0, amb=(0.28, 0.36, 0.42), haze=(0.4, 0.55, 0.55), dens=0.016, elev=35, az=40),
}
sun_data = bpy.data.lights.new("key", "SUN")
sun = bpy.data.objects.new("key", sun_data)
scene.collection.objects.link(sun)
try:
    sun_data.angle = math.radians(8)
except Exception:
    pass
LAMP_N = 8
lamps = []
for i in range(LAMP_N):
    ld = bpy.data.lights.new("lamp%d" % i, "POINT")
    lo = bpy.data.objects.new("lamp%d" % i, ld)
    scene.collection.objects.link(lo)
    lamps.append(lo)


def apply_look(time, interior):
    L = LOOKS.get(time, LOOKS["day"])
    sun_data.color = L["key"]
    # the lit share of the materials is (0.45 * LIGHT); ambient + key together give about the drawing's brightness
    sun_data.energy = L["ks"] * (0.5 if interior else 1.0)
    el, az = math.radians(L["elev"]), math.radians(L["az"])
    # light coming from above / the side, from behind the camera towards the set (+Y)
    d = (math.sin(az) * math.cos(el), math.cos(az) * math.cos(el), -math.sin(el))
    sun.rotation_euler = (0, 0, 0)
    sun.rotation_mode = "QUATERNION"
    import mathutils
    sun.rotation_quaternion = mathutils.Vector(d).to_track_quat("-Z", "Y")
    amb = 0.55 if interior else 0.65
    wbg.inputs["Color"].default_value = (*L["amb"], 1)
    wbg.inputs["Strength"].default_value = amb
    # the light a card facing the camera usually gets: ambient + the key light at its angle
    ref = amb * sum(L["amb"]) / 3 + sun_data.energy * max(0.2, math.cos(el) * math.cos(az))
    for sc in SCALES:
        sc.inputs["Scale"].default_value = LIT / max(0.05, ref)
    dens = L["dens"] * (0.6 if interior else 1.0) * (HAZE * 1.4)
    vol.inputs["Density"].default_value = dens
    vol.inputs["Color"].default_value = (*L["haze"], 1)
    try:
        vol.inputs["Anisotropy"].default_value = 0.35
    except Exception:
        pass
    return L


# ------------------------------------------------------------------------------------------------ per frame
def scene_of(t):
    for i, s in enumerate(SCENES):
        if s["start"] - 1e-6 <= t < s["end"]:
            return i, s
    return (len(SCENES) - 1, SCENES[-1]) if SCENES else (0, {"start": 0, "end": 1e9, "time": "day"})


def smooth(u):
    u = min(1.0, max(0.0, u))
    return u * u * (3 - 2 * u)


def camera_at(si, s, t, yc):
    """a slow move per scene (relative to the characters' depth, so close-ups and wide shots move alike)"""
    kind = MOVE
    if kind == "auto":
        kind = ("push", "drift", "rise", "drift_l")[si % 4]
    dur = max(0.5, s["end"] - s["start"])
    u = smooth((t - s["start"]) / dur) - 0.5          # −0.5 … 0.5 over the scene
    a = STRENGTH * yc
    if kind == "push":
        return (0, 0.16 * a * (u + 0.5), 0)
    if kind == "drift":
        return (0.10 * a * u, 0.03 * a * (u + 0.5), 0)
    if kind == "drift_l":
        return (-0.10 * a * u, 0.03 * a * (u + 0.5), 0)
    if kind == "rise":
        return (0, 0.05 * a * (u + 0.5), 0.06 * a * u)
    return (0, 0, 0)


last = None
cur_look = None
first, to = int(J.get("from", 1)), int(J.get("to", J["totalFrames"]))
for f in range(first, to + 1):
    t = (f - 1) / FPS
    bgf, chf = os.path.join(FR, "bg_%05d.jpg" % f), os.path.join(FR, "ch_%05d.png" % f)
    dpf = os.path.join(FR, "dp_%05d.json" % f)
    if os.path.exists(dpf):
        with open(dpf, encoding="utf-8") as fh:
            last = json.load(fh)
    dp = last or {"floor": 0.1, "feet": 0.9, "interior": False, "time": "day", "lights": []}
    interior = bool(dp.get("interior"))
    si, sc = scene_of(t)
    time = dp.get("time") or sc.get("time") or "day"
    if cur_look != (time, interior):
        L = apply_look(time, interior)
        cur_look = (time, interior)
    # depths (metres): far = sky / back wall, near = the bottom of the frame
    zf, zn = (16.0, 3.2) if interior else (45.0, 4.0)
    vh = float(dp.get("floor", 0.1)) - 0.5           # floor line, relative to the middle
    feet = dp.get("feet")
    # Things standing on the floor line (huts, trees, a room's furniture) reach a little below it in the drawing: the
    # fold is put under them, so each stays whole on the far card instead of being torn in two by a moving camera.
    # Below the fold the ground comes towards the camera smoothly (nearness grows with a soft start - no crease).
    fold = vh + 0.06 + 0.12 * max(0.0, 0.5 - vh)
    span = 0.5 - fold

    def ground(v):
        if span <= 0.02 or v <= fold:
            return zf
        u = min(1.0, (v - fold) / span)
        u = u * u * (3 - 2 * u) * 0.35 + u * 0.65   # soft start, then the ground plane's steady approach
        disp = 1.0 / zf + (1.0 / zn - 1.0 / zf) * u
        return max(zn * 0.6, 1.0 / disp)
    # the characters stand where their feet are (feet below the frame - a close-up: just in front of the frame's ground)
    if feet is None:
        yc = zn * 1.6
    elif feet - 0.5 >= 0.5:
        yc = zn * 1.15
    else:
        yc = ground(feet - 0.5)
    yc = max(zn * 0.9, min(yc, zf * 0.6))
    # place card: never in front of the characters
    co = []
    for v in VS:
        d = max(ground(v), yc * 1.03)
        for u in US:
            co.extend(point(u, v, d))
    bg_ob.data.vertices.foreach_set("co", co)
    bg_ob.data.update()
    co = []
    for v in CU:
        for u in CU:
            co.extend(point(u, v, yc))
    ch_ob.data.vertices.foreach_set("co", co)
    ch_ob.data.update()
    # this frame's drawings
    for img, path in ((bg_img, bgf), (ch_img, chf)):
        if os.path.exists(path):
            img.filepath = path
            img.reload()
    # the painted lamps / fires as lights, a little in front of the place so they also reach the characters
    lts = dp.get("lights") or [] if LAMPS else []
    for i, lo in enumerate(lamps):
        if i < len(lts):
            lx, ly, col, rad = lts[i]
            u, v = lx - 0.5, ly - 0.5
            d = max(ground(v + 0.05), yc * 1.03) * 0.9
            lo.location = point(u, v, d)
            lo.data.color = tuple(c / 255.0 for c in col)
            lo.data.energy = (60 + 900 * min(1.0, rad)) * (0.4 + 0.8 * LIGHT) * (d / 10.0) ** 2 * 0.25
            try:
                lo.data.shadow_soft_size = 0.3
            except Exception:
                pass
            lo.hide_render = False
        else:
            lo.hide_render = True
    # camera
    cam.location = camera_at(si, sc, t, yc)
    cam_data.dof.focus_distance = max(0.1, yc - cam.location[1])
    out = os.path.join(OUT, "frame_%05d.png" % f)
    scene.render.filepath = out
    bpy.ops.render.render(write_still=True)
    print("Saved: '%s'" % out, flush=True)
log("done %d frames" % (to - first + 1))

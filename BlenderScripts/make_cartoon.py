"""
Animated Video Studio - Blender cartoon generator (version 2).

The website runs this automatically:
    blender -b --factory-startup --python-exit-code 1 -P make_cartoon.py -- plan.json EEVEE|CYCLES

Everything is built from simple shapes (no downloads, no paid assets):
  * named characters from the character library: people in Indian clothes (kurta, dhoti, saree,
    royal robes...), animals (dog, cow, tiger, elephant, monkey, jackal...) and birds (crow, parrot,
    peacock...). The same character always looks the same in every video.
  * several characters per scene, each with its own movement (walk, run, fight, dance, sit...)
  * the speaking character's mouth follows the lip-sync; the others look at the speaker
  * objects (trees, huts, palace, temple, mountains, river, boat, well...) and backgrounds
  * a cel-shaded cartoon look with ink outlines (works in EEVEE and Cycles)

Tested with Blender 4.5 LTS; written to also work with 4.2 and 5.x.
"""
import array
import json
import math
import os
import random
import sys
import wave

import bmesh
import bpy
from mathutils import Vector

# ============================================================================ plan
ARGV = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
if not ARGV:
    raise SystemExit("Usage: blender -b -P make_cartoon.py -- plan.json [EEVEE|CYCLES]")
with open(ARGV[0], encoding="utf-8-sig") as fh:
    P = json.load(fh)
ENGINE = (ARGV[1] if len(ARGV) > 1 else "EEVEE").upper()

FPS = int(P["fps"])
TOTAL = int(P["totalFrames"])
W, H = int(P["width"]), int(P["height"])
SCENES = P["scenes"]
CHARS = P.get("characters", {})
SFX = []   # cartoon sound effects at the exact moments of the movements: (seconds, kind) -> sfx.json for the website


def sfx(t, kind):
    if 0 <= t < TOTAL / FPS:
        SFX.append({"t": round(float(t), 3), "kind": kind})
PREVIEW = P.get("mode") == "preview"
DURATION = TOTAL / FPS
# Cartoon type:
#   toon      - 2D TV cartoon: flat colours, 2 tones, ink outlines
#   comic     - comic / anime: 3 hard tones, bold outlines, brighter colours
#   storybook - soft pastel picture-book look, thin brown lines
#   soft3d    - 3D animated movie look: real lights, soft shadows, smooth shading
#   clay      - clay animation: matte, slightly bumpy, warm light
STYLE = (P.get("style") or "toon").lower()
if STYLE not in ("toon", "comic", "storybook", "soft3d", "clay"):
    STYLE = "toon"
PBR = STYLE in ("soft3d", "clay")
INK_SCALE = {"toon": 1.0, "comic": 1.75, "storybook": 0.65}.get(STYLE, 0.0)
SEG_K = 1.5 if PBR else 1.0
random.seed(7)


def log(msg):
    print("CARTOON: " + msg, flush=True)


def fr(t):
    """seconds -> frame number (frames start at 1)"""
    return max(1, min(TOTAL, int(round(t * FPS)) + 1))


def fr_end(t):
    """last frame of a segment that ends at t (the next segment starts on fr(t))"""
    f = fr(t)
    return f if f >= TOTAL else max(1, f - 1)


def set_interp(kind):
    try:
        bpy.context.preferences.edit.keyframe_new_interpolation_type = kind
    except Exception:
        pass


def clamp(v, a, b):
    return max(a, min(b, v))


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

# ============================================================================ colours + materials
def srgb_to_linear(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def hex_rgb(h, fallback=(0.56, 0.79, 0.90)):
    if isinstance(h, (tuple, list)):
        return tuple(h)
    try:
        h = str(h).strip().lstrip("#")
        if len(h) != 6:
            return fallback
        return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
    except Exception:
        return fallback


def shade(rgb, k):
    return tuple(clamp(c * k, 0.0, 1.0) for c in rgb)


LIGHT_DIR = Vector((-0.45, -0.75, 0.85)).normalized()
_TOON = {"group": None, "tint": None}
_MATS = {}


def _sock(node, ident, outputs=False):
    for s in (node.outputs if outputs else node.inputs):
        if s.identifier == ident:
            return s
    return None


def _mix_multiply(nt):
    """(a, b, result) sockets of a 'multiply colours' node (new Mix node, old MixRGB as fallback)"""
    try:
        n = nt.nodes.new("ShaderNodeMix")
        n.data_type = "RGBA"
        n.blend_type = "MULTIPLY"
        n.inputs[0].default_value = 1.0
        a, b, r = _sock(n, "A_Color"), _sock(n, "B_Color"), _sock(n, "Result_Color", True)
        if a and b and r:
            return a, b, r
        nt.nodes.remove(n)
    except Exception:
        pass
    n = nt.nodes.new("ShaderNodeMixRGB")
    n.blend_type = "MULTIPLY"
    n.inputs[0].default_value = 1.0
    return n.inputs[1], n.inputs[2], n.outputs[0]


def toon_group():
    """Cel shading without lights: normal . light direction -> 2 flat tones, times a scene tint (night etc.)"""
    if _TOON["group"]:
        return _TOON["group"]
    ng = bpy.data.node_groups.new("ToonShade", "ShaderNodeTree")
    try:
        ng.interface.new_socket(name="Color", in_out="INPUT", socket_type="NodeSocketColor")
        ng.interface.new_socket(name="Shade", in_out="OUTPUT", socket_type="NodeSocketColor")
    except AttributeError:
        ng.inputs.new("NodeSocketColor", "Color")
        ng.outputs.new("NodeSocketColor", "Shade")
    gi = ng.nodes.new("NodeGroupInput")
    go = ng.nodes.new("NodeGroupOutput")
    geo = ng.nodes.new("ShaderNodeNewGeometry")
    dot = ng.nodes.new("ShaderNodeVectorMath")
    dot.operation = "DOT_PRODUCT"
    dot.inputs[1].default_value = LIGHT_DIR
    ramp = ng.nodes.new("ShaderNodeValToRGB")
    cr = ramp.color_ramp
    cr.interpolation = "CONSTANT"
    cr.elements[0].position = 0.0
    cr.elements[0].color = (0.50, 0.47, 0.62, 1.0)
    cr.elements[1].position = 0.10
    cr.elements[1].color = (1.0, 1.0, 1.0, 1.0)
    if STYLE == "comic":
        cr.elements[0].color = (0.30, 0.27, 0.45, 1.0)
        mid = cr.elements.new(0.0)
        mid.position, mid.color = 0.06, (0.72, 0.70, 0.84, 1.0)
        cr.elements[2].position = 0.42
    elif STYLE == "storybook":
        cr.interpolation = "EASE"
        cr.elements[0].color = (0.70, 0.66, 0.74, 1.0)
        cr.elements[1].position = 0.55
    tint = ng.nodes.new("ShaderNodeRGB")
    tint.name = "Tint"
    tint.outputs[0].default_value = (1.0, 1.0, 1.0, 1.0)
    a1, b1, o1 = _mix_multiply(ng)
    a2, b2, o2 = _mix_multiply(ng)
    L = ng.links.new
    L(geo.outputs["Normal"], dot.inputs[0])
    L(dot.outputs["Value"], ramp.inputs["Fac"])
    L(gi.outputs[0], a1)
    L(ramp.outputs["Color"], b1)
    L(o1, a2)
    L(tint.outputs[0], b2)
    L(o2, go.inputs[0])
    _TOON["group"], _TOON["tint"] = ng, tint
    return ng


def _new_material(name):
    m = bpy.data.materials.new(name)
    try:
        m.use_nodes = True
    except Exception:
        pass
    nt = m.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    return m, nt


def mat(rgb, emit=False, strength=1.0, flat=False, skin=False, gloss=None):
    """toon material (default), flat colour (flat=True) or glowing (emit=True).
    skin=True: in the 3D movie look the light glows a little through it (subsurface), like animated-film skin.
    gloss: roughness override (eyes, shoes, hair shine)"""
    rgb = hex_rgb(rgb)
    key = (tuple(round(c, 3) for c in rgb), emit, strength, flat, skin, gloss)
    if key in _MATS:
        return _MATS[key]
    if STYLE == "comic" and not emit:      # punchier colours
        g = sum(rgb) / 3
        rgb = tuple(clamp(g + (c - g) * 1.25, 0, 1) for c in rgb)
    elif STYLE == "storybook" and not emit:  # pastel
        rgb = tuple(c * 0.82 + 0.18 * 0.97 for c in rgb)
    lin = [srgb_to_linear(c) for c in rgb] + [1.0]
    m, nt = _new_material("Mat%d" % len(_MATS))
    m.diffuse_color = lin
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    if PBR and not emit and not flat:
        # real light + soft shadows: Principled BSDF
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.inputs["Base Color"].default_value = lin
        bsdf.inputs["Roughness"].default_value = 0.88 if STYLE == "clay" else 0.42
        for name, val in (("Specular IOR Level", 0.25 if STYLE == "clay" else 0.45), ("Specular", 0.3)):
            if name in bsdf.inputs:
                bsdf.inputs[name].default_value = val
        if STYLE == "soft3d":
            for name, val in (("Sheen Weight", 0.15), ("Coat Weight", 0.05)):
                if name in bsdf.inputs:
                    bsdf.inputs[name].default_value = val
            if skin:
                for name, val in (("Subsurface Weight", 0.22), ("Subsurface Scale", 0.04), ("Roughness", 0.5),
                                  ("Sheen Weight", 0.0), ("Coat Weight", 0.0)):
                    if name in bsdf.inputs:
                        bsdf.inputs[name].default_value = val
                if "Subsurface Radius" in bsdf.inputs:
                    bsdf.inputs["Subsurface Radius"].default_value = (1.0, 0.35, 0.2)
        if gloss is not None:
            bsdf.inputs["Roughness"].default_value = gloss
        if STYLE == "clay":  # thumb-print bumps
            tex = nt.nodes.new("ShaderNodeTexNoise")
            tex.inputs["Scale"].default_value = 28.0
            bump = nt.nodes.new("ShaderNodeBump")
            bump.inputs["Strength"].default_value = 0.12
            nt.links.new(tex.outputs["Fac"], bump.inputs["Height"])
            nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
        nt.links.new(bsdf.outputs[0], out.inputs["Surface"])
        _MATS[key] = m
        return m
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Strength"].default_value = strength
    if emit or flat:
        em.inputs["Color"].default_value = lin
    else:
        g = nt.nodes.new("ShaderNodeGroup")
        g.node_tree = toon_group()
        g.inputs[0].default_value = lin
        nt.links.new(g.outputs[0], em.inputs["Color"])
    nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
    _MATS[key] = m
    return m


def _see_through(m, blended):
    for attr, val in (("surface_render_method", "BLENDED" if blended else "DITHERED"),
                      ("blend_method", "BLEND" if blended else "HASHED"), ("shadow_method", "NONE")):
        try:
            setattr(m, attr, val)
        except Exception:
            pass


_OUTLINE = {}


def outline_mat():
    """Ink for the inverted-hull outlines: the shell's faces that point away from the camera are hidden."""
    if "m" in _OUTLINE:
        return _OUTLINE["m"]
    m, nt = _new_material("Ink")
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    mix = nt.nodes.new("ShaderNodeMixShader")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (0.20, 0.09, 0.04, 1.0) if STYLE == "storybook" else (0.035, 0.022, 0.018, 1.0)
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    nt.links.new(geo.outputs["Backfacing"], mix.inputs[0])
    nt.links.new(em.outputs[0], mix.inputs[1])
    nt.links.new(tr.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])
    m.diffuse_color = (0.03, 0.02, 0.02, 1)
    try:
        m.use_backface_culling = True
    except Exception:
        pass
    _see_through(m, False)
    _OUTLINE["m"] = m
    return m


def shadow_mat():
    if "s" in _OUTLINE:
        return _OUTLINE["s"]
    m, nt = _new_material("BlobShadow")
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    mix = nt.nodes.new("ShaderNodeMixShader")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (0.0, 0.0, 0.0, 1.0)
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    mix.inputs[0].default_value = 0.72
    nt.links.new(em.outputs[0], mix.inputs[1])
    nt.links.new(tr.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])
    _see_through(m, True)
    _OUTLINE["s"] = m
    return m


def image_material(path):
    img = bpy.data.images.load(path)
    m, nt = _new_material("BackgroundImage")
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = img
    nt.links.new(tex.outputs["Color"], em.inputs["Color"])
    nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
    return m, img


# ============================================================================ shapes
# Meshes are built at their real size (no object scale), so the outline width is the same everywhere.
GROUP = []        # objects of the character / background currently being built
INK = []          # (object, outline width in world units)
CUR = {"ink": 0.0}


def _finish_mesh(bm, name, smooth):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    if smooth:
        for poly in me.polygons:
            poly.use_smooth = True
    return me


def _obj(name, me, parent, loc, rot, material, ink):
    ob = bpy.data.objects.new(name, me)
    COLL.objects.link(ob)
    ob.parent = parent
    ob.location = loc
    ob.rotation_euler = rot
    if material is not None:
        me.materials.append(material)
    GROUP.append(ob)
    w = CUR["ink"] if ink is None else ink
    if w > 0:
        INK.append((ob, w))
    return ob


def sphere(name, parent, loc, r, scale=(1, 1, 1), material=None, seg=24, rot=(0, 0, 0), ink=None):
    bm = bmesh.new()
    seg = int(seg * SEG_K)
    bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=max(4, seg // 2), radius=1.0)
    bmesh.ops.scale(bm, vec=(r * scale[0], r * scale[1], r * scale[2]), verts=bm.verts)
    return _obj(name, _finish_mesh(bm, name, True), parent, loc, rot, material, ink)


def ellipsoid(name, parent, loc, dims, material=None, seg=24, rot=(0, 0, 0), ink=None):
    return sphere(name, parent, loc, 1.0, dims, material, seg, rot, ink)


def cone(name, parent, loc, r1, r2, depth, material=None, rot=(0, 0, 0), seg=24, ink=None, smooth=True):
    """r1 = bottom radius, r2 = top radius"""
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=seg, radius1=max(r1, 0.0001),
                          radius2=max(r2, 0.0), depth=depth)
    return _obj(name, _finish_mesh(bm, name, smooth), parent, loc, rot, material, ink)


def cylinder(name, parent, loc, r, depth, rot=(0, 0, 0), material=None, seg=20, ink=None):
    return cone(name, parent, loc, r, r, depth, material, rot, seg, ink)


def box(name, parent, loc, dims, material=None, rot=(0, 0, 0), ink=None):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=dims, verts=bm.verts)
    return _obj(name, _finish_mesh(bm, name, False), parent, loc, rot, material, ink)


def plane(name, parent, loc, sx, sy, material=None, rot=(0, 0, 0)):
    bm = bmesh.new()
    vs = [bm.verts.new((x * sx / 2, y * sy / 2, 0)) for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    bm.faces.new(vs)
    return _obj(name, _finish_mesh(bm, name, False), parent, loc, rot, material, 0)


def torus(name, parent, loc, major, minor, rot=(0, 0, 0), material=None, ink=None, seg=28):
    bm = bmesh.new()
    n = 8
    rings = []
    for i in range(seg):
        a = 2 * math.pi * i / seg
        ring = []
        for j in range(n):
            b = 2 * math.pi * j / n
            rr = major + minor * math.cos(b)
            ring.append(bm.verts.new((rr * math.cos(a), rr * math.sin(a), minor * math.sin(b))))
        rings.append(ring)
    for i in range(seg):
        for j in range(n):
            bm.faces.new((rings[i][j], rings[(i + 1) % seg][j], rings[(i + 1) % seg][(j + 1) % n], rings[i][(j + 1) % n]))
    return _obj(name, _finish_mesh(bm, name, True), parent, loc, rot, material, ink)


def limb(name, parent, p0, p1, r0, r1, material=None, seg=12, ink=None):
    """a tapered rod from point p0 (radius r0) to point p1 (radius r1), in the parent's space"""
    a, b = Vector(p0), Vector(p1)
    d = b - a
    rot = d.to_track_quat("Z", "Y").to_euler()
    return cone(name, parent, tuple((a + b) / 2), r0, r1, max(d.length, 1e-4), material, rot=tuple(rot), seg=seg, ink=ink)


def tube(name, parent, pts, rads, material=None, seg=16, ink=None):
    """one smooth tube swept along the points pts (radius rads[i] at each point), closed at both ends -
    curved necks, horns ... (one mesh, so the outline runs round it without lines across)"""
    pts = [Vector(p) for p in pts]
    seg = int(seg * SEG_K)
    bm = bmesh.new()
    rings = []
    prev_side = None
    for i, p in enumerate(pts):
        t = (pts[min(i + 1, len(pts) - 1)] - pts[max(i - 1, 0)]).normalized()
        ref = prev_side if prev_side is not None else (Vector((0, 1, 0)) if abs(t.y) < 0.9 else Vector((1, 0, 0)))
        side = (ref - t * ref.dot(t)).normalized()
        prev_side = side
        up = t.cross(side)
        r = rads[i]
        rings.append([bm.verts.new(p + (side * math.cos(2 * math.pi * k / seg) + up * math.sin(2 * math.pi * k / seg)) * r)
                      for k in range(seg)])
    for a, b in zip(rings, rings[1:]):
        for k in range(seg):
            bm.faces.new((a[k], a[(k + 1) % seg], b[(k + 1) % seg], b[k]))
    bm.faces.new(list(reversed(rings[0])))
    bm.faces.new(rings[-1])
    return _obj(name, _finish_mesh(bm, name, True), parent, (0, 0, 0), (0, 0, 0), material, ink)


def hull(name, parent, loc, length, width, depth, material=None, ink=None, sheer=0.18):
    """a boat hull along x (bow at +x): U-shaped sections, pointed bow, rounded stern, flat deck at z = 0"""
    bm = bmesh.new()
    n, m = 16, 8
    secs = []
    for i in range(n + 1):
        u = -1.0 + 2.0 * i / n
        w = width * max(0.03, (1 - u * u) ** 0.55 if u > 0 else (1 - u ** 6) ** 0.5)
        d = depth * max(0.25, (1 - abs(u) ** 3) ** 0.5)
        zt = sheer * u * u
        ring = []
        for j in range(m + 1):
            ang = math.pi * j / m - math.pi / 2
            ring.append(bm.verts.new((u * length / 2, w * math.sin(ang), zt - d * math.cos(ang))))
        secs.append(ring)
    for i in range(n):
        a, b = secs[i], secs[i + 1]
        for j in range(m):
            bm.faces.new((a[j], b[j], b[j + 1], a[j + 1]))
        bm.faces.new((a[m], b[m], b[0], a[0]))   # deck
    bm.faces.new(list(reversed(secs[0])))
    bm.faces.new(secs[n])
    return _obj(name, _finish_mesh(bm, name, False), parent, loc, (0, 0, 0), material, ink)


def shell(name, parent, loc, dims, z0, z1, material=None, seg=28, rings=6, ink=None):
    """the open band of an ellipsoid surface between heights z0..z1 (a cloth tied round a head ...)"""
    rx, ry, rz = dims
    seg = int(seg * SEG_K)
    bm = bmesh.new()
    rows = []
    for k in range(rings + 1):
        z = z0 + (z1 - z0) * k / rings
        f = math.sqrt(max(0.0, 1 - (z / rz) ** 2))
        rows.append([bm.verts.new((rx * f * math.cos(2 * math.pi * i / seg), ry * f * math.sin(2 * math.pi * i / seg), z))
                     for i in range(seg)])
    for k in range(rings):
        for i in range(seg):
            bm.faces.new((rows[k][i], rows[k][(i + 1) % seg], rows[k + 1][(i + 1) % seg], rows[k + 1][i]))
    return _obj(name, _finish_mesh(bm, name, True), parent, loc, (0, 0, 0), material, ink)


def lathe(name, parent, prof, material=None, seg=32, ink=None, cap_top=True, cap_bot=True):
    """a smooth round body built from rings: prof = [(z, rx, ry, y_offset), ...] from the bottom up (elliptical rings,
    so a torso can be flatter front-to-back). One mesh: no seams between chest, waist and hips."""
    seg = int(seg * SEG_K)
    bm = bmesh.new()
    rings = []
    for z, rx, ry, yo in prof:
        if rx < 1e-4:
            rings.append([bm.verts.new((0.0, yo, z))])
        else:
            rings.append([bm.verts.new((rx * math.cos(2 * math.pi * k / seg), yo + ry * math.sin(2 * math.pi * k / seg), z))
                          for k in range(seg)])
    for a, b in zip(rings, rings[1:]):
        if len(a) == 1 and len(b) == 1:
            continue
        if len(a) == 1:
            for k in range(seg):
                bm.faces.new((a[0], b[(k + 1) % seg], b[k]))
        elif len(b) == 1:
            for k in range(seg):
                bm.faces.new((a[k], a[(k + 1) % seg], b[0]))
        else:
            for k in range(seg):
                bm.faces.new((a[k], a[(k + 1) % seg], b[(k + 1) % seg], b[k]))
    if cap_bot and len(rings[0]) > 1:
        bm.faces.new(list(reversed(rings[0])))
    if cap_top and len(rings[-1]) > 1:
        bm.faces.new(rings[-1])
    return _obj(name, _finish_mesh(bm, name, True), parent, (0, 0, 0), (0, 0, 0), material, ink)


def _solidify(ob, thick):
    try:
        mo = ob.modifiers.new("Thick", "SOLIDIFY")
        mo.thickness = thick
        mo.offset = 0.0
        mo.use_even_offset = True
    except Exception:
        pass
    return ob


def hair_cap(name, parent, center, r, front_z, side_z, back_z, material, seg=40, rows=14, thick=0.03, scale=(1, 1, 1),
             parting=0.0):
    """sculpted cartoon hair: a shell over the skull that ends at a hairline - high on the forehead, over the ears at
    the sides, low at the nape (instead of a ball put on top of the head). `parting` dips the front edge in the middle."""
    cx, cy, cz = center
    seg = int(seg * SEG_K)
    bm = bmesh.new()
    top = bm.verts.new((cx, cy, cz + r * scale[2]))
    grid = []
    for k in range(seg):
        a = 2 * math.pi * k / seg              # 0 = front (-y)
        ca = math.cos(a)
        h = side_z + (front_z - side_z) * max(0.0, ca) ** 1.4 + (back_z - side_z) * max(0.0, -ca) ** 1.4
        if parting:
            h -= parting * math.exp(-(math.sin(a) / 0.18) ** 2) * max(0.0, ca)
        phi_max = math.acos(clamp((h - cz) / (r * scale[2]), -0.98, 0.98))
        col = []
        for j in range(1, rows + 1):
            phi = phi_max * j / rows
            x = r * scale[0] * math.sin(phi) * math.sin(a)
            y = -r * scale[1] * math.sin(phi) * math.cos(a)
            z = r * scale[2] * math.cos(phi)
            col.append(bm.verts.new((cx + x, cy + y, cz + z)))
        grid.append(col)
    for k in range(seg):
        a, b = grid[k], grid[(k + 1) % seg]
        bm.faces.new((top, b[0], a[0]))
        for j in range(rows - 1):
            bm.faces.new((a[j], b[j], b[j + 1], a[j + 1]))
    ob = _obj(name, _finish_mesh(bm, name, True), parent, (0, 0, 0), (0, 0, 0), material, None)
    return _solidify(ob, thick)


def ribbon(name, parent, pts, width, material, axis=(0.0, 0.0), thick=0.018, ink=None, n=6):
    """a flat cloth band along the points (saree pallu, sash ...), lying on the body: its face points away from the
    vertical body axis through `axis` (x, y)"""
    pts = catmull_pts([Vector(p) for p in pts], n)
    bm = bmesh.new()
    left, right = [], []
    for i, p in enumerate(pts):
        t = (pts[min(i + 1, len(pts) - 1)] - pts[max(i - 1, 0)]).normalized()
        o = Vector((p.x - axis[0], p.y - axis[1], 0.0))
        o = o.normalized() if o.length > 1e-5 else Vector((0, -1, 0))
        side = t.cross(o)
        side = side.normalized() if side.length > 1e-5 else Vector((1, 0, 0))
        w = width if not callable(width) else width(i / max(1, len(pts) - 1))
        left.append(bm.verts.new(p + side * w / 2))
        right.append(bm.verts.new(p - side * w / 2))
    for i in range(len(pts) - 1):
        bm.faces.new((left[i], right[i], right[i + 1], left[i + 1]))
    ob = _obj(name, _finish_mesh(bm, name, True), parent, (0, 0, 0), (0, 0, 0), material, ink)
    return _solidify(ob, thick)


def catmull_pts(pts, n=6):
    """smooth curve through Vector points (open)"""
    if len(pts) < 3:
        return pts
    out = []
    for i in range(len(pts) - 1):
        p0, p1, p2, p3 = pts[max(i - 1, 0)], pts[i], pts[i + 1], pts[min(i + 2, len(pts) - 1)]
        for s in range(n):
            t = s / n
            out.append(0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t * t + (-p0 + 3 * p1 - 3 * p2 + p3) * t ** 3))
    out.append(pts[-1])
    return out


def cartoon_head(name, parent, loc, r, material, seg=40, cheeks=0.045, jaw=0.06):
    """a round cartoon head: big skull, full cheeks and a soft rounded chin (a deformed sphere, one mesh)"""
    bm = bmesh.new()
    seg = int(seg * SEG_K)
    bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=max(8, seg // 2), radius=1.0)
    for v in bm.verts:
        n = v.co.copy()
        front = max(0.0, -n.y)
        # cheeks: the lower front sides puff out
        bulge = cheeks * math.exp(-((n.z + 0.30) / 0.28) ** 2) * front ** 0.6 * min(1.0, abs(n.x) / 0.35)
        # the lower head is a little wider (chubby jaw), the back of the skull a little flatter
        wide = 1.0 + jaw * max(0.0, -n.z) * (1 - abs(n.z)) * 1.6
        x, y, z = n.x * wide, n.y * (0.96 if n.y > 0 else 1.0), n.z
        v.co = Vector((x, y, z)) * r + n * (bulge * r)
    return _obj(name, _finish_mesh(bm, name, True), parent, loc, (0, 0, 0), material, None)


def body_prof(u, p=2.5, chest=0.0, rump=0.0, waist=0.0, front=0.0):
    """thickness (0..1) of a cartoon animal body at u = -1 (tail end) .. +1 (chest end): plumper than an ellipsoid
    (p > 2), a fuller chest, a round rump and a slight waist between them"""
    k = max(0.0, 1 - abs(u) ** p) ** (1 / p)
    k *= 1 + chest * math.exp(-((u - 0.45) / 0.3) ** 2) + rump * math.exp(-((u + 0.55) / 0.3) ** 2)
    k *= 1 - waist * math.exp(-((u + 0.05) / 0.25) ** 2)
    return k * (1 + front * u)


def loft_x(name, parent, loc, dims, prof, material=None, seg=28, rings=26, rot=(0, 0, 0), ink=None):
    """one smooth body lying along x (rings of elliptical sections, a point at each end): prof(u) = section scale for
    u = -1..1 - an animal's or a bird's body without the stiff look of a plain ellipsoid"""
    rx, ry, rz = dims
    seg = int(seg * SEG_K)
    bm = bmesh.new()
    rows = []
    for i in range(rings + 1):
        u = -math.cos(math.pi * i / rings)
        k = prof(u) if 0 < i < rings else 0.0
        if k < 1e-4:
            rows.append([bm.verts.new((u * rx, 0.0, 0.0))])
        else:
            rows.append([bm.verts.new((u * rx, ry * k * math.cos(2 * math.pi * j / seg), rz * k * math.sin(2 * math.pi * j / seg)))
                         for j in range(seg)])
    for a, b in zip(rows, rows[1:]):
        if len(a) == 1 and len(b) > 1:
            for j in range(seg):
                bm.faces.new((a[0], b[j], b[(j + 1) % seg]))
        elif len(b) == 1 and len(a) > 1:
            for j in range(seg):
                bm.faces.new((a[(j + 1) % seg], a[j], b[0]))
        elif len(a) > 1:
            for j in range(seg):
                bm.faces.new((a[j], b[j], b[(j + 1) % seg], a[(j + 1) % seg]))
    return _obj(name, _finish_mesh(bm, name, True), parent, loc, rot, material, ink)


def cartoon_eyes(cid, parent, centers, er, depth, m_white, m_iris, m_pupil, m_shine, side_view=False):
    """big cartoon animal eyes: a glossy white, a coloured iris, a pupil and two glowing shine dots.
    centers: {"L": (x, y, z), "R": ...} of the eye whites (dims er x depth x er*1.15) in the parent (eye rig) space.
    side_view: the eye looks sideways (-y for L, +y for R, a bird's head in profile) instead of at the camera."""
    for side, (x, y, z) in centers.items():
        sgn = -1.0 if (not side_view or side == "L") else 1.0
        ellipsoid(f"{cid}_eye_{side}", parent, (x, y, z), (er, depth, er * 1.15), m_white, 20, ink=0.007)
        fy = y + sgn * depth          # the front of the white
        ellipsoid(f"{cid}_pupil_iris_{side}", parent, (x, fy - sgn * depth * 0.32, z - er * 0.06),
                  (er * 0.66, depth * 0.40, er * 0.76), m_iris, 18, ink=0)
        ellipsoid(f"{cid}_pupil_{side}", parent, (x, fy - sgn * depth * 0.12, z - er * 0.06),
                  (er * 0.36, depth * 0.26, er * 0.42), m_pupil, 14, ink=0)
        sphere(f"{cid}_shine_{side}", parent, (x - er * 0.26, fy + sgn * depth * 0.04, z + er * 0.30), er * 0.17,
               material=m_shine, seg=10, ink=0)
        sphere(f"{cid}_shine_b_{side}", parent, (x + er * 0.24, fy + sgn * depth * 0.02, z - er * 0.30), er * 0.08,
               material=m_shine, seg=8, ink=0)


def eye_mats(iris_hex):
    iris = hex_rgb(iris_hex or "#4a2c16")
    if PBR:
        return mat(WHITE, gloss=0.12), mat(iris, gloss=0.15), mat((0.03, 0.02, 0.02), flat=True), mat(WHITE, emit=True, strength=2.0)
    return mat(WHITE, flat=True), mat(iris, flat=True), mat((0.03, 0.02, 0.02), flat=True), mat(WHITE, emit=True, strength=2.0)


def panels(name, parent, y, rects, material):
    """many flat rectangles (x, z, w, h) facing the camera in one mesh at depth y - windows, markings ..."""
    if not rects:
        return None
    bm = bmesh.new()
    for x, z, w, h in rects:
        vs = [bm.verts.new((x + dx * w / 2, y, z + dz * h / 2)) for dx, dz in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        bm.faces.new(vs)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    return _obj(name, me, parent, (0, 0, 0), (0, 0, 0), material, 0)


def flats(name, parent, z, rects, material):
    """many flat rectangles (x, y, w, d) lying on the ground at height z, in one mesh - road markings, waves ..."""
    if not rects:
        return None
    bm = bmesh.new()
    for x, y, w, d in rects:
        vs = [bm.verts.new((x + dx * w / 2, y + dy * d / 2, z)) for dx, dy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        bm.faces.new(vs)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    return _obj(name, me, parent, (0, 0, 0), (0, 0, 0), material, 0)


def empty(name, parent, loc):
    ob = bpy.data.objects.new(name, None)
    COLL.objects.link(ob)
    ob.parent = parent
    ob.location = loc
    GROUP.append(ob)
    return ob


# ============================================================================ common colours
WHITE = (0.98, 0.98, 0.97)
DARK = (0.09, 0.07, 0.07)
GOLD = (0.98, 0.76, 0.18)
WOOD = (0.52, 0.33, 0.18)
MOUTH_C = (0.42, 0.07, 0.10)
SHOES = (0.30, 0.18, 0.10)


def blob_shadow(name, parent, rx, ry):
    if PBR:  # real shadows from the sun light
        return None
    cylinder(name, parent, (0, 0, 0.012), 1.0, 0.004, material=shadow_mat(), seg=24, ink=0)
    ob = GROUP[-1]
    ob.scale = (rx, ry, 1)
    return ob


# ============================================================================ photo face
FACE_PARTS = ("_eye_", "_pupil_", "_shine_", "_brow_L", "_brow_R", "_nose", "_mouth", "_cheek_", "_mustache_",
              "_glass_", "_bridge", "_bindi", "_tilak", "_beard", "_longbeard")
PHOTO_SPLIT = 0.34   # the mouth line in the uploaded face picture (from the bottom), shown in the crop tool


def _photo_material(path):
    img = bpy.data.images.load(path, check_existing=True)
    m, nt = _new_material("Photo_" + os.path.basename(path))
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = img
    tex.extension = "CLIP"
    em = nt.nodes.new("ShaderNodeEmission")
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    mix = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(tex.outputs["Color"], em.inputs["Color"])
    nt.links.new(tex.outputs["Alpha"], mix.inputs[0])
    nt.links.new(tr.outputs[0], mix.inputs[1])
    nt.links.new(em.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])
    _see_through(m, False)
    return m


def _uv_rect(name, parent, loc, w, h, v0, v1, material):
    """a flat rectangle facing the camera that shows the v0..v1 band of the picture"""
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    hh = h * (v1 - v0)
    pts = [(-w / 2, -hh / 2, 0, v0), (w / 2, -hh / 2, 1, v0), (w / 2, hh / 2, 1, v1), (-w / 2, hh / 2, 0, v1)]
    vs = [bm.verts.new((x, 0, z)) for x, z, _, _ in pts]
    face = bm.faces.new(vs)
    for loop, (_, _, u, v) in zip(face.loops, pts):
        loop[uv].uv = (u, v)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    return _obj(name, me, parent, loc, (0, 0, 0), material, 0)


def add_photo_face(cid, head, mouth, path):
    """Puts the uploaded face picture on the head. The part below the mouth line is a 'jaw' that drops while talking."""
    for ob in [o for o in GROUP if o.type == "MESH" and any(p in o.name for p in FACE_PARTS)]:
        GROUP.remove(ob)
        for i, (o, _) in enumerate(INK):
            if o == ob:
                INK.pop(i)
                break
        bpy.data.objects.remove(ob, do_unlink=True)
    m = _photo_material(path)
    w, h = 0.62, 0.74
    cz = 0.40              # centre of the face picture on the head
    y = -0.47
    split_z = cz - h / 2 + h * PHOTO_SPLIT
    # dark ring behind the photo = outline
    ellipsoid(cid + "_photo_rim", head, (0, y + 0.012, cz), (w / 2 + 0.025, 0.01, h / 2 + 0.025), mat(DARK, flat=True), 24, ink=0)
    upper_c = (split_z + (cz + h / 2)) / 2
    _uv_rect(cid + "_photo_up", head, (0, y, upper_c), w, h, PHOTO_SPLIT, 1.0, m)
    jaw = empty(cid + "_jaw", head, (0, 0, 0))
    lower_c = ((cz - h / 2) + split_z) / 2
    _uv_rect(cid + "_photo_low", jaw, (0, y - 0.002, lower_c), w, h, 0.0, PHOTO_SPLIT, m)
    # the open mouth seen when the jaw drops
    mouth.location = (0, y + 0.006, split_z - 0.02)
    ellipsoid(cid + "_photo_mouth", mouth, (0, 0, 0), (0.13, 0.005, 0.09), mat(MOUTH_C, flat=True), 16, ink=0)
    return jaw


# ============================================================================ people
HUMAN_BODIES = {
    "boy": dict(size=0.74, head=1.20, wide=0.95, child=True),
    "girl": dict(size=0.72, head=1.20, wide=0.90, child=True, female=True),
    "man": dict(size=1.0, head=1.0, wide=1.0),
    "woman": dict(size=0.95, head=1.0, wide=0.92, female=True),
    "oldman": dict(size=0.95, head=1.0, wide=1.0, old=True),
    "oldwoman": dict(size=0.90, head=1.0, wide=0.95, old=True, female=True),
    "fatman": dict(size=0.95, head=1.06, wide=1.40, belly=True),
    "fatwoman": dict(size=0.90, head=1.06, wide=1.32, belly=True, female=True),
    "tallman": dict(size=1.12, head=0.94, wide=0.90),
    "monkey": dict(size=0.72, head=1.15, wide=0.90, monkey=True, child=True),
    # little children: shorter legs / body / arms (legk, torsok, armk), chubby limbs (thick), big head
    "baby": dict(size=0.41, head=1.30, wide=1.25, child=True, baby=True, legk=0.50, torsok=0.72, armk=0.60, thick=1.55,
                 speed=0.45),
    "toddler": dict(size=0.55, head=1.28, wide=1.10, child=True, toddler=True, legk=0.66, torsok=0.80, armk=0.74,
                    thick=1.30, speed=0.62),
    "teenboy": dict(size=0.90, head=1.06, wide=0.88, teen=True),
    "teengirl": dict(size=0.88, head=1.06, wide=0.84, female=True, teen=True),
}
BAREFOOT = {"dhoti", "robe", "none", "loincloth", "lungi"}
LONG_DRESS = {"saree", "royal", "robe", "gown"}
SHORT_LEGS = {"frock", "shorts", "uniform", "dhoti", "none", "loincloth", "lungi"}


def ghost_mat(rgb=(0.93, 0.96, 1.0)):
    """pale, a little see-through"""
    key = ("ghost", rgb)
    if key in _MATS:
        return _MATS[key]
    base = mat(rgb)
    m = base.copy()
    m.name = "Ghost"
    nt = m.node_tree
    out = next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL")
    surf = out.inputs["Surface"].links[0].from_socket
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    mix = nt.nodes.new("ShaderNodeMixShader")
    mix.inputs[0].default_value = 0.22
    nt.links.new(surf, mix.inputs[1])
    nt.links.new(tr.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])
    _see_through(m, False)
    _MATS[key] = m
    return m


def build_ghost(cid, spec):
    """Bhoot: a floating white sheet ghost with big dark eyes (can talk, wave, dance…)"""
    size = clamp(float(spec.get("size") or 1.0), 0.5, 1.6)
    col = hex_rgb(spec.get("top"), (0.93, 0.96, 1.0))
    m = ghost_mat(col)
    GROUP.clear()
    CUR["ink"] = 0.012
    root = empty(cid + "_root", None, (0, 0, 0))
    root.scale = (size, size, size)
    blob_shadow(cid + "_shadow", root, 0.4, 0.3)
    hover = empty(cid + "_hover", root, (0, 0, 0.45))
    pose = empty(cid + "_pose", hover, (0, 0, 0))
    cone(cid + "_sheet", pose, (0, 0, 0.85), 0.62, 0.36, 1.3, m, seg=28)
    for i in range(8):
        a = 2 * math.pi * i / 8
        sphere(f"{cid}_hem{i}", pose, (0.56 * math.cos(a), 0.56 * math.sin(a), 0.22), 0.14, (1, 1, 0.8), m, 12, ink=0)
    head = empty(cid + "_head_rig", pose, (0, 0, 1.42))
    sphere(cid + "_head", head, (0, 0, 0.30), 0.48, (1, 1, 1.05), m, 28)
    eyes = empty(cid + "_eye_rig", head, (0, 0, 0.40))
    m_hole = mat((0.05, 0.04, 0.08), flat=True)
    for side, x in (("L", -0.17), ("R", 0.17)):
        ellipsoid(f"{cid}_eye_{side}", eyes, (x, -0.42, 0), (0.10, 0.04, 0.15), m_hole, 16, ink=0)
        sphere(f"{cid}_shine_{side}", eyes, (x * 0.9, -0.47, 0.05), 0.025, material=mat(WHITE, emit=True, strength=1.5), seg=8, ink=0)
    brows = {side: empty(f"{cid}_brow_rig_{side}", head, (x, -0.43, 0.645)) for side, x in (("L", -0.17), ("R", 0.17))}
    mouth = empty(cid + "_mouth_rig", head, (0, -0.44, 0.10))
    ellipsoid(cid + "_mouth", mouth, (0, 0, 0), (0.11, 0.03, 0.10), m_hole, 16, ink=0)
    arms = {}
    for side, x in (("L", -0.38), ("R", 0.38)):
        sh = empty(f"{cid}_shoulder_{side}", pose, (x, 0, 1.25))
        ellipsoid(f"{cid}_arm_{side}", sh, (0, 0, -0.32), (0.12, 0.09, 0.36), m, 16)
        arms[side] = sh
    legs = [empty(f"{cid}_hip_{s}", pose, (0, 0, 0.5)) for s in ("L", "R")]
    return dict(kind="human", id=cid, root=root, pose=pose, head=head, eyes=eyes, mouth=mouth, brows=brows, jaw=None,
                arm_l=arms["L"], arm_r=arms["R"], leg_l=legs[0], leg_r=legs[1], tail=None, size=size, hover=hover,
                height=size * 2.75, width=size * 1.3 + 0.3, meshes=list(GROUP))


def build_human(cid, spec):
    b = HUMAN_BODIES.get(spec.get("base"), HUMAN_BODIES["man"])
    size = b["size"] * clamp(float(spec.get("size") or 1.0), 0.5, 1.6)
    ex = set(spec.get("extras") or [])
    realistic = spec.get("proportion") == "realistic"
    if realistic:   # normal-sized head, a bit taller
        size *= 1.06
    outfit = spec.get("outfit") or ("none" if b.get("monkey") else "kurta")
    # costumes only the 2D types draw their own way: the nearest garment this type has
    outfit = {"rags": "lungi", "ghagra": "saree", "plainsaree": "saree"}.get(outfit, outfit)
    if outfit == "vest":
        outfit = "shirt"      # the 2D "vest over a T-shirt" is drawn as a shirt in 3D
    hair = spec.get("hair") or "short"

    def C(k, d):
        return hex_rgb(spec.get(k), d)

    skin = C("skin", (0.80, 0.58, 0.42))
    top = C("top", (0.95, 0.60, 0.18))
    bottom = C("bottom", (0.94, 0.93, 0.88))
    accent = C("accent", (0.90, 0.20, 0.25))
    hairc = C("hairColor", (0.08, 0.06, 0.05))
    if b.get("monkey"):
        top = bottom = skin
    m_skin, m_top, m_bottom, m_acc, m_hair = mat(skin, skin=True), mat(top), mat(bottom), mat(accent), mat(hairc)
    m_dark, m_gold = mat(DARK, flat=True), mat(GOLD)
    Wd = b["wide"]

    GROUP.clear()
    CUR["ink"] = 0.014
    root = empty(cid + "_root", None, (0, 0, 0))
    root.scale = (size, size, size)
    blob_shadow(cid + "_shadow", root, 0.55 * Wd, 0.42)
    # a baby sits on the ground and crawls: one more joint between the root and the body tilts it onto hands and knees
    lift = empty(cid + "_lift", root, (0, 0, 0)) if b.get("baby") else None
    hover = empty(cid + "_hover", lift or root, (0, 0, 0.4)) if "float" in ex else None   # ghosts float
    pose = empty(cid + "_pose", hover or lift or root, (0, 0, 0))

    # Cartoon-film body: smooth connected shapes (a shaped torso, tapered arms and legs with rounded joints,
    # mitten hands with a thumb, rounded shoes), not balls and sticks. The joints (hips, shoulders, head) are the
    # same empties as before, so every movement still works.
    female, child = bool(b.get("female")), bool(b.get("child"))
    ry = 0.30 * Wd + (0.10 if b.get("belly") else 0)
    long_dress = outfit in LONG_DRESS or outfit == "lungi"

    # ---- legs (pivot at the hips)
    leg_m = m_skin if outfit in SHORT_LEGS else m_bottom
    barefoot = outfit in BAREFOOT or b.get("monkey") or b.get("baby")
    m_shoe = mat(SHOES, gloss=0.3)
    m_sole = mat(shade(SHOES, 0.55))
    # knees and elbows that bend by themselves with the movement (drivers, see add_joint_drivers) - not for babies and
    # toddlers: their limbs are re-proportioned afterwards (_reproportion), which needs one-piece limbs
    jointed = not b.get("legk")
    legs, knees = [], []
    KNEE = Vector((0, -0.012, -0.34))
    for side, x in (("L", -0.16 * Wd), ("R", 0.16 * Wd)):
        hip = empty(f"{cid}_hip_{side}", pose, (x, 0, 0.78))
        loose = leg_m is m_bottom
        r0, r1, r2 = (0.112, 0.098, 0.088) if loose else (0.098, 0.080, 0.064)
        if jointed:
            knee = empty(f"{cid}_knee_{side}", hip, tuple(KNEE))
            tube(f"{cid}_leg_{side}", hip, [(0, 0, 0.06), (0, -0.006, -0.16), tuple(KNEE)], [r0, (r0 + r1) / 2, r1], leg_m, seg=18)
            sphere(f"{cid}_knee_ball_{side}", knee, (0, 0, 0), r1 * 0.99, material=leg_m, seg=18, ink=0)
            tube(f"{cid}_shin_{side}", knee, [(0, 0, 0.0), (0, 0.012, -0.36)], [r1, r2], leg_m, seg=18)
            lower, off = knee, KNEE
        else:
            knee = None
            tube(f"{cid}_leg_{side}", hip, [(0, 0, 0.06), (0, -0.012, -0.34), (0, 0.0, -0.70)], [r0, r1, r2], leg_m, seg=18)
            lower, off = hip, Vector((0, 0, 0))

        def at(p, off=off):
            return tuple(Vector(p) - off)
        if loose:   # trouser hem
            torus(f"{cid}_leg_hem_{side}", lower, at((0, 0, -0.67)), r2 - 0.004, 0.016, material=mat(shade(bottom, 0.85)), ink=0)
        if barefoot:
            ellipsoid(f"{cid}_foot_{side}", lower, at((0, -0.055, -0.745)), (0.078, 0.145, 0.05), m_skin, 20)
            for k in range(3):   # toes
                sphere(f"{cid}_toe{k}_{side}", lower, at(((k - 1) * 0.03, -0.185, -0.752)), 0.024, material=m_skin, seg=10, ink=0)
        else:
            ellipsoid(f"{cid}_foot_{side}", lower, at((0, -0.07, -0.728)), (0.098, 0.172, 0.062), m_shoe, 24)
            ellipsoid(f"{cid}_sole_{side}", lower, at((0, -0.07, -0.776)), (0.104, 0.18, 0.024), m_sole, 20, ink=0)
        if outfit in ("shorts", "uniform"):
            tube(f"{cid}_short_{side}", hip, [(0, 0, 0.08), (0, -0.01, -0.22)], [0.13, 0.125], m_bottom, seg=18)
        legs.append(hip)
        knees.append(knee)

    # ---- torso: one smooth shape from the hips to the neck (shirt / kurta colour)
    sh_r = 0.40 * Wd
    if female and not child:
        prof = [(0.72, 0.30 * Wd, 0.22 * Wd), (0.84, 0.34 * Wd, 0.25 * Wd), (1.02, 0.29 * Wd, 0.22 * Wd),
                (1.22, 0.33 * Wd, 0.25 * Wd), (1.36, 0.36 * Wd, 0.28 * Wd), (1.50, 0.37 * Wd, 0.25 * Wd),
                (1.60, 0.30 * Wd, 0.21 * Wd), (1.67, 0.16, 0.13), (1.70, 0.0, 0.0)]
    else:
        prof = [(0.72, 0.31 * Wd, 0.23 * Wd), (0.84, 0.335 * Wd, 0.245 * Wd), (1.02, 0.33 * Wd, 0.24 * Wd),
                (1.22, 0.37 * Wd, 0.26 * Wd), (1.40, sh_r, 0.27 * Wd), (1.52, sh_r * 0.98, 0.25 * Wd),
                (1.61, 0.31 * Wd, 0.21 * Wd), (1.67, 0.16, 0.13), (1.70, 0.0, 0.0)]
    if b.get("belly"):   # a round belly in front
        prof = [(z, rx, (ry_ + 0.14) if 0.9 < z < 1.35 else ry_, -0.08 if 0.9 < z < 1.35 else 0.0) for z, rx, ry_ in
                [(p[0], p[1], p[2]) for p in prof]]
    else:
        prof = [(z, rx, ry_, 0.0) for z, rx, ry_ in prof]
    torso_m = m_skin if outfit in ("none", "loincloth") or b.get("monkey") else m_top
    lathe(cid + "_torso", pose, prof, torso_m, seg=36)
    front_y = -0.27 * Wd - (0.14 if b.get("belly") else 0.0)   # the chest surface (for buttons, ties ...)

    def skirt(name, z_top, z_bot, r_top, r_bot, m, flare=1.0, ry_k=0.80):
        """a cloth hanging from the waist: a gentle bell (one smooth shape)"""
        n = 6
        pr = []
        for i in range(n + 1):
            u = i / n
            z = z_bot + (z_top - z_bot) * u
            r = r_bot + (r_top - r_bot) * (u ** flare)
            pr.append((z, r, r * ry_k, 0.0))
        pr.insert(0, (z_bot - 0.02, r_bot * 0.97, r_bot * 0.97 * ry_k, 0.0))
        return lathe(name, pose, pr, m, seg=36)

    trim = mat(shade(top, 0.78))
    if outfit == "kurta":
        skirt(cid + "_kurta", 1.02, 0.40, 0.335 * Wd, 0.40 * Wd, m_top, 1.6)
        box(cid + "_placket", pose, (0, front_y - 0.005, 1.48), (0.05, 0.02, 0.26), trim, ink=0)
        for k in range(3):
            sphere(f"{cid}_button{k}", pose, (0, front_y - 0.02, 1.56 - k * 0.09), 0.016, material=mat(GOLD, gloss=0.25), seg=10, ink=0)
    elif outfit == "dhoti":
        lathe(cid + "_dhoti", pose, [(0.30, 0.25 * Wd, 0.22 * Wd, 0.0), (0.33, 0.33 * Wd, 0.28 * Wd, 0.0),
                                     (0.55, 0.40 * Wd, 0.32 * Wd, 0.0), (0.75, 0.37 * Wd, 0.28 * Wd, 0.0),
                                     (0.90, 0.335 * Wd, 0.25 * Wd, 0.0)], m_bottom, seg=36)
        box(cid + "_dhoti_fold", pose, (0, -0.30 * Wd, 0.56), (0.10, 0.04, 0.48), m_bottom)
    elif outfit == "saree":
        skirt(cid + "_saree", 0.96, 0.02, 0.31 * Wd, 0.50 * Wd, m_bottom, 1.8)
        torus(cid + "_saree_hem", pose, (0, 0, 0.06), 0.49 * Wd, 0.032, material=m_acc, ink=0)
        # the pallu: a cloth band from the left hip across the chest, over the right shoulder and down the back
        pallu = [(-0.24 * Wd, -0.25 * Wd, 0.92), (-0.08 * Wd, -0.30 * Wd, 1.18), (0.16 * Wd, -0.29 * Wd, 1.42),
                 (0.30 * Wd, -0.12, 1.66), (0.34 * Wd, 0.10, 1.60), (0.30 * Wd, 0.27 * Wd, 1.25), (0.26 * Wd, 0.30 * Wd, 0.82)]
        ribbon(cid + "_pallu", pose, pallu, 0.20, m_bottom, thick=0.02)
        ribbon(cid + "_pallu_b", pose, [(x + 0.07, y - 0.012, z) for x, y, z in pallu], 0.045, m_acc, thick=0.024, ink=0)
    elif outfit == "frock":
        skirt(cid + "_frock", 1.02, 0.52, 0.30 * Wd, 0.54 * Wd, m_top, 2.0, 0.85)
        torus(cid + "_frock_hem", pose, (0, 0, 0.55), 0.53 * Wd, 0.03, material=m_acc, ink=0)
    elif outfit == "royal":
        skirt(cid + "_robe", 1.02, 0.02, 0.35 * Wd, 0.54 * Wd, m_top, 1.6)
        torus(cid + "_belt", pose, (0, 0, 0.92), 0.37 * Wd, 0.045, material=mat(GOLD, gloss=0.25))
        ribbon(cid + "_sash", pose, [(-0.30 * Wd, -0.26 * Wd, 1.55), (0.0, -0.31 * Wd, 1.22), (0.30 * Wd, -0.25 * Wd, 0.95)],
               0.13, m_acc)
        torus(cid + "_necklace", pose, (0, -0.06, 1.60), 0.24, 0.028, rot=(0.35, 0, 0), material=mat(GOLD, gloss=0.25), ink=0)
    elif outfit == "robe":
        skirt(cid + "_robe", 1.02, 0.02, 0.34 * Wd, 0.50 * Wd, m_top, 1.6)
        ribbon(cid + "_robe_sash", pose, [(0.30 * Wd, -0.26 * Wd, 1.55), (0.0, -0.31 * Wd, 1.22), (-0.30 * Wd, -0.25 * Wd, 0.95)],
               0.11, m_acc)
    elif outfit == "salwar":
        skirt(cid + "_kameez", 1.02, 0.46, 0.31 * Wd, 0.42 * Wd, m_top, 1.6)
        ribbon(cid + "_dupatta", pose, [(-0.33 * Wd, -0.05, 1.60), (-0.15 * Wd, -0.30 * Wd, 1.48), (0.15 * Wd, -0.30 * Wd, 1.48),
                                        (0.33 * Wd, -0.05, 1.60)], 0.12, m_acc)
    elif outfit in ("shirt", "uniform", "shorts"):
        # trousers / shorts up to the waist, the shirt tucked in under a belt
        lathe(cid + "_pants", pose, [(0.70, 0.325 * Wd, 0.24 * Wd, 0.0), (0.80, 0.34 * Wd, 0.25 * Wd, 0.0),
                                     (0.90, 0.338 * Wd, 0.248 * Wd, 0.0)], m_bottom, seg=36)
        torus(cid + "_belt", pose, (0, 0, 0.88), 0.335 * Wd * (0.8 if b.get("legk") else 1.0), 0.03, material=mat(DARK, gloss=0.3))
        box(cid + "_buckle", pose, (0, -0.25 * Wd, 0.88), (0.07, 0.02, 0.05), mat(GOLD, gloss=0.25), ink=0)
        for sx in (-1, 1):   # collar points
            ellipsoid(f"{cid}_collar{sx}", pose, (sx * 0.07, -0.13, 1.645), (0.075, 0.03, 0.045), m_top, 16,
                      rot=(0.5, 0, sx * 0.5))
        for k in range(4):
            sphere(f"{cid}_button{k}", pose, (0, front_y - 0.01, 1.50 - k * 0.14), 0.014, material=mat(WHITE), seg=10, ink=0)
        if outfit == "uniform":
            ribbon(cid + "_tie", pose, [(0, -0.15, 1.62), (0, front_y - 0.02, 1.45), (0, front_y - 0.03, 1.22)],
                   lambda u: 0.05 + 0.04 * u, m_acc)
    elif outfit == "loincloth":
        skirt(cid + "_loin", 0.90, 0.60, 0.335 * Wd, 0.36 * Wd, m_bottom)
    elif outfit == "lungi":
        # a cloth wrapped from the waist to the ankles (bottom colour) + a sleeveless vest (top colour)
        skirt(cid + "_lungi", 0.92, 0.06, 0.335 * Wd, 0.36 * Wd, m_bottom, 1.2)
        torus(cid + "_lungi_waist", pose, (0, 0, 0.88), 0.335 * Wd, 0.035, material=m_bottom)
        box(cid + "_lungi_tuck", pose, (0.07 * Wd, -0.27 * Wd, 0.80), (0.11, 0.04, 0.18), m_bottom, rot=(0, 0.25, 0))
        for k, zz in enumerate((0.15, 0.24)):
            torus(f"{cid}_lungi_band{k}", pose, (0, 0, zz), 0.36 * Wd + 0.004, 0.018, material=m_acc, ink=0)
        ellipsoid(cid + "_vest_neck", pose, (0, -0.20 * Wd, 1.58), (0.12, 0.05, 0.15), m_skin, 16, ink=0)

    # neck
    tube(cid + "_neck", pose, [(0, 0.0, 1.60), (0, 0.0, 1.86)], [0.105, 0.098], m_skin, seg=18)

    # ---- arms (pivot at the shoulders): a rounded shoulder, a tapered arm with a slight natural bend,
    #      a sleeve, and a cartoon hand (palm + fingers + thumb)
    bare_arms = outfit in ("dhoti", "none", "loincloth", "lungi") or b.get("monkey")
    long_sleeve = outfit in ("kurta", "salwar", "royal", "robe", "uniform") and not child
    sleeve = m_skin if bare_arms else m_top
    arms, elbows = {}, {}
    ELBOW = Vector((0, -0.012, -0.28))
    for side, x in (("L", -0.42 * Wd), ("R", 0.42 * Wd)):
        inward = 1 if side == "L" else -1
        sh = empty(f"{cid}_shoulder_{side}", pose, (x, 0, 1.55))
        sphere(f"{cid}_shoulder_ball_{side}", sh, (inward * 0.03, 0, -0.035), 0.10 * (1.15 if outfit == "frock" else 1.0),
               material=sleeve, seg=20)
        if jointed:
            el = empty(f"{cid}_elbow_{side}", sh, tuple(ELBOW))
            fore, off = el, ELBOW
            tube(f"{cid}_arm_{side}", sh, [(0, 0, 0.02), (0, -0.006, -0.14), tuple(ELBOW)], [0.084, 0.078, 0.072], m_skin, seg=16)
            sphere(f"{cid}_elbow_ball_{side}", el, (0, 0, 0), 0.071, material=m_skin, seg=16, ink=0)
            tube(f"{cid}_forearm_{side}", el, [(0, 0, 0), (0, -0.023, -0.27)], [0.071, 0.060], m_skin, seg=16)
        else:
            el = None
            fore, off = sh, Vector((0, 0, 0))
            tube(f"{cid}_arm_{side}", sh, [(0, 0, 0.02), (0, -0.012, -0.28), (0, -0.035, -0.55)], [0.084, 0.072, 0.060], m_skin, seg=16)

        def at(p, off=off):
            return tuple(Vector(p) - off)
        if not bare_arms:
            if long_sleeve:
                if jointed:
                    tube(f"{cid}_sleeve_{side}", sh, [(0, 0, 0.03), (0, -0.006, -0.14), tuple(ELBOW)], [0.10, 0.094, 0.089], sleeve, seg=18)
                    sphere(f"{cid}_sleeve_elbow_{side}", el, (0, 0, 0), 0.088, material=sleeve, seg=18, ink=0)
                    tube(f"{cid}_sleeve_fore_{side}", el, [(0, 0, 0), (0, -0.021, -0.22)], [0.088, 0.077], sleeve, seg=18)
                else:
                    tube(f"{cid}_sleeve_{side}", sh, [(0, 0, 0.03), (0, -0.012, -0.28), (0, -0.033, -0.50)], [0.10, 0.088, 0.077],
                         sleeve, seg=18)
                torus(f"{cid}_cuff_{side}", fore, at((0, -0.033, -0.50)), 0.074, 0.014, material=trim, ink=0)
            else:
                tube(f"{cid}_sleeve_{side}", sh, [(0, 0, 0.03), (0, -0.006, -0.20)], [0.105, 0.095], sleeve, seg=18)
        hz = -0.625
        ellipsoid(f"{cid}_hand_{side}", fore, at((0, -0.04, hz)), (0.050, 0.068, 0.068), m_skin, 18)
        ellipsoid(f"{cid}_fingers_{side}", fore, at((inward * -0.004, -0.048, hz - 0.068)), (0.046, 0.064, 0.048), m_skin, 18, ink=0)
        ellipsoid(f"{cid}_thumb_{side}", fore, at((inward * 0.030, -0.085, hz - 0.012)), (0.024, 0.026, 0.048), m_skin, 12,
                  rot=(0.5, inward * 0.3, 0), ink=0)
        arms[side] = sh
        elbows[side] = el
    # things held in the right hand move with the forearm
    hand_r = elbows["R"] or arms["R"]

    def held(name_part):
        """re-hang everything built on the right shoulder whose name contains name_part onto the forearm"""
        if elbows["R"] is None:
            return
        for o in [g for g in GROUP if g.parent == arms["R"] and name_part in g.name]:
            o.parent = elbows["R"]
            o.location = Vector(o.location) - ELBOW
    if "stick" in ex:
        cylinder(cid + "_stick", arms["R"], (0, -0.06, -0.98), 0.03, 1.15, material=mat(WOOD))
    if "sword" in ex:
        box(cid + "_blade", arms["R"], (0, -0.30, -0.64), (0.035, 0.62, 0.07), mat((0.85, 0.88, 0.92)))
        box(cid + "_hilt", arms["R"], (0, -0.02, -0.64), (0.05, 0.08, 0.22), m_gold)
    if "flute" in ex:
        cylinder(cid + "_flute", arms["R"], (0, -0.12, -0.62), 0.025, 0.6, rot=(math.pi / 2, 0, 0), material=mat(WOOD))
    if "bag" in ex:
        box(cid + "_bag", pose, (0.36 * Wd, 0.05, 0.95), (0.12, 0.30, 0.28), mat((0.55, 0.38, 0.20)))
    if "oar" in ex:   # a long wooden oar held upright in the right hand, the flat blade down by the feet
        m_oar = mat((0.62, 0.42, 0.22))
        cylinder(cid + "_oar_shaft", arms["R"], (0, -0.07, -0.42), 0.032, 1.95, material=m_oar, seg=10)
        box(cid + "_oar_blade", arms["R"], (0, -0.07, -1.30), (0.05, 0.24, 0.50), m_oar)
        sphere(cid + "_oar_knob", arms["R"], (0, -0.07, 0.56), 0.045, material=m_oar, seg=10)
    if "gun" in ex:   # an old long-barrel musket held upright in the right hand, the butt by the foot
        m_metal = mat((0.30, 0.30, 0.34))
        gun = empty(cid + "_gun", arms["R"], (0.02, -0.09, -0.62))
        gun.rotation_euler = (0, -0.12, 0)
        box(cid + "_gun_butt", gun, (0, 0, -0.58), (0.075, 0.13, 0.30), mat((0.45, 0.26, 0.12)))
        box(cid + "_gun_stock", gun, (0, 0, -0.18), (0.06, 0.08, 0.55), mat((0.52, 0.32, 0.16)))
        cylinder(cid + "_gun_barrel", gun, (0, -0.01, 0.42), 0.024, 0.95, material=m_metal, seg=10)
        torus(cid + "_gun_muzzle", gun, (0, -0.01, 0.89), 0.026, 0.012, material=m_metal, ink=0)
        box(cid + "_gun_lock", gun, (0.04, 0, -0.22), (0.03, 0.06, 0.09), m_metal, ink=0)
        box(cid + "_gun_band", gun, (0, 0, 0.08), (0.075, 0.095, 0.03), m_metal, ink=0)
    if "steering" in ex:   # a round steering wheel held in front of the body
        m_wheel = mat((0.16, 0.15, 0.16))
        wheel = empty(cid + "_steer", pose, (0, -0.46 * Wd - 0.05, 1.08))
        wheel.rotation_euler = (math.pi / 2 - 0.35, 0, 0)
        torus(cid + "_steer_rim", wheel, (0, 0, 0), 0.34, 0.035, material=m_wheel)
        cylinder(cid + "_steer_hub", wheel, (0, 0, 0), 0.07, 0.06, material=mat((0.55, 0.55, 0.58)), seg=14)
        for k in range(3):
            ang = math.pi / 2 + k * 2 * math.pi / 3
            box(f"{cid}_steer_spoke{k}", wheel, (0.17 * math.cos(ang), 0.17 * math.sin(ang), 0), (0.30, 0.035, 0.025),
                m_wheel, rot=(0, 0, ang), ink=0)
        cylinder(cid + "_steer_col", wheel, (0, 0, 0.22), 0.03, 0.40, material=m_wheel, seg=10, ink=0)

    for part in ("_stick", "_blade", "_hilt", "_flute", "_oar", "_gun"):
        held(part)

    if "gamchha" in ex:
        torus(cid + "_gamchha", pose, (0, -0.02, 1.68), 0.20, 0.055, rot=(0.25, 0, 0), material=m_acc)
    if "necklace" in ex and outfit != "royal":
        torus(cid + "_necklace", pose, (0, -0.06, 1.60), 0.22, 0.025, rot=(0.35, 0, 0), material=m_gold, ink=0)
    if "shawl" in ex:
        # a shawl draped round the shoulders (a soft collar of cloth, not a disc)
        lathe(cid + "_shawl", pose, [(1.30, 0.40 * Wd, 0.29 * Wd, 0.0), (1.42, 0.43 * Wd, 0.31 * Wd, 0.0),
                                     (1.55, 0.44 * Wd, 0.30 * Wd, 0.0), (1.64, 0.34 * Wd, 0.24 * Wd, 0.0),
                                     (1.70, 0.17, 0.14, 0.0)], m_acc, seg=36, cap_top=False, cap_bot=False)
        _solidify(GROUP[-1], 0.03)
    if "janeu" in ex:
        box(cid + "_janeu", pose, (0, -ry * 0.98, 1.25), (0.02, 0.02, 0.95), mat(WHITE), rot=(0, 0.6, 0), ink=0)

    # ---- head
    head = empty(cid + "_head_rig", pose, (0, 0, 1.76))
    hs = b["head"] * (0.74 if realistic else 1.0)
    head.scale = (hs, hs, hs)
    cartoon_head(cid + "_head", head, (0, 0, 0.42), 0.42, m_skin, cheeks=0.06 if child else 0.045)
    ear_r = 0.11 if b.get("monkey") else 0.078
    for side, x in (("L", -0.415), ("R", 0.415)):
        ellipsoid(f"{cid}_ear_{side}", head, (x, 0.02, 0.40), (ear_r * 0.5, ear_r * 0.9, ear_r * 1.15), m_skin, 18,
                  rot=(0, 0, (0.25 if side == "L" else -0.25)))
        ellipsoid(f"{cid}_ear_in_{side}", head, (x * 1.05, 0.0, 0.40), (ear_r * 0.22, ear_r * 0.55, ear_r * 0.75),
                  mat(shade(skin, 0.78), skin=True), 12, rot=(0, 0, (0.25 if side == "L" else -0.25)), ink=0)
    if b.get("monkey"):
        ellipsoid(cid + "_face", head, (0, -0.24, 0.36), (0.32, 0.22, 0.30), mat(shade(skin, 1.6), skin=True), 24)

    # big expressive cartoon eyes: white, a coloured iris, a pupil and two shine dots (the eye rig squashes them
    # to blink, so everything that belongs to the eye hangs from it)
    eyes = empty(cid + "_eye_rig", head, (0, 0, 0.455))
    m_white = mat(WHITE, gloss=0.12) if PBR else mat(WHITE, flat=True)
    m_pupil = mat((0.03, 0.02, 0.02), flat=True)
    iris_c = hex_rgb(spec.get("eyeColor"), (0.33, 0.19, 0.09))
    m_iris = mat(iris_c, gloss=0.15) if PBR else mat(iris_c, flat=True)
    m_shine = mat(WHITE, emit=True, strength=2.0)
    ew, eh = (0.118, 0.142) if (child or female) else (0.108, 0.13)
    for side, x in (("L", -0.152), ("R", 0.152)):
        ellipsoid(f"{cid}_eye_{side}", eyes, (x, -0.352, 0), (ew, 0.075, eh), m_white, 24, ink=0.008)
        ellipsoid(f"{cid}_pupil_iris_{side}", eyes, (x * 0.94, -0.414, -0.012), (ew * 0.62, 0.022, eh * 0.62), m_iris, 20, ink=0)
        ellipsoid(f"{cid}_pupil_{side}", eyes, (x * 0.94, -0.432, -0.012), (ew * 0.32, 0.012, eh * 0.33), m_pupil, 16, ink=0)
        sphere(f"{cid}_shine_{side}", eyes, (x * 0.94 - 0.026, -0.445, 0.03), 0.022, material=m_shine, seg=10, ink=0)
        sphere(f"{cid}_shine_b_{side}", eyes, (x * 0.94 + 0.022, -0.442, -0.04), 0.010, material=m_shine, seg=8, ink=0)
        if female and not b.get("monkey"):   # eyelashes: a dark line along the upper edge of the eye, flicking outwards
            sx = -1 if side == "L" else 1
            lash = []
            for u in (-0.75, -0.35, 0.0, 0.4, 0.8):
                dx, dz = u * ew, eh * math.sqrt(max(0.0, 1 - u * u)) * 0.97
                dy = 0.075 * math.sqrt(max(0.0, 1 - u * u - (dz / eh) ** 2))
                lash.append((x + sx * dx, -0.352 - dy - 0.006, dz))
            lash.append((x + sx * ew * 1.08, -0.352 - 0.004, eh * 0.62))
            tube(f"{cid}_eye_lash_{side}", eyes, lash, [0.007, 0.010, 0.011, 0.011, 0.009, 0.004], m_pupil, seg=8, ink=0)

    brows = {}
    brow_c = mat(shade(hairc, 0.8)) if hair != "bald" or b.get("old") else m_hair
    for side, x in (("L", -0.152), ("R", 0.152)):
        pv = empty(f"{cid}_brow_rig_{side}", head, (x, -0.385, 0.645))
        bw = 0.075
        tube(f"{cid}_brow_{side}", pv, [(-bw, -0.01, -0.012), (-bw * 0.3, -0.03, 0.012), (bw * 0.4, -0.03, 0.010), (bw, -0.012, -0.016)],
             [0.010, 0.020, 0.018, 0.008], brow_c, seg=10, ink=0)
        brows[side] = pv

    ellipsoid(cid + "_nose", head, (0, -0.45, 0.335), (0.058, 0.055, 0.05), mat(shade(skin, 0.97), skin=True), 18, ink=0.006)
    mouth = empty(cid + "_mouth_rig", head, (0, -0.392, 0.20))
    ellipsoid(cid + "_mouth", mouth, (0, -0.005, 0), (0.085, 0.028, 0.062), mat((0.30, 0.04, 0.06), flat=True), 20, ink=0)
    ellipsoid(cid + "_mouth_tongue", mouth, (0, -0.012, -0.03), (0.05, 0.02, 0.026), mat((0.85, 0.36, 0.40), flat=True), 14, ink=0)

    if child or female:
        for side, x in (("L", -0.235), ("R", 0.235)):
            ellipsoid(f"{cid}_cheek_{side}", head, (x, -0.345, 0.255), (0.065, 0.022, 0.042),
                      mat((0.97, 0.56, 0.56), flat=not PBR, skin=PBR), 12, ink=0)

    covered = bool({"turban", "crown", "cap", "pot"} & ex) and hair not in ("long", "braid", "pigtails")
    m_hair = mat(hairc, gloss=0.35) if PBR else m_hair
    if hair in ("short", "pigtails", "bun", "long", "braid", "curly", "spiky") and not covered:
        if female or hair in ("pigtails", "bun", "long", "braid"):
            hair_cap(cid + "_hair", head, (0, 0.0, 0.43), 0.445, 0.78, 0.40, 0.16, m_hair, parting=0.05, scale=(1.0, 1.02, 1.03))
        else:
            hair_cap(cid + "_hair", head, (0, 0.01, 0.45), 0.452, 0.74, 0.50, 0.24, m_hair, scale=(1.0, 1.03, 1.09), thick=0.04)
    if hair == "pigtails":
        for side, x in (("L", -0.45), ("R", 0.45)):
            sphere(f"{cid}_pigtail_{side}", head, (x, 0.06, 0.36), 0.13, material=m_hair, seg=16)
        ellipsoid(cid + "_backhair", head, (0, 0.24, 0.32), (0.36, 0.16, 0.34), m_hair)
    elif hair == "bun":
        sphere(cid + "_bun", head, (0, 0.38, 0.62), 0.16, material=m_hair, seg=20)
    elif hair == "long":
        ellipsoid(cid + "_longhair", head, (0, 0.20, 0.18), (0.42, 0.22, 0.52), m_hair)
    elif hair == "braid":
        ellipsoid(cid + "_backhair", head, (0, 0.24, 0.32), (0.36, 0.16, 0.34), m_hair)
        cylinder(cid + "_braid", head, (0, 0.40, -0.25), 0.07, 0.75, material=m_hair, rot=(0.25, 0, 0))
        sphere(cid + "_braid_tie", head, (0, 0.50, -0.62), 0.06, material=m_acc, seg=10)
    elif hair == "curly":
        for i in range(9):
            a = math.pi * (0.05 + 0.9 * i / 8)
            sphere(f"{cid}_curl{i}", head, (0.40 * math.cos(a), 0.08, 0.50 + 0.30 * math.sin(a)), 0.12, material=m_hair, seg=12)
    elif hair == "spiky":
        for i in range(5):
            a = -0.7 + 0.35 * i
            cone(f"{cid}_spike{i}", head, (0.25 * math.sin(a), 0.05, 0.86), 0.10, 0.0, 0.22, m_hair, rot=(0, a, 0), seg=10)
    elif hair in ("bald", "tiki"):
        for side, x in (("L", -0.36), ("R", 0.36)):
            sphere(f"{cid}_tuft_{side}", head, (x, 0.10, 0.40), 0.12, material=m_hair, seg=16)
        if hair == "tiki":
            cone(cid + "_tiki", head, (0, 0.30, 0.86), 0.06, 0.0, 0.20, m_hair, rot=(-0.5, 0, 0), seg=10)

    if "bandana" in ex:   # the cloth covers the mouth: no mustache / beard poking through it
        ex -= {"mustache", "beard"}
    if "mustache" in ex:
        for side, sx in (("L", -1), ("R", 1)):
            ellipsoid(f"{cid}_mustache_{side}", head, (sx * 0.075, -0.425, 0.275), (0.085, 0.03, 0.035), m_hair, 16,
                      rot=(0, sx * 0.35, 0), ink=0.006)
    if "beard" in ex:
        ellipsoid(cid + "_beard", head, (0, -0.26, -0.06), (0.25, 0.15, 0.19), m_hair)
    if "longbeard" in ex:
        cone(cid + "_longbeard", head, (0, -0.24, -0.15), 0.05, 0.30, 0.55, m_hair, rot=(0.18, 0, 0))
    if "glasses" in ex:
        m_frame = mat(DARK)
        for side, x in (("L", -0.15), ("R", 0.15)):
            torus(f"{cid}_glass_{side}", head, (x, -0.455, 0.47), 0.105, 0.012, (math.pi / 2, 0, 0), m_frame, ink=0)
        cylinder(cid + "_bridge", head, (0, -0.46, 0.47), 0.01, 0.09, (0, math.pi / 2, 0), m_frame, ink=0)
    if "bandana" in ex:   # a cloth over the nose and mouth, knotted at the back of the head
        shell(cid + "_bandana", head, (0, 0, 0.42), (0.46, 0.535, 0.45), -0.40, -0.075, m_acc, rings=5)
        cone(cid + "_bandana_tip", head, (0, -0.40, 0.03), 0.0, 0.17, 0.16, m_acc, rot=(-0.55, 0, 0), seg=4,
             smooth=False)
        GROUP[-1].scale = (1, 0.35, 1)
        sphere(cid + "_bandana_knot", head, (0, 0.46, 0.25), 0.065, material=m_acc, seg=12)
        for sx in (-1, 1):
            box(f"{cid}_bandana_end{sx}", head, (sx * 0.06, 0.50, 0.10), (0.06, 0.025, 0.24), m_acc, rot=(0.25, sx * 0.3, 0))
    if "bindi" in ex:
        sphere(cid + "_bindi", head, (0, -0.395, 0.585), 0.024, material=mat((0.85, 0.05, 0.10), flat=True), seg=10, ink=0)
    if "tilak" in ex:
        box(cid + "_tilak", head, (0, -0.392, 0.62), (0.028, 0.012, 0.13), mat((0.98, 0.45, 0.08), flat=True), ink=0)
    if "earrings" in ex:
        for side, x in (("L", -0.42), ("R", 0.42)):
            torus(f"{cid}_earring_{side}", head, (x, -0.02, 0.30), 0.04, 0.012, (math.pi / 2, 0, math.pi / 2), m_gold, ink=0)
    if "turban" in ex:
        ellipsoid(cid + "_turban", head, (0, 0.03, 0.74), (0.47, 0.47, 0.30), m_acc)
        torus(cid + "_turban_band", head, (0, 0.0, 0.64), 0.42, 0.065, material=m_acc)
        sphere(cid + "_turban_jewel", head, (0, -0.47, 0.70), 0.05, material=m_gold, seg=12)
        cone(cid + "_turban_plume", head, (0.05, -0.40, 0.95), 0.04, 0.0, 0.28, mat(WHITE), rot=(0, 0.3, 0), seg=8)
    if "crown" in ex:
        cylinder(cid + "_crown", head, (0, 0, 0.86), 0.31, 0.24, material=m_gold, seg=24)
        for i in range(6):
            a = 2 * math.pi * i / 6 - math.pi / 2
            cone(f"{cid}_crown_spike{i}", head, (0.27 * math.cos(a), 0.27 * math.sin(a), 1.06), 0.08, 0.0, 0.18, m_gold, seg=8)
        sphere(cid + "_crown_jewel", head, (0, -0.315, 0.86), 0.055, material=mat((0.85, 0.1, 0.2)), seg=12, ink=0)
    if "cap" in ex:
        ellipsoid(cid + "_cap", head, (0, 0.02, 0.70), (0.44, 0.44, 0.20), m_acc)
    if "pot" in ex:
        sphere(cid + "_pot", head, (0, 0, 1.02), 0.26, material=mat((0.72, 0.36, 0.18)), seg=20)
        torus(cid + "_pot_rim", head, (0, 0, 1.25), 0.10, 0.03, material=mat((0.72, 0.36, 0.18)))
    if "flower" in ex:
        sphere(cid + "_hairflower", head, (0.30, 0.25, 0.62), 0.07, material=mat((0.98, 0.95, 0.95)), seg=10)
    if "horns" in ex:
        for sx in (-1, 1):
            cone(f"{cid}_horn{sx}", head, (sx * 0.24, 0, 0.88), 0.07, 0.0, 0.25, mat(WHITE), rot=(0, sx * 0.4, 0), seg=10)

    jaw = None
    photo = spec.get("photo")
    if photo and os.path.exists(photo):
        jaw = add_photo_face(cid, head, mouth, photo)

    tail = None
    if b.get("monkey"):
        tail = empty(cid + "_tail_rig", pose, (0, 0.28, 0.80))
        cylinder(cid + "_tail1", tail, (0, 0.20, 0.10), 0.045, 0.5, rot=(-1.0, 0, 0), material=m_skin)
        cylinder(cid + "_tail2", tail, (0, 0.40, 0.45), 0.04, 0.45, rot=(0.3, 0, 0), material=m_skin)

    lk, tk, ak, thick = b.get("legk", 1.0), b.get("torsok", 1.0), b.get("armk", 1.0), b.get("thick", 1.0)
    if (lk, tk, ak, thick) != (1.0, 1.0, 1.0, 1.0):
        _reproportion(pose, lk, tk, ak, thick)
    head_z = head.location.z
    height = size * (head_z + 0.88 * hs + (0.25 if ({"crown", "turban", "pot"} & ex) else 0) + (0.4 if "float" in ex else 0))
    ch = dict(kind="human", id=cid, root=root, pose=pose, head=head, eyes=eyes, mouth=mouth, brows=brows, jaw=jaw, hover=hover,
              arm_l=arms["L"], arm_r=arms["R"], leg_l=legs[0], leg_r=legs[1], tail=tail, size=size,
              height=height, width=0.95 * Wd * size + 0.35, meshes=list(GROUP), sit_z=-0.42 * lk,
              heavy=bool(b.get("belly")))
    if jointed:
        ch.update(knee_l=knees[0], knee_r=knees[1], elbow_l=elbows["L"], elbow_r=elbows["R"])
        add_joint_drivers(ch, long_dress)
    if b.get("speed"):
        ch["speed_k"] = b["speed"]
    if b.get("toddler"):
        ch["toddle"] = True
    if lift is not None:
        # crawling on hands and knees: the body tilts forward by `tilt` so that the hands (arms straight down)
        # and the knees (legs sloping back by `back`) both touch the ground
        hip_z, sh_z = legs[0].location.z, arms["L"].location.z
        leg_len, arm_len = 0.72 * lk + 0.06 * thick, 0.62 * ak + 0.088 * (1 + (thick - 1) * 0.6)
        back = 1.0
        hip_h = leg_len * math.cos(back)
        tilt = math.acos(clamp((arm_len - hip_h) / max(0.05, sh_z - hip_z), -1.0, 1.0))
        ch.update(lift=lift, baby=True, crawl=dict(tilt=tilt, back=back,
                                                    z=hip_h - hip_z * math.cos(tilt),
                                                    y=(hip_z + sh_z) / 2 * math.sin(tilt)),
                  sit_z=-(hip_z - 0.085 * thick))
    return ch


def _drive(ob, axis, expression, variables):
    """ob's rotation about X/Y/Z (axis 0/1/2) follows a simple expression of other objects' transforms
    (variables = [(name, source object, "ROT_X" / "LOC_Y" ...)]). Blender evaluates simple expressions without Python
    scripts, so it also works in the website's background render."""
    try:
        fc = ob.driver_add("rotation_euler", axis)
        d = fc.driver
        d.type = "SCRIPTED"
        for name, src, ttype in variables:
            v = d.variables.new()
            v.name = name
            v.type = "TRANSFORMS"
            t = v.targets[0]
            t.id = src
            t.transform_type = ttype
            t.transform_space = "LOCAL_SPACE"
        d.expression = expression
        return True
    except Exception as e:
        log("joint driver failed: %s" % e)
        return False


def _drive_rot_x(ob, src, expression, axis=0):
    """ob's X (axis=0) or Y (axis=1) rotation follows src's rotation about the same axis"""
    return _drive(ob, axis, expression, [("a", src, "ROT_X" if axis == 0 else "ROT_Y")])


def add_joint_drivers(ch, long_dress=False):
    """Knees and elbows bend by themselves, so no movement looks like stiff sticks:
       * a leg swung back (walking, running) bends its knee; a leg lifted forward (sitting, a dance step) bends it so
         the lower leg hangs down - when sitting the feet are on the floor, not sticking out
       * an arm swung forward (talking gestures, walking, namaste) bends its elbow; a hanging arm keeps a small bend
    The rotation of the hip / shoulder (what every action keys) drives the joint below it."""
    for leg, knee in ((ch["leg_l"], ch.get("knee_l")), (ch["leg_r"], ch.get("knee_r"))):
        if knee is not None:
            # leg back (a > 0): knee bends with it; leg forward past 0.35 rad: the shin drops towards vertical
            _drive_rot_x(knee, leg, "0.04 + 0.9*max(0, a) + %s*max(0, -a - 0.35)" % ("0.6" if long_dress else "1.32"))
    for arm, el in ((ch["arm_l"], ch.get("elbow_l")), (ch["arm_r"], ch.get("elbow_r"))):
        if el is not None:
            _drive_rot_x(el, arm, "-0.16 - 0.55*max(0, -a)")


def _reproportion(pose, lk, tk, ak, thick, hip_z=0.78):
    """Babies and toddlers: the body is built with the grown-up layout, then the legs (below the hips) are made
    shorter by lk, the body (hips .. neck) by tk and the arms by ak, and arms + legs fatter by `thick`.
    Small pieces (belts, hands, feet, buttons ...) are only moved, not squashed."""
    new_hip = hip_z * lk

    def Z(z):
        return z * lk if z <= hip_z else new_hip + (z - hip_z) * tk

    def chain(ob, top):
        m = ob.matrix_basis.copy()
        p = ob.parent
        while p is not None and p != top:
            m = p.matrix_basis @ m
            p = p.parent
        return m

    def descendants(top):
        out = []
        for o in GROUP:
            p = o.parent
            while p is not None and p != top:
                p = p.parent
            if p == top and o.type == "MESH":
                out.append(o)
        return out

    small_k = 1 + (thick - 1) * 0.6
    for o in [g for g in GROUP if g.parent == pose]:
        if o.type == "EMPTY":
            nm = o.name
            limb_k = lk if "_hip_" in nm else ak if "_shoulder_" in nm else None
            o.location.z = Z(o.location.z)
            if limb_k is None:
                continue
            for m in descendants(o):
                M = chain(m, o)
                Mi = M.inverted()
                zs = [(M @ v.co).z for v in m.data.vertices]
                if max(zs) - min(zs) < 0.3:     # hand / foot: move it along, a bit bigger
                    c = M @ Vector((0, 0, 0))
                    shift = Vector((c.x * thick, c.y * thick, c.z * limb_k)) - c
                    for v in m.data.vertices:
                        p = M @ v.co
                        p = c + (p - c) * small_k + shift
                        v.co = Mi @ p
                else:
                    for v in m.data.vertices:
                        p = M @ v.co
                        p = Vector((p.x * thick, p.y * thick, p.z * limb_k))
                        v.co = Mi @ p
            continue
        if o.type != "MESH":
            continue
        M = o.matrix_basis.copy()
        Mi = M.inverted()
        zs = [(M @ v.co).z for v in o.data.vertices]
        if max(zs) - min(zs) < 0.3:
            c = (max(zs) + min(zs)) / 2
            o.location.z += Z(c) - c
        else:
            for v in o.data.vertices:
                p = M @ v.co
                p.z = Z(p.z)
                v.co = Mi @ p


# ============================================================================ animals (side view, face to camera)
QUAD = {
    "dog": dict(body=(0.52, 0.28, 0.28), z=0.72, head=0.30, ears="flop", tail="up", snout=(0.15, 0.13, 0.11),
                c1="#b47a40", c2="#f3e3c8", belly=True, puffs=True),
    "cat": dict(body=(0.42, 0.22, 0.22), z=0.55, head=0.27, ears="point", tail="long", snout=(0.10, 0.08, 0.07),
                c1="#e8913a", c2="#fff2de", belly=True, whiskers=True, puffs=True, eyec="#8fbf3a"),
    "cow": dict(body=(0.92, 0.46, 0.46), z=1.05, head=0.36, ears="side", tail="tuft", horns="short",
                snout=(0.22, 0.16, 0.15), c1="#f6f2ea", c2="#2f2a28", spots=True, hoof=True, snout_c="#f2b6b0"),
    "goat": dict(body=(0.58, 0.29, 0.31), z=0.80, head=0.27, ears="side", tail="short", horns="back", beard=True,
                 snout=(0.12, 0.10, 0.10), c1="#f0eadc", c2="#8a6a4a", hoof=True),
    "tiger": dict(body=(0.85, 0.36, 0.36), z=0.86, head=0.38, ears="round", tail="long", stripes=True,
                  snout=(0.17, 0.13, 0.12), c1="#f08a24", c2="#fff4e2", belly=True, whiskers=True, puffs=True, eyec="#e0a020"),
    "lion": dict(body=(0.85, 0.36, 0.36), z=0.86, head=0.36, ears="round", tail="tuft", mane=True,
                 snout=(0.17, 0.13, 0.12), c1="#e2aa4c", c2="#8a4b1c", whiskers=True, puffs=True, eyec="#c98a20"),
    "elephant": dict(body=(1.15, 0.68, 0.70), z=1.55, head=0.56, ears="elephant", tail="thin", trunk=True,
                     tusks=True, c1="#9aa1ab", c2="#eae2d2", legr=0.22),
    "horse": dict(body=(0.85, 0.32, 0.38), z=1.30, head=0.30, neck=True, ears="point", tail="hair", mane=True,
                  snout=(0.18, 0.20, 0.14), c1="#8c5631", c2="#2e1a10", hoof=True, muzzle=0.45, snout_c="#a06a42"),
    "deer": dict(body=(0.60, 0.25, 0.28), z=0.98, head=0.26, neck=True, ears="side", tail="short", antlers=True,
                 snout=(0.11, 0.12, 0.09), c1="#c68a4b", c2="#fff4e0", spots=True, hoof=True),
    "rabbit": dict(body=(0.32, 0.25, 0.25), z=0.36, head=0.25, ears="long", tail="puff", snout=(0.07, 0.06, 0.05),
                   c1="#f2efea", c2="#f2a7b3", puffs=True, eyec="#7a3a2a"),
    "fox": dict(body=(0.50, 0.24, 0.24), z=0.62, head=0.27, ears="point", tail="bushy", snout=(0.13, 0.09, 0.08),
                c1="#e06a1e", c2="#fff6ea", belly=True, puffs=True, eyec="#c98a20"),
    "jackal": dict(body=(0.52, 0.24, 0.25), z=0.66, head=0.27, ears="point", tail="bushy", snout=(0.15, 0.09, 0.08),
                   c1="#a88a5e", c2="#ece0c8", belly=True, puffs=True, eyec="#b8862a"),
    "bear": dict(body=(0.75, 0.50, 0.50), z=0.95, head=0.40, ears="round", tail="puff", snout=(0.17, 0.14, 0.13),
                 c1="#6b4426", c2="#c9a27a", legr=0.16, puffs=True),
    "crocodile": dict(body=(1.10, 0.34, 0.22), z=0.32, head=0.24, ears="none", tail="croc", snout_side=True,
                      c1="#4f7a3a", c2="#c9d98a", legr=0.08, eyec="#c9b030"),
    "buffalo": dict(body=(0.98, 0.50, 0.50), z=1.02, head=0.37, ears="side", tail="tuft", horns="curved", hornc="#4a4440",
                    snout=(0.22, 0.16, 0.15), c1="#3b3735", c2="#55504b", hoof=True, snout_c="#6b635d", legr=0.13),
    "sheep": dict(body=(0.56, 0.36, 0.36), z=0.80, head=0.25, ears="side", tail="short", wool=True, face="#3d332c",
                  legc="#3d332c", snout=(0.11, 0.10, 0.09), c1="#f3eee2", c2="#e4dccb", hoof=True, snout_c="#4c4038",
                  legr=0.06),
    "pig": dict(body=(0.62, 0.40, 0.38), z=0.62, head=0.32, ears="point", tail="curly", pigsnout=True,
                snout=(0.13, 0.10, 0.11), c1="#f5a9b8", c2="#f9c6d0", legr=0.09, hoof=True, snout_c="#ef8fa3"),
    "wolf": dict(body=(0.58, 0.25, 0.27), z=0.80, head=0.28, ears="tall", tail="bushy", snout=(0.16, 0.10, 0.09),
                 c1="#7f838c", c2="#e3e3e6", belly=True, legr=0.07, puffs=True, eyec="#d8a030"),
    "camel": dict(body=(0.88, 0.43, 0.45), z=1.45, head=0.27, neck="camel", hump=True, ears="side", tail="thin", muzzle=0.55, swing=0.55,
                  snout=(0.14, 0.20, 0.13), c1="#c99a5e", c2="#e8cfa4", legr=0.115, snout_c="#d8b27a", eyec="#5a3418"),
}
BIRDS = {
    "crow": dict(len=0.34, c1="#25252b", c2="#55555f", beak="#2a2a2a", eyec="#3a2a20"),
    "parrot": dict(len=0.34, c1="#2fb34a", c2="#e83a3a", beak="#d0352b", longtail=True),
    "sparrow": dict(len=0.27, c1="#9a6a3c", c2="#eed9b8", beak="#3a2a1a"),
    "peacock": dict(len=0.40, c1="#1f50c0", c2="#2f9a6a", beak="#b0a080", fan=True, crest=True),
    "owl": dict(len=0.36, c1="#8a6a48", c2="#ecdcbc", beak="#e0a030", owl=True, eyec="#f2b21a"),
    "hen": dict(len=0.38, c1="#f6f2ea", c2="#d8302a", beak="#f0b020", comb=True),
    "duck": dict(len=0.38, c1="#f6f2ea", c2="#f0a020", beak="#f0a020", flatbeak=True),
    # optional keys: headc (head colour), legc, legk (longer legs), neckk (long neck), beakk (longer beak), hook
    # (hooked beak), patch (eye patch), ruff (collar), collar, cap (crown patch), throat, wingtip, tailc
    "eagle": dict(len=0.46, c1="#5b3b1f", c2="#6e4a28", headc="#f4f1ea", beak="#f2b62a", hook=True, legc="#f2b62a",
                  tailc="#f4f1ea", brow=True, eyec="#e8b030"),
    "pigeon": dict(len=0.31, c1="#8d94a6", c2="#9ba1b2", beak="#4a4a4e", collar="#4f8f7e", wingtip="#3c4050",
                   legc="#d85a5a"),
    "kingfisher": dict(len=0.27, c1="#1e8ad8", c2="#e8762c", headc="#1a6fc0", beak="#2a2222", beakk=1.8,
                       throat="#ffffff", legc="#e0502a"),
    "crane": dict(len=0.30, c1="#f7f7f3", c2="#efefe9", beak="#d9b23a", beakk=1.7, legk=2.8, neckk=2.4,
                  cap="#d43a3a", wingtip="#2a2a2e", tailc="#2a2a2e", legc="#c77d6a"),
    "vulture": dict(len=0.44, c1="#3a322c", c2="#4e443c", headc="#d9a08a", beak="#d8cfb8", hook=True, ruff="#e9e1d2",
                    headk=0.8, neckk=0.5, legc="#9a8f86"),
    "myna": dict(len=0.29, c1="#6b4a2e", c2="#7d5a3a", headc="#1d1a1a", beak="#f2c21a", patch="#f2c21a",
                 legc="#f2c21a", wingtip="#f4f1ea"),
}
SNAKES = {
    # a cobra: long segmented body lying in S-curves, the front part raised with a spread hood
    "snake": dict(c1="#6b5a33", c2="#e8d9a6", band="#8c7848", scale=1.25),
}


def _face_parts(cid, head, r, eye_y, eye_z, eye_x, eye_r, iris=None):
    """the eye rig with two big cartoon eyes looking at the camera (it is squashed to blink)"""
    eyes = empty(cid + "_eye_rig", head, (0, 0, eye_z))
    mw, mi, mp, ms = eye_mats(iris)
    cartoon_eyes(cid, eyes, {"L": (-eye_x, eye_y, 0.0), "R": (eye_x, eye_y, 0.0)}, eye_r, eye_r * 0.6, mw, mi, mp, ms)
    return eyes


# the folded-leg poses (angles of the leg parts from straight down, + = pointing backwards)
SIT_THIGH, SIT_SHIN = -1.25, 1.35      # sitting like a dog: hind thigh forward under the belly, hock flat behind it
LIE_THIGH, LIE_SHIN = -0.90, 2.00      # lying down (cow, horse, camel ...): every leg folded under the body


def _drive_quad_knees(knees, ctl, P):
    """the lower legs of an animal bend by themselves:
       * walking: a front leg swung back lifts its paw / hoof backwards, a hind leg swung forward folds at the hock
         (a little bend stays at rest - the hind leg's zig-zag)
       * the sit control `ctl` (location x = sitting 0..1, location y = lying down 0..1) folds the legs into those
         poses; the feet turn to stay flat on the ground
    P = how far the body tips back when the animal sits."""
    for knee, hip, foot, front, kb in knees:
        vs = [("a", hip, "ROT_Y"), ("s", ctl, "LOC_X"), ("l", ctl, "LOC_Y")]
        if front:
            # sitting: the front hip turns by +P to keep the front leg straight up and down - not a step back
            kl = (LIE_SHIN - LIE_THIGH) - 0.04
            _drive(knee, 1, "0.04 + %.3f*max(0, a - %.3f*s) + %.3f*l" % (1.1 * kb, P, kl), vs)
            _drive(foot, 1, "-0.04 - %.3f*l" % (LIE_SHIN - 0.04), vs)
        else:
            ks = (SIT_SHIN - SIT_THIGH) - 0.20 - kb * max(0.0, -(SIT_THIGH + P))
            kl = (LIE_SHIN - LIE_THIGH) - 0.20 - kb * (-LIE_THIGH)
            _drive(knee, 1, "0.20 + %.3f*max(0, -a) + %.3f*s + %.3f*l" % (kb, ks, kl), vs)
            _drive(foot, 1, "-0.20 - %.3f*s - %.3f*l" % (SIT_SHIN - 0.20, LIE_SHIN - 0.20), vs)


def build_quad(cid, spec):
    sp = QUAD.get(spec.get("base"), QUAD["dog"])
    size = clamp(float(spec.get("size") or 1.0), 0.4, 2.0)
    c1 = hex_rgb(spec.get("top") or sp["c1"])
    c2 = hex_rgb(spec.get("accent") or sp["c2"])
    m1, m2 = mat(c1), mat(c2)
    m_dark = mat(DARK)
    m_face = mat(hex_rgb(sp["face"])) if sp.get("face") else m1      # sheep: dark face, ears and legs
    m_leg = mat(hex_rgb(sp["legc"])) if sp.get("legc") else m1
    rx, ry, rz = sp["body"]
    z = sp["z"]
    legr = sp.get("legr", 0.075 if rx < 0.7 else 0.11)
    hr = sp["head"] * (1.0 if sp.get("snout_side") else 1.12)    # cartoon animals: a bigger head

    GROUP.clear()
    CUR["ink"] = 0.014
    root = empty(cid + "_root", None, (0, 0, 0))
    root.scale = (size, size, size)
    blob_shadow(cid + "_shadow", root, rx * 1.15, ry * 1.3)
    pose = empty(cid + "_pose", root, (0, 0, 0))

    # one smooth plush body: fuller chest, round rump, a soft waist (the sheep's wool needs the plain egg shape)
    if sp.get("wool"):
        def prof(u):
            return body_prof(u, 2.0)
    elif sp.get("snout_side"):
        def prof(u):
            return body_prof(u, 2.3, chest=0.04, rump=0.02, front=0.06)
    else:
        def prof(u):
            return body_prof(u, 2.5, chest=0.07, rump=0.05, waist=0.05)
    loft_x(cid + "_body", pose, (0, 0, z), (rx, ry, rz), prof, m1, 32)
    if sp.get("wool"):   # lumpy wool: puffs all over the top and the sides of the body
        rnd = random.Random(cid + "wool")
        m_wool = [m1, mat(shade(c1, 0.94))]
        k = 0
        for iu in range(7):
            u = -0.86 + 1.72 * iu / 6
            for iv in range(7):
                v = math.radians(-150 + 300 * iv / 6) + rnd.uniform(-0.12, 0.12)
                cu = (1 - u * u) ** 0.5
                px = u * rx + rnd.uniform(-0.03, 0.03)
                py = -math.sin(v) * ry * cu * 0.92
                pz = z + math.cos(v) * rz * cu * 0.92
                if pz < z - rz * 0.55:
                    continue
                r = (0.10 + 0.05 * cu) * rnd.uniform(0.9, 1.15) * (rx / 0.56) ** 0.5
                sphere(f"{cid}_wool{k}", pose, (px, py, pz), r, material=m_wool[k % 2], seg=12)
                k += 1
    if sp.get("hump"):   # camel hump
        ellipsoid(cid + "_hump", pose, (-rx * 0.06, 0, z + rz * 0.72), (rx * 0.46, ry * 0.80, rz * 0.70), m1, 28)
    if sp.get("belly"):
        ellipsoid(cid + "_bellyc", pose, (0.05, -ry * 0.45, z - rz * 0.35), (rx * 0.7, ry * 0.6, rz * 0.55), m2, 20, ink=0)
    if sp.get("spots"):
        rnd = random.Random(cid)
        for i in range(6 if rx > 0.7 else 7):
            x = rnd.uniform(-rx * 0.7, rx * 0.6)
            zz = z + rnd.uniform(-rz * 0.3, rz * 0.55)
            k = prof(x / rx)
            sr = (0.15 if rx > 0.7 else 0.05)
            sy_ = -ry * k * math.sqrt(max(0.05, 1 - ((zz - z) / (rz * k)) ** 2)) + 0.022   # on the body surface
            ellipsoid(f"{cid}_spot{i}", pose, (x, sy_, zz), (sr, 0.04, sr * 0.8),
                      mat(c2) if sp.get("spots") and rx > 0.7 else mat(WHITE), 12, ink=0)
    if sp.get("stripes"):
        m_stripe = mat((0.20, 0.10, 0.05), flat=True)
        for i in range(6):
            x = -rx * 0.62 + i * rx * 0.25
            k = prof(x / rx)
            # a thin dark stripe painted on the near side and on the back
            box(f"{cid}_stripe{i}", pose, (x, -ry * k * 0.97, z + rz * 0.25), (0.06, 0.02, rz * k * 0.9), m_stripe,
                rot=(0.35, 0.25, 0), ink=0)
            box(f"{cid}_stripeb{i}", pose, (x, -ry * k * 0.55, z + rz * k * 0.85), (0.06, ry * 0.7, 0.02), m_stripe,
                rot=(0.6, 0, 0), ink=0)

    # legs: front/back x near/far side
    legs = []
    leg_len = z - rz * 0.45
    m_hoof = mat(DARK, gloss=0.25) if PBR else mat(DARK)
    m_pad = mat(shade(hex_rgb(sp.get("legc") or sp["c1"]), 1.08))
    knees = []
    big = legr >= 0.15                     # elephant, bear: thick pillar legs, round feet
    for i, (lx, ly) in enumerate(((rx * 0.58, -ry * 0.5), (rx * 0.58, ry * 0.5), (-rx * 0.6, -ry * 0.5), (-rx * 0.6, ry * 0.5))):
        front = i < 2
        hip = empty(f"{cid}_hip{i}", pose, (lx, ly, z - rz * 0.45))
        legs.append((hip, 0 if i in (0, 3) else 1))
        if sp.get("snout_side"):  # crocodile: short splayed legs
            cylinder(f"{cid}_leg{i}", hip, (0, ly * 0.5, -leg_len / 2), legr, leg_len, material=m1)
            ellipsoid(f"{cid}_paw{i}", hip, (0.03, ly * 0.5, -leg_len + 0.03), (legr * 1.4, legr * 1.2, legr * 0.6), m1, 12)
            continue
        # upper leg (thick at the top - a cartoon thigh / shoulder, tapering to the knee), knee joint, lower leg
        h1 = leg_len * (0.56 if sp.get("neck") == "camel" else 0.50)   # a camel's knee is low on its leg
        h2 = leg_len - h1
        rest_bend = 0.04 if front else 0.20
        kx = h2 * math.sin(rest_bend)       # the knee sits a little forward so the foot lands under the hip
        top = (1.75 if not front else 1.40) * (0.85 if big else 1.0)
        tube(f"{cid}_leg{i}", hip, [(0, 0, rz * 0.25), (kx * 0.4, 0, -h1 * 0.40), (kx, 0, -h1), (kx, 0, -h1 - legr * 0.55),
                                   (kx, 0, -h1 - legr * 0.88)],
             [legr * top, legr * (1.0 + (top - 1.0) * 0.45), legr * 1.0, legr * 0.84, legr * 0.45], m_leg, seg=16)
        knee = empty(f"{cid}_knee_{i}", hip, (kx, 0, -h1))
        sphere(f"{cid}_kneeb{i}", knee, (0, 0, 0), legr * 1.0,
               material=m_leg, seg=16, ink=0)
        foot_z = -h2                 # knee space (the knee's own rest bend tilts the shin)
        tube(f"{cid}_shin{i}", knee, [(0, 0, legr * 0.88), (0, 0, legr * 0.55), (0, 0, 0), (0, 0, foot_z * 0.6),
                                     (0, 0, foot_z + legr * 0.4)],
             [legr * 0.45, legr * 0.84, legr * 1.0, legr * 0.90, legr * 0.86], m_leg, seg=14)
        # the foot stays flat on the ground at rest (it turns back against the knee's rest bend)
        foot = empty(f"{cid}_foot{i}", knee, (0, 0, foot_z))
        foot.rotation_euler = (0, -rest_bend, 0)
        knees.append((knee, hip, foot, front, 0.6 if big else 1.0))
        bot = 0.03                   # the foot rests on the ground (z 0 of the body), like the old paws
        if sp.get("neck") == "camel":   # wide soft camel feet
            ellipsoid(f"{cid}_paw{i}", foot, (0.04, 0, bot + 0.02), (legr * 1.55, legr * 1.35, legr * 0.70), mat(shade(c1, 0.88)), 16)
        elif sp.get("hoof"):            # a glossy dark hoof, a little wider at the bottom
            cone(f"{cid}_paw{i}", foot, (0.01, 0, bot - legr * 0.05), legr * 1.18, legr * 0.92, legr * 1.0, m_hoof, seg=16)
        elif big:                       # elephant / bear: a round foot with toenails / claws at the front
            cone(f"{cid}_paw{i}", foot, (0.0, 0, bot - legr * 0.05), legr * 1.15, legr * 0.95, legr * 0.8, m_leg, seg=20)
            m_nail = mat(hex_rgb("#efe6d2") if not sp.get("puffs") else DARK)
            for k, ang in enumerate((-25, 20, 65)):
                a = math.radians(ang)
                ellipsoid(f"{cid}_nail{i}{k}", foot, (legr * 1.05 * math.cos(a), -legr * 1.05 * math.sin(a), bot - legr * 0.22),
                          (legr * 0.24, legr * 0.24, legr * 0.20), m_nail, 10, ink=0)
        else:                           # a soft round paw with three toe bumps
            ellipsoid(f"{cid}_paw{i}", foot, (legr * 0.35, 0, bot), (legr * 1.40, legr * 1.18, legr * 0.70), m_leg, 16)
            for k, ty in enumerate((-0.62, 0.0, 0.62)):
                sphere(f"{cid}_toe{i}{k}", foot, (legr * 1.30, ty * legr, bot - legr * 0.12), legr * 0.40,
                       material=m_pad, seg=10, ink=0)

    # ---- how this animal sits and lies down (q_sit / q_sleep key the pose from these numbers)
    fx, hxp = rx * 0.58, -rx * 0.6
    h1 = leg_len * (0.56 if sp.get("neck") == "camel" else 0.50)
    h2 = leg_len - h1
    # sitting: the front feet stay where they are, the body tips back until the folded hind feet reach the ground
    hind_h = h1 * math.cos(SIT_THIGH) + h2 * math.cos(SIT_SHIN) + max(0.0, legr * 0.7 - 0.03)
    P = math.asin(clamp((leg_len - hind_h) / (fx - hxp), 0.2, 0.8))
    sit = dict(p=P, dx=fx * (1 - math.cos(P)) + leg_len * math.sin(P),
               dz=leg_len * (1 - math.cos(P)) - fx * math.sin(P), hind=SIT_THIGH + P)
    # lying down: the body sinks until the folded knees touch the ground (the belly at most a little into it)
    lie_d = min(leg_len - h1 * math.cos(LIE_THIGH) - legr, (z - rz) + 0.06)
    lie = dict(dz=-lie_d)
    # hoofed animals and the camel lie down to rest; dogs, cats, big cats, bears, rabbits, elephants sit up
    sit_style = "none" if sp.get("snout_side") else ("lie" if sp.get("hoof") or sp.get("neck") == "camel" else "sit")
    ctl = empty(cid + "_sitctl", root, (0, 0, 0))
    if knees:
        _drive_quad_knees(knees, ctl, P)

    # neck + head (face looks at the camera)
    hx = rx * 0.92 + hr * 0.25
    hz = z + rz * 0.75
    if sp.get("neck") == "camel":
        # long neck curving forward and down from the chest, then up to the head (a smooth curve of short pieces)
        c0, c1_, c2_, c3 = (Vector((rx * 0.52, 0, z + rz * 0.20)), Vector((rx * 1.45, 0, z - rz * 0.25)),
                            Vector((rx * 1.50, 0, z + rz * 0.95)), Vector((rx * 1.36, 0, z + rz * 1.85)))
        nseg = 14
        pts = []
        for k in range(nseg + 1):
            u = k / nseg
            pts.append(tuple(c0 * (1 - u) ** 3 + c1_ * 3 * u * (1 - u) ** 2 + c2_ * 3 * u * u * (1 - u) + c3 * u ** 3))
        rads = [ry * (0.62 + 0.25 * max(0.0, 1 - k / 3) - 0.28 * (k / nseg) ** 0.7) for k in range(nseg + 1)]
        tube(cid + "_neck", pose, pts, rads, m1, seg=18)
        hx, hz = pts[-1][0] + hr * 0.10, pts[-1][2] + hr * 0.55
    elif sp.get("neck"):
        # a smooth neck curving up from the chest to the head (horse, deer), thick at the shoulders
        hx, hz = rx * 1.05 + 0.18, z + rz + 0.55
        n0, n1, n2 = Vector((rx * 0.62, 0, z + rz * 0.30)), Vector((rx * 0.98, 0, z + rz * 0.95)), Vector((hx - 0.04, 0, hz - hr * 0.45))
        nseg = 10
        pts = [tuple(n0 * (1 - u) ** 2 + n1 * 2 * u * (1 - u) + n2 * u * u) for u in [k / nseg for k in range(nseg + 1)]]
        tube(cid + "_neck", pose, pts, [ry * (0.80 - 0.32 * (k / nseg) ** 0.8) for k in range(nseg + 1)], m1, seg=18)
        if sp.get("mane"):   # the mane: a soft crest along the top-back of the neck
            mp, mr = [], []
            for k in range(2, nseg + 1):
                p = Vector(pts[k])
                d = (Vector(pts[min(k + 1, nseg)]) - Vector(pts[k - 1])).normalized()
                back = Vector((-d.z, 0, d.x))
                r_n = ry * (0.80 - 0.32 * (k / nseg) ** 0.8)
                mp.append(tuple(p + back * r_n * 0.98))
                mr.append(r_n * (0.50 if k < nseg else 0.30))
            tube(cid + "_neckmane", pose, mp, mr, m2, seg=12)
    if sp.get("snout_side"):
        hx, hz = rx * 0.95 + hr * 0.6, z + 0.05
    head = empty(cid + "_head_rig", pose, (hx, 0, hz))
    if sp.get("snout_side"):
        sphere(cid + "_head", head, (0, 0, 0), hr, material=m_face, seg=28)
    else:   # a round cartoon head with full cheeks
        cartoon_head(cid + "_head", head, (0, 0, 0), hr, m_face, seg=32, cheeks=0.07, jaw=0.05)
    if sp.get("wool"):
        for k, (dx, dz) in enumerate(((-0.45, 0.8), (0.0, 0.95), (0.45, 0.8))):
            sphere(f"{cid}_woolcap{k}", head, (dx * hr, 0.05 * hr, dz * hr), hr * 0.38, material=m1, seg=12)
    if sp.get("mane") and not sp.get("neck"):
        ellipsoid(cid + "_mane", head, (0, 0.10 * hr, 0), (hr * 1.40, hr * 0.7, hr * 1.40), m2, 28)
        m_mane2 = mat(shade(c2, 1.18))
        for k in range(14):   # a fluffy scalloped edge round the face
            a = 2 * math.pi * k / 14
            sphere(f"{cid}_manepuff{k}", head, (math.cos(a) * hr * 1.32, 0.12 * hr, math.sin(a) * hr * 1.28), hr * 0.36,
                   (1, 0.75, 1), m2 if k % 2 else m_mane2, 14)

    m_nose = mat((0.07, 0.05, 0.05), gloss=0.12) if PBR else mat((0.08, 0.06, 0.06), flat=True)
    if sp.get("snout_side"):
        eyes = empty(cid + "_eye_rig", head, (0, 0, hr * 0.85))
        mw, mi, mp, ms = eye_mats(sp.get("eyec"))
        for side, y in (("L", -hr * 0.45), ("R", hr * 0.45)):
            sphere(f"{cid}_eyebump_{side}", eyes, (0, y, 0), hr * 0.34, material=m1, seg=14)
        cartoon_eyes(cid, eyes, {"L": (0.02, -hr * 0.74, 0.07), "R": (0.02, hr * 0.20, 0.07)}, hr * 0.26, hr * 0.14,
                     mw, mi, mp, ms)
        ellipsoid(cid + "_snout", head, (hr * 1.3, 0, -hr * 0.2), (hr * 1.5, hr * 0.6, hr * 0.35), m1, 20)
        for i in range(5):
            cone(f"{cid}_tooth{i}", head, (hr * (0.4 + 0.45 * i), -hr * 0.58, -hr * 0.42), 0.025, 0.0, 0.06, mat(WHITE),
                 rot=(math.pi, 0, 0), seg=6, ink=0)
        mouth = empty(cid + "_mouth_rig", head, (hr * 1.2, -hr * 0.45, -hr * 0.45))
        ellipsoid(cid + "_mouth", mouth, (0, 0, 0), (hr * 0.9, 0.03, 0.05), mat(MOUTH_C, flat=True), 12, ink=0)
    else:
        eyes = _face_parts(cid, head, hr, -hr * 0.80, hr * 0.22, hr * 0.37, hr * 0.27, sp.get("eyec"))
        sx, sy, sz = [v * 1.12 for v in sp.get("snout", (0.12, 0.1, 0.09))]
        snout_c = mat(sp["snout_c"]) if sp.get("snout_c") else (m2 if sp.get("belly") else m1)
        mz = 0.0
        if sp.get("muzzle"):   # camel: a long face - the muzzle hangs well below the eyes
            mz = -hr * sp["muzzle"]
            ellipsoid(cid + "_muzzle", head, (0, -hr * 0.30, -hr * 0.30 + mz * 0.75), (hr * 0.70, hr * 0.80, hr * 0.95), m1, 24)
            for side, ex_ in ():   # heavy sleepy eyelids
                ellipsoid(f"{cid}_lid_{side}", eyes, (ex_, -hr * 0.84, hr * 0.21), (hr * 0.30, hr * 0.17, hr * 0.13), m1, 14,
                          ink=0)
        ellipsoid(cid + "_snout", head, (0, -hr * 0.78, -hr * 0.28 + mz), (sx, sy, sz), snout_c, 20)
        if sp.get("pigsnout"):   # a flat round pig snout with two nostrils
            sy0 = -hr * 0.78 - sy * 0.80
            cylinder(cid + "_pigsnout", head, (0, sy0, -hr * 0.22), sx * 0.85, 0.10, rot=(math.pi / 2, 0, 0),
                     material=mat(shade(hex_rgb(sp.get("snout_c") or c1), 1.06)), seg=20)
            for sxn in (-1, 1):
                ellipsoid(f"{cid}_nostril{sxn}", head, (sxn * sx * 0.33, sy0 - 0.05, -hr * 0.22), (sx * 0.16, 0.012, sx * 0.24),
                          mat((0.45, 0.16, 0.22), flat=True), 10, ink=0)
        elif sp.get("puffs"):
            # the classic cartoon muzzle: two round puffy cheeks under a big shiny nose, the mouth tucked beneath
            pr = max(sx, sz) * 0.62
            py_ = -hr * 0.80 - sy * 0.55
            m_puff = m2 if sp.get("belly") else mat(shade(hex_rgb(sp.get("snout_c") or c1), 1.14))
            for sxn in (-1, 1):
                sphere(f"{cid}_puff{sxn}", head, (sxn * pr * 0.78, py_, -hr * 0.34), pr, (1.0, 0.85, 0.85), m_puff, 18)
            ellipsoid(cid + "_nose", head, (0, py_ - pr * 0.72, -hr * 0.20), (sx * 0.48, sy * 0.30, sz * 0.38), m_nose, 16, ink=0)
            mouth = empty(cid + "_mouth_rig", head, (0, py_ - pr * 0.25, -hr * 0.34 - pr * 0.80))
        else:
            ellipsoid(cid + "_nose", head, (0, -hr * 0.78 - sy * 0.92, -hr * 0.18 + mz), (sx * 0.42, sy * 0.28, sz * 0.36),
                      m_nose, 14, ink=0)
        if not sp.get("puffs"):
            mouth = empty(cid + "_mouth_rig", head, (0, -hr * 0.80 - sy * 0.55, -hr * 0.28 - sz * 0.85 + mz))
        ellipsoid(cid + "_mouth", mouth, (0, 0, 0), (sx * 0.6, 0.03, sz * 0.5), mat(MOUTH_C, flat=True), 12, ink=0)
        if sp.get("whiskers"):   # thin curved whiskers from the muzzle puffs
            m_wh = mat(DARK, flat=True) if c1[0] > 0.5 else mat(WHITE, flat=True)
            py_ = -hr * 0.80 - sy * 0.55
            for sxn in (-1, 1):
                for k, dz in enumerate((0.05, -0.02)):
                    x0 = sxn * max(sx, sz) * 0.75
                    tube(f"{cid}_whisk{sxn}{k}", head, [(x0, py_ - 0.03, -hr * 0.30 + dz), (x0 + sxn * 0.07, py_ - 0.04, -hr * 0.28 + dz * 1.4),
                                                         (x0 + sxn * 0.14, py_ - 0.03, -hr * 0.30 + dz * 2.0)],
                         [0.006, 0.005, 0.003], m_wh, seg=6, ink=0)

    ears = sp.get("ears")
    m_earin = mat(hex_rgb("#efa3a6"))
    for sxn in (-1, 1):
        if ears == "point":
            cone(f"{cid}_ear{sxn}", head, (sxn * hr * 0.55, 0, hr * 0.85), hr * 0.30, 0.0, hr * 0.6, m1, rot=(0, sxn * 0.35, 0), seg=16)
            GROUP[-1].scale = (1, 0.5, 1)      # a flat cartoon ear
            cone(f"{cid}_earin{sxn}", head, (sxn * hr * 0.54, -hr * 0.09, hr * 0.81), hr * 0.18, 0.0, hr * 0.44, m_earin,
                 rot=(0, sxn * 0.35, 0), seg=12, ink=0)
            GROUP[-1].scale = (1, 0.4, 1)
        elif ears == "tall":   # wolf: tall pointed ears with a pale inside
            cone(f"{cid}_ear{sxn}", head, (sxn * hr * 0.52, 0, hr * 0.98), hr * 0.30, 0.0, hr * 0.85, m1, rot=(0, sxn * 0.28, 0), seg=12)
            cone(f"{cid}_earin{sxn}", head, (sxn * hr * 0.52, -hr * 0.12, hr * 0.92), hr * 0.16, 0.0, hr * 0.58, m2,
                 rot=(0, sxn * 0.28, 0), seg=10, ink=0)
        elif ears == "flop":
            ellipsoid(f"{cid}_ear{sxn}", head, (sxn * hr * 0.92, 0.02, hr * 0.05), (hr * 0.22, hr * 0.14, hr * 0.55), m2 if sp.get("belly") else m1,
                      16, rot=(0, sxn * 0.25, 0))
        elif ears == "side":
            ellipsoid(f"{cid}_ear{sxn}", head, (sxn * hr * 1.05, 0.02, hr * 0.35), (hr * 0.38, hr * 0.12, hr * 0.17), m_face, 16,
                      rot=(0, sxn * -0.3, 0))
            ellipsoid(f"{cid}_earin{sxn}", head, (sxn * hr * 1.10, -hr * 0.06, hr * 0.36), (hr * 0.26, hr * 0.07, hr * 0.10),
                      m_earin, 12, rot=(0, sxn * -0.3, 0), ink=0)
        elif ears == "round":
            sphere(f"{cid}_ear{sxn}", head, (sxn * hr * 0.68, 0.02, hr * 0.78), hr * 0.27, (1, 0.5, 1), m1, 18)
            sphere(f"{cid}_earin{sxn}", head, (sxn * hr * 0.68, -hr * 0.09, hr * 0.76), hr * 0.16, (1, 0.35, 1),
                   m2 if sp.get("mane") else m_earin, 14, ink=0)
        elif ears == "long":
            ellipsoid(f"{cid}_ear{sxn}", head, (sxn * hr * 0.35, 0.02, hr * 1.35), (hr * 0.2, hr * 0.1, hr * 0.7), m1, 16,
                      rot=(0, sxn * 0.15, 0))
            ellipsoid(f"{cid}_earin{sxn}", head, (sxn * hr * 0.35, -hr * 0.08, hr * 1.35), (hr * 0.11, hr * 0.04, hr * 0.55), m2, 12,
                      rot=(0, sxn * 0.15, 0), ink=0)
        elif ears == "elephant":
            ellipsoid(f"{cid}_ear{sxn}", head, (sxn * hr * 1.05, 0.10, hr * 0.05), (hr * 0.75, hr * 0.10, hr * 0.85), m1, 20)

    horns = sp.get("horns")
    if horns:
        for sxn in (-1, 1):
            if horns == "short":
                cone(f"{cid}_horn{sxn}", head, (sxn * hr * 0.6, 0, hr * 0.85), 0.05, 0.0, 0.22, mat((0.95, 0.90, 0.78)),
                     rot=(0, sxn * 0.7, 0), seg=10)
            elif horns == "curved":   # buffalo: thick horns sweeping out, back and up in a crescent
                m_horn = mat(hex_rgb(sp.get("hornc") or "#4a4440"))
                pts = [(0.45, 0.02, 0.58), (0.95, 0.10, 0.66), (1.45, 0.28, 0.76), (1.85, 0.52, 0.98), (2.00, 0.72, 1.32),
                       (1.88, 0.80, 1.62)]
                rads = [0.20, 0.18, 0.15, 0.12, 0.08, 0.025]
                tube(f"{cid}_horn{sxn}", head, [(sxn * px * hr, py * hr, pz * hr) for px, py, pz in pts],
                     [r * hr for r in rads], m_horn, seg=12)
            else:
                cone(f"{cid}_horn{sxn}", head, (sxn * hr * 0.35, 0.10, hr * 0.95), 0.05, 0.0, 0.30, mat((0.70, 0.62, 0.50)),
                     rot=(0.9, sxn * 0.2, 0), seg=10)
    if sp.get("antlers"):
        for sxn in (-1, 1):
            cylinder(f"{cid}_antler{sxn}", head, (sxn * hr * 0.45, 0, hr * 1.25), 0.025, 0.55, rot=(0, sxn * 0.45, 0),
                     material=mat((0.6, 0.45, 0.3)))
            cylinder(f"{cid}_antlerb{sxn}", head, (sxn * hr * 0.75, 0, hr * 1.35), 0.02, 0.3, rot=(0, -sxn * 0.4, 0),
                     material=mat((0.6, 0.45, 0.3)))
    if sp.get("beard"):
        cone(cid + "_goatee", head, (0, -hr * 0.7, -hr * 0.75), 0.0, 0.07, 0.22, m2, seg=10)
    if sp.get("trunk"):
        tr = empty(cid + "_trunk_rig", head, (0, -hr * 0.85, -hr * 0.15))
        # a soft trunk hanging down and curling up a little at the tip, wrinkle rings on it
        tpts = [tuple(p) for p in catmull_pts([Vector(p) for p in ((0, 0, 0), (0, -0.10, -0.30), (0, -0.10, -0.62),
                                                                     (0, -0.18, -0.84), (0, -0.30, -0.86))], 4)]
        nt_ = len(tpts)
        trads = [0.17 - 0.10 * (k / (nt_ - 1)) for k in range(nt_)]
        tube(cid + "_trunk", tr, tpts, trads, m1, seg=18)
        torus(cid + "_trunktip", tr, tpts[-1], trads[-1] * 0.9, 0.022, rot=(math.pi / 2, 0, 0), material=m1, ink=0)
        m_wr = mat(shade(c1, 0.82))
        for k in range(3, nt_ - 4, 2):
            d = Vector(tpts[k + 1]) - Vector(tpts[k - 1])
            torus(f"{cid}_trunkring{k}", tr, tpts[k], trads[k] * 0.98, 0.008, rot=tuple(d.to_track_quat("Z", "Y").to_euler()),
                  material=m_wr, ink=0)
    if sp.get("tusks"):
        for sxn in (-1, 1):
            cone(f"{cid}_tusk{sxn}", head, (sxn * hr * 0.32, -hr * 0.85, -hr * 0.45), 0.055, 0.0, 0.38, mat(WHITE),
                 rot=(math.pi - 0.5, 0, 0), seg=10)

    # tail (pivot at the back)
    tail = empty(cid + "_tail_rig", pose, (-rx * 0.95, 0, z + rz * 0.35))
    t = sp.get("tail")
    def curve(pts, n=4):
        return [tuple(p) for p in catmull_pts([Vector(p) for p in pts], n)]

    if t == "up":        # dog: a happy tail curving up
        pts = curve([(0, 0, 0), (-0.14, 0, 0.10), (-0.20, 0, 0.26), (-0.16, 0, 0.40)])
        tube(cid + "_tail", tail, pts, [0.05 - 0.035 * (k / (len(pts) - 1)) for k in range(len(pts))], m1, seg=12)
    elif t == "long":    # cat / tiger: a long S-curved tail
        pts = curve([(0, 0, 0), (-0.22, 0, 0.06), (-0.40, 0, 0.24), (-0.44, 0, 0.48), (-0.34, 0, 0.62)])
        tube(cid + "_tail", tail, pts, [0.048 - 0.018 * (k / (len(pts) - 1)) for k in range(len(pts))], m1, seg=12)
        if sp.get("stripes"):
            sphere(cid + "_tailtip", tail, pts[-1], 0.034, material=mat(DARK), seg=12)
            for k in (len(pts) // 3, 2 * len(pts) // 3):
                torus(f"{cid}_tailring{k}", tail, pts[k], 0.042, 0.010, rot=(0, math.pi / 2, 0), material=mat(DARK), ink=0)
    elif t == "tuft":    # cow, lion: a hanging tail with a tuft at the end
        pts = curve([(0, 0, 0), (-0.10, 0, -0.18), (-0.13, 0, -0.42), (-0.16, 0, -0.60)])
        tube(cid + "_tail", tail, pts, [0.034 - 0.012 * (k / (len(pts) - 1)) for k in range(len(pts))], m1, seg=10)
        ellipsoid(cid + "_tailtip", tail, (-0.17, 0, -0.66), (0.075, 0.075, 0.13), m2 if not sp.get("spots") else mat(DARK), 14)
    elif t == "bushy":   # fox, wolf: a big fluffy tail with a pale tip
        pts = curve([(0, 0, 0), (-0.22, 0, -0.04), (-0.46, 0, 0.02), (-0.66, 0, 0.14)])
        npt = len(pts)
        tube(cid + "_tail", tail, pts, [0.05 + 0.10 * math.sin(math.pi * min(1.0, k / (npt - 1)) ** 0.8) for k in range(npt)],
             m1, seg=16)
        sphere(cid + "_tailtip", tail, (-0.66, 0, 0.14), 0.085, (1.25, 1, 1), mat(WHITE), 14)
    elif t == "puff":
        sphere(cid + "_tail", tail, (-0.04, 0, 0.02), 0.11, material=mat(WHITE), seg=14)
    elif t == "hair":
        cone(cid + "_tail", tail, (-0.15, 0, -0.38), 0.12, 0.05, 0.75, m2, rot=(0, 0.35, 0), seg=12)
    elif t == "croc":
        cone(cid + "_tail", tail, (-0.55, 0, -0.08), 0.20, 0.0, 1.2, m1, rot=(0, -math.pi / 2, 0), seg=16)
        GROUP[-1].scale = (1, 1, 1)
    elif t in ("short", "thin"):
        pts = curve([(0, 0, 0), (-0.08, 0, -0.08), (-0.11, 0, -0.24)])
        tube(cid + "_tail", tail, pts, [0.034 - 0.02 * (k / (len(pts) - 1)) for k in range(len(pts))], m1, seg=10)
    elif t == "curly":   # pig: a little corkscrew tail
        torus(cid + "_tail", tail, (-0.10, 0, 0.04), 0.065, 0.022, rot=(math.pi / 2, 0, 0), material=m1, seg=20)
        cylinder(cid + "_tailbase", tail, (-0.03, 0, 0.0), 0.022, 0.08, rot=(0, -1.2, 0), material=m1, seg=8, ink=0)

    height = size * (hz + hr * (1.6 if sp.get("antlers") or ears == "long" else 1.1))
    return dict(kind="quad", id=cid, root=root, pose=pose, head=head, eyes=eyes, mouth=mouth, legs=legs, tail=tail,
                trunk=None, size=size, swing_k=sp.get("swing", 1.0), height=height, width=size * rx * 2.3 + 0.3,
                sitctl=ctl, sit=sit, lie=lie, sit_style=sit_style, meshes=list(GROUP))


def build_bird(cid, spec):
    sp = BIRDS.get(spec.get("base"), BIRDS["crow"])
    size = clamp(float(spec.get("size") or 1.0), 0.4, 2.5) * 1.6
    L = sp["len"]
    c1 = hex_rgb(spec.get("top") or sp["c1"])
    c2 = hex_rgb(spec.get("accent") or sp["c2"])
    m1, m2, mb = mat(c1), mat(c2), mat(hex_rgb(sp["beak"]))
    m_head = mat(hex_rgb(sp["headc"])) if sp.get("headc") else m1
    m_leg = mat(hex_rgb(sp["legc"])) if sp.get("legc") else mat((0.9, 0.55, 0.15))
    m_tail = mat(hex_rgb(sp["tailc"])) if sp.get("tailc") else m1
    GROUP.clear()
    CUR["ink"] = 0.012
    root = empty(cid + "_root", None, (0, 0, 0))
    root.scale = (size, size, size)
    blob_shadow(cid + "_shadow", root, L * 0.9, L * 0.6)
    pose = empty(cid + "_pose", root, (0, 0, 0))
    legk = sp.get("legk", 1.0)
    leg_h = L * 0.75 * legk
    bz = leg_h + L * 0.6
    # a plump egg-shaped body (fuller at the chest), one smooth mesh
    if sp.get("owl"):
        loft_x(cid + "_body", pose, (0, 0, bz), (L * 0.9, L * 0.72, L * 0.95), lambda u: body_prof(u, 2.2, front=0.04), m1, 28,
               rot=(0, -math.pi / 2 + 0.12, 0))
    else:
        loft_x(cid + "_body", pose, (0, 0, bz), (L * 1.02, L * 0.68, L * 0.74), lambda u: body_prof(u, 2.2, chest=0.06, front=0.10),
               m1, 28, rot=(0, -0.25, 0))
    ellipsoid(cid + "_breast", pose, (L * 0.25, -L * 0.3, bz - L * 0.1), (L * 0.6, L * 0.42, L * 0.55), m2, 18, ink=0)
    leg_r = 0.018 if legk < 1.5 else 0.015
    for i, x in enumerate((-L * 0.18, L * 0.18)):
        if legk > 1.5:   # long-legged wader: a backward-bending ankle half way
            mid = (x - 0.03, 0, leg_h * 0.55)
            tube(f"{cid}_leg{i}", pose, [(x, 0, leg_h + 0.04), mid, (x, 0, 0.03)], [leg_r * 1.15, leg_r, leg_r * 0.9], m_leg, seg=8)
            sphere(f"{cid}_knee{i}", pose, mid, leg_r * 1.7, material=m_leg, seg=10, ink=0)
        else:
            tube(f"{cid}_leg{i}", pose, [(x, 0, leg_h + 0.04), (x, 0, 0.03)], [leg_r * 1.4, leg_r], m_leg, seg=8)
        # three toes forward and one back
        for k, a in enumerate((-0.55, 0.0, 0.55)):
            limb(f"{cid}_toe{i}{k}", pose, (x, 0, 0.025), (x + 0.075 * math.cos(a), 0.075 * math.sin(a), 0.012),
                 leg_r * 0.9, leg_r * 0.45, m_leg, seg=8, ink=0)
        limb(f"{cid}_toeb{i}", pose, (x, 0, 0.025), (x - 0.045, 0, 0.012), leg_r * 0.8, leg_r * 0.4, m_leg, seg=8, ink=0)
    hr = L * (0.75 if sp.get("owl") else 0.55) * sp.get("headk", 1.0) * 1.12
    hx, hz = (L * 0.15, bz + L * 0.85) if sp.get("owl") else (L * 0.85, bz + L * 0.6)
    neckk = sp.get("neckk", 0.0)
    if neckk and not sp.get("owl"):
        # a long (crane) or bare (vulture) neck from the chest up to the head
        m_neck = m_head if sp.get("ruff") else m1
        hx, hz = L * 1.0, bz + L * (0.55 + 0.75 * neckk)
        p0 = (L * 0.62, 0, bz + L * 0.30)
        p1 = (L * 1.18, 0, bz + L * (0.45 + 0.38 * neckk))
        p2 = (hx - hr * 0.1, 0, hz - hr * 0.5)
        v0, v1, v2 = Vector(p0), Vector(p1), Vector(p2)
        npt = 10
        curve = [tuple(v0 * (1 - u) ** 2 + v1 * 2 * u * (1 - u) + v2 * u * u) for u in [k / npt for k in range(npt + 1)]]
        tube(cid + "_neck", pose, curve, [L * (0.24 - 0.11 * (k / npt) ** 0.6) for k in range(npt + 1)], m_neck, seg=14)
    if sp.get("ruff"):   # vulture: a fluffy pale collar round the bottom of the bare neck
        for k in range(7):
            ang = 2 * math.pi * k / 7
            sphere(f"{cid}_ruff{k}", pose, (L * 0.66 + L * 0.20 * math.cos(ang), L * 0.30 * math.sin(ang), bz + L * 0.42),
                   L * 0.17, material=mat(hex_rgb(sp["ruff"])), seg=10)
    if sp.get("collar"):   # pigeon: shiny green-purple neck
        ellipsoid(cid + "_collar", pose, (L * 0.72, 0, bz + L * 0.38), (L * 0.36, L * 0.44, L * 0.30), mat(hex_rgb(sp["collar"])),
                  16, rot=(0, 0.5, 0), ink=0)
    head = empty(cid + "_head_rig", pose, (hx, 0, hz))
    sphere(cid + "_head", head, (0, 0, 0), hr, material=m_head, seg=20)
    m_white, m_pupil = mat(WHITE, flat=True), mat((0.05, 0.04, 0.04), flat=True)
    if sp.get("owl"):
        for sxn in (-1, 1):
            sphere(f"{cid}_disc{sxn}", head, (sxn * hr * 0.38, -hr * 0.72, hr * 0.05), hr * 0.42, (1, 0.4, 1), m2, 16, ink=0)
            cone(f"{cid}_tuft{sxn}", head, (sxn * hr * 0.6, 0, hr * 0.9), hr * 0.2, 0.0, hr * 0.5, m1, rot=(0, sxn * 0.4, 0), seg=8)
        eyes = _face_parts(cid, head, hr, -hr * 0.80, hr * 0.08, hr * 0.38, hr * 0.29, sp.get("eyec"))
        mouth = empty(cid + "_mouth_rig", head, (0, -hr * 0.95, -hr * 0.30))
        cone(cid + "_beak", head, (0, -hr * 0.98, -hr * 0.22), hr * 0.12, 0.0, hr * 0.3, mb, rot=(math.pi, 0, 0), seg=10)
    else:
        eyes = empty(cid + "_eye_rig", head, (hr * 0.25, 0, hr * 0.22))
        mw, mi, mp, ms = eye_mats(sp.get("eyec") or "#3a2416")
        # big round cartoon eyes on the sides of the head (the near one faces the camera)
        cartoon_eyes(cid, eyes, {"L": (0.0, -hr * 0.86, 0.0), "R": (0.0, hr * 0.86, 0.0)}, hr * 0.34, hr * 0.17,
                     mw, mi, mp, ms, side_view=True)
        for side, y in (("L", -hr * 0.80), ("R", hr * 0.80)):
            if sp.get("patch"):   # myna: bare yellow skin round the eye
                ellipsoid(f"{cid}_patch_{side}", eyes, (-hr * 0.08, y * 1.05, -hr * 0.05), (hr * 0.50, hr * 0.14, hr * 0.46),
                          mat(hex_rgb(sp["patch"])), 12, ink=0)
            if sp.get("brow"):   # eagle: a stern brow over the eye
                ellipsoid(f"{cid}_brow_{side}", eyes, (hr * 0.05, y * 1.05, hr * 0.26), (hr * 0.40, hr * 0.12, hr * 0.12),
                          m_head, 10, rot=(0, 0.25, 0), ink=0)
        if sp.get("flatbeak"):
            ellipsoid(cid + "_beak", head, (hr * 1.05, 0, -hr * 0.18), (hr * 0.55, hr * 0.32, hr * 0.12), mb, 12)
        elif sp.get("hook"):   # eagle / vulture: a strong hooked beak
            cone(cid + "_beak", head, (hr * 1.05, 0, -hr * 0.02), hr * 0.36, hr * 0.10, hr * 0.6, mb, rot=(0, math.pi / 2, 0), seg=12)
            cone(cid + "_beakhook", head, (hr * 1.36, 0, -hr * 0.16), hr * 0.12, 0.0, hr * 0.32, mb, rot=(0, math.pi - 0.55, 0), seg=10)
        else:
            # a smooth two-part beak: the upper half curving down a little to its tip, a smaller lower half under it
            bk = sp.get("beakk", 1.0)
            ln_ = hr * 0.80 * bk
            up = [(hr * 0.66 + ln_ * u, 0, hr * (0.04 - 0.12 * u * u)) for u in (0.0, 0.35, 0.7, 1.0)]
            tube(cid + "_beak", head, up, [hr * 0.27, hr * 0.20, hr * 0.11, hr * 0.015], mb, seg=12)
            lo = [(hr * 0.66 + ln_ * 0.8 * u, 0, hr * (-0.13 - 0.03 * u)) for u in (0.0, 0.5, 1.0)]
            tube(cid + "_beaklow", head, lo, [hr * 0.17, hr * 0.10, hr * 0.012], mat(shade(hex_rgb(sp["beak"]), 0.85)), seg=10)
        mouth = empty(cid + "_mouth_rig", head, (hr * 0.95, 0, -hr * 0.22))
        ellipsoid(cid + "_mouth", mouth, (0, 0, 0), (hr * 0.35, hr * 0.15, hr * 0.12), mat(MOUTH_C, flat=True), 10, ink=0)
    if sp.get("throat"):   # kingfisher: white throat
        ellipsoid(cid + "_throat", head, (hr * 0.35, 0, -hr * 0.55), (hr * 0.55, hr * 0.80, hr * 0.38), mat(hex_rgb(sp["throat"])),
                  12, ink=0)
    if sp.get("cap"):      # crane: red crown
        ellipsoid(cid + "_cap", head, (hr * 0.05, 0, hr * 0.72), (hr * 0.55, hr * 0.62, hr * 0.38), mat(hex_rgb(sp["cap"])), 12, ink=0)
    if sp.get("comb"):
        for i in range(3):
            sphere(f"{cid}_comb{i}", head, (hr * (0.3 - 0.3 * i), 0, hr * 1.0), hr * 0.22, material=m2, seg=10)
        ellipsoid(cid + "_wattle", head, (hr * 0.75, 0, -hr * 0.6), (hr * 0.15, hr * 0.1, hr * 0.25), m2, 10)
    if sp.get("crest"):
        for i in range(3):
            cylinder(f"{cid}_crest{i}", head, ((i - 1) * hr * 0.25, 0, hr * 1.25), 0.008, hr * 0.6, material=m1, ink=0)
            sphere(f"{cid}_crestb{i}", head, ((i - 1) * hr * 0.25, 0, hr * 1.55), hr * 0.1, material=m2, seg=8, ink=0)
    tail = empty(cid + "_tail_rig", pose, (-L * 0.85, 0, bz + L * 0.05))
    if sp.get("fan"):
        for i in range(11):
            a = math.radians(15 + 150 * i / 10)
            ln = L * 3.0
            fx, fz = -math.cos(a) * ln * 0.5 * 0.35, math.sin(a) * ln * 0.5
            ellipsoid(f"{cid}_feather{i}", tail, (fx - L * 0.2, 0.1, fz), (L * 0.32, 0.02, ln * 0.5), m2, 12,
                      rot=(0, -(math.pi / 2 - a) * 0.75, 0))
            sphere(f"{cid}_feye{i}", tail, (fx * 1.9 - L * 0.2, 0.06, fz * 1.85), L * 0.13, (1, 0.3, 1.2), mat((0.15, 0.25, 0.75)), 10, ink=0)
            GROUP[-1].location = (-math.cos(a) * ln * 0.33 - L * 0.2, 0.06, math.sin(a) * ln * 0.88)
    elif sp.get("longtail"):
        ellipsoid(cid + "_tail", tail, (-L * 0.7, 0, -L * 0.25), (L * 0.9, L * 0.12, L * 0.18), m1, 12, rot=(0, -0.35, 0))
    else:   # three tail feathers fanned out a little
        for k, (ang, lk) in enumerate(((-0.12, 1.0), (-0.32, 0.92), (0.08, 0.86))):
            ellipsoid(f"{cid}_tail{'' if k == 0 else k}", tail, (-L * 0.38 * lk, (k - 1) * L * 0.06, L * 0.05 + ang * L * 0.25),
                      (L * 0.52 * lk, L * 0.12, L * 0.085), m_tail if k != 1 else mat(shade(hex_rgb(sp.get("tailc") or sp["c1"]), 0.86)),
                      14, rot=(0, -0.3 + ang, 0))
    wings = []
    m_tip = mat(hex_rgb(sp["wingtip"])) if sp.get("wingtip") else mat(shade(c1, 0.82))
    m_cov = mat(shade(c1, 1.12))
    for sxn in (-1, 1):
        pv = empty(f"{cid}_wing_rig{sxn}", pose, (-L * 0.1, sxn * L * 0.62, bz + L * 0.25))
        # a feathered wing: a rounded inner wing, a lighter row of coverts and long flight feathers at the end
        ellipsoid(f"{cid}_wing{sxn}", pv, (-L * 0.16, 0, L * 0.32), (L * 0.48, L * 0.07, L * 0.32), m1, 18)
        ellipsoid(f"{cid}_wingcov{sxn}", pv, (-L * 0.06, -sxn * L * 0.012, L * 0.24), (L * 0.34, L * 0.06, L * 0.20), m_cov, 14,
                  ink=0)
        for k in range(4):
            ellipsoid(f"{cid}_wingtip{sxn}{k}", pv, (-L * (0.50 + 0.07 * k), sxn * L * 0.005 * k, L * (0.50 - 0.08 * k)),
                      (L * 0.30, L * 0.045, L * 0.075), m_tip if k % 2 == 0 else m1, 12, rot=(0, -0.35 - 0.18 * k, 0),
                      ink=0.006)
        pv.rotation_euler = (-sxn * 2.75, 0, 0)
        wings.append((pv, sxn))
    height = size * max(hz + hr, (bz + L * 2.9) if sp.get("fan") else 0)
    return dict(kind="bird", id=cid, root=root, pose=pose, head=head, eyes=eyes, mouth=mouth, wings=wings, tail=tail,
                size=size, height=height, width=size * L * 2.4 + 0.3, meshes=list(GROUP))


def build_snake(cid, spec):
    """A cobra (not a four-legged animal): a long body of overlapping round segments lying on the ground in
    S-curves, the front third raised up with the hood spread and the face to the camera.
    Rig: rise (the raised neck; turns forward to strike), hood (scale x = how far it is spread), segs (each ground
    segment is keyed sideways for the slither wave)."""
    sp = SNAKES.get(spec.get("base"), SNAKES["snake"])
    size = clamp(float(spec.get("size") or 1.0), 0.4, 2.5) * sp.get("scale", 1.0)
    c1 = hex_rgb(spec.get("top") or sp["c1"])
    c2 = hex_rgb(spec.get("accent") or sp["c2"])
    m1, m2, m_band = mat(c1), mat(c2), mat(hex_rgb(sp.get("band") or shade(c1, 1.3)))
    GROUP.clear()
    CUR["ink"] = 0.010
    root = empty(cid + "_root", None, (0, 0, 0))
    root.scale = (size, size, size)
    pose = empty(cid + "_pose", root, (0, 0, 0))
    front, length, lam, amp = 0.62, 1.75, 0.95, 0.20
    blob_shadow(cid + "_shadow", root, 1.0, 0.32)
    if GROUP and GROUP[-1].name.startswith(cid + "_shadow"):
        GROUP[-1].location.x = front - length / 2

    def radius(u):   # u = 0 at the neck .. 1 at the tail tip
        return 0.082 * (1 - u) ** 0.8 + 0.012

    def wave(x):
        k = min(1.0, (front - x) / 0.35)
        return amp * k * math.sin(2 * math.pi * (x - front) / lam)

    segs = []
    x, i = front, 0
    while x > front - length:
        u = (front - x) / length
        r = radius(u)
        y = wave(x)
        dy = (wave(x - 0.01) - y) / -0.01
        ob = sphere(f"{cid}_seg{i}", pose, (x, y, r * 0.85), r, (1.3, 1.0, 0.85), m_band if i % 4 == 3 else m1, 14,
                    rot=(0, 0, math.atan(dy)))
        segs.append((ob, x, y, r * 0.85))
        x -= max(0.022, r * 0.95)
        i += 1
    # the raised front: a quarter circle up from the ground, then straight up to the head
    rise_x, rise_z = front + 0.04, 0.07
    rise = empty(cid + "_rise", pose, (rise_x, 0, rise_z))
    R, up = 0.17, 0.40
    pts = []
    for k in range(6):
        a = (math.pi / 2) * k / 5
        pts.append((R * math.sin(a) - 0.02, R * (1 - math.cos(a))))
    for k in range(1, 6):
        pts.append((R - 0.02 - 0.02 * k / 5, R + up * k / 5))
    for k, (px, pz) in enumerate(pts):
        u = k / (len(pts) - 1)
        r = 0.082 - 0.012 * u
        sphere(f"{cid}_neck{k}", rise, (px, 0, pz), r, (1.0, 0.95, 1.0), m1, 14)
        if k >= 3:   # pale belly scales facing the camera
            ellipsoid(f"{cid}_belly{k}", rise, (px, -r * 0.62, pz), (r * 0.72, r * 0.45, r * 0.8),
                      m2 if k % 3 else m_band, 12, ink=0)
    top_x, top_z = pts[-1]
    hood = empty(cid + "_hood", rise, (top_x, 0.03, top_z - 0.08))
    ellipsoid(cid + "_hoodback", hood, (0, 0, 0), (0.24, 0.045, 0.30), m1, 24)
    ellipsoid(cid + "_hoodfront", hood, (0, -0.035, -0.02), (0.15, 0.02, 0.24), m2, 20, ink=0)
    for k, zz in enumerate((-0.16, -0.05, 0.06)):
        box(f"{cid}_hoodband{k}", hood, (0, -0.052, zz), (0.20 - 0.03 * abs(k - 1), 0.012, 0.025), m_band, ink=0)
    head = empty(cid + "_head_rig", rise, (top_x, -0.02, top_z + 0.10))
    ellipsoid(cid + "_head", head, (0, -0.03, 0.0), (0.105, 0.125, 0.075), m1, 20)
    ellipsoid(cid + "_jawline", head, (0, -0.06, -0.035), (0.085, 0.09, 0.035), m2, 14, ink=0)
    m_white, m_pupil = mat((0.96, 0.86, 0.30), flat=True), mat((0.05, 0.04, 0.04), flat=True)
    eyes = empty(cid + "_eye_rig", head, (0, 0, 0.035))
    for side, ex_ in (("L", -0.055), ("R", 0.055)):
        ellipsoid(f"{cid}_eye_{side}", eyes, (ex_, -0.105, 0), (0.028, 0.022, 0.026), m_white, 12, ink=0.005)
        ellipsoid(f"{cid}_pupil_{side}", eyes, (ex_, -0.124, 0), (0.008, 0.006, 0.022), m_pupil, 8, ink=0)
        sphere(f"{cid}_shine_{side}", eyes, (ex_ - 0.010, -0.128, 0.010), 0.0055, material=mat(WHITE, emit=True, strength=2.0),
               seg=8, ink=0)
    for side, nx in (("L", -0.025), ("R", 0.025)):
        sphere(f"{cid}_nostril_{side}", head, (nx, -0.152, 0.005), 0.007, material=m_pupil, seg=6, ink=0)
    mouth = empty(cid + "_mouth_rig", head, (0, -0.14, -0.035))
    ellipsoid(cid + "_mouth", mouth, (0, 0, 0), (0.05, 0.012, 0.012), mat(MOUTH_C, flat=True), 10, ink=0)
    tongue = empty(cid + "_tongue", head, (0, -0.15, -0.04))
    m_tongue = mat((0.85, 0.12, 0.20), flat=True)
    box(cid + "_tongue0", tongue, (0, -0.03, 0), (0.008, 0.06, 0.006), m_tongue, ink=0)
    for sxn in (-1, 1):
        box(f"{cid}_tongue{sxn}", tongue, (sxn * 0.008, -0.07, 0), (0.005, 0.03, 0.005), m_tongue, rot=(0, 0, sxn * 0.4), ink=0)
    tongue.scale = (1, 0.2, 1)
    height = size * (rise_z + top_z + 0.22)
    return dict(kind="snake", id=cid, root=root, pose=pose, head=head, eyes=eyes, mouth=mouth, tail=None, rise=rise,
                hood=hood, tongue=tongue, segs=segs, wave=(lam, amp, front), rise_x=rise_x, rise_z=rise_z,
                speed_k=0.8, size=size, height=height, width=size * (length + 0.3) * 0.9 + 0.3, meshes=list(GROUP))


# ============================================================================ your own 3D model (.glb / .gltf / .fbx)
MOUTH_KEYS = ("jawopen", "mouthopen", "mouth_open", "jaw_open", "viseme_aa", "v_aa", "aa", "mouth_a", "open")
BLINK_KEYS = ("eyeblink", "eyesclosed", "eyes_closed", "blink", "eyeblink_l", "eyeblink_r", "eyeblinkleft",
              "eyeblinkright", "eyes_blink", "eye_close")


def _drive_value(owner, path, src, ttype, expression):
    """owner.path (a shape key value ...) follows one transform of src through a simple expression"""
    try:
        d = owner.driver_add(path).driver
        d.type = "SCRIPTED"
        v = d.variables.new()
        v.name = "s"
        v.type = "TRANSFORMS"
        t = v.targets[0]
        t.id = src
        t.transform_type = ttype
        t.transform_space = "LOCAL_SPACE"
        d.expression = expression
        return True
    except Exception as e:
        log("shape key driver failed: %s" % e)
        return False


def _toonify(m):
    """an imported (realistic) material -> the toon look: its base colour (or colour texture) through the toon
    shading group into an emission, like mat() makes for the drawn characters"""
    try:
        nt = m.node_tree
        out = next((n for n in nt.nodes if n.type == "OUTPUT_MATERIAL"), None)
        bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if out is None:
            return
        g = nt.nodes.new("ShaderNodeGroup")
        g.node_tree = toon_group()
        em = nt.nodes.new("ShaderNodeEmission")
        if bsdf is not None:
            bc = bsdf.inputs["Base Color"]
            if bc.is_linked:
                nt.links.new(bc.links[0].from_socket, g.inputs[0])
            else:
                g.inputs[0].default_value = bc.default_value
        else:
            g.inputs[0].default_value = tuple(m.diffuse_color)
        nt.links.new(g.outputs[0], em.inputs["Color"])
        nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
    except Exception as e:
        log("toon look for %s skipped: %s" % (m.name, e))


def build_model_character(cid, spec):
    """Your own 3D model instead of the drawn body: imported, made the size of a drawn person, feet on the ground,
    centred, facing the camera. The whole model moves with the character (walks across, turns, jumps, falls, squash &
    stretch); an animation inside the file plays in a loop all video long; shape keys for an open mouth / closed eyes
    follow the lip-sync and the blinking; the head bone (Mixamo names) follows the head movements."""
    path = spec["model"]
    ext = os.path.splitext(path)[1].lower()
    before = set(bpy.data.objects)
    actions_before = set(bpy.data.actions)
    if ext in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=path)
    elif ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=path, automatic_bone_orientation=True)
    else:
        raise RuntimeError("unknown 3D model type " + ext)
    new = [o for o in bpy.data.objects if o not in before]
    for o in new:   # into the character collection (the importer puts them in the active one)
        o.name = "%s_model_%s" % (cid, o.name)
        for c in list(o.users_collection):
            c.objects.unlink(o)
        COLL.objects.link(o)
    # bone display shapes (the glTF importer adds one) and hidden helper meshes are not part of the character
    helpers = {pb.custom_shape for o in new if o.type == "ARMATURE" for pb in o.pose.bones if pb.custom_shape}
    for o in new:
        if o.type == "MESH" and (o in helpers or o.hide_render or o.hide_get()):
            o.hide_render = True
            o.hide_viewport = True
    meshes = [o for o in new if o.type == "MESH" and not o.hide_render]
    if not meshes:
        raise RuntimeError("the file has no 3D mesh in it")
    if not PBR:   # the cartoon types: flat toon shading like the drawn characters (keeping the model's colours / textures)
        done = set()
        for o in meshes:
            for slot in o.material_slots:
                if slot.material is not None and slot.material not in done:
                    done.add(slot.material)
                    _toonify(slot.material)
    arms = [o for o in new if o.type == "ARMATURE"]

    # the size of the model as it stands (deformed by its armature)
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    xs, ys, zs = [], [], []
    for o in meshes:
        eo = o.evaluated_get(dg)
        try:
            me = eo.to_mesh()
        except Exception:
            continue
        verts = me.vertices
        step = max(1, len(verts) // 4000)
        for vi in range(0, len(verts), step):
            p = eo.matrix_world @ verts[vi].co
            xs.append(p.x)
            ys.append(p.y)
            zs.append(p.z)
        eo.to_mesh_clear()
    if not zs or max(zs) - min(zs) < 1e-4:
        raise RuntimeError("the model has no height")
    h = max(zs) - min(zs)
    size = clamp(float(spec.get("size") or 1.0), 0.4, 2.5)
    k = CARTOON_MAN_H / h
    cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2

    GROUP.clear()
    CUR["ink"] = 0.0
    root = empty(cid + "_root", None, (0, 0, 0))
    root.scale = (size, size, size)
    blob_shadow(cid + "_shadow", root, 0.45 * (max(xs) - min(xs)) * k + 0.1, 0.42)
    pose = empty(cid + "_pose", root, (0, 0, 0))
    holder = empty(cid + "_model", pose, (0, 0, 0))
    for o in new:
        if o.parent is None:
            o.parent = holder
            o.matrix_parent_inverse.identity()
    holder.scale = (k, k, k)
    holder.location = (-cx * k, -cy * k, -min(zs) * k)
    for o in new:
        GROUP.append(o)
    for o in meshes:
        INK.append((o, 0.012))     # outlines in the toon / comic / storybook types, like the drawn characters

    # rigs the actions key (they move nothing on the model, except the head and the face below)
    head = empty(cid + "_head_rig", pose, (0, 0, CARTOON_MAN_H * 0.86))
    eyes = empty(cid + "_eye_rig", head, (0, 0, 0))
    mouth = empty(cid + "_mouth_rig", head, (0, 0, -0.2))
    mouth.scale = (1, 1, 0.22)
    arm_l = empty(cid + "_shoulder_L", pose, (-0.4, 0, 1.55))
    arm_r = empty(cid + "_shoulder_R", pose, (0.4, 0, 1.55))
    leg_l = empty(cid + "_hip_L", pose, (-0.16, 0, 0.78))
    leg_r = empty(cid + "_hip_R", pose, (0.16, 0, 0.78))

    # the animation inside the file, looping all video long (Mixamo: download it "In Place")
    acts = [a for a in bpy.data.actions if a not in actions_before]
    for arm in arms:
        ad = arm.animation_data
        act = ad.action if ad and ad.action else (acts[0] if acts else None)
        if act is None:
            continue
        if ad is None:
            ad = arm.animation_data_create()
        ad.action = None
        f0, f1 = act.frame_range
        length = max(1.0, f1 - f0)
        try:
            track = ad.nla_tracks.new()
            strip = track.strips.new(act.name, 1, act)
            strip.repeat = max(1.0, math.ceil(TOTAL / length) + 1)
            log("%s: playing the model's own animation '%s' (%d frames) in a loop" % (spec.get("name") or cid, act.name, length))
        except Exception as e:
            ad.action = act
            log("model animation loop failed (%s) - it plays once" % e)

    # the head bone follows the head rig (nods and tilts): Mixamo / common names
    for arm in arms:
        pb = next((b for b in arm.pose.bones if b.name.lower().split(":")[-1] in ("head", "head_jnt", "bip01_head", "def-head")), None)
        if pb is None:
            continue
        pb.rotation_mode = "XYZ"
        # head rig X (nod) -> bone X, rig Z (turn) -> bone Y (along the neck), rig Y (tilt) -> bone Z
        for i, (tt, ex) in enumerate((("ROT_X", "s"), ("ROT_Z", "s"), ("ROT_Y", "-s"))):
            try:
                d = pb.driver_add("rotation_euler", i).driver
                d.type = "SCRIPTED"
                v = d.variables.new()
                v.name = "s"
                v.type = "TRANSFORMS"
                v.targets[0].id = head
                v.targets[0].transform_type = tt
                v.targets[0].transform_space = "LOCAL_SPACE"
                d.expression = ex
            except Exception as e:
                log("head bone driver failed: %s" % e)
                break

    # face shape keys: open mouth <- lip-sync, closed eyes <- blinking
    n_mouth = n_blink = 0
    for o in meshes:
        keys = o.data.shape_keys
        if keys is None:
            continue
        for kb in keys.key_blocks[1:]:
            nm = kb.name.lower().replace(" ", "").replace(".", "_")
            if nm in MOUTH_KEYS and n_mouth < 4:
                if _drive_value(kb, "value", mouth, "SCALE_Z", "max(0, min(1, (s - 0.22) * 1.25))"):
                    n_mouth += 1
            elif nm in BLINK_KEYS:
                if _drive_value(kb, "value", eyes, "SCALE_Z", "max(0, min(1, (1 - s) * 1.1))"):
                    n_blink += 1
    log("%s: your 3D model (%s, %d mesh(es)%s%s%s)" % (
        spec.get("name") or cid, os.path.basename(path), len(meshes), ", rigged" if arms else ", not rigged",
        ", talking mouth" if n_mouth else ", no mouth shape key (no lip-sync)", ", blinking" if n_blink else ""))
    w = (max(xs) - min(xs)) * k
    return dict(kind="human", id=cid, root=root, pose=pose, head=head, eyes=eyes, mouth=mouth, brows=None, jaw=None,
                hover=None, arm_l=arm_l, arm_r=arm_r, leg_l=leg_l, leg_r=leg_r, tail=None, size=size, model=True,
                height=size * CARTOON_MAN_H * 1.04, width=size * max(0.9, min(w, 2.4)) + 0.35, meshes=list(GROUP),
                sit_z=0.0)


def build_character(cid, spec):
    base = spec.get("base", "boy")
    mp = spec.get("model")
    if mp and os.path.exists(mp) and base not in QUAD and base not in BIRDS and base not in SNAKES:
        try:
            return build_model_character(cid, spec)
        except Exception as e:   # a broken file -> the drawn character
            log("%s: your 3D model could not be used (%s) - the drawn character instead" % (spec.get("name") or cid, e))
            gone = [o for o in bpy.data.objects if o.name.startswith(cid + "_")]
            INK[:] = [(o, w) for o, w in INK if o not in gone]
            for ob in gone:
                try:
                    bpy.data.objects.remove(ob, do_unlink=True)
                except Exception:
                    pass
            GROUP.clear()
    if base in QUAD:
        return build_quad(cid, spec)
    if base in BIRDS:
        return build_bird(cid, spec)
    if base in SNAKES:
        return build_snake(cid, spec)
    if base == "ghost":
        return build_ghost(cid, spec)
    bp = spec.get("bodyParts")
    if bp and os.path.exists(bp):
        try:
            ch = build_photo_human(cid, spec)
            log("%s: the real person from the whole-body photo" % (spec.get("name") or cid))
            return ch
        except Exception as e:  # unusable pieces -> the drawn character
            log("%s: the whole-body photo could not be used (%s) - cartoon body instead" % (spec.get("name") or cid, e))
            for ob in list(GROUP):
                try:
                    bpy.data.objects.remove(ob, do_unlink=True)
                except Exception:
                    pass
            GROUP.clear()
    return build_human(cid, spec)


# ============================================================================ the real person from a whole-body photo
_PHOTO_MATS = {}
CARTOON_MAN_H = 2.64   # height of the drawn "man" in Blender units (legs 0.78 + body + head)


def _part_material(path):
    m = _PHOTO_MATS.get(path)
    if m is None:
        m = _photo_material(path)
        _PHOTO_MATS[path] = m
    return m


def _photo_plane(name, parent, path, size_px, pivot_px, ppu, f, y=0.0, band=None):
    """a flat picture facing the camera; the picture pixel pivot_px sits on the parent's origin
    (photo pixels -> Blender: x right, y down -> -z, ppu = pixels per body unit, f = Blender units per body unit)"""
    W, H = size_px
    y0, y1 = band or (0, H)
    if y1 - y0 < 1:
        return None
    pvx, pvy = pivot_px
    bmx = bmesh.new()
    uvl = bmx.loops.layers.uv.new("UVMap")
    pts = [(0, y1), (W, y1), (W, y0), (0, y0)]   # counter-clockwise seen from the front (-Y): normal faces the camera
    vs = [bmx.verts.new(((x - pvx) / ppu * f, 0.0, -(yy - pvy) / ppu * f)) for x, yy in pts]
    face = bmx.faces.new(vs)
    for loop, (x, yy) in zip(face.loops, pts):
        loop[uvl].uv = (x / W, 1.0 - yy / H)
    me = bpy.data.meshes.new(name)
    bmx.to_mesh(me)
    bmx.free()
    return _obj(name, me, parent, (0.0, y, 0.0), (0, 0, 0), _part_material(path), 0)


def build_photo_human(cid, spec):
    """The person cut out of a whole-body photo as a paper puppet in the 3D scene: the same pieces the 2D style
    animates (body with the arms taken off, straightened arms and legs, head with a dropping jaw for talking),
    each hung on the rig point the cartoon animation moves. Turning is limited (it is flat), like a photo face."""
    path = spec["bodyParts"]
    with open(path, encoding="utf-8") as fh:
        info = json.load(fh)
    folder = os.path.dirname(path)
    prefix = os.path.basename(path)[:-len("bp.json")]   # "<photo id>."

    def fp(fn):
        p = os.path.join(folder, prefix + fn)
        if not os.path.exists(p):
            raise FileNotFoundError(prefix + fn)
        return p

    b = HUMAN_BODIES.get(spec.get("base"), HUMAN_BODIES["man"])
    size = b["size"] * clamp(float(spec.get("size") or 1.0), 0.5, 1.6)
    ex = set(spec.get("extras") or [])
    Hb = float(info["H"])
    f = CARTOON_MAN_H / Hb                       # Blender units per body unit (feet at 0, body y up = negative)
    parts = info.get("parts") or {}
    rest_bias = info.get("rest") or {}
    if "torso" not in parts:
        raise ValueError("no body piece")

    def at(off):
        return (off[0] * f, 0.0, -off[1] * f)

    def plane(name, parent, p, y=0.0, band=None, pivot=None):
        return _photo_plane(name, parent, fp(p["file"]), p["size"], pivot or p["pivot"], p["ppu"], f, y, band)

    GROUP.clear()
    CUR["ink"] = 0.0
    root = empty(cid + "_root", None, (0, 0, 0))
    root.scale = (size, size, size)
    blob_shadow(cid + "_shadow", root, 0.5, 0.38)
    # turns the flat puppet to face the camera (constraint added once the camera exists, see photo_sideways)
    bill = empty(cid + "_billboard", root, (0, 0, 0))
    hover = empty(cid + "_hover", bill, (0, 0, 0.4)) if "float" in ex else None
    pose = empty(cid + "_pose", hover or bill, (0, 0, 0))
    hip_z = -float(info.get("hipY", -Hb * 0.5)) * f

    # body (+ neck); long clothes reach the feet
    tp = parts["torso"]
    torso = empty(cid + "_torso_rig", pose, at(tp["offset"]))
    skirt = None
    if info.get("long") and not any(k.startswith("leg_") for k in parts):
        # saree / long dress: split at the hips; the skirt part shortens while sitting (drapes over the knees)
        Ht = tp["size"][1]
        cut = clamp(float(tp["pivot"][1]), 4.0, Ht - 4.0)
        over = max(3.0, 0.02 * Ht)
        plane(cid + "_photo_torso", torso, tp, 0.0, band=(0, min(Ht, cut + over)))
        skirt = empty(cid + "_skirt", torso, (0, 0, 0))
        plane(cid + "_photo_skirt", skirt, tp, 0.002, band=(max(0.0, cut - over), Ht))
    else:
        plane(cid + "_photo_torso", torso, tp, 0.0)

    # legs (behind the body), pivot at the hips; the rest angle keeps the person's own stance
    legs = []
    knees = {}
    for side, sg in (("L", 1), ("R", -1)):
        p = parts.get("leg_" + side)
        hip = empty(f"{cid}_hip_{side}", pose, at(p["offset"]) if p else (-sg * 0.15, 0.0, hip_z))
        if p:
            rc = empty(f"{cid}_legrest_{side}", hip, (0, 0, 0))
            rc.rotation_euler = (0.0, float(rest_bias.get("leg_" + side, 0.0)), 0.0)
            # split at the knee: thigh on the hip, shin (+ foot) on a knee joint
            Wl, Hl = p["size"]
            pvx_l, pvy_l = p["pivot"]
            kx, ky = p.get("knee") or (pvx_l, pvy_l + (Hl - pvy_l) * 0.48)
            ky = clamp(float(ky), pvy_l + 4, Hl - 4)
            plane(f"{cid}_photo_thigh_{side}", rc, p, 0.02, band=(0, min(Hl, ky + Hl * 0.03)))
            knee = empty(f"{cid}_knee_{side}", rc, ((kx - pvx_l) / p["ppu"] * f, 0.0, -(ky - pvy_l) / p["ppu"] * f))
            plane(f"{cid}_photo_shin_{side}", knee, p, 0.021, band=(ky - Hl * 0.01, Hl), pivot=(kx, ky))
            knees[side] = knee
        legs.append(hip)

    # arms (in front of the body), pivot at the shoulders; one stiff arm like the drawn characters
    arms = {}
    elbows = {}
    for side, sg in (("L", 1), ("R", -1)):
        up, lo = parts.get("uarm_" + side), parts.get("larm_" + side)
        sh = empty(f"{cid}_shoulder_{side}", pose, at(up["offset"]) if up else (-sg * 0.42, 0.0, 1.55))
        if up:
            # the photo's own arm angle, minus the 0.12 outward the cartoon rest pose adds
            natural = float(rest_bias.get("uarm_" + side, 0.0)) + sg * 0.06
            rc = empty(f"{cid}_armrest_{side}", sh, (0, 0, 0))
            rc.rotation_euler = (0.0, natural - sg * 0.12, 0.0)
            plane(f"{cid}_photo_uarm_{side}", rc, up, -0.03)
            if lo:
                el = empty(f"{cid}_elbow_{side}", rc, (0.0, 0.0, -lo["offset"][1] * f))
                plane(f"{cid}_photo_larm_{side}", el, lo, -0.035)
                elbows[side] = el
        arms[side] = sh

    # head: upper part on the head, the part below the mouth on a jaw that drops while talking
    hd = info["head"]
    head = empty(cid + "_head_rig", pose, at(info["neck"]))
    W, Hh = hd["size"]
    my = clamp(float(hd["mouth"][1]), 1.0, Hh - 1.0)
    # every head piece exists twice: facing the camera, and turned three-quarter for walking (swapped in
    # photo_sideways; mirrored when walking left)
    turn_hd = None
    if hd.get("turnFile"):
        try:
            fp(hd["turnFile"])
            turn_hd = dict(hd, file=hd["turnFile"])
        except FileNotFoundError:
            turn_hd = None
    swaps = []

    def head_piece(name, parent, y, band):
        fe = empty(name + "_front", parent, (0, 0, 0))
        plane(name, fe, hd, y, band=band)
        if turn_hd is not None:
            te = empty(name + "_turned", parent, (0, 0, 0))
            te.scale = (0.001, 0.001, 0.001)
            plane(name + "_t", te, turn_hd, y, band=band)
            swaps.append((fe, te))

    head_piece(cid + "_photo_head_up", head, -0.012, (0, my))
    # the animation drops the jaw for a drawn head; a flat photo face needs about a third of that
    jaw_k = 0.35
    jaw_space = empty(cid + "_jaw_space", head, (0, 0, 0))
    jaw_space.scale = (1.0, 1.0, jaw_k)
    jaw = empty(cid + "_jaw", jaw_space, (0, 0, 0))
    unsquash = empty(cid + "_jaw_plane", jaw, (0, 0, 0))
    unsquash.scale = (1.0, 1.0, 1.0 / jaw_k)
    head_piece(cid + "_photo_head_low", unsquash, -0.014, (my, Hh))
    # a still copy behind it: the gap of the open mouth shows face (and the dark mouth), never the background
    head_piece(cid + "_photo_head_back", head, -0.006, (my, Hh))
    pvx, pvy = hd["pivot"]
    ppu = hd["ppu"]
    # mouth + eyelids slide with the face when the head is turned
    face_shift = empty(cid + "_face_shift", head, (0, 0, 0))
    shift_b = float(hd.get("turnShift") or 0.0) / ppu * f if turn_hd is not None else 0.0
    mx_b, mz_b = (hd["mouth"][0] - pvx) / ppu * f, -(my - pvy) / ppu * f
    mouth = empty(cid + "_mouth_rig", face_shift, (mx_b, -0.010, mz_b))
    mw = max(0.03, float(hd.get("mouthW") or 0.0) / ppu * f)
    ellipsoid(cid + "_photo_mouth", mouth, (0, 0, -mw * 0.25), (mw * 0.5, 0.004, mw * 0.45), mat(MOUTH_C, flat=True), 16, ink=0)
    eyes = empty(cid + "_eye_rig", head, (0, 0, mz_b + mw * 1.2))
    brows = {side: empty(f"{cid}_brow_rig_{side}", head, (0, 0, 0.645)) for side in ("L", "R")}

    # eyelids for blinking: skin-coloured lids with a dark lash line, hung from the top of each photo eye; the
    # blink animation stretches them down over the eye (at rest they are flat = invisible)
    eye_pts = hd.get("eyes") or []
    if len(eye_pts) < 2:  # older analyses: estimate from the mouth
        mwp = float(hd.get("mouthW") or 30.0)
        ey = my - 1.25 * mwp
        eye_pts = [[hd["mouth"][0] + 0.65 * mwp, ey, 0.55 * mwp], [hd["mouth"][0] - 0.65 * mwp, ey, 0.55 * mwp]]
    skin_rgb = hex_rgb(info.get("skin") or spec.get("skin"), (0.80, 0.58, 0.42))
    m_lid, m_lash = mat(skin_rgb, flat=True), mat(DARK, flat=True)
    lids = []
    for i, (ex_, ey_, ew) in enumerate(eye_pts[:2]):
        ew = float(ew) if ew else 30.0
        w = ew * 1.3 / ppu * f                 # lid width (Blender units)
        h = ew * 0.75 / ppu * f                # lid height when fully closed
        top = (ex_ - pvx) / ppu * f, -(ey_ - ew * 0.4 - pvy) / ppu * f
        lid = empty(f"{cid}_lid_{i}", face_shift, (top[0], -0.016, top[1]))
        lid.scale = (1, 1, 0.001)
        ellipsoid(f"{cid}_photo_lid_{i}", lid, (0, 0, -h * 0.5), (w * 0.5, 0.002, h * 0.55), m_lid, 16, ink=0)
        box(f"{cid}_photo_lash_{i}", lid, (0, -0.001, -h), (w * 0.95, 0.002, max(0.004, h * 0.12)), m_lash, ink=0)
        lids.append(lid)

    height = size * CARTOON_MAN_H * (1.0 + (0.15 if "float" in ex else 0.0))
    return dict(kind="human", id=cid, root=root, pose=pose, head=head, eyes=eyes, mouth=mouth, brows=brows, jaw=jaw,
                hover=hover, arm_l=arms["L"], arm_r=arms["R"], leg_l=legs[0], leg_r=legs[1], tail=None, size=size,
                height=height, width=size * 1.3 + 0.3, meshes=list(GROUP), flat=True, lids=lids,
                elbows=elbows, knees=knees, bill=bill, skirt=skirt, skirt_len=-float(tp["offset"][1]) * f,
                headswap=dict(pairs=swaps, shift=face_shift, dx=shift_b) if swaps else None)


# ============================================================================ objects (props)
def _rnd(seed):
    return random.Random(str(seed))


def p_tree(n, x, y, s=1.0, kind=0):
    m_trunk = mat((0.48, 0.30, 0.16))
    greens = [(0.22, 0.58, 0.20), (0.15, 0.48, 0.18), (0.30, 0.65, 0.24)]
    g = mat(greens[kind % 3])
    cylinder(n + "_trunk", None, (x, y, 0.9 * s), 0.16 * s, 1.8 * s, material=m_trunk, seg=12)
    cylinder(n + "_branch", None, (x + 0.25 * s, y, 1.6 * s), 0.07 * s, 0.7 * s, rot=(0, 0.7, 0), material=m_trunk, seg=8)
    for dx, dz, r in ((0, 2.55, 0.95), (-0.65, 2.15, 0.7), (0.68, 2.2, 0.72), (0.1, 3.15, 0.62)):
        sphere(n + "_leaf", None, (x + dx * s, y, dz * s), r * s, material=g, seg=18)


def p_banyan(n, x, y, s=1.0):
    m_trunk = mat((0.45, 0.30, 0.18))
    cylinder(n + "_trunk", None, (x, y, 1.0 * s), 0.38 * s, 2.0 * s, material=m_trunk, seg=14)
    ellipsoid(n + "_canopy", None, (x, y, 2.6 * s), (2.4 * s, 1.4 * s, 0.95 * s), mat((0.14, 0.45, 0.17)), 24)
    ellipsoid(n + "_canopy2", None, (x - 1.0 * s, y - 0.3, 2.95 * s), (1.2 * s, 1.0 * s, 0.7 * s), mat((0.2, 0.55, 0.2)), 18)
    for i in range(5):
        cylinder(n + "_root%d" % i, None, (x - 1.8 * s + i * 0.9 * s, y - 0.4, 1.0 * s), 0.025 * s, 2.0 * s, material=m_trunk, seg=6, ink=0)


def p_palm(n, x, y, s=1.0):
    m_trunk = mat((0.62, 0.45, 0.28))
    lean = 0.55 * s
    tz = 3.55 * s
    length = math.hypot(lean, tz)
    cone(n + "_trunk", None, (x + lean / 2, y, tz / 2), 0.17 * s, 0.11 * s, length, m_trunk,
         rot=(0, math.atan2(lean, tz), 0), seg=10)
    for i in range(4):
        k = (i + 0.5) / 4
        torus(n + "_ring%d" % i, None, (x + lean * k, y, tz * k), (0.165 - 0.05 * k) * s, 0.025 * s,
              rot=(0, math.atan2(lean, tz), 0), material=mat((0.50, 0.36, 0.22)), ink=0, seg=12)
    tx = x + lean
    g = mat((0.20, 0.60, 0.22))
    for i in range(7):
        a = 2 * math.pi * i / 7
        ellipsoid(n + "_frond%d" % i, None, (tx + 0.75 * math.cos(a) * s, y + 0.4 * math.sin(a) * s, tz + 0.05 * s),
                  (1.0 * s, 0.22 * s, 0.07 * s), g, 12, rot=(0, 0.35, a))
    for i in range(3):
        sphere(n + "_coco%d" % i, None, (tx + (i - 1) * 0.13 * s, y - 0.12 * s, tz - 0.2 * s), 0.12 * s,
               material=mat((0.45, 0.32, 0.15)), seg=10)


def p_banana(n, x, y, s=1.0):
    cylinder(n + "_trunk", None, (x, y, 0.8 * s), 0.14 * s, 1.6 * s, material=mat((0.45, 0.62, 0.25)), seg=10)
    g = mat((0.32, 0.70, 0.25))
    for i in range(6):
        a = 2 * math.pi * i / 6
        ellipsoid(n + "_leaf%d" % i, None, (x + 0.6 * math.cos(a) * s, y + 0.3 * math.sin(a) * s, 1.85 * s),
                  (0.85 * s, 0.25 * s, 0.06 * s), g, 12, rot=(0, -0.5, a))


def p_pine(n, x, y, s=1.0):
    cylinder(n + "_trunk", None, (x, y, 0.5 * s), 0.13 * s, 1.0 * s, material=mat((0.42, 0.27, 0.15)), seg=10)
    for i, (r, z) in enumerate(((1.0, 1.4), (0.8, 2.2), (0.58, 2.95))):
        cone(n + "_cone%d" % i, None, (x, y, z * s), r * s, 0.0, 1.3 * s, mat((0.10, 0.42, 0.22)), seg=16)


def p_bush(n, x, y, s=1.0, color=(0.22, 0.58, 0.22)):
    for j in range(3):
        sphere(n + "_b%d" % j, None, (x + (j - 1) * 0.45 * s, y, (0.32 + (0.15 if j == 1 else 0)) * s), 0.48 * s,
               material=mat(color), seg=14)


def p_flowers(n, x, y, s=1.0):
    rnd = _rnd(n)
    cols = [(0.95, 0.30, 0.40), (0.98, 0.80, 0.20), (0.95, 0.55, 0.85), (1.0, 1.0, 1.0)]
    for i in range(7):
        fx, fy = x + rnd.uniform(-0.8, 0.8) * s, y + rnd.uniform(-0.3, 0.3)
        cylinder(n + "_stem%d" % i, None, (fx, fy, 0.18 * s), 0.015 * s, 0.36 * s, material=mat((0.2, 0.55, 0.2)), seg=6, ink=0)
        sphere(n + "_bloom%d" % i, None, (fx, fy, 0.38 * s), 0.08 * s, material=mat(rnd.choice(cols)), seg=10)


def p_rock(n, x, y, s=1.0):
    ellipsoid(n + "_r1", None, (x, y, 0.2 * s), (0.6 * s, 0.45 * s, 0.38 * s), mat((0.55, 0.55, 0.58)), 12)
    ellipsoid(n + "_r2", None, (x + 0.45 * s, y + 0.1, 0.12 * s), (0.32 * s, 0.3 * s, 0.22 * s), mat((0.62, 0.62, 0.65)), 10)


def p_mountain(n, x, y, s=1.0):
    h = 7.0 * s
    cone(n + "_m", None, (x, y, h / 2), 5.0 * s, 0.0, h, mat((0.42, 0.45, 0.55)), seg=7, smooth=False)
    cone(n + "_snow", None, (x, y, h * 0.86), 5.0 * s * 0.28 + 0.05, 0.0, h * 0.28 + 0.02, mat(WHITE), seg=7, smooth=False)


def p_hill(n, x, y, s=1.0, color=(0.36, 0.66, 0.30)):
    ellipsoid(n, None, (x, y, 0), (5.5 * s, 2.5 * s, 2.2 * s), mat(color), 24)


def p_hut(n, x, y, s=1.0):
    cylinder(n + "_wall", None, (x, y, 0.75 * s), 1.1 * s, 1.5 * s, material=mat((0.80, 0.58, 0.36)), seg=20)
    cone(n + "_roof", None, (x, y, 2.05 * s), 1.55 * s, 0.05 * s, 1.25 * s, mat((0.80, 0.66, 0.30)), seg=20)
    box(n + "_door", None, (x, y - 1.08 * s, 0.6 * s), (0.5 * s, 0.08, 1.1 * s), mat((0.35, 0.22, 0.12)))
    torus(n + "_alpana", None, (x, y, 0.15 * s), 1.11 * s, 0.03 * s, material=mat(WHITE), ink=0)


def p_house(n, x, y, s=1.0, wall=(0.95, 0.85, 0.65), roof=(0.78, 0.30, 0.22)):
    box(n + "_wall", None, (x, y, 1.0 * s), (2.4 * s, 1.8 * s, 2.0 * s), mat(wall))
    cone(n + "_roof", None, (x, y, 2.55 * s), 2.0 * s, 0.0, 1.1 * s, mat(roof), seg=4, rot=(0, 0, math.pi / 4), smooth=False)
    box(n + "_door", None, (x, y - 0.91 * s, 0.6 * s), (0.55 * s, 0.05, 1.2 * s), mat((0.45, 0.28, 0.15)))
    for dx in (-0.75, 0.75):
        box(n + "_win", None, (x + dx * s, y - 0.91 * s, 1.35 * s), (0.45 * s, 0.05, 0.45 * s), mat((0.55, 0.80, 0.95), flat=True))


def p_palace(n, x, y, s=1.0):
    wall, gold = mat((0.98, 0.90, 0.78)), mat(GOLD)
    box(n + "_main", None, (x, y, 1.8 * s), (7.0 * s, 2.0 * s, 3.6 * s), wall)
    box(n + "_top", None, (x, y, 3.75 * s), (7.4 * s, 2.2 * s, 0.3 * s), mat((0.85, 0.45, 0.35)))
    for dx, r in ((0, 1.3), (-2.8, 0.8), (2.8, 0.8)):
        sphere(n + "_dome", None, (x + dx * s, y, 4.0 * s + r * 0.5 * s), r * s, material=wall, seg=20)
        cone(n + "_spire", None, (x + dx * s, y, 4.0 * s + r * 1.5 * s), 0.08 * s, 0.0, 0.6 * s, gold, seg=8)
    for i in range(5):
        dx = (-2.4 + 1.2 * i) * s
        box(n + "_arch", None, (x + dx, y - 1.01 * s, 1.2 * s), (0.7 * s, 0.05, 1.8 * s), mat((0.55, 0.30, 0.25), flat=True))
        sphere(n + "_archtop", None, (x + dx, y - 1.0 * s, 2.1 * s), 0.35 * s, (1, 0.12, 1), mat((0.55, 0.30, 0.25), flat=True), 16, ink=0)


def p_temple(n, x, y, s=1.0):
    stone = mat((0.92, 0.72, 0.52))
    box(n + "_base", None, (x, y, 0.25 * s), (3.2 * s, 2.6 * s, 0.5 * s), mat((0.80, 0.62, 0.45)))
    box(n + "_hall", None, (x, y, 1.3 * s), (2.2 * s, 1.8 * s, 1.6 * s), stone)
    cone(n + "_shikhara", None, (x, y, 3.3 * s), 1.2 * s, 0.25 * s, 2.4 * s, stone, seg=8, smooth=False)
    sphere(n + "_kalash", None, (x, y, 4.65 * s), 0.25 * s, material=mat(GOLD), seg=12)
    cylinder(n + "_pole", None, (x, y, 5.1 * s), 0.02 * s, 0.9 * s, material=mat(WOOD), seg=6)
    box(n + "_flag", None, (x + 0.25 * s, y, 5.35 * s), (0.5 * s, 0.02, 0.3 * s), mat((0.98, 0.45, 0.10)))
    box(n + "_door", None, (x, y - 0.91 * s, 1.0 * s), (0.7 * s, 0.05, 1.1 * s), mat((0.35, 0.18, 0.10)))


def p_well(n, x, y, s=1.0):
    cylinder(n + "_ring", None, (x, y, 0.4 * s), 0.7 * s, 0.8 * s, material=mat((0.65, 0.62, 0.60)), seg=20)
    cylinder(n + "_water", None, (x, y, 0.79 * s), 0.6 * s, 0.02, material=mat((0.2, 0.45, 0.75), flat=True), seg=20, ink=0)
    for dx in (-0.65, 0.65):
        cylinder(n + "_post", None, (x + dx * s, y, 1.1 * s), 0.05 * s, 1.4 * s, material=mat(WOOD), seg=8)
    cylinder(n + "_beam", None, (x, y, 1.75 * s), 0.05 * s, 1.5 * s, rot=(0, math.pi / 2, 0), material=mat(WOOD), seg=8)
    cylinder(n + "_bucket", None, (x, y, 1.2 * s), 0.13 * s, 0.22 * s, material=mat((0.6, 0.6, 0.62)), seg=12)


def p_boat(n, x, y, s=1.0):
    ellipsoid(n + "_hull", None, (x, y, 0.1 * s), (1.6 * s, 0.55 * s, 0.35 * s), mat((0.50, 0.30, 0.16)), 20)
    box(n + "_seat", None, (x, y, 0.38 * s), (0.25 * s, 0.9 * s, 0.06 * s), mat((0.62, 0.42, 0.22)))
    cylinder(n + "_mast", None, (x + 0.2 * s, y, 1.4 * s), 0.04 * s, 2.2 * s, material=mat(WOOD), seg=8)
    box(n + "_sail", None, (x + 0.75 * s, y, 1.55 * s), (1.0 * s, 0.03, 1.4 * s), mat((0.96, 0.92, 0.80)))


def p_river(n, x, y, s=1.0, length=60.0):
    plane(n + "_water", None, (x, y, 0.015), length, 3.2 * s, mat((0.24, 0.56, 0.86), flat=True))
    rnd = _rnd(n)
    for i in range(int(length / 2)):
        plane(n + "_wave%d" % i, None, (x + rnd.uniform(-length / 2, length / 2), y + rnd.uniform(-1.2, 1.2) * s, 0.02),
              rnd.uniform(0.4, 0.9), 0.06, mat((0.75, 0.88, 0.98), flat=True))


def p_pond(n, x, y, s=1.0):
    cylinder(n + "_water", None, (x, y, 0.015), 1.0, 0.01, material=mat((0.24, 0.56, 0.86), flat=True), seg=28, ink=0)
    GROUP[-1].scale = (1.8 * s, 1.0 * s, 1)
    for i, (dx, dy) in enumerate(((-0.6, 0.1), (0.5, -0.2), (0.9, 0.3))):
        cylinder(n + "_pad%d" % i, None, (x + dx * s, y + dy * s, 0.03), 0.22 * s, 0.01, material=mat((0.25, 0.62, 0.25)), seg=12, ink=0)
        sphere(n + "_lotus%d" % i, None, (x + dx * s, y + dy * s, 0.1), 0.1 * s, material=mat((0.98, 0.6, 0.75)), seg=10)


def p_fence(n, x, y, s=1.0, length=6.0):
    k = int(length / 0.8)
    for i in range(k + 1):
        box(n + "_post%d" % i, None, (x - length / 2 + i * 0.8, y, 0.45 * s), (0.1, 0.1, 0.9 * s), mat(WOOD))
    for z in (0.35, 0.7):
        box(n + "_rail%.1f" % z, None, (x, y, z * s), (length, 0.06, 0.08), mat((0.60, 0.40, 0.22)))


def p_cart(n, x, y, s=1.0):
    box(n + "_bed", None, (x, y, 0.85 * s), (2.0 * s, 1.1 * s, 0.15 * s), mat((0.62, 0.42, 0.22)))
    for dy in (-0.6, 0.6):
        torus(n + "_wheel", None, (x, y + dy * s, 0.55 * s), 0.5 * s, 0.06 * s, rot=(math.pi / 2, 0, 0), material=mat(WOOD))
    cylinder(n + "_pole", None, (x + 1.6 * s, y, 0.75 * s), 0.05 * s, 1.6 * s, rot=(0, math.pi / 2 + 0.1, 0), material=mat(WOOD), seg=8)


def p_haystack(n, x, y, s=1.0):
    cone(n + "_hay", None, (x, y, 0.8 * s), 1.0 * s, 0.15 * s, 1.6 * s, mat((0.90, 0.75, 0.35)), seg=16)


def p_pot(n, x, y, s=1.0):
    sphere(n + "_pot", None, (x, y, 0.3 * s), 0.3 * s, material=mat((0.72, 0.36, 0.18)), seg=16)
    torus(n + "_rim", None, (x, y, 0.58 * s), 0.12 * s, 0.035 * s, material=mat((0.72, 0.36, 0.18)))


def p_lamp(n, x, y, s=1.0):
    cylinder(n + "_stand", None, (x, y, 0.5 * s), 0.05 * s, 1.0 * s, material=mat(GOLD), seg=8)
    ellipsoid(n + "_diya", None, (x, y, 1.02 * s), (0.16 * s, 0.16 * s, 0.06 * s), mat((0.75, 0.40, 0.18)), 12)
    cone(n + "_flame", None, (x, y, 1.16 * s), 0.05 * s, 0.0, 0.2 * s, mat((1.0, 0.75, 0.2), emit=True, strength=2.0), seg=8, ink=0)


def p_campfire(n, x, y, s=1.0):
    for i in range(3):
        cylinder(n + "_log%d" % i, None, (x, y, 0.1 * s), 0.07 * s, 0.9 * s, rot=(math.pi / 2, 0, i * math.pi / 3), material=mat(WOOD), seg=8)
    cone(n + "_flame1", None, (x, y, 0.45 * s), 0.30 * s, 0.0, 0.75 * s, mat((1.0, 0.55, 0.12), emit=True, strength=2.0), seg=10, ink=0)
    cone(n + "_flame2", None, (x, y - 0.05, 0.38 * s), 0.18 * s, 0.0, 0.5 * s, mat((1.0, 0.9, 0.3), emit=True, strength=2.5), seg=10, ink=0)


def p_throne(n, x, y, s=1.0):
    gold, red = mat(GOLD), mat((0.80, 0.12, 0.18))
    box(n + "_seat", None, (x, y, 0.55 * s), (1.3 * s, 1.0 * s, 0.25 * s), gold)
    box(n + "_cushion", None, (x, y, 0.72 * s), (1.15 * s, 0.85 * s, 0.12 * s), red)
    box(n + "_back", None, (x, y + 0.45 * s, 1.5 * s), (1.3 * s, 0.18 * s, 1.9 * s), gold)
    sphere(n + "_backtop", None, (x, y + 0.45 * s, 2.45 * s), 0.65 * s, (1, 0.25, 0.6), gold, 16)
    box(n + "_backc", None, (x, y + 0.34 * s, 1.5 * s), (1.0 * s, 0.05, 1.5 * s), red, ink=0)
    box(n + "_step", None, (x, y - 0.3 * s, 0.15 * s), (1.8 * s, 1.0 * s, 0.3 * s), mat((0.85, 0.80, 0.70)))


def p_pillar(n, x, y, s=1.0):
    cylinder(n + "_col", None, (x, y, 2.0 * s), 0.25 * s, 4.0 * s, material=mat((0.98, 0.92, 0.82)), seg=16)
    box(n + "_cap", None, (x, y, 4.05 * s), (0.7 * s, 0.7 * s, 0.2 * s), mat(GOLD))
    box(n + "_foot", None, (x, y, 0.1 * s), (0.7 * s, 0.7 * s, 0.2 * s), mat(GOLD))


def p_table(n, x, y, s=1.0):
    box(n + "_top", None, (x, y, 0.85 * s), (1.6 * s, 0.8 * s, 0.08 * s), mat(WOOD))
    for dx in (-0.7, 0.7):
        for dy in (-0.3, 0.3):
            box(n + "_leg", None, (x + dx * s, y + dy * s, 0.42 * s), (0.08, 0.08, 0.84 * s), mat(WOOD))


def p_bench(n, x, y, s=1.0):
    box(n + "_seat", None, (x, y, 0.5 * s), (1.8 * s, 0.5 * s, 0.08 * s), mat(WOOD))
    for dx in (-0.75, 0.75):
        box(n + "_leg", None, (x + dx * s, y, 0.25 * s), (0.08, 0.4 * s, 0.5 * s), mat(WOOD))


def p_bed(n, x, y, s=1.0):
    box(n + "_frame", None, (x, y, 0.4 * s), (2.2 * s, 1.2 * s, 0.3 * s), mat(WOOD))
    box(n + "_mattress", None, (x, y, 0.62 * s), (2.1 * s, 1.1 * s, 0.16 * s), mat((0.95, 0.95, 0.98)))
    ellipsoid(n + "_pillow", None, (x - 0.8 * s, y, 0.78 * s), (0.25 * s, 0.4 * s, 0.1 * s), mat(WHITE), 12)


def p_chest(n, x, y, s=1.0):
    box(n + "_box", None, (x, y, 0.3 * s), (0.9 * s, 0.6 * s, 0.6 * s), mat((0.55, 0.32, 0.14)))
    cylinder(n + "_lid", None, (x, y, 0.6 * s), 0.3 * s, 0.9 * s, rot=(0, math.pi / 2, 0), material=mat((0.55, 0.32, 0.14)), seg=16)
    box(n + "_band", None, (x, y - 0.31 * s, 0.4 * s), (0.12 * s, 0.03, 0.5 * s), mat(GOLD))
    for i in range(5):
        sphere(n + "_coin%d" % i, None, (x + (i - 2) * 0.15 * s, y - 0.33 * s, 0.05 * s), 0.08 * s, (1, 1, 0.3),
               mat(GOLD, emit=True, strength=1.2), 10, ink=0)


def p_cave(n, x, y, s=1.0):
    ellipsoid(n + "_hill", None, (x, y, 0), (3.0 * s, 2.2 * s, 2.6 * s), mat((0.50, 0.46, 0.44)), 20)
    ellipsoid(n + "_mouth", None, (x, y - 2.0 * s, 0.6 * s), (1.0 * s, 0.4 * s, 1.1 * s), mat((0.06, 0.05, 0.05), flat=True), 16, ink=0)


def p_ball(n, x, y, s=1.0):
    sphere(n + "_ball", None, (x, y, 0.25 * s), 0.25 * s, material=mat((0.95, 0.25, 0.25)), seg=16)
    torus(n + "_stripe", None, (x, y, 0.25 * s), 0.25 * s, 0.03 * s, rot=(math.pi / 2, 0, 0), material=mat(WHITE), ink=0)


def p_basket(n, x, y, s=1.0):
    cone(n + "_basket", None, (x, y, 0.22 * s), 0.3 * s, 0.42 * s, 0.44 * s, mat((0.80, 0.62, 0.32)), seg=16)
    for i in range(4):
        sphere(n + "_fruit%d" % i, None, (x + (i - 1.5) * 0.15 * s, y, 0.48 * s), 0.12 * s,
               material=mat([(0.95, 0.75, 0.15), (0.90, 0.25, 0.2), (0.4, 0.7, 0.2), (0.98, 0.55, 0.1)][i]), seg=10)


def p_sweets(n, x, y, s=1.0):
    cylinder(n + "_plate", None, (x, y, 0.62 * s), 0.38 * s, 0.04, material=mat((0.85, 0.85, 0.9)), seg=20)
    cylinder(n + "_stand", None, (x, y, 0.3 * s), 0.08 * s, 0.6 * s, material=mat(WOOD), seg=10)
    for i in range(6):
        a = 2 * math.pi * i / 6
        sphere(n + "_laddu%d" % i, None, (x + 0.2 * math.cos(a) * s, y + 0.2 * math.sin(a) * s, 0.72 * s), 0.09 * s,
               material=mat((0.98, 0.65, 0.15)), seg=10)
    sphere(n + "_laddu_top", None, (x, y, 0.85 * s), 0.09 * s, material=mat((0.98, 0.65, 0.15)), seg=10)


def p_kite(n, x, y, s=1.0):
    box(n + "_kite", None, (x, y, 5.5 * s), (0.9 * s, 0.03, 0.9 * s), mat((0.95, 0.30, 0.35)), rot=(0, math.pi / 4, 0))
    cylinder(n + "_string", None, (x - 1.2, y, 3.5 * s), 0.008, 4.6 * s, rot=(0, 0.5, 0), material=mat(WHITE), seg=4, ink=0)


def p_rainbow(n, x, y, s=1.0):
    cols = [(0.93, 0.25, 0.25), (0.98, 0.6, 0.15), (0.98, 0.9, 0.2), (0.3, 0.75, 0.3), (0.25, 0.5, 0.9), (0.55, 0.3, 0.8)]
    for i, c in enumerate(cols):
        torus(n + "_band%d" % i, None, (x, y, 0), (8.0 - i * 0.35) * s, 0.18 * s, rot=(math.pi / 2, 0, 0),
              material=mat(c, flat=True), ink=0, seg=48)


def sun_disc(n, x, y, z, r):
    sphere(n, None, (x, y, z), r, material=mat((1.0, 0.85, 0.30), emit=True, strength=1.2), seg=24, ink=0)
    DAY_ONLY.append(GROUP[-1])


def clouds(n, xs, y, zmin, zmax, seed=1):
    rnd = _rnd(n + str(seed))
    m_cloud = mat(WHITE, flat=True)
    for i, x in enumerate(xs):
        z = rnd.uniform(zmin, zmax)
        for j in range(4):
            sphere(f"{n}{i}_{j}", None, (x + j * 0.7 - 1.0, y, z + (0.25 if j in (1, 2) else 0)),
                   rnd.uniform(0.55, 0.85), (1, 0.6, 0.8), m_cloud, 14, ink=0)
            DAY_ONLY.append(GROUP[-1])


FLOCKS = []  # (empty, wings, start, end, y, z, speed)


def p_birds(n, x, y, s=1.0):
    """a flock of small birds flying across the sky (animated later)"""
    rig = empty(n + "_flock", None, (x, y, 0))
    wings = []
    for i in range(5):
        b = empty(n + "_b%d" % i, rig, ((i % 3) * 0.9 - 0.9 * (i // 3), 0, 4.2 + 0.45 * (i % 2) + 0.2 * i))
        for sxn in (-1, 1):
            pv = empty(n + "_w%d%d" % (i, sxn), b, (0, 0, 0))
            box(n + "_wing%d%d" % (i, sxn), pv, (sxn * 0.22, 0, 0), (0.42, 0.03, 0.05), mat((0.1, 0.1, 0.12), flat=True), ink=0)
            wings.append((pv, sxn))
    FLOCKS.append((rig, wings))


PROPS = {
    "tree": (p_tree, 1.0, "back"), "mangotree": (p_tree, 1.1, "back"), "banyan": (p_banyan, 1.0, "back"),
    "palm": (p_palm, 1.0, "back"), "banana": (p_banana, 1.0, "back"), "pine": (p_pine, 1.0, "back"),
    "bush": (p_bush, 1.0, "side"), "flowers": (p_flowers, 1.0, "front"), "rock": (p_rock, 1.0, "side"),
    "mountain": (p_mountain, 1.0, "far"), "hill": (p_hill, 1.0, "far"), "hut": (p_hut, 1.0, "back"),
    "house": (p_house, 1.0, "back"), "palace": (p_palace, 1.0, "far"), "temple": (p_temple, 1.0, "back"),
    "well": (p_well, 1.0, "side"), "boat": (p_boat, 1.0, "side"), "river": (p_river, 1.0, "river"),
    "pond": (p_pond, 1.0, "side"), "fence": (p_fence, 1.0, "back"), "cart": (p_cart, 1.0, "side"),
    "haystack": (p_haystack, 1.0, "side"), "pot": (p_pot, 1.0, "front"), "lamp": (p_lamp, 1.0, "side"),
    "campfire": (p_campfire, 1.0, "front"), "throne": (p_throne, 1.0, "center"), "pillar": (p_pillar, 1.0, "side"),
    "table": (p_table, 1.0, "side"), "bench": (p_bench, 1.0, "side"), "bed": (p_bed, 1.0, "side"),
    "chest": (p_chest, 1.0, "front"), "cave": (p_cave, 1.0, "back"), "ball": (p_ball, 1.0, "front"),
    "basket": (p_basket, 1.0, "front"), "sweets": (p_sweets, 1.0, "front"), "kite": (p_kite, 1.0, "sky"),
    "rainbow": (p_rainbow, 1.0, "rainbow"), "birds": (p_birds, 1.0, "sky"),
    "sun": (lambda n, x, y, s=1.0: sun_disc(n, x, 18, 5.5, 1.0), 1.0, "sky"),
    "moon": (lambda n, x, y, s=1.0: sphere(n, None, (x, 18, 5.5), 0.85, material=mat((0.97, 0.96, 0.85), emit=True, strength=1.5), ink=0), 1.0, "sky"),
    "clouds": (lambda n, x, y, s=1.0: clouds(n, [x - 3, x + 3], 16, 4.5, 5.5), 1.0, "sky"),
}


# ============================================================================ camera
cam_data = bpy.data.cameras.new("Camera")
cam_data.lens = 50
cam_data.sensor_width = 36
cam_data.sensor_fit = "AUTO"
cam = bpy.data.objects.new("Camera", cam_data)
COLL.objects.link(cam)
scene.camera = cam
cam_data.clip_end = 400


def frame_k():
    """visible (width, height) at distance 1"""
    k = 36.0 / 50.0
    return (k, k * H / W) if W >= H else (k * W / H, k)


# ============================================================================ backgrounds
DAY_ONLY = []   # sun / clouds: hidden at night
NIGHT_ONLY = []  # lit windows, glowing lamps, light on the ground: only at night / evening
LIT_TIMES = ("night", "spooky", "evening")
GROUND = {"haunted": (0.20, 0.24, 0.18), "sky": (0.40, 0.74, 0.32), "forest": (0.32, 0.60, 0.26), "jungle": (0.26, 0.52, 0.22),
          "village": (0.78, 0.66, 0.44), "night": (0.10, 0.22, 0.12), "room": (0.62, 0.42, 0.25),
          "school": (0.70, 0.60, 0.45), "beach": (0.94, 0.84, 0.60), "river": (0.40, 0.70, 0.30),
          "mountain": (0.50, 0.62, 0.40), "temple": (0.82, 0.74, 0.60), "palace": (0.92, 0.86, 0.76),
          "field": (0.55, 0.75, 0.30), "studio": (0.93, 0.89, 0.84), "forestvillage": (0.74, 0.62, 0.42),
          "sea": (0.94, 0.84, 0.60), "city": (0.70, 0.70, 0.68), "road": (0.45, 0.70, 0.30)}
SKY = {"haunted": (0.03, 0.08, 0.09), "sky": (0.55, 0.80, 0.98), "forest": (0.62, 0.84, 0.96), "jungle": (0.60, 0.82, 0.92),
       "night": (0.03, 0.04, 0.12), "room": (0.96, 0.90, 0.80), "school": (0.92, 0.92, 0.86),
       "beach": (0.52, 0.82, 1.0), "village": (0.62, 0.84, 0.98), "river": (0.58, 0.82, 0.98),
       "mountain": (0.62, 0.78, 0.95), "temple": (0.98, 0.80, 0.55), "palace": (0.80, 0.55, 0.45),
       "field": (0.58, 0.82, 0.98), "studio": (0.99, 0.95, 0.90), "plain": hex_rgb(P.get("bgColor", "#8ecae6")),
       "image": (0.6, 0.6, 0.6), "forestvillage": (0.62, 0.84, 0.96), "sea": (0.56, 0.82, 1.0),
       "city": (0.64, 0.80, 0.95), "road": (0.58, 0.82, 0.98)}
TIME_SKY = {"night": (0.04, 0.05, 0.16), "evening": (0.98, 0.62, 0.42), "spooky": (0.03, 0.08, 0.09)}
TIME_TINT = {"night": (0.42, 0.46, 0.78), "evening": (1.0, 0.80, 0.66), "day": (1.0, 1.0, 1.0), "spooky": (0.38, 0.62, 0.60)}
DARK_TIMES = ("night", "spooky")
INDOOR = {"room", "school", "palace", "studio", "plain", "image"}


def ground(name, color, x0, x1):
    plane(name + "_ground", None, ((x0 + x1) / 2, 30, 0), (x1 - x0) + 160, 120, mat(color))


def scatter(n, x0, x1, step, ymin, ymax, fn, seed, avoid=2.2, sizes=(0.85, 1.2)):
    rnd = _rnd(n + str(seed))
    x = x0
    i = 0
    while x < x1:
        y = rnd.uniform(ymin, ymax)
        if not (abs(x) < avoid and y < 4.0):
            fn(f"{n}{i}", x + rnd.uniform(-step * 0.3, step * 0.3), y, rnd.uniform(*sizes))
        x += step * rnd.uniform(0.75, 1.25)
        i += 1


def bg_sky(x0, x1):
    ground("sky", GROUND["sky"], x0, x1)
    for i, x in enumerate(range(int(x0) - 10, int(x1) + 12, 11)):
        p_hill(f"park_hill{i}", x, 32, 1.2, (0.36, 0.68, 0.30) if i % 2 else (0.30, 0.60, 0.28))
    sun_disc("park_sun", (x0 + x1) / 2 + 5, 30, 7.0, 1.4)
    clouds("park_cloud", [x0 - 4 + i * 6.5 for i in range(int((x1 - x0) / 6.5) + 3)], 26, 5.5, 7.5)
    scatter("park_tree", x0 - 6, x1 + 6, 5.5, 5, 9, lambda n, x, y, s: p_tree(n, x, y, s, int(x) % 3), 1)
    scatter("park_bush", x0 - 4, x1 + 4, 3.5, 2.5, 4.0, p_bush, 2, avoid=1.8, sizes=(0.7, 1.0))
    scatter("park_flw", x0 - 4, x1 + 4, 4.5, 0.8, 2.0, p_flowers, 3, avoid=3.0, sizes=(0.8, 1.0))
    p_birds("park_birds", x0 - 8, 20)


def bg_forest(x0, x1, dense=False):
    nm = "jungle" if dense else "forest"
    ground(nm, GROUND[nm], x0, x1)
    for i, x in enumerate(range(int(x0) - 10, int(x1) + 12, 10)):
        p_hill(f"{nm}_hill{i}", x, 34, 1.3, (0.20, 0.48, 0.22))
    clouds(nm + "_cloud", [x0 - 4 + i * 9 for i in range(int((x1 - x0) / 9) + 3)], 30, 6.0, 7.5)

    def tree_mix(n, x, y, s):
        k = int(abs(x * 7 + y * 3)) % (5 if dense else 4)
        if k == 0:
            p_pine(n, x, y, s * 1.2)
        elif k == 1 and y > 6:
            p_banyan(n, x, y, s)
        elif k == 4:
            p_banana(n, x, y, s)
        else:
            p_tree(n, x, y, s, k)
    scatter(nm + "_tA", x0 - 6, x1 + 6, 2.6 if dense else 3.4, 3.0, 6.5, tree_mix, 1)
    scatter(nm + "_tB", x0 - 8, x1 + 8, 3.0, 7.0, 13.0, tree_mix, 2, sizes=(1.0, 1.4))
    scatter(nm + "_bush", x0 - 4, x1 + 4, 2.8, 1.8, 3.2, lambda n, x, y, s: p_bush(n, x, y, s, (0.16, 0.48, 0.20)), 3, avoid=2.0)
    scatter(nm + "_rock", x0 - 4, x1 + 4, 7.0, 1.0, 2.5, p_rock, 4, avoid=3.0, sizes=(0.5, 0.8))
    if dense:
        scatter(nm + "_palm", x0 - 6, x1 + 6, 9.0, 8, 12, p_palm, 5)


def bg_village(x0, x1):
    ground("village", GROUND["village"], x0, x1)
    plane("village_grass", None, ((x0 + x1) / 2, 40, 0.005), (x1 - x0) + 160, 50, mat((0.45, 0.70, 0.32)))
    for i, x in enumerate(range(int(x0) - 10, int(x1) + 12, 12)):
        p_hill(f"village_hill{i}", x, 40, 1.2, (0.34, 0.62, 0.30))
    sun_disc("village_sun", (x0 + x1) / 2 - 6, 34, 7.5, 1.5)
    clouds("village_cloud", [x0 - 4 + i * 7 for i in range(int((x1 - x0) / 7) + 3)], 28, 5.5, 7.5)

    def item(n, x, y, s):
        k = int(abs(x * 5.3)) % 6
        if k in (0, 3):
            p_hut(n, x, y, s)
        elif k == 1:
            p_palm(n, x, y, s)
        elif k == 2:
            p_tree(n, x, y, s)
        elif k == 4:
            p_haystack(n, x, y, s)
        else:
            p_banana(n, x, y, s)
    scatter("village_it", x0 - 6, x1 + 6, 3.6, 3.5, 7.0, item, 1)
    scatter("village_far", x0 - 8, x1 + 8, 4.0, 9.0, 14.0, lambda n, x, y, s: p_palm(n, x, y, s) if int(x) % 2 else p_tree(n, x, y, s), 2)
    p_well("village_well", x0 + (x1 - x0) * 0.2 - 4.5, 2.6, 0.9)
    p_birds("village_birds", x0 - 8, 22)


def bg_night(x0, x1):
    ground("night", GROUND["night"], x0, x1)
    for i, x in enumerate(range(int(x0) - 10, int(x1) + 12, 11)):
        p_hill(f"night_hill{i}", x, 32, 1.2, (0.12, 0.28, 0.18))
    scatter("night_tree", x0 - 6, x1 + 6, 4.5, 4, 9, lambda n, x, y, s: p_tree(n, x, y, s, 1), 1)
    scatter("night_hut", x0 - 6, x1 + 6, 9.0, 6, 8, p_hut, 2)


def bg_room(x0, x1):
    ground("room", GROUND["room"], x0, x1)
    box("room_wall", None, ((x0 + x1) / 2, 2.8, 4), ((x1 - x0) + 30, 0.1, 8), mat((0.97, 0.88, 0.70)))
    box("room_skirt", None, ((x0 + x1) / 2, 2.74, 0.15), ((x1 - x0) + 30, 0.05, 0.3), mat((0.75, 0.42, 0.25)), ink=0)
    box("window_frame", None, (2.8, 2.73, 2.4), (1.7, 0.05, 1.3), mat(WOOD))
    box("window_glass", None, (2.8, 2.70, 2.4), (1.5, 0.05, 1.1), mat((0.55, 0.80, 0.98), flat=True), ink=0)
    box("window_bar", None, (2.8, 2.68, 2.4), (0.06, 0.05, 1.1), mat(WOOD), ink=0)
    box("picture", None, (-2.8, 2.73, 2.6), (1.0, 0.05, 0.8), mat((0.95, 0.65, 0.25)))
    box("picture_in", None, (-2.8, 2.70, 2.6), (0.8, 0.05, 0.6), mat((0.30, 0.60, 0.80), flat=True), ink=0)
    p_table("room_table", -3.2, 1.6, 1.0)
    p_pot("room_pot", -3.0, 1.6, 0.5)
    GROUP[-2].location.z += 0.88
    GROUP[-1].location.z += 0.88
    box("room_mat", None, (0, 0.2, 0.01), (3.5, 2.2, 0.01), mat((0.85, 0.30, 0.25), flat=True), ink=0)


def bg_school(x0, x1):
    ground("school", GROUND["school"], x0, x1)
    box("school_wall", None, ((x0 + x1) / 2, 2.8, 4), ((x1 - x0) + 30, 0.1, 8), mat((0.95, 0.92, 0.80)))
    box("board_frame", None, (0, 2.73, 2.3), (3.9, 0.05, 1.9), mat(WOOD))
    box("board", None, (0, 2.70, 2.3), (3.6, 0.05, 1.6), mat((0.10, 0.30, 0.20), flat=True), ink=0)
    for x in (-3.0, 3.0):
        p_bench("school_desk%d" % x, x, 1.2, 1.4)
    box("clock", None, (3.4, 2.72, 3.3), (0.5, 0.05, 0.5), mat(WHITE))


def bg_beach(x0, x1):
    plane("beach_sand", None, ((x0 + x1) / 2, -5, 0), (x1 - x0) + 160, 30, mat(GROUND["beach"]))
    plane("beach_sea", None, ((x0 + x1) / 2, 40, 0.01), (x1 - x0) + 200, 70, mat((0.15, 0.55, 0.85), flat=True))
    sun_disc("beach_sun", (x0 + x1) / 2 + 5, 45, 6.0, 1.8)
    clouds("beach_cloud", [x0 - 4 + i * 8 for i in range(int((x1 - x0) / 8) + 3)], 40, 6.0, 8.0)
    scatter("beach_palm", x0 - 6, x1 + 6, 6.0, 3.0, 6.0, p_palm, 1)
    p_boat("beach_boat", (x0 + x1) / 2 + 6, 16, 1.3)
    p_ball("beach_ball", 2.8, 1.2, 1.0)


def bg_river(x0, x1):
    ground("river", GROUND["river"], x0, x1)
    p_river("river_r", (x0 + x1) / 2, 5.5, 1.3, (x1 - x0) + 80)
    sun_disc("river_sun", (x0 + x1) / 2 - 5, 34, 7.0, 1.4)
    clouds("river_cloud", [x0 - 4 + i * 7 for i in range(int((x1 - x0) / 7) + 3)], 28, 5.5, 7.5)
    p_boat("river_boat", (x0 + x1) / 2 + 3.5, 5.5, 1.0)
    scatter("river_tree", x0 - 6, x1 + 6, 4.0, 9, 13, lambda n, x, y, s: p_palm(n, x, y, s) if int(x) % 3 == 0 else p_tree(n, x, y, s), 1)
    scatter("river_bush", x0 - 4, x1 + 4, 4.0, 2.0, 3.2, p_bush, 2)
    p_birds("river_birds", x0 - 8, 22)


def bg_mountain(x0, x1):
    ground("mountain", GROUND["mountain"], x0, x1)
    for i, x in enumerate(range(int(x0) - 16, int(x1) + 18, 9)):
        p_mountain(f"mtn{i}", x, 45 + (i % 2) * 8, 1.6 + 0.4 * (i % 3))
    clouds("mountain_cloud", [x0 - 4 + i * 8 for i in range(int((x1 - x0) / 8) + 3)], 30, 6.5, 8.5)
    scatter("mountain_pine", x0 - 6, x1 + 6, 3.0, 4, 11, p_pine, 1, sizes=(0.9, 1.4))
    scatter("mountain_rock", x0 - 4, x1 + 4, 4.5, 1.5, 3.0, p_rock, 2, avoid=2.5)


def bg_temple(x0, x1):
    ground("temple", GROUND["temple"], x0, x1)
    p_temple("temple_t", 0, 7.0, 1.4)
    for x in (-3.5, 3.5):
        p_lamp("temple_lamp%d" % x, x, 2.5, 1.0)
    scatter("temple_tree", x0 - 6, x1 + 6, 4.5, 6, 11, lambda n, x, y, s: p_tree(n, x, y, s, 2) if abs(x) > 4 else None, 1)
    p_bush("temple_bush1", -5, 4)
    p_bush("temple_bush2", 5, 4)


def bg_palace(x0, x1):
    ground("palace", GROUND["palace"], x0, x1)
    box("palace_wall", None, ((x0 + x1) / 2, 4.5, 4), ((x1 - x0) + 30, 0.1, 8), mat((0.96, 0.84, 0.66)))
    box("palace_band", None, ((x0 + x1) / 2, 4.42, 3.6), ((x1 - x0) + 30, 0.05, 0.25), mat((0.80, 0.30, 0.30)), ink=0)
    for i in range(-3, 4):
        x = i * 2.6
        box(f"palace_arch{i}", None, (x, 4.43, 1.7), (1.3, 0.05, 2.6), mat((0.85, 0.62, 0.45), flat=True), ink=0)
        sphere(f"palace_archtop{i}", None, (x, 4.43, 3.0), 0.65, (1, 0.08, 0.6), mat((0.85, 0.62, 0.45), flat=True), 16, ink=0)
    for x in (-4.0, 4.0, -7.5, 7.5):
        p_pillar(f"palace_pillar{x}", x, 2.6, 1.0)
    p_throne("palace_throne", 0, 3.4, 1.0)
    plane("palace_carpet", None, (0, 0.5, 0.01), 2.2, 6.0, mat((0.78, 0.12, 0.18), flat=True))
    for x in (-2.0, 2.0):
        p_lamp(f"palace_lamp{x}", x, 3.0, 1.2)


def bg_field(x0, x1):
    ground("field", GROUND["field"], x0, x1)
    for i in range(10):
        plane(f"field_row{i}", None, ((x0 + x1) / 2, 4 + i * 1.6, 0.01), (x1 - x0) + 100, 0.5, mat((0.45, 0.68, 0.22), flat=True))
    sun_disc("field_sun", (x0 + x1) / 2 + 6, 34, 7.5, 1.5)
    clouds("field_cloud", [x0 - 4 + i * 7 for i in range(int((x1 - x0) / 7) + 3)], 28, 5.5, 7.5)
    scatter("field_hay", x0 - 6, x1 + 6, 8.0, 5.0, 8.0, p_haystack, 1)
    scatter("field_tree", x0 - 6, x1 + 6, 7.0, 12, 16, p_tree, 2)
    p_birds("field_birds", x0 - 8, 22)


def p_baretree(n, x, y, s=1.0):
    """a leafless, twisted tree for ghost stories"""
    m = mat((0.22, 0.17, 0.14))
    cylinder(n + "_trunk", None, (x, y, 1.1 * s), 0.17 * s, 2.2 * s, rot=(0, 0.08, 0), material=m, seg=10)
    rnd = _rnd(n)
    for i in range(6):
        a = rnd.uniform(-1.2, 1.2)
        z = rnd.uniform(1.5, 2.3) * s
        ln = rnd.uniform(0.7, 1.3) * s
        cylinder(f"{n}_br{i}", None, (x + math.sin(a) * ln * 0.45, y, z + math.cos(a) * ln * 0.45), 0.05 * s, ln,
                 rot=(0, a, 0), material=m, seg=6)


def p_grave(n, x, y, s=1.0):
    m = mat((0.55, 0.56, 0.58))
    box(n + "_stone", None, (x, y, 0.35 * s), (0.5 * s, 0.15 * s, 0.7 * s), m, rot=(0, 0.08, 0))
    cylinder(n + "_top", None, (x - 0.03, y, 0.7 * s), 0.25 * s, 0.15 * s, rot=(math.pi / 2, 0, 0), material=m, seg=16)


def p_ruin(n, x, y, s=1.0):
    """a broken, abandoned hut"""
    wall = mat((0.45, 0.36, 0.28))
    cylinder(n + "_wall", None, (x, y, 0.55 * s), 1.1 * s, 1.1 * s, material=wall, seg=14)
    cone(n + "_roof", None, (x + 0.2 * s, y, 1.55 * s), 1.4 * s, 0.1 * s, 1.0 * s, mat((0.35, 0.30, 0.18)), rot=(0, 0.35, 0), seg=14)
    box(n + "_door", None, (x, y - 1.07 * s, 0.5 * s), (0.5 * s, 0.06, 0.95 * s), mat((0.02, 0.02, 0.03), flat=True))
    box(n + "_plank", None, (x, y - 1.12 * s, 0.6 * s), (0.7 * s, 0.05, 0.08 * s), mat(WOOD), rot=(0, 0.5, 0))


def p_fog(n, x, y, s=1.0):
    m = ghost_mat((0.75, 0.82, 0.85))
    for i in range(4):
        ellipsoid(f"{n}_{i}", None, (x + (i - 1.5) * 2.0 * s, y + (i % 2) * 0.8, 0.06), (1.1 * s, 0.35 * s, 0.12 * s), m, 16, ink=0)


PROPS.update({"baretree": (p_baretree, 1.0, "back"), "grave": (p_grave, 1.0, "side"), "ruin": (p_ruin, 1.0, "back"),
              "fog": (p_fog, 1.0, "front")})


def bg_haunted(x0, x1):
    ground("haunted", (0.20, 0.24, 0.18), x0, x1)
    for i, x in enumerate(range(int(x0) - 10, int(x1) + 12, 11)):
        p_hill(f"haunt_hill{i}", x, 34, 1.2, (0.12, 0.18, 0.16))
    p_banyan("haunt_banyan", (x0 + x1) / 2 + 4.5, 6.5, 1.3)
    scatter("haunt_tree", x0 - 6, x1 + 6, 4.0, 4, 10, p_baretree, 1, sizes=(0.9, 1.4))
    scatter("haunt_ruin", x0 - 6, x1 + 6, 10.0, 6, 9, p_ruin, 2)
    scatter("haunt_grave", x0 - 4, x1 + 4, 3.0, 2.5, 4.5, p_grave, 3, avoid=2.5, sizes=(0.7, 1.0))
    scatter("haunt_fog", x0 - 8, x1 + 8, 7.0, 3.0, 7.0, p_fog, 4, avoid=0, sizes=(0.7, 1.0))


def bg_plain(x0, x1):
    c = hex_rgb(P.get("bgColor", "#8ecae6"))
    ground("plain", tuple(v * 0.8 for v in c), x0, x1)


def bg_studio(x0, x1):
    ground("studio", GROUND["studio"], x0, x1)


def bg_image(x0, x1):
    path = P.get("bgImage")
    if not path or not os.path.exists(path):
        log("Background image missing - using plain colour.")
        bg_plain(x0, x1)
        return
    m, img = image_material(path)
    plane_y = 8.0
    dist = plane_y + 8.0
    kx, ky = frame_k()
    fw, fh = kx * dist * 1.25, ky * dist * 1.25
    ia = img.size[0] / max(1, img.size[1])
    pw, ph = (fh * ia, fh) if ia > fw / fh else (fw, fw / ia)
    plane("bg_image", None, ((x0 + x1) / 2, plane_y, ph * 0.42), pw, ph, m, (math.pi / 2, 0, 0))


# ---------------------------------------------------------------- town / sea objects (lit windows at night)
LIT_RGB = (1.0, 0.84, 0.42)
BUILDING_WALLS = [(0.93, 0.80, 0.62), (0.80, 0.52, 0.42), (0.72, 0.80, 0.86), (0.95, 0.90, 0.80), (0.62, 0.70, 0.62),
                  (0.88, 0.70, 0.50), (0.78, 0.74, 0.86)]
CAR_COLORS = [(0.86, 0.18, 0.18), (0.20, 0.45, 0.82), (0.98, 0.78, 0.20), (0.25, 0.62, 0.36), (0.92, 0.92, 0.90)]


def lit_mat(strength=1.4):
    return mat(LIT_RGB, emit=True, strength=strength)


def p_building(n, x, y, s=1.0, floors=None, wall=None, width=None, depth=3.0, lit=0.6):
    """a multi-storey town building: window grid on every floor, a shop / door on the ground floor;
    at night a part of the windows light up"""
    rnd = _rnd(n)
    floors = floors or rnd.randint(3, 6)
    w = (width or rnd.choice((3.2, 3.8, 4.4))) * s
    d = depth * s
    g, fh = 1.5 * s, 1.05 * s            # ground floor / upper floor heights
    h = g + (floors - 1) * fh + 0.25 * s
    wall = wall or rnd.choice(BUILDING_WALLS)
    box(n + "_body", None, (x, y, h / 2), (w, d, h), mat(wall))
    box(n + "_roof", None, (x, y, h + 0.07 * s), (w + 0.18 * s, d + 0.18 * s, 0.14 * s), mat(shade(wall, 0.72)))
    fy = y - d / 2 - 0.03     # just in front of the wall
    cols = max(2, int(w / (0.95 * s)))
    frames, glass, glow, ledges = [], [], [], []
    ww, wh = 0.50 * s, 0.62 * s
    for fl in range(1, floors):
        zc = g + (fl - 1) * fh + fh * 0.52
        ledges.append((x, g + (fl - 1) * fh + 0.03 * s, w, 0.07 * s))
        for c in range(cols):
            xc = x - w / 2 + (c + 0.5) * w / cols
            frames.append((xc, zc, ww + 0.10 * s, wh + 0.10 * s))
            glass.append((xc, zc, ww, wh))
            if rnd.random() < lit:
                glow.append((xc, zc, ww, wh))
    panels(n + "_ledges", None, fy + 0.01, ledges, mat(shade(wall, 0.82)))
    panels(n + "_frames", None, fy, frames, mat(shade(wall, 1.18)))
    panels(n + "_glass", None, fy - 0.02, glass, mat((0.42, 0.62, 0.80)))
    if glow:
        panels(n + "_glow", None, fy - 0.04, glow, lit_mat())
        NIGHT_ONLY.append(GROUP[-1])
    # ground floor: a door in the middle and shop windows with an awning
    panels(n + "_door", None, fy, [(x, 0.55 * s, 0.62 * s, 1.1 * s)], mat((0.42, 0.26, 0.14)))
    shop = [(x - w * 0.30, 0.75 * s, w * 0.30, 0.80 * s), (x + w * 0.30, 0.75 * s, w * 0.30, 0.80 * s)]
    panels(n + "_shop", None, fy, shop, mat((0.40, 0.58, 0.72)))
    panels(n + "_shoplit", None, fy - 0.025, shop, lit_mat(1.1))
    NIGHT_ONLY.append(GROUP[-1])
    box(n + "_awning", None, (x, y - d / 2 - 0.25 * s, 1.32 * s), (w * 0.92, 0.5 * s, 0.07 * s),
        mat(rnd.choice([(0.85, 0.25, 0.25), (0.20, 0.55, 0.55), (0.95, 0.65, 0.20)])), rot=(-0.25, 0, 0))


def p_streetlight(n, x, y, s=1.0):
    """a street light: pole, arm and lamp; the lamp glows and lights the ground at night"""
    m_pole = mat((0.28, 0.30, 0.33))
    cylinder(n + "_pole", None, (x, y, 2.1 * s), 0.07 * s, 4.2 * s, material=m_pole, seg=12)
    cylinder(n + "_foot", None, (x, y, 0.15 * s), 0.14 * s, 0.30 * s, material=m_pole, seg=12)
    limb(n + "_arm", None, (x, y, 4.05 * s), (x + 0.85 * s, y, 4.25 * s), 0.04 * s, 0.035 * s, m_pole, seg=8)
    box(n + "_head", None, (x + 0.95 * s, y, 4.22 * s), (0.50 * s, 0.30 * s, 0.12 * s), m_pole)
    ellipsoid(n + "_bulb", None, (x + 0.95 * s, y, 4.14 * s), (0.20 * s, 0.13 * s, 0.07 * s), mat((0.95, 0.93, 0.80)), 12, ink=0)
    ellipsoid(n + "_glow", None, (x + 0.95 * s, y, 4.13 * s), (0.22 * s, 0.15 * s, 0.08 * s), lit_mat(2.2), 12, ink=0)
    NIGHT_ONLY.append(GROUP[-1])
    cylinder(n + "_pool", None, (x + 0.8 * s, y - 0.2, 0.008), 1.0, 0.004, material=mat((0.62, 0.55, 0.36), emit=True, strength=0.9),
             seg=28, ink=0)
    GROUP[-1].scale = (1.6 * s, 1.0 * s, 1)
    NIGHT_ONLY.append(GROUP[-1])


def p_car(n, x, y, s=1.0, color=None):
    """a small rounded cartoon car (side on), headlights glowing at night"""
    rnd = _rnd(n)
    col = color or rnd.choice(CAR_COLORS)
    m_body = mat(col)
    box(n + "_body", None, (x, y, 0.62 * s), (3.0 * s, 1.45 * s, 0.60 * s), m_body)
    for sx in (-1, 1):
        ellipsoid(n + "_end%d" % sx, None, (x + sx * 1.42 * s, y, 0.62 * s), (0.22 * s, 0.72 * s, 0.30 * s), m_body, 16, ink=0)
    ellipsoid(n + "_cabin", None, (x - 0.15 * s, y, 0.92 * s), (0.98 * s, 0.66 * s, 0.56 * s), m_body, 24)
    m_glass = mat((0.40, 0.60, 0.80))
    for wy in (-1, 1):   # two side windows on each side
        for wx in (-0.40, 0.38):
            ellipsoid(n + "_win", None, (x + (wx - 0.15) * s, y + wy * 0.565 * s, 1.08 * s), (0.30 * s, 0.05 * s, 0.17 * s),
                      m_glass, 16, ink=0.01)
    for sx in (-1, 1):   # windscreen and rear window
        ellipsoid(n + "_screen", None, (x + (sx * 0.84 - 0.15) * s, y, 1.07 * s), (0.07 * s, 0.44 * s, 0.17 * s), m_glass, 16,
                  rot=(0, -sx * 0.7, 0), ink=0.01)
    m_tyre, m_hub = mat((0.10, 0.10, 0.11)), mat((0.75, 0.75, 0.78))
    for wx in (-1.0, 1.0):
        for wy in (-1, 1):
            cylinder(n + "_tyre", None, (x + wx * s, y + wy * 0.66 * s, 0.34 * s), 0.34 * s, 0.24 * s, rot=(math.pi / 2, 0, 0),
                     material=m_tyre, seg=20)
            cylinder(n + "_hub", None, (x + wx * s, y + wy * 0.70 * s, 0.34 * s), 0.15 * s, 0.24 * s, rot=(math.pi / 2, 0, 0),
                     material=m_hub, seg=14, ink=0)
    m_bump = mat((0.62, 0.62, 0.66))
    for sx in (-1, 1):
        box(n + "_bumper%d" % sx, None, (x + sx * 1.6 * s, y, 0.42 * s), (0.14 * s, 1.40 * s, 0.16 * s), m_bump)
    for wy in (-0.45, 0.45):
        sphere(n + "_headlight", None, (x + 1.58 * s, y + wy * s, 0.70 * s), 0.10 * s, material=mat((0.98, 0.95, 0.75)), seg=10, ink=0)
        sphere(n + "_headglow", None, (x + 1.60 * s, y + wy * s, 0.70 * s), 0.11 * s, material=lit_mat(2.0), seg=10, ink=0)
        NIGHT_ONLY.append(GROUP[-1])
        sphere(n + "_taillight", None, (x - 1.58 * s, y + wy * s, 0.72 * s), 0.08 * s, material=mat((0.90, 0.15, 0.15)), seg=10, ink=0)


def p_ship(n, x, y, s=1.0):
    """a big wooden sailing ship with three masts (portholes light up at night)"""
    m_wood, m_dark = mat((0.50, 0.28, 0.15)), mat((0.32, 0.18, 0.10))
    hull(n + "_hull", None, (x, y, 1.0 * s), 7.0 * s, 1.1 * s, 1.25 * s, m_wood)
    hull(n + "_band", None, (x, y, 0.55 * s), 6.9 * s, 1.14 * s, 0.80 * s, m_dark, ink=0, sheer=0.15)
    box(n + "_cabin", None, (x - 2.3 * s, y, 1.45 * s), (1.5 * s, 1.3 * s, 0.9 * s), mat((0.92, 0.86, 0.72)))
    box(n + "_cabinroof", None, (x - 2.3 * s, y, 1.94 * s), (1.7 * s, 1.45 * s, 0.10 * s), m_dark)
    ports = []
    for k in range(4):
        u = (k - 1.5) * 0.8 / 3.5
        wu = (1 - u * u) ** 0.55 if u > 0 else (1 - u ** 6) ** 0.5
        ports.append((x + (k - 1.5) * 0.8 * s, y - (1.1 * wu * 0.97 + 0.02) * s, 0.72 * s))
    for i, p in enumerate(ports):
        sphere(f"{n}_port{i}", None, p, 0.10 * s, (1, 0.45, 1), mat((0.12, 0.10, 0.10)), 10, ink=0)
        sphere(f"{n}_portlit{i}", None, (p[0], p[1] - 0.02, p[2]), 0.10 * s, (1, 0.45, 1), lit_mat(1.6), 10, ink=0)
        NIGHT_ONLY.append(GROUP[-1])
    m_sail = mat((0.97, 0.94, 0.84))
    for k, (mx, mh) in enumerate(((-1.0, 4.2), (0.7, 5.2), (2.2, 3.8))):
        cylinder(f"{n}_mast{k}", None, (x + mx * s, y, (1.0 + mh / 2) * s), 0.07 * s, mh * s, material=m_dark, seg=10)
        for j, (zf, wf) in enumerate(((0.38, 1.0), (0.72, 0.75))):
            zc = (1.0 + mh * zf) * s
            sw = 1.05 * wf * s
            cylinder(f"{n}_yard{k}{j}", None, (x + mx * s, y - 0.05, zc + 0.62 * wf * s), 0.035 * s, sw * 2.1,
                     rot=(0, math.pi / 2, 0), material=m_dark, seg=8, ink=0)
            ellipsoid(f"{n}_sail{k}{j}", None, (x + mx * s, y - 0.12 * s, zc), (sw, 0.10 * s, 0.62 * wf * s), m_sail, 20)
        box(f"{n}_flag{k}", None, (x + mx * s + 0.25 * s, y, (1.0 + mh) * s + 0.1 * s), (0.5 * s, 0.03, 0.28 * s),
            mat((0.85, 0.15, 0.18)))
    limb(n + "_bowsprit", None, (x + 3.2 * s, y, 1.25 * s), (x + 4.6 * s, y, 1.9 * s), 0.06 * s, 0.03 * s, m_dark, seg=8)


def p_road(n, x, y, s=1.0, length=60.0):
    """a tarred road along the screen with a dashed centre line and white edge lines"""
    wd = 3.4 * s
    plane(n + "_tar", None, (x, y, 0.012), length, wd, mat((0.30, 0.30, 0.33)))
    m_line = mat((0.95, 0.95, 0.92))
    flats(n + "_edges", None, 0.02, [(x, y - wd / 2 + 0.15, length, 0.08), (x, y + wd / 2 - 0.15, length, 0.08)], m_line)
    dashes, xx = [], x - length / 2
    while xx < x + length / 2:
        dashes.append((xx, y, 1.2, 0.12))
        xx += 2.6
    flats(n + "_dash", None, 0.02, dashes, m_line)


def p_hut_lit(n, x, y, s=1.0):
    """village hut with a small window and a door that glow warm at night"""
    p_hut(n, x, y, s)
    box(n + "_win", None, (x + 0.62 * s, y - 0.92 * s, 0.95 * s), (0.30 * s, 0.06, 0.26 * s), mat((0.25, 0.16, 0.10)), ink=0)
    box(n + "_winlit", None, (x + 0.62 * s, y - 0.95 * s, 0.95 * s), (0.27 * s, 0.04, 0.23 * s), lit_mat(1.5), ink=0)
    NIGHT_ONLY.append(GROUP[-1])
    box(n + "_doorlit", None, (x, y - 1.13 * s, 0.6 * s), (0.40 * s, 0.03, 0.98 * s), mat((0.95, 0.62, 0.28), emit=True, strength=1.1), ink=0)
    NIGHT_ONLY.append(GROUP[-1])


PROPS.update({"ship": (p_ship, 1.0, "far"), "car": (p_car, 1.0, "side"), "building": (p_building, 1.0, "far"),
              "road": (p_road, 1.0, "road"), "streetlight": (p_streetlight, 1.0, "side")})


def _tree_mix(dense):
    def fn(n, x, y, s):
        k = int(abs(x * 7 + y * 3)) % (5 if dense else 4)
        if k == 0:
            p_pine(n, x, y, s * 1.2)
        elif k == 1 and y > 6:
            p_banyan(n, x, y, s)
        elif k == 4:
            p_banana(n, x, y, s)
        else:
            p_tree(n, x, y, s, k)
    return fn


def bg_forestvillage(x0, x1):
    """a village at the edge of a dense forest: huts in front of the trees, forest behind and at the sides"""
    ground("fvillage", GROUND["forestvillage"], x0, x1)
    plane("fvillage_grass", None, ((x0 + x1) / 2, 30, 0.005), (x1 - x0) + 160, 44, mat((0.32, 0.58, 0.26)))
    for i, x in enumerate(range(int(x0) - 10, int(x1) + 12, 10)):
        p_hill(f"fvillage_hill{i}", x, 36, 1.3, (0.18, 0.44, 0.20))
    sun_disc("fvillage_sun", (x0 + x1) / 2 + 6, 34, 8.0, 1.4)
    clouds("fvillage_cloud", [x0 - 4 + i * 8 for i in range(int((x1 - x0) / 8) + 3)], 30, 6.0, 7.5)

    # a row of huts just behind the characters (one on each side of the middle), banana plants / hay between
    cx = (x0 + x1) / 2
    rnd = _rnd("fvillage")
    k = -int((x1 - x0) / 13) - 2
    while k <= int((x1 - x0) / 13) + 2:
        hx_ = cx + 6.5 * k + 3.25 + rnd.uniform(-0.6, 0.6)
        p_hut_lit("fvillage_hut%d" % k, hx_, rnd.uniform(4.6, 5.6), rnd.uniform(0.85, 1.0))
        if k % 3 == 0:
            p_haystack("fvillage_hay%d" % k, hx_ + 3.2, 6.6, 0.75)
        else:
            p_banana("fvillage_banana%d" % k, hx_ + 3.2, 6.8, rnd.uniform(0.9, 1.1))
        k += 1
    trees = _tree_mix(True)
    scatter("fvillage_fA", x0 - 8, x1 + 8, 2.0, 8.0, 11.5, trees, 2, sizes=(1.0, 1.35))
    scatter("fvillage_fB", x0 - 8, x1 + 8, 2.4, 11.5, 16.0, trees, 3, sizes=(1.1, 1.5))
    scatter("fvillage_fC", x0 - 10, x1 + 10, 3.0, 16.0, 22.0, lambda n, x, y, s: p_pine(n, x, y, s * 1.4), 4, sizes=(1.0, 1.4))
    # forest also reaches forward at both sides
    scatter("fvillage_side", x0 - 6, x1 + 6, 2.2, 2.6, 4.0, lambda n, x, y, s: trees(n, x, y, s) if abs(x - (x0 + x1) / 2) > 7.5
            else None, 5, avoid=6.0)
    scatter("fvillage_bush", x0 - 4, x1 + 4, 3.0, 1.8, 3.0, lambda n, x, y, s: p_bush(n, x, y, s, (0.18, 0.50, 0.22)), 6, avoid=2.4,
            sizes=(0.7, 1.0))
    p_birds("fvillage_birds", x0 - 8, 22)


def bg_sea(x0, x1):
    """open sea to the horizon with waves and a ship far away; the characters stand on the sandy shore in front"""
    cx, W = (x0 + x1) / 2, (x1 - x0) + 160
    plane("sea_sand", None, (cx, -12, 0), W, 30, mat(GROUND["sea"]))
    plane("sea_wet", None, (cx, 2.75, 0.003), W, 0.9, mat((0.80, 0.70, 0.50)))
    plane("sea_near", None, (cx, 9.2, 0.006), W + 40, 12, mat((0.22, 0.64, 0.82)))
    plane("sea_far", None, (cx, 107.6, 0.005), W + 400, 185, mat((0.12, 0.44, 0.74)))
    rnd = _rnd("sea")
    m_foam = mat((0.96, 0.98, 1.0))
    xx = x0 - 60
    while xx < x1 + 60:
        ellipsoid("sea_foam", None, (xx, 3.18 + rnd.uniform(-0.05, 0.05), 0.012), (rnd.uniform(0.6, 1.0), 0.13, 0.025), m_foam, 12, ink=0)
        xx += rnd.uniform(1.1, 1.6)
    waves, dark = [], []
    for i in range(int(W * 1.6)):
        yy = 4.0 + (rnd.random() ** 1.6) * 70
        wx = cx + rnd.uniform(-W / 2, W / 2) * (0.6 + yy / 60)
        ln = rnd.uniform(0.5, 1.1) * (1 + yy / 25)
        (waves if i % 3 else dark).append((wx, yy, ln, 0.07 * (1 + yy / 18)))
    flats("sea_waves", None, 0.011, waves, mat((0.80, 0.93, 1.0)))
    flats("sea_waves_dark", None, 0.010, dark, mat((0.10, 0.40, 0.66)))
    # a wooden jetty out into the water at one side
    jx = cx + 5.6
    box("sea_jetty", None, (jx, 5.6, 0.55), (1.6, 7.2, 0.14), mat((0.58, 0.40, 0.22)))
    for k in range(6):
        for sx in (-1, 1):
            cylinder("sea_post", None, (jx + sx * 0.75, 2.4 + k * 1.35, 0.35), 0.08, 1.0, material=mat((0.42, 0.28, 0.16)), seg=10)
    p_boat("sea_boat", jx + 2.2, 6.6, 0.8)
    p_ship("sea_ship", cx - 7.0, 36, 1.3)
    p_rock("sea_rock1", cx - 6.5, 1.8, 0.9)
    p_rock("sea_rock2", cx + 9.5, 1.2, 0.7)
    p_palm("sea_palm", cx - 9.5, 0.8, 1.0)
    sun_disc("sea_sun", cx + 8, 60, 6.5, 2.6)
    clouds("sea_cloud", [x0 - 4 + i * 8 for i in range(int((x1 - x0) / 8) + 3)], 40, 6.5, 8.5)
    p_birds("sea_gulls", x0 - 8, 18)


def bg_city(x0, x1):
    """a town street: footpath in front (the characters stand here), a road with markings, street lights,
    a parked car, multi-storey buildings with window grids behind (lit windows at night)"""
    cx, W = (x0 + x1) / 2, (x1 - x0) + 80
    ground("city", GROUND["city"], x0, x1)
    tiles = [(xx, -1.6, 0.035, 7.4) for xx in [cx + k * 1.5 for k in range(-int(W / 3), int(W / 3))]]
    flats("city_tiles", None, 0.004, tiles, mat((0.60, 0.60, 0.58)))
    m_kerb = mat((0.80, 0.80, 0.78))
    box("city_kerb", None, (cx, 2.32, 0.08), (W, 0.22, 0.16), m_kerb)
    p_road("city_road", cx, 4.75, 1.3, W)
    box("city_kerb2", None, (cx, 7.18, 0.08), (W, 0.22, 0.16), m_kerb)
    plane("city_path2", None, (cx, 8.4, 0.004), W, 2.3, mat((0.74, 0.73, 0.70)))
    xx, i = x0 - 14, 0
    while xx < x1 + 14:
        wd = _rnd("cityw%d" % i).choice((3.4, 3.8, 4.4))
        p_building("city_b%d" % i, xx + wd / 2, 11.1, 1.0, width=wd)
        xx += wd + 0.25
        i += 1
    xx, i = x0 - 20, 0
    while xx < x1 + 20:
        wd = _rnd("cityf%d" % i).choice((4.0, 5.0, 6.0))
        p_building("city_f%d" % i, xx + wd / 2, 19.0, 1.25, floors=_rnd("cityf%d" % i).randint(6, 9), width=wd / 1.25,
                   wall=_rnd("cityc%d" % i).choice([(0.62, 0.68, 0.78), (0.70, 0.72, 0.80), (0.58, 0.62, 0.72)]), lit=0.45)
        xx += wd + 0.4
        i += 1
    for k in range(-int(W / 14) - 1, int(W / 14) + 2):
        p_streetlight("city_light%d" % k, cx + 3.6 + 7.2 * k, 2.0, 1.0)
    p_car("city_car1", cx + 5.8, 6.1, 1.0, (0.86, 0.18, 0.18))
    p_car("city_car2", cx - 10.5, 6.1, 1.0, (0.20, 0.45, 0.82))
    for k, tx in enumerate((cx - 6.5, cx + 9.5, cx - 15)):
        p_tree("city_tree%d" % k, tx, 8.4, 0.75, 1)
    sun_disc("city_sun", cx + 6, 40, 9.5, 1.6)
    clouds("city_cloud", [x0 - 4 + i * 8 for i in range(int((x1 - x0) / 8) + 3)], 34, 8.0, 10.0)


def bg_road(x0, x1):
    """a country road: the road the characters stand / walk on, another road running straight into the
    distance, fields and trees on both sides"""
    cx, W = (x0 + x1) / 2, (x1 - x0) + 160
    ground("road", GROUND["road"], x0, x1)
    p_road("road_main", cx, 0.0, 1.0, W)
    m_tar, m_line = mat((0.30, 0.30, 0.33)), mat((0.95, 0.95, 0.92))
    plane("road_far", None, (cx, 81.0, 0.011), 3.4, 158.6, m_tar)
    flats("road_far_dash", None, 0.019, [(cx, 3.0 + 3.6 * k, 0.12, 1.6) for k in range(44)], m_line)
    flats("road_far_edge", None, 0.019, [(cx - 1.55, 81.0, 0.08, 158.6), (cx + 1.55, 81.0, 0.08, 158.6)], m_line)
    # fields: green crop rows on the left, yellow mustard on the right, both running into the distance
    plane("road_fieldL", None, (cx - 32, 62, 0.004), 58, 120, mat((0.48, 0.70, 0.28)))
    plane("road_fieldR", None, (cx + 32, 62, 0.004), 58, 120, mat((0.62, 0.72, 0.28)))
    rows_l = [(cx - 3.2 - 1.5 * k, 62, 0.55, 118) for k in range(36)]
    rows_r = [(cx + 3.2 + 1.5 * k, 62, 0.65, 118) for k in range(36)]
    flats("road_rowsL", None, 0.008, rows_l, mat((0.30, 0.56, 0.20)))
    flats("road_rowsR", None, 0.008, rows_r, mat((0.94, 0.82, 0.24)))
    for k in range(14):
        yy = 4.5 + k * 5.0
        for sx in (-1, 1):
            p_tree("road_tree%d%d" % (k, sx), cx + sx * (2.9 + 0.1 * k), yy, 0.9, (k + (sx > 0)) % 3)
    for k in range(9):   # telegraph poles + wire on the right
        py = 6 + k * 9.0
        cylinder("road_pole%d" % k, None, (cx + 4.4, py, 1.9), 0.06, 3.8, material=mat(WOOD), seg=8)
        box("road_bar%d" % k, None, (cx + 4.4, py, 3.6), (0.8, 0.06, 0.06), mat(WOOD), ink=0)
        if k:
            limb("road_wire%d" % k, None, (cx + 4.4, py - 9.0, 3.62), (cx + 4.4, py, 3.62), 0.012, 0.012, mat(DARK), seg=4, ink=0)
    rnd = _rnd("roadfield")
    for k in range(16):
        side = -1 if k % 2 else 1
        p_tree("road_ft%d" % k, cx + side * rnd.uniform(9, 30), rnd.uniform(14, 60), rnd.uniform(1.0, 1.4), k % 3)
    for i, x in enumerate(range(int(cx) - 60, int(cx) + 62, 24)):
        p_hill(f"road_hill{i}", x, 125, 3.2, (0.34, 0.60, 0.32) if i % 2 else (0.30, 0.54, 0.30))
    # grass verge with bushes along the near road
    scatter("road_bush", x0 - 6, x1 + 6, 3.2, 2.2, 3.4, lambda n, x, y, s: p_bush(n, x, y, s * 0.7) if abs(x - cx) > 3.5 else None, 7,
            avoid=3.5, sizes=(0.8, 1.0))
    sun_disc("road_sun", cx + 7, 60, 9.0, 2.2)
    clouds("road_cloud", [x0 - 4 + i * 8 for i in range(int((x1 - x0) / 8) + 3)], 34, 7.0, 9.0)
    p_birds("road_birds", x0 - 8, 22)


BUILDERS = {"sky": bg_sky, "forest": bg_forest, "jungle": lambda a, b: bg_forest(a, b, True), "village": bg_village,
            "night": bg_night, "room": bg_room, "school": bg_school, "beach": bg_beach, "river": bg_river,
            "mountain": bg_mountain, "temple": bg_temple, "palace": bg_palace, "field": bg_field,
            "plain": bg_plain, "image": bg_image, "studio": bg_studio, "haunted": bg_haunted,
            "forestvillage": bg_forestvillage, "sea": bg_sea, "city": bg_city, "road": bg_road}

# ============================================================================ world (sky colour)
world = bpy.data.worlds.new("World")
scene.world = world
try:
    world.use_nodes = True
except Exception:
    pass
wnt = world.node_tree
bg_node = next((n for n in wnt.nodes if n.type == "BACKGROUND"), None)
if bg_node is None:
    bg_node = wnt.nodes.new("ShaderNodeBackground")
    w_out = next((n for n in wnt.nodes if n.type == "OUTPUT_WORLD"), None) or wnt.nodes.new("ShaderNodeOutputWorld")
    wnt.links.new(bg_node.outputs[0], w_out.inputs[0])
bg_node.inputs[1].default_value = 1.0

# 3D styles: a warm key light with soft shadows + a cool fill light from the other side
SUN = {}
if PBR:
    key_l = bpy.data.lights.new("KeyLight", "SUN")
    key_l.energy = 3.2
    key_l.color = (1.0, 0.96, 0.88)
    try:
        key_l.angle = math.radians(12)
    except Exception:
        pass
    key_o = bpy.data.objects.new("KeyLight", key_l)
    COLL.objects.link(key_o)
    key_o.rotation_euler = (math.radians(52), 0, math.radians(-35))
    fill_l = bpy.data.lights.new("FillLight", "SUN")
    fill_l.energy = 0.9
    fill_l.color = (0.80, 0.88, 1.0)
    try:
        fill_l.use_shadow = False
    except Exception:
        pass
    fill_o = bpy.data.objects.new("FillLight", fill_l)
    COLL.objects.link(fill_o)
    fill_o.rotation_euler = (math.radians(65), 0, math.radians(140))
    # a rim light from behind: the bright edge round the characters that animated films use to lift them
    # off the background
    rim_l = bpy.data.lights.new("RimLight", "SUN")
    rim_l.energy = 2.0
    rim_l.color = (1.0, 0.97, 0.92)
    for attr, val in (("use_shadow", False), ("specular_factor", 0.0)):   # no glare off the ground
        try:
            setattr(rim_l, attr, val)
        except Exception:
            pass
    rim_o = bpy.data.objects.new("RimLight", rim_l)
    COLL.objects.link(rim_o)
    # low and from behind: it grazes the ground (hardly lights it) but catches the edges of the characters
    rim_o.rotation_euler = (math.radians(-80), 0, math.radians(15))
    SUN.update(key=key_l, fill=fill_l, rim=rim_l)


# ============================================================================ visibility helpers
starts = [1] + [fr(s["start"]) for s in SCENES[1:]]


def schedule(pred):
    out, prev = [], None
    for i, s in enumerate(SCENES):
        v = bool(pred(i, s))
        if v != prev:
            out.append((starts[i], v))
            prev = v
    return out


def apply_visibility(objs, sched):
    if all(v for _, v in sched):
        return
    if not any(v for _, v in sched):
        for o in objs:
            o.hide_render = True
        return
    for o in objs:
        for f, v in sched:
            o.hide_render = not v
            o.keyframe_insert("hide_render", frame=f)


def time_of(s):
    t = (s.get("time") or "").lower()
    if s.get("background") == "night":
        return "night"
    if s.get("background") == "haunted" and t not in ("night", "evening"):
        return "spooky"
    return t if t in ("night", "evening", "spooky") else "day"


# ============================================================================ build characters
set_interp("CONSTANT")
characters = {}
used_ids = []
for s in SCENES:
    for c in s.get("cast", []):
        if c["id"] not in used_ids:
            used_ids.append(c["id"])
for cid in used_ids:
    spec = CHARS.get(cid, {"base": "boy"})
    ch = build_character(cid, spec)
    ch["spec"] = spec
    ch["name"] = spec.get("name", cid)
    characters[cid] = ch
    apply_visibility(ch["meshes"], schedule(lambda i, s, k=cid: any(c["id"] == k for c in s.get("cast", []))))
log("Characters: " + ", ".join("%s (%s)" % (c["name"], c["spec"].get("base")) for c in characters.values()))


def measure_reach(chars):
    """how far each animal / bird / snake really reaches in front (nose, beak, trunk) and behind (tail) of its
    centre - a long head on a long neck (horse, camel) reaches well past half the body length, so two of them facing
    each other overlapped. Measured from the built meshes (every character still stands at x = 0)."""
    try:
        bpy.context.view_layer.update()
    except Exception:
        return
    for ch in chars.values():
        if ch["kind"] == "human":
            continue
        lo, hi = 0.0, 0.0
        for ob in ch["meshes"]:
            if ob.type != "MESH" or "_shadow" in ob.name:
                continue
            M = ob.matrix_world
            for v in ob.data.vertices:
                x = (M @ v.co).x
                lo, hi = min(lo, x), max(hi, x)
        if hi > lo:
            ch["reach"] = (-lo + 0.12, hi + 0.12)   # (behind, in front) + a little air


measure_reach(characters)

# ============================================================================ animation helpers
def K(ob, path, idx, f, val):
    getattr(ob, path)[idx] = val
    ob.keyframe_insert(path, index=idx, frame=f)


WALK_SPEED = {"walk": 1.1, "run": 2.6, "enter": 1.3, "exit": 1.4, "chase": 2.8, "fly": 1.15, "swim": 0.8}
TRAVEL = set(WALK_SPEED)


def speed_k(ch):
    """walking speed factor: children are slower, a crawling baby much slower"""
    if ch.get("speed_k"):
        return ch["speed_k"]
    return 0.75 if ch["kind"] == "human" and ch["size"] < 0.8 else 1.0


def facing_angle(ch, direction):
    """root rotation (humans) / mirror sign (animals) for a direction: +1 right, -1 left, 0 camera"""
    if ch["kind"] == "human":
        # a photo face is flat, so it must keep looking towards the camera
        return (0.38 if ch.get("jaw") is not None else 1.15) * direction
    return 1.0 if direction >= 0 else -1.0


def set_facing(ch, f, value):
    if ch["kind"] == "human":
        K(ch["root"], "rotation_euler", 2, f, value)
    else:
        K(ch["root"], "scale", 0, f, ch["size"] * (1 if value >= 0 else -1))


def expr(ch, f, kind):
    """eyebrow expression: none, angry, sad, surprised, happy"""
    br = ch.get("brows")
    if not br:
        return
    rot = {"angry": 0.38, "sad": -0.32}.get(kind, 0.0)
    lift = {"surprised": 0.055, "happy": 0.025, "sad": 0.01}.get(kind, 0.0)
    K(br["L"], "rotation_euler", 1, f, rot)
    K(br["R"], "rotation_euler", 1, f, -rot)
    K(br["L"], "location", 2, f, 0.645 + lift)
    K(br["R"], "location", 2, f, 0.645 + lift)


def rest(ch, f, x, face):
    K(ch["root"], "location", 0, f, x)
    set_facing(ch, f, face)
    pose = ch["pose"]
    K(pose, "location", 0, f, 0.0)
    K(pose, "location", 2, f, ch.get("base_z", 0.0))
    K(pose, "rotation_euler", 0, f, 0.0)
    K(pose, "rotation_euler", 1, f, 0.0)
    K(ch["head"], "rotation_euler", 0, f, 0.0)
    K(ch["head"], "rotation_euler", 1, f, 0.0)
    SS(ch, f, 1.0)
    if ch["kind"] == "human":
        for arm, sgn in ((ch["arm_r"], -1), (ch["arm_l"], 1)):
            K(arm, "rotation_euler", 0, f, 0.0)
            K(arm, "rotation_euler", 1, f, 0.12 * sgn)
        K(ch["leg_l"], "rotation_euler", 0, f, 0.0)
        K(ch["leg_r"], "rotation_euler", 0, f, 0.0)
        expr(ch, f, "none")
        if ch.get("baby"):   # a baby's resting pose: sitting on the ground, legs stretched out in front
            lf = ch["lift"]
            K(lf, "location", 1, f, 0.0)
            K(lf, "location", 2, f, ch["sit_z"])
            K(lf, "rotation_euler", 0, f, 0.0)
            K(lf, "rotation_euler", 1, f, 0.0)
            for leg, sgn in ((ch["leg_l"], -1), (ch["leg_r"], 1)):
                K(leg, "rotation_euler", 0, f, -1.45)
                K(leg, "rotation_euler", 2, f, 0.22 * sgn)
            for arm, sgn in ((ch["arm_r"], -1), (ch["arm_l"], 1)):
                K(arm, "rotation_euler", 0, f, -0.25)
                K(arm, "rotation_euler", 1, f, 0.30 * sgn)
    elif ch["kind"] == "snake":
        snake_rest(ch, f)
    elif ch["kind"] == "quad":
        for leg, _ in ch["legs"]:
            K(leg, "rotation_euler", 1, f, 0.0)
        K(ch["tail"], "rotation_euler", 1, f, 0.0)
        if ch.get("sitctl") is not None:
            K(ch["sitctl"], "location", 0, f, 0.0)
            K(ch["sitctl"], "location", 1, f, 0.0)
    else:
        for pv, sxn in ch["wings"]:
            K(pv, "rotation_euler", 0, f, -sxn * 2.75)


def SS(ch, f, k):
    """squash & stretch (a cartoon principle): k < 1 squashes the character down and wider, k > 1 stretches it taller
    and thinner, with the same volume. The body scales from the ground, so the feet stay down. Not for photo people
    (a squashed photograph looks broken)."""
    if ch.get("flat"):
        return
    inv = 1.0 / math.sqrt(k)
    K(ch["pose"], "scale", 0, f, inv)
    K(ch["pose"], "scale", 1, f, inv)
    K(ch["pose"], "scale", 2, f, k)


def segment_rest(ch, a, b, x, face):
    rest(ch, fr(a), x, face)
    rest(ch, fr_end(b), x, face)


# ---------------------------------------------------------------- human actions
def h_idle(ch, a, b, talk):
    t, i = a, 0
    while t < b - 0.2:
        f = fr(t)
        K(ch["head"], "rotation_euler", 1, f, 0.07 if i % 2 else -0.06)
        K(ch["head"], "rotation_euler", 0, f, 0.04 if (i // 2) % 2 else -0.02)
        K(ch["pose"], "location", 2, f, 0.012 if i % 2 else 0.0)
        speaking = any(s0 <= t <= s1 for s0, s1 in talk)
        if speaking:
            g = i % 4
            K(ch["arm_r"], "rotation_euler", 0, f, (-0.75, -0.3, -0.95, -0.2)[g])
            K(ch["arm_r"], "rotation_euler", 1, f, (-0.35, -0.2, 0.1, -0.12)[g])
            K(ch["arm_l"], "rotation_euler", 0, f, (-0.2, -0.6, 0.0, -0.4)[g])
            K(ch["arm_l"], "rotation_euler", 1, f, 0.12 if g % 2 else 0.25)
            K(ch["pose"], "rotation_euler", 0, f, 0.04 if g % 2 else -0.01)
        else:
            K(ch["arm_r"], "rotation_euler", 0, f, 0.0)
            K(ch["arm_r"], "rotation_euler", 1, f, -0.12 - (0.06 if i % 3 == 1 else 0))
            K(ch["arm_l"], "rotation_euler", 0, f, 0.0)
            K(ch["arm_l"], "rotation_euler", 1, f, 0.12)
            K(ch["pose"], "rotation_euler", 0, f, 0.0)
        t += 0.7 if speaking else 1.2
        i += 1


def h_wave(ch, a, b):
    stop = min(b, a + 3.0)
    arm = ch["arm_r"]
    K(arm, "rotation_euler", 1, fr(a), -2.5)
    t, up = a + 0.25, True
    while t < stop - 0.25:
        K(arm, "rotation_euler", 1, fr(t), -2.2 if up else -2.8)
        up = not up
        t += 0.25
    K(arm, "rotation_euler", 1, fr(stop), -2.5)
    expr(ch, fr(a), "happy")
    return stop


def h_namaste(ch, a, b):
    stop = min(b, a + 2.5)
    for arm, sgn in ((ch["arm_r"], 1), (ch["arm_l"], -1)):
        K(arm, "rotation_euler", 0, fr(a + 0.3), -1.25)
        K(arm, "rotation_euler", 1, fr(a + 0.3), 0.62 * sgn)
        K(arm, "rotation_euler", 0, fr(stop - 0.3), -1.25)
        K(arm, "rotation_euler", 1, fr(stop - 0.3), 0.62 * sgn)
    K(ch["pose"], "rotation_euler", 0, fr(a + 0.6), 0.22)
    K(ch["pose"], "rotation_euler", 0, fr(a + 1.4), 0.0)
    expr(ch, fr(a), "happy")
    return stop


def h_jump(ch, a, b, celebrate=False):
    """cartoon jumps: anticipation (crouch, arms back), take-off stretch, the top, a stretch falling, a squash on
    landing and a little rebound"""
    stop = min(b, a + 4.0)
    t = a
    P = 1.05
    heavy = ch.get("heavy")
    hi = 0.38 if heavy else 0.5
    while t + P <= stop:
        up = -2.7 if celebrate else -1.2
        rest_arm = 0.4 if celebrate else 0.12
        K(ch["pose"], "location", 2, fr(t), 0.0)
        SS(ch, fr(t), 1.0)
        # anticipation: down into a crouch, arms swing back
        K(ch["pose"], "location", 2, fr(t + 0.16), -0.06)
        SS(ch, fr(t + 0.16), 0.84 if heavy else 0.87)
        K(ch["arm_r"], "rotation_euler", 0, fr(t + 0.16), 0.5)
        K(ch["arm_l"], "rotation_euler", 0, fr(t + 0.16), 0.5)
        # take-off: stretched tall
        K(ch["pose"], "location", 2, fr(t + 0.30), hi * 0.45)
        SS(ch, fr(t + 0.30), 1.13)
        K(ch["arm_r"], "rotation_euler", 0, fr(t + 0.30), 0.0)
        K(ch["arm_l"], "rotation_euler", 0, fr(t + 0.30), 0.0)
        # the top: round again, arms up, knees up
        K(ch["pose"], "location", 2, fr(t + 0.50), hi)
        SS(ch, fr(t + 0.50), 1.0)
        K(ch["arm_r"], "rotation_euler", 1, fr(t + 0.50), up)
        K(ch["arm_l"], "rotation_euler", 1, fr(t + 0.50), -up)
        K(ch["leg_l"], "rotation_euler", 0, fr(t + 0.50), -0.4)
        K(ch["leg_r"], "rotation_euler", 0, fr(t + 0.50), -0.4)
        # falling: stretched again, legs reaching for the ground
        K(ch["pose"], "location", 2, fr(t + 0.72), hi * 0.4)
        SS(ch, fr(t + 0.72), 1.08)
        K(ch["leg_l"], "rotation_euler", 0, fr(t + 0.72), 0.0)
        K(ch["leg_r"], "rotation_euler", 0, fr(t + 0.72), 0.0)
        # landing: squash, then a small rebound back to normal
        K(ch["pose"], "location", 2, fr(t + 0.84), -0.05)
        SS(ch, fr(t + 0.84), 0.80 if heavy else 0.85)
        K(ch["arm_r"], "rotation_euler", 1, fr(t + 0.84), -rest_arm)
        K(ch["arm_l"], "rotation_euler", 1, fr(t + 0.84), rest_arm)
        SS(ch, fr(t + 0.95), 1.04)
        sfx(t + 0.28, "boing")
        sfx(t + 0.84, "thud_heavy" if heavy else "thud")
        K(ch["pose"], "location", 2, fr(t + P), 0.0)
        SS(ch, fr(t + P), 1.0)
        t += P
    expr(ch, fr(a), "happy")
    return t


def beat_times(a, b, beats, step=0.5):
    """the beats of the music inside a..b, or a steady 0.5 s rhythm without music"""
    bt = [t for t in (beats or []) if a + 0.05 <= t <= b - 0.15]
    if len(bt) >= 2:
        return bt
    out, t = [], a
    while t < b - 0.3:
        out.append(t)
        t += step
    return out


def h_dance_music(ch, a, b, beats):
    """A different move every 8 beats: arm swing, bhangra (arms up, shoulders), twist, jump + clap."""
    bt = beat_times(a, b, beats)
    if not bt:
        return
    seed = sum(ord(c) for c in ch["id"]) % 4   # each dancer starts with a different move
    expr(ch, fr(a), "happy")
    for i, t in enumerate(bt):
        f = fr(t)
        half = (bt[i + 1] - t) / 2 if i + 1 < len(bt) else 0.25
        s = 1 if i % 2 else -1
        move = ((i // 8) + seed) % 4
        if move == 0:      # arm swing + hip sway
            K(ch["arm_r"], "rotation_euler", 1, f, -2.5 if s > 0 else -0.5)
            K(ch["arm_l"], "rotation_euler", 1, f, 0.5 if s > 0 else 2.5)
            K(ch["arm_r"], "rotation_euler", 0, f, 0.0)
            K(ch["arm_l"], "rotation_euler", 0, f, 0.0)
            K(ch["pose"], "rotation_euler", 1, f, 0.13 * s)
            K(ch["root"], "rotation_euler", 2, f, 0.3 * s)
        elif move == 1:    # bhangra: both arms up, shoulders bounce, one knee up
            K(ch["arm_r"], "rotation_euler", 1, f, -2.7)
            K(ch["arm_l"], "rotation_euler", 1, f, 2.7)
            K(ch["arm_r"], "rotation_euler", 0, f, -0.3 if s > 0 else 0.1)
            K(ch["arm_l"], "rotation_euler", 0, f, 0.1 if s > 0 else -0.3)
            K(ch["leg_l"], "rotation_euler", 0, f, -0.9 if s > 0 else 0.0)
            K(ch["leg_r"], "rotation_euler", 0, f, 0.0 if s > 0 else -0.9)
            K(ch["pose"], "rotation_euler", 1, f, 0.0)
            K(ch["root"], "rotation_euler", 2, f, 0.15 * s)
        elif move == 2:    # twist: body turns, arms out
            K(ch["arm_r"], "rotation_euler", 1, f, -1.5)
            K(ch["arm_l"], "rotation_euler", 1, f, 1.5)
            K(ch["arm_r"], "rotation_euler", 0, f, -0.4 * s)
            K(ch["arm_l"], "rotation_euler", 0, f, 0.4 * s)
            K(ch["leg_l"], "rotation_euler", 0, f, 0.0)
            K(ch["leg_r"], "rotation_euler", 0, f, 0.0)
            K(ch["root"], "rotation_euler", 2, f, 0.55 * s)
            K(ch["pose"], "rotation_euler", 1, f, -0.08 * s)
        else:              # jump and clap above the head
            K(ch["arm_r"], "rotation_euler", 1, f, -2.9 if s > 0 else -2.2)
            K(ch["arm_l"], "rotation_euler", 1, f, 2.9 if s > 0 else 2.2)
            K(ch["arm_r"], "rotation_euler", 0, f, 0.0)
            K(ch["arm_l"], "rotation_euler", 0, f, 0.0)
            K(ch["leg_l"], "rotation_euler", 0, f, -0.35 if s > 0 else 0.0)
            K(ch["leg_r"], "rotation_euler", 0, f, -0.35 if s > 0 else 0.0)
            K(ch["root"], "rotation_euler", 2, f, 0.0)
            K(ch["pose"], "rotation_euler", 1, f, 0.0)
        # bounce: down on the beat, up between beats (bigger when jumping)
        K(ch["pose"], "location", 2, f, -0.04)
        up = 0.32 if move == 3 and s > 0 else 0.1
        if t + half < b:
            K(ch["pose"], "location", 2, fr(t + half), up)
        K(ch["head"], "rotation_euler", 1, f, 0.12 * s)


def q_dance_music(ch, a, b, beats):
    for i, t in enumerate(beat_times(a, b, beats)):
        f = fr(t)
        K(ch["pose"], "location", 2, f, ch.get("base_z", 0))
        K(ch["pose"], "location", 2, fr(t + 0.18), ch.get("base_z", 0) + (0.3 if i % 2 else 0.15))
        K(ch["head"], "rotation_euler", 0, f, 0.12 if i % 2 else -0.1)
        if ch.get("tail") is not None:
            K(ch["tail"], "rotation_euler", 1, f, 0.4 if i % 2 else -0.3)
        if ch["kind"] == "bird":
            for pv, sxn in ch["wings"]:
                K(pv, "rotation_euler", 0, f, -sxn * (0.3 if i % 2 else 1.8))


def h_dance(ch, a, b):
    t, i = a, 0
    while t < b - 0.3:
        s = 1 if i % 2 else -1
        K(ch["arm_r"], "rotation_euler", 1, fr(t), -2.6 if s > 0 else -0.6)
        K(ch["arm_l"], "rotation_euler", 1, fr(t), 0.6 if s > 0 else 2.6)
        K(ch["pose"], "rotation_euler", 1, fr(t), 0.12 * s)
        K(ch["root"], "rotation_euler", 2, fr(t), 0.3 * s)
        K(ch["leg_l"], "rotation_euler", 0, fr(t), -0.5 if s > 0 else 0)
        K(ch["leg_r"], "rotation_euler", 0, fr(t), 0 if s > 0 else -0.5)
        K(ch["pose"], "location", 2, fr(t), 0.0)
        K(ch["pose"], "location", 2, fr(t + 0.25), 0.12)
        t += 0.5
        i += 1
    expr(ch, fr(a), "happy")


def h_walk_cycle(ch, a, b, run=False):
    step = 0.17 if run else 0.3
    sw = 0.85 if run else 0.5
    toddle = ch.get("toddle")
    if toddle:   # a toddler: quick short steps, arms a little out, rocking from side to side
        step = 0.15 if run else 0.21
        sw = 0.55 if run else 0.34
    t, i = a, 0
    while t < b:
        s = sw if i % 2 else -sw
        f = fr(t)
        K(ch["leg_l"], "rotation_euler", 0, f, s)
        K(ch["leg_r"], "rotation_euler", 0, f, -s)
        K(ch["arm_l"], "rotation_euler", 0, f, -s * 0.9)
        K(ch["arm_r"], "rotation_euler", 0, f, s * 0.9)
        if run:
            K(ch["arm_l"], "rotation_euler", 1, f, 0.25)
            K(ch["arm_r"], "rotation_euler", 1, f, -0.25)
        if toddle:
            K(ch["arm_l"], "rotation_euler", 1, f, 0.45)
            K(ch["arm_r"], "rotation_euler", 1, f, -0.45)
            K(ch["pose"], "rotation_euler", 1, f, 0.09 if i % 2 else -0.09)
        heavy = ch.get("heavy")
        # bouncy cartoon steps: a squash as the foot lands, a stretch up between steps (a stout character's steps
        # are heavier: a deeper squash, a higher bounce and a waddle from side to side)
        lo_k, hi_k = (0.94, 1.04) if run else ((0.95, 1.03) if heavy else (0.985, 1.012))
        K(ch["pose"], "location", 2, f, 0.0)
        SS(ch, f, lo_k)
        if heavy and not toddle:
            K(ch["pose"], "rotation_euler", 1, f, 0.06 if i % 2 else -0.06)
        if t + step / 2 < b:
            K(ch["pose"], "location", 2, fr(t + step / 2), 0.09 if run else (0.07 if heavy else 0.04))
            SS(ch, fr(t + step / 2), hi_k)
        K(ch["pose"], "rotation_euler", 0, f, 0.2 if run else 0.03)
        t += step
        i += 1


def h_crawl(ch, a, b, run=False):
    """a baby crawling on hands and knees: body tilted forward, head up, arms and legs moving in turn"""
    cr = ch["crawl"]
    lf = ch["lift"]
    tilt, back = cr["tilt"], cr["back"]
    step = 0.22 if run else 0.32
    sw = 0.32 if run else 0.24
    t0 = min(a + 0.2, (a + b) / 2)
    t, i = t0, 0
    while t < b:
        f = fr(t)
        s = sw if i % 2 else -sw
        K(lf, "rotation_euler", 0, f, tilt)
        K(lf, "location", 1, f, cr["y"])
        K(lf, "location", 2, f, cr["z"])
        K(lf, "rotation_euler", 1, f, 0.05 if i % 2 else -0.05)
        if t + step / 2 < b:
            K(lf, "location", 2, fr(t + step / 2), cr["z"] + 0.03)
        K(ch["head"], "rotation_euler", 0, f, -(tilt - 0.30))
        K(ch["arm_l"], "rotation_euler", 0, f, -tilt + s)
        K(ch["arm_r"], "rotation_euler", 0, f, -tilt - s)
        K(ch["arm_l"], "rotation_euler", 1, f, 0.10)
        K(ch["arm_r"], "rotation_euler", 1, f, -0.10)
        K(ch["leg_l"], "rotation_euler", 0, f, back - tilt - s)
        K(ch["leg_r"], "rotation_euler", 0, f, back - tilt + s)
        K(ch["leg_l"], "rotation_euler", 2, f, 0.0)
        K(ch["leg_r"], "rotation_euler", 2, f, 0.0)
        t += step
        i += 1


def baby_bounce(ch, a, b):
    """a happy baby bouncing on its bottom and clapping (jump / dance / celebrate)"""
    h_clap(ch, a, b)
    t, i = a, 0
    while t < b - 0.3:
        K(ch["lift"], "location", 2, fr(t), ch["sit_z"] + (0.06 if i % 2 else 0.0))
        K(ch["head"], "rotation_euler", 1, fr(t), 0.12 if i % 2 else -0.12)
        t += 0.25
        i += 1


def h_fight(ch, a, b, x, direction):
    face = facing_angle(ch, direction)
    K(ch["root"], "rotation_euler", 2, fr(a + 0.2), face * 0.9)
    t, i = a + 0.3, 0
    expr(ch, fr(a), "angry")
    while t + 0.5 < b:
        arm = ch["arm_r"] if i % 2 else ch["arm_l"]
        other = ch["arm_l"] if i % 2 else ch["arm_r"]
        K(arm, "rotation_euler", 0, fr(t), -0.9)
        K(arm, "rotation_euler", 0, fr(t + 0.16), -1.65)
        K(arm, "rotation_euler", 0, fr(t + 0.4), -0.9)
        K(other, "rotation_euler", 0, fr(t + 0.16), -1.1)
        K(ch["root"], "location", 0, fr(t), x)
        K(ch["root"], "location", 0, fr(t + 0.16), x + direction * 0.28)
        K(ch["root"], "location", 0, fr(t + 0.4), x)
        K(ch["pose"], "rotation_euler", 0, fr(t + 0.16), 0.16)
        K(ch["pose"], "rotation_euler", 0, fr(t + 0.4), 0.02)
        K(ch["pose"], "location", 2, fr(t + 0.08), 0.08 if i % 3 == 0 else 0.0)
        K(ch["pose"], "location", 2, fr(t + 0.3), 0.0)
        sfx(t + 0.16, "punch")
        t += 0.5
        i += 1


def h_fall(ch, a, b, direction):
    side = -1 if direction >= 0 else 1
    K(ch["pose"], "rotation_euler", 1, fr(a + 0.15), side * 0.25)
    SS(ch, fr(a + 0.15), 1.08)                  # the "whoa!" stretch as they tip over
    K(ch["pose"], "rotation_euler", 1, fr(a + 0.55), side * 1.45)
    K(ch["pose"], "location", 2, fr(a + 0.55), 0.25)
    SS(ch, fr(a + 0.55), 0.84)                  # flattened by the bump on the ground
    sfx(a + 0.12, "whoosh")
    sfx(a + 0.55, "bonk")
    SS(ch, fr(a + 0.68), 1.04)
    SS(ch, fr(a + 0.80), 1.0)
    K(ch["arm_r"], "rotation_euler", 1, fr(a + 0.55), -1.8)
    K(ch["arm_l"], "rotation_euler", 1, fr(a + 0.55), 1.8)
    hold = max(a + 0.6, b - 0.7)
    K(ch["pose"], "rotation_euler", 1, fr(hold), side * 1.45)
    K(ch["pose"], "location", 2, fr(hold), 0.25)
    expr(ch, fr(a), "surprised")


def photo_stool(ch, a, b, x):
    """A wooden stool for a photo person to sit on (a flat picture sitting on nothing looks wrong). It stands just
    behind the picture under the hips, and is there only while they sit (pops in / out around it)."""
    size = ch["size"]
    n = "%s_stool_%d" % (ch["id"], fr(a))
    hip_z = ch["leg_l"].location.z if ch.get("leg_l") is not None else 0.78
    seat = max(0.2, (hip_z - 0.42 - 0.06) * size)          # top of the seat just under the lowered hips
    y0 = ch["root"].location.y + 0.45 * size   # the whole seat (radius 0.36) stays behind the flat picture
    hold = empty(n, None, (x, y0, 0.0))
    wood, dark = mat(WOOD), mat(shade(WOOD, 0.7))
    ink = 0.012
    # the seat is wider than the hips, so its rim shows on both sides of the flat picture
    cylinder(n + "_seat", hold, (0, 0, seat - 0.035 * size), 0.36 * size, 0.08 * size, material=wood, seg=24, ink=ink)
    for i in range(3):
        ang = math.pi / 2 + i * 2 * math.pi / 3
        lx, ly = 0.17 * size * math.cos(ang), 0.17 * size * math.sin(ang)
        cylinder(f"{n}_leg{i}", hold, (lx, ly, (seat - 0.07 * size) / 2), 0.035 * size, seat - 0.07 * size,
                 material=dark, seg=10, ink=ink)
    # hidden underground outside the sit (never scaled: the outlines are sized from the object's scale)
    keys = []
    if a > 0.05:
        keys.append((fr(a), -5.0))
    keys += [(fr(a + 0.25), 0.0), (fr_end(b), 0.0)]
    if fr(b + 0.3) < TOTAL:
        keys.append((fr(b + 0.3), -5.0))
    for f, z in keys:
        K(hold, "location", 2, f, z)


def h_sit(ch, a, b):
    if ch.get("model"):   # your own 3D model can't bend its legs here: it stays standing (no sinking into the ground)
        return
    z = -0.42
    for f in (fr(a + 0.4), fr(max(a + 0.45, b - 0.4))):
        K(ch["pose"], "location", 2, f, z)
        K(ch["leg_l"], "rotation_euler", 0, f, -1.45)
        K(ch["leg_r"], "rotation_euler", 0, f, -1.45)
        K(ch["arm_l"], "rotation_euler", 0, f, -0.5)
        K(ch["arm_r"], "rotation_euler", 0, f, -0.5)


def h_laugh(ch, a, b):
    t, i = a, 0
    for arm, sgn in ((ch["arm_r"], 1), (ch["arm_l"], -1)):
        K(arm, "rotation_euler", 0, fr(a + 0.2), -0.55)
        K(arm, "rotation_euler", 1, fr(a + 0.2), 0.45 * sgn)
    while t < b - 0.3:
        K(ch["head"], "rotation_euler", 0, fr(t), -0.25 if i % 2 else -0.12)
        K(ch["pose"], "location", 2, fr(t), 0.06 if i % 2 else 0.0)
        SS(ch, fr(t), 1.03 if i % 2 else 0.96)     # shaking with laughter
        K(ch["pose"], "rotation_euler", 0, fr(t), -0.08 if i % 2 else 0.05)
        t += 0.16
        i += 1
    expr(ch, fr(a), "happy")


def h_cry(ch, a, b):
    for arm, sgn in ((ch["arm_r"], 1), (ch["arm_l"], -1)):
        K(arm, "rotation_euler", 0, fr(a + 0.4), -2.25)
        K(arm, "rotation_euler", 1, fr(a + 0.4), 0.42 * sgn)
    t, i = a + 0.4, 0
    while t < b - 0.3:
        K(ch["head"], "rotation_euler", 0, fr(t), 0.32 if i % 2 else 0.26)
        K(ch["pose"], "location", 2, fr(t), 0.0 if i % 2 else -0.02)
        t += 0.25
        i += 1
    expr(ch, fr(a), "sad")


def h_angry(ch, a, b):
    t, i = a, 0
    while t < b - 0.3:
        K(ch["arm_r"], "rotation_euler", 0, fr(t), -2.4 if i % 2 else -2.0)
        K(ch["arm_r"], "rotation_euler", 1, fr(t), -0.3)
        K(ch["arm_l"], "rotation_euler", 1, fr(t), 0.6)
        K(ch["head"], "rotation_euler", 1, fr(t), 0.1 if i % 2 else -0.1)
        K(ch["pose"], "location", 2, fr(t), 0.05 if i % 4 == 0 else 0.0)
        t += 0.22
        i += 1
    expr(ch, fr(a), "angry")


def h_scared(ch, a, b):
    # the cartoon "take": a jolt up, stretched tall, then shrinking down a little while trembling
    SS(ch, fr(a + 0.08), 1.12)
    sfx(a + 0.02, "take")
    SS(ch, fr(a + 0.30), 0.94)
    SS(ch, fr(a + 0.45), 0.97)
    t, i = a, 0
    while t < b - 0.3:
        K(ch["pose"], "location", 0, fr(t), 0.025 if i % 2 else -0.025)
        K(ch["arm_r"], "rotation_euler", 1, fr(t), -2.5)
        K(ch["arm_l"], "rotation_euler", 1, fr(t), 2.5)
        K(ch["arm_r"], "rotation_euler", 0, fr(t), -0.6)
        K(ch["arm_l"], "rotation_euler", 0, fr(t), -0.6)
        K(ch["pose"], "rotation_euler", 0, fr(t), -0.12)
        t += 0.07
        i += 1
    expr(ch, fr(a), "surprised")


def h_think(ch, a, b):
    for f in (fr(a + 0.4), fr(max(a + 0.45, b - 0.4))):
        K(ch["arm_r"], "rotation_euler", 0, f, -2.35)
        K(ch["arm_r"], "rotation_euler", 1, f, 0.55)
        K(ch["arm_l"], "rotation_euler", 0, f, -0.6)
        K(ch["arm_l"], "rotation_euler", 1, f, -0.45)
        K(ch["head"], "rotation_euler", 1, f, 0.16)
    K(ch["brows"]["L"], "location", 2, fr(a + 0.4), 0.70)


def h_point(ch, a, b, direction):
    arm = ch["arm_r"] if direction >= 0 else ch["arm_l"]
    v = -1.55 if direction >= 0 else 1.55
    for f in (fr(a + 0.3), fr(max(a + 0.35, b - 0.4))):
        K(arm, "rotation_euler", 1, f, v)
        K(arm, "rotation_euler", 0, f, -0.25)


def h_clap(ch, a, b):
    t, i = a, 0
    while t < b - 0.3:
        open_ = i % 2 == 0
        for arm, sgn in ((ch["arm_r"], 1), (ch["arm_l"], -1)):
            K(arm, "rotation_euler", 0, fr(t), -1.2)
            K(arm, "rotation_euler", 1, fr(t), (0.25 if open_ else 0.62) * sgn)
        t += 0.18
        i += 1
    expr(ch, fr(a), "happy")


def h_bow(ch, a, b):
    K(ch["pose"], "rotation_euler", 0, fr(a + 0.5), 0.55)
    K(ch["pose"], "rotation_euler", 0, fr(min(b, a + 1.5)), 0.55)
    K(ch["pose"], "rotation_euler", 0, fr(min(b, a + 2.1)), 0.0)


def h_sleep(ch, a, b):
    for f in (fr(a + 0.5), fr(max(a + 0.55, b - 0.4))):
        K(ch["head"], "rotation_euler", 1, f, 0.35)
        K(ch["head"], "rotation_euler", 0, f, 0.2)
        K(ch["pose"], "rotation_euler", 0, f, 0.08)
    t = a + 0.5
    while t < b - 0.5:
        K(ch["pose"], "location", 2, fr(t), 0.0)
        K(ch["pose"], "location", 2, fr(t + 1.0), 0.02)
        t += 2.0


def h_nod(ch, a, b, axis):
    t, i = a, 0
    stop = min(b, a + 2.0)
    while t < stop:
        K(ch["head"], "rotation_euler", axis, fr(t), (0.18 if i % 2 else -0.08) if axis == 0 else (0.2 if i % 2 else -0.2))
        t += 0.2
        i += 1
    K(ch["head"], "rotation_euler", axis, fr(stop), 0.0)


def h_push(ch, a, b, direction):
    for arm, sgn in ((ch["arm_r"], -1), (ch["arm_l"], 1)):
        K(arm, "rotation_euler", 0, fr(a + 0.3), -1.5)
        K(arm, "rotation_euler", 0, fr(max(a + 0.35, b - 0.4)), -1.5)
    K(ch["pose"], "rotation_euler", 0, fr(a + 0.3), 0.25)


# ---------------------------------------------------------------- animal / bird actions
def q_idle(ch, a, b, talk):
    t, i = a, 0
    while t < b - 0.2:
        f = fr(t)
        if ch["tail"] is not None:
            K(ch["tail"], "rotation_euler", 1, f, 0.3 if i % 2 else -0.2)
        K(ch["head"], "rotation_euler", 0, f, 0.06 if (i // 2) % 2 else -0.04)
        K(ch["pose"], "location", 2, f, ch.get("base_z", 0) + (0.01 if i % 2 else 0.0))
        if ch["kind"] == "bird" and i % 5 == 3:
            K(ch["head"], "rotation_euler", 1, f, 0.3)
        elif ch["kind"] == "bird":
            K(ch["head"], "rotation_euler", 1, f, 0.0)
        t += 0.45 if ch["kind"] != "quad" else 0.6
        i += 1


def q_walk_cycle(ch, a, b, run=False):
    step = 0.16 if run else 0.28
    sw = (0.7 if run else 0.45) * ch.get("swing_k", 1.0)
    t, i = a, 0
    while t < b:
        f = fr(t)
        s = sw if i % 2 else -sw
        for leg, phase in ch["legs"]:
            K(leg, "rotation_euler", 1, f, s if phase else -s)
        K(ch["pose"], "location", 2, f, 0.0)
        SS(ch, f, 0.95 if run else 0.985)
        if t + step / 2 < b:
            K(ch["pose"], "location", 2, fr(t + step / 2), 0.07 if run else 0.03)
            SS(ch, fr(t + step / 2), 1.04 if run else 1.01)
        K(ch["tail"], "rotation_euler", 1, f, 0.3 if i % 2 else -0.1)
        t += step
        i += 1


def q_jump(ch, a, b):
    t = a
    while t + 0.95 <= min(b, a + 4):
        K(ch["pose"], "location", 2, fr(t), 0.0)
        SS(ch, fr(t), 1.0)
        SS(ch, fr(t + 0.12), 0.86)                 # crouch before the leap
        K(ch["pose"], "location", 2, fr(t + 0.12), -0.03)
        SS(ch, fr(t + 0.26), 1.12)                 # stretched at take-off
        K(ch["pose"], "rotation_euler", 1, fr(t + 0.3), -0.25)
        K(ch["pose"], "location", 2, fr(t + 0.5), 0.55)
        SS(ch, fr(t + 0.5), 1.0)
        K(ch["pose"], "rotation_euler", 1, fr(t + 0.7), 0.15)
        SS(ch, fr(t + 0.7), 1.07)
        K(ch["pose"], "location", 2, fr(t + 0.82), 0.0)
        K(ch["pose"], "rotation_euler", 1, fr(t + 0.82), 0.0)
        SS(ch, fr(t + 0.82), 0.84)                 # squash on landing
        SS(ch, fr(t + 0.95), 1.0)
        sfx(t + 0.24, "boing")
        sfx(t + 0.82, "thud")
        t += 0.95


def q_fight(ch, a, b, x, direction):
    t, i = a + 0.2, 0
    while t + 0.45 < b:
        K(ch["root"], "location", 0, fr(t), x)
        K(ch["root"], "location", 0, fr(t + 0.18), x + direction * 0.35)
        K(ch["root"], "location", 0, fr(t + 0.42), x)
        K(ch["head"], "rotation_euler", 0, fr(t + 0.18), 0.25)
        K(ch["head"], "rotation_euler", 0, fr(t + 0.42), 0.0)
        sfx(t + 0.18, "punch")
        K(ch["pose"], "rotation_euler", 1, fr(t + 0.18), -0.15)
        K(ch["pose"], "rotation_euler", 1, fr(t + 0.42), 0.0)
        t += 0.5
        i += 1


def q_angry(ch, a, b):
    t, i = a, 0
    while t < b - 0.2:
        K(ch["head"], "rotation_euler", 0, fr(t), -0.25 if i % 2 else 0.1)
        K(ch["pose"], "location", 2, fr(t), 0.06 if i % 2 else 0.0)
        t += 0.2
        i += 1


def _q_sit_pose(ch, f):
    """sitting up like a dog: the front legs stay straight with the paws where they were, the body tips back, the
    hind legs fold under it with the hocks flat on the ground, the head turns back level to look ahead"""
    s = ch["sit"]
    pose = ch["pose"]
    K(pose, "rotation_euler", 1, f, -s["p"])
    K(pose, "location", 0, f, s["dx"])
    K(pose, "location", 2, f, s["dz"])
    for i, (leg, _) in enumerate(ch["legs"]):
        K(leg, "rotation_euler", 1, f, s["p"] if i < 2 else s["hind"])
    K(ch["head"], "rotation_euler", 1, f, s["p"] * 0.85)
    K(ch["tail"], "rotation_euler", 1, f, s["p"] * 0.9)      # the tail lies along the ground
    K(ch["sitctl"], "location", 0, f, 1.0)


def _q_lie_pose(ch, f, sleep=False):
    """lying down: all four legs folded under the body, the belly on the ground"""
    pose = ch["pose"]
    K(pose, "rotation_euler", 1, f, 0.0)
    K(pose, "location", 0, f, 0.0)
    K(pose, "location", 2, f, ch["lie"]["dz"])
    for leg, _ in ch["legs"]:
        K(leg, "rotation_euler", 1, f, LIE_THIGH)
    K(ch["sitctl"], "location", 1, f, 1.0)
    if sleep:   # the head rests low, turned a little to the side
        K(ch["head"], "rotation_euler", 1, f, 0.30)
        K(ch["head"], "rotation_euler", 0, f, 0.25)


def q_sit(ch, a, b):
    style = ch.get("sit_style", "none")
    if style == "none":   # (crocodile) just settles down a little
        for f in (fr(a + 0.4), fr(max(a + 0.45, b - 0.4))):
            K(ch["pose"], "location", 2, f, -0.05)
        return
    t1, t2 = a + 0.6, max(a + 0.65, b - 0.6)
    for f in (fr(t1), fr(t2)):
        if style == "sit":
            _q_sit_pose(ch, f)
        else:
            _q_lie_pose(ch, f)
    # alive while sitting: a slow tail swish and a look around
    t, i = t1 + 0.5, 0
    while t < t2 - 0.4:
        K(ch["head"], "rotation_euler", 0, fr(t), 0.08 if i % 2 else -0.06)
        t += 1.1
        i += 1


def q_sleep(ch, a, b):
    if ch.get("sit_style", "none") == "none":
        for f in (fr(a + 0.5), fr(max(a + 0.55, b - 0.4))):
            K(ch["pose"], "location", 2, f, -ch["height"] * 0.15 / max(ch["size"], 0.1))
            K(ch["head"], "rotation_euler", 0, f, 0.35)
        return
    for f in (fr(a + 0.7), fr(max(a + 0.75, b - 0.6))):   # every animal lies down to sleep
        _q_lie_pose(ch, f, sleep=True)
    t, i = a + 1.2, 0
    while t < b - 1.0:   # slow breathing
        K(ch["pose"], "location", 2, fr(t), ch["lie"]["dz"] + (0.015 if i % 2 else 0.0))
        t += 1.2
        i += 1


def q_scared(ch, a, b):
    sfx(a + 0.02, "take")
    SS(ch, fr(a + 0.08), 1.10)
    SS(ch, fr(a + 0.30), 0.95)
    t, i = a, 0
    while t < b - 0.2:
        K(ch["pose"], "location", 0, fr(t), 0.02 if i % 2 else -0.02)
        t += 0.07
        i += 1


def b_flap(ch, a, b, speed=0.09):
    t, i = a, 0
    while t < b:
        for pv, sxn in ch["wings"]:
            K(pv, "rotation_euler", 0, fr(t), -sxn * (0.3 if i % 2 else 1.85))
        t += speed
        i += 1
    for pv, sxn in ch["wings"]:
        K(pv, "rotation_euler", 0, fr_end(b), -sxn * 2.75)


def b_fly(ch, a, b, hover=False):
    ch_z = 1.4 / max(ch["size"], 0.1)
    K(ch["pose"], "location", 2, fr(a + 0.4), ch_z)
    t, i = a + 0.4, 0
    while t < b - 0.6:
        K(ch["pose"], "location", 2, fr(t), ch_z + (0.12 if i % 2 else -0.05))
        t += 0.5
        i += 1
    K(ch["pose"], "location", 2, fr(max(a + 0.45, b - 0.3)), ch_z * (1 if hover else 0.6))
    b_flap(ch, a, b)


# ---------------------------------------------------------------- snake actions
def snake_rest(ch, f):
    rise, hood = ch["rise"], ch["hood"]
    K(rise, "rotation_euler", 0, f, 0.0)
    K(rise, "rotation_euler", 1, f, 0.0)
    K(rise, "location", 0, f, ch["rise_x"])
    K(rise, "location", 2, f, ch["rise_z"])
    K(hood, "scale", 0, f, 1.0)
    for ob, bx, by, bz in ch["segs"]:
        K(ob, "location", 1, f, by)
        K(ob, "location", 2, f, bz)


def s_idle(ch, a, b):
    """gentle sway of the raised head and hood, the tongue flicking"""
    t, i = a, 0
    while t < b - 0.2:
        f = fr(t)
        K(ch["rise"], "rotation_euler", 1, f, 0.10 if i % 2 else -0.08)
        K(ch["rise"], "rotation_euler", 0, f, 0.06 if (i // 2) % 2 else -0.05)
        K(ch["head"], "rotation_euler", 1, f, -0.08 if i % 2 else 0.06)
        t += 0.8
        i += 1
    tongue = ch.get("tongue")
    if tongue is not None:
        t = a + 0.4
        while t < b - 0.4:
            K(tongue, "scale", 1, fr(t), 0.2)
            K(tongue, "scale", 1, fr(t + 0.12), 1.0)
            K(tongue, "scale", 1, fr(t + 0.3), 0.2)
            t += 1.6


def s_slither(ch, a, b, speed):
    """travelling body wave: the S-curves stay where they are on the ground while the body slides through them"""
    lam, amp, front = ch["wave"]
    v = speed / max(ch["size"], 0.1)       # in the snake's own units
    step = 0.1
    t = a
    K(ch["rise"], "rotation_euler", 1, fr(a + 0.25), 0.45)
    K(ch["rise"], "location", 2, fr(a + 0.25), ch["rise_z"] - 0.03)
    while t <= b + 1e-6:
        f = fr(t)
        d = v * (t - a)
        for ob, bx, by, bz in ch["segs"]:
            k = min(1.0, (front - bx) / 0.35)
            ph = 2 * math.pi * (bx - front + d) / lam
            K(ob, "location", 1, f, amp * k * math.sin(ph))
            K(ob, "location", 2, f, bz + 0.03 * k * max(0.0, math.sin(2 * ph)))
        K(ch["head"], "rotation_euler", 1, f, 0.08 * math.sin(2 * math.pi * d / lam))
        t += step
    K(ch["rise"], "rotation_euler", 1, fr(max(a + 0.3, b - 0.2)), 0.45)


def s_strike(ch, a, b, fight=False):
    """rear up high with the hood spread, then strike forward (again and again in a fight)"""
    rise, hood = ch["rise"], ch["hood"]
    f0 = fr(a + 0.35)
    K(rise, "location", 2, f0, ch["rise_z"] + 0.16)
    K(rise, "rotation_euler", 1, f0, -0.22)
    K(hood, "scale", 0, f0, 1.4)
    t = a + 0.9
    gap = 0.9 if fight else 1.8
    while t + 0.6 < b:
        K(rise, "rotation_euler", 1, fr(t), -0.30)
        K(rise, "location", 0, fr(t), ch["rise_x"])
        K(rise, "rotation_euler", 1, fr(t + 0.14), 0.95)
        K(rise, "location", 0, fr(t + 0.14), ch["rise_x"] + 0.22)
        K(rise, "location", 2, fr(t + 0.14), ch["rise_z"] + 0.02)
        K(ch["head"], "rotation_euler", 1, fr(t + 0.14), -0.6)
        K(rise, "rotation_euler", 1, fr(t + 0.5), -0.22)
        K(rise, "location", 0, fr(t + 0.5), ch["rise_x"])
        K(rise, "location", 2, fr(t + 0.5), ch["rise_z"] + 0.16)
        K(ch["head"], "rotation_euler", 1, fr(t + 0.5), 0.0)
        t += gap
    f1 = fr(max(a + 0.4, b - 0.3))
    K(rise, "location", 2, f1, ch["rise_z"] + 0.16)
    K(hood, "scale", 0, f1, 1.4)


# ---------------------------------------------------------------- run one action
def do_action(ch, action, a, b, x, face, ctx):
    """keys one action between a and b seconds. Returns the x position at the end."""
    segment_rest(ch, a, b, x, face)
    kind = ch["kind"]
    if b - a < 0.5:
        return x
    tr = ch["track"]
    if ch.get("baby"):   # a baby cannot stand, jump or fight: it sits, claps, bounces ...
        action = {"jump": "bounce", "celebrate": "bounce", "dance": "bounce", "fight": "angry", "sit": "idle",
                  "push": "idle", "bow": "nod"}.get(action, action)
    if action in TRAVEL:
        speed = ctx.get("group_speed") if action in ("walk", "run", "chase", "fly", "swim") and ctx.get("group_speed") \
            else WALK_SPEED[action] * speed_k(ch)
        direction = ctx.get("dir", 1)
        if action == "enter":
            start_x = ctx["edge_l"] if direction > 0 else ctx["edge_r"]
            end_x = x
            dur = min(b - a - 0.1, abs(end_x - start_x) / speed)
        elif action == "exit":
            start_x = x
            end_x = ctx["edge_r"] + 1.5 if direction > 0 else ctx["edge_l"] - 1.5
            dur = min(b - a - 0.1, abs(end_x - start_x) / speed)
            a = max(a, b - dur - 0.1)
        elif action in ("walk", "run") and not ctx.get("group_speed") and ctx.get("others"):
            # one person walking while the others stand: before, the walker went on to the right through the
            # people next to them. Now: at the start of the scene they walk up to their place beside the others
            # (from a little way off), later in the scene they walk away from them.
            lo, hi = sorted((ctx["edge_l"], ctx["edge_r"]))
            walk_t = min(b - a - 0.05, 3.2)
            if a <= ctx.get("scene_start", a) + 0.05:
                direction = ctx["towards"]
                start_x = max(lo, min(hi, x - direction * speed * walk_t))
                end_x = x
            else:
                direction = -ctx["towards"]
                start_x = x
                end_x = max(lo, min(hi, x + direction * speed * walk_t))
            dur = abs(end_x - start_x) / max(0.1, speed)
        else:
            start_x = x
            dur = b - a - 0.05
            end_x = x + direction * speed * dur
        dur = max(0.3, dur)
        f0 = fr(a)
        set_facing(ch, f0, facing_angle(ch, direction))
        K(ch["root"], "location", 0, f0, start_x)
        set_interp("LINEAR")
        K(ch["root"], "location", 0, fr(a + dur), end_x)
        set_interp("BEZIER")
        tr.append((a, start_x))
        tr.append((a + dur, end_x))
        if action in ("run", "chase") and abs(end_x - start_x) > 0.5:
            sfx(a, "zip")                     # the cartoon "zoom!" as they dash off
        if kind == "human" and ch.get("baby"):
            h_crawl(ch, a, a + dur, run=action in ("run", "chase"))
        elif kind == "human":
            h_walk_cycle(ch, a, a + dur, run=action in ("run", "chase"))
        elif kind == "snake":
            s_slither(ch, a, a + dur, speed)
        elif kind == "quad":
            q_walk_cycle(ch, a, a + dur, run=action in ("run", "chase"))
        else:
            if action in ("fly", "run", "chase", "exit", "enter"):
                b_fly(ch, a, a + dur)
            else:
                q_idle(ch, a, a + dur, [])
        # hold at the end point (and keep the walk-end facing until the segment ends)
        arrived = action in ("walk", "run") and abs(end_x - x) < 1e-6 and abs(start_x - x) > 1e-6
        end_face = face if action == "enter" or arrived else facing_angle(ch, direction)
        rest(ch, fr_end(b), end_x, end_face)
        if action == "enter" or arrived:
            set_facing(ch, fr(a + dur) + 1 if a + dur < b else fr_end(b), face)
        if arrived and kind == "human" and a + dur + 0.6 < b:
            h_idle(ch, a + dur + 0.3, b, ctx.get("talk", []))   # standing with the others: breathing, talking
        tr.append((b, end_x))
        return end_x

    tr.append((a, x))
    tr.append((b, x))
    direction = ctx.get("towards", 1)
    if kind == "human":
        talk = ctx.get("talk", [])
        if action == "wave":
            end = h_wave(ch, a, b)
            if end + 0.6 < b:
                h_idle(ch, end + 0.5, b, talk)
        elif action == "namaste":
            end = h_namaste(ch, a, b)
            if end + 0.6 < b:
                h_idle(ch, end + 0.4, b, talk)
        elif action in ("jump", "celebrate"):
            end = h_jump(ch, a, b, celebrate=action == "celebrate")
            if end + 0.6 < b:
                h_idle(ch, end + 0.4, b, talk)
        elif action == "dance":
            if ctx.get("beats"):
                h_dance_music(ch, a, b, ctx["beats"])
            else:
                h_dance(ch, a, b)
        elif action == "fight":
            h_fight(ch, a, b, x, direction)
        elif action == "fall":
            h_fall(ch, a, b, direction)
        elif action == "sit":
            h_sit(ch, a, b)
            if ch.get("flat"):
                photo_stool(ch, a, b, x)
        elif action == "laugh":
            h_laugh(ch, a, b)
        elif action == "cry":
            h_cry(ch, a, b)
        elif action == "angry":
            h_angry(ch, a, b)
        elif action == "scared":
            h_scared(ch, a, b)
        elif action == "think":
            h_think(ch, a, b)
        elif action == "point":
            h_point(ch, a, b, direction)
            h_idle(ch, a + 0.6, b, [])
        elif action == "clap":
            h_clap(ch, a, b)
        elif action == "bow":
            h_bow(ch, a, b)
        elif action == "sleep":
            h_sleep(ch, a, b)
            ch["closed"].append((a + 0.5, b - 0.3))
        elif action in ("nod", "yes"):
            h_nod(ch, a, b, 0)
        elif action in ("no", "shake"):
            h_nod(ch, a, b, 1)
        elif action == "push":
            h_push(ch, a, b, direction)
        elif action == "bounce":
            baby_bounce(ch, a, b)
        else:
            h_idle(ch, a, b, talk)
    elif kind == "snake":
        if action == "dance" and ctx.get("beats"):
            q_dance_music(ch, a, b, ctx["beats"])
        elif action in ("angry", "fight", "bark", "scared"):
            s_strike(ch, a, b, fight=action == "fight")
        elif action == "sleep":
            ch["closed"].append((a + 0.5, b - 0.3))
            K(ch["rise"], "rotation_euler", 1, fr(a + 0.5), 0.9)
            K(ch["rise"], "rotation_euler", 1, fr(max(a + 0.55, b - 0.4)), 0.9)
        else:
            s_idle(ch, a, b)
    elif kind == "quad":
        if action == "dance" and ctx.get("beats"):
            q_dance_music(ch, a, b, ctx["beats"])
        elif action in ("jump", "dance", "celebrate"):
            q_jump(ch, a, b)
        elif action == "fight":
            q_fight(ch, a, b, x, direction)
        elif action in ("angry", "bark"):
            q_angry(ch, a, b)
        elif action == "sit":
            q_sit(ch, a, b)
        elif action == "sleep":
            q_sleep(ch, a, b)
            ch["closed"].append((a + 0.5, b - 0.3))
        elif action == "scared":
            q_scared(ch, a, b)
        else:
            q_idle(ch, a, b, [])
    else:
        if action == "dance" and ctx.get("beats"):
            q_dance_music(ch, a, b, ctx["beats"])
        elif action in ("fly", "dance", "celebrate"):
            b_fly(ch, a, b, hover=True)
        elif action in ("jump",):
            q_jump(ch, a, b)
        elif action == "sleep":
            ch["closed"].append((a + 0.5, b - 0.3))
            q_idle(ch, a, b, [])
        else:
            q_idle(ch, a, b, [])
    return x


# ============================================================================ staging + animation per scene
KX, KY = frame_k()
cam_keys = []        # (time, x, z, dist, look_z)
scene_x_ranges = {}  # background -> [min, max]
for ch in characters.values():
    ch["track"] = []
    ch["closed"] = []
    ch["base_z"] = 0.0

set_interp("BEZIER")
for si, s in enumerate(SCENES):
    a0, b0 = float(s["start"]), float(s["end"])
    cast = [c for c in s.get("cast", []) if c["id"] in characters]
    lines = [ln for ln in s.get("lines", []) if ln.get("speaker") in characters]
    n = len(cast)

    # --- slots (left -> right) ---------------------------------------------------
    gap = 0.35 if n <= 3 else 0.2

    def place(rights):
        """slot centres for the cast; rights[i] = the animal faces right (its nose reaches to the right)"""
        spans = []
        for i, c in enumerate(cast):
            ch_ = characters[c["id"]]
            if ch_.get("reach"):
                back, front = ch_["reach"]
                spans.append((back, front) if rights[i] else (front, back))     # (left part, right part)
            else:
                spans.append((ch_["width"] / 2, ch_["width"] / 2))
        tw = sum(l_ + r_ for l_, r_ in spans) + gap * max(0, n - 1)
        out, cx_ = [], -tw / 2
        for l_, r_ in spans:
            out.append(cx_ + l_)
            cx_ += l_ + r_ + gap
        return out, tw

    # animals face the middle of the group (as staged below): the left ones look right, the right ones left
    rights = [True] * n
    for _ in range(3):
        xs, total_w = place(rights)
        mx = sum(xs) / n if n else 0.0
        new = [(x_ <= mx) if n > 1 else True for x_ in xs]
        if new == rights:
            break
        rights = new
    widths = [characters[c["id"]]["width"] for c in cast]
    slot = {c["id"]: xs[i] for i, c in enumerate(cast)}
    for i, c in enumerate(cast):
        ch = characters[c["id"]]
        ch["root"].location.y = 0.25 * (i % 2) if n > 3 else 0.0
    mean_x = sum(xs) / n if n else 0.0
    tallest = max([characters[c["id"]]["height"] for c in cast] + [1.6])
    if any(c.get("action") == "fly" for c in cast):
        tallest = max(tallest, 3.0)
    jumpy = {"jump", "celebrate", "dance"}
    if any(c.get("action") in jumpy for c in cast) or any((ln.get("action") or "") in jumpy for ln in lines):
        tallest += 0.55

    # --- camera framing ---------------------------------------------------------
    need_w = max(total_w + 1.8 + (0.6 if n >= 3 else 0), 3.2)
    need_h = tallest * 1.18 + 0.35
    dist = max(need_w / KX, need_h / KY, 4.2)
    look_z = (tallest * 1.18 - 0.35) / 2 + 0.1
    vis_half = KX * dist / 2
    edge_l, edge_r = mean_x - vis_half - 1.0, mean_x + vis_half + 1.0

    # several characters travelling together keep together (the slowest sets the speed)
    movers = [c for c in cast if (c.get("action") or "") in ("walk", "run", "chase", "fly", "swim")]
    group_speed = None
    if len(movers) >= 2:
        group_speed = min(WALK_SPEED[c["action"]] * speed_k(characters[c["id"]]) for c in movers)

    # --- per character: segments from the cast action + line actions -----------
    for i, c in enumerate(cast):
        cid = c["id"]
        ch = characters[cid]
        base = (c.get("action") or "idle").lower()
        x = slot[cid]
        others = [slot[o["id"]] for o in cast if o["id"] != cid]
        towards = 1 if not others else (1 if min(others, key=lambda ox: abs(ox - x)) > x else -1)
        if ch["kind"] == "human":
            face = clamp(-x * 0.22, -0.5, 0.5) if n > 1 else 0.18
        else:
            face = 1.0 if (x <= mean_x if n > 1 else True) else -1.0
        talk = [(float(ln["start"]), float(ln["end"])) for ln in lines if ln["speaker"] == cid]
        my_lines = sorted([ln for ln in lines if ln["speaker"] == cid and ln.get("action")], key=lambda ln: ln["start"])
        segs, cur = [], a0
        first = base
        rest_action = base
        if base == "enter":
            rest_action = "idle"
        if base == "exit":
            first = rest_action = "idle"
        if base == "enter":
            need = min(b0 - a0, abs(x - edge_l) / (WALK_SPEED["enter"] * speed_k(ch)) + 0.3)
            segs.append((a0, a0 + need, "enter"))
            cur = a0 + need
        for ln in my_lines:
            ls, le = max(float(ln["start"]), cur), min(float(ln["end"]), b0)
            if le - ls < 0.4:
                continue
            if ls - cur > 0.05:
                segs.append((cur, ls, rest_action if cur > a0 else first if first != "enter" else rest_action))
            segs.append((ls, le, ln["action"].lower()))
            cur = le
        if base == "exit":
            need = min(b0 - cur, abs(edge_r - x) / (WALK_SPEED["exit"] * speed_k(ch)) + 0.3)
            if b0 - need - cur > 0.05:
                segs.append((cur, b0 - need, "idle"))
            segs.append((b0 - need, b0, "exit"))
        elif b0 - cur > 0.05:
            segs.append((cur, b0, rest_action if cur > a0 else (first if first != "enter" else rest_action)))

        ctx = dict(edge_l=edge_l, edge_r=edge_r, towards=towards, talk=talk, dir=1, beats=s.get("beats") or [],
                   group_speed=group_speed, others=others, scene_start=a0)
        if base in ("enter",) and x > mean_x + 0.1 and n > 1:
            ctx["dir"] = -1
            ctx["edge_l"], ctx["edge_r"] = edge_r, edge_l
        for (sa, sb, act) in segs:
            if act in ("walk", "run", "chase", "fly", "swim"):
                ctx["dir"] = 1
            x = do_action(ch, act, sa, sb, x, face, ctx)
            if act == "enter" and ctx.get("dir", 1) == -1:
                ctx["dir"] = 1
        c["_face"] = face

    # --- listeners look at the speaker; speaker looks at the nearest listener --
    set_interp("BEZIER")
    for c in cast:
        ch = characters[c["id"]]
        K(ch["head"], "rotation_euler", 2, fr(a0), 0.0)
    for ln in lines:
        sp = ln["speaker"]
        ls, le = float(ln["start"]), float(ln["end"])
        for c in cast:
            ch = characters[c["id"]]
            if c.get("action") in TRAVEL and c.get("action") != "enter":
                continue
            others = [slot[o["id"]] for o in cast if o["id"] != c["id"]]
            if c["id"] == sp:
                if not others:
                    continue
                tx = min(others, key=lambda ox: abs(ox - slot[c["id"]]))
            else:
                tx = slot.get(sp, 0.0)
            d = 1 if tx > slot[c["id"]] else -1
            if ch["kind"] == "human":
                yaw = clamp(0.55 * d - c["_face"], -0.7, 0.7) * (0.5 if c["id"] == sp else 1.0)
                if ch.get("jaw") is not None:
                    yaw *= 0.4
            else:
                yaw = 0.35 * d * (1 if c["_face"] >= 0 else -1)
            K(ch["head"], "rotation_euler", 2, fr(ls + 0.1), yaw)
            K(ch["head"], "rotation_euler", 2, fr(max(ls + 0.15, le - 0.1)), yaw)
            K(ch["head"], "rotation_euler", 2, fr_end(min(b0, le + 0.35)), 0.0 if le + 0.4 > b0 else yaw * 0.4)
    for c in cast:
        K(characters[c["id"]]["head"], "rotation_euler", 2, fr_end(b0), 0.0)

    # --- camera path: follow the group, lean towards the speaker -----------------
    def cast_mean(t):
        vals = []
        for c in cast:
            tr = [p for p in characters[c["id"]]["track"] if a0 - 0.01 <= p[0] <= b0 + 0.01]
            if not tr:
                vals.append(slot[c["id"]])
                continue
            tr.sort()
            v = tr[0][1]
            for (t1, x1), (t2, x2) in zip(tr, tr[1:]):
                if t1 <= t <= t2:
                    v = x1 if t2 - t1 < 1e-6 else x1 + (x2 - x1) * (t - t1) / (t2 - t1)
                    break
                if t > t2:
                    v = x2
            vals.append(v)
        return sum(vals) / len(vals) if vals else 0.0

    t = a0
    xmin = xmax = mean_x
    while True:
        cxm = cast_mean(t)
        lean, zoom = 0.0, 1.0
        if n >= 2 and not PREVIEW:
            for ln in lines:
                if float(ln["start"]) - 0.2 <= t <= float(ln["end"]) and ln["speaker"] in slot:
                    lean = (slot[ln["speaker"]] - mean_x) * (0.3 if n <= 2 else 0.18)
                    zoom = 0.9 if n <= 3 else 0.96
                    break
        if not PREVIEW and t - a0 < 0.01:
            zoom = 1.08
        cam_keys.append((t, cxm + lean, look_z, dist * zoom, si))
        xmin, xmax = min(xmin, cxm), max(xmax, cxm)
        if t >= b0:
            break
        t = min(b0, t + 0.5)
    rng = scene_x_ranges.setdefault(s.get("background", "sky"), [1e9, -1e9])
    rng[0] = min(rng[0], xmin - vis_half * 1.4 - 2)
    rng[1] = max(rng[1], xmax + vis_half * 1.4 + 2)
    s["_x0"] = mean_x
    s["_vis"] = vis_half

# ghosts and floating characters bob up and down all the time
set_interp("BEZIER")
for ch in characters.values():
    hv = ch.get("hover")
    if hv is None:
        continue
    t, i = 0.0, 0
    while t <= DURATION + 0.9:
        K(hv, "location", 2, fr(t), 0.42 + (0.14 if i % 2 else 0.0))
        t += 0.9
        i += 1

# camera keys (hard cut at each scene start)
set_interp("BEZIER")
prev_scene = None
for (t, x, lz, d, si) in cam_keys:
    f = fr(t) if si == prev_scene or prev_scene is None else fr(t)
    if prev_scene is not None and si != prev_scene and f > 1:
        # hold the last shot until the frame before the cut
        cam.keyframe_insert("location", frame=f - 1)
        cam.keyframe_insert("rotation_euler", frame=f - 1)
    cam.location = (x, -d, lz + 0.35 + d * 0.03)
    target = Vector((x, 0, lz))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    cam.keyframe_insert("location", frame=f)
    cam.keyframe_insert("rotation_euler", frame=f)
    prev_scene = si
log("Camera: %d moves" % len(cam_keys))

# ============================================================================ backgrounds + props
set_interp("CONSTANT")
night_needed = any(time_of(s) in DARK_TIMES for s in SCENES)
for name, (x0, x1) in scene_x_ranges.items():
    GROUP.clear()
    DAY_ONLY.clear()
    NIGHT_ONLY.clear()
    CUR["ink"] = 0.03
    BUILDERS.get(name, bg_sky)(x0, x1)
    objs = list(GROUP)
    day = list(DAY_ONLY)
    night = list(NIGHT_ONLY)
    special = set(day) | set(night)
    apply_visibility([o for o in objs if o not in special], schedule(lambda i, s, n=name: s.get("background") == n))
    apply_visibility(day, schedule(lambda i, s, n=name: s.get("background") == n and time_of(s) not in DARK_TIMES))
    apply_visibility(night, schedule(lambda i, s, n=name: s.get("background") == n and time_of(s) in LIT_TIMES))
log("Backgrounds: " + ", ".join(scene_x_ranges))

if night_needed:
    GROUP.clear()
    xs_all = [v for r in scene_x_ranges.values() for v in r]
    lo, hi = min(xs_all), max(xs_all)
    sphere("moon", None, ((lo + hi) / 2 - 5, 35, 9.0), 1.4, material=mat((0.97, 0.96, 0.85), emit=True, strength=1.5), ink=0)
    m_star = mat((1.0, 1.0, 0.9), emit=True, strength=2.0)
    rnd = _rnd("stars")
    for i in range(int(min(400, 60 + (hi - lo) * 3))):
        sphere("star", None, (rnd.uniform(lo - 20, hi + 20), 40, rnd.uniform(3.5, 18)), rnd.uniform(0.06, 0.12),
               material=m_star, seg=6, ink=0)
    apply_visibility(list(GROUP), schedule(lambda i, s: time_of(s) in DARK_TIMES and s.get("background") not in INDOOR))

AUTO_SPOTS = [(-3.8, 2.8), (3.8, 2.8), (0.0, 5.0), (-6.5, 5.5), (6.5, 5.5), (-2.0, 7.5), (2.5, 7.5), (-9, 6), (9, 6)]
SIDE_SPOTS = [(-3.2, 1.4), (3.2, 1.4), (-4.6, 2.0), (4.6, 2.0)]
FRONT_SPOTS = [(-2.0, -0.9), (2.0, -0.9), (-3.0, -0.6), (3.0, -0.6), (0, -1.2)]
for si, s in enumerate(SCENES):
    props = s.get("props") or []
    if not props:
        continue
    GROUP.clear()
    NIGHT_ONLY.clear()
    CUR["ink"] = 0.025
    x0 = s.get("_x0", 0.0)
    vis = s.get("_vis", 4.0)
    counters = {"back": 0, "side": 0, "front": 0}
    for pi, pr in enumerate(props):
        name = pr.get("name")
        if name not in PROPS:
            continue
        fn, scl, where = PROPS[name]
        pos = (pr.get("pos") or "auto").lower()
        for k in range(max(1, min(6, int(pr.get("count") or 1)))):
            n = f"s{si}_{name}{pi}_{k}"
            if where == "sky":
                fn(n, x0 + (-0.25 + 0.5 * ((pi + k) % 2)) * vis * 2, 20)
                continue
            if where == "river":
                p_river(n, x0, 4.0, 1.0, vis * 6 + 40)
                continue
            if where == "rainbow":
                p_rainbow(n, x0, 30, 1.2)
                continue
            if where == "road":
                p_road(n, x0, 3.6 + 3.8 * k, 1.0, vis * 6 + 40)
                continue
            if pos == "left":
                x, y = x0 - vis * 0.62 - k * 1.5, 2.2 + k * 0.8
            elif pos == "right":
                x, y = x0 + vis * 0.62 + k * 1.5, 2.2 + k * 0.8
            elif pos == "center":
                x, y = x0 + k * 1.8, 3.4
            elif pos == "front" or (pos == "auto" and where == "front"):
                j = counters["front"] + k
                side = -1 if j % 2 == 0 else 1
                x, y = x0 + side * vis * (0.78 - 0.12 * (j // 2)), -0.7 + 0.3 * (j // 2)
                if k == 0:
                    counters["front"] += 1
            elif pos in ("far", "back"):
                x, y = x0 + (k - 1) * 5.0 + pi * 1.3, 9.0 if pos == "far" else 6.0
            else:
                pool = {"back": AUTO_SPOTS, "far": AUTO_SPOTS[3:], "side": SIDE_SPOTS, "front": FRONT_SPOTS,
                        "center": [(0, 3.4)]}.get(where, AUTO_SPOTS)
                key = where if where in counters else "back"
                x, y = pool[counters[key] % len(pool)]
                counters[key] += 1
                x += x0
                if where == "far":
                    y += 4
            fn(n, x, y, scl)
    night = set(NIGHT_ONLY)
    apply_visibility([o for o in GROUP if o not in night], schedule(lambda i, s2, k=si: i == k))
    apply_visibility(list(night), schedule(lambda i, s2, k=si: i == k and time_of(s2) in LIT_TIMES))

# ============================================================================ outlines
bpy.context.view_layer.update()
ink_m = outline_mat()
for ob, w in (INK if INK_SCALE > 0 else []):
    w *= INK_SCALE
    try:
        s = ob.matrix_world.to_scale()
        k = max(1e-4, (abs(s.x) + abs(s.y) + abs(s.z)) / 3)
        ob.data.materials.append(ink_m)
        idx = len(ob.data.materials) - 1
        mod = ob.modifiers.new("Ink", "SOLIDIFY")
        mod.thickness = w / k
        mod.offset = 1.0
        mod.use_flip_normals = True
        mod.use_rim = False
        mod.material_offset = idx
    except Exception as e:
        log("outline skipped for %s: %s" % (ob.name, e))
log("Outlines: %d objects" % len(INK))

# ============================================================================ sky colour + night tint per scene
toon_group()
tint_sock = _TOON["tint"].outputs[0]
for i, s in enumerate(SCENES):
    f = starts[i]
    tm = time_of(s)
    bgn = s.get("background", "sky")
    col = TIME_SKY.get(tm, SKY.get(bgn, SKY["sky"])) if bgn not in INDOOR else SKY.get(bgn, SKY["sky"])
    bg_node.inputs[0].default_value = [srgb_to_linear(c) for c in col] + [1.0]
    bg_node.inputs[0].keyframe_insert("default_value", frame=f)
    tint = TIME_TINT.get(tm, (1, 1, 1)) if bgn not in INDOOR or tm == "night" else (1, 1, 1)
    if bgn in INDOOR and tm in DARK_TIMES:
        tint = (0.75, 0.72, 0.85)
    tint_sock.default_value = [srgb_to_linear(c) for c in tint] + [1.0]
    tint_sock.keyframe_insert("default_value", frame=f)
    if PBR:
        # world light is the sky colour; the key light changes with the time of day
        bg_node.inputs[1].default_value = 0.55 if tm in DARK_TIMES else 0.85
        bg_node.inputs[1].keyframe_insert("default_value", frame=f)
        k = SUN["key"]
        k.energy = {"night": 0.9, "evening": 2.6, "spooky": 0.8}.get(tm, 3.2)
        k.color = {"night": (0.55, 0.65, 1.0), "evening": (1.0, 0.70, 0.45), "spooky": (0.45, 0.85, 0.80)}.get(tm, (1.0, 0.96, 0.88))
        k.keyframe_insert("energy", frame=f)
        k.keyframe_insert("color", frame=f)


def fcurves_of(id_data):
    ad = getattr(id_data, "animation_data", None)
    if not ad or not ad.action:
        return []
    act = ad.action
    try:
        fcs = list(act.fcurves)
        if fcs:
            return fcs
    except Exception:
        pass
    out = []
    try:  # Blender 4.4+ layered actions
        for layer in act.layers:
            for strip in layer.strips:
                for bag in strip.channelbags:
                    out.extend(bag.fcurves)
    except Exception:
        pass
    return out


# sky colour and tint must switch at the cut, not fade over the whole scene
for idd in (_TOON["group"], world.node_tree, SUN.get("key")):
    if idd is None:
        continue
    for fc in fcurves_of(idd):
        for kp in fc.keyframe_points:
            kp.interpolation = "CONSTANT"

# ============================================================================ flocks of birds
set_interp("LINEAR")
for rig, wings in FLOCKS:
    x_start = rig.location.x
    rig.keyframe_insert("location", index=0, frame=1)
    rig.location.x = x_start + DURATION * 1.6
    rig.keyframe_insert("location", index=0, frame=TOTAL)
    set_interp("CONSTANT")
    t, i = 0.0, 0
    while t < DURATION:
        for pv, sxn in wings:
            K(pv, "rotation_euler", 1, fr(t), sxn * (0.5 if i % 2 else -0.3))
        t += 0.2
        i += 1
    set_interp("LINEAR")

# ============================================================================ lip-sync (only the speaker's mouth moves)
MOUTH = {  # Rhubarb mouth shapes -> (width, height) of the mouth
    "X": (1.0, 0.22), "A": (0.9, 0.18), "B": (1.0, 0.50), "C": (1.1, 0.80), "D": (1.2, 1.05),
    "E": (0.8, 0.75), "F": (0.6, 0.62), "G": (1.0, 0.35), "H": (1.0, 0.6),
}


def cues_from_wav(path):
    """Fallback when Rhubarb is not installed: open the mouth by loudness."""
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
    cues, last = [], None
    for i, lv in enumerate(levels):
        x = lv / ref
        v = "X" if x < 0.06 else "B" if x < 0.25 else ("C" if (i // 3) % 2 else "E") if x < 0.55 else "D"
        if v != last:
            cues.append({"start": i / FPS, "value": v})
            last = v
    return cues


cues = []
cues_path = P.get("cuesPath")
if cues_path and os.path.exists(cues_path):
    with open(cues_path, encoding="utf-8") as fh:
        cues = json.load(fh).get("mouthCues", [])
    log("Lip-sync: %d Rhubarb mouth shapes" % len(cues))
elif P.get("audioPath") and os.path.exists(P.get("audioPath")):
    cues = cues_from_wav(P["audioPath"])
    log("Lip-sync: %d volume-based mouth shapes" % len(cues))
cues = sorted(cues, key=lambda c: float(c["start"]))

set_interp("CONSTANT")
for ch in characters.values():
    rig = ch["mouth"]
    rig.scale = (MOUTH["X"][0], 1, MOUTH["X"][1])
    rig.keyframe_insert("scale", frame=1)

all_lines = [ln for s in SCENES for ln in s.get("lines", []) if ln.get("speaker") in characters]
for ln in all_lines:
    rig = characters[ln["speaker"]]["mouth"]
    ls, le = float(ln["start"]), float(ln["end"])
    inside = [c for c in cues if ls - 0.05 <= float(c["start"]) < le]
    before = [c for c in cues if float(c["start"]) < ls]
    first = before[-1]["value"] if before else "X"
    jaw = characters[ln["speaker"]].get("jaw")
    for t, v in [(ls, first)] + [(float(c["start"]), c.get("value", "X")) for c in inside]:
        sx, sz = MOUTH.get(v, MOUTH["X"])
        rig.scale = (sx, 1, sz)
        rig.keyframe_insert("scale", frame=fr(max(t, ls)))
        if jaw is not None:
            K(jaw, "location", 2, fr(max(t, ls)), -0.13 * max(0.0, sz - 0.22))
    rig.scale = (MOUTH["X"][0], 1, MOUTH["X"][1])
    rig.keyframe_insert("scale", frame=fr(le))
    if jaw is not None:
        K(jaw, "location", 2, fr(le), 0.0)

# ============================================================================ elbows + knees of photo people
def _fcurve(obj, path, index):
    """the animation curve of obj.path[index] (Blender 4.2 .. 5.x)"""
    ad = obj.animation_data
    if ad is None or ad.action is None:
        return None
    act = ad.action
    try:
        fc = act.fcurves.find(path, index=index)
        if fc is not None:
            return fc
    except Exception:
        pass
    try:  # slotted / layered actions (4.4+)
        for layer in act.layers:
            for strip in layer.strips:
                cb = strip.channelbag(ad.action_slot)
                if cb is not None:
                    fc = cb.fcurves.find(path, index=index)
                    if fc is not None:
                        return fc
    except Exception:
        pass
    return None


def bake_photo_joints(ch):
    """The cartoon animation turns only shoulders and hips. Photo people get elbows and knees that bend with it:
    elbows a little bent at rest, the forearm bends further up when the arm is raised to the side (wave,
    celebrate), towards the camera when the arm comes forward (namaste, clap), and trails behind fast moves;
    knees bend while a leg swings forward (walk, run) and fold so the shin hangs down when the thigh comes
    forward (sit)."""
    elbows, knees = ch.get("elbows") or {}, ch.get("knees") or {}
    if not elbows and not knees:
        return
    step = 1 if TOTAL <= 2400 else 2
    frames = list(range(1, TOTAL + 1, step))
    if frames[-1] != TOTAL:
        frames.append(TOTAL)
    curves = {}

    def val(obj, idx, f):
        key = (obj.name, idx)
        if key not in curves:
            curves[key] = _fcurve(obj, "rotation_euler", idx)
        fc = curves[key]
        return fc.evaluate(f) if fc is not None else obj.rotation_euler[idx]

    for side, sg in (("L", 1), ("R", -1)):
        sh = ch["arm_l"] if side == "L" else ch["arm_r"]
        el = elbows.get(side)
        hip = ch["leg_l"] if side == "L" else ch["leg_r"]
        kn = knees.get(side)
        for f in frames:
            fp = max(1, f - 3)
            if el is not None:
                sx, sy = val(sh, 0, f), val(sh, 1, f)
                psx, psy = val(sh, 0, fp), val(sh, 1, fp)
                raise_side = max(0.0, sg * sy - 0.45)        # arm lifted outward
                forward = max(0.0, -sx - 0.25)               # arm lifted forward
                bend_y = -sg * 0.12 + sg * min(1.3, 0.9 * raise_side) + 0.45 * (psy - sy)
                bend_x = -min(1.4, 0.8 * forward) + 0.45 * (psx - sx)
                el.rotation_euler = (clamp(bend_x, -1.6, 0.4), clamp(bend_y, -1.6, 1.6), 0.0)
                el.keyframe_insert("rotation_euler", index=0, frame=f)
                el.keyframe_insert("rotation_euler", index=1, frame=f)
            if kn is not None:
                hx, phx = val(hip, 0, f), val(hip, 0, fp)
                swing_fwd = max(0.0, phx - hx)               # thigh moving forward (rotation going negative)
                # big thigh angles (sitting) fold the knee so the shin hangs down; in walking only the leg that
                # swings forward bends (the standing leg stays straight)
                knee = max(0.0, -hx - 0.55) * 1.4 + min(0.8, 5.0 * swing_fwd)
                kn.rotation_euler = (clamp(knee, 0.0, 1.75), 0.0, 0.0)
                kn.keyframe_insert("rotation_euler", index=0, frame=f)


def photo_skirt(ch):
    """saree / long-dress photo people: when the body goes down (sitting on the stool, crouching), the skirt from
    the hips down gets shorter by the same amount, so the hem stays on the floor instead of sinking into it"""
    skirt, L = ch.get("skirt"), float(ch.get("skirt_len") or 0.0)
    if skirt is None or L <= 0.01:
        return
    fz = _fcurve(ch["pose"], "location", 2)
    if fz is None:
        return
    base = ch.get("base_z", 0.0)
    prev = None
    for f in range(1, TOTAL + 1):
        dz = min(0.0, fz.evaluate(f) - base)
        s = max(0.3, (L + dz) / L)
        if prev is None or abs(s - prev) > 1e-4 or f == TOTAL:
            if prev is not None and abs(s - prev) > 1e-4 and f > 1:
                skirt.scale = (1.0, 1.0, prev)
                skirt.keyframe_insert("scale", index=2, frame=f - 1)
            skirt.scale = (1.0, 1.0, s)
            skirt.keyframe_insert("scale", index=2, frame=f)
            prev = s


def photo_sideways(ch):
    """A flat photo has no side view, so a photo person always faces the camera (a 'billboard'), and while
    walking / running the swings that the animation makes forwards-backwards (invisible on a flat picture) are
    turned into sideways swings across the screen, in the walking direction - a side-view walk. Starting,
    stopping or turning round shows a quick card-flip turn."""
    root, bill = ch["root"], ch.get("bill")
    cam = scene.camera
    if bill is not None and cam is not None:
        con = bill.constraints.new("LOCKED_TRACK")
        con.target = cam
        con.track_axis = "TRACK_NEGATIVE_Y"
        con.lock_axis = "LOCK_Z"
    fx = _fcurve(root, "location", 0)
    if fx is None:
        return
    # walking direction per frame from the speed across the screen (+1 right, -1 left, 0 standing)
    dirs = {}
    for f in range(1, TOTAL + 1):
        v = (fx.evaluate(f + 1) - fx.evaluate(f - 1)) * FPS / 2.0
        dirs[f] = (1 if v > 0 else -1) if abs(v) > 0.25 else 0
    # ignore single-frame flickers
    for f in range(2, TOTAL):
        if dirs[f - 1] == dirs[f + 1] != dirs[f]:
            dirs[f] = dirs[f - 1]
    travel = [f for f in range(1, TOTAL + 1) if dirs[f]]
    if not travel:
        return
    objs = [ch["leg_l"], ch["leg_r"], ch["arm_l"], ch["arm_r"]]
    objs += list((ch.get("knees") or {}).values()) + list((ch.get("elbows") or {}).values())
    pin = set(travel)
    for f in travel:      # keep the frames just outside a walk as they are, so nothing leaks into them
        for g in (f - 1, f + 1):
            if 1 <= g <= TOTAL and not dirs[g]:
                pin.add(g)
    frames = sorted(pin)
    curves = {}

    def val(obj, idx, f):
        key = (obj.name, idx)
        if key not in curves:
            curves[key] = _fcurve(obj, "rotation_euler", idx)
        fc = curves[key]
        return fc.evaluate(f) if fc is not None else obj.rotation_euler[idx]

    # read everything first, then write (writing changes the curves)
    new = []
    for f in frames:
        d = dirs[f]
        for obj in objs:
            x, y = val(obj, 0, f), val(obj, 1, f)
            # forward (rotation -X) becomes "towards the walking direction" across the screen
            new.append((obj, f, 0.0 if d else x, y + d * x if d else y))
    for obj, f, x, y in new:
        obj.rotation_euler[0], obj.rotation_euler[1] = x, y
        obj.keyframe_insert("rotation_euler", index=0, frame=f)
        obj.keyframe_insert("rotation_euler", index=1, frame=f)

    # saree / long dress: the skirt trails behind the walk, swings with the steps and flares at the hem
    skirt = ch.get("skirt")
    if skirt is not None:
        dist = 0.0
        last_x = fx.evaluate(1)
        for f in range(1, TOTAL + 1):
            xf = fx.evaluate(f)
            dist += abs(xf - last_x)
            last_x = xf
            if f not in pin:
                continue
            d = dirs[f]
            if d:
                fast = abs(fx.evaluate(f + 1) - fx.evaluate(f - 1)) * FPS / 2.0 > 2.0   # running
                ph = 2 * math.pi * dist / (1.6 if fast else 1.1)
                ang = (0.09 if fast else 0.05) + (0.09 if fast else 0.06) * math.sin(ph - math.pi / 2)
                flare = 1.0 + (0.07 if fast else 0.04) * abs(math.sin(ph))
            else:
                ang, flare = 0.0, 1.0
            # a + turn about Y swings the hem to -x: behind when walking right; mirrored for walking left
            skirt.rotation_euler[1] = d * ang
            skirt.keyframe_insert("rotation_euler", index=1, frame=f)
            skirt.scale[0] = flare
            skirt.keyframe_insert("scale", index=0, frame=f)
    # card-flip turn when starting, stopping or turning round
    if bill is not None:
        prev = dirs[1]
        for f in range(2, TOTAL + 1):
            if dirs[f] != prev:
                for g, s in ((f - 4, 1.0), (f, 0.3), (f + 4, 1.0)):
                    if 1 <= g <= TOTAL:
                        bill.scale = (s, 1.0, 1.0)
                        bill.keyframe_insert("scale", index=0, frame=g)
                prev = dirs[f]

    # the face turns three-quarter towards the walking direction (swapped while the card-flip hides it)
    hs = ch.get("headswap")
    if hs:
        def head_state(f, d):
            for fe, te in hs["pairs"]:
                fe.scale = (1.0, 1.0, 1.0) if d == 0 else (0.001, 0.001, 0.001)
                te.scale = (float(d), 1.0, 1.0) if d else (0.001, 0.001, 0.001)
                fe.keyframe_insert("scale", frame=f)
                te.keyframe_insert("scale", frame=f)
            hs["shift"].location = (d * hs["dx"], 0.0, 0.0)
            hs["shift"].keyframe_insert("location", index=0, frame=f)

        head_state(1, dirs[1])
        prev = dirs[1]
        for f in range(2, TOTAL + 1):
            if dirs[f] != prev:
                head_state(f - 1, prev)   # hold the old look up to the frame before ...
                head_state(f, dirs[f])    # ... and switch on this one (the card-flip is at its narrowest)
                prev = dirs[f]


# ============================================================================ blinking
def eye_key(ch, f, z):
    """eyes open (z = 1) .. closed (z ~ 0.08). Drawn eyes squash; photo people's eyelids slide down instead."""
    eyes = ch["eyes"]
    eyes.scale = (1, 1, z)
    eyes.keyframe_insert("scale", index=2, frame=f)
    for lid in ch.get("lids") or ():
        lid.scale = (1, 1, clamp((1.0 - z) / 0.92, 0.001, 1.0))
        lid.keyframe_insert("scale", index=2, frame=f)


set_interp("BEZIER")
for ch in characters.values():
    if ch.get("flat"):
        bake_photo_joints(ch)
        photo_sideways(ch)
        photo_skirt(ch)

set_interp("LINEAR")
for ch in characters.values():
    closed = ch["closed"]
    if ch.get("lids"):
        eye_key(ch, 1, 1.0)   # eyelids start open (hidden)
    for (c0, c1) in closed:
        if c1 - c0 < 0.3:
            continue
        for f, z in ((fr(c0) - 1, 1.0), (fr(c0) + 2, 0.08), (fr(c1) - 2, 0.08), (fr(c1), 1.0)):
            eye_key(ch, max(1, f), z)
    if PREVIEW:
        continue
    t = random.uniform(1.0, 2.5)
    while t < DURATION - 0.5:
        if not any(c0 - 0.3 <= t <= c1 + 0.3 for c0, c1 in closed):
            f = fr(t)
            for df, z in ((0, 1.0), (2, 0.1), (4, 1.0)):
                eye_key(ch, min(TOTAL, f + df), z)
        t += random.uniform(2.5, 4.5)

# ============================================================================ render settings
try:
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
except Exception:
    pass

samples = P.get("samples", {})
if ENGINE == "CYCLES":
    scene.render.engine = "CYCLES"
    cy = scene.cycles
    cy.device = "CPU"
    cy.samples = int(samples.get("cycles", 24)) if PBR else max(4, int(samples.get("cycles", 24)) // 3)
    for attr, val in (("use_adaptive_sampling", True), ("use_denoising", PBR), ("max_bounces", 4 if PBR else 2),
                      ("diffuse_bounces", 2 if PBR else 0), ("glossy_bounces", 1 if PBR else 0), ("transmission_bounces", 0),
                      ("transparent_max_bounces", 8)):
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
    try:
        # light passes per frame. Measured on a Radeon RX 550 at Full HD: flat cartoon 24 → 8 passes 0.57 → 0.46 s per
        # frame with the same picture (PSNR 53.8 dB); 3D movie / clay 16 → 10 passes 1.57 → 1.11 s, the soft shadows
        # look the same. 🌟 Cinema keeps more (12 / 16).
        _cin = bool(P.get("cinema"))
        if PBR:
            scene.eevee.taa_render_samples = 16 if _cin else max(6, min(10, int(samples.get("eevee", 32)) // 4))
        else:
            scene.eevee.taa_render_samples = 12 if _cin else max(6, min(8, int(samples.get("eevee", 32)) // 4))
    except Exception:
        pass
    for attr, val in (("use_shadows", PBR), ("use_raytracing", False), ("use_gtao", False), ("use_bloom", False),
                      ("shadow_ray_count", 1), ("shadow_step_count", 4), ("shadow_resolution_scale", 0.5),
                      ("use_volumetric_shadows", False)):
        try:
            setattr(scene.eevee, attr, val)
        except Exception:
            pass

frames_dir = P["framesDir"]
os.makedirs(frames_dir, exist_ok=True)
# the sound effects for the website to mix under the voices (next to the frames folder). Several processes share
# the video ("renderRange"): only the one that draws frame 1 writes them.
if int((P.get("renderRange") or [1])[0]) == 1:
    try:
        _sp = os.path.join(os.path.dirname(os.path.abspath(frames_dir)), "sfx.json")
        with open(_sp + ".tmp", "w", encoding="utf-8") as _fh:
            json.dump(sorted(SFX, key=lambda e: e["t"]), _fh)
        os.replace(_sp + ".tmp", _sp)
        log("Sound effects: %d" % len(SFX))
    except Exception as e:
        log("Sound effects not saved: %s" % e)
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

only = [int(f) for f in (P.get("renderFrames") or []) if 1 <= int(f) <= TOTAL]
if only:
    # stills only (character preview, scene preview, tests)
    log("Rendering %d still frame(s) at %dx%d with %s" % (len(only), W, H, scene.render.engine))
    for f in only:
        scene.frame_set(f)
        scene.render.filepath = os.path.join(frames_dir, "frame_%05d" % f)
        bpy.ops.render.render(write_still=True)
        print("Saved: frame %d" % f, flush=True)
else:
    # "renderRange": several Blender processes share one video (each builds the same animation, draws its part)
    rng = P.get("renderRange") or []
    if len(rng) == 2 and 1 <= int(rng[0]) <= int(rng[1]) <= TOTAL:
        scene.frame_start, scene.frame_end = int(rng[0]), int(rng[1])
    log("Rendering %d frames at %dx%d, %d fps with %s (%d objects)" % (scene.frame_end - scene.frame_start + 1, W, H, FPS,
                                                                       scene.render.engine, len(bpy.data.objects)))
    bpy.ops.render.render(animation=True)
log("Render finished")

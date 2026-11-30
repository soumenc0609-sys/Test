"""
A picture of a 3D model for "✏ Draw our own version" in the asset library:

    blender -b --factory-startup -P render_model.py -- model.(glb|gltf|obj|fbx|stl|ply) out.png

Imports the model, turns it to a three-quarter view, frames it, lights it softly from the upper left and renders it
on a see-through background (Workbench: fast, no graphics card needed). The picture is only the guide that
redraw_asset.py draws the studio's own cartoon from.
"""
import math
import os
import sys

import bpy
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
if len(argv) < 2:
    raise SystemExit("usage: blender -b -P render_model.py -- model out.png")
src, out = argv[0], argv[1]
bpy.ops.wm.read_factory_settings(use_empty=True)
ext = os.path.splitext(src)[1].lower()
try:
    if ext in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=src)
    elif ext == ".obj":
        bpy.ops.wm.obj_import(filepath=src)
    elif ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=src)
    elif ext == ".stl":
        bpy.ops.wm.stl_import(filepath=src)
    elif ext == ".ply":
        bpy.ops.wm.ply_import(filepath=src)
    else:
        raise SystemExit("MODEL-ERROR: unknown 3D file type " + ext)
except RuntimeError as e:
    raise SystemExit("MODEL-ERROR: the 3D file could not be read (%s)" % e)

meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
if not meshes:
    raise SystemExit("MODEL-ERROR: the file has no 3D shape in it")
# the bounding box of everything
lo = Vector((1e9, 1e9, 1e9))
hi = Vector((-1e9, -1e9, -1e9))
for o in meshes:
    for c in o.bound_box:
        w = o.matrix_world @ Vector(c)
        lo = Vector(map(min, lo, w))
        hi = Vector(map(max, hi, w))
centre = (lo + hi) / 2
size = max((hi - lo).length, 1e-6)
# a three-quarter view from a little above, the model framed with a margin
sc = bpy.context.scene
cam_data = bpy.data.cameras.new("cam")
cam_data.type = "ORTHO"
cam_data.ortho_scale = size * 1.08
cam = bpy.data.objects.new("cam", cam_data)
sc.collection.objects.link(cam)
d = Vector((math.sin(math.radians(35)), -math.cos(math.radians(35)), 0.45)).normalized()
cam.location = centre + d * size * 3
cam.rotation_euler = (centre - cam.location).to_track_quat("-Z", "Y").to_euler()
sc.camera = cam
sc.render.engine = "BLENDER_WORKBENCH"
shading = sc.display.shading
shading.light = "STUDIO"
shading.color_type = "MATERIAL"
for attr, val in (("show_shadows", True), ("show_cavity", True), ("cavity_type", "WORLD")):
    try:
        setattr(shading, attr, val)
    except Exception:
        pass
try:
    # a textured model shows its textures (else its material colours)
    if any(n.type == "TEX_IMAGE" for m in bpy.data.materials if m.use_nodes for n in m.node_tree.nodes):
        shading.color_type = "TEXTURE"
except Exception:
    pass
sc.render.film_transparent = True
sc.render.resolution_x = sc.render.resolution_y = 1024
sc.render.image_settings.file_format = "PNG"
sc.render.image_settings.color_mode = "RGBA"
sc.render.filepath = out
bpy.ops.render.render(write_still=True)
print("MODEL-OK", out, flush=True)

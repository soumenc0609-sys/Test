"""
🌊 Moving water for the 2D story cartoon's painted places, made in Blender (3D):

    blender -b --factory-startup -P water3d.py -- out_dir [frames] [width] [height]

Only the MOVEMENT comes from 3D. A real wave surface (Blender's ocean) is seen by a camera that stands like the
painter's eye - the horizon on the top edge of the picture, the water coming towards the viewer below it - and is
written as grey pictures: light where a wave turns its face to the viewer, dark in the troughs. They carry no colour
and no detail of their own. The 2D renderer (Renderer2D/water.py) lays them over the painted water in the painter's
own colours, softness and picture size, so the water moves and still belongs to the drawing.

Writes out_dir/raw_000.png … (8-bit grey) and prints "Saved: <file>" per frame.
"""
import math
import os
import sys

import bpy

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
OUT = argv[0]
FRAMES = int(argv[1]) if len(argv) > 1 else 60
W = int(argv[2]) if len(argv) > 2 else 2600
H = int(argv[3]) if len(argv) > 3 else 300
os.makedirs(OUT, exist_ok=True)

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
for eng in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):
    try:
        scene.render.engine = eng
        break
    except TypeError:
        continue
scene.render.resolution_x, scene.render.resolution_y, scene.render.resolution_percentage = W, H, 100
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "BW"
scene.render.image_settings.compression = 15
scene.view_settings.view_transform = "Standard"
scene.display_settings.display_device = "sRGB"
try:
    scene.eevee.taa_render_samples = 16
except Exception:
    pass
world = bpy.data.worlds.new("w")
world.use_nodes = True
world.node_tree.nodes["Background"].inputs[0].default_value = (0, 0, 0, 1)
scene.world = world

# ------------------------------------------------------------------------------------------------ the water
SIZE, REPEAT_X, REPEAT_Y = 40.0, 12, 20       # one wave tile in metres, laid 12 across and 20 deep
mesh = bpy.data.meshes.new("water")
ob = bpy.data.objects.new("water", mesh)
scene.collection.objects.link(ob)
oc = ob.modifiers.new("ocean", "OCEAN")
oc.geometry_mode = "GENERATE"
oc.repeat_x, oc.repeat_y = REPEAT_X, REPEAT_Y
oc.spatial_size = int(SIZE)
oc.size = 1.0
oc.resolution = 14
oc.wave_scale = 0.32                          # a calm river / a quiet sea: low, rounded waves
oc.choppiness = 0.6
oc.wind_velocity = 6.0
oc.wave_scale_min = 0.3                       # (no fine ripples: at the cartoon's picture size they would only sparkle)
oc.wave_alignment = 0.35
oc.wave_direction = math.radians(20)
oc.random_seed = 7
# the generated sheet starts at the object's origin: put its middle under the camera's view
ob.location = (-SIZE * REPEAT_X / 2, 0.0, 0.0)

# a grey shade from the slope alone: how far the surface turns towards the viewer (who looks along +Y)
mat = bpy.data.materials.new("slope")
mat.use_nodes = True
nt = mat.node_tree
for n in list(nt.nodes):
    nt.nodes.remove(n)
geo = nt.nodes.new("ShaderNodeNewGeometry")
dot = nt.nodes.new("ShaderNodeVectorMath")
dot.operation = "DOT_PRODUCT"
dot.inputs[1].default_value = (0.0, -1.0, 0.0)
rng = nt.nodes.new("ShaderNodeMapRange")
rng.inputs[1].default_value, rng.inputs[2].default_value = -0.22, 0.22
rng.inputs[3].default_value, rng.inputs[4].default_value = 0.0, 1.0
emi = nt.nodes.new("ShaderNodeEmission")
outn = nt.nodes.new("ShaderNodeOutputMaterial")
nt.links.new(geo.outputs["Normal"], dot.inputs[0])
nt.links.new(dot.outputs["Value"], rng.inputs[0])
nt.links.new(rng.outputs[0], emi.inputs["Color"])
nt.links.new(emi.outputs[0], outn.inputs["Surface"])
mesh.materials.append(mat)

# smooth faces (the generated sheet is made of flat squares)
try:
    sm = ob.modifiers.new("smooth", "NODES")
    g = bpy.data.node_groups.new("smooth", "GeometryNodeTree")
    g.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    g.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    gi, go = g.nodes.new("NodeGroupInput"), g.nodes.new("NodeGroupOutput")
    ss = g.nodes.new("GeometryNodeSetShadeSmooth")
    g.links.new(gi.outputs[0], ss.inputs[0])
    g.links.new(ss.outputs[0], go.inputs[0])
    sm.node_group = g
except Exception as e:
    print("WATER: flat faces kept (%s)" % e, flush=True)

# ------------------------------------------------------------------------------------------------ the painter's eye
# level view, the horizon on the top edge: a point on the water z metres away lies F * CAM_H / z pixels under it
CAM_H = 6.0
F_PX = 4.0 * H                                # the bottom edge shows the water 4 x CAM_H = 24 m away
cam = bpy.data.cameras.new("cam")
cam.sensor_fit = "HORIZONTAL"
cam.sensor_width = 36.0
cam.lens = 36.0 * F_PX / W
cam.shift_y = -0.5 * H / W                    # the picture lies wholly under the horizon
cam.clip_start, cam.clip_end = 0.5, 2000.0
co = bpy.data.objects.new("cam", cam)
scene.collection.objects.link(co)
co.location = (0.0, 0.0, CAM_H)
co.rotation_euler = (math.radians(90), 0.0, 0.0)
scene.camera = co

for i in range(FRAMES):
    oc.time = i * 0.11                        # slow: 12 pictures a second -> a lazy swell
    scene.frame_set(i + 1)
    scene.render.filepath = os.path.join(OUT, "raw_%03d.png" % i)
    bpy.ops.render.render(write_still=True)
    print("Saved: '%s'" % scene.render.filepath, flush=True)
print("WATER: done", flush=True)

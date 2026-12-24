"""Build the exploded optical assembly. Run with Blender 4.5 in background mode.

blender -b -t 6 -P scripts/render_truthlens_lens.py -- frontend/assets/truthlens-lens.webp
"""
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector

args = sys.argv[sys.argv.index("--") + 1:]
draft = "--draft" in args
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.engine = "CYCLES"
scene.cycles.samples = 8 if draft else 56
scene.cycles.use_denoising = True
scene.cycles.max_bounces = 16
scene.cycles.transmission_bounces = 14
scene.cycles.glossy_bounces = 8
scene.render.resolution_x = scene.render.resolution_y = 740 if draft else 1800
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "PNG" if draft else "WEBP"
scene.render.image_settings.color_mode = "RGB"
scene.render.image_settings.quality = 95
scene.world = bpy.data.worlds.new("Black cyclorama")
scene.world.color = (0, 0, 0)
scene.view_settings.view_transform = "AgX"
scene.view_settings.look = "AgX - Medium High Contrast"


def material(name, color, roughness, transmission=0, metal=0, emission=0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    shader = mat.node_tree.nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = (*color, 1)
    shader.inputs["Roughness"].default_value = roughness
    shader.inputs["Transmission Weight"].default_value = transmission
    shader.inputs["Metallic"].default_value = metal
    shader.inputs["IOR"].default_value = 1.495
    if emission:
        shader.inputs["Emission Color"].default_value = (*color, 1)
        shader.inputs["Emission Strength"].default_value = emission
    return mat


glass = material("Optical crown", (.95, .985, 1), .024, 1)
smoke = material("Coated crystal", (.47, .69, .87), .038, 1)
edge = material("Polished silver", (.77, .85, .94), .118, 0, 1)
titanium = material("Black titanium", (.084, .097, .112), .22, 0, .96)
index = material("Index marks", (.65, .76, .89), .22, 0, .59, .42)
ice = material("Reflective coating", (.25, .61, 1), .09, .34, .61, .38)


def profile(name, points, mat):
    """Lathe an outer contour running counterclockwise from its bottom edge."""
    steps = 320 if draft else 640
    verts = []
    for radius, height in points:
        for i in range(steps):
            angle = math.tau * i / steps
            verts.append((radius * math.cos(angle), radius * math.sin(angle), height))
    faces = [
        (a * steps + j, a * steps + (j + 1) % steps,
         ((a + 1) % len(points)) * steps + (j + 1) % steps,
         ((a + 1) % len(points)) * steps + j)
        for a in range(len(points)) for j in range(steps)
    ]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    scene.collection.objects.link(obj)
    mesh.materials.append(mat)
    for polygon in mesh.polygons:
        polygon.use_smooth = True


def loop(radius, tube, z, mat):
    profile(mat.name, [
        (radius + tube * math.cos(t), z + tube * math.sin(t))
        for t in (math.tau * i / 24 for i in range(24))
    ], mat)


def ring(inner, outer, low, high, bevel, mat):
    contour = []
    for quarter, (x, y) in enumerate(((outer-bevel, high-bevel), (inner+bevel, high-bevel),
                                       (inner+bevel, low+bevel), (outer-bevel, low+bevel))):
        for i in range(9):
            t = (quarter + i / 8) * math.pi / 2
            contour.append((x + bevel * math.cos(t), y + bevel * math.sin(t)))
    profile(mat.name, contour, mat)


def optic(radius, z, depth, width, mat):
    arc = [(max(.00005, radius * i / 60), depth * (1 - (i / 60) ** 2)) for i in range(61)]
    profile("Aspheric lens",
            [(r, z - width / 2 - y) for r, y in arc]
            + [(radius + .012, z - width / 2 + .014), (radius + .012, z + width / 2 - .014)]
            + [(r, z + width / 2 + y) for r, y in reversed(arc)], mat)


# Front group, fine engraved scale and doublet.
optic(1.47, 1.51, .18, .102, glass)
loop(1.48, .011, 1.56, edge)
loop(1.48, .007, 1.483, ice)
loop(1.48, .008, 1.46, edge)
ring(1.34, 1.55, .61, .683, .013, titanium)
loop(1.546, .008, .68, edge)
loop(1.344, .009, .681, edge)
for i in range(240):
    angle = math.tau * i / 240
    length = .098 if i % 10 == 0 else .055 if i % 5 == 0 else .031
    r = 1.515 - length / 2
    bpy.ops.mesh.primitive_cube_add(size=1, location=(r * math.cos(angle), r * math.sin(angle), .684))
    tick = bpy.context.object
    tick.rotation_euler.z = angle
    tick.scale = (length, .012 if i % 5 == 0 else .006, .002)
    tick.data.materials.append(index)

ring(1.18, 1.38, .21, .31, .035, glass)
loop(1.371, .008, .295, edge)
loop(1.345, .014, .201, smoke)
optic(.91, .175, .11, .095, smoke)
ring(.59, 1.27, -.16, -.08, .015, titanium)
for r in (.608, .645, .692, 1.21, 1.25):
    loop(r, .008, -.076, edge)
optic(.71, -.329, .092, .065, glass)
ring(1.15, 1.5, -.81, -.65, .042, glass)
loop(1.495, .012, -.72, edge)
loop(1.48, .008, -.805, ice)
ring(1.2, 1.416, -1.052, -1.012, .008, edge)
optic(1.36, -1.59, .105, .09, smoke)
loop(1.367, .014, -1.56, edge)


def aim(obj, target=(0, 0, 0)):
    obj.rotation_euler = (Vector(target) - obj.location).to_track_quat("-Z", "Y").to_euler()


def softbox(name, position, energy, color, size, width, roll=0):
    lamp = bpy.data.lights.new(name, "AREA")
    lamp.shape = "RECTANGLE"
    lamp.energy = energy
    lamp.color = color
    lamp.size = size
    lamp.size_y = width
    obj = bpy.data.objects.new(name, lamp)
    scene.collection.objects.link(obj)
    obj.location = position
    aim(obj)
    obj.rotation_euler.rotate_axis("Z", math.radians(roll))


softbox("Silk", (-3.2, -3.1, 4.1), 530, (.86, .91, 1), 5.4, .58)
softbox("Narrow edge", (-3, -2, 4.5), 240, (.9, .98, 1), 4.1, .08)
softbox("Fresnel", (3.2, .4, 2.8), 460, (.47, .71, 1), 3.3, .35, 34)
softbox("Sky", (.2, 4, 2), 84, (.32, .6, 1), 6, .38, 21)
softbox("Strip", (3, 3, -2.8), 370, (.35, .59, 1), 5, .32, 21)
softbox("Table", (-2, -4, -2), 60, (.84, .89, 1), 5, .28)
softbox("Backlight", (-3.8, 4, -2.4), 110, (.4, .68, 1), 4, .1, -42)
softbox("Flare", (5, -1.5, -1.8), 52, (1, .54, .26), 2.2, .062, -30)
softbox("Horizon", (-1.2, 3.7, -1.9), 23, (.42, .59, .83), 3.6, .7, 12)
bpy.ops.object.camera_add(location=(2, -8, 4.48))
camera = scene.camera = bpy.context.object
camera.data.lens = 68
aim(camera)
camera.rotation_euler.rotate_axis("Z", math.radians(53))
scene.render.filepath = str(Path(args[0]).resolve())
bpy.ops.render.render(write_still=True)

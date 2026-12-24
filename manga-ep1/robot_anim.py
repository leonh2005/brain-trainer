#!/usr/bin/env python3
"""獨立 Blender 腳本：程序化建一個復古小機器人 + 6 秒動畫（144 帧 @ 24fps）。

與 keep-warm 完全獨立（不吃它的模組），只沿用「Cycles + Metal GPU」的渲染設定。
用法：
  /Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup -P robot_anim.py -- test 72
  /Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup -P robot_anim.py -- full
"""
import math
import os
import sys

import bpy

ARGV = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else ["test", "72"]
MODE = ARGV[0]                       # test | full
TEST_FRAME = int(ARGV[1]) if len(ARGV) > 1 else 72
OUT = "/tmp/robot_anim/frames"
os.makedirs(OUT, exist_ok=True)

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene


# ---------- 材質 ----------
def principled(name, color, metallic=0.9, rough=0.32, emit=None, emit_strength=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*color, 1)
    b.inputs["Metallic"].default_value = metallic
    b.inputs["Roughness"].default_value = rough
    if emit is not None:
        b.inputs["Emission Color"].default_value = (*emit, 1)
        b.inputs["Emission Strength"].default_value = emit_strength
    return m


M_BODY = principled("body_metal", (0.72, 0.68, 0.60), rough=0.28)
M_DARK = principled("dark_metal", (0.08, 0.09, 0.11), metallic=0.85, rough=0.4)
M_COPPER = principled("copper", (0.78, 0.42, 0.22), rough=0.22)
M_EYE = principled("eye_glow", (0.05, 0.05, 0.05), metallic=0.2, rough=0.15,
                   emit=(1.0, 0.55, 0.12), emit_strength=0.0)
M_ANT = principled("antenna_tip", (0.08, 0.02, 0.02), metallic=0.3, rough=0.2,
                   emit=(1.0, 0.12, 0.05), emit_strength=0.0)


# ---------- 建模工具 ----------
def box(name, sx, sy, sz, loc, mat, bevel=0.035):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc)
    ob = bpy.context.object
    ob.name = name
    ob.scale = (sx, sy, sz)
    bpy.ops.object.transform_apply(scale=True)
    if bevel > 0:
        m = ob.modifiers.new("bev", "BEVEL")
        m.width = bevel
        m.segments = 3
    ob.data.materials.append(mat)
    return ob


def cyl(name, r, depth, loc, mat, rot=(0, 0, 0), verts=32):
    bpy.ops.mesh.primitive_cylinder_add(radius=r, depth=depth, location=loc,
                                        rotation=rot, vertices=verts)
    ob = bpy.context.object
    ob.name = name
    ob.data.materials.append(mat)
    return ob


def ball(name, r, loc, mat):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=r, location=loc, segments=32, ring_count=16)
    ob = bpy.context.object
    ob.name = name
    ob.data.materials.append(mat)
    return ob


# ---------- 舞台 ----------
cyl("stage", 1.6, 0.08, (0, 0, -0.04), principled("stage_mat", (0.16, 0.15, 0.14), metallic=0.6, rough=0.5))
cyl("stage_ring", 1.62, 0.02, (0, 0, -0.005), M_COPPER, verts=64)

# ---------- 機器人 ----------
# 身體（含浮動動畫）
body = box("body", 0.62, 0.46, 0.55, (0, 0, 0.36), M_BODY)
belly = box("belly", 0.4, 0.05, 0.32, (0, -0.235, 0.34), M_DARK, bevel=0.02)

# 頭
head = box("head", 0.56, 0.48, 0.44, (0, 0, 0.92), M_BODY)
face = box("face", 0.42, 0.05, 0.3, (0, -0.235, 0.9), M_DARK, bevel=0.02)

# 眼睛（發光，全場景共用一個材質做亮度動畫）
eye_l = cyl("eye_l", 0.075, 0.03, (-0.11, -0.268, 0.94), M_EYE, rot=(math.radians(90), 0, 0))
eye_r = cyl("eye_r", 0.075, 0.03, (0.11, -0.268, 0.94), M_EYE, rot=(math.radians(90), 0, 0))

# 耳朵/側蓋
cyl("ear_l", 0.09, 0.06, (-0.3, 0, 0.92), M_COPPER, rot=(0, math.radians(90), 0))
cyl("ear_r", 0.09, 0.06, (0.3, 0, 0.92), M_COPPER, rot=(0, math.radians(90), 0))

# 天線
cyl("ant_stem", 0.012, 0.22, (0, 0, 1.24), M_DARK, verts=12)
ant_tip = ball("ant_tip", 0.045, (0, 0, 1.36), M_ANT)

# 手臂（右臂做揮手動畫，用空物件當支點）
bpy.ops.object.empty_add(location=(0.34, 0, 0.62))
arm_pivot = bpy.context.object
arm_pivot.name = "arm_pivot"
arm = cyl("arm_r", 0.06, 0.42, (0.34, 0, 0.4), M_BODY, verts=24)
hand = ball("hand_r", 0.085, (0.34, 0, 0.185), M_COPPER)

bpy.ops.object.empty_add(location=(-0.34, 0, 0.62))
arm_pivot_l = bpy.context.object
arm_pivot_l.name = "arm_pivot_l"
arm_l = cyl("arm_l", 0.06, 0.42, (-0.34, 0, 0.4), M_BODY, verts=24)
hand_l = ball("hand_l", 0.085, (-0.34, 0, 0.185), M_COPPER)

# 腳
cyl("foot_l", 0.1, 0.1, (-0.14, 0, 0.05), M_DARK, verts=24)
cyl("foot_r", 0.1, 0.1, (0.14, 0, 0.05), M_DARK, verts=24)

# 手臂以 pivot 為父
for ob in (arm, hand):
    ob.parent = arm_pivot
    ob.matrix_parent_inverse = arm_pivot.matrix_world.inverted()
for ob in (arm_l, hand_l):
    ob.parent = arm_pivot_l
    ob.matrix_parent_inverse = arm_pivot_l.matrix_world.inverted()

# ---------- 燈光 ----------
def area(name, loc, energy, color, size=2.5):
    bpy.ops.object.light_add(type="AREA", location=loc)
    ob = bpy.context.object
    ob.name = name
    ob.data.energy = energy
    ob.data.color = color
    ob.data.size = size
    ob.rotation_euler = (0, 0, 0)
    return ob


def look_at(ob, target=(0, 0, 0.6)):
    from mathutils import Vector
    direction = Vector(target) - ob.location
    ob.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


k = area("key", (-2.4, -2.8, 3.2), 700, (1.0, 0.93, 0.82), 3.0)
look_at(k)
fill = area("fill", (2.8, -1.6, 1.6), 200, (0.72, 0.82, 1.0), 2.5)
look_at(fill)
rim = area("rim", (0.6, 3.0, 2.4), 260, (1.0, 0.72, 0.45), 2.0)
look_at(rim)

# 世界背景（深灰藍）
world = bpy.data.worlds.new("w")
world.use_nodes = True
world.node_tree.nodes["Background"].inputs[0].default_value = (0.02, 0.025, 0.035, 1)
world.node_tree.nodes["Background"].inputs[1].default_value = 1.0
scene.world = world

# ---------- 相機 ----------
bpy.ops.object.camera_add(location=(0, -4.6, 1.55))
cam = bpy.context.object
cam.data.lens = 52
look_at(cam, (0, 0, 0.72))
scene.camera = cam

# ---------- 動畫（144 帧 = 6 秒） ----------
FPS = 24
END = 144
scene.render.fps = FPS
scene.frame_start = 1
scene.frame_end = END

# 身體上下浮動（正弦，貫穿全程）
base_z = body.location.z
for f in range(1, END + 1, 4):
    body.location.z = base_z + 0.018 * math.sin((f - 1) / END * math.pi * 6)
    body.keyframe_insert("location", index=2, frame=f)

# 頭：0-1s 靜止 → 1-2.5s 轉左 → 2.5-4s 轉右 → 4-6s 回正微傾
def key_head(rot_z, rot_x, frame):
    head.rotation_euler.z = rot_z
    head.rotation_euler.x = rot_x
    head.keyframe_insert("rotation_euler", index=0, frame=frame)
    head.keyframe_insert("rotation_euler", index=2, frame=frame)

key_head(0, 0, 1)
key_head(0, 0, 24)
key_head(math.radians(28), math.radians(-4), 54)
key_head(math.radians(28), math.radians(-4), 66)
key_head(math.radians(-24), math.radians(3), 96)
key_head(0, 0, 126)
key_head(0, 0, 144)

# 眼睛開機（亮度 0 → 8）＋中途脈動
def key_emit(frame, strength):
    M_EYE.node_tree.nodes["Principled BSDF"].inputs["Emission Strength"].default_value = strength
    M_EYE.node_tree.nodes["Principled BSDF"].inputs["Emission Strength"].keyframe_insert(
        "default_value", frame=frame)

key_emit(1, 0.0)
key_emit(16, 0.0)
key_emit(34, 4.5)
key_emit(52, 3.0)
key_emit(70, 5.0)
key_emit(96, 3.5)
key_emit(126, 4.5)
key_emit(144, 4.5)

# 天線紅燈閃爍
def key_ant(frame, strength):
    M_ANT.node_tree.nodes["Principled BSDF"].inputs["Emission Strength"].default_value = strength
    M_ANT.node_tree.nodes["Principled BSDF"].inputs["Emission Strength"].keyframe_insert(
        "default_value", frame=frame)

for f in range(1, END + 1, 12):
    key_ant(f, 12.0 if (f // 12) % 2 == 0 else 1.0)

# 右臂揮手：4-5.5s 舉起揮兩下
def key_arm(pivot, rot_y, frame):
    pivot.rotation_euler.y = rot_y
    pivot.keyframe_insert("rotation_euler", index=1, frame=frame)

key_arm(arm_pivot, 0, 1)
key_arm(arm_pivot, 0, 96)
key_arm(arm_pivot, math.radians(-115), 112)
key_arm(arm_pivot, math.radians(-95), 124)
key_arm(arm_pivot, math.radians(-115), 134)
key_arm(arm_pivot, math.radians(-60), 144)

# ---------- 渲染設定 ----------
prefs = bpy.context.preferences.addons["cycles"].preferences
prefs.compute_device_type = "METAL"
prefs.get_devices()
for d in prefs.devices:
    d.use = (d.type == "METAL")

scene.render.engine = "CYCLES"
scene.cycles.device = "GPU"
scene.cycles.samples = 48
scene.cycles.use_denoising = True
scene.cycles.denoiser = "OPENIMAGEDENOISE"
scene.render.resolution_x = 1280
scene.render.resolution_y = 720
scene.render.film_transparent = False
scene.render.image_settings.file_format = "PNG"
scene.render.filepath = OUT + "/f_"

if MODE == "test":
    scene.frame_set(TEST_FRAME)
    scene.render.filepath = "/tmp/robot_anim/test.png"
    bpy.ops.render.render(write_still=True)
    print("TEST_RENDERED", TEST_FRAME)
else:
    bpy.ops.render.render(animation=True)
    print("ANIM_DONE", END)

"""Runs INSIDE Blender (headless) to render full 3D character-story scenes:

    blender -b --factory-startup -noaudio -P blender_story.py -- spec.json

Supports multi-scene batch rendering in one Blender process (reusing cast rigs & environments),
articulated blocky 3D characters, UV-mapped Pillow face emotions & chest badges, procedural 3D
environments, props, and multi-shot camera cuts (wide / medium / tracking / closeup_face / low_angle).
"""
import json
import math
import os
import sys

import bpy
from mathutils import Vector

with open(sys.argv[sys.argv.index("--") + 1], encoding="utf-8") as _sf:
    spec = json.load(_sf)
FPS = int(spec.get("fps", 24))
RX, RY = int(spec["res"][0]), int(spec["res"][1])
PORT = RY > RX
REQ_ENGINE = str(spec.get("engine", "WORKBENCH")).upper()
SAMPLES = int(spec.get("samples", 6))
TRANSPARENT_BG = bool(spec.get("transparent_bg", False))


def lin(v):
    v = max(0.0, min(255.0, float(v))) / 255.0
    return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4


def rgba(c):
    return (lin(c[0]), lin(c[1]), lin(c[2]), 1.0)


def hex_rgba(h, fallback=(180, 180, 190)):
    s = str(h or "").strip().lstrip("#")
    if len(s) == 6:
        try:
            return rgba((int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)))
        except ValueError:
            pass
    return rgba(fallback)


bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.resolution_x = RX
scene.render.resolution_y = RY
scene.render.resolution_percentage = 100
scene.render.fps = FPS
scene.render.image_settings.file_format = "PNG"
scene.render.film_transparent = TRANSPARENT_BG
scene.render.image_settings.color_mode = "RGBA" if TRANSPARENT_BG else "RGB"


# ---------------------------------------------------------------- materials & textures
_MATS = {}
_IMAGES = {}


def make_mat(name, color_rgba, rough=0.55, metal=0.0, emit=0.0):
    if name in _MATS:
        return _MATS[name]
    m = bpy.data.materials.new(name)
    m.diffuse_color = color_rgba
    m.roughness = rough
    m.metallic = metal
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = color_rgba
        bsdf.inputs["Roughness"].default_value = rough
        bsdf.inputs["Metallic"].default_value = metal
        if emit > 0 and "Emission Color" in bsdf.inputs:
            bsdf.inputs["Emission Color"].default_value = color_rgba
            bsdf.inputs["Emission Strength"].default_value = emit
    _MATS[name] = m
    return m


def load_image(path):
    if not path or not os.path.exists(path):
        return None
    if path in _IMAGES:
        return _IMAGES[path]
    im = bpy.data.images.load(path)
    _IMAGES[path] = im
    return im


def make_tex_mat(name, img_path, fallback_rgba=(1, 1, 1, 1), emit=0.0):
    m = bpy.data.materials.new(name)
    m.diffuse_color = fallback_rgba
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    im = load_image(img_path)
    if bsdf and im:
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = im
        tex.extension = "CLIP"
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
        bsdf.inputs["Roughness"].default_value = 0.65
        if emit > 0 and "Emission Strength" in bsdf.inputs:
            nt.links.new(tex.outputs["Color"], bsdf.inputs["Emission Color"])
            bsdf.inputs["Emission Strength"].default_value = emit
    return m


def set_plane_uv(obj):
    """Ensure a plane mesh has full 0..1 UV coords."""
    me = obj.data
    if not me.uv_layers:
        me.uv_layers.new(name="UVMap")
    uv = me.uv_layers.active.data
    if len(uv) == 4:
        uv[0].uv = (0.0, 0.0)
        uv[1].uv = (1.0, 0.0)
        uv[2].uv = (1.0, 1.0)
        uv[3].uv = (0.0, 1.0)


# ---------------------------------------------------------------- primitives
def add_box(name, loc, size, mat, parent=None, bevel=0.03):
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=loc)
    o = bpy.context.active_object
    o.name = name
    o.scale = size
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if bevel > 0:
        b = o.modifiers.new("bevel", "BEVEL")
        b.width = bevel
        b.segments = 2
    o.data.materials.append(mat)
    if parent:
        o.parent = parent
    return o


def add_cyl(name, loc, radius, depth, mat, parent=None, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_cylinder_add(vertices=16, radius=radius, depth=depth, location=loc)
    o = bpy.context.active_object
    o.name = name
    o.rotation_euler = rot
    o.data.materials.append(mat)
    if parent:
        o.parent = parent
    return o


def add_sphere(name, loc, radius, mat, parent=None, scale=(1, 1, 1)):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=14, ring_count=10, radius=radius, location=loc)
    o = bpy.context.active_object
    o.name = name
    o.scale = scale
    o.data.materials.append(mat)
    if parent:
        o.parent = parent
    return o


def add_plane(name, loc, size_xy, rot_euler, mat, parent=None):
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=loc)
    o = bpy.context.active_object
    o.name = name
    o.scale = (size_xy[0], size_xy[1], 1.0)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    o.rotation_euler = rot_euler
    set_plane_uv(o)
    o.data.materials.append(mat)
    if parent:
        o.parent = parent
    return o


def add_empty(name, loc=(0, 0, 0), parent=None):
    e = bpy.data.objects.new(name, None)
    e.location = loc
    scene.collection.objects.link(e)
    if parent:
        e.parent = parent
    return e


def _pivot_box(name, parent, pivot_loc, offset_from_pivot, size, mat, bevel=0.025):
    """Create an Empty pivot at `pivot_loc` and a box offset from it so limb rotation hinges cleanly."""
    piv = add_empty(name + "_piv", pivot_loc, parent=parent)
    add_box(name, offset_from_pivot, size, mat, parent=piv, bevel=bevel)
    return piv


# ---------------------------------------------------------------- articulated 3D character rig
STONE_MAT = make_mat("stone_legs", rgba((140, 144, 150)), rough=0.92)


class CharacterRig:
    def __init__(self, cid, info):
        self.id = cid
        self.info = info
        sc = float(info.get("scale", 1.0))

        skin = hex_rgba(info.get("skin"), (255, 204, 153))
        hair = hex_rgba(info.get("hair"), (235, 110, 35))
        shirt = hex_rgba(info.get("shirt"), (45, 155, 185))
        pants = hex_rgba(info.get("pants"), (40, 85, 115))

        m_skin = make_mat(f"{cid}_skin", skin, rough=0.6)
        m_hair = make_mat(f"{cid}_hair", hair, rough=0.55)
        m_shirt = make_mat(f"{cid}_shirt", shirt, rough=0.6)
        self.m_pants = make_mat(f"{cid}_pants", pants, rough=0.65)

        self.root = add_empty(f"char_{cid}_root", (0, 0, 0))
        self.body = add_empty(f"char_{cid}_body", (0, 0, 1.0 * sc), parent=self.root)

        # Torso (centered at z=1.18*sc relative to root -> 0.18 above body pivot)
        self.torso = add_box(f"{cid}_torso", (0, 0, 0.22 * sc), (0.68 * sc, 0.36 * sc, 0.72 * sc), m_shirt, parent=self.body, bevel=0.03 * sc)

        # Chest badge plane (front -Y face of torso)
        self.badge_mats = {}
        for btxt, bpath in (spec.get("badge_textures") or {}).items():
            self.badge_mats[btxt] = make_tex_mat(f"{cid}_badge_{hash(btxt) & 0xFFFF}", bpath, emit=0.35)
        default_badge = next(iter(self.badge_mats.values()), make_mat(f"{cid}_badge_none", (0, 0, 0, 0)))
        self.badge = add_plane(
            f"{cid}_badge",
            (0, -0.188 * sc, 0.28 * sc),
            (0.48 * sc, 0.24 * sc),
            (math.radians(90), 0, 0),
            default_badge,
            parent=self.body,
        )
        self.badge.hide_render = True

        # Head + expressive face plane
        self.head_piv = add_empty(f"{cid}_head_piv", (0, 0, 0.62 * sc), parent=self.body)
        self.head = add_box(f"{cid}_head", (0, 0, 0.26 * sc), (0.50 * sc, 0.48 * sc, 0.48 * sc), m_skin, parent=self.head_piv, bevel=0.06 * sc)

        self.face_mats = {}
        for emo, fpath in (info.get("face_textures") or {}).items():
            self.face_mats[emo] = make_tex_mat(f"{cid}_face_{emo}", fpath, fallback_rgba=skin)
        default_face = self.face_mats.get("neutral") or next(iter(self.face_mats.values()), m_skin)
        self.face = add_plane(
            f"{cid}_face",
            (0, -0.244 * sc, 0.26 * sc),
            (0.44 * sc, 0.42 * sc),
            (math.radians(90), 0, 0),
            default_face,
            parent=self.head_piv,
        )

        # Hair + optional accessory
        add_box(f"{cid}_hair_top", (0, 0.02 * sc, 0.50 * sc), (0.54 * sc, 0.52 * sc, 0.16 * sc), m_hair, parent=self.head_piv, bevel=0.04 * sc)
        add_box(f"{cid}_hair_back", (0, 0.23 * sc, 0.28 * sc), (0.52 * sc, 0.10 * sc, 0.38 * sc), m_hair, parent=self.head_piv, bevel=0.03 * sc)
        acc = str(info.get("accessory") or "").lower()
        if "hat" in acc or "cap" in acc:
            m_acc = make_mat(f"{cid}_acc", hex_rgba("#2b5797"), rough=0.5)
            add_box(f"{cid}_hat", (0, -0.06 * sc, 0.58 * sc), (0.56 * sc, 0.62 * sc, 0.10 * sc), m_acc, parent=self.head_piv, bevel=0.02 * sc)
        elif "crown" in acc:
            m_acc = make_mat(f"{cid}_crown", rgba((240, 195, 50)), rough=0.3, metal=0.6)
            add_cyl(f"{cid}_crown", (0, 0, 0.60 * sc), 0.20 * sc, 0.16 * sc, m_acc, parent=self.head_piv)

        # Arms & Legs
        self.arm_L = _pivot_box(f"{cid}_armL", self.body, (-0.49 * sc, 0, 0.52 * sc), (0, 0, -0.32 * sc), (0.28 * sc, 0.28 * sc, 0.68 * sc), m_skin, bevel=0.03 * sc)
        self.arm_R = _pivot_box(f"{cid}_armR", self.body, (0.49 * sc, 0, 0.52 * sc), (0, 0, -0.32 * sc), (0.28 * sc, 0.28 * sc, 0.68 * sc), m_skin, bevel=0.03 * sc)
        self.leg_L = _pivot_box(f"{cid}_legL", self.body, (-0.17 * sc, 0, -0.14 * sc), (0, 0, -0.38 * sc), (0.31 * sc, 0.32 * sc, 0.76 * sc), self.m_pants, bevel=0.025 * sc)
        self.leg_R = _pivot_box(f"{cid}_legR", self.body, (0.17 * sc, 0, -0.14 * sc), (0, 0, -0.38 * sc), (0.31 * sc, 0.32 * sc, 0.76 * sc), self.m_pants, bevel=0.025 * sc)
        self.sc = sc
        self.all_objs = [self.root, self.body, self.torso, self.badge, self.head_piv, self.head, self.face, self.arm_L, self.arm_R, self.leg_L, self.leg_R]
        for p in (self.arm_L, self.arm_R, self.leg_L, self.leg_R, self.head_piv):
            self.all_objs.extend(p.children)

    def clear_anim(self):
        for o in self.all_objs:
            o.animation_data_clear()

    def set_visible(self, vis: bool):
        for o in self.all_objs:
            o.hide_render = not vis

    def apply_pose(self, frame, pos, yaw_deg, pose, emotion, badge_txt, phase, t_sec=0.0):
        sc = self.sc
        self.root.location = (pos[0], pos[1], 0.0)
        self.root.rotation_euler = (0.0, 0.0, math.radians(yaw_deg))

        # Face expression swap
        if emotion in self.face_mats:
            self.face.data.materials[0] = self.face_mats[emotion]
        # Chest badge swap
        if badge_txt and badge_txt in self.badge_mats:
            self.badge.hide_render = False
            self.badge.data.materials[0] = self.badge_mats[badge_txt]
        else:
            self.badge.hide_render = True

        # Reset limb mat unless stone_freeze
        leg_mat = STONE_MAT if pose == "stone_freeze" else self.m_pants
        for piv in (self.leg_L, self.leg_R):
            for ch in piv.children:
                if ch.type == "MESH":
                    ch.data.materials[0] = leg_mat

        bz = 1.0 * sc
        bx_rot = 0.0
        aL = aR = lL = lR = (0.0, 0.0, 0.0)
        h_rot = (0.0, 0.0, 0.0)

        if pose in ("walk", "run"):
            hz = 2.6 if pose == "run" else 1.4
            amp = 0.85 if pose == "run" else 0.50
            sw = math.sin(t_sec * math.pi * 2 * hz) * amp
            bz += abs(math.cos(t_sec * math.pi * 2 * hz)) * (0.14 if pose == "run" else 0.05) * sc
            bx_rot = 0.18 if pose == "run" else 0.05
            aL = (sw, 0, 0); aR = (-sw, 0, 0)
            lL = (-sw, 0, 0); lR = (sw, 0, 0)
            h_rot = (-bx_rot * 0.6, 0, 0)
        elif pose == "jump":
            arc = math.sin(min(1.0, phase * 1.4) * math.pi)
            bz += arc * 0.95 * sc
            aL = (math.radians(-145), 0, math.radians(-15))
            aR = (math.radians(-145), 0, math.radians(15))
            lL = (math.radians(25), 0, 0); lR = (math.radians(-20), 0, 0)
        elif pose == "sit":
            bz = 0.52 * sc
            lL = (math.radians(-85), 0, 0); lR = (math.radians(-85), 0, 0)
            aL = (math.radians(-15), 0, 0); aR = (math.radians(-15), 0, 0)
        elif pose == "fall":
            t = min(1.0, phase * 1.6)
            bx_rot = math.radians(-85 * t)
            bz = (1.0 - 0.72 * t) * sc
            aL = (math.radians(-70 * t), 0, 0); aR = (math.radians(-70 * t), 0, 0)
        elif pose == "handstand":
            bx_rot = math.radians(180)
            sw = math.sin(t_sec * math.pi * 3.0) * 0.35
            bz = 1.45 * sc + abs(math.cos(t_sec * math.pi * 3.0)) * 0.06 * sc
            aL = (math.radians(-170) + sw, 0, 0)
            aR = (math.radians(-170) - sw, 0, 0)
        elif pose == "wave":
            wv = math.sin(t_sec * math.pi * 4.5) * 0.45
            aR = (math.radians(-145), 0, math.radians(25) + wv)
            h_rot = (0, math.radians(6 * math.sin(t_sec * math.pi * 3.0)), 0)
        elif pose == "point":
            aR = (math.radians(-85), 0, math.radians(8))
            h_rot = (math.radians(-6), 0, 0)
        elif pose == "idle_talk":
            bob = math.sin(t_sec * math.pi * 2.5) * 0.03 * sc
            bz += bob
            aL = (math.radians(-12 + 10 * math.sin(t_sec * math.pi * 2.5)), 0, 0)
            aR = (math.radians(-18 - 12 * math.sin(t_sec * math.pi * 2.5)), 0, 0)
            h_rot = (math.radians(4 * math.sin(t_sec * math.pi * 2.0)), 0, 0)

        self.body.location = (0, 0, bz)
        self.body.rotation_euler = (bx_rot, 0, 0)
        self.arm_L.rotation_euler = aL
        self.arm_R.rotation_euler = aR
        self.leg_L.rotation_euler = lL
        self.leg_R.rotation_euler = lR
        self.head_piv.rotation_euler = h_rot

        for obj in (self.root, self.body, self.arm_L, self.arm_R, self.leg_L, self.leg_R, self.head_piv):
            obj.keyframe_insert("location", frame=frame)
            obj.keyframe_insert("rotation_euler", frame=frame)
        self.badge.keyframe_insert("hide_render", frame=frame)


# ---------------------------------------------------------------- 3D environments & props
_ENV_ROOTS = {}
_PROP_OBJS = []


def clear_props():
    global _PROP_OBJS
    for o in _PROP_OBJS:
        me = o.data if o.type == "MESH" else None
        bpy.data.objects.remove(o, do_unlink=True)
        if me and me.users == 0:
            bpy.data.meshes.remove(me)
    _PROP_OBJS = []


def _make_tree(parent, loc, scale=1.0, pine=False):
    m_trunk = make_mat("tree_trunk", rgba((110, 72, 42)), rough=0.85)
    m_leaf = make_mat("tree_leaf", rgba((56, 138, 62)), rough=0.75)
    add_cyl("trunk", (loc[0], loc[1], 0.9 * scale), 0.18 * scale, 1.8 * scale, m_trunk, parent=parent)
    if pine:
        bpy.ops.mesh.primitive_cone_add(vertices=10, radius1=1.1 * scale, depth=2.6 * scale, location=(loc[0], loc[1], 2.5 * scale))
        c = bpy.context.active_object
        c.data.materials.append(m_leaf)
        c.parent = parent
    else:
        add_sphere("canopy", (loc[0], loc[1], 2.2 * scale), 0.95 * scale, m_leaf, parent=parent, scale=(1.1, 1.1, 0.9))


def _make_house(parent, loc, wall_hex="#d8c3a5", roof_hex="#a84332", rot_z=0.0):
    piv = add_empty("house", loc, parent=parent)
    piv.rotation_euler = (0, 0, rot_z)
    mw = make_mat(f"hw_{wall_hex}", hex_rgba(wall_hex), rough=0.8)
    mr = make_mat(f"hr_{roof_hex}", hex_rgba(roof_hex), rough=0.7)
    mwin = make_mat("h_win", rgba((175, 220, 250)), rough=0.25)
    add_box("wall", (0, 0, 1.7), (4.2, 3.6, 3.4), mw, parent=piv, bevel=0.04)
    add_box("roof", (0, 0, 3.65), (4.6, 4.0, 0.55), mr, parent=piv, bevel=0.05)
    add_box("win1", (-1.1, -1.82, 2.0), (0.85, 0.08, 0.85), mwin, parent=piv, bevel=0.01)
    add_box("win2", (1.1, -1.82, 2.0), (0.85, 0.08, 0.85), mwin, parent=piv, bevel=0.01)


def build_env(name):
    if name in _ENV_ROOTS:
        return _ENV_ROOTS[name]
    root = add_empty(f"env_{name}")

    if name == "park_hill":
        m_grass = make_mat("grass", rgba((78, 152, 64)), rough=0.9)
        m_path = make_mat("dirt", rgba((172, 146, 110)), rough=0.95)
        m_water = make_mat("water", rgba((55, 145, 220)), rough=0.15)
        m_rock = make_mat("rock", rgba((120, 125, 132)), rough=0.85)
        add_box("ground", (0, 2, -0.25), (44, 44, 0.5), m_grass, parent=root, bevel=0)
        add_box("path", (0, 1, 0.02), (3.2, 28, 0.05), m_path, parent=root, bevel=0)
        add_box("river", (0, 14, 0.04), (44, 5.5, 0.08), m_water, parent=root, bevel=0)
        add_box("rock1", (-3.8, 5.5, 0.3), (1.4, 1.2, 0.7), m_rock, parent=root, bevel=0.12)
        for tx, ty, sc in [(-5.5, 4, 1.1), (5.5, 6, 1.25), (-7.0, 10, 1.3), (6.5, 11, 1.15), (-3.0, 18, 1.4), (4.5, 18, 1.35)]:
            _make_tree(root, (tx, ty, 0), sc, pine=True)
    elif name == "indoor_room":
        m_floor = make_mat("wood_floor", rgba((148, 102, 66)), rough=0.6)
        m_rug = make_mat("rug", rgba((178, 52, 48)), rough=0.9)
        m_wall = make_mat("wall_blue", rgba((72, 112, 168)), rough=0.85)
        m_wood = make_mat("furniture", rgba((105, 66, 38)), rough=0.65)
        add_box("floor", (0, 0, -0.15), (14, 14, 0.3), m_floor, parent=root, bevel=0)
        add_box("rug", (0, 0, 0.02), (5.5, 4.5, 0.04), m_rug, parent=root, bevel=0.01)
        add_box("wall_back", (0, 5.2, 2.5), (14, 0.3, 5.0), m_wall, parent=root, bevel=0)
        add_box("wall_left", (-5.5, 0, 2.5), (0.3, 14, 5.0), m_wall, parent=root, bevel=0)
        add_box("table", (3.0, 3.2, 0.45), (1.8, 1.2, 0.9), m_wood, parent=root, bevel=0.03)
    elif name == "temple_courtyard":
        m_stone = make_mat("temple_stone", rgba((176, 152, 120)), rough=0.82)
        m_pillar = make_mat("pillar", rgba((196, 134, 72)), rough=0.65)
        m_gold = make_mat("temple_gold", rgba((235, 188, 65)), rough=0.35, metal=0.5)
        add_box("floor", (0, 2, -0.25), (36, 36, 0.5), m_stone, parent=root, bevel=0)
        add_box("shrine", (0, 7.5, 1.5), (5.0, 3.0, 3.0), m_pillar, parent=root, bevel=0.05)
        add_box("shrine_top", (0, 7.5, 3.4), (3.4, 2.2, 1.1), m_gold, parent=root, bevel=0.06)
        for px in (-3.6, 3.6):
            add_cyl("pil", (px, 4.5, 1.6), 0.32, 3.2, m_pillar, parent=root)
    elif name == "tech_lab":
        m_dark = make_mat("lab_floor", rgba((24, 30, 44)), rough=0.45, metal=0.2)
        m_cyan = make_mat("lab_glow", rgba((55, 200, 240)), rough=0.2, emit=0.8)
        add_box("floor", (0, 2, -0.25), (36, 36, 0.5), m_dark, parent=root, bevel=0)
        for gx in (-4, -2, 0, 2, 4):
            add_box("line", (gx, 4, 0.01), (0.06, 22, 0.02), m_cyan, parent=root, bevel=0)
        add_box("stage", (0, 6.5, 0.35), (6.5, 3.0, 0.7), m_dark, parent=root, bevel=0.04)
        add_box("pillarL", (-4.2, 6.0, 2.0), (0.5, 0.5, 4.0), m_cyan, parent=root, bevel=0.02)
        add_box("pillarR", (4.2, 6.0, 2.0), (0.5, 0.5, 4.0), m_cyan, parent=root, bevel=0.02)
    elif name == "arena":
        m_court = make_mat("arena_floor", rgba((44, 54, 80)), rough=0.6)
        m_gold = make_mat("arena_gold", rgba((248, 200, 62)), rough=0.35, emit=0.3)
        m_tier = make_mat("arena_tier", rgba((62, 72, 102)), rough=0.8)
        add_box("floor", (0, 2, -0.25), (38, 38, 0.5), m_court, parent=root, bevel=0)
        add_box("ring", (0, 2.5, 0.02), (9.0, 6.0, 0.04), m_gold, parent=root, bevel=0)
        add_box("stands", (0, 9.5, 1.8), (22, 4.0, 3.6), m_tier, parent=root, bevel=0.05)
    elif name == "schoolyard":
        m_yard = make_mat("yard_pave", rgba((176, 172, 164)), rough=0.88)
        m_brick = make_mat("school_brick", rgba((184, 86, 68)), rough=0.8)
        m_roof = make_mat("school_roof", rgba((60, 72, 92)), rough=0.7)
        add_box("yard", (0, 2, -0.25), (42, 42, 0.5), m_yard, parent=root, bevel=0)
        add_box("building", (0, 9.0, 2.2), (14, 4.0, 4.4), m_brick, parent=root, bevel=0.05)
        add_box("clocktower", (0, 8.6, 5.2), (2.8, 2.6, 2.2), m_brick, parent=root, bevel=0.04)
        add_box("spire", (0, 8.6, 6.6), (3.2, 3.0, 0.7), m_roof, parent=root, bevel=0.04)
        _make_tree(root, (-6.8, 5.5, 0), 1.2)
        _make_tree(root, (6.8, 5.5, 0), 1.2)
    else:  # suburban_street / schoolyard
        m_road = make_mat("road", rgba((72, 76, 84)), rough=0.9)
        m_line = make_mat("road_line", rgba((240, 200, 60)), rough=0.6)
        m_walk = make_mat("sidewalk", rgba((190, 186, 178)), rough=0.88)
        m_lawn = make_mat("lawn", rgba((76, 148, 62)), rough=0.9)
        add_box("lawn", (0, 2, -0.25), (46, 46, 0.5), m_lawn, parent=root, bevel=0)
        add_box("road", (0, -0.5, 0.01), (46, 5.2, 0.04), m_road, parent=root, bevel=0)
        add_box("sidewalk", (0, 3.2, 0.03), (46, 2.4, 0.08), m_walk, parent=root, bevel=0)
        for dx in range(-12, 16, 4):
            add_box("dash", (dx, -0.5, 0.035), (1.8, 0.16, 0.02), m_line, parent=root, bevel=0)
        _make_house(root, (-6.0, 7.5, 0), "#e3d2b4", "#a84332")
        _make_house(root, (5.5, 8.2, 0), "#c6d8e8", "#3d5a80")
        _make_tree(root, (-1.0, 6.2, 0), 1.15)
        _make_tree(root, (10.5, 6.5, 0), 1.25)

    _ENV_ROOTS[name] = root
    return root


def show_env(active_name):
    build_env(active_name)
    for ename, root in _ENV_ROOTS.items():
        vis = ename == active_name
        for o in [root] + list(root.children_recursive):
            o.hide_render = not vis


def spawn_props(props_list, n_frames=1):
    clear_props()
    for idx, pr in enumerate(props_list or []):
        kind = str(pr.get("kind") or "crate").lower()
        pos = pr.get("pos") or [1.5, 1.5]
        pto = pr.get("to") or pos
        x, y = float(pos[0]), float(pos[1])
        tx, ty = float(pto[0]), float(pto[1])
        piv = add_empty(f"prop_piv_{idx}", (x, y, 0.0))
        _PROP_OBJS.append(piv)
        if kind in ("cart", "wheelbarrow", "stroller"):
            m_cart = make_mat("prop_cart", rgba((215, 92, 42)), rough=0.55)
            m_wheel = make_mat("prop_wheel", rgba((40, 42, 46)), rough=0.8)
            o = add_box(f"prop_{idx}", (0, 0, 0.55), (1.0, 0.75, 0.55), m_cart, parent=piv, bevel=0.04)
            w = add_cyl(f"prop_{idx}_w1", (-0.35, -0.4, 0.22), 0.22, 0.1, m_wheel, parent=piv, rot=(math.radians(90), 0, 0))
            _PROP_OBJS.extend([o, w])
        elif kind == "sign":
            m_post = make_mat("sign_post", rgba((150, 154, 160)), rough=0.5, metal=0.4)
            m_red = make_mat("sign_red", rgba((210, 45, 45)), rough=0.4)
            p = add_cyl(f"prop_{idx}_post", (0, 0, 1.0), 0.06, 2.0, m_post, parent=piv)
            b = add_box(f"prop_{idx}_board", (0, 0, 1.85), (1.2, 0.1, 0.85), m_red, parent=piv, bevel=0.02)
            _PROP_OBJS.extend([p, b])
        elif kind == "car":
            m_car = make_mat("prop_car", rgba((225, 228, 235)), rough=0.3, metal=0.3)
            c = add_box(f"prop_{idx}_car", (0, 0, 0.55), (2.4, 1.2, 0.75), m_car, parent=piv, bevel=0.08)
            _PROP_OBJS.append(c)
        else:
            m_box = make_mat("prop_crate", rgba((168, 122, 72)), rough=0.75)
            c = add_box(f"prop_{idx}_crate", (0, 0, 0.45), (0.85, 0.85, 0.85), m_box, parent=piv, bevel=0.04)
            _PROP_OBJS.append(c)
        if abs(tx - x) > 0.05 or abs(ty - y) > 0.05:
            piv.location = (x, y, 0.0)
            piv.keyframe_insert("location", frame=1)
            piv.location = (tx, ty, 0.0)
            piv.keyframe_insert("location", frame=max(2, n_frames))


# ---------------------------------------------------------------- world & lighting
def setup_lighting(mood="daylight"):
    w = scene.world or bpy.data.worlds.new("world")
    w.use_nodes = True
    bg = w.node_tree.nodes["Background"]
    if mood == "night":
        col = rgba((18, 24, 52))
        strength, sun_e = 0.85, 1.8
    elif mood == "sunset":
        col = rgba((235, 145, 95))
        strength, sun_e = 1.15, 2.8
    else:
        col = rgba((92, 165, 238))
        strength, sun_e = 1.2, 3.2
    bg.inputs[0].default_value = col
    bg.inputs[1].default_value = strength
    w.color = col[:3]
    scene.world = w

    if "sun" not in bpy.data.objects:
        sun = bpy.data.lights.new("sun", "SUN")
        sun.energy = sun_e
        sun.angle = math.radians(6)
        so = bpy.data.objects.new("sun", sun)
        so.rotation_euler = (math.radians(38), math.radians(12), math.radians(28))
        scene.collection.objects.link(so)
    else:
        bpy.data.objects["sun"].data.energy = sun_e


def setup_camera():
    cd = bpy.data.cameras.new("cam")
    cd.lens = 36
    cd.sensor_fit = "VERTICAL" if PORT else "HORIZONTAL"
    cam = bpy.data.objects.new("cam", cd)
    scene.collection.objects.link(cam)
    scene.camera = cam
    tgt = add_empty("cam_target", (0, 0, 1.1))
    con = cam.constraints.new("TRACK_TO")
    con.target = tgt
    con.track_axis = "TRACK_NEGATIVE_Z"
    con.up_axis = "UP_Y"
    return cam, tgt


def configure_renderer(engine_mode):
    if engine_mode == "WORKBENCH":
        scene.render.engine = "BLENDER_WORKBENCH"
        scene.display.shading.light = "STUDIO"
        scene.display.shading.color_type = "TEXTURE"
        scene.display.shading.show_shadows = True
        scene.display.shading.shadow_intensity = 0.45
        scene.display.shading.show_specular_highlight = True
        if not TRANSPARENT_BG:
            scene.display.shading.background_type = "WORLD"
    else:
        scene.render.engine = "CYCLES"
        scene.cycles.device = "CPU"
        scene.cycles.samples = SAMPLES
        scene.cycles.use_adaptive_sampling = True
        scene.cycles.max_bounces = 2
        scene.cycles.diffuse_bounces = 1
        scene.cycles.glossy_bounces = 1


# ---------------------------------------------------------------- build cast & render all scenes
rigs = {}
for cid, cinfo in (spec.get("cast") or {}).items():
    rigs[cid] = CharacterRig(cid, cinfo)

cam, cam_tgt = setup_camera()
configure_renderer(REQ_ENGINE)


def _cam_offsets(cam_type, t_prog):
    """Return (cam_offset_vec, target_z) relative to focus character."""
    if cam_type == "closeup_face":
        return Vector((0.25 * (t_prog - 0.5), -2.35 + 0.35 * t_prog, 1.55)), 1.52
    if cam_type == "low_angle":
        return Vector((0.6 - 0.8 * t_prog, -3.4 + 0.5 * t_prog, 0.55)), 1.25
    if cam_type == "tracking":
        return Vector((-1.6 + 1.4 * t_prog, -3.8, 1.75)), 1.15
    if cam_type == "wide":
        return Vector((-0.8 + 1.6 * t_prog, -7.2 + 0.6 * t_prog, 2.85)), 1.1
    # medium
    return Vector((0.35 - 0.7 * t_prog, -4.1 + 0.35 * t_prog, 1.65)), 1.25


def _lerp_pos(a, b, p):
    p = max(0.0, min(1.0, p))
    ease = 3 * p * p - 2 * p * p * p
    return (a[0] + (b[0] - a[0]) * ease, a[1] + (b[1] - a[1]) * ease)


def render_one_scene(sc):
    n_frames = max(1, int(sc["frames"]))
    out_dir = sc["out_dir"]
    os.makedirs(out_dir, exist_ok=True)
    scene.frame_start = 1
    scene.frame_end = n_frames

    if not TRANSPARENT_BG:
        show_env(sc.get("env") or "suburban_street")
    setup_lighting(sc.get("mood") or "daylight")
    spawn_props(sc.get("props") or [], n_frames)

    cam.animation_data_clear()
    cam_tgt.animation_data_clear()
    for rig in rigs.values():
        rig.clear_anim()
        rig.set_visible(False)

    shots = sc.get("shots") or []
    active_ids = {c["id"] for sh in shots for c in (sh.get("chars") or []) if c.get("id") in rigs}
    for cid in active_ids:
        rigs[cid].set_visible(True)

    # Sample keyframes densely enough (every 2-3 frames) so pose cycles + cuts stay crisp
    for sh in shots:
        f0 = max(1, int(sh.get("start_f", 1)))
        f1 = min(n_frames, max(f0, int(sh.get("end_f", n_frames))))
        cam_type = str(sh.get("cam") or "medium")
        focus_id = sh.get("focus_char")
        chars = sh.get("chars") or []

        span = max(1, f1 - f0)
        step = 2 if span >= 6 else 1
        frames = list(range(f0, f1 + 1, step))
        if frames[-1] != f1:
            frames.append(f1)

        for fr in frames:
            tp = (fr - f0) / span
            focus_pos = (0.0, 0.0)
            for ch in chars:
                cid = ch.get("id")
                if cid not in rigs:
                    continue
                p0 = ch.get("pos") or [0.0, 0.0]
                p1 = ch.get("to") or p0
                cur = _lerp_pos(p0, p1, tp)
                yaw = float(ch.get("yaw", 0.0))
                if math.hypot(p1[0] - p0[0], p1[1] - p0[1]) > 0.25 and "yaw" not in ch:
                    yaw = math.degrees(math.atan2(p1[0] - p0[0], -(p1[1] - p0[1])))
                rigs[cid].apply_pose(
                    fr, cur, yaw, str(ch.get("pose") or "idle_talk"),
                    str(ch.get("emotion") or "neutral"), str(ch.get("badge") or ""), tp, t_sec=(fr - 1) / FPS
                )
                if cid == focus_id or (not focus_id and chars[0].get("id") == cid):
                    focus_pos = cur

            off, tz = _cam_offsets(cam_type, tp)
            cam_tgt.location = (focus_pos[0], focus_pos[1], tz)
            cam.location = (focus_pos[0] + off.x, focus_pos[1] + off.y, off.z)
            cam_tgt.keyframe_insert("location", frame=fr)
            cam.keyframe_insert("location", frame=fr)

        # Crisp cut interpolation at shot boundary
        if f0 > 1:
            cut_objs = [cam, cam_tgt] + [rigs[ch.get("id")].root for ch in chars if ch.get("id") in rigs]
            for o in cut_objs:
                try:
                    for fc in o.animation_data.action.fcurves:
                        for kp in fc.keyframe_points:
                            if int(round(kp.co[0])) == f0 - 1 or int(round(kp.co[0])) == f0:
                                kp.interpolation = "CONSTANT" if int(round(kp.co[0])) < f0 else "LINEAR"
                except Exception:  # noqa: BLE001
                    pass

    scene.render.filepath = os.path.join(out_dir, "f_")
    bpy.ops.render.render(animation=True)


for sc in spec.get("scenes", []):
    render_one_scene(sc)

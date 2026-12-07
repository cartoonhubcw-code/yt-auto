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
from mathutils import Matrix, Vector

with open(sys.argv[sys.argv.index("--") + 1], encoding="utf-8") as _sf:
    spec = json.load(_sf)
FPS = int(spec.get("fps", 24))
RX, RY = int(spec["res"][0]), int(spec["res"][1])
PORT = RY > RX
REQ_ENGINE = str(spec.get("engine", "WORKBENCH")).upper()
SAMPLES = int(spec.get("samples", 6))
TRANSPARENT_BG = bool(spec.get("transparent_bg", False))
ASSETS_DIR = spec.get("assets_dir") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets_glb")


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
        rstyle = str(info.get("rig_style") or "stylized").lower()
        btype = str(info.get("body_type") or "standard").lower()
        hstyle = str(info.get("hair_style") or "short").lower()
        acc = str(info.get("accessory") or "none").lower()

        is_voxel = (rstyle == "blocky_voxel")
        tw = 0.88 if btype == "plump" else (0.52 if btype == "thin" else (0.80 if btype == "heroic" else 0.68))
        td = 0.54 if btype == "plump" else (0.30 if btype == "thin" else 0.36)
        arm_w = 0.30 if btype in ("plump", "heroic") else (0.21 if btype == "thin" else 0.27)
        leg_h = 0.84 if btype == "thin" else 0.76
        head_sc = 1.14 if btype == "kid" else 1.0
        b_rad = 0.03 * sc if is_voxel else 0.08 * sc

        skin = hex_rgba(info.get("skin"), (255, 204, 153))
        hair = hex_rgba(info.get("hair"), (55, 38, 28))
        shirt = hex_rgba(info.get("shirt"), (45, 155, 185))
        pants = hex_rgba(info.get("pants"), (40, 85, 115))

        m_skin = make_mat(f"{cid}_skin", skin, rough=0.6)
        m_hair = make_mat(f"{cid}_hair", hair, rough=0.55)
        m_shirt = make_mat(f"{cid}_shirt", shirt, rough=0.6)
        self.m_pants = make_mat(f"{cid}_pants", pants, rough=0.65)

        self.root = add_empty(f"char_{cid}_root", (0, 0, 0))
        self.body = add_empty(f"char_{cid}_body", (0, 0, 1.0 * sc), parent=self.root)

        m_collar = make_mat(f"{cid}_collar", (max(0.0, shirt[0] * 0.65), max(0.0, shirt[1] * 0.65), max(0.0, shirt[2] * 0.65), 1.0), rough=0.65)
        m_shoe = make_mat(f"{cid}_shoe", rgba((34, 36, 42)), rough=0.75)

        # Torso adapted by body_type & rig_style + optional belly / cape
        self.torso = add_box(f"{cid}_torso", (0, 0, 0.22 * sc), (tw * sc, td * sc, 0.72 * sc), m_shirt, parent=self.body, bevel=b_rad)
        if btype == "plump" and not is_voxel:
            add_sphere(f"{cid}_belly", (0, -0.06 * sc, 0.14 * sc), 0.36 * sc, m_shirt, parent=self.body, scale=(1.15, 0.95, 1.05))
        add_box(f"{cid}_collar", (0, 0, 0.56 * sc), ((tw + 0.04) * sc, (td + 0.04) * sc, 0.12 * sc), m_collar, parent=self.body, bevel=0.025 * sc)
        if "cape" in acc:
            m_cape = make_mat(f"{cid}_cape", rgba((198, 42, 42)), rough=0.7)
            add_box(f"{cid}_cape", (0, (td * 0.55 + 0.04) * sc, 0.05 * sc), (tw * 0.95 * sc, 0.06 * sc, 1.05 * sc), m_cape, parent=self.body, bevel=0.015 * sc)

        # Chest badge planes (keyframed per value so switches work cleanly inside render(animation=True))
        self.badge_planes = {}
        for btxt, bpath in (spec.get("badge_textures") or {}).items():
            mat = make_tex_mat(f"{cid}_badge_{hash(btxt) & 0xFFFF}", bpath, emit=0.35)
            pl = add_plane(
                f"{cid}_badge_{hash(btxt) & 0xFFFF}",
                (0, -0.188 * sc, 0.28 * sc),
                (0.44 * sc, 0.22 * sc),
                (math.radians(90), 0, 0),
                mat,
                parent=self.body,
            )
            pl.hide_render = True
            self.badge_planes[btxt] = pl

        # Handwritten note cards held by character during hold_note beats
        self.note_planes = {}
        for nkey, npath in (spec.get("note_textures") or {}).items():
            mat = make_tex_mat(f"{cid}_note_{nkey}", npath, emit=0.25)
            pl = add_plane(
                f"{cid}_note_{nkey}",
                (0, -0.44 * sc, 0.45 * sc),
                (0.62 * sc, 0.46 * sc),
                (math.radians(65), 0, 0),
                mat,
                parent=self.body,
            )
            pl.hide_render = True
            self.note_planes[nkey] = pl

        # Seamless neck + head (smooth cartoon silhouette vs blocky voxel) + face planes
        self.head_piv = add_empty(f"{cid}_head_piv", (0, 0, 0.60 * sc), parent=self.body)
        add_cyl(f"{cid}_neck", (0, 0, 0.04 * sc), 0.14 * sc, 0.18 * sc, m_skin, parent=self.head_piv)
        hs = sc * head_sc
        head_bev = 0.04 * hs if is_voxel else 0.16 * hs
        self.head = add_box(f"{cid}_head", (0, 0, 0.27 * hs), (0.50 * hs, 0.48 * hs, 0.48 * hs), m_skin, parent=self.head_piv, bevel=head_bev)

        self.face_planes = {}
        ftex = info.get("face_textures") or {}
        if not ftex:
            pl = add_plane(f"{cid}_face_base", (0, -0.244 * hs, 0.27 * hs), (0.44 * hs, 0.42 * hs), (math.radians(90), 0, 0), m_skin, parent=self.head_piv)
            self.face_planes["neutral"] = pl
        else:
            for emo, fpath in ftex.items():
                mat = make_tex_mat(f"{cid}_face_{emo}", fpath, fallback_rgba=skin)
                pl = add_plane(
                    f"{cid}_face_{emo}",
                    (0, -0.244 * hs, 0.27 * hs),
                    (0.44 * hs, 0.42 * hs),
                    (math.radians(90), 0, 0),
                    mat,
                    parent=self.head_piv,
                )
                pl.hide_render = (emo != "neutral")
                self.face_planes[emo] = pl

        # Hair styles + accessories
        if hstyle == "bald":
            add_box(f"{cid}_tuftL", (-0.25 * hs, 0.04 * hs, 0.34 * hs), (0.06 * hs, 0.14 * hs, 0.12 * hs), m_hair, parent=self.head_piv, bevel=0.02 * hs)
            add_box(f"{cid}_tuftR", (0.25 * hs, 0.04 * hs, 0.34 * hs), (0.06 * hs, 0.14 * hs, 0.12 * hs), m_hair, parent=self.head_piv, bevel=0.02 * hs)
        elif hstyle == "spiky":
            add_box(f"{cid}_hair_top", (0, 0.02 * hs, 0.51 * hs), (0.54 * hs, 0.52 * hs, 0.16 * hs), m_hair, parent=self.head_piv, bevel=0.04 * hs)
            for sx in (-0.15, 0.0, 0.15):
                add_box(f"{cid}_spk_{int(sx*10)}", (sx * hs, 0.0, 0.62 * hs), (0.14 * hs, 0.16 * hs, 0.18 * hs), m_hair, parent=self.head_piv, bevel=0.03 * hs)
        elif hstyle == "long":
            add_box(f"{cid}_hair_top", (0, 0.02 * hs, 0.51 * hs), (0.55 * hs, 0.54 * hs, 0.16 * hs), m_hair, parent=self.head_piv, bevel=0.06 * hs)
            add_box(f"{cid}_hair_back", (0, 0.23 * hs, 0.14 * hs), (0.54 * hs, 0.14 * hs, 0.68 * hs), m_hair, parent=self.head_piv, bevel=0.04 * hs)
        elif hstyle == "bun":
            add_box(f"{cid}_hair_top", (0, 0.02 * hs, 0.51 * hs), (0.54 * hs, 0.52 * hs, 0.16 * hs), m_hair, parent=self.head_piv, bevel=0.06 * hs)
            add_sphere(f"{cid}_bun", (0, 0.24 * hs, 0.52 * hs), 0.16 * hs, m_hair, parent=self.head_piv)
        else:
            add_box(f"{cid}_hair_top", (0, 0.02 * hs, 0.51 * hs), (0.54 * hs, 0.52 * hs, 0.16 * hs), m_hair, parent=self.head_piv, bevel=0.05 * hs)
            add_box(f"{cid}_hair_back", (0, 0.23 * hs, 0.29 * hs), (0.52 * hs, 0.10 * hs, 0.38 * hs), m_hair, parent=self.head_piv, bevel=0.03 * hs)

        if "hat" in acc or "cap" in acc:
            m_acc = make_mat(f"{cid}_acc", hex_rgba("#2b5797"), rough=0.5)
            add_box(f"{cid}_hat", (0, -0.06 * hs, 0.59 * hs), (0.56 * hs, 0.62 * hs, 0.10 * hs), m_acc, parent=self.head_piv, bevel=0.02 * hs)
        elif "crown" in acc:
            m_acc = make_mat(f"{cid}_crown", rgba((240, 195, 50)), rough=0.3, metal=0.6)
            add_cyl(f"{cid}_crown", (0, 0, 0.61 * hs), 0.20 * hs, 0.16 * hs, m_acc, parent=self.head_piv)
        elif "turban" in acc:
            m_acc = make_mat(f"{cid}_turban", rgba((235, 138, 42)), rough=0.6)
            add_sphere(f"{cid}_turban", (0, 0.0, 0.56 * hs), 0.32 * hs, m_acc, parent=self.head_piv, scale=(1.05, 1.1, 0.65))
        elif "helmet" in acc:
            m_acc = make_mat(f"{cid}_helmet", rgba((210, 62, 52)), rough=0.35, metal=0.3)
            add_sphere(f"{cid}_helmet", (0, 0.0, 0.44 * hs), 0.33 * hs, m_acc, parent=self.head_piv, scale=(1.0, 1.05, 0.9))

        # Arms, sleeves & Legs adapted by body_type
        arm_off = (tw * 0.5 + arm_w * 0.5 + 0.02) * sc
        self.arm_L = _pivot_box(f"{cid}_armL", self.body, (-arm_off, 0, 0.52 * sc), (0, 0, -0.32 * sc), (arm_w * sc, arm_w * sc, 0.68 * sc), m_shirt, bevel=b_rad * 0.5)
        self.arm_R = _pivot_box(f"{cid}_armR", self.body, (arm_off, 0, 0.52 * sc), (0, 0, -0.32 * sc), (arm_w * sc, arm_w * sc, 0.68 * sc), m_shirt, bevel=b_rad * 0.5)
        add_box(f"{cid}_handL", (0, 0, -0.62 * sc), (arm_w * 0.85 * sc, arm_w * 0.85 * sc, 0.16 * sc), m_skin, parent=self.arm_L, bevel=0.03 * sc)
        add_box(f"{cid}_handR", (0, 0, -0.62 * sc), (arm_w * 0.85 * sc, arm_w * 0.85 * sc, 0.16 * sc), m_skin, parent=self.arm_R, bevel=0.03 * sc)
        leg_x = 0.19 if btype == "plump" else 0.17
        self.leg_L = _pivot_box(f"{cid}_legL", self.body, (-leg_x * sc, 0, -0.14 * sc), (0, 0, -0.38 * sc), (0.31 * sc, 0.32 * sc, leg_h * sc), self.m_pants, bevel=b_rad * 0.4)
        self.leg_R = _pivot_box(f"{cid}_legR", self.body, (leg_x * sc, 0, -0.14 * sc), (0, 0, -0.38 * sc), (0.31 * sc, 0.32 * sc, leg_h * sc), self.m_pants, bevel=b_rad * 0.4)
        add_box(f"{cid}_shoeL", (0, -0.04 * sc, -(leg_h * 0.92) * sc), (0.33 * sc, 0.38 * sc, 0.14 * sc), m_shoe, parent=self.leg_L, bevel=0.02 * sc)
        add_box(f"{cid}_shoeR", (0, -0.04 * sc, -(leg_h * 0.92) * sc), (0.33 * sc, 0.38 * sc, 0.14 * sc), m_shoe, parent=self.leg_R, bevel=0.02 * sc)
        self.sc = sc
        self.all_objs = [self.root, self.body, self.torso, self.head_piv, self.head, self.arm_L, self.arm_R, self.leg_L, self.leg_R]
        self.all_objs.extend(self.badge_planes.values())
        self.all_objs.extend(self.note_planes.values())
        self.all_objs.extend(self.face_planes.values())
        for p in (self.body, self.arm_L, self.arm_R, self.leg_L, self.leg_R, self.head_piv):
            for ch in p.children:
                if ch not in self.all_objs:
                    self.all_objs.append(ch)

    def clear_anim(self):
        for o in self.all_objs:
            o.animation_data_clear()

    def set_visible(self, vis: bool):
        for o in self.all_objs:
            if o in self.badge_planes.values() or o in self.note_planes.values() or o in self.face_planes.values():
                o.hide_render = True
            else:
                o.hide_render = not vis

    def apply_pose(self, frame, pos, yaw_deg, pose, emotion, badge_txt, phase, t_sec=0.0, talking=False, blink=False, note_key=""):
        sc = self.sc
        self.root.location = (pos[0], pos[1], 0.0)
        self.root.rotation_euler = (0.0, 0.0, math.radians(yaw_deg))

        # Face expression + talk/blink swap (keyframed via hide_render so multi-shot swaps persist!)
        want_face = emotion if emotion in self.face_planes else "neutral"
        if blink and "blink" in self.face_planes:
            want_face = "blink"
        elif talking and f"{emotion}_talk" in self.face_planes:
            want_face = f"{emotion}_talk"
        if want_face not in self.face_planes and self.face_planes:
            want_face = next(iter(self.face_planes))
        for k, pl in self.face_planes.items():
            pl.hide_render = (k != want_face)
            pl.keyframe_insert("hide_render", frame=frame)

        for k, pl in self.badge_planes.items():
            pl.hide_render = (k != badge_txt)
            pl.keyframe_insert("hide_render", frame=frame)

        show_note = (pose == "hold_note" and note_key in self.note_planes)
        for k, pl in self.note_planes.items():
            pl.hide_render = not (show_note and k == note_key)
            pl.keyframe_insert("hide_render", frame=frame)

        # Reset limb mat unless stone_freeze
        leg_mat = STONE_MAT if pose == "stone_freeze" else self.m_pants
        for piv in (self.leg_L, self.leg_R):
            for ch in piv.children:
                if ch.type == "MESH":
                    ch.data.materials[0] = leg_mat

        bz = 1.0 * sc
        bx_rot = 0.0
        bz_rot = 0.0
        aL = aR = lL = lR = (0.0, 0.0, 0.0)
        h_rot = (0.0, 0.0, 0.0)

        if pose in ("walk", "run"):
            hz = 2.5 if pose == "run" else 1.5
            amp = 0.90 if pose == "run" else 0.55
            sw = math.sin(t_sec * math.pi * 2 * hz) * amp
            bz += abs(math.cos(t_sec * math.pi * 2 * hz)) * (0.14 if pose == "run" else 0.06) * sc
            bx_rot = 0.20 if pose == "run" else 0.07
            bz_rot = sw * 0.14
            aL = (sw, 0, math.radians(-8))
            aR = (-sw, 0, math.radians(8))
            lL = (-sw, 0, 0); lR = (sw, 0, 0)
            h_rot = (-bx_rot * 0.55, math.radians(5 * math.sin(t_sec * math.pi * hz)), -bz_rot * 0.5)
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
            bx_rot = math.radians(48 * t)
            bz = (1.0 - 0.45 * t) * sc
            aL = (math.radians(-50 * t), 0, math.radians(-22))
            aR = (math.radians(-50 * t), 0, math.radians(22))
            lL = (math.radians(-42 * t), 0, 0); lR = (math.radians(-24 * t), 0, 0)
        elif pose == "climb":
            sw = math.sin(t_sec * math.pi * 3.0)
            bz += (0.25 + 0.55 * phase) * sc
            bx_rot = math.radians(12)
            bz_rot = sw * 0.08
            aL = (math.radians(-135 + 32 * sw), 0, 0)
            aR = (math.radians(-135 - 32 * sw), 0, 0)
            lL = (math.radians(-35 - 28 * sw), 0, 0)
            lR = (math.radians(-35 + 28 * sw), 0, 0)
            h_rot = (math.radians(-16), 0, 0)
        elif pose == "sneak":
            sw = math.sin(t_sec * math.pi * 2.2) * 0.36
            bz = 0.86 * sc + abs(math.cos(t_sec * math.pi * 2.2)) * 0.04 * sc
            bx_rot = math.radians(24)
            bz_rot = sw * 0.16
            aL = (math.radians(-28) + sw, 0, math.radians(-10))
            aR = (math.radians(-28) - sw, 0, math.radians(10))
            lL = (math.radians(-20) - sw, 0, 0); lR = (math.radians(-20) + sw, 0, 0)
            h_rot = (math.radians(-16), math.radians(10 * math.sin(t_sec * 2.0)), -bz_rot * 0.5)
        elif pose == "look_scope":
            aL = (math.radians(-92), 0, math.radians(18))
            aR = (math.radians(-92), 0, math.radians(-18))
            h_rot = (math.radians(8), math.radians(8 * math.sin(t_sec * 1.4)), 0)
        elif pose == "pull_lever":
            pull = math.sin(min(1.0, phase * 1.3) * math.pi * 0.5)
            bx_rot = math.radians(-22 * pull)
            aL = (math.radians(-78 + 30 * pull), 0, math.radians(12))
            aR = (math.radians(-78 + 30 * pull), 0, math.radians(-12))
        elif pose == "hold_note":
            aL = (math.radians(-68), 0, math.radians(16))
            aR = (math.radians(-68), 0, math.radians(-16))
            h_rot = (math.radians(14), 0, 0)
        elif pose == "ride_bike":
            sw = math.sin(t_sec * math.pi * 4.5) * 0.35
            bz = 0.78 * sc + abs(sw) * 0.04 * sc
            bx_rot = math.radians(16)
            aL = (math.radians(-72), 0, math.radians(-10))
            aR = (math.radians(-72), 0, math.radians(10))
            lL = (math.radians(-48) + sw, 0, 0)
            lR = (math.radians(-48) - sw, 0, 0)
            h_rot = (math.radians(-10), math.radians(6 * math.sin(t_sec * 3.0)), 0)
        elif pose == "cheer":
            hop = abs(math.sin(t_sec * math.pi * 3.2)) * 0.25 * sc
            bz += hop
            aL = (math.radians(-155), 0, math.radians(-18))
            aR = (math.radians(-155), 0, math.radians(18))
            h_rot = (math.radians(-8), 0, 0)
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
            bz_rot = math.radians(4 * math.sin(t_sec * math.pi * 1.6))
            aL = (math.radians(-14 + 14 * math.sin(t_sec * math.pi * 2.5)), 0, math.radians(-6))
            aR = (math.radians(-22 - 16 * math.sin(t_sec * math.pi * 2.5)), 0, math.radians(6))
            h_rot = (math.radians(5 * math.sin(t_sec * math.pi * 2.0)), math.radians(7 * math.sin(t_sec * math.pi * 1.2)), 0)

        self.body.location = (0, 0, bz)
        self.body.rotation_euler = (bx_rot, 0, bz_rot)
        self.arm_L.rotation_euler = aL
        self.arm_R.rotation_euler = aR
        self.leg_L.rotation_euler = lL
        self.leg_R.rotation_euler = lR
        self.head_piv.rotation_euler = h_rot

        for obj in (self.root, self.body, self.arm_L, self.arm_R, self.leg_L, self.leg_R, self.head_piv):
            obj.keyframe_insert("location", frame=frame)
            obj.keyframe_insert("rotation_euler", frame=frame)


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


_GLB_CACHE = {}


def _sync_glb_materials(mesh_data):
    """Ensure glTF Principled Base Color maps to Workbench diffuse_color cleanly."""
    for mat in (getattr(mesh_data, "materials", None) or []):
        if mat and mat.use_nodes:
            bsdf = mat.node_tree.nodes.get("Principled BSDF")
            if bsdf and "Base Color" in bsdf.inputs and not bsdf.inputs["Base Color"].is_linked:
                mat.diffuse_color = tuple(bsdf.inputs["Base Color"].default_value)


def _load_glb_parts(filename: str):
    if filename in _GLB_CACHE:
        return _GLB_CACHE[filename]
    fpath = os.path.join(ASSETS_DIR, filename) if ASSETS_DIR else ""
    if not fpath or not os.path.exists(fpath):
        print(f"[blender_story] GLB missing: {fpath}")
        _GLB_CACHE[filename] = []
        return []
    before = set(bpy.data.objects)
    try:
        bpy.ops.import_scene.gltf(filepath=fpath)
    except Exception as e:  # noqa: BLE001
        print(f"[blender_story] GLB load failed {filename}: {str(e)[:140]}")
        _GLB_CACHE[filename] = []
        return []
    new_objs = [o for o in bpy.data.objects if o not in before]
    bpy.context.view_layer.update()
    meshes = [o for o in new_objs if o.type == "MESH"]
    if not meshes:
        for o in new_objs:
            bpy.data.objects.remove(o, do_unlink=True)
        _GLB_CACHE[filename] = []
        return []

    xs, ys, zs = [], [], []
    for o in meshes:
        mw = o.matrix_world
        for corner in o.bound_box:
            wc = mw @ Vector(corner)
            xs.append(wc.x); ys.append(wc.y); zs.append(wc.z)
    cx, cy, min_z = (min(xs) + max(xs)) * 0.5, (min(ys) + max(ys)) * 0.5, min(zs)
    raw_h = max(0.05, max(zs) - min_z)
    norm_xform = Matrix.Scale(1.0 / raw_h, 4) @ Matrix.Translation((-cx, -cy, -min_z))

    parts = []
    for o in meshes:
        _sync_glb_materials(o.data)
        o.data.use_fake_user = True
        parts.append((o.data, norm_xform @ o.matrix_world))
    for o in new_objs:
        bpy.data.objects.remove(o, do_unlink=True)
    _GLB_CACHE[filename] = parts
    print(f"[blender_story] GLB loaded: {filename} ({len(parts)} mesh parts)")
    return parts


def _place_glb(filename: str, parent, loc, height: float = 4.0, rot_z: float = 0.0, collector=None) -> bool:
    parts = _load_glb_parts(filename)
    if not parts:
        return False
    piv = add_empty(f"glb_{filename[:-4]}", loc, parent=parent)
    piv.rotation_euler = (0.0, 0.0, rot_z)
    piv.scale = (height, height, height)
    if collector is not None:
        collector.append(piv)
    for idx, (mdata, mnorm) in enumerate(parts):
        inst = bpy.data.objects.new(f"gi_{filename[:-4]}_{idx}", mdata)
        inst.parent = piv
        inst.matrix_basis = mnorm
        scene.collection.objects.link(inst)
        if collector is not None:
            collector.append(inst)
    return True


def _add_sky_clouds(root):
    for cx, cy, cz, ch in ((-12.0, 20.0, 10.5, 2.2), (0.5, 24.0, 12.0, 2.6), (13.0, 19.0, 10.0, 2.0)):
        _place_glb("cloud.glb", root, (cx, cy, cz), height=ch, rot_z=0.15)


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
        _place_glb("fountain.glb", root, (2.8, 7.5, 0.0), height=2.2)
        for tx, ty, sc in [(-3.6, 5.5, 3.2), (3.8, 6.2, 3.8), (-4.5, 10.5, 4.2), (4.2, 11.0, 3.5), (-2.2, 16.0, 4.5), (2.8, 16.5, 4.0)]:
            if not _place_glb("trees_tall.glb" if sc > 3.6 else "trees.glb", root, (tx, ty, 0), height=sc):
                _make_tree(root, (tx, ty, 0), sc / 3.0, pine=True)
        _add_sky_clouds(root)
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
        _place_glb("trees.glb", root, (-7.2, 6.5, 0), height=3.6)
        _place_glb("trees.glb", root, (7.2, 6.5, 0), height=3.6)
        _add_sky_clouds(root)
    elif name == "tech_lab":
        m_dark = make_mat("lab_floor", rgba((24, 30, 44)), rough=0.45, metal=0.2)
        m_cyan = make_mat("lab_glow", rgba((55, 200, 240)), rough=0.2, emit=0.8)
        add_box("floor", (0, 2, -0.25), (36, 36, 0.5), m_dark, parent=root, bevel=0)
        for gx in (-4, -2, 0, 2, 4):
            add_box("line", (gx, 4, 0.01), (0.06, 22, 0.02), m_cyan, parent=root, bevel=0)
        add_box("stage", (0, 6.5, 0.35), (6.5, 3.0, 0.7), m_dark, parent=root, bevel=0.04)
        add_box("pillarL", (-4.2, 6.0, 2.0), (0.5, 0.5, 4.0), m_cyan, parent=root, bevel=0.02)
        add_box("pillarR", (4.2, 6.0, 2.0), (0.5, 0.5, 4.0), m_cyan, parent=root, bevel=0.02)
        _place_glb("building_c.glb", root, (-4.2, 11.5, 0), height=6.8)
        _place_glb("building_b.glb", root, (4.2, 11.5, 0), height=6.2)
        _add_sky_clouds(root)
    elif name == "arena":
        m_court = make_mat("arena_floor", rgba((44, 54, 80)), rough=0.6)
        m_gold = make_mat("arena_gold", rgba((248, 200, 62)), rough=0.35, emit=0.3)
        m_tier = make_mat("arena_tier", rgba((62, 72, 102)), rough=0.8)
        add_box("floor", (0, 2, -0.25), (38, 38, 0.5), m_court, parent=root, bevel=0)
        add_box("ring", (0, 2.5, 0.02), (9.0, 6.0, 0.04), m_gold, parent=root, bevel=0)
        add_box("stands", (0, 9.5, 1.8), (22, 4.0, 3.6), m_tier, parent=root, bevel=0.05)
        _place_glb("flag.glb", root, (-5.5, 6.0, 0), height=2.6)
        _place_glb("flag.glb", root, (5.5, 6.0, 0), height=2.6)
        _add_sky_clouds(root)
    elif name == "schoolyard":
        m_yard = make_mat("yard_pave", rgba((176, 172, 164)), rough=0.88)
        m_brick = make_mat("school_brick", rgba((184, 86, 68)), rough=0.8)
        m_roof = make_mat("school_roof", rgba((60, 72, 92)), rough=0.7)
        add_box("yard", (0, 2, -0.25), (42, 42, 0.5), m_yard, parent=root, bevel=0)
        if not _place_glb("building_c.glb", root, (0, 9.5, 0), height=7.8):
            add_box("building", (0, 9.0, 2.2), (14, 4.0, 4.4), m_brick, parent=root, bevel=0.05)
            add_box("clocktower", (0, 8.6, 5.2), (2.8, 2.6, 2.2), m_brick, parent=root, bevel=0.04)
            add_box("spire", (0, 8.6, 6.6), (3.2, 3.0, 0.7), m_roof, parent=root, bevel=0.04)
        _place_glb("fountain.glb", root, (4.8, 5.5, 0), height=2.0)
        if not _place_glb("trees.glb", root, (-6.8, 5.5, 0), height=3.6):
            _make_tree(root, (-6.8, 5.5, 0), 1.2)
        if not _place_glb("trees_tall.glb", root, (6.8, 5.8, 0), height=4.0):
            _make_tree(root, (6.8, 5.5, 0), 1.2)
        _add_sky_clouds(root)
    else:  # suburban_street / city skyline
        m_road = make_mat("road", rgba((72, 76, 84)), rough=0.9)
        m_line = make_mat("road_line", rgba((240, 200, 60)), rough=0.6)
        m_walk = make_mat("sidewalk", rgba((190, 186, 178)), rough=0.88)
        m_lawn = make_mat("lawn", rgba((76, 148, 62)), rough=0.9)
        add_box("lawn", (0, 2, -0.25), (46, 46, 0.5), m_lawn, parent=root, bevel=0)
        add_box("road", (0, -0.5, 0.01), (46, 5.2, 0.04), m_road, parent=root, bevel=0)
        add_box("sidewalk", (0, 3.2, 0.03), (46, 2.4, 0.08), m_walk, parent=root, bevel=0)
        for dx in range(-12, 16, 4):
            add_box("dash", (dx, -0.5, 0.035), (1.8, 0.16, 0.02), m_line, parent=root, bevel=0)
            _place_glb("road_lamps.glb", root, (dx, 2.8, 0), height=3.2)
        for bx, by, bh, mod in ((-3.8, 7.8, 5.4, "building_a.glb"), (3.8, 8.2, 6.2, "building_b.glb"), (-5.6, 13.0, 8.0, "building_c.glb"), (5.6, 13.5, 7.2, "building_a.glb"), (0.2, 14.5, 4.6, "building_garage.glb")):
            if not _place_glb(mod, root, (bx, by, 0), height=bh) and abs(bx) < 8:
                _make_house(root, (bx, by, 0))
        if not _place_glb("trees.glb", root, (-1.2, 6.2, 0), height=3.4):
            _make_tree(root, (-1.0, 6.2, 0), 1.15)
        if not _place_glb("trees_tall.glb", root, (10.5, 6.5, 0), height=3.8):
            _make_tree(root, (10.5, 6.5, 0), 1.25)
        _add_sky_clouds(root)

    _ENV_ROOTS[name] = root
    return root


def show_env(active_name):
    build_env(active_name)
    for ename, root in _ENV_ROOTS.items():
        vis = ename == active_name
        for o in [root] + list(root.children_recursive):
            o.hide_render = not vis


_CROWD_OBJS = []
_NPC_MESH = None


def clear_crowd():
    global _CROWD_OBJS
    for o in _CROWD_OBJS:
        bpy.data.objects.remove(o, do_unlink=True)
    _CROWD_OBJS = []


def _get_npc_mesh():
    global _NPC_MESH
    if _NPC_MESH is not None:
        return _NPC_MESH
    m_grey = make_mat("npc_coat", rgba((92, 98, 108)), rough=0.85)
    parts = []
    # Minimal 3-part low-poly R6 silhouette joined into one shared mesh for zero-cost crowd instancing
    for name, loc, sc_xyz in (
        ("_tmp_npc_legs", (0, 0, 0.42), (0.58, 0.30, 0.84)),
        ("_tmp_npc_body", (0, 0, 1.22), (0.68, 0.36, 0.76)),
        ("_tmp_npc_head", (0, 0, 1.88), (0.48, 0.46, 0.46)),
    ):
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=loc)
        o = bpy.context.active_object
        o.scale = sc_xyz
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        o.data.materials.append(m_grey)
        parts.append(o)
    bpy.ops.object.select_all(action="DESELECT")
    for p in parts:
        p.select_set(True)
    bpy.context.view_layer.objects.active = parts[0]
    bpy.ops.object.join()
    joined = bpy.context.active_object
    _NPC_MESH = joined.data
    bpy.data.objects.remove(joined, do_unlink=True)
    return _NPC_MESH


def spawn_crowd(level: str, n_frames: int):
    clear_crowd()
    if level not in ("few", "horde"):
        return
    count = 6 if level == "few" else 24
    mesh = _get_npc_mesh()
    for idx in range(count):
        lane_x = ((idx % 6) - 2.5) * 1.45 + (0.45 if (idx // 6) % 2 else -0.45)
        if abs(lane_x) < 1.85:
            lane_x += 2.2 if lane_x >= 0 else -2.2
        row_y = 3.2 + (idx // 6) * 2.2 + (idx % 2) * 0.45
        o = bpy.data.objects.new(f"crowd_{idx}", mesh)
        o.location = (lane_x, row_y, 0.0)
        o.rotation_euler = (0.0, 0.0, math.radians(((idx * 17) % 24) - 12))
        scene.collection.objects.link(o)
        _CROWD_OBJS.append(o)
        o.location = (lane_x, row_y, 0.0)
        o.keyframe_insert("location", frame=1)
        mid_f = max(2, n_frames // 2)
        o.location = (lane_x + (0.22 if idx % 2 else -0.22), row_y - 0.35, 0.04)
        o.keyframe_insert("location", frame=mid_f)
        o.location = (lane_x, row_y - 0.7, 0.0)
        o.keyframe_insert("location", frame=max(3, n_frames))


def _safe_prop_pos(kind: str, x: float, y: float, idx: int) -> tuple[float, float]:
    """Keep props out of the hero's body and the front -Y camera corridor so they never block the lens."""
    if kind == "tank":
        return (2.3 if idx % 2 == 0 else -2.3) if abs(x) < 2.0 else x, max(3.4, y)
    if kind == "ladder":
        return (0.65 if x >= 0 else -0.65), max(1.4, y)
    if kind == "lever":
        return (1.25 if x >= 0 else -1.25), max(0.45, min(1.8, y))
    if kind == "cycle":
        return (1.35 if x >= 0 else -1.35) if abs(x) < 1.1 else x, max(0.6, min(2.8, y))
    # Keep moving/static props beside/behind hero (`y >= 2.2` or side-lane) so they never sweep across lens or torso
    if abs(x) < 1.75:
        x = 1.95 if (x >= 0 and idx % 2 == 0) else -1.95
    return x, max(2.2, y)


def spawn_props(props_list, n_frames=1):
    clear_props()
    for idx, pr in enumerate(props_list or []):
        kind = str(pr.get("kind") or "crate").lower()
        pos = pr.get("pos") or [1.8, 1.8]
        pto = pr.get("to") or pos
        x, y = _safe_prop_pos(kind, float(pos[0]), float(pos[1]), idx)
        tx, ty = _safe_prop_pos(kind, float(pto[0]), float(pto[1]), idx)
        piv = add_empty(f"prop_piv_{idx}", (x, y, 0.0))
        _PROP_OBJS.append(piv)
        if kind == "cycle":
            m_tire = make_mat("cyc_tire", rgba((28, 30, 34)), rough=0.8)
            m_frame = make_mat("cyc_frame", rgba((218, 56, 46)), rough=0.4, metal=0.4)
            m_seat = make_mat("cyc_seat", rgba((55, 40, 32)), rough=0.7)
            w1 = add_cyl(f"prop_{idx}_wf", (0, -0.58, 0.34), 0.34, 0.09, m_tire, parent=piv, rot=(0, math.radians(90), 0))
            w2 = add_cyl(f"prop_{idx}_wr", (0, 0.58, 0.34), 0.34, 0.09, m_tire, parent=piv, rot=(0, math.radians(90), 0))
            bar = add_box(f"prop_{idx}_fb", (0, 0.0, 0.72), (0.08, 1.05, 0.08), m_frame, parent=piv, bevel=0.01)
            fork = add_box(f"prop_{idx}_fk", (0, -0.45, 0.62), (0.08, 0.08, 0.62), m_frame, parent=piv, bevel=0.01)
            hb = add_box(f"prop_{idx}_hb", (0, -0.45, 0.96), (0.62, 0.07, 0.07), m_tire, parent=piv, bevel=0.01)
            seat = add_box(f"prop_{idx}_st", (0, 0.32, 0.88), (0.22, 0.30, 0.09), m_seat, parent=piv, bevel=0.02)
            _PROP_OBJS.extend([w1, w2, bar, fork, hb, seat])
        elif kind == "sword_staff":
            m_gold = make_mat("staff_gold", rgba((235, 192, 68)), rough=0.3, metal=0.6)
            m_blade = make_mat("staff_steel", rgba((210, 218, 226)), rough=0.25, metal=0.7)
            st = add_cyl(f"prop_{idx}_stf", (0, 0, 1.0), 0.06, 2.0, m_gold, parent=piv)
            hd = add_sphere(f"prop_{idx}_orb", (0, 0, 2.1), 0.22, m_blade, parent=piv)
            _PROP_OBJS.extend([st, hd])
        elif kind == "book_scroll":
            m_ped = make_mat("ped_stone", rgba((155, 145, 130)), rough=0.8)
            m_page = make_mat("book_page", rgba((240, 230, 200)), rough=0.7)
            ped = add_box(f"prop_{idx}_ped", (0, 0, 0.45), (0.7, 0.55, 0.9), m_ped, parent=piv, bevel=0.03)
            pg = add_box(f"prop_{idx}_pg", (0, 0, 0.95), (0.58, 0.42, 0.10), m_page, parent=piv, bevel=0.02)
            _PROP_OBJS.extend([ped, pg])
        elif kind == "laptop_screen":
            m_desk = make_mat("desk_wd", rgba((112, 74, 44)), rough=0.65)
            m_scr = make_mat("scr_glow", rgba((72, 208, 245)), rough=0.2, emit=0.7)
            dk = add_box(f"prop_{idx}_dk", (0, 0, 0.45), (1.3, 0.7, 0.9), m_desk, parent=piv, bevel=0.02)
            sc_p = add_box(f"prop_{idx}_sc", (0, 0.05, 1.25), (0.95, 0.08, 0.62), m_scr, parent=piv, bevel=0.02)
            _PROP_OBJS.extend([dk, sc_p])
        elif kind == "trophy":
            m_gold = make_mat("tr_gold", rgba((245, 202, 58)), rough=0.25, metal=0.7)
            m_ped = make_mat("tr_ped", rgba((48, 52, 62)), rough=0.6)
            pd = add_box(f"prop_{idx}_pd", (0, 0, 0.35), (0.7, 0.7, 0.7), m_ped, parent=piv, bevel=0.03)
            cup = add_cyl(f"prop_{idx}_cup", (0, 0, 1.0), 0.24, 0.55, m_gold, parent=piv)
            _PROP_OBJS.extend([pd, cup])
        elif kind == "throne_bench":
            m_wood = make_mat("th_wood", rgba((138, 86, 44)), rough=0.6)
            seat = add_box(f"prop_{idx}_bseat", (0, 0, 0.32), (1.8, 0.7, 0.64), m_wood, parent=piv, bevel=0.04)
            back = add_box(f"prop_{idx}_bback", (0, 0.28, 0.95), (1.8, 0.14, 0.95), m_wood, parent=piv, bevel=0.03)
            _PROP_OBJS.extend([seat, back])
        elif kind in ("cart", "wheelbarrow", "stroller"):
            m_cart = make_mat("prop_cart", rgba((215, 92, 42)), rough=0.55)
            m_wheel = make_mat("prop_wheel", rgba((40, 42, 46)), rough=0.8)
            o = add_box(f"prop_{idx}", (0, 0, 0.55), (1.0, 0.75, 0.55), m_cart, parent=piv, bevel=0.04)
            w = add_cyl(f"prop_{idx}_w1", (-0.35, -0.4, 0.22), 0.22, 0.1, m_wheel, parent=piv, rot=(math.radians(90), 0, 0))
            _PROP_OBJS.extend([o, w])
        elif kind == "ladder":
            m_steel = make_mat("prop_steel", rgba((72, 78, 86)), rough=0.45, metal=0.5)
            rL = add_box(f"prop_{idx}_rL", (-0.32, 0, 3.0), (0.08, 0.08, 6.0), m_steel, parent=piv, bevel=0.01)
            rR = add_box(f"prop_{idx}_rR", (0.32, 0, 3.0), (0.08, 0.08, 6.0), m_steel, parent=piv, bevel=0.01)
            _PROP_OBJS.extend([rL, rR])
            for rz in range(1, 12):
                rung = add_box(f"prop_{idx}_rg{rz}", (0, 0, rz * 0.5), (0.64, 0.06, 0.06), m_steel, parent=piv, bevel=0.01)
                _PROP_OBJS.append(rung)
        elif kind == "tank":
            m_frame = make_mat("tank_frame", rgba((54, 58, 66)), rough=0.5, metal=0.4)
            m_glow = make_mat("tank_green", rgba((65, 240, 110)), rough=0.2, emit=1.1)
            base_c = add_cyl(f"prop_{idx}_base", (0, 0, 0.2), 1.05, 0.4, m_frame, parent=piv)
            vat = add_cyl(f"prop_{idx}_vat", (0, 0, 1.4), 0.92, 2.0, m_glow, parent=piv)
            cap = add_cyl(f"prop_{idx}_cap", (0, 0, 2.5), 1.05, 0.3, m_frame, parent=piv)
            _PROP_OBJS.extend([base_c, vat, cap])
        elif kind == "lever":
            m_iron = make_mat("lever_iron", rgba((65, 70, 78)), rough=0.45, metal=0.5)
            m_grip = make_mat("lever_grip", rgba((215, 58, 48)), rough=0.4)
            b = add_box(f"prop_{idx}_lb", (0, 0, 0.4), (0.6, 0.5, 0.8), m_iron, parent=piv, bevel=0.03)
            st = add_cyl(f"prop_{idx}_ls", (0, 0, 1.05), 0.05, 1.0, m_iron, parent=piv, rot=(math.radians(-25), 0, 0))
            hd = add_box(f"prop_{idx}_lh", (0, -0.22, 1.45), (0.45, 0.1, 0.1), m_grip, parent=piv, bevel=0.02)
            _PROP_OBJS.extend([b, st, hd])
        elif kind == "scope":
            m_iron = make_mat("scope_iron", rgba((68, 72, 80)), rough=0.45, metal=0.5)
            post = add_cyl(f"prop_{idx}_sp", (0, 0, 0.9), 0.08, 1.8, m_iron, parent=piv)
            tube = add_cyl(f"prop_{idx}_st", (0, 0.12, 1.72), 0.12, 0.65, m_iron, parent=piv, rot=(math.radians(90), 0, 0))
            _PROP_OBJS.extend([post, tube])
        elif kind == "sign":
            m_post = make_mat("sign_post", rgba((150, 154, 160)), rough=0.5, metal=0.4)
            m_board = make_mat("sign_wood", rgba((165, 128, 86)), rough=0.7)
            p = add_cyl(f"prop_{idx}_post", (0, 0, 1.0), 0.06, 2.0, m_post, parent=piv)
            b = add_box(f"prop_{idx}_board", (0, 0, 1.85), (1.1, 0.1, 0.65), m_board, parent=piv, bevel=0.02)
            _PROP_OBJS.extend([p, b])
        elif kind == "car":
            if not _place_glb("vehicle_truck.glb", piv, (0, 0, 0), height=1.55, rot_z=math.radians(90), collector=_PROP_OBJS):
                m_car = make_mat("prop_car", rgba((195, 200, 210)), rough=0.4, metal=0.3)
                m_win = make_mat("car_glass", rgba((60, 82, 105)), rough=0.2)
                c = add_box(f"prop_{idx}_car", (0, 0, 0.48), (2.4, 1.25, 0.62), m_car, parent=piv, bevel=0.08)
                cab = add_box(f"prop_{idx}_cab", (-0.1, 0, 0.95), (1.3, 1.12, 0.45), m_win, parent=piv, bevel=0.05)
                _PROP_OBJS.extend([c, cab])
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
_SKY_PLANES = {}


def apply_scene_palette(palette: dict | None):
    """Dynamically tint environment ground/wall/accent colors to match any story world palette."""
    if not palette:
        return
    gcol = hex_rgba(palette.get("ground")) if palette.get("ground") else None
    wcol = hex_rgba(palette.get("wall")) if palette.get("wall") else None
    acol = hex_rgba(palette.get("accent")) if palette.get("accent") else None
    for mname, mat in _MATS.items():
        target = None
        if gcol and any(k in mname for k in ("grass", "lawn", "yard_pave", "temple_stone", "wood_floor")):
            target = gcol
        elif wcol and any(k in mname for k in ("wall_blue", "school_brick", "pillar", "hw_")):
            target = wcol
        elif acol and any(k in mname for k in ("road_line", "rug", "temple_gold", "arena_gold", "lab_glow")):
            target = acol
        if target:
            mat.diffuse_color = target
            if mat.use_nodes:
                bsdf = mat.node_tree.nodes.get("Principled BSDF")
                if bsdf:
                    bsdf.inputs["Base Color"].default_value = target


def setup_lighting(mood="daylight", sky_key="", atmosphere="clear"):
    w = scene.world or bpy.data.worlds.new("world")
    w.use_nodes = True
    bg = w.node_tree.nodes["Background"]
    if mood == "night":
        col = rgba((14, 18, 42))
        strength, sun_e = 0.85, 1.8
    elif mood == "dawn":
        col = rgba((92, 96, 138))
        strength, sun_e = 1.0, 2.3
    elif mood == "sunset":
        col = rgba((225, 135, 92))
        strength, sun_e = 1.15, 2.8
    else:
        col = rgba((88, 162, 236))
        strength, sun_e = 1.2, 3.2
    bg.inputs[0].default_value = col
    bg.inputs[1].default_value = strength
    w.color = col[:3]
    scene.world = w

    if not TRANSPARENT_BG:
        sky_tex = spec.get("sky_textures") or {}
        active_sky = sky_key if sky_key in sky_tex else (mood if mood in sky_tex else next(iter(sky_tex), ""))
        for mname, spath in sky_tex.items():
            if mname not in _SKY_PLANES:
                mat = make_tex_mat(f"sky_mat_{mname}", spath, fallback_rgba=col, emit=0.9)
                pl = add_plane(f"sky_dome_{mname}", (0, 36, 10), (76, 38), (math.radians(90), 0, 0), mat)
                _SKY_PLANES[mname] = pl
            _SKY_PLANES[mname].hide_render = (mname != active_sky)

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
        scene.display.shading.show_cavity = True
        scene.display.shading.cavity_type = "WORLD"
        scene.display.shading.cavity_ridge_factor = 0.65
        scene.display.shading.cavity_valley_factor = 0.90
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


def _rotate_xy(x, y, yaw_deg):
    r = math.radians(yaw_deg)
    c, s = math.cos(r), math.sin(r)
    return x * c - y * s, x * s + y * c


def _cam_offsets(cam_type, t_prog, focus_yaw=0.0):
    """Return (cam_offset_vec, target_z) in world space aligned cleanly to focus_char's face."""
    if cam_type == "closeup_face":
        ox, oy = _rotate_xy(0.28 * (t_prog - 0.5), -2.25 + 0.25 * t_prog, focus_yaw)
        return Vector((ox, oy, 1.72)), 1.66
    if cam_type == "low_angle":
        ox, oy = _rotate_xy(0.55 - 0.8 * t_prog, -3.7 + 0.45 * t_prog, focus_yaw)
        return Vector((ox, oy, 0.72)), 1.38
    if cam_type == "over_shoulder":
        # Diagonal front-3/4 framing instead of blocking the lens behind the hero's head
        ox, oy = _rotate_xy(1.65 - 0.45 * t_prog, -2.55 + 0.25 * t_prog, focus_yaw * 0.7)
        return Vector((ox, oy, 1.80)), 1.48
    if cam_type == "climb_follow":
        ox, oy = _rotate_xy(-0.9 + 1.2 * t_prog, -4.4, focus_yaw * 0.3)
        return Vector((ox, oy, 2.6 + 0.9 * t_prog)), 1.65 + 0.55 * t_prog
    if cam_type == "high_crowd":
        return Vector((-0.6 + 1.2 * t_prog, -6.2 + 0.9 * t_prog, 5.2 - 0.5 * t_prog)), 1.15
    if cam_type == "tracking":
        return Vector((-1.6 + 1.4 * t_prog, -4.4, 1.85)), 1.32
    if cam_type == "wide":
        return Vector((-0.8 + 1.6 * t_prog, -7.2 + 0.6 * t_prog, 2.85)), 1.22
    # medium (3/4 front face + full upper body)
    ox, oy = _rotate_xy(0.45 - 0.7 * t_prog, -4.2 + 0.35 * t_prog, focus_yaw * 0.85)
    return Vector((ox, oy, 1.72)), 1.38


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
        apply_scene_palette(sc.get("palette"))
    setup_lighting(sc.get("mood") or "daylight", sky_key=str(sc.get("sky_key") or ""), atmosphere=str(sc.get("atmosphere") or "clear"))
    spawn_props(sc.get("props") or [], n_frames)
    spawn_crowd(sc.get("crowd") or "none", n_frames)

    cam.animation_data_clear()
    cam_tgt.animation_data_clear()
    for rig in rigs.values():
        rig.clear_anim()
        rig.set_visible(False)

    shots = sc.get("shots") or []
    talk_set = set(sc.get("talk_frames") or [])
    note_key = str(sc.get("note_key") or "")
    ov_type = str(sc.get("overlay") or "")
    active_ids = {c["id"] for sh in shots for c in (sh.get("chars") or []) if c.get("id") in rigs}
    for cid in active_ids:
        rigs[cid].set_visible(True)

    for sh in shots:
        f0 = max(1, int(sh.get("start_f", 1)))
        f1 = min(n_frames, max(f0, int(sh.get("end_f", n_frames))))
        cam_type = str(sh.get("cam") or "medium")
        if ov_type == "scope" and cam_type in ("closeup_face", "low_angle", "over_shoulder"):
            cam_type = "wide"  # ensure periscope circle frames the whole subject cleanly
        focus_id = sh.get("focus_char")
        chars = sh.get("chars") or []

        span = max(1, f1 - f0)
        frames = list(range(f0, f1 + 1))  # 1:1 per-frame sampling for smooth 24fps motion

        for fr in frames:
            tp = (fr - f0) / span
            focus_pos = (0.0, 0.0)
            focus_yaw = 0.0
            for ch in chars:
                cid = ch.get("id")
                if cid not in rigs:
                    continue
                p0 = ch.get("pos") or [0.0, 0.0]
                p1 = ch.get("to") or p0
                cur = _lerp_pos(p0, p1, tp)
                yaw = float(ch.get("yaw", 0.0))
                if math.hypot(p1[0] - p0[0], p1[1] - p0[1]) > 0.25 and "yaw" not in ch:
                    raw_yaw = math.degrees(math.atan2(p1[0] - p0[0], -(p1[1] - p0[1])))
                    # Keep 3/4 hero angle on standard shots so face stays readable
                    yaw = raw_yaw if cam_type in ("tracking", "high_crowd") else max(-40.0, min(40.0, raw_yaw))
                is_focus = (cid == focus_id or (not focus_id and chars[0].get("id") == cid))
                is_talking = (is_focus and (fr in talk_set) and ((fr // 2) % 2 == 0))
                is_blink = ((fr % 47) in (0, 1))
                rigs[cid].apply_pose(
                    fr, cur, yaw, str(ch.get("pose") or "idle_talk"),
                    str(ch.get("emotion") or "neutral"), str(ch.get("badge") or ""), tp,
                    t_sec=(fr - 1) / FPS, talking=is_talking, blink=is_blink, note_key=note_key,
                )
                if is_focus:
                    focus_pos = cur
                    focus_yaw = yaw

            off, tz = _cam_offsets(cam_type, tp, focus_yaw)
            cam_tgt.location = (focus_pos[0], focus_pos[1], tz)
            cam.location = (focus_pos[0] + off.x, focus_pos[1] + off.y, off.z)
            cam_tgt.keyframe_insert("location", frame=fr)
            cam.keyframe_insert("location", frame=fr)

        # Smooth BEZIER flow on all camera + full-body rig bones; hard CONSTANT cut at shot boundary
        anim_objs = [cam, cam_tgt]
        for ch in chars:
            rg = rigs.get(ch.get("id"))
            if rg:
                anim_objs.extend([rg.root, rg.body, rg.arm_L, rg.arm_R, rg.leg_L, rg.leg_R, rg.head_piv])
        for o in anim_objs:
            try:
                for fc in o.animation_data.action.fcurves:
                    for kp in fc.keyframe_points:
                        kf = int(round(kp.co[0]))
                        if f0 > 1 and kf == f0 - 1:
                            kp.interpolation = "CONSTANT"
                        elif f0 <= kf <= f1:
                            kp.interpolation = "BEZIER"
            except Exception:  # noqa: BLE001
                pass

    scene.render.filepath = os.path.join(out_dir, "f_")
    bpy.ops.render.render(animation=True)


for sc in spec.get("scenes", []):
    render_one_scene(sc)

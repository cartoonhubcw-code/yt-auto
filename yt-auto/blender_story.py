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
DOMAIN_SET = spec.get("domain_set") or {}
DOMAIN_STYLE = str(DOMAIN_SET.get("visual_style") or "stylized_cartoon").lower()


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


def make_mat(name, color_rgba, rough=0.55, metal=0.0, emit=0.0, bump_scale=0.0, subsurface=0.0):
    if name in _MATS:
        return _MATS[name]
    m = bpy.data.materials.new(name)
    m.diffuse_color = color_rgba
    m.roughness = rough
    m.metallic = metal
    if hasattr(m, "use_nodes") and not m.use_nodes:
        m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes.get("Principled BSDF") if nt else None
    if bsdf:
        bsdf.inputs["Base Color"].default_value = color_rgba
        bsdf.inputs["Roughness"].default_value = rough
        bsdf.inputs["Metallic"].default_value = metal
        if subsurface > 0 and REQ_ENGINE != "WORKBENCH" and "Subsurface Weight" in bsdf.inputs:
            bsdf.inputs["Subsurface Weight"].default_value = subsurface
        if rough >= 0.55 and metal <= 0.05 and "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.22
        if emit > 0 and "Emission Color" in bsdf.inputs:
            bsdf.inputs["Emission Color"].default_value = color_rgba
            bsdf.inputs["Emission Strength"].default_value = emit
        if bump_scale > 0 and REQ_ENGINE != "WORKBENCH" and emit <= 0:
            ns = nt.nodes.new("ShaderNodeTexNoise")
            ns.inputs["Scale"].default_value = bump_scale
            ns.inputs["Detail"].default_value = 6.0
            bmp = nt.nodes.new("ShaderNodeBump")
            bmp.inputs["Strength"].default_value = 0.14
            nt.links.new(ns.outputs["Fac"], bmp.inputs["Height"])
            nt.links.new(bmp.outputs["Normal"], bsdf.inputs["Normal"])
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


def make_tex_mat(name, img_path, fallback_rgba=(1, 1, 1, 1), emit=0.0, extension="CLIP", rough=0.68, normal_path="", rough_path=""):
    m = bpy.data.materials.new(name)
    m.diffuse_color = fallback_rgba
    if hasattr(m, "use_nodes") and not m.use_nodes:
        m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes.get("Principled BSDF") if nt else None
    im = load_image(img_path)
    if bsdf and im:
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = im
        tex.extension = extension
        if DOMAIN_STYLE == "pixel_voxel":
            tex.interpolation = "Closest"
        nt.nodes.active = tex
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
        bsdf.inputs["Roughness"].default_value = rough
        if rough >= 0.55 and "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.24
        if emit > 0 and "Emission Strength" in bsdf.inputs:
            nt.links.new(tex.outputs["Color"], bsdf.inputs["Emission Color"])
            bsdf.inputs["Emission Strength"].default_value = emit
        nim = load_image(normal_path) if normal_path else None
        if nim and REQ_ENGINE != "WORKBENCH":
            nim.colorspace_settings.name = "Non-Color"
            ntex = nt.nodes.new("ShaderNodeTexImage")
            ntex.image = nim
            ntex.extension = extension
            nmap = nt.nodes.new("ShaderNodeNormalMap")
            nmap.inputs["Strength"].default_value = 0.85
            nt.links.new(ntex.outputs["Color"], nmap.inputs["Color"])
            nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])
        elif REQ_ENGINE != "WORKBENCH" and emit <= 0 and "shirt" in name:
            ns = nt.nodes.new("ShaderNodeTexNoise")
            ns.inputs["Scale"].default_value = 46.0
            ns.inputs["Detail"].default_value = 6.0
            bmp = nt.nodes.new("ShaderNodeBump")
            bmp.inputs["Strength"].default_value = 0.14
            nt.links.new(ns.outputs["Fac"], bmp.inputs["Height"])
            nt.links.new(bmp.outputs["Normal"], bsdf.inputs["Normal"])
        rim = load_image(rough_path) if rough_path else None
        if rim and REQ_ENGINE != "WORKBENCH":
            rim.colorspace_settings.name = "Non-Color"
            rtex = nt.nodes.new("ShaderNodeTexImage")
            rtex.image = rim
            rtex.extension = extension
            nt.links.new(rtex.outputs["Color"], bsdf.inputs["Roughness"])
    return m


def wrap_cyl_uv(obj):
    """Map cylindrical UV coordinates so -Y front face sits cleanly at u=0.50 (0.36..0.64)."""
    me = obj.data
    if not me.uv_layers:
        me.uv_layers.new(name="UVMap")
    uv_layer = me.uv_layers.active.data
    zs = [v.co.z for v in me.vertices] or [0.0, 1.0]
    z0, z1 = min(zs), max(zs)
    dz = max(0.01, z1 - z0)
    for poly in me.polygons:
        us = []
        for li in poly.loop_indices:
            co = me.vertices[me.loops[li].vertex_index].co
            ang = math.atan2(co.x, -co.y)
            u = 0.5 + ang / (2.0 * math.pi)
            v = max(0.02, min(0.98, (co.z - z0) / dz))
            us.append((li, u, v))
        if us and (max(u for _, u, _ in us) - min(u for _, u, _ in us)) > 0.5:
            us = [(li, (0.04 if u > 0.5 else u), v) for li, u, v in us]
        for li, u, v in us:
            uv_layer[li].uv = (max(0.01, min(0.99, u)), v)


def apply_box_uv(obj, scale=0.45):
    """Triplanar box-projection UV coordinates for outfits, skyscrapers, bunker walls, and tables."""
    me = obj.data
    if not me.uv_layers:
        me.uv_layers.new(name="UVMap")
    uv_layer = me.uv_layers.active.data
    xs = [v.co.x for v in me.vertices] or [0.0, 1.0]
    ys = [v.co.y for v in me.vertices] or [0.0, 1.0]
    zs = [v.co.z for v in me.vertices] or [0.0, 1.0]
    x0, dx = min(xs), max(0.01, max(xs) - min(xs))
    y0, dy = min(ys), max(0.01, max(ys) - min(ys))
    z0, dz = min(zs), max(0.01, max(zs) - min(zs))
    for poly in me.polygons:
        n = poly.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        for li in poly.loop_indices:
            co = me.vertices[me.loops[li].vertex_index].co
            if az >= ax and az >= ay:
                u, v = (co.x - x0) / dx, (co.y - y0) / dy
            elif ay >= ax:
                u, v = (co.x - x0) / dx, (co.z - z0) / dz
            else:
                u, v = (co.y - y0) / dy, (co.z - z0) / dz
            if scale != 1.0:
                u, v = u * scale, v * scale
            uv_layer[li].uv = (u, v)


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


def _smooth(o):
    for p in o.data.polygons:
        p.use_smooth = True
    return o


# ---------------------------------------------------------------- primitives
def add_box(name, loc, size, mat, parent=None, bevel=0.03, smooth=False):
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=loc)
    o = bpy.context.active_object
    o.name = name
    o.scale = size
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if bevel > 0:
        b = o.modifiers.new("bevel", "BEVEL")
        b.width = bevel
        b.segments = 1
    if smooth:
        _smooth(o)
    o.data.materials.append(mat)
    if parent:
        o.parent = parent
    return o


def add_cyl(name, loc, radius, depth, mat, parent=None, rot=(0, 0, 0), smooth=True):
    bpy.ops.mesh.primitive_cylinder_add(vertices=16, radius=radius, depth=depth, location=loc)
    o = bpy.context.active_object
    o.name = name
    o.rotation_euler = rot
    if smooth:
        _smooth(o)
    o.data.materials.append(mat)
    if parent:
        o.parent = parent
    return o


def add_sphere(name, loc, radius, mat, parent=None, scale=(1, 1, 1), segs=18, rings=12, smooth=True):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=segs, ring_count=rings, radius=radius, location=loc)
    o = bpy.context.active_object
    o.name = name
    o.scale = scale
    if smooth:
        _smooth(o)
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


def _pivot_box(name, parent, pivot_loc, offset_from_pivot, size, mat, bevel=0.025, round_limb=False):
    """Create an Empty pivot at `pivot_loc` and a box or smooth rounded capsule offset from it."""
    piv = add_empty(name + "_piv", pivot_loc, parent=parent)
    if round_limb:
        rad = max(0.05, min(size[0], size[1]) * 0.50)
        add_sphere(name + "_cap", (0, 0, -0.02), rad * 0.96, mat, parent=piv, segs=12, rings=8)
        add_cyl(name, offset_from_pivot, rad, size[2], mat, parent=piv)
    else:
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
        style_mode = str(info.get("style_mode") or DOMAIN_STYLE or "stylized_cartoon").lower()
        btype = str(info.get("body_type") or "standard").lower()
        hstyle = str(info.get("hair_style") or "short").lower()
        acc = str(info.get("accessory") or "none").lower()

        is_voxel = (rstyle == "blocky_voxel" or style_mode in ("pixel_voxel", "stud_plastic"))
        is_pixel = (style_mode == "pixel_voxel")
        tw = 0.88 if btype == "plump" else (0.52 if btype == "thin" else (0.80 if btype == "heroic" else 0.68))
        td = 0.54 if btype == "plump" else (0.30 if btype == "thin" else 0.36)
        arm_w = 0.30 if btype in ("plump", "heroic") else (0.21 if btype == "thin" else 0.26)
        leg_h = 0.84 if btype == "thin" else 0.78
        head_sc = 1.14 if btype == "kid" else 1.0
        b_rad = 0.0 if is_pixel else (0.025 * sc if is_voxel else 0.075 * sc)

        skin = hex_rgba(info.get("skin"), (255, 204, 153))
        hair = hex_rgba(info.get("hair"), (55, 38, 28))
        shirt = hex_rgba(info.get("shirt"), (45, 155, 185))
        pants = hex_rgba(info.get("pants"), (40, 85, 115))

        m_skin = make_mat(f"{cid}_skin", skin, rough=0.66, bump_scale=24.0, subsurface=0.14)
        m_hair = make_mat(f"{cid}_hair", hair, rough=0.72, bump_scale=32.0)
        sh_tex = info.get("shirt_texture")
        m_sleeve = make_mat(f"{cid}_sleeve", shirt, rough=0.84, bump_scale=44.0)
        m_shirt = make_tex_mat(f"{cid}_shirt", sh_tex, fallback_rgba=shirt, rough=0.84) if sh_tex else m_sleeve
        self.m_pants = make_mat(f"{cid}_pants", pants, rough=0.86, bump_scale=44.0)

        self.root = add_empty(f"char_{cid}_root", (0, 0, 0))
        self.body = add_empty(f"char_{cid}_body", (0, 0, 1.0 * sc), parent=self.root)

        m_collar = make_mat(f"{cid}_collar", (max(0.0, shirt[0] * 0.62), max(0.0, shirt[1] * 0.62), max(0.0, shirt[2] * 0.62), 1.0), rough=0.82, bump_scale=38.0)
        m_shoe = make_mat(f"{cid}_shoe", rgba((32, 34, 38)), rough=0.78, bump_scale=28.0)
        m_sole = make_mat(f"{cid}_sole", rgba((18, 19, 22)), rough=0.90)
        m_shadow = make_mat("contact_shadow", rgba((18, 20, 26)), rough=0.95)
        if REQ_ENGINE == "WORKBENCH":
            add_cyl(f"{cid}_cshadow", (0, 0, 0.015), 0.45 * sc, 0.02, m_shadow, parent=self.root)

        # Torso sculpted with chest-to-waist taper + UV-mapped layered jacket texture
        if btype == "plump" and not is_voxel:
            self.torso = add_sphere(f"{cid}_torso", (0, -0.02 * sc, 0.22 * sc), 0.42 * sc, m_shirt, parent=self.body, scale=(1.12, 1.05, 0.96), segs=22, rings=14)
        else:
            self.torso = add_box(f"{cid}_torso", (0, 0, 0.22 * sc), (tw * sc, td * sc, 0.72 * sc), m_shirt, parent=self.body, bevel=(0.0 if is_pixel else (0.025 if is_voxel else 0.065)) * sc, smooth=(not is_voxel))
            if not is_voxel:
                for v in self.torso.data.vertices:
                    t_fac = 1.04 if v.co.z > 0.0 else 0.88
                    v.co.x *= t_fac
                    v.co.y *= (1.02 if v.co.z > 0.0 else 0.90)
                b_t = self.torso.modifiers.get("bevel")
                if b_t:
                    b_t.segments = 3
        apply_box_uv(self.torso, scale=1.0)
        # Sculpted jacket collar fold around neck
        add_cyl(f"{cid}_collar", (0, 0.01 * sc, 0.54 * sc), 0.19 * sc, 0.10 * sc, m_collar, parent=self.body)
        # Sleek belt & subtle brushed metal buckle
        m_belt = make_mat(f"{cid}_belt", rgba((28, 28, 32)), rough=0.68, bump_scale=22.0)
        m_buck = make_mat(f"{cid}_buckle", rgba((186, 178, 162)), rough=0.32, metal=0.75)
        if btype == "plump" and not is_voxel:
            blt = add_cyl(f"{cid}_belt", (0, -0.02 * sc, -0.08 * sc), 0.39 * sc, 0.075 * sc, m_belt, parent=self.body)
            blt.scale = (1.12, 1.02, 1.0)
            add_box(f"{cid}_buckle", (0, -0.415 * sc, -0.08 * sc), (0.095 * sc, 0.03 * sc, 0.072 * sc), m_buck, parent=self.body, bevel=0.005 * sc)
        else:
            add_box(f"{cid}_belt", (0, 0, -0.10 * sc), ((tw * 0.94) * sc, (td * 0.96) * sc, 0.075 * sc), m_belt, parent=self.body, bevel=0.01 * sc)
            add_box(f"{cid}_buckle", (0, -(td * 0.49) * sc, -0.10 * sc), (0.092 * sc, 0.03 * sc, 0.070 * sc), m_buck, parent=self.body, bevel=0.006 * sc)
        if "cape" in acc or style_mode == "heroic_epic":
            m_cape = make_mat(f"{cid}_cape", rgba((198, 42, 42)), rough=0.7)
            add_box(f"{cid}_cape", (0, (td * 0.55 + 0.06) * sc, 0.05 * sc), (tw * 0.95 * sc, 0.06 * sc, 1.05 * sc), m_cape, parent=self.body, bevel=0.015 * sc)

        # Chest badge planes (keyframed per value)
        self.badge_planes = {}
        badge_y = (-td * 0.58 - 0.04) * sc
        for btxt, bpath in (spec.get("badge_textures") or {}).items():
            mat = make_tex_mat(f"{cid}_badge_{hash(btxt) & 0xFFFF}", bpath, emit=0.35)
            pl = add_plane(
                f"{cid}_badge_{hash(btxt) & 0xFFFF}",
                (0, badge_y, 0.28 * sc),
                (0.40 * sc, 0.20 * sc),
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
                (0, -0.48 * sc, 0.45 * sc),
                (0.62 * sc, 0.46 * sc),
                (math.radians(65), 0, 0),
                mat,
                parent=self.body,
            )
            pl.hide_render = True
            self.note_planes[nkey] = pl

        # Seamless neck + contoured head cranium + sculpted nose bridge & ears
        self.head_piv = add_empty(f"{cid}_head_piv", (0, 0, 0.58 * sc), parent=self.body)
        add_cyl(f"{cid}_neck", (0, 0, 0.03 * sc), 0.14 * sc, 0.24 * sc, m_skin, parent=self.head_piv)
        hs = sc * head_sc
        self.head = add_box(f"{cid}_head", (0, 0, 0.27 * hs), (0.45 * hs, 0.44 * hs, 0.48 * hs), m_skin, parent=self.head_piv, bevel=(0.0 if is_pixel else (0.03 if is_voxel else 0.145)) * hs, smooth=(not is_voxel))
        if not is_voxel:
            b = self.head.modifiers.get("bevel")
            if b:
                b.segments = 5
            bpy.context.view_layer.objects.active = self.head
            bpy.ops.object.modifier_apply(modifier="bevel")
        wrap_cyl_uv(self.head)

        # Sculpted nose bridge & tucked ears (subsurface scattering skin)
        m_skin_sh = make_mat(f"{cid}_skin_nose", (max(0.0, skin[0] * 0.92), max(0.0, skin[1] * 0.87), max(0.0, skin[2] * 0.85), 1.0), rough=0.64, subsurface=0.14)
        if not is_voxel:
            add_sphere(f"{cid}_nose", (0, -0.226 * hs, 0.250 * hs), 0.030 * hs, m_skin_sh, parent=self.head_piv, scale=(0.68, 0.85, 1.15), segs=12, rings=8)
            add_sphere(f"{cid}_earL", (-0.230 * hs, 0.01 * hs, 0.27 * hs), 0.048 * hs, m_skin_sh, parent=self.head_piv, scale=(0.48, 0.80, 1.12), segs=10, rings=6)
            add_sphere(f"{cid}_earR", (0.230 * hs, 0.01 * hs, 0.27 * hs), 0.048 * hs, m_skin_sh, parent=self.head_piv, scale=(0.48, 0.80, 1.12), segs=10, rings=6)

        ftex = info.get("face_textures") or {}
        self.head_shells = {}
        self.eye_objs = []
        self.brow_L = self.brow_R = self.mouth_closed = self.mouth_open = self.mouth_tongue = None
        feats = {str(f).lower() for f in (info.get("face_features") or ())}

        if ftex:
            base_me = self.head.data
            self.head.hide_render = True
            for emo, fpath in ftex.items():
                fmat = make_tex_mat(f"{cid}_hmat_{emo}", fpath, fallback_rgba=skin)
                sh = bpy.data.objects.new(f"{cid}_head_{emo}", base_me)
                sh.location = self.head.location
                sh.scale = self.head.scale
                sh.parent = self.head_piv
                sh.material_slots[0].link = "OBJECT"
                sh.material_slots[0].material = fmat
                sh.hide_render = (emo != "neutral")
                scene.collection.objects.link(sh)
                self.head_shells[emo] = sh
        else:
            # Pure fallback if no textures provided
            self.head.hide_render = False
            m_blk = make_mat("face_black", rgba((22, 22, 28)), rough=0.45)
            m_wht = make_mat("face_white", rgba((248, 250, 255)), rough=0.35)
            for side, ex in (("L", -0.092 * hs), ("R", 0.092 * hs)):
                ew = add_sphere(f"{cid}_eyeW{side}", (ex, -0.24 * hs, 0.315 * hs), 0.044 * hs, m_wht, parent=self.head_piv, scale=(0.9, 0.5, 1.0), segs=10, rings=6)
                add_sphere(f"{cid}_pup{side}", (0, -0.035 * hs, 0), 0.022 * hs, m_blk, parent=ew, segs=8, rings=6)
                self.eye_objs.append(ew)

        # Clean wrapped inked glasses stay crisp without duplicate 3D rings when face_textures is used
        if "glasses" in feats and not ftex:
            m_blk_gl = make_mat("face_black", rgba((22, 22, 28)), rough=0.45)
            for side, gx in (("L", -0.095 * hs), ("R", 0.095 * hs)):
                bpy.ops.mesh.primitive_torus_add(major_radius=0.056 * hs, minor_radius=0.010 * hs, location=(gx, -0.242 * hs, 0.258 * hs), rotation=(math.radians(90), 0, 0))
                gl = bpy.context.active_object
                gl.name = f"{cid}_glass{side}"
                gl.data.materials.append(m_blk_gl)
                gl.parent = self.head_piv
            add_box(f"{cid}_glBridge", (0, -0.242 * hs, 0.258 * hs), (0.06 * hs, 0.015 * hs, 0.015 * hs), m_blk_gl, parent=self.head_piv, bevel=0.003 * hs)

        # Hair styles + accessories (real 3D silhouette caps)
        if hstyle == "bald":
            pass  # side tufts painted cleanly on head UV map
        elif hstyle == "spiky":
            for sx in (-0.13, 0.0, 0.13):
                add_box(f"{cid}_spk_{int(sx*10)}", (sx * hs, 0.0, 0.56 * hs), (0.11 * hs, 0.13 * hs, 0.16 * hs), m_hair, parent=self.head_piv, bevel=0.02 * hs)
        elif hstyle == "long":
            add_box(f"{cid}_hair_back", (0, 0.21 * hs, 0.14 * hs), (0.48 * hs, 0.12 * hs, 0.60 * hs), m_hair, parent=self.head_piv, bevel=0.03 * hs)
        elif hstyle == "bun":
            add_sphere(f"{cid}_bun", (0, 0.18 * hs, 0.52 * hs), 0.13 * hs, m_hair, parent=self.head_piv)
        elif not any(k in acc for k in ("hat", "cap", "helmet")):
            add_box(f"{cid}_hair_cap", (0, 0.02 * hs, 0.49 * hs), (0.44 * hs, 0.43 * hs, 0.09 * hs), m_hair, parent=self.head_piv, bevel=0.035 * hs)

        if "hat" in acc or "cap" in acc:
            m_acc = make_mat(f"{cid}_acc", hex_rgba("#2b5797"), rough=0.80, bump_scale=38.0)
            if not is_voxel:
                add_sphere(f"{cid}_hat", (0, 0.01 * hs, 0.435 * hs), 0.258 * hs, m_acc, parent=self.head_piv, scale=(1.02, 1.04, 0.56), segs=18, rings=10)
                add_box(f"{cid}_hat_brim", (0, -0.22 * hs, 0.415 * hs), (0.40 * hs, 0.19 * hs, 0.032 * hs), m_acc, parent=self.head_piv, bevel=0.012 * hs)
            else:
                add_box(f"{cid}_hat", (0, 0.0, 0.515 * hs), (0.50 * hs, 0.48 * hs, 0.11 * hs), m_acc, parent=self.head_piv, bevel=0.02 * hs)
                add_box(f"{cid}_hat_brim", (0, -0.26 * hs, 0.475 * hs), (0.48 * hs, 0.22 * hs, 0.04 * hs), m_acc, parent=self.head_piv, bevel=0.01 * hs)
        elif "crown" in acc:
            m_acc = make_mat(f"{cid}_crown", rgba((240, 195, 50)), rough=0.3, metal=0.6)
            add_cyl(f"{cid}_crown", (0, 0, 0.61 * hs), 0.20 * hs, 0.16 * hs, m_acc, parent=self.head_piv)
        elif "turban" in acc:
            m_acc = make_mat(f"{cid}_turban", rgba((235, 138, 42)), rough=0.6)
            add_sphere(f"{cid}_turban", (0, 0.0, 0.56 * hs), 0.32 * hs, m_acc, parent=self.head_piv, scale=(1.05, 1.1, 0.65))
        elif "helmet" in acc:
            m_acc = make_mat(f"{cid}_helmet", rgba((210, 62, 52)), rough=0.35, metal=0.3)
            add_sphere(f"{cid}_helmet", (0, 0.0, 0.44 * hs), 0.33 * hs, m_acc, parent=self.head_piv, scale=(1.0, 1.05, 0.9))

        # 2-segment articulated arms (tucked into shoulders + wrist cuffs) and proportioned legs + boots
        round_l = not is_voxel
        aw = arm_w * (0.82 if round_l else 1.0)
        arm_off = (tw * (0.43 if not is_voxel else 0.5) + aw * 0.34) * sc
        self.arm_L = _pivot_box(f"{cid}_armL", self.body, (-arm_off, 0, 0.50 * sc), (0, 0, -0.17 * sc), (aw * sc, aw * sc, 0.34 * sc), m_sleeve, bevel=b_rad * 0.4, round_limb=round_l)
        self.arm_R = _pivot_box(f"{cid}_armR", self.body, (arm_off, 0, 0.50 * sc), (0, 0, -0.17 * sc), (aw * sc, aw * sc, 0.34 * sc), m_sleeve, bevel=b_rad * 0.4, round_limb=round_l)
        self.forearm_L = _pivot_box(f"{cid}_foreL", self.arm_L, (0, 0, -0.33 * sc), (0, 0, -0.16 * sc), (aw * 0.88 * sc, aw * 0.88 * sc, 0.32 * sc), m_sleeve, bevel=b_rad * 0.35, round_limb=round_l)
        self.forearm_R = _pivot_box(f"{cid}_foreR", self.arm_R, (0, 0, -0.33 * sc), (0, 0, -0.16 * sc), (aw * 0.88 * sc, aw * 0.88 * sc, 0.32 * sc), m_sleeve, bevel=b_rad * 0.35, round_limb=round_l)
        if round_l:
            add_cyl(f"{cid}_cuffL", (0, 0, -0.29 * sc), aw * 0.46 * sc, 0.055 * sc, m_collar, parent=self.forearm_L)
            add_cyl(f"{cid}_cuffR", (0, 0, -0.29 * sc), aw * 0.46 * sc, 0.055 * sc, m_collar, parent=self.forearm_R)
            add_sphere(f"{cid}_handL", (0, 0, -0.34 * sc), aw * 0.40 * sc, m_skin, parent=self.forearm_L, scale=(0.82, 1.0, 1.15), segs=12, rings=8)
            add_sphere(f"{cid}_handR", (0, 0, -0.34 * sc), aw * 0.40 * sc, m_skin, parent=self.forearm_R, scale=(0.82, 1.0, 1.15), segs=12, rings=8)
        else:
            add_box(f"{cid}_handL", (0, 0, -0.33 * sc), (arm_w * 0.85 * sc, arm_w * 0.85 * sc, 0.14 * sc), m_skin, parent=self.forearm_L, bevel=(0.0 if is_pixel else 0.02 * sc))
            add_box(f"{cid}_handR", (0, 0, -0.33 * sc), (arm_w * 0.85 * sc, arm_w * 0.85 * sc, 0.14 * sc), m_skin, parent=self.forearm_R, bevel=(0.0 if is_pixel else 0.02 * sc))

        # Domain-specific hand-held prop attached to right hand
        hp_kind = str(info.get("hand_prop") or "none").lower()
        if hp_kind == "pickaxe":
            m_wd = make_mat("hp_wood", rgba((124, 82, 42)), rough=0.75)
            m_dm = make_mat("hp_diamond", rgba((68, 222, 232)), rough=0.25, metal=0.4)
            add_box(f"{cid}_hshaft", (0, -0.22 * sc, -0.34 * sc), (0.06 * sc, 0.58 * sc, 0.06 * sc), m_wd, parent=self.forearm_R, bevel=0.0)
            add_box(f"{cid}_hhead", (0, -0.48 * sc, -0.34 * sc), (0.44 * sc, 0.09 * sc, 0.08 * sc), m_dm, parent=self.forearm_R, bevel=0.0)
        elif hp_kind in ("sword_staff", "wand"):
            if is_voxel:
                m_blade = make_mat("hp_px_blade", rgba((58, 62, 72)), rough=0.45, metal=0.65)
                m_guard = make_mat("hp_px_guard", rgba((42, 44, 52)), rough=0.55, metal=0.5)
                m_hilt = make_mat("hp_px_hilt", rgba((110, 74, 42)), rough=0.8)
                for si in range(7):
                    add_box(f"{cid}_swb_{si}", (0, -(0.24 + si * 0.075) * sc, -(0.34 - si * 0.045) * sc), (0.045 * sc, 0.085 * sc, 0.085 * sc), m_blade, parent=self.forearm_R, bevel=0.0)
                add_box(f"{cid}_swg", (0, -0.20 * sc, -0.36 * sc), (0.06 * sc, 0.07 * sc, 0.24 * sc), m_guard, parent=self.forearm_R, bevel=0.0)
                add_box(f"{cid}_swh", (0, -0.10 * sc, -0.40 * sc), (0.045 * sc, 0.16 * sc, 0.06 * sc), m_hilt, parent=self.forearm_R, bevel=0.0)
            else:
                m_gd = make_mat("hp_gold", rgba((238, 196, 64)), rough=0.28, metal=0.6)
                m_gem = make_mat("hp_gem", rgba((72, 218, 248)), rough=0.2, emit=0.9)
                add_cyl(f"{cid}_hwep", (0, -0.28 * sc, -0.34 * sc), 0.035 * sc, 0.72 * sc, m_gd, parent=self.forearm_R, rot=(math.radians(90), 0, 0))
                add_sphere(f"{cid}_hgem", (0, -0.66 * sc, -0.34 * sc), 0.08 * sc, m_gem, parent=self.forearm_R, segs=10, rings=6)
        elif hp_kind == "lantern":
            m_lt = make_mat("hp_lantern", rgba((255, 210, 96)), rough=0.2, emit=1.5)
            add_box(f"{cid}_hlant", (0, -0.06 * sc, -0.48 * sc), (0.16 * sc, 0.16 * sc, 0.22 * sc), m_lt, parent=self.forearm_R, bevel=0.01 * sc)
        elif hp_kind == "wrench":
            m_st = make_mat("hp_steel", rgba((178, 186, 196)), rough=0.35, metal=0.6)
            add_box(f"{cid}_hwr", (0, -0.22 * sc, -0.34 * sc), (0.07 * sc, 0.46 * sc, 0.05 * sc), m_st, parent=self.forearm_R, bevel=0.01 * sc)

        leg_x = 0.185 if btype == "plump" else 0.15
        half_leg = leg_h * 0.5
        lw_u = 0.27 if round_l else 0.30
        lw_l = 0.235 if round_l else 0.27
        self.leg_L = _pivot_box(f"{cid}_legL", self.body, (-leg_x * sc, 0, -0.13 * sc), (0, 0, -half_leg * 0.5 * sc), (lw_u * sc, (lw_u + 0.01) * sc, half_leg * sc), self.m_pants, bevel=b_rad * 0.35, round_limb=round_l)
        self.leg_R = _pivot_box(f"{cid}_legR", self.body, (leg_x * sc, 0, -0.13 * sc), (0, 0, -half_leg * 0.5 * sc), (lw_u * sc, (lw_u + 0.01) * sc, half_leg * sc), self.m_pants, bevel=b_rad * 0.35, round_limb=round_l)
        self.shin_L = _pivot_box(f"{cid}_shinL", self.leg_L, (0, 0, -half_leg * sc), (0, 0, -half_leg * 0.5 * sc), (lw_l * sc, (lw_l + 0.01) * sc, half_leg * sc), self.m_pants, bevel=b_rad * 0.3, round_limb=round_l)
        self.shin_R = _pivot_box(f"{cid}_shinR", self.leg_R, (0, 0, -half_leg * sc), (0, 0, -half_leg * 0.5 * sc), (lw_l * sc, (lw_l + 0.01) * sc, half_leg * sc), self.m_pants, bevel=b_rad * 0.3, round_limb=round_l)
        self.leg_meshes = [ch for piv in (self.leg_L, self.leg_R, self.shin_L, self.shin_R) for ch in piv.children if ch.type == "MESH"]
        for sn_s, sh_p in (("L", self.shin_L), ("R", self.shin_R)):
            add_cyl(f"{cid}_bootcuff_{sn_s}", (0, 0, -(half_leg * 0.78) * sc), (lw_l * 0.54) * sc, 0.07 * sc, m_shoe, parent=sh_p)
            add_box(f"{cid}_shoe{sn_s}", (0, -0.045 * sc, -(half_leg * 0.90) * sc), (0.25 * sc, 0.36 * sc, 0.12 * sc), m_shoe, parent=sh_p, bevel=(0.0 if is_pixel else 0.04 * sc))
            add_box(f"{cid}_sole{sn_s}", (0, -0.045 * sc, -(half_leg * 0.965) * sc), (0.265 * sc, 0.375 * sc, 0.038 * sc), m_sole, parent=sh_p, bevel=(0.0 if is_pixel else 0.01 * sc))
        self.sc = sc
        self.all_objs = [self.root, self.body, self.torso, self.head_piv, self.head, self.arm_L, self.arm_R, self.forearm_L, self.forearm_R, self.leg_L, self.leg_R, self.shin_L, self.shin_R]
        self.all_objs.extend(self.badge_planes.values())
        self.all_objs.extend(self.note_planes.values())
        self.all_objs.extend(self.head_shells.values())
        for p in (self.root, self.body, self.arm_L, self.arm_R, self.leg_L, self.leg_R, self.head_piv):
            for ch in p.children_recursive:
                if ch not in self.all_objs:
                    self.all_objs.append(ch)

    def clear_anim(self):
        for o in self.all_objs:
            o.animation_data_clear()

    def set_visible(self, vis: bool):
        hidden_set = set(self.badge_planes.values()) | set(self.note_planes.values()) | set(self.head_shells.values())
        if self.head_shells:
            hidden_set.add(self.head)
        for o in self.all_objs:
            if o in hidden_set:
                o.hide_render = True
            else:
                o.hide_render = not vis

    def apply_pose(self, frame, pos, yaw_deg, pose, emotion, badge_txt, phase, t_sec=0.0, talking=False, blink=False, note_key="", move_speed=0.0):
        sc = self.sc
        self.root.location = (pos[0], pos[1], 0.0)
        self.root.rotation_euler = (0.0, 0.0, math.radians(yaw_deg))

        if self.head_shells:
            want_face = emotion if emotion in self.head_shells else "neutral"
            if blink and "blink" in self.head_shells:
                want_face = "blink"
            elif talking and f"{emotion}_talk" in self.head_shells:
                want_face = f"{emotion}_talk"
            if want_face not in self.head_shells:
                want_face = next(iter(self.head_shells))
            for k, sh in self.head_shells.items():
                sh.hide_render = (k != want_face)
                sh.keyframe_insert("hide_render", frame=frame)
        else:
            for ew in self.eye_objs:
                ew.scale.z = 0.12 if blink else 1.0
                ew.keyframe_insert("scale", frame=frame)

        for k, pl in self.badge_planes.items():
            pl.hide_render = (k != badge_txt)
            pl.keyframe_insert("hide_render", frame=frame)

        show_note = (pose == "hold_note" and note_key in self.note_planes)
        for k, pl in self.note_planes.items():
            pl.hide_render = not (show_note and k == note_key)
            pl.keyframe_insert("hide_render", frame=frame)

        # Reset ONLY trouser mesh mats unless stone_freeze (keep shoes dark!)
        leg_mat = STONE_MAT if pose == "stone_freeze" else self.m_pants
        for lm in self.leg_meshes:
            lm.data.materials[0] = leg_mat

        bz = (1.0 + 0.015 * math.sin(t_sec * math.pi * 1.4)) * sc
        bx_rot = 0.0
        bz_rot = 0.0
        b_scale = (1.0, 1.0, 1.0)
        aL = aR = lL = lR = (0.0, 0.0, 0.0)
        faL = faR = shL = shR = (0.0, 0.0, 0.0)
        h_rot = (0.0, 0.0, 0.0)

        if pose in ("walk", "run"):
            base_hz = 2.6 if pose == "run" else 1.55
            hz = max(1.1, min(3.2, 0.75 + move_speed * 0.65)) if move_speed > 0.25 else base_hz
            amp = 0.88 if pose == "run" else 0.56
            sw = math.sin(t_sec * math.pi * 2 * hz) * amp
            bz += abs(math.cos(t_sec * math.pi * 2 * hz)) * (0.14 if pose == "run" else 0.06) * sc
            bx_rot = 0.22 if pose == "run" else 0.08
            bz_rot = sw * 0.16
            aL = (sw * 0.85, 0, math.radians(-8))
            aR = (-sw * 0.85, 0, math.radians(8))
            faL = (math.radians(-26 - 24 * max(0.0, -sw)), 0, 0)
            faR = (math.radians(-26 - 24 * max(0.0, sw)), 0, 0)
            lL = (-sw, 0, 0); lR = (sw, 0, 0)
            shL = (math.radians(max(6.0, 52.0 * max(0.0, sw))), 0, 0)
            shR = (math.radians(max(6.0, 52.0 * max(0.0, -sw))), 0, 0)
            h_rot = (-bx_rot * 0.55, math.radians(5 * math.sin(t_sec * math.pi * hz)), -bz_rot * 0.5)
        elif pose == "jump":
            if phase < 0.14:
                sq = phase / 0.14
                bz -= 0.12 * sq * sc
                b_scale = (1.0 + 0.08 * sq, 1.0 + 0.08 * sq, 1.0 - 0.14 * sq)
                lL = (math.radians(-35 * sq), 0, 0); lR = (math.radians(-35 * sq), 0, 0)
                shL = (math.radians(65 * sq), 0, 0); shR = (math.radians(65 * sq), 0, 0)
            elif phase > 0.86:
                sq = (1.0 - phase) / 0.14
                bz -= 0.10 * sq * sc
                b_scale = (1.0 + 0.09 * sq, 1.0 + 0.09 * sq, 1.0 - 0.12 * sq)
                lL = (math.radians(-28 * sq), 0, 0); lR = (math.radians(-28 * sq), 0, 0)
                shL = (math.radians(52 * sq), 0, 0); shR = (math.radians(52 * sq), 0, 0)
            else:
                arc = math.sin(((phase - 0.14) / 0.72) * math.pi)
                bz += arc * 0.98 * sc
                b_scale = (1.0 - 0.08 * arc, 1.0 - 0.08 * arc, 1.0 + 0.11 * arc)
                aL = (math.radians(-140), 0, math.radians(-15))
                aR = (math.radians(-140), 0, math.radians(15))
                faL = (math.radians(-20), 0, 0); faR = (math.radians(-20), 0, 0)
                lL = (math.radians(24), 0, 0); lR = (math.radians(-22), 0, 0)
                shL = (math.radians(38), 0, 0); shR = (math.radians(48), 0, 0)
        elif pose == "kneel":
            bz = 0.62 * sc
            bx_rot = math.radians(16)
            lL = (math.radians(-68), 0, math.radians(-8))
            shL = (math.radians(78), 0, 0)
            lR = (math.radians(14), 0, math.radians(8))
            shR = (math.radians(86), 0, 0)
            aL = (math.radians(-26), 0, math.radians(-14))
            aR = (math.radians(-26), 0, math.radians(14))
            faL = (math.radians(-38), 0, 0); faR = (math.radians(-38), 0, 0)
            h_rot = (math.radians(22), 0, 0)
        elif pose == "fallen":
            bz = 0.28 * sc
            bx_rot = math.radians(82)
            bz_rot = math.radians(10)
            aL = (math.radians(-24), 0, math.radians(-42))
            aR = (math.radians(-18), 0, math.radians(36))
            faL = (math.radians(-22), 0, 0); faR = (math.radians(-30), 0, 0)
            lL = (math.radians(-18), 0, math.radians(-12))
            lR = (math.radians(10), 0, math.radians(14))
            shL = (math.radians(24), 0, 0); shR = (math.radians(18), 0, 0)
            h_rot = (math.radians(-18), math.radians(16), 0)
        elif pose == "sit":
            bz = 0.56 * sc
            lL = (math.radians(-85), 0, 0); lR = (math.radians(-85), 0, 0)
            shL = (math.radians(82), 0, 0); shR = (math.radians(82), 0, 0)
            aL = (math.radians(-18), 0, 0); aR = (math.radians(-18), 0, 0)
            faL = (math.radians(-30), 0, 0); faR = (math.radians(-30), 0, 0)
        elif pose == "fall":
            t = min(1.0, phase * 1.6)
            bx_rot = math.radians(48 * t)
            bz = (1.0 - 0.45 * t) * sc
            b_scale = (1.0 + 0.06 * t, 1.0 + 0.06 * t, 1.0 - 0.08 * t)
            aL = (math.radians(-50 * t), 0, math.radians(-22))
            aR = (math.radians(-50 * t), 0, math.radians(22))
            lL = (math.radians(-42 * t), 0, 0); lR = (math.radians(-24 * t), 0, 0)
            shL = (math.radians(36 * t), 0, 0); shR = (math.radians(28 * t), 0, 0)
        elif pose == "climb":
            sw = math.sin(t_sec * math.pi * 3.0)
            bz += (0.25 + 0.55 * phase) * sc
            bx_rot = math.radians(12)
            bz_rot = sw * 0.08
            aL = (math.radians(-115 + 30 * sw), 0, 0)
            aR = (math.radians(-115 - 30 * sw), 0, 0)
            faL = (math.radians(-45), 0, 0); faR = (math.radians(-45), 0, 0)
            lL = (math.radians(-42 - 26 * sw), 0, 0)
            lR = (math.radians(-42 + 26 * sw), 0, 0)
            shL = (math.radians(58), 0, 0); shR = (math.radians(58), 0, 0)
            h_rot = (math.radians(-16), 0, 0)
        elif pose == "sneak":
            sw = math.sin(t_sec * math.pi * 2.2) * 0.36
            bz = 0.86 * sc + abs(math.cos(t_sec * math.pi * 2.2)) * 0.04 * sc
            bx_rot = math.radians(24)
            bz_rot = sw * 0.16
            aL = (math.radians(-22) + sw, 0, math.radians(-10))
            aR = (math.radians(-22) - sw, 0, math.radians(10))
            faL = (math.radians(-38), 0, 0); faR = (math.radians(-38), 0, 0)
            lL = (math.radians(-34) - sw, 0, 0); lR = (math.radians(-34) + sw, 0, 0)
            shL = (math.radians(48), 0, 0); shR = (math.radians(48), 0, 0)
            h_rot = (math.radians(-16), math.radians(10 * math.sin(t_sec * 2.0)), -bz_rot * 0.5)
        elif pose == "look_scope":
            aL = (math.radians(-58), 0, math.radians(18))
            aR = (math.radians(-58), 0, math.radians(-18))
            faL = (math.radians(-56), 0, 0); faR = (math.radians(-56), 0, 0)
            h_rot = (math.radians(8), math.radians(8 * math.sin(t_sec * 1.4)), 0)
        elif pose == "pull_lever":
            pull = math.sin(min(1.0, phase * 1.3) * math.pi * 0.5)
            bx_rot = math.radians(-22 * pull)
            aL = (math.radians(-52 + 28 * pull), 0, math.radians(12))
            aR = (math.radians(-52 + 28 * pull), 0, math.radians(-12))
            faL = (math.radians(-32), 0, 0); faR = (math.radians(-32), 0, 0)
        elif pose == "hold_note":
            aL = (math.radians(-42), 0, math.radians(16))
            aR = (math.radians(-42), 0, math.radians(-16))
            faL = (math.radians(-48), 0, 0); faR = (math.radians(-48), 0, 0)
            h_rot = (math.radians(14), 0, 0)
        elif pose == "ride_bike":
            sw = math.sin(t_sec * math.pi * 4.5) * 0.35
            bz = 0.80 * sc + abs(sw) * 0.04 * sc
            bx_rot = math.radians(16)
            aL = (math.radians(-48), 0, math.radians(-10))
            aR = (math.radians(-48), 0, math.radians(10))
            faL = (math.radians(-32), 0, 0); faR = (math.radians(-32), 0, 0)
            lL = (math.radians(-58) + sw, 0, 0)
            lR = (math.radians(-58) - sw, 0, 0)
            shL = (math.radians(74) - sw * 0.6, 0, 0)
            shR = (math.radians(74) + sw * 0.6, 0, 0)
            h_rot = (math.radians(-10), math.radians(6 * math.sin(t_sec * 3.0)), 0)
        elif pose == "cheer":
            hop = abs(math.sin(t_sec * math.pi * 3.2)) * 0.25 * sc
            bz += hop
            b_scale = (0.96, 0.96, 1.06) if hop > 0.1 else (1.04, 1.04, 0.95)
            aL = (math.radians(-135), 0, math.radians(-18))
            aR = (math.radians(-135), 0, math.radians(18))
            faL = (math.radians(-22), 0, 0); faR = (math.radians(-22), 0, 0)
            h_rot = (math.radians(-8), 0, 0)
        elif pose == "handstand":
            bx_rot = math.radians(180)
            sw = math.sin(t_sec * math.pi * 3.0) * 0.35
            bz = 1.45 * sc + abs(math.cos(t_sec * math.pi * 3.0)) * 0.06 * sc
            aL = (math.radians(-170) + sw, 0, 0)
            aR = (math.radians(-170) - sw, 0, 0)
        elif pose == "wave":
            wv = math.sin(t_sec * math.pi * 4.5) * 0.45
            aR = (math.radians(-115), 0, math.radians(20))
            faR = (math.radians(-35), 0, wv)
            h_rot = (0, math.radians(6 * math.sin(t_sec * math.pi * 3.0)), 0)
        elif pose == "point":
            aR = (math.radians(-78), 0, math.radians(8))
            faR = (math.radians(-12), 0, 0)
            h_rot = (math.radians(-6), 0, 0)
        elif pose == "idle_talk":
            bob = math.sin(t_sec * math.pi * 2.5) * 0.03 * sc
            bz += bob
            bz_rot = math.radians(4 * math.sin(t_sec * math.pi * 1.6))
            aL = (math.radians(-10 + 10 * math.sin(t_sec * math.pi * 2.5)), 0, math.radians(-6))
            aR = (math.radians(-18 - 12 * math.sin(t_sec * math.pi * 2.5)), 0, math.radians(6))
            faL = (math.radians(-24 - 14 * math.sin(t_sec * math.pi * 2.5)), 0, 0)
            faR = (math.radians(-34 + 16 * math.sin(t_sec * math.pi * 2.5)), 0, 0)
            h_rot = (math.radians(5 * math.sin(t_sec * math.pi * 2.0)), math.radians(7 * math.sin(t_sec * math.pi * 1.2)), 0)

        self.body.location = (0, 0, bz)
        self.body.rotation_euler = (bx_rot, 0, bz_rot)
        self.body.scale = b_scale
        self.arm_L.rotation_euler = aL
        self.arm_R.rotation_euler = aR
        self.forearm_L.rotation_euler = faL
        self.forearm_R.rotation_euler = faR
        self.leg_L.rotation_euler = lL
        self.leg_R.rotation_euler = lR
        self.shin_L.rotation_euler = shL
        self.shin_R.rotation_euler = shR
        self.head_piv.rotation_euler = h_rot

        for obj in (self.root, self.body, self.arm_L, self.arm_R, self.forearm_L, self.forearm_R, self.leg_L, self.leg_R, self.shin_L, self.shin_R, self.head_piv):
            obj.keyframe_insert("location", frame=frame)
            obj.keyframe_insert("rotation_euler", frame=frame)
        self.body.keyframe_insert("scale", frame=frame)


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
_GLB_ROLE_MATS = {}


def _glb_fallback_color(filename: str) -> tuple[str, tuple[float, float, float, float]]:
    fn = filename.lower()
    if "tree" in fn:
        return "foliage", rgba((62, 142, 58))
    if "cloud" in fn:
        return "skycloud", rgba((244, 248, 255))
    if "fountain" in fn:
        return "stone", rgba((196, 188, 174))
    if "lamp" in fn:
        return "metal", rgba((56, 62, 72))
    if "flag" in fn:
        return "accent", rgba((222, 68, 52))
    if "vehicle" in fn:
        return "vehicle", rgba((58, 128, 208))
    if "building_a" in fn:
        return "wall", rgba((216, 152, 98))
    if "building_b" in fn:
        return "wall", rgba((192, 114, 92))
    if "building_c" in fn:
        return "wall", rgba((154, 172, 194))
    return "wall", rgba((204, 186, 156))


def _sync_glb_materials(mesh_data, filename: str):
    """Fix missing external Textures/colormap.png references so GLBs NEVER render magenta."""
    role, col = _glb_fallback_color(filename)
    mats = getattr(mesh_data, "materials", None) or []
    for i, mat in enumerate(mats):
        if not mat:
            continue
        mat = mat.copy()
        mat.name = f"glb_{filename[:-4]}_{i}"
        mats[i] = mat
        _MATS[f"glb_{role}_{mat.name}"] = mat
        _GLB_ROLE_MATS[mat.name] = role
        nt = getattr(mat, "node_tree", None)
        has_missing_tex = False
        if nt:
            for node in list(nt.nodes):
                if node.type == "TEX_IMAGE":
                    im = node.image
                    fp = bpy.path.abspath(im.filepath) if (im and im.filepath) else ""
                    if not im or (not im.has_data and (not fp or not os.path.exists(fp))):
                        has_missing_tex = True
                        nt.nodes.remove(node)
            bsdf = nt.nodes.get("Principled BSDF")
            if bsdf and "Base Color" in bsdf.inputs:
                if has_missing_tex or not bsdf.inputs["Base Color"].is_linked:
                    bsdf.inputs["Base Color"].default_value = col
                    mat.diffuse_color = col
                else:
                    mat.diffuse_color = tuple(bsdf.inputs["Base Color"].default_value)
        else:
            mat.diffuse_color = col


def _load_glb_parts(filename: str):
    if filename in _GLB_CACHE:
        return _GLB_CACHE[filename]
    fpath = filename if os.path.isabs(filename) else (os.path.join(ASSETS_DIR, filename) if ASSETS_DIR else "")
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
    is_external = os.path.isabs(filename)
    for o in meshes:
        if not is_external:
            _sync_glb_materials(o.data, filename)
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
    m_cld = make_mat("sky_cloud_soft", rgba((246, 250, 255)), rough=0.85)
    is_blocky = (DOMAIN_SET.get("sky_style") == "blocky_voxel" or DOMAIN_STYLE == "pixel_voxel")
    for idx, (cx, cy, cz, sc) in enumerate(((-9.5, 22.0, 8.8, 1.3), (2.2, 25.0, 10.2, 1.5), (10.5, 21.0, 8.5, 1.2))):
        if is_blocky:
            add_box(f"cld_{idx}", (cx, cy, cz), (3.8 * sc, 2.2 * sc, 0.7 * sc), m_cld, parent=root, bevel=0)
            add_box(f"cldb_{idx}", (cx + 0.6 * sc, cy, cz + 0.45 * sc), (2.0 * sc, 1.6 * sc, 0.6 * sc), m_cld, parent=root, bevel=0)
        else:
            add_sphere(f"cld_{idx}", (cx, cy, cz), sc, m_cld, parent=root, scale=(1.9, 0.8, 0.65), segs=12, rings=8)


def _build_domain_piece(root, piece: dict, idx: int):
    kind = str(piece.get("kind") or "market_stall").lower()
    x = float(piece.get("x", 4.0))
    y = float(piece.get("y", 7.0))
    sc = max(0.6, min(1.8, float(piece.get("scale", 1.0))))
    rz = math.radians(float(piece.get("rot_z", 0.0)))
    col_hex = piece.get("color") or "#d99b52"
    piv = add_empty(f"dpiece_{idx}_{kind}", (x, y, 0.0), parent=root)
    piv.rotation_euler = (0.0, 0.0, rz)
    piv.scale = (sc, sc, sc)

    m_col = make_mat(f"dp_col_{idx}_{col_hex}", hex_rgba(col_hex), rough=0.68)
    m_wood = _env_tex_mat("pixel_wood" if DOMAIN_STYLE == "pixel_voxel" else "wood_planks", rgba((132, 88, 52)), rough=0.78)
    m_stone = _env_tex_mat("pixel_stone" if DOMAIN_STYLE == "pixel_voxel" else "concrete_bunker", rgba((142, 146, 152)), rough=0.82)
    m_dark = make_mat(f"dp_dark_{idx}", rgba((42, 46, 56)), rough=0.7)
    m_gold = make_mat(f"dp_gold_{idx}", rgba((238, 192, 62)), rough=0.35, metal=0.5)
    m_glow = make_mat(f"dp_glow_{idx}_{col_hex}", hex_rgba(col_hex, (70, 220, 255)), rough=0.2, emit=1.2)
    m_sign = _env_tex_mat("sign_board", rgba((238, 224, 188)), rough=0.55, emit=0.22)

    if kind == "voxel_house":
        b1 = add_box(f"vh_w_{idx}", (0, 0, 1.5), (3.8, 3.4, 3.0), m_wood, parent=piv, bevel=0)
        apply_box_uv(b1, scale=1.5)
        add_box(f"vh_r1_{idx}", (0, 0, 3.25), (4.3, 3.9, 0.55), m_stone, parent=piv, bevel=0)
        add_box(f"vh_r2_{idx}", (0, 0, 3.75), (3.1, 2.8, 0.50), m_stone, parent=piv, bevel=0)
        add_box(f"vh_dr_{idx}", (0, -1.72, 0.95), (1.0, 0.12, 1.9), m_dark, parent=piv, bevel=0)
        add_box(f"vh_wn_{idx}", (1.1, -1.72, 1.8), (0.85, 0.12, 0.85), make_mat("vw_lit", rgba((248, 224, 140)), emit=0.8), parent=piv, bevel=0)
    elif kind == "voxel_tree":
        m_leaf = _env_tex_mat("pixel_leaves", hex_rgba(col_hex, (62, 142, 56)), rough=0.82)
        tr = add_box(f"vt_tr_{idx}", (0, 0, 1.3), (0.65, 0.65, 2.6), m_wood, parent=piv, bevel=0)
        apply_box_uv(tr, scale=1.0)
        for cz, cw in ((2.7, 2.7), (3.45, 2.1), (4.05, 1.25)):
            lf = add_box(f"vt_lf_{idx}_{int(cz*10)}", (0, 0, cz), (cw, cw, 0.85), m_leaf, parent=piv, bevel=0)
            apply_box_uv(lf, scale=1.2)
    elif kind == "obby_platform":
        m_stud = _env_tex_mat("stud_plastic", hex_rgba(col_hex, (44, 184, 232)), rough=0.38)
        for st, (ox, oy, oz) in enumerate(((0, 0, 0.55), (-1.2, 0.9, 1.35), (1.1, 1.7, 2.15))):
            pl = add_box(f"ob_{idx}_{st}", (ox, oy, oz), (1.6, 1.4, 0.45), m_stud, parent=piv, bevel=0.02)
            apply_box_uv(pl, scale=1.0)
    elif kind == "neon_portal":
        add_box(f"np_L_{idx}", (-1.45, 0, 1.85), (0.45, 0.55, 3.7), m_dark, parent=piv, bevel=0.04)
        add_box(f"np_R_{idx}", (1.45, 0, 1.85), (0.45, 0.55, 3.7), m_dark, parent=piv, bevel=0.04)
        add_box(f"np_T_{idx}", (0, 0, 3.65), (3.4, 0.65, 0.5), m_dark, parent=piv, bevel=0.04)
        add_box(f"np_C_{idx}", (0, 0, 1.85), (2.4, 0.14, 3.1), m_glow, parent=piv, bevel=0)
    elif kind == "bank_vault":
        add_box(f"bv_w_{idx}", (0, 0, 2.2), (6.2, 2.4, 4.4), m_stone, parent=piv, bevel=0.05)
        add_cyl(f"bv_d_{idx}", (0, -1.25, 1.75), 1.45, 0.28, m_dark, parent=piv, rot=(math.radians(90), 0, 0))
        add_cyl(f"bv_k_{idx}", (0, -1.42, 1.75), 0.42, 0.16, m_gold, parent=piv, rot=(math.radians(90), 0, 0))
        add_plane(f"bv_sg_{idx}", (0, -1.24, 3.7), (2.6, 0.9), (math.radians(90), 0, 0), m_sign, parent=piv)
    elif kind == "market_stall":
        m_wall = _env_tex_mat("terracotta_plaster", hex_rgba(col_hex, (232, 148, 72)), rough=0.78)
        m_awn = make_mat(f"awn_{idx}", rgba((224, 62, 54)), rough=0.65)
        b_cnt = add_box(f"ms_cnt_{idx}", (0, -0.35, 0.52), (3.0, 1.1, 1.04), m_wood, parent=piv, bevel=0.03)
        apply_box_uv(b_cnt, scale=1.2)
        b_bk = add_box(f"ms_bk_{idx}", (0, 0.85, 1.5), (3.1, 0.5, 3.0), m_wall, parent=piv, bevel=0.04)
        apply_box_uv(b_bk, scale=1.2)
        for px in (-1.38, 1.38):
            add_cyl(f"ms_p_{idx}_{int(px*10)}", (px, -0.78, 1.4), 0.08, 2.8, m_wood, parent=piv)
        rf = add_box(f"ms_rf_{idx}", (0, -0.05, 2.88), (3.3, 2.1, 0.25), m_awn, parent=piv, bevel=0.04)
        rf.rotation_euler = (math.radians(14), 0, 0)
        add_plane(f"ms_sg_{idx}", (0, -0.92, 2.45), (2.2, 0.8), (math.radians(90), 0, 0), m_sign, parent=piv)
    elif kind == "dome_building":
        m_wall = _env_tex_mat("terracotta_plaster", hex_rgba(col_hex, (238, 194, 120)), rough=0.76)
        bd = add_box(f"db_b_{idx}", (0, 0, 1.9), (4.4, 3.8, 3.8), m_wall, parent=piv, bevel=0.06)
        apply_box_uv(bd, scale=1.4)
        add_sphere(f"db_dm_{idx}", (0, 0, 3.85), 1.65, m_col, parent=piv, scale=(1.1, 1.0, 0.78), segs=18, rings=10)
        add_box(f"db_dr_{idx}", (0, -1.92, 1.05), (1.15, 0.14, 2.1), m_dark, parent=piv, bevel=0.04)
    elif kind == "palace_arch":
        for px in (-2.4, 2.4):
            add_cyl(f"pa_p_{idx}_{int(px*10)}", (px, 0, 2.1), 0.42, 4.2, m_col, parent=piv)
        add_box(f"pa_bm_{idx}", (0, 0, 4.35), (6.0, 1.1, 0.7), m_col, parent=piv, bevel=0.05)
        add_sphere(f"pa_cr_{idx}", (0, 0, 5.25), 1.15, m_gold, parent=piv, scale=(1.2, 0.7, 0.85), segs=16, rings=10)
    elif kind in ("sakura_tree", "palm_tree"):
        tr_col = rgba((98, 66, 46))
        m_tr = make_mat(f"tr_w_{idx}", tr_col, rough=0.85)
        add_cyl(f"tr_c_{idx}", (0, 0, 1.45), 0.24, 2.9, m_tr, parent=piv)
        lf_rgba = rgba((244, 152, 186)) if kind == "sakura_tree" else rgba((64, 156, 58))
        m_lf = make_mat(f"tr_lf_{idx}_{kind}", lf_rgba, rough=0.72)
        for ox, oy, oz, rad in ((-0.7, 0.0, 3.0, 1.05), (0.75, 0.2, 3.1, 1.0), (0.0, -0.3, 3.55, 1.15)):
            add_sphere(f"lf_{idx}_{int(ox*10)}", (ox, oy, oz), rad, m_lf, parent=piv, scale=(1.15, 1.05, 0.78), segs=14, rings=8)
    elif kind == "cyber_tower":
        m_nd = _env_tex_mat("neon_grid", rgba((28, 36, 56)), rough=0.45)
        tw = add_box(f"ct_b_{idx}", (0, 0, 4.8), (3.4, 3.4, 9.6), m_nd, parent=piv, bevel=0.05)
        apply_box_uv(tw, scale=1.8)
        add_box(f"ct_rg_{idx}", (0, 0, 8.6), (3.7, 3.7, 0.25), m_glow, parent=piv, bevel=0)
        add_cyl(f"ct_sp_{idx}", (0, 0, 10.8), 0.12, 2.6, m_glow, parent=piv)
    elif kind in ("torch_pillar", "redstone_lamp"):
        add_box(f"tp_b_{idx}", (0, 0, 1.1), (0.72, 0.72, 2.2), m_stone, parent=piv, bevel=0.02 if DOMAIN_STYLE != "pixel_voxel" else 0)
        add_box(f"tp_g_{idx}", (0, 0, 2.45), (0.62, 0.62, 0.55), m_glow, parent=piv, bevel=0)
    else:  # wooden_fence
        for fx in (-1.2, 0.0, 1.2):
            add_box(f"wf_p_{idx}_{int(fx*10)}", (fx, 0, 0.65), (0.22, 0.22, 1.3), m_wood, parent=piv, bevel=0)
        add_box(f"wf_r1_{idx}", (0, 0, 0.45), (2.7, 0.14, 0.16), m_wood, parent=piv, bevel=0)
        add_box(f"wf_r2_{idx}", (0, 0, 0.95), (2.7, 0.14, 0.16), m_wood, parent=piv, bevel=0)


def _inject_box_pbr(mat, pbr: dict, is_ground: bool = False):
    """Layer Poly Haven CC0 Diffuse/Roughness PBR maps (plus wet puddles on ground) over a sand3d material via tri-planar BOX mapping."""
    nt = getattr(mat, "node_tree", None)
    if not nt:
        return
    bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if not bsdf:
        return
    texc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (0.28, 0.28, 0.28) if is_ground else (0.34, 0.34, 0.34)
    nt.links.new(texc.outputs["Object"], mp.inputs["Vector"])

    dim = load_image(pbr.get("diffuse", ""))
    if dim:
        dtex = nt.nodes.new("ShaderNodeTexImage")
        dtex.image = dim
        dtex.projection = "BOX"
        dtex.projection_blend = 0.25
        nt.links.new(mp.outputs["Vector"], dtex.inputs["Vector"])
        existing_link = next((lk for lk in bsdf.inputs["Base Color"].links), None)
        if existing_link:
            mx = nt.nodes.new("ShaderNodeMix")
            mx.data_type = "RGBA"
            mx.blend_type = "MULTIPLY"
            mx.inputs[0].default_value = 0.72
            nt.links.new(existing_link.from_socket, mx.inputs[6])
            nt.links.new(dtex.outputs["Color"], mx.inputs[7])
            nt.links.new(mx.outputs[2], bsdf.inputs["Base Color"])
        else:
            nt.links.new(dtex.outputs["Color"], bsdf.inputs["Base Color"])

    rim = load_image(pbr.get("roughness", ""))
    if rim:
        rim.colorspace_settings.name = "Non-Color"
        rtex = nt.nodes.new("ShaderNodeTexImage")
        rtex.image = rim
        rtex.projection = "BOX"
        rtex.projection_blend = 0.25
        nt.links.new(mp.outputs["Vector"], rtex.inputs["Vector"])
        if is_ground:
            puddle_ns = nt.nodes.new("ShaderNodeTexNoise")
            puddle_ns.inputs["Scale"].default_value = 0.42
            puddle_ns.inputs["Detail"].default_value = 4.0
            mr = nt.nodes.new("ShaderNodeMapRange")
            mr.inputs["From Min"].default_value = 0.42
            mr.inputs["From Max"].default_value = 0.56
            mr.inputs["To Min"].default_value = 0.05
            mr.inputs["To Max"].default_value = 1.0
            nt.links.new(texc.outputs["Object"], puddle_ns.inputs["Vector"])
            nt.links.new(puddle_ns.outputs["Fac"], mr.inputs["Value"])
            rmix = nt.nodes.new("ShaderNodeMath")
            rmix.operation = "MULTIPLY"
            nt.links.new(rtex.outputs["Color"], rmix.inputs[0])
            nt.links.new(mr.outputs["Result"], rmix.inputs[1])
            nt.links.new(rmix.outputs["Value"], bsdf.inputs["Roughness"])
        else:
            nt.links.new(rtex.outputs["Color"], bsdf.inputs["Roughness"])

    if not bsdf.inputs["Normal"].is_linked:
        bp = nt.nodes.new("ShaderNodeBump")
        bp.inputs["Strength"].default_value = 0.34
        bp.inputs["Distance"].default_value = 0.04
        if dim:
            nt.links.new(dtex.outputs["Color"], bp.inputs["Height"])
        else:
            ns = nt.nodes.new("ShaderNodeTexNoise")
            ns.inputs["Scale"].default_value = 26.0
            ns.inputs["Detail"].default_value = 6.0
            nt.links.new(mp.outputs["Vector"], ns.inputs["Vector"])
            nt.links.new(ns.outputs["Fac"], bp.inputs["Height"])
        nt.links.new(bp.outputs["Normal"], bsdf.inputs["Normal"])


def _place_world_glb(fpath: str, parent) -> bool:
    """Import a sand3d metric world GLB (1:1 meters) and layer Poly Haven PBR + wet puddles cleanly."""
    if not fpath or not os.path.exists(fpath):
        return False
    before = set(bpy.data.objects)
    try:
        bpy.ops.import_scene.gltf(filepath=fpath)
    except Exception as e:  # noqa: BLE001
        print(f"[blender_story] sand3d world import failed: {str(e)[:120]}")
        return False
    new_objs = [o for o in bpy.data.objects if o not in before]
    piv = add_empty("sand3d_world_root", (0, 0, 0), parent=parent)
    pbr_all = spec.get("pbr_textures") or {}
    px_grass = (spec.get("env_textures") or {}).get("pixel_grass") if DOMAIN_STYLE == "pixel_voxel" else None
    seen_mats = set()
    for o in new_objs:
        if o.parent is None:
            o.parent = piv
        if o.type == "MESH" and REQ_ENGINE != "WORKBENCH":
            oname = o.name.lower()
            is_ground = any(k in oname for k in ("ground", "terrain", "road", "soil"))
            is_wall = any(k in oname for k in ("ruin", "wall", "arch", "pil", "house", "tower", "vault", "bunker"))
            target_pbr = None if DOMAIN_STYLE == "pixel_voxel" else (pbr_all.get("ground") if is_ground else (pbr_all.get("wall") if is_wall else None))
            for ms in o.material_slots:
                m = ms.material
                if not m or not getattr(m, "use_nodes", False):
                    continue
                if px_grass and is_ground:
                    m = m.copy()
                    ms.material = m
                    nt_m = m.node_tree
                    bsdf_m = next((n for n in nt_m.nodes if n.type == "BSDF_PRINCIPLED"), None)
                    pim = load_image(px_grass)
                    if bsdf_m and pim:
                        texc = nt_m.nodes.new("ShaderNodeTexCoord")
                        mp = nt_m.nodes.new("ShaderNodeMapping")
                        mp.inputs["Scale"].default_value = (0.55, 0.55, 0.55)
                        ptex = nt_m.nodes.new("ShaderNodeTexImage")
                        ptex.image = pim
                        ptex.projection = "BOX"
                        ptex.interpolation = "Closest"
                        nt_m.links.new(texc.outputs["Object"], mp.inputs["Vector"])
                        nt_m.links.new(mp.outputs["Vector"], ptex.inputs["Vector"])
                        nt_m.links.new(ptex.outputs["Color"], bsdf_m.inputs["Base Color"])
                        bsdf_m.inputs["Roughness"].default_value = 0.92
                elif target_pbr and (is_ground or is_wall):
                    m = m.copy()
                    ms.material = m
                    _inject_box_pbr(m, target_pbr, is_ground=is_ground)
                elif m.name not in seen_mats and DOMAIN_STYLE != "pixel_voxel":
                    seen_mats.add(m.name)
                    bsdf = next((n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
                    if bsdf and not bsdf.inputs["Normal"].is_linked:
                        texc = m.node_tree.nodes.new("ShaderNodeTexCoord")
                        ns = m.node_tree.nodes.new("ShaderNodeTexNoise")
                        ns.inputs["Scale"].default_value = 26.0
                        ns.inputs["Detail"].default_value = 6.0
                        bp = m.node_tree.nodes.new("ShaderNodeBump")
                        bp.inputs["Strength"].default_value = 0.24
                        bp.inputs["Distance"].default_value = 0.035
                        m.node_tree.links.new(texc.outputs["Object"], ns.inputs["Vector"])
                        m.node_tree.links.new(ns.outputs["Fac"], bp.inputs["Height"])
                        m.node_tree.links.new(bp.outputs["Normal"], bsdf.inputs["Normal"])
    print(f"[blender_story] sand3d world loaded ({len(new_objs)} objects)")
    return True


def _env_tex_mat(key: str, fallback_rgba, rough=0.82, emit=0.0):
    mkey = f"envtex_{key}"
    if mkey in _MATS:
        return _MATS[mkey]
    ep = (spec.get("env_textures") or {}).get(key)
    ext = "CLIP" if key == "sign_board" else "REPEAT"
    pbr_all = spec.get("pbr_textures") or {}
    pbr = None
    if DOMAIN_STYLE not in ("pixel_voxel", "stud_plastic"):
        if any(k in key for k in ("asphalt", "cobble", "concrete", "grass")):
            pbr = pbr_all.get("ground")
        elif any(k in key for k in ("wall", "terracotta", "building", "plaster")):
            pbr = pbr_all.get("wall")
    if pbr and pbr.get("diffuse") and os.path.exists(pbr["diffuse"]):
        m = make_tex_mat(
            mkey, pbr["diffuse"], fallback_rgba=fallback_rgba, emit=emit, extension=ext, rough=rough,
            normal_path=pbr.get("normal", ""), rough_path=pbr.get("roughness", ""),
        )
    elif ep:
        m = make_tex_mat(mkey, ep, fallback_rgba=fallback_rgba, emit=emit, extension=ext, rough=rough)
    else:
        m = make_mat(mkey, fallback_rgba, rough=rough, emit=emit, bump_scale=18.0)
    _MATS[mkey] = m
    return m


def build_env(name):
    if name in _ENV_ROOTS:
        return _ENV_ROOTS[name]
    root = add_empty(f"env_{name}")
    has_s3d = False

    if name == "park_hill":
        m_grass = make_mat("grass", rgba((62, 118, 52)), rough=0.9)
        m_path = _env_tex_mat("asphalt_city", rgba((120, 108, 90)), rough=0.92)
        m_water = make_mat("water", rgba((55, 145, 220)), rough=0.15)
        m_bunk = _env_tex_mat("concrete_bunker", rgba((142, 138, 126)), rough=0.88)
        m_sign = _env_tex_mat("sign_board", rgba((212, 196, 162)), rough=0.6, emit=0.25)
        m_bulb = make_mat("bunk_bulb", rgba((255, 228, 155)), rough=0.2, emit=1.6)
        add_box("ground", (0, 2, -0.25), (44, 44, 0.5), m_grass, parent=root, bevel=0)
        p = add_box("path", (0, 1, 0.02), (3.4, 28, 0.05), m_path, parent=root, bevel=0)
        apply_box_uv(p, scale=2.5)
        add_box("river", (0, 15.5, 0.04), (44, 5.0, 0.08), m_water, parent=root, bevel=0)
        # Concrete shelter doorway portal + sign + overhead warm light at y=7.5
        portal = add_box("bunker_wall", (0, 8.2, 2.1), (9.5, 1.4, 4.2), m_bunk, parent=root, bevel=0.05)
        apply_box_uv(portal, scale=1.8)
        door = add_box("bunker_door", (0, 7.45, 1.35), (2.4, 0.2, 2.7), make_mat("door_steel", rgba((56, 62, 68)), rough=0.5, metal=0.4), parent=root, bevel=0.03)
        add_plane("bunker_sign", (0, 7.44, 3.35), (1.9, 0.85), (math.radians(90), 0, 0), m_sign, parent=root)
        add_sphere("portal_lamp", (0, 7.1, 4.0), 0.22, m_bulb, parent=root, segs=10, rings=6)
        _place_glb("fountain.glb", root, (3.2, 4.8, 0.0), height=2.1)
        for tx, ty, sc in [(-4.2, 5.2, 3.4), (4.4, 5.6, 3.8), (-4.8, 10.5, 4.2), (4.8, 11.0, 3.8)]:
            if not _place_glb("trees_tall.glb" if sc > 3.6 else "trees.glb", root, (tx, ty, 0), height=sc):
                _make_tree(root, (tx, ty, 0), sc / 3.0, pine=True)
        _add_sky_clouds(root)
    elif name == "indoor_room":
        m_floor = _env_tex_mat("concrete_bunker", rgba((124, 118, 108)), rough=0.85)
        m_arch = _env_tex_mat("corrugated_metal", rgba((112, 118, 124)), rough=0.65)
        m_wood = _env_tex_mat("wood_planks", rgba((118, 78, 44)), rough=0.72)
        m_rug = make_mat("rug", rgba((162, 58, 52)), rough=0.9)
        m_bulb = make_mat("str_bulb", rgba((255, 224, 148)), rough=0.2, emit=1.8)
        m_wire = make_mat("str_wire", rgba((28, 30, 34)), rough=0.8)
        fl = add_box("floor", (0, 6.5, -0.15), (14, 28, 0.3), m_floor, parent=root, bevel=0)
        apply_box_uv(fl, scale=3.2)
        add_box("rug", (0, 2.5, 0.02), (4.8, 12.0, 0.04), m_rug, parent=root, bevel=0.01)
        wb = add_box("wall_back", (0, 18.5, 2.4), (12, 0.4, 4.8), m_arch, parent=root, bevel=0)
        apply_box_uv(wb, scale=2.4)
        # Sloped Quonset corrugated side walls & overhead ceiling panels spanning 24m hallway
        wL = add_box("wall_L", (-4.4, 7.0, 2.0), (0.35, 24.0, 4.0), m_arch, parent=root, bevel=0)
        wL.rotation_euler = (0, math.radians(14), 0); apply_box_uv(wL, scale=3.6)
        wR = add_box("wall_R", (4.4, 7.0, 2.0), (0.35, 24.0, 4.0), m_arch, parent=root, bevel=0)
        wR.rotation_euler = (0, math.radians(-14), 0); apply_box_uv(wR, scale=3.6)
        rfL = add_box("roof_L", (-2.1, 7.0, 4.35), (4.6, 24.0, 0.3), m_arch, parent=root, bevel=0)
        rfL.rotation_euler = (0, math.radians(32), 0); apply_box_uv(rfL, scale=3.6)
        rfR = add_box("roof_R", (2.1, 7.0, 4.35), (4.6, 24.0, 0.3), m_arch, parent=root, bevel=0)
        rfR.rotation_euler = (0, math.radians(-32), 0); apply_box_uv(rfR, scale=3.6)
        tbl = add_box("table", (-2.1, 2.4, 0.45), (1.8, 1.2, 0.9), m_wood, parent=root, bevel=0.03)
        apply_box_uv(tbl, scale=1.5)
        bunk = add_box("bunk", (2.4, 6.2, 0.8), (1.4, 2.6, 1.6), m_wood, parent=root, bevel=0.03)
        apply_box_uv(bunk, scale=1.5)
        tbl2 = add_box("table2", (-2.3, 10.2, 0.45), (1.8, 1.4, 0.9), m_wood, parent=root, bevel=0.03)
        apply_box_uv(tbl2, scale=1.5)
        for wy in (2.2, 6.8, 11.4, 16.0):
            for bx in (-1.8, 0.0, 1.8):
                add_sphere(f"bulb_{int(wy)}_{int(bx*10)}", (bx, wy, 3.35 - abs(bx) * 0.12), 0.11, m_bulb, parent=root, segs=8, rings=6)
            add_box(f"wire_{int(wy)}", (0, wy, 3.42), (5.2, 0.03, 0.03), m_wire, parent=root, bevel=0)
        if REQ_ENGINE != "WORKBENCH":
            for ly in (2.0, 10.0):
                ipl = bpy.data.lights.new(f"indoor_bulb_pt_{int(ly)}", "POINT")
                ipl.energy = 140.0
                ipl.color = (1.0, 0.86, 0.65)
                ipo = bpy.data.objects.new(f"indoor_bulb_pt_{int(ly)}", ipl)
                ipo.location = (0.0, ly, 3.15)
                ipo.parent = root
                scene.collection.objects.link(ipo)
    elif name == "temple_courtyard":
        m_stone = make_mat("temple_stone", rgba((176, 152, 120)), rough=0.82)
        m_pillar = make_mat("pillar", rgba((196, 134, 72)), rough=0.65)
        m_gold = make_mat("temple_gold", rgba((235, 188, 65)), rough=0.35, metal=0.5)
        add_box("floor", (0, 2, -0.25), (36, 36, 0.5), m_stone, parent=root, bevel=0)
        add_box("shrine", (0, 7.5, 1.5), (5.0, 3.0, 3.0), m_pillar, parent=root, bevel=0.05)
        add_box("shrine_top", (0, 7.5, 3.4), (3.4, 2.2, 1.1), m_gold, parent=root, bevel=0.06)
        for px in (-3.6, 3.6):
            for py in (2.5, 7.0, 12.0, 17.0):
                add_cyl(f"pil_{int(px)}_{int(py)}", (px, py, 1.6), 0.32, 3.2, m_pillar, parent=root)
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
        for ly in (3.0, 7.5, 12.0, 16.5):
            add_box(f"pillarL_{int(ly)}", (-4.2, ly, 2.0), (0.5, 0.5, 4.0), m_cyan, parent=root, bevel=0.02)
            add_box(f"pillarR_{int(ly)}", (4.2, ly, 2.0), (0.5, 0.5, 4.0), m_cyan, parent=root, bevel=0.02)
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
    else:  # suburban_street / domain-driven primary outdoor set
        has_s3d = bool(spec.get("sand3d_glb") and os.path.exists(str(spec.get("sand3d_glb"))))
        road_tex_k = str(DOMAIN_SET.get("road_texture") or ("cobble_street" if DOMAIN_STYLE in ("stylized_cartoon", "heroic_epic") else "asphalt_city"))
        ground_tex_k = str(DOMAIN_SET.get("ground_texture") or ("pixel_grass" if DOMAIN_STYLE == "pixel_voxel" else "concrete_bunker"))
        wall_tex_k = str(DOMAIN_SET.get("wall_texture") or ("terracotta_plaster" if DOMAIN_STYLE == "stylized_cartoon" else "building_grid"))
        m_road = _env_tex_mat(road_tex_k, rgba((68, 72, 80)), rough=0.90)
        m_line = make_mat("road_line", rgba((225, 188, 60)), rough=0.6)
        m_walk = _env_tex_mat(ground_tex_k, rgba((166, 162, 152)), rough=0.88)
        m_lawn = _env_tex_mat(ground_tex_k, rgba((74, 134, 58)), rough=0.90) if DOMAIN_STYLE == "pixel_voxel" else make_mat("lawn", rgba((68, 128, 54)), rough=0.9, bump_scale=22.0)
        m_tower = _env_tex_mat(wall_tex_k, rgba((124, 128, 134)), rough=0.82)
        if has_s3d:
            # Horizon skirt below displaced sand3d terrain so distant skyline never gaps
            hb_mat = m_road if DOMAIN_STYLE not in ("pixel_voxel", "stud_plastic") else m_lawn
            hb = add_box("horizon_base", (0, 12, -0.58), (76, 76, 0.4), hb_mat, parent=root, bevel=0)
            apply_box_uv(hb, scale=18.0)
            _place_world_glb(str(spec["sand3d_glb"]), root)
            if REQ_ENGINE != "WORKBENCH" and DOMAIN_STYLE not in ("pixel_voxel", "stud_plastic"):
                m_bulb = make_mat("street_bulb_glow", (1.0, 0.65, 0.28, 1.0), rough=0.2, emit=9.0)
                m_pole = make_mat("street_lamp_pole", rgba((34, 38, 44)), rough=0.65, metal=0.6)
                for idx_l, (lx, ly, lz) in enumerate(((-3.1, 3.0, 3.2), (3.1, 8.8, 3.4), (-3.2, 14.5, 3.4))):
                    add_cyl(f"lamp_post_{idx_l}", (lx + (0.25 if lx < 0 else -0.25), ly, lz * 0.5), 0.06, lz, m_pole, parent=root)
                    add_sphere(f"lamp_orb_{idx_l}", (lx, ly, lz), 0.13, m_bulb, parent=root, segs=10, rings=6)
                    pl = bpy.data.lights.new(f"street_pt_{idx_l}", "POINT")
                    pl.energy = 68.0
                    pl.color = (1.0, 0.64, 0.28)
                    po = bpy.data.objects.new(f"street_pt_{idx_l}", pl)
                    po.location = (lx, ly, lz - 0.15)
                    po.parent = root
                    scene.collection.objects.link(po)
        else:
            gl = add_box("lawn", (0, 2, -0.25), (48, 48, 0.5), m_lawn, parent=root, bevel=0)
            apply_box_uv(gl, scale=12.0)
            rd = add_box("road", (0, 2.0, 0.01), (8.4, 44.0, 0.04), m_road, parent=root, bevel=0)
            apply_box_uv(rd, scale=4.0)
            swL = add_box("sidewalkL", (-5.4, 2.0, 0.03), (2.4, 44.0, 0.08), m_walk, parent=root, bevel=0)
            swR = add_box("sidewalkR", (5.4, 2.0, 0.03), (2.4, 44.0, 0.08), m_walk, parent=root, bevel=0)
            apply_box_uv(swL, scale=3.5); apply_box_uv(swR, scale=3.5)
        if DOMAIN_STYLE in ("realistic_pbr", "stud_plastic", "sci_fi_neon") and not DOMAIN_SET.get("set_pieces") and not has_s3d:
            for dy in range(-4, 24, 4):
                add_box(f"dash_{dy}", (0, dy, 0.035), (0.18, 1.8, 0.02), m_line, parent=root, bevel=0)
            for lx in (-4.3, 4.3):
                _place_glb("road_lamps.glb", root, (lx, 5.2, 0), height=3.6)
            for bx, by, bh in ((-6.8, 7.5, 11.5), (6.8, 8.0, 12.5), (-7.2, 14.5, 15.0), (7.2, 15.0, 14.0)):
                tw_b = add_box(f"tower_{int(bx)}_{int(by)}", (bx, by, bh * 0.5), (4.6, 5.2, bh), m_tower, parent=root, bevel=0.06)
                apply_box_uv(tw_b, scale=1.6)
        _add_sky_clouds(root)

    # Inject Gemini's domain-authentic architectural set pieces + Poly Haven CC0 glTF props
    for idx_p, piece in enumerate((DOMAIN_SET.get("set_pieces") or [])[:5 if has_s3d else 7]):
        try:
            _build_domain_piece(root, piece, idx_p)
        except Exception as e:  # noqa: BLE001
            print(f"[blender_story] piece skipped: {e}")
    for idx_ph, ph_info in enumerate((DOMAIN_SET.get("polyhaven_models") or [])[:2]):
        ph_path = (ph_info or {}).get("path")
        if ph_path and os.path.exists(ph_path):
            px = -2.9 if idx_ph % 2 == 0 else 3.0
            py = 5.4 + idx_ph * 2.2
            _place_glb(ph_path, root, (px, py, 0.0), height=1.8, rot_z=math.radians(20 if idx_ph % 2 == 0 else -20))

    _ENV_ROOTS[name] = root
    return root


def show_env(active_name):
    build_env(active_name)
    for ename, root in _ENV_ROOTS.items():
        vis = ename == active_name
        for o in [root] + list(root.children_recursive):
            o.hide_render = not vis


_CROWD_OBJS = []
_NPC_MESHES = {}


def clear_crowd():
    global _CROWD_OBJS
    for o in _CROWD_OBJS:
        bpy.data.objects.remove(o, do_unlink=True)
    _CROWD_OBJS = []


def _get_npc_mesh(crowd_style: str = "neutral"):
    style_k = str(crowd_style or "neutral").lower()
    is_zombie = any(w in style_k for w in ("zombie", "undead", "monster"))
    cache_k = "zombie" if is_zombie else ("guards" if "guard" in style_k else ("students" if "student" in style_k else "civilian"))
    if cache_k in _NPC_MESHES:
        return _NPC_MESHES[cache_k]
    etex = spec.get("env_textures") or {}
    if is_zombie:
        m_cloth = _env_tex_mat("zombie_shirt", rgba((78, 86, 78)), rough=0.85)
        m_head = make_tex_mat("npc_zhead", etex["zombie_face"], fallback_rgba=rgba((132, 150, 134))) if etex.get("zombie_face") else make_mat("npc_zhead", rgba((132, 150, 134)), rough=0.8)
        m_pants = make_mat("npc_pants", rgba((48, 52, 58)), rough=0.88)
        armL = (-0.44, -0.26, 1.42), (0.22, 0.62, 0.22)
        armR = (0.44, -0.26, 1.42), (0.22, 0.62, 0.22)
    else:
        shirt_col = (54, 78, 128) if cache_k == "guards" else ((214, 136, 48) if cache_k == "civilian" else (66, 122, 196))
        m_cloth = make_mat(f"npc_shirt_{cache_k}", rgba(shirt_col), rough=0.72)
        m_head = make_mat(f"npc_skin_{cache_k}", rgba((238, 184, 146)), rough=0.68)
        m_pants = make_mat(f"npc_pants_{cache_k}", rgba((42, 50, 68)), rough=0.85)
        armL = (-0.44, 0.0, 1.18), (0.20, 0.22, 0.68)
        armR = (0.44, 0.0, 1.18), (0.20, 0.22, 0.68)
    parts = []
    for name, loc, sc_xyz, mat, rot in (
        (f"_tmp_npc_legs_{cache_k}", (0, 0, 0.40), (0.54, 0.28, 0.80), m_pants, (0, 0, 0)),
        (f"_tmp_npc_body_{cache_k}", (0, 0, 1.18), (0.64, 0.34, 0.74), m_cloth, (0, 0, 0)),
        (f"_tmp_npc_armL_{cache_k}", armL[0], armL[1], m_cloth, (0, 0, 0)),
        (f"_tmp_npc_armR_{cache_k}", armR[0], armR[1], m_cloth, (0, 0, 0)),
    ):
        o = add_box(name, loc, sc_xyz, mat, bevel=0.025)
        apply_box_uv(o, scale=1.0)
        parts.append(o)
    hd = add_box(f"_tmp_npc_head_{cache_k}", (0, 0, 1.82), (0.46, 0.44, 0.46), m_head, bevel=0.08, smooth=True)
    if is_zombie:
        wrap_cyl_uv(hd)
    else:
        m_hair = make_mat(f"npc_hair_{cache_k}", rgba((46, 32, 24)), rough=0.82)
        cap = add_box(f"_tmp_npc_cap_{cache_k}", (0, -0.01, 2.02), (0.48, 0.46, 0.14), m_hair, bevel=0.03)
        parts.append(cap)
    parts.append(hd)
    bpy.ops.object.select_all(action="DESELECT")
    for p in parts:
        p.select_set(True)
    bpy.context.view_layer.objects.active = parts[0]
    bpy.ops.object.join()
    joined = bpy.context.active_object
    _NPC_MESHES[cache_k] = joined.data
    bpy.data.objects.remove(joined, do_unlink=True)
    return _NPC_MESHES[cache_k]


def spawn_crowd(level: str, n_frames: int, crowd_style: str = "neutral"):
    clear_crowd()
    if level not in ("few", "horde"):
        return
    count = 6 if level == "few" else 22
    mesh = _get_npc_mesh(crowd_style)
    for idx in range(count):
        lane_x = ((idx % 5) - 2.0) * 1.15 + (0.35 if (idx // 5) % 2 else -0.35)
        if abs(lane_x) < 0.95:
            lane_x += 1.05 if lane_x >= 0 else -1.05
        row_y = 2.0 + (idx // 5) * 1.7 + (idx % 2) * 0.45
        o = bpy.data.objects.new(f"crowd_{idx}", mesh)
        o.location = (lane_x, row_y, 0.0)
        o.rotation_euler = (math.radians(6 if idx % 2 else 2), 0.0, math.radians(((idx * 17) % 28) - 14))
        scene.collection.objects.link(o)
        _CROWD_OBJS.append(o)
        o.location = (lane_x, row_y, 0.0)
        o.keyframe_insert("location", frame=1)
        mid_f = max(2, n_frames // 2)
        o.location = (lane_x + (0.20 if idx % 2 else -0.20), row_y - 0.45, 0.04)
        o.keyframe_insert("location", frame=mid_f)
        o.location = (lane_x, row_y - 0.90, 0.0)
        o.keyframe_insert("location", frame=max(3, n_frames))


def _safe_prop_pos(kind: str, x: float, y: float, idx: int) -> tuple[float, float]:
    """Keep props out of hero torso & camera corridor while staying inside 9:16 portrait view."""
    if kind == "tank":
        return (1.65 if idx % 2 == 0 else -1.65) if abs(x) < 1.35 else x, max(2.6, y)
    if kind == "ladder":
        return (0.65 if x >= 0 else -0.65), max(1.2, y)
    if kind == "lever":
        return (1.05 if x >= 0 else -1.05), max(0.55, min(1.8, y))
    if kind == "cycle":
        return (1.05 if x >= 0 else -1.05) if abs(x) < 0.85 else max(-1.35, min(1.35, x)), max(0.7, min(2.2, y))
    # Portrait-visible off-axis lane beside/behind hero
    if abs(x) < 0.95:
        x = 1.15 if (x >= 0 and idx % 2 == 0) else -1.15
    return max(-1.6, min(1.6, x)), max(1.4, min(3.2, y))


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
    """Dynamically tint environment & GLB ground/wall/accent/foliage colors to match any story world palette."""
    if not palette:
        return
    gcol = hex_rgba(palette.get("ground")) if palette.get("ground") else None
    wcol = hex_rgba(palette.get("wall")) if palette.get("wall") else None
    acol = hex_rgba(palette.get("accent")) if palette.get("accent") else None
    for mname, mat in _MATS.items():
        target = None
        if gcol and any(k in mname for k in ("grass", "lawn", "yard_pave", "temple_stone", "wood_floor")):
            target = gcol
        elif wcol and any(k in mname for k in ("wall_blue", "school_brick", "pillar", "hw_", "glb_wall_")):
            target = wcol
        elif acol and any(k in mname for k in ("road_line", "rug", "temple_gold", "arena_gold", "lab_glow", "glb_accent_")):
            target = acol
        if target:
            mat.diffuse_color = target
            nt = getattr(mat, "node_tree", None)
            bsdf = nt.nodes.get("Principled BSDF") if nt else None
            if bsdf:
                bsdf.inputs["Base Color"].default_value = target


_CELESTIAL_OBJ = None


def setup_lighting(mood="daylight", sky_key="", atmosphere="clear"):
    global _CELESTIAL_OBJ
    w = scene.world or bpy.data.worlds.new("world")
    if hasattr(w, "use_nodes") and not w.use_nodes:
        w.use_nodes = True
    nt_w = w.node_tree
    bg = nt_w.nodes.get("Background") if nt_w else None
    out_w = nt_w.nodes.get("World Output") if nt_w else None
    if mood == "night":
        col = rgba((14, 18, 42))
        strength, sun_e, sun_col, cel_col, cel_z = 0.72, 1.9, (0.65, 0.78, 1.0), rgba((225, 236, 255)), 12.5
    elif mood == "dawn":
        col = rgba((92, 96, 138))
        strength, sun_e, sun_col, cel_col, cel_z = 0.92, 2.5, (1.0, 0.80, 0.65), rgba((255, 175, 145)), 8.2
    elif mood == "sunset":
        col = rgba((225, 135, 92))
        strength, sun_e, sun_col, cel_col, cel_z = 1.05, 3.2, (1.0, 0.68, 0.42), rgba((255, 165, 72)), 7.5
    else:
        col = rgba((88, 162, 236))
        strength, sun_e, sun_col, cel_col, cel_z = 1.05, 3.5, (1.0, 0.94, 0.84), rgba((255, 240, 165)), 13.0

    # Real 360 HDRI Environment Lighting (Poly Haven CC0) for Cycles/EEVEE
    hdri_path = (spec.get("hdris") or {}).get(mood) or ""
    if nt_w and bg:
        for nd in list(nt_w.nodes):
            if nd not in (bg, out_w):
                nt_w.nodes.remove(nd)
        him = load_image(hdri_path) if (hdri_path and REQ_ENGINE != "WORKBENCH") else None
        if him:
            env_nd = nt_w.nodes.new("ShaderNodeTexEnvironment")
            env_nd.image = him
            nt_w.links.new(env_nd.outputs["Color"], bg.inputs[0])
            bg.inputs[1].default_value = 0.65 if mood == "night" else (0.85 if mood == "sunset" else 0.95)
        else:
            bg.inputs[0].default_value = col
            bg.inputs[1].default_value = strength
    w.color = col[:3]
    scene.world = w

    # Zero-cost depth aerial perspective Mist pass in Cycles/EEVEE Compositor (fades distant towers into atmospheric fog!)
    if REQ_ENGINE != "WORKBENCH" and not TRANSPARENT_BG:
        try:
            scene.view_layers[0].use_pass_mist = True
            w.mist_settings.use_mist = True
            w.mist_settings.start = 4.2
            w.mist_settings.depth = 33.0
            w.mist_settings.falloff = "QUADRATIC"
            fog_col = (0.34, 0.41, 0.50, 1.0) if mood in ("night", "dawn") else ((0.52, 0.44, 0.38, 1.0) if mood == "sunset" else (0.48, 0.56, 0.66, 1.0))
            fog_fac = 0.72 if atmosphere in ("mist", "dust", "sunbeams") else 0.48
            if hasattr(scene, "compositing_node_group"):
                ng = scene.compositing_node_group or bpy.data.node_groups.new("MistComp", "CompositorNodeTree")
                scene.compositing_node_group = ng
                ng.nodes.clear()
                if not any(it.name == "Image" and it.in_out == "OUTPUT" for it in ng.interface.items_tree):
                    ng.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
                rl = ng.nodes.new("CompositorNodeRLayers")
                ml = ng.nodes.new("ShaderNodeMath")
                ml.operation = "MULTIPLY"
                ml.inputs[1].default_value = fog_fac
                mx = ng.nodes.new("ShaderNodeMix")
                mx.data_type = "RGBA"
                mx.inputs[7].default_value = fog_col
                go = ng.nodes.new("NodeGroupOutput")
                ng.links.new(rl.outputs["Mist"], ml.inputs[0])
                ng.links.new(ml.outputs["Value"], mx.inputs[0])
                ng.links.new(rl.outputs["Image"], mx.inputs[6])
                ng.links.new(mx.outputs[2], go.inputs["Image"])
            else:
                scene.use_nodes = True
                c_nt = scene.node_tree
                c_nt.nodes.clear()
                rl = c_nt.nodes.new("CompositorNodeRLayers")
                ml = c_nt.nodes.new("CompositorNodeMath")
                ml.operation = "MULTIPLY"
                ml.inputs[1].default_value = fog_fac
                mx = c_nt.nodes.new("CompositorNodeMixRGB")
                mx.inputs[2].default_value = fog_col
                co = c_nt.nodes.new("CompositorNodeComposite")
                c_nt.links.new(rl.outputs["Mist"], ml.inputs[0])
                c_nt.links.new(ml.outputs["Value"], mx.inputs["Fac"])
                c_nt.links.new(rl.outputs["Image"], mx.inputs[1])
                c_nt.links.new(mx.outputs["Image"], co.inputs["Image"])
        except Exception as e:  # noqa: BLE001
            print(f"[blender_story] mist compositor skipped: {str(e)[:90]}")

    if not TRANSPARENT_BG and REQ_ENGINE == "WORKBENCH":
        sky_tex = spec.get("sky_textures") or {}
        active_sky = sky_key if sky_key in sky_tex else (mood if mood in sky_tex else next(iter(sky_tex), ""))
        for mname, spath in sky_tex.items():
            if mname not in _SKY_PLANES:
                mat = make_tex_mat(f"sky_mat_{mname}", spath, fallback_rgba=col, emit=1.35)
                pl = add_plane(f"sky_dome_{mname}", (0, 36, 10), (76, 38), (math.radians(90), 0, 0), mat)
                _SKY_PLANES[mname] = pl
            _SKY_PLANES[mname].hide_render = (mname != active_sky)

        # Glowing 3D sun / moon disc in sky (cubic for pixel_voxel, smooth sphere otherwise)
        cel_mat = make_mat(f"celestial_{mood}", cel_col, rough=1.0, emit=1.15)
        if _CELESTIAL_OBJ is None:
            if DOMAIN_SET.get("sky_style") == "blocky_voxel" or DOMAIN_STYLE == "pixel_voxel":
                _CELESTIAL_OBJ = add_box("sky_celestial", (4.5, 32.0, cel_z), (2.8, 0.4, 2.8), cel_mat, bevel=0)
            else:
                _CELESTIAL_OBJ = add_sphere("sky_celestial", (4.5, 32.0, cel_z), 1.55, cel_mat, scale=(1.0, 0.25, 1.0), segs=16, rings=10)
        else:
            _CELESTIAL_OBJ.location = (4.5, 32.0, cel_z)
            _CELESTIAL_OBJ.data.materials[0] = cel_mat

    ldir = (-0.52, -0.58, 0.62) if mood == "sunset" else ((0.35, -0.45, 0.82) if mood == "daylight" else (-0.25, -0.50, 0.80))
    if REQ_ENGINE == "WORKBENCH" and hasattr(scene.display, "light_direction"):
        scene.display.light_direction = ldir

    if "sun" not in bpy.data.objects:
        sun = bpy.data.lights.new("sun", "SUN")
        sun.energy = sun_e
        sun.color = sun_col
        sun.angle = math.radians(4.5)
        so = bpy.data.objects.new("sun", sun)
        so.rotation_euler = (math.radians(44 if mood != "sunset" else 68), math.radians(12), math.radians(32))
        scene.collection.objects.link(so)
    else:
        sb = bpy.data.objects["sun"]
        sb.data.energy = sun_e
        sb.data.color = sun_col

    # Cool/warm rim area light + soft front fill for Cycles/EEVEE cinematic depth
    if REQ_ENGINE != "WORKBENCH":
        rim_col = (0.42, 0.72, 1.0) if mood != "sunset" else (1.0, 0.68, 0.45)
        if "rim_key" not in bpy.data.objects:
            rm = bpy.data.lights.new("rim_key", "AREA")
            rm.energy = 140.0
            rm.size = 2.4
            rm.color = rim_col
            ro = bpy.data.objects.new("rim_key", rm)
            ro.location = (-2.6, 2.8, 2.9)
            ro.rotation_euler = (math.radians(66), 0, math.radians(-138))
            scene.collection.objects.link(ro)
        else:
            bpy.data.objects["rim_key"].data.color = rim_col
        fill_col = (0.85, 0.90, 1.0) if mood == "night" else (1.0, 0.92, 0.84)
        if "fill_key" not in bpy.data.objects:
            fl = bpy.data.lights.new("fill_key", "AREA")
            fl.energy = 16.0
            fl.size = 4.2
            fl.color = fill_col
            fo = bpy.data.objects.new("fill_key", fl)
            fo.location = (2.4, -3.6, 2.2)
            fo.rotation_euler = (math.radians(72), 0, math.radians(30))
            scene.collection.objects.link(fo)
        else:
            bpy.data.objects["fill_key"].data.color = fill_col
        is_spot = (atmosphere == "spotlight" or mood == "spotlight")
        if is_spot:
            if "hero_spot" not in bpy.data.objects:
                sp = bpy.data.lights.new("hero_spot", "SPOT")
                sp.energy = 1550.0
                sp.spot_size = math.radians(26)
                sp.spot_blend = 0.42
                sp.shadow_soft_size = 0.14
                sp.color = (1.0, 0.94, 0.84)
                spo = bpy.data.objects.new("hero_spot", sp)
                spo.location = (0.0, 0.2, 7.2)
                spo.rotation_euler = (math.radians(-3), 0.0, 0.0)
                scene.collection.objects.link(spo)
            bpy.data.objects["hero_spot"].hide_render = False
            for k_l in ("sun", "rim_key", "fill_key"):
                if k_l in bpy.data.objects:
                    bpy.data.objects[k_l].hide_render = True
            if bg:
                bg.inputs[1].default_value = 0.10
        else:
            if "hero_spot" in bpy.data.objects:
                bpy.data.objects["hero_spot"].hide_render = True
            for k_l in ("sun", "rim_key", "fill_key"):
                if k_l in bpy.data.objects:
                    bpy.data.objects[k_l].hide_render = False


def setup_camera():
    cd = bpy.data.cameras.new("cam")
    cd.lens = 36
    cd.sensor_fit = "VERTICAL" if PORT else "HORIZONTAL"
    if REQ_ENGINE != "WORKBENCH":
        cd.dof.use_dof = True
        cd.dof.focus_distance = 5.0
        cd.dof.aperture_fstop = 4.2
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
    try:
        scene.view_settings.view_transform = "AgX"
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:  # noqa: BLE001
        try:
            scene.view_settings.view_transform = "Filmic"
        except Exception:  # noqa: BLE001
            pass
    if engine_mode == "EEVEE":
        scene.render.engine = "BLENDER_EEVEE"
        if hasattr(scene.eevee, "taa_render_samples"):
            scene.eevee.taa_render_samples = max(4, SAMPLES)
        if "warm_key" not in bpy.data.objects:
            kl = bpy.data.lights.new("warm_key", "POINT")
            kl.energy = 260.0
            kl.color = (1.0, 0.90, 0.78)
            ko = bpy.data.objects.new("warm_key", kl)
            ko.location = (0.0, -2.5, 2.6)
            scene.collection.objects.link(ko)
    elif engine_mode == "WORKBENCH":
        scene.render.engine = "BLENDER_WORKBENCH"
        scene.display.shading.light = "STUDIO"
        scene.display.shading.color_type = "TEXTURE"
        scene.display.shading.show_shadows = True
        scene.display.shading.shadow_intensity = 0.45
        scene.display.shading.show_specular_highlight = True
        scene.display.shading.show_cavity = True
        scene.display.shading.cavity_type = "BOTH"
        scene.display.shading.cavity_ridge_factor = 0.85
        scene.display.shading.cavity_valley_factor = 1.15
        if not TRANSPARENT_BG:
            scene.display.shading.background_type = "WORLD"
    else:
        scene.render.engine = "CYCLES"
        gpu_ok = False
        try:
            cprefs = bpy.context.preferences.addons["cycles"].preferences
            import os as _os
            _bk = (_os.getenv("BLENDER_GPU_BACKEND") or "").upper()
            for backend in ((_bk,) if _bk else ("OPTIX", "CUDA", "HIP")):
                try:
                    cprefs.compute_device_type = backend
                    cprefs.get_devices()
                    devs = [d for d in cprefs.devices if d.type != "CPU"]
                    if devs:
                        for d in cprefs.devices:
                            d.use = True
                        scene.cycles.device = "GPU"
                        gpu_ok = True
                        print(f"[blender_story] Cycles GPU enabled ({backend}: {devs[0].name})", flush=True)
                        break
                except Exception:  # noqa: BLE001
                    continue
        except Exception:  # noqa: BLE001
            pass
        if not gpu_ok:
            scene.cycles.device = "CPU"
        scene.cycles.samples = SAMPLES
        scene.cycles.use_adaptive_sampling = True
        if hasattr(scene.cycles, "adaptive_threshold"):
            scene.cycles.adaptive_threshold = 0.08 if gpu_ok else 0.10
        scene.cycles.use_denoising = True
        if hasattr(scene.cycles, "denoising_input_passes"):
            scene.cycles.denoising_input_passes = "RGB_ALBEDO_NORMAL"
        scene.cycles.max_bounces = 2
        scene.cycles.diffuse_bounces = 1
        scene.cycles.glossy_bounces = 1
        if hasattr(scene.cycles, "volume_bounces"):
            scene.cycles.volume_bounces = 0
        if hasattr(scene.cycles, "sample_clamp_indirect"):
            scene.cycles.sample_clamp_indirect = 2.5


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
    """Return (cam_offset_vec, target_z) in world space aligned cleanly to character + props + sky."""
    if cam_type == "closeup_face":
        ox, oy = _rotate_xy(0.24 * (t_prog - 0.5), -2.35 + 0.22 * t_prog, focus_yaw)
        return Vector((ox, oy, 1.66)), 1.60
    if cam_type == "low_angle":
        ox, oy = _rotate_xy(0.50 - 0.7 * t_prog, -4.4 + 0.4 * t_prog, focus_yaw)
        return Vector((ox, oy, 0.78)), 1.30
    if cam_type == "over_shoulder":
        ox, oy = _rotate_xy(1.65 - 0.45 * t_prog, -2.95 + 0.25 * t_prog, focus_yaw * 0.7)
        return Vector((ox, oy, 1.80)), 1.38
    if cam_type == "climb_follow":
        ox, oy = _rotate_xy(-0.9 + 1.2 * t_prog, -4.9, focus_yaw * 0.3)
        return Vector((ox, oy, 2.6 + 0.9 * t_prog)), 1.55 + 0.55 * t_prog
    if cam_type == "top_down":
        return Vector((0.25 * t_prog, -1.75 + 0.25 * t_prog, 5.2 + 0.5 * t_prog)), 0.35
    if cam_type == "high_crowd":
        return Vector((-0.6 + 1.2 * t_prog, -7.2 + 0.8 * t_prog, 5.2 - 0.5 * t_prog)), 1.15
    if cam_type == "tracking":
        return Vector((-1.5 + 1.5 * t_prog, -5.2, 1.85)), 1.25
    if cam_type == "wide":
        return Vector((-0.8 + 1.6 * t_prog, -8.0 + 0.6 * t_prog, 2.55)), 1.25
    # medium: full head-to-shoe character + nearby prop + sky horizon
    ox, oy = _rotate_xy(0.45 - 0.7 * t_prog, -5.2 + 0.35 * t_prog, focus_yaw * 0.85)
    return Vector((ox, oy, 1.62)), 1.18


def _lerp_pos(a, b, p):
    p = max(0.0, min(1.0, p))
    ease = 3 * p * p - 2 * p * p * p
    return (a[0] + (b[0] - a[0]) * ease, a[1] + (b[1] - a[1]) * ease)


def _iter_action_fcurves(act):
    """Yield F-curves safely across both legacy Blender 3/4 and Blender 5+ slotted Actions."""
    if not act:
        return
    fcs = getattr(act, "fcurves", None)
    if fcs is not None:
        yield from fcs
        return
    for layer in getattr(act, "layers", ()) or ():
        for strip in getattr(layer, "strips", ()) or ():
            for cb in getattr(strip, "channelbags", ()) or ():
                yield from (getattr(cb, "fcurves", ()) or ())


def _set_interp_range(obj, f0: int, f1: int):
    ad = getattr(obj, "animation_data", None)
    act = getattr(ad, "action", None) if ad else None
    if not act:
        return
    for fc in _iter_action_fcurves(act):
        for kp in fc.keyframe_points:
            kf = int(round(kp.co[0]))
            if f0 > 1 and kf == f0 - 1:
                kp.interpolation = "CONSTANT"
            elif f0 <= kf <= f1:
                kp.interpolation = "BEZIER"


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
    spawn_crowd(sc.get("crowd") or "none", n_frames, crowd_style=str(sc.get("crowd_style") or "neutral"))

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
            placed_pts = []
            for ch in chars:
                cid = ch.get("id")
                if cid not in rigs:
                    continue
                p0 = ch.get("pos") or [0.0, 0.0]
                p1 = ch.get("to") or p0
                cur = _lerp_pos(p0, p1, tp)
                for px_o, py_o in placed_pts:
                    if math.hypot(cur[0] - px_o, cur[1] - py_o) < 0.85:
                        cur = (cur[0] + (0.90 if cur[0] >= px_o else -0.90), cur[1])
                placed_pts.append(cur)
                yaw = float(ch.get("yaw", 0.0))
                move_dist = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
                if move_dist > 0.25 and "yaw" not in ch:
                    raw_yaw = math.degrees(math.atan2(p1[0] - p0[0], -(p1[1] - p0[1])))
                    # Face actual travel direction on wide/tracking shots; keep 3/4 readable angle otherwise
                    yaw = raw_yaw if cam_type in ("tracking", "high_crowd", "wide") else max(-45.0, min(45.0, raw_yaw))
                is_focus = (cid == focus_id or (not focus_id and chars[0].get("id") == cid))
                is_talking = (is_focus and (fr in talk_set) and ((fr // 2) % 2 == 0))
                is_blink = ((fr % 53) in (24, 25))
                mv_spd = move_dist / max(0.3, span / FPS)
                rigs[cid].apply_pose(
                    fr, cur, yaw, str(ch.get("pose") or "idle_talk"),
                    str(ch.get("emotion") or "neutral"), str(ch.get("badge") or ""), tp,
                    t_sec=(fr - 1) / FPS, talking=is_talking, blink=is_blink, note_key=note_key,
                    move_speed=mv_spd,
                )
                if is_focus:
                    focus_pos = cur
                    focus_yaw = yaw

            off, tz = _cam_offsets(cam_type, tp, focus_yaw)
            t_sec_cam = (fr - 1) / FPS
            hx = 0.024 * math.sin(t_sec_cam * 2.1)
            hz = 0.018 * math.cos(t_sec_cam * 1.6)
            cam_tgt.location = (focus_pos[0] + hx * 0.4, focus_pos[1], tz + hz * 0.4)
            cam.location = (focus_pos[0] + off.x + hx, focus_pos[1] + off.y, off.z + hz)
            cam_tgt.keyframe_insert("location", frame=fr)
            cam.keyframe_insert("location", frame=fr)
            if REQ_ENGINE != "WORKBENCH" and DOMAIN_STYLE not in ("pixel_voxel", "stud_plastic"):
                cam.data.dof.focus_distance = max(1.2, (cam.location - cam_tgt.location).length)
                cam.data.dof.keyframe_insert("focus_distance", frame=fr)

        # Smooth BEZIER flow on camera + rig bones; hard CONSTANT cut at shot boundary
        anim_objs = [cam, cam_tgt]
        for ch in chars:
            rg = rigs.get(ch.get("id"))
            if rg:
                anim_objs.extend([o for o in (rg.root, rg.body, rg.arm_L, rg.arm_R, rg.forearm_L, rg.forearm_R, rg.leg_L, rg.leg_R, rg.shin_L, rg.shin_R, rg.head_piv,
                                  rg.brow_L, rg.brow_R, rg.mouth_closed, rg.mouth_open) if o is not None] + list(rg.eye_objs) + list(rg.head_shells.values()))
        for o in anim_objs:
            try:
                _set_interp_range(o, f0, f1)
            except Exception:  # noqa: BLE001
                pass

    scene.render.filepath = os.path.join(out_dir, "f_")
    bpy.ops.render.render(animation=True)


for sc in spec.get("scenes", []):
    render_one_scene(sc)

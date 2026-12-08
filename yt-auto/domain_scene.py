"""Gemini 3D Domain Set Designer + safe Blender architectural blueprint + Poly Haven CC0 resolver.

Given any open (Niche, Category, Domain, Main Topic, Sub-Topic) + analyzed Short visual_blueprint,
designs a domain-authentic 3D set layout (voxel blocks, plastic stud obbies/buildings, colorful Indian/town
market stalls & domes, temple/palace arches, neon sci-fi towers, or Poly Haven CC0 nature/history props).
Zero camera-blocking risks: every piece is clamped outside the central camera corridor.
"""
import re

import llm
import polyhaven

DOMAIN_STYLES = (
    "pixel_voxel",
    "stud_plastic",
    "stylized_cartoon",
    "heroic_epic",
    "realistic_pbr",
    "sci_fi_neon",
)

PIECE_TYPES = (
    "voxel_house",
    "voxel_tree",
    "obby_platform",
    "neon_portal",
    "bank_vault",
    "market_stall",
    "dome_building",
    "palace_arch",
    "sakura_tree",
    "palm_tree",
    "cyber_tower",
    "torch_pillar",
    "redstone_lamp",
    "wooden_fence",
)

HAND_PROPS = ("none", "pickaxe", "sword_staff", "wrench", "lantern", "scroll", "wand")


def _has_any(txt: str, words: tuple[str, ...]) -> bool:
    return any(re.search(rf"\b{re.escape(w)}\b", txt) for w in words)


def infer_domain_style(domain: str = "", niche_name: str = "", rig_style: str = "", title: str = "") -> str:
    txt = f"{domain} {niche_name} {rig_style} {title}".lower()
    if _has_any(txt, ("minecraft", "terraria", "craft", "voxel", "cube", "cubes", "redstone")):
        return "pixel_voxel"
    if _has_any(txt, ("roblox", "blox", "obby", "brookhaven", "adopt me", "lego")):
        return "stud_plastic"
    if _has_any(txt, ("cyberpunk", "cyber", "sci-fi", "scifi", "space", "future", "futuristic", "robot", "robots", "tech", "ai", "neon", "lab")):
        return "sci_fi_neon"
    if _has_any(txt, ("ramayan", "ramayana", "mahabharat", "mahabharata", "hanuman", "myth", "mythology", "epic", "anime", "naruto", "warrior", "superhero")):
        return "heroic_epic"
    if _has_any(txt, ("history", "ancient", "science", "nature", "wildlife", "documentary", "finance", "cars", "car", "real")):
        return "realistic_pbr"
    if rig_style == "blocky_voxel":
        return "stud_plastic"
    if rig_style == "heroic":
        return "heroic_epic"
    return "stylized_cartoon"


def _clamp_piece(raw: dict, idx: int, style_k: str) -> dict | None:
    if not isinstance(raw, dict):
        return None
    kind = str(raw.get("kind") or "market_stall").lower()
    if kind not in PIECE_TYPES:
        kind = "voxel_house" if style_k == "pixel_voxel" else ("obby_platform" if style_k == "stud_plastic" else "market_stall")
    try:
        x = float(raw.get("x", -4.2 if idx % 2 == 0 else 4.2))
        y = float(raw.get("y", 5.5 + (idx // 2) * 3.2))
        sc = max(0.6, min(1.8, float(raw.get("scale", 1.0))))
        rz = float(raw.get("rot_z", 0.0))
    except Exception:  # noqa: BLE001
        return None
    # Keep central character/camera corridor (-2.3..2.3 up to y=6.8) completely unobstructed
    if abs(x) < 2.4 and y < 7.0:
        x = 3.2 if x >= 0 else -3.2
    x = max(-9.5, min(9.5, x))
    y = max(2.8, min(19.0, y))
    col = str(raw.get("color") or "").strip()
    if not (col.startswith("#") and len(col) == 7):
        col = "#d99b52"
    label = str(raw.get("label") or "")[:12]
    return {"kind": kind, "x": round(x, 2), "y": round(y, 2), "scale": round(sc, 2), "rot_z": round(rz, 1), "color": col, "label": label}


def _default_set(style_k: str, domain: str, main_t: str, sub_t: str, sign_hint: str) -> dict:
    if style_k == "pixel_voxel":
        pieces = [
            {"kind": "voxel_house", "x": -4.6, "y": 8.0, "scale": 1.15, "rot_z": 12, "color": "#b07d4f", "label": ""},
            {"kind": "voxel_tree", "x": 4.2, "y": 6.0, "scale": 1.1, "rot_z": 0, "color": "#459638", "label": ""},
            {"kind": "voxel_tree", "x": -3.8, "y": 13.5, "scale": 1.25, "rot_z": 0, "color": "#3d8631", "label": ""},
            {"kind": "redstone_lamp", "x": 2.8, "y": 4.2, "scale": 1.0, "rot_z": 0, "color": "#ff4838", "label": ""},
            {"kind": "wooden_fence", "x": 4.8, "y": 9.8, "scale": 1.0, "rot_z": -15, "color": "#9c6d3e", "label": ""},
        ]
        return {
            "visual_style": "pixel_voxel",
            "ground_texture": "pixel_grass",
            "road_texture": "pixel_stone",
            "wall_texture": "pixel_wood",
            "sky_style": "blocky_voxel",
            "sign_text": sign_hint,
            "hand_prop": "pickaxe",
            "polyhaven_queries": [],
            "polyhaven_models": [],
            "set_pieces": pieces,
        }
    if style_k == "stud_plastic":
        pieces = [
            {"kind": "bank_vault", "x": 0.0, "y": 8.6, "scale": 1.2, "rot_z": 0, "color": "#646d7a", "label": sign_hint},
            {"kind": "obby_platform", "x": -4.2, "y": 6.5, "scale": 1.1, "rot_z": 0, "color": "#2cb8e8", "label": ""},
            {"kind": "obby_platform", "x": 4.2, "y": 6.5, "scale": 1.1, "rot_z": 0, "color": "#f59b22", "label": ""},
            {"kind": "neon_portal", "x": -4.6, "y": 11.5, "scale": 1.15, "rot_z": 15, "color": "#8e44ad", "label": ""},
            {"kind": "voxel_tree", "x": 4.6, "y": 12.0, "scale": 1.1, "rot_z": 0, "color": "#2ecc71", "label": ""},
        ]
        return {
            "visual_style": "stud_plastic",
            "ground_texture": "stud_plastic",
            "road_texture": "asphalt_city",
            "wall_texture": "stud_plastic",
            "sky_style": "standard",
            "sign_text": sign_hint,
            "hand_prop": "wrench",
            "polyhaven_queries": [],
            "polyhaven_models": [],
            "set_pieces": pieces,
        }
    if style_k == "heroic_epic":
        pieces = [
            {"kind": "palace_arch", "x": 0.0, "y": 9.5, "scale": 1.2, "rot_z": 0, "color": "#d8a054", "label": sign_hint},
            {"kind": "torch_pillar", "x": -3.2, "y": 5.2, "scale": 1.0, "rot_z": 0, "color": "#c98b44", "label": ""},
            {"kind": "torch_pillar", "x": 3.2, "y": 5.2, "scale": 1.0, "rot_z": 0, "color": "#c98b44", "label": ""},
            {"kind": "sakura_tree" if "naruto" in domain.lower() or "anime" in domain.lower() else "palm_tree", "x": -5.0, "y": 9.0, "scale": 1.1, "rot_z": 0, "color": "#eb8ca4", "label": ""},
            {"kind": "palm_tree", "x": 5.0, "y": 9.2, "scale": 1.1, "rot_z": 0, "color": "#4f9b42", "label": ""},
        ]
        return {
            "visual_style": "heroic_epic",
            "ground_texture": "cobble_street",
            "road_texture": "cobble_street",
            "wall_texture": "terracotta_plaster",
            "sky_style": "standard",
            "sign_text": sign_hint,
            "hand_prop": "sword_staff",
            "polyhaven_queries": ["stone pillar", "ancient urn"],
            "polyhaven_models": [],
            "set_pieces": pieces,
        }
    if style_k == "sci_fi_neon":
        pieces = [
            {"kind": "neon_portal", "x": 0.0, "y": 8.8, "scale": 1.2, "rot_z": 0, "color": "#2de2e6", "label": sign_hint},
            {"kind": "cyber_tower", "x": -5.2, "y": 9.0, "scale": 1.2, "rot_z": 8, "color": "#26324d", "label": ""},
            {"kind": "cyber_tower", "x": 5.2, "y": 9.0, "scale": 1.2, "rot_z": -8, "color": "#26324d", "label": ""},
            {"kind": "redstone_lamp", "x": -3.0, "y": 4.8, "scale": 1.0, "rot_z": 0, "color": "#00f0ff", "label": ""},
            {"kind": "redstone_lamp", "x": 3.0, "y": 4.8, "scale": 1.0, "rot_z": 0, "color": "#ff38b8", "label": ""},
        ]
        return {
            "visual_style": "sci_fi_neon",
            "ground_texture": "neon_grid",
            "road_texture": "neon_grid",
            "wall_texture": "neon_grid",
            "sky_style": "standard",
            "sign_text": sign_hint,
            "hand_prop": "wand",
            "polyhaven_queries": [],
            "polyhaven_models": [],
            "set_pieces": pieces,
        }
    if style_k == "realistic_pbr":
        pieces = [
            {"kind": "dome_building", "x": -5.0, "y": 9.5, "scale": 1.1, "rot_z": 10, "color": "#c9b597", "label": ""},
            {"kind": "market_stall", "x": 3.6, "y": 6.0, "scale": 1.0, "rot_z": -22, "color": "#b85d38", "label": sign_hint},
            {"kind": "palm_tree", "x": -4.2, "y": 5.6, "scale": 1.0, "rot_z": 0, "color": "#4f8d40", "label": ""},
            {"kind": "wooden_fence", "x": 4.8, "y": 10.5, "scale": 1.0, "rot_z": 0, "color": "#8c5c36", "label": ""},
        ]
        return {
            "visual_style": "realistic_pbr",
            "ground_texture": "cobble_street",
            "road_texture": "asphalt_city",
            "wall_texture": "terracotta_plaster",
            "sky_style": "standard",
            "sign_text": sign_hint,
            "hand_prop": "lantern",
            "polyhaven_queries": ["wooden barrel", "street bench", "stone lantern"],
            "polyhaven_models": [],
            "set_pieces": pieces,
        }
    # stylized_cartoon (warm lively town / stalls / trees / domes)
    pieces = [
        {"kind": "market_stall", "x": -3.5, "y": 5.8, "scale": 1.05, "rot_z": 24, "color": "#e67e22", "label": sign_hint},
        {"kind": "dome_building", "x": 4.8, "y": 8.8, "scale": 1.1, "rot_z": -14, "color": "#f3c677", "label": ""},
        {"kind": "dome_building", "x": -5.4, "y": 11.2, "scale": 1.15, "rot_z": 12, "color": "#e59866", "label": ""},
        {"kind": "palm_tree", "x": 3.8, "y": 5.2, "scale": 1.05, "rot_z": 0, "color": "#4ea83c", "label": ""},
        {"kind": "wooden_fence", "x": -3.2, "y": 9.8, "scale": 1.0, "rot_z": 0, "color": "#a66d3b", "label": ""},
    ]
    return {
        "visual_style": "stylized_cartoon",
        "ground_texture": "cobble_street",
        "road_texture": "cobble_street",
        "wall_texture": "terracotta_plaster",
        "sky_style": "standard",
        "sign_text": sign_hint,
        "hand_prop": "none",
        "polyhaven_queries": ["wooden crate", "street bench"],
        "polyhaven_models": [],
        "set_pieces": pieces,
    }


def design_domain_set(
    prof: dict,
    story_pack: dict | None = None,
    visual_blueprint: dict | None = None,
    title: str = "",
) -> dict:
    """Design a complete domain-specific 3D world set + Poly Haven CC0 props via Gemini + safe fallback."""
    prof = prof or {}
    sp = story_pack or {}
    vbp = visual_blueprint or {}
    domain = str(prof.get("domain") or "").strip()
    niche_name = str(prof.get("niche") or "Entertainment").strip()
    main_t = str(prof.get("main_topic") or "").strip()
    sub_t = str(prof.get("sub_topic") or "").strip()
    rig = str(sp.get("rig_style") or (vbp.get("character_blueprint") or {}).get("rig_style") or "stylized")
    style_k = infer_domain_style(domain, niche_name, rig, title)

    raw_hint = (sub_t or domain or main_t or title or "TOWN").strip().upper()
    first_tok = raw_hint.split()[0] if raw_hint else "TOWN"
    sign_hint = "".join(c for c in first_tok if c.isalnum())[:8] or "TOWN"

    fallback = _default_set(style_k, domain, main_t, sub_t, sign_hint)

    prompt = f"""You are a 3D environment architect for Blender animation.
Design an unmistakably authentic 3D world set for:
- Niche: {niche_name}
- Domain / Universe: {domain or '(open - derive from topic)'}
- Main Topic: {main_t or title} | Sub-Topic: {sub_t or '(none)'}
- World Blueprint Note: {(vbp.get('world_blueprint') or {}).get('architecture_detail', '')}

Choose:
1. "visual_style": one of {", ".join(DOMAIN_STYLES)}
2. "ground_texture": one of pixel_grass, cobble_street, asphalt_city, stud_plastic, concrete_bunker, neon_grid
3. "wall_texture": one of pixel_wood, pixel_stone, terracotta_plaster, stud_plastic, corrugated_metal, building_grid, neon_grid
4. "sky_style": "blocky_voxel" ONLY for pixel_voxel/Minecraft; else "standard"
5. "sign_text": short 1-word 3-7 letter uppercase store/landmark sign matching THIS domain & sub-topic (e.g. SAMOSA, VAULT, CRAFT, DOJO, LAB, HOME).
6. "hand_prop": one of {", ".join(HAND_PROPS)} held by lead character where iconic.
7. "set_pieces": 4 to 6 iconic 3D structures placed on the LEFT/RIGHT sides or background (abs(x) between 2.6 and 8.5, y between 3.8 and 16.0; ONLY center landmark may have x=0 if y >= 8.0!). Each item:
   {{"kind": "{"|".join(PIECE_TYPES)}", "x": -4.2, "y": 6.5, "scale": 1.1, "rot_z": 15, "color": "#hex", "label": "short"}}
8. "polyhaven_queries": 0 to 2 short CC0 3D prop keywords (ONLY for realistic_pbr / stylized_cartoon / heroic_epic outdoor scenes, e.g. ["wooden barrel", "street bench"]; use [] for pixel_voxel/stud_plastic!).

Return ONLY JSON."""

    out = dict(fallback)
    try:
        d = llm.generate_json(prompt, validate=lambda x: isinstance(x.get("set_pieces"), list) and len(x["set_pieces"]) >= 2)
        vs = str(d.get("visual_style") or style_k).lower()
        out["visual_style"] = vs if vs in DOMAIN_STYLES else style_k
        for k in ("ground_texture", "road_texture", "wall_texture"):
            if d.get(k):
                out[k] = str(d[k])
        if d.get("sky_style") in ("standard", "blocky_voxel"):
            out["sky_style"] = d["sky_style"]
        if d.get("sign_text"):
            s_tok = str(d["sign_text"]).strip().upper().split()[0]
            s_clean = "".join(c for c in s_tok if c.isalnum())[:8]
            if s_clean:
                out["sign_text"] = s_clean
        if str(d.get("hand_prop") or "").lower() in HAND_PROPS:
            out["hand_prop"] = str(d["hand_prop"]).lower()
        cleaned = []
        for idx, raw_p in enumerate(d["set_pieces"][:7]):
            cp = _clamp_piece(raw_p, idx, out["visual_style"])
            if cp:
                cleaned.append(cp)
        if cleaned:
            out["set_pieces"] = cleaned
        if isinstance(d.get("polyhaven_queries"), list):
            out["polyhaven_queries"] = [str(q)[:32] for q in d["polyhaven_queries"] if str(q).strip()][:2]
    except Exception as e:  # noqa: BLE001
        print(f"[domain_scene] using deterministic {style_k} set ({str(e)[:100]})")

    if out.get("polyhaven_queries") and out["visual_style"] not in ("pixel_voxel", "stud_plastic"):
        try:
            out["polyhaven_models"] = polyhaven.fetch_models_for_queries(out["polyhaven_queries"], max_items=2)
        except Exception as e:  # noqa: BLE001
            print(f"[domain_scene] polyhaven skipped ({str(e)[:90]})")
            out["polyhaven_models"] = []
    return out

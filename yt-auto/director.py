"""Director: plans consistent 3D cast, multi-shot camera angles, character poses/emotions,
and 3D environments (story_3d), with 2D storyboard fallback when needed.
"""
import math
import re

import config
import domain_scene
import llm
import scene_engine
import trend_learner
import trend_recipe

BATCH_2D = 5
BATCH_3D = 6
MOTION_MIN = 2

ENVS = ("suburban_street", "park_hill", "indoor_room", "temple_courtyard", "schoolyard", "arena", "tech_lab")
MOODS = ("daylight", "dawn", "sunset", "night")
POSES = ("walk", "run", "jump", "sit", "fall", "wave", "point", "handstand", "stone_freeze", "idle_talk", "climb", "sneak", "look_scope", "pull_lever", "hold_note", "cheer", "ride_bike")
EMOTIONS = ("neutral", "happy", "shocked", "angry", "sad", "crying", "determined")
CAMS = ("wide", "medium", "tracking", "closeup_face", "low_angle", "over_shoulder", "high_crowd", "climb_follow")
PROPS = ("cycle", "car", "cart", "wheelbarrow", "stroller", "sword_staff", "book_scroll", "laptop_screen", "trophy", "throne_bench", "ladder", "lever", "scope", "tank", "crate", "sign")
ATMOS = ("clear", "sunbeams", "mist", "rain", "sparks", "dust")
BODY_TYPES = ("plump", "thin", "standard", "heroic", "kid", "elder")
RIG_STYLES = ("cartoon", "heroic", "stylized", "blocky_voxel")
HAIR_STYLES = ("short", "bald", "spiky", "long", "bun")
FACE_FEATS = ("mustache", "glasses", "beard", "tilak", "scar")
ACCESSORIES = ("none", "hat", "cap", "crown", "turban", "helmet", "cape")


def _norm(w):
    return re.sub(r"[^\w]", "", str(w).lower(), flags=re.U)


def _clean_hex(val, fallback):
    s = str(val or "").strip()
    return s if re.fullmatch(r"#[0-9a-fA-F]{6}", s) else fallback


def _norm_char_entry(item: dict, cid_fallback: str, rig_style: str) -> dict:
    bt = str(item.get("body_type") or "standard").lower()
    if bt not in BODY_TYPES:
        bt = "standard"
    hs = str(item.get("hair_style") or "short").lower()
    if hs not in HAIR_STYLES:
        hs = "short"
    feats = [str(f).lower() for f in (item.get("face_features") or []) if str(f).lower() in FACE_FEATS]
    acc = str(item.get("accessory") or "none").lower()
    if acc not in ACCESSORIES:
        acc = "none"
    try:
        sc = max(0.75, min(1.22, float(item.get("scale") or (0.82 if bt == "kid" else 1.0))))
    except Exception:  # noqa: BLE001
        sc = 1.0
    return {
        "name": str(item.get("name") or cid_fallback)[:24],
        "rig_style": rig_style,
        "body_type": bt,
        "hair_style": hs,
        "face_features": feats[:4],
        "skin": _clean_hex(item.get("skin"), "#f5c29b"),
        "hair": _clean_hex(item.get("hair"), "#3b2820"),
        "shirt": _clean_hex(item.get("shirt"), "#3b82c4"),
        "pants": _clean_hex(item.get("pants"), "#2c3e50"),
        "scale": sc,
        "accessory": acc,
    }


def _default_cast(script):
    st = script.get("_story") or {}
    rstyle = str(st.get("rig_style") or "stylized").lower()
    if rstyle not in RIG_STYLES:
        rstyle = "stylized"
    chars = st.get("characters") or []
    if chars:
        out = {}
        for idx, ch in enumerate(chars[:4]):
            if isinstance(ch, dict):
                cid = re.sub(r"[^a-z0-9_]", "", str(ch.get("id") or ("hero" if idx == 0 else f"char{idx}")).lower())[:16] or "hero"
                out[cid] = _norm_char_entry(ch, cid, rstyle)
        if "hero" not in out and out:
            out["hero"] = dict(next(iter(out.values())))
        if out:
            return out
    return {
        "hero": {"name": "Hero", "rig_style": rstyle, "body_type": "standard", "hair_style": "short", "face_features": [],
                 "skin": "#f5c29b", "hair": "#3b2820", "shirt": "#3b82c4", "pants": "#1b7a8a", "scale": 1.0, "accessory": "none"},
        "companion": {"name": "Companion", "rig_style": rstyle, "body_type": "standard", "hair_style": "short", "face_features": [],
                      "skin": "#ffd6b0", "hair": "#4a3222", "shirt": "#d4883a", "pants": "#2c3e50", "scale": 0.98, "accessory": "none"},
    }


MUSIC_CUES = ("tension", "playful", "heroic", "calm", "climax")
CROWD_STYLES = ("zombie_horde", "villagers", "students", "fans", "guards", "neutral")


def build_cast(script: dict) -> dict:
    """Build ONE topic-authentic character cast sheet using researched subject traits & story context."""
    title = script.get("title", "")
    st = script.get("_story") or {}
    vbp = script.get("_visual_blueprint") or {}
    cb = vbp.get("character_blueprint") or {}
    rstyle = str(st.get("rig_style") or cb.get("rig_style") or "stylized").lower()
    if rstyle not in RIG_STYLES:
        rstyle = "stylized"
    researched_chars = st.get("characters") or []
    rc_lines = "\n".join(
        f"- {c.get('id')}: name={c.get('name')}, body={c.get('body_type')}, hair={c.get('hair_style')}, "
        f"features={c.get('face_features')}, shirt={c.get('shirt')}, pants={c.get('pants')}, acc={c.get('accessory')} ({c.get('role')})"
        for c in researched_chars if isinstance(c, dict)
    )
    vbp_line = (
        f"Analyzed Short Character Craft (STYLE ONLY - never override real character identities): "
        f"rig={cb.get('rig_style', rstyle)}, face={cb.get('face_style', '')}, proportions={cb.get('body_proportions', '')}, "
        f"outfit_detail={cb.get('outfit_detail', '')}, acting={cb.get('acting_energy', '')}\n"
    ) if cb else ""
    lines = "\n".join(f"{i}: {s.get('narration', '')[:120]}" for i, s in enumerate(script.get("scenes", [])[:14]))
    prompt = f"""You are a character designer for a 3D animated video titled "{title}" (rig_style="{rstyle}", genre="{st.get('genre_tone', 'general')}").
Researched Character Bible (MUST stay faithful to real looks & names!):
{rc_lines or '(derive authentic looks from topic & narration)'}
{vbp_line}

Narration summary:
{lines}

Define 2 to 4 recurring characters with accurate visual proportions, facial features, hair styles, and outfit hex colors matching the real subject.
Keep the main character id as "hero".
Return ONLY JSON:
{{"cast": [
  {{"id": "hero", "name": "actual character name", "body_type": "{"|".join(BODY_TYPES)}",
    "hair_style": "{"|".join(HAIR_STYLES)}", "face_features": ["mustache", "glasses"],
    "skin": "#f5c29b", "hair": "#2b1d14", "shirt": "#c0392b", "pants": "#2c3e50", "scale": 1.0,
    "accessory": "{"|".join(ACCESSORIES)}"}}
]}}"""
    try:
        d = llm.generate_json(prompt, validate=lambda x: isinstance(x.get("cast"), list) and len(x["cast"]) >= 1)
        out = {}
        for item in d["cast"][:4]:
            cid = re.sub(r"[^a-z0-9_]", "", str(item.get("id") or "hero").lower())[:16] or "hero"
            out[cid] = _norm_char_entry(item, cid, rstyle)
        if "hero" not in out:
            first_k = next(iter(out))
            out["hero"] = dict(out[first_k])
        return out
    except Exception as e:  # noqa: BLE001
        print(f"[director:3d] cast fallback ({str(e)[:100]})")
        return _default_cast(script)


def _clean_palette(raw_pal: dict | None, base_pal: dict | None) -> dict:
    bp = base_pal if isinstance(base_pal, dict) else {}
    rp = raw_pal if isinstance(raw_pal, dict) else {}
    return {
        "sky_top": _clean_hex(rp.get("sky_top"), _clean_hex(bp.get("sky_top"), "#4694e8")),
        "sky_horizon": _clean_hex(rp.get("sky_horizon"), _clean_hex(bp.get("sky_horizon"), "#b8defa")),
        "ground": _clean_hex(rp.get("ground"), _clean_hex(bp.get("ground"), "#5c9448")),
        "wall": _clean_hex(rp.get("wall"), _clean_hex(bp.get("wall"), "#d2b48c")),
        "accent": _clean_hex(rp.get("accent"), _clean_hex(bp.get("accent"), "#f0a830")),
    }


def _repair_scene_3d(
    raw,
    narration: str,
    cast: dict,
    idx: int,
    scene_note: str = "",
    default_pal: dict | None = None,
    default_atmo: str = "clear",
    default_crowd_style: str = "neutral",
    default_cue: str = "tension",
) -> dict:
    cast_ids = list(cast.keys())
    hero_id = "hero" if "hero" in cast else cast_ids[0]
    env = str(raw.get("env") or "suburban_street").lower()
    if env not in ENVS:
        env = "suburban_street"
    mood = str(raw.get("mood") or "daylight").lower()
    if mood not in ("daylight", "dawn", "sunset", "night"):
        mood = "daylight"
    atmo = str(raw.get("atmosphere") or default_atmo or "clear").lower()
    if atmo not in ATMOS:
        atmo = "clear"
    pal = _clean_palette(raw.get("palette"), default_pal)
    crowd = str(raw.get("crowd") or "none").lower()
    if crowd not in ("none", "few", "horde"):
        crowd = "none"
    crowd_style = str(raw.get("crowd_style") or default_crowd_style or "neutral").lower()
    if crowd_style not in CROWD_STYLES:
        crowd_style = default_crowd_style if default_crowd_style in CROWD_STYLES else "neutral"
    music_cue = str(raw.get("music_cue") or default_cue or "tension").lower()
    if music_cue not in MUSIC_CUES:
        music_cue = default_cue if default_cue in MUSIC_CUES else "tension"
    ov = str(raw.get("overlay") or "").strip().lower()
    if ov not in ("", "scope", "mist", "note"):
        ov = ""
    note_txt = str(raw.get("note_text") or scene_note or "").strip()[:70]
    if note_txt and not ov:
        ov = "note"

    props = []
    for p in (raw.get("props") or [])[:3]:
        if isinstance(p, dict):
            pk = str(p.get("kind") or "crate").lower()
            pos = p.get("pos") if isinstance(p.get("pos"), list) and len(p["pos"]) >= 2 else [2.2, 1.8]
            pto = p.get("to") if isinstance(p.get("to"), list) and len(p["to"]) >= 2 else pos
            props.append({
                "kind": pk if pk in PROPS else "crate",
                "pos": [max(-5.0, min(5.0, float(pos[0]))), max(-2.0, min(7.0, float(pos[1])))],
                "to": [max(-5.0, min(5.0, float(pto[0]))), max(-2.0, min(7.0, float(pto[1])))],
            })

    shots_in = [sh for sh in (raw.get("shots") or []) if isinstance(sh, dict)][:3]
    words = [w for w in narration.split() if w.strip()]
    cleaned_shots = []
    prev_pos: dict[str, list[float]] = {}
    for k, sh in enumerate(shots_in):
        cam = str(sh.get("cam") or ("wide" if k == 0 else "closeup_face")).lower()
        if cam not in CAMS:
            cam = "medium"
        fc = str(sh.get("focus_char") or hero_id).lower()
        if fc not in cast:
            fc = hero_id
        word = str(sh.get("word") or (words[min(len(words) - 1, int(k * len(words) / max(1, len(shots_in))))] if words else "start"))
        chars_clean = []
        has_locomotion = False
        for ci, ch in enumerate((sh.get("chars") or [])[:3]):
            if not isinstance(ch, dict):
                continue
            cid = str(ch.get("id") or hero_id).lower()
            if cid not in cast:
                cid = cast_ids[ci % len(cast_ids)]
            default_p0 = prev_pos.get(cid, [-0.8 + ci * 1.6, 0.0])
            p0 = ch.get("pos") if isinstance(ch.get("pos"), list) and len(ch["pos"]) >= 2 else default_p0
            x0 = max(-5.0, min(5.0, float(p0[0])))
            y0 = max(-4.0, min(14.0, float(p0[1])))
            if cid in prev_pos and math.hypot(x0 - prev_pos[cid][0], y0 - prev_pos[cid][1]) < 0.8:
                x0, y0 = prev_pos[cid]
            p1 = ch.get("to") if isinstance(ch.get("to"), list) and len(ch["to"]) >= 2 else [x0, y0]
            x1 = max(-5.0, min(5.0, float(p1[0])))
            y1 = max(-4.0, min(16.0, float(p1[1])))
            pose = str(ch.get("pose") or "idle_talk").lower()
            if pose not in POSES:
                pose = "idle_talk"
            if pose in ("walk", "run", "sneak", "ride_bike", "climb"):
                has_locomotion = True
                if math.hypot(x1 - x0, y1 - y0) < 1.5:
                    step_y = 5.8 if pose in ("run", "ride_bike") else (1.8 if pose == "climb" else 3.4)
                    y1 = (y0 + step_y) if (y0 + step_y <= 15.5) else max(-3.5, y0 - step_y)
                    x1 = max(-4.0, min(4.0, x0 + (0.45 if ci % 2 == 0 else -0.45)))
            emo = str(ch.get("emotion") or "neutral").lower()
            if emo not in EMOTIONS:
                emo = "neutral"
            prev_pos[cid] = [round(x1, 2), round(y1, 2)]
            chars_clean.append({
                "id": cid,
                "pos": [round(x0, 2), round(y0, 2)],
                "to": [round(x1, 2), round(y1, 2)],
                "pose": pose,
                "emotion": emo,
                "badge": str(ch.get("badge") or "")[:8] if str(ch.get("badge") or "").strip().isdigit() else "",
            })
        if has_locomotion and cam == "closeup_face":
            cam = "tracking"
        if not chars_clean:
            chars_clean = [{"id": hero_id, "pos": [0.0, 0.0], "to": [0.0, 0.0], "pose": "idle_talk", "emotion": "determined", "badge": ""}]
        cleaned_shots.append({"word": word, "cam": cam, "focus_char": fc, "chars": chars_clean})

    # Ensure at least 2 dynamic shots per scene (tracking/wide -> reaction close-up or action)
    if len(cleaned_shots) == 0:
        cleaned_shots = [
            {"word": words[0] if words else "start", "cam": "tracking", "focus_char": hero_id,
             "chars": [{"id": hero_id, "pos": [-0.4, 0.0], "to": [0.2, 4.0], "pose": "walk", "emotion": "neutral", "badge": ""}]},
            {"word": words[len(words) // 2] if len(words) > 2 else "now", "cam": "closeup_face", "focus_char": hero_id,
             "chars": [{"id": hero_id, "pos": [0.2, 4.0], "to": [0.2, 4.0], "pose": "point", "emotion": "shocked", "badge": ""}]},
        ]
    elif len(cleaned_shots) == 1:
        s0 = cleaned_shots[0]
        mid_w = words[len(words) // 2] if len(words) > 2 else s0["word"]
        c2 = [dict(c, pos=c["to"], pose=("point" if c["pose"] == "idle_talk" else c["pose"]), emotion=("shocked" if c["emotion"] == "neutral" else c["emotion"])) for c in s0["chars"]]
        cleaned_shots.append({"word": mid_w, "cam": "closeup_face" if s0["cam"] != "closeup_face" else "medium", "focus_char": s0["focus_char"], "chars": c2})

    return {
        "env": env,
        "mood": mood,
        "atmosphere": atmo,
        "palette": pal,
        "crowd": crowd,
        "crowd_style": crowd_style,
        "music_cue": music_cue,
        "overlay": ov,
        "note_text": note_txt,
        "props": props,
        "shots": cleaned_shots,
    }


def _story_3d_to_2d(sc3d: dict, narration: str) -> dict:
    """Create a synchronized 2D fallback storyboard matching the 3D scene's characters, actions, and trigger words."""
    words = [w for w in narration.split() if w.strip()]
    first_w = words[0] if words else "start"
    shots = sc3d.get("shots") or []
    objs, acts, seen = [], [], set()
    pose_map = {"run": "move", "walk": "move", "sneak": "move", "ride_bike": "move", "climb": "rise", "jump": "rise", "fall": "fall", "handstand": "spin",
                "wave": "pulse", "cheer": "pulse", "point": "highlight", "look_scope": "highlight", "hold_note": "highlight", "pull_lever": "shake", "stone_freeze": "shake", "sit": "shrink", "idle_talk": "pulse"}
    for sh in shots:
        trig = sh.get("word") or first_w
        for ci, ch in enumerate(sh.get("chars") or []):
            cid = ch.get("id") or "hero"
            if cid not in seen:
                seen.add(cid)
                objs.append({"id": cid, "obj": "person", "x": 0.35 + 0.3 * (ci % 2), "y": 0.62, "w": 0.25, "label": cid.title()})
                acts.append({"id": cid, "do": "appear", "word": first_w})
            do = pose_map.get(ch.get("pose", "idle_talk"), "pulse")
            act = {"id": cid, "do": do, "word": trig}
            if do == "move":
                act["to"] = [0.65 if ci % 2 == 0 else 0.35, 0.62]
            acts.append(act)
    if len(objs) < 2:
        objs.append({"id": "env_prop", "obj": "star", "x": 0.72, "y": 0.35, "w": 0.16, "label": (sc3d.get("env") or "Scene").split("_")[0].title()})
        acts.append({"id": "env_prop", "do": "appear", "word": first_w})
    if len(objs) < 3:
        objs.append({"id": "ground", "obj": "ground", "x": 0.5, "y": 0.92, "w": 1.0, "h": 0.18})
        acts.append({"id": "ground", "do": "appear", "word": first_w})
    return {"objects": objs[:6], "actions": acts[:14]}


def _ask_3d(
    items,
    cast: dict,
    portrait: bool,
    story_ctx: str = "",
    prev_env: str = "",
    beat_hints: dict | None = None,
    key_props: list[str] | None = None,
    visual_ctx: str = "",
    crowd_style: str = "neutral",
):
    cast_desc = ", ".join(f"{cid} ({c['name']}, {c.get('body_type', 'standard')})" for cid, c in cast.items())
    bh = beat_hints or {}
    lines = "\n".join(
        f'scene {i}: "{n}"' + (f"  [hint: {bh[i]}]" if i in bh else "")
        for i, n in items
    )
    cont = f"Previous scene environment: {prev_env}. Shift `env` naturally whenever the story moves to a new place or chapter so scenes do not repeat one room.\n" if prev_env else ""
    sb = f"Subject & Story Context:\n{story_ctx}\n" if story_ctx else ""
    vc = f"{visual_ctx}\n" if visual_ctx else ""
    kp = f"Preferred sub-topic props: {', '.join(key_props)}.\n" if key_props else ""
    prompt = f"""You are a cinematic 3D animation film director for a {'vertical animated Short' if portrait else '3D animated story'}.
Cast available (use ONLY these ids): {cast_desc}.
Environments: {", ".join(ENVS)}.
Moods: daylight, dawn, sunset, night.
Atmosphere: {", ".join(ATMOS)}.
Crowd density: none, few, horde.
Crowd style: {", ".join(CROWD_STYLES)} (default for this story: {crowd_style}).
Music cue: {", ".join(MUSIC_CUES)} (direct the soundtrack mood shift for each scene intentionally!).
Camera angles: {", ".join(CAMS)} (use high_crowd for crowds, climb_follow for climbing, wide/tracking for chases/riding, closeup_face for emotion).
Character poses: {", ".join(POSES)}.
Facial emotions: {", ".join(EMOTIONS)}.
Available 3D props: {", ".join(PROPS)}.
Optional FFmpeg overlay: "" | "scope" (looking through binoculars/periscope) | "note" (reading a message) | "mist" (mist/haze).

{sb}{vc}{kp}{cont}STRICT PLOT FIREWALL: Keep 100% of actions, props, and character beats faithful to THIS scene narration & Subject Context above; use the analyzed Shorts Visual Blueprint ONLY for 3D visual craft, camera energy, lighting polish, and music mood.
For EACH scene below, direct 2 to 3 smooth shots synced to EXACT words in that scene's narration:
- Match `env`, `mood`, `atmosphere`, `crowd_style`, `music_cue`, and `palette` hex colors (`sky_top`, `sky_horizon`, `ground`, `wall`, `accent`) to the REAL tone and setting of this story, and **vary `env` across story acts** (`2-4` distinct environments when characters move outdoors/indoors/landmarks) so the video feels cinematic rather than static.
- Shot 1: establish world/setting ("wide", "high_crowd", or "tracking") at the start of the scene.
- Shot 2-3: punch into expressions/action ("closeup_face", "medium", "low_angle", or "climb_follow") at exact emotional/action words! Use "over_shoulder" sparingly and NEVER during note reveals or climax pulls.
- Match the character pose physically to the narration (`ride_bike` with `cycle` prop, `climb` with `ladder`, `sneak` through crowds, `look_scope` for scopes, `pull_lever` for levers, `hold_note` for notes).
- Keep chest "badge" as "" unless the scene literally tracks a numeric countdown score.
- Keep characters moving meaningfully: for `walk`, `run`, `sneak`, or `ride_bike`, travel **3.5 to 7.0 meters forward** (`pos: [0.0, 0.0] -> to: [0.0, 5.5]`, `y` up to `14.0`, `x` in `[-1.8, 1.8]`) using `"tracking"` camera so 3D scenery visibly passes by! Place static props beside them (`x` around `±1.1`, `y` around `1.5..6.0`).

Scenes:
{lines}

Return ONLY JSON:
{{"scenes": [
  {{"i": 0, "env": "suburban_street", "mood": "daylight", "atmosphere": "sunbeams", "crowd": "few", "crowd_style": "{crowd_style}", "music_cue": "playful", "overlay": "", "note_text": "",
    "palette": {{"sky_top": "#4a9ae8", "sky_horizon": "#cbe6ff", "ground": "#769852", "wall": "#d9b98c", "accent": "#f0a830"}},
    "props": [{{"kind": "cycle", "pos": [1.8, 2.4], "to": [1.8, 2.4]}}],
    "shots": [
      {{"word": "exact word from scene", "cam": "tracking", "focus_char": "hero",
        "chars": [{{"id": "hero", "pos": [-0.4, 0.0], "to": [0.2, 4.8], "pose": "ride_bike", "emotion": "happy", "badge": ""}}]}},
      {{"word": "later word from scene", "cam": "closeup_face", "focus_char": "hero",
        "chars": [{{"id": "hero", "pos": [0.2, 4.8], "to": [0.2, 4.8], "pose": "idle_talk", "emotion": "shocked", "badge": ""}}]}}
    ]}}
]}}"""
    d = llm.generate_json(prompt, validate=lambda x: isinstance(x.get("scenes"), list))
    return {int(s["i"]): s for s in d["scenes"] if isinstance(s, dict) and "i" in s}


def direct_3d(script: dict, portrait: bool) -> dict:
    scenes = script.get("scenes") or []
    story_p = script.get("_story") or {}
    vbp = script.get("_visual_blueprint") or {}
    cast = script.get("cast") or build_cast(script)
    script["cast"] = cast
    wl = story_p.get("world_look") or {}
    wb = vbp.get("world_blueprint") or {}
    md = vbp.get("music_direction") or {}
    default_pal = _clean_palette(wl.get("palette") or wb.get("palette"), None)
    default_atmo = str(wl.get("atmosphere") or wb.get("atmosphere") or "clear").lower()
    if default_atmo not in ATMOS:
        default_atmo = "clear"
    default_crowd_style = str(wl.get("crowd_style") or wb.get("crowd_style") or "neutral").lower()
    if default_crowd_style not in CROWD_STYLES:
        default_crowd_style = "neutral"
    script["dimension"] = str(vbp.get("dimension") or story_p.get("dimension") or "3d_world")
    script["rig_style"] = str(story_p.get("rig_style") or next(iter(cast.values())).get("rig_style") or "stylized")
    script["music_style"] = str(story_p.get("music_style") or md.get("music_style") or "mystery_suspense")
    script["world_look"] = wl
    prof = script.get("_profile") or getattr(config, "ACTIVE_PROFILE", None) or {}
    if not script.get("domain_set"):
        dom_set = domain_scene.design_domain_set(prof, story_p, vbp, title=script.get("title", ""))
        script["domain_set"] = dom_set
    else:
        dom_set = script["domain_set"]
    print(f"[director:domain] style={dom_set.get('visual_style')} sign={dom_set.get('sign_text')} hand={dom_set.get('hand_prop')} pieces={len(dom_set.get('set_pieces') or [])} polyhaven={len(dom_set.get('polyhaven_models') or [])}")

    visual_ctx = trend_learner.visual_prompt_block(vbp) if vbp else ""
    story_ctx = ""
    beat_hints = {}
    if story_p:
        story_ctx = (
            f"Genre: {story_p.get('genre_tone', '')}; Premise: {story_p.get('premise', '')}; "
            f"World: {wl.get('setting_desc', story_p.get('setting', ''))}; "
            f"Key element: {story_p.get('chekhov_skill', '')}; Payoff: {story_p.get('twist_payoff', '')}"
        )
        rbeats = story_p.get("reaction_beats") or []
        for idx, b in enumerate(rbeats):
            if idx < len(scenes) and isinstance(b, dict):
                beat_hints[idx] = f"beat={b.get('beat')}, env={b.get('env')}, mood={b.get('mood', 'daylight')}, atmo={b.get('atmosphere', default_atmo)}, crowd={b.get('crowd', 'none')}, action={b.get('action')}"
    todo = [(i, s["narration"]) for i, s in enumerate(scenes)]
    got = {}
    prev_env = ""
    for k in range(0, len(todo), BATCH_3D):
        batch = todo[k:k + BATCH_3D]
        try:
            res = _ask_3d(
                batch, cast, portrait,
                story_ctx=story_ctx, prev_env=prev_env, beat_hints=beat_hints,
                key_props=story_p.get("key_props"), visual_ctx=visual_ctx, crowd_style=default_crowd_style,
            )
            got.update(res)
            last_idx = batch[-1][0]
            if last_idx in res and res[last_idx].get("env"):
                prev_env = res[last_idx]["env"]
        except Exception as e:  # noqa: BLE001
            print(f"[director:3d] batch failed ({str(e)[:140]}) - using deterministic 3D fallback for batch")

    rbeats = story_p.get("reaction_beats") or []
    kprops = story_p.get("key_props") or []
    last_env = (story_p.get("setting") if story_p.get("setting") in ENVS else (wb.get("env_archetype") if wb.get("env_archetype") in ENVS else "suburban_street"))
    base_cue = "playful" if script["music_style"] == "playful_comedy" else ("heroic" if script["music_style"] == "heroic_epic" else ("calm" if script["music_style"] == "calm_wonder" else "tension"))
    n_sc = max(1, len(scenes))
    for i, s in enumerate(scenes):
        raw = dict(got.get(i) or {})
        b = rbeats[i] if i < len(rbeats) and isinstance(rbeats[i], dict) else {}
        if not raw:
            if b.get("env") in ENVS:
                raw["env"] = b["env"]
            if b.get("mood") in MOODS:
                raw["mood"] = b["mood"]
            if b.get("atmosphere") in ATMOS:
                raw["atmosphere"] = b["atmosphere"]
            if b.get("crowd") in ("none", "few", "horde"):
                raw["crowd"] = b["crowd"]
            if kprops and i % 2 == 0:
                raw["props"] = [{"kind": kprops[0], "pos": [1.05, 1.2], "to": [1.05, 1.4]}]
        if not raw.get("env"):
            raw["env"] = last_env
        beat_name = str(b.get("beat") or "").lower()
        fallback_cue = "climax" if (beat_name in ("climax", "twist") or i >= int(0.72 * n_sc)) else base_cue
        sc3d = _repair_scene_3d(
            raw, s.get("narration", ""), cast, i,
            scene_note=str(s.get("note_text") or ""),
            default_pal=default_pal, default_atmo=default_atmo,
            default_crowd_style=default_crowd_style, default_cue=fallback_cue,
        )
        last_env = sc3d["env"]
        s["story_3d"] = sc3d
        if not s.get("story"):
            s["story"] = _story_3d_to_2d(sc3d, s.get("narration", ""))
        print(f"[director:3d] scene {i}: env={sc3d['env']} mood={sc3d['mood']} cue={sc3d['music_cue']} crowd={sc3d['crowd']}({sc3d['crowd_style']}) shots={[sh['cam'] for sh in sc3d['shots']]}")
    return script


# ---------------------------------------------------------------- 2D Fallback Director
def thin(story, narration):
    if not isinstance(story, dict):
        return "no storyboard"
    objs = [o for o in (story.get("objects") or []) if isinstance(o, dict)]
    acts = [a for a in (story.get("actions") or []) if isinstance(a, dict)]
    if len(objs) < 3:
        return "needs at least 3 related objects"
    moves = [a for a in acts if str(a.get("do", "")).lower() != "appear"]
    if len(moves) < MOTION_MIN + 1:
        return "needs at least 3 motion actions besides appear"
    words = {_norm(w) for w in narration.split()}
    bad = [a for a in acts if _norm(a.get("word")) not in words]
    if len(bad) > 0.3 * max(1, len(acts)):
        return "every action's word must be an exact word from the narration"
    ids = {str(o.get("id")) for o in objs}
    if any(str(a.get("id")) not in ids for a in acts):
        return "actions must use object ids that exist"
    return None


def _ask(items, portrait, feedback=None):
    lines = "\n".join(f'scene {i}: "{n}"' for i, n in items)
    fb = ""
    if feedback:
        fb = "\nYour previous storyboards were too weak:\n" + "\n".join(f"- scene {i}: {r}" for i, r in feedback.items()) + "\nFix these.\n"
    prompt = f"""You are the motion director of an explainer {'Short (vertical)' if portrait else 'video'}.
{scene_engine.story_prompt()}
{trend_recipe.director_block(portrait)}
{'IMPORTANT: the picture area of this vertical video is tall and narrow: lay objects out top to bottom, keep x between 0.2 and 0.8.' if portrait else 'Lay objects out left to right with clear gaps.'}

Write one storyboard for EACH scene below (keep trigger words exact).
{lines}
{fb}
Return ONLY JSON: {{"scenes":[{{"i": <scene number>, "story": {{...}}}}, ...]}}"""
    d = llm.generate_json(prompt, validate=lambda x: x["scenes"])
    return {int(s["i"]): s["story"] for s in d["scenes"] if isinstance(s, dict) and "i" in s and "story" in s}


def direct(script, portrait):
    is_3d_dim = (
        script.get("dimension") == "3d_world"
        or (script.get("_visual_blueprint") or {}).get("dimension") == "3d_world"
        or (script.get("_story") or {}).get("dimension") == "3d_world"
    )
    if getattr(config, "BLENDER_3D", True) and (getattr(config, "VISUAL_STYLE", "story_3d") == "story_3d" or is_3d_dim):
        try:
            return direct_3d(script, portrait)
        except Exception as e:  # noqa: BLE001
            print(f"[director:3d] failed ({str(e)[:140]}) - falling back to 2D storyboard")

    scenes = script["scenes"]
    try:
        todo = [(i, s["narration"]) for i, s in enumerate(scenes)]
        feedback = None
        for rnd in range(2):
            got = {}
            for k in range(0, len(todo), BATCH_2D):
                try:
                    got.update(_ask(todo[k:k + BATCH_2D], portrait, feedback))
                except Exception as e:  # noqa: BLE001
                    print(f"[director] batch failed: {str(e)[:160]}")
            weak = {}
            for i, narr in todo:
                st = got.get(i)
                why = thin(st, narr)
                if st is not None and (why is None or rnd == 1 or "story" not in scenes[i]):
                    scenes[i]["story"] = st
                if why:
                    weak[i] = why
            todo = [(i, n) for i, n in todo if i in weak]
            feedback = weak
            if not todo:
                break
        for i, s in enumerate(scenes):
            st = s.get("story") or {}
            print(f"[director] scene {i}: {len(st.get('objects') or [])} objects, {len(st.get('actions') or [])} actions")
    except Exception as e:  # noqa: BLE001
        print(f"[director] failed ({str(e)[:160]}) - scenes keep their template visuals")
    return script

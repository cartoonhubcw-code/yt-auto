"""Director: plans consistent 3D cast, multi-shot camera angles, character poses/emotions,
and 3D environments (story_3d), with 2D storyboard fallback when needed.
"""
import re

import config
import llm
import scene_engine
import trend_recipe

BATCH_2D = 5
BATCH_3D = 6
MOTION_MIN = 2

ENVS = ("suburban_street", "park_hill", "indoor_room", "temple_courtyard", "schoolyard", "arena", "tech_lab")
POSES = ("walk", "run", "jump", "sit", "fall", "wave", "point", "handstand", "stone_freeze", "idle_talk", "climb", "sneak", "look_scope", "pull_lever", "hold_note", "cheer")
EMOTIONS = ("neutral", "happy", "shocked", "angry", "sad", "crying", "determined")
CAMS = ("wide", "medium", "tracking", "closeup_face", "low_angle", "over_shoulder", "high_crowd", "climb_follow")
PROPS = ("cart", "wheelbarrow", "stroller", "sign", "car", "crate", "ladder", "lever", "scope", "tank")


def _norm(w):
    return re.sub(r"[^\w]", "", str(w).lower(), flags=re.U)


# ---------------------------------------------------------------- 3D Film Director
def _default_cast(script):
    return {
        "hero": {"name": "Hero", "skin": "#ffcc99", "hair": "#eb6e23", "shirt": "#e6edf5", "pants": "#1b7a8a", "scale": 1.0, "accessory": "none"},
        "friend": {"name": "Companion", "skin": "#ffd6b0", "hair": "#3b2820", "shirt": "#3b82c4", "pants": "#2c3e50", "scale": 0.98, "accessory": "none"},
        "elder": {"name": "Guide", "skin": "#f5c29b", "hair": "#d9dce0", "shirt": "#d4883a", "pants": "#4a3f35", "scale": 1.05, "accessory": "hat"},
    }


def _clean_hex(val, fallback):
    s = str(val or "").strip()
    return s if re.fullmatch(r"#[0-9a-fA-F]{6}", s) else fallback


def build_cast(script: dict) -> dict:
    """Create ONE consistent character cast sheet for the whole video."""
    title = script.get("title", "")
    lines = "\n".join(f"{i}: {s.get('narration', '')[:120]}" for i, s in enumerate(script.get("scenes", [])[:14]))
    prompt = f"""You are casting characters for a 3D animated video titled "{title}".
Narration summary:
{lines}

Define 2 to 4 recurring characters with consistent visual colors so they stay recognizable in every scene.
Keep the main protagonist id as "hero".
Return ONLY JSON:
{{"cast": [
  {{"id": "hero", "name": "short name", "skin": "#ffcc99", "hair": "#eb6e23", "shirt": "#e6edf5", "pants": "#1b7a8a", "scale": 1.0, "accessory": "none|hat|cap|crown"}}
]}}"""
    try:
        d = llm.generate_json(prompt, validate=lambda x: isinstance(x.get("cast"), list) and len(x["cast"]) >= 1)
        out = {}
        for item in d["cast"][:4]:
            cid = re.sub(r"[^a-z0-9_]", "", str(item.get("id") or "hero").lower())[:16] or "hero"
            out[cid] = {
                "name": str(item.get("name") or cid)[:24],
                "skin": _clean_hex(item.get("skin"), "#ffcc99"),
                "hair": _clean_hex(item.get("hair"), "#4a3222"),
                "shirt": _clean_hex(item.get("shirt"), "#3b82c4"),
                "pants": _clean_hex(item.get("pants"), "#2c3e50"),
                "scale": max(0.75, min(1.2, float(item.get("scale") or 1.0))),
                "accessory": str(item.get("accessory") or "none").lower(),
            }
        if "hero" not in out:
            first_k = next(iter(out))
            out["hero"] = out[first_k]
        return out
    except Exception as e:  # noqa: BLE001
        print(f"[director:3d] cast fallback ({str(e)[:100]})")
        return _default_cast(script)


def _repair_scene_3d(raw, narration: str, cast: dict, idx: int, scene_note: str = "") -> dict:
    cast_ids = list(cast.keys())
    hero_id = "hero" if "hero" in cast else cast_ids[0]
    env = str(raw.get("env") or "suburban_street").lower()
    if env not in ENVS:
        env = "suburban_street"
    mood = str(raw.get("mood") or "daylight").lower()
    if mood not in ("daylight", "dawn", "sunset", "night"):
        mood = "daylight"
    crowd = str(raw.get("crowd") or "none").lower()
    if crowd not in ("none", "few", "horde"):
        crowd = "none"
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
    for k, sh in enumerate(shots_in):
        cam = str(sh.get("cam") or ("wide" if k == 0 else "closeup_face")).lower()
        if cam not in CAMS:
            cam = "medium"
        fc = str(sh.get("focus_char") or hero_id).lower()
        if fc not in cast:
            fc = hero_id
        word = str(sh.get("word") or (words[min(len(words) - 1, int(k * len(words) / max(1, len(shots_in))))] if words else "start"))
        chars_clean = []
        for ci, ch in enumerate((sh.get("chars") or [])[:3]):
            if not isinstance(ch, dict):
                continue
            cid = str(ch.get("id") or hero_id).lower()
            if cid not in cast:
                cid = cast_ids[ci % len(cast_ids)]
            p0 = ch.get("pos") if isinstance(ch.get("pos"), list) and len(ch["pos"]) >= 2 else [-0.8 + ci * 1.6, 0.0]
            p1 = ch.get("to") if isinstance(ch.get("to"), list) and len(ch["to"]) >= 2 else p0
            pose = str(ch.get("pose") or "idle_talk").lower()
            if pose not in POSES:
                pose = "idle_talk"
            emo = str(ch.get("emotion") or "neutral").lower()
            if emo not in EMOTIONS:
                emo = "neutral"
            chars_clean.append({
                "id": cid,
                "pos": [max(-5.0, min(5.0, float(p0[0]))), max(-3.0, min(6.0, float(p0[1])))],
                "to": [max(-5.0, min(5.0, float(p1[0]))), max(-3.0, min(6.0, float(p1[1])))],
                "pose": pose,
                "emotion": emo,
                "badge": str(ch.get("badge") or "")[:8] if str(ch.get("badge") or "").strip().isdigit() else "",
            })
        if not chars_clean:
            chars_clean = [{"id": hero_id, "pos": [0.0, 0.0], "to": [0.0, 0.0], "pose": "idle_talk", "emotion": "determined", "badge": ""}]
        cleaned_shots.append({"word": word, "cam": cam, "focus_char": fc, "chars": chars_clean})

    # Ensure at least 2 dynamic shots per scene (wide/medium -> reaction close-up or tracking)
    if len(cleaned_shots) == 0:
        cleaned_shots = [
            {"word": words[0] if words else "start", "cam": "wide", "focus_char": hero_id,
             "chars": [{"id": hero_id, "pos": [-0.8, 0.0], "to": [0.4, 0.0], "pose": "walk", "emotion": "neutral", "badge": ""}]},
            {"word": words[len(words) // 2] if len(words) > 2 else "now", "cam": "closeup_face", "focus_char": hero_id,
             "chars": [{"id": hero_id, "pos": [0.4, 0.0], "to": [0.4, 0.0], "pose": "point", "emotion": "shocked", "badge": ""}]},
        ]
    elif len(cleaned_shots) == 1:
        s0 = cleaned_shots[0]
        mid_w = words[len(words) // 2] if len(words) > 2 else s0["word"]
        c2 = [dict(c, pos=c["to"], pose=("point" if c["pose"] == "idle_talk" else c["pose"]), emotion=("shocked" if c["emotion"] == "neutral" else c["emotion"])) for c in s0["chars"]]
        cleaned_shots.append({"word": mid_w, "cam": "closeup_face" if s0["cam"] != "closeup_face" else "medium", "focus_char": s0["focus_char"], "chars": c2})

    return {"env": env, "mood": mood, "crowd": crowd, "overlay": ov, "note_text": note_txt, "props": props, "shots": cleaned_shots}


def _story_3d_to_2d(sc3d: dict, narration: str) -> dict:
    """Create a synchronized 2D fallback storyboard matching the 3D scene's characters, actions, and trigger words."""
    words = [w for w in narration.split() if w.strip()]
    first_w = words[0] if words else "start"
    shots = sc3d.get("shots") or []
    objs, acts, seen = [], [], set()
    pose_map = {"run": "move", "walk": "move", "sneak": "move", "climb": "rise", "jump": "rise", "fall": "fall", "handstand": "spin",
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


def _ask_3d(items, cast: dict, portrait: bool, story_ctx: str = "", prev_env: str = "", beat_hints: dict | None = None):
    cast_desc = ", ".join(f"{cid} ({c['name']})" for cid, c in cast.items())
    bh = beat_hints or {}
    lines = "\n".join(
        f'scene {i}: "{n}"' + (f"  [hint: {bh[i]}]" if i in bh else "")
        for i, n in items
    )
    cont = f"Previous scene environment: {prev_env}. Keep environment continuous unless the narration clearly changes location.\n" if prev_env else ""
    sb = f"Story arc context:\n{story_ctx}\n" if story_ctx else ""
    prompt = f"""You are a cinematic 3D animation film director for a {'vertical animated Short' if portrait else '3D animated story'}.
Cast available (use ONLY these ids): {cast_desc}.
Environments: {", ".join(ENVS)}.
Moods: night, dawn, sunset, daylight.
Crowd density: none, few, horde (use "horde" whenever crowds/zombies/people gather!).
Camera angles: {", ".join(CAMS)} (use high_crowd for swarms, over_shoulder for tension, climb_follow for climbing, closeup_face for emotion).
Character poses: {", ".join(POSES)}.
Facial emotions: {", ".join(EMOTIONS)}.
Optional props: {", ".join(PROPS)}.
Optional FFmpeg overlay: "" | "scope" (looking through binoculars/periscope) | "note" (reading a handwritten message) | "mist" (mist/smoke release).

{sb}{cont}For EACH scene below, direct 2 to 3 smooth shots synced to EXACT words in that scene's narration:
- Shot 1: establish world/setting ("wide", "high_crowd", "over_shoulder", or "tracking") at the start of the scene.
- Shot 2-3: punch into reactions ("closeup_face", "low_angle", or "climb_follow") at exact emotional/action words!
- Match the character pose physically to the verb in narration (`climb` on ladders, `sneak` through crowds, `look_scope` through a scope, `pull_lever` for levers, `hold_note` for notes).
- Keep chest "badge" as "" unless the scene literally tracks a numeric countdown score (NO generic text stickers like DEFAULT/FAIL/LOCK!).
- Keep x between -4 and 4, y between -2 and 4.

Scenes:
{lines}

Return ONLY JSON:
{{"scenes": [
  {{"i": 0, "env": "suburban_street", "mood": "night", "crowd": "horde", "overlay": "", "note_text": "",
    "props": [{{"kind": "car", "pos": [2.2, 2.0], "to": [2.2, 2.0]}}],
    "shots": [
      {{"word": "exact word from scene", "cam": "high_crowd", "focus_char": "hero",
        "chars": [{{"id": "hero", "pos": [-0.8, 0.0], "to": [0.3, 0.2], "pose": "sneak", "emotion": "determined", "badge": ""}}]}},
      {{"word": "later word from scene", "cam": "closeup_face", "focus_char": "hero",
        "chars": [{{"id": "hero", "pos": [0.3, 0.2], "to": [0.3, 0.2], "pose": "stone_freeze", "emotion": "shocked", "badge": ""}}]}}
    ]}}
]}}"""
    d = llm.generate_json(prompt, validate=lambda x: isinstance(x.get("scenes"), list))
    return {int(s["i"]): s for s in d["scenes"] if isinstance(s, dict) and "i" in s}


def direct_3d(script: dict, portrait: bool) -> dict:
    scenes = script.get("scenes") or []
    cast = script.get("cast") or build_cast(script)
    script["cast"] = cast
    story_p = script.get("_story") or {}
    story_ctx = ""
    beat_hints = {}
    if story_p:
        story_ctx = (
            f"Premise: {story_p.get('premise', '')}; Setting: {story_p.get('setting', '')}; "
            f"Key skill/clue: {story_p.get('chekhov_skill', '')}; Payoff: {story_p.get('twist_payoff', '')}"
        )
        rbeats = story_p.get("reaction_beats") or []
        for idx, b in enumerate(rbeats):
            if idx < len(scenes) and isinstance(b, dict):
                beat_hints[idx] = f"beat={b.get('beat')}, env={b.get('env')}, crowd={b.get('crowd', 'none')}, action={b.get('action')}"
    todo = [(i, s["narration"]) for i, s in enumerate(scenes)]
    got = {}
    prev_env = ""
    for k in range(0, len(todo), BATCH_3D):
        batch = todo[k:k + BATCH_3D]
        try:
            res = _ask_3d(batch, cast, portrait, story_ctx=story_ctx, prev_env=prev_env, beat_hints=beat_hints)
            got.update(res)
            last_idx = batch[-1][0]
            if last_idx in res and res[last_idx].get("env"):
                prev_env = res[last_idx]["env"]
        except Exception as e:  # noqa: BLE001
            print(f"[director:3d] batch failed ({str(e)[:140]}) - using deterministic 3D fallback for batch")

    last_env = (story_p.get("setting") if story_p.get("setting") in ENVS else "suburban_street")
    for i, s in enumerate(scenes):
        raw = dict(got.get(i) or {})
        if not raw.get("env"):
            raw["env"] = last_env
        sc3d = _repair_scene_3d(raw, s.get("narration", ""), cast, i, scene_note=str(s.get("note_text") or ""))
        last_env = sc3d["env"]
        s["story_3d"] = sc3d
        if not s.get("story"):
            s["story"] = _story_3d_to_2d(sc3d, s.get("narration", ""))
        print(f"[director:3d] scene {i}: env={sc3d['env']} mood={sc3d['mood']} crowd={sc3d['crowd']} shots={[sh['cam'] for sh in sc3d['shots']]}")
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
    if getattr(config, "VISUAL_STYLE", "story_3d") == "story_3d" and getattr(config, "BLENDER_3D", True):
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

"""Imaginary story & 3D character-reaction blueprint source.

When category == "story" (or "relatable"), generates an original, dramatic fictional narrative
tailored to the user's niche, main_topic, sub_topic, and notes — built specifically with physical
actions, visual stakes, and emotional beats for 3D characters to act out (no fact-checking gate).

For factual categories (facts, myth_vs_truth, character, lessons, qa), builds a 3D reaction skit
wrapper around the verified facts without inventing false real-world claims.
"""
import llm


def _infer_rig_style(text: str) -> str:
    low = (text or "").lower()
    if any(k in low for k in ("roblox", "minecraft", "voxel", "lego", "blox")):
        return "blocky_voxel"
    if any(k in low for k in ("myth", "epic", "ramayan", "mahabharat", "hero", "superhero", "cricket", "sport", "warrior")):
        return "heroic"
    if any(k in low for k in ("cartoon", "anime", "toon", "comedy", "kids", "comic", "manga")):
        return "cartoon"
    return "stylized"


def build_story_source(
    profile: dict,
    category_type: str = "story",
    discovery: dict | None = None,
    material_text: str = "",
    notes: str = "",
) -> dict:
    cat = (category_type or "story").lower()
    is_pure_story = cat in ("story", "relatable")
    niche_name = profile.get("niche") or "General"
    main_t = profile.get("main_topic") or profile.get("label") or niche_name
    sub_t = profile.get("sub_topic") or ""
    topic_label = f"{main_t}: {sub_t}" if (main_t and sub_t and sub_t.lower() not in main_t.lower()) else (sub_t or main_t)

    syn = (discovery or {}).get("synthesis") or {}
    angle_hint = syn.get("unique_angle") or ""
    ideas_hint = "; ".join((syn.get("youtube_ideas") or [])[:4])
    avoid_hint = "; ".join((syn.get("avoid_patterns") or [])[:4])

    if is_pure_story:
        cat_instruction = (
            "CATEGORY MODE: CINEMATIC STORY.\n"
            "- Match the ACTUAL genre, humor, drama, or adventure tone of the Niche & Main Topic (e.g. bright slapstick adventure for a cartoon, heartfelt/epic drama for mythology/history, suspense ONLY for thriller/horror).\n"
            "- NEVER turn a comedy, cartoon, sports, history, or real-world topic into a dark sci-fi or Roblox glitch story!\n"
            "- Build a cohesive 10-12 beat story around the Topic & Sub-Topic with: strong opening hook -> authentic character behavior & early skill/goal -> escalating visual chaos/discovery -> climax using the sub-topic object/skill -> satisfying resolution + final callback.\n"
            "- Keep settings, outfits, props, and dialogue authentic to the researched universe."
        )
    elif "character" in cat or "profile" in cat:
        cat_instruction = (
            "CATEGORY MODE: CHARACTER PROFILE (factual + vivid 3D enactment).\n"
            "- Keep all lore/biographical details faithful to the retrieved reference material.\n"
            "- Spotlight who the character really is, their signature physical traits/outfit, iconic personality/acting quirks, and defining moments centered on the sub-topic."
        )
    elif "myth" in cat:
        cat_instruction = (
            "CATEGORY MODE: MYTH VS TRUTH (factual + dramatic 3D contrast).\n"
            "- Open with a popular misconception about the topic/sub-topic, test it visually in 3D, and prove the true researched facts."
        )
    elif "lesson" in cat:
        cat_instruction = (
            "CATEGORY MODE: LIFE LESSONS (authentic character episode + moral takeaway).\n"
            "- Enact a meaningful episode true to the character/subject and end with the practical life lesson shown visually."
        )
    else:
        cat_instruction = (
            f"CATEGORY MODE: {cat.upper()} (factual visual storytelling).\n"
            "- Keep real-world facts faithful to the reference material; NEVER invent fake dates, numbers, or statistics.\n"
            "- Have authentic topic characters visually enact and react to each fact around the sub-topic."
        )

    prompt = f"""You are a universal creative director & world-builder for 3D animated Shorts and videos.
Niche / Content: {niche_name}
Main Topic: {main_t}
Sub-Topic: {sub_t or '(none)'}
Topic Focus: {topic_label}
Category: {category_type}
User Notes: {notes[:500] if notes else '(none)'}
Unique Angle Hint: {angle_hint}
Trend Ideas (inspiration only): {ideas_hint}
Avoid Clichés: {avoid_hint}
Researched Reference Material (use this to match REAL characters, appearance, personality & setting!):
{material_text[:3200] if material_text else '(no web page retrieved — rely strictly on authentic well-known traits of the topic)'}

First, research & define the TRUE identity of "{topic_label}" within "{niche_name}":
- Identify the real characters' visual looks (body build: plump/thin/heroic/kid/elder/standard, skin tone, hair/baldness, mustache/glasses/beard/scar/tilak, exact iconic outfit colors, hat/crown/turban/cape).
- Choose the fitting `rig_style` (`cartoon`, `heroic`, `stylized` — use `blocky_voxel` ONLY if the topic is actually Roblox/Minecraft/Lego!).
- Design a **cinematic background atmosphere & color palette** (`sky_top`, `sky_horizon`, `ground`, `wall`, `accent`, plus `atmosphere`) tailored to THIS world and story (e.g. warm golden dusty market/town for sunny comedy, deep misted forest, bright stadium, neon lab, ancient stone courtyard).
- Pick `key_props` fitting `{sub_t or topic_label}` from: cycle, car, cart, sword_staff, book_scroll, laptop_screen, trophy, throne_bench, ladder, lever, scope, tank, crate, sign.

{cat_instruction}

Return ONLY JSON:
{{
  "genre_tone": "comedy_cartoon|heroic_epic|mystery_thriller|sci_fi_action|sports_inspirational|historical_drama|educational_explainer",
  "rig_style": "cartoon|heroic|stylized|blocky_voxel",
  "music_style": "playful_comedy|heroic_epic|mystery_suspense|calm_wonder",
  "premise": "1-2 sentence hook premise true to the topic, sub-topic & category",
  "setting": "primary 3D setting archetype (suburban_street, park_hill, indoor_room, temple_courtyard, schoolyard, arena, tech_lab)",
  "world_look": {{
    "setting_desc": "rich 1-sentence description of what the world & architecture look like",
    "atmosphere": "clear|sunbeams|mist|rain|sparks|dust",
    "palette": {{"sky_top": "#hex", "sky_horizon": "#hex", "ground": "#hex", "wall": "#hex", "accent": "#hex"}}
  }},
  "chekhov_skill": "key character trait, habit, or object planted early that drives the payoff",
  "key_props": ["cycle"],
  "characters": [
    {{
      "id": "hero",
      "name": "actual character name for this topic",
      "role": "authentic personality & relationship",
      "acting_style": "how this character moves, talks & reacts (e.g. energetic slapstick vs calm genius)",
      "body_type": "plump|thin|standard|heroic|kid|elder",
      "hair_style": "short|bald|spiky|long|bun",
      "face_features": ["mustache", "glasses"],
      "skin": "#ffcc99", "hair": "#2b1d14", "shirt": "#c0392b", "pants": "#2c3e50",
      "accessory": "none|hat|cap|crown|turban|helmet|cape"
    }}
  ],
  "reaction_beats": [
    {{
      "beat": "hook|setup|escalation|climax|twist|payoff",
      "env": "suburban_street|park_hill|indoor_room|temple_courtyard|schoolyard|arena|tech_lab",
      "mood": "daylight|dawn|sunset|night",
      "atmosphere": "clear|sunbeams|mist|rain|sparks|dust",
      "crowd": "none|few|horde",
      "what_happens": "concrete visual event in 1 sentence",
      "action": "walk|run|jump|sit|fall|wave|point|handstand|stone_freeze|idle_talk|climb|sneak|look_scope|pull_lever|hold_note|cheer|ride_bike",
      "emotion": "happy|shocked|angry|sad|crying|determined|neutral",
      "overlay": "optional '' | 'scope' | 'note:short message'",
      "speaker": "narrator|radio|npc"
    }}
  ],
  "twist_payoff": "the closing turn or takeaway true to the topic & category"
}}"""

    try:
        d = llm.generate_json(
            prompt,
            validate=lambda x: x.get("premise") and isinstance(x.get("reaction_beats"), list) and len(x["reaction_beats"]) >= 4,
        )
        d["is_pure_story"] = is_pure_story
        d.setdefault("rig_style", _infer_rig_style(f"{niche_name} {main_t} {sub_t}"))
        return d
    except Exception as e:  # noqa: BLE001
        print(f"[story_source] fallback ({str(e)[:120]})")
        rig = _infer_rig_style(f"{niche_name} {main_t} {sub_t}")
        mstyle = "playful_comedy" if rig == "cartoon" else ("heroic_epic" if rig == "heroic" else "calm_wonder")
        return {
            "is_pure_story": is_pure_story,
            "genre_tone": "comedy_cartoon" if rig == "cartoon" else "educational_explainer",
            "rig_style": rig,
            "music_style": mstyle,
            "premise": f"An unforgettable adventure around {topic_label} puts the main characters to the test.",
            "setting": "suburban_street",
            "world_look": {
                "setting_desc": f"Lively colorful world inspired by {topic_label}",
                "atmosphere": "sunbeams",
                "palette": {"sky_top": "#4a9ae8", "sky_horizon": "#cbe6ff", "ground": "#769852", "wall": "#d9b98c", "accent": "#f0a830"},
            },
            "chekhov_skill": f"mastering {sub_t or main_t}",
            "key_props": ["cycle"] if any(w in topic_label.lower() for w in ("cycle", "bike", "bicycle")) else ["sign"],
            "characters": [
                {"id": "hero", "name": main_t[:24], "role": f"lead character of {main_t}", "acting_style": "expressive and lively",
                 "body_type": "standard", "hair_style": "short", "face_features": [], "skin": "#f5c29b", "hair": "#2b1d14",
                 "shirt": "#e67e22", "pants": "#2c3e50", "accessory": "none"},
                {"id": "companion", "name": "Partner", "role": "smart loyal companion", "acting_style": "alert and expressive",
                 "body_type": "thin", "hair_style": "short", "face_features": [], "skin": "#ffd6b0", "hair": "#3b2820",
                 "shirt": "#3498db", "pants": "#34495e", "accessory": "none"},
            ],
            "reaction_beats": [
                {"beat": "hook", "env": "suburban_street", "mood": "daylight", "atmosphere": "sunbeams", "crowd": "few", "what_happens": f"A surprising moment kicks off around {topic_label}.", "action": "point", "emotion": "shocked", "overlay": "", "speaker": "narrator"},
                {"beat": "setup", "env": "suburban_street", "mood": "daylight", "atmosphere": "clear", "crowd": "few", "what_happens": f"The lead shows off their signature style with {sub_t or main_t}.", "action": "ride_bike" if "cycle" in topic_label.lower() else "walk", "emotion": "happy", "overlay": "", "speaker": "narrator"},
                {"beat": "escalation", "env": "park_hill", "mood": "daylight", "atmosphere": "dust", "crowd": "few", "what_happens": "Things spiral out of control faster than expected.", "action": "run", "emotion": "determined", "overlay": "", "speaker": "narrator"},
                {"beat": "climax", "env": "park_hill", "mood": "sunset", "atmosphere": "sunbeams", "crowd": "few", "what_happens": "A clever last-second move saves the situation.", "action": "jump", "emotion": "shocked", "overlay": "", "speaker": "narrator"},
                {"beat": "payoff", "env": "suburban_street", "mood": "sunset", "atmosphere": "sunbeams", "crowd": "few", "what_happens": "Everyone celebrates the hilarious/inspiring outcome together.", "action": "cheer", "emotion": "happy", "overlay": "", "speaker": "npc"},
            ],
            "twist_payoff": f"True teamwork resolves the challenge in classic {main_t} style.",
        }


def prompt_block(story_pack: dict) -> str:
    if not story_pack:
        return ""
    beats = "\n".join(
        f"  - [{b.get('beat')}] ({b.get('env', 'suburban_street')}, mood={b.get('mood', 'daylight')}, atmo={b.get('atmosphere', 'clear')}, crowd={b.get('crowd', 'none')}, speaker={b.get('speaker', 'narrator')}) "
        f"{b.get('what_happens')} [3D action: {b.get('action')}, emotion: {b.get('emotion')}"
        + (f", overlay: {b['overlay']}" if b.get("overlay") else "")
        + "]"
        for b in (story_pack.get("reaction_beats") or [])[:14]
    )
    chars = "; ".join(
        f"{c.get('id')} ({c.get('name', c.get('id'))}): {c.get('role')} [acting: {c.get('acting_style', 'lively')}, look: {c.get('body_type', 'standard')}, {c.get('face_features', [])}]"
        for c in (story_pack.get("characters") or [])[:4]
    )
    wl = story_pack.get("world_look") or {}
    kind_hdr = "SUBJECT & WORLD BLUEPRINT (stay 100% authentic to the chosen niche, topic, sub-topic & category):"
    skill_line = f"\n- KEY ELEMENT / SKILL: {story_pack.get('chekhov_skill')}" if story_pack.get("chekhov_skill") else ""
    props_line = f"\n- KEY PROPS: {', '.join(story_pack.get('key_props') or [])}" if story_pack.get("key_props") else ""
    return (
        f"{kind_hdr}\n"
        f"- GENRE TONE: {story_pack.get('genre_tone', 'storytelling')} | RIG STYLE: {story_pack.get('rig_style', 'stylized')}\n"
        f"- WORLD ATMOSPHERE: {wl.get('setting_desc', story_pack.get('setting', ''))} (atmo: {wl.get('atmosphere', 'clear')})\n"
        f"- PREMISE: {story_pack.get('premise')}{skill_line}{props_line}\n"
        f"- CHARACTERS: {chars}\n"
        f"- STORY BEATS:\n{beats}\n"
        f"- PAYOFF / CLOSING: {story_pack.get('twist_payoff')}"
    )

"""Imaginary story & 3D character-reaction blueprint source.

When category == "story" (or "relatable"), generates an original, dramatic fictional narrative
tailored to the user's niche, main_topic, sub_topic, and notes — built specifically with physical
actions, visual stakes, and emotional beats for 3D characters to act out (no fact-checking gate).

For factual categories (facts, myth_vs_truth, character, lessons, qa), builds a 3D reaction skit
wrapper around the verified facts without inventing false real-world claims.
"""
import llm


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
        mode_instruction = (
            "MODE: FIRST-PERSON CINEMATIC 3D STORY (immersive emotional narrative, NOT generic clickbait).\n"
            "- Write from the hero's FIRST-PERSON perspective ('In this world...', 'And me...', 'That night...').\n"
            "- NEVER use cliché internet horror tropes ('Never answer...', 'lag spike', 'ban screen', 'password alert').\n"
            "- Design a tightly connected 12-beat emotional adventure with real cause-and-effect:\n"
            "  * Beats 1-2 (WORLD HOOK + SCALE): Drop into a vivid rule of this world + sweeping visual scale (a quiet ritual, mystery, or curfew).\n"
            "  * Beats 3-4 (HAVEN + CHEKHOV'S SKILL): Show daily life with someone close (parent/grandparent/friend) AND establish one concrete physical skill/object that solves the climax later.\n"
            "  * Beat 5 (VISUAL CLUE): Discover an unmistakable visual sign of someone missing (an orange jacket, emblem, or signal seen from afar).\n"
            "  * Beats 6-8 (STEALTH JOURNEY + CLOSE CALL): Step outside into danger; weave continuously through obstacles/crowds with one breathless close call.\n"
            "  * Beat 9 (THE TRUTH): Discover what is REALLY happening (reversing what everyone feared — not monsters attacking, someone trying to help/reach something).\n"
            "  * Beat 10 (PHYSICAL CLIMAX): Use the skill from Beat 3 under real physical pressure (climbing, sneaking, reaching the top).\n"
            "  * Beat 11 (TACTILE PAYOFF + NOTE): Read a short handwritten/carved message + pull the lever/flip the switch.\n"
            "  * Beat 12 (REUNION + CALLBACK LOOP): Emotional reunion + the dangerous place transforms into hope, echoing Beat 1.\n"
            "- Keep locations continuous (2-4 main settings: indoor_room, suburban_street, park_hill, temple_courtyard, schoolyard, arena, tech_lab) and specify `crowd` density (`none|few|horde`).\n"
            "- Actions: walk|run|jump|sit|fall|wave|point|handstand|stone_freeze|idle_talk|climb|sneak|look_scope|pull_lever|hold_note|cheer."
        )
    else:
        mode_instruction = (
            f"MODE: 3D REACTION SKIT FOR '{cat.upper()}' (facts remain real; wrap them in a lively 3D character scenario).\n"
            "- Keep all real-world facts faithful to the reference material; NEVER invent fake dates, numbers, or statistics.\n"
            "- Open with a hook question/misconception, escalate curiosity through each fact, end with a clear takeaway.\n"
            "- Include `env`, `crowd` (`none|few|horde`), physical 3D `action`, and `emotion` on every beat."
        )

    prompt = f"""You are a cinematic story architect for immersive 3D animated Shorts and videos.
Niche: {niche_name}
Main topic: {main_t}
Sub-topic: {sub_t or '(none)'}
Topic focus: {topic_label}
User notes: {notes[:500] if notes else '(none)'}
Unique angle hint: {angle_hint}
YouTube trend inspirations (ideas only, NEVER copy): {ideas_hint}
Avoid clichés: {avoid_hint}
Background context (inspiration only): {material_text[:1200] if material_text else '(none)'}

{mode_instruction}

Return ONLY JSON:
{{
  "premise": "1-2 sentence world rule and personal emotional stake",
  "setting": "primary 3D setting (suburban_street, park_hill, indoor_room, temple_courtyard, schoolyard, arena, tech_lab)",
  "chekhov_skill": "specific physical skill or keepsake planted early that saves the day later",
  "characters": [
    {{"id": "hero", "role": "first-person narrator ('I'), clear visual outfit detail", "goal": "who/what they are trying to save or uncover"}},
    {{"id": "companion", "role": "elder, sibling, or missing loved one with a bright visual identifier (e.g. orange jacket)", "goal": "emotional anchor"}}
  ],
  "reaction_beats": [
    {{"beat": "hook|world_scale|haven_skill|clue|journey|close_call|truth|climax|payoff|reunion_loop",
      "env": "suburban_street|park_hill|indoor_room|temple_courtyard|schoolyard|arena|tech_lab",
      "crowd": "none|few|horde",
      "what_happens": "concrete visual event in 1 clear sentence",
      "action": "walk|run|jump|sit|fall|wave|point|handstand|stone_freeze|idle_talk|climb|sneak|look_scope|pull_lever|hold_note|cheer",
      "emotion": "happy|shocked|angry|sad|crying|determined|neutral",
      "overlay": "optional '' | 'scope' | 'note:short handwritten message'",
      "speaker": "narrator|radio|npc"}}
  ],
  "twist_payoff": "the emotional reversal, reunion, and transformed closing beat"
}}"""

    try:
        d = llm.generate_json(
            prompt,
            validate=lambda x: x.get("premise") and isinstance(x.get("reaction_beats"), list) and len(x["reaction_beats"]) >= 4,
        )
        d["is_pure_story"] = is_pure_story
        return d
    except Exception as e:  # noqa: BLE001
        print(f"[story_source] fallback ({str(e)[:120]})")
        return {
            "is_pure_story": is_pure_story,
            "premise": f"Every night in {topic_label}, everyone marches toward the silent tower while my family stays locked inside.",
            "setting": "suburban_street",
            "chekhov_skill": "climbing heights nobody else can reach",
            "characters": [
                {"id": "hero", "role": "young climber in a bright blue jacket", "goal": "find the missing parent"},
                {"id": "companion", "role": "missing parent in a bright orange coat", "goal": "leave the path open"},
            ],
            "reaction_beats": [
                {"beat": "hook", "env": "suburban_street", "crowd": "horde", "what_happens": f"In this world around {topic_label}, everyone marches in silence at midnight.", "action": "walk", "emotion": "neutral", "overlay": "", "speaker": "narrator"},
                {"beat": "world_scale", "env": "suburban_street", "crowd": "horde", "what_happens": "Crowds move down the empty avenue toward the distant signal tower.", "action": "point", "emotion": "shocked", "overlay": "", "speaker": "narrator"},
                {"beat": "haven_skill", "env": "indoor_room", "crowd": "few", "what_happens": "Inside our safe shelter, I practice climbing beams above everyone else.", "action": "climb", "emotion": "determined", "overlay": "", "speaker": "narrator"},
                {"beat": "clue", "env": "indoor_room", "crowd": "none", "what_happens": "Looking through the scope, I spot a familiar bright orange coat in the crowd.", "action": "look_scope", "emotion": "shocked", "overlay": "scope", "speaker": "narrator"},
                {"beat": "journey", "env": "suburban_street", "crowd": "horde", "what_happens": "I slip outside and walk quietly right inside the moving line.", "action": "sneak", "emotion": "determined", "overlay": "", "speaker": "narrator"},
                {"beat": "close_call", "env": "suburban_street", "crowd": "horde", "what_happens": "A shadow turns beside me and I freeze, holding my breath until it looks away.", "action": "stone_freeze", "emotion": "shocked", "overlay": "", "speaker": "narrator"},
                {"beat": "truth", "env": "tech_lab", "crowd": "horde", "what_happens": "A cracked speaker overhead repeats: climb to the top to release the cure.", "action": "point", "emotion": "crying", "overlay": "", "speaker": "radio"},
                {"beat": "climax", "env": "tech_lab", "crowd": "few", "what_happens": "Hands grab for me as I climb higher into the wind above the rooftops.", "action": "climb", "emotion": "determined", "overlay": "", "speaker": "narrator"},
                {"beat": "payoff", "env": "tech_lab", "crowd": "none", "what_happens": "At the top waits a handwritten note and one heavy release lever.", "action": "hold_note", "emotion": "crying", "overlay": "note:IF YOU MADE IT HERE, FINISH WHAT I STARTED.", "speaker": "narrator"},
                {"beat": "reunion_loop", "env": "park_hill", "crowd": "few", "what_happens": "I pull the lever, the mist clears, and a familiar voice calls out from below.", "action": "pull_lever", "emotion": "happy", "overlay": "", "speaker": "npc"},
            ],
            "twist_payoff": "The tower becomes a bright beacon and we climb it together under clear skies.",
        }


def prompt_block(story_pack: dict) -> str:
    if not story_pack:
        return ""
    beats = "\n".join(
        f"  - [{b.get('beat')}] ({b.get('env', 'suburban_street')}, crowd={b.get('crowd', 'none')}, speaker={b.get('speaker', 'narrator')}) "
        f"{b.get('what_happens')} [3D action: {b.get('action')}, emotion: {b.get('emotion')}"
        + (f", overlay: {b['overlay']}" if b.get("overlay") else "")
        + "]"
        for b in (story_pack.get("reaction_beats") or [])[:14]
    )
    chars = "; ".join(f"{c.get('id')}: {c.get('role')}" for c in (story_pack.get("characters") or [])[:4])
    kind_hdr = "IMAGINARY STORY BLUEPRINT (first-person cinematic narrative — keep scenes deeply connected):" if story_pack.get("is_pure_story") else "3D REACTION SCENARIO (wrap verified facts in these character reactions):"
    skill_line = f"\n- CHEKHOV'S SKILL/CLUE: {story_pack.get('chekhov_skill')}" if story_pack.get("chekhov_skill") else ""
    return (
        f"{kind_hdr}\n"
        f"- PREMISE: {story_pack.get('premise')}\n"
        f"- SETTING: {story_pack.get('setting')}{skill_line}\n"
        f"- CHARACTERS: {chars}\n"
        f"- REACTION BEATS:\n{beats}\n"
        f"- PAYOFF / TWIST: {story_pack.get('twist_payoff')}"
    )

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
            "MODE: PURE IMAGINARY STORY (100% creative fiction inspired by the topic).\n"
            "- Design a complete, gripping 10-beat story arc with a STRONG opening hook and a COMPLETE, memorable ending:\n"
            "  * Beat 1 (HOOK): Drop straight into an unusual rule, countdown, mystery, or danger (zero slow intro).\n"
            "  * Beats 2-3 (SETUP): Show the hero's normal life, goal, or flaw under that rule.\n"
            "  * Beats 4-6 (ESCALATION): Stakes rise fast; a mistake or obstacle makes things worse.\n"
            "  * Beats 7-8 (CRISIS): Peak panic/danger where everything seems lost (counter near 0, trap closing, etc.).\n"
            "  * Beat 9 (TWIST): Clever realization or unexpected reversal that flips the situation.\n"
            "  * Beat 10 (PAYOFF + ENDING): Satisfying resolution & emotional/funny final twist that ties back to Beat 1.\n"
            "- Every beat MUST specify the location (`env`), physical 3D action (`walk|run|jump|sit|fall|wave|point|handstand|stone_freeze|idle_talk`), "
            "and strong facial emotion (`happy|shocked|angry|sad|crying|determined`)."
        )
    else:
        mode_instruction = (
            f"MODE: 3D REACTION SKIT FOR '{cat.upper()}' (facts remain real; wrap them in a lively 3D character scenario).\n"
            "- Keep all real-world facts faithful to the reference material; NEVER invent fake dates, numbers, or statistics.\n"
            "- Open with a hook question/misconception, escalate curiosity through each fact, end with a clear takeaway.\n"
            "- Include `env`, physical 3D `action`, and `emotion` on every beat so characters react vividly."
        )

    prompt = f"""You are a creative story architect for fast-paced 3D animated Shorts and videos.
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
  "premise": "1-2 sentence hook premise with clear stakes",
  "setting": "main 3D world look (suburban_street, park_hill, indoor_room, temple_courtyard, schoolyard, arena, tech_lab)",
  "characters": [
    {{"id": "hero", "role": "short role & personality", "goal": "what they want or fear"}},
    {{"id": "friend", "role": "companion/witness/rival", "goal": "how they react"}}
  ],
  "reaction_beats": [
    {{"beat": "hook|setup|escalation|crisis|twist|payoff",
      "env": "suburban_street|park_hill|indoor_room|temple_courtyard|schoolyard|arena|tech_lab",
      "what_happens": "concrete visual event in 1 sentence",
      "action": "walk|run|jump|sit|fall|wave|point|handstand|stone_freeze|idle_talk",
      "emotion": "happy|shocked|angry|sad|crying|determined|neutral",
      "prop_or_counter": "optional visual prop or counter state (e.g. 'counter: 300 -> 0' or 'stroller rolling')"}}
  ],
  "twist_payoff": "the surprising turn and complete closing beat"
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
            "premise": f"A ticking rule in {topic_label} puts the hero in a sudden race against time.",
            "setting": "suburban_street",
            "characters": [
                {"id": "hero", "role": f"determined hero in {topic_label}", "goal": "survive the challenge"},
                {"id": "friend", "role": "worried companion", "goal": "warn the hero"},
            ],
            "reaction_beats": [
                {"beat": "hook", "env": "suburban_street", "what_happens": f"A strange rule suddenly traps everyone in {topic_label}.", "action": "point", "emotion": "shocked", "prop_or_counter": "counter: 100"},
                {"beat": "setup", "env": "suburban_street", "what_happens": "The hero carelessly wastes their chances while others watch.", "action": "run", "emotion": "happy", "prop_or_counter": "counter: 50"},
                {"beat": "escalation", "env": "park_hill", "what_happens": "A sudden danger rushes down the hill and panic breaks out.", "action": "run", "emotion": "determined", "prop_or_counter": "counter: 10"},
                {"beat": "crisis", "env": "park_hill", "what_happens": "The hero hits zero and freezes right before reaching safety.", "action": "fall", "emotion": "crying", "prop_or_counter": "counter: 0"},
                {"beat": "twist", "env": "park_hill", "what_happens": "The hero discovers a clever loophole and flips the situation.", "action": "handstand", "emotion": "determined", "prop_or_counter": "counter: 0"},
                {"beat": "payoff", "env": "suburban_street", "what_happens": "Everyone copies the hero's clever trick and cheers together.", "action": "wave", "emotion": "happy", "prop_or_counter": "WIN"},
            ],
            "twist_payoff": "Clever thinking turns a total disaster into a viral twist everyone copies.",
        }


def prompt_block(story_pack: dict) -> str:
    if not story_pack:
        return ""
    beats = "\n".join(
        f"  - [{b.get('beat')}] ({b.get('env', 'suburban_street')}) {b.get('what_happens')} "
        f"[3D action: {b.get('action')}, emotion: {b.get('emotion')}"
        + (f", prop/counter: {b['prop_or_counter']}" if b.get("prop_or_counter") else "")
        + "]"
        for b in (story_pack.get("reaction_beats") or [])[:10]
    )
    chars = "; ".join(f"{c.get('id')}: {c.get('role')}" for c in (story_pack.get("characters") or [])[:4])
    kind_hdr = "IMAGINARY STORY BLUEPRINT (creative narrative — bring these dramatic beats & 3D reactions to life):" if story_pack.get("is_pure_story") else "3D REACTION SCENARIO (wrap verified facts in these character reactions):"
    return (
        f"{kind_hdr}\n"
        f"- PREMISE: {story_pack.get('premise')}\n"
        f"- SETTING: {story_pack.get('setting')}\n"
        f"- CHARACTERS: {chars}\n"
        f"- REACTION BEATS:\n{beats}\n"
        f"- PAYOFF / TWIST: {story_pack.get('twist_payoff')}"
    )

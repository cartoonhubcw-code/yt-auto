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
            "- Invent a gripping, emotional, or high-stakes fictional story centered on the topic/sub-topic.\n"
            "- Give the hero a clear rule, ticking problem, secret, or sudden crisis that escalates fast.\n"
            "- Every beat MUST have visible physical action (running, falling, jumping, freezing, handstand, chasing, hiding, rescuing) "
            "and strong facial emotion (happy, shocked, angry, sad, crying, determined) so 3D characters can act it out.\n"
            "- Include a visual counter, score, or glowing prop state if it raises tension (optional, e.g. '300 -> 0', 'HP 100 -> 1').\n"
            "- End with an unexpected twist or emotional payoff that loops back to the opening line."
        )
    else:
        mode_instruction = (
            f"MODE: 3D REACTION SKIT FOR '{cat.upper()}' (facts remain real; wrap them in a lively 3D character scenario).\n"
            "- Keep all real-world facts faithful to the reference material; NEVER invent fake dates, numbers, or statistics.\n"
            "- Create a 2-character or presenter-plus-crowd visual scenario where a character reacts with curiosity, shock, or realization "
            "as each fact/myth-vs-truth is demonstrated with 3D props and counters."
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
  "setting": "main 3D world look (e.g. suburban street + park hill + river, or temple courtyard, or game island)",
  "characters": [
    {{"id": "hero", "role": "short role & personality", "goal": "what they want or fear"}}
  ],
  "reaction_beats": [
    {{"beat": "hook|setup|escalation|crisis|twist|payoff",
      "what_happens": "concrete visual event in 1 sentence",
      "action": "walk|run|jump|sit|fall|wave|point|handstand|stone_freeze|idle_talk",
      "emotion": "happy|shocked|angry|sad|crying|determined|neutral",
      "prop_or_counter": "optional visual prop or counter state (e.g. 'counter: 300 -> 0' or 'stroller rolling')"}}
  ],
  "twist_payoff": "the surprising turn and closing beat"
}}"""

    try:
        d = llm.generate_json(
            prompt,
            validate=lambda x: x.get("premise") and isinstance(x.get("reaction_beats"), list) and len(x["reaction_beats"]) >= 3,
        )
        d["is_pure_story"] = is_pure_story
        return d
    except Exception as e:  # noqa: BLE001
        print(f"[story_source] fallback ({str(e)[:120]})")
        return {
            "is_pure_story": is_pure_story,
            "premise": f"A sudden unexpected crisis hits {topic_label}, forcing the hero into a race against time.",
            "setting": f"Stylized 3D world inspired by {topic_label}",
            "characters": [
                {"id": "hero", "role": f"determined hero in {topic_label}", "goal": "solve the crisis before time runs out"},
                {"id": "friend", "role": "surprised companion", "goal": "warn the hero"},
            ],
            "reaction_beats": [
                {"beat": "hook", "what_happens": f"A strange rule/event changes everything in {topic_label}.", "action": "point", "emotion": "shocked", "prop_or_counter": ""},
                {"beat": "escalation", "what_happens": "The hero rushes forward as the stakes climb.", "action": "run", "emotion": "determined", "prop_or_counter": ""},
                {"beat": "crisis", "what_happens": "A sudden obstacle knocks the hero down.", "action": "fall", "emotion": "crying", "prop_or_counter": ""},
                {"beat": "twist", "what_happens": "The hero spots a clever unconventional way out.", "action": "jump", "emotion": "happy", "prop_or_counter": ""},
                {"beat": "payoff", "what_happens": "Everyone celebrates as the world transforms.", "action": "wave", "emotion": "happy", "prop_or_counter": ""},
            ],
            "twist_payoff": "Clever thinking turns disaster into a surprising victory.",
        }


def prompt_block(story_pack: dict) -> str:
    if not story_pack:
        return ""
    beats = "\n".join(
        f"  - [{b.get('beat')}] {b.get('what_happens')} (3D action: {b.get('action')}, emotion: {b.get('emotion')}"
        + (f", prop/counter: {b['prop_or_counter']}" if b.get("prop_or_counter") else "")
        + ")"
        for b in (story_pack.get("reaction_beats") or [])[:8]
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

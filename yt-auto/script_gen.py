import json
from pathlib import Path

import config
import llm
import niche
import ramayana_prompts
import scene_engine
import style


def _fix(prompt):
    """Without the Devanagari voice option, drop every mention of the 'speech' field."""
    if getattr(config, "SPEECH_DEVANAGARI", False):
        return prompt
    prompt = prompt.replace('"speech": "...", ', "")
    return "\n".join(l for l in prompt.split("\n") if not l.startswith('- "speech"'))


def _validate(d):
    assert d.get("title") and d.get("scenes"), "missing title/scenes"
    for s in d["scenes"]:
        assert s.get("narration") and s.get("visual_keyword"), "scene missing fields"
        if getattr(config, "SPEECH_DEVANAGARI", False) and not s.get("speech"):
            raise AssertionError("scene missing 'speech' (Devanagari voice line)")


# A Short must be complete by itself: never send people away to another video
_BANNED = ["full video", "poora video", "pura video", "puri video", "poori video", "long video", "next video",
           "part 2", "part two", "description", "link in", "check the channel", "watch the full",
           "पूरा वीडियो", "पूरी वीडियो", "लिंक", "डिस्क्रिप्शन", "पार्ट 2", "अगले वीडियो"]


def _validate_short(d):
    _validate(d)
    n = sum(len(s["narration"].split()) for s in d["scenes"])
    assert 0.6 * config.SHORT_WORDS <= n <= 1.45 * config.SHORT_WORDS, f"short has {n} words"
    for s in d["scenes"]:
        txt = (s["narration"] + " " + s.get("speech", "")).lower()
        for b in _BANNED:
            assert b not in txt, f"short sends people elsewhere ('{b}') - it must be complete by itself"


_SPEAK_HINGLISH = """- VOICE (Hinglish): Write the way an energetic Indian storyteller TALKS to a friend — natural Hinglish (everyday conversational Hindi + simple English words like game, hero, timer, twist, level). Short punchy lines (6-13 words), cliffhanger connectors ("Lekin tabhi...", "Par kisi ko nahi pata tha...", "Ab dekho kya hota hai..."), and vivid visual verbs. Never sound like a textbook.
- "speech": the EXACT SAME sentences as "narration" written for Hindi voice synthesis: Hindi words in Devanagari, English/tech/game terms kept in English letters. Same word count and exact word order as "narration" so word captions stay 100% in sync! Use "," and "।" and "?" and "..." for dramatic pauses. "narration" stays in Roman letters (Hinglish) for on-screen captions."""

_SPEAK_ENGLISH = """- VOICE (English): Write in the authentic voice and energy matching the Subject & Category in the blueprint (playful witty adventure for cartoons, vivid dramatic storytelling for epics/mysteries, crisp engaging narration for facts/profiles). Short rhythmic sentences with natural cadence, expressive dialogue quotes where fitting, and zero generic AI filler."""


def _speak_rules():
    if str(getattr(config, "LANGUAGE", "English")).lower() == "hinglish":
        return _SPEAK_HINGLISH
    return _SPEAK_ENGLISH


_SPEAK = _SPEAK_HINGLISH


# Plain strings (not f-strings) so the JSON examples reach the model exactly as written.
_VISUALS_2D = """- "visual": an animation for the scene. "type" must be one of:
    "flow"    -> {"type":"flow","steps":["3-5 short steps, max 4 words each"]}  (processes, how-it-works)
    "cycle"   -> {"type":"cycle","steps":["3-6 short steps"],"text":"centre label"}  (loops, repeating systems)
    "bars"    -> {"type":"bars","unit":" km","items":[{"label":"x","value":10},{"label":"y","value":50}],"text":"caption"}  (comparisons; ONLY real numbers you are sure of, otherwise use flow)
    "counter" -> {"type":"counter","value":31000,"unit":"km/h","label":"caption"}  (one big real number you are sure of)
    "orbit"   -> {"type":"orbit","center":"Earth","items":["Moon","Satellite"]}  (things moving around a centre)
    "wave"    -> {"type":"wave","text":"caption"}  (sound, light, radio, signals)
    "blocks"  -> {"type":"blocks","text":"caption"}  (splitting, dividing, rearranging, fractions, puzzles)
    "particles" -> {"type":"particles","mode":"fill|pressure|leak|flow|heat","label":"Electrons","value_from":0,"value":100,"unit":"V"}  (glass cage full of glowing particles + plaque with a counting number: electrons, atoms, molecules, data, heat, pressure, leaking/escaping things. value/unit optional, only real numbers)
    "layers"  -> {"type":"layers","label":"Memory cells"}  (a stacked lattice of glass cells lighting up: memory, storage, networks, cells, pixels, many tiny units)
    "chip"    -> {"type":"chip","label":"CPU"}  (circuit board with glowing signals: processors, computers, phones, electronics, AI hardware)
    "kinetic" -> {"type":"kinetic","words":["Billions","of","tiny","cages"]}  (motion-graphics typography: 2-5 big words slam in, last one highlighted; great for hooks and key claims)
    "stock"   -> {"type":"stock"}  (use for at most 1 scene; real-world footage)"""

_VISUALS_3D = """    "3d_cut"   -> {"type":"3d_cut","text":"caption"}   REAL 3D render: a block cut by a knife, halves slid and rejoined (division, fractions, paradoxes, splitting)
    "3d_stack" -> {"type":"3d_stack","text":"caption"}  REAL 3D render: blocks dropping into a tower (layers, stages, building up)
    "3d_gears" -> {"type":"3d_gears","text":"caption"}  REAL 3D render: meshing gears (machines, mechanisms, cause and effect)
  The three 3d_ types are slow to render: use AT MOST ONE 3d_ scene per video, and only if a physical object demo genuinely fits the topic; otherwise use none."""

# long video: 2D types + the optional 3D ones
_LONG_VISUALS = _VISUALS_2D.replace('    "stock"', _VISUALS_3D.split("\n  The three")[0] + '\n    "stock"') \
    + "\n  " + _VISUALS_3D.split("\n  ")[-1] + "\n  Prefer particles / layers / chip / kinetic for science and technology topics (they look the most like a premium 3D explainer). Use at least 2 of them and at least 4 different types across the video. Keep every label very short."
# short video: 2D only, fewer scenes
_SHORT_VISUALS = _VISUALS_2D.replace('    "stock"', _VISUALS_3D.split("\n  The three")[0] + '\n    "stock"') \
    + "\n  The 3d_ types are real 3D renders (the most eye-catching look). For a Short: if the topic has ANY physical, mechanical, splitting or building angle, make scene 1 (the hook) a 3d_ scene, and use at most 2 3d_ scenes in total; otherwise use none." \
    + "\n  Use kinetic for the hook (scene 1) unless a 3d_ scene fits better, and prefer particles / layers / chip for the explanation scenes. Use at least 3 different types. Keep every label very short."


def _with_fallback(fn, *a):
    """If Gemini cannot produce the Devanagari voice lines, make the script without them (the Roman text is read instead)
    rather than losing the whole day's video."""
    try:
        return fn(*a)
    except llm.QuotaExhausted:
        raise  # out of quota: retrying without Devanagari cannot help and would only burn more requests
    except RuntimeError as e:
        if not getattr(config, "SPEECH_DEVANAGARI", False):
            raise
        print(f"[script] Devanagari voice lines failed ({str(e)[:160]}); retrying without them")
        config.SPEECH_DEVANAGARI = False
        try:
            return fn(*a)
        finally:
            config.SPEECH_DEVANAGARI = True


def write_script(topic: str, focus=None, extra: str = "", profile=None, material_block: str = "", recipe_block: str = "", discovery_block: str = "", story_block: str = "") -> dict:
    return _with_fallback(_write_script, topic, focus, extra, profile, material_block, recipe_block, discovery_block, story_block)


def write_short_script(topic: str, long_script=None, focus=None, extra: str = "", profile=None, material_block: str = "", recipe_block: str = "", discovery_block: str = "", story_block: str = "") -> dict:
    return _with_fallback(_write_short_script, topic, focus, extra, profile, material_block, recipe_block, discovery_block, story_block)


def _active_profile(focus, profile):
    if isinstance(profile, dict) and profile:
        return profile
    if isinstance(focus, dict) and focus:
        return focus
    if focus:
        return niche.get_preset(str(focus))
    return getattr(config, "ACTIVE_PROFILE", None) or niche.build_profile("", "")


def _write_script(topic: str, focus=None, extra: str = "", profile=None, material_block: str = "", recipe_block: str = "", discovery_block: str = "", story_block: str = "") -> dict:
    prof = _active_profile(focus, profile)
    if prof.get("is_ramayana"):
        extra_full = "\n".join(x for x in (story_block, discovery_block, extra) if x)
        return llm.generate_json(_fix(ramayana_prompts.long_prompt(topic, _SPEAK, prof.get("key") or focus, extra_full)), validate=_validate)
    prompt = f"""You write scripts for a faceless 3D animated YouTube channel about {prof.get('niche') or config.NICHE}, for {config.AUDIENCE}.
Topic: "{topic}" | Domain/Universe: "{prof.get('domain') or '(auto)'}" | Main Topic: "{prof.get('main_topic') or topic}" | Sub-Topic: "{prof.get('sub_topic') or '(none)'}" | Category: "{prof.get('category') or 'Story'}"
Language: {config.LANGUAGE}

{story_block}

{material_block}

{discovery_block}

{recipe_block}

{extra}

Rules:
- About {config.TARGET_WORDS} words of narration in total, split into exactly {config.SCENES} scenes (roughly equal length).
- MANDATORY STORY ARC:
  * Scene 0 (STRONG HOOK): Drop straight into the central rule, danger, or shocking twist in under 15 words. Zero "Namaste/Welcome/Today we will see".
  * Scenes 1-3 (SETUP): Introduce the hero, the setting, and why the stakes matter personally.
  * Scenes 4-8 (ESCALATION & CRISIS): Rising conflict, mistakes, setbacks, and peak crisis with concrete visual actions.
  * Scenes 9-10 (TWIST / TURNING POINT): The clever breakthrough or unexpected reversal.
  * Scene {config.SCENES - 1} (PROPER ENDING): Complete satisfying payoff + final line that loops or echoes Scene 0.
- TOPIC ANCHOR & PLOT FIREWALL: Keep the title, hook, and every scene locked 100% to "{topic}" within Domain "{prof.get('domain') or prof.get('niche') or config.NICHE}". Take visual style/mood from researched trends, but take 100% of the plot, characters, and facts from Topic + Sub-Topic + Research (never copy plotlines from reference viral videos).
- ORIGINALITY: NEVER copy sentences, wording, or scene order from YouTube videos or source pages. Write fresh narration in your own voice.
{_speak_rules()}
- No stage directions, no emojis, no markdown.
- "visual_keyword": 1-3 English words for generic, filmable stock footage. Concrete, not abstract.
- "on_screen_text": max 5 words.
{_LONG_VISUALS}

Return ONLY JSON in this shape:
{{
  "title": "catchy plain-words title under 70 characters, include the main search keyword, NO hashtags and no emojis",
  "description": "2-3 sentence description for YouTube",
  "tags": ["tag1", "tag2", "tag3", "tag4", "tag5"],
  "scenes": [
    {{"narration": "...", "speech": "...", "visual_keyword": "...", "on_screen_text": "...", "visual": {{"type": "kinetic", "words": ["..", "..", ".."]}}}}
  ]
}}"""
    prompt = _fix(prompt)
    return llm.generate_json(prompt, validate=_validate)


def _write_short_script(topic: str, focus=None, extra: str = "", profile=None, material_block: str = "", recipe_block: str = "", discovery_block: str = "", story_block: str = "") -> dict:
    prof = _active_profile(focus, profile)
    if prof.get("is_ramayana"):
        extra_full = "\n".join(x for x in (story_block, discovery_block, extra) if x)
        return llm.generate_json(_fix(ramayana_prompts.short_prompt(topic, _SPEAK, prof.get("key") or focus, extra_full)), validate=_validate_short)
    prompt = f"""You write scripts for immersive 3D animated vertical SHORTS / REELS (75-100 seconds) for a channel about {prof.get('niche') or config.NICHE}, targeting {config.AUDIENCE}.
Topic: "{topic}" | Domain/Universe: "{prof.get('domain') or '(auto)'}"
Main Topic: "{prof.get('main_topic') or topic}" | Sub-Topic: "{prof.get('sub_topic') or '(none)'}" | Category: "{prof.get('category') or 'Story'}"
Language: {config.LANGUAGE}

{story_block}

{material_block}

{discovery_block}

{recipe_block}

{extra}

A Short/Reel must feel like a complete miniature animated film true to "{prof.get('niche') or config.NICHE}" and "{topic}" — NOT a generic dark-horror/Roblox template.
Rules:
- About {config.SHORT_WORDS} words of narration in total, split into {config.SHORT_SCENES} cohesive scenes (15-24 words per scene).
- FOLLOW THE SUBJECT & STORY BLUEPRINT ABOVE:
  * Scene 0 (STRONG HOOK): Drop straight into an iconic action, dilemma, joke, or hook true to the topic & category. NO "Hi/Welcome" and NO generic clickbait ("Never do X...").
  * Scenes 1-3 (CHARACTERS & WORLD): Show the real characters acting true to their researched personalities/habits alongside the key sub-topic element or skill.
  * Scenes 4-8 (ESCALATION & JOURNEY): Continuous visual adventure, comedic chaos, or factual progression true to the topic's actual setting — every beat visibly acts out what is spoken.
  * Scenes 9-{config.SHORT_SCENES - 1} (CLIMAX & PAYOFF): Pay off the setup cleanly with a memorable punchline, twist, lesson, or takeaway that ties back to Scene 0!
- Optional scene voice/overlay tags (use sparingly only where dramatic):
  * "speaker": "narrator" (default), "radio" (speaker/broadcast), or "npc" (short character dialogue line).
  * "note_text": short readable text (max 10 words) ONLY when a readable sign/note/clue appears; otherwise "".
- ABSOLUTELY NO "watch the full video", "link in description", "part 2", "check the channel" or any pointer to other content.
- TOPIC ANCHOR & PLOT FIREWALL: Keep the title, characters, setting, and every scene focused specifically on "{topic}" within Domain "{prof.get('domain') or prof.get('niche') or config.NICHE}". Take ONLY visual/character/camera/music styling from viral reference Shorts; take 100% of plot, character identities, and facts from Topic + Sub-Topic + Research.
- ORIGINALITY: NEVER copy another creator's lines or structure verbatim.
{_speak_rules()}
- No stage directions, no emojis, no markdown.
- "visual_keyword": 1-3 English words.
- "on_screen_text": max 4 words.
{_SHORT_VISUALS}{style.visual_hint()}

Return ONLY JSON in this shape:
{{
  "title": "curiosity-driven plain-words title under 60 characters, include the main search keyword, NO hashtags and no emojis",
  "description": "1-2 sentence description",
  "tags": ["tag1", "tag2", "tag3"],
  "scenes": [
    {{"narration": "...", "speech": "...", "speaker": "narrator", "note_text": "", "visual_keyword": "...", "on_screen_text": "...", "visual": {{"type": "kinetic", "words": ["..", "..", ".."]}}}}
  ]
}}"""
    prompt = _fix(prompt)
    return llm.generate_json(prompt, validate=_validate_short)


_SAMPLE_VISUALS = [
    {"type": "kinetic", "words": ["Your", "data", "is", "safe"]},
    {"type": "particles", "mode": "fill", "label": "Electrons", "value": 100},
    {"type": "layers", "label": "Memory cells"},
    {"type": "chip", "label": "CPU"},
    {"type": "particles", "mode": "leak", "label": "Rewrites", "value": 3000},
    {"type": "blocks", "text": "Sample"},
    {"type": "flow", "steps": ["Input", "Process", "Output"]},
    {"type": "orbit", "center": "Sun", "items": ["A", "B", "C"]},
    {"type": "bars", "items": [{"label": "A", "value": 10}, {"label": "B", "value": 40}]},
    {"type": "wave", "text": "Waves"},
    {"type": "counter", "value": 1200, "unit": "units", "label": "Counter"},
    {"type": "cycle", "steps": ["One", "Two", "Three", "Four"], "text": "Loop"},
]


_SAMPLE_STORIES = [
    {"objects": [{"id": "g", "obj": "ground", "x": 0.5, "y": 0.93, "w": 1.0, "h": 0.2},
                 {"id": "t", "obj": "tree", "x": 0.5, "y": 0.45, "w": 0.4},
                 {"id": "a", "obj": "apple", "x": 0.56, "y": 0.36, "w": 0.1, "label": "Apple"}],
     "actions": [{"id": "g", "do": "appear", "word": "simple"}, {"id": "t", "do": "appear", "word": "ideas"},
                 {"id": "a", "do": "appear", "word": "principle"}, {"id": "a", "do": "fall", "word": "picture", "to": [0.56, 0.82]}]},
    {"objects": [{"id": "b", "obj": "battery", "x": 0.5, "y": 0.5, "w": 0.4, "label": "Battery"},
                 {"id": "e", "obj": "bolt", "x": 0.15, "y": 0.5, "w": 0.12}],
     "actions": [{"id": "b", "do": "appear", "word": "Now"}, {"id": "e", "do": "appear", "word": "example"},
                 {"id": "e", "do": "move", "word": "makes", "to": [0.5, 0.5]}, {"id": "b", "do": "highlight", "word": "click"}]},
]


def _sample(narr, title):
    return {
        "title": title[:70],
        "description": "Dry-run sample video.",
        "tags": ["test"],
        "scenes": [
            {"narration": n, "visual_keyword": "nature", "on_screen_text": f"Idea {i + 1}",
             "visual": _SAMPLE_VISUALS[i % len(_SAMPLE_VISUALS)],
             "story": _SAMPLE_STORIES[i % len(_SAMPLE_STORIES)]}
            for i, n in enumerate(narr)
        ],
    }


_RAMA_NARR = [
    "Kya aap jaante hain Hanuman ne sitaji ko kaise dhoondha",
    "Ram ne Hanuman ko apni angoothi di aur lanka ki taraf bheja",
    "Hanuman ne samudra paar kiya aur jungle mein Sita ko dekha",
    "Ravana ka sunehri lanka raat mein chamak raha tha",
    "Sita ne angoothi dekhi aur unki aankhon mein diya jal utha",
    "Hanuman ne apni poonch jalayi aur poora lanka roshan ho gaya",
]
_RAMA_STORIES = [
    {"objects": [{"id": "r", "obj": "ram", "x": 0.3, "y": 0.68, "w": 0.34, "label": "Ram"},
                 {"id": "h", "obj": "hanuman", "x": 0.72, "y": 0.68, "w": 0.34, "label": "Hanuman"},
                 {"id": "s", "obj": "star", "x": 0.5, "y": 0.2, "w": 0.08}],
     "actions": [{"id": "h", "do": "appear", "word": "Hanuman"}, {"id": "s", "do": "appear", "word": "jaante"},
                 {"id": "r", "do": "appear", "word": "sitaji"}, {"id": "h", "do": "highlight", "word": "kaise"}]},
    {"objects": [{"id": "r", "obj": "ram", "x": 0.28, "y": 0.68, "w": 0.34},
                 {"id": "g", "obj": "ring", "x": 0.5, "y": 0.5, "w": 0.12, "label": "Angoothi"},
                 {"id": "h", "obj": "hanuman", "x": 0.74, "y": 0.68, "w": 0.34},
                 {"id": "l", "obj": "lanka", "x": 0.74, "y": 0.28, "w": 0.4}],
     "actions": [{"id": "r", "do": "appear", "word": "Ram"}, {"id": "h", "do": "appear", "word": "Hanuman"},
                 {"id": "g", "do": "appear", "word": "angoothi"}, {"id": "g", "do": "move", "word": "di", "to": [0.74, 0.5]},
                 {"id": "l", "do": "appear", "word": "lanka"}, {"id": "h", "do": "grow", "word": "bheja"}]},
    {"objects": [{"id": "b", "obj": "boat", "x": 0.3, "y": 0.45, "w": 0.3},
                 {"id": "h", "obj": "hanuman", "x": 0.3, "y": 0.7, "w": 0.3},
                 {"id": "f", "obj": "forest", "x": 0.72, "y": 0.4, "w": 0.4},
                 {"id": "s", "obj": "sita", "x": 0.74, "y": 0.7, "w": 0.3}],
     "actions": [{"id": "h", "do": "appear", "word": "Hanuman"}, {"id": "h", "do": "move", "word": "samudra", "to": [0.55, 0.7]},
                 {"id": "f", "do": "appear", "word": "jungle"}, {"id": "s", "do": "appear", "word": "Sita"},
                 {"id": "s", "do": "highlight", "word": "dekha"}]},
]


def _rama_sample(topic, n):
    sc = []
    for i in range(n):
        narr = _RAMA_NARR[i % len(_RAMA_NARR)]
        scene = {"narration": narr, "visual_keyword": "temple", "on_screen_text": "Ramayan",
                 "visual": {"type": "kinetic", "words": ["Ram", "ki", "kahani"]}}
        if i % len(_RAMA_NARR) < len(_RAMA_STORIES):
            scene["story"] = _RAMA_STORIES[i % len(_RAMA_NARR)]
        sc.append(scene)
    return {"title": topic[:70], "description": "Dry-run sample.", "tags": ["test"], "scenes": sc}


def sample_script(topic: str) -> dict:
    """Used for --dry-run so you can test without any API keys."""
    if config.is_ramayana():
        return _rama_sample(topic, 6)
    base = [
        f"Have you ever wondered about this: {topic}",
        "Let us break it down into a few simple ideas.",
        "First, everything starts with a basic principle that is easy to picture.",
        "Now imagine a simple everyday example that makes it click.",
        "Put those two pieces together and the answer becomes clear.",
        "That is why this matters in daily life more than you might think.",
        "If you enjoyed this, subscribe for a new explainer every day.",
    ]
    return _sample(base * 2, topic)


def sample_short_script(topic: str) -> dict:
    if config.is_ramayana():
        return _rama_sample(topic, 3)
    narr = [
        f"Here is something strange about this: {topic}",
        "Most people get the first part wrong.",
        "Picture an everyday example and it suddenly makes sense.",
        "Put the pieces together and the answer is surprisingly simple.",
        "And that is the whole answer, which is why it is so strange.",
    ]
    return _sample(narr, topic)

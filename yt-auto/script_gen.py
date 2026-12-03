import json
from pathlib import Path

import config
import llm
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


_SPEAK = """- VOICE: write the way a real Indian creator TALKS to a friend, not the way an essay reads. Short sentences (6-14 words), contractions, small natural reactions ("pata hai kyun?", "ab socho...", "dekho", "seedhi baat ye hai"), a question every few sentences, and ONE idea per sentence. Vary sentence length. Never sound like a textbook or a news reader.
- "speech": the SAME sentences as "narration" but written for the voice: Hindi words in Devanagari, English/technical words (GPU, turbo, FPS, Blender, battery) kept in English letters. Same number of words and same order as "narration" so the captions stay in sync. Use "," and "।" and "?" and "..." where a real speaker would pause or change tone. "narration" stays in Roman letters (Hinglish) and is what appears as captions."""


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


def write_script(topic: str) -> dict:
    return _with_fallback(_write_script, topic)


def write_short_script(topic: str, long_script=None) -> dict:
    return _with_fallback(_write_short_script, topic)


def _write_script(topic: str) -> dict:
    prompt = f"""You write scripts for a faceless YouTube explainer channel about {config.NICHE}, for {config.AUDIENCE}.
Topic: "{topic}"
Language: {config.LANGUAGE}

Rules:
- About {config.TARGET_WORDS} words of narration in total, split into exactly {config.SCENES} scenes (roughly equal length).
- Scene 1 is a strong hook (a surprising question or fact). Middle scenes explain step by step, with ONE concrete analogy or example per major idea. Last scene is a short recap and a friendly call to subscribe.
- Structure: hook -> why it matters to the viewer -> the idea in 3-4 clear steps (each step shown as something you can SEE) -> a surprising detail -> a one-line recap. Last scene: a friendly one-line reminder to subscribe.
{_SPEAK}
- No stage directions, no emojis, no markdown.
- Only state facts you are confident are true. Do NOT invent statistics, quotes or studies.
- "visual_keyword": 1-3 English words for generic, filmable stock footage (e.g. "city traffic", "satellite orbit"). Concrete, not abstract. Use a different keyword for each scene.
- "on_screen_text": max 5 words, shown as a headline on the animation.
{_LONG_VISUALS}

Return ONLY JSON in this shape:
{{
  "title": "catchy plain-words title under 70 characters, include the main search keyword, NO hashtags and no emojis",
  "description": "2-3 sentence description for YouTube",
  "tags": ["tag1", "tag2", "tag3", "tag4", "tag5"],
  "scenes": [
    {{"narration": "...", "speech": "...", "visual_keyword": "...", "on_screen_text": "...", "visual": {{"type": "flow", "steps": ["..", "..", ".."]}}}}
  ]
}}"""
    prompt = _fix(prompt)
    return llm.generate_json(prompt, validate=_validate)


def _write_short_script(topic: str) -> dict:
    """A STANDALONE vertical Short with its own topic. It must be complete by itself:
    hook -> the actual answer -> a satisfying last line. It never points to another video."""
    prompt = f"""You write scripts for YouTube SHORTS (vertical, 30-45 seconds) for a faceless channel about {config.NICHE}, for {config.AUDIENCE}.
Topic: "{topic}"
Language: {config.LANGUAGE}

A Short is NOT a trailer. The viewer must leave knowing the full answer, so they feel they learned something and want to replay it.
Rules:
- About {config.SHORT_WORDS} words of narration in total, split into exactly {config.SHORT_SCENES} scenes.
- Scene 1 = the hook, 12 words or fewer: a surprising claim, a myth, or a bold question the video then ANSWERS. Do NOT start with "Hi", "Welcome" or the channel name.
- Scenes 2-4 = the complete answer in the order: the thing -> what really happens, step by step (one visible cause and effect per scene) -> the surprising detail. Use ONE concrete everyday analogy.
- Last scene = the punchline: the answer in one short, satisfying line that connects back to the hook, so the Short loops when it replays.
- ABSOLUTELY NO "watch the full video", "link in description", "part 2", "check the channel" or any pointer to other content. No call to action except an optional 3-word one ("follow for more").
{_SPEAK}
- No stage directions, no emojis, no markdown. Only facts you are sure of. Do NOT invent statistics, quotes or studies.
- "visual_keyword": 1-3 English words for generic, filmable VERTICAL stock footage. Concrete, not abstract.
- "on_screen_text": max 4 words, shown as a headline on the animation.
{_SHORT_VISUALS}{style.visual_hint()}

Return ONLY JSON in this shape:
{{
  "title": "curiosity-driven plain-words title under 60 characters, include the main search keyword, NO hashtags and no emojis",
  "description": "1-2 sentence description that also states the answer",
  "tags": ["tag1", "tag2", "tag3"],
  "scenes": [
    {{"narration": "...", "speech": "...", "visual_keyword": "...", "on_screen_text": "...", "visual": {{"type": "flow", "steps": ["..", "..", ".."]}}}}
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


def sample_script(topic: str) -> dict:
    """Used for --dry-run so you can test without any API keys."""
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
    narr = [
        f"Here is something strange about this: {topic}",
        "Most people get the first part wrong.",
        "Picture an everyday example and it suddenly makes sense.",
        "Put the pieces together and the answer is surprisingly simple.",
        "And that is the whole answer, which is why it is so strange.",
    ]
    return _sample(narr, topic)

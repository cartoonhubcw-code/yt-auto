"""Script prompts for the Ramayana story channel (used when config.CONTENT_MODE == "ramayana").

Each prompt is built for one content focus (Ramayana / Hanuman / Angad / ...) and includes reference material fetched by research.py.
"""
import config
import focus as F
import research
import trend_recipe


def _rules(f):
    cast = ", ".join(f["cast"])
    return f"""- RESPECT: this is a devotional, story-first channel. Tell it with warmth and wonder. Humour is welcome only when it is light and
  affectionate (relatable, never mocking any god, sage, character or community). No politics, no sectarian claims, no insults.
- SOURCES: stay faithful to the Valmiki Ramayana. When you use another tradition (Tulsidas's Ramcharitmanas, regional Ramayanas, folk tales)
  say which one ("Ramcharitmanas mein...", "ek lokkatha ke anusaar..."). Where tellings differ, say "kuch kathaon mein" instead of stating it as the
  one truth. Never invent verses, quotes, dates or numbers; if you are not sure of a detail, leave it out.
- STORYTELLING: one moment, one feeling. Open on the most gripping beat, tell it in order, let one line land with silence-sized weight,
  and end on a thought that loops back to the opening. Narrate like a calm elder telling a story at night: short lines, pauses, a
  rising question, then the answer.
- CAST in the pictures (exact names): {cast}. Scenes are acted out with these characters, so every scene's narration must name the character or place
  it shows. (Others available if the story needs them: ram, sita, lakshman, hanuman, ravana, jatayu, sage, angad, vali, sugriv, jambavan, kumbhakarna.)
- "visual": always {{"type":"kinetic","words":["2-4","big","words"]}} (a fallback title card; the storyboard director adds the real picture).
- "visual_keyword": 1-2 English words (unused, keep it simple).
- "on_screen_text": max 4 words."""


def _tail(label, n_title, n_tags):
    return f"""
Return ONLY JSON in this shape:
{{
  "title": "curiosity-driven plain-words title under {n_title} characters, include '{label}' or 'Ramayan' as a search word, NO hashtags and no emojis",
  "description": "2 sentence description that tells which moment of the Ramayana this is and that it is told as a short animated story",
  "tags": [{", ".join(f'"tag{i + 1}"' for i in range(n_tags))}],
  "scenes": [
    {{"narration": "...", "speech": "...", "visual_keyword": "...", "on_screen_text": "...", "visual": {{"type": "kinetic", "words": ["..", "..", ".."]}}}}
  ]
}}"""


def long_prompt(topic, speak, focus_name=None, extra=""):
    f = F.get(focus_name or "ramayana")
    return f"""You write scripts for a faceless YouTube channel that retells the Ramayana as short animated folk-puppet stories, for {config.AUDIENCE}.
Today's subject: {f['label']} ({f['about']}).
Topic: "{topic}"
Language: {config.LANGUAGE}

{research.prompt_block(topic, focus_name or "ramayana")}

{trend_recipe.prompt_block(focus_name or "ramayana", "long")}
{extra}
Rules:
- About {config.TARGET_WORDS} words of narration in total, split into exactly {config.SCENES} scenes (roughly equal length).
- Structure: a hook that sounds like a secret ("Kya aap jaante hain...") -> the setting -> the story beat by beat (one visible action per scene) -> the turning point -> the lesson in one line -> a gentle reminder to follow for the next story.
{_rules(f)}
{speak}
- No stage directions, no emojis, no markdown.
{_tail(f['label'], 70, 5)}"""


def short_prompt(topic, speak, focus_name=None, extra=""):
    f = F.get(focus_name or "ramayana")
    return f"""You write scripts for YouTube SHORTS (vertical, 60-100 seconds) that retell one Ramayana moment as an animated folk-puppet story, for {config.AUDIENCE}.
Today's subject: {f['label']} ({f['about']}).
Topic: "{topic}"
Language: {config.LANGUAGE}

{research.prompt_block(topic, focus_name or "ramayana")}

{trend_recipe.prompt_block(focus_name or "ramayana", "short")}
{extra}
A Short is a complete story, not a trailer. The viewer must finish it feeling they learned something and want to replay it.
Rules:
- About {config.SHORT_WORDS} words of narration in total, split into exactly {config.SHORT_SCENES} scenes (each scene = one picture, 3-7 seconds).
- Scene 1 = the hook, 12 words or fewer, a surprising question or fact the story then ANSWERS. Do NOT start with "Namaste", "Hi" or the channel name.
- Middle scenes = the story in order, one visible beat each. Last scene = the line that connects back to the hook, so the Short loops.
- ABSOLUTELY NO "watch the full video", "link in description", "part 2" or any pointer to other content. An optional 3-word "follow for more" is the only call to action.
{_rules(f)}
{speak}
- No stage directions, no emojis, no markdown.
{_tail(f['label'], 60, 3)}"""

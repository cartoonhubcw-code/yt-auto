"""Write your own content; the bot fact-checks it, optionally makes it more viral, and animates it.

Put one text file per video in my_content/ (files starting with _ are ignored):

    main_topic: Angad                 # the subject (Ramayana, Hanuman, Angad, ... or any new name)
    sub_topic: His foot in Ravana's court
    category: story                   # story | facts | lessons | relatable | character | myth_vs_truth | qa
    video_type: short+reel            # short | reel | short+reel | long
    mode: polish                      # exact | polish | notes   (notes = write it for me)
    title: optional title
    ---
    your text here (optional: with no text the bot writes the video from the main topic, sub topic and category).
    Blank lines separate scenes (or just write sentences; they are split into scenes for you).

Modes
  exact   your words are kept exactly. The bot adds the voice text, picture words, description and tags, and FACT-CHECKS every claim.
  polish  keeps all your facts and ideas, rewrites the hook, rhythm and ending to match what is viral now (trend recipes), then fact-checks.
  notes   your text is treated as rough notes / facts to include; the bot writes the full script around them (research + viral patterns).

Fact check: each claim is compared with reference text fetched from public sources (research.py). Verdicts: supported / not_in_sources
(varies by telling or not found: it is only reported) / contradicted (clearly wrong: the video is NOT made and your file moves to
my_content/needs_review/ with a report, unless config.MY_CONTENT_BLOCK_CONTRADICTED = False).
After a real (non-test) upload your file moves to my_content/done/.
"""
import json
import re
import shutil
from pathlib import Path

import config
import focus
import llm
import research
import script_gen

DIR = Path(__file__).parent / "my_content"
WPS = 2.5                                   # narration words per second (to estimate length)


CATEGORIES = {
    "story": "Tell it as one complete story: a gripping opening beat, the events in order, a turning point and a closing line.",
    "facts": "Surprising-facts format: open with the most surprising verified fact, then 3-5 more quick facts, one per scene, each short and concrete.",
    "lessons": "Life-lesson format: the moment from the Ramayana, what it teaches, and one thing a viewer can do with it today.",
    "relatable": "Relatable / POV format: open with 'POV:' or an everyday situation viewers recognise, connect it to the episode, stay respectful and warm.",
    "character": "Character-profile format: who they are, their greatest strength, their hardest moment and why they are remembered.",
    "myth_vs_truth": "Myth-vs-truth format: state a common belief, then what the sources actually say; name the tradition where tellings differ.",
    "qa": "Question-and-answer format: ask the question viewers really have, then answer it simply step by step.",
}
VIDEO_TYPES = {  # video_type -> (kind, publish targets)
    "short": ("short", ["youtube"]), "shorts": ("short", ["youtube"]),
    "reel": ("short", ["instagram"]), "reels": ("short", ["instagram"]),
    "short+reel": ("short", ["youtube", "instagram"]), "shorts+reels": ("short", ["youtube", "instagram"]),
    "both": ("short", ["youtube", "instagram"]),
    "long": ("long", ["youtube"]), "video": ("long", ["youtube"]),
}


# ------------------------------------------------------------------ reading files
def _slug_cat(c):
    c = re.sub(r"[^a-z]+", "_", str(c).lower()).strip("_")
    for k in CATEGORIES:
        if c == k or c.startswith(k[:5]):
            return k
    return "story" if not c else c


def parse(path):
    raw = Path(path).read_text(encoding="utf-8").replace("\r\n", "\n")
    head, sep, body = raw.partition("\n---\n")
    if not sep:                              # no header block: the whole file is the body
        head, body = "", raw
    meta = {"kind": "", "mode": "polish", "focus": "", "title": "", "main_topic": "", "sub_topic": "", "category": "", "video_type": ""}
    for line in head.splitlines():
        if ":" in line and not line.strip().startswith("#"):
            k, v = line.split(":", 1)
            meta[k.strip().lower()] = v.split("  #")[0].strip()
    vt = meta["video_type"].lower().replace(" ", "")
    if vt in VIDEO_TYPES:
        meta["kind"], meta["targets"] = VIDEO_TYPES[vt][0], list(VIDEO_TYPES[vt][1])
    else:
        meta["kind"] = "long" if meta["kind"].lower().startswith("l") else "short"
        meta["targets"] = list(getattr(config, "PUBLISH_TARGETS", {}).get(meta["kind"], ["youtube"]))
    meta["mode"] = meta["mode"].lower() if meta["mode"].lower() in ("exact", "polish", "notes") else "polish"
    meta["category"] = _slug_cat(meta["category"]) if meta["category"] else ""
    meta["body"] = body.strip()
    meta["path"] = str(path)
    main, sub = meta["main_topic"], meta["sub_topic"]
    if not meta["body"]:                     # no text written: the bot writes it from the topic, sub topic and category
        if not (main or sub):
            return meta
        meta["mode"] = "notes"
        meta["body"] = f"Main topic: {main}. Sub topic: {sub}." if sub else f"Main topic: {main}."
    meta["focus"] = meta["focus"].lower() or (focus.resolve(main) if main else "")
    if meta["focus"] and meta["focus"] not in focus.FOCI:
        meta["focus"] = focus.resolve(meta["focus"])
    meta["topic"] = (f"{main}: {sub}" if main and sub else main or sub or "")
    if not meta["title"]:
        meta["title"] = (sub or main or meta["body"].split("\n")[0] or Path(path).stem)[:70]
    return meta


def take(kind):
    """The next pending file for this kind (or None)."""
    if not DIR.exists():
        return None
    for p in sorted(list(DIR.glob("*.txt")) + list(DIR.glob("*.md"))):
        if p.name.startswith("_") or not p.is_file():
            continue
        try:
            item = parse(p)
        except Exception as e:  # noqa: BLE001
            print(f"[my content] cannot read {p.name}: {e}")
            continue
        if item["kind"] == kind and item["body"]:
            return item
    return None


def finish(item):
    """After a real upload: move the file to my_content/done/."""
    _move(item, "done")


def _move(item, sub):
    p = Path(item["path"])
    dest = DIR / sub
    dest.mkdir(exist_ok=True)
    if p.exists():
        shutil.move(str(p), str(dest / p.name))


# ------------------------------------------------------------------ scenes
def split_scenes(text, n_target):
    paras = [re.sub(r"\s+", " ", p).strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    if n_target * 0.6 <= len(paras) <= n_target * 1.5:
        return paras
    sents = [s.strip() for s in re.split(r"(?<=[.!?।])\s+", " ".join(paras)) if s.strip()]
    if len(sents) <= 1:
        return paras or sents
    total = sum(len(s.split()) for s in sents)
    goal, out, cur, cw = total / max(1, n_target), [], [], 0
    for s in sents:
        cur.append(s)
        cw += len(s.split())
        if cw >= goal * 0.9:
            out.append(" ".join(cur))
            cur, cw = [], 0
    if cur:
        if out and cw < goal * 0.4:
            out[-1] += " " + " ".join(cur)
        else:
            out.append(" ".join(cur))
    return out


def _target(kind):
    return int(config.SHORT_SCENES if kind == "short" else config.SCENES)


def _skeleton(item, scenes):
    return {"title": item["title"][:70], "description": item["title"], "tags": [], "scenes": [
        {"narration": n, "visual_keyword": "temple", "on_screen_text": "", "visual": {"type": "kinetic", "words": n.split()[:3] or ["Ram"]}}
        for n in scenes]}


# ------------------------------------------------------------------ LLM steps
def _finish_and_check(item, scenes, material):
    """exact mode: ONE call that adds voice text / picture words / description / tags and fact-checks, without changing a word."""
    deva = bool(getattr(config, "SPEECH_DEVANAGARI", False))
    lines = "\n".join(f'{i}: "{n}"' for i, n in enumerate(scenes))
    prompt = f"""You are a careful fact-checker and script finisher for a Ramayana story channel. The creator wrote these scenes (language: {config.LANGUAGE}).
Do NOT change their wording. Title: "{item['title']}".

{lines}

{material}

Tasks:
1. "fact_check": list every factual claim about the Ramayana story in the scenes (names, relationships, who did what, order of events, numbers).
   For each: {{"claim": "short", "status": "supported" | "not_in_sources" | "contradicted", "note": "one line; cite 'Wikipedia: <title>' or 'Valmiki Ramayana' only when you are sure"}}.
   Be strict and fair: "contradicted" only when the material or the Valmiki Ramayana clearly says otherwise; where tellings differ or it is a folk tale, use
   "not_in_sources" and write "varies by telling". Opinions and lessons are not claims.
2. "scenes": for every scene number: {"{"}"i": n, {'"speech": "the SAME words written in Devanagari for a Hindi voice (transliterate only, add nothing)", ' if deva else ''}"on_screen_text": "max 4 words", "words": ["2-4 big words for a title card"]{"}"}.
3. "description": 2 sentences saying what moment of the Ramayana this is and that it is told as a short animated story. "tags": 5 search tags.
Return ONLY JSON: {{"fact_check": [...], "scenes": [...], "description": "...", "tags": ["..."]}}"""
    return llm.generate_json(prompt, validate=lambda x: x["scenes"])


def fact_check(script, material):
    """polish / notes mode: check the FINAL narration."""
    lines = "\n".join(f'{i}: "{s["narration"]}"' for i, s in enumerate(script["scenes"]))
    prompt = f"""You are a strict but fair fact-checker for a Ramayana story channel. Scenes ({config.LANGUAGE}):
{lines}

{material}

List every factual claim (names, relationships, who did what, order of events, numbers) as
{{"claim": "short", "status": "supported" | "not_in_sources" | "contradicted", "note": "one line"}}.
"contradicted" only when the material or the Valmiki Ramayana clearly says otherwise; folk or regional tellings and details missing from the material are
"not_in_sources" with the note "varies by telling". Return ONLY JSON: {{"fact_check": [...]}}"""
    return llm.generate_json(prompt, validate=lambda x: "fact_check" in x)["fact_check"]


def report(item, checks):
    bad = [c for c in checks if c.get("status") == "contradicted"]
    unsure = [c for c in checks if c.get("status") == "not_in_sources"]
    return bad, unsure


def to_script(item, kind, focus_name, dry=False):
    """Builds the script dict main.py expects. May set script['_blocked'] (fact check failed) and script['_fact'] (summary)."""
    n = _target(kind)
    name = focus_name if focus_name in focus.FOCI else "ramayana"
    scenes = split_scenes(item["body"], n)
    words = sum(len(s.split()) for s in scenes)
    print(f"[my content:{kind}] {len(scenes)} scenes, {words} words (~{words / WPS:.0f} s of narration), mode {item['mode']}, subject {name}")
    if kind == "short" and words / WPS > 175:
        print("[my content] warning: over about 3 minutes - YouTube Shorts allow up to 3 minutes, so trim it")
    if dry:
        return _skeleton(item, scenes)
    material = research.prompt_block(item["title"] + " " + " ".join(scenes[:2])[:120], name)
    if item["mode"] == "exact":
        sk = _skeleton(item, scenes)
        d = _finish_and_check(item, scenes, material)
        by = {int(s["i"]): s for s in d["scenes"] if isinstance(s, dict) and "i" in s}
        for i, sc in enumerate(sk["scenes"]):
            x = by.get(i) or {}
            if x.get("speech"):
                sc["speech"] = x["speech"]
            sc["on_screen_text"] = str(x.get("on_screen_text") or "")[:30]
            if x.get("words"):
                sc["visual"]["words"] = [str(w)[:14] for w in x["words"]][:4]
        sk["description"] = d.get("description") or sk["description"]
        sk["tags"] = [str(t) for t in (d.get("tags") or [])][:8]
        checks = d.get("fact_check") or []
        script = sk
    else:
        draft = item["body"]
        if item["mode"] == "polish":
            extra = (f"CREATOR'S DRAFT (their own words). KEEP every fact, name, order of events and the creator's intent and voice. Improve ONLY the hook, "
                     f"rhythm, pacing and the closing line so it fits the viral patterns above. Do not add facts that are not supported by the reference material.\n"
                     f"{draft}\n")
        else:
            extra = (f"CREATOR'S NOTES (rough ideas and facts they want included, in their words):\n{draft}\n"
                     "Use these facts and angle; write the full script around them.\n")
        if item.get("category") in CATEGORIES:
            extra += f"CONTENT CATEGORY: {CATEGORIES[item['category']]}\n"
        if item.get("sub_topic"):
            extra += f"The video is about '{item['sub_topic']}' within the main topic '{item.get('main_topic') or name}'. Stay on that sub topic.\n"
        gen = script_gen.write_short_script if kind == "short" else script_gen.write_script
        script = gen(item.get("topic") or item["title"], focus=name, extra=extra)
        checks = fact_check(script, material)
    bad, unsure = report(item, checks)
    script["_fact"] = {"supported": len(checks) - len(bad) - len(unsure), "unsure": unsure[:8], "contradicted": bad}
    print(f"[fact check] {script['_fact']['supported']} supported, {len(unsure)} not in sources / vary by telling, {len(bad)} contradicted")
    for c in bad:
        print(f"   CONTRADICTED: {c.get('claim')} - {c.get('note')}")
    for c in unsure[:5]:
        print(f"   check: {c.get('claim')} - {c.get('note')}")
    if bad and getattr(config, "MY_CONTENT_BLOCK_CONTRADICTED", True):
        script["_blocked"] = bad
    return script


def block(item, script, move=True):
    """Moves a file whose fact check failed to my_content/needs_review/ with a report; returns the report text."""
    lines = [f"Fact check failed for: {item['title']}", ""]
    for c in script["_blocked"]:
        lines.append(f"- CONTRADICTED: {c.get('claim')} -> {c.get('note')}")
    for c in script["_fact"]["unsure"]:
        lines.append(f"- not in sources / varies by telling: {c.get('claim')} -> {c.get('note')}")
    rep = "\n".join(lines)
    if move:
        _move(item, "needs_review")
        (DIR / "needs_review" / (Path(item["path"]).stem + ".factcheck.report")).write_text(rep, encoding="utf-8")
    return rep

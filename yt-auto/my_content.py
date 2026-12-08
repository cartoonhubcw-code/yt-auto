"""Content briefs & multi-tier fact-checking for any niche, content type, and output format.

Verdicts on every factual claim:
  - verified            : directly supported by retrieved reference sources
  - tradition_dependent : varies by tradition/school/source (allowed only if the narration names the tradition/source)
  - unverified          : not found in retrieved sources (stripped or softened in notes/polish mode)
  - contradicted        : clearly wrong vs. retrieved sources (blocks the build & moves brief to needs_review/)
"""
import re
import shutil
from pathlib import Path

import config
import llm
import niche
import research
import script_gen
import story_source
import trend_learner
import trend_recipe

DIR = Path(__file__).parent / "my_content"
WPS = 2.5

CATEGORIES = {
    "story": "Tell it as one complete story: a gripping opening beat, the events in order, a turning point and a closing line.",
    "facts": "Surprising-facts format: open with the most surprising verified fact, then 3-5 more quick facts, one per scene, each short and concrete.",
    "lessons": "Life-lesson format: the key real-world or narrative moment, what it teaches, and one practical takeaway for the viewer.",
    "relatable": "Relatable / POV format: open with 'POV:' or an everyday situation viewers recognise, connect it to the topic, stay respectful and clear.",
    "character": "Profile format: who or what it is, its defining trait or strength, its hardest test or turning point, and why it matters.",
    "myth_vs_truth": "Myth-vs-truth format: state a common belief clearly, then explain what verified sources actually say; name the tradition/source where interpretations differ.",
    "qa": "Question-and-answer format: ask the exact question viewers really have, then answer it clearly step by step.",
}
VIDEO_TYPES = {
    "short": ("short", ["youtube"]), "shorts": ("short", ["youtube"]),
    "reel": ("short", ["instagram"]), "reels": ("short", ["instagram"]),
    "short+reel": ("short", ["youtube", "instagram"]), "shorts+reels": ("short", ["youtube", "instagram"]),
    "both": ("short", ["youtube", "instagram"]),
    "long": ("long", ["youtube"]), "video": ("long", ["youtube"]),
}


def _slug_cat(c):
    c = re.sub(r"[^a-z]+", "_", str(c).lower()).strip("_")
    for k in CATEGORIES:
        if c == k or c.startswith(k[:5]):
            return k
    return "story" if not c else c


def parse(path):
    raw = Path(path).read_text(encoding="utf-8").replace("\r\n", "\n")
    head, sep, body = raw.partition("\n---\n")
    if not sep:
        head, body = "", raw
    meta = {
        "niche": "", "domain": "", "kind": "", "mode": "polish", "focus": "", "title": "",
        "main_topic": "", "sub_topic": "", "category": "", "video_type": "", "plan_only": "false",
    }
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
    meta["category"] = _slug_cat(meta["category"]) if meta["category"] else "story"
    meta["plan_only"] = str(meta.get("plan_only", "")).lower() in ("1", "true", "yes")
    meta["body"] = body.strip()
    meta["path"] = str(path)

    niche_text, dom_text, main, sub = meta["niche"], meta["domain"], meta["main_topic"], meta["sub_topic"]
    if not meta["body"]:
        if not (niche_text or dom_text or main or sub):
            return meta
        meta["mode"] = "notes"
        parts = [
            f"Niche: {niche_text}." if niche_text else "",
            f"Domain/Universe: {dom_text}." if dom_text else "",
            f"Main topic: {main}." if main else "",
            f"Sub topic: {sub}." if sub else "",
        ]
        meta["body"] = " ".join(p for p in parts if p)

    prof = niche.build_profile(niche_text=niche_text, main_topic=main or meta["focus"], sub_topic=sub, category=meta["category"], domain=dom_text)
    meta["profile"] = prof
    meta["focus"] = prof["key"]
    meta["topic"] = (f"{main}: {sub}" if main and sub else main or sub or dom_text or niche_text or "")
    if not meta["title"]:
        meta["title"] = (sub or main or dom_text or niche_text or meta["body"].split("\n")[0] or Path(path).stem)[:70]
    return meta


def list_pending():
    """Return all valid pending briefs, newest first so fresh workflow briefs take priority."""
    if not DIR.exists():
        return []
    out = []
    files = sorted(
        list(DIR.glob("*.txt")) + list(DIR.glob("*.md")),
        key=lambda p: (-p.stat().st_mtime, p.name),
    )
    for p in files:
        if p.name.startswith("_") or not p.is_file():
            continue
        try:
            item = parse(p)
            if item.get("body"):
                out.append(item)
        except Exception as e:  # noqa: BLE001
            print(f"[my content] cannot read {p.name}: {e}")
    return out


def take(kind):
    for item in list_pending():
        if item["kind"] == kind:
            return item
    return None


def finish(item):
    _move(item, "done")


def _move(item, sub):
    p = Path(item["path"])
    dest = DIR / sub
    dest.mkdir(exist_ok=True)
    if p.exists():
        shutil.move(str(p), str(dest / p.name))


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
    first_word = (item["title"].split() or ["Topic"])[0]
    return {
        "title": item["title"][:70],
        "description": item["title"],
        "tags": list((item.get("profile") or {}).get("tags") or []),
        "scenes": [
            {"narration": n, "visual_keyword": first_word.lower(), "on_screen_text": "", "visual": {"type": "kinetic", "words": n.split()[:3] or [first_word]}}
            for n in scenes
        ],
    }


def _finish_and_check(item, scenes, material, prof, source_pages):
    """exact mode: preserves creator wording, generates voice/metadata, and fact-checks."""
    deva = bool(getattr(config, "SPEECH_DEVANAGARI", False))
    lines = "\n".join(f'{i}: "{n}"' for i, n in enumerate(scenes))
    niche_label = prof.get("niche") or "educational"
    prompt = f"""You are a careful fact-checker and script finisher for a {niche_label} channel.
The creator wrote these scenes (language: {config.LANGUAGE}). Do NOT change their wording. Title: "{item['title']}".

{lines}

{material}
Retrieved source page count: {source_pages}.

Tasks:
1. "fact_check": list every factual claim (names, relationships, dates, numbers, cause-and-effect, quotes).
   For each: {{"claim": "short", "status": "verified" | "tradition_dependent" | "unverified" | "contradicted", "note": "cite source or explain"}}.
   Rules:
   - "verified": clearly supported by the retrieved reference material.
   - "tradition_dependent": varies across traditions/schools/accounts (keep only if narration names the tradition/source).
   - "unverified": not supported by the retrieved material (or if source pages == 0 and claim has specific numbers/dates/disputed facts).
   - "contradicted": clearly false according to the retrieved material or established consensus.
2. "scenes": for every scene number: {{"i": n, {'"speech": "the SAME words written in Devanagari for a Hindi voice (transliterate only, add nothing)", ' if deva else ''}"on_screen_text": "max 4 words", "words": ["2-4 big words for a title card"]}}.
3. "description": 2 sentences summarizing this {niche_label} topic. "tags": 5 search tags.
Return ONLY JSON: {{"fact_check": [...], "scenes": [...], "description": "...", "tags": ["..."]}}"""
    return llm.generate_json(prompt, validate=lambda x: x["scenes"])


def fact_check(script, material, prof, source_pages):
    """Verify every factual claim in the generated narration against retrieved reference material."""
    lines = "\n".join(f'{i}: "{s["narration"]}"' for i, s in enumerate(script["scenes"]))
    niche_label = prof.get("niche") or "educational"
    prompt = f"""You are a strict fact-checker for a {niche_label} channel.
Scenes ({config.LANGUAGE}):
{lines}

{material}
Retrieved source page count: {source_pages}.

List every factual claim (especially names, numbers, dates, relationships, historical/scriptural events, technical specs) as:
{{"claim": "short claim", "status": "verified" | "tradition_dependent" | "unverified" | "contradicted", "note": "one line citing source or gap"}}.
Rules:
- "verified": directly supported by the reference material above.
- "tradition_dependent": differs across traditions/versions (only valid if the script names which tradition/source).
- "unverified": missing from retrieved sources, or specific numbers/dates when source_pages == 0.
- "contradicted": clearly contradicted by the reference material or established facts.
Return ONLY JSON: {{"fact_check": [...]}}"""
    return llm.generate_json(prompt, validate=lambda x: "fact_check" in x)["fact_check"]


def _soften_unverified(script, unverified_claims, material):
    """Rewrite scenes minimally to remove or soften unverified claims while preserving structure & timing."""
    if not unverified_claims:
        return script
    claims_txt = "\n".join(f"- {c.get('claim')}: {c.get('note')}" for c in unverified_claims[:8])
    scenes_json = [{"i": i, "narration": s["narration"]} for i, s in enumerate(script["scenes"])]
    deva = bool(getattr(config, "SPEECH_DEVANAGARI", False))
    prompt = f"""Revise ONLY the scenes needed to remove or soften the UNVERIFIED claims below.
Keep the same number of scenes, similar word count, and keep verified facts intact.
If a claim is tradition-dependent, explicitly name the source/tradition (e.g. "According to Puranic tradition..." or "In some accounts..."). If completely unverified, remove the specific number/date/claim.

UNVERIFIED CLAIMS TO FIX:
{claims_txt}

REFERENCE MATERIAL:
{material[:3500]}

CURRENT SCENES:
{scenes_json}

Return ONLY JSON: {{"scenes": [{{"i": 0, "narration": "..."{', "speech": "..."' if deva else ''}}}]}}"""
    try:
        d = llm.generate_json(prompt, validate=lambda x: isinstance(x.get("scenes"), list))
        by = {int(x["i"]): x for x in d["scenes"] if isinstance(x, dict) and "i" in x}
        for i, sc in enumerate(script["scenes"]):
            if i in by and by[i].get("narration"):
                sc["narration"] = by[i]["narration"]
                if deva and by[i].get("speech"):
                    sc["speech"] = by[i]["speech"]
    except Exception as e:  # noqa: BLE001
        print(f"[fact check] softening pass skipped ({str(e)[:120]})")
    return script


def report(checks):
    verified = [c for c in checks if c.get("status") in ("verified", "supported")]
    trad = [c for c in checks if c.get("status") == "tradition_dependent"]
    unverified = [c for c in checks if c.get("status") in ("unverified", "not_in_sources")]
    bad = [c for c in checks if c.get("status") == "contradicted"]
    return verified, trad, unverified, bad


def to_script(item, kind, prof=None, dry=False, discovery_block="", extra_queries=None, discovery=None):
    """Build script dict with story blueprint, discovery context, viral recipe, and conditional fact-checking."""
    prof = prof or item.get("profile") or niche.build_profile(item.get("niche", ""), item.get("main_topic", ""), item.get("sub_topic", ""), item.get("category", ""))
    n = _target(kind)
    scenes = split_scenes(item["body"], n)
    words = sum(len(s.split()) for s in scenes)
    cat = str(item.get("category") or "story").lower()
    is_story_mode = (cat == "story")
    print(f"[my content:{kind}] {len(scenes)} scenes, {words} words (~{words / WPS:.0f} s), mode={item['mode']}, category={cat}, niche={prof.get('niche')}, topic={prof.get('label')}")
    if kind == "short" and words / WPS > 175:
        print("[my content] warning: over ~3 minutes - YouTube Shorts allow up to 3 minutes")
    if dry:
        sk = _skeleton(item, scenes)
        sk["_fact"] = {"skipped": is_story_mode, "supported": 0, "tradition": [], "unsure": [], "contradicted": [], "source_pages": 0, "sources": [], "checks": []}
        return sk

    q_topic = item.get("topic") or item["title"]
    res_info = research.material_info(q_topic, prof, extra_queries=extra_queries)
    material_block = "" if is_story_mode else research.prompt_block(q_topic, prof, extra_queries=extra_queries)
    scope_key = prof.get("scope_key") or prof["key"]
    recipe_block = trend_recipe.prompt_block(scope_key, kind)
    vbp = trend_learner.visual_blueprint_for(prof, cat)
    story_pack = story_source.build_story_source(
        prof,
        category_type=cat,
        discovery=discovery,
        material_text=res_info.get("text", ""),
        notes=item.get("body", ""),
        visual_blueprint=vbp,
    )
    story_block = story_source.prompt_block(story_pack)

    if item["mode"] == "exact":
        sk = _skeleton(item, scenes)
        sk["_story"] = story_pack
        sk["_visual_blueprint"] = vbp
        sk["_profile"] = prof
        if is_story_mode:
            sk["tags"] = list(prof.get("tags") or [])[:8]
            sk["_fact"] = {"skipped": True, "reason": "Story mode (imaginary narrative)", "supported": 0, "tradition": [], "unsure": [], "contradicted": [], "source_pages": res_info["pages"], "sources": res_info["sources"], "checks": []}
            print("[fact check] skipped (Story mode - imaginary narrative)")
            return sk
        d = _finish_and_check(item, scenes, material_block, prof, res_info["pages"])
        by = {int(s["i"]): s for s in d["scenes"] if isinstance(s, dict) and "i" in s}
        for i, sc in enumerate(sk["scenes"]):
            x = by.get(i) or {}
            if x.get("speech"):
                sc["speech"] = x["speech"]
            sc["on_screen_text"] = str(x.get("on_screen_text") or "")[:30]
            if x.get("words"):
                sc["visual"]["words"] = [str(w)[:14] for w in x["words"]][:4]
        sk["description"] = d.get("description") or sk["description"]
        sk["tags"] = [str(t) for t in (d.get("tags") or prof.get("tags") or [])][:8]
        checks = d.get("fact_check") or []
        script = sk
    else:
        draft = item["body"]
        if item["mode"] == "polish":
            extra = (
                "CREATOR'S DRAFT. KEEP the creator's intent and beat order. Improve hook, rhythm, pacing, and 3D reaction energy.\n"
                f"{draft}\n"
            )
        else:
            extra = (
                f"CREATOR'S BRIEF / NOTES:\n{draft}\n"
                "Write a completely original script around these inputs.\n"
            )
        if item.get("category") in CATEGORIES:
            extra += f"CONTENT CATEGORY: {CATEGORIES[item['category']]}\n"
        if item.get("sub_topic"):
            extra += (
                f"STRICT SUB-TOPIC ANCHOR: The title, hook, and every scene MUST be centered on '{item['sub_topic']}' "
                f"(within '{item.get('main_topic') or prof.get('label')}'). Never drift into a generic overview of '{item.get('main_topic') or prof.get('niche')}'.\n"
            )
        if not is_story_mode and res_info["pages"] < 1:
            extra += "LOW-SOURCE CONSTRAINT: Keep statements broad and universally established; omit specific dates, numbers, or disputed claims.\n"

        gen = script_gen.write_short_script if kind == "short" else script_gen.write_script
        script = gen(
            q_topic,
            profile=prof,
            extra=extra,
            material_block=material_block,
            recipe_block=recipe_block,
            discovery_block=discovery_block,
            story_block=story_block,
        )
        sub_req = str(item.get("sub_topic") or "").strip()
        if sub_req:
            blob = (script.get("title", "") + " " + " ".join(s.get("narration", "") for s in script.get("scenes", []))).lower()
            if sub_req.lower() not in blob:
                extra_retry = extra + f"\nCRITICAL CORRECTION: Your previous draft did not focus on '{sub_req}'. Rewrite so '{sub_req}' is the central subject of the title and scenes.\n"
                script = gen(
                    q_topic,
                    profile=prof,
                    extra=extra_retry,
                    material_block=material_block,
                    recipe_block=recipe_block,
                    discovery_block=discovery_block,
                    story_block=story_block,
                )

        if is_story_mode:
            script["_story"] = story_pack
            script["_visual_blueprint"] = vbp
            script["_profile"] = prof
            script["_fact"] = {
                "skipped": True,
                "reason": "Story mode (imaginary narrative)",
                "supported": 0, "tradition": [], "unsure": [], "contradicted": [],
                "source_pages": res_info["pages"], "sources": res_info["sources"], "checks": [],
            }
            print("[fact check] skipped (Story mode - imaginary narrative)")
            return script

        checks = fact_check(script, material_block, prof, res_info["pages"])
        _, _, unverified, bad = report(checks)
        if unverified and not bad:
            script = _soften_unverified(script, unverified, res_info["text"])
            checks = fact_check(script, material_block, prof, res_info["pages"])

    verified, trad, unverified, bad = report(checks)
    script["_story"] = story_pack
    script["_visual_blueprint"] = vbp
    script["_profile"] = prof
    script["_fact"] = {
        "skipped": False,
        "supported": len(verified),
        "tradition": trad[:6],
        "unsure": unverified[:8],
        "contradicted": bad,
        "source_pages": res_info["pages"],
        "sources": res_info["sources"],
        "checks": checks[:15],
    }
    print(
        f"[fact check] sources={res_info['pages']} pages | "
        f"{len(verified)} verified, {len(trad)} tradition-dependent, {len(unverified)} unverified, {len(bad)} contradicted"
    )
    for c in bad:
        print(f"   CONTRADICTED: {c.get('claim')} - {c.get('note')}")
    for c in unverified[:4]:
        print(f"   UNVERIFIED: {c.get('claim')} - {c.get('note')}")
    if bad and getattr(config, "MY_CONTENT_BLOCK_CONTRADICTED", True):
        script["_blocked"] = bad
    return script


def block(item, script, move=True):
    lines = [f"Fact check failed for: {item['title']}", ""]
    for c in script["_blocked"]:
        lines.append(f"- CONTRADICTED: {c.get('claim')} -> {c.get('note')}")
    for c in script["_fact"].get("unsure", []):
        lines.append(f"- unverified: {c.get('claim')} -> {c.get('note')}")
    rep = "\n".join(lines)
    if move:
        _move(item, "needs_review")
        (DIR / "needs_review" / (Path(item["path"]).stem + ".factcheck.report")).write_text(rep, encoding="utf-8")
    return rep

"""Daily pipeline: niche/topic -> discovery -> story blueprint -> conditional fact-check -> 3D director & render -> upload.

Usage:
    python main.py              # full run
    python main.py --dry-run    # no API keys needed; builds a test video, skips upload
"""
import csv
import datetime as dt
import json
import os
import re
import shutil
import sys
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from zoneinfo import ZoneInfo

import config
import director
import discover
import focus
import llm
import my_content
import niche
import notify
import kaggle_remote
import research
import script_gen
import story_source
import trend_learner
import trend_recipe
import tts
import video

ROOT = Path(__file__).parent
_FOCUS = {}
_PROFILES = {}
_MINE = {}
_TARGETS = {}
_DISCOVERY = {}
_NOTES = []
HISTORY = ROOT / "history.json"
RUNS = ROOT / "runs.json"
WORK = ROOT / "work"
TEST_MODE = os.getenv("TEST_MODE", "").lower() in ("1", "true", "yes")
TEST_SCENES = int(os.getenv("TEST_SCENES", "0"))   # 0 = render full complete story even in test mode
_PLAN_ENV_RAW = os.getenv("PLAN_ONLY", "").strip().lower()
PLAN_ONLY_FORCE_ON = _PLAN_ENV_RAW in ("1", "true", "yes")
PLAN_ONLY_FORCE_OFF = _PLAN_ENV_RAW in ("0", "false", "no")


def topic_path(kind):
    prof = _PROFILES.get(kind)
    if prof:
        return ROOT / niche.topic_file(prof["key"], kind)
    if config.is_ramayana():
        return ROOT / focus.topic_file(_FOCUS.get(kind) or focus.pick_name(kind), kind)
    return ROOT / ("topics.csv" if kind == "long" else "short_topics.csv")


def load_topics(kind="long"):
    p = topic_path(kind)
    if not p.exists():
        return []
    with open(p, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def save_topics(rows, kind="long"):
    p = topic_path(kind)
    with open(p, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["topic", "used"])
        w.writeheader()
        w.writerows(rows)


def _niche(kind):
    prof = _PROFILES.get(kind)
    if prof:
        return f"{prof.get('label')}: {prof.get('about')}"
    return config.NICHE


def pick_topic(kind, dry_run):
    disc = _DISCOVERY.get(kind) or {}
    syn = disc.get("synthesis") or {}
    if syn.get("chosen_topic") and not dry_run:
        return syn["chosen_topic"], None
    rows = load_topics(kind)
    for r in rows:
        if r.get("used", "").strip() != "1":
            return r["topic"], r
    if dry_run:
        prof = _PROFILES.get(kind) or {}
        return prof.get("main_topic") or prof.get("niche") or "Sample topic", None
    past = json.loads(HISTORY.read_text(encoding="utf-8")) if HISTORY.exists() else []
    what = ("a quick standalone vertical Short/Reel" if kind == "short" else "a deeper 6-minute YouTube explainer video")
    d = llm.generate_json(
        f'Suggest ONE fresh, non-duplicate topic for {what} about {_niche(kind)} for {config.AUDIENCE}. '
        f'Avoid these past topics: {past[-80:]}. Return JSON: {{"topic": "..."}}',
        validate=lambda x: x["topic"],
    )
    return d["topic"], None


def _today():
    return dt.datetime.now(ZoneInfo(config.PUBLISH_TZ)).strftime("%Y-%m-%d")


def today_state():
    """Return today's scheduled upload state: {'date', 'count', 'kinds', 'scheduled_times'}."""
    empty = {"date": _today(), "count": 0, "kinds": [], "scheduled_times": []}
    try:
        d = json.loads(RUNS.read_text(encoding="utf-8"))
        if d.get("date") != _today():
            return empty
        kinds = list(d.get("kinds") or [])
        count = int(d.get("count", len(kinds)))
        times = list(d.get("scheduled_times") or [])
        return {"date": _today(), "count": count, "kinds": kinds, "scheduled_times": times}
    except Exception:  # noqa: BLE001
        return empty


def done_today():
    return set(today_state()["kinds"])


def mark_run(kind, publish_at=""):
    st = today_state()
    st["count"] += 1
    if kind not in st["kinds"]:
        st["kinds"].append(kind)
    if publish_at:
        st["scheduled_times"].append(publish_at)
    RUNS.write_text(json.dumps(st, indent=1), encoding="utf-8")


def prosody(kind, i, n):
    base = config.SHORT_VOICE_RATE if kind == "short" else config.VOICE_RATE
    try:
        b = int(re.sub(r"[^\d+-]", "", base) or 0)
    except ValueError:
        b = 0
    if i == 0:
        dr, pitch = 5, "+4Hz"
    elif i == n - 1:
        dr, pitch = -6, "-3Hz"
    elif i % 2 == 1:
        dr, pitch = 0, "+1Hz"
    else:
        dr, pitch = -2, "+0Hz"
    try:
        hz = int(re.sub(r"[^\d+-]", "", pitch) or 0) + int(getattr(config, "VOICE_PITCH_OFFSET", 0))
        pitch = f"{hz:+d}Hz"
    except ValueError:
        pass
    return f"{b + dr:+d}%", pitch


def build(kind, script, dry, directed=False):
    fmt = config.LONG_FORMAT if kind == "long" else config.SHORT_FORMAT
    work = WORK / kind
    work.mkdir(parents=True)
    if TEST_MODE and not dry and TEST_SCENES > 0 and kind == "long" and not directed:
        script["scenes"] = script["scenes"][:TEST_SCENES]
    if not dry and not directed and (getattr(config, "STORY_VISUALS", True) or getattr(config, "VISUAL_STYLE", "") == "story_3d"):
        script = director.direct(script, fmt["height"] > fmt["width"])
    n = len(script["scenes"])
    audios = []
    for i, s in enumerate(script["scenes"]):
        rate, pitch = prosody(kind, i, n)
        audios.append(
            tts.synth(
                s["narration"],
                str(work / f"voice{i}.mp3"),
                dry_run=dry,
                rate=rate,
                speech=s.get("speech") if getattr(config, "SPEECH_DEVANAGARI", False) else None,
                pitch=pitch,
                speaker=str(s.get("speaker") or "narrator"),
            )
        )
    final, credits = video.assemble(script, audios, work, fmt)
    thumb = video.make_thumbnail(final, script["title"], work / "thumb.jpg", fmt, script) if kind == "long" else None
    print(f"[{kind}] {final} ({video.duration(final):.0f} sec)")
    return final, credits, thumb


_T0 = __import__("time").time()


def build_all(long_script, short_script, dry):
    """Build the videos. With KAGGLE_USERNAME/KAGGLE_KEY set, the heavy 3D render runs on a free Kaggle GPU;
    anything that fails there (or is missing) is built locally exactly as before."""
    scripts = {"long": long_script, "short": short_script}
    outs = {"long": None, "short": None}
    directed = set()
    if (not dry or os.getenv("KAGGLE_FORCE")) and kaggle_remote.enabled():
        try:
            jobs = {}
            for kind, sc in scripts.items():
                if not sc:
                    continue
                prof = _PROFILES[kind]
                niche.apply_to_config(prof)
                fmt = config.LONG_FORMAT if kind == "long" else config.SHORT_FORMAT
                if TEST_MODE and TEST_SCENES > 0 and kind == "long":
                    sc["scenes"] = sc["scenes"][:TEST_SCENES]
                if not dry:
                    scripts[kind] = sc = director.direct(sc, fmt["height"] > fmt["width"])
                directed.add(kind)
                jobs[kind] = {"script": sc, "profile": prof}
            outs.update(kaggle_remote.run(jobs, WORK, dry=dry))
        except Exception:  # noqa: BLE001
            err = traceback.format_exc()
            print("[kaggle] remote render failed - building locally instead\n" + err[-1500:])
            _NOTES.append("Kaggle GPU render failed, built on GitHub CPU instead:\n" + err[-300:])
    todo = [k for k, sc in scripts.items() if sc and not outs[k]]
    if todo and os.getenv("KAGGLE_USERNAME", "").strip() and os.getenv("KAGGLE_KEY", "").strip() and not dry:
        # Kaggle was expected but did not deliver: render every 3D frame on this CPU, however long it takes,
        # within the job's time limit (anything left over after the deadline becomes 2D).
        os.environ["BLENDER_FULL_CPU"] = "1"
        os.environ["BLENDER_DEADLINE"] = str(_T0 + 290 * 60)
        print("[render] Kaggle GPU unavailable - rendering ALL 3D frames on the GitHub CPU (slow, up to ~4.5 h)", flush=True)
    if todo:
        for kind in todo:
            niche.apply_to_config(_PROFILES[kind])
        with ThreadPoolExecutor(max_workers=2) as ex:
            fs = {k: ex.submit(build, k, scripts[k], dry, k in directed) for k in todo}
            for k, f in fs.items():
                outs[k] = f.result()
    return outs["long"], outs["short"]


def targets(kind):
    return _TARGETS.get(kind) or list(getattr(config, "PUBLISH_TARGETS", {}).get(kind, ["youtube"]))


def reel_publish(final, script):
    if TEST_MODE:
        return False, "Instagram Reel: skipped in test mode (Instagram has no private upload)"
    if not getattr(config, "INSTAGRAM_PUBLISH", False):
        return False, "Instagram Reel NOT posted: set INSTAGRAM_PUBLISH = True in config.py (see INSTAGRAM_SETUP.md)"
    import instagram_uploader
    _, link = instagram_uploader.upload_reel(final, instagram_uploader.build_caption(script, _PROFILES.get("short")))
    left = instagram_uploader.token_days_left()
    warn = f"\nWARNING: your Instagram token expires in {left} days - renew it (INSTAGRAM_SETUP.md, step 8)" if left is not None and left < 10 else ""
    return True, f"Reel: {script['title']}\n{link}{warn}"


def _fact_line(f):
    if f.get("skipped"):
        return f"\nFact check: skipped ({f.get('reason', 'Story mode')})"
    trad_n = len(f.get("tradition") or [])
    line = (
        f"\nFact check ({f.get('source_pages', 0)} source page(s)): "
        f"{f['supported']} verified, {trad_n} tradition-dependent, {len(f['unsure'])} unverified"
    )
    for c in f["unsure"][:3]:
        line += f"\n - unverified: {c.get('claim')} ({c.get('note')})"
    return line


def credits_text(credits):
    return "\n\nStock footage: Pexels (" + ", ".join(credits) + ")" if credits else ""


def _write_summary_md(heading, body_text):
    gh_sum = os.getenv("GITHUB_STEP_SUMMARY", "").strip()
    if gh_sum:
        try:
            with open(gh_sum, "a", encoding="utf-8") as f:
                f.write(f"## {heading}\n\n```\n{body_text}\n```\n")
        except Exception:  # noqa: BLE001
            pass


def _clear_plan_only_flags(briefs):
    for b in briefs:
        p = Path(b.get("path", ""))
        if p.exists():
            try:
                txt = p.read_text(encoding="utf-8")
                new_txt = re.sub(r"(?im)^plan_only:\s*true\s*$", "plan_only: false", txt)
                if new_txt != txt:
                    p.write_text(new_txt, encoding="utf-8")
            except Exception:  # noqa: BLE001
                pass


def _write_plan_summary(entries, briefs=()):
    lines = ["=== VIDEO PLAN (awaiting your approval - not rendered or uploaded) ===", ""]
    for kind, topic, script, prof, disc in entries:
        syn = (disc or {}).get("synthesis") or {}
        fact = script.get("_fact") or {}
        story_p = script.get("_story") or {}
        vbp = script.get("_visual_blueprint") or {}
        lines.append(f"Format: {kind.upper()} -> targets: {', '.join(targets(kind))}")
        lines.append(f"Niche: {prof.get('niche')} | Domain: {prof.get('domain') or '(auto)'} | Category: {prof.get('category') or '(auto)'} | Visual mode: {config.VISUAL_STYLE} | Language: {config.LANGUAGE}")
        if vbp:
            cb = vbp.get("character_blueprint") or {}
            lines.append(f"Analyzed Visual Blueprint: dim={vbp.get('dimension', '3d_world')} | rig={cb.get('rig_style', '')} | env={(vbp.get('world_blueprint') or {}).get('env_archetype', '')}")
        lines.append(f"Topic: {topic}")
        lines.append(f"Title: {script.get('title')}")
        if story_p.get("premise"):
            lines.append(f"Story premise: {story_p['premise']}")
        if syn.get("unique_angle"):
            lines.append(f"Unique angle: {syn['unique_angle']}")
        if syn.get("why_different"):
            lines.append(f"Why different: {syn['why_different']}")
        if syn.get("avoid_patterns"):
            lines.append(f"Avoid (weak/cringe): {', '.join(syn['avoid_patterns'][:4])}")
        if script.get("scenes"):
            lines.append(f"Hook (scene 1): {script['scenes'][0].get('narration', '')[:180]}")
        if fact.get("skipped"):
            lines.append(f"Fact check: skipped ({fact.get('reason', 'Story mode')})")
        else:
            lines.append(
                f"Fact check ({fact.get('source_pages', 0)} sources): "
                f"{fact.get('supported', 0)} verified, {len(fact.get('tradition', []))} tradition-dependent, "
                f"{len(fact.get('unsure', []))} unverified, {len(fact.get('contradicted', []))} contradicted"
            )
            for c in (fact.get("checks") or [])[:8]:
                lines.append(f"  [{c.get('status')}] {c.get('claim')} ({c.get('note')})")
        lines.append("")
    if _NOTES:
        lines.extend(_NOTES)
    lines.append("Next step: re-run the workflow with plan_only unchecked to render and upload.")
    text = "\n".join(lines)
    (ROOT / "latest_plan.txt").write_text(text, encoding="utf-8")
    _clear_plan_only_flags(briefs)
    _write_summary_md("Planned Video Brief", text)
    print(text)
    notify.telegram(text)


def _requested_formats(pending_briefs):
    if pending_briefs:
        kinds = []
        for b in pending_briefs:
            if b["kind"] not in kinds:
                kinds.append(b["kind"])
        return ("long" in kinds), ("short" in kinds), kinds
    vt = os.getenv("BRIEF_TYPE", "").strip().lower()
    if vt:
        if "everything" in vt or vt == "all":
            return True, True, ["long", "short"]
        if "long" in vt:
            return True, False, ["long"]
        return False, True, ["short"]
    return bool(config.MAKE_LONG), bool(config.MAKE_SHORT), (["long"] if config.MAKE_LONG else []) + (["short"] if config.MAKE_SHORT else [])


def main():
    dry = "--dry-run" in sys.argv
    if WORK.exists():
        shutil.rmtree(WORK)
    WORK.mkdir()

    pending_briefs = my_content.list_pending() if getattr(config, "MY_CONTENT_FIRST", True) else []
    req_long, req_short, _ = _requested_formats(pending_briefs)
    if not (req_long or req_short):
        raise SystemExit("config.py: enable MAKE_LONG and/or MAKE_SHORT")

    want_long, want_short = req_long, req_short

    # Determine active profile & active briefs for each requested format
    active_prof = niche.active_from_env()
    active_briefs = []
    for kind in (("long",) if want_long else ()) + (("short",) if want_short else ()):
        brief_for_kind = next((b for b in pending_briefs if b["kind"] == kind), None)
        if brief_for_kind:
            active_briefs.append(brief_for_kind)
            _PROFILES[kind] = brief_for_kind["profile"]
        elif active_prof:
            _PROFILES[kind] = active_prof
        elif config.is_ramayana():
            key = focus.pick_name(kind)
            _FOCUS[kind] = key
            _PROFILES[kind] = niche.get_preset(key)
        else:
            _PROFILES[kind] = niche.build_profile(config.NICHE, "")
        _FOCUS[kind] = _PROFILES[kind]["key"]

    if PLAN_ONLY_FORCE_ON:
        plan_only = True
    elif PLAN_ONLY_FORCE_OFF:
        plan_only = False
    else:
        plan_only = any(b.get("plan_only") for b in active_briefs)

    # Scheduled upload limit (2/day); trial runs (TEST_MODE=1), dry runs, and plan_only are unlimited
    limit = int(getattr(config, "DAILY_UPLOAD_LIMIT", 2))
    st_today = today_state()
    if not (dry or TEST_MODE or plan_only or os.getenv("FORCE_RUN")):
        remaining = max(0, limit - st_today["count"])
        if remaining <= 0:
            print(f"[daily cap] reached limit of {limit} scheduled uploads today ({st_today['count']}/{limit}) - use test_mode=true for unlimited trial runs")
            return
        if want_long and want_short and remaining == 1:
            want_long = False
            print(f"[daily cap] 1 scheduled upload slot left today ({st_today['count']}/{limit}) - building Short only")

    if TEST_MODE:
        print("[test mode] unlimited trial run: videos upload as PRIVATE and do not count against daily limit")
    if plan_only:
        print("[plan mode] will stop after discovery, story & script (no render/upload)")

    primary_prof = _PROFILES.get("short") or _PROFILES.get("long") or active_prof
    niche.apply_to_config(primary_prof)
    print(f"[niche] active='{primary_prof.get('niche')}' topic='{primary_prof.get('label')}' visual='{config.VISUAL_STYLE}' formats={[k for k, v in (('long', want_long), ('short', want_short)) if v]}")

    for kind, prof in _PROFILES.items():
        if dry or (kind == "long" and not want_long) or (kind == "short" and not want_short):
            _DISCOVERY[kind] = {}
        else:
            cat = next((b.get("category") for b in pending_briefs if b["kind"] == kind), os.getenv("BRIEF_CATEGORY", ""))
            _DISCOVERY[kind] = discover.run_discovery(prof, category_type=cat, format_kind=kind)

    long_topic = short_topic = None
    long_row = short_row = None
    long_script = short_script = None

    def make(kind):
        prof = _PROFILES[kind]
        niche.apply_to_config(prof)
        disc = _DISCOVERY.get(kind) or {}
        d_block = discover.prompt_block(disc)
        yt_ideas = (disc.get("synthesis") or {}).get("youtube_ideas") or []

        if getattr(config, "MY_CONTENT_FIRST", True):
            mine = my_content.take(kind)
            if mine:
                if not mine.get("sub_topic") and (disc.get("synthesis") or {}).get("chosen_topic") and not mine.get("main_topic"):
                    mine["topic"] = disc["synthesis"]["chosen_topic"]
                    mine["title"] = disc["synthesis"]["chosen_topic"][:70]
                print(f"[my content:{kind}] using {Path(mine['path']).name}: {mine['title']}")
                try:
                    sc = my_content.to_script(
                        mine, kind, prof=prof, dry=dry, discovery_block=d_block, extra_queries=yt_ideas, discovery=disc
                    )
                    if sc.get("_blocked"):
                        rep = my_content.block(mine, sc, move=(not TEST_MODE and not plan_only))
                        _NOTES.append(f"Your {kind} brief '{mine['title']}' was BLOCKED by fact check:\n{rep[:700]}")
                        print(rep)
                        return mine["title"], None, sc
                    _MINE[kind] = mine
                    _TARGETS[kind] = mine.get("targets") or []
                    print(f"[script:{kind}] {sc['title']} ({len(sc['scenes'])} scenes)")
                    return mine["title"], None, sc
                except Exception as e:  # noqa: BLE001
                    print(f"[my content:{kind}] failed ({str(e)[:200]}) - falling back to topic picker")

        topic, row = pick_topic(kind, dry)
        print(f"[topic:{kind}] {topic}")
        cat = my_content._slug_cat(os.getenv("BRIEF_CATEGORY", "story") or "story")
        is_story_mode = (cat == "story")
        if dry:
            sc = script_gen.sample_script(topic) if kind == "long" else script_gen.sample_short_script(topic)
            sc["_fact"] = {"skipped": is_story_mode, "supported": 0, "tradition": [], "unsure": [], "contradicted": [], "source_pages": 0, "sources": [], "checks": []}
        else:
            res_info = research.material_info(topic, prof, extra_queries=yt_ideas)
            mat_block = "" if is_story_mode else research.prompt_block(topic, prof, extra_queries=yt_ideas)
            scope_key = prof.get("scope_key") or prof["key"]
            rec_block = trend_recipe.prompt_block(scope_key, kind)
            vbp = trend_learner.visual_blueprint_for(prof, cat)
            sp = story_source.build_story_source(prof, category_type=cat, discovery=disc, material_text=res_info.get("text", ""), visual_blueprint=vbp)
            sb = story_source.prompt_block(sp)
            if kind == "long":
                sc = script_gen.write_script(topic, profile=prof, material_block=mat_block, recipe_block=rec_block, discovery_block=d_block, story_block=sb)
            else:
                sc = script_gen.write_short_script(topic, profile=prof, material_block=mat_block, recipe_block=rec_block, discovery_block=d_block, story_block=sb)
            sc["_story"] = sp
            sc["_visual_blueprint"] = vbp
            sc["_profile"] = prof
            if is_story_mode:
                sc["_fact"] = {"skipped": True, "reason": "Story mode (imaginary narrative)", "supported": 0, "tradition": [], "unsure": [], "contradicted": [], "source_pages": res_info["pages"], "sources": res_info["sources"], "checks": []}
                print("[fact check] skipped (Story mode - imaginary narrative)")
            else:
                checks = my_content.fact_check(sc, mat_block, prof, res_info["pages"])
                verified, trad, unverified, bad = my_content.report(checks)
                if unverified and not bad:
                    sc = my_content._soften_unverified(sc, unverified, res_info["text"])
                    checks = my_content.fact_check(sc, mat_block, prof, res_info["pages"])
                    verified, trad, unverified, bad = my_content.report(checks)
                sc["_fact"] = {
                    "skipped": False, "supported": len(verified), "tradition": trad[:6], "unsure": unverified[:8],
                    "contradicted": bad, "source_pages": res_info["pages"], "sources": res_info["sources"], "checks": checks[:15],
                }
                if bad and getattr(config, "MY_CONTENT_BLOCK_CONTRADICTED", True):
                    sc["_blocked"] = bad
                    _NOTES.append(f"Auto-picked {kind} '{topic}' was BLOCKED by fact check.")
        print(f"[script:{kind}] {sc['title']} ({len(sc['scenes'])} scenes)")
        return topic, row, sc

    if want_long:
        long_topic, long_row, long_script = make("long")
    if want_short:
        short_topic, short_row, short_script = make("short")

    if plan_only:
        plan_entries = []
        if long_script:
            plan_entries.append(("long", long_topic, long_script, _PROFILES["long"], _DISCOVERY.get("long")))
        if short_script:
            plan_entries.append(("short", short_topic, short_script, _PROFILES["short"], _DISCOVERY.get("short")))
        _write_plan_summary(plan_entries, active_briefs)
        return

    if long_script and long_script.get("_blocked"):
        long_script = None
    if short_script and short_script.get("_blocked"):
        short_script = None
    if not (long_script or short_script):
        if _NOTES:
            notify.telegram("\n\n".join(_NOTES))
        print("[main] nothing passed to render")
        return

    long_out, short_out = build_all(long_script, short_script, dry)

    if dry:
        if long_out:
            shutil.copy(long_out[0], ROOT / "dry_run_long.mp4")
            shutil.copy(long_out[2], ROOT / "dry_run_thumb.jpg")
        if short_out:
            shutil.copy(short_out[0], ROOT / "dry_run_short.mp4")
        print("[dry-run] done -> dry_run_long.mp4 / dry_run_short.mp4")
        return

    import uploader
    messages = []
    used_sched_times = list(st_today.get("scheduled_times") or [])

    if long_out:
        try:
            final, credits, thumb = long_out
            desc = long_script.get("description", "") + credits_text(credits)
            if config.AI_DISCLOSURE:
                desc += "\n\nNarration generated with AI text-to-speech."
            long_id, at = uploader.upload(
                final, thumb, long_script["title"], desc, long_script.get("tags", []),
                test=TEST_MODE, used_times=used_sched_times,
            )
            used_sched_times.append(at)
            messages.append(
                f"Long: {long_script['title']}\nhttps://youtu.be/{long_id}\n"
                + ("PRIVATE test upload" if TEST_MODE else f"Publishes {at} (UTC)")
            )
            if long_script.get("_fact"):
                messages[-1] += _fact_line(long_script["_fact"])
            if not TEST_MODE:
                mark_done(long_topic, long_row, long_script["title"], "long")
                mark_run("long", at)
                if "long" in _MINE:
                    my_content.finish(_MINE["long"])
        except Exception:  # noqa: BLE001
            err = traceback.format_exc()
            print(err)
            messages.append("Long FAILED:\n" + err[-800:])

    if short_out:
        tg = targets("short")
        published = False
        at_short = ""
        final, credits, _ = short_out
        if "youtube" in tg:
            try:
                desc = short_script.get("description", "") + credits_text(credits)
                if config.AI_DISCLOSURE:
                    desc += "\n\nNarration generated with AI text-to-speech."
                desc += "\n\n#Shorts"
                sid, at_short = uploader.upload(
                    final, None, short_script["title"], desc, short_script.get("tags", []),
                    short=True, test=TEST_MODE, used_times=used_sched_times,
                )
                used_sched_times.append(at_short)
                messages.append(
                    f"Short: {short_script['title']}\nhttps://youtube.com/shorts/{sid}\n"
                    + ("PRIVATE test upload" if TEST_MODE else f"Publishes {at_short} (UTC)")
                )
                if short_script.get("_fact"):
                    messages[-1] += _fact_line(short_script["_fact"])
                published = True
            except Exception:  # noqa: BLE001
                err = traceback.format_exc()
                print(err)
                messages.append("Short FAILED:\n" + err[-800:])
        if "instagram" in tg:
            try:
                ok, msg = reel_publish(final, short_script)
                messages.append(msg)
                published = published or ok
            except Exception:  # noqa: BLE001
                err = traceback.format_exc()
                print(err)
                messages.append("Reel FAILED:\n" + err[-800:])
        if published and not TEST_MODE:
            mark_done(short_topic, short_row, short_script["title"], "short")
            mark_run("short", at_short)
            if "short" in _MINE:
                my_content.finish(_MINE["short"])

    summary_text = "\n\n".join(messages + _NOTES)
    _write_summary_md("Video Run Output", summary_text)
    notify.telegram(summary_text)
    if any("FAILED" in m for m in messages) and not any(("youtu" in m or "instagram" in m) for m in messages):
        sys.exit(1)


def mark_done(topic, row, title, kind="long"):
    if row is not None:
        rows = load_topics(kind)
        for r in rows:
            if r["topic"] == topic:
                r["used"] = "1"
        save_topics(rows, kind)
    past = json.loads(HISTORY.read_text(encoding="utf-8")) if HISTORY.exists() else []
    past.append(title)
    HISTORY.write_text(json.dumps(past[-300:], indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001
        err = traceback.format_exc()
        print(err)
        notify.telegram("Daily video FAILED:\n" + err[-1500:])
        sys.exit(1)

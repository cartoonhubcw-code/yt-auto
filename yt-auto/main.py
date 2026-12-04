"""Daily pipeline: niche/topic selection -> discovery -> fact-check -> plan review -> voice & video -> upload.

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
import research
import script_gen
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
TEST_SCENES = int(os.getenv("TEST_SCENES", "3"))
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


def done_today():
    try:
        d = json.loads(RUNS.read_text(encoding="utf-8"))
        return set(d.get("kinds", [])) if d.get("date") == _today() else set()
    except Exception:  # noqa: BLE001
        return set()


def mark_run(kind):
    kinds = done_today() | {kind}
    RUNS.write_text(json.dumps({"date": _today(), "kinds": sorted(kinds)}), encoding="utf-8")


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


def build(kind, script, dry):
    fmt = config.LONG_FORMAT if kind == "long" else config.SHORT_FORMAT
    work = WORK / kind
    work.mkdir(parents=True)
    if TEST_MODE and not dry:
        script["scenes"] = script["scenes"][:TEST_SCENES]
    if not dry and getattr(config, "STORY_VISUALS", True):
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
            )
        )
    final, credits = video.assemble(script, audios, work, fmt)
    thumb = video.make_thumbnail(final, script["title"], work / "thumb.jpg", fmt, script) if kind == "long" else None
    print(f"[{kind}] {final} ({video.duration(final):.0f} sec)")
    return final, credits, thumb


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
    """Build & emit the plan report when PLAN_ONLY is enabled, then clear plan_only in the brief for next run."""
    lines = ["=== VIDEO PLAN (awaiting your approval - not rendered or uploaded) ===", ""]
    for kind, topic, script, prof, disc in entries:
        syn = (disc or {}).get("synthesis") or {}
        fact = script.get("_fact") or {}
        lines.append(f"Format: {kind.upper()} -> targets: {', '.join(targets(kind))}")
        lines.append(f"Niche: {prof.get('niche')} | Visual mode: {config.VISUAL_STYLE} | Language: {config.LANGUAGE}")
        lines.append(f"Topic: {topic}")
        lines.append(f"Title: {script.get('title')}")
        if syn.get("unique_angle"):
            lines.append(f"Unique angle: {syn['unique_angle']}")
        if syn.get("why_different"):
            lines.append(f"Why different: {syn['why_different']}")
        if syn.get("avoid_patterns"):
            lines.append(f"Avoid (weak/cringe): {', '.join(syn['avoid_patterns'][:4])}")
        if script.get("scenes"):
            lines.append(f"Hook (scene 1): {script['scenes'][0].get('narration', '')[:180]}")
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
    lines.append("Next step: re-run the workflow with plan_only unchecked (and leave topic blank to use this saved brief, or enter a new topic) to render and upload.")
    text = "\n".join(lines)
    (ROOT / "latest_plan.txt").write_text(text, encoding="utf-8")
    _clear_plan_only_flags(briefs)
    _write_summary_md("Planned Video Brief", text)
    print(text)
    notify.telegram(text)


def _requested_formats(pending_briefs):
    """Respect explicit brief formats or workflow video_type so we never make an unwanted second video."""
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

    skip = set() if (dry or TEST_MODE or PLAN_ONLY_FORCE_ON or os.getenv("FORCE_RUN")) else done_today()
    want_long = req_long and "long" not in skip
    want_short = req_short and "short" not in skip
    if skip:
        print(f"[daily cap] already published today: {sorted(skip)} - skipping those (set FORCE_RUN=1 to override)")
    if not (want_long or want_short):
        print("[daily cap] nothing left to make today")
        return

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

    if TEST_MODE:
        print("[test mode] videos upload as PRIVATE and nothing is saved")
    if plan_only:
        print("[plan mode] will stop after discovery, script & fact-check (no render/upload)")

    # Apply the primary profile to config (if short+long, prefer short or first active)
    primary_prof = _PROFILES.get("short") or _PROFILES.get("long") or active_prof
    niche.apply_to_config(primary_prof)
    print(f"[niche] active='{primary_prof.get('niche')}' topic='{primary_prof.get('label')}' visual='{config.VISUAL_STYLE}' formats={[k for k, v in (('long', want_long), ('short', want_short)) if v]}")

    # Run discovery per requested kind (skipped in --dry-run)
    for kind, prof in _PROFILES.items():
        if dry:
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
                # If user left sub_topic empty, enrich with discovered non-duplicate sub-topic
                if not mine.get("sub_topic") and (disc.get("synthesis") or {}).get("chosen_topic") and not mine.get("main_topic"):
                    mine["topic"] = disc["synthesis"]["chosen_topic"]
                    mine["title"] = disc["synthesis"]["chosen_topic"][:70]
                print(f"[my content:{kind}] using {Path(mine['path']).name}: {mine['title']}")
                try:
                    sc = my_content.to_script(
                        mine, kind, prof=prof, dry=dry, discovery_block=d_block, extra_queries=yt_ideas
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
        if dry:
            sc = script_gen.sample_script(topic) if kind == "long" else script_gen.sample_short_script(topic)
            sc["_fact"] = {"supported": 0, "tradition": [], "unsure": [], "contradicted": [], "source_pages": 0, "sources": [], "checks": []}
        else:
            res_info = research.material_info(topic, prof, extra_queries=yt_ideas)
            mat_block = research.prompt_block(topic, prof, extra_queries=yt_ideas)
            rec_block = trend_recipe.prompt_block(prof["key"], kind)
            if kind == "long":
                sc = script_gen.write_script(topic, profile=prof, material_block=mat_block, recipe_block=rec_block, discovery_block=d_block)
            else:
                sc = script_gen.write_short_script(topic, profile=prof, material_block=mat_block, recipe_block=rec_block, discovery_block=d_block)
            checks = my_content.fact_check(sc, mat_block, prof, res_info["pages"])
            verified, trad, unverified, bad = my_content.report(checks)
            if unverified and not bad:
                sc = my_content._soften_unverified(sc, unverified, res_info["text"])
                checks = my_content.fact_check(sc, mat_block, prof, res_info["pages"])
                verified, trad, unverified, bad = my_content.report(checks)
            sc["_fact"] = {
                "supported": len(verified), "tradition": trad[:6], "unsure": unverified[:8],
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

    # Drop blocked scripts before rendering
    if long_script and long_script.get("_blocked"):
        long_script = None
    if short_script and short_script.get("_blocked"):
        short_script = None
    if not (long_script or short_script):
        if _NOTES:
            notify.telegram("\n\n".join(_NOTES))
        print("[main] nothing passed fact-check to render")
        return

    with ThreadPoolExecutor(max_workers=2) as ex:
        f_l = ex.submit(build, "long", long_script, dry) if long_script else None
        f_s = ex.submit(build, "short", short_script, dry) if short_script else None
        long_out = f_l.result() if f_l else None
        short_out = f_s.result() if f_s else None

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

    if long_out:
        try:
            final, credits, thumb = long_out
            desc = long_script.get("description", "") + credits_text(credits)
            if config.AI_DISCLOSURE:
                desc += "\n\nNarration generated with AI text-to-speech."
            long_id, at = uploader.upload(final, thumb, long_script["title"], desc, long_script.get("tags", []), test=TEST_MODE)
            messages.append(
                f"Long: {long_script['title']}\nhttps://youtu.be/{long_id}\n"
                + ("PRIVATE test upload" if TEST_MODE else f"Publishes {at} (UTC)")
            )
            if long_script.get("_fact"):
                messages[-1] += _fact_line(long_script["_fact"])
            if not TEST_MODE:
                mark_done(long_topic, long_row, long_script["title"], "long")
                mark_run("long")
                if "long" in _MINE:
                    my_content.finish(_MINE["long"])
        except Exception:  # noqa: BLE001
            err = traceback.format_exc()
            print(err)
            messages.append("Long FAILED:\n" + err[-800:])

    if short_out:
        tg = targets("short")
        published = False
        final, credits, _ = short_out
        if "youtube" in tg:
            try:
                desc = short_script.get("description", "") + credits_text(credits)
                if config.AI_DISCLOSURE:
                    desc += "\n\nNarration generated with AI text-to-speech."
                desc += "\n\n#Shorts"
                sid, at = uploader.upload(final, None, short_script["title"], desc, short_script.get("tags", []), short=True, test=TEST_MODE)
                messages.append(
                    f"Short: {short_script['title']}\nhttps://youtube.com/shorts/{sid}\n"
                    + ("PRIVATE test upload" if TEST_MODE else f"Publishes {at} (UTC)")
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
            mark_run("short")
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

"""Daily pipeline: topic -> script -> voice -> video (+ Short) -> scheduled YouTube upload.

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
import llm
import notify
import director
import focus
import my_content
import script_gen
import tts
import video

ROOT = Path(__file__).parent
_FOCUS = {}                      # kind -> content focus chosen for THIS run (see focus.py)
_MINE = {}                       # kind -> the my_content/ file used for this run
_TARGETS = {}                    # kind -> where to publish (youtube / instagram)
_NOTES = []                      # messages about my_content files (fact-check failures)
HISTORY = ROOT / "history.json"
RUNS = ROOT / "runs.json"
WORK = ROOT / "work"
TEST_MODE = os.getenv("TEST_MODE", "").lower() in ("1", "true", "yes")   # private upload, nothing is saved
TEST_SCENES = int(os.getenv("TEST_SCENES", "3"))   # in test mode only render this many scenes per video


def topic_path(kind):
    if getattr(config, "CONTENT_MODE", "") != "ramayana":
        return ROOT / ("topics.csv" if kind == "long" else "short_topics.csv")
    return ROOT / focus.topic_file(_FOCUS.get(kind) or focus.pick_name(kind), kind)


def load_topics(kind="long"):
    p = topic_path(kind)
    if not p.exists():
        return []
    with open(p, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def save_topics(rows, kind="long"):
    with open(topic_path(kind), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["topic", "used"])
        w.writeheader()
        w.writerows(rows)


def _niche(kind):
    if getattr(config, "CONTENT_MODE", "") == "ramayana" and _FOCUS.get(kind):
        return focus.niche(_FOCUS[kind])
    return config.NICHE


def pick_topic(kind, dry_run):
    rows = load_topics(kind)
    for r in rows:
        if r["used"].strip() != "1":
            return r["topic"], r
    if dry_run:
        return "Sample topic", None
    past = json.loads(HISTORY.read_text()) if HISTORY.exists() else []
    what = ("a quick one-idea YouTube Short (a myth, a 'why does X happen', or one surprising fact)"
            if kind == "short" else "a deeper YouTube explainer video")
    d = llm.generate_json(
        f'Suggest ONE new topic for {what} about {_niche(kind)} for {config.AUDIENCE}. '
        f'Avoid these past topics: {past[-80:]}. Return JSON: {{"topic": "..."}}',
        validate=lambda x: x["topic"])
    return d["topic"], None


# ---- one long video and one Short per day, even if the workflow is started by hand twice ----
def _today():
    return dt.datetime.now(ZoneInfo(config.PUBLISH_TZ)).strftime("%Y-%m-%d")


def done_today():
    try:
        d = json.loads(RUNS.read_text())
        return set(d.get("kinds", [])) if d.get("date") == _today() else set()
    except Exception:  # noqa: BLE001
        return set()


def mark_run(kind):
    kinds = done_today() | {kind}
    RUNS.write_text(json.dumps({"date": _today(), "kinds": sorted(kinds)}))


def prosody(kind, i, n):
    """(rate, pitch) per scene so the voice has a natural rhythm: lively hook, calm middle, slower landing."""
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
    try:                                   # shift the whole voice (e.g. -4 = deeper, like the reference narrator)
        hz = int(re.sub(r"[^\d+-]", "", pitch) or 0) + int(getattr(config, "VOICE_PITCH_OFFSET", 0))
        pitch = f"{hz:+d}Hz"
    except ValueError:
        pass
    return f"{b + dr:+d}%", pitch


def build(kind, script, dry):
    """Voiceover + video for one format. kind = 'long' or 'short'.
    Returns (final_path, credits, thumb_or_None)."""
    fmt = config.LONG_FORMAT if kind == "long" else config.SHORT_FORMAT
    work = WORK / kind
    work.mkdir(parents=True)
    if TEST_MODE and not dry:
        script["scenes"] = script["scenes"][:TEST_SCENES]   # a private test doesn't need the full-length video
    if not dry and getattr(config, "STORY_VISUALS", True):
        script = director.direct(script, fmt["height"] > fmt["width"])
    n = len(script["scenes"])
    audios = []
    for i, s in enumerate(script["scenes"]):
        rate, pitch = prosody(kind, i, n)
        audios.append(tts.synth(s["narration"], str(work / f"voice{i}.mp3"), dry_run=dry, rate=rate,
                                speech=s.get("speech") if getattr(config, "SPEECH_DEVANAGARI", False) else None,
                                pitch=pitch))
    final, credits = video.assemble(script, audios, work, fmt)
    thumb = video.make_thumbnail(final, script["title"], work / "thumb.jpg", fmt, script) if kind == "long" else None
    print(f"[{kind}] {final} ({video.duration(final):.0f} sec)")
    return final, credits, thumb


def targets(kind):
    return _TARGETS.get(kind) or list(getattr(config, "PUBLISH_TARGETS", {}).get(kind, ["youtube"]))


def reel_publish(final, script):
    """Posts the Short's video as an Instagram Reel. Returns (published, message)."""
    if TEST_MODE:
        return False, "Instagram Reel: skipped in test mode (Instagram has no private upload)"
    if not getattr(config, "INSTAGRAM_PUBLISH", False):
        return False, "Instagram Reel NOT posted: set INSTAGRAM_PUBLISH = True in config.py (see INSTAGRAM_SETUP.md)"
    import instagram_uploader
    _, link = instagram_uploader.upload_reel(final, instagram_uploader.build_caption(script, _FOCUS.get("short")))
    left = instagram_uploader.token_days_left()
    warn = f"\nWARNING: your Instagram token expires in {left} days - renew it (INSTAGRAM_SETUP.md, step 8)" if left is not None and left < 10 else ""
    return True, f"Reel: {script['title']}\n{link}{warn}"


def _fact_line(f):
    line = f"\nFact check: {f['supported']} supported, {len(f['unsure'])} unverified"
    for c in f["unsure"][:3]:
        line += f"\n - check: {c.get('claim')} ({c.get('note')})"
    return line


def credits_text(credits):
    return "\n\nStock footage: Pexels (" + ", ".join(credits) + ")" if credits else ""


def main():
    dry = "--dry-run" in sys.argv
    if not (config.MAKE_LONG or config.MAKE_SHORT):
        raise SystemExit("config.py: enable MAKE_LONG and/or MAKE_SHORT")
    if WORK.exists():
        shutil.rmtree(WORK)
    WORK.mkdir()

    skip = set() if (dry or TEST_MODE or os.getenv("FORCE_RUN")) else done_today()
    want_long = config.MAKE_LONG and "long" not in skip
    want_short = config.MAKE_SHORT and "short" not in skip
    if skip:
        print(f"[daily cap] already published today: {sorted(skip)} - skipping those (set FORCE_RUN=1 to override)")
    if not (want_long or want_short):
        print("[daily cap] nothing left to make today")
        return
    if TEST_MODE:
        print("[test mode] videos upload as PRIVATE and nothing is saved")
    if getattr(config, "CONTENT_MODE", "") == "ramayana":
        _FOCUS.update(focus.today())
        print(f"[focus] long video: {_FOCUS['long']} | Short: {_FOCUS['short']}")

    # ---- 1. scripts: the long video and the Short have DIFFERENT topics and different structure ----
    long_topic = short_topic = None
    long_row = short_row = None
    long_script = short_script = None

    def make(kind):
        """The script for one format: your own file from my_content/ first (if any), otherwise the next topic."""
        if getattr(config, "MY_CONTENT_FIRST", True):
            mine = my_content.take(kind)
            if mine:
                if mine.get("focus") in focus.FOCI and getattr(config, "CONTENT_MODE", "") == "ramayana":
                    _FOCUS[kind] = mine["focus"]
                print(f"[my content:{kind}] using {Path(mine['path']).name}: {mine['title']}")
                try:
                    sc = my_content.to_script(mine, kind, _FOCUS.get(kind), dry)
                    if sc.get("_blocked"):
                        rep = my_content.block(mine, sc, move=not TEST_MODE)
                        _NOTES.append(f"Your {kind} file '{mine['title']}' was NOT published: fact check found errors.\n{rep[:700]}")
                        print(rep)
                    else:
                        _MINE[kind] = mine
                        _TARGETS[kind] = mine.get("targets") or []
                        print(f"[script:{kind}] {sc['title']} ({len(sc['scenes'])} scenes)")
                        return mine["title"], None, sc
                except Exception as e:  # noqa: BLE001
                    print(f"[my content:{kind}] failed ({str(e)[:200]}) - using the next topic instead")
        topic, row = pick_topic(kind, dry)
        print(f"[topic:{kind}] {topic}")
        if dry:
            sc = script_gen.sample_script(topic) if kind == "long" else script_gen.sample_short_script(topic)
        elif kind == "long":
            sc = script_gen.write_script(topic, focus=_FOCUS.get("long"))
        else:
            sc = script_gen.write_short_script(topic, focus=_FOCUS.get("short"))
        print(f"[script:{kind}] {sc['title']} ({len(sc['scenes'])} scenes)")
        return topic, row, sc

    with ThreadPoolExecutor(max_workers=2) as ex:      # the two scripts are independent -> write them at the same time
        f_long = ex.submit(make, "long") if want_long else None
        f_short = ex.submit(make, "short") if want_short else None
        if f_long:
            long_topic, long_row, long_script = f_long.result()
        if f_short:
            short_topic, short_row, short_script = f_short.result()

    if getattr(config, "CONTENT_MODE", "") == "ramayana":
        config.DEFAULT_TAGS = focus.get(_FOCUS["long"])["tags"]
        config.SHORT_TAGS = focus.get(_FOCUS["short"])["short_tags"]

    # ---- 2. render ----
    with ThreadPoolExecutor(max_workers=2) as ex:      # render long + Short at the same time (separate work dirs)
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

    # ---- 3. upload ----
    import uploader
    messages = []

    if long_out:
        try:
            final, credits, thumb = long_out
            desc = long_script.get("description", "") + credits_text(credits)
            if config.AI_DISCLOSURE:
                desc += "\n\nNarration generated with AI text-to-speech."
            long_id, at = uploader.upload(final, thumb, long_script["title"], desc, long_script.get("tags", []),
                                          test=TEST_MODE)
            messages.append(f"Long: {long_script['title']}\nhttps://youtu.be/{long_id}\n"
                            + ("PRIVATE test upload" if TEST_MODE else f"Publishes {at} (UTC)"))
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
                sid, at = uploader.upload(final, None, short_script["title"], desc,
                                          short_script.get("tags", []), short=True, test=TEST_MODE)
                messages.append(f"Short: {short_script['title']}\nhttps://youtube.com/shorts/{sid}\n"
                                + ("PRIVATE test upload" if TEST_MODE else f"Publishes {at} (UTC)"))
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

    notify.telegram("\n\n".join(messages + _NOTES))
    if any("FAILED" in m for m in messages) and not any(("youtu" in m or "instagram" in m) for m in messages):
        sys.exit(1)


def mark_done(topic, row, title, kind="long"):
    if row is not None:
        rows = load_topics(kind)
        for r in rows:
            if r["topic"] == topic:
                r["used"] = "1"
        save_topics(rows, kind)
    past = json.loads(HISTORY.read_text()) if HISTORY.exists() else []
    past.append(title)
    HISTORY.write_text(json.dumps(past[-300:], indent=1))


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001
        err = traceback.format_exc()
        print(err)
        notify.telegram("Daily video FAILED:\n" + err[-1500:])
        sys.exit(1)

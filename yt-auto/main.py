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
from pathlib import Path
from zoneinfo import ZoneInfo

import config
import llm
import notify
import director
import script_gen
import tts
import video

ROOT = Path(__file__).parent
TOPIC_FILES = {"long": ROOT / "topics.csv", "short": ROOT / "short_topics.csv"}   # separate ideas per format
HISTORY = ROOT / "history.json"
RUNS = ROOT / "runs.json"
WORK = ROOT / "work"
TEST_MODE = os.getenv("TEST_MODE", "").lower() in ("1", "true", "yes")   # private upload, nothing is saved


def load_topics(kind="long"):
    p = TOPIC_FILES[kind]
    if not p.exists():
        return []
    with open(p, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def save_topics(rows, kind="long"):
    with open(TOPIC_FILES[kind], "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["topic", "used"])
        w.writeheader()
        w.writerows(rows)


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
        f'Suggest ONE new topic for {what} about {config.NICHE} for {config.AUDIENCE}. '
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
    return f"{b + dr:+d}%", pitch


def build(kind, script, dry):
    """Voiceover + video for one format. kind = 'long' or 'short'.
    Returns (final_path, credits, thumb_or_None)."""
    fmt = config.LONG_FORMAT if kind == "long" else config.SHORT_FORMAT
    work = WORK / kind
    work.mkdir(parents=True)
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

    # ---- 1. scripts: the long video and the Short have DIFFERENT topics and different structure ----
    long_topic = short_topic = None
    long_row = short_row = None
    long_script = short_script = None
    if want_long:
        long_topic, long_row = pick_topic("long", dry)
        print(f"[topic:long] {long_topic}")
        long_script = script_gen.sample_script(long_topic) if dry else script_gen.write_script(long_topic)
        print(f"[script:long] {long_script['title']} ({len(long_script['scenes'])} scenes)")
    if want_short:
        short_topic, short_row = pick_topic("short", dry)
        print(f"[topic:short] {short_topic}")
        short_script = script_gen.sample_short_script(short_topic) if dry else script_gen.write_short_script(short_topic)
        print(f"[script:short] {short_script['title']} ({len(short_script['scenes'])} scenes)")

    # ---- 2. render ----
    long_out = build("long", long_script, dry) if long_script else None
    short_out = build("short", short_script, dry) if short_script else None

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
            if not TEST_MODE:
                mark_done(long_topic, long_row, long_script["title"], "long")
                mark_run("long")
        except Exception:  # noqa: BLE001
            err = traceback.format_exc()
            print(err)
            messages.append("Long FAILED:\n" + err[-800:])

    if short_out:
        try:
            final, credits, _ = short_out
            desc = short_script.get("description", "") + credits_text(credits)
            if config.AI_DISCLOSURE:
                desc += "\n\nNarration generated with AI text-to-speech."
            desc += "\n\n#Shorts"
            sid, at = uploader.upload(final, None, short_script["title"], desc,
                                      short_script.get("tags", []), short=True, test=TEST_MODE)
            messages.append(f"Short: {short_script['title']}\nhttps://youtube.com/shorts/{sid}\n"
                            + ("PRIVATE test upload" if TEST_MODE else f"Publishes {at} (UTC)"))
            if not TEST_MODE:
                mark_done(short_topic, short_row, short_script["title"], "short")
                mark_run("short")
        except Exception:  # noqa: BLE001
            err = traceback.format_exc()
            print(err)
            messages.append("Short FAILED:\n" + err[-800:])

    notify.telegram("\n\n".join(messages))
    if any("FAILED" in m for m in messages) and not any("youtu" in m for m in messages):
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

"""Learns the editing style of TRENDING YouTube Shorts, automatically and for free.

1. YouTube Data API (free key) finds recent Shorts in your niche with the fastest view growth.
2. Gemini API watches each public Short by its URL (Google reads it; nothing is downloaded or kept by us)
   and describes the editing style as numbers + short notes.
3. The numbers are merged into style_profile.json (rolling window); style.py then steers our OWN scenes.

Never breaks the daily run: any failure (no key, quota, network) just keeps the existing profile.
Needs env: YOUTUBE_API_KEY (free) and GEMINI_API_KEY. Without YOUTUBE_API_KEY it does nothing.
"""
import datetime as dt
import json
import os
import re
import sys
from pathlib import Path

import requests

import config
import discover
import focus
import keys
import llm
import niche

PROFILE = Path(__file__).with_name("style_profile.json")
KEEP = 6                 # rolling number of learned trend profiles
PICK = 1                 # Shorts analysed per run (video input is heavy on the free Gemini limits)
DAYS = 14
REFRESH_DAYS = 6          # learn from trending Shorts about once a week (each watch uses a lot of the free quota)
YT = "https://www.googleapis.com/youtube/v3"

PROMPT = """You are a video-editing analyst. Watch this vertical YouTube Short and describe ONLY its editing and
animation style (not its topic). Return ONLY JSON:
{
 "avg_shot_seconds": number,        // average seconds between visual changes/cuts
 "hook_shot_seconds": number,       // average shot length in the first 5 seconds
 "transition": "cut" | "zoom" | "slide" | "dissolve" | "glitch",
 "punch_in": "none" | "subtle" | "strong",     // zoom-ins on cuts
 "caption_style": "none" | "plain" | "highlight_word" | "boxed_word",
 "caption_position": "top" | "middle" | "lower_middle" | "bottom",
 "background": "dark_studio" | "bright" | "colourful_gradient" | "stock_footage" | "3d_render",
 "uses_motion_graphics": true | false,
 "visual_types": ["short phrases like 'animated flow diagram', 'kinetic text', 'particles', '3D object'"],
 "music_energy": "low" | "medium" | "high",
 "notes": "2 sentences on what makes the edit feel professional and engaging"
}"""


def _iso_seconds(d):
    m = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", d or "")
    if not m:
        return 10**6
    h, mi, s = (int(x or 0) for x in m.groups())
    return h * 3600 + mi * 60 + s


def _search_ids(key, q, since):
    r = requests.get(f"{YT}/search", timeout=40, params=dict(
        part="id", type="video", videoDuration="short", order="viewCount", maxResults=30,
        q=q, publishedAfter=since), headers={"x-goog-api-key": key})
    r.raise_for_status()
    return [i["id"]["videoId"] for i in r.json().get("items", [])]


def find_trending(key, queries=None):
    """Short search phrases work far better than the long NICHE sentence (that one found nothing)."""
    since = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    queries = queries or getattr(config, "TREND_QUERIES", None) or [str(getattr(config, "NICHE", "science"))[:40]]
    ids = []
    for q in queries:
        try:
            ids += [i for i in _search_ids(key, q, since) if i not in ids]
        except Exception as e:  # noqa: BLE001
            print(f"[trend] search '{q}' failed: {str(e)[:120]}")
    if not ids:
        return []
    r = requests.get(f"{YT}/videos", timeout=40, params=dict(
        part="contentDetails,statistics,snippet", id=",".join(ids[:50])), headers={"x-goog-api-key": key})
    r.raise_for_status()
    now = dt.datetime.now(dt.timezone.utc)
    scored = []
    for v in r.json().get("items", []):
        if _iso_seconds(v["contentDetails"]["duration"]) > 60:
            continue
        pub = dt.datetime.fromisoformat(v["snippet"]["publishedAt"].replace("Z", "+00:00"))
        hours = max(6.0, (now - pub).total_seconds() / 3600)
        views = int(v["statistics"].get("viewCount", 0))
        scored.append((views / hours, v["id"]))              # view velocity
    scored.sort(reverse=True)
    return [vid for _, vid in scored[:PICK]]


def analyse(video_id=None, prompt=None, path=None):
    """Asks Gemini to watch the public Short by URL. Watching a video is the most expensive thing the free quota does, so:
    low video resolution, and at the first 'limit reached' this STOPS (the daily video needs that quota more than this does)."""
    last = None
    if path:                                                 # a local video (e.g. a reel you saved): sent inline, so keep it small
        import base64
        raw = Path(path).read_bytes()
        if len(raw) > 18 * 1024 * 1024:
            raise RuntimeError(f"{Path(path).name} is over 18 MB - trim it to its first 60-90 seconds")
        part = {"inline_data": {"mime_type": "video/mp4", "data": base64.b64encode(raw).decode()}}
    else:
        part = {"file_data": {"file_uri": f"https://www.youtube.com/watch?v={video_id}"}}
    models = (llm._auto_pick(llm._gemini_available_models()) or ["gemini-3.5-flash"])[:2]
    for model in models:
        body = {"contents": [{"parts": [
            part, {"text": prompt or PROMPT}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2,
                                 "mediaResolution": "MEDIA_RESOLUTION_LOW"}}
        key = keys.first()
        r = requests.post(f"{llm.GEMINI_BASE}/models/{model}:generateContent", json=body, timeout=240,
                          headers={"x-goog-api-key": key})
        if r.status_code == 429:
            delay, daily, msg = llm.quota_info(r)
            keys.limited(key, (delay or 60) + 2, daily, f"({model}, style learning)")
            raise RuntimeError("free Gemini limit reached - style learning skipped so the video can use the quota")
        if r.status_code == 200:
            try:
                return llm._clean_json(r.json()["candidates"][0]["content"]["parts"][0]["text"])
            except Exception as e:  # noqa: BLE001
                last = e
        else:
            last = f"{model}: HTTP {r.status_code}"
    raise RuntimeError(f"gemini failed: {last}")


def _num(v, lo, hi, default):
    try:
        return max(lo, min(hi, float(v)))
    except Exception:  # noqa: BLE001
        return default


def to_profile(d, mode="general"):
    """Gemini's description -> the same 'style' knobs style_analyzer.derive() makes."""
    shot = _num(d.get("avg_shot_seconds"), 1.0, 6.0, 3.0)
    zoom = {"none": 0.05, "subtle": 0.07, "strong": 0.11}.get(d.get("punch_in"), 0.08)
    cy = {"top": 0.25, "middle": 0.5, "lower_middle": 0.7, "bottom": 0.85}.get(d.get("caption_position"))
    cap = d.get("caption_style") in ("highlight_word", "boxed_word")
    return dict(
        format="vertical", source="gemini",
        style=dict(
            shot_len=round(shot, 2),
            hook_shot_len=round(_num(d.get("hook_shot_seconds"), 1.0, 5.0, shot), 2),
            zoom=zoom,
            transition=0.15 if d.get("transition") in ("cut", "glitch") else 0.3,
            studio=d.get("background") in ("dark_studio", "3d_render"),
            caption_highlight=cap, caption_y=cy if cap else None),
        visual_types=[str(x)[:40] for x in (d.get("visual_types") or [])][:6],
        notes=str(d.get("notes", ""))[:300],
        mode=mode,
        learned=dt.date.today().isoformat())


def main():
    ykey = os.environ.get("YOUTUBE_API_KEY")
    if not ykey or not keys.have():
        print("[trend] YOUTUBE_API_KEY / GEMINI_API_KEY not set - keeping existing style profile")
        return 0
    try:
        prof = niche.active_from_env()
        mode = "ramayana" if prof.get("is_ramayana") else prof.get("key", "general")
        data = json.loads(PROFILE.read_text(encoding="utf-8")) if PROFILE.exists() else {"profiles": {}}
        profs = data.setdefault("profiles", {})
        newest = max((p.get("learned", "") for k, p in profs.items() if k.startswith("trend_") and p.get("mode") == mode), default="")
        if newest and (dt.date.today() - dt.date.fromisoformat(newest)).days < REFRESH_DAYS:
            print(f"[trend] style for '{mode}' was learned on {newest} (refreshes every {REFRESH_DAYS} days) - skipping, saving the free quota")
            return 0
        cached_disc = discover.cached_for(prof, os.getenv("BRIEF_CATEGORY", ""), "short")
        if cached_disc and cached_disc.get("winners"):
            ids = [w["id"] for w in cached_disc["winners"][:PICK]]
        else:
            ids = find_trending(ykey, prof.get("yt_queries") or None)
        print(f"[trend] trending Shorts picked for '{mode}': {ids}")
        got = 0
        for vid in ids:
            try:
                p = to_profile(analyse(vid), mode=mode)
                profs[f"trend_{vid}"] = p
                got += 1
                print(f"[trend] {vid}: shot {p['style']['shot_len']}s, zoom {p['style']['zoom']}, {p['visual_types']}")
            except Exception as e:  # noqa: BLE001
                print(f"[trend] skip {vid}: {e}")
        trend = sorted((k for k in profs if k.startswith("trend_")), key=lambda k: profs[k].get("learned", ""))
        for k in trend[:-KEEP]:
            del profs[k]
        if got:
            PROFILE.write_text(json.dumps(data, indent=1), encoding="utf-8")
            print(f"[trend] style_profile.json updated with {got} new trending Shorts")
    except Exception as e:  # noqa: BLE001
        print(f"[trend] failed ({e}) - keeping existing style profile")
    return 0


if __name__ == "__main__":
    sys.exit(main())

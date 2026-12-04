"""Finds what is trending / viral around each content focus on YouTube and Instagram and turns it into new topic ideas.

For every enabled focus (Ramayana, Hanuman, Angad, ...):
  * YouTube Data API (free key YOUTUBE_API_KEY): the fastest-growing recent Shorts for the focus's search words (title, views,
    views per hour).
  * Instagram Graph API hashtag search (official, free; needs IG_USER_ID + IG_ACCESS_TOKEN, see RAMAYANA_README.md): top posts of the
    focus's hashtags (caption + likes/comments only; no media is downloaded).
  * instagram_ideas.txt: anything you paste (captions, hashtags, reel titles). No API needed.
The LLM spots the themes that perform and proposes NEW, original topics (no copying) which are appended to that focus's topic lists
(topics.csv / short_topics.csv for ramayana, topics_<focus>.csv / short_topics_<focus>.csv for the others).

What this CANNOT do: Instagram's API gives no video, so Instagram only teaches us WHICH topics and angles work. The look of viral videos
is learned separately from public YouTube Shorts (trend_learner.py, Gemini watches them) and from reference videos you give
(style_analyzer.py). Nothing here scrapes Instagram. Never breaks the daily run: any problem is printed and skipped.
"""
import csv
import datetime as dt
import json
import os
import re
import sys
from pathlib import Path

import requests

import config
import focus
import llm

HERE = Path(__file__).parent
CACHE = HERE / "viral_trends.json"
IDEAS = HERE / "instagram_ideas.txt"
GRAPH = "https://graph.facebook.com/v21.0"
YT = "https://www.googleapis.com/youtube/v3"
MAX_WAITING = 120          # per focus: stop adding when this many unused topics already wait
DAYS = 30


# ------------------------------------------------------------------ sources
def youtube_titles(queries):
    """[(views_per_hour, views, title)] of the fastest-growing recent Shorts for these search words."""
    key = os.getenv("YOUTUBE_API_KEY", "").strip()
    if not key:
        return []
    since = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    ids = []
    for q in queries[:3]:
        try:
            r = requests.get(f"{YT}/search", timeout=30, headers={"x-goog-api-key": key}, params=dict(
                part="id", type="video", videoDuration="short", order="viewCount", maxResults=15, q=q, publishedAfter=since))
            r.raise_for_status()
            ids += [i["id"]["videoId"] for i in r.json().get("items", []) if i["id"]["videoId"] not in ids]
        except Exception as e:  # noqa: BLE001
            print(f"[viral] youtube '{q}': {str(e)[:140]}")
    if not ids:
        return []
    out = []
    try:
        r = requests.get(f"{YT}/videos", timeout=30, headers={"x-goog-api-key": key},
                         params=dict(part="snippet,statistics,contentDetails", id=",".join(ids[:45])))
        r.raise_for_status()
        now = dt.datetime.now(dt.timezone.utc)
        for v in r.json().get("items", []):
            m = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", v["contentDetails"]["duration"])
            h, mi, s = (int(x or 0) for x in m.groups()) if m else (9, 9, 9)
            if h * 3600 + mi * 60 + s > 120:
                continue
            pub = dt.datetime.fromisoformat(v["snippet"]["publishedAt"].replace("Z", "+00:00"))
            views = int(v["statistics"].get("viewCount", 0))
            out.append((views / max(6.0, (now - pub).total_seconds() / 3600), views, v["snippet"]["title"][:120]))
    except Exception as e:  # noqa: BLE001
        print(f"[viral] youtube stats: {str(e)[:140]}")
    out.sort(reverse=True)
    return out[:15]


def instagram_posts(tags):
    """[(engagement, hashtag, caption)] from the official Graph API hashtag search."""
    uid, tok = os.getenv("IG_USER_ID", "").strip(), os.getenv("IG_ACCESS_TOKEN", "").strip()
    if not (uid and tok):
        return []
    out = []
    for tag in tags:
        try:
            r = requests.get(f"{GRAPH}/ig_hashtag_search", timeout=30, params=dict(user_id=uid, q=tag, access_token=tok))
            r.raise_for_status()
            hid = r.json()["data"][0]["id"]
            r = requests.get(f"{GRAPH}/{hid}/top_media", timeout=30, params=dict(
                user_id=uid, access_token=tok, limit=25, fields="id,caption,media_type,like_count,comments_count,timestamp"))
            r.raise_for_status()
            for m in r.json().get("data", []):
                cap = (m.get("caption") or "").strip().replace("\n", " ")[:260]
                if cap:
                    out.append((int(m.get("like_count") or 0) + 3 * int(m.get("comments_count") or 0), tag, cap))
        except Exception as e:  # noqa: BLE001
            print(f"[viral] instagram #{tag}: {str(e)[:140]}")
    out.sort(reverse=True)
    return out[:25]


def pasted_ideas():
    if not IDEAS.exists():
        return []
    return [l.strip()[:260] for l in IDEAS.read_text(encoding="utf-8").splitlines()
            if l.strip() and not l.startswith("#")][:60]


# ------------------------------------------------------------------ topic files
def _rows(path):
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _append(path, topics):
    rows = _rows(path)
    have = {r["topic"].strip().lower() for r in rows}
    new = []
    for t in topics:
        t = str(t).strip()
        if t and t.lower() not in have:
            have.add(t.lower())
            new.append({"topic": t, "used": "0"})
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["topic", "used"])
        w.writeheader()
        w.writerows(rows + new)
    return len(new)


def _fresh(cache, name):
    try:
        last = dt.date.fromisoformat(cache[name]["date"])
        return (dt.date.today() - last).days < int(getattr(config, "TREND_REFRESH_DAYS", 3))
    except Exception:  # noqa: BLE001
        return False


# ------------------------------------------------------------------ main
def research_focus(name, ideas):
    f = focus.get(name)
    yt = youtube_titles(focus.trend_queries([name]))
    ig = instagram_posts(f["hashtags"][:3])
    if not (yt or ig or ideas):
        print(f"[viral] {name}: no YOUTUBE_API_KEY, no Instagram token and no instagram_ideas.txt - skipping")
        return None
    sl, ss = (HERE / focus.topic_file(name, "long")), (HERE / focus.topic_file(name, "short"))
    waiting = [r["topic"] for p in (sl, ss) for r in _rows(p) if r["used"].strip() != "1"]
    if len(waiting) > MAX_WAITING:
        print(f"[viral] {name}: {len(waiting)} topics already waiting - skipping")
        return None
    done = [r["topic"] for p in (sl, ss) for r in _rows(p)][-60:]
    mat = ("YouTube Shorts (views per hour, views, title):\n"
           + "\n".join(f"- {v:,.0f}/h, {n:,} views: {t}" for v, n, t in yt)
           + "\nInstagram top posts (engagement, #hashtag, caption):\n"
           + "\n".join(f"- {s:,}, #{t}: {c}" for s, t, c in ig)
           + "\nIdeas the channel owner collected:\n" + "\n".join(f"- {i}" for i in ideas))
    prompt = f"""You research what is trending and viral on YouTube Shorts and Instagram Reels for ONE subject of a Ramayana story channel.
Subject: {f['label']} ({f['about']}).

{mat[:9000]}

Find the themes, hooks and formats that perform (lesser-known episodes, a character's point of view, relatable lessons, facts, emotions).
Then propose NEW topics about this subject. Rules: never copy a title or caption; every topic must be a real episode, character or lesson from the
Ramayana tradition that you are sure exists (no invented events); respectful, affectionate tone, never mocking any deity, character or community;
relatable angles ("5 lessons from...", "POV: you are...") are welcome. Do not repeat these existing topics: {done}.
Return ONLY JSON: {{"themes": ["3-6 short themes that perform"], "hooks": ["3-5 hook styles that perform, e.g. 'secret fact', 'POV'"],
 "short_topics": ["8 topics for 60-100 second Shorts, each under 12 words"], "long_topics": ["3 deeper topics for 6 minute videos, each under 15 words"]}}"""
    d = llm.generate_json(prompt, validate=lambda x: x["short_topics"] and x["long_topics"])
    a, b = _append(ss, d["short_topics"][:10]), _append(sl, d["long_topics"][:4])
    print(f"[viral] {name}: themes {d.get('themes')}; hooks {d.get('hooks')}; +{a} short, +{b} long topics "
          f"({len(yt)} YouTube Shorts, {len(ig)} Instagram posts, {len(ideas)} pasted ideas read)")
    return dict(date=dt.date.today().isoformat(), themes=d.get("themes", []), hooks=d.get("hooks", []),
                youtube_read=len(yt), instagram_read=len(ig), added_short=a, added_long=b)


def run():
    try:
        cache = json.loads(CACHE.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        cache = {}
    ideas = pasted_ideas()
    for name in focus.enabled():
        if _fresh(cache, name):
            print(f"[viral] {name}: researched recently - skipping")
            continue
        try:
            res = research_focus(name, ideas)
        except Exception as e:  # noqa: BLE001
            print(f"[viral] {name}: skipped ({str(e)[:160]})")
            continue
        if res:
            cache[name] = res
    CACHE.write_text(json.dumps(cache, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    try:
        run()
    except Exception as e:  # noqa: BLE001
        print(f"[viral] skipped: {str(e)[:200]}")
    sys.exit(0)

"""Finds trending / viral topics and angles on YouTube and Instagram for the active niche & topic.

Uses YouTube Data API + optional Instagram Graph API + instagram_ideas.txt.
All findings are treated strictly as IDEAS and ANGLES (never as verified factual proof).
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
import discover
import focus
import llm
import niche

HERE = Path(__file__).parent
CACHE = HERE / "viral_trends.json"
HISTORY = HERE / "history.json"
IDEAS = HERE / "instagram_ideas.txt"
GRAPH = "https://graph.facebook.com/v21.0"
YT = "https://www.googleapis.com/youtube/v3"
MAX_WAITING = 120
DAYS = 30


def youtube_titles(queries):
    """[(views_per_hour, views, title)] of the fastest-growing recent Shorts for these search words."""
    key = os.getenv("YOUTUBE_API_KEY", "").strip()
    if not key:
        return []
    since = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    ids = []
    for q in queries[:4]:
        try:
            r = requests.get(
                f"{YT}/search",
                timeout=30,
                headers={"x-goog-api-key": key},
                params=dict(part="id", type="video", videoDuration="short", order="viewCount", maxResults=15, q=q, publishedAfter=since),
            )
            r.raise_for_status()
            ids += [i["id"]["videoId"] for i in r.json().get("items", []) if i["id"]["videoId"] not in ids]
        except Exception as e:  # noqa: BLE001
            print(f"[viral] youtube '{q}': {str(e)[:140]}")
    if not ids:
        return []
    out = []
    try:
        r = requests.get(
            f"{YT}/videos",
            timeout=30,
            headers={"x-goog-api-key": key},
            params=dict(part="snippet,statistics,contentDetails", id=",".join(ids[:45])),
        )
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
    uid, tok = os.getenv("IG_USER_ID", "").strip(), os.getenv("IG_ACCESS_TOKEN", "").strip()
    if not (uid and tok):
        return []
    out = []
    for tag in tags:
        try:
            r = requests.get(f"{GRAPH}/ig_hashtag_search", timeout=30, params=dict(user_id=uid, q=tag, access_token=tok))
            r.raise_for_status()
            hid = r.json()["data"][0]["id"]
            r = requests.get(
                f"{GRAPH}/{hid}/top_media",
                timeout=30,
                params=dict(user_id=uid, access_token=tok, limit=25, fields="id,caption,media_type,like_count,comments_count,timestamp"),
            )
            r.raise_for_status()
            for m in r.json().get("data", []):
                cap = (m.get("caption") or "").strip().replace("\n", " ")[:260]
                if cap:
                    out.append((int(m.get("like_count") or 0) + 3 * int(m.get("comments_count") or 0), tag, cap))
        except Exception as e:  # noqa: BLE001
            print(f"[viral] instagram #{tag}: {str(e).replace(tok, '***')[:140]}")
    out.sort(reverse=True)
    return out[:25]


def pasted_ideas():
    if not IDEAS.exists():
        return []
    return [l.strip()[:260] for l in IDEAS.read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")][:60]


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


def _fresh(cache, key):
    try:
        last = dt.date.fromisoformat(cache[key]["date"])
        return (dt.date.today() - last).days < int(getattr(config, "TREND_REFRESH_DAYS", 3))
    except Exception:  # noqa: BLE001
        return False


def _past_history():
    try:
        return [str(x) for x in json.loads(HISTORY.read_text(encoding="utf-8"))] if HISTORY.exists() else []
    except Exception:  # noqa: BLE001
        return []


def research_profile(prof, ideas):
    key = prof.get("scope_key") or prof["key"]
    cat = os.getenv("BRIEF_CATEGORY", prof.get("category", "")).strip()
    dom = prof.get("domain") or ""
    cached_disc = discover.cached_for(prof, cat, "short")
    if cached_disc and (cached_disc.get("topic_top") or cached_disc.get("category_top") or cached_disc.get("niche_top")):
        merged = (cached_disc.get("topic_top") or []) + (cached_disc.get("category_top") or []) + (cached_disc.get("niche_top") or [])
        yt = sorted({r["id"]: (r["vph"], r["views"], r["title"]) for r in merged}.values(), reverse=True)[:15]
    else:
        yt = youtube_titles(prof.get("yt_queries") or prof.get("domain_queries") or [prof.get("label")])
    ig = instagram_posts((prof.get("hashtags") or [])[:3])
    if not (yt or ig or ideas):
        print(f"[viral] {key}: no YOUTUBE_API_KEY, no Instagram token and no instagram_ideas.txt - skipping")
        return None
    topic_k = prof["key"]
    sl, ss = (HERE / niche.topic_file(topic_k, "long")), (HERE / niche.topic_file(topic_k, "short"))
    waiting = [r["topic"] for p in (sl, ss) for r in _rows(p) if r["used"].strip() != "1"]
    if len(waiting) > MAX_WAITING:
        print(f"[viral] {key}: {len(waiting)} topics already waiting - skipping")
        return None
    done = [r["topic"] for p in (sl, ss) for r in _rows(p)][-60:] + _past_history()[-40:]
    mat = (
        "YouTube Shorts (views per hour, views, title):\n"
        + "\n".join(f"- {v:,.0f}/h, {n:,} views: {t}" for v, n, t in yt)
        + "\nInstagram top posts (engagement, #hashtag, caption):\n"
        + "\n".join(f"- {s:,}, #{t}: {c}" for s, t, c in ig)
        + "\nIdeas the channel owner collected:\n"
        + "\n".join(f"- {i}" for i in ideas)
    )
    prompt = f"""You research what is trending and viral on YouTube Shorts and Instagram Reels strictly for:
Niche: {prof.get('niche')}
Category: {cat or 'story'}
Sub-Niche / Domain / Universe: {dom or '(general inside niche)'}
Subject: {prof.get('label')} ({prof.get('about')}).

{mat[:9000]}

Find the themes, hooks, and content angles that perform well inside `{prof.get('niche')} -> {cat or 'story'} -> {dom or prof.get('label')}`.
Propose NEW, original topics about this exact domain/subject.
Rules:
- NEVER copy another creator's title or caption, and NEVER drift into a different game/show/domain.
- Treat YouTube/Instagram trends as ideas only; every proposed topic must fit `{dom or prof.get('niche')}` cleanly.
- Do NOT repeat any of these past or queued topics: {done}.
Return ONLY JSON: {{"themes": ["3-6 short themes that perform"], "hooks": ["3-5 hook styles that perform"],
 "short_topics": ["8 topics for 45-90 second Shorts, each under 12 words"], "long_topics": ["3 deeper topics for 6 minute videos, each under 15 words"]}}"""
    d = llm.generate_json(prompt, validate=lambda x: x["short_topics"] and x["long_topics"])
    a, b = _append(ss, d["short_topics"][:10]), _append(sl, d["long_topics"][:4])
    print(
        f"[viral] {key}: themes {d.get('themes')}; hooks {d.get('hooks')}; +{a} short, +{b} long topics "
        f"({len(yt)} YouTube Shorts, {len(ig)} Instagram posts, {len(ideas)} pasted ideas read)"
    )
    return dict(
        date=dt.date.today().isoformat(),
        themes=d.get("themes", []),
        hooks=d.get("hooks", []),
        youtube_read=len(yt),
        instagram_read=len(ig),
        added_short=a,
        added_long=b,
    )


def run():
    try:
        cache = json.loads(CACHE.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        cache = {}
    ideas = pasted_ideas()
    active = niche.active_from_env()
    targets = [active]
    if getattr(config, "CONTENT_MODE", "auto") == "ramayana" and not (
        os.getenv("BRIEF_NICHE") or os.getenv("BRIEF_DOMAIN") or os.getenv("BRIEF_MAIN") or os.getenv("FOCUS")
    ):
        targets = [niche.get_preset(n) for n in focus.enabled()]

    for prof in targets:
        key = prof.get("scope_key") or prof["key"]
        if _fresh(cache, key):
            print(f"[viral] {key}: researched recently - skipping")
            continue
        try:
            res = research_profile(prof, ideas)
        except Exception as e:  # noqa: BLE001
            print(f"[viral] {key}: skipped ({str(e)[:160]})")
            continue
        if res:
            cache[key] = res
    CACHE.write_text(json.dumps(cache, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    try:
        run()
    except Exception as exc:  # noqa: BLE001
        print(f"[viral] failed ({str(exc)[:160]})")

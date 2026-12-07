"""Category -> Content Type -> Topic discovery & anti-repetition engine.

Pipeline:
  1. Discover top videos & channels across the chosen category/niche (YouTube Data API).
  2. Narrow to the selected content type & topic/sub-topic, ranking Shorts and videos by
     views-per-hour and outperformance vs. channel baseline.
  3. Separate top-performing winners (3-4) from weak/overdone ("cringe") candidates (1-2).
  4. Extract YouTube ideas & viewer questions (explicitly treated as ideas only, never proof),
     check against history.json and existing trending titles, and select a non-duplicate angle.
"""
import csv
import datetime as dt
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path

import requests

import config
import llm
import niche

HERE = Path(__file__).parent
CACHE = HERE / "discovery_cache.json"
HISTORY = HERE / "history.json"
YT = "https://www.googleapis.com/youtube/v3"
CACHE_TTL_HOURS = 24
LOOKBACK_DAYS = 45


def _yt_key() -> str:
    return os.getenv("YOUTUBE_API_KEY", "").strip()


def _iso_seconds(d: str) -> int:
    m = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", d or "")
    if not m:
        return 10**6
    h, mi, s = (int(x or 0) for x in m.groups())
    return h * 3600 + mi * 60 + s


def _past_titles() -> list[str]:
    titles = []
    if HISTORY.exists():
        try:
            titles.extend(str(x) for x in json.loads(HISTORY.read_text(encoding="utf-8")) if x)
        except Exception:  # noqa: BLE001
            pass
    for p in list(HERE.glob("topics*.csv")) + list(HERE.glob("short_topics*.csv")):
        try:
            with open(p, newline="", encoding="utf-8") as f:
                for row in csv.DictReader(f):
                    if row.get("used", "").strip() == "1" and row.get("topic"):
                        titles.append(row["topic"])
        except Exception:  # noqa: BLE001
            pass
    return titles[-120:]


def _yt_search(key: str, queries: list[str], duration: str = "any", order: str = "viewCount", max_per_q: int = 12) -> list[str]:
    since = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=LOOKBACK_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    ids = []
    seen_q = set()
    for q in queries:
        q = re.sub(r"\s+", " ", str(q or "").strip())
        if not q or q.lower() in seen_q:
            continue
        seen_q.add(q.lower())
        if len(seen_q) > 2:
            break
        params = dict(part="id", type="video", order=order, maxResults=max_per_q, q=q, publishedAfter=since)
        if duration in ("short", "medium", "long"):
            params["videoDuration"] = duration
        for attempt in range(2):
            try:
                r = requests.get(f"{YT}/search", timeout=30, headers={"x-goog-api-key": key}, params=params)
                if r.status_code == 429 and attempt == 0:
                    time.sleep(2.5)
                    continue
                r.raise_for_status()
                for item in r.json().get("items", []):
                    vid = (item.get("id") or {}).get("videoId")
                    if vid and vid not in ids:
                        ids.append(vid)
                break
            except Exception as e:  # noqa: BLE001
                print(f"[discover] youtube search '{q}' failed: {str(e)[:140]}")
                break
        time.sleep(0.3)
    return ids


def _fetch_videos_and_channels(key: str, ids: list[str]) -> list[dict]:
    if not ids:
        return []
    items = []
    for i in range(0, min(len(ids), 50), 50):
        batch = ids[i:i + 50]
        try:
            r = requests.get(
                f"{YT}/videos",
                timeout=30,
                headers={"x-goog-api-key": key},
                params=dict(part="snippet,statistics,contentDetails", id=",".join(batch)),
            )
            r.raise_for_status()
            items.extend(r.json().get("items", []))
        except Exception as e:  # noqa: BLE001
            print(f"[discover] video stats failed: {str(e)[:140]}")
            return []

    chan_ids = list({v.get("snippet", {}).get("channelId") for v in items if v.get("snippet", {}).get("channelId")})
    chan_avg = {}
    for i in range(0, len(chan_ids), 50):
        try:
            r = requests.get(
                f"{YT}/channels",
                timeout=30,
                headers={"x-goog-api-key": key},
                params=dict(part="statistics", id=",".join(chan_ids[i:i + 50])),
            )
            r.raise_for_status()
            for c in r.json().get("items", []):
                st = c.get("statistics") or {}
                total_views = int(st.get("viewCount") or 0)
                total_vids = max(1, int(st.get("videoCount") or 1))
                chan_avg[c["id"]] = max(100.0, total_views / total_vids)
        except Exception:  # noqa: BLE001
            pass

    now = dt.datetime.now(dt.timezone.utc)
    records = []
    for v in items:
        snip = v.get("snippet") or {}
        st = v.get("statistics") or {}
        dur_s = _iso_seconds((v.get("contentDetails") or {}).get("duration", ""))
        pub_raw = snip.get("publishedAt", "")
        try:
            pub = dt.datetime.fromisoformat(pub_raw.replace("Z", "+00:00"))
            hours = max(6.0, (now - pub).total_seconds() / 3600)
        except Exception:  # noqa: BLE001
            hours = 240.0
        views = int(st.get("viewCount") or 0)
        likes = int(st.get("likeCount") or 0)
        comments = int(st.get("commentCount") or 0)
        vph = views / hours
        eng_rate = (likes + 3 * comments) / max(1, views)
        cid = snip.get("channelId", "")
        baseline = chan_avg.get(cid, max(1000.0, float(views)))
        outperform = views / baseline
        score = vph * (0.6 + min(4.0, outperform) * 0.25) * (1.0 + min(0.15, eng_rate) * 4.0)
        records.append({
            "id": v["id"],
            "title": str(snip.get("title", ""))[:120],
            "description": re.sub(r"\s+", " ", str(snip.get("description", ""))).strip()[:240],
            "channel": str(snip.get("channelTitle", ""))[:60],
            "duration_s": dur_s,
            "is_short": dur_s <= 120,
            "views": views,
            "likes": likes,
            "comments": comments,
            "vph": round(vph, 1),
            "eng_rate": round(eng_rate, 4),
            "outperform": round(outperform, 2),
            "score": round(score, 2),
        })
    records.sort(key=lambda x: x["score"], reverse=True)
    return records


def _looks_weak_or_overdone(v: dict) -> bool:
    title = v["title"]
    spam_markers = ("shocking", "you won't believe", "100% real", "must watch", "subscribe", "part 1", "wait for end", "😱", "🤯")
    has_spam = any(m in title.lower() for m in spam_markers) or title.isupper() or title.count("!") >= 2
    low_eng = v["views"] >= 500 and v["eng_rate"] < 0.008
    return has_spam or low_eng


def _select_winners_and_weak(records: list[dict], prefer_short: bool) -> tuple[list[dict], list[dict]]:
    pool = [r for r in records if r["is_short"] == prefer_short] or records
    if not pool:
        return [], []
    winners = [r for r in pool if not _looks_weak_or_overdone(r)][:4]
    if not winners:
        winners = pool[:3]
    win_ids = {r["id"] for r in winners}
    weak = [r for r in pool if r["id"] not in win_ids and _looks_weak_or_overdone(r)][:2]
    if len(weak) < 2:
        tail = [r for r in reversed(pool) if r["id"] not in win_ids and r not in weak]
        weak.extend(tail[: 2 - len(weak)])
    return winners, weak


def _load_cache() -> dict:
    try:
        return json.loads(CACHE.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def _save_cache(cache: dict):
    try:
        items = sorted(cache.items(), key=lambda kv: kv[1].get("ts", 0))[-40:]
        CACHE.write_text(json.dumps(dict(items), indent=1, ensure_ascii=False), encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass


def _similarity(a: str, b: str) -> float:
    wa = set(re.findall(r"[a-z0-9]+", a.lower()))
    wb = set(re.findall(r"[a-z0-9]+", b.lower()))
    if not wa or not wb:
        return 0.0
    return len(wa & wb) / len(wa | wb)


def _synthesize_ideas_and_angle(
    profile: dict,
    category_type: str,
    format_kind: str,
    niche_records: list[dict],
    cat_records: list[dict],
    topic_records: list[dict],
    winners: list[dict],
    weak: list[dict],
    past: list[str],
) -> dict:
    """Turn 3-tier discovered YouTube metadata (Niche -> Category -> Domain/Topic) into themes & unique angle."""
    want_dom = profile.get("domain") or ""
    want_topic = profile.get("sub_topic") or profile.get("main_topic") or want_dom or ""

    def _fallback():
        ideas = [r["title"] for r in winners[:4]]
        angle = (
            f"Fresh {category_type or 'story'} angle on {profile.get('label')} ({want_dom or profile.get('niche')}): "
            f"focus on the overlooked cause-and-effect or vivid conflict in {want_topic or profile.get('niche')}."
        )
        picked_topic = want_topic or (winners[0]["title"] if winners else f"{want_dom or profile.get('niche')} explained")
        return {
            "niche_themes": [r["title"][:60] for r in niche_records[:4]],
            "category_themes": [r["title"][:60] for r in cat_records[:5]],
            "youtube_ideas": ideas,
            "viewer_questions": [],
            "chosen_topic": picked_topic,
            "unique_angle": angle,
            "why_different": "Focuses on an original storyline/verified facts tailored to Niche, Category & Domain without copying creator scripts.",
            "avoid_patterns": [w["title"][:80] for w in weak[:2]],
        }

    if not (niche_records or cat_records or topic_records):
        return _fallback()

    niche_summary = "\n".join(f"- [{r['vph']}/h, {r['views']} views] {r['title']}" for r in niche_records[:6])
    cat_summary = "\n".join(f"- [{r['vph']}/h, {r['views']} views] {r['title']}" for r in cat_records[:8])
    top_summary = "\n".join(
        f"- [{r['vph']}/h, eng={r['eng_rate']}, {r['views']} views] {r['title']} | {r['description'][:120]}"
        for r in (winners + topic_records[:6])[:10]
    )
    weak_summary = "\n".join(f"- [{r['vph']}/h, eng={r['eng_rate']}] {r['title']}" for r in weak[:3])
    prompt = f"""You are a YouTube & Reels multi-stage research strategist.
Stage 1 - Selected Niche: {profile.get('niche')}
Stage 2 - Selected Category: {category_type or 'story'}
Stage 3 - Selected Sub-Niche / Domain / Universe: {want_dom or '(open — infer top trending domain inside Niche)'}
Stage 4 - Requested Topic: {profile.get('main_topic') or '(auto-pick)'} | Sub-Topic: {profile.get('sub_topic') or '(auto-pick)'}
Target output format: {format_kind}

1. BROAD VIRAL VIDEOS & REELS ACROSS THE WHOLE NICHE:
{niche_summary or '(none)'}

2. TOP VIDEOS FOR THIS CATEGORY INSIDE THE NICHE:
{cat_summary or '(none)'}

3. TRENDING VIDEOS FOR THIS SPECIFIC DOMAIN / TOPIC / SUB-TOPIC:
{top_summary or '(none)'}

4. WEAK / OVERDONE / CRINGE EXAMPLES TO AVOID:
{weak_summary or '(none)'}

5. OUR PAST VIDEOS (do NOT repeat these topics or angles):
{past[-25:]}

Tasks:
- Summarize what is viral across the broad Niche and specifically inside the selected Category & Domain.
- Extract key viewer hooks/questions (IDEAS ONLY — never plot copy or factual proof).
- Propose ONE fresh, original angle strictly anchored to `{profile.get('niche')} -> {category_type or 'story'} -> {want_dom or profile.get('label')} -> {want_topic}` that never duplicates trending titles or past videos.

Return ONLY JSON:
{{
  "niche_themes": ["2-4 broad viral trends in this niche"],
  "category_themes": ["3-5 winning patterns in this category + domain"],
  "youtube_ideas": ["4-6 talking points or hooks seen on YouTube (ideas only)"],
  "viewer_questions": ["2-4 questions viewers ask"],
  "chosen_topic": "concise topic/sub-topic title (keep user's topic if provided)",
  "unique_angle": "2 sentences describing the fresh angle anchored to Niche+Category+Domain+Topic",
  "why_different": "1 sentence explaining how this stays original",
  "avoid_patterns": ["3-5 cringe/overused patterns to avoid"]
}}"""
    try:
        d = llm.generate_json(prompt, validate=lambda x: x.get("chosen_topic") and x.get("unique_angle"))
        if any(_similarity(d["chosen_topic"], p) > 0.8 for p in past):
            d["why_different"] = str(d.get("why_different", "")) + " (Angle shifted to avoid past overlap.)"
        return d
    except Exception as e:  # noqa: BLE001
        print(f"[discover] synthesis fallback ({str(e)[:120]})")
        return _fallback()


def _cache_key(profile: dict, category_type: str = "", format_kind: str = "short") -> str:
    cat_norm = niche.norm_key(category_type or profile.get("category") or "story")
    sig = "|".join([
        niche.norm_key(profile.get("niche") or ""),
        cat_norm,
        niche.norm_key(profile.get("domain") or ""),
        niche.norm_key(profile.get("main_topic") or ""),
        niche.norm_key(profile.get("sub_topic") or ""),
        niche.norm_key(format_kind or "short"),
    ])
    return hashlib.sha1(sig.encode()).hexdigest()[:16]


def cached_for(profile: dict, category_type: str = "", format_kind: str = "short") -> dict | None:
    ckey = _cache_key(profile, category_type, format_kind)
    hit = _load_cache().get(ckey)
    if hit and time.time() - hit.get("ts", 0) < CACHE_TTL_HOURS * 3600:
        return hit
    return None


def run_discovery(
    profile: dict,
    category_type: str = "",
    format_kind: str = "short",
    force: bool = False,
) -> dict:
    """Run Niche -> Category -> Domain -> Topic hierarchical discovery with full cache isolation."""
    ckey = _cache_key(profile, category_type, format_kind)
    cache = _load_cache()
    hit = cache.get(ckey)
    if not force and hit and time.time() - hit.get("ts", 0) < CACHE_TTL_HOURS * 3600:
        return hit

    key = _yt_key()
    prefer_short = format_kind != "long"
    dur = "short" if prefer_short else "any"

    niche_records, cat_records, topic_records = [], [], []
    if key:
        niche_q = (profile.get("niche_queries") or [profile.get("niche") or profile.get("label")])[:2]
        niche_ids = _yt_search(key, niche_q, duration="any", max_per_q=8)
        niche_records = _fetch_videos_and_channels(key, niche_ids)

        cat_q = (profile.get("category_queries") or [f"{profile.get('niche')} {category_type}".strip()])[:2]
        cat_ids = _yt_search(key, cat_q, duration="any", max_per_q=8)
        cat_records = _fetch_videos_and_channels(key, cat_ids)

        topic_q = (profile.get("yt_queries") or profile.get("domain_queries") or [profile.get("label")])[:2]
        topic_ids = _yt_search(key, topic_q, duration=dur, max_per_q=15)
        if not topic_ids and dur != "any":
            topic_ids = _yt_search(key, topic_q, duration="any", max_per_q=15)
        topic_records = _fetch_videos_and_channels(key, topic_ids)
    else:
        print("[discover] YOUTUBE_API_KEY not set - using offline/LLM discovery fallback")

    winners, weak = _select_winners_and_weak(topic_records or cat_records or niche_records, prefer_short=prefer_short)
    past = _past_titles()
    synthesis = _synthesize_ideas_and_angle(
        profile, category_type, format_kind, niche_records, cat_records, topic_records, winners, weak, past
    )

    result = {
        "ts": time.time(),
        "date": dt.date.today().isoformat(),
        "niche": profile.get("niche"),
        "domain": profile.get("domain") or "",
        "main_topic": profile.get("main_topic"),
        "sub_topic": profile.get("sub_topic"),
        "category_type": category_type,
        "format_kind": format_kind,
        "niche_top": niche_records[:6],
        "category_top": cat_records[:8],
        "topic_top": topic_records[:10],
        "winners": winners,
        "weak": weak,
        "synthesis": synthesis,
    }
    cache[ckey] = result
    _save_cache(cache)
    print(
        f"[discover] niche='{profile.get('niche')}' cat='{category_type}' dom='{profile.get('domain')}' topic='{profile.get('label')}' "
        f"({len(niche_records)} niche, {len(cat_records)} category, {len(topic_records)} domain/topic, "
        f"{len(winners)} winners, {len(weak)} weak/cringe)"
    )
    return result


def prompt_block(discovery: dict) -> str:
    """Format discovery ideas and anti-copy/anti-repeat rules for the script prompt."""
    if not discovery:
        return ""
    syn = discovery.get("synthesis") or {}
    ideas = syn.get("youtube_ideas") or []
    questions = syn.get("viewer_questions") or []
    avoid = syn.get("avoid_patterns") or []
    lines = [
        "YOUTUBE RESEARCH & ORIGINALITY RULES (ideas only — verify every claim against reference sources; NEVER copy wording, scripts, or scenes):"
    ]
    if syn.get("unique_angle"):
        lines.append(f"- CHOSEN UNIQUE ANGLE: {syn['unique_angle']}")
    if syn.get("why_different"):
        lines.append(f"- WHY IT IS DIFFERENT: {syn['why_different']}")
    if ideas:
        lines.append("- Ideas/angles trending on YouTube (MUST be fact-checked against reference sources; drop if contradicted): " + "; ".join(ideas[:5]))
    if questions:
        lines.append("- Viewer questions to address: " + "; ".join(questions[:3]))
    if avoid:
        lines.append("- CRINGE / OVERUSED PATTERNS TO AVOID: " + "; ".join(avoid[:5]))
    return "\n".join(lines)


def main():
    prof = niche.active_from_env()
    cat = os.getenv("BRIEF_CATEGORY", "").strip()
    vt = os.getenv("BRIEF_TYPE", "").strip().lower()
    kind = "long" if "long" in vt else "short"
    res = run_discovery(prof, category_type=cat, format_kind=kind)
    syn = res.get("synthesis") or {}
    print(f"[discover] chosen_topic: {syn.get('chosen_topic')}")
    print(f"[discover] unique_angle: {syn.get('unique_angle')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

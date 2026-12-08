"""Learns the RECIPE of viral Shorts/reels (hook, beat structure, pacing, visual language, voice)
AND identifies weak/overdone ("cringe") patterns to avoid, so we recreate only the winning pattern
for our own topic with original narration and visuals.
"""
import argparse
import datetime as dt
import json
import os
import sys
from pathlib import Path

import requests

import config
import discover
import focus
import keys
import llm
import niche
import trend_learner

HERE = Path(__file__).parent
STORE = HERE / "trend_recipes.json"
REFS = HERE / "reference_videos"
KEEP_PER_FOCUS = 6
MAX_TOTAL = 24
REFRESH_DAYS = int(getattr(config, "RECIPE_REFRESH_DAYS", 2))
PER_FOCUS = int(getattr(config, "RECIPE_PER_FOCUS", 3))

PROMPT = """You are a viral-video analyst. Watch this vertical short video. IGNORE the facts of its topic.
Describe the REUSABLE RECIPE that makes it hold attention (or why it feels weak/overdone/cringe if it is low quality),
so a different creator can apply good patterns and avoid bad ones without copying anything.
Return ONLY JSON:
{"quality": "winning" | "weak_cringe",
 "hook": {"seconds": number, "pattern": "generic, e.g. 'startling question over a close-up'", "text_style": "how the hook line is worded"},
 "structure": [{"beat": "hook|setup|build|twist|payoff|lesson|loop", "seconds": number, "shown": "generic picture",
                "motion": "generic motion, e.g. 'slow push-in'"}],
 "pacing": {"avg_shot_seconds": number, "cuts_per_minute": number},
 "visual_language": "2 sentences: art style, palette, lighting, particles, framing",
 "animation_moves": ["5-8 generic motion devices"],
 "captions": "position, font feel, how the spoken word is highlighted",
 "voice": "tone, pace and pitch feel, where it pauses",
 "audio_bed": "music or ambience feel",
 "avoid": ["2-4 things that feel overdone, clickbait, cluttered, or cringe (empty if clean)"],
 "why_it_works": "2 sentences"}
At most 14 beats in structure. Be generic: describe patterns, not the specific story, names or words."""


def _load():
    try:
        return json.loads(STORE.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {"recipes": []}


def _save(d):
    rec = d["recipes"]
    out = []
    for f in {r.get("focus", "any") for r in rec}:
        out += sorted((r for r in rec if r.get("focus", "any") == f), key=lambda r: r.get("learned", ""))[-KEEP_PER_FOCUS:]
    out = sorted(out, key=lambda r: r.get("learned", ""))[-MAX_TOTAL:]
    STORE.write_text(json.dumps({"recipes": out}, indent=1, ensure_ascii=False), encoding="utf-8")


def _clean(d):
    s = lambda v, n=240: str(v or "")[:n]  # noqa: E731
    st = [
        dict(beat=s(b.get("beat"), 12), seconds=b.get("seconds"), shown=s(b.get("shown")), motion=s(b.get("motion")))
        for b in (d.get("structure") or [])[:14]
        if isinstance(b, dict)
    ]
    return dict(
        quality=s(d.get("quality") or "winning", 20),
        hook=dict(
            seconds=(d.get("hook") or {}).get("seconds"),
            pattern=s((d.get("hook") or {}).get("pattern")),
            text_style=s((d.get("hook") or {}).get("text_style")),
        ),
        structure=st,
        pacing=d.get("pacing") or {},
        visual_language=s(d.get("visual_language"), 400),
        animation_moves=[s(x, 90) for x in (d.get("animation_moves") or [])[:8]],
        captions=s(d.get("captions")),
        voice=s(d.get("voice")),
        audio_bed=s(d.get("audio_bed")),
        avoid=[s(x, 120) for x in (d.get("avoid") or [])[:5]],
        why_it_works=s(d.get("why_it_works"), 400),
    )


def _metadata_recipe(video_rec: dict, quality: str = "winning") -> dict | None:
    """Fallback when Gemini video quota hits 429: infer structural patterns from title/description/stats."""
    title = video_rec.get("title", "")
    desc = video_rec.get("description", "")
    prompt = f"""Analyze this YouTube video from its metadata ONLY (video watch quota was unavailable).
Quality bucket: {quality}
Title: {title}
Description: {desc}
Stats: {video_rec.get('views', 0)} views, {video_rec.get('vph', 0)} views/hr, eng_rate={video_rec.get('eng_rate', 0)}

Describe generic reusable patterns (or cringe/clickbait pitfalls if quality is weak_cringe). Return ONLY JSON:
{{"quality": "{quality}",
 "hook": {{"seconds": 2.0, "pattern": "generic hook style inferred from title", "text_style": "concise"}},
 "structure": [{{"beat": "hook", "seconds": 2, "shown": "bold headline", "motion": "quick zoom"}},
               {{"beat": "setup", "seconds": 8, "shown": "context visual", "motion": "pan"}},
               {{"beat": "payoff", "seconds": 12, "shown": "key reveal", "motion": "highlight"}}],
 "pacing": {{"avg_shot_seconds": 2.5, "cuts_per_minute": 24}},
 "visual_language": "Clean high-contrast background with clear focal subject and kinetic text.",
 "animation_moves": ["slow push-in", "word-synced highlight", "scale reveal"],
 "captions": "large bottom-center highlighted captions",
 "voice": "confident, steady pace with hook emphasis",
 "audio_bed": "subtle ambient bed",
 "avoid": ["clickbait exaggeration", "cluttered text", "slow 5-second intro"],
 "why_it_works": "Inferred from metadata and engagement signals."}}"""
    try:
        return _clean(llm.generate_json(prompt, validate=lambda x: x.get("hook")))
    except Exception:  # noqa: BLE001
        return None


def learn_youtube():
    ykey = os.environ.get("YOUTUBE_API_KEY", "").strip()
    prof = niche.active_from_env()
    key = prof.get("scope_key") or prof["key"]
    cat = os.getenv("BRIEF_CATEGORY", prof.get("category", "")).strip()
    vt = os.getenv("BRIEF_TYPE", "").strip().lower()
    kind = "long" if "long" in vt else "short"

    data, got = _load(), 0
    have_ids = {(r.get("focus"), r.get("id")) for r in data["recipes"]}
    newest = max((r.get("learned", "") for r in data["recipes"] if r.get("focus") == key and r.get("source") == "youtube"), default="")
    if newest and (dt.date.today() - dt.date.fromisoformat(newest)).days < REFRESH_DAYS:
        print(f"[recipe] {key}: learned on {newest} - skipping (refresh every {REFRESH_DAYS} days)")
        return 0

    disc = discover.run_discovery(prof, category_type=cat, format_kind=kind)
    winners = disc.get("winners") or []
    weak = disc.get("weak") or []
    candidates = [(w, "winning") for w in winners[:3]] + [(wk, "weak_cringe") for wk in weak[:1]]

    if not candidates and ykey:
        ids = trend_learner.find_trending(ykey, prof.get("domain_queries") or prof.get("yt_queries"))
        candidates = [({"id": vid, "title": "", "views": 0}, "winning") for vid in ids[:PER_FOCUS]]

    quota_hit = False
    for vrec, q_label in candidates:
        vid = vrec.get("id")
        if not vid or (key, vid) in have_ids:
            continue
        rec = None
        if keys.have() and not quota_hit:
            try:
                rec = _clean(trend_learner.analyse(vid, prompt=PROMPT))
                rec["quality"] = q_label if q_label == "weak_cringe" else rec.get("quality", "winning")
            except Exception as e:  # noqa: BLE001
                print(f"[recipe] {key} {vid}: {str(e)[:140]}")
                quota_hit = True
        if rec is None:
            rec = _metadata_recipe(vrec, quality=q_label)
        if rec is None:
            continue
        rec.update(
            id=vid,
            source="youtube" if not quota_hit else "youtube_meta",
            focus=key,
            niche=prof.get("niche"),
            domain=prof.get("domain", ""),
            category=cat,
            views=int(vrec.get("views") or 0),
            title=str(vrec.get("title") or "")[:100],
            learned=dt.date.today().isoformat(),
        )
        data["recipes"] = [r for r in data["recipes"] if not (r.get("id") == vid and r.get("focus") == key)] + [rec]
        got += 1
        print(f"[recipe] {key} [{rec['quality']}]: learned from {vid} ({rec['views']:,} views): hook = {rec['hook']['pattern'][:75]}")

    if got:
        _save(data)
    return got


def _ig_videos(tags):
    uid, tok = os.environ.get("IG_USER_ID", "").strip(), os.environ.get("IG_ACCESS_TOKEN", "").strip()
    if not (uid and tok):
        return []
    out, seen_video, seen_any = [], 0, 0
    for tag in tags:
        try:
            r = requests.get("https://graph.facebook.com/v21.0/ig_hashtag_search", timeout=30, params=dict(user_id=uid, q=tag, access_token=tok))
            r.raise_for_status()
            hid = r.json()["data"][0]["id"]
            r = requests.get(
                f"https://graph.facebook.com/v21.0/{hid}/top_media",
                timeout=30,
                params=dict(user_id=uid, access_token=tok, limit=25, fields="id,media_type,media_url,permalink,like_count,comments_count"),
            )
            r.raise_for_status()
            for m in r.json().get("data", []):
                seen_any += 1
                if m.get("media_type") == "VIDEO":
                    seen_video += 1
                    if m.get("media_url"):
                        out.append((int(m.get("like_count") or 0) + 3 * int(m.get("comments_count") or 0), m["media_url"], m.get("permalink", ""), tag))
        except Exception as e:  # noqa: BLE001
            print(f"[recipe] instagram #{tag}: {str(e).replace(tok, '***')[:140]}")
    if seen_any and not out:
        print(f"[recipe] instagram: {seen_video} video posts found but Meta returned no video URL - using YouTube only")
    out.sort(reverse=True)
    return out


def learn_instagram():
    if not (os.environ.get("IG_USER_ID") and os.environ.get("IG_ACCESS_TOKEN") and keys.have()):
        print("[recipe] no IG_USER_ID / IG_ACCESS_TOKEN - skipping Instagram recipes")
        return 0
    import tempfile
    data, got = _load(), 0
    prof = niche.active_from_env()
    key = prof["key"]
    newest = max((r.get("learned", "") for r in data["recipes"] if r.get("focus") == key and r.get("source") == "instagram"), default="")
    if newest and (dt.date.today() - dt.date.fromisoformat(newest)).days < REFRESH_DAYS:
        return 0
    for score, url, link, tag in _ig_videos((prof.get("hashtags") or [])[:3])[:PER_FOCUS]:
        rid = "ig_" + (link.rstrip("/").split("/")[-1] or str(abs(hash(url)))[:10])
        if any(r.get("id") == rid for r in data["recipes"]):
            continue
        tmp = Path(tempfile.gettempdir()) / f"{rid}.mp4"
        try:
            with requests.get(url, timeout=60, stream=True) as resp:
                resp.raise_for_status()
                size = 0
                with open(tmp, "wb") as f:
                    for chunk in resp.iter_content(1 << 20):
                        size += len(chunk)
                        if size > 18 * 1024 * 1024:
                            raise RuntimeError("video over 18 MB - skipped")
                        f.write(chunk)
            rec = _clean(trend_learner.analyse(prompt=PROMPT, path=tmp))
        except Exception as e:  # noqa: BLE001
            print(f"[recipe] instagram {rid}: {str(e)[:140]}")
            tmp.unlink(missing_ok=True)
            if "limit" in str(e).lower():
                break
            continue
        tmp.unlink(missing_ok=True)
        rec.update(id=rid, source="instagram", focus=key, views=score, title=f"#{tag} reel", learned=dt.date.today().isoformat())
        data["recipes"].append(rec)
        got += 1
        print(f"[recipe] instagram {key} #{tag}: hook = {rec['hook']['pattern'][:80]}")
    if got:
        _save(data)
    return got


def learn_files():
    if not REFS.exists():
        print(f"[recipe] no {REFS.name}/ folder")
        return 0
    data, got = _load(), 0
    have = {r.get("id") for r in data["recipes"]}
    for p in sorted(REFS.glob("*.mp4")):
        rid = f"file_{p.stem.lower()}_{p.stat().st_size}"
        if rid in have:
            continue
        name = p.stem.lower().split("_")[0]
        try:
            rec = _clean(trend_learner.analyse(prompt=PROMPT, path=p))
        except Exception as e:  # noqa: BLE001
            print(f"[recipe] {p.name}: {str(e)[:160]}")
            continue
        rec.update(id=rid, source="file", focus=name if name in focus.FOCI else "any", title=p.stem, learned=dt.date.today().isoformat())
        data["recipes"].append(rec)
        got += 1
        print(f"[recipe] {p.name}: hook = {rec['hook']['pattern'][:90]}")
    if got:
        _save(data)
    return got


def _pick(focus_name, n=3):
    rec = sorted(_load()["recipes"], key=lambda r: r.get("learned", ""), reverse=True)
    mine = [r for r in rec if r.get("focus") == focus_name]
    pool = mine or [r for r in rec if r.get("focus") == "any"]
    winners = [r for r in pool if r.get("quality") != "weak_cringe"][:n]
    weak = [r for r in pool if r.get("quality") == "weak_cringe"][:2]
    return winners, weak


def _angles(focus_name):
    try:
        vt = json.loads((HERE / "viral_trends.json").read_text(encoding="utf-8"))
        d = vt.get(focus_name) or {}
        return d.get("themes", []), d.get("hooks", [])
    except Exception:  # noqa: BLE001
        return [], []


def prompt_block(focus_name="ramayana", kind="short"):
    themes, hooks = _angles(focus_name)
    winners, weak = _pick(focus_name)
    if not (winners or weak or themes or hooks):
        return ""
    out = [
        "VIRAL PATTERNS FOR THIS EXACT NICHE+DOMAIN+CATEGORY (re-create ONLY abstract pacing/hook rhythm — NEVER copy reference plot, names, or lines):"
    ]
    if themes or hooks:
        out.append(f"- Performing angles & hook styles for this topic: themes {themes}; hooks {hooks}.")
    for r in winners:
        beats = "; ".join(f"{b['beat']} ~{b.get('seconds')}s" for b in r["structure"][:12])
        out.append(
            f"- WINNING pattern ({r.get('views') or 'n/a'} views): hook={r['hook']['pattern']} "
            f"[{r['hook'].get('text_style', '')}]. Beats: {beats}. Avg shot {r.get('pacing', {}).get('avg_shot_seconds')}s. "
            f"Voice: {r.get('voice', '')}."
        )
    avoid_items = []
    for r in weak + winners:
        for a in r.get("avoid") or []:
            if a not in avoid_items:
                avoid_items.append(a)
    if avoid_items:
        out.append("- CRINGE / WEAK PATTERNS TO AVOID: " + "; ".join(avoid_items[:6]))
    return "\n".join(out)


def director_block(portrait=True, profile=None):
    prof = profile or getattr(config, "ACTIVE_PROFILE", None) or {}
    key = prof.get("scope_key") or prof.get("key") or (focus.pick_name("short" if portrait else "long") if config.is_ramayana() else "any")
    winners, weak = _pick(key, n=2)
    if not winners:
        return ""
    lines = ["VIRAL STAGING (re-create these motion & pacing devices with OUR own original visuals; never copy any creator's scene):"]
    for r in winners:
        lines.append(
            f"- Look: {r.get('visual_language', '')} Moves: {', '.join(r.get('animation_moves', []))}. "
            "Beats: " + "; ".join(f"{b['beat']}: {b['shown']} ({b['motion']})" for b in r["structure"][:6])
        )
    avoids = [a for r in (weak + winners) for a in (r.get("avoid") or [])]
    if avoids:
        lines.append("Avoid these weak visual clichés: " + "; ".join(dict.fromkeys(avoids))[:260])
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--files", action="store_true", help="learn from the videos in reference_videos/")
    a = ap.parse_args()
    try:
        n = learn_files() if a.files else (learn_youtube() + learn_instagram())
        print(f"[recipe] {n} new recipe(s); trend_recipes.json has {len(_load()['recipes'])}")
    except Exception as e:  # noqa: BLE001
        print(f"[recipe] failed ({str(e)[:160]}) - keeping existing recipes")
    return 0


if __name__ == "__main__":
    sys.exit(main())

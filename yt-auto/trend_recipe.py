"""Learns the RECIPE of viral Shorts/reels (hook, beat structure, pacing, visual language, voice) so we can re-create the *pattern* for our own topic.

Sources (use either or both):
  1. YouTube: the fastest-growing recent Shorts for each content focus (needs YOUTUBE_API_KEY). Gemini watches them by URL.
  2. Reference videos you saved yourself (e.g. Instagram reels that perform well): put them in reference_videos/ (under 18 MB each, name the file
     angad_something.mp4 to tag the subject) and run once on your computer:   python trend_recipe.py --files
     Only the resulting trend_recipes.json is committed; keep the videos out of the repo (they are in .gitignore). Instagram's API gives no
     video, so this is the only way to learn from a reel's visuals.
We store a generic recipe, never frames, audio, scripts or exact scenes of the source. The recipe is then given to (a) the script writer
(hook pattern, beat structure, pacing) and (b) the storyboard director (staging rhythm and motion devices), which apply it to OUR topic,
our own characters and our own words.
Never breaks the daily run.
"""
import argparse
import datetime as dt
import json
import os
import sys
from pathlib import Path

import requests

import config
import focus
import keys
import trend_learner

HERE = Path(__file__).parent
STORE = HERE / "trend_recipes.json"
REFS = HERE / "reference_videos"
KEEP_PER_FOCUS = 6
MAX_TOTAL = 20
REFRESH_DAYS = int(getattr(config, "RECIPE_REFRESH_DAYS", 2))
PER_FOCUS = int(getattr(config, "RECIPE_PER_FOCUS", 2))     # trending videos analysed per subject per refresh

PROMPT = """You are a viral-video analyst. Watch this vertical short video (a short story or explainer). IGNORE the facts of its topic. Describe the
REUSABLE RECIPE that makes it hold attention, so a different creator can apply the same pattern to a different topic without copying anything.
Return ONLY JSON:
{"hook": {"seconds": number, "pattern": "generic, e.g. 'startling question over a close-up of the main character'", "text_style": "how the hook line is worded"},
 "structure": [{"beat": "hook|setup|build|twist|payoff|lesson|loop", "seconds": number, "shown": "generic picture, e.g. 'main character centred with a glowing halo'",
                "motion": "generic motion, e.g. 'slow push-in while stars drift'"}],
 "pacing": {"avg_shot_seconds": number, "cuts_per_minute": number},
 "visual_language": "2 sentences: art style, palette, lighting, particles, framing",
 "animation_moves": ["5-8 generic motion devices, e.g. 'character rises from below', 'objects sway on hanging chains'"],
 "captions": "position, font feel, how the spoken word is highlighted",
 "voice": "tone, pace and pitch feel, where it pauses",
 "audio_bed": "music or ambience feel",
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
    """Keep only the expected fields, trimmed."""
    s = lambda v, n=240: str(v or "")[:n]  # noqa: E731
    st = [dict(beat=s(b.get("beat"), 12), seconds=b.get("seconds"), shown=s(b.get("shown")), motion=s(b.get("motion")))
          for b in (d.get("structure") or [])[:14] if isinstance(b, dict)]
    return dict(hook=dict(seconds=(d.get("hook") or {}).get("seconds"), pattern=s((d.get("hook") or {}).get("pattern")),
                          text_style=s((d.get("hook") or {}).get("text_style"))),
                structure=st, pacing=d.get("pacing") or {}, visual_language=s(d.get("visual_language"), 400),
                animation_moves=[s(x, 90) for x in (d.get("animation_moves") or [])[:8]], captions=s(d.get("captions")),
                voice=s(d.get("voice")), audio_bed=s(d.get("audio_bed")), why_it_works=s(d.get("why_it_works"), 400))


def _video_info(ykey, ids):
    out = {}
    try:
        r = requests.get(f"{trend_learner.YT}/videos", timeout=30, headers={"x-goog-api-key": ykey},
                         params=dict(part="snippet,statistics", id=",".join(ids)))
        r.raise_for_status()
        for v in r.json().get("items", []):
            out[v["id"]] = (v["snippet"]["title"][:100], int(v["statistics"].get("viewCount", 0)))
    except Exception as e:  # noqa: BLE001
        print(f"[recipe] titles: {str(e)[:100]}")
    return out


def learn_youtube():
    ykey = os.environ.get("YOUTUBE_API_KEY")
    if not ykey or not keys.have():
        print("[recipe] YOUTUBE_API_KEY / GEMINI_API_KEY not set - skipping YouTube recipes")
        return 0
    data, got = _load(), 0
    names = list(dict.fromkeys(focus.today().values())) if getattr(config, "CONTENT_MODE", "") == "ramayana" else ["ramayana"]
    for name in names:
        newest = max((r.get("learned", "") for r in data["recipes"] if r.get("focus") == name and r.get("source") == "youtube"), default="")
        if newest and (dt.date.today() - dt.date.fromisoformat(newest)).days < REFRESH_DAYS:
            print(f"[recipe] {name}: learned on {newest} - skipping (refresh every {REFRESH_DAYS} days)")
            continue
        try:
            ids = trend_learner.find_trending(ykey, focus.trend_queries([name]))
        except Exception as e:  # noqa: BLE001
            print(f"[recipe] {name}: search failed: {str(e)[:120]}")
            continue
        info = _video_info(ykey, ids)
        quota_hit = False
        for vid in ids[:PER_FOCUS]:
            try:
                rec = _clean(trend_learner.analyse(vid, prompt=PROMPT))
            except Exception as e:  # noqa: BLE001
                print(f"[recipe] {name} {vid}: {str(e)[:140]}")
                quota_hit = True
                break                                            # quota or error: stop, the daily video needs the quota
            title, views = info.get(vid, ("", 0))
            rec.update(id=vid, source="youtube", focus=name, views=views, title=title, learned=dt.date.today().isoformat())
            data["recipes"] = [r for r in data["recipes"] if r.get("id") != vid] + [rec]
            got += 1
            print(f"[recipe] {name}: learned from {vid} ({views:,} views): hook = {rec['hook']['pattern'][:80]}")
        if quota_hit:
            break
    if got:
        _save(data)
    return got


def _ig_videos(tags):
    """[(engagement, media_url, permalink, tag)] video posts of top hashtag results, from the OFFICIAL Graph API only."""
    uid, tok = os.environ.get("IG_USER_ID", "").strip(), os.environ.get("IG_ACCESS_TOKEN", "").strip()
    if not (uid and tok):
        return []
    out, seen_video, seen_any = [], 0, 0
    for tag in tags:
        try:
            r = requests.get("https://graph.facebook.com/v21.0/ig_hashtag_search", timeout=30, params=dict(user_id=uid, q=tag, access_token=tok))
            r.raise_for_status()
            hid = r.json()["data"][0]["id"]
            r = requests.get(f"https://graph.facebook.com/v21.0/{hid}/top_media", timeout=30, params=dict(
                user_id=uid, access_token=tok, limit=25, fields="id,media_type,media_url,permalink,like_count,comments_count"))
            r.raise_for_status()
            for m in r.json().get("data", []):
                seen_any += 1
                if m.get("media_type") == "VIDEO":
                    seen_video += 1
                    if m.get("media_url"):
                        out.append((int(m.get("like_count") or 0) + 3 * int(m.get("comments_count") or 0), m["media_url"], m.get("permalink", ""), tag))
        except Exception as e:  # noqa: BLE001
            print(f"[recipe] instagram #{tag}: {str(e)[:140]}")
    if seen_any and not out:
        print(f"[recipe] instagram: {seen_video} video posts found but the API returned no video URL for them (Meta often withholds it) - using YouTube only")
    out.sort(reverse=True)
    return out


def learn_instagram():
    """Automatic, official-API-only: downloads the video URL Meta itself returns, analyses it, stores ONLY the generic recipe, deletes the file."""
    if not (os.environ.get("IG_USER_ID") and os.environ.get("IG_ACCESS_TOKEN") and keys.have()):
        print("[recipe] no IG_USER_ID / IG_ACCESS_TOKEN - skipping Instagram recipes")
        return 0
    import tempfile
    data, got = _load(), 0
    names = list(dict.fromkeys(focus.today().values())) if getattr(config, "CONTENT_MODE", "") == "ramayana" else ["ramayana"]
    for name in names:
        newest = max((r.get("learned", "") for r in data["recipes"] if r.get("focus") == name and r.get("source") == "instagram"), default="")
        if newest and (dt.date.today() - dt.date.fromisoformat(newest)).days < REFRESH_DAYS:
            continue
        for score, url, link, tag in _ig_videos(focus.get(name)["hashtags"][:3])[:PER_FOCUS]:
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
            tmp.unlink(missing_ok=True)                          # nothing from the reel is kept
            rec.update(id=rid, source="instagram", focus=name, views=score, title=f"#{tag} reel", learned=dt.date.today().isoformat())
            data["recipes"].append(rec)
            got += 1
            print(f"[recipe] instagram {name} #{tag}: hook = {rec['hook']['pattern'][:80]}")
    if got:
        _save(data)
    return got


def learn_files():
    """Recipes from reference videos in reference_videos/ (name them <focus>_<anything>.mp4, e.g. angad_reel1.mp4)."""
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
        rec.update(id=rid, source="file", focus=name if name in focus.FOCI else "any", title=p.stem,
                   learned=dt.date.today().isoformat())
        data["recipes"].append(rec)
        got += 1
        print(f"[recipe] {p.name}: hook = {rec['hook']['pattern'][:90]}")
    if got:
        _save(data)
    return got


# ------------------------------------------------------------------ used by the script writer and the director
def _pick(focus_name, n=2):
    """Newest recipes for this subject (or untagged ones); if there are none, any recipe: the pattern still applies."""
    rec = sorted(_load()["recipes"], key=lambda r: r.get("learned", ""), reverse=True)
    mine = [r for r in rec if r.get("focus") in (focus_name, "any")]
    return (mine or rec)[:n]


def _angles(focus_name):
    try:
        d = json.loads((HERE / "viral_trends.json").read_text(encoding="utf-8")).get(focus_name) or {}
        return d.get("themes", []), d.get("hooks", [])
    except Exception:  # noqa: BLE001
        return [], []


def prompt_block(focus_name="ramayana", kind="short"):
    """Text for the script prompt: what currently goes viral, as patterns to re-create with our own topic."""
    themes, hooks = _angles(focus_name)
    recs = _pick(focus_name)
    if not (recs or themes or hooks):
        return ""
    out = ["VIRAL PATTERNS (learned from what is trending now; apply the PATTERN to our topic with our own facts and words, never copy their lines, "
           "scenes or characters' dialogue):"]
    if themes or hooks:
        out.append(f"- Angles and hooks that perform for this subject right now: themes {themes}; hook styles {hooks}. Shape the topic's angle and the first line "
                   "to fit the best one, without changing any fact.")
    for r in recs:
        beats = "; ".join(f"{b['beat']} ~{b.get('seconds')}s" for b in r["structure"][:12])
        out.append(f"- A trending {'Short' if r.get('source') == 'youtube' else 'reel'} ({r.get('views') or 'n/a'} views) hooks with: {r['hook']['pattern']} "
                   f"[{r['hook'].get('text_style', '')}]. Beat structure: {beats}. Average shot {r.get('pacing', {}).get('avg_shot_seconds')}s. "
                   f"Voice: {r.get('voice', '')}. Why it works: {r.get('why_it_works', '')}")
    return "\n".join(out)


def director_block(portrait=True):
    """Text for the storyboard director: the staging rhythm and motion devices of the trending recipes."""
    name = focus.pick_name("short" if portrait else "long") if getattr(config, "CONTENT_MODE", "") == "ramayana" else "ramayana"
    recs = _pick(name)
    if not recs:
        return ""
    lines = ["VIRAL STAGING (re-create these devices with OUR characters and props; do not copy any specific scene):"]
    for r in recs:
        lines.append(f"- Look: {r.get('visual_language', '')} Moves: {', '.join(r.get('animation_moves', []))}. Typical beats: "
                     + "; ".join(f"{b['beat']}: {b['shown']} ({b['motion']})" for b in r["structure"][:6]))
    lines.append("Change the picture roughly as often as the recipes do, make the hook scene the most striking one, and use the 'motion devices' above as motion actions.")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--files", action="store_true", help="learn from the videos in reference_videos/ (run on your own computer)")
    a = ap.parse_args()
    try:
        n = learn_files() if a.files else (learn_youtube() + learn_instagram())
        print(f"[recipe] {n} new recipe(s); trend_recipes.json has {len(_load()['recipes'])}")
    except Exception as e:  # noqa: BLE001
        print(f"[recipe] failed ({str(e)[:160]}) - keeping existing recipes")
    return 0


if __name__ == "__main__":
    sys.exit(main())

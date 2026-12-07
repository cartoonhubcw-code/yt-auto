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
KEEP = 12                # rolling number of learned per-(niche, category, domain) trend profiles
PICK = 1                 # Shorts analysed per run (video input is heavy on the free Gemini limits)
DAYS = 14
REFRESH_DAYS = 6          # learn from trending Shorts about once a week (each watch uses a lot of the free quota)
YT = "https://www.googleapis.com/youtube/v3"

PROMPT = """You are a 3D animation, character-design, and editing analyst.
Watch this vertical YouTube Short and inspect ONLY its VISUAL STYLE, DIMENSION, CHARACTER ART DETAILS, WORLD DESIGN, CAMERA FRAMING, AND MUSIC FEEL (do NOT copy its plot, storyline, or dialogue).
Return ONLY JSON:
{
 "avg_shot_seconds": number,
 "hook_shot_seconds": number,
 "transition": "cut" | "zoom" | "slide" | "dissolve" | "glitch",
 "punch_in": "none" | "subtle" | "strong",
 "caption_style": "none" | "plain" | "highlight_word" | "boxed_word",
 "caption_position": "top" | "middle" | "lower_middle" | "bottom",
 "background": "dark_studio" | "bright" | "colourful_gradient" | "stock_footage" | "3d_render",
 "uses_motion_graphics": true | false,
 "visual_types": ["short visual style phrases"],
 "dimension": "3d_world" | "2d_animated",
 "character_blueprint": {
   "rig_style": "blocky_voxel" | "cartoon" | "heroic" | "stylized",
   "face_style": "inked_cartoon" | "rounded_3d" | "zombie" | "minimal",
   "body_proportions": "plump" | "thin" | "standard" | "heroic" | "kid",
   "outfit_detail": "short concrete description e.g. zipper hoodie with pockets, traditional kurta, armor, quilt shawl",
   "accessories": ["hat", "glasses", "mustache", "bun", "helmet", "crown", "cape"],
   "acting_energy": "slapstick_energetic" | "tense_suspenseful" | "heroic_bold" | "calm_expressive"
 },
 "world_blueprint": {
   "env_archetype": "suburban_street" | "indoor_room" | "park_hill" | "temple_courtyard" | "schoolyard" | "arena" | "tech_lab",
   "architecture_detail": "concrete details of buildings, walls, doors, ceilings, signage, furniture",
   "lighting_mood": "daylight" | "dawn" | "sunset" | "night",
   "atmosphere": "clear" | "sunbeams" | "mist" | "rain" | "sparks" | "dust",
   "palette": {"sky_top": "#hex", "sky_horizon": "#hex", "ground": "#hex", "wall": "#hex", "accent": "#hex"},
   "key_props": ["up to 4 props matching: cycle, car, cart, sword_staff, book_scroll, laptop_screen, trophy, throne_bench, ladder, lever, scope, tank, crate, sign"],
   "crowd_style": "none" | "few_villagers" | "zombie_horde"
 },
 "music_direction": {
   "music_style": "playful_comedy" | "heroic_epic" | "mystery_suspense" | "calm_wonder",
   "tempo_feel": "fast_bouncy" | "driving_epic" | "tense_sparse" | "warm_gentle"
 },
 "notes": "2 sentences on camera angles, character detailing, and lighting that make the animation look compelling"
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
    """Asks Gemini to watch the public Short by URL, cleanly rotating through all available Gemini keys on 429."""
    last = None
    if path:
        import base64
        raw = Path(path).read_bytes()
        if len(raw) > 18 * 1024 * 1024:
            raise RuntimeError(f"{Path(path).name} is over 18 MB - trim it to its first 60-90 seconds")
        part = {"inline_data": {"mime_type": "video/mp4", "data": base64.b64encode(raw).decode()}}
    else:
        part = {"file_data": {"file_uri": f"https://www.youtube.com/watch?v={video_id}"}}
    try:
        models = (llm._auto_pick(llm._gemini_available_models()) or ["gemini-3.5-flash"])[:2]
    except Exception:  # noqa: BLE001
        models = ["gemini-3.5-flash", "gemini-3.5-flash-lite"]

    tried = False
    for key in (keys.ready_keys() or keys.all_keys()):
        for model in models:
            tried = True
            body = {
                "contents": [{"parts": [part, {"text": prompt or PROMPT}]}],
                "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2,
                                     "mediaResolution": "MEDIA_RESOLUTION_LOW"},
            }
            r = requests.post(f"{llm.GEMINI_BASE}/models/{model}:generateContent", json=body, timeout=240,
                              headers={"x-goog-api-key": key})
            if r.status_code == 429:
                delay, daily, msg = llm.quota_info(r)
                keys.limited(key, (delay or 60) + 2, daily, f"({model}, visual analysis)")
                if daily:
                    break  # try next Google project key immediately
                last = f"{model}: 429"
                continue
            if r.status_code == 200:
                try:
                    return llm._clean_json(r.json()["candidates"][0]["content"]["parts"][0]["text"])
                except Exception as e:  # noqa: BLE001
                    last = e
            else:
                last = f"{model}: HTTP {r.status_code}"
    if not tried:
        raise RuntimeError("No GEMINI_API_KEY configured")
    raise RuntimeError(f"gemini failed across keys: {last}")


def _num(v, lo, hi, default):
    try:
        return max(lo, min(hi, float(v)))
    except Exception:  # noqa: BLE001
        return default


def to_profile(d, mode="general", prof=None):
    """Gemini's visual & character description -> style knobs + structured visual_blueprint."""
    shot = _num(d.get("avg_shot_seconds"), 1.0, 6.0, 3.0)
    zoom = {"none": 0.05, "subtle": 0.07, "strong": 0.11}.get(d.get("punch_in"), 0.08)
    cy = {"top": 0.25, "middle": 0.5, "lower_middle": 0.7, "bottom": 0.85}.get(d.get("caption_position"))
    cap = d.get("caption_style") in ("highlight_word", "boxed_word")
    cb = d.get("character_blueprint") if isinstance(d.get("character_blueprint"), dict) else {}
    wb = d.get("world_blueprint") if isinstance(d.get("world_blueprint"), dict) else {}
    md = d.get("music_direction") if isinstance(d.get("music_direction"), dict) else {}
    dim = str(d.get("dimension") or ("3d_world" if d.get("background") == "3d_render" else "3d_world")).lower()
    visual_bp = {
        "dimension": "3d_world" if "3d" in dim else "2d_animated",
        "character_blueprint": {
            "rig_style": str(cb.get("rig_style") or "stylized"),
            "face_style": str(cb.get("face_style") or "inked_cartoon"),
            "body_proportions": str(cb.get("body_proportions") or "standard"),
            "outfit_detail": str(cb.get("outfit_detail") or "")[:160],
            "accessories": [str(x) for x in (cb.get("accessories") or [])][:5],
            "acting_energy": str(cb.get("acting_energy") or "calm_expressive"),
        },
        "world_blueprint": {
            "env_archetype": str(wb.get("env_archetype") or "suburban_street"),
            "architecture_detail": str(wb.get("architecture_detail") or "")[:200],
            "lighting_mood": str(wb.get("lighting_mood") or "daylight"),
            "atmosphere": str(wb.get("atmosphere") or "clear"),
            "palette": wb.get("palette") if isinstance(wb.get("palette"), dict) else {},
            "key_props": [str(x) for x in (wb.get("key_props") or [])][:4],
            "crowd_style": str(wb.get("crowd_style") or "none"),
        },
        "music_direction": {
            "music_style": str(md.get("music_style") or "mystery_suspense"),
            "tempo_feel": str(md.get("tempo_feel") or "warm_gentle"),
        },
        "notes": str(d.get("notes", ""))[:300],
    }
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
        visual_blueprint=visual_bp,
        niche=(prof or {}).get("niche", ""),
        domain=(prof or {}).get("domain", ""),
        category=os.getenv("BRIEF_CATEGORY", (prof or {}).get("category", "")),
        notes=str(d.get("notes", ""))[:300],
        mode=mode,
        learned=dt.date.today().isoformat())


def visual_blueprint_for(prof: dict, category: str = "") -> dict:
    """Retrieve the cached visual/character/3D blueprint isolated strictly to (niche, category, domain)."""
    try:
        profs = json.loads(PROFILE.read_text(encoding="utf-8")).get("profiles", {})
    except Exception:  # noqa: BLE001
        return {}
    cat = category or prof.get("category", "")
    want_scope = prof.get("scope_key") or niche.scope_key(prof.get("niche", ""), cat, prof.get("domain", ""))
    matches = [
        p for k, p in profs.items()
        if isinstance(p, dict) and p.get("visual_blueprint") and (p.get("mode") == want_scope or k.startswith(f"trend_{want_scope}_"))
    ]
    if not matches and prof.get("key"):
        matches = [p for p in profs.values() if isinstance(p, dict) and p.get("visual_blueprint") and p.get("mode") == prof["key"]]
    if not matches:
        return {}
    matches.sort(key=lambda x: x.get("learned", ""), reverse=True)
    return dict(matches[0].get("visual_blueprint") or {})


def visual_prompt_block(bp: dict) -> str:
    """Format Stage 5 visual analysis with a strict PLOT FIREWALL for story/director prompts."""
    if not bp:
        return ""
    cb = bp.get("character_blueprint") or {}
    wb = bp.get("world_blueprint") or {}
    md = bp.get("music_direction") or {}
    return (
        "STAGE 5 VIRAL SHORTS VISUAL & CHARACTER STYLE BLUEPRINT "
        "(FIREWALL RULE: Recreate ONLY art/rig style, wrapped face look, lighting, set atmosphere, camera feel, and music mood below. "
        "NEVER copy any character names, storyline, dialogue, or plot from reference Shorts — plot comes 100% from Topic/Sub-Topic!):\n"
        f"- Dimension: {bp.get('dimension', '3d_world')} (ALWAYS build full detailed 3D world when 3d_world)\n"
        f"- Character Style: rig={cb.get('rig_style')}, face={cb.get('face_style')}, build={cb.get('body_proportions')}, "
        f"outfit_feel={cb.get('outfit_detail')}, accessories={cb.get('accessories')}, energy={cb.get('acting_energy')}\n"
        f"- World & Architecture Detail: archetype={wb.get('env_archetype')}, detail={wb.get('architecture_detail')}, "
        f"lighting={wb.get('lighting_mood')}, atmosphere={wb.get('atmosphere')}, crowd={wb.get('crowd_style')}, props={wb.get('key_props')}\n"
        f"- Music Direction: style={md.get('music_style')}, tempo={md.get('tempo_feel')}\n"
        f"- Visual Notes: {bp.get('notes', '')}"
    )


def main():
    ykey = os.environ.get("YOUTUBE_API_KEY")
    if not ykey or not keys.have():
        print("[trend] YOUTUBE_API_KEY / GEMINI_API_KEY not set - keeping existing style profile")
        return 0
    try:
        prof = niche.active_from_env()
        cat = os.getenv("BRIEF_CATEGORY", prof.get("category", "")).strip()
        mode = "ramayana" if prof.get("is_ramayana") else (prof.get("scope_key") or prof.get("key", "general"))
        data = json.loads(PROFILE.read_text(encoding="utf-8")) if PROFILE.exists() else {"profiles": {}}
        profs = data.setdefault("profiles", {})
        newest = max((p.get("learned", "") for k, p in profs.items() if k.startswith("trend_") and p.get("mode") == mode), default="")
        if newest and (dt.date.today() - dt.date.fromisoformat(newest)).days < REFRESH_DAYS:
            print(f"[trend] visual/style for '{mode}' learned on {newest} (refreshes every {REFRESH_DAYS} days) - skipping")
            return 0
        cached_disc = discover.cached_for(prof, cat, "short")
        if cached_disc and cached_disc.get("winners"):
            ids = [w["id"] for w in cached_disc["winners"][:PICK]]
        else:
            ids = find_trending(ykey, prof.get("domain_queries") or prof.get("yt_queries") or None)
        print(f"[trend] trending Shorts picked for '{mode}': {ids}")
        got = 0
        for vid in ids:
            try:
                p = to_profile(analyse(vid), mode=mode, prof=prof)
                profs[f"trend_{mode}_{vid}"] = p
                got += 1
                bp = p.get("visual_blueprint") or {}
                print(f"[trend] {vid}: dim={bp.get('dimension')} rig={(bp.get('character_blueprint') or {}).get('rig_style')} env={(bp.get('world_blueprint') or {}).get('env_archetype')} shot={p['style']['shot_len']}s")
            except Exception as e:  # noqa: BLE001
                print(f"[trend] skip {vid}: {e}")
        trend = sorted((k for k in profs if k.startswith("trend_")), key=lambda k: profs[k].get("learned", ""))
        for k in trend[:-KEEP]:
            del profs[k]
        if got:
            PROFILE.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
            print(f"[trend] style_profile.json updated with {got} new trending Shorts (scope={mode})")
    except Exception as e:  # noqa: BLE001
        print(f"[trend] failed ({e}) - keeping existing style profile")
    return 0


if __name__ == "__main__":
    sys.exit(main())

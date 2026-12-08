"""Applies a learned style (style_profile.json, made by style_analyzer.py) to a video format.

The profile only holds measured numbers (cut rhythm, push-in strength, caption height, ...). Nothing from
the reference videos is reused; it just decides HOW OFTEN we cut and HOW MUCH we punch in on our own scenes.
"""
import json
from pathlib import Path

import config

PROFILE = Path(__file__).with_name("style_profile.json")
SHOT_RANGE = (2.2, 4.0)       # seconds per shot, clamped so a noisy measurement can't make a bad edit
HOOK_RANGE = (1.8, 3.0)
# The detector only sees hard cuts and clear dissolves, not slow morphs/camera moves. Checked by hand on the
# first 20 s of a reference it found 6 of the 9 visual changes, so measured shots are scaled by this factor.
DETECTOR_UNDERCOUNT = 0.7
ZOOM_RANGE = (0.05, 0.12)


def _load():
    try:
        return json.loads(PROFILE.read_text(encoding="utf-8")).get("profiles", {})
    except Exception:  # noqa: BLE001
        return {}


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


def pick(fmt):
    """Profiles to learn from for this format: the named one, or all that match its orientation."""
    want = str(getattr(config, "STYLE_PROFILE", "auto")).lower()
    if want in ("off", "none", "false", ""):
        return {}
    profiles = _load()
    if want != "auto":
        return {k: v for k, v in profiles.items() if k.lower() == want}
    orient = "vertical" if fmt["height"] > fmt["width"] else "horizontal"
    active_prof = getattr(config, "ACTIVE_PROFILE", None) or {}
    want_scope = active_prof.get("scope_key") or active_prof.get("key") or ""
    if config.is_ramayana() and getattr(config, "STYLE_ONLY_RAMAYANA", True):
        rama = {k: v for k, v in profiles.items() if k.startswith("ramayana_") or v.get("mode") == "ramayana"}
        profiles = rama or profiles               # tech-channel profiles must not steer a Ramayana video
    elif want_scope:
        scoped = {k: v for k, v in profiles.items() if v.get("mode") == want_scope}
        if scoped:
            profiles = scoped
    same = {k: v for k, v in profiles.items() if v.get("format") == orient}
    return same or profiles


def apply(fmt):
    """Returns a copy of fmt with the learned knobs added (or fmt unchanged if there is no profile)."""
    chosen = pick(fmt)
    if not chosen:
        return dict(fmt)
    st = [p["style"] for p in chosen.values() if p.get("style")]
    if not st:
        return dict(fmt)

    def avg(key):
        vals = [s[key] for s in st if s.get(key) is not None]
        return sum(vals) / len(vals) if vals else None

    out = dict(fmt)
    forced = getattr(config, "STYLE_SHOT_LEN", None)
    def avg_shot(key):                       # numbers from our cut detector are scaled; Gemini's are not
        vals = [p["style"][key] * (1.0 if p.get("source") == "gemini" else DETECTOR_UNDERCOUNT)
                for p in chosen.values() if p.get("style") and p["style"].get(key) is not None]
        return sum(vals) / len(vals) if vals else None

    shot = forced or avg_shot("shot_len")
    if shot:
        out["shot_len"] = round(_clamp(float(shot), *SHOT_RANGE), 2)
    hook = forced or avg_shot("hook_shot_len")
    if hook:
        out["hook_shot_len"] = round(_clamp(float(hook), *HOOK_RANGE), 2)
    zoom = avg("zoom")
    if zoom:
        out["punch_zoom"] = round(_clamp(zoom, *ZOOM_RANGE), 3)
    tr = avg("transition")
    if tr:
        out["transition"] = round(_clamp(tr, 0.15, 0.35), 2)
    cy = avg("caption_y")
    if cy and fmt["height"] > fmt["width"]:                    # captions at the learned height, clamped safely above Shorts overlay
        out["cap_margin"] = max(320, int(fmt["height"] - (cy * fmt["height"] + fmt["cap_size"] * 0.6)))
    out["style_from"] = sorted(chosen)
    return out


def visual_hint(fmt_vertical=True):
    """One line for the script prompt: visual styles seen in the learned trending Shorts (may be empty)."""
    try:
        profs = [p for p in _load().values() if p.get("visual_types")
                 and (not config.is_ramayana() or p.get("mode") == "ramayana")]
        if not profs:
            return ""
        seen = []
        for p in profs[-6:]:
            for v in p["visual_types"]:
                if v not in seen:
                    seen.append(v)
        notes = " ".join(p.get("notes", "") for p in profs[-2:])
        return ("\nTrending Shorts currently use: " + ", ".join(seen[:8]) +
                ". Favour matching visual types where they fit. " + notes[:240])
    except Exception:  # noqa: BLE001
        return ""

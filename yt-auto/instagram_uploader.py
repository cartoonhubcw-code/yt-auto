"""Publishes a vertical video as an Instagram Reel through the official Instagram Graph API (content publishing).

Needs (GitHub secrets / environment): IG_USER_ID (Instagram professional account id) and IG_ACCESS_TOKEN (see INSTAGRAM_SETUP.md).
Flow (Meta's documented 'resumable upload' for Reels, so no public video URL is needed):
  1. create a media container (media_type=REELS, upload_type=resumable)      -> container id + upload uri
  2. send the video bytes to the upload uri
  3. poll the container until its status is FINISHED
  4. media_publish                                                          -> the live Reel
Optional IG_APP_ID + IG_APP_SECRET let token_days_left() warn you before the token expires.
"""
import os
import re
import time
from pathlib import Path

import requests

import niche


GRAPH = "https://graph.facebook.com/v21.0"
RUPLOAD = "https://rupload.facebook.com/ig-api-upload/v21.0"
MAX_HASHTAGS = 5          # Instagram now limits the number of hashtags per post; few, relevant ones also reach better


def _cfg():
    uid, tok = os.environ.get("IG_USER_ID", "").strip(), os.environ.get("IG_ACCESS_TOKEN", "").strip()
    if not (uid and tok):
        raise RuntimeError("IG_USER_ID / IG_ACCESS_TOKEN are not set (see INSTAGRAM_SETUP.md)")
    return uid, tok


def build_caption(script, profile=None):
    tags = []
    if isinstance(profile, dict):
        base_tags = profile.get("short_tags") or []
    elif profile:
        base_tags = niche.get_preset(profile).get("short_tags") or []
    else:
        base_tags = []
    for t in list(base_tags) + list(script.get("tags", [])):
        h = "#" + re.sub(r"[^0-9A-Za-z_]", "", str(t))
        if len(h) > 2 and h.lower() not in [x.lower() for x in tags] and h.lower() != "#shorts":
            tags.append(h)
    desc = str(script.get("description", "")).strip()
    cap = f"{script['title']}\n\n{desc}\n\nNarration generated with AI text-to-speech.\n\n" + " ".join(tags[:MAX_HASHTAGS])
    return cap[:2200]


def _check(r, what):
    try:
        j = r.json()
    except Exception:  # noqa: BLE001
        j = {}
    if r.status_code >= 400 or "error" in j:
        err = (j.get("error") or {}) if isinstance(j, dict) else {}
        raise RuntimeError(f"Instagram {what} failed: HTTP {r.status_code} {err.get('message', r.text[:200])}")
    return j


def upload_reel(path, caption, wait_seconds=900):
    """Returns (media_id, permalink)."""
    uid, tok = _cfg()
    data = Path(path).read_bytes()
    j = _check(requests.post(f"{GRAPH}/{uid}/media", timeout=60, data=dict(
        media_type="REELS", upload_type="resumable", caption=caption, share_to_feed="true", access_token=tok)), "container")
    cid, uri = j["id"], j.get("uri") or f"{RUPLOAD}/{j['id']}"
    _check(requests.post(uri, timeout=900, data=data, headers={
        "Authorization": f"OAuth {tok}", "offset": "0", "file_size": str(len(data))}), "video upload")
    end = time.time() + wait_seconds
    status = ""
    while time.time() < end:
        j = _check(requests.get(f"{GRAPH}/{cid}", timeout=30, params=dict(fields="status_code,status", access_token=tok)), "status check")
        status = j.get("status_code", "")
        if status == "FINISHED":
            break
        if status in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram could not process the video: {j.get('status')}")
        time.sleep(10)
    else:
        raise RuntimeError(f"Instagram still processing after {wait_seconds}s (last status {status})")
    mid = _check(requests.post(f"{GRAPH}/{uid}/media_publish", timeout=60, data=dict(creation_id=cid, access_token=tok)), "publish")["id"]
    link = ""
    try:
        link = requests.get(f"{GRAPH}/{mid}", timeout=30, params=dict(fields="permalink", access_token=tok)).json().get("permalink", "")
    except Exception:  # noqa: BLE001
        pass
    return mid, link or f"(media id {mid})"


def token_days_left():
    """Days until the access token expires (None if unknown). Needs IG_APP_ID and IG_APP_SECRET."""
    app, sec, tok = (os.environ.get(k, "").strip() for k in ("IG_APP_ID", "IG_APP_SECRET", "IG_ACCESS_TOKEN"))
    if not (app and sec and tok):
        return None
    try:
        d = requests.get(f"{GRAPH}/debug_token", timeout=30, params=dict(input_token=tok, access_token=f"{app}|{sec}")).json()["data"]
        exp = int(d.get("expires_at") or 0)
        return None if exp == 0 else max(0, int((exp - time.time()) // 86400))
    except Exception:  # noqa: BLE001
        return None


import os
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload

import config

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]


def _service():
    creds = Credentials(
        token=None,
        refresh_token=os.environ["YT_REFRESH_TOKEN"],
        token_uri="https://oauth2.googleapis.com/token",
        client_id=os.environ["YT_CLIENT_ID"],
        client_secret=os.environ["YT_CLIENT_SECRET"],
        scopes=SCOPES,
    )
    creds.refresh(Request())
    return build("youtube", "v3", credentials=creds, cache_discovery=False)


def next_publish_time(hour=None, minute=None) -> str:
    """Next occurrence of the given local time, at least 1 hour away, in UTC ISO format."""
    hour = config.PUBLISH_HOUR if hour is None else hour
    minute = config.PUBLISH_MINUTE if minute is None else minute
    tz = ZoneInfo(config.PUBLISH_TZ)
    now = datetime.now(tz)
    t = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if t - now < timedelta(hours=1):
        t += timedelta(days=1)
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def random_publish_time(window, avoid=None, avoid_list=None) -> str:
    """A random moment inside the daily window ((h,m),(h,m)) in the channel's time zone, at least 65 minutes from now
    and at least MIN_GAP_MINUTES away from all `avoid_list` / `avoid` times."""
    tz = ZoneInfo(config.PUBLISH_TZ)
    now = datetime.now(tz)
    (h0, m0), (h1, m1) = window
    gap = timedelta(minutes=getattr(config, "MIN_GAP_MINUTES", 90))
    avoids = []
    for ts in ([avoid] if avoid else []) + list(avoid_list or []):
        if isinstance(ts, datetime):
            avoids.append(ts.astimezone(tz))
        elif isinstance(ts, str) and ts:
            try:
                avoids.append(datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).astimezone(tz))
            except ValueError:
                pass
    earliest = now + timedelta(minutes=65)
    for day in range(0, 3):
        d = now + timedelta(days=day)
        lo = max(d.replace(hour=h0, minute=m0, second=0, microsecond=0), earliest)
        hi = d.replace(hour=h1, minute=m1, second=0, microsecond=0)
        if hi <= lo:
            continue
        span = int((hi - lo).total_seconds() // 60)
        for _ in range(40):
            t = lo + timedelta(minutes=random.randint(0, span), seconds=random.randint(0, 59))
            if all(abs(t - a) >= gap for a in avoids):
                return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return next_publish_time()


_USED = []        # publish times already chosen in this run


def upload(video: Path, thumb, title, description, tags, short=False, test=False, used_times=None):
    """short=True: uses the Short publish time + tags and skips the thumbnail."""
    yt = _service()
    all_used = list(_USED) + list(used_times or [])
    if short:
        publish_at = (random_publish_time(config.SHORT_PUBLISH_WINDOW, avoid_list=all_used) if getattr(config, "RANDOM_PUBLISH", False)
                      else next_publish_time(config.SHORT_PUBLISH_HOUR, config.SHORT_PUBLISH_MINUTE))
        tags = (list(tags) + config.SHORT_TAGS)[:15]
    else:
        publish_at = (random_publish_time(config.LONG_PUBLISH_WINDOW, avoid_list=all_used) if getattr(config, "RANDOM_PUBLISH", False)
                      else next_publish_time())
        tags = (list(tags) + config.DEFAULT_TAGS)[:15]
    _USED.append(publish_at)
    print(f"[upload] {'Short' if short else 'Long'} will go public at {publish_at} (UTC)")
    while sum(len(t) + 1 for t in tags) > 450:
        tags.pop()
    body = {
        "snippet": {
            "title": title[:100],
            "description": description[:4900],
            "tags": tags,
            "categoryId": config.CATEGORY_ID,
        },
        "status": {
            "privacyStatus": "private",      # required for scheduled publishing
            **({} if test else {"publishAt": publish_at}),   # test mode: stays private, never goes public
            "selfDeclaredMadeForKids": config.MADE_FOR_KIDS,
            "containsSyntheticMedia": config.AI_DISCLOSURE,
        },
    }
    req = yt.videos().insert(part="snippet,status", body=body,
                             media_body=MediaFileUpload(str(video), chunksize=8 * 1024 * 1024, resumable=True))
    resp = None
    while resp is None:
        _, resp = req.next_chunk()
    vid = resp["id"]

    if short or thumb is None:   # Shorts use an auto frame; no custom thumbnail
        return vid, publish_at
    try:  # custom thumbnails need a phone-verified channel; don't fail the run if not
        yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(str(thumb))).execute()
    except HttpError as e:
        print(f"[thumbnail] skipped: {e}")
    return vid, publish_at

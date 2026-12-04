"""LIBRARY BOT: watches trending Shorts and builds a library of 2D explainer objects by itself.

Daily: find trending Shorts (YouTube Data API) -> Gemini watches each by URL and lists the objects shown while
explaining + how each idea is staged -> missing objects are drawn by Gemini as shape recipes (shapes.py) ->
each drawing is rendered and checked by Gemini's vision -> approved ones are saved to library.json.
Nothing from the Shorts is downloaded or copied; objects are drawn from a plain description.
Never fails the workflow: any error keeps the existing library.

Env: GEMINI_API_KEY, YOUTUBE_API_KEY, PEXELS_API_KEY (all free). Optional: LIB_NICHE, LIB_MAX_NEW (default 8).
"""
import base64
import datetime as dt
import io
import json
import os
import re
import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))   # keys.py lives next to main.py
import keys  # noqa: E402

import seed
import shapes

LIB = Path(__file__).with_name("library.json")
BASE = "https://generativelanguage.googleapis.com/v1beta"
YT = "https://www.googleapis.com/youtube/v3"
NICHE = os.environ.get("LIB_NICHE", "science and technology")
QUERIES = [q.strip() for q in os.environ.get("LIB_QUERIES", "cars explained,gaming explained,how it works,blender 3d").split(",") if q.strip()]
try:                                                    # Ramayana mode: learn staging from trending Ramayana / Hanuman / Angad Shorts
    import config as _c
    import focus as _f
    if getattr(_c, "CONTENT_MODE", "") == "ramayana" and not os.environ.get("LIB_QUERIES"):
        QUERIES = _f.trend_queries()
        NICHE = "Ramayana, Hanuman and Angad mythology stories"
except Exception:  # noqa: BLE001
    pass
MAX_NEW = int(os.environ.get("LIB_MAX_NEW", "8"))
PICK, DAYS, MAX_OBJECTS, MAX_EXAMPLES, TRIES = 2, 14, 300, 40, 3
ACTIONS = ["appear", "fall", "rise", "move", "grow", "shrink", "pulse", "shake", "spin", "orbit", "fade", "highlight"]

WATCH = """Watch this YouTube Short. Ignore its topic and subject matter. List how it SHOWS ideas on screen with
simple flat 2D pictures. Return ONLY JSON:
{"objects": ["lower_snake_case noun of each distinct thing drawn on screen, max 12, e.g. apple, tree, battery"],
 "beats": [{"idea": "what is being explained in under 12 words",
            "objects": ["objects on screen for it"],
            "motion": "one sentence: how the picture moves while it is explained"}]}
Max 8 beats. Objects must be concrete things, not abstract words.
If the Short retells Indian mythology, name characters with these exact names when they match: ram, sita, lakshman, hanuman, ravana, jatayu, sage, angad, vali, sugriv, jambavan, kumbhakarna, and places/props: ayodhya, lanka, hut, forest, boat, bow, arrow, golden_deer, gada, ring, sanjeevani_mountain, throne, diya, lotus."""

TEXT_WATCH = """A trending vertical YouTube Short is about: {info}
Without seeing it, say which simple flat 2D pictures such a Short would most likely show on screen while explaining
its idea, step by step. Return ONLY JSON:
{{"objects": ["lower_snake_case concrete nouns, max 10"],
 "beats": [{{"idea": "under 12 words", "objects": ["..."], "motion": "one sentence on how the picture moves"}}]}}
Max 6 beats."""

DRAW = """Draw a simple, flat, friendly 2D icon of: "{name}" for an explainer video.
Use ONLY these shapes in a 100x100 box (y grows downward; keep everything inside 0-100; centre it):
 {{"t":"circle","c":[x,y],"r":r}}, {{"t":"ellipse","c":[x,y],"rx":rx,"ry":ry}},
 {{"t":"rect","p":[x,y,w,h],"radius":r}}, {{"t":"poly","pts":[[x,y],...]}}, {{"t":"line","pts":[[x,y],...],"w":w}}
Each shape may have "fill":"#rrggbb", "stroke":"#rrggbb", "w":stroke width. Later shapes are drawn on top.
Use 4-25 shapes, bright clean colours, a darker outline, and a small highlight for depth.
{feedback}Return ONLY JSON: {{"parts":[...]}}"""

try:
    import config as _cfg
    if getattr(_cfg, "CONTENT_MODE", "") == "ramayana":
        DRAW = DRAW.replace("bright clean colours", "rich warm Indian folk-art colours (gold, maroon, saffron, teal, deep blue)") \
                   .replace("friendly 2D icon", "2D folk-art puppet-style figure or prop (flat, ornamented, with gold trim)")
except Exception:  # noqa: BLE001
    pass

DRAW_DETAIL = DRAW.replace("Use 4-25 shapes", "This is a harder object: use 25-55 shapes, build it from several recognisable parts")

PHOTO_CHECK = """This photo should clearly show: "{name}" as the main subject, with nothing offensive or any readable
brand names or text. Return ONLY JSON: {{"ok": true|false, "problem": "short reason"}}"""

CHECK = """This image should be a simple flat 2D icon of: "{name}". Judge it strictly as a viewer would:
is it clearly recognisable as that, and tidy (no stray shapes, nothing cut off)?
Return ONLY JSON: {{"ok": true|false, "problem": "what to fix, in one sentence"}}"""


def log(*a):
    print("[library]", *a, flush=True)


def _json(text):
    return json.loads(re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.S))


class RateLimited(RuntimeError):
    """Gemini free-tier limit reached (HTTP 429)."""


_MODELS = []


def models():
    if _MODELS:
        return _MODELS
    key = keys.first()
    r = requests.get(f"{BASE}/models", headers={"x-goog-api-key": key}, params={"pageSize": 200}, timeout=60)
    r.raise_for_status()
    found = []
    for m in r.json().get("models", []):
        n = m["name"].removeprefix("models/")
        mm = re.match(r"^gemini-(\d+(?:\.\d+)*)-flash(-lite)?$", n)
        if mm and "generateContent" in m.get("supportedGenerationMethods", []):
            found.append((tuple(int(x) for x in mm.group(1).split(".")), mm.group(2) is None, n))
    found.sort(reverse=True)
    _MODELS.extend([n for _, _, n in found[:3]] or ["gemini-3.5-flash"])
    return _MODELS


def gemini(parts, temperature=0.3, timeout=100):
    """Calls Gemini; waits and retries on busy/limit errors (429/5xx), then tries the next model."""
    import time
    last, limited = None, False
    for model in models():
        for wait in (0, 12):
            if wait:
                if not keys.ready_keys():
                    time.sleep(min(wait, keys.wait_needed() or wait))
            key = keys.first()
            try:
                r = requests.post(f"{BASE}/models/{model}:generateContent", timeout=timeout,
                                  headers={"x-goog-api-key": key},
                                  json={"contents": [{"parts": parts}],
                                        "generationConfig": {"responseMimeType": "application/json",
                                                             "temperature": temperature}})
            except requests.RequestException as e:           # slow/overloaded: go straight to the next model
                last = f"{model}: {type(e).__name__}"
                break
            if r.status_code == 200:
                try:
                    return _json(r.json()["candidates"][0]["content"]["parts"][0]["text"])
                except Exception as e:  # noqa: BLE001
                    last = f"{model}: unreadable answer ({type(e).__name__})"
                    break
            last = f"{model} HTTP {r.status_code} {r.text[:120]!r}"
            if r.status_code == 429:
                limited = True
                keys.limited(key, 65, False, "(library)")
            if r.status_code not in (429, 500, 502, 503, 504):
                break
    if limited:
        raise RateLimited(last)
    raise RuntimeError(f"gemini failed: {last}")


TITLES = {}


def trending(key):
    since = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    ids = []
    for q in QUERIES:                                        # short phrases find far more than one long sentence
        try:
            r = requests.get(f"{YT}/search", timeout=40, params=dict(part="id", type="video", videoDuration="short",
                             order="viewCount", maxResults=30, q=q, publishedAfter=since), headers={"x-goog-api-key": key})
            r.raise_for_status()
            ids += [i["id"]["videoId"] for i in r.json().get("items", []) if i["id"]["videoId"] not in ids]
        except Exception as e:  # noqa: BLE001
            log(f"search '{q}' failed:", str(e)[:120])
    if not ids:
        return []
    ids = ids[:50]
    r = requests.get(f"{YT}/videos", timeout=40, params=dict(part="contentDetails,statistics,snippet",
                     id=",".join(ids)), headers={"x-goog-api-key": key})
    r.raise_for_status()
    now, scored = dt.datetime.now(dt.timezone.utc), []
    for v in r.json().get("items", []):
        m = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", v["contentDetails"]["duration"])
        h, mi, s = (int(x or 0) for x in m.groups()) if m else (9, 9, 9)
        if h * 3600 + mi * 60 + s > 60:
            continue
        pub = dt.datetime.fromisoformat(v["snippet"]["publishedAt"].replace("Z", "+00:00"))
        TITLES[v["id"]] = (v["snippet"].get("title", "") + ". " + v["snippet"].get("description", "")[:300])
        scored.append((int(v["statistics"].get("viewCount", 0)) / max(6.0, (now - pub).total_seconds() / 3600), v["id"]))
    return [i for _, i in sorted(scored, reverse=True)[:PICK]]


def norm(name):
    return re.sub(r"[^a-z0-9]+", "_", str(name).lower()).strip("_")[:30]


def png_part(img):
    b = io.BytesIO()
    img.convert("RGB").save(b, "PNG")
    return {"inline_data": {"mime_type": "image/png", "data": base64.b64encode(b.getvalue()).decode()}}


def _draw_with(prompt, name, tries):
    feedback = ""
    for _ in range(tries):
        try:
            recipe = shapes.clean(gemini([{"text": prompt.format(name=name.replace("_", " "), feedback=feedback)}], 0.6))
            img = shapes.render(recipe, 256, bg=(235, 240, 250, 255))
            verdict = gemini([png_part(img), {"text": CHECK.format(name=name.replace("_", " "))}], 0.1)
            if verdict.get("ok") is True:
                return recipe
            feedback = f"A previous attempt was rejected: {str(verdict.get('problem', ''))[:200]}\n"
        except RateLimited:
            raise
        except Exception as e:  # noqa: BLE001
            log(f"drawing {name}: attempt failed: {str(e)[:160]}")
            feedback = f"A previous attempt failed ({str(e)[:100]}).\n"
    return None


def find_photo(name):
    """Free fallback: a real Pexels photo of the object (Pexels licence: free, no attribution needed).
    Only the link is stored; Gemini first checks that the photo really shows the object."""
    key = os.environ.get("PEXELS_API_KEY")
    if not key:
        return None
    r = requests.get("https://api.pexels.com/v1/search", timeout=40, headers={"Authorization": key},
                     params={"query": name.replace("_", " "), "per_page": 6, "orientation": "square"})
    r.raise_for_status()
    for p in r.json().get("photos", []):
        try:
            data = requests.get(p["src"]["medium"], timeout=40).content
            part = {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(data).decode()}}
            v = gemini([part, {"text": PHOTO_CHECK.format(name=name.replace("_", " "))}], 0.1)
            if v.get("ok") is True:
                return {"id": p["id"], "url": p["src"]["large"], "page": p.get("url", ""),
                        "by": p.get("photographer", "")}
        except RateLimited:
            raise
        except Exception:  # noqa: BLE001
            continue
    return None


def draw_object(name):
    """Free ladder: quick drawing -> detailed drawing -> real Pexels photo. Returns an object entry or None.
    No paid service is ever called."""
    recipe = _draw_with(DRAW, name, TRIES) or _draw_with(DRAW_DETAIL, name, 2)
    if recipe:
        return {"recipe": recipe, "source": "learned"}
    photo = None
    try:
        photo = find_photo(name)
    except RateLimited:
        raise
    except Exception as e:  # noqa: BLE001
        log("photo search failed for", name, e)
    return {"photo": photo, "source": "photo"} if photo else None


ALT = """The object "{name}" could not be drawn or found as a photo. Give 3 simpler or more common words for the same
thing that would work as a stock-photo search or a simple icon (e.g. "stethoscope" -> "doctor tool"). Return ONLY JSON:
{{"alternatives": ["...", "...", "..."]}}"""


def fetch(names, rounds=4, budget_s=300, patient=True):
    """ON-DEMAND mode: keep trying until every requested object exists (or rounds / time budget run out).
    Each round tries: drawing -> detailed drawing -> Pexels photo, then retries with simpler alternative words.
    Saves into library.json as soon as an object is found. Returns {name: entry} of what it got."""
    import time
    t0 = time.time()
    d = load()
    got = {}
    todo = [norm(n) for n in names if norm(n)]
    for rnd in range(1, rounds + 1):
        for n in list(todo):
            if time.time() - t0 > budget_s:
                break
            try:
                entry = draw_object(n)
            except RateLimited:
                if not patient:                          # inside a video run: never sit and wait - the nightly library bot does it
                    log("Gemini rate limit - not waiting; the library bot will draw the rest later")
                    todo = [t for t in todo if t in got]
                    break
                log("Gemini rate limit - waiting 60 s")
                time.sleep(60)
                continue
            if not entry:
                try:
                    for alt in (gemini([{"text": ALT.format(name=n.replace("_", " "))}], 0.5).get("alternatives") or [])[:3]:
                        entry = draw_object(norm(alt))
                        if entry:
                            break
                except RateLimited:
                    if patient:
                        time.sleep(60)
                except Exception as e:  # noqa: BLE001
                    log("alternatives failed:", e)
            if entry:
                got[n] = entry
                todo.remove(n)
                log(f"on-demand: got {n} (round {rnd}, {entry.get('source')})")
        if not todo or time.time() - t0 > budget_s:
            break
    if got:
        d = load()                                          # reload: never overwrite changes made meanwhile
        today = dt.date.today().isoformat()
        for n, e in got.items():
            d["objects"][n] = {**e, "added": today}
            d["wanted"].pop(n, None)
        save(d)
    if todo:
        log("on-demand: still missing:", todo)
    return got


def load():
    try:
        d = json.loads(LIB.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        d = {}
    d.setdefault("objects", {})
    d.setdefault("examples", [])
    d.setdefault("wanted", {})
    d.setdefault("attempts", {})
    d["actions"] = ACTIONS
    try:                                                   # objects the video bot asked for but did not find
        w = json.loads((LIB.parent / "wanted.json").read_text(encoding="utf-8"))
        for k, n in w.items():
            if k not in d["objects"]:
                d["wanted"][k] = d["wanted"].get(k, 0) + 5 * int(n)
    except Exception:  # noqa: BLE001
        pass
    for k, v in seed.SEED.items():                      # starter objects always present
        d["objects"].setdefault(k, {"recipe": v, "source": "seed", "added": "seed"})
    return d


def save(d):
    LIB.write_text(json.dumps(d, indent=1), encoding="utf-8")


def run(watch=None, draw=None, find=None):
    """watch/draw/find can be replaced in tests."""
    def _watch(vid):
        try:                                                  # best: Gemini watches the Short itself (slow, sometimes busy)
            return gemini([{"file_data": {"file_uri": f"https://www.youtube.com/watch?v={vid}"}}, {"text": WATCH}],
                          0.2, timeout=150)
        except Exception as e:  # noqa: BLE001
            if vid not in TITLES:
                raise
            log(f"watching {vid} failed ({str(e)[:80]}) - using its title/description instead")
            return gemini([{"text": TEXT_WATCH.format(info=TITLES[vid])}], 0.3)

    watch = watch or _watch
    draw, find = draw or draw_object, find or trending
    import time
    deadline = time.time() + 20 * 60                     # never run past ~20 minutes (workflow limit is 45)
    d = load()
    save(d)                                              # make sure a valid library.json always exists
    ykey = os.environ.get("YOUTUBE_API_KEY", "")
    if find is trending and (not ykey or not keys.have()):
        log("YOUTUBE_API_KEY / GEMINI_API_KEY missing - library unchanged")
        return d
    ids = find(ykey)
    log("trending Shorts:", ids)
    today = dt.date.today().isoformat()
    for vid in ids:
        try:
            info = watch(vid)
        except Exception as e:  # noqa: BLE001
            log("skip", vid, e)
            continue
        for b in (info.get("beats") or [])[:8]:
            ex = {"idea": str(b.get("idea", ""))[:90], "objects": [norm(o) for o in b.get("objects", [])][:6],
                  "motion": str(b.get("motion", ""))[:160], "video": vid, "added": today}
            if ex["idea"] and ex["objects"]:
                d["examples"].append(ex)
        for o in info.get("objects") or []:
            n = norm(o)
            if n and n not in d["objects"]:
                d["wanted"][n] = d["wanted"].get(n, 0) + 1
    d["examples"] = d["examples"][-MAX_EXAMPLES:]
    new = 0
    for n, _ in sorted(d["wanted"].items(), key=lambda kv: -kv[1]):
        if d["attempts"].get(n, 0) >= 12:
            continue
        if time.time() > deadline:
            log("time budget used up - the rest continues in the next run")
            break
        if new >= MAX_NEW or len(d["objects"]) >= MAX_OBJECTS:
            break
        try:
            entry = draw(n)
        except RateLimited:
            log("Gemini free-tier limit reached - the rest continues in the next run (not counted as a failure)")
            break
        if entry:
            d["objects"][n] = {**entry, "added": today}
            del d["wanted"][n]
            new += 1
            log("drew", n)
        else:
            d["attempts"][n] = d["attempts"].get(n, 0) + 1     # real failures only; retried nightly, up to 12 times
            log("could not draw", n, f"(attempt {d['attempts'][n]})")
    save(d)
    log(f"library now has {len(d['objects'])} objects, {len(d['examples'])} staging examples (+{new} new)")
    return d


if __name__ == "__main__":
    try:
        if "--fetch" in sys.argv:                           # python learner.py --fetch "apple,smartphone"
            arg = sys.argv[sys.argv.index("--fetch") + 1] if len(sys.argv) > sys.argv.index("--fetch") + 1 else ""
            if arg.strip():
                fetch([x for x in re.split(r"[,;]", arg) if x.strip()], rounds=6, budget_s=900)
        run()
    except Exception as e:  # noqa: BLE001
        log("failed:", e, "- library unchanged")
    sys.exit(0)

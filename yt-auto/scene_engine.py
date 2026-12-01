"""Scene engine: plays a Gemini 'storyboard' made of library objects, in sync with the spoken words.

A scene's "story" looks like:
  {"objects":[{"id":"a","obj":"apple","x":0.5,"y":0.3,"w":0.18,"label":"Apple"}, ...],
   "actions":[{"id":"a","do":"fall","word":"falls","to":[0.5,0.82]}, ...]}
Every action has a trigger WORD from the narration. edge-tts gives the exact time of each spoken word, so the
picture moves at the moment that word is said. Objects come from library/library.json (drawn icons or free
photos, made by the library bot). An object that is not in the library yet is shown as a clean labelled badge
(never a template swap) and is queued in library/wanted.json so the library bot draws it that night.
"""
import difflib
import io
import json
import math
import re
import sys
from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
LIBDIR = HERE / "library"
sys.path.insert(0, str(LIBDIR))
import shapes  # noqa: E402  (library/shapes.py)
import seed  # noqa: E402  (library/seed.py)

ACTIONS = {  # name: default duration (s)
    "appear": 0.55, "fade": 0.5, "move": 0.9, "fall": 0.95, "rise": 0.9, "grow": 0.7, "shrink": 0.7,
    "spin": 1.0, "pulse": 0.9, "shake": 0.6, "orbit": 99.0, "highlight": 1.1,
}
TRANSIENT = ("pulse", "shake", "highlight")
MAX_OBJECTS, MAX_ACTIONS = 7, 14
BOOST = 1.3
BOOST_PORTRAIT = 1.7          # the vertical picture area is narrow, so objects are drawn larger
_LIB = {}
_SPRITES = {}


def log(*a):
    print("[story]", *a, flush=True)


# ------------------------------------------------------------------ library
def library():
    if not _LIB:
        data = {}
        try:
            data = json.loads((LIBDIR / "library.json").read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            pass
        objs = {k: {"recipe": v} for k, v in seed.SEED.items()}
        objs.update(data.get("objects") or {})
        _LIB["objects"] = objs
        _LIB["examples"] = data.get("examples") or []
    return _LIB


def _norm_name(n):
    return re.sub(r"[^a-z0-9]+", "_", str(n).lower()).strip("_")[:30]


def resolve(name):
    """(library name or None). Exact, then a very close spelling (apples -> apple)."""
    objs = library()["objects"]
    n = _norm_name(name)
    if n in objs:
        return n
    if n.endswith("s") and n[:-1] in objs:
        return n[:-1]
    m = difflib.get_close_matches(n, list(objs), n=1, cutoff=0.86)
    return m[0] if m else None


def record_missing(names):
    path = LIBDIR / "wanted.json"
    try:
        cur = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except Exception:  # noqa: BLE001
        cur = {}
    for n in names:
        cur[n] = cur.get(n, 0) + 1
    try:
        path.write_text(json.dumps(cur, indent=1), encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass


_FETCHED = set()
_TRIGGERED = []


def ensure_objects(missing, scene_id=0):
    """An object is missing while the video is being made -> activate the library bot right now and keep it
    trying until it has the object. Returns the names that are STILL missing (shown as badges meanwhile).
    1) in-process: draw / photo ladder with retries (a few minutes at most), used by THIS video immediately;
    2) if still missing: queue it and start the library-bot workflow to keep trying (it never gives up quickly)."""
    import os
    try:
        import config
        on = getattr(config, "ON_DEMAND_LIBRARY", True)
        budget = getattr(config, "ON_DEMAND_BUDGET_S", 300)
    except Exception:  # noqa: BLE001
        on, budget = True, 300
    missing = [m for m in dict.fromkeys(missing) if m]
    if not missing:
        return []
    still = [m for m in missing if m not in _FETCHED]
    if on and still and os.environ.get("GEMINI_API_KEY"):
        _FETCHED.update(still)
        log(f"scene {scene_id}: missing {still} -> activating the library bot")
        try:
            import learner
            got = learner.fetch(still, rounds=3, budget_s=budget)
            if got:
                _LIB.clear()
                _SPRITES.clear()
        except Exception as e:  # noqa: BLE001
            log("library bot (on demand) failed:", e)
    left = [m for m in missing if resolve(m) is None]
    if left:
        record_missing(left)
        trigger_library_bot(left)
    return left


def trigger_library_bot(names):
    """Starts the library-bot workflow so it keeps trying after this video (needs the Actions token; silent if absent)."""
    import os
    import subprocess
    new = [n for n in names if n not in _TRIGGERED]
    if not new or not os.environ.get("GH_TOKEN"):
        return
    _TRIGGERED.extend(new)
    try:
        r = subprocess.run(["gh", "workflow", "run", "library-bot.yml", "-f", f"objects={','.join(new)}"],
                           capture_output=True, text=True, timeout=60)
        log("library bot started for", new) if r.returncode == 0 else log("could not start library bot:", r.stderr[:150])
    except Exception as e:  # noqa: BLE001
        log("could not start library bot:", e)


def story_prompt():
    """Text that teaches Gemini how to write a storyboard (inserted into the script prompts)."""
    lib = library()
    names = ", ".join(sorted(lib["objects"])[:90])
    ex = lib["examples"][-5:]
    seen = "".join(f'\n    - "{e["idea"]}": {", ".join(e["objects"])} ({e["motion"]})' for e in ex)
    return f"""- "story": a storyboard that SHOWS the real subject of the scene with simple flat 2D pictures and builds up
  while it is spoken. Example for "why does an apple fall?": a tree, an apple on it, a gravity arrow, the ground;
  the apple falls on the word "falls"; the arrow grows on the word "pulls". Format:
  {{"objects":[{{"id":"a","obj":"apple","x":0.5,"y":0.3,"w":0.18,"label":"Apple"}}],
   "actions":[{{"id":"a","do":"fall","word":"falls","to":[0.5,0.85]}}]}}
  Rules (important):
  * Show the actual things the narration talks about, as a small diagram with 3-5 pictures that relate to each other
    (source -> arrow/wave -> receiver, cause -> effect, before -> after). Never one lonely picture.
  * "obj" must be EXACTLY the thing you mean. NEVER substitute a different object because it is in the list
    (wrong: battery used for a microphone, water_drop used for a sound wave, bolt used for "physics").
    If the exact thing is not in the list, write its true name in lowercase_snake (e.g. "noise_cancelling_headphones");
    it will be drawn automatically within minutes. The label must be the same thing as obj.
  * Library objects you can use ONLY when they are exactly right: {names}.
    Waves: sine_wave (blue), sine_wave_red (the opposite wave), flat_line (a cancelled wave). Combine them with
    plus, minus and arrow_right to explain ideas. Do not use "ground" unless something falls onto it.
  * x,y are 0..1 inside the picture area (0,0 top-left, 1,1 bottom-right). "w" is the object's width as a fraction
    of the picture width (0.15-0.4). Keep objects apart in a clear left-to-right or top-to-bottom flow; do not overlap.
  * "do": appear, fade, move (with "to":[x,y]), fall (with "to":[x,y]), rise, grow, shrink, spin, pulse, shake,
    highlight, orbit (with "around":"<object id>"). Every object needs an "appear" action. The FIRST object must appear
    on one of the first three words of the scene.
  * "word": EXACTLY one word that appears in that scene's narration; the action happens when that word is spoken.
    List actions in the order the words are spoken. Show nothing the narration does not mention.
  * Still include "visual" as a backup.{(chr(10) + '  Staging used by currently trending Shorts (for inspiration only):' + seen) if seen else ''}"""


# ------------------------------------------------------------------ sprites
def _badge(name, w, h):
    from animations import font  # lazy: animations imports this module
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 0, w - 1, h - 1], radius=int(min(w, h) * 0.22), fill=(30, 40, 70, 235),
                        outline=(120, 190, 255, 255), width=max(2, w // 40))
    txt = name.replace("_", " ")
    size = h * 0.34
    while size > 10:
        f = font(size, txt)
        if d.textlength(txt, font=f) <= w * 0.86:
            break
        size *= 0.9
    d.text((w / 2, h / 2), txt, font=font(size, txt), fill=(255, 255, 255, 255), anchor="mm")
    return im


def _photo(entry, w, h):
    ph = entry.get("photo")
    if not ph:
        return None
    path = LIBDIR / "photos" / f"{ph['id']}.jpg"
    try:
        if not path.exists():
            import requests
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(requests.get(ph["url"], timeout=40).content)
        im = Image.open(path).convert("RGB")
    except Exception as e:  # noqa: BLE001
        log("photo unavailable:", e)
        return None
    s = min(im.size)
    im = im.crop(((im.width - s) // 2, (im.height - s) // 2, (im.width + s) // 2, (im.height + s) // 2))
    im = im.resize((w, h), Image.LANCZOS).convert("RGBA")
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, w - 1, h - 1], radius=int(min(w, h) * 0.12), fill=255)
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    out.paste(im, (0, 0), mask)
    ImageDraw.Draw(out).rounded_rectangle([0, 0, w - 1, h - 1], radius=int(min(w, h) * 0.12),
                                          outline=(255, 255, 255, 255), width=max(3, w // 50))
    return out


_TIGHT = {}


def _tight(name):
    """The object's picture cropped to its visible part (so a thin wave is wide-and-flat, a microphone tall)."""
    if name not in _TIGHT:
        base = shapes.render(library()["objects"][name]["recipe"], 512)
        bb = base.getchannel("A").getbbox()
        if bb:
            m = 6
            bb = (max(0, bb[0] - m), max(0, bb[1] - m), min(512, bb[2] + m), min(512, bb[3] + m))
            base = base.crop(bb)
        _TIGHT[name] = base
    return _TIGHT[name]


def aspect(name):
    """height / width of the object as drawn."""
    try:
        if name and library()["objects"][name].get("recipe"):
            im = _tight(name)
            return min(max(im.height / im.width, 0.25), 3.0)
    except Exception:  # noqa: BLE001
        pass
    return 1.0 if name else 0.6


def sprite(name, label, w, h):
    """RGBA picture of the object at w x h pixels (cached)."""
    key = (name, label if name is None else "", w, h)
    if key in _SPRITES:
        return _SPRITES[key]
    im = None
    if name:
        entry = library()["objects"][name]
        if entry.get("recipe"):
            try:
                im = _tight(name).resize((w, h), Image.LANCZOS)
            except Exception as e:  # noqa: BLE001
                log("bad recipe", name, e)
        if im is None:
            im = _photo(entry, w, h)
    if im is None:
        im = _badge(label or name or "?", w, h)
    if len(_SPRITES) > 200:
        _SPRITES.clear()
    _SPRITES[key] = im
    return im


# ------------------------------------------------------------------ timing
def _wn(w):
    return re.sub(r"[^\w]", "", str(w).lower(), flags=re.U)


def _find_word(words, target, start_idx):
    t = _wn(target)
    if not t:
        return None
    def hit(w):
        w = _wn(w)
        return w == t or (len(t) >= 4 and len(w) >= 4 and (w.startswith(t[:4]) and t.startswith(w[:4])))
    for rng in (range(start_idx, len(words)), range(0, start_idx)):
        for i in rng:
            if hit(words[i][2]):
                return i
    return None


def _declutter(objs, portrait):
    """Pushes overlapping objects apart (initial positions) and shrinks them a little if there is no room."""
    R = 1.27 if portrait else 2.26                              # stage width / stage height
    items = [o for o in objs if o["w"] < 0.9]
    boost = BOOST_PORTRAIT if portrait else BOOST

    def size(o):
        w = max(o["w"] * boost, 0.17) if o["name"] is None else o["w"] * boost
        h = (o["h"] if o["h"] else w * R * aspect(o["name"])) + (0.13 if o["label"] else 0.0)
        return w, min(h, 1.0)

    for shrink_round in range(4):
        for _ in range(150):
            moved = False
            for i, a in enumerate(items):
                for b in items[i + 1:]:
                    (wa, ha), (wb, hb) = size(a), size(b)
                    dx, dy = b["x"] - a["x"], b["y"] - a["y"]
                    ox, oy = (wa + wb) / 2 * 0.98 - abs(dx), (ha + hb) / 2 * 0.98 - abs(dy)
                    if ox > 0 and oy > 0:
                        moved = True
                        if ox < oy:
                            d = ox / 2 + 0.002
                            a["x"] -= d * (1 if dx >= 0 else -1)
                            b["x"] += d * (1 if dx >= 0 else -1)
                        else:
                            d = oy / 2 + 0.002
                            a["y"] -= d * (1 if dy >= 0 else -1)
                            b["y"] += d * (1 if dy >= 0 else -1)
                        for o in (a, b):
                            w, h = size(o)
                            o["x"] = min(max(o["x"], w / 2), 1 - w / 2)
                            o["y"] = min(max(o["y"], h / 2), 1 - h / 2)
            if not moved:
                return
        for o in items:                                            # still crowded: make everything a bit smaller
            o["w"] *= 0.9


def prepare(story, words, duration, portrait, scene_id=0):
    """Validates a storyboard and turns trigger words into times. Returns a prepared dict or None."""
    try:
        if not isinstance(story, dict):
            return None
        objs, ids, missing = [], {}, []
        has_fall = any(str(x.get("do", "")).lower() == "fall" for x in (story.get("actions") or []) if isinstance(x, dict))
        for o in (story.get("objects") or [])[:MAX_OBJECTS]:
            oid = str(o.get("id") or f"o{len(objs)}")
            raw = str(o.get("obj") or "")
            if not raw or oid in ids:
                continue
            name = resolve(raw)
            if name == "ground" and not has_fall:                  # a floor with nothing falling onto it means nothing
                continue
            if name is None:
                missing.append(_norm_name(raw))
            label = str(o.get("label") or "")[:18]
            if name is None and not label:
                label = raw.replace("_", " ").title()[:18]
            x = min(max(float(o.get("x", 0.5)), 0.0), 1.0)
            y = min(max(float(o.get("y", 0.5)), 0.0), 1.0)
            w = min(max(float(o.get("w", 0.22)), 0.06), 1.0)
            h = o.get("h")
            h = min(max(float(h), 0.05), 1.0) if h is not None else None
            ids[oid] = len(objs)
            objs.append(dict(id=oid, name=name, _raw=raw, label=label, x=x, y=y, w=w, h=h, acts=[], appear=False,
                             show_label=bool(o.get("label"))))
        if len(objs) < 1:
            return None
        if missing:
            ensure_objects(missing, scene_id)                      # activates the library bot; may add objects now
            for o in objs:
                if o["name"] is None:
                    o["name"] = resolve(o["_raw"])
            still = [o["_raw"] for o in objs if o["name"] is None]
            if still:
                log(f"scene {scene_id}: not in library yet (shown as badges, queued to draw): {still}")
        n_words = len(words)
        cursor, acts, even = 0, [], 0
        raw_acts = [a for a in (story.get("actions") or []) if isinstance(a, dict)][:MAX_ACTIONS]
        for k, a in enumerate(raw_acts):
            oid, do = str(a.get("id")), str(a.get("do", "")).lower()
            if oid not in ids or do not in ACTIONS:
                continue
            if n_words:
                i = _find_word(words, a.get("word"), cursor)
                if i is None:                                  # no such word: use the next word in order
                    i = min(cursor + 1, n_words - 1) if k else 0
                    log(f"scene {scene_id}: word {a.get('word')!r} not in narration, retimed to {words[i][2]!r}")
                cursor = i
                t = max(0.0, words[i][0] - 0.05)
            else:
                t = duration * (k + 1) / (len(raw_acts) + 1)
            t = min(t, max(0.0, duration - 0.6))
            tgt = a.get("to")
            to = None
            if isinstance(tgt, (list, tuple)) and len(tgt) == 2:
                try:
                    to = (min(max(float(tgt[0]), 0.0), 1.0), min(max(float(tgt[1]), 0.0), 1.0))
                except Exception:  # noqa: BLE001
                    to = None
            ar = ids.get(str(a.get("around")))
            acts.append(dict(obj=ids[oid], do=do, t=t, to=to, around=ar,
                             dur=min(max(float(a.get("dur") or ACTIONS[do]), 0.2), 99.0),
                             by=float(a.get("by") or 0) or None))
            log(f"scene {scene_id}: {do}({oid}) on {a.get('word')!r} at {t:.2f}s")
        # a scene must never start empty: the first object appears within the first moments
        appears = [x["t"] for x in acts if x["do"] == "appear"]
        if appears and min(appears) > 0.8 and objs:
            acts = [x for x in acts if not (x["obj"] == 0 and x["do"] == "appear")]
            acts.append(dict(obj=0, do="appear", t=0.3, to=None, around=None, dur=ACTIONS["appear"], by=None))
            log(f"scene {scene_id}: first object shown at 0.3 s (scene must not start empty)")
        for a in acts:
            objs[a["obj"]]["acts"].append(a)
            if a["do"] == "appear":
                objs[a["obj"]]["appear"] = True
        for o in objs:
            o["acts"].sort(key=lambda a: a["t"])
        _declutter(objs, portrait)
        return dict(objs=objs, portrait=bool(portrait), duration=duration)
    except Exception as e:  # noqa: BLE001
        log(f"scene {scene_id}: storyboard rejected ({e})")
        return None


# ------------------------------------------------------------------ animation
def _ease_io(p):
    p = min(max(p, 0.0), 1.0)
    return p * p * (3 - 2 * p)


def _ease_out(p):
    p = min(max(p, 0.0), 1.0)
    return 1 - (1 - p) ** 3


def _back(p):
    p = min(max(p, 0.0), 1.0)
    c = 1.70158
    return 1 + (c + 1) * (p - 1) ** 3 + c * (p - 1) ** 2


def _state_of(o, now, others):
    """Position/scale/rotation/alpha of one object at time `now` (seconds)."""
    s = dict(x=o["x"], y=o["y"], sc=1.0, rot=0.0, alpha=0.0 if o["appear"] else 1.0, glow=0.0, dx=0.0, orbit=None)
    for a in o["acts"]:
        if now < a["t"]:
            break
        p = min(1.0, (now - a["t"]) / a["dur"]) if a["dur"] < 90 else 1.0
        do = a["do"]
        if do == "appear":
            s["alpha"] = _ease_out(p / 0.8)
            s["sc"] = 0.55 + 0.45 * _back(p)
        elif do == "fade":
            s["alpha"] = 1 - _ease_io(p)
        elif do in ("move", "rise"):
            tx, ty = a["to"] or (s["x"], s["y"] - (0.25 if do == "rise" else 0))
            f = _ease_io(p) if do == "move" else _ease_out(p)
            if p < 1:
                a.setdefault("_from", (s["x"], s["y"]))
                fx, fy = a["_from"]
                s["x"], s["y"] = fx + (tx - fx) * f, fy + (ty - fy) * f
            else:
                s["x"], s["y"] = tx, ty
            s["orbit"] = None
        elif do == "fall":
            tx, ty = a["to"] or (s["x"], min(0.85, s["y"] + 0.4))
            fx, fy = a.setdefault("_from", (s["x"], s["y"]))
            if p < 0.78:
                f = (p / 0.78) ** 2
                bounce = 0.0
            else:
                f = 1.0
                bounce = 0.07 * abs(ty - fy) * math.sin(math.pi * (p - 0.78) / 0.22)
            s["x"], s["y"] = fx + (tx - fx) * f, fy + (ty - fy) * f - bounce
            s["orbit"] = None
        elif do == "grow":
            s["sc"] *= 1 + ((a["by"] or 1.5) - 1) * _ease_io(p)
        elif do == "shrink":
            s["sc"] *= 1 - (1 - (a["by"] or 0.6)) * _ease_io(p)
        elif do == "spin":
            s["rot"] += 360 * _ease_io(p)
        elif do == "orbit" and a["around"] is not None:
            s["orbit"] = (a["around"], None, a["t"], 0.0)
        elif do == "pulse" and p < 1:
            s["sc"] *= 1 + 0.2 * math.sin(math.pi * p * 2) ** 2 * (1 if p < 1 else 0)
        elif do == "shake" and p < 1:
            s["dx"] += 0.015 * math.sin(p * 40) * (1 - p)
        elif do == "highlight" and p < 1:
            s["glow"] = max(s["glow"], math.sin(math.pi * p))
    if s["orbit"] and others is not None:
        j, _, t0, a0 = s["orbit"]
        cx, cy = others(j, now)
        rx = (others.w(j) + others.w(o["i"])) * 0.5 * 1.7             # clear of the centre object
        ry = min(rx * others.ratio * 0.75, 0.42)
        ang = a0 + (now - t0) * 2 * math.pi / 3.2
        s["x"] = cx + rx * math.cos(ang)
        s["y"] = cy + ry * math.sin(ang)
    return s


def draw(c, prep, now, S):
    """Draws all objects at time `now` onto Ctx `c` (supersampled by S)."""
    portrait = prep["portrait"]
    sx0, sx1 = (0.05, 0.95) if portrait else (0.08, 0.92)
    sy0, sy1 = (0.20, 0.60) if portrait else (0.20, 0.86)
    SW, SH = (sx1 - sx0) * c.W, (sy1 - sy0) * c.H
    objs = prep["objs"]
    centres = {a["around"] for o in objs for a in o["acts"] if a["do"] == "orbit" and a["around"] is not None}

    def eff_w(i):
        o = objs[i]
        ow = o["w"] if o["w"] >= 0.9 else o["w"] * (BOOST_PORTRAIT if portrait else BOOST)   # (not the wide ground)
        if o["name"] is None:
            ow = max(ow, 0.17)
        if i in centres:                                      # an orbited object must leave room to orbit
            ow = min(ow, 0.42 * SH / SW)
        return ow

    class Centre:
        ratio = SW / SH

        def __call__(self, j, t):
            st = _state_of(objs[j], t, None)
            return st["x"], st["y"]

        def w(self, j):
            return eff_w(j)

    centre = Centre()
    for i, o in enumerate(objs):
        o["i"] = i

    for i, o in enumerate(objs):
        st = _state_of(o, now, centre)
        if st["alpha"] <= 0.01:
            continue
        ow = eff_w(i)
        w_f = ow * SW * st["sc"]
        h_f = (o["h"] * SH * st["sc"]) if o["h"] else w_f * aspect(o["name"])
        k = min(1.0, 0.62 * SH / max(h_f, 1.0), 1.05 * SW / max(w_f, 1.0)) if not o["h"] else 1.0   # tall things fit the stage
        w_px, h_px = max(8, int(w_f * k)), max(8, int(h_f * k))
        base = sprite(o["name"], o["label"], int(w_px * S), int(h_px * S))
        bb = base.getchannel("A").getbbox() or (0, 0, base.width, base.height)
        bot = (bb[3] - base.height / 2) / S                  # visible bottom of the picture, relative to centre
        im = base
        if st["rot"] % 360:
            im = base.rotate(-st["rot"], resample=Image.BICUBIC, expand=True)
        if st["alpha"] < 0.99:
            a = im.getchannel("A").point(lambda v: int(v * st["alpha"]))
            im = im.copy()
            im.putalpha(a)
        cx = (sx0 + (st["x"] + st["dx"]) * (sx1 - sx0)) * c.W
        cy = (sy0 + st["y"] * (sy1 - sy0)) * c.H
        half_w, half_h = w_px / 2, h_px / 2                           # keep inside the picture area
        cx = min(max(cx, sx0 * c.W + half_w * 0.6), sx1 * c.W - half_w * 0.6)
        cy = min(max(cy, sy0 * c.H + half_h * 0.6), sy1 * c.H)
        if st["glow"] > 0.02:                                         # soft highlight panel behind the object
            vx0, vy0 = cx + (bb[0] - base.width / 2) / S, cy + (bb[1] - base.height / 2) / S
            vx1, vy1 = cx + (bb[2] - base.width / 2) / S, cy + bot
            g = c.u * 0.03
            c.rrect(vx0 - g, vy0 - g, vx1 + g, vy1 + g, g * 1.5, (255, 235, 140, int(60 * st["glow"])),
                    outline=(255, 225, 120, int(200 * st["glow"])), width=max(1.5, c.u * 0.004))
        if o["name"] != "ground" and o["w"] < 0.9:                    # soft contact shadow
            c.d.ellipse([(cx - w_px * 0.3) * S, (cy + bot - h_px * 0.02) * S, (cx + w_px * 0.3) * S, (cy + bot + h_px * 0.04) * S],
                        fill=(0, 0, 0, int(55 * st["alpha"])))
        c.img.paste(im, (int(cx * S - im.width / 2), int(cy * S - im.height / 2)), im)
        if o["show_label"] and o["label"] and st["alpha"] > 0.5:
            c.text(cx, cy + bot + c.u * 0.04, o["label"], c.u * 0.034, maxw=w_px * 1.6 + c.u * 0.1, maxlines=1)
        c.d = ImageDraw.Draw(c.img, "RGBA")

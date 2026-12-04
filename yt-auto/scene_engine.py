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
    "flatten": 1.4,                      # a wave shrinks to a flat line (cancelling)
    "connect": 0.9, "flow": 99.0,        # link actions: need "target" (another object id)
}
LINK_ACTIONS = ("connect", "flow")
TRANSIENT = ("pulse", "shake", "highlight")
MAX_OBJECTS, MAX_ACTIONS = 7, 22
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
        if _rama_mode():          # the Ramayana cast always wins over learned look-alikes (e.g. "ram" = computer memory)
            for k, v in (getattr(seed, "_RAMA", None) or {}).items():
                objs[k] = {"recipe": v}
        _LIB["objects"] = objs
        _LIB["examples"] = data.get("examples") or []
    return _LIB


def _rama_mode():
    try:
        import config
        return getattr(config, "CONTENT_MODE", "") == "ramayana"
    except Exception:  # noqa: BLE001
        return False


def _norm_name(n):
    return re.sub(r"[^a-z0-9]+", "_", str(n).lower()).strip("_")[:30]


# Gemini often uses another word for something the library already has
ALIASES = {
    "turbocharger": "turbo", "turbine": "turbo", "supercharger": "turbo", "compressor": "turbo", "turbo_charger": "turbo",
    "hatchback": "car", "sedan": "car", "suv": "car", "muscle_car": "car", "sports_car": "car", "race_car": "car",
    "vehicle": "car", "automobile": "car", "supercar": "car", "f1_car": "car", "truck": "car",
    "tire": "tyre", "wheel": "tyre", "tires": "tyre", "tyres": "tyre",
    "fire": "flame", "fireball": "flame", "explosion": "flame", "combustion": "flame",
    "fan": "cpu_fan", "propeller": "cpu_fan", "compressor_fan": "cpu_fan", "cooling_fan": "cpu_fan",
    "graphics_card": "gpu", "video_card": "gpu", "gamepad": "controller", "game_controller": "controller", "joystick": "controller",
    "pc": "monitor", "screen": "monitor", "display": "monitor", "tv": "monitor", "computer_screen": "monitor",
    "wifi_router": "router", "modem": "router", "game_server": "server", "data_center": "server", "database": "server",
    "headset": "headphones", "earphones": "headphones", "earbuds": "headphones",
    "usb": "usb_cable", "cable": "usb_cable", "wire": "usb_cable", "plug": "charger", "adapter": "charger",
    "hard_drive": "ssd", "hdd": "ssd", "storage": "ssd", "memory": "ram", "processor": "chip", "cpu": "chip",
    "3d_model": "cube_3d", "cube": "cube_3d", "mesh": "wireframe_sphere", "wireframe": "wireframe_sphere", "pixels": "pixel_grid",
    "target": "crosshair", "aim": "crosshair", "speedometer_gauge": "speedometer", "gauge": "speedometer",
    "road_surface": "road", "highway": "road", "street": "road", "smoke": "cloud", "exhaust_gas": "cloud", "exhaust": "cloud",
    "air": "cloud", "oxygen": "cloud", "gas": "cloud", "steering": "steering_wheel", "brake": "brake_disc",
    "drone_quadcopter": "drone", "quadcopter": "drone", "vr": "vr_headset", "vr_goggles": "vr_headset",
    "signal": "signal_bars", "network": "signal_bars", "internet": "wifi", "lag": "clock", "delay": "clock", "timer": "clock",
}


ALIASES.update({
    "shri_ram": "ram", "rama": "ram", "lord_ram": "ram", "shree_ram": "ram", "raghav": "ram", "prince_ram": "ram",
    "laxman": "lakshman", "lakshmana": "lakshman", "lakhan": "lakshman",
    "seeta": "sita", "janaki": "sita", "mata_sita": "sita",
    "bajrangbali": "hanuman", "hanumanji": "hanuman", "vanara": "hanuman", "monkey": "hanuman", "hanuman_ji": "hanuman",
    "dashanan": "ravana", "ravan": "ravana", "ten_headed_ravana": "ravana", "demon_king": "ravana",
    "golden_lanka": "lanka", "lanka_city": "lanka", "fortress": "lanka", "palace": "ayodhya", "kingdom": "ayodhya",
    "ayodhya_palace": "ayodhya", "kutiya": "hut", "cottage": "hut", "ashram": "hut", "tent": "hut",
    "bow_and_arrow": "bow", "dhanush": "bow", "shiv_dhanush": "bow", "ban": "arrow", "arrows": "arrow",
    "swarna_mriga": "golden_deer", "deer": "golden_deer", "maricha": "golden_deer", "mace": "gada",
    "eagle": "jatayu", "vulture": "jatayu", "bird": "jatayu", "signet_ring": "ring", "ram_ring": "ring",
    "mountain": "sanjeevani_mountain", "dronagiri": "sanjeevani_mountain", "sanjeevani": "sanjeevani_mountain",
    "singhasan": "throne", "oil_lamp": "diya", "lamp": "diya", "deepak": "diya", "kamal": "lotus",
    "rishi": "sage", "guru": "sage", "vashishtha": "sage", "vishwamitra": "sage", "sage_vishwamitra": "sage",
    "angada": "angad", "angad_ji": "angad", "baali": "vali", "bali": "vali", "sugreeva": "sugriv", "sugriva": "sugriv",
    "jambvan": "jambavan", "jambavant": "jambavan", "bear": "jambavan", "kumbhkaran": "kumbhakarna", "kumbhkarna": "kumbhakarna",
    "naav": "boat", "ship": "boat", "jungle": "forest", "woods": "forest", "vanvas": "forest", "tara": "star", "stars": "star",
})


def resolve(name):
    """(library name or None). Exact, a known synonym, then a very close spelling (apples -> apple)."""
    objs = library()["objects"]
    n = _norm_name(name)
    if n in objs:
        return n
    if n in ALIASES and ALIASES[n] in objs:
        return ALIASES[n]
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


_OD_SPENT = [0.0]          # seconds already spent on on-demand drawing in this run
_OD_COUNT = [0]


def ensure_objects(missing, scene_id=0):
    """An object is missing while the video is being made -> activate the library bot right now and keep it
    trying until it has the object. Returns the names that are STILL missing (shown as badges meanwhile).
    1) in-process: draw / photo ladder with retries (a few minutes at most), used by THIS video immediately;
    2) if still missing: queue it and start the library-bot workflow to keep trying (it never gives up quickly)."""
    import os
    try:
        import config
        on = getattr(config, "ON_DEMAND_LIBRARY", True)
        budget = getattr(config, "ON_DEMAND_BUDGET_S", 150)
        cap = getattr(config, "ON_DEMAND_MAX", 4)
    except Exception:  # noqa: BLE001
        on, budget, cap = True, 150, 4
    missing = [m for m in dict.fromkeys(missing) if m]
    if not missing:
        return []
    still = [m for m in missing if m not in _FETCHED]
    left_s = budget - _OD_SPENT[0]
    room = max(0, cap - _OD_COUNT[0])
    if on and still and _keys_have() and left_s > 20 and room > 0:
        still = still[:room]
        _FETCHED.update(still)
        _OD_COUNT[0] += len(still)
        log(f"scene {scene_id}: missing {still} -> activating the library bot ({int(left_s)} s left of this run's budget)")
        import time as _t
        _t0 = _t.time()
        try:
            import learner
            got = learner.fetch(still, rounds=2, budget_s=left_s, patient=False)
            if got:
                _LIB.clear()
                _SPRITES.clear()
                _TIGHT.clear()
                _GLOWS.clear()
        except Exception as e:  # noqa: BLE001
            log("library bot (on demand) failed:", e)
        _OD_SPENT[0] += _t.time() - _t0
    elif on and still:
        log(f"scene {scene_id}: {still} queued for the nightly library bot (this run's drawing budget is used up)")
    left = [m for m in missing if resolve(m) is None]
    if left:
        record_missing(left)
        trigger_library_bot(left)
    return left


def _keys_have():
    import keys
    return keys.have()


def trigger_library_bot(names):
    """Starts the library-bot workflow so it keeps trying after this video (needs the Actions token; silent if absent)."""
    import os
    import subprocess
    new = [n for n in names if n not in _TRIGGERED]
    if not new or not os.environ.get("GH_TOKEN"):
        return
    _TRIGGERED.extend(new)
    try:
        r = None
        for wf in ("library.yml", "library-bot.yml", "library-bot"):      # the file name differs between repos
            r = subprocess.run(["gh", "workflow", "run", wf, "-f", f"objects={','.join(new)}"],
                               capture_output=True, text=True, timeout=60)
            if r.returncode == 0:
                break
        log("library bot started for", new) if r.returncode == 0 else log("could not start library bot:", r.stderr[:150])
    except Exception as e:  # noqa: BLE001
        log("could not start library bot:", e)


def object_names(limit=400):
    return ", ".join(sorted(library()["objects"])[:limit])


_RAMA_HINT = """
RAMAYANA MODE: the scene is a moment of the Ramayana acted out like a folk-puppet play. Use the cast by exact name:
ram, sita, lakshman, hanuman, ravana, jatayu, sage, angad, vali, sugriv, jambavan, kumbhakarna; places and props: ayodhya, lanka, hut, forest, throne, boat, bow, arrow, golden_deer,
gada, ring, sanjeevani_mountain, diya, lotus, flame, moon, sun, star. Rules: show the CHARACTER the narration names (w 0.28-0.42, y 0.55-0.7);
put a place or backdrop behind/above them (w 0.4-0.6, y 0.25-0.4); moon/star/diya small and high; use move/fall/rise/grow/shake/highlight for the
action (an arrow flies with move, the golden deer moves away, Hanuman grows with "grow", a flame pulses) and connect/flow for glances, blessings or
carrying. Never draw a character that is not named in the narration.
Example, narration "Sita ne door se sunehri hiran dekha aur Ram se use laane ko kaha":
{"objects":[{"id":"h","obj":"hut","x":0.3,"y":0.35,"w":0.4,"label":"Kutiya"},{"id":"s","obj":"sita","x":0.3,"y":0.68,"w":0.3,"label":"Sita"},
{"id":"d","obj":"golden_deer","x":0.8,"y":0.45,"w":0.25,"label":"Golden deer"},{"id":"r","obj":"ram","x":0.62,"y":0.68,"w":0.3,"label":"Ram"}],
"actions":[{"id":"h","do":"appear","word":"Sita"},{"id":"s","do":"appear","word":"Sita"},{"id":"d","do":"appear","word":"sunehri"},{"id":"d","do":"move","word":"dekha","to":[0.82,0.4]},
{"id":"r","do":"appear","word":"Ram"},{"id":"s","do":"connect","word":"kaha","target":"r"},{"id":"d","do":"highlight","word":"laane"}]}
"""


def story_prompt():
    """Rules + examples that teach Gemini how to write a storyboard (used by director.py)."""
    lib = library()
    names = object_names()
    ex = lib["examples"][-4:]
    seen = "".join(f'\n    - "{e["idea"]}": {", ".join(e["objects"])} ({e["motion"]})' for e in ex)
    return f"""A storyboard shows the real subject of ONE scene as a small animated diagram made of simple flat 2D pictures, and
it plays in sync with the narration: every action happens at the moment its trigger word is spoken.
Format: {{"objects":[{{"id","obj","x","y","w","label"}}], "actions":[{{"id","do","word", ...}}]}}
Rules (important):
* 3-6 objects that relate to each other (source -> link -> receiver, cause -> effect, before -> after). Never one lonely picture.
* Besides each object's "appear", add at least 3 motion actions that SHOW the idea, not decorate it.
* "obj" must be EXACTLY the thing meant. NEVER substitute a different object because it is in the list (wrong: battery for a
  microphone, gear for "spring", chip for "subscribe"). If the exact thing is not in the list, write its true name in
  lowercase_snake (e.g. "noise_cancelling_headphones", "anode"); it is drawn automatically within minutes. "label" = the same thing.
  For a pure idea with no picture (subscribe, like, thanks) use a heart, person or book, or a short text badge name.
* Library objects, use ONLY when exactly right: {names}.
  Waves: sine_wave (blue, travels by itself), sine_wave_red (the opposite wave). Use plus, minus and arrow_right for ideas.
  Do not use "ground" unless something falls onto it.
* x,y are 0..1 inside the picture area (0,0 top-left, 1,1 bottom-right). "w" = object width as a fraction of the picture width
  (0.15-0.4). Spread objects in a clear left-to-right or top-to-bottom flow with gaps; never stack them.
* "do": appear, fade, move (+"to":[x,y]), fall (+"to":[x,y]), rise, grow, shrink, spin, pulse, shake, highlight,
  orbit (+"around":"<id>"), flatten (a wave becomes a flat line), connect (+"target":"<id>": an arrow draws itself from this
  object to the target), flow (+"target":"<id>": glowing particles stream from this object to the target).
* Every object needs an "appear". The FIRST object must appear on one of the first three words of the scene.
* "word": EXACTLY one word of that scene's narration, spelled as written. List actions in the order the words are spoken.
* Show only what the narration says, step by step, building the picture up.
Example, narration "Apple tree se girta hai kyunki gravity usse neeche kheenchti hai":
{{"objects":[{{"id":"t","obj":"tree","x":0.3,"y":0.5,"w":0.35,"label":"Tree"}},{{"id":"a","obj":"apple","x":0.38,"y":0.35,"w":0.1,"label":"Apple"}},
 {{"id":"e","obj":"earth","x":0.8,"y":0.8,"w":0.25,"label":"Earth"}},{{"id":"g","obj":"arrow_down","x":0.62,"y":0.45,"w":0.1,"label":"Gravity"}}],
 "actions":[{{"id":"t","do":"appear","word":"Apple"}},{{"id":"a","do":"appear","word":"tree"}},{{"id":"a","do":"fall","word":"girta","to":[0.38,0.82]}},
 {{"id":"e","do":"appear","word":"gravity"}},{{"id":"g","do":"appear","word":"gravity"}},{{"id":"g","do":"pulse","word":"neeche"}},{{"id":"e","do":"connect","word":"kheenchti","target":"a"}}]}}
Example, narration "Mic bahar ki awaaz pakadta hai, chip ulti wave banati hai aur dono cancel ho jaati hain":
{{"objects":[{{"id":"m","obj":"microphone","x":0.12,"y":0.5,"w":0.16,"label":"Mic"}},{{"id":"n","obj":"sine_wave","x":0.38,"y":0.22,"w":0.3,"label":"Noise"}},
 {{"id":"c","obj":"chip","x":0.45,"y":0.55,"w":0.2,"label":"Chip"}},{{"id":"r","obj":"sine_wave_red","x":0.45,"y":0.88,"w":0.3,"label":"Anti-noise"}},
 {{"id":"s","obj":"speaker","x":0.88,"y":0.55,"w":0.18,"label":"Speaker"}}],
 "actions":[{{"id":"m","do":"appear","word":"Mic"}},{{"id":"n","do":"appear","word":"awaaz"}},{{"id":"m","do":"flow","word":"pakadta","target":"c"}},
 {{"id":"c","do":"appear","word":"chip"}},{{"id":"r","do":"appear","word":"ulti"}},{{"id":"c","do":"flow","word":"banati","target":"s"}},
 {{"id":"s","do":"appear","word":"dono"}},{{"id":"n","do":"flatten","word":"cancel"}},{{"id":"r","do":"flatten","word":"cancel"}},{{"id":"s","do":"highlight","word":"hain"}}]}}
Example, narration "Engine ki exhaust gas turbo ko ghumati hai aur turbo zyada hawa wapas engine mein dhakelta hai":
{{"objects":[{{"id":"e","obj":"engine","x":0.18,"y":0.5,"w":0.28,"label":"Engine"}},{{"id":"t","obj":"turbo","x":0.7,"y":0.5,"w":0.26,"label":"Turbo"}}],
 "actions":[{{"id":"e","do":"appear","word":"Engine"}},{{"id":"t","do":"appear","word":"turbo"}},{{"id":"e","do":"flow","word":"exhaust","target":"t"}},
 {{"id":"t","do":"spin","word":"ghumati"}},{{"id":"t","do":"flow","word":"dhakelta","target":"e"}},{{"id":"e","do":"highlight","word":"engine"}}]}}{(chr(10) + 'Staging used by currently trending Shorts (inspiration only):' + seen) if seen else ''}{_RAMA_HINT if _rama_mode() else ''}"""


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
            from urllib.parse import urlparse
            u = urlparse(str(ph["url"]))
            if u.scheme != "https" or not (u.hostname or "").endswith("pexels.com"):
                raise ValueError("photo link is not a Pexels https link")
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
    if len(_SPRITES) > 500:
        _SPRITES.clear()
        _GLOWS.clear()
    _SPRITES[key] = im
    return im


_GLOWS = {}


def _glow_of(key, base):
    """Soft coloured halo behind an object (cached with the sprite)."""
    if key in _GLOWS:
        return _GLOWS[key]
    from PIL import ImageFilter
    import numpy as np
    pad = int(max(base.width, base.height) * 0.28)
    a = Image.new("L", (base.width + 2 * pad, base.height + 2 * pad), 0)
    a.paste(base.getchannel("A"), (pad, pad))
    arr = np.asarray(base).astype(np.float32)
    m = arr[..., 3] > 128
    col = tuple(int(v) for v in (arr[m][:, :3].mean(axis=0) if m.any() else (120, 190, 255)))
    col = tuple(min(255, int(v * 1.15 + 25)) for v in col)
    a = a.filter(ImageFilter.GaussianBlur(pad * 0.55)).point(lambda v: int(v * 0.55))
    g = Image.new("RGBA", a.size, col + (0,))
    g.putalpha(a)
    if len(_GLOWS) > 300:
        _GLOWS.clear()
    _GLOWS[key] = (g, pad)
    return _GLOWS[key]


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
    R = 0.98 if portrait else 2.26                              # stage width / stage height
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


def _portrait_layout(objs, acts, scene_id=0):
    """Gemini lays a left-to-right flow out for a wide picture. On a tall Short that squeezes 3-5 objects into one row,
    so a wide flow is turned into a top-to-bottom zigzag (positions AND move/fall targets use the same mapping)."""
    mov = [o for o in objs if o["w"] < 0.9]
    if len(mov) < 2:
        return
    xs, ys = [o["x"] for o in mov], [o["y"] for o in mov]
    xr, yr = max(xs) - min(xs), max(ys) - min(ys)
    if xr < 0.35 or xr < 1.0 * yr:
        return
    xmin, ymid = min(xs), (max(ys) + min(ys)) / 2

    def M(x, y):
        t = (x - xmin) / xr
        return min(max(0.5 + (y - ymid) * 0.9, 0.2), 0.8), 0.26 + min(max(t, 0.0), 1.0) * 0.60

    for k, o in enumerate(sorted(mov, key=lambda q: q["x"])):
        nx, ny = M(o["x"], o["y"])
        o["x"] = min(max(nx + (-0.17 if k % 2 == 0 else 0.17), 0.22), 0.78)
        o["y"] = ny
    for a in acts:
        if a.get("to"):
            a["to"] = M(a["to"][0], a["to"][1])
    log(f"scene {scene_id}: wide layout turned into a vertical flow for the Short")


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
        cursor, acts, links = 0, [], []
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
            if do in LINK_ACTIONS:
                tid = str(a.get("target"))
                if tid in ids and tid != oid:
                    links.append(dict(a=ids[oid], b=ids[tid], t=t, kind=do))
                    log(f"scene {scene_id}: {do}({oid}->{tid}) on {a.get('word')!r} at {t:.2f}s")
                continue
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
        if portrait:
            _portrait_layout(objs, acts, scene_id)
        for a in acts:
            objs[a["obj"]]["acts"].append(a)
            if a["do"] == "appear":
                objs[a["obj"]]["appear"] = True
        for o in objs:
            o["acts"].sort(key=lambda a: a["t"])
        _declutter(objs, portrait)
        return dict(objs=objs, links=links, portrait=bool(portrait), duration=duration)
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
    s = dict(x=o["x"], y=o["y"], sc=1.0, rot=0.0, alpha=0.0 if o["appear"] else 1.0, glow=0.0, dx=0.0, orbit=None, amp=1.0)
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
        elif do == "flatten":
            s["amp"] = 1 - _ease_io(p)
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


WAVES = {"sine_wave": (41, 182, 246, 0.0), "sine_wave_red": (239, 83, 80, math.pi)}


def draw(c, prep, now, S):
    """Draws links, then all objects, at time `now` onto Ctx `c` (supersampled by S)."""
    portrait = prep["portrait"]
    sx0, sx1 = (0.05, 0.95) if portrait else (0.08, 0.92)
    sy0, sy1 = (0.17, 0.69) if portrait else (0.20, 0.86)
    SW, SH = (sx1 - sx0) * c.W, (sy1 - sy0) * c.H
    objs = prep["objs"]
    centres = {a["around"] for o in objs for a in o["acts"] if a["do"] == "orbit" and a["around"] is not None}
    cam = 1.0 + 0.06 * min(1.0, now / max(prep.get("duration", 5.0), 1.0))          # slow push-in on the whole picture
    ccx, ccy = (sx0 + sx1) / 2 * c.W, (sy0 + sy1) / 2 * c.H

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

    geo = []
    for i, o in enumerate(objs):
        st = _state_of(o, now, centre)
        ow = eff_w(i)
        w_f = ow * SW * st["sc"]
        h_f = (o["h"] * SH * st["sc"]) if o["h"] else w_f * aspect(o["name"])
        k = min(1.0, 0.62 * SH / max(h_f, 1.0), 1.05 * SW / max(w_f, 1.0)) if not o["h"] else 1.0   # tall things fit the stage
        w_px, h_px = max(8, int(w_f * k)), max(8, int(h_f * k))
        cx = (sx0 + (st["x"] + st["dx"]) * (sx1 - sx0)) * c.W
        cy = (sy0 + st["y"] * (sy1 - sy0)) * c.H
        cx = min(max(cx, sx0 * c.W + w_px * 0.5), sx1 * c.W - w_px * 0.5)             # keep inside the picture area
        cy = min(max(cy, sy0 * c.H + h_px * 0.5), sy1 * c.H - h_px * 0.35)
        if st["alpha"] > 0.95 and o["w"] < 0.9:                       # idle motion: objects gently float while visible
            cy += math.sin(now * 2.3 + i * 1.7) * SH * 0.007
            cx += math.sin(now * 1.6 + i * 2.1) * SW * 0.004
        cx, cy = ccx + (cx - ccx) * cam, ccy + (cy - ccy) * cam
        w2, h2 = max(8, int(w_px * cam)), max(8, int(h_px * cam))
        if o["w"] < 0.9:                                              # the push-in must not carry objects out of the frame
            cx = min(max(cx, sx0 * c.W + w2 * 0.5), sx1 * c.W - w2 * 0.5)
        geo.append((st, cx, cy, w2, h2))

    # ---- links: lines that draw themselves, and particles that flow along them
    for L in prep.get("links", []):
        if now < L["t"]:
            continue
        (sa, ax, ay, aw, ah), (sb, bx, by, bw, bh) = geo[L["a"]], geo[L["b"]]
        if min(sa["alpha"], sb["alpha"]) < 0.05:
            continue
        dx, dy = bx - ax, by - ay
        dist = math.hypot(dx, dy)
        ux, uy = (dx / dist, dy / dist) if dist > 1 else (1.0, 0.0)

        def edge(w, h):                                              # distance from an object's centre to its edge along (ux,uy)
            return min(w / 2 / max(abs(ux), 1e-3), h / 2 / max(abs(uy), 1e-3)) * 0.95 + c.u * 0.012
        p0 = (ax + ux * edge(aw, ah), ay + uy * edge(aw, ah))
        p1 = (bx - ux * edge(bw, bh), by - uy * edge(bw, bh))
        if math.hypot(p1[0] - p0[0], p1[1] - p0[1]) < c.u * 0.03:
            continue
        p = _ease_out((now - L["t"]) / 0.9)
        tip = (p0[0] + (p1[0] - p0[0]) * p, p0[1] + (p1[1] - p0[1]) * p)
        wline = max(2.0, c.u * 0.0065)
        col = (130, 205, 255, 215) if L["kind"] == "connect" else (130, 205, 255, 110)
        c.d.line([(p0[0] * S, p0[1] * S), (tip[0] * S, tip[1] * S)], fill=col, width=int(wline * S))
        if L["kind"] == "connect" and p > 0.15:                       # arrow head
            ah_len, ah_w = c.u * 0.022, c.u * 0.014
            bxp, byp = tip[0] - ux * ah_len, tip[1] - uy * ah_len
            c.d.polygon([(tip[0] * S, tip[1] * S), ((bxp - uy * ah_w) * S, (byp + ux * ah_w) * S),
                         ((bxp + uy * ah_w) * S, (byp - ux * ah_w) * S)], fill=(130, 205, 255, 235))
        if L["kind"] == "flow":
            n = 7
            for j in range(n):
                u = ((now - L["t"]) * 0.5 + j / n) % 1.0
                px, py = p0[0] + (p1[0] - p0[0]) * u, p0[1] + (p1[1] - p0[1]) * u
                a = int(255 * min(1.0, u * 6, (1 - u) * 6))
                r = c.u * 0.012
                c.d.ellipse([(px - r * 2.2) * S, (py - r * 2.2) * S, (px + r * 2.2) * S, (py + r * 2.2) * S], fill=(255, 220, 110, a // 5))
                c.d.ellipse([(px - r) * S, (py - r) * S, (px + r) * S, (py + r) * S], fill=(255, 240, 170, a))

    # ---- objects
    for i, o in enumerate(objs):
        st, cx, cy, w_px, h_px = geo[i]
        if st["alpha"] <= 0.01:
            continue
        a255 = int(255 * min(1.0, st["alpha"]))
        if o["name"] in WAVES:                                       # waves are drawn live, so they TRAVEL
            r, g, b, ph0 = WAVES[o["name"]]
            n, A = 56, h_px * 0.42 * st["amp"]
            pts = [((cx - w_px / 2 + w_px * j / n) * S,
                    (cy + A * math.sin(2 * math.pi * 2.2 * j / n - now * 5.5 + ph0)) * S) for j in range(n + 1)]
            c.d.line(pts, fill=(r, g, b, a255), width=int(max(3.0, c.u * 0.011) * S), joint="curve")
            bot = h_px * 0.42
        else:
            base = sprite(o["name"], o["label"], int(w_px * S), int(h_px * S))
            bb = base.getchannel("A").getbbox() or (0, 0, base.width, base.height)
            bot = (bb[3] - base.height / 2) / S                      # visible bottom of the picture, relative to centre
            im = base
            if st["rot"] % 360:
                im = base.rotate(-st["rot"], resample=Image.BICUBIC, expand=True)
            if st["alpha"] < 0.99:
                a = im.getchannel("A").point(lambda v: int(v * st["alpha"]))
                im = im.copy()
                im.putalpha(a)
            if st["glow"] > 0.02:                                     # soft highlight panel behind the object
                vx0, vy0 = cx + (bb[0] - base.width / 2) / S, cy + (bb[1] - base.height / 2) / S
                vx1, vy1 = cx + (bb[2] - base.width / 2) / S, cy + bot
                g = c.u * 0.03
                c.rrect(vx0 - g, vy0 - g, vx1 + g, vy1 + g, g * 1.5, (255, 235, 140, int(60 * st["glow"])),
                        outline=(255, 225, 120, int(200 * st["glow"])), width=max(1.5, c.u * 0.004))
            if o["name"] != "ground" and o["w"] < 0.9 and o["name"] is not None and st["alpha"] > 0.05:
                try:                                                  # coloured halo = the "premium" glow
                    g, pad = _glow_of((o["name"], base.width, base.height), base)
                    if st["alpha"] < 0.99:
                        g = g.copy()
                        g.putalpha(g.getchannel("A").point(lambda v: int(v * st["alpha"])))
                    c.img.paste(g, (int(cx * S - g.width / 2), int(cy * S - g.height / 2)), g)
                except Exception:  # noqa: BLE001
                    pass
            if o["name"] != "ground" and o["w"] < 0.9:                # soft contact shadow
                c.d.ellipse([(cx - w_px * 0.3) * S, (cy + bot - h_px * 0.02) * S, (cx + w_px * 0.3) * S, (cy + bot + h_px * 0.04) * S],
                            fill=(0, 0, 0, int(55 * st["alpha"])))
            c.img.paste(im, (int(cx * S - im.width / 2), int(cy * S - im.height / 2)), im)
        if o["show_label"] and o["label"] and st["alpha"] > 0.5:
            from animations import font
            ly, fs = cy + bot + c.u * 0.045, c.u * 0.034
            f = font(fs * S, o["label"])
            tw = c.d.textlength(o["label"], font=f) / S
            pop = min(1.0, (st["alpha"] - 0.5) * 2)
            c.rrect(cx - tw / 2 - fs * 0.6, ly - fs * 0.75, cx + tw / 2 + fs * 0.6, ly + fs * 0.75, fs * 0.75,
                    (12, 20, 44, int(190 * pop)), outline=(120, 190, 255, int(220 * pop)), width=max(1.2, c.u * 0.0035))
            c.text(cx, ly, o["label"], fs, maxw=w_px * 1.6 + c.u * 0.1, maxlines=1)
        c.d = ImageDraw.Draw(c.img, "RGBA")

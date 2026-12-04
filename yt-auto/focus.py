"""Content focus: WHICH subject today's videos are about (Ramayana, Hanuman, Angad, ...).

Each focus has its own topic lists, search words for YouTube/Instagram trend research, Wikipedia pages for fact research,
and the cast of characters the animation director may use. Choose in config.py:
    CONTENT_FOCUS = "auto"                 # rotate through FOCI_ENABLED, one subject per video (long and Short differ)
    CONTENT_FOCUS = "hanuman"              # always this subject
    CONTENT_FOCUS = ["hanuman", "angad"]   # rotate only through these
or override one run with the environment variable FOCUS (the workflow has a 'focus' input).
To add a subject, copy one entry of FOCI below, give it a new key and write topics_<key>.csv / short_topics_<key>.csv (optional:
the viral-trend bot creates and fills them for you).
"""
import datetime as dt
import os
import re
from zoneinfo import ZoneInfo

import config

_BASE = ["ram", "sita", "lakshman", "hanuman", "ravana"]

FOCI = {
    "ramayana": dict(
        label="the Ramayana",
        about="the whole Ramayana: its famous and little-known episodes, its characters' points of view, and the life lessons inside them",
        wiki=["Ramayana", "Rama", "Sita"],
        hashtags=["ramayan", "ramayana", "jaishriram", "sitaram"],
        yt_queries=["ramayan story", "ramayana explained", "ram sita story"],
        cast=_BASE + ["jatayu", "sage", "ayodhya", "lanka", "hut", "forest", "bow", "arrow", "golden_deer", "throne", "boat", "diya"],
        tags=["ramayan", "ramayana", "ram", "sita", "indian mythology"], short_tags=["ramayan", "ramayana", "ram", "shorts"]),
    "hanuman": dict(
        label="Hanuman",
        about="Hanuman, son of Vayu and Anjana: his childhood, his leap across the ocean, his search for Sita, burning Lanka, the Sanjeevani mountain and his devotion to Ram",
        wiki=["Hanuman", "Sundara Kanda", "Hanuman Chalisa"],
        hashtags=["hanuman", "bajrangbali", "hanumanji", "jaihanuman"],
        yt_queries=["hanuman story", "bajrangbali story", "hanuman facts"],
        cast=["hanuman", "ram", "sita", "lakshman", "ravana", "jambavan", "sugriv", "lanka", "sanjeevani_mountain", "gada", "ring",
              "forest", "boat", "flame", "sun", "moon", "star"],
        tags=["hanuman", "bajrangbali", "hanuman story", "ramayan", "indian mythology"], short_tags=["hanuman", "bajrangbali", "ramayan", "shorts"]),
    "angad": dict(
        label="Angad",
        about="Angad the young vanara prince, son of Vali and Tara: Vali's last words, leading the search for Sita, the peace mission to Ravana's court and his courage in the war",
        wiki=["Angada", "Vali (Ramayana)", "Tara (Ramayana)", "Sugriva"],
        hashtags=["angad", "angadramayan", "ramayan", "vanarasena"],
        yt_queries=["angad ramayan", "angad ravan sabha", "angad story ramayan"],
        cast=["angad", "vali", "sugriv", "ram", "lakshman", "hanuman", "ravana", "jambavan", "throne", "lanka", "forest", "star"],
        tags=["angad", "angad ramayan", "angad ravan", "ramayan", "vanara sena"], short_tags=["angad", "ramayan", "angadravan", "shorts"]),
    "ravana": dict(
        label="Ravana",
        about="Ravana the scholar-king of Lanka: his boons, his devotion to Shiva, his pride and the choices that led to his fall",
        wiki=["Ravana", "Kumbhakarna", "Vibhishana"],
        hashtags=["ravan", "ravana", "dashanan", "lankapati"],
        yt_queries=["ravan story", "ravana facts", "ravan ramayan"],
        cast=["ravana", "kumbhakarna", "ram", "sita", "hanuman", "angad", "lanka", "throne", "flame", "star"],
        tags=["ravan", "ravana", "ramayan", "indian mythology"], short_tags=["ravan", "ravana", "ramayan", "shorts"]),
    "sita": dict(
        label="Sita",
        about="Sita: her birth, her swayamvar, her years in the forest and in Ashok Vatika, and her strength",
        wiki=["Sita", "Ashok Vatika"],
        hashtags=["sita", "sitamata", "jaisiyaram", "ramayan"],
        yt_queries=["sita story ramayan", "sita mata story", "sita facts"],
        cast=["sita", "ram", "lakshman", "ravana", "hanuman", "hut", "forest", "lotus", "diya", "ring", "lanka", "ayodhya", "sage"],
        tags=["sita", "sita mata", "ramayan", "indian mythology"], short_tags=["sita", "sitamata", "ramayan", "shorts"]),
    "lakshman": dict(
        label="Lakshman",
        about="Lakshman, Ram's devoted brother: his service in the forest, Urmila's sacrifice, the Lakshman Rekha and the war with Meghnad",
        wiki=["Lakshmana", "Urmila", "Meghnad"],
        hashtags=["lakshman", "laxman", "urmila", "ramayan"],
        yt_queries=["lakshman story ramayan", "urmila story", "lakshman facts"],
        cast=["lakshman", "ram", "sita", "hanuman", "ravana", "sage", "hut", "forest", "bow", "arrow", "sanjeevani_mountain", "ayodhya", "star", "moon"],
        tags=["lakshman", "urmila", "ramayan", "indian mythology"], short_tags=["lakshman", "urmila", "ramayan", "shorts"]),
}


def get(name):
    return FOCI.get(str(name).lower(), FOCI["ramayana"])


def enabled():
    names = [n for n in getattr(config, "FOCI_ENABLED", list(FOCI)) if n in FOCI]
    return names or ["ramayana"]


def _pool():
    want = os.getenv("FOCUS", "").strip().lower() or getattr(config, "CONTENT_FOCUS", "auto")
    if isinstance(want, (list, tuple)):
        pool = [w for w in want if w in FOCI]
    elif str(want).lower() in ("", "auto", "all"):
        pool = enabled()
    else:
        pool = [w.strip() for w in str(want).split(",") if w.strip() in FOCI]
    return pool or enabled()


def pick_name(kind="long"):
    """The focus for this kind of video today: rotates by calendar day; the Short always differs from the long video."""
    pool = _pool()
    today = dt.datetime.now(ZoneInfo(getattr(config, "PUBLISH_TZ", "Asia/Kolkata"))).date()
    return pool[(today.toordinal() + (1 if kind == "short" else 0)) % len(pool)]


def today():
    return {"long": pick_name("long"), "short": pick_name("short")}


def topic_file(name, kind):
    """ramayana keeps the original filenames, the other subjects get their own lists."""
    if name == "ramayana":
        return "topics.csv" if kind == "long" else "short_topics.csv"
    return f"topics_{name}.csv" if kind == "long" else f"short_topics_{name}.csv"


def niche(name):
    f = get(name)
    return f"{f['label']}: {f['about']}"


def trend_queries(names=None):
    out = []
    for n in (names or enabled()):
        for q in get(n)["yt_queries"]:
            if q not in out:
                out.append(q)
    return out


def hashtags(names=None, per_focus=3):
    out = []
    for n in (names or enabled()):
        for h in get(n)["hashtags"][:per_focus]:
            if h not in out:
                out.append(h)
    return out


_ALIAS = {"ram": "ramayana", "rama": "ramayana", "shriram": "ramayana", "hanumanji": "hanuman", "bajrangbali": "hanuman",
          "angada": "angad", "ravan": "ravana", "laxman": "lakshman", "lakshmana": "lakshman", "seeta": "sita"}


def _norm(x):
    return re.sub(r"[^a-z0-9]+", "", str(x).lower())


def resolve(text):
    """'Hanuman ji' -> 'hanuman'. An unknown main topic (e.g. 'Kumbhakarna') becomes a NEW subject on the fly: Wikipedia research,
    YouTube/Instagram search words and topic lists are built from the name, and the Ramayana cast is used (the library bot can draw more)."""
    t = _norm(text)
    if not t:
        return ""
    for k, f in FOCI.items():
        if t == _norm(k) or t == _norm(f["label"].replace("the ", "")):
            return k
    if t in _ALIAS:
        return _ALIAS[t]
    name = str(text).strip()
    FOCI[t[:20]] = dict(
        label=name.title(), about=f"{name.title()}: its stories, characters and lessons",
        wiki=[name.title()], hashtags=[t[:30]], yt_queries=[f"{name} story", f"{name} explained"],
        cast=list(FOCI["ramayana"]["cast"]), tags=[name.lower(), "indian mythology"], short_tags=[t[:30], "shorts"])
    return t[:20]

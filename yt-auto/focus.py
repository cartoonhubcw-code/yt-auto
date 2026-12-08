"""Backward-compatible wrapper around niche.py."""
import niche as _niche

FOCI = _niche.PRESETS


def get(name):
    return _niche.get_preset(name)


def enabled():
    return _niche.enabled_presets()


def pick_name(kind="long"):
    return _niche.pick_default_key(kind)


def today():
    return {"long": pick_name("long"), "short": pick_name("short")}


def topic_file(name, kind):
    return _niche.topic_file(name, kind)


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


def resolve(text, niche_text="", sub_topic="", category=""):
    """Resolve a topic/niche into a key without forcing Ramayana cast on non-Ramayana topics."""
    p = _niche.build_profile(niche_text=niche_text, main_topic=text, sub_topic=sub_topic, category=category)
    key = p["key"]
    FOCI[key] = p
    return key

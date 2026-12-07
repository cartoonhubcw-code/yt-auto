"""Dynamic niche & topic profile builder (replaces hardcoded Ramayana lock in focus.py).

Supports:
  * Any free-text niche/category (e.g. "Mythology", "Finance", "Cars", "Tech", "History")
  * Any main topic & sub-topic (e.g. "Shiva" / "His cycle")
  * Optional built-in Ramayana presets (ramayana, hanuman, angad, ravana, sita, lakshman)
"""
import datetime as dt
import hashlib
import os
import re
from pathlib import Path
from zoneinfo import ZoneInfo

import config

_BASE_CAST = ["ram", "sita", "lakshman", "hanuman", "ravana"]

PRESETS = {
    "ramayana": dict(
        label="the Ramayana",
        niche="Ramayana",
        about="the whole Ramayana: its famous and little-known episodes, its characters' points of view, and the life lessons inside them",
        wiki=["Ramayana", "Rama", "Sita"],
        hashtags=["ramayan", "ramayana", "jaishriram", "sitaram"],
        yt_queries=["ramayan story", "ramayana explained", "ram sita story"],
        cast=_BASE_CAST + ["jatayu", "sage", "ayodhya", "lanka", "hut", "forest", "bow", "arrow", "golden_deer", "throne", "boat", "diya"],
        tags=["ramayan", "ramayana", "ram", "sita", "indian mythology"],
        short_tags=["ramayan", "ramayana", "ram", "shorts"],
        visual_mode="ramayana",
        category_id="24",
        is_ramayana=True,
    ),
    "hanuman": dict(
        label="Hanuman",
        niche="Ramayana",
        about="Hanuman, son of Vayu and Anjana: his childhood, his leap across the ocean, his search for Sita, burning Lanka, the Sanjeevani mountain and his devotion to Ram",
        wiki=["Hanuman", "Sundara Kanda", "Hanuman Chalisa"],
        hashtags=["hanuman", "bajrangbali", "hanumanji", "jaihanuman"],
        yt_queries=["hanuman story", "bajrangbali story", "hanuman facts"],
        cast=["hanuman", "ram", "sita", "lakshman", "ravana", "jambavan", "sugriv", "lanka", "sanjeevani_mountain", "gada", "ring",
              "forest", "boat", "flame", "sun", "moon", "star"],
        tags=["hanuman", "bajrangbali", "hanuman story", "ramayan", "indian mythology"],
        short_tags=["hanuman", "bajrangbali", "ramayan", "shorts"],
        visual_mode="ramayana",
        category_id="24",
        is_ramayana=True,
    ),
    "angad": dict(
        label="Angad",
        niche="Ramayana",
        about="Angad the young vanara prince, son of Vali and Tara: Vali's last words, leading the search for Sita, the peace mission to Ravana's court and his courage in the war",
        wiki=["Angada", "Vali (Ramayana)", "Tara (Ramayana)", "Sugriva"],
        hashtags=["angad", "angadramayan", "ramayan", "vanarasena"],
        yt_queries=["angad ramayan", "angad ravan sabha", "angad story ramayan"],
        cast=["angad", "vali", "sugriv", "ram", "lakshman", "hanuman", "ravana", "jambavan", "throne", "lanka", "forest", "star"],
        tags=["angad", "angad ramayan", "angad ravan", "ramayan", "vanara sena"],
        short_tags=["angad", "ramayan", "angadravan", "shorts"],
        visual_mode="ramayana",
        category_id="24",
        is_ramayana=True,
    ),
    "ravana": dict(
        label="Ravana",
        niche="Ramayana",
        about="Ravana the scholar-king of Lanka: his boons, his devotion to Shiva, his pride and the choices that led to his fall",
        wiki=["Ravana", "Kumbhakarna", "Vibhishana"],
        hashtags=["ravan", "ravana", "dashanan", "lankapati"],
        yt_queries=["ravan story", "ravana facts", "ravan ramayan"],
        cast=["ravana", "kumbhakarna", "ram", "sita", "hanuman", "angad", "lanka", "throne", "flame", "star"],
        tags=["ravan", "ravana", "ramayan", "indian mythology"],
        short_tags=["ravan", "ravana", "ramayan", "shorts"],
        visual_mode="ramayana",
        category_id="24",
        is_ramayana=True,
    ),
    "sita": dict(
        label="Sita",
        niche="Ramayana",
        about="Sita: her birth, her swayamvar, her years in the forest and in Ashok Vatika, and her strength",
        wiki=["Sita", "Ashok Vatika"],
        hashtags=["sita", "sitamata", "jaisiyaram", "ramayan"],
        yt_queries=["sita story ramayan", "sita mata story", "sita facts"],
        cast=["sita", "ram", "lakshman", "ravana", "hanuman", "hut", "forest", "lotus", "diya", "ring", "lanka", "ayodhya", "sage"],
        tags=["sita", "sita mata", "ramayan", "indian mythology"],
        short_tags=["sita", "sitamata", "ramayan", "shorts"],
        visual_mode="ramayana",
        category_id="24",
        is_ramayana=True,
    ),
    "lakshman": dict(
        label="Lakshman",
        niche="Ramayana",
        about="Lakshman, Ram's devoted brother: his service in the forest, Urmila's sacrifice, the Lakshman Rekha and the war with Meghnad",
        wiki=["Lakshmana", "Urmila", "Meghnad"],
        hashtags=["lakshman", "laxman", "urmila", "ramayan"],
        yt_queries=["lakshman story ramayan", "urmila story", "lakshman facts"],
        cast=["lakshman", "ram", "sita", "hanuman", "ravana", "sage", "hut", "forest", "bow", "arrow", "sanjeevani_mountain", "ayodhya", "star", "moon"],
        tags=["lakshman", "urmila", "ramayan", "indian mythology"],
        short_tags=["lakshman", "urmila", "ramayan", "shorts"],
        visual_mode="ramayana",
        category_id="24",
        is_ramayana=True,
    ),
}

_ALIAS = {
    "ram": "ramayana", "rama": "ramayana", "shriram": "ramayana",
    "hanumanji": "hanuman", "bajrangbali": "hanuman",
    "angada": "angad", "ravan": "ravana",
    "laxman": "lakshman", "lakshmana": "lakshman", "seeta": "sita",
}

_MYTHOLOGY_HINTS = ("myth", "hindu", "puran", "ved", "shiva", "mahadev", "krishna", "vishnu", "devotion", "spirit", "epic", "mahabharat", "ramayan")
_TECH_HINTS = ("tech", "car", "auto", "engine", "ai", "software", "code", "gaming", "game", "science", "space", "physics", "gadget", "blender", "3d", "computer")
_FINANCE_HINTS = ("finance", "money", "invest", "stock", "crypto", "business", "econom", "tax", "startup")


def norm_key(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(text or "").lower()).strip("_")[:32]


def scope_key(niche_name: str = "", category: str = "", domain: str = "", topic: str = "") -> str:
    """Collision-proof isolated cache key for (niche, category, domain, topic)."""
    parts = [norm_key(x) or "_" for x in (niche_name, category, domain, topic)]
    slug = "_".join(p for p in parts if p != "_")[:36] or "custom"
    h = hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()[:8]
    return f"{slug}_{h}"


def _norm_compact(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(text or "").lower())


def match_preset(text: str) -> str:
    t = _norm_compact(text)
    if not t:
        return ""
    for k, f in PRESETS.items():
        if t == _norm_compact(k) or t == _norm_compact(f["label"].replace("the ", "")):
            return k
    return _ALIAS.get(t, "")


def _dedupe(items):
    out, seen = [], set()
    for x in items:
        s = re.sub(r"\s+", " ", str(x or "").strip())
        if s and s.lower() not in seen:
            seen.add(s.lower())
            out.append(s)
    return out


def _category_keywords(category: str) -> list[str]:
    c = (category or "").lower()
    if "myth" in c:
        return ["myth vs truth", "explained", "facts"]
    if "fact" in c:
        return ["facts", "secrets", "explained"]
    if "lesson" in c:
        return ["lessons", "story", "explained"]
    if "relatable" in c or "pov" in c:
        return ["pov", "story", "explained"]
    if "character" in c:
        return ["story", "profile", "facts"]
    if "qa" in c or "question" in c:
        return ["why", "explained", "questions"]
    return ["story", "explained", "shorts"]


def build_profile(niche_text: str = "", main_topic: str = "", sub_topic: str = "", category: str = "", domain: str = "") -> dict:
    """Create a complete niche/domain/topic profile from open user inputs or presets."""
    niche_clean = str(niche_text or "").strip()
    dom_clean = str(domain or "").strip()
    main_clean = str(main_topic or "").strip()
    sub_clean = str(sub_topic or "").strip()
    cat_clean = str(category or "").strip()

    preset_key = match_preset(main_clean) or match_preset(dom_clean) or (match_preset(niche_clean) if not (main_clean or dom_clean) else "")
    if preset_key and (not niche_clean or match_preset(niche_clean) or "ramayan" in niche_clean.lower() or "myth" in niche_clean.lower()):
        p = dict(PRESETS[preset_key])
        p["key"] = norm_key(f"{preset_key}_{cat_clean}") if cat_clean else preset_key
        p["niche"] = niche_clean or p.get("niche", "Ramayana")
        p["domain"] = dom_clean or p.get("niche", "Ramayana")
        p["main_topic"] = main_clean or dom_clean or p["label"]
        p["sub_topic"] = sub_clean
        p["category"] = cat_clean
        p["scope_key"] = scope_key(p["niche"], cat_clean, p["domain"])
        if sub_clean or dom_clean:
            p["wiki"] = _dedupe([f"{main_clean} {sub_clean}".strip(), dom_clean, main_clean] + p["wiki"])
            p["yt_queries"] = _dedupe([f"{dom_clean} {main_clean} {sub_clean}".strip(), f"{main_clean} {sub_clean}".strip()] + p["yt_queries"])
        p["category_queries"] = _dedupe([f"{p['niche']} {cat_clean}".strip(), f"{p['niche']} {_category_keywords(cat_clean)[0]}"])
        p["domain_queries"] = _dedupe([f"{p['domain']} {cat_clean}".strip(), f"{p['domain']} {main_clean}".strip()])
        return p

    # Completely open custom niche / category / domain / topic / sub-topic
    combined = f"{niche_clean} {dom_clean} {main_clean} {sub_clean}".lower()
    is_myth = any(h in combined for h in _MYTHOLOGY_HINTS)
    is_tech = any(h in combined for h in _TECH_HINTS)
    is_fin = any(h in combined for h in _FINANCE_HINTS)

    label = main_clean or dom_clean or niche_clean or "General"
    niche_name = niche_clean or dom_clean or main_clean or str(getattr(config, "NICHE", "General knowledge"))
    dom_name = dom_clean or ""
    cat_slug = norm_key(cat_clean or "story") or "story"
    key = scope_key(niche_name, cat_slug, dom_name, main_clean)

    wiki_candidates = []
    if dom_name and main_clean:
        wiki_candidates.append(f"{dom_name} {main_clean}")
    if main_clean and sub_clean:
        wiki_candidates.append(f"{main_clean} {sub_clean}")
    if dom_name and sub_clean:
        wiki_candidates.append(f"{dom_name} {sub_clean}")
    if main_clean:
        wiki_candidates.append(main_clean)
    if dom_name:
        wiki_candidates.append(dom_name)
    if niche_clean and niche_clean.lower() not in (main_clean.lower(), dom_name.lower()):
        wiki_candidates.append(niche_clean)
    if sub_clean:
        wiki_candidates.append(sub_clean)

    kw_suffixes = _category_keywords(cat_clean)
    yt_queries = []
    if dom_name and main_clean and sub_clean:
        yt_queries.append(f"{dom_name} {main_clean} {sub_clean}")
    if dom_name and sub_clean:
        yt_queries.append(f"{dom_name} {sub_clean}")
    if dom_name and main_clean:
        yt_queries.append(f"{dom_name} {main_clean} {kw_suffixes[0]}")
    if main_clean and sub_clean:
        yt_queries.append(f"{main_clean} {sub_clean}")
    if main_clean:
        yt_queries.extend(f"{main_clean} {kw}" for kw in kw_suffixes[:2])
    if dom_name:
        yt_queries.extend(f"{dom_name} {kw}" for kw in kw_suffixes[:2])
    if niche_clean and niche_clean.lower() not in (main_clean.lower(), dom_name.lower()):
        yt_queries.extend(f"{niche_clean} {kw}" for kw in kw_suffixes[:2])
    if not yt_queries:
        yt_queries = ["interesting facts", "explained"]

    niche_queries = _dedupe([
        f"{niche_name} viral shorts",
        f"{niche_name} trending video reels",
        f"{niche_name} explained",
    ])
    category_queries = _dedupe([
        f"{niche_name} {cat_clean or kw_suffixes[0]}",
        f"{niche_name} {kw_suffixes[0]}",
        f"{niche_name} {kw_suffixes[1] if len(kw_suffixes) > 1 else 'explained'}",
    ])
    dom_anchor = dom_name or niche_name
    domain_queries = _dedupe([
        f"{dom_anchor} {cat_clean or kw_suffixes[0]} shorts",
        f"{dom_anchor} {kw_suffixes[0]}",
        f"{dom_anchor} animation shorts" if "story" in cat_slug else f"{dom_anchor} {kw_suffixes[0]}",
    ])

    niche_tag = re.sub(r"[^a-z0-9]+", "", niche_name.lower())[:24]
    dom_tag = re.sub(r"[^a-z0-9]+", "", dom_name.lower())[:24]
    topic_tag = re.sub(r"[^a-z0-9]+", "", label.lower())[:24]
    hashtags = _dedupe([t for t in (dom_tag, topic_tag, niche_tag, "explained" if not is_myth else "mythology", "shorts") if t])
    tags = _dedupe([t for t in (dom_name.lower(), label.lower(), niche_name.lower(), cat_clean.lower().replace("_", " "), "explained" if not is_myth else "indian mythology") if t])
    short_tags = _dedupe(["shorts"] + hashtags[:4])

    if is_myth:
        visual_mode = "studio"
        category_id = "24"
        source_hints = ["Wikipedia", "primary scriptures or encyclopedic references"]
    elif is_fin:
        visual_mode = "studio"
        category_id = "27"
        source_hints = ["Wikipedia", "official financial/economic references"]
    elif is_tech:
        visual_mode = "studio"
        category_id = "28"
        source_hints = ["Wikipedia", "technical documentation or encyclopedic references"]
    else:
        visual_mode = "studio"
        category_id = "27"
        source_hints = ["Wikipedia", "verified encyclopedic or primary references"]

    about_parts = [f"Niche: {niche_name}"]
    if dom_name:
        about_parts.append(f"Domain/Universe: {dom_name}")
    if main_clean:
        about_parts.append(f"Topic: {main_clean}")
    if sub_clean:
        about_parts.append(f"Sub-topic: {sub_clean}")

    return dict(
        key=key,
        scope_key=scope_key(niche_name, cat_slug, dom_name),
        label=label,
        niche=niche_name,
        domain=dom_name,
        main_topic=main_clean or dom_name or niche_name,
        sub_topic=sub_clean,
        category=cat_clean,
        about=". ".join(about_parts),
        wiki=_dedupe(wiki_candidates) or [label],
        hashtags=hashtags,
        yt_queries=_dedupe(yt_queries),
        niche_queries=niche_queries,
        category_queries=category_queries,
        domain_queries=domain_queries,
        cast=[],
        tags=tags[:8],
        short_tags=short_tags[:6],
        visual_mode=visual_mode,
        category_id=category_id,
        source_hints=source_hints,
        is_ramayana=False,
    )


def get_preset(name: str) -> dict:
    k = str(name or "").lower()
    if k in PRESETS:
        p = dict(PRESETS[k])
        p["key"] = k
        return p
    return build_profile(niche_text=name, main_topic=name)


def enabled_presets() -> list[str]:
    names = [n for n in getattr(config, "FOCI_ENABLED", list(PRESETS)) if n in PRESETS]
    return names or ["ramayana"]


def pick_default_key(kind: str = "long") -> str:
    """Fallback rotation ONLY when CONTENT_MODE == 'ramayana' and no brief/niche was supplied."""
    want = os.getenv("FOCUS", "").strip().lower() or getattr(config, "CONTENT_FOCUS", "auto")
    if isinstance(want, (list, tuple)):
        pool = [w for w in want if w in PRESETS]
    elif str(want).lower() in ("", "auto", "all"):
        pool = enabled_presets()
    else:
        pool = [w.strip() for w in str(want).split(",") if w.strip() in PRESETS]
    pool = pool or enabled_presets()
    today = dt.datetime.now(ZoneInfo(getattr(config, "PUBLISH_TZ", "Asia/Kolkata"))).date()
    return pool[(today.toordinal() + (1 if kind == "short" else 0)) % len(pool)]


def active_from_env(my_content_dir: Path | None = None) -> dict:
    """Resolve the active niche/topic profile from env vars, pending my_content brief, or config."""
    env_niche = os.getenv("BRIEF_NICHE", "").strip()
    env_dom = os.getenv("BRIEF_DOMAIN", "").strip()
    env_main = os.getenv("BRIEF_MAIN", "").strip()
    env_sub = os.getenv("BRIEF_SUB", "").strip()
    env_cat = os.getenv("BRIEF_CATEGORY", "").strip()
    env_focus = os.getenv("FOCUS", "").strip()

    if env_niche or env_dom or env_main or env_sub:
        return build_profile(env_niche, env_main, env_sub, env_cat, domain=env_dom)

    # Check top pending my_content file if present
    cdir = my_content_dir or (Path(__file__).parent / "my_content")
    if cdir.exists():
        files = sorted(
            list(cdir.glob("*.txt")) + list(cdir.glob("*.md")),
            key=lambda p: (-p.stat().st_mtime, p.name),
        )
        for p in files:
            if p.name.startswith("_") or not p.is_file():
                continue
            head = p.read_text(encoding="utf-8", errors="replace").partition("\n---\n")[0]
            meta = {}
            for line in head.splitlines():
                if ":" in line and not line.strip().startswith("#"):
                    k, v = line.split(":", 1)
                    meta[k.strip().lower()] = v.split("  #")[0].strip()
            if meta.get("niche") or meta.get("domain") or meta.get("main_topic") or meta.get("sub_topic"):
                return build_profile(meta.get("niche", ""), meta.get("main_topic", ""), meta.get("sub_topic", ""), meta.get("category", ""), domain=meta.get("domain", ""))

    if env_focus:
        return get_preset(env_focus) if env_focus.lower() in PRESETS else build_profile(env_focus, env_focus)

    if getattr(config, "CONTENT_MODE", "auto") == "ramayana":
        return get_preset(pick_default_key("short"))

    return build_profile(getattr(config, "NICHE", "General knowledge"), "")


def apply_to_config(profile: dict):
    """Configure runtime config values for the given niche/topic profile."""
    is_rama = bool(profile.get("is_ramayana"))
    config.ACTIVE_PROFILE = profile
    config.ACTIVE_NICHE = profile.get("niche") or profile.get("label") or config.NICHE
    config.NICHE = profile.get("about") or profile.get("niche") or config.NICHE
    config.CATEGORY_ID = profile.get("category_id") or getattr(config, "CATEGORY_ID", "27")
    config.DEFAULT_TAGS = list(profile.get("tags") or getattr(config, "DEFAULT_TAGS", []))
    config.SHORT_TAGS = list(profile.get("short_tags") or getattr(config, "SHORT_TAGS", []))
    config.TREND_QUERIES = list(profile.get("yt_queries") or getattr(config, "TREND_QUERIES", []))
    if is_rama:
        config.apply_ramayana_preset()
    else:
        config.apply_general_preset(profile)


def topic_file(key: str, kind: str) -> str:
    if key == "ramayana":
        return "topics.csv" if kind == "long" else "short_topics.csv"
    clean = norm_key(key) or "custom"
    return f"topics_{clean}.csv" if kind == "long" else f"short_topics_{clean}.csv"

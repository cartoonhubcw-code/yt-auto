"""Multi-source fact research for any niche/topic before script writing & verification.

Pulls reference text from Wikipedia (with 429 retry/backoff + REST summary fallback) and
DuckDuckGo Instant Answer fallback when Wikipedia rate-limits.
Returns both text and metadata (source page count & titles) so fact-checking knows how well
the topic is grounded and restricts unverified claims when sources are sparse.
"""
import hashlib
import json
import re
import time
from pathlib import Path
from urllib.parse import quote

import requests

import niche

CACHE = Path(__file__).with_name("research_cache.json")
API = "https://en.wikipedia.org/w/api.php"
REST_SUMMARY = "https://en.wikipedia.org/api/rest_v1/page/summary/"
DDG_API = "https://api.duckduckgo.com/"
UA = {"User-Agent": "yt-auto-research/2.0 (educational video fact-checker; contact via GitHub repo)"}
MAX_AGE_DAYS = 30
MAX_ENTRIES = 300
PAGE_CHARS = 2600
TOTAL_CHARS = 7500


def _get(url, params=None, retries=3):
    last_err = None
    for attempt in range(retries):
        try:
            r = requests.get(url, params=params, headers=UA, timeout=20)
            if r.status_code == 429:
                wait = min(15, 2 * (attempt + 1))
                time.sleep(wait)
                continue
            r.raise_for_status()
            return r.json()
        except Exception as e:  # noqa: BLE001
            last_err = e
            if attempt < retries - 1:
                time.sleep(1.5 * (attempt + 1))
    raise last_err


def _wiki_get(params):
    return _get(API, params=dict(params, format="json"))


def extract(title, chars=PAGE_CHARS):
    try:
        d = _wiki_get(dict(
            action="query", prop="extracts", explaintext=1, exsectionformat="plain",
            redirects=1, exchars=chars, titles=title,
        ))
        for p in d.get("query", {}).get("pages", {}).values():
            if p.get("extract"):
                return p.get("title", title), re.sub(r"\n{3,}", "\n\n", p["extract"]).strip()
    except Exception:  # noqa: BLE001
        pass
    # REST summary fallback (often succeeds even when action=query hits 429)
    try:
        slug = quote(str(title).strip().replace(" ", "_"))
        d = _get(f"{REST_SUMMARY}{slug}")
        if d.get("extract"):
            return d.get("title", title), str(d["extract"])[:chars].strip()
    except Exception:  # noqa: BLE001
        pass
    return None


def search(q, n=4):
    d = _wiki_get(dict(action="query", list="search", srsearch=q, srlimit=n))
    return [h["title"] for h in d.get("query", {}).get("search", [])]


def _ddg_fallback(query):
    """Fallback encyclopedic/web summary when Wikipedia is rate-limited."""
    try:
        d = _get(DDG_API, params={"q": query, "format": "json", "no_html": 1, "skip_disambig": 1}, retries=2)
        bits = []
        if d.get("AbstractText"):
            src = d.get("AbstractSource") or "Reference"
            bits.append(f"[{src}: {d.get('Heading') or query}]\n{d['AbstractText']}")
        for rt in (d.get("RelatedTopics") or [])[:4]:
            if isinstance(rt, dict) and rt.get("Text"):
                bits.append("- " + str(rt["Text"])[:280])
        return "\n".join(bits).strip()
    except Exception:  # noqa: BLE001
        return ""


def _load():
    try:
        return json.loads(CACHE.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def material_info(topic, profile_or_name=None, extra_queries=None):
    """Fetch reference text + metadata: {'text': str, 'pages': int, 'sources': [str]}."""
    if isinstance(profile_or_name, dict):
        prof = profile_or_name
    elif profile_or_name:
        prof = niche.get_preset(str(profile_or_name))
    else:
        prof = niche.build_profile("", topic)

    prof_key = prof.get("scope_key") or prof.get("key") or "custom"
    extra_sig = "|".join((extra_queries or [])[:4])
    key = hashlib.sha1(f"{prof_key}|{prof.get('domain', '')}|{topic}|{extra_sig}".encode()).hexdigest()[:16]
    cache = _load()
    hit = cache.get(key)
    if hit and time.time() - hit.get("t", 0) < MAX_AGE_DAYS * 86400 and hit.get("text"):
        return {
            "text": hit["text"],
            "pages": int(hit.get("pages", 1)),
            "sources": hit.get("sources", []),
            "sub_matched": bool(hit.get("sub_matched", True)),
        }

    titles = list(prof.get("wiki") or [])
    q_clean = re.sub(r"[^\w\s]", " ", str(topic or "")).strip()
    dom_clean = re.sub(r"[^\w\s]", " ", str(prof.get("domain") or "")).strip()
    main_clean = re.sub(r"[^\w\s]", " ", str(prof.get("main_topic") or "")).strip()
    niche_ctx = re.sub(r"[^\w\s]", " ", str(prof.get("niche") or "")).strip()
    search_queries = []
    if q_clean:
        search_queries.append(q_clean)
    if main_clean and main_clean.lower() not in [s.lower() for s in search_queries]:
        search_queries.append(main_clean)
    if dom_clean and dom_clean.lower() not in [s.lower() for s in search_queries]:
        search_queries.append(f"{dom_clean} {main_clean}".strip() if main_clean else dom_clean)
    if main_clean and niche_ctx and niche_ctx.lower() not in main_clean.lower():
        search_queries.append(f"{main_clean} {niche_ctx}")
    elif q_clean and niche_ctx and niche_ctx.lower() not in q_clean.lower():
        search_queries.append(f"{q_clean} {niche_ctx}")
    for eq in (extra_queries or [])[:2]:
        eq_c = re.sub(r"[^\w\s]", " ", str(eq)).strip()
        if eq_c and eq_c not in search_queries:
            search_queries.append(eq_c)

    for sq in search_queries[:4]:
        try:
            for t in search(sq, 3):
                if t not in titles:
                    titles.append(t)
        except Exception as e:  # noqa: BLE001
            print(f"[research] search '{sq[:40]}' failed: {str(e)[:120]}")

    parts, sources, used = [], [], 0
    for t in titles[:7]:
        if used >= TOTAL_CHARS:
            break
        try:
            got = extract(t)
        except Exception as e:  # noqa: BLE001
            print(f"[research] {t}: {str(e)[:100]}")
            continue
        if got:
            title, text = got
            text = text[: TOTAL_CHARS - used]
            parts.append(f"[Wikipedia: {title}]\n{text}")
            sources.append(f"Wikipedia: {title}")
            used += len(text)

    # Fallback if Wikipedia gave 0 pages OR didn't match the specific sub-topic
    sub_topic = str(prof.get("sub_topic") or "").strip()
    sub_matched = (not sub_topic) or any(sub_topic.lower() in p.lower() for p in parts)
    if (not parts or not sub_matched) and q_clean:
        ddg_q = f"{sub_topic} {prof.get('main_topic') or ''}".strip() if sub_topic else q_clean
        ddg = _ddg_fallback(ddg_q)
        if ddg:
            parts.insert(0, ddg[:TOTAL_CHARS])
            sources.insert(0, f"WebSummary: {ddg_q[:40]}")
            sub_matched = (not sub_topic) or any(sub_topic.lower() in p.lower() for p in parts)

    text = "\n\n".join(parts)[:TOTAL_CHARS]
    if text:
        cache[key] = {
            "t": time.time(),
            "text": text,
            "pages": len(parts),
            "sources": sources,
            "sub_matched": sub_matched,
            "topic": topic[:80],
        }
        for k in sorted(cache, key=lambda k: cache[k]["t"])[:-MAX_ENTRIES]:
            del cache[k]
        try:
            CACHE.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass
    print(f"[research] '{topic[:50]}' ({prof_key}): {len(parts)} source pages, {len(text)} chars, sub_matched={sub_matched}")
    return {"text": text, "pages": len(parts), "sources": sources, "sub_matched": sub_matched}


def material(topic, profile_or_name=None):
    return material_info(topic, profile_or_name)["text"]


def prompt_block(topic, profile_or_name=None, extra_queries=None):
    try:
        info = material_info(topic, profile_or_name, extra_queries=extra_queries)
    except Exception as e:  # noqa: BLE001
        print(f"[research] skipped: {str(e)[:120]}")
        info = {"text": "", "pages": 0, "sources": []}

    prof = profile_or_name if isinstance(profile_or_name, dict) else niche.get_preset(profile_or_name or "ramayana")
    text = info["text"]
    sub_topic = str(prof.get("sub_topic") or "").strip()
    sub_note = ""
    if sub_topic and not info.get("sub_matched", True):
        sub_note = (
            f"\nSUB-TOPIC ANCHOR WARNING: The retrieved pages above only describe the broader subject ('{prof.get('main_topic') or prof.get('niche')}'), "
            f"NOT '{sub_topic}' specifically. Do NOT turn this script into a generic overview of '{prof.get('main_topic') or prof.get('niche')}'! "
            f"Keep the title, hook, and every scene focused on '{sub_topic}', and do NOT invent unverified real-world dates or numbers about '{sub_topic}'."
        )
    if not text or info["pages"] < 1:
        return (
            f"RESEARCH WARNING: 0 verified reference pages could be retrieved for '{topic}' (niche: {prof.get('niche')}). "
            "Use ONLY broad, universally accepted statements. Do NOT state specific dates, statistics, quotes, or disputed claims."
            + sub_note
        )
    if prof.get("is_ramayana"):
        return (
            "REFERENCE MATERIAL (retrieved from public sources; retell in your own words, never copy sentences):\n"
            + text
            + "\nUse ONLY facts supported by this material or primary Ramayana texts. Name the tradition when tellings differ "
            "(Valmiki Ramayana, Ramcharitmanas, regional or folk tellings) and say \"kuch kathaon mein\" where they vary."
            + sub_note
        )
    return (
        "REFERENCE MATERIAL (retrieved from independent sources; retell in your own words, never copy sentences):\n"
        + text
        + f"\nNiche context: {prof.get('niche')}. Use ONLY facts supported by this material for real-world claims. "
        "Where traditions, interpretations, or sources differ, explicitly state 'according to [source/tradition]' or 'in some accounts'. "
        "Any number, date, or name not backed by the sources must be omitted."
        + sub_note
    )

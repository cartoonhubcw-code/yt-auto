"""Fact research for a topic, before the script is written.

Pulls public reference text (Wikipedia: the focus's main pages plus the best matches for the topic words) and hands it to the
script writer as 'reference material', so scripts are built on retrieved facts instead of only the model's memory. Cached on
disk for 30 days. Never fails the run: with no network the script is written without it (the prompt then says to leave out any
detail the writer is not sure of).

Honest limits: Wikipedia is a good starting point, not scripture. The prompt asks the writer to use only supported facts, to name
the source tradition (Valmiki / Ramcharitmanas / folk telling) and to say 'in some tellings' where traditions differ.
"""
import hashlib
import json
import re
import time
from pathlib import Path

import requests

import focus

CACHE = Path(__file__).with_name("research_cache.json")
API = "https://en.wikipedia.org/w/api.php"
UA = {"User-Agent": "yt-auto-research/1.0 (educational storytelling bot; contact via GitHub repo)"}
MAX_AGE_DAYS = 30
MAX_ENTRIES = 300
PAGE_CHARS = 2600
TOTAL_CHARS = 7000


def _get(params):
    r = requests.get(API, params=dict(params, format="json"), headers=UA, timeout=20)
    r.raise_for_status()
    return r.json()


def extract(title, chars=PAGE_CHARS):
    d = _get(dict(action="query", prop="extracts", explaintext=1, exsectionformat="plain", redirects=1,
                  exchars=chars, titles=title))
    for p in d.get("query", {}).get("pages", {}).values():
        if p.get("extract"):
            return p.get("title", title), re.sub(r"\n{3,}", "\n\n", p["extract"]).strip()
    return None


def search(q, n=3):
    d = _get(dict(action="query", list="search", srsearch=q, srlimit=n))
    return [h["title"] for h in d.get("query", {}).get("search", [])]


def _load():
    try:
        return json.loads(CACHE.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def material(topic, name="ramayana"):
    """Reference text for the topic ('' if nothing could be fetched)."""
    key = hashlib.sha1(f"{name}|{topic}".encode()).hexdigest()[:16]
    cache = _load()
    hit = cache.get(key)
    if hit and time.time() - hit["t"] < MAX_AGE_DAYS * 86400:
        return hit["text"]
    titles = list(focus.get(name)["wiki"])
    try:
        words = re.sub(r"[^\w\s]", " ", topic)
        titles += [t for t in search(f"{words} Ramayana", 3) if t not in titles]
    except Exception as e:  # noqa: BLE001
        print(f"[research] search failed: {str(e)[:120]}")
    parts, used = [], 0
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
            used += len(text)
    text = "\n\n".join(parts)
    if text:
        cache[key] = {"t": time.time(), "text": text, "topic": topic[:80]}
        for k in sorted(cache, key=lambda k: cache[k]["t"])[:-MAX_ENTRIES]:
            del cache[k]
        try:
            CACHE.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass
    print(f"[research] '{topic[:50]}' ({name}): {len(parts)} source pages, {len(text)} chars")
    return text


def prompt_block(topic, name="ramayana"):
    try:
        text = material(topic, name)
    except Exception as e:  # noqa: BLE001
        print(f"[research] skipped: {str(e)[:120]}")
        text = ""
    if not text:
        return ("RESEARCH: no reference text could be fetched. Use only details you are certain are in the Valmiki Ramayana or the "
                "Ramcharitmanas; leave out anything you are unsure of.")
    return ("REFERENCE MATERIAL (retrieved from public sources; retell it in your own words, never copy sentences):\n"
            + text + "\nUse ONLY facts supported by this material or that you are certain of. Prefer what the Valmiki Ramayana says; "
            "name the tradition when you use another one (Ramcharitmanas, regional or folk tellings) and say \"kuch kathaon mein\" "
            "where tellings differ. If the material and your memory disagree, leave the detail out.")

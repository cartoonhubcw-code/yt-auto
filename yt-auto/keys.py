"""Several free Gemini keys: when one hits its free limit the next one is used automatically.

Secrets: GEMINI_API_KEY, GEMINI_API_KEY_2, GEMINI_API_KEY_3 ... (a key may also hold several keys separated by commas).
Use keys from DIFFERENT Google accounts - the free quota is counted per project."""
import os
import time

_COOL = {}          # key -> time (monotonic) until which it is resting after a 429


def all_keys():
    out = []
    names = ["GEMINI_API_KEY"] + [f"GEMINI_API_KEY_{i}" for i in range(2, 9)]
    for n in names:
        for k in os.environ.get(n, "").split(","):
            k = k.strip()
            if k and k not in out:
                out.append(k)
    return out


def ready_keys():
    """Keys that are not resting; if all are resting, the one that recovers first."""
    now = time.monotonic()
    ks = all_keys()
    ok = [k for k in ks if _COOL.get(k, 0) <= now]
    return ok or sorted(ks, key=lambda k: _COOL.get(k, 0))[:1]


def first():
    ks = ready_keys()
    return ks[0] if ks else None


def limited(key, seconds=90):
    """Call when a key got HTTP 429: it rests, the next key takes over."""
    _COOL[key] = time.monotonic() + seconds
    n = all_keys().index(key) + 1 if key in all_keys() else 0
    print(f"[keys] Gemini key #{n} is at its free limit -> using the next key ({len(all_keys())} total)", flush=True)


def have():
    return bool(all_keys())

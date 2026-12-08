"""Several free Gemini keys: when one hits its free limit the next one is used automatically.

Secrets: GEMINI_API_KEY, GEMINI_API_KEY_2, GEMINI_API_KEY_3 ... (a key may also hold several keys separated by commas).
Use keys from DIFFERENT Google accounts/projects - the free quota is counted per project."""
import os
import time

_COOL = {}          # key -> time (monotonic) until which it is resting after a 429
DAILY_REST = 6 * 3600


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
    """Keys that are not resting right now (may be empty)."""
    now = time.monotonic()
    return [k for k in all_keys() if _COOL.get(k, 0) <= now]


def first():
    """A usable key; if every key is resting, the one that recovers first (for harmless calls like listing models)."""
    ks = ready_keys()
    if ks:
        return ks[0]
    ks = all_keys()
    return sorted(ks, key=lambda k: _COOL.get(k, 0))[0] if ks else None


def limited(key, seconds=65, daily=False, why=""):
    """Call when a key got HTTP 429: it rests, the next key takes over."""
    _COOL[key] = time.monotonic() + (DAILY_REST if daily else max(5, min(float(seconds), 120)))
    ks = all_keys()
    n = ks.index(key) + 1 if key in ks else 0
    kind = "DAILY free limit used up (resting for hours)" if daily else f"per-minute limit (resting ~{int(min(float(seconds), 120))} s)"
    print(f"[keys] Gemini key #{n} of {len(ks)}: {kind} {why}".rstrip(), flush=True)


def wait_needed():
    """Seconds until the first resting key is usable again, or None when waiting would not help (daily limit / no keys)."""
    ks = all_keys()
    if not ks:
        return None
    now = time.monotonic()
    waits = [max(0.0, _COOL.get(k, 0) - now) for k in ks]
    best = min(waits)
    return best if best <= 130 else None


def have():
    return bool(all_keys())

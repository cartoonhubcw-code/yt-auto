"""Free LLM access: tries Gemini first, then Groq. Both have free tiers (no card).

Fixes compared with the old version:
  * Quota cooldowns are tracked per (key, MODEL). Gemini's free limits are per model, so
    one exhausted model no longer blocks the other models that still have quota.
  * A request that hit a quota error (429) is never retried on the same model.
  * Server-busy errors (5xx) are not hammered: go to the next model after a short pause.
  * Only bad output (invalid JSON / failed validation) gets ONE retry on the same model.
  * Hard cap on the number of API requests per run (LLM_MAX_REQUESTS, default 30).
  * Short per-minute limits are waited out even when a Groq key exists.
  * The Gemini / Groq model lists are fetched once per run, not on every call.
  * Groq errors now show the real reason (response body) instead of a bare "404".
  * Every failure is printed immediately, so the log shows what really happened.
"""
import json
import os
import re
import time

import requests

import keys

GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"
GROQ_BASE = "https://api.groq.com/openai/v1"
DEFAULT_GEMINI_MODELS = "gemini-3.5-flash,gemini-3.5-flash-lite"
DEFAULT_GROQ_MODELS = "llama-3.3-70b-versatile"

MAX_REQUESTS = int(os.getenv("LLM_MAX_REQUESTS", "30"))   # base cap for 1 key; scales automatically with extra keys
DAILY_COOLDOWN = 6 * 3600                                  # seconds a daily-limited model is skipped

_used = 0                    # generate requests sent in this run
_cool = {}                   # (key, model) -> time.time() when it may be used again
_gemini_models_cache = None
_groq_models_cache = None


def effective_max_requests() -> int:
    """Scale LLM request budget cleanly when multiple free API keys or 'all' (Long+Short) runs are configured."""
    if os.getenv("LLM_MAX_REQUESTS", "").strip():
        return max(10, int(os.getenv("LLM_MAX_REQUESTS")))
    n_keys = max(1, len(keys.all_keys()))
    cap = 30 + (n_keys - 1) * 20
    if "all" in os.getenv("BRIEF_TYPE", "").lower() or "everything" in os.getenv("BRIEF_TYPE", "").lower():
        cap += 15
    return min(90, cap)


class QuotaExhausted(RuntimeError):
    """Every provider failed only because of quota limits (retrying cannot help)."""


class RequestBudgetExceeded(RuntimeError):
    """Too many API requests in one run; stopped to protect the free quota."""


def _clean_json(text: str):
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.S)
    return json.loads(text)


def _count_request():
    global _used
    cap = effective_max_requests()
    if _used >= cap:
        raise RequestBudgetExceeded(
            f"LLM request budget of {cap} reached - stopping to protect the free quota")
    _used += 1


# ----------------------------------------------------------------------------- Gemini
def _gemini_available_models():
    """Return the model IDs this API key can call with generateContent."""
    key = keys.first()
    names = []
    token = None
    for _ in range(5):
        params = {"pageSize": 200}
        if token:
            params["pageToken"] = token
        r = requests.get(f"{GEMINI_BASE}/models", headers={"x-goog-api-key": key},
                         params=params, timeout=60)
        r.raise_for_status()
        data = r.json()
        for m in data.get("models", []):
            if "generateContent" in m.get("supportedGenerationMethods", []):
                names.append(m["name"].removeprefix("models/"))
        token = data.get("nextPageToken")
        if not token:
            break
    return names


def _auto_pick(available):
    """Newest stable text models: gemini-<ver>-flash and -flash-lite only."""
    found = []
    for name in available:
        m = re.match(r"^gemini-(\d+(?:\.\d+)*)-flash(-lite)?$", name)
        if m:
            ver = tuple(int(x) for x in m.group(1).split("."))
            found.append((ver, m.group(2) is None, name))
    found.sort(reverse=True)
    return [name for _, _, name in found[:4]]


def _gemini_models():
    global _gemini_models_cache
    if _gemini_models_cache is not None:
        return _gemini_models_cache
    configured = [m.strip() for m in os.getenv("GEMINI_MODELS", DEFAULT_GEMINI_MODELS).split(",") if m.strip()]
    try:
        available = set(_gemini_available_models())
    except Exception as e:  # noqa: BLE001
        print(f"[llm] could not list Gemini models ({e}); using configured names")
        _gemini_models_cache = configured
        return configured
    ordered = [m for m in configured if m in available]
    for m in _auto_pick(available):
        if m not in ordered:
            ordered.append(m)
    skipped = [m for m in configured if m not in available]
    if skipped:
        print(f"[llm] configured models not available for this key, skipped: {skipped}")
    if not ordered:
        print("[llm] no suitable Gemini models found for this key")
    print(f"[llm] Gemini models in order: {ordered}")
    _gemini_models_cache = ordered
    return ordered


def quota_info(r):
    """(retry seconds or None, is it the DAILY quota?, short message) from a Gemini 429 answer."""
    try:
        err = r.json().get("error", {})
    except Exception:  # noqa: BLE001
        return None, False, ""
    txt = json.dumps(err)
    delay = None
    for d in err.get("details", []) or []:
        rd = d.get("retryDelay") if isinstance(d, dict) else None
        if rd:
            try:
                delay = float(str(rd).rstrip("s"))
            except ValueError:
                pass
    daily = "PerDay" in txt or "per day" in txt.lower()
    return delay, daily, str(err.get("message", ""))[:110]


def _ready_keys(model):
    """Keys that are not cooling down FOR THIS MODEL."""
    now = time.time()
    return [k for k in keys.ready_keys() if _cool.get((k, model), 0) <= now]


def _gemini(prompt: str, model: str, key: str | None = None):
    key = key or keys.first()
    _count_request()
    url = f"{GEMINI_BASE}/models/{model}:generateContent"
    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.8},
    }
    r = requests.post(url, headers={"x-goog-api-key": key}, json=body, timeout=120)
    if r.status_code == 429:
        delay, daily, msg = quota_info(r)
        wait = DAILY_COOLDOWN if daily else (delay or 60) + 2
        _cool[(key, model)] = time.time() + wait      # ONLY this model is paused
        print(f"[keys] {model}: {'DAILY' if daily else 'per-minute'} limit hit - "
              f"pausing only this model for {int(wait)}s")
        raise requests.HTTPError(f"429 {'daily' if daily else 'per-minute'} limit: {msg}", response=r)
    r.raise_for_status()
    return r.json()["candidates"][0]["content"]["parts"][0]["text"]


def _gemini_any_key(prompt: str, model: str):
    ready = _ready_keys(model)
    if not ready:
        raise requests.HTTPError(f"429 {model} is paused (no request sent)")
    err = None
    for key in ready:
        try:
            return _gemini(prompt, model, key)
        except requests.HTTPError as e:
            err = e
            if e.response is not None and e.response.status_code in (429, 500, 503):
                continue                      # limit / busy: try the next key
            raise
    raise err or RuntimeError("no Gemini key")


# ----------------------------------------------------------------------------- Groq
_GROQ_SKIP = re.compile(r"guard|whisper|tts|orpheus|playai|distil|embed|vision|safeguard", re.I)


def _groq_models():
    """Configured Groq models that really exist; if none do, pick current chat models from Groq's list."""
    global _groq_models_cache
    if _groq_models_cache is not None:
        return _groq_models_cache
    configured = [m.strip() for m in os.getenv("GROQ_MODELS", DEFAULT_GROQ_MODELS).split(",") if m.strip()]
    try:
        r = requests.get(f"{GROQ_BASE}/models",
                         headers={"Authorization": f"Bearer {os.environ['GROQ_API_KEY']}"}, timeout=30)
        r.raise_for_status()
        available = [m["id"] for m in r.json().get("data", []) if m.get("active", True)]
    except Exception as e:  # noqa: BLE001
        print(f"[llm] could not list Groq models ({e}); using configured names")
        _groq_models_cache = configured
        return configured
    good = [m for m in configured if m in available]
    if not good:
        chat = [m for m in available if not _GROQ_SKIP.search(m)]
        chat.sort(key=lambda m: (not re.search(r"70b|120b|versatile", m), m))
        good = chat[:2]
        print(f"[llm] Groq models {configured} not found. Using: {good}")
    _groq_models_cache = good
    return good


def _groq(prompt: str, model: str):
    key = os.environ["GROQ_API_KEY"]
    _count_request()
    r = requests.post(
        f"{GROQ_BASE}/chat/completions",
        headers={"Authorization": f"Bearer {key}"},
        json={
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "response_format": {"type": "json_object"},
            "temperature": 0.8,
        },
        timeout=120,
    )
    if not r.ok:
        # show WHY (e.g. "model does not exist"), not just the status code
        raise requests.HTTPError(f"{r.status_code} {r.text[:200]}", response=r)
    return r.json()["choices"][0]["message"]["content"]


def _providers():
    """Ordered list of (label, callable)."""
    out = []
    if keys.have():
        for m in _gemini_models():
            out.append((f"gemini:{m}", lambda p, m=m: _gemini_any_key(p, m)))
    if os.getenv("GROQ_API_KEY"):
        for m in _groq_models():
            out.append((f"groq:{m}", lambda p, m=m: _groq(p, m)))
    return out


# ----------------------------------------------------------------------------- main entry
def _kind(e: Exception) -> str:
    """quota = limit reached, busy = server overloaded / network, http = other API error, bad_output = JSON/validation."""
    if str(e).startswith("429"):
        return "quota"
    if isinstance(e, requests.HTTPError):
        code = getattr(e.response, "status_code", None)
        if code == 429:
            return "quota"
        return "busy" if (code is not None and code >= 500) else "http"
    if isinstance(e, (requests.Timeout, requests.ConnectionError)):
        return "busy"
    return "bad_output"


def generate_json(prompt: str, validate=None):
    """Tries each Gemini model (every key), then Groq.

    * quota error      -> next model at once (never the same model again)
    * server busy      -> short pause, next model
    * other API error  -> next model
    * bad / invalid JSON -> ONE retry on the same model, then next model
    * if only short (per-minute) limits are blocking, waits for them and sweeps again (max 3 sweeps)
    """
    providers = _providers()
    if not providers:
        raise RuntimeError("No LLM key found. Set GEMINI_API_KEY and/or GROQ_API_KEY.")
    errors, kinds = [], []
    for sweep in range(3):
        for label, fn in providers:
            for attempt in range(2):
                try:
                    data = _clean_json(fn(prompt))
                    if validate:
                        validate(data)
                    print(f"[llm] ok via {label}  (requests used this run: {_used}/{effective_max_requests()})")
                    return data
                except RequestBudgetExceeded:
                    raise
                except Exception as e:  # noqa: BLE001
                    kind = _kind(e)
                    errors.append(f"{label} attempt {attempt + 1} [{kind}]: {e}")
                    kinds.append(kind)
                    print(f"[llm] {label} attempt {attempt + 1} failed [{kind}]: {str(e)[:150]}", flush=True)
                    if kind == "bad_output" and attempt == 0:
                        continue              # one retry for bad output only
                    if kind == "busy":
                        time.sleep(2)
                    break
        now = time.time()
        soon = [t - now for t in _cool.values() if 0 < t - now <= 90]
        if sweep < 2 and soon:
            wait = min(soon) + 1
            print(f"[llm] short limit only - waiting {int(wait)}s, then sweeping again ({sweep + 1}/2)", flush=True)
            time.sleep(wait)
            continue
        break
    msg = "\n".join(errors[-8:])
    if kinds and all(k == "quota" for k in kinds):
        raise QuotaExhausted("All LLM providers are out of quota:\n" + msg)
    raise RuntimeError("All LLM providers failed:\n" + msg)

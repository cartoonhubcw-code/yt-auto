"""3-Tier $0 Audio Engine: Freesound CC0 (token) -> Internet Archive CC0 + Kenney CC0 (keyless) -> music.py synth.

Never breaks or leaks non-CC0 licenses onto monetized YouTube videos:
  - Tier 1 (if FREESOUND_API_KEY set): Freesound API v2 strictly filtered to Creative Commons 0
    (`preview-hq-ogg` / `preview-hq-mp3`, no OAuth required).
  - Tier 2 (always free, zero API keys): Internet Archive CC0 / Public Domain audio search +
    Kenney CC0 Interface/SFX WAV mirror.
  - Tier 3 (offline fallback): returns None cleanly so music.py synthesizes audio seamlessly.
"""
import os
import json
import random
import shutil
import subprocess
import time
from pathlib import Path

import requests

CACHE_ROOT = Path(__file__).parent / ".cache" / "audio"
HEADERS = {"User-Agent": "yt-auto-3d-pipeline/1.0 (cc0-audio-cache)"}
INDEX_TTL_SEC = 14 * 86400
MAX_AUDIO_BYTES = 18 * 1024 * 1024


def _env_key() -> str:
    return os.getenv("FREESOUND_API_KEY", "").strip()


def _run_ffmpeg(args: list[str]) -> bool:
    if not shutil.which("ffmpeg"):
        return False
    r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args], capture_output=True, text=True)
    return r.returncode == 0


def _to_wav_pcm(src: Path, dest_wav: Path, max_dur: float | None = None) -> bool:
    cmd = ["-i", str(src)]
    if max_dur:
        cmd += ["-t", f"{max_dur:.3f}"]
    cmd += ["-ac", "2", "-ar", "44100", "-c:a", "pcm_s16le", str(dest_wav)]
    return _run_ffmpeg(cmd) and dest_wav.exists() and dest_wav.stat().st_size > 100


def _cache_download(url: str, dest: Path, timeout: int = 20) -> Path | None:
    if dest.exists() and dest.stat().st_size > 256:
        return dest
    try:
        r = requests.get(url, headers=HEADERS, timeout=timeout)
        if r.status_code == 200 and 256 < len(r.content) <= MAX_AUDIO_BYTES:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(r.content)
            return dest
    except Exception as e:  # noqa: BLE001
        print(f"[audio_sources] download skipped ({str(e)[:80]})")
    return None


# ---------------------------------------------------------------- Tier 1: Freesound API v2 (strict CC0)
def fetch_freesound_cc0(query: str, min_dur: float = 0.2, max_dur: float = 180.0, tag: str = "sfx", seed: int = 0) -> Path | None:
    key = _env_key()
    if not key:
        return None
    cache_dir = CACHE_ROOT / "freesound" / tag
    cache_dir.mkdir(parents=True, exist_ok=True)
    try:
        r = requests.get(
            "https://freesound.org/apiv2/search/text/",
            params={
                "token": key,
                "query": query,
                "filter": f'license:"Creative Commons 0" duration:[{min_dur:.1f} TO {max_dur:.1f}]',
                "fields": "id,name,duration,previews,license",
                "sort": "rating_desc",
                "page_size": 8,
            },
            headers=HEADERS,
            timeout=12,
        )
        if r.status_code != 200:
            return None
        results = r.json().get("results") or []
        safe = [
            s for s in results
            if isinstance(s, dict) and (
                "creative commons 0" in str(s.get("license") or "").lower()
                or "/zero/1.0" in str(s.get("license") or "").lower()
            )
        ]
        if not safe:
            return None
        pick = safe[seed % min(len(safe), 4)]
        previews = pick.get("previews") or {}
        url = previews.get("preview-hq-ogg") or previews.get("preview-hq-mp3") or previews.get("preview-lq-ogg")
        if not url:
            return None
        ext = ".ogg" if ".ogg" in str(url).lower() else ".mp3"
        dest = cache_dir / f"fs_{pick['id']}{ext}"
        return _cache_download(str(url), dest)
    except Exception as e:  # noqa: BLE001
        print(f"[audio_sources] freesound skipped ({str(e)[:80]})")
        return None


# ---------------------------------------------------------------- Tier 2A: Internet Archive CC0 / Public Domain (keyless)
def fetch_archive_cc0(query: str, seed: int = 0) -> Path | None:
    cache_dir = CACHE_ROOT / "archive"
    cache_dir.mkdir(parents=True, exist_ok=True)
    try:
        r = requests.get(
            "https://archive.org/advancedsearch.php",
            params={
                "q": f"({query}) AND mediatype:audio AND (licenseurl:*publicdomain* OR licenseurl:*zero/1.0*)",
                "fl[]": "identifier,title",
                "sort[]": "downloads desc",
                "rows": 8,
                "output": "json",
            },
            headers=HEADERS,
            timeout=12,
        )
        if r.status_code != 200:
            return None
        docs = ((r.json().get("response") or {}).get("docs")) or []
        if not docs:
            return None
        doc = docs[seed % min(len(docs), 4)]
        ident = doc.get("identifier")
        if not ident:
            return None
        meta_r = requests.get(f"https://archive.org/metadata/{ident}", headers=HEADERS, timeout=12)
        if meta_r.status_code != 200:
            return None
        files = meta_r.json().get("files") or []
        chosen = None
        for f in files:
            nm = str(f.get("name") or "")
            sz = int(f.get("size") or 0) if str(f.get("size") or "").isdigit() else 0
            if nm.lower().endswith((".mp3", ".ogg", ".wav")) and (0 == sz or 30_000 <= sz <= MAX_AUDIO_BYTES):
                chosen = nm
                if nm.lower().endswith(".mp3"):
                    break
        if not chosen:
            return None
        ext = Path(chosen).suffix.lower()
        dl_url = f"https://archive.org/download/{ident}/{chosen}"
        safe_id = "".join(c for c in ident if c.isalnum() or c in "-_")[:48]
        return _cache_download(dl_url, cache_dir / f"ia_{safe_id}{ext}")
    except Exception as e:  # noqa: BLE001
        print(f"[audio_sources] archive.org skipped ({str(e)[:80]})")
        return None


# ---------------------------------------------------------------- Tier 2B: Kenney CC0 Sound Pack (keyless GitHub raw)
_KENNEY_STEMS = {
    "pop": ("drop_", "confirmation_", "select_"),
    "tick": ("click_", "tick_", "switch_"),
    "sparkle": ("confirmation_", "maximize_", "open_"),
    "clunk": ("toggle_", "latch_", "back_"),
    "whoosh": ("minimize_", "maximize_", "scroll_"),
}


def _load_kenney_tree() -> list[str]:
    kdir = CACHE_ROOT / "kenney"
    kdir.mkdir(parents=True, exist_ok=True)
    idx = kdir / "tree.json"
    if idx.exists():
        try:
            if time.time() - idx.stat().st_mtime < INDEX_TTL_SEC:
                data = json.loads(idx.read_text(encoding="utf-8"))
                if isinstance(data, list) and data:
                    return data
        except Exception:  # noqa: BLE001
            pass
    try:
        r = requests.get(
            "https://api.github.com/repos/Calinou/kenney-interface-sounds/git/trees/HEAD?recursive=1",
            headers=HEADERS,
            timeout=10,
        )
        if r.status_code == 200:
            wavs = [
                str(node.get("path"))
                for node in (r.json().get("tree") or [])
                if isinstance(node, dict) and str(node.get("path") or "").lower().endswith(".wav")
            ]
            if wavs:
                idx.write_text(json.dumps(wavs), encoding="utf-8")
                return wavs
    except Exception:  # noqa: BLE001
        pass
    return []


def fetch_kenney_sfx(kind: str) -> Path | None:
    stems = _KENNEY_STEMS.get(kind)
    if not stems:
        return None
    wavs = _load_kenney_tree()
    if not wavs:
        return None
    matches = [p for p in wavs if any(st in Path(p).name.lower() for st in stems)]
    if not matches:
        return None
    pick = matches[0]
    url = f"https://raw.githubusercontent.com/Calinou/kenney-interface-sounds/main/{pick}"
    return _cache_download(url, CACHE_ROOT / "kenney" / Path(pick).name)


# ---------------------------------------------------------------- Unified Story Resolvers
def _bgm_queries(music_style: str, domain_style: str) -> tuple[str, str]:
    ds = (domain_style or "").lower()
    ms = (music_style or "mystery_suspense").lower()
    if ds == "pixel_voxel":
        setup = "calm ambient piano marimba peaceful game loop"
    elif ds in ("stud_plastic", "sci_fi_neon"):
        setup = "upbeat electronic synth game loop"
    elif ds == "heroic_epic" or ms == "heroic_epic":
        setup = "epic orchestral adventure cinematic background"
    elif ms == "playful_comedy" or ds == "stylized_cartoon":
        setup = "playful comedy cartoon pizzicato upbeat background"
    elif ms == "calm_wonder":
        setup = "peaceful ambient acoustic wonder instrumental"
    else:
        setup = "mystery suspense dark cinematic tension loop"
    climax = "epic dramatic intense action orchestral climax" if ms in ("heroic_epic", "mystery_suspense") else "upbeat triumphant happy energetic finale loop"
    return setup, climax


def _clip_quality(path: Path):
    """Objective 'is this clip pleasant to sit under a voice' penalty (lower = better): clipping, crushed loudness,
    wild dynamics. None if it can't be measured."""
    import re
    import subprocess
    try:
        r = subprocess.run(["ffmpeg", "-nostats", "-hide_banner", "-t", "90", "-i", str(path), "-af", "ebur128=peak=true",
                            "-f", "null", "-"], capture_output=True, text=True, timeout=60)
        txt = r.stderr or ""
        i = float(re.findall(r"I:\s+(-?\d+(?:\.\d+)?)\s+LUFS", txt)[-1])
        lra = float(re.findall(r"LRA:\s+(-?\d+(?:\.\d+)?)\s+LU", txt)[-1])
        tp = float(re.findall(r"Peak:\s+(-?\d+(?:\.\d+)?)\s+dBFS", txt)[-1])
    except Exception:  # noqa: BLE001
        return None
    pen = 0.0
    pen += 6.0 if tp > -0.3 else 0.0            # clipped / harsh
    pen += 3.0 if i > -10.0 else 0.0            # crushed loud, fatiguing
    pen += 4.0 if i < -38.0 else 0.0            # nearly silent / noise floor
    pen += max(0.0, lra - 10.0)                 # sudden loud/quiet jumps do not sit under speech
    return pen


def _pick_cc0_bgm(query: str, seed: int) -> Path | None:
    cands: list[Path] = []
    for k in range(4):
        p = fetch_freesound_cc0(query, min_dur=20.0, max_dur=300.0, tag="bgm", seed=seed + k)
        if p and p not in cands:
            cands.append(p)
    if cands:
        scored = [(_clip_quality(c), c) for c in cands]
        ok = [(q, c) for q, c in scored if q is not None]
        if ok:
            q, best = min(ok, key=lambda t: t[0])
            print(f"[audio:cc0] BGM candidates {[(c.name, None if q_ is None else round(q_, 1)) for q_, c in scored]} -> {best.name}")
            return best
        return cands[0]
    return fetch_archive_cc0(query, seed=seed)


def _probe_dur(path: Path) -> float:
    import subprocess
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                           capture_output=True, text=True, timeout=30)
        return float((r.stdout or "0").strip() or 0)
    except Exception:  # noqa: BLE001
        return 0.0


def _loop_to(src: Path, dur: float, out_wav: Path, xf: float = 1.5) -> bool:
    """Make `dur` seconds from `src`, repeating it with a crossfade at every seam (no clicks / hard loop points)."""
    import math
    d = _probe_dur(src)
    if d <= 1.0:
        return False
    base = ["-ac", "2", "-ar", "44100", "-c:a", "pcm_s16le", str(out_wav)]
    if d >= dur + 0.5:
        return _run_ffmpeg(["-i", str(src), "-t", f"{dur:.3f}", *base])
    xf = min(xf, d / 3.0)
    n = int(math.ceil((dur - xf) / max(1.0, d - xf))) + 1
    args = []
    for _ in range(n):
        args += ["-i", str(src)]
    chain, prev = [], "0:a"
    for i in range(1, n):
        chain.append(f"[{prev}][{i}:a]acrossfade=d={xf:.2f}:c1=tri:c2=tri[x{i}]")
        prev = f"x{i}"
    return _run_ffmpeg(args + ["-filter_complex", ";".join(chain), "-map", f"[{prev}]", "-t", f"{dur:.3f}", *base])


def build_bgm_wav(
    duration: float,
    out_wav: Path,
    music_style: str = "mystery_suspense",
    domain_style: str = "",
    scene_cues=None,
    seed: int = 0,
) -> Path | None:
    """Resolve CC0 BGM (Freesound -> Internet Archive), loop/crossfade Setup->Climax, and write 44.1kHz stereo WAV."""
    setup_q, climax_q = _bgm_queries(music_style, domain_style)
    t_setup = _pick_cc0_bgm(setup_q, seed=seed)
    if not t_setup:
        return None

    climax_t = None
    for want_cue in ("climax", "heroic", "reveal", "tense"):
        for item in (scene_cues or []):
            if len(item) >= 3 and str(item[2]).lower() == want_cue and 2.0 <= float(item[0]) <= max(2.5, duration - 2.0):
                climax_t = float(item[0])
                break
        if climax_t is not None:
            break
    t_climax = _pick_cc0_bgm(climax_q, seed=seed + 1) if climax_t is not None else None

    out_wav = Path(out_wav)
    tmpd = out_wav.parent
    if t_climax and t_climax != t_setup and climax_t is not None:
        xf = 0.85
        d1 = max(1.2, climax_t)
        d2 = max(1.5, duration - climax_t + xf)
        a0, a1 = tmpd / "_bgm_a0.wav", tmpd / "_bgm_a1.wav"
        if _loop_to(t_setup, d1, a0) and _loop_to(t_climax, d2, a1):
            ok = _run_ffmpeg([
                "-i", str(a0), "-i", str(a1), "-filter_complex",
                f"[0:a][1:a]acrossfade=d={xf:.2f}:c1=tri:c2=tri,afade=t=in:st=0:d=0.8,"
                f"afade=t=out:st={max(0.2, duration - 2.2):.2f}:d=2.2[m]",
                "-map", "[m]", "-t", f"{duration:.3f}", "-ac", "2", "-ar", "44100", "-c:a", "pcm_s16le", str(out_wav),
            ])
            if ok and out_wav.exists():
                print(f"[audio:cc0] 2-act BGM crossfade at {climax_t:.1f}s ({t_setup.name} -> {t_climax.name})")
                return out_wav

    loop_wav = tmpd / "_bgm_loop.wav"
    if _loop_to(t_setup, duration, loop_wav):
        ok = _run_ffmpeg([
            "-i", str(loop_wav),
            "-af", f"afade=t=in:st=0:d=0.8,afade=t=out:st={max(0.2, duration - 2.2):.2f}:d=2.2",
            "-t", f"{duration:.3f}", "-ac", "2", "-ar", "44100", "-c:a", "pcm_s16le", str(out_wav),
        ])
        if ok and out_wav.exists():
            print(f"[audio:cc0] BGM resolved from CC0 source ({t_setup.name})")
            return out_wav
    return None


def build_ambience_wav(duration: float, env_spans, out_wav: Path) -> Path | None:
    """Resolve CC0 world ambience bed (Freesound -> Internet Archive) matched to primary scene env/mood."""
    primary_env, primary_mood = "suburban_street", "daylight"
    if env_spans:
        _, _, primary_env, primary_mood = env_spans[0]
    if str(primary_mood) == "night":
        q = "night crickets outdoor wind ambience"
    elif str(primary_env) == "arena":
        q = "stadium crowd ambience murmur"
    elif str(primary_env) in ("indoor_room", "tech_lab"):
        q = "indoor room tone quiet hum ambience"
    elif str(primary_env) in ("park_hill", "temple_courtyard"):
        q = "forest birds wind breeze nature ambience"
    else:
        q = "suburban street outdoor daylight wind ambience"
    src = fetch_freesound_cc0(q, min_dur=6.0, max_dur=180.0, tag="amb") or fetch_archive_cc0(q)
    if not src:
        return None
    out_wav = Path(out_wav)
    ok = _run_ffmpeg([
        "-stream_loop", "-1", "-i", str(src),
        "-af", f"volume=0.22,afade=t=in:st=0:d=0.6,afade=t=out:st={max(0.2, duration - 1.2):.2f}:d=1.2",
        "-t", f"{duration:.3f}", "-ac", "2", "-ar", "44100", "-c:a", "pcm_s16le", str(out_wav),
    ])
    return out_wav if (ok and out_wav.exists()) else None


_SFX_QUERIES = {
    "footstep": "single footstep ground tap",
    "bell": "bicycle bell ring",
    "clunk": "metal lever switch clunk",
    "cheer": "small crowd cheer applause",
    "whoosh": "fast air whoosh swish",
    "hit": "punch thud impact sound",
    "thud": "heavy landing thud",
    "pop": "cartoon bubble pop",
    "tick": "soft click pop",
    "sparkle": "magic chime sparkle",
    "hiss": "steam mist hiss",
}


def resolve_sfx_clips(kinds_needed: set[str], work_dir: Path) -> dict[str, Path]:
    """Resolve real CC0 WAV clips (Freesound CC0 -> Kenney CC0) for requested SFX kinds."""
    out: dict[str, Path] = {}
    conv_dir = Path(work_dir) / "_sfx_cc0"
    for k in sorted(kinds_needed):
        if k not in _SFX_QUERIES:
            continue
        raw = None
        q = _SFX_QUERIES[k]
        raw = fetch_freesound_cc0(q, min_dur=0.05, max_dur=2.5, tag="sfx")
        if raw is None:
            raw = fetch_kenney_sfx(k)
        if raw and raw.exists():
            conv_dir.mkdir(parents=True, exist_ok=True)
            wav_p = conv_dir / f"{k}.wav"
            if _to_wav_pcm(raw, wav_p, max_dur=1.6):
                out[k] = wav_p
    return out

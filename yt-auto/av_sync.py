"""Audio that is LOCKED to the picture: beat-grid music, realistic content-matched SFX and ambience (NumPy only).

What was wrong before: the music ran on a fixed tempo from second 0 (kicks and chord changes never landed on the cuts),
a random downloaded track could replace it, whoosh sounds peaked ~0.27 s AFTER the cut, and cartoon sounds (boing, cheer)
were triggered for photoreal scenes.

How it works now (one shared timeline):
  1. build_grid():   every scene gets a whole number of beats, so scene starts are ALWAYS downbeats. The tempo bends by
                     a few percent from scene to scene instead of ignoring the edit.
  2. snap_bounds():  shot cuts inside a scene are moved onto the nearest beat (photoreal.py uses this when cutting shots).
  3. compose():      music is written note by note on those exact beat times: chord change + kick + sub boom on every
                     scene start, a rising swell into it, drum fills before louder scenes, sidechain pump, energy per scene.
  4. sfx_events():   whoosh/swell PEAKS exactly on every cut; keyword sounds placed on the exact spoken word; none of the
                     cartoon sounds. Every sound has an 'anchor' (the instant you hear it) that is put on the event time.
  5. ambience:       a real-world bed per scene (wind, city, forest, water, fire, crowd, night, indoor, temple, space).
"""
import math
import random
import wave
import zlib

import numpy as np

try:
    from scipy.signal import lfilter
except Exception:  # noqa: BLE001
    lfilter = None

SR = 44100

MOODS = ("calm_wonder", "mystery_suspense", "heroic_epic", "warm_uplifting", "dark_tense")
AMBIENCE = ("wind", "city", "forest", "water", "fire", "crowd", "night", "indoor", "temple", "space", "none")
SFX_KINDS = ("whoosh", "swell", "boom", "hit", "thud", "tick", "footstep", "bell", "clunk", "pop", "gust", "splash",
             "rumble", "chime", "stinger", "riser")
CUE_ENERGY = {"calm": 1, "playful": 3, "tension": 3, "heroic": 4, "climax": 5}

PROGRESSIONS = {      # semitone offsets from the root, one chord per bar
    "calm_wonder": [[0, 4, 7, 14], [7, 11, 14], [9, 12, 16], [5, 9, 12, 16]],
    "warm_uplifting": [[0, 4, 7], [9, 12, 16], [5, 9, 12], [7, 11, 14]],
    "mystery_suspense": [[0, 3, 7], [8, 12, 15], [3, 7, 10], [10, 14, 17]],
    "heroic_epic": [[0, 3, 7], [8, 12, 15], [5, 8, 12], [10, 14, 17]],
    "dark_tense": [[0, 3, 7], [1, 5, 8], [0, 3, 7], [7, 10, 14]],
}
ROOTS = {"calm_wonder": (48, 50, 53), "warm_uplifting": (48, 50, 53), "mystery_suspense": (45, 47, 50),
         "heroic_epic": (45, 48, 50), "dark_tense": (43, 45, 46)}
BPM = {"calm_wonder": (74, 84), "warm_uplifting": (92, 104), "mystery_suspense": (82, 92),
       "heroic_epic": (96, 108), "dark_tense": (80, 90)}


# ------------------------------------------------------------------ small DSP helpers
def _lp(x, alpha):
    a = min(0.99, max(0.001, float(alpha)))
    if lfilter is not None:
        return lfilter([a], [1.0, -(1.0 - a)], x)
    out = np.empty_like(x)
    y = float(x[0]) if len(x) else 0.0
    for i in range(len(x)):
        y += a * (float(x[i]) - y)
        out[i] = y
    return out


def _bandnoise(n, lo, hi, rng):
    spec = np.fft.rfft(rng.standard_normal(n))
    f = np.fft.rfftfreq(n, 1.0 / SR)
    mask = ((f >= lo) & (f <= hi)).astype(np.float64)
    mask = _lp(mask, 0.15) if len(mask) > 8 else mask          # soft band edges
    x = np.fft.irfft(spec * mask, n)
    return x / (float(np.std(x)) or 1.0)


def _note(buf, t0, dur, freq, amp, attack=0.01, release=0.1, harm=(1.0,), decay=None, lp=None):
    i0 = int(round(t0 * SR))
    n = int(dur * SR)
    if i0 < 0 or i0 >= len(buf) or n <= 0:
        return
    n = min(n, len(buf) - i0)
    t = np.arange(n) / SR
    w = np.zeros(n)
    for k, h in enumerate(harm, start=1):
        if freq * k < SR / 2.2:
            w += h * np.sin(2 * np.pi * freq * k * t)
    env = np.ones(n)
    a = max(1, min(n, int(attack * SR)))
    r = max(1, min(n, int(release * SR)))
    env[:a] = np.linspace(0, 1, a)
    if r < n:
        env[-r:] *= np.linspace(1, 0, r)
    if decay:
        env *= np.exp(-t * decay)
    seg = amp * w * env
    if lp is not None and n > 32:
        seg = _lp(seg, lp)
    buf[i0:i0 + n] += seg


def _hz(m):
    return 440.0 * 2 ** ((m - 69) / 12)


def _put(buf, t0, seg, gain=1.0):
    i0 = int(round(t0 * SR))
    if i0 < 0:
        seg = seg[-i0:]
        i0 = 0
    m = min(len(seg), len(buf) - i0)
    if m > 0:
        buf[i0:i0 + m] += seg[:m] * gain


def _kick(amp=1.0):
    n = int(0.30 * SR)
    t = np.arange(n) / SR
    f = 46 + 110 * np.exp(-t * 34)
    ph = 2 * np.pi * np.cumsum(f) / SR
    click = np.exp(-t * 400) * 0.35
    return (np.tanh(1.5 * np.sin(ph)) * np.exp(-t * 11) + click) * amp


def _snare(rng, amp=1.0):
    n = int(0.20 * SR)
    t = np.arange(n) / SR
    body = np.sin(2 * np.pi * (190 + 70 * np.exp(-t * 45)) * t) * np.exp(-t * 24)
    nz = np.diff(rng.standard_normal(n), prepend=0) * np.exp(-t * 20) * 0.6
    return (body * 0.6 + nz) * amp


def _hat(rng, amp=1.0, dur=0.05):
    n = int(dur * SR)
    nz = np.diff(rng.standard_normal(n), prepend=0)
    return nz * np.exp(-np.arange(n) / SR * 90) * amp


def _boom(amp=1.0, dur=1.3):
    n = int(dur * SR)
    t = np.arange(n) / SR
    low = np.sin(2 * np.pi * (38 + 70 * np.exp(-t * 9)) * t) * np.exp(-t * 2.6)
    rng = np.random.default_rng(11)
    burst = _lp(rng.standard_normal(n), 0.06) * np.exp(-t * 7) * 0.5
    return (low * 0.95 + burst) * amp


def _swell(dur=0.9, seed=3, amp=1.0):
    """Reverse-cymbal style rise that ARRIVES on its last sample (the cut)."""
    n = int(dur * SR)
    rng = np.random.default_rng(seed)
    x = rng.standard_normal(n)
    dark, bright = _lp(x, 0.05), np.diff(x, prepend=0)
    p = np.linspace(0, 1, n)
    out = (dark * (1 - p) + bright * 0.55 * p) * (p ** 2.2)
    out[-int(0.01 * SR):] *= np.linspace(1, 0, int(0.01 * SR))
    return out / (float(np.max(np.abs(out))) or 1) * 0.7 * amp


# ------------------------------------------------------------------ 1. grid
def pick_bpm(mood: str, seed: int) -> int:
    lo, hi = BPM.get(mood, BPM["mystery_suspense"])
    return random.Random(seed).randint(lo, hi)


def build_grid(Ls, bpm: int, bend: float = 0.12):
    """One entry per scene: start, length, number of beats, beat length. Scene starts are always downbeats."""
    base, t, out = 60.0 / bpm, 0.0, []
    for L in Ls:
        L = float(L)
        nb = max(2, int(round(L / base)))
        lo = max(2, int(math.ceil(L / (base * (1 + bend)))))
        hi = max(lo, int(math.floor(L / (base * (1 - bend)))))
        nb = min(max(nb, lo), hi)
        out.append({"start": t, "len": L, "n": nb, "beat": L / nb})
        t += L
    return out


def snap_bounds(bounds, beat: float, min_len: float = 1.1):
    """Move the interior shot cuts onto the nearest beat of the scene (keeps first/last bound, keeps shots >= min_len)."""
    if len(bounds) <= 2 or beat <= 0:
        return list(bounds)
    out = [bounds[0]]
    for b in bounds[1:-1]:
        s = round(b / beat) * beat
        if s - out[-1] >= min_len and bounds[-1] - s >= min_len:
            out.append(s)
    out.append(bounds[-1])
    return out


# ------------------------------------------------------------------ 2. music
def derive_energies(n: int, given=None, cues=None):
    """Energy 1-5 per scene: from the plan if present, else from cue words, else a rising story arc (hook strong)."""
    out = []
    for i in range(n):
        e = None
        if given and i < len(given) and given[i]:
            try:
                e = int(given[i])
            except (TypeError, ValueError):
                e = None
        if e is None and cues and i < len(cues) and cues[i]:
            e = CUE_ENERGY.get(str(cues[i]).lower())
        if e is None:
            p = i / max(1, n - 1)
            e = 4 if i == 0 else (2 if p < 0.25 else (3 if p < 0.65 else (4 if p < 0.9 else 3)))
        out.append(max(1, min(5, e)))
    return out


def compose(grid, path, mood, energies, seed, cut_times=(), tail=2.0):
    """Beat-locked cinematic music. Every note is placed on the grid, so scene starts get chord change + kick + sub boom."""
    mood = mood if mood in PROGRESSIONS else "mystery_suspense"
    rng = random.Random(seed)
    nrng = np.random.default_rng(seed)
    root = rng.choice(ROOTS[mood])
    prog = PROGRESSIONS[mood]
    end = grid[-1]["start"] + grid[-1]["len"]
    n = int((end + tail) * SR)
    padL, padR, bass, pluck, perc, fx = (np.zeros(n) for _ in range(6))
    kick_times = []
    mean_beat = float(np.mean([g["beat"] for g in grid]))
    kick_s, snare_s, hat_s = _kick(), _snare(nrng), _hat(nrng)
    boom_s = _boom()
    bar_no = 0
    for si, g in enumerate(grid):
        e = energies[si] if si < len(energies) else 3
        nxt = energies[si + 1] if si + 1 < len(energies) else e
        t0, beat, nb = g["start"], g["beat"], g["n"]
        # ---- lead-in: a swell that arrives exactly on this scene's downbeat, stronger before louder scenes
        if si > 0:
            sw = _swell(min(1.0, beat * 2.2), seed + si, amp=0.10 + 0.03 * e)
            _put(fx, t0 - len(sw) / SR, sw)
        # ---- the scene-start hit: kick + deep boom (size follows energy)
        _put(perc, t0, kick_s, 0.26 + 0.07 * e)
        _put(perc, t0, boom_s, (0.06 + 0.035 * e) if si > 0 else 0.20)
        kick_times.append(t0)
        for k in range(nb):
            tb = t0 + k * beat
            bp = k % 4
            if bp == 0:
                bar_no += 1
                chord = prog[(bar_no - 1) % len(prog)]
                bar_len = min(4, nb - k) * beat
                # pad: two detuned voices per chord note, one per channel (wide, warm), sustained over the bar
                for off in chord:
                    f = _hz(root + 12 + off)
                    amp = 0.020 + 0.006 * e
                    _note(padL, tb, bar_len + 0.5, f, amp, attack=0.32 if k else 0.18, release=0.7,
                          harm=(1, 0.5, 0.33, 0.25, 0.2), lp=0.07)
                    _note(padR, tb, bar_len + 0.5, f * 1.004, amp, attack=0.32 if k else 0.18, release=0.7,
                          harm=(1, 0.5, 0.33, 0.25, 0.2), lp=0.07)
                _note(bass, tb, min(1.9, bar_len * 0.55), _hz(root + chord[0] - 12), 0.17 + 0.012 * e,
                      attack=0.012, release=0.25, harm=(1.0, 0.28, 0.07), decay=1.5, lp=0.2)
            if bp == 2 and e >= 2:
                chord = prog[(bar_no - 1) % len(prog)]
                _note(bass, tb, beat * 1.4, _hz(root + chord[0] - 12), 0.13 + 0.01 * e, attack=0.012, release=0.2,
                      harm=(1.0, 0.25), decay=2.0, lp=0.2)
            # drums
            if k > 0 and (bp == 0 or (bp == 2 and e >= 2) or (bp == 3 and e >= 5)):
                _put(perc, tb, kick_s, 0.15 + 0.045 * e)
                kick_times.append(tb)
            if e >= 3 and bp in (1, 3):
                _put(perc, tb, snare_s, 0.07 + 0.025 * e)
            elif e == 2 and bp == 3:
                _put(perc, tb, snare_s, 0.05)
            if e >= 2:
                _put(perc, tb + beat / 2, hat_s, 0.010 + 0.006 * e)
                if e >= 4:
                    _put(perc, tb, hat_s, 0.008 + 0.004 * e)
            # plucked melody on the grid: sparse when calm, eighths when intense
            chord = prog[(bar_no - 1) % len(prog)]
            tones = [root + 24 + o for o in chord] + [root + 36 + chord[0]]
            steps = [(0.0, 0)] if e == 1 and bp in (0, 2) else ([(0.0, 0)] if e == 2 else [(0.0, 0), (0.5, 1)])
            if e == 1 and bp not in (0, 2):
                steps = []
            for sub, j in steps:
                idx = (k * 2 + (1 if sub else 0) + si) % len(tones) if e >= 3 else (k // 2 + si) % len(tones)
                _note(pluck, tb + sub * beat, 0.7, _hz(tones[idx]), 0.050 + 0.007 * e, attack=0.004, release=0.25,
                      harm=(1.0, 0.34, 0.12), decay=5.5)
        # ---- fill into a louder / climax scene: 16th snare roll on the last beat, ending right before the downbeat
        if (nxt > e or nxt >= 5) and nb >= 3:
            tb = t0 + (nb - 1) * beat
            for q in range(4):
                _put(perc, tb + q * beat / 4, snare_s, 0.05 + 0.025 * q)
    # ---- accents on shot cuts that fall inside a scene (they were snapped to beats by photoreal.py)
    starts = {round(g["start"], 3) for g in grid}
    for ct in cut_times:
        if round(ct, 3) in starts:
            continue
        _put(perc, ct, snare_s, 0.10)
        sw = _swell(0.30, 99, amp=0.07)
        _put(fx, ct - len(sw) / SR, sw)
    # ---- sidechain pump: pad/pluck breathe on every kick (tempo-locked groove)
    pump = np.zeros(n)
    k_env = np.exp(-np.arange(int(0.28 * SR)) / SR / 0.10)
    for tk in kick_times:
        i0 = int(tk * SR)
        m = min(len(k_env), n - i0)
        if m > 0:
            pump[i0:i0 + m] = np.maximum(pump[i0:i0 + m], k_env[:m])
    gate = 1.0 - 0.38 * pump
    d = max(1, int(mean_beat * 0.75 * SR))
    echo = np.zeros(n)
    echo[d:] += 0.30 * pluck[:-d]
    echo[2 * d:] += 0.14 * pluck[:-2 * d]
    left = padL * gate + bass + pluck * (1 - 0.15 * pump) + echo + perc + fx
    right = padR * gate + bass * 0.97 + np.roll(pluck, int(0.006 * SR)) * 0.9 + np.roll(echo, int(0.012 * SR)) + perc + fx
    import music as _m                      # reuse the stereo room reverb
    left, right = _m._stereo_reverb(left, right, mix=0.26)
    st = np.stack([left, right], axis=1)
    st = np.tanh(1.25 * st) / np.tanh(1.25)                     # gentle tape-style saturation, glues the layers
    st = st[: int((end + tail) * SR)]
    fo = min(len(st), int(2.4 * SR))
    st[-fo:] *= np.linspace(1, 0, fo)[:, None]
    fi = min(len(st), int(0.25 * SR))
    st[:fi] *= np.linspace(0.4, 1, fi)[:, None]
    peak = float(np.max(np.abs(st))) or 1.0
    _write(path, st / peak * 0.56)
    return path


# ------------------------------------------------------------------ 3. SFX (peak-aligned, realistic)
_LIB = {}


def _lib(kind: str):
    """-> (samples, anchor_seconds): the anchor is the instant that should coincide with the event time."""
    if kind in _LIB:
        return _LIB[kind]
    rng = np.random.default_rng(zlib.crc32(kind.encode()) % 9973 + 7)
    t = lambda d: np.arange(int(d * SR)) / SR  # noqa: E731
    if kind == "whoosh":
        n = int(0.62 * SR)
        x = _lp(rng.standard_normal(n), 0.20) * 0.6 + np.diff(rng.standard_normal(n), prepend=0) * 0.25
        env = np.sin(np.pi * (np.arange(n) / n) ** 0.85) ** 2
        s, anchor = x * env, 0.62 * 0.5
    elif kind == "swell":
        s, anchor = _swell(0.85, 5), 0.85
    elif kind == "boom":
        s, anchor = _boom(), 0.0
    elif kind == "hit":
        tt = t(0.45)
        s = (np.sin(2 * np.pi * (56 + 90 * np.exp(-tt * 28)) * tt) * np.exp(-tt * 9) * 0.85
             + rng.standard_normal(len(tt)) * np.exp(-tt * 45) * 0.35)
        anchor = 0.0
    elif kind == "thud":
        tt = t(0.32)
        s = (np.sin(2 * np.pi * (70 + 60 * np.exp(-tt * 30)) * tt) * np.exp(-tt * 14)
             + _lp(rng.standard_normal(len(tt)), 0.1) * np.exp(-tt * 30) * 0.5)
        anchor = 0.0
    elif kind == "tick":
        tt = t(0.07)
        s = np.sin(2 * np.pi * (1500 + 900 * np.exp(-tt * 70)) * tt) * np.exp(-tt * 70) * 0.5
        anchor = 0.0
    elif kind == "footstep":
        tt = t(0.16)
        s = (_lp(rng.standard_normal(len(tt)), 0.12) * np.exp(-tt * 38) * 0.9
             + np.sin(2 * np.pi * 85 * tt) * np.exp(-tt * 28) * 0.5)
        anchor = 0.0
    elif kind == "bell" or kind == "chime":
        f0 = 660 if kind == "bell" else 1175
        tt = t(1.6)
        s = sum(a * np.sin(2 * np.pi * f0 * r * tt) * np.exp(-tt * d)
                for r, a, d in ((1.0, 0.6, 2.6), (2.01, 0.3, 3.6), (2.76, 0.18, 4.6), (5.4, 0.08, 7.0))) * 0.55
        anchor = 0.0
    elif kind == "clunk":
        tt = t(0.22)
        s = (np.sin(2 * np.pi * 140 * tt) * np.exp(-tt * 26) + _lp(rng.standard_normal(len(tt)), 0.25) * np.exp(-tt * 40) * 0.4) * 0.8
        anchor = 0.0
    elif kind == "pop":
        tt = t(0.09)
        s = np.sin(2 * np.pi * (520 + 700 * np.exp(-tt * 55)) * tt) * np.exp(-tt * 48) * 0.7
        anchor = 0.0
    elif kind == "gust":
        n = int(1.5 * SR)
        s = _bandnoise(n, 250, 2200, rng) * np.sin(np.pi * np.linspace(0, 1, n)) ** 1.6 * 0.35
        anchor = 0.6
    elif kind == "splash":
        n = int(0.8 * SR)
        tt = np.arange(n) / SR
        s = _bandnoise(n, 1800, 9000, rng) * np.exp(-tt * 7) * 0.45
        for _ in range(6):
            f = rng.uniform(600, 1600)
            t0 = int(rng.uniform(0.05, 0.4) * SR)
            seg = np.sin(2 * np.pi * (f + 900 * tt[: int(0.12 * SR)]) * tt[: int(0.12 * SR)]) * np.exp(-tt[: int(0.12 * SR)] * 30) * 0.12
            s[t0:t0 + len(seg)] += seg[: max(0, n - t0)]
        anchor = 0.0
    elif kind == "rumble":
        n = int(1.8 * SR)
        s = _bandnoise(n, 25, 130, rng) * np.sin(np.pi * np.linspace(0, 1, n)) ** 1.3 * 0.55
        anchor = 0.5
    elif kind == "stinger":
        tt = t(0.9)
        s = ((np.sin(2 * np.pi * 98 * tt) + np.sin(2 * np.pi * 147 * tt) * 0.7 + np.sin(2 * np.pi * 233 * tt) * 0.4)
             * np.exp(-tt * 3.2) * 0.35)
        anchor = 0.0
    elif kind == "riser":
        s, anchor = _swell(1.4, 8), 1.4
    else:
        s, anchor = np.zeros(8), 0.0
    if kind in ("whoosh", "gust", "rumble"):        # anchor = where the sound is really loudest (not where we assumed)
        sm = np.convolve(np.abs(s), np.ones(int(0.03 * SR)) / int(0.03 * SR), "same")
        anchor = float(np.argmax(sm)) / SR
    elif kind in ("swell", "riser"):
        anchor = len(s) / SR * 0.985
    pk = float(np.max(np.abs(s))) or 1.0
    _LIB[kind] = (s / pk * 0.8, anchor)
    return _LIB[kind]


def sfx_events(scenes, grid, cuts_abs, plan_rows=None):
    """Realistic, content-matched event list [(time, kind, gain, pan)] for photoreal videos."""
    ev = []
    for i, g in enumerate(grid):
        t0 = g["start"]
        if i > 0:
            ev.append((t0, "whoosh", 0.55, 0.0))            # peak exactly on the cut
        row = (plan_rows or {}).get(i) or {}
        words = scenes[i].get("_words") or []
        used = []
        for item in (row.get("sfx") or [])[:3]:
            if not isinstance(item, dict):
                continue
            kind, w = str(item.get("kind", "")).lower(), str(item.get("word", "")).lower().strip(" .,!?'\"")
            if kind not in SFX_KINDS or not w:
                continue
            hit = next((ws for (ws, we, ww) in words if str(ww).lower().strip(" .,!?'\"") == w), None)
            if hit is None:
                continue
            tt = t0 + float(hit)
            if all(abs(tt - u) > 0.45 for u in used):
                used.append(tt)
                ev.append((tt, kind, 0.8, 0.0))
    for ct in cuts_abs:
        if all(abs(ct - g["start"]) > 0.02 for g in grid):
            ev.append((ct, "whoosh", 0.38, 0.0))
            ev.append((ct, "tick", 0.25, 0.0))
    return sorted(ev)


def make_sfx_track(total, events, path):
    n = int((total + 1.0) * SR)
    left, right = np.zeros(n), np.zeros(n)
    for t, kind, gain, pan in events:
        s, anchor = _lib(kind)
        i0 = int(round((t - anchor) * SR))
        seg = s * gain
        if i0 < 0:
            seg, i0 = seg[-i0:], 0
        m = min(len(seg), n - i0)
        if m > 0:
            left[i0:i0 + m] += seg[:m] * 0.707 * (1 - 0.5 * pan)
            right[i0:i0 + m] += seg[:m] * 0.707 * (1 + 0.5 * pan)
    import music as _m
    left, right = _m._stereo_reverb(left, right, mix=0.18)
    st = np.stack([left, right], axis=1)[: int(total * SR)]
    pk = float(np.max(np.abs(st))) or 1.0
    if pk > 0.95:
        st = st / pk * 0.95
    _write(path, st)
    return path


# ------------------------------------------------------------------ 4. ambience beds
def _bed(kind, n, rng):
    t = np.arange(n) / SR
    lfo = lambda f, ph=0.0: np.sin(2 * np.pi * f * t + ph)  # noqa: E731
    if kind == "wind":
        a, b = _bandnoise(n, 80, 800, rng), _bandnoise(n, 80, 800, rng)
        g = 0.55 + 0.45 * lfo(0.11, rng.uniform(0, 6)) * lfo(0.047, rng.uniform(0, 6))
        return np.stack([a * g, b * g], 1)
    if kind == "city":
        a, b = _bandnoise(n, 35, 400, rng), _bandnoise(n, 35, 400, rng)
        hiss = _bandnoise(n, 1500, 6000, rng) * 0.08
        g = 0.7 + 0.3 * lfo(0.05)
        return np.stack([(a + hiss) * g, (b + hiss) * g], 1)
    if kind == "water":
        a, b = _bandnoise(n, 400, 3200, rng), _bandnoise(n, 400, 3200, rng)
        g = 0.6 + 0.4 * _bandnoise(n, 0.5, 6, rng) * 0.4
        return np.stack([a * g, b * g], 1) * 0.8
    if kind == "fire":
        a = _bandnoise(n, 150, 1400, rng) * 0.5
        clicks = np.zeros(n)
        for _ in range(int(n / SR * 9)):
            i = int(rng.integers(0, max(1, n - 400)))
            clicks[i:i + 300] += rng.standard_normal(300) * np.exp(-np.arange(300) / 40.0) * rng.uniform(0.3, 1.2)
        return np.stack([a + clicks, np.roll(a, 300) + np.roll(clicks, 200)], 1)
    if kind == "crowd":
        a, b = _bandnoise(n, 180, 1500, rng), _bandnoise(n, 180, 1500, rng)
        g = 0.65 + 0.35 * lfo(4.2) * lfo(0.3)
        return np.stack([a * g, b * g], 1)
    if kind == "night":
        w = _bandnoise(n, 60, 500, rng) * 0.4
        crk = np.sin(2 * np.pi * 4150 * t) * (0.5 + 0.5 * np.sign(lfo(14))) * (0.5 + 0.5 * lfo(0.2)) * 0.18
        return np.stack([w + crk, np.roll(w, 200) + crk * 0.8], 1)
    if kind == "forest":
        w = _bandnoise(n, 100, 900, rng) * 0.45 * (0.6 + 0.4 * lfo(0.09))
        out = np.stack([w, np.roll(w, 150)], 1)
        for _ in range(max(1, int(n / SR / 2.3))):
            i = int(rng.integers(0, max(1, n - int(0.4 * SR))))
            d = int(rng.uniform(0.12, 0.3) * SR)
            tt = np.arange(d) / SR
            f = rng.uniform(2600, 4600)
            ch = np.sin(2 * np.pi * (f + 900 * np.sin(2 * np.pi * rng.uniform(8, 18) * tt)) * tt) * np.sin(np.pi * tt / tt[-1]) ** 2 * 0.22
            p = rng.uniform(-0.8, 0.8)
            out[i:i + d, 0] += ch * (1 - 0.5 * p)
            out[i:i + d, 1] += ch * (1 + 0.5 * p)
        return out
    if kind == "indoor":
        h = np.sin(2 * np.pi * 50 * t) * 0.25 + _bandnoise(n, 100, 500, rng) * 0.2
        return np.stack([h, h * 0.95], 1)
    if kind == "temple":
        d = (np.sin(2 * np.pi * 110 * t) + np.sin(2 * np.pi * 165.4 * t) * 0.6) * (0.5 + 0.5 * lfo(0.08)) * 0.3
        w = _bandnoise(n, 80, 600, rng) * 0.25
        return np.stack([d + w, d * 0.96 + np.roll(w, 180)], 1)
    if kind == "space":
        d = (np.sin(2 * np.pi * 55 * t) + np.sin(2 * np.pi * 82.4 * t + lfo(0.05) * 2) * 0.7) * 0.4 * (0.6 + 0.4 * lfo(0.07))
        return np.stack([d, d * 0.97], 1)
    return np.zeros((n, 2))


def make_ambience_track(total, spans, path):
    """spans: [(start, end, kind)] -> one stereo bed with 0.6 s cross-fades between scenes."""
    n = int((total + 1.0) * SR)
    out = np.zeros((n, 2))
    rng = np.random.default_rng(101)
    xf = int(0.6 * SR)
    for (a, b, kind) in spans:
        if kind in (None, "", "none"):
            continue
        i0, i1 = max(0, int((a - 0.3) * SR)), min(n, int((b + 0.3) * SR))
        if i1 - i0 < 2 * xf:
            continue
        bed = _bed(kind, i1 - i0, rng)
        rms = float(np.sqrt(np.mean(bed ** 2))) or 1.0
        bed = bed / rms * 0.07
        env = np.ones(i1 - i0)
        env[:xf] = np.linspace(0, 1, xf)
        env[-xf:] = np.linspace(1, 0, xf)
        out[i0:i1] += bed * env[:, None]
    out = out[: int(total * SR)]
    pk = float(np.max(np.abs(out))) or 1.0
    _write(path, out / pk * 0.5 if pk > 0.5 else out)
    return path


def default_ambience(mood: str, env: str = "") -> str:
    e = str(env).lower()
    if "temple" in e:
        return "temple"
    if "indoor" in e or "lab" in e:
        return "indoor"
    return {"calm_wonder": "wind", "warm_uplifting": "wind", "mystery_suspense": "night",
            "heroic_epic": "wind", "dark_tense": "space"}.get(mood, "wind")


def _write(path, st):
    data = (np.clip(st, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as f:
        f.setnchannels(2)
        f.setsampwidth(2)
        f.setframerate(SR)
        f.writeframes(data.tobytes())

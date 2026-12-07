"""Royalty-free background music + sound effects, synthesised in code (numpy only).

Nothing is downloaded and nothing is copyrighted, so it is 100% free and safe for YouTube.
Every video gets its own tune (seeded by the title): key, tempo, mood and arpeggio pattern change.
"""
import math
import random
import wave

import numpy as np

SR = 44100


def _hz(midi):
    return 440.0 * 2 ** ((midi - 69) / 12)


def _tone(buf, t0, dur, freq, amp, attack=0.01, release=0.1, harm=(1.0,), decay=None):
    """Add one note into buf (mono float array)."""
    i0 = int(t0 * SR)
    n = int(dur * SR)
    if i0 >= len(buf) or n <= 0:
        return
    n = min(n, len(buf) - i0)
    t = np.arange(n) / SR
    w = np.zeros(n)
    for k, h in enumerate(harm, start=1):
        w += h * np.sin(2 * np.pi * freq * k * t)
    env = np.ones(n)
    a = max(1, int(attack * SR))
    r = max(1, int(release * SR))
    env[:a] = np.linspace(0, 1, min(a, n))
    if r < n:
        env[-r:] *= np.linspace(1, 0, r)
    if decay:
        env *= np.exp(-t * decay)
    buf[i0:i0 + n] += amp * w * env


def _kick(buf, t0, amp):
    n = int(0.22 * SR)
    t = np.arange(n) / SR
    f = 42 + 90 * np.exp(-t * 28)
    ph = 2 * np.pi * np.cumsum(f) / SR
    seg = np.sin(ph) * np.exp(-t * 14)
    i0 = int(t0 * SR)
    m = min(n, len(buf) - i0)
    if m > 0:
        buf[i0:i0 + m] += amp * seg[:m]


def _hat(buf, t0, amp, rng):
    n = int(0.05 * SR)
    noise = rng.standard_normal(n)
    noise = np.diff(noise, prepend=0)           # crude high-pass
    seg = noise * np.exp(-np.arange(n) / SR * 90)
    i0 = int(t0 * SR)
    m = min(n, len(buf) - i0)
    if m > 0:
        buf[i0:i0 + m] += amp * seg[:m]


MAJOR = [[0, 4, 7], [7, 11, 14], [9, 12, 16], [5, 9, 12]]          # I V vi IV
MAJOR2 = [[0, 4, 7], [9, 12, 16], [5, 9, 12], [7, 11, 14]]         # I vi IV V
MINOR = [[0, 3, 7], [8, 12, 15], [3, 7, 10], [10, 14, 17]]         # i VI III VII
PATTERNS = [[0, 1, 2, 1, 0, 1, 2, 1], [0, 2, 1, 2, 0, 2, 1, 2], [0, 1, 2, 3, 2, 1, 0, 1]]


def _cue_at(t: float, scene_cues) -> str:
    if not scene_cues:
        return ""
    for item in scene_cues:
        if len(item) >= 3 and item[0] <= t < item[1]:
            return str(item[2] or "").strip().lower()
    return str(scene_cues[-1][2] or "").strip().lower() if len(scene_cues[-1]) >= 3 else ""


def make_music(duration, seed, path, story_arc=False, music_style="mystery_suspense", scene_cues=None):
    """Write a stereo 16-bit WAV of `duration` seconds.
    Adapts harmony, tempo, and per-scene energy to `music_style` and optional `scene_cues` [(t0, t1, cue), ...]."""
    style = str(music_style or "mystery_suspense").strip().lower()
    if style not in ("playful_comedy", "heroic_epic", "calm_wonder", "mystery_suspense"):
        style = "mystery_suspense"
    rng = random.Random(seed)
    nrng = np.random.default_rng(seed)
    if style == "playful_comedy":
        root = rng.choice([48, 50, 52])
        bpm = 114
    elif style == "heroic_epic":
        root = rng.choice([45, 48, 50])
        bpm = 102
    elif style == "calm_wonder":
        root = rng.choice([47, 48, 50, 52])
        bpm = 86
    else:
        root = rng.choice([45, 47, 48, 50, 52])
        bpm = 84 if story_arc else rng.choice([92, 98, 104, 110])
    chords = rng.choice([MAJOR, MAJOR2, MINOR])
    pattern = rng.choice(PATTERNS)
    beat = 60.0 / bpm
    bar = 4 * beat
    total = duration + 2.0
    n = int(total * SR)
    pad = np.zeros(n)
    bass = np.zeros(n)
    arp = np.zeros(n)
    perc = np.zeros(n)

    arc_minor = [[0, 3, 7], [8, 12, 15], [5, 8, 12], [7, 10, 14]]
    arc_warm = [[8, 12, 15], [5, 9, 12], [0, 4, 7], [7, 11, 14]]
    epic_rise = [[0, 7, 12], [5, 9, 12], [8, 12, 15], [7, 11, 14]]
    epic_triumph = [[0, 4, 7], [5, 9, 12], [7, 11, 14], [0, 4, 7]]

    nbars = int(total / bar) + 1
    for b in range(nbars):
        t0 = b * bar
        prog = t0 / max(1.0, duration)
        cue = _cue_at(t0, scene_cues)
        if style == "playful_comedy":
            ch = MAJOR[b % len(MAJOR)] if prog < 0.72 else MAJOR2[b % len(MAJOR2)]
            pad_vol = 0.044
            arp_vol = 0.068 if prog < 0.72 else 0.078
            perc_vol = 0.24 if prog < 0.75 else 0.28
        elif style == "heroic_epic":
            ch = epic_triumph[b % len(epic_triumph)] if prog >= 0.65 else epic_rise[b % len(epic_rise)]
            pad_vol = 0.062 if prog < 0.65 else 0.072
            arp_vol = 0.055 if prog < 0.4 else 0.068
            perc_vol = 0.26 if prog < 0.4 else 0.34
        elif style == "calm_wonder":
            ch = MAJOR2[b % len(MAJOR2)]
            pad_vol, arp_vol, perc_vol = 0.068, 0.048, 0.09
        elif story_arc:
            ch = arc_warm[b % len(arc_warm)] if prog >= 0.72 else arc_minor[b % len(arc_minor)]
            pad_vol = 0.055 if prog < 0.72 else 0.065
            arp_vol = 0.032 if prog < 0.35 else (0.048 if prog < 0.72 else 0.062)
            perc_vol = 0.14 if prog < 0.35 else (0.24 if prog < 0.72 else 0.12)
        else:
            ch = chords[b % len(chords)]
            pad_vol, arp_vol, perc_vol = 0.045, 0.07, 0.30

        # Intentional storyboard act modulation from scene_cues
        if cue == "climax":
            ch = epic_triumph[b % len(epic_triumph)] if style != "mystery_suspense" else arc_minor[b % len(arc_minor)]
            pad_vol *= 1.18
            arp_vol *= 1.25
            perc_vol = min(0.38, max(0.26, perc_vol * 1.35))
        elif cue == "heroic":
            ch = epic_triumph[b % len(epic_triumph)]
            pad_vol *= 1.12
            perc_vol = min(0.35, perc_vol * 1.2)
        elif cue == "playful":
            ch = MAJOR2[b % len(MAJOR2)]
            arp_vol *= 1.15
        elif cue == "calm":
            pad_vol *= 1.08
            arp_vol *= 0.75
            perc_vol *= 0.45
        elif cue == "tension":
            ch = arc_minor[b % len(arc_minor)]
            arp_vol *= 0.90

        for off in ch:                                   # warm pad, slightly detuned pairs
            f = _hz(root + 12 + off)
            _tone(pad, t0, bar + 0.4, f, pad_vol, attack=0.6, release=0.7, harm=(1.0, 0.22))
            _tone(pad, t0, bar + 0.4, f * 1.004, pad_vol * 0.65, attack=0.6, release=0.7, harm=(1.0, 0.18))
        bass_vol = 0.24 if style == "heroic_epic" else (0.14 if style == "calm_wonder" else 0.20)
        _tone(bass, t0, beat * 1.8, _hz(root + ch[0] - 12), bass_vol, attack=0.02, release=0.30, decay=1.4)
        _tone(bass, t0 + 2 * beat, beat * 1.8, _hz(root + ch[0] - 12), bass_vol * 0.8, attack=0.02, release=0.30, decay=1.4)
        tones = [root + 24 + ch[0], root + 24 + ch[1], root + 24 + ch[2], root + 36 + ch[0]]
        arp_decay = 9.0 if style == "playful_comedy" else (4.2 if style == "calm_wonder" else (5.5 if story_arc else 7.0))
        arp_harm = (1.0, 0.16) if style == "calm_wonder" else (1.0, 0.25, 0.08)
        for k, idx in enumerate(pattern):
            if style == "mystery_suspense" and story_arc and prog < 0.35 and k % 2 == 1:
                continue  # sparse eerie motif in Act 1
            if style == "calm_wonder" and k % 2 == 1:
                continue  # spacious breathing chime pattern
            _tone(arp, t0 + k * beat / 2, 0.55, _hz(tones[idx]), arp_vol, attack=0.008, release=0.25,
                  harm=arp_harm, decay=arp_decay)
        _kick(perc, t0, perc_vol)
        if style == "heroic_epic":
            _kick(perc, t0 + 1.5 * beat, perc_vol * 0.65)
        _kick(perc, t0 + 2 * beat, perc_vol * 0.85)
        hat_vol = 0.018 if style == "calm_wonder" else (0.045 if style in ("playful_comedy", "heroic_epic") else (0.03 if story_arc else 0.05))
        for k in range(8):
            if k % 2 == 1:
                _hat(perc, t0 + k * beat / 2, hat_vol, nrng)

    d = int(beat * 0.75 * SR)                            # echo on the arpeggio
    echo = np.zeros(n)
    echo[d:] += 0.35 * arp[:-d]
    echo[2 * d:] += 0.18 * arp[:-2 * d]
    left = pad + bass + arp + echo + perc
    sh = int(0.011 * SR)
    right = np.roll(pad + bass + arp * 0.9 + echo * 1.2 + perc, sh)
    m = np.stack([left, right], axis=1)[: int(duration * SR)]
    fin, fout = int(1.5 * SR), int(3.0 * SR)
    m[:fin] *= np.linspace(0, 1, fin)[:, None]
    m[-fout:] *= np.linspace(1, 0, fout)[:, None]
    peak = float(np.max(np.abs(m))) or 1.0
    m = m / peak * 0.5
    _write_wav(path, m)
    return path


# ---------------------------------------------------------------- sound effects
def _whoosh(rng_seed=1, dur=0.6):
    rng = np.random.default_rng(rng_seed)
    n = int(dur * SR)
    noise = rng.standard_normal(n)
    out = np.zeros(n)
    y = 0.0
    for i in range(n):                                   # low-pass whose cutoff sweeps upward
        p = i / n
        a = 0.02 + 0.55 * p * p
        y += a * (noise[i] - y)
        out[i] = y
    out = out - np.convolve(out, np.ones(200) / 200, mode="same") * 0.6   # remove rumble
    env = np.sin(np.pi * np.linspace(0, 1, n)) ** 2
    out *= env
    return out / (np.max(np.abs(out)) or 1) * 0.55


def _hit(dur=0.45):
    n = int(dur * SR)
    t = np.arange(n) / SR
    low = np.sin(2 * np.pi * (60 + 80 * np.exp(-t * 25)) * t) * np.exp(-t * 9)
    nz = np.random.default_rng(3).standard_normal(n) * np.exp(-t * 40) * 0.4
    return (low * 0.8 + nz) * 0.7


def _tick(dur=0.09):
    """Short soft 'pop' for punch-in cuts."""
    n = int(dur * SR)
    t = np.arange(n) / SR
    pop = np.sin(2 * np.pi * (900 + 500 * np.exp(-t * 60)) * t) * np.exp(-t * 55)
    nz = np.random.default_rng(5).standard_normal(n) * np.exp(-t * 120) * 0.25
    return (pop * 0.6 + nz) * 0.55


def _hiss(dur=0.9):
    n = int(dur * SR)
    nz = np.random.default_rng(7).standard_normal(n)
    env = np.sin(np.pi * np.linspace(0, 1, n)) ** 1.2
    return (nz - np.convolve(nz, np.ones(80) / 80, mode="same") * 0.7) * env * 0.35


def make_sfx(total, events, path):
    """events: list of (time_seconds, 'whoosh' | 'whoosh_r' | 'hit' | 'tick' | 'hiss'). Writes a stereo WAV."""
    n = int((total + 1.0) * SR)
    buf = np.zeros(n)
    w = _whoosh()
    lib = {"whoosh": w, "whoosh_r": w[::-1], "hit": _hit(), "tick": _tick(), "hiss": _hiss()}
    for t, kind in events:
        s = lib.get(kind)
        if s is None:
            continue
        i0 = max(0, int(t * SR))
        m = min(len(s), n - i0)
        if m > 0:
            buf[i0:i0 + m] += s[:m]
    buf = np.clip(buf, -1, 1)[: int(total * SR)]
    _write_wav(path, np.stack([buf, buf], axis=1) * 0.9)
    return path


def _write_wav(path, stereo):
    data = (np.clip(stereo, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as f:
        f.setnchannels(2)
        f.setsampwidth(2)
        f.setframerate(SR)
        f.writeframes(data.tobytes())

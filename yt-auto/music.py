"""Rich multi-track royalty-free music, world ambience beds, and action-synced stereo Foley SFX (NumPy only).

Zero external downloads or copyright risk. Generates warm filtered instruments, domain-matched grooves
(pixel marimba, stud-plastic synth-pluck/808, cartoon bounce, heroic brass/taiko), tension risers,
dramatic climax drops, stereo room reverb, and storyboard-triggered stereo Foley SFX.
"""
import random
import wave

import audio_sources
import numpy as np

SR = 44100


def _hz(midi):
    return 440.0 * 2 ** ((midi - 69) / 12)


def _onepole_lp(sig: np.ndarray, alpha: float = 0.18) -> np.ndarray:
    """Fast 1-pole IIR smoother (softens harsh overtones cleanly)."""
    if len(sig) == 0:
        return sig
    out = np.empty_like(sig)
    y = float(sig[0])
    a = max(0.01, min(0.99, float(alpha)))
    for i in range(len(sig)):
        y += a * (float(sig[i]) - y)
        out[i] = y
    return out


def _stereo_reverb(left: np.ndarray, right: np.ndarray, mix: float = 0.22) -> tuple[np.ndarray, np.ndarray]:
    """Prime-delay Schroeder-style stereo room ambience."""
    l_wet = np.zeros_like(left)
    r_wet = np.zeros_like(right)
    for d_ms, gain in ((29, 0.42), (47, 0.31), (73, 0.22), (109, 0.14)):
        d = int(d_ms * 0.001 * SR)
        if 0 < d < len(left):
            l_wet[d:] += gain * right[:-d]
            r_wet[d:] += gain * left[:-d]
    # Gentle air damping on reverb tail via boxcar
    k = np.ones(12) / 12.0
    l_wet = np.convolve(l_wet, k, mode="same")
    r_wet = np.convolve(r_wet, k, mode="same")
    return left + mix * l_wet, right + mix * r_wet


def _tone(buf, t0, dur, freq, amp, attack=0.01, release=0.1, harm=(1.0,), decay=None, lp_alpha=None):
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
    a = max(1, min(n, int(attack * SR)))
    r = max(1, min(n, int(release * SR)))
    env[:a] = np.linspace(0, 1, a)
    if r < n:
        env[-r:] *= np.linspace(1, 0, r)
    if decay:
        env *= np.exp(-t * decay)
    seg = amp * w * env
    if lp_alpha is not None and len(seg) > 32:
        seg = _onepole_lp(seg, lp_alpha)
    buf[i0:i0 + n] += seg


def _kick(buf, t0, amp, punch=95.0):
    n = int(0.24 * SR)
    t = np.arange(n) / SR
    f = 44 + punch * np.exp(-t * 30)
    ph = 2 * np.pi * np.cumsum(f) / SR
    seg = np.tanh(1.4 * np.sin(ph)) * np.exp(-t * 13)
    i0 = int(t0 * SR)
    m = min(n, len(buf) - i0)
    if m > 0:
        buf[i0:i0 + m] += amp * seg[:m]


def _snare(buf, t0, amp, rng):
    n = int(0.16 * SR)
    t = np.arange(n) / SR
    body = np.sin(2 * np.pi * (185 + 75 * np.exp(-t * 40)) * t) * np.exp(-t * 22)
    nz = np.diff(rng.standard_normal(n), prepend=0) * np.exp(-t * 18) * 0.55
    seg = (body * 0.65 + nz) * amp
    i0 = int(t0 * SR)
    m = min(n, len(buf) - i0)
    if m > 0:
        buf[i0:i0 + m] += seg[:m]


def _hat(buf, t0, amp, rng):
    n = int(0.05 * SR)
    noise = np.diff(rng.standard_normal(n), prepend=0)
    seg = noise * np.exp(-np.arange(n) / SR * 85)
    i0 = int(t0 * SR)
    m = min(n, len(buf) - i0)
    if m > 0:
        buf[i0:i0 + m] += amp * seg[:m]


def _riser_bar(buf, t0, dur=0.85, amp=0.14):
    n = int(dur * SR)
    i0 = int(t0 * SR)
    if i0 < 0 or i0 >= len(buf) or n <= 0:
        return
    m = min(n, len(buf) - i0)
    t = np.linspace(0, 1, m)
    f = 180 + 720 * (t ** 2.2)
    ph = 2 * np.pi * np.cumsum(f) / SR
    nz = np.random.default_rng(17).standard_normal(m) * 0.35
    seg = (np.sin(ph) * 0.65 + nz) * (t ** 1.6) * amp
    buf[i0:i0 + m] += seg


MAJOR = [[0, 4, 7], [7, 11, 14], [9, 12, 16], [5, 9, 12]]
MAJOR2 = [[0, 4, 7], [9, 12, 16], [5, 9, 12], [7, 11, 14]]
MINOR = [[0, 3, 7], [8, 12, 15], [3, 7, 10], [10, 14, 17]]
PATTERNS = [[0, 1, 2, 1, 0, 1, 2, 1], [0, 2, 1, 2, 0, 2, 1, 2], [0, 1, 2, 3, 2, 1, 0, 1]]


def _cue_at(t: float, scene_cues) -> str:
    if not scene_cues:
        return ""
    for item in scene_cues:
        if len(item) >= 3 and item[0] <= t < item[1]:
            return str(item[2] or "").strip().lower()
    return str(scene_cues[-1][2] or "").strip().lower() if len(scene_cues[-1]) >= 3 else ""


def make_music(duration, seed, path, story_arc=False, music_style="mystery_suspense", scene_cues=None, domain_style=""):
    """3-Tier BGM: Freesound CC0 -> Internet Archive CC0 -> multi-track NumPy synth tailored to story cues."""
    try:
        ext_bgm = audio_sources.build_bgm_wav(
            duration,
            path,
            music_style=music_style,
            domain_style=domain_style,
            scene_cues=scene_cues,
            seed=seed,
        )
        if ext_bgm:
            return ext_bgm
    except Exception as e:  # noqa: BLE001
        print(f"[music:cc0] fallback to synth ({str(e)[:80]})")
    style = str(music_style or "mystery_suspense").strip().lower()
    if style not in ("playful_comedy", "heroic_epic", "calm_wonder", "mystery_suspense"):
        style = "mystery_suspense"
    dstyle = str(domain_style or "").strip().lower()
    rng = random.Random(seed)
    nrng = np.random.default_rng(seed)

    if dstyle == "pixel_voxel":
        root = rng.choice([48, 50, 52])
        bpm = 90 if style != "playful_comedy" else 102
    elif style == "playful_comedy" or dstyle == "stylized_cartoon":
        root = rng.choice([48, 50, 52, 53])
        bpm = 114
    elif style == "heroic_epic" or dstyle == "heroic_epic":
        root = rng.choice([45, 48, 50])
        bpm = 102
    elif dstyle in ("stud_plastic", "sci_fi_neon"):
        root = rng.choice([45, 48, 50])
        bpm = 116
    elif style == "calm_wonder":
        root = rng.choice([47, 48, 50, 52])
        bpm = 86
    else:
        root = rng.choice([45, 47, 48, 50, 52])
        bpm = 88 if story_arc else rng.choice([94, 100, 106])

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
    prev_cue = ""
    for b in range(nbars):
        t0 = b * bar
        prog = t0 / max(1.0, duration)
        cue = _cue_at(t0, scene_cues)
        next_cue = _cue_at(t0 + bar * 0.95, scene_cues)

        if dstyle == "pixel_voxel":
            ch = MAJOR2[b % len(MAJOR2)]
            pad_vol, arp_vol, perc_vol = 0.055, 0.072, 0.14
        elif style == "playful_comedy":
            ch = MAJOR[b % len(MAJOR)] if prog < 0.72 else MAJOR2[b % len(MAJOR2)]
            pad_vol, arp_vol, perc_vol = 0.044, 0.078, 0.24
        elif style == "heroic_epic":
            ch = epic_triumph[b % len(epic_triumph)] if prog >= 0.65 else epic_rise[b % len(epic_rise)]
            pad_vol = 0.064 if prog < 0.65 else 0.074
            arp_vol, perc_vol = 0.058, (0.28 if prog < 0.4 else 0.34)
        elif style == "calm_wonder":
            ch = MAJOR2[b % len(MAJOR2)]
            pad_vol, arp_vol, perc_vol = 0.068, 0.055, 0.10
        elif story_arc:
            ch = arc_warm[b % len(arc_warm)] if prog >= 0.72 else arc_minor[b % len(arc_minor)]
            pad_vol = 0.055 if prog < 0.72 else 0.065
            arp_vol = 0.036 if prog < 0.35 else (0.054 if prog < 0.72 else 0.066)
            perc_vol = 0.16 if prog < 0.35 else (0.25 if prog < 0.72 else 0.14)
        else:
            ch = chords[b % len(chords)]
            pad_vol, arp_vol, perc_vol = 0.046, 0.070, 0.28

        if cue == "climax":
            ch = epic_triumph[b % len(epic_triumph)] if style != "mystery_suspense" else arc_minor[b % len(arc_minor)]
            pad_vol *= 1.18
            arp_vol *= 1.24
            perc_vol = min(0.38, max(0.28, perc_vol * 1.35))
        elif cue == "heroic":
            ch = epic_triumph[b % len(epic_triumph)]
            pad_vol *= 1.12
            perc_vol = min(0.35, perc_vol * 1.22)
        elif cue == "playful":
            ch = MAJOR2[b % len(MAJOR2)]
            arp_vol *= 1.18
        elif cue == "calm":
            pad_vol *= 1.08
            arp_vol *= 0.78
            perc_vol *= 0.45
        elif cue == "tension":
            ch = arc_minor[b % len(arc_minor)]
            arp_vol *= 0.90

        # Smooth riser leading into climax / twist
        if next_cue == "climax" and cue != "climax":
            _riser_bar(perc, t0 + bar - min(0.85, bar * 0.45), dur=min(0.85, bar * 0.45), amp=0.16)
        if cue == "climax" and prev_cue != "climax":
            _kick(perc, t0, 0.36, punch=125.0)
        prev_cue = cue

        # Filtered lush pad
        pad_harm = (1.0, 0.42, 0.20, 0.10) if dstyle != "pixel_voxel" else (1.0, 0.25, 0.08)
        for off in ch:
            f = _hz(root + 12 + off)
            _tone(pad, t0, bar + 0.45, f, pad_vol, attack=0.45, release=0.75, harm=pad_harm, lp_alpha=0.14)
            _tone(pad, t0, bar + 0.45, f * 1.0035, pad_vol * 0.6, attack=0.45, release=0.75, harm=pad_harm, lp_alpha=0.14)

        # Warm sub-bass with subtle 2nd harmonic punch
        bass_vol = 0.24 if style == "heroic_epic" else (0.14 if style == "calm_wonder" else 0.21)
        _tone(bass, t0, beat * 1.75, _hz(root + ch[0] - 12), bass_vol, attack=0.012, release=0.28, harm=(1.0, 0.24, 0.06), decay=1.6, lp_alpha=0.22)
        _tone(bass, t0 + 2 * beat, beat * 1.75, _hz(root + ch[0] - 12), bass_vol * 0.85, attack=0.012, release=0.28, harm=(1.0, 0.24, 0.06), decay=1.6, lp_alpha=0.22)

        # Domain-matched plucked melody / chime / pizzicato
        tones = [root + 24 + ch[0], root + 24 + ch[1], root + 24 + ch[2], root + 36 + ch[0]]
        if dstyle == "pixel_voxel":
            arp_decay, arp_harm = 5.0, (1.0, 0.15)
        elif style == "playful_comedy" or dstyle == "stylized_cartoon":
            arp_decay, arp_harm = 10.5, (1.0, 0.34, 0.14)
        elif dstyle in ("stud_plastic", "sci_fi_neon"):
            arp_decay, arp_harm = 8.5, (1.0, 0.45, 0.22, 0.10)
        else:
            arp_decay, arp_harm = 6.2, (1.0, 0.26, 0.10)

        for k, idx in enumerate(pattern):
            if (style == "mystery_suspense" and story_arc and prog < 0.35 and k % 2 == 1) or (dstyle == "pixel_voxel" and k % 2 == 1):
                continue
            _tone(arp, t0 + k * beat / 2, 0.52, _hz(tones[idx]), arp_vol, attack=0.004, release=0.22, harm=arp_harm, decay=arp_decay)

        # Drum kit: kick + snappy snare/clap on 2 & 4 + crisp hats
        if dstyle != "pixel_voxel" or cue in ("climax", "heroic"):
            _kick(perc, t0, perc_vol)
            if dstyle in ("stud_plastic", "sci_fi_neon") or style == "heroic_epic":
                _kick(perc, t0 + 1.5 * beat, perc_vol * 0.65)
            _kick(perc, t0 + 2 * beat, perc_vol * 0.85)
            if perc_vol >= 0.16:
                _snare(perc, t0 + beat, perc_vol * 0.42, nrng)
                _snare(perc, t0 + 3 * beat, perc_vol * 0.44, nrng)
        hat_vol = 0.015 if dstyle == "pixel_voxel" else (0.042 if style in ("playful_comedy", "heroic_epic") else 0.032)
        for k in range(8):
            if k % 2 == 1:
                _hat(perc, t0 + k * beat / 2, hat_vol, nrng)

    # Exact timestamp risers & impact hits synced to scene cue transitions
    for item in (scene_cues or []):
        if len(item) >= 3:
            t_c0 = float(item[0])
            c_name = str(item[2] or "").strip().lower()
            if c_name in ("climax", "heroic", "reveal", "tense") and 0.9 <= t_c0 < duration:
                _riser_bar(perc, max(0.0, t_c0 - 0.72), dur=min(0.72, t_c0), amp=0.17)
                _kick(perc, t_c0, 0.36, punch=128.0)

    d = int(beat * 0.75 * SR)
    echo = np.zeros(n)
    if d > 0 and 2 * d < n:
        echo[d:] += 0.32 * arp[:-d]
        echo[2 * d:] += 0.16 * arp[:-2 * d]
    left = pad + bass + arp + echo + perc
    right = pad + bass * 0.96 + arp * 0.88 + np.roll(echo, int(0.014 * SR)) * 1.1 + perc
    left, right = _stereo_reverb(left, right, mix=0.24)
    m = np.stack([left, right], axis=1)[: int(duration * SR)]
    fin, fout = min(len(m), int(1.2 * SR)), min(len(m), int(2.6 * SR))
    if fin > 0:
        m[:fin] *= np.linspace(0, 1, fin)[:, None]
    if fout > 0:
        m[-fout:] *= np.linspace(1, 0, fout)[:, None]
    peak = float(np.max(np.abs(m))) or 1.0
    m = m / peak * 0.54
    _write_wav(path, m)
    return path


# ---------------------------------------------------------------- Foley & Cinematic SFX Library
def _whoosh(rng_seed=1, dur=0.55):
    rng = np.random.default_rng(rng_seed)
    n = int(dur * SR)
    out = _onepole_lp(rng.standard_normal(n), 0.18)
    env = np.sin(np.pi * np.linspace(0, 1, n)) ** 2
    out *= env
    return out / (np.max(np.abs(out)) or 1) * 0.58


def _hit(dur=0.45):
    n = int(dur * SR)
    t = np.arange(n) / SR
    low = np.sin(2 * np.pi * (52 + 92 * np.exp(-t * 25)) * t) * np.exp(-t * 8.5)
    nz = np.random.default_rng(3).standard_normal(n) * np.exp(-t * 42) * 0.42
    return (low * 0.85 + nz) * 0.75


def _tick(dur=0.08):
    n = int(dur * SR)
    t = np.arange(n) / SR
    pop = np.sin(2 * np.pi * (860 + 480 * np.exp(-t * 60)) * t) * np.exp(-t * 55)
    nz = np.random.default_rng(5).standard_normal(n) * np.exp(-t * 120) * 0.22
    return (pop * 0.6 + nz) * 0.45


def _hiss(dur=0.9):
    n = int(dur * SR)
    nz = np.random.default_rng(7).standard_normal(n)
    env = np.sin(np.pi * np.linspace(0, 1, n)) ** 1.2
    return _onepole_lp(nz, 0.25) * env * 0.35


def _footstep(dur=0.11):
    n = int(dur * SR)
    t = np.arange(n) / SR
    th = np.sin(2 * np.pi * (95 + 55 * np.exp(-t * 45)) * t) * np.exp(-t * 32)
    gr = np.random.default_rng(11).standard_normal(n) * np.exp(-t * 65) * 0.28
    return (th * 0.7 + gr) * 0.38


def _boing(dur=0.38):
    n = int(dur * SR)
    t = np.arange(n) / SR
    f = 220 + 380 * (1.0 - np.exp(-t * 14)) + 45 * np.sin(2 * np.pi * 22 * t)
    ph = 2 * np.pi * np.cumsum(f) / SR
    return np.sin(ph) * np.exp(-t * 6.5) * 0.55


def _thud(dur=0.28):
    n = int(dur * SR)
    t = np.arange(n) / SR
    return np.sin(2 * np.pi * (55 + 70 * np.exp(-t * 32)) * t) * np.exp(-t * 14) * 0.68


def _bell(dur=0.45):
    n = int(dur * SR)
    t = np.arange(n) / SR
    ding1 = np.sin(2 * np.pi * 1568 * t) * np.exp(-t * 11) + 0.35 * np.sin(2 * np.pi * 3136 * t) * np.exp(-t * 16)
    s = ding1.copy()
    d = int(0.14 * SR)
    if d < n:
        s[d:] += ding1[:-d] * 0.85
    return s * 0.36


def _clunk(dur=0.22):
    n = int(dur * SR)
    t = np.arange(n) / SR
    metal = (np.sin(2 * np.pi * 310 * t) + 0.6 * np.sin(2 * np.pi * 590 * t)) * np.exp(-t * 22)
    click = np.random.default_rng(13).standard_normal(n) * np.exp(-t * 75) * 0.45
    return (metal * 0.5 + click) * 0.52


def _sparkle(dur=0.50):
    n = int(dur * SR)
    buf = np.zeros(n)
    for idx, f in enumerate((784.0, 987.8, 1174.7, 1568.0)):
        _tone(buf, idx * 0.055, 0.28, f, 0.26, attack=0.005, release=0.14, harm=(1.0, 0.25), decay=10.0)
    return buf


def _pop(dur=0.08):
    n = int(dur * SR)
    t = np.arange(n) / SR
    return np.sin(2 * np.pi * (520 + 680 * np.exp(-t * 50)) * t) * np.exp(-t * 38) * 0.48


def _stinger(dur=0.65):
    n = int(dur * SR)
    t = np.arange(n) / SR
    sub = np.sin(2 * np.pi * (46 + 40 * np.exp(-t * 14)) * t) * np.exp(-t * 4.5)
    stab = (np.sin(2 * np.pi * 311 * t) + 0.7 * np.sin(2 * np.pi * 466 * t)) * np.exp(-t * 7.5) * 0.35
    return (sub * 0.78 + stab) * 0.72


def _riser_sfx(dur=0.75):
    n = int(dur * SR)
    buf = np.zeros(n)
    _riser_bar(buf, 0.0, dur=dur, amp=0.45)
    return buf


def _cheer(dur=0.95):
    n = int(dur * SR)
    t = np.arange(n) / SR
    nz = _onepole_lp(np.random.default_rng(21).standard_normal(n), 0.24)
    env = np.sin(np.pi * np.linspace(0, 1, n)) ** 1.1
    chime = (np.sin(2 * np.pi * 523.3 * t) + 0.6 * np.sin(2 * np.pi * 659.3 * t)) * np.exp(-t * 4.2) * 0.16
    return (nz * env * 0.42 + chime)


def _load_wav_mono(wav_path):
    try:
        with wave.open(str(wav_path), "rb") as wf:
            if wf.getsampwidth() != 2 or wf.getnframes() <= 0:
                return None
            raw = wf.readframes(wf.getnframes())
            arr = np.frombuffer(raw, dtype="<i2").astype(np.float64) / 32768.0
            ch = max(1, wf.getnchannels())
            if ch > 1:
                arr = arr[: (len(arr) // ch) * ch].reshape(-1, ch).mean(axis=1)
            pk = float(np.max(np.abs(arr))) or 1.0
            return arr / pk * 0.56
    except Exception:  # noqa: BLE001
        return None


def make_sfx(total, events, path, sfx_overrides=None):
    """events: list of (time_sec, kind) or (time_sec, kind, pan[-1..1]). Uses CC0 clips when provided, synth fallback."""
    n = int((total + 1.0) * SR)
    left = np.zeros(n)
    right = np.zeros(n)
    w = _whoosh()
    lib = {
        "whoosh": w, "whoosh_r": w[::-1], "hit": _hit(), "tick": _tick(), "hiss": _hiss(),
        "footstep": _footstep(), "boing": _boing(), "thud": _thud(), "bell": _bell(),
        "clunk": _clunk(), "sparkle": _sparkle(), "pop": _pop(), "stinger": _stinger(),
        "riser": _riser_sfx(), "cheer": _cheer(),
    }
    if isinstance(sfx_overrides, dict):
        for k_ov, p_ov in sfx_overrides.items():
            loaded = _load_wav_mono(p_ov)
            if loaded is not None and len(loaded) > 100:
                lib[k_ov] = loaded
    # level every clip the same, give it soft edges (no clicks), and keep only the effects that matter
    for k_l, s_l in list(lib.items()):
        s_l = np.asarray(s_l, dtype=float)
        pk = float(np.max(np.abs(s_l))) if len(s_l) else 0.0
        if pk > 1e-6:
            s_l = s_l / pk * 0.6
            a = min(len(s_l) // 4, int(0.004 * SR))
            b = min(len(s_l) // 3, int(0.03 * SR))
            if a > 0:
                s_l[:a] *= np.linspace(0, 1, a)
            if b > 0:
                s_l[-b:] *= np.linspace(1, 0, b)
        lib[k_l] = s_l
    last_any, last_kind = -9.0, {}
    min_kind_gap = {"footstep": 0.45, "tick": 0.5, "pop": 0.6}
    kept = []
    for item in sorted(events, key=lambda e: float(e[0])):
        t_e, k_e = float(item[0]), str(item[1])
        if t_e - last_any < 0.35 or t_e - last_kind.get(k_e, -9.0) < min_kind_gap.get(k_e, 1.0):
            continue
        last_any, last_kind[k_e] = t_e, t_e
        kept.append(item)
    for item in kept:
        t = float(item[0])
        kind = str(item[1])
        pan = max(-0.75, min(0.75, float(item[2]))) if len(item) >= 3 else 0.0
        s = lib.get(kind)
        if s is None:
            continue
        i0 = max(0, int(t * SR))
        m = min(len(s), n - i0)
        if m > 0:
            lg = 0.707 * (1.0 - 0.5 * pan)
            rg = 0.707 * (1.0 + 0.5 * pan)
            left[i0:i0 + m] += s[:m] * lg
            right[i0:i0 + m] += s[:m] * rg
    left, right = _stereo_reverb(left, right, mix=0.14)
    st = np.stack([left, right], axis=1)[: int(total * SR)]
    peak = float(np.max(np.abs(st)))
    if peak > 0.95:
        st = st / peak * 0.95
    _write_wav(path, st)
    return path


def make_ambience(total, env_spans, path):
    """3-Tier world ambience bed: Freesound CC0 -> Internet Archive CC0 -> NumPy atmosphere fallback."""
    try:
        ext_amb = audio_sources.build_ambience_wav(total, env_spans, path)
        if ext_amb:
            return ext_amb
    except Exception:  # noqa: BLE001
        pass
    n = int((total + 1.0) * SR)
    rng = np.random.default_rng(101)
    pink = _onepole_lp(rng.standard_normal(n), 0.045)
    left = pink * 0.25
    right = np.roll(pink, int(0.017 * SR)) * 0.25
    t_arr = np.arange(n) / SR
    for t0, t1, env, mood in env_spans:
        i0 = max(0, int(t0 * SR))
        i1 = min(n, int(t1 * SR))
        if i1 <= i0:
            continue
        seg_t = t_arr[i0:i1]
        if str(mood) == "night":
            # Soft night cricket shimmer around 4.1 kHz
            crk = np.sin(2 * np.pi * 4150 * seg_t) * (0.5 + 0.5 * np.sin(2 * np.pi * 12 * seg_t)) * 0.035
            left[i0:i1] += crk
            right[i0:i1] += crk * 0.85
        elif str(env) == "arena":
            hum = _onepole_lp(rng.standard_normal(i1 - i0), 0.08) * 0.14
            left[i0:i1] += hum
            right[i0:i1] += np.roll(hum, 220)
        elif str(env) in ("indoor_room", "tech_lab"):
            hum = np.sin(2 * np.pi * 60 * seg_t) * 0.025
            left[i0:i1] += hum
            right[i0:i1] += hum
        else:
            # Outdoor daytime breeze sway
            breeze = np.sin(2 * np.pi * 0.22 * seg_t) * 0.12 + 0.88
            left[i0:i1] *= breeze
            right[i0:i1] *= breeze
    st = np.stack([left, right], axis=1)[: int(total * SR)]
    peak = float(np.max(np.abs(st))) or 1.0
    _write_wav(path, st / peak * 0.18)
    return path


def _write_wav(path, stereo):
    data = (np.clip(stereo, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as f:
        f.setnchannels(2)
        f.setsampwidth(2)
        f.setframerate(SR)
        f.writeframes(data.tobytes())

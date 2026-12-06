import asyncio
import json
import pathlib
import subprocess
import time

import config


def words_path(audio_path) -> str:
    return str(audio_path) + ".words.json"


def _remap(words, shown):
    """The voice may speak Devanagari while captions / story triggers use the Roman text.
    Spread the Roman words over the spoken words' times (1:1 when the counts match)."""
    shown = shown.split()
    if not words or not shown:
        return words
    if len(words) == len(shown):
        return [dict(w, w=shown[i]) for i, w in enumerate(words)]
    out = []
    for i, tok in enumerate(shown):
        j = min(len(words) - 1, int(i * len(words) / len(shown)))
        nxt = min(len(words) - 1, int((i + 1) * len(words) / len(shown)))
        t0 = words[j]["t"]
        t1 = words[nxt]["t"] if nxt > j else words[j]["t"] + words[j]["d"]
        out.append({"t": t0, "d": max(0.12, t1 - t0) * 0.95, "w": tok})
    return out

_KPIPE = None


def _kokoro_synth(text: str, out_path: str, rate: str | None):
    """Free, natural English voice (Kokoro-82M, runs on the CPU). Writes out_path + the per-word timings.
    Raises on any problem so the caller can fall back to edge-tts."""
    global _KPIPE
    import numpy as np
    import soundfile as sf
    from kokoro import KPipeline

    if _KPIPE is None:
        _KPIPE = KPipeline(lang_code=getattr(config, "KOKORO_LANG", "a"))
    try:
        speed = 1 + float((rate or config.VOICE_RATE).replace("%", "").replace("+", "")) / 100
    except ValueError:
        speed = 1.0
    speed = max(0.7, min(1.3, speed * getattr(config, "KOKORO_SPEED", 1.0)))
    sr = 24000
    audio, words, t0 = [], [], 0.0
    for res in _KPIPE(text.strip(), voice=config.KOKORO_VOICE, speed=speed):
        a = res.audio
        if a is None:
            continue
        a = np.asarray(a, dtype="float32")
        dur = len(a) / sr
        chunk_words = (res.graphemes or "").split()
        toks = [t for t in (getattr(res, "tokens", None) or [])
                if any(c.isalnum() for c in (t.text or "")) and getattr(t, "start_ts", None) is not None
                and getattr(t, "end_ts", None) is not None]
        if chunk_words and len(toks) == len(chunk_words):          # exact per-word times from the model
            for w, t in zip(chunk_words, toks):
                words.append({"t": t0 + t.start_ts, "d": max(0.08, t.end_ts - t.start_ts), "w": w})
        elif chunk_words:                                          # spread over the chunk by word length
            total = sum(len(w) + 1 for w in chunk_words)
            pos = t0
            for w in chunk_words:
                d = dur * (len(w) + 1) / total
                words.append({"t": pos, "d": d * 0.9, "w": w})
                pos += d
        audio.append(a)
        t0 += dur
    if not audio:
        raise RuntimeError("kokoro produced no audio")
    wav = str(out_path) + ".tmp.wav"
    sf.write(wav, np.concatenate(audio), sr)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", wav, "-ar", "24000", "-ac", "1",
                    "-b:a", "96k", str(out_path)], check=True)
    pathlib.Path(wav).unlink(missing_ok=True)
    with open(words_path(out_path), "w", encoding="utf-8") as f:
        json.dump(words, f)


def _synth(text: str, out_path: str, dry_run: bool = False, rate: str | None = None,
           speech: str | None = None, pitch: str | None = None) -> str:
    """Writes the voiceover to out_path and the per-word timings to out_path + '.words.json'
    (used for the highlighted captions and the cuts).
    text   = what is shown (Roman letters, used for captions and the animation triggers)
    speech = what the voice reads (Devanagari reads far more naturally with a Hindi voice); default = text
    pitch  = e.g. "+3Hz" (brighter) / "-2Hz" (calmer)"""
    spoken = (speech or text).strip()
    if dry_run:  # silent placeholder audio, length based on word count
        secs = max(2.0, len(text.split()) / 2.6)
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono",
             "-t", f"{secs:.2f}", out_path],
            check=True,
        )
        words = text.split()
        step = secs / max(len(words), 1)
        with open(words_path(out_path), "w", encoding="utf-8") as f:
            json.dump([{"t": i * step, "d": step * 0.9, "w": w} for i, w in enumerate(words)], f)
        return out_path

    import edge_tts

    if (getattr(config, "TTS_ENGINE", "edge") == "kokoro"
            and str(getattr(config, "LANGUAGE", "")).lower() == "english"):
        try:
            _kokoro_synth(text, out_path, rate)
            return out_path
        except Exception as e:  # noqa: BLE001
            print(f"[tts] Kokoro failed ({str(e)[:200]}); using the edge-tts voice instead")

    async def _go_timed():
        kw = {"rate": rate or config.VOICE_RATE}
        if pitch:
            kw["pitch"] = pitch
        try:
            comm = edge_tts.Communicate(spoken, config.VOICE, boundary="WordBoundary", **kw)
        except TypeError:                      # older edge-tts without the boundary / pitch option
            kw.pop("pitch", None)
            try:
                comm = edge_tts.Communicate(spoken, config.VOICE, boundary="WordBoundary", **kw)
            except TypeError:
                comm = edge_tts.Communicate(spoken, config.VOICE, **kw)
        words = []
        with open(out_path, "wb") as f:
            async for chunk in comm.stream():
                if chunk["type"] == "audio":
                    f.write(chunk["data"])
                elif chunk["type"] == "WordBoundary":
                    words.append({"t": chunk["offset"] / 1e7, "d": chunk["duration"] / 1e7,
                                  "w": chunk["text"]})
        if speech and speech.strip() != text.strip():
            words = _remap(words, text)
        with open(words_path(out_path), "w", encoding="utf-8") as f:
            json.dump(words, f)

    async def _go_plain():
        await edge_tts.Communicate(spoken, config.VOICE, rate=rate or config.VOICE_RATE).save(out_path)

    last = None
    for attempt in range(4):
        try:
            asyncio.run(_go_timed() if attempt < 2 else _go_plain())   # last tries: plain, no timings
            return out_path
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(4)
    raise RuntimeError(f"edge-tts failed: {last}")


# Studio colour for the voice (warm low end, slightly softer top, a touch of room) so the narration sounds like a
# storyteller in a hall rather than a bare TTS voice. Timings are unchanged. Skipped if ffmpeg fails.
_FX = ("highpass=f=70,equalizer=f=140:width_type=q:width=1:g=3,equalizer=f=3500:width_type=q:width=1.2:g=-2,"
       "aecho=0.8:0.3:80:0.16,loudnorm=I=-16:TP=-1.5:LRA=9")


_SPEAKER_FILTERS = {
    "radio": "highpass=f=450,lowpass=f=3200,acompressor=threshold=-16dB:ratio=4,aecho=0.7:0.4:55:0.25",
    "npc": "asetrate=24000*0.92,aresample=24000,atempo=1/0.92",
}


def _apply_fx(path: str, af: str):
    tmp = str(path) + ".fx.mp3"
    try:
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(path), "-af", af, "-ar", "24000",
                        "-ac", "1", "-b:a", "96k", tmp], check=True)
        pathlib.Path(tmp).replace(path)
    except Exception as e:  # noqa: BLE001
        print(f"[tts] voice fx skipped: {str(e)[:120]}")
        pathlib.Path(tmp).unlink(missing_ok=True)


def _voice_fx(path: str):
    _apply_fx(path, _FX)


def synth(text: str, out_path: str, dry_run: bool = False, rate: str | None = None,
          speech: str | None = None, pitch: str | None = None, speaker: str = "narrator") -> str:
    out = _synth(text, out_path, dry_run=dry_run, rate=rate, speech=speech, pitch=pitch)
    if not dry_run:
        sp = str(speaker or "narrator").strip().lower()
        if sp in _SPEAKER_FILTERS:
            _apply_fx(out, _SPEAKER_FILTERS[sp])
        elif getattr(config, "VOICE_FX", False):
            _voice_fx(out)
    return out

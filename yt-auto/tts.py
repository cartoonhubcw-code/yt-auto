import asyncio
import json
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


def synth(text: str, out_path: str, dry_run: bool = False, rate: str | None = None,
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

import asyncio
import json
import subprocess
import time

import config


def words_path(audio_path) -> str:
    return str(audio_path) + ".words.json"


def synth(text: str, out_path: str, dry_run: bool = False, rate: str | None = None) -> str:
    """Writes the voiceover to out_path and the per-word timings to out_path + '.words.json'
    (used for the highlighted captions and the cuts)."""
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
        try:
            comm = edge_tts.Communicate(text, config.VOICE, boundary="WordBoundary", **kw)
        except TypeError:                      # older edge-tts without the boundary option
            comm = edge_tts.Communicate(text, config.VOICE, **kw)
        words = []
        with open(out_path, "wb") as f:
            async for chunk in comm.stream():
                if chunk["type"] == "audio":
                    f.write(chunk["data"])
                elif chunk["type"] == "WordBoundary":
                    words.append({"t": chunk["offset"] / 1e7, "d": chunk["duration"] / 1e7,
                                  "w": chunk["text"]})
        with open(words_path(out_path), "w", encoding="utf-8") as f:
            json.dump(words, f)

    async def _go_plain():
        await edge_tts.Communicate(text, config.VOICE, rate=rate or config.VOICE_RATE).save(out_path)

    last = None
    for attempt in range(4):
        try:
            asyncio.run(_go_timed() if attempt < 2 else _go_plain())   # last tries: plain, no timings
            return out_path
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(4)
    raise RuntimeError(f"edge-tts failed: {last}")

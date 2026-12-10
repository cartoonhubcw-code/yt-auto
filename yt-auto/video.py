"""Visuals + FFmpeg assembly: animated scenes, real 3D, stock b-roll cutaways, transitions,
music, sound effects, highlighted captions. Everything is free (Pillow, FFmpeg, numpy, Pexels free tier)."""
import json
import os
import random
import subprocess
import textwrap
import zlib
from pathlib import Path

import requests
from PIL import Image, ImageDraw, ImageFont

import animations
import blender_render
import config
import scene_engine
import style

try:
    import music
except Exception as _e:  # noqa: BLE001  (numpy missing -> video still works, just without music)
    music = None
    print(f"[music] disabled: {_e}")

FPS = config.FPS
FONTS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/Library/Fonts/Arial Bold.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
]
PALETTES = [((20, 30, 70), (60, 20, 90)), ((10, 60, 80), (10, 20, 50)),
            ((70, 20, 40), (20, 20, 60)), ((15, 70, 50), (10, 30, 60))]
ENC = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p", "-r", str(FPS)]

TRANSITIONS_LONG = ["fade", "slideleft", "circleopen", "wipeleft", "zoomin", "dissolve",
                    "slideright", "smoothleft", "radial", "fadeblack"]
TRANSITIONS_SHORT = ["slideup", "zoomin", "wipeleft", "circleopen", "slideleft", "smoothup", "radial"]


def run(cmd, cwd=None):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"Command failed: {' '.join(map(str, cmd))[:400]}\n{r.stderr[-1500:]}")
    return r.stdout


def duration(path) -> float:
    out = run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
               "-of", "default=nw=1:nk=1", str(path)])
    return float(out.strip())


def font(size):
    for f in FONTS:
        if os.path.exists(f):
            return ImageFont.truetype(f, size)
    return ImageFont.load_default()


# ---------------- visuals ----------------
def make_slide(text: str, idx: int, out_path: str, fmt: dict):
    W, H = fmt["width"], fmt["height"]
    top, bot = PALETTES[idx % len(PALETTES)]
    img = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(img)
    for y in range(H):
        t = y / H
        d.line([(0, y), (W, y)], fill=tuple(int(top[i] + (bot[i] - top[i]) * t) for i in range(3)))
    wrapped = "\n".join(textwrap.wrap(text, fmt["slide_wrap"]))
    d.multiline_text((W / 2, H / 2), wrapped, font=font(fmt["slide_font"]), fill="white",
                     anchor="mm", align="center", spacing=14)
    img.save(out_path)


def fetch_pexels_clip(keyword: str, out_path: str, used_ids: set, fmt: dict):
    """Return (path, credit) or (None, None). Needs PEXELS_API_KEY (free)."""
    key = os.getenv("PEXELS_API_KEY")
    if not key:
        return None, None
    try:
        r = requests.get(
            "https://api.pexels.com/videos/search",
            headers={"Authorization": key},
            params={"query": keyword, "orientation": fmt["orientation"], "size": "medium", "per_page": 10},
            timeout=30,
        )
        r.raise_for_status()
        videos = [v for v in r.json().get("videos", []) if v["id"] not in used_ids]
        if not videos:
            return None, None
        v = random.choice(videos[:6])
        files = [f for f in v["video_files"] if f.get("file_type") == "video/mp4" and f.get("width")]
        if not files:
            return None, None
        f = min(files, key=lambda x: abs(x["width"] - fmt["width"]))
        if not str(f["link"]).startswith("https://"):
            return None, None
        with requests.get(f["link"], stream=True, timeout=120) as dl:
            dl.raise_for_status()
            with open(out_path, "wb") as fh:
                for chunk in dl.iter_content(1 << 20):
                    fh.write(chunk)
        used_ids.add(v["id"])
        return out_path, v.get("user", {}).get("name")
    except Exception as e:  # noqa: BLE001
        print(f"[pexels] '{keyword}' failed: {e}")
        return None, None


def _slide_piece(scene, i, dur, out, fmt, work):
    slide = str(work / f"slide{i}.png")
    make_slide(scene.get("on_screen_text") or scene["visual_keyword"], i, slide, fmt)
    run(["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-framerate", str(FPS), "-i", slide,
         "-t", f"{dur:.3f}", "-an", *ENC, str(out)])


def _broll_piece(clip, dur, out, fmt):
    """Stock footage cutaway: slow pan, a touch more contrast/saturation, soft vignette."""
    W, H = fmt["width"], fmt["height"]
    sw, sh = int(W * 1.12) // 2 * 2, int(H * 1.12) // 2 * 2
    vf = (f"fps={FPS},scale={sw}:{sh}:force_original_aspect_ratio=increase,"
          f"crop={W}:{H}:x='(iw-{W})*(0.1+0.8*t/{dur:.2f})':y='(ih-{H})/2',"
          "eq=contrast=1.06:saturation=1.18,vignette=PI/6,format=yuv420p")
    run(["ffmpeg", "-y", "-loglevel", "error", "-stream_loop", "-1", "-i", str(clip),
         "-t", f"{dur:.3f}", "-an", "-vf", vf, *ENC, str(out)])


def _visual_raw(vis, scene, i, dur, out, fmt, work, title):
    """Animated / 3D / slide clip (video only) of exactly `dur` seconds."""
    W, H = fmt["width"], fmt["height"]
    if scene.get("story") and getattr(config, "STORY_VISUALS", True):
        prep = scene_engine.prepare(scene["story"], scene.get("_words") or [], dur, H > W, scene_id=i)
        if prep:
            vis = {"type": "story", "prep": prep}
        else:
            print(f"[story] scene {i}: storyboard unusable, using the template visual")
    if isinstance(vis, dict) and str(vis.get("type")) in blender_render.TEMPLATES:
        # Real 3D (Blender) only where Gemini asked for it, max N per video, otherwise the 2D version
        if blender_render.available() and _STATE["n3d"] < fmt["max_3d"]:
            _STATE["n3d"] += 1
            try:
                blender_render.render_scene(vis, scene, dur, None, out, W, H, FPS, 0,
                                            animations.theme_for(title), work, i)
                return
            except Exception as e:  # noqa: BLE001
                print(f"[blender] scene {i} failed, using 2D fallback: {e}")
        vis = dict(vis, type=blender_render.FALLBACK_2D[str(vis["type"])])
    # Vertical: subtitles live in the lower area, so drop the animation's own bottom caption
    if H > W and isinstance(vis, dict) and vis.get("type") in ("blocks", "bars", "wave"):
        vis = dict(vis, text="")
    if config.ANIMATED_VISUALS:
        try:
            animations.render_scene(vis, scene, dur, None, out, W, H, FPS, 0, animations.theme_for(title))
            return
        except Exception as e:  # noqa: BLE001
            print(f"[animation] scene {i} failed, using slide: {e}")
    _slide_piece(scene, i, dur, out, fmt, work)


PUNCH_ZOOMS = [0.0, 1.25, 0.0, 1.6, 0.15, 1.1]                         # relative to fmt["punch_zoom"]
PUNCH_FOCUS = [(0.5, 0.5), (0.38, 0.46), (0.62, 0.5), (0.5, 0.42), (0.44, 0.56), (0.58, 0.46)]


def _shot_plan(dur, shot_len, seed):
    """Cut points that give roughly `shot_len`-second shots (slightly uneven, so it feels edited, not robotic)."""
    n = int(round(dur / shot_len))
    if n < 2 or dur < shot_len * 1.6:
        return []
    rng = random.Random(seed)
    w = [1 + rng.uniform(-0.18, 0.18) for _ in range(n)]
    tot, acc, bounds = sum(w), 0.0, []
    for x in w:
        acc += dur * x / tot
        bounds.append(acc)
    bounds[-1] = dur
    return [0.0] + bounds


def _punch(path, dur, fmt, work, idx, shot_len):
    """Jump cuts with alternating punch-in framing on one continuous clip (the classic short-form edit).
    Returns [(cut_time, 'tick'), ...]."""
    b = _shot_plan(dur, shot_len, zlib.crc32(f"{idx}:{dur:.2f}".encode()))
    if not b:
        return []
    W, H = fmt["width"], fmt["height"]
    amp = fmt.get("punch_zoom", 0.09)
    parts = []
    for k in range(len(b) - 1):
        a, e = b[k], b[k + 1]
        L = e - a
        base = 1.0 + amp * PUNCH_ZOOMS[k % len(PUNCH_ZOOMS)]
        push = amp * 0.35
        fx, fy = PUNCH_FOCUS[k % len(PUNCH_FOCUS)]
        parts.append(
            f"[0:v]trim=start={a:.3f}:end={e:.3f},setpts=PTS-STARTPTS,"
            f"scale=w='trunc(iw*({base:.4f}+{push:.4f}*t/{L:.3f})/2)*2':h=-2:eval=frame,"
            f"crop={W}:{H}:x='(iw-ow)*{fx}':y='(ih-oh)*{fy}'[s{k}]")
    n = len(parts)
    parts.append("".join(f"[s{k}]" for k in range(n)) + f"concat=n={n}:v=1:a=0,format=yuv420p[o]")
    tmp = Path(str(path) + ".punch.mp4")
    run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(path), "-filter_complex", ";".join(parts),
         "-map", "[o]", "-an", *ENC, str(tmp)])
    os.replace(tmp, path)
    return [(t, "tick") for t in b[1:-1]]


def _visual_piece(vis, scene, i, dur, out, fmt, work, title):
    """Visual clip + learned-style jump cuts. Returns the list of cuts inside the clip."""
    _visual_raw(vis, scene, i, dur, out, fmt, work, title)
    if config.STYLE_CUTS and fmt.get("shot_len"):
        try:
            return _punch(out, dur, fmt, work, i, fmt.get("hook_shot_len", fmt["shot_len"]) if i == 0 else fmt["shot_len"])
        except Exception as e:  # noqa: BLE001
            print(f"[style] jump cuts skipped for scene {i}: {str(e)[:400]}")
    return []


def _broll_plan(i, vis, seg_dur):
    if isinstance(vis, dict) and vis.get("type") == "stock":
        return "full"
    if not config.BROLL or seg_dur < config.BROLL_MIN_SCENE:
        return None
    k = config.BROLL_EVERY
    if k and i % k == k - 1:
        return "head" if (i // k) % 2 == 1 else "tail"     # alternate: footage first / footage last
    return None


# ---------------- assembly ----------------
_STATE = {"n3d": 0}


def build_scene(i, scene, audio, work: Path, used_ids, fmt: dict, script_title="", extra=0.0, pre_rendered_3d=None):
    """Builds the video-only clip for one scene (length = narration + pad + extra for the transition).
    Returns (clip_path, credit, cut_times) where cut_times are hard cuts inside the scene."""
    seg_dur = duration(audio) + fmt["pad"]
    scene = dict(scene, _words=_scene_words(audio, scene["narration"], seg_dur - fmt["pad"]))
    total = seg_dur + extra
    seg = work / f"seg{i}.mp4"
    vis = scene.get("visual")
    plan = _broll_plan(i, vis, seg_dur)
    clip = credit = None
    if plan:
        clip, credit = fetch_pexels_clip(scene["visual_keyword"], str(work / f"clip{i}.mp4"), used_ids, fmt)
        if not clip:
            plan, credit = (None, None)

    if pre_rendered_3d and i in pre_rendered_3d:
        b3_path, b3_cuts = pre_rendered_3d[i]
        return b3_path, None, b3_cuts

    if plan == "full":
        _broll_piece(clip, total, seg, fmt)
        return seg, credit, []
    if plan is None:
        cuts = _visual_piece(vis, scene, i, total, seg, fmt, work, script_title)
        return seg, None, cuts

    db = max(1.6, round(seg_dur * config.BROLL_SHARE, 2))
    da = total - db
    pa, pb = work / f"seg{i}_a.mp4", work / f"seg{i}_b.mp4"
    if plan == "tail":      # animation, then cut to footage
        ca = _visual_piece(vis, scene, i, da, pa, fmt, work, script_title)
        _broll_piece(clip, db, pb, fmt)
        order, cuts = (pa, pb), ca + [(da, "hit")]
    else:                   # footage, then cut to animation
        _broll_piece(clip, db, pb, fmt)
        ca = _visual_piece(vis, scene, i, da, pa, fmt, work, script_title)
        order, cuts = (pb, pa), [(db, "hit")] + [(t + db, k) for t, k in ca]
    (work / f"cat{i}.txt").write_text("".join(f"file '{p.name}'\n" for p in order))
    run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", f"cat{i}.txt",
         "-c", "copy", seg.name], cwd=work)
    return seg, credit, cuts


# ---------------- captions (word-by-word highlight) ----------------
def _scene_words(audio, narration, adur):
    """[(start, end, word)] relative to the scene start; real timings when available."""
    p = Path(str(audio) + ".words.json")
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if data:
            return [(w["t"], w["t"] + max(w["d"], 0.05), w["w"]) for w in data]
    except Exception:  # noqa: BLE001
        pass
    words = narration.split()
    total = sum(len(w) + 1 for w in words) or 1
    out, t = [], 0.0
    for w in words:
        d = adur * (len(w) + 1) / total
        out.append((t, t + d, w))
        t += d
    return out


def _ass_time(t):
    t = max(0.0, t)
    cs = int(round(t * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02}:{s:02}.{cs:02}"


def build_ass(scene_words, path, fmt):
    """scene_words: list of (offset, [(start, end, word)]).
    Supports crisp 1-2 word outlined captions (BorderStyle=1, like reference) or boxed captions."""
    W, H = fmt["width"], fmt["height"]
    size, mv = fmt["cap_size"], fmt["cap_margin"]
    outline_only = bool(fmt.get("caption_outline_only", False))
    border_style = 1 if outline_only else 3
    outline_w = max(8, size // 10) if outline_only else max(6, size // 7)
    shadow_d = 3 if outline_only else 0
    outline_col = "&H00000000" if outline_only else "&H99101010"
    back_col = "&H80000000" if outline_only else "&H00000000"
    head = (
        "[Script Info]\nScriptType: v4.00+\n"
        f"PlayResX: {W}\nPlayResY: {H}\nWrapStyle: 0\nScaledBorderAndShadow: yes\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Default,{getattr(config, 'CAPTION_FONT', 'DejaVu Sans')},{size},&H00FFFFFF,&H00FFFFFF,{outline_col},{back_col},-1,0,0,0,100,100,0,0,{border_style},"
        f"{outline_w},{shadow_d},2,{int(W * 0.06)},{int(W * 0.06)},{mv},1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    per = max(1, fmt["words_per_caption"])
    chunks = []
    for off, words in scene_words:
        cur = []
        for s, e, w in words:
            w = w.replace("{", "").replace("}", "").replace("\\", "")
            if fmt.get("cap_upper"):
                w = w.upper()
            cur.append((off + s, off + e, w))
            if len(cur) >= per or w.rstrip().endswith((".", "?", "!")):
                chunks.append(cur)
                cur = []
        if cur:
            chunks.append(cur)
    active_col = getattr(config, "CAPTION_ACTIVE", "{\\1c&H00141210&\\3c&H0032E2FA&\\3a&H00&}")
    if outline_only:
        active_col = "{\\1c&H0032E2FA&\\fscx108\\fscy108}"
    lines = []
    for ci, ch in enumerate(chunks):
        nxt = chunks[ci + 1][0][0] if ci + 1 < len(chunks) else None
        for k in range(len(ch)):
            start = ch[k][0]
            if k + 1 < len(ch):
                end = ch[k + 1][0]
            else:
                end = ch[k][1] + 0.25
                if nxt is not None:
                    end = min(end, nxt)
            parts = []
            for j, (_, _, w) in enumerate(ch):
                parts.append((active_col + w + "{\\r}") if j == k else w)
            lines.append(f"Dialogue: 0,{_ass_time(start)},{_ass_time(end)},Default,,0,0,0,,{' '.join(parts)}")
    Path(path).write_text(head + "\n".join(lines) + "\n", encoding="utf-8")


# ---------------- final edit ----------------
def _pick_transitions(n, title, fmt):
    pool = TRANSITIONS_SHORT if fmt["orientation"] == "portrait" else TRANSITIONS_LONG
    rng = random.Random(zlib.crc32(title.encode("utf-8")))
    out, last = [], None
    for _ in range(max(n - 1, 0)):
        t = rng.choice([x for x in pool if x != last])
        out.append(t)
        last = t
    return out


# ---------------- audio mastering (separate stage: stems are levelled, mixed, then loudness-normalised) ----------------
def _ffq(args):
    import subprocess
    return subprocess.run(["ffmpeg", "-y", "-nostats", "-hide_banner", *map(str, args)], capture_output=True, text=True)


def _lufs(path):
    import re
    r = _ffq(["-i", path, "-af", "ebur128=peak=true", "-f", "null", "-"])
    m = re.findall(r"I:\s+(-?\d+(?:\.\d+)?)\s+LUFS", r.stderr or "")
    v = float(m[-1]) if m else None
    return v if v is not None and v > -69 else None


def _peak_db(path):
    import re
    r = _ffq(["-i", path, "-af", "volumedetect", "-f", "null", "-"])
    m = re.findall(r"max_volume:\s+(-?\d+(?:\.\d+)?) dB", r.stderr or "")
    return float(m[-1]) if m else None


def _master_audio(voice, mus, sfx, amb, total, work):
    """Level every stem to a sensible loudness relative to the voice, duck music + sfx under speech, add a limiter
    and a two-pass EBU R128 normalisation. Returns master.wav, or None if anything fails (old mix is used then)."""
    import json
    import math
    import re
    try:
        work = Path(work)
        tgt = float(getattr(config, "TARGET_LUFS", -16.0))
        fx = {
            "voice": "aresample=44100,aformat=channel_layouts=stereo,highpass=f=80,"
                     "acompressor=threshold=-20dB:ratio=3:attack=5:release=120:makeup=3,"
                     "equalizer=f=3000:t=q:w=1:g=1.5,alimiter=limit=0.89",
            "music": "aresample=44100,aformat=channel_layouts=stereo,highpass=f=90,lowpass=f=9500,"
                     "equalizer=f=2800:t=q:w=1:g=-4,afade=t=in:st=0:d=1.0,"
                     f"afade=t=out:st={max(0.5, total - 2.5):.2f}:d=2.5",
            "sfx": "aresample=44100,aformat=channel_layouts=stereo,highpass=f=70,lowpass=f=10000",
            "amb": "aresample=44100,aformat=channel_layouts=stereo,highpass=f=60,lowpass=f=8000",
        }
        stems = {}
        for name, src in (("voice", voice), ("music", mus), ("sfx", sfx), ("amb", amb)):
            if not src:
                continue
            out = work / f"m_{name}.wav"
            r = _ffq(["-i", Path(src), "-af", fx[name], "-t", f"{total:.3f}", "-c:a", "pcm_f32le", out])
            if r.returncode == 0 and out.exists():
                stems[name] = out
        if "voice" not in stems:
            return None
        lv = _lufs(stems["voice"])
        gains = {"voice": (tgt - 1.0 - lv) if lv is not None else 0.0}
        vref = tgt - 1.0                      # integrated voice loudness after levelling
        trim = lambda knob, base: 20.0 * math.log10(max(float(knob), 0.05) / base)   # noqa: E731
        if "music" in stems:
            lm = _lufs(stems["music"])
            rel = float(getattr(config, "MUSIC_BELOW_VOICE_LU", 17.0))
            gains["music"] = (vref - rel - lm) + trim(config.MUSIC_VOLUME, 0.55) if lm is not None else -22.0
        if "sfx" in stems:
            pk = _peak_db(stems["sfx"])
            peak_t = float(getattr(config, "SFX_PEAK_DB", -14.0))
            gains["sfx"] = max(-24.0, min(12.0, peak_t + trim(config.SFX_VOLUME, 0.6) - pk)) if pk is not None else -14.0
        if "amb" in stems:
            la = _lufs(stems["amb"])
            gains["amb"] = (vref - float(getattr(config, "AMBIENCE_BELOW_VOICE_LU", 24.0)) - la) if la is not None else -26.0

        cmd, f, labels, idx = [], [], {}, 0
        for name in ("voice", "music", "sfx", "amb"):
            if name in stems:
                cmd += ["-i", stems[name]]
                labels[name] = idx
                idx += 1
        f.append(f"[{labels['voice']}:a]volume={gains['voice']:.2f}dB,asplit=3[vo1][vo2][vo3]")
        mix = ["[vo1]"]
        if "music" in labels:
            f.append(f"[{labels['music']}:a]volume={gains['music']:.2f}dB[mu]")
            f.append("[mu][vo2]sidechaincompress=threshold=0.02:ratio=6:attack=20:release=600:makeup=1[mud]")
            mix.append("[mud]")
        if "sfx" in labels:
            f.append(f"[{labels['sfx']}:a]volume={gains['sfx']:.2f}dB[sx]")
            f.append("[sx][vo3]sidechaincompress=threshold=0.03:ratio=3:attack=10:release=250:makeup=1[sxd]")
            mix.append("[sxd]")
        if "amb" in labels:
            f.append(f"[{labels['amb']}:a]volume={gains['amb']:.2f}dB[ab]")
            mix.append("[ab]")
        f.append("".join(mix) + f"amix=inputs={len(mix)}:duration=first:normalize=0,alimiter=limit=0.95[mixout]")
        mix_wav = work / "m_mix.wav"
        r = _ffq(cmd + ["-filter_complex", ";".join(f), "-map", "[mixout]", "-t", f"{total:.3f}", "-c:a", "pcm_f32le", mix_wav])
        if r.returncode != 0:
            print(f"[audio] mix failed: {r.stderr[-300:]}")
            return None
        ln = f"loudnorm=I={tgt}:TP=-1.5:LRA=9"
        r1 = _ffq(["-i", mix_wav, "-af", ln + ":print_format=json", "-f", "null", "-"])
        blob = re.findall(r"\{[^{}]*\}", r1.stderr or "", flags=re.S)
        master = work / "master.wav"
        if blob:
            m = json.loads(blob[-1])
            ln2 = (ln + f":measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}"
                   f":measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true")
        else:
            ln2 = ln
        r2 = _ffq(["-i", mix_wav, "-af", ln2 + ",aresample=44100", "-c:a", "pcm_s16le", master])
        if r2.returncode != 0 or not master.exists():
            print(f"[audio] loudnorm failed: {r2.stderr[-300:]}")
            return None
        print(f"[audio] mastered: " + ", ".join(f"{k} {v:+.1f} dB" for k, v in gains.items()) + f" -> {_lufs(master)} LUFS")
        return master
    except Exception as e:  # noqa: BLE001
        print(f"[audio] mastering skipped ({str(e)[:160]})")
        return None


def _final(segs, acts, Ls, T, trans, aux, total, fmt, work, mode):
    """One FFmpeg pass: transitions + captions + (voice + ducked music + sfx) -> final.mp4"""
    n = len(segs)
    cmd = ["ffmpeg", "-y", "-loglevel", "error"]
    for s in segs:
        cmd += ["-i", s.name]
    voice, mus, sfx = aux[:3]
    amb = aux[3] if len(aux) > 3 else None
    master = _master_audio(voice, mus, sfx, amb, total, work)
    if master:
        cmd += ["-i", master.name]
    else:
        cmd += ["-i", voice.name]
        if mus:
            cmd += ["-i", mus.name]
        if sfx:
            cmd += ["-i", sfx.name]
        if amb:
            cmd += ["-i", amb.name]

    f = []
    if mode == "xfade" and n > 1 and T > 0:
        prev, acc = "0:v", acts[0]
        for i in range(1, n):
            off = acc - T
            lab = f"x{i}"
            f.append(f"[{prev}][{i}:v]xfade=transition={trans[i - 1]}:duration={T}:offset={off:.3f}[{lab}]")
            prev, acc = lab, acc + acts[i] - T
        f.append(f"[{prev}]null[vx]")
    else:
        for i in range(n):
            f.append(f"[{i}:v]trim=0:{Ls[i]:.3f},setpts=PTS-STARTPTS[t{i}]")
        f.append("".join(f"[t{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=0[vx]")
    f.append("[vx]ass=captions.ass[v]")

    vi = n
    next_idx = vi + 1
    f.append(f"[{vi}:a]aresample=44100,aformat=channel_layouts=stereo[vo]")
    mix_in = []
    if master:
        mus = sfx = amb = None          # already mixed into master.wav
        mix_in = ["[vo]"]
    elif mus:
        mi = next_idx
        next_idx += 1
        f.append("[vo]asplit=2[vo1][vo2]")
        f.append(f"[{mi}:a]volume={config.MUSIC_VOLUME},highpass=f=85,aresample=44100,aformat=channel_layouts=stereo[mu]")
        f.append("[mu][vo2]sidechaincompress=threshold=0.032:ratio=4.5:attack=15:release=550:makeup=1[duck]")
        mix_in = ["[vo1]", "[duck]"]
    else:
        mix_in = ["[vo]"]
    if sfx:
        si = next_idx
        next_idx += 1
        f.append(f"[{si}:a]volume={config.SFX_VOLUME},aresample=44100,aformat=channel_layouts=stereo[sx]")
        mix_in.append("[sx]")
    if amb:
        ai = next_idx
        next_idx += 1
        f.append(f"[{ai}:a]volume=0.22,aresample=44100,aformat=channel_layouts=stereo[ab]")
        mix_in.append("[ab]")
    if master:
        f.append("[vo]anull[a]")
    else:
        f.append("".join(mix_in) + f"amix=inputs={len(mix_in)}:duration=first:normalize=0,"
                 "loudnorm=I=-16:TP=-1.5:LRA=11[a]")
    cmd += ["-filter_complex", ";".join(f), "-map", "[v]", "-map", "[a]", "-t", f"{total:.3f}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-movflags", "+faststart", "final.mp4"]
    run(cmd, cwd=work)


def _voice_track(audios, Ls, work):
    cmd = ["ffmpeg", "-y", "-loglevel", "error"]
    for a in audios:
        cmd += ["-i", str(a)]
    f = [f"[{i}:a]aresample=44100,aformat=channel_layouts=stereo,atrim=0:{L:.3f},apad=whole_dur={L:.3f}[a{i}]"
         for i, L in enumerate(Ls)]
    f.append("".join(f"[a{i}]" for i in range(len(Ls))) + f"concat=n={len(Ls)}:v=0:a=1[o]")
    out = work / "voice.wav"
    run(cmd + ["-filter_complex", ";".join(f), "-map", "[o]", str(out)])
    return out


def assemble(script, audios, work: Path, fmt: dict):
    """Returns (final_video_path, credits list)."""
    fmt = style.apply(fmt)
    if fmt.get("style_from"):
        print(f"[style] {fmt['name']}: shot {fmt.get('shot_len')}s (hook {fmt.get('hook_shot_len')}s), punch-in {fmt.get('punch_zoom')}, learned from {fmt['style_from']}")
    _STATE["n3d"] = 0
    scenes = script["scenes"]
    n = len(scenes)
    use_3d_story = getattr(config, "VISUAL_STYLE", "story_3d") == "story_3d" and blender_render.available()
    # Hard cuts (T=0) in story_3d mode keep 3D shot boundaries, audio, and captions in exact millisecond sync
    T = 0.0 if use_3d_story else (float(fmt.get("transition", 0.3)) if config.TRANSITIONS else 0.0)
    used_ids, segs, credits, Ls, acts = set(), [], [], [], []
    scene_words, cuts_abs, cursor = [], [], 0.0

    # Pre-populate word timings & durations so all story_3d scenes can batch-render in ONE Blender process
    adurs = [duration(a) for a in audios]
    durs_total = []
    for i, (scene, audio, adur) in enumerate(zip(scenes, audios, adurs)):
        L = adur + fmt["pad"]
        extra = T if i < n - 1 else 0.0
        durs_total.append(L + extra)
        scene["_words"] = _scene_words(audio, scene["narration"], adur)

    pre_3d = {}
    if use_3d_story:
        try:
            pre_3d = blender_render.render_all_story_scenes(script, durs_total, work, fmt, FPS)
        except Exception as e:  # noqa: BLE001
            print(f"[blender:3d] batch render skipped ({str(e)[:200]})")
            pre_3d = {}

    for i, (scene, audio, adur) in enumerate(zip(scenes, audios, adurs)):
        L = adur + fmt["pad"]
        extra = T if i < n - 1 else 0.0
        seg, credit, cuts = build_scene(i, scene, audio, work, used_ids, fmt, script["title"], extra, pre_rendered_3d=pre_3d)
        segs.append(seg)
        Ls.append(L)
        acts.append(duration(seg))
        scene_words.append((cursor, _scene_words(audio, scene["narration"], adur)))
        cuts_abs += [(cursor + c, k) for c, k in cuts]
        cursor += L
        if credit:
            credits.append(credit)
    total = cursor

    build_ass(scene_words, work / "captions.ass", fmt)
    voice = _voice_track(audios, Ls, work)
    trans = _pick_transitions(n, script["title"], fmt)

    # sound effects on cuts + storyboard poses/props/emotions, music + world ambience under everything
    mus = sfx = amb = None
    seed = zlib.crc32(script["title"].encode("utf-8"))
    dom_style = str((script.get("domain_set") or {}).get("visual_style") or "")
    if music and config.MUSIC:
        try:
            m_style = script.get("music_style") or (script.get("_story") or {}).get("music_style") or "mystery_suspense"
            scene_cues = []
            c_t = 0.0
            for idx_s, s in enumerate(scenes):
                sc_len = Ls[idx_s] if idx_s < len(Ls) else 4.0
                cue = (s.get("story_3d") or {}).get("music_cue") or ""
                if cue:
                    scene_cues.append((c_t, c_t + sc_len, cue))
                c_t += sc_len
            mus = music.make_music(
                total + 1.0,
                seed,
                work / "music.wav",
                story_arc=(use_3d_story or getattr(config, "VISUAL_STYLE", "") == "story_3d"),
                music_style=m_style,
                scene_cues=scene_cues or None,
                domain_style=dom_style,
            )
        except Exception as e:  # noqa: BLE001
            print(f"[music] skipped: {e}")
    if music and config.SFX:
        try:
            ev, acc = [], acts[0]
            for i in range(1, n):
                if T > 0:
                    ev.append((acc - T + T / 2 - 0.3, "whoosh" if i % 2 else "whoosh_r"))
                acc += acts[i] - T
            ev += [(t - 0.02, k) for t, k in cuts_abs]
            cur_t = 0.0
            env_spans = []
            for i, s in enumerate(scenes):
                sc_len = Ls[i] if i < len(Ls) else 4.0
                st3 = s.get("story_3d") or {}
                if i > 0 and T == 0.0:
                    ev.append((max(0.0, cur_t - 0.06), "whoosh" if i % 2 else "whoosh_r"))
                env_spans.append((cur_t, cur_t + sc_len, st3.get("env") or "suburban_street", st3.get("mood") or "daylight"))
                if st3.get("overlay") == "mist":
                    ev.append((cur_t + 0.15, "hiss"))
                if st3.get("note_text") or st3.get("overlay") == "note":
                    ev.append((cur_t + 0.18, "pop"))
                if st3.get("music_cue") == "climax":
                    if cur_t >= 0.75:
                        ev.append((cur_t - 0.72, "riser"))
                    ev.append((cur_t + 0.04, "stinger"))
                if st3.get("crowd") in ("few", "horde") and i % 2 == 0:
                    ev.append((cur_t + 0.25, "cheer" if st3.get("crowd_style") in ("villagers", "fans") else "hiss"))
                shots = st3.get("shots") or []
                for k_sh, sh in enumerate(shots):
                    sh_t = cur_t + (float(sh["_t_start"]) if "_t_start" in sh else sc_len * (k_sh / max(1, len(shots))))
                    sh_dur = float(sh.get("_dur") or (sc_len / max(1, len(shots))))
                    for ch in (sh.get("chars") or [])[:2]:
                        px = float((ch.get("pos") or [0.0, 0.0])[0]) / 2.2
                        pose = str(ch.get("pose") or "")
                        emo = str(ch.get("emotion") or "")
                        if pose == "jump":
                            ev.append((sh_t + 0.05, "boing", px))
                            ev.append((sh_t + min(0.65, sh_dur * 0.65), "thud", px))
                        elif pose in ("fall", "fallen"):
                            ev.append((sh_t + 0.04, "whoosh_r", px))
                            ev.append((sh_t + min(0.45, sh_dur * 0.50), "thud", px))
                        elif pose == "kneel":
                            ev.append((sh_t + 0.08, "thud", px))
                        elif pose in ("walk", "run", "sneak", "climb"):
                            step_dt = 0.24 if pose == "run" else (0.38 if pose == "climb" else 0.42)
                            kind_step = "clunk" if pose == "climb" else "footstep"
                            st_t = 0.08
                            while st_t < sh_dur - 0.08:
                                ev.append((sh_t + st_t, kind_step, px))
                                st_t += step_dt
                        elif pose == "ride_bike":
                            ev.append((sh_t + 0.12, "bell", px))
                        elif pose == "pull_lever":
                            ev.append((sh_t + 0.22, "clunk", px))
                        elif pose == "hold_note":
                            ev.append((sh_t + 0.08, "pop", px))
                        elif pose == "cheer" or emo == "happy":
                            if k_sh > 0 or pose == "cheer":
                                ev.append((sh_t + 0.12, "sparkle", px))
                        elif emo == "shocked" and st3.get("music_cue") != "climax":
                            ev.append((sh_t + 0.08, "hit", px))
                cur_t += sc_len
            sfx_ov = {}
            try:
                import audio_sources
                sfx_ov = audio_sources.resolve_sfx_clips({str(e[1]) for e in ev}, work)
            except Exception:  # noqa: BLE001
                sfx_ov = {}
            sfx = music.make_sfx(total, ev, work / "sfx.wav", sfx_overrides=sfx_ov)
            if env_spans and hasattr(music, "make_ambience"):
                amb = music.make_ambience(total + 1.0, env_spans, work / "ambience.wav")
        except Exception as e:  # noqa: BLE001
            print(f"[sfx] skipped: {e}")

    try:
        if pre_3d and T == 0.0:
            _final(segs, acts, Ls, T, trans, (voice, mus, sfx, amb), total, fmt, work, "concat")
        else:
            _final(segs, acts, Ls, T, trans, (voice, mus, sfx, amb), total, fmt, work, "xfade")
    except RuntimeError as e:
        print(f"[edit] transitions failed, plain cuts instead: {str(e)[:600]}")
        _final(segs, acts, Ls, T, trans, (voice, mus, sfx, amb), total, fmt, work, "concat")
    return work / "final.mp4", sorted(set(credits))


def _frame_thumbnail(video: Path, title: str, out_path: Path, fmt: dict):
    W, H = fmt["width"], fmt["height"]
    frame = out_path.with_suffix(".frame.jpg")
    run(["ffmpeg", "-y", "-loglevel", "error", "-ss", "1.5", "-i", str(video),
         "-frames:v", "1", str(frame)])
    img = Image.open(frame).convert("RGB").resize((W, H))
    shade = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shade)
    for y in range(H // 3, H):
        sd.line([(0, y), (W, y)], fill=(0, 0, 0, int(210 * (y - H // 3) / (H - H // 3))))
    img = Image.alpha_composite(img.convert("RGBA"), shade).convert("RGB")
    d = ImageDraw.Draw(img)
    text = "\n".join(textwrap.wrap(title.upper(), 22)[:3])
    d.multiline_text((50, H - 40), text, font=font(76), fill="white", anchor="ld",
                     stroke_width=5, stroke_fill="black", spacing=10)
    img.save(out_path, quality=88)
    return out_path


def _thumb_object(script):
    """First library object that the storyboards use (the main subject of the video)."""
    try:
        import scene_engine
        names = []
        for sc in (script or {}).get("scenes", []):
            for o in ((sc.get("story") or {}).get("objects") or []):
                n = scene_engine.resolve(str(o.get("obj") or ""))
                if n and n not in ("ground", "arrow_down", "plus", "minus", "arrow_right") and n not in names:
                    names.append(n)
        return names[:2]
    except Exception:  # noqa: BLE001
        return []


def make_thumbnail(video: Path, title: str, out_path: Path, fmt: dict, script=None):
    """A clean designed thumbnail (no caption leftovers): gradient background, big bold title, the main object with a glow.
    Falls back to a plain video frame if anything goes wrong."""
    try:
        import numpy as np
        import scene_engine
        W, H = 1280, 720
        y = np.linspace(0, 1, H)[:, None, None]
        x = np.linspace(0, 1, W)[None, :, None]
        c0, c1 = np.array([8, 14, 40]), np.array([70, 24, 120])
        arr = c0 + (c1 - c0) * (0.55 * y + 0.45 * x)
        glow = np.exp(-(((x - 0.76) * 1.3) ** 2 + ((y - 0.5) * 1.8) ** 2) * 6)
        arr = np.clip(arr + glow * np.array([30, 90, 160]), 0, 255)
        img = Image.fromarray(arr.astype("uint8")).convert("RGBA")
        names = _thumb_object(script)
        if not names:
            raise RuntimeError("no object")
        for k, n in enumerate(names[:2]):
            im = scene_engine._tight(n)
            maxw = int(W * (0.36 if k == 0 else 0.17))
            maxh = int(H * (0.60 if k == 0 else 0.30))
            sc_ = min(maxw / im.width, maxh / im.height)
            ww, hh = int(im.width * sc_), int(im.height * sc_)
            sp = im.resize((ww, hh), Image.LANCZOS)
            g, pad = scene_engine._glow_of(("thumb", n, ww, hh), sp)
            cx, cy = (int(W * 0.76), int(H * 0.46)) if k == 0 else (int(W * 0.90), int(H * 0.84))
            cx, cy = min(cx, W - ww // 2 - 12), min(cy, H - hh // 2 - 12)
            img.alpha_composite(g, (max(0, cx - g.width // 2), max(0, cy - g.height // 2)))
            img.alpha_composite(sp, (cx - ww // 2, cy - hh // 2))
        d = ImageDraw.Draw(img)
        words = title.upper().replace("?", "").replace(":", "").split()
        stop = {"HOW", "DOES", "WHY", "DO", "THE", "A", "AN", "IN", "OF", "IS", "ARE", "TO", "WHAT", "REALLY", "ACTUALLY", "YOUR"}
        key = [w for w in words if w not in stop] or words
        text = " ".join(key[:4])
        lines = textwrap.wrap(text, 12, break_long_words=False)[:3]
        size = 150 if len(lines) <= 2 else 118
        while size > 40 and max(d.textlength(l, font=font(size)) for l in lines) > W * 0.56:
            size -= 6                                              # long words shrink instead of running off the picture
        f = font(size)
        y0 = H // 2 - int(len(lines) * size * 0.58)
        for i, ln in enumerate(lines):
            col = (255, 221, 51) if i == len(lines) - 1 else (255, 255, 255)
            d.text((54, y0 + i * int(size * 1.12)), ln, font=f, fill=col, stroke_width=8, stroke_fill=(10, 10, 30))
        img.convert("RGB").save(out_path, quality=90)
        return out_path
    except Exception as e:  # noqa: BLE001
        print(f"[thumbnail] designed version failed ({e}); using a video frame")
        return _frame_thumbnail(video, title, out_path, fmt)

"""Real-3D rendering bridge to Blender (headless CPU-optimized Workbench / Cycles).

Includes:
  * Legacy single-scene geometric templates (3d_cut / 3d_stack / 3d_gears)
  * Full-video batched 3D character storytelling (render_all_story_scenes -> blender_story.py)
    with Pillow-drawn expressive 2D face textures & glowing chest badges.
"""
import json
import math
import os
import re
import shutil
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

import animations
import config

HERE = Path(__file__).parent
RENDER_FPS = 24
TEMPLATES = {"3d_cut": "cut", "3d_stack": "stack", "3d_gears": "gears"}
FALLBACK_2D = {"3d_cut": "blocks", "3d_stack": "flow", "3d_gears": "cycle"}

_FONTS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
]


def available() -> bool:
    return bool(config.BLENDER_3D) and shutil.which(config.BLENDER_BIN) is not None


def _blender_cmd(script_name: str, spec_path: Path) -> list[str]:
    base = [config.BLENDER_BIN, "-b", "--factory-startup", "-noaudio", "-P", str(HERE / script_name), "--", str(spec_path)]
    xvfb = shutil.which("xvfb-run")
    if xvfb:
        return [xvfb, "-a", *base]
    return base


def _hex_rgb(h: str, default=(255, 204, 153)):
    s = str(h or "").strip().lstrip("#")
    if len(s) == 6:
        try:
            return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
        except ValueError:
            pass
    return default


def _draw_face_png(skin_hex: str, emotion: str, out_path: Path):
    """Draw a crisp 256x256 Roblox/cartoon-style face texture for the 3D head."""
    S = 256
    skin = _hex_rgb(skin_hex)
    im = Image.new("RGBA", (S, S), (*skin, 255))
    d = ImageDraw.Draw(im)
    blk = (22, 22, 28, 255)
    wht = (255, 255, 255, 255)
    red = (210, 48, 52, 255)
    tear = (120, 205, 255, 230)

    # Eyes
    lx, rx, ey = 84, 172, 108
    if emotion in ("shocked", "crying"):
        for cx in (lx, rx):
            d.ellipse([cx - 20, ey - 24, cx + 20, ey + 24], fill=blk)
            d.ellipse([cx - 9, ey - 14, cx + 3, ey - 2], fill=wht)
    elif emotion == "happy":
        for cx in (lx, rx):
            d.arc([cx - 22, ey - 14, cx + 22, ey + 20], start=190, end=350, fill=blk, width=9)
    else:
        for cx in (lx, rx):
            d.ellipse([cx - 16, ey - 22, cx + 16, ey + 22], fill=blk)
            d.ellipse([cx - 7, ey - 13, cx + 3, ey - 3], fill=wht)

    # Eyebrows
    if emotion == "angry":
        d.line([(56, 66), (106, 86)], fill=blk, width=10)
        d.line([(200, 66), (150, 86)], fill=blk, width=10)
    elif emotion in ("sad", "crying"):
        d.line([(56, 84), (106, 68)], fill=blk, width=9)
        d.line([(200, 84), (150, 68)], fill=blk, width=9)
    elif emotion == "shocked":
        d.arc([58, 52, 110, 84], start=190, end=350, fill=blk, width=9)
        d.arc([146, 52, 198, 84], start=190, end=350, fill=blk, width=9)
    elif emotion == "determined":
        d.line([(56, 72), (106, 82)], fill=blk, width=10)
        d.line([(200, 72), (150, 82)], fill=blk, width=10)

    # Tears
    if emotion == "crying":
        d.ellipse([lx - 26, ey + 22, lx - 10, ey + 44], fill=tear)
        d.ellipse([rx + 10, ey + 22, rx + 26, ey + 44], fill=tear)

    # Mouth
    my = 178
    if emotion == "happy":
        d.chord([84, my - 26, 172, my + 32], start=0, end=180, fill=blk)
        d.chord([96, my - 6, 160, my + 24], start=0, end=180, fill=red)
    elif emotion == "shocked":
        d.ellipse([104, my - 24, 152, my + 26], fill=blk)
        d.ellipse([114, my - 4, 142, my + 20], fill=red)
    elif emotion in ("angry", "determined"):
        d.arc([88, my - 6, 168, my + 34], start=195, end=345, fill=blk, width=10)
    elif emotion in ("sad", "crying"):
        d.arc([92, my - 2, 164, my + 34], start=195, end=345, fill=blk, width=9)
    else:
        d.arc([94, my - 14, 162, my + 18], start=15, end=165, fill=blk, width=9)

    im.save(out_path)


def _draw_badge_png(text: str, out_path: Path):
    W, H = 256, 128
    im = Image.new("RGBA", (W, H), (14, 18, 28, 255))
    d = ImageDraw.Draw(im)
    is_alert = text.strip() in ("0", "MYTH", "ALERT") or (text.strip().isdigit() and int(text.strip()) <= 300)
    border = (255, 88, 60, 255) if is_alert else (75, 225, 210, 255)
    tcol = (255, 110, 80, 255) if is_alert else (255, 255, 255, 255)
    d.rounded_rectangle([6, 6, W - 7, H - 7], radius=22, fill=(14, 18, 28, 255), outline=border, width=8)
    f = None
    for fp in _FONTS:
        if os.path.exists(fp):
            sz = 64 if len(text) <= 5 else (44 if len(text) <= 9 else 32)
            f = ImageFont.truetype(fp, sz)
            break
    if f is None:
        f = ImageFont.load_default()
    d.text((W / 2, H / 2), text[:12], font=f, fill=tcol, anchor="mm")
    im.save(out_path)


def _norm_w(w: str) -> str:
    return re.sub(r"[^\w]", "", str(w or "").lower(), flags=re.U)


def _shot_frames(shots: list[dict], word_timings: list[tuple[float, float, str]], dur: float, fps: int) -> list[dict]:
    """Map word-triggered sub-shots into exact Blender [start_f, end_f] ranges (exact -> prefix -> proportional)."""
    n_frames = max(1, int(math.ceil(dur * fps)))
    if not shots:
        return [{"start_f": 1, "end_f": n_frames, "cam": "medium", "focus_char": "hero", "chars": []}]

    starts = [1]
    last_t = 0.0
    for idx in range(1, len(shots)):
        w_target = _norm_w(shots[idx].get("word"))
        matched_t = None
        if w_target and word_timings:
            for wt, _, ww in word_timings:
                wn = _norm_w(ww)
                if wt > last_t + 0.30 and (wn == w_target or (len(w_target) >= 4 and (wn.startswith(w_target[:4]) or w_target in wn))):
                    matched_t = wt
                    break
        if matched_t is None:
            matched_t = dur * idx / len(shots)
        last_t = max(last_t + 0.35, min(dur - 0.35, matched_t))
        fr = max(starts[-1] + 4, min(n_frames - 2, 1 + int(round(last_t * fps))))
        starts.append(fr)

    out = []
    for idx, sh in enumerate(shots):
        f0 = starts[idx]
        f1 = (starts[idx + 1] - 1) if idx + 1 < len(starts) else n_frames
        out.append(dict(sh, start_f=f0, end_f=max(f0, f1)))
    return out


def render_all_story_scenes(script: dict, durations: list[float], work: Path, fmt: dict, fps: int) -> dict[int, tuple[Path, list[tuple[float, str]]]]:
    """Batch-render ALL story_3d scenes in one Blender pass. Returns {scene_idx: (mp4_path, cut_times)}."""
    if not available():
        return {}
    scenes = script.get("scenes") or []
    if not any(s.get("story_3d") for s in scenes):
        return {}

    work = Path(work)
    faces_dir = work / "_faces"
    badges_dir = work / "_badges"
    faces_dir.mkdir(parents=True, exist_ok=True)
    badges_dir.mkdir(parents=True, exist_ok=True)

    cast_raw = script.get("cast") or {}
    # Collect used emotions per char and used badges
    used_emos = {cid: {"neutral", "determined"} for cid in cast_raw}
    used_badges = set()
    for s in scenes:
        st3 = s.get("story_3d") or {}
        for sh in st3.get("shots") or []:
            for ch in sh.get("chars") or []:
                cid = ch.get("id")
                if cid in used_emos and ch.get("emotion"):
                    used_emos[cid].add(ch["emotion"])
                if ch.get("badge"):
                    used_badges.add(str(ch["badge"])[:12])

    cast_spec = {}
    for cid, cinfo in cast_raw.items():
        ftex = {}
        for emo in sorted(used_emos.get(cid, {"neutral"})):
            fp = faces_dir / f"{cid}_{emo}.png"
            _draw_face_png(cinfo.get("skin", "#ffcc99"), emo, fp)
            ftex[emo] = str(fp)
        cast_spec[cid] = dict(cinfo, face_textures=ftex)

    badge_textures = {}
    for btxt in sorted(used_badges):
        safe = re.sub(r"[^a-zA-Z0-9_]", "_", btxt)[:18] or "b"
        bp = badges_dir / f"badge_{safe}_{abs(hash(btxt)) % 9999}.png"
        _draw_badge_png(btxt, bp)
        badge_textures[btxt] = str(bp)

    W, H = fmt["width"], fmt["height"]
    # Render at 720p in Blender for speed, then Lanczos upscale to target (W, H) in FFmpeg
    target_short_side = 720
    scale_k = min(1.0, target_short_side / min(W, H))
    rx = max(360, int(round(W * scale_k)) // 2 * 2)
    ry = max(360, int(round(H * scale_k)) // 2 * 2)

    scenes_spec = []
    scene_cuts = {}
    for i, (s, dur) in enumerate(zip(scenes, durations)):
        st3 = s.get("story_3d")
        if not st3:
            continue
        fdir = work / f"b3d_{i}"
        fdir.mkdir(parents=True, exist_ok=True)
        n_frames = max(1, int(math.ceil(dur * RENDER_FPS)))
        shots_timed = _shot_frames(st3.get("shots") or [], s.get("_words") or [], dur, RENDER_FPS)
        scene_cuts[i] = [((sh["start_f"] - 1) / RENDER_FPS, "tick") for sh in shots_timed[1:]]
        scenes_spec.append({
            "idx": i,
            "frames": n_frames,
            "out_dir": str(fdir),
            "env": st3.get("env") or "suburban_street",
            "mood": st3.get("mood") or "daylight",
            "props": st3.get("props") or [],
            "shots": shots_timed,
        })

    if not scenes_spec:
        return {}

    engine = getattr(config, "BLENDER_ENGINE", "WORKBENCH")
    use_2d_bg = bool(getattr(config, "STORY_2D_BG", True))
    spec = {
        "fps": RENDER_FPS,
        "res": [rx, ry],
        "engine": engine,
        "samples": int(getattr(config, "BLENDER_SAMPLES", 6)),
        "transparent_bg": use_2d_bg,
        "cast": cast_spec,
        "badge_textures": badge_textures,
        "scenes": scenes_spec,
    }
    spec_path = work / "story3d_spec.json"
    spec_path.write_text(json.dumps(spec), encoding="utf-8")

    # Try fast Workbench first; fall back to low-sample Cycles CPU if OpenGL/xvfb fails
    rendered_ok = False
    for eng_try in ([engine, "CYCLES"] if engine != "CYCLES" else ["CYCLES"]):
        spec["engine"] = eng_try
        spec_path.write_text(json.dumps(spec), encoding="utf-8")
        try:
            r = subprocess.run(
                _blender_cmd("blender_story.py", spec_path),
                capture_output=True,
                text=True,
                timeout=max(300, int(getattr(config, "BLENDER_TIMEOUT", 1200))),
            )
            all_have_frames = all(
                len(list(Path(sc["out_dir"]).glob("f_*.png"))) >= sc["frames"]
                for sc in scenes_spec
            )
            if r.returncode == 0 and all_have_frames:
                print(f"[blender:3d] rendered {len(scenes_spec)} scenes via {eng_try} ({rx}x{ry}@{RENDER_FPS}fps)")
                rendered_ok = True
                break
            print(f"[blender:3d] {eng_try} incomplete (rc={r.returncode}): {(r.stderr or r.stdout)[-400:]}")
        except Exception as e:  # noqa: BLE001
            print(f"[blender:3d] {eng_try} failed: {str(e)[:200]}")

    if not rendered_ok:
        return {}

    out_map = {}
    for sc, dur in zip(scenes_spec, [durations[x["idx"]] for x in scenes_spec]):
        idx = sc["idx"]
        fdir = Path(sc["out_dir"])
        out_mp4 = work / f"b3d_scene_{idx}.mp4"
        bg_mp4 = None
        if use_2d_bg:
            try:
                bg_mp4 = work / f"bg2d_{idx}.mp4"
                animations.render_env_bg(sc["env"], sc["mood"], sc["shots"], dur, bg_mp4, W, H, fps, render_fps=RENDER_FPS)
            except Exception as e:  # noqa: BLE001
                print(f"[blender:2dbg] scene {idx} background failed ({str(e)[:120]}) - using raw 3D alpha output")
                bg_mp4 = None
        if bg_mp4 and bg_mp4.exists():
            cmd = [
                "ffmpeg", "-y", "-loglevel", "error",
                "-i", str(bg_mp4),
                "-framerate", str(RENDER_FPS), "-i", str(fdir / "f_%04d.png"),
                "-filter_complex", f"[1:v]scale={W}:{H}:flags=lanczos,fps={fps},format=rgba[fg];[0:v][fg]overlay=0:0:eof_action=pass:format=auto,format=yuv420p[o]",
                "-map", "[o]", "-t", f"{dur:.3f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                "-r", str(fps), str(out_mp4),
            ]
        else:
            cmd = [
                "ffmpeg", "-y", "-loglevel", "error",
                "-framerate", str(RENDER_FPS), "-i", str(fdir / "f_%04d.png"),
                "-vf", f"scale={W}:{H}:flags=lanczos,fps={fps},format=yuv420p",
                "-t", f"{dur:.3f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                "-r", str(fps), str(out_mp4),
            ]
        subprocess.run(cmd, check=True, capture_output=True, text=True)
        if bg_mp4:
            bg_mp4.unlink(missing_ok=True)
        shutil.rmtree(fdir, ignore_errors=True)
        out_map[idx] = (out_mp4, scene_cuts.get(idx, []))
    return out_map


def render_scene(vis, scene, duration, audio, out_path, W, H, fps, pad, theme, work, idx):
    name = TEMPLATES[str(vis.get("type"))]
    work = Path(work)
    frames_dir = work / f"blender{idx}"
    frames_dir.mkdir(parents=True, exist_ok=True)
    n = int(math.ceil(duration * RENDER_FPS))
    k = min(1.0, 960 / max(W, H))
    rx, ry = int(W * k) // 2 * 2, int(H * k) // 2 * 2
    spec = {
        "template": name, "frames": n, "fps": RENDER_FPS, "res": [rx, ry],
        "portrait": H > W, "theme": theme, "out_dir": str(frames_dir),
        "samples": config.BLENDER_SAMPLES,
    }
    spec_path = work / f"blender{idx}.json"
    spec_path.write_text(json.dumps(spec), encoding="utf-8")
    cmd = _blender_cmd("blender_scene.py", spec_path)
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=config.BLENDER_TIMEOUT)
    got = len(list(frames_dir.glob("f_*.png")))
    if r.returncode != 0 or got < n:
        raise RuntimeError(f"blender rc={r.returncode} frames={got}/{n}\n{(r.stderr or r.stdout)[-1200:]}")

    ov = Image.new("RGBA", (W * animations.S, H * animations.S), (0, 0, 0, 0))
    c = animations.Ctx(W, H, theme, ov)
    animations.headline(c, scene.get("on_screen_text", ""), 5.0)
    caption = str(vis.get("text") or "")[:60]
    if caption:
        c.text(W / 2, H * 0.80, caption, c.u * 0.055, maxw=W * 0.86)
    pill = work / f"overlay{idx}.png"
    ov.reduce(animations.S).save(pill)

    fc = (
        f"[0:v]scale={W}:{H}:flags=lanczos,fps={fps}[v];"
        f"[1:v]format=rgba,fade=t=in:st=0.2:d=0.3:alpha=1[p];"
        f"[v][p]overlay=0:0:format=auto,format=yuv420p[o]"
    )
    subprocess.run(
        [
            "ffmpeg", "-y", "-loglevel", "error", "-framerate", str(RENDER_FPS),
            "-i", str(frames_dir / "f_%04d.png"), "-loop", "1", "-framerate", str(fps), "-i", str(pill),
            "-filter_complex", fc, "-map", "[o]", "-t", f"{duration:.3f}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-r", str(fps), str(out_path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    shutil.rmtree(frames_dir, ignore_errors=True)
    return out_path

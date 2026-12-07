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


def _draw_face_png(skin_hex: str, emotion: str, out_path: Path, mouth_open: bool = False, blink: bool = False, face_features=()):
    """Draw a crisp 512x512 character face texture supporting researched features (mustache, glasses, beard, tilak, scar)."""
    S = 512
    skin = _hex_rgb(skin_hex)
    im = Image.new("RGBA", (S, S), (*skin, 255))
    d = ImageDraw.Draw(im)
    blk = (20, 20, 26, 255)
    wht = (255, 255, 255, 255)
    red = (212, 52, 56, 255)
    tear = (115, 205, 255, 235)
    feats = {str(f).lower() for f in (face_features or ())}

    # Optional forehead tilak or cheek scar
    if "tilak" in feats:
        d.polygon([(256, 48), (242, 118), (256, 134), (270, 118)], fill=(215, 42, 32, 255))
        d.line([(256, 62), (256, 122)], fill=(248, 210, 68, 255), width=6)
    if "scar" in feats:
        d.line([(312, 256), (392, 316)], fill=(155, 72, 68, 220), width=10)

    # Eyes
    lx, rx, ey = 168, 344, 214
    if blink:
        for cx in (lx, rx):
            d.line([(cx - 34, ey), (cx + 34, ey)], fill=blk, width=16)
    elif emotion in ("shocked", "crying"):
        for cx in (lx, rx):
            d.ellipse([cx - 42, ey - 48, cx + 42, ey + 48], fill=wht, outline=blk, width=12)
            d.ellipse([cx - 22, ey - 26, cx + 22, ey + 26], fill=blk)
            d.ellipse([cx - 10, ey - 16, cx + 6, ey], fill=wht)
    elif emotion == "happy":
        for cx in (lx, rx):
            d.arc([cx - 42, ey - 26, cx + 42, ey + 36], start=190, end=350, fill=blk, width=18)
    else:
        for cx in (lx, rx):
            d.ellipse([cx - 36, ey - 44, cx + 36, ey + 44], fill=wht, outline=blk, width=12)
            d.ellipse([cx - 20, ey - 24, cx + 20, ey + 24], fill=blk)
            d.ellipse([cx - 9, ey - 15, cx + 5, ey - 1], fill=wht)

    # Eyebrows
    if emotion == "angry":
        d.line([(112, 132), (214, 168)], fill=blk, width=18)
        d.line([(400, 132), (298, 168)], fill=blk, width=18)
    elif emotion in ("sad", "crying"):
        d.line([(114, 168), (212, 136)], fill=blk, width=16)
        d.line([(398, 168), (300, 136)], fill=blk, width=16)
    elif emotion == "shocked":
        d.arc([116, 102, 222, 164], start=190, end=350, fill=blk, width=16)
        d.arc([290, 102, 396, 164], start=190, end=350, fill=blk, width=16)
    elif emotion == "determined":
        d.line([(114, 144), (214, 162)], fill=blk, width=18)
        d.line([(398, 144), (298, 162)], fill=blk, width=18)

    # Glasses around eyes
    if "glasses" in feats:
        d.arc([lx - 60, ey - 58, lx + 60, ey + 58], start=0, end=360, fill=blk, width=12)
        d.arc([rx - 60, ey - 58, rx + 60, ey + 58], start=0, end=360, fill=blk, width=12)
        d.line([(lx + 58, ey - 6), (rx - 58, ey - 6)], fill=blk, width=11)
        d.line([(48, ey - 10), (lx - 58, ey - 6)], fill=blk, width=10)
        d.line([(rx + 58, ey - 6), (464, ey - 10)], fill=blk, width=10)

    # Tears
    if emotion == "crying":
        d.ellipse([lx - 48, ey + 42, lx - 18, ey + 86], fill=tear)
        d.ellipse([rx + 18, ey + 42, rx + 48, ey + 86], fill=tear)

    # Beard (lower jaw outline/chin)
    if "beard" in feats:
        d.chord([118, 305, 394, 495], start=0, end=180, fill=(42, 34, 30, 235))

    # Mouth (syncs open when speaking!)
    my = 356
    if mouth_open:
        d.ellipse([204, my - 38, 308, my + 44], fill=blk)
        d.ellipse([224, my + 2, 288, my + 34], fill=red)
    elif emotion == "happy":
        d.chord([168, my - 46, 344, my + 62], start=0, end=180, fill=blk)
        d.chord([192, my - 10, 320, my + 46], start=0, end=180, fill=red)
    elif emotion == "shocked":
        d.ellipse([206, my - 46, 306, my + 50], fill=blk)
        d.ellipse([226, my - 6, 286, my + 38], fill=red)
    elif emotion in ("angry", "determined"):
        d.arc([176, my - 10, 336, my + 66], start=195, end=345, fill=blk, width=18)
    elif emotion in ("sad", "crying"):
        d.arc([184, my - 4, 328, my + 64], start=195, end=345, fill=blk, width=16)
    else:
        d.arc([188, my - 24, 324, my + 34], start=15, end=165, fill=blk, width=16)

    # Mustache above mouth (classic expressive handlebar/arch)
    if "mustache" in feats:
        d.chord([146, 278, 258, 336], start=180, end=360, fill=blk)
        d.chord([254, 278, 366, 336], start=180, end=360, fill=blk)
        d.ellipse([136, 294, 178, 332], fill=blk)
        d.ellipse([334, 294, 376, 332], fill=blk)

    im.save(out_path)


def _draw_sky_png(mood: str, out_path: Path, sky_top: str = "", sky_horizon: str = ""):
    """Draw a stylized 1024x512 sky gradient with custom story palette colors, stars, or clouds."""
    W, H = 1024, 512
    pal_map = {
        "night": ((10, 14, 34), (32, 46, 86)),
        "dawn": ((34, 48, 88), (168, 122, 138)),
        "sunset": ((86, 46, 108), (242, 138, 82)),
        "daylight": ((68, 148, 232), (186, 226, 252)),
    }
    def_t, def_h = pal_map.get(mood, pal_map["daylight"])
    top_rgb = _hex_rgb(sky_top, def_t) if (sky_top and mood == "daylight") else def_t
    hor_rgb = _hex_rgb(sky_horizon, def_h) if (sky_horizon and mood == "daylight") else def_h
    g = Image.linear_gradient("L").resize((W, H))
    im = Image.composite(Image.new("RGB", (W, H), hor_rgb), Image.new("RGB", (W, H), top_rgb), g).convert("RGBA")
    d = ImageDraw.Draw(im, "RGBA")
    if mood in ("night", "dawn"):
        for k in range(42):
            sx, sy = (k * 137 + 29) % W, (k * 73 + 17) % int(H * 0.68)
            r = 2 + (k % 3)
            d.ellipse([sx - r, sy - r, sx + r, sy + r], fill=(242, 248, 255, 210 if mood == "night" else 120))
    for k in range(5):
        cx, cy = 120 + k * 210, 110 + (k % 2) * 55
        col = (255, 195, 155, 70) if mood in ("sunset", "dawn") else ((190, 210, 245, 45) if mood == "night" else (255, 255, 255, 125))
        d.ellipse([cx - 95, cy - 26, cx + 95, cy + 26], fill=col)
        d.ellipse([cx - 50, cy - 42, cx + 55, cy + 16], fill=col)
    im.save(out_path)


def _draw_note_png(text: str, out_path: Path):
    """Draw a legible handwritten-paper note texture for 3D notes and close-up reveals."""
    W, H = 512, 384
    im = Image.new("RGBA", (W, H), (222, 208, 182, 255))
    d = ImageDraw.Draw(im)
    d.rectangle([12, 12, W - 13, H - 13], outline=(165, 146, 118, 255), width=6)
    for y in range(64, H - 30, 56):
        d.line([(28, y), (W - 28, y)], fill=(196, 182, 158, 200), width=2)
    f = None
    for fp in _FONTS:
        if os.path.exists(fp):
            f = ImageFont.truetype(fp, 36)
            break
    if f is None:
        f = ImageFont.load_default()
    words = (text or "KEEP GOING").upper().split()
    lines, cur = [], ""
    for w in words:
        cand = (cur + " " + w).strip()
        if len(cand) > 18 and cur:
            lines.append(cur)
            cur = w
        else:
            cur = cand
    if cur:
        lines.append(cur)
    y0 = max(44, (H - len(lines) * 52) // 2)
    for idx, ln in enumerate(lines[:5]):
        d.text((W / 2, y0 + idx * 52), ln, font=f, fill=(38, 36, 40, 255), anchor="mm")
    im.save(out_path)


def _draw_scope_png(W: int, H: int, out_path: Path):
    """Draw a dark periscope/binocular circle vignette PNG for FFmpeg overlay."""
    im = Image.new("RGBA", (W, H), (6, 8, 12, 255))
    d = ImageDraw.Draw(im)
    r = int(min(W, H) * 0.41)
    cx, cy = W // 2, H // 2
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(0, 0, 0, 0), outline=(45, 55, 68, 255), width=14)
    d.line([(cx - r, cy), (cx - int(r * 0.28), cy)], fill=(160, 210, 230, 140), width=3)
    d.line([(cx + int(r * 0.28), cy), (cx + r, cy)], fill=(160, 210, 230, 140), width=3)
    d.line([(cx, cy - r), (cx, cy - int(r * 0.28))], fill=(160, 210, 230, 140), width=3)
    d.line([(cx, cy + int(r * 0.28)), (cx, cy + r)], fill=(160, 210, 230, 140), width=3)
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
        feats = cinfo.get("face_features") or ()
        for emo in sorted(used_emos.get(cid, {"neutral"})):
            fp = faces_dir / f"{cid}_{emo}.png"
            _draw_face_png(cinfo.get("skin", "#ffcc99"), emo, fp, mouth_open=False, face_features=feats)
            ftex[emo] = str(fp)
            fp_talk = faces_dir / f"{cid}_{emo}_talk.png"
            _draw_face_png(cinfo.get("skin", "#ffcc99"), emo, fp_talk, mouth_open=True, face_features=feats)
            ftex[f"{emo}_talk"] = str(fp_talk)
        fp_blk = faces_dir / f"{cid}_blink.png"
        _draw_face_png(cinfo.get("skin", "#ffcc99"), "neutral", fp_blk, blink=True, face_features=feats)
        ftex["blink"] = str(fp_blk)
        cast_spec[cid] = dict(cinfo, face_textures=ftex)

    sky_dir = work / "_skies"
    sky_dir.mkdir(parents=True, exist_ok=True)
    sky_textures = {}
    for mname in ("daylight", "dawn", "sunset", "night"):
        sp = sky_dir / f"sky_{mname}.png"
        _draw_sky_png(mname, sp)
        sky_textures[mname] = str(sp)
    for i, s in enumerate(scenes):
        st3 = s.get("story_3d") or {}
        pal = st3.get("palette") or {}
        mname = st3.get("mood") or "daylight"
        if pal.get("sky_top") or pal.get("sky_horizon"):
            skey = f"{mname}_{i}"
            sp = sky_dir / f"sky_{skey}.png"
            _draw_sky_png(mname, sp, sky_top=pal.get("sky_top", ""), sky_horizon=pal.get("sky_horizon", ""))
            sky_textures[skey] = str(sp)

    note_textures = {}
    for i, s in enumerate(scenes):
        st3 = s.get("story_3d") or {}
        ntxt = (st3.get("note_text") or s.get("note_text") or "").strip()
        if ntxt or st3.get("overlay") == "note":
            np_img = badges_dir / f"note_{i}.png"
            _draw_note_png(ntxt or "READ THIS", np_img)
            note_textures[str(i)] = str(np_img)

    badge_textures = {}
    for btxt in sorted(used_badges):
        safe = re.sub(r"[^a-zA-Z0-9_]", "_", btxt)[:18] or "b"
        bp = badges_dir / f"badge_{safe}_{abs(hash(btxt)) % 9999}.png"
        _draw_badge_png(btxt, bp)
        badge_textures[btxt] = str(bp)

    W, H = fmt["width"], fmt["height"]
    # Render at 540p in Blender for ~58% less CPU load, then Lanczos upscale cleanly to 1080p in FFmpeg
    target_short_side = 540
    scale_k = min(1.0, target_short_side / min(W, H))
    rx = max(360, int(round(W * scale_k)) // 2 * 2)
    ry = max(360, int(round(H * scale_k)) // 2 * 2)

    scenes_spec = []
    scene_cuts = {}
    scene_overlays = {}
    for i, (s, dur) in enumerate(zip(scenes, durations)):
        st3 = s.get("story_3d")
        if not st3:
            continue
        fdir = work / f"b3d_{i}"
        fdir.mkdir(parents=True, exist_ok=True)
        n_frames = max(1, int(math.ceil(dur * RENDER_FPS)))
        wtim = s.get("_words") or []
        shots_timed = _shot_frames(st3.get("shots") or [], wtim, dur, RENDER_FPS)
        scene_cuts[i] = [((sh["start_f"] - 1) / RENDER_FPS, "tick") for sh in shots_timed[1:]]
        talk_frames = sorted({
            max(1, min(n_frames, 1 + int(round(wt * RENDER_FPS)) + k))
            for wt, wd, _ in wtim
            for k in range(max(1, int(round(wd * RENDER_FPS))))
        })
        ov_type = str(st3.get("overlay") or "")
        atmo = str(st3.get("atmosphere") or "clear")
        mname = st3.get("mood") or "daylight"
        skey = f"{mname}_{i}" if f"{mname}_{i}" in sky_textures else mname
        scene_overlays[i] = (ov_type, str(st3.get("note_text") or s.get("note_text") or ""), atmo)
        scenes_spec.append({
            "idx": i,
            "frames": n_frames,
            "out_dir": str(fdir),
            "env": st3.get("env") or "suburban_street",
            "mood": mname,
            "sky_key": skey,
            "atmosphere": atmo,
            "palette": st3.get("palette") or {},
            "crowd": st3.get("crowd") or "none",
            "overlay": ov_type,
            "note_key": str(i) if str(i) in note_textures else "",
            "talk_frames": talk_frames,
            "props": st3.get("props") or [],
            "shots": shots_timed,
        })

    if not scenes_spec:
        return {}

    engine = getattr(config, "BLENDER_ENGINE", "WORKBENCH")
    use_2d_bg = bool(getattr(config, "STORY_2D_BG", False))
    spec = {
        "fps": RENDER_FPS,
        "res": [rx, ry],
        "engine": engine,
        "samples": int(getattr(config, "BLENDER_SAMPLES", 6)),
        "transparent_bg": use_2d_bg,
        "cast": cast_spec,
        "assets_dir": str(HERE / "assets_glb"),
        "sky_textures": sky_textures,
        "note_textures": note_textures,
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
                for line in (r.stdout or "").splitlines():
                    if "[blender_story]" in line:
                        print(line)
                print(f"[blender:3d] rendered {len(scenes_spec)} scenes via {eng_try} ({rx}x{ry}@{RENDER_FPS}fps)")
                rendered_ok = True
                break
            print(f"[blender:3d] {eng_try} incomplete (rc={r.returncode}): {(r.stderr or r.stdout)[-400:]}")
        except Exception as e:  # noqa: BLE001
            print(f"[blender:3d] {eng_try} failed: {str(e)[:200]}")

    if not rendered_ok:
        return {}

    out_map = {}
    scope_png = work / "_scope_mask.png"
    atmo_vf = {
        "sunbeams": ",eq=brightness=0.03:contrast=1.05,colorbalance=rs=0.06:gs=0.03:bs=-0.04",
        "dust": ",colorbalance=rs=0.05:gs=0.03:bs=-0.03",
        "sparks": ",eq=saturation=1.15:contrast=1.06,colorbalance=rs=0.07:gs=0.02:bs=-0.02",
        "rain": ",colorbalance=bs=0.08:rs=-0.04,noise=alls=7:allf=t",
        "mist": ",eq=brightness=0.02:contrast=0.95,colorbalance=gs=0.04:bs=0.06",
    }
    for sc, dur in zip(scenes_spec, [durations[x["idx"]] for x in scenes_spec]):
        idx = sc["idx"]
        fdir = Path(sc["out_dir"])
        out_mp4 = work / f"b3d_scene_{idx}.mp4"
        ov_type, ov_note, sc_atmo = scene_overlays.get(idx, ("", "", "clear"))
        afx = atmo_vf.get(sc_atmo, "")
        bg_mp4 = None
        if use_2d_bg:
            try:
                bg_mp4 = work / f"bg2d_{idx}.mp4"
                animations.render_env_bg(sc["env"], sc["mood"], sc["shots"], dur, bg_mp4, W, H, fps, render_fps=RENDER_FPS)
            except Exception as e:  # noqa: BLE001
                print(f"[blender:2dbg] scene {idx} background failed ({str(e)[:120]})")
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
        elif ov_type == "scope":
            if not scope_png.exists():
                _draw_scope_png(W, H, scope_png)
            cmd = [
                "ffmpeg", "-y", "-loglevel", "error",
                "-framerate", str(RENDER_FPS), "-i", str(fdir / "f_%04d.png"),
                "-loop", "1", "-framerate", str(fps), "-i", str(scope_png),
                "-filter_complex", f"[0:v]scale={W}:{H}:flags=lanczos,fps={fps}[v];[v][1:v]overlay=0:0:shortest=1:format=auto,format=yuv420p[o]",
                "-map", "[o]", "-t", f"{dur:.3f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                "-r", str(fps), str(out_mp4),
            ]
        elif ov_type == "mist":
            cmd = [
                "ffmpeg", "-y", "-loglevel", "error",
                "-framerate", str(RENDER_FPS), "-i", str(fdir / "f_%04d.png"),
                "-vf", f"scale={W}:{H}:flags=lanczos,fps={fps},colorbalance=gm=0.14:gs=0.10,format=yuv420p",
                "-t", f"{dur:.3f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                "-r", str(fps), str(out_mp4),
            ]
        else:
            cmd = [
                "ffmpeg", "-y", "-loglevel", "error",
                "-framerate", str(RENDER_FPS), "-i", str(fdir / "f_%04d.png"),
                "-vf", f"scale={W}:{H}:flags=lanczos,fps={fps}{afx},format=yuv420p",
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

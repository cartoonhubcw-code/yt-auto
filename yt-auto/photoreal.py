"""Photoreal mode: AI keyframes + depth-based cinematic camera (runs on the free CPU runner).

Why this design
  * Real photorealism can't be rendered by Blender on a free 2-core CPU in 90 minutes, but a photoreal
    IMAGE per narration beat can be generated for free, and a CPU can animate it with a real 3D-style
    camera (parallax, rack focus, haze, dust, grain, grade) at ~0.1 s per frame.
  * The keyframe is written FROM each scene's narration, so what is on screen always matches what is said.
  * All scenes share one "style bible" and the first keyframe is passed as a reference, so the look and
    the characters stay consistent across the video.

Flow:  prompts (1 LLM call) -> keyframes (Gemini image, then Pollinations) -> depth (Depth-Anything-V2-Small,
       heuristic fallback) -> multi-shot camera render -> mp4 per scene.

Strict mode (default): the video NEVER falls back to the cartoon Blender/2D look. Failed scenes are retried with other
providers/prompts; a scene that still fails re-frames the nearest photoreal keyframe; if realism is impossible the run
stops with an error (so you get an alert) instead of uploading a lower-quality video. PHOTOREAL_STRICT=0 allows the
old fallback; PHOTOREAL=0 switches the mode off.

Env knobs: PHOTOREAL (1/0), PHOTOREAL_MAX_IMAGES, PHOTOREAL_MIN_COVERAGE, PHOTOREAL_GEMINI_MODEL,
           PHOTOREAL_TEST_IMAGE (use this local image instead of any provider - for offline tests).
"""
import hashlib
import io
import json
import math
import os
import random
import subprocess
import time
import urllib.parse
from pathlib import Path

import numpy as np
import requests
from PIL import Image

import av_sync
import config
import keys
import llm

try:
    import cv2
except Exception:  # noqa: BLE001
    cv2 = None

GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"
MOVES = ("push_in", "pull_out", "pan_left", "pan_right", "crane_up", "orbit_left", "orbit_right", "push_close")
MOOD_GAIN = {          # (B, G, R) gains - subtle colour temperature per mood
    "daylight": (1.00, 1.00, 1.00),
    "dawn": (1.02, 0.99, 0.97),
    "sunset": (0.90, 0.98, 1.08),
    "night": (1.10, 1.00, 0.90),
}
STYLE_FALLBACK = ("photorealistic cinematic still, shot on a full-frame camera, 35mm lens, natural light, "
                  "shallow depth of field, rich detail, realistic textures, soft film grade")
NEG = ("no text, no captions, no watermark, no logo, no UI, no frame, no collage, no split screen, "
       "not a cartoon, not an illustration, not 3D render")


def _strict() -> bool:
    """Strict = never fall back to the cartoon 2D/3D look; retry hard, and stop (no upload) if realism is impossible."""
    if os.getenv("PHOTOREAL_STRICT", "").strip().lower() in ("0", "false", "no", "off"):
        return False
    return bool(getattr(config, "PHOTOREAL_STRICT", True))


def enabled() -> bool:
    if os.getenv("PHOTOREAL", "").strip().lower() in ("0", "false", "no", "off"):
        return False
    return bool(getattr(config, "PHOTOREAL", True)) and cv2 is not None


# ------------------------------------------------------------------ 1. prompts
def _plan(script: dict, n: int, portrait: bool) -> dict:
    scenes = script.get("scenes") or []
    lines = []
    for i, s in enumerate(scenes):
        st = s.get("story_3d") or {}
        lines.append(f'{i}. narration="{str(s.get("narration", ""))[:240]}" '
                     f'hint="{s.get("visual_keyword", "")}" env={st.get("env", "")} mood={st.get("mood", "")}')
    cast = ", ".join(f'{k}: {(v or {}).get("name", k)}' for k, v in (script.get("cast") or {}).items())
    prompt = f"""You are the cinematographer and art director of a photoreal short film.
Title: {script.get("title", "")}
Cast (keep each person's look identical in every scene): {cast or "none / documentary subjects"}
Scenes (narration in order):
""" + "\n".join(lines) + f"""

Return ONLY JSON:
{{"music_mood": "...", "style": "ONE shared look for the whole film: era, location palette, lens, light, colour grade, film stock (max 45 words)",
 "characters": "if people appear: a fixed visual description of each (age, build, face, clothes, colours) - else empty string",
 "scenes": [{{"i": 0, "prompt": "the SINGLE most expressive photoreal frame that SHOWS what this narration says: subject, action, setting, camera angle, lighting. Concrete, visual, no abstract words. Max 60 words.",
              "move": "one of {', '.join(MOVES)}", "focus": [x, y]  (0-1 point of interest in the frame), "dust": true/false,
              "energy": 1-5 (1 = quiet/wonder, 3 = building, 5 = peak moment; the hook scene is 4),
              "ambience": "one of {', '.join(av_sync.AMBIENCE)} - the real-world background sound of THIS place",
              "sfx": [{{"word": "an EXACT word spoken in this scene's narration", "kind": "one of {', '.join(av_sync.SFX_KINDS)}"}}]}}]}}
"music_mood" (top level, add it next to "style"): one of {', '.join(av_sync.MOODS)} - the emotional colour of the whole film.
SFX rules: 0-3 per scene, only sounds the picture would REALLY make at that word (fall -> thud, door -> clunk, water -> splash,
wind -> gust); never cartoon sounds; leave "sfx" empty when nothing physical happens.
Rules: exactly {n} scenes in order; every prompt must depict THAT narration literally (not a generic mood shot);
vary angle and distance between scenes (wide, medium, close, low angle, over-shoulder, top-down);
{"vertical 9:16 framing, keep the bottom quarter of the frame calm (captions go there)" if portrait else "wide 16:9 framing"};
no text or signs in the image; real-world believable physics, materials and light."""
    try:
        d = llm.generate_json(prompt, validate=lambda x: len(x["scenes"]) >= 1 and x["style"])
        return d
    except Exception as e:  # noqa: BLE001
        print(f"[photoreal] prompt planner failed ({str(e)[:160]}), using simple prompts")
        return {}


def _rows(plan: dict) -> dict:
    return {int(r.get("i", k)): r for k, r in enumerate(plan.get("scenes") or []) if isinstance(r, dict)}


def _final_prompt(plan: dict, i: int, scene: dict, portrait: bool) -> tuple[str, dict]:
    rows = {int(r.get("i", k)): r for k, r in enumerate(plan.get("scenes") or []) if isinstance(r, dict)}
    r = rows.get(i, {})
    body = str(r.get("prompt") or f'{scene.get("narration", "")[:160]}, {scene.get("visual_keyword", "")}').strip()
    style = str(plan.get("style") or STYLE_FALLBACK)
    chars = str(plan.get("characters") or "").strip()
    frame = "vertical 9:16 composition" if portrait else "horizontal 16:9 composition"
    p = f"{body}. Look: {style}. {('People: ' + chars + '. ') if chars else ''}{frame}. {NEG}."
    return p[:1400], r


# ------------------------------------------------------------------ 2. keyframes
_GEM_MODELS = None


def _gemini_image_models() -> list[str]:
    global _GEM_MODELS
    if _GEM_MODELS is not None:
        return _GEM_MODELS
    forced = os.getenv("PHOTOREAL_GEMINI_MODEL", "").strip()
    out = [m.strip() for m in forced.split(",") if m.strip()]
    if not out and keys.have():
        try:
            r = requests.get(f"{GEMINI_BASE}/models", params={"key": keys.first(), "pageSize": 200}, timeout=25)
            for m in r.json().get("models", []):
                name = str(m.get("name", "")).split("/")[-1]
                if "image" in name and "generateContent" in (m.get("supportedGenerationMethods") or []) \
                        and "imagen" not in name:
                    out.append(name)
        except Exception as e:  # noqa: BLE001
            print(f"[photoreal] could not list Gemini image models: {str(e)[:120]}")
    _GEM_MODELS = out
    return out


def _decode_image(data: bytes):
    try:
        im = Image.open(io.BytesIO(data)).convert("RGB")
        a = np.asarray(im.resize((64, 64)))
        if im.width < 256 or im.height < 256 or float(a.std()) < 8.0:
            return None
        return im
    except Exception:  # noqa: BLE001
        return None


def _gemini_image(prompt: str, ref: Image.Image | None, portrait: bool):
    import base64
    for model in _gemini_image_models():
        for key in keys.ready_keys():
            parts = [{"text": prompt}]
            if ref is not None:
                buf = io.BytesIO()
                ref.save(buf, "JPEG", quality=88)
                parts = [{"text": "Use the attached frame ONLY as the style, colour, lens and character reference "
                                  "for continuity. Create a NEW frame:\n" + prompt},
                         {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(buf.getvalue()).decode()}}]
            gen = {"responseModalities": ["TEXT", "IMAGE"],
                   "imageConfig": {"aspectRatio": "9:16" if portrait else "16:9"}}
            for attempt in (0, 1):
                try:
                    r = requests.post(f"{GEMINI_BASE}/models/{model}:generateContent", params={"key": key},
                                      json={"contents": [{"parts": parts}], "generationConfig": gen}, timeout=150)
                except Exception as e:  # noqa: BLE001
                    print(f"[photoreal] {model}: {str(e)[:100]}")
                    break
                if r.status_code == 429:
                    keys.limited(key, daily="per day" in r.text.lower() or "daily" in r.text.lower(), why="(image)")
                    break
                if r.status_code == 400 and attempt == 0 and "imageConfig" in gen:
                    gen = {"responseModalities": ["TEXT", "IMAGE"]}      # older model: no aspect option
                    continue
                if r.status_code != 200:
                    print(f"[photoreal] {model}: HTTP {r.status_code} {r.text[:120]}")
                    break
                try:
                    for c in r.json().get("candidates", []):
                        for p in (c.get("content") or {}).get("parts", []):
                            d = p.get("inlineData") or p.get("inline_data")
                            if d and d.get("data"):
                                im = _decode_image(base64.b64decode(d["data"]))
                                if im:
                                    return im
                except Exception as e:  # noqa: BLE001
                    print(f"[photoreal] {model}: bad response ({str(e)[:100]})")
                break
    return None


def _pollinations_image(prompt: str, portrait: bool, seed: int):
    w, h = (768, 1344) if portrait else (1344, 768)
    url = (f"https://image.pollinations.ai/prompt/{urllib.parse.quote(prompt[:900])}"
           f"?width={w}&height={h}&model=flux&nologo=true&enhance=false&seed={seed}")
    try:
        r = requests.get(url, timeout=150)
        if r.status_code == 200:
            return _decode_image(r.content)
        print(f"[photoreal] pollinations HTTP {r.status_code}")
    except Exception as e:  # noqa: BLE001
        print(f"[photoreal] pollinations: {str(e)[:100]}")
    return None


def make_keyframe(prompt: str, ref, portrait: bool, seed: int, body: str = ""):
    """Never gives up on the first failure: 4 attempts with different providers/prompts and waits for quota."""
    test = os.getenv("PHOTOREAL_TEST_IMAGE", "").strip()
    if test and Path(test).exists():
        return Image.open(test).convert("RGB")
    plain = f"{body or prompt[:300]}. Photorealistic photograph of a real place and real people, natural light. {NEG}."
    attempts = [(prompt, ref, "gemini"), (prompt, None, "pollinations"), (plain, None, "gemini"), (plain, None, "pollinations")]
    for k, (pr_, rf, prov) in enumerate(attempts):
        im = _gemini_image(pr_, rf, portrait) if prov == "gemini" else _pollinations_image(pr_, portrait, seed + k)
        if im is not None:
            return im
        w = keys.wait_needed() if prov == "gemini" else None
        time.sleep(min(60, w) if w else 4)
    return None


# ------------------------------------------------------------------ 3. depth
_DEPTH_PIPE = "unset"


def _heuristic_depth(rgb: np.ndarray) -> np.ndarray:
    """Cheap fallback: lower in frame = nearer, centre/bright/high-contrast subject = nearer."""
    h, w = rgb.shape[:2]
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32) / 255.0
    yy = np.linspace(0, 1, h, dtype=np.float32)[:, None] * np.ones((1, w), np.float32)
    xx = np.abs(np.linspace(-1, 1, w, dtype=np.float32))[None, :] * np.ones((h, 1), np.float32)
    sal = cv2.GaussianBlur(np.abs(gray - cv2.GaussianBlur(gray, (0, 0), 25)), (0, 0), 12)
    sal = sal / (sal.max() + 1e-6)
    d = 0.55 * yy + 0.25 * (1 - xx) * (0.4 + 0.6 * yy) + 0.35 * sal
    return d


def estimate_depth(img: Image.Image) -> np.ndarray:
    """Float32 depth in [0,1] at the image size; 1 = near."""
    global _DEPTH_PIPE
    rgb = np.asarray(img.convert("RGB"))
    d = None
    if _DEPTH_PIPE == "unset":
        try:
            from transformers import pipeline
            _DEPTH_PIPE = pipeline("depth-estimation", model=os.getenv("PHOTOREAL_DEPTH_MODEL", "depth-anything/Depth-Anything-V2-Small-hf"), device=-1)
            print("[photoreal] depth model: Depth-Anything-V2-Small")
        except Exception as e:  # noqa: BLE001
            print(f"[photoreal] depth model unavailable ({str(e)[:120]}), using heuristic depth")
            _DEPTH_PIPE = None
    if _DEPTH_PIPE:
        try:
            out = _DEPTH_PIPE(img.convert("RGB"))["depth"]
            d = np.asarray(out.resize(img.size, Image.BICUBIC), dtype=np.float32)
        except Exception as e:  # noqa: BLE001
            print(f"[photoreal] depth failed ({str(e)[:120]}), using heuristic depth")
    if d is None:
        d = _heuristic_depth(rgb)
    lo, hi = np.percentile(d, 2), np.percentile(d, 98)
    d = np.clip((d - lo) / max(hi - lo, 1e-6), 0, 1).astype(np.float32)
    # edge-preserving smoothing: removes jagged depth so parallax does not tear the picture
    d8 = (d * 255).astype(np.uint8)
    d8 = cv2.bilateralFilter(d8, 9, 40, 9)
    return cv2.GaussianBlur(d8.astype(np.float32) / 255.0, (0, 0), 1.6)


# ------------------------------------------------------------------ 4. camera render
def _smooth_noise(seed: int, n: int, k: int = 4):
    rng = random.Random(seed)
    ph = [rng.uniform(0, 6.283) for _ in range(k)]
    fr = [rng.uniform(0.3, 1.1) * (j + 1) for j in range(k)]
    return lambda t: sum(math.sin(t * f + p) / (j + 1) for j, (f, p) in enumerate(zip(fr, ph))) / 1.8


def _move_params(move: str, p: float, e: float):
    """-> (zoom, pan_x, pan_y, cam_x, cam_y)  pan in window-fractions, cam = virtual camera slide for parallax."""
    if move == "push_in":
        return 1.00 + 0.17 * e, 0.0, 0.0, 0.5 * (e - 0.5) * 0.4, 0.0
    if move == "push_close":
        return 1.22 + 0.16 * e, 0.0, 0.0, 0.5 * (e - 0.5) * 0.4, 0.0
    if move == "pull_out":
        return 1.20 - 0.17 * e, 0.0, 0.0, -0.5 * (e - 0.5) * 0.4, 0.0
    if move == "pan_left":
        return 1.10, 0.05 - 0.10 * e, 0.0, 1.0 - 2.0 * e, 0.0
    if move == "pan_right":
        return 1.10, -0.05 + 0.10 * e, 0.0, -1.0 + 2.0 * e, 0.0
    if move == "crane_up":
        return 1.12, 0.0, 0.05 - 0.10 * e, 0.0, 1.0 - 2.0 * e
    if move == "orbit_left":
        return 1.12 + 0.04 * e, 0.0, 0.0, 1.2 - 2.4 * e, 0.0
    if move == "orbit_right":
        return 1.12 + 0.04 * e, 0.0, 0.0, -1.2 + 2.4 * e, 0.0
    return 1.05 + 0.10 * e, 0.0, 0.0, 0.0, 0.0


class _Look:
    """Per-scene constants: warped source layers, grade LUT, grain, vignette, dust."""

    def __init__(self, img: Image.Image, depth: np.ndarray, W: int, H: int, mood: str, dust: bool, seed: int):
        self.W, self.H = W, H
        sw, sh = int(W * 1.25), int(H * 1.25)
        src = np.asarray(img.convert("RGB").resize((sw, sh), Image.LANCZOS))
        src = cv2.cvtColor(src, cv2.COLOR_RGB2BGR)
        # gentle sharpen: AI keyframes are ~768 px wide, so restore perceived micro-contrast
        blur = cv2.GaussianBlur(src, (0, 0), 1.4)
        self.src = cv2.addWeighted(src, 1.45, blur, -0.45, 0)
        self.src_soft = cv2.GaussianBlur(self.src, (0, 0), 5.0)         # out-of-focus layer for depth of field
        self.depth = cv2.resize(depth, (sw, sh), interpolation=cv2.INTER_CUBIC)
        self.sw, self.sh = sw, sh
        gx = (np.arange(W, dtype=np.float32) / (W - 1) - 0.5)[None, :] * np.ones((H, 1), np.float32)
        gy = (np.arange(H, dtype=np.float32) / (H - 1) - 0.5)[:, None] * np.ones((1, W), np.float32)
        self.gx, self.gy = gx, gy
        rng = np.random.default_rng(seed)
        self.grain = [(rng.standard_normal((H // 2, W // 2)).astype(np.float32) * 0.020) for _ in range(5)]
        r = np.sqrt(gx ** 2 * (W / H) ** 2 + gy ** 2)
        self.vig = (1.0 - 0.55 * np.clip((r - 0.30) / 0.55, 0, 1) ** 2)[:, :, None].astype(np.float32)
        x = np.arange(256, dtype=np.float32) / 255.0
        curve = np.clip(x + 0.12 * np.sin((x - 0.5) * math.pi) * 0.5 + (x - 0.5) * 0.06, 0, 1)   # soft S-curve
        gain = MOOD_GAIN.get(mood, MOOD_GAIN["daylight"])
        self.lut = np.stack([np.clip(curve * g, 0, 1) * 255 for g in gain], axis=1).astype(np.uint8)[None, :, :]
        self.haze = {"night": (70, 52, 40), "sunset": (120, 150, 190), "dawn": (160, 150, 150)}.get(mood, (190, 175, 160))
        self.dust = []
        if dust:
            rr = random.Random(seed)
            for _ in range(34):
                self.dust.append((rr.random(), rr.random(), rr.uniform(0.15, 0.85), rr.uniform(0.6, 2.2), rr.uniform(0, 6.28)))

    def frame(self, move: str, p: float, t: float, focus: tuple[float, float], shake, rack: tuple[float, float],
              crop_focus: tuple[float, float], strength: float = 1.0):
        W, H = self.W, self.H
        e = p * p * (3 - 2 * p)                                          # ease in-out
        z, px, py, cx, cy = _move_params(move, p, e)
        M = 1.0 / 1.25
        sx, sy = shake(t) * 0.0016, shake(t + 7.3) * 0.0012               # handheld breathing
        # window centre: biased towards the point of interest while zoomed in, clamped inside the image
        half = 0.5 * M / z
        ccx = 0.5 + (crop_focus[0] - 0.5) * (1 - 1.0 / z) + px * M + sx
        ccy = 0.5 + (crop_focus[1] - 0.5) * (1 - 1.0 / z) + py * M + sy
        ccx, ccy = min(max(ccx, half), 1 - half), min(max(ccy, half), 1 - half)
        u = ccx + self.gx * (M / z)
        v = ccy + self.gy * (M / z)
        mapx0 = (u * (self.sw - 1)).astype(np.float32)
        mapy0 = (v * (self.sh - 1)).astype(np.float32)
        d = cv2.remap(self.depth, mapx0, mapy0, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        f = rack[0] + (rack[1] - rack[0]) * p                            # rack focus: focus depth travels
        amp = 0.020 * strength                                           # parallax strength (fraction of image)
        mapx = mapx0 + (cx * (d - f) * amp * (self.sw - 1)).astype(np.float32)
        mapy = mapy0 + (cy * (d - f) * amp * (self.sh - 1)).astype(np.float32)
        sharp = cv2.remap(self.src, mapx, mapy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        soft = cv2.remap(self.src_soft, mapx, mapy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        w = np.clip((np.abs(d - f) - 0.20) / 0.35, 0, 1)[:, :, None] * 0.85           # depth of field
        img = sharp.astype(np.float32) * (1 - w) + soft.astype(np.float32) * w
        # atmospheric perspective: far things get a little hazy / lower contrast
        hz = (np.clip(1.0 - d, 0, 1) ** 1.6 * 0.16)[:, :, None]
        img = img * (1 - hz) + np.array(self.haze, np.float32)[None, None, :] * hz
        # drifting dust motes, parallaxed by their own depth
        if self.dust:
            layer = np.zeros((H // 2, W // 2), np.float32)
            for (x0, y0, dd, rad, ph) in self.dust:
                x = (x0 + 0.015 * math.sin(t * 0.6 + ph) - (cx * (dd - f) * 0.05) + t * 0.004 * dd) % 1.0
                y = (y0 - t * 0.012 * (0.4 + dd) + 0.01 * math.sin(t * 0.9 + ph)) % 1.0
                a = 0.5 + 0.5 * math.sin(t * 1.3 + ph)
                cv2.circle(layer, (int(x * (W // 2 - 1)), int(y * (H // 2 - 1))), max(1, int(rad * 1.6)), float(a * (0.35 + 0.6 * dd)), -1, cv2.LINE_AA)
            layer = cv2.GaussianBlur(layer, (0, 0), 2.2)
            layer = cv2.resize(layer, (W, H), interpolation=cv2.INTER_LINEAR)
            img += layer[:, :, None] * 70.0
        img = np.clip(img, 0, 255).astype(np.uint8)
        img = cv2.LUT(img, self.lut)
        g = cv2.resize(self.grain[int(t * 24) % len(self.grain)], (W, H), interpolation=cv2.INTER_LINEAR)
        out = img.astype(np.float32) * self.vig * (1.0 + g[:, :, None] * 1.0)
        return np.clip(out, 0, 255).astype(np.uint8)


def _shot_bounds(dur: float, shot_len: float, seed: int) -> list[float]:
    n = max(1, int(round(dur / shot_len)))
    if dur < shot_len * 1.5:
        n = 1
    rng = random.Random(seed)
    w = [1 + rng.uniform(-0.15, 0.15) for _ in range(n)]
    tot, acc, out = sum(w), 0.0, [0.0]
    for x in w:
        acc += dur * x / tot
        out.append(acc)
    out[-1] = dur
    return out


def render_clip(img: Image.Image, depth: np.ndarray, dur: float, out_path, W: int, H: int, fps: int,
                move: str = "push_in", focus=(0.5, 0.5), mood: str = "daylight", dust: bool = True,
                seed: int = 1, shot_len: float = 3.2, beat: float = 0.0):
    """Renders `dur` seconds of cinematic camera work over one keyframe. Returns the cut times inside the clip."""
    look = _Look(img, depth, W, H, mood, dust, seed)
    shake = _smooth_noise(seed, 4)
    bounds = _shot_bounds(dur, shot_len, seed)
    if beat > 0:                                   # shot cuts land exactly on a music beat
        bounds = av_sync.snap_bounds(bounds, beat)
    nshots = len(bounds) - 1
    rng = random.Random(seed)
    chain = {"push_in": ["pull_out", "pan_left", "push_close"], "pull_out": ["push_in", "pan_right", "orbit_left"],
             "pan_left": ["push_close", "pan_right", "push_in"], "pan_right": ["push_close", "pan_left", "pull_out"],
             "crane_up": ["push_in", "orbit_right", "push_close"], "orbit_left": ["push_close", "orbit_right", "pull_out"],
             "orbit_right": ["push_close", "orbit_left", "push_in"], "push_close": ["pull_out", "pan_left", "orbit_right"]}
    plan = []
    for k in range(nshots):
        mv = move if k == 0 else chain.get(move, MOVES)[(k - 1) % 3]
        # later shots re-frame on a different part of the picture (wide -> detail -> reveal)
        fx = focus[0] if k == 0 else min(0.85, max(0.15, focus[0] + rng.uniform(-0.22, 0.22)))
        fy = focus[1] if k == 0 else min(0.85, max(0.15, focus[1] + rng.uniform(-0.18, 0.18)))
        near, far = 0.78, 0.30
        plan.append((mv, (fx, fy), (far, near) if k % 2 == 0 else (near, far)))
    total = max(2, int(round(dur * fps)))
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}",
           "-r", str(fps), "-i", "-", "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
           "-pix_fmt", "yuv420p", "-r", str(fps), str(out_path)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        for fi in range(total):
            t = fi / fps
            k = min(nshots - 1, max(0, int(np.searchsorted(bounds, t, side="right") - 1)))
            a, b = bounds[k], bounds[k + 1]
            p = min(1.0, max(0.0, (t - a) / max(b - a, 1e-6)))
            mv, fc, rk = plan[k]
            proc.stdin.write(look.frame(mv, p, t, fc, shake, rk, fc).tobytes())
        proc.stdin.close()
        if proc.wait() != 0:
            raise RuntimeError("ffmpeg failed while encoding the photoreal clip")
    except BrokenPipeError as e:
        raise RuntimeError("ffmpeg closed the pipe") from e
    return [(bounds[k], "hit") for k in range(1, nshots)]


# ------------------------------------------------------------------ 5. whole video
def render_all(script: dict, durations: list[float], work: Path, fmt: dict, fps: int) -> dict:
    """{scene_idx: (mp4_path, cut_times)} for EVERY scene, or {} when photoreal can't cover the video."""
    if not enabled():
        return {}
    scenes = script.get("scenes") or []
    n = len(scenes)
    W, H = int(fmt["width"]), int(fmt["height"])
    portrait = H > W
    max_img = int(os.getenv("PHOTOREAL_MAX_IMAGES", getattr(config, "PHOTOREAL_MAX_IMAGES", 14)))
    min_cov = float(os.getenv("PHOTOREAL_MIN_COVERAGE", getattr(config, "PHOTOREAL_MIN_COVERAGE", 0.7)))
    has_provider = bool(os.getenv("PHOTOREAL_TEST_IMAGE")) or keys.have() or os.getenv("PHOTOREAL_POLLINATIONS", "1") != "0"
    strict = _strict()
    if n == 0:
        return {}
    if not has_provider:
        if strict:
            raise RuntimeError("photoreal (strict): no image provider available - add a Gemini key or allow image.pollinations.ai")
        return {}
    wdir = Path(work) / "photoreal"
    wdir.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    plan = _plan(script, n, portrait)
    rows = _rows(plan)
    # ---- one shared audio/video timeline: every scene = whole number of beats, scene starts are downbeats
    mood = str(plan.get("music_mood") or script.get("music_style") or "calm_wonder")
    mood = mood if mood in av_sync.MOODS else "calm_wonder"
    amood_seed = int(hashlib.md5(str(script.get("title", "")).encode()).hexdigest()[:6], 16)
    bpm = av_sync.pick_bpm(mood, amood_seed)
    grid = av_sync.build_grid([float(d) for d in durations], bpm)
    script["_av"] = {"mood": mood, "bpm": bpm, "grid": grid, "rows": rows}
    for i, sc in enumerate(scenes):
        sc["_pr"] = rows.get(i, {})
    print(f"[photoreal] music: {mood}, {bpm} bpm; scene beats {[g['n'] for g in grid]}")
    frames, ref = {}, None
    for i, s in enumerate(scenes):
        if len(frames) >= max_img:
            break
        prompt, row = _final_prompt(plan, i, s, portrait)
        seed = int(hashlib.md5(f'{script.get("title", "")}{i}'.encode()).hexdigest()[:6], 16)
        im = make_keyframe(prompt, ref, portrait, seed, body=str(row.get("prompt") or s.get("narration", "")[:200]))
        if im is None:
            print(f"[photoreal] scene {i}: no keyframe")
            continue
        im.save(wdir / f"key{i}.jpg", quality=92)
        frames[i] = (im, row)
        ref = ref or im
        print(f"[photoreal] scene {i}: keyframe ok ({im.width}x{im.height})")
    if strict and len(frames) < n:
        # second chance for the scenes that failed: wait out per-minute limits, then try again
        w = keys.wait_needed()
        time.sleep(min(90, w) if w else 10)
        ref = next(iter(frames.values()))[0] if frames else None
        for i, s in enumerate(scenes):
            if i in frames:
                continue
            prompt, row = _final_prompt(plan, i, s, portrait)
            seed = int(hashlib.md5(f'{script.get("title", "")}{i}retry'.encode()).hexdigest()[:6], 16)
            im = make_keyframe(prompt, ref, portrait, seed, body=str(row.get("prompt") or s.get("narration", "")[:200]))
            if im is not None:
                im.save(wdir / f"key{i}.jpg", quality=92)
                frames[i] = (im, row)
                print(f"[photoreal] scene {i}: keyframe ok on retry")
    cov = len(frames) / n
    if strict:
        if cov < 0.5:
            raise RuntimeError(f"photoreal (strict): only {len(frames)}/{n} photoreal keyframes could be made; "
                               "not uploading a lower-quality video. Retry later or add more Gemini keys.")
    elif cov < min_cov:
        print(f"[photoreal] only {len(frames)}/{n} keyframes (< {min_cov:.0%}); keeping the Blender/2D look for this video")
        return {}

    result = {}
    last = None
    for i, s in enumerate(scenes):
        row = {}
        if i in frames:
            im, row = frames[i]
            last = im
            reuse = False
        elif last is not None:       # gap: re-frame the previous keyframe instead of mixing in a different art style
            im, reuse = last, True
        else:
            im, reuse = next(iter(frames.values()))[0], True
        try:
            depth = estimate_depth(im)
            st = s.get("story_3d") or {}
            mv = str(row.get("move") or MOVES[i % len(MOVES)])
            if reuse or mv not in MOVES:
                mv = MOVES[(i * 3 + 1) % len(MOVES)]
            fc = row.get("focus") if isinstance(row.get("focus"), (list, tuple)) and len(row.get("focus")) == 2 else (0.5, 0.5)
            fc = (float(fc[0]), float(fc[1]))
            out = Path(work) / f"photo{i}.mp4"
            cuts = render_clip(im, depth, float(durations[i]), out, W, H, fps, move=mv, focus=fc,
                               mood=str(st.get("mood") or "daylight"), dust=bool(row.get("dust", True)),
                               seed=1000 + i, shot_len=float(fmt.get("shot_len") or 3.2),
                               beat=float(grid[i]["beat"]) * 2.0)
            result[i] = (out, cuts)
        except Exception as e:  # noqa: BLE001
            if strict:
                raise RuntimeError(f"photoreal (strict): scene {i} render failed: {str(e)[:200]}") from e
            print(f"[photoreal] scene {i} render failed ({str(e)[:200]}); falling back for the whole video")
            return {}
    print(f"[photoreal] {n} scenes rendered in {time.time() - t0:.0f}s")
    return result

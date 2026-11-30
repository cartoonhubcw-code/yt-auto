"""Learn an editing / animation STYLE from reference reels and shorts.

It measures numbers only (cut rhythm, motion, colour, brightness, caption highlight, loudness) and
stores them in style_profile.json. No frames or audio from the reference videos are kept or reused,
so nothing is copied: the numbers just steer how OUR OWN generated scenes are paced and coloured.

Free: needs only FFmpeg + numpy.

Usage:
    python style_analyzer.py my_ref1.mp4 my_ref2.mp4        # adds/updates style_profile.json
    python style_analyzer.py clip.mp4 --name hype --show     # name the profile, print the numbers
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

import numpy as np

PROFILE = Path(__file__).with_name("style_profile.json")


def _run(cmd):
    r = subprocess.run(cmd, capture_output=True)
    return r.returncode, r.stdout, r.stderr.decode("utf-8", "replace")


def probe(path):
    rc, out, err = _run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                         "stream=width,height,r_frame_rate:format=duration", "-of", "json", str(path)])
    if rc:
        raise RuntimeError(f"ffprobe failed: {err[-300:]}")
    j = json.loads(out)
    s = j["streams"][0]
    n, d = (s["r_frame_rate"].split("/") + ["1"])[:2]
    return dict(width=int(s["width"]), height=int(s["height"]), fps=float(n) / float(d or 1),
                duration=float(j["format"]["duration"]))


def scene_scores(path, fps=15):
    """Per-frame scene-change score (0..1) from FFmpeg, sampled at `fps`."""
    rc, out, err = _run(["ffmpeg", "-v", "info", "-i", str(path), "-vf",
                         f"fps={fps},scale=160:-1,select='gte(scene,0)',metadata=print:file=-:key=lavfi.scene_score",
                         "-an", "-f", "null", "-"])
    text = out.decode("utf-8", "replace")
    times = [float(m) for m in re.findall(r"pts_time:([0-9.]+)", text)]
    vals = [float(m) for m in re.findall(r"lavfi.scene_score=([0-9.]+)", text)]
    n = min(len(times), len(vals))
    return np.array(times[:n]), np.array(vals[:n])


def find_cuts(times, vals, min_gap=0.6, fps=15, floor=0.045, prominence=1.8):
    """Hard cuts AND soft dissolves, found as local PEAKS of the scene-change score.
    - a dissolve is spread over several frames, so the score is summed over a ~0.27 s window;
    - a peak must beat the clip's noise floor AND be clearly above its own surroundings (so busy, fast
      animation does not count as a cut and two cuts close together are not merged)."""
    n = len(vals)
    if n < 10:
        return []
    k = max(2, int(round(fps * 0.27)))
    win = np.convolve(vals, np.ones(k), mode="same")
    base = float(np.median(win))
    spread = float(np.median(np.abs(win - base))) * 1.4826 + 1e-6
    thr = max(floor, base + 5 * spread)
    half = int(fps * 0.4)
    ctx = int(fps * 1.2)
    cand = []
    for i in range(n):
        lo, hi = max(0, i - half), min(n, i + half + 1)
        if win[i] < thr or win[i] < win[lo:hi].max():
            continue
        around = np.concatenate([win[max(0, i - ctx):max(0, i - half)], win[min(n, i + half + 1):min(n, i + ctx)]])
        local = float(np.median(around)) if len(around) else base
        if win[i] >= prominence * local + 0.5 * thr:
            cand.append((float(times[i]), float(win[i])))
    cuts = []
    for t, v in sorted(cand, key=lambda x: -x[1]):             # strongest first, keep min_gap apart
        if all(abs(t - c) >= min_gap for c in cuts):
            cuts.append(t)
    return sorted(cuts)


def sample_frames(path, info, fps=8, width=72):
    h = max(2, int(round(width * info["height"] / info["width"] / 2)) * 2)
    rc, out, err = _run(["ffmpeg", "-v", "error", "-i", str(path), "-vf", f"fps={fps},scale={width}:{h}",
                         "-pix_fmt", "rgb24", "-f", "rawvideo", "-"])
    if rc or not out:
        raise RuntimeError("frame sampling failed: " + err[-300:])
    n = len(out) // (width * h * 3)
    return np.frombuffer(out[: n * width * h * 3], np.uint8).reshape(n, h, width, 3), fps


def kmeans_palette(frames, k=5, seed=0):
    rng = np.random.default_rng(seed)
    px = frames.reshape(-1, 3)
    px = px[rng.choice(len(px), size=min(20000, len(px)), replace=False)].astype(np.float32)
    cent = px[rng.choice(len(px), k, replace=False)]
    for _ in range(14):
        lab = np.argmin(((px[:, None, :] - cent[None]) ** 2).sum(-1), axis=1)
        for j in range(k):
            m = px[lab == j]
            if len(m):
                cent[j] = m.mean(0)
    share = np.bincount(lab, minlength=k) / len(lab)
    order = np.argsort(-share)
    return [dict(rgb=[int(v) for v in cent[j]], share=round(float(share[j]), 3)) for j in order]


def colour_stats(frames):
    f = frames.astype(np.float32) / 255.0
    mx, mn = f.max(-1), f.min(-1)
    sat = np.where(mx > 0, (mx - mn) / np.maximum(mx, 1e-6), 0)
    lum = 0.299 * f[..., 0] + 0.587 * f[..., 1] + 0.114 * f[..., 2]
    return dict(brightness=round(float(lum.mean()), 3), saturation=round(float(sat.mean()), 3),
                contrast=round(float(lum.std()), 3),
                dark_share=round(float((lum < 0.2).mean()), 3))


def motion_stats(frames, fps):
    """How much the picture moves between frames (camera moves, animation) - ignores hard cuts."""
    d = np.abs(np.diff(frames.astype(np.int16), axis=0)).mean(axis=(1, 2, 3)) / 255.0
    if len(d) == 0:
        return dict(energy=0.0, burstiness=0.0)
    keep = d < np.percentile(d, 95)           # drop cut frames
    e = float(d[keep].mean()) if keep.any() else float(d.mean())
    return dict(energy=round(e * fps, 4), burstiness=round(float(d[keep].std() / (d[keep].mean() + 1e-6)), 3))


def caption_stats(frames):
    """Detects the yellow word-highlight box of 'karaoke' captions and where it sits.
    A caption box is a WIDE solid yellow run on a row (a particle or glow is a small blob and is ignored)."""
    f = frames.astype(np.int16)
    r, g, b = f[..., 0], f[..., 1], f[..., 2]
    yellow = (r > 200) & (g > 170) & (b < 110) & (r - b > 110)           # (frames, h, w)
    w = yellow.shape[2]
    cnt = yellow.sum(axis=2)
    first = np.argmax(yellow, axis=2)
    last = w - 1 - np.argmax(yellow[..., ::-1], axis=2)
    solid = (cnt >= 0.05 * w) & ((last - first + 1) - cnt <= 0.15 * cnt)   # one continuous run, >= 5% of the width
    rows_per_frame = solid.sum(axis=1)
    present = rows_per_frame >= 2
    share = float(present.mean())
    out = dict(yellow_highlight=bool(share > 0.10), yellow_frame_share=round(share, 3))
    if out["yellow_highlight"]:
        ys = np.where(solid[present])[1]
        out["caption_y"] = round(float(np.median(ys)) / frames.shape[1], 3)
    return out


def loudness(path):
    rc, out, err = _run(["ffmpeg", "-nostats", "-i", str(path), "-vn", "-af", "ebur128", "-f", "null", "-"])
    m = re.findall(r"\bI:\s+(-?[0-9.]+) LUFS", err)
    return round(float(m[-1]), 1) if m else None


def analyse(path):
    path = Path(path)
    info = probe(path)
    times, vals = scene_scores(path)
    cuts = find_cuts(times, vals)
    dur = info["duration"]
    edges = [0.0] + cuts + [dur]
    shots = np.diff(edges)
    hook_win = min(20.0, dur)                                   # the opening is usually cut faster than the rest
    hook = [min(b, hook_win) - a for a, b in zip(edges[:-1], edges[1:]) if a < hook_win - 0.3]
    frames, fps = sample_frames(path, info)
    res = dict(
        format="vertical" if info["height"] > info["width"] else "horizontal",
        duration=round(dur, 1),
        cuts=len(cuts),
        cuts_per_min=round(len(cuts) / dur * 60, 1),
        shot_len_mean=round(float(shots.mean()), 2),
        shot_len_median=round(float(np.median(shots)), 2),
        shot_len_min=round(float(shots.min()), 2),
        hook_shot_len_median=round(float(np.median(hook)), 2) if hook else round(float(np.median(shots)), 2),
        colour=colour_stats(frames),
        palette=kmeans_palette(frames),
        motion=motion_stats(frames, fps),
        caption=caption_stats(sample_frames(path, info, fps=4, width=180)[0]),
        loudness_lufs=loudness(path),
    )
    return res


def derive(profile):
    """Turns measurements into the knobs the video builder understands."""
    c, m, cap = profile["colour"], profile["motion"], profile["caption"]
    shot = min(max(profile["shot_len_median"], 1.4), 5.0)
    return dict(
        shot_len=round(shot, 2),                               # measured seconds per detected cut
        hook_shot_len=round(min(max(profile["hook_shot_len_median"], 1.4), 5.0), 2),
        zoom=round(0.05 + min(0.08, m["energy"] * 0.3), 3),    # punch-in strength of the jump cuts
        transition=0.18 if shot < 2.6 else 0.3,
        studio=bool(c["brightness"] < 0.35 or c["dark_share"] > 0.4),
        caption_highlight=bool(cap["yellow_highlight"]),
        caption_y=cap.get("caption_y"),
        music_volume=0.5 if (profile.get("loudness_lufs") or -16) > -14 else 0.4,
    )


def load():
    try:
        return json.loads(PROFILE.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {"profiles": {}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("videos", nargs="+")
    ap.add_argument("--name", help="profile name (only with one video)")
    ap.add_argument("--show", action="store_true")
    a = ap.parse_args()
    data = load()
    for i, v in enumerate(a.videos):
        name = a.name if (a.name and len(a.videos) == 1) else Path(v).stem.lower().replace(" ", "_")[:24]
        print(f"analysing {name} ...", flush=True)
        p = analyse(v)
        p["style"] = derive(p)
        data["profiles"][name] = p
        if a.show:
            print(json.dumps(p, indent=1))
    PROFILE.write_text(json.dumps(data, indent=1), encoding="utf-8")
    print(f"saved {PROFILE.name} with profiles: {', '.join(data['profiles'])}")


if __name__ == "__main__":
    sys.exit(main())

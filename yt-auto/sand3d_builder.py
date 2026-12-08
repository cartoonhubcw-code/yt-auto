"""Sandflow sand3d + Gemini 3D World Generator (.glb sets with organic moss, grass, terrain, water, & landmarks).

Uses Apache-2.0 Sandflow-ai/sand3d (`import sand3d as s3d`) inside headless Blender to generate rich,
domain-specific 3D environmental sets exported cleanly to .glb. Zero bpy coordinate fragility:
LLM scripts use named parts & frames, guarded against camera blocking, with instant deterministic fallback.
"""
import io
import os
import shutil
import subprocess
import urllib.request
import zipfile
from pathlib import Path

import config
import llm

CACHE_DIR = Path(__file__).parent / ".cache" / "sand3d_src"
SAND3D_ZIP = "https://github.com/Sandflow-ai/sand3d/archive/refs/heads/main.zip"


def ensure_sand3d_src() -> Path | None:
    """Return directory containing the `sand3d` package, bootstrapping from GitHub once if needed."""
    local_pkg = CACHE_DIR / "sand3d-main" / "src"
    if (local_pkg / "sand3d" / "__init__.py").exists():
        return local_pkg
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        req = urllib.request.Request(SAND3D_ZIP, headers={"User-Agent": "yt-auto-3d-pipeline/1.0"})
        with urllib.request.urlopen(req, timeout=25) as resp:
            zbytes = resp.read()
        with zipfile.ZipFile(io.BytesIO(zbytes)) as zf:
            zf.extractall(CACHE_DIR)
        if (local_pkg / "sand3d" / "__init__.py").exists():
            print("[sand3d] cached Sandflow-ai/sand3d package cleanly")
            return local_pkg
    except Exception as e:  # noqa: BLE001
        print(f"[sand3d] source bootstrap skipped ({str(e)[:90]})")
    return None


def _find_blender() -> str | None:
    b = shutil.which(config.BLENDER_BIN)
    if b:
        return b
    for cand in (
        r"C:\Program Files\Blender Foundation\Blender 5.1\blender.exe",
        r"C:\Program Files\Blender Foundation\Blender 4.5\blender.exe",
    ):
        if Path(cand).exists():
            return cand
    return None


def _builtin_sand3d_code(style_k: str, domain: str, main_t: str, sub_t: str, sign_text: str) -> str:
    """Rich deterministic sand3d world-builder (displaced terrain, moss, 3D grass tufts, weathered architecture)."""
    if style_k == "pixel_voxel":
        return """
import sand3d as s3d, numpy as np
s3d.units("m")
g = s3d.box("ground", 22, 30, 0.5)
g = s3d.displace(g, 0.35, 1.0, faces="top", direction="+Z", step=0.75,
                 noise=lambda x, y, z: np.where(np.hypot(x, y) < 3.5, 0.0, np.floor(np.maximum(0.0, y - 5.0)/3.5 + s3d.noise(x/3.2, y/3.2, 0, seed=3)*1.8)/3.0))
g = s3d.material(g, "grass", roughness=0.92, color=lambda x, y, z, n:
                 np.where((z < -0.12)[:, None], [0.36, 0.25, 0.16], [0.28, 0.52, 0.18]))
g = s3d.at(g, x=0, y=8, z=-0.48)
sites = s3d.Frames(f for f in s3d.scatter(1600, g, seed=5) if f.normal.z > 0.85 and np.hypot(f.origin.x, f.origin.y) > 1.8 and -4.0 < f.origin.y < 18.0)[:420]
grass = s3d.material(s3d.tufts("grass_tufts", sites, height=0.28, width=0.055, blades=3, lean=8, seed=6), "grass", color="#3a6822")
parts = [g, grass]
for idx, (tx, ty) in enumerate(((-5.2, 7.0), (5.4, 8.2), (-6.0, 14.5), (6.2, 15.2))):
    tr = s3d.at(s3d.material(s3d.box(f"tr_{idx}", 0.75, 0.75, 3.0), "oak", color="#6d4829"), x=tx, y=ty, z=0)
    c1 = s3d.at(s3d.material(s3d.box(f"lf1_{idx}", 2.8, 2.8, 1.0), "leaf", color="#2d6e22"), x=tx, y=ty, z=2.6)
    c2 = s3d.at(s3d.material(s3d.box(f"lf2_{idx}", 1.9, 1.9, 0.9), "leaf", color="#3a842c"), x=tx, y=ty, z=3.5)
    parts.extend([tr, c1, c2])
out_grp = s3d.group("sand3d_world", *parts)
"""
    if style_k == "stud_plastic":
        return """
import sand3d as s3d, numpy as np
s3d.units("m")
g = s3d.at(s3d.material(s3d.box("road", 18, 24, 0.4), "concrete", roughness=0.55, color="#3a3f4a"), x=0, y=6, z=-0.38)
vault = s3d.material(s3d.box("vault", 6.4, 2.6, 4.4), "concrete", roughness=0.45, color="#5c6678")
vault = s3d.at(s3d.displace(vault, 0.03, 0.35, seed=4), x=0, y=9.5, z=0)
door = s3d.at(s3d.material(s3d.cylinder("vdoor", 1.5, 0.35), "steel", roughness=0.25, color="#232933"), x=0, y=8.1, z=1.8, rx=90)
rim = s3d.at(s3d.material(s3d.torus("vrim", 1.45, 0.14), "brass", roughness=0.28), x=0, y=8.0, z=1.8, rx=90)
pL = s3d.at(s3d.material(s3d.box("obbyL", 2.0, 2.0, 0.6), "plastic", color="#2cb8e8"), x=-4.0, y=5.8, z=0.8)
pR = s3d.at(s3d.material(s3d.box("obbyR", 2.0, 2.0, 0.6), "plastic", color="#f59b22"), x=4.0, y=6.5, z=1.5)
out_grp = s3d.group("sand3d_world", g, vault, door, rim, pL, pR)
"""
    if style_k in ("heroic_epic", "realistic_pbr"):
        return """
import sand3d as s3d, numpy as np
s3d.units("m")
g = s3d.box("road_ground", 22, 34, 0.45)
patch = lambda x, y: np.clip((s3d.noise(x/2.1, y/2.1, 0, seed=5) - 0.12)*3.0, 0, 1)
g = s3d.displace(g, 0.08, 0.85, faces="top", direction="+Z", step=0.65,
                 noise=lambda x, y, z: np.where(np.abs(x) < 2.2, 0.18*s3d.noise(x/1.4, y/1.4, 0, seed=4), patch(x, y)*0.95))
g = s3d.material(g, "concrete", roughness=0.78, color=lambda x, y, z, n:
                 np.where((np.abs(x) < 2.3)[:, None], [0.24, 0.24, 0.25],
                          np.where((patch(x, y) > 0.36)[:, None], [0.16, 0.25, 0.12], [0.26, 0.22, 0.18])))
g = s3d.at(g, x=0, y=10, z=-0.42)
sites = s3d.Frames(f for f in s3d.scatter(1800, g, seed=7) if f.normal.z > 0.85 and abs(f.origin.x) > 2.2 and -3.0 < f.origin.y < 20.0)[:420]
grass = s3d.material(s3d.tufts("grass", sites, height=0.26, width=0.030, blades=5, lean=26, seed=8), "grass", color="#2d481b")
parts = [g, grass]
# Flanking weathered street ruins, curbs, rubble, and broken multi-story facades
ruin_specs = (
    (-4.6, 5.5, 2.8, 4.6, 6.2, 11), (4.7, 6.2, 2.8, 4.4, 7.4, 12),
    (-5.2, 12.0, 3.2, 5.2, 9.6, 13), (5.0, 13.0, 3.0, 5.0, 8.8, 14),
    (-5.6, 19.2, 3.4, 5.4, 11.2, 15), (5.4, 19.8, 3.2, 5.2, 12.4, 16),
)
for idx, (rx, ry, rw, rd, rh, sd) in enumerate(ruin_specs):
    wl = s3d.displace(s3d.box(f"ruin_wall_{idx}", rw, rd, rh), 0.10, 0.65, seed=sd)
    wl = s3d.material(wl, "concrete", roughness=0.88, color=lambda x, y, z, n:
                      np.where((z < 1.3)[:, None], [0.16, 0.20, 0.14], [0.34, 0.35, 0.37]))
    parts.append(s3d.at(wl, x=rx, y=ry, z=0))
# Broken concrete arch/overpass beam + roadside rubble curbs
arch = s3d.material(s3d.displace(s3d.box("ruin_arch", 9.6, 1.3, 0.95), 0.08, 0.45, seed=19), "concrete", roughness=0.86, color="#4e5054")
parts.append(s3d.at(arch, x=0, y=10.2, z=5.2))
for rbx, rby, rbs in ((-2.9, 3.4, 0.7), (3.0, 4.8, 0.8), (-3.1, 8.2, 0.9), (2.8, 10.6, 0.75)):
    rb = s3d.material(s3d.displace(s3d.box(f"rubble_{rby}", rbs*1.6, rbs*1.4, rbs*0.65), 0.12, 0.45, seed=int(rby*10)), "rock", roughness=0.92, color="#484a4d")
    parts.append(s3d.at(rb, x=rbx, y=rby, z=-0.05))
# Distant jagged skyline towers + radio spire (emerges out of aerial perspective mist!)
for idx, (tx, ty, tw, th, sd) in enumerate((
    (-9.5, 31.0, 4.4, 19.5, 21), (-4.2, 34.0, 3.8, 24.0, 22),
    (5.2, 32.5, 4.2, 22.0, 23), (10.5, 35.0, 4.6, 17.5, 24),
)):
    twr = s3d.displace(s3d.box(f"skyline_tower_{idx}", tw, tw, th), 0.18, 0.95, seed=sd)
    twr = s3d.material(twr, "concrete", roughness=0.90, color="#2d333b")
    parts.append(s3d.at(twr, x=tx, y=ty, z=0))
spire = s3d.at(s3d.material(s3d.cylinder("radio_spire", 0.22, 27.0), "painted_metal", roughness=0.55, color="#252a30"), x=0.9, y=35.0, z=0)
parts.append(spire)
out_grp = s3d.group("sand3d_world", *parts)
"""
    # stylized_cartoon / sci_fi_neon warm weathered street + moss patches + arch stalls + distant towers
    return """
import sand3d as s3d, numpy as np
s3d.units("m")
g = s3d.box("road_ground", 22, 34, 0.4)
patch = lambda x, y: np.clip((s3d.noise(x/2.0, y/2.0, 0, seed=3) - 0.18)*3.0, 0, 1)
g = s3d.displace(g, 0.05, 0.65, faces="top", direction="+Z", step=0.65,
                 noise=lambda x, y, z: np.where(np.abs(x) < 2.1, 0.0, patch(x, y)*0.85))
g = s3d.material(g, "concrete", roughness=0.84, color=lambda x, y, z, n:
                 np.where((np.abs(x) < 2.2)[:, None], [0.28, 0.26, 0.24],
                          np.where((patch(x, y) > 0.36)[:, None], [0.19, 0.35, 0.13], [0.34, 0.30, 0.25])))
g = s3d.at(g, x=0, y=10, z=-0.38)
sites = s3d.Frames(f for f in s3d.scatter(1500, g, seed=11) if f.normal.z > 0.85 and abs(f.origin.x) > 2.2 and -3.0 < f.origin.y < 20.0)[:380]
grass = s3d.material(s3d.tufts("grass", sites, height=0.20, width=0.025, blades=4, lean=22, seed=12), "grass", color="#326b1b")
houseL = s3d.at(s3d.displace(s3d.material(s3d.box("houseL", 4.2, 4.4, 5.2), "concrete", roughness=0.82, color="#c89356"), 0.03, 0.40, seed=13), x=-5.0, y=7.6, z=0)
domeL = s3d.at(s3d.material(s3d.dome("domeL", 1.9, 1.4), "ceramic", roughness=0.68, color="#ad4b38"), x=-5.0, y=7.6, z=5.15)
houseR = s3d.at(s3d.displace(s3d.material(s3d.box("houseR", 4.4, 4.8, 6.4), "concrete", roughness=0.80, color="#b87e48"), 0.03, 0.40, seed=14), x=5.0, y=8.4, z=0)
houseB = s3d.at(s3d.displace(s3d.material(s3d.box("houseB", 4.6, 4.6, 8.2), "concrete", roughness=0.84, color="#8a7a6a"), 0.05, 0.55, seed=15), x=-5.6, y=15.5, z=0)
twrR = s3d.at(s3d.displace(s3d.material(s3d.box("skyline_tower_1", 4.4, 4.4, 16.0), "concrete", roughness=0.86, color="#565b62"), 0.08, 0.75, seed=16), x=6.2, y=26.0, z=0)
out_grp = s3d.group("sand3d_world", g, grass, houseL, domeL, houseR, houseB, twrR)
"""


def build_domain_world_glb(
    domain_set: dict,
    prof: dict | None = None,
    story_pack: dict | None = None,
    out_glb: Path | str = "sand3d_world.glb",
    work_dir: Path | str | None = None,
) -> Path | None:
    """Use Gemini + Sandflow sand3d (with deterministic sand3d fallback) to generate a rich .glb environment."""
    blender_bin = _find_blender()
    if not blender_bin:
        return None
    s3d_src = ensure_sand3d_src()
    if not s3d_src:
        return None

    out_glb = Path(out_glb).resolve()
    out_glb.parent.mkdir(parents=True, exist_ok=True)
    work = Path(work_dir) if work_dir else out_glb.parent
    prof = prof or {}
    sp = story_pack or {}
    style_k = str((domain_set or {}).get("visual_style") or "stylized_cartoon")
    domain = str(prof.get("domain") or "")
    niche_n = str(prof.get("niche") or "Entertainment")
    main_t = str(prof.get("main_topic") or "")
    sub_t = str(prof.get("sub_topic") or "")
    sign_txt = str((domain_set or {}).get("sign_text") or "TOWN")

    fallback_code = _builtin_sand3d_code(style_k, domain, main_t, sub_t, sign_txt)
    gen_code = ""
    try:
        prompt = f"""Write a short Python 3D environment script using `import sand3d as s3d` (Blender bpy wrapper) for:
Niche: {niche_n} | Domain: {domain or style_k} | Topic: {main_t} | Sub-Topic: {sub_t}
Visual Style: {style_k} | Setting Desc: {(sp.get('world_look') or {}).get('setting_desc', '')}

Rules for sand3d code:
- Start with `import sand3d as s3d, numpy as np` and `s3d.units("m")`.
- Build a dense multi-layered world: ground named `road_ground` (`20x32m`, top near `z=0`), weathered flanking multi-story ruins/buildings (`ruin_wall_*` at `|x| >= 4.2, y=4..20m, height 5..12m`), distant skyline silhouette towers (`skyline_tower_*` at `y=26..40m, height 16..28m`), rubble props, and `s3d.tufts(...)` 3D grass.
- CRITICAL CAMERA CORRIDOR GUARD: Leave `x in [-2.2, 2.2], y in [-7.0, 3.5]` clear above `z=0` so characters & camera never collide! Place tall buildings at `abs(x) >= 3.8` or `y >= 24.0`.
- Always reassign return values from `s3d.at(...)`, `s3d.displace(...)`, and `s3d.material(...)` (`part = s3d.at(part, ...)`).
- Only use valid sand3d material presets: `rock, soil, moss, grass, bark, leaf, concrete, ceramic, marble, oak, walnut, steel, brushed_steel, brass, plastic, glass, water, snow, sand, light` (NEVER invent "stone" or "plaster").
- Keep total triangle count modest (~50k max, scatter <= 1200, tufts <= 400 sites) for fast CPU Cycles rendering.
- End by storing the combined `s3d.group("sand3d_world", *parts)` in a variable named `out_grp` (do NOT call `s3d.export`).

Return ONLY JSON: {{"code": "python source string"}}"""
        res = llm.generate_json(prompt, validate=lambda d: isinstance(d.get("code"), str) and "s3d" in d["code"] and "out_grp" in d["code"])
        gen_code = res["code"]
    except Exception as e:  # noqa: BLE001
        print(f"[sand3d] using deterministic domain generator ({str(e)[:90]})")

    for label, code_src in (("gemini_sand3d", gen_code), ("builtin_sand3d", fallback_code)):
        if not code_src.strip():
            continue
        runner = work / f"_run_{label}.py"
        runner.write_text(
            "import sys\nfor _p in ('/usr/lib/python3/dist-packages', '/usr/local/lib/python3/dist-packages'):\n    if _p not in sys.path:\n        sys.path.append(_p)\n"
            + f"sys.path.insert(0, {str(s3d_src)!r})\n"
            + code_src
            + f"\ns3d.export(out_grp, {str(out_glb)!r})\n",
            encoding="utf-8",
        )
        try:
            r = subprocess.run(
                [blender_bin, "-b", "--factory-startup", "-noaudio", "--python-exit-code", "1", "-P", str(runner)],
                capture_output=True,
                text=True,
                timeout=65,
            )
            if r.returncode == 0 and out_glb.exists() and out_glb.stat().st_size > 2000:
                print(f"[sand3d] built {label} GLB ({out_glb.stat().st_size} bytes)")
                return out_glb
            print(f"[sand3d] {label} failed (rc={r.returncode}): {(r.stderr or r.stdout)[-240:]}")
        except Exception as e:  # noqa: BLE001
            print(f"[sand3d] {label} error: {str(e)[:120]}")
    return None

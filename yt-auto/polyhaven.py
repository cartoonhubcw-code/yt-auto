"""Free CC0 3D asset & texture auto-fetcher backed by Poly Haven's public API.

Zero API keys required. Caches model/texture manifests and downloaded 1k glTF assets locally
under .cache/polyhaven/ so repeated runs across domains stay fast and offline-resilient.
"""
import json
import os
import time
from pathlib import Path

import requests

API = "https://api.polyhaven.com"
HEADERS = {"User-Agent": "yt-auto-3d-pipeline/1.0 (https://github.com/cc0-blender-automation)"}
CACHE_DIR = Path(__file__).parent / ".cache" / "polyhaven"
INDEX_TTL_SEC = 7 * 86400
MAX_DOWNLOAD_BYTES = 18 * 1024 * 1024


def _safe_rel(rel_path: str) -> str | None:
    clean = str(rel_path or "").replace("\\", "/").lstrip("/")
    if not clean or ".." in Path(clean).parts:
        return None
    return clean


def _load_index(asset_type: str = "models", timeout: int = 12) -> dict:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    idx_file = CACHE_DIR / f"{asset_type}_index.json"
    if idx_file.exists():
        try:
            if time.time() - idx_file.stat().st_mtime < INDEX_TTL_SEC:
                data = json.loads(idx_file.read_text(encoding="utf-8"))
                if isinstance(data, dict) and data:
                    return data
        except Exception:  # noqa: BLE001
            pass
    try:
        r = requests.get(f"{API}/assets", params={"t": asset_type}, headers=HEADERS, timeout=timeout)
        if r.status_code == 200:
            data = r.json()
            if isinstance(data, dict) and data:
                idx_file.write_text(json.dumps(data), encoding="utf-8")
                return data
    except Exception as e:  # noqa: BLE001
        print(f"[polyhaven] {asset_type} lookup skipped ({str(e)[:90]})")
    if idx_file.exists():
        try:
            return json.loads(idx_file.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            return {}
    return {}


def _load_models_index(timeout: int = 12) -> dict:
    return _load_index("models", timeout=timeout)


def _score_asset(slug: str, meta: dict, tokens: list[str]) -> float:
    hay = " ".join([
        slug.replace("_", " "),
        str(meta.get("name") or ""),
        " ".join(str(c) for c in (meta.get("categories") or [])),
        " ".join(str(t) for t in (meta.get("tags") or [])),
    ]).lower()
    score = 0.0
    for tk in tokens:
        if tk in hay:
            score += 3.0 if tk in slug.lower() else 1.5
    return score


def download_model_gltf(asset_id: str, resolution: str = "1k", timeout: int = 20) -> Path | None:
    """Download a Poly Haven CC0 model in glTF format (+ .bin/texture includes) into local cache."""
    asset_dir = CACHE_DIR / "models" / asset_id
    marker = asset_dir / f".ok_{resolution}"
    if marker.exists():
        gltfs = list(asset_dir.glob("*.gltf")) + list(asset_dir.glob("*.glb"))
        if gltfs:
            return gltfs[0]

    try:
        r = requests.get(f"{API}/files/{asset_id}", headers=HEADERS, timeout=timeout)
        if r.status_code != 200:
            return None
        files_data = r.json()
        gltf_map = files_data.get("gltf") or {}
        tier = gltf_map.get(resolution) or gltf_map.get("1k") or gltf_map.get("2k")
        if not isinstance(tier, dict) or not tier.get("url"):
            return None

        total_bytes = int(tier.get("size") or 0)
        includes = tier.get("include") or {}
        if isinstance(includes, dict):
            total_bytes += sum(int((v or {}).get("size") or 0) for v in includes.values() if isinstance(v, dict))
        if total_bytes > MAX_DOWNLOAD_BYTES:
            return None

        asset_dir.mkdir(parents=True, exist_ok=True)
        main_url = str(tier["url"])
        main_name = os.path.basename(main_url.split("?")[0]) or f"{asset_id}.gltf"
        main_path = asset_dir / main_name
        mr = requests.get(main_url, headers=HEADERS, timeout=timeout)
        if mr.status_code != 200:
            return None
        main_path.write_bytes(mr.content)

        if isinstance(includes, dict):
            for rel_raw, inc_info in includes.items():
                rel = _safe_rel(rel_raw)
                if not rel or not isinstance(inc_info, dict) or not inc_info.get("url"):
                    continue
                dest = (asset_dir / rel).resolve()
                if not str(dest).startswith(str(asset_dir.resolve())):
                    continue
                dest.parent.mkdir(parents=True, exist_ok=True)
                ir = requests.get(str(inc_info["url"]), headers=HEADERS, timeout=timeout)
                if ir.status_code == 200:
                    dest.write_bytes(ir.content)

        marker.write_text("ok", encoding="utf-8")
        return main_path
    except Exception as e:  # noqa: BLE001
        print(f"[polyhaven] model '{asset_id}' download skipped ({str(e)[:90]})")
        return None


def fetch_models_for_queries(queries: list[str], max_items: int = 3) -> list[dict]:
    """Find and cache CC0 Poly Haven glTF models matching any query string."""
    clean_q = [str(q).strip().lower() for q in (queries or []) if str(q).strip()]
    if not clean_q or max_items <= 0:
        return []
    index = _load_models_index()
    if not index:
        return []

    tokens = []
    for q in clean_q:
        for w in q.replace("-", " ").replace("_", " ").split():
            if len(w) >= 3 and w not in tokens:
                tokens.append(w)
    if not tokens:
        return []

    ranked = []
    for slug, meta in index.items():
        if not isinstance(meta, dict):
            continue
        sc = _score_asset(slug, meta, tokens)
        if sc > 0:
            ranked.append((sc, int(meta.get("download_count") or 0), slug, meta))
    ranked.sort(reverse=True)

    results = []
    for _, _, slug, meta in ranked[: max_items * 3]:
        p = download_model_gltf(slug, resolution="1k")
        if p and p.exists():
            results.append({
                "id": slug,
                "name": str(meta.get("name") or slug),
                "path": str(p),
                "tags": list(meta.get("tags") or [])[:5],
            })
            if len(results) >= max_items:
                break
    return results


def fetch_hdri(mood: str = "daylight", env: str = "suburban_street", timeout: int = 18) -> Path | None:
    """Download and cache a 1k CC0 Poly Haven HDRI sky (.hdr/.exr) matching mood/environment."""
    m = (mood or "daylight").lower()
    e = (env or "suburban_street").lower()
    if m == "night":
        tokens = ["night", "moon", "stars", "sky"]
    elif m == "sunset":
        tokens = ["sunset", "dusk", "golden", "evening"]
    elif m == "dawn":
        tokens = ["sunrise", "dawn", "morning"]
    elif e in ("indoor_room", "tech_lab"):
        tokens = ["warehouse", "studio", "indoor", "workshop"]
    else:
        tokens = ["sky", "day", "outdoor", "park", "overcast"]

    index = _load_index("hdris")
    if not index:
        return None
    ranked = []
    for slug, meta in index.items():
        if isinstance(meta, dict):
            sc = _score_asset(slug, meta, tokens)
            if sc > 0:
                ranked.append((sc, int(meta.get("download_count") or 0), slug))
    ranked.sort(reverse=True)
    if not ranked:
        return None

    for _, _, slug in ranked[:3]:
        hdir = CACHE_DIR / "hdris"
        hdir.mkdir(parents=True, exist_ok=True)
        for ext in ("hdr", "exr"):
            cached = hdir / f"{slug}_1k.{ext}"
            if cached.exists() and cached.stat().st_size > 10_000:
                return cached
        try:
            r = requests.get(f"{API}/files/{slug}", headers=HEADERS, timeout=timeout)
            if r.status_code != 200:
                continue
            hdri_node = (r.json().get("hdri") or {}).get("1k") or {}
            for ext in ("hdr", "exr"):
                info = hdri_node.get(ext) or {}
                if info.get("url") and int(info.get("size") or 0) <= MAX_DOWNLOAD_BYTES:
                    dr = requests.get(str(info["url"]), headers=HEADERS, timeout=timeout)
                    if dr.status_code == 200 and len(dr.content) > 10_000:
                        out = hdir / f"{slug}_1k.{ext}"
                        out.write_bytes(dr.content)
                        return out
        except Exception as exc:  # noqa: BLE001
            print(f"[polyhaven] hdri '{slug}' skipped ({str(exc)[:80]})")
    return None


def fetch_pbr_texture(query: str, timeout: int = 18) -> dict[str, str] | None:
    """Download and cache 1k CC0 Poly Haven PBR texture maps (diffuse, normal, roughness)."""
    tokens = [w for w in str(query or "").lower().replace("_", " ").split() if len(w) >= 3]
    if not tokens:
        return None
    index = _load_index("textures")
    if not index:
        return None
    ranked = []
    for slug, meta in index.items():
        if isinstance(meta, dict):
            sc = _score_asset(slug, meta, tokens)
            if sc > 0:
                ranked.append((sc, int(meta.get("download_count") or 0), slug))
    ranked.sort(reverse=True)
    if not ranked:
        return None

    for _, _, slug in ranked[:3]:
        tdir = CACHE_DIR / "textures" / slug
        marker = tdir / ".ok_1k"
        if marker.exists():
            out = {k: str(tdir / f"{k}.jpg") for k in ("diffuse", "normal", "roughness") if (tdir / f"{k}.jpg").exists()}
            if "diffuse" in out:
                return out
        try:
            r = requests.get(f"{API}/files/{slug}", headers=HEADERS, timeout=timeout)
            if r.status_code != 200:
                continue
            fdata = r.json()
            out = {}
            tdir.mkdir(parents=True, exist_ok=True)
            for out_k, api_k in (("diffuse", "Diffuse"), ("normal", "nor_gl"), ("roughness", "Rough")):
                node = (fdata.get(api_k) or {}).get("1k") or {}
                info = node.get("jpg") or node.get("png") or {}
                if info.get("url") and int(info.get("size") or 0) <= MAX_DOWNLOAD_BYTES:
                    dr = requests.get(str(info["url"]), headers=HEADERS, timeout=timeout)
                    if dr.status_code == 200 and len(dr.content) > 2000:
                        ext = ".png" if "png" in node and info is node.get("png") else ".jpg"
                        fp = tdir / f"{out_k}{ext}"
                        fp.write_bytes(dr.content)
                        out[out_k] = str(fp)
            if "diffuse" in out:
                marker.write_text("ok", encoding="utf-8")
                return out
        except Exception as exc:  # noqa: BLE001
            print(f"[polyhaven] texture '{slug}' skipped ({str(exc)[:80]})")
    return None

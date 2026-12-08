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


def _load_models_index(timeout: int = 12) -> dict:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    idx_file = CACHE_DIR / "models_index.json"
    if idx_file.exists():
        try:
            if time.time() - idx_file.stat().st_mtime < INDEX_TTL_SEC:
                data = json.loads(idx_file.read_text(encoding="utf-8"))
                if isinstance(data, dict) and data:
                    return data
        except Exception:  # noqa: BLE001
            pass
    try:
        r = requests.get(f"{API}/assets", params={"t": "models"}, headers=HEADERS, timeout=timeout)
        if r.status_code == 200:
            data = r.json()
            if isinstance(data, dict) and data:
                idx_file.write_text(json.dumps(data), encoding="utf-8")
                return data
    except Exception as e:  # noqa: BLE001
        print(f"[polyhaven] catalog lookup skipped ({str(e)[:90]})")
    if idx_file.exists():
        try:
            return json.loads(idx_file.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            return {}
    return {}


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

"""Render the videos on a free Kaggle GPU (T4/P100) instead of the GitHub CPU.

Flow (all free): bundle this folder + the directed scripts into a PRIVATE Kaggle dataset -> push a GPU notebook
that renders them with Blender Cycles -> wait -> download the finished mp4 files. Nothing secret is sent to Kaggle
(only code + the video scripts). Any failure raises, and main.py then builds locally exactly as before.

Needs two GitHub secrets: KAGGLE_USERNAME and KAGGLE_KEY (Kaggle -> Settings -> API -> Create New Token).
"""
import json
import os
import shutil
import subprocess
import tarfile
import tempfile
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).parent
DATASET_SLUG = "yt-auto-job"
KERNEL_SLUG = "yt-auto-render"
WAIT_MIN = int(os.getenv("KAGGLE_WAIT_MIN", "60"))      # give up waiting for the GPU notebook after this long
QUEUE_MIN = float(os.getenv("KAGGLE_QUEUE_MIN", "15"))  # ...and give up early if Kaggle never gives it a GPU
_SKIP_DIRS = {"work", "__pycache__", ".git"}
_SKIP_EXT = {".mp4", ".mp3", ".wav", ".pyc"}


def enabled() -> bool:
    if not (os.getenv("KAGGLE_USERNAME", "").strip() and os.getenv("KAGGLE_KEY", "").strip()
            and os.getenv("USE_KAGGLE", "1") != "0"):
        return False
    if not shutil.which("kaggle"):
        print("[kaggle] secrets are set but the kaggle command is not installed - rendering on GitHub CPU", flush=True)
        return False
    r = subprocess.run(["kaggle", "--version"], capture_output=True, text=True)
    if r.returncode != 0:      # e.g. a missing python module: say so clearly instead of failing later
        print("[kaggle] the kaggle command does not start - rendering on GitHub CPU:\n"
              + ((r.stderr or r.stdout or "")[-400:]), flush=True)
        return False
    return True


def _cli(*args, check=True, timeout=900):
    r = subprocess.run(["kaggle", *args], capture_output=True, text=True, timeout=timeout)
    out = ((r.stdout or "") + "\n" + (r.stderr or "")).strip()
    if check and r.returncode != 0:
        raise RuntimeError(f"kaggle {' '.join(args[:2])} failed (rc={r.returncode}): {out[-500:]}")
    return out


def _bundle(path: Path):
    # NOTE: named .dat on purpose - Kaggle auto-decompresses .gz/.zip uploads and would rename/expand them.
    def keep(ti):
        parts = Path(ti.name).parts
        if any(p in _SKIP_DIRS for p in parts) or Path(ti.name).suffix.lower() in _SKIP_EXT or Path(ti.name).name.startswith("dry_run"):
            return None
        return ti
    with tarfile.open(path, "w:gz") as tf:
        tf.add(ROOT, arcname="yt-auto", filter=keep)


def _wait_dataset(ref: str, deadline: float):
    while time.time() < deadline:
        out = _cli("datasets", "status", ref, check=False).lower()
        print(f"[kaggle] dataset status: {out.strip()[:80]}", flush=True)
        if "ready" in out:
            return
        time.sleep(15)
    raise RuntimeError("Kaggle dataset never became ready")


def _status(ref: str):
    raw = _cli("kernels", "status", ref, check=False)
    out = raw.upper()
    for word in ("COMPLETE", "ERROR", "CANCEL", "RUNNING", "QUEUED"):
        if word in out:
            return word, raw.strip()[-200:]
    return "UNKNOWN", raw.strip()[-200:]


def run(jobs: dict, work: Path, dry: bool = False) -> dict:
    """jobs = {kind: {"script": dict, "profile": dict}}. Returns {kind: (final_mp4, credits, thumb_or_None)}
    for every kind that rendered; kinds that failed are simply missing (the caller builds those locally)."""
    user = os.environ["KAGGLE_USERNAME"].strip()
    run_id = uuid.uuid4().hex[:10]
    t0 = time.time()
    deadline = t0 + WAIT_MIN * 60
    d_ref, k_ref = f"{user}/{DATASET_SLUG}", f"{user}/{KERNEL_SLUG}"
    tmp = Path(tempfile.mkdtemp(prefix="kaggle_job_"))
    try:
        ds, kd, outdir = tmp / "dataset", tmp / "kernel", tmp / "out"
        ds.mkdir(); kd.mkdir(); outdir.mkdir()
        _bundle(ds / "bundle.dat")
        env = {k: os.environ[k] for k in ("VISUAL_STYLE_OVERRIDE", "LANGUAGE_OVERRIDE", "BRIEF_CATEGORY", "BRIEF_TYPE",
                                          "BLENDER_SAMPLES", "BLENDER_ENGINE") if os.environ.get(k)}
        (ds / "job.json").write_text(json.dumps({"run_id": run_id, "dry": bool(dry), "env": env, "kinds": jobs},
                                                ensure_ascii=False, default=str), encoding="utf-8")
        meta = {"title": DATASET_SLUG, "id": d_ref, "licenses": [{"name": "CC0-1.0"}], "isPrivate": True}
        (ds / "dataset-metadata.json").write_text(json.dumps(meta), encoding="utf-8")
        print(f"[kaggle] uploading job {run_id} ({(ds / 'bundle.dat').stat().st_size / 1e6:.0f} MB)...", flush=True)
        try:
            _cli("datasets", "version", "-p", str(ds), "-m", f"run {run_id}")
        except RuntimeError as e:
            print(f"[kaggle] no dataset to update yet ({str(e)[:120]}) - creating it", flush=True)
            _cli("datasets", "create", "-p", str(ds))
        _wait_dataset(d_ref, deadline)

        shutil.copy(ROOT / "kaggle_entry.py", kd / "kaggle_entry.py")
        (kd / "kernel-metadata.json").write_text(json.dumps({
            "id": k_ref, "title": KERNEL_SLUG, "code_file": "kaggle_entry.py", "language": "python",
            "kernel_type": "script", "is_private": "true", "enable_gpu": "true", "enable_internet": "true",
            "dataset_sources": [d_ref], "competition_sources": [], "kernel_sources": [],
        }), encoding="utf-8")
        try:
            out = _cli("kernels", "push", "-p", str(kd), "--accelerator", "NvidiaTeslaT4")
        except RuntimeError as e:      # older CLI without --accelerator: let Kaggle pick the GPU
            print(f"[kaggle] push with a T4 failed ({str(e)[:160]}) - retrying with the default GPU", flush=True)
            out = _cli("kernels", "push", "-p", str(kd))
        print(out[-300:], flush=True)

        result = None
        res_dir = outdir
        no_result = 0
        t_push = time.time()
        print(f"[kaggle] notebook page: https://www.kaggle.com/code/{k_ref}", flush=True)
        while time.time() < deadline:
            time.sleep(int(os.getenv("KAGGLE_POLL_S", "60")))
            st, raw = _status(k_ref)
            print(f"[kaggle] notebook {st} ({(time.time() - t0) / 60:.0f} min)" + (f" | {raw}" if st in ("UNKNOWN", "ERROR", "CANCEL") else ""), flush=True)
            if st in ("QUEUED", "UNKNOWN") and time.time() - t_push > QUEUE_MIN * 60:
                raise RuntimeError(f"Kaggle gave the notebook no GPU within {QUEUE_MIN:g} min (still {st}). "
                                   f"Open https://www.kaggle.com/code/{k_ref} to see why.")
            if st in ("COMPLETE", "ERROR", "CANCEL"):
                shutil.rmtree(outdir, ignore_errors=True)
                outdir.mkdir()
                _cli("kernels", "output", k_ref, "-p", str(outdir), check=False)
                found = sorted(outdir.rglob("result.json"))
                rj = found[0] if found else outdir / "result.json"
                if rj.exists():
                    cand = json.loads(rj.read_text(encoding="utf-8"))   # Kaggle keeps the notebook's out/ sub-folder
                    if not cand.get("run_id") and (cand.get("errors") or {}).get("entry"):
                        raise RuntimeError("Kaggle notebook could not start the job: " + str(cand["errors"]["entry"])[-700:])
                    if cand.get("run_id") == run_id:      # not an older notebook version's leftovers
                        result = cand
                        res_dir = rj.parent
                        break
                    continue                              # an older version's result: keep waiting for ours
                no_result += 1
                if st != "COMPLETE" or no_result >= 3:
                    files = [str(f.relative_to(outdir)) for f in outdir.rglob("*") if f.is_file()][:15]
                    raise RuntimeError(f"Kaggle notebook ended ({st}) but left no usable result.json. Files: {files}")
        if not result:
            raise RuntimeError(f"Kaggle notebook did not finish within {WAIT_MIN} min")
        print(f"[kaggle] done: {result.get('gpu', '?')} | {result.get('seconds', '?')}s | errors={result.get('errors')}", flush=True)

        outs = {}
        for kind, info in (result.get("kinds") or {}).items():
            src = res_dir / info["final"]
            if not src.exists():
                continue
            wk = Path(work) / kind
            wk.mkdir(parents=True, exist_ok=True)
            final = wk / "final.mp4"
            shutil.copy(src, final)
            thumb = None
            if info.get("thumb") and (res_dir / info["thumb"]).exists():
                thumb = wk / "thumb.jpg"
                shutil.copy(res_dir / info["thumb"], thumb)
            outs[kind] = (final, info.get("credits") or [], thumb)
        if not outs:
            raise RuntimeError(f"Kaggle notebook produced no videos: {result.get('errors')}")
        return outs
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

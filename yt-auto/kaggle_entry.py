"""Kaggle notebook entry point (free GPU). Pushed by kaggle_remote.py - do not run by hand.
Unpacks the job dataset, installs Blender + tools, runs kaggle_build.py, leaves the videos in /kaggle/working/out."""
import json
import os
import shutil
import subprocess
import sys
import tarfile
import traceback
from pathlib import Path

OUT = Path("/kaggle/working/out")
OUT.mkdir(parents=True, exist_ok=True)
BLENDER_URL = "https://download.blender.org/release/Blender5.0/blender-5.0.1-linux-x64.tar.xz"


def sh(cmd, check=True, cwd=None):
    print(f"[entry] $ {cmd}", flush=True)
    r = subprocess.run(cmd, shell=True, cwd=cwd)
    if check and r.returncode != 0:
        raise RuntimeError(f"command failed ({r.returncode}): {cmd[:120]}")
    return r.returncode


def find_payload(root):
    """Locate job.json and unpack the code bundle, whatever shape Kaggle gave the dataset
    (a renamed/decompressed archive, an auto-extracted zip, or plain files). Returns (job_json, proj_dir)."""
    root = Path(root)
    jobs = sorted(root.rglob("job.json"))
    if not jobs:
        listing = subprocess.run(f"ls -R {root} | head -60", shell=True, capture_output=True, text=True).stdout
        raise RuntimeError(f"job.json not found under {root}. Dataset listing:\n{listing}")
    job_json = jobs[0]
    base = job_json.parent
    repo = Path(os.environ.get("ENTRY_REPO_DIR", "/kaggle/working/repo"))
    shutil.rmtree(repo, ignore_errors=True)
    repo.mkdir(parents=True)
    for name in ("bundle.dat", "bundle.tar.gz", "bundle.tgz", "bundle.tar", "bundle.zip"):
        f = base / name
        if f.exists():
            if name.endswith(".zip"):
                import zipfile
                with zipfile.ZipFile(f) as z:
                    z.extractall(repo)
            else:
                with tarfile.open(f, "r:*") as tf:
                    tf.extractall(repo)
            break
    else:
        # Kaggle may have expanded the archive into plain folders next to job.json
        for cand in (base / "yt-auto", base / "bundle" / "yt-auto"):
            if cand.is_dir():
                shutil.copytree(cand, repo / "yt-auto")
                break
        else:
            listing = subprocess.run(f"ls -R {base} | head -60", shell=True, capture_output=True, text=True).stdout
            raise RuntimeError(f"code bundle not found next to {job_json}. Listing:\n{listing}")
    proj = repo / "yt-auto"
    if not (proj / "kaggle_build.py").exists():
        raise RuntimeError(f"unpacked bundle has no yt-auto/kaggle_build.py (found: {[p.name for p in repo.iterdir()]})")
    return job_json, proj


def setup_python(proj):
    """Kaggle's default Python is 3.13, but kokoro (the voice) only supports <=3.12. Build a Python 3.12 env with uv.
    Returns the python executable to run the build with; falls back to the system Python (edge-tts voice) if that fails."""
    venv = Path("/kaggle/working/py312")
    try:
        sh(f"{sys.executable} -m pip install -q uv")
        sh(f"{sys.executable} -m uv venv {venv} --python 3.12 --seed")
        py = str(venv / "bin" / "python")
        sh(f"{sys.executable} -m uv pip install -q --python {py} torch --index-url https://download.pytorch.org/whl/cpu")
        sh(f"{sys.executable} -m uv pip install -q --python {py} -r requirements.txt", cwd=proj)
        sh(f'{py} -c "import kokoro, edge_tts, PIL, numpy, soundfile; print(\'[entry] python 3.12 env OK (kokoro voice available)\')"')
        return py
    except Exception:  # noqa: BLE001
        print("[entry] python 3.12 + kokoro setup FAILED - using system python with the edge-tts voice instead:\n"
              + traceback.format_exc()[-600:], flush=True)
    py = sys.executable
    for line in (proj / "requirements.txt").read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and not line.lower().startswith("kokoro"):
            sh(f'{py} -m pip install -q "{line}"', check=False)
    return py


def probe_gpu(proj):
    """Test-render a tiny scene on each Cycles GPU backend; return (backend or None, log text)."""
    env = dict(os.environ)
    env.setdefault("LIBGL_ALWAYS_SOFTWARE", "1")
    env.setdefault("GALLIUM_DRIVER", "llvmpipe")
    notes = []
    for backend in ("OPTIX", "CUDA"):
        cmd = ["xvfb-run", "-a", "blender", "-b", "--factory-startup", "-noaudio", "-P",
               str(Path(proj) / "gpu_probe.py"), "--", backend, f"/tmp/probe_{backend}.png"]
        print(f"[entry] GPU probe: {backend} ...", flush=True)
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=int(os.getenv("GPU_PROBE_TIMEOUT", "420")), env=env)
            out = (r.stdout or "") + (r.stderr or "")
        except subprocess.TimeoutExpired as te:
            out = f"[gpu_probe] TIMEOUT {backend}\n" + str(te.stdout or "")[-500:]
        lines = [l for l in out.splitlines() if "gpu_probe" in l or "rror" in l or "CUDA" in l or "OPTIX" in l]
        for l in lines[-12:]:
            print("   ", l[:300], flush=True)
        notes.append(f"{backend}: " + (lines[-1][:200] if lines else "no output"))
        if f"RESULT backend={backend} ok=1" in out:
            return backend, "; ".join(notes)
    return None, "; ".join(notes)


def fail(run_id, msg):
    (OUT / "result.json").write_text(json.dumps({"run_id": run_id, "kinds": {}, "errors": {"entry": msg[-1500:]}}), encoding="utf-8")


def main():
    run_id = ""
    try:
        print("[entry] /kaggle/input contains:", flush=True)
        sh("ls -R /kaggle/input | head -40", check=False)
        job_json, proj = find_payload("/kaggle/input")
        run_id = json.loads(job_json.read_text(encoding="utf-8")).get("run_id", "")

        gpu = subprocess.run("nvidia-smi --query-gpu=name --format=csv,noheader", shell=True, capture_output=True, text=True).stdout.strip()
        print(f"[entry] GPU: {gpu or 'NONE (CPU only)'}", flush=True)
        os.environ["GPU_INFO"] = gpu.replace("\n", " + ")

        if not (shutil.which("ffmpeg") and shutil.which("espeak-ng") and shutil.which("xvfb-run")):
            sh("apt-get update -qq && apt-get install -y -qq ffmpeg fonts-dejavu-core espeak-ng xvfb libgl1 libegl1 "
               "libxi6 libxrender1 libxxf86vm1 libxfixes3 libsm6 libxkbcommon0", check=False)
        if not Path("/opt/blender/blender").exists():
            sh(f"wget -q {BLENDER_URL} -O /tmp/blender.tar.xz && mkdir -p /opt/blender && "
               "tar -xf /tmp/blender.tar.xz -C /opt/blender --strip-components=1 && rm -f /tmp/blender.tar.xz")
        sh("ln -sf /opt/blender/blender /usr/local/bin/blender")
        py = setup_python(proj)

        backend, pnotes = probe_gpu(proj)
        if backend:
            os.environ["BLENDER_GPU_BACKEND"] = backend
            print(f"[entry] Blender GPU backend OK: {backend}", flush=True)
        elif os.getenv("KAGGLE_ALLOW_NOGPU") != "1":
            fail(run_id, "Blender could not use the Kaggle GPU (" + pnotes + "). GitHub CPU fallback takes over.")
            print("[entry] no usable GPU for Blender - stopping so GitHub renders on CPU", flush=True)
            return

        rc = sh(f"{py} -u kaggle_build.py {job_json} {OUT}", cwd=proj, check=False)
        if not (OUT / "result.json").exists():
            fail(run_id, f"kaggle_build.py exited with {rc} and wrote no result")
    except Exception:  # noqa: BLE001
        err = traceback.format_exc()
        print(err, flush=True)
        if not (OUT / "result.json").exists():
            fail(run_id, err)


if __name__ == "__main__":
    main()

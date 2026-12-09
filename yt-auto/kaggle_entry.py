"""Kaggle notebook entry point (free GPU). Pushed by kaggle_remote.py - do not run by hand.
Unpacks the job dataset, installs Blender + tools, runs kaggle_build.py, leaves the videos in /kaggle/working/out."""
import glob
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


def fail(run_id, msg):
    (OUT / "result.json").write_text(json.dumps({"run_id": run_id, "kinds": {}, "errors": {"entry": msg[-1500:]}}), encoding="utf-8")


def main():
    run_id = ""
    try:
        bundles = glob.glob("/kaggle/input/**/bundle.tar.gz", recursive=True)
        if not bundles:
            raise RuntimeError("job dataset not found under /kaggle/input")
        job_json = Path(bundles[0]).with_name("job.json")
        run_id = json.loads(job_json.read_text(encoding="utf-8")).get("run_id", "")
        repo = Path("/kaggle/working/repo")
        shutil.rmtree(repo, ignore_errors=True)
        with tarfile.open(bundles[0]) as tf:
            tf.extractall(repo)
        proj = repo / "yt-auto"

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
        sh(f"{sys.executable} -m pip install -q -r requirements.txt", cwd=proj, check=False)

        rc = sh(f"{sys.executable} -u kaggle_build.py {job_json} {OUT}", cwd=proj, check=False)
        if not (OUT / "result.json").exists():
            fail(run_id, f"kaggle_build.py exited with {rc} and wrote no result")
    except Exception:  # noqa: BLE001
        err = traceback.format_exc()
        print(err, flush=True)
        if not (OUT / "result.json").exists():
            fail(run_id, err)


main()

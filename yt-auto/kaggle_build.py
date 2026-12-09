"""Runs ON Kaggle (called by kaggle_entry.py): builds the already-directed scripts with main.build()
(voice + Blender Cycles on the GPU + FFmpeg) and writes the mp4 files and result.json to the output folder."""
import json
import os
import shutil
import sys
import time
import traceback
from pathlib import Path

job = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
out = Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
for k, v in (job.get("env") or {}).items():
    os.environ[k] = str(v)

result = {"run_id": job["run_id"], "kinds": {}, "errors": {}, "gpu": os.environ.get("GPU_INFO", "")}
t0 = time.time()
try:
    import config  # noqa: F401
    import main
    import niche

    if main.WORK.exists():
        shutil.rmtree(main.WORK)
    main.WORK.mkdir()
    for kind in ("short", "long"):
        j = (job.get("kinds") or {}).get(kind)
        if not j:
            continue
        try:
            niche.apply_to_config(j["profile"])
            final, credits, thumb = main.build(kind, j["script"], bool(job.get("dry")), directed=True)
            shutil.copy(final, out / f"{kind}_final.mp4")
            info = {"final": f"{kind}_final.mp4", "credits": list(credits or [])}
            if thumb and Path(thumb).exists():
                shutil.copy(thumb, out / f"{kind}_thumb.jpg")
                info["thumb"] = f"{kind}_thumb.jpg"
            result["kinds"][kind] = info
            print(f"[kaggle_build] {kind} OK ({time.time() - t0:.0f}s so far)", flush=True)
        except Exception:  # noqa: BLE001
            result["errors"][kind] = traceback.format_exc()[-1200:]
            print(result["errors"][kind], flush=True)
except Exception:  # noqa: BLE001
    result["errors"]["setup"] = traceback.format_exc()[-1200:]
    print(result["errors"]["setup"], flush=True)
result["seconds"] = int(time.time() - t0)
(out / "result.json").write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")

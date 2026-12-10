"""Run inside Blender (blender -b -P gpu_probe.py -- BACKEND [out.png]).
Tries ONE Cycles GPU backend with a tiny timed test render and prints a result line:
  [gpu_probe] RESULT backend=OPTIX ok=1 devices=Tesla T4 seconds=12.3
"""
import sys, time
import bpy

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
backend = (argv[0] if argv else "OPTIX").upper()
out = argv[1] if len(argv) > 1 else "/tmp/gpu_probe.png"


def result(ok, devs, secs, note=""):
    print(f"[gpu_probe] RESULT backend={backend} ok={int(ok)} devices={'|'.join(devs) or '-'} seconds={secs:.1f} {note}", flush=True)


t0 = time.time()
try:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    cp = bpy.context.preferences.addons["cycles"].preferences
    cp.compute_device_type = backend
    cp.get_devices()
    gpus = [d for d in cp.devices if d.type != "CPU"]
    print(f"[gpu_probe] {backend} devices: {[(d.name, d.type) for d in cp.devices]}", flush=True)
    if not gpus:
        result(False, [], time.time() - t0, "no-gpu-devices")
        raise SystemExit(0)
    for d in cp.devices:
        d.use = d.type != "CPU"
    sc.cycles.device = "GPU"
    sc.cycles.samples = 64
    sc.cycles.use_denoising = True
    sc.render.resolution_x = sc.render.resolution_y = 256
    bpy.ops.mesh.primitive_cube_add()
    bpy.ops.object.light_add(type="SUN")
    bpy.ops.object.camera_add(location=(6, -6, 4), rotation=(1.1, 0, 0.8))
    sc.camera = bpy.context.object
    sc.render.filepath = out
    bpy.ops.render.render(write_still=True)
    import os
    ok = os.path.exists(out)
    result(ok, [d.name for d in gpus], time.time() - t0, "" if ok else "no-image")
except SystemExit:
    raise
except Exception as e:  # noqa: BLE001
    result(False, [], time.time() - t0, f"error={type(e).__name__}:{str(e)[:120]}")

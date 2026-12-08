"""Draws an object 'recipe' (plain JSON made of simple shapes) with Pillow. No downloads, no licences.

Recipe: {"parts": [ {"t":"circle","c":[x,y],"r":r,"fill":"#e53935","stroke":"#7f1d1d","w":1.5}, ... ]}
All coordinates live in a 0-100 box (y grows downward). Shapes: circle, ellipse, rect, poly, line.
Copy this file unchanged into the video bot; both bots use the same renderer.
"""
import math
import re

from PIL import Image, ImageDraw

MAX_PARTS = 60
_COL = re.compile(r"^#[0-9a-fA-F]{6}$")


def _num(v, lo=-50.0, hi=150.0):
    v = float(v)
    if not math.isfinite(v):
        raise ValueError("bad number")
    return max(lo, min(hi, v))


def _pt(p):
    return (_num(p[0]), _num(p[1]))


def clean(recipe):
    """Returns a safe copy of a recipe or raises ValueError. Anything odd is rejected, never executed."""
    if not isinstance(recipe, dict) or not isinstance(recipe.get("parts"), list):
        raise ValueError("no parts")
    parts = recipe["parts"][:MAX_PARTS]
    out = []
    for p in parts:
        t = p.get("t")
        q = {"t": t}
        if t == "circle":
            q.update(c=list(_pt(p["c"])), r=_num(p["r"], 0.5, 100))
        elif t == "ellipse":
            q.update(c=list(_pt(p["c"])), rx=_num(p["rx"], 0.5, 100), ry=_num(p["ry"], 0.5, 100))
        elif t == "rect":
            x, y, w, h = (_num(v) for v in p["p"])
            q.update(p=[x, y, max(0.5, w), max(0.5, h)], radius=_num(p.get("radius", 0), 0, 50))
        elif t in ("poly", "line"):
            pts = [list(_pt(a)) for a in p["pts"]][:40]
            if len(pts) < 2:
                raise ValueError("too few points")
            q["pts"] = pts
        else:
            raise ValueError(f"unknown shape {t}")
        for k in ("fill", "stroke"):
            v = p.get(k)
            if v is not None:
                if not _COL.match(str(v)):
                    raise ValueError("bad colour")
                q[k] = v
        q["w"] = _num(p.get("w", 1.2), 0, 12)
        out.append(q)
    if not out:
        raise ValueError("empty")
    return {"parts": out}


def polish(img):
    """Makes a flat drawing look finished: soft top-left light, darker bottom edge, a glossy highlight and a dark outline.
    Pure Pillow/numpy, no downloads."""
    import numpy as np
    from PIL import ImageFilter
    a = img.getchannel("A")
    if not a.getbbox():
        return img
    arr = np.asarray(img).astype(np.float32)
    h, w = arr.shape[:2]
    yy = np.linspace(0, 1, h)[:, None]
    xx = np.linspace(0, 1, w)[None, :]
    light = 1.12 - 0.30 * yy - 0.07 * xx
    arr[..., :3] = np.clip(arr[..., :3] * light[..., None], 0, 255)
    body = Image.fromarray(arr.astype("uint8"), "RGBA")
    # glossy sheen: a soft white band across the upper third, only where the object is
    sheen = Image.new("L", (w, h), 0)
    ImageDraw.Draw(sheen).ellipse([-w * 0.25, -h * 0.55, w * 0.95, h * 0.32], fill=46)
    sheen = sheen.filter(ImageFilter.GaussianBlur(max(2, w // 40)))
    sheen = Image.fromarray((np.asarray(sheen).astype(np.float32) * np.asarray(a).astype(np.float32) / 255.0).astype("uint8"), "L")
    white = Image.new("RGBA", (w, h), (255, 255, 255, 0))
    white.putalpha(sheen)
    body = Image.alpha_composite(body, white)
    # outline
    r = max(2, w // 110)
    edge = a.filter(ImageFilter.MaxFilter(2 * r + 1)).filter(ImageFilter.GaussianBlur(0.8))
    out = Image.new("RGBA", (w, h), (14, 22, 48, 0))
    out.putalpha(edge.point(lambda v: min(255, int(v * 1.0))))
    return Image.alpha_composite(out, body)


def render(recipe, size=256, bg=None, shine=True):
    """RGBA image of the object (transparent background unless bg is given). shine=True adds shading + outline."""
    r = clean(recipe)
    S = 3
    px = size * S
    k = px / 100.0
    img = Image.new("RGBA", (px, px), bg or (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    def X(p):
        return (p[0] * k, p[1] * k)

    for p in r["parts"]:
        fill, stroke, w = p.get("fill"), p.get("stroke"), max(1, int(p["w"] * k))
        t = p["t"]
        if t == "circle":
            cx, cy = X(p["c"]); rr = p["r"] * k
            d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], fill=fill, outline=stroke, width=w if stroke else 0)
        elif t == "ellipse":
            cx, cy = X(p["c"])
            d.ellipse([cx - p["rx"] * k, cy - p["ry"] * k, cx + p["rx"] * k, cy + p["ry"] * k],
                      fill=fill, outline=stroke, width=w if stroke else 0)
        elif t == "rect":
            x, y, ww, hh = p["p"]
            box = [x * k, y * k, (x + ww) * k, (y + hh) * k]
            if p["radius"] > 0:
                d.rounded_rectangle(box, radius=p["radius"] * k, fill=fill, outline=stroke, width=w if stroke else 0)
            else:
                d.rectangle(box, fill=fill, outline=stroke, width=w if stroke else 0)
        elif t == "poly":
            pts = [X(a) for a in p["pts"]]
            if len(pts) >= 3:
                d.polygon(pts, fill=fill)
            if stroke:
                d.line(pts + [pts[0]], fill=stroke, width=w, joint="curve")
        elif t == "line":
            d.line([X(a) for a in p["pts"]], fill=stroke or fill or "#000000", width=w, joint="curve")
    img = img.resize((size, size), Image.LANCZOS)
    if shine and bg is None:
        try:
            img = polish(img)
        except Exception:  # noqa: BLE001  (never lose an object because of decoration)
            pass
    return img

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


def render(recipe, size=256, bg=None):
    """RGBA image of the object (transparent background unless bg is given)."""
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
    return img.resize((size, size), Image.LANCZOS)

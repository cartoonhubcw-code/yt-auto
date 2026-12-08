"""Animated explainer visuals, drawn in code. 100% free: only Pillow + FFmpeg.

Look: bright grid background and chunky bevelled 3D-style tiles (like the reference Short).
Gemini picks one template per scene (see TEMPLATES) and fills in a few short labels.
"""
import math
import os
import subprocess
import zlib
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFont

S = 2  # supersampling factor (draw at 2x, shrink = smooth edges)

THEMES = [
    dict(top=(98, 170, 242), bot=(44, 106, 206),
         accents=[(60, 42, 38), (236, 168, 48), (30, 40, 80), (240, 244, 252)]),
    dict(top=(124, 84, 214), bot=(48, 28, 118),
         accents=[(250, 200, 60), (40, 200, 200), (250, 110, 150), (240, 240, 255)]),
    dict(top=(40, 190, 180), bot=(10, 90, 120),
         accents=[(255, 120, 70), (250, 230, 120), (25, 45, 80), (240, 250, 250)]),
    dict(top=(255, 150, 90), bot=(190, 60, 110),
         accents=[(40, 35, 80), (255, 230, 140), (90, 200, 200), (255, 255, 255)]),
]

STUDIO = dict(top=(104, 96, 84), bot=(8, 10, 14), studio=True,
              accents=[(44, 48, 56), (250, 226, 50), (70, 170, 230), (222, 226, 232)])

RAMAYANA = dict(top=(108, 44, 30), bot=(6, 7, 20), studio=True, stars=True,
                accents=[(233, 185, 73), (198, 40, 40), (80, 200, 190), (255, 243, 196)])

_FONTS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/Library/Fonts/Arial Bold.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
]
_DEVA = [
    "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansDevanagari-Bold.ttf",
]


# ---------------------------------------------------------------- helpers
def clamp(x, a=0.0, b=1.0):
    return max(a, min(b, x))


def prog(p, a, b):
    return clamp((p - a) / (b - a)) if b > a else float(p >= a)


def ease_out(t):
    return 1 - (1 - t) ** 3


def ease_io(t):
    return 3 * t * t - 2 * t * t * t


def ease_back(t):
    c1 = 1.70158
    c3 = c1 + 1
    return 1 + c3 * (t - 1) ** 3 + c1 * (t - 1) ** 2 if 0 < t < 1 else clamp(t)


def lerp(a, b, t):
    return a + (b - a) * t


def shade(c, f):
    return tuple(max(0, min(255, int(v * f))) for v in c[:3])


def lum(c):
    return 0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]


def ink_for(c):
    return (25, 30, 55) if lum(c) > 150 else (255, 255, 255)


@lru_cache(maxsize=None)
def _font(path, size):
    return ImageFont.truetype(path, size)


def font(size, text=""):
    paths = _FONTS
    if any("\u0900" <= ch <= "\u097f" for ch in text):
        paths = _DEVA + _FONTS
    for p in paths:
        if os.path.exists(p):
            return _font(p, max(8, int(size)))
    return ImageFont.load_default()


# ---------------------------------------------------------------- canvas
class Ctx:
    """Drawing surface. All coordinates are in normal (1x) pixels; scaling is handled here."""

    def __init__(self, W, H, theme, bg):
        self.W, self.H, self.th = W, H, theme
        self.u = min(W, H)
        self.portrait = H > W
        self.img = bg
        self.d = ImageDraw.Draw(self.img, "RGBA")
        self.t = 0.0

    def A(self, i):
        return self.th["accents"][i % len(self.th["accents"])]

    def rect(self, x0, y0, x1, y1, fill):
        self.d.rectangle([x0 * S, y0 * S, x1 * S, y1 * S], fill=fill)

    def rrect(self, x0, y0, x1, y1, r, fill, outline=None, width=1):
        self.d.rounded_rectangle([x0 * S, y0 * S, x1 * S, y1 * S], radius=r * S, fill=fill,
                                 outline=outline, width=int(width * S))

    def circle(self, x, y, r, fill=None, outline=None, width=1):
        self.d.ellipse([(x - r) * S, (y - r) * S, (x + r) * S, (y + r) * S], fill=fill,
                       outline=outline, width=int(width * S))

    def line(self, pts, fill, width):
        self.d.line([(x * S, y * S) for x, y in pts], fill=fill, width=max(1, int(width * S)),
                    joint="curve")

    def poly(self, pts, fill):
        self.d.polygon([(x * S, y * S) for x, y in pts], fill=fill)

    def glow(self, x, y, r, color):
        for k, a in ((2.4, 22), (1.7, 40), (1.2, 70)):
            self.circle(x, y, r * k, fill=color[:3] + (a,))
        self.circle(x, y, r, fill=color[:3] + (255,))

    def pglow(self, x, y, r, color, a=1.0):
        """Glowing particle (bloom + hot core)."""
        for k, al in ((2.6, 26), (1.8, 50), (1.25, 90)):
            self.circle(x, y, r * k, fill=color[:3] + (int(al * a),))
        self.circle(x, y, r, fill=color[:3] + (int(255 * a),))
        self.circle(x - r * 0.25, y - r * 0.25, r * 0.45, fill=(255, 255, 235, int(200 * a)))

    def tile(self, cx, cy, w, h, color, scale=1.0, shadow=True):
        """Chunky bevelled block (the 'chocolate bar' look)."""
        w, h = w * scale, h * scale
        if w < 2 or h < 2:
            return
        x0, y0, x1, y1 = cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2
        b = min(w, h) * 0.15
        if shadow:
            o = self.u * 0.012
            self.rect(x0 + o, y0 + o, x1 + o * 1.6, y1 + o * 1.6, (0, 0, 20, 60))
        self.rect(x0, y0, x1, y1, shade(color, 0.9))
        self.poly([(x0, y0), (x1, y0), (x1 - b, y0 + b), (x0 + b, y0 + b)], shade(color, 1.28))
        self.poly([(x0, y0), (x0 + b, y0 + b), (x0 + b, y1 - b), (x0, y1)], shade(color, 1.1))
        self.poly([(x1, y0), (x1, y1), (x1 - b, y1 - b), (x1 - b, y0 + b)], shade(color, 0.78))
        self.poly([(x0, y1), (x0 + b, y1 - b), (x1 - b, y1 - b), (x1, y1)], shade(color, 0.62))
        self.rect(x0 + b, y0 + b, x1 - b, y1 - b, color)

    def text(self, x, y, txt, size, fill=(255, 255, 255), maxw=None, maxlines=2, stroke=True):
        txt = str(txt)
        sz = size * S
        words = txt.split()
        while True:
            f = font(sz, txt)
            lines, cur = [], ""
            for w in words:
                trial = (cur + " " + w).strip()
                if not cur or self.d.textlength(trial, font=f) <= (maxw or 1e9) * S:
                    cur = trial
                else:
                    lines.append(cur)
                    cur = w
            lines.append(cur)
            widest = max(self.d.textlength(l, font=f) for l in lines)
            if (len(lines) <= maxlines and (not maxw or widest <= maxw * S)) or sz < 12 * S:
                break
            sz *= 0.92
        sw = max(1, int(sz * 0.07)) if stroke else 0
        sf = (0, 0, 30, 200) if lum(fill) > 140 else (255, 255, 255, 200)
        self.d.multiline_text((x * S, y * S), "\n".join(lines), font=f, fill=fill, anchor="mm",
                              align="center", spacing=sz * 0.18, stroke_width=sw, stroke_fill=sf)

    def result(self):
        return self.img.reduce(S).convert("RGB")


def _studio_bg(W, H, theme):
    """Dark product-shot studio: warm light wall fading into a black floor, with a soft vignette."""
    BW, BH = W * S, H * S
    g = Image.linear_gradient("L").resize((BW, BH)).point(lambda v: min(255, int(max(0, v - 70) * 255 / 150)))
    img = Image.composite(Image.new("RGB", (BW, BH), theme["bot"]), Image.new("RGB", (BW, BH), theme["top"]), g)
    rg = Image.radial_gradient("L").resize((BW, BH)).point(lambda v: int(v * 0.75))
    img = Image.composite(Image.new("RGB", (BW, BH), (4, 5, 8)), img, rg)
    if theme.get("stars"):                      # night-sky stars + a warm lamp glow (Ramayana look)
        import random
        from PIL import ImageDraw, ImageFilter
        rnd = random.Random(7)
        layer = Image.new("RGBA", (BW, BH), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        for _ in range(int(60 * BW / 1080 / S * 1.6) + 40):
            x, y = rnd.random() * BW, rnd.random() ** 1.6 * BH * 0.55
            r = rnd.choice((1, 1, 2, 3)) * S * 0.6
            d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 238, 190, rnd.randint(90, 230)))
        glow = Image.new("RGBA", (BW, BH), (0, 0, 0, 0))
        ImageDraw.Draw(glow).ellipse([BW * 0.1, BH * 0.62, BW * 0.9, BH * 1.05], fill=(255, 150, 60, 70))
        glow = glow.filter(ImageFilter.GaussianBlur(BW * 0.06))
        img = Image.alpha_composite(Image.alpha_composite(img.convert("RGBA"), glow), layer).convert("RGB")
    return img


def dust(c, t):
    """Slow floating dust / bokeh specks."""
    for k in range(30):
        fx, fy = (k * 0.61803) % 1, (k * 0.37 + 0.13) % 1
        x = (fx + 0.02 * math.sin(t * 0.4 + k)) * c.W
        y = ((fy - t * 0.012 * (1 + k % 3)) % 1) * c.H
        r = c.u * (0.0015 + 0.004 * ((k * 7) % 5) / 5)
        c.circle(x, y, r, fill=(255, 245, 220, 26 + (k % 4) * 8))


def make_bg(W, H, theme):
    """Gradient + grid, bigger than the frame by one cell so it can drift."""
    if theme.get("studio"):
        return _studio_bg(W, H, theme), 0
    cell = int(min(W, H) / 12) * S
    BW, BH = W * S + cell, H * S + cell
    g = Image.linear_gradient("L").resize((BW, BH))
    top = Image.new("RGB", (BW, BH), theme["top"])
    bot = Image.new("RGB", (BW, BH), theme["bot"])
    img = Image.composite(bot, top, g)
    d = ImageDraw.Draw(img, "RGBA")
    for x in range(0, BW, cell):
        d.line([(x, 0), (x, BH)], fill=(255, 255, 255, 34), width=S)
    for y in range(0, BH, cell):
        d.line([(0, y), (BW, y)], fill=(255, 255, 255, 34), width=S)
    return img, cell


# ---------------------------------------------------------------- templates
# Every template: fn(ctx, spec, p)  with p = progress 0..1 through the scene.
def t_blocks(c, sp, p):
    """A bar of tiles is cut with a knife, the halves slide and re-join shifted (the reference trick)."""
    W, H, u = c.W, c.H, c.u
    cols, rows = (4, 5) if c.portrait else (6, 4)
    cx, cy = W / 2, H * (0.40 if c.portrait else 0.43)
    tw = min(W * 0.84 / (cols + 1), H * 0.50 / rows)
    cut = rows // 2
    gx0, gx1 = cx - cols * tw / 2, cx + cols * tw / 2
    ycut = cy - rows * tw / 2 + cut * tw
    kx = lerp(gx0 - tw, gx1 + tw * 1.4, ease_io(prog(p, 0.20, 0.42)))
    s1 = ease_io(prog(p, 0.44, 0.58))
    s2 = ease_io(prog(p, 0.66, 0.84))
    dxA = -0.9 * tw * s1 + 0.4 * tw * s2
    dy = 0.35 * tw * s1 * (1 - s2)
    order = [(r, k) for r in range(rows) for k in range(cols)]
    order.sort(key=lambda rk: -rk[0] if rk[0] >= cut else rk[0])
    for r, k in order:
        bx = gx0 + (k + 0.5) * tw
        by = cy - rows * tw / 2 + (r + 0.5) * tw
        a = 0.02 + (r + k) * 0.012
        pop = ease_back(prog(p, a, a + 0.12))
        top = r < cut
        swept = bx < kx and p > 0.2
        col = c.A(1) if (not top and swept) else c.A(0)
        x = bx + (dxA if top else -dxA)
        y = by + (-dy if top else dy)
        c.tile(x, y, tw * 0.96, tw * 0.96, col, scale=pop)
    if 0.2 < p < 0.46:
        L, bh = u * 0.55, u * 0.06
        c.poly([(kx + 4, ycut + 10), (kx - L * 0.9, ycut - bh + 14), (kx - L, ycut - bh + 14),
                (kx - L, ycut + 14)], (0, 0, 20, 60))
        c.poly([(kx, ycut), (kx - L * 0.9, ycut - bh), (kx - L, ycut - bh), (kx - L, ycut)],
               (214, 220, 230, 255))
        c.poly([(kx, ycut), (kx - L * 0.9, ycut - bh * 0.35), (kx - L, ycut - bh * 0.35),
                (kx - L, ycut)], (160, 168, 184, 255))
        c.rrect(kx - L - u * 0.22, ycut - bh * 0.9, kx - L, ycut + bh * 0.1, u * 0.015,
                (45, 48, 60, 255))
    if sp.get("text"):
        c.text(W / 2, H * 0.80, sp["text"], u * 0.055, maxw=W * 0.86)


def t_flow(c, sp, p):
    """Labelled steps joined by arrows; a glowing packet travels through them."""
    W, H, u = c.W, c.H, c.u
    steps = sp["steps"][:5]
    n = len(steps)
    if c.portrait:
        pts = [(W / 2, lerp(H * 0.26, H * 0.57, i / max(n - 1, 1))) for i in range(n)]
        nw, nh = W * 0.62, min(H * 0.095, (H * 0.30) / n)
    else:
        pts = [(lerp(W * 0.15, W * 0.85, i / max(n - 1, 1)), H * 0.5) for i in range(n)]
        nw, nh = min(W * 0.72 / n, W * 0.2), H * 0.26
    s = prog(p, 0.10, 0.95) * (n - 1)
    for i in range(n - 1):
        g = ease_out(prog(p, 0.10 + i * 0.85 / n, 0.10 + (i + 0.8) * 0.85 / n))
        (x0, y0), (x1, y1) = pts[i], pts[i + 1]
        if c.portrait:
            a, b = (x0, y0 + nh / 2), (x1, y1 - nh / 2)
        else:
            a, b = (x0 + nw / 2, y0), (x1 - nw / 2, y1)
        e = (lerp(a[0], b[0], g), lerp(a[1], b[1], g))
        c.line([a, e], (255, 255, 255, 235), u * 0.012)
        if g > 0.97:
            ax, ay = (0, 1) if c.portrait else (1, 0)
            q = u * 0.03
            c.poly([(b[0], b[1]), (b[0] - ax * q + ay * q * 0.8, b[1] - ay * q + ax * q * 0.8),
                    (b[0] - ax * q - ay * q * 0.8, b[1] - ay * q - ax * q * 0.8)], (255, 255, 255, 235))
    for i, (x, y) in enumerate(pts):
        appear = ease_back(prog(p, 0.04 + i * 0.85 / n - 0.06 * (i > 0), 0.04 + i * 0.85 / n + 0.1))
        pulse = max(0.0, 1 - abs(s - i)) if p > 0.1 else 0
        col = c.A(0) if i % 2 == 0 else c.A(1)
        c.tile(x, y, nw, nh, col, scale=appear * (1 + 0.07 * pulse))
        if appear > 0.6:
            c.text(x, y, steps[i], nh * (0.2 if not c.portrait else 0.32), fill=ink_for(col),
                   maxw=nw * 0.86, maxlines=3)
            r = u * 0.032
            bx, by = x - nw / 2, y - nh / 2
            c.circle(bx, by, r, fill=(255, 255, 255, 255), outline=(20, 30, 60, 255), width=u * 0.004)
            c.text(bx, by, str(i + 1), r * 1.3, fill=(20, 30, 60), stroke=False)
    if p > 0.1 and s < n - 1 + 0.01:
        i = min(int(s), n - 2)
        f = s - i
        (x0, y0), (x1, y1) = pts[i], pts[i + 1]
        c.glow(lerp(x0, x1, f), lerp(y0, y1, f), u * 0.022, (255, 235, 120))


def t_bars(c, sp, p):
    """Bars that grow with counting numbers (comparisons)."""
    W, H, u = c.W, c.H, c.u
    items = sp["items"][:5]
    n = len(items)
    vmax = max(i["value"] for i in items) or 1
    base_y = H * (0.56 if c.portrait else 0.66)
    maxh = H * (0.30 if c.portrait else 0.42)
    areaw = W * 0.8
    bw = areaw / (n * 1.5)
    unit = sp.get("unit", "")
    c.line([(W * 0.08, base_y), (W * 0.92, base_y)], (255, 255, 255, 230), u * 0.008)
    for i, it in enumerate(items):
        x = W * 0.1 + areaw * (i + 0.5) / n
        g = ease_out(prog(p, 0.08 + i * 0.09, 0.55 + i * 0.09))
        h = maxh * it["value"] / vmax * g
        c.tile(x, base_y - h / 2, bw, h, c.A(i), shadow=h > 4)
        if g > 0.02:
            v = it["value"] * g
            txt = f"{v:,.0f}" if abs(it["value"]) >= 100 or float(it["value"]).is_integer() else f"{v:.1f}"
            c.text(x, base_y - h - u * 0.045, txt + unit, u * 0.05, maxw=bw * 1.6, maxlines=1)
        c.text(x, base_y + u * 0.07, it["label"], u * 0.045, maxw=areaw / n * 0.95)
    if sp.get("text"):
        c.text(W / 2, H * 0.80, sp["text"], u * 0.05, maxw=W * 0.86)


def t_orbit(c, sp, p):
    """Things orbiting a centre (space, atoms, satellites...)."""
    W, H, u = c.W, c.H, c.u
    cx, cy = W / 2, H * 0.50
    items = sp["items"][:5]
    n = len(items)
    rx0 = (W * 0.40) if c.portrait else (W * 0.40)
    ry_k = 0.55 if c.portrait else 0.36
    bodies = []
    for i, name in enumerate(items):
        rx = rx0 * (0.55 + 0.45 * (i + 1) / n)
        ry = rx * ry_k
        c.d.ellipse([(cx - rx) * S, (cy - ry) * S, (cx + rx) * S, (cy + ry) * S],
                    outline=(255, 255, 255, 110), width=S * 2)
        sp_ = 1.0 + 0.35 * (n - i)
        ang = 2 * math.pi * (p * sp_ * 0.9) + i * 2.1
        bodies.append((math.sin(ang), i, name, rx, ry, ang))
    appear = ease_back(prog(p, 0.0, 0.18))

    def draw_body(b):
        depth, i, name, rx, ry, ang = b
        d01 = (depth + 1) / 2
        r = u * (0.03 + 0.022 * d01)
        for k in range(1, 7):
            a2 = ang - k * 0.07 * (1.0 + 0.0)
            c.circle(cx + rx * math.cos(a2), cy + ry * math.sin(a2), r * (1 - k * 0.1),
                     fill=c.A(i + 1)[:3] + (int(90 - k * 12),))
        x, y = cx + rx * math.cos(ang), cy + ry * math.sin(ang)
        c.circle(x + r * 0.2, y + r * 0.25, r, fill=(0, 0, 20, 60))
        c.circle(x, y, r, fill=shade(c.A(i + 1), 0.9) + (255,))
        c.circle(x - r * 0.3, y - r * 0.3, r * 0.45, fill=(255, 255, 255, 120))
        c.text(x, y + r + u * 0.032, name, u * 0.036, maxw=u * 0.28, maxlines=1)

    for b in sorted(bodies):
        if b[0] < 0:
            draw_body(b)
    R = u * 0.115 * appear
    c.circle(cx, cy, R * 1.0, fill=shade(c.A(1), 0.75) + (255,))
    c.circle(cx - R * 0.08, cy - R * 0.1, R * 0.82, fill=c.A(1) + (255,))
    c.circle(cx - R * 0.28, cy - R * 0.3, R * 0.38, fill=(255, 255, 255, 110))
    if appear > 0.7:
        c.text(cx, cy + R + u * 0.05, sp.get("center", ""), u * 0.05, maxw=W * 0.5, maxlines=1)
    for b in sorted(bodies):
        if b[0] >= 0:
            draw_body(b)


def t_wave(c, sp, p):
    """Moving waves (sound, light, signals, radio)."""
    W, H, u = c.W, c.H, c.u
    ys = [H * 0.38, H * 0.52, H * 0.66] if not c.portrait else [H * 0.27, H * 0.40, H * 0.53]
    ks = [2.0, 3.0, 4.5]
    front = ease_io(prog(p, 0.04, 0.45))
    x0, x1 = W * 0.08, W * 0.92
    ph = p * 14
    for i, (y0, k) in enumerate(zip(ys, ks)):
        amp = u * (0.075 - 0.012 * i)
        pts = []
        N = 120
        for j in range(N + 1):
            f = j / N
            if f > front:
                break
            pts.append((lerp(x0, x1, f), y0 + amp * math.sin(2 * math.pi * k * f - ph * (1 + i * 0.3))))
        c.line([(x0, y0), (x1, y0)], (255, 255, 255, 70), u * 0.004)
        if len(pts) > 1:
            c.line([(x + 0, y + u * 0.01) for x, y in pts], (0, 0, 30, 60), u * 0.02)
            c.line(pts, c.A(i) if i != 0 else c.A(1), u * 0.02)
            c.glow(pts[-1][0], pts[-1][1], u * 0.017, (255, 255, 255))
    if sp.get("text"):
        c.text(W / 2, H * 0.78, sp["text"], u * 0.055, maxw=W * 0.86)


def t_counter(c, sp, p):
    """Big number counting up inside a progress ring."""
    W, H, u = c.W, c.H, c.u
    cx, cy, R = W / 2, H * 0.42, u * 0.27
    e = ease_out(prog(p, 0.08, 0.7))
    val = sp["value"] * e
    box = [(cx - R) * S, (cy - R) * S, (cx + R) * S, (cy + R) * S]
    appear = ease_back(prog(p, 0.0, 0.15))
    c.circle(cx, cy, R * 1.06 * appear, fill=(0, 0, 30, 70))
    c.d.arc(box, 0, 360, fill=(255, 255, 255, 80), width=int(u * 0.045 * S))
    c.d.arc(box, -90, -90 + 360 * e, fill=c.A(1) + (255,), width=int(u * 0.045 * S))
    big = abs(sp["value"]) >= 1000 or float(sp["value"]).is_integer()
    txt = f"{val:,.0f}" if big else f"{val:.1f}"
    c.text(cx, cy - (u * 0.02 if sp.get("unit") else 0), txt, u * 0.14 * appear, maxw=R * 1.6, maxlines=1)
    if sp.get("unit"):
        c.text(cx, cy + u * 0.1, sp["unit"], u * 0.05, maxw=R * 1.5, maxlines=1)
    if sp.get("label"):
        c.text(W / 2, cy + R + u * 0.09, sp["label"], u * 0.055, maxw=W * 0.86)


def t_cycle(c, sp, p):
    """Steps arranged in a loop (water cycle, feedback loops, routines)."""
    W, H, u = c.W, c.H, c.u
    steps = sp["steps"][:6]
    n = len(steps)
    cx, cy = W / 2, H * 0.46
    R = W * 0.27 if c.portrait else u * 0.27
    nw = W * 0.30 if c.portrait else u * 0.27
    nh = nw * 0.46
    step = 360 / n
    gap = 17
    for i in range(n):
        g = prog(p, 0.1 + i * 0.1, 0.1 + i * 0.1 + 0.12)
        a0, a1 = -90 + i * step + gap, -90 + (i + 1) * step - gap
        if g > 0:
            c.d.arc([(cx - R) * S, (cy - R) * S, (cx + R) * S, (cy + R) * S], a0, lerp(a0, a1, g),
                    fill=(255, 255, 255, 235), width=int(u * 0.012 * S))
        if g >= 0.99:
            t = math.radians(a1)
            px, py = cx + R * math.cos(t), cy + R * math.sin(t)
            tx, ty = -math.sin(t), math.cos(t)
            nx, ny = math.cos(t), math.sin(t)
            q = u * 0.028
            c.poly([(px + tx * q, py + ty * q), (px - nx * q * 0.8, py - ny * q * 0.8),
                    (px + nx * q * 0.8, py + ny * q * 0.8)], (255, 255, 255, 240))
    active = (p * n * 1.5) % n
    for i in range(n):
        t = math.radians(-90 + i * step)
        x, y = cx + R * math.cos(t), cy + R * math.sin(t)
        ap = ease_back(prog(p, 0.05 + i * 0.1, 0.2 + i * 0.1))
        near = max(0.0, 1 - min(abs(active - i), n - abs(active - i)))
        col = c.A(i)
        c.tile(x, y, nw, nh, col, scale=ap * (1 + 0.1 * near))
        if ap > 0.6:
            c.text(x, y, steps[i], nh * 0.27, fill=ink_for(col), maxw=nw * 0.86, maxlines=2)
    if sp.get("text"):
        c.text(cx, cy, sp["text"], u * 0.045, maxw=R * 0.62, maxlines=3)



def _hash(k, s=0):
    x = math.sin(k * 12.9898 + s * 78.233 + 0.5) * 43758.5453
    return x - math.floor(x)


def t_particles(c, sp, p):
    """Glass cage full of glowing particles + a plaque with a counting number (electrons, atoms, data...)."""
    W, H, u, t = c.W, c.H, c.u, c.t
    mode = sp["mode"]
    bw = W * 0.80 if c.portrait else W * 0.44
    bh = bw * (0.62 if c.portrait else 0.58)
    cx, cy = W / 2, H * (0.44 if c.portrait else 0.55)
    x0, x1, y0, y1 = cx - bw / 2, cx + bw / 2, cy - bh / 2, cy + bh / 2
    dx, dy = bw * 0.06, -bw * 0.045
    heat = prog(p, 0.1, 0.9) if mode == "heat" else 0.0
    comp = ease_io(prog(p, 0.3, 0.7)) * 0.5 if mode == "pressure" else 0.0
    steel = c.A(0)
    c.d.ellipse([(cx - bw * 0.75) * S, (y1 + bh * 0.05) * S, (cx + bw * 0.75) * S, (y1 + bh * 0.42) * S],
                fill=(0, 0, 0, 90))
    slab_h = bh * 0.22
    c.tile(cx, y1 + slab_h * 0.35, bw * 1.28, slab_h, steel)
    pw = bw * 0.075
    for sx in (-1, 1):
        c.tile(cx + sx * (bw / 2 + pw * 0.9), cy - bh * 0.02, pw, bh * 1.12, shade(steel, 0.85))
    # glass: back + side + top faces
    c.rect(x0 + dx, y0 + dy, x1 + dx, y1 + dy, (190, 225, 235, 16))
    c.poly([(x1, y0), (x1, y1), (x1 + dx, y1 + dy), (x1 + dx, y0 + dy)], (150, 190, 205, 30))
    c.poly([(x0, y0), (x1, y0), (x1 + dx, y0 + dy), (x0 + dx, y0 + dy)], (220, 245, 250, 40))
    # particles
    n = 90 if c.portrait else 110
    xa, xb = x0 + bw * 0.05, x1 - bw * 0.05
    floor = y1 - bh * 0.07
    lid_h = bh * 0.34
    lid_bottom = y0 + comp * bh * 0.55
    ytop = floor - bh * 0.55 if mode == "fill" else max(lid_bottom + bh * 0.05, y0 + bh * 0.06)
    amp = u * 0.004 * (1 + 3 * heat + 6 * comp)
    col = (255, 238 - int(120 * heat), 70 - int(40 * heat))
    for k in range(n):
        rx, ry, rz = _hash(k, 1), _hash(k, 2), _hash(k, 3)
        r = bw * 0.015 * (0.85 + 0.3 * rz)
        bx = lerp(xa, xb, rx)
        by = floor - (floor - ytop) * (ry ** (1.3 if mode == "fill" else 1.0))
        alpha = 1.0
        if mode == "fill":
            a0 = 0.04 + 0.55 * k / n
            r *= ease_back(prog(p, a0, a0 + 0.08))
        elif mode == "leak":
            te = 0.35 + 0.5 * _hash(k, 4)
            esc = prog(p, te, te + 0.25)
            by += esc * esc * bh * 1.3
            alpha = 1 - esc
        elif mode == "flow":
            bx = xa + ((rx + p * 0.9 * (0.6 + 0.8 * _hash(k, 5))) % 1.0) * (xb - xa)
            by = lerp(y0 + bh * 0.3, y1 - bh * 0.3, ry) + math.sin(bx * 0.02 + k) * bh * 0.05
        if r < 0.5 or alpha <= 0.02:
            continue
        x = bx + amp * math.sin(t * (5 + k % 7) + k * 1.7) + dx * rz * 0.7
        y = by + amp * math.cos(t * (4 + k % 5) + k * 2.3) + dy * rz * 0.7
        c.pglow(x, y, r, col, alpha)
    # glass: front face + edges + glint
    c.rect(x0, y0, x1, y1, (200, 235, 245, 24))
    for pts in ([(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)],
                [(x0, y0), (x0 + dx, y0 + dy), (x1 + dx, y0 + dy), (x1, y0)],
                [(x1 + dx, y0 + dy), (x1 + dx, y1 + dy), (x1, y1)]):
        c.line(pts, (225, 245, 250, 120), u * 0.004)
    c.poly([(x0 + bw * 0.08, y0), (x0 + bw * 0.2, y0), (x0 + bw * 0.1, y1), (x0, y1)], (255, 255, 255, 14))
    # lid with plaque
    lid_cy = lid_bottom - lid_h / 2
    c.tile(cx, lid_cy - lid_h * 0.62, bw * 0.12, lid_h * 0.3, shade(steel, 1.1))
    c.tile(cx, lid_cy, bw * 1.06, lid_h, shade(steel, 1.15))
    pw_, ph_ = bw * 0.56, lid_h * 0.66
    c.rrect(cx - pw_ / 2, lid_cy - ph_ / 2, cx + pw_ / 2, lid_cy + ph_ / 2, u * 0.008, (214, 218, 224, 255),
            outline=(60, 64, 72, 255), width=u * 0.004)
    if sp.get("value") is not None:
        v0, v = sp["value_from"], sp["value"]
        shown = lerp(v0, v, ease_io(prog(p, 0.12, 0.85)))
        big = f"{shown:,.0f}" if abs(v) >= 10 or float(v).is_integer() else f"{shown:.1f}"
        main = big + (" " + sp["unit"] if sp["unit"] else "")
        sub = sp["label"]
    else:
        main, sub = sp["label"], ""
    if main:
        c.text(cx, lid_cy - (ph_ * 0.08 if sub else 0), main, ph_ * (0.56 if sub else 0.66),
               fill=(30, 34, 42), maxw=pw_ * 0.9, maxlines=1, stroke=False)
    if sub:
        c.text(cx, lid_cy + ph_ * 0.3, sub, ph_ * 0.2, fill=(60, 66, 78), maxw=pw_ * 0.9, maxlines=1,
               stroke=False)


def t_layers(c, sp, p):
    """Stacked lattice of glass cells with glowing bits that light up under a scanning sweep."""
    W, H, u = c.W, c.H, c.u
    cols, rows, L = (4, 4, 3) if c.portrait else (7, 3, 3)
    cs = min(W * 0.92 / (cols + L * 0.55), H * 0.64 / (rows + L * 0.62))
    ox, oy = cs * 0.55, -cs * 0.62
    tw, th = cols * cs + (L - 1) * ox, rows * cs + (L - 1) * -oy
    xs, ys = W / 2 - tw / 2, H * (0.46 if c.portrait else 0.57) - th / 2 + (L - 1) * -oy
    scan = prog(p, 0.15, 0.92) * (cols + L)
    thresh = 0.2 + 0.5 * prog(p, 0.2, 0.85)
    g, d2x, d2y = cs * 0.07, cs * 0.2, cs * 0.15
    for layer in range(L - 1, -1, -1):
        lx, ly = xs + layer * ox, ys + layer * oy
        for r in range(rows):
            for k in range(cols):
                x, y = lx + k * cs, ly + r * cs
                a0 = 0.02 + (L - 1 - layer) * 0.04 + (r + k) * 0.012
                pop = ease_out(prog(p, a0, a0 + 0.12))
                if pop <= 0.02:
                    continue
                al = pop
                c.rect(x + g, y + g, x + cs - g, y + cs - g, (190, 225, 235, int(26 * al)))
                c.poly([(x + g, y + g), (x + cs - g, y + g), (x + cs - g + d2x, y + g - d2y),
                        (x + g + d2x, y + g - d2y)], (225, 245, 250, int(40 * al)))
                c.poly([(x + cs - g, y + g), (x + cs - g, y + cs - g), (x + cs - g + d2x, y + cs - g - d2y),
                        (x + cs - g + d2x, y + g - d2y)], (150, 190, 205, int(30 * al)))
                c.line([(x + g, y + g), (x + cs - g, y + g), (x + cs - g, y + cs - g), (x + g, y + cs - g),
                        (x + g, y + g)], (225, 245, 250, int(110 * al)), u * 0.003)
                lit = _hash(k + r * 11 + layer * 37, 7) < thresh
                hit = max(0.0, 1 - abs((k + layer) - scan) / 1.2)
                if lit or hit > 0:
                    c.pglow(x + cs / 2 + d2x * 0.4, y + cs / 2 - d2y * 0.4, cs * (0.12 + 0.05 * hit),
                            (255, 238, 70) if hit < 0.2 else (255, 250, 130), al)
    if sp.get("label"):
        c.tile(W / 2, H * (0.21 if c.portrait else 0.2), W * (0.58 if c.portrait else 0.3), u * 0.09, c.A(0))
        c.text(W / 2, H * (0.21 if c.portrait else 0.2), sp["label"], u * 0.045, maxw=W * 0.5, maxlines=1)


def t_chip(c, sp, p):
    """Circuit board with a processor die; glowing pulses run along the copper traces."""
    W, H, u = c.W, c.H, c.u
    size = min(W * 0.78, H * (0.44 if c.portrait else 0.62))
    cx, cy = W / 2, H * (0.43 if c.portrait else 0.55)
    appear = ease_back(prog(p, 0.0, 0.18))
    c.tile(cx, cy + size * 0.03, size * appear, size * appear, (14, 60, 44), shadow=True)
    c.tile(cx, cy, size * appear, size * appear, (26, 112, 80), shadow=False)
    if appear < 0.9:
        return
    half = size / 2
    die = size * 0.40
    lanes = 5
    traces = []
    for side in range(4):
        for i in range(lanes):
            off = (i - (lanes - 1) / 2) * die * 0.19
            if side == 0:    # top
                pts = [(cx + off, cy - die / 2), (cx + off, cy - half * 0.62), (cx + off * 1.7, cy - half * 0.5),
                       (cx + off * 1.7, cy - half * 0.97)]
            elif side == 1:  # right
                pts = [(cx + die / 2, cy + off), (cx + half * 0.62, cy + off), (cx + half * 0.5 + 0, cy + off * 1.7),
                       (cx + half * 0.97, cy + off * 1.7)]
            elif side == 2:  # bottom
                pts = [(cx + off, cy + die / 2), (cx + off, cy + half * 0.62), (cx + off * 1.7, cy + half * 0.5),
                       (cx + off * 1.7, cy + half * 0.97)]
            else:            # left
                pts = [(cx - die / 2, cy + off), (cx - half * 0.62, cy + off), (cx - half * 0.5, cy + off * 1.7),
                       (cx - half * 0.97, cy + off * 1.7)]
            traces.append(pts)
            c.line(pts, (225, 170, 70, 170), u * 0.006)
            ex, ey = pts[-1]
            c.rect(ex - u * 0.01, ey - u * 0.01, ex + u * 0.01, ey + u * 0.01, (235, 200, 90, 255))
    c.tile(cx, cy, die, die, (24, 30, 48))
    for gi in range(1, 4):
        q = -die / 2 + die * gi / 4
        c.line([(cx + q, cy - die * 0.38), (cx + q, cy + die * 0.38)], (80, 120, 170, 90), u * 0.003)
        c.line([(cx - die * 0.38, cy + q), (cx + die * 0.38, cy + q)], (80, 120, 170, 90), u * 0.003)
    for gx in range(4):
        for gy in range(4):
            if _hash(gx * 4 + gy, 9 + int(p * 6)) < 0.35 * prog(p, 0.2, 0.7):
                cc = (cx - die * 0.375 + gx * die * 0.25, cy - die * 0.375 + gy * die * 0.25)
                c.rect(cc[0] - die * 0.05, cc[1] - die * 0.05, cc[0] + die * 0.05, cc[1] + die * 0.05,
                       (255, 235, 90, 200))
    for ti, pts in enumerate(traces):
        seg = [math.dist(pts[i], pts[i + 1]) for i in range(3)]
        tot = sum(seg)
        for ph in (0.0, 0.5):
            s = ((c.t * 0.45 + ti * 0.137 + ph) % 1.0) * tot
            if ti % 2:
                s = tot - s
            for i in range(3):
                if s <= seg[i]:
                    f = s / seg[i]
                    c.pglow(lerp(pts[i][0], pts[i + 1][0], f), lerp(pts[i][1], pts[i + 1][1], f), u * 0.009,
                            (255, 238, 70), 0.95)
                    break
                s -= seg[i]
    if sp.get("label"):
        c.text(cx, cy, sp["label"], die * 0.22, maxw=die * 0.85, maxlines=1)


def t_kinetic(c, sp, p):
    """Motion-design typography: key words slam in one after another, the last one gets a yellow marker box."""
    W, H, u = c.W, c.H, c.u
    words = sp["words"]
    n = len(words)
    if c.portrait:                      # stay above the caption band (captions sit at ~70% of the height)
        top, bot = H * 0.21, H * 0.62
    else:
        top, bot = H * 0.2, H * 0.74                  # captions start at ~84% of the height
    step = min(u * 0.2, (bot - top) / n)
    cy0 = (top + bot) / 2
    for i, w in enumerate(words):
        s0 = 0.06 + i * 0.6 / n
        a = ease_back(prog(p, s0, s0 + 0.14))
        if a <= 0.02:
            continue
        y = cy0 + (i - (n - 1) / 2) * step
        size = min(u * 0.14, step * 0.8) * a
        f = font(size * S, w)
        tw = min(c.d.textlength(w, font=f) / S, W * 0.88)
        if i == n - 1:
            wipe = ease_out(prog(p, s0 + 0.1, s0 + 0.3))
            c.rrect(W / 2 - tw / 2 - u * 0.03, y - size * 0.62, W / 2 - tw / 2 - u * 0.03 + (tw + u * 0.06) * wipe,
                    y + size * 0.62, u * 0.012, (250, 226, 50, 255))
            if wipe > 0.8:
                c.text(W / 2, y, w, size, fill=(20, 22, 28), maxw=W * 0.88, maxlines=1, stroke=False)
            else:
                c.text(W / 2, y, w, size, maxw=W * 0.88, maxlines=1)
        else:
            c.text(W / 2 + (1 - a) * u * 0.1, y, w, size, maxw=W * 0.88, maxlines=1)


def t_story(c, sp, p):
    """Library objects acting out the narration (see scene_engine.py)."""
    import scene_engine
    scene_engine.draw(c, sp["prep"], c.t, S)


TEMPLATES = {"story": t_story, "blocks": t_blocks, "flow": t_flow, "bars": t_bars, "orbit": t_orbit,
             "wave": t_wave, "counter": t_counter, "cycle": t_cycle,
             "particles": t_particles, "layers": t_layers, "chip": t_chip, "kinetic": t_kinetic}
TYPES_HELP = "blocks, flow, bars, orbit, wave, counter, cycle, particles, layers, chip, kinetic"


# ---------------------------------------------------------------- spec cleanup
def _strs(v, limit=22):
    return [str(x).strip()[:limit] for x in (v or []) if str(x).strip()]


def normalize(vis, scene):
    """Make whatever the LLM returned safe to draw (never raises)."""
    vis = vis if isinstance(vis, dict) else {}
    t = str(vis.get("type", "")).lower()
    if t == "story" and vis.get("prep"):
        return {"type": "story", "prep": vis["prep"], "text": "", "unit": "", "label": "", "center": ""}
    if t not in TEMPLATES or t == "story":
        t = "flow"
    sp = {"type": t, "text": str(vis.get("text") or "")[:60],
          "unit": str(vis.get("unit") or "")[:12], "label": str(vis.get("label") or "")[:60],
          "center": str(vis.get("center") or "")[:20]}
    fallback = _strs((scene.get("on_screen_text") or scene.get("visual_keyword") or "").split(), 14)
    if t in ("flow", "cycle"):
        steps = _strs(vis.get("steps") or vis.get("items"))
        if len(steps) < 3:
            steps = (steps + fallback + ["Start", "Process", "Result"])[:3]
        sp["steps"] = steps
    if t == "orbit":
        items = _strs(vis.get("items") or vis.get("steps"), 14)
        sp["items"] = items if items else ["A", "B", "C"]
        sp["center"] = sp["center"] or (fallback[0] if fallback else "")
    if t == "bars":
        items = []
        for it in vis.get("items") or []:
            try:
                items.append({"label": str(it["label"])[:16], "value": abs(float(it["value"]))})
            except Exception:  # noqa: BLE001
                continue
        if len(items) < 2:
            sp["type"] = "flow"
            sp["steps"] = (fallback + ["Start", "Process", "Result"])[:3]
        else:
            sp["items"] = items
    if t == "counter":
        try:
            sp["value"] = float(vis.get("value"))
        except Exception:  # noqa: BLE001
            sp["type"] = "flow"
            sp["steps"] = (fallback + ["Start", "Process", "Result"])[:3]
    if t == "particles":
        mode = str(vis.get("mode") or "fill").lower()
        sp["mode"] = mode if mode in ("fill", "pressure", "leak", "flow", "heat") else "fill"
        for key, dflt in (("value", None), ("value_from", 0.0)):
            try:
                sp[key] = float(vis.get(key)) if vis.get(key) is not None else dflt
            except Exception:  # noqa: BLE001
                sp[key] = dflt
        sp["label"] = str(vis.get("label") or (fallback[0] if fallback else ""))[:22]
        sp["unit"] = str(vis.get("unit") or "")[:10]
    if t in ("layers", "chip"):
        sp["label"] = str(vis.get("label") or "")[:16]
    if t == "kinetic":
        words = _strs(vis.get("words") or vis.get("steps"), 16)[:5]
        if len(words) < 2:
            words = (words + fallback + ["Think", "Different"])[:3]
        sp["words"] = words
    return sp


def theme_for(title: str):
    try:
        import config
        style = getattr(config, "VISUAL_STYLE", "studio")
    except Exception:  # noqa: BLE001
        style = "studio"
    if style == "ramayana":
        return RAMAYANA
    if style == "studio":
        return STUDIO
    pool = THEMES + [STUDIO] if style == "auto" else THEMES
    return pool[zlib.crc32(title.encode("utf-8")) % len(pool)]


# ---------------------------------------------------------------- renderer
def headline(c, text, t):
    if not text:
        return
    a = ease_back(prog(t, 0.1, 0.65))
    if a <= 0.02:
        return
    size = c.u * 0.058 * a
    f = font(size * S, text)
    tw = min(c.d.textlength(text, font=f) / S, c.W * 0.9)
    pad = c.u * 0.035
    y = c.H * (0.13 if c.portrait else 0.11)
    studio = c.th.get("studio")
    c.rrect(c.W / 2 - tw / 2 - pad, y - size * 0.95, c.W / 2 + tw / 2 + pad, y + size * 0.95,
            size * 0.5, (14, 16, 20, 205) if studio else (255, 255, 255, 235))
    c.text(c.W / 2, y, text, size, fill=(255, 255, 255) if studio else (22, 28, 60), maxw=c.W * 0.9,
           maxlines=1, stroke=False)


def render_scene(vis, scene, duration, audio_path, out_path, W, H, fps, pad, theme, ffmpeg="ffmpeg"):
    """Draw frames and pipe them straight into FFmpeg. Video-only clip when audio_path is None
    (the final edit mixes voice + music itself)."""
    sp = normalize(vis, scene)
    fn = TEMPLATES[sp["type"]]
    bg, cell = make_bg(W, H, theme)
    studio = bool(theme.get("studio"))
    zdir = 1 if zlib.crc32((sp["type"] + str(scene.get("on_screen_text", ""))).encode("utf-8")) % 2 == 0 else -1
    n = int(round(duration * fps))
    cmd = [ffmpeg, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{W}x{H}", "-r", str(fps), "-i", "-"]
    if audio_path:
        cmd += ["-i", str(audio_path), "-map", "0:v:0", "-map", "1:a:0", "-af", f"apad=pad_dur={pad}",
                "-c:a", "aac", "-ar", "44100", "-ac", "2", "-b:a", "128k"]
    cmd += ["-vf", "format=yuv420p", "-t", f"{duration:.3f}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-r", str(fps), str(out_path)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        for f in range(n):
            t = f / fps
            p = f / max(n - 1, 1)
            if studio:
                frame = bg.copy()
            else:
                ox = int((t * cell * 0.25) % cell)
                oy = int((t * cell * 0.12) % cell)
                frame = bg.crop((ox, oy, ox + W * S, oy + H * S))
            c = Ctx(W, H, theme, frame)
            c.t = t
            if studio:
                dust(c, t)
            fn(c, sp, p)
            z = 1 + 0.06 * (ease_io(p) if zdir > 0 else 1 - ease_io(p))      # slow camera push-in / pull-out
            if z > 1.002:
                cw, ch = W * S / z, H * S / z
                x0, y0 = (W * S - cw) * 0.5, (H * S - ch) * 0.45
                c.img = c.img.crop((int(x0), int(y0), int(x0 + cw), int(y0 + ch))).resize((W * S, H * S), Image.BICUBIC)
                c.d = ImageDraw.Draw(c.img, "RGBA")
            headline(c, scene.get("on_screen_text", ""), t)
            proc.stdin.write(c.result().tobytes())
        proc.stdin.close()
        err = proc.stderr.read().decode(errors="replace")
        if proc.wait() != 0:
            raise RuntimeError("ffmpeg failed: " + err[-800:])
    except BrokenPipeError:
        raise RuntimeError("ffmpeg closed early: " + proc.stderr.read().decode(errors="replace")[-800:])
    return out_path


# ---------------------------------------------------------------- 2D animated story backgrounds (hybrid 2D BG + 3D character)
_MOOD_PAL = {
    "daylight": {"sky0": (74, 158, 240), "sky1": (196, 234, 255), "sun": (255, 244, 175), "lit": False},
    "sunset": {"sky0": (146, 56, 126), "sky1": (252, 152, 86), "sun": (255, 210, 120), "lit": True},
    "night": {"sky0": (12, 18, 44), "sky1": (38, 58, 110), "sun": (232, 240, 255), "lit": True},
}


def _env_base_canvas(env: str, mood: str, BW: int, BH: int) -> "Image.Image":
    """Build reusable oversized static 2D scenic layer (sky + architectural/nature midground + ground)."""
    mp = _MOOD_PAL.get(mood, _MOOD_PAL["daylight"])
    g = Image.linear_gradient("L").resize((BW, BH))
    img = Image.composite(Image.new("RGB", (BW, BH), mp["sky1"]), Image.new("RGB", (BW, BH), mp["sky0"]), g).convert("RGBA")
    d = ImageDraw.Draw(img, "RGBA")
    hy = int(BH * 0.67)  # ground horizon aligned below 3D character feet

    if env == "indoor_room":
        wall = (48, 66, 98) if mood == "night" else ((136, 98, 78) if mood == "sunset" else (88, 128, 176))
        floor = (74, 48, 34) if mood == "night" else (138, 94, 58)
        d.rectangle([0, 0, BW, hy], fill=wall + (255,))
        # Window showing live outer sky mood
        wx0, wy0, wx1, wy1 = int(BW * 0.24), int(BH * 0.16), int(BW * 0.76), int(BH * 0.50)
        d.rectangle([wx0 - 12, wy0 - 12, wx1 + 12, wy1 + 12], fill=(54, 38, 28, 255))
        wg = Image.linear_gradient("L").resize((wx1 - wx0, wy1 - wy0))
        wsky = Image.composite(Image.new("RGB", wg.size, mp["sky1"]), Image.new("RGB", wg.size, mp["sky0"]), wg).convert("RGBA")
        img.paste(wsky, (wx0, wy0))
        d.line([(BW // 2, wy0), (BW // 2, wy1)], fill=(54, 38, 28, 255), width=10)
        d.line([(wx0, (wy0 + wy1) // 2), (wx1, (wy0 + wy1) // 2)], fill=(54, 38, 28, 255), width=10)
        # Floor + planks + rug
        d.rectangle([0, hy, BW, BH], fill=floor + (255,))
        for py in range(hy, BH, max(24, BH // 16)):
            d.line([(0, py), (BW, py)], fill=shade(floor, 0.78) + (200,), width=3)
        d.rounded_rectangle([int(BW * 0.18), hy + 18, int(BW * 0.82), int(BH * 0.90)], radius=18, fill=(168, 52, 48, 255), outline=(235, 190, 92, 255), width=6)
        return img

    if env == "tech_lab":
        d.rectangle([0, 0, BW, BH], fill=(14, 20, 36, 255))
        step = max(36, BW // 16)
        for x in range(0, BW, step):
            d.line([(x, 0), (x, hy)], fill=(45, 195, 235, 38), width=2)
        for y in range(0, hy, step):
            d.line([(0, y), (BW, y)], fill=(45, 195, 235, 38), width=2)
        # Lab panels & floor
        d.rectangle([int(BW * 0.08), int(BH * 0.25), int(BW * 0.24), hy], fill=(22, 34, 58, 255), outline=(60, 210, 245, 160), width=3)
        d.rectangle([int(BW * 0.76), int(BH * 0.25), int(BW * 0.92), hy], fill=(22, 34, 58, 255), outline=(60, 210, 245, 160), width=3)
        d.rectangle([0, hy, BW, BH], fill=(20, 28, 44, 255))
        for dx in range(-4, 5):
            d.line([(int(BW * (0.5 + dx * 0.08)), hy), (int(BW * (0.5 + dx * 0.22)), BH)], fill=(55, 215, 245, 95), width=3)
        return img

    # Outdoor sky orb
    sx, sy, sr = int(BW * 0.76), int(BH * 0.20), int(min(BW, BH) * 0.07)
    for k, a in ((2.2, 26), (1.5, 55), (1.0, 255)):
        d.ellipse([sx - sr * k, sy - sr * k, sx + sr * k, sy + sr * k], fill=mp["sun"] + (a,))

    if env == "park_hill":
        d.polygon([(0, hy), (int(BW * 0.25), int(BH * 0.45)), (int(BW * 0.62), hy)], fill=(58, 132, 72, 255))
        d.polygon([(int(BW * 0.38), hy), (int(BW * 0.78), int(BH * 0.42)), (BW, hy)], fill=(48, 118, 62, 255))
        for tx, tw in ((0.14, 0.08), (0.30, 0.06), (0.86, 0.09)):
            cx = int(BW * tx)
            d.rectangle([cx - 8, hy - int(BH * 0.09), cx + 8, hy], fill=(96, 62, 38, 255))
            d.polygon([(cx, hy - int(BH * 0.24)), (cx - int(BW * tw), hy - int(BH * 0.06)), (cx + int(BW * tw), hy - int(BH * 0.06))], fill=(40, 118, 54, 255))
        d.rectangle([0, hy, BW, BH], fill=(74, 152, 62, 255))
        d.rectangle([0, int(BH * 0.74), BW, int(BH * 0.84)], fill=(52, 146, 218, 255))
    elif env == "temple_courtyard":
        # Central temple shikhara + stepped stone pillars
        mx = BW // 2
        st = (198, 152, 102)
        sh = (224, 184, 96)
        d.polygon([(mx - int(BW * 0.16), hy), (mx, int(BH * 0.26)), (mx + int(BW * 0.16), hy)], fill=st + (255,))
        d.polygon([(mx - int(BW * 0.05), int(BH * 0.26)), (mx, int(BH * 0.19)), (mx + int(BW * 0.05), int(BH * 0.26))], fill=sh + (255,))
        for px in (0.16, 0.28, 0.72, 0.84):
            cx = int(BW * px)
            d.rectangle([cx - 18, int(BH * 0.36), cx + 18, hy], fill=shade(st, 0.88) + (255,))
            d.rectangle([cx - 28, int(BH * 0.34), cx + 28, int(BH * 0.38)], fill=sh + (255,))
        d.rectangle([0, hy, BW, BH], fill=(176, 150, 118, 255))
    elif env == "schoolyard":
        # School building with clock tower + playground frame
        bx0, bx1, by0 = int(BW * 0.18), int(BW * 0.82), int(BH * 0.42)
        d.rectangle([bx0, by0, bx1, hy], fill=(186, 86, 70, 255))
        d.rectangle([int(BW * 0.43), int(BH * 0.26), int(BW * 0.57), by0], fill=(166, 74, 58, 255))
        d.polygon([(int(BW * 0.42), int(BH * 0.26)), (BW // 2, int(BH * 0.19)), (int(BW * 0.58), int(BH * 0.26))], fill=(62, 74, 96, 255))
        d.ellipse([BW // 2 - 22, int(BH * 0.30), BW // 2 + 22, int(BH * 0.30) + 44], fill=(245, 245, 250, 255), outline=(45, 50, 60, 255), width=4)
        wfill = (255, 224, 130, 255) if mp["lit"] else (175, 220, 248, 255)
        for wx in (0.25, 0.34, 0.62, 0.71):
            d.rectangle([int(BW * wx), int(BH * 0.49), int(BW * (wx + 0.05)), int(BH * 0.59)], fill=wfill)
        d.rectangle([0, hy, BW, BH], fill=(178, 174, 166, 255))
        d.rectangle([0, int(BH * 0.78), BW, BH], fill=(104, 148, 86, 255))
    elif env == "arena":
        # Stadium tiers + roof trusses + lit court floor
        d.rectangle([0, int(BH * 0.36), BW, hy], fill=(38, 44, 68, 255))
        for ry in range(int(BH * 0.40), hy, 26):
            d.line([(0, ry), (BW, ry)], fill=(64, 74, 108, 220), width=6)
        d.rectangle([int(BW * 0.32), int(BH * 0.22), int(BW * 0.68), int(BH * 0.34)], fill=(20, 26, 42, 255), outline=(250, 200, 60, 255), width=5)
        d.rectangle([0, hy, BW, BH], fill=(42, 52, 78, 255))
        d.line([(0, int(BH * 0.77)), (BW, int(BH * 0.77))], fill=(250, 206, 72, 230), width=5)
    else:  # suburban_street
        wfill = (255, 218, 118, 255) if mp["lit"] else (175, 220, 248, 255)
        for hx, hw, hh, wall, roof in ((0.08, 0.22, 0.22, (224, 204, 174), (168, 70, 52)), (0.68, 0.24, 0.25, (194, 212, 228), (62, 92, 132))):
            x0, x1, y0 = int(BW * hx), int(BW * (hx + hw)), hy - int(BH * hh)
            d.rectangle([x0, y0, x1, hy], fill=wall + (255,))
            d.polygon([(x0 - 16, y0), ((x0 + x1) // 2, y0 - int(BH * 0.08)), (x1 + 16, y0)], fill=roof + (255,))
            d.rectangle([x0 + 26, y0 + 28, x0 + 66, y0 + 72], fill=wfill)
            d.rectangle([x1 - 66, y0 + 28, x1 - 26, y0 + 72], fill=wfill)
        d.rectangle([0, hy, BW, int(BH * 0.73)], fill=(186, 182, 174, 255))
        d.rectangle([0, int(BH * 0.73), BW, BH], fill=(66, 70, 78, 255))
        for lx in range(20, BW, max(90, BW // 8)):
            d.rectangle([lx, int(BH * 0.84), lx + 48, int(BH * 0.855)], fill=(240, 198, 60, 255))
    return img


def render_env_bg(env: str, mood: str, shots_timed: list[dict], duration: float, out_path, W: int, H: int, fps: int, render_fps: int = 24, ffmpeg: str = "ffmpeg"):
    """Render animated 2D background video synced to each scene's environment, mood, and camera shots."""
    BW, BH = int(W * 1.32), int(H * 1.32)
    base = _env_base_canvas(env, mood, BW, BH).convert("RGB")
    n = max(1, int(math.ceil(duration * fps)) + 1)
    shots = shots_timed or [{"start_f": 1, "end_f": max(1, int(math.ceil(duration * render_fps))), "cam": "medium"}]
    total_rf = max(1, shots[-1].get("end_f", 1))

    cmd = [ffmpeg, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{W}x{H}", "-r", str(fps), "-i", "-", "-vf", "format=yuv420p",
           "-t", f"{duration:.3f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-r", str(fps), str(out_path)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    cam_zoom = {"wide": 1.0, "medium": 1.12, "tracking": 1.14, "closeup_face": 1.28, "low_angle": 1.12}
    try:
        for f in range(n):
            t = f / max(1, fps)
            bf = 1.0 + (f / max(1, n - 1)) * max(0, total_rf - 1)
            active = shots[0]
            for sh in shots:
                if sh.get("start_f", 1) <= bf <= sh.get("end_f", total_rf):
                    active = sh
                    break
            f0, f1 = active.get("start_f", 1), max(active.get("start_f", 1) + 1, active.get("end_f", total_rf))
            tp = clamp((bf - f0) / (f1 - f0))
            cam_t = str(active.get("cam") or "medium")
            zoom = cam_zoom.get(cam_t, 1.10) + (0.04 * ease_io(tp) if cam_t != "closeup_face" else 0.02 * ease_io(tp))
            cw, ch = BW / zoom, BH / zoom
            pan_x = (BW - cw) * (0.5 + (0.14 * (tp - 0.5) if cam_t == "tracking" else 0.04 * math.sin(t * 0.6)))
            pan_y = (BH - ch) * (0.36 if cam_t == "low_angle" else (0.44 if cam_t == "closeup_face" else 0.50))
            x0, y0 = int(clamp(pan_x, 0, BW - cw)), int(clamp(pan_y, 0, BH - ch))
            frame = base.crop((x0, y0, int(x0 + cw), int(y0 + ch))).resize((W, H), Image.BILINEAR)
            d = ImageDraw.Draw(frame, "RGBA")

            # Live 2D motion accents synced to mood & environment
            if mood == "night" and env != "indoor_room":
                for k in range(18):
                    sx = (k * 97 + 41) % W
                    sy = (k * 53 + 19) % int(H * 0.45)
                    al = int(110 + 135 * abs(math.sin(t * 2.2 + k)))
                    d.ellipse([sx - 3, sy - 3, sx + 3, sy + 3], fill=(245, 250, 255, al))
            elif env not in ("indoor_room", "tech_lab", "arena"):
                for k in range(3):
                    cx = ((t * (18 + k * 7) + k * W * 0.38) % (W + 240)) - 120
                    cy = H * (0.12 + k * 0.07)
                    d.ellipse([cx - 55, cy - 18, cx + 55, cy + 18], fill=(255, 255, 255, 115))
                    d.ellipse([cx - 28, cy - 28, cx + 32, cy + 12], fill=(255, 255, 255, 115))

            if env == "park_hill":
                for k in range(8):
                    rx = ((t * 55 + k * 140) % (W + 120)) - 60
                    ry = H * (0.76 + (k % 3) * 0.025)
                    d.line([(rx, ry), (rx + 42, ry)], fill=(215, 245, 255, 165), width=3)
            elif env == "temple_courtyard":
                for px in (0.18, 0.30, 0.70, 0.82):
                    fl = 8 + 4 * abs(math.sin(t * 9.0 + px * 10))
                    fx, fy = W * px, H * 0.65
                    d.ellipse([fx - fl * 1.8, fy - fl * 1.8, fx + fl * 1.8, fy + fl * 1.8], fill=(255, 175, 55, 95))
                    d.ellipse([fx - fl, fy - fl, fx + fl, fy + fl], fill=(255, 238, 150, 235))
            elif env == "tech_lab":
                rx, ry, rr = W * 0.5, H * 0.34, min(W, H) * 0.16
                ang = (t * 70) % 360
                d.arc([rx - rr, ry - rr, rx + rr, ry + rr], start=ang, end=ang + 110, fill=(65, 225, 255, 150), width=4)
                d.arc([rx - rr * 0.65, ry - rr * 0.65, rx + rr * 0.65, ry + rr * 0.65], start=-ang, end=-ang + 150, fill=(65, 225, 255, 120), width=3)
            elif env == "arena":
                for sx, phase in ((W * 0.22, 0.0), (W * 0.78, 1.5)):
                    dx = math.sin(t * 1.6 + phase) * W * 0.22
                    d.polygon([(sx, 0), (W * 0.5 + dx - 70, H * 0.72), (W * 0.5 + dx + 70, H * 0.72)], fill=(255, 250, 210, 32))

            proc.stdin.write(frame.tobytes())
        proc.stdin.close()
        err = proc.stderr.read().decode(errors="replace")
        if proc.wait() != 0:
            raise RuntimeError("ffmpeg bg failed: " + err[-600:])
    except BrokenPipeError:
        raise RuntimeError("ffmpeg bg closed early: " + proc.stderr.read().decode(errors="replace")[-600:])
    return out_path

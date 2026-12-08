"""Procedural 3D texture generator (wrapped character ink faces, clothing, concrete/brick/skyscraper sets).

Produces crisp 2D UV texture maps saved as PNGs ($0 free, fast Pillow rendering with pure-stdlib fallback)
so Blender Workbench & EEVEE render stylized inked faces, stitched hoodies/outfits, zombie hordes,
bunkers, and skyscraper window grids cleanly without any missing external asset dependencies.
"""
import math
import random
import struct
import zlib
from pathlib import Path

try:
    from PIL import Image, ImageDraw, ImageFilter, ImageFont
    HAS_PIL = True
except ImportError:
    HAS_PIL = False


def _hex_rgb(h: str, default=(220, 210, 195)) -> tuple[int, int, int]:
    s = str(h or "").strip().lstrip("#")
    if len(s) == 6:
        try:
            return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
        except ValueError:
            pass
    return default


def _clamp(x: float, lo=0, hi=255) -> int:
    return max(lo, min(hi, int(round(x))))


def _tint(rgb: tuple[int, int, int], f: float, delta: int = 0) -> tuple[int, int, int]:
    return (_clamp(rgb[0] * f + delta), _clamp(rgb[1] * f + delta), _clamp(rgb[2] * f + delta))


def _write_png_rgba(path: Path, w: int, h: int, pixels_rgba: bytearray):
    rows = []
    stride = w * 4
    for y in range(h):
        rows.append(b"\x00" + bytes(pixels_rgba[y * stride:(y + 1) * stride]))
    raw = b"".join(rows)

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)
    Path(path).write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


class _TinyCanvas:
    """Pure-stdlib RGBA rasterizer fallback when Pillow isn't installed on the host."""

    def __init__(self, w: int, h: int, bg_rgba=(240, 220, 200, 255)):
        self.w, self.h = w, h
        self.buf = bytearray(bytes(bg_rgba) * (w * h))

    def _put(self, x: int, y: int, c):
        if 0 <= x < self.w and 0 <= y < self.h:
            i = (y * self.w + x) * 4
            self.buf[i:i + 4] = bytes(c[:4] if len(c) >= 4 else (*c[:3], 255))

    def rect(self, x0, y0, x1, y1, fill=None, outline=None, width=1):
        ix0, iy0 = max(0, int(min(x0, x1))), max(0, int(min(y0, y1)))
        ix1, iy1 = min(self.w - 1, int(max(x0, x1))), min(self.h - 1, int(max(y0, y1)))
        if fill is not None:
            col = bytes(fill[:4] if len(fill) >= 4 else (*fill[:3], 255))
            row = col * max(0, ix1 - ix0 + 1)
            for y in range(iy0, iy1 + 1):
                st = (y * self.w + ix0) * 4
                self.buf[st:st + len(row)] = row
        if outline is not None:
            for y in range(iy0, iy1 + 1):
                for x in range(ix0, ix1 + 1):
                    if x < ix0 + width or x > ix1 - width or y < iy0 + width or y > iy1 - width:
                        self._put(x, y, outline)

    def ellipse(self, box, fill=None, outline=None, width=2):
        x0, y0, x1, y1 = box
        cx, cy = (x0 + x1) * 0.5, (y0 + y1) * 0.5
        rx, ry = max(1.0, (x1 - x0) * 0.5), max(1.0, (y1 - y0) * 0.5)
        irx, iry = max(0.0, rx - width), max(0.0, ry - width)
        for y in range(max(0, int(y0) - 1), min(self.h, int(y1) + 2)):
            dy = (y - cy) / ry
            dy2 = dy * dy
            if dy2 > 1.0:
                continue
            for x in range(max(0, int(x0) - 1), min(self.w, int(x1) + 2)):
                dx = (x - cx) / rx
                d2 = dx * dx + dy2
                if d2 <= 1.0:
                    if outline is not None and irx > 0 and iry > 0:
                        id2 = ((x - cx) / irx) ** 2 + ((y - cy) / iry) ** 2
                        if id2 >= 1.0:
                            self._put(x, y, outline)
                            continue
                    if fill is not None:
                        self._put(x, y, fill)

    def line(self, pts, fill, width=4):
        (x0, y0), (x1, y1) = pts[0], pts[1]
        steps = max(2, int(math.hypot(x1 - x0, y1 - y0) * 1.5))
        r = max(1, int(width // 2))
        for s in range(steps + 1):
            t = s / steps
            px, py = int(x0 + (x1 - x0) * t), int(y0 + (y1 - y0) * t)
            for oy in range(-r, r + 1):
                for ox in range(-r, r + 1):
                    if ox * ox + oy * oy <= r * r + 1:
                        self._put(px + ox, py + oy, fill)

    def save(self, path: Path):
        _write_png_rgba(path, self.w, self.h, self.buf)


def draw_wrapped_head_png(
    skin_hex: str,
    hair_hex: str = "#2b1d14",
    hair_style: str = "short",
    emotion: str = "neutral",
    out_path: Path | str = "head.png",
    mouth_open: bool = False,
    blink: bool = False,
    face_features=(),
    style_mode: str = "cartoon",
) -> Path:
    """Draw a cylindrical-UV head map (u=0.50 is dead-front) with bold hand-inked or pixel-voxel expression & hair."""
    out_path = Path(out_path)
    W, H = 512, 256
    feats = {str(f).lower() for f in (face_features or ())}
    is_zombie = "zombie" in feats
    is_pixel = str(style_mode or "").lower() == "pixel_voxel"
    skin = _hex_rgb("#889a8b" if is_zombie else skin_hex, (245, 200, 165))
    hair = _hex_rgb(hair_hex, (42, 30, 22))
    blk = (18, 18, 22, 255)
    wht = (252, 252, 255, 255)
    red = (196, 52, 54, 255)
    shd = _tint(skin, 0.84)
    hst = str(hair_style or "short").lower()

    if HAS_PIL:
        im = Image.new("RGBA", (W, H), (*skin, 255))
        d = ImageDraw.Draw(im)
    else:
        im = _TinyCanvas(W, H, (*skin, 255))
        d = None

    def rect(bx, fill=None, outline=None, w=2):
        if HAS_PIL:
            d.rectangle(bx, fill=fill, outline=outline, width=w)
        else:
            im.rect(*bx, fill=fill, outline=outline, width=w)

    def ell(bx, fill=None, outline=None, w=3):
        if HAS_PIL:
            d.ellipse(bx, fill=fill, outline=outline, width=w)
        else:
            im.ellipse(bx, fill=fill, outline=outline, width=w)

    def ln(p0, p1, fill, w=4):
        if HAS_PIL:
            d.line([p0, p1], fill=fill, width=w)
        else:
            im.line([p0, p1], fill=fill, width=w)

    # Subtle ambient shading top/bottom & cheeks on skin
    rect([0, 0, W, int(H * 0.14)], fill=(*hair, 255) if hst != "bald" else (*_tint(skin, 0.94), 255))
    rect([0, int(H * 0.84), W, H], fill=(*shd, 255))
    if is_pixel:
        rng_px = random.Random(hash((skin_hex, hair_hex, emotion)) & 0xFFFF)
        for gx in range(0, W, 16):
            for gy in range(0, H, 16):
                if rng_px.random() < 0.28:
                    rect([gx, gy, gx + 15, gy + 15], fill=(*_tint(skin, rng_px.uniform(0.92, 1.06)), 255))

    # Hair coverage with organic bangs/temple fade (front face is x = 186..326 -> u = 0.36..0.64)
    if hst != "bald":
        rect([0, 0, 178, int(H * 0.82)], fill=(*hair, 255))
        rect([334, 0, W, int(H * 0.82)], fill=(*hair, 255))
        rect([176, 0, 336, int(H * 0.24)], fill=(*hair, 255))
        rng_h = random.Random(hash((hair_hex, hst)) & 0xFFFF)
        for bx in range(180, 332, 12):
            bh = int(H * rng_h.uniform(0.24, 0.31))
            rect([bx, int(H * 0.20), bx + 9, bh], fill=(*hair, 255))
        # Soft forehead / temple shadow
        rect([182, int(H * 0.26), 330, int(H * 0.31)], fill=(*_tint(skin, 0.92), 255))
    else:
        rect([108, int(H * 0.34), 150, int(H * 0.62)], fill=(*hair, 255))
        rect([362, int(H * 0.34), 404, int(H * 0.62)], fill=(*hair, 255))

    # Soft cheek shading & nose hint (suppressed in realistic/heroic modes for grounded look)
    is_real = any(k in str(style_mode or "").lower() for k in ("realistic", "heroic"))
    if not is_zombie and not is_pixel and not is_real:
        blush = (_clamp(skin[0] * 1.05 + 14), _clamp(skin[1] * 0.86), _clamp(skin[2] * 0.84), 255)
        ell([192, int(H * 0.56), 216, int(H * 0.64)], fill=blush)
        ell([296, int(H * 0.56), 320, int(H * 0.64)], fill=blush)

    # Forehead tilak / cheek scar
    if "tilak" in feats:
        rect([252, int(H * 0.24), 260, int(H * 0.36)], fill=(216, 40, 32, 255))
        rect([254, int(H * 0.26), 258, int(H * 0.35)], fill=(248, 212, 62, 255))
    if "scar" in feats:
        ln((286, int(H * 0.48)), (306, int(H * 0.60)), (158, 64, 58, 255), 3)

    # Eyes centered around x=232 & x=280 (inside front zone x=186..326)
    lx, rx, ey = 232, 280, int(H * 0.45)
    is_real = any(k in str(style_mode or "").lower() for k in ("realistic", "heroic"))
    if is_pixel and not is_zombie:
        if blink:
            for cx in (lx, rx):
                rect([cx - 14, ey, cx + 14, ey + 6], fill=blk)
        else:
            iris = _hex_rgb("#2e6bc4")
            for cx in (lx, rx):
                rect([cx - 16, ey - 8, cx + 16, ey + 8], fill=wht)
                rect([cx - 8, ey - 8, cx + 8, ey + 8], fill=(*iris, 255))
                rect([cx - 3, ey - 3, cx + 4, ey + 4], fill=blk)
    elif is_zombie:
        # Dark sunken rings + creepy glowing pale sclera
        for cx in (lx, rx):
            ell([cx - 21, ey - 19, cx + 21, ey + 21], fill=(56, 62, 58, 255))
            ell([cx - 16, ey - 14, cx + 16, ey + 15], fill=(225, 232, 222, 255), outline=blk, w=3)
            ell([cx - 5, ey - 5, cx + 5, ey + 5], fill=blk)
    elif blink:
        for cx in (lx, rx):
            ln((cx - 14, ey + 2), (cx + 14, ey + 2), blk, 5)
    elif emotion == "happy":
        for cx in (lx, rx):
            if HAS_PIL:
                d.arc([cx - 15, ey - 10, cx + 15, ey + 14], start=190, end=350, fill=blk, width=5)
            else:
                ln((cx - 12, ey + 2), (cx, ey - 6), blk, 5)
                ln((cx, ey - 6), (cx + 12, ey + 2), blk, 5)
    else:
        ew = 15 if emotion == "shocked" else 14
        eh = 13 if emotion == "shocked" else 10
        iris_col = (54, 88, 122, 255) if is_real else (48, 72, 108, 255)
        lid_col = (*_tint(skin, 0.72), 255)
        sclera_col = (238, 236, 232, 255)
        for cx in (lx, rx):
            # Subtle eye socket shadow & sculpted upper lid
            ell([cx - ew - 3, ey - eh - 5, cx + ew + 3, ey + eh + 4], fill=(*_tint(skin, 0.88), 255))
            ell([cx - ew, ey - eh, cx + ew, ey + eh], fill=sclera_col, outline=None if is_real else blk, w=2)
            ell([cx - 7, ey - 7, cx + 7, ey + 7], fill=iris_col)
            ell([cx - 4, ey - 4, cx + 4, ey + 4], fill=blk)
            ell([cx - 3, ey - 4, cx, ey - 1], fill=wht)
            # Defined upper lash line (replaces bug-eyed outline)
            ln((cx - ew - 1, ey - eh + 2), (cx, ey - eh - 1), blk, 4)
            ln((cx, ey - eh - 1), (cx + ew + 1, ey - eh + 2), blk, 4)
            ln((cx - ew, ey - eh - 3), (cx + ew, ey - eh - 3), lid_col, 2)

    # Tapered expressive eyebrows (pixel-snapped in pixel_voxel mode)
    by = ey - 20
    brow_c = (*_tint(hair, 0.78), 255)
    if is_pixel and not is_zombie:
        for cx in (lx, rx):
            rect([cx - 14, by - 4, cx + 14, by + 2], fill=brow_c)
    elif emotion == "angry" or is_zombie:
        ln((lx - 15, by - 4), (lx + 14, by + 5), brow_c, 6)
        ln((rx + 15, by - 4), (rx - 14, by + 5), brow_c, 6)
    elif emotion in ("sad", "crying"):
        ln((lx - 15, by + 5), (lx + 13, by - 3), brow_c, 5)
        ln((rx + 15, by + 5), (rx - 13, by - 3), brow_c, 5)
    elif emotion == "shocked":
        ln((lx - 14, by - 5), (lx + 13, by - 8), brow_c, 5)
        ln((rx - 13, by - 8), (rx + 14, by - 5), brow_c, 5)
    elif emotion == "determined":
        ln((lx - 14, by - 1), (lx + 14, by + 3), brow_c, 6)
        ln((rx + 14, by - 1), (rx - 14, by + 3), brow_c, 6)
    else:
        ln((lx - 14, by), (lx + 12, by - 2), brow_c, 5)
        ln((rx - 12, by - 2), (rx + 14, by), brow_c, 5)

    # Glasses
    if "glasses" in feats:
        for cx in (lx, rx):
            ell([cx - 20, ey - 19, cx + 20, ey + 19], fill=None, outline=blk, w=4)
        ln((lx + 19, ey - 2), (rx - 19, ey - 2), blk, 3)
        ln((174, ey - 4), (lx - 19, ey - 2), blk, 3)
        ln((rx + 19, ey - 2), (338, ey - 4), blk, 3)

    # Beard (lower front chin)
    if "beard" in feats:
        rect([182, int(H * 0.66), 330, int(H * 0.90)], fill=(*_tint(hair, 0.95), 255))

    # Mouth + zombie teeth
    my = int(H * 0.68)
    if is_pixel and not is_zombie:
        rect([240, my - 2, 272, my + 4], fill=(*_tint(skin, 0.62), 255))
    elif is_zombie:
        ell([236, my - 10, 276, my + 14], fill=blk)
        for tx in range(241, 273, 7):
            rect([tx, my - 8, tx + 4, my - 1], fill=(228, 224, 200, 255))
            rect([tx + 1, my + 5, tx + 5, my + 12], fill=(228, 224, 200, 255))
    elif mouth_open or emotion == "shocked":
        ell([241, my - 9, 271, my + 13], fill=blk)
        ell([247, my + 1, 265, my + 10], fill=red)
    elif emotion == "happy":
        ell([236, my - 5, 276, my + 12], fill=blk)
        rect([236, my - 8, 276, my + 1], fill=(*skin, 255))
        ell([244, my + 2, 268, my + 10], fill=red)
    elif emotion in ("angry", "determined", "sad", "crying"):
        ln((241, my + 6), (256, my - 2), blk, 4)
        ln((256, my - 2), (271, my + 6), blk, 4)
    else:
        # Subtle natural lip crease & chin shadow
        lip_col = (*_tint(skin, 0.68), 255)
        ln((242, my), (270, my), lip_col, 4)
        ln((248, my + 6), (264, my + 6), (*_tint(skin, 0.84), 255), 3)

    # Mustache right above mouth
    if "mustache" in feats:
        ell([230, my - 15, 257, my - 3], fill=blk)
        ell([255, my - 15, 282, my - 3], fill=blk)

    if HAS_PIL:
        im.save(out_path)
    else:
        im.save(out_path)
    return out_path


def draw_outfit_png(shirt_hex: str, pants_hex: str, role: str = "", out_path: Path | str = "outfit.png", style_mode: str = "cartoon") -> Path:
    """Draw a detailed stitched hoodie/jacket/shawl or pixel-voxel/stud-plastic shirt tile."""
    out_path = Path(out_path)
    S = 256
    shirt = _hex_rgb(shirt_hex, (46, 132, 210))
    sh_dark = _tint(shirt, 0.72)
    sh_light = _tint(shirt, 1.18, 12)
    low = (role or "").lower()
    st_mode = str(style_mode or "cartoon").lower()
    is_quilt = any(k in low for k in ("grandma", "elder", "shawl", "traditional", "royal", "wise"))
    is_zombie = "zombie" in low or "torn" in low

    if st_mode == "pixel_voxel" and not is_zombie:
        c = _TinyCanvas(S, S, (*shirt, 255))
        rng = random.Random(hash((shirt_hex, role)) & 0xFFFF)
        step = 16
        for gy in range(0, S, step):
            for gx in range(0, S, step):
                f = rng.uniform(0.88, 1.12)
                c.rect(gx, gy, gx + step - 1, gy + step - 1, fill=(*_tint(shirt, f), 255))
        # Crisp pixel-art collar/chest emblem/belt
        c.rect(S // 2 - 32, 0, S // 2 + 32, 32, fill=(*_tint(shirt, 0.55), 255))
        c.rect(0, S - 32, S - 1, S - 1, fill=(38, 36, 40, 255))
        c.rect(S // 2 - 16, S - 32, S // 2 + 16, S - 1, fill=(216, 178, 62, 255))
        c.save(out_path)
        return out_path
    if st_mode == "stud_plastic" and not is_zombie:
        c = _TinyCanvas(S, S, (*shirt, 255))
        c.rect(0, 0, S - 1, S - 1, outline=(*sh_dark, 255), width=8)
        c.rect(S // 2 - 18, 0, S // 2 + 18, S - 1, fill=(*sh_light, 255), outline=(*sh_dark, 255), width=3)
        c.rect(0, S - 28, S - 1, S - 1, fill=(38, 42, 48, 255))
        c.rect(S // 2 - 14, S - 26, S // 2 + 14, S - 2, fill=(224, 186, 68, 255))
        c.save(out_path)
        return out_path

    if HAS_PIL:
        im = Image.new("RGBA", (S, S), (*shirt, 255))
        d = ImageDraw.Draw(im)
        if is_quilt:
            pal = [shirt, _tint(shirt, 0.7), _hex_rgb("#a84332"), _hex_rgb("#3d7a68"), _hex_rgb("#d6a84f"), _tint(shirt, 1.2)]
            sz = 64
            for gy in range(0, S, sz):
                for gx in range(0, S, sz):
                    col = pal[((gx // sz) * 3 + (gy // sz) * 5) % len(pal)]
                    d.rectangle([gx, gy, gx + sz - 1, gy + sz - 1], fill=(*col, 255), outline=(38, 34, 30, 255), width=3)
        elif is_zombie:
            rng = random.Random(42)
            for _ in range(36):
                x, y = rng.randint(0, S - 30), rng.randint(0, S - 30)
                d.rectangle([x, y, x + rng.randint(14, 48), y + rng.randint(8, 26)], fill=(*sh_dark, 255))
        else:
            # Layered field jacket / hoodie: woven cloth texture, chest yoke, charcoal tee & stitched flap pockets
            rng = random.Random(hash((shirt_hex, role)) & 0xFFFF)
            for gy in range(0, S, 4):
                for gx in range(0, S, 4):
                    if rng.random() < 0.35:
                        d.rectangle([gx, gy, gx + 3, gy + 3], fill=(*_tint(shirt, rng.uniform(0.92, 1.07)), 255))
            d.rectangle([0, 0, S, int(S * 0.24)], fill=(*_tint(shirt, 0.90), 255))
            d.rectangle([0, int(S * 0.78), S, S], fill=(*_tint(shirt, 0.82), 255))
            d.rectangle([0, 0, S, S], outline=(*sh_dark, 255), width=8)
            # Subtle inner dark tee & central zipper placket (no jarring white bar)
            d.polygon([(S // 2 - 22, 0), (S // 2 + 22, 0), (S // 2 + 8, int(S * 0.36)), (S // 2 - 8, int(S * 0.36))], fill=(46, 50, 56, 255))
            d.line([(S // 2, int(S * 0.34)), (S // 2, S)], fill=(*sh_dark, 255), width=5)
            d.line([(S // 2 - 22, 0), (S // 2 - 6, int(S * 0.36))], fill=(*sh_light, 255), width=4)
            d.line([(S // 2 + 22, 0), (S // 2 + 6, int(S * 0.36))], fill=(*sh_light, 255), width=4)
            for px0, px1 in ((30, S // 2 - 28), (S // 2 + 28, S - 30)):
                d.rectangle([px0, int(S * 0.58), px1, int(S * 0.86)], fill=(*_tint(shirt, 0.88), 255), outline=(*sh_dark, 255), width=3)
                d.rectangle([px0 - 2, int(S * 0.56), px1 + 2, int(S * 0.64)], fill=(*sh_light, 255), outline=(*sh_dark, 255), width=2)
        im.save(out_path)
    else:
        c = _TinyCanvas(S, S, (*shirt, 255))
        rng = random.Random(hash((shirt_hex, role)) & 0xFFFF)
        for gy in range(0, S, 4):
            for gx in range(0, S, 4):
                if rng.random() < 0.35:
                    c.rect(gx, gy, gx + 3, gy + 3, fill=(*_tint(shirt, rng.uniform(0.92, 1.07)), 255))
        c.rect(0, 0, S - 1, int(S * 0.24), fill=(*_tint(shirt, 0.90), 255))
        c.rect(0, int(S * 0.78), S - 1, S - 1, fill=(*_tint(shirt, 0.82), 255))
        c.rect(0, 0, S - 1, S - 1, outline=(*sh_dark, 255), width=6)
        c.rect(S // 2 - 16, 0, S // 2 + 16, int(S * 0.28), fill=(46, 50, 56, 255), outline=(*sh_dark, 255), width=2)
        c.line((S // 2, int(S * 0.28)), (S // 2, S - 1), fill=(*sh_dark, 255), width=4)
        for px0, px1 in ((30, S // 2 - 24), (S // 2 + 24, S - 30)):
            c.rect(px0, int(S * 0.58), px1, int(S * 0.86), fill=(*_tint(shirt, 0.88), 255), outline=(*sh_dark, 255), width=3)
            c.rect(px0 - 2, int(S * 0.56), px1 + 2, int(S * 0.64), fill=(*sh_light, 255), outline=(*sh_dark, 255), width=2)
        c.save(out_path)
    return out_path


def draw_env_texture_png(kind: str, wall_hex: str = "#8f8d85", accent_hex: str = "#d4b464", ground_hex: str = "#4b4e54", out_path: Path | str = "env.png", sign_text: str = "HOME") -> Path:
    """Generate procedural tileable concrete, corrugated iron, skyscraper grid, asphalt, wood, or sign textures."""
    out_path = Path(out_path)
    S = 256
    wcol = _hex_rgb(wall_hex, (132, 130, 122))
    gcol = _hex_rgb(ground_hex, (74, 76, 82))
    acol = _hex_rgb(accent_hex, (212, 178, 96))
    rng = random.Random(hash(kind) & 0xFFFF)

    if kind == "building_grid":
        base = _tint(wcol, 0.72)
        win_dark = (34, 42, 52, 255)
        win_lit = (242, 206, 128, 255)
        moss = (54, 88, 48, 255)
        c = _TinyCanvas(S, S, (*base, 255))
        cols, rows = 6, 8
        cw, rh = S // cols, S // rows
        for r in range(rows):
            for col in range(cols):
                x0, y0 = col * cw + 6, r * rh + 5
                x1, y1 = (col + 1) * cw - 6, (r + 1) * rh - 5
                is_lit = (rng.random() < 0.18)
                c.rect(x0, y0, x1, y1, fill=win_lit if is_lit else win_dark, outline=_tint(base, 0.55), width=2)
                if rng.random() < 0.22:
                    c.rect(col * cw, r * rh, (col + 1) * cw, r * rh + 10, fill=moss)
        c.save(out_path)
    elif kind == "corrugated_metal":
        base = _tint(wcol, 0.80)
        c = _TinyCanvas(S, S, (*base, 255))
        for y in range(0, S, 16):
            c.rect(0, y, S - 1, y + 6, fill=(*_tint(base, 1.18), 255))
            c.rect(0, y + 7, S - 1, y + 13, fill=(*_tint(base, 0.65), 255))
        for y in range(64, S, 64):
            c.rect(0, y - 2, S - 1, y + 2, fill=(*_tint(base, 0.48), 255))
        c.save(out_path)
    elif kind == "concrete_bunker":
        base = wcol
        c = _TinyCanvas(S, S, (*base, 255))
        for _ in range(45):
            x, y = rng.randint(0, S - 24), rng.randint(0, S - 24)
            c.rect(x, y, x + rng.randint(10, 42), y + rng.randint(8, 30), fill=(*_tint(base, rng.uniform(0.82, 1.08)), 255))
        for p in (0, 128):
            c.rect(0, p, S - 1, p + 3, fill=(*_tint(base, 0.55), 255))
            c.rect(p, 0, p + 3, S - 1, fill=(*_tint(base, 0.55), 255))
        c.save(out_path)
    elif kind == "wood_planks":
        base = _hex_rgb("#8c5e3a")
        c = _TinyCanvas(S, S, (*base, 255))
        for y in range(0, S, 32):
            tone = _tint(base, rng.uniform(0.82, 1.14))
            c.rect(0, y, S - 1, y + 29, fill=(*tone, 255), outline=(42, 26, 14, 255), width=2)
        c.save(out_path)
    elif kind == "pixel_grass":
        base = _hex_rgb("#5ea842")
        c = _TinyCanvas(S, S, (*base, 255))
        step = 16
        for gy in range(0, S, step):
            for gx in range(0, S, step):
                col = _tint(base, rng.uniform(0.80, 1.18))
                c.rect(gx, gy, gx + step - 1, gy + step - 1, fill=(*col, 255))
        c.save(out_path)
    elif kind == "pixel_stone":
        base = wcol
        c = _TinyCanvas(S, S, (*base, 255))
        step = 16
        for gy in range(0, S, step):
            for gx in range(0, S, step):
                shade = 0.72 if (gy // step) % 4 == 0 and (gx // step) % 2 == 0 else rng.uniform(0.84, 1.12)
                c.rect(gx, gy, gx + step - 1, gy + step - 1, fill=(*_tint(base, shade), 255))
        c.save(out_path)
    elif kind == "pixel_wood":
        base = _hex_rgb("#a87846")
        c = _TinyCanvas(S, S, (*base, 255))
        for gy in range(0, S, 32):
            for gx in range(0, S, 16):
                c.rect(gx, gy, gx + 15, gy + 28, fill=(*_tint(base, rng.uniform(0.86, 1.14)), 255))
            c.rect(0, gy + 29, S - 1, gy + 31, fill=(*_tint(base, 0.58), 255))
        c.save(out_path)
    elif kind == "pixel_leaves":
        base = _hex_rgb("#3e8834")
        c = _TinyCanvas(S, S, (*base, 255))
        for gy in range(0, S, 16):
            for gx in range(0, S, 16):
                f = 0.58 if rng.random() < 0.25 else rng.uniform(0.88, 1.22)
                c.rect(gx, gy, gx + 15, gy + 15, fill=(*_tint(base, f), 255))
        c.save(out_path)
    elif kind == "stud_plastic":
        base = wcol
        c = _TinyCanvas(S, S, (*base, 255))
        step = 32
        for gy in range(0, S, step):
            for gx in range(0, S, step):
                c.rect(gx, gy, gx + step - 1, gy + step - 1, fill=(*base, 255), outline=(*_tint(base, 0.88), 255), width=1)
                c.ellipse([gx + 6, gy + 6, gx + step - 7, gy + step - 7], fill=(*_tint(base, 1.14, 10), 255), outline=(*_tint(base, 0.72), 255), width=2)
        c.save(out_path)
    elif kind == "terracotta_plaster":
        base = _tint(wcol, 1.05, 8)
        c = _TinyCanvas(S, S, (*base, 255))
        for _ in range(32):
            x, y = rng.randint(0, S - 36), rng.randint(0, S - 24)
            c.rect(x, y, x + rng.randint(14, 44), y + rng.randint(10, 28), fill=(*_tint(base, rng.uniform(0.92, 1.08)), 255))
        # Arched cartoon trim / cornice stripe
        c.rect(0, 0, S - 1, 18, fill=(*_tint(acol, 1.0), 255))
        c.rect(0, 19, S - 1, 24, fill=(*_tint(base, 0.65), 255))
        for wx in (44, 152):
            c.rect(wx, 68, wx + 60, 172, fill=(44, 58, 82, 255), outline=(242, 232, 206, 255), width=5)
            c.rect(wx + 27, 68, wx + 33, 172, fill=(242, 232, 206, 255))
            c.rect(wx, 116, wx + 60, 122, fill=(242, 232, 206, 255))
        c.save(out_path)
    elif kind == "cobble_street":
        base = gcol
        c = _TinyCanvas(S, S, (*_tint(base, 0.72), 255))
        for r_i, gy in enumerate(range(0, S, 32)):
            off = 16 if r_i % 2 else 0
            for gx in range(-16 + off, S, 32):
                col = _tint(base, rng.uniform(0.86, 1.16))
                c.rect(gx + 3, gy + 3, gx + 29, gy + 29, fill=(*col, 255), outline=(*_tint(base, 0.55), 255), width=2)
        c.save(out_path)
    elif kind == "neon_grid":
        base = (20, 26, 40, 255)
        neon = (*acol, 255)
        c = _TinyCanvas(S, S, base)
        for p in range(0, S, 32):
            c.rect(p, 0, p + 2, S - 1, fill=neon)
            c.rect(0, p, S - 1, p + 2, fill=neon)
        c.save(out_path)
    elif kind == "sign_board":
        bg = (212, 198, 168, 255)
        if HAS_PIL:
            im = Image.new("RGBA", (256, 128), bg)
            d = ImageDraw.Draw(im)
            d.rectangle([6, 6, 249, 121], outline=(58, 52, 46, 255), width=6)
            f = None
            for fp in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "C:/Windows/Fonts/arialbd.ttf"):
                try:
                    f = ImageFont.truetype(fp, 54)
                    break
                except Exception:
                    pass
            if f is None:
                f = ImageFont.load_default()
            d.text((128, 64), (sign_text or "HOME")[:10].upper(), font=f, fill=(52, 46, 38, 255), anchor="mm")
            im.save(out_path)
        else:
            c = _TinyCanvas(256, 128, bg)
            c.rect(6, 6, 249, 121, outline=(58, 52, 46, 255), width=6)
            _FONT5 = {
                "A": ["01110", "10001", "11111", "10001", "10001"], "B": ["11110", "10001", "11110", "10001", "11110"],
                "C": ["01111", "10000", "10000", "10000", "01111"], "D": ["11110", "10001", "10001", "10001", "11110"],
                "E": ["11111", "10000", "11110", "10000", "11111"], "F": ["11111", "10000", "11110", "10000", "10000"],
                "G": ["01111", "10000", "10111", "10001", "01111"], "H": ["10001", "10001", "11111", "10001", "10001"],
                "I": ["11111", "00100", "00100", "00100", "11111"], "J": ["00111", "00010", "00010", "10010", "01100"],
                "K": ["10001", "10010", "11100", "10010", "10001"], "L": ["10000", "10000", "10000", "10000", "11111"],
                "M": ["10001", "11011", "10101", "10001", "10001"], "N": ["10001", "11001", "10101", "10011", "10001"],
                "O": ["01110", "10001", "10001", "10001", "01110"], "P": ["11110", "10001", "11110", "10000", "10000"],
                "Q": ["01110", "10001", "10101", "10010", "01101"], "R": ["11110", "10001", "11110", "10010", "10001"],
                "S": ["01111", "10000", "01110", "00001", "11110"], "T": ["11111", "00100", "00100", "00100", "00100"],
                "U": ["10001", "10001", "10001", "10001", "01110"], "V": ["10001", "10001", "10001", "01010", "00100"],
                "W": ["10001", "10001", "10101", "11011", "10001"], "X": ["10001", "01010", "00100", "01010", "10001"],
                "Y": ["10001", "01010", "00100", "00100", "00100"], "Z": ["11111", "00010", "00100", "01000", "11111"],
            }
            word = (sign_text or "HOME")[:8].upper()
            xcur = max(14, 128 - (len(word) * 27) // 2)
            for ch in word:
                pat = _FONT5.get(ch)
                if pat:
                    for r_i, row_s in enumerate(pat):
                        for c_i, bit in enumerate(row_s):
                            if bit == "1":
                                c.rect(xcur + c_i * 4, 44 + r_i * 8, xcur + c_i * 4 + 3, 44 + r_i * 8 + 7, fill=(52, 46, 38, 255))
                xcur += 27
            c.save(out_path)
    else:  # asphalt / cracked ground
        base = gcol
        c = _TinyCanvas(S, S, (*base, 255))
        for _ in range(90):
            x, y = rng.randint(0, S - 12), rng.randint(0, S - 12)
            c.rect(x, y, x + rng.randint(3, 14), y + rng.randint(3, 14), fill=(*_tint(base, rng.uniform(0.8, 1.15)), 255))
        c.save(out_path)
    return out_path

# -*- coding: utf-8 -*-
"""Generate the ASUS Fan Control application icon (multi-size fan.ico + fan.png).

Requires Pillow (already used by the GUI for the tray icon).
"""
import math
import os

from PIL import Image, ImageDraw

OUT_DIR = os.path.dirname(os.path.abspath(__file__))
ICO_PATH = os.path.join(OUT_DIR, "fan.ico")
PNG_PATH = os.path.join(OUT_DIR, "fan.png")

SIZES = [(16, 16), (20, 20), (24, 24), (32, 32), (40, 40), (48, 48), (64, 64), (80, 80), (128, 128), (256, 256)]


def render_master(s=1024):
    # --- vertical gradient background with rounded corners ---
    grad = Image.new("RGBA", (s, s))
    top = (22, 36, 54)
    bottom = (7, 11, 18)
    row = Image.new("RGBA", (1, s))
    rp = row.load()
    for y in range(s):
        t = y / float(s - 1)
        rp[0, y] = tuple(int(round(top[i] + (bottom[i] - top[i]) * t)) for i in range(3)) + (255,)
    grad = row.resize((s, s))

    mask = Image.new("L", (s, s), 0)
    md = ImageDraw.Draw(mask)
    radius = int(round(s * 0.215))
    md.rounded_rectangle([0, 0, s - 1, s - 1], radius=radius, fill=255)

    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    img.paste(grad, (0, 0), mask)
    d = ImageDraw.Draw(img)

    cx = cy = s / 2.0

    # subtle outer glow
    glow = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gr = s * 0.40
    gd.ellipse([cx - gr, cy - gr, cx + gr, cy + gr], fill=(255, 122, 24, 55))
    from PIL import ImageFilter
    glow = glow.filter(ImageFilter.GaussianBlur(s * 0.035))
    img = Image.alpha_composite(img, Image.composite(glow, Image.new("RGBA", (s, s), (0, 0, 0, 0)), mask))
    d = ImageDraw.Draw(img)

    # inner rim highlight
    d.rounded_rectangle([s * 0.012, s * 0.012, s * 0.988, s * 0.988], radius=int(s * 0.205),
                        outline=(255, 140, 50, 110), width=max(2, int(s * 0.010)))

    # --- outer fan ring ---
    ring_r = s * 0.352
    ring_w = int(s * 0.060)
    d.ellipse([cx - ring_r - ring_w / 2, cy - ring_r - ring_w / 2,
               cx + ring_r + ring_w / 2, cy + ring_r + ring_w / 2],
              outline=(26, 42, 62, 255), width=ring_w)
    # orange arc: 300 degrees, brighter main + dim end
    box = [cx - ring_r - ring_w / 2, cy - ring_r - ring_w / 2, cx + ring_r + ring_w / 2, cy + ring_r + ring_w / 2]
    d.arc(box, start=125, end=395, fill=(255, 122, 24, 255), width=ring_w)
    d.arc(box, start=100, end=130, fill=(190, 82, 16, 255), width=ring_w)
    # small bright cap at the arc start
    cap_r = ring_w * 0.50
    ang = math.radians(125)
    capx = cx + ring_r * math.cos(ang)
    capy = cy + ring_r * math.sin(ang)
    d.ellipse([capx - cap_r, capy - cap_r, capx + cap_r, capy + cap_r], fill=(255, 190, 120, 255))

    # --- inner disc ---
    inner_r = s * 0.315
    d.ellipse([cx - inner_r, cy - inner_r, cx + inner_r, cy + inner_r], fill=(12, 20, 33, 255))
    d.ellipse([cx - inner_r, cy - inner_r, cx + inner_r, cy + inner_r], outline=(42, 62, 88, 255), width=max(2, int(s * 0.008)))

    # --- curved blades (8-fold pinwheel, bold enough for 16 px) ---
    blades = 8
    step = 2.0 * math.pi / blades
    shape = [(0.10, -0.04), (0.32, 0.06), (0.56, 0.24), (0.83, 0.52), (0.93, 0.86),
             (0.68, 0.77), (0.42, 0.50), (0.20, 0.22)]
    rot0 = -0.35
    for i in range(blades):
        base = rot0 + i * step
        pts = []
        for rr, da in shape:
            a = base + da
            r = rr * inner_r
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
        col = (240, 246, 253, 255) if i % 2 == 0 else (212, 224, 240, 255)
        d.polygon(pts, fill=col)

    # --- hub ---
    hub_r = s * 0.094
    hub_w = int(s * 0.030)
    d.ellipse([cx - hub_r, cy - hub_r, cx + hub_r, cy + hub_r], fill=(16, 26, 41, 255),
              outline=(255, 122, 24, 255), width=hub_w)
    core_r = s * 0.038
    d.ellipse([cx - core_r, cy - core_r, cx + core_r, cy + core_r], fill=(255, 132, 36, 255))
    dot_r = s * 0.014
    d.ellipse([cx - dot_r, cy - dot_r, cx + dot_r, cy + dot_r], fill=(12, 18, 28, 255))
    return img


def main():
    master = render_master(1024)
    # PNG for documentation / optional iconphoto
    master.resize((512, 512), Image.Resampling.LANCZOS).save(PNG_PATH, "PNG")
    # Multi-size ICO (BMP entries up to 128 + PNG 256 is handled by Pillow automatically)
    icon = master.resize((256, 256), Image.Resampling.LANCZOS)
    try:
        icon.save(ICO_PATH, format="ICO", sizes=SIZES, bitmap_format="bmp")
    except Exception:
        icon.save(ICO_PATH, format="ICO", sizes=SIZES)
    print("wrote", ICO_PATH, os.path.getsize(ICO_PATH), "bytes;", PNG_PATH)


if __name__ == "__main__":
    main()

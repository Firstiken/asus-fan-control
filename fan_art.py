# -*- coding: utf-8 -*-
"""High-quality anti-aliased fan artwork rendered with Pillow.

All expensive shapes are rendered once at 3x resolution, downscaled with LANCZOS and cached:
  * rotor[30]   - static base + metallic blades + hub body (1 deg steps over the 30 deg symmetry)
  * arc[101]    - crisp progress arc alpha masks for 0..100 %
  * glow[101]   - soft glow alpha masks for the progress arc
  * deco[120]   - rotating outer decorative arc masks (120 deg symmetry, 1 deg steps)
  * hub_accent  - alpha mask for the accent-coloured hub ring and core

A frame is composed at runtime by pasting flat colours through those masks (fast C operations),
so the 60 fps animation stays smooth and edges stay anti-aliased.
"""
import math
import threading

from PIL import Image, ImageChops, ImageDraw, ImageFilter

BG = (8, 12, 19)          # matches the window background (#080c13)
HOT = "#ff5a2a"
BLADE_COUNT = 12
ROTOR_FRAMES = 30         # 1 deg steps over 360/12 = 30 deg blade symmetry
DECO_FRAMES = 120         # 1 deg steps over the 3 x 120 deg decorative arcs
DECO_PERIOD = 120.0


# --------------------------------------------------------------------------
# Colour helpers
# --------------------------------------------------------------------------
def rgb(hexstr):
    c = hexstr.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def mix_hex(c1, c2, t):
    t = max(0.0, min(1.0, float(t)))
    a, b = rgb(c1), rgb(c2)
    return "#%02x%02x%02x" % tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


def shade(rgb_tuple, factor):
    return tuple(max(0, min(255, int(round(v * factor)))) for v in rgb_tuple)


def _lerp(a, b, t):
    return tuple(a[i] + (b[i] - a[i]) * t for i in range(3))


# --------------------------------------------------------------------------
# Pre-rendered artwork
# --------------------------------------------------------------------------
def _blade_points(rot_rad, sc, cx, cy):
    """Metallic blade polygon set at rotation *rot_rad* (design units scaled by *sc*)."""
    pts = []
    n = 10
    spacing = 2.0 * math.pi / BLADE_COUNT
    r0, r1 = 24.0, 87.5
    lead_sweep, width0, width_tip = 0.72, 0.13, 0.14
    for k in range(BLADE_COUNT):
        base = rot_rad + k * spacing
        # leading (right) edge: root -> tip
        for i in range(n + 1):
            u = i / n
            r = r0 + (r1 - r0) * u
            th = base + 0.02 + lead_sweep * (u ** 1.55)
            pts.append((cx + r * sc * math.cos(th), cy + r * sc * math.sin(th)))
        # rounded tip bulge
        lead_tip = 0.02 + lead_sweep
        w_tip = width0 + width_tip
        for u in (0.3, 0.5, 0.7):
            th = base + lead_tip - w_tip * u
            rr = r1 + 1.9 * math.sin(math.pi * u)
            pts.append((cx + rr * sc * math.cos(th), cy + rr * sc * math.sin(th)))
        # trailing (left) edge: tip -> root
        for i in range(n, -1, -1):
            u = i / n
            r = r0 + (r1 - r0) * u
            lead = 0.02 + lead_sweep * (u ** 1.55)
            width = width0 + width_tip * (u ** 1.15)
            th = base + lead - width
            pts.append((cx + r * sc * math.cos(th), cy + r * sc * math.sin(th)))
    return pts


class FanArt:
    _cache = {}
    _lock = threading.Lock()

    @classmethod
    def get(cls, size=240):
        art = cls._cache.get(size)
        if art is not None:
            return art
        with cls._lock:
            art = cls._cache.get(size)
            if art is None:
                art = cls(size)
                cls._cache[size] = art
        return art

    def __init__(self, size=240):
        self.S = int(size)
        self.ss = 3
        self.W = self.S * self.ss
        self.sc = self.W / 240.0
        self._bg_final = self._render_background(self.S)
        self.base_hi = self._render_base_hi()
        self.blade_grad = self._render_blade_gradient()
        self.rotor = self._render_rotor()
        self.arc, self.glow = self._render_arcs()
        self.deco = self._render_deco()
        self.hub_accent = self._render_hub_accent()

    # ----- static layers -----
    @staticmethod
    def _render_background(S):
        """Smooth radial glow + inner disc gradient, computed per pixel at final resolution."""
        cx = cy = S / 2.0
        k = S / 240.0
        img = Image.new("RGB", (S, S), BG)
        px = img.load()
        bgr, bgg, bgb = BG
        for y in range(S):
            dy = (y + 0.5) - cy
            for x in range(S):
                dx = (x + 0.5) - cx
                rr = math.hypot(dx, dy) / k
                g1 = 18.0 * math.exp(-((rr - 102.0) / 11.5) ** 2)
                g2 = 8.0 * math.exp(-((rr / 66.0) ** 2))
                glow = g1 + g2
                r = bgr + glow * 0.32
                g = bgg + glow * 0.60
                b = bgb + glow * 1.00
                if rr <= 97.5:
                    t = min(1.0, rr / 95.0) ** 1.35
                    # soft inner disc: slightly lighter in the centre
                    r, g, b = _lerp((17, 29, 46), (9, 16, 26), t)
                px[x, y] = (min(255, int(r + 0.5)), min(255, int(g + 0.5)), min(255, int(b + 0.5)))
        return img

    def _render_base_hi(self):
        W, sc = self.W, self.sc
        cx = cy = W / 2.0
        base = self._bg_final.resize((W, W), Image.Resampling.BICUBIC)
        d = ImageDraw.Draw(base)

        def box(radius_design):
            r = radius_design * sc
            return [cx - r, cy - r, cx + r, cy + r]

        # ring track (centred at r=101, width 9): PIL strokes are drawn inside the bbox,
        # so the bbox radius is the outer edge of the stroke.
        r_track, w_track = 101.0, 9.0
        d.ellipse(box(r_track + w_track / 2.0), fill=None, outline=(19, 32, 49),
                  width=max(1, int(round(w_track * sc))))
        # bevel: bright outer rim, dark inner rim, soft highlight on the outer edge (top-left)
        outer = r_track + w_track / 2.0
        d.ellipse(box(outer), outline=(37, 57, 82), width=max(1, int(round(1.2 * sc))))
        d.ellipse(box(r_track - w_track / 2.0), outline=(8, 13, 21), width=max(1, int(round(1.5 * sc))))
        rr = (outer - 1.1) * sc
        d.arc([cx - rr, cy - rr, cx + rr, cy + rr], start=195, end=258, fill=(58, 86, 118),
              width=max(1, int(round(1.3 * sc))))
        # inner disc rim line
        d.ellipse(box(95.3), outline=(33, 52, 76), width=max(1, int(round(1.0 * sc))))
        # inner shadow (bottom-right) and highlight (top-left) arcs just inside the disc
        rr = 92.0 * sc
        d.arc([cx - rr, cy - rr, cx + rr, cy + rr], start=18, end=78, fill=(6, 10, 17),
              width=max(1, int(round(2.4 * sc))))
        d.arc([cx - rr, cy - rr, cx + rr, cy + rr], start=198, end=258, fill=(31, 50, 75),
              width=max(1, int(round(1.6 * sc))))
        return base

    def _render_blade_gradient(self):
        n = 96
        small = Image.new("RGB", (n, n))
        px = small.load()
        hi, mid, lo = (247, 251, 255), (201, 214, 229), (134, 152, 174)
        for y in range(n):
            for x in range(n):
                t = (x + y) / (2.0 * (n - 1))
                if t < 0.5:
                    c = _lerp(hi, mid, t * 2.0)
                else:
                    c = _lerp(mid, lo, (t - 0.5) * 2.0)
                px[x, y] = (int(c[0]), int(c[1]), int(c[2]))
        return small.resize((self.W, self.W), Image.Resampling.BICUBIC)

    @staticmethod
    def _draw_hub_static(d, cx, cy, sc):
        def box(radius):
            r = radius * sc
            return [cx - r, cy - r, cx + r, cy + r]

        # hub body: dark metallic ring with bevel highlights
        d.ellipse(box(31.0), fill=(21, 34, 51), outline=(50, 73, 102), width=max(1, int(round(3.2 * sc))))
        d.ellipse(box(26.2), fill=(11, 19, 30))
        rr = 28.4 * sc
        d.arc([cx - rr, cy - rr, cx + rr, cy + rr], start=196, end=252, fill=(86, 118, 154),
              width=max(1, int(round(1.7 * sc))))
        d.arc([cx - rr, cy - rr, cx + rr, cy + rr], start=16, end=72, fill=(5, 9, 15),
              width=max(1, int(round(1.7 * sc))))
        # centre hole (shown inside the accent core)
        d.ellipse(box(4.2), fill=(9, 15, 24))

    def _render_rotor(self):
        W, sc, cx, cy = self.W, self.sc, self.W / 2.0, self.W / 2.0
        frames = []
        blur_r = 2.4 * sc
        off_x = int(round(1.6 * sc))
        off_y = int(round(2.2 * sc))
        for idx in range(ROTOR_FRAMES):
            rot = math.radians(idx)
            mask = Image.new("L", (W, W), 0)
            ImageDraw.Draw(mask).polygon(_blade_points(rot, sc, cx, cy), fill=255)
            img = self.base_hi.copy()
            # soft drop shadow under the blades
            shadow = mask.filter(ImageFilter.GaussianBlur(blur_r))
            shadow = ImageChops.offset(shadow, off_x, off_y).point(lambda v: int(v * 0.62))
            img.paste((3, 6, 11), (0, 0), shadow)
            # metallic gradient blades
            img.paste(self.blade_grad, (0, 0), mask)
            # static hub body on top of the blade roots
            self._draw_hub_static(ImageDraw.Draw(img), cx, cy, sc)
            frames.append(img.resize((self.S, self.S), Image.Resampling.LANCZOS))
        return frames

    # ----- dynamic mask layers -----
    def _render_arcs(self):
        S, M = self.S, self.S * 2
        sc = M / 240.0
        cx = cy = M / 2.0
        arcs = [None] * 101
        glows = [None] * 101
        r = 101.0
        w = 5.4
        for pct in range(1, 101):
            extent = 359.6 * pct / 100.0
            start, end = 270.0, 270.0 + extent
            # crisp arc with rounded caps
            im = Image.new("L", (M, M), 0)
            d = ImageDraw.Draw(im)
            R = (r + w / 2.0) * sc
            bbox = [cx - R, cy - R, cx + R, cy + R]
            d.arc(bbox, start=start, end=end, fill=255, width=max(1, int(round(w * sc))))
            if pct < 100:
                cr = w * sc / 2.0
                for ang in (start, end):
                    a = math.radians(ang)
                    ex, ey = cx + r * sc * math.cos(a), cy + r * sc * math.sin(a)
                    d.ellipse([ex - cr, ey - cr, ex + cr, ey + cr], fill=255)
            arcs[pct] = im.resize((S, S), Image.Resampling.LANCZOS)
            # soft glow behind the arc (computed every 2 %, visually smooth enough)
            if pct % 2 == 0 or pct == 1:
                gl = Image.new("L", (M, M), 0)
                dg = ImageDraw.Draw(gl)
                wg = 15.0
                Rg = (r + wg / 2.0) * sc
                bbox_g = [cx - Rg, cy - Rg, cx + Rg, cy + Rg]
                dg.arc(bbox_g, start=start, end=end, fill=255, width=max(1, int(round(wg * sc))))
                if pct < 100:
                    cr = wg * sc / 2.0
                    for ang in (start, end):
                        a = math.radians(ang)
                        ex, ey = cx + r * sc * math.cos(a), cy + r * sc * math.sin(a)
                        dg.ellipse([ex - cr, ey - cr, ex + cr, ey + cr], fill=255)
                gl = gl.filter(ImageFilter.GaussianBlur(3.0 * sc))
                gl = gl.point(lambda v: int(v * 0.80))
                glows[pct if pct <= 2 else pct - (pct % 2)] = gl.resize((S, S), Image.Resampling.LANCZOS)
        return arcs, glows

    def _render_deco(self):
        S, M = self.S, self.S * 3
        sc = M / 240.0
        cx = cy = M / 2.0
        r, w = 112.0, 2.6
        R = (r + w / 2.0) * sc
        bbox = [cx - R, cy - R, cx + R, cy + R]
        cr = w * sc / 2.0
        frames = []
        # draw every frame directly (rotating a mask 120 times at 3x is much slower)
        for deg in range(DECO_FRAMES):
            mask = Image.new("L", (M, M), 0)
            d = ImageDraw.Draw(mask)
            for k in range(3):
                start = deg + k * 120.0
                end = start + 38.0
                d.arc(bbox, start=start, end=end, fill=255, width=max(1, int(round(w * sc))))
                for ang in (start, end):
                    a = math.radians(ang)
                    ex, ey = cx + r * sc * math.cos(a), cy + r * sc * math.sin(a)
                    d.ellipse([ex - cr, ey - cr, ex + cr, ey + cr], fill=255)
            frames.append(mask.resize((S, S), Image.Resampling.LANCZOS))
        return frames

    def _render_hub_accent(self):
        S, M = self.S, self.S * 3
        sc = M / 240.0
        cx = cy = M / 2.0
        im = Image.new("L", (M, M), 0)
        d = ImageDraw.Draw(im)

        def box(radius):
            r = radius * sc
            return [cx - r, cy - r, cx + r, cy + r]

        # accent ring around the hub
        r_ring, w_ring = 21.0, 3.4
        d.ellipse(box(r_ring + w_ring / 2.0), outline=255, width=max(1, int(round(w_ring * sc))))
        # accent core (annulus; the centre hole stays dark)
        d.ellipse(box(10.8), fill=255)
        d.ellipse(box(4.2), fill=0)
        return im.resize((S, S), Image.Resampling.LANCZOS)

    # ----- runtime composition -----
    def compose(self, angle_deg, deco_deg, pct, boost_level, accent, hot=HOT, phase=0.0):
        """Return an RGB frame for the given visual state.

        angle_deg  - blade rotation in degrees (modulo 30 deg symmetry)
        deco_deg   - decorative arc rotation in degrees (modulo 120 deg)
        pct        - PWM progress 0..100
        boost_level- 0..1 smooth blend towards the hot BOOST colours
        """
        fi = int(round(angle_deg)) % ROTOR_FRAMES
        di = int(round(deco_deg)) % DECO_FRAMES
        b = max(0.0, min(1.0, float(boost_level)))
        img = self.rotor[fi].copy()
        arc_rgb = rgb(mix_hex(accent, hot, b))
        deco_rgb = rgb(mix_hex("#2b405c", "#ff7040", b * 0.82))
        img.paste(deco_rgb, (0, 0), self.deco[di])
        pct_i = int(round(max(0.0, min(100.0, float(pct)))))
        if pct_i >= 1:
            gi = pct_i - (pct_i % 2)
            gm = self.glow[gi] if gi >= 2 else None
            am = self.arc[pct_i]
            if gm is not None:
                base_glow = rgb(mix_hex(mix_hex(accent, "#000000", 0.44),
                                        mix_hex(hot, "#000000", 0.30), b))
                pulse = 0.82 + 0.18 * math.sin(phase * 1.7)
                glow_rgb = shade(base_glow, 0.88 + 0.28 * b * pulse)
                img.paste(glow_rgb, (0, 0), gm)
            if am is not None:
                img.paste(arc_rgb, (0, 0), am)
        img.paste(arc_rgb, (0, 0), self.hub_accent)
        return img

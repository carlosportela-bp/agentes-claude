"""High-energy ("dopamine") pieces: phone screen that scrolls a real page, taps, draw-on marks, kinetic words,
icons, badges, particle bursts, living backgrounds and cut transitions. All drawn with Pillow."""
import math, os, random
from functools import lru_cache
from PIL import Image, ImageDraw, ImageFilter, ImageChops
import motion as M
from util import DATA_DIR


# ---------------- icons (vector, any color) ----------------
ICONS_DIR = os.path.join(DATA_DIR, "icons")


@lru_cache(maxsize=128)
def lucide_mask(name):
    """alpha mask of a Lucide icon (ISC/MIT), pre-rendered by tools/build_icons.py; None if there is no such icon"""
    key = name.strip().lower().replace("_", "-").replace(" ", "-")
    p = os.path.join(ICONS_DIR, key + ".png")
    return Image.open(p).convert("L") if os.path.isfile(p) else None


def icon_names():
    p = os.path.join(ICONS_DIR, "index.txt")
    return open(p, encoding="utf-8").read().split() if os.path.isfile(p) else []


def icon_sprite(name, size, color, bg=None):
    s = int(size); im = Image.new("RGBA", (s, s), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    c = tuple(color) + (255,); w = max(4, s // 11)
    if bg is not None:
        d.ellipse((0, 0, s - 1, s - 1), fill=tuple(bg) + (255,)); pad = s * 0.26
    else:
        pad = s * 0.08
    x0, y0, x1, y1 = pad, pad, s - pad, s - pad; cx, cy = s / 2, s / 2; r = (x1 - x0) / 2
    n = name.lower()
    if n == "check":
        d.line([(x0, cy), (cx - r * 0.2, y1 - r * 0.25), (x1, y0 + r * 0.2)], fill=c, width=w, joint="curve")
    elif n in ("x", "cross"):
        d.line([(x0, y0), (x1, y1)], fill=c, width=w); d.line([(x0, y1), (x1, y0)], fill=c, width=w)
    elif n.startswith("arrow"):
        pts = [(x0, cy - r * 0.18), (cx, cy - r * 0.18), (cx, y0), (x1, cy), (cx, y1), (cx, cy + r * 0.18), (x0, cy + r * 0.18)]
        ang = {"arrow": 0, "arrow_right": 0, "arrow_down": 90, "arrow_left": 180, "arrow_up": 270}.get(n, 0)
        a = math.radians(ang)
        pts = [(cx + (x - cx) * math.cos(a) - (y - cy) * math.sin(a), cy + (x - cx) * math.sin(a) + (y - cy) * math.cos(a)) for x, y in pts]
        d.polygon(pts, fill=c)
    elif n == "star":
        pts = []
        for k in range(10):
            rr = r if k % 2 == 0 else r * 0.45; a = -math.pi / 2 + k * math.pi / 5
            pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
        d.polygon(pts, fill=c)
    elif n == "pin":
        d.ellipse((cx - r * 0.62, y0, cx + r * 0.62, y0 + r * 1.24), fill=c)
        d.polygon([(cx - r * 0.55, y0 + r * 0.85), (cx + r * 0.55, y0 + r * 0.85), (cx, y1)], fill=c)
        hole = r * 0.24; d.ellipse((cx - hole, y0 + r * 0.62 - hole, cx + hole, y0 + r * 0.62 + hole), fill=(0, 0, 0, 0))
    elif n == "bolt":
        d.polygon([(cx + r * 0.15, y0), (x0 + r * 0.2, cy + r * 0.1), (cx, cy + r * 0.1), (cx - r * 0.15, y1),
                   (x1 - r * 0.2, cy - r * 0.1), (cx, cy - r * 0.1)], fill=c)
    elif n == "cap":
        d.polygon([(x0, cy - r * 0.2), (cx, y0 + r * 0.15), (x1, cy - r * 0.2), (cx, cy + r * 0.25)], fill=c)
        d.rectangle((cx - r * 0.5, cy, cx + r * 0.5, cy + r * 0.55), fill=c)
        d.line([(x1 - r * 0.1, cy - r * 0.15), (x1 - r * 0.1, cy + r * 0.6)], fill=c, width=max(3, w // 2))
    elif n == "percent":
        rr = r * 0.32
        d.ellipse((x0, y0, x0 + 2 * rr, y0 + 2 * rr), outline=c, width=w)
        d.ellipse((x1 - 2 * rr, y1 - 2 * rr, x1, y1), outline=c, width=w)
        d.line([(x1, y0), (x0, y1)], fill=c, width=w)
    elif n == "play":
        d.polygon([(x0 + r * 0.25, y0), (x1, cy), (x0 + r * 0.25, y1)], fill=c)
    elif n == "heart":
        rr = r * 0.55
        d.ellipse((x0, y0 + r * 0.1, x0 + 2 * rr, y0 + r * 0.1 + 2 * rr), fill=c)
        d.ellipse((x1 - 2 * rr, y0 + r * 0.1, x1, y0 + r * 0.1 + 2 * rr), fill=c)
        d.polygon([(x0 + r * 0.04, cy), (x1 - r * 0.04, cy), (cx, y1)], fill=c)
    elif n == "search":
        rr = r * 0.6
        d.ellipse((x0, y0, x0 + 2 * rr, y0 + 2 * rr), outline=c, width=w)
        d.line([(x0 + 1.7 * rr, y0 + 1.7 * rr), (x1, y1)], fill=c, width=w + 2)
    elif n == "clock":
        d.ellipse((x0, y0, x1, y1), outline=c, width=w)
        d.line([(cx, cy), (cx, y0 + r * 0.35)], fill=c, width=w); d.line([(cx, cy), (cx + r * 0.5, cy)], fill=c, width=w)
    elif n in ("money", "dollar", "real"):
        f = M.font("Black", int(s * (0.62 if bg is not None else 0.9)))
        txt = "R$" if n == "real" else "$"
        tw = f.getlength(txt); bb = f.getbbox(txt)
        d.text((cx - tw / 2, cy - (bb[3] + bb[1]) / 2), txt, font=f, fill=c)
    else:
        mask = lucide_mask(n)
        if mask is not None:  # any Lucide icon by name (lucide.dev), tinted with the brand color
            box = int((x1 - x0) * (1.18 if bg is not None else 1.0))  # Lucide has inner padding: grow it a bit
            m = mask.resize((box, box), Image.LANCZOS)
            im.paste(Image.new("RGBA", (box, box), c), (int(cx - box / 2), int(cy - box / 2)), m)
        else:  # unknown: a dot
            d.ellipse((x0, y0, x1, y1), fill=c)
    return M.shadow_sprite(im, 30, s // 2, blur=14, alpha=120, off=(0, 8), shape="circle" if bg is not None else "rounded")


def badge_sprite(text, size, fg, bg, ring):
    s = int(size); pad = 16
    im = Image.new("RGBA", (s + pad * 2, s + pad * 2), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.ellipse((pad, pad, pad + s, pad + s), fill=tuple(bg) + (255,))
    # dashed ring
    rr = s / 2 + 8; cx = cy = pad + s / 2
    for k in range(36):
        a0 = k * 10; d.arc((cx - rr, cy - rr, cx + rr, cy + rr), a0, a0 + 6, fill=tuple(ring) + (255,), width=5)
    lines = str(text).split("\n")
    f = M.fit_font(lines, "Black", int(s * 0.34), int(s * 0.78))
    lh = f.size * 1.02; y = cy - lh * len(lines) / 2
    for l in lines:
        tw = f.getlength(l); d.text((cx - tw / 2, y), l, font=f, fill=tuple(fg) + (255,)); y += lh
    return im


# ---------------- phone / browser screen ----------------
class Screen:
    """a real page (tall screenshot) inside a phone, scrolled with easing, with taps and draw-on marks"""
    def __init__(self, page_img, width, accent, frame="phone"):
        self.frame = frame
        self.W = int(width)
        self.bez = 0 if frame == "none" else max(14, self.W // 30)
        self.inner_w = self.W - 2 * self.bez
        self.H = int(self.W * 2.05) if frame == "phone" else int(self.W * 1.6)
        self.inner_h = self.H - 2 * self.bez
        self.k = self.inner_w / page_img.width
        self.page = page_img.convert("RGB").resize((self.inner_w, max(1, round(page_img.height * self.k))), Image.LANCZOS)
        self.accent = accent
        self.rad = int(self.W * 0.11) if frame == "phone" else 24
        self.mask = M.round_mask((self.inner_w, self.inner_h), max(8, self.rad - self.bez))
        self.shell = self._shell()

    def _shell(self):
        im = Image.new("RGBA", (self.W, self.H), (0, 0, 0, 0))
        if self.frame != "none":
            d = ImageDraw.Draw(im)
            d.rounded_rectangle((0, 0, self.W - 1, self.H - 1), self.rad, fill=(12, 12, 14, 255), outline=(60, 60, 66, 255), width=3)
        return im

    def max_off(self):
        return max(0, self.page.height - self.inner_h)

    def render(self, off_src, vel_src, marks, taps, t):
        off = min(max(0.0, off_src * self.k), self.max_off())
        im = self.shell.copy()
        y0 = int(round(off))
        view = self.page.crop((0, y0, self.inner_w, y0 + self.inner_h))
        v = abs(vel_src * self.k)
        if v > 900:  # fast scroll: a light vertical smear sells the speed without ghosting the text
            step = min(14, v / 400)
            ya = int(min(max(0, y0 - step), self.max_off())); yb = int(min(max(0, y0 + step), self.max_off()))
            side = Image.blend(self.page.crop((0, ya, self.inner_w, ya + self.inner_h)),
                               self.page.crop((0, yb, self.inner_w, yb + self.inner_h)), 0.5)
            view = Image.blend(view, side, 0.35)
        view = view.convert("RGBA")
        lay = Image.new("RGBA", view.size, (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
        for mk in marks:
            p = mk["p"]
            if p <= 0:
                continue
            x, y, w, h = [float(a) * self.k for a in mk["rect"]]; y -= off
            col = tuple(mk.get("color", self.accent)); width = max(6, int(self.inner_w / 90))
            kind = mk.get("type", "circle")
            if kind == "circle":
                pad = 18
                d.arc((x - pad, y - pad, x + w + pad, y + h + pad), -100, -100 + 360 * M.ENTER(p), fill=col + (255,), width=width)
            elif kind == "box":
                per = 2 * (w + h); L = per * M.ENTER(p)
                segs = [((x, y), (x + w, y), w), ((x + w, y), (x + w, y + h), h), ((x + w, y + h), (x, y + h), w), ((x, y + h), (x, y), h)]
                for (a, b, ln) in segs:
                    if L <= 0: break
                    f = min(1, L / ln); d.line([a, (a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f)], fill=col + (255,), width=width); L -= ln
            elif kind == "underline":
                yy = y + h + width
                d.line([(x, yy), (x + w * M.ENTER(p), yy)], fill=col + (255,), width=width + 4)
            elif kind == "highlight":
                d.rectangle((x - 6, y - 4, x - 6 + (w + 12) * M.ENTER(p), y + h + 4), fill=col + (90,))
        for tp in taps:
            q = tp["q"]
            if q is None:
                continue
            x, y = tp["x"] * self.k, tp["y"] * self.k - off
            if q < 0:  # finger travelling in
                pass
            else:
                rr = 20 + 90 * M.ENTER(min(1, q / 0.45)); al = int(200 * (1 - min(1, q / 0.45)))
                if al > 0:
                    d.ellipse((x - rr, y - rr, x + rr, y + rr), outline=(255, 255, 255, al), width=6)
            fx_, fy_ = tp["fx"] * self.k, tp["fy"] * self.k - off
            press = 0.86 if 0 <= q < 0.12 else 1.0  # the tap compresses
            fr = 34 * press
            d.ellipse((fx_ - fr, fy_ - fr, fx_ + fr, fy_ + fr), fill=(255, 255, 255, 170), outline=(20, 20, 20, 160), width=4)
        view.alpha_composite(lay)
        view.putalpha(self.mask)
        im.alpha_composite(view, (self.bez, self.bez))
        if self.frame == "phone":
            d2 = ImageDraw.Draw(im); nw = self.W * 0.28
            d2.rounded_rectangle((self.W / 2 - nw / 2, self.bez + 10, self.W / 2 + nw / 2, self.bez + 10 + self.W * 0.06), 20, fill=(12, 12, 14, 255))
        return M.shadow_sprite(im, 60, self.rad, blur=36, alpha=170, off=(0, 22))


def keyframes_value(kfs, t):
    """kfs: [(t, v)] sorted; eased (in-out) between keys; returns (value, velocity per second)"""
    if not kfs:
        return 0.0, 0.0
    if t <= kfs[0][0]:
        return float(kfs[0][1]), 0.0
    for (t0, v0), (t1, v1) in zip(kfs, kfs[1:]):
        if t0 <= t <= t1:
            span = max(1e-3, t1 - t0); p = (t - t0) / span
            val = v0 + (v1 - v0) * M.IN_OUT(p)
            dp = 1e-3; val2 = v0 + (v1 - v0) * M.IN_OUT(min(1, p + dp / span))
            return val, (val2 - val) / dp
    return float(kfs[-1][1]), 0.0


# ---------------- particles ----------------
def burst(canvas, cx, cy, q, colors, seed=1, n=34, scale=1.0):
    """confetti burst, q = seconds since start (lasts ~0.8 s)"""
    if q < 0 or q > 0.85:
        return
    rnd = random.Random(seed); d = ImageDraw.Draw(canvas)
    for k in range(n):
        a = rnd.uniform(0, 2 * math.pi); sp = rnd.uniform(500, 1400) * scale
        x = cx + math.cos(a) * sp * q; y = cy + math.sin(a) * sp * q + 900 * q * q
        sz = rnd.uniform(8, 20) * (1 - q / 0.85)
        col = colors[k % len(colors)]
        if sz <= 1:
            continue
        if k % 3 == 0:
            d.ellipse((x - sz, y - sz, x + sz, y + sz), fill=tuple(col) + (255,))
        else:
            ang = a + q * 8; dx, dy = math.cos(ang) * sz, math.sin(ang) * sz
            d.polygon([(x - dx, y - dy), (x + dy, y - dx), (x + dx, y + dy), (x - dy, y + dx)], fill=tuple(col) + (255,))


# ---------------- living background ----------------
class LiveBackground:
    def __init__(self, W, H, bg, accent, text):
        self.W, self.H = W, H
        self.base = Image.new("RGBA", (W, H), tuple(bg) + (255,))
        self.blob_a = self._blob(900, accent, 95)
        self.blob_b = self._blob(760, tuple(min(255, int(c * 0.6 + 255 * 0.4)) for c in bg), 70)
        rnd = random.Random(5)
        self.dots = [(rnd.uniform(0, W), rnd.uniform(0, H), rnd.uniform(2, 5), rnd.uniform(30, 90), rnd.uniform(0, 6.28)) for _ in range(34)]
        self.text = text

    @staticmethod
    def _blob(size, color, alpha):
        im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        ImageDraw.Draw(im).ellipse((size * 0.2, size * 0.2, size * 0.8, size * 0.8), fill=tuple(color) + (alpha,))
        return im.filter(ImageFilter.GaussianBlur(size * 0.12))

    def frame(self, t):
        c = self.base.copy()
        ax = self.W * (0.5 + 0.32 * math.sin(t * 0.55)) - self.blob_a.width / 2
        ay = self.H * (0.32 + 0.12 * math.sin(t * 0.43 + 1)) - self.blob_a.height / 2
        bx = self.W * (0.5 + 0.35 * math.sin(t * 0.37 + 2.2)) - self.blob_b.width / 2
        by = self.H * (0.72 + 0.1 * math.sin(t * 0.5 + 0.7)) - self.blob_b.height / 2
        M.paste_rgba(c, self.blob_a, ax, ay); M.paste_rgba(c, self.blob_b, bx, by)
        M.draw_grid(c, t)
        d = ImageDraw.Draw(c)
        for (x, y, r, sp, ph) in self.dots:
            yy = (y - t * sp) % self.H; xx = x + 12 * math.sin(t * 1.3 + ph)
            d.ellipse((xx - r, yy - r, xx + r, yy + r), fill=tuple(self.text) + (55,))
        return c


# ---------------- cut transitions ----------------
def glitch(img, q, seed):
    """RGB split + sliced offsets; q 0..1 over the transition"""
    amt = int(26 * (1 - q))
    if amt < 1:
        return img
    r, g, b, a = img.split()
    r = ImageChops.offset(r, amt, 0); b = ImageChops.offset(b, -amt, int(amt * 0.3))
    out = Image.merge("RGBA", (r, g, b, a))
    rnd = random.Random(seed)
    for _ in range(5):
        y0 = rnd.randint(0, img.height - 120); h = rnd.randint(30, 140); dx = rnd.randint(-70, 70) * (1 - q)
        band = out.crop((0, y0, img.width, y0 + h))
        out.paste(ImageChops.offset(band, int(dx), 0), (0, y0))
    return out


def whip(img, q, direction=1):
    """fast slide-in with motion blur"""
    if q >= 1:
        return img
    off = int(direction * 240 * (1 - M.ENTER(q)))
    blur_n = 4; step = max(1, int(60 * (1 - q)))
    acc = None
    for j in range(blur_n):
        part = ImageChops.offset(img, off + j * step * direction, 0)
        acc = part if acc is None else Image.blend(acc, part, 1 / (j + 1))
    return acc


def progress_bar(canvas, frac, color, h=8):
    d = ImageDraw.Draw(canvas)
    d.rectangle((0, 0, int(canvas.width * frac), h), fill=tuple(color) + (255,))

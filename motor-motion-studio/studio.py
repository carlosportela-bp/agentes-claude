"""Studio look (the approved house style): glowing backgrounds in three modes (dark / light / accent), dotted texture,
a diagonal slash at every cut, punch-in camera, step chip, pill captions, confetti and sparkles, and animated
"action" pieces: cursor with clicks, drag-and-drop into a window, progress ring with checklist, clock with moving
hands, chat bubbles and hook cards."""
import math, random
from functools import lru_cache
from PIL import Image, ImageDraw, ImageFilter, ImageChops
import motion as M
import fx as F

WHITE = (255, 255, 255)


def mix(a, b, k):
    return tuple(int(a[i] + (b[i] - a[i]) * k) for i in range(3))


def shadowed(core, blur=22, alpha=150, off=16, m=56):
    out = Image.new("RGBA", (core.width + 2 * m, core.height + 2 * m), (0, 0, 0, 0))
    sh = Image.new("RGBA", out.size, (0, 0, 0, 0))
    sh.paste((0, 0, 0, alpha), (m, m + off), core)
    out.alpha_composite(sh.filter(ImageFilter.GaussianBlur(blur)))
    out.alpha_composite(core, (m, m))
    return out


class Palette:
    def __init__(self, accent, dark, light, ink, line=None):
        self.accent, self.dark, self.light, self.ink = accent, dark, light, ink
        self.panel = mix(dark, WHITE, 0.07)
        self.graphite = mix(dark, WHITE, 0.17)
        self.line = line or mix(light, ink, 0.08)
        self.chrome = mix(light, ink, 0.03)
        self.muted = mix(light, ink, 0.55)

    def text(self, mode):  # main text color on a scene
        return self.ink if mode == "light" else WHITE

    def tag(self, mode):  # (fg, bg) of a tag
        return (self.accent, WHITE) if mode == "accent" else (WHITE, self.accent)

    def pill(self, mode):  # spoken word pill in captions
        return self.dark if mode == "accent" else self.accent

    def base(self, mode):
        return {"dark": self.dark, "light": self.light, "accent": self.accent}[mode]


# ---------------- backgrounds ----------------
class StudioBackground:
    def __init__(self, W, H, pal):
        self.W, self.H, self.p = W, H, pal
        self.glow, self.dots = {}, {}
        m = Image.new("L", (W // 4, H // 4), 0)
        ImageDraw.Draw(m).ellipse((-W * 0.09, -H * 0.05, W * 0.34, H * 0.30), fill=255)
        m = m.filter(ImageFilter.GaussianBlur(55)).resize((W, H), Image.BILINEAR)
        self.vignette = Image.new("RGBA", (W, H), (0, 0, 0, 255))
        self.vignette.putalpha(ImageChops.invert(m).point(lambda x: int(x * 0.6)))

    def _glow(self, mode):
        if mode not in self.glow:
            W, H, p = self.W, self.H, self.p
            g = Image.new("RGBA", ((W + 400) // 4, (H + 400) // 4), (0, 0, 0, 0)); d = ImageDraw.Draw(g)
            cx, cy, r = g.width / 2, g.height * 0.36, 165
            if mode == "dark":
                d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=p.accent + (105,))
                d.ellipse((cx - 30, g.height * 0.82 - 90, cx + 270, g.height * 0.82 + 90), fill=p.accent + (45,))
            elif mode == "light":
                d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=p.accent + (34,))
            else:
                d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=mix(p.accent, WHITE, 0.4) + (120,))
                d.ellipse((cx - 210, g.height * 0.86 - 120, cx + 210, g.height * 0.86 + 120), fill=p.dark + (110,))
            self.glow[mode] = g.filter(ImageFilter.GaussianBlur(55)).resize((W + 400, H + 400), Image.BILINEAR)
        return self.glow[mode]

    def _dots(self, mode):
        if mode not in self.dots:
            col = {"dark": (255, 255, 255, 20), "light": self.p.ink + (26,), "accent": (255, 255, 255, 34)}[mode]
            g = Image.new("RGBA", (self.W + 48, self.H + 48), (0, 0, 0, 0)); d = ImageDraw.Draw(g)
            for x in range(0, self.W + 49, 48):
                for y in range(0, self.H + 49, 48):
                    d.ellipse((x - 2, y - 2, x + 2, y + 2), fill=col)
            self.dots[mode] = g
        return self.dots[mode]

    def frame(self, t, mode):
        c = Image.new("RGBA", (self.W, self.H), self.p.base(mode) + (255,))
        ox = 200 + 70 * math.sin(t * 0.9); oy = 200 + 90 * math.cos(t * 0.6)
        c.alpha_composite(self._glow(mode).crop((int(ox), int(oy), int(ox) + self.W, int(oy) + self.H)))
        o = int(t * 16) % 48
        c.alpha_composite(self._dots(mode).crop((o, o, o + self.W, o + self.H)))
        if mode != "light":
            c.alpha_composite(self.vignette)
        return c


def slash(c, q, color):
    """brand transition: a diagonal band (with a white line) sweeps across the cut; q 0..1 over 0.24 s"""
    W, H = c.size
    x = M.lerp(-520, W + 300, M.ENTER(q))
    d = ImageDraw.Draw(c)
    d.polygon([(x - 200, H), (x + 30, H), (x + 430, 0), (x + 200, 0)], fill=tuple(color) + (235,))
    d.polygon([(x + 70, H), (x + 110, H), (x + 510, 0), (x + 470, 0)], fill=WHITE + (200,))


def punch(c, scale, dx=0.0, dy=0.0):
    W, H = c.size
    if abs(scale - 1) < 1e-3 and not dx and not dy:
        return c
    scale = max(scale, 1.04) if (dx or dy) else scale
    cw, ch = W / scale, H / scale
    x0 = min(max((W - cw) / 2 - dx / scale, 0), W - cw); y0 = min(max((H - ch) / 2 - dy / scale, 0), H - ch)
    return c.resize((W, H), Image.BILINEAR, box=(x0, y0, x0 + cw, y0 + ch))


@lru_cache(maxsize=32)
def chip_sprite(txt, dark, graphite, accent):
    f = M.font("ExtraBold", 34); bb = f.getbbox(txt)
    core = Image.new("RGBA", (bb[2] - bb[0] + 92, 72), (0, 0, 0, 0)); d = ImageDraw.Draw(core)
    d.rounded_rectangle((0, 0, core.width - 1, 71), 36, fill=tuple(dark) + (235,), outline=tuple(graphite) + (255,), width=2)
    d.ellipse((24, 26, 44, 46), fill=tuple(accent) + (255,))
    d.text((62 - bb[0], 36 - (bb[3] - bb[1]) / 2 - bb[1]), txt, font=f, fill=WHITE + (255,))
    return shadowed(core, 10, 110, 6, 20)


@lru_cache(maxsize=1024)
def caption_word(txt, active, size, pill):
    f = M.font("Black", size)
    if active:
        bb = f.getbbox(txt); px, py = 22, 16
        lay = Image.new("RGBA", (bb[2] - bb[0] + 2 * px, bb[3] - bb[1] + 2 * py), (0, 0, 0, 0))
        d = ImageDraw.Draw(lay)
        d.rounded_rectangle((0, 0, lay.width - 1, lay.height - 1), 18, fill=tuple(pill) + (255,))
        d.text((px - bb[0], py - bb[1]), txt, font=f, fill=WHITE + (255,))
        return shadowed(lay, 10, 140, 8, 20)
    bb = f.getbbox(txt, stroke_width=9); pad = 20
    lay = Image.new("RGBA", (bb[2] - bb[0] + 2 * pad, bb[3] - bb[1] + 2 * pad), (0, 0, 0, 0))
    ImageDraw.Draw(lay).text((pad - bb[0], pad - bb[1]), txt, font=f, fill=WHITE + (255,), stroke_width=9, stroke_fill=(0, 0, 0, 255))
    return lay


def caption_pill(c, words, cur, t, cur_start, pill, y):
    """words: list of display strings; cur: index of the spoken one"""
    size = 88
    while True:
        lays = [caption_word(x, k == cur, size, tuple(pill)) for k, x in enumerate(words)]
        width = sum(l.width for l in lays) - 20 * (len(words) - 1)
        if width <= 1000 or size <= 54:
            break
        size -= 6
    x = (c.width - width) / 2
    for k, lay in enumerate(lays):
        if k == cur:
            e = 1.0 + 0.10 * (1 - M.ENTER(min(1, (t - cur_start) / 0.12)))
            sp = lay if abs(e - 1) < 0.003 else lay.resize((round(lay.width * e), round(lay.height * e)), Image.BILINEAR)
            M.paste_rgba(c, sp, x + lay.width / 2 - sp.width / 2, y - sp.height / 2)
        else:
            M.paste_rgba(c, lay, x, y - lay.height / 2)
        x += lay.width - 20


# ---------------- particles ----------------
def confetti(c, t, t0, colors, n=90, seed=3, dur_s=2.0):
    if t < t0 or t > t0 + dur_s:
        return
    rnd = random.Random(seed); d = ImageDraw.Draw(c); k = t - t0; W = c.width
    for i in range(n):
        x0 = rnd.uniform(0, W); vx = rnd.uniform(-180, 180); vy = rnd.uniform(-1600, -700)
        y0 = rnd.uniform(1100, 1500)
        x = x0 + vx * k; y = y0 + vy * k + 1000 * k * k
        col = colors[i % len(colors)]; s = rnd.uniform(10, 19); a = max(0.0, 1 - k / dur_s)
        ang = rnd.uniform(0, 6.28) + k * rnd.uniform(4, 9)
        pts = [(x + s * math.cos(ang + q), y + s * 0.5 * math.sin(ang + q)) for q in (0, 1.57, 3.14, 4.71)]
        d.polygon(pts, fill=tuple(col) + (int(255 * a),))


def sparkles(c, t, t0, cx, cy, n=10, seed=5, color=WHITE, radius=(160, 420)):
    if t < t0 or t > t0 + 1.0:
        return
    rnd = random.Random(seed); d = ImageDraw.Draw(c); k = (t - t0) / 1.0
    for i in range(n):
        ang = rnd.uniform(0, 6.28); r = rnd.uniform(*radius) * M.ENTER(min(1, k * 1.6))
        x, y = cx + r * math.cos(ang), cy + r * math.sin(ang) * 0.7
        s = rnd.uniform(14, 28) * (1 - k)
        d.polygon([(x, y - s), (x + s * 0.25, y), (x, y + s), (x - s * 0.25, y)], fill=tuple(color) + (235,))
        d.polygon([(x - s, y), (x, y + s * 0.25), (x + s, y), (x, y - s * 0.25)], fill=tuple(color) + (235,))


def rings(c, t, cx, cy, color=WHITE, r0=170, r1=600, per=1.0, amax=110):
    d = ImageDraw.Draw(c)
    for k in range(3):
        q = (t / per + k / 3) % 1
        r = r0 + (r1 - r0) * q
        d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=tuple(color) + (int(amax * (1 - q)),), width=5)


# ---------------- action pieces ----------------
@lru_cache(maxsize=8)
def cursor_sprite(s=86):
    S = 3; im = Image.new("RGBA", (s * S, s * S), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    pts = [(0.12, 0.06), (0.12, 0.86), (0.33, 0.66), (0.47, 0.96), (0.60, 0.90), (0.46, 0.61), (0.74, 0.61)]
    pts = [(x * s * S, y * s * S) for x, y in pts]
    d.polygon(pts, fill=(255, 255, 255, 255)); d.line(pts + [pts[0]], fill=(15, 13, 14, 255), width=int(s * S * 0.06), joint="curve")
    return shadowed(im.resize((s, s), Image.LANCZOS), 10, 130, 8, 24)


def ripple(c, t, t0, x, y, color, rmax=150):
    k = t - t0
    if k < 0 or k > 0.5:
        return
    d = ImageDraw.Draw(c)
    for j, delay in enumerate((0, 0.08)):
        q = (k - delay) / 0.42
        if 0 <= q <= 1:
            r = 20 + rmax * M.ENTER(q)
            d.ellipse((x - r, y - r, x + r, y + r), outline=tuple(color) + (int(230 * (1 - q)),), width=8 - 3 * j)


def draw_cursor(c, x, y, press=1.0):
    sp = cursor_sprite(86)
    if press != 1.0:
        sp = sp.resize((round(sp.width * press), round(sp.height * press)), Image.BILINEAR)
    M.paste_rgba(c, sp, x - 34 * press, y - 30 * press)


@lru_cache(maxsize=8)
def window_sprite(wd, ht, light, line, chrome, muted, zone=False):
    core = Image.new("RGBA", (wd, ht), (0, 0, 0, 0)); d = ImageDraw.Draw(core)
    d.rounded_rectangle((0, 0, wd - 1, ht - 1), 36, fill=WHITE + (255,), outline=tuple(line) + (255,), width=3)
    d.rounded_rectangle((2, 2, wd - 3, 70), 34, fill=tuple(chrome) + (255,)); d.rectangle((2, 40, wd - 3, 70), fill=tuple(chrome) + (255,))
    for j, col in enumerate(((0xFF, 0x5F, 0x57), (0xFE, 0xBC, 0x2E), (0x28, 0xC8, 0x40))):
        d.ellipse((34 + j * 40, 24, 58 + j * 40, 48), fill=col + (255,))
    if zone:  # dashed drop area
        x0, y0, x1, y1 = 70, 120, wd - 70, ht - 60
        for x in range(x0 + 30, x1 - 30, 44):
            d.line((x, y0, x + 24, y0), fill=tuple(muted) + (255,), width=5); d.line((x, y1, x + 24, y1), fill=tuple(muted) + (255,), width=5)
        for y in range(y0 + 30, y1 - 30, 44):
            d.line((x0, y, x0, y + 24), fill=tuple(muted) + (255,), width=5); d.line((x1, y, x1, y + 24), fill=tuple(muted) + (255,), width=5)
        for (cx, cy, a0) in ((x0 + 30, y0 + 30, 180), (x1 - 30, y0 + 30, 270), (x1 - 30, y1 - 30, 0), (x0 + 30, y1 - 30, 90)):
            d.arc((cx - 30, cy - 30, cx + 30, cy + 30), a0, a0 + 90, fill=tuple(muted) + (255,), width=5)
        ic = F.icon_sprite("arrow_down", 120, tuple(line), WHITE)
        core.alpha_composite(ic, (int((x0 + x1) / 2 - ic.width / 2), int((y0 + y1) / 2 - ic.height / 2)))
    return shadowed(core, 26, 140, 20, 60)


@lru_cache(maxsize=4)
def clock_face(s, accent, line):
    S = 2; m = 10
    lay = Image.new("RGBA", ((s + 2 * m) * S, (s + 2 * m) * S), (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
    o = m * S; R = s * S / 2; cx = cy = o + R
    d.ellipse((o, o, o + s * S, o + s * S), fill=WHITE + (255,))
    for k in range(12):
        a = k * math.pi / 6; r0 = R * (0.74 if k % 3 == 0 else 0.80); r1 = R * 0.88
        d.line((cx + r0 * math.cos(a), cy + r0 * math.sin(a), cx + r1 * math.cos(a), cy + r1 * math.sin(a)),
               fill=(tuple(accent) if k % 3 == 0 else tuple(line)) + (255,), width=int(S * (12 if k % 3 == 0 else 8)))
    return shadowed(lay.resize((s + 2 * m, s + 2 * m), Image.LANCZOS), 20, 150, 14, 40)


def clock_sprite(s, t, accent, line, ink):
    face = clock_face(s, tuple(accent), tuple(line)).copy()
    S = 2; sz = int(s * S); hands = Image.new("RGBA", (sz, sz), (0, 0, 0, 0)); d = ImageDraw.Draw(hands); o = sz / 2
    for ang, L, lw in ((t * 28, 0.24, 16), (t * 330, 0.36, 11)):
        a = math.radians(ang - 90)
        d.line((o, o, o + L * sz * math.cos(a), o + L * sz * math.sin(a)), fill=tuple(ink) + (255,), width=lw * S)
    d.ellipse((o - 18 * S, o - 18 * S, o + 18 * S, o + 18 * S), fill=tuple(accent) + (255,))
    hands = hands.resize((s, s), Image.LANCZOS)
    face.alpha_composite(hands, ((face.width - s) // 2, (face.height - s) // 2 - 7))
    return face


def ring_sprite(R, p, track, accent):
    S = 2; sz = (R + 40) * 2
    lay = Image.new("RGBA", (sz * S, sz * S), (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
    bb = (40 * S, 40 * S, (sz - 40) * S, (sz - 40) * S)
    d.ellipse(bb, outline=tuple(track) + (255,), width=24 * S)
    if p > 0.003:
        d.arc(bb, -90, -90 + 360 * p, fill=tuple(accent) + (255,), width=24 * S)
    return lay.resize((sz, sz), Image.LANCZOS)


@lru_cache(maxsize=32)
def bubble_sprite(txt, side, bg, swatches=None):
    f = M.font("Black", 84); bb = f.getbbox(txt)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    extra = 52 * len(swatches) + 30 if swatches else 0
    wd, ht = tw + 110 + extra, th + 84
    core = Image.new("RGBA", (wd, ht + 26), (0, 0, 0, 0)); d = ImageDraw.Draw(core)
    d.rounded_rectangle((0, 0, wd - 1, ht - 1), 46, fill=tuple(bg) + (255,))
    if side == "left":
        d.polygon([(40, ht - 30), (100, ht - 2), (26, ht + 24)], fill=tuple(bg) + (255,))
    else:
        d.polygon([(wd - 40, ht - 30), (wd - 100, ht - 2), (wd - 26, ht + 24)], fill=tuple(bg) + (255,))
    d.text((55 - bb[0], 42 - bb[1]), txt, font=f, fill=WHITE + (255,))
    if swatches:
        for j, cc in enumerate(swatches):
            x = 55 + tw + 40 + j * 52; yc = ht / 2
            d.ellipse((x, yc - 24, x + 48, yc + 24), fill=tuple(cc) + (255,), outline=WHITE + (255,), width=4)
    return shadowed(core, 16, 120, 12, 40)


@lru_cache(maxsize=32)
def hook_card(label, lines, ht, highlight, accent, line):
    wd = 820
    core = Image.new("RGBA", (wd, ht), (0, 0, 0, 0)); d = ImageDraw.Draw(core)
    d.rounded_rectangle((0, 0, wd - 1, ht - 1), 30, fill=WHITE + (255,),
                        outline=(tuple(accent) if highlight else tuple(line)) + (255,), width=9 if highlight else 3)
    d.text((40, 26), label, font=M.font("ExtraBold", 36), fill=tuple(accent) + (255,))
    for j in range(lines):
        y = 88 + j * 40; L = [640, 520, 600, 430][j % 4]
        d.rounded_rectangle((40, y, 40 + L, y + 18), 9, fill=tuple(line) + (255,))
    return shadowed(core, 20, 140, 14, 50)


@lru_cache(maxsize=16)
def header_sprite(txt, icon, dark, graphite, accent):
    wd, ht = 860, 170
    core = Image.new("RGBA", (wd, ht), (0, 0, 0, 0)); d = ImageDraw.Draw(core)
    d.rounded_rectangle((0, 0, wd - 1, ht - 1), 44, fill=tuple(dark) + (255,), outline=tuple(graphite) + (255,), width=3)
    ic = F.icon_sprite(icon, 112, WHITE, tuple(accent))
    core.alpha_composite(ic, (0, (ht - ic.height) // 2))
    f = M.fit_font([txt], "Black", 76, wd - 220); bb = f.getbbox(txt)
    d.text((175 - bb[0], (ht - (bb[3] - bb[1])) / 2 - bb[1]), txt, font=f, fill=WHITE + (255,))
    return shadowed(core, 22, 150, 16, 50)


@lru_cache(maxsize=8)
def or_divider(color, accent):
    lay = Image.new("RGBA", (700, 160), (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
    f = M.font("Black", 110); bb = f.getbbox("OR"); tw = bb[2] - bb[0]
    d.text(((700 - tw) / 2 - bb[0], 80 - (bb[3] - bb[1]) / 2 - bb[1]), "OR", font=f, fill=tuple(color) + (255,))
    d.rounded_rectangle((20, 74, (700 - tw) / 2 - 40, 86), 6, fill=tuple(accent) + (255,))
    d.rounded_rectangle(((700 + tw) / 2 + 40, 74, 680, 86), 6, fill=tuple(accent) + (255,))
    return lay


def voice_envelope(path):
    import wave, numpy as np
    wv = wave.open(path, "rb"); sr = wv.getframerate()
    a = np.frombuffer(wv.readframes(wv.getnframes()), np.int16).astype(np.float32) / 32768
    if wv.getnchannels() > 1:
        a = a.reshape(-1, wv.getnchannels()).mean(1)
    hop = sr // 100; n = len(a) // hop
    r = np.sqrt((a[: n * hop].reshape(n, hop) ** 2).mean(1))
    return np.clip(r / (np.percentile(r, 95) + 1e-9), 0, 1.2)


def wave_sprite(env, t, width, color, bars=34):
    h = 260; im = Image.new("RGBA", (width, h), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    bw = width / bars
    for j in range(bars):
        k = int((t - (bars - j) * 0.03) * 100)
        v = float(env[k]) if 0 <= k < len(env) else 0.0
        bh = 18 + (h - 30) * min(1.0, v)
        x = j * bw + bw * 0.2
        d.rounded_rectangle((x, (h - bh) / 2, x + bw * 0.6, (h + bh) / 2), int(bw * 0.3), fill=tuple(color) + (255,))
    return im

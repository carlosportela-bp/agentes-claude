"""Motion primitives: easing (12 principles), fonts, sprites. Times are already at house speed (about 1.35x)."""
import math, os
from functools import lru_cache
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageChops
from util import FONTS_DIR, hex_rgb

# ---------- durations by size (seconds) ----------
DUR_SMALL = 0.17   # word, tag, label, icon
DUR_MID = 0.32     # image, card, counter
DUR_BIG = 0.50     # full screen / scene punch
STAGGER = 0.045    # children after parent
EXIT = 0.13        # mid-scene exit (ease-in, with anticipation)
ANTICIP_PX = 6


# ---------- easing ----------
def cubic_bezier(x1, y1, x2, y2):
    """CSS-style cubic-bezier(x1,y1,x2,y2) as f(t) -> progress"""
    def bx(u): return 3 * x1 * u * (1 - u) ** 2 + 3 * x2 * u ** 2 * (1 - u) + u ** 3
    def by(u): return 3 * y1 * u * (1 - u) ** 2 + 3 * y2 * u ** 2 * (1 - u) + u ** 3
    @lru_cache(maxsize=4096)
    def f(t):
        t = min(max(t, 0.0), 1.0)
        lo, hi = 0.0, 1.0
        for _ in range(28):
            mid = (lo + hi) / 2
            if bx(mid) < t: lo = mid
            else: hi = mid
        return by((lo + hi) / 2)
    return lambda t: f(round(min(max(t, 0.0), 1.0), 5))


ENTER = cubic_bezier(0.2, 0.0, 0.0, 1.0)   # starts from rest, quick rise, long brake (no step, no hard stop)
EXIT_IN = cubic_bezier(0.4, 0.0, 1.0, 1.0)  # ease-in for exits
IN_OUT = cubic_bezier(0.45, 0.0, 0.55, 1.0)


def settle(t, over=0.03):
    """0 -> 1+over -> 1 : passes the mark a little and comes back (follow-through)"""
    t = min(max(t, 0.0), 1.0)
    if t < 0.72:
        return ENTER(t / 0.72) * (1 + over)
    return 1 + over - over * IN_OUT((t - 0.72) / 0.28)


def lerp(a, b, p):
    return a + (b - a) * p


def clamp01(x):
    return min(max(x, 0.0), 1.0)


# ---------- fonts ----------
@lru_cache(maxsize=256)
def font(weight, size):
    # display fonts (SIL OFL): "Anton" and "Bebas" are tall condensed faces for big punchlines
    display = {"anton": "Anton-Regular.ttf", "bebas": "BebasNeue-Regular.ttf"}.get(str(weight).lower())
    for name in ((display,) if display else ()) + (f"Montserrat-{weight}.ttf", "Montserrat-Black.ttf"):
        p = os.path.join(FONTS_DIR, name)
        if os.path.isfile(p):
            return ImageFont.truetype(p, max(8, int(size)))
    return ImageFont.load_default()


def fit_font(text_lines, weight, size, max_w):
    f = font(weight, size)
    while max(f.getlength(l) for l in text_lines) > max_w and f.size > 24:
        f = font(weight, f.size - 4)
    return f


# ---------- drawing helpers ----------
def paste_rgba(canvas, sprite, x, y):
    """alpha-composite sprite with its top-left at (x, y); clips at the canvas edges"""
    x, y = int(round(x)), int(round(y))
    sx0, sy0 = max(0, -x), max(0, -y)
    dx0, dy0 = max(0, x), max(0, y)
    w = min(sprite.width - sx0, canvas.width - dx0)
    h = min(sprite.height - sy0, canvas.height - dy0)
    if w <= 0 or h <= 0:
        return
    part = sprite if (sx0, sy0, w, h) == (0, 0, sprite.width, sprite.height) else sprite.crop((sx0, sy0, sx0 + w, sy0 + h))
    canvas.alpha_composite(part, (dx0, dy0))


def with_alpha(sprite, a):
    if a >= 0.999:
        return sprite
    s = sprite.copy()
    s.putalpha(s.getchannel("A").point(lambda v, a=a: int(v * a)))
    return s


def cover(im, w, h, zoom=1.0, fx=0.5, fy=0.5):
    s = max(w / im.width, h / im.height) * zoom
    r = im.resize((max(1, round(im.width * s)), max(1, round(im.height * s))), Image.LANCZOS)
    x = round((r.width - w) * fx); y = round((r.height - h) * fy)
    return r.crop((x, y, x + w, y + h))


def round_mask(size, rad):
    m = Image.new("L", size, 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, size[0] - 1, size[1] - 1), rad, fill=255)
    return m


def circle_mask(size):
    m = Image.new("L", size, 0)
    ImageDraw.Draw(m).ellipse((0, 0, size[0] - 1, size[1] - 1), fill=255)
    return m


def shadow_sprite(inner, pad, rad, blur=34, alpha=170, off=(0, 18), shape="rounded"):
    """sprite with a soft drop shadow baked in (shadow grows with the element: secondary action)"""
    W, H = inner.width + pad * 2, inner.height + pad * 2
    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    box = (pad + off[0], pad + off[1], pad + off[0] + inner.width, pad + off[1] + inner.height)
    d = ImageDraw.Draw(sh)
    if shape == "circle":
        d.ellipse(box, fill=(0, 0, 0, alpha))
    else:
        d.rounded_rectangle(box, rad, fill=(0, 0, 0, alpha))
    out.alpha_composite(sh.filter(ImageFilter.GaussianBlur(blur)))
    out.alpha_composite(inner, (pad, pad))
    return out


def glow_border(inner, color, rad, width=6, blur=18, shape="rounded"):
    pad = blur * 2 + width
    W, H = inner.width + pad * 2, inner.height + pad * 2
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    box = (pad, pad, pad + inner.width - 1, pad + inner.height - 1)
    if shape == "circle":
        d.ellipse(box, outline=color + (255,), width=width * 3)
    else:
        d.rounded_rectangle(box, rad, outline=color + (255,), width=width * 3)
    out = lay.filter(ImageFilter.GaussianBlur(blur))
    out.alpha_composite(inner, (pad, pad))
    d2 = ImageDraw.Draw(out)
    if shape == "circle":
        d2.ellipse(box, outline=color + (255,), width=width)
    else:
        d2.rounded_rectangle(box, rad, outline=color + (255,), width=width)
    return out, pad


def text_sprite(text, size, color, weight="Black", max_w=980, shadow=True, stroke=0, stroke_color=(0, 0, 0), align="center", line_gap=0.12):
    lines = str(text).split("\n")
    f = fit_font(lines, weight, size, max_w)
    asc, desc = f.getmetrics()
    lh = asc + desc
    gap = int(f.size * line_gap)
    w = int(max(f.getlength(l) for l in lines)) + stroke * 2 + 4
    h = lh * len(lines) + gap * (len(lines) - 1) + stroke * 2 + 4
    pad = 40 if shadow else 4
    im = Image.new("RGBA", (w + pad * 2, h + pad * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    y = pad + stroke
    for l in lines:
        lw = f.getlength(l)
        x = pad + stroke + ((w - stroke * 2 - lw) / 2 if align == "center" else 0)
        d.text((x, y), l, font=f, fill=color + (255,), stroke_width=stroke, stroke_fill=stroke_color + (255,))
        y += lh + gap
    if shadow:
        sh = Image.new("RGBA", im.size, (0, 0, 0, 0))
        sh.paste((0, 0, 0, 190), (0, 8), im)
        sh = sh.filter(ImageFilter.GaussianBlur(14))
        sh.alpha_composite(im)
        im = sh
    return im


def tag_sprite(text, size, fg, bg, rot=0.0, pad=(36, 18)):
    f = fit_font([text], "Black", size, 960 - pad[0] * 2)
    tw = f.getlength(text); bb = f.getbbox(text); th = bb[3] - bb[1]
    lay = Image.new("RGBA", (int(tw + pad[0] * 2), int(th + pad[1] * 2)), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    d.rounded_rectangle((0, 0, lay.width - 1, lay.height - 1), 18, fill=bg + (255,))
    d.text((pad[0], pad[1] - bb[1]), text, font=f, fill=fg + (255,))
    if rot:
        lay = lay.rotate(rot, resample=Image.BICUBIC, expand=True)
    return shadow_sprite(lay, 36, 18, blur=16, alpha=160, off=(0, 14))


def label_sprite(text, size=30):
    f = font("ExtraBold", size)
    w = int(f.getlength(text)); h = f.getmetrics()[0] + f.getmetrics()[1]
    im = Image.new("RGBA", (w + 44, h + 22), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, im.width - 1, im.height - 1), im.height // 2, fill=(0, 0, 0, 175))
    d.text((22, 9), text, font=f, fill=(255, 255, 255, 235))
    return im


def card_sprite(title, subtitle, accent, dark=(22, 22, 22), text=(255, 255, 255), width=880):
    ft = fit_font([title], "Black", 70, width - 120)
    fs = fit_font([subtitle], "ExtraBold", 46, width - 120) if subtitle else None
    h = 70 + ft.size + (fs.size + 24 if fs else 0) + 50
    inner = Image.new("RGBA", (width, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(inner)
    d.rounded_rectangle((0, 0, width - 1, h - 1), 34, fill=dark + (240,), outline=accent + (255,), width=4)
    d.rounded_rectangle((0, 18, 12, h - 18), 6, fill=accent + (255,))
    d.text((56, 44), title, font=ft, fill=text + (255,))
    if fs:
        d.text((56, 44 + ft.size + 24), subtitle, font=fs, fill=accent + (255,))
    return shadow_sprite(inner, 50, 34)


def vignette_layer(W, H, strength=150):
    m = Image.new("L", (W, H), 0)
    ImageDraw.Draw(m).ellipse((-W * 0.35, -H * 0.2, W * 1.35, H * 1.2), fill=255)
    m = m.filter(ImageFilter.GaussianBlur(220))
    v = Image.new("RGBA", (W, H), (0, 0, 0, strength))
    v.putalpha(ImageChops.multiply(v.getchannel("A"), ImageChops.invert(m)))
    return v


def brand_background(W, H, bg, accent):
    c = Image.new("RGBA", (W, H), bg + (255,))
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    cx, cy, r = W * 0.5, H * 0.35, 640
    ImageDraw.Draw(lay).ellipse((cx - r, cy - r, cx + r, cy + r), fill=accent + (70,))
    c.alpha_composite(lay.filter(ImageFilter.GaussianBlur(260)))
    return c


def draw_grid(canvas, t, step=90):
    g = Image.new("RGBA", canvas.size, (0, 0, 0, 0)); d = ImageDraw.Draw(g)
    off = int(t * 24) % step
    for x in range(-step, canvas.width + step, step):
        d.line((x + off, 0, x + off, canvas.height), fill=(255, 255, 255, 10), width=1)
    for y in range(-step, canvas.height + step, step):
        d.line((0, y + off, canvas.width, y + off), fill=(255, 255, 255, 10), width=1)
    canvas.alpha_composite(g)


def counter_text(prefix, value, suffix, decimals=0, sep=","):
    if decimals:
        s = f"{value:,.{decimals}f}"
    else:
        s = f"{int(round(value)):,}"
    s = s.replace(",", "\0").replace(".", "," if sep == "." else ".").replace("\0", sep) if sep != "," else s
    return f"{prefix}{s}{suffix}"

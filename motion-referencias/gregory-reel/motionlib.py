"""Peças de motion do Reel Athenas AI x Gregory (PIL). Usado pelos quadros de estilo e pelo render final."""
import math, os
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageChops

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IMG = os.path.join(BASE, "img")
FONTS = r"C:\GitHub\media_flow\video\vsl-mentoria\ferramentas\fonts"
W, H, FPS = 1080, 1920, 30

# cores tiradas dos pixels do logo
CIANO = (0x5C, 0xF2, 0xF8)      # "AI" (pixel mais cheio)
PRETO = (0x16, 0x16, 0x16)      # emblema / texto ATHENAS (#161616 e #1A1A1A)
CLARO = (0xE6, 0xF1, 0xFE)      # fundo do logo
BRANCO = (255, 255, 255)
FUNDO = (0x0B, 0x0C, 0x0E)      # preto de fundo do vídeo (derivado do #161616)


def font(peso, tam):
    return ImageFont.truetype(os.path.join(FONTS, f"Montserrat-{peso}.ttf"), tam)


# ---------- easing (motion 1.2x–1.5x: durações base / 1.35) ----------
VEL = 1.35
def dur(base_s):
    return base_s / VEL
def ease_out(t):
    t = min(max(t, 0.0), 1.0); return 1 - (1 - t) ** 3
def ease_back(t, s=1.4):
    t = min(max(t, 0.0), 1.0); return 1 + (s + 1) * (t - 1) ** 3 + s * (t - 1) ** 2
def prog(t, t0, base_s):
    return min(max((t - t0) / dur(base_s), 0.0), 1.0)


# ---------- fontes de imagem ----------
_cache = {}
def img(nome):
    if nome not in _cache:
        _cache[nome] = Image.open(os.path.join(IMG, nome)).convert("RGB")
    return _cache[nome]

def convite():
    return img("convite-gregory.webp")

def gregory():
    return convite().crop((100, 641, 537, 1078))  # foto dentro da moldura preta

def comentario(nome):
    corte = {"jzuppelari": 228, "biodepressina": 168, "edilberto": 388}[nome]
    im = img(f"comentario-{nome}.png")
    return im.crop((0, 0, im.width, corte))

def logo(alvo_w, fundo_transp=True):
    """logo em alta (LANCZOS) com o fundo azul-claro virando transparência"""
    lg = img("athenas-logo.png").crop((22, 22, 168, 57))
    esc = alvo_w / lg.width
    big = lg.resize((alvo_w, round(lg.height * esc)), Image.LANCZOS).convert("RGBA")
    if fundo_transp:
        px = big.load()
        for y in range(big.height):
            for x in range(big.width):
                r, g, b, _ = px[x, y]
                d = abs(r - CLARO[0]) + abs(g - CLARO[1]) + abs(b - CLARO[2])
                px[x, y] = (r, g, b, max(0, min(255, int(d * 2.2))))
    return big


# ---------- utilidades de desenho ----------
def cover(im, w, h, zoom=1.0, fx=0.5, fy=0.5):
    s = max(w / im.width, h / im.height) * zoom
    r = im.resize((max(1, round(im.width * s)), max(1, round(im.height * s))), Image.LANCZOS)
    x = round((r.width - w) * fx); y = round((r.height - h) * fy)
    return r.crop((x, y, x + w, y + h))

def rounded(im, rad):
    m = Image.new("L", im.size, 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, im.width - 1, im.height - 1), rad, fill=255)
    out = im.convert("RGBA"); out.putalpha(m); return out

def sombra(canvas, box, rad=40, blur=40, alpha=170, off=(0, 18)):
    lay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    x0, y0, x1, y1 = box
    ImageDraw.Draw(lay).rounded_rectangle((x0 + off[0], y0 + off[1], x1 + off[0], y1 + off[1]), rad, fill=(0, 0, 0, alpha))
    canvas.alpha_composite(lay.filter(ImageFilter.GaussianBlur(blur)))

def glow_borda(canvas, box, rad, cor=CIANO, larg=6, blur=22):
    lay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    ImageDraw.Draw(lay).rounded_rectangle(box, rad, outline=cor + (255,), width=larg * 3)
    canvas.alpha_composite(lay.filter(ImageFilter.GaussianBlur(blur)))
    ImageDraw.Draw(canvas).rounded_rectangle(box, rad, outline=cor + (255,), width=larg)

def fundo_marca(t=0.0, foco=(0.5, 0.35)):
    """preto com brilho ciano suave que respira + grade fina (cara de laboratório)"""
    c = Image.new("RGBA", (W, H), FUNDO + (255,))
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
    cx, cy = W * foco[0], H * foco[1]; r = 620 + 30 * math.sin(t * 2.2)
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=CIANO + (70,))
    c.alpha_composite(lay.filter(ImageFilter.GaussianBlur(260)))
    g = Image.new("RGBA", (W, H), (0, 0, 0, 0)); dg = ImageDraw.Draw(g)
    off = int(t * 24) % 90
    for x in range(-90, W + 90, 90):
        dg.line((x + off, 0, x + off, H), fill=(255, 255, 255, 10), width=1)
    for y in range(-90, H + 90, 90):
        dg.line((0, y + off, W, y + off), fill=(255, 255, 255, 10), width=1)
    c.alpha_composite(g)
    return c

def vinheta(canvas, forca=150):
    m = Image.new("L", (W, H), 0); d = ImageDraw.Draw(m)
    d.ellipse((-W * 0.35, -H * 0.2, W * 1.35, H * 1.2), fill=255)
    m = m.filter(ImageFilter.GaussianBlur(220))
    preto = Image.new("RGBA", (W, H), (0, 0, 0, forca))
    preto.putalpha(ImageChops.multiply(preto.getchannel("A"), ImageChops.invert(m)))
    canvas.alpha_composite(preto)

def texto_c(canvas, txt, y, tam, cor=BRANCO, peso="Black", sombra_txt=True, contorno=0, cor_cont=PRETO, escala=1.0, alpha=255, larg_max=980):
    f = font(peso, max(8, round(tam * escala)))
    while f.getlength(txt) > larg_max and f.size > 30:
        f = font(peso, f.size - 4)
    d = ImageDraw.Draw(canvas)
    w = f.getlength(txt); x = (W - w) / 2
    if sombra_txt:
        lay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        ImageDraw.Draw(lay).text((x, y + 8), txt, font=f, fill=(0, 0, 0, int(200 * alpha / 255)))
        canvas.alpha_composite(lay.filter(ImageFilter.GaussianBlur(14)))
    if alpha < 255:
        lay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        ImageDraw.Draw(lay).text((x, y), txt, font=f, fill=cor + (alpha,), stroke_width=contorno, stroke_fill=cor_cont + (alpha,))
        canvas.alpha_composite(lay)
    else:
        d.text((x, y), txt, font=f, fill=cor, stroke_width=contorno, stroke_fill=cor_cont)
    return f.getbbox(txt)

def tarja(canvas, txt, cy, tam=92, fg=PRETO, bg=CIANO, escala=1.0, rot=0.0, pad=(36, 18)):
    """destaque: palavra-chave em tarja ciano, com leve rotação"""
    f = font("Black", round(tam * escala))
    while f.getlength(txt) + pad[0] * 2 > 960 and f.size > 30:
        f = font("Black", f.size - 4)
    tw = f.getlength(txt); bb = f.getbbox(txt); th = bb[3] - bb[1]
    lay = Image.new("RGBA", (int(tw + pad[0] * 2), int(th + pad[1] * 2)), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    d.rounded_rectangle((0, 0, lay.width - 1, lay.height - 1), 18, fill=bg + (255,))
    d.text((pad[0], pad[1] - bb[1]), txt, font=f, fill=fg)
    if rot:
        lay = lay.rotate(rot, resample=Image.BICUBIC, expand=True)
    sh = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    x = (W - lay.width) // 2; y = int(cy - lay.height / 2)
    sh.paste((0, 0, 0, 160), (x, y + 14), lay)
    canvas.alpha_composite(sh.filter(ImageFilter.GaussianBlur(16)))
    canvas.alpha_composite(lay, (x, y))

def legenda(canvas, palavras_vis, atual, y=1440):
    """legenda palavra por palavra: até 3 palavras, a atual em ciano e maior (pop)"""
    if not palavras_vis:
        return
    ws = [p.upper() for p in palavras_vis]
    tam = 92; esp = 26
    while True:
        f = font("Black", tam); fa = font("Black", round(tam * 1.13))
        larg = [(fa if i == atual else f).getlength(w) for i, w in enumerate(ws)]
        total = sum(larg) + esp * (len(ws) - 1)
        if total <= 980 or tam <= 50:
            break
        tam -= 4
    x = (W - total) / 2
    d = ImageDraw.Draw(canvas)
    for i, w in enumerate(ws):
        ff = fa if i == atual else f
        yy = y - (8 if i == atual else 0)
        d.text((x, yy), w, font=ff, fill=CIANO if i == atual else BRANCO, stroke_width=9, stroke_fill=(0, 0, 0))
        x += larg[i] + esp

def logo_canto(canvas, alpha=0.55):
    lg = logo(230)
    a = lg.getchannel("A").point(lambda v: int(v * alpha)); lg.putalpha(a)
    pill = Image.new("RGBA", (lg.width + 36, lg.height + 26), (0, 0, 0, 0))
    ImageDraw.Draw(pill).rounded_rectangle((0, 0, pill.width - 1, pill.height - 1), 22, fill=CLARO + (int(255 * alpha * 0.85),))
    pill.alpha_composite(lg, (18, 13))
    canvas.alpha_composite(pill, (W - pill.width - 44, 70))

def etiqueta_fonte(canvas, y=1340, alpha=255):
    f = font("ExtraBold", 30); txt = "Fonte: @ifgw.unicamp no Instagram"
    w = f.getlength(txt)
    lay = Image.new("RGBA", canvas.size, (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
    x = (W - w) / 2
    d.rounded_rectangle((x - 22, y - 12, x + w + 22, y + 46), 29, fill=(0, 0, 0, int(170 * alpha / 255)))
    d.text((x, y), txt, font=f, fill=(255, 255, 255, int(230 * alpha / 255)))
    canvas.alpha_composite(lay)

def coracao(canvas, cx, cy, s, cor=(255, 48, 84)):
    d = ImageDraw.Draw(canvas)
    r = s * 0.28
    d.ellipse((cx - s * 0.5, cy - s * 0.35, cx - s * 0.5 + 2 * r, cy - s * 0.35 + 2 * r), fill=cor)
    d.ellipse((cx + s * 0.5 - 2 * r, cy - s * 0.35, cx + s * 0.5, cy - s * 0.35 + 2 * r), fill=cor)
    d.polygon([(cx - s * 0.49, cy - s * 0.12), (cx + s * 0.49, cy - s * 0.12), (cx, cy + s * 0.48)], fill=cor)

def trinca(canvas, cx, cy, prog_, seed=7):
    """linhas de vidro trincando a partir de (cx, cy)"""
    import random
    rnd = random.Random(seed)
    lay = Image.new("RGBA", canvas.size, (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
    for k in range(13):
        ang = k / 13 * 2 * math.pi + rnd.uniform(-0.2, 0.2)
        x, y = cx, cy; L = rnd.uniform(380, 900) * prog_
        passos = 6
        for _ in range(passos):
            ang += rnd.uniform(-0.35, 0.35)
            nx = x + math.cos(ang) * L / passos; ny = y + math.sin(ang) * L / passos
            d.line((x, y, nx, ny), fill=(255, 255, 255, 235), width=5)
            x, y = nx, ny
    for rr in (90, 190):
        rr2 = rr * prog_
        d.ellipse((cx - rr2, cy - rr2, cx + rr2, cy + rr2), outline=(255, 255, 255, 120), width=3)
    glow = lay.filter(ImageFilter.GaussianBlur(10))
    canvas.alpha_composite(glow); canvas.alpha_composite(lay)

def flash(canvas, a):
    if a > 0:
        canvas.alpha_composite(Image.new("RGBA", canvas.size, (255, 255, 255, int(255 * a))))

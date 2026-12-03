"""Unscrollable: Reel tutorial de instalação (1080x1920, 30 fps). Versão do agente motion antigo.

Toda cena e todo texto entram no tempo de uma PALAVRA do áudio final (words.json do faster-whisper).
uso:
  python render.py check            -> confere índices, ritmo (<=3 s) e gera work/sincronia.csv
  python render.py frames t1 t2 ... -> PNG de quadros soltos (conferência)
  python render.py video            -> work/video_sem_audio.mp4 (4 processos, segmentos + concat)
"""
import csv, json, math, os, random, re, subprocess, sys, wave
from functools import lru_cache
from multiprocessing import Pool
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageChops, ImageFont

BASE = r"C:\Users\user\Videos\Unscrollable\install-tutorial-antigo"
SRC = r"C:\Users\user\Videos\Unscrollable\install-tutorial"
WORK = os.path.join(BASE, "work")
FONTS = r"C:\GitHub\media_flow\video\vsl-mentoria\ferramentas\fonts"
ICON = r"C:\GitHub\unscrollable\dist\mcpb-stage\icon.png"
VOZ = os.path.join(SRC, "voice_final.wav")
W, H, FPS = 1080, 1920, 30
TOTAL = 43.8                       # voz 41,3 s + ~2,5 s de final
NQ = round(TOTAL * FPS)
CAP_Y = 1495                       # legenda no terço inferior

# paleta Isa Grace
CARMIM = (0xC1, 0x12, 0x1F); PRETO = (0x0F, 0x0D, 0x0E); ESCURO = (0x1C, 0x17, 0x18)
BLUSH = (0xFB, 0xF5, 0xF3); BRANCO = (255, 255, 255)
CINZA = (0x6B, 0x5E, 0x60); BORDA = (0xEA, 0xDD, 0xDA); CROMO = (0xF6, 0xEE, 0xEC); GRAFITE = (0x3A, 0x30, 0x32)

# ---------- palavras (faster-whisper no voice_final.wav) ----------
P = json.load(open(os.path.join(SRC, "words.json"), encoding="utf-8"))
P_ORIG = [dict(p) for p in P]
# whisper colou "Agent" (i=101) em "like." (29,98 s). Na forma de onda: "like." acaba em 30,30 e "Agent" começa em 30,68.
CORRECOES = {100: ("end", 30.30), 101: ("start", 30.68)}
for _i, (_k, _v) in CORRECOES.items():
    P[_i][_k] = _v
norm = lambda s: re.sub(r"[^\w]", "", s.lower())


def w(i, esperado):
    if norm(P[i]["w"]) != norm(esperado):
        raise SystemExit(f"índice {i}: esperava '{esperado}', achei '{P[i]['w']}'")
    return P[i]["start"]


# palavras da legenda: "-click" e "-in" grudam na anterior
PL = []
for p in P:
    if p["w"].startswith("-") and PL:
        PL[-1] = (PL[-1][0] + p["w"], PL[-1][1], p["end"])
    else:
        PL.append((p["w"], p["start"], p["end"]))

# ---------- easing (motion 1.35x com ease-out) ----------
VEL = 1.35
def dur(b): return b / VEL
def eo(x):
    x = min(max(x, 0.0), 1.0); return 1 - (1 - x) ** 3
def eb(x, s=1.5):
    x = min(max(x, 0.0), 1.0); return 1 + (s + 1) * (x - 1) ** 3 + s * (x - 1) ** 2
def eio(x):
    x = min(max(x, 0.0), 1.0); return x * x * (3 - 2 * x)
def lerp(a, b, p): return a + (b - a) * p


@lru_cache(maxsize=64)
def font(peso, tam):
    return ImageFont.truetype(os.path.join(FONTS, f"Montserrat-{peso}.ttf"), tam)


# ======================================================================
# utilidades
# ======================================================================
class DR:
    """desenho translúcido: desenha numa camada e compõe sobre o quadro quando sai de uso (del)"""
    def __init__(self, c):
        self.c = c; self.l = Image.new("RGBA", c.size, (0, 0, 0, 0)); self.d = ImageDraw.Draw(self.l)

    def __getattr__(self, n):
        return getattr(self.d, n)

    def __del__(self):
        self.c.alpha_composite(self.l)


def comp(c, lay, x, y):
    x, y = int(round(x)), int(round(y))
    sx0, sy0 = max(0, -x), max(0, -y)
    sx1, sy1 = min(lay.width, W - x), min(lay.height, H - y)
    if sx1 <= sx0 or sy1 <= sy0:
        return
    part = lay if (sx0, sy0, sx1, sy1) == (0, 0, lay.width, lay.height) else lay.crop((sx0, sy0, sx1, sy1))
    c.alpha_composite(part, (x + sx0, y + sy0))


def put(c, lay, cx, cy, esc=1.0, alpha=1.0, rot=0.0):
    if esc <= 0.01 or alpha <= 0.01:
        return
    if abs(esc - 1) > 0.004:
        lay = lay.resize((max(1, round(lay.width * esc)), max(1, round(lay.height * esc))), Image.BILINEAR)
    if rot:
        lay = lay.rotate(rot, resample=Image.BICUBIC, expand=True)
    if alpha < 0.999:
        lay = lay.copy(); lay.putalpha(lay.getchannel("A").point(lambda v: int(v * alpha)))
    comp(c, lay, cx - lay.width / 2, cy - lay.height / 2)


def com_sombra(core, blur=22, alpha=150, off=16, m=56):
    lay = Image.new("RGBA", (core.width + 2 * m, core.height + 2 * m), (0, 0, 0, 0))
    lay.paste((0, 0, 0, alpha), (m, m + off, m + core.width, m + off + core.height), core.getchannel("A"))
    lay = lay.filter(ImageFilter.GaussianBlur(blur))
    lay.alpha_composite(core, (m, m))
    return lay


def pop(t, t0, base=0.3):
    if t0 is None or t < t0:
        return 0.0, 0.0
    return 0.55 + 0.45 * eb((t - t0) / dur(base)), min(1.0, (t - t0) / dur(0.1))


def sai(t, t_out, base=0.16):
    if t_out is None or t < t_out:
        return 1.0
    return max(0.0, 1 - (t - t_out) / dur(base))


# ---------- textos ----------
@lru_cache(maxsize=256)
def L_texto(txt, tam, cor=BRANCO, peso="Black", larg_max=980):
    f = font(peso, tam)
    while f.getlength(txt) > larg_max and f.size > 30:
        f = font(peso, f.size - 4)
    bb = f.getbbox(txt); pad = 40
    lw, lh = bb[2] - bb[0] + 2 * pad, bb[3] - bb[1] + 2 * pad
    sa = 60 if cor == PRETO else 190
    sh = Image.new("RGBA", (lw, lh), (0, 0, 0, 0))
    ImageDraw.Draw(sh).text((pad - bb[0], pad - bb[1] + 8), txt, font=f, fill=(0, 0, 0, sa))
    lay = sh.filter(ImageFilter.GaussianBlur(13))
    ImageDraw.Draw(lay).text((pad - bb[0], pad - bb[1]), txt, font=f, fill=cor + (255,))
    return lay


@lru_cache(maxsize=128)
def L_tarja(txt, tam=120, rot=-3.0, fg=BRANCO, bg=CARMIM):
    f = font("Black", tam); pad = (40, 22)
    while f.getlength(txt) + pad[0] * 2 > 960 and f.size > 30:
        f = font("Black", f.size - 4)
    bb = f.getbbox(txt); tw, th = bb[2] - bb[0], bb[3] - bb[1]
    core = Image.new("RGBA", (tw + pad[0] * 2, th + pad[1] * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(core)
    d.rounded_rectangle((0, 0, core.width - 1, core.height - 1), 22, fill=bg + (255,))
    d.text((pad[0] - bb[0], pad[1] - bb[1]), txt, font=f, fill=fg + (255,))
    if rot:
        core = core.rotate(rot, resample=Image.BICUBIC, expand=True)
    return com_sombra(core, 16, 160, 14, 40)


@lru_cache(maxsize=64)
def L_pill(txt, tam=56, fg=BRANCO, bg=PRETO, peso="Black", padx=34, pady=18, bga=255):
    f = font(peso, tam); bb = f.getbbox(txt)
    core = Image.new("RGBA", (bb[2] - bb[0] + 2 * padx, bb[3] - bb[1] + 2 * pady), (0, 0, 0, 0))
    d = ImageDraw.Draw(core)
    d.rounded_rectangle((0, 0, core.width - 1, core.height - 1), core.height // 2, fill=bg + (bga,))
    d.text((padx - bb[0], pady - bb[1]), txt, font=f, fill=fg + (255,))
    return com_sombra(core, 12, 110, 8, 30)


def txt_pop(c, t, t0, txt, cy, tam=140, cor=BRANCO, t_out=None, cx=W / 2):
    e, a = pop(t, t0); a *= sai(t, t_out)
    if a > 0:
        put(c, L_texto(txt, tam, cor), cx, cy + 30 * (1 - eo((t - t0) / dur(0.25))), e, a)


def tarja_pop(c, t, t0, txt, cy, tam, rot, fg, bg, t_out=None, cx=W / 2):
    e, a = pop(t, t0, 0.3); a *= sai(t, t_out)
    if a > 0:
        put(c, L_tarja(txt, tam, rot, fg, bg), cx, cy, e, a)


def pill_pop(c, t, t0, txt, cx, cy, tam=60, fg=BRANCO, bg=PRETO, t_out=None, peso="Black"):
    e, a = pop(t, t0, 0.28); a *= sai(t, t_out)
    if a > 0:
        put(c, L_pill(txt, tam, fg, bg, peso), cx, cy, e, a)


TX = {"dark": BRANCO, "blush": PRETO, "red": BRANCO}
TJ = {"dark": (BRANCO, CARMIM), "blush": (BRANCO, CARMIM), "red": (CARMIM, BRANCO)}


def ilustracao(c, alpha=1.0):
    put(c, L_pill("Illustration", 28, BRANCO, ESCURO, "ExtraBold", 22, 10, 215), W / 2, 212, 1.0, 0.9 * alpha)


# ---------- ícones (desenhados em 2x, nada baixado) ----------
@lru_cache(maxsize=96)
def I(nome, s, cor=CARMIM, fg=BRANCO, sombra=False):
    S = s * 2; m = 8
    lay = Image.new("RGBA", (S + 2 * m, S + 2 * m), (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
    k = cor + (255,); f = fg + (255,)
    X = lambda a: m + a * S
    if nome in ("play", "check", "arrow_down", "bolt", "star", "mic", "close", "refresh"):
        d.ellipse((m, m, m + S, m + S), fill=k)
    if nome == "play":
        d.polygon([(X(.39), X(.27)), (X(.39), X(.73)), (X(.76), X(.5))], fill=f)
    elif nome == "check":
        d.line([(X(.27), X(.52)), (X(.44), X(.69)), (X(.74), X(.34))], fill=f, width=int(S * .11), joint="curve")
    elif nome == "arrow_down":
        d.line([(X(.5), X(.2)), (X(.5), X(.6))], fill=f, width=int(S * .11))
        d.polygon([(X(.27), X(.5)), (X(.73), X(.5)), (X(.5), X(.8))], fill=f)
    elif nome == "bolt":
        d.polygon([(X(.58), X(.14)), (X(.29), X(.56)), (X(.48), X(.56)), (X(.41), X(.87)), (X(.72), X(.43)), (X(.53), X(.43)), (X(.63), X(.14))], fill=f)
    elif nome == "star":
        pts = []
        for j in range(10):
            r = .34 if j % 2 == 0 else .15; a = -math.pi / 2 + j * math.pi / 5
            pts.append((X(.5 + r * math.cos(a)), X(.53 + r * math.sin(a))))
        d.polygon(pts, fill=f)
    elif nome == "mic":
        lw = int(S * .055)
        d.rounded_rectangle((X(.39), X(.18), X(.61), X(.58)), radius=int(S * .11), fill=f)
        d.arc((X(.29), X(.34), X(.71), X(.70)), 0, 180, fill=f, width=lw)
        d.line([(X(.5), X(.70)), (X(.5), X(.81))], fill=f, width=lw)
        d.line([(X(.37), X(.81)), (X(.63), X(.81))], fill=f, width=lw)
    elif nome == "close":
        lw = int(S * .1)
        d.line([(X(.32), X(.32)), (X(.68), X(.68))], fill=f, width=lw)
        d.line([(X(.68), X(.32)), (X(.32), X(.68))], fill=f, width=lw)
    elif nome == "refresh":
        lw = int(S * .085)
        d.arc((X(.25), X(.25), X(.75), X(.75)), 60, 340, fill=f, width=lw)
        a = math.radians(340); px, py = X(.5 + .25 * math.cos(a)), X(.5 + .25 * math.sin(a))
        tx, ty = -math.sin(a), math.cos(a)  # tangente (sentido horário na tela)
        nx, ny = math.cos(a), math.sin(a)
        L = S * .16
        d.polygon([(px + tx * L * 0.9, py + ty * L * 0.9), (px + nx * L * 0.7, py + ny * L * 0.7), (px - nx * L * 0.7, py - ny * L * 0.7)], fill=f)
    elif nome == "ban":
        lw = int(S * .1)
        d.ellipse((m + lw / 2, m + lw / 2, m + S - lw / 2, m + S - lw / 2), outline=k, width=lw)
        d.line([(X(.2), X(.2)), (X(.8), X(.8))], fill=k, width=lw)
    elif nome == "heart":
        r = S * 0.27
        d.ellipse((X(.02), X(.12), X(.02) + 2 * r, X(.12) + 2 * r), fill=k)
        d.ellipse((X(.98) - 2 * r, X(.12), X(.98), X(.12) + 2 * r), fill=k)
        d.polygon([(X(.035), X(.42)), (X(.965), X(.42)), (X(.5), X(.95))], fill=k)
    elif nome == "pin":
        d.ellipse((X(.17), X(.02), X(.83), X(.68)), fill=k)
        d.polygon([(X(.22), X(.47)), (X(.78), X(.47)), (X(.5), X(.98))], fill=k)
        d.ellipse((X(.37), X(.22), X(.63), X(.48)), fill=f)
    elif nome == "photo":
        d.rounded_rectangle((m, m, m + S, m + S), radius=int(S * .24), fill=k)
        d.ellipse((X(.6), X(.2), X(.78), X(.38)), fill=f)
        d.polygon([(X(.14), X(.8)), (X(.4), X(.42)), (X(.62), X(.8))], fill=f)
        d.polygon([(X(.45), X(.8)), (X(.66), X(.52)), (X(.86), X(.8))], fill=f)
    elif nome == "cursor":
        pts = [(0, 0), (0, .80), (.2, .62), (.33, .93), (.46, .87), (.34, .58), (.58, .58)]
        d.polygon([(m + x * S * .9, m + y * S * .9) for x, y in pts], fill=(255, 255, 255, 255), outline=(0, 0, 0, 255), width=int(S * .045))
    out = lay.resize((lay.width // 2, lay.height // 2), Image.LANCZOS)
    return com_sombra(out, 14, 130, 10, 40) if sombra else out


def cursor(c, x, y, s=86, esc=1.0):
    lay = I("cursor", s, sombra=True)
    if abs(esc - 1) > 0.01:
        lay = lay.resize((round(lay.width * esc), round(lay.height * esc)), Image.BILINEAR)
    comp(c, lay, x - (40 + 4) * esc, y - (40 + 4) * esc)


def ripple(c, t, t0, x, y, cor=CARMIM, rmax=150):
    k = t - t0
    if k < 0 or k > 0.5:
        return
    d = DR(c)
    for j, atraso in enumerate((0, 0.08)):
        q = (k - atraso) / 0.42
        if 0 <= q <= 1:
            r = 20 + rmax * eo(q)
            d.ellipse((x - r, y - r, x + r, y + r), outline=cor + (int(230 * (1 - q)),), width=8 - 3 * j)


# ---------- imagens do projeto (com sombra) ----------
@lru_cache(maxsize=32)
def A(nome, larg, corte=None):
    im = Image.open(os.path.join(SRC, nome)).convert("RGBA")
    if corte:
        im = im.crop(corte)
    im = im.resize((larg, round(im.height * larg / im.width)), Image.LANCZOS)
    return com_sombra(im, 26, 140, 20, 60), 60


def pt(cx, cy, lay, mg, ax, ay, z=1.0):
    """ponto (ax, ay) da imagem -> tela, com a imagem centrada em (cx, cy) e escala z"""
    return cx + (ax + mg - lay.width / 2) * z, cy + (ay + mg - lay.height / 2) * z


@lru_cache(maxsize=1)
def ICONE_APP():
    return Image.open(ICON).convert("RGBA")


@lru_cache(maxsize=4)
def L_icone_app(s):
    return com_sombra(ICONE_APP().resize((s, s), Image.LANCZOS), 14, 120, 8, 30)


@lru_cache(maxsize=8)
def L_janela(wd, ht, zona=False):
    core = Image.new("RGBA", (wd, ht), (0, 0, 0, 0)); d = ImageDraw.Draw(core)
    d.rounded_rectangle((0, 0, wd - 1, ht - 1), 36, fill=BRANCO + (255,), outline=BORDA + (255,), width=3)
    d.rounded_rectangle((2, 2, wd - 3, 70), 34, fill=CROMO + (255,)); d.rectangle((2, 40, wd - 3, 70), fill=CROMO + (255,))
    for j, cor in enumerate(((0xFF, 0x5F, 0x57), (0xFE, 0xBC, 0x2E), (0x28, 0xC8, 0x40))):
        d.ellipse((34 + j * 40, 24, 58 + j * 40, 48), fill=cor + (255,))
    if zona:  # área tracejada para soltar o arquivo
        x0, y0, x1, y1 = 70, 120, wd - 70, ht - 60
        for x in range(x0 + 30, x1 - 30, 44):
            d.line((x, y0, x + 24, y0), fill=CINZA + (255,), width=5); d.line((x, y1, x + 24, y1), fill=CINZA + (255,), width=5)
        for y in range(y0 + 30, y1 - 30, 44):
            d.line((x0, y, x0, y + 24), fill=CINZA + (255,), width=5); d.line((x1, y, x1, y + 24), fill=CINZA + (255,), width=5)
        for (cx, cy, a0) in ((x0 + 30, y0 + 30, 180), (x1 - 30, y0 + 30, 270), (x1 - 30, y1 - 30, 0), (x0 + 30, y1 - 30, 90)):
            d.arc((cx - 30, cy - 30, cx + 30, cy + 30), a0, a0 + 90, fill=CINZA + (255,), width=5)
        ic = I("arrow_down", 120, BORDA, BRANCO)
        core.alpha_composite(ic, (int((x0 + x1) / 2 - ic.width / 2), int((y0 + y1) / 2 - ic.height / 2)))
    return com_sombra(core, 26, 140, 20, 60), 60


@lru_cache(maxsize=8)
def L_header(txt, icone):
    wd, ht = 860, 170
    core = Image.new("RGBA", (wd, ht), (0, 0, 0, 0)); d = ImageDraw.Draw(core)
    d.rounded_rectangle((0, 0, wd - 1, ht - 1), 44, fill=ESCURO + (255,), outline=GRAFITE + (255,), width=3)
    ic = I(icone, 112, CARMIM, BRANCO)
    core.alpha_composite(ic, (30, (ht - ic.height) // 2))
    f = font("Black", 76); bb = f.getbbox(txt)
    d.text((175 - bb[0], (ht - (bb[3] - bb[1])) / 2 - bb[1]), txt, font=f, fill=BRANCO + (255,))
    return com_sombra(core, 22, 150, 16, 50)


# ---------- fundo ----------
@lru_cache(maxsize=4)
def BG_glow(modo):
    g = Image.new("RGBA", ((W + 400) // 4, (H + 400) // 4), (0, 0, 0, 0)); d = ImageDraw.Draw(g)
    cx, cy, r = g.width / 2, g.height * 0.36, 165
    if modo == "dark":
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=CARMIM + (105,))
        d.ellipse((cx - 150 + 120, g.height * 0.82 - 90, cx + 150 + 120, g.height * 0.82 + 90), fill=CARMIM + (45,))
    elif modo == "blush":
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=CARMIM + (34,))
    else:
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(255, 92, 100, 120))
        d.ellipse((cx - 210, g.height * 0.86 - 120, cx + 210, g.height * 0.86 + 120), fill=PRETO + (110,))
    return g.filter(ImageFilter.GaussianBlur(55)).resize((W + 400, H + 400), Image.BILINEAR)


@lru_cache(maxsize=4)
def BG_dots(modo):
    cor = {"dark": (255, 255, 255, 20), "blush": PRETO + (26,), "red": (255, 255, 255, 34)}[modo]
    g = Image.new("RGBA", (W + 48, H + 48), (0, 0, 0, 0)); d = ImageDraw.Draw(g)
    for x in range(0, W + 49, 48):
        for y in range(0, H + 49, 48):
            d.ellipse((x - 2, y - 2, x + 2, y + 2), fill=cor)
    return g


@lru_cache(maxsize=1)
def VINHETA():
    m = Image.new("L", (W // 4, H // 4), 0)
    ImageDraw.Draw(m).ellipse((-W * 0.09, -H * 0.05, W * 0.34, H * 0.30), fill=255)
    m = m.filter(ImageFilter.GaussianBlur(55)).resize((W, H), Image.BILINEAR)
    v = Image.new("RGBA", (W, H), (0, 0, 0, 255)); v.putalpha(ImageChops.invert(m).point(lambda x: int(x * 0.6)))
    return v


BASE_COR = {"dark": PRETO, "blush": BLUSH, "red": CARMIM}


def fundo(t, modo):
    c = Image.new("RGBA", (W, H), BASE_COR[modo] + (255,))
    ox = 200 + 70 * math.sin(t * 0.9); oy = 200 + 90 * math.cos(t * 0.6)
    c.alpha_composite(BG_glow(modo).crop((int(ox), int(oy), int(ox) + W, int(oy) + H)))
    o = int(t * 16) % 48
    c.alpha_composite(BG_dots(modo).crop((o, o, o + W, o + H)))
    if modo != "blush":
        c.alpha_composite(VINHETA())
    return c


# ---------- efeitos ----------
def confete(c, t, t0, n=90, seed=3, dur_s=2.0, cores=(BRANCO, PRETO, BLUSH, (255, 190, 196))):
    if t < t0 or t > t0 + dur_s:
        return
    rnd = random.Random(seed); d = DR(c); k = t - t0
    for i in range(n):
        x0 = rnd.uniform(0, W); vx = rnd.uniform(-180, 180); vy = rnd.uniform(-1600, -700)
        y0 = rnd.uniform(1100, 1500); g = 2000
        x = x0 + vx * k; y = y0 + vy * k + g * k * k / 2
        cor = cores[i % len(cores)]
        s = rnd.uniform(10, 19); a = max(0.0, 1 - k / dur_s)
        ang = rnd.uniform(0, 6.28) + k * rnd.uniform(4, 9)
        pts = [(x + s * math.cos(ang + q), y + s * 0.5 * math.sin(ang + q)) for q in (0, 1.57, 3.14, 4.71)]
        d.polygon(pts, fill=cor + (int(255 * a),))


def brilhos(c, t, t0, cx, cy, n=10, seed=5, cor=BRANCO, raio=(160, 420)):
    if t < t0 or t > t0 + 1.0:
        return
    rnd = random.Random(seed); d = DR(c); k = (t - t0) / 1.0
    for i in range(n):
        ang = rnd.uniform(0, 6.28); r = rnd.uniform(*raio) * eo(k * 1.6)
        x, y = cx + r * math.cos(ang), cy + r * math.sin(ang) * 0.7
        s = rnd.uniform(14, 28) * (1 - k)
        d.polygon([(x, y - s), (x + s * 0.25, y), (x, y + s), (x - s * 0.25, y)], fill=cor + (235,))
        d.polygon([(x - s, y), (x, y + s * 0.25), (x + s, y), (x, y - s * 0.25)], fill=cor + (235,))


def aneis(c, t, cx, cy, cor=BRANCO, r0=170, r1=600, per=1.3, amax=110):
    d = DR(c)
    for k in range(3):
        q = (t / dur(per) + k / 3) % 1
        r = r0 + (r1 - r0) * q
        d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=cor + (int(amax * (1 - q)),), width=5)


@lru_cache(maxsize=1)
def ENV_VOZ():
    wv = wave.open(VOZ, "rb"); sr = wv.getframerate()
    a = np.frombuffer(wv.readframes(wv.getnframes()), np.int16).astype(np.float32) / 32768
    if wv.getnchannels() > 1:
        a = a.reshape(-1, wv.getnchannels()).mean(1)
    hop = sr // 100; n = len(a) // hop
    r = np.sqrt((a[: n * hop].reshape(n, hop) ** 2).mean(1))
    return np.clip(r / (np.percentile(r, 95) + 1e-9), 0, 1.2)


def env_voz(t):
    e = ENV_VOZ(); k = int(t * 100)
    return float(e[k]) if 0 <= k < len(e) else 0.0


# ======================================================================
# cenas  f(c, t, t0, m, **kw)
# ======================================================================
CENAS, EVENTOS, SONS, FX, MARCAS, CHIPS = [], [], [], [], [], []


def cena(i, pal, nome, modo, func, sfx="whoosh", **kw):
    t0 = w(i, pal)
    CENAS.append((t0, nome, modo, func, kw))
    EVENTOS.append((t0, f"[cena] {nome}", i))
    if sfx:
        SONS.append((t0, sfx))
    return t0


def ev(i, pal, rot, sfx="pop", fx=None):
    t0 = w(i, pal)
    EVENTOS.append((t0, rot, i))
    if sfx:
        SONS.append((t0, sfx))
    if fx:
        for f in fx.split("+"):
            FX.append((t0, f, 1.0))
    return t0


# 1 — gancho
def c_hook(c, t, t0, m, tm, tt, th):
    cx, cy = 540, 560
    aneis(c, t, cx, cy)
    pul = 1 + 0.04 * math.sin(t * 7)
    if t >= th:
        pul += 0.2 * (1 - eo((t - th) / dur(0.35)))
    put(c, I("play", 330, BRANCO, CARMIM, True), cx, cy, pul)
    if t >= th:  # setas para baixo em cascata
        d = DR(c)
        for j in range(3):
            q = ((t - th) * 2.2 - j * 0.22) % 1.0
            a = int(255 * min(1, (t - th) / dur(0.15)) * (0.35 + 0.65 * (1 - q)))
            y = 790 + j * 38 + 10 * q
            d.line([(500, y), (540, y + 30), (580, y)], fill=BRANCO + (a,), width=11, joint="curve")
    txt_pop(c, t, tm, "MAKE IT", 1000, 170, BRANCO)
    tarja_pop(c, t, tt, "TODAY", 1195, 190, -4, *TJ[m])


# 2 — Claude atualizado
def c_update(c, t, t0, m, tc, ti, tu):
    e, a = pop(t, t0, 0.32)
    base, mg = L_janela(820, 470)
    lay = base.copy(); d = ImageDraw.Draw(lay)
    ox, oy = mg, mg + 70
    d.rounded_rectangle((ox + 60, oy + 50, ox + 210, oy + 200), 38, fill=CROMO + (255,), outline=BORDA + (255,), width=3)
    ang = 0.0 if t >= tu else -(t - t0) * 400
    ic = I("refresh", 112, CARMIM, BRANCO).rotate(ang, resample=Image.BICUBIC)
    lay.alpha_composite(ic, (int(ox + 135 - ic.width / 2), int(oy + 125 - ic.height / 2)))
    f = font("Black", 76); d.text((ox + 250, oy + 78), "Claude", font=f, fill=PRETO + (255,))
    x0, x1, yb = ox + 60, ox + 760, oy + 268
    d.rounded_rectangle((x0, yb, x1, yb + 36), 18, fill=BORDA + (255,))
    p = 0.05 if t < ti else 0.05 + 0.95 * eio((t - ti) / max(0.2, tu - ti))
    d.rounded_rectangle((x0, yb, x0 + max(36, (x1 - x0) * p), yb + 36), 18, fill=CARMIM + (255,))
    put(c, lay, 540, 590, e, a)
    if t >= tu:
        ec, ac = pop(t, tu, 0.3)
        put(c, I("check", 110, CARMIM, BRANCO, True), 540 + 290, 590 - 235 + 70 + 125, ec, ac)
    ilustracao(c, a)
    txt_pop(c, t, tc, "CLAUDE", 1120, 150, TX[m])
    tarja_pop(c, t, tu, "UPDATED", 1290, 130, -3, *TJ[m])


# 3 — um arquivo
def c_download(c, t, t0, m, to, ts, tm, tw):
    p = eb((t - t0) / dur(0.5), 1.1)
    y = lerp(-420, 610, p) + 8 * math.sin(t * 3)
    lay, mg = A("file.png", 420)
    put(c, lay, 540, y)
    e, a = pop(t, t0)
    put(c, I("arrow_down", 120, CARMIM, BRANCO, True), 540, 238 + 16 * abs(math.sin((t - t0) * 5)), e, a)
    tarja_pop(c, t, to, "ONE FILE", 1110, 150, -3, *TJ[m])
    pill_pop(c, t, tm, "MAC", 300, 1300, 62)
    if t >= tw:
        e2, a2 = pop(t, tw)
        put(c, L_texto("+", 90, PRETO), 470, 1296, e2, a2)
    pill_pop(c, t, tw, "WINDOWS", 705, 1300, 62)


# 4 — duplo clique
def c_dbl(c, t, t0, m, t2):
    squ = 1.0
    for tc in (t0, t2):
        if 0 <= t - tc < 0.22:
            squ = min(squ, 1 - 0.07 * math.sin(math.pi * (t - tc) / 0.22))
    lay, mg = A("file.png", 470)
    put(c, lay, 540, 610, squ)
    tip = (630, 690)
    k = eo((t - t0) / dur(0.18))
    x, y = lerp(720, tip[0], k), lerp(800, tip[1], k)
    ripple(c, t, t0, *tip); ripple(c, t, t2, *tip)
    press = any(0 <= t - tc < 0.08 for tc in (t0, t2))
    cursor(c, x, y, 90, 0.88 if press else 1.0)
    tarja_pop(c, t, t0, "DOUBLE-CLICK", 1170, 140, -3, *TJ[m])


# 5 — tela de instalação (ilustração) + clicar em Install
INST_W = 900
INST_K = INST_W / 860


def c_install(c, t, t0, m, t_in, tb=None, tz=None, tk=None):
    lay, mg = A("install.png", INST_W)
    b_rel = ((650 * INST_K + mg) - lay.width / 2, (520 * INST_K + mg) - lay.height / 2)
    if tz is None:
        e, a = pop(t, t_in, 0.36); cx, cy, z = 540, 640, e
    else:
        p = eo((t - tz) / dur(0.45)); z = lerp(1, 1.3, p); a = 1.0
        ax, ay = lerp(540 + b_rel[0], 610, p), lerp(640 + b_rel[1], 760, p)
        cx, cy = ax - b_rel[0] * z, ay - b_rel[1] * z
    put(c, lay, cx, cy, z, a)
    bx, by = cx + b_rel[0] * z, cy + b_rel[1] * z
    bw, bh = 300 * INST_K * z, 100 * INST_K * z
    d = DR(c)
    if tb is not None and t >= tb:  # anéis chamando atenção para o botão
        for j in range(2):
            q = ((t - tb) / dur(0.9) + j / 2) % 1
            g = 8 + 50 * q
            d.rounded_rectangle((bx - bw / 2 - g, by - bh / 2 - g, bx + bw / 2 + g, by + bh / 2 + g), bh / 2 + g,
                                outline=CARMIM + (int(220 * (1 - q)),), width=6)
    if tk is not None:
        if 0 <= t - tk < 0.14:
            d.rounded_rectangle((bx - bw / 2, by - bh / 2, bx + bw / 2, by + bh / 2), bh / 2, fill=(0, 0, 0, 80))
    del d
    if tk is not None:
        ripple(c, t, tk, bx + 30, by + 10, BRANCO, 190)
        k = eo((t - tz) / max(0.05, tk - tz))
        cursor(c, lerp(960, bx + 30, k), lerp(1300, by + 10, k), 96, 0.88 if 0 <= t - tk < 0.08 else 1.0)
        if t >= tk + 0.12:
            ec, ac = pop(t, tk + 0.12, 0.3)
            put(c, I("check", 100, CARMIM, BRANCO, True), bx + bw / 2 - 10, by - bh / 2 - 10, ec, ac)
        tarja_pop(c, t, tz, "CLICK INSTALL", 1250, 140, -3, *TJ[m])
    ilustracao(c, a)


# 6 — ou arrastar o arquivo para a janela
@lru_cache(maxsize=2)
def L_ou(cor):
    lay = Image.new("RGBA", (700, 160), (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
    f = font("Black", 110); bb = f.getbbox("OR"); tw = bb[2] - bb[0]
    d.text(((700 - tw) / 2 - bb[0], 80 - (bb[3] - bb[1]) / 2 - bb[1]), "OR", font=f, fill=cor + (255,))
    d.rounded_rectangle((20, 74, (700 - tw) / 2 - 40, 86), 6, fill=CARMIM + (255,))
    d.rounded_rectangle(((700 + tw) / 2 + 40, 74, 680, 86), 6, fill=CARMIM + (255,))
    return lay


def c_drag(c, t, t0, m, td, tdrop):
    e, a = pop(t, t0, 0.32)
    lay, mg = L_janela(860, 560, True)
    cy = 600
    put(c, lay, 540, cy, e, a)
    zx, zy = 540, cy + 35 + 30
    zw, zh = 720, 380
    d = DR(c)
    if t >= tdrop:
        q = 1 - eo((t - tdrop) / dur(0.7))
        d.rounded_rectangle((zx - zw / 2, zy - zh / 2, zx + zw / 2, zy + zh / 2), 30,
                            fill=CARMIM + (int(30 + 90 * q),), outline=CARMIM + (255,), width=7)
    del d
    fl, fmg = A("file.png", 190)
    sx, sy = 205, 1010
    if t < td:
        fx_, fy_, fs, fa = sx, sy, *pop(t, t0, 0.3)
    elif t < tdrop:
        k = eio((t - td) / max(0.1, tdrop - td))
        fx_, fy_ = lerp(sx, zx, k), lerp(sy, zy, k) - 140 * math.sin(math.pi * k)
        fs, fa = 1.0 + 0.08 * math.sin(math.pi * k), 1.0
    else:
        k = eo((t - tdrop) / dur(0.3))
        fx_, fy_, fs, fa = zx, zy, 1 - 0.6 * k, 1 - k
    put(c, fl, fx_, fy_, fs, fa, rot=(-8 * math.sin(math.pi * eio((t - td) / max(0.1, tdrop - td)))) if td <= t < tdrop else 0)
    if td <= t < tdrop + 0.25:
        cursor(c, fx_ + 40, fy_ + 50, 86)
    if t >= tdrop + 0.12:
        ec, ac = pop(t, tdrop + 0.12, 0.3)
        put(c, I("check", 130, CARMIM, BRANCO, True), zx, zy, ec, ac)
    e2, a2 = pop(t, t0, 0.3)
    put(c, L_ou(TX[m]), 540, 1185, e2, a2)
    ilustracao(c, a)


# 7 — prepara tudo (primeira vez)
def c_setup(c, t, t0, m, tf, ts, tks):
    cx, cy, R = 540, 520, 200
    p = eio((t - t0) / max(0.5, tks[-1] - t0))
    S = 2; sz = (R + 40) * 2
    lay = Image.new("RGBA", (sz * S, sz * S), (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
    bb = (40 * S, 40 * S, (sz - 40) * S, (sz - 40) * S)
    d.ellipse(bb, outline=GRAFITE + (255,), width=24 * S)
    if p > 0.003:
        d.arc(bb, -90, -90 + 360 * p, fill=CARMIM + (255,), width=24 * S)
    lay = lay.resize((sz, sz), Image.LANCZOS)
    e, a = pop(t, t0, 0.32)
    put(c, lay, cx, cy, e, a)
    pul = 1 + 0.05 * math.sin((t - t0) * 9)
    put(c, I("bolt", 230, CARMIM, BRANCO, True), cx, cy, e * pul, a)
    # checklist (3 linhas, ticam nas palavras)
    larg = (430, 360, 470)
    for j in range(3):
        tj = tf + j * 0.07
        if t < tj:
            continue
        k = eo((t - tj) / dur(0.3)); al = min(1, (t - tj) / dur(0.12))
        y = 830 + j * 82; x0 = 300 + (1 - k) * 160
        d2 = DR(c)
        feito = t >= tks[j]
        d2.rounded_rectangle((x0 + 60, y - 13, x0 + 60 + larg[j], y + 13), 13,
                             fill=(BRANCO + (int(220 * al),)) if feito else (GRAFITE + (int(255 * al),)))
        if feito:
            ec, ac = pop(t, tks[j], 0.25)
            put(c, I("check", 58, CARMIM, BRANCO), x0 + 14, y, ec, ac * al)
        else:
            d2.ellipse((x0 - 15, y - 29, x0 + 43, y + 29), outline=GRAFITE + (int(255 * al),), width=6)
    tarja_pop(c, t, ts, "SETS EVERYTHING UP", 1200, 116, -3, *TJ[m])


# 8 — leva alguns minutos / não feche o app
@lru_cache(maxsize=2)
def L_relogio(s):
    S = 2; m = 10
    lay = Image.new("RGBA", ((s + 2 * m) * S, (s + 2 * m) * S), (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
    o = m * S; R = s * S / 2; cx = cy = o + R
    d.ellipse((o, o, o + s * S, o + s * S), fill=BRANCO + (255,))
    for k in range(12):
        a = k * math.pi / 6; r0 = R * (0.74 if k % 3 == 0 else 0.80); r1 = R * 0.88
        d.line((cx + r0 * math.cos(a), cy + r0 * math.sin(a), cx + r1 * math.cos(a), cy + r1 * math.sin(a)),
               fill=(CARMIM if k % 3 == 0 else BORDA) + (255,), width=int(S * (12 if k % 3 == 0 else 8)))
    return com_sombra(lay.resize((s + 2 * m, s + 2 * m), Image.LANCZOS), 20, 150, 14, 40)


def ponteiros(c, cx, cy, s, angm, angh, esc=1.0):
    S = 2; sz = int(s * S)
    lay = Image.new("RGBA", (sz, sz), (0, 0, 0, 0)); d = ImageDraw.Draw(lay); o = sz / 2
    for ang, L, lw, cor in ((angh, 0.24, 16, PRETO), (angm, 0.36, 11, PRETO)):
        a = math.radians(ang - 90)
        d.line((o, o, o + L * sz * math.cos(a), o + L * sz * math.sin(a)), fill=cor + (255,), width=lw * S)
    d.ellipse((o - 18 * S, o - 18 * S, o + 18 * S, o + 18 * S), fill=CARMIM + (255,))
    put(c, lay.resize((s, s), Image.LANCZOS), cx, cy, esc)


def c_minutes(c, t, t0, m, tf, td, tc):
    e, a = pop(t, t0, 0.34)
    x = 540 if t < td else lerp(540, 330, eo((t - td) / dur(0.4)))
    esc = e * (1 if t < td else lerp(1, 0.8, eo((t - td) / dur(0.4))))
    put(c, L_relogio(380), x, 560, esc, a)
    if a > 0:
        ponteiros(c, x, 560, 380, (t - t0) * 330, (t - t0) * 28, esc)
    if t >= tc:
        e2, a2 = pop(t, tc, 0.3)
        put(c, I("close", 190, BRANCO, CARMIM, True), 770, 560, e2, a2)
        e3, a3 = pop(t, tc + 0.05, 0.3)
        put(c, I("ban", 270, PRETO, BRANCO), 770, 560, e3, a3)
    tarja_pop(c, t, tf, "A FEW MINUTES", 1150, 130, -3, *TJ[m])


# 9 — novo chat + digitar o pedido
CHAT_W = 960
CHAT_K = CHAT_W / 900


def c_chat(c, t, t0, m, t_in, tn, tt, palavras, ty, tsend):
    p = eo((t - t_in) / dur(0.45)); y = lerp(1350, 690, p); a = min(1.0, (t - t_in) / dur(0.12))
    z = 1.0 if t < tt else lerp(1.0, 1.08, eo((t - tt) / dur(0.4)))
    base, mg = A("chat.png", CHAT_W)
    lay = base.copy(); d = ImageDraw.Draw(lay)
    f = font("ExtraBold", 56)
    partes = []
    for (tw_, pal) in palavras:
        if t >= tw_:
            n = len(pal) if t >= tw_ + 0.16 else max(1, math.ceil(len(pal) * (t - tw_) / 0.16))
            partes.append(pal[:n])
    txt = " ".join(partes)
    x0, y0 = mg + 52, mg + 40
    d.text((x0, y0), txt, font=f, fill=PRETO + (255,))
    pisca = int((t - tt) * 2.6) % 2 == 0 or (palavras and palavras[0][0] <= t < palavras[-1][0] + 0.3)
    if t >= tt and t < ty and pisca:
        xc = x0 + (f.getlength(txt) + 8 if txt else 0)
        d.rounded_rectangle((xc, y0 + 4, xc + 7, y0 + 66), 3, fill=CARMIM + (255,))
    put(c, lay, 540, y, z, a)
    if t >= ty:  # "your topic" em pílula carmim
        ep, ap = pop(t, ty, 0.28)
        lp = L_pill("your topic", 50, BRANCO, CARMIM, "ExtraBold", 26, 14)
        px, py = pt(540, y, lay, mg, 52 + (lp.width - 60) / 2, 40 + 82 + (lp.height - 60) / 2, z)
        put(c, lp, px, py, ep * z, ap)
    if tsend is not None:
        sx, sy = pt(540, y, lay, mg, 820 * CHAT_K, 230 * CHAT_K, z)
        if 0 <= t - tsend < 0.2:
            put(c, I("play", round(100 * CHAT_K), CARMIM, BRANCO), sx, sy, z * (1 + 0.18 * math.sin(math.pi * (t - tsend) / 0.2)))
        ripple(c, t, tsend, sx, sy, CARMIM, 130)
    tarja_pop(c, t, tn, "NEW CHAT", 1150, 140, -3, *TJ[m], t_out=tt)
    tarja_pop(c, t, ty, "YOUR TOPIC", 1170, 140, -3, *TJ[m])


# 10 — Agent Hook pergunta nome, oferta e cores
@lru_cache(maxsize=8)
def L_bolha(txt, lado, cores=False):
    f = font("Black", 84); bb = f.getbbox(txt)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    extra = 190 if cores else 0
    wd, ht = tw + 110 + extra, th + 84
    bg = ESCURO if lado == "e" else CARMIM
    core = Image.new("RGBA", (wd, ht + 26), (0, 0, 0, 0)); d = ImageDraw.Draw(core)
    d.rounded_rectangle((0, 0, wd - 1, ht - 1), 46, fill=bg + (255,))
    if lado == "e":
        d.polygon([(40, ht - 30), (100, ht - 2), (26, ht + 24)], fill=bg + (255,))
    else:
        d.polygon([(wd - 40, ht - 30), (wd - 100, ht - 2), (wd - 26, ht + 24)], fill=bg + (255,))
    d.text((55 - bb[0], 42 - bb[1]), txt, font=f, fill=BRANCO + (255,))
    if cores:
        for j, cc in enumerate((CARMIM, PRETO, BLUSH)):
            x = 55 + tw + 40 + j * 52; yc = ht / 2
            d.ellipse((x, yc - 24, x + 48, yc + 24), fill=cc + (255,), outline=BRANCO + (255,), width=4)
    return com_sombra(core, 16, 120, 12, 40)


def bolha_pop(c, t, t0, txt, lado, y, cores=False, t_out=None):
    if t < t0:
        return
    k = eo((t - t0) / dur(0.32)); e = 0.6 + 0.4 * eb((t - t0) / dur(0.32)); a = min(1, (t - t0) / dur(0.1)) * sai(t, t_out)
    lay = L_bolha(txt, lado, cores)
    if lado == "e":
        cx = 70 + lay.width / 2 - 40 - (1 - k) * 160
    else:
        cx = W - 70 - lay.width / 2 + 40 + (1 - k) * 160
    put(c, lay, cx, y, e, a)


def c_agent_hook(c, t, t0, m, ta, tn, to, tc):
    e, a = pop(t, t0, 0.32)
    put(c, L_header("Agent Hook", "star"), 540, 330, e, a)
    if ta <= t < tn + 0.05:  # "digitando..."
        lay = L_bolha("   ", "e")
        al = min(1, (t - ta) / dur(0.1)) * (1 - max(0, (t - tn) / 0.05))
        put(c, lay, 70 + lay.width / 2 - 40, 560, 1.0, al)
        d = DR(c)
        for j in range(3):
            yy = 560 - 13 - 12 * max(0, math.sin((t - ta) * 9 - j * 0.9))
            xx = 70 + 64 + j * 44
            d.ellipse((xx, yy - 13, xx + 26, yy + 13), fill=BRANCO + (int(255 * al),))
    bolha_pop(c, t, tn, "NAME", "e", 560)
    bolha_pop(c, t, to, "OFFER", "d", 740)
    bolha_pop(c, t, tc, "COLORS", "e", 920, cores=True)


# 11 — hooks e roteiro, aprovar
@lru_cache(maxsize=8)
def L_card(rotulo, linhas, ht, destaque=False):
    wd = 820
    core = Image.new("RGBA", (wd, ht), (0, 0, 0, 0)); d = ImageDraw.Draw(core)
    d.rounded_rectangle((0, 0, wd - 1, ht - 1), 30, fill=BRANCO + (255,),
                        outline=(CARMIM if destaque else BORDA) + (255,), width=9 if destaque else 3)
    f = font("ExtraBold", 36); d.text((40, 26), rotulo, font=f, fill=CARMIM + (255,))
    for j in range(linhas):
        y = 88 + j * 40; L = [640, 520, 600, 430][j % 4]
        d.rounded_rectangle((40, y, 40 + L, y + 18), 9, fill=BORDA + (255,))
    return com_sombra(core, 20, 140, 14, 50)


def c_hooks(c, t, t0, m, t_in, th, ts, tap=None):
    if t < th + 0.3:  # estrela antes dos cartões
        a = 1 - eo((t - th) / dur(0.2)) if t >= th else 1.0
        e, a0 = pop(t, t_in, 0.32)
        put(c, I("star", 250, CARMIM, BRANCO, True), 540, 640, e * (1 + 0.06 * math.sin(t * 8)), a0 * a, rot=(t - t_in) * 40)
        brilhos(c, t, t_in, 540, 640, 12, 8)
    ys = (390, 560, 730)
    for j in range(3):
        tj = th + j * 0.07
        if t < tj:
            continue
        k = eb((t - tj) / dur(0.34), 1.2); al = min(1, (t - tj) / dur(0.1))
        esc, dest = 1.0, False
        if tap is not None and t >= tap:
            q = eo((t - tap) / dur(0.25))
            if j == 1:
                esc, dest = 1 + 0.07 * q, True
            else:
                al *= 1 - 0.65 * q
        put(c, L_card(f"Hook {j + 1}", 1, 150, dest), 540 + (1 - k) * 900, ys[j], esc, al)
    if t >= ts:
        k = eo((t - ts) / dur(0.34)); al = min(1, (t - ts) / dur(0.1))
        if tap is not None and t >= tap:
            al *= 1 - 0.65 * eo((t - tap) / dur(0.25))
        put(c, L_card("Script", 3, 220), 540, 965 + (1 - k) * 300, 1.0, al)
    if tap is not None and t >= tap:
        ec, ac = pop(t, tap, 0.3)
        put(c, I("check", 110, CARMIM, BRANCO, True), 920, 500, ec, ac)
        k = eo((t - tap) / dur(0.15))
        cursor(c, lerp(860, 690, k), lerp(760, 600, k), 90, 0.88 if 0.0 <= t - tap < 0.08 else 1.0)
        ripple(c, t, tap, 690, 600)
        brilhos(c, t, tap, 540, 560, 10, 4, BRANCO, (300, 520))
    txt_pop(c, t, th, "HOOKS", 1175, 130, TX[m], t_out=tap)
    tarja_pop(c, t, ts, "AND SCRIPT", 1315, 110, -3, *TJ[m], t_out=tap)
    if tap is not None:
        tarja_pop(c, t, tap, "APPROVE IT", 1240, 140, -3, *TJ[m])


# 12 — Agent Motion abre a pasta
def c_agent_motion(c, t, t0, m, to):
    aneis(c, t - t0, 540, 640, BRANCO, 200, 640, 1.2, 90)
    e, a = pop(t, t0, 0.34)
    y = 640 if t < to else lerp(640, 470, eo((t - to) / dur(0.35)))
    put(c, L_header("Agent Motion", "play"), 540, y, e * 1.08, a)
    if t >= to:
        e2, a2 = pop(t, to, 0.3)
        S = 2; s = 150
        lay = Image.new("RGBA", (s * S, s * S), (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
        ang = (t - to) * 520
        d.ellipse((12 * S, 12 * S, (s - 12) * S, (s - 12) * S), outline=(255, 255, 255, 70), width=14 * S)
        d.arc((12 * S, 12 * S, (s - 12) * S, (s - 12) * S), ang, ang + 100, fill=BRANCO + (255,), width=14 * S)
        put(c, lay.resize((s, s), Image.LANCZOS), 540, 760, e2, a2)


# 13 — pasta Unscrollable em Vídeos + arquivos caindo
def c_folder(c, t, t0, m, tu, ti, tdrop, tv, tp):
    e, a = pop(t, t0, 0.36)
    quedas = ((tdrop, "mic"), (tp, "photo"))
    squ = 1.0
    for (tq, _) in quedas:
        tl = tq + dur(0.42)
        if 0 <= t - tl < 0.25:
            squ = 1 + 0.045 * math.sin(math.pi * (t - tl) / 0.25)
    lay, mg = A("folder.png", 800, (0, 80, 860, 700))  # sem o rótulo branco do topo (já vem no chip)
    put(c, lay, 540, 690, e * squ, a)
    for (tq, nome) in quedas:
        if t < tq:
            continue
        tl = tq + dur(0.42)
        if t < tl:
            k = ((t - tq) / (tl - tq)) ** 2
            put(c, I(nome, 150, CARMIM if nome == "mic" else PRETO, BRANCO, True), 540 + (60 if nome == "mic" else -60), lerp(-160, 520, k), 1.0, 1.0, rot=(1 - k) * 20)
        elif t < tl + 0.22:
            k = eo((t - tl) / 0.22)
            put(c, I(nome, 150, CARMIM if nome == "mic" else PRETO, BRANCO, True), 540 + (60 if nome == "mic" else -60), 520 + 60 * k, 1 - 0.6 * k, 1 - k)
    pill_pop(c, t, tu, "Videos  \u203a  Unscrollable", 540, 265, 46, BRANCO, PRETO, peso="ExtraBold")
    tarja_pop(c, t, ti, "IN YOUR VIDEOS", 1190, 124, -3, *TJ[m], t_out=tv)
    if ti <= t:
        e2, a2 = pop(t, ti, 0.3); a2 *= sai(t, tv)
        put(c, I("pin", 120, CARMIM, BRANCO, True), 935, 1070, e2, a2, rot=-10)
    txt_pop(c, t, tv, "VOICE NOTES", 1165, 130, TX[m])
    tarja_pop(c, t, tp, "AND PHOTOS", 1315, 116, -3, *TJ[m])
    if t >= tp:
        e3, a3 = pop(t, tp, 0.3)
        put(c, I("heart", 100, CARMIM, BRANCO, True), 978, 1290, e3 * (1 + 0.08 * math.sin((t - tp) * 10)), a3, rot=12)


# 14 — sem áudio? narrador embutido
def c_narrator(c, t, t0, m, tx, tb, tw):
    if t < tb + 0.25:
        al = 1 - eo((t - tb) / dur(0.2)) if t >= tb else 1.0
        e, a = pop(t, t0, 0.32)
        put(c, I("mic", 260, GRAFITE, BRANCO, True), 540, 600, e, a * al)
        if t >= tx:
            e2, a2 = pop(t, tx, 0.28)
            put(c, I("ban", 330, CARMIM, BRANCO), 540, 600, e2, a2 * al)
    if t >= tb:
        e, a = pop(t, tb, 0.32)
        d = DR(c)
        n = 9
        for side in (-1, 1):
            for j in range(n):
                x = 540 + side * (175 + j * 40)
                v = env_voz(t - j * 0.03)
                hh = (26 + 270 * v * (1 - j / (n + 3))) * e
                d.rounded_rectangle((x - 12, 600 - hh / 2, x + 12, 600 + hh / 2), 12, fill=(CARMIM if j % 2 == 0 else BRANCO) + (int(255 * a),))
        put(c, I("play", 230, CARMIM, BRANCO, True), 540, 600, e * (1 + 0.06 * env_voz(t)), a)
        if t >= tw:
            e3, a3 = pop(t, tw, 0.28)
            put(c, I("check", 96, BRANCO, CARMIM, True), 625, 515, e3, a3)
    tarja_pop(c, t, tb, "BUILT-IN NARRATOR", 1180, 116, -3, *TJ[m])


# 15 — Reel pronto (feed real no celular)
FEED_W, FEED_PG = 560, 1950 * 560 / 1080


@lru_cache(maxsize=1)
def FEED():
    im = Image.open(os.path.join(SRC, "feed-en.png")).convert("RGB")
    return im.resize((FEED_W, round(im.height * FEED_W / im.width)), Image.LANCZOS)


@lru_cache(maxsize=1)
def L_telefone():
    ow, oh = FEED_W + 40, round(FEED_PG) + 40
    core = Image.new("RGBA", (ow, oh), (0, 0, 0, 0)); d = ImageDraw.Draw(core)
    d.rounded_rectangle((0, 0, ow - 1, oh - 1), 70, fill=PRETO + (255,), outline=GRAFITE + (255,), width=4)
    d.rounded_rectangle((20, 20, ow - 21, oh - 21), 52, fill=(0, 0, 0, 0))
    d.rounded_rectangle((ow / 2 - 60, 34, ow / 2 + 60, 54), 10, fill=PRETO + (255,))
    return com_sombra(core, 30, 170, 24, 70)


@lru_cache(maxsize=1)
def MASCARA_TELA():
    m = Image.new("L", (FEED_W, round(FEED_PG)), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, FEED_W - 1, round(FEED_PG) - 1), 52, fill=255)
    return m


def c_final(c, t, t0, m, tr, tp2, tp3):
    cy = lerp(2400, 690, eo((t - t0) / dur(0.55)))
    pg = 0.0
    for (tt, n) in ((tr, 1), (tp2, 2), (tp3, 3)):
        if t >= tt:
            pg = (n - 1) + eo((t - tt) / dur(0.38))
    fd = FEED(); sh = round(FEED_PG)
    off = min(pg * FEED_PG, fd.height - sh)
    tela = fd.crop((0, int(off), FEED_W, int(off) + sh)).convert("RGBA"); tela.putalpha(MASCARA_TELA())
    comp(c, tela, 540 - FEED_W / 2, cy - sh / 2)
    put(c, L_telefone(), 540, cy)
    tarja_pop(c, t, tr, "READY TO POST", 1345, 122, -4, *TJ[m])
    confete(c, t, tr, 100, 11)
    if t >= tp3:
        e, a = pop(t, tp3, 0.34)
        put(c, L_icone_app(180), 840, 215, e, a, rot=8 * (1 - eo((t - tp3) / dur(0.4))))
        brilhos(c, t, tp3, 840, 215, 10, 9, BRANCO, (120, 300))


# ======================================================================
# roteiro (índice da palavra = sincronia)
# ======================================================================
def montar():
    for L in (CENAS, EVENTOS, SONS, FX, MARCAS, CHIPS):
        L.clear()
    # 1 You can make your first Reel today. Here's how.
    tm, tt, th = w(2, "make"), w(6, "today."), w(7, "Here's")
    CENAS.append((0.0, "hook", "red", c_hook, dict(tm=tm, tt=tt, th=th)))
    EVENTOS.append((0.0, "[cena] hook (botão play cheio no 1º quadro)", 0))
    SONS.append((0.0, "impacto"))
    ev(2, "make", "MAKE IT")
    ev(6, "today.", "TODAY", sfx="impacto", fx="shake+flash")
    ev(7, "Here's", "(setas para baixo)", sfx="whoosh", fx="punch")
    # 2 Make sure Claude is installed and updated.
    tc, ti, tu = w(11, "Claude"), w(13, "installed"), w(15, "updated.")
    cena(9, "Make", "update", "dark", c_update, tc=tc, ti=ti, tu=tu)
    CHIPS.append((w(9, "Make"), "STEP 1"))
    ev(11, "Claude", "CLAUDE")
    ev(13, "installed", "(barra começa a encher)", sfx="tick")
    ev(15, "updated.", "UPDATED + check", sfx="brilho", fx="punch")
    # 3 Download one file. Same one for Mac and Windows.
    to, ts, tmac, twin = w(17, "one"), w(19, "Same"), w(22, "Mac"), w(24, "Windows.")
    cena(16, "Download", "download", "blush", c_download, to=to, ts=ts, tm=tmac, tw=twin)
    CHIPS.append((w(16, "Download"), "STEP 2"))
    ev(17, "one", "ONE FILE", sfx="impacto", fx="shake")
    ev(19, "Same", "(punch no arquivo)", sfx=None, fx="punch")
    ev(22, "Mac", "MAC")
    ev(24, "Windows.", "+ WINDOWS")
    # 4 Double-click the file. Claude opens with an install screen.
    t2 = w(26, "-click")
    cena(25, "Double", "dblclick", "dark", c_dbl, t2=t2)
    CHIPS.append((w(25, "Double"), "STEP 3"))
    ev(25, "Double", "DOUBLE-CLICK", sfx="click")
    ev(26, "-click", "(2º clique)", sfx="click")
    tb = w(33, "install")
    cena(29, "Claude", "install", "dark", c_install, t_in=w(29, "Claude"), tb=tb)
    ev(33, "install", "(anéis no botão Install)", sfx="pop")
    # 5 Click Install. Or drag the file into the Claude window.
    tz, tk = w(35, "Click"), w(36, "Install.")
    cena(35, "Click", "install-click", "dark", c_install, t_in=w(29, "Claude"), tz=tz, tk=tk)
    CHIPS.append((tz, "STEP 4"))
    ev(35, "Click", "CLICK INSTALL")
    ev(36, "Install.", "(clique no Install)", sfx="click", fx="punch")
    td, tdrop = w(38, "drag"), w(44, "window.")
    cena(37, "Or", "drag", "blush", c_drag, td=td, tdrop=tdrop)
    ev(37, "Or", "— OR —", sfx=None)
    ev(38, "drag", "(arrasta o arquivo)", sfx="whoosh")
    ev(44, "window.", "(solta na janela + check)", sfx="plop", fx="punch")
    # 6 The first time, Claude sets everything up for you.
    tf, tsets = w(46, "first"), w(49, "sets")
    tks = (w(50, "everything"), w(51, "up"), w(53, "you."))
    cena(45, "The", "setup", "dark", c_setup, tf=tf, ts=tsets, tks=tks)
    CHIPS.append((w(45, "The"), "STEP 5"))
    ev(46, "first", "(lista aparece)", sfx="pop")
    ev(49, "sets", "SETS EVERYTHING UP", sfx="impacto", fx="shake")
    ev(50, "everything", "(check 1)", sfx="tick")
    ev(51, "up", "(check 2)", sfx="tick")
    ev(53, "you.", "(check 3)", sfx="tick")
    # 7 It can take a few minutes. Don't close the app.
    tfew, tdont, tclose = w(58, "few"), w(60, "Don't"), w(61, "close")
    cena(54, "It", "minutes", "red", c_minutes, tf=tfew, td=tdont, tc=tclose)
    SONS.append((w(54, "It") + 0.05, "contador"))
    ev(58, "few", "A FEW MINUTES")
    ev(60, "Don't", "(relógio vai para a esquerda)", sfx="whoosh")
    ev(61, "close", "(botão fechar proibido)", sfx="impacto", fx="shake")
    # 8 Then open a new chat.  9 Type: make me a Reel about, and your topic.
    tin = w(64, "Then"); tn = w(67, "new"); ttype = w(69, "Type,")
    pals = [(w(70, "make"), "Make"), (w(71, "me"), "me"), (w(72, "a"), "a"), (w(73, "Reel"), "Reel"), (w(74, "about,"), "about")]
    ty = w(76, "your"); tsend = P[77]["end"] + 0.12
    kw = dict(t_in=tin, tn=tn, tt=ttype, palavras=tuple(pals), ty=ty, tsend=tsend)
    cena(64, "Then", "newchat", "dark", c_chat, **kw)
    CHIPS.append((tin, "STEP 6"))
    ev(67, "new", "NEW CHAT")
    cena(69, "Type,", "type", "dark", c_chat, sfx="pop", **kw)
    CHIPS.append((ttype, "STEP 7"))
    for k, (_, pal) in zip(range(70, 75), pals):
        ev(k, P[k]["w"], f"digita '{pal}'", sfx="typing")
    ev(76, "your", "YOUR TOPIC (+ pílula)", sfx="pop")
    SONS.append((tsend, "click")); MARCAS.append(tsend)
    # 10 Agent Hook asks about your name, offer, and colors.
    ta, tnm, tof, tco = w(80, "asks"), w(83, "name,"), w(84, "offer,"), w(86, "colors.")
    cena(78, "Agent", "agent-hook", "blush", c_agent_hook, ta=ta, tn=tnm, to=tof, tc=tco)
    CHIPS.append((w(78, "Agent"), "AGENT HOOK"))
    ev(78, "Agent", "Agent Hook (cartão)", sfx="brilho")
    ev(80, "asks", "(balão digitando)", sfx="pop")
    ev(83, "name,", "NAME")
    ev(84, "offer,", "OFFER")
    ev(86, "colors.", "COLORS")
    # 11 Then it gives you hooks and a short script.  12 Approve the one you like.
    thk, tsc, tap = w(91, "hooks"), w(95, "script."), w(96, "Approve")
    cena(87, "Then", "hooks", "dark", c_hooks, t_in=w(87, "Then"), th=thk, ts=tsc)
    ev(91, "hooks", "HOOKS (+3 cartões)", sfx="whoosh")
    ev(95, "script.", "AND SCRIPT", sfx="pop")
    cena(96, "Approve", "approve", "dark", c_hooks, sfx="click", t_in=w(87, "Then"), th=thk, ts=tsc, tap=tap)
    ev(96, "Approve", "APPROVE IT", sfx="brilho", fx="punch")
    # 13 Agent Motion opens a folder called Unscrollable in your Videos.
    tam = w(101, "Agent"); top = w(103, "opens")
    cena(101, "Agent", "agent-motion", "red", c_agent_motion, to=top)
    CHIPS.append((tam, "AGENT MOTION"))
    ev(101, "Agent", "Agent Motion (cartão)", sfx="impacto")
    ev(103, "opens", "(carregando)", sfx="pop")
    tun, tin2, tdr, tvo, tph = w(107, "Unscrollable"), w(108, "in"), w(111, "Drop"), w(114, "voice"), w(117, "photos.")
    cena(105, "folder", "folder", "blush", c_folder, tu=tun, ti=tin2, tdrop=tdr, tv=tvo, tp=tph)
    ev(107, "Unscrollable", "Videos › Unscrollable")
    ev(108, "in", "IN YOUR VIDEOS + pin")
    # 14 Drop in your voice notes and photos.
    ev(111, "Drop", "(arquivo de voz cai na pasta)", sfx="whoosh")
    SONS.append((tdr + dur(0.42), "plop")); FX.append((tdr + dur(0.42), "punch", 0.6)); MARCAS.append(tdr + dur(0.42))
    ev(114, "voice", "VOICE NOTES")
    ev(117, "photos.", "AND PHOTOS + coração (foto cai)", sfx="pop")
    SONS.append((tph + dur(0.42), "plop")); MARCAS.append(tph + dur(0.42))
    # 15 No voice notes? The built-in narrator works too.
    tx, tbi, twk = w(120, "notes?"), w(122, "built"), w(125, "works")
    cena(118, "No", "narrator", "dark", c_narrator, tx=tx, tb=tbi, tw=twk)
    ev(120, "notes?", "(risco no microfone)", sfx="pop", fx="shake")
    ev(122, "built", "BUILT-IN NARRATOR", sfx="impacto")
    ev(125, "works", "(check)", sfx="brilho")
    # 16 Your finished Reel is ready to post.
    tr = w(131, "ready")
    cena(127, "Your", "final", "red", c_final, tr=tr, tp2=41.40, tp3=42.40)
    CHIPS.append((w(127, "Your"), "READY"))
    ev(131, "ready", "READY TO POST", sfx="impacto", fx="flash+shake")
    SONS.append((tr, "brilho"))
    for tt_ in (41.40, 42.40):  # final sem fala: feed rola + ícone
        MARCAS.append(tt_); SONS.append((tt_, "whoosh"))
    SONS.append((42.40, "brilho")); FX.append((42.40, "punch", 0.6))
    CENAS.sort(key=lambda x: x[0])


# ======================================================================
# legenda palavra por palavra
# ======================================================================
def grupos():
    gs, cur = [], []
    for i, (txt, s, e) in enumerate(PL):
        cur.append(i)
        quebra = txt[-1] in ".,?!:" or len(cur) == 3 or (i + 1 < len(PL) and PL[i + 1][1] - e > 0.35)
        if quebra:
            gs.append(cur); cur = []
    if cur:
        gs.append(cur)
    out = []
    for k, g in enumerate(gs):
        ini = PL[g[0]][1]
        fim = PL[gs[k + 1][0]][1] if k + 1 < len(gs) else TOTAL
        fim = min(fim, PL[g[-1]][2] + 0.6)
        out.append((ini, fim, g))
    return out


GRUPOS = None


@lru_cache(maxsize=512)
def L_palavra(txt, ativa, tam, pill):
    f = font("Black", tam)
    if ativa:
        bb = f.getbbox(txt); px, py = 22, 16
        lay = Image.new("RGBA", (bb[2] - bb[0] + 2 * px, bb[3] - bb[1] + 2 * py), (0, 0, 0, 0))
        d = ImageDraw.Draw(lay)
        d.rounded_rectangle((0, 0, lay.width - 1, lay.height - 1), 18, fill=pill + (255,))
        d.text((px - bb[0], py - bb[1]), txt, font=f, fill=BRANCO + (255,))
        return com_sombra(lay, 10, 140, 8, 20)
    bb = f.getbbox(txt, stroke_width=9); pad = 20
    lay = Image.new("RGBA", (bb[2] - bb[0] + 2 * pad, bb[3] - bb[1] + 2 * pad), (0, 0, 0, 0))
    ImageDraw.Draw(lay).text((pad - bb[0], pad - bb[1]), txt, font=f, fill=BRANCO + (255,), stroke_width=9, stroke_fill=(0, 0, 0, 255))
    return lay


def legenda(c, t, modo):
    for ini, fim, g in GRUPOS:
        if ini <= t < fim:
            break
    else:
        return
    pill = PRETO if modo == "red" else CARMIM
    ws = [re.sub(r"[.,?!:;]+$", "", PL[i][0]).upper() for i in g]
    atual = max([k for k, i in enumerate(g) if PL[i][1] <= t] or [0])
    tam = 88
    while True:
        lays = [L_palavra(x, k == atual, tam, pill) for k, x in enumerate(ws)]
        larg = sum(l.width for l in lays) - 20 * (len(ws) - 1)
        if larg <= 1000 or tam <= 54:
            break
        tam -= 6
    x = (W - larg) / 2
    for k, lay in enumerate(lays):
        if k == atual:
            e = 1.0 + 0.10 * (1 - eo((t - PL[g[k]][1]) / dur(0.16)))
            put(c, lay, x + lay.width / 2, CAP_Y, e)
        else:
            comp(c, lay, x, CAP_Y - lay.height / 2)
        x += lay.width - 20


# ======================================================================
# quadro
# ======================================================================
def camera(c, t):
    esc, dx, dy, fl = 1.0, 0.0, 0.0, 0.0
    for (t0, *_r) in CENAS:  # punch-in em todo corte
        if 0 <= t - t0 < 0.3 and t0 > 0:
            esc *= 1.0 + 0.07 * (1 - eo((t - t0) / dur(0.28)))
    for (t0, tipo, forca) in FX:
        k = t - t0
        if k < 0 or k > 0.5:
            continue
        if tipo == "punch":
            esc *= 1.0 + 0.09 * forca * (1 - eo(k / dur(0.4)))
        elif tipo == "shake" and k < 0.3:
            a = 16 * forca * (1 - k / 0.3)
            dx += a * math.sin(k * 95); dy += a * math.cos(k * 77)
        elif tipo == "flash" and k < 0.2:
            fl = max(fl, 0.42 * (1 - k / 0.2))
    if esc != 1.0 or dx or dy:
        if dx or dy:
            esc = max(esc, 1.04)
        cw, ch = W / esc, H / esc
        x0 = min(max((W - cw) / 2 - dx / esc, 0), W - cw); y0 = min(max((H - ch) / 2 - dy / esc, 0), H - ch)
        c = c.resize((W, H), Image.BILINEAR, box=(x0, y0, x0 + cw, y0 + ch))
    return c, fl


def faixa(c, t, modo):
    """transição de marca: faixa diagonal que atravessa a tela em cada corte"""
    for (t0, *_r) in CENAS:
        k = (t - t0) / 0.24
        if t0 > 0 and 0 <= k < 1:
            x = lerp(-520, W + 300, eo(k))
            cor = PRETO if modo == "red" else CARMIM
            d = DR(c)
            d.polygon([(x - 200, H), (x + 30, H), (x + 430, 0), (x + 200, 0)], fill=cor + (235,))
            d.polygon([(x + 70, H), (x + 110, H), (x + 510, 0), (x + 470, 0)], fill=BRANCO + (200,))


@lru_cache(maxsize=16)
def L_chip(txt):
    f = font("ExtraBold", 34); bb = f.getbbox(txt)
    core = Image.new("RGBA", (bb[2] - bb[0] + 92, 72), (0, 0, 0, 0)); d = ImageDraw.Draw(core)
    d.rounded_rectangle((0, 0, core.width - 1, 71), 36, fill=ESCURO + (235,), outline=GRAFITE + (255,), width=2)
    d.ellipse((24, 26, 44, 46), fill=CARMIM + (255,))
    d.text((62 - bb[0], 36 - (bb[3] - bb[1]) / 2 - bb[1]), txt, font=f, fill=BRANCO + (255,))
    return com_sombra(core, 10, 110, 6, 20)


def chip(c, t):
    ativo = [x for x in CHIPS if x[0] <= t]
    if not ativo:
        return
    t0, txt = ativo[-1]
    lay = L_chip(txt)
    k = eb((t - t0) / dur(0.32), 1.3)
    comp(c, lay, lerp(-lay.width, 44 - 20, k), 100 - lay.height / 2)


def marca_dagua(c):
    lay = L_icone_app(80)
    comp(c, lay, W - 44 - lay.width + 30, 100 - lay.height / 2 + 4)


def barra(c, t, modo):
    d = ImageDraw.Draw(c)
    d.rectangle((0, 0, W * t / TOTAL, 8), fill=(BRANCO if modo == "red" else CARMIM) + (255,))


def quadro(n):
    t = n / FPS
    k = max([j for j, s in enumerate(CENAS) if s[0] <= t] or [0])
    t0, nome, modo, func, kw = CENAS[k]
    c = fundo(t, modo)
    func(c, t, t0, modo, **kw)
    c, fl = camera(c, t)
    faixa(c, t, modo)
    if fl > 0:
        c.alpha_composite(Image.new("RGBA", (W, H), (255, 255, 255, int(255 * fl))))
    chip(c, t); marca_dagua(c); barra(c, t, modo)
    legenda(c, t, modo)
    return c.convert("RGB")


def _init():
    global GRUPOS
    montar(); GRUPOS = grupos()


def render_seg(args):
    a, b, saida = args
    _init()
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
                          "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "12", "-pix_fmt", "yuv420p",
                          "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", saida], stdin=subprocess.PIPE)
    for n in range(a, b):
        p.stdin.write(quadro(n).tobytes())
    p.stdin.close(); p.wait()
    return saida


def checar():
    _init()
    marcas = sorted(set([round(e[0], 3) for e in EVENTOS] + [round(f[0], 3) for f in FX] + [round(m, 3) for m in MARCAS]
                        + [round(x[0], 3) for x in CHIPS]))
    marcas = [0.0] + [m for m in marcas if m > 0] + [TOTAL]
    gaps = [(b - a, a, b) for a, b in zip(marcas, marcas[1:])]
    pior = max(gaps)
    print(f"cenas: {len(CENAS)} | eventos: {len(EVENTOS)} | maior intervalo sem mudança: {pior[0]:.2f} s ({pior[1]:.2f}-{pior[2]:.2f})")
    for g in gaps:
        if g[0] > 3.0:
            print("  PASSOU DE 3 s:", g)
    rows, maior, maior_orig = [], 0.0, None
    for (t, rot, i) in sorted(EVENTOS):
        q_txt = math.ceil(t * FPS - 1e-6)
        dif = q_txt - P[i]["start"] * FPS
        dif_o = q_txt - P_ORIG[i]["start"] * FPS
        maior = max(maior, abs(dif))
        rows.append([P[i]["w"], f"{P[i]['start']:.3f}", f"{P_ORIG[i]['start']:.3f}", f"{q_txt / FPS:.3f}", q_txt, f"{dif:+.2f}", f"{dif_o:+.2f}", rot])
    for (txt, s, e) in PL:
        q = math.ceil(s * FPS - 1e-6); maior = max(maior, abs(q - s * FPS))
    with open(os.path.join(WORK, "sincronia.csv"), "w", newline="", encoding="utf-8-sig") as f:
        wr = csv.writer(f, delimiter=";")
        wr.writerow(["palavra", "fala_s", "fala_s_whisper_original", "texto_na_tela_s", "quadro", "dif_quadros", "dif_vs_original", "elemento"])
        wr.writerows(rows)
    print(f"sincronia: {len(rows)} entradas + {len(PL)} palavras de legenda | maior diferença {maior:.2f} quadro")
    for r in rows:
        if abs(float(r[6])) > 2:
            print("  difere do words.json original (corrigido pela forma de onda):", r)
    return maior


if __name__ == "__main__":
    modo = sys.argv[1] if len(sys.argv) > 1 else "check"
    if modo == "check":
        checar()
    elif modo == "frames":
        _init(); os.makedirs(os.path.join(WORK, "frames"), exist_ok=True)
        for s in sys.argv[2:]:
            n = round(float(s) * FPS); quadro(n).save(os.path.join(WORK, "frames", f"t{float(s):06.2f}.png"))
    elif modo == "video":
        nproc = 4; seg = math.ceil(NQ / nproc)
        partes = [(k * seg, min(NQ, (k + 1) * seg), os.path.join(WORK, f"seg{k}.mp4")) for k in range(nproc)]
        with Pool(nproc) as pool:
            outs = pool.map(render_seg, partes)
        lst = os.path.join(WORK, "segs.txt")
        open(lst, "w").write("".join(f"file '{o}'\n" for o in outs))
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy",
                        os.path.join(WORK, "video_sem_audio.mp4")], check=True)
        print("ok video_sem_audio.mp4")

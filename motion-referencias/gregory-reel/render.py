"""Reel Athenas AI x Gregory: render completo (1080x1920, 30 fps).

Toda cena e todo texto entram no tempo de uma PALAVRA do áudio final (work/palavras.json).
uso:
  python render.py check            -> confere índices, ritmo (<=3 s) e gera work/sincronia.csv
  python render.py frames [a b]     -> PNG de quadros soltos (conferência)
  python render.py video            -> work/video_sem_audio.mp4 (4 processos, segmentos + concat)
"""
import csv, json, math, os, random, re, subprocess, sys
from functools import lru_cache
from multiprocessing import Pool
from PIL import Image, ImageDraw, ImageFilter, ImageChops

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from motionlib import (W, H, FPS, CIANO, PRETO, CLARO, BRANCO, FUNDO, font, ease_out, ease_back, dur,
                       convite, gregory, comentario, logo, BASE)

WORK = os.path.join(BASE, "work")
PJ = json.load(open(os.path.join(WORK, "palavras.json"), encoding="utf-8"))
P = PJ["words"]
TOTAL = 100.0                       # voz termina em ~98,9 s; o cartão final segura até 100 s
NQ = round(TOTAL * FPS)
CAP_Y = 1490                        # legenda: terço inferior
CINZA = (0x8A, 0x90, 0x98)
norm = lambda s: re.sub(r"[^\wà-úÀ-Ú]", "", s.lower())


def w(i, esperado):
    """tempo de início da palavra i, conferindo o texto"""
    if norm(P[i]["w"]) != norm(esperado):
        raise SystemExit(f"índice {i}: esperava '{esperado}', achei '{P[i]['w']}'")
    return P[i]["s"]


def fim_frase(i):
    """fim da frase que contém a palavra i"""
    k = i
    while k < len(P) - 1 and P[k]["w"][-1] not in ".?!":
        if k > i and P[k]["w"][-1] in ",:" and P[k + 1]["s"] - P[k]["e"] > 0.25:
            break
        k += 1
    return P[k]["e"]


# ======================================================================
# camadas com cache
# ======================================================================
def comp(c, lay, x, y):
    """alpha_composite seguro (recorta fora da tela)"""
    x, y = int(round(x)), int(round(y))
    sx0, sy0 = max(0, -x), max(0, -y)
    sx1, sy1 = min(lay.width, W - x), min(lay.height, H - y)
    if sx1 <= sx0 or sy1 <= sy0:
        return
    part = lay if (sx0, sy0, sx1, sy1) == (0, 0, lay.width, lay.height) else lay.crop((sx0, sy0, sx1, sy1))
    c.alpha_composite(part, (x + sx0, y + sy0))


def put(c, lay, cx, cy, esc=1.0, alpha=1.0):
    if esc <= 0.01 or alpha <= 0.01:
        return
    if abs(esc - 1) > 0.004:
        lay = lay.resize((max(1, round(lay.width * esc)), max(1, round(lay.height * esc))), Image.BILINEAR)
    if alpha < 0.999:
        lay = lay.copy(); lay.putalpha(lay.getchannel("A").point(lambda v: int(v * alpha)))
    comp(c, lay, cx - lay.width / 2, cy - lay.height / 2)


@lru_cache(maxsize=256)
def L_texto(txt, tam, cor=BRANCO, peso="Black", stroke=0, larg_max=990):
    f = font(peso, tam)
    while f.getlength(txt) + 2 * stroke > larg_max and f.size > 30:
        f = font(peso, f.size - 4)
    bb = f.getbbox(txt, stroke_width=stroke)
    pad = 40
    lw, lh = bb[2] - bb[0] + 2 * pad, bb[3] - bb[1] + 2 * pad
    sh = Image.new("RGBA", (lw, lh), (0, 0, 0, 0))
    ImageDraw.Draw(sh).text((pad - bb[0], pad - bb[1] + 8), txt, font=f, fill=(0, 0, 0, 190), stroke_width=stroke, stroke_fill=(0, 0, 0, 190))
    lay = sh.filter(ImageFilter.GaussianBlur(13))
    ImageDraw.Draw(lay).text((pad - bb[0], pad - bb[1]), txt, font=f, fill=cor + (255,), stroke_width=stroke, stroke_fill=PRETO + (255,))
    return lay


@lru_cache(maxsize=128)
def L_tarja(txt, tam=96, rot=-2.5, fg=PRETO, bg=CIANO):
    f = font("Black", tam); pad = (38, 20)
    while f.getlength(txt) + pad[0] * 2 > 960 and f.size > 30:
        f = font("Black", f.size - 4)
    bb = f.getbbox(txt); tw, th = bb[2] - bb[0], bb[3] - bb[1]
    core = Image.new("RGBA", (tw + pad[0] * 2, th + pad[1] * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(core)
    d.rounded_rectangle((0, 0, core.width - 1, core.height - 1), 18, fill=bg + (255,))
    d.text((pad[0] - bb[0], pad[1] - bb[1]), txt, font=f, fill=fg)
    if rot:
        core = core.rotate(rot, resample=Image.BICUBIC, expand=True)
    m = 40
    lay = Image.new("RGBA", (core.width + 2 * m, core.height + 2 * m), (0, 0, 0, 0))
    lay.paste((0, 0, 0, 170), (m, m + 14), core)
    lay = lay.filter(ImageFilter.GaussianBlur(15))
    lay.alpha_composite(core, (m, m))
    return lay


@lru_cache(maxsize=64)
def L_sombra(wd, ht, rad, blur=38, alpha=170):
    m = blur * 2
    lay = Image.new("RGBA", (wd + 2 * m, ht + 2 * m), (0, 0, 0, 0))
    ImageDraw.Draw(lay).rounded_rectangle((m, m + 16, m + wd, m + ht + 16), rad, fill=(0, 0, 0, alpha))
    return lay.filter(ImageFilter.GaussianBlur(blur)), m


@lru_cache(maxsize=64)
def L_glow(wd, ht, rad, larg=5, cor=CIANO):
    m = 40
    lay = Image.new("RGBA", (wd + 2 * m, ht + 2 * m), (0, 0, 0, 0))
    ImageDraw.Draw(lay).rounded_rectangle((m, m, m + wd - 1, m + ht - 1), rad, outline=cor + (255,), width=larg * 3)
    lay = lay.filter(ImageFilter.GaussianBlur(18))
    ImageDraw.Draw(lay).rounded_rectangle((m, m, m + wd - 1, m + ht - 1), rad, outline=cor + (255,), width=larg)
    return lay, m


@lru_cache(maxsize=64)
def L_mask(wd, ht, rad):
    m = Image.new("L", (wd, ht), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, wd - 1, ht - 1), rad, fill=255)
    return m


def cartao(c, im, x, y, rad=40, glow=True, sombra=True, alpha=1.0):
    """imagem com cantos arredondados, sombra e borda ciano"""
    wd, ht = im.size
    if sombra:
        s, m = L_sombra(wd, ht, rad); put(c, s, x + wd / 2, y + ht / 2 + 0, alpha=alpha)
    lay = im.convert("RGBA"); a = L_mask(wd, ht, rad)
    if alpha < 1:
        a = a.point(lambda v: int(v * alpha))
    lay.putalpha(a); comp(c, lay, x, y)
    if glow:
        g, m = L_glow(wd, ht, rad); put(c, g, x + wd / 2, y + ht / 2, alpha=alpha)


@lru_cache(maxsize=1)
def G_big():
    g = gregory().resize((1100, 1100), Image.LANCZOS)
    return g.filter(ImageFilter.UnsharpMask(radius=2, percent=60, threshold=2))


def foto_gregory(wd, ht, zoom=1.0, fx=0.5, fy=0.38):
    g = G_big()
    s = max(wd / g.width, ht / g.height) * zoom
    vw, vh = wd / s, ht / s
    x0 = (g.width - vw) * fx; y0 = (g.height - vh) * fy
    return g.resize((wd, ht), Image.BILINEAR, box=(x0, y0, x0 + vw, y0 + vh))


@lru_cache(maxsize=1)
def CV():
    return convite()


def convite_view(wd, ht, zoom=1.0, fx=0.5, fy=0.5):
    """convite visto por uma janela wd x ht; zoom 1 = convite inteiro (largura)"""
    cv = CV()
    s = wd / cv.width * zoom
    vw, vh = wd / s, ht / s
    cxs, cys = cv.width * fx, cv.height * fy
    x0 = min(max(cxs - vw / 2, 0), cv.width - vw); y0 = min(max(cys - vh / 2, 0), max(0, cv.height - vh))
    return cv.resize((wd, ht), Image.BILINEAR, box=(x0, y0, x0 + vw, y0 + vh))


# ---------- fundo ----------
@lru_cache(maxsize=1)
def BG_glow():
    g = Image.new("RGBA", (W + 400, H + 400), (0, 0, 0, 0))
    d = ImageDraw.Draw(g); cx, cy, r = (W + 400) / 2, (H + 400) * 0.36, 640
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=CIANO + (66,))
    return g.resize(((W + 400) // 4, (H + 400) // 4)).filter(ImageFilter.GaussianBlur(65)).resize((W + 400, H + 400), Image.BILINEAR)


@lru_cache(maxsize=1)
def BG_grade():
    g = Image.new("RGBA", (W + 90, H + 90), (0, 0, 0, 0)); d = ImageDraw.Draw(g)
    for x in range(0, W + 91, 90): d.line((x, 0, x, H + 90), fill=(255, 255, 255, 11))
    for y in range(0, H + 91, 90): d.line((0, y, W + 90, y), fill=(255, 255, 255, 11))
    return g


@lru_cache(maxsize=1)
def VINHETA():
    m = Image.new("L", (W // 4, H // 4), 0)
    ImageDraw.Draw(m).ellipse((-W * 0.09, -H * 0.05, W * 0.34, H * 0.30), fill=255)
    m = m.filter(ImageFilter.GaussianBlur(55)).resize((W, H), Image.BILINEAR)
    v = Image.new("RGBA", (W, H), (0, 0, 0, 255)); v.putalpha(ImageChops.invert(m).point(lambda x: int(x * 0.75)))
    return v


def fundo(t, dy=0.0):
    c = Image.new("RGBA", (W, H), FUNDO + (255,))
    ox = 200 + 60 * math.sin(t * 0.7); oy = 200 + 80 * math.cos(t * 0.5) - dy
    c.alpha_composite(BG_glow().crop((int(ox), int(oy), int(ox) + W, int(oy) + H)))
    o = int(t * 22) % 90
    c.alpha_composite(BG_grade().crop((o, o, o + W, o + H)))
    return c


# ---------- animação de entrada ----------
def pop(t, t0, base=0.32):
    """(escala, alpha) de um elemento que entra em t0; motion 1.35x com ease-back"""
    if t < t0:
        return 0.0, 0.0
    p = (t - t0) / dur(base)
    return 0.55 + 0.45 * ease_back(p), min(1.0, (t - t0) / dur(0.12))


def sai(t, t_out, base=0.18):
    if t_out is None or t < t_out:
        return 1.0
    return max(0.0, 1 - (t - t_out) / dur(base))


def texto_pop(c, t, t0, txt, cy, tam=120, cor=BRANCO, t_out=None, peso="Black"):
    e, a = pop(t, t0); a *= sai(t, t_out)
    if a > 0:
        put(c, L_texto(txt, tam, cor, peso), W / 2, cy + 30 * (1 - min(1, (t - t0) / dur(0.25))), e, a)


def tarja_pop(c, t, t0, txt, cy, tam=96, rot=-2.5, t_out=None, fg=PRETO, bg=CIANO):
    e, a = pop(t, t0, 0.3); a *= sai(t, t_out)
    if a > 0:
        put(c, L_tarja(txt, tam, rot, fg, bg), W / 2, cy, e, a)


def etiqueta_fonte(c, y, alpha=1.0):
    put(c, L_etiqueta("Fonte: @ifgw.unicamp no Instagram"), W / 2, y, 1.0, alpha)


@lru_cache(maxsize=8)
def L_etiqueta(txt, tam=30):
    f = font("ExtraBold", tam); tw = f.getlength(txt)
    lay = Image.new("RGBA", (int(tw + 48), 60), (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
    d.rounded_rectangle((0, 0, lay.width - 1, 59), 30, fill=(0, 0, 0, 175))
    d.text((24, 12), txt, font=f, fill=(255, 255, 255, 235))
    return lay


# ---------- ícones (desenhados, sem baixar nada) ----------
@lru_cache(maxsize=32)
def I_icone(nome, s=260, cor=CIANO):
    m = 30
    lay = Image.new("RGBA", (s + 2 * m, s + 2 * m), (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
    o = m; k = cor + (255,); lw = max(6, s // 18)
    if nome == "coracao":
        r = s * 0.27
        d.ellipse((o + s * 0.02, o + s * 0.12, o + s * 0.02 + 2 * r, o + s * 0.12 + 2 * r), fill=k)
        d.ellipse((o + s * 0.98 - 2 * r, o + s * 0.12, o + s * 0.98, o + s * 0.12 + 2 * r), fill=k)
        d.polygon([(o + s * 0.03, o + s * 0.40), (o + s * 0.97, o + s * 0.40), (o + s * 0.5, o + s * 0.95)], fill=k)
    elif nome == "balao":
        d.rounded_rectangle((o, o + s * 0.08, o + s, o + s * 0.72), s * 0.2, fill=k)
        d.polygon([(o + s * 0.2, o + s * 0.66), (o + s * 0.45, o + s * 0.70), (o + s * 0.12, o + s * 0.95)], fill=k)
        for i in range(3):
            cx = o + s * (0.28 + i * 0.22); cy = o + s * 0.40; r = s * 0.06
            d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=FUNDO + (255,))
    elif nome == "documento":
        d.rounded_rectangle((o + s * 0.14, o, o + s * 0.86, o + s), s * 0.07, outline=k, width=lw)
        for i in range(5):
            y = o + s * (0.2 + i * 0.14); d.line((o + s * 0.27, y, o + s * (0.73 if i < 4 else 0.55), y), fill=k, width=lw)
    elif nome == "check":
        d.ellipse((o, o, o + s, o + s), fill=k)
        d.line((o + s * 0.27, o + s * 0.52, o + s * 0.44, o + s * 0.69, o + s * 0.74, o + s * 0.33), fill=PRETO + (255,), width=int(s * 0.11), joint="curve")
    elif nome == "frasco":
        d.rectangle((o + s * 0.38, o, o + s * 0.62, o + s * 0.38), outline=k, width=lw)
        d.line((o + s * 0.30, o + lw / 2, o + s * 0.70, o + lw / 2), fill=k, width=lw)
        d.polygon([(o + s * 0.38, o + s * 0.38), (o + s * 0.62, o + s * 0.38), (o + s * 0.95, o + s * 0.97), (o + s * 0.05, o + s * 0.97)], outline=k, width=lw)
        d.polygon([(o + s * 0.25, o + s * 0.66), (o + s * 0.75, o + s * 0.66), (o + s * 0.9, o + s * 0.92), (o + s * 0.1, o + s * 0.92)], fill=k)
        for (bx, by, br) in ((0.45, 0.55, 0.04), (0.56, 0.47, 0.03)):
            d.ellipse((o + s * (bx - br), o + s * (by - br), o + s * (bx + br), o + s * (by + br)), fill=k)
    elif nome == "capelo":
        d.polygon([(o + s * 0.5, o + s * 0.15), (o + s, o + s * 0.38), (o + s * 0.5, o + s * 0.61), (o, o + s * 0.38)], fill=k)
        d.chord((o + s * 0.2, o + s * 0.30, o + s * 0.8, o + s * 0.92), 0, 180, fill=k)
        d.line((o + s * 0.88, o + s * 0.42, o + s * 0.88, o + s * 0.78), fill=k, width=lw)
        d.ellipse((o + s * 0.83, o + s * 0.76, o + s * 0.93, o + s * 0.86), fill=k)
    elif nome == "mudo":
        d.polygon([(o, o + s * 0.35), (o + s * 0.22, o + s * 0.35), (o + s * 0.5, o + s * 0.1), (o + s * 0.5, o + s * 0.9), (o + s * 0.22, o + s * 0.65), (o, o + s * 0.65)], fill=k)
        d.line((o + s * 0.65, o + s * 0.35, o + s * 0.95, o + s * 0.65), fill=k, width=lw)
        d.line((o + s * 0.65, o + s * 0.65, o + s * 0.95, o + s * 0.35), fill=k, width=lw)
    elif nome == "pessoa":
        d.ellipse((o + s * 0.30, o, o + s * 0.70, o + s * 0.40), fill=k)
        d.rounded_rectangle((o + s * 0.08, o + s * 0.46, o + s * 0.92, o + s * 1.0), s * 0.3, fill=k)
    return lay


@lru_cache(maxsize=4)
def I_cartao_vazio(wd=270, ht=400):
    lay = Image.new("RGBA", (wd, ht), (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
    d.rounded_rectangle((0, 0, wd - 1, ht - 1), 22, fill=(0x22, 0x25, 0x2A, 255), outline=(0x3A, 0x3E, 0x45, 255), width=3)
    d.rectangle((20, 24, wd - 20, 62), fill=(0x3A, 0x3E, 0x45, 255))
    d.rounded_rectangle((40, 100, wd - 40, 240), 12, fill=(0x30, 0x34, 0x3A, 255))
    for i in range(3):
        y = 270 + i * 34; d.rounded_rectangle((30, y, wd - 30 - i * 40, y + 16), 8, fill=(0x30, 0x34, 0x3A, 255))
    return lay


def confete(c, t, t0, n=70, seed=3, dur_s=2.2):
    if t < t0 or t > t0 + dur_s:
        return
    rnd = random.Random(seed); d = ImageDraw.Draw(c); k = (t - t0)
    for i in range(n):
        x0 = rnd.uniform(0, W); vx = rnd.uniform(-160, 160); vy = rnd.uniform(-1500, -700)
        y0 = rnd.uniform(1100, 1500); g = 1900
        x = x0 + vx * k; y = y0 + vy * k + g * k * k / 2
        cor = [CIANO, BRANCO, (0x2E, 0xA8, 0xB0)][i % 3]
        s = rnd.uniform(9, 18); a = max(0.0, 1 - k / dur_s)
        ang = rnd.uniform(0, 6.28) + k * rnd.uniform(4, 9)
        pts = [(x + s * math.cos(ang + q), y + s * 0.5 * math.sin(ang + q)) for q in (0, 1.57, 3.14, 4.71)]
        d.polygon(pts, fill=cor + (int(255 * a),))


def brilhos(c, t, t0, cx, cy, n=10, seed=5):
    if t < t0 or t > t0 + 1.2:
        return
    rnd = random.Random(seed); d = ImageDraw.Draw(c); k = (t - t0) / 1.2
    for i in range(n):
        ang = rnd.uniform(0, 6.28); r = rnd.uniform(160, 420) * ease_out(k * 1.6)
        x, y = cx + r * math.cos(ang), cy + r * math.sin(ang) * 0.6
        s = rnd.uniform(14, 28) * (1 - k)
        d.polygon([(x, y - s), (x + s * 0.25, y), (x, y + s), (x - s * 0.25, y)], fill=BRANCO + (230,))
        d.polygon([(x - s, y), (x, y + s * 0.25), (x + s, y), (x, y - s * 0.25)], fill=BRANCO + (230,))


# ======================================================================
# cenas
# ======================================================================
CENAS = []      # (t0, nome, func, kwargs)
EVENTOS = []    # (t, tipo, rótulo, índice da palavra) -> SFX, sincronia, ritmo
FX = []         # (t, tipo, força): punch/shake/flash da câmera


def cena(i, palavra, rotulo_cena, func, sfx="whoosh", **kw):
    t0 = w(i, palavra)
    CENAS.append((t0, rotulo_cena, func, kw))
    EVENTOS.append((t0, "cena", rotulo_cena, i, sfx))


def ev(i, palavra, rot, sfx="pop", fx=None):
    t0 = w(i, palavra)
    EVENTOS.append((t0, "texto", rot, i, sfx))
    if fx:
        for f in fx.split("+"):
            FX.append((t0, f, 1.0))
    return t0


# ---------------- funções de cena: f(c, t, t0, **kw) ----------------
def c_abertura(c, t, t0, tc, tt):
    z = 1.0 + 0.10 * ease_out((t - t0) / dur(2.6))
    foto = foto_gregory(900, 900, zoom=z, fy=0.36)
    cartao(c, foto, 90, 180, rad=56)
    p = ease_out(min(1, max(0, (t - t0) / max(0.3, tc - t0 + 0.4))))
    n = round(304 * p)
    e, a = 1.0, 1.0  # primeiro quadro já cheio (gancho)
    lt = L_texto("304 MIL", 200); larg = lt.width - 80
    x0 = (W - (larg + 150)) / 2
    pul = 1.0 + (0.12 * (1 - ease_out((t - tc - 0.4) / dur(0.3))) if t >= tc + 0.4 else 0)
    put(c, I_icone("coracao", 110, (255, 52, 88)), x0 + 60, 1210, pul, a)
    lay = L_texto(f"{n} MIL", 200); comp(c, lay, x0 + 150 - 40, 1205 - lay.height / 2)
    tarja_pop(c, t, tt, "CURTIDAS", 1060, 70, -3)


def c_convite(c, t, t0, zoom=(1.0, 1.0), foco=((0.5, 0.5), (0.5, 0.5)), base=0.9, fonte=True, tarja=None, tarja_y=1300,
              contador=None):
    p = ease_out((t - t0) / dur(base))
    z = zoom[0] + (zoom[1] - zoom[0]) * p
    fx = foco[0][0] + (foco[1][0] - foco[0][0]) * p; fy = foco[0][1] + (foco[1][1] - foco[0][1]) * p
    wd, ht = 820, 1180
    cartao(c, convite_view(wd, ht, z, fx, fy), (W - wd) // 2, 170, rad=40, glow=False)
    if fonte:
        etiqueta_fonte(c, 1395)
    if tarja:
        tarja_pop(c, t, tarja[0], tarja[1], tarja_y, tarja[2] if len(tarja) > 2 else 96, t_out=tarja[3] if len(tarja) > 3 else None)
    if contador:
        tc, alvo, fmt, rotulo, tout = contador
        q = ease_out(min(1, max(0, (t - tc) / dur(1.2))))
        e, a = pop(t, tc); a *= sai(t, tout)
        if a > 0:
            put(c, L_painel(fmt(round(alvo * q)), rotulo), W / 2, 1050, e, a)


@lru_cache(maxsize=64)
def L_painel(num, rotulo):
    f1 = font("Black", 150); f2 = font("Black", 58)
    w1, w2 = f1.getlength(num), f2.getlength(rotulo)
    wd = int(max(w1, w2) + 120); ht = 300
    lay = Image.new("RGBA", (wd + 80, ht + 80), (0, 0, 0, 0))
    sh = Image.new("RGBA", lay.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle((40, 56, 40 + wd, 56 + ht), 40, fill=(0, 0, 0, 170))
    lay.alpha_composite(sh.filter(ImageFilter.GaussianBlur(18)))
    d = ImageDraw.Draw(lay)
    d.rounded_rectangle((40, 40, 40 + wd, 40 + ht), 40, fill=PRETO + (245,), outline=CIANO + (255,), width=5)
    d.text((40 + (wd - w1) / 2, 62), num, font=f1, fill=BRANCO)
    d.text((40 + (wd - w2) / 2, 245), rotulo, font=f2, fill=CIANO)
    return lay


def c_comentario(c, t, t0, nome, tarja, marcas=()):
    bgl = _bg_desfocado()
    c.alpha_composite(bgl)
    cm = _comentario_esc(nome)
    e, a = pop(t, t0, 0.34)
    lay = Image.new("RGBA", cm.size, (0, 0, 0, 0))
    x = (W - cm.width) // 2; y = 560
    card = cm.copy()
    for (tm, box) in marcas:  # marca-texto ciano sobre o trecho do print
        if t >= tm:
            q = ease_out((t - tm) / dur(0.35)); d = ImageDraw.Draw(card, "RGBA")
            x0, y0, x1, y1 = [v * card.width / 1290 for v in box]
            d.rectangle((x0, y0, x0 + (x1 - x0) * q, y1), fill=CIANO + (95,))
    tmp = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    cartao(tmp, card, x, y, rad=34)
    put(c, tmp.crop((0, y - 120, W, y + card.height + 120)), W / 2, y + card.height / 2, e, a)
    etiqueta_fonte(c, y + card.height + 70, a)
    if tarja:
        tarja_pop(c, t, tarja[0], tarja[1], 400, 104, t_out=tarja[2] if len(tarja) > 2 else None)


@lru_cache(maxsize=1)
def _bg_desfocado():
    cv = CV(); s = max(W / cv.width, H / cv.height) * 1.2
    im = cv.resize((round(cv.width * s), round(cv.height * s)), Image.BILINEAR)
    im = im.crop(((im.width - W) // 2, 0, (im.width - W) // 2 + W, H)).resize((W // 4, H // 4)).filter(ImageFilter.GaussianBlur(9)).resize((W, H), Image.BILINEAR).convert("RGBA")
    im.putalpha(80)
    out = Image.new("RGBA", (W, H), (0, 0, 0, 0)); out.alpha_composite(im); out.alpha_composite(VINHETA())
    return out


@lru_cache(maxsize=4)
def _comentario_esc(nome):
    cm = comentario(nome); s = 1040 / cm.width
    return cm.resize((1040, round(cm.height * s)), Image.LANCZOS)


def c_foto(c, t, t0, z=(1.0, 1.1), fy=0.36, box=(90, 170, 990, 1070), linhas=(), shake_t=()):
    p = ease_out((t - t0) / dur(2.5))
    zz = z[0] + (z[1] - z[0]) * p
    wd, ht = box[2] - box[0], box[3] - box[1]
    cartao(c, foto_gregory(wd, ht, zoom=zz, fy=fy), box[0], box[1], rad=56)
    for (tl, txt, y, tam, cor, tout) in linhas:
        texto_pop(c, t, tl, txt, y, tam, cor, t_out=tout)


def c_digitado(c, t, t0, tempos, linhas):
    """nome digitado letra a letra, sincronizado palavra a palavra"""
    c_foto(c, t, t0, z=(1.12, 1.2), box=(165, 160, 915, 910))
    for (tl, txt, y, tam) in linhas:
        if t >= tl:
            n = len(txt) if t - tl > dur(0.35) else max(1, int(len(txt) * (t - tl) / dur(0.35)))
            put(c, L_texto(txt[:n], tam, CIANO if y == 1128 else BRANCO), W / 2, y)


def c_texto(c, t, t0, linhas, icone=None, icone_t=None, extra=None):
    for (tl, txt, y, tam, cor, tout) in linhas:
        texto_pop(c, t, tl, txt, y, tam, cor, t_out=tout)
    if icone:
        e, a = pop(t, icone_t if icone_t is not None else t0, 0.35)
        bob = 10 * math.sin((t - t0) * 3)
        put(c, I_icone(icone, 300), W / 2, 520 + bob, e, a)
    if extra:
        extra(c, t, t0)


def c_isa(c, t, t0):
    e, a = pop(t, t0, 0.4)
    put(c, L_cartao_isa(), W / 2, 760 + 40 * (1 - min(1, (t - t0) / dur(0.3))), e, a)
    texto_pop(c, t, t0, "PROFESSORA DOUTORA", 540, 54, CIANO, peso="ExtraBold")


@lru_cache(maxsize=1)
def L_cartao_isa():
    cw, ch = 980, 250; m = 50
    lay = Image.new("RGBA", (cw + 2 * m, ch + 2 * m), (0, 0, 0, 0))
    s, sm = L_sombra(cw, ch, 44); lay.alpha_composite(s.crop((sm - m, sm - m, sm - m + lay.width, sm - m + lay.height)))
    d = ImageDraw.Draw(lay)
    d.rounded_rectangle((m, m, m + cw - 1, m + ch - 1), 44, fill=(0x16, 0x16, 0x16, 245))
    d.rounded_rectangle((m, m, m + 22, m + ch - 1), 11, fill=CIANO + (255,))
    f1 = font("Black", 92); f2 = font("ExtraBold", 62)
    d.text((m + 64, m + 30), "Profa. Dra. Isa", font=f1, fill=BRANCO)
    d.text((m + 66, m + 148), "· Athenas", font=f2, fill=BRANCO)
    d.text((m + 66 + f2.getlength("· Athenas "), m + 148), "AI", font=f2, fill=CIANO)
    g, gm = L_glow(cw, ch, 44, 4); lay.alpha_composite(g.crop((gm - m, gm - m, gm - m + lay.width, gm - m + lay.height)))
    return lay


def c_lista(c, t, t0, itens):
    for k, (ti, ic, txt) in enumerate(itens):
        e, a = pop(t, ti, 0.3)
        y = 560 + k * 330
        put(c, I_icone(ic, 220), W / 2, y, e, a)
        texto_pop(c, t, ti, txt, y + 200, 92)


def c_nota(c, t, t0, tc):
    texto_pop(c, t, t0, "NOTA", 380, 110, BRANCO)
    p = ease_out(min(1, max(0, (t - t0) / max(0.01, tc - t0))))
    n = max(1, min(7, 1 + int(6 * p)))
    e = 1.0 + (0.25 * (1 - ease_out((t - tc) / dur(0.3))) if t >= tc else 0)
    put(c, L_texto(str(n), 520, CIANO if t >= tc else BRANCO), W / 2, 820, e, 1.0 if t >= t0 else 0)


def c_grade(c, t, t0, modo, t_extra=None, tout=None):
    """outros convites: cartões abstratos (ilustração) | barras iguais | Gregory se destaca"""
    pos = [(W / 2 + dx * 300, 560 + dy * 450) for dy in (0, 1) for dx in (-1, 0, 1)]
    for k, (x, y) in enumerate(pos):
        tk = t0 + k * 0.06
        e, a = pop(t, tk, 0.3)
        if modo == "gregory":
            a *= 1 - 0.65 * ease_out((t - t0) / dur(0.4))
        put(c, I_cartao_vazio(), x, y, e * 0.92, a)
        if modo in ("barras", "icones"):
            q = ease_out((t - (t_extra if modo == "barras" else t0 - 1)) / dur(0.5)) if (modo == "icones" or t >= t_extra) else 0
            if q > 0:
                ImageDraw.Draw(c).rounded_rectangle((x - 100, y + 215, x - 100 + 200 * q, y + 237), 11, fill=CIANO + (255,))
    put(c, L_etiqueta("ilustração", 26), W - 150, 1310)
    if modo == "grade":
        tarja_pop(c, t, t_extra, "OUTROS CONVITES", 300, 92, t_out=tout)
    elif modo == "barras":
        tarja_pop(c, t, t_extra, "VOLUME PARECIDO", 300, 92, t_out=tout)
    elif modo == "icones":
        t1, t2 = t_extra
        e, a = pop(t, t1, 0.3); put(c, I_icone("coracao", 170, (255, 52, 88)), W / 2 - 150, 240, e, a)
        e, a = pop(t, t2, 0.3); put(c, I_icone("balao", 170), W / 2 + 150, 240, e, a)
    elif modo == "gregory":
        p = ease_back((t - t0) / dur(0.5))
        s = max(0.05, 0.3 + 0.7 * p); wd = int(720 * s)
        if wd > 20:
            tmp = Image.new("RGBA", (wd + 160, wd + 160), (0, 0, 0, 0))
            cartao(tmp, foto_gregory(wd, wd, 1.05), 80, 80, rad=max(8, int(48 * s)))
            put(c, tmp, W / 2, 760)
        tarja_pop(c, t, t_extra, "FEZ HISTÓRIA", 1250, 104, t_out=tout)


def c_padrao(c, t, t0, tq, tout):
    """o rosto fica inteiro e nítido; quem trinca é o vidro da moldura em volta e o fundo"""
    box = (170, 250, 910, 990)
    vid = (110, 190, 970, 1050)
    d = ImageDraw.Draw(c, "RGBA")
    d.rounded_rectangle(vid, 70, fill=(255, 255, 255, 26), outline=(255, 255, 255, 120), width=4)
    if t >= tq:
        q = ease_out((t - tq) / dur(0.4))
        lay = _trinca_layer(); a = lay.getchannel("A")
        # revela a trinca do canto para fora, sem nunca tocar no retrato
        m = Image.new("L", (W, H), 0); r = 1400 * q
        ImageDraw.Draw(m).ellipse((930 - r, 210 - r, 930 + r, 210 + r), fill=255)
        lay = lay.copy(); lay.putalpha(ImageChops.multiply(a, m)); c.alpha_composite(lay)
    p = ease_out((t - t0) / dur(2.0))
    wd = box[2] - box[0]
    cartao(c, foto_gregory(wd, wd, zoom=1.05 + 0.05 * p, fy=0.36), box[0], box[1], rad=48, glow=True)
    tarja_pop(c, t, tq, "QUEBROU UM PADRÃO", 1230, 104, -3, t_out=tout)


@lru_cache(maxsize=1)
def _trinca_layer():
    rnd = random.Random(11)
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
    origens = [(930, 210), (150, 1010), (960, 760)]
    for (cx, cy) in origens:
        for k in range(9):
            ang = rnd.uniform(0, 2 * math.pi); x, y = cx, cy; L = rnd.uniform(260, 700)
            for _ in range(6):
                ang += rnd.uniform(-0.4, 0.4)
                nx, ny = x + math.cos(ang) * L / 6, y + math.sin(ang) * L / 6
                d.line((x, y, nx, ny), fill=(255, 255, 255, 90), width=9)
                d.line((x, y, nx, ny), fill=(255, 255, 255, 235), width=3)
                x, y = nx, ny
        for rr in (40, 85):
            d.ellipse((cx - rr, cy - rr, cx + rr, cy + rr), outline=(255, 255, 255, 140), width=3)
    # o retrato fica limpo: apaga qualquer linha que caia sobre ele
    ImageDraw.Draw(lay).rounded_rectangle((160, 240, 920, 1000), 52, fill=(0, 0, 0, 0))
    return lay


def c_pessoas(c, t, t0, modo, t_extra, tout=None, rot=None):
    xs = [W / 2 + (k - 2) * 190 for k in range(5)]
    y = 720
    for k, x in enumerate(xs):
        e, a = pop(t, t0 + k * 0.05, 0.3)
        cor_ciano = False; dy = 0
        if modo == "foge" and k == 2:
            q = ease_back((t - t_extra) / dur(0.4)) if t >= t_extra else 0
            dy = -170 * q; cor_ciano = t >= t_extra
        if modo == "acende" and t >= t_extra + k * 0.18:
            cor_ciano = True
        if modo == "acende" and t < t_extra and k == 2:
            cor_ciano = True
        if modo == "foge" and k != 2:
            pass
        ic = I_icone("pessoa", 160, CIANO if cor_ciano else CINZA)
        put(c, ic, x, y + dy, e * (1.15 if (cor_ciano and modo == "foge") else 1.0), a)
    if rot:
        tarja_pop(c, t, t_extra if modo != "linha" else rot[0], rot[1], 1150, 100, t_out=tout)


def c_porta(c, t, t0, t_open_full=None, tarja=None):
    fx0, fy0, fx1, fy1 = 240, 230, 840, 1180
    wd, ht = fx1 - fx0, fy1 - fy0
    p = ease_out((t - t0) / dur(1.2))
    cartao(c, foto_gregory(wd, ht, zoom=1.0 + 0.08 * p, fx=0.45, fy=0.4), fx0, fy0, rad=10, glow=False)
    d = ImageDraw.Draw(c, "RGBA")
    # folha da porta abrindo (falsa perspectiva, dobradiça à esquerda)
    larg = wd * (1 - 0.88 * p); inc = 60 * p
    if larg > 4:
        d.polygon([(fx0, fy0), (fx0 + larg, fy0 + inc), (fx0 + larg, fy1 - inc), (fx0, fy1)], fill=(0x1E, 0x21, 0x26, 255))
        d.polygon([(fx0 + larg * 0.12, fy0 + 60 + inc * 0.12), (fx0 + larg * 0.88, fy0 + 60 + inc * 0.88),
                   (fx0 + larg * 0.88, fy0 + 420 + inc * 0.5), (fx0 + larg * 0.12, fy0 + 420)], outline=(0x3A, 0x3E, 0x45, 255), width=5)
        kx = fx0 + larg * 0.85; d.ellipse((kx - 14, (fy0 + fy1) / 2 - 14, kx + 14, (fy0 + fy1) / 2 + 14), fill=CIANO + (255,))
    d.rectangle((fx0 - 26, fy0 - 26, fx1 + 26, fy1), outline=CIANO + (255,), width=12)
    # luz saindo pela porta
    if p > 0.2:
        lz = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(lz).polygon([(fx0, fy1), (fx1, fy1), (fx1 + 220, 1400), (fx0 - 220, 1400)], fill=CIANO + (int(60 * p),))
        c.alpha_composite(lz)
    if tarja:
        tarja_pop(c, t, tarja[0], tarja[1], 1290, 96, t_out=tarja[2])


@lru_cache(maxsize=1)
def L_foto_redonda(d=420):
    m = 40
    lay = Image.new("RGBA", (d + 2 * m, d + 2 * m), (0, 0, 0, 0))
    g = Image.new("RGBA", lay.size, (0, 0, 0, 0))
    ImageDraw.Draw(g).ellipse((m - 6, m - 6, m + d + 6, m + d + 6), outline=CIANO + (255,), width=24)
    lay.alpha_composite(g.filter(ImageFilter.GaussianBlur(16)))
    ft = foto_gregory(d, d, 1.15, fy=0.3).convert("RGBA")
    mk = Image.new("L", (d, d), 0); ImageDraw.Draw(mk).ellipse((0, 0, d - 1, d - 1), fill=255); ft.putalpha(mk)
    lay.alpha_composite(ft, (m, m))
    ImageDraw.Draw(lay).ellipse((m, m, m + d - 1, m + d - 1), outline=CIANO + (255,), width=7)
    return lay


def c_final(c, t, t0, t_comenta, t_como):
    e, a = pop(t, t0, 0.45)
    put(c, L_logo_card(), W / 2, 420, e, a)
    if t >= t_comenta:
        pul = 1.0 + 0.06 * abs(math.sin((t - t_comenta) * 5.5))
        e2, a2 = pop(t, t_comenta, 0.3)
        put(c, L_tarja("COMENTA AQUI", 86, -2), W / 2, 1220, e2 * pul, a2)
        put(c, I_icone("balao", 120), W / 2 + 330, 1110, e2, a2)
    texto_pop(c, t, t_como, "COMO VOCÊ", 780, 124)
    texto_pop(c, t, t_como + 0.12, "LEU ISSO?", 930, 124, CIANO)


@lru_cache(maxsize=1)
def L_logo_card():
    cw, ch = 860, 300; m = 60
    lay = Image.new("RGBA", (cw + 2 * m, ch + 2 * m), (0, 0, 0, 0))
    s, sm = L_sombra(cw, ch, 48); lay.alpha_composite(s.crop((sm - m, sm - m, sm - m + lay.width, sm - m + lay.height)))
    d = ImageDraw.Draw(lay); d.rounded_rectangle((m, m, m + cw - 1, m + ch - 1), 48, fill=CLARO + (255,))
    lg = logo(720); lay.alpha_composite(lg, (m + (cw - lg.width) // 2, m + (ch - lg.height) // 2))
    return lay


@lru_cache(maxsize=1)
def L_logo_canto():
    lg = logo(230); a = 0.55
    lg.putalpha(lg.getchannel("A").point(lambda v: int(v * a)))
    pill = Image.new("RGBA", (lg.width + 36, lg.height + 26), (0, 0, 0, 0))
    ImageDraw.Draw(pill).rounded_rectangle((0, 0, pill.width - 1, pill.height - 1), 22, fill=CLARO + (int(255 * a * 0.85),))
    pill.alpha_composite(lg, (18, 13))
    return pill


# ======================================================================
# roteiro de cenas (índice da palavra = sincronia)
# ======================================================================
def montar():
    CENAS.clear(); EVENTOS.clear(); FX.clear()
    T = lambda i, p: w(i, p)
    # 1 gancho: rosto + 304 MIL
    tc = T(2, "300"); tt = ev(4, "curtidas", "tarja CURTIDAS")
    cena(0, "Mais", "abertura", c_abertura, sfx="impacto", tc=tc, tt=tt)
    ev(2, "300", "contador 304 MIL", sfx="contador")
    # 2 convite inteiro
    cena(5, "num", "convite", c_convite, zoom=(1.25, 1.0), foco=((0.3, 0.55), (0.5, 0.5)))
    # 3 defesa de doutorado: punch no título do print
    t3 = ev(8, "defesa", "tarja DEFESA DE DOUTORADO", fx="punch")
    cena(8, "defesa", "convite-titulo", c_convite, sfx=None, zoom=(1.0, 1.18), foco=((0.5, 0.5), (0.5, 0.0)), base=0.5,
         tarja=(t3, "DEFESA DE DOUTORADO", 90, fim_frase(8)))
    # 4 comentário "furar a bolha"
    tf = ev(16, "furar", "tarja FUROU A BOLHA")
    cena(11, "Eu", "comentario-jzuppelari", c_comentario, nome="jzuppelari", tarja=(tf, "FUROU A BOLHA", fim_frase(16) + 0.1),
         marcas=((tf, (892, 104, 1026, 145)), (tf, (154, 150, 265, 193))))
    # 5 salve, salve
    ts1 = ev(21, "Salve", "SALVE,", sfx="impacto", fx="shake"); ts2 = ev(22, "salve", "SALVE!", sfx="impacto", fx="shake")
    cena(21, "Salve", "salve", c_foto, sfx=None, z=(1.0, 1.08),
         linhas=((ts1, "SALVE,", 1235, 130, BRANCO, None), (ts2, "SALVE!", 1235 + 0, 130, CIANO, None)) and
         ((ts1, "SALVE, SALVE", 1235, 130, BRANCO, None),))
    # 6 nome digitado
    cena(23, "Gregory", "nome", c_digitado, tempos=None,
         linhas=((T(23, "Gregory"), "GREGORY", 1000, 108), (T(24, "Alexandre"), "ALEXANDRE", 1128, 108), (T(25, "Ferreira"), "FERREIRA", 1256, 108)))
    EVENTOS.append((T(24, "Alexandre"), "texto", "ALEXANDRE", 24, "tick"))
    EVENTOS.append((T(25, "Ferreira"), "texto", "FERREIRA", 25, "tick"))
    # 7 futuro doutor em física
    tfd = ev(26, "futuro", "FUTURO DOUTOR", sfx="impacto", fx="flash"); tef = ev(28, "em", "EM FÍSICA")
    cena(26, "futuro", "futuro-doutor", c_texto, sfx=None, linhas=((tfd, "FUTURO DOUTOR", 640, 128, BRANCO, None), (tef, "EM FÍSICA", 800, 150, CIANO, None)),
         extra=lambda c, t, t0: confete(c, t, t0, 60, 4))
    # 8 chegou agora?
    tca = ev(33, "chegou", "CHEGOU AGORA?")
    cena(30, "Olá", "chegou-agora", c_texto, linhas=((tca, "CHEGOU", 640, 150, BRANCO, None), (tca + 0.1, "AGORA?", 800, 150, CIANO, None)))
    # 9 cartão da Isa
    cena(35, "eu", "isa", c_isa)
    EVENTOS.append((T(35, "eu"), "texto", "Profa. Dra. Isa · Athenas AI", 35, None))
    # 10 texto científico
    ttc = ev(49, "texto", "TEXTO CIENTÍFICO")
    cena(41, "Aqui", "texto-cientifico", c_texto, linhas=((ttc, "TEXTO", 860, 130, BRANCO, None), (ttc + 0.08, "CIENTÍFICO", 1010, 130, CIANO, None)),
         icone="documento", icone_t=T(41, "Aqui"))
    # 11 uso de IA declarado (sem "SEM PLÁGIO" na tela)
    tia = ev(52, "uso", "USO DE IA DECLARADO")
    cena(51, "declarando", "uso-ia", c_texto, linhas=((tia, "USO DE IA", 860, 130, BRANCO, None), (tia + 0.08, "DECLARADO", 1010, 130, CIANO, None)),
         icone="check", icone_t=tia)
    # 12 9.509 comentários
    t95 = ev(63, "comentários", "contador 9.509 COMENTÁRIOS", sfx="contador")
    fmt = lambda n: f"{n:,}".replace(",", ".")
    cena(59, "Bora", "convite-comentarios", c_convite, zoom=(1.0, 1.7), foco=((0.5, 0.5), (0.35, 0.97)), base=0.6,
         contador=(t95, 9509, fmt, "COMENTÁRIOS", None))
    # 13 comunidade científica celebrando
    tcc = ev(70, "comunidade", "COMUNIDADE CIENTÍFICA"); tce = ev(72, "celebrando", "CELEBRANDO", sfx="pop")
    cena(70, "comunidade", "comunidade", c_texto, sfx=None, linhas=((tcc, "COMUNIDADE", 560, 130, BRANCO, None), (tcc + 0.08, "CIENTÍFICA", 710, 130, BRANCO, None),
                                                           (tce, "CELEBRANDO", 900, 140, CIANO, None)), extra=lambda c, t, t0: confete(c, t, tce, 80, 8))
    # 14 a pérola
    tpe = ev(79, "pérola", "tarja A PÉROLA", sfx="brilho")
    cena(75, "e", "perola", c_texto, linhas=(), icone="balao", icone_t=w(75, "e"), extra=lambda c, t, t0: (tarja_pop(c, t, tpe, "A PÉROLA", 760, 150, -3), brilhos(c, t, tpe, W / 2, 760)))
    # 15 ele cria
    tcr = ev(85, "cria", "tarja ELE CRIA", sfx="impacto", fx="shake")
    cena(80, "Ele", "comentario-biodepressina", c_comentario, nome="biodepressina", tarja=(tcr, "ELE CRIA", None),
         marcas=((tcr, (606, 108, 762, 152)),))
    # 16 caiu de paraquedas?
    tcp = ev(88, "caiu", "CAIU DE PARAQUEDAS?", sfx="whoosh")
    cena(86, "Pra", "paraquedas", c_texto, sfx=None, linhas=((tcp, "CAIU DE", 620, 140, BRANCO, None), (tcp + 0.1, "PARAQUEDAS?", 790, 140, CIANO, None)))
    # 17 Engenharia Física na USP (comentário edilberto)
    teu = ev(98, "Engenharia", "tarja ENGENHARIA FÍSICA · USP", fx="punch")
    cena(93, "o", "comentario-edilberto", c_comentario, nome="edilberto", tarja=(teu, "ENGENHARIA FÍSICA · USP", None),
         marcas=((teu, (748, 130, 1092, 182)), (T(101, "USP"), (148, 180, 342, 230))))
    # 18 doutorado / física aplicada / unicamp
    td1 = ev(104, "doutorado", "DOUTORADO"); td2 = ev(106, "Física", "FÍSICA APLICADA"); td3 = ev(109, "Unicamp", "UNICAMP")
    cena(102, "e", "doutorado", c_texto, sfx="whoosh", linhas=((td1, "DOUTORADO", 520, 120, BRANCO, None), (td2, "FÍSICA APLICADA", 700, 110, CIANO, None),
                                                          (td3, "UNICAMP", 880, 140, BRANCO, None)))
    # 19 nota 7
    t7 = ev(115, "7", "NOTA 7", sfx="impacto", fx="shake")
    cena(110, "num", "nota7", c_nota, tc=t7)
    # 20 nota máxima da Capes
    tnm = ev(117, "nota", "NOTA MÁXIMA DA CAPES", fx="flash")
    cena(116, "a", "capes", c_texto, linhas=((tnm, "NOTA MÁXIMA", 640, 130, CIANO, None), (tnm + 0.08, "DA CAPES", 800, 130, BRANCO, None)),
         extra=lambda c, t, t0: confete(c, t, tnm, 60, 12))
    # 21 ? gigante
    cena(121, "E", "interrogacao", c_texto, sfx="impacto", linhas=((T(121, "E"), "?", 760, 700, CIANO, None),))
    FX.append((T(121, "E"), "punch", 1.0))
    # 22 por que viralizou?
    tpq = ev(127, "por", "POR QUE"); tvi = ev(132, "viralizou", "VIRALIZOU?", sfx="impacto", fx="shake")
    cena(127, "por", "viralizou", c_convite, sfx=None, zoom=(1.5, 1.15), foco=((0.3, 0.55), (0.4, 0.5)), base=1.2, fonte=False,
         tarja=(tvi, "POR QUE VIRALIZOU?", 96, None))
    # 23 outros convites (ilustração)
    toc = ev(137, "outros", "OUTROS CONVITES")
    cena(133, "Se", "outros-convites", c_grade, modo="grade", t_extra=toc, tout=fim_frase(133) + 0.05)
    # 24 volume parecido
    tvp = ev(148, "volume", "VOLUME PARECIDO")
    cena(141, "vai", "volume", c_grade, sfx=None, modo="barras", t_extra=tvp)
    # 25 curtidas e comentários
    tcu = ev(151, "curtidas", "ícone curtidas"); tco = ev(153, "comentários", "ícone comentários")
    cena(150, "de", "icones", c_grade, sfx=None, modo="icones", t_extra=(tcu, tco))
    # 26 fez história
    tfh = ev(158, "fez", "FEZ HISTÓRIA", sfx="impacto", fx="flash")
    cena(154, "Mas", "fez-historia", c_grade, modo="gregory", t_extra=tfh)
    # 27 porque está claro: punch na foto
    cena(160, "Porque", "foto-punch", c_foto, z=(1.25, 1.4), box=(60, 140, 1020, 1300))
    # 28 quebrou um padrão (trinca só na moldura/fundo)
    tqp = ev(167, "quebrou", "tarja QUEBROU UM PADRÃO", sfx="vidro", fx="shake")
    cena(163, "a", "quebrou-padrao", c_padrao, tq=tqp, tout=fim_frase(167) + 0.1)
    # 29 nesse lugar / 30 foge do esperado
    tnl = ev(176, "nesse", "tarja NESSE LUGAR")
    cena(170, "E", "nesse-lugar", c_pessoas, modo="linha", t_extra=tnl, rot=(tnl, "NESSE LUGAR"), tout=w(178, "foge") - 0.02)
    tfe = ev(178, "foge", "tarja FOGE DO ESPERADO")
    cena(178, "foge", "foge", c_pessoas, sfx="pop", modo="foge", t_extra=tfe, rot=(tfe, "FOGE DO ESPERADO"))
    # 31 se reconhecer
    tsr = ev(188, "reconhecer", "tarja SE RECONHECER")
    cena(184, "outras", "se-reconhecer", c_pessoas, modo="acende", t_extra=w(185, "pessoas"), rot=(tsr, "SE RECONHECER"))
    EVENTOS.append((w(185, "pessoas"), "texto", "pessoas acendendo", 185, "tick"))
    # 32 identificação
    tid = ev(191, "identificação", "IDENTIFICAÇÃO", sfx="impacto", fx="flash")
    cena(190, "criando", "identificacao", c_texto, sfx=None, linhas=((tid, "IDENTIFICAÇÃO", 760, 128, CIANO, None),),
         extra=lambda c, t, t0: brilhos(c, t, tid, W / 2, 760, 14, 9))
    # 33 porta da frente
    cena(192, "É", "porta", c_porta)
    tpf = ev(201, "da", "PELA PORTA DA FRENTE")
    cena(201, "da", "porta-frente", c_porta, sfx=None, tarja=(tpf, "PELA PORTA DA FRENTE", None))
    FX.append((tpf, "punch", 0.6))
    # 34 pertence a esse lugar (sem aspas)
    tpl = ev(208, "pertenço", "PERTENCE A ESSE LUGAR", fx="flash")
    cena(205, "olha", "pertence", c_texto, linhas=((tpl, "PERTENCE A", 800, 130, BRANCO, None), (tpl + 0.08, "ESSE LUGAR", 960, 140, CIANO, None)),
         extra=lambda c, t, t0: put(c, L_foto_redonda(), W / 2, 430, *pop(t, t0, 0.4)))
    # 35 laboratório / 36 tese
    tlb = ev(218, "laboratório", "NUM LABORATÓRIO")
    cena(212, "E", "laboratorio", c_texto, linhas=((tlb, "NUM LABORATÓRIO", 900, 110, BRANCO, None),), icone="frasco", icone_t=w(214, "nunca"))
    tdt = ev(220, "defendendo", "DEFENDENDO UMA TESE")
    cena(219, "ou", "tese", c_texto, linhas=((tdt, "DEFENDENDO", 860, 120, BRANCO, None), (tdt + 0.08, "UMA TESE", 1000, 120, CIANO, None)),
         icone="capelo", icone_t=w(219, "ou"))
    # 37 aquele convite
    cena(223, "pode", "convite-de-novo", c_convite, zoom=(1.0, 1.6), foco=((0.5, 0.5), (0.27, 0.54)), base=2.6)
    # 38 posso ocupar esse espaço
    tpo = ev(233, "posso", "POSSO OCUPAR ESSE ESPAÇO", fx="flash")
    cena(231, "eu", "ocupar", c_texto, linhas=((tpo, "POSSO OCUPAR", 640, 130, BRANCO, None), (tpo + 0.1, "ESSE ESPAÇO", 800, 140, CIANO, None)),
         extra=lambda c, t, t0: confete(c, t, tpo, 70, 21))
    # 39 a discussão é mais ampla
    tda = ev(241, "discussão", "A DISCUSSÃO É MAIS AMPLA")
    cena(237, "É", "discussao", c_texto, linhas=((tda, "A DISCUSSÃO É", 640, 120, BRANCO, None), (tda + 0.1, "MAIS AMPLA", 800, 140, CIANO, None)),
         extra=lambda c, t, t0: _aneis(c, t, tda))
    # 40 o convite / sem precisar gritar
    cena(246, "mas", "convite-trouxe", c_convite, zoom=(1.1, 1.0), foco=((0.5, 0.4), (0.5, 0.5)), base=0.8, fonte=True)
    tsg = ev(250, "sem", "SEM PRECISAR GRITAR")
    cena(250, "sem", "sem-gritar", c_texto, linhas=((tsg, "SEM PRECISAR", 860, 120, BRANCO, None), (tsg + 0.08, "GRITAR", 1010, 140, CIANO, None)),
         icone="mudo", icone_t=tsg)
    # 41 outra referência / 42 espaço de poder
    tor = ev(254, "outra", "OUTRA REFERÊNCIA")
    cena(253, "uma", "referencia", c_texto, linhas=((tor, "OUTRA", 640, 150, BRANCO, None), (tor + 0.08, "REFERÊNCIA", 810, 140, CIANO, None)))
    tep = ev(261, "espaço", "ESPAÇO DE PODER", sfx="impacto", fx="shake")
    cena(256, "de", "espaco-poder", c_foto, z=(1.0, 1.1), box=(140, 180, 940, 980), linhas=((tep, "ESPAÇO DE PODER", 1170, 110, CIANO, None),))
    # 43 a mensagem
    cena(264, "E", "foto-mensagem", c_foto, z=(1.0, 1.18), box=(90, 170, 990, 1070))
    tme = ev(270, "mensagem", "A MENSAGEM")
    cena(267, "essa", "mensagem", c_foto, sfx=None, z=(1.18, 1.25), box=(90, 170, 990, 1070), linhas=((tme, "A MENSAGEM", 1220, 130, BRANCO, None),))
    # 44 pesquisa é pra todo mundo
    tpq2 = ev(276, "pesquisa", "PESQUISA É PRA"); ttm = ev(280, "todo", "TODO MUNDO", sfx="impacto", fx="flash+shake")
    cena(275, "A", "pesquisa", c_texto, linhas=((tpq2, "PESQUISA", 560, 150, BRANCO, None), (tpq2 + 0.1, "É PRA", 720, 120, BRANCO, None),
                                                 (ttm, "TODO MUNDO", 900, 160, CIANO, None)), extra=lambda c, t, t0: confete(c, t, ttm, 110, 31))
    # 45 final
    tcm = ev(284, "me", "COMENTA AQUI (pulsando)"); tcv = ev(288, "como", "COMO VOCÊ LEU ISSO?")
    cena(282, "E", "final", c_final, t_comenta=tcm, t_como=tcv)
    CENAS.sort(key=lambda x: x[0])


def _aneis(c, t, t0):
    if t < t0:
        return
    d = ImageDraw.Draw(c)
    for k in range(3):
        q = ((t - t0) / dur(1.4) + k / 3) % 1
        r = 120 + 700 * q
        d.ellipse((W / 2 - r, 720 - r, W / 2 + r, 720 + r), outline=CIANO + (int(140 * (1 - q)),), width=4)


# ======================================================================
# legenda palavra por palavra
# ======================================================================
def grupos():
    gs, cur = [], []
    for i, p in enumerate(P):
        cur.append(i)
        quebra = p["w"][-1] in ".,?!:" or len(cur) == 3 or (i + 1 < len(P) and P[i + 1]["s"] - p["e"] > 0.35)
        if quebra:
            gs.append(cur); cur = []
    if cur:
        gs.append(cur)
    out = []
    for k, g in enumerate(gs):
        ini = P[g[0]]["s"]
        fim = P[gs[k + 1][0]]["s"] if k + 1 < len(gs) else TOTAL
        fim = min(fim, P[g[-1]]["e"] + 0.6)
        out.append((ini, fim, g))
    return out


GRUPOS = None


@lru_cache(maxsize=512)
def L_palavra(txt, ativa, tam):
    f = font("Black", tam)
    bb = f.getbbox(txt, stroke_width=10); pad = 16
    lay = Image.new("RGBA", (bb[2] - bb[0] + 2 * pad, bb[3] - bb[1] + 2 * pad + 20), (0, 0, 0, 0))
    ImageDraw.Draw(lay).text((pad - bb[0], pad - bb[1]), txt, font=f, fill=CIANO if ativa else BRANCO, stroke_width=10, stroke_fill=(0, 0, 0))
    return lay


def legenda(c, t):
    for ini, fim, g in GRUPOS:
        if ini <= t < fim:
            break
    else:
        return
    ws = [re.sub(r"[.,?!:]+$", "", P[i]["w"]).upper() for i in g]
    atual = max([k for k, i in enumerate(g) if P[i]["s"] <= t] or [0])
    tam = 92
    while True:
        larg = sum(L_palavra(x, k == atual, tam if k != atual else round(tam * 1.12)).width for k, x in enumerate(ws)) + 4 * (len(ws) - 1)
        if larg <= 1010 or tam <= 54:
            break
        tam -= 6
    x = (W - larg) / 2
    for k, x_ in enumerate(ws):
        at = k == atual
        lay = L_palavra(x_, at, round(tam * 1.12) if at else tam)
        if at:  # pop da palavra falada
            e = 1.0 + 0.07 * (1 - ease_out((t - P[g[k]]["s"]) / dur(0.16)))
            put(c, lay, x + lay.width / 2, CAP_Y + 4, e)
        else:
            comp(c, lay, x, CAP_Y - lay.height / 2 + 6)
        x += lay.width + 4


# ======================================================================
# quadro
# ======================================================================
def camera(c, t):
    esc, dx, dy, fl = 1.0, 0.0, 0.0, 0.0
    for (t0, _, _, _) in CENAS:  # transição rápida: punch-in de entrada em todo corte
        if 0 <= t - t0 < 0.3:
            esc *= 1.0 + 0.07 * (1 - ease_out((t - t0) / dur(0.28)))
    for (t0, tipo, forca) in FX:
        k = t - t0
        if k < 0 or k > 0.5:
            continue
        if tipo == "punch":
            esc *= 1.0 + 0.10 * forca * (1 - ease_out(k / dur(0.4)))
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


def quadro(n):
    t = n / FPS
    k = max([j for j, s in enumerate(CENAS) if s[0] <= t] or [0])
    t0, nome, func, kw = CENAS[k]
    c = fundo(t)
    func(c, t, t0, **kw)
    c, fl = camera(c, t)
    # corte com flash curtinho (transição rápida)
    if 0 <= t - t0 < 2 / FPS:
        fl = max(fl, 0.18)
    if fl > 0:
        c.alpha_composite(Image.new("RGBA", (W, H), (255, 255, 255, int(255 * fl))))
    legenda(c, t)
    if nome != "final":
        comp(c, L_logo_canto(), W - L_logo_canto().width - 44, 70)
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
    # ritmo: mudança de foco no máximo a cada 3 s
    marcas = sorted(set([round(e[0], 3) for e in EVENTOS] + [round(f[0], 3) for f in FX]))
    marcas = [0.0] + [m for m in marcas if m > 0] + [P[-1]["e"]]
    gaps = [(b - a, a, b) for a, b in zip(marcas, marcas[1:])]
    pior = max(gaps)
    print(f"cenas: {len(CENAS)} | eventos: {len(EVENTOS)} | maior intervalo sem mudança: {pior[0]:.2f} s ({pior[1]:.2f}-{pior[2]:.2f})")
    for g in gaps:
        if g[0] > 3.0:
            print("  PASSOU DE 3 s:", g)
    # sincronia: quadro em que o texto entra x início da palavra
    rows, maior = [], 0.0
    for (t, tipo, rot, i, sfx) in sorted(EVENTOS):
        q_txt = math.ceil(t * FPS - 1e-6)          # primeiro quadro com o texto (quadro n mostra t=n/30)
        dif = q_txt - P[i]["s"] * FPS
        maior = max(maior, abs(dif))
        rows.append([P[i]["w"], f"{P[i]['s']:.3f}", f"{q_txt / FPS:.3f}", q_txt, f"{dif:+.2f}", rot, tipo])
    # legenda: cada palavra
    for i, p in enumerate(P):
        q = math.ceil(p["s"] * FPS - 1e-6); dif = q - p["s"] * FPS; maior = max(maior, abs(dif))
    with open(os.path.join(WORK, "sincronia.csv"), "w", newline="", encoding="utf-8-sig") as f:
        wr = csv.writer(f, delimiter=";")
        wr.writerow(["palavra", "fala_s", "texto_na_tela_s", "quadro", "dif_quadros", "elemento", "tipo"])
        wr.writerows(rows)
    print(f"sincronia: {len(rows)} entradas de texto/cena + {len(P)} palavras de legenda | maior diferença {maior:.2f} quadro")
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

"""6 quadros de estilo + contact sheet (não é o render final).
uso: python estilo.py  -> estilo/q1..q6.png e contact_sheet_estilo.png
"""
import json, os
from PIL import Image, ImageDraw, ImageFilter
from motionlib import *  # noqa

OUT = os.path.join(BASE, "estilo"); os.makedirs(OUT, exist_ok=True)
PAL = json.load(open(os.path.join(BASE, "work", "palavras.json"), encoding="utf-8"))["words"]


def leg(t):
    """grupo de até 3 palavras da frase em curso e índice da palavra falada em t"""
    i = max([k for k, w in enumerate(PAL) if w["s"] <= t] or [0])
    g0 = i - (i % 3) if True else i
    # grupos começam em fronteira de frase quando possível
    ini = i
    while ini > 0 and i - ini < 2 and PAL[ini - 1]["w"][-1] not in ".,?!:":
        ini -= 1
    grupo = PAL[ini: ini + 3]
    fim = ini + len(grupo)
    for k in range(ini, fim):
        if PAL[k]["w"][-1] in ".,?!:":
            grupo = PAL[ini: k + 1]; break
    import re
    return [re.sub(r"[.,?!:]+$", "", w["w"]) for w in grupo], i - ini


def q1_abertura(t=1.0):
    c = fundo_marca(t)
    gz = 1.0 + 0.08 * ease_out(prog(t, 0, 2.0))
    foto = cover(gregory(), 900, 900, zoom=gz, fy=0.35)
    box = (90, 250, 990, 1150)
    sombra(c, box, rad=56); c.alpha_composite(rounded(foto, 56), box[:2]); glow_borda(c, box, 56)
    # contador 304 MIL
    n = round(304 * ease_out(prog(t, 0.0, 1.6)))
    fn = font("Black", 200); txt = f"{n} MIL"; tw = fn.getlength("304 MIL")
    x0 = (W - tw - 150) / 2
    coracao(c, x0 + 55, 1300, 110)
    d = ImageDraw.Draw(c); d.text((x0 + 150, 1185), txt, font=fn, fill=BRANCO, stroke_width=6, stroke_fill=(0, 0, 0))
    tarja(c, "CURTIDAS", 1105, tam=64, rot=-3)
    w, a = leg(t); legenda(c, w, a)
    logo_canto(c)
    return c


def q2_convite(t=2.4):
    c = fundo_marca(t)
    cv = convite(); s = 820 / cv.width
    z = 1.06 - 0.06 * ease_out(prog(t, 1.6, 0.9))
    cw, ch = round(cv.width * s * z), round(cv.height * s * z)
    im = rounded(cv.resize((cw, ch), Image.LANCZOS), 40)
    x, y = (W - cw) // 2, 150
    sombra(c, (x, y, x + cw, y + ch), rad=40); c.alpha_composite(im, (x, y))
    etiqueta_fonte(c, y=y + ch + 30)
    vinheta(c, 90)
    w, a = leg(t); legenda(c, w, a, y=1600)
    logo_canto(c)
    return c


def q3_comentario(t=7.2):
    c = fundo_marca(t)
    bg = cover(convite(), W, H, zoom=1.25, fy=0.15).filter(ImageFilter.GaussianBlur(28)).convert("RGBA")
    bg.putalpha(90); c.alpha_composite(bg)
    vinheta(c, 170)
    tarja(c, "FUROU A BOLHA", 430, tam=104, rot=-2.5)
    cm = comentario("jzuppelari"); s = 1010 / cm.width
    p = ease_back(prog(t, 5.63, 0.5))
    sc = 0.85 + 0.15 * p
    cw, ch = round(cm.width * s * sc), round(cm.height * s * sc)
    card = rounded(cm.resize((cw, ch), Image.LANCZOS), 34)
    x, y = (W - cw) // 2, 620
    sombra(c, (x, y, x + cw, y + ch), rad=34); c.alpha_composite(card, (x, y)); glow_borda(c, (x, y, x + cw, y + ch), 34, larg=4)
    etiqueta_fonte(c, y=y + ch + 34)
    w, a = leg(t); legenda(c, w, a)
    logo_canto(c)
    return c


def q4_isa(t=15.3):
    c = fundo_marca(t, foco=(0.5, 0.42))
    p = ease_out(prog(t, 14.69, 0.6))
    # cartão de nome: "Profa. Dra. Isa · Athenas AI"
    cw, ch = 980, 250
    x, y = (W - cw) // 2, int(700 + 60 * (1 - p))
    lay = Image.new("RGBA", (cw, ch), (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
    d.rounded_rectangle((0, 0, cw - 1, ch - 1), 44, fill=(0x16, 0x16, 0x16, 240))
    d.rounded_rectangle((0, 0, 22, ch - 1), 11, fill=CIANO + (255,))
    f1 = font("Black", 92); f2 = font("ExtraBold", 62)
    d.text((64, 30), "Profa. Dra. Isa", font=f1, fill=BRANCO)
    d.text((66, 148), "·", font=f2, fill=BRANCO)
    d.text((66 + f2.getlength("· "), 148), "Athenas", font=f2, fill=BRANCO)
    d.text((66 + f2.getlength("· Athenas "), 148), "AI", font=f2, fill=CIANO)
    lay.alpha_composite(Image.new("RGBA", (cw, ch), (0, 0, 0, 0)))
    sombra(c, (x, y, x + cw, y + ch), rad=44); c.alpha_composite(lay, (x, y)); glow_borda(c, (x, y, x + cw, y + ch), 44, larg=4)
    texto_c(c, "CHEGOU AGORA?", 420, 70, cor=CIANO, alpha=150)
    w, a = leg(t); legenda(c, w, a)
    logo_canto(c)
    return c


def q5_padrao(t=57.3):
    c = fundo_marca(t)
    z = 1.12 + 0.05 * ease_out(prog(t, 56.0, 2.0))
    foto = cover(gregory(), W, 1500, zoom=z, fy=0.35).convert("RGBA")
    c.alpha_composite(foto, (0, 120))
    escuro = Image.new("RGBA", (W, H), (0, 0, 0, 110)); c.alpha_composite(escuro)
    trinca(c, 560, 760, ease_out(prog(t, 56.9, 0.45)))
    vinheta(c, 200)
    tarja(c, "QUEBROU UM PADRÃO", 1180, tam=104, rot=-3, escala=0.95 + 0.05 * ease_back(prog(t, 56.9, 0.4)))
    w, a = leg(t); legenda(c, w, a)
    logo_canto(c)
    return c


def q6_final(t=97.8):
    c = fundo_marca(t, foco=(0.5, 0.5))
    p = ease_back(prog(t, 95.84, 0.6))
    cw, ch = 860, 300
    x, y = (W - cw) // 2, 330
    lay = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    ImageDraw.Draw(lay).rounded_rectangle((0, 0, cw - 1, ch - 1), 48, fill=CLARO + (255,))
    lg = logo(720); lay.alpha_composite(lg, ((cw - lg.width) // 2, (ch - lg.height) // 2))
    sc = 0.8 + 0.2 * p
    lay = lay.resize((round(cw * sc), round(ch * sc)), Image.LANCZOS)
    x, y = (W - lay.width) // 2, y + (ch - lay.height) // 2
    sombra(c, (x, y, x + lay.width, y + lay.height), rad=48); c.alpha_composite(lay, (x, y))
    texto_c(c, "COMO VOCÊ", 790, 120)
    texto_c(c, "LEU ISSO?", 930, 120, cor=CIANO)
    tarja(c, "COMENTA AQUI", 1200, tam=80, rot=-2, escala=1.0 + 0.05 * abs(__import__("math").sin(t * 6)))
    w, a = leg(t); legenda(c, w, a, y=1500)
    return c


QS = [("1 abertura 00:01.5", q1_abertura(1.5)), ("2 convite 00:02.4", q2_convite(2.4)),
      ("3 comentario 00:07.2", q3_comentario(7.2)), ("4 apresentacao 00:15.3", q4_isa(15.3)),
      ("5 destaque 00:57.3", q5_padrao(57.3)), ("6 final 01:37.8", q6_final(97.8))]
for k, (nome, im) in enumerate(QS, 1):
    im.convert("RGB").save(os.path.join(OUT, f"q{k}.png"))
# contact sheet 3x2
tw, th = 540, 960; pad = 30; topo = 60
sheet = Image.new("RGB", (3 * tw + 4 * pad, 2 * (th + topo) + 3 * pad), (40, 40, 44))
d = ImageDraw.Draw(sheet); f = font("ExtraBold", 30)
for k, (nome, im) in enumerate(QS):
    cx, cy = k % 3, k // 3
    x = pad + cx * (tw + pad); y = pad + cy * (th + topo + pad)
    d.text((x, y + 10), nome, font=f, fill=(230, 230, 230))
    sheet.paste(im.convert("RGB").resize((tw, th), Image.LANCZOS), (x, y + topo))
p = os.path.join(BASE, "contact_sheet_estilo.png"); sheet.save(p); print(p)

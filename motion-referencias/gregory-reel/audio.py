"""Trilha + SFX gerados por código, ducking e mixagem final.

Voz (work/voz_125.wav, -16 LUFS) em primeiro plano. Trilha ~20 dB abaixo da voz quando ela fala
(sobe ~4 dB nas pausas), fade de 0,5 s no início e no fim. SFX presos aos eventos do render.py
(mesmos tempos de palavra). Saída: work/mix.wav (48 kHz estéreo, -16 LUFS, pico < -1 dBTP).
"""
import json, os, re, subprocess, sys, wave
import numpy as np
from scipy.signal import butter, sosfilt, lfilter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import render  # noqa: E402

SR = 48000
WORK = render.WORK
TOTAL = render.TOTAL
N = int(TOTAL * SR)
rng = np.random.default_rng(7)


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        print(r.stderr[-1500:]); raise SystemExit("falhou")
    return r.stderr


def wav_le(p):
    w = wave.open(p, "rb"); a = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
    return a.reshape(-1, w.getnchannels()) if w.getnchannels() > 1 else a


def wav_grava(p, x):
    x = np.clip(x, -1, 1)
    if x.ndim == 1: x = x[:, None]
    w = wave.open(p, "wb"); w.setnchannels(x.shape[1]); w.setsampwidth(2); w.setframerate(SR)
    w.writeframes((x * 32767).astype("<i2").tobytes()); w.close()


def lufs(p):
    st = run(["ffmpeg", "-hide_banner", "-i", p, "-af", "ebur128=peak=true", "-f", "null", "-"])
    s = st[st.rfind("Summary"):]
    i = float(re.search(r"I:\s+(-?[\d.]+) LUFS", s).group(1)); tp = float(re.search(r"Peak:\s+(-?[\d.]+) dBFS", s).group(1))
    return i, tp


def env(n, a, r):
    t = np.arange(n) / SR
    e = np.minimum(1, t / max(a, 1e-4)) * np.exp(-np.maximum(0, t - a) / r)
    return e


def lp(x, fc, ordem=2):
    return sosfilt(butter(ordem, fc, "low", fs=SR, output="sos"), x)


def hp(x, fc, ordem=2):
    return sosfilt(butter(ordem, fc, "high", fs=SR, output="sos"), x)


def bp(x, f1, f2):
    return sosfilt(butter(2, [f1, f2], "band", fs=SR, output="sos"), x)


nota = lambda m: 440 * 2 ** ((m - 69) / 12)

# ---------------- trilha (96 BPM, Am F C G) ----------------
BPM = 96; BEAT = 60 / BPM; BAR = 4 * BEAT
ACORDES = [(57, 60, 64), (53, 57, 60), (48, 52, 55), (55, 59, 62)]  # Am F C G
musica = np.zeros((N, 2), np.float32)
t_all = np.arange(N) / SR
# pad: serras desafinadas, filtradas, troca de acorde com crossfade
pad = np.zeros((N, 2), np.float32)
nbar = int(np.ceil(TOTAL / BAR)) + 1
for b in range(nbar):
    ac = ACORDES[b % 4]; i0 = int(b * BAR * SR); i1 = min(N, int((b + 1) * BAR * SR + 0.3 * SR))
    if i0 >= N: break
    tt = np.arange(i1 - i0) / SR
    seg = np.zeros((i1 - i0, 2), np.float32)
    for m in ac:
        for ch, det in ((0, 0.997), (1, 1.003)):
            f = nota(m) * det
            seg[:, ch] += (2 * ((tt * f) % 1) - 1) * 0.12 + np.sin(2 * np.pi * f / 2 * tt) * 0.10
    e = np.minimum(1, tt / 0.25) * np.minimum(1, np.maximum(0, (len(tt) / SR - tt)) / 0.3)
    pad[i0:i1] += seg * e[:, None]
pad = np.stack([lp(pad[:, 0], 900), lp(pad[:, 1], 900)], 1)
musica += pad * 0.8
# baixo, kick, palma e chimbal
for k in range(int(TOTAL / BEAT) + 1):
    tb = k * BEAT; i0 = int(tb * SR)
    if i0 >= N: break
    beat = k % 4; bar = k // 4; raiz = ACORDES[bar % 4][0] - 24
    if beat in (0, 2):  # kick
        n = int(0.35 * SR); tt = np.arange(n) / SR
        f = 45 + 80 * np.exp(-tt / 0.03); ph = 2 * np.pi * np.cumsum(f) / SR
        kk = np.sin(ph) * env(n, 0.002, 0.12) * 0.55
        musica[i0:i0 + n] += kk[: N - i0, None]
    if beat in (0, 2, 3):  # baixo
        n = int(0.5 * SR); tt = np.arange(n) / SR
        bb = np.sin(2 * np.pi * nota(raiz) * tt) * env(n, 0.01, 0.25) * 0.30
        musica[i0:i0 + n] += bb[: N - i0, None]
    if beat in (1, 3):  # palma suave
        n = int(0.18 * SR); cl = bp(rng.standard_normal(n), 900, 3000) * env(n, 0.002, 0.05) * 0.18
        musica[i0:i0 + n, 0] += cl[: N - i0] * 0.9; musica[i0:i0 + n, 1] += cl[: N - i0]
    for sub in (0.5,):  # chimbal no contratempo
        j0 = int((tb + sub * BEAT) * SR); n = int(0.05 * SR)
        if j0 + n < N:
            hh = hp(rng.standard_normal(n), 7000) * env(n, 0.001, 0.015) * 0.10
            musica[j0:j0 + n, 0] += hh * 0.8; musica[j0:j0 + n, 1] += hh

# ---------------- voz e ducking ----------------
voz = wav_le(os.path.join(WORK, "voz_125.wav")).astype(np.float32)
voz = np.pad(voz, (0, max(0, N - len(voz))))[:N]
hop = int(0.01 * SR); nf = N // hop
rms = np.sqrt(np.mean(voz[: nf * hop].reshape(nf, hop) ** 2, 1) + 1e-12)
ativo = (20 * np.log10(rms) > -42).astype(float)
# segura 180 ms para não "bombear" entre palavras
seg = int(0.18 / 0.01); at = ativo.copy()
for k in range(1, seg + 1):
    at[:-k] = np.maximum(at[:-k], ativo[k:]); at[k:] = np.maximum(at[k:], ativo[:-k])
alvo_db = np.where(at > 0, 0.0, 4.0)       # +4 dB nas pausas
g = np.zeros_like(alvo_db); g[0] = alvo_db[0]
for k in range(1, len(g)):                   # ataque 60 ms / soltura 350 ms
    c = 0.01 / 0.06 if alvo_db[k] < g[k - 1] else 0.01 / 0.35
    g[k] = g[k - 1] + (alvo_db[k] - g[k - 1]) * min(1, c)
duck = np.interp(np.arange(N), np.arange(len(g)) * hop, 10 ** (g / 20)).astype(np.float32)

# nível da trilha: medida sozinha e posta ~20 dB abaixo da voz (voz -16 -> trilha -36 sob a voz)
tmp = os.path.join(WORK, "trilha_crua.wav"); wav_grava(tmp, musica / (np.abs(musica).max() + 1e-9) * 0.5)
i_m, _ = lufs(tmp)
ganho = 10 ** ((-36.0 - i_m) / 20) * 0.5 / (np.abs(musica).max() + 1e-9)
musica = musica * ganho * duck[:, None]
fade = int(0.5 * SR)
musica[:fade] *= np.linspace(0, 1, fade)[:, None]; musica[-fade:] *= np.linspace(1, 0, fade)[:, None]


# ---------------- efeitos sonoros ----------------
def sfx(tipo):
    if tipo == "whoosh":
        n = int(0.42 * SR); x = rng.standard_normal(n)
        fc = 300 + 5000 * np.sin(np.linspace(0, np.pi, n)) ** 2
        y = np.zeros(n); a = 0.0
        for k in range(0, n, 64):  # passa-baixa variando
            al = 1 - np.exp(-2 * np.pi * fc[k] / SR)
            blk = x[k:k + 64]; out = lfilter([al], [1, al - 1], blk, zi=[a * (1 - al)])
            y[k:k + 64] = out[0]; a = out[0][-1]
        e = np.sin(np.linspace(0, np.pi, n)) ** 2
        return hp(y, 150) * e, 0.30, 0.055  # (som, offset antes do evento, pico)
    if tipo == "pop":
        n = int(0.09 * SR); tt = np.arange(n) / SR
        f = 500 + 900 * np.exp(-tt / 0.02); y = np.sin(2 * np.pi * np.cumsum(f) / SR) * env(n, 0.001, 0.03)
        return y, 0.0, 0.10
    if tipo == "impacto":
        n = int(0.7 * SR); tt = np.arange(n) / SR
        f = 32 + 90 * np.exp(-tt / 0.04); y = np.sin(2 * np.pi * np.cumsum(f) / SR) * env(n, 0.002, 0.22)
        y += lp(rng.standard_normal(n), 2500) * env(n, 0.001, 0.05) * 0.5
        return y, 0.0, 0.16
    if tipo == "tick":
        n = int(0.025 * SR); y = hp(rng.standard_normal(n), 3000) * env(n, 0.0005, 0.006)
        return y, 0.0, 0.05
    if tipo == "contador":
        n = int(1.0 * SR); y = np.zeros(n)
        for j, tk in enumerate(np.arange(0, 0.9, 0.055)):
            m = int(0.03 * SR); k0 = int(tk * SR); tt = np.arange(m) / SR
            y[k0:k0 + m] += np.sin(2 * np.pi * (1200 + j * 60) * tt) * env(m, 0.0005, 0.008)
        return y, 0.0, 0.05
    if tipo == "brilho":
        n = int(0.9 * SR); tt = np.arange(n) / SR
        y = sum(np.sin(2 * np.pi * f * tt) * env(n, 0.003, 0.25 + 0.05 * j) for j, f in enumerate((1568, 2349, 3136, 3951)))
        return y, 0.0, 0.06
    if tipo == "vidro":
        n = int(0.8 * SR); tt = np.arange(n) / SR
        y = hp(rng.standard_normal(n), 2500) * env(n, 0.001, 0.08) * 0.8
        y += sum(np.sin(2 * np.pi * f * tt) * env(n, 0.001, 0.12) * 0.3 for f in (2730, 3910, 5170, 6620))
        imp = sfx("impacto")[0]; y[:len(imp)] += imp[:n] * 0.9
        return y, 0.0, 0.17
    return None


sfx_trilha = np.zeros(N, np.float32)
render._init()
usados = []
for (t, tipo, rot, i, s) in sorted(render.EVENTOS):
    if not s:
        continue
    r = sfx(s)
    if r is None:
        continue
    y, off, pico = r
    y = y / (np.abs(y).max() + 1e-9) * pico
    i0 = int((t - off) * SR)
    if i0 < 0:
        y = y[-i0:]; i0 = 0
    n = min(len(y), N - i0)
    sfx_trilha[i0:i0 + n] += y[:n].astype(np.float32)
    usados.append((round(t, 3), s, rot))

mix = musica.copy()
mix[:, 0] += voz + sfx_trilha; mix[:, 1] += voz + sfx_trilha
cru = os.path.join(WORK, "mix_cru.wav"); wav_grava(cru, mix * 0.7)

# loudnorm em duas passadas (linear) + limitador de segurança
st = run(["ffmpeg", "-hide_banner", "-y", "-i", cru, "-af", "loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"])
m = json.loads(re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", st, re.S).group(0))
ln = (f"loudnorm=I=-16:TP=-1.5:LRA=11:measured_I={m['input_i']}:measured_TP={m['input_tp']}:"
      f"measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true")
out = os.path.join(WORK, "mix.wav")
run(["ffmpeg", "-v", "error", "-y", "-i", cru, "-af", ln + ",alimiter=limit=0.84:level=false", "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", out])
i_f, tp_f = lufs(out)
# conferência: trilha x voz
wav_grava(os.path.join(WORK, "so_trilha.wav"), musica)
i_t, _ = lufs(os.path.join(WORK, "so_trilha.wav"))
print(f"SFX: {len(usados)} | trilha sozinha (com ducking): {i_t:.1f} LUFS | mix final: {i_f:.1f} LUFS, pico {tp_f:.1f} dBTP")

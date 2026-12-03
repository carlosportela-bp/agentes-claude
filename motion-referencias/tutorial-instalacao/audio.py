"""Trilha + SFX gerados por código, ducking e mixagem final.

Voz (voice_final.wav) normalizada em -16 LUFS em primeiro plano. Trilha ~20 dB abaixo da voz quando ela fala
(sobe ~4 dB nas pausas), fade de 0,5 s no início e no fim. SFX presos aos eventos do render.py
(mesmos tempos de palavra). Saída: work/mix.wav (48 kHz estéreo, ~-16 LUFS, pico < -1 dBTP).
"""
import json, os, re, subprocess, sys, wave
import numpy as np
from scipy.signal import butter, sosfilt, lfilter, resample_poly

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import render  # noqa: E402

SR = 48000
WORK = render.WORK
TOTAL = render.TOTAL
N = int(TOTAL * SR)
rng = np.random.default_rng(7)


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        print(r.stderr[-1500:]); raise SystemExit("falhou")
    return r.stderr


def wav_le(p):
    w = wave.open(p, "rb"); sr = w.getframerate()
    a = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
    if w.getnchannels() > 1:
        a = a.reshape(-1, w.getnchannels()).mean(1)
    if sr != SR:
        a = resample_poly(a, SR, sr).astype(np.float32)
    return a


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


def lufs_arr(x, nome):
    p = os.path.join(WORK, nome); wav_grava(p, x); return lufs(p)


def env(n, a, r):
    t = np.arange(n) / SR
    return np.minimum(1, t / max(a, 1e-4)) * np.exp(-np.maximum(0, t - a) / r)


def lp(x, fc, ordem=2): return sosfilt(butter(ordem, fc, "low", fs=SR, output="sos"), x)
def hp(x, fc, ordem=2): return sosfilt(butter(ordem, fc, "high", fs=SR, output="sos"), x)
def bp(x, f1, f2): return sosfilt(butter(2, [f1, f2], "band", fs=SR, output="sos"), x)


nota = lambda m: 440 * 2 ** ((m - 69) / 12)

# ---------------- trilha (116 BPM, Cm Ab Eb Bb, pop escuro com pulso) ----------------
BPM = 116; BEAT = 60 / BPM; BAR = 4 * BEAT
ACORDES = [(60, 63, 67), (56, 60, 63), (58, 63, 67), (58, 62, 65)]  # Cm Ab Eb/Bb Bb
RAIZ = [36, 32, 39, 34]
musica = np.zeros((N, 2), np.float32)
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
            seg[:, ch] += (2 * ((tt * f) % 1) - 1) * 0.11 + np.sin(2 * np.pi * f / 2 * tt) * 0.10
    e = np.minimum(1, tt / 0.2) * np.minimum(1, np.maximum(0, (len(tt) / SR - tt)) / 0.3)
    pad[i0:i1] += seg * e[:, None]
pad = np.stack([lp(pad[:, 0], 1000), lp(pad[:, 1], 1000)], 1)
# "respiração" do pad no ritmo (sidechain da batida)
tb = (np.arange(N) / SR) % BEAT
pump = 0.55 + 0.45 * np.minimum(1, tb / (BEAT * 0.6))
musica += pad * (0.75 * pump)[:, None]
for k in range(int(TOTAL / BEAT) + 1):
    t0 = k * BEAT; i0 = int(t0 * SR)
    if i0 >= N: break
    beat = k % 4; bar = k // 4; raiz = RAIZ[bar % 4]
    n = int(0.32 * SR); tt = np.arange(n) / SR  # kick em todo tempo
    f = 48 + 90 * np.exp(-tt / 0.028); kk = np.sin(2 * np.pi * np.cumsum(f) / SR) * env(n, 0.002, 0.11) * 0.55
    musica[i0:i0 + n] += kk[: N - i0, None]
    for sub in (0.0, 0.5):  # baixo em colcheia (oitava no contratempo)
        j0 = int((t0 + sub * BEAT) * SR); n = int(0.24 * SR)
        if j0 + n < N:
            tt = np.arange(n) / SR; fb = nota(raiz + (12 if sub else 0))
            bb = (np.sin(2 * np.pi * fb * tt) + 0.3 * np.sin(4 * np.pi * fb * tt)) * env(n, 0.006, 0.12) * 0.26
            musica[j0:j0 + n] += bb[:, None]
    if beat in (1, 3):  # palma
        n = int(0.18 * SR); cl = bp(rng.standard_normal(n), 900, 3200) * env(n, 0.002, 0.05) * 0.2
        musica[i0:i0 + n, 0] += cl[: N - i0] * 0.9; musica[i0:i0 + n, 1] += cl[: N - i0]
    for sub in (0.25, 0.5, 0.75):  # chimbal em semicolcheia
        j0 = int((t0 + sub * BEAT) * SR); n = int(0.04 * SR)
        if j0 + n < N:
            hh = hp(rng.standard_normal(n), 7500) * env(n, 0.001, 0.012) * (0.10 if sub == 0.5 else 0.05)
            musica[j0:j0 + n, 0] += hh * 0.8; musica[j0:j0 + n, 1] += hh
    for sub in (0.0, 0.5):  # pluck arpejado (identidade, brilho)
        j0 = int((t0 + sub * BEAT) * SR); n = int(0.22 * SR)
        if j0 + n < N:
            ac = ACORDES[bar % 4]; m = ac[(k * 2 + int(sub * 2)) % 3] + 12
            tt = np.arange(n) / SR
            pl = np.sign(np.sin(2 * np.pi * nota(m) * tt)) * env(n, 0.002, 0.07) * 0.05
            pl = lp(pl, 2600)
            pan = 0.3 if (k % 2) else -0.3
            musica[j0:j0 + n, 0] += pl * (1 - pan); musica[j0:j0 + n, 1] += pl * (1 + pan)

# ---------------- voz e ducking ----------------
voz = wav_le(render.VOZ)
voz = np.pad(voz, (0, max(0, N - len(voz))))[:N]
i_v, _ = lufs_arr(voz, "voz_crua.wav")
voz = voz * 10 ** ((-16.0 - i_v) / 20)  # voz em -16 LUFS
hop = int(0.01 * SR); nf = N // hop
rms = np.sqrt(np.mean(voz[: nf * hop].reshape(nf, hop) ** 2, 1) + 1e-12)
ativo = (20 * np.log10(rms) > -42).astype(float)
seg = int(0.18 / 0.01); at = ativo.copy()
for k in range(1, seg + 1):
    at[:-k] = np.maximum(at[:-k], ativo[k:]); at[k:] = np.maximum(at[k:], ativo[:-k])
alvo_db = np.where(at > 0, 0.0, 4.0)
g = np.zeros_like(alvo_db); g[0] = alvo_db[0]
for k in range(1, len(g)):  # ataque 60 ms / soltura 350 ms
    c = 0.01 / 0.06 if alvo_db[k] < g[k - 1] else 0.01 / 0.35
    g[k] = g[k - 1] + (alvo_db[k] - g[k - 1]) * min(1, c)
duck = np.interp(np.arange(N), np.arange(len(g)) * hop, 10 ** (g / 20)).astype(np.float32)

i_m, _ = lufs_arr(musica / (np.abs(musica).max() + 1e-9) * 0.5, "trilha_crua.wav")
ganho = 10 ** ((-33.5 - i_m) / 20) * 0.5 / (np.abs(musica).max() + 1e-9)
musica = musica * ganho * duck[:, None]
fade = int(0.5 * SR)
musica[:fade] *= np.linspace(0, 1, fade)[:, None]; musica[-fade:] *= np.linspace(1, 0, fade)[:, None]


# ---------------- efeitos sonoros ----------------
def sfx(tipo):
    if tipo == "whoosh":
        n = int(0.36 * SR); x = rng.standard_normal(n)
        fc = 300 + 5500 * np.sin(np.linspace(0, np.pi, n)) ** 2
        y = np.zeros(n); a = 0.0
        for k in range(0, n, 64):
            al = 1 - np.exp(-2 * np.pi * fc[k] / SR)
            blk = x[k:k + 64]; out = lfilter([al], [1, al - 1], blk, zi=[a * (1 - al)])
            y[k:k + 64] = out[0]; a = out[0][-1]
        e = np.sin(np.linspace(0, np.pi, n)) ** 2
        return hp(y, 150) * e, 0.22, 0.06
    if tipo == "pop":
        n = int(0.09 * SR); tt = np.arange(n) / SR
        f = 520 + 950 * np.exp(-tt / 0.02); y = np.sin(2 * np.pi * np.cumsum(f) / SR) * env(n, 0.001, 0.03)
        return y, 0.0, 0.10
    if tipo == "impacto":
        n = int(0.7 * SR); tt = np.arange(n) / SR
        f = 34 + 95 * np.exp(-tt / 0.04); y = np.sin(2 * np.pi * np.cumsum(f) / SR) * env(n, 0.002, 0.22)
        y += lp(rng.standard_normal(n), 2500) * env(n, 0.001, 0.05) * 0.5
        return y, 0.0, 0.16
    if tipo == "tick":
        n = int(0.025 * SR); y = hp(rng.standard_normal(n), 3000) * env(n, 0.0005, 0.006)
        return y, 0.0, 0.06
    if tipo == "click":
        n = int(0.05 * SR); tt = np.arange(n) / SR
        y = hp(rng.standard_normal(n), 2000) * env(n, 0.0003, 0.004) + np.sin(2 * np.pi * 1900 * tt) * env(n, 0.0005, 0.008) * 0.6
        return y, 0.0, 0.11
    if tipo == "typing":
        n = int(0.3 * SR); y = np.zeros(n)
        for j, tk in enumerate((0.0, 0.055, 0.105, 0.17)):
            m = int(0.02 * SR); k0 = int(tk * SR)
            y[k0:k0 + m] += hp(rng.standard_normal(m), 2500) * env(m, 0.0003, 0.004) * (1 - 0.15 * j)
        return y, 0.0, 0.06
    if tipo == "plop":
        n = int(0.16 * SR); tt = np.arange(n) / SR
        f = 620 * np.exp(-tt / 0.05) + 140; y = np.sin(2 * np.pi * np.cumsum(f) / SR) * env(n, 0.001, 0.05)
        return y, 0.0, 0.12
    if tipo == "contador":
        n = int(1.4 * SR); y = np.zeros(n)
        for j, tk in enumerate(np.arange(0, 1.3, 0.13)):
            m = int(0.03 * SR); k0 = int(tk * SR); tt = np.arange(m) / SR
            y[k0:k0 + m] += np.sin(2 * np.pi * (1500 if j % 2 else 1150) * tt) * env(m, 0.0005, 0.008)
        return y, 0.0, 0.05
    if tipo == "brilho":
        n = int(0.9 * SR); tt = np.arange(n) / SR
        y = sum(np.sin(2 * np.pi * f * tt) * env(n, 0.003, 0.25 + 0.05 * j) for j, f in enumerate((1568, 2349, 3136, 3951)))
        return y, 0.0, 0.06
    return None


sfx_trilha = np.zeros(N, np.float32)
render._init()
usados = []
for (t, s) in sorted(render.SONS):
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
    usados.append((round(t, 3), s))

mix = musica.copy()
mix[:, 0] += voz + sfx_trilha; mix[:, 1] += voz + sfx_trilha
i_mix, _ = lufs_arr(mix * 0.7, "mix_cru.wav")
G = 0.7 * 10 ** ((-16.0 - i_mix) / 20)      # ganho linear único (voz, trilha e SFX juntos)
cru = os.path.join(WORK, "mix_cru.wav"); wav_grava(cru, mix * G)
out = os.path.join(WORK, "mix.wav")
run(["ffmpeg", "-v", "error", "-y", "-i", cru, "-af", "alimiter=limit=0.82:level=false:attack=1:release=60",
     "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", out])
i_f, tp_f = lufs(out)
i_vz, _ = lufs_arr(np.stack([voz, voz], 1) * G, "so_voz.wav")
i_t, _ = lufs_arr(musica * G, "so_trilha.wav")
# trilha só nos trechos com voz (o que o ouvinte compara)
mask = np.repeat(at > 0, hop)[:N]
mask = np.pad(mask, (0, N - len(mask)))
i_tv, _ = lufs_arr((musica * G)[mask], "so_trilha_sob_voz.wav")
res = dict(sfx=len(usados), mix_lufs=i_f, mix_tp=tp_f, voz_lufs=i_vz, trilha_lufs=i_t, trilha_sob_voz_lufs=i_tv,
           voz_menos_trilha_db=round(i_vz - i_tv, 1))
json.dump(res, open(os.path.join(WORK, "audio_medidas.json"), "w"), indent=1)
print(res)

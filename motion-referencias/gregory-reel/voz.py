"""Voz da Isa: junta a1+a2+a3 (ordem do roteiro), encurta silêncios mortos, 1.25x, loudnorm -16 LUFS.

uso: python voz.py
saída: work/voz_125.wav (48 kHz mono) + work/voz_edl.json
"""
import json, os, re, subprocess
import numpy as np

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(BASE, "work")
SR = 48000
ORDEM = ["a1", "a2", "a3"]
TH_DB = -40.0      # abaixo disso = silêncio
MIN_SIL = 0.30     # silêncio mais longo que isso é encurtado (tempo de origem)
KEEP = 0.26        # pausa que fica (origem) -> ~0.21 s em 1.25x
EDGE = 0.08        # respiro no começo/fim de cada arquivo
GAP_ARQ = 0.30     # pausa entre arquivos (origem)
XF = int(0.008 * SR)


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        print(r.stderr[-2000:]); raise SystemExit("falhou")
    return r.stderr


def load(nome):
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", os.path.join(BASE, "audio", nome + ".ogg"),
                        "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"], capture_output=True, check=True)
    return np.frombuffer(r.stdout, np.float32).copy()


def silencios(a):
    hop = int(0.01 * SR)
    n = len(a) // hop
    rms = np.sqrt(np.mean(a[: n * hop].reshape(n, hop) ** 2, axis=1) + 1e-12)
    db = 20 * np.log10(rms)
    quiet = db < TH_DB
    runs, i = [], 0
    while i < n:
        if quiet[i]:
            j = i
            while j < n and quiet[j]:
                j += 1
            runs.append((i * hop / SR, j * hop / SR))
            i = j
        else:
            i += 1
    return runs, len(a) / SR


def fade(x):
    x = x.copy()
    k = min(XF, len(x) // 2)
    if k:
        r = np.linspace(0, 1, k, dtype=np.float32)
        x[:k] *= r; x[-k:] *= r[::-1]
    return x


partes, edl, t_out = [], [], 0.0
for nome in ORDEM:
    a = load(nome)
    runs, dur = silencios(a)
    ini = runs[0][1] - EDGE if runs and runs[0][0] == 0 else 0.0
    fim = runs[-1][0] + EDGE if runs and runs[-1][1] >= dur - 0.02 else dur
    # trechos falados: corta silêncios internos longos
    keep, cur = [], ini
    for s, e in runs:
        if s <= ini or e >= fim:
            continue
        if e - s > MIN_SIL:
            keep.append((cur, s + KEEP / 2)); cur = e - KEEP / 2
    keep.append((cur, fim))
    for s, e in keep:
        seg = fade(a[int(s * SR): int(e * SR)])
        partes.append(seg)
        edl.append({"arq": nome, "s": round(s, 3), "e": round(e, 3), "out_s": round(t_out, 3)})
        t_out += len(seg) / SR
    partes.append(np.zeros(int(GAP_ARQ * SR), np.float32)); t_out += GAP_ARQ
partes.pop(); t_out -= GAP_ARQ

junto = np.concatenate(partes)
raw32 = os.path.join(WORK, "voz_10.f32")
junto.astype("<f4").tofile(raw32)
raw = os.path.join(WORK, "voz_10.wav")
run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "1", "-i", raw32, "-c:a", "pcm_f32le", raw])
print(f"montado 1.0x: {len(junto)/SR:.2f} s  ({len(edl)} trechos)")

pre = "highpass=f=80:p=2,afftdn=nr=6:nf=-50,atempo=1.25"
st = run(["ffmpeg", "-hide_banner", "-y", "-i", raw, "-af",
          pre + ",loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"])
m = json.loads(re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", st, re.S).group(0))
ln = (f"loudnorm=I=-16:TP=-1.5:LRA=11:measured_I={m['input_i']}:measured_TP={m['input_tp']}:"
      f"measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true")
out = os.path.join(WORK, "voz_125.wav")
run(["ffmpeg", "-v", "error", "-y", "-i", raw, "-af", pre + "," + ln + ",alimiter=limit=0.85:level=false",
     "-ar", str(SR), "-ac", "1", "-c:a", "pcm_s16le", out])
st = run(["ffmpeg", "-hide_banner", "-i", out, "-af", "ebur128=peak=true", "-f", "null", "-"])
summ = st[st.rfind("Summary"):]
print(re.sub(r"\s+", " ", summ))
json.dump(edl, open(os.path.join(WORK, "voz_edl.json"), "w"), indent=1)

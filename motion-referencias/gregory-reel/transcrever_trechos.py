"""Retranscreve o áudio FINAL em trechos curtos (cortados em silêncio), com offset.

uso: python transcrever_trechos.py work/voz_125_16k.wav work/final_trechos.json
"""
import json, sys, wave
import numpy as np
from faster_whisper import WhisperModel

src, out = sys.argv[1], sys.argv[2]
w = wave.open(src, "rb"); SR = w.getframerate()
a = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
hop = int(0.01 * SR); n = len(a) // hop
db = 20 * np.log10(np.sqrt(np.mean(a[: n * hop].reshape(n, hop) ** 2, axis=1) + 1e-12))
# centros de pausas (>=120 ms abaixo de -38 dB)
pausas, i = [], 0
while i < n:
    if db[i] < -38:
        j = i
        while j < n and db[j] < -38: j += 1
        if (j - i) * 0.01 >= 0.12: pausas.append((i + j) / 2 * 0.01)
        i = j
    else:
        i += 1
dur = len(a) / SR
cortes, ini = [0.0], 0.0
ALVO, MAX = 12.0, 18.0
while dur - ini > MAX:
    cand = [p for p in pausas if ini + 6 < p < ini + MAX]
    c = min(cand, key=lambda p: abs(p - (ini + ALVO))) if cand else ini + ALVO
    cortes.append(c); ini = c
cortes.append(dur)
print("cortes:", [round(c, 2) for c in cortes])

model = WhisperModel("mobiuslabsgmbh/faster-whisper-large-v3-turbo", device="cpu", compute_type="int8", cpu_threads=8)
words = []
for k in range(len(cortes) - 1):
    s, e = cortes[k], cortes[k + 1]
    seg_a = a[int(s * SR): int(e * SR)]
    segs, _ = model.transcribe(seg_a, language="pt", word_timestamps=True, vad_filter=False, beam_size=5,
                               condition_on_previous_text=False)
    txt = []
    for sg in segs:
        for wd in sg.words or []:
            words.append({"w": wd.word.strip(), "s": round(wd.start + s, 3), "e": round(wd.end + s, 3),
                          "p": round(wd.probability, 2), "trecho": k})
            txt.append(wd.word)
    print(f"[{s:6.2f}-{e:6.2f}]" + "".join(txt), flush=True)
json.dump({"cortes": cortes, "words": words, "dur": dur}, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

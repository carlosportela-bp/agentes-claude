"""Lista final de palavras (áudio FINAL 1.25x): texto corrigido pelo roteiro + início refinado pela energia.

Base: work/final_trechos.json (retranscrito em trechos). Onde a palavra vem depois de uma pausa,
o início é encaixado no ataque real da voz (energia), que desempata whisper inteiro x trechos.
uso: python palavras.py   -> work/palavras.json
"""
import json, os, re, wave
import numpy as np

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(BASE, "work")
FPS = 30

B = json.load(open(os.path.join(WORK, "final_trechos.json"), encoding="utf-8"))
words = [dict(w) for w in B["words"]]
DUR = B["dur"]

# ---- correções de transcrição (o que ela FALOU; grafia do roteiro) ----
def limpa(t):
    return re.sub(r"\.\.\.$", "", t)
for w in words:
    w["w"] = limpa(w["w"])
# índice -> texto; inserções de palavras que o whisper em trechos perdeu
def acha(seq, ini=0):
    toks = [re.sub(r"[^\wà-ú]", "", w["w"].lower()) for w in words]
    for i in range(ini, len(toks) - len(seq) + 1):
        if toks[i:i + len(seq)] == seq:
            return i
    raise SystemExit("não achei " + " ".join(seq))

# "uso de A" -> "uso de IA"
i = acha(["uso", "de", "a"]); words[i + 2]["w"] = "IA"
# "CAPES." -> "Capes."
i = acha(["da", "capes"]); words[i + 1]["w"] = "Capes."
# "furar bolha": o whisper no áudio inteiro ouviu "furar a bolha" (o "a" emendado no "furar")
i = acha(["furar", "bolha"])
words.insert(i + 1, {"w": "a", "s": words[i]["e"], "e": words[i]["e"], "p": 0.5, "trecho": words[i]["trecho"], "emendada": True})
words[i + 1]["s"] = words[i + 1]["e"] = round(words[i]["e"] - 0.08, 3)
words[i]["e"] = words[i + 1]["s"]
words[i + 1]["e"] = words[i + 2]["s"]
# "celebrando com ele, teve" -> "celebrando com ele e teve" (o "e" aparece nas outras duas transcrições)
i = acha(["ele", "teve"])
words[i]["w"] = "ele"
mid = round((words[i]["e"] + words[i + 1]["s"]) / 2, 3)
words.insert(i + 1, {"w": "e", "s": max(words[i]["e"] - 0.06, mid - 0.06), "e": words[i + 1]["s"], "p": 0.5, "trecho": words[i]["trecho"], "emendada": True})
words[i]["e"] = words[i + 1]["s"]
# "pensar." no fim do trecho -> "pensar,"
i = acha(["e", "pensar"]); words[i + 1]["w"] = "pensar:"
i = acha(["e", "dito", "olha"]); words[i + 1]["w"] = "dito:"; words[i + 2]["w"] = "olha,"
i = acha(["essa", "é", "a", "mensagem"]); words[i]["w"] = "essa"

ajustes = []
# ---- energia do áudio final ----
w16 = wave.open(os.path.join(WORK, "voz_125_16k.wav"), "rb"); SR = w16.getframerate()
a = np.frombuffer(w16.readframes(w16.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
hop = int(0.005 * SR); n = len(a) // hop
db = 20 * np.log10(np.sqrt(np.mean(a[: n * hop].reshape(n, hop) ** 2, axis=1) + 1e-12))
# ataques: vale < -35 dB seguido de voz > -20 dB em até 60 ms
ATAQ = [k * 0.005 for k in range(12, n) if db[k] > -20 and db[k - 1] <= -20 and db[max(0, k - 12):k].min() < -35]

# ---- consenso com a passada no áudio inteiro ----
F = [w for s in json.load(open(os.path.join(WORK, "final.json"), encoding="utf-8"))["voz_125_16k.wav"] for s2 in [s] for w in s2["words"]]
import difflib
nz = lambda t: re.sub(r"[^\wà-ú]", "", t.lower()).replace("para", "pra")
sm = difflib.SequenceMatcher(None, [nz(w["w"]) for w in words], [nz(w["w"]) for w in F], autojunk=False)
revisar = []
for op, i1, i2, j1, j2 in sm.get_opcodes():
    if op != "equal":
        continue
    for i, j in zip(range(i1, i2), range(j1, j2)):
        sa, sb = words[i]["s"], F[j]["s"]
        if abs(sa - sb) <= 2 / FPS:
            words[i]["s"] = round((sa + sb) / 2, 3); words[i]["ok"] = "consenso"
        else:
            perto = [t for t in ATAQ if min(sa, sb) - 0.12 <= t <= max(sa, sb) + 0.12]
            if perto:
                t = min(perto, key=lambda t: min(abs(t - sa), abs(t - sb)))
                words[i]["s"] = round(t, 3); words[i]["ok"] = "ataque"
            else:
                words[i]["ok"] = "revisar"; revisar.append((words[i]["w"], sa, sb))
            ajustes.append((words[i]["w"], sa, sb, words[i]["s"], words[i]["ok"]))
# ordem e fins
for k in range(1, len(words)):
    if words[k]["s"] <= words[k - 1]["s"]:
        words[k]["s"] = round(words[k - 1]["s"] + 0.05, 3)
    words[k - 1]["e"] = min(words[k - 1]["e"], words[k]["s"]) if words[k - 1]["e"] > words[k]["s"] else words[k - 1]["e"]
# ---- inícios de frase: fim da pausa funda (>=80 ms abaixo de -40 dB) ----
hop10 = int(0.01 * SR); n10 = len(a) // hop10
db10 = 20 * np.log10(np.sqrt(np.mean(a[: n10 * hop10].reshape(n10, hop10) ** 2, axis=1) + 1e-12))
PAUSAS, k = [], 0
while k < n10:
    if db10[k] < -40:
        j = k
        while j < n10 and db10[j] < -40: j += 1
        if j - k >= 8: PAUSAS.append((k * 0.01, j * 0.01))
        k = j
    else:
        k += 1
Fm = {}
for op, i1, i2, j1, j2 in sm.get_opcodes():
    if op == "equal":
        for i, j in zip(range(i1, i2), range(j1, j2)): Fm[i] = F[j]["s"]
for k, w in enumerate(words):
    if w.get("ok") == "revisar":
        fins = [e for s_, e in PAUSAS if abs(e - w["s"]) <= 0.35 and (k == 0 or e > words[k - 1]["s"] + 0.1)]
        if fins:
            w["s"] = round(min(fins, key=lambda e: abs(e - w["s"])), 3); w["ok"] = "fim-da-pausa"
        else:
            w["s"] = round((w["s"] + Fm.get(k, w["s"])) / 2, 3); w["ok"] = "media"
        ajustes.append((w["w"], 0, 0, w["s"], w["ok"]))
    for s_, e in PAUSAS:
        if s_ + 0.03 < w["s"] < e - 0.03:
            ajustes.append((w["w"], w["s"], 0, round(e, 3), "dentro-da-pausa"))
            w["s"] = round(e, 3); w.setdefault("ok", "dentro-da-pausa")
    if k:
        words[k - 1]["e"] = min(words[k - 1]["e"], w["s"])
# grafia
for w in words:
    if w["w"] == "doutor.": w["w"] = "doutor"
i = acha(["e", "para", "mim"]); words[i + 1]["w"] = "pra"; words[i + 2]["w"] = "mim,"
for w in words:
    w["e"] = max(w["e"], w["s"] + 0.06)
    w["f"] = round(w["s"] * FPS)  # quadro de entrada
json.dump({"dur": DUR, "fps": FPS, "words": words}, open(os.path.join(WORK, "palavras.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
if __name__ == "__main__":
    for x in ajustes:
        print(f"{x[0]:15s} trechos={x[1]:6.2f} inteiro={x[2]:6.2f} -> {x[3]:6.2f} {x[4]}")
    print(len(words), "palavras;", f"{DUR:.2f} s")

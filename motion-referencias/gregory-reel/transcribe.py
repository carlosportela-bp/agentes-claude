import json, sys, time, wave
import numpy as np
def load(f):
    w=wave.open(f,'rb'); a=np.frombuffer(w.readframes(w.getnframes()),dtype=np.int16).astype(np.float32)/32768.0; return a
from faster_whisper import WhisperModel

model_name = sys.argv[1]
out = sys.argv[2]
files = sys.argv[3:]
t0 = time.time()
model = WhisperModel(model_name, device="cpu", compute_type="int8", cpu_threads=8)
res = {}
for f in files:
    segs, info = model.transcribe(
        load(f), language="pt", word_timestamps=True, vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 300}, beam_size=5,
        condition_on_previous_text=False,
    )
    items = []
    for s in segs:
        items.append({
            "start": s.start, "end": s.end, "text": s.text.strip(),
            "words": [{"w": w.word, "s": w.start, "e": w.end, "p": w.probability} for w in (s.words or [])],
        })
        print(f"[{s.start:7.2f}-{s.end:7.2f}] {s.text.strip()}", flush=True)
    res[f] = items
json.dump(res, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("DONE", round(time.time() - t0), "s")

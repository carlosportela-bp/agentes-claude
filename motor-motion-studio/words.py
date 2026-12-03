"""Word timings with faster-whisper (local). Captions and on-screen text are synced to these."""
import json, os
from util import load_config, log

DEFAULT_MODEL = "large-v3-turbo"


def transcribe(job, audio_path, out_dir, language=None, model=None, script=None):
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        raise RuntimeError("Transcription module missing. Reinstall Agente de Motion Viral.")
    name = model or load_config().get("whisper_model") or DEFAULT_MODEL
    job.update(0.05, "Getting the listening model ready (first time only, about a minute)")
    try:
        m = WhisperModel(name, device="cpu", compute_type="int8")
    except Exception as e:
        log("model load failed, falling back to small:", e)
        name = "small"; m = WhisperModel(name, device="cpu", compute_type="int8")
    job.update(0.2, "Listening to every word")
    kw = {"word_timestamps": True, "vad_filter": False, "beam_size": 5}
    if language:
        kw["language"] = language
    if script:
        kw["initial_prompt"] = script[:800]  # helps spelling of names; captions still follow what was said
    from util import load_audio
    pcm = load_audio(audio_path, sr=16000)  # decode with our ffmpeg (no PyAV dependency)
    segs, info = m.transcribe(pcm, **kw)
    words, total = [], max(info.duration, 0.1)
    for s in segs:
        for w in s.words or []:
            t = w.word.strip()
            if t:
                words.append({"i": len(words), "w": t, "start": round(w.start, 3), "end": round(w.end, 3)})
        job.update(0.2 + 0.75 * min(1, s.end / total), f"Listening to every word: {int(100 * min(1, s.end / total))}%")
    out = os.path.join(out_dir, "words.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(words, f, ensure_ascii=False, indent=0)
    # compact numbered view so Claude can pin on-screen text to word indexes
    lines, cur = [], []
    for w in words:
        cur.append(f"{w['i']}:{w['w']}@{w['start']:.2f}")
        if w["w"][-1:] in ".?!" or len(cur) >= 12:
            lines.append(" ".join(cur)); cur = []
    if cur:
        lines.append(" ".join(cur))
    return {"words_path": out, "count": len(words), "language": info.language, "model": name,
            "duration_s": round(info.duration, 2), "indexed_words": "\n".join(lines),
            "note": "Pin on-screen text to words with \"at\": {\"word\": i}. Check spelling of names; fix the w field in words.json if Whisper misheard."}

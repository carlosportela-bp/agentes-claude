"""Voice: clean up the buyer's own recordings, or make a narrator voice (Kokoro, local) or ElevenLabs (their key)."""
import json, os, urllib.request
import numpy as np
from util import SR, ffmpeg, run, load_audio, write_wav, loudnorm_2pass, loudness, load_config, log

TH_DB = -40.0     # below this is silence
MIN_SIL = 0.30    # silences longer than this get shortened (source time)
KEEP = 0.26       # pause that stays
EDGE = 0.08       # breath kept at start/end of each file
GAP_FILES = 0.30  # pause between files
XF = int(0.008 * SR)


def _silences(a):
    hop = int(0.01 * SR); n = len(a) // hop
    if n == 0:
        return [], len(a) / SR
    db = 20 * np.log10(np.sqrt(np.mean(a[: n * hop].reshape(n, hop) ** 2, axis=1) + 1e-12))
    quiet = db < TH_DB
    runs, i = [], 0
    while i < n:
        if quiet[i]:
            j = i
            while j < n and quiet[j]:
                j += 1
            runs.append((i * hop / SR, j * hop / SR)); i = j
        else:
            i += 1
    return runs, len(a) / SR


def _fade(x):
    x = x.copy(); k = min(XF, len(x) // 2)
    if k:
        r = np.linspace(0, 1, k, dtype=np.float32); x[:k] *= r; x[-k:] *= r[::-1]
    return x


def prepare_voice(job, paths, out_dir, speed=1.0, trim_silence=True, denoise=True):
    """join recordings in order, shorten dead air, speed up (pitch kept), clean, -16 LUFS"""
    if not paths:
        raise ValueError("Give at least one audio file.")
    speed = float(speed)
    if not 0.8 <= speed <= 1.5:
        raise ValueError("speed must be between 0.8 and 1.5 (above 1.5 sounds rushed).")
    parts = []
    for k, p in enumerate(paths):
        job.update(0.05 + 0.4 * k / len(paths), f"Listening to recording {k + 1} of {len(paths)}")
        a = load_audio(p)
        if trim_silence:
            runs, dur = _silences(a)
            ini = runs[0][1] - EDGE if runs and runs[0][0] == 0 else 0.0
            fim = runs[-1][0] + EDGE if runs and runs[-1][1] >= dur - 0.02 else dur
            keep, cur = [], max(0.0, ini)
            for s, e in runs:
                if s <= ini or e >= fim:
                    continue
                if e - s > MIN_SIL:
                    keep.append((cur, s + KEEP / 2)); cur = e - KEEP / 2
            keep.append((cur, fim))
            for s, e in keep:
                parts.append(_fade(a[int(s * SR): int(e * SR)]))
        else:
            parts.append(a)
        parts.append(np.zeros(int(GAP_FILES * SR), np.float32))
    parts.pop()
    joined = np.concatenate(parts)
    raw = os.path.join(out_dir, "voice_joined.wav"); write_wav(raw, joined)
    job.update(0.55, "Cleaning up background noise and tightening the pace")
    chain = ["highpass=f=80"]
    if denoise:
        chain.append("afftdn=nf=-30")
    if abs(speed - 1.0) > 1e-3:
        chain.append(f"atempo={speed:.4f}")
    mid = os.path.join(out_dir, "voice_clean.wav")
    run([ffmpeg(), "-v", "error", "-y", "-i", raw, "-af", ",".join(chain), "-ar", str(SR), "-ac", "1", mid])
    job.update(0.8, "Balancing the volume for phones")
    out = os.path.join(out_dir, "voice_final.wav")
    loudnorm_2pass(mid, out, extra_after="alimiter=limit=0.84:level=false")
    i, tp = loudness(out)
    dur = len(load_audio(out)) / SR
    return {"voice_path": out, "duration_s": round(dur, 2), "lufs": round(i, 1), "true_peak_db": round(tp, 1),
            "speed": speed, "note": "Now run transcribe on voice_path to get word timings for captions and sync."}


# ---------------- synthetic narrator ----------------
def kokoro_paths():
    cfg = load_config()
    base = cfg.get("kokoro_dir") or os.path.join(os.path.expanduser("~"), ".cache", "kokoro")
    return os.path.join(base, "kokoro-v1.0.onnx"), os.path.join(base, "voices-v1.0.bin")


KOKORO_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"


def _download_kokoro(job, model, voices):
    """first use only: fetch the narrator voice (about 350 MB) with friendly progress"""
    os.makedirs(os.path.dirname(model), exist_ok=True)
    for name, dest in (("voices-v1.0.bin", voices), ("kokoro-v1.0.onnx", model)):
        if os.path.isfile(dest):
            continue
        tmp = dest + ".part"
        with urllib.request.urlopen(KOKORO_URL + name, timeout=60) as r, open(tmp, "wb") as f:
            total = int(r.headers.get("Content-Length") or 0); got = 0
            while True:
                b = r.read(1 << 20)
                if not b:
                    break
                f.write(b); got += len(b)
                if total:
                    job.update(0.02 + 0.08 * got / total, f"Setting up the narrator voice (first time only): {int(100 * got / total)}%")
        os.replace(tmp, dest)


KOKORO_LANG = {"en": ("en-us", "af_heart"), "pt": ("pt-br", "pf_dora"), "es": ("es", "ef_dora"),
               "fr": ("fr-fr", "ff_siwis"), "it": ("it", "if_sara")}


def make_voice(job, text_blocks, out_dir, provider="kokoro", voice=None, speed=1.0, gap_s=0.25, language="en"):
    """one block per line of the script; blocks are joined with a short pause"""
    if isinstance(text_blocks, str):
        text_blocks = [t for t in text_blocks.split("\n") if t.strip()]
    clips = []
    if provider == "kokoro":
        model, voices = kokoro_paths()
        if not (os.path.isfile(model) and os.path.isfile(voices)):
            _download_kokoro(job, model, voices)
        from kokoro_onnx import Kokoro
        k = Kokoro(model, voices)
        for i, t in enumerate(text_blocks):
            job.update(0.1 + 0.7 * i / len(text_blocks), f"Recording the narrator, line {i + 1} of {len(text_blocks)}")
            lang, default_voice = KOKORO_LANG.get((language or "en")[:2].lower(), KOKORO_LANG["en"])
            samples, sr = k.create(t, voice=voice or default_voice, speed=float(speed), lang=lang)
            p = os.path.join(out_dir, f"tts_{i:02d}.wav"); write_wav(p, samples, sr); clips.append(p)
    elif provider == "elevenlabs":
        key = os.environ.get("ELEVENLABS_API_KEY") or load_config().get("elevenlabs_api_key")
        if not key:
            raise RuntimeError("No ElevenLabs key saved. Use save_settings with elevenlabs_api_key first.")
        vid = voice or load_config().get("elevenlabs_voice_id")
        if not vid:
            raise RuntimeError("Tell me which ElevenLabs voice_id to use (from your ElevenLabs account).")
        for i, t in enumerate(text_blocks):
            job.update(0.1 + 0.7 * i / len(text_blocks), f"Recording with your ElevenLabs voice, line {i + 1} of {len(text_blocks)}")
            req = urllib.request.Request(
                f"https://api.elevenlabs.io/v1/text-to-speech/{vid}?output_format=mp3_44100_128",
                data=json.dumps({"text": t, "model_id": "eleven_multilingual_v2",
                                 # ready-made Reel delivery: lively but steady, close to the original voice
                                 "voice_settings": {"stability": 0.42, "similarity_boost": 0.8, "style": 0.35,
                                                    "use_speaker_boost": True, "speed": max(0.7, min(1.2, float(speed)))}}).encode(),
                headers={"xi-api-key": key, "Content-Type": "application/json", "Accept": "audio/mpeg"})
            with urllib.request.urlopen(req, timeout=120) as r:
                mp3 = r.read()
            p = os.path.join(out_dir, f"tts_{i:02d}.mp3")
            with open(p, "wb") as f:
                f.write(mp3)
            clips.append(p)
    else:
        raise ValueError("provider must be 'kokoro' or 'elevenlabs'")
    # join with pauses, measure each block (scenes follow the audio, never the reverse)
    job.update(0.85, "Putting the lines together")
    parts, blocks, t = [], [], 0.0
    for i, p in enumerate(clips):
        a = load_audio(p); d = len(a) / SR
        blocks.append({"block": i, "text": text_blocks[i], "start": round(t, 3), "end": round(t + d, 3)})
        parts += [a, np.zeros(int(gap_s * SR), np.float32)]; t += d + gap_s
    raw = os.path.join(out_dir, "voice_tts_raw.wav"); write_wav(raw, np.concatenate(parts[:-1]))
    out = os.path.join(out_dir, "voice_final.wav")
    loudnorm_2pass(raw, out, extra_after="alimiter=limit=0.84:level=false")
    return {"voice_path": out, "duration_s": round(t - gap_s, 2), "blocks": blocks,
            "label_reminder": "This is an AI narrator voice. Instagram/Meta asks you to label realistic AI audio when you post.",
            "note": "Now run transcribe on voice_path for word timings."}

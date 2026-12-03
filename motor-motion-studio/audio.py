"""Music bed, sound effects on visual events and the final mix (voice first, -16 LUFS)."""
import os, random
import numpy as np
from util import SR, load_audio, write_wav, loudness, loudnorm_2pass, SFX_DIRS, log

CATEGORIES = ("whoosh", "pop", "impact", "tick", "counter", "shine", "glass", "glitch", "riser")


def _env(n, a, r):
    t = np.arange(n) / SR
    return np.minimum(1, t / max(a, 1e-4)) * np.exp(-np.maximum(0, t - a) / r)


# Butterworth-shaped filters done in the frequency domain (numpy only, no scipy: smaller install)
def _fft_filter(x, gain_fn):
    x = np.asarray(x, np.float64)
    n = len(x)
    if n == 0:
        return x
    nfft = 1 << int(np.ceil(np.log2(n)))
    X = np.fft.rfft(x, nfft)
    f = np.fft.rfftfreq(nfft, 1 / SR)
    return np.fft.irfft(X * gain_fn(f), nfft)[:n]


def _lp(x, fc, o=2): return _fft_filter(x, lambda f: 1 / np.sqrt(1 + (f / fc) ** (2 * o)))
def _hp(x, fc, o=2): return _fft_filter(x, lambda f: 1 / np.sqrt(1 + (fc / np.maximum(f, 1e-3)) ** (2 * o)))
def _bp(x, f1, f2): return _hp(_lp(x, f2), f1)
def _note(m): return 440 * 2 ** ((m - 69) / 12)


# ---------------- music bed (procedural, royalty-free by construction) ----------------
def music_bed(total, seed=7, bpm=96):
    rng = np.random.default_rng(seed)
    N = int(total * SR); beat = 60 / bpm; bar = 4 * beat
    chords = [(57, 60, 64), (53, 57, 60), (48, 52, 55), (55, 59, 62)]
    mus = np.zeros((N, 2), np.float32)
    pad = np.zeros((N, 2), np.float32)
    for b in range(int(np.ceil(total / bar)) + 1):
        ac = chords[b % 4]; i0 = int(b * bar * SR); i1 = min(N, int((b + 1) * bar * SR + 0.3 * SR))
        if i0 >= N: break
        tt = np.arange(i1 - i0) / SR; seg = np.zeros((i1 - i0, 2), np.float32)
        for m in ac:
            for ch, det in ((0, 0.997), (1, 1.003)):
                f = _note(m) * det
                seg[:, ch] += (2 * ((tt * f) % 1) - 1) * 0.12 + np.sin(2 * np.pi * f / 2 * tt) * 0.10
        e = np.minimum(1, tt / 0.25) * np.minimum(1, np.maximum(0, (len(tt) / SR - tt)) / 0.3)
        pad[i0:i1] += seg * e[:, None]
    mus += np.stack([_lp(pad[:, 0], 900), _lp(pad[:, 1], 900)], 1) * 0.8
    for k in range(int(total / beat) + 1):
        i0 = int(k * beat * SR)
        if i0 >= N: break
        bt = k % 4; root = chords[(k // 4) % 4][0] - 24
        if bt in (0, 2):
            n = int(0.35 * SR); tt = np.arange(n) / SR
            f = 45 + 80 * np.exp(-tt / 0.03)
            mus[i0:i0 + n] += (np.sin(2 * np.pi * np.cumsum(f) / SR) * _env(n, 0.002, 0.12) * 0.55)[: N - i0, None]
        if bt in (0, 2, 3):
            n = int(0.5 * SR); tt = np.arange(n) / SR
            mus[i0:i0 + n] += (np.sin(2 * np.pi * _note(root) * tt) * _env(n, 0.01, 0.25) * 0.30)[: N - i0, None]
        if bt in (1, 3):
            n = int(0.18 * SR); cl = _bp(rng.standard_normal(n), 900, 3000) * _env(n, 0.002, 0.05) * 0.18
            mus[i0:i0 + n, 0] += cl[: N - i0] * 0.9; mus[i0:i0 + n, 1] += cl[: N - i0]
        j0 = int((k * beat + beat / 2) * SR); n = int(0.05 * SR)
        if j0 + n < N:
            hh = _hp(rng.standard_normal(n), 7000) * _env(n, 0.001, 0.015) * 0.10
            mus[j0:j0 + n, 0] += hh * 0.8; mus[j0:j0 + n, 1] += hh
    return mus


def music_nerd(total, seed=7, bpm=120, key_times=()):
    """high-energy tech bed: 4-on-the-floor kick, sidechained pad, 16th arpeggio, risers and a drop before key moments"""
    rng = np.random.default_rng(seed)
    N = int(total * SR); beat = 60 / bpm; bar = 4 * beat; s16 = beat / 4
    chords = [(57, 60, 64), (53, 57, 60), (48, 52, 55), (55, 59, 62)]  # Am F C G
    mus = np.zeros((N, 2), np.float32)
    t_all = np.arange(N) / SR
    # sidechain envelope (ducks pad/arp on every kick)
    ph = (t_all % beat) / beat
    pump = (1 - 0.65 * np.exp(-ph * 9)).astype(np.float32)
    # drop: silence the drums for half a beat before each key moment
    drum_gate = np.ones(N, np.float32)
    for kt in key_times:
        a, b = int(max(0, kt - beat * 0.5) * SR), int(kt * SR)
        drum_gate[a:b] = 0.0
    pad = np.zeros((N, 2), np.float32); arp = np.zeros(N, np.float32)
    for b in range(int(np.ceil(total / bar)) + 1):
        ac = chords[b % 4]; i0 = int(b * bar * SR); i1 = min(N, int((b + 1) * bar * SR + 0.2 * SR))
        if i0 >= N: break
        tt = np.arange(i1 - i0) / SR; seg = np.zeros((i1 - i0, 2), np.float32)
        for m in ac:
            for ch, det in ((0, 0.996), (1, 1.004)):
                f = _note(m) * det
                seg[:, ch] += (2 * ((tt * f) % 1) - 1) * 0.10
        e = np.minimum(1, tt / 0.05) * np.minimum(1, np.maximum(0, (len(tt) / SR - tt)) / 0.2)
        pad[i0:i1] += seg * e[:, None]
        notes = [ac[0] + 12, ac[1] + 12, ac[2] + 12, ac[1] + 24]
        for k in range(16):
            j0 = i0 + int(k * s16 * SR); n = int(s16 * SR * 0.9)
            if j0 + n >= N: break
            f = _note(notes[k % 4]); tt2 = np.arange(n) / SR
            sq = np.sign(np.sin(2 * np.pi * f * tt2)) * 0.5 + np.sin(2 * np.pi * f * 2 * tt2) * 0.2
            arp[j0:j0 + n] += (sq * _env(n, 0.002, 0.07) * 0.20).astype(np.float32)
    pad = np.stack([_lp(pad[:, 0], 1800), _lp(pad[:, 1], 1800)], 1)
    arp = _lp(arp, 3500)
    mus += pad * 0.55 * pump[:, None]
    mus[:, 0] += arp * 0.9 * pump; mus[:, 1] += arp * pump
    for k in range(int(total / beat) + 1):
        i0 = int(k * beat * SR)
        if i0 >= N: break
        g = drum_gate[min(i0, N - 1)]
        if g == 0:
            continue
        n = int(0.3 * SR); tt = np.arange(n) / SR
        f = 48 + 110 * np.exp(-tt / 0.025)
        kick = np.sin(2 * np.pi * np.cumsum(f) / SR) * _env(n, 0.001, 0.11) * 0.75
        mus[i0:i0 + n] += kick[: N - i0, None]
        root = chords[(k // 4) % 4][0] - 24
        for half in (0, 1):  # bass on the 8ths, off the kick
            j0 = i0 + int((half + 0.5) * beat / 2 * SR); n2 = int(beat / 2 * SR * 0.9)
            if j0 + n2 < N:
                tt2 = np.arange(n2) / SR
                bs = (2 * ((tt2 * _note(root)) % 1) - 1) * _env(n2, 0.004, 0.12) * 0.32
                mus[j0:j0 + n2] += _lp(bs, 600)[:, None]
        if k % 2 == 1:  # clap on 2 and 4
            n = int(0.2 * SR); cl = _bp(rng.standard_normal(n), 1000, 3500) * _env(n, 0.002, 0.06) * 0.30
            mus[i0:i0 + n, 0] += cl[: N - i0] * 0.9; mus[i0:i0 + n, 1] += cl[: N - i0]
        for q in range(4):  # 16th hats
            j0 = i0 + int(q * beat / 4 * SR); n = int(0.04 * SR)
            if j0 + n < N:
                hh = _hp(rng.standard_normal(n), 8000) * _env(n, 0.0005, 0.012) * (0.10 if q % 2 else 0.05)
                mus[j0:j0 + n, 0] += hh * 0.8; mus[j0:j0 + n, 1] += hh
    for kt in key_times:  # riser into each key moment
        n = int(1.0 * SR); i1 = int(kt * SR); i0 = max(0, i1 - n)
        if i1 <= i0: continue
        m = i1 - i0; sweep = np.linspace(0, 1, m) ** 2
        noise = _hp(rng.standard_normal(m), 1500) * sweep * 0.18
        mus[i0:i1, 0] += noise; mus[i0:i1, 1] += noise
    return mus


MUSIC_PROMPTS = {
    "nerd": "High-energy tech explainer beat, 120 BPM, punchy four-on-the-floor kick, bright arpeggiated synths, "
            "sidechained pads, short glitch fills, builds and drops every 8 bars, instrumental, no vocals.",
    "warm": "Warm, upbeat acoustic pop groove, 100 BPM, light claps, plucked guitar and soft keys, hopeful and personal, instrumental.",
    "luxury": "Sleek minimal deep-house groove, 118 BPM, airy pads, soft piano chords, confident and premium, instrumental.",
    "hype": "Aggressive trap-pop hype beat, 140 BPM half-time, heavy 808s, risers and impacts, instrumental, no vocals.",
}


def elevenlabs_music(out_dir, total, prompt=None, preset="nerd"):
    """the user's own ElevenLabs key; a royalty-free instrumental made for this exact length"""
    import json as _json, urllib.request
    from util import load_config
    key = os.environ.get("ELEVENLABS_API_KEY") or load_config().get("elevenlabs_api_key")
    if not key:
        raise RuntimeError("No ElevenLabs key saved. Use save_settings with elevenlabs_api_key first.")
    body = {"prompt": prompt or MUSIC_PROMPTS.get(preset, MUSIC_PROMPTS["nerd"]),
            "music_length_ms": int(min(600000, max(3000, (total + 0.5) * 1000))), "force_instrumental": True}
    req = urllib.request.Request("https://api.elevenlabs.io/v1/music?output_format=mp3_44100_128",
                                 data=_json.dumps(body).encode(),
                                 headers={"xi-api-key": key, "Content-Type": "application/json", "Accept": "audio/mpeg"})
    with urllib.request.urlopen(req, timeout=300) as r:
        data = r.read()
    p = os.path.join(out_dir, "music_elevenlabs.mp3")
    with open(p, "wb") as f:
        f.write(data)
    return p


# ---------------- sound effects ----------------
def _library():
    """files in sfx/<category>/ (licensed: CC0 or CC BY with credit in SONS.md)"""
    lib = {}
    for base in SFX_DIRS:
        for c in CATEGORIES:
            d = os.path.join(base, c)
            if os.path.isdir(d):
                for f in sorted(os.listdir(d)):
                    if f.lower().endswith((".wav", ".ogg", ".mp3", ".flac")):
                        lib.setdefault(c, []).append(os.path.join(d, f))
    return lib


def _synth(kind, rng):
    """code-made effect with per-event variation (pitch, length, colour) so no two sound identical"""
    v = rng.uniform(0.88, 1.14)
    if kind == "whoosh":
        n = int(0.42 * SR * v); x = rng.standard_normal(n)
        sweep = np.sin(np.linspace(0, np.pi, n)) ** 2           # dark -> bright -> dark
        dark, bright = _lp(x, 500), _lp(x, rng.uniform(3500, 6000))
        y = dark * (1 - sweep) + bright * sweep
        return _hp(y, 150) * sweep, 0.30 * v, 0.055
    if kind == "pop":
        n = int(0.09 * SR); tt = np.arange(n) / SR
        f = (500 + 900 * np.exp(-tt / 0.02)) * v
        return np.sin(2 * np.pi * np.cumsum(f) / SR) * _env(n, 0.001, 0.03), 0.0, 0.10
    if kind == "impact":
        n = int(0.7 * SR); tt = np.arange(n) / SR
        f = (32 + 90 * np.exp(-tt / 0.04)) * v
        y = np.sin(2 * np.pi * np.cumsum(f) / SR) * _env(n, 0.002, 0.22)
        y += _lp(rng.standard_normal(n), 2500) * _env(n, 0.001, 0.05) * 0.5
        return y, 0.0, 0.16
    if kind == "tick":
        n = int(0.025 * SR)
        return _hp(rng.standard_normal(n), 3000 * v) * _env(n, 0.0005, 0.006), 0.0, 0.05
    if kind == "counter":
        n = int(1.0 * SR); y = np.zeros(n)
        for j, tk in enumerate(np.arange(0, 0.9, 0.055)):
            m = int(0.03 * SR); k0 = int(tk * SR); tt = np.arange(m) / SR
            y[k0:k0 + m] += np.sin(2 * np.pi * (1200 * v + j * 60) * tt) * _env(m, 0.0005, 0.008)
        return y, 0.0, 0.05
    if kind == "shine":
        n = int(0.9 * SR); tt = np.arange(n) / SR
        y = sum(np.sin(2 * np.pi * f * v * tt) * _env(n, 0.003, 0.25 + 0.05 * j) for j, f in enumerate((1568, 2349, 3136, 3951)))
        return y, 0.0, 0.06
    if kind == "glass":
        n = int(0.8 * SR); tt = np.arange(n) / SR
        y = _hp(rng.standard_normal(n), 2500) * _env(n, 0.001, 0.08) * 0.8
        y += sum(np.sin(2 * np.pi * f * v * tt) * _env(n, 0.001, 0.12) * 0.3 for f in (2730, 3910, 5170, 6620))
        imp = _synth("impact", rng)[0]; y[: len(imp)] += imp[:n] * 0.9
        return y, 0.0, 0.17
    if kind == "glitch":
        n = int(0.22 * SR); y = np.zeros(n)
        for k in range(3):
            a = int(k * 0.07 * SR); m = int(0.04 * SR)
            sq = np.sign(np.sin(2 * np.pi * rng.uniform(180, 900) * np.arange(m) / SR))
            crushed = np.round(rng.standard_normal(m) * 3) / 3
            y[a:a + m] += (sq * 0.5 + crushed * 0.5) * _env(m, 0.0005, 0.02)
        return _hp(y, 300), 0.0, 0.07
    if kind == "riser":
        n = int(0.9 * SR); tt = np.arange(n) / SR; sweep = (tt / tt[-1]) ** 2
        noise = _hp(rng.standard_normal(n), 2000) * sweep
        tone = np.sin(2 * np.pi * np.cumsum(300 + 1800 * sweep) / SR) * sweep * 0.4
        return noise * 0.6 + tone, 0.9, 0.06
    return None


def build_mix(job, out_dir, total, voice_path=None, music="auto", events=(), sfx_mode="auto", seed=7,
              energy="high", key_times=(), loop=False):
    """returns (mix_path, report). events: list of (time_s, kind). loop=True: no fades (seamless looping video)"""
    N = int(total * SR)
    rng = np.random.default_rng(seed)
    voice = np.zeros(N, np.float32)
    if voice_path:
        v = load_audio(voice_path); voice[: min(N, len(v))] = v[:N]
    # music
    mus = np.zeros((N, 2), np.float32); music_kind = "none"; beat_s = None
    if isinstance(music, dict):
        if music.get("provider") == "elevenlabs":
            job.update(0.03, "Composing your soundtrack with ElevenLabs")
            music = elevenlabs_music(out_dir, total, music.get("prompt"), music.get("preset", "nerd"))
        else:
            music = "auto:" + music.get("style", "nerd")
    if music and music != "none":
        if music in ("auto", "auto:nerd", "auto:chill"):
            style = music.split(":")[1] if ":" in music else ("nerd" if energy == "high" else "chill")
            if style == "nerd":
                mus = music_nerd(total, seed=seed, key_times=key_times); music_kind = "generated (nerd, 120 BPM)"; beat_s = 0.5
            else:
                mus = music_bed(total, seed=seed); music_kind = "generated (chill, 96 BPM)"; beat_s = 60 / 96
        else:
            m = load_audio(music, mono=False)
            reps = int(np.ceil(N / max(1, len(m))))
            mus = np.tile(m, (reps, 1))[:N].astype(np.float32); music_kind = os.path.basename(music)
        # ducking: about 20 dB under the voice, +4 dB in pauses (attack 60 ms, release 350 ms)
        hop = int(0.01 * SR); nf = max(1, N // hop)
        rms = np.sqrt(np.mean(voice[: nf * hop].reshape(nf, hop) ** 2, 1) + 1e-12)
        active = (20 * np.log10(rms) > -42).astype(float)
        hold = int(0.18 / 0.01); act = active.copy()
        for k in range(1, hold + 1):
            act[:-k] = np.maximum(act[:-k], active[k:]); act[k:] = np.maximum(act[k:], active[:-k])
        target = np.where(act > 0, 0.0, 4.0) if voice_path else np.full(len(act), 4.0)
        g = np.zeros_like(target); g[0] = target[0]
        for k in range(1, len(g)):
            c = 0.01 / 0.06 if target[k] < g[k - 1] else 0.01 / 0.35
            g[k] = g[k - 1] + (target[k] - g[k - 1]) * min(1, c)
        duck = np.interp(np.arange(N), np.arange(len(g)) * hop, 10 ** (g / 20)).astype(np.float32)
        tmp = os.path.join(out_dir, "_music_raw.wav")
        write_wav(tmp, mus / (np.abs(mus).max() + 1e-9) * 0.5)
        i_m, _ = loudness(tmp); os.remove(tmp)
        gain = 10 ** ((-36.0 - i_m) / 20) * 0.5 / (np.abs(mus).max() + 1e-9)
        mus = mus * gain * duck[:, None]
        f = 0 if loop else min(int(0.5 * SR), N // 4)
        if f:
            mus[:f] *= np.linspace(0, 1, f)[:, None]; mus[-f:] *= np.linspace(1, 0, f)[:, None]
    # effects
    fx = np.zeros(N, np.float32); used = []; lib = _library() if sfx_mode != "none" else {}
    last_file = {}; synthetic = 0
    if sfx_mode != "none":
        for (t, kind) in sorted(events):
            y = off = None; pk = 0.1; src = "generated"
            files = lib.get(kind) or []
            if files:
                choices = [f for f in files if f != last_file.get(kind)] or files
                p = random.Random(int(t * 1000) + seed).choice(choices); last_file[kind] = p
                y = load_audio(p); off = 0.25 if kind == "whoosh" else 0.0
                pk = {"whoosh": 0.06, "impact": 0.16, "glass": 0.16}.get(kind, 0.1); src = os.path.basename(p)
            else:
                r = _synth(kind, rng)
                if r is None:
                    continue
                y, off, pk = r; synthetic += 1
            y = y / (np.abs(y).max() + 1e-9) * pk
            i0 = int((t - off) * SR)
            if i0 < 0:
                y = y[-i0:]; i0 = 0
            n = min(len(y), N - i0)
            if n > 0:
                fx[i0:i0 + n] += y[:n].astype(np.float32)
                used.append({"t": round(t, 3), "kind": kind, "source": src})
    mix = mus.copy(); mix[:, 0] += voice + fx; mix[:, 1] += voice + fx
    raw = os.path.join(out_dir, "_mix_raw.wav"); write_wav(raw, mix * 0.7)
    out = os.path.join(out_dir, "mix.wav")
    if voice_path or music_kind != "none":
        loudnorm_2pass(raw, out, extra_after="alimiter=limit=0.84:level=false")
    else:
        os.replace(raw, out)
    if os.path.exists(raw):
        os.remove(raw)
    i, tp = loudness(out) if (voice_path or music_kind != "none") else (None, None)
    return out, {"music": music_kind, "beat_s": beat_s, "sfx_count": len(used), "sfx_generated": synthetic,
                 "sfx": used, "mix_lufs": i, "mix_true_peak_db": tp}

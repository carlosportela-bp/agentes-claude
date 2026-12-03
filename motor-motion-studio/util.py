"""Shared helpers: paths, ffmpeg, wav io, loudness."""
import json, os, re, shutil, subprocess, sys, wave
import numpy as np

ENGINE_DIR = os.path.dirname(os.path.abspath(getattr(sys, "_MEIPASS", "") and sys.executable or __file__))
if getattr(sys, "_MEIPASS", None):  # PyInstaller bundle: data files live in _MEIPASS
    DATA_DIR = sys._MEIPASS
else:
    DATA_DIR = os.path.dirname(os.path.abspath(__file__))
FONTS_DIR = os.path.join(DATA_DIR, "fonts")
SFX_DIRS = [os.path.join(DATA_DIR, "sfx"), os.path.join(os.path.expanduser("~"), "MotionViral", "sfx")]
HOME_DIR = os.path.join(os.path.expanduser("~"), "MotionViral")
_OLD_HOME = os.path.join(os.path.expanduser("~"), "Unscrollable")  # before the rename: keep the brand profile
if os.path.isdir(_OLD_HOME) and not os.path.exists(HOME_DIR):
    try:
        shutil.copytree(_OLD_HOME, HOME_DIR)
    except Exception:
        pass
CONFIG_PATH = os.path.join(HOME_DIR, "config.json")
SR = 48000
VERSION = "0.2.0"


def log(*a):
    print("[motion-viral]", *a, file=sys.stderr, flush=True)


def default_out_dir(project="reel"):
    home = os.path.expanduser("~")
    base = os.path.join(home, "Movies" if sys.platform == "darwin" else "Videos")
    if not os.path.isdir(base):
        base = os.path.expanduser("~")
    d = os.path.join(base, "Motion Viral", safe_name(project))
    os.makedirs(d, exist_ok=True)
    return d


def safe_name(s):
    s = re.sub(r"[^A-Za-z0-9._-]+", "-", str(s)).strip("-")
    return s or "reel"


def load_config():
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_config(cfg):
    os.makedirs(HOME_DIR, exist_ok=True)
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)


def find_tool(name):
    """bundled bin/<name>(.exe) first, then PATH, then the ffmpeg that ships with the imageio-ffmpeg package"""
    exe = name + (".exe" if os.name == "nt" else "")
    for d in (os.path.join(DATA_DIR, "bin"), os.path.join(ENGINE_DIR, "bin")):
        p = os.path.join(d, exe)
        if os.path.isfile(p):
            return p
    p = shutil.which(name)
    if p:
        return p
    if name == "ffmpeg":
        try:
            import imageio_ffmpeg
            return imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:
            return None
    return None


def ffmpeg():
    p = find_tool("ffmpeg")
    if not p:
        raise RuntimeError("ffmpeg not found. Reinstall Agente de Motion Viral or ask support.")
    return p


def ffprobe():
    return find_tool("ffprobe")  # optional: without it we read the same facts from ffmpeg


def run(cmd, check=True):
    kw = {}
    if os.name == "nt":
        kw["creationflags"] = 0x08000000  # CREATE_NO_WINDOW
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", **kw)
    if check and r.returncode:
        raise RuntimeError(f"{os.path.basename(cmd[0])} failed: {r.stderr[-1200:]}")
    return r


_enc_cache = None
def h264_encoder():
    """libx264 when present; otherwise the OS encoder (Media Foundation / VideoToolbox)."""
    global _enc_cache
    if _enc_cache:
        return _enc_cache
    out = run([ffmpeg(), "-hide_banner", "-encoders"], check=False).stdout
    for e in ("libx264", "h264_mf", "h264_videotoolbox"):
        if re.search(rf"\s{e}\s", out):
            _enc_cache = e
            return e
    raise RuntimeError("No H.264 encoder found in ffmpeg.")


def video_args(bitrate="7M"):
    enc = h264_encoder()
    a = ["-c:v", enc]
    if enc == "libx264":
        a += ["-preset", "medium", "-profile:v", "high", "-level:v", "4.0",
              "-b:v", bitrate, "-maxrate", "8M", "-bufsize", "16M"]
    elif enc == "h264_mf":
        a += ["-b:v", bitrate, "-profile:v", "high", "-rate_control", "cbr"]
    else:
        a += ["-b:v", bitrate, "-profile:v", "high"]
    a += ["-pix_fmt", "yuv420p", "-g", "60",
          "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709"]
    return a


AUDIO_ARGS = ["-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2"]


def load_audio(path, sr=SR, mono=True):
    r = subprocess.run([ffmpeg(), "-v", "error", "-i", path, "-ac", "1" if mono else "2", "-ar", str(sr),
                        "-f", "f32le", "-"], capture_output=True)
    if r.returncode:
        raise RuntimeError(f"Could not read audio {path}: {r.stderr.decode(errors='replace')[-400:]}")
    a = np.frombuffer(r.stdout, np.float32).copy()
    return a if mono else a.reshape(-1, 2)


def write_wav(path, x, sr=SR):
    x = np.clip(np.asarray(x, np.float32), -1, 1)
    if x.ndim == 1:
        x = x[:, None]
    with wave.open(path, "wb") as w:
        w.setnchannels(x.shape[1]); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes((x * 32767).astype("<i2").tobytes())


def loudness(path):
    st = run([ffmpeg(), "-hide_banner", "-i", path, "-af", "ebur128=peak=true", "-f", "null", "-"]).stderr
    s = st[st.rfind("Summary"):]
    i = float(re.search(r"I:\s+(-?[\d.]+) LUFS", s).group(1))
    tp = float(re.search(r"Peak:\s+(-?[\d.]+) dBFS", s).group(1))
    return i, tp


def loudnorm_2pass(src, dst, target=-16.0, tp=-1.5, extra_after=""):
    st = run([ffmpeg(), "-hide_banner", "-y", "-i", src, "-af",
              f"loudnorm=I={target}:TP={tp}:LRA=11:print_format=json", "-f", "null", "-"]).stderr
    m = json.loads(re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", st, re.S).group(0))
    ln = (f"loudnorm=I={target}:TP={tp}:LRA=11:measured_I={m['input_i']}:measured_TP={m['input_tp']}:"
          f"measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true")
    af = ln + ("," + extra_after if extra_after else "")
    run([ffmpeg(), "-v", "error", "-y", "-i", src, "-af", af, "-ar", str(SR), "-c:a", "pcm_s16le", dst])


def media_duration(path):
    fp = ffprobe()
    if fp:
        r = run([fp, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path])
        return float(r.stdout.strip())
    err = run([ffmpeg(), "-hide_banner", "-i", path], check=False).stderr
    m = re.search(r"Duration:\s*(\d+):(\d+):([\d.]+)", err)
    if not m:
        raise RuntimeError(f"Could not read the length of {os.path.basename(path)}")
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))


def probe_video(path):
    fp = ffprobe()
    if fp:
        r = run([fp, "-v", "error", "-show_entries",
                 "stream=codec_type,codec_name,profile,level,width,height,pix_fmt,r_frame_rate,color_primaries,sample_rate,channels"
                 ":format=duration,size", "-of", "json", path])
        return json.loads(r.stdout)
    # no ffprobe (e.g. Mac with the packaged ffmpeg): parse "ffmpeg -i"
    err = run([ffmpeg(), "-hide_banner", "-i", path], check=False).stderr
    streams = []
    for line in err.splitlines():
        mv = re.search(r"Stream #.*Video:\s*(\w+)(?:\s*\(([^)]*)\))?[^,]*,\s*(\w+)(?:\([^)]*\))?[^,]*,\s*(\d+)x(\d+)", line)
        if mv:
            streams.append({"codec_type": "video", "codec_name": mv.group(1), "profile": (mv.group(2) or "").split(" ")[0],
                            "level": "", "pix_fmt": mv.group(3), "width": int(mv.group(4)), "height": int(mv.group(5))})
            continue
        ma = re.search(r"Stream #.*Audio:\s*(\w+)", line)
        if ma:
            streams.append({"codec_type": "audio", "codec_name": ma.group(1)})
    return {"streams": streams, "format": {"size": str(os.path.getsize(path))}}


def hex_rgb(h, default=(255, 255, 255)):
    try:
        h = h.lstrip("#")
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    except Exception:
        return default

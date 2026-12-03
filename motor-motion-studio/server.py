"""Agente de Motion Viral engine: a local MCP server (stdio, JSON-RPC 2.0). No network except ElevenLabs when the user saves a key."""
import base64, io, json, os, sys, threading

# stdout belongs to the protocol. Anything a library prints goes to stderr.
_proto = os.fdopen(os.dup(sys.stdout.fileno()), "w", encoding="utf-8", newline="\n")
os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
sys.stdout = sys.stderr

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import jobs, util  # noqa: E402
from util import log, VERSION, default_out_dir, load_config, save_config  # noqa: E402

PROTOCOL = "2025-06-18"
_write_lock = threading.Lock()

INSTRUCTIONS = ("Agente de Motion Viral: two agents that make vertical Reels on this computer. "
                "Agente Gancho writes hooks and the Time | Voice | Screen script; Agente Motion turns it into the video. "
                "Whenever the user wants a Reel, a script, hooks or a video, FIRST call studio_guide (agent='hook', then "
                "agent='motion') and follow those playbooks exactly. Flow: brand_profile -> hooks + script approved -> "
                "prepare_voice or make_voice -> transcribe -> timeline_guide -> render_stills -> render_video -> job_status. "
                "Speak to the user in plain, friendly words; never show paths, JSON, tool names or errors.")


def send(obj):
    with _write_lock:
        _proto.write(json.dumps(obj, ensure_ascii=False) + "\n"); _proto.flush()


def text_content(obj):
    return {"type": "text", "text": obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False, indent=1)}


def image_content(path, max_w=1200):
    from PIL import Image
    im = Image.open(path).convert("RGB")
    if im.width > max_w:
        im = im.resize((max_w, round(im.height * max_w / im.width)), Image.LANCZOS)
    b = io.BytesIO(); im.save(b, "JPEG", quality=82)
    return {"type": "image", "data": base64.b64encode(b.getvalue()).decode(), "mimeType": "image/jpeg"}


def project_dir(args):
    d = args.get("out_dir") or default_out_dir(args.get("project", "reel"))
    os.makedirs(d, exist_ok=True)
    return d


def timeline_arg(args, out_dir):
    tl = args.get("timeline")
    if isinstance(tl, str) and tl.strip().startswith("{"):
        tl = json.loads(tl)
    if isinstance(tl, dict):
        p = os.path.join(out_dir, "timeline.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump(tl, f, ensure_ascii=False, indent=1)
        return p
    if isinstance(tl, str) and os.path.isfile(tl):
        return tl
    raise ValueError("timeline must be a JSON object or the path of a timeline.json file")


def job_reply(job, wait_s):
    jobs.wait(job, wait_s)
    d = job.as_dict()
    content = [text_content(d)]
    if job.state == "done" and isinstance(job.result, dict):
        sheet = job.result.get("contact_sheet")
        if sheet and os.path.isfile(sheet):
            content.append(image_content(sheet))
    if job.state == "running":
        content.append(text_content(f"Still working. Call job_status with job_id {job.id} in about 20 seconds."))
    return content, job.state == "error"


# ---------------- tools ----------------
def t_check_setup(a):
    out = {"engine_version": VERSION}
    try:
        out["ffmpeg"] = util.ffmpeg(); out["video_encoder"] = util.h264_encoder()
    except Exception as e:
        out["ffmpeg_error"] = str(e)
    out["fonts"] = sorted(f for f in os.listdir(util.FONTS_DIR)) if os.path.isdir(util.FONTS_DIR) else "missing"
    try:
        import faster_whisper  # noqa
        out["transcription"] = "ready"
    except Exception:
        out["transcription"] = "missing"
    import voice
    m, v = voice.kokoro_paths()
    out["free_narrator_voice"] = "ready" if os.path.isfile(m) and os.path.isfile(v) else "not installed"
    cfg = load_config()
    out["elevenlabs"] = "key saved" if cfg.get("elevenlabs_api_key") or os.environ.get("ELEVENLABS_API_KEY") else "not connected (optional)"
    import audio
    lib = audio._library()
    out["sound_library"] = {k: len(v) for k, v in lib.items()} or "none (effects are generated, with variation)"
    out["videos_folder"] = os.path.dirname(default_out_dir("check"))
    return [text_content(out)], False


PLAYBOOK_DIR = os.path.join(util.DATA_DIR, "playbooks")


def t_studio_guide(a):
    which = (a.get("agent") or "hook").lower()
    name = "agent-motion.md" if which.startswith("m") else "agent-hook.md"
    with open(os.path.join(PLAYBOOK_DIR, name), encoding="utf-8") as f:
        txt = f.read()
    if txt.startswith("---"):
        txt = txt.split("---", 2)[2]
    return [text_content(txt.strip())], False


def t_timeline_guide(a):
    from guide import GUIDE
    return [text_content(GUIDE)], False


def t_prepare_voice(a):
    import voice
    d = project_dir(a)
    job = jobs.start("voice", voice.prepare_voice, paths=a["paths"], out_dir=d, speed=a.get("speed", 1.0),
                     trim_silence=a.get("trim_silence", True), denoise=a.get("denoise", True))
    return job_reply(job, 25)


def t_make_voice(a):
    import voice
    d = project_dir(a)
    job = jobs.start("tts", voice.make_voice, text_blocks=a["text"], out_dir=d, provider=a.get("provider", "kokoro"),
                     voice=a.get("voice"), speed=a.get("speed", 1.0), language=a.get("language", "en"))
    return job_reply(job, 25)


def t_transcribe(a):
    import words
    d = project_dir(a)
    job = jobs.start("transcribe", words.transcribe, audio_path=a["audio_path"], out_dir=d,
                     language=a.get("language"), model=a.get("model"), script=a.get("script"))
    return job_reply(job, 20)


def t_render_stills(a):
    import render
    d = project_dir(a)
    job = jobs.start("stills", render.render_stills, timeline=timeline_arg(a, d), out_dir=d, times=a.get("times"))
    return job_reply(job, 40)


def t_render_video(a):
    import render
    d = project_dir(a)
    job = jobs.start("render", render.render_video, timeline=timeline_arg(a, d), out_dir=d, name=a.get("name", "reel"))
    return job_reply(job, 5)


def t_job_status(a):
    job = jobs.get(a["job_id"])
    if not job:
        return [text_content("Unknown job_id (the engine may have restarted). Start the step again.")], True
    return job_reply(job, float(a.get("wait_s", 15)))


def t_make_small_copy(a):
    import render
    job = jobs.start("copy", render.make_small_copy, video_path=a["video_path"], max_mb=a.get("max_mb", 15.0),
                     width=a.get("width", 720))
    return job_reply(job, 60)


def t_save_settings(a):
    cfg = load_config()
    for k in ("elevenlabs_api_key", "elevenlabs_voice_id", "whisper_model", "kokoro_dir"):
        if k in a:
            cfg[k] = a[k]
    save_config(cfg)
    shown = {k: ("saved" if "key" in k else v) for k, v in cfg.items()}
    return [text_content({"settings": shown, "file": util.CONFIG_PATH})], False


def t_open_folder(a):
    p = a.get("path") or os.path.dirname(default_out_dir("reel"))
    if os.path.isfile(p):
        p = os.path.dirname(p)
    if os.name == "nt":
        os.startfile(p)  # noqa
    else:
        import subprocess
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", p])
    return [text_content(f"Opened {p}")], False


BRAND_PATH = os.path.join(util.HOME_DIR, "brand.json")
MEDIA_EXT = (".jpg", ".jpeg", ".png", ".webp", ".heic", ".mp3", ".wav", ".m4a", ".ogg", ".opus", ".aac", ".mp4", ".mov")


def t_list_files(a):
    d = project_dir(a)
    files = []
    for f in sorted(os.listdir(d)):
        p = os.path.join(d, f)
        made_by_engine = f.startswith(("_", "voice_", "tts_", "mix.", "style_frames")) or f.endswith(("_sheet.png", "_tmp.mp4"))
        if os.path.isfile(p) and f.lower().endswith(MEDIA_EXT) and not made_by_engine:
            files.append({"name": f, "path": p, "kb": round(os.path.getsize(p) / 1024)})
    return [text_content({"folder": d, "files": files,
                          "tip": "Ask the user to drop photos, screenshots and voice notes into this folder (open_folder opens it)."})], False


def t_brand_profile(a):
    try:
        with open(BRAND_PATH, encoding="utf-8") as f:
            return [text_content(json.load(f))], False
    except FileNotFoundError:
        return [text_content("No brand profile yet. Ask the onboarding questions, then call save_brand_profile.")], False


def t_save_brand_profile(a):
    cur = {}
    try:
        with open(BRAND_PATH, encoding="utf-8") as f:
            cur = json.load(f)
    except FileNotFoundError:
        pass
    cur.update({k: v for k, v in a.items() if v not in (None, "")})
    os.makedirs(util.HOME_DIR, exist_ok=True)
    with open(BRAND_PATH, "w", encoding="utf-8") as f:
        json.dump(cur, f, ensure_ascii=False, indent=1)
    return [text_content({"saved": BRAND_PATH, "profile": cur})], False


def t_elevenlabs_voices(a):
    import urllib.request, urllib.parse
    key = os.environ.get("ELEVENLABS_API_KEY") or load_config().get("elevenlabs_api_key")
    if not key:
        return [text_content("No ElevenLabs key saved yet. Ask the user to paste it, then call save_settings.")], True
    q = urllib.parse.urlencode({"search": a.get("search", ""), "page_size": 30})
    req = urllib.request.Request(f"https://api.elevenlabs.io/v2/voices?{q}", headers={"xi-api-key": key})
    with urllib.request.urlopen(req, timeout=60) as r:
        data = json.loads(r.read())
    out = [{"voice_id": x.get("voice_id"), "name": x.get("name"), "labels": x.get("labels", {})} for x in data.get("voices", [])]
    return [text_content({"voices": out, "tip": "Pick one and save it with save_settings(elevenlabs_voice_id=...)."})], False


BROWSERS = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe", r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
]


def _capture(job, url, out_dir, height=7000, device="phone"):
    import subprocess, tempfile, shutil as _sh
    exe = next((b for b in BROWSERS if os.path.isfile(b)), None) or _sh.which("google-chrome") or _sh.which("chromium")
    if not exe:
        raise RuntimeError("No Chrome or Edge found to capture the page. Ask the user for screenshots instead.")
    width = 430 if device == "phone" else 1280
    scale = 2.5 if device == "phone" else 1.0
    name = util.safe_name(url.split("//")[-1])[:40] + ("-phone" if device == "phone" else "-desktop") + ".png"
    out = os.path.join(out_dir, name)
    prof = tempfile.mkdtemp(prefix="motionviral-shot-")
    job.update(0.2, "Opening your page")
    args = [exe, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run", f"--user-data-dir={prof}",
            f"--force-device-scale-factor={scale}", f"--window-size={width},{int(height)}", "--virtual-time-budget=12000",
            f"--screenshot={out}", url]
    if device == "phone":
        args.insert(-1, "--user-agent=Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 "
                        "(KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1")
    kw = {"creationflags": 0x08000000} if os.name == "nt" else {}
    subprocess.run(args, timeout=120, capture_output=True, **kw)
    _sh.rmtree(prof, ignore_errors=True)
    if not os.path.isfile(out):
        raise RuntimeError("The page did not load. Check the address or ask the user for screenshots.")
    from PIL import Image, ImageDraw
    im = Image.open(out); W, H = im.size
    prev = im.convert("RGB").resize((360, max(1, round(H * 360 / W))))
    d = ImageDraw.Draw(prev); k = 360 / W
    for y in range(0, H, 1000):  # ruler so Claude can pick scroll positions and marks in page pixels
        d.line([(0, y * k), (360, y * k)], fill=(255, 0, 80), width=1); d.text((4, y * k + 2), f"y={y}", fill=(255, 0, 80))
    pv = os.path.join(out_dir, "_preview_" + name.replace(".png", ".jpg")); prev.save(pv, quality=70)
    return {"page_path": out, "width_px": W, "height_px": H, "contact_sheet": pv,
            "note": "Use page_path as the src of a 'screen' layer. Scroll and mark positions are in these page pixels (see the ruler)."}


def t_capture_page(a):
    d = project_dir(a)
    job = jobs.start("capture", _capture, url=a["url"], out_dir=d, height=a.get("height", 7000), device=a.get("device", "phone"))
    return job_reply(job, 60)


def _html_arg(a, d):
    h = a.get("html")
    if isinstance(h, str) and h.lstrip().startswith("<"):
        p = os.path.join(d, util.safe_name(a.get("name", "reel")) + ".html")
        with open(p, "w", encoding="utf-8") as f:
            f.write(h)
        return p
    if not h or not os.path.isfile(h):
        raise FileNotFoundError("html must be the page source or the path of an .html file in the project folder")
    return h


def t_html_guide(a):
    import motion_html_guide
    return [text_content(motion_html_guide.GUIDE)], False


def t_render_html_stills(a):
    import htmlvideo
    d = project_dir(a)
    job = jobs.start("html_stills", htmlvideo.html_stills, html_path=_html_arg(a, d), out_dir=d, times=a.get("times"),
                     words=a.get("words"))
    return job_reply(job, 60)


def t_render_html_strips(a):
    import htmlvideo
    d = project_dir(a)
    job = jobs.start("html_strips", htmlvideo.html_strips, html_path=_html_arg(a, d), out_dir=d, times=a.get("times"),
                     words=a.get("words"))
    return job_reply(job, 90)


def t_render_html_video(a):
    import htmlvideo
    d = project_dir(a)
    job = jobs.start("html_render", htmlvideo.html_video, html_path=_html_arg(a, d), out_dir=d, name=a.get("name", "reel"),
                     voice=a.get("voice"), words=a.get("words"), music=a.get("music"), sfx=a.get("sfx", "auto"))
    return job_reply(job, 5)


S = lambda **p: {"type": "object", "properties": p}
STR = {"type": "string"}; NUM = {"type": "number"}; BOOL = {"type": "boolean"}
PROJECT = {"type": "string", "description": "short project name; files go to Videos/Motion Viral/<project>"}

TOOLS = [
    ("studio_guide", "Load the playbook of Agente Gancho (agent='hook': hooks, script, brand onboarding) or Agente Motion (agent='motion': making the video). Call before any Reel work.",
     S(agent={"type": "string", "enum": ["hook", "motion"]}), t_studio_guide, []),
    ("capture_page", "Take a full-length screenshot of a website (as a phone or desktop) to show it scrolling inside a phone in the Reel. Real pages only.",
     S(url=STR, device={"type": "string", "enum": ["phone", "desktop"]}, height={"type": "integer"}, project=PROJECT), t_capture_page, ["url"]),
    ("elevenlabs_voices", "List voices in the user's ElevenLabs account (needs their saved key).", S(search=STR), t_elevenlabs_voices, []),
    ("check_setup", "Check that the video engine is ready (ffmpeg, fonts, speech model, voices, sound library). Run this first.",
     S(), t_check_setup, []),
    ("timeline_guide", "Read the timeline format and motion rules before writing a timeline.", S(), t_timeline_guide, []),
    ("prepare_voice", "Clean the user's own voice recordings: join in order, shorten dead air, speed up (pitch kept), -16 LUFS.",
     S(paths={"type": "array", "items": STR, "description": "audio files in speaking order"},
       speed={"type": "number", "description": "1.0 to 1.5; 1.2-1.25 is the usual Reel pace"},
       trim_silence=BOOL, denoise=BOOL, project=PROJECT), t_prepare_voice, ["paths"]),
    ("make_voice", "Make a narrator voice from the approved script lines: 'kokoro' (free, local; English, Portuguese, Spanish, French, Italian) or 'elevenlabs' (user's key). Never imitates a real person.",
     S(text={"description": "script lines (array) or text with one block per line"},
       provider={"type": "string", "enum": ["kokoro", "elevenlabs"]}, voice=STR, speed=NUM,
       language={"type": "string", "description": "en (default), pt, es, fr, it"}, project=PROJECT),
     t_make_voice, ["text"]),
    ("transcribe", "Word-by-word timings of the final voice (after speed-up). Returns indexed words to pin on-screen text.",
     S(audio_path=STR, language={"type": "string", "description": "e.g. en, pt"}, script={"type": "string", "description": "approved script, helps spelling"},
       model=STR, project=PROJECT), t_transcribe, ["audio_path"]),
    ("render_stills", "Render a contact sheet of still frames from a timeline to review layout before the full render.",
     S(timeline={"description": "timeline JSON object or path"}, times={"type": "array", "items": NUM}, project=PROJECT),
     t_render_stills, ["timeline"]),
    ("render_video", "Render the full MP4 (1080x1920, phone-ready) from a timeline. Returns a job_id.",
     S(timeline={"description": "timeline JSON object or path"}, name=STR, project=PROJECT), t_render_video, ["timeline"]),
    ("html_guide", "Read the Motion Studio guide (HTML/CSS scenes with full creative freedom) before writing a Reel as an HTML page.",
     S(), t_html_guide, []),
    ("render_html_stills", "Render still frames of a Reel written as one HTML page (1080x1920, CSS/JS animations on a virtual clock). Look at them before the full render.",
     S(html={"type": "string", "description": "the page source, or the path of an .html file in the project folder"},
       times={"type": "array", "items": NUM}, words={"type": "string", "description": "words.json from transcribe (exposed to the page as window.WORDS)"},
       name=STR, project=PROJECT), t_render_html_stills, ["html"]),
    ("render_html_strips", "Check transitions before the full render: every frame from 0.3 s before to 0.3 s after each cut, one row per cut. Shows overlaps, pops and hard cuts that stills miss.",
     S(html={"type": "string", "description": "the page source, or the path of an .html file in the project folder"},
       times={"type": "array", "items": NUM, "description": "cut times in seconds (default: window.CUTS of the page)"},
       words={"type": "string", "description": "words.json (optional)"}, name=STR, project=PROJECT), t_render_html_strips, ["html"]),
    ("render_html_video", "Render the full MP4 from a Reel HTML page: frame-exact, with music, sound effects (window.SFX) and the voice. Returns a job_id.",
     S(html={"type": "string", "description": "the page source, or the path of an .html file"}, name=STR,
       voice={"type": "string", "description": "voice_final.wav (optional)"}, words={"type": "string", "description": "words.json (optional)"},
       music={"type": "string", "description": "auto | none | path of a licensed file"}, sfx={"type": "string", "enum": ["auto", "none"]},
       project=PROJECT), t_render_html_video, ["html"]),
    ("job_status", "Progress or result of a job. When a render is done it returns the file path, checks and a contact sheet.",
     S(job_id=STR, wait_s=NUM), t_job_status, ["job_id"]),
    ("make_small_copy", "Make a smaller copy (default under 15 MB, 720p) for WhatsApp or phone preview.",
     S(video_path=STR, max_mb=NUM, width={"type": "integer"}), t_make_small_copy, ["video_path"]),
    ("save_settings", "Save optional settings: ElevenLabs key and voice id, speech model.",
     S(elevenlabs_api_key=STR, elevenlabs_voice_id=STR, whisper_model=STR, kokoro_dir=STR), t_save_settings, []),
    ("open_folder", "Open the videos folder (or the folder of a file) on the computer.", S(path=STR), t_open_folder, []),
    ("list_files", "List the photos, screenshots and audio the user put in a project folder (creates the folder).",
     S(project=PROJECT), t_list_files, []),
    ("brand_profile", "Read the saved brand profile (voice, audience, offer, CTA, colors, logo, banned words).", S(), t_brand_profile, []),
    ("save_brand_profile", "Save or update the brand profile after the onboarding questions.",
     S(name=STR, handle=STR, niche=STR, audience=STR, offer=STR, voice_notes=STR, cta=STR, banned_words=STR,
       language=STR, accent=STR, background=STR, text_color=STR, logo_path=STR, voice_speed=NUM),
     t_save_brand_profile, []),
]
_BY_NAME = {t[0]: t for t in TOOLS}


def tool_list():
    out = []
    for name, desc, schema, _, req in TOOLS:
        s = dict(schema)
        if req:
            s["required"] = req
        out.append({"name": name, "description": desc, "inputSchema": s})
    return out


def handle(msg):
    mid = msg.get("id"); method = msg.get("method"); params = msg.get("params") or {}
    if method == "initialize":
        return {"protocolVersion": params.get("protocolVersion", PROTOCOL),
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "motion-viral-engine", "version": VERSION},
                "instructions": INSTRUCTIONS}
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": tool_list()}
    if method == "tools/call":
        name = params.get("name"); args = params.get("arguments") or {}
        t = _BY_NAME.get(name)
        if not t:
            raise KeyError(f"unknown tool {name}")
        try:
            content, is_err = t[3](args)
        except Exception as e:
            log("tool error", name, repr(e))
            content, is_err = [text_content(f"{type(e).__name__}: {e}")], True
        return {"content": content, "isError": is_err}
    if mid is None:
        return None  # notification
    raise NotImplementedError(method)


def main():
    log(f"engine {VERSION} ready")
    for raw in sys.stdin.buffer:
        line = raw.decode("utf-8", errors="replace").strip().lstrip("﻿")
        if not line:
            continue
        try:
            msg = json.loads(line)
        except Exception:
            send({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}); continue
        mid = msg.get("id")
        try:
            res = handle(msg)
            if mid is not None and res is not None:
                send({"jsonrpc": "2.0", "id": mid, "result": res})
        except NotImplementedError as e:
            if mid is not None:
                send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"method not found: {e}"}})
        except Exception as e:
            if mid is not None:
                send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32603, "message": str(e)}})


if __name__ == "__main__":
    main()

"""HTML -> MP4, frame-exact. Claude writes a self-contained HTML page (1080x1920) with CSS animations, Web Animations
or rAF-driven JS; a headless Chromium renders it on a virtual clock, one frame at a time, piped into ffmpeg.

Time control (all deterministic, nothing depends on real time):
- CSS animations/transitions and element.animate(): every Animation is paused and set to currentTime = t.
- requestAnimationFrame, performance.now(), Date.now(), setTimeout/setInterval: run on the virtual clock.
- window.seek(t) (optional): called every frame with t in seconds, for anything you drive by hand.
- <video> elements: seeked to t - data-start.
Page contract (optional globals): window.DURATION (s), window.FPS, window.SFX = [[t, "pop"|"whoosh"|...], ...],
window.MUSIC = "auto"|"none"|"file.mp3". Uses Playwright (Apache-2.0) with the bundled Chromium, Chrome or Edge.
"""
import base64, json, os, subprocess, time
from util import ffmpeg, video_args, log, DATA_DIR, FONTS_DIR

W, H = 1080, 1920   # default: vertical Reel. A page can set window.WIDTH / window.HEIGHT (e.g. 1920x1080, 1080x1350)


def page_size(html_path):
    """WIDTH/HEIGHT declared in the page source (read before the browser opens, so layout is right from frame 0)"""
    import re
    try:
        src = open(html_path, encoding="utf-8", errors="ignore").read()
    except Exception:
        return W, H
    w = re.search(r"window\.WIDTH\s*=\s*(\d+)", src); h = re.search(r"window\.HEIGHT\s*=\s*(\d+)", src)
    w = int(w.group(1)) if w else W; h = int(h.group(1)) if h else H
    w, h = max(240, min(3840, w)), max(240, min(3840, h))
    return w - w % 2, h - h % 2

CLOCK_JS = r"""
(() => {
  let now = 0; const start = Date.now();
  const rafQ = new Map(); let rafId = 0;
  const timers = new Map(); let timerId = 0;
  window.requestAnimationFrame = cb => { rafQ.set(++rafId, cb); return rafId; };
  window.cancelAnimationFrame = id => rafQ.delete(id);
  performance.now = () => now;
  const RealDate = Date;
  window.Date = class extends RealDate {
    constructor(...a) { if (a.length) super(...a); else super(start + now); }
    static now() { return start + now; }
  };
  window.setTimeout = (cb, ms = 0, ...args) => { timers.set(++timerId, {at: now + ms, cb, args}); return timerId; };
  window.clearTimeout = id => timers.delete(id);
  window.setInterval = (cb, ms = 0, ...args) => { const id = ++timerId;
    const tick = () => { cb(...args); timers.set(id, {at: now + Math.max(ms, 1), cb: tick, args: []}); };
    timers.set(id, {at: now + Math.max(ms, 1), cb: tick, args: []}); return id; };
  window.clearInterval = id => timers.delete(id);
  window.__frame = async (t) => {
    now = t * 1000;
    for (const [id, tm] of [...timers]) if (tm.at <= now) { timers.delete(id); try { tm.cb(...tm.args); } catch (e) { console.error(e); } }
    const q = [...rafQ.values()]; rafQ.clear();
    for (const cb of q) { try { cb(now); } catch (e) { console.error(e); } }
    if (window.MV) window.MV.__tick(t);
    if (typeof window.seek === "function") { try { await window.seek(t); } catch (e) { console.error(e); } }
    for (const a of document.getAnimations()) { try { a.pause(); a.currentTime = now; } catch (e) {} }
    const vids = [...document.querySelectorAll("video")];
    await Promise.all(vids.map(v => new Promise(res => {
      v.pause(); v.muted = true;
      const target = Math.max(0, t - parseFloat(v.dataset.start || "0")) % (v.duration || 1e9);
      if (Math.abs(v.currentTime - target) < 0.001) return res();
      v.addEventListener("seeked", res, {once: true});
      window.__realSetTimeout(res, 800);   // never hang on a bad file
      v.currentTime = target;
    })));
  };
})();
"""


def _launch(pw):
    errs = []
    for kw in ({}, {"channel": "chrome"}, {"channel": "msedge"}):
        try:
            return pw.chromium.launch(args=["--disable-gpu-vsync", "--force-color-profile=srgb",
                                            "--hide-scrollbars", "--mute-audio"], **kw)
        except Exception as e:
            errs.append(str(e).splitlines()[0])
    raise RuntimeError("No browser for the HTML renderer (" + " | ".join(errs) + ")")


def page_info(html_path, words=None):
    """reads DURATION/FPS/SFX/MUSIC from the page without rendering"""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        b = _launch(pw); p = _open(b, html_path, words)
        info = p.evaluate("({d: window.DURATION, f: window.FPS, sfx: window.SFX || [], music: window.MUSIC, sheet: window.SHEET, loop: !!window.LOOP, blur: window.MOTION_BLUR || 1, cuts: window.CUTS || []})")
        b.close()
    return info


def _open(browser, html_path, words=None):
    w, h = page_size(html_path)
    ctx = browser.new_context(viewport={"width": w, "height": h}, device_scale_factor=1)
    page = ctx.new_page()
    page.add_init_script("window.__realSetTimeout = window.setTimeout.bind(window);")
    wj = _words_js(words)
    if wj:
        page.add_init_script(wj)
    page.add_init_script(CLOCK_JS)
    page.add_init_script(path=os.path.join(DATA_DIR, "mv.js"))
    msgs = []
    page.on("console", lambda m: msgs.append(f"{m.type}: {m.text}") if m.type in ("error", "warning") else None)
    page.on("pageerror", lambda e: msgs.append(f"pageerror: {e}"))
    page._unscr_msgs = msgs
    page.goto("file:///" + os.path.abspath(html_path).replace("\\", "/"), wait_until="load")
    page.add_style_tag(content=_font_css())
    names = page.evaluate("[...new Set([...document.querySelectorAll('[data-icon]')].map(e => e.dataset.icon))]")
    if names:
        icons = {n: _lucide().get(n) for n in names}
        missing = [n for n, v in icons.items() if v is None]
        if missing:
            msgs.append("warning: unknown icons (use lucide.dev names): " + ", ".join(missing))
        page.evaluate("""icons => document.querySelectorAll('[data-icon]').forEach(e => {
            const body = icons[e.dataset.icon]; if (!body) return;
            const sw = e.dataset.stroke || 2.25;
            e.innerHTML = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="100%" height="100%" fill="none"
              stroke="currentColor" stroke-width="${sw}" stroke-linecap="round" stroke-linejoin="round">${body}</svg>`; })""", icons)
    page.evaluate("document.fonts ? Promise.all([...document.fonts].map(f => f.load().catch(() => null))).then(() => document.fonts.ready).then(() => true) : true")
    return page


_LUCIDE = None


def _lucide():
    global _LUCIDE
    if _LUCIDE is None:
        p = os.path.join(DATA_DIR, "icons-svg", "lucide.json")
        _LUCIDE = json.load(open(p, encoding="utf-8")) if os.path.isfile(p) else {}
    return _LUCIDE


def _font_css():
    """the engine's bundled fonts (SIL OFL), usable by family name in any page"""
    css = []
    for f, fam, w, ital in FONT_FAMILIES:
        p = os.path.join(FONTS_DIR, f)
        if os.path.isfile(p):
            css.append(f"@font-face{{font-family:'{fam}';src:url('file:///{p.replace(os.sep, '/')}');"
                       f"font-weight:{w};font-style:{'italic' if ital else 'normal'};font-display:block}}")
    return "\n".join(css)


# file, CSS family, weight (or range for variable fonts), italic. All SIL OFL 1.1.
FONT_FAMILIES = [
    ("Montserrat-Black.ttf", "Montserrat", "900", False), ("Montserrat-ExtraBold.ttf", "Montserrat", "800", False),
    ("Anton-Regular.ttf", "Anton", "400", False), ("BebasNeue-Regular.ttf", "Bebas Neue", "400", False),
    ("ArchivoBlack-Regular.ttf", "Archivo Black", "400", False),
    ("Inter-VF.ttf", "Inter", "100 900", False), ("SpaceGrotesk-VF.ttf", "Space Grotesk", "300 700", False),
    ("InstrumentSerif-Regular.ttf", "Instrument Serif", "400", False), ("InstrumentSerif-Italic.ttf", "Instrument Serif", "400", True),
    ("DMSerifDisplay-Regular.ttf", "DM Serif Display", "400", False), ("DMSerifDisplay-Italic.ttf", "DM Serif Display", "400", True),
    ("Cinzel-VF.ttf", "Cinzel", "400 900", False),
    ("CormorantGaramond-VF.ttf", "Cormorant Garamond", "300 700", False),
    ("CormorantGaramond-VFItalic.ttf", "Cormorant Garamond", "300 700", True),
]


def _shot(page, cdp, fmt):
    r = cdp.send("Page.captureScreenshot", {"format": fmt, "quality": 95, "optimizeForSpeed": True,
                                            "captureBeyondViewport": False} if fmt == "jpeg" else {"format": "png"})
    return base64.b64decode(r["data"])


def _sheet(frames, labels, out_png, tw=None, th=None, per_row=None):
    """thumbnails in rows (per_row per row), each with its label on top; vertical pages 8 per row, wide pages 4"""
    from PIL import Image, ImageDraw
    fw, fh = frames[0].size if frames else (W, H)
    if not tw:
        tw, th = (360, round(360 * fh / fw)) if fh >= fw else (640, round(640 * fh / fw))
    per_row = per_row or (8 if fh >= fw else 4)
    rows = (len(frames) + per_row - 1) // per_row
    cols = min(per_row, len(frames))
    sheet = Image.new("RGB", (cols * (tw + 16) + 16, rows * (th + 60) + 4), (24, 24, 28))
    d = ImageDraw.Draw(sheet)
    for i, (f, lab) in enumerate(zip(frames, labels)):
        x, y = 16 + (i % per_row) * (tw + 16), (i // per_row) * (th + 60)
        sheet.paste(f.resize((tw, th)), (x, y + 44)); d.text((x, y + 14), lab, fill=(230, 230, 230))
    os.makedirs(os.path.dirname(os.path.abspath(out_png)), exist_ok=True)
    sheet.save(out_png)
    return out_png


def render_stills(html_path, times, out_png, words=None):
    """frames at the given seconds, in rows of 8, for review"""
    from PIL import Image
    import io
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        b = _launch(pw); page = _open(b, html_path, words); cdp = page.context.new_cdp_session(page)
        frames = []
        for t in times:
            page.evaluate(f"window.__frame({float(t)})")
            frames.append(Image.open(io.BytesIO(_shot(page, cdp, "png"))).convert("RGB"))
        msgs = page._unscr_msgs[:20]
        b.close()
    _sheet(frames, [f"{t:.2f}s" for t in times], out_png)
    return {"stills": out_png, "console": msgs}


def render_strips(html_path, cut_times, out_png, fps=30, around=0.3, words=None):
    """every frame from `around` s before to `around` s after each cut, one row per cut: shows HOW a transition
    moves (stills only show the before and the after). The frame at the cut has a yellow border."""
    from PIL import Image, ImageDraw
    import io
    from playwright.sync_api import sync_playwright
    k = int(round(around * fps))
    pw_, ph_ = page_size(html_path)
    tw, th = (120, round(120 * ph_ / pw_)) if ph_ >= pw_ else (240, round(240 * ph_ / pw_))
    rows = []
    with sync_playwright() as pw:
        b = _launch(pw); page = _open(b, html_path, words); cdp = page.context.new_cdp_session(page)
        for c in cut_times:
            fr = []
            for j in range(-k, k + 1):
                t = max(0.0, float(c) + j / fps)
                page.evaluate(f"window.__frame({t})")
                fr.append(Image.open(io.BytesIO(_shot(page, cdp, "jpeg"))).convert("RGB").resize((tw, th)))
            rows.append((c, fr))
        msgs = page._unscr_msgs[:20]
        b.close()
    n = 2 * k + 1
    sheet = Image.new("RGB", (n * (tw + 4) + 70, len(rows) * (th + 8) + 8), (24, 24, 28))
    d = ImageDraw.Draw(sheet)
    for r, (c, fr) in enumerate(rows):
        y = 8 + r * (th + 8)
        d.text((8, y + th // 2), f"{float(c):.2f}s", fill=(255, 220, 90))
        for j, f in enumerate(fr):
            x = 70 + j * (tw + 4)
            sheet.paste(f, (x, y))
            if j == k:
                d.rectangle([x - 2, y - 2, x + tw + 1, y + th + 1], outline=(255, 220, 90), width=2)
    os.makedirs(os.path.dirname(os.path.abspath(out_png)), exist_ok=True)
    sheet.save(out_png)
    return {"strips": out_png, "console": msgs}


def _pops(small, fps):
    """single-frame pops: a frame that differs a lot from both neighbours while the neighbours match each other"""
    import numpy as np
    out = []
    for i in range(1, len(small) - 1):
        a, b, c = small[i - 1], small[i], small[i + 1]
        d1, d2, d13 = np.abs(b - a).mean(), np.abs(c - b).mean(), np.abs(c - a).mean()
        if d1 > 12 and d2 > 12 and d13 < 0.35 * min(d1, d2):
            out.append(round(i / fps, 2))
    return out


def render_frames(html_path, out_mp4, duration, fps=30, job=None, audio_path=None, words=None, blur=1):
    """renders every frame into ffmpeg; returns (console messages, single-frame pop times).
    blur > 1: that many subframes per frame, averaged (real motion blur on fast moves; render time x blur)"""
    from PIL import Image
    import io
    import numpy as np
    from playwright.sync_api import sync_playwright
    blur = max(1, min(8, int(blur or 1)))
    n = int(round(duration * fps)) * blur
    rate = fps * blur
    cmd = [ffmpeg(), "-v", "error", "-y", "-f", "image2pipe", "-framerate", str(rate), "-c:v", "mjpeg", "-i", "-"]
    if audio_path:
        cmd += ["-i", audio_path, "-map", "0:v", "-map", "1:a", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2"]
    pre = f"tmix=frames={blur},fps={fps}," if blur > 1 else ""
    cmd += ["-vf", pre + "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,"
                  "setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv"]
    cmd += video_args("6M") + ["-r", str(fps), "-movflags", "+faststart", "-t", f"{duration:.3f}", out_mp4]
    kw = {"creationflags": 0x08000000} if os.name == "nt" else {}
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE, **kw)
    t0 = time.time()
    small = []
    with sync_playwright() as pw:
        b = _launch(pw); page = _open(b, html_path, words); cdp = page.context.new_cdp_session(page)
        try:
            for i in range(n):
                page.evaluate(f"window.__frame({i / rate})")
                jpg = _shot(page, cdp, "jpeg")
                proc.stdin.write(jpg)
                if i % blur == 0:   # tiny grayscale copy of each output frame, for the pop scan
                    im = Image.open(io.BytesIO(jpg)); im.draft("L", (135, 240))
                    small.append(np.asarray(im.convert("L").resize((68, 120)), dtype=np.float32))
                if job and i % (15 * blur) == 0:
                    job.update(progress=0.1 + 0.85 * i / n, message=f"Animating frame {i // blur} of {n // blur}")
        finally:
            msgs = page._unscr_msgs[:30]
            b.close()
            proc.stdin.close()
    err = proc.stderr.read().decode("utf-8", "replace"); rc = proc.wait()
    if rc != 0:
        raise RuntimeError("ffmpeg failed: " + err[-600:])
    log(f"html render {n} frames in {time.time() - t0:.1f}s")
    return msgs, _pops(small, fps)


# ---------------- job entry points (called by the MCP server) ----------------
def _words_js(words_path):
    if not words_path or not os.path.isfile(words_path):
        return None
    with open(words_path, encoding="utf-8") as f:
        w = json.load(f)
    w = w.get("words", w) if isinstance(w, dict) else w
    return "window.WORDS = " + json.dumps(w, ensure_ascii=False) + ";"


def html_stills(job, html_path, out_dir, times=None, words=None):
    _ensure_browser(job)
    info = page_info(html_path, words)
    dur = float(info.get("d") or 15)
    times = times or [round(dur * k / 7, 2) for k in range(1, 7)]
    out = os.path.join(out_dir, os.path.splitext(os.path.basename(html_path))[0] + "_stills.png")
    r = render_stills(html_path, times, out, words)
    r["duration_s"] = dur
    r["contact_sheet"] = r["stills"]   # job_reply attaches it as an image, so Claude sees the frames
    return r


def html_video(job, html_path, out_dir, name="reel", voice=None, words=None, music=None, sfx="auto"):
    import audio as A
    from render import contact_sheet
    from util import probe_video, safe_name
    t0 = time.time()
    base = os.path.dirname(os.path.abspath(html_path))
    rel = lambda p: p if (not p or p in ("auto", "none") or os.path.isabs(p)) else os.path.join(base, p)
    voice, words = rel(voice), rel(words)
    _ensure_browser(job)
    job.update(0.02, "Reading your scenes")
    info = page_info(html_path, words)
    fps = int(info.get("f") or 30)
    dur = float(info.get("d") or 0)
    if dur <= 0:
        raise RuntimeError("The page must set window.DURATION (seconds).")
    cues = [c for c in (info.get("sfx") or []) if 0 <= float(c[0]) < dur]
    events = [(float(c[0]), str(c[1])) for c in cues]
    keys = sorted(float(c[0]) for c in cues if len(c) > 2 and c[2])
    if not keys:  # no cue marked as key: the impacts are the big moments
        keys = sorted(t for t, k in events if k in ("impact", "glass"))[:8]
    job.update(0.05, "Mixing music and sound effects")
    mix, arep = A.build_mix(job, out_dir, dur, voice, rel(music or info.get("music") or "auto"), events,
                            "none" if sfx == "none" else "auto", key_times=keys,
                            loop=bool(info.get("loop")))
    final = os.path.join(out_dir, safe_name(name) + ".mp4")
    tmp = os.path.join(out_dir, safe_name(name) + "_tmp.mp4")
    msgs, pops = render_frames(html_path, tmp, dur, fps, job, mix, words, blur=info.get("blur") or 1)
    job.update(0.97, "Final quality check")
    pv = probe_video(tmp)
    v = next(s for s in pv["streams"] if s["codec_type"] == "video")
    if os.path.exists(final):
        os.remove(final)
    os.replace(tmp, final)
    # contact sheet: the page's own times (window.SHEET) or 0.6 s after evenly spread points (avoid landing on cuts)
    sheet_times = [float(x) for x in (info.get("sheet") or [])][:24] or \
        [round(min(dur - 0.05, dur * k / 16 + 0.6), 2) for k in range(16)]
    st = render_stills(html_path, sheet_times, os.path.join(out_dir, safe_name(name) + "_sheet.png"), words)
    size_mb = os.path.getsize(final) / 1e6
    return {"video_path": final, "size_mb": round(size_mb, 1), "duration_s": dur,
            "video": f"{v.get('codec_name')} {v.get('profile')} {v.get('width')}x{v.get('height')} {v.get('pix_fmt')}",
            "audio": arep, "contact_sheet": st["stills"], "page_console": msgs,
            "single_frame_pops_at_s": pops[:20],
            "checks": {"no_single_frame_pops": not pops, "fits_instagram": True, "fits_web_page_36mb": size_mb < 36, "fits_whatsapp_16mb": size_mb < 16},
            "render_time_s": round(time.time() - t0, 1)}


def html_strips(job, html_path, out_dir, times=None, words=None):
    _ensure_browser(job)
    info = page_info(html_path, words)
    times = times or info.get("cuts") or []
    if not times:
        raise RuntimeError("Give the cut times (or set window.CUTS in the page).")
    out = os.path.join(out_dir, os.path.splitext(os.path.basename(html_path))[0] + "_strips.png")
    r = render_strips(html_path, [float(t) for t in times][:10], out, int(info.get("f") or 30), words=words)
    r["contact_sheet"] = r["strips"]   # job_reply attaches it as an image
    return r


def _ensure_browser(job=None):
    """bundled Chromium, else Chrome/Edge; last resort: download Playwright's Chromium once (~150 MB, free)"""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        for kw in ({}, {"channel": "chrome"}, {"channel": "msedge"}):
            try:
                pw.chromium.launch(**kw).close(); return
            except Exception:
                pass
    if job:
        job.update(0.01, "Setting up the animation studio (one time, about 150 MB)")
    import sys
    subprocess.run([sys.executable, "-m", "playwright", "install", "chromium"], check=True, capture_output=True)

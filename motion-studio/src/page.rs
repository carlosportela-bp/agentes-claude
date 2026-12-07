//! Uma página HTML aberta num navegador próprio, num relógio virtual (o mesmo contrato do motor Python).
use crate::cdp::Browser;
use crate::util::{data_dir, e, file_url, R};
use base64::Engine;
use serde_json::{json, Value};
use std::path::Path;
use std::time::Duration;

pub const W: u32 = 1080;
pub const H: u32 = 1920;

/// Relógio virtual do motor Python, com um modo leve: `__frame(t, true)` roda timers, rAF, MV.__tick e window.seek
/// (o que pode guardar estado) sem pausar animações nem buscar vídeos. É o pré-rolo de cada fatia.
const CLOCK_JS: &str = r#"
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
  window.__frame = async (t, light) => {
    now = t * 1000;
    for (const [id, tm] of [...timers]) if (tm.at <= now) { timers.delete(id); try { tm.cb(...tm.args); } catch (e) { console.error(e); } }
    const q = [...rafQ.values()]; rafQ.clear();
    for (const cb of q) { try { cb(now); } catch (e) { console.error(e); } }
    if (window.MV) window.MV.__tick(t);
    if (typeof window.seek === "function") { try { await window.seek(t); } catch (e) { console.error(e); } }
    if (light) return;
    for (const a of document.getAnimations()) { try { a.pause(); a.currentTime = now; } catch (e) {} }
    const vids = [...document.querySelectorAll("video")];
    await Promise.all(vids.map(v => v.__mvf ? window.__vframe(v, t) : new Promise(res => {
      v.pause(); v.muted = true;
      const target = Math.max(0, t - parseFloat(v.dataset.start || "0")) % (v.duration || 1e9);
      if (Math.abs(v.currentTime - target) < 0.001) return res();
      v.addEventListener("seeked", res, {once: true});
      window.__realSetTimeout(res, 800);
      v.currentTime = target;
    })));
  };
  // vídeo em modo quadros: o quadro certo vira a imagem de fundo do próprio <video> (sem busca de mídia)
  window.__vframe = async (v, t) => {
    const m = v.__mvf;
    const target = Math.max(0, t - parseFloat(v.dataset.start || "0")) % m.dur;
    const i = Math.max(0, Math.min(m.n - 1, Math.floor(target * m.fps + 1e-6)));
    if (v.__cur === i) return;
    const url = m.base + String(i + 1).padStart(6, "0") + ".jpg";
    const img = new Image(); img.src = url;
    try { await img.decode(); } catch (e) { console.error('quadro de vídeo não carregou: ' + url); }
    v.style.backgroundImage = `url("${url}")`; v.__cur = i;
  };
})();
"#;

/// arquivo, família CSS, peso, itálico (todas SIL OFL 1.1, em fonts/)
const FONT_FAMILIES: &[(&str, &str, &str, bool)] = &[
    ("Montserrat-Black.ttf", "Montserrat", "900", false),
    ("Montserrat-ExtraBold.ttf", "Montserrat", "800", false),
    ("Anton-Regular.ttf", "Anton", "400", false),
    ("BebasNeue-Regular.ttf", "Bebas Neue", "400", false),
    ("ArchivoBlack-Regular.ttf", "Archivo Black", "400", false),
    ("Inter-VF.ttf", "Inter", "100 900", false),
    ("SpaceGrotesk-VF.ttf", "Space Grotesk", "300 700", false),
    ("InstrumentSerif-Regular.ttf", "Instrument Serif", "400", false),
    ("InstrumentSerif-Italic.ttf", "Instrument Serif", "400", true),
    ("DMSerifDisplay-Regular.ttf", "DM Serif Display", "400", false),
    ("DMSerifDisplay-Italic.ttf", "DM Serif Display", "400", true),
    ("Cinzel-VF.ttf", "Cinzel", "400 900", false),
    ("CormorantGaramond-VF.ttf", "Cormorant Garamond", "300 700", false),
    ("CormorantGaramond-VFItalic.ttf", "Cormorant Garamond", "300 700", true),
];

fn font_css() -> String {
    let dir = data_dir().join("fonts");
    FONT_FAMILIES
        .iter()
        .filter(|(f, ..)| dir.join(f).is_file())
        .map(|(f, fam, w, it)| {
            format!(
                "@font-face{{font-family:'{fam}';src:url('{}');font-weight:{w};font-style:{};font-display:block}}",
                file_url(&dir.join(f)),
                if *it { "italic" } else { "normal" }
            )
        })
        .collect::<Vec<_>>()
        .join("\n")
}

/// WIDTH/HEIGHT declarados no código da página (lidos antes de abrir o navegador).
pub fn page_size(html: &Path) -> (u32, u32) {
    let src = std::fs::read_to_string(html).unwrap_or_default();
    let grab = |key: &str| -> Option<u32> {
        let i = src.find(key)? + key.len();
        let rest = src[i..].trim_start().strip_prefix('=')?.trim_start();
        let n: String = rest.chars().take_while(|c| c.is_ascii_digit()).collect();
        n.parse().ok()
    };
    let w = grab("window.WIDTH").unwrap_or(W).clamp(240, 3840);
    let h = grab("window.HEIGHT").unwrap_or(H).clamp(240, 3840);
    (w - w % 2, h - h % 2)
}

pub fn words_js(words: Option<&Path>) -> R<Option<String>> {
    let Some(p) = words else { return Ok(None) };
    let txt = std::fs::read_to_string(p).map_err(e(&format!("palavras {}", p.display())))?;
    let v: Value = serde_json::from_str(txt.trim_start_matches('\u{feff}')).map_err(e("palavras (JSON)"))?;
    let w = if v.is_object() { v.get("words").cloned().unwrap_or(v) } else { v };
    Ok(Some(format!("window.WORDS = {w};")))
}

fn url_to_path(url: &str) -> Option<std::path::PathBuf> {
    let rest = url.strip_prefix("file:///").or_else(|| url.strip_prefix("file://"))?;
    let mut bytes = vec![];
    let b = rest.as_bytes();
    let mut i = 0;
    while i < b.len() {
        if b[i] == b'%' && i + 2 < b.len() {
            if let Ok(v) = u8::from_str_radix(&rest[i + 1..i + 3], 16) {
                bytes.push(v);
                i += 3;
                continue;
            }
        }
        bytes.push(b[i]);
        i += 1;
    }
    let s = String::from_utf8(bytes).ok()?;
    let s = s.split(['?', '#']).next()?.to_string();
    let p = if cfg!(windows) { std::path::PathBuf::from(s) } else { std::path::PathBuf::from(format!("/{s}")) };
    p.is_file().then_some(p)
}

/// Apaga caches de quadros sem uso há mais de 7 dias (e sobras de extrações interrompidas há mais de 1 dia).
fn clean_cache(root: &Path) {
    let Ok(rd) = std::fs::read_dir(root) else { return };
    for d in rd.flatten() {
        let age = d.metadata().and_then(|m| m.modified()).ok().and_then(|t| t.elapsed().ok()).map(|x| x.as_secs()).unwrap_or(0);
        let tmp = d.file_name().to_string_lossy().contains(".tmp-");
        if age > if tmp { 86_400 } else { 7 * 86_400 } {
            let _ = std::fs::remove_dir_all(d.path());
        }
    }
}

/// Quadros do vídeo em JPEG (q2) numa pasta de cache por caminho + tamanho + data: (pasta, fps, quadros).
/// Um worker extrai; os outros esperam e reaproveitam.
fn video_frames(src: &Path) -> R<(std::path::PathBuf, f64, usize)> {
    use std::sync::{Mutex, OnceLock};
    static LOCK: OnceLock<Mutex<()>> = OnceLock::new();
    let _g = LOCK.get_or_init(|| Mutex::new(())).lock().unwrap();
    let md = std::fs::metadata(src).map_err(e("vídeo"))?;
    let mut h = 0xcbf29ce484222325u64;
    for b in format!("{}|{}|{:?}|q2-709", src.display(), md.len(), md.modified().ok()).bytes() {
        h ^= b as u64;
        h = h.wrapping_mul(0x100000001b3);
    }
    let root = std::env::temp_dir().join("motion-studio-cache");
    clean_cache(&root);
    let dir = root.join(format!("{h:016x}"));
    let meta = dir.join("quadros.json");
    if let Some(v) = std::fs::read_to_string(&meta).ok().and_then(|t| serde_json::from_str::<Value>(&t).ok()) {
        return Ok((dir, v["fps"].as_f64().unwrap_or(30.0), v["n"].as_u64().unwrap_or(0) as usize));
    }
    let pv = crate::util::probe(src);
    let vs = pv["streams"].as_array().and_then(|a| a.iter().find(|x| x["codec_type"] == "video").cloned()).ok_or("sem trilha de vídeo")?;
    let fps = vs["r_frame_rate"].as_str().and_then(|r| {
        let (a, b) = r.split_once('/')?;
        let (a, b): (f64, f64) = (a.parse().ok()?, b.parse().ok()?);
        (b > 0.0 && a > 0.0).then(|| a / b)
    }).ok_or("fps desconhecido")?;
    // sem marcação de cor o Chrome usa bt709; marcado como SD (bt601), segue a marcação
    let matrix = match vs["color_space"].as_str().unwrap_or("") {
        "bt470bg" | "smpte170m" => "bt601",
        _ => "bt709",
    };
    let vf = format!("scale=in_color_matrix={matrix}:in_range=auto:out_color_matrix=bt601:out_range=pc,format=yuvj444p");
    // extrai numa pasta própria deste processo e só depois renomeia: dois processos ao mesmo tempo não se atrapalham
    let final_dir = dir;
    let dir = root.join(format!("{h:016x}.tmp-{}-{}", std::process::id(), std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_nanos()).unwrap_or(0)));
    std::fs::create_dir_all(&dir).map_err(e("cache de quadros"))?;
    let t0 = std::time::Instant::now();
    crate::util::run_ok(
        crate::util::ffmpeg()?,
        &crate::util::s(&["-v", "error", "-y", "-i", &src.to_string_lossy(), "-an", "-fps_mode", "cfr", "-r", &format!("{fps}"), "-vf", &vf, "-q:v", "2",
            &dir.join("%06d.jpg").to_string_lossy()]),
    )?;
    let n = std::fs::read_dir(&dir).map(|r| r.flatten().filter(|d| d.path().extension().is_some_and(|x| x == "jpg")).count()).unwrap_or(0);
    if n == 0 {
        crate::bail!("nenhum quadro extraído");
    }
    std::fs::write(dir.join("quadros.json"), json!({"fps": fps, "n": n, "src": src}).to_string()).map_err(e("cache de quadros"))?;
    if std::fs::rename(&dir, &final_dir).is_err() {
        // outro processo terminou antes: usa o dele
        let _ = std::fs::remove_dir_all(&dir);
        if !meta.is_file() {
            crate::bail!("cache de quadros em uso");
        }
    }
    let dir = final_dir;
    crate::util::log(&format!("vídeo {}: {n} quadros extraídos em {:.1}s", src.file_name().unwrap_or_default().to_string_lossy(), t0.elapsed().as_secs_f64()));
    Ok((dir, fps, n))
}

pub struct Page {
    pub b: Browser,
}

impl Page {
    pub fn open(html: &Path, words: Option<&Path>) -> R<Page> {
        let (w, h) = page_size(html);
        let mut b = Browser::launch(w, h)?;
        b.call("Page.enable", json!({}))?;
        b.call("Runtime.enable", json!({}))?;
        b.call("Emulation.setDeviceMetricsOverride", json!({"width": w, "height": h, "deviceScaleFactor": 1, "mobile": false}))?;
        let mvjs = std::fs::read_to_string(data_dir().join("mv.js")).map_err(e("mv.js"))?;
        let mut scripts = vec!["window.__realSetTimeout = window.setTimeout.bind(window);".to_string()];
        if let Some(wj) = words_js(words)? {
            scripts.push(wj);
        }
        scripts.push(CLOCK_JS.to_string());
        scripts.push(mvjs);
        for sc in scripts {
            b.call("Page.addScriptToEvaluateOnNewDocument", json!({"source": sc}))?;
        }
        b.reset_load();
        let nav = b.call("Page.navigate", json!({"url": file_url(html)}))?;
        if let Some(err) = nav.get("errorText").and_then(Value::as_str) {
            crate::bail!("não abri a página {}: {err}", html.display());
        }
        b.wait_load(Duration::from_secs(60))?;
        let css = serde_json::to_string(&font_css()).unwrap();
        b.eval(&format!("(() => {{ const s = document.createElement('style'); s.textContent = {css}; document.head.appendChild(s); return true; }})()"))?;
        let mut page = Page { b };
        page.icons()?;
        page.frame_videos()?;
        page.b.eval("document.fonts ? Promise.all([...document.fonts].map(f => f.load().catch(() => null))).then(() => document.fonts.ready).then(() => true) : true")?;
        Ok(page)
    }

    fn icons(&mut self) -> R<()> {
        let names = self.b.eval("[...new Set([...document.querySelectorAll('[data-icon]')].map(e => e.dataset.icon))]")?;
        let names: Vec<String> = names.as_array().map(|a| a.iter().filter_map(|x| x.as_str().map(String::from)).collect()).unwrap_or_default();
        if names.is_empty() {
            return Ok(());
        }
        let lib: Value = std::fs::read_to_string(data_dir().join("icons-svg").join("lucide.json"))
            .ok()
            .and_then(|t| serde_json::from_str(&t).ok())
            .unwrap_or(json!({}));
        let mut icons = serde_json::Map::new();
        let mut missing = vec![];
        for n in &names {
            match lib.get(n) {
                Some(v) => {
                    icons.insert(n.clone(), v.clone());
                }
                None => missing.push(n.clone()),
            }
        }
        if !missing.is_empty() {
            self.b.console.push(format!("warning: unknown icons (use lucide.dev names): {}", missing.join(", ")));
        }
        let js = format!(
            r#"(icons => {{ document.querySelectorAll('[data-icon]').forEach(e => {{
            const body = icons[e.dataset.icon]; if (!body) return;
            const sw = e.dataset.stroke || 2.25;
            e.innerHTML = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="100%" height="100%" fill="none"
              stroke="currentColor" stroke-width="${{sw}}" stroke-linecap="round" stroke-linejoin="round">${{body}}</svg>`; }}); return true; }})({})"#,
            Value::Object(icons)
        );
        self.b.eval(&js)?;
        Ok(())
    }

    /// Buscar um tempo num <video> custa 100-200 ms por quadro no Chrome headless (latência da mídia até o
    /// "seeked"): era o maior custo do quadro. Cada vídeo local tem os quadros extraídos uma vez (ffmpeg, em cache) e o
    /// <video> passa a mostrar o quadro certo como imagem de fundo, com o mesmo object-fit/object-position. O elemento
    /// continua o mesmo (CSS, animações e data-start valem igual). MOTION_STUDIO_VIDEO_NATIVO=1 desliga.
    fn frame_videos(&mut self) -> R<()> {
        if std::env::var_os("MOTION_STUDIO_VIDEO_NATIVO").is_some() {
            return Ok(());
        }
        let srcs = self.b.eval("[...new Set([...document.querySelectorAll('video')].map(v => v.currentSrc || v.src).filter(s => s && s.startsWith('file:')))]")?;
        let srcs: Vec<String> = srcs.as_array().map(|a| a.iter().filter_map(|x| x.as_str().map(String::from)).collect()).unwrap_or_default();
        for url in srcs {
            let Some(src) = url_to_path(&url) else { continue };
            let (dir, fps, n) = match video_frames(&src) {
                Ok(x) => x,
                Err(err) => {
                    crate::util::log(&format!("aviso: não extraí os quadros de {} ({err}); seguindo com o vídeo", src.display()));
                    continue;
                }
            };
            let base = file_url(&dir) + "/";
            let js = format!(
                r#"(async (from, m) => {{ let k = 0; for (const v of document.querySelectorAll('video')) {{
                  if ((v.currentSrc || v.src) !== from) continue;
                  if (v.readyState < 1) await new Promise(res => {{ v.addEventListener('loadedmetadata', res, {{once: true}}); window.__realSetTimeout(res, 5000); }});
                  // sem o src o <video> perde o tamanho natural: os atributos width/height guardam o mesmo tamanho
                  // (o CSS da página continua mandando quando define largura/altura)
                  if (v.videoWidth && !v.hasAttribute('width') && !v.hasAttribute('height')) {{ v.setAttribute('width', v.videoWidth); v.setAttribute('height', v.videoHeight); }}
                  const cs = getComputedStyle(v), fit = cs.objectFit;
                  v.pause(); v.removeAttribute('src'); v.removeAttribute('poster'); for (const so of [...v.querySelectorAll('source')]) so.remove(); v.load();
                  v.__mvf = m; v.__cur = -1;
                  v.style.backgroundRepeat = 'no-repeat';
                  v.style.backgroundSize = fit === 'cover' ? 'cover' : fit === 'fill' ? '100% 100%' : fit === 'none' ? 'auto' : 'contain';
                  v.style.backgroundPosition = cs.objectPosition || '50% 50%';
                  v.style.backgroundOrigin = 'content-box'; v.style.backgroundClip = 'content-box'; k++; }}
                  return k; }})({}, {})"#,
                serde_json::to_string(&url).unwrap(),
                json!({"base": base, "fps": fps, "n": n, "dur": n as f64 / fps})
            );
            self.b.eval(&js)?;
        }
        Ok(())
    }

    pub fn frame(&mut self, t: f64, light: bool) -> R<()> {
        self.b.eval(&format!("window.__frame({t:.9}, {light})")).map(|_| ())
    }

    /// JPEG q95 (o mesmo do motor Python para o vídeo) ou PNG (stills).
    pub fn shot(&mut self, jpeg: bool) -> R<Vec<u8>> {
        let p = if jpeg {
            json!({"format": "jpeg", "quality": 95, "optimizeForSpeed": true, "captureBeyondViewport": false})
        } else {
            json!({"format": "png"})
        };
        let r = self.b.call("Page.captureScreenshot", p)?;
        base64::engine::general_purpose::STANDARD
            .decode(r["data"].as_str().unwrap_or(""))
            .map_err(e("captura"))
    }

    pub fn info(&mut self) -> R<Value> {
        self.b.eval(
            "({d: window.DURATION, f: window.FPS, sfx: window.SFX || [], music: window.MUSIC, sheet: window.SHEET, loop: !!window.LOOP, \
              blur: window.MOTION_BLUR || 1, cuts: window.CUTS || [], bpm: (window.MV && window.MV.bpm) || null, \
              beatOffset: (window.MV && window.MV.beatOffset) || 0})",
        )
    }

    pub fn console(&self) -> Vec<String> {
        self.b.console.clone()
    }
}

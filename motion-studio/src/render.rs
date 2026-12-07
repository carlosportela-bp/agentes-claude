//! Render: stills, tiras de transição e o vídeo em fatias paralelas (um navegador por worker).
use crate::page::{page_size, Page};
use crate::sheet;
use crate::util::{self, e, ffmpeg, log, s, video_args, COLOR_VF, R};
use image::{imageops::FilterType, GrayImage};
use serde_json::{json, Value};
use std::io::Write;
use std::path::{Path, PathBuf};
use std::process::Stdio;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

pub fn page_info(html: &Path, words: Option<&Path>) -> R<(Value, Vec<String>)> {
    let mut p = Page::open(html, words)?;
    let i = p.info()?;
    Ok((i, p.console()))
}

/// Divide `items` (em ordem) entre até `workers` navegadores; `f` roda em cada um com a sua lista.
fn fan_out<T: Send + Clone + 'static, O: Send + 'static>(
    html: &Path,
    words: Option<&Path>,
    items: Vec<T>,
    workers: usize,
    f: impl Fn(&mut Page, &T) -> R<O> + Send + Sync + 'static,
) -> R<(Vec<O>, Vec<String>)> {
    let n = workers.clamp(1, items.len().max(1));
    let f = Arc::new(f);
    let per = items.len().div_ceil(n);
    let mut handles = vec![];
    for (wi, chunk) in items.chunks(per.max(1)).enumerate() {
        let chunk = chunk.to_vec();
        let (html, words, f) = (html.to_path_buf(), words.map(Path::to_path_buf), f.clone());
        handles.push(std::thread::spawn(move || -> R<(usize, Vec<O>, Vec<String>)> {
            let mut p = Page::open(&html, words.as_deref())?;
            let mut out = vec![];
            for it in &chunk {
                out.push(f(&mut p, it)?);
            }
            Ok((wi, out, p.console()))
        }));
    }
    let mut res: Vec<(usize, Vec<O>, Vec<String>)> = vec![];
    for h in handles {
        res.push(h.join().map_err(|_| "worker caiu".to_string())??);
    }
    res.sort_by_key(|r| r.0);
    let mut console = vec![];
    let mut outs = vec![];
    for (_, o, c) in res {
        outs.extend(o);
        for m in c {
            if !console.contains(&m) {
                console.push(m);
            }
        }
    }
    Ok((outs, console))
}

pub fn render_stills(html: &Path, times: &[f64], out_png: &Path, words: Option<&Path>, workers: usize) -> R<Value> {
    let n = workers.min(times.len().div_ceil(3)).max(1);
    let (frames, console) = fan_out(html, words, times.to_vec(), n, |p, t| {
        p.frame(*t, false)?;
        let png = p.shot(false)?;
        Ok(image::load_from_memory(&png).map_err(e("still"))?.to_rgb8())
    })?;
    let labels: Vec<String> = times.iter().map(|t| format!("{t:.2}s")).collect();
    sheet::contact_sheet(&frames, &labels, out_png)?;
    Ok(json!({"stills": out_png, "console": console.into_iter().take(20).collect::<Vec<_>>()}))
}

pub fn render_strips(html: &Path, cuts: &[f64], out_png: &Path, fps: u32, around: f64, words: Option<&Path>, workers: usize) -> R<Value> {
    let k = (around * fps as f64).round() as i64;
    let (pw, ph) = page_size(html);
    let (tw, th) = if ph >= pw { (120, (120.0 * ph as f64 / pw as f64).round() as u32) } else { (240, (240.0 * ph as f64 / pw as f64).round() as u32) };
    let (rows, console) = fan_out(html, words, cuts.to_vec(), workers, move |p, c| {
        let mut fr = vec![];
        for j in -k..=k {
            let t = (c + j as f64 / fps as f64).max(0.0);
            p.frame(t, false)?;
            let jpg = p.shot(true)?;
            let im = image::load_from_memory(&jpg).map_err(e("tira"))?.to_rgb8();
            fr.push(image::imageops::resize(&im, tw, th, FilterType::Triangle));
        }
        Ok((*c, fr))
    })?;
    sheet::strips_sheet(&rows, k as usize, tw, th, out_png)?;
    Ok(json!({"strips": out_png, "console": console.into_iter().take(20).collect::<Vec<_>>()}))
}

/// Pulos de um quadro só: um quadro muito diferente dos dois vizinhos enquanto os vizinhos se parecem.
pub fn pops(small: &[GrayImage], fps: u32) -> Vec<f64> {
    let mean_abs = |a: &GrayImage, b: &GrayImage| -> f64 {
        a.as_raw().iter().zip(b.as_raw()).map(|(x, y)| (*x as f64 - *y as f64).abs()).sum::<f64>() / a.as_raw().len().max(1) as f64
    };
    let mut out = vec![];
    for i in 1..small.len().saturating_sub(1) {
        let (a, b, c) = (&small[i - 1], &small[i], &small[i + 1]);
        let (d1, d2, d13) = (mean_abs(b, a), mean_abs(c, b), mean_abs(c, a));
        if d1 > 12.0 && d2 > 12.0 && d13 < 0.35 * d1.min(d2) {
            out.push((i as f64 / fps as f64 * 100.0).round() / 100.0);
        }
    }
    out
}

fn small_gray(jpg: &[u8]) -> R<GrayImage> {
    let im = image::load_from_memory_with_format(jpg, image::ImageFormat::Jpeg).map_err(e("quadro"))?;
    Ok(image::imageops::resize(&im.to_luma8(), 68, 120, FilterType::Triangle))
}

fn fnv(data: &[u8], mut h: u64) -> u64 {
    for b in data {
        h ^= *b as u64;
        h = h.wrapping_mul(0x100000001b3);
    }
    h
}

pub struct VideoJob<'a> {
    pub html: &'a Path,
    pub words: Option<&'a Path>,
    pub out_mp4: &'a Path,
    pub duration: f64,
    pub fps: u32,
    pub blur: u32,
    pub workers: usize,
    pub chunk_frames: usize,
    pub hashes: bool,
}

pub struct VideoOut {
    pub console: Vec<String>,
    pub pops: Vec<f64>,
    pub frame_hashes: Vec<u64>,
    pub frames: usize,
    pub capture_s: f64,
    pub workers: usize,
}

/// Grava a página inteira em `out_mp4` (só vídeo). O tempo é dividido em pedaços; cada worker (um navegador) pega o
/// próximo pedaço da fila, faz o pré-rolo leve desde onde parou (timers, rAF, MV.__tick, window.seek), captura os
/// subquadros do pedaço e codifica num ffmpeg próprio. No fim os pedaços são juntados sem recodificar.
///
/// Desfoque de movimento: o quadro k é a média dos subquadros b·k − ⌊b/2⌋ … b·k − ⌊b/2⌋ + b − 1 (a mesma janela do
/// tmix+fps do motor Python); como as janelas são contíguas, cada pedaço é independente.
pub fn render_video(job: &VideoJob) -> R<VideoOut> {
    let fps = job.fps.max(1);
    let b = job.blur.clamp(1, 8) as i64;
    let half = b / 2;
    let rate = fps as f64 * b as f64;
    let n_out = (job.duration * fps as f64).round() as usize;
    if n_out == 0 {
        crate::bail!("duração zero");
    }
    let workers = job.workers.clamp(1, 32).min(n_out.div_ceil(10)).max(1);
    let chunk = if job.chunk_frames > 0 { job.chunk_frames } else { (n_out / (workers * 3)).clamp(15, 120) };
    let chunks: Vec<(usize, usize)> = (0..n_out).step_by(chunk).map(|a| (a, (a + chunk).min(n_out))).collect();
    let seg_dir = job.out_mp4.with_extension("parts");
    let _ = std::fs::remove_dir_all(&seg_dir);
    std::fs::create_dir_all(&seg_dir).map_err(e("pasta das fatias"))?;
    let enc_threads = (util::cores() / workers).max(2);
    let vf_pre = if b > 1 { format!("tmix=frames={b},select='eq(mod(n\\,{b})\\,{})',setpts=N/({fps}*TB),", b - 1) } else { String::new() };
    let vargs = video_args("6M", Some(enc_threads))?;

    let next = Arc::new(AtomicUsize::new(0));
    let done = Arc::new(AtomicUsize::new(0));
    let small: Arc<Mutex<Vec<Option<GrayImage>>>> = Arc::new(Mutex::new(vec![None; n_out]));
    let hashes: Arc<Mutex<Vec<u64>>> = Arc::new(Mutex::new(vec![0; n_out]));
    let failed: Arc<Mutex<Option<String>>> = Arc::new(Mutex::new(None));
    let chunks = Arc::new(chunks);
    let t0 = Instant::now();
    let mut handles = vec![];
    for _wi in 0..workers {
        let (next, done, small, hashes, failed, chunks) = (next.clone(), done.clone(), small.clone(), hashes.clone(), failed.clone(), chunks.clone());
        let (html, words, seg_dir, vf_pre, vargs) = (job.html.to_path_buf(), job.words.map(Path::to_path_buf), seg_dir.clone(), vf_pre.clone(), vargs.clone());
        let want_hash = job.hashes;
        handles.push(std::thread::spawn(move || -> Vec<String> {
            let run = || -> R<Vec<String>> {
                let mut page: Option<Page> = None;
                let mut prof = (0.0f64, 0.0f64, 0.0f64, 0.0f64);
                let mut pos: i64 = i64::MIN; // último subquadro (índice global) já passado neste navegador
                loop {
                    if failed.lock().unwrap().is_some() {
                        break;
                    }
                    let ci = next.fetch_add(1, Ordering::SeqCst);
                    if ci >= chunks.len() {
                        break;
                    }
                    let (k0, k1) = chunks[ci];
                    // se o navegador cair no meio da fatia, abre outro e refaz só esta fatia (até 2 vezes)
                    let mut tries = 0;
                    loop {
                    let counted = std::cell::Cell::new(0usize);
                    let mut ff_child: Option<std::process::Child> = None;
                    let mut attempt = || -> R<()> {
                    if page.is_none() {
                        page = Some(Page::open(&html, words.as_deref())?);
                    }
                    let p = page.as_mut().unwrap();
                    let s0 = b * k0 as i64 - half;
                    // pré-rolo leve: a mesma sequência de chamadas do render sequencial, sem captura
                    let from = if pos == i64::MIN { -half } else { pos + 1 };
                    let tp = Instant::now();
                    for sidx in from..s0 {
                        p.frame(sidx.max(0) as f64 / rate, true)?;
                    }
                    prof.3 += tp.elapsed().as_secs_f64();
                    let seg = seg_dir.join(format!("seg_{ci:05}.mp4"));
                    let mut a = s(&["-v", "error", "-y", "-f", "image2pipe", "-framerate", &format!("{rate}"), "-c:v", "mjpeg", "-i", "-"]);
                    a.extend(s(&["-vf", &format!("{vf_pre}{COLOR_VF}")]));
                    a.extend(vargs.clone());
                    a.extend(s(&["-r", &fps.to_string(), "-an", "-f", "mp4", &seg.to_string_lossy()]));
                    let ff = ff_child.insert(
                        util::cmd(ffmpeg()?)
                            .args(&a)
                            .stdin(Stdio::piped())
                            .stdout(Stdio::null())
                            .stderr(Stdio::piped())
                            .spawn()
                            .map_err(e("ffmpeg"))?,
                    );
                    let mut stdin = ff.stdin.take().unwrap();
                    let mut stderr = ff.stderr.take().unwrap();
                    let err_reader = std::thread::spawn(move || {
                        let mut v = String::new();
                        let _ = std::io::Read::read_to_string(&mut stderr, &mut v);
                        v
                    });
                    for k in k0..k1 {
                        let mut h = 0xcbf29ce484222325u64;
                        for j in 0..b {
                            let sidx = b * k as i64 - half + j;
                            let tf = Instant::now();
                            p.frame(sidx.max(0) as f64 / rate, false)?;
                            let tm = Instant::now();
                            let jpg = p.shot(true)?;
                            prof.0 += (tm - tf).as_secs_f64();
                            prof.1 += tm.elapsed().as_secs_f64();
                            if want_hash {
                                h = fnv(&jpg, h);
                            }
                            if sidx == b * k as i64 {
                                small.lock().unwrap()[k] = Some(small_gray(&jpg)?);
                            }
                            let tw = Instant::now();
                            stdin.write_all(&jpg).map_err(|_| "o ffmpeg fechou a entrada".to_string())?;
                            prof.2 += tw.elapsed().as_secs_f64();
                            pos = sidx;
                        }
                        if want_hash {
                            hashes.lock().unwrap()[k] = h;
                        }
                        done.fetch_add(1, Ordering::Relaxed);
                        counted.set(counted.get() + 1);
                    }
                    drop(stdin);
                    let st = ff.wait().map_err(e("ffmpeg"))?;
                    ff_child = None;
                    let err = err_reader.join().unwrap_or_default();
                    if !st.success() {
                        crate::bail!("ffmpeg (fatia {ci}) falhou: {}", err.chars().rev().take(600).collect::<String>().chars().rev().collect::<String>());
                    }
                    Ok(())
                    };
                    let res = attempt();
                    if let Some(mut c) = ff_child.take() {
                        let _ = c.kill();
                        let _ = c.wait();
                    }
                    match res {
                        Ok(()) => break,
                        Err(err) if tries < 2 && browser_lost(&err) && failed.lock().unwrap().is_none() => {
                            tries += 1;
                            log(&format!("{err}; abrindo outro navegador e refazendo a fatia {ci} (tentativa {})", tries + 1));
                            done.fetch_sub(counted.get(), Ordering::Relaxed);
                            page = None;
                            pos = i64::MIN;
                        }
                        Err(err) => return Err(err),
                    }
                    }
                }
                if std::env::var_os("MOTION_STUDIO_PERFIL").is_some() {
                    log(&format!("perfil: frame {:.1}s, foto {:.1}s, ffmpeg {:.1}s, pre-rolo {:.1}s", prof.0, prof.1, prof.2, prof.3));
                }
                Ok(page.map(|p| p.console()).unwrap_or_default())
            };
            match run() {
                Ok(c) => c,
                Err(err) => {
                    let mut f = failed.lock().unwrap();
                    if f.is_none() {
                        *f = Some(err);
                    }
                    vec![]
                }
            }
        }));
    }
    // progresso
    let mut last = Instant::now();
    while handles.iter().any(|h| !h.is_finished()) {
        std::thread::sleep(Duration::from_millis(200));
        if last.elapsed() > Duration::from_secs(3) {
            last = Instant::now();
            let d = done.load(Ordering::Relaxed);
            let el = t0.elapsed().as_secs_f64();
            let eta = if d > 0 { el / d as f64 * (n_out - d) as f64 } else { 0.0 };
            log(&format!("quadro {d}/{n_out} ({workers} workers, {el:.0}s, faltam ~{eta:.0}s)"));
        }
    }
    let mut console = vec![];
    for h in handles {
        for m in h.join().unwrap_or_default() {
            if !console.contains(&m) {
                console.push(m);
            }
        }
    }
    if let Some(err) = failed.lock().unwrap().take() {
        let _ = std::fs::remove_dir_all(&seg_dir);
        return Err(err);
    }
    let capture_s = t0.elapsed().as_secs_f64();
    log(&format!("{} quadros ({} subquadros) em {capture_s:.1}s com {workers} workers", n_out, n_out * b as usize));
    // junta as fatias sem recodificar
    let list = seg_dir.join("lista.txt");
    let mut txt = String::new();
    for ci in 0..chunks.len() {
        let p = seg_dir.join(format!("seg_{ci:05}.mp4"));
        txt.push_str(&format!("file '{}'\n", p.to_string_lossy().replace('\\', "/").replace('\'', "'\\''")));
    }
    std::fs::write(&list, txt).map_err(e("lista das fatias"))?;
    let joined = util::run_ok(
        ffmpeg()?,
        &s(&["-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", &list.to_string_lossy(), "-c", "copy", "-movflags", "+faststart", &job.out_mp4.to_string_lossy()]),
    );
    let _ = std::fs::remove_dir_all(&seg_dir);
    joined?;
    let small: Vec<GrayImage> = small.lock().unwrap().iter().map(|x| x.clone().unwrap_or_else(|| GrayImage::new(68, 120))).collect();
    let pops = pops(&small, fps);
    let frame_hashes = if job.hashes { hashes.lock().unwrap().clone() } else { vec![] };
    Ok(VideoOut { console: console.into_iter().take(30).collect(), pops, frame_hashes, frames: n_out, capture_s, workers })
}

/// Junta o vídeo (sem recodificar) com o áudio: AAC 48 kHz estéreo, +faststart.
pub fn mux(video: &Path, audio: Option<&Path>, duration: f64, out: &Path) -> R<()> {
    let mut a = s(&["-v", "error", "-y", "-i", &video.to_string_lossy()]);
    if let Some(au) = audio {
        a.extend(s(&["-i", &au.to_string_lossy(), "-map", "0:v", "-map", "1:a", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2"]));
    }
    a.extend(s(&["-c:v", "copy", "-movflags", "+faststart", "-t", &format!("{duration:.3}"), &out.to_string_lossy()]));
    util::run_ok(ffmpeg()?, &a)?;
    Ok(())
}

/// Cópia 720p (lado menor = 720) para prévia e WhatsApp: H.264 High 4.0, bt709, AAC 160k, até ~15 MB.
pub fn make_720p(src: &Path, duration: f64, w: u32, h: u32) -> R<PathBuf> {
    let out = src.with_file_name(format!("{}_720p.mp4", src.file_stem().unwrap_or_default().to_string_lossy()));
    let tmp = out.with_extension("tmp.mp4");
    let kbps = ((15.0 * 8000.0 * 0.92 / duration.max(1.0)) as i64 - 160).clamp(500, 2500);
    let scale = if w <= h { "720:-2" } else { "-2:720" };
    let mut a = s(&["-v", "error", "-y", "-i", &src.to_string_lossy(), "-vf", &format!("scale={scale}:flags=lanczos,{COLOR_VF}")]);
    let enc = util::h264_encoder()?;
    a.extend(s(&["-c:v", enc, "-b:v", &format!("{kbps}k"), "-maxrate", &format!("{}k", kbps * 13 / 10), "-bufsize", &format!("{}k", kbps * 2)]));
    if enc == "libx264" {
        a.extend(s(&["-preset", "medium", "-profile:v", "high", "-level:v", "4.0"]));
    }
    a.extend(s(&["-pix_fmt", "yuv420p", "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
        "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2", "-movflags", "+faststart", "-f", "mp4", &tmp.to_string_lossy()]));
    util::run_ok(ffmpeg()?, &a)?;
    std::fs::rename(&tmp, &out).map_err(e("720p"))?;
    Ok(out)
}

/// Compara dois vídeos quadro a quadro (PSNR médio e mínimo, em dB) com o ffmpeg.
pub fn compare(a: &Path, b: &Path) -> R<Value> {
    let o = util::run_ok(
        ffmpeg()?,
        &s(&["-hide_banner", "-nostats", "-i", &a.to_string_lossy(), "-i", &b.to_string_lossy(), "-lavfi",
            "[0:v][1:v]psnr=stats_file=-", "-f", "null", "-"]),
    )?;
    let mut vals = vec![];
    for line in String::from_utf8_lossy(&o.stdout).lines() {
        if let Some(i) = line.find("psnr_avg:") {
            let v = line[i + 9..].split_whitespace().next().unwrap_or("0");
            vals.push(if v == "inf" { 100.0 } else { v.parse::<f64>().unwrap_or(0.0) });
        }
    }
    let avg_line = o.stderr.lines().rev().find(|l| l.contains("PSNR")).unwrap_or("").to_string();
    let min = vals.iter().cloned().fold(f64::INFINITY, f64::min);
    let worst: Vec<usize> = {
        let mut idx: Vec<usize> = (0..vals.len()).collect();
        idx.sort_by(|x, y| vals[*x].partial_cmp(&vals[*y]).unwrap());
        idx.into_iter().take(5).collect()
    };
    Ok(json!({"frames": vals.len(), "psnr_min_db": if vals.is_empty() { 0.0 } else { min }, "worst_frames": worst, "summary": avg_line.trim()}))
}

/// Erro que justifica abrir outro navegador e refazer a fatia: o navegador caiu, travou, não aceita comandos, não
/// subiu a tempo, ou a aba morreu. Não vale para navegador ausente/que nem executa (repetir não ajuda) nem para ffmpeg.
pub(crate) fn browser_lost(err: &str) -> bool {
    // erro do JS da página ou do ffmpeg pode citar "navegador" (texto da página, caminho de pasta): não é queda
    if err.starts_with("JS:") || err.starts_with("ffmpeg") || err.starts_with("o ffmpeg") || err.contains("Nenhum navegador encontrado") || err.contains("não abri o navegador") {
        return false;
    }
    err.contains("navegador")
        || ["Target closed", "Target crashed", "Session with given id not found", "No target with given id"].iter().any(|m| err.contains(m))
}

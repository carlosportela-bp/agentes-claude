//! Efeitos nos eventos visuais, trilha e mix final (voz na frente, -16 LUFS, pico < -1 dBTP) — porte do audio.py.
use super::dsp::*;
use super::music;
use crate::util::{data_dir, e, ffmpeg, home, loudness, loudnorm_2pass, run, s, R};
use serde_json::{json, Value};
use std::collections::HashMap;
use std::path::{Path, PathBuf};

pub const CATEGORIES: &[&str] = &["whoosh", "pop", "impact", "tick", "counter", "shine", "glass", "glitch", "riser"];

pub fn load_audio(path: &Path, mono: bool) -> R<Vec<f32>> {
    let o = run(ffmpeg()?, &s(&["-v", "error", "-i", &path.to_string_lossy(), "-ac", if mono { "1" } else { "2" }, "-ar", "48000", "-f", "f32le", "-"]))?;
    if o.code != 0 {
        crate::bail!("não li o áudio {}: {}", path.display(), o.stderr.chars().take(300).collect::<String>());
    }
    Ok(o.stdout.chunks_exact(4).map(|c| f32::from_le_bytes([c[0], c[1], c[2], c[3]])).collect())
}

pub fn write_wav(path: &Path, l: &[f32], r: Option<&[f32]>) -> R<()> {
    let ch: u16 = if r.is_some() { 2 } else { 1 };
    let n = l.len();
    let mut b = Vec::with_capacity(44 + n * 2 * ch as usize);
    let data_len = (n * 2 * ch as usize) as u32;
    b.extend_from_slice(b"RIFF");
    b.extend_from_slice(&(36 + data_len).to_le_bytes());
    b.extend_from_slice(b"WAVEfmt ");
    b.extend_from_slice(&16u32.to_le_bytes());
    b.extend_from_slice(&1u16.to_le_bytes());
    b.extend_from_slice(&ch.to_le_bytes());
    b.extend_from_slice(&48000u32.to_le_bytes());
    b.extend_from_slice(&(48000u32 * 2 * ch as u32).to_le_bytes());
    b.extend_from_slice(&(2 * ch).to_le_bytes());
    b.extend_from_slice(&16u16.to_le_bytes());
    b.extend_from_slice(b"data");
    b.extend_from_slice(&data_len.to_le_bytes());
    let q = |v: f32| ((v.clamp(-1.0, 1.0) * 32767.0) as i16).to_le_bytes();
    for i in 0..n {
        b.extend_from_slice(&q(l[i]));
        if let Some(r) = r {
            b.extend_from_slice(&q(r[i]));
        }
    }
    std::fs::write(path, b).map_err(e(&format!("gravar {}", path.display())))
}

fn sfx_dirs() -> Vec<PathBuf> {
    vec![data_dir().join("sfx"), home().join("MotionViral").join("sfx")]
}

fn library() -> HashMap<String, Vec<PathBuf>> {
    let mut lib: HashMap<String, Vec<PathBuf>> = HashMap::new();
    for base in sfx_dirs() {
        for c in CATEGORIES {
            if let Ok(rd) = std::fs::read_dir(base.join(c)) {
                let mut fs: Vec<PathBuf> = rd
                    .flatten()
                    .map(|d| d.path())
                    .filter(|p| matches!(p.extension().and_then(|x| x.to_str()).map(|x| x.to_lowercase()).as_deref(), Some("wav" | "ogg" | "mp3" | "flac")))
                    .collect();
                fs.sort();
                lib.entry(c.to_string()).or_default().extend(fs);
            }
        }
    }
    lib
}

/// Efeito feito por código, com variação por evento (tom, duração, cor): (som, recuo em s, pico)
fn synth(kind: &str, rng: &mut Rng) -> Option<(Vec<f32>, f64, f32)> {
    let v = rng.range(0.88, 1.14);
    Some(match kind {
        "whoosh" => {
            let n = ns(0.42 * v);
            let x = rng.noise(n);
            let dark = lp(&x, 500.0);
            let bright = lp(&x, rng.range(3500.0, 6000.0));
            let y: Vec<f32> = (0..n)
                .map(|i| {
                    let sw = ((i as f64 / n as f64) * std::f64::consts::PI).sin().powi(2) as f32;
                    dark[i] * (1.0 - sw) + bright[i] * sw
                })
                .collect();
            let mut y = hp(&y, 150.0);
            for (i, s) in y.iter_mut().enumerate() {
                *s *= ((i as f64 / n as f64) * std::f64::consts::PI).sin().powi(2) as f32;
            }
            (y, 0.30 * v, 0.055)
        }
        "pop" => {
            let n = ns(0.09);
            let mut y = sine(n, |i| (500.0 + 900.0 * (-(i as f64) / SR / 0.02).exp()) * v);
            mul(&mut y, &env(n, 0.001, 0.03));
            (y, 0.0, 0.10)
        }
        "impact" => {
            let n = ns(0.7);
            let mut y = sine(n, |i| (32.0 + 90.0 * (-(i as f64) / SR / 0.04).exp()) * v);
            mul(&mut y, &env(n, 0.002, 0.22));
            let mut nz = lp(&rng.noise(n), 2500.0);
            mul(&mut nz, &env(n, 0.001, 0.05));
            mix_into(&mut y, &nz, 0.5);
            (y, 0.0, 0.16)
        }
        "tick" => {
            let n = ns(0.025);
            let mut y = hp(&rng.noise(n), 3000.0 * v);
            mul(&mut y, &env(n, 0.0005, 0.006));
            (y, 0.0, 0.05)
        }
        "counter" => {
            let n = ns(1.0);
            let mut y = vec![0f32; n];
            let mut j = 0;
            let mut tk = 0.0;
            while tk < 0.9 {
                let m = ns(0.03);
                let k0 = ns(tk);
                let mut b = sine(m, |_| 1200.0 * v + j as f64 * 60.0);
                mul(&mut b, &env(m, 0.0005, 0.008));
                for i in 0..m {
                    if k0 + i < n {
                        y[k0 + i] += b[i];
                    }
                }
                j += 1;
                tk += 0.055;
            }
            (y, 0.0, 0.05)
        }
        "shine" => {
            let n = ns(0.9);
            let mut y = vec![0f32; n];
            for (j, f) in [1568.0, 2349.0, 3136.0, 3951.0].iter().enumerate() {
                let mut b = sine(n, |_| f * v);
                mul(&mut b, &env(n, 0.003, 0.25 + 0.05 * j as f64));
                mix_into(&mut y, &b, 1.0);
            }
            (y, 0.0, 0.06)
        }
        "glass" => {
            let n = ns(0.8);
            let mut y = hp(&rng.noise(n), 2500.0);
            mul(&mut y, &env(n, 0.001, 0.08));
            scale(&mut y, 0.8);
            for f in [2730.0, 3910.0, 5170.0, 6620.0] {
                let mut b = sine(n, |_| f * v);
                mul(&mut b, &env(n, 0.001, 0.12));
                mix_into(&mut y, &b, 0.3);
            }
            let (imp, _, _) = synth("impact", rng)?;
            mix_into(&mut y, &imp, 0.9);
            (y, 0.0, 0.17)
        }
        "glitch" => {
            let n = ns(0.22);
            let mut y = vec![0f32; n];
            for k in 0..3 {
                let a = ns(k as f64 * 0.07);
                let m = ns(0.04);
                let f = rng.range(180.0, 900.0);
                let sq = square(m, |_| f, 0.5);
                let e = env(m, 0.0005, 0.02);
                for i in 0..m {
                    let crushed = (rng.normal() * 3.0).round() / 3.0;
                    if a + i < n {
                        y[a + i] += (sq[i] * 0.5 + crushed as f32 * 0.5) * e[i];
                    }
                }
            }
            (hp(&y, 300.0), 0.0, 0.07)
        }
        "riser" => {
            let n = ns(0.9);
            let raw = rng.noise(n);
            let mut noise = hp(&raw, 2000.0);
            let mut ph = 0.0;
            for i in 0..n {
                let sw = (i as f64 / (n - 1) as f64).powi(2);
                ph += (300.0 + 1800.0 * sw) / SR;
                noise[i] = noise[i] * sw as f32 * 0.6 + ((2.0 * std::f64::consts::PI * ph).sin() * sw * 0.4) as f32;
            }
            (noise, 0.9, 0.06)
        }
        _ => return None,
    })
}

pub struct MixIn<'a> {
    pub out_dir: &'a Path,
    pub total: f64,
    pub voice: Option<&'a Path>,
    pub music: &'a str,
    pub page_bpm: Option<f64>,
    pub events: Vec<(f64, String)>,
    pub sfx: bool,
    pub seed: u64,
    pub key_times: Vec<f64>,
    pub looped: bool,
}

pub fn music_dirs() -> Vec<PathBuf> {
    vec![data_dir().join("musicas"), home().join(".claude").join("musicas")]
}

/// O arquivo aparece numa linha da tabela do LICENCAS.md da pasta dele?
pub fn licensed(p: &Path) -> bool {
    let name = p.file_name().map(|n| n.to_string_lossy().to_string()).unwrap_or_default();
    let reg = p.with_file_name("LICENCAS.md");
    std::fs::read_to_string(reg).map(|t| t.lines().any(|l| l.trim_start().starts_with('|') && l.contains(&name))).unwrap_or(false)
}

/// Resolve a trilha: (esquerdo, direito, descrição, batida em s)
pub fn music_track(spec: &str, total: f64, seed: u64, keys: &[f64], page_bpm: Option<f64>, base: &Path) -> R<Option<(Vec<f32>, Vec<f32>, String, Option<f64>)>> {
    let spec = spec.trim();
    if spec.is_empty() || spec == "none" || spec == "nenhuma" {
        return Ok(None);
    }
    let style_id = spec.strip_prefix("auto:").unwrap_or(spec);
    let style = if style_id == "auto" {
        Some(page_bpm.map(music::by_bpm).unwrap_or(music::find("energia").unwrap()))
    } else {
        music::find(style_id)
    };
    if let Some(st) = style {
        let (l, r) = music::generate(st, total, seed, keys);
        return Ok(Some((l, r, format!("gerada: {} ({}, {} BPM)", st.id, st.nome, st.bpm), Some(60.0 / st.bpm))));
    }
    // arquivo: o da pessoa (caminho relativo à página ou absoluto) ou um da biblioteca musicas/, que só vale se
    // estiver registrado no LICENCAS.md da mesma pasta
    let mut p = PathBuf::from(spec);
    if !p.is_absolute() {
        let lib = music_dirs().into_iter().map(|d| d.join(spec));
        p = std::iter::once(base.join(spec)).chain(lib).find(|c| c.is_file()).unwrap_or(p);
    }
    if !p.is_file() {
        crate::bail!("trilha '{spec}' não existe: use um estilo de `motion-studio musicas` ou um arquivo licenciado");
    }
    if music_dirs().iter().any(|d| p.parent().map(|x| x == d.as_path()).unwrap_or(false)) && !licensed(&p) {
        crate::bail!("{} está em musicas/ mas não está registrada em LICENCAS.md (autor, fonte, licença): registre antes de usar", spec);
    }
    let st = load_audio(&p, false)?;
    let m = st.len() / 2;
    let n = ns(total);
    let (mut l, mut r) = (vec![0f32; n], vec![0f32; n]);
    for i in 0..n {
        let j = i % m.max(1);
        l[i] = st.get(2 * j).copied().unwrap_or(0.0);
        r[i] = st.get(2 * j + 1).copied().unwrap_or(0.0);
    }
    Ok(Some((l, r, p.file_name().unwrap_or_default().to_string_lossy().to_string(), None)))
}

/// Devolve (caminho do mix.wav, relatório)
pub fn build_mix(m: &MixIn, base: &Path) -> R<(PathBuf, Value)> {
    let n = ns(m.total);
    let mut rng = Rng::new(m.seed);
    let mut voice = vec![0f32; n];
    if let Some(v) = m.voice {
        let a = load_audio(v, true)?;
        let k = a.len().min(n);
        voice[..k].copy_from_slice(&a[..k]);
    }
    let mut ml = vec![0f32; n];
    let mut mr = vec![0f32; n];
    let mut music_kind = "none".to_string();
    let mut beat_s = None;
    if let Some((l, r, kind, beat)) = music_track(m.music, m.total, m.seed, &m.key_times, m.page_bpm, base)? {
        music_kind = kind;
        beat_s = beat;
        // ducking: ~20 dB sob a voz, +4 dB nas pausas (ataque 60 ms, soltura 350 ms)
        let hop = ns(0.01);
        let nf = (n / hop).max(1);
        let active: Vec<f64> = (0..nf)
            .map(|f| {
                let seg = &voice[f * hop..((f + 1) * hop).min(n)];
                let rms = (seg.iter().map(|x| (*x as f64).powi(2)).sum::<f64>() / seg.len().max(1) as f64 + 1e-12).sqrt();
                if 20.0 * rms.log10() > -42.0 { 1.0 } else { 0.0 }
            })
            .collect();
        let hold = 18;
        let mut act = active.clone();
        for k in 1..=hold {
            for i in 0..nf {
                if i + k < nf {
                    act[i] = act[i].max(active[i + k]);
                }
                if i >= k {
                    act[i] = act[i].max(active[i - k]);
                }
            }
        }
        let target: Vec<f64> = act.iter().map(|a| if m.voice.is_some() && *a > 0.0 { 0.0 } else { 4.0 }).collect();
        let mut g = vec![0.0; nf];
        g[0] = target[0];
        for k in 1..nf {
            let c = if target[k] < g[k - 1] { 0.01 / 0.06 } else { 0.01 / 0.35 };
            g[k] = g[k - 1] + (target[k] - g[k - 1]) * f64::min(1.0, c);
        }
        let duck = |i: usize| -> f32 {
            let x = i as f64 / hop as f64;
            let a = (x.floor() as usize).min(nf - 1);
            let b = (a + 1).min(nf - 1);
            let fr = x - a as f64;
            10f64.powf((g[a] * (1.0 - fr) + g[b] * fr) / 20.0) as f32
        };
        // trilha a -36 LUFS (com o ducking por cima), como no motor Python
        let pk = peak(&l).max(peak(&r)).max(1e-9);
        let tmp = m.out_dir.join("_music_raw.wav");
        let nl: Vec<f32> = l.iter().map(|v| v / pk * 0.5).collect();
        let nr: Vec<f32> = r.iter().map(|v| v / pk * 0.5).collect();
        write_wav(&tmp, &nl, Some(&nr))?;
        let (i_m, _) = loudness(&tmp)?;
        let _ = std::fs::remove_file(&tmp);
        let gain = (10f64.powf((-36.0 - i_m) / 20.0) * 0.5 / pk as f64) as f32;
        for i in 0..n {
            let d = gain * duck(i);
            ml[i] = l[i] * d;
            mr[i] = r[i] * d;
        }
        let f = if m.looped { 0 } else { ns(0.5).min(n / 4) };
        for i in 0..f {
            let a = i as f32 / f as f32;
            ml[i] *= a;
            mr[i] *= a;
            ml[n - 1 - i] *= a;
            mr[n - 1 - i] *= a;
        }
    }
    // efeitos
    let mut fx = vec![0f32; n];
    let mut used = vec![];
    let mut synthetic = 0;
    if m.sfx {
        let lib = library();
        let mut last: HashMap<String, PathBuf> = HashMap::new();
        let mut ev = m.events.clone();
        ev.sort_by(|a, b| a.0.partial_cmp(&b.0).unwrap());
        for (t, kind) in ev {
            let files = lib.get(&kind).cloned().unwrap_or_default();
            let (y, off, pk, src) = if !files.is_empty() {
                let choices: Vec<&PathBuf> = files.iter().filter(|f| Some(*f) != last.get(&kind)).collect();
                let choices = if choices.is_empty() { files.iter().collect() } else { choices };
                let mut r2 = Rng::new((t * 1000.0) as u64 + m.seed);
                let p = choices[r2.pick(choices.len())].clone();
                last.insert(kind.clone(), p.clone());
                let y = load_audio(&p, true)?;
                let off = if kind == "whoosh" { 0.25 } else { 0.0 };
                let pk = match kind.as_str() { "whoosh" => 0.06, "impact" | "glass" => 0.16, _ => 0.1 };
                (y, off, pk, p.file_name().unwrap_or_default().to_string_lossy().to_string())
            } else {
                let Some((y, off, pk)) = synth(&kind, &mut rng) else { continue };
                synthetic += 1;
                (y, off, pk, "generated".to_string())
            };
            let p = peak(&y).max(1e-9);
            let i0 = ((t - off) * SR) as i64;
            let skip = if i0 < 0 { (-i0) as usize } else { 0 };
            let i0 = i0.max(0) as usize;
            if i0 < n && skip < y.len() {
                let k = (y.len() - skip).min(n - i0);
                for j in 0..k {
                    fx[i0 + j] += y[skip + j] / p * pk;
                }
                used.push(json!({"t": (t * 1000.0).round() / 1000.0, "kind": kind, "source": src}));
            }
        }
    }
    let (mut l, mut r) = (ml, mr);
    for i in 0..n {
        l[i] = (l[i] + voice[i] + fx[i]) * 0.7;
        r[i] = (r[i] + voice[i] + fx[i]) * 0.7;
    }
    let raw = m.out_dir.join("_mix_raw.wav");
    write_wav(&raw, &l, Some(&r))?;
    let out = m.out_dir.join("mix.wav");
    let normalized = m.voice.is_some() || music_kind != "none";
    if normalized {
        let r = loudnorm_2pass(&raw, &out, -16.0, -1.5, "alimiter=limit=0.84:level=false");
        let _ = std::fs::remove_file(&raw);
        r?;
    } else {
        std::fs::rename(&raw, &out).map_err(e("mix"))?;
    }
    let (i, tp) = if normalized { loudness(&out).map(|(a, b)| (Some(a), Some(b)))? } else { (None, None) };
    Ok((out, json!({"music": music_kind, "beat_s": beat_s, "sfx_count": used.len(), "sfx_generated": synthetic, "sfx": used,
        "mix_lufs": i, "mix_true_peak_db": tp})))
}

/// Uma trilha sozinha, normalizada a -16 LUFS, para ouvir antes de escolher (wav ou mp3).
pub fn preview(style: &str, total: f64, seed: u64, keys: &[f64], out: &Path) -> R<Value> {
    let dir = out.parent().unwrap_or(Path::new("."));
    std::fs::create_dir_all(dir).ok();
    let Some((l, r, kind, beat)) = music_track(style, total, seed, keys, None, dir)? else { crate::bail!("sem trilha") };
    let raw = dir.join(format!("_{}_raw.wav", out.file_stem().unwrap_or_default().to_string_lossy()));
    write_wav(&raw, &l, Some(&r))?;
    let wav = out.with_extension("norm.wav");
    loudnorm_2pass(&raw, &wav, -16.0, -1.5, "alimiter=limit=0.84:level=false")?;
    let _ = std::fs::remove_file(&raw);
    if out.extension().and_then(|x| x.to_str()) == Some("mp3") {
        crate::util::run_ok(ffmpeg()?, &s(&["-v", "error", "-y", "-i", &wav.to_string_lossy(), "-c:a", "libmp3lame", "-b:a", "160k", &out.to_string_lossy()]))?;
        let _ = std::fs::remove_file(&wav);
    } else {
        std::fs::rename(&wav, out).map_err(e("prévia"))?;
    }
    let (i, tp) = loudness(out)?;
    Ok(json!({"arquivo": out, "trilha": kind, "batida_s": beat, "lufs": i, "pico_db": tp}))
}

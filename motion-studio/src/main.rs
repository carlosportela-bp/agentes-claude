//! motion-studio: o motor do Motion Studio em Rust. Uma página HTML (kit mv.js) vira vídeo quadro a quadro num
//! relógio virtual, com vários navegadores em paralelo (workers), trilhas procedurais e mix -16 LUFS.
mod audio;
mod cdp;
mod page;
mod render;
mod sheet;
mod util;
#[cfg(test)]
mod tests;

use audio::{mix, music};
use serde_json::{json, Value};
use std::collections::HashMap;
use std::path::{Path, PathBuf};
use std::time::Instant;
use util::{log, R};

const AJUDA: &str = r#"motion-studio — motor do Motion Studio (Rust)

USO
  motion-studio video  <pagina.html> [--nome reel] [--saida pasta] [--voz voz.wav] [--palavras p.json]
                       [--musica auto|<estilo>|arquivo|none] [--sfx auto|none] [--workers N] [--sem-720p] [--hash]
  motion-studio stills <pagina.html> [--tempos 1,2.5,4] [--saida folha.png] [--palavras p.json] [--workers N]
  motion-studio tiras  <pagina.html> [--cortes 2.4,5.8] [--saida tiras.png] [--palavras p.json] [--workers N]
  motion-studio info   <pagina.html> [--palavras p.json]
  motion-studio batidas <pagina.html> [--musica estilo]      cortes (window.CUTS) fora da grade da trilha
  motion-studio musicas [--emocao "texto do roteiro"]        lista as trilhas (ordenadas pela emoção)
  motion-studio musica <estilo> [--dur 30] [--saida x.mp3] [--seed 7] [--chaves 4,8]   prévia de uma trilha
  motion-studio compara <a.mp4> <b.mp4>                      PSNR quadro a quadro entre dois vídeos
  motion-studio guia                                          o guia de como escrever a página

--workers: quantos navegadores gravam ao mesmo tempo (padrão: metade dos núcleos lógicos, entre 2 e 8).
Saída: JSON no stdout; progresso no stderr. Variáveis: MOTION_STUDIO_DIR (pasta do motor), MOTION_STUDIO_CHROME,
MOTION_STUDIO_FFMPEG."#;

struct Args {
    pos: Vec<String>,
    opt: HashMap<String, String>,
    flags: Vec<String>,
}

fn parse(args: &[String]) -> Args {
    const FLAGS: &[&str] = &["--sem-720p", "--hash", "--quieto", "--sem-folha"];
    let mut a = Args { pos: vec![], opt: HashMap::new(), flags: vec![] };
    let mut i = 0;
    while i < args.len() {
        let x = &args[i];
        if let Some(k) = x.strip_prefix("--") {
            if let Some((k, v)) = k.split_once('=') {
                a.opt.insert(k.to_string(), v.to_string());
            } else if FLAGS.contains(&x.as_str()) || i + 1 >= args.len() {
                a.flags.push(k.to_string());
            } else {
                a.opt.insert(k.to_string(), args[i + 1].clone());
                i += 1;
            }
        } else {
            a.pos.push(x.clone());
        }
        i += 1;
    }
    a
}

impl Args {
    fn path(&self, k: &str) -> Option<PathBuf> {
        self.opt.get(k).map(PathBuf::from)
    }
    fn list(&self, k: &str) -> Option<Vec<f64>> {
        self.opt.get(k).map(|v| v.split([',', ' ', ';']).filter_map(|x| x.trim().parse().ok()).collect())
    }
    fn num(&self, k: &str) -> Option<f64> {
        self.opt.get(k).and_then(|v| v.parse().ok())
    }
    fn flag(&self, k: &str) -> bool {
        self.flags.iter().any(|f| f == k)
    }
    fn workers(&self) -> usize {
        self.num("workers").map(|n| n as usize).unwrap_or_else(|| (util::cores() / 2).clamp(2, 8)).max(1)
    }
    fn html(&self) -> R<PathBuf> {
        let p = PathBuf::from(self.pos.get(1).ok_or("falta a página HTML")?);
        if !p.is_file() {
            bail!("página não encontrada: {}", p.display());
        }
        Ok(std::fs::canonicalize(&p).map(|c| strip_unc(&c)).unwrap_or(p))
    }
}

fn strip_unc(p: &Path) -> PathBuf {
    let st = p.to_string_lossy();
    PathBuf::from(st.strip_prefix(r"\\?\").unwrap_or(&st).to_string())
}

fn rel(base: &Path, p: Option<PathBuf>) -> Option<PathBuf> {
    p.map(|p| if p.is_absolute() { p } else { base.join(p) })
}

fn f(v: &Value) -> Option<f64> {
    v.as_f64().or_else(|| v.as_str().and_then(|s| s.parse().ok()))
}

fn main() {
    let raw: Vec<String> = std::env::args().skip(1).collect();
    let a = parse(&raw);
    let _ = util::QUIET.set(a.flag("quieto"));
    let r = match a.pos.first().map(String::as_str) {
        Some("video") => cmd_video(&a),
        Some("stills") => cmd_stills(&a),
        Some("tiras") | Some("strips") => cmd_strips(&a),
        Some("info") => a.html().and_then(|h| render::page_info(&h, rel(h.parent().unwrap(), a.path("palavras")).as_deref())).map(|(i, c)| json!({"info": i, "console": c})),
        Some("musicas") => Ok(cmd_musicas(&a)),
        Some("musica") => cmd_musica(&a),
        Some("batidas") => cmd_batidas(&a),
        Some("compara") => match (a.pos.get(1), a.pos.get(2)) {
            (Some(x), Some(y)) => render::compare(Path::new(x), Path::new(y)),
            _ => Err("uso: motion-studio compara a.mp4 b.mp4".into()),
        },
        Some("guia") => {
            let src = std::fs::read_to_string(util::data_dir().join("motion_html_guide.py")).unwrap_or_default();
            let g = src.split("r\"\"\"").nth(1).and_then(|x| x.split("\"\"\"").next()).unwrap_or("guia não encontrado");
            println!("{g}");
            return;
        }
        Some("versao") | Some("--version") => Ok(json!({"versao": env!("CARGO_PKG_VERSION"), "dados": util::data_dir()})),
        _ => {
            println!("{AJUDA}");
            return;
        }
    };
    match r {
        Ok(v) => println!("{}", serde_json::to_string_pretty(&v).unwrap()),
        Err(err) => {
            println!("{}", serde_json::to_string_pretty(&json!({"erro": err})).unwrap());
            std::process::exit(1);
        }
    }
}

fn cmd_stills(a: &Args) -> R<Value> {
    let html = a.html()?;
    let base = html.parent().unwrap().to_path_buf();
    let words = rel(&base, a.path("palavras"));
    let times = match a.list("tempos") {
        Some(t) if !t.is_empty() => t,
        _ => {
            let (i, _) = render::page_info(&html, words.as_deref())?;
            let dur = f(&i["d"]).unwrap_or(15.0);
            (1..7).map(|k| (dur * k as f64 / 7.0 * 100.0).round() / 100.0).collect()
        }
    };
    let out = a.path("saida").unwrap_or_else(|| base.join(format!("{}_stills.png", html.file_stem().unwrap().to_string_lossy())));
    let t0 = Instant::now();
    let mut r = render::render_stills(&html, &times, &out, words.as_deref(), a.workers())?;
    r["contact_sheet"] = r["stills"].clone();
    r["tempo_s"] = json!((t0.elapsed().as_secs_f64() * 10.0).round() / 10.0);
    Ok(r)
}

fn cmd_strips(a: &Args) -> R<Value> {
    let html = a.html()?;
    let base = html.parent().unwrap().to_path_buf();
    let words = rel(&base, a.path("palavras"));
    let (info, _) = render::page_info(&html, words.as_deref())?;
    let cuts = a.list("cortes").filter(|c| !c.is_empty()).unwrap_or_else(|| info["cuts"].as_array().map(|v| v.iter().filter_map(f).collect()).unwrap_or_default());
    if cuts.is_empty() {
        bail!("Passe os tempos dos cortes (--cortes) ou ponha window.CUTS na página.");
    }
    let fps = f(&info["f"]).unwrap_or(30.0) as u32;
    let out = a.path("saida").unwrap_or_else(|| base.join(format!("{}_strips.png", html.file_stem().unwrap().to_string_lossy())));
    let t0 = Instant::now();
    let cuts: Vec<f64> = cuts.into_iter().take(10).collect();
    let mut r = render::render_strips(&html, &cuts, &out, fps, 0.3, words.as_deref(), a.workers())?;
    r["contact_sheet"] = r["strips"].clone();
    r["tempo_s"] = json!((t0.elapsed().as_secs_f64() * 10.0).round() / 10.0);
    Ok(r)
}

fn style_json(s: &music::Style) -> Value {
    json!({"id": s.id, "nome": s.nome, "bpm": s.bpm, "batida_s": (60.0 / s.bpm * 10000.0).round() / 10000.0, "emocao": s.emocao, "quando": s.quando})
}

fn cmd_musicas(a: &Args) -> Value {
    let mut out: Vec<Value> = if let Some(q) = a.opt.get("emocao") {
        music::rank(q).into_iter().map(|(s, sc)| { let mut v = style_json(s); v["pontos"] = json!(sc); v }).collect()
    } else {
        music::STYLES.iter().map(style_json).collect()
    };
    // arquivos licenciados que a pessoa colocou em musicas/
    let mut blocked = vec![];
    for d in mix::music_dirs() {
        if let Ok(rd) = std::fs::read_dir(&d) {
            for p in rd.flatten().map(|x| x.path()) {
                if matches!(p.extension().and_then(|x| x.to_str()), Some("mp3" | "wav" | "ogg" | "flac" | "m4a")) {
                    if mix::licensed(&p) {
                        out.push(json!({"id": p.file_name().unwrap().to_string_lossy(), "arquivo": p, "licenca": "registrada em LICENCAS.md"}));
                    } else {
                        blocked.push(p);
                    }
                }
            }
        }
    }
    json!({"trilhas": out, "bloqueadas_sem_licenca": blocked, "como_usar": "Na página: window.MUSIC = \"<id>\" e MV.bpm = <bpm> (cortes em múltiplos de batida_s). Ou --musica <id> no comando video."})
}

fn cmd_musica(a: &Args) -> R<Value> {
    let id = a.pos.get(1).ok_or("falta o estilo (veja motion-studio musicas)")?;
    let st = music::find(id).ok_or_else(|| format!("estilo '{id}' não existe"))?;
    let dur = a.num("dur").unwrap_or(30.0);
    let out = a.path("saida").unwrap_or_else(|| PathBuf::from(format!("trilha-{}.mp3", st.id)));
    let keys = a.list("chaves").unwrap_or_default();
    let t0 = Instant::now();
    let mut r = mix::preview(st.id, dur, a.num("seed").unwrap_or(7.0) as u64, &keys, &out)?;
    r["tempo_s"] = json!((t0.elapsed().as_secs_f64() * 10.0).round() / 10.0);
    Ok(r)
}

/// Cortes fora da grade de batidas (meia batida, tolerância de 1,5 quadro).
fn off_beat(cuts: &[f64], beat: f64, offset: f64, fps: f64) -> Vec<Value> {
    let half = beat / 2.0;
    cuts.iter()
        .filter_map(|c| {
            let k = ((c - offset) / half).round();
            let snap = offset + k * half;
            let d = (c - snap).abs() * fps;
            (d > 1.5).then(|| json!({"corte": c, "batida_mais_perto": (snap * 1000.0).round() / 1000.0, "quadros_fora": (d * 10.0).round() / 10.0}))
        })
        .collect()
}

fn cmd_batidas(a: &Args) -> R<Value> {
    let html = a.html()?;
    let (info, _) = render::page_info(&html, None)?;
    let spec = a.opt.get("musica").cloned().unwrap_or_else(|| info["music"].as_str().unwrap_or("auto").to_string());
    let id = spec.strip_prefix("auto:").unwrap_or(&spec);
    let st = if id == "auto" { f(&info["bpm"]).map(music::by_bpm).unwrap_or(music::find("energia").unwrap()) } else { music::find(id).ok_or("trilha de arquivo: sem grade conhecida")? };
    let cuts: Vec<f64> = info["cuts"].as_array().map(|v| v.iter().filter_map(f).collect()).unwrap_or_default();
    let fps = f(&info["f"]).unwrap_or(30.0);
    let beat = 60.0 / st.bpm;
    let page_bpm = f(&info["bpm"]);
    Ok(json!({"trilha": st.id, "bpm": st.bpm, "batida_s": beat, "mv_bpm_da_pagina": page_bpm,
        "aviso": if page_bpm.map(|b| (b - st.bpm).abs() > 0.01).unwrap_or(false) { json!(format!("MV.bpm da página ({}) diferente da trilha ({}): ponha MV.bpm = {}", page_bpm.unwrap(), st.bpm, st.bpm)) } else { Value::Null },
        "cortes": cuts, "fora_da_batida": off_beat(&cuts, beat, f(&info["beatOffset"]).unwrap_or(0.0), fps)}))
}

fn cmd_video(a: &Args) -> R<Value> {
    let t0 = Instant::now();
    let html = a.html()?;
    let base = html.parent().unwrap().to_path_buf();
    let voice = rel(&base, a.path("voz"));
    let words = rel(&base, a.path("palavras"));
    let out_dir = rel(&base, a.path("saida")).unwrap_or_else(|| base.clone());
    std::fs::create_dir_all(&out_dir).map_err(util::e("pasta de saída"))?;
    let name = util::safe_name(a.opt.get("nome").map(String::as_str).unwrap_or("reel"));
    log("lendo as cenas");
    let (info, _) = render::page_info(&html, words.as_deref())?;
    let fps = f(&info["f"]).unwrap_or(30.0).round().max(1.0) as u32;
    let dur = f(&info["d"]).unwrap_or(0.0);
    if dur <= 0.0 {
        bail!("A página precisa de window.DURATION (segundos).");
    }
    let blur = f(&info["blur"]).unwrap_or(1.0).round() as u32;
    let cues: Vec<&Value> = info["sfx"].as_array().map(|v| v.iter().filter(|c| f(&c[0]).map(|t| (0.0..dur).contains(&t)).unwrap_or(false)).collect()).unwrap_or_default();
    let events: Vec<(f64, String)> = cues.iter().map(|c| (f(&c[0]).unwrap(), c[1].as_str().unwrap_or("pop").to_string())).collect();
    let mut keys: Vec<f64> = cues.iter().filter(|c| c.get(2).map(|k| k.as_bool().unwrap_or(f(k).unwrap_or(0.0) != 0.0)).unwrap_or(false)).map(|c| f(&c[0]).unwrap()).collect();
    if keys.is_empty() {
        keys = events.iter().filter(|(_, k)| k == "impact" || k == "glass").map(|(t, _)| *t).collect();
        keys.sort_by(|x, y| x.partial_cmp(y).unwrap());
        keys.truncate(8);
    }
    let music_spec = a.opt.get("musica").cloned().unwrap_or_else(|| info["music"].as_str().unwrap_or("auto").to_string());
    let sfx_on = a.opt.get("sfx").map(|s| s != "none").unwrap_or(true);
    let page_bpm = f(&info["bpm"]);
    let looped = info["loop"].as_bool().unwrap_or(false);

    // o áudio é montado numa thread enquanto os workers gravam
    let (od, b2, vo) = (out_dir.clone(), base.clone(), voice.clone());
    let (ms, ev, ks) = (music_spec.clone(), events.clone(), keys.clone());
    let audio = std::thread::spawn(move || {
        let t = Instant::now();
        let r = mix::build_mix(&mix::MixIn { out_dir: &od, total: dur, voice: vo.as_deref(), music: &ms, page_bpm, events: ev, sfx: sfx_on, seed: 7, key_times: ks, looped }, &b2);
        (r, t.elapsed().as_secs_f64())
    });

    let video_only = out_dir.join(format!("{name}_video.mp4"));
    let job = render::VideoJob {
        html: &html,
        words: words.as_deref(),
        out_mp4: &video_only,
        duration: dur,
        fps,
        blur,
        workers: a.workers(),
        chunk_frames: a.num("pedaco").map(|x| x as usize).unwrap_or(0),
        hashes: a.flag("hash"),
    };
    let vr = render::render_video(&job);
    let (mix_r, audio_s) = audio.join().map_err(|_| "a thread de áudio caiu".to_string())?;
    let vr = vr?;
    let (mix_path, arep) = match mix_r {
        Ok(x) => x,
        Err(err) => {
            let _ = std::fs::remove_file(&video_only);
            return Err(err);
        }
    };
    log("juntando vídeo e áudio");
    let final_ = out_dir.join(format!("{name}.mp4"));
    let tmp = out_dir.join(format!("{name}_tmp.mp4"));
    let muxed = render::mux(&video_only, Some(&mix_path), dur, &tmp);
    let _ = std::fs::remove_file(&video_only);
    if let Err(err) = muxed {
        let _ = std::fs::remove_file(&tmp);
        return Err(err);
    }
    let pv = util::probe(&tmp);
    let v = pv["streams"].as_array().and_then(|s| s.iter().find(|x| x["codec_type"] == "video").cloned()).unwrap_or(json!({}));
    if !v.is_object() || v.get("codec_name").is_none() {
        bail!("o vídeo final não passou no ffprobe");
    }
    let _ = std::fs::remove_file(&final_);
    std::fs::rename(&tmp, &final_).map_err(util::e("renomear o vídeo final"))?;
    let (pw, ph) = page::page_size(&html);
    // folha de contato e 720p ao mesmo tempo
    let sheet_times: Vec<f64> = info["sheet"].as_array().map(|v| v.iter().filter_map(f).take(24).collect()).filter(|v: &Vec<f64>| !v.is_empty())
        .unwrap_or_else(|| (0..16).map(|k| ((dur - 0.05).min(dur * k as f64 / 16.0 + 0.6) * 100.0).round() / 100.0).collect());
    let sheet_png = out_dir.join(format!("{name}_sheet.png"));
    let (h2, w2, sp, wk) = (html.clone(), words.clone(), sheet_png.clone(), a.workers().min(4));
    let sheet_th = (!a.flag("sem-folha")).then(|| std::thread::spawn(move || render::render_stills(&h2, &sheet_times, &sp, w2.as_deref(), wk)));
    let small = if a.flag("sem-720p") { None } else { Some(render::make_720p(&final_, dur, pw, ph)?) };
    if let Some(th) = sheet_th {
        th.join().map_err(|_| "folha caiu".to_string())??;
    }
    let size_mb = std::fs::metadata(&final_).map(|m| m.len() as f64 / 1e6).unwrap_or(0.0);
    let cuts: Vec<f64> = info["cuts"].as_array().map(|v| v.iter().filter_map(f).collect()).unwrap_or_default();
    let off = arep["beat_s"].as_f64().map(|b| off_beat(&cuts, b, f(&info["beatOffset"]).unwrap_or(0.0), fps as f64)).unwrap_or_default();
    let mut out = json!({
        "video_path": final_, "size_mb": (size_mb * 10.0).round() / 10.0, "duration_s": dur,
        "video": format!("{} {} {}x{} {}", v["codec_name"].as_str().unwrap_or(""), v["profile"].as_str().unwrap_or(""), v["width"], v["height"], v["pix_fmt"].as_str().unwrap_or("")),
        "video_720p": small, "audio": arep, "contact_sheet": if a.flag("sem-folha") { Value::Null } else { json!(sheet_png) },
        "page_console": vr.console, "single_frame_pops_at_s": vr.pops.iter().take(20).collect::<Vec<_>>(),
        "cuts_off_beat": off,
        "checks": {"no_single_frame_pops": vr.pops.is_empty(), "fits_instagram_reels_90s": dur <= 90.0 && size_mb < 4000.0, "fits_web_page_36mb": size_mb < 36.0, "fits_whatsapp_16mb": size_mb < 16.0},
        "workers": vr.workers, "frames": vr.frames, "motion_blur": blur,
        "tempos_s": {"captura_e_codificacao": (vr.capture_s * 10.0).round() / 10.0, "audio_em_paralelo": (audio_s * 10.0).round() / 10.0},
        "render_time_s": (t0.elapsed().as_secs_f64() * 10.0).round() / 10.0,
    });
    if a.flag("hash") {
        out["frame_hashes"] = json!(vr.frame_hashes.iter().map(|h| format!("{h:016x}")).collect::<Vec<_>>());
    }
    Ok(out)
}

//! Caminhos (dados do motor, ffmpeg, navegador), execução de processos e helpers do ffmpeg.
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::OnceLock;

pub type R<T> = Result<T, String>;

#[macro_export]
macro_rules! bail {
    ($($a:tt)*) => { return Err(format!($($a)*)) };
}

pub fn e<E: std::fmt::Display>(ctx: &str) -> impl FnOnce(E) -> String + '_ {
    move |err| format!("{ctx}: {err}")
}

pub static QUIET: OnceLock<bool> = OnceLock::new();

pub fn log(msg: &str) {
    if !*QUIET.get().unwrap_or(&false) {
        eprintln!("[motion-studio] {msg}");
    }
}

/// Esconde a janela de console dos processos filhos no Windows.
pub fn cmd(program: &Path) -> Command {
    #[allow(unused_mut)]
    let mut c = Command::new(program);
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        c.creation_flags(0x0800_0000); // CREATE_NO_WINDOW
    }
    c
}

pub struct Out {
    pub code: i32,
    pub stdout: Vec<u8>,
    pub stderr: String,
}

pub fn run(program: &Path, args: &[String]) -> R<Out> {
    let o = cmd(program)
        .args(args)
        .stdin(Stdio::null())
        .output()
        .map_err(e(&format!("não consegui rodar {}", program.display())))?;
    Ok(Out {
        code: o.status.code().unwrap_or(-1),
        stdout: o.stdout,
        stderr: String::from_utf8_lossy(&o.stderr).into_owned(),
    })
}

pub fn run_ok(program: &Path, args: &[String]) -> R<Out> {
    let o = run(program, args)?;
    if o.code != 0 {
        let tail: String = o.stderr.chars().rev().take(1200).collect::<Vec<_>>().into_iter().rev().collect();
        bail!("{} falhou: {}", program.file_name().unwrap_or_default().to_string_lossy(), tail);
    }
    Ok(o)
}

pub fn s<T: AsRef<str>>(v: &[T]) -> Vec<String> {
    v.iter().map(|x| x.as_ref().to_string()).collect()
}

pub fn home() -> PathBuf {
    std::env::var_os(if cfg!(windows) { "USERPROFILE" } else { "HOME" })
        .map(PathBuf::from)
        .unwrap_or_else(|| PathBuf::from("."))
}

/// Pasta com mv.js, fonts/, icons-svg/, sfx/ e musicas/. Ordem: MOTION_STUDIO_DIR, pasta do binário e as de cima,
/// ~/.claude/motor-motion-studio e, em desenvolvimento, o motor ao lado do crate.
pub fn data_dir() -> &'static Path {
    static D: OnceLock<PathBuf> = OnceLock::new();
    D.get_or_init(|| {
        let ok = |p: &Path| p.join("mv.js").is_file();
        if let Some(p) = std::env::var_os("MOTION_STUDIO_DIR").map(PathBuf::from) {
            if ok(&p) {
                return p;
            }
        }
        if let Ok(exe) = std::env::current_exe() {
            let mut d = exe.parent().map(Path::to_path_buf);
            for _ in 0..4 {
                if let Some(p) = d.clone() {
                    if ok(&p) {
                        return p;
                    }
                    let m = p.join("motor-motion-studio");
                    if ok(&m) {
                        return m;
                    }
                    d = p.parent().map(Path::to_path_buf);
                }
            }
        }
        let h = home().join(".claude").join("motor-motion-studio");
        if ok(&h) {
            return h;
        }
        let dev = Path::new(env!("CARGO_MANIFEST_DIR")).join("..").join("motor-motion-studio");
        dev.canonicalize().unwrap_or(dev)
    })
}

fn which(name: &str) -> Option<PathBuf> {
    let exe = if cfg!(windows) { format!("{name}.exe") } else { name.to_string() };
    let path = std::env::var_os("PATH")?;
    std::env::split_paths(&path).map(|d| d.join(&exe)).find(|p| p.is_file())
}

pub fn ffmpeg() -> R<&'static Path> {
    static F: OnceLock<Option<PathBuf>> = OnceLock::new();
    F.get_or_init(|| {
        let exe = if cfg!(windows) { "ffmpeg.exe" } else { "ffmpeg" };
        if let Some(p) = std::env::var_os("MOTION_STUDIO_FFMPEG").map(PathBuf::from) {
            if p.is_file() {
                return Some(p);
            }
        }
        let b = data_dir().join("bin").join(exe);
        if b.is_file() {
            return Some(b);
        }
        which("ffmpeg")
    })
    .as_deref()
    .ok_or_else(|| "ffmpeg não encontrado. Instale o ffmpeg (Windows: winget install Gyan.FFmpeg; Mac: brew install ffmpeg) ou rode o instalador.".to_string())
}

/// Navegador para gravar: MOTION_STUDIO_CHROME, o Chromium "headless shell" do Playwright (o mesmo que o motor
/// Python usa), o Chromium do Playwright, Chrome e Edge.
pub fn chrome() -> R<PathBuf> {
    if let Some(p) = std::env::var_os("MOTION_STUDIO_CHROME").map(PathBuf::from) {
        if p.is_file() {
            return Ok(p);
        }
    }
    let mut cands: Vec<PathBuf> = vec![];
    let pw = if cfg!(windows) {
        std::env::var_os("LOCALAPPDATA").map(PathBuf::from).unwrap_or_default().join("ms-playwright")
    } else if cfg!(target_os = "macos") {
        home().join("Library/Caches/ms-playwright")
    } else {
        home().join(".cache/ms-playwright")
    };
    let pw = std::env::var_os("PLAYWRIGHT_BROWSERS_PATH").map(PathBuf::from).unwrap_or(pw);
    if let Ok(rd) = std::fs::read_dir(&pw) {
        let mut dirs: Vec<PathBuf> = rd.flatten().map(|d| d.path()).collect();
        dirs.sort();
        dirs.reverse(); // versão mais nova primeiro
        for pref in ["chromium_headless_shell-", "chromium-"] {
            for d in &dirs {
                let n = d.file_name().unwrap_or_default().to_string_lossy().to_string();
                if !n.starts_with(pref) {
                    continue;
                }
                let subs: &[&str] = if cfg!(windows) {
                    &["chrome-headless-shell-win64/chrome-headless-shell.exe", "chrome-win64/chrome.exe", "chrome-win/chrome.exe"]
                } else if cfg!(target_os = "macos") {
                    &[
                        "chrome-headless-shell-mac-arm64/chrome-headless-shell",
                        "chrome-headless-shell-mac-x64/chrome-headless-shell",
                        "chrome-mac-arm64/Chromium.app/Contents/MacOS/Chromium",
                        "chrome-mac/Chromium.app/Contents/MacOS/Chromium",
                        "chrome-mac-x64/Chromium.app/Contents/MacOS/Chromium",
                    ]
                } else {
                    &["chrome-headless-shell-linux64/chrome-headless-shell", "chrome-linux/chrome", "chrome-linux64/chrome"]
                };
                for sub in subs {
                    cands.push(d.join(sub));
                }
            }
        }
    }
    if cfg!(windows) {
        for base in ["ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"] {
            if let Some(b) = std::env::var_os(base).map(PathBuf::from) {
                cands.push(b.join("Google/Chrome/Application/chrome.exe"));
                cands.push(b.join("Microsoft/Edge/Application/msedge.exe"));
            }
        }
    } else if cfg!(target_os = "macos") {
        cands.push("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome".into());
        cands.push("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge".into());
        cands.push("/Applications/Chromium.app/Contents/MacOS/Chromium".into());
    } else {
        for n in ["google-chrome", "chromium", "chromium-browser", "microsoft-edge"] {
            if let Some(p) = which(n) {
                cands.push(p);
            }
        }
    }
    cands
        .into_iter()
        .find(|p| p.is_file())
        .ok_or_else(|| "Nenhum navegador encontrado. Instale o Google Chrome ou rode: python -m playwright install chromium-headless-shell".into())
}

/// libx264 quando existe; senão o codificador do sistema (Media Foundation / VideoToolbox).
pub fn h264_encoder() -> R<&'static str> {
    static E: OnceLock<Option<&'static str>> = OnceLock::new();
    let r = E.get_or_init(|| {
        let o = run(ffmpeg().ok()?, &s(&["-hide_banner", "-encoders"])).ok()?;
        let txt = String::from_utf8_lossy(&o.stdout).to_string();
        ["libx264", "h264_mf", "h264_videotoolbox"].into_iter().find(|e| txt.contains(&format!(" {e} ")))
    });
    r.ok_or_else(|| "Nenhum codificador H.264 no ffmpeg.".to_string())
}

/// Mesmo perfil do motor Python: H.264 High 4.0, yuv420p, bt709, GOP 60.
pub fn video_args(bitrate: &str, threads: Option<usize>) -> R<Vec<String>> {
    let enc = h264_encoder()?;
    let mut a = s(&["-c:v", enc]);
    match enc {
        "libx264" => a.extend(s(&[
            "-preset", "medium", "-profile:v", "high", "-level:v", "4.0", "-b:v", bitrate, "-maxrate", "8M", "-bufsize", "16M",
        ])),
        "h264_mf" => a.extend(s(&["-b:v", bitrate, "-profile:v", "high", "-rate_control", "cbr"])),
        _ => a.extend(s(&["-b:v", bitrate, "-profile:v", "high"])),
    }
    if let (Some(t), "libx264") = (threads, enc) {
        a.extend(s(&["-threads", &t.to_string()]));
    }
    a.extend(s(&["-pix_fmt", "yuv420p", "-g", "60", "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709"]));
    Ok(a)
}

pub const COLOR_VF: &str =
    "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv";

/// (LUFS integrado, pico real dBTP)
pub fn loudness(path: &Path) -> R<(f64, f64)> {
    let o = run_ok(ffmpeg()?, &s(&["-hide_banner", "-nostats", "-i", &path.to_string_lossy(), "-af", "ebur128=peak=true", "-f", "null", "-"]))?;
    let st = &o.stderr[o.stderr.rfind("Summary").unwrap_or(0)..];
    let grab = |key: &str, unit: &str| -> Option<f64> {
        let i = st.find(key)? + key.len();
        let rest = &st[i..];
        let j = rest.find(unit)?;
        rest[..j].trim().parse().ok()
    };
    match (grab("I:", "LUFS"), grab("Peak:", "dBFS")) {
        (Some(i), Some(p)) => Ok((i, p)),
        _ => Err("não consegui medir a loudness".into()),
    }
}

/// loudnorm em 2 passadas (linear), como o motor Python; `after` entra depois (ex.: limitador).
pub fn loudnorm_2pass(src: &Path, dst: &Path, target: f64, tp: f64, after: &str) -> R<()> {
    let ff = ffmpeg()?;
    let o = run_ok(
        ff,
        &s(&["-hide_banner", "-nostats", "-y", "-i", &src.to_string_lossy(), "-af",
            &format!("loudnorm=I={target}:TP={tp}:LRA=11:print_format=json"), "-f", "null", "-"]),
    )?;
    let i0 = o.stderr.rfind('{').ok_or("loudnorm sem medida")?;
    let i1 = o.stderr[i0..].find('}').ok_or("loudnorm sem medida")? + i0 + 1;
    let m: serde_json::Value = serde_json::from_str(&o.stderr[i0..i1]).map_err(e("loudnorm json"))?;
    let g = |k: &str| m[k].as_str().unwrap_or("0").to_string();
    let mut af = format!(
        "loudnorm=I={target}:TP={tp}:LRA=11:measured_I={}:measured_TP={}:measured_LRA={}:measured_thresh={}:offset={}:linear=true",
        g("input_i"), g("input_tp"), g("input_lra"), g("input_thresh"), g("target_offset")
    );
    if !after.is_empty() {
        af.push(',');
        af.push_str(after);
    }
    run_ok(ff, &s(&["-v", "error", "-y", "-i", &src.to_string_lossy(), "-af", &af, "-ar", "48000", "-c:a", "pcm_s16le", &dst.to_string_lossy()]))?;
    Ok(())
}

pub fn probe(path: &Path) -> serde_json::Value {
    let fp = ffmpeg().ok().and_then(|f| {
        let p = f.with_file_name(if cfg!(windows) { "ffprobe.exe" } else { "ffprobe" });
        if p.is_file() { Some(p) } else { which("ffprobe") }
    });
    if let Some(fp) = fp {
        if let Ok(o) = run(&fp, &s(&["-v", "error", "-show_entries",
            "stream=codec_type,codec_name,profile,level,width,height,pix_fmt,r_frame_rate,color_primaries,color_space,sample_rate,channels:format=duration,size",
            "-of", "json", &path.to_string_lossy()]))
        {
            if let Ok(v) = serde_json::from_slice(&o.stdout) {
                return v;
            }
        }
    }
    serde_json::json!({})
}

pub fn safe_name(x: &str) -> String {
    let mut out = String::new();
    let mut dash = false;
    for c in x.chars() {
        if c.is_ascii_alphanumeric() || "._-".contains(c) {
            out.push(c);
            dash = false;
        } else if !dash {
            out.push('-');
            dash = true;
        }
    }
    let t = out.trim_matches('-').to_string();
    if t.is_empty() { "reel".into() } else { t }
}

pub fn file_url(p: &Path) -> String {
    let a = std::fs::canonicalize(p).unwrap_or_else(|_| p.to_path_buf());
    let mut st = a.to_string_lossy().replace('\\', "/");
    if let Some(x) = st.strip_prefix("//?/") {
        st = x.to_string();
    }
    let st = st.trim_start_matches('/');
    let enc: String = st
        .chars()
        .map(|c| match c {
            ' ' => "%20".to_string(),
            '#' => "%23".to_string(),
            '%' => "%25".to_string(),
            '?' => "%3F".to_string(),
            _ => c.to_string(),
        })
        .collect();
    format!("file:///{enc}")
}

pub fn cores() -> usize {
    std::thread::available_parallelism().map(|n| n.get()).unwrap_or(4)
}

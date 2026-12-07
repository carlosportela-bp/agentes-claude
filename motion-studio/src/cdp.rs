//! Cliente mínimo do Chrome DevTools Protocol: abre um Chrome headless próprio (um por worker) e fala com ele por
//! WebSocket, de forma síncrona. Só o que o motor usa: comandos com resposta, eventos de console e de carga.
use crate::util::{chrome, cmd, e, log, R};
use serde_json::{json, Value};
use std::io::ErrorKind;
use std::net::TcpStream;
use std::path::PathBuf;
use std::process::{Child, Stdio};
use std::time::{Duration, Instant};
use tungstenite::{client, Message, WebSocket};

pub struct Browser {
    child: Child,
    profile: PathBuf,
    ws: WebSocket<TcpStream>,
    next_id: u64,
    session: Option<String>,
    pub console: Vec<String>,
    loaded: bool,
}

/// As mesmas opções que o Playwright usa (mais as do motor Python), para o quadro sair igual.
const ARGS: &[&str] = &[
    "--headless",
    "--disable-gpu-vsync",
    "--force-color-profile=srgb",
    "--hide-scrollbars",
    "--mute-audio",
    "--disable-field-trial-config",
    "--disable-background-networking",
    "--disable-background-timer-throttling",
    "--disable-backgrounding-occluded-windows",
    "--disable-back-forward-cache",
    "--disable-breakpad",
    "--disable-client-side-phishing-detection",
    "--disable-component-extensions-with-background-pages",
    "--disable-component-update",
    "--no-default-browser-check",
    "--disable-default-apps",
    "--disable-dev-shm-usage",
    "--disable-extensions",
    "--disable-hang-monitor",
    "--disable-ipc-flooding-protection",
    "--disable-popup-blocking",
    "--disable-prompt-on-repost",
    "--disable-renderer-backgrounding",
    "--disable-search-engine-choice-screen",
    "--metrics-recording-only",
    "--no-first-run",
    "--password-store=basic",
    "--use-mock-keychain",
    "--no-service-autorun",
    "--allow-file-access-from-files",
    "--blink-settings=primaryHoverType=2,availableHoverTypes=2,primaryPointerType=4,availablePointerTypes=4",
];

impl Browser {
    pub fn launch(w: u32, h: u32) -> R<Browser> {
        let exe = chrome()?;
        let profile = std::env::temp_dir().join(format!(
            "motion-studio-{}-{}",
            std::process::id(),
            std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).unwrap().as_nanos()
        ));
        std::fs::create_dir_all(&profile).map_err(e("perfil temporário"))?;
        let mut c = cmd(&exe);
        c.args(ARGS)
            .arg(format!("--window-size={w},{h}"))
            .arg("--remote-debugging-port=0")
            .arg(format!("--user-data-dir={}", profile.display()))
            .arg("about:blank")
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null());
        let mut child = c.spawn().map_err(e(&format!("não abri o navegador {}", exe.display())))?;
        let connect = || -> R<(WebSocket<TcpStream>, u16, String)> {
            let port_file = profile.join("DevToolsActivePort");
            let t0 = Instant::now();
            let (port, path) = loop {
                if let Ok(txt) = std::fs::read_to_string(&port_file) {
                    let mut l = txt.lines();
                    if let (Some(p), Some(pa)) = (l.next(), l.next()) {
                        if let Ok(p) = p.trim().parse::<u16>() {
                            break (p, pa.trim().to_string());
                        }
                    }
                }
                if t0.elapsed() > Duration::from_secs(30) {
                    return Err(format!("o navegador {} não respondeu em 30 s", exe.display()));
                }
                std::thread::sleep(Duration::from_millis(30));
            };
            let stream = TcpStream::connect(("127.0.0.1", port)).map_err(e("conexão com o navegador"))?;
            stream.set_nodelay(true).ok();
            let (ws, _) = client(format!("ws://127.0.0.1:{port}{path}"), stream).map_err(e("websocket do navegador"))?;
            Ok((ws, port, path))
        };
        let ws = match connect() {
            Ok((ws, ..)) => ws,
            Err(err) => {
                kill_tree(&mut child);
                let _ = std::fs::remove_dir_all(&profile);
                return Err(err);
            }
        };
        // daqui em diante o Drop do Browser fecha o navegador e apaga o perfil, mesmo se der erro
        let mut b = Browser { child, profile, ws, next_id: 0, session: None, console: vec![], loaded: false };
        let t = b.call("Target.createTarget", json!({"url": "about:blank"}))?;
        let tid = t["targetId"].as_str().ok_or("sem targetId")?.to_string();
        let a = b.call("Target.attachToTarget", json!({"targetId": tid, "flatten": true}))?;
        b.session = Some(a["sessionId"].as_str().ok_or("sem sessionId")?.to_string());
        Ok(b)
    }

    fn handle_event(&mut self, v: &Value) {
        match v["method"].as_str().unwrap_or("") {
            "Page.loadEventFired" => self.loaded = true,
            "Runtime.consoleAPICalled" => {
                let ty = v["params"]["type"].as_str().unwrap_or("");
                if ty == "error" || ty == "warning" {
                    let txt: Vec<String> = v["params"]["args"]
                        .as_array()
                        .map(|a| {
                            a.iter()
                                .map(|x| {
                                    x["value"].as_str().map(str::to_string).unwrap_or_else(|| {
                                        x["description"].as_str().map(str::to_string).unwrap_or_else(|| x["value"].to_string())
                                    })
                                })
                                .collect()
                        })
                        .unwrap_or_default();
                    if self.console.len() < 60 {
                        self.console.push(format!("{}: {}", if ty == "warning" { "warning" } else { "error" }, txt.join(" ")));
                    }
                }
            }
            "Runtime.exceptionThrown" => {
                let d = &v["params"]["exceptionDetails"];
                let msg = d["exception"]["description"].as_str().or(d["text"].as_str()).unwrap_or("erro").to_string();
                if self.console.len() < 60 {
                    self.console.push(format!("pageerror: {}", msg.lines().next().unwrap_or("")));
                }
            }
            _ => {}
        }
    }

    fn read(&mut self, deadline: Instant) -> R<Option<Value>> {
        let left = deadline.saturating_duration_since(Instant::now()).max(Duration::from_millis(1));
        self.ws.get_mut().set_read_timeout(Some(left)).ok();
        match self.ws.read() {
            Ok(Message::Text(t)) => Ok(serde_json::from_str(&t).ok()),
            Ok(_) => Ok(None),
            Err(tungstenite::Error::Io(err)) if matches!(err.kind(), ErrorKind::WouldBlock | ErrorKind::TimedOut) => Ok(None),
            Err(err) => Err(format!("navegador caiu: {err}")),
        }
    }

    pub fn call(&mut self, method: &str, params: Value) -> R<Value> {
        self.call_t(method, params, Duration::from_secs(120))
    }

    pub fn call_t(&mut self, method: &str, params: Value, timeout: Duration) -> R<Value> {
        self.next_id += 1;
        let id = self.next_id;
        let mut msg = json!({"id": id, "method": method, "params": params});
        if let Some(s) = &self.session {
            msg["sessionId"] = json!(s);
        }
        self.ws.send(Message::Text(msg.to_string().into())).map_err(e("enviar ao navegador"))?;
        let deadline = Instant::now() + timeout;
        loop {
            if Instant::now() > deadline {
                return Err(format!("o navegador não respondeu a {method} em {} s", timeout.as_secs()));
            }
            let Some(v) = self.read(deadline)? else { continue };
            if v["id"].as_u64() == Some(id) {
                if let Some(err) = v.get("error") {
                    return Err(format!("{method}: {}", err["message"].as_str().unwrap_or("erro")));
                }
                return Ok(v["result"].clone());
            }
            if v.get("method").is_some() {
                self.handle_event(&v);
            }
        }
    }

    pub fn wait_load(&mut self, timeout: Duration) -> R<()> {
        let deadline = Instant::now() + timeout;
        while !self.loaded {
            if Instant::now() > deadline {
                log("aviso: a página não terminou de carregar a tempo; seguindo");
                return Ok(());
            }
            if let Some(v) = self.read(deadline)? {
                if v.get("method").is_some() {
                    self.handle_event(&v);
                }
            }
        }
        Ok(())
    }

    pub fn reset_load(&mut self) {
        self.loaded = false;
    }

    /// Avalia JS (esperando a Promise) e devolve o valor.
    pub fn eval(&mut self, expr: &str) -> R<Value> {
        let r = self.call("Runtime.evaluate", json!({"expression": expr, "awaitPromise": true, "returnByValue": true}))?;
        if let Some(ex) = r.get("exceptionDetails") {
            let msg = ex["exception"]["description"].as_str().or(ex["text"].as_str()).unwrap_or("erro de JS");
            return Err(format!("JS: {}", msg.lines().next().unwrap_or("")));
        }
        Ok(r["result"]["value"].clone())
    }
}

/// Fecha o navegador e os processos filhos dele (no Windows o kill só pega o principal).
fn kill_tree(child: &mut Child) {
    if let Ok(Some(_)) = child.try_wait() {
        return;
    }
    #[cfg(windows)]
    {
        let _ = cmd(std::path::Path::new("taskkill"))
            .args(["/T", "/F", "/PID", &child.id().to_string()])
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .status();
    }
    let _ = child.kill();
    let _ = child.wait();
}

impl Drop for Browser {
    fn drop(&mut self) {
        self.session = None; // Browser.close é comando do navegador, não da aba
        let _ = self.call_t("Browser.close", json!({}), Duration::from_secs(3));
        let _ = self.ws.close(None);
        kill_tree(&mut self.child);
        for _ in 0..20 {
            if std::fs::remove_dir_all(&self.profile).is_ok() || !self.profile.exists() {
                break;
            }
            std::thread::sleep(Duration::from_millis(50));
        }
    }
}

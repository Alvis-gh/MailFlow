use super::{config, show};
use serde_json::{json, Value};
use std::io::{BufRead, BufReader, Write};
use std::process::{Child, ChildStdout, Command, Stdio};
use std::sync::Mutex;
use tauri::{AppHandle, Manager, WebviewWindow};

pub struct Engine {
    child: Child,
    reader: BufReader<ChildStdout>,
}

pub static ENGINE: Mutex<Option<Engine>> = Mutex::new(None);
const FAILED: &str = "本地邮件组件未响应，请重新启动 MailFlow";

impl Drop for Engine {
    fn drop(&mut self) {
        self.child.stdin.take();
        let _ = self.child.wait();
    }
}

impl Engine {
    fn start(app: &AppHandle) -> Result<Self, String> {
        let path = std::env::current_exe()
            .map_err(|_| FAILED)?
            .with_file_name(format!("mailflow-engine{}", std::env::consts::EXE_SUFFIX));
        let mut cmd = Command::new(path);
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            cmd.creation_flags(0x08000000);
        }
        let mut child = cmd
            .arg(config(app).map_err(|_| FAILED)?.join("mail.sqlite"))
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .spawn()
            .map_err(|_| "无法启动本机邮件组件，请检查安装包")?;
        let reader = BufReader::new(child.stdout.take().ok_or(FAILED)?);
        Ok(Self { child, reader })
    }
    fn request(&mut self, path: &str, data: Value) -> Result<Value, String> {
        let input = self.child.stdin.as_mut().ok_or(FAILED)?;
        writeln!(input, "{}", json!({"path":path,"data":data})).map_err(|_| FAILED)?;
        input.flush().map_err(|_| FAILED)?;
        let mut response = String::new();
        self.reader.read_line(&mut response).map_err(|_| FAILED)?;
        serde_json::from_str(&response).map_err(|_| FAILED.to_string())
    }
}

const STORAGE_ERROR: &str = "无法使用系统凭据库，请解锁凭据库或取消勾选「记住密码」后重试";

fn credential(app: &AppHandle) -> Result<keyring::Entry, String> {
    keyring::Entry::new(&app.config().identifier, "local-unlock-v1")
        .map_err(|_| STORAGE_ERROR.to_owned())
}

fn remembered(app: &AppHandle) -> bool {
    config(app).is_ok_and(|dir| dir.join("remember-local").is_file())
}

fn forget(app: &AppHandle) -> Result<(), String> {
    if remembered(app) {
        std::fs::remove_file(config(app).map_err(|_| FAILED)?.join("remember-local"))
            .map_err(|_| "无法关闭自动解锁")?;
        match credential(app)?.delete_credential() {
            Ok(()) | Err(keyring::Error::NoEntry) => (),
            Err(_) => return Err("自动解锁已关闭，系统凭据库中的旧密钥未能删除".into()),
        }
    }
    Ok(())
}

pub fn active(app: &AppHandle) -> bool {
    config(app).is_ok_and(|dir| dir.join("local").exists())
}

#[tauri::command]
pub fn mode_info(window: WebviewWindow) -> Value {
    if window.label() != "setup" {
        return Value::Null;
    }
    let app = window.app_handle();
    json!({"version":app.package_info().version.to_string(),"local":active(app),"exists":config(app).is_ok_and(|p|p.join("mail.sqlite").exists()),
           "remembered":remembered(app),"running":app.get_webview_window("local").is_some()})
}

// Only send the exact configured HTTPS site's host-only session to our
// trusted subprocess. Do not expose HTTP-only cookies to either webview.
fn hub_session(app: &AppHandle) -> Value {
    let Some(site) = super::saved(app) else {
        return Value::Null;
    };
    let token = app
        .get_webview_window("mail")
        .and_then(|w| w.cookies_for_url(site.clone()).ok())
        .and_then(|cookies| {
            cookies.into_iter().find(|c| {
                c.name() == "__Host-hub"
                    && c.secure() == Some(true)
                    && c.http_only() == Some(true)
                    && c.path() == Some("/")
                    && c.domain()
                        .is_some_and(|domain| Some(domain) == site.host_str())
            })
        })
        .map(|cookie| cookie.value().to_owned());
    json!({"origin":site.origin().ascii_serialization(), "token":token})
}

pub fn refresh_session(app: &AppHandle) {
    let app = app.clone();
    std::thread::spawn(move || loop {
        std::thread::sleep(std::time::Duration::from_secs(30));
        if app.get_webview_window("local").is_some() {
            let session = hub_session(&app);
            if let Ok(mut guard) = ENGINE.try_lock() {
                if let Some(engine) = guard.as_mut() {
                    let _ = engine.request("_session", session);
                }
            }
        }
    });
}

#[tauri::command]
pub async fn local_api(window: WebviewWindow, path: String, data: Value) -> Result<Value, String> {
    if !(window.label() == "local" || window.label().starts_with("write-local-"))
        || matches!(path.as_str(), "unlock" | "_session")
    {
        return Err("仅限本地邮箱窗口".into());
    }
    tauri::async_runtime::spawn_blocking(move || {
        ENGINE
            .lock()
            .map_err(|_| FAILED)?
            .as_mut()
            .ok_or(FAILED)?
            .request(&path, data)
    })
    .await
    .map_err(|_| FAILED)?
}

pub fn check_write(app: &AppHandle) -> Result<(), String> {
    if app
        .webview_windows()
        .keys()
        .any(|k| k.starts_with("write-"))
    {
        return Err("请先关闭独立写信窗口".into());
    }
    Ok(())
}

#[tauri::command]
pub async fn start_local(
    window: WebviewWindow,
    password: String,
    create: bool,
    remember: bool,
    automatic: bool,
    background: bool,
) -> Result<(), String> {
    if window.label() != "setup" {
        return Err("请从本地设置连接".into());
    }
    let app = window.app_handle().clone();
    if app.get_webview_window("local").is_some() {
        return super::select_mode(&app, "local");
    }
    if background && !automatic {
        return Err(FAILED.into());
    }
    let h = app.clone();
    let engine = tauri::async_runtime::spawn_blocking(move || -> Result<Engine, String> {
        let mut data = if automatic {
            if create || !remembered(&h) {
                return Err("请手动解锁本机邮箱".into());
            }
            let cached = credential(&h)?
                .get_password()
                .map_err(|_| "无法读取解锁密钥，请输入本地密码")?;
            json!({"cached":cached})
        } else {
            json!({"password":password,"create":create,"remember":remember})
        };
        data["hub"] = hub_session(&h);
        let mut engine = Engine::start(&h)?;
        let r = engine.request("unlock", data)?;
        if r["value"] != true {
            return Err(r["error"].as_str().unwrap_or(FAILED).to_owned());
        }
        if !automatic {
            if remember {
                let entry = credential(&h)?;
                let marker = config(&h).map_err(|_| FAILED)?.join("remember-local");
                entry
                    .set_password(r["unlockKey"].as_str().ok_or(FAILED)?)
                    .map_err(|_| STORAGE_ERROR)?;
                if std::fs::write(marker, "1").is_err() {
                    let _ = entry.delete_credential();
                    return Err(FAILED.into());
                }
            } else {
                forget(&h)?;
            }
        }
        Ok(engine)
    })
    .await
    .map_err(|_| FAILED)??;
    *ENGINE.lock().map_err(|_| FAILED)? = Some(engine);
    if super::build_window(&app, None, "local").is_err() {
        stop(&app)?;
        return Err("无法打开本地邮箱".into());
    }
    if background && !active(&app) && app.get_webview_window("mail").is_some() {
        return Ok(());
    }
    super::select_mode(&app, "local")
}

pub fn stop(app: &AppHandle) -> Result<(), String> {
    if let Some(w) = app.get_webview_window("local") {
        w.destroy().map_err(|_| FAILED)?;
    }
    let old = ENGINE.lock().map_err(|_| FAILED)?.take();
    drop(old);
    Ok(())
}

#[tauri::command]
pub async fn lock_local(window: WebviewWindow) -> Result<(), String> {
    if window.label() != "local" {
        return Err(FAILED.into());
    }
    let app = window.app_handle().clone();
    if app
        .webview_windows()
        .keys()
        .any(|k| k.starts_with("write-local-"))
    {
        return Err("请先关闭本地写信窗口".into());
    }
    let result = tauri::async_runtime::spawn_blocking({
        let h = app.clone();
        move || forget(&h)
    })
    .await
    .map_err(|_| FAILED)?;
    stop(&app)?;
    if let Some(w) = app.get_webview_window("setup") {
        show(w.clone());
        if result.is_err() {
            let _ = w.eval("window.dispatchEvent(new Event('mailflow:forget-error'))");
        }
    }
    Ok(())
}

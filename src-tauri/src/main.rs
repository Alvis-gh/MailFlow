#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod local;
mod updates;
use std::{
    fs,
    path::PathBuf,
    sync::atomic::{AtomicBool, AtomicI64, Ordering},
};
use tauri::{
    menu::{CheckMenuItem, Menu, MenuItem},
    tray::TrayIconBuilder,
    webview::NewWindowResponse,
    AppHandle, Manager, Url, WebviewUrl, WebviewWindow, WebviewWindowBuilder, WindowEvent,
};
use tauri_plugin_autostart::ManagerExt;
use tauri_plugin_notification::NotificationExt;

fn site_url(value: &str) -> Result<Url, &'static str> {
    let value = value.trim();
    let raw = if value.contains("://") {
        value.to_owned()
    } else {
        format!("https://{value}")
    };
    let err = "请输入完整的 HTTPS 网站地址，不含路径、账号或参数";
    let url = Url::parse(&raw).map_err(|_| err)?;
    if url.scheme() != "https"
        || !url.domain().is_some_and(|host| {
            host.contains('.')
                && host
                    .bytes()
                    .all(|b| b.is_ascii_alphanumeric() || b == b'.' || b == b'-')
        })
        || url.host_str() == Some("tauri.localhost")
        || !url.username().is_empty()
        || url.password().is_some()
        || url.path() != "/"
        || url.query().is_some()
        || url.fragment().is_some()
        || raw.contains(['@', '\\'])
    {
        return Err(err);
    }
    Ok(url)
}

fn allowed(site: &Url, url: &Url) -> bool {
    url.scheme() == "https"
        && url.username().is_empty()
        && url.password().is_none()
        && (url.origin() == site.origin()
            || (url.port().is_none()
                && matches!(
                    url.host_str(),
                    Some(
                        "login.microsoftonline.com"
                            | "login.live.com"
                            | "account.live.com"
                            | "account.microsoft.com"
                    )
                )))
}

fn config(app: &AppHandle) -> tauri::Result<PathBuf> {
    let dir = app.path().app_config_dir()?;
    fs::create_dir_all(&dir)?;
    Ok(dir)
}

fn saved(app: &AppHandle) -> Option<Url> {
    site_url(&fs::read_to_string(config(app).ok()?.join("site")).ok()?).ok()
}

fn show(w: WebviewWindow) {
    if w.label() == "setup" {
        let _ = w.eval("window.dispatchEvent(new Event('mailflow:setup'))");
    }
    let _ = w.unminimize();
    let _ = w.show();
    let _ = w.set_focus();
}

fn current(app: &AppHandle) -> &'static str {
    if local::active(app) {
        "local"
    } else {
        "mail"
    }
}

fn restore(app: &AppHandle) {
    if let Some(w) = app
        .get_webview_window(current(app))
        .or_else(|| app.get_webview_window("setup"))
    {
        show(w);
    }
}

fn select_mode(app: &AppHandle, target: &str) -> Result<(), String> {
    let Some(w) = app.get_webview_window(target) else {
        let setup = app.get_webview_window("setup").ok_or("无法打开设置")?;
        show(setup.clone());
        let mode = if target == "local" { "local" } else { "server" };
        let _ = setup.eval(format!(
            "window.dispatchEvent(new CustomEvent('mailflow:choose',{{detail:'{mode}'}}))"
        ));
        return Ok(());
    };
    let marker = config(app).map_err(|_| "无法打开设置")?.join("local");
    if target == "local" {
        fs::write(marker, "1").map_err(|_| "无法保存模式")?;
    } else if marker.exists() {
        fs::remove_file(marker).map_err(|_| "无法保存模式")?;
    }
    show(w);
    for label in ["local", "mail", "setup"] {
        if label != target {
            if let Some(other) = app.get_webview_window(label) {
                let _ = other.hide();
            }
        }
    }
    Ok(())
}

fn switch_mode(app: &AppHandle, target: &'static str) {
    let h = app.clone();
    tauri::async_runtime::spawn(async move {
        if target == "mail" && h.get_webview_window("mail").is_none() {
            if let Some(site) = saved(&h) {
                let _ = mail_window(&h, site);
            }
        }
        if select_mode(&h, target).is_err() {
            restore(&h);
        }
    });
}

#[tauri::command]
fn saved_site(window: WebviewWindow) -> String {
    if window.label() != "setup" {
        return String::new();
    }
    saved(window.app_handle())
        .map(|s| s.origin().ascii_serialization())
        .unwrap_or_default()
}

#[tauri::command]
async fn connect(window: WebviewWindow, site: String) -> Result<(), String> {
    if window.label() != "setup" {
        return Err("请从本地设置连接".into());
    }
    let app = window.app_handle();
    let url = site_url(&site)?;
    let dir = config(app).map_err(|_| "无法打开本机设置")?;
    if let Some(mail) = app.get_webview_window("mail") {
        if saved(app).as_ref() == Some(&url) {
            return select_mode(app, "mail");
        }
        if app
            .webview_windows()
            .keys()
            .any(|k| k.starts_with("write-") && !k.starts_with("write-local-"))
        {
            return Err("请先关闭独立写信窗口".into());
        }
        mail.destroy().map_err(|_| "请退出后重试")?;
    }
    fs::write(dir.join("site"), url.as_str()).map_err(|_| "无法保存服务器地址")?;
    mail_window(app, url).map_err(|_| "无法打开邮箱，请检查地址后重试")?;
    select_mode(app, "mail")
}

static NOTIFY: AtomicBool = AtomicBool::new(false);
static TRAY: AtomicBool = AtomicBool::new(false);

fn mail_window(app: &AppHandle, site: Url) -> tauri::Result<()> {
    build_window(app, Some(site), "mail")
}

fn build_window(app: &AppHandle, site: Option<Url>, label: &str) -> tauri::Result<()> {
    let compose = label.starts_with("write-");
    let previous = AtomicI64::new(-1);
    let origin = site.as_ref().map(Url::origin);
    let (page, init) = if let Some(mut page) = site.clone() {
        if compose {
            page.set_fragment(Some("compose"));
        }
        let init = format!(
            "if(location.origin==='{}') window.__MAILFLOW_DESKTOP__=true;",
            page.origin().ascii_serialization()
        );
        (WebviewUrl::External(page), init)
    } else {
        (WebviewUrl::App("client/index.html".into()),format!("window.__MAILFLOW_DESKTOP__=true;window.__MAILFLOW_LOCAL__=true;window.__MAILFLOW_WRITE__={compose};"))
    };
    let h = app.clone();
    let is_local = site.is_none();
    let init = if compose {
        init
    } else {
        init + "\n" + include_str!("switch.js")
    };
    WebviewWindowBuilder::new(app, label, page)
        .visible(compose || label == current(app))
        .title("MailFlow")
        .inner_size(if compose { 860. } else { 1280. }, 820.)
        .min_inner_size(800., 560.)
        .center()
        .disable_drag_drop_handler()
        .initialization_script(init)
        .on_navigation(move |url| {
            if !compose && url.as_str() == "https://switch.mailflow.invalid/" {
                switch_mode(&h, if is_local { "mail" } else { "local" });
                return false;
            }
            match &site {
                Some(remote) => allowed(remote, url),
                None => local_page(url),
            }
        })
        .on_download(move |view, event| {
            use tauri::webview::DownloadEvent;
            match event {
                DownloadEvent::Requested { url, destination } => {
                    if url.scheme() != "blob" || origin.as_ref().is_some_and(|o| &url.origin() != o)
                    {
                        return false;
                    }
                    let Ok(folder) = view.app_handle().path().download_dir() else {
                        return false;
                    };
                    let Some(name) = destination.file_name().and_then(|s| s.to_str()) else {
                        return false;
                    };
                    if name.starts_with('.')
                        || name.contains([':', '/', '\\'])
                        || name.chars().any(char::is_control)
                    {
                        return false;
                    }
                    let file = folder.join(name);
                    if file.symlink_metadata().is_ok() {
                        return false;
                    }
                    *destination = file;
                    true
                }
                DownloadEvent::Finished { success, .. } => {
                    let _ = view.eval(if success {
                        "window.dispatchEvent(new Event('mailflow:saved'))"
                    } else {
                        "window.dispatchEvent(new Event('mailflow:failed'))"
                    });
                    true
                }
                _ => false,
            }
        })
        .on_new_window(|url, _| {
            if matches!(url.scheme(), "http" | "https")
                && url.host().is_some()
                && url.username().is_empty()
                && url.password().is_none()
            {
                let _ = open::that_detached(url.as_str());
            }
            NewWindowResponse::Deny
        })
        .on_document_title_changed(move |w, title| {
            if compose {
                return;
            }
            let Some(count) = title
                .strip_prefix("MailFlow · ")
                .and_then(|n| n.strip_suffix(" 封未读"))
                .and_then(|n| n.parse::<u32>().ok())
            else {
                return;
            };
            let count = i64::from(count);
            let old = previous.swap(count, Ordering::Relaxed);
            if old == count {
                return;
            }
            let _ = w.set_badge_count(Some(count));
            if let Some(icon) = w.app_handle().tray_by_id("main") {
                let _ = icon.set_tooltip(Some(&title));
            }
            if old >= 0
                && count > old
                && NOTIFY.load(Ordering::Relaxed)
                && !w.is_focused().unwrap_or(true)
            {
                let _ = w
                    .app_handle()
                    .notification()
                    .builder()
                    .title("MailFlow")
                    .body(format!("新增 {} 封未读邮件", count - old))
                    .show();
            }
        })
        .build()?;
    Ok(())
}

fn local_page(u: &Url) -> bool {
    if cfg!(windows) {
        u.scheme() == "http" && u.host_str() == Some("tauri.localhost") && u.port().is_none()
    } else {
        u.scheme() == "tauri" && u.host_str() == Some("localhost")
    }
}

fn tray(app: &AppHandle) -> tauri::Result<()> {
    let item =
        |id: &'static str, name: &'static str| MenuItem::with_id(app, id, name, true, None::<&str>);
    let launch = CheckMenuItem::with_id(
        app,
        "launch",
        "登录系统时启动",
        true,
        app.autolaunch().is_enabled().unwrap_or(false),
        None::<&str>,
    )?;
    let pref = config(app)?.join("notify");
    NOTIFY.store(pref.exists(), Ordering::Relaxed);
    let notify = CheckMenuItem::with_id(
        app,
        "notify",
        "未读增加时通知",
        true,
        pref.exists(),
        None::<&str>,
    )?;
    let menu = Menu::with_items(
        app,
        &[
            &item("show", "打开 MailFlow")?,
            &item("local", "本地独立模式")?,
            &item("mail", "服务器模式")?,
            &item("write", "新窗口写邮件")?,
            &item("web", "在浏览器打开")?,
            &item("reload", "刷新邮箱")?,
            &notify,
            &launch,
            &item("update", "检查更新…")?,
            &item("settings", "连接模式与设置")?,
            &item("quit", "退出 MailFlow")?,
        ],
    )?;
    TrayIconBuilder::with_id("main")
        .icon(app.default_window_icon().unwrap().clone())
        .tooltip("MailFlow")
        .menu(&menu)
        .show_menu_on_left_click(true)
        .on_menu_event(move |app, event| match event.id.as_ref() {
            "show" => restore(app),
            "local" => switch_mode(app, "local"),
            "mail" => switch_mode(app, "mail"),
            "write" => {
                static NEXT: AtomicI64 = AtomicI64::new(0);
                if local::active(app) && app.get_webview_window("local").is_some() {
                    let label = format!("write-local-{}", NEXT.fetch_add(1, Ordering::Relaxed));
                    let h = app.clone();
                    tauri::async_runtime::spawn(async move {
                        let _ = build_window(&h, None, &label);
                    });
                } else if let Some(site) = saved(app).filter(|_| !local::active(app)) {
                    let label = format!("write-{}", NEXT.fetch_add(1, Ordering::Relaxed));
                    let h = app.clone();
                    tauri::async_runtime::spawn(async move {
                        let _ = build_window(&h, Some(site), &label);
                    });
                } else {
                    restore(app);
                }
            }
            "web" => {
                if let Some(site) = saved(app).filter(|_| !local::active(app)) {
                    let _ = open::that_detached(site.as_str());
                }
            }
            "update" => {
                if let Some(w) = app.get_webview_window("setup") {
                    show(w.clone());
                    let _ = w.eval("window.dispatchEvent(new Event('mailflow:update'))");
                }
            }
            "settings" => {
                if let Some(w) = app.get_webview_window("setup") {
                    show(w);
                }
            }
            "reload" => {
                if let Some(w) = app
                    .get_webview_window("local")
                    .filter(|_| local::active(app))
                {
                    let _ = w.reload();
                    show(w);
                } else if let (Some(w), Some(site)) = (
                    app.get_webview_window("mail"),
                    saved(app).filter(|_| !local::active(app)),
                ) {
                    let _ = w.navigate(site);
                    show(w);
                }
            }
            "launch" => {
                let mgr = app.autolaunch();
                let _ = if launch.is_checked().unwrap_or(false) {
                    mgr.enable()
                } else {
                    mgr.disable()
                };
                let _ = launch.set_checked(mgr.is_enabled().unwrap_or(false));
            }
            "notify" => {
                if notify.is_checked().unwrap_or(false) {
                    let _ = fs::write(&pref, "1");
                } else {
                    let _ = fs::remove_file(&pref);
                }
                NOTIFY.store(pref.exists(), Ordering::Relaxed);
                let _ = notify.set_checked(pref.exists());
            }
            "quit" => app.exit(0),
            _ => {}
        })
        .build(app)?;
    Ok(())
}

fn main() {
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _, _| restore(app)))
        .plugin(tauri_plugin_updater::Builder::new().build())
        .plugin(tauri_plugin_autostart::Builder::new().build())
        .plugin(tauri_plugin_notification::init())
        .invoke_handler(tauri::generate_handler![
            saved_site,
            connect,
            local::mode_info,
            local::start_local,
            local::local_api,
            local::lock_local,
            updates::check_version,
            updates::install_version
        ])
        .setup(|app| {
            let h = app.handle();
            TRAY.store(tray(h).is_ok(), Ordering::Relaxed);
            local::refresh_session(h);
            let setup = WebviewWindowBuilder::new(h, "setup", WebviewUrl::App("index.html".into()))
                .title("MailFlow · 连接模式与设置")
                .inner_size(540., 750.)
                .min_inner_size(440., 590.)
                .center()
                .visible(false)
                .on_navigation(local_page)
                .on_new_window(|_, _| NewWindowResponse::Deny)
                .build()?;
            let server_ready = saved(h).is_some_and(|site| mail_window(h, site).is_ok());
            if local::active(h) || !server_ready {
                setup.show()?;
                setup.set_focus()?;
            }
            Ok(())
        })
        .on_window_event(|w, event| {
            if let WindowEvent::CloseRequested { api, .. } = event {
                if w.label().starts_with("write-") {
                    return;
                }
                if w.label() == "setup"
                    && (w.get_webview_window("mail").is_some()
                        || w.get_webview_window("local").is_some())
                {
                    api.prevent_close();
                    let _ = w.hide();
                    return;
                }
                if w.label() == "setup" || !TRAY.load(Ordering::Relaxed) {
                    w.app_handle().exit(0);
                } else {
                    api.prevent_close();
                    let _ = w.hide();
                }
            }
        })
        .build(tauri::generate_context!())
        .expect("MailFlow 启动失败");
    app.run(|_app, _event| {
        #[cfg(target_os = "macos")]
        if let tauri::RunEvent::Reopen { .. } = _event {
            restore(_app);
        }
    });
}

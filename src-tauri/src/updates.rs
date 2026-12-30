use crate::{local, show};
use serde_json::{json, Value};
use std::{
    sync::atomic::{AtomicBool, Ordering},
    time::Duration,
};
use tauri::{Manager, WebviewWindow};
use tauri_plugin_updater::{Update, UpdaterExt};

const FAILURE: &str = "暂时无法检查更新，请确认能访问 GitHub 后重试";
static INSTALLING: AtomicBool = AtomicBool::new(false);

async fn available(w: &WebviewWindow) -> Result<Option<Update>, String> {
    if w.label() != "setup" {
        return Err("请从本机设置检查更新".into());
    }
    let updater = w
        .app_handle()
        .updater_builder()
        .timeout(Duration::from_secs(18))
        .build()
        .map_err(|_| FAILURE)?;
    let result = updater.check().await.map_err(|_| FAILURE)?;
    if let Some(ref update) = result {
        let url = &update.download_url;
        if url.scheme() != "https"
            || url.host_str() != Some("github.com")
            || url.port().is_some()
            || !url.username().is_empty()
            || url.password().is_some()
            || !url.path().starts_with(&format!(
                "/Alvis-gh/MailFlow/releases/download/v{}/",
                update.version
            ))
        {
            return Err("更新地址不属于 MailFlow 的发布页面".into());
        }
    }
    Ok(result)
}

#[tauri::command]
pub async fn check_version(window: WebviewWindow) -> Result<Value, String> {
    if let Some(update) = available(&window).await? {
        // The setup UI is packaged with the app, never served by a configured mail hub.
        let _ = window.unminimize();
        let _ = window.show();
        return Ok(json!({"version":update.version,"notes":update.body.unwrap_or_default()}));
    }
    Ok(Value::Null)
}

struct Guard;
impl Drop for Guard {
    fn drop(&mut self) {
        INSTALLING.store(false, Ordering::Release);
    }
}

#[tauri::command]
pub async fn install_version(window: WebviewWindow, version: String) -> Result<(), String> {
    if INSTALLING.swap(true, Ordering::AcqRel) {
        return Err("更新正在进行中".into());
    }
    let _guard = Guard;
    let app = window.app_handle();
    local::check_write(app)?;
    let mut update = available(&window)
        .await?
        .filter(|u| u.version == version)
        .ok_or("版本已变更，请重新检查")?;
    update.timeout = Some(Duration::from_secs(300));
    let bytes = update
        .download(|_, _| {}, || {})
        .await
        .map_err(|_| "下载或签名验证失败，未安装更新")?;
    local::check_write(app)?;
    if app.get_webview_window("local").is_some() {
        local::stop(app)?;
        show(window.clone());
    }
    update
        .install(bytes)
        .map_err(|_| "安装失败，请检查安装位置和权限，或从发布页手动安装")?;
    app.restart()
}

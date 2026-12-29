#![windows_subsystem = "windows"]

mod supervisor;
use serde_json::{json, Value};
use supervisor::Supervisor;
use tauri::{Emitter, Manager, State};

fn run_id(id: &str) -> bool {
    id.len() == 32 && id.bytes().all(|c| c.is_ascii_hexdigit())
}

fn allowed(path: &str, post: bool) -> bool {
    if matches!(
        path,
        "/api/health" | "/api/templates" | "/api/default-connections"
    ) {
        return !post;
    }
    if path == "/api/runs" {
        return true;
    }
    if matches!(path, "/api/models" | "/api/runs/delete" | "/api/projects") {
        return post;
    }
    let Some(route) = path.strip_prefix("/api/runs/") else {
        return false;
    };
    if let Some((id, action)) = route.split_once('/') {
        return post
            && run_id(id)
            && matches!(
                action,
                "stop" | "pause" | "retry" | "resume" | "actor-pause" | "guidance"
            );
    }
    let (id, after) = route.split_once("?after=").unwrap_or((route, "0"));
    !post && run_id(id) && after.parse::<u64>().is_ok()
}

#[tauri::command]
async fn api(
    engine: State<'_, Supervisor>,
    path: String,
    body: Option<Value>,
) -> Result<Value, String> {
    if !allowed(&path, body.is_some()) {
        return Err("未知操作".into());
    }
    let endpoint = engine.endpoint()?;
    tauri::async_runtime::spawn_blocking(move || {
        let response = endpoint.send(&path, body)?;
        let status = response.status();
        let data: Value =
            serde_json::from_reader(response.into_reader()).map_err(|_| "服务响应无效")?;
        Ok(json!({"status":status, "data":data}))
    })
    .await
    .map_err(|e| e.to_string())?
}

#[tauri::command]
async fn save_artifact(
    engine: State<'_, Supervisor>,
    id: String,
    name: String,
) -> Result<(), String> {
    if !run_id(&id) || !matches!(name.as_str(), "paper.pdf" | "paper.tex") {
        return Err("无效文件".into());
    }
    let Some(path) = rfd::AsyncFileDialog::new()
        .set_file_name(&name)
        .save_file()
        .await
    else {
        return Ok(());
    };
    let response = engine
        .endpoint()?
        .send(&format!("/api/runs/{id}/files/{name}"), None)?;
    if response.status() != 200 {
        return Err("文件不可用".into());
    }
    let length = response
        .header("Content-Length")
        .and_then(|s| s.parse::<u64>().ok())
        .ok_or("缺少文件大小")?;
    save_copy(path.path(), response.into_reader(), length)
}

fn save_copy(
    path: &std::path::Path,
    mut source: impl std::io::Read,
    length: u64,
) -> Result<(), String> {
    let mut file = tempfile::NamedTempFile::new_in(path.parent().ok_or("无效路径")?)
        .map_err(|e| e.to_string())?;
    let copied = std::io::copy(&mut source, &mut file).map_err(|e| e.to_string())?;
    if copied != length {
        return Err("文件传输不完整".into());
    }
    file.as_file().sync_all().map_err(|e| e.to_string())?;
    file.persist(path).map_err(|e| e.to_string())?;
    Ok(())
}

#[test]
fn partial_copy_keeps_previous_artifact() {
    let dir = tempfile::tempdir().unwrap();
    let path = dir.path().join("paper.tex");
    std::fs::write(&path, b"old").unwrap();
    assert!(save_copy(&path, &b"cut"[..], 10).is_err());
    assert_eq!(std::fs::read(&path).unwrap(), b"old");
}

#[tauri::command]
async fn save_package(contents: String) -> Result<(), String> {
    let Some(path) = rfd::AsyncFileDialog::new()
        .set_file_name("Syzygy.json")
        .add_filter("Syzygy", &["json"])
        .save_file()
        .await
    else {
        return Ok(());
    };
    if path.path().extension().and_then(|s| s.to_str()) != Some("json") {
        return Err("请选择 JSON 文件".into());
    }
    save_copy(path.path(), contents.as_bytes(), contents.len() as u64)
}

#[tauri::command]
async fn import_runs(engine: State<'_, Supervisor>) -> Result<Value, String> {
    let Some(path) = rfd::AsyncFileDialog::new().pick_folder().await else {
        return Ok(Value::Null);
    };
    let response = engine
        .endpoint()?
        .send("/desktop/import", Some(json!({"source":path.path()})))?;
    response.into_json().map_err(|e| e.to_string())
}

#[tauri::command]
async fn reconnect(engine: State<'_, Supervisor>) -> Result<bool, String> {
    engine.restart_if_exited()
}

#[tauri::command]
async fn exit_app(
    app: tauri::AppHandle,
    engine: State<'_, Supervisor>,
    force: bool,
) -> Result<(), String> {
    if !force {
        engine.shutdown()?;
    }
    app.exit(0);
    Ok(())
}

fn main() {
    let result = tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _, _| {
            if let Some(window) = app.get_webview_window("main") {
                let _ = window.unminimize();
                let _ = window.set_focus();
            }
        }))
        .setup(|app| {
            let path = app.path().resource_dir()?.join("engine").join("engine.exe");
            app.manage(Supervisor::new(path).map_err(std::io::Error::other)?);
            Ok(())
        })
        .on_window_event(|window, event| {
            if let tauri::WindowEvent::CloseRequested { api, .. } = event {
                api.prevent_close();
                let _ = window.emit("close-request", ());
            }
        })
        .invoke_handler(tauri::generate_handler![
            api,
            save_artifact,
            save_package,
            import_runs,
            reconnect,
            exit_app
        ])
        .run(tauri::generate_context!());
    if let Err(error) = result {
        rfd::MessageDialog::new()
            .set_title("Syzygy")
            .set_description(error.to_string())
            .show();
    }
}

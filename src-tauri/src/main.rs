use std::sync::Mutex;

use tauri::{Manager, WindowEvent};
use tauri_plugin_shell::{process::CommandChild, ShellExt};

struct BackendProcess(Mutex<Option<CommandChild>>);

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_shell::init())
        .manage(BackendProcess(Mutex::new(None)))
        .setup(|app| {
            let app_data_dir = app.path().app_data_dir()?;
            std::fs::create_dir_all(&app_data_dir)?;

            let sidecar = app.shell().sidecar("backend")?
                .env("TRAFFIC_AGENT_DESKTOP", "true")
                .env("TRAFFIC_AGENT_APP_DATA_DIR", app_data_dir.to_string_lossy().to_string())
                .env("BACKEND_HOST", "127.0.0.1")
                .env("BACKEND_PORT", "18765");

            let (_rx, child) = sidecar.spawn()?;
            let state = app.state::<BackendProcess>();
            *state.0.lock().unwrap() = Some(child);

            Ok(())
        })
        .on_window_event(|window, event| {
            if matches!(event, WindowEvent::Destroyed) {
                let state = window.state::<BackendProcess>();
                if let Some(mut child) = state.0.lock().unwrap().take() {
                    let _ = child.kill();
                }
            }
        })
        .run(tauri::generate_context!())
        .expect("error while running tauri application");
}

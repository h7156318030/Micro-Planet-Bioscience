//! Micro-Planet Bioscience Tauri v2 Rust Desktop Shell.
//! Replaces the 250 MB Electron wrapper + standalone Tk floating ball with a ~8 MB native Rust shell:
//! - Same-origin `main` workspace window + `agent` always-on-top proactive orb window (shared WebView storage & language!)
//! - Native OS System Tray (Show Workspace / Toggle Proactive Agent / Quit)
//! - Direct Rust Win32 OS Operator IPC commands (`rust_os_system_info`, `rust_os_windows`, `rust_os_processes`)
//! - Managed Python scientific sidecar lifecycle (`sidecar.rs`)

#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod os_ctl;
mod sidecar;

use sidecar::SidecarState;
use tauri::{
    menu::{Menu, MenuItem},
    tray::TrayIconBuilder,
    Manager, State,
};

#[tauri::command]
fn rust_os_system_info() -> serde_json::Value {
    serde_json::to_value(os_ctl::system_info()).unwrap_or_default()
}

#[tauri::command]
fn rust_os_windows(action: String, title: String, pid: u32) -> serde_json::Value {
    os_ctl::windows_action(&action, &title, pid)
}

#[tauri::command]
fn rust_os_processes(action: String, query: String, pid: u32, limit: usize) -> serde_json::Value {
    if action == "kill" {
        os_ctl::kill_process(pid)
    } else {
        os_ctl::list_processes(&query, limit)
    }
}

#[tauri::command]
fn toggle_agent_window(app: tauri::AppHandle) -> bool {
    if let Some(w) = app.get_webview_window("agent") {
        let vis = w.is_visible().unwrap_or(false);
        if vis {
            let _ = w.hide();
            return false;
        }
        let _ = w.show();
        let _ = w.set_focus();
        return true;
    }
    false
}

#[tauri::command]
fn runtime_ports(state: State<'_, SidecarState>) -> serde_json::Value {
    serde_json::json!({
        "api_port": state.api_port,
        "web_port": state.web_port,
        "shell": "tauri-v2-rust",
    })
}

fn main() {
    let sidecar_state = SidecarState::start();

    tauri::Builder::default()
        .manage(sidecar_state)
        .invoke_handler(tauri::generate_handler![
            rust_os_system_info,
            rust_os_windows,
            rust_os_processes,
            toggle_agent_window,
            runtime_ports,
        ])
        .setup(|app| {
            // Native OS System Tray with quick workspace & proactive agent toggles
            let show_main = MenuItem::with_id(app, "show_main", "Open Workspace", true, None::<&str>)?;
            let toggle_agent = MenuItem::with_id(app, "toggle_agent", "Toggle Proactive OS Agent", true, None::<&str>)?;
            let quit = MenuItem::with_id(app, "quit", "Quit Micro-Planet Bioscience", true, None::<&str>)?;
            let menu = Menu::with_items(app, &[&show_main, &toggle_agent, &quit])?;

            let _tray = TrayIconBuilder::new()
                .menu(&menu)
                .tooltip("Micro-Planet Bioscience (OS Proactive Agent)")
                .on_menu_event(|app, event| match event.id.as_ref() {
                    "show_main" => {
                        if let Some(w) = app.get_webview_window("main") {
                            let _ = w.show();
                            let _ = w.set_focus();
                        }
                    }
                    "toggle_agent" => {
                        if let Some(w) = app.get_webview_window("agent") {
                            if w.is_visible().unwrap_or(false) {
                                let _ = w.hide();
                            } else {
                                let _ = w.show();
                                let _ = w.set_focus();
                            }
                        }
                    }
                    "quit" => {
                        app.state::<SidecarState>().stop();
                        app.exit(0);
                    }
                    _ => {}
                })
                .build(app)?;
            Ok(())
        })
        .on_window_event(|window, event| {
            if window.label() == "agent" {
                if let tauri::WindowEvent::CloseRequested { api, .. } = event {
                    // Hide instead of destroying so live voice & proactive chat stay alive in background
                    api.prevent_close();
                    let _ = window.hide();
                }
            }
        })
        .run(tauri::generate_context!())
        .expect("error while running Micro-Planet Bioscience Tauri v2 shell");
}

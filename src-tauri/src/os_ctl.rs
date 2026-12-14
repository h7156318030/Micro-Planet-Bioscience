//! Cross-platform Rust native OS Operator engine (sub-10ms Win32 / sysinfo).
//! Compiled into BOTH the Tauri v2 desktop shell AND the standalone `mpb-os-ctl` binary.

use serde::{Deserialize, Serialize};
use sysinfo::{Disks, Pid, System};

#[derive(Debug, Serialize, Deserialize)]
pub struct DiskInfo {
    pub drive: String,
    pub total_gb: f64,
    pub free_gb: f64,
}

#[derive(Debug, Serialize, Deserialize)]
pub struct SystemTelemetry {
    pub ok: bool,
    pub engine: String,
    pub os: String,
    pub cpu_count: usize,
    pub ram_total_gb: f64,
    pub ram_free_gb: f64,
    pub foreground_window: String,
    pub disks: Vec<DiskInfo>,
}

#[derive(Debug, Serialize, Deserialize)]
pub struct WindowEntry {
    pub pid: u32,
    pub title: String,
}

#[derive(Debug, Serialize, Deserialize)]
pub struct ProcessEntry {
    pub pid: u32,
    pub name: String,
    pub ram_mb: f64,
}

pub fn system_info() -> SystemTelemetry {
    let mut sys = System::new_all();
    sys.refresh_memory();
    let disks_list = Disks::new_with_refreshed_list();
    let disks = disks_list
        .iter()
        .map(|d| DiskInfo {
            drive: d.mount_point().to_string_lossy().to_string(),
            total_gb: ((d.total_space() as f64) / 1_073_741_824.0 * 10.0).round() / 10.0,
            free_gb: ((d.available_space() as f64) / 1_073_741_824.0 * 10.0).round() / 10.0,
        })
        .collect();

    SystemTelemetry {
        ok: true,
        engine: "rust-native".to_string(),
        os: format!(
            "{} {}",
            System::name().unwrap_or_else(|| std::env::consts::OS.to_string()),
            System::os_version().unwrap_or_default()
        )
        .trim()
        .to_string(),
        cpu_count: sys.cpus().len().max(1),
        ram_total_gb: ((sys.total_memory() as f64) / 1_073_741_824.0 * 10.0).round() / 10.0,
        ram_free_gb: ((sys.available_memory() as f64) / 1_073_741_824.0 * 10.0).round() / 10.0,
        foreground_window: foreground_window_title(),
        disks,
    }
}

pub fn list_processes(query: &str, limit: usize) -> serde_json::Value {
    let mut sys = System::new_all();
    sys.refresh_processes(sysinfo::ProcessesToUpdate::All, true);
    let q = query.trim().to_lowercase();
    let mut rows: Vec<ProcessEntry> = sys
        .processes()
        .iter()
        .filter_map(|(pid, proc_)| {
            let name = proc_.name().to_string_lossy().to_string();
            if !q.is_empty() && !name.to_lowercase().contains(&q) {
                return None;
            }
            Some(ProcessEntry {
                pid: pid.as_u32(),
                name,
                ram_mb: ((proc_.memory() as f64) / 1_048_576.0 * 10.0).round() / 10.0,
            })
        })
        .collect();
    rows.sort_by(|a, b| b.ram_mb.partial_cmp(&a.ram_mb).unwrap_or(std::cmp::Ordering::Equal));
    rows.truncate(limit.clamp(5, 80));
    serde_json::json!({
        "ok": true,
        "engine": "rust-native",
        "count": rows.len(),
        "processes": rows,
    })
}

pub fn kill_process(pid: u32) -> serde_json::Value {
    if pid == 0 || pid == 4 || pid == std::process::id() {
        return serde_json::json!({"ok": false, "error": format!("Refused to terminate protected PID {pid}.")});
    }
    let mut sys = System::new_all();
    sys.refresh_processes(sysinfo::ProcessesToUpdate::All, true);
    if let Some(p) = sys.process(Pid::from_u32(pid)) {
        if p.kill() {
            return serde_json::json!({"ok": true, "engine": "rust-native", "killed_pid": pid});
        }
        return serde_json::json!({"ok": false, "error": format!("Failed to terminate PID {pid}.")});
    }
    serde_json::json!({"ok": false, "error": format!("Process PID {pid} not found.")})
}

#[cfg(windows)]
fn foreground_window_title() -> String {
    use windows::Win32::UI::WindowsAndMessaging::{GetForegroundWindow, GetWindowTextW};
    unsafe {
        let hwnd = GetForegroundWindow();
        if hwnd.0.is_null() {
            return String::new();
        }
        let mut buf = [0u16; 256];
        let len = GetWindowTextW(hwnd, &mut buf);
        if len > 0 {
            String::from_utf16_lossy(&buf[..len as usize])
        } else {
            String::new()
        }
    }
}

#[cfg(not(windows))]
fn foreground_window_title() -> String {
    String::new()
}

#[cfg(windows)]
pub fn windows_action(action: &str, title_filter: &str, pid_filter: u32) -> serde_json::Value {
    use windows::Win32::Foundation::{BOOL, HWND, LPARAM, WPARAM};
    use windows::Win32::UI::WindowsAndMessaging::{
        EnumWindows, GetWindowTextW, GetWindowThreadProcessId, IsWindowVisible, PostMessageW,
        SetForegroundWindow, ShowWindow, SW_MAXIMIZE, SW_MINIMIZE, SW_RESTORE, WM_CLOSE,
    };

    struct Collect {
        items: Vec<(HWND, u32, String)>,
    }

    unsafe extern "system" fn enum_cb(hwnd: HWND, lparam: LPARAM) -> BOOL {
        if !IsWindowVisible(hwnd).as_bool() {
            return BOOL(1);
        }
        let mut buf = [0u16; 256];
        let len = GetWindowTextW(hwnd, &mut buf);
        if len <= 0 {
            return BOOL(1);
        }
        let title = String::from_utf16_lossy(&buf[..len as usize]);
        let mut pid: u32 = 0;
        GetWindowThreadProcessId(hwnd, Some(&mut pid));
        let col = &mut *(lparam.0 as *mut Collect);
        col.items.push((hwnd, pid, title));
        BOOL(1)
    }

    let mut col = Collect { items: Vec::new() };
    unsafe {
        let _ = EnumWindows(Some(enum_cb), LPARAM(&mut col as *mut Collect as isize));
    }

    let act = action.trim().to_lowercase();
    if act == "list" {
        let rows: Vec<WindowEntry> = col
            .items
            .iter()
            .map(|(_, pid, t)| WindowEntry {
                pid: *pid,
                title: t.clone(),
            })
            .collect();
        return serde_json::json!({
            "ok": true,
            "engine": "rust-native",
            "count": rows.len(),
            "windows": rows,
        });
    }

    let q = title_filter.trim().to_lowercase();
    let found = col.items.iter().find(|(_, pid, t)| {
        (pid_filter > 0 && *pid == pid_filter) || (!q.is_empty() && t.to_lowercase().contains(&q))
    });
    let Some((hwnd, pid, title)) = found else {
        return serde_json::json!({
            "ok": false,
            "error": format!("No visible window matched title='{title_filter}' pid={pid_filter}."),
        });
    };

    unsafe {
        match act.as_str() {
            "focus" => {
                let _ = ShowWindow(*hwnd, SW_RESTORE);
                let _ = SetForegroundWindow(*hwnd);
            }
            "restore" => {
                let _ = ShowWindow(*hwnd, SW_RESTORE);
            }
            "minimize" => {
                let _ = ShowWindow(*hwnd, SW_MINIMIZE);
            }
            "maximize" => {
                let _ = ShowWindow(*hwnd, SW_MAXIMIZE);
            }
            "close" => {
                let _ = PostMessageW(*hwnd, WM_CLOSE, WPARAM(0), LPARAM(0));
            }
            _ => {
                return serde_json::json!({"ok": false, "error": format!("Unknown window action: {act}")});
            }
        }
    }
    serde_json::json!({
        "ok": true,
        "engine": "rust-native",
        "action": act,
        "pid": pid,
        "title": title,
    })
}

#[cfg(not(windows))]
pub fn windows_action(action: &str, _title_filter: &str, _pid_filter: u32) -> serde_json::Value {
    serde_json::json!({"ok": false, "error": format!("Rust Win32 window action '{action}' is Windows-only.")})
}

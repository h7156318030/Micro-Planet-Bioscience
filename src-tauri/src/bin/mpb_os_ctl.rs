//! Standalone Rust CLI (`mpb-os-ctl`) invoked by Python `os_operator.py` for <10ms OS telemetry,
//! window management, and process control (60x faster than cold-spawning PowerShell).

#[path = "../os_ctl.rs"]
mod os_ctl;

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let cmd = args.get(1).map(|s| s.as_str()).unwrap_or("system-info");
    let out = match cmd {
        "system-info" => serde_json::to_value(os_ctl::system_info()).unwrap_or_default(),
        "windows" => {
            let action = args.get(2).map(|s| s.as_str()).unwrap_or("list");
            let title = args.get(3).map(|s| s.as_str()).unwrap_or("");
            let pid: u32 = args.get(4).and_then(|s| s.parse().ok()).unwrap_or(0);
            os_ctl::windows_action(action, title, pid)
        }
        "processes" => {
            let action = args.get(2).map(|s| s.as_str()).unwrap_or("list");
            if action == "kill" {
                let pid: u32 = args.get(3).and_then(|s| s.parse().ok()).unwrap_or(0);
                os_ctl::kill_process(pid)
            } else {
                let query = args.get(3).map(|s| s.as_str()).unwrap_or("");
                let limit: usize = args.get(4).and_then(|s| s.parse().ok()).unwrap_or(25);
                os_ctl::list_processes(query, limit)
            }
        }
        _ => serde_json::json!({"ok": false, "error": format!("Unknown mpb-os-ctl command: {cmd}")}),
    };
    println!("{}", out);
}

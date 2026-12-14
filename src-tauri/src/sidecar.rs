//! Manages the bundled Python scientific sidecar process and dynamic localhost ports.

use std::net::TcpListener;
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;

pub struct SidecarState {
    pub api_port: u16,
    pub web_port: u16,
    child: Mutex<Option<Child>>,
}

impl SidecarState {
    pub fn start() -> Self {
        let api_port = pick_free_port(18765, 0);
        let web_port = pick_free_port(13001, api_port);
        let child = spawn_launcher(api_port, web_port);
        Self {
            api_port,
            web_port,
            child: Mutex::new(child),
        }
    }

    pub fn stop(&self) {
        if let Ok(mut guard) = self.child.lock() {
            if let Some(mut c) = guard.take() {
                let _ = c.kill();
                let _ = c.wait();
            }
        }
    }
}

impl Drop for SidecarState {
    fn drop(&mut self) {
        self.stop();
    }
}

fn pick_free_port(preferred: u16, avoid: u16) -> u16 {
    for p in preferred..preferred.saturating_add(50) {
        if p == avoid {
            continue;
        }
        if TcpListener::bind(("127.0.0.1", p)).is_ok() {
            return p;
        }
    }
    preferred
}

fn spawn_launcher(api_port: u16, web_port: u16) -> Option<Child> {
    let exe_dir = std::env::current_exe().ok()?.parent()?.to_path_buf();
    let launch_py = exe_dir.join("launch.py");
    if !launch_py.is_file() {
        // Dev mode: `start-dev.cmd` runs uvicorn & next dev externally.
        return None;
    }
    let py: PathBuf = if cfg!(windows) {
        exe_dir.join("runtime").join("pythonw.exe")
    } else {
        exe_dir.join("runtime").join("bin").join("python3")
    };
    if !py.is_file() {
        return None;
    }
    let mut cmd = Command::new(py);
    cmd.arg(&launch_py)
        .arg("--no-window")
        .arg("--api-port")
        .arg(api_port.to_string())
        .arg("--web-port")
        .arg(web_port.to_string())
        .current_dir(&exe_dir)
        .env("BIOMNI_API_PORT", api_port.to_string())
        .env("BIOMNI_WEB_PORT", web_port.to_string())
        .env("NO_PROXY", "127.0.0.1,localhost,::1")
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null());

    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        cmd.creation_flags(CREATE_NO_WINDOW);
    }

    cmd.spawn().ok()
}

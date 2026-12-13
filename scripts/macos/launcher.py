"""Micro-Planet Bioscience macOS desktop launcher.

Prepares ~/Library/Application Support/Micro-Planet-Bioscience/data (seeding first-run
Kilo consent config if absent), links app/ui_data -> data, starts the local FastAPI backend
and static web server on free localhost ports, and serves /runtime-config.js so the web
page talks to the exact assigned API port.
"""

from __future__ import annotations

import argparse
import http.server
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
APP = ROOT / "app"
WEB = ROOT / "web"
PYTHON = ROOT / "runtime" / "bin" / "python3"
DATA_DIR = Path.home() / "Library" / "Application Support" / "Micro-Planet-Bioscience" / "data"
LOG = DATA_DIR / "launcher.log"

SEED_PROVIDERS = {
    "providers": [
        {
            "id": "kilo",
            "name": "Kilo Gateway (free models, no account)",
            "base_url": "https://ai-gateway.kilo.ai/api/v1",
            "local": False,
            "keyless": True,
            "consent": "",
        }
    ]
}

SEED_MODELS = {
    "models": [
        {
            "id": "kilo-nemotron-35-lightning",
            "label": "Kilo Best Free · Nemotron 3.5 Lightning (1M, Fast)",
            "provider": "kilo",
            "model": "nvidia/nemotron-3.5-lightning:free",
            "note": "Ultra-fast 1M-context free model with reliable tool calling (recommended default).",
        },
        {
            "id": "kilo-nemotron-35-super-vl",
            "label": "Kilo Free · Nemotron 3.5 Super VL (1M, Vision)",
            "provider": "kilo",
            "model": "nvidia/nemotron-3.5-super-vl:free",
            "note": "Multimodal 1M-context free model with vision + tool calling.",
        },
        {
            "id": "kilo-flint-11",
            "label": "Kilo Free · Recursive Flint 1.1 (262K)",
            "provider": "kilo",
            "model": "recursive/flint-v1.1:free",
            "note": "Fast, dependable 262K-context free model with full tool calling.",
        },
    ],
    "hidden": [],
    "removed": [],
    "efforts": {},
}

SEED_SETTINGS = {
    "source": "Custom",
    "model": "nvidia/nemotron-3.5-lightning:free",
    "model_id": "kilo-nemotron-35-lightning",
    "use_tool_retriever": False,
    "commercial_mode": False,
}


def ensure_data_dir() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    for name, payload in (
        ("providers.json", SEED_PROVIDERS),
        ("models.json", SEED_MODELS),
        ("settings.json", SEED_SETTINGS),
    ):
        target = DATA_DIR / name
        if not target.exists():
            target.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    link = APP / "ui_data"
    if link.is_symlink():
        if link.resolve() != DATA_DIR.resolve():
            link.unlink()
            link.symlink_to(DATA_DIR)
    elif not link.exists():
        link.symlink_to(DATA_DIR)


class WebHandler(http.server.SimpleHTTPRequestHandler):
    api_port: int = 18765

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(WEB), **kwargs)

    def do_GET(self):
        if self.path.split("?", 1)[0] == "/runtime-config.js":
            body = f'window.__MPB_API__="http://127.0.0.1:{self.api_port}";\n'.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/javascript; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        super().do_GET()

    def translate_path(self, path):
        mapped = super().translate_path(path)
        clean = mapped.rstrip("/")
        if (not os.path.exists(mapped) or (os.path.isdir(mapped) and not os.path.exists(os.path.join(mapped, "index.html")))) and os.path.exists(clean + ".html"):
            return clean + ".html"
        return mapped

    def log_message(self, format, *args):
        pass


def pick_free_port(preferred: int, avoid: set[int] | None = None) -> int:
    skip = avoid or set()
    for candidate in [preferred, *range(preferred + 1, preferred + 50)]:
        if candidate in skip:
            continue
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", candidate))
                return candidate
            except OSError:
                continue
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def main() -> int:
    parser = argparse.ArgumentParser(description="Start Micro-Planet Bioscience on macOS")
    parser.add_argument("--api-port", type=int, default=18765)
    parser.add_argument("--web-port", type=int, default=13001)
    parser.add_argument("--no-window", action="store_true")
    args = parser.parse_args()

    ensure_data_dir()
    log = open(LOG, "a", encoding="utf-8", buffering=1)

    api_port = pick_free_port(args.api_port)
    web_port = pick_free_port(args.web_port, avoid={api_port})
    WebHandler.api_port = api_port

    env = os.environ.copy()
    env.pop("PYTHONHOME", None)
    extra_pkgs = DATA_DIR / "packages"
    py_paths = [str(APP)]
    if extra_pkgs.exists():
        py_paths.append(str(extra_pkgs))
    env["PYTHONPATH"] = os.pathsep.join(py_paths)
    env["PYTHONIOENCODING"] = "utf-8"
    env["BIOMNI_API_PORT"] = str(api_port)
    env["BIOMNI_WEB_PORT"] = str(web_port)
    env["NO_PROXY"] = "localhost,127.0.0.1,::1"
    env["no_proxy"] = "localhost,127.0.0.1,::1"

    log.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] Starting macOS service (api={api_port}, web={web_port})\n")
    backend = subprocess.Popen(
        [str(PYTHON), "-m", "biomni_ui.server"],
        cwd=str(APP),
        env=env,
        stdout=log,
        stderr=log,
    )

    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", web_port), WebHandler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    def _shutdown(*_):
        if backend.poll() is None:
            backend.terminate()
            try:
                backend.wait(timeout=8)
            except subprocess.TimeoutExpired:
                backend.kill()
        httpd.shutdown()
        sys.exit(0)

    signal.signal(signal.SIGTERM, _shutdown)
    signal.signal(signal.SIGINT, _shutdown)

    try:
        while backend.poll() is None:
            time.sleep(1)
    finally:
        _shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())

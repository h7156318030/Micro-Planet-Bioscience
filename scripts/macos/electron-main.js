// macOS Electron desktop shell for Micro-Planet Bioscience.
// Resources layout inside .app/Contents/Resources/: runtime/  app/  web/  launch.py  app-shell/main.js
const { app, BrowserWindow, dialog, shell } = require("electron");
const { spawn } = require("child_process");
const net = require("net");
const path = require("path");

const RES_DIR = path.resolve(__dirname, "..");
const DEFAULT_API_PORT = parseInt(process.env.MPB_API_PORT || "18765", 10);
const DEFAULT_WEB_PORT = parseInt(process.env.MPB_WEB_PORT || "13001", 10);
const TITLE = "Micro-Planet Bioscience";
let activePage = `http://localhost:${DEFAULT_WEB_PORT}`;

const LOADING = "data:text/html;charset=utf-8," + encodeURIComponent(`<!doctype html><meta charset="utf-8"><title>${TITLE}</title>
<style>html,body{height:100%;margin:0;font-family:-apple-system,BlinkMacSystemFont,"SF Pro Text",sans-serif;background:#f6f7f9;color:#1f2933}
@media (prefers-color-scheme: dark){html,body{background:#14171a;color:#e6e9ec}}
.box{height:100%;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:14px}
.ring{width:34px;height:34px;border:3px solid #c5ccd3;border-top-color:#2f7d6d;border-radius:50%;animation:s 1s linear infinite}
@keyframes s{to{transform:rotate(360deg)}}small{opacity:.65}</style>
<div class="box"><div class="ring"></div><div>${TITLE}</div><small>Starting local research service…</small></div>`);

let service = null;
let win = null;
let stopped = false;

function portOpen(port) {
  return new Promise((resolve) => {
    const socket = net.connect({ port, host: "127.0.0.1" });
    socket.setTimeout(1000);
    socket.on("connect", () => { socket.destroy(); resolve(true); });
    socket.on("timeout", () => { socket.destroy(); resolve(false); });
    socket.on("error", () => resolve(false));
  });
}

function portFree(port) {
  return new Promise((resolve) => {
    const srv = net.createServer();
    srv.once("error", () => resolve(false));
    srv.once("listening", () => srv.close(() => resolve(true)));
    srv.listen(port, "127.0.0.1");
  });
}

async function pickFreePort(preferred, avoid = new Set()) {
  for (let p = preferred; p < preferred + 50; p++) {
    if (avoid.has(p)) continue;
    if (await portFree(p)) return p;
  }
  return preferred;
}

async function waitForPort(port, ms, isDead) {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    if (isDead()) return false;
    if (await portOpen(port)) return true;
    await new Promise((r) => setTimeout(r, 700));
  }
  return false;
}

function startService(apiPort, webPort) {
  const python = path.join(RES_DIR, "runtime", "bin", "python3");
  service = spawn(python, [path.join(RES_DIR, "launch.py"), "--no-window", "--api-port", String(apiPort), "--web-port", String(webPort)], {
    cwd: RES_DIR,
    stdio: "ignore",
  });
  service.on("exit", () => { service = null; });
}

function stopService() {
  if (stopped) return;
  stopped = true;
  if (service) {
    try { service.kill("SIGTERM"); } catch {}
    service = null;
  }
}

async function createWindow() {
  win = new BrowserWindow({
    width: 1400, height: 900, minWidth: 960, minHeight: 640,
    title: TITLE, backgroundColor: "#f6f7f9",
    webPreferences: { contextIsolation: true },
  });
  win.webContents.setWindowOpenHandler(({ url }) => {
    if (!url.startsWith(activePage)) { shell.openExternal(url); return { action: "deny" }; }
    return { action: "allow" };
  });
  win.webContents.on("will-navigate", (event, url) => {
    if (!url.startsWith(activePage) && !url.startsWith("data:")) { event.preventDefault(); shell.openExternal(url); }
  });
  win.on("closed", () => { win = null; });
  win.loadURL(LOADING);

  const apiPort = await pickFreePort(DEFAULT_API_PORT);
  const webPort = await pickFreePort(DEFAULT_WEB_PORT, new Set([apiPort]));
  activePage = `http://localhost:${webPort}`;
  startService(apiPort, webPort);

  const apiOk = await waitForPort(apiPort, 180000, () => !service);
  const webOk = apiOk && (await waitForPort(webPort, 30000, () => !service));
  if (!webOk) {
    dialog.showErrorBox(TITLE, "The local service did not start. Check ~/Library/Application Support/Micro-Planet-Bioscience/data/launcher.log");
    app.quit();
    return;
  }
  if (win) win.loadURL(activePage);
}

if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on("second-instance", () => { if (win) { if (win.isMinimized()) win.restore(); win.focus(); } });
  app.whenReady().then(createWindow);
  app.on("window-all-closed", () => app.quit());
  app.on("before-quit", stopService);
  app.on("will-quit", stopService);
}

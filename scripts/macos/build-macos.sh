#!/usr/bin/env bash
set -euo pipefail

VERSION="${1:-0.1.4}"
ARCH="${2:-$(uname -m)}"
if [[ "$ARCH" == "arm64" || "$ARCH" == "aarch64" ]]; then
  ARCH="arm64"
  ELECTRON_ARCH="arm64"
else
  ARCH="x64"
  ELECTRON_ARCH="x64"
fi

REPO_ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
BUILD_DIR="${REPO_ROOT}/dist-macos-${ARCH}"
APP_NAME="Micro-Planet Bioscience.app"
APP_BUNDLE="${BUILD_DIR}/${APP_NAME}"
RES_DIR="${APP_BUNDLE}/Contents/Resources"
DMG_NAME="MicroPlanetBioscience-${VERSION}-macOS-${ARCH}.dmg"
DMG_OUT="${BUILD_DIR}/${DMG_NAME}"

echo "== Building ${DMG_NAME} (arch=${ARCH}) =="
rm -rf "${BUILD_DIR}"
mkdir -p "${BUILD_DIR}"

# 1. Download Electron prebuilt macOS app
ELECTRON_VER="35.1.5"
ELECTRON_ZIP="${BUILD_DIR}/electron.zip"
echo "== Downloading Electron v${ELECTRON_VER} (darwin-${ELECTRON_ARCH}) =="
curl -fsSL "https://github.com/electron/electron/releases/download/v${ELECTRON_VER}/electron-v${ELECTRON_VER}-darwin-${ELECTRON_ARCH}.zip" -o "${ELECTRON_ZIP}"
mkdir -p "${BUILD_DIR}/electron-raw"
unzip -q "${ELECTRON_ZIP}" -d "${BUILD_DIR}/electron-raw"
mv "${BUILD_DIR}/electron-raw/Electron.app" "${APP_BUNDLE}"
rm -rf "${BUILD_DIR}/electron-raw" "${ELECTRON_ZIP}"

# Remove default Electron demo app
rm -rf "${RES_DIR}/default_app.asar"

# Update Info.plist
PLIST="${APP_BUNDLE}/Contents/Info.plist"
/usr/libexec/PlistBuddy -c "Set :CFBundleName Micro-Planet Bioscience" "${PLIST}" || true
/usr/libexec/PlistBuddy -c "Set :CFBundleDisplayName Micro-Planet Bioscience" "${PLIST}" || true
/usr/libexec/PlistBuddy -c "Set :CFBundleIdentifier org.microplanet.bioscience" "${PLIST}" || true
/usr/libexec/PlistBuddy -c "Set :CFBundleShortVersionString ${VERSION}" "${PLIST}" || true
/usr/libexec/PlistBuddy -c "Set :CFBundleVersion ${VERSION}" "${PLIST}" || true

# 2. Install standalone relocatable Python 3.12 via uv
echo "== Installing standalone Python 3.12 runtime =="
if ! command -v uv >/dev/null 2>&1; then
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$PATH"
fi
UV_PYTHON_DIR="${BUILD_DIR}/uv-python"
uv python install 3.12 --install-dir "${UV_PYTHON_DIR}"
PY_SRC="$(find "${UV_PYTHON_DIR}" -maxdepth 2 -type d -name 'cpython-3.12*' | head -n 1)"
cp -R "${PY_SRC}" "${RES_DIR}/runtime"
rm -rf "${UV_PYTHON_DIR}"

PY_BIN="${RES_DIR}/runtime/bin/python3"
rm -f "${RES_DIR}/runtime/lib/python3.12/EXTERNALLY-MANAGED"
"${PY_BIN}" -m ensurepip --upgrade || true
"${PY_BIN}" -m pip install --no-cache-dir --disable-pip-version-check -r "${REPO_ROOT}/scripts/macos/core-requirements.txt"

# 3. Copy backend app, skills, and plugins (excluding tests and caches)
echo "== Copying backend, plugins, and skills =="
mkdir -p "${RES_DIR}/app"
rsync -a --exclude='__pycache__' --exclude='*.pyc' --exclude='test_*.py' "${REPO_ROOT}/biomni/" "${RES_DIR}/app/biomni/"
rsync -a --exclude='__pycache__' --exclude='*.pyc' --exclude='test_*.py' --exclude='ui_data' "${REPO_ROOT}/biomni_ui/" "${RES_DIR}/app/biomni_ui/"
rsync -a --exclude='__pycache__' --exclude='*.pyc' "${REPO_ROOT}/plugins/" "${RES_DIR}/app/plugins/"
mkdir -p "${RES_DIR}/app/skills"

# 3b. Bundle Rust ripgrep (rg) for sub-15ms workspace search
echo "== Bundling Rust ripgrep (${ARCH}) =="
mkdir -p "${RES_DIR}/tools"
RG_VER="16.0.0"
if [[ "${ARCH}" == "arm64" ]]; then
  RG_TARGET="aarch64-apple-darwin"
else
  RG_TARGET="x86_64-apple-darwin"
fi
RG_TAR="${BUILD_DIR}/ripgrep.tar.gz"
if curl -fsSL "https://github.com/BurntSushi/ripgrep/releases/download/${RG_VER}/ripgrep-${RG_VER}-${RG_TARGET}.tar.gz" -o "${RG_TAR}"; then
  tar -xzf "${RG_TAR}" -C "${BUILD_DIR}"
  cp "${BUILD_DIR}/ripgrep-${RG_VER}-${RG_TARGET}/rg" "${RES_DIR}/tools/rg"
  chmod +x "${RES_DIR}/tools/rg"
  rm -rf "${RG_TAR}" "${BUILD_DIR}/ripgrep-${RG_VER}-${RG_TARGET}"
  echo "Bundled rg: $("${RES_DIR}/tools/rg" --version | head -n 1)"
elif command -v rg >/dev/null 2>&1; then
  cp "$(command -v rg)" "${RES_DIR}/tools/rg"
  chmod +x "${RES_DIR}/tools/rg"
  echo "Copied system rg: $("${RES_DIR}/tools/rg" --version | head -n 1)"
else
  echo "Warning: ripgrep not bundled; app will fall back to Python search."
fi

# 4. Build web frontend static export
echo "== Building Next.js static export =="
WEB_BUILD="${BUILD_DIR}/web-build"
rsync -a --exclude='node_modules' --exclude='.next' --exclude='out' "${REPO_ROOT}/web/" "${WEB_BUILD}/"
pushd "${WEB_BUILD}" >/dev/null
npm ci --no-audit --no-fund || npm install --no-audit --no-fund
python3 - <<'PY'
from pathlib import Path
p = Path("next.config.ts")
s = p.read_text(encoding="utf-8")
if 'output: "export"' not in s:
    s = s.replace("const nextConfig: NextConfig = {", 'const nextConfig: NextConfig = {\n  output: "export",')
    s = s.replace("  cacheComponents: true,\n", "").replace("  partialPrefetching: true,\n", "")
    p.write_text(s, encoding="utf-8")
PY
NEXT_PUBLIC_API="http://127.0.0.1:18765" npx next build
popd >/dev/null
cp -R "${WEB_BUILD}/out" "${RES_DIR}/web"
rm -rf "${WEB_BUILD}"

# 5. Wire Electron shell and macOS launcher
mkdir -p "${RES_DIR}/app"
mkdir -p "${RES_DIR}/app-shell"
cp "${REPO_ROOT}/scripts/macos/electron-main.js" "${RES_DIR}/app-shell/main.js"
cat > "${RES_DIR}/app-shell/package.json" <<JSON
{
  "name": "micro-planet-bioscience",
  "version": "${VERSION}",
  "main": "main.js"
}
JSON
# Electron loads Resources/app/package.json by default; point it to app-shell via Resources/app.asar?
# Wait: Resources/app already holds Python code! Keep Python in Resources/backend and Electron app in Resources/app!
mv "${RES_DIR}/app" "${RES_DIR}/backend"
mv "${RES_DIR}/app-shell" "${RES_DIR}/app"
cp "${REPO_ROOT}/scripts/macos/launcher.py" "${RES_DIR}/launch.py"
# Point launcher.py APP path to Resources/backend
python3 - <<PY
from pathlib import Path
p = Path("${RES_DIR}/launch.py")
p.write_text(p.read_text(encoding="utf-8").replace('APP = ROOT / "app"', 'APP = ROOT / "backend"'), encoding="utf-8")
PY
echo "${VERSION}" > "${RES_DIR}/VERSION.txt"
cp "${REPO_ROOT}/LICENSE" "${RES_DIR}/LICENSE-Micro-Planet-Bioscience.txt"

# 6. Smoke test bundled runtime before packaging DMG
echo "== Running macOS runtime smoke test =="
"${PY_BIN}" "${RES_DIR}/launch.py" --no-window --api-port 18777 --web-port 13017 &
LAUNCH_PID=$!
SMOKE_OK=0
for i in $(seq 1 60); do
  sleep 2
  if curl -fsS http://127.0.0.1:18777/api/health | grep -q '"ok":true'; then
    SMOKE_OK=1
    break
  fi
done
if [[ "${SMOKE_OK}" != "1" ]]; then
  kill "${LAUNCH_PID}" 2>/dev/null || true
  cat "$HOME/Library/Application Support/Micro-Planet-Bioscience/data/launcher.log" 2>/dev/null || true
  echo "Smoke test failed!" >&2
  exit 1
fi
curl -fsS http://127.0.0.1:18777/api/perf | grep -q '"code_mode_sdk":true'
curl -fsS http://127.0.0.1:13017/runtime-config.js | grep -q '18777'
curl -fsS http://127.0.0.1:13017/settings | grep -qi '<html'
kill "${LAUNCH_PID}" 2>/dev/null || true
wait "${LAUNCH_PID}" 2>/dev/null || true
# Clean symlink created during smoke test so bundle stays spotless
rm -f "${RES_DIR}/backend/ui_data"

# 7. Ad-hoc codesign (required on Apple Silicon)
echo "== Ad-hoc signing ${APP_NAME} =="
codesign --force --deep --sign - "${APP_BUNDLE}"

# 8. Build .dmg with Applications drag link
echo "== Creating ${DMG_NAME} =="
DMG_STAGE="${BUILD_DIR}/dmg-stage"
mkdir -p "${DMG_STAGE}"
cp -R "${APP_BUNDLE}" "${DMG_STAGE}/"
ln -s /Applications "${DMG_STAGE}/Applications"
hdiutil create -volname "Micro-Planet Bioscience" -srcfolder "${DMG_STAGE}" -ov -format UDZO "${DMG_OUT}"
rm -rf "${DMG_STAGE}"

shasum -a 256 "${DMG_OUT}" | tee "${DMG_OUT}.sha256"
ls -lh "${DMG_OUT}"

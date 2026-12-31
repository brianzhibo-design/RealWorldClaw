#!/usr/bin/env bash
# Build and install native macOS RWC.app (pure Swift + WKWebView + Menu Bar icon, < 2 MB, zero Electron).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PLUGIN_DIR="$(cd "$SCRIPT_DIR/../rwc-harness-plugin" && pwd)"
ICON_SRC="$PLUGIN_DIR/lib/assets/emblem.webp"
VERSION="${RWC_VERSION:-0.5.0}"
BUILD_NUMBER="${RWC_BUILD_NUMBER:-5}"
OUT_DIR="${1:-/Applications}"
APP_DIR="$OUT_DIR/RWC.app"
CONTENTS="$APP_DIR/Contents"
MACOS_DIR="$CONTENTS/MacOS"
RES_DIR="$CONTENTS/Resources"

if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "Error: build_rwc_app.sh requires macOS (Darwin)." >&2
  exit 1
fi
if ! command -v swiftc >/dev/null 2>&1; then
  echo "Error: swiftc not found. Install Xcode Command Line Tools first." >&2
  exit 1
fi

TMP_DIR="$(mktemp -d "${TMPDIR:-/tmp}/rwc-app-build.XXXXXX")"
trap 'rm -rf "$TMP_DIR"' EXIT

echo "==> Generating native AppIcon.icns from RWC emblem..."
ICONSET="$TMP_DIR/AppIcon.iconset"
mkdir -p "$ICONSET"
BASE_PNG="$TMP_DIR/emblem_1024.png"
sips -s format png -z 1024 1024 "$ICON_SRC" --out "$BASE_PNG" >/dev/null
for sz in 16 32 128 256 512; do
  sips -z "$sz" "$sz" "$BASE_PNG" --out "$ICONSET/icon_${sz}x${sz}.png" >/dev/null
  sz2=$((sz * 2))
  sips -z "$sz2" "$sz2" "$BASE_PNG" --out "$ICONSET/icon_${sz}x${sz}@2x.png" >/dev/null
done
ICNS_PATH="$TMP_DIR/AppIcon.icns"
iconutil -c icns "$ICONSET" -o "$ICNS_PATH"

echo "==> Compiling native Swift RWC desktop shell..."
BIN_PATH="$TMP_DIR/RWC"
swiftc -O -framework AppKit -framework CFNetwork -framework WebKit "$SCRIPT_DIR/RWCApp.swift" -o "$BIN_PATH"

echo "==> Assembling $APP_DIR ..."
rm -rf "$APP_DIR"
mkdir -p "$MACOS_DIR" "$RES_DIR"
cp "$BIN_PATH" "$MACOS_DIR/RWC"
chmod 755 "$MACOS_DIR/RWC"
cp "$ICNS_PATH" "$RES_DIR/AppIcon.icns"

cat > "$CONTENTS/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleDevelopmentRegion</key>
  <string>en</string>
  <key>CFBundleDisplayName</key>
  <string>RWC</string>
  <key>CFBundleExecutable</key>
  <string>RWC</string>
  <key>CFBundleIconFile</key>
  <string>AppIcon</string>
  <key>CFBundleIdentifier</key>
  <string>org.realworldclaw.desktop</string>
  <key>CFBundleInfoDictionaryVersion</key>
  <string>6.0</string>
  <key>CFBundleName</key>
  <string>RWC</string>
  <key>CFBundlePackageType</key>
  <string>APPL</string>
  <key>CFBundleShortVersionString</key>
  <string>${VERSION}</string>
  <key>CFBundleVersion</key>
  <string>${BUILD_NUMBER}</string>
  <key>LSMinimumSystemVersion</key>
  <string>13.0</string>
  <key>NSHighResolutionCapable</key>
  <true/>
  <key>NSAppTransportSecurity</key>
  <dict>
    <key>NSAllowsLocalNetworking</key>
    <true/>
  </dict>
</dict>
</plist>
PLIST

if command -v codesign >/dev/null 2>&1; then
  codesign --force --deep --sign - "$APP_DIR" >/dev/null 2>&1 || true
fi

SIZE_KB="$(du -sk "$APP_DIR" | awk '{print $1}')"
echo "OK: Built and installed $APP_DIR (${SIZE_KB} KB)."
echo "Launch from Finder/Spotlight or run: open -a RWC"

#!/usr/bin/env bash
# Build a distributable compressed macOS .dmg installer for RWC.app (< 2 MB, zero Electron).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../../.." && pwd)"
VERSION="${RWC_APP_VERSION:-0.3.0}"
ARCH="$(uname -m)"
OUT_DIR="${1:-$REPO_ROOT/dist}"
DMG_NAME="RWC-${VERSION}-macos-${ARCH}.dmg"
DMG_PATH="$OUT_DIR/$DMG_NAME"
SHA_PATH="${DMG_PATH}.sha256"

if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "Error: build_rwc_dmg.sh requires macOS (Darwin)." >&2
  exit 1
fi
if ! command -v hdiutil >/dev/null 2>&1; then
  echo "Error: hdiutil not found." >&2
  exit 1
fi

STAGING="$(mktemp -d "${TMPDIR:-/tmp}/rwc-dmg-stage.XXXXXX")"
MOUNT_DIR="$(mktemp -d "${TMPDIR:-/tmp}/rwc-dmg-verify.XXXXXX")"
cleanup() {
  if mount | grep -q "$MOUNT_DIR"; then
    hdiutil detach "$MOUNT_DIR" -quiet || true
  fi
  rm -rf "$STAGING" "$MOUNT_DIR"
}
trap cleanup EXIT

echo "==> Building RWC.app v${VERSION} (${ARCH}) into staging folder..."
bash "$SCRIPT_DIR/build_rwc_app.sh" "$STAGING"
ln -s /Applications "$STAGING/Applications"

cat > "$STAGING/QUICKSTART.txt" <<'TXT'
RWC Desktop for macOS
=====================
1. Drag RWC.app into Applications.
2. Open RWC from Spotlight or Applications.
3. On first launch, RWC automatically checks your local runtime environment and guides one-click setup if needed.

Repository: https://github.com/brianzhibo-design/RealWorldClaw
TXT

mkdir -p "$OUT_DIR"
rm -f "$DMG_PATH" "$SHA_PATH"

echo "==> Creating compressed UDZO disk image $DMG_PATH ..."
hdiutil create \
  -volname "RWC ${VERSION}" \
  -srcfolder "$STAGING" \
  -ov \
  -format UDZO \
  -imagekey zlib-level=9 \
  "$DMG_PATH" >/dev/null

shasum -a 256 "$DMG_PATH" | awk '{print $1 "  " "'"$DMG_NAME"'"}' > "$SHA_PATH"

echo "==> Verifying mounted DMG structure & signature..."
hdiutil attach "$DMG_PATH" -mountpoint "$MOUNT_DIR" -nobrowse -readonly -quiet
test -x "$MOUNT_DIR/RWC.app/Contents/MacOS/RWC"
test -L "$MOUNT_DIR/Applications"
if command -v codesign >/dev/null 2>&1; then
  codesign --verify --deep --strict "$MOUNT_DIR/RWC.app"
fi
hdiutil detach "$MOUNT_DIR" -quiet

SIZE_KB="$(du -sk "$DMG_PATH" | awk '{print $1}')"
SHA_VAL="$(awk '{print $1}' "$SHA_PATH")"
echo "OK: Built & verified $DMG_PATH (${SIZE_KB} KB, sha256=${SHA_VAL})"

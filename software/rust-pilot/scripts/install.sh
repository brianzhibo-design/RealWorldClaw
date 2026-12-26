#!/usr/bin/env sh
# One-line installer for RealWorldClaw `rwc-pilot` (macOS arm64, Linux x86_64, Linux aarch64 / Pi 5).
# Verifies SHA256SUMS before extracting or installing any binary.
#
# Usage:
#   curl -fsSL https://raw.githubusercontent.com/brianzhibo-design/RealWorldClaw/main/software/rust-pilot/scripts/install.sh | sh
#   sh install.sh --version v0.3.1 --dry-run
#   sh install.sh --pi5-systemd --profile h1a --dry-run
set -eu

REPO="brianzhibo-design/RealWorldClaw"
VERSION="v0.3.1"
INSTALL_DIR="${HOME:-/tmp}/.local/bin"
DRY_RUN=0
PI5_SYSTEMD=0
SYSTEMD_OUT="/etc/systemd/system/rwc-pilot.service"
PROFILE="h1a"

usage() {
  cat <<'EOF'
RealWorldClaw rwc-pilot Installer (Design Stage / Host Simulation Default)
Usage: install.sh [OPTIONS]
  --version VER         Release version label (default: v0.3.1 -> tag rust-pilot-v0.3.1)
  --install-dir DIR     Install destination directory (default: $HOME/.local/bin)
  --profile PROF        Default robot profile for systemd unit: h1a | so101 (default: h1a)
  --pi5-systemd         Generate a zero-unsafe RT systemd unit (CPUSchedulingPolicy=fifo, MemoryLock=infinity)
  --systemd-out PATH    Destination path for --pi5-systemd (default: /etc/systemd/system/rwc-pilot.service)
  --dry-run             Print planned downloads, checksum checks, and systemd unit without network or writes
  -h, --help            Show this help message
EOF
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --version) VERSION="$2"; shift 2 ;;
    --install-dir) INSTALL_DIR="$2"; shift 2 ;;
    --profile) PROFILE="$2"; shift 2 ;;
    --pi5-systemd) PI5_SYSTEMD=1; shift ;;
    --systemd-out) SYSTEMD_OUT="$2"; shift 2 ;;
    --dry-run) DRY_RUN=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "install.sh: unknown option: $1" >&2; usage >&2; exit 2 ;;
  esac
done

case "$PROFILE" in
  h1a|so101) ;;
  *) echo "install.sh: invalid --profile '$PROFILE' (expected h1a or so101)" >&2; exit 2 ;;
esac

case "$VERSION" in
  v*) ;;
  *) VERSION="v${VERSION}" ;;
esac

case "$VERSION" in
  *[!A-Za-z0-9._-]*)
    echo "install.sh: invalid characters in --version '$VERSION'" >&2
    exit 2
    ;;
esac

detect_target() {
  OS=$(uname -s)
  ARCH=$(uname -m)
  case "${OS}:${ARCH}" in
    Darwin:arm64|Darwin:aarch64) echo "macos-arm64" ;;
    Linux:x86_64|Linux:amd64) echo "linux-x86_64" ;;
    Linux:aarch64|Linux:arm64) echo "linux-aarch64" ;;
    *)
      echo "install.sh: unsupported platform ${OS}/${ARCH} (supported: macos-arm64, linux-x86_64, linux-aarch64)" >&2
      exit 1
      ;;
  esac
}

emit_systemd_unit() {
  cat <<EOF
# RealWorldClaw rwc-pilot Real-Time Service Unit (Raspberry Pi 5 / Linux)
# Design stage / host simulation default: keeps --sim and --mode sim-only until
# bench-verified hardware is attached (only then pass --serial / --feetech-port --mode hardware-armed).
[Unit]
Description=RealWorldClaw rwc-pilot Real-Time Control Stack (${PROFILE})
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
ExecStart=${INSTALL_DIR}/rwc-pilot --headless --sim --profile ${PROFILE} --mode sim-only --bridge-udp 127.0.0.1:9450
Restart=on-failure
RestartSec=2
CPUSchedulingPolicy=fifo
CPUSchedulingPriority=50
MemoryLock=infinity
LimitMEMLOCK=infinity
NoNewPrivileges=true
ProtectSystem=strict
PrivateTmp=true

[Install]
WantedBy=multi-user.target
EOF
}

TARGET_LABEL=$(detect_target)
TAG="rust-pilot-${VERSION}"
ARCHIVE="rwc-pilot-${VERSION}-${TARGET_LABEL}.tar.gz"
BASE_URL="https://github.com/${REPO}/releases/download/${TAG}"
ARCHIVE_URL="${BASE_URL}/${ARCHIVE}"
SUMS_URL="${BASE_URL}/SHA256SUMS"
RELEASE_JSON_URL="${BASE_URL}/release.json"

if [ "$DRY_RUN" -eq 1 ]; then
  echo "rwc-pilot installer --dry-run (no network requests, no files written)"
  echo "  platform:     ${TARGET_LABEL}"
  echo "  tag:          ${TAG}"
  echo "  archive_url:  ${ARCHIVE_URL}"
  echo "  checksums:    ${SUMS_URL}"
  echo "  release_json: ${RELEASE_JSON_URL}"
  echo "  install_dir:  ${INSTALL_DIR}"
  echo "  verify_step:  SHA-256 verified against SHA256SUMS before extraction"
  if [ "$PI5_SYSTEMD" -eq 1 ]; then
    echo "  systemd_out:  ${SYSTEMD_OUT}"
    echo "--- BEGIN rwc-pilot.service ---"
    emit_systemd_unit
    echo "--- END rwc-pilot.service ---"
  fi
  exit 0
fi

if ! command -v curl >/dev/null 2>&1; then
  echo "install.sh: curl is required to download release artifacts" >&2
  exit 1
fi

TMP_DIR=$(mktemp -d "${TMPDIR:-/tmp}/rwc-pilot-install.XXXXXX")
cleanup() {
  rm -rf "$TMP_DIR"
}
trap cleanup EXIT INT TERM

echo "Downloading ${ARCHIVE_URL} ..."
curl -fsSL "$ARCHIVE_URL" -o "${TMP_DIR}/${ARCHIVE}"
curl -fsSL "$SUMS_URL" -o "${TMP_DIR}/SHA256SUMS"

EXPECTED_SHA=$(awk -v f="$ARCHIVE" '$2 == f { print $1; exit }' "${TMP_DIR}/SHA256SUMS")
if [ -z "$EXPECTED_SHA" ]; then
  echo "install.sh: ${ARCHIVE} not found in SHA256SUMS; aborting" >&2
  exit 1
fi

if command -v sha256sum >/dev/null 2>&1; then
  ACTUAL_SHA=$(sha256sum "${TMP_DIR}/${ARCHIVE}" | awk '{ print $1 }')
elif command -v shasum >/dev/null 2>&1; then
  ACTUAL_SHA=$(shasum -a 256 "${TMP_DIR}/${ARCHIVE}" | awk '{ print $1 }')
else
  echo "install.sh: neither sha256sum nor shasum found for SHA-256 verification" >&2
  exit 1
fi

if [ "$ACTUAL_SHA" != "$EXPECTED_SHA" ]; then
  echo "install.sh: SHA-256 mismatch for ${ARCHIVE} (expected ${EXPECTED_SHA}, got ${ACTUAL_SHA})" >&2
  exit 1
fi
echo "SHA-256 verified OK (${ACTUAL_SHA})"

tar -xzf "${TMP_DIR}/${ARCHIVE}" -C "${TMP_DIR}"
PKG_DIR="${TMP_DIR}/rwc-pilot-${VERSION}-${TARGET_LABEL}"
mkdir -p "$INSTALL_DIR"
cp "${PKG_DIR}/rwc-pilot" "${INSTALL_DIR}/rwc-pilot"
chmod +x "${INSTALL_DIR}/rwc-pilot"
echo "Installed: ${INSTALL_DIR}/rwc-pilot"

if [ -f "${PKG_DIR}/rwc-pilot-gui" ]; then
  cp "${PKG_DIR}/rwc-pilot-gui" "${INSTALL_DIR}/rwc-pilot-gui"
  chmod +x "${INSTALL_DIR}/rwc-pilot-gui"
  echo "Installed: ${INSTALL_DIR}/rwc-pilot-gui"
fi

if [ "$PI5_SYSTEMD" -eq 1 ]; then
  emit_systemd_unit > "$SYSTEMD_OUT"
  echo "Wrote systemd unit: ${SYSTEMD_OUT}"
  echo "Enable with: sudo systemctl daemon-reload && sudo systemctl enable --now rwc-pilot.service"
fi

echo "Done! Verify with: ${INSTALL_DIR}/rwc-pilot --version && ${INSTALL_DIR}/rwc-pilot --doctor"

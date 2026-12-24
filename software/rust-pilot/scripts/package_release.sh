#!/usr/bin/env sh
# Package release archives and SHA256SUMS for RealWorldClaw `rwc-pilot`.
# POSIX sh — works identically on macOS (arm64) and Linux (x86_64 / aarch64).
set -eu

VERSION=""
TARGET_LABEL=""
OUT_DIR=""
HEADLESS_BIN=""
GUI_BIN=""
ARCHIVE_FMT="tar.gz"

usage() {
  cat <<'EOF'
Usage: package_release.sh --version VER --target-label LABEL --out-dir DIR --bin PATH [--gui-bin PATH] [--zip]
EOF
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --version) VERSION="$2"; shift 2 ;;
    --target-label) TARGET_LABEL="$2"; shift 2 ;;
    --out-dir) OUT_DIR="$2"; shift 2 ;;
    --bin) HEADLESS_BIN="$2"; shift 2 ;;
    --gui-bin) GUI_BIN="$2"; shift 2 ;;
    --zip) ARCHIVE_FMT="zip"; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "package_release.sh: unknown option: $1" >&2; usage >&2; exit 2 ;;
  esac
done

if [ -z "$VERSION" ] || [ -z "$TARGET_LABEL" ] || [ -z "$OUT_DIR" ] || [ -z "$HEADLESS_BIN" ]; then
  echo "package_release.sh: missing required arguments" >&2
  usage >&2
  exit 2
fi

if [ ! -f "$HEADLESS_BIN" ]; then
  echo "package_release.sh: headless binary not found: $HEADLESS_BIN" >&2
  exit 1
fi
if [ -n "$GUI_BIN" ] && [ ! -f "$GUI_BIN" ]; then
  echo "package_release.sh: GUI binary not found: $GUI_BIN" >&2
  exit 1
fi

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
PILOT_ROOT=$(CDPATH= cd -- "$SCRIPT_DIR/.." && pwd)

mkdir -p "$OUT_DIR"
OUT_DIR=$(CDPATH= cd -- "$OUT_DIR" && pwd)

PKG_NAME="rwc-pilot-${VERSION}-${TARGET_LABEL}"
STAGE_PARENT=$(mktemp -d "${OUT_DIR}/._stage.XXXXXX")
STAGE_DIR="${STAGE_PARENT}/${PKG_NAME}"
cleanup() {
  rm -rf "$STAGE_PARENT"
}
trap cleanup EXIT INT TERM

mkdir -p "${STAGE_DIR}/scripts" "${STAGE_DIR}/docs"

cp "$HEADLESS_BIN" "${STAGE_DIR}/rwc-pilot"
chmod +x "${STAGE_DIR}/rwc-pilot"

GUI_NOTE="Headless binary included: ./rwc-pilot"
if [ -n "$GUI_BIN" ]; then
  cp "$GUI_BIN" "${STAGE_DIR}/rwc-pilot-gui"
  chmod +x "${STAGE_DIR}/rwc-pilot-gui"
  GUI_NOTE="Binaries included: ./rwc-pilot (headless) and ./rwc-pilot-gui (native 60 fps desktop UI)"
fi

cp "${PILOT_ROOT}/LICENSE" "${STAGE_DIR}/LICENSE"
cp "${PILOT_ROOT}/README.md" "${STAGE_DIR}/README.md"
cp "${PILOT_ROOT}/scripts/lerobot_to_parquet.py" "${STAGE_DIR}/scripts/lerobot_to_parquet.py"
cp "${PILOT_ROOT}/scripts/bridge_echo.py" "${STAGE_DIR}/scripts/bridge_echo.py"
cp "${PILOT_ROOT}/docs/BRIDGE_ROS2_DORA.md" "${STAGE_DIR}/docs/BRIDGE_ROS2_DORA.md"

cat > "${STAGE_DIR}/QUICKSTART.txt" <<EOF
RealWorldClaw rwc-pilot (${VERSION} / ${TARGET_LABEL})
======================================================
${GUI_NOTE}

IMPORTANT — DESIGN STAGE / VIRTUAL BUS VERIFIED ONLY:
Compiled with --features serial and verified on virtual Feetech bus / loopback;
physical desk servo field test is still pending and nothing is safety-certified.
Physical ports (--serial / --feetech-port / --setup-motors) stay locked unless you
explicitly pass --mode hardware-armed. Cloud VLMs and remote policy APIs stay locked
unless you explicitly pass --allow-paid-api AND set OPENAI_API_KEY or GEMINI_API_KEY.

30-Second Zero-Hardware Quickstart
----------------------------------
1. Run standalone host diagnostics (zero Python, zero cloud calls):
     ./rwc-pilot --doctor

2. Run deterministic 200 Hz FinRay (<= 8.0 N) tabletop pick-and-place simulation:
     ./rwc-pilot --sim-demo-pick

3. Run virtual Feetech STS3215/STS3250 bus bench test (PING, SYNC_WRITE, back-EMF drop):
     ./rwc-pilot --sim-feetech-bench

4. Run zero-hardware calibration, NAU7802 2-point & DS28E07 128 B ID-blob bench:
     ./rwc-pilot --sim-calibrate-bench

5. Run offline 127.0.0.1 action-chunk policy loopback & safety clamp proof:
     ./rwc-pilot --sim-policy-loopback

6. Run binary .rwcrec CRC-32 deterministic replay, DisarmSmoothly & Vetbook check:
     ./rwc-pilot --sim-replay-check

7. Start MCP server (stdio JSON-RPC 2.0) with governance mode + redacted JSONL audit log:
     ./rwc-pilot --headless --sim --mcp --mode sim-only --audit-log ./rwc-audit.jsonl
   Use --mode read-only for inspection + urgent stop_all only.

8. Export a Hugging Face LeRobot v3.0 dataset from host-simulated rollouts:
     ./rwc-pilot --export-lerobot ./rwc-h1a-sim-dataset --episodes 2 --with-frames
     python3 -B ./scripts/lerobot_to_parquet.py --check ./rwc-h1a-sim-dataset
   (Pass --lerobot-version v2 for legacy LeRobot v2.0 per-episode layout.)

9. Run offline 127.0.0.1 UDP/JSON bridge loopback proof (ROS 2 / dora-rs / Foxglove IPC):
     ./rwc-pilot --sim-bridge-loopback
   Or serve live UDP telemetry + subscribe via stdlib Python (see docs/BRIDGE_ROS2_DORA.md):
     ./rwc-pilot --headless --sim --bridge-udp 127.0.0.1:9450 --mode sim-only
     python3 -B ./scripts/bridge_echo.py --target 127.0.0.1:9450 --count 5

10. Run offline 127.0.0.1 OpenPI (pi0 / pi0.5) WebSocket + msgpack_numpy policy proof:
     ./rwc-pilot --sim-openpi-loopback --policy-protocol openpi-ws

11. Run zero-dep Foxglove MCAP v0 export & read-only foxglove.sdk.v1 WS proof:
     ./rwc-pilot --sim-mcap-check
     ./rwc-pilot --export-mcap ./h1a_sim.mcap
     ./rwc-pilot --headless --sim --foxglove-ws 127.0.0.1:8765

12. Run low-level safety hardening bench (ControlLease, pure terminations incl. POWER-001 15A/25A guard, TopologyLock, SafetyRamp):
     ./rwc-pilot --sim-safety-bench

13. Run 6-DOF SO-101 Feetech STS3215 virtual desk-arm bench (ID setup, gripper 500/250 protection, 6-D LeRobot v3 + OpenPI + MCAP):
     ./rwc-pilot --profile so101 --sim-so101-bench

14. Run native 60 fps desktop console (when rwc-pilot-gui is included):
     ./rwc-pilot-gui --sim

One-line installers (SHA256SUMS verified):
  macOS / Linux / Pi 5: curl -fsSL https://raw.githubusercontent.com/brianzhibo-design/RealWorldClaw/main/software/rust-pilot/scripts/install.sh | sh
  Windows (PowerShell): irm https://raw.githubusercontent.com/brianzhibo-design/RealWorldClaw/main/software/rust-pilot/scripts/install.ps1 | iex

License: Apache-2.0 (see LICENSE)
EOF

if [ "$ARCHIVE_FMT" = "zip" ]; then
  ARCHIVE_FILE="${PKG_NAME}.zip"
  (cd "$STAGE_PARENT" && zip -qr "${OUT_DIR}/${ARCHIVE_FILE}" "$PKG_NAME")
else
  ARCHIVE_FILE="${PKG_NAME}.tar.gz"
  (cd "$STAGE_PARENT" && tar -czf "${OUT_DIR}/${ARCHIVE_FILE}" "$PKG_NAME")
fi

hash_file() {
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$1"
  elif command -v shasum >/dev/null 2>&1; then
    shasum -a 256 "$1"
  else
    echo "package_release.sh: neither sha256sum nor shasum found" >&2
    exit 1
  fi
}

SUMS_FILE="${OUT_DIR}/SHA256SUMS"
TMP_SUMS="${OUT_DIR}/.SHA256SUMS.tmp"
if [ -f "$SUMS_FILE" ]; then
  grep -v "  ${ARCHIVE_FILE}\$" "$SUMS_FILE" > "$TMP_SUMS" || true
else
  : > "$TMP_SUMS"
fi
(cd "$OUT_DIR" && hash_file "$ARCHIVE_FILE") >> "$TMP_SUMS"
LC_ALL=C sort -k2 "$TMP_SUMS" > "$SUMS_FILE"
rm -f "$TMP_SUMS"

RELEASE_JSON="${OUT_DIR}/release.json"
if command -v python3 >/dev/null 2>&1; then
  RWC_OUT_DIR="$OUT_DIR" RWC_VERSION="$VERSION" python3 -B - <<'PY'
import datetime, json, os, pathlib

out_dir = pathlib.Path(os.environ["RWC_OUT_DIR"])
ver_raw = os.environ["RWC_VERSION"]
ver = ver_raw.lstrip("v")
tag = f"rust-pilot-{ver_raw}"
repo = "brianzhibo-design/RealWorldClaw"
base_url = f"https://github.com/{repo}/releases/download/{tag}"

assets = {}
sums_path = out_dir / "SHA256SUMS"
for line in sums_path.read_text(encoding="utf-8").splitlines():
    parts = line.strip().split()
    if len(parts) < 2:
        continue
    sha, fname = parts[0], parts[-1]
    fpath = out_dir / fname
    if not fpath.is_file():
        continue
    prefix = f"rwc-pilot-{ver_raw}-"
    stem = fname[len(prefix):] if fname.startswith(prefix) else fname
    for ext in (".tar.gz", ".zip"):
        if stem.endswith(ext):
            stem = stem[:-len(ext)]
            break
    assets[stem] = {
        "filename": fname,
        "bytes": fpath.stat().st_size,
        "sha256": sha,
        "url": f"{base_url}/{fname}",
    }

doc = {
    "schema": "rwc.release.v1",
    "tag": tag,
    "version": ver,
    "prerelease": True,
    "repo": repo,
    "generated_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    "checksums_url": f"{base_url}/SHA256SUMS",
    "assets": dict(sorted(assets.items())),
}
(out_dir / "release.json").write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
PY
fi

echo "Packaged: ${OUT_DIR}/${ARCHIVE_FILE}"
echo "Checksums: ${SUMS_FILE}"
if [ -f "$RELEASE_JSON" ]; then
  echo "Manifest:  ${RELEASE_JSON}"
fi

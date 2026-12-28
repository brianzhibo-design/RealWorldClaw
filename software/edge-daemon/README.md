# `rwc-edge` — Unified Namespace (UNS) Edge Telemetry & Remote-LAN Relay

Lightweight pure-stdlib edge daemon that bridges local fabrication hardware (such as a Bambu Lab P2S on a separate LAN) into a canonical **Unified Namespace (`rwc/<site>/<cell>/<device>/<channel>`)** over authenticated read-only HTTP (ideal over Tailscale / WireGuard / SSH tunnel).

## Security & Safety
- **Read-only telemetry + fail-safe E-STOP only** (`POST /uns/estop`); never initiates printing or heating.
- **Constant-time Bearer token auth** (`RWC_EDGE_TOKEN`) required on all `/uns/*` routes; refuses non-loopback binding without an explicit token.
- **Freshness TTL (`telemetry_ttl_s`)**: every topic reports `age_s` and `stale` so downstream Soul guards never trust stale sensor readings.

## Quick Start
```bash
# Offline simulation one-shot UNS snapshot
python3 -B software/edge-daemon/rwc_edge.py --collector mock_sim --once

# Run on a LAN host next to Bambu P2S (expose over Tailscale IP with explicit token)
export RWC_BAMBU_ACCESS_CODE="<8-digit-lan-code>"
export RWC_EDGE_TOKEN="<strong-random-token>"
python3 -B software/edge-daemon/rwc_edge.py \
  --collector bambu_lan --bambu-host <printer-lan-ip> --bambu-serial <serial> --bambu-live \
  --host <tailscale-ip> --port 8780
```

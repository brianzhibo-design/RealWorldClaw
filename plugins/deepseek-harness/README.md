# RealWorldClaw × DeepSeek Harness (`dsh`) Reference Host Adapter

Thin, harness-decoupled integration for running **RealWorldClaw** inside [DeepSeek Harness (`@deepseek-ai/dsh`, MIT)](https://github.com/deepseek-ai/deepseek-harness).

> **Design Principle**: DeepSeek Harness is in active developer preview. All RealWorldClaw invariants (M0–M3 memory, exact-Decimal budget reservation, thermal/device locks, physical metrology calibration, deterministic Rust actuator control, and offline point/line/surface swarm scheduling) live inside harness-agnostic pure-stdlib Python (`software/soul-runtime/`, `software/organ-loop/`) and Rust (`software/rust-pilot/`), exposed over standard **MCP** (`stdio`) and **`SKILL.md`**. This directory adds only declarative Cordis `--patch` overlays — zero fragile Node/Cordis internal coupling.

## Available Overlays

| Overlay File | Mounted MCP Namespaces | Purpose |
|---|---|---|
| `rwc.cordis.yml` | `mcp__rwc_soul__*`, `mcp__rwc_print__*` | Safe starter stack (Soul + Metrology + Mock Printer in `dry-run`) |
| `rwc-bambu-lan.cordis.yml` | `mcp__rwc_soul__*`, `mcp__rwc_print__*` | Live pure-stdlib Bambu Lab LAN + Dev Mode (reads env vars, `dry-run` default) |
| `rwc-pilot-arm.cordis.yml` | `mcp__rwc_pilot__*` | Deterministic Rust arm/actuator controller (`--headless --sim --mcp --read-only`) |
| `rwc-swarm-sim.cordis.yml` | `mcp__rwc_swarm__*` | Offline point/line/surface swarm scheduler MCP (`rwc-pilot swarm mcp --permission sim-only`) |
| `rwc-full-stack.cordis.yml` | `mcp__rwc_soul__*`, `mcp__rwc_print__*`, `mcp__rwc_pilot__*`, `mcp__rwc_swarm__*` | Full 4-server stack: Soul + Soul-Guarded Printer Bridge + Arm Pilot + Swarm Scheduler |

## Quickstart & Offline Full-Stack Verification

1. Install DeepSeek Harness (`Node.js` >= 24.22 recommended; tested on `@deepseek-ai/dsh@0.3.0-rc.5`):
   ```bash
   npm install -g @deepseek-ai/dsh@0.3.0-rc.5
   ```
2. Build `rwc-pilot` once if using the arm, swarm, or full-stack overlay:
   ```bash
   cargo build --release --manifest-path software/rust-pilot/Cargo.toml --locked -p rwc-pilot
   ```
3. Run the zero-token offline full-stack smoke test (validates all 5 overlays via `dsh --dump-config` when installed, spawns all 4 real stdio MCP servers, settles a synthetic metrology coupon via `rwc_soul`, reads the live shrinkage offset back through `rwc_print`, and exercises `rwc_pilot` + `rwc_swarm` including E-STOP):
   ```bash
   python3 -B plugins/deepseek-harness/verify_fullstack_dsh.py --require-dsh
   ```
4. Launch Web UI (local or over SSH tunnel) or headless CLI with your preferred model provider (DeepSeek, Gemini, Anthropic, OpenAI, OpenRouter):
   ```bash
   export RWC_RUNTIME_DIR=~/rwc-runtime
   dsh web --no-open --patch plugins/deepseek-harness/rwc-full-stack.cordis.yml
   ```

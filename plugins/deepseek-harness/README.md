# RealWorldClaw × DeepSeek Harness (`dsh`) Reference Host Adapter

Thin, harness-decoupled integration for running **RealWorldClaw** inside [DeepSeek Harness (`@deepseek-ai/dsh`, MIT)](https://github.com/deepseek-ai/deepseek-harness).

> **Design Principle**: DeepSeek Harness is in active developer preview. All RealWorldClaw invariants (M0–M3 memory, exact-Decimal budget reservation, thermal/device locks, and physical metrology calibration) live inside harness-agnostic pure-stdlib Python (`software/soul-runtime/` and `software/organ-loop/`), exposed over standard **MCP** (`stdio`) and **`SKILL.md`**. This directory adds only declarative Cordis `--patch` overlays — zero fragile Node/Cordis internal coupling.

## What Gets Mounted

| MCP Server | Namespace in `dsh` | Capabilities |
|---|---|---|
| `software/soul-runtime/rwc_soul_mcp.py` | `mcp__rwc_soul__*` | Injects compiled `<3000`-char M0–M2 context into MCP `instructions` on `initialize`; tools: `soul_compile`, `soul_safety_halt`, `soul_check_guard`, `soul_append_memory`, `soul_patch_state`, `metrology_compensate`, `metrology_settle` |
| `software/organ-loop/printer_bridge.py --mcp` | `mcp__rwc_print__*` | Multi-platform 3D printer safety bridge (`mock`, `moonraker`, `octoprint`, `prusalink`, `bambu-lan` pure-stdlib TLS MQTT/FTPS); tools: `printer_status`, `slice_and_check_stl`, `plan_print_job`, `start_print_job`, `emergency_stop`, `get_cad_compensation` |

## Quickstart

1. Install DeepSeek Harness (`Node.js` >= 24.22 recommended; tested on `@deepseek-ai/dsh@0.3.0-rc.5`):
   ```bash
   npm install -g @deepseek-ai/dsh@0.3.0-rc.5
   ```
2. Validate the composed overlay without booting an LLM or spending API credits:
   ```bash
   dsh --profile headless --dump-config --patch plugins/deepseek-harness/rwc.cordis.yml
   ```
3. Launch Web UI (local or over SSH tunnel) or headless CLI with your preferred model provider (DeepSeek, Gemini, Anthropic, OpenAI, OpenRouter):
   ```bash
   export RWC_RUNTIME_DIR=~/rwc-runtime
   dsh web --no-open --patch plugins/deepseek-harness/rwc.cordis.yml
   ```
4. For live Bambu Lab LAN + Developer Mode (read-only/dry-run until explicitly armed), source your `chmod 600 ~/.rwc-printer.env` outside git and use `--patch plugins/deepseek-harness/rwc-bambu-lan.cordis.yml`.

# RWC × DeepSeek Harness (`dsh`) Sovereign Adapter & Branded Profile

Thin, MIT-licensed Cordis integration for running **RWC** directly on top of [DeepSeek Harness (`@deepseek-ai/dsh`, MIT)](https://github.com/deepseek-ai/deepseek-harness).

> **Design Principle ("Borrow the Engine, Own the Soul & Brand")**: DeepSeek Harness provides the multi-session runtime, subagents, agent teams, scheduled autonomous heartbeats (`dsh-schedule`), `/goal` mode, multi-model switcher, and sandboxed shell. All RWC invariants (M0–M3 persistent Soul memory, exact-Decimal budget reservation, thermal/device locks, physical metrology calibration, deterministic Rust actuator control, and offline point/line/surface swarm scheduling) live inside harness-agnostic pure-stdlib Python (`software/soul-runtime/`, `software/organ-loop/`) and Rust (`software/rust-pilot/`), exposed over standard **MCP** (`stdio`) and **`SKILL.md`**.

## 1. Recommended: Install Dedicated `rwc` Branded Profile (1 Command)

Installs `@realworldclaw/dsh-plugin-rwc` into `~/.dsh/profiles/rwc`:
- **UI Brand Takeover, Interactive Sovereign Control Surface & Slimmed Profile**: disables `ui-brand-official`, upstream cloud account/login/log plugins, plugin-market/recommendation/feedback noise, Office document plugins, upstream OpenTelemetry, and tool-less chat presets — while keeping multi-session, subagents, schedules, `/goal`, CUA desktop control, BYOK multi-model API providers, and mounting RWC's emblem, sidebar/hero `RWC` identity, authenticated owner-only host routes (`GET /rwc/status`, `GET /rwc/memory`, `POST /rwc/estop`, `POST /rwc/settle-metrology`, and `GET /rwc/assets/{emblem,backdrop}.webp`), full-page **RWC Control** main panel (`sidebar.panellist` + `main`), and collapsible right-sidebar **RWC Control** tab (`sidebarRightTabs` + `sidebar.right.pane.tab`) with 2-step guarded global E-STOP, live M0–M2 digest & goal progress bars, active safety interlocks, interactive caliper metrology settlement drawer, and live M2 proven memory search.
- **Auto-Injected Persistent Soul & 5-Step Autonomous Loop (Multi-Session + Multi-Agent)**: registers a live `mtime`-invalidated `ctx.systemPrompt.section('rwc:sovereign-soul')` that compiles M0–M2 from `RWC_RUNTIME_DIR` + links `skills/rwc-{soul,workorder,contributor}` into `~/.dsh/skills/` so every new session and every subagent inherits RWC's physical-world exploration loop and current goal gap automatically.
- **All 4 RWC MCP Servers Live in Connectors UI**: enables `@deepseek-ai/dsh-client-ui-connectors` and mounts `rwc_soul` (7 tools), `rwc_print` (6 tools), `rwc_pilot` (4 tools), and `rwc_swarm` (6 tools) — **23 tools total** — via `@deepseek-ai/dsh-mcp-manager/server`.

```bash
# 1) Install DeepSeek Harness once (Node.js >= 24.22 recommended; tested on @deepseek-ai/dsh@0.3.0-rc.5)
npm install -g @deepseek-ai/dsh@0.3.0-rc.5

# 2) Build rwc-pilot once if using the arm + swarm MCP servers
cargo build --release --manifest-path software/rust-pilot/Cargo.toml --locked -p rwc-pilot

# 3) Install the dedicated RWC (`rwc`) profile
RWC_RUNTIME_DIR=~/rwc-runtime plugins/deepseek-harness/install_rwc_profile.sh

# 4) Launch RWC Web UI (multi-model BYOK: DeepSeek, OpenAI, Gemini, Anthropic, OpenRouter)
RWC_RUNTIME_DIR=~/rwc-runtime dsh --profile rwc --host 127.0.0.1 --port 8765
```

## 2. Standalone Declarative Overlays (`--patch`)

When running headless/CLI sessions without creating a dedicated profile, pass `--patch` **before** app-specific flags (`--no-open`, `--port`, etc.):

| Overlay File | Mounted MCP Namespaces | Purpose |
|---|---|---|
| `rwc.cordis.yml` | `mcp__rwc_soul__*`, `mcp__rwc_print__*` | Safe starter stack (Soul + Metrology + Mock Printer in `dry-run`) |
| `rwc-bambu-lan.cordis.yml` | `mcp__rwc_soul__*`, `mcp__rwc_print__*` | Live pure-stdlib Bambu Lab LAN + Dev Mode (reads env vars, `dry-run` default) |
| `rwc-pilot-arm.cordis.yml` | `mcp__rwc_pilot__*` | Deterministic Rust arm/actuator controller (`--headless --sim --mcp --read-only`) |
| `rwc-swarm-sim.cordis.yml` | `mcp__rwc_swarm__*` | Offline point/line/surface swarm scheduler MCP (`rwc-pilot swarm mcp --permission sim-only`) |
| `rwc-full-stack.cordis.yml` | `mcp__rwc_soul__*`, `mcp__rwc_print__*`, `mcp__rwc_pilot__*`, `mcp__rwc_swarm__*` | Full 4-server stack: Soul + Soul-Guarded Printer Bridge + Arm Pilot + Swarm Scheduler |

Example:
```bash
export RWC_RUNTIME_DIR=~/rwc-runtime
dsh --profile web --patch plugins/deepseek-harness/rwc-full-stack.cordis.yml --no-open
```

## 3. Zero-Token Offline Full-Stack Verification

Validates all 5 declarative overlays via `dsh --dump-config` (when installed), checks the `@realworldclaw/dsh-plugin-rwc` Cordis plugin manifest & ESM syntax, spawns all 4 real stdio MCP servers, settles a synthetic metrology coupon via `rwc_soul`, reads the live shrinkage offset back through `rwc_print`, and exercises `rwc_pilot` + `rwc_swarm` including lock-free E-STOP:

```bash
python3 -B plugins/deepseek-harness/verify_fullstack_dsh.py --require-dsh
```

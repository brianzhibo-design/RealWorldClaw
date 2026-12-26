# RealWorldClaw Antigravity Plugin (`plugins/antigravity/`)

> **Design Stage & Safe Default Notice:** RealWorldClaw hardware designs (`RWC-H1A`, v2 `1U` magnetic modules) are currently in the **design stage** (`0` physical prototypes built, printed, or tested; not safety-certified). This plugin launches `rwc-pilot` strictly in **headless host-simulation mode (`--sim --mode sim-only`)** — it never auto-arms physical serial ports or calls paid cloud APIs.

This directory packages a ready-to-install **Antigravity plugin** ([`plugin.json`](plugin.json) + [`mcp_config.json`](mcp_config.json)) that exposes `rwc-pilot`'s native stdio JSON-RPC 2.0 MCP server to Antigravity (and works verbatim with Claude Code, Cursor, and any MCP client that reads `mcpServers`).

---

## 30-Second Setup

### 1. Install the `rwc-pilot` binary (`v0.3.1`, standalone Rust binary with `--features serial`; virtual bus verified, physical desk servo field test pending)

- **macOS / Linux / Raspberry Pi 5** (from [GitHub Releases](https://github.com/brianzhibo-design/RealWorldClaw/releases)):
  ```sh
  curl -fsSL https://raw.githubusercontent.com/brianzhibo-design/RealWorldClaw/main/software/rust-pilot/scripts/install.sh | sh
  rwc-pilot --doctor
  ```
- **Windows (PowerShell)**:
  ```powershell
  irm https://raw.githubusercontent.com/brianzhibo-design/RealWorldClaw/main/software/rust-pilot/scripts/install.ps1 | iex
  rwc-pilot --doctor
  ```
- **Or build from source** (see [`software/rust-pilot/README.md`](../../software/rust-pilot/README.md)):
  ```sh
  cargo install --path software/rust-pilot/crates/rwc-pilot --locked
  ```

### 2. Install the plugin in Antigravity

Install globally (available in every workspace):

```sh
mkdir -p ~/.gemini/config/plugins
cp -R plugins/antigravity ~/.gemini/config/plugins/realworldclaw
```

Or install strictly inside one workspace:

```sh
mkdir -p .agents/plugins
cp -R plugins/antigravity .agents/plugins/realworldclaw
```

To pair the plugin with repository contributor rules & closed-loop verification workflow, also copy [`skills/rwc-contributor/SKILL.md`](../../skills/rwc-contributor/SKILL.md) (or work inside a clone of this repo, where [`AGENTS.md`](../../AGENTS.md) is discovered automatically).

### 3. Using `mcp_config.json` with other MCP clients (Claude Code / Cursor)

Merge [`mcp_config.json`](mcp_config.json) directly into your client's MCP configuration file. The server listens over stdio with:

```json
{
  "mcpServers": {
    "realworldclaw": {
      "command": "rwc-pilot",
      "args": ["--headless", "--sim", "--mcp", "--mode", "sim-only"]
    }
  }
}
```

---

## Safety Tiers & Hardware Opt-In

| Flag | What Is Allowed | Default in This Plugin? |
|---|---|---|
| `--mode read-only` | State inspection (`get_state`, `list_ports`) + unconditional `stop_all` | Optional (replace `sim-only` if you want zero simulated motion) |
| `--sim --mode sim-only` | Full headless kinematic simulation (`H1A` sim or `--profile so101` virtual bus bench; `v0.3.1` isolates `--profile so101` across status, GUI, and `8` SO-101 MCP tools with zero H1A bleed; earlier `v0.3.0` binaries shared H1A defaults on interactive status/MCP), zero physical ports touched | **Yes (default)** |
| `--mode hardware-armed` | `v0.3.1` enables `--features serial` across all 4 release platforms and adds rate-limited `FeetechLiveController` (`<= 16 deg/s`) + `rwc.organ_trial.v1` trial telemetry (verified on virtual Feetech bus & PTY loopback; physical desk servo field test still pending; earlier `v0.3.0` binaries omitted `--features serial`) | **Never enabled by default** |

- **Paid cloud LLM adapters** (`gpt-6.1-terra`, `Gemini Live`) remain strictly blocked unless the operator explicitly passes `--allow-paid-api` and sets the corresponding API key environment variable.
- For contributing new `1U` magnetic modules or repository PRs, see [`AGENTS.md`](../../AGENTS.md) and [`hardware/modules/_template/README.md`](../../hardware/modules/_template/README.md).

## Summary

<!-- What changed and why? Link related issue(s) or AGENT_TASKS.json task ID / 1U module slug. -->

- **Task ID / Module Slug**: <!-- e.g. `rwc-task-04`, `env-sense-1u`, or N/A -->
- **Related Issue**: <!-- Fixes #... -->

## Type of Change

- [ ] Hardware / CAD / KiCad (`hardware/`)
- [ ] New or updated v2 `1U` magnetic module (`hardware/modules/`)
- [ ] Software / Rust / Firmware / Bridges / Sim (`software/`)
- [ ] Web / MCP (`frontend/`, `mcp/`)
- [ ] Docs / Governance / Agent Layer / CI (`DECISIONS.md`, `docs/`, `AGENTS.md`, `scripts/`, `plugins/`)
- [ ] Physical prototype / bench test measurements (`Level 2 -> Level 3`)

## Verification (Single-Command PR Gate)

Run the diff-aware gate locally and paste the Markdown checklist below:

```sh
python3 -B scripts/agent_pr_gate.py --base origin/main --run --markdown
```

<!-- Paste output of `scripts/agent_pr_gate.py --base origin/main --run --markdown` here -->

## Third-Party Review (Claude / GPT — Optional)

<!-- For internal high-impact changes reviewed under docs/governance/RWC-GOVERNANCE.md; external contributors may leave N/A. -->

- **Reviewer**: <!-- Claude / GPT (Codex) / N/A -->
- **Verdict**: <!-- PASS / CONDITIONAL / BLOCK / N/A -->
- **Notes / Blocking Items Resolved**: <!-- Concise summary or N/A -->

## Honesty & Red-Line Checklist

- [ ] `python3 -B scripts/agent_pr_gate.py --base origin/main --run` passes with `0` guard failures.
- [ ] **Honest hardware status**: zero fabricated bench measurements, zero claims of physical testing unless real photos/logs are attached, and zero unapproved Gerber/PnP fabrication exports.
- [ ] **No generated-file drift**: manifests (`build_manifests.py`), URDF/MJCF (`generate_description.py`), and KiCad schematics (`tools/build.py`) were regenerated from source, not hand-patched.
- [ ] **No stray files**: zero `__pycache__`, `.pyc`, `.DS_Store`, `.kicad_prl`, Cargo `target/`, or local machine paths.
- [ ] **Licensing & DCO**: commits are signed off (`git commit -s`) and directory licenses (`LICENSING.md`) are preserved.
- [ ] **What remains untested on physical hardware** is explicitly noted above (if applicable).

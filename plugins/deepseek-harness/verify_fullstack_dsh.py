#!/usr/bin/env python3
"""Offline zero-token E2E verifier for the 4-server RealWorldClaw x DeepSeek Harness stack.

Validates:
1) Declarative Cordis overlay composition via `dsh --profile headless --dump-config --patch ...`
   (required when `--require-dsh` is passed; auto-checked whenever `dsh` is installed).
2) Live stdio JSON-RPC 2.0 boot, `initialize`, `tools/list`, cross-MCP shared calibration
   state (`rwc_soul` -> `PRINTER_CALIBRATION.json` -> `rwc_print`), fail-closed guards,
   arm sim state + E-STOP (`rwc_pilot`), and offline point/line/surface swarm state +
   lock-free E-STOP (`rwc_swarm`).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
from typing import Any

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
OVERLAY_DIR = pathlib.Path(__file__).resolve().parent

OVERLAY_EXPECTATIONS: dict[str, tuple[str, ...]] = {
    "rwc.cordis.yml": ("rwc_soul", "rwc_print"),
    "rwc-bambu-lan.cordis.yml": ("rwc_soul", "rwc_print"),
    "rwc-pilot-arm.cordis.yml": ("rwc_pilot",),
    "rwc-swarm-sim.cordis.yml": ("rwc_swarm",),
    "rwc-full-stack.cordis.yml": ("rwc_soul", "rwc_print", "rwc_pilot", "rwc_swarm"),
}


def _seed_ephemeral_runtime(runtime_dir: pathlib.Path, photo_path: pathlib.Path) -> pathlib.Path:
    template_path = REPO_ROOT / "software" / "soul-runtime" / "IDENTITY.template.md"
    (runtime_dir / "IDENTITY.local.md").write_text(
        template_path.read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (runtime_dir / "GOALS.json").write_text(
        json.dumps(
            {
                "schema_version": "0.1",
                "updated_at": "2026-12-27T00:00:00Z",
                "north_star": "RWC autonomous physical-world embodiment",
                "goals": [
                    {
                        "id": "G2",
                        "title": "First physical loop",
                        "priority": 0,
                        "status": "in_progress",
                        "progress": 0.0,
                        "acceptance_criteria": ["verified"],
                        "acceptance_evidence": None,
                        "subgoals": [],
                    }
                ],
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (runtime_dir / "WORLD_STATE.json").write_text(
        json.dumps(
            {
                "schema_version": "0.1",
                "instance_id": "dsh-fullstack-smoke",
                "updated_at": "2026-12-27T00:00:00Z",
                "hardware": {
                    "primary_fabricator": {
                        "model": "Bambu Lab P2S",
                        "nozzle_mm": 0.4,
                        "connection_mode": "offline",
                        "actuation_policy": "read_only",
                        "telemetry_verified": False,
                        "telemetry_observed_at": None,
                        "observed_nozzle_temp_c": None,
                        "observed_bed_temp_c": None,
                    },
                    "hardware_built": True,
                },
                "budget": {
                    "account_bound": False,
                    "currency": "USD",
                    "single_tx_limit": "0.0000",
                    "daily_limit": "0.0000",
                    "daily_spent": "0.0000",
                    "last_spend_date": "2026-12-27",
                    "reserved_txs": {},
                    "committed_tx_ids": [],
                },
                "safety_limits": {
                    "max_nozzle_temp_c": 260.0,
                    "max_bed_temp_c": 100.0,
                    "telemetry_ttl_s": 300,
                    "require_human_for_physical_actuation": True,
                    "estop_active": False,
                },
                "watchdog": {
                    "consecutive_failures": 0,
                    "stagnant_steps": 0,
                    "last_open_units": None,
                    "last_total_units": None,
                    "best_open_units": None,
                    "escalated": False,
                    "escalation_id": None,
                    "escalation_reason": None,
                    "used_review_hashes": [],
                },
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (runtime_dir / "PROVEN_MEMORY.jsonl").write_text("", encoding="utf-8")
    (runtime_dir / "WORK_ORDERS").mkdir(exist_ok=True)
    wo_path = runtime_dir / "WORK_ORDERS" / "WO-SMOKE-001.json"
    wo_path.write_text(
        json.dumps(
            {
                "id": "wo-smoke-001",
                "work_order_id": "WO-SMOKE-001",
                "status": "in_progress",
                "printer": {
                    "model": "Bambu Lab P2S",
                    "nozzle_mm": 0.4,
                    "loaded_filament_material": "PLA",
                },
                "pre_registered_acceptance_criteria": {
                    "overall_x_width_mm": {"nominal": 22.40, "pass_range_mm": [22.15, 22.65]},
                    "overall_y_length_mm": {"nominal": 32.20, "pass_range_mm": [31.95, 32.45]},
                    "dovetail_stub_z_height_mm": {"nominal": 5.80, "pass_range_mm": [5.60, 6.00]},
                    "center_pilot_hole_diameter_mm": {
                        "nominal": 6.20,
                        "pass_range_mm": [5.85, 6.40],
                    },
                    "visual_defects": {"criterion": "0 corner warping"},
                },
                "acceptance_evidence": None,
                "verdict": "PENDING",
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    photo_path.write_bytes(b"\xff\xd8\xff\xe0SMOKE_JPEG\xff\xd9")
    return wo_path


def _check_dsh_overlays(require_dsh: bool) -> dict[str, Any]:
    dsh_bin = shutil.which("dsh")
    if dsh_bin is None:
        if require_dsh:
            raise RuntimeError("--require-dsh set, but `dsh` was not found on PATH")
        # Fallback: verify all overlay files exist and declare expected serverName entries.
        checked: dict[str, list[str]] = {}
        for filename, expected_servers in OVERLAY_EXPECTATIONS.items():
            text = (OVERLAY_DIR / filename).read_text(encoding="utf-8")
            for srv in expected_servers:
                if f"serverName: {srv}" not in text:
                    raise AssertionError(f"{filename} missing serverName: {srv}")
            checked[filename] = list(expected_servers)
        return {"dsh_installed": False, "mode": "static_yaml_check", "overlays": checked}

    checked = {}
    for filename, expected_servers in OVERLAY_EXPECTATIONS.items():
        overlay_path = OVERLAY_DIR / filename
        proc = subprocess.run(
            [dsh_bin, "--profile", "headless", "--dump-config", "--patch", str(overlay_path)],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"dsh --dump-config failed for {filename} (rc={proc.returncode}): {proc.stderr}"
            )
        for srv in expected_servers:
            if f"serverName: {srv}" not in proc.stdout:
                raise AssertionError(f"dsh composed output for {filename} missing {srv}")
        checked[filename] = list(expected_servers)
    return {"dsh_installed": True, "mode": "live_dsh_dump_config", "overlays": checked}


def _run_mcp_session(
    cmd: list[str],
    requests: list[dict[str, Any]],
    *,
    env: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    full_env = os.environ.copy()
    if env:
        full_env.update(env)
    payload = "".join(json.dumps(req, separators=(",", ":")) + "\n" for req in requests)
    proc = subprocess.run(
        cmd,
        input=payload,
        cwd=str(REPO_ROOT),
        env=full_env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"MCP server {cmd} exited {proc.returncode}; stderr={proc.stderr.strip()[:500]}"
        )
    responses: list[dict[str, Any]] = []
    for line in proc.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        responses.append(json.loads(line))
    return responses


def _decode_tool_json(resp: dict[str, Any], *, expect_error: bool = False) -> dict[str, Any]:
    if "error" in resp:
        raise AssertionError(f"Unexpected JSON-RPC error: {resp['error']}")
    result = resp["result"]
    is_err = bool(result.get("isError"))
    if is_err != expect_error:
        raise AssertionError(f"Expected isError={expect_error}, got {result}")
    text = result["content"][0]["text"]
    return json.loads(text)


def verify_fullstack(*, pilot_bin: pathlib.Path, require_dsh: bool) -> dict[str, Any]:
    if not pilot_bin.is_file():
        raise FileNotFoundError(
            f"rwc-pilot binary not found at {pilot_bin}; build with "
            "`cargo build --release --manifest-path software/rust-pilot/Cargo.toml`"
        )

    dsh_report = _check_dsh_overlays(require_dsh=require_dsh)

    # Verify @realworldclaw/dsh-plugin-rwc package manifest, bundled assets, JS files, and installer syntax
    plugin_dir = OVERLAY_DIR / "rwc-harness-plugin"
    pkg = json.loads((plugin_dir / "package.json").read_text(encoding="utf-8"))
    assert pkg["name"] == "@realworldclaw/dsh-plugin-rwc"
    assert pkg.get("exports", {}).get("./assets/*") == "./lib/assets/*"
    assert (plugin_dir / "lib" / "index.js").is_file()
    assert (plugin_dir / "lib" / "client.js").is_file()
    bundled_asset_pairs = (
        (
            plugin_dir / "lib" / "assets" / "emblem.webp",
            REPO_ROOT / "frontend" / "public" / "images" / "rwc" / "rwc-emblem.webp",
        ),
        (
            plugin_dir / "lib" / "assets" / "backdrop.webp",
            REPO_ROOT / "frontend" / "public" / "images" / "rwc" / "rwc-harness-backdrop.webp",
        ),
    )
    plugin_asset_hashes: dict[str, str] = {}
    for bundled_path, canonical_path in bundled_asset_pairs:
        assert bundled_path.is_file(), f"Missing bundled plugin asset: {bundled_path}"
        assert canonical_path.is_file(), f"Missing canonical frontend asset: {canonical_path}"
        bundled_sha = hashlib.sha256(bundled_path.read_bytes()).hexdigest()
        canonical_sha = hashlib.sha256(canonical_path.read_bytes()).hexdigest()
        assert bundled_sha == canonical_sha, (
            f"Bundled asset SHA-256 mismatch for {bundled_path.name}: "
            f"{bundled_sha} != {canonical_sha}"
        )
        plugin_asset_hashes[bundled_path.name] = bundled_sha
    installer = OVERLAY_DIR / "install_rwc_profile.sh"
    assert installer.is_file()
    bash_check = subprocess.run(["bash", "-n", str(installer)], capture_output=True, text=True, check=False)
    assert bash_check.returncode == 0, bash_check.stderr
    node_bin = shutil.which("node")
    if node_bin:
        for rel in ("lib/index.js", "lib/client.js"):
            nc = subprocess.run([node_bin, "--check", str(plugin_dir / rel)], capture_output=True, text=True, check=False)
            assert nc.returncode == 0, f"node --check failed for {rel}: {nc.stderr}"

    with tempfile.TemporaryDirectory(prefix="rwc-dsh-fullstack-") as td:
        tmp = pathlib.Path(td)
        runtime_dir = tmp / "runtime"
        runtime_dir.mkdir()
        photo_path = tmp / "coupon_top.jpg"
        wo_path = _seed_ephemeral_runtime(runtime_dir, photo_path)

        if node_bin:
            plugin_probe = subprocess.run(
                [
                    node_bin,
                    "--input-type=module",
                    "-e",
                    (
                        "import assert from 'node:assert/strict';"
                        "import { pathToFileURL } from 'node:url';"
                        "const mod = await import(pathToFileURL(process.argv[1]).href);"
                        "assert.equal(mod.RWC_ASSET_EMBLEM_PATH, '/rwc/assets/emblem.webp');"
                        "assert.equal(mod.RWC_ASSET_BACKDROP_PATH, '/rwc/assets/backdrop.webp');"
                        "const live = mod.readRwcRuntimeStatus(process.argv[2]);"
                        "assert.equal(live.ok, true);"
                        "assert.equal(live.runtime.initialized, true);"
                        "assert.ok(live.soul.m0RedlineCount >= 6);"
                        "assert.equal(live.safety.actuationPolicy, 'read_only');"
                        "assert.equal(live.workOrders.items[0].printedNotCertified, true);"
                        "assert.ok(live.pulse && typeof live.pulse === 'object', 'live.pulse must be populated');"
                        "assert.ok(['P0_SAFETY', 'P1_ACCEPTANCE', 'P2_GOAL_GAP', 'IDLE_COMPLETE'].includes(live.pulse.priority));"
                        "assert.equal(typeof live.pulse.action_kind, 'string');"
                        "assert.ok(live.pulse.action_kind.length > 0);"
                        "assert.equal(typeof live.pulse.lineage_id, 'string');"
                        "assert.match(live.pulse.lineage_id, /^[0-9a-f]{16}$/);"
                        "assert.ok(Array.isArray(live.pulse.recommended_tools) && live.pulse.recommended_tools.length > 0);"
                        "assert.equal(typeof live.pulse.requires_human, 'boolean');"
                        "assert.equal(typeof live.pulse.reason, 'string');"
                        "assert.ok(live.pulse.reason.length > 0);"
                        "assert.equal(typeof live.pulse.open_units, 'number');"
                        "assert.equal(typeof live.pulse.total_units, 'number');"
                        "assert.equal(typeof live.pulse.goal_gap, 'number');"
                        "const uninit = mod.readRwcRuntimeStatus(process.argv[3]);"
                        "assert.equal(uninit.ok, true);"
                        "assert.equal(uninit.runtime.initialized, false);"
                        "assert.equal(uninit.pulse, null);"
                        "assert.equal(uninit.safety.actuationPolicy, 'read_only');"
                    ),
                    str(plugin_dir / "lib" / "index.js"),
                    str(runtime_dir),
                    str(tmp / "uninitialized-runtime"),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            assert plugin_probe.returncode == 0, f"rwc-harness-plugin status probe failed: {plugin_probe.stderr}"

        # 1) rwc_soul: initialize M0-M2 context + fail-closed device guard + metrology_settle
        soul_resps = _run_mcp_session(
            [sys.executable, "-B", str(REPO_ROOT / "software/soul-runtime/rwc_soul_mcp.py")],
            [
                {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {
                        "name": "soul_check_guard",
                        "arguments": {"action": "work_order_device"},
                    },
                },
                {
                    "jsonrpc": "2.0",
                    "id": 4,
                    "method": "tools/call",
                    "params": {
                        "name": "metrology_settle",
                        "arguments": {
                            "work_order": str(wo_path),
                            "measurements": {
                                "overall_x_width_mm": 22.35,
                                "overall_y_length_mm": 32.15,
                                "dovetail_stub_z_height_mm": 5.76,
                                "center_pilot_hole_diameter_mm": 6.02,
                                "visual_defects": True,
                            },
                            "photo_paths": [str(photo_path)],
                        },
                    },
                },
            ],
            env={"RWC_RUNTIME_DIR": str(runtime_dir)},
        )
        soul_instr = soul_resps[0]["result"]["instructions"]
        assert "Owner-Only M0" in soul_instr and len(soul_instr) < 3000
        soul_tools = sorted(t["name"] for t in soul_resps[1]["result"]["tools"])
        assert len(soul_tools) >= 7
        guard_data = _decode_tool_json(soul_resps[2], expect_error=True)
        assert guard_data["allowed"] is False and guard_data["code"] == "PHYSICAL_ACTUATION_LOCKED", guard_data
        settle_data = _decode_tool_json(soul_resps[3])
        assert settle_data["verdict"] == "PASS", settle_data

        # 2) rwc_print: initialize + status + cross-MCP get_cad_compensation + emergency_stop
        print_resps = _run_mcp_session(
            [
                sys.executable,
                "-B",
                str(REPO_ROOT / "software/organ-loop/printer_bridge.py"),
                "--mcp",
                "--backend",
                "mock",
                "--mode",
                "dry-run",
                "--soul-root",
                str(runtime_dir),
            ],
            [
                {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {"name": "printer_status", "arguments": {}},
                },
                {
                    "jsonrpc": "2.0",
                    "id": 4,
                    "method": "tools/call",
                    "params": {
                        "name": "get_cad_compensation",
                        "arguments": {
                            "printer_model": "Bambu Lab P2S",
                            "material": "PLA",
                            "nozzle_mm": 0.4,
                            "axis": "inner_hole_mm",
                            "nominal_mm": 6.20,
                        },
                    },
                },
                {
                    "jsonrpc": "2.0",
                    "id": 5,
                    "method": "tools/call",
                    "params": {"name": "emergency_stop", "arguments": {}},
                },
            ],
        )
        print_tools = sorted(t["name"] for t in print_resps[1]["result"]["tools"])
        assert "get_cad_compensation" in print_tools and "emergency_stop" in print_tools
        print_status = _decode_tool_json(print_resps[2])
        assert print_status["backend"] == "mock" and print_status["state"] == "idle", print_status
        comp = _decode_tool_json(print_resps[3])
        assert comp["calibrated"] is True, comp
        assert abs(comp["cad_offset_mm"] - 0.18) < 1e-6, comp
        assert abs(comp["compensated_cad_mm"] - 6.38) < 1e-6, comp
        print_estop = _decode_tool_json(print_resps[4])
        assert print_estop["ok"] is True and print_estop["state"] == "emergency_stopped", print_estop

        # 3) rwc_pilot: read-only arm sim MCP
        pilot_resps = _run_mcp_session(
            [str(pilot_bin), "--headless", "--sim", "--mcp", "--read-only"],
            [
                {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {"name": "get_state", "arguments": {}},
                },
                {
                    "jsonrpc": "2.0",
                    "id": 4,
                    "method": "tools/call",
                    "params": {"name": "stop_all", "arguments": {}},
                },
            ],
        )
        pilot_tools = sorted(t["name"] for t in pilot_resps[1]["result"]["tools"])
        assert set(pilot_tools) >= {"get_state", "list_ports", "get_scene_objects", "stop_all"}
        pilot_state = _decode_tool_json(pilot_resps[2])
        assert pilot_state["active_brain"] == "mcp" and "base" in pilot_state, pilot_state
        pilot_estop = _decode_tool_json(pilot_resps[3])
        assert pilot_estop["ok"] is True and pilot_estop["code"] == "OK", pilot_estop

        # 4) rwc_swarm: offline point/line/surface scheduler MCP (sim-only)
        swarm_resps = _run_mcp_session(
            [str(pilot_bin), "swarm", "mcp", "--permission", "sim-only"],
            [
                {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {"name": "get_swarm_state", "arguments": {"view": "summary"}},
                },
                {
                    "jsonrpc": "2.0",
                    "id": 4,
                    "method": "tools/call",
                    "params": {
                        "name": "stop_all",
                        "arguments": {"reason": "dsh-fullstack-smoke"},
                    },
                },
            ],
        )
        swarm_tools = sorted(t["name"] for t in swarm_resps[1]["result"]["tools"])
        assert len(swarm_tools) == 6, swarm_tools
        assert set(swarm_tools) == {
            "get_swarm_state",
            "stop_all",
            "swarm_define_corridor",
            "swarm_grant_ticket",
            "swarm_set_exclusion_zone",
            "swarm_set_surface_quota",
        }
        swarm_state = _decode_tool_json(swarm_resps[2])
        assert (
            swarm_state["ok"] is True
            and swarm_state["mode"] == "sim-only"
            and swarm_state["nodes"]["total"] == 16
            and swarm_state["estop_latched"] is False
        ), swarm_state
        swarm_estop = _decode_tool_json(swarm_resps[3])
        assert (
            swarm_estop["ok"] is True
            and swarm_estop["estop_latched"] is True
            and swarm_estop["ai_can_reset"] is False
        ), swarm_estop

        return {
            "ok": True,
            "dsh": dsh_report,
            "plugin_assets": plugin_asset_hashes,
            "servers": {
                "rwc_soul": {
                    "tools": len(soul_tools),
                    "instructions_chars": len(soul_instr),
                    "fail_closed_device_guard": True,
                    "metrology_settle_verdict": settle_data["verdict"],
                },
                "rwc_print": {
                    "tools": len(print_tools),
                    "cross_mcp_inner_hole_compensated_mm": comp["compensated_cad_mm"],
                    "estop_ok": True,
                },
                "rwc_pilot": {"tools": len(pilot_tools), "read_only_sim_ok": True},
                "rwc_swarm": {"tools": len(swarm_tools), "sim_only_estop_ok": True},
            },
        }


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify RWC x DeepSeek Harness 4-MCP full stack.")
    parser.add_argument(
        "--pilot-bin",
        default=str(REPO_ROOT / "software/rust-pilot/target/release/rwc-pilot"),
        help="Path to compiled rwc-pilot binary",
    )
    parser.add_argument(
        "--require-dsh",
        action="store_true",
        help="Fail if `dsh` CLI is not installed on PATH",
    )
    args = parser.parse_args()
    report = verify_fullstack(
        pilot_bin=pathlib.Path(args.pilot_bin),
        require_dsh=args.require_dsh,
    )
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

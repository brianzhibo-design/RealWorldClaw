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
    "rwc-bambu-cloud.cordis.yml": ("rwc_soul", "rwc_print"),
    "rwc-pilot-arm.cordis.yml": ("rwc_pilot",),
    "rwc-swarm-sim.cordis.yml": ("rwc_swarm",),
    "rwc-full-stack.cordis.yml": ("rwc_soul", "rwc_fab", "rwc_print", "rwc_pilot", "rwc_swarm"),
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
                "print_stage": "PRINTED_100PCT_AWAITING_PHYSICAL_METROLOGY",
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


def _verify_plugin_interactive_http(
    *,
    node_bin: str,
    plugin_index: pathlib.Path,
    http_runtime: pathlib.Path,
    uninit_runtime: pathlib.Path,
    pilot_bin: pathlib.Path,
) -> dict[str, Any]:
    """Exercise all interactive host routes over a real loopback HTTP server."""
    evidence_dir = http_runtime / "WORK_ORDERS" / "evidence"
    evidence_dir.mkdir(parents=True, exist_ok=True)
    ev_photo = evidence_dir / "WO-SMOKE-001_finished.jpg"
    ev_photo.write_bytes(b"\xff\xd8\xff\xe0EVIDENCE_JPEG\xff\xd9")
    outside_photo = http_runtime.parent / "outside_secret.jpg"
    outside_photo.write_bytes(b"\xff\xd8\xff\xe0OUTSIDE_JPEG\xff\xd9")
    symlink_photo = evidence_dir / "symlink_escape.jpg"
    symlink_photo.symlink_to(outside_photo)

    # Seed active + superseded M2 entries for GET /rwc/memory testing
    seed_memories = [
        {
            "id": "pm-con-001",
            "kind": "constraint",
            "claim": "Bambu Lab P2S nozzle ceiling stays at 260C for PLA/PETG",
            "evidence": "cmd:check-guard exit=0 date=2026-12-27",
            "verified_at": "2026-12-27T01:00:00Z",
            "status": "active",
            "superseded_by": None,
            "tags": ["hardware", "thermal", "p2s"],
        },
        {
            "id": "pm-pit-001",
            "kind": "pitfall",
            "claim": "PLA inner pilot holes shrink by 0.18mm on 0.4mm nozzle",
            "evidence": "wo-smoke-000 caliper 6.02mm vs 6.20mm date=2026-12-27",
            "verified_at": "2026-12-27T02:00:00Z",
            "status": "active",
            "superseded_by": None,
            "tags": ["hardware", "metrology", "pla"],
        },
        {
            "id": "pm-old-001",
            "kind": "fact",
            "claim": "Superseded legacy nozzle estimate should stay hidden",
            "evidence": "cmd:old-check exit=0 date=2026-12-26",
            "verified_at": "2026-12-26T01:00:00Z",
            "status": "superseded",
            "superseded_by": "pm-con-001",
            "tags": ["hardware", "thermal"],
        },
    ]
    (http_runtime / "PROVEN_MEMORY.jsonl").write_text(
        "".join(json.dumps(rec, ensure_ascii=False) + "\n" for rec in seed_memories),
        encoding="utf-8",
    )

    node_script = r"""
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import http from 'node:http';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

const [pluginPath, runtimeDir, uninitDir, soulScript, metrologyScript, printerBridgeScript, pilotBin] = process.argv.slice(1);
const mod = await import(pathToFileURL(pluginPath).href);

assert.equal(mod.RWC_STATUS_PATH, '/rwc/status');
assert.equal(mod.RWC_EDGE_PATH, '/rwc/edge');
assert.equal(mod.RWC_MEMORY_PATH, '/rwc/memory');
assert.equal(mod.RWC_ESTOP_PATH, '/rwc/estop');
assert.equal(mod.RWC_SETTLE_METROLOGY_PATH, '/rwc/settle-metrology');
assert.equal(mod.RWC_WO_ISSUE_LINK_PATH, '/rwc/wo/issue-link');
assert.equal(mod.RWC_WO_PAGE_PATH, '/rwc/wo');
assert.equal(mod.RWC_WO_SUBMIT_PATH, '/rwc/wo/submit');
assert.equal(mod.RWC_WO_ARUCO_MEASURE_PATH, '/rwc/wo/aruco-measure');
assert.equal(mod.RWC_ARUCO_MAT_PATH, '/rwc/aruco-mat.svg');
assert.equal(mod.RWC_FAB_ADAPTERS_PATH, '/rwc/fab/adapters');
assert.equal(mod.RWC_FAB_QUOTE_PATH, '/rwc/fab/quote');
assert.equal(mod.RWC_FAB_CREDENTIALS_PATH, '/rwc/fab/credentials');
assert.equal(mod.RWC_FAB_ORDER_PACK_PATH, '/rwc/fab/order-pack');
assert.equal(mod.RWC_FAB_ORDER_PACK_FILE_PATH, '/rwc/fab/order-pack/file');
assert.equal(mod.RWC_FAB_PCB_SVG_PATH, '/rwc/fab/pcb-svg');
assert.equal(mod.RWC_ROUTER_PROVIDERS_PATH, '/rwc/router/providers');
assert.equal(mod.RWC_ROUTER_ROUTE_PATH, '/rwc/router/route');
assert.equal(mod.RWC_ROUTER_CREDENTIALS_PATH, '/rwc/router/credentials');
assert.equal(mod.RWC_ROUTER_ORDERS_PATH, '/rwc/router/orders');
assert.equal(mod.RWC_ROUTER_ORDERS_ADVANCE_PATH, '/rwc/router/orders/advance');
assert.equal(mod.RWC_FLEET_DEVICES_PATH, '/rwc/fleet/devices');
assert.equal(mod.RWC_FLEET_REMOVE_PATH, '/rwc/fleet/remove');
assert.equal(mod.RWC_FLEET_STATUS_PATH, '/rwc/fleet/status');
assert.equal(mod.RWC_PRINTER_STATUS_PATH, '/rwc/printer/status');
assert.equal(mod.RWC_PRINTER_COMMAND_PATH, '/rwc/printer/command');
assert.equal(mod.RWC_PRINTER_SLICE_PATH, '/rwc/printer/slice');
assert.equal(mod.RWC_PRINTER_CAMERA_CONFIG_PATH, '/rwc/printer/camera/config');
assert.equal(mod.RWC_PRINTER_CAMERA_STREAM_PATH, '/rwc/printer/camera/stream');
assert.equal(mod.RWC_PRINTER_CAMERA_SNAPSHOT_PATH, '/rwc/printer/camera/snapshot');
assert.equal(mod.RWC_ASSET_EMBLEM_PATH, '/rwc/assets/emblem.webp');
assert.equal(mod.RWC_ASSET_BACKDROP_PATH, '/rwc/assets/backdrop.webp');
assert.equal(mod.RWC_FAVICON_PATH, '/favicon.svg');
assert.equal(mod.RWC_FAVICON_DARK_PATH, '/favicon-dark.svg');
assert.equal(mod.RWC_MANIFEST_PATH, '/manifest.webmanifest');

const live = mod.readRwcRuntimeStatus(runtimeDir, { soulScript });
assert.equal(live.ok, true);
assert.equal(live.runtime.initialized, true);
assert.ok(live.soul.m0RedlineCount >= 6);
assert.equal(live.safety.actuationPolicy, 'read_only');
assert.equal(live.workOrders.items[0].printedNotCertified, true);
assert.equal(live.workOrders.items[0].filename, 'WO-SMOKE-001.json');
assert.ok(Array.isArray(live.workOrders.items[0].criteria) && live.workOrders.items[0].criteria.length >= 5);
assert.deepEqual(live.workOrders.evidencePhotos.map(p => p.filename), ['WO-SMOKE-001_finished.jpg']);
assert.ok(live.pulse && typeof live.pulse === 'object', 'live.pulse must be populated');
assert.ok(['P0_SAFETY', 'P1_ACCEPTANCE', 'P2_GOAL_GAP', 'IDLE_COMPLETE'].includes(live.pulse.priority));
assert.equal(typeof live.pulse.action_kind, 'string');
assert.ok(live.pulse.action_kind.length > 0);
assert.equal(typeof live.pulse.lineage_id, 'string');
assert.match(live.pulse.lineage_id, /^[0-9a-f]{16}$/);
assert.ok(Array.isArray(live.pulse.recommended_tools) && live.pulse.recommended_tools.length > 0);
assert.equal(typeof live.pulse.requires_human, 'boolean');
assert.equal(typeof live.pulse.reason, 'string');
assert.ok(live.pulse.reason.length > 0);
assert.equal(typeof live.pulse.open_units, 'number');
assert.equal(typeof live.pulse.total_units, 'number');
assert.equal(typeof live.pulse.goal_gap, 'number');

const uninit = mod.readRwcRuntimeStatus(uninitDir, { soulScript });
assert.equal(uninit.ok, true);
assert.equal(uninit.runtime.initialized, false);
assert.equal(uninit.pulse, null);
assert.equal(uninit.safety.actuationPolicy, 'read_only');

// Mount the real plugin routes on an ephemeral loopback HTTP server emulating dsh-host-webserver auth
const routes = new Map();
const promptSections = [];
const PUBLIC_OR_TOKEN_ROUTES = new Set([
  '/favicon.svg',
  '/favicon-dark.svg',
  '/manifest.webmanifest',
  '/rwc/aruco-mat.svg',
  '/rwc/wo',
  '/rwc/wo/submit',
  '/rwc/wo/aruco-measure',
]);
const mockCtx = {
  systemPrompt: {
    section(spec) { promptSections.push(spec); },
  },
  inject(deps, cb) {
    if (deps.includes('webServer')) {
      cb({
        effect(fn) { fn(); },
        webServer: {
          register(route) {
            assert.equal(route.kind, 'exact', `route ${route.path} must be exact`);
            if (PUBLIC_OR_TOKEN_ROUTES.has(route.path)) {
              assert.equal(route.auth, 'anonymous', `route ${route.path} must allow anonymous/token fetch`);
            } else {
              assert.equal(route.auth, 'required', `route ${route.path} must require auth`);
            }
            routes.set(route.path, route);
            return () => routes.delete(route.path);
          },
        },
      });
    }
  },
};

const testCameraEnvPath = path.join(path.dirname(runtimeDir), 'test_camera.env');
const testPrinterEnvPath = path.join(path.dirname(runtimeDir), 'test_printer_absent.env');
const testFabEnvPath = path.join(path.dirname(runtimeDir), 'test_fab.env');
const testRouterEnvPath = path.join(path.dirname(runtimeDir), 'test_router.env');
const testFleetConfigPath = path.join(path.dirname(runtimeDir), 'test_fleet.json');
const testOrdersStorePath = path.join(path.dirname(runtimeDir), 'test_orders.json');

mod.apply(mockCtx, {
  runtimeDir,
  soulScript,
  metrologyScript,
  printerBridgeScript,
  pilotBin,
  printerBackend: 'mock',
  cameraEnvPath: testCameraEnvPath,
  printerEnvPath: testPrinterEnvPath,
  fabEnvPath: testFabEnvPath,
  routerEnvPath: testRouterEnvPath,
  fleetConfigPath: testFleetConfigPath,
  ordersStorePath: testOrdersStorePath,
});

assert.equal(promptSections.length, 1);
const compiledPrompt = promptSections[0].text();
assert.ok(compiledPrompt.includes('RWC'), 'system prompt section must render RWC text');

for (const expectedPath of [
  '/rwc/status',
  '/rwc/edge',
  '/rwc/memory',
  '/rwc/estop',
  '/rwc/settle-metrology',
  '/rwc/wo/issue-link',
  '/rwc/wo',
  '/rwc/wo/submit',
  '/rwc/wo/aruco-measure',
  '/rwc/aruco-mat.svg',
  '/rwc/fab/adapters',
  '/rwc/fab/quote',
  '/rwc/fab/credentials',
  '/rwc/fab/order-pack',
  '/rwc/fab/order-pack/file',
  '/rwc/fab/pcb-svg',
  '/rwc/router/providers',
  '/rwc/router/route',
  '/rwc/router/credentials',
  '/rwc/router/orders',
  '/rwc/router/orders/advance',
  '/rwc/fleet/devices',
  '/rwc/fleet/remove',
  '/rwc/fleet/status',
  '/rwc/physical-artifacts',
  '/rwc/physical-artifacts/stl',
  '/rwc/printer/status',
  '/rwc/printer/command',
  '/rwc/printer/slice',
  '/rwc/printer/camera/config',
  '/rwc/printer/camera/stream',
  '/rwc/printer/camera/snapshot',
  '/rwc/assets/emblem.webp',
  '/rwc/assets/backdrop.webp',
  '/favicon.svg',
  '/favicon-dark.svg',
  '/manifest.webmanifest',
]) {
  assert.ok(routes.has(expectedPath), `Missing registered route: ${expectedPath}`);
}

const server = http.createServer(async (req, res) => {
  const target = new URL(req.url ?? '/', 'http://127.0.0.1');
  const route = routes.get(target.pathname);
  if (!route) {
    res.writeHead(404);
    res.end();
    return;
  }
  if (route.auth === 'anonymous') {
    await route.handler(req, res, undefined);
    return;
  }
  const role = req.headers['x-test-role'];
  if (!role) {
    res.writeHead(401, { 'cache-control': 'no-store' });
    res.end('unauthorized');
    return;
  }
  const peer = { principal: { kind: String(role) } };
  await route.handler(req, res, peer);
});

await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
const { port } = server.address();
const baseUrl = `http://127.0.0.1:${port}`;

async function reqJson(method, routePath, { role = 'owner', body = undefined, rawBody = undefined } = {}) {
  const headers = { accept: 'application/json' };
  if (role !== null) headers['x-test-role'] = role;
  let payload;
  if (rawBody !== undefined) {
    headers['content-type'] = 'application/json';
    payload = rawBody;
  } else if (body !== undefined) {
    headers['content-type'] = 'application/json';
    payload = JSON.stringify(body);
  }
  const resp = await fetch(`${baseUrl}${routePath}`, { method, headers, body: payload });
  const text = await resp.text();
  let json = null;
  try { json = text ? JSON.parse(text) : null; } catch { json = null; }
  return { status: resp.status, headers: resp.headers, text, json };
}

try {
  // 0) Public browser chrome brand overrides (favicon + manifest)
  for (const favPath of ['/favicon.svg', '/favicon-dark.svg']) {
    const favResp = await fetch(`${baseUrl}${favPath}`);
    assert.equal(favResp.status, 200, `${favPath} must return 200`);
    assert.match(favResp.headers.get('content-type') || '', /image\/svg\+xml/i);
    assert.equal(favResp.headers.get('content-security-policy'), "default-src 'none'; sandbox");
    const svgText = await favResp.text();
    assert.ok(svgText.includes('<title>RWC</title>') && svgText.includes('#FF5416'), `${favPath} must serve RWC SVG`);
    assert.ok(!/deepseek/i.test(svgText), `${favPath} must not reference DeepSeek`);
  }
  const manResp = await fetch(`${baseUrl}/manifest.webmanifest`);
  assert.equal(manResp.status, 200, '/manifest.webmanifest must return 200');
  assert.match(manResp.headers.get('content-type') || '', /manifest\+json/i);
  const manJson = await manResp.json();
  assert.equal(manJson.name, 'RWC');
  assert.equal(manJson.short_name, 'RWC');

  // 1) Auth 401 & non-owner 403 + method 405 on all interactive endpoints
  for (const [ep, okMethod, badMethod, expectedAllow] of [
    ['/rwc/memory', 'GET', 'POST', 'GET, HEAD'],
    ['/rwc/estop', 'POST', 'GET', 'POST'],
    ['/rwc/settle-metrology', 'POST', 'GET', 'POST'],
  ]) {
    const r401 = await reqJson(okMethod, ep, { role: null });
    assert.equal(r401.status, 401, `${ep} unauthenticated must be 401`);
    assert.equal(r401.headers.get('cache-control'), 'no-store');

    const r403 = await reqJson(okMethod, ep, { role: 'guest' });
    assert.equal(r403.status, 403, `${ep} non-owner must be 403`);
    assert.equal(r403.headers.get('cache-control'), 'no-store');
    assert.equal(r403.headers.get('x-content-type-options'), 'nosniff');

    const r405 = await reqJson(badMethod, ep, { role: 'owner' });
    assert.equal(r405.status, 405, `${ep} ${badMethod} must be 405`);
    assert.equal(r405.headers.get('allow'), expectedAllow);
    assert.equal(r405.headers.get('cache-control'), 'no-store');
    assert.equal(r405.headers.get('x-content-type-options'), 'nosniff');
  }

  // 2) GET /rwc/memory: query, kind, tags, HEAD, validation, superseded exclusion
  const mAll = await reqJson('GET', '/rwc/memory');
  assert.equal(mAll.status, 200);
  assert.equal(mAll.headers.get('cache-control'), 'no-store');
  assert.equal(mAll.headers.get('x-content-type-options'), 'nosniff');
  assert.equal(mAll.json.ok, true);
  assert.equal(mAll.json.total_active, 2);
  assert.equal(mAll.json.matched, 2);
  assert.ok(!mAll.json.results.some(r => r.id === 'pm-old-001'), 'superseded entry must be excluded');

  const mQuery = await reqJson('GET', '/rwc/memory?q=shrink+0.18mm&kind=pitfall&tags=hardware,metrology&limit=5');
  assert.equal(mQuery.status, 200);
  assert.equal(mQuery.json.matched, 1);
  assert.equal(mQuery.json.results[0].id, 'pm-pit-001');

  const mHead = await reqJson('HEAD', '/rwc/memory?q=nozzle');
  assert.equal(mHead.status, 200);
  assert.equal(mHead.text, '');

  const mBadKind = await reqJson('GET', '/rwc/memory?kind=invalid_kind');
  assert.equal(mBadKind.status, 400);
  const mBadLimit = await reqJson('GET', '/rwc/memory?limit=999');
  assert.equal(mBadLimit.status, 400);

  // 3) POST /rwc/estop: 413 body cap, 400 validation, real zero-IO safety_halt + telemetry receipt + immutable M0
  const m0Path = path.join(runtimeDir, 'IDENTITY.local.md');
  const m0HashBefore = createHash('sha256').update(readFileSync(m0Path)).digest('hex');

  const eBig = await reqJson('POST', '/rwc/estop', { rawBody: JSON.stringify({ reason: 'x'.repeat(70000) }) });
  assert.equal(eBig.status, 413);
  const eBad = await reqJson('POST', '/rwc/estop', { body: { reason: 12345 } });
  assert.equal(eBad.status, 400);

  const eOk = await reqJson('POST', '/rwc/estop', { body: { reason: 'verify_fullstack_estop' } });
  assert.equal(eOk.status, 200, eOk.text);
  assert.equal(eOk.headers.get('cache-control'), 'no-store');
  assert.equal(eOk.headers.get('x-content-type-options'), 'nosniff');
  assert.equal(eOk.json.ok, true);
  assert.equal(eOk.json.reason, 'verify_fullstack_estop');
  assert.equal(eOk.json.receipts.soul_guard.allowed, true);
  assert.equal(eOk.json.receipts.soul_guard.code, 'SAFETY_HALT_ALLOWED');
  assert.equal(eOk.json.receipts.soul_guard.zero_io_fastpath, true);
  assert.equal(eOk.json.receipts.telemetry_log.logged, true);
  assert.equal(eOk.json.receipts.printer_bridge.ok, true);
  assert.equal(eOk.json.receipts.pilot.ok, true);
  assert.ok(!eOk.text.includes('/' + 'Users/'), 'E-STOP response must not leak local home paths');

  const m0HashAfter = createHash('sha256').update(readFileSync(m0Path)).digest('hex');
  assert.equal(m0HashAfter, m0HashBefore, 'POST /rwc/estop must never mutate IDENTITY.local.md');

  // 4) POST /rwc/settle-metrology: body cap, malformed JSON, traversal/symlink rejections (400), REWORK + PASS settlement
  const sBig = await reqJson('POST', '/rwc/settle-metrology', { rawBody: JSON.stringify({ pad: 'a'.repeat(70000) }) });
  assert.equal(sBig.status, 413);
  const sMalformed = await reqJson('POST', '/rwc/settle-metrology', { rawBody: '{not-json' });
  assert.equal(sMalformed.status, 400);

  const validMeas = {
    overall_x_width_mm: 22.35,
    overall_y_length_mm: 32.15,
    dovetail_stub_z_height_mm: 5.76,
    center_pilot_hole_diameter_mm: 6.02,
    visual_defects: true,
  };

  for (const badPayload of [
    { work_order: '../WORLD_STATE.json', measurements: validMeas, photo_paths: ['WO-SMOKE-001_finished.jpg'] },
    { work_order: 'WORK_ORDERS/WO-SMOKE-001.json', measurements: validMeas, photo_paths: ['WO-SMOKE-001_finished.jpg'] },
    { work_order: 'WO-SMOKE-001.json', measurements: validMeas, photo_paths: ['../WO-SMOKE-001.json'] },
    { work_order: 'WO-SMOKE-001.json', measurements: validMeas, photo_paths: ['/etc/passwd'] },
    { work_order: 'WO-SMOKE-001.json', measurements: validMeas, photo_paths: ['../../outside_secret.jpg'] },
    { work_order: 'WO-SMOKE-001.json', measurements: validMeas, photo_paths: ['symlink_escape.jpg'] },
    { work_order: 'WO-SMOKE-001.json', measurements: validMeas, photo_paths: ['missing_photo.jpg'] },
  ]) {
    const rBad = await reqJson('POST', '/rwc/settle-metrology', { body: badPayload });
    assert.equal(rBad.status, 400, `Expected 400 for unsafe payload ${JSON.stringify(badPayload)}, got ${rBad.status}: ${rBad.text}`);
  }

  // Real REWORK settlement (out-of-range X dimension)
  const sRework = await reqJson('POST', '/rwc/settle-metrology', {
    body: {
      work_order: 'WO-SMOKE-001.json',
      measurements: { ...validMeas, overall_x_width_mm: 21.50 },
      photo_paths: ['WO-SMOKE-001_finished.jpg'],
    },
  });
  assert.equal(sRework.status, 200, sRework.text);
  assert.equal(sRework.json.ok, true);
  assert.equal(sRework.json.verdict, 'REWORK');
  assert.ok(Array.isArray(sRework.json.failures) && sRework.json.failures.length > 0);
  assert.ok(sRework.json.calibration && typeof sRework.json.calibration.profile_key === 'string');

  // Real PASS settlement with M2 memory recording
  const sPass = await reqJson('POST', '/rwc/settle-metrology', {
    body: {
      work_order: 'WO-SMOKE-001.json',
      measurements: validMeas,
      photo_paths: ['WO-SMOKE-001_finished.jpg'],
      actual_time_min: 14.0,
      actual_mass_g: 2.0,
      human_minutes: 3.5,
      record_memory_id: 'pm-http-pass-001',
    },
  });
  assert.equal(sPass.status, 200, sPass.text);
  assert.equal(sPass.headers.get('cache-control'), 'no-store');
  assert.equal(sPass.headers.get('x-content-type-options'), 'nosniff');
  assert.equal(sPass.json.ok, true);
  assert.equal(sPass.json.verdict, 'PASS');
  assert.equal(sPass.json.memory_recorded, 'pm-http-pass-001');
  assert.ok(Math.abs(sPass.json.calibration.recommended_cad_offset_mm.inner_hole_mm - 0.18) < 1e-6);
  assert.ok(!sPass.text.includes('/' + 'Users/'), 'Metrology response must not leak local home paths');

  // Verify live GET /rwc/status & GET /rwc/memory immediately reflect the settled work order
  const postStatus = await reqJson('GET', '/rwc/status');
  assert.equal(postStatus.status, 200);
  assert.equal(postStatus.json.workOrders.items[0].certified, true);
  assert.equal(postStatus.json.workOrders.items[0].verdict, 'PASS');
  assert.ok(postStatus.json.calibration.profiles.length >= 1);

  const postMem = await reqJson('GET', '/rwc/memory?q=pm-http-pass-001&kind=acceptance');
  assert.equal(postMem.status, 200);
  assert.equal(postMem.json.total_active, 3);
  assert.equal(postMem.json.matched, 1);
  assert.equal(postMem.json.results[0].id, 'pm-http-pass-001');

  // 7) Mobile Magic-Link Work-Order flow: owner issue -> 400 bad base_url -> 401 bad token -> 200 HTML+CSP -> 400 wrong nonce / missing measurements -> 200 submit+settle -> 401 replay (case-insensitive)
  const woNoAuth = await reqJson('POST', '/rwc/wo/issue-link', { role: null, body: { work_order_id: 'WO-SMOKE-001' } });
  assert.equal(woNoAuth.status, 401);
  const woGuest = await reqJson('POST', '/rwc/wo/issue-link', { role: 'guest', body: { work_order_id: 'WO-SMOKE-001' } });
  assert.equal(woGuest.status, 403);
  const woBadBase = await reqJson('POST', '/rwc/wo/issue-link', {
    role: 'owner',
    body: { work_order_id: 'WO-SMOKE-001', base_url: 'http://evil.example.com' },
  });
  assert.equal(woBadBase.status, 400);
  const woIssued = await reqJson('POST', '/rwc/wo/issue-link', {
    role: 'owner',
    body: { work_order_id: 'WO-SMOKE-001', base_url: baseUrl },
  });
  assert.equal(woIssued.status, 200, woIssued.text);
  assert.equal(woIssued.json.ok, true);
  assert.ok(woIssued.json.challenge_nonce.startsWith('WO-SMOKE-001/'));
  const magicUrlObj = new URL(woIssued.json.magic_url);
  const magicToken = magicUrlObj.searchParams.get('token');
  assert.ok(magicToken && magicToken.length >= 16);

  const badPage = await fetch(`${baseUrl}/rwc/wo?id=WO-SMOKE-001&token=invalid`);
  assert.equal(badPage.status, 401);
  const okPage = await fetch(`${baseUrl}/rwc/wo?id=WO-SMOKE-001&token=${encodeURIComponent(magicToken)}`);
  assert.equal(okPage.status, 200);
  assert.equal(okPage.headers.get('x-frame-options'), 'DENY');
  assert.equal(okPage.headers.get('referrer-policy'), 'no-referrer');
  assert.ok((okPage.headers.get('content-security-policy') || '').includes("frame-ancestors 'none'"));
  const okHtml = await okPage.text();
  assert.ok(okHtml.includes(woIssued.json.challenge_nonce) && okHtml.includes('WO-SMOKE-001'));

  const validJpegB64 = Buffer.from([0xff, 0xd8, 0xff, 0xe0, 0x00, 0x10, 0x4a, 0x46, 0x49, 0x46, 0x00, 0x01, 0xff, 0xd9]).toString('base64');
  // Unified generic 401 before body read on bad token
  const badTokSubmit = await fetch(`${baseUrl}/rwc/wo/submit?id=WO-DOES-NOT-EXIST&token=wrong`, {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ challenge_nonce: 'X', photos: [] }),
  });
  assert.equal(badTokSubmit.status, 401);
  const badTokJson = await badTokSubmit.json();
  assert.equal(badTokJson.code, 'unauthorized');

  const badNonceSubmit = await fetch(`${baseUrl}/rwc/wo/submit?id=WO-SMOKE-001&token=${encodeURIComponent(magicToken)}`, {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ challenge_nonce: 'WRONG/0000', measurements: validMeas, photos: [{ filename: 'p.jpg', data_base64: validJpegB64 }] }),
  });
  assert.equal(badNonceSubmit.status, 400);

  // Criteria WO rejects submission omitting measurements with 400 and leaves zero orphaned files
  const missingMeasSubmit = await fetch(`${baseUrl}/rwc/wo/submit?id=WO-SMOKE-001&token=${encodeURIComponent(magicToken)}`, {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({
      challenge_nonce: woIssued.json.challenge_nonce,
      notes: 'Should fail without measurements',
      photos: [{ filename: 'orphan.jpg', data_base64: validJpegB64 }],
    }),
  });
  assert.equal(missingMeasSubmit.status, 400);
  const missingMeasJson = await missingMeasSubmit.json();
  assert.equal(missingMeasJson.code, 'missing-measurements');

  const okSubmit = await fetch(`${baseUrl}/rwc/wo/submit?id=WO-SMOKE-001&token=${encodeURIComponent(magicToken)}`, {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({
      challenge_nonce: woIssued.json.challenge_nonce,
      measurements: validMeas,
      notes: 'Mobile camera proof test',
      photos: [{ filename: 'proof.jpg', data_base64: validJpegB64 }],
    }),
  });
  assert.equal(okSubmit.status, 200);
  const okSubmitJson = await okSubmit.json();
  assert.equal(okSubmitJson.ok, true);
  assert.equal(okSubmitJson.verdict, 'PASS');
  assert.equal(okSubmitJson.lifecycle_state, 'VERIFIED');
  assert.equal(okSubmitJson.manual_photo_nonce_review_required, true);
  assert.equal(okSubmitJson.saved_photos.length, 1);
  const persistedWo = JSON.parse(readFileSync(path.join(runtimeDir, 'WORK_ORDERS', 'WO-SMOKE-001.json'), 'utf8'));
  assert.equal(persistedWo.lifecycle_state, 'VERIFIED');
  assert.equal(persistedWo.mobile_submission?.notes, 'Mobile camera proof test');

  // Token must be single-use (replay blocked with 401 in original and lowercase IDs)
  const replayPage = await fetch(`${baseUrl}/rwc/wo?id=WO-SMOKE-001&token=${encodeURIComponent(magicToken)}`);
  assert.equal(replayPage.status, 401);
  const replayLower = await fetch(`${baseUrl}/rwc/wo?id=wo-smoke-001&token=${encodeURIComponent(magicToken)}`);
  assert.equal(replayLower.status, 401);

  // 8) Cross-LAN rwc-edge relay route (owner-only, degrades cleanly when RWC_EDGE_URL unset)
  const edgeNoAuth = await reqJson('GET', '/rwc/edge', { role: null });
  assert.equal(edgeNoAuth.status, 401);
  const edgeGuest = await reqJson('GET', '/rwc/edge', { role: 'guest' });
  assert.equal(edgeGuest.status, 403);
  const edgeUnconfigured = await reqJson('GET', '/rwc/edge', { role: 'owner' });
  assert.equal(edgeUnconfigured.status, 200);
  assert.equal(edgeUnconfigured.json.ok, true);
  assert.equal(edgeUnconfigured.json.configured, false);

  // 9) Printable A4 ArUco Mat SVG, token-gated ArUco measure, and owner-only Fab Workbench API
  const matResp = await fetch(`${baseUrl}/rwc/aruco-mat.svg`);
  assert.equal(matResp.status, 200);
  assert.equal(matResp.headers.get('content-security-policy'), "default-src 'none'; sandbox");
  const matSvg = await matResp.text();
  assert.ok(matSvg.includes('210mm') && matSvg.includes('DICT_4X4_50'));

  const arucoBadTok = await fetch(`${baseUrl}/rwc/wo/aruco-measure?id=WO-SMOKE-001&token=bad`, {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ ruler_verified_mm: 100.0, photo: { data_base64: validJpegB64 } }),
  });
  assert.equal(arucoBadTok.status, 401);

  const fabAdaptersNoAuth = await reqJson('GET', '/rwc/fab/adapters', { role: null });
  assert.equal(fabAdaptersNoAuth.status, 401);
  const fabAdaptersOk = await reqJson('GET', '/rwc/fab/adapters', { role: 'owner' });
  assert.equal(fabAdaptersOk.status, 200, fabAdaptersOk.text);
  assert.equal(fabAdaptersOk.json.adapters.length, 5);

  const fabQuoteOk = await reqJson('POST', '/rwc/fab/quote', {
    role: 'owner',
    body: { adapter: 'jlc_ecosystem', process: 'pcb_smt', layers: 2, width_mm: 54, height_mm: 38, quantity: 5 },
  });
  assert.equal(fabQuoteOk.status, 200, fabQuoteOk.text);
  assert.equal(fabQuoteOk.json.dfm_passed, true);

  // 9b) Owner-only Node-0 JLC CAM Order Pack compile & path-contained artifact download/preview
  assert.equal((await reqJson('POST', '/rwc/fab/order-pack', { role: null, body: { preset: 'node0_pcb' } })).status, 401);
  assert.equal((await reqJson('POST', '/rwc/fab/order-pack', { role: 'operator', body: { preset: 'node0_pcb' } })).status, 403);
  assert.equal((await reqJson('POST', '/rwc/fab/order-pack', { role: 'owner', body: { preset: 'bad_preset' } })).status, 400);
  const camBuild = await reqJson('POST', '/rwc/fab/order-pack', { role: 'owner', body: { preset: 'node0_pcb' } });
  assert.equal(camBuild.status, 200, camBuild.text);
  assert.equal(camBuild.json.order_id, 'JLC-NODE0-V01');
  assert.equal(camBuild.json.report.dfm.passed, true);
  assert.equal(camBuild.json.report.dfm.same_layer_trace_crossings, 0);
  assert.equal(camBuild.json.report.dfm.component_count, 29);
  assert.equal(camBuild.json.report.dfm.jlc_economic_pcba_eligible, true);

  // 9c) Owner-only Mouser/DigiKey credentials endpoint (0600 file, never echoes secrets)
  assert.equal((await reqJson('GET', '/rwc/fab/credentials', { role: null })).status, 401);
  assert.equal((await reqJson('GET', '/rwc/fab/credentials', { role: 'operator' })).status, 403);
  const credSave = await reqJson('POST', '/rwc/fab/credentials', {
    role: 'owner',
    body: { mouser_api_key: 'test-mouser-secret-token-xyz' },
  });
  assert.equal(credSave.status, 200, credSave.text);
  assert.equal(credSave.json.mouser_configured, true);
  assert.ok(!credSave.text.includes('test-mouser-secret-token-xyz'), 'API key must never be echoed');
  assert.equal(fs.statSync(testFabEnvPath).mode & 0o777, 0o600);
  const credClear = await reqJson('POST', '/rwc/fab/credentials', { role: 'owner', body: { action: 'clear' } });
  assert.equal(credClear.status, 200);
  assert.equal(credClear.json.mouser_configured, false);

  // 9d) Owner-only RealWorld Router routes (/rwc/router/providers, /route, /credentials)
  assert.equal((await reqJson('GET', '/rwc/router/providers', { role: 'operator' })).status, 403);
  const rProv = await reqJson('GET', '/rwc/router/providers', { role: 'owner' });
  assert.equal(rProv.status, 200, rProv.text);
  assert.equal(rProv.json.count, 15);

  assert.equal((await reqJson('POST', '/rwc/router/route', { role: 'viewer', body: { process: 'pcb_smt' } })).status, 403);
  const rRoute = await reqJson('POST', '/rwc/router/route', {
    role: 'owner',
    body: { process: 'cnc_alu', strategy: 'cheapest', dimensions_mm: [64, 46, 28], quantity: 2, destination_country: 'US' },
  });
  assert.equal(rRoute.status, 200, rRoute.text);
  assert.equal(rRoute.json.ok, true);
  assert.ok(rRoute.json.selected && rRoute.json.ranked_candidates.length >= 4);

  const rCredSave = await reqJson('POST', '/rwc/router/credentials', {
    role: 'owner',
    body: { craftcloud_api_key: 'cc-secret-xyz', nexar_client_id: 'nx-id', nexar_client_secret: 'nx-sec' },
  });
  assert.equal(rCredSave.status, 200, rCredSave.text);
  assert.equal(rCredSave.json.providers.craftcloud, true);
  assert.equal(rCredSave.json.providers.nexar_octopart, true);
  assert.ok(!rCredSave.text.includes('cc-secret-xyz'));
  assert.equal(fs.statSync(testRouterEnvPath).mode & 0o777, 0o600);
  assert.equal((await reqJson('POST', '/rwc/router/credentials', { role: 'owner', body: { action: 'clear' } })).json.live_providers_configured, 0);

  assert.equal((await reqJson('GET', '/rwc/fab/order-pack/file?order_id=JLC-NODE0-V01&file=../WORLD_STATE.json', { role: 'owner' })).status, 400);
  assert.equal((await reqJson('GET', '/rwc/fab/order-pack/file?order_id=JLC-NODE0-V01&file=gerbers_jlc.zip', { role: 'operator' })).status, 403);
  const zipResp = await fetch(`${baseUrl}/rwc/fab/order-pack/file?order_id=JLC-NODE0-V01&file=gerbers_jlc.zip`, { headers: { 'x-test-role': 'owner' } });
  assert.equal(zipResp.status, 200);
  const zipBuf = Buffer.from(await zipResp.arrayBuffer());
  assert.equal(zipBuf[0], 0x50);
  assert.equal(zipBuf[1], 0x4b);
  const svgResp = await fetch(`${baseUrl}/rwc/fab/order-pack/file?order_id=JLC-NODE0-V01&file=preview_top.svg`, { headers: { 'x-test-role': 'owner' } });
  assert.equal(svgResp.status, 200);
  assert.equal(svgResp.headers.get('content-security-policy'), "default-src 'none'; sandbox");
  assert.ok((await svgResp.text()).includes('<svg'));

  // 10) Native rwc_print endpoints (/rwc/printer/status, /rwc/printer/command, /rwc/printer/slice)
  const prStatusNoAuth = await reqJson('GET', '/rwc/printer/status', { role: null });
  assert.equal(prStatusNoAuth.status, 401);
  const prStatusGuest = await reqJson('GET', '/rwc/printer/status', { role: 'guest' });
  assert.equal(prStatusGuest.status, 403);
  const prStatusOk = await reqJson('GET', '/rwc/printer/status', { role: 'owner' });
  assert.equal(prStatusOk.status, 200, prStatusOk.text);
  assert.equal(prStatusOk.json.ok, true);
  assert.equal(prStatusOk.json.backend, 'mock');

  const prCmdBad = await reqJson('POST', '/rwc/printer/command', { role: 'owner', body: { action: 'heat_nozzle_999' } });
  assert.equal(prCmdBad.status, 400);
  const prCmdOk = await reqJson('POST', '/rwc/printer/command', { role: 'owner', body: { action: 'chamber_light_toggle' } });
  assert.equal(prCmdOk.status, 200, prCmdOk.text);
  assert.equal(prCmdOk.json.ok, true);
  assert.equal(prCmdOk.json.chamber_light_before, 'off');
  assert.equal(prCmdOk.json.chamber_light_after, 'on');

  const prSliceBad = await reqJson('POST', '/rwc/printer/slice', { role: 'owner', body: { preset: '../escape', material: 'PLA' } });
  assert.equal(prSliceBad.status, 400);

  // 11) Built-in P2S RTSPS :322 & custom chamber camera routes (/rwc/printer/camera/*)
  const camNoAuth = await reqJson('GET', '/rwc/printer/camera/config', { role: null });
  assert.equal(camNoAuth.status, 401);
  const camGuest = await reqJson('GET', '/rwc/printer/camera/config', { role: 'guest' });
  assert.equal(camGuest.status, 403);
  const camUnconf = await reqJson('GET', '/rwc/printer/camera/config', { role: 'owner' });
  assert.equal(camUnconf.status, 200, camUnconf.text);
  assert.equal(camUnconf.json.configured, false);
  assert.equal(camUnconf.json.mode, 'unconfigured');

  const camStreamUnconf = await reqJson('GET', '/rwc/printer/camera/stream', { role: 'owner' });
  assert.equal(camStreamUnconf.status, 503);
  const camSnapUnconf = await reqJson('POST', '/rwc/printer/camera/snapshot?format=json', { role: 'owner', body: {} });
  assert.equal(camSnapUnconf.status, 503);

  // Reject unsafe host / scheme injections
  const camBadHost = await reqJson('POST', '/rwc/printer/camera/config', {
    role: 'owner',
    body: { mode: 'bambu_rtsps_322', host: '-o /tmp/pwn', access_code: '12345678' },
  });
  assert.equal(camBadHost.status, 400);
  const camBadProto = await reqJson('POST', '/rwc/printer/camera/config', {
    role: 'owner',
    body: { mode: 'custom_rtsp', camera_url: 'file:///etc/passwd' },
  });
  assert.equal(camBadProto.status, 400);

  // Save valid Bambu P2S RTSPS :322 config -> 0600 file, never echoes access_code
  const camSaveOk = await reqJson('POST', '/rwc/printer/camera/config', {
    role: 'owner',
    body: { mode: 'bambu_rtsps_322', host: '192.168.1.42', access_code: '87654321' },
  });
  assert.equal(camSaveOk.status, 200, camSaveOk.text);
  assert.equal(camSaveOk.json.configured, true);
  assert.equal(camSaveOk.json.mode, 'bambu_rtsps_322');
  assert.equal(camSaveOk.json.target_display, 'rtsps://192.168.1.42:322/streaming/live/1');
  assert.ok(!camSaveOk.text.includes('87654321'), 'access_code must never be echoed in response');
  assert.equal(fs.statSync(testCameraEnvPath).mode & 0o777, 0o600);

  // Clear config cleanly
  const camClearOk = await reqJson('POST', '/rwc/printer/camera/config', { role: 'owner', body: { action: 'clear' } });
  assert.equal(camClearOk.status, 200, camClearOk.text);
  assert.equal(camClearOk.json.configured, false);

  // 12) 4-Tier Server-Side RBAC & Field-Trimming Matrix (owner / operator / viewer / guest fail-closed)
  const statusOwner = await reqJson('GET', '/rwc/status', { role: 'owner' });
  assert.equal(statusOwner.status, 200);
  assert.equal(statusOwner.json.access.role, 'owner');
  assert.equal(statusOwner.json.access.effective_role, 'owner');
  assert.ok(statusOwner.json.access.scopes.includes('kernel_audit'));
  assert.ok(statusOwner.json.soul && statusOwner.json.provenMemory && statusOwner.json.pulse && statusOwner.json.safety.budget);

  // Owner safe downgrade preview (?view_as=operator & ?view_as=viewer)
  const ownerAsOp = await reqJson('GET', '/rwc/status?view_as=operator', { role: 'owner' });
  assert.equal(ownerAsOp.status, 200);
  assert.equal(ownerAsOp.json.access.role, 'owner');
  assert.equal(ownerAsOp.json.access.effective_role, 'operator');
  assert.ok(ownerAsOp.json.access.scopes.includes('operations'));
  assert.ok(!ownerAsOp.json.access.scopes.includes('kernel_audit'));
  assert.equal(ownerAsOp.json.soul, undefined);
  assert.equal(ownerAsOp.json.provenMemory, undefined);
  assert.equal(ownerAsOp.json.pulse, undefined);
  assert.equal(ownerAsOp.json.safety.budget, undefined);

  const ownerAsViewer = await reqJson('GET', '/rwc/status?view_as=viewer', { role: 'owner' });
  assert.equal(ownerAsViewer.status, 200);
  assert.equal(ownerAsViewer.json.access.effective_role, 'viewer');
  assert.deepEqual(ownerAsViewer.json.workOrders.items, []);
  assert.equal(ownerAsViewer.json.soul, undefined);
  assert.equal(ownerAsViewer.json.calibration, undefined);

  // Tier 2 Operator: operational access allowed, kernel/audit/budget/memory/fab blocked, escalation impossible
  const statusOp = await reqJson('GET', '/rwc/status?view_as=owner', { role: 'operator' });
  assert.equal(statusOp.status, 200);
  assert.equal(statusOp.json.access.role, 'operator');
  assert.equal(statusOp.json.access.effective_role, 'operator');
  assert.equal(statusOp.json.soul, undefined);
  assert.equal(statusOp.json.provenMemory, undefined);
  assert.equal(statusOp.json.pulse, undefined);
  assert.equal(statusOp.json.safety.budget, undefined);
  assert.ok(Array.isArray(statusOp.json.workOrders.items) && statusOp.json.workOrders.items.length >= 1);

  assert.equal((await reqJson('GET', '/rwc/printer/status', { role: 'operator' })).status, 200);
  assert.equal((await reqJson('GET', '/rwc/printer/camera/config', { role: 'operator' })).status, 200);
  assert.equal((await reqJson('GET', '/rwc/assets/emblem.webp', { role: 'operator' })).status, 200);
  assert.equal((await reqJson('GET', '/rwc/memory', { role: 'operator' })).status, 403);
  assert.equal((await reqJson('GET', '/rwc/edge', { role: 'operator' })).status, 403);
  assert.equal((await reqJson('GET', '/rwc/fab/adapters', { role: 'operator' })).status, 403);
  assert.equal((await reqJson('POST', '/rwc/fab/quote', { role: 'operator', body: { adapter: 'jlc_ecosystem' } })).status, 403);

  // Tier 1 Viewer: sanitized overview + public assets only; all operational & kernel endpoints return 403; escalation impossible
  const statusViewer = await reqJson('GET', '/rwc/status?view_as=owner', { role: 'viewer' });
  assert.equal(statusViewer.status, 200);
  assert.equal(statusViewer.json.access.role, 'viewer');
  assert.equal(statusViewer.json.access.effective_role, 'viewer');
  assert.deepEqual(statusViewer.json.access.scopes, ['public_status']);
  assert.deepEqual(statusViewer.json.workOrders.items, []);
  assert.equal(statusViewer.json.soul, undefined);
  assert.equal(statusViewer.json.provenMemory, undefined);
  assert.equal(statusViewer.json.pulse, undefined);
  assert.equal(statusViewer.json.calibration, undefined);
  assert.equal(statusViewer.json.safety.budget, undefined);
  assert.equal((await reqJson('GET', '/rwc/assets/emblem.webp', { role: 'viewer' })).status, 200);
  assert.equal((await reqJson('GET', '/rwc/printer/status', { role: 'viewer' })).status, 403);
  assert.equal((await reqJson('GET', '/rwc/printer/camera/config', { role: 'viewer' })).status, 403);
  assert.equal((await reqJson('POST', '/rwc/estop', { role: 'viewer', body: { reason: 'blocked' } })).status, 403);
  assert.equal((await reqJson('GET', '/rwc/memory', { role: 'viewer' })).status, 403);

  // Unknown/guest principal fails closed on /rwc/status and assets
  assert.equal((await reqJson('GET', '/rwc/status', { role: 'guest' })).status, 403);
  assert.equal((await reqJson('GET', '/rwc/assets/emblem.webp', { role: 'guest' })).status, 403);

  // 13) Open Hardware Fleet Adapter Routes (operations scope -> owner & operator 200, viewer & guest 403)
  assert.equal((await reqJson('GET', '/rwc/fleet/devices', { role: null })).status, 401);
  assert.equal((await reqJson('GET', '/rwc/fleet/devices', { role: 'viewer' })).status, 403);
  assert.equal((await reqJson('GET', '/rwc/fleet/devices', { role: 'guest' })).status, 403);
  const fleetListOp = await reqJson('GET', '/rwc/fleet/devices', { role: 'operator' });
  assert.equal(fleetListOp.status, 200, fleetListOp.text);
  assert.deepEqual(fleetListOp.json.devices, []);

  // SSRF URL blocked with 400
  const fleetSsrf = await reqJson('POST', '/rwc/fleet/devices', {
    role: 'owner',
    body: { id: 'ssrf-bad', name: 'Bad SSRF', protocol: 'moonraker', url: 'http://169.254.169.254/latest/meta-data/', allow_lan: true },
  });
  assert.equal(fleetSsrf.status, 400);

  // Upsert Klipper Fab-0 device with secret API key -> 200, never echoes key, 0600 store
  const fleetSecretKey = 'klipper-live-secret-v050-xyz';
  const fleetUpsert = await reqJson('POST', '/rwc/fleet/devices', {
    role: 'operator',
    body: { id: 'fab0-test', name: 'RWC Fab-0 (Klipper)', protocol: 'moonraker', url: 'http://127.0.0.1:7125', api_key: fleetSecretKey },
  });
  assert.equal(fleetUpsert.status, 200, fleetUpsert.text);
  assert.equal(fleetUpsert.json.ok, true);
  assert.equal(fleetUpsert.json.device.id, 'fab0-test');
  assert.equal(fleetUpsert.json.device.has_api_key, true);
  assert.ok(!fleetUpsert.text.includes(fleetSecretKey), 'POST /rwc/fleet/devices must never echo api_key');

  const fleetGet = await reqJson('GET', '/rwc/fleet/devices', { role: 'owner' });
  assert.equal(fleetGet.status, 200);
  assert.equal(fleetGet.json.devices.length, 1);
  assert.ok(!fleetGet.text.includes(fleetSecretKey), 'GET /rwc/fleet/devices must never echo api_key');

  // Probe status cleanly (even when port 7125 is offline, returns HTTP 200 clean offline object)
  assert.equal((await reqJson('GET', '/rwc/fleet/status?id=fab0-test', { role: 'viewer' })).status, 403);
  const fleetProbe = await reqJson('GET', '/rwc/fleet/status?id=fab0-test', { role: 'operator' });
  assert.equal(fleetProbe.status, 200, fleetProbe.text);
  assert.equal(fleetProbe.json.ok, true);
  assert.equal(fleetProbe.json.id, 'fab0-test');
  assert.ok(!fleetProbe.text.includes(fleetSecretKey), 'GET /rwc/fleet/status must never echo api_key');

  // Built-in bambu_local cannot be deleted
  const remBambu = await reqJson('POST', '/rwc/fleet/remove', { role: 'owner', body: { id: 'bambu_local' } });
  assert.equal(remBambu.status, 400);
  assert.equal((await reqJson('POST', '/rwc/fleet/remove', { role: 'viewer', body: { id: 'fab0-test' } })).status, 403);
  const remFab0 = await reqJson('POST', '/rwc/fleet/remove', { role: 'operator', body: { id: 'fab0-test' } });
  assert.equal(remFab0.status, 200, remFab0.text);
  assert.equal(remFab0.json.removed, true);
  assert.equal(remFab0.json.devices.length, 0);

  // 14) Physical Order Tracking Routes (kernel_audit / owner-only -> 403 for operator/viewer/guest)
  assert.equal((await reqJson('GET', '/rwc/router/orders', { role: null })).status, 401);
  assert.equal((await reqJson('GET', '/rwc/router/orders', { role: 'operator' })).status, 403);
  assert.equal((await reqJson('GET', '/rwc/router/orders', { role: 'viewer' })).status, 403);
  assert.equal((await reqJson('GET', '/rwc/router/orders', { role: 'guest' })).status, 403);
  assert.equal((await reqJson('POST', '/rwc/router/orders', { role: 'operator', body: { route: {} } })).status, 403);
  assert.equal((await reqJson('POST', '/rwc/router/orders/advance', { role: 'operator', body: { order_id: 'x', next_state: 'CANCELLED' } })).status, 403);

  const ordEmpty = await reqJson('GET', '/rwc/router/orders', { role: 'owner' });
  assert.equal(ordEmpty.status, 200, ordEmpty.text);
  assert.deepEqual(ordEmpty.json.orders, []);
  assert.deepEqual(ordEmpty.json.milestones, []);

  const ordCreated = await reqJson('POST', '/rwc/router/orders', {
    role: 'owner',
    body: {
      route: {
        process: 'cnc_alu',
        destination_country: 'US',
        selected: {
          provider_id: 'jlc3dp_cnc',
          display_name: 'JLC-CNC',
          region: 'CN',
          quote_source: 'formula_estimate_pre_api',
          estimated_landed_usd: '66.76',
        },
      },
    },
  });
  assert.equal(ordCreated.status, 200, ordCreated.text);
  assert.equal(ordCreated.json.ok, true);
  assert.equal(ordCreated.json.order.state, 'QUOTED');
  assert.equal(ordCreated.json.order.audit_chain_valid, true);
  assert.equal(ordCreated.json.milestones.length, 1);

  const trackedId = ordCreated.json.order.order_id;
  // Fail-closed Spend Gate blocks APPROVED without spend_approval_token
  const spendBlocked = await reqJson('POST', '/rwc/router/orders/advance', {
    role: 'owner',
    body: { order_id: trackedId, next_state: 'APPROVED', approved_by: 'founder', max_spend_usd: '80.00' },
  });
  assert.equal(spendBlocked.status, 400);
  assert.equal(spendBlocked.json.code, 'SPEND_GATE_BLOCKED');

  // Illegal jump QUOTED -> SHIPPED returns 400
  const badJump = await reqJson('POST', '/rwc/router/orders/advance', {
    role: 'owner',
    body: { order_id: trackedId, next_state: 'SHIPPED' },
  });
  assert.equal(badJump.status, 400);
  assert.equal(badJump.json.code, 'INVALID_TRANSITION');

  // Valid QUOTED -> APPROVED with spend token -> never echoes plaintext token
  const spendTok = 'founder-secret-spend-token-v050';
  const ordApproved = await reqJson('POST', '/rwc/router/orders/advance', {
    role: 'owner',
    body: {
      order_id: trackedId,
      next_state: 'APPROVED',
      spend_approval_token: spendTok,
      approved_by: 'founder',
      max_spend_usd: '80.00',
    },
  });
  assert.equal(ordApproved.status, 200, ordApproved.text);
  assert.equal(ordApproved.json.order.state, 'APPROVED');
  assert.equal(ordApproved.json.order.audit_chain_valid, true);
  assert.ok(!ordApproved.text.includes(spendTok), 'Spend approval token must never be echoed');

  // 15) Multi-Machine Physical Truth Discovery & 2D Gerber/Layout SVG (operations scope)
  assert.equal((await reqJson('GET', '/rwc/physical-artifacts', { role: 'viewer' })).status, 403);
  const physCat = await reqJson('GET', '/rwc/physical-artifacts', { role: 'operator' });
  assert.equal(physCat.status, 200, physCat.text);
  assert.ok(Array.isArray(physCat.json.artifacts) && physCat.json.artifacts.length >= 15, `Expected >= 15 STLs, got ${physCat.json.artifacts.length}`);
  for (const art of physCat.json.artifacts) {
    assert.ok(['node-0', 'node-1', 'fab-0', 'filament-0', 'mill-0', 'organs'].includes(art.machine_group), `Unexpected machine_group: ${art.machine_group}`);
  }
  const node1Arts = physCat.json.artifacts.filter(a => a.machine_group === 'node-1');
  assert.deepEqual(
    node1Arts.map(a => a.artifact_id).sort(),
    ['node1_chassis_base', 'node1_din_rail_clip', 'node1_minipcie_carrier_mock', 'node1_top_cover']
  );
  for (const n1Art of node1Arts) {
    const n1StlResp = await fetch(`${baseUrl}/rwc/physical-artifacts/stl?id=${encodeURIComponent(n1Art.artifact_id)}`, {
      headers: { 'x-test-role': 'operator' },
    });
    assert.equal(n1StlResp.status, 200);
    assert.equal(n1StlResp.headers.get('content-type'), 'model/stl');
    const n1Buf = Buffer.from(await n1StlResp.arrayBuffer());
    assert.ok(n1Buf.byteLength > 84);
    assert.equal(createHash('sha256').update(n1Buf).digest('hex'), n1Art.sha256);
  }
  assert.ok(Array.isArray(physCat.json.pcb_boards) && physCat.json.pcb_boards.some(b => b.id === 'node0'));
  assert.ok(physCat.json.pcb_boards.some(b => b.id === 'node1' && Array.isArray(b.views) && b.views.length === 3));

  assert.equal((await reqJson('GET', '/rwc/fab/pcb-svg?board=node0&side=top', { role: 'viewer' })).status, 403);
  const pcbTopResp = await fetch(`${baseUrl}/rwc/fab/pcb-svg?board=node0&side=top`, { headers: { 'x-test-role': 'operator' } });
  assert.equal(pcbTopResp.status, 200);
  assert.match(pcbTopResp.headers.get('content-type') || '', /image\/svg\+xml/i);
  assert.equal(pcbTopResp.headers.get('content-security-policy'), "default-src 'none'; sandbox");
  assert.ok((await pcbTopResp.text()).includes('<svg'));

  assert.equal((await reqJson('GET', '/rwc/fab/pcb-svg?board=node1&side=../etc/passwd', { role: 'owner' })).status, 400);
  assert.equal((await reqJson('GET', '/rwc/fab/pcb-svg?board=../etc/passwd&side=top', { role: 'owner' })).status, 400);
  for (const n1Side of ['floorplan', 'front_panel', 'rear_panel']) {
    const n1SvgResp = await fetch(`${baseUrl}/rwc/fab/pcb-svg?board=node1&side=${n1Side}`, { headers: { 'x-test-role': 'operator' } });
    assert.equal(n1SvgResp.status, 200);
    assert.match(n1SvgResp.headers.get('content-type') || '', /image\/svg\+xml/i);
    assert.equal(n1SvgResp.headers.get('content-security-policy'), "default-src 'none'; sandbox");
    assert.ok((await n1SvgResp.text()).includes('<svg'));
  }

  const pcbFilResp = await reqJson('GET', '/rwc/fab/pcb-svg?board=filament0&side=top', { role: 'owner' });
  assert.ok(pcbFilResp.status === 404 || pcbFilResp.status === 200);
  if (pcbFilResp.status === 404) {
    assert.equal(pcbFilResp.json.code, 'BOARD_UNAVAILABLE');
  }

  console.log(JSON.stringify({
    ok: true,
    rbac_tiers_verified: ['owner', 'operator', 'viewer', 'worker_single_use_link', 'guest_403'],
    routes_verified: [
      '/rwc/status',
      '/rwc/edge',
      '/rwc/memory',
      '/rwc/estop',
      '/rwc/settle-metrology',
      '/rwc/wo/issue-link',
      '/rwc/wo',
      '/rwc/wo/submit',
      '/rwc/wo/aruco-measure',
      '/rwc/aruco-mat.svg',
      '/rwc/fab/adapters',
      '/rwc/fab/quote',
      '/rwc/fab/order-pack',
      '/rwc/fab/order-pack/file',
      '/rwc/fab/pcb-svg',
      '/rwc/router/orders',
      '/rwc/router/orders/advance',
      '/rwc/fleet/devices',
      '/rwc/fleet/remove',
      '/rwc/fleet/status',
      '/rwc/physical-artifacts',
      '/rwc/printer/status',
      '/rwc/printer/command',
      '/rwc/printer/slice',
      '/rwc/printer/camera/config',
      '/rwc/printer/camera/stream',
      '/rwc/printer/camera/snapshot',
    ],
    auth_guards: ['401', '403', '405', '413'],
    traversal_rejections: 7,
    estop_code: eOk.json.receipts.soul_guard.code,
    metrology_rework_ok: true,
    metrology_pass_offset_inner_hole_mm: sPass.json.calibration.recommended_cad_offset_mm.inner_hole_mm,
    memory_active_after_settle: postMem.json.total_active,
    mobile_magic_link_single_use_ok: true,
  }));
} finally {
  server.close();
}
"""
    proc = subprocess.run(
        [
            node_bin,
            "--input-type=module",
            "-e",
            node_script,
            str(plugin_index),
            str(http_runtime),
            str(uninit_runtime),
            str(REPO_ROOT / "software/soul-runtime/rwc_soul.py"),
            str(REPO_ROOT / "software/soul-runtime/rwc_metrology.py"),
            str(REPO_ROOT / "software/organ-loop/printer_bridge.py"),
            str(pilot_bin),
        ],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if proc.returncode != 0:
        raise AssertionError(
            f"rwc-harness-plugin interactive HTTP probe failed (rc={proc.returncode}): "
            f"stderr={proc.stderr.strip()} stdout={proc.stdout.strip()}"
        )
    return json.loads(proc.stdout.strip())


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
    mac_builder = OVERLAY_DIR / "macos-app" / "build_rwc_app.sh"
    mac_dmg_builder = OVERLAY_DIR / "macos-app" / "build_rwc_dmg.sh"
    assert mac_builder.is_file() and mac_dmg_builder.is_file() and (OVERLAY_DIR / "macos-app" / "RWCApp.swift").is_file()
    for script_path in (mac_builder, mac_dmg_builder):
        mac_bash = subprocess.run(["bash", "-n", str(script_path)], capture_output=True, text=True, check=False)
        assert mac_bash.returncode == 0, mac_bash.stderr
    codex_sync = OVERLAY_DIR / "sync_codex_oauth.mjs"
    assert codex_sync.is_file()
    node_bin = shutil.which("node")
    if node_bin:
        codex_check = subprocess.run([node_bin, "--check", str(codex_sync)], capture_output=True, text=True, check=False)
        assert codex_check.returncode == 0, codex_check.stderr
        for rel in ("lib/index.js", "lib/client.js"):
            nc = subprocess.run([node_bin, "--check", str(plugin_dir / rel)], capture_output=True, text=True, check=False)
            assert nc.returncode == 0, f"node --check failed for {rel}: {nc.stderr}"

    with tempfile.TemporaryDirectory(prefix="rwc-dsh-fullstack-") as td:
        tmp = pathlib.Path(td)
        runtime_dir = tmp / "runtime"
        runtime_dir.mkdir()
        photo_path = tmp / "coupon_top.jpg"
        wo_path = _seed_ephemeral_runtime(runtime_dir, photo_path)

        plugin_http_report: dict[str, Any] | None = None
        if node_bin:
            http_runtime = tmp / "http_runtime"
            http_runtime.mkdir()
            _seed_ephemeral_runtime(http_runtime, tmp / "http_unused_photo.jpg")
            plugin_http_report = _verify_plugin_interactive_http(
                node_bin=node_bin,
                plugin_index=plugin_dir / "lib" / "index.js",
                http_runtime=http_runtime,
                uninit_runtime=tmp / "uninitialized-runtime",
                pilot_bin=pilot_bin,
            )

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
        assert "get_cad_compensation" in print_tools and "emergency_stop" in print_tools and "printer_command" in print_tools
        assert len(print_tools) == 7, print_tools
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

        # 5) rwc_fab: unified 5-mode execution & China-to-Global consolidation MCP
        fab_resps = _run_mcp_session(
            [sys.executable, "-B", str(REPO_ROOT / "software/fab-api/rwc_fab_mcp.py"), "--root", str(runtime_dir)],
            [
                {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {"name": "fab_list_adapters", "arguments": {}},
                },
                {
                    "jsonrpc": "2.0",
                    "id": 4,
                    "method": "tools/call",
                    "params": {
                        "name": "fab_plan_consolidation",
                        "arguments": {
                            "destination_country": "US",
                            "sub_orders": [
                                {"name": "JLC PCB", "supplier": "jlc_ecosystem", "mass_g": 80, "hs_code": "8534.00"},
                                {"name": "BLDC Servo", "supplier": "1688", "mass_g": 200, "has_magnet": True, "hs_code": "8501.10"},
                            ],
                        },
                    },
                },
            ],
            env={"RWC_RUNTIME_DIR": str(runtime_dir)},
        )
        fab_tools = sorted(t["name"] for t in fab_resps[1]["result"]["tools"])
        assert len(fab_tools) == 9, fab_tools
        fab_adapters = _decode_tool_json(fab_resps[2])
        assert len(fab_adapters["adapters"]) == 5, fab_adapters
        fab_plan = _decode_tool_json(fab_resps[3])
        assert fab_plan["ok"] is True and len(fab_plan["parcel_splits"]) == 2, fab_plan

        return {
            "ok": True,
            "dsh": dsh_report,
            "plugin_assets": plugin_asset_hashes,
            "plugin_interactive_http": plugin_http_report,
            "servers": {
                "rwc_soul": {
                    "tools": len(soul_tools),
                    "instructions_chars": len(soul_instr),
                    "fail_closed_device_guard": True,
                    "metrology_settle_verdict": settle_data["verdict"],
                },
                "rwc_fab": {
                    "tools": len(fab_tools),
                    "adapters": len(fab_adapters["adapters"]),
                    "consolidation_lanes": len(fab_plan["parcel_splits"]),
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

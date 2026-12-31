/**
 * Unit & Live Loopback Integration Tests for RWC Fleet Adapter & Order-Tracker Engines
 *
 * Pure Node built-in assertions (`node:assert/strict`) + local loopback
 * `node:http` mock servers. Zero external dependencies, zero spend.
 */

import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import fs from 'node:fs'
import http from 'node:http'
import os from 'node:os'
import path from 'node:path'

import fleetDefault, {
  FleetStoreError,
  SUPPORTED_PROTOCOLS,
  UnsafeEndpointError,
  listDevices,
  probeDeviceStatus,
  removeDevice,
  upsertDevice,
  validateDeviceEndpoint,
} from './rwc-harness-plugin/lib/fleet_adapter.js'

import orderDefault, {
  ALLOWED_TRANSITIONS,
  GENESIS_PREV_HASH,
  InvalidTransitionError,
  ORDER_SCHEMA_VERSION,
  ORDER_STATES,
  OrderNotFoundError,
  SpendGateError,
  advanceOrder,
  computeTransitionEventHash,
  createOrderFromRoute,
  getActiveWorldMapMilestones,
  getOrder,
  listOrders,
  verifyOrderAuditChain,
} from './rwc-harness-plugin/lib/order_tracker.js'

function startMockServer(handler) {
  return new Promise((resolve, reject) => {
    const server = http.createServer(handler)
    server.on('error', reject)
    server.listen(0, '127.0.0.1', () => {
      const addr = server.address()
      resolve({
        server,
        port: addr.port,
        baseUrl: `http://127.0.0.1:${addr.port}`,
        close: () => new Promise((res) => server.close(() => res())),
      })
    })
  })
}

const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'rwc-pr197-test-'))
const prevFleetEnv = process.env.RWC_FLEET_CONFIG_PATH
const prevOrdersEnv = process.env.RWC_ORDERS_STORE_PATH

try {
  // =========================================================================
  // PART 1: fleet_adapter.js — SSRF Guard, 0600 Persistence, Zero Secret Echo,
  //         Symlink Refusal, and Live Loopback Multi-Protocol Probing
  // =========================================================================

  assert.equal(typeof fleetDefault.listDevices, 'function')
  assert.equal(typeof fleetDefault.probeDeviceStatus, 'function')
  assert.deepEqual(SUPPORTED_PROTOCOLS, [
    'bambu_local',
    'moonraker',
    'octoprint',
    'prusalink',
    'grblhal',
    'filament0',
  ])

  // 1.1 Fail-closed SSRF guard tests
  const alwaysBlockedUrls = [
    'file:///etc/passwd',
    'ftp://127.0.0.1/gcode',
    'gopher://127.0.0.1:7125/',
    'http://169.254.169.254/latest/meta-data/',
    'https://169.254.169.254/latest/meta-data/',
    'http://169.254.170.2/v2/credentials',
    'http://[fd00:ec2::254]/latest/meta-data/',
    'http://[fe80::1]/status',
    'http://[::ffff:169.254.169.254]/latest/meta-data/',
    'http://metadata.google.internal/computeMetadata/v1/',
    'http://100.100.100.200/latest/meta-data/',
    'http://0.0.0.0:7125/',
    'http://2852039166/',
    'http://0xa9fea9fe/',
    'http://admin:supersecret@127.0.0.1:7125/',
    'https://user:pass@printer.example.org/',
    'http://printer.example.org/api/printer',
    'http://8.8.8.8/api',
    'http://internal-host/api',
  ]

  for (const badUrl of alwaysBlockedUrls) {
    assert.throws(
      () => validateDeviceEndpoint(badUrl, false),
      UnsafeEndpointError,
      `Expected SSRF block (allowLan=false) for ${badUrl}`,
    )
    assert.throws(
      () => validateDeviceEndpoint(badUrl, true),
      UnsafeEndpointError,
      `Expected SSRF block (allowLan=true) for ${badUrl}`,
    )
  }

  // RFC-1918 & .local LAN blocked over HTTP unless allowLan: true
  for (const lanUrl of [
    'http://192.168.1.42:7125',
    'http://10.0.0.15:5000',
    'http://172.16.4.9:80',
    'http://fab0.local:7125',
  ]) {
    assert.throws(
      () => validateDeviceEndpoint(lanUrl, false),
      UnsafeEndpointError,
      `Expected LAN HTTP block without allowLan=true for ${lanUrl}`,
    )
    assert.equal(validateDeviceEndpoint(lanUrl, true), lanUrl)
  }

  // Loopback & HTTPS permitted
  assert.equal(validateDeviceEndpoint('http://127.0.0.1:7125/', false), 'http://127.0.0.1:7125')
  assert.equal(validateDeviceEndpoint('http://localhost:5000', false), 'http://localhost:5000')
  assert.equal(validateDeviceEndpoint('http://[::1]:7125', false), 'http://[::1]:7125')
  assert.equal(validateDeviceEndpoint('https://fab.example.org/api', false), 'https://fab.example.org/api')
  assert.equal(validateDeviceEndpoint('https://192.168.1.50/api', false), 'https://192.168.1.50/api')

  // 1.2 Atomic 0600 persistence, zero API key echo, update preservation & removal
  const fleetPath = path.join(tmpRoot, 'fleet.json')
  process.env.RWC_FLEET_CONFIG_PATH = fleetPath
  assert.deepEqual(listDevices(), [])

  const secretOctoKey = 'octo-live-secret-token-987654321'
  const secretPrusaKey = 'prusa-bearer-secret-11223344'

  const savedOcto = upsertDevice({
    id: 'bench-octo-1',
    name: 'Bench OctoPrint MK3S',
    protocol: 'octoprint',
    endpoint: 'http://192.168.1.50:5000',
    allow_lan: true,
    api_key: secretOctoKey,
    build_volume_mm: [250, 210, 210],
    materials: ['PLA', 'PETG'],
    max_nozzle_temp_c: 255,
    max_bed_temp_c: 95,
    max_voltage_v: 24,
  })
  assert.equal(savedOcto.id, 'bench-octo-1')
  assert.equal(savedOcto.has_api_key, true)
  assert.equal('api_key' in savedOcto, false, 'upsertDevice must never echo api_key')

  // Verify 0600 file permissions on disk
  const fleetMode = fs.statSync(fleetPath).mode & 0o777
  assert.equal(fleetMode, 0o600, `Fleet store must be chmod 0600, got ${fleetMode.toString(8)}`)

  // Upsert remaining supported protocols
  upsertDevice({
    id: 'fab0-klipper',
    name: 'RWC Fab-0 CoreXY',
    protocol: 'moonraker',
    endpoint: 'http://127.0.0.1:7125',
    materials: ['PLA', 'PETG', 'ABS'],
  })
  upsertDevice({
    id: 'mill0-cnc',
    name: 'RWC Mill-0 Desktop CNC',
    protocol: 'grblhal',
    endpoint: 'http://127.0.0.1:8088',
  })
  upsertDevice({
    id: 'filament0-pull',
    name: 'RWC Filament-0 PET Pulltruder',
    protocol: 'filament0',
    serial_port: '/dev/tty.usbmodem101',
  })
  upsertDevice({
    id: 'bambu-p2s',
    name: 'Bambu Lab Local Bench',
    protocol: 'bambu_local',
    endpoint: 'http://192.168.1.80:8090',
    allow_lan: true,
  })

  // Updating metadata without passing api_key preserves stored secret
  const updatedOcto = upsertDevice({
    id: 'bench-octo-1',
    name: 'Bench OctoPrint MK3S+',
    protocol: 'octoprint',
    endpoint: 'http://192.168.1.50:5000',
    allow_lan: true,
  })
  assert.equal(updatedOcto.name, 'Bench OctoPrint MK3S+')
  assert.equal(updatedOcto.has_api_key, true, 'Existing api_key must be preserved when omitted on update')

  const listed = listDevices()
  assert.equal(listed.length, 5)
  for (const dev of listed) {
    assert.equal('api_key' in dev, false, 'listDevices must never expose api_key property')
    assert.equal(typeof dev.has_api_key, 'boolean')
  }
  assert.equal(
    JSON.stringify(listed).includes(secretOctoKey),
    false,
    'Raw API key must never appear anywhere in listDevices() output',
  )
  assert.equal(listed.find((d) => d.id === 'bench-octo-1').has_api_key, true)
  assert.equal(listed.find((d) => d.id === 'fab0-klipper').has_api_key, false)

  // Symlink refusal on fleet config file
  const realTarget = path.join(tmpRoot, 'real-target.json')
  fs.writeFileSync(realTarget, '{"devices":[]}\n', { mode: 0o600 })
  const symlinkFleet = path.join(tmpRoot, 'fleet-symlink.json')
  fs.symlinkSync(realTarget, symlinkFleet)
  assert.throws(
    () => listDevices({ configPath: symlinkFleet }),
    FleetStoreError,
    'listDevices must refuse symlinked fleet config',
  )
  assert.throws(
    () => upsertDevice({
      id: 'bad-sym',
      name: 'Should Fail',
      protocol: 'moonraker',
      endpoint: 'http://127.0.0.1:7125',
    }, { configPath: symlinkFleet }),
    FleetStoreError,
    'upsertDevice must refuse symlinked fleet config',
  )

  // Remove device
  const rem = removeDevice('bambu-p2s')
  assert.equal(rem.ok, true)
  assert.equal(rem.removed, true)
  assert.equal(listDevices().length, 4)

  // 1.3 Live loopback HTTP status polling across Moonraker, OctoPrint, PrusaLink, grblHAL, Filament-0
  let seenMoonrakerPath = null
  let seenMoonrakerKey = null
  const moonrakerMock = await startMockServer((req, res) => {
    seenMoonrakerPath = req.url
    seenMoonrakerKey = req.headers['x-api-key'] || null
    res.writeHead(200, { 'Content-Type': 'application/json' })
    res.end(JSON.stringify({
      result: {
        status: {
          extruder: { temperature: 214.8, target: 215.0 },
          heater_bed: { temperature: 60.1, target: 60.0 },
          print_stats: { state: 'printing', filename: 'node0_shell_v2.gcode', print_duration: 1420.5 },
          virtual_sdcard: { progress: 0.642 },
        },
      },
    }))
  })

  let seenOctoKey = null
  const octoMock = await startMockServer((req, res) => {
    seenOctoKey = req.headers['x-api-key'] || null
    if (seenOctoKey !== secretOctoKey) {
      res.writeHead(403, { 'Content-Type': 'application/json' })
      res.end(JSON.stringify({ error: 'Invalid API key' }))
      return
    }
    res.writeHead(200, { 'Content-Type': 'application/json' })
    if (req.url === '/api/printer') {
      res.end(JSON.stringify({
        state: { text: 'Operational' },
        temperature: {
          tool0: { actual: 24.3, target: 0 },
          bed: { actual: 22.8, target: 0 },
        },
      }))
    } else if (req.url === '/api/job') {
      res.end(JSON.stringify({
        state: 'Operational',
        progress: { completion: 100.0 },
        job: { file: { display: 'calibration_cube.gcode' } },
      }))
    } else {
      res.writeHead(404)
      res.end('{}')
    }
  })

  let seenPrusaAuth = null
  const prusaMock = await startMockServer((req, res) => {
    seenPrusaAuth = req.headers.authorization || null
    if (seenPrusaAuth !== `Bearer ${secretPrusaKey}`) {
      res.writeHead(401, { 'Content-Type': 'application/json' })
      res.end(JSON.stringify({ error: 'Unauthorized' }))
      return
    }
    if (req.url === '/api/v1/status') {
      res.writeHead(200, { 'Content-Type': 'application/json' })
      res.end(JSON.stringify({
        printer: {
          state: 'PRINTING',
          temp_nozzle: 230.2,
          target_nozzle: 230.0,
          temp_bed: 85.0,
          target_bed: 85.0,
        },
        job: {
          progress: 48.5,
          file: { display_name: 'fab0_xy_carriage.bgcode' },
        },
      }))
      return
    }
    res.writeHead(404)
    res.end('{}')
  })

  const grblMock = await startMockServer((req, res) => {
    if (req.url === '/command?commandText=%3F') {
      res.writeHead(200, { 'Content-Type': 'text/plain' })
      res.end('<Run|MPos:12.500,-4.250,1.000|FS:650,12000|Pn:P>\n')
      return
    }
    res.writeHead(404)
    res.end('not found')
  })

  const filament0Mock = await startMockServer((req, res) => {
    if (req.url === '/status') {
      res.writeHead(200, { 'Content-Type': 'application/json' })
      res.end(JSON.stringify({
        temp_primary_c: 235.4,
        temp_secondary_c: 234.9,
        target_temp_c: 235.0,
        diameter_mm: 1.752,
        pull_rpm: 18.5,
        bus_voltage_v: 24.1,
        mode: 'extruding',
        estop_latched: false,
      }))
      return
    }
    res.writeHead(404)
    res.end('{}')
  })

  const filament0AlertMock = await startMockServer((req, res) => {
    if (req.url === '/status') {
      res.writeHead(200, { 'Content-Type': 'application/json' })
      res.end(JSON.stringify({
        temp_primary_c: 272.0,
        temp_secondary_c: 240.0,
        bus_voltage_v: 52.5,
        mode: 'estop',
        estop_latched: true,
        estop_reason: 'over_temp_and_voltage',
      }))
      return
    }
    res.writeHead(404)
    res.end('{}')
  })

  const bambuMock = await startMockServer((req, res) => {
    if (req.url === '/status') {
      res.writeHead(200, { 'Content-Type': 'application/json' })
      res.end(JSON.stringify({
        gcode_state: 'RUNNING',
        nozzle_temper: 220.0,
        nozzle_target_temper: 220.0,
        bed_temper: 55.0,
        bed_target_temper: 55.0,
        mc_percent: 33,
        subtask_name: 'node0_shell.3mf',
      }))
      return
    }
    res.writeHead(404)
    res.end('{}')
  })

  const redirectMock = await startMockServer((_req, res) => {
    res.writeHead(302, { Location: 'http://169.254.169.254/latest/meta-data/' })
    res.end()
  })

  const hangingMock = await startMockServer((_req, _res) => {
    // Intentionally never respond to exercise timeout + clean offline fallback
  })

  try {
    // Store live loopback devices and probe using sanitized records from listDevices()
    const moonDev = upsertDevice({
      id: 'live-moonraker',
      name: 'Live Fab-0 Moonraker',
      protocol: 'moonraker',
      endpoint: moonrakerMock.baseUrl,
      api_key: 'moon-secret-key-42',
    })
    const moonStatus = await probeDeviceStatus(moonDev)
    assert.equal(moonStatus.ok, true)
    assert.equal(moonStatus.online, true)
    assert.equal(moonStatus.state, 'printing')
    assert.equal(moonStatus.nozzle_temp_c, 214.8)
    assert.equal(moonStatus.bed_temp_c, 60.1)
    assert.equal(moonStatus.progress_pct, 64.2)
    assert.equal(moonStatus.job_name, 'node0_shell_v2.gcode')
    assert.equal(moonStatus.has_api_key, true)
    assert.equal('api_key' in moonStatus, false)
    assert.ok(seenMoonrakerPath.startsWith('/printer/objects/query'))
    assert.equal(seenMoonrakerKey, 'moon-secret-key-42')

    const octoDev = upsertDevice({
      id: 'live-octoprint',
      name: 'Live OctoPrint',
      protocol: 'octoprint',
      endpoint: octoMock.baseUrl,
      api_key: secretOctoKey,
    })
    // Probe using sanitized device object (must transparently load secret from 0600 file!)
    const octoStatus = await probeDeviceStatus(octoDev)
    assert.equal(octoStatus.ok, true)
    assert.equal(octoStatus.online, true)
    assert.equal(octoStatus.state, 'idle')
    assert.equal(octoStatus.nozzle_temp_c, 24.3)
    assert.equal(octoStatus.progress_pct, 100)
    assert.equal(octoStatus.job_name, 'calibration_cube.gcode')
    assert.equal(seenOctoKey, secretOctoKey)
    assert.equal(JSON.stringify(octoStatus).includes(secretOctoKey), false)

    const prusaDev = upsertDevice({
      id: 'live-prusalink',
      name: 'Live PrusaLink MK4',
      protocol: 'prusalink',
      endpoint: prusaMock.baseUrl,
      auth_scheme: 'Bearer',
      api_key: secretPrusaKey,
    })
    const prusaStatus = await probeDeviceStatus('live-prusalink')
    assert.equal(prusaStatus.ok, true)
    assert.equal(prusaStatus.online, true)
    assert.equal(prusaStatus.state, 'printing')
    assert.equal(prusaStatus.nozzle_temp_c, 230.2)
    assert.equal(prusaStatus.bed_temp_c, 85)
    assert.equal(prusaStatus.progress_pct, 48.5)
    assert.equal(prusaStatus.job_name, 'fab0_xy_carriage.bgcode')
    assert.equal(seenPrusaAuth, `Bearer ${secretPrusaKey}`)
    assert.equal(JSON.stringify(prusaStatus).includes(secretPrusaKey), false)
    assert.equal(prusaDev.has_api_key, true)

    const grblStatus = await probeDeviceStatus({
      id: 'live-mill0',
      name: 'Live RWC Mill-0',
      protocol: 'grblhal',
      endpoint: grblMock.baseUrl,
    })
    assert.equal(grblStatus.ok, true)
    assert.equal(grblStatus.online, true)
    assert.equal(grblStatus.state, 'running')
    assert.deepEqual(grblStatus.telemetry.mpos_mm, [12.5, -4.25, 1])
    assert.equal(grblStatus.telemetry.feed_rate_mm_min, 650)
    assert.equal(grblStatus.telemetry.spindle_rpm, 12000)

    const filStatus = await probeDeviceStatus({
      id: 'live-filament0',
      name: 'Live RWC Filament-0',
      protocol: 'filament0',
      endpoint: filament0Mock.baseUrl,
    })
    assert.equal(filStatus.ok, true)
    assert.equal(filStatus.online, true)
    assert.equal(filStatus.state, 'running')
    assert.equal(filStatus.telemetry.diameter_mm, 1.752)
    assert.equal(filStatus.telemetry.bus_voltage_v, 24.1)
    assert.deepEqual(filStatus.safety_alerts, [])

    const filAlertStatus = await probeDeviceStatus({
      id: 'live-filament0-alert',
      name: 'Filament-0 Fault Bench',
      protocol: 'filament0',
      endpoint: filament0AlertMock.baseUrl,
    })
    assert.equal(filAlertStatus.ok, true)
    assert.equal(filAlertStatus.state, 'estop')
    assert.ok(filAlertStatus.safety_alerts.length >= 2, 'Must flag both over-temp and >48V ceiling')

    const bambuStatus = await probeDeviceStatus({
      id: 'live-bambu',
      name: 'Live Bambu Bridge',
      protocol: 'bambu_local',
      endpoint: bambuMock.baseUrl,
    })
    assert.equal(bambuStatus.ok, true)
    assert.equal(bambuStatus.online, true)
    assert.equal(bambuStatus.state, 'running')
    assert.equal(bambuStatus.progress_pct, 33)
    assert.equal(bambuStatus.job_name, 'node0_shell.3mf')

    // HTTP 3xx redirect blocked fail-closed (never follows to metadata IP)
    await assert.rejects(
      () => probeDeviceStatus({
        id: 'redir-test',
        protocol: 'moonraker',
        endpoint: redirectMock.baseUrl,
      }),
      UnsafeEndpointError,
    )

    // Direct SSRF attempt to probeDeviceStatus throws UnsafeEndpointError fail-closed
    await assert.rejects(
      () => probeDeviceStatus({
        id: 'ssrf-test',
        protocol: 'moonraker',
        endpoint: 'http://169.254.169.254/latest/meta-data/',
        allow_lan: true,
      }),
      UnsafeEndpointError,
    )

    // Clean offline fallback on timeout
    const timedOut = await probeDeviceStatus(
      {
        id: 'slow-printer',
        name: 'Slow Printer',
        protocol: 'moonraker',
        endpoint: hangingMock.baseUrl,
      },
      { timeoutMs: 250 },
    )
    assert.equal(timedOut.ok, false)
    assert.equal(timedOut.online, false)
    assert.equal(timedOut.state, 'offline')
    assert.match(timedOut.error, /timed out/i)

    // Clean offline fallback on closed loopback port
    const closedPort = hangingMock.port
    await hangingMock.close()
    const offlineRes = await probeDeviceStatus({
      id: 'offline-printer',
      name: 'Offline Printer',
      protocol: 'octoprint',
      endpoint: `http://127.0.0.1:${closedPort}`,
      api_key: secretOctoKey,
    })
    assert.equal(offlineRes.ok, false)
    assert.equal(offlineRes.online, false)
    assert.equal(offlineRes.state, 'offline')
    assert.equal(JSON.stringify(offlineRes).includes(secretOctoKey), false)
  } finally {
    await Promise.allSettled([
      moonrakerMock.close(),
      octoMock.close(),
      prusaMock.close(),
      grblMock.close(),
      filament0Mock.close(),
      filament0AlertMock.close(),
      bambuMock.close(),
      redirectMock.close(),
      hangingMock.close(),
    ])
  }

  // =========================================================================
  // PART 2: order_tracker.js — rwrp.order.v1 12-State FSM, Fail-Closed Spend
  //         Gate, SHA-256 Tamper-Evident Chain & 2.5D World Map Milestones
  // =========================================================================

  assert.equal(typeof orderDefault.createOrderFromRoute, 'function')
  assert.equal(ORDER_STATES.length, 12)
  assert.equal(Object.keys(ALLOWED_TRANSITIONS).length, 12)

  const ordersPath = path.join(tmpRoot, 'orders.json')
  process.env.RWC_ORDERS_STORE_PATH = ordersPath
  assert.deepEqual(listOrders(), [])

  // 2.1 Create multi-part Node-0 assembly order from realistic rwrp.assembly_plan.v1
  const node0AssemblyPlan = {
    ok: true,
    schema: 'rwrp.assembly_plan.v1',
    router: 'realworld-router',
    version: '1.0.0',
    assembly_id: 'node0_full_kit',
    title: 'RWC Node-0 Full Hardware Body Kit',
    strategy: 'balanced',
    destination_country: 'US',
    consolidate_cn: true,
    direct_total_usd: '144.00',
    consolidated_total_usd: '129.75',
    consolidation_savings_usd: '14.25',
    recommended_total_usd: '129.75',
    critical_path_lead_days: 13,
    quote_sources_summary: {
      local_edge: 2,
      live_api: 0,
      formula_estimate_pre_api: 3,
    },
    compliance: {
      allowed: true,
      violations: [],
      warnings: [],
      hazmat_flags: { has_battery: false, has_magnet: false, has_rf: true },
      recommended_shipping_channel: 'special_rf_compliance_air',
    },
    consolidation: {
      applied: true,
      hub_provider_id: 'cn_consolidation_hub',
      cn_part_ids: ['node0_controller_pcb', 'node0_cnc_servo_bracket', 'node0_core_ics_bom'],
      cn_part_count: 3,
      consolidation_savings_usd: '14.25',
    },
    parts: [
      {
        part_id: 'node0_controller_pcb',
        name: 'Node-0 Controller & Bus-Servo PCB+SMT (5pcs)',
        process: 'pcb_smt',
        ok: true,
        selected: {
          provider_id: 'jlcpcb',
          display_name: 'JLCPCB',
          region: 'CN',
          quote_source: 'formula_estimate_pre_api',
          estimated_landed_usd: '40.50',
          total_lead_days: 9,
        },
      },
      {
        part_id: 'node0_enclosure_shell',
        name: 'Node-0 Calibrated PLA Enclosure Shell',
        process: '3dp_fdm',
        ok: true,
        selected: {
          provider_id: 'bambu_local',
          display_name: 'Bambu Local Bench',
          region: 'LOCAL',
          quote_source: 'local_edge',
          estimated_landed_usd: '0.61',
          total_lead_days: 1,
        },
      },
      {
        part_id: 'node0_cnc_servo_bracket',
        name: 'Node-0 CNC 6061-T6 Servo Mounting Bracket',
        process: 'cnc_alu',
        ok: true,
        selected: {
          provider_id: 'jlc3dp_cnc',
          display_name: 'JLC-CNC',
          region: 'CN',
          quote_source: 'formula_estimate_pre_api',
          estimated_landed_usd: '66.76',
          total_lead_days: 10,
        },
      },
      {
        part_id: 'node0_core_ics_bom',
        name: 'Node-0 Core IC & Sensor Spare Kit',
        process: 'parts_bom',
        ok: true,
        selected: {
          provider_id: 'lcsc',
          display_name: 'LCSC',
          region: 'CN',
          quote_source: 'formula_estimate_pre_api',
          estimated_landed_usd: '21.13',
          total_lead_days: 7,
        },
      },
      {
        part_id: 'node0_metrology_qc',
        name: 'Node-0 Caliper Metrology & Bench Assembly Check',
        process: 'human_assembly',
        ok: true,
        selected: {
          provider_id: 'human_dispatch',
          display_name: 'Human Dispatch',
          region: 'US',
          quote_source: 'local_edge',
          estimated_landed_usd: '15.00',
          total_lead_days: 2,
        },
      },
    ],
  }

  const asmOrder = createOrderFromRoute(node0AssemblyPlan, {
    orderId: 'ORD-ASM-NODE0-001',
    actor: 'test-harness',
  })
  assert.equal(asmOrder.schema, ORDER_SCHEMA_VERSION)
  assert.equal(asmOrder.order_id, 'ORD-ASM-NODE0-001')
  assert.equal(asmOrder.order_kind, 'assembly')
  assert.equal(asmOrder.state, 'QUOTED')
  assert.equal(asmOrder.estimated_landed_usd, '129.75')
  assert.equal(asmOrder.audit_chain_valid, true)
  assert.equal(asmOrder.events.length, 1)
  assert.equal(asmOrder.events[0].prev_hash, GENESIS_PREV_HASH)
  assert.equal(asmOrder.children.length, 5)
  assert.ok(asmOrder.consolidation_bundle_id, 'CN consolidation bundle ID must be assigned')

  // Verify 0600 file permissions on orders store
  const ordersMode = fs.statSync(ordersPath).mode & 0o777
  assert.equal(ordersMode, 0o600, `Orders store must be chmod 0600, got ${ordersMode.toString(8)}`)

  // Symlink refusal on orders store
  const symlinkOrders = path.join(tmpRoot, 'orders-symlink.json')
  fs.symlinkSync(ordersPath, symlinkOrders)
  assert.throws(
    () => listOrders({ storePath: symlinkOrders }),
    /symlink/i,
    'listOrders must refuse symlinked store path',
  )

  // Verify CN sub-orders inherit bundle ID while LOCAL/US do not
  const pcbSub = asmOrder.children.find((c) => c.part_id === 'node0_controller_pcb')
  const localSub = asmOrder.children.find((c) => c.part_id === 'node0_enclosure_shell')
  assert.equal(pcbSub.consolidation_bundle_id, asmOrder.consolidation_bundle_id)
  assert.equal(localSub.consolidation_bundle_id, null)

  // 2.2 Fail-closed Human Spend Gate blocking tests
  const approvalToken1 = 'founder-human-spend-token-approve-2026'
  const approvalToken2 = 'founder-human-spend-token-place-2026'
  const expectedToken1Hash = createHash('sha256').update(approvalToken1, 'utf8').digest('hex')
  const expectedToken2Hash = createHash('sha256').update(approvalToken2, 'utf8').digest('hex')

  // Blocked: missing spend_approval_token
  assert.throws(
    () => advanceOrder(pcbSub.order_id, 'APPROVED', {
      approved_by: 'founder@rwc',
      max_spend_usd: '50.00',
    }),
    SpendGateError,
  )
  // Blocked: missing approved_by
  assert.throws(
    () => advanceOrder(pcbSub.order_id, 'APPROVED', {
      spend_approval_token: approvalToken1,
      max_spend_usd: '50.00',
    }),
    SpendGateError,
  )
  // Blocked: max_spend_usd < estimated_landed_usd (40.50)
  assert.throws(
    () => advanceOrder(pcbSub.order_id, 'APPROVED', {
      spend_approval_token: approvalToken1,
      approved_by: 'founder@rwc',
      max_spend_usd: '40.49',
    }),
    SpendGateError,
  )

  // Illegal jump rejection from QUOTED
  assert.throws(() => advanceOrder(pcbSub.order_id, 'PLACED', {
    spend_approval_token: approvalToken1,
    approved_by: 'founder@rwc',
    max_spend_usd: '50.00',
  }), InvalidTransitionError)
  assert.throws(() => advanceOrder(pcbSub.order_id, 'SHIPPED'), InvalidTransitionError)
  assert.throws(() => advanceOrder(pcbSub.order_id, 'METROLOGY_PASS'), InvalidTransitionError)

  // 2.3 Full valid lifecycle from QUOTED -> METROLOGY_PASS (via CN Consolidation Hub)
  const s1 = advanceOrder(pcbSub.order_id, 'APPROVED', {
    actor: 'founder',
    note: 'Approved JLCPCB Node-0 controller SMT build',
    spend_approval_token: approvalToken1,
    approved_by: 'founder',
    max_spend_usd: '45.00',
  })
  assert.equal(s1.state, 'APPROVED')
  assert.equal(s1.spend_approval_token_sha256, expectedToken1Hash)
  assert.equal('spend_approval_token' in s1, false)
  assert.equal(s1.audit_chain_valid, true)

  const s2 = advanceOrder(pcbSub.order_id, 'ORDER_PACK_EXPORTED', {
    actor: 'router',
    note: 'Exported Gerber X2 + BOM + CPL order pack',
  })
  assert.equal(s2.state, 'ORDER_PACK_EXPORTED')

  // Spend Gate MUST also block ORDER_PACK_EXPORTED -> PLACED without token or sufficient budget
  assert.throws(
    () => advanceOrder(pcbSub.order_id, 'PLACED', {
      approved_by: 'founder',
      max_spend_usd: '45.00',
    }),
    SpendGateError,
  )
  assert.throws(
    () => advanceOrder(pcbSub.order_id, 'PLACED', {
      spend_approval_token: approvalToken2,
      approved_by: 'founder',
      max_spend_usd: '35.00',
    }),
    SpendGateError,
  )

  const s3 = advanceOrder(pcbSub.order_id, 'PLACED', {
    actor: 'founder',
    note: 'Placed on JLCPCB portal',
    spend_approval_token: approvalToken2,
    approved_by: 'founder',
    max_spend_usd: '45.00',
  })
  assert.equal(s3.state, 'PLACED')
  assert.equal(s3.spend_approval_token_sha256, expectedToken2Hash)

  // Verify raw spend approval tokens NEVER exist on disk anywhere in orders.json!
  const diskRaw = fs.readFileSync(ordersPath, 'utf8')
  assert.equal(diskRaw.includes(approvalToken1), false, 'Plaintext approval token 1 leaked to disk!')
  assert.equal(diskRaw.includes(approvalToken2), false, 'Plaintext approval token 2 leaked to disk!')
  assert.ok(diskRaw.includes(expectedToken1Hash))
  assert.ok(diskRaw.includes(expectedToken2Hash))

  advanceOrder(pcbSub.order_id, 'IN_PRODUCTION', { actor: 'jlcpcb', note: 'SMT reflow started' })
  advanceOrder(pcbSub.order_id, 'SHIPPED', {
    actor: 'jlcpcb',
    carrier: 'SF-Express',
    tracking_number: 'SF123456789CN',
    note: 'Dispatched domestic CN leg to hub',
  })

  // Illegal jump: SHIPPED -> CONSOLIDATION_OUTBOUND must fail (must enter CONSOLIDATION_INBOUND first)
  assert.throws(
    () => advanceOrder(pcbSub.order_id, 'CONSOLIDATION_OUTBOUND'),
    InvalidTransitionError,
  )

  advanceOrder(pcbSub.order_id, 'CONSOLIDATION_INBOUND', {
    actor: 'cn_hub',
    note: 'Arrived at South China consolidation warehouse, ArUco QC passed',
  })
  advanceOrder(pcbSub.order_id, 'CONSOLIDATION_OUTBOUND', {
    actor: 'cn_hub',
    carrier: 'DHL-Express',
    tracking_number: 'DHL99887766US',
    note: 'Air parcel departed to US',
  })

  // Verify active World Map milestones BEFORE final metrology completion!
  const cncSub = asmOrder.children.find((c) => c.part_id === 'node0_cnc_servo_bracket')
  advanceOrder(cncSub.order_id, 'APPROVED', {
    spend_approval_token: 'tok-cnc-1',
    approved_by: 'founder',
    max_spend_usd: '75.00',
  })
  advanceOrder(cncSub.order_id, 'ORDER_PACK_EXPORTED')
  advanceOrder(cncSub.order_id, 'PLACED', {
    spend_approval_token: 'tok-cnc-2',
    approved_by: 'founder',
    max_spend_usd: '75.00',
  })
  advanceOrder(cncSub.order_id, 'IN_PRODUCTION', { actor: 'jlc3dp_cnc' })

  const milestones = getActiveWorldMapMilestones()
  assert.equal(milestones.length, 6, 'Parent assembly + 5 active sub-orders should appear on map')
  const pcbMarker = milestones.find((m) => m.order_id === pcbSub.order_id)
  const cncMarker = milestones.find((m) => m.order_id === cncSub.order_id)
  assert.ok(pcbMarker && cncMarker)
  assert.equal(pcbMarker.state, 'CONSOLIDATION_OUTBOUND')
  assert.equal(pcbMarker.stage, 'consolidation_outbound')
  assert.equal(pcbMarker.tracking_number, 'DHL99887766US')
  assert.equal(pcbMarker.carrier, 'DHL-Express')
  assert.equal(cncMarker.state, 'IN_PRODUCTION')
  assert.equal(cncMarker.x, 738)
  assert.equal(cncMarker.y, 180)
  for (const m of milestones) {
    assert.ok(Number.isFinite(m.x) && m.x >= 0 && m.x <= 860, `Marker x out of world map bounds: ${m.x}`)
    assert.ok(Number.isFinite(m.y) && m.y >= 0 && m.y <= 410, `Marker y out of world map bounds: ${m.y}`)
    assert.equal(m.audit_chain_valid, true)
  }

  // Finish PCB lifecycle: DELIVERED -> METROLOGY_PASS with caliper evidence SHA-256
  const evidenceSha = createHash('sha256').update('caliper-photo-node0-pcb-v1').digest('hex')
  advanceOrder(pcbSub.order_id, 'DELIVERED', { actor: 'founder', note: 'Parcel delivered to bench' })
  const finalPcb = advanceOrder(pcbSub.order_id, 'METROLOGY_PASS', {
    actor: 'founder',
    evidence_sha256: evidenceSha,
    note: 'All dimensions within +-0.15mm tolerance',
  })
  assert.equal(finalPcb.state, 'METROLOGY_PASS')
  assert.equal(finalPcb.is_terminal, true)
  assert.deepEqual(finalPcb.allowed_next_states, [])
  assert.equal(finalPcb.evidence_sha256, evidenceSha)
  assert.equal(finalPcb.events.length, 10)
  assert.equal(finalPcb.audit_chain_valid, true)

  // Terminal state rejects any further transition
  assert.throws(
    () => advanceOrder(pcbSub.order_id, 'REWORK_REQUIRED'),
    InvalidTransitionError,
  )

  // Completed order excluded from active world map milestones by default, included with includeCompleted: true
  const activeAfterComplete = getActiveWorldMapMilestones()
  assert.equal(activeAfterComplete.some((m) => m.order_id === pcbSub.order_id), false)
  const withCompleted = getActiveWorldMapMilestones({ includeCompleted: true })
  assert.equal(withCompleted.some((m) => m.order_id === pcbSub.order_id), true)

  // 2.4 Rework branch (all 12 states exercised!) & Cancellation branch + single-part RouteDecision
  advanceOrder(cncSub.order_id, 'SHIPPED', { carrier: 'DHL', tracking_number: 'DHL-CNC-001' })
  advanceOrder(cncSub.order_id, 'DELIVERED', { actor: 'founder' })
  const reworkOrder = advanceOrder(cncSub.order_id, 'REWORK_REQUIRED', {
    actor: 'founder',
    note: 'Mounting bore 0.35mm undersized on caliper QC',
  })
  assert.equal(reworkOrder.state, 'REWORK_REQUIRED')
  assert.equal(reworkOrder.is_terminal, false)
  advanceOrder(cncSub.order_id, 'IN_PRODUCTION', { actor: 'jlc3dp_cnc', note: 'Re-machining bore' })
  advanceOrder(cncSub.order_id, 'SHIPPED', { carrier: 'DHL', tracking_number: 'DHL-CNC-002' })
  advanceOrder(cncSub.order_id, 'DELIVERED', { actor: 'founder' })
  const reworkPass = advanceOrder(cncSub.order_id, 'METROLOGY_PASS', {
    actor: 'founder',
    evidence_sha256: createHash('sha256').update('caliper-cnc-rework-pass').digest('hex'),
  })
  assert.equal(reworkPass.state, 'METROLOGY_PASS')
  assert.equal(reworkPass.audit_chain_valid, true)

  const singleOrder = createOrderFromRoute({
    ok: true,
    schema: 'rwrp.route_decision.v1',
    process: 'cnc_alu',
    destination_country: 'US',
    selected: {
      provider_id: 'xometry',
      display_name: 'Xometry US',
      region: 'US',
      quote_source: 'formula_estimate_pre_api',
      estimated_landed_usd: '82.50',
    },
    compliance: { allowed: true, violations: [], warnings: [] },
  })
  assert.equal(singleOrder.order_kind, 'single')
  assert.equal(singleOrder.provider_id, 'xometry')
  const cancelledOrder = advanceOrder(singleOrder.order_id, 'CANCELLED', { note: 'Switched to CN hub' })
  assert.equal(cancelledOrder.state, 'CANCELLED')
  assert.equal(cancelledOrder.is_terminal, true)
  assert.throws(() => advanceOrder(singleOrder.order_id, 'APPROVED', {
    spend_approval_token: 'tok-x',
    approved_by: 'founder',
    max_spend_usd: '100.00',
  }), InvalidTransitionError)

  // Missing order errors cleanly
  assert.equal(getOrder('ORD-DOES-NOT-EXIST'), null)
  assert.throws(() => advanceOrder('ORD-DOES-NOT-EXIST', 'CANCELLED'), OrderNotFoundError)

  // 2.5 SHA-256 audit-chain tamper detection
  const cleanOrder = getOrder(pcbSub.order_id)
  const validCheck = verifyOrderAuditChain(cleanOrder)
  assert.equal(validCheck.ok, true)
  assert.equal(validCheck.valid, true)
  assert.equal(validCheck.event_count, 10)
  assert.deepEqual(validCheck.errors, [])

  // Cross-verify first event hash independently
  const recomputedGenesis = computeTransitionEventHash(cleanOrder.events[0])
  assert.equal(recomputedGenesis, cleanOrder.events[0].event_hash)

  // Tamper 1: Mutate event note
  const tamperedNote = structuredClone(cleanOrder)
  tamperedNote.events[3].note = 'FORGED NOTE'
  const resTamperNote = verifyOrderAuditChain(tamperedNote)
  assert.equal(resTamperNote.valid, false)
  assert.ok(resTamperNote.errors.some((e) => e.includes('tamper detected')))

  // Tamper 2: Reorder two events
  const tamperedOrder = structuredClone(cleanOrder)
  const tmpEv = tamperedOrder.events[4]
  tamperedOrder.events[4] = tamperedOrder.events[5]
  tamperedOrder.events[5] = tmpEv
  const resTamperReorder = verifyOrderAuditChain(tamperedOrder)
  assert.equal(resTamperReorder.valid, false)
  assert.ok(resTamperReorder.errors.length >= 2)

  // Tamper 3: Mutate head_hash / state
  const tamperedHead = structuredClone(cleanOrder)
  tamperedHead.head_hash = 'a'.repeat(64)
  assert.equal(verifyOrderAuditChain(tamperedHead).valid, false)

  // Tamper 4: Raise estimated_landed_usd above approved max_spend_usd
  const tamperedPrice = structuredClone(cleanOrder)
  tamperedPrice.estimated_landed_usd = '999.99'
  assert.equal(verifyOrderAuditChain(tamperedPrice).valid, false)

  // Tamper 5: Inject plaintext spend_approval_token
  const tamperedPlaintext = structuredClone(cleanOrder)
  tamperedPlaintext.events[1].spend_approval_token = 'leaked-secret'
  assert.equal(verifyOrderAuditChain(tamperedPlaintext).valid, false)

  console.log(
    'FLEET_AND_ORDERS_TESTS_OK',
    JSON.stringify({
      fleet_protocols: SUPPORTED_PROTOCOLS.length,
      order_states: ORDER_STATES.length,
      verified_events: finalPcb.events.length,
      active_milestones: activeAfterComplete.length,
    }),
  )
} finally {
  if (prevFleetEnv === undefined) delete process.env.RWC_FLEET_CONFIG_PATH
  else process.env.RWC_FLEET_CONFIG_PATH = prevFleetEnv
  if (prevOrdersEnv === undefined) delete process.env.RWC_ORDERS_STORE_PATH
  else process.env.RWC_ORDERS_STORE_PATH = prevOrdersEnv
  fs.rmSync(tmpRoot, { recursive: true, force: true })
}

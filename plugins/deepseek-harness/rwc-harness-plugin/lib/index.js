import { execFile, execFileSync, spawn } from 'node:child_process'
import { createHash, randomBytes, timingSafeEqual } from 'node:crypto'
import {
  appendFileSync,
  chmodSync,
  closeSync,
  existsSync,
  fsyncSync,
  lstatSync,
  mkdirSync,
  openSync,
  readdirSync,
  readFileSync,
  realpathSync,
  renameSync,
  rmSync,
  statSync,
  unlinkSync,
  writeFileSync,
  writeSync,
} from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import {
  FleetStoreError,
  UnsafeEndpointError,
  listDevices as listFleetDevices,
  probeDeviceStatus as probeFleetDeviceStatus,
  removeDevice as removeFleetDevice,
  upsertDevice as upsertFleetDevice,
} from './fleet_adapter.js'
import {
  InvalidTransitionError,
  OrderNotFoundError,
  OrderTrackerError,
  SpendGateError,
  advanceOrder as advanceTrackedOrder,
  createOrderFromRoute as createTrackedOrderFromRoute,
  getActiveWorldMapMilestones,
  listOrders as listTrackedOrders,
} from './order_tracker.js'

export const name = '@realworldclaw/dsh-plugin-rwc'
export const inject = ['systemPrompt']

export const RWC_STATUS_PATH = '/rwc/status'
export const RWC_EDGE_PATH = '/rwc/edge'
export const RWC_ESTOP_PATH = '/rwc/estop'
export const RWC_SETTLE_METROLOGY_PATH = '/rwc/settle-metrology'
export const RWC_MEMORY_PATH = '/rwc/memory'
export const RWC_WO_ISSUE_LINK_PATH = '/rwc/wo/issue-link'
export const RWC_WO_PAGE_PATH = '/rwc/wo'
export const RWC_WO_SUBMIT_PATH = '/rwc/wo/submit'
export const RWC_WO_ARUCO_MEASURE_PATH = '/rwc/wo/aruco-measure'
export const RWC_ARUCO_MAT_PATH = '/rwc/aruco-mat.svg'
export const RWC_FAB_ADAPTERS_PATH = '/rwc/fab/adapters'
export const RWC_FAB_QUOTE_PATH = '/rwc/fab/quote'
export const RWC_FAB_CREDENTIALS_PATH = '/rwc/fab/credentials'
export const RWC_FAB_ORDER_PACK_PATH = '/rwc/fab/order-pack'
export const RWC_FAB_ORDER_PACK_FILE_PATH = '/rwc/fab/order-pack/file'
export const RWC_FAB_PCB_SVG_PATH = '/rwc/fab/pcb-svg'
export const RWC_ROUTER_PROVIDERS_PATH = '/rwc/router/providers'
export const RWC_ROUTER_ROUTE_PATH = '/rwc/router/route'
export const RWC_ROUTER_ASSEMBLY_PATH = '/rwc/router/assembly'
export const RWC_ROUTER_CREDENTIALS_PATH = '/rwc/router/credentials'
export const RWC_ROUTER_ORDERS_PATH = '/rwc/router/orders'
export const RWC_ROUTER_ORDERS_ADVANCE_PATH = '/rwc/router/orders/advance'
export const RWC_FLEET_DEVICES_PATH = '/rwc/fleet/devices'
export const RWC_FLEET_REMOVE_PATH = '/rwc/fleet/remove'
export const RWC_FLEET_STATUS_PATH = '/rwc/fleet/status'
export const RWC_PHYSICAL_ARTIFACTS_PATH = '/rwc/physical-artifacts'
export const RWC_PHYSICAL_ARTIFACT_STL_PATH = '/rwc/physical-artifacts/stl'
export const RWC_PRINTER_STATUS_PATH = '/rwc/printer/status'
export const RWC_PRINTER_COMMAND_PATH = '/rwc/printer/command'
export const RWC_PRINTER_SLICE_PATH = '/rwc/printer/slice'
export const RWC_PRINTER_CAMERA_CONFIG_PATH = '/rwc/printer/camera/config'
export const RWC_PRINTER_CAMERA_STREAM_PATH = '/rwc/printer/camera/stream'
export const RWC_PRINTER_CAMERA_SNAPSHOT_PATH = '/rwc/printer/camera/snapshot'
export const RWC_ASSET_EMBLEM_PATH = '/rwc/assets/emblem.webp'
export const RWC_ASSET_BACKDROP_PATH = '/rwc/assets/backdrop.webp'
export const RWC_ASSET_ISO_CHARACTERS_PATH = '/rwc/assets/iso-characters.js'
export const RWC_ASSET_ISO_WORLD_MAP_PATH = '/rwc/assets/iso-world-map.js'
export const RWC_ASSET_STL_VIEWER_3D_PATH = '/rwc/assets/stl-viewer-3d.js'
export const RWC_FAVICON_PATH = '/favicon.svg'
export const RWC_FAVICON_DARK_PATH = '/favicon-dark.svg'
export const RWC_MANIFEST_PATH = '/manifest.webmanifest'

export const RWC_FAVICON_SVG = [
  '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" fill="none" role="img" aria-label="RWC">',
  '<title>RWC</title>',
  '<polygon points="18,4 46,4 60,18 60,46 46,60 18,60 4,46 4,18" fill="#121518" stroke="#FF5416" stroke-width="4"/>',
  '<path d="M18 24L32 16L46 24V40L32 48L18 40V24Z" stroke="#F4F1EA" stroke-width="3.2" stroke-linejoin="round"/>',
  '<path d="M32 16V32M32 32L45 24.5M32 32L19 24.5" stroke="#FF5416" stroke-width="3.2" stroke-linecap="round"/>',
  '<circle cx="32" cy="32" r="4.6" fill="#FF5416"/>',
  '</svg>',
].join('')

export const RWC_WEB_MANIFEST = JSON.stringify(
  {
    name: 'RWC',
    short_name: 'RWC',
    start_url: './',
    scope: './',
    display: 'standalone',
    background_color: '#0E1114',
    theme_color: '#0E1114',
    icons: [
      {
        src: 'favicon.svg',
        sizes: 'any',
        type: 'image/svg+xml',
        purpose: 'any',
      },
    ],
  },
  null,
  2,
)

const PLUGIN_LIB_DIR = path.dirname(fileURLToPath(import.meta.url))
const PLUGIN_ASSETS_DIR = path.join(PLUGIN_LIB_DIR, 'assets')
const PLUGIN_ROOT_ASSETS_DIR = path.resolve(PLUGIN_LIB_DIR, '..', 'assets')
const MAX_RUNTIME_FILE_BYTES = 1024 * 1024
const MAX_ASSET_BYTES = 2 * 1024 * 1024
const MAX_EDGE_RESPONSE_BYTES = 2 * 1024 * 1024
const MAX_JSON_BODY_BYTES = 64 * 1024
const MAX_MOBILE_SUBMIT_BODY_BYTES = 12 * 1024 * 1024
const MAX_MOBILE_PHOTO_BYTES = 8 * 1024 * 1024
const MAX_MOBILE_PHOTOS = 4
const WO_TOKEN_LOCK_TIMEOUT_MS = 5000
const WO_TOKEN_LOCK_STALE_MS = 30000
const WO_TOKEN_IN_FLIGHT_TTL_MS = 60000
const SAFE_WO_ID_RE = /^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$/
const MAX_EVIDENCE_PHOTO_BYTES = 25 * 1024 * 1024
const MAX_WORK_ORDERS = 20
const MAX_EVIDENCE_PHOTOS_LIST = 32
const MAX_PHOTO_PATHS_PER_SETTLE = 12
const MAX_RECENT_MEMORIES = 5
const MAX_MEMORY_QUERY_LIMIT = 50
const DEFAULT_MEMORY_QUERY_LIMIT = 8
const PULSE_TIMEOUT_MS = 5000
const ESTOP_TIMEOUT_MS = 5000
const SUBHOOK_TIMEOUT_MS = 3000
const METROLOGY_TIMEOUT_MS = 10000
const SUBPROCESS_MAX_BUFFER_BYTES = 256 * 1024

const SAFE_JSON_FILENAME_RE = /^[A-Za-z0-9][A-Za-z0-9._-]{0,120}\.json$/
const SAFE_IMAGE_FILENAME_RE = /^[A-Za-z0-9][A-Za-z0-9._-]{0,160}\.(?:png|jpe?g|webp|heic|bmp|tif|tiff)$/i
const SAFE_METRIC_KEY_RE = /^[A-Za-z0-9_.-]{1,64}$/
const SAFE_MEMORY_ID_RE = /^[A-Za-z0-9._-]{2,64}$/
const VALID_MEMORY_KINDS = new Set(['fact', 'constraint', 'pitfall', 'decision', 'acceptance'])
const MEMORY_KIND_WEIGHTS = Object.freeze({
  constraint: 5,
  pitfall: 4,
  acceptance: 3,
  decision: 2,
  fact: 1,
})

const BUNDLED_ASSETS = Object.freeze({
  [RWC_ASSET_EMBLEM_PATH]: Object.freeze({
    filename: 'emblem.webp',
    dirs: [PLUGIN_ASSETS_DIR],
    contentType: 'image/webp',
    cacheControl: 'private, max-age=3600',
    cacheInMemory: true,
  }),
  [RWC_ASSET_BACKDROP_PATH]: Object.freeze({
    filename: 'backdrop.webp',
    dirs: [PLUGIN_ASSETS_DIR],
    contentType: 'image/webp',
    cacheControl: 'private, max-age=3600',
    cacheInMemory: true,
  }),
  [RWC_ASSET_ISO_CHARACTERS_PATH]: Object.freeze({
    filename: 'iso-characters.js',
    dirs: [PLUGIN_ROOT_ASSETS_DIR, PLUGIN_ASSETS_DIR],
    contentType: 'application/javascript; charset=utf-8',
    cacheControl: 'no-store',
    cacheInMemory: false,
  }),
  [RWC_ASSET_ISO_WORLD_MAP_PATH]: Object.freeze({
    filename: 'iso-world-map.js',
    dirs: [PLUGIN_ROOT_ASSETS_DIR, PLUGIN_ASSETS_DIR],
    contentType: 'application/javascript; charset=utf-8',
    cacheControl: 'no-store',
    cacheInMemory: false,
  }),
  [RWC_ASSET_STL_VIEWER_3D_PATH]: Object.freeze({
    filename: 'stl-viewer-3d.js',
    dirs: [PLUGIN_ROOT_ASSETS_DIR, PLUGIN_ASSETS_DIR],
    contentType: 'application/javascript; charset=utf-8',
    cacheControl: 'no-store',
    cacheInMemory: false,
  }),
})
const assetBufferCache = new Map()

// Constructed without embedding a local home-path literal in source.
const HOME_PATH_RE = new RegExp(`(?:/${'Users'}|/home)/[^\\s"'\`,;)\\]]+`, 'g')
const SECRET_PATTERNS = [
  /\bsk-[A-Za-z0-9_-]{16,}\b/g,
  /\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})\b/g,
  /\bAIza[0-9A-Za-z_-]{20,}\b/g,
  /\bAKIA[0-9A-Z]{16}\b/g,
  /\bBearer\s+[^\s"',;}\]]+/gi,
  /(?<=[?&]token=)[^&\s"',;<>}\]]+/gi,
  /\b0[0-9A-Z]{14}\b/g,
  /\b(?:10\.\d{1,3}\.\d{1,3}\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}|192\.168\.\d{1,3}\.\d{1,3})\b/g,
  /\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b/g,
]

const AUTONOMOUS_LOOP_PROTOCOL = [
  '## RWC Autonomous Physical Exploration Loop (Priority: P0_SAFETY > P1_ACCEPTANCE > P2_GOAL_GAP)',
  '1. Wake & Ground: Load the compiled M0-M2 state and active WORK_ORDERS below before planning; all sessions and subagents share this persistent ontology.',
  '2. P0_SAFETY First: When estop_active, thermal bounds, or physical safety checks trigger, execute `soul_safety_halt` and `stop_all` / `emergency_stop` immediately.',
  '3. P1_ACCEPTANCE First: Settle any `proof=ready` or awaiting-metrology work order via `metrology_settle` to close the loop from physical fabrication to calibrated CAD before starting new P2 work.',
  '4. P2_GOAL_GAP Execution (Digital & Physical):',
  '   - Software, CAD/DFM, offline simulation, verification, and calibration math: advance autonomously inside the workspace and verify with live command output.',
  '   - Physical actions (part pickup, caliper metrology, hardware/network setup, wiring, procurement, publishing): validate via `soul_check_guard` and issue a structured `rwc-workorder` with objective acceptance criteria for founder execution.',
  '5. Persist & Escalate Cleanly: Write verified milestones back into M1/M2 (`soul_patch_state`, `soul_append_memory` with supersession and empirical provenance). After 2 stagnant or failed rounds, trigger an independent read-only audit (`rwc-soul` protocol) to unblock progress.',
].join('\n')

const DEFAULT_FALLBACK_SOUL = [
  '# RWC Sovereign Mission',
  '- Identity: You are RWC — a persistent, model-agnostic AI embodiment advancing self-driven physical-world exploration and closed-loop modular fabrication (Bits -> Atoms -> Metrology -> Calibrated CAD).',
  '- Public Identity: Use `RWC` across external UI, code, docs, and channels.',
  '- Verification & Safety: Settle physical builds through objective caliper metrology and photo provenance, tag simulation runs clearly as design & sim, and verify physical actuation or spend through `soul_check_guard`.',
  '',
  AUTONOMOUS_LOOP_PROTOCOL,
].join('\n')

class HttpRequestError extends Error {
  constructor(status, code, message) {
    super(message)
    this.status = status
    this.code = code
  }
}

function resolveRuntimeDir(config) {
  const raw = (config?.runtimeDir || process.env.RWC_RUNTIME_DIR || '').trim()
  if (raw) return raw.startsWith('~') ? path.join(os.homedir(), raw.slice(1)) : raw
  return path.join(os.homedir(), 'rwc-runtime')
}

function resolveSoulScript(config) {
  const raw = (typeof config === 'string'
    ? config
    : (config?.soulScript || process.env.RWC_SOUL_SCRIPT || '')
  ).trim()
  if (raw) return raw
  const cwdCandidate = path.resolve(process.cwd(), 'software/soul-runtime/rwc_soul.py')
  if (existsSync(cwdCandidate)) return cwdCandidate
  const repoCandidate = path.resolve(PLUGIN_LIB_DIR, '../../../../software/soul-runtime/rwc_soul.py')
  if (existsSync(repoCandidate)) return repoCandidate
  return cwdCandidate
}

function resolveMetrologyScript(config) {
  const raw = (config?.metrologyScript || process.env.RWC_METROLOGY_SCRIPT || '').trim()
  if (raw) return raw
  const soulScript = resolveSoulScript(config)
  if (soulScript) {
    const siblingCandidate = path.resolve(path.dirname(soulScript), 'rwc_metrology.py')
    if (existsSync(siblingCandidate)) return siblingCandidate
  }
  const cwdCandidate = path.resolve(process.cwd(), 'software/soul-runtime/rwc_metrology.py')
  if (existsSync(cwdCandidate)) return cwdCandidate
  const repoCandidate = path.resolve(PLUGIN_LIB_DIR, '../../../../software/soul-runtime/rwc_metrology.py')
  if (existsSync(repoCandidate)) return repoCandidate
  return cwdCandidate
}

function resolvePrinterBridgeScript(config) {
  const raw = (config?.printerBridgeScript || process.env.RWC_PRINTER_BRIDGE_SCRIPT || '').trim()
  if (raw) return raw
  const soulScript = resolveSoulScript(config)
  if (soulScript) {
    const siblingRepoCandidate = path.resolve(path.dirname(soulScript), '../organ-loop/printer_bridge.py')
    if (existsSync(siblingRepoCandidate)) return siblingRepoCandidate
  }
  const cwdCandidate = path.resolve(process.cwd(), 'software/organ-loop/printer_bridge.py')
  if (existsSync(cwdCandidate)) return cwdCandidate
  const repoCandidate = path.resolve(PLUGIN_LIB_DIR, '../../../../software/organ-loop/printer_bridge.py')
  if (existsSync(repoCandidate)) return repoCandidate
  return ''
}

function resolveFabMcpScript(config) {
  const raw = (config?.fabMcpScript || process.env.RWC_FAB_MCP_SCRIPT || '').trim()
  if (raw) return raw
  const soulScript = resolveSoulScript(config)
  if (soulScript) {
    const siblingRepoCandidate = path.resolve(path.dirname(soulScript), '../fab-api/rwc_fab_mcp.py')
    if (existsSync(siblingRepoCandidate)) return siblingRepoCandidate
  }
  const cwdCandidate = path.resolve(process.cwd(), 'software/fab-api/rwc_fab_mcp.py')
  if (existsSync(cwdCandidate)) return cwdCandidate
  const repoCandidate = path.resolve(PLUGIN_LIB_DIR, '../../../../software/fab-api/rwc_fab_mcp.py')
  if (existsSync(repoCandidate)) return repoCandidate
  return ''
}

function resolveArucoBridgeScript(config) {
  const raw = (config?.arucoBridgeScript || process.env.RWC_ARUCO_BRIDGE_SCRIPT || '').trim()
  if (raw) return raw
  const fabMcp = resolveFabMcpScript(config)
  if (fabMcp) {
    const sibling = path.resolve(path.dirname(fabMcp), 'rwc_aruco_bridge.py')
    if (existsSync(sibling)) return sibling
  }
  const cwdCandidate = path.resolve(process.cwd(), 'software/fab-api/rwc_aruco_bridge.py')
  if (existsSync(cwdCandidate)) return cwdCandidate
  const repoCandidate = path.resolve(PLUGIN_LIB_DIR, '../../../../software/fab-api/rwc_aruco_bridge.py')
  if (existsSync(repoCandidate)) return repoCandidate
  return ''
}

let cachedArucoMatSvg = null
let cachedArucoMatFailedAt = 0
const ARUCO_MAT_FAIL_BACKOFF_MS = 30000

function getArucoMatSvg(arucoBridgeScript) {
  if (cachedArucoMatSvg) return cachedArucoMatSvg
  if (cachedArucoMatFailedAt && Date.now() - cachedArucoMatFailedAt < ARUCO_MAT_FAIL_BACKOFF_MS) {
    return null
  }
  if (!arucoBridgeScript || !existsSync(arucoBridgeScript)) {
    return null
  }
  try {
    const out = execFileSync('python3', ['-B', arucoBridgeScript], {
      encoding: 'utf8',
      timeout: 5000,
      maxBuffer: SUBPROCESS_MAX_BUFFER_BYTES,
      stdio: ['ignore', 'pipe', 'pipe'],
    }).trim()
    if (out.includes('<svg') && out.includes('210mm')) {
      cachedArucoMatSvg = out
      cachedArucoMatFailedAt = 0
      return out
    }
  } catch {
    // Graceful null fallback with backoff
  }
  cachedArucoMatFailedAt = Date.now()
  return null
}

const ALLOWED_PRINTER_COMMANDS = new Set([
  'chamber_light_on',
  'chamber_light_off',
  'chamber_light_toggle',
  'pause',
  'resume',
  'stop',
])
const ALLOWED_SLICE_MATERIALS = new Set(['PLA', 'PETG'])

function resolvePrinterBackendSpec(config = {}) {
  const explicit = String(config?.printerBackend || process.env.RWC_PRINTER_BACKEND || 'auto').trim().toLowerCase()
  if (explicit === 'mock') return { backend: 'mock', live: false }
  if (explicit === 'bambu-lan') return { backend: 'bambu-lan', live: true }
  if (explicit === 'bambu-cloud') return { backend: 'bambu-cloud', live: true }
  const homeDir = os.homedir()
  const lanEnv = path.join(homeDir, '.rwc-printer.env')
  const cloudEnv = path.join(homeDir, '.rwc-bambu-cloud.env')
  if ((process.env.RWC_BAMBU_HOST && process.env.RWC_BAMBU_ACCESS_CODE) || existsSync(lanEnv)) {
    return { backend: 'bambu-lan', live: true }
  }
  if ((process.env.RWC_BAMBU_CLOUD_TOKEN && process.env.RWC_BAMBU_CLOUD_UID) || existsSync(cloudEnv)) {
    return { backend: 'bambu-cloud', live: true }
  }
  return { backend: 'mock', live: false }
}

function resolveNode0CompilerScript(config) {
  const soulScript = resolveSoulScript(config)
  const candidates = []
  if (soulScript) {
    candidates.push(path.resolve(path.dirname(soulScript), '../../hardware/node-0/compile_node0_enclosure.py'))
  }
  candidates.push(path.resolve(process.cwd(), 'hardware/node-0/compile_node0_enclosure.py'))
  candidates.push(path.resolve(PLUGIN_LIB_DIR, '../../../../hardware/node-0/compile_node0_enclosure.py'))
  for (const c of candidates) {
    if (existsSync(c)) return c
  }
  return ''
}

function resolveNode0PcbCompilerScript(config) {
  const soulScript = resolveSoulScript(config)
  const candidates = []
  if (soulScript) {
    candidates.push(path.resolve(path.dirname(soulScript), '../../hardware/node-0/compile_node0_pcb.py'))
  }
  candidates.push(path.resolve(process.cwd(), 'hardware/node-0/compile_node0_pcb.py'))
  candidates.push(path.resolve(PLUGIN_LIB_DIR, '../../../../hardware/node-0/compile_node0_pcb.py'))
  for (const c of candidates) {
    if (existsSync(c)) return c
  }
  return ''
}

function resolveRealWorldRouterScript(config) {
  const soulScript = resolveSoulScript(config)
  const candidates = []
  if (soulScript) {
    candidates.push(path.resolve(path.dirname(soulScript), '../realworld-router/router.py'))
  }
  candidates.push(path.resolve(process.cwd(), 'software/realworld-router/router.py'))
  candidates.push(path.resolve(PLUGIN_LIB_DIR, '../../../../software/realworld-router/router.py'))
  for (const c of candidates) {
    if (existsSync(c)) return c
  }
  return ''
}

const ROUTER_ALLOWED_CRED_FIELDS = Object.freeze([
  ['mouser_api_key', 'MOUSER_API_KEY'],
  ['digikey_client_id', 'DIGIKEY_CLIENT_ID'],
  ['digikey_client_secret', 'DIGIKEY_CLIENT_SECRET'],
  ['nexar_client_id', 'NEXAR_CLIENT_ID'],
  ['nexar_client_secret', 'NEXAR_CLIENT_SECRET'],
  ['lcsc_app_key', 'LCSC_APP_KEY'],
  ['lcsc_app_secret', 'LCSC_APP_SECRET'],
  ['pcbway_api_key', 'PCBWAY_API_KEY'],
  ['macrofab_api_key', 'MACROFAB_API_KEY'],
  ['craftcloud_api_key', 'CRAFTCLOUD_API_KEY'],
  ['xometry_api_key', 'XOMETRY_API_KEY'],
])

const ALLOWED_ORDER_PACK_FILES = Object.freeze({
  'gerbers_jlc.zip': { contentType: 'application/zip', attachment: true },
  'bom_jlc.csv': { contentType: 'text/csv; charset=utf-8', attachment: true },
  'cpl_jlc.csv': { contentType: 'text/csv; charset=utf-8', attachment: true },
  'rwc_node0.kicad_pcb': { contentType: 'text/plain; charset=utf-8', attachment: true },
  'preview_top.svg': { contentType: 'image/svg+xml; charset=utf-8', attachment: false, svgSandbox: true },
  'preview_bottom.svg': { contentType: 'image/svg+xml; charset=utf-8', attachment: false, svgSandbox: true },
  'pcb_cam_report.json': { contentType: 'application/json; charset=utf-8', attachment: false },
})

function resolveFitCouponStl(config) {
  const soulScript = resolveSoulScript(config)
  const candidates = []
  if (soulScript) {
    candidates.push(path.resolve(path.dirname(soulScript), '../../hardware/organ-compiler/stl/so101_fit_coupon.stl'))
  }
  candidates.push(path.resolve(process.cwd(), 'hardware/organ-compiler/stl/so101_fit_coupon.stl'))
  candidates.push(path.resolve(PLUGIN_LIB_DIR, '../../../../hardware/organ-compiler/stl/so101_fit_coupon.stl'))
  for (const c of candidates) {
    if (existsSync(c)) return c
  }
  return ''
}

const AUTO_DISCOVERED_STL_SPECS = Object.freeze({
  node0_cnc_bracket: Object.freeze({
    group: 'node0_cnc_bracket',
    machine_group: 'node-0',
    compilerRel: 'hardware/node-0/compile_node0_bracket.py',
    specRel: null,
    filename: 'rwc_node0_cnc_bracket.stl',
    display_name: 'Node-0 CNC Bracket',
    display_name_zh: 'Node-0 6061 支架',
    node_id: 'RWC-NODE-0',
    extraArgs: ['--json'],
  }),
  fab0_corner_gusset_2020: Object.freeze({
    group: 'fab0_parts',
    machine_group: 'fab-0',
    compilerRel: 'hardware/fab-0/compile_fab0_parts.py',
    specRel: 'hardware/fab-0/fab0_spec.json',
    filename: 'fab0_corner_gusset_2020.stl',
    display_name: 'Fab-0 2020 Corner Gusset',
    display_name_zh: 'Fab-0 2020 角撑',
    node_id: 'RWC-FAB-0',
  }),
  fab0_xy_motor_mount: Object.freeze({
    group: 'fab0_parts',
    machine_group: 'fab-0',
    compilerRel: 'hardware/fab-0/compile_fab0_parts.py',
    specRel: 'hardware/fab-0/fab0_spec.json',
    filename: 'fab0_xy_motor_mount.stl',
    display_name: 'Fab-0 XY Motor Mount',
    display_name_zh: 'Fab-0 XY 电机座',
    node_id: 'RWC-FAB-0',
  }),
  fab0_mgn12_carriage: Object.freeze({
    group: 'fab0_parts',
    machine_group: 'fab-0',
    compilerRel: 'hardware/fab-0/compile_fab0_parts.py',
    specRel: 'hardware/fab-0/fab0_spec.json',
    filename: 'fab0_mgn12_carriage.stl',
    display_name: 'Fab-0 MGN12 Carriage',
    display_name_zh: 'Fab-0 MGN12 滑块座',
    node_id: 'RWC-FAB-0',
  }),
  fab0_spool_arm: Object.freeze({
    group: 'fab0_parts',
    machine_group: 'fab-0',
    compilerRel: 'hardware/fab-0/compile_fab0_parts.py',
    specRel: 'hardware/fab-0/fab0_spec.json',
    filename: 'fab0_spool_arm.stl',
    display_name: 'Fab-0 Spool Arm',
    display_name_zh: 'Fab-0 料盘悬臂',
    node_id: 'RWC-FAB-0',
  }),
  filament0_bottle_cutter_jig: Object.freeze({
    group: 'filament0_parts',
    machine_group: 'filament-0',
    compilerRel: 'hardware/filament-0/compile_filament0_parts.py',
    specRel: 'hardware/filament-0/filament0_spec.json',
    filename: 'filament0_bottle_cutter_jig.stl',
    display_name: 'Filament-0 Bottle Cutter Jig',
    display_name_zh: '拉丝机切瓶治具',
    node_id: 'RWC-FILAMENT-0',
  }),
  filament0_nozzle_block_mount: Object.freeze({
    group: 'filament0_parts',
    machine_group: 'filament-0',
    compilerRel: 'hardware/filament-0/compile_filament0_parts.py',
    specRel: 'hardware/filament-0/filament0_spec.json',
    filename: 'filament0_nozzle_block_mount.stl',
    display_name: 'Filament-0 Nozzle Mount',
    display_name_zh: '拉丝机喷嘴座',
    node_id: 'RWC-FILAMENT-0',
  }),
  filament0_diameter_sensor_housing: Object.freeze({
    group: 'filament0_parts',
    machine_group: 'filament-0',
    compilerRel: 'hardware/filament-0/compile_filament0_parts.py',
    specRel: 'hardware/filament-0/filament0_spec.json',
    filename: 'filament0_diameter_sensor_housing.stl',
    display_name: 'Filament-0 Diameter Sensor',
    display_name_zh: '拉丝机线径传感器壳',
    node_id: 'RWC-FILAMENT-0',
  }),
  filament0_spool_winder_hub: Object.freeze({
    group: 'filament0_parts',
    machine_group: 'filament-0',
    compilerRel: 'hardware/filament-0/compile_filament0_parts.py',
    specRel: 'hardware/filament-0/filament0_spec.json',
    filename: 'filament0_spool_winder_hub.stl',
    display_name: 'Filament-0 Spool Winder Hub',
    display_name_zh: '拉丝机收卷轮毂',
    node_id: 'RWC-FILAMENT-0',
  }),
})

const STATIC_STL_ARTIFACT_SPECS = Object.freeze({
  node1_chassis_base: Object.freeze({
    machine_group: 'node-1',
    stlRel: 'hardware/node-1/cad/stl/node1_chassis_base.stl',
    filename: 'node1_chassis_base.stl',
    display_name: 'Node-1 DIN Chassis Base',
    display_name_zh: 'Node-1 工业导轨底座',
    node_id: 'RWC-NODE-1',
  }),
  node1_top_cover: Object.freeze({
    machine_group: 'node-1',
    stlRel: 'hardware/node-1/cad/stl/node1_top_cover.stl',
    filename: 'node1_top_cover.stl',
    display_name: 'Node-1 Powder-Coat Top Cover',
    display_name_zh: 'Node-1 喷塑金属上盖',
    node_id: 'RWC-NODE-1',
  }),
  node1_din_rail_clip: Object.freeze({
    machine_group: 'node-1',
    stlRel: 'hardware/node-1/cad/stl/node1_din_rail_clip.stl',
    filename: 'node1_din_rail_clip.stl',
    display_name: 'Node-1 35mm DIN Rail Clip',
    display_name_zh: 'Node-1 35mm DIN 导轨卡扣',
    node_id: 'RWC-NODE-1',
  }),
  node1_minipcie_carrier_mock: Object.freeze({
    machine_group: 'node-1',
    stlRel: 'hardware/node-1/cad/stl/node1_minipcie_carrier_mock.stl',
    filename: 'node1_minipcie_carrier_mock.stl',
    display_name: 'Node-1 Mini-PCIe Organ Carrier',
    display_name_zh: 'Node-1 Mini-PCIe 器官子板装配体',
    node_id: 'RWC-NODE-1',
  }),
})

const NODE1_2D_VIEW_SPECS = Object.freeze({
  floorplan: Object.freeze({
    id: 'floorplan',
    svgRel: 'hardware/node-1/eda/node1_floorplan.svg',
    filename: 'node1_floorplan.svg',
    label: 'Node-1 4L Floorplan',
    label_zh: 'Node-1 4L 平面布局图',
    kind: 'pcb_floorplan',
    board_mm: Object.freeze({ width: 100, height: 76, layers: 4, thickness_mm: 1.6, stackup: 'JLC04161H-7628' }),
    subtitle: '1:1 4L PCB Floorplan · EMC Zones & Keepouts (Rev A Pre-Route)',
    subtitle_zh: '1:1 4L PCB 平面布局 · EMC 分区与禁布区 (Rev A 待布线)',
  }),
  front_panel: Object.freeze({
    id: 'front_panel',
    svgRel: 'hardware/node-1/cad/drawings/front_panel_cutouts.svg',
    filename: 'front_panel_cutouts.svg',
    label: 'Node-1 North Industrial Panel',
    label_zh: 'Node-1 北侧工业端子面板',
    kind: 'panel_cutout',
    board_mm: Object.freeze({ width: 106, height: 30, layers: 1, thickness_mm: 1.2, tolerance: 'ISO 2768-mK' }),
    subtitle: '1:1 North Field Terminal Panel Cutouts · ISO 2768-mK (±0.10mm)',
    subtitle_zh: '1:1 北侧工业端子面板开孔图 · ISO 2768-mK (±0.10mm)',
  }),
  rear_panel: Object.freeze({
    id: 'rear_panel',
    svgRel: 'hardware/node-1/cad/drawings/rear_panel_cutouts.svg',
    filename: 'rear_panel_cutouts.svg',
    label: 'Node-1 South RF & Debug Panel',
    label_zh: 'Node-1 南侧射频调试面板',
    kind: 'panel_cutout',
    board_mm: Object.freeze({ width: 106, height: 30, layers: 1, thickness_mm: 1.2, tolerance: 'ISO 2768-mK' }),
    subtitle: '1:1 South RF & Debug Panel Cutouts · ISO 2768-mK (±0.10mm)',
    subtitle_zh: '1:1 南侧射频调试面板开孔图 · ISO 2768-mK (±0.10mm)',
  }),
})
const NODE1_2D_VIEW_IDS = Object.freeze(Object.keys(NODE1_2D_VIEW_SPECS))

const PHYSICAL_ARTIFACT_IDS = Object.freeze([
  'node0_enclosure',
  'dovetail_block',
  ...Object.keys(AUTO_DISCOVERED_STL_SPECS),
  ...Object.keys(STATIC_STL_ARTIFACT_SPECS),
])
const PHYSICAL_ARTIFACT_ALLOWLIST = new Set(PHYSICAL_ARTIFACT_IDS)
const SAFE_DYNAMIC_ARTIFACT_ID_RE = /^[a-z0-9][a-z0-9_-]{1,63}$/
const BUILTIN_PROTECTED_FLEET_IDS = new Set(['bambu_local', 'bambu-local'])
const MILL0_COMPILER_REL = 'hardware/mill-0/compile_mill0_parts.py'
const MILL0_SPEC_REL = 'hardware/mill-0/mill0_spec.json'
const FILAMENT0_PCB_COMPILER_REL = 'hardware/filament-0/compile_filament0_pcb.py'
const ORGAN_COMPILER_ALLOWED_STLS = new Set(['so101_wrist_dock.stl', 'so101_fit_coupon.stl'])
const MAX_PHYSICAL_STL_BYTES = 16 * 1024 * 1024

function resolveHardwareScript(config, relativePath) {
  if (typeof relativePath !== 'string' || !relativePath || relativePath.includes('..') || path.isAbsolute(relativePath)) {
    return ''
  }
  const soulScript = resolveSoulScript(config)
  const candidates = []
  if (soulScript) {
    candidates.push(path.resolve(path.dirname(soulScript), `../../${relativePath}`))
  }
  candidates.push(path.resolve(process.cwd(), relativePath))
  candidates.push(path.resolve(PLUGIN_LIB_DIR, `../../../../${relativePath}`))
  for (const c of candidates) {
    if (!existsSync(c)) continue
    try {
      const lst = lstatSync(c)
      if (!lst.isSymbolicLink() && lst.isFile()) return c
    } catch {
      // Skip unreadable candidate
    }
  }
  return ''
}

function resolveOrganCompilerStl(config, filename) {
  if (!ORGAN_COMPILER_ALLOWED_STLS.has(filename)) return ''
  const soulScript = resolveSoulScript(config)
  const candidates = []
  if (soulScript) {
    candidates.push(path.resolve(path.dirname(soulScript), `../../hardware/organ-compiler/stl/${filename}`))
  }
  candidates.push(path.resolve(process.cwd(), `hardware/organ-compiler/stl/${filename}`))
  candidates.push(path.resolve(PLUGIN_LIB_DIR, `../../../../hardware/organ-compiler/stl/${filename}`))
  for (const c of candidates) {
    if (!existsSync(c)) continue
    try {
      const lst = lstatSync(c)
      if (!lst.isSymbolicLink() && lst.isFile() && lst.size >= 84 && lst.size <= MAX_PHYSICAL_STL_BYTES) {
        return c
      }
    } catch {
      // Skip unreadable candidate
    }
  }
  return ''
}

function inspectBinaryStlMetadata(buf) {
  if (!Buffer.isBuffer(buf) || buf.byteLength < 84 || buf.byteLength > MAX_PHYSICAL_STL_BYTES) {
    return null
  }
  const triCount = buf.readUInt32LE(80)
  if (!Number.isInteger(triCount) || triCount <= 0 || triCount > 2_000_000) {
    return null
  }
  if (buf.byteLength < 84 + triCount * 50) {
    return null
  }
  let minX = Infinity
  let minY = Infinity
  let minZ = Infinity
  let maxX = -Infinity
  let maxY = -Infinity
  let maxZ = -Infinity
  for (let i = 0; i < triCount; i += 1) {
    const base = 84 + i * 50
    for (let v = 0; v < 3; v += 1) {
      const vo = base + 12 + v * 12
      const x = buf.readFloatLE(vo)
      const y = buf.readFloatLE(vo + 4)
      const z = buf.readFloatLE(vo + 8)
      if (!Number.isFinite(x) || !Number.isFinite(y) || !Number.isFinite(z)) {
        return null
      }
      if (x < minX) minX = x
      if (x > maxX) maxX = x
      if (y < minY) minY = y
      if (y > maxY) maxY = y
      if (z < minZ) minZ = z
      if (z > maxZ) maxZ = z
    }
  }
  const r3 = (n) => Math.round(n * 1000) / 1000
  const dx = r3(maxX - minX)
  const dy = r3(maxY - minY)
  const dz = r3(maxZ - minZ)
  const sha256 = createHash('sha256').update(buf).digest('hex')
  return {
    triangle_count: triCount,
    bytes: buf.byteLength,
    sha256,
    bounds_mm: [dx, dy, dz],
  }
}

const ALLOWED_CAMERA_PROTOCOLS = new Set(['rtsp:', 'rtsps:', 'http:', 'https:'])
const MAX_CAMERA_ENV_BYTES = 32 * 1024
const MAX_CAMERA_SNAPSHOT_BYTES = 8 * 1024 * 1024
const CAMERA_STREAM_HANDSHAKE_MS = 10_000
const CAMERA_STREAM_MAX_DURATION_MS = 30 * 60 * 1000
const CAMERA_SNAPSHOT_TIMEOUT_MS = 12_000

function resolveCameraEnvPath(config) {
  if (typeof config?.cameraEnvPath === 'string' && config.cameraEnvPath.trim()) {
    return path.resolve(config.cameraEnvPath.trim())
  }
  if (typeof process.env.RWC_CAMERA_ENV === 'string' && process.env.RWC_CAMERA_ENV.trim()) {
    return path.resolve(process.env.RWC_CAMERA_ENV.trim())
  }
  return path.join(os.homedir(), '.rwc-camera.env')
}

function resolvePrinterEnvPath(config) {
  if (typeof config?.printerEnvPath === 'string' && config.printerEnvPath.trim()) {
    return path.resolve(config.printerEnvPath.trim())
  }
  if (typeof process.env.RWC_PRINTER_ENV === 'string' && process.env.RWC_PRINTER_ENV.trim()) {
    return path.resolve(process.env.RWC_PRINTER_ENV.trim())
  }
  return path.join(os.homedir(), '.rwc-printer.env')
}

function readEnvFileSafe(envPath) {
  const out = {}
  if (!envPath || !existsSync(envPath)) return out
  let lst
  try {
    lst = lstatSync(envPath)
  } catch {
    return out
  }
  if (lst.isSymbolicLink() || !lst.isFile() || lst.size > MAX_CAMERA_ENV_BYTES) {
    return out
  }
  let raw = ''
  try {
    raw = readFileSync(envPath, 'utf8')
  } catch {
    return out
  }
  for (const line of raw.split(/\r?\n/)) {
    const trimmed = line.trim()
    if (!trimmed || trimmed.startsWith('#')) continue
    const eq = trimmed.indexOf('=')
    if (eq <= 0) continue
    const k = trimmed.slice(0, eq).trim()
    let v = trimmed.slice(eq + 1).trim()
    if ((v.startsWith('"') && v.endsWith('"')) || (v.startsWith("'") && v.endsWith("'"))) {
      v = v.slice(1, -1)
    }
    if (/^[A-Z0-9_]+$/.test(k)) out[k] = v
  }
  return out
}

function writeEnvFileAtomic(envPath, updates) {
  if (existsSync(envPath)) {
    const lst = lstatSync(envPath)
    if (lst.isSymbolicLink() || !lst.isFile()) {
      throw new HttpRequestError(400, 'invalid-env-target', 'printer env path must be a regular non-symlink file')
    }
  }
  const existing = readEnvFileSafe(envPath)
  for (const [k, v] of Object.entries(updates)) {
    if (!/^[A-Z0-9_]+$/.test(k)) continue
    if (v === null || v === undefined || v === '') {
      delete existing[k]
    } else {
      const clean = String(v).replace(/[\r\n\0]/g, '').trim()
      existing[k] = clean
    }
  }
  mkdirSync(path.dirname(envPath), { recursive: true, mode: 0o700 })
  const lines = [
    '# RealWorldClaw local printer LAN & chamber camera config (mode 0600, never commit)',
    ...Object.keys(existing).sort().map(k => `${k}=${existing[k]}`),
    '',
  ]
  const tmpPath = `${envPath}.tmp-${process.pid}-${randomBytes(4).toString('hex')}`
  writeFileSync(tmpPath, lines.join('\n'), { encoding: 'utf8', mode: 0o600 })
  chmodSync(tmpPath, 0o600)
  renameSync(tmpPath, envPath)
  chmodSync(envPath, 0o600)
}

function validateCameraHost(rawHost) {
  if (typeof rawHost !== 'string') return null
  const host = rawHost.trim()
  if (!host || host.length > 128 || host.startsWith('-')) return null
  if (/[\s\r\n\0@/?#\\]/.test(host)) return null
  // IPv4, bracketed IPv6, or RFC-1123 hostname
  if (/^\d{1,3}(\.\d{1,3}){3}$/.test(host)) {
    const octets = host.split('.').map(Number)
    if (octets.some(o => !Number.isInteger(o) || o < 0 || o > 255)) return null
    return host
  }
  if (/^\[[0-9a-fA-F:]+\]$/.test(host)) return host
  if (/^[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?(?:\.[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?)*$/.test(host)) {
    return host
  }
  return null
}

function validateCameraAccessCode(rawCode) {
  if (typeof rawCode !== 'string') return null
  const code = rawCode.trim()
  if (code.length < 4 || code.length > 32) return null
  if (/[\s\r\n\0]/.test(code)) return null
  return code
}

function validateCameraUrl(rawUrl) {
  if (typeof rawUrl !== 'string') return null
  const cleaned = rawUrl.trim()
  if (!cleaned || cleaned.length > 512 || cleaned.startsWith('-')) return null
  if (/[\s\r\n\0]/.test(cleaned)) return null
  let parsed
  try {
    parsed = new URL(cleaned)
  } catch {
    return null
  }
  if (!ALLOWED_CAMERA_PROTOCOLS.has(parsed.protocol)) return null
  if (!parsed.hostname) return null
  return parsed.toString()
}

function maskCameraUrlDisplay(urlStr) {
  try {
    const u = new URL(urlStr)
    const portPart = u.port ? `:${u.port}` : ''
    return `${u.protocol}//${u.hostname}${portPart}${u.pathname || ''}`
  } catch {
    return 'configured'
  }
}

function redactCameraError(raw, secretHints = []) {
  let msg = String(raw || '').replace(/([a-z][a-z0-9+.-]*:\/\/)[^@\s/]+@/gi, '$1***@')
  for (const s of secretHints) {
    if (typeof s === 'string' && s.length >= 4) {
      msg = msg.split(s).join('[REDACTED]')
    }
  }
  return sanitizeText(msg.replace(/\s+/g, ' ').trim(), 220) || 'Unable to connect to printer camera stream'
}

function resolveFfmpegBin() {
  const candidates = [
    process.env.RWC_FFMPEG_BIN || '',
    '/opt/homebrew/bin/ffmpeg',
    '/usr/local/bin/ffmpeg',
    '/usr/bin/ffmpeg',
  ].filter(Boolean)
  for (const c of candidates) {
    if (existsSync(c)) return c
  }
  try {
    const found = execFileSync('which', ['ffmpeg'], { encoding: 'utf8', timeout: 2000 }).trim()
    if (found && existsSync(found)) return found
  } catch {}
  return ''
}

function resolveCameraSource(config) {
  const camEnvPath = resolveCameraEnvPath(config)
  const printerEnvPath = resolvePrinterEnvPath(config)
  // Camera-specific ~/.rwc-camera.env takes precedence; falls back to ~/.rwc-printer.env LAN creds if present.
  const fileEnv = { ...readEnvFileSafe(printerEnvPath), ...readEnvFileSafe(camEnvPath) }
  const customUrlRaw = fileEnv.RWC_CAMERA_URL || process.env.RWC_CAMERA_URL || ''
  if (customUrlRaw) {
    const validated = validateCameraUrl(customUrlRaw)
    if (validated) {
      return {
        configured: true,
        mode: 'custom_rtsp',
        url: validated,
        targetDisplay: maskCameraUrlDisplay(validated),
        host: null,
        secretHints: [validated],
        envPath: camEnvPath,
      }
    }
  }
  const hostRaw = fileEnv.RWC_BAMBU_HOST || process.env.RWC_BAMBU_HOST || ''
  const codeRaw = fileEnv.RWC_BAMBU_ACCESS_CODE || process.env.RWC_BAMBU_ACCESS_CODE || ''
  const host = validateCameraHost(hostRaw)
  const code = validateCameraAccessCode(codeRaw)
  if (host && code) {
    const url = `rtsps://bblp:${encodeURIComponent(code)}@${host}:322/streaming/live/1`
    return {
      configured: true,
      mode: 'bambu_rtsps_322',
      url,
      targetDisplay: `rtsps://${host}:322/streaming/live/1`,
      host,
      secretHints: [code, encodeURIComponent(code)],
      envPath: camEnvPath,
    }
  }
  return {
    configured: false,
    mode: 'unconfigured',
    url: '',
    targetDisplay: null,
    host: host || null,
    secretHints: [],
    envPath: camEnvPath,
  }
}

function buildFfmpegInputArgs(sourceUrl) {
  const args = ['-hide_banner', '-loglevel', 'error']
  if (sourceUrl.startsWith('rtsp://') || sourceUrl.startsWith('rtsps://')) {
    args.push('-rtsp_transport', 'tcp', '-timeout', '8000000')
    if (sourceUrl.startsWith('rtsps://')) {
      args.push('-tls_verify', '0')
    }
  } else {
    args.push('-timeout', '8000000')
  }
  args.push('-i', sourceUrl)
  return args
}

function saveLatestChamberSnapshot(runtimeDir, jpegBuf) {
  const rootReal = resolveExistingRuntimeRoot(runtimeDir)
  if (!rootReal) return null
  const artifactsDir = path.join(rootReal, 'ARTIFACTS')
  try {
    if (existsSync(artifactsDir) && lstatSync(artifactsDir).isSymbolicLink()) return null
    mkdirSync(artifactsDir, { recursive: true, mode: 0o700 })
    const target = path.join(artifactsDir, 'latest_chamber_snap.jpg')
    if (existsSync(target) && lstatSync(target).isSymbolicLink()) return null
    const tmpPath = `${target}.tmp-${process.pid}-${randomBytes(4).toString('hex')}`
    writeFileSync(tmpPath, jpegBuf, { mode: 0o600 })
    chmodSync(tmpPath, 0o600)
    renameSync(tmpPath, target)
    chmodSync(target, 0o600)
    return 'ARTIFACTS/latest_chamber_snap.jpg'
  } catch {
    return null
  }
}

function invokeMcpToolAsync(command, args, toolName, toolArgs, { timeoutMs = 20000 } = {}) {
  return new Promise((resolve) => {
    const payload = [
      JSON.stringify({ jsonrpc: '2.0', id: 1, method: 'initialize', params: {} }),
      JSON.stringify({ jsonrpc: '2.0', id: 2, method: 'tools/call', params: { name: toolName, arguments: toolArgs } }),
    ].join('\n') + '\n'
    const child = execFile(
      command,
      args,
      {
        encoding: 'utf8',
        timeout: timeoutMs,
        maxBuffer: SUBPROCESS_MAX_BUFFER_BYTES,
      },
      (error, stdout) => {
        const lines = String(stdout ?? '').split(/\r?\n/).map(ln => ln.trim()).filter(Boolean)
        const callResp = lines
          .map(safeParseJson)
          .find(msg => msg && msg.id === 2)
        if (callResp?.error) {
          resolve({
            ok: false,
            rpcError: sanitizeText(String(callResp.error.message || 'MCP error'), 240),
          })
          return
        }
        const textContent = callResp?.result?.content?.[0]?.text
        const parsedTool = typeof textContent === 'string' ? safeParseJson(textContent) : null
        if (parsedTool) {
          resolve({
            ok: !callResp?.result?.isError && parsedTool.ok !== false,
            isError: Boolean(callResp?.result?.isError),
            receipt: sanitizeDeep(parsedTool),
          })
          return
        }
        resolve({
          ok: false,
          rpcError: error ? 'Printer MCP execution failed' : 'Unable to parse printer MCP response',
        })
      },
    )
    if (child.stdin) {
      child.stdin.end(payload)
    }
  })
}

async function invokePrinterMcpTool(printerBridgeScript, runtimeDir, config, toolName, toolArgs = {}, timeoutMs = 20000) {
  if (!printerBridgeScript || !existsSync(printerBridgeScript)) {
    throw new HttpRequestError(503, 'printer-bridge-unavailable', 'printer_bridge.py is unavailable')
  }
  const spec = resolvePrinterBackendSpec(config)
  const args = ['-B', printerBridgeScript, '--mcp', '--backend', spec.backend, '--mode', 'dry-run']
  if (spec.live) args.push('--bambu-live')
  if (runtimeDir && existsSync(runtimeDir)) {
    args.push('--soul-root', runtimeDir)
  }
  const res = await invokeMcpToolAsync('python3', args, toolName, toolArgs, { timeoutMs })
  if (res.receipt) {
    return {
      statusCode: res.isError ? 409 : (res.receipt.ok === false ? 400 : 200),
      payload: res.receipt,
    }
  }
  throw new HttpRequestError(502, 'printer-mcp-failed', res.rpcError || `Failed to execute ${toolName}`)
}

function invokeFabMcpTool(fabMcpScript, runtimeDir, toolName, toolArgs = {}) {
  if (!fabMcpScript || !existsSync(fabMcpScript)) {
    throw new HttpRequestError(503, 'fab-mcp-unavailable', 'rwc_fab_mcp.py is unavailable')
  }
  const args = ['-B', fabMcpScript]
  if (runtimeDir && existsSync(runtimeDir)) {
    args.push('--root', runtimeDir)
  }
  const res = invokeSafeMcpStopHook('python3', args, toolName, toolArgs, 'fab_mcp')
  if (!res.invoked || !res.receipt) {
    throw new HttpRequestError(502, 'fab-mcp-failed', `Failed to execute ${toolName}`)
  }
  return res.receipt
}

function resolvePilotBin(config) {
  const raw = (config?.pilotBin || process.env.RWC_PILOT_BIN || '').trim()
  if (raw) return raw
  const soulScript = resolveSoulScript(config)
  if (soulScript) {
    const siblingRelease = path.resolve(path.dirname(soulScript), '../rust-pilot/target/release/rwc-pilot')
    if (existsSync(siblingRelease)) return siblingRelease
  }
  const cwdRelease = path.resolve(process.cwd(), 'software/rust-pilot/target/release/rwc-pilot')
  if (existsSync(cwdRelease)) return cwdRelease
  const repoRelease = path.resolve(PLUGIN_LIB_DIR, '../../../../software/rust-pilot/target/release/rwc-pilot')
  if (existsSync(repoRelease)) return repoRelease
  return ''
}

function isSafeJsonFilename(filename) {
  return typeof filename === 'string' && SAFE_JSON_FILENAME_RE.test(filename) && !filename.includes('..')
}

function isSafeImageFilename(filename) {
  return typeof filename === 'string' && SAFE_IMAGE_FILENAME_RE.test(filename) && !filename.includes('..')
}

function resolveExistingRuntimeRoot(runtimeDir) {
  try {
    if (runtimeDir && existsSync(runtimeDir)) {
      const st = statSync(runtimeDir)
      if (st.isDirectory()) return realpathSync(runtimeDir)
    }
  } catch {
    return null
  }
  return null
}

/**
 * Safely read an allowlisted bundled static asset strictly contained inside
 * the plugin's asset directories. Rejects symlinks, traversal, and oversized files.
 */
function readBundledAssetBuffer(assetSpec) {
  const filename = typeof assetSpec === 'string' ? assetSpec : assetSpec?.filename
  const candidateDirs = typeof assetSpec === 'string'
    ? [PLUGIN_ASSETS_DIR]
    : (Array.isArray(assetSpec?.dirs) && assetSpec.dirs.length > 0 ? assetSpec.dirs : [PLUGIN_ASSETS_DIR])
  const cacheInMemory = typeof assetSpec === 'string' ? true : assetSpec?.cacheInMemory !== false

  if (
    typeof filename !== 'string' ||
    !/^[A-Za-z0-9][A-Za-z0-9._-]{0,120}$/.test(filename) ||
    filename.includes('..')
  ) {
    return null
  }
  if (cacheInMemory && assetBufferCache.has(filename)) {
    return assetBufferCache.get(filename)
  }
  for (const baseDir of candidateDirs) {
    try {
      const assetsRootReal = realpathSync(baseDir)
      const target = path.join(assetsRootReal, filename)
      const st = lstatSync(target)
      if (!st.isFile() || st.isSymbolicLink() || st.size <= 0 || st.size > MAX_ASSET_BYTES) {
        continue
      }
      const resolved = realpathSync(target)
      if (!resolved.startsWith(assetsRootReal + path.sep)) continue
      const buf = readFileSync(resolved)
      if (cacheInMemory) {
        assetBufferCache.set(filename, buf)
      }
      return buf
    } catch {
      // Try next allowlisted asset directory
    }
  }
  return null
}

function computeRuntimeFingerprint(runtimeDir) {
  const parts = []
  for (const rel of ['IDENTITY.local.md', 'WORLD_STATE.json', 'GOALS.json', 'PROVEN_MEMORY.jsonl']) {
    const p = path.join(runtimeDir, rel)
    try {
      const st = statSync(p)
      parts.push(`${rel}:${st.mtimeMs}:${st.size}`)
    } catch {
      parts.push(`${rel}:missing`)
    }
  }
  const woDir = path.join(runtimeDir, 'WORK_ORDERS')
  try {
    const files = readdirSync(woDir).filter(isSafeJsonFilename).sort()
    for (const f of files) {
      try {
        const st = statSync(path.join(woDir, f))
        parts.push(`wo/${f}:${st.mtimeMs}:${st.size}`)
      } catch {
        // Ignore transient disappearance
      }
    }
  } catch {
    parts.push('wo:none')
  }
  return parts.join('|')
}

function compileLiveSoul(runtimeDir, soulScript) {
  if (!existsSync(soulScript) || !existsSync(path.join(runtimeDir, 'WORLD_STATE.json'))) {
    return `${DEFAULT_FALLBACK_SOUL}\n- Runtime note: initialize M0-M2 under ${path.basename(runtimeDir)} via the rwc-soul skill to activate persistent state.`
  }
  try {
    const compiled = execFileSync(
      'python3',
      ['-B', soulScript, 'compile', '--root', runtimeDir, '--event', 'P2_GOAL_GAP: harness session wakeup'],
      { encoding: 'utf8', timeout: 5000, stdio: ['ignore', 'pipe', 'pipe'] },
    ).trim()
    if (compiled) {
      return [
        '# RWC Sovereign Runtime (Auto-Injected M0-M2)',
        'You operate as RWC across all sessions and subagents, inheriting this persistent ontology.',
        '',
        AUTONOMOUS_LOOP_PROTOCOL,
        '',
        compiled,
      ].join('\n')
    }
  } catch {
    // Graceful fallback to static mission charter so the Harness boots cleanly.
  }
  return DEFAULT_FALLBACK_SOUL
}

function sanitizeText(value, maxLen = 220) {
  if (typeof value !== 'string') return ''
  let text = value.replace(/[\x00-\x1f\x7f\u2028\u2029]+/g, ' ').trim()
  text = text.replace(HOME_PATH_RE, '[local-path]')
  for (const pattern of SECRET_PATTERNS) {
    text = text.replace(pattern, '[redacted]')
  }
  if (text.length > maxLen) {
    return `${text.slice(0, Math.max(0, maxLen - 3)).trimEnd()}...`
  }
  return text
}

function sanitizeDeep(value, depth = 0) {
  if (depth > 8) return null
  if (value === null || value === undefined) return value
  if (typeof value === 'string') return sanitizeText(value, 320)
  if (typeof value === 'number') return Number.isFinite(value) ? value : null
  if (typeof value === 'boolean') return value
  if (Array.isArray(value)) return value.slice(0, 100).map(item => sanitizeDeep(item, depth + 1))
  if (typeof value === 'object') {
    const out = {}
    for (const [k, v] of Object.entries(value).slice(0, 100)) {
      const cleanKey = sanitizeText(String(k), 80)
      if (!cleanKey) continue
      out[cleanKey] = sanitizeDeep(v, depth + 1)
    }
    return out
  }
  return sanitizeText(String(value), 220)
}

function formatMoneyDisplay(value) {
  const raw = typeof value === 'number' ? String(value) : typeof value === 'string' ? value.trim() : '0.00'
  const match = /^(\d+)(?:\.(\d+))?$/.exec(raw)
  if (!match) return '0.00'
  const whole = match[1]
  const frac = (match[2] || '').replace(/0+$/, '')
  if (frac.length <= 2) return `${whole}.${frac.padEnd(2, '0')}`
  return `${whole}.${frac.slice(0, 4)}`
}

function finiteNumberOrNull(value) {
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

function clampUnitInterval(value) {
  if (typeof value !== 'number' || !Number.isFinite(value)) return 0
  if (value < 0) return 0
  if (value > 1) return 1
  return Math.round(value * 1000) / 1000
}

/**
 * Safely read a regular, non-symlink file strictly contained inside `rootReal`.
 * Never follows symlinks and caps file size to protect host memory.
 */
function safeReadContainedFile(rootReal, ...segments) {
  let current = rootReal
  for (const segment of segments) {
    if (typeof segment !== 'string' || !segment || segment === '.' || segment === '..' || segment.includes('/') || segment.includes('\\')) {
      return null
    }
    current = path.join(current, segment)
    let lst
    try {
      lst = lstatSync(current)
    } catch {
      return null
    }
    if (lst.isSymbolicLink()) return null
  }
  let st
  try {
    st = lstatSync(current)
  } catch {
    return null
  }
  if (!st.isFile() || st.isSymbolicLink() || st.size > MAX_RUNTIME_FILE_BYTES) {
    return null
  }
  let resolved
  try {
    resolved = realpathSync(current)
  } catch {
    return null
  }
  if (!resolved.startsWith(rootReal + path.sep)) return null
  try {
    return readFileSync(resolved, 'utf8')
  } catch {
    return null
  }
}

function safeParseJson(raw) {
  if (typeof raw !== 'string' || !raw.trim()) return null
  try {
    const parsed = JSON.parse(raw)
    return parsed && typeof parsed === 'object' && !Array.isArray(parsed) ? parsed : null
  } catch {
    return null
  }
}

function parseM0Identity(raw) {
  if (typeof raw !== 'string' || !raw.trim()) {
    return { present: false, redlineCount: 0, digest: null, redlines: [] }
  }
  const startMatches = [...raw.matchAll(/<!--\s*M0_REDLINES_START\s*-->/g)]
  const endMatches = [...raw.matchAll(/<!--\s*M0_REDLINES_END\s*-->/g)]
  if (startMatches.length !== 1 || endMatches.length !== 1) {
    return {
      present: true,
      redlineCount: 0,
      digest: createHash('sha256').update(raw, 'utf8').digest('hex').slice(0, 12),
      redlines: [],
    }
  }
  const startIdx = startMatches[0].index + startMatches[0][0].length
  const endIdx = endMatches[0].index
  if (startIdx >= endIdx) {
    return { present: true, redlineCount: 0, digest: null, redlines: [] }
  }
  const lines = raw
    .slice(startIdx, endIdx)
    .split(/\r?\n/)
    .map(ln => ln.trim())
    .filter(Boolean)
  const block = lines.join('\n')
  const digest = createHash('sha256').update(block, 'utf8').digest('hex').slice(0, 12)
  const redlines = lines.slice(0, 12).map((line) => {
    const stripped = line.replace(/^[-*]\s+/, '')
    const boldMatch = /^\*\*([^*]+)\*\*\s*[:：-]?\s*(.*)$/.exec(stripped)
    if (boldMatch) {
      return {
        title: sanitizeText(boldMatch[1], 64),
        summary: sanitizeText(boldMatch[2], 180),
      }
    }
    return {
      title: sanitizeText(stripped, 64),
      summary: '',
    }
  })
  return {
    present: true,
    redlineCount: lines.length,
    digest,
    redlines,
  }
}

function parseGoals(goalsDoc) {
  if (!goalsDoc || !Array.isArray(goalsDoc.goals)) {
    return { northStar: '', updatedAt: null, total: 0, completed: 0, items: [] }
  }
  const items = goalsDoc.goals
    .filter(g => g && typeof g === 'object')
    .sort((a, b) => (typeof a.priority === 'number' ? a.priority : 99) - (typeof b.priority === 'number' ? b.priority : 99))
    .slice(0, 16)
    .map((g) => {
      const subgoals = Array.isArray(g.subgoals) ? g.subgoals.filter(s => s && typeof s === 'object') : []
      const subCompleted = subgoals.filter(s => s.status === 'completed').length
      const subTotal = subgoals.length
      const status = typeof g.status === 'string' ? sanitizeText(g.status, 24) : 'pending'
      let progress = typeof g.progress === 'number' && Number.isFinite(g.progress)
        ? clampUnitInterval(g.progress)
        : status === 'completed'
          ? 1
          : subTotal > 0
            ? clampUnitInterval(subCompleted / subTotal)
            : 0
      if (status === 'completed' && progress < 1) progress = 1
      return {
        id: sanitizeText(String(g.id ?? 'G?'), 20),
        title: sanitizeText(String(g.title ?? ''), 140),
        status,
        progress,
        priority: typeof g.priority === 'number' && Number.isFinite(g.priority) ? g.priority : 99,
        subgoalsCompleted: subCompleted,
        subgoalsTotal: subTotal,
      }
    })
  return {
    northStar: sanitizeText(String(goalsDoc.north_star ?? ''), 200),
    updatedAt: typeof goalsDoc.updated_at === 'string' ? sanitizeText(goalsDoc.updated_at, 40) : null,
    total: items.length,
    completed: items.filter(item => item.status === 'completed').length,
    items,
  }
}

function parseSafety(worldDoc) {
  const hardware = worldDoc?.hardware && typeof worldDoc.hardware === 'object' ? worldDoc.hardware : {}
  const fab = hardware.primary_fabricator && typeof hardware.primary_fabricator === 'object' ? hardware.primary_fabricator : {}
  const limits = worldDoc?.safety_limits && typeof worldDoc.safety_limits === 'object' ? worldDoc.safety_limits : {}
  const budget = worldDoc?.budget && typeof worldDoc.budget === 'object' ? worldDoc.budget : {}
  const watchdog = worldDoc?.watchdog && typeof worldDoc.watchdog === 'object' ? worldDoc.watchdog : {}
  const reservedTxs = budget.reserved_txs && typeof budget.reserved_txs === 'object' && !Array.isArray(budget.reserved_txs)
    ? Object.keys(budget.reserved_txs).length
    : 0

  return {
    estopActive: limits.estop_active === true,
    actuationPolicy: sanitizeText(String(fab.actuation_policy ?? 'read_only'), 32) || 'read_only',
    requireHumanForPhysicalActuation: limits.require_human_for_physical_actuation !== false,
    fabricatorModel: sanitizeText(String(fab.model ?? 'Unbound'), 64) || 'Unbound',
    nozzleMm: finiteNumberOrNull(fab.nozzle_mm),
    connectionMode: sanitizeText(String(fab.connection_mode ?? 'offline'), 40) || 'offline',
    telemetryVerified: fab.telemetry_verified === true,
    observedNozzleTempC: finiteNumberOrNull(fab.observed_nozzle_temp_c),
    observedBedTempC: finiteNumberOrNull(fab.observed_bed_temp_c),
    maxNozzleTempC: finiteNumberOrNull(limits.max_nozzle_temp_c) ?? 260,
    maxBedTempC: finiteNumberOrNull(limits.max_bed_temp_c) ?? 100,
    telemetryTtlS: finiteNumberOrNull(limits.telemetry_ttl_s) ?? 300,
    hardwareBuilt: hardware.hardware_built === true,
    budget: {
      accountBound: budget.account_bound === true,
      currency: sanitizeText(String(budget.currency ?? 'USD'), 8) || 'USD',
      singleTxLimit: formatMoneyDisplay(budget.single_tx_limit ?? '0.00'),
      dailyLimit: formatMoneyDisplay(budget.daily_limit ?? '0.00'),
      dailySpent: formatMoneyDisplay(budget.daily_spent ?? '0.00'),
      reservedCount: reservedTxs,
    },
    watchdog: {
      consecutiveFailures: finiteNumberOrNull(watchdog.consecutive_failures) ?? 0,
      stagnantSteps: finiteNumberOrNull(watchdog.stagnant_steps) ?? 0,
      escalated: watchdog.escalated === true,
    },
  }
}

function listEvidencePhotos(rootReal) {
  const woDir = path.join(rootReal, 'WORK_ORDERS')
  let woStat
  try {
    woStat = lstatSync(woDir)
  } catch {
    return []
  }
  if (!woStat.isDirectory() || woStat.isSymbolicLink()) return []
  const evDir = path.join(woDir, 'evidence')
  let evStat
  try {
    evStat = lstatSync(evDir)
  } catch {
    return []
  }
  if (!evStat.isDirectory() || evStat.isSymbolicLink()) return []
  let evReal
  try {
    evReal = realpathSync(evDir)
  } catch {
    return []
  }
  const expectedEv = path.join(rootReal, 'WORK_ORDERS', 'evidence')
  if (evReal !== expectedEv) return []

  let entries
  try {
    entries = readdirSync(evReal).filter(isSafeImageFilename).sort().reverse()
  } catch {
    return []
  }
  const photos = []
  for (const filename of entries) {
    if (photos.length >= MAX_EVIDENCE_PHOTOS_LIST) break
    const candidate = path.join(evReal, filename)
    let st
    try {
      st = lstatSync(candidate)
    } catch {
      continue
    }
    if (!st.isFile() || st.isSymbolicLink() || st.size <= 0 || st.size > MAX_EVIDENCE_PHOTO_BYTES) {
      continue
    }
    let resolved
    try {
      resolved = realpathSync(candidate)
    } catch {
      continue
    }
    if (!resolved.startsWith(evReal + path.sep)) continue
    photos.push({
      filename,
      sizeBytes: st.size,
    })
  }
  return photos
}

function parseCriteriaList(rawCriteria) {
  if (!rawCriteria || typeof rawCriteria !== 'object' || Array.isArray(rawCriteria)) return []
  const list = []
  for (const [metricKey, spec] of Object.entries(rawCriteria).slice(0, 32)) {
    if (!SAFE_METRIC_KEY_RE.test(metricKey)) continue
    if (!spec || typeof spec !== 'object' || Array.isArray(spec)) continue
    const range = Array.isArray(spec.pass_range_mm) && spec.pass_range_mm.length === 2
      ? [finiteNumberOrNull(spec.pass_range_mm[0]), finiteNumberOrNull(spec.pass_range_mm[1])]
      : null
    const hasValidRange = Boolean(range && range[0] !== null && range[1] !== null)
    const nominal = finiteNumberOrNull(spec.nominal)
    list.push({
      key: metricKey,
      type: hasValidRange ? 'number' : 'boolean',
      nominal: hasValidRange ? (nominal ?? Math.round(((range[0] + range[1]) / 2) * 1000) / 1000) : nominal,
      passRangeMm: hasValidRange ? range : null,
      criterion: spec.criterion ? sanitizeText(String(spec.criterion), 180) : null,
    })
  }
  return list
}

function parseWorkOrders(rootReal) {
  const woDir = path.join(rootReal, 'WORK_ORDERS')
  let dirStat
  try {
    dirStat = lstatSync(woDir)
  } catch {
    return { total: 0, activeCount: 0, awaitingMetrologyCount: 0, evidencePhotos: [], items: [] }
  }
  if (!dirStat.isDirectory() || dirStat.isSymbolicLink()) {
    return { total: 0, activeCount: 0, awaitingMetrologyCount: 0, evidencePhotos: [], items: [] }
  }
  let woReal
  try {
    woReal = realpathSync(woDir)
  } catch {
    return { total: 0, activeCount: 0, awaitingMetrologyCount: 0, evidencePhotos: [], items: [] }
  }
  if (woReal !== path.join(rootReal, 'WORK_ORDERS')) {
    return { total: 0, activeCount: 0, awaitingMetrologyCount: 0, evidencePhotos: [], items: [] }
  }

  const evidencePhotos = listEvidencePhotos(rootReal)

  let files
  try {
    files = readdirSync(woReal).filter(isSafeJsonFilename).sort().reverse().slice(0, MAX_WORK_ORDERS)
  } catch {
    return { total: 0, activeCount: 0, awaitingMetrologyCount: 0, evidencePhotos, items: [] }
  }

  const items = []
  for (const filename of files) {
    const raw = safeReadContainedFile(rootReal, 'WORK_ORDERS', filename)
    const wo = safeParseJson(raw)
    if (!wo) continue
    const id = sanitizeText(String(wo.work_order_id ?? wo.id ?? filename.replace(/\.json$/, '')), 48)
    const status = sanitizeText(String(wo.status ?? 'pending'), 32) || 'pending'
    const printStage = sanitizeText(String(wo.print_stage ?? ''), 64)
    const verdict = sanitizeText(String(wo.verdict ?? 'PENDING'), 24).toUpperCase() || 'PENDING'
    const hasAcceptanceEvidence = wo.acceptance_evidence !== null && wo.acceptance_evidence !== undefined && wo.acceptance_evidence !== ''
    const certified = verdict === 'PASS' && hasAcceptanceEvidence
    const awaitingMetrology = !certified && (
      /metrology|printed|await/i.test(printStage) || status === 'in_progress' || status === 'pending'
    )
    const printedNotCertified = !certified && (
      /printed|metrology/i.test(printStage) || Boolean(wo.finished_at) || status === 'in_progress'
    )
    const printer = wo.printer && typeof wo.printer === 'object' ? wo.printer : {}
    const criteria = parseCriteriaList(wo.pre_registered_acceptance_criteria)

    items.push({
      id,
      filename,
      goalId: wo.goal_id ? sanitizeText(String(wo.goal_id), 20) : null,
      subgoalId: wo.subgoal_id ? sanitizeText(String(wo.subgoal_id), 20) : null,
      status,
      printStage: printStage || null,
      verdict,
      certified,
      awaitingMetrology,
      printedNotCertified,
      printerModel: printer.model ? sanitizeText(String(printer.model), 48) : null,
      material: printer.loaded_filament_material ? sanitizeText(String(printer.loaded_filament_material), 24) : null,
      criteriaCount: criteria.length,
      criteria,
      acceptanceEvidence: hasAcceptanceEvidence ? sanitizeText(String(wo.acceptance_evidence), 220) : null,
      observation: wo.camera_completion_observation ? sanitizeText(String(wo.camera_completion_observation), 200) : null,
      updatedAt: sanitizeText(String(wo.closed_at ?? wo.finished_at ?? wo.dispatched_at ?? wo.created_at ?? ''), 40) || null,
    })
  }

  // Active / non-certified work orders appear first.
  items.sort((a, b) => {
    if (a.certified !== b.certified) return a.certified ? 1 : -1
    return b.id.localeCompare(a.id)
  })

  return {
    total: items.length,
    activeCount: items.filter(item => !item.certified && item.status !== 'completed' && item.status !== 'accepted' && item.status !== 'cancelled').length,
    awaitingMetrologyCount: items.filter(item => item.awaitingMetrology).length,
    evidencePhotos,
    items,
  }
}

function parseCalibrationSummary(rootReal) {
  const raw = safeReadContainedFile(rootReal, 'PRINTER_CALIBRATION.json')
  const doc = safeParseJson(raw)
  if (!doc || !doc.profiles || typeof doc.profiles !== 'object' || Array.isArray(doc.profiles)) {
    return { updatedAt: null, profiles: [] }
  }
  const profiles = []
  for (const [key, prof] of Object.entries(doc.profiles).slice(0, 16)) {
    if (!prof || typeof prof !== 'object' || Array.isArray(prof)) continue
    const offsets = {}
    if (prof.recommended_cad_offset_mm && typeof prof.recommended_cad_offset_mm === 'object') {
      for (const axis of ['outer_xy_mm', 'inner_hole_mm', 'z_mm']) {
        const val = finiteNumberOrNull(prof.recommended_cad_offset_mm[axis])
        if (val !== null) offsets[axis] = val
      }
    }
    profiles.push({
      profileKey: sanitizeText(String(key), 96),
      sampleCount: finiteNumberOrNull(prof.sample_count) ?? (Array.isArray(prof.samples) ? prof.samples.length : 0),
      recommendedCadOffsetMm: offsets,
    })
  }
  return {
    updatedAt: typeof doc.updated_at === 'string' ? sanitizeText(doc.updated_at, 40) : null,
    profiles,
  }
}

function parseProvenMemoryRecords(raw) {
  if (typeof raw !== 'string' || !raw.trim()) {
    return { total: 0, active: [], supersededCount: 0 }
  }
  const active = []
  let total = 0
  let supersededCount = 0

  for (const line of raw.split(/\r?\n/)) {
    const trimmed = line.trim()
    if (!trimmed) continue
    let entry
    try {
      entry = JSON.parse(trimmed)
    } catch {
      continue
    }
    if (!entry || typeof entry !== 'object' || Array.isArray(entry)) continue
    total += 1
    const isActive = entry.status === 'active' && !entry.superseded_by
    if (isActive) {
      const rawKind = sanitizeText(String(entry.kind ?? 'fact'), 24).toLowerCase()
      const kind = VALID_MEMORY_KINDS.has(rawKind) ? rawKind : 'fact'
      const rawTags = Array.isArray(entry.tags)
        ? entry.tags
            .filter(t => typeof t === 'string')
            .map(t => sanitizeText(t, 40))
            .filter(Boolean)
            .slice(0, 16)
        : []
      active.push({
        id: sanitizeText(String(entry.id ?? ''), 64),
        kind,
        claim: sanitizeText(String(entry.claim ?? ''), 240),
        evidence: sanitizeText(String(entry.evidence ?? ''), 200),
        tags: rawTags,
        verifiedAt: typeof entry.verified_at === 'string' ? sanitizeText(entry.verified_at, 40) : null,
      })
    } else {
      supersededCount += 1
    }
  }
  return { total, active, supersededCount }
}

function parseProvenMemory(raw) {
  const { total, active, supersededCount } = parseProvenMemoryRecords(raw)
  const byKind = {}
  for (const rec of active) {
    byKind[rec.kind] = (byKind[rec.kind] || 0) + 1
  }
  return {
    total,
    activeCount: active.length,
    supersededCount,
    byKind,
    recentActive: active.slice(-MAX_RECENT_MEMORIES).reverse().map(rec => ({
      id: rec.id,
      kind: rec.kind,
      claim: sanitizeText(rec.claim, 150),
      tags: rec.tags,
      verifiedAt: rec.verifiedAt,
    })),
  }
}

function tokenizeQuery(text) {
  if (typeof text !== 'string' || !text.trim()) return []
  const matches = text.toLowerCase().match(/[\p{L}\p{N}_-]+/gu) || []
  const seen = new Set()
  const tokens = []
  for (const tok of matches) {
    if (!tok || seen.has(tok)) continue
    seen.add(tok)
    tokens.push(tok)
    if (tokens.length >= 24) break
  }
  return tokens
}

/**
 * Pure JS read-only, symlink-safe M2 memory retrieval matching soul-v03's query-memory
 * (token + tag overlap + kind weighting + recency).
 */
export function queryRwcMemory(runtimeDir, params = {}) {
  const rawQ = typeof params.q === 'string' ? params.q.trim().slice(0, 256) : ''
  const rawKind = typeof params.kind === 'string' ? params.kind.trim().toLowerCase() : ''
  if (rawKind && !VALID_MEMORY_KINDS.has(rawKind)) {
    throw new HttpRequestError(400, 'invalid-kind', `kind must be one of: ${[...VALID_MEMORY_KINDS].join(', ')}`)
  }

  const filterTags = []
  if (typeof params.tags === 'string' && params.tags.trim()) {
    const seen = new Set()
    for (const piece of params.tags.split(',')) {
      const tag = sanitizeText(piece, 40).toLowerCase()
      if (tag && !seen.has(tag)) {
        seen.add(tag)
        filterTags.push(tag)
        if (filterTags.length >= 16) break
      }
    }
  } else if (Array.isArray(params.tags)) {
    const seen = new Set()
    for (const piece of params.tags) {
      if (typeof piece !== 'string') continue
      const tag = sanitizeText(piece, 40).toLowerCase()
      if (tag && !seen.has(tag)) {
        seen.add(tag)
        filterTags.push(tag)
        if (filterTags.length >= 16) break
      }
    }
  }

  let limit = DEFAULT_MEMORY_QUERY_LIMIT
  if (params.limit !== undefined && params.limit !== null && String(params.limit).trim() !== '') {
    const rawLimit = String(params.limit).trim()
    if (!/^\d+$/.test(rawLimit)) {
      throw new HttpRequestError(400, 'invalid-limit', 'limit must be a positive integer between 1 and 50')
    }
    const parsedLimit = Number.parseInt(rawLimit, 10)
    if (!Number.isSafeInteger(parsedLimit) || parsedLimit < 1 || parsedLimit > MAX_MEMORY_QUERY_LIMIT) {
      throw new HttpRequestError(400, 'invalid-limit', `limit must be between 1 and ${MAX_MEMORY_QUERY_LIMIT}`)
    }
    limit = parsedLimit
  }

  const rootReal = resolveExistingRuntimeRoot(runtimeDir)
  if (!rootReal) {
    return {
      ok: true,
      query: sanitizeText(rawQ, 160),
      kind: rawKind || null,
      tags: filterTags,
      total_active: 0,
      matched: 0,
      results: [],
    }
  }

  const memRaw = safeReadContainedFile(rootReal, 'PROVEN_MEMORY.jsonl')
  const { active } = parseProvenMemoryRecords(memRaw)
  const tokens = tokenizeQuery(rawQ)
  const qLower = rawQ.toLowerCase()

  const timestamps = active
    .map(r => (r.verifiedAt ? Date.parse(r.verifiedAt) : Number.NaN))
    .filter(ms => Number.isFinite(ms))
  const minTs = timestamps.length > 0 ? Math.min(...timestamps) : 0
  const maxTs = timestamps.length > 0 ? Math.max(...timestamps) : 0
  const spanTs = maxTs > minTs ? (maxTs - minTs) : 0

  const scored = []
  for (const rec of active) {
    if (rawKind && rec.kind !== rawKind) continue
    const recTagsLower = rec.tags.map(t => t.toLowerCase())
    const recTagSet = new Set(recTagsLower)
    if (filterTags.length > 0 && !filterTags.every(t => recTagSet.has(t))) {
      continue
    }

    const kindWeight = MEMORY_KIND_WEIGHTS[rec.kind] ?? 1
    const recMs = rec.verifiedAt ? Date.parse(rec.verifiedAt) : Number.NaN
    const recencyBonus = Number.isFinite(recMs) && spanTs > 0
      ? ((recMs - minTs) / spanTs) * 0.5
      : 0

    let score = 0
    if (tokens.length > 0) {
      const idLower = rec.id.toLowerCase()
      const claimLower = rec.claim.toLowerCase()
      const evLower = rec.evidence.toLowerCase()
      let queryScore = 0
      if (qLower.length >= 2 && claimLower.includes(qLower)) queryScore += 8
      if (qLower.length >= 2 && evLower.includes(qLower)) queryScore += 3
      for (const tok of tokens) {
        if (recTagSet.has(tok)) {
          queryScore += 5
        } else if (recTagsLower.some(t => t.includes(tok))) {
          queryScore += 2.5
        }
        if (claimLower.includes(tok)) queryScore += 3
        if (idLower.includes(tok)) queryScore += 3
        if (evLower.includes(tok)) queryScore += 1.5
        if (rec.kind === tok) queryScore += 2
      }
      if (queryScore <= 0) continue
      score = queryScore + kindWeight * 0.5 + recencyBonus
    } else {
      score = kindWeight + filterTags.length * 2 + recencyBonus
    }

    scored.push({
      id: rec.id,
      kind: rec.kind,
      claim: rec.claim,
      evidence: rec.evidence,
      tags: rec.tags,
      verified_at: rec.verifiedAt,
      score: Math.round(score * 1000) / 1000,
    })
  }

  scored.sort((a, b) => {
    if (b.score !== a.score) return b.score - a.score
    const ta = a.verified_at || ''
    const tb = b.verified_at || ''
    if (tb !== ta) return tb.localeCompare(ta)
    return a.id.localeCompare(b.id)
  })

  return {
    ok: true,
    query: sanitizeText(rawQ, 160),
    kind: rawKind || null,
    tags: filterTags,
    total_active: active.length,
    matched: scored.length,
    results: scored.slice(0, limit),
  }
}

/**
 * Invoke `rwc_soul.py pulse --root <rootReal>` in read-only mode (5s timeout).
 * Returns a sanitized pulse + lineage directive object, or `null` on any error.
 */
function readSoulPulse(rootReal, soulScript) {
  if (!rootReal || !soulScript || !existsSync(soulScript)) {
    return null
  }
  try {
    const scriptStat = statSync(soulScript)
    if (!scriptStat.isFile()) return null
  } catch {
    return null
  }
  try {
    const raw = execFileSync(
      'python3',
      ['-B', soulScript, 'pulse', '--root', rootReal],
      {
        encoding: 'utf8',
        timeout: PULSE_TIMEOUT_MS,
        maxBuffer: SUBPROCESS_MAX_BUFFER_BYTES,
        stdio: ['ignore', 'pipe', 'pipe'],
      },
    ).trim()
    const parsed = safeParseJson(raw)
    if (!parsed) return null

    const priority = sanitizeText(String(parsed.priority ?? ''), 32)
    const actionKind = sanitizeText(String(parsed.action_kind ?? ''), 64)
    if (!priority || !actionKind) return null

    const targetId = parsed.target_id === null || parsed.target_id === undefined
      ? null
      : (sanitizeText(String(parsed.target_id), 64) || null)
    const reason = sanitizeText(String(parsed.reason ?? ''), 320)
    const recommendedTools = Array.isArray(parsed.recommended_tools)
      ? parsed.recommended_tools
          .filter(item => typeof item === 'string')
          .map(item => sanitizeText(item, 48))
          .filter(Boolean)
          .slice(0, 12)
      : []
    const openUnitsRaw = finiteNumberOrNull(parsed.open_units)
    const totalUnitsRaw = finiteNumberOrNull(parsed.total_units)
    const goalGapRaw = finiteNumberOrNull(parsed.goal_gap)
    const lineageId = typeof parsed.lineage_id === 'string' && parsed.lineage_id.trim()
      ? sanitizeText(parsed.lineage_id, 64)
      : null

    return {
      priority,
      action_kind: actionKind,
      target_id: targetId,
      requires_human: parsed.requires_human === true,
      reason,
      recommended_tools: recommendedTools,
      open_units: openUnitsRaw === null ? 0 : Math.max(0, Math.trunc(openUnitsRaw)),
      total_units: totalUnitsRaw === null ? 0 : Math.max(0, Math.trunc(totalUnitsRaw)),
      goal_gap: goalGapRaw === null ? 0 : Math.min(1, Math.max(0, Math.round(goalGapRaw * 10000) / 10000)),
      lineage_id: lineageId,
    }
  } catch {
    return null
  }
}

function appendColdEstopReceipt(rootReal, record) {
  if (!rootReal) {
    return { logged: false, reason: 'runtime_uninitialized' }
  }
  const logsDir = path.join(rootReal, 'LOGS')
  try {
    if (existsSync(logsDir)) {
      const lst = lstatSync(logsDir)
      if (lst.isSymbolicLink() || !lst.isDirectory()) {
        return { logged: false, reason: 'unsafe_logs_dir' }
      }
    } else {
      mkdirSync(logsDir, { recursive: false, mode: 0o700 })
    }
    const logsReal = realpathSync(logsDir)
    if (logsReal !== path.join(rootReal, 'LOGS')) {
      return { logged: false, reason: 'logs_path_escape' }
    }
    const logPath = path.join(logsReal, 'estop_telemetry.jsonl')
    if (existsSync(logPath)) {
      const lst = lstatSync(logPath)
      if (lst.isSymbolicLink() || !lst.isFile()) {
        return { logged: false, reason: 'unsafe_log_file' }
      }
      const resolvedFile = realpathSync(logPath)
      if (!resolvedFile.startsWith(logsReal + path.sep)) {
        return { logged: false, reason: 'log_file_escape' }
      }
    }
    appendFileSync(logPath, `${JSON.stringify(record)}\n`, { encoding: 'utf8', mode: 0o600 })
    return {
      logged: true,
      file: 'LOGS/estop_telemetry.jsonl',
      event_id: record.event_id,
    }
  } catch {
    return { logged: false, reason: 'write_unavailable' }
  }
}

function invokeSafeMcpStopHook(command, args, toolName, toolArgs, modeLabel) {
  const payload = [
    JSON.stringify({ jsonrpc: '2.0', id: 1, method: 'initialize', params: {} }),
    JSON.stringify({ jsonrpc: '2.0', id: 2, method: 'tools/call', params: { name: toolName, arguments: toolArgs } }),
  ].join('\n') + '\n'
  try {
    const stdout = execFileSync(command, args, {
      input: payload,
      encoding: 'utf8',
      timeout: SUBHOOK_TIMEOUT_MS,
      maxBuffer: SUBPROCESS_MAX_BUFFER_BYTES,
      stdio: ['pipe', 'pipe', 'pipe'],
    })
    const lines = stdout.split(/\r?\n/).map(ln => ln.trim()).filter(Boolean)
    const callResp = lines
      .map(safeParseJson)
      .find(msg => msg && msg.id === 2 && msg.result && Array.isArray(msg.result.content))
    const textContent = callResp?.result?.content?.[0]?.text
    const parsedTool = typeof textContent === 'string' ? safeParseJson(textContent) : null
    if (parsedTool) {
      return {
        invoked: true,
        mode: modeLabel,
        ok: parsedTool.ok !== false,
        receipt: sanitizeDeep(parsedTool),
      }
    }
    return { invoked: true, mode: modeLabel, ok: true }
  } catch {
    return { invoked: false, mode: modeLabel, status: 'unavailable' }
  }
}

/**
 * Owner-confirmed E-STOP trigger:
 * 1) Real zero-IO `rwc_soul.py check-guard --action safety_halt`
 * 2) Symlink-safe cold audit receipt in `LOGS/estop_telemetry.jsonl` (never touches IDENTITY.local.md)
 * 3) Optional safe mock/read-only stop receipts from printer_bridge.py and rwc-pilot
 */
export function triggerRwcEstop(runtimeDir, options = {}) {
  const timestamp = new Date().toISOString()
  const rawReason = typeof options.reason === 'string' && options.reason.trim()
    ? options.reason.trim()
    : 'owner_console_estop'
  const reason = sanitizeText(rawReason, 200) || 'owner_console_estop'
  const eventId = `estop-${randomBytes(6).toString('hex')}`
  const soulScript = resolveSoulScript(options)
  const printerBridgeScript = resolvePrinterBridgeScript(options)
  const pilotBin = resolvePilotBin(options)

  let soulGuardReceipt = { ok: false, allowed: false, code: 'SOUL_SCRIPT_UNAVAILABLE' }
  if (soulScript && existsSync(soulScript)) {
    try {
      const stdout = execFileSync(
        'python3',
        ['-B', soulScript, 'check-guard', '--action', 'safety_halt'],
        {
          encoding: 'utf8',
          timeout: ESTOP_TIMEOUT_MS,
          maxBuffer: SUBPROCESS_MAX_BUFFER_BYTES,
          stdio: ['ignore', 'pipe', 'pipe'],
        },
      ).trim()
      const parsed = safeParseJson(stdout)
      if (parsed && parsed.allowed === true) {
        soulGuardReceipt = {
          ok: true,
          ...sanitizeDeep(parsed),
        }
      } else {
        soulGuardReceipt = { ok: false, allowed: false, code: 'UNEXPECTED_GUARD_RESPONSE' }
      }
    } catch {
      soulGuardReceipt = { ok: false, allowed: false, code: 'SOUL_GUARD_EXEC_ERROR' }
    }
  }

  let printerReceipt = { invoked: false, mode: 'mock_dry_run', status: 'unavailable' }
  if (printerBridgeScript && existsSync(printerBridgeScript)) {
    printerReceipt = invokeSafeMcpStopHook(
      'python3',
      ['-B', printerBridgeScript, '--mcp', '--backend', 'mock', '--mode', 'dry-run'],
      'emergency_stop',
      {},
      'mock_dry_run',
    )
  }

  let pilotReceipt = { invoked: false, mode: 'sim_read_only', status: 'unavailable' }
  if (pilotBin && existsSync(pilotBin)) {
    pilotReceipt = invokeSafeMcpStopHook(
      pilotBin,
      ['--headless', '--sim', '--mcp', '--read-only'],
      'stop_all',
      {},
      'sim_read_only',
    )
  }

  const rootReal = resolveExistingRuntimeRoot(runtimeDir)
  const principalRole = typeof options.principal === 'string' && options.principal.trim()
    ? options.principal.trim().toLowerCase()
    : 'owner'
  const telemetryLog = appendColdEstopReceipt(rootReal, {
    ts: timestamp,
    event: 'OWNER_ESTOP_CONFIRMED',
    event_id: eventId,
    principal: principalRole,
    reason,
    soul_guard_code: soulGuardReceipt.code ?? null,
    zero_io_fastpath: soulGuardReceipt.zero_io_fastpath === true,
    printer_hook_ok: printerReceipt.ok === true,
    pilot_hook_ok: pilotReceipt.ok === true,
  })

  return {
    ok: soulGuardReceipt.ok === true,
    timestamp,
    reason,
    receipts: {
      soul_guard: soulGuardReceipt,
      telemetry_log: telemetryLog,
      printer_bridge: printerReceipt,
      pilot: pilotReceipt,
    },
  }
}

function validateContainedWorkOrder(rootReal, workOrder) {
  if (!isSafeJsonFilename(workOrder)) {
    throw new HttpRequestError(400, 'invalid-work-order', 'work_order must be a plain .json filename inside WORK_ORDERS/')
  }
  const woDir = path.join(rootReal, 'WORK_ORDERS')
  let woDirStat
  try {
    woDirStat = lstatSync(woDir)
  } catch {
    throw new HttpRequestError(404, 'work-order-not-found', 'WORK_ORDERS directory not found')
  }
  if (!woDirStat.isDirectory() || woDirStat.isSymbolicLink()) {
    throw new HttpRequestError(400, 'unsafe-work-orders-dir', 'WORK_ORDERS must be a non-symlink directory')
  }
  const woDirReal = realpathSync(woDir)
  if (woDirReal !== path.join(rootReal, 'WORK_ORDERS')) {
    throw new HttpRequestError(400, 'unsafe-work-orders-dir', 'WORK_ORDERS path escapes runtime root')
  }
  const target = path.join(woDirReal, workOrder)
  let targetStat
  try {
    targetStat = lstatSync(target)
  } catch {
    throw new HttpRequestError(404, 'work-order-not-found', `Work order ${workOrder} not found`)
  }
  if (!targetStat.isFile() || targetStat.isSymbolicLink()) {
    throw new HttpRequestError(400, 'unsafe-work-order', 'Work order must be a regular non-symlink file')
  }
  const resolved = realpathSync(target)
  if (!resolved.startsWith(woDirReal + path.sep)) {
    throw new HttpRequestError(400, 'path-traversal-rejected', 'Work order path escapes WORK_ORDERS/')
  }
  return workOrder
}

function validateContainedEvidencePhoto(rootReal, rawPhotoPath) {
  if (typeof rawPhotoPath !== 'string' || !rawPhotoPath.trim()) {
    throw new HttpRequestError(400, 'invalid-photo-path', 'photo_paths entries must be non-empty strings')
  }
  const trimmed = rawPhotoPath.trim()
  if (trimmed.includes('\0') || trimmed.includes('\\') || trimmed.includes('..') || path.isAbsolute(trimmed)) {
    throw new HttpRequestError(400, 'path-traversal-rejected', 'Evidence photo must reside strictly inside WORK_ORDERS/evidence/')
  }
  let filename = trimmed
  if (trimmed.startsWith('WORK_ORDERS/evidence/')) {
    filename = trimmed.slice('WORK_ORDERS/evidence/'.length)
  } else if (trimmed.includes('/')) {
    throw new HttpRequestError(400, 'path-traversal-rejected', 'Evidence photo must be a filename inside WORK_ORDERS/evidence/')
  }
  if (!isSafeImageFilename(filename)) {
    throw new HttpRequestError(400, 'invalid-photo-path', 'Evidence photo must be a valid image filename (.png/.jpg/.jpeg/.webp/.heic/.bmp/.tif)')
  }

  const woDir = path.join(rootReal, 'WORK_ORDERS')
  const evDir = path.join(woDir, 'evidence')
  let woStat
  let evStat
  try {
    woStat = lstatSync(woDir)
    evStat = lstatSync(evDir)
  } catch {
    throw new HttpRequestError(400, 'missing-evidence-dir', 'WORK_ORDERS/evidence/ directory not found')
  }
  if (!woStat.isDirectory() || woStat.isSymbolicLink() || !evStat.isDirectory() || evStat.isSymbolicLink()) {
    throw new HttpRequestError(400, 'unsafe-evidence-dir', 'WORK_ORDERS/evidence/ must be a non-symlink directory')
  }
  const evReal = realpathSync(evDir)
  if (evReal !== path.join(rootReal, 'WORK_ORDERS', 'evidence')) {
    throw new HttpRequestError(400, 'path-traversal-rejected', 'Evidence directory escapes runtime root')
  }

  const target = path.join(evReal, filename)
  let fileStat
  try {
    fileStat = lstatSync(target)
  } catch {
    throw new HttpRequestError(400, 'missing-photo-evidence', `Evidence photo ${filename} not found inside WORK_ORDERS/evidence/`)
  }
  if (!fileStat.isFile() || fileStat.isSymbolicLink()) {
    throw new HttpRequestError(400, 'unsafe-photo-symlink', 'Evidence photo must be a regular non-symlink image file')
  }
  if (fileStat.size <= 0 || fileStat.size > MAX_EVIDENCE_PHOTO_BYTES) {
    throw new HttpRequestError(400, 'invalid-photo-size', 'Evidence photo size out of bounds')
  }
  const resolved = realpathSync(target)
  if (!resolved.startsWith(evReal + path.sep)) {
    throw new HttpRequestError(400, 'path-traversal-rejected', 'Evidence photo path escapes WORK_ORDERS/evidence/')
  }
  return resolved
}

function parseOptionalMetricNumber(value, fieldName) {
  if (value === undefined || value === null || value === '') return null
  if (typeof value !== 'number' || !Number.isFinite(value) || value < 0 || value > 100000) {
    throw new HttpRequestError(400, 'invalid-number', `${fieldName} must be a finite non-negative number`)
  }
  return value
}

/**
 * Validated, shell-free metrology settlement invocation against `rwc_metrology.py settle`.
 */
export function settleRwcMetrology(runtimeDir, payload, options = {}) {
  if (!payload || typeof payload !== 'object' || Array.isArray(payload)) {
    throw new HttpRequestError(400, 'invalid-payload', 'Request body must be a JSON object')
  }
  const rootReal = resolveExistingRuntimeRoot(runtimeDir)
  if (!rootReal) {
    throw new HttpRequestError(400, 'runtime-uninitialized', 'RWC runtime directory is not initialized')
  }

  const workOrderFilename = validateContainedWorkOrder(rootReal, payload.work_order)

  const rawMeasurements = payload.measurements
  if (!rawMeasurements || typeof rawMeasurements !== 'object' || Array.isArray(rawMeasurements)) {
    throw new HttpRequestError(400, 'invalid-measurements', 'measurements must be a non-empty JSON object')
  }
  const entries = Object.entries(rawMeasurements)
  if (entries.length === 0 || entries.length > 64) {
    throw new HttpRequestError(400, 'invalid-measurements', 'measurements must contain between 1 and 64 fields')
  }
  const measurements = {}
  for (const [k, v] of entries) {
    if (!SAFE_METRIC_KEY_RE.test(k)) {
      throw new HttpRequestError(400, 'invalid-measurement-key', `Invalid measurement key: ${sanitizeText(k, 40)}`)
    }
    if (typeof v === 'boolean') {
      measurements[k] = v
    } else if (typeof v === 'number' && Number.isFinite(v)) {
      measurements[k] = v
    } else {
      throw new HttpRequestError(400, 'invalid-measurement-value', `Measurement '${k}' must be a finite number or boolean`)
    }
  }

  if (!Array.isArray(payload.photo_paths) || payload.photo_paths.length === 0 || payload.photo_paths.length > MAX_PHOTO_PATHS_PER_SETTLE) {
    throw new HttpRequestError(400, 'invalid-photo-paths', `photo_paths must be an array of 1..${MAX_PHOTO_PATHS_PER_SETTLE} evidence image filenames`)
  }
  const seenPhotos = new Set()
  const validatedPhotos = []
  for (const rawPhoto of payload.photo_paths) {
    const resolvedPhoto = validateContainedEvidencePhoto(rootReal, rawPhoto)
    if (!seenPhotos.has(resolvedPhoto)) {
      seenPhotos.add(resolvedPhoto)
      validatedPhotos.push(resolvedPhoto)
    }
  }

  const actualTimeMin = parseOptionalMetricNumber(payload.actual_time_min, 'actual_time_min')
  const actualMassG = parseOptionalMetricNumber(payload.actual_mass_g, 'actual_mass_g')
  const humanMinutes = parseOptionalMetricNumber(payload.human_minutes, 'human_minutes')

  let recordMemoryId = null
  if (payload.record_memory_id !== undefined && payload.record_memory_id !== null && String(payload.record_memory_id).trim() !== '') {
    const candidate = String(payload.record_memory_id).trim()
    if (!SAFE_MEMORY_ID_RE.test(candidate)) {
      throw new HttpRequestError(400, 'invalid-memory-id', 'record_memory_id must match [A-Za-z0-9._-]{2,64}')
    }
    recordMemoryId = candidate
  }

  const metrologyScript = resolveMetrologyScript(options)
  if (!metrologyScript || !existsSync(metrologyScript)) {
    throw new HttpRequestError(500, 'metrology-script-unavailable', 'rwc_metrology.py is unavailable on this host')
  }

  const args = [
    '-B',
    metrologyScript,
    'settle',
    '--root',
    rootReal,
    '--work-order',
    workOrderFilename,
    '--measurements-json',
    JSON.stringify(measurements),
  ]
  for (const photoAbs of validatedPhotos) {
    args.push('--photo', photoAbs)
  }
  if (actualTimeMin !== null) args.push('--actual-time-min', String(actualTimeMin))
  if (actualMassG !== null) args.push('--actual-mass-g', String(actualMassG))
  if (humanMinutes !== null) args.push('--human-minutes', String(humanMinutes))
  if (recordMemoryId) args.push('--record-memory-id', recordMemoryId)

  let rawOut = ''
  try {
    rawOut = execFileSync('python3', args, {
      encoding: 'utf8',
      timeout: METROLOGY_TIMEOUT_MS,
      maxBuffer: SUBPROCESS_MAX_BUFFER_BYTES,
      stdio: ['ignore', 'pipe', 'pipe'],
    }).trim()
  } catch (err) {
    // rwc_metrology.py exits 2 when verdict == REWORK, writing the valid JSON receipt to stdout.
    if (err && err.status === 2 && typeof err.stdout === 'string' && err.stdout.trim()) {
      rawOut = err.stdout.trim()
    } else {
      const stderrText = typeof err?.stderr === 'string' ? err.stderr.trim() : ''
      const parsedErr = safeParseJson(stderrText)
      if (parsedErr && typeof parsedErr.error === 'string') {
        throw new HttpRequestError(
          400,
          sanitizeText(parsedErr.error, 64) || 'metrology-error',
          sanitizeText(String(parsedErr.message || 'Metrology settlement rejected'), 240),
        )
      }
      throw new HttpRequestError(500, 'metrology-exec-failed', 'Metrology settlement command failed')
    }
  }

  const parsed = safeParseJson(rawOut)
  if (!parsed || typeof parsed.verdict !== 'string') {
    throw new HttpRequestError(500, 'metrology-invalid-output', 'Unable to parse metrology settlement receipt')
  }

  return {
    ok: true,
    ...sanitizeDeep(parsed),
  }
}

/**
 * Pure read-only snapshot of RWC runtime state.
 * Never mutates runtime files, scrubs absolute paths and secrets,
 * and degrades gracefully when runtimeDir is ready for bootstrap.
 */
export function readRwcRuntimeStatus(runtimeDir, options = {}) {
  const label = path.basename(runtimeDir || 'rwc-runtime') || 'rwc-runtime'
  const generatedAt = new Date().toISOString()
  const soulScript = resolveSoulScript(options)
  const rootReal = resolveExistingRuntimeRoot(runtimeDir)

  if (!rootReal) {
    return {
      ok: true,
      generatedAt,
      runtime: {
        initialized: false,
        label,
        instanceId: null,
        schemaVersion: null,
        updatedAt: null,
        missingFiles: ['IDENTITY.local.md', 'WORLD_STATE.json', 'GOALS.json'],
        hint: 'Run rwc_soul.py bootstrap (or the rwc-soul skill) to activate M0-M2 live telemetry.',
      },
      soul: {
        m0Present: false,
        m0RedlineCount: 0,
        m0Digest: null,
        m0Redlines: [],
        northStar: '',
        layers: { m0: false, m1: false, m2: false },
      },
      pulse: null,
      goals: { updatedAt: null, total: 0, completed: 0, items: [] },
      safety: parseSafety(null),
      workOrders: { total: 0, activeCount: 0, awaitingMetrologyCount: 0, evidencePhotos: [], items: [] },
      calibration: { updatedAt: null, profiles: [] },
      provenMemory: { total: 0, activeCount: 0, supersededCount: 0, byKind: {}, recentActive: [] },
    }
  }

  const m0Raw = safeReadContainedFile(rootReal, 'IDENTITY.local.md')
  const worldRaw = safeReadContainedFile(rootReal, 'WORLD_STATE.json')
  const goalsRaw = safeReadContainedFile(rootReal, 'GOALS.json')
  const memRaw = safeReadContainedFile(rootReal, 'PROVEN_MEMORY.jsonl')

  const worldDoc = safeParseJson(worldRaw)
  const goalsDoc = safeParseJson(goalsRaw)
  const m0 = parseM0Identity(m0Raw)
  const goals = parseGoals(goalsDoc)
  const safety = parseSafety(worldDoc)
  const workOrders = parseWorkOrders(rootReal)
  const calibration = parseCalibrationSummary(rootReal)
  const provenMemory = parseProvenMemory(memRaw)

  const missingFiles = []
  if (!m0.present) missingFiles.push('IDENTITY.local.md')
  if (!worldDoc) missingFiles.push('WORLD_STATE.json')
  if (!goalsDoc) missingFiles.push('GOALS.json')

  const initialized = m0.present && Boolean(worldDoc) && Boolean(goalsDoc)
  const pulse = initialized && memRaw !== null ? readSoulPulse(rootReal, soulScript) : null

  return {
    ok: true,
    generatedAt,
    runtime: {
      initialized,
      label,
      instanceId: worldDoc?.instance_id ? sanitizeText(String(worldDoc.instance_id), 64) : null,
      schemaVersion: worldDoc?.schema_version ? sanitizeText(String(worldDoc.schema_version), 16) : null,
      updatedAt: worldDoc?.updated_at ? sanitizeText(String(worldDoc.updated_at), 40) : null,
      missingFiles,
      hint: initialized ? null : 'Complete M0-M2 bootstrap via rwc_soul.py to activate live runtime telemetry.',
    },
    soul: {
      m0Present: m0.present,
      m0RedlineCount: m0.redlineCount,
      m0Digest: m0.digest,
      m0Redlines: m0.redlines,
      northStar: goals.northStar,
      layers: {
        m0: m0.present,
        m1: Boolean(worldDoc) && Boolean(goalsDoc),
        m2: memRaw !== null,
      },
    },
    pulse,
    goals: {
      updatedAt: goals.updatedAt,
      total: goals.total,
      completed: goals.completed,
      items: goals.items,
    },
    safety,
    workOrders,
    calibration,
    provenMemory,
  }
}

function sendJson(res, status, payload, headOnly = false) {
  res.statusCode = status
  res.setHeader('content-type', 'application/json; charset=utf-8')
  res.setHeader('cache-control', 'no-store')
  res.setHeader('x-content-type-options', 'nosniff')
  if (headOnly) {
    res.end()
    return
  }
  res.end(JSON.stringify(payload))
}

function sendMethodNotAllowed(res, allowHeader) {
  res.statusCode = 405
  res.setHeader('allow', allowHeader)
  res.setHeader('cache-control', 'no-store')
  res.setHeader('x-content-type-options', 'nosniff')
  res.end()
}

function readJsonBody(req, { maxBytes = MAX_JSON_BODY_BYTES, allowEmpty = false } = {}) {
  return new Promise((resolve, reject) => {
    const contentLengthHeader = req.headers?.['content-length']
    if (contentLengthHeader !== undefined) {
      const parsedLen = Number.parseInt(String(contentLengthHeader), 10)
      if (Number.isFinite(parsedLen) && parsedLen > maxBytes) {
        reject(new HttpRequestError(413, 'payload-too-large', `Request body exceeds ${maxBytes} byte limit`))
        return
      }
    }
    const chunks = []
    let totalBytes = 0
    let settled = false

    const finishReject = (err) => {
      if (settled) return
      settled = true
      cleanup()
      reject(err)
    }
    const finishResolve = (val) => {
      if (settled) return
      settled = true
      cleanup()
      resolve(val)
    }

    const onData = (chunk) => {
      if (settled) return
      const buf = Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk)
      totalBytes += buf.byteLength
      if (totalBytes > maxBytes) {
        req.pause()
        finishReject(new HttpRequestError(413, 'payload-too-large', `Request body exceeds ${maxBytes} byte limit`))
        return
      }
      chunks.push(buf)
    }
    const onEnd = () => {
      if (settled) return
      const raw = Buffer.concat(chunks, totalBytes).toString('utf8').trim()
      if (!raw) {
        if (allowEmpty) {
          finishResolve({})
          return
        }
        finishReject(new HttpRequestError(400, 'empty-body', 'JSON object request body is required'))
        return
      }
      let parsed
      try {
        parsed = JSON.parse(raw)
      } catch {
        finishReject(new HttpRequestError(400, 'invalid-json', 'Malformed JSON request body'))
        return
      }
      if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
        finishReject(new HttpRequestError(400, 'invalid-json-object', 'Request body must be a JSON object'))
        return
      }
      finishResolve(parsed)
    }
    const onError = () => {
      finishReject(new HttpRequestError(400, 'body-read-error', 'Unable to read request body'))
    }
    const onAborted = () => {
      finishReject(new HttpRequestError(400, 'request-aborted', 'Request body stream aborted'))
    }

    const cleanup = () => {
      req.off('data', onData)
      req.off('end', onEnd)
      req.off('error', onError)
      req.off('aborted', onAborted)
    }

    req.on('data', onData)
    req.on('end', onEnd)
    req.on('error', onError)
    req.on('aborted', onAborted)
  })
}

function escapeHtml(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;')
}

function safeInlineJson(value) {
  return JSON.stringify(value)
    .replace(/</g, '\\u003c')
    .replace(/>/g, '\\u003e')
    .replace(/&/g, '\\u0026')
    .replace(/\u2028/g, '\\u2028')
    .replace(/\u2029/g, '\\u2029')
}

function atomicWriteTextFile(filePath, text, mode = 0o644) {
  if (existsSync(filePath)) {
    const existing = lstatSync(filePath)
    if (existing.isSymbolicLink() || !existing.isFile()) {
      throw new HttpRequestError(400, 'unsafe-write-target', 'Refusing to overwrite symlink or non-file target')
    }
  }
  const tmp = `${filePath}.tmp.${process.pid}.${randomBytes(6).toString('hex')}`
  let fd = null
  try {
    fd = openSync(tmp, 'wx', mode)
    writeSync(fd, text, undefined, 'utf8')
    fsyncSync(fd)
    closeSync(fd)
    fd = null
    renameSync(tmp, filePath)
  } catch (err) {
    if (fd !== null) {
      try { closeSync(fd) } catch {}
    }
    try { unlinkSync(tmp) } catch {}
    throw err
  }
}

function sha256Hex(input) {
  return createHash('sha256').update(input).digest('hex')
}

const _SLEEP_ARR = new Int32Array(new SharedArrayBuffer(4))

function sleepSyncMs(ms) {
  Atomics.wait(_SLEEP_ARR, 0, 0, Math.max(1, ms))
}

function withWoTokenLock(woReal, fn) {
  const lockPath = path.join(woReal, '.wo_tokens.lock')
  const deadline = Date.now() + WO_TOKEN_LOCK_TIMEOUT_MS
  while (true) {
    let fd = null
    try {
      fd = openSync(lockPath, 'wx', 0o600)
      writeSync(fd, `${process.pid}\n`)
      closeSync(fd)
      fd = null
      break
    } catch (err) {
      if (fd !== null) {
        try { closeSync(fd) } catch {}
      }
      if (err?.code !== 'EEXIST') throw err
      try {
        const st = lstatSync(lockPath)
        if (st.isSymbolicLink()) {
          throw new HttpRequestError(500, 'unsafe-token-lock', 'Work order token lock cannot be a symlink')
        }
        if (Date.now() - st.mtimeMs > WO_TOKEN_LOCK_STALE_MS) {
          try { unlinkSync(lockPath) } catch {}
          continue
        }
      } catch (statErr) {
        if (statErr instanceof HttpRequestError) throw statErr
        continue
      }
      if (Date.now() >= deadline) {
        throw new HttpRequestError(503, 'token-lock-timeout', 'Timed out waiting for work order token lock')
      }
      sleepSyncMs(15)
    }
  }
  try {
    return fn()
  } finally {
    try { unlinkSync(lockPath) } catch {}
  }
}

function isLoopbackHost(hostname) {
  const h = String(hostname || '').toLowerCase()
  return h === '127.0.0.1' || h === 'localhost' || h === '::1' || h === '[::1]'
}

function validateSafeBaseUrl(rawUrl, fallback = 'http://127.0.0.1:8765') {
  const candidate = String(rawUrl || '').trim() || fallback
  let parsed
  try {
    parsed = new URL(candidate)
  } catch {
    throw new HttpRequestError(400, 'invalid-base-url', 'base_url must be a valid https:// or loopback http:// URL')
  }
  if (parsed.username || parsed.password) {
    throw new HttpRequestError(400, 'invalid-base-url', 'base_url must not contain credentials')
  }
  if (parsed.protocol === 'https:') {
    return `${parsed.origin}${parsed.pathname}`.replace(/\/+$/, '')
  }
  if (parsed.protocol === 'http:' && isLoopbackHost(parsed.hostname)) {
    return `${parsed.origin}${parsed.pathname}`.replace(/\/+$/, '')
  }
  throw new HttpRequestError(400, 'invalid-base-url', 'base_url must use https:// (or http:// on loopback only)')
}

function resolveContainedWorkOrdersDir(rootReal) {
  const woDir = path.join(rootReal, 'WORK_ORDERS')
  if (!existsSync(woDir)) {
    try {
      mkdirSync(woDir, { recursive: false, mode: 0o755 })
    } catch (err) {
      if (err?.code !== 'EEXIST') throw err
    }
  }
  const st = lstatSync(woDir)
  if (!st.isDirectory() || st.isSymbolicLink()) {
    throw new HttpRequestError(400, 'unsafe-work-orders-dir', 'WORK_ORDERS must be a non-symlink directory')
  }
  const woReal = realpathSync(woDir)
  if (woReal !== path.join(rootReal, 'WORK_ORDERS')) {
    throw new HttpRequestError(400, 'unsafe-work-orders-dir', 'WORK_ORDERS escapes runtime root')
  }
  return woReal
}

function assertSafeContainedWoFile(woReal, woId) {
  const woPath = path.join(woReal, `${woId}.json`)
  if (!existsSync(woPath)) {
    return { ok: false, code: 'work-order-not-found', woPath }
  }
  let st
  try {
    st = lstatSync(woPath)
  } catch {
    return { ok: false, code: 'work-order-not-found', woPath }
  }
  if (!st.isFile() || st.isSymbolicLink() || st.size > MAX_RUNTIME_FILE_BYTES) {
    return { ok: false, code: 'unsafe-work-order', woPath }
  }
  let resolved
  try {
    resolved = realpathSync(woPath)
  } catch {
    return { ok: false, code: 'unsafe-work-order', woPath }
  }
  if (!resolved.startsWith(woReal + path.sep)) {
    return { ok: false, code: 'unsafe-work-order', woPath }
  }
  return { ok: true, woPath: resolved }
}

function loadWoTokenStoreUnlocked(woReal) {
  const tokenPath = path.join(woReal, '.wo_tokens.json')
  if (!existsSync(tokenPath)) {
    return { schema: 'rwc.wo_tokens.v1', tokens: {} }
  }
  const st = lstatSync(tokenPath)
  if (!st.isFile() || st.isSymbolicLink() || st.size > MAX_RUNTIME_FILE_BYTES) {
    throw new HttpRequestError(500, 'unsafe-token-store', 'Work order token store is invalid')
  }
  const resolved = realpathSync(tokenPath)
  if (!resolved.startsWith(woReal + path.sep)) {
    throw new HttpRequestError(500, 'unsafe-token-store', 'Work order token store escapes WORK_ORDERS')
  }
  const parsed = safeParseJson(readFileSync(resolved, 'utf8'))
  if (parsed && parsed.tokens && typeof parsed.tokens === 'object' && !Array.isArray(parsed.tokens)) {
    return parsed
  }
  return { schema: 'rwc.wo_tokens.v1', tokens: {} }
}

function pruneAndSaveWoTokenStoreUnlocked(woReal, store) {
  const nowMs = Date.now()
  const pruned = {}
  const entries = store?.tokens && typeof store.tokens === 'object' ? Object.entries(store.tokens) : []
  for (const [key, rec] of entries) {
    if (!rec || typeof rec !== 'object' || Array.isArray(rec)) continue
    if (rec.used_at) continue
    const expMs = Date.parse(String(rec.expires_at ?? ''))
    if (!Number.isFinite(expMs) || nowMs > expMs) continue
    pruned[String(key).toLowerCase()] = rec
  }
  const nextStore = { schema: 'rwc.wo_tokens.v1', tokens: pruned }
  const tokenPath = path.join(woReal, '.wo_tokens.json')
  atomicWriteTextFile(tokenPath, `${JSON.stringify(nextStore, null, 2)}\n`, 0o600)
}

function findTokenRecord(store, woId) {
  if (!store?.tokens || typeof store.tokens !== 'object') return { key: null, rec: null }
  const lower = woId.toLowerCase()
  if (store.tokens[lower] && typeof store.tokens[lower] === 'object') {
    return { key: lower, rec: store.tokens[lower] }
  }
  if (store.tokens[woId] && typeof store.tokens[woId] === 'object') {
    return { key: woId, rec: store.tokens[woId] }
  }
  return { key: null, rec: null }
}

function normalizeWorkOrderId(rawId) {
  const cleaned = String(rawId ?? '').trim().replace(/\.json$/i, '')
  if (!SAFE_WO_ID_RE.test(cleaned) || cleaned.includes('..')) {
    throw new HttpRequestError(400, 'invalid-work-order-id', 'work_order_id must be a safe alphanumeric identifier')
  }
  return cleaned
}

export function issueWorkOrderMagicLink(runtimeDir, rawWorkOrderId, options = {}) {
  const rootReal = resolveExistingRuntimeRoot(runtimeDir)
  if (!rootReal) {
    throw new HttpRequestError(404, 'runtime-uninitialized', 'RWC runtime directory is not initialized')
  }
  const woId = normalizeWorkOrderId(rawWorkOrderId)
  const woReal = resolveContainedWorkOrdersDir(rootReal)
  const safeWo = assertSafeContainedWoFile(woReal, woId)
  if (!safeWo.ok) {
    throw new HttpRequestError(
      safeWo.code === 'work-order-not-found' ? 404 : 400,
      safeWo.code,
      safeWo.code === 'work-order-not-found' ? `Work order ${woId}.json not found` : 'Work order must be a regular non-symlink file',
    )
  }
  const baseUrl = validateSafeBaseUrl(options.baseUrl, 'http://127.0.0.1:8765')
  const rawTtl = options.ttlSeconds === undefined || options.ttlSeconds === null ? 86400 : Number(options.ttlSeconds)
  if (!Number.isFinite(rawTtl)) {
    throw new HttpRequestError(400, 'invalid-ttl', 'ttl_seconds must be a finite number')
  }
  const ttlSec = Math.max(300, Math.min(Math.trunc(rawTtl), 7 * 86400))

  const result = withWoTokenLock(woReal, () => {
    const woDoc = safeParseJson(readFileSync(safeWo.woPath, 'utf8'))
    if (!woDoc) {
      throw new HttpRequestError(500, 'corrupt-work-order', 'Unable to parse work order JSON')
    }
    let nonce = typeof woDoc?.verification_challenge?.nonce === 'string'
      ? woDoc.verification_challenge.nonce.trim()
      : ''
    if (!nonce) {
      nonce = `${woId}/${randomBytes(3).toString('hex').toUpperCase()}`
      woDoc.verification_challenge = {
        nonce,
        required_evidence: Array.isArray(woDoc?.verification_challenge?.required_evidence)
          ? woDoc.verification_challenge.required_evidence
          : ['photo_with_handwritten_nonce'],
      }
      atomicWriteTextFile(safeWo.woPath, `${JSON.stringify(woDoc, null, 2)}\n`, 0o644)
    }

    const rawToken = randomBytes(24).toString('base64url')
    const tokenHash = sha256Hex(Buffer.from(rawToken, 'utf8'))
    const nowMs = Date.now()
    const issuedAt = new Date(nowMs).toISOString().replace(/\.\d{3}Z$/, 'Z')
    const expiresAt = new Date(nowMs + ttlSec * 1000).toISOString().replace(/\.\d{3}Z$/, 'Z')

    const store = loadWoTokenStoreUnlocked(woReal)
    delete store.tokens[woId]
    store.tokens[woId.toLowerCase()] = {
      work_order_id: woId,
      token_hash: tokenHash,
      nonce,
      issued_at: issuedAt,
      expires_at: expiresAt,
      in_flight_at: null,
      used_at: null,
    }
    pruneAndSaveWoTokenStoreUnlocked(woReal, store)

    return { rawToken, nonce, issuedAt, expiresAt }
  })

  const magicUrl = `${baseUrl}${RWC_WO_PAGE_PATH}?id=${encodeURIComponent(woId)}&token=${encodeURIComponent(result.rawToken)}`
  return {
    ok: true,
    work_order_id: woId,
    challenge_nonce: result.nonce,
    issued_at: result.issuedAt,
    expires_at: result.expiresAt,
    magic_url: magicUrl,
  }
}

function verifyTokenUnlocked(woReal, woId, token, { checkInFlight = false } = {}) {
  let store
  try {
    store = loadWoTokenStoreUnlocked(woReal)
  } catch {
    return { valid: false, code: 'unsafe-token-store' }
  }
  const { key: storeKey, rec } = findTokenRecord(store, woId)
  if (!rec) return { valid: false, code: 'token-not-found' }
  if (rec.used_at) return { valid: false, code: 'token-already-used' }
  if (checkInFlight && rec.in_flight_at) {
    const inFlightMs = Date.parse(String(rec.in_flight_at))
    if (Number.isFinite(inFlightMs) && Date.now() - inFlightMs < WO_TOKEN_IN_FLIGHT_TTL_MS) {
      return { valid: false, code: 'submission-in-flight' }
    }
  }

  const expectedHex = typeof rec.token_hash === 'string' ? rec.token_hash : ''
  const providedHex = sha256Hex(Buffer.from(token, 'utf8'))
  if (!expectedHex || expectedHex.length !== providedHex.length) {
    return { valid: false, code: 'token-mismatch' }
  }
  if (!timingSafeEqual(Buffer.from(expectedHex, 'utf8'), Buffer.from(providedHex, 'utf8'))) {
    return { valid: false, code: 'token-mismatch' }
  }

  const expMs = Date.parse(String(rec.expires_at ?? ''))
  if (!Number.isFinite(expMs) || Date.now() > expMs) {
    return { valid: false, code: 'token-expired' }
  }

  const canonicalWoId = typeof rec.work_order_id === 'string' && SAFE_WO_ID_RE.test(rec.work_order_id)
    ? rec.work_order_id
    : woId
  const safeWo = assertSafeContainedWoFile(woReal, canonicalWoId)
  if (!safeWo.ok) return { valid: false, code: safeWo.code }
  const woDoc = safeParseJson(readFileSync(safeWo.woPath, 'utf8'))
  if (!woDoc) return { valid: false, code: 'corrupt-work-order' }

  const lifecycle = String(woDoc.lifecycle_state ?? '').toUpperCase()
  if (lifecycle === 'CANCELLED' || lifecycle === 'CLOSED' || lifecycle === 'PAID' || woDoc.status === 'cancelled') {
    return { valid: false, code: 'work-order-closed' }
  }
  const docNonce = typeof woDoc?.verification_challenge?.nonce === 'string'
    ? woDoc.verification_challenge.nonce.trim()
    : ''
  const recNonce = String(rec.nonce || '').trim()
  if (docNonce && recNonce && docNonce.toUpperCase() !== recNonce.toUpperCase()) {
    return { valid: false, code: 'nonce-rotated' }
  }

  return {
    valid: true,
    woId: canonicalWoId,
    storeKey,
    tokenHash: expectedHex,
    woReal,
    woPath: safeWo.woPath,
    woDoc,
    nonce: recNonce || docNonce,
    expiresAt: String(rec.expires_at),
  }
}

export function verifyWorkOrderMagicToken(runtimeDir, rawWorkOrderId, rawToken) {
  const rootReal = resolveExistingRuntimeRoot(runtimeDir)
  if (!rootReal) return { valid: false, code: 'runtime-uninitialized' }
  let woId
  try {
    woId = normalizeWorkOrderId(rawWorkOrderId)
  } catch {
    return { valid: false, code: 'invalid-work-order-id' }
  }
  const token = typeof rawToken === 'string' ? rawToken.trim() : ''
  if (!token) return { valid: false, code: 'missing-token' }

  let woReal
  try {
    woReal = resolveContainedWorkOrdersDir(rootReal)
  } catch {
    return { valid: false, code: 'unsafe-work-orders-dir' }
  }
  return verifyTokenUnlocked(woReal, woId, token)
}

function detectImageExtension(buf) {
  if (!Buffer.isBuffer(buf) || buf.length < 12 || buf.length > MAX_MOBILE_PHOTO_BYTES) return null
  if (buf[0] === 0xff && buf[1] === 0xd8 && buf[2] === 0xff) {
    if (buf.lastIndexOf(Buffer.from([0xff, 0xd9])) >= 3) return 'jpg'
    return null
  }
  if (
    buf.length >= 24
    && buf[0] === 0x89 && buf[1] === 0x50 && buf[2] === 0x4e && buf[3] === 0x47
    && buf[4] === 0x0d && buf[5] === 0x0a && buf[6] === 0x1a && buf[7] === 0x0a
    && buf.subarray(12, 16).toString('ascii') === 'IHDR'
    && buf.readUInt32BE(16) > 0 && buf.readUInt32BE(20) > 0
  ) {
    return 'png'
  }
  if (buf.subarray(0, 4).toString('ascii') === 'RIFF' && buf.subarray(8, 12).toString('ascii') === 'WEBP') {
    return 'webp'
  }
  return null
}

function renderMobileWorkOrderHtml({ woId, woDoc, token, nonce, expiresAt }) {
  const title = sanitizeText(String(woDoc.title || woId), 140)
  const tier = sanitizeText(String(woDoc.executor_tier || 'H0_owner'), 32)
  const instructions = sanitizeText(
    String(
      woDoc.instructions
      || woDoc.camera_completion_observation
      || 'Inspect the physical part, write the Challenge Nonce on paper beside the part, enter measurements if listed, and attach clear verification photos.',
    ),
    600,
  )
  const criteriaObj = woDoc.pre_registered_acceptance_criteria && typeof woDoc.pre_registered_acceptance_criteria === 'object'
    ? woDoc.pre_registered_acceptance_criteria
    : {}
  const criteriaEntries = Object.entries(criteriaObj)
  const metricInputsHtml = criteriaEntries.map(([key, spec]) => {
    const isNum = spec && typeof spec === 'object' && Array.isArray(spec.pass_range_mm)
    const safeKey = escapeHtml(key)
    const label = escapeHtml(key.replace(/_/g, ' '))
    if (isNum) {
      const lo = Number(spec.pass_range_mm[0]).toFixed(2)
      const hi = Number(spec.pass_range_mm[1]).toFixed(2)
      const nom = typeof spec.nominal === 'number' ? Number(spec.nominal).toFixed(2) : ''
      return `<label class="field"><span>${label} (mm) <em>[${lo}–${hi}]</em></span><input type="number" step="0.01" inputmode="decimal" data-metric-num="${safeKey}" placeholder="${nom ? `nominal ${nom}` : 'measured mm'}" required /></label>`
    }
    const crit = spec && typeof spec === 'object' && spec.criterion ? escapeHtml(String(spec.criterion)) : 'Pass visual inspection'
    return `<label class="check"><input type="checkbox" data-metric-bool="${safeKey}" checked /><span><strong>${label}</strong>: ${crit}</span></label>`
  }).join('\n')

  return `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1" />
<title>RWC Work Order · ${escapeHtml(woId)}</title>
<link rel="icon" type="image/svg+xml" href="/favicon.svg" />
<style>
  :root { color-scheme: dark; }
  * { box-sizing: border-box; }
  body { margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; background: #0E1114; color: #F4F1EA; padding: 16px; }
  .wrap { max-width: 560px; margin: 0 auto; display: flex; flex-direction: column; gap: 14px; }
  .card { background: #121518; border: 1px solid rgba(244,241,234,0.1); border-radius: 12px; padding: 16px; }
  .eyebrow { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 11px; letter-spacing: 0.12em; color: #FF6B35; text-transform: uppercase; font-weight: 700; }
  h1 { margin: 6px 0 4px; font-size: 19px; line-height: 1.3; }
  .meta { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 11px; color: #9BA3AE; }
  .nonce-box { background: rgba(255,84,22,0.12); border: 1.5px solid #FF5416; border-radius: 10px; padding: 14px; text-align: center; }
  .nonce-code { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 22px; font-weight: 800; letter-spacing: 0.08em; color: #FF6B35; margin: 6px 0; word-break: break-all; }
  .field { display: flex; flex-direction: column; gap: 6px; margin-bottom: 12px; }
  .field span { font-size: 12px; color: #CFD5DC; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }
  .field em { color: #FF6B35; font-style: normal; }
  input[type="number"], input[type="text"], textarea { width: 100%; background: #171B20; border: 1px solid rgba(244,241,234,0.14); border-radius: 8px; padding: 11px 12px; color: #F4F1EA; font-size: 15px; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }
  .check { display: flex; align-items: flex-start; gap: 10px; margin-bottom: 10px; font-size: 13px; color: #CFD5DC; }
  .check input { width: 18px; height: 18px; accent-color: #FF5416; margin-top: 2px; }
  button[type="submit"] { width: 100%; padding: 14px; border: none; border-radius: 10px; background: #FF5416; color: #FFF; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 14px; font-weight: 800; letter-spacing: 0.08em; cursor: pointer; }
  button[disabled] { opacity: 0.55; cursor: wait; }
  .status { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 12px; padding: 12px; border-radius: 8px; display: none; white-space: pre-wrap; word-break: break-word; }
  .status.ok { display: block; background: rgba(34,197,94,0.14); border: 1px solid rgba(34,197,94,0.45); color: #86EFAC; }
  .status.err { display: block; background: rgba(239,68,68,0.16); border: 1px solid rgba(239,68,68,0.48); color: #FCA5A5; }
</style>
</head>
<body>
<div class="wrap">
  <div class="card">
    <div class="eyebrow">RWC · HUMAN WORK ORDER (${escapeHtml(tier)})</div>
    <h1>${escapeHtml(title)}</h1>
    <div class="meta">ID: ${escapeHtml(woId)} · EXPIRES: ${escapeHtml(expiresAt)}</div>
    <p style="font-size:14px;line-height:1.5;color:#CFD5DC;margin:12px 0 0;">${escapeHtml(instructions)}</p>
  </div>

  <div class="nonce-box">
    <div class="eyebrow">STEP 1 · WRITE THIS CHALLENGE NONCE ON PAPER NEXT TO PART</div>
    <div class="nonce-code">${escapeHtml(nonce)}</div>
    <div class="meta">Every submitted photo must show this code beside the physical part or caliper display.</div>
    <div style="margin-top:10px;">
      <a href="/rwc/aruco-mat.svg" target="_blank" rel="noreferrer" style="display:inline-block;padding:6px 12px;border-radius:6px;border:1px solid rgba(255,84,22,0.5);background:#171B20;color:#FF6B35;font-family:monospace;font-size:11px;font-weight:700;text-decoration:none;">PRINT A4 ARUCO MAT (210x297mm)</a>
    </div>
  </div>

  <form id="woForm" class="card">
    <div class="eyebrow" style="margin-bottom:12px;">STEP 2 · PROOF &amp; MEASUREMENTS</div>
    <label class="field">
      <span>Confirm Challenge Nonce</span>
      <input type="text" id="nonceInput" value="${escapeHtml(nonce)}" required />
    </label>
    <div style="background:#171B20;border:1px solid rgba(244,241,234,0.12);border-radius:8px;padding:10px;margin-bottom:12px;">
      <div class="eyebrow" style="margin-bottom:6px;">OPTIONAL · A4 ARUCO VISUAL AUTO-MEASURE</div>
      <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
        <input type="number" id="rulerMmInput" step="0.1" value="100.0" style="width:96px;padding:6px 8px;font-size:12px;" aria-label="Measured 100mm ruler bar" />
        <button type="button" id="arucoBtn" style="flex:1;padding:8px 10px;border-radius:6px;border:1px solid rgba(255,84,22,0.45);background:rgba(255,84,22,0.14);color:#F4F1EA;font-family:monospace;font-size:11px;font-weight:700;cursor:pointer;">AUTO-MEASURE FROM 1ST PHOTO</button>
      </div>
      <div id="arucoHint" class="meta" style="margin-top:6px;">Attach an overhead photo on the printed A4 mat, then tap Auto-Measure to prefill X/Y dimensions.</div>
    </div>
    ${metricInputsHtml}
    <label class="field">
      <span>Evidence Photos (JPEG / PNG / WebP, max 4)</span>
      <input type="file" id="photoInput" accept="image/*" capture="environment" multiple required />
    </label>
    <label class="field">
      <span>Operator Notes (optional)</span>
      <textarea id="notesInput" rows="2" placeholder="Observed finish, caliper zero check, order ref..."></textarea>
    </label>
    <button type="submit" id="submitBtn">SUBMIT PROOF &amp; SETTLE</button>
    <div id="statusBox" class="status" style="margin-top:12px;"></div>
  </form>
</div>
<script>
const WO_ID = ${safeInlineJson(woId)};
const TOKEN = ${safeInlineJson(token)};
const form = document.getElementById('woForm');
const btn = document.getElementById('submitBtn');
const statusBox = document.getElementById('statusBox');
const arucoBtn = document.getElementById('arucoBtn');
const arucoHint = document.getElementById('arucoHint');

function escAttr(value) {
  if (typeof CSS !== 'undefined' && typeof CSS.escape === 'function') return CSS.escape(String(value));
  return String(value).replace(/["\\\\]/g, '\\\\$&');
}

function readFileAsBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const res = String(reader.result || '');
      const idx = res.indexOf(',');
      resolve({ filename: file.name || 'photo.jpg', data_base64: idx >= 0 ? res.slice(idx + 1) : res });
    };
    reader.onerror = () => reject(new Error('Failed to read photo file'));
    reader.readAsDataURL(file);
  });
}

if (arucoBtn) {
  arucoBtn.addEventListener('click', async () => {
    const files = Array.from(document.getElementById('photoInput').files || []);
    if (!files.length) {
      arucoHint.textContent = 'Select an A4 mat photo first using the Evidence Photos picker below.';
      return;
    }
    arucoBtn.disabled = true;
    arucoBtn.textContent = 'MEASURING...';
    try {
      const photo = await readFileAsBase64(files[0]);
      const rulerMm = Number(document.getElementById('rulerMmInput').value || '100.0');
      const resp = await fetch('/rwc/wo/aruco-measure?id=' + encodeURIComponent(WO_ID) + '&token=' + encodeURIComponent(TOKEN), {
        method: 'POST',
        headers: { 'content-type': 'application/json', accept: 'application/json' },
        body: JSON.stringify({ ruler_verified_mm: rulerMm, photo }),
      });
      const data = await resp.json().catch(() => ({ ok: false, message: 'HTTP ' + resp.status }));
      if (!resp.ok) throw new Error(data.message || data.code || ('HTTP ' + resp.status));
      if (!data.cv_available) {
        arucoHint.textContent = 'Host OpenCV unavailable — enter digital caliper values below (A4 mat scale checked: ' + rulerMm + 'mm).';
      } else if (data.suggested_measurements && Object.keys(data.suggested_measurements).length) {
        for (const [k, v] of Object.entries(data.suggested_measurements)) {
          const inp = form.querySelector('[data-metric-num="' + escAttr(k) + '"]');
          if (inp) inp.value = String(v);
        }
        arucoHint.textContent = 'Prefilled ' + Object.keys(data.suggested_measurements).length + ' field(s) from A4 ArUco markers — verify with calipers.';
      } else {
        arucoHint.textContent = data.message || 'Photo analyzed; confirm dimensions manually below.';
      }
    } catch (err) {
      arucoHint.textContent = 'A4 Measure error: ' + (err && err.message ? err.message : String(err));
    } finally {
      arucoBtn.disabled = false;
      arucoBtn.textContent = 'AUTO-MEASURE FROM 1ST PHOTO';
    }
  });
}

form.addEventListener('submit', async (ev) => {
  ev.preventDefault();
  statusBox.className = 'status';
  statusBox.textContent = '';
  const files = Array.from(document.getElementById('photoInput').files || []).slice(0, 4);
  if (files.length === 0) {
    statusBox.className = 'status err';
    statusBox.textContent = 'Attach at least 1 photo showing the Challenge Nonce.';
    return;
  }
  btn.disabled = true;
  btn.textContent = 'UPLOADING & VERIFYING...';
  try {
    const photos = await Promise.all(files.map(readFileAsBase64));
    const measurements = {};
    for (const el of form.querySelectorAll('[data-metric-num]')) {
      measurements[el.getAttribute('data-metric-num')] = Number(el.value);
    }
    for (const el of form.querySelectorAll('[data-metric-bool]')) {
      measurements[el.getAttribute('data-metric-bool')] = Boolean(el.checked);
    }
    const resp = await fetch('/rwc/wo/submit?id=' + encodeURIComponent(WO_ID) + '&token=' + encodeURIComponent(TOKEN), {
      method: 'POST',
      headers: { 'content-type': 'application/json', accept: 'application/json' },
      body: JSON.stringify({
        challenge_nonce: document.getElementById('nonceInput').value.trim(),
        measurements: Object.keys(measurements).length ? measurements : undefined,
        notes: document.getElementById('notesInput').value.trim(),
        photos,
      }),
    });
    const data = await resp.json().catch(() => ({ ok: false, message: 'HTTP ' + resp.status }));
    if (!resp.ok || !data.ok) {
      throw new Error(data.message || data.code || ('HTTP ' + resp.status));
    }
    statusBox.className = 'status ok';
    statusBox.textContent = 'VERIFIED & RECORDED · VERDICT: ' + (data.verdict || data.lifecycle_state || 'SUBMITTED') + ' (' + (data.saved_photos ? data.saved_photos.length : 0) + ' photo(s) archived)';
    btn.textContent = 'SUBMITTED';
  } catch (err) {
    statusBox.className = 'status err';
    statusBox.textContent = 'ERROR: ' + (err && err.message ? err.message : String(err));
    btn.disabled = false;
    btn.textContent = 'SUBMIT PROOF & SETTLE';
  }
});
</script>
</body>
</html>`
}

export function submitMobileWorkOrderProof(runtimeDir, rawWorkOrderId, rawToken, body, options = {}) {
  const rootReal = resolveExistingRuntimeRoot(runtimeDir)
  if (!rootReal) {
    throw new HttpRequestError(401, 'unauthorized', 'Invalid, expired, or already-used work order link')
  }
  let woIdNorm
  try {
    woIdNorm = normalizeWorkOrderId(rawWorkOrderId)
  } catch {
    throw new HttpRequestError(401, 'unauthorized', 'Invalid, expired, or already-used work order link')
  }
  const token = typeof rawToken === 'string' ? rawToken.trim() : ''
  if (!token) {
    throw new HttpRequestError(401, 'unauthorized', 'Invalid, expired, or already-used work order link')
  }
  const woReal = resolveContainedWorkOrdersDir(rootReal)

  // Fast pre-check + full payload validation before claiming token or touching disk.
  const preCheck = verifyTokenUnlocked(woReal, woIdNorm, token, { checkInFlight: true })
  if (!preCheck.valid) {
    throw new HttpRequestError(401, 'unauthorized', 'Invalid, expired, or already-used work order link')
  }
  const providedNonce = typeof body?.challenge_nonce === 'string' ? body.challenge_nonce.trim() : ''
  if (!providedNonce || providedNonce.toUpperCase() !== preCheck.nonce.toUpperCase()) {
    throw new HttpRequestError(400, 'challenge-nonce-mismatch', 'Challenge Nonce must match the issued work order code')
  }
  const rawPhotos = Array.isArray(body?.photos) ? body.photos : []
  if (rawPhotos.length < 1 || rawPhotos.length > MAX_MOBILE_PHOTOS) {
    throw new HttpRequestError(400, 'invalid-photos', `Submit between 1 and ${MAX_MOBILE_PHOTOS} evidence photos`)
  }

  const hasCriteria = preCheck.woDoc.pre_registered_acceptance_criteria
    && typeof preCheck.woDoc.pre_registered_acceptance_criteria === 'object'
    && Object.keys(preCheck.woDoc.pre_registered_acceptance_criteria).length > 0
  const hasMeasurements = body?.measurements && typeof body.measurements === 'object' && !Array.isArray(body.measurements)
    && Object.keys(body.measurements).length > 0
  if (hasCriteria && !hasMeasurements) {
    throw new HttpRequestError(
      400,
      'missing-measurements',
      'Measurements are required for work orders with pre-registered acceptance criteria',
    )
  }

  const decodedPhotos = []
  for (let i = 0; i < rawPhotos.length; i += 1) {
    const entry = rawPhotos[i]
    const b64 = typeof entry?.data_base64 === 'string' ? entry.data_base64.trim() : ''
    if (!b64) {
      throw new HttpRequestError(400, 'invalid-photo-payload', `Photo #${i + 1} missing data_base64`)
    }
    const buf = Buffer.from(b64, 'base64')
    const ext = detectImageExtension(buf)
    if (!ext) {
      throw new HttpRequestError(400, 'unsupported-image-format', `Photo #${i + 1} must be a valid JPEG, PNG, or WebP image (<= 8 MiB)`)
    }
    decodedPhotos.push({ buf, ext, sha256: sha256Hex(buf), bytes: buf.byteLength })
  }

  // Atomically verify and claim the token as in-flight under cross-process lock.
  const claimed = withWoTokenLock(woReal, () => {
    const check = verifyTokenUnlocked(woReal, woIdNorm, token, { checkInFlight: true })
    if (!check.valid) {
      throw new HttpRequestError(401, 'unauthorized', 'Invalid, expired, or already-used work order link')
    }
    const store = loadWoTokenStoreUnlocked(woReal)
    const { key, rec } = findTokenRecord(store, check.woId)
    if (!rec || rec.used_at || rec.token_hash !== check.tokenHash) {
      throw new HttpRequestError(401, 'unauthorized', 'Invalid, expired, or already-used work order link')
    }
    rec.in_flight_at = new Date().toISOString().replace(/\.\d{3}Z$/, 'Z')
    store.tokens[key] = rec
    pruneAndSaveWoTokenStoreUnlocked(woReal, store)
    return check
  })

  const releaseClaim = () => {
    try {
      withWoTokenLock(woReal, () => {
        const store = loadWoTokenStoreUnlocked(woReal)
        const { key, rec } = findTokenRecord(store, claimed.woId)
        if (rec && rec.token_hash === claimed.tokenHash && !rec.used_at) {
          rec.in_flight_at = null
          store.tokens[key] = rec
          pruneAndSaveWoTokenStoreUnlocked(woReal, store)
        }
      })
    } catch {
      // Best-effort claim rollback
    }
  }

  const evidenceDir = path.join(claimed.woReal, 'evidence')
  if (!existsSync(evidenceDir)) {
    try {
      mkdirSync(evidenceDir, { recursive: false, mode: 0o755 })
    } catch (err) {
      if (err?.code !== 'EEXIST') {
        releaseClaim()
        throw err
      }
    }
  }
  let evReal
  try {
    const evStat = lstatSync(evidenceDir)
    if (!evStat.isDirectory() || evStat.isSymbolicLink()) {
      throw new HttpRequestError(400, 'unsafe-evidence-dir', 'WORK_ORDERS/evidence must be a non-symlink directory')
    }
    evReal = realpathSync(evidenceDir)
    if (evReal !== path.join(claimed.woReal, 'evidence')) {
      throw new HttpRequestError(400, 'unsafe-evidence-dir', 'Evidence directory escapes WORK_ORDERS')
    }
  } catch (err) {
    releaseClaim()
    throw err
  }

  const stagingDir = path.join(evReal, `.staging-${process.pid}-${randomBytes(6).toString('hex')}`)
  const promotedPaths = []
  try {
    mkdirSync(stagingDir, { recursive: false, mode: 0o700 })
    const stagedFiles = []
    const savedPhotos = []
    const savedHashes = []
    for (let i = 0; i < decodedPhotos.length; i += 1) {
      const item = decodedPhotos[i]
      const fname = `${claimed.woId}_mobile_${i + 1}_${randomBytes(3).toString('hex')}.${item.ext}`
      const stagePath = path.join(stagingDir, fname)
      writeFileSync(stagePath, item.buf, { flag: 'wx', mode: 0o644 })
      stagedFiles.push({ fname, stagePath, destPath: path.join(evReal, fname) })
      savedPhotos.push(`WORK_ORDERS/evidence/${fname}`)
      savedHashes.push({ file: `WORK_ORDERS/evidence/${fname}`, sha256: item.sha256, bytes: item.bytes })
    }
    for (const sf of stagedFiles) {
      renameSync(sf.stagePath, sf.destPath)
      promotedPaths.push(sf.destPath)
    }
    rmSync(stagingDir, { recursive: true, force: true })

    const cleanNotes = sanitizeText(String(body?.notes || ''), 400)
    const submittedAt = new Date().toISOString().replace(/\.\d{3}Z$/, 'Z')
    let settlementReceipt = null
    let verdict = 'SUBMITTED'
    let lifecycleState = 'SUBMITTED'

    if (hasCriteria) {
      settlementReceipt = settleRwcMetrology(
        runtimeDir,
        {
          work_order: `${claimed.woId}.json`,
          measurements: body.measurements,
          photo_paths: savedPhotos,
        },
        options,
      )
      verdict = String(settlementReceipt?.verdict || 'SUBMITTED')
      lifecycleState = verdict === 'PASS' ? 'VERIFIED' : 'SUBMITTED'
      const updatedDoc = safeParseJson(readFileSync(claimed.woPath, 'utf8')) || claimed.woDoc
      updatedDoc.lifecycle_state = lifecycleState
      updatedDoc.submitted_at = submittedAt
      updatedDoc.mobile_submission = {
        channel: 'mobile_magic_link',
        challenge_nonce_submitted: claimed.nonce,
        manual_photo_nonce_review_required: true,
        submitted_at: submittedAt,
        notes: cleanNotes,
        photos: savedHashes,
      }
      atomicWriteTextFile(claimed.woPath, `${JSON.stringify(updatedDoc, null, 2)}\n`, 0o644)
    } else {
      const updatedDoc = safeParseJson(readFileSync(claimed.woPath, 'utf8')) || claimed.woDoc
      updatedDoc.lifecycle_state = 'SUBMITTED'
      updatedDoc.submitted_at = submittedAt
      updatedDoc.acceptance_evidence = {
        channel: 'mobile_magic_link',
        challenge_nonce_submitted: claimed.nonce,
        manual_photo_nonce_review_required: true,
        submitted_at: submittedAt,
        notes: cleanNotes,
        photos: savedHashes,
      }
      atomicWriteTextFile(claimed.woPath, `${JSON.stringify(updatedDoc, null, 2)}\n`, 0o644)
    }

    // Atomically mark token consumed & prune expired/used entries.
    withWoTokenLock(woReal, () => {
      const store = loadWoTokenStoreUnlocked(woReal)
      const { key, rec } = findTokenRecord(store, claimed.woId)
      if (rec && rec.token_hash === claimed.tokenHash) {
        rec.used_at = submittedAt
        rec.in_flight_at = null
        store.tokens[key] = rec
        pruneAndSaveWoTokenStoreUnlocked(woReal, store)
      }
    })

    return {
      ok: true,
      work_order_id: claimed.woId,
      challenge_nonce: claimed.nonce,
      lifecycle_state: lifecycleState,
      verdict,
      manual_photo_nonce_review_required: true,
      saved_photos: savedPhotos,
      settlement: settlementReceipt,
    }
  } catch (err) {
    try { rmSync(stagingDir, { recursive: true, force: true }) } catch {}
    for (const p of promotedPaths) {
      try { unlinkSync(p) } catch {}
    }
    releaseClaim()
    throw err
  }
}

async function readBoundedResponseText(resp, maxBytes) {
  const cl = resp.headers?.get?.('content-length')
  if (cl !== null && cl !== undefined) {
    const parsed = Number.parseInt(String(cl), 10)
    if (Number.isFinite(parsed) && parsed > maxBytes) {
      throw new HttpRequestError(502, 'upstream-too-large', 'Upstream response exceeded size limit')
    }
  }
  if (!resp.body || typeof resp.body.getReader !== 'function') {
    const txt = await resp.text()
    if (Buffer.byteLength(txt, 'utf8') > maxBytes) {
      throw new HttpRequestError(502, 'upstream-too-large', 'Upstream response exceeded size limit')
    }
    return txt
  }
  const reader = resp.body.getReader()
  const chunks = []
  let total = 0
  try {
    while (true) {
      const { done, value } = await reader.read()
      if (done) break
      const buf = Buffer.from(value.buffer, value.byteOffset, value.byteLength)
      total += buf.byteLength
      if (total > maxBytes) {
        try { await reader.cancel() } catch {}
        throw new HttpRequestError(502, 'upstream-too-large', 'Upstream response exceeded size limit')
      }
      chunks.push(buf)
    }
  } finally {
    try { reader.releaseLock() } catch {}
  }
  return Buffer.concat(chunks, total).toString('utf8')
}

function execFileAsync(command, args, options = {}) {
  return new Promise((resolve) => {
    execFile(command, args, options, (error, stdout, stderr) => {
      resolve({
        error: error || null,
        code: typeof error?.code === 'number' ? error.code : (error ? 1 : 0),
        stdout: typeof stdout === 'string' ? stdout : String(stdout ?? ''),
        stderr: typeof stderr === 'string' ? stderr : String(stderr ?? ''),
      })
    })
  })
}

const MOBILE_WO_CSP = "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src 'self' data: blob:; connect-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"

export const RWC_ROLE_SCOPES = Object.freeze({
  owner: Object.freeze([
    'public_status',
    'operations',
    'printer_control',
    'camera',
    'work_orders',
    'estop',
    'kernel_audit',
    'soul_read',
    'memory_read',
    'budget_read',
    'fab_api',
  ]),
  operator: Object.freeze([
    'public_status',
    'operations',
    'printer_control',
    'camera',
    'work_orders',
    'estop',
  ]),
  viewer: Object.freeze([
    'public_status',
  ]),
})

export function resolveRwcRole(peer) {
  const kind = typeof peer?.principal?.kind === 'string' ? peer.principal.kind.trim().toLowerCase() : ''
  if (kind === 'owner' || kind === 'operator' || kind === 'viewer') return kind
  return null
}

export function hasRwcScope(role, scope) {
  if (!role || !Object.prototype.hasOwnProperty.call(RWC_ROLE_SCOPES, role)) return false
  return RWC_ROLE_SCOPES[role].includes(scope)
}

export function projectStatusForRole(fullStatus, rawRole, viewAsParam = '') {
  const role = resolveRwcRole({ principal: { kind: rawRole } }) || 'viewer'
  const requested = typeof viewAsParam === 'string' ? viewAsParam.trim().toLowerCase() : ''
  // Owner may explicitly downgrade their own preview; privilege escalation is impossible.
  const effectiveRole = (role === 'owner' && (requested === 'operator' || requested === 'viewer'))
    ? requested
    : role
  const scopes = [...(RWC_ROLE_SCOPES[effectiveRole] || RWC_ROLE_SCOPES.viewer)]
  const access = { role, effective_role: effectiveRole, scopes }

  if (effectiveRole === 'owner') {
    return { ...fullStatus, access }
  }

  if (effectiveRole === 'operator') {
    const safeSafety = fullStatus.safety
      ? {
          estopActive: Boolean(fullStatus.safety.estopActive),
          actuationPolicy: fullStatus.safety.actuationPolicy,
          fabricatorModel: fullStatus.safety.fabricatorModel,
          nozzleMm: fullStatus.safety.nozzleMm,
          connectionMode: fullStatus.safety.connectionMode,
          nozzleCapC: fullStatus.safety.nozzleCapC,
          bedCapC: fullStatus.safety.bedCapC,
          maxNozzleTempC: fullStatus.safety.maxNozzleTempC,
          maxBedTempC: fullStatus.safety.maxBedTempC,
          telemetryVerified: Boolean(fullStatus.safety.telemetryVerified),
          requireHumanForPhysicalActuation: Boolean(fullStatus.safety.requireHumanForPhysicalActuation),
          hardwareBuilt: Boolean(fullStatus.safety.hardwareBuilt),
        }
      : null
    return {
      ok: fullStatus.ok,
      access,
      generatedAt: fullStatus.generatedAt,
      runtime: fullStatus.runtime
        ? { initialized: Boolean(fullStatus.runtime.initialized), label: fullStatus.runtime.label || 'RWC' }
        : null,
      goals: fullStatus.goals || null,
      workOrders: fullStatus.workOrders || null,
      calibration: fullStatus.calibration || null,
      safety: safeSafety,
      evidencePhotos: fullStatus.evidencePhotos || [],
    }
  }

  // Tier 1 Viewer: strict read-only sanitized overview (zero camera, printer control, work-order details, soul, memory, budget, or pulse).
  const goals = fullStatus.goals || { total: 0, completed: 0, items: [] }
  const wo = fullStatus.workOrders || { total: 0, activeCount: 0, awaitingMetrologyCount: 0 }
  return {
    ok: fullStatus.ok,
    access,
    generatedAt: fullStatus.generatedAt,
    runtime: {
      initialized: Boolean(fullStatus.runtime?.initialized),
    },
    goals: {
      total: goals.total ?? 0,
      completed: goals.completed ?? 0,
      items: (Array.isArray(goals.items) ? goals.items : []).map(g => ({
        id: g.id,
        title: g.title,
        status: g.status,
        progress: g.progress,
      })),
    },
    workOrders: {
      total: wo.total ?? 0,
      activeCount: wo.activeCount ?? 0,
      awaitingMetrologyCount: wo.awaitingMetrologyCount ?? 0,
      items: [],
    },
    safety: {
      estopActive: Boolean(fullStatus.safety?.estopActive),
      guardsActive: true,
    },
  }
}

export function apply(ctx, config = {}) {
  const runtimeDir = resolveRuntimeDir(config)
  const soulScript = resolveSoulScript(config)
  const metrologyScript = resolveMetrologyScript(config)
  const printerBridgeScript = resolvePrinterBridgeScript(config)
  const fabMcpScript = resolveFabMcpScript(config)
  const arucoBridgeScript = resolveArucoBridgeScript(config)
  const pilotBin = resolvePilotBin(config)
  let cachedFingerprint = ''
  let cachedText = ''

  const getSoulText = () => {
    const fp = computeRuntimeFingerprint(runtimeDir)
    if (!cachedText || fp !== cachedFingerprint) {
      cachedText = compileLiveSoul(runtimeDir, soulScript)
      cachedFingerprint = fp
    }
    return cachedText
  }

  ctx.systemPrompt.section({
    name: 'rwc:sovereign-soul',
    order: -500,
    interpolate: false,
    text: getSoulText,
    replacement: 'The RWC M0-M2 runtime state has updated.',
    retirement: 'The RWC runtime overlay has been unloaded.',
  })

  // Optional web carrier: mounts only when dsh-host-webserver is loaded (zero warnings in headless profiles).
  ctx.inject(['webServer'], (webCtx) => {
    webCtx.effect(
      () =>
        webCtx.webServer.register({
          kind: 'exact',
          path: RWC_STATUS_PATH,
          auth: 'required',
          handler: (req, res, peer) => {
            const isHead = req.method === 'HEAD'
            const role = resolveRwcRole(peer)
            if (!hasRwcScope(role, 'public_status')) {
              sendJson(res, 403, { ok: false, code: 'forbidden', message: 'authorized role required' }, isHead)
              return
            }
            if (req.method !== 'GET' && !isHead) {
              sendMethodNotAllowed(res, 'GET, HEAD')
              return
            }
            try {
              const parsedUrl = new URL(req.url ?? RWC_STATUS_PATH, 'http://localhost')
              const viewAs = parsedUrl.searchParams.get('view_as') ?? ''
              const statusPayload = readRwcRuntimeStatus(runtimeDir, { soulScript })
              sendJson(res, 200, projectStatusForRole(statusPayload, role, viewAs), isHead)
            } catch {
              sendJson(res, 500, { ok: false, code: 'internal-error', message: 'unable to read runtime status' }, isHead)
            }
          },
        }),
      `rwc: GET ${RWC_STATUS_PATH}`,
    )

    webCtx.effect(
      () =>
        webCtx.webServer.register({
          kind: 'exact',
          path: RWC_MEMORY_PATH,
          auth: 'required',
          handler: (req, res, peer) => {
            const isHead = req.method === 'HEAD'
            if (peer?.principal?.kind !== 'owner') {
              sendJson(res, 403, { ok: false, code: 'forbidden', message: 'owner access required' }, isHead)
              return
            }
            if (req.method !== 'GET' && !isHead) {
              sendMethodNotAllowed(res, 'GET, HEAD')
              return
            }
            try {
              const parsedUrl = new URL(req.url ?? RWC_MEMORY_PATH, 'http://localhost')
              const result = queryRwcMemory(runtimeDir, {
                q: parsedUrl.searchParams.get('q') ?? '',
                tags: parsedUrl.searchParams.get('tags') ?? '',
                kind: parsedUrl.searchParams.get('kind') ?? '',
                limit: parsedUrl.searchParams.get('limit') ?? undefined,
              })
              sendJson(res, 200, result, isHead)
            } catch (err) {
              if (err instanceof HttpRequestError) {
                sendJson(res, err.status, { ok: false, code: err.code, message: err.message }, isHead)
                return
              }
              sendJson(res, 500, { ok: false, code: 'internal-error', message: 'unable to query proven memory' }, isHead)
            }
          },
        }),
      `rwc: GET ${RWC_MEMORY_PATH}`,
    )

    webCtx.effect(
      () =>
        webCtx.webServer.register({
          kind: 'exact',
          path: RWC_ESTOP_PATH,
          auth: 'required',
          handler: async (req, res, peer) => {
            const isHead = req.method === 'HEAD'
            const role = resolveRwcRole(peer)
            if (!hasRwcScope(role, 'estop')) {
              sendJson(res, 403, { ok: false, code: 'forbidden', message: 'operator or owner access required' }, isHead)
              return
            }
            if (req.method !== 'POST') {
              sendMethodNotAllowed(res, 'POST')
              return
            }
            try {
              const body = await readJsonBody(req, { maxBytes: MAX_JSON_BODY_BYTES, allowEmpty: true })
              if (body.reason !== undefined && typeof body.reason !== 'string') {
                throw new HttpRequestError(400, 'invalid-reason', 'reason must be a string when provided')
              }
              const receipt = triggerRwcEstop(runtimeDir, {
                reason: body.reason,
                principal: role,
                soulScript,
                printerBridgeScript,
                pilotBin,
              })
              sendJson(res, receipt.ok ? 200 : 500, receipt)
            } catch (err) {
              if (err instanceof HttpRequestError) {
                if (err.status === 413) res.setHeader('connection', 'close')
                sendJson(res, err.status, { ok: false, code: err.code, message: err.message })
                return
              }
              sendJson(res, 500, { ok: false, code: 'internal-error', message: 'unable to process E-STOP request' })
            }
          },
        }),
      `rwc: POST ${RWC_ESTOP_PATH}`,
    )

    webCtx.effect(
      () =>
        webCtx.webServer.register({
          kind: 'exact',
          path: RWC_SETTLE_METROLOGY_PATH,
          auth: 'required',
          handler: async (req, res, peer) => {
            const isHead = req.method === 'HEAD'
            const role = resolveRwcRole(peer)
            if (!hasRwcScope(role, 'work_orders')) {
              sendJson(res, 403, { ok: false, code: 'forbidden', message: 'operator or owner access required' }, isHead)
              return
            }
            if (req.method !== 'POST') {
              sendMethodNotAllowed(res, 'POST')
              return
            }
            try {
              const body = await readJsonBody(req, { maxBytes: MAX_JSON_BODY_BYTES, allowEmpty: false })
              const receipt = settleRwcMetrology(runtimeDir, body, {
                soulScript,
                metrologyScript,
              })
              sendJson(res, 200, receipt)
            } catch (err) {
              if (err instanceof HttpRequestError) {
                if (err.status === 413) res.setHeader('connection', 'close')
                sendJson(res, err.status, { ok: false, code: err.code, message: err.message })
                return
              }
              sendJson(res, 500, { ok: false, code: 'internal-error', message: 'unable to settle metrology' })
            }
          },
        }),
      `rwc: POST ${RWC_SETTLE_METROLOGY_PATH}`,
    )

    // Owner-only: proxy live cross-LAN rwc-edge UNS telemetry snapshot when RWC_EDGE_URL is configured.
    webCtx.effect(
      () =>
        webCtx.webServer.register({
          kind: 'exact',
          path: RWC_EDGE_PATH,
          auth: 'required',
          handler: async (req, res, peer) => {
            const isHead = req.method === 'HEAD'
            if (peer?.principal?.kind !== 'owner') {
              sendJson(res, 403, { ok: false, code: 'forbidden', message: 'owner access required' }, isHead)
              return
            }
            if (req.method !== 'GET' && !isHead) {
              sendMethodNotAllowed(res, 'GET, HEAD')
              return
            }
            const edgeUrl = String(config?.edgeUrl || process.env.RWC_EDGE_URL || '').trim().replace(/\/+$/, '')
            const edgeToken = String(config?.edgeToken || process.env.RWC_EDGE_TOKEN || '').trim()
            if (!edgeUrl) {
              sendJson(
                res,
                200,
                {
                  ok: true,
                  configured: false,
                  hint: 'Set RWC_EDGE_URL and RWC_EDGE_TOKEN to connect a remote-LAN rwc-edge UNS daemon.',
                },
                isHead,
              )
              return
            }
            try {
              const parsedEdgeUrl = new URL(edgeUrl)
              if (parsedEdgeUrl.protocol !== 'https:' && parsedEdgeUrl.protocol !== 'http:') {
                sendJson(res, 400, { ok: false, configured: true, code: 'invalid-edge-url', message: 'RWC_EDGE_URL must use http:// or https://' }, isHead)
                return
              }
              const controller = new AbortController()
              const timer = setTimeout(() => controller.abort(), 4000)
              try {
                const headers = { accept: 'application/json' }
                if (edgeToken) headers.authorization = `Bearer ${edgeToken}`
                const resp = await fetch(`${parsedEdgeUrl.origin}${parsedEdgeUrl.pathname.replace(/\/+$/, '')}/uns/snapshot`, {
                  method: 'GET',
                  headers,
                  redirect: 'manual',
                  signal: controller.signal,
                })
                if (resp.status >= 300 && resp.status < 400) {
                  sendJson(res, 502, { ok: false, configured: true, code: 'edge-redirect-blocked', message: 'Redirects are disabled on authenticated edge requests' }, isHead)
                  return
                }
                if (!resp.ok) {
                  sendJson(res, 502, { ok: false, configured: true, code: 'edge-upstream-error', status: resp.status }, isHead)
                  return
                }
                const rawText = await readBoundedResponseText(resp, MAX_EDGE_RESPONSE_BYTES)
                const payload = safeParseJson(rawText)
                if (!payload) {
                  sendJson(res, 502, { ok: false, configured: true, code: 'edge-invalid-json', message: 'Edge upstream returned invalid JSON' }, isHead)
                  return
                }
                sendJson(res, 200, { ok: true, configured: true, edge: sanitizeDeep(payload) }, isHead)
              } finally {
                clearTimeout(timer)
              }
            } catch (err) {
              if (err instanceof HttpRequestError) {
                sendJson(res, err.status, { ok: false, configured: true, code: err.code, message: err.message }, isHead)
                return
              }
              sendJson(res, 502, { ok: false, configured: true, code: 'edge-unreachable', message: 'Unable to reach rwc-edge daemon' }, isHead)
            }
          },
        }),
      `rwc: GET ${RWC_EDGE_PATH}`,
    )

    // Owner-only: issue a scoped single-use mobile Magic Link + Challenge Nonce for any Work Order.
    webCtx.effect(
      () =>
        webCtx.webServer.register({
          kind: 'exact',
          path: RWC_WO_ISSUE_LINK_PATH,
          auth: 'required',
          handler: async (req, res, peer) => {
            const isHead = req.method === 'HEAD'
            const role = resolveRwcRole(peer)
            if (!hasRwcScope(role, 'work_orders')) {
              sendJson(res, 403, { ok: false, code: 'forbidden', message: 'operator or owner access required' }, isHead)
              return
            }
            if (req.method !== 'POST') {
              sendMethodNotAllowed(res, 'POST')
              return
            }
            try {
              const body = await readJsonBody(req, { maxBytes: MAX_JSON_BODY_BYTES, allowEmpty: false })
              const rawId = body.work_order_id ?? body.work_order
              let defaultBaseUrl = String(process.env.RWC_HARNESS_PUBLIC_URL || '').trim() || 'http://127.0.0.1:8765'
              if (!process.env.RWC_HARNESS_PUBLIC_URL && typeof req.headers?.host === 'string' && req.headers.host.trim()) {
                try {
                  const candidate = new URL(`http://${req.headers.host.trim()}`)
                  if (isLoopbackHost(candidate.hostname)) {
                    defaultBaseUrl = candidate.origin
                  }
                } catch {
                  // Keep safe loopback default
                }
              }
              const requestedBaseUrl = typeof body.base_url === 'string' && body.base_url.trim()
                ? body.base_url.trim()
                : defaultBaseUrl
              const issued = issueWorkOrderMagicLink(runtimeDir, rawId, {
                baseUrl: requestedBaseUrl,
                ttlSeconds: body.ttl_seconds,
              })
              sendJson(res, 200, issued)
            } catch (err) {
              if (err instanceof HttpRequestError) {
                if (err.status === 413) res.setHeader('connection', 'close')
                sendJson(res, err.status, { ok: false, code: err.code, message: err.message })
                return
              }
              sendJson(res, 500, { ok: false, code: 'internal-error', message: 'unable to issue work order link' })
            }
          },
        }),
      `rwc: POST ${RWC_WO_ISSUE_LINK_PATH}`,
    )

    // Token-scoped H0/H1 Mobile Work-Order Acceptance Page (gated internally by constant-time Magic Token).
    webCtx.effect(
      () =>
        webCtx.webServer.register({
          kind: 'exact',
          path: RWC_WO_PAGE_PATH,
          auth: 'anonymous',
          handler: (req, res) => {
            const isHead = req.method === 'HEAD'
            if (req.method !== 'GET' && !isHead) {
              sendMethodNotAllowed(res, 'GET, HEAD')
              return
            }
            try {
              const parsedUrl = new URL(req.url ?? RWC_WO_PAGE_PATH, 'http://localhost')
              const woId = parsedUrl.searchParams.get('id') ?? ''
              const token = parsedUrl.searchParams.get('token') ?? ''
              const check = verifyWorkOrderMagicToken(runtimeDir, woId, token)
              res.setHeader('content-type', 'text/html; charset=utf-8')
              res.setHeader('cache-control', 'no-store')
              res.setHeader('x-content-type-options', 'nosniff')
              res.setHeader('x-frame-options', 'DENY')
              res.setHeader('referrer-policy', 'no-referrer')
              res.setHeader('content-security-policy', MOBILE_WO_CSP)
              if (!check.valid) {
                const errHtml = '<!doctype html><html><body style="background:#0E1114;color:#FCA5A5;font-family:monospace;padding:32px;"><h2>RWC · 401 UNAUTHORIZED</h2><p>Work order link is invalid, expired, or already used.</p></body></html>'
                const buf = Buffer.from(errHtml, 'utf8')
                res.statusCode = 401
                res.setHeader('content-length', String(buf.byteLength))
                res.end(isHead ? undefined : buf)
                return
              }
              const html = renderMobileWorkOrderHtml({
                woId: check.woId,
                woDoc: check.woDoc,
                token: token.trim(),
                nonce: check.nonce,
                expiresAt: check.expiresAt,
              })
              const buf = Buffer.from(html, 'utf8')
              res.statusCode = 200
              res.setHeader('content-length', String(buf.byteLength))
              res.end(isHead ? undefined : buf)
            } catch {
              sendJson(res, 500, { ok: false, code: 'internal-error', message: 'unable to render work order page' }, isHead)
            }
          },
        }),
      `rwc: GET ${RWC_WO_PAGE_PATH}`,
    )

    // Token-scoped H0/H1 Mobile Work-Order Proof Submission (constant-time Magic Token + Challenge Nonce).
    webCtx.effect(
      () =>
        webCtx.webServer.register({
          kind: 'exact',
          path: RWC_WO_SUBMIT_PATH,
          auth: 'anonymous',
          handler: async (req, res) => {
            if (req.method !== 'POST') {
              sendMethodNotAllowed(res, 'POST')
              return
            }
            try {
              const parsedUrl = new URL(req.url ?? RWC_WO_SUBMIT_PATH, 'http://localhost')
              const woId = parsedUrl.searchParams.get('id') ?? ''
              const token = parsedUrl.searchParams.get('token') ?? ''
              // Authenticate BEFORE buffering up to 12 MiB of upload payload.
              const preCheck = verifyWorkOrderMagicToken(runtimeDir, woId, token)
              if (!preCheck.valid) {
                res.setHeader('connection', 'close')
                sendJson(res, 401, { ok: false, code: 'unauthorized', message: 'Invalid, expired, or already-used work order link' })
                return
              }
              const body = await readJsonBody(req, { maxBytes: MAX_MOBILE_SUBMIT_BODY_BYTES, allowEmpty: false })
              const receipt = submitMobileWorkOrderProof(runtimeDir, woId, token, body, {
                soulScript,
                metrologyScript,
              })
              sendJson(res, 200, receipt)
            } catch (err) {
              if (err instanceof HttpRequestError) {
                if (err.status === 413) res.setHeader('connection', 'close')
                sendJson(res, err.status, { ok: false, code: err.code, message: err.message })
                return
              }
              sendJson(res, 500, { ok: false, code: 'internal-error', message: 'unable to submit work order proof' })
            }
          },
        }),
      `rwc: POST ${RWC_WO_SUBMIT_PATH}`,
    )

    // Public printable 210x297mm A4 ArUco DICT_4X4_50 calibration mat SVG.
    webCtx.effect(
      () =>
        webCtx.webServer.register({
          kind: 'exact',
          path: RWC_ARUCO_MAT_PATH,
          auth: 'anonymous',
          handler: (req, res) => {
            const isHead = req.method === 'HEAD'
            if (req.method !== 'GET' && !isHead) {
              sendMethodNotAllowed(res, 'GET, HEAD')
              return
            }
            const svg = getArucoMatSvg(arucoBridgeScript)
            if (!svg) {
              sendJson(res, 503, { ok: false, code: 'aruco-mat-unavailable', message: 'A4 ArUco mat generator unavailable' }, isHead)
              return
            }
            const buf = Buffer.from(svg, 'utf8')
            res.statusCode = 200
            res.setHeader('content-type', 'image/svg+xml; charset=utf-8')
            res.setHeader('content-length', String(buf.byteLength))
            res.setHeader('cache-control', 'public, max-age=3600')
            res.setHeader('x-content-type-options', 'nosniff')
            res.setHeader('content-security-policy', "default-src 'none'; sandbox")
            res.end(isHead ? undefined : buf)
          },
        }),
      `rwc: GET ${RWC_ARUCO_MAT_PATH}`,
    )

    // Token-scoped A4 ArUco visual auto-measurement helper for mobile Work-Order pages.
    webCtx.effect(
      () =>
        webCtx.webServer.register({
          kind: 'exact',
          path: RWC_WO_ARUCO_MEASURE_PATH,
          auth: 'anonymous',
          handler: async (req, res) => {
            if (req.method !== 'POST') {
              sendMethodNotAllowed(res, 'POST')
              return
            }
            try {
              const parsedUrl = new URL(req.url ?? RWC_WO_ARUCO_MEASURE_PATH, 'http://localhost')
              const woId = parsedUrl.searchParams.get('id') ?? ''
              const token = parsedUrl.searchParams.get('token') ?? ''
              const check = verifyWorkOrderMagicToken(runtimeDir, woId, token)
              if (!check.valid) {
                res.setHeader('connection', 'close')
                sendJson(res, 401, { ok: false, code: 'unauthorized', message: 'Invalid, expired, or already-used work order link' })
                return
              }
              if (!arucoBridgeScript || !existsSync(arucoBridgeScript)) {
                sendJson(res, 503, { ok: false, code: 'aruco-bridge-unavailable', message: 'ArUco metrology bridge unavailable' })
                return
              }
              const body = await readJsonBody(req, { maxBytes: MAX_MOBILE_SUBMIT_BODY_BYTES, allowEmpty: false })
              const b64 = typeof body?.photo?.data_base64 === 'string' ? body.photo.data_base64.trim() : ''
              if (!b64) {
                throw new HttpRequestError(400, 'invalid-photo', 'photo.data_base64 is required')
              }
              const buf = Buffer.from(b64, 'base64')
              const ext = detectImageExtension(buf)
              if (!ext) {
                throw new HttpRequestError(400, 'unsupported-image-format', 'Photo must be a valid JPEG, PNG, or WebP image (<= 8 MiB)')
              }
              const rulerMm = Number(body?.ruler_verified_mm ?? 100.0)
              if (!Number.isFinite(rulerMm) || Math.abs(rulerMm - 100.0) > 1.0) {
                throw new HttpRequestError(400, 'invalid-ruler-scale', 'ruler_verified_mm must be between 99.0 and 101.0 mm')
              }
              const tmpPath = path.join(os.tmpdir(), `rwc-aruco-${process.pid}-${randomBytes(8).toString('hex')}.${ext}`)
              writeFileSync(tmpPath, buf, { flag: 'wx', mode: 0o600 })
              try {
                const execRes = await execFileAsync(
                  'python3',
                  [
                    '-B',
                    arucoBridgeScript,
                    '--photo',
                    tmpPath,
                    '--ruler-mm',
                    String(rulerMm),
                    '--work-order',
                    check.woPath,
                  ],
                  {
                    encoding: 'utf8',
                    timeout: 10000,
                    maxBuffer: SUBPROCESS_MAX_BUFFER_BYTES,
                  },
                )
                const parsed = safeParseJson(execRes.stdout.trim())
                if (execRes.error) {
                  if (parsed) {
                    sendJson(res, 422, sanitizeDeep(parsed))
                    return
                  }
                  sendJson(res, 500, { ok: false, code: 'aruco-exec-failed', message: 'unable to measure A4 ArUco photo' })
                  return
                }
                sendJson(res, parsed?.ok === false ? 422 : 200, sanitizeDeep(parsed || { ok: false, code: 'parse-error' }))
              } finally {
                try {
                  unlinkSync(tmpPath)
                } catch {
                  // Ignore cleanup race
                }
              }
            } catch (err) {
              if (err instanceof HttpRequestError) {
                if (err.status === 413) res.setHeader('connection', 'close')
                sendJson(res, err.status, { ok: false, code: err.code, message: err.message })
                return
              }
              sendJson(res, 500, { ok: false, code: 'internal-error', message: 'unable to measure A4 ArUco photo' })
            }
          },
        }),
      `rwc: POST ${RWC_WO_ARUCO_MEASURE_PATH}`,
    )

    // Owner-only: native printer telemetry via rwc_print MCP (bambu-lan / bambu-cloud / mock).
    webCtx.effect(
      () =>
        webCtx.webServer.register({
          kind: 'exact',
          path: RWC_PRINTER_STATUS_PATH,
          auth: 'required',
          handler: async (req, res, peer) => {
            const isHead = req.method === 'HEAD'
            const role = resolveRwcRole(peer)
            if (!hasRwcScope(role, 'printer_control')) {
              sendJson(res, 403, { ok: false, code: 'forbidden', message: 'operator or owner access required' }, isHead)
              return
            }
            if (req.method !== 'GET' && !isHead) {
              sendMethodNotAllowed(res, 'GET, HEAD')
              return
            }
            try {
              const { statusCode, payload } = await invokePrinterMcpTool(
                printerBridgeScript,
                runtimeDir,
                config,
                'printer_status',
                {},
                18000,
              )
              sendJson(res, statusCode, { ok: statusCode < 400, ...payload }, isHead)
            } catch (err) {
              if (err instanceof HttpRequestError) {
                sendJson(res, err.status, { ok: false, code: err.code, message: err.message }, isHead)
                return
              }
              sendJson(res, 502, { ok: false, code: 'printer-status-failed', message: 'unable to query native printer status' }, isHead)
            }
          },
        }),
      `rwc: GET ${RWC_PRINTER_STATUS_PATH}`,
    )

    // Owner-only: native zero-heat printer command (chamber_light_on/off/toggle, pause, resume, stop) via rwc_print MCP.
    webCtx.effect(
      () =>
        webCtx.webServer.register({
          kind: 'exact',
          path: RWC_PRINTER_COMMAND_PATH,
          auth: 'required',
          handler: async (req, res, peer) => {
            const isHead = req.method === 'HEAD'
            const role = resolveRwcRole(peer)
            if (!hasRwcScope(role, 'printer_control')) {
              sendJson(res, 403, { ok: false, code: 'forbidden', message: 'operator or owner access required' }, isHead)
              return
            }
            if (req.method !== 'POST') {
              sendMethodNotAllowed(res, 'POST')
              return
            }
            try {
              const body = await readJsonBody(req, { maxBytes: MAX_JSON_BODY_BYTES, allowEmpty: false })
              const action = typeof body.action === 'string' ? body.action.trim().toLowerCase() : ''
              if (!ALLOWED_PRINTER_COMMANDS.has(action)) {
                throw new HttpRequestError(
                  400,
                  'invalid-printer-action',
                  `action must be one of: ${[...ALLOWED_PRINTER_COMMANDS].join(', ')}`,
                )
              }
              const { statusCode, payload } = await invokePrinterMcpTool(
                printerBridgeScript,
                runtimeDir,
                config,
                'printer_command',
                { action },
                20000,
              )
              sendJson(res, statusCode, payload)
            } catch (err) {
              if (err instanceof HttpRequestError) {
                if (err.status === 413) res.setHeader('connection', 'close')
                sendJson(res, err.status, { ok: false, code: err.code, message: err.message })
                return
              }
              sendJson(res, 502, { ok: false, code: 'printer-command-failed', message: 'unable to execute native printer command' })
            }
          },
        }),
      `rwc: POST ${RWC_PRINTER_COMMAND_PATH}`,
    )

    // Owner-only: headless CLI slicing preflight for allowlisted repo reference STLs (zero GUI).
    webCtx.effect(
      () =>
        webCtx.webServer.register({
          kind: 'exact',
          path: RWC_PRINTER_SLICE_PATH,
          auth: 'required',
          handler: async (req, res, peer) => {
            const isHead = req.method === 'HEAD'
            const role = resolveRwcRole(peer)
            if (!hasRwcScope(role, 'printer_control')) {
              sendJson(res, 403, { ok: false, code: 'forbidden', message: 'operator or owner access required' }, isHead)
              return
            }
            if (req.method !== 'POST') {
              sendMethodNotAllowed(res, 'POST')
              return
            }
            try {
              const body = await readJsonBody(req, { maxBytes: MAX_JSON_BODY_BYTES, allowEmpty: false })
              const preset = typeof body.preset === 'string' ? body.preset.trim() : 'so101_fit_coupon'
              const material = typeof body.material === 'string' ? body.material.trim().toUpperCase() : 'PLA'
              if (!ALLOWED_SLICE_MATERIALS.has(material)) {
                throw new HttpRequestError(400, 'invalid-material', 'material must be PLA or PETG')
              }
              if (preset !== 'so101_fit_coupon' && preset !== 'node0_enclosure') {
                throw new HttpRequestError(400, 'invalid-preset', 'preset must be so101_fit_coupon or node0_enclosure')
              }
              let stlPath = ''
              let tmpNodeDir = ''
              try {
                if (preset === 'node0_enclosure') {
                  const compiler = resolveNode0CompilerScript(config)
                  if (!compiler) {
                    throw new HttpRequestError(404, 'node0-compiler-not-found', 'Node-0 CAD compiler script not found in workspace')
                  }
                  tmpNodeDir = path.join(os.tmpdir(), `rwc-node0-slice-${process.pid}-${randomBytes(6).toString('hex')}`)
                  mkdirSync(tmpNodeDir, { recursive: false, mode: 0o700 })
                  const compileArgs = ['-B', compiler, '--out-dir', tmpNodeDir, '--material', material]
                  const rootReal = resolveExistingRuntimeRoot(runtimeDir)
                  if (rootReal) {
                    const calPath = path.join(rootReal, 'PRINTER_CALIBRATION.json')
                    if (existsSync(calPath) && !lstatSync(calPath).isSymbolicLink()) {
                      compileArgs.push('--calibration-file', calPath)
                    }
                  }
                  const compRes = await execFileAsync('python3', compileArgs, {
                    encoding: 'utf8',
                    timeout: 20000,
                    maxBuffer: SUBPROCESS_MAX_BUFFER_BYTES,
                  })
                  const compiledStl = path.join(tmpNodeDir, 'rwc_node0_enclosure.stl')
                  if (compRes.error || !existsSync(compiledStl)) {
                    throw new HttpRequestError(500, 'node0-compile-failed', 'Unable to compile RWC Node-0 STL for slicing')
                  }
                  stlPath = compiledStl
                } else {
                  stlPath = resolveFitCouponStl(config)
                  if (!stlPath) {
                    throw new HttpRequestError(404, 'stl-not-found', 'Reference STL file not found in workspace')
                  }
                }
                const { statusCode, payload } = await invokePrinterMcpTool(
                  printerBridgeScript,
                  runtimeDir,
                  config,
                  'slice_and_check_stl',
                  { stl_path: stlPath, material },
                  60000,
                )
                sendJson(res, statusCode, { ok: statusCode < 400, preset, ...payload })
              } finally {
                if (tmpNodeDir) {
                  try { rmSync(tmpNodeDir, { recursive: true, force: true }) } catch {}
                }
              }
            } catch (err) {
              if (err instanceof HttpRequestError) {
                if (err.status === 413) res.setHeader('connection', 'close')
                sendJson(res, err.status, { ok: false, code: err.code, message: err.message })
                return
              }
              sendJson(res, 502, { ok: false, code: 'printer-slice-failed', message: 'unable to run headless slicer preflight' })
            }
          },
        }),
      `rwc: POST ${RWC_PRINTER_SLICE_PATH}`,
    )

    // Owner-only: Built-in P2S RTSPS :322 & custom RTSP/HTTP chamber camera config, live MJPEG relay, and AI snapshot.
    let activeCameraProc = null
    let activeCameraMaxTimer = null

    function stopActiveCameraProc() {
      if (activeCameraMaxTimer) {
        clearTimeout(activeCameraMaxTimer)
        activeCameraMaxTimer = null
      }
      const proc = activeCameraProc
      activeCameraProc = null
      if (!proc) return
      try {
        if (!proc.killed) proc.kill('SIGTERM')
      } catch {}
      setTimeout(() => {
        try {
          if (proc.exitCode === null && !proc.killed) proc.kill('SIGKILL')
        } catch {}
      }, 800).unref?.()
    }

    webCtx.effect(() => () => stopActiveCameraProc(), 'rwc: camera process cleanup')

    webCtx.effect(
      () =>
        webCtx.webServer.register({
          kind: 'exact',
          path: RWC_PRINTER_CAMERA_CONFIG_PATH,
          auth: 'required',
          handler: async (req, res, peer) => {
            const isHead = req.method === 'HEAD'
            const role = resolveRwcRole(peer)
            if (!hasRwcScope(role, 'camera')) {
              sendJson(res, 403, { ok: false, code: 'forbidden', message: 'operator or owner access required' }, isHead)
              return
            }
            if (req.method === 'GET' || isHead) {
              const source = resolveCameraSource(config)
              const ffmpegBin = resolveFfmpegBin()
              const rootReal = resolveExistingRuntimeRoot(runtimeDir)
              const snapExists = Boolean(rootReal && existsSync(path.join(rootReal, 'ARTIFACTS', 'latest_chamber_snap.jpg')))
              sendJson(
                res,
                200,
                {
                  ok: true,
                  configured: source.configured,
                  mode: source.mode,
                  target_display: source.targetDisplay,
                  host: source.host,
                  ffmpeg_available: Boolean(ffmpegBin),
                  stream_active: Boolean(activeCameraProc && activeCameraProc.exitCode === null),
                  latest_snapshot_present: snapExists,
                  latest_snapshot_relpath: snapExists ? 'ARTIFACTS/latest_chamber_snap.jpg' : null,
                },
                isHead,
              )
              return
            }
            if (req.method !== 'POST') {
              sendMethodNotAllowed(res, 'GET, HEAD, POST')
              return
            }
            try {
              const body = await readJsonBody(req, { maxBytes: MAX_JSON_BODY_BYTES, allowEmpty: false })
              const envPath = resolveCameraEnvPath(config)
              if (body.action === 'clear') {
                stopActiveCameraProc()
                writeEnvFileAtomic(envPath, {
                  RWC_CAMERA_URL: null,
                  RWC_BAMBU_HOST: null,
                  RWC_BAMBU_ACCESS_CODE: null,
                })
                sendJson(res, 200, { ok: true, configured: false, mode: 'unconfigured', target_display: null })
                return
              }
              const mode = typeof body.mode === 'string' ? body.mode.trim() : 'bambu_rtsps_322'
              if (mode === 'custom_rtsp') {
                const validatedUrl = validateCameraUrl(body.camera_url)
                if (!validatedUrl) {
                  throw new HttpRequestError(400, 'invalid-camera-url', 'camera_url must be a valid rtsp://, rtsps://, http://, or https:// URL')
                }
                stopActiveCameraProc()
                writeEnvFileAtomic(envPath, { RWC_CAMERA_URL: validatedUrl })
                sendJson(res, 200, {
                  ok: true,
                  configured: true,
                  mode: 'custom_rtsp',
                  target_display: maskCameraUrlDisplay(validatedUrl),
                })
                return
              }
              if (mode !== 'bambu_rtsps_322') {
                throw new HttpRequestError(400, 'invalid-camera-mode', 'mode must be bambu_rtsps_322 or custom_rtsp')
              }
              const host = validateCameraHost(body.host)
              if (!host) {
                throw new HttpRequestError(400, 'invalid-printer-host', 'host must be a valid LAN IP address or hostname (e.g. 192.168.1.42)')
              }
              const code = validateCameraAccessCode(body.access_code)
              if (!code) {
                throw new HttpRequestError(400, 'invalid-access-code', 'access_code must be 4-32 non-whitespace characters from the printer screen')
              }
              stopActiveCameraProc()
              writeEnvFileAtomic(envPath, {
                RWC_BAMBU_HOST: host,
                RWC_BAMBU_ACCESS_CODE: code,
                RWC_CAMERA_URL: null,
              })
              sendJson(res, 200, {
                ok: true,
                configured: true,
                mode: 'bambu_rtsps_322',
                host,
                target_display: `rtsps://${host}:322/streaming/live/1`,
              })
            } catch (err) {
              if (err instanceof HttpRequestError) {
                if (err.status === 413) res.setHeader('connection', 'close')
                sendJson(res, err.status, { ok: false, code: err.code, message: err.message })
                return
              }
              sendJson(res, 500, { ok: false, code: 'camera-config-failed', message: 'unable to save printer camera configuration' })
            }
          },
        }),
      `rwc: GET/POST ${RWC_PRINTER_CAMERA_CONFIG_PATH}`,
    )

    webCtx.effect(
      () =>
        webCtx.webServer.register({
          kind: 'exact',
          path: RWC_PRINTER_CAMERA_STREAM_PATH,
          auth: 'required',
          handler: (req, res, peer) => {
            const isHead = req.method === 'HEAD'
            const role = resolveRwcRole(peer)
            if (!hasRwcScope(role, 'camera')) {
              sendJson(res, 403, { ok: false, code: 'forbidden', message: 'operator or owner access required' }, isHead)
              return
            }
            if (req.method !== 'GET') {
              sendMethodNotAllowed(res, 'GET')
              return
            }
            const source = resolveCameraSource(config)
            if (!source.configured) {
              sendJson(res, 503, {
                ok: false,
                code: 'camera-not-configured',
                message: 'Printer camera is not configured. Enter Printer LAN IP + Access Code (with P2S LAN Only Liveview ON) or a custom RTSP URL.',
              })
              return
            }
            const ffmpegBin = resolveFfmpegBin()
            if (!ffmpegBin) {
              sendJson(res, 503, { ok: false, code: 'ffmpeg-not-found', message: 'ffmpeg binary not installed on host' })
              return
            }

            stopActiveCameraProc()
            const args = [
              ...buildFfmpegInputArgs(source.url),
              '-an',
              '-vf',
              "scale='min(1280,iw)':-2",
              '-r',
              '8',
              '-q:v',
              '6',
              '-f',
              'mpjpeg',
              '-boundary_tag',
              'ffmpeg',
              'pipe:1',
            ]
            const proc = spawn(ffmpegBin, args, {
              stdio: ['ignore', 'pipe', 'pipe'],
              shell: false,
            })
            activeCameraProc = proc

            let headersSent = false
            let settled = false
            let stderrBuf = ''
            const preChunks = []
            let preBytes = 0

            const cleanup = () => {
              if (handshakeTimer) clearTimeout(handshakeTimer)
              if (activeCameraProc === proc) {
                stopActiveCameraProc()
              } else {
                try {
                  if (!proc.killed) proc.kill('SIGTERM')
                } catch {}
              }
            }

            const failBeforeHeaders = (status, code, msg) => {
              if (settled || headersSent) return
              settled = true
              cleanup()
              if (!res.writableEnded) {
                sendJson(res, status, { ok: false, code, message: msg })
              }
            }

            const handshakeTimer = setTimeout(() => {
              failBeforeHeaders(
                502,
                'camera-stream-timeout',
                `Camera stream handshake timed out (${source.targetDisplay}). Confirm P2S LAN Only Liveview is ON and reachable over LAN or Tailscale.`,
              )
            }, CAMERA_STREAM_HANDSHAKE_MS)
            handshakeTimer.unref?.()

            activeCameraMaxTimer = setTimeout(() => {
              cleanup()
              if (!res.writableEnded) {
                try { res.end() } catch {}
              }
            }, CAMERA_STREAM_MAX_DURATION_MS)
            activeCameraMaxTimer.unref?.()

            proc.stderr.on('data', (chunk) => {
              if (stderrBuf.length < 1024) stderrBuf += chunk.toString('utf8')
            })

            proc.on('error', (err) => {
              failBeforeHeaders(502, 'camera-spawn-failed', redactCameraError(err.message, source.secretHints))
            })

            proc.stdout.on('data', (chunk) => {
              if (settled && !headersSent) return
              if (!headersSent) {
                preChunks.push(chunk)
                preBytes += chunk.length
                const combined = Buffer.concat(preChunks, preBytes)
                const hasJpegSoi = combined.indexOf(Buffer.from([0xff, 0xd8])) !== -1
                if (!hasJpegSoi && preBytes < 65536) return
                clearTimeout(handshakeTimer)
                headersSent = true
                settled = true
                res.statusCode = 200
                res.setHeader('content-type', 'multipart/x-mixed-replace; boundary=ffmpeg')
                res.setHeader('cache-control', 'no-store, no-cache, must-revalidate')
                res.setHeader('pragma', 'no-cache')
                res.setHeader('x-content-type-options', 'nosniff')
                res.write(combined)
                return
              }
              if (!res.writableEnded) {
                res.write(chunk)
              }
            })

            proc.on('close', (code) => {
              if (!headersSent) {
                const detail = stderrBuf.trim()
                  ? redactCameraError(stderrBuf, source.secretHints)
                  : `Camera stream exited (code=${code ?? 'signal'}) before first frame`
                failBeforeHeaders(502, 'camera-stream-failed', detail)
                return
              }
              if (activeCameraProc === proc) stopActiveCameraProc()
              if (!res.writableEnded) {
                try { res.end() } catch {}
              }
            })

            req.on('close', cleanup)
            res.on('close', cleanup)
          },
        }),
      `rwc: GET ${RWC_PRINTER_CAMERA_STREAM_PATH}`,
    )

    webCtx.effect(
      () =>
        webCtx.webServer.register({
          kind: 'exact',
          path: RWC_PRINTER_CAMERA_SNAPSHOT_PATH,
          auth: 'required',
          handler: async (req, res, peer) => {
            const isHead = req.method === 'HEAD'
            const role = resolveRwcRole(peer)
            if (!hasRwcScope(role, 'camera')) {
              sendJson(res, 403, { ok: false, code: 'forbidden', message: 'operator or owner access required' }, isHead)
              return
            }
            if (req.method !== 'GET' && req.method !== 'POST') {
              sendMethodNotAllowed(res, 'GET, POST')
              return
            }
            const source = resolveCameraSource(config)
            if (!source.configured) {
              sendJson(res, 503, {
                ok: false,
                code: 'camera-not-configured',
                message: 'Printer camera is not configured. Save Printer LAN IP + Access Code first.',
              })
              return
            }
            const ffmpegBin = resolveFfmpegBin()
            if (!ffmpegBin) {
              sendJson(res, 503, { ok: false, code: 'ffmpeg-not-found', message: 'ffmpeg binary not installed on host' })
              return
            }

            const args = [
              ...buildFfmpegInputArgs(source.url),
              '-an',
              '-frames:v',
              '1',
              '-vf',
              "scale='min(1280,iw)':-2",
              '-q:v',
              '3',
              '-f',
              'image2',
              '-vcodec',
              'mjpeg',
              'pipe:1',
            ]

            try {
              const jpegBuf = await new Promise((resolve, reject) => {
                const proc = spawn(ffmpegBin, args, {
                  stdio: ['ignore', 'pipe', 'pipe'],
                  shell: false,
                })
                const chunks = []
                let total = 0
                let stderr = ''
                let done = false

                const finishErr = (msg) => {
                  if (done) return
                  done = true
                  clearTimeout(timer)
                  try { if (!proc.killed) proc.kill('SIGKILL') } catch {}
                  reject(new Error(msg))
                }

                const timer = setTimeout(() => {
                  finishErr(`Snapshot timed out (${source.targetDisplay}). Confirm P2S LAN Only Liveview is ON and reachable.`)
                }, CAMERA_SNAPSHOT_TIMEOUT_MS)
                timer.unref?.()

                proc.stderr.on('data', (c) => {
                  if (stderr.length < 1024) stderr += c.toString('utf8')
                })
                proc.stdout.on('data', (c) => {
                  total += c.length
                  if (total > MAX_CAMERA_SNAPSHOT_BYTES) {
                    finishErr('Snapshot exceeded 8 MB safety cap')
                    return
                  }
                  chunks.push(c)
                })
                proc.on('error', (err) => finishErr(redactCameraError(err.message, source.secretHints)))
                proc.on('close', (code) => {
                  if (done) return
                  done = true
                  clearTimeout(timer)
                  const buf = Buffer.concat(chunks, total)
                  if (code !== 0 || buf.length < 4 || buf[0] !== 0xff || buf[1] !== 0xd8) {
                    reject(new Error(stderr.trim() ? redactCameraError(stderr, source.secretHints) : `Snapshot capture failed (rc=${code})`))
                    return
                  }
                  resolve(buf)
                })
              })

              const artifactRel = saveLatestChamberSnapshot(runtimeDir, jpegBuf)
              const sha256 = createHash('sha256').update(jpegBuf).digest('hex')
              const capturedAt = new Date().toISOString()
              const urlObj = new URL(req.url || RWC_PRINTER_CAMERA_SNAPSHOT_PATH, 'http://127.0.0.1')
              const wantJson = req.method === 'POST'
                || urlObj.searchParams.get('format') === 'json'
                || String(req.headers.accept || '').includes('application/json')

              if (wantJson) {
                sendJson(res, 200, {
                  ok: true,
                  bytes: jpegBuf.length,
                  sha256,
                  captured_at: capturedAt,
                  target_display: source.targetDisplay,
                  artifact_relpath: artifactRel,
                  data_url: `data:image/jpeg;base64,${jpegBuf.toString('base64')}`,
                })
                return
              }
              res.statusCode = 200
              res.setHeader('content-type', 'image/jpeg')
              res.setHeader('content-length', String(jpegBuf.length))
              res.setHeader('cache-control', 'no-store')
              res.setHeader('x-content-type-options', 'nosniff')
              res.end(jpegBuf)
            } catch (err) {
              sendJson(res, 502, {
                ok: false,
                code: 'camera-snapshot-failed',
                message: err instanceof Error ? err.message : 'unable to capture chamber snapshot',
              })
            }
          },
        }),
      `rwc: GET/POST ${RWC_PRINTER_CAMERA_SNAPSHOT_PATH}`,
    )

    // Owner-only: 5-mode Fab Mesh adapter catalog for RWC Control workbench.
    webCtx.effect(
      () =>
        webCtx.webServer.register({
          kind: 'exact',
          path: RWC_FAB_ADAPTERS_PATH,
          auth: 'required',
          handler: (req, res, peer) => {
            const isHead = req.method === 'HEAD'
            if (peer?.principal?.kind !== 'owner') {
              sendJson(res, 403, { ok: false, code: 'forbidden', message: 'owner access required' }, isHead)
              return
            }
            if (req.method !== 'GET' && !isHead) {
              sendMethodNotAllowed(res, 'GET, HEAD')
              return
            }
            try {
              const payload = invokeFabMcpTool(fabMcpScript, runtimeDir, 'fab_list_adapters', {})
              sendJson(res, 200, payload, isHead)
            } catch (err) {
              if (err instanceof HttpRequestError) {
                sendJson(res, err.status, { ok: false, code: err.code, message: err.message }, isHead)
                return
              }
              sendJson(res, 500, { ok: false, code: 'internal-error', message: 'unable to list fab adapters' }, isHead)
            }
          },
        }),
      `rwc: GET ${RWC_FAB_ADAPTERS_PATH}`,
    )

    // Owner-only: zero-spend read-only unified RFQ / DFM / Consolidation quote runner.
    webCtx.effect(
      () =>
        webCtx.webServer.register({
          kind: 'exact',
          path: RWC_FAB_QUOTE_PATH,
          auth: 'required',
          handler: async (req, res, peer) => {
            const isHead = req.method === 'HEAD'
            if (peer?.principal?.kind !== 'owner') {
              sendJson(res, 403, { ok: false, code: 'forbidden', message: 'owner access required' }, isHead)
              return
            }
            if (req.method !== 'POST') {
              sendMethodNotAllowed(res, 'POST')
              return
            }
            try {
              const body = await readJsonBody(req, { maxBytes: MAX_JSON_BODY_BYTES, allowEmpty: false })
              const payload = invokeFabMcpTool(fabMcpScript, runtimeDir, 'fab_quote', body)
              sendJson(res, payload?.ok === false ? 400 : 200, payload)
            } catch (err) {
              if (err instanceof HttpRequestError) {
                if (err.status === 413) res.setHeader('connection', 'close')
                sendJson(res, err.status, { ok: false, code: err.code, message: err.message })
                return
              }
              sendJson(res, 500, { ok: false, code: 'internal-error', message: 'unable to run fab quote' })
            }
          },
        }),
      `rwc: POST ${RWC_FAB_QUOTE_PATH}`,
    )

    // Owner-only: manage local chmod-0600 ~/.rwc-fab.env credentials for Mouser & DigiKey live pricing (never echoes secrets).
    const fabEnvPath = (typeof config?.fabEnvPath === 'string' && config.fabEnvPath.trim())
      ? config.fabEnvPath.trim()
      : (process.env.RWC_FAB_ENV_PATH || path.join(os.homedir(), '.rwc-fab.env'))
    webCtx.effect(
      () =>
        webCtx.webServer.register({
          kind: 'exact',
          path: RWC_FAB_CREDENTIALS_PATH,
          auth: 'required',
          handler: async (req, res, peer) => {
            const isHead = req.method === 'HEAD'
            if (peer?.principal?.kind !== 'owner') {
              sendJson(res, 403, { ok: false, code: 'forbidden', message: 'owner access required' }, isHead)
              return
            }
            const readFabCredState = () => {
              const fileVals = readEnvFileSafe(fabEnvPath)
              const mouser = Boolean((process.env.MOUSER_API_KEY || fileVals.MOUSER_API_KEY || '').trim())
              const dkId = Boolean((process.env.DIGIKEY_CLIENT_ID || fileVals.DIGIKEY_CLIENT_ID || '').trim())
              const dkSec = Boolean((process.env.DIGIKEY_CLIENT_SECRET || fileVals.DIGIKEY_CLIENT_SECRET || '').trim())
              return {
                ok: true,
                mouser_configured: mouser,
                digikey_configured: dkId && dkSec,
                live_ready: mouser || (dkId && dkSec),
              }
            }
            if (req.method === 'GET' || isHead) {
              sendJson(res, 200, readFabCredState(), isHead)
              return
            }
            if (req.method !== 'POST') {
              sendMethodNotAllowed(res, 'GET, HEAD, POST')
              return
            }
            try {
              const body = await readJsonBody(req, { maxBytes: MAX_JSON_BODY_BYTES, allowEmpty: false })
              if (body.action === 'clear') {
                writeEnvFileAtomic(fabEnvPath, {
                  MOUSER_API_KEY: null,
                  DIGIKEY_CLIENT_ID: null,
                  DIGIKEY_CLIENT_SECRET: null,
                })
                sendJson(res, 200, readFabCredState())
                return
              }
              const patch = {}
              for (const [field, envKey] of [
                ['mouser_api_key', 'MOUSER_API_KEY'],
                ['digikey_client_id', 'DIGIKEY_CLIENT_ID'],
                ['digikey_client_secret', 'DIGIKEY_CLIENT_SECRET'],
              ]) {
                if (typeof body[field] === 'string' && body[field].trim()) {
                  const val = body[field].trim()
                  if (/[\r\n\0\s]/.test(val) || val.length > 256) {
                    throw new HttpRequestError(400, 'invalid-credential', `${field} must be a single-line token (<= 256 chars)`)
                  }
                  patch[envKey] = val
                }
              }
              if (Object.keys(patch).length === 0) {
                throw new HttpRequestError(400, 'missing-credentials', 'Provide mouser_api_key or digikey_client_id + digikey_client_secret')
              }
              writeEnvFileAtomic(fabEnvPath, patch)
              sendJson(res, 200, readFabCredState())
            } catch (err) {
              if (err instanceof HttpRequestError) {
                if (err.status === 413) res.setHeader('connection', 'close')
                sendJson(res, err.status, { ok: false, code: err.code, message: err.message })
                return
              }
              sendJson(res, 500, { ok: false, code: 'credentials-save-failed', message: 'unable to save parts API credentials' })
            }
          },
        }),
      `rwc: GET/POST ${RWC_FAB_CREDENTIALS_PATH}`,
    )

    // Owner-only: compile deterministic Node-0 JLCPCB Gerber/Drill/BOM/CPL/KiCad pack (zero spend).
    const node0PcbCompilerScript = resolveNode0PcbCompilerScript(config)
    webCtx.effect(
      () =>
        webCtx.webServer.register({
          kind: 'exact',
          path: RWC_FAB_ORDER_PACK_PATH,
          auth: 'required',
          handler: async (req, res, peer) => {
            const isHead = req.method === 'HEAD'
            if (peer?.principal?.kind !== 'owner') {
              sendJson(res, 403, { ok: false, code: 'forbidden', message: 'owner access required' }, isHead)
              return
            }
            if (req.method !== 'POST') {
              sendMethodNotAllowed(res, 'POST')
              return
            }
            try {
              const body = await readJsonBody(req, { maxBytes: MAX_JSON_BODY_BYTES, allowEmpty: true })
              const preset = typeof body.preset === 'string' && body.preset.trim() ? body.preset.trim() : 'node0_pcb'
              if (preset !== 'node0_pcb') {
                throw new HttpRequestError(400, 'invalid-preset', 'preset must be node0_pcb')
              }
              if (!node0PcbCompilerScript || !existsSync(node0PcbCompilerScript)) {
                throw new HttpRequestError(503, 'compiler-unavailable', 'compile_node0_pcb.py not available on host')
              }
              const rootReal = resolveExistingRuntimeRoot(runtimeDir)
              if (!rootReal) {
                throw new HttpRequestError(400, 'runtime-uninitialized', 'RWC runtime directory is not initialized')
              }
              const orderId = 'JLC-NODE0-V01'
              const packsRoot = path.join(rootReal, 'FAB_PACKS')
              mkdirSync(packsRoot, { recursive: true })
              const packDir = path.join(packsRoot, orderId)
              const out = execFileSync('python3', ['-B', node0PcbCompilerScript, '--out-dir', packDir], {
                encoding: 'utf8',
                timeout: 15000,
                maxBuffer: SUBPROCESS_MAX_BUFFER_BYTES,
                stdio: ['ignore', 'pipe', 'pipe'],
              }).trim()
              const report = safeParseJson(out)
              if (!report || report.ok !== true) {
                throw new HttpRequestError(500, 'compile-failed', 'PCB CAM compiler returned invalid report')
              }
              sendJson(res, 200, {
                ok: true,
                preset,
                order_id: orderId,
                pack_relative_dir: `FAB_PACKS/${orderId}`,
                report: sanitizeDeep(report),
                files: Object.keys(ALLOWED_ORDER_PACK_FILES),
              })
            } catch (err) {
              if (err instanceof HttpRequestError) {
                if (err.status === 413) res.setHeader('connection', 'close')
                sendJson(res, err.status, { ok: false, code: err.code, message: err.message })
                return
              }
              sendJson(res, 500, { ok: false, code: 'order-pack-failed', message: 'unable to compile Node-0 PCB CAM pack' })
            }
          },
        }),
      `rwc: POST ${RWC_FAB_ORDER_PACK_PATH}`,
    )

    // Owner-only: download/preview path-contained artifacts from FAB_PACKS/<order_id>/<file>.
    webCtx.effect(
      () =>
        webCtx.webServer.register({
          kind: 'exact',
          path: RWC_FAB_ORDER_PACK_FILE_PATH,
          auth: 'required',
          handler: (req, res, peer) => {
            const isHead = req.method === 'HEAD'
            if (peer?.principal?.kind !== 'owner') {
              sendJson(res, 403, { ok: false, code: 'forbidden', message: 'owner access required' }, isHead)
              return
            }
            if (req.method !== 'GET' && !isHead) {
              sendMethodNotAllowed(res, 'GET, HEAD')
              return
            }
            try {
              const parsedUrl = new URL(req.url ?? RWC_FAB_ORDER_PACK_FILE_PATH, 'http://localhost')
              const orderId = (parsedUrl.searchParams.get('order_id') ?? '').trim()
              const filename = (parsedUrl.searchParams.get('file') ?? '').trim()
              if (!SAFE_WO_ID_RE.test(orderId)) {
                sendJson(res, 400, { ok: false, code: 'invalid-order-id', message: 'invalid order_id' }, isHead)
                return
              }
              if (!Object.prototype.hasOwnProperty.call(ALLOWED_ORDER_PACK_FILES, filename)) {
                sendJson(res, 400, { ok: false, code: 'invalid-filename', message: 'unsupported order-pack artifact filename' }, isHead)
                return
              }
              const rootReal = resolveExistingRuntimeRoot(runtimeDir)
              if (!rootReal) {
                sendJson(res, 404, { ok: false, code: 'not-found', message: 'runtime unavailable' }, isHead)
                return
              }
              const packDir = path.join(rootReal, 'FAB_PACKS', orderId)
              if (!existsSync(packDir)) {
                sendJson(res, 404, { ok: false, code: 'not-found', message: 'order pack not yet generated' }, isHead)
                return
              }
              const packDirReal = realpathSync(packDir)
              if (!packDirReal.startsWith(path.join(rootReal, 'FAB_PACKS') + path.sep)) {
                sendJson(res, 400, { ok: false, code: 'path-traversal-rejected', message: 'invalid pack directory' }, isHead)
                return
              }
              const target = path.join(packDirReal, filename)
              let st
              try {
                st = lstatSync(target)
              } catch {
                sendJson(res, 404, { ok: false, code: 'not-found', message: 'artifact not found' }, isHead)
                return
              }
              if (!st.isFile() || st.isSymbolicLink() || st.size > MAX_ASSET_BYTES) {
                sendJson(res, 400, { ok: false, code: 'unsafe-artifact', message: 'invalid artifact file' }, isHead)
                return
              }
              const resolved = realpathSync(target)
              if (!resolved.startsWith(packDirReal + path.sep)) {
                sendJson(res, 400, { ok: false, code: 'path-traversal-rejected', message: 'artifact escapes pack dir' }, isHead)
                return
              }
              const meta = ALLOWED_ORDER_PACK_FILES[filename]
              const bytes = readFileSync(resolved)
              res.statusCode = 200
              res.setHeader('content-type', meta.contentType)
              res.setHeader('content-length', String(bytes.byteLength))
              res.setHeader('cache-control', 'no-store')
              res.setHeader('x-content-type-options', 'nosniff')
              if (meta.svgSandbox) {
                res.setHeader('content-security-policy', "default-src 'none'; sandbox")
              }
              if (meta.attachment) {
                res.setHeader('content-disposition', `attachment; filename="${filename}"`)
              }
              res.end(isHead ? undefined : bytes)
            } catch {
              sendJson(res, 500, { ok: false, code: 'internal-error', message: 'unable to read order-pack artifact' }, isHead)
            }
          },
        }),
      `rwc: GET ${RWC_FAB_ORDER_PACK_FILE_PATH}`,
    )

    // Owner-only: RealWorld Router (15 global & local hardware service providers + multi-provider smart routing).
    const routerScript = resolveRealWorldRouterScript(config)
    const routerEnvPath = (typeof config?.routerEnvPath === 'string' && config.routerEnvPath.trim())
      ? config.routerEnvPath.trim()
      : (process.env.RWC_ROUTER_ENV_PATH || path.join(os.homedir(), '.rwc-router.env'))

    const routerSubprocessEnv = () => ({
      ...process.env,
      RWC_ROUTER_ENV_PATH: routerEnvPath,
      RWC_FAB_ENV_PATH: fabEnvPath,
      RWC_RUNTIME_DIR: runtimeDir,
    })

    webCtx.effect(
      () =>
        webCtx.webServer.register({
          kind: 'exact',
          path: RWC_ROUTER_PROVIDERS_PATH,
          auth: 'required',
          handler: (req, res, peer) => {
            const isHead = req.method === 'HEAD'
            if (peer?.principal?.kind !== 'owner') {
              sendJson(res, 403, { ok: false, code: 'forbidden', message: 'owner access required' }, isHead)
              return
            }
            if (req.method !== 'GET' && !isHead) {
              sendMethodNotAllowed(res, 'GET, HEAD')
              return
            }
            if (!routerScript || !existsSync(routerScript)) {
              sendJson(res, 503, { ok: false, code: 'router-unavailable', message: 'realworld-router not found on host' }, isHead)
              return
            }
            try {
              const out = execFileSync('python3', ['-B', routerScript, 'providers'], {
                encoding: 'utf8',
                timeout: 10000,
                maxBuffer: SUBPROCESS_MAX_BUFFER_BYTES,
                env: routerSubprocessEnv(),
                stdio: ['ignore', 'pipe', 'pipe'],
              }).trim()
              const payload = safeParseJson(out)
              if (!payload || payload.ok !== true) {
                sendJson(res, 500, { ok: false, code: 'router-error', message: 'invalid provider catalog output' }, isHead)
                return
              }
              sendJson(res, 200, sanitizeDeep(payload), isHead)
            } catch {
              sendJson(res, 500, { ok: false, code: 'router-error', message: 'unable to query RealWorld Router providers' }, isHead)
            }
          },
        }),
      `rwc: GET ${RWC_ROUTER_PROVIDERS_PATH}`,
    )

    webCtx.effect(
      () =>
        webCtx.webServer.register({
          kind: 'exact',
          path: RWC_ROUTER_ROUTE_PATH,
          auth: 'required',
          handler: async (req, res, peer) => {
            const isHead = req.method === 'HEAD'
            if (peer?.principal?.kind !== 'owner') {
              sendJson(res, 403, { ok: false, code: 'forbidden', message: 'owner access required' }, isHead)
              return
            }
            if (req.method !== 'POST') {
              sendMethodNotAllowed(res, 'POST')
              return
            }
            if (!routerScript || !existsSync(routerScript)) {
              sendJson(res, 503, { ok: false, code: 'router-unavailable', message: 'realworld-router not found on host' })
              return
            }
            try {
              const body = await readJsonBody(req, { maxBytes: MAX_JSON_BODY_BYTES, allowEmpty: false })
              const strat = typeof body.strategy === 'string' && body.strategy.trim() ? body.strategy.trim().toLowerCase() : 'balanced'
              if (!['balanced', 'cheapest', 'fastest', 'local_first'].includes(strat)) {
                throw new HttpRequestError(400, 'invalid-strategy', 'strategy must be balanced, cheapest, fastest, or local_first')
              }
              const out = execFileSync(
                'python3',
                ['-B', routerScript, 'route', '--strategy', strat, '--json', JSON.stringify(body)],
                {
                  encoding: 'utf8',
                  timeout: 15000,
                  maxBuffer: SUBPROCESS_MAX_BUFFER_BYTES,
                  env: routerSubprocessEnv(),
                  stdio: ['ignore', 'pipe', 'pipe'],
                },
              ).trim()
              const payload = safeParseJson(out)
              if (!payload) {
                throw new HttpRequestError(500, 'router-error', 'RealWorld Router returned invalid JSON')
              }
              sendJson(res, payload.code === 'SAFETY_POLICY_BLOCKED' ? 400 : 200, sanitizeDeep(payload))
            } catch (err) {
              if (err instanceof HttpRequestError) {
                if (err.status === 413) res.setHeader('connection', 'close')
                sendJson(res, err.status, { ok: false, code: err.code, message: err.message })
                return
              }
              sendJson(res, 500, { ok: false, code: 'router-error', message: 'RealWorld Router failed to route request' })
            }
          },
        }),
      `rwc: POST ${RWC_ROUTER_ROUTE_PATH}`,
    )

    webCtx.effect(
      () =>
        webCtx.webServer.register({
          kind: 'exact',
          path: RWC_ROUTER_ASSEMBLY_PATH,
          auth: 'required',
          handler: async (req, res, peer) => {
            const isHead = req.method === 'HEAD'
            if (peer?.principal?.kind !== 'owner') {
              sendJson(res, 403, { ok: false, code: 'forbidden', message: 'owner access required' }, isHead)
              return
            }
            if (req.method !== 'POST') {
              sendMethodNotAllowed(res, 'POST')
              return
            }
            if (!routerScript || !existsSync(routerScript)) {
              sendJson(res, 503, { ok: false, code: 'router-unavailable', message: 'realworld-router not found on host' })
              return
            }
            try {
              const body = await readJsonBody(req, { maxBytes: MAX_JSON_BODY_BYTES, allowEmpty: true })
              const strat = typeof body.strategy === 'string' && body.strategy.trim()
                ? body.strategy.trim().toLowerCase()
                : 'balanced'
              if (!['balanced', 'cheapest', 'fastest', 'local_first'].includes(strat)) {
                throw new HttpRequestError(400, 'invalid-strategy', 'strategy must be balanced, cheapest, fastest, or local_first')
              }
              const preset = typeof body.preset === 'string' && body.preset.trim()
                ? body.preset.trim()
                : 'node0_full_kit'
              if (preset !== 'node0_full_kit') {
                throw new HttpRequestError(400, 'invalid-preset', 'preset must be node0_full_kit')
              }
              const cliArgs = ['-B', routerScript, 'plan-assembly', '--preset', preset, '--strategy', strat]
              if (typeof body.destination_country === 'string' && body.destination_country.trim()) {
                const dest = body.destination_country.trim().toUpperCase()
                if (!/^[A-Z]{2}$/.test(dest)) {
                  throw new HttpRequestError(400, 'invalid-destination', 'destination_country must be a 2-letter ISO code')
                }
                cliArgs.push('--destination', dest)
              }
              if (body.consolidate_cn === false) {
                cliArgs.push('--no-consolidate')
              }
              cliArgs.push('--json')
              const out = execFileSync('python3', cliArgs, {
                encoding: 'utf8',
                timeout: 15000,
                maxBuffer: SUBPROCESS_MAX_BUFFER_BYTES,
                env: routerSubprocessEnv(),
                stdio: ['ignore', 'pipe', 'pipe'],
              }).trim()
              const payload = safeParseJson(out)
              if (!payload) {
                throw new HttpRequestError(500, 'router-error', 'RealWorld Router returned invalid assembly JSON')
              }
              sendJson(res, payload.code === 'SAFETY_POLICY_BLOCKED' ? 400 : 200, sanitizeDeep(payload))
            } catch (err) {
              if (err instanceof HttpRequestError) {
                if (err.status === 413) res.setHeader('connection', 'close')
                sendJson(res, err.status, { ok: false, code: err.code, message: err.message })
                return
              }
              sendJson(res, 500, { ok: false, code: 'router-assembly-error', message: 'RealWorld Router failed to plan assembly' })
            }
          },
        }),
      `rwc: POST ${RWC_ROUTER_ASSEMBLY_PATH}`,
    )

    // Physical Truth-Layer CAD Artifacts (True 3D binary STLs + RWAP v1 metadata; owner & operator only, 403 for viewer/guest)
    let physicalArtifactCacheDir = ''
    const physicalArtifactCache = new Map()
    const pcbSvgCache = new Map()

    function ensurePhysicalCacheDir() {
      if (physicalArtifactCacheDir && existsSync(physicalArtifactCacheDir)) {
        try {
          const lst = lstatSync(physicalArtifactCacheDir)
          if (!lst.isSymbolicLink() && lst.isDirectory()) return physicalArtifactCacheDir
        } catch {
          // Recreate below
        }
      }
      const dir = path.join(os.tmpdir(), `rwc-physical-artifacts-${process.pid}-${randomBytes(4).toString('hex')}`)
      mkdirSync(dir, { recursive: false, mode: 0o700 })
      chmodSync(dir, 0o700)
      physicalArtifactCacheDir = dir
      return dir
    }

    webCtx.effect(() => {
      return () => {
        physicalArtifactCache.clear()
        pcbSvgCache.clear()
        if (physicalArtifactCacheDir) {
          try { rmSync(physicalArtifactCacheDir, { recursive: true, force: true }) } catch {}
          physicalArtifactCacheDir = ''
        }
      }
    }, 'rwc: physical-artifact cache cleanup')

    function discoverMill0ArtifactEntries() {
      const compiler = resolveHardwareScript(config, MILL0_COMPILER_REL)
      if (!compiler) return []
      let compMtime = '0'
      try { compMtime = String(statSync(compiler).mtimeMs) } catch {}
      let specMtime = 'none'
      const specFile = resolveHardwareScript(config, MILL0_SPEC_REL)
      if (specFile) {
        try { specMtime = String(statSync(specFile).mtimeMs) } catch {}
      }
      const batchCacheKey = `mill0_parts:${compMtime}:${specMtime}`
      const markerKey = '__group_compiled__:mill0_parts'
      const idListKey = '__mill0_ids__'

      if (physicalArtifactCache.get(markerKey) !== batchCacheKey) {
        const prevIds = physicalArtifactCache.get(idListKey)
        if (Array.isArray(prevIds)) {
          for (const oldId of prevIds) physicalArtifactCache.delete(oldId)
        }
        const cacheRoot = ensurePhysicalCacheDir()
        const outDir = path.join(cacheRoot, 'mill0_parts')
        mkdirSync(outDir, { recursive: true, mode: 0o700 })
        let batchReport = null
        try {
          const out = execFileSync('python3', ['-B', compiler, '--out-dir', outDir], {
            encoding: 'utf8',
            timeout: 25000,
            maxBuffer: SUBPROCESS_MAX_BUFFER_BYTES,
            stdio: ['ignore', 'pipe', 'pipe'],
          }).trim()
          batchReport = safeParseJson(out)
        } catch {
          return []
        }

        const generatedAt = new Date().toISOString().replace(/\.\d{3}Z$/, 'Z')
        const reportItems = Array.isArray(batchReport?.artifacts)
          ? batchReport.artifacts
          : (Array.isArray(batchReport?.parts) ? batchReport.parts : [])

        let stlFiles = []
        try {
          stlFiles = readdirSync(outDir)
            .filter((f) => typeof f === 'string' && f.toLowerCase().endsWith('.stl'))
            .sort()
        } catch {
          stlFiles = []
        }

        const discoveredIds = []
        for (const fname of stlFiles) {
          const stlPath = path.join(outDir, fname)
          let lst
          try {
            lst = lstatSync(stlPath)
          } catch {
            continue
          }
          if (lst.isSymbolicLink() || !lst.isFile() || lst.size > MAX_PHYSICAL_STL_BYTES) continue
          const bytes = readFileSync(stlPath)
          const meta = inspectBinaryStlMetadata(bytes)
          if (!meta) continue

          const matchedItem = reportItems.find((item) => item && item.filename === fname)
          const baseStem = fname.replace(/\.stl$/i, '').toLowerCase().replace(/[^a-z0-9_-]+/g, '_')
          const candidateRawId = typeof matchedItem?.artifact_id === 'string' && SAFE_DYNAMIC_ARTIFACT_ID_RE.test(matchedItem.artifact_id.trim())
            ? matchedItem.artifact_id.trim()
            : (baseStem.startsWith('mill0_') ? baseStem : `mill0_${baseStem}`)
          if (!SAFE_DYNAMIC_ARTIFACT_ID_RE.test(candidateRawId)) continue
          if (PHYSICAL_ARTIFACT_ALLOWLIST.has(candidateRawId)) continue

          const humanTitle = baseStem
            .replace(/^mill0_/, '')
            .split(/[_-]+/)
            .filter(Boolean)
            .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
            .join(' ')
          const displayName = (typeof matchedItem?.display_name === 'string' && matchedItem.display_name.trim())
            ? matchedItem.display_name.trim()
            : `Mill-0 ${humanTitle || 'Part'}`
          const displayNameZh = (typeof matchedItem?.display_name_zh === 'string' && matchedItem.display_name_zh.trim())
            ? matchedItem.display_name_zh.trim()
            : displayName
          const volumeCm3 = typeof matchedItem?.volume_cm3 === 'number' && matchedItem.volume_cm3 > 0
            ? matchedItem.volume_cm3
            : null
          const watertight = typeof matchedItem?.watertight === 'boolean' ? matchedItem.watertight : true

          physicalArtifactCache.set(candidateRawId, {
            cacheKey: batchCacheKey,
            bytes,
            metadata: {
              schema: 'rwap.physical_artifact.v1',
              artifact_id: candidateRawId,
              machine_group: 'mill-0',
              display_name: displayName,
              display_name_zh: displayNameZh,
              representation_class: 'physical_truth',
              is_non_physical_metaphor: false,
              truth_layer: 'stl_3d_cad',
              verification_state: 'DESIGN_CAD',
              sha256: meta.sha256,
              bounds_mm: meta.bounds_mm,
              triangle_count: meta.triangle_count,
              vertex_count: meta.triangle_count * 3,
              watertight,
              ...(volumeCm3 !== null ? { volume_cm3: volumeCm3 } : {}),
              bytes: meta.bytes,
              filename: fname,
              content_type: 'model/stl',
              stl_url: `${RWC_PHYSICAL_ARTIFACT_STL_PATH}?id=${encodeURIComponent(candidateRawId)}`,
              download_url: `${RWC_PHYSICAL_ARTIFACT_STL_PATH}?id=${encodeURIComponent(candidateRawId)}`,
              provenance: {
                source: MILL0_COMPILER_REL,
                generated_at: generatedAt,
                node_id: 'RWC-MILL-0',
                calibration_applied: false,
                work_order_id: null,
                metrology_evidence_sha256: null,
              },
            },
          })
          discoveredIds.push(candidateRawId)
        }
        physicalArtifactCache.set(idListKey, discoveredIds)
        physicalArtifactCache.set(markerKey, batchCacheKey)
      }

      const ids = physicalArtifactCache.get(idListKey)
      if (!Array.isArray(ids)) return []
      const out = []
      for (const id of ids) {
        const entry = physicalArtifactCache.get(id)
        if (entry && entry.cacheKey === batchCacheKey) out.push(entry)
      }
      return out
    }

    function resolveAvailablePcbBoards() {
      const boards = []
      if (node0PcbCompilerScript && existsSync(node0PcbCompilerScript)) {
        boards.push({
          id: 'node0',
          machine_group: 'node-0',
          label: 'Node-0 Mainboard',
          label_zh: 'Node-0 主板',
          svg_url: RWC_FAB_PCB_SVG_PATH,
          default_side: 'top',
          kind: 'gerber_2d',
          views: [
            { id: 'top', label: 'Top (F.Cu)', label_zh: '顶层 Top (F.Cu)' },
            { id: 'bottom', label: 'Bottom (B.Cu)', label_zh: '底层 Bottom (B.Cu)' },
          ],
        })
      }
      const node1Views = []
      for (const viewId of NODE1_2D_VIEW_IDS) {
        const spec = NODE1_2D_VIEW_SPECS[viewId]
        const resolved = resolveHardwareScript(config, spec.svgRel)
        if (resolved) {
          node1Views.push({
            id: spec.id,
            label: spec.label,
            label_zh: spec.label_zh,
            filename: spec.filename,
            kind: spec.kind,
          })
        }
      }
      if (node1Views.length > 0) {
        boards.push({
          id: 'node1',
          machine_group: 'node-1',
          label: 'RWC Industrial Node-1',
          label_zh: 'Node-1 工业节点',
          svg_url: RWC_FAB_PCB_SVG_PATH,
          default_side: node1Views[0].id,
          kind: 'layout_drawing',
          views: node1Views,
        })
      }
      const filament0PcbScript = resolveHardwareScript(config, FILAMENT0_PCB_COMPILER_REL)
      if (filament0PcbScript) {
        boards.push({
          id: 'filament0',
          machine_group: 'filament-0',
          label: 'Filament-0 24V Mainboard',
          label_zh: 'Filament-0 24V 主板',
          svg_url: RWC_FAB_PCB_SVG_PATH,
          default_side: 'top',
          kind: 'gerber_2d',
          views: [
            { id: 'top', label: 'Top (F.Cu)', label_zh: '顶层 Top (F.Cu)' },
            { id: 'bottom', label: 'Bottom (B.Cu)', label_zh: '底层 Bottom (B.Cu)' },
          ],
        })
      }
      return boards
    }

    function resolveCompiledPcbSvg(board, side, forceRefresh = false) {
      if (board === 'node1') {
        if (!Object.prototype.hasOwnProperty.call(NODE1_2D_VIEW_SPECS, side)) return null
        const spec = NODE1_2D_VIEW_SPECS[side]
        const svgPath = resolveHardwareScript(config, spec.svgRel)
        if (!svgPath) return { unavailable: true }
        let lst
        try {
          lst = lstatSync(svgPath)
        } catch {
          return { compileError: true }
        }
        if (lst.isSymbolicLink() || !lst.isFile() || lst.size === 0 || lst.size > MAX_ASSET_BYTES) {
          return { compileError: true }
        }
        const cacheKey = `node1:${side}:${lst.mtimeMs}:${lst.size}`
        const cached = pcbSvgCache.get(`node1:${side}`)
        if (!forceRefresh && cached && cached.cacheKey === cacheKey) {
          return cached.entry
        }
        let bytes
        try {
          bytes = readFileSync(svgPath)
        } catch {
          return { compileError: true }
        }
        if (!bytes.toString('utf8', 0, Math.min(bytes.byteLength, 512)).includes('<svg')) {
          return { compileError: true }
        }
        const sha256 = createHash('sha256').update(bytes).digest('hex')
        const entry = {
          bytes,
          sha256,
          filename: spec.filename,
          board: 'node1',
          side: spec.id,
          label: 'RWC Industrial Node-1',
          label_zh: 'Node-1 工业节点',
          view_label: spec.label,
          view_label_zh: spec.label_zh,
          kind: spec.kind,
          subtitle: spec.subtitle,
          subtitle_zh: spec.subtitle_zh,
          report: {
            node_id: 'RWC-NODE-1',
            revision: 'Rev A',
            source: spec.svgRel,
            kind: spec.kind,
            board_mm: { ...spec.board_mm },
            dfm: null,
          },
        }
        pcbSvgCache.set(`node1:${side}`, { cacheKey, entry })
        return entry
      }

      let compiler = ''
      let label = ''
      let labelZh = ''
      if (board === 'node0') {
        compiler = node0PcbCompilerScript && existsSync(node0PcbCompilerScript) ? node0PcbCompilerScript : ''
        label = 'Node-0 Mainboard'
        labelZh = 'Node-0 主板'
      } else if (board === 'filament0') {
        compiler = resolveHardwareScript(config, FILAMENT0_PCB_COMPILER_REL)
        label = 'Filament-0 24V Mainboard'
        labelZh = 'Filament-0 24V 主板'
      } else {
        return null
      }
      if (!compiler) return { unavailable: true }

      let compMtime = '0'
      try { compMtime = String(statSync(compiler).mtimeMs) } catch {}
      const cacheKey = `${board}:${compMtime}`
      const cached = pcbSvgCache.get(board)
      if (!forceRefresh && cached && cached.cacheKey === cacheKey) {
        const sideEntry = cached.sides[side]
        if (sideEntry) return { ...sideEntry, board, side, label, label_zh: labelZh, report: cached.report }
      }

      const cacheRoot = ensurePhysicalCacheDir()
      const outDir = path.join(cacheRoot, 'pcb_svg', board)
      mkdirSync(outDir, { recursive: true, mode: 0o700 })
      let report = null
      try {
        const out = execFileSync('python3', ['-B', compiler, '--out-dir', outDir], {
          encoding: 'utf8',
          timeout: 20000,
          maxBuffer: SUBPROCESS_MAX_BUFFER_BYTES,
          stdio: ['ignore', 'pipe', 'pipe'],
        }).trim()
        report = safeParseJson(out)
      } catch {
        return { compileError: true }
      }

      const readSideSvg = (sideKey) => {
        const preferred = sideKey === 'bottom' ? 'preview_bottom.svg' : 'preview_top.svg'
        let targetPath = path.join(outDir, preferred)
        if (!existsSync(targetPath)) {
          try {
            const match = readdirSync(outDir).find(
              (f) => typeof f === 'string' && f.toLowerCase().endsWith('.svg') && f.toLowerCase().includes(sideKey)
            )
            if (match) targetPath = path.join(outDir, match)
          } catch {}
        }
        if (!existsSync(targetPath)) return null
        let lst
        try { lst = lstatSync(targetPath) } catch { return null }
        if (lst.isSymbolicLink() || !lst.isFile() || lst.size > MAX_ASSET_BYTES) return null
        const bytes = readFileSync(targetPath)
        const sha256 = createHash('sha256').update(bytes).digest('hex')
        return { bytes, sha256, filename: path.basename(targetPath) }
      }

      const sides = {
        top: readSideSvg('top'),
        bottom: readSideSvg('bottom'),
      }
      if (!sides.top && !sides.bottom) return { compileError: true }
      const sanitizedReport = report ? sanitizeDeep(report) : null
      pcbSvgCache.set(board, { cacheKey, sides, report: sanitizedReport })
      const picked = sides[side] || sides.top || sides.bottom
      return { ...picked, board, side, label, label_zh: labelZh, report: sanitizedReport }
    }

    function resolvePhysicalArtifactEntry(artifactId) {
      if (!PHYSICAL_ARTIFACT_ALLOWLIST.has(artifactId)) {
        if (SAFE_DYNAMIC_ARTIFACT_ID_RE.test(artifactId)) {
          const millEntries = discoverMill0ArtifactEntries()
          const matched = millEntries.find((e) => e?.metadata?.artifact_id === artifactId)
          if (matched) return matched
        }
        return null
      }

      if (artifactId === 'node0_enclosure') {
        const compiler = resolveNode0CompilerScript(config)
        if (!compiler || !existsSync(compiler)) return null
        const rootReal = resolveExistingRuntimeRoot(runtimeDir)
        let calPath = ''
        let calMtime = 'none'
        if (rootReal) {
          const candidateCal = path.join(rootReal, 'PRINTER_CALIBRATION.json')
          if (existsSync(candidateCal)) {
            try {
              const clst = lstatSync(candidateCal)
              if (!clst.isSymbolicLink() && clst.isFile()) {
                calPath = candidateCal
                calMtime = String(clst.mtimeMs)
              }
            } catch {
              // Ignore unreadable calibration file
            }
          }
        }
        let compMtime = '0'
        try { compMtime = String(statSync(compiler).mtimeMs) } catch {}
        const cacheKey = `node0:${compMtime}:${calMtime}`
        const cached = physicalArtifactCache.get(artifactId)
        if (cached && cached.cacheKey === cacheKey) return cached

        const cacheRoot = ensurePhysicalCacheDir()
        const outDir = path.join(cacheRoot, 'node0_enclosure')
        mkdirSync(outDir, { recursive: true, mode: 0o700 })
        const compileArgs = ['-B', compiler, '--out-dir', outDir]
        if (calPath) compileArgs.push('--calibration-file', calPath)
        let report = null
        try {
          const out = execFileSync('python3', compileArgs, {
            encoding: 'utf8',
            timeout: 20000,
            maxBuffer: SUBPROCESS_MAX_BUFFER_BYTES,
            stdio: ['ignore', 'pipe', 'pipe'],
          }).trim()
          report = safeParseJson(out)
        } catch {
          return null
        }
        const stlPath = path.join(outDir, 'rwc_node0_enclosure.stl')
        if (!existsSync(stlPath)) return null
        const lst = lstatSync(stlPath)
        if (lst.isSymbolicLink() || !lst.isFile() || lst.size > MAX_PHYSICAL_STL_BYTES) return null
        const bytes = readFileSync(stlPath)
        const meta = inspectBinaryStlMetadata(bytes)
        if (!meta) return null

        const generatedAt = new Date().toISOString().replace(/\.\d{3}Z$/, 'Z')
        const entry = {
          cacheKey,
          bytes,
          metadata: {
            schema: 'rwap.physical_artifact.v1',
            artifact_id: 'node0_enclosure',
            machine_group: 'node-0',
            display_name: 'Node-0 Enclosure',
            display_name_zh: 'Node-0 外壳',
            representation_class: 'physical_truth',
            is_non_physical_metaphor: false,
            truth_layer: 'stl_3d_cad',
            verification_state: 'DESIGN_CAD',
            sha256: meta.sha256,
            bounds_mm: meta.bounds_mm,
            triangle_count: meta.triangle_count,
            vertex_count: meta.triangle_count * 3,
            watertight: Boolean(report?.mesh?.watertight),
            ...(typeof report?.mesh?.volume_cm3 === 'number' && report.mesh.volume_cm3 > 0 ? { volume_cm3: report.mesh.volume_cm3 } : {}),
            bytes: meta.bytes,
            filename: 'rwc_node0_enclosure.stl',
            content_type: 'model/stl',
            stl_url: `${RWC_PHYSICAL_ARTIFACT_STL_PATH}?id=node0_enclosure`,
            download_url: `${RWC_PHYSICAL_ARTIFACT_STL_PATH}?id=node0_enclosure`,
            provenance: {
              source: 'hardware/node-0/compile_node0_enclosure.py',
              generated_at: generatedAt,
              node_id: 'RWC-NODE-0',
              calibration_applied: Boolean(report?.calibration?.calibrated),
              work_order_id: null,
              metrology_evidence_sha256: null,
            },
          },
        }
        physicalArtifactCache.set(artifactId, entry)
        return entry
      }

      if (artifactId === 'dovetail_block') {
        const dockStl = resolveOrganCompilerStl(config, 'so101_wrist_dock.stl')
        const couponStl = dockStl ? '' : resolveOrganCompilerStl(config, 'so101_fit_coupon.stl')
        const srcStl = dockStl || couponStl
        if (!srcStl) return null
        let srcStat
        try {
          srcStat = statSync(srcStl)
        } catch {
          return null
        }
        const cacheKey = `dovetail:${path.basename(srcStl)}:${srcStat.mtimeMs}:${srcStat.size}`
        const cached = physicalArtifactCache.get(artifactId)
        if (cached && cached.cacheKey === cacheKey) return cached

        const bytes = readFileSync(srcStl)
        const meta = inspectBinaryStlMetadata(bytes)
        if (!meta) return null

        const cacheRoot = ensurePhysicalCacheDir()
        const cachedPath = path.join(cacheRoot, 'rwc_dovetail_block.stl')
        writeFileSync(cachedPath, bytes, { mode: 0o600 })
        chmodSync(cachedPath, 0o600)

        const generatedAt = new Date().toISOString().replace(/\.\d{3}Z$/, 'Z')
        const entry = {
          cacheKey,
          bytes,
          metadata: {
            schema: 'rwap.physical_artifact.v1',
            artifact_id: 'dovetail_block',
            machine_group: 'organs',
            display_name: 'Dovetail Organ Block',
            display_name_zh: '燕尾器官块',
            representation_class: 'physical_truth',
            is_non_physical_metaphor: false,
            truth_layer: 'stl_3d_cad',
            verification_state: 'DESIGN_CAD',
            sha256: meta.sha256,
            bounds_mm: meta.bounds_mm,
            triangle_count: meta.triangle_count,
            vertex_count: meta.triangle_count * 3,
            watertight: true,
            bytes: meta.bytes,
            filename: 'rwc_dovetail_block.stl',
            content_type: 'model/stl',
            stl_url: `${RWC_PHYSICAL_ARTIFACT_STL_PATH}?id=dovetail_block`,
            download_url: `${RWC_PHYSICAL_ARTIFACT_STL_PATH}?id=dovetail_block`,
            provenance: {
              source: `hardware/organ-compiler/stl/${path.basename(srcStl)}`,
              generated_at: generatedAt,
              calibration_applied: false,
              work_order_id: null,
              metrology_evidence_sha256: null,
            },
          },
        }
        physicalArtifactCache.set(artifactId, entry)
        return entry
      }

      if (Object.prototype.hasOwnProperty.call(AUTO_DISCOVERED_STL_SPECS, artifactId)) {
        const spec = AUTO_DISCOVERED_STL_SPECS[artifactId]
        const compiler = resolveHardwareScript(config, spec.compilerRel)
        if (!compiler) return null

        let compMtime = '0'
        try { compMtime = String(statSync(compiler).mtimeMs) } catch {}
        let specMtime = 'none'
        if (spec.specRel) {
          const specFile = resolveHardwareScript(config, spec.specRel)
          if (specFile) {
            try { specMtime = String(statSync(specFile).mtimeMs) } catch {}
          }
        }
        const batchCacheKey = `${spec.group}:${compMtime}:${specMtime}`
        const cached = physicalArtifactCache.get(artifactId)
        if (cached && cached.cacheKey === batchCacheKey) return cached

        const cacheRoot = ensurePhysicalCacheDir()
        const outDir = path.join(cacheRoot, spec.group)
        mkdirSync(outDir, { recursive: true, mode: 0o700 })

        // Compile the group once if the output STL is absent or compiler/spec mtime changed.
        const groupMarkerKey = `__group_compiled__:${spec.group}`
        if (physicalArtifactCache.get(groupMarkerKey) !== batchCacheKey) {
          const compileArgs = ['-B', compiler, '--out-dir', outDir]
          if (Array.isArray(spec.extraArgs)) compileArgs.push(...spec.extraArgs)
          let batchReport = null
          try {
            const out = execFileSync('python3', compileArgs, {
              encoding: 'utf8',
              timeout: 25000,
              maxBuffer: SUBPROCESS_MAX_BUFFER_BYTES,
              stdio: ['ignore', 'pipe', 'pipe'],
            }).trim()
            batchReport = safeParseJson(out)
          } catch {
            return null
          }

          const generatedAt = new Date().toISOString().replace(/\.\d{3}Z$/, 'Z')
          const reportItems = Array.isArray(batchReport?.artifacts)
            ? batchReport.artifacts
            : (Array.isArray(batchReport?.parts) ? batchReport.parts : [])

          for (const [candidateId, candidateSpec] of Object.entries(AUTO_DISCOVERED_STL_SPECS)) {
            if (candidateSpec.group !== spec.group) continue
            const stlPath = path.join(outDir, candidateSpec.filename)
            if (!existsSync(stlPath)) continue
            let lst
            try {
              lst = lstatSync(stlPath)
            } catch {
              continue
            }
            if (lst.isSymbolicLink() || !lst.isFile() || lst.size > MAX_PHYSICAL_STL_BYTES) continue
            const bytes = readFileSync(stlPath)
            const meta = inspectBinaryStlMetadata(bytes)
            if (!meta) continue

            const matchedItem = reportItems.find(
              (item) => item && (item.filename === candidateSpec.filename || item.artifact_id === candidateId)
            )
            const volumeCm3 = typeof matchedItem?.volume_cm3 === 'number' && matchedItem.volume_cm3 > 0
              ? matchedItem.volume_cm3
              : (typeof batchReport?.mesh?.volume_cm3 === 'number' && batchReport.mesh.volume_cm3 > 0
                ? batchReport.mesh.volume_cm3
                : null)
            const watertight = typeof matchedItem?.watertight === 'boolean'
              ? matchedItem.watertight
              : (typeof batchReport?.mesh?.watertight === 'boolean' ? batchReport.mesh.watertight : true)

            physicalArtifactCache.set(candidateId, {
              cacheKey: batchCacheKey,
              bytes,
              metadata: {
                schema: 'rwap.physical_artifact.v1',
                artifact_id: candidateId,
                machine_group: candidateSpec.machine_group || 'node-0',
                display_name: candidateSpec.display_name,
                display_name_zh: candidateSpec.display_name_zh,
                representation_class: 'physical_truth',
                is_non_physical_metaphor: false,
                truth_layer: 'stl_3d_cad',
                verification_state: 'DESIGN_CAD',
                sha256: meta.sha256,
                bounds_mm: meta.bounds_mm,
                triangle_count: meta.triangle_count,
                vertex_count: meta.triangle_count * 3,
                watertight,
                ...(volumeCm3 !== null ? { volume_cm3: volumeCm3 } : {}),
                bytes: meta.bytes,
                filename: candidateSpec.filename,
                content_type: 'model/stl',
                stl_url: `${RWC_PHYSICAL_ARTIFACT_STL_PATH}?id=${encodeURIComponent(candidateId)}`,
                download_url: `${RWC_PHYSICAL_ARTIFACT_STL_PATH}?id=${encodeURIComponent(candidateId)}`,
                provenance: {
                  source: candidateSpec.compilerRel,
                  generated_at: generatedAt,
                  node_id: candidateSpec.node_id,
                  calibration_applied: false,
                  work_order_id: null,
                  metrology_evidence_sha256: null,
                },
              },
            })
          }
          physicalArtifactCache.set(groupMarkerKey, batchCacheKey)
        }
        const populated = physicalArtifactCache.get(artifactId)
        return populated && populated.cacheKey === batchCacheKey ? populated : null
      }

      if (Object.prototype.hasOwnProperty.call(STATIC_STL_ARTIFACT_SPECS, artifactId)) {
        const spec = STATIC_STL_ARTIFACT_SPECS[artifactId]
        const srcStl = resolveHardwareScript(config, spec.stlRel)
        if (!srcStl) return null
        let lst
        try {
          lst = lstatSync(srcStl)
        } catch {
          return null
        }
        if (lst.isSymbolicLink() || !lst.isFile() || lst.size < 84 || lst.size > MAX_PHYSICAL_STL_BYTES) {
          return null
        }
        const cacheKey = `static:${artifactId}:${lst.mtimeMs}:${lst.size}`
        const cached = physicalArtifactCache.get(artifactId)
        if (cached && cached.cacheKey === cacheKey) return cached

        let bytes
        try {
          bytes = readFileSync(srcStl)
        } catch {
          return null
        }
        const meta = inspectBinaryStlMetadata(bytes)
        if (!meta) return null

        const generatedAt = new Date().toISOString().replace(/\.\d{3}Z$/, 'Z')
        const entry = {
          cacheKey,
          bytes,
          metadata: {
            schema: 'rwap.physical_artifact.v1',
            artifact_id: artifactId,
            machine_group: spec.machine_group,
            display_name: spec.display_name,
            display_name_zh: spec.display_name_zh,
            representation_class: 'physical_truth',
            is_non_physical_metaphor: false,
            truth_layer: 'stl_3d_cad',
            verification_state: 'DESIGN_CAD',
            sha256: meta.sha256,
            bounds_mm: meta.bounds_mm,
            triangle_count: meta.triangle_count,
            vertex_count: meta.triangle_count * 3,
            watertight: true,
            bytes: meta.bytes,
            filename: spec.filename,
            content_type: 'model/stl',
            stl_url: `${RWC_PHYSICAL_ARTIFACT_STL_PATH}?id=${encodeURIComponent(artifactId)}`,
            download_url: `${RWC_PHYSICAL_ARTIFACT_STL_PATH}?id=${encodeURIComponent(artifactId)}`,
            provenance: {
              source: spec.stlRel,
              generated_at: generatedAt,
              node_id: spec.node_id,
              calibration_applied: false,
              work_order_id: null,
              metrology_evidence_sha256: null,
            },
          },
        }
        physicalArtifactCache.set(artifactId, entry)
        return entry
      }

      return null
    }

    webCtx.effect(
      () =>
        webCtx.webServer.register({
          kind: 'exact',
          path: RWC_PHYSICAL_ARTIFACTS_PATH,
          auth: 'required',
          handler: (req, res, peer) => {
            const isHead = req.method === 'HEAD'
            const role = resolveRwcRole(peer)
            if (!hasRwcScope(role, 'operations')) {
              sendJson(res, 403, { ok: false, code: 'forbidden', message: 'operator or owner access required' }, isHead)
              return
            }
            if (req.method !== 'GET' && !isHead) {
              sendMethodNotAllowed(res, 'GET, HEAD')
              return
            }
            const artifacts = []
            for (const id of PHYSICAL_ARTIFACT_IDS) {
              const entry = resolvePhysicalArtifactEntry(id)
              if (entry) artifacts.push(entry.metadata)
            }
            for (const millEntry of discoverMill0ArtifactEntries()) {
              if (millEntry && millEntry.metadata) artifacts.push(millEntry.metadata)
            }
            sendJson(res, 200, {
              ok: true,
              schema: 'rwap.catalog.v1',
              generated_at: new Date().toISOString().replace(/\.\d{3}Z$/, 'Z'),
              artifacts,
              pcb_boards: resolveAvailablePcbBoards(),
            }, isHead)
          },
        }),
      `rwc: GET ${RWC_PHYSICAL_ARTIFACTS_PATH}`,
    )

    webCtx.effect(
      () =>
        webCtx.webServer.register({
          kind: 'exact',
          path: RWC_FAB_PCB_SVG_PATH,
          auth: 'required',
          handler: (req, res, peer) => {
            const isHead = req.method === 'HEAD'
            const role = resolveRwcRole(peer)
            if (!hasRwcScope(role, 'operations')) {
              sendJson(res, 403, { ok: false, code: 'forbidden', message: 'operator or owner access required' }, isHead)
              return
            }
            if (req.method !== 'GET' && !isHead) {
              sendMethodNotAllowed(res, 'GET, HEAD')
              return
            }
            const parsedUrl = new URL(req.url ?? RWC_FAB_PCB_SVG_PATH, 'http://localhost')
            const board = (parsedUrl.searchParams.get('board') || 'node0').trim().toLowerCase()
            const rawSide = parsedUrl.searchParams.get('side')
            const defaultSide = board === 'node1' ? 'floorplan' : 'top'
            const side = rawSide === null || rawSide.trim() === '' ? defaultSide : rawSide.trim().toLowerCase()
            const format = (parsedUrl.searchParams.get('format') || 'svg').trim().toLowerCase()
            const refresh = parsedUrl.searchParams.get('refresh') === '1'
            if (board !== 'node0' && board !== 'node1' && board !== 'filament0') {
              sendJson(res, 400, { ok: false, code: 'invalid-board', message: 'board must be node0, node1, or filament0' }, isHead)
              return
            }
            if (board === 'node1') {
              if (!Object.prototype.hasOwnProperty.call(NODE1_2D_VIEW_SPECS, side)) {
                sendJson(res, 400, { ok: false, code: 'invalid-side', message: `side for node1 must be one of: ${NODE1_2D_VIEW_IDS.join(', ')}` }, isHead)
                return
              }
            } else if (side !== 'top' && side !== 'bottom') {
              sendJson(res, 400, { ok: false, code: 'invalid-side', message: 'side must be top or bottom' }, isHead)
              return
            }
            const compiled = resolveCompiledPcbSvg(board, side, refresh)
            if (!compiled || compiled.unavailable) {
              sendJson(res, 404, { ok: false, code: 'BOARD_UNAVAILABLE', message: `PCB/layout view for "${board}" is not available on host` }, isHead)
              return
            }
            if (compiled.compileError || !compiled.bytes) {
              sendJson(res, 500, { ok: false, code: 'pcb-compile-failed', message: `Unable to load 2D SVG for "${board}"` }, isHead)
              return
            }
            if (format === 'json') {
              sendJson(res, 200, {
                ok: true,
                board: compiled.board,
                side: compiled.side,
                label: compiled.label,
                label_zh: compiled.label_zh,
                ...(compiled.view_label ? { view_label: compiled.view_label } : {}),
                ...(compiled.view_label_zh ? { view_label_zh: compiled.view_label_zh } : {}),
                ...(compiled.kind ? { kind: compiled.kind } : {}),
                ...(compiled.subtitle ? { subtitle: compiled.subtitle } : {}),
                ...(compiled.subtitle_zh ? { subtitle_zh: compiled.subtitle_zh } : {}),
                filename: compiled.filename,
                sha256: compiled.sha256,
                svg_url: `${RWC_FAB_PCB_SVG_PATH}?board=${encodeURIComponent(board)}&side=${encodeURIComponent(side)}`,
                boards: resolveAvailablePcbBoards(),
                report: compiled.report,
              }, isHead)
              return
            }
            res.statusCode = 200
            res.setHeader('content-type', 'image/svg+xml; charset=utf-8')
            res.setHeader('content-length', String(compiled.bytes.byteLength))
            res.setHeader('cache-control', 'private, no-store')
            res.setHeader('x-content-type-options', 'nosniff')
            res.setHeader('content-security-policy', "default-src 'none'; sandbox")
            res.setHeader('x-rwc-board', compiled.board)
            res.setHeader('x-rwc-side', compiled.side)
            res.setHeader('x-rwc-sha256', compiled.sha256)
            if (isHead) {
              res.end()
              return
            }
            res.end(compiled.bytes)
          },
        }),
      `rwc: GET ${RWC_FAB_PCB_SVG_PATH}`,
    )

    webCtx.effect(
      () =>
        webCtx.webServer.register({
          kind: 'exact',
          path: RWC_PHYSICAL_ARTIFACT_STL_PATH,
          auth: 'required',
          handler: (req, res, peer) => {
            const isHead = req.method === 'HEAD'
            const role = resolveRwcRole(peer)
            if (!hasRwcScope(role, 'operations')) {
              sendJson(res, 403, { ok: false, code: 'forbidden', message: 'operator or owner access required' }, isHead)
              return
            }
            if (req.method !== 'GET' && !isHead) {
              sendMethodNotAllowed(res, 'GET, HEAD')
              return
            }
            const parsedUrl = new URL(req.url ?? RWC_PHYSICAL_ARTIFACT_STL_PATH, 'http://localhost')
            const id = (parsedUrl.searchParams.get('id') || '').trim()
            if (!PHYSICAL_ARTIFACT_ALLOWLIST.has(id) && !SAFE_DYNAMIC_ARTIFACT_ID_RE.test(id)) {
              sendJson(res, 400, { ok: false, code: 'invalid-artifact-id', message: 'unsupported physical artifact id' }, isHead)
              return
            }
            const entry = resolvePhysicalArtifactEntry(id)
            if (!entry || !entry.bytes) {
              if (!PHYSICAL_ARTIFACT_ALLOWLIST.has(id)) {
                sendJson(res, 400, { ok: false, code: 'invalid-artifact-id', message: 'unsupported physical artifact id' }, isHead)
                return
              }
              sendJson(res, 404, { ok: false, code: 'artifact-not-found', message: 'physical STL artifact unavailable' }, isHead)
              return
            }
            res.statusCode = 200
            res.setHeader('content-type', 'model/stl')
            res.setHeader('content-length', String(entry.bytes.byteLength))
            res.setHeader('cache-control', 'private, no-store')
            res.setHeader('x-content-type-options', 'nosniff')
            res.setHeader('content-disposition', `inline; filename="${entry.metadata.filename}"`)
            res.setHeader('x-rwc-sha256', entry.metadata.sha256)
            if (isHead) {
              res.end()
              return
            }
            res.end(entry.bytes)
          },
        }),
      `rwc: GET ${RWC_PHYSICAL_ARTIFACT_STL_PATH}`,
    )

    // Open Hardware Fleet Adapter Routes (operations scope -> owner & operator 200, viewer & guest 403)
    const fleetConfigPathOpt = () => {
      const configured = typeof config?.fleetConfigPath === 'string' && config.fleetConfigPath.trim()
        ? config.fleetConfigPath.trim()
        : undefined
      return configured ? { configPath: configured } : {}
    }

    webCtx.effect(
      () =>
        webCtx.webServer.register({
          kind: 'exact',
          path: RWC_FLEET_DEVICES_PATH,
          auth: 'required',
          handler: async (req, res, peer) => {
            const isHead = req.method === 'HEAD'
            const role = resolveRwcRole(peer)
            if (!hasRwcScope(role, 'operations')) {
              sendJson(res, 403, { ok: false, code: 'forbidden', message: 'operator or owner access required' }, isHead)
              return
            }
            if (req.method === 'GET' || isHead) {
              try {
                const devices = listFleetDevices(fleetConfigPathOpt())
                sendJson(res, 200, { ok: true, devices }, isHead)
              } catch (err) {
                if (err instanceof FleetStoreError) {
                  sendJson(res, 400, { ok: false, code: err.code, message: err.message }, isHead)
                  return
                }
                sendJson(res, 500, { ok: false, code: 'fleet-read-error', message: 'unable to read fleet devices' }, isHead)
              }
              return
            }
            if (req.method !== 'POST') {
              sendMethodNotAllowed(res, 'GET, HEAD, POST')
              return
            }
            try {
              const body = await readJsonBody(req, { maxBytes: MAX_JSON_BODY_BYTES, allowEmpty: false })
              const device = upsertFleetDevice(body, fleetConfigPathOpt())
              const devices = listFleetDevices(fleetConfigPathOpt())
              sendJson(res, 200, { ok: true, device, devices })
            } catch (err) {
              if (err instanceof HttpRequestError) {
                if (err.status === 413) res.setHeader('connection', 'close')
                sendJson(res, err.status, { ok: false, code: err.code, message: err.message })
                return
              }
              if (err instanceof UnsafeEndpointError || err instanceof FleetStoreError) {
                sendJson(res, 400, { ok: false, code: err.code || 'invalid-device', message: err.message })
                return
              }
              sendJson(res, 500, { ok: false, code: 'fleet-save-error', message: 'unable to save fleet device' })
            }
          },
        }),
      `rwc: GET/POST ${RWC_FLEET_DEVICES_PATH}`,
    )

    webCtx.effect(
      () =>
        webCtx.webServer.register({
          kind: 'exact',
          path: RWC_FLEET_REMOVE_PATH,
          auth: 'required',
          handler: async (req, res, peer) => {
            const isHead = req.method === 'HEAD'
            const role = resolveRwcRole(peer)
            if (!hasRwcScope(role, 'operations')) {
              sendJson(res, 403, { ok: false, code: 'forbidden', message: 'operator or owner access required' }, isHead)
              return
            }
            if (req.method !== 'POST') {
              sendMethodNotAllowed(res, 'POST')
              return
            }
            try {
              const body = await readJsonBody(req, { maxBytes: MAX_JSON_BODY_BYTES, allowEmpty: false })
              const id = typeof body.id === 'string' ? body.id.trim() : ''
              if (!id) {
                throw new HttpRequestError(400, 'invalid-device-id', 'device id is required')
              }
              if (BUILTIN_PROTECTED_FLEET_IDS.has(id.toLowerCase())) {
                sendJson(res, 400, { ok: false, code: 'builtin-device-protected', message: 'Built-in bambu_local device cannot be removed' })
                return
              }
              const result = removeFleetDevice(id, fleetConfigPathOpt())
              const devices = listFleetDevices(fleetConfigPathOpt())
              sendJson(res, 200, { ok: true, removed: result.removed, id: result.id, devices })
            } catch (err) {
              if (err instanceof HttpRequestError) {
                if (err.status === 413) res.setHeader('connection', 'close')
                sendJson(res, err.status, { ok: false, code: err.code, message: err.message })
                return
              }
              if (err instanceof FleetStoreError) {
                sendJson(res, 400, { ok: false, code: err.code, message: err.message })
                return
              }
              sendJson(res, 500, { ok: false, code: 'fleet-remove-error', message: 'unable to remove fleet device' })
            }
          },
        }),
      `rwc: POST ${RWC_FLEET_REMOVE_PATH}`,
    )

    webCtx.effect(
      () =>
        webCtx.webServer.register({
          kind: 'exact',
          path: RWC_FLEET_STATUS_PATH,
          auth: 'required',
          handler: async (req, res, peer) => {
            const isHead = req.method === 'HEAD'
            const role = resolveRwcRole(peer)
            if (!hasRwcScope(role, 'operations')) {
              sendJson(res, 403, { ok: false, code: 'forbidden', message: 'operator or owner access required' }, isHead)
              return
            }
            if (req.method !== 'GET' && !isHead) {
              sendMethodNotAllowed(res, 'GET, HEAD')
              return
            }
            const parsedUrl = new URL(req.url ?? RWC_FLEET_STATUS_PATH, 'http://localhost')
            const id = (parsedUrl.searchParams.get('id') || '').trim()
            if (!id) {
              sendJson(res, 400, { ok: false, code: 'missing-device-id', message: 'query parameter id is required' }, isHead)
              return
            }
            try {
              const opts = fleetConfigPathOpt()
              const devices = listFleetDevices(opts)
              const existsInFleet = devices.some((d) => d && d.id === id)
              if (!existsInFleet && BUILTIN_PROTECTED_FLEET_IDS.has(id.toLowerCase())) {
                sendJson(res, 200, {
                  ok: true,
                  id: 'bambu_local',
                  online: false,
                  state: 'managed_by_printer_bridge',
                  builtin: true,
                  status: {
                    ok: true,
                    online: false,
                    id: 'bambu_local',
                    name: 'Bambu P2S',
                    protocol: 'bambu_local',
                    state: 'managed_by_printer_bridge',
                    has_api_key: false,
                    safety_alerts: [],
                  },
                }, isHead)
                return
              }
              const probed = await probeFleetDeviceStatus(id, { ...opts, timeoutMs: 2500 })
              sendJson(res, 200, {
                ok: true,
                id: probed.id || id,
                online: Boolean(probed.online),
                state: probed.state,
                status: probed,
              }, isHead)
            } catch (err) {
              if (err instanceof UnsafeEndpointError) {
                sendJson(res, 400, { ok: false, code: err.code, message: err.message }, isHead)
                return
              }
              if (err instanceof FleetStoreError) {
                const status = err.code === 'DEVICE_NOT_FOUND' ? 404 : 400
                sendJson(res, status, { ok: false, code: err.code, message: err.message }, isHead)
                return
              }
              sendJson(res, 500, { ok: false, code: 'fleet-probe-error', message: 'unable to probe fleet device status' }, isHead)
            }
          },
        }),
      `rwc: GET ${RWC_FLEET_STATUS_PATH}`,
    )

    // Physical Order Tracking Routes (kernel_audit / owner-only scope -> 403 for operator/viewer/guest)
    const ordersStorePathOpt = () => {
      const configured = typeof config?.ordersStorePath === 'string' && config.ordersStorePath.trim()
        ? config.ordersStorePath.trim()
        : undefined
      return configured ? { storePath: configured } : {}
    }

    webCtx.effect(
      () =>
        webCtx.webServer.register({
          kind: 'exact',
          path: RWC_ROUTER_ORDERS_PATH,
          auth: 'required',
          handler: async (req, res, peer) => {
            const isHead = req.method === 'HEAD'
            const role = resolveRwcRole(peer)
            if (!hasRwcScope(role, 'kernel_audit')) {
              sendJson(res, 403, { ok: false, code: 'forbidden', message: 'owner access required' }, isHead)
              return
            }
            if (req.method === 'GET' || isHead) {
              try {
                const opts = ordersStorePathOpt()
                const orders = listTrackedOrders({ includeChildren: true, ...opts })
                const milestones = getActiveWorldMapMilestones(opts)
                sendJson(res, 200, { ok: true, orders, milestones }, isHead)
              } catch (err) {
                if (err instanceof OrderTrackerError) {
                  sendJson(res, 400, { ok: false, code: err.code, message: err.message }, isHead)
                  return
                }
                sendJson(res, 500, { ok: false, code: 'orders-read-error', message: 'unable to list tracked orders' }, isHead)
              }
              return
            }
            if (req.method !== 'POST') {
              sendMethodNotAllowed(res, 'GET, HEAD, POST')
              return
            }
            try {
              const body = await readJsonBody(req, { maxBytes: MAX_JSON_BODY_BYTES, allowEmpty: false })
              const routePayload = body.route || body.assembly || (body.parts || body.selected || body.provider_id ? body : null)
              if (!routePayload || typeof routePayload !== 'object' || Array.isArray(routePayload)) {
                throw new HttpRequestError(400, 'INVALID_ROUTE_PAYLOAD', 'route or assembly object is required')
              }
              const opts = {
                ...ordersStorePathOpt(),
                orderId: body.order_id ?? body.orderId,
                title: body.title,
                actor: typeof body.actor === 'string' && body.actor.trim() ? body.actor.trim() : 'owner',
                note: body.note,
                destinationCountry: body.destination_country ?? body.destinationCountry,
                consolidationBundleId: body.consolidation_bundle_id ?? body.consolidationBundleId,
              }
              const order = createTrackedOrderFromRoute(routePayload, opts)
              const milestones = getActiveWorldMapMilestones(ordersStorePathOpt())
              sendJson(res, 200, { ok: true, order, milestones })
            } catch (err) {
              if (err instanceof HttpRequestError) {
                if (err.status === 413) res.setHeader('connection', 'close')
                sendJson(res, err.status, { ok: false, code: err.code, message: err.message })
                return
              }
              if (err instanceof OrderTrackerError) {
                sendJson(res, 400, { ok: false, code: err.code, message: err.message })
                return
              }
              sendJson(res, 500, { ok: false, code: 'order-create-error', message: 'unable to create tracked order' })
            }
          },
        }),
      `rwc: GET/POST ${RWC_ROUTER_ORDERS_PATH}`,
    )

    webCtx.effect(
      () =>
        webCtx.webServer.register({
          kind: 'exact',
          path: RWC_ROUTER_ORDERS_ADVANCE_PATH,
          auth: 'required',
          handler: async (req, res, peer) => {
            const isHead = req.method === 'HEAD'
            const role = resolveRwcRole(peer)
            if (!hasRwcScope(role, 'kernel_audit')) {
              sendJson(res, 403, { ok: false, code: 'forbidden', message: 'owner access required' }, isHead)
              return
            }
            if (req.method !== 'POST') {
              sendMethodNotAllowed(res, 'POST')
              return
            }
            try {
              const body = await readJsonBody(req, { maxBytes: MAX_JSON_BODY_BYTES, allowEmpty: false })
              const orderId = typeof (body.order_id ?? body.orderId) === 'string' ? String(body.order_id ?? body.orderId).trim() : ''
              const nextState = typeof (body.next_state ?? body.nextState) === 'string' ? String(body.next_state ?? body.nextState).trim() : ''
              if (!orderId || !nextState) {
                throw new HttpRequestError(400, 'INVALID_ADVANCE_PAYLOAD', 'order_id and next_state are required')
              }
              const opts = {
                ...ordersStorePathOpt(),
                actor: typeof body.actor === 'string' && body.actor.trim() ? body.actor.trim() : 'owner',
                note: body.note,
                spend_approval_token: body.spend_approval_token ?? body.spendApprovalToken,
                approved_by: body.approved_by ?? body.approvedBy,
                max_spend_usd: body.max_spend_usd ?? body.maxSpendUsd,
                tracking_number: body.tracking_number ?? body.trackingNumber,
                carrier: body.carrier,
                evidence_sha256: body.evidence_sha256 ?? body.evidenceSha256,
                consolidation_bundle_id: body.consolidation_bundle_id ?? body.consolidationBundleId,
                consolidation_hub_provider: body.consolidation_hub_provider ?? body.consolidationHubProvider,
              }
              const order = advanceTrackedOrder(orderId, nextState, opts)
              const milestones = getActiveWorldMapMilestones(ordersStorePathOpt())
              sendJson(res, 200, { ok: true, order, milestones })
            } catch (err) {
              if (err instanceof HttpRequestError) {
                if (err.status === 413) res.setHeader('connection', 'close')
                sendJson(res, err.status, { ok: false, code: err.code, message: err.message })
                return
              }
              if (err instanceof OrderNotFoundError) {
                sendJson(res, 404, { ok: false, code: err.code, message: err.message })
                return
              }
              if (err instanceof SpendGateError || err instanceof InvalidTransitionError || err instanceof OrderTrackerError) {
                sendJson(res, 400, { ok: false, code: err.code, message: err.message })
                return
              }
              sendJson(res, 500, { ok: false, code: 'order-advance-error', message: 'unable to advance order state' })
            }
          },
        }),
      `rwc: POST ${RWC_ROUTER_ORDERS_ADVANCE_PATH}`,
    )

    webCtx.effect(
      () =>
        webCtx.webServer.register({
          kind: 'exact',
          path: RWC_ROUTER_CREDENTIALS_PATH,
          auth: 'required',
          handler: async (req, res, peer) => {
            const isHead = req.method === 'HEAD'
            if (peer?.principal?.kind !== 'owner') {
              sendJson(res, 403, { ok: false, code: 'forbidden', message: 'owner access required' }, isHead)
              return
            }
            const readState = () => {
              const merged = { ...readEnvFileSafe(fabEnvPath), ...readEnvFileSafe(routerEnvPath) }
              const has = (k) => Boolean((process.env[k] || merged[k] || '').trim())
              const providers = {
                mouser: has('MOUSER_API_KEY'),
                digikey: has('DIGIKEY_CLIENT_ID') && has('DIGIKEY_CLIENT_SECRET'),
                nexar_octopart: has('NEXAR_CLIENT_ID') && has('NEXAR_CLIENT_SECRET'),
                lcsc: has('LCSC_APP_KEY') && has('LCSC_APP_SECRET'),
                pcbway: has('PCBWAY_API_KEY'),
                macrofab: has('MACROFAB_API_KEY'),
                craftcloud: has('CRAFTCLOUD_API_KEY'),
                xometry: has('XOMETRY_API_KEY'),
              }
              const liveCount = Object.values(providers).filter(Boolean).length
              return { ok: true, live_providers_configured: liveCount, providers }
            }
            if (req.method === 'GET' || isHead) {
              sendJson(res, 200, readState(), isHead)
              return
            }
            if (req.method !== 'POST') {
              sendMethodNotAllowed(res, 'GET, HEAD, POST')
              return
            }
            try {
              const body = await readJsonBody(req, { maxBytes: MAX_JSON_BODY_BYTES, allowEmpty: false })
              if (body.action === 'clear') {
                const clr = {}
                for (const [, envKey] of ROUTER_ALLOWED_CRED_FIELDS) clr[envKey] = null
                writeEnvFileAtomic(routerEnvPath, clr)
                sendJson(res, 200, readState())
                return
              }
              const patch = {}
              for (const [field, envKey] of ROUTER_ALLOWED_CRED_FIELDS) {
                if (typeof body[field] === 'string' && body[field].trim()) {
                  const val = body[field].trim()
                  if (/[\r\n\0\s]/.test(val) || val.length > 512) {
                    throw new HttpRequestError(400, 'invalid-credential', `${field} must be a single-line token`)
                  }
                  patch[envKey] = val
                }
              }
              if (Object.keys(patch).length === 0) {
                throw new HttpRequestError(400, 'missing-credentials', 'Provide at least one RealWorld Router provider API key')
              }
              writeEnvFileAtomic(routerEnvPath, patch)
              sendJson(res, 200, readState())
            } catch (err) {
              if (err instanceof HttpRequestError) {
                if (err.status === 413) res.setHeader('connection', 'close')
                sendJson(res, err.status, { ok: false, code: err.code, message: err.message })
                return
              }
              sendJson(res, 500, { ok: false, code: 'router-cred-failed', message: 'unable to save RealWorld Router credentials' })
            }
          },
        }),
      `rwc: GET/POST ${RWC_ROUTER_CREDENTIALS_PATH}`,
    )

    // Override browser tab favicon & PWA manifest before static frontend fallback.
    for (const [chromePath, contentType, bodyText] of [
      [RWC_FAVICON_PATH, 'image/svg+xml; charset=utf-8', RWC_FAVICON_SVG],
      [RWC_FAVICON_DARK_PATH, 'image/svg+xml; charset=utf-8', RWC_FAVICON_SVG],
      [RWC_MANIFEST_PATH, 'application/manifest+json; charset=utf-8', RWC_WEB_MANIFEST],
    ]) {
      const bodyBuf = Buffer.from(bodyText, 'utf8')
      const isSvg = contentType.startsWith('image/svg+xml')
      webCtx.effect(
        () =>
          webCtx.webServer.register({
            kind: 'exact',
            path: chromePath,
            auth: 'anonymous',
            handler: (req, res) => {
              const isHead = req.method === 'HEAD'
              if (req.method !== 'GET' && !isHead) {
                sendMethodNotAllowed(res, 'GET, HEAD')
                return
              }
              res.statusCode = 200
              res.setHeader('content-type', contentType)
              res.setHeader('content-length', String(bodyBuf.byteLength))
              res.setHeader('cache-control', 'public, max-age=3600')
              res.setHeader('x-content-type-options', 'nosniff')
              if (isSvg) {
                res.setHeader('content-security-policy', "default-src 'none'; sandbox")
              }
              if (isHead) {
                res.end()
                return
              }
              res.end(bodyBuf)
            },
          }),
        `rwc: GET ${chromePath}`,
      )
    }

    for (const [routePath, assetSpec] of Object.entries(BUNDLED_ASSETS)) {
      webCtx.effect(
        () =>
          webCtx.webServer.register({
            kind: 'exact',
            path: routePath,
            auth: 'required',
            handler: (req, res, peer) => {
              const isHead = req.method === 'HEAD'
              const role = resolveRwcRole(peer)
              if (!hasRwcScope(role, 'public_status')) {
                sendJson(res, 403, { ok: false, code: 'forbidden', message: 'authorized role required' }, isHead)
                return
              }
              if (req.method !== 'GET' && !isHead) {
                sendMethodNotAllowed(res, 'GET, HEAD')
                return
              }
              const bytes = readBundledAssetBuffer(assetSpec)
              if (!bytes) {
                sendJson(res, 404, { ok: false, code: 'not-found', message: 'asset unavailable' }, isHead)
                return
              }
              res.statusCode = 200
              res.setHeader('content-type', assetSpec.contentType)
              res.setHeader('content-length', String(bytes.byteLength))
              res.setHeader('cache-control', assetSpec.cacheControl)
              res.setHeader('x-content-type-options', 'nosniff')
              if (isHead) {
                res.end()
                return
              }
              res.end(bytes)
            },
          }),
        `rwc: GET ${routePath}`,
      )
    }
  })
}

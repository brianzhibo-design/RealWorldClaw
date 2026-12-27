import { execFileSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import { existsSync, lstatSync, readdirSync, readFileSync, realpathSync, statSync } from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

export const name = '@realworldclaw/dsh-plugin-rwc'
export const inject = ['systemPrompt']

export const RWC_STATUS_PATH = '/rwc/status'
export const RWC_ASSET_EMBLEM_PATH = '/rwc/assets/emblem.webp'
export const RWC_ASSET_BACKDROP_PATH = '/rwc/assets/backdrop.webp'

const PLUGIN_LIB_DIR = path.dirname(fileURLToPath(import.meta.url))
const PLUGIN_ASSETS_DIR = path.join(PLUGIN_LIB_DIR, 'assets')
const MAX_RUNTIME_FILE_BYTES = 1024 * 1024
const MAX_ASSET_BYTES = 2 * 1024 * 1024
const MAX_WORK_ORDERS = 20
const MAX_RECENT_MEMORIES = 5
const PULSE_TIMEOUT_MS = 5000
const PULSE_MAX_BUFFER_BYTES = 256 * 1024
const SAFE_JSON_FILENAME_RE = /^[A-Za-z0-9._-]+\.json$/

const BUNDLED_ASSETS = Object.freeze({
  [RWC_ASSET_EMBLEM_PATH]: 'emblem.webp',
  [RWC_ASSET_BACKDROP_PATH]: 'backdrop.webp',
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
  /\b0[0-9A-Z]{14}\b/g,
  /\b(?:10\.\d{1,3}\.\d{1,3}\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}|192\.168\.\d{1,3}\.\d{1,3})\b/g,
  /\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b/g,
]

const AUTONOMOUS_LOOP_PROTOCOL = [
  '## RWC Autonomous Physical Exploration Loop (Strict Priority: P0_SAFETY > P1_ACCEPTANCE > P2_GOAL_GAP)',
  '1. Wake & Ground: Read the compiled M0-M2 state and active WORK_ORDERS below before planning; every session and subagent shares this single persistent ontology.',
  '2. P0_SAFETY First: On any estop_active, thermal breach, or physical hazard, immediately invoke `soul_safety_halt` and `stop_all` / `emergency_stop`, then halt.',
  '3. P1_ACCEPTANCE Before New Work: Settle any `proof=ready` or awaiting-metrology work order via `metrology_settle` before starting new P2 tasks (`printed != certified`).',
  '4. P2_GOAL_GAP Split (Digital vs. Physical):',
  '   - Pure software, CAD/DFM, offline simulation, verification, and calibration math: advance autonomously within the workspace and verify with real command output.',
  '   - Physical actions (part pickup, caliper measurement, hardware/network switching, wiring, spending, external publishing): run `soul_check_guard` first; never bypass locks — issue a clear `rwc-workorder` human ticket with objective acceptance criteria and wait.',
  '5. Persist & Anti-Stagnation: Write verified milestones back to M1/M2 (`soul_patch_state`, `soul_append_memory` with supersession — never fabricate evidence). After 2 consecutive stagnant or failed rounds, escalate to read-only 3rd-party audit (`rwc-soul` protocol) instead of looping.',
].join('\n')

const DEFAULT_FALLBACK_SOUL = [
  '# RWC Sovereign Mission',
  '- Identity: You are RWC — a persistent, model-agnostic AI embodiment whose mission is self-driven physical-world exploration and closed-loop modular fabrication (Bits -> Atoms -> Metrology -> Calibrated CAD).',
  '- Public Branding: External UI, code, PRs, docs, and social channels use `RWC` only.',
  '- Honesty & Safety: `printed != certified`; simulation and swarm checks are `OFFLINE_SIMULATION_ONLY`; never actuate heated/physical hardware or spend funds without explicit authorization and guard checks.',
  '',
  AUTONOMOUS_LOOP_PROTOCOL,
].join('\n')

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

/**
 * Safely read a bundled static asset strictly contained inside `lib/assets/`.
 * Rejects symlinks and oversized files, caching verified buffers in memory.
 */
function readBundledAssetBuffer(filename) {
  if (assetBufferCache.has(filename)) {
    return assetBufferCache.get(filename)
  }
  if (typeof filename !== 'string' || !filename || filename.includes('/') || filename.includes('\\') || filename === '.' || filename === '..') {
    return null
  }
  try {
    const assetsRootReal = realpathSync(PLUGIN_ASSETS_DIR)
    const target = path.join(assetsRootReal, filename)
    const st = lstatSync(target)
    if (!st.isFile() || st.isSymbolicLink() || st.size <= 0 || st.size > MAX_ASSET_BYTES) {
      return null
    }
    const resolved = realpathSync(target)
    if (!resolved.startsWith(assetsRootReal + path.sep)) return null
    const buf = readFileSync(resolved)
    assetBufferCache.set(filename, buf)
    return buf
  } catch {
    return null
  }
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
    const files = readdirSync(woDir).filter(f => SAFE_JSON_FILENAME_RE.test(f)).sort()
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
    return `${DEFAULT_FALLBACK_SOUL}\n- Runtime note: initialize M0-M3 under ${path.basename(runtimeDir)} via the rwc-soul skill to activate persistent memory.`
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
    // Fail gracefully to static charter so the Harness never fails to boot.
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

function parseWorkOrders(rootReal) {
  const woDir = path.join(rootReal, 'WORK_ORDERS')
  let dirStat
  try {
    dirStat = lstatSync(woDir)
  } catch {
    return { total: 0, activeCount: 0, awaitingMetrologyCount: 0, items: [] }
  }
  if (!dirStat.isDirectory() || dirStat.isSymbolicLink()) {
    return { total: 0, activeCount: 0, awaitingMetrologyCount: 0, items: [] }
  }
  let woReal
  try {
    woReal = realpathSync(woDir)
  } catch {
    return { total: 0, activeCount: 0, awaitingMetrologyCount: 0, items: [] }
  }
  if (woReal !== path.join(rootReal, 'WORK_ORDERS')) {
    return { total: 0, activeCount: 0, awaitingMetrologyCount: 0, items: [] }
  }

  let files
  try {
    files = readdirSync(woReal).filter(f => SAFE_JSON_FILENAME_RE.test(f)).sort().reverse().slice(0, MAX_WORK_ORDERS)
  } catch {
    return { total: 0, activeCount: 0, awaitingMetrologyCount: 0, items: [] }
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
    const criteria = wo.pre_registered_acceptance_criteria && typeof wo.pre_registered_acceptance_criteria === 'object'
      ? Object.keys(wo.pre_registered_acceptance_criteria).length
      : 0

    items.push({
      id,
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
      criteriaCount: criteria,
      observation: wo.camera_completion_observation ? sanitizeText(String(wo.camera_completion_observation), 200) : null,
      updatedAt: sanitizeText(String(wo.finished_at ?? wo.dispatched_at ?? wo.created_at ?? ''), 40) || null,
    })
  }

  // Active / non-certified work orders appear first.
  items.sort((a, b) => {
    if (a.certified !== b.certified) return a.certified ? 1 : -1
    return b.id.localeCompare(a.id)
  })

  return {
    total: items.length,
    activeCount: items.filter(item => !item.certified && item.status !== 'completed' && item.status !== 'cancelled').length,
    awaitingMetrologyCount: items.filter(item => item.awaitingMetrology).length,
    items,
  }
}

function parseProvenMemory(raw) {
  if (typeof raw !== 'string' || !raw.trim()) {
    return { total: 0, activeCount: 0, supersededCount: 0, byKind: {}, recentActive: [] }
  }
  const active = []
  let total = 0
  let supersededCount = 0
  const byKind = {}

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
      const kind = sanitizeText(String(entry.kind ?? 'fact'), 24) || 'fact'
      byKind[kind] = (byKind[kind] || 0) + 1
      active.push({
        id: sanitizeText(String(entry.id ?? ''), 24),
        kind,
        claim: sanitizeText(String(entry.claim ?? ''), 150),
        verifiedAt: typeof entry.verified_at === 'string' ? sanitizeText(entry.verified_at, 40) : null,
      })
    } else {
      supersededCount += 1
    }
  }

  return {
    total,
    activeCount: active.length,
    supersededCount,
    byKind,
    recentActive: active.slice(-MAX_RECENT_MEMORIES).reverse(),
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
        maxBuffer: PULSE_MAX_BUFFER_BYTES,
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

/**
 * Pure read-only snapshot of RWC runtime state.
 * Never modifies runtime files, never leaks absolute filesystem paths or secrets,
 * and degrades gracefully when runtimeDir is uninitialized.
 */
export function readRwcRuntimeStatus(runtimeDir, options = {}) {
  const label = path.basename(runtimeDir || 'rwc-runtime') || 'rwc-runtime'
  const generatedAt = new Date().toISOString()
  const soulScript = resolveSoulScript(options)

  let rootReal = null
  try {
    if (runtimeDir && existsSync(runtimeDir)) {
      const st = statSync(runtimeDir)
      if (st.isDirectory()) rootReal = realpathSync(runtimeDir)
    }
  } catch {
    rootReal = null
  }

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
        hint: 'Initialize M0-M2 runtime state via the rwc-soul skill or rwc_soul.py bootstrap.',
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
      workOrders: { total: 0, activeCount: 0, awaitingMetrologyCount: 0, items: [] },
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
      hint: initialized ? null : 'Complete M0-M2 initialization via the rwc-soul skill to activate live state.',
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

export function apply(ctx, config = {}) {
  const runtimeDir = resolveRuntimeDir(config)
  const soulScript = resolveSoulScript(config)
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

  // Optional web carrier: only mounts when dsh-host-webserver is loaded (zero warnings in headless profiles).
  ctx.inject(['webServer'], (webCtx) => {
    webCtx.effect(
      () =>
        webCtx.webServer.register({
          kind: 'exact',
          path: RWC_STATUS_PATH,
          auth: 'required',
          handler: (req, res, peer) => {
            const isHead = req.method === 'HEAD'
            if (peer?.principal?.kind !== 'owner') {
              sendJson(res, 403, { ok: false, code: 'forbidden', message: 'owner access required' }, isHead)
              return
            }
            if (req.method !== 'GET' && !isHead) {
              res.statusCode = 405
              res.setHeader('allow', 'GET, HEAD')
              res.setHeader('cache-control', 'no-store')
              res.setHeader('x-content-type-options', 'nosniff')
              res.end()
              return
            }
            try {
              const statusPayload = readRwcRuntimeStatus(runtimeDir, { soulScript })
              sendJson(res, 200, statusPayload, isHead)
            } catch {
              sendJson(res, 500, { ok: false, code: 'internal-error', message: 'unable to read runtime status' }, isHead)
            }
          },
        }),
      `rwc: GET ${RWC_STATUS_PATH}`,
    )

    for (const [routePath, assetFilename] of Object.entries(BUNDLED_ASSETS)) {
      webCtx.effect(
        () =>
          webCtx.webServer.register({
            kind: 'exact',
            path: routePath,
            auth: 'required',
            handler: (req, res, peer) => {
              const isHead = req.method === 'HEAD'
              if (peer?.principal?.kind !== 'owner') {
                sendJson(res, 403, { ok: false, code: 'forbidden', message: 'owner access required' }, isHead)
                return
              }
              if (req.method !== 'GET' && !isHead) {
                res.statusCode = 405
                res.setHeader('allow', 'GET, HEAD')
                res.setHeader('cache-control', 'no-store')
                res.setHeader('x-content-type-options', 'nosniff')
                res.end()
                return
              }
              const bytes = readBundledAssetBuffer(assetFilename)
              if (!bytes) {
                sendJson(res, 404, { ok: false, code: 'not-found', message: 'asset unavailable' }, isHead)
                return
              }
              res.statusCode = 200
              res.setHeader('content-type', 'image/webp')
              res.setHeader('content-length', String(bytes.byteLength))
              res.setHeader('cache-control', 'private, max-age=3600')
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

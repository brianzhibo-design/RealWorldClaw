/**
 * RealWorldClaw (RWC) Physical Manufacturing Order-Tracking Engine (`rwrp.order.v1`)
 *
 * Zero-dependency Node built-in ledger persisted atomically in `~/.rwc-orders.json`
 * (mode `0600`, symlink-refused, overridable via `RWC_ORDERS_STORE_PATH`).
 *
 * Protocol & safety invariants:
 *   - Strictly conforms to `rwrp.order.v1` / `rwrp.order_event.v1` with the full
 *     12-state lifecycle finite-state machine:
 *       QUOTED -> APPROVED -> ORDER_PACK_EXPORTED -> PLACED -> IN_PRODUCTION
 *       -> SHIPPED -> CONSOLIDATION_INBOUND -> CONSOLIDATION_OUTBOUND
 *       -> DELIVERED -> METROLOGY_PASS | REWORK_REQUIRED | CANCELLED
 *   - Fail-closed Human Spend Gate: moving into `APPROVED` or `PLACED` requires
 *     a non-empty `spend_approval_token` (stored ONLY as 64-hex SHA-256 digest,
 *     never plaintext), non-empty `approved_by`, and `max_spend_usd >= estimated_landed_usd`.
 *   - Tamper-evident SHA-256 audit chain (`prev_hash` -> `event_hash`) across
 *     every transition event, byte-for-byte compatible with Python `order_lifecycle.py`,
 *     verified via `verifyOrderAuditChain(order)`.
 *   - Geographic milestone projection (`getActiveWorldMapMilestones()`) aligned
 *     with `assets/iso-world-map.js` (`0..860 x 0..410`) for live 2.5D World Map markers.
 */

import { createHash, randomBytes } from 'node:crypto'
import {
  chmodSync,
  closeSync,
  existsSync,
  fsyncSync,
  lstatSync,
  mkdirSync,
  openSync,
  readFileSync,
  renameSync,
  unlinkSync,
  writeSync,
} from 'node:fs'
import os from 'node:os'
import path from 'node:path'

export const ORDER_SCHEMA_VERSION = 'rwrp.order.v1'
export const ORDER_EVENT_SCHEMA_VERSION = 'rwrp.order_event.v1'
export const ORDER_LEDGER_SCHEMA_VERSION = 'rwrp.order_ledger.v1'
export const GENESIS_PREV_HASH = '0'.repeat(64)
export const MAX_ORDERS_FILE_BYTES = 4 * 1024 * 1024

export const ORDER_STATES = Object.freeze([
  'QUOTED',
  'APPROVED',
  'ORDER_PACK_EXPORTED',
  'PLACED',
  'IN_PRODUCTION',
  'SHIPPED',
  'CONSOLIDATION_INBOUND',
  'CONSOLIDATION_OUTBOUND',
  'DELIVERED',
  'METROLOGY_PASS',
  'REWORK_REQUIRED',
  'CANCELLED',
])

export const TERMINAL_ORDER_STATES = Object.freeze(new Set(['METROLOGY_PASS', 'CANCELLED']))
export const SPEND_GATED_STATES = Object.freeze(new Set(['APPROVED', 'PLACED']))
export const VALID_QUOTE_SOURCES = Object.freeze(
  new Set(['local_edge', 'live_api', 'formula_estimate_pre_api']),
)
export const VALID_ORDER_KINDS = Object.freeze(new Set(['single', 'assembly', 'sub_order']))

export const ALLOWED_TRANSITIONS = Object.freeze({
  QUOTED: Object.freeze(['APPROVED', 'CANCELLED']),
  APPROVED: Object.freeze(['ORDER_PACK_EXPORTED', 'CANCELLED']),
  ORDER_PACK_EXPORTED: Object.freeze(['PLACED', 'CANCELLED']),
  PLACED: Object.freeze(['IN_PRODUCTION', 'SHIPPED', 'CANCELLED']),
  IN_PRODUCTION: Object.freeze(['SHIPPED', 'CANCELLED']),
  SHIPPED: Object.freeze(['CONSOLIDATION_INBOUND', 'DELIVERED']),
  CONSOLIDATION_INBOUND: Object.freeze(['CONSOLIDATION_OUTBOUND']),
  CONSOLIDATION_OUTBOUND: Object.freeze(['DELIVERED']),
  DELIVERED: Object.freeze(['METROLOGY_PASS', 'REWORK_REQUIRED']),
  REWORK_REQUIRED: Object.freeze(['QUOTED', 'IN_PRODUCTION', 'CANCELLED']),
  METROLOGY_PASS: Object.freeze([]),
  CANCELLED: Object.freeze([]),
})

const ORDER_ID_RE = /^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$/
const SHA256_HEX_RE = /^[0-9a-f]{64}$/

// Coordinates strictly matching assets/iso-world-map.js (860 x 410)
const WORLD_PROVIDER_COORDS = Object.freeze({
  jlcpcb: Object.freeze({ x: 682, y: 168, regionId: 'cn' }),
  pcbway: Object.freeze({ x: 734, y: 146, regionId: 'cn' }),
  jlc3dp_cnc: Object.freeze({ x: 738, y: 180, regionId: 'cn' }),
  lcsc: Object.freeze({ x: 660, y: 198, regionId: 'cn' }),
  cn_consolidation_hub: Object.freeze({ x: 722, y: 214, regionId: 'cn' }),
  bambu_local: Object.freeze({ x: 644, y: 136, regionId: 'cn' }),
  nexar_octopart: Object.freeze({ x: 404, y: 108, regionId: 'eu' }),
  craftcloud: Object.freeze({ x: 462, y: 124, regionId: 'eu' }),
  oshpark: Object.freeze({ x: 112, y: 94, regionId: 'us' }),
  digikey: Object.freeze({ x: 192, y: 86, regionId: 'us' }),
  xometry: Object.freeze({ x: 248, y: 120, regionId: 'us' }),
  sendcutsend: Object.freeze({ x: 118, y: 128, regionId: 'us' }),
  mouser: Object.freeze({ x: 186, y: 138, regionId: 'us' }),
  human_dispatch: Object.freeze({ x: 128, y: 164, regionId: 'us' }),
  macrofab: Object.freeze({ x: 222, y: 168, regionId: 'us' }),
})

const REGION_BEACONS = Object.freeze({
  cn: Object.freeze({ nodeId: 'cn_consolidation_hub', x: 712, y: 184, regionId: 'cn' }),
  eu: Object.freeze({ nodeId: 'craftcloud', x: 442, y: 114, regionId: 'eu' }),
  us: Object.freeze({ nodeId: 'human_dispatch', x: 182, y: 134, regionId: 'us' }),
  local: Object.freeze({ nodeId: 'bambu_local', x: 644, y: 136, regionId: 'cn' }),
})

const STATE_STAGE_META = Object.freeze({
  QUOTED: Object.freeze({ stage: 'quoted', labelEn: 'Quoted', labelZh: '已报价', progressPct: 10 }),
  APPROVED: Object.freeze({ stage: 'approved', labelEn: 'Spend Approved', labelZh: '已授权', progressPct: 20 }),
  ORDER_PACK_EXPORTED: Object.freeze({ stage: 'order_pack', labelEn: 'Order Pack Ready', labelZh: '下单包就绪', progressPct: 30 }),
  PLACED: Object.freeze({ stage: 'placed', labelEn: 'Order Placed', labelZh: '已下单', progressPct: 40 }),
  IN_PRODUCTION: Object.freeze({ stage: 'production', labelEn: 'In Production', labelZh: '工厂制造中', progressPct: 52 }),
  SHIPPED: Object.freeze({ stage: 'in_transit', labelEn: 'Shipped', labelZh: '运输中', progressPct: 64 }),
  CONSOLIDATION_INBOUND: Object.freeze({ stage: 'consolidation_inbound', labelEn: 'Hub Inbound', labelZh: '集运入仓', progressPct: 72 }),
  CONSOLIDATION_OUTBOUND: Object.freeze({ stage: 'consolidation_outbound', labelEn: 'Hub Outbound', labelZh: '跨境发运', progressPct: 84 }),
  DELIVERED: Object.freeze({ stage: 'delivered', labelEn: 'Delivered (QC)', labelZh: '已送达待检', progressPct: 92 }),
  METROLOGY_PASS: Object.freeze({ stage: 'completed', labelEn: 'Metrology Pass', labelZh: '量测合格', progressPct: 100 }),
  REWORK_REQUIRED: Object.freeze({ stage: 'rework', labelEn: 'Rework Required', labelZh: '需返工', progressPct: 45 }),
  CANCELLED: Object.freeze({ stage: 'cancelled', labelEn: 'Cancelled', labelZh: '已取消', progressPct: 0 }),
})

export class OrderTrackerError extends Error {
  constructor(message, code = 'ORDER_TRACKER_ERROR') {
    super(message)
    this.name = 'OrderTrackerError'
    this.code = code
  }
}

export class InvalidTransitionError extends OrderTrackerError {
  constructor(message) {
    super(message, 'INVALID_TRANSITION')
    this.name = 'InvalidTransitionError'
  }
}

export class SpendGateError extends OrderTrackerError {
  constructor(message) {
    super(message, 'SPEND_GATE_BLOCKED')
    this.name = 'SpendGateError'
  }
}

export class OrderNotFoundError extends OrderTrackerError {
  constructor(message) {
    super(message, 'ORDER_NOT_FOUND')
    this.name = 'OrderNotFoundError'
  }
}

// ---------------------------------------------------------------------------
// Deterministic Fixed-Point USD Money, Sanitization & Hashing Helpers
// ---------------------------------------------------------------------------

function hasControlChars(str) {
  for (let i = 0; i < str.length; i += 1) {
    const c = str.charCodeAt(i)
    if (c < 0x20 || c === 0x7f) return true
  }
  return false
}

function cleanOptString(value, maxLen = 240) {
  if (value === undefined || value === null) return null
  const s = String(value).trim()
  if (!s) return null
  if (hasControlChars(s)) {
    throw new OrderTrackerError('Control characters are not permitted in order fields', 'INVALID_FIELD')
  }
  return s.slice(0, maxLen)
}

function validateEvidenceSha256(value) {
  if (value === undefined || value === null) return null
  const s = String(value).trim().toLowerCase()
  if (!s) return null
  if (!SHA256_HEX_RE.test(s)) {
    throw new OrderTrackerError(
      `evidence_sha256 must be a 64-character lowercase hex SHA-256 digest, got "${value}"`,
      'INVALID_EVIDENCE_HASH',
    )
  }
  return s
}

/**
 * Parse a non-negative USD value into exact integer cents (no float drift).
 * Rounds half-up to the nearest cent when fractional digits exceed 2.
 */
function parseMoneyToCents(val, fieldName = 'amount') {
  if (typeof val === 'boolean' || val === null || val === undefined) {
    throw new OrderTrackerError(`Invalid USD ${fieldName}: ${String(val)}`, 'INVALID_MONEY')
  }
  let raw
  if (typeof val === 'number') {
    if (!Number.isFinite(val) || val < 0) {
      throw new OrderTrackerError(`USD ${fieldName} must be finite and >= 0`, 'INVALID_MONEY')
    }
    raw = val.toFixed(6)
  } else {
    raw = String(val).trim()
  }
  if (!/^(?:0|[0-9]+)(?:\.[0-9]+)?$/.test(raw)) {
    throw new OrderTrackerError(`Invalid USD ${fieldName}: "${raw}"`, 'INVALID_MONEY')
  }
  const [intPart, fracPart = ''] = raw.split('.')
  const padded = `${fracPart}000`
  let cents = BigInt(intPart) * 100n + BigInt(padded.slice(0, 2))
  // Standard ROUND_HALF_UP on the third fractional digit
  const thirdDigit = Number(padded[2] || '0')
  if (thirdDigit >= 5) {
    cents += 1n
  }
  if (cents < 0n || cents > 1000000000n) {
    throw new OrderTrackerError(`USD ${fieldName} out of supported range`, 'INVALID_MONEY')
  }
  return cents
}

function formatCentsUsd(cents) {
  const whole = cents / 100n
  const frac = (cents % 100n).toString().padStart(2, '0')
  return `${whole.toString()}.${frac}`
}

function sha256Hex(text) {
  return createHash('sha256').update(text, 'utf8').digest('hex')
}

function utcNowIso() {
  return new Date().toISOString()
}

function generateId(prefix) {
  const day = new Date().toISOString().slice(0, 10).replace(/-/g, '')
  const suffix = randomBytes(4).toString('hex').toUpperCase()
  return `${prefix}-${day}-${suffix}`
}

function stripSecretKeys(obj) {
  if (Array.isArray(obj)) return obj.map(stripSecretKeys)
  if (!obj || typeof obj !== 'object') return obj
  const out = {}
  for (const [k, v] of Object.entries(obj)) {
    const low = k.toLowerCase()
    if (
      low.includes('api_key')
      || low.includes('apikey')
      || low.includes('secret')
      || low.includes('password')
      || low.includes('token')
      || low.includes('authorization')
      || low.includes('credential')
    ) {
      continue
    }
    out[k] = stripSecretKeys(v)
  }
  return out
}

/**
 * Compute canonical SHA-256 event hash linking `prev_hash` to every transition field.
 * Keys are serialized in exact alphabetical order with compact separators so hashes
 * are cryptographically identical to Python `order_lifecycle.py`.
 */
export function computeTransitionEventHash({
  order_id,
  seq,
  prev_hash,
  from_state,
  to_state,
  timestamp,
  actor,
  note,
  tracking_number,
  carrier,
  evidence_sha256,
  consolidation_bundle_id,
  approved_by,
  max_spend_usd,
  spend_approval_token_sha256,
}) {
  const canonicalPayload = {
    actor: actor ?? null,
    approved_by: approved_by ?? null,
    carrier: carrier ?? null,
    consolidation_bundle_id: consolidation_bundle_id ?? null,
    evidence_sha256: evidence_sha256 ?? null,
    from_state: from_state ?? null,
    max_spend_usd: max_spend_usd ?? null,
    note: note ?? null,
    order_id,
    prev_hash,
    schema: ORDER_EVENT_SCHEMA_VERSION,
    seq: Number(seq),
    spend_approval_token_sha256: spend_approval_token_sha256 ?? null,
    timestamp,
    to_state,
    tracking_number: tracking_number ?? null,
  }
  return sha256Hex(JSON.stringify(canonicalPayload))
}

// ---------------------------------------------------------------------------
// Atomic 0600 Symlink-Refused Store Persistence
// ---------------------------------------------------------------------------

export function resolveOrdersStorePath(overridePath) {
  const raw = (overridePath || process.env.RWC_ORDERS_STORE_PATH || '').trim()
  if (raw) {
    if (raw === '~') return os.homedir()
    if (raw.startsWith('~/') || raw.startsWith('~\\')) {
      return path.join(os.homedir(), raw.slice(2))
    }
    return path.resolve(raw)
  }
  return path.join(os.homedir(), '.rwc-orders.json')
}

function readRawLedger(storePathOverride) {
  const storePath = resolveOrdersStorePath(storePathOverride)
  const parentDir = path.dirname(storePath)
  if (existsSync(parentDir) && lstatSync(parentDir).isSymbolicLink()) {
    throw new OrderTrackerError(`Refusing to read orders from symlinked directory: ${parentDir}`, 'UNSAFE_SYMLINK')
  }
  if (!existsSync(storePath)) {
    return { schema: ORDER_LEDGER_SCHEMA_VERSION, updated_at: null, orders: [] }
  }
  const st = lstatSync(storePath)
  if (st.isSymbolicLink() || !st.isFile()) {
    throw new OrderTrackerError(`Orders ledger path must be a regular non-symlink file: ${storePath}`, 'UNSAFE_SYMLINK')
  }
  if (st.size > MAX_ORDERS_FILE_BYTES) {
    throw new OrderTrackerError(`Orders ledger exceeds ${MAX_ORDERS_FILE_BYTES} byte limit`, 'ORDERS_FILE_TOO_LARGE')
  }
  const raw = readFileSync(storePath, 'utf8')
  if (!raw.trim()) {
    return { schema: ORDER_LEDGER_SCHEMA_VERSION, updated_at: null, orders: [] }
  }
  let parsed
  try {
    parsed = JSON.parse(raw)
  } catch (err) {
    throw new OrderTrackerError(`Malformed orders ledger JSON: ${err.message}`, 'INVALID_ORDERS_JSON')
  }
  return {
    schema: ORDER_LEDGER_SCHEMA_VERSION,
    updated_at: parsed?.updated_at || null,
    orders: Array.isArray(parsed?.orders) ? parsed.orders : [],
  }
}

function writeRawLedger(ledger, storePathOverride) {
  const storePath = resolveOrdersStorePath(storePathOverride)
  const parentDir = path.dirname(storePath)
  if (existsSync(parentDir)) {
    const dirStat = lstatSync(parentDir)
    if (dirStat.isSymbolicLink() || !dirStat.isDirectory()) {
      throw new OrderTrackerError(`Orders parent must be a non-symlink directory: ${parentDir}`, 'UNSAFE_SYMLINK')
    }
  } else {
    mkdirSync(parentDir, { recursive: true, mode: 0o700 })
  }
  if (existsSync(storePath)) {
    const st = lstatSync(storePath)
    if (st.isSymbolicLink() || !st.isFile()) {
      throw new OrderTrackerError(`Refusing to overwrite symlink or non-regular file: ${storePath}`, 'UNSAFE_SYMLINK')
    }
  }

  const payload = `${JSON.stringify(
    {
      schema: ORDER_LEDGER_SCHEMA_VERSION,
      updated_at: utcNowIso(),
      orders: ledger.orders,
    },
    null,
    2,
  )}\n`

  const tmpPath = `${storePath}.tmp.${process.pid}.${randomBytes(6).toString('hex')}`
  let fd = null
  try {
    fd = openSync(tmpPath, 'wx', 0o600)
    writeSync(fd, payload, undefined, 'utf8')
    fsyncSync(fd)
    closeSync(fd)
    fd = null
    chmodSync(tmpPath, 0o600)
    renameSync(tmpPath, storePath)
    chmodSync(storePath, 0o600)
  } catch (err) {
    if (fd !== null) {
      try { closeSync(fd) } catch {}
    }
    try { unlinkSync(tmpPath) } catch {}
    throw err
  }
}

// ---------------------------------------------------------------------------
// Tamper-Evident Audit Chain Verification
// ---------------------------------------------------------------------------

/**
 * Recompute and verify every SHA-256 link in an order's transition audit chain.
 * Accepts either a full order object OR an order_id string (loaded from store).
 *
 * Detects any mutation, deletion, insertion, reordering, illegal transition,
 * missing spend-gate hash, or plaintext token leak.
 *
 * @param {object|string} orderOrId
 * @param {{ storePath?: string }} [opts]
 * @returns {{ ok: boolean, valid: boolean, order_id: string|null, event_count: number, head_hash: string|null, errors: string[] }}
 */
export function verifyOrderAuditChain(orderOrId, opts = {}) {
  let order = orderOrId
  if (typeof orderOrId === 'string') {
    const ledger = readRawLedger(opts?.storePath)
    order = ledger.orders.find((o) => o && o.order_id === orderOrId.trim()) || null
    if (!order) {
      throw new OrderNotFoundError(`Order not found: "${orderOrId}"`)
    }
  }

  const errors = []
  if (!order || typeof order !== 'object') {
    return {
      ok: false,
      valid: false,
      order_id: null,
      event_count: 0,
      head_hash: null,
      errors: ['Order object is missing or invalid'],
    }
  }

  const oid = typeof order.order_id === 'string' ? order.order_id : null
  if (!oid || !ORDER_ID_RE.test(oid)) {
    errors.push(`Invalid or missing order_id: ${String(oid)}`)
  }
  if (order.schema !== ORDER_SCHEMA_VERSION) {
    errors.push(`Unexpected order schema "${String(order.schema)}" (expected "${ORDER_SCHEMA_VERSION}")`)
  }
  if (Object.prototype.hasOwnProperty.call(order, 'spend_approval_token')) {
    errors.push('Plaintext spend_approval_token must never be stored on order record')
  }

  let estCents = null
  try {
    estCents = parseMoneyToCents(order.estimated_landed_usd, 'estimated_landed_usd')
  } catch (err) {
    errors.push(`Invalid order estimated_landed_usd: ${err.message}`)
  }

  const events = Array.isArray(order.events) ? order.events : []
  if (events.length === 0) {
    errors.push('Audit chain is empty (missing genesis QUOTED event)')
    return {
      ok: false,
      valid: false,
      order_id: oid,
      event_count: 0,
      head_hash: null,
      errors,
    }
  }

  let expectedPrev = GENESIS_PREV_HASH
  let expectedFrom = null
  let lastHash = null
  let lastState = null

  for (let i = 0; i < events.length; i += 1) {
    const ev = events[i]
    const expectedSeq = i + 1
    if (!ev || typeof ev !== 'object') {
      errors.push(`Corrupted event entry at index ${i}`)
      continue
    }
    if (Object.prototype.hasOwnProperty.call(ev, 'spend_approval_token')) {
      errors.push(`Plaintext spend_approval_token leaked at seq=${expectedSeq}`)
    }
    if (Number(ev.seq) !== expectedSeq) {
      errors.push(`Non-contiguous sequence number at index ${expectedSeq}: got seq=${ev.seq}`)
    }
    if (ev.order_id !== oid) {
      errors.push(`Event order_id mismatch at seq=${expectedSeq}: got "${ev.order_id}", expected "${oid}"`)
    }
    if (ev.prev_hash !== expectedPrev) {
      errors.push(`Broken prev_hash link at seq=${expectedSeq}: expected ${expectedPrev}, got ${ev.prev_hash}`)
    }
    if ((ev.from_state ?? null) !== expectedFrom) {
      errors.push(
        `State continuity mismatch at seq=${expectedSeq}: expected from_state=${String(expectedFrom)}, got ${String(ev.from_state)}`,
      )
    }
    if (expectedSeq === 1) {
      if (ev.to_state !== 'QUOTED') {
        errors.push(`Genesis event must land in QUOTED, got ${String(ev.to_state)}`)
      }
    } else {
      const allowed = ALLOWED_TRANSITIONS[ev.from_state] || []
      if (!allowed.includes(ev.to_state)) {
        errors.push(`Disallowed transition recorded at seq=${expectedSeq}: ${ev.from_state} -> ${ev.to_state}`)
      }
    }

    if (SPEND_GATED_STATES.has(ev.to_state)) {
      if (!SHA256_HEX_RE.test(String(ev.spend_approval_token_sha256 || ''))) {
        errors.push(`Spend-gated transition ${ev.to_state} at seq=${expectedSeq} missing valid 64-hex spend_approval_token_sha256`)
      }
      if (!ev.approved_by || !String(ev.approved_by).trim()) {
        errors.push(`Spend-gated transition ${ev.to_state} at seq=${expectedSeq} missing approved_by`)
      }
      try {
        const maxCents = parseMoneyToCents(ev.max_spend_usd, 'max_spend_usd')
        if (estCents !== null && maxCents < estCents) {
          errors.push(
            `Spend-gated transition ${ev.to_state} at seq=${expectedSeq} has max_spend_usd (${ev.max_spend_usd}) < estimated_landed_usd (${order.estimated_landed_usd})`,
          )
        }
      } catch (err) {
        errors.push(`Spend-gated transition ${ev.to_state} at seq=${expectedSeq} has invalid max_spend_usd: ${err.message}`)
      }
    }

    const recomputed = computeTransitionEventHash({
      order_id: ev.order_id,
      seq: ev.seq,
      prev_hash: ev.prev_hash,
      from_state: ev.from_state ?? null,
      to_state: ev.to_state,
      timestamp: ev.timestamp,
      actor: ev.actor,
      note: ev.note ?? null,
      tracking_number: ev.tracking_number ?? null,
      carrier: ev.carrier ?? null,
      evidence_sha256: ev.evidence_sha256 ?? null,
      consolidation_bundle_id: ev.consolidation_bundle_id ?? null,
      approved_by: ev.approved_by ?? null,
      max_spend_usd: ev.max_spend_usd ?? null,
      spend_approval_token_sha256: ev.spend_approval_token_sha256 ?? null,
    })

    if (recomputed !== ev.event_hash) {
      errors.push(`Event hash tamper detected at seq=${expectedSeq}: recomputed ${recomputed}, stored ${ev.event_hash}`)
    }

    expectedPrev = ev.event_hash
    expectedFrom = ev.to_state
    lastHash = ev.event_hash
    lastState = ev.to_state
  }

  if (order.head_hash !== lastHash) {
    errors.push(`Order head_hash mismatch: order.head_hash=${order.head_hash} != last event ${lastHash}`)
  }
  if (order.state !== lastState) {
    errors.push(`Order state mismatch: order.state=${order.state} != last event to_state=${lastState}`)
  }

  const valid = errors.length === 0
  return {
    ok: valid,
    valid,
    order_id: oid,
    event_count: events.length,
    head_hash: lastHash,
    errors,
  }
}

function enrichOrderView(rawOrder, allOrders = [], { includeEvents = true, includeChildren = false } = {}) {
  const chain = verifyOrderAuditChain(rawOrder)
  const copy = {
    ...rawOrder,
    schema: ORDER_SCHEMA_VERSION,
    is_terminal: TERMINAL_ORDER_STATES.has(rawOrder.state),
    allowed_next_states: [...(ALLOWED_TRANSITIONS[rawOrder.state] || [])],
    audit_chain_valid: chain.valid,
    audit_chain: chain,
  }
  if (includeEvents) {
    copy.events = (rawOrder.events || []).map((e) => ({ ...e }))
  } else {
    delete copy.events
  }
  if (includeChildren && rawOrder.order_kind === 'assembly') {
    copy.children = allOrders
      .filter((o) => o && o.order_kind === 'sub_order' && o.assembly_order_id === rawOrder.order_id)
      .map((child) => enrichOrderView(child, [], { includeEvents, includeChildren: false }))
  }
  return copy
}

function buildGenesisOrder({
  orderId,
  orderKind,
  assemblyOrderId = null,
  partId = null,
  title,
  providerId,
  processName,
  region,
  quoteSource,
  destinationCountry,
  estimatedLandedUsd,
  consolidationBundleId = null,
  consolidationHubProvider = null,
  quoteSnapshot = {},
  actor = 'router',
  note = 'Order created in QUOTED state',
}) {
  const nowIso = utcNowIso()
  const eventHash = computeTransitionEventHash({
    order_id: orderId,
    seq: 1,
    prev_hash: GENESIS_PREV_HASH,
    from_state: null,
    to_state: 'QUOTED',
    timestamp: nowIso,
    actor,
    note,
    tracking_number: null,
    carrier: null,
    evidence_sha256: null,
    consolidation_bundle_id: consolidationBundleId,
    approved_by: null,
    max_spend_usd: null,
    spend_approval_token_sha256: null,
  })

  const genesisEvent = {
    schema: ORDER_EVENT_SCHEMA_VERSION,
    order_id: orderId,
    seq: 1,
    prev_hash: GENESIS_PREV_HASH,
    event_hash: eventHash,
    from_state: null,
    to_state: 'QUOTED',
    timestamp: nowIso,
    actor,
    note,
    tracking_number: null,
    carrier: null,
    evidence_sha256: null,
    consolidation_bundle_id: consolidationBundleId,
    approved_by: null,
    max_spend_usd: null,
    spend_approval_token_sha256: null,
  }

  return {
    schema: ORDER_SCHEMA_VERSION,
    order_id: orderId,
    order_kind: orderKind,
    assembly_order_id: assemblyOrderId,
    part_id: partId,
    title,
    provider_id: providerId,
    process: processName,
    region,
    quote_source: quoteSource,
    destination_country: destinationCountry,
    currency: 'USD',
    estimated_landed_usd: estimatedLandedUsd,
    max_spend_usd: null,
    approved_by: null,
    spend_approval_token_sha256: null,
    state: 'QUOTED',
    tracking_number: null,
    carrier: null,
    consolidation_bundle_id: consolidationBundleId,
    consolidation_hub_provider: consolidationHubProvider,
    evidence_sha256: null,
    quote_snapshot: stripSecretKeys(quoteSnapshot),
    head_hash: eventHash,
    created_at: nowIso,
    updated_at: nowIso,
    events: [genesisEvent],
  }
}

// ---------------------------------------------------------------------------
// Public Order Ledger APIs
// ---------------------------------------------------------------------------

/**
 * Create a persisted `rwrp.order.v1` order (or parent assembly order + child
 * factory sub-orders) from a single route decision, a multi-part assembly plan
 * (e.g. `node0_full_kit`), or a normalized provider quote.
 *
 * @param {object} routeOrAssembly
 * @param {{
 *   orderId?: string,
 *   order_id?: string,
 *   title?: string,
 *   actor?: string,
 *   note?: string,
 *   destinationCountry?: string,
 *   destination_country?: string,
 *   consolidationBundleId?: string,
 *   consolidation_bundle_id?: string,
 *   storePath?: string,
 * }} [opts]
 * @returns {object} Created `rwrp.order.v1` order (with `children` for assemblies)
 */
export function createOrderFromRoute(routeOrAssembly, opts = {}) {
  if (!routeOrAssembly || typeof routeOrAssembly !== 'object' || Array.isArray(routeOrAssembly)) {
    throw new OrderTrackerError('routeOrAssembly must be a JSON object', 'INVALID_ROUTE_PAYLOAD')
  }

  // Unwrap `{ data: ... }` envelope if passed from UI/API response wrapper
  const payload = (
    routeOrAssembly.data
    && typeof routeOrAssembly.data === 'object'
    && !Array.isArray(routeOrAssembly.parts)
    && !routeOrAssembly.selected
    && !routeOrAssembly.provider_id
  )
    ? routeOrAssembly.data
    : routeOrAssembly

  if (payload.ok === false) {
    throw new OrderTrackerError('Cannot create order from a failed or blocked route/assembly payload', 'ROUTE_BLOCKED')
  }
  if (payload.compliance && payload.compliance.allowed === false) {
    throw new OrderTrackerError('Cannot create order when compliance.allowed is false', 'COMPLIANCE_BLOCKED')
  }

  const ledger = readRawLedger(opts?.storePath)
  const existingIds = new Set(ledger.orders.map((o) => o && o.order_id))
  const cleanActor = cleanOptString(opts?.actor, 120) || 'router'
  const cleanNote = cleanOptString(opts?.note, 500)
  const explicitOrderId = cleanOptString(opts?.orderId ?? opts?.order_id, 64)
  if (explicitOrderId && !ORDER_ID_RE.test(explicitOrderId)) {
    throw new OrderTrackerError(`Invalid order_id format: "${explicitOrderId}"`, 'INVALID_ORDER_ID')
  }

  const isAssembly = Array.isArray(payload.parts) && (
    payload.schema === 'rwrp.assembly_plan.v1'
    || typeof payload.assembly_id === 'string'
    || payload.consolidation !== undefined
  )

  if (isAssembly) {
    if (payload.parts.length === 0) {
      throw new OrderTrackerError('assembly_plan.parts must be a non-empty list', 'INVALID_ASSEMBLY')
    }
    const parentId = explicitOrderId || generateId('ORD-ASM')
    if (existingIds.has(parentId)) {
      throw new OrderTrackerError(`Order already exists: "${parentId}"`, 'DUPLICATE_ORDER_ID')
    }

    const title = cleanOptString(opts?.title || payload.title || payload.assembly_id || parentId, 200) || parentId
    const dest = String(opts?.destinationCountry || opts?.destination_country || payload.destination_country || 'US')
      .trim()
      .toUpperCase()
      .slice(0, 8)
    const rawTotal = payload.recommended_total_usd ?? payload.consolidated_total_usd ?? payload.direct_total_usd
    if (rawTotal === undefined || rawTotal === null) {
      throw new OrderTrackerError('Assembly plan missing total USD amount', 'INVALID_ASSEMBLY')
    }
    const totalUsd = formatCentsUsd(parseMoneyToCents(rawTotal, 'recommended_total_usd'))

    const cons = payload.consolidation && typeof payload.consolidation === 'object' ? payload.consolidation : {}
    const cnApplied = Boolean(cons.applied)
    const cnPartIds = new Set(
      (Array.isArray(cons.cn_part_ids) ? cons.cn_part_ids : (Array.isArray(cons.eligible_cn_part_ids) ? cons.eligible_cn_part_ids : []))
        .map((x) => String(x)),
    )
    const hubProvider = cleanOptString(cons.hub_provider_id || cons.hub_provider, 64) || 'cn_consolidation_hub'
    const bundleId = cleanOptString(opts?.consolidationBundleId ?? opts?.consolidation_bundle_id, 64)
      || (cnApplied ? generateId('CNB') : null)

    const qsum = payload.quote_sources_summary && typeof payload.quote_sources_summary === 'object'
      ? payload.quote_sources_summary
      : {}
    let parentQuoteSource = 'formula_estimate_pre_api'
    if (Number(qsum.live_api || 0) > 0 && Number(qsum.formula_estimate_pre_api || 0) === 0) {
      parentQuoteSource = 'live_api'
    } else if (Number(qsum.formula_estimate_pre_api || 0) === 0 && Number(qsum.local_edge || 0) > 0) {
      parentQuoteSource = 'local_edge'
    }

    const parentOrder = buildGenesisOrder({
      orderId: parentId,
      orderKind: 'assembly',
      assemblyOrderId: parentId,
      partId: null,
      title,
      providerId: cnApplied ? hubProvider : 'multi_provider_assembly',
      processName: 'assembly',
      region: 'GLOBAL',
      quoteSource: parentQuoteSource,
      destinationCountry: dest,
      estimatedLandedUsd: totalUsd,
      consolidationBundleId: bundleId,
      consolidationHubProvider: bundleId ? hubProvider : null,
      quoteSnapshot: {
        assembly_id: payload.assembly_id || null,
        strategy: payload.strategy || null,
        direct_total_usd: payload.direct_total_usd || null,
        consolidated_total_usd: payload.consolidated_total_usd || null,
        consolidation_savings_usd: payload.consolidation_savings_usd || null,
        recommended_total_usd: totalUsd,
        critical_path_lead_days: payload.critical_path_lead_days ?? null,
        part_count: payload.parts.length,
      },
      actor: cleanActor,
      note: cleanNote || `Assembly order created (${payload.parts.length} parts)`,
    })

    const createdChildren = []
    for (let idx = 0; idx < payload.parts.length; idx += 1) {
      const part = payload.parts[idx]
      if (!part || typeof part !== 'object') continue
      const sel = part.selected && typeof part.selected === 'object' ? part.selected : null
      if (!sel || part.ok === false) {
        if (part.optional) continue
        throw new OrderTrackerError(`Assembly part "${part.part_id || idx}" has no selected provider`, 'INVALID_ASSEMBLY')
      }
      const partId = cleanOptString(part.part_id, 80) || `part-${idx + 1}`
      const childPid = String(sel.provider_id || '').trim().toLowerCase()
      const childProc = String(part.process || sel.process || '').trim().toLowerCase()
      if (!childPid || !childProc) {
        throw new OrderTrackerError(`Assembly part "${partId}" missing provider_id or process`, 'INVALID_ASSEMBLY')
      }
      const childQs = VALID_QUOTE_SOURCES.has(sel.quote_source) ? sel.quote_source : 'formula_estimate_pre_api'
      const childRegion = String(sel.region || 'GLOBAL').trim().toUpperCase()
      const childAmount = formatCentsUsd(parseMoneyToCents(sel.estimated_landed_usd, `${partId}.estimated_landed_usd`))
      const inBundle = Boolean(bundleId && (cnPartIds.has(partId) || (cnApplied && childRegion === 'CN')))
      const suffix = `-P${idx + 1}`
      const childOrderId = `${parentId.slice(0, 64 - suffix.length)}${suffix}`
      if (existingIds.has(childOrderId)) {
        throw new OrderTrackerError(`Sub-order already exists: "${childOrderId}"`, 'DUPLICATE_ORDER_ID')
      }
      existingIds.add(childOrderId)

      createdChildren.push(
        buildGenesisOrder({
          orderId: childOrderId,
          orderKind: 'sub_order',
          assemblyOrderId: parentId,
          partId,
          title: cleanOptString(part.name || sel.display_name || partId, 200) || partId,
          providerId: childPid,
          processName: childProc,
          region: childRegion,
          quoteSource: childQs,
          destinationCountry: dest,
          estimatedLandedUsd: childAmount,
          consolidationBundleId: inBundle ? bundleId : null,
          consolidationHubProvider: inBundle ? hubProvider : null,
          quoteSnapshot: sel,
          actor: cleanActor,
          note: `Sub-order for ${partId} under ${parentId}`,
        }),
      )
    }

    ledger.orders.push(parentOrder, ...createdChildren)
    writeRawLedger(ledger, opts?.storePath)
    return enrichOrderView(parentOrder, ledger.orders, { includeEvents: true, includeChildren: true })
  }

  // Single-part RouteDecision or direct ProviderQuote
  const selected = payload.selected && typeof payload.selected === 'object' ? payload.selected : payload
  const providerId = String(selected.provider_id || payload.provider_id || '').trim().toLowerCase()
  const processName = String(payload.process || selected.process || '').trim().toLowerCase()
  if (!providerId) {
    throw new OrderTrackerError('provider_id is required to create an order', 'INVALID_ROUTE_PAYLOAD')
  }
  if (!processName) {
    throw new OrderTrackerError('process is required to create an order', 'INVALID_ROUTE_PAYLOAD')
  }
  const rawAmount = selected.estimated_landed_usd ?? payload.estimated_landed_usd
  if (rawAmount === undefined || rawAmount === null) {
    throw new OrderTrackerError('estimated_landed_usd is required to create an order', 'INVALID_ROUTE_PAYLOAD')
  }
  const amountUsd = formatCentsUsd(parseMoneyToCents(rawAmount, 'estimated_landed_usd'))

  const quoteSource = String(selected.quote_source || payload.quote_source || 'formula_estimate_pre_api').trim()
  if (!VALID_QUOTE_SOURCES.has(quoteSource)) {
    throw new OrderTrackerError(
      `Invalid quote_source "${quoteSource}"; expected one of: ${[...VALID_QUOTE_SOURCES].join(', ')}`,
      'INVALID_QUOTE_SOURCE',
    )
  }

  const orderId = explicitOrderId || generateId('ORD')
  if (existingIds.has(orderId)) {
    throw new OrderTrackerError(`Order already exists: "${orderId}"`, 'DUPLICATE_ORDER_ID')
  }

  const region = String(selected.region || payload.region || 'GLOBAL').trim().toUpperCase()
  const dest = String(opts?.destinationCountry || opts?.destination_country || payload.destination_country || 'US')
    .trim()
    .toUpperCase()
    .slice(0, 8)
  const title = cleanOptString(opts?.title || payload.title || selected.display_name || `${providerId} ${processName} order`, 200)
    || `${providerId} ${processName}`
  const bundleId = cleanOptString(opts?.consolidationBundleId ?? opts?.consolidation_bundle_id, 64)
  const hubProvider = bundleId ? 'cn_consolidation_hub' : null

  const order = buildGenesisOrder({
    orderId,
    orderKind: 'single',
    assemblyOrderId: null,
    partId: cleanOptString(payload.part_id, 80),
    title,
    providerId,
    processName,
    region,
    quoteSource,
    destinationCountry: dest,
    estimatedLandedUsd: amountUsd,
    consolidationBundleId: bundleId,
    consolidationHubProvider: hubProvider,
    quoteSnapshot: selected,
    actor: cleanActor,
    note: cleanNote || 'Order created in QUOTED state',
  })

  ledger.orders.push(order)
  writeRawLedger(ledger, opts?.storePath)
  return enrichOrderView(order, ledger.orders, { includeEvents: true, includeChildren: false })
}

/**
 * List persisted orders (newest first) with audit-chain verification flags.
 *
 * @param {{
 *   state?: string,
 *   activeOnly?: boolean,
 *   orderKind?: string,
 *   assemblyOrderId?: string,
 *   includeEvents?: boolean,
 *   includeChildren?: boolean,
 *   storePath?: string,
 * }} [opts]
 * @returns {Array<object>}
 */
export function listOrders(opts = {}) {
  const ledger = readRawLedger(opts?.storePath)
  const includeEvents = opts?.includeEvents !== false
  const includeChildren = Boolean(opts?.includeChildren)

  let filtered = ledger.orders.filter((o) => o && typeof o === 'object')
  if (opts?.state) {
    const targetState = String(opts.state).trim().toUpperCase()
    filtered = filtered.filter((o) => o.state === targetState)
  }
  if (opts?.activeOnly) {
    filtered = filtered.filter((o) => !TERMINAL_ORDER_STATES.has(o.state))
  }
  if (opts?.orderKind) {
    const targetKind = String(opts.orderKind).trim().toLowerCase()
    filtered = filtered.filter((o) => o.order_kind === targetKind)
  }
  if (opts?.assemblyOrderId) {
    const targetAsm = String(opts.assemblyOrderId).trim()
    filtered = filtered.filter((o) => o.assembly_order_id === targetAsm)
  }

  return filtered
    .map((o) => enrichOrderView(o, ledger.orders, { includeEvents, includeChildren }))
    .sort((a, b) => String(b.updated_at || '').localeCompare(String(a.updated_at || '')))
}

/**
 * Retrieve a single order by ID (with events, children for assemblies, and chain status).
 * Returns `null` if not found (unless `opts.throwIfNotFound: true`).
 *
 * @param {string} orderId
 * @param {{ includeEvents?: boolean, includeChildren?: boolean, throwIfNotFound?: boolean, storePath?: string }} [opts]
 * @returns {object|null}
 */
export function getOrder(orderId, opts = {}) {
  const oid = cleanOptString(orderId, 64)
  if (!oid) {
    if (opts?.throwIfNotFound) throw new OrderNotFoundError('order_id is required')
    return null
  }
  const ledger = readRawLedger(opts?.storePath)
  const found = ledger.orders.find((o) => o && o.order_id === oid)
  if (!found) {
    if (opts?.throwIfNotFound) throw new OrderNotFoundError(`Order not found: "${oid}"`)
    return null
  }
  return enrichOrderView(found, ledger.orders, {
    includeEvents: opts?.includeEvents !== false,
    includeChildren: opts?.includeChildren !== false,
  })
}

/**
 * Advance an order along the 12-state `rwrp.order.v1` FSM with fail-closed Human
 * Spend Gate (`APPROVED` / `PLACED`) and tamper-evident SHA-256 event chaining.
 *
 * @param {string} orderId
 * @param {string} nextState
 * @param {{
 *   actor?: string,
 *   note?: string,
 *   spend_approval_token?: string,
 *   spendApprovalToken?: string,
 *   approved_by?: string,
 *   approvedBy?: string,
 *   max_spend_usd?: string|number,
 *   maxSpendUsd?: string|number,
 *   tracking_number?: string,
 *   trackingNumber?: string,
 *   carrier?: string,
 *   evidence_sha256?: string,
 *   evidenceSha256?: string,
 *   consolidation_bundle_id?: string,
 *   consolidationBundleId?: string,
 *   consolidation_hub_provider?: string,
 *   consolidationHubProvider?: string,
 *   storePath?: string,
 * }} [opts]
 * @returns {object} Updated `rwrp.order.v1` order with verified audit chain
 */
export function advanceOrder(orderId, nextState, opts = {}) {
  const oid = cleanOptString(orderId, 64)
  if (!oid) throw new OrderNotFoundError('order_id is required')

  const target = String(nextState || '').trim().toUpperCase()
  if (!ORDER_STATES.includes(target)) {
    throw new InvalidTransitionError(
      `Unknown target order state "${nextState}"; expected one of: ${ORDER_STATES.join(', ')}`,
    )
  }

  const ledger = readRawLedger(opts?.storePath)
  const idx = ledger.orders.findIndex((o) => o && o.order_id === oid)
  if (idx < 0) {
    throw new OrderNotFoundError(`Order not found: "${oid}"`)
  }

  const order = ledger.orders[idx]
  const currentState = order.state
  const allowedNext = ALLOWED_TRANSITIONS[currentState] || []
  if (!allowedNext.includes(target)) {
    throw new InvalidTransitionError(
      `Illegal order transition ${currentState} -> ${target} for ${oid}; allowed next states: [${allowedNext.join(', ')}]`,
    )
  }

  const estCents = parseMoneyToCents(order.estimated_landed_usd, 'estimated_landed_usd')
  let evApprovedBy = null
  let evMaxSpend = null
  let evTokenSha256 = null

  // Fail-closed Human Spend Gate for APPROVED and PLACED
  if (SPEND_GATED_STATES.has(target)) {
    const rawToken = opts?.spend_approval_token ?? opts?.spendApprovalToken
    if (typeof rawToken !== 'string' || !rawToken.trim()) {
      throw new SpendGateError(
        `Transition to ${target} blocked by Human Spend Gate: non-empty spend_approval_token is required`,
      )
    }
    const cleanApprover = cleanOptString(opts?.approved_by ?? opts?.approvedBy, 120)
    if (!cleanApprover) {
      throw new SpendGateError(
        `Transition to ${target} blocked by Human Spend Gate: non-empty approved_by is required`,
      )
    }
    const rawMaxSpend = opts?.max_spend_usd ?? opts?.maxSpendUsd
    if (rawMaxSpend === undefined || rawMaxSpend === null || String(rawMaxSpend).trim() === '') {
      throw new SpendGateError(
        `Transition to ${target} blocked by Human Spend Gate: max_spend_usd is required`,
      )
    }
    let maxCents
    try {
      maxCents = parseMoneyToCents(rawMaxSpend, 'max_spend_usd')
    } catch (err) {
      throw new SpendGateError(`Transition to ${target} blocked by Human Spend Gate: ${err.message}`)
    }
    if (maxCents < estCents) {
      throw new SpendGateError(
        `Transition to ${target} blocked by Human Spend Gate: max_spend_usd ($${formatCentsUsd(maxCents)}) < estimated_landed_usd ($${formatCentsUsd(estCents)})`,
      )
    }
    evApprovedBy = cleanApprover
    evMaxSpend = formatCentsUsd(maxCents)
    // Store ONLY the 64-hex SHA-256 digest of the approval token — never plaintext.
    evTokenSha256 = sha256Hex(rawToken.trim())
  }

  const events = Array.isArray(order.events) ? order.events : []
  if (events.length === 0) {
    throw new OrderTrackerError(`Audit chain corrupted: missing genesis event for ${oid}`, 'CORRUPTED_CHAIN')
  }
  const lastEvent = events[events.length - 1]
  const nextSeq = Number(lastEvent.seq) + 1
  const prevHash = lastEvent.event_hash
  const nowIso = utcNowIso()

  const cleanActor = cleanOptString(opts?.actor, 120) || 'operator'
  const cleanNote = cleanOptString(opts?.note, 500)
  const cleanTracking = cleanOptString(opts?.tracking_number ?? opts?.trackingNumber, 120)
  const cleanCarrier = cleanOptString(opts?.carrier, 80)
  const cleanEvidence = validateEvidenceSha256(opts?.evidence_sha256 ?? opts?.evidenceSha256)
  const cleanBundle = cleanOptString(opts?.consolidation_bundle_id ?? opts?.consolidationBundleId, 64)
  const effectiveBundle = cleanBundle || order.consolidation_bundle_id || null
  const cleanHub = cleanOptString(opts?.consolidation_hub_provider ?? opts?.consolidationHubProvider, 64)
  const effectiveHub = cleanHub
    || order.consolidation_hub_provider
    || ((effectiveBundle || target === 'CONSOLIDATION_INBOUND' || target === 'CONSOLIDATION_OUTBOUND') ? 'cn_consolidation_hub' : null)

  const eventHash = computeTransitionEventHash({
    order_id: oid,
    seq: nextSeq,
    prev_hash: prevHash,
    from_state: currentState,
    to_state: target,
    timestamp: nowIso,
    actor: cleanActor,
    note: cleanNote,
    tracking_number: cleanTracking,
    carrier: cleanCarrier,
    evidence_sha256: cleanEvidence,
    consolidation_bundle_id: effectiveBundle,
    approved_by: evApprovedBy,
    max_spend_usd: evMaxSpend,
    spend_approval_token_sha256: evTokenSha256,
  })

  const nextEvent = {
    schema: ORDER_EVENT_SCHEMA_VERSION,
    order_id: oid,
    seq: nextSeq,
    prev_hash: prevHash,
    event_hash: eventHash,
    from_state: currentState,
    to_state: target,
    timestamp: nowIso,
    actor: cleanActor,
    note: cleanNote,
    tracking_number: cleanTracking,
    carrier: cleanCarrier,
    evidence_sha256: cleanEvidence,
    consolidation_bundle_id: effectiveBundle,
    approved_by: evApprovedBy,
    max_spend_usd: evMaxSpend,
    spend_approval_token_sha256: evTokenSha256,
  }

  const updatedOrder = {
    ...order,
    state: target,
    tracking_number: cleanTracking || order.tracking_number || null,
    carrier: cleanCarrier || order.carrier || null,
    evidence_sha256: cleanEvidence || order.evidence_sha256 || null,
    consolidation_bundle_id: effectiveBundle,
    consolidation_hub_provider: effectiveHub,
    approved_by: evApprovedBy || order.approved_by || null,
    max_spend_usd: evMaxSpend || order.max_spend_usd || null,
    spend_approval_token_sha256: evTokenSha256 || order.spend_approval_token_sha256 || null,
    head_hash: eventHash,
    updated_at: nowIso,
    events: [...events, nextEvent],
  }

  ledger.orders[idx] = updatedOrder
  writeRawLedger(ledger, opts?.storePath)
  return enrichOrderView(updatedOrder, ledger.orders, {
    includeEvents: true,
    includeChildren: updatedOrder.order_kind === 'assembly',
  })
}

// ---------------------------------------------------------------------------
// 2.5D Global World Map Geographic Milestone Projection (`0..860 x 0..410`)
// ---------------------------------------------------------------------------

function resolveDestinationBeacon(countryCode) {
  const cc = String(countryCode || 'US').trim().toUpperCase()
  if (['CN', 'HK', 'TW', 'SG', 'JP', 'KR'].includes(cc)) return REGION_BEACONS.cn
  if (['DE', 'GB', 'UK', 'FR', 'NL', 'IT', 'ES', 'SE', 'CH', 'PL', 'AT', 'BE', 'EU'].includes(cc)) {
    return REGION_BEACONS.eu
  }
  return REGION_BEACONS.us
}

function resolveOriginNode(order) {
  const pid = String(order.provider_id || '').trim().toLowerCase()
  if (WORLD_PROVIDER_COORDS[pid]) {
    return { nodeId: pid, ...WORLD_PROVIDER_COORDS[pid] }
  }
  const region = String(order.region || '').trim().toUpperCase()
  if (region === 'LOCAL') return REGION_BEACONS.local
  if (region === 'CN') return REGION_BEACONS.cn
  if (region === 'EU') return REGION_BEACONS.eu
  return REGION_BEACONS.us
}

function interpolatePoint(a, b, t) {
  const clamped = Math.max(0, Math.min(1, t))
  return {
    x: Number((a.x + (b.x - a.x) * clamped).toFixed(1)),
    y: Number((a.y + (b.y - a.y) * clamped).toFixed(1)),
  }
}

/**
 * Return compact geographic stage markers for active orders on the 2.5D World Map.
 *
 * Coordinates match `assets/iso-world-map.js` (`0..860 x 0..410`):
 *   - Factory/quoted/production states sit at the provider's geographic hub.
 *   - `SHIPPED` sits mid-corridor toward the consolidation hub or destination.
 *   - `CONSOLIDATION_INBOUND` sits at `cn_consolidation_hub` `[722, 214]`.
 *   - `CONSOLIDATION_OUTBOUND` sits along the international corridor to destination.
 *   - `DELIVERED` / `METROLOGY_PASS` sits at the destination / dispatch beacon.
 *
 * @param {{
 *   orders?: Array<object>,
 *   includeCompleted?: boolean,
 *   includeTerminal?: boolean,
 *   includeAssemblies?: boolean,
 *   storePath?: string,
 * }} [opts]
 * @returns {Array<object>}
 */
export function getActiveWorldMapMilestones(opts = {}) {
  const sourceOrders = Array.isArray(opts?.orders)
    ? opts.orders
    : readRawLedger(opts?.storePath).orders

  const includeCompleted = Boolean(opts?.includeCompleted || opts?.includeTerminal)
  const includeCancelled = Boolean(opts?.includeTerminal)
  const includeAssemblies = opts?.includeAssemblies !== false

  const markers = []
  for (const order of sourceOrders) {
    if (!order || typeof order !== 'object') continue
    if (order.state === 'CANCELLED' && !includeCancelled) continue
    if (order.state === 'METROLOGY_PASS' && !includeCompleted) continue
    if (!includeAssemblies && order.order_kind === 'assembly') continue

    const origin = resolveOriginNode(order)
    const hub = { nodeId: 'cn_consolidation_hub', ...WORLD_PROVIDER_COORDS.cn_consolidation_hub }
    const dest = order.region === 'LOCAL' ? REGION_BEACONS.local : resolveDestinationBeacon(order.destination_country)
    const usesHub = Boolean(order.consolidation_bundle_id || order.consolidation_hub_provider)
    const stageMeta = STATE_STAGE_META[order.state] || {
      stage: 'unknown',
      labelEn: order.state,
      labelZh: order.state,
      progressPct: 0,
    }

    let pos = { x: origin.x, y: origin.y }
    let activeNodeId = origin.nodeId
    let regionId = origin.regionId

    if (order.state === 'SHIPPED') {
      const target = usesHub ? hub : dest
      pos = interpolatePoint(origin, target, 0.5)
      activeNodeId = usesHub ? 'cn_consolidation_hub' : dest.nodeId
      regionId = target.regionId
    } else if (order.state === 'CONSOLIDATION_INBOUND') {
      pos = { x: hub.x, y: hub.y }
      activeNodeId = 'cn_consolidation_hub'
      regionId = 'cn'
    } else if (order.state === 'CONSOLIDATION_OUTBOUND') {
      pos = interpolatePoint(hub, dest, 0.55)
      activeNodeId = dest.nodeId
      regionId = dest.regionId
    } else if (order.state === 'DELIVERED' || order.state === 'METROLOGY_PASS') {
      pos = { x: dest.x, y: dest.y }
      activeNodeId = dest.nodeId
      regionId = dest.regionId
    }

    const chain = verifyOrderAuditChain(order)
    markers.push({
      order_id: order.order_id,
      order_kind: order.order_kind,
      assembly_order_id: order.assembly_order_id || null,
      part_id: order.part_id || null,
      title: order.title,
      provider_id: order.provider_id,
      active_node_id: activeNodeId,
      state: order.state,
      stage: stageMeta.stage,
      stage_label_en: stageMeta.labelEn,
      stage_label_zh: stageMeta.labelZh,
      progress_pct: stageMeta.progressPct,
      region_id: regionId,
      destination_country: order.destination_country,
      x: pos.x,
      y: pos.y,
      origin: { node_id: origin.nodeId, x: origin.x, y: origin.y, region_id: origin.regionId },
      destination: { node_id: dest.nodeId, x: dest.x, y: dest.y, region_id: dest.regionId },
      estimated_landed_usd: order.estimated_landed_usd,
      tracking_number: order.tracking_number || null,
      carrier: order.carrier || null,
      consolidation_bundle_id: order.consolidation_bundle_id || null,
      audit_chain_valid: chain.valid,
      updated_at: order.updated_at,
    })
  }

  return markers.sort((a, b) => String(b.updated_at || '').localeCompare(String(a.updated_at || '')))
}

export default {
  ORDER_SCHEMA_VERSION,
  ORDER_EVENT_SCHEMA_VERSION,
  ORDER_LEDGER_SCHEMA_VERSION,
  GENESIS_PREV_HASH,
  ORDER_STATES,
  TERMINAL_ORDER_STATES,
  SPEND_GATED_STATES,
  VALID_QUOTE_SOURCES,
  VALID_ORDER_KINDS,
  ALLOWED_TRANSITIONS,
  OrderTrackerError,
  InvalidTransitionError,
  SpendGateError,
  OrderNotFoundError,
  resolveOrdersStorePath,
  computeTransitionEventHash,
  createOrderFromRoute,
  listOrders,
  getOrder,
  advanceOrder,
  verifyOrderAuditChain,
  getActiveWorldMapMilestones,
}

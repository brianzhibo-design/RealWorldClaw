/**
 * RealWorldClaw (RWC) Local Open-Hardware Machine Fleet Adapter Engine
 *
 * Zero-dependency Node built-in module managing the local open-hardware machine
 * fleet stored atomically in `~/.rwc-fleet.json` (mode `0600`, symlink-refused,
 * overridable via `RWC_FLEET_CONFIG_PATH`).
 *
 * Supported machine protocols:
 *   - `bambu_local` : Local Bambu Lab LAN printer / bridge
 *   - `moonraker`   : RWC Fab-0 / Klipper / Moonraker HTTP API
 *   - `octoprint`   : OctoPrint REST API (`X-Api-Key`)
 *   - `prusalink`   : PrusaLink v1 REST API (`X-Api-Key` or `Bearer`)
 *   - `grblhal`     : RWC Mill-0 / grblHAL / GRBL CNC HTTP bridge
 *   - `filament0`   : RWC Filament-0 pulltruder/extruder serial/HTTP bridge
 *
 * Security invariants (fail-closed):
 *   - `validateDeviceEndpoint(url, allowLan)` blocks `file://`, non-HTTP(S)
 *     schemes, embedded URL credentials, metadata / link-local / CGNAT /
 *     multicast / reserved / obfuscated / IPv4-mapped IPv6 addresses, and
 *     public plaintext HTTP. Loopback is allowed; RFC-1918 / `.local` LAN
 *     endpoints require explicit `allowLan: true`; public hosts require HTTPS.
 *   - DNS resolution is verified at connect time via a custom `lookup` guard
 *     to defeat DNS rebinding, and HTTP 3xx redirects are never followed.
 *   - API keys are persisted only in the `0600` fleet file, NEVER returned by
 *     `listDevices()`, `upsertDevice()`, or `probeDeviceStatus()` (which expose
 *     only `has_api_key: true/false`), and scrubbed from all error messages.
 */

import { randomBytes } from 'node:crypto'
import dns from 'node:dns'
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
import http from 'node:http'
import https from 'node:https'
import net from 'node:net'
import os from 'node:os'
import path from 'node:path'

export const FLEET_SCHEMA_VERSION = 'rwc.fleet.v1'
export const DEFAULT_PROBE_TIMEOUT_MS = 2500
export const MAX_PROBE_RESPONSE_BYTES = 512 * 1024
export const MAX_FLEET_FILE_BYTES = 1024 * 1024
export const HARD_MAX_NOZZLE_TEMP_C = 260.0
export const HARD_MAX_BED_TEMP_C = 100.0
export const HARD_MAX_FILAMENT0_TEMP_C = 265.0
export const HARD_MAX_VOLTAGE_V = 48.0

export const SUPPORTED_PROTOCOLS = Object.freeze([
  'bambu_local',
  'moonraker',
  'octoprint',
  'prusalink',
  'grblhal',
  'filament0',
])

const PROTOCOL_ALIASES = Object.freeze({
  bambu_local: 'bambu_local',
  bambu: 'bambu_local',
  'bambu-lan': 'bambu_local',
  moonraker: 'moonraker',
  klipper: 'moonraker',
  'fab-0': 'moonraker',
  fab0: 'moonraker',
  octoprint: 'octoprint',
  prusalink: 'prusalink',
  prusa: 'prusalink',
  grblhal: 'grblhal',
  grbl: 'grblhal',
  'mill-0': 'grblhal',
  mill0: 'grblhal',
  filament0: 'filament0',
  'filament-0': 'filament0',
})

export const PROTOCOL_LABELS = Object.freeze({
  bambu_local: 'Bambu Local',
  moonraker: 'Klipper / Moonraker (RWC Fab-0)',
  octoprint: 'OctoPrint',
  prusalink: 'PrusaLink',
  grblhal: 'grblHAL CNC (RWC Mill-0)',
  filament0: 'RWC Filament-0 Bridge',
})

const SAFE_DEVICE_ID_RE = /^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$/
const SAFE_SERIAL_PORT_RE = /^(?:\/dev\/(?:tty|cu)\.[A-Za-z0-9._-]+|\/dev\/tty(?:USB|ACM|AMA|S)[0-9]+|COM[0-9]{1,3})$/

const BLOCKED_HOSTNAMES = new Set([
  'metadata',
  'metadata.google.internal',
  'metadata.goog',
  'instance-data',
  '169.254.169.254',
  '169.254.170.2',
  'fd00:ec2::254',
  '0.0.0.0',
])

const BLOCKED_HOST_SUFFIXES = ['.internal']
const LAN_HOST_SUFFIXES = ['.local', '.lan', '.home.arpa']
const LOOPBACK_HOSTS = new Set(['127.0.0.1', 'localhost', '::1'])

export class UnsafeEndpointError extends Error {
  constructor(message) {
    super(message)
    this.name = 'UnsafeEndpointError'
    this.code = 'UNSAFE_ENDPOINT'
  }
}

export class FleetStoreError extends Error {
  constructor(message, code = 'FLEET_STORE_ERROR') {
    super(message)
    this.name = 'FleetStoreError'
    this.code = code
  }
}

function hasControlChars(str) {
  for (let i = 0; i < str.length; i += 1) {
    const c = str.charCodeAt(i)
    if (c < 0x20 || c === 0x7f) return true
  }
  return false
}

function cleanString(value, { field = 'field', maxLen = 160, required = false } = {}) {
  if (value === undefined || value === null) {
    if (required) throw new FleetStoreError(`${field} is required`, 'INVALID_DEVICE_SPEC')
    return null
  }
  const s = String(value).trim()
  if (!s) {
    if (required) throw new FleetStoreError(`${field} must be a non-empty string`, 'INVALID_DEVICE_SPEC')
    return null
  }
  if (hasControlChars(s)) {
    throw new FleetStoreError(`${field} contains forbidden control characters`, 'INVALID_DEVICE_SPEC')
  }
  return s.slice(0, maxLen)
}

function optFiniteNumber(value, digits = 2) {
  if (value === undefined || value === null || typeof value === 'boolean') return null
  const num = Number(value)
  if (!Number.isFinite(num)) return null
  if (digits === null) return num
  const factor = 10 ** digits
  return Math.round(num * factor) / factor
}

export function normalizeProtocol(protocol) {
  if (typeof protocol !== 'string' || !protocol.trim()) {
    throw new FleetStoreError(
      `protocol must be one of: ${SUPPORTED_PROTOCOLS.join(', ')}`,
      'INVALID_PROTOCOL',
    )
  }
  const canon = PROTOCOL_ALIASES[protocol.trim().toLowerCase()]
  if (!canon) {
    throw new FleetStoreError(
      `Unsupported machine protocol "${protocol}"; expected one of: ${SUPPORTED_PROTOCOLS.join(', ')}`,
      'INVALID_PROTOCOL',
    )
  }
  return canon
}

export function resolveFleetConfigPath(overridePath) {
  const raw = (overridePath || process.env.RWC_FLEET_CONFIG_PATH || '').trim()
  if (raw) {
    if (raw === '~') return os.homedir()
    if (raw.startsWith('~/') || raw.startsWith('~\\')) {
      return path.join(os.homedir(), raw.slice(2))
    }
    return path.resolve(raw)
  }
  return path.join(os.homedir(), '.rwc-fleet.json')
}

// ---------------------------------------------------------------------------
// Strict Fail-Closed URL & SSRF Guard
// ---------------------------------------------------------------------------

function extractRawAuthorityHost(rawUrl) {
  const schemeIdx = rawUrl.indexOf('://')
  if (schemeIdx < 0) return ''
  let rest = rawUrl.slice(schemeIdx + 3)
  const slashIdx = rest.search(/[/?#]/)
  if (slashIdx >= 0) rest = rest.slice(0, slashIdx)
  if (rest.includes('@')) return ''
  if (rest.startsWith('[')) {
    const closeIdx = rest.indexOf(']')
    return closeIdx > 0 ? rest.slice(1, closeIdx) : ''
  }
  const colonIdx = rest.lastIndexOf(':')
  return colonIdx >= 0 ? rest.slice(0, colonIdx) : rest
}

function isObfuscatedNumericHost(rawHost) {
  const host = String(rawHost || '').trim().toLowerCase()
  if (!host || host.includes(':')) return false
  const parts = host.split('.')
  if (parts.some((p) => !p)) return false
  const allNumeric = parts.every((p) => /^(?:0x[0-9a-f]+|[0-9]+)$/.test(p))
  if (!allNumeric) return false
  // Canonical dotted-quad IPv4 has 4 decimal parts with no leading zeros (except "0").
  if (parts.length !== 4) return true
  for (const part of parts) {
    if (part.startsWith('0x')) return true
    if (part.length > 1 && part.startsWith('0')) return true
  }
  return false
}

function parseIPv4Octets(ip) {
  const parts = ip.split('.')
  if (parts.length !== 4) return null
  const octets = []
  for (const p of parts) {
    if (!/^(?:0|[1-9][0-9]{0,2})$/.test(p)) return null
    const n = Number(p)
    if (n < 0 || n > 255) return null
    octets.push(n)
  }
  return octets
}

function expandIPv6Groups(rawIp) {
  const ip = rawIp.split('%')[0].toLowerCase()
  // Reject IPv4-embedded IPv6 directly via helper if needed; expand cleanly.
  const hasDoubleColon = ip.includes('::')
  if (hasDoubleColon && ip.indexOf('::') !== ip.lastIndexOf('::')) return null

  const parseSegmentList = (segStr) => {
    if (!segStr) return []
    const items = segStr.split(':')
    const out = []
    for (let i = 0; i < items.length; i += 1) {
      const part = items[i]
      if (part.includes('.')) {
        if (i !== items.length - 1) return null
        const octets = parseIPv4Octets(part)
        if (!octets) return null
        out.push((octets[0] << 8) | octets[1])
        out.push((octets[2] << 8) | octets[3])
      } else {
        if (!/^[0-9a-f]{1,4}$/.test(part)) return null
        out.push(Number.parseInt(part, 16))
      }
    }
    return out
  }

  let groups
  if (hasDoubleColon) {
    const [leftRaw, rightRaw] = ip.split('::')
    const left = parseSegmentList(leftRaw)
    const right = parseSegmentList(rightRaw)
    if (!left || !right) return null
    const missing = 8 - (left.length + right.length)
    if (missing < 1) return null
    groups = [...left, ...new Array(missing).fill(0), ...right]
  } else {
    groups = parseSegmentList(ip)
    if (!groups || groups.length !== 8) return null
  }
  return groups
}

function classifyIpAddress(rawIp) {
  const ip = String(rawIp || '').split('%')[0].toLowerCase()
  const ipVersion = net.isIP(ip)
  if (ipVersion === 4) {
    const o = parseIPv4Octets(ip)
    if (!o) return 'blocked'
    const [a, b] = o
    // Unspecified 0.0.0.0/8
    if (a === 0) return 'blocked'
    // Link-local & cloud metadata 169.254.0.0/16
    if (a === 169 && b === 254) return 'blocked'
    // CGNAT & cloud metadata 100.64.0.0/10 (includes 100.100.100.200)
    if (a === 100 && b >= 64 && b <= 127) return 'blocked'
    // Multicast & reserved 224.0.0.0/4, 240.0.0.0/4
    if (a >= 224) return 'blocked'
    // Loopback 127.0.0.0/8 (only canonical 127.0.0.1 accepted as loopback)
    if (a === 127) return ip === '127.0.0.1' ? 'loopback' : 'blocked'
    // RFC-1918 private LAN ranges
    if (a === 10) return 'lan'
    if (a === 172 && b >= 16 && b <= 31) return 'lan'
    if (a === 192 && b === 168) return 'lan'
    // Documentation / benchmark ranges treated as non-public blocked
    if (a === 198 && (b === 18 || b === 19)) return 'blocked'
    return 'public'
  }

  if (ipVersion === 6) {
    const g = expandIPv6Groups(ip)
    if (!g) return 'blocked'
    // Unspecified ::
    if (g.every((v) => v === 0)) return 'blocked'
    // Loopback ::1
    if (g.slice(0, 7).every((v) => v === 0) && g[7] === 1) return 'loopback'
    // IPv4-mapped IPv6 ::ffff:0:0/96 -> always blocked fail-closed
    if (g.slice(0, 5).every((v) => v === 0) && g[5] === 0xffff) return 'blocked'
    // AWS IPv6 IMDS fd00:ec2::254
    if (g[0] === 0xfd00 && g[1] === 0x0ec2 && g[2] === 0 && g[3] === 0 && g[4] === 0 && g[5] === 0 && g[6] === 0 && g[7] === 0x0254) {
      return 'blocked'
    }
    // Link-local fe80::/10
    if ((g[0] & 0xffc0) === 0xfe80) return 'blocked'
    // Multicast ff00::/8
    if ((g[0] & 0xff00) === 0xff00) return 'blocked'
    // Unique local address (ULA) fc00::/7 -> LAN
    if ((g[0] & 0xfe00) === 0xfc00) return 'lan'
    return 'public'
  }

  return 'hostname'
}

/**
 * Validate a device HTTP(S) endpoint fail-closed against SSRF and plaintext leaks.
 *
 * Rules:
 *   - Blocks `file://`, non-http(s) schemes, control chars, embedded URL credentials.
 *   - Always blocks cloud metadata / link-local (`169.254.169.254`, `fe80::/10`,
 *     `fd00:ec2::254`, `100.64.0.0/10`), multicast/reserved/unspecified IPs,
 *     IPv4-mapped IPv6, obfuscated numeric IPs, and `.internal` hostnames.
 *   - Blocks public plaintext `http://` (even when `allowLan: true`).
 *   - Permits loopback (`127.0.0.1`, `localhost`, `::1`) over HTTP or HTTPS.
 *   - Permits RFC-1918 / ULA / `.local` / `.lan` / `.home.arpa` LAN endpoints
 *     only when `allowLan === true` (or when `https:` is used for LAN).
 *   - Permits public hosts only over `https:`.
 *
 * @param {string} rawUrl
 * @param {boolean} [allowLan=false]
 * @returns {string} Normalized safe endpoint URL (without trailing slash on root)
 */
export function validateDeviceEndpoint(rawUrl, allowLan = false) {
  if (typeof rawUrl !== 'string') {
    throw new UnsafeEndpointError('Device endpoint URL must be a string')
  }
  const trimmed = rawUrl.trim()
  if (!trimmed || trimmed.length > 2048 || /\s/.test(trimmed) || hasControlChars(trimmed)) {
    throw new UnsafeEndpointError('Device endpoint URL is empty, too long, or contains whitespace/control characters')
  }

  let parsed
  try {
    parsed = new URL(trimmed)
  } catch (err) {
    throw new UnsafeEndpointError(`Invalid device endpoint URL: ${err.message}`)
  }

  const scheme = parsed.protocol.toLowerCase()
  if (scheme !== 'http:' && scheme !== 'https:') {
    throw new UnsafeEndpointError(
      `Blocked unsafe URL scheme "${scheme}"; only http:// (loopback/LAN) and https:// are permitted`,
    )
  }

  // Reject embedded credentials in both parsed URL and raw authority segment
  const schemeIdx = trimmed.indexOf('://')
  const authorityPart = schemeIdx >= 0 ? trimmed.slice(schemeIdx + 3).split(/[/?#]/)[0] : ''
  if (parsed.username || parsed.password || authorityPart.includes('@')) {
    throw new UnsafeEndpointError('Device endpoint URL must not contain embedded username/password credentials')
  }

  const rawHost = extractRawAuthorityHost(trimmed)
  if (isObfuscatedNumericHost(rawHost)) {
    throw new UnsafeEndpointError(`Blocked obfuscated numeric IP host (SSRF protection): ${rawHost}`)
  }

  let host = parsed.hostname.toLowerCase()
  if (host.startsWith('[') && host.endsWith(']')) {
    host = host.slice(1, -1)
  }
  host = host.replace(/\.+$/, '')
  if (!host) {
    throw new UnsafeEndpointError('Device endpoint URL must specify a non-empty host')
  }

  if (parsed.port) {
    const portNum = Number(parsed.port)
    if (!Number.isInteger(portNum) || portNum < 1 || portNum > 65535) {
      throw new UnsafeEndpointError(`Invalid device endpoint port: ${parsed.port}`)
    }
  }

  if (BLOCKED_HOSTNAMES.has(host) || BLOCKED_HOST_SUFFIXES.some((sfx) => host.endsWith(sfx))) {
    throw new UnsafeEndpointError(`Blocked metadata or internal hostname (SSRF protection): ${host}`)
  }

  const kind = classifyIpAddress(host)
  const isHttps = scheme === 'https:'
  const lanOptIn = Boolean(allowLan)

  if (kind === 'blocked') {
    throw new UnsafeEndpointError(`Blocked metadata, link-local, CGNAT, or reserved IP (SSRF protection): ${host}`)
  }

  if (kind === 'loopback' || host === 'localhost') {
    return trimmed.replace(/\/+$/, '')
  }

  if (kind === 'lan' || LAN_HOST_SUFFIXES.some((sfx) => host.endsWith(sfx))) {
    if (lanOptIn || isHttps) {
      return trimmed.replace(/\/+$/, '')
    }
    throw new UnsafeEndpointError(
      `RFC-1918/LAN endpoint "${host}" over plaintext HTTP requires allowLan: true or HTTPS`,
    )
  }

  if (kind === 'hostname' && !host.includes('.')) {
    throw new UnsafeEndpointError(`Single-label internal hostname rejected (SSRF protection): ${host}`)
  }

  // Public IP or public FQDN
  if (!isHttps) {
    throw new UnsafeEndpointError(`Plaintext http:// to public host "${host}" is forbidden; use https://`)
  }
  return trimmed.replace(/\/+$/, '')
}

function createSafeLookup(originalHost, scheme, allowLan) {
  const normalizedOriginal = originalHost.toLowerCase().replace(/^\[|\]$/g, '').replace(/\.+$/, '')
  const declaredLoopback = LOOPBACK_HOSTS.has(normalizedOriginal)
  const isHttps = scheme === 'https:'

  return function safeLookup(hostname, options, callback) {
    const cb = typeof options === 'function' ? options : callback
    const lookupOpts = typeof options === 'function' ? {} : { ...options }
    dns.lookup(hostname, lookupOpts, (err, address, family) => {
      if (err) {
        cb(err)
        return
      }
      const records = Array.isArray(address) ? address : [{ address, family }]
      for (const rec of records) {
        const ipStr = rec && rec.address ? String(rec.address) : ''
        const kind = classifyIpAddress(ipStr)
        if (kind === 'blocked') {
          cb(new UnsafeEndpointError(`DNS resolved "${hostname}" to blocked IP ${ipStr}`))
          return
        }
        if (declaredLoopback) {
          if (kind !== 'loopback') {
            cb(new UnsafeEndpointError(`Loopback host "${hostname}" resolved to non-loopback IP ${ipStr}`))
            return
          }
        } else if (kind === 'loopback') {
          cb(new UnsafeEndpointError(`Non-loopback host "${hostname}" resolved to loopback IP ${ipStr} (DNS rebinding blocked)`))
          return
        } else if (kind === 'lan' && !allowLan && !isHttps) {
          cb(new UnsafeEndpointError(`Host "${hostname}" resolved to LAN IP ${ipStr} without allowLan: true`))
          return
        } else if (kind === 'public' && !isHttps) {
          cb(new UnsafeEndpointError(`Host "${hostname}" resolved to public IP ${ipStr} over plaintext HTTP`))
          return
        }
      }
      if (Array.isArray(address)) {
        cb(null, address)
      } else {
        cb(null, address, family)
      }
    })
  }
}

// ---------------------------------------------------------------------------
// Atomic 0600 Symlink-Refused Fleet Persistence
// ---------------------------------------------------------------------------

function assertNotSymlink(targetPath, label) {
  if (!existsSync(targetPath)) return
  const st = lstatSync(targetPath)
  if (st.isSymbolicLink()) {
    throw new FleetStoreError(`Refusing to access symlinked ${label}: ${targetPath}`, 'UNSAFE_SYMLINK')
  }
}

function readRawFleetStore(configPath) {
  const storePath = resolveFleetConfigPath(configPath)
  const parentDir = path.dirname(storePath)
  assertNotSymlink(parentDir, 'fleet config directory')
  if (!existsSync(storePath)) {
    return { schema: FLEET_SCHEMA_VERSION, updated_at: null, devices: [] }
  }
  const st = lstatSync(storePath)
  if (st.isSymbolicLink() || !st.isFile()) {
    throw new FleetStoreError(`Fleet config path must be a regular non-symlink file: ${storePath}`, 'UNSAFE_SYMLINK')
  }
  if (st.size > MAX_FLEET_FILE_BYTES) {
    throw new FleetStoreError(`Fleet config exceeds ${MAX_FLEET_FILE_BYTES} byte limit`, 'FLEET_FILE_TOO_LARGE')
  }
  const raw = readFileSync(storePath, 'utf8')
  if (!raw.trim()) {
    return { schema: FLEET_SCHEMA_VERSION, updated_at: null, devices: [] }
  }
  let parsed
  try {
    parsed = JSON.parse(raw)
  } catch (err) {
    throw new FleetStoreError(`Malformed fleet config JSON: ${err.message}`, 'INVALID_FLEET_JSON')
  }
  const devices = Array.isArray(parsed?.devices) ? parsed.devices : []
  return {
    schema: FLEET_SCHEMA_VERSION,
    updated_at: parsed?.updated_at || null,
    devices,
  }
}

function writeRawFleetStore(storeData, configPath) {
  const storePath = resolveFleetConfigPath(configPath)
  const parentDir = path.dirname(storePath)
  if (existsSync(parentDir)) {
    const dirStat = lstatSync(parentDir)
    if (dirStat.isSymbolicLink() || !dirStat.isDirectory()) {
      throw new FleetStoreError(`Fleet config parent must be a non-symlink directory: ${parentDir}`, 'UNSAFE_SYMLINK')
    }
  } else {
    mkdirSync(parentDir, { recursive: true, mode: 0o700 })
  }
  if (existsSync(storePath)) {
    const st = lstatSync(storePath)
    if (st.isSymbolicLink() || !st.isFile()) {
      throw new FleetStoreError(`Refusing to overwrite symlink or non-regular file: ${storePath}`, 'UNSAFE_SYMLINK')
    }
  }

  const payload = `${JSON.stringify(
    {
      schema: FLEET_SCHEMA_VERSION,
      updated_at: new Date().toISOString(),
      devices: storeData.devices,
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

function sanitizeDeviceRecord(record) {
  const hasApiKey = typeof record.api_key === 'string' && record.api_key.trim().length > 0
  return {
    id: record.id,
    name: record.name,
    protocol: record.protocol,
    protocol_label: PROTOCOL_LABELS[record.protocol] || record.protocol,
    endpoint: record.endpoint || null,
    serial_port: record.serial_port || null,
    allow_lan: Boolean(record.allow_lan),
    auth_scheme: record.auth_scheme || null,
    has_api_key: hasApiKey,
    build_volume_mm: Array.isArray(record.build_volume_mm) ? [...record.build_volume_mm] : null,
    materials: Array.isArray(record.materials) ? [...record.materials] : [],
    max_nozzle_temp_c: record.max_nozzle_temp_c ?? null,
    max_bed_temp_c: record.max_bed_temp_c ?? null,
    max_voltage_v: record.max_voltage_v ?? null,
    notes: record.notes || null,
    created_at: record.created_at || null,
    updated_at: record.updated_at || null,
  }
}

function slugifyDeviceId(name, protocol) {
  const base = String(name || '')
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9._-]+/g, '-')
    .replace(/^[._-]+|[._-]+$/g, '')
  const candidate = base && /^[a-z0-9]/.test(base) ? base : `${protocol}-${base || 'device'}`
  return candidate.slice(0, 48).replace(/[._-]+$/g, '') || `${protocol}-dev`
}

function validateBuildVolume(raw) {
  if (raw === undefined || raw === null) return null
  if (!Array.isArray(raw) || raw.length !== 3) {
    throw new FleetStoreError('build_volume_mm must be [x_mm, y_mm, z_mm]', 'INVALID_DEVICE_SPEC')
  }
  return raw.map((v, idx) => {
    const n = optFiniteNumber(v, 2)
    if (n === null || n < 1 || n > 5000) {
      throw new FleetStoreError(`build_volume_mm[${idx}] must be within [1, 5000] mm`, 'INVALID_DEVICE_SPEC')
    }
    return n
  })
}

function validateMaterials(raw) {
  if (raw === undefined || raw === null) return []
  if (!Array.isArray(raw)) {
    throw new FleetStoreError('materials must be an array of strings', 'INVALID_DEVICE_SPEC')
  }
  const out = []
  for (const item of raw) {
    const clean = cleanString(item, { field: 'materials[]', maxLen: 24, required: true }).toUpperCase()
    if (!out.includes(clean)) out.push(clean)
  }
  return out
}

function validateCeiling(raw, field, minVal, maxVal) {
  if (raw === undefined || raw === null) return null
  const n = optFiniteNumber(raw, 2)
  if (n === null || n < minVal || n > maxVal) {
    throw new FleetStoreError(`${field} must be within [${minVal}, ${maxVal}]`, 'INVALID_DEVICE_SPEC')
  }
  return n
}

function scrubSecrets(text, secrets = []) {
  let out = String(text || '')
  const uniqueSecrets = [...new Set(secrets.filter((s) => typeof s === 'string' && s.length >= 4))].sort(
    (a, b) => b.length - a.length,
  )
  for (const secret of uniqueSecrets) {
    out = out.split(secret).join('[REDACTED]')
  }
  out = out.replace(/(X-Api-Key\s*[:=]\s*)([^\s,;'"}\]]+)/gi, '$1[REDACTED]')
  out = out.replace(/(Bearer\s+)([^\s,;'"}\]]+)/gi, '$1[REDACTED]')
  return out
}

// ---------------------------------------------------------------------------
// Public Fleet CRUD Operations
// ---------------------------------------------------------------------------

/**
 * List all configured fleet devices with secrets stripped (exposing only `has_api_key`).
 * @param {{ configPath?: string }} [opts]
 * @returns {Array<object>}
 */
export function listDevices(opts = {}) {
  const store = readRawFleetStore(opts?.configPath)
  return store.devices.map(sanitizeDeviceRecord)
}

/**
 * Add or update a local open-hardware device atomically in the `0600` fleet file.
 * Never returns the plaintext `api_key` (exposes `has_api_key: true/false`).
 *
 * @param {object} spec
 * @param {{ configPath?: string }} [opts]
 * @returns {object} Sanitized device record
 */
export function upsertDevice(spec, opts = {}) {
  if (!spec || typeof spec !== 'object' || Array.isArray(spec)) {
    throw new FleetStoreError('Device spec must be an object', 'INVALID_DEVICE_SPEC')
  }

  const protocol = normalizeProtocol(spec.protocol)
  const name = cleanString(spec.name, { field: 'name', maxLen: 120, required: true })
  const rawId = cleanString(spec.id, { field: 'id', maxLen: 64, required: false })
  const id = rawId || slugifyDeviceId(name, protocol)
  if (!SAFE_DEVICE_ID_RE.test(id)) {
    throw new FleetStoreError(`Invalid device id "${id}"`, 'INVALID_DEVICE_SPEC')
  }

  const allowLan = Boolean(spec.allow_lan ?? spec.allowLan ?? false)
  const rawEndpoint = spec.endpoint !== undefined ? spec.endpoint : spec.url
  let endpoint = null
  if (rawEndpoint !== undefined && rawEndpoint !== null && String(rawEndpoint).trim() !== '') {
    endpoint = validateDeviceEndpoint(String(rawEndpoint), allowLan)
  }

  const rawSerialPort = spec.serial_port ?? spec.serialPort
  let serialPort = null
  if (rawSerialPort !== undefined && rawSerialPort !== null && String(rawSerialPort).trim() !== '') {
    const cleanPort = cleanString(rawSerialPort, { field: 'serial_port', maxLen: 128, required: true })
    if (!SAFE_SERIAL_PORT_RE.test(cleanPort)) {
      throw new FleetStoreError(`Invalid serial_port path: "${cleanPort}"`, 'INVALID_DEVICE_SPEC')
    }
    serialPort = cleanPort
  }

  if (!endpoint && protocol !== 'filament0' && protocol !== 'bambu_local') {
    throw new FleetStoreError(`endpoint is required for protocol "${protocol}"`, 'INVALID_DEVICE_SPEC')
  }
  if (!endpoint && !serialPort && protocol === 'filament0') {
    throw new FleetStoreError('filament0 device requires either endpoint (HTTP bridge) or serial_port', 'INVALID_DEVICE_SPEC')
  }

  let authScheme = null
  const rawAuthScheme = spec.auth_scheme ?? spec.authScheme
  if (rawAuthScheme !== undefined && rawAuthScheme !== null && String(rawAuthScheme).trim() !== '') {
    const norm = String(rawAuthScheme).trim().toLowerCase()
    if (norm === 'bearer') authScheme = 'Bearer'
    else if (norm === 'x-api-key') authScheme = 'X-Api-Key'
    else throw new FleetStoreError('auth_scheme must be "X-Api-Key" or "Bearer"', 'INVALID_DEVICE_SPEC')
  }

  const buildVolume = validateBuildVolume(spec.build_volume_mm ?? spec.buildVolumeMm)
  const materials = validateMaterials(spec.materials)
  const maxNozzle = validateCeiling(spec.max_nozzle_temp_c ?? spec.maxNozzleTempC, 'max_nozzle_temp_c', 20, HARD_MAX_NOZZLE_TEMP_C)
  const maxBed = validateCeiling(spec.max_bed_temp_c ?? spec.maxBedTempC, 'max_bed_temp_c', 0, HARD_MAX_BED_TEMP_C)
  const maxVoltage = validateCeiling(spec.max_voltage_v ?? spec.maxVoltageV, 'max_voltage_v', 1, HARD_MAX_VOLTAGE_V)
  const notes = cleanString(spec.notes, { field: 'notes', maxLen: 400, required: false })

  const store = readRawFleetStore(opts?.configPath)
  const existingIdx = store.devices.findIndex((d) => d && d.id === id)
  const existing = existingIdx >= 0 ? store.devices[existingIdx] : null

  const hasExplicitKeyField = Object.prototype.hasOwnProperty.call(spec, 'api_key')
    || Object.prototype.hasOwnProperty.call(spec, 'apiKey')
  let nextApiKey = existing?.api_key || null
  if (hasExplicitKeyField) {
    const rawKey = spec.api_key !== undefined ? spec.api_key : spec.apiKey
    if (rawKey === null || rawKey === '') {
      nextApiKey = null
    } else {
      nextApiKey = cleanString(rawKey, { field: 'api_key', maxLen: 512, required: true })
    }
  }

  const nowIso = new Date().toISOString()
  const nextRecord = {
    id,
    name,
    protocol,
    endpoint,
    serial_port: serialPort,
    allow_lan: allowLan,
    auth_scheme: authScheme,
    api_key: nextApiKey,
    build_volume_mm: buildVolume,
    materials,
    max_nozzle_temp_c: maxNozzle,
    max_bed_temp_c: maxBed,
    max_voltage_v: maxVoltage,
    notes,
    created_at: existing?.created_at || nowIso,
    updated_at: nowIso,
  }

  if (existingIdx >= 0) {
    store.devices[existingIdx] = nextRecord
  } else {
    store.devices.push(nextRecord)
  }

  writeRawFleetStore(store, opts?.configPath)
  return sanitizeDeviceRecord(nextRecord)
}

/**
 * Remove a device by ID from the fleet config file atomically.
 * @param {string} id
 * @param {{ configPath?: string }} [opts]
 * @returns {{ ok: boolean, removed: boolean, id: string }}
 */
export function removeDevice(id, opts = {}) {
  const cleanId = cleanString(id, { field: 'id', maxLen: 64, required: true })
  const store = readRawFleetStore(opts?.configPath)
  const prevLen = store.devices.length
  const nextDevices = store.devices.filter((d) => d && d.id !== cleanId)
  const removed = nextDevices.length !== prevLen
  if (removed) {
    store.devices = nextDevices
    writeRawFleetStore(store, opts?.configPath)
  }
  return { ok: true, removed, id: cleanId }
}

// ---------------------------------------------------------------------------
// Live Non-Spending HTTP Status Probing (2.5s timeout + clean offline fallback)
// ---------------------------------------------------------------------------

function normalizeMachineState(raw) {
  const s = String(raw || '').trim().toLowerCase()
  if (!s) return 'unknown'
  const direct = {
    standby: 'idle',
    idle: 'idle',
    operational: 'idle',
    ready: 'ready',
    printing: 'printing',
    busy: 'printing',
    run: 'running',
    running: 'running',
    jog: 'running',
    extruding: 'running',
    paused: 'paused',
    pausing: 'paused',
    hold: 'paused',
    complete: 'complete',
    finished: 'complete',
    cancelled: 'cancelled',
    canceled: 'cancelled',
    stopped: 'cancelled',
    error: 'error',
    attention: 'error',
    alarm: 'alarm',
    estop: 'estop',
    shutdown: 'shutdown',
    offline: 'offline',
    closed: 'offline',
    door: 'paused',
    home: 'homing',
    homing: 'homing',
    check: 'check',
    sleep: 'idle',
  }
  if (direct[s]) return direct[s]
  for (const [k, v] of Object.entries(direct)) {
    if (s.includes(k)) return v
  }
  return s
}

function buildAuthHeaders(protocol, apiKey, authScheme) {
  if (!apiKey) return {}
  if (protocol === 'prusalink' && authScheme === 'Bearer') {
    return { Authorization: `Bearer ${apiKey}` }
  }
  return { 'X-Api-Key': apiKey }
}

function httpGetText(baseUrl, reqPath, { headers = {}, timeoutMs = DEFAULT_PROBE_TIMEOUT_MS, allowLan = false } = {}) {
  const targetUrl = `${baseUrl}${reqPath}`
  validateDeviceEndpoint(targetUrl, allowLan)
  const parsed = new URL(targetUrl)
  const isHttps = parsed.protocol === 'https:'
  const transport = isHttps ? https : http

  return new Promise((resolve, reject) => {
    let settled = false
    let overallTimer = null
    const finish = (err, val) => {
      if (settled) return
      settled = true
      if (overallTimer !== null) {
        clearTimeout(overallTimer)
        overallTimer = null
      }
      if (err) reject(err)
      else resolve(val)
    }

    const req = transport.request(
      {
        protocol: parsed.protocol,
        hostname: parsed.hostname.replace(/^\[|\]$/g, ''),
        port: parsed.port || (isHttps ? 443 : 80),
        path: `${parsed.pathname}${parsed.search}`,
        method: 'GET',
        headers: {
          Accept: 'application/json, text/plain;q=0.9',
          'User-Agent': 'RealWorldClaw-FleetAdapter/1.0',
          ...headers,
        },
        timeout: timeoutMs,
        lookup: createSafeLookup(parsed.hostname, parsed.protocol, allowLan),
      },
      (res) => {
        const statusCode = res.statusCode || 0
        if (statusCode >= 300 && statusCode < 400) {
          res.resume()
          finish(new UnsafeEndpointError(`HTTP redirect (${statusCode}) blocked for SSRF safety`))
          return
        }
        const chunks = []
        let totalBytes = 0
        res.on('data', (chunk) => {
          totalBytes += chunk.length
          if (totalBytes > MAX_PROBE_RESPONSE_BYTES) {
            req.destroy()
            finish(new Error(`Response exceeded ${MAX_PROBE_RESPONSE_BYTES} byte cap`))
            return
          }
          chunks.push(chunk)
        })
        res.on('end', () => {
          const text = Buffer.concat(chunks).toString('utf8')
          finish(null, { statusCode, text })
        })
        res.on('error', (err) => finish(err))
      },
    )

    overallTimer = setTimeout(() => {
      req.destroy(new Error(`Probe request timed out after ${timeoutMs}ms`))
    }, timeoutMs)

    req.on('timeout', () => {
      req.destroy(new Error(`Probe request timed out after ${timeoutMs}ms`))
    })
    req.on('error', (err) => finish(err))
    req.end()
  })
}

async function httpGetJson(baseUrl, reqPath, opts) {
  const { statusCode, text } = await httpGetText(baseUrl, reqPath, opts)
  if (statusCode === 204 || !text.trim()) {
    return { statusCode, data: {} }
  }
  let data
  try {
    data = JSON.parse(text)
  } catch (err) {
    throw new Error(`Invalid JSON response (HTTP ${statusCode}): ${err.message}`)
  }
  return { statusCode, data }
}

function parseGrblStatusLine(rawText) {
  let line = ''
  const trimmed = String(rawText || '').trim()
  if (trimmed.startsWith('{')) {
    const parsed = JSON.parse(trimmed)
    if (typeof parsed.status === 'string' && parsed.status.includes('<')) {
      line = parsed.status.trim()
    } else if (typeof parsed.raw === 'string' && parsed.raw.includes('<')) {
      line = parsed.raw.trim()
    } else {
      const rawState = String(parsed.state || parsed.status || 'unknown')
      return {
        raw_state: rawState,
        state: normalizeMachineState(rawState),
        mpos_mm: Array.isArray(parsed.mpos_mm || parsed.mpos) ? (parsed.mpos_mm || parsed.mpos) : null,
        feed_rate_mm_min: optFiniteNumber(parsed.feed_rate_mm_min ?? parsed.feed_rate),
        spindle_rpm: optFiniteNumber(parsed.spindle_rpm ?? parsed.spindle),
        pins: parsed.pins || null,
      }
    }
  } else {
    for (const candidate of trimmed.split(/\r?\n/)) {
      const c = candidate.trim()
      if (c.startsWith('<') && c.endsWith('>')) {
        line = c
        break
      }
    }
  }

  if (!line.startsWith('<') || !line.endsWith('>')) {
    throw new Error('Malformed grblHAL status payload (expected <State|MPos:...>)')
  }

  const body = line.slice(1, -1)
  const parts = body.split('|')
  const stateToken = (parts[0] || '').trim()
  const baseState = stateToken.split(':')[0] || 'unknown'

  let mpos = null
  let wpos = null
  let feedRate = null
  let spindleRpm = null
  let pins = null

  for (let i = 1; i < parts.length; i += 1) {
    const seg = parts[i]
    const colonIdx = seg.indexOf(':')
    if (colonIdx < 0) continue
    const key = seg.slice(0, colonIdx).trim()
    const val = seg.slice(colonIdx + 1).trim()
    if (key === 'MPos' || key === 'WPos') {
      const coords = val.split(',').slice(0, 3).map((x) => optFiniteNumber(x, 3))
      if (coords.length === 3 && coords.every((x) => x !== null)) {
        if (key === 'MPos') mpos = coords
        else wpos = coords
      }
    } else if (key === 'FS') {
      const [f, s] = val.split(',')
      feedRate = optFiniteNumber(f, 1)
      spindleRpm = optFiniteNumber(s, 1)
    } else if (key === 'F') {
      feedRate = optFiniteNumber(val, 1)
    } else if (key === 'Pn') {
      pins = val
    }
  }

  return {
    raw_state: stateToken || 'unknown',
    state: normalizeMachineState(baseState),
    mpos_mm: mpos || wpos,
    feed_rate_mm_min: feedRate,
    spindle_rpm: spindleRpm,
    pins,
  }
}

function evaluateThermalSafetyAlerts(telemetry) {
  const alerts = []
  if (telemetry.nozzle_temp_c !== null && telemetry.nozzle_temp_c > HARD_MAX_NOZZLE_TEMP_C) {
    alerts.push(`Nozzle temperature ${telemetry.nozzle_temp_c}C exceeds ${HARD_MAX_NOZZLE_TEMP_C}C ceiling`)
  }
  if (telemetry.bed_temp_c !== null && telemetry.bed_temp_c > HARD_MAX_BED_TEMP_C) {
    alerts.push(`Bed temperature ${telemetry.bed_temp_c}C exceeds ${HARD_MAX_BED_TEMP_C}C ceiling`)
  }
  if (telemetry.temp_primary_c !== null && telemetry.temp_primary_c !== undefined && telemetry.temp_primary_c > HARD_MAX_FILAMENT0_TEMP_C) {
    alerts.push(`Filament-0 primary temp ${telemetry.temp_primary_c}C exceeds ${HARD_MAX_FILAMENT0_TEMP_C}C ceiling`)
  }
  if (telemetry.temp_secondary_c !== null && telemetry.temp_secondary_c !== undefined && telemetry.temp_secondary_c > HARD_MAX_FILAMENT0_TEMP_C) {
    alerts.push(`Filament-0 secondary temp ${telemetry.temp_secondary_c}C exceeds ${HARD_MAX_FILAMENT0_TEMP_C}C ceiling`)
  }
  if (telemetry.bus_voltage_v !== null && telemetry.bus_voltage_v !== undefined && telemetry.bus_voltage_v > HARD_MAX_VOLTAGE_V) {
    alerts.push(`Bus voltage ${telemetry.bus_voltage_v}V exceeds ${HARD_MAX_VOLTAGE_V}V safety ceiling`)
  }
  return alerts
}

function resolveDeviceForProbe(deviceOrId, opts = {}) {
  if (typeof deviceOrId === 'string') {
    const store = readRawFleetStore(opts?.configPath)
    const found = store.devices.find((d) => d && d.id === deviceOrId.trim())
    if (!found) {
      throw new FleetStoreError(`Device not found: "${deviceOrId}"`, 'DEVICE_NOT_FOUND')
    }
    return { ...found }
  }
  if (!deviceOrId || typeof deviceOrId !== 'object') {
    throw new FleetStoreError('probeDeviceStatus requires a device object or device id', 'INVALID_DEVICE_SPEC')
  }
  const copy = { ...deviceOrId }
  // If caller passed a sanitized device from listDevices(), transparently load stored api_key without echoing it.
  if (copy.api_key === undefined && copy.apiKey === undefined && copy.id) {
    try {
      const store = readRawFleetStore(opts?.configPath)
      const stored = store.devices.find((d) => d && d.id === copy.id)
      if (stored && stored.api_key) {
        copy.api_key = stored.api_key
      }
    } catch {
      // Proceed without stored secret if config store is absent or separate
    }
  }
  return copy
}

/**
 * Perform a live, strictly non-spending HTTP status poll for a configured machine.
 *
 * - Enforces fail-closed `validateDeviceEndpoint()` (SSRF errors throw immediately).
 * - Uses 2.5s default timeout (`opts.timeoutMs`), blocks HTTP 3xx redirects, and
 *   returns a clean offline fallback object on connection/timeout/HTTP errors.
 * - Never echoes `api_key` in the returned status or error text.
 *
 * @param {object|string} deviceOrId
 * @param {{ timeoutMs?: number, configPath?: string }} [opts]
 * @returns {Promise<object>}
 */
export async function probeDeviceStatus(deviceOrId, opts = {}) {
  const device = resolveDeviceForProbe(deviceOrId, opts)
  const protocol = normalizeProtocol(device.protocol)
  const allowLan = Boolean(device.allow_lan ?? device.allowLan ?? false)
  const apiKey = typeof (device.api_key ?? device.apiKey) === 'string'
    ? String(device.api_key ?? device.apiKey).trim()
    : ''
  const authScheme = device.auth_scheme ?? device.authScheme ?? null
  const rawTimeout = Number(opts?.timeoutMs ?? DEFAULT_PROBE_TIMEOUT_MS)
  const timeoutMs = Number.isFinite(rawTimeout) ? Math.max(200, Math.min(15000, rawTimeout)) : DEFAULT_PROBE_TIMEOUT_MS

  const rawEndpoint = device.endpoint ?? device.url ?? null
  if (!rawEndpoint) {
    return {
      ok: false,
      online: false,
      id: device.id || null,
      name: device.name || null,
      protocol,
      endpoint: null,
      serial_port: device.serial_port || null,
      state: device.serial_port ? 'serial_unpolled' : 'offline',
      raw_state: device.serial_port ? 'serial_unpolled' : 'offline',
      nozzle_temp_c: null,
      nozzle_target_c: null,
      bed_temp_c: null,
      bed_target_c: null,
      progress_pct: null,
      job_name: null,
      latency_ms: 0,
      checked_at: new Date().toISOString(),
      has_api_key: Boolean(apiKey),
      telemetry: null,
      safety_alerts: [],
      error: device.serial_port
        ? 'Serial-only bridge configured; HTTP status endpoint not set'
        : 'No HTTP status endpoint configured for this device',
    }
  }

  // Fail-closed SSRF validation ALWAYS throws on unsafe URLs (never swallowed as offline).
  const safeEndpoint = validateDeviceEndpoint(String(rawEndpoint), allowLan)
  const headers = buildAuthHeaders(protocol, apiKey, authScheme)
  const reqOpts = { headers, timeoutMs, allowLan }
  const startedAt = Date.now()

  try {
    let rawState = 'unknown'
    let state = 'unknown'
    let nozzleTemp = null
    let nozzleTarget = null
    let bedTemp = null
    let bedTarget = null
    let progressPct = null
    let jobName = null
    let extraTelemetry = {}

    if (protocol === 'moonraker') {
      const { statusCode, data } = await httpGetJson(
        safeEndpoint,
        '/printer/objects/query?extruder&heater_bed&print_stats&virtual_sdcard&display_status',
        reqOpts,
      )
      if (statusCode < 200 || statusCode >= 300) {
        throw new Error(`Moonraker HTTP ${statusCode}`)
      }
      const result = data && typeof data.result === 'object' ? data.result : data
      const statusObj = result && typeof result.status === 'object' ? result.status : {}
      const extruder = statusObj.extruder || {}
      const heaterBed = statusObj.heater_bed || {}
      const printStats = statusObj.print_stats || {}
      const vsd = statusObj.virtual_sdcard || {}
      const displayStatus = statusObj.display_status || {}

      rawState = String(printStats.state || 'unknown')
      state = normalizeMachineState(rawState)
      nozzleTemp = optFiniteNumber(extruder.temperature)
      nozzleTarget = optFiniteNumber(extruder.target)
      bedTemp = optFiniteNumber(heaterBed.temperature)
      bedTarget = optFiniteNumber(heaterBed.target)
      const rawProg = optFiniteNumber(vsd.progress ?? displayStatus.progress, null)
      if (rawProg !== null) {
        const scaled = rawProg <= 1.0 ? rawProg * 100.0 : rawProg
        progressPct = optFiniteNumber(Math.max(0, Math.min(100, scaled)))
      }
      jobName = typeof printStats.filename === 'string' && printStats.filename.trim()
        ? printStats.filename.trim()
        : null
      extraTelemetry = { print_duration_s: optFiniteNumber(printStats.print_duration) }
    } else if (protocol === 'octoprint') {
      const { statusCode, data } = await httpGetJson(safeEndpoint, '/api/printer', reqOpts)
      if (statusCode < 200 || statusCode >= 300) {
        throw new Error(`OctoPrint HTTP ${statusCode}`)
      }
      const temps = data?.temperature || {}
      const tool0 = temps.tool0 || {}
      const bed = temps.bed || {}
      rawState = String(data?.state?.text || 'unknown')
      state = normalizeMachineState(rawState)
      nozzleTemp = optFiniteNumber(tool0.actual)
      nozzleTarget = optFiniteNumber(tool0.target)
      bedTemp = optFiniteNumber(bed.actual)
      bedTarget = optFiniteNumber(bed.target)

      // Best-effort secondary non-spending poll for active job progress
      try {
        const jobRes = await httpGetJson(safeEndpoint, '/api/job', reqOpts)
        if (jobRes.statusCode >= 200 && jobRes.statusCode < 300 && jobRes.data) {
          const comp = optFiniteNumber(jobRes.data?.progress?.completion)
          if (comp !== null) progressPct = Math.max(0, Math.min(100, comp))
          const fn = jobRes.data?.job?.file?.display || jobRes.data?.job?.file?.name
          if (typeof fn === 'string' && fn.trim()) jobName = fn.trim()
        }
      } catch {
        // Non-fatal: /api/printer already succeeded
      }
    } else if (protocol === 'prusalink') {
      const { statusCode, data } = await httpGetJson(safeEndpoint, '/api/v1/status', reqOpts)
      if (statusCode < 200 || statusCode >= 300) {
        throw new Error(`PrusaLink HTTP ${statusCode}`)
      }
      const printer = data?.printer || {}
      const job = data?.job || {}
      rawState = String(printer.state || job.state || 'unknown')
      state = normalizeMachineState(rawState)
      nozzleTemp = optFiniteNumber(printer.temp_nozzle)
      nozzleTarget = optFiniteNumber(printer.target_nozzle)
      bedTemp = optFiniteNumber(printer.temp_bed)
      bedTarget = optFiniteNumber(printer.target_bed)
      const prog = optFiniteNumber(job.progress)
      if (prog !== null) progressPct = Math.max(0, Math.min(100, prog))
      const fn = job?.file?.display_name || job?.file?.name || job?.name
      if (typeof fn === 'string' && fn.trim()) jobName = fn.trim()
    } else if (protocol === 'grblhal') {
      let res = await httpGetText(safeEndpoint, '/command?commandText=%3F', reqOpts)
      if (res.statusCode === 404) {
        res = await httpGetText(safeEndpoint, '/api/v1/status', reqOpts)
      }
      if (res.statusCode === 404) {
        res = await httpGetText(safeEndpoint, '/status', reqOpts)
      }
      if (res.statusCode < 200 || res.statusCode >= 300) {
        throw new Error(`grblHAL HTTP ${res.statusCode}`)
      }
      const parsed = parseGrblStatusLine(res.text)
      rawState = parsed.raw_state
      state = parsed.state
      extraTelemetry = {
        mpos_mm: parsed.mpos_mm,
        feed_rate_mm_min: parsed.feed_rate_mm_min,
        spindle_rpm: parsed.spindle_rpm,
        pins: parsed.pins,
      }
    } else if (protocol === 'filament0') {
      let res = await httpGetJson(safeEndpoint, '/status', reqOpts)
      if (res.statusCode === 404) {
        res = await httpGetJson(safeEndpoint, '/telemetry', reqOpts)
      }
      if (res.statusCode < 200 || res.statusCode >= 300) {
        throw new Error(`Filament-0 bridge HTTP ${res.statusCode}`)
      }
      const d = res.data || {}
      const tempPrimary = optFiniteNumber(d.temp_primary_c)
      const tempSecondary = optFiniteNumber(d.temp_secondary_c)
      const targetTemp = optFiniteNumber(d.target_temp_c)
      const busVoltage = optFiniteNumber(d.bus_voltage_v)
      const diameterMm = optFiniteNumber(d.diameter_mm, 3)
      const pullRpm = optFiniteNumber(d.pull_rpm)
      rawState = String(d.estop_latched ? 'estop' : (d.mode || d.state || 'idle'))
      state = normalizeMachineState(rawState)
      nozzleTemp = tempPrimary
      nozzleTarget = targetTemp
      extraTelemetry = {
        temp_primary_c: tempPrimary,
        temp_secondary_c: tempSecondary,
        target_temp_c: targetTemp,
        diameter_mm: diameterMm,
        pull_rpm: pullRpm,
        bus_voltage_v: busVoltage,
        estop_latched: Boolean(d.estop_latched),
        estop_reason: d.estop_reason || null,
      }
    } else {
      // bambu_local HTTP bridge poll
      const res = await httpGetJson(safeEndpoint, '/status', reqOpts)
      if (res.statusCode < 200 || res.statusCode >= 300) {
        throw new Error(`Bambu local bridge HTTP ${res.statusCode}`)
      }
      const d = res.data || {}
      rawState = String(d.gcode_state || d.state || 'unknown')
      state = normalizeMachineState(rawState)
      nozzleTemp = optFiniteNumber(d.nozzle_temper ?? d.nozzle_temp_c)
      nozzleTarget = optFiniteNumber(d.nozzle_target_temper ?? d.nozzle_target_c)
      bedTemp = optFiniteNumber(d.bed_temper ?? d.bed_temp_c)
      bedTarget = optFiniteNumber(d.bed_target_temper ?? d.bed_target_c)
      progressPct = optFiniteNumber(d.mc_percent ?? d.progress_pct)
      jobName = typeof (d.subtask_name || d.job_name) === 'string' ? String(d.subtask_name || d.job_name).trim() : null
    }

    const safetyAlerts = evaluateThermalSafetyAlerts({
      nozzle_temp_c: nozzleTemp,
      bed_temp_c: bedTemp,
      ...extraTelemetry,
    })

    return {
      ok: true,
      online: true,
      id: device.id || null,
      name: device.name || null,
      protocol,
      endpoint: safeEndpoint,
      state,
      raw_state: rawState,
      nozzle_temp_c: nozzleTemp,
      nozzle_target_c: nozzleTarget,
      bed_temp_c: bedTemp,
      bed_target_c: bedTarget,
      progress_pct: progressPct,
      job_name: jobName,
      latency_ms: Math.max(0, Date.now() - startedAt),
      checked_at: new Date().toISOString(),
      has_api_key: Boolean(apiKey),
      telemetry: {
        nozzle_temp_c: nozzleTemp,
        nozzle_target_c: nozzleTarget,
        bed_temp_c: bedTemp,
        bed_target_c: bedTarget,
        progress_pct: progressPct,
        job_name: jobName,
        ...extraTelemetry,
      },
      safety_alerts: safetyAlerts,
    }
  } catch (err) {
    if (err instanceof UnsafeEndpointError) {
      throw err
    }
    return {
      ok: false,
      online: false,
      id: device.id || null,
      name: device.name || null,
      protocol,
      endpoint: safeEndpoint,
      state: 'offline',
      raw_state: 'offline',
      nozzle_temp_c: null,
      nozzle_target_c: null,
      bed_temp_c: null,
      bed_target_c: null,
      progress_pct: null,
      job_name: null,
      latency_ms: Math.max(0, Date.now() - startedAt),
      checked_at: new Date().toISOString(),
      has_api_key: Boolean(apiKey),
      telemetry: null,
      safety_alerts: [],
      error: scrubSecrets(err?.message || String(err), apiKey ? [apiKey] : []),
    }
  }
}

export default {
  FLEET_SCHEMA_VERSION,
  DEFAULT_PROBE_TIMEOUT_MS,
  SUPPORTED_PROTOCOLS,
  PROTOCOL_LABELS,
  UnsafeEndpointError,
  FleetStoreError,
  resolveFleetConfigPath,
  normalizeProtocol,
  validateDeviceEndpoint,
  listDevices,
  upsertDevice,
  removeDevice,
  probeDeviceStatus,
}

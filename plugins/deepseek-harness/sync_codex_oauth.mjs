#!/usr/bin/env node
/**
 * Sync local OpenAI Codex CLI OAuth credentials (`~/.codex/auth.json`) into
 * the local Harness credential store (`~/.dsh/.credentials.yaml`) under
 * `records["llm-pi-ai/openai-codex"]` (`kind: grant`), matching
 * `@earendil-works/pi-ai`'s native `openai-codex` OAuth provider schema.
 *
 * Security invariants:
 * - Never prints access_token, refresh_token, id_token, or account secrets.
 * - Writes atomically with mode 0600 (`dsh-credentials-local` enforces 0600).
 * - Preserves all existing `refs` and `records` entries in `.credentials.yaml`.
 */

import { execFileSync } from 'node:child_process'
import { chmodSync, existsSync, mkdirSync, readFileSync, realpathSync, renameSync, writeFileSync } from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { pathToFileURL } from 'node:url'

const JWT_CLAIM_PATH = 'https://api.openai.com/auth'
const RECORD_KEY = 'llm-pi-ai/openai-codex'

function decodeJwtPayload(token) {
  if (typeof token !== 'string') return null
  const parts = token.split('.')
  if (parts.length !== 3) return null
  try {
    const b64 = parts[1].replace(/-/g, '+').replace(/_/g, '/')
    const pad = b64.length % 4 === 0 ? '' : '='.repeat(4 - (b64.length % 4))
    const decoded = Buffer.from(b64 + pad, 'base64').toString('utf8')
    const parsed = JSON.parse(decoded)
    return parsed && typeof parsed === 'object' ? parsed : null
  } catch {
    return null
  }
}

async function loadYamlModule() {
  const candidates = []
  try {
    const dshBin = execFileSync('which', ['dsh'], { encoding: 'utf8' }).trim()
    if (dshBin) {
      const dshReal = realpathSync(dshBin)
      const dshRoot = path.resolve(path.dirname(dshReal), '..')
      candidates.push(path.join(dshRoot, 'node_modules', 'yaml', 'dist', 'index.js'))
    }
  } catch {}
  candidates.push('/opt/homebrew/lib/node_modules/@deepseek-ai/dsh/node_modules/yaml/dist/index.js')
  candidates.push('/usr/local/lib/node_modules/@deepseek-ai/dsh/node_modules/yaml/dist/index.js')
  for (const cand of candidates) {
    if (existsSync(cand)) {
      return await import(pathToFileURL(cand).href)
    }
  }
  return await import('yaml')
}

async function main() {
  const args = new Set(process.argv.slice(2))
  const quiet = args.has('--quiet')
  const home = os.homedir()
  const codexAuthPath = process.env.RWC_CODEX_AUTH_PATH || path.join(home, '.codex', 'auth.json')
  const dshHome = process.env.DSH_HOME || path.join(home, '.dsh')
  const credsPath = path.join(dshHome, '.credentials.yaml')

  if (!existsSync(codexAuthPath)) {
    if (!quiet) {
      console.log(JSON.stringify({ ok: false, skipped: true, reason: 'codex_auth_not_found' }))
    }
    process.exit(quiet ? 0 : 1)
  }

  let authJson
  try {
    authJson = JSON.parse(readFileSync(codexAuthPath, 'utf8'))
  } catch {
    console.error('Error: Failed to parse local Codex auth file.')
    process.exit(1)
  }

  const tokens = authJson && typeof authJson.tokens === 'object' ? authJson.tokens : null
  const access = typeof tokens?.access_token === 'string' ? tokens.access_token.trim() : ''
  const refresh = typeof tokens?.refresh_token === 'string' ? tokens.refresh_token.trim() : ''
  if (!access || !refresh) {
    console.error('Error: Local Codex auth file is missing OAuth access/refresh tokens. Run `codex login` first.')
    process.exit(1)
  }

  const payload = decodeJwtPayload(access)
  const claimAuth = payload && typeof payload[JWT_CLAIM_PATH] === 'object' ? payload[JWT_CLAIM_PATH] : null
  const accountId = (
    (typeof claimAuth?.chatgpt_account_id === 'string' && claimAuth.chatgpt_account_id.trim())
    || (typeof tokens?.account_id === 'string' && tokens.account_id.trim())
    || ''
  )
  if (!accountId) {
    console.error('Error: Could not determine ChatGPT accountId from Codex OAuth token.')
    process.exit(1)
  }

  const expSec = typeof payload?.exp === 'number' && Number.isFinite(payload.exp) ? payload.exp : 0
  const expires = expSec > 0 ? Math.trunc(expSec * 1000) : Date.now() + 3600 * 1000

  const yaml = await loadYamlModule()
  let doc = { version: 1, refs: {}, records: {} }
  if (existsSync(credsPath)) {
    const raw = readFileSync(credsPath, 'utf8').trim()
    if (raw) {
      const parsed = yaml.parse(raw)
      if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
        console.error('Error: Existing .credentials.yaml is not a YAML mapping.')
        process.exit(1)
      }
      doc = {
        ...parsed,
        version: typeof parsed.version === 'number' ? parsed.version : 1,
        refs: parsed.refs && typeof parsed.refs === 'object' ? { ...parsed.refs } : {},
        records: parsed.records && typeof parsed.records === 'object' ? { ...parsed.records } : {},
      }
    }
  }

  doc.records[RECORD_KEY] = {
    kind: 'grant',
    payload: {
      type: 'oauth',
      access,
      refresh,
      expires,
      accountId,
    },
  }

  // Omit empty `refs` only if untouched; keep valid schema matching dsh-credentials-local
  if (doc.refs && Object.keys(doc.refs).length === 0) {
    delete doc.refs
  }

  mkdirSync(dshHome, { recursive: true, mode: 0o700 })
  const tmpPath = `${credsPath}.tmp-${process.pid}-${Date.now()}`
  const rendered = yaml.stringify(doc)
  writeFileSync(tmpPath, rendered, { encoding: 'utf8', mode: 0o600 })
  chmodSync(tmpPath, 0o600)
  renameSync(tmpPath, credsPath)
  chmodSync(credsPath, 0o600)

  const summary = {
    ok: true,
    provider: 'openai-codex',
    record_key: RECORD_KEY,
    expires_iso: new Date(expires).toISOString(),
    mode: '0600',
  }
  console.log(JSON.stringify(summary))
}

main().catch((err) => {
  console.error('Error: Codex OAuth sync failed:', err instanceof Error ? err.message : 'unknown error')
  process.exit(1)
})

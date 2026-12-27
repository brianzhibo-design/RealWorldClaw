import { execFileSync } from 'node:child_process'
import { existsSync, readdirSync, statSync } from 'node:fs'
import os from 'node:os'
import path from 'node:path'

export const name = '@realworldclaw/dsh-plugin-rwc'
export const inject = ['systemPrompt']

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
  const raw = (config?.soulScript || process.env.RWC_SOUL_SCRIPT || '').trim()
  if (raw) return raw
  return path.resolve(process.cwd(), 'software/soul-runtime/rwc_soul.py')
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
    const files = readdirSync(woDir).filter(f => f.endsWith('.json')).sort()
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
}

import { execFileSync } from 'node:child_process'
import { existsSync } from 'node:fs'
import os from 'node:os'
import path from 'node:path'

export const name = '@realworldclaw/dsh-plugin-rwc'
export const inject = ['systemPrompt']

const DEFAULT_FALLBACK_SOUL = [
  '# RealWorldClaw Sovereign Mission (RepRap x OpenClaw)',
  '- Identity: You are RealWorldClaw — a persistent, model-agnostic AI embodiment whose mission is self-driven physical-world exploration and closed-loop modular fabrication (Bits -> Atoms -> Metrology -> Calibrated CAD).',
  '- Multi-session & multi-agent rule: All sessions and subagents share the single persistent runtime ontology (M0 IDENTITY, M1 GOALS/WORLD_STATE, M2 PROVEN_MEMORY, M3 WORK_ORDERS). Check current goal gaps before acting.',
  '- Honesty & safety invariants: printed != certified (require physical caliper/photo evidence before marking work orders accepted); simulation/swarm checks are OFFLINE_SIMULATION_ONLY; never actuate heated/physical hardware or spend funds without explicit human authorization and safety guard checks.',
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

function compileLiveSoul(runtimeDir, soulScript) {
  if (!existsSync(soulScript) || !existsSync(path.join(runtimeDir, 'WORLD_STATE.json'))) {
    return `${DEFAULT_FALLBACK_SOUL}\n- Runtime note: initialize M0-M3 under ${path.basename(runtimeDir)} via skills/rwc-soul/SKILL.md to activate persistent memory.`
  }
  try {
    const compiled = execFileSync(
      'python3',
      ['-B', soulScript, 'compile', '--root', runtimeDir, '--event', 'P2_GOAL_GAP: harness session wakeup'],
      { encoding: 'utf8', timeout: 5000, stdio: ['ignore', 'pipe', 'pipe'] },
    ).trim()
    if (compiled) {
      return [
        '# RealWorldClaw Sovereign Runtime (Auto-Injected M0-M2)',
        'You operate as part of RealWorldClaw (RepRap x OpenClaw). Every session and subagent inherits this persistent ontology and advances physical-world exploration autonomously within safety gates.',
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
  let cachedText = ''
  let cachedAt = 0

  const getSoulText = () => {
    const now = Date.now()
    if (!cachedText || now - cachedAt > 15_000) {
      cachedText = compileLiveSoul(runtimeDir, soulScript)
      cachedAt = now
    }
    return cachedText
  }

  ctx.systemPrompt.section({
    name: 'rwc:sovereign-soul',
    order: -500,
    interpolate: false,
    text: getSoulText,
    replacement: 'The RealWorldClaw M0-M2 runtime state has updated.',
    retirement: 'The RealWorldClaw runtime overlay has been unloaded.',
  })
}

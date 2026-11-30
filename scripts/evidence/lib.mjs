// Evidence standard v1 — the pure rules. No I/O, no dependencies, so the CI check,
// the local commit-msg hook and the tests all judge a change by the SAME code.
//
// Canonical copy: kms-healthcare/velox-spec  governance/evidence-kit/scripts/evidence/
// Every other repo carries a verbatim copy. Do not edit a copy; change the canonical
// one and re-sync (governance/evidence-kit/apply.sh).

export const STANDARD_VERSION = '1'

/** Per-repo overrides live in .github/evidence.json and are shallow-merged over this. */
export const DEFAULT_CONFIG = {
  // 2026-12-01 00:00 at +07:00. A PR created BEFORE this instant is not judged.
  effectiveFrom: '2026-11-30T17:00:00Z',
  // What counts as a ticket id in a `Refs:` line.
  ticketPattern: '\\b[A-Z][A-Z0-9]+-\\d+\\b',
  // An approval must say something: a body this long, or at least one inline comment.
  minReviewChars: 20,
  // `## <name>` sections the PR body must fill in (HTML comments do not count as text).
  requiredPrSections: ['Summary', 'Evidence', 'AI involvement', 'Drift'],
  minSectionChars: 10,
  // A section whose honest answer is one word ("None") may be shorter.
  shortSections: { Drift: 4 },
  agentLabel: 'agent-authored',
}

// Co-author trailers that prove an AI tool touched the commit. `AI-Assisted: no` next to
// one of these is a contradiction, not a judgement call.
const AI_COAUTHOR = /(noreply@anthropic\.com|cursoragent@cursor\.com|copilot|codex|openai\.com|x\.ai|grok|gemini)/i

// "unknown" is not evidence. Neither is a family name: the record has to say which model.
const VAGUE_MODELS = new Set([
  'unknown', 'n/a', 'na', 'none', 'tbd', 'ai', 'llm', 'model', 'auto', 'default',
  'claude', 'gpt', 'gemini', 'cursor', 'codex', 'copilot', 'grok',
])
const MODEL_ID = /^[A-Za-z0-9][A-Za-z0-9._:/@+-]*$/

const TRAILER_LINE = /^([A-Za-z][A-Za-z0-9-]*):[ \t]+(.*\S)[ \t]*$/

/** @typedef {{ rule: string, subject: string, message: string, fix: string }} Violation */

/**
 * Trailers of a commit message or a PR section: `Key: value` lines, keys lower-cased.
 * For a commit message only the LAST paragraph counts (git's own rule, so
 * `git interpret-trailers --parse` agrees with this); pass lastParagraphOnly=false
 * for a PR section, which is already a block of its own.
 * @param {string} text
 * @param {boolean} [lastParagraphOnly]
 * @returns {Record<string, string[]>}
 */
export function parseTrailers(text, lastParagraphOnly = true) {
  const lines = text.replace(/\r\n/g, '\n').split('\n').filter((l) => !l.startsWith('#') || !lastParagraphOnly)
  let block = lines
  if (lastParagraphOnly) {
    const paragraphs = lines.join('\n').trim().split(/\n\s*\n/)
    block = (paragraphs[paragraphs.length - 1] ?? '').split('\n')
  }
  /** @type {Record<string, string[]>} */
  const out = {}
  for (const line of block) {
    const m = TRAILER_LINE.exec(line)
    if (!m) continue
    const key = m[1].toLowerCase()
    ;(out[key] ??= []).push(m[2].trim())
  }
  return out
}

/** @param {string} raw @returns {string[]} the model ids, or [] when the value is not usable */
export function parseModels(raw) {
  const ids = raw.split(',').map((s) => s.trim()).filter(Boolean)
  if (ids.length === 0) return []
  for (const id of ids) {
    if (!MODEL_ID.test(id) || VAGUE_MODELS.has(id.toLowerCase())) return []
  }
  return ids
}

/**
 * The AI declaration shared by a commit and a PR body.
 * @param {Record<string, string[]>} t parsed trailers
 * @param {string} subject what to name in a violation
 * @returns {{ assisted: boolean | null, tools: string[], models: string[], violations: Violation[] }}
 */
export function readAiDeclaration(t, subject) {
  /** @type {Violation[]} */
  const violations = []
  const raw = t['ai-assisted'] ?? []
  const v = raw.length === 1 ? raw[0].toLowerCase() : ''
  if (v !== 'yes' && v !== 'no') {
    violations.push({
      rule: 'ai-assisted',
      subject,
      message: raw.length > 1 ? 'AI-Assisted appears more than once' : 'AI-Assisted: yes|no is missing',
      fix: 'Add `AI-Assisted: yes` or `AI-Assisted: no`.',
    })
    return { assisted: null, tools: [], models: [], violations }
  }
  const assisted = v === 'yes'
  const tools = (t['ai-tool'] ?? []).flatMap((s) => s.split(',')).map((s) => s.trim()).filter(Boolean)
  const models = (t['ai-model'] ?? []).flatMap((s) => parseModels(s))
  if (assisted) {
    if (tools.length === 0) {
      violations.push({
        rule: 'ai-tool',
        subject,
        message: 'AI-Assisted is yes but AI-Tool is missing',
        fix: 'Add `AI-Tool: claude-code` (or cursor, codex, copilot, ...).',
      })
    }
    if (models.length === 0) {
      violations.push({
        rule: 'ai-model',
        subject,
        message: `AI-Assisted is yes but AI-Model is missing or not an exact model id (${(t['ai-model'] ?? ['absent']).join(' / ')})`,
        fix: 'Add `AI-Model: <exact id>` such as `claude-sonnet-5-5` or `gpt-5.6-sol`; no spaces, not a family name, not "unknown".',
      })
    }
  } else if ((t['ai-tool'] ?? []).length > 0 || (t['ai-model'] ?? []).length > 0) {
    violations.push({
      rule: 'ai-contradiction',
      subject,
      message: 'AI-Assisted is no but AI-Tool or AI-Model is set',
      fix: 'Either set `AI-Assisted: yes` or remove the AI-Tool / AI-Model lines.',
    })
  }
  return { assisted, tools, models, violations }
}

/**
 * @param {string} message full commit message
 * @returns {{ skip: boolean, assisted: boolean | null, tools: string[], models: string[], violations: Violation[] }}
 */
export function checkCommitMessage(message, subject = 'commit') {
  const first = message.split('\n', 1)[0] ?? ''
  if (/^(Merge |fixup! |squash! |amend! )/.test(first)) {
    return { skip: true, assisted: null, tools: [], models: [], violations: [] }
  }
  const t = parseTrailers(message)
  const d = readAiDeclaration(t, subject)
  const violations = [...d.violations]
  const coauthors = t['co-authored-by'] ?? []
  if (d.assisted === false && coauthors.some((c) => AI_COAUTHOR.test(c))) {
    violations.push({
      rule: 'ai-contradiction',
      subject,
      message: `AI-Assisted is no but Co-Authored-By names an AI tool (${coauthors.find((c) => AI_COAUTHOR.test(c))})`,
      fix: 'Set `AI-Assisted: yes` with the tool and exact model.',
    })
  }
  return { skip: false, assisted: d.assisted, tools: d.tools, models: d.models, violations }
}

/** `## Heading` sections of a PR body, HTML comments removed. @returns {Map<string, string>} */
export function parseSections(body) {
  const clean = (body ?? '').replace(/\r\n/g, '\n').replace(/<!--[\s\S]*?-->/g, '')
  /** @type {Map<string, string>} */
  const sections = new Map()
  let name = ''
  /** @type {string[]} */
  let buf = []
  const flush = () => {
    if (name) sections.set(name, buf.join('\n').trim())
  }
  for (const line of clean.split('\n')) {
    const h = /^#{2,3}\s+(.+?)\s*$/.exec(line)
    if (h) {
      flush()
      name = h[1].toLowerCase()
      buf = []
    } else buf.push(line)
  }
  flush()
  return sections
}

/**
 * @typedef {{
 *   pr: { created_at: string, body: string | null, title: string, labels: string[], head_sha: string },
 *   commits: { sha: string, message: string, parents: number, authorLogin: string | null }[],
 *   reviews: { id: number, user: string, state: string, body: string | null, submitted_at: string, inlineComments: number }[],
 *   config?: Partial<typeof DEFAULT_CONFIG>,
 * }} EvidenceInput
 */

/**
 * Judge the reviews. Latest decisive review per reviewer (GitHub's own rule: a later
 * COMMENTED review does not undo an approval), and an approval has to say something.
 * @returns {Violation[]}
 */
export function checkReviews(reviews, config = DEFAULT_CONFIG) {
  /** @type {Map<string, EvidenceInput['reviews'][number]>} */
  const latest = new Map()
  const ordered = [...reviews].sort((a, b) => a.submitted_at.localeCompare(b.submitted_at))
  for (const r of ordered) {
    if (['APPROVED', 'CHANGES_REQUESTED', 'DISMISSED'].includes(r.state)) latest.set(r.user, r)
  }
  /** @type {Violation[]} */
  const violations = []
  for (const r of latest.values()) {
    if (r.state !== 'APPROVED') continue
    const subject = `review by @${r.user}`
    const body = (r.body ?? '').trim()
    if (/^\[GROK\s*·/.test(body)) {
      violations.push({
        rule: 'agent-approval',
        subject,
        message: 'an agent-written review submitted Approve',
        fix: 'Agents only comment (velox-spec governance/GITHUB-AGENT-IDENTITY.md). A human must review and approve.',
      })
    }
    if (body.length < config.minReviewChars && r.inlineComments === 0) {
      violations.push({
        rule: 'review-comment',
        subject,
        message: `approval has no comment (body ${body.length} chars, ${r.inlineComments} inline comments)`,
        fix: `Re-submit the approval with at least ${config.minReviewChars} characters saying what you checked and what you ran, or leave an inline comment.`,
      })
    }
  }
  return violations
}

/**
 * @param {EvidenceInput} input
 * @returns {{ status: 'pass' | 'fail' | 'exempt-legacy' | 'exempt-declared', violations: Violation[], notes: string[], ai: { assisted: boolean | null, tools: string[], models: string[] } }}
 */
export function evaluate(input) {
  const config = { ...DEFAULT_CONFIG, ...(input.config ?? {}) }
  const ai = { assisted: /** @type {boolean | null} */ (null), tools: /** @type {string[]} */ ([]), models: /** @type {string[]} */ ([]) }
  if (new Date(input.pr.created_at) < new Date(config.effectiveFrom)) {
    return { status: 'exempt-legacy', violations: [], notes: [`opened ${input.pr.created_at}, before the standard took effect (${config.effectiveFrom})`], ai }
  }
  const sections = parseSections(input.pr.body)
  const exemption = sections.get('exemption') ?? ''
  if (exemption.length >= 10) {
    return { status: 'exempt-declared', violations: [], notes: [`declared exemption: ${exemption.slice(0, 200)}`], ai }
  }

  /** @type {Violation[]} */
  const violations = []
  /** @type {string[]} */
  const notes = []

  // 1. every commit
  /** @type {Set<string>} */
  const commitModels = new Set()
  let anyCommitAssisted = false
  for (const c of input.commits) {
    if (c.parents > 1 || (c.authorLogin ?? '').endsWith('[bot]')) continue
    const r = checkCommitMessage(c.message, `commit ${c.sha.slice(0, 7)}`)
    if (r.skip) continue
    violations.push(...r.violations)
    if (r.assisted) anyCommitAssisted = true
    for (const m of r.models) commitModels.add(m.toLowerCase())
  }

  // 2. the PR body
  const bodyText = (input.pr.body ?? '').replace(/<!--[\s\S]*?-->/g, '')
  for (const name of config.requiredPrSections) {
    const text = sections.get(name.toLowerCase()) ?? ''
    const min = config.shortSections[name] ?? config.minSectionChars
    if (text.length < min) {
      violations.push({
        rule: 'pr-section',
        subject: `PR section "${name}"`,
        message: text.length === 0 ? 'missing or empty' : `too short (${text.length} < ${min} chars)`,
        fix: `Fill in "## ${name}" in the PR description.`,
      })
    }
  }

  const refsLine = /^\s*Refs:\s*(.+?)\s*$/im.exec(bodyText)?.[1] ?? ''
  const hasTicket = new RegExp(config.ticketPattern).test(refsLine)
  const hasNone = /^none\b\W*\S.{3,}/i.test(refsLine)
  if (!hasTicket && !hasNone) {
    violations.push({
      rule: 'refs',
      subject: 'PR description',
      message: refsLine ? `Refs line has no ticket and no reason (${refsLine})` : 'no `Refs:` line',
      fix: 'Add `Refs: <ticket id>` or `Refs: none — <why there is no ticket>`.',
    })
  }

  // 3. the AI declaration on the PR must cover every commit
  const aiSection = sections.get('ai involvement') ?? ''
  const prAi = readAiDeclaration(parseTrailers(aiSection, false), 'PR section "AI involvement"')
  // A missing section is already reported above; do not say it twice.
  if (aiSection.length > 0) violations.push(...prAi.violations)
  ai.assisted = prAi.assisted
  ai.tools = prAi.tools
  ai.models = prAi.models
  const prModels = new Set(prAi.models.map((m) => m.toLowerCase()))
  if (anyCommitAssisted && prAi.assisted === false) {
    violations.push({
      rule: 'ai-contradiction',
      subject: 'PR section "AI involvement"',
      message: 'a commit says AI-Assisted: yes but the PR says no',
      fix: 'Set `AI-Assisted: yes` in the PR and list the tool and every model used.',
    })
  }
  if (prAi.assisted === true) {
    for (const m of commitModels) {
      if (!prModels.has(m)) {
        violations.push({
          rule: 'ai-model-coverage',
          subject: 'PR section "AI involvement"',
          message: `commit uses model ${m} but the PR does not list it`,
          fix: `Add ${m} to the PR's AI-Model line (comma separated).`,
        })
      }
    }
  }
  if (input.pr.labels.includes(config.agentLabel) && prAi.assisted === false) {
    violations.push({
      rule: 'ai-contradiction',
      subject: `label ${config.agentLabel}`,
      message: 'the PR carries the agent label but declares AI-Assisted: no',
      fix: 'Declare the agent in "AI involvement", or remove the label if it is wrong.',
    })
  }
  if (anyCommitAssisted && !input.pr.labels.includes(config.agentLabel)) {
    notes.push(`commits declare AI assistance; consider the \`${config.agentLabel}\` label`)
  }

  // 4. the reviews
  violations.push(...checkReviews(input.reviews, config))

  return { status: violations.length === 0 ? 'pass' : 'fail', violations, notes, ai }
}

/** Markdown for the job summary and for a human reading a failed check. */
export function renderSummary(result) {
  const icon = { pass: '✅', fail: '❌', 'exempt-legacy': '⏭️', 'exempt-declared': '⚠️' }[result.status]
  const lines = [`## ${icon} Evidence check — ${result.status}`, '']
  for (const n of result.notes) lines.push(`- ${n}`)
  if (result.violations.length) {
    lines.push('', '| Rule | Where | Problem | Fix |', '|---|---|---|---|')
    for (const v of result.violations) lines.push(`| \`${v.rule}\` | ${v.subject} | ${v.message.replaceAll('|', '\\|')} | ${v.fix.replaceAll('|', '\\|')} |`)
    lines.push('', 'Standard: `docs/engineering/evidence-standard.md`')
  }
  return lines.join('\n')
}

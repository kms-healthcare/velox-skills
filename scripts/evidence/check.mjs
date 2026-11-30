#!/usr/bin/env node
// CI entry point: judge one PR against the evidence standard. Exit 1 when it fails.
//   env: GITHUB_TOKEN, GITHUB_REPOSITORY, and PR_NUMBER (or GITHUB_EVENT_PATH of a PR event)
//   flag: --report-only   print everything, always exit 0 (the grace-period mode)
import { readFileSync, appendFileSync } from 'node:fs'
import { evaluate, renderSummary } from './lib.mjs'
import { collectPr, readRepoConfig } from './gh.mjs'

function prNumber() {
  if (process.env.PR_NUMBER) return Number(process.env.PR_NUMBER)
  const path = process.env.GITHUB_EVENT_PATH
  if (path) {
    const ev = JSON.parse(readFileSync(path, 'utf8'))
    return ev.pull_request?.number ?? ev.number
  }
  throw new Error('set PR_NUMBER or run inside a pull_request event')
}

const reportOnly = process.argv.includes('--report-only')
const repo = process.env.GITHUB_REPOSITORY
const token = process.env.GITHUB_TOKEN
if (!repo || !token) {
  console.error('[evidence/check] GITHUB_REPOSITORY and GITHUB_TOKEN are required')
  process.exit(2)
}

try {
  const number = prNumber()
  const collected = await collectPr({ repo, number, token })
  const result = evaluate({ ...collected, config: readRepoConfig() })

  const summary = renderSummary(result)
  console.log(summary)
  if (process.env.GITHUB_STEP_SUMMARY) appendFileSync(process.env.GITHUB_STEP_SUMMARY, `${summary}\n`)
  for (const v of result.violations) {
    console.log(`::${reportOnly ? 'warning' : 'error'} title=evidence/${v.rule}::${v.subject}: ${v.message}. ${v.fix}`)
  }
  process.exit(result.status === 'fail' && !reportOnly ? 1 : 0)
} catch (error) {
  // An API failure is this tooling's problem, not the author's: fail loudly, never silently pass.
  console.error('[evidence/check] could not evaluate', { repo }, error)
  process.exit(2)
}

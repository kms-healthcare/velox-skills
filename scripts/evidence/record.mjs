#!/usr/bin/env node
// Build the durable evidence record of one MERGED PR and write it as JSON.
//   env: GITHUB_TOKEN, GITHUB_REPOSITORY, PR_NUMBER   flag: --out <file>
// The workflow commits the file to the `evidence-log` branch; GitHub's own PR page is
// the live truth, this is the copy that survives a deleted branch, a purged check log
// and an edited PR description.
import { writeFileSync } from 'node:fs'
import { createHash } from 'node:crypto'
import { evaluate, parseTrailers, parseSections, STANDARD_VERSION } from './lib.mjs'
import { collectPr, collectChecks, readRepoConfig } from './gh.mjs'

const repo = process.env.GITHUB_REPOSITORY
const token = process.env.GITHUB_TOKEN
const number = Number(process.env.PR_NUMBER)
const outIdx = process.argv.indexOf('--out')
const out = outIdx > 0 ? process.argv[outIdx + 1] : 'evidence-record.json'
if (!repo || !token || !number) {
  console.error('[evidence/record] GITHUB_REPOSITORY, GITHUB_TOKEN and PR_NUMBER are required')
  process.exit(2)
}

try {
  const c = await collectPr({ repo, number, token })
  const result = evaluate({ ...c, config: readRepoConfig() })
  const checks = await collectChecks({ repo, sha: c.pr.head_sha, token })
  const raw = c.raw

  const record = {
    standard: STANDARD_VERSION,
    repo,
    number,
    url: raw.html_url,
    title: raw.title,
    author: raw.user?.login,
    base: raw.base.ref,
    head_sha: c.pr.head_sha,
    merged: raw.merged === true,
    merged_by: raw.merged_by?.login ?? null,
    merged_at: raw.merged_at,
    merge_commit_sha: raw.merge_commit_sha,
    created_at: raw.created_at,
    labels: c.pr.labels,
    // The PR body at merge time, verbatim: the declared evidence, AI involvement and drift.
    body: raw.body ?? '',
    body_sha256: createHash('sha256').update(raw.body ?? '').digest('hex'),
    sections: Object.fromEntries(parseSections(raw.body)),
    verdict: { status: result.status, violations: result.violations, notes: result.notes },
    ai: result.ai,
    commits: c.commits.map((k) => {
      const t = parseTrailers(k.message)
      return {
        sha: k.sha,
        author: k.authorLogin,
        subject: k.message.split('\n', 1)[0],
        ai_assisted: t['ai-assisted']?.[0] ?? null,
        ai_tool: t['ai-tool'] ?? [],
        ai_model: t['ai-model'] ?? [],
        co_authored_by: t['co-authored-by'] ?? [],
        refs: t.refs ?? [],
      }
    }),
    reviews: c.reviews.map((r) => ({
      id: r.id,
      user: r.user,
      state: r.state,
      submitted_at: r.submitted_at,
      commit_id: r.commit_id,
      inline_comments: r.inlineComments,
      body: r.body,
    })),
    checks_at_head: checks,
    recorded_at: new Date().toISOString(),
  }
  writeFileSync(out, `${JSON.stringify(record, null, 2)}\n`)
  console.log(`[evidence/record] wrote ${out} (${record.commits.length} commits, ${record.reviews.length} reviews, ${checks.length} checks)`)
} catch (error) {
  console.error('[evidence/record] failed', { repo, number }, error)
  process.exit(2)
}

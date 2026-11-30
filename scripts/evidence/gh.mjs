// GitHub reads for the evidence check and the evidence record. Read-only, no dependencies.
import { readFileSync, existsSync } from 'node:fs'

const API = process.env.GITHUB_API_URL ?? 'https://api.github.com'

async function get(path, token) {
  const res = await fetch(`${API}${path}`, {
    headers: {
      accept: 'application/vnd.github+json',
      authorization: `Bearer ${token}`,
      'x-github-api-version': '2022-11-28',
      'user-agent': 'evidence-standard',
    },
  })
  if (!res.ok) throw new Error(`GET ${path} -> ${res.status} ${await res.text()}`)
  return res.json()
}

async function getAll(path, token) {
  const out = []
  for (let page = 1; page < 50; page++) {
    const sep = path.includes('?') ? '&' : '?'
    const batch = await get(`${path}${sep}per_page=100&page=${page}`, token)
    const items = Array.isArray(batch) ? batch : (batch.check_runs ?? [])
    out.push(...items)
    if (items.length < 100) break
  }
  return out
}

/** `.github/evidence.json` of the working tree; absent means the defaults. */
export function readRepoConfig(path = '.github/evidence.json') {
  if (!existsSync(path)) return {}
  return JSON.parse(readFileSync(path, 'utf8'))
}

/**
 * Everything the rules and the record need about one PR, as the shape lib.mjs takes.
 * @param {{ repo: string, number: number, token: string }} p
 */
export async function collectPr({ repo, number, token }) {
  const base = `/repos/${repo}/pulls/${number}`
  const pr = await get(base, token)
  const rawCommits = await getAll(`${base}/commits`, token)
  const rawReviews = await getAll(`${base}/reviews`, token)

  const reviews = []
  for (const r of rawReviews) {
    // Only an approval's inline comments matter to the rule; fetch just those.
    const inline = r.state === 'APPROVED' ? (await getAll(`${base}/reviews/${r.id}/comments`, token)).length : 0
    reviews.push({
      id: r.id,
      user: r.user?.login ?? 'ghost',
      state: r.state,
      body: r.body ?? '',
      submitted_at: r.submitted_at ?? '1970-01-01T00:00:00Z',
      commit_id: r.commit_id,
      inlineComments: inline,
    })
  }

  return {
    raw: pr,
    pr: {
      number,
      created_at: pr.created_at,
      body: pr.body,
      title: pr.title,
      labels: pr.labels.map((l) => l.name),
      head_sha: pr.head.sha,
    },
    commits: rawCommits.map((c) => ({
      sha: c.sha,
      message: c.commit.message,
      parents: c.parents.length,
      authorLogin: c.author?.login ?? null,
    })),
    reviews,
  }
}

/** Check-run names and conclusions on a commit: "what passed" at merge time. */
export async function collectChecks({ repo, sha, token }) {
  const runs = await getAll(`/repos/${repo}/commits/${sha}/check-runs`, token)
  return runs.map((r) => ({ name: r.name, status: r.status, conclusion: r.conclusion, url: r.html_url }))
}

# Engineering evidence standard (v1)

Applies to every PR **opened on or after 2026-12-01 (Asia/Ho_Chi_Minh)**. PRs opened earlier are not judged.

The rule behind all of it: a change that merges must leave enough behind that someone who was not there can
answer, months later and without asking anyone — **who or what wrote it, which model, why, what was run to
check it, who reviewed it and what they said, and what the design did not cover.**

Canonical copy: `kms-healthcare/velox-spec` → `governance/evidence-kit/`. Every other repo carries a verbatim
copy of `scripts/evidence/`; change the canonical one and re-sync, never a copy.
Builds on the standing rule `velox-spec/governance/GITHUB-AGENT-IDENTITY.md` (agent label, `[GROK · Name]`
prefix, agents only comment, humans approve and merge). Nothing here replaces it.

## 1. Commits — trailers

Last paragraph of every commit message (the same block as `Co-Authored-By`):

```
Refs: VEL-1234                       optional per commit, required once per PR
AI-Assisted: yes | no                required
AI-Tool: claude-code                 required when yes (cursor, codex, copilot, grok, ...)
AI-Model: claude-sonnet-5-5          required when yes: the EXACT model id; comma-separate several
Co-Authored-By: ...                  keep whatever the tool adds
```

- `AI-Model` is an id, not a name: `claude-sonnet-5-5`, not "Claude Sonnet 5.5", "Claude" or "unknown".
  Cursor "Auto" or any router that hides the model: write the id the tool reports for that run; if it
  reports none, `AI-Model: unreported-<tool>` is the honest value and `unknown`/`auto` are rejected.
- "Assisted" means the tool wrote or edited code, tests, config, docs or the commit message itself. Using a
  chatbot to understand a codebase without taking its text is not assisted.
- `AI-Assisted: no` next to an AI `Co-Authored-By` is rejected as a contradiction.
- Merge commits, `fixup!`/`squash!` commits and bot authors (`*[bot]`) are skipped.
- Read it later with `git log --format='%h %(trailers:key=AI-Model,valueonly,separator=%x2C)'`.
  Squash merges here use `COMMIT_MESSAGES`, so the trailers survive into the commit on the default branch.

Agents (Claude Code, Cursor, Codex, ...) are told to write these in `CLAUDE.md` / `AGENTS.md`; the CI check is
what actually enforces it. Humans: `pnpm install` sets `core.hooksPath=.githooks` and `commit.template`, so the
hook rejects a message without the trailers before it leaves your machine (`--no-verify` skips the hook, not CI).

## 2. Pull request — four sections and a ticket

The PR template has them; each must hold real text (HTML comments do not count):

| Section | What goes in it |
|---|---|
| **Summary** + `Refs:` | What and why. `Refs: <ticket>` or `Refs: none — <reason>`. |
| **Evidence** | What you actually ran or saw: commands and results, CI run link, screenshot. "Should work" is not evidence. If behaviour changed, which check would have caught the old bug. |
| **AI involvement** | The same trailers as a commit, once for the whole PR: `AI-Assisted`, `AI-Tool`, `AI-Model`. The model list must include **every** model any commit used. |
| **Drift** | What the PR does that the spec/design does not cover. `None` only if true. |
| Reviewer notes | Not enforced: where to look hardest. |

An agent-written PR also carries the `agent-authored` label; the label with `AI-Assisted: no` is rejected.
A change that is not really a change (release bot, mass rename) may add `## Exemption` with the reason. It passes,
and the reason is stored in the evidence log where an auditor will see it.

## 3. Reviews — an approval says something

- An **Approve** needs a body of at least 20 characters **or** at least one inline comment. Say what you read,
  ran or checked — "LGTM" is rejected. This is enforced by the check, because rulesets cannot require it.
- Agents comment only. An approval whose body starts `[GROK ·` is rejected.
- A later `COMMENTED` review does not undo or excuse an earlier approval; the latest Approve / Request changes
  per reviewer decides.
- The check re-runs when a review is submitted, edited or dismissed, so an empty approval turns the check red
  on the PR it was left on.

## 4. Enforcement

| Piece | Where | Effect |
|---|---|---|
| Local hook | `.githooks/commit-msg` | rejects a commit message without trailers |
| `Evidence check` | `.github/workflows/evidence.yml` | red on a PR that breaks §1–§3 |
| Required status | repo ruleset → required check **`Evidence check`** | makes red block merge. **A repo admin must add it**; until then it is a visible red check, not a gate. |
| `EVIDENCE_REPORT_ONLY=true` | repo variable | downgrades failures to warnings; remove it to enforce |

The check measures **presence and consistency**, not truth: a person can declare `AI-Assisted: no` and be wrong.
It makes lying a deliberate act with a name and a timestamp on it, and it makes the common failure — forgetting —
impossible to do silently.

## 5. The evidence log

When a PR merges, `.github/workflows/evidence-record.yml` writes one file to the **`evidence-log`** branch
(`records/YYYY/MM/pr-<n>.json`): the PR body verbatim, its hash, every commit with its AI trailers, every review
with its full text and the commit it was on, the check runs at the head, merger, timestamps and the check's verdict.
GitHub keeps the live PR; the log is the copy that survives a deleted branch, an expired check log or an
edited description.

```bash
git clone --branch evidence-log --single-branch <repo-url> evidence && cd evidence
# which models wrote merged code, and how many PRs each
jq -r '.ai.models[]?' records/*/*/*.json | sort | uniq -c | sort -rn
# AI-assisted PRs approved with a short review
jq -r 'select(.ai.assisted==true) | select([.reviews[]|select(.state=="APPROVED")|.body|length]|min < 40) | .url' records/*/*/*.json
# PRs merged with a failing evidence verdict (only possible before the check was required)
jq -r 'select(.verdict.status=="fail") | .url' records/*/*/*.json
```

## 6. Per-repo settings

`.github/evidence.json` overrides the defaults (`ticketPattern`, `minReviewChars`, `requiredPrSections`,
`effectiveFrom`, ...). Keep overrides to what is genuinely different about the repo (e.g. solum's ticket ids are
`PD-`/`PP-`), and say why in the PR that adds them.

## 7. Known limits

- The check runs from the PR's own checkout, so a PR that edits `scripts/evidence/` or the workflow is judged by
  its own edit. Treat any diff there as security-sensitive in review.
- The record is written by a workflow with `contents: write` on the `evidence-log` branch only; the default
  branch ruleset does not cover that branch. Do not add a ruleset that blocks it without moving the log elsewhere.
- Agents that commit but never open a PR through the normal path (direct pushes) are outside this; the ruleset
  that forces PRs is what closes that door.

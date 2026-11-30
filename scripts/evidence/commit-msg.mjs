#!/usr/bin/env node
// Local commit-msg hook body: the same commit rules CI applies, at the moment of
// commit instead of ten minutes after the push. `git commit --no-verify` skips it;
// CI is the floor, this is the courtesy.
import { readFileSync } from 'node:fs'
import { checkCommitMessage } from './lib.mjs'

const file = process.argv[2]
if (!file) {
  console.error('usage: commit-msg.mjs <commit-message-file>')
  process.exit(2)
}
const message = readFileSync(file, 'utf8')
  .split('\n')
  .filter((l) => !l.startsWith('# ') && l !== '#')
  .join('\n')
  .trim()
if (message === '') process.exit(0)

const r = checkCommitMessage(message)
if (r.skip || r.violations.length === 0) process.exit(0)

console.error('\ncommit rejected by the evidence standard (docs/engineering/evidence-standard.md):\n')
for (const v of r.violations) console.error(`  - ${v.message}\n    fix: ${v.fix}`)
console.error('\nThe message goes in the LAST paragraph, with any Co-Authored-By line, e.g.\n')
console.error('  AI-Assisted: yes\n  AI-Tool: claude-code\n  AI-Model: claude-sonnet-5-5\n')
console.error('or, for a change no AI touched:  AI-Assisted: no\n')
process.exit(1)

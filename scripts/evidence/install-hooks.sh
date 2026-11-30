#!/bin/sh
# One-time, per clone: use the repo's commit-msg hook and commit template.
# Node repos get this automatically from `pnpm install` (prepare); everyone else runs it once.
set -e
cd "$(git rev-parse --show-toplevel)"
git config core.hooksPath .githooks
git config commit.template .github/commit-template.txt
echo "evidence hooks installed for $(pwd)"

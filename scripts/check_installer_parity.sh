#!/usr/bin/env bash
set -euo pipefail

parity_ref=${PARITY_REF:-origin/release/1.0}
git fetch --no-tags origin \
  +refs/heads/main:refs/remotes/origin/main \
  +refs/heads/release/1.0:refs/remotes/origin/release/1.0

if git diff --exit-code --name-status "$parity_ref" HEAD -- skills .claude-plugin channel; then
  printf 'Installer files match %s.\n' "$parity_ref"
else
  status=$?
  if [[ "$status" == 1 ]]; then
    printf 'Installer parity failed: the files listed above differ from %s.\n' "$parity_ref" >&2
  else
    printf 'Installer parity comparison against %s failed.\n' "$parity_ref" >&2
  fi
  exit "$status"
fi

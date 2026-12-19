#!/usr/bin/env bash
# One incremental pass of `candystore spend sweep`. Extra arguments go straight
# to the command, e.g. `./run.sh --since 7d` to re-read a window.
set -euo pipefail
desk="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo="$(cd "$desk/../.." && pwd)"
uv="${UV:-$(command -v uv || echo /home/delorenj/.local/share/mise/installs/uv/latest/.mise-bins/uv)}"
# The Plane parent walk shells out to `px`, which lives in ~/.local/bin; a
# Candybar executor starts with a bare PATH.
export PATH="$HOME/.local/bin:$PATH"
cd "$repo"
# Never inherit another service's DSN (the Candybar executor once leaked its
# registry URL into every job). CANDYSTORE_DATABASE_URL overrides; otherwise
# candystore falls back to its own 127.0.0.1:5434 default.
if [[ -n "${CANDYSTORE_DATABASE_URL:-}" ]]; then
  export DATABASE_URL="$CANDYSTORE_DATABASE_URL"
else
  unset DATABASE_URL
fi
exec "$uv" run --frozen candystore spend sweep "$@"

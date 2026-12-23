#!/usr/bin/env bash
# Apply rules.txt: archive-then-delete each event type past its retention.
set -euo pipefail
desk="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo="$(cd "$desk/../.." && pwd)"
uv="${UV:-$(command -v uv || echo /home/delorenj/.local/share/mise/installs/uv/latest/.mise-bins/uv)}"
cd "$repo"
# Never inherit another service's DSN (the Candybar executor once leaked its
# registry URL into every job). CANDYSTORE_DATABASE_URL overrides; otherwise
# candystore falls back to its own 127.0.0.1:5434 default.
if [[ -n "${CANDYSTORE_DATABASE_URL:-}" ]]; then
  export DATABASE_URL="$CANDYSTORE_DATABASE_URL"
else
  unset DATABASE_URL
fi
status=0
while read -r type days _; do
  [[ -z "${type:-}" || "$type" == \#* ]] && continue
  echo "== $type older than ${days}d"
  "$uv" run --frozen candystore prune --type "$type" --older-than "$days" --batch 2000 || status=1
done < "$desk/rules.txt"

# Archive retention (2026-12-23, Jarad): keep 90 days of archives on local disk.
# An archive and its manifest go together; a .jsonl.gz is removed only when it
# is older than the cutoff, and its manifest with it. Never touches anything
# that is not a prune archive pair.
archive_dir="${CANDYSTORE_ARCHIVE_DIR:-$HOME/backups/candystore/event-archive}"
keep_days="${CANDYSTORE_ARCHIVE_KEEP_DAYS:-90}"
if [[ -d "$archive_dir" ]]; then
  echo "== archives older than ${keep_days}d in $archive_dir"
  removed=0
  while IFS= read -r -d '' gz; do
    manifest="${gz%.jsonl.gz}.manifest.json"
    rm -f -- "$gz" "$manifest" || { status=1; continue; }
    echo "removed $(basename "$gz")"
    removed=$((removed + 1))
  done < <(find "$archive_dir" -maxdepth 1 -type f -name 'events-*.jsonl.gz' -mtime +"$keep_days" -print0)
  echo "archives removed: $removed"
fi
exit "$status"

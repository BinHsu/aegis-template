#!/usr/bin/env bash
# bin/check goes green on a good folder and red on each thing it watches.
set -uo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
T="$(mktemp -d)"
trap 'rm -rf "$T"' EXIT
fails=0

want() { # want <exit> <text in the output> <name>
  local out rc
  out="$(bash "$REPO/bin/check" "$T" 2>&1)"; rc=$?
  if [[ "$rc" -eq "$1" && "$out" == *"$2"* ]]; then echo "ok   $3"; else echo "FAIL $3: exit $rc, $out"; fails=$((fails + 1)); fi
}
good() { echo "# rules" > "$T/AGENTS.md"; printf '@AGENTS.md\n\n# more\n' > "$T/CLAUDE.md"; }

good; want 0 "✔ CLAUDE.md" "a good folder"
rm "$T/AGENTS.md"; want 1 "no AGENTS.md" "no AGENTS.md"
good; head -c 28000 /dev/zero | tr '\0' x > "$T/AGENTS.md"; want 1 "28000 of 32768" "nearly full"
head -c 33000 /dev/zero | tr '\0' x > "$T/AGENTS.md"; want 1 "drops the last 232" "over the limit"
good; echo "# Claude" > "$T/CLAUDE.md"; want 1 "first line of CLAUDE.md" "CLAUDE.md without the import"
rm "$T/CLAUDE.md"; want 1 "first line of CLAUDE.md" "no CLAUDE.md"
[[ "$fails" -eq 0 ]]

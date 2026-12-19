#!/usr/bin/env bash
# Fails if the CODE has checks or stages that the docs do not describe.
# Makes no network requests (compares local files only).
# EXISTS BECAUSE: on 2026-07-31 the docs were reported "updated" four times when they were not: "updated" was
# reported from the edit made rather than from the file's actual state. Verification must not depend on self-report.
# SKILL.md says how to USE the kit; checks and stages are described in docs/01-PIPELINE-ANATOMY.md, so that is the
# file compared (STAGE_DOC overrides it).
# Usage: bash verify-skill-docs.sh     Exit: 0 all described, 1 something is missing, 2 a file is missing.
KIT_HOME="${KIT_HOME:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)}"
S="${STAGE_DOC:-$KIT_HOME/docs/01-PIPELINE-ANATOMY.md}"
C="$KIT_HOME/audit-checks.py"
O="$KIT_HOME/run-full-audit.sh"
for f in "$S" "$C" "$O"; do [ -f "$f" ] || { echo "❌ missing $f"; exit 2; }; done
MISS=0
echo "=== CHECKS in code vs described in $(basename "$S") ==="
# the section index of stage 2: "1 CANONICAL TARGET DOMAIN, 2 SELF-CANONICAL, 2b ..."
INDEX="$(sed -n '/^- Section index/,/^- /p' "$S" | tr '\n' ' ')"
for n in $(grep -oE 'print\(f?"(\\n)?[0-9]+b?\. [A-Z]' "$C" | grep -oE '[0-9]+b?\.' | tr -d . | sort -Vu); do
  if echo "$INDEX" | grep -qE "(^|[ ,])$n [A-Z]"; then printf "  check %-3s ✓\n" "$n"
  else printf "  check %-3s ✗ NOT DESCRIBED\n" "$n"; MISS=$((MISS+1)); fi
done
echo "=== STAGES in code vs the stage table ==="
for st in $(grep -oE '^step [0-9]+[a-z]?' "$O" | awk '{print $2}' | sort -Vu); do
  if grep -qE "^\| ([0-9a-z]+, )*$st(, [0-9a-z]+)* \|" "$S"; then printf "  stage %-4s ✓\n" "$st"
  else printf "  stage %-4s ✗ NOT DESCRIBED\n" "$st"; MISS=$((MISS+1)); fi
done
echo
if [ "$MISS" -gt 0 ]; then
  echo "❌ DOCS OUT OF DATE: $MISS check(s) or stage(s) exist in code but are not described in $S."
  exit 1
fi
echo "✅ every check and stage in code is described in $S"

#!/usr/bin/env bash
# Fail if a tracked file contains an org URL, token or UUID. This repo is public.
# Prints each hit and exits 1; prints nothing and exits 0 when clean.
#
# Excluded: docs/testing-plan.md (quotes this scan's own patterns) and the saved
# workbook GET response fixture (UUID shapes, placeholder values).
set -u
cd "$(git rev-parse --show-toplevel)" || exit 2

# Token prefixes are split so this file doesn't match itself.
TOKENS='eyJ[A-Za-z0-9_-]{20}|sk-[A-Za-z0-9]{20}|gh''p_|xox''[bp]-'
URLS='sigmacomputing\.io|app\.sigmacomputing\.com/[a-z0-9-]+/workbook'
UUID='[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}'

hits=0
git grep -n -i -E "$URLS|$TOKENS" -- . ':!docs/testing-plan.md' ':!scripts/scrub-scan.sh' && hits=1
git grep -n -i -E "$UUID" -- . ':!**/fixtures/workbook-get-response.json' && hits=1
[ "$hits" -eq 0 ] || echo "scrub scan: remove the lines above before pushing (public repo)" >&2
exit "$hits"

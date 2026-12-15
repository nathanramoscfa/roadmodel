#!/usr/bin/env bash
# Settle the derived letters on the index estimates a refresh built last.
#
#   scripts/settle-letters.sh
#
# Run it from the repo root after a refresh's last update/build_index_estimates.py
# (update-models.yml and update-benchmarks.yml). roadmodel's estimates read the
# AA layer (each estimate's anchors) and the catalog: an unmeasured model's
# estimated multimodal letter is placed against the launch-table peers the
# catalog still lists (src/roadmodel/estimate.py). So a retirement, a pruned
# launch table or a moved AA row can change an estimated letter after
# update/derive_ratings.py and update/model_prose.py ran. Gemini 4 Argon's leave
# day did that to Gemini 4 Carbon's multimodal letter and failed the 2026-12-15
# catalog refresh's derived-ratings test (#1820).
#
# While update/derive_ratings.py --check fails, each pass re-derives the
# letters, re-writes the prose built from them, renders, and rebuilds the
# catalog and the estimates; a settled letter can move a peer's estimate in
# turn. It makes at most three passes, then exits 1 with the derive report if
# the letters still disagree. The first derive's report
# (update/.last-ratings-report.md), which the refresh PRs quote, is kept.
set -euo pipefail

report=update/.last-ratings-report.md
saved="$(mktemp)"
trap 'rm -f "$saved"' EXIT
kept=false
if [ -f "$report" ]; then
  cp "$report" "$saved"
  kept=true
fi

for pass in 1 2 3; do
  if python update/derive_ratings.py --check >/dev/null 2>&1; then
    break
  fi
  echo "Settling the letters on the rebuilt estimates (pass ${pass})"
  python update/derive_ratings.py --write
  python update/model_prose.py --write
  python update/render_md.py
  python update/build_catalog.py
  python update/build_index_estimates.py
done

if [ "$kept" = true ]; then
  cp "$saved" "$report"
fi
if ! python update/derive_ratings.py --check; then
  echo "::error::the letters did not settle on the rebuilt estimates in three passes"
  exit 1
fi

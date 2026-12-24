#!/usr/bin/env bash
# etoro-data-commit.sh — commit + push the eToro catalog refresh.
#
# Runs as ExecStart[1] of etoro-bars-refresh.service AFTER the weekly
# catalog+crypto-bars refresh exits 0 (oneshot chain: later ExecStart
# lines run only on predecessor success). Card
# etoro-catalog-refresh-has-no-commit-path-2da7b2 (OPS-3242) —
# data/etoro/{instruments.csv,catalog-summary.json} are git-tracked
# (.gitignore lines 4-7 carve them out of the `data/` rule) and were
# refreshed Mon 07:05 with NO commit path, so the refresh sat as
# uncommitted WIP on the tony-dell exec checkout — the same loss
# surface OPS-2707 fixed for the gold lab (2026-12-24 sweep stash
# captured the etoro diff alongside the gold data).
#
# Thin wrapper over scripts/lab-data-commit.sh — scope is strictly
# data/etoro (the two tracked catalog files; the ~15MB sitemap cache
# en-markets-sitemap.xml stays gitignored). CHABA_ROLE_COMMIT_OK exec
# escape + git-safe-push.sh per the non-served-checkout rule.
#
# Exit 0 when there is nothing to commit (unchanged sitemap week or a
# previous run already committed).
set -euo pipefail

exec bash "$(dirname "$0")/lab-data-commit.sh" etoro-catalog data/etoro

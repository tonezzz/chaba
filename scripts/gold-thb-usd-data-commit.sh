#!/usr/bin/env bash
# gold-thb-usd-data-commit.sh — commit + push lab data/ refreshes.
#
# Runs as ExecStart[1] of gold-thb-usd-lab.service AFTER the daily
# collect/analyze chain exits 0 (oneshot chain: later steps run only on
# predecessor success). Card gold-thb-usd-lab-fresh-data-csvs-live-on-
# f89b27 (OPS-2707), Tony-approved option (a) 2026-12-23.
#
# Why this exists: experiments/gold-thb-usd-causality/data/*.csv are
# git-tracked and refreshed every morning by collect.py & friends, but
# the exec checkout (role=exec) cannot commit — so refreshed rows sat
# as uncommitted WIP and every other checkout saw data frozen at the
# last manual commit. Worse, the dirty window was a loss surface:
# git-safe-pull autostash-pop conflicts resolve contested paths to HEAD
# (sidecars *.local-conflict-*, 5 found in data/ 2026-12-24) and the
# 2026-12-24 stale-checkout sweep stashed a week of refreshes into
# stash@{0}. Committing minutes after collection shrinks that window
# to ~zero.
#
# Scope (Tony's constraint): strictly
# experiments/gold-thb-usd-causality/data/ — tracked files only, never
# code/cards. The dir is covered by the root .gitignore `data/` rule,
# so plain `git add <dir>` FAILS rc=1 ("paths are ignored") on tony-
# dell where the dir also holds ~390MB of ignored panels — `git add -u`
# stages tracked modifications only and never errors on ignored
# untracked files. Gitignored panels (msci_em/ftse/set*_stocks/…)
# deliberately stay out: they reach other hosts via the nightly
# chaba-data-sync tier mirror (docs/kb/shared-data-tier.md).
#
# CHABA_ROLE_COMMIT_OK=1 is the documented exec-role escape; push goes
# through git-safe-push.sh (safe-pull rebase + push, retry x4) per the
# non-served-checkout rule. kanban-commit on idc03 then converges the
# commit to every other checkout.
#
# Exit 0 when there is nothing to commit (holiday/no-new-bar day or a
# previous run already committed). Commit/push failure exits non-zero
# so emit_run records rc!=0 instead of silently drifting stale again.
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO"

SPEC='experiments/gold-thb-usd-causality/data'

git add -u -- "$SPEC"
if git diff --cached --quiet -- "$SPEC"; then
    echo "gold-thb-usd-data-commit: no data changes"
    exit 0
fi

CHABA_ROLE_COMMIT_OK=1 git \
    -c user.name="lab-data" -c user.email="lab-data@chaba.local" \
    commit -qm "lab data: gold-thb-usd-causality refresh $(date '+%F')" -- "$SPEC"

exec bash scripts/git-safe-push.sh "$REPO"

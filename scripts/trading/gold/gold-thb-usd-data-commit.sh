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
# Thin wrapper over scripts/lab-data-commit.sh (generalized
# 2026-12-25, card etoro-catalog-refresh-has-no-commit-path-2da7b2) —
# same commit/push mechanics, label + pathspec pinned here so the
# already-rendered ExecStart keeps working unchanged.
set -euo pipefail

exec bash "$(dirname "$0")/../../lab-data-commit.sh" \
    gold-thb-usd-causality experiments/gold-thb-usd-causality/data

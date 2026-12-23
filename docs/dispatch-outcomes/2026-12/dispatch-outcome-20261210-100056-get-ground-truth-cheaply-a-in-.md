# Dispatch outcome — ylg-gold-wallet-sell-spread-measure (OPS-2092)

## What happened

The 2026-12-09 tony-omen dispatch actually completed the measurement but
died before reconcile: its changes sat in a local-only "Devin checkpoint"
commit (`39484ec`) on `dispatch/20261209-033454-...` plus two untracked
files, and the stalled-claim reaper moved the card to failed. This run
(tony-omen worktree still intact, reachable via ssh) recovered the work
verbatim, re-verified it against a fresh live quote, and landed it on
this dispatch branch.

## Measured ground truth (re-confirmed 2026-12-10 10:02 ICT)

- `GET https://register.ylgbullion.co.th/api/price/gold` (browser UA +
  `Referer: https://www.ylg.co.th/`), no auth: `bar96.tin` = customer
  SELL (YLG buy), `bar96.tout` = customer BUY (YLG sell), THB/บาททอง.
- Fresh snapshot: tin/tout 60,575/60,645 → spread **70 THB** on 60,610
  mid → **RT ≈ 0.116%** — matches the 12-09 window (70–75 THB → 0.116–0.124%).
- Parity check: bar96 mid within ~0.005% of spot×FX×0.4729
  (spot mid 3,782.21, FX mid 33.885).
- GC=F ≈ 3,798.9 → futures basis **+0.44%** over YLG spot mid (same
  direction as 12-09's +0.54–0.67%): explains why real fills print
  ~0.5% under GC=F parity; cancels in round-trip P&L.
- The in-app Gold Wallet quote remains unverified (app/GET GOLD are
  Cloudflare-walled headless); the public board is the same 96.5% bar
  family — caveat recorded. Card option (b), next real sell fill vs
  same-hour XAU close, remains the confirmation path.

## Changes (this branch, committed)

- `experiments/gold-thb-usd-causality/eval_steps.py` — `COSTS_RT`
  `[0.001, 0.005, 0.010]` → `[0.0015, 0.005, 0.010]` (0.15% = measured
  ~0.12% + margin; 0.5%/1.0% stress bounds retained per spec);
  docstring updated. py_compile clean.
- `docs/kb/gold-trading-ylg.md` — new "Live quote feed & measured
  spread" section (endpoint, field semantics, numbers, GC=F basis
  caveat, re-check instructions) + 2026-12-10 re-confirmation line.
- `docs/ssot/jobs/experiments/2026-12-09-ylg-sell-spread-measure.yml` —
  job trail doc (method, caveats, lessons) + `verification:` block for
  today's snapshot.

## Verify

```
curl -s 'https://register.ylgbullion.co.th/api/price/gold' \
  -H 'User-Agent: Mozilla/5.0' -H 'Referer: https://www.ylg.co.th/' \
  | python3 -c 'import sys,json; d=json.load(sys.stdin); \
    b=d["bar96"]; print("spread THB:", b["tout"]-b["tin"])'
git show --stat HEAD   # 3 files: eval_steps.py, gold-trading-ylg.md, job yml
```

lessons:
- A dispatch that finishes its edits but dies before reconcile can leave the work in a local-only checkpoint commit on the OLD worktree — before redoing, ssh to the prior runner host and check `git log`/`git status` in its `dispatch-wt-*` dir; salvage beats re-measure.
- `git apply` of `git show <checkpoint> --patch` from the old worktree applied cleanly here — checkpoint commits preserve full diffs even when untracked files need separate scp.
- YLG public quote board is a reliable live re-verification source: one curl confirms the measured spread days later (70 THB again on 12-10).

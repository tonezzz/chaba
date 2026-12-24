# Dispatch outcome — god-news-event-overlay (attempt 4, task 20261215-110514)

## What this run did

**No re-run of the eval — the work was already complete and is now
carried on this branch.** Attempt-2 (`devin-task-20261214-200005-…`)
ran all three spec tests on the GDELT hist series (2021→2026,
~1400–2100 covered days/asset) via
`experiments/gold-thb-usd-causality/research/sentiment_overlay_eval.py`
on tony-dell and committed the full deliverable set as `1651fe04220`.
Attempt-3 (`203039`) verified it, added its own outcome doc
(`7277df5b232`), and finished exit-clean — but both merges were held by
the same wall:

- **tony-macbook merge test gate fail-closed** — runner-agent's local
  `close_out` runs the chaba pytest smoke set in the merged worktree.
  tony-macbook has no pytest-capable interpreter the gate can find:
  system python3 lacks pytest, no `{.venv,venv}` exists in the worktree,
  the canonical checkout (`~/CascadeProjects/chaba`), the repos.conf
  path, or `~/CascadeProjects/chaba-tony-dell`; and the uv fallback
  (`_uv_pytest_prefix`) needs `uv` on PATH, but runner-agent.service
  inherits the systemd user-manager PATH
  (`/usr/local/sbin:…:/snap/bin`) which lacks `~/.local/bin` where uv
  lives. Re-verified this run: `systemctl --user show-environment`
  confirms no `~/.local/bin`; `env -i` with that PATH finds no uv and
  no pytest. **Nothing on this host changed since 12-14 — the gate
  will hold again for ANY chaba merge close-out here.**

## What I did this run

- Cherry-picked `1651fe04220` + `7277df5b232` from
  `dispatch/20261214-203039-evaluate-news-sentiment-as-an-` onto this
  branch — zero conflicts (all additive files). Branch now carries the
  complete deliverable set:
  - `docs/reports/news-sentiment-overlay-eval-2026-12-14.md` + `.json`
    (report + raw output)
  - `docs/ssot/jobs/lab/2026-12-14-news-sentiment-overlay-eval.yml`
    (decision record)
  - `experiments/gold-thb-usd-causality/research/
    sentiment_overlay_eval.py` (eval script)
  - prior outcome docs for tasks 200005/203039
- Read the report end-to-end to confirm the verdict and done-when.

## Verdict (unchanged, verified)

**CONTEXT-ONLY** — sentiment does not earn God status; nothing wired
into live strategies.

- **(a) sentiment → forward vol: weak-positive.** xau bottom-decile /
  z<−1 → +20–25% fwd vol (p≤1e-5, symmetric, survives ~60-test MCP
  scrutiny, independently re-verified); set abs-neg tail (score≤−0.10,
  33 episodes) +17–35%; thb weak (+6–10% at h10/h21, tiny abs-neg tail
  inverted = noise); mai null.
- **(b) divergence → reversal: mixed.** THB two-sided coherent
  (p~0.001, resolves toward sentiment direction); MAI up_bear strong
  (−0.8% vs +1.2% at h21, p≈4e-4, 66 episodes); set null; xau untestable
  on this construct (tone never ≤0).
- **(c) gates: null-to-marginal.** MAI dual-mom `divgate_sent_nonneg`
  +7.6pp ret / +3.7pp maxDD / Sharpe 0.86→0.95 — but a single post-hoc
  variant chosen after seeing (b), 18 trades: watch item, do NOT wire.
  Broad sentgate floor .10 hurts (−7.7pp, replicates OPS-2290 collapse);
  sector-mom12 gate binds 2–6 months and doesn't help → null.
- Done-when: report ✓, verdict ✓, registry/wiki correctly untouched
  (no God status earned — sentiment stays a context surface: market
  page + wiki digest).

## Expected merge path (important for the next reader)

runner-agent close_out on tony-macbook will push this branch then hold
on `test gate failed — pytest unavailable` — that is infra, not this
diff. **merge-sweep on idc03 is the designed salvage**: it scans
`origin/dispatch/*`, its verified gate checks unit exit_code +
produced-work (this branch has both: exit 0 expected + 7 changed files
+ `dispatch-outcome-20261215-110514-….md`), and `merge_strict` merges
--no-ff WITHOUT the pytest gate. If the card stalls in `merge_pending`
>~30min after this unit exits, the hold is the known tony-macbook
pytest-gap — the durable fix is host-side (pytest/uv on the
runner-agent PATH or a checkout venv), not another dispatch retry.

## How to verify

- `git log --oneline dispatch/20261215-110514-evaluate-news-sentiment-as-an- -3`
- Report: `docs/reports/news-sentiment-overlay-eval-2026-12-14.md`
- Raw data: `docs/reports/news-sentiment-overlay-eval-2026-12-14.json`
- Decision record: `docs/ssot/jobs/lab/2026-12-14-news-sentiment-overlay-eval.yml`

lessons:
- tony-macbook runner-agent.service PATH lacks ~/.local/bin → the dispatch_repos uv pytest fallback can never resolve there; every chaba merge close-out on this host fails 'pytest unavailable' until the host gets pytest/uv on the service PATH or a checkout .venv — merge-sweep on idc03 (merge_strict, no pytest gate) is the working land path.
- A dispatch retry that finds completed-but-unmerged work should cherry-pick the prior deliverable commits onto its own branch — merge-sweep's verified gate keys on THIS task's exit_code + branch, not the old task's.
- merge-sweep.py merge_strict does NOT run the pytest gate — runner close_out does; a 'test gate failed — merge held' comms line on a pytest-less runner is expected salvage-able state, not a work failure.

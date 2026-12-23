# Dispatch outcome — lab-corporate-political-events (OPS-2704), attempt 2

## What this attempt did

Attempt 1 (tony-dell, `dispatch/25691219-193113-...`) completed the full
study but merge-sweep could not land it: `docs/ssot/event-taxonomy.yml`
(+ `idea-register.yml`) conflicted with master. Tony answered the
merge-conflict board request with **"resolve — let devin resolve the
conflict and land it"**.

This attempt (idc02) therefore did NOT redo the study — it landed the
verified attempt-1 work:

1. Fetched `da8b57a` (`origin/dispatch/25691219-193113-...`, which
   already contained the prior session's own event-taxonomy merge
   resolution) and merged it onto current master `d913de3d`.
2. Resolved the one remaining conflict — `docs/ssot/idea-register.yml`
   — as a union: master's `set-breadth-momentum-nb10` entry AND the
   branch's `corporate-political-event-classes` entry both kept, each
   with its own complete findings tail (the conflict had interleaved
   the two list items over a shared `lessons/screens/findings` block).
   `docs/ssot/event-taxonomy.yml` auto-merged cleanly this time.
3. Verified: both YAMLs parse, no conflict markers, all catalogs +
   report + prereg + engine scripts present, all 5 experiment scripts
   `py_compile` clean, event-store shard counts match the report's
   claims (buyback 106, exec_change 1402, ma_announcement 428,
   dividend_declaration 7342 = 5805 xdate + 1537 ann,
   rights_issue 172 = 93 + 79, product_launch 63, no_confidence 6,
   budget_reading 8).
4. Merge commit `3bc34c21f1e` on
   `dispatch/20261219-221037-tony-asked-chat-2026-12-19-com`.

## Results (from attempt 1 — unchanged, see its outcome doc)

Report: `docs/reports/event-study-corporate-political-2026-12-19.md`
Prior outcome doc (full detail):
`dispatch-outcome-25691219-193113-tony-asked-chat-2026-12-19-com.md`

Headline verdicts: **buyback PROMOTE** (+2.86% announce-day, +5.28%/21d,
n=106, both placebos), **M&A PROMOTE regime-conditional** (−3.44%/21d
concentrated 2024–26), dividend-announcement MONITOR (confirms xdate
verdict via independent anchor; post-hoc no-div subgroup −1.43%/5d),
rights-issue KILL fragile/NULL-leaning, exec_change powered NULL
(n=1365), product_launch NULL but data-limited, political NULLs
structural (n=6/8 — tiny n IS the honest finding).

## How to verify

```
git log --oneline origin/master..HEAD   # merge commit + prior 3 commits
grep -n "corporate-political-event-classes\|set-breadth-momentum-nb10" \
  docs/ssot/idea-register.yml          # both entries present, unioned
python3 -c "import yaml; yaml.safe_load(open('docs/ssot/event-taxonomy.yml'))"
ls experiments/event-corporate-political/catalog/
```

Re-running the study requires the gitignored `data/` (266k SET newswire
filings + panels) which lives in the attempt-1 worktree on tony-dell —
not in this worktree or the shared data tier. Catalogs/report/prereg
are the committed deliverables; `study.py` is deterministic given that
data.

## Follow-ups recommended (carried from attempt 1)

1. Buyback announcement backtest net of ~0.7% RT costs + liquidity check.
2. Pre-register the no-dividend drift subgroup properly.
3. Forward-paper M&A negative drift into 2027 (regime-conditional).
4. Product-launch class needs a Thai business-news archive — filings
   structurally can't see real launches.

spec_coverage:
  - item: "Build event catalogs per class with announcement dates (PIT-safe)"
    status: done
    note: "8 catalogs committed under experiments/event-corporate-political/catalog/ (buyback 106, exec_change 1402, ma_announcement 428, dividend_decl_ann 1537, rights_issue_ann 79, product_launch 35+28 news, no_confidence 6, budget_reading 8); ann_date anchors, 16:30-ICT roll documented"
  - item: "CAR [-1,+1], [-1,+5], [-1,+21] vs matched placebo + market-adjusted"
    status: done
    note: "study.py market-model CAR identical to event_study.car; placebo A same-sector same-t0 + placebo B anchor-shift, B_BOOT=2000; tables in report"
  - item: "Pre-register hypotheses per class"
    status: done
    note: "experiments/event-corporate-political/prereg.yml committed before scoring"
  - item: "Report ALL incl NULLs + n per class honestly"
    status: done
    note: "report docs/reports/event-study-corporate-political-2026-12-19.md — 8 classes, NULLs reported, political tiny-n stated plainly"
  - item: "Done-when: per-class event catalog committed (catalog/)"
    status: done
    note: "catalog/ committed in merge 3bc34c21f1e"
  - item: "report docs/reports/event-study-corporate-political-<date>.md with CAR tables + verdicts"
    status: done
    note: "docs/reports/event-study-corporate-political-2026-12-19.md (298 lines)"
  - item: "idea-register updated"
    status: done
    note: "corporate-political-event-classes entry, stage verdict-survives; union-merged with master's nb10 entry"
  - item: "filing-category mining NLP-lite keyword rules — document precision honestly (sample ~20)"
    status: done
    note: "Thai-regex classifiers + exclusion passes; per-class precision estimates in report (exec ~95%, buyback ~90%, MA ~85%, rights ~85%, dividend ~95%)"
  - item: "attempt-2 scope: resolve merge conflict and land attempt-1 work (Tony's answered request)"
    status: done
    note: "idea-register.yml union-resolved; merge commit 3bc34c21f1e; YAML validated"

lessons:
- Dispatch branches that fail merge-sweep on YAML registries can often be landed by a follow-up dispatch that just merges the old branch and union-resolves — check `git ls-remote origin 'refs/heads/dispatch/*'` for the prior attempt's branch before redoing work.
- idea-register.yml entries share a `lessons/screens/findings/revisit_after/updated` tail — when two entries are added at the same anchor, git interleaves them over ONE tail; resolve by giving each entry its own complete tail, not by picking a side.
- merge-tree/`git merge` conflict sets differ: the sweep flagged event-taxonomy.yml but by land time only idea-register.yml conflicted (the prior session had already resolved taxonomy vs an older master).

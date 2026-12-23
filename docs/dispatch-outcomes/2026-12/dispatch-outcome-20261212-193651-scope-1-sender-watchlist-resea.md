# Dispatch outcome — market-report-research-ingest scope-1 (attempt 2, con01)

## What happened

Attempt 1 (mn01, 17:48) completed the scope-1 recon and produced the
runbook `docs/ssot/jobs/ops/2026-12-12-market-report-research-ingest-scope.yml`,
but its auto-merge was rejected and merge-sweep found no worktree —
the stranded-branch pitfall from KNOWN_PITFALLS. The content was
recovered and landed on master via **PR #353** (commit `8acacbcc81f`),
confirmed present in this worktree.

This attempt (con01, task_class=verify_only) therefore did NOT redo
the recon. It re-verified the one externally-checkable claim and
sharpened the runbook where reality had drifted.

## Re-verification result (con01, 2026-12-12 ~19:45 ICT)

- `https://cdn.ttbwealth.co.th/research/T261211-1.pdf` (P.M. Strategy
  2026-12-11): first request returned **HTTP 503 + Incapsula iframe
  challenge page with `retry-after: 5`** (visid_incap_/incap_ses_
  cookies set). Sleeping ~6s and retrying with the cookie jar returned
  **200 application/pdf, 270432 bytes** — byte size identical to the
  mn01-verified artifact.
- New operational fact vs. attempt 1: Incapsula does NOT always pass
  plain browser-UA curl through cleanly — it intermittently serves a
  503 challenge that clears on a bounded retry. The implementation's
  PDF fetch helper must implement retry honoring `retry-after`
  (≤3 tries), not single-shot fetch + skip.
- pdftotext not installed on con01 — extraction leg not re-run here;
  it was verified on mn01 and the PDF bytes are identical.
- Mail leg still unverifiable from dispatch hosts (no
  hotmail-graph.env on con01/mn01; secrets on tony_dell/idc03) —
  unchanged, remains implementation-checklist step 1–2.

## Changes committed

Branch `dispatch/20261212-193651-scope-1-sender-watchlist-resea`,
commit `62fa100bf81`:

- `docs/ssot/jobs/ops/2026-12-12-market-report-research-ingest-scope.yml`
  — added the 503/retry-after observation to `pdf_side_verified`,
  `open_questions`, and `lessons`; updated `host_scope` to record the
  con01 re-verification. YAML validated.

## Card state / next step

Scope-1 is complete and on master. Per the card comms trail, the next
dispatch should be **implementation**: `scripts/ada/
market-research-update.py` per the runbook's 6-step
implementation_checklist, first live run on tony_dell ~14:45 ICT
timer. This session did not implement (task_class=verify_only, same
scope text as attempt 1).

## How to verify

- Runbook on master: `docs/ssot/jobs/ops/2026-12-12-market-report-research-ingest-scope.yml`
  (PR #353 + this branch's amendment).
- PDF path: `curl -A "<browser UA>" -c cj -b cj
  https://cdn.ttbwealth.co.th/research/T261211-1.pdf` — expect possible
  503 first hit; retry after `retry-after` seconds → 200 PDF.
- Commits: `8acacbcc81f` (master, PR #353), `62fa100bf81` (this
  branch, pending merge).

lessons:
  - ttbwealth CDN Incapsula intermittently returns 503 + retry-after:5 iframe challenge even with browser UA + cookies — fetch helpers need bounded retry, not single-shot.
  - Dispatch re-queue of an already-landed scope task: check card comms + `git log` for the deliverable (PR #353) before redoing work; verify_only class means confirm-and-sharpen, not rebuild.
  - con01 lacks pdftotext/PyMuPDF — PDF extraction verification requires mn01 or a secrets/poppler host.

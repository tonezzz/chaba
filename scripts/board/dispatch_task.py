#!/usr/bin/env python3
"""dispatch_task — shared devin-lane task-text composition.

kanban-dispatch.build_task and runner-agent's devin path each used to
assemble the dispatch prompt by hand; only the kanban-dispatch copy
injected the lesson primer, so ~96% of dispatches (the runner-agent
lane, ~893 claims) ran unprimed and the lesson loop never fired
(runner-agent-primer-coverage; primer-efficacy measurement
2026-11-09). build_task_text() is the single source for the composed
text — spec + TASK_RAILS + KNOWN_PITFALLS + KNOWN_GOOD + RETRY_RAILS +
REPORT_RAILS — so future rail blocks land in both lanes at once.

runner-agent deploys as a single file and resolves this module from a
local chaba checkout (same pattern dr_module() uses for
dispatch_repos); when no checkout is importable the devin path falls
back to plain spec + RAILS — the primer is advisory, never a claim
blocker. KANBAN_PRIMER=0 / KANBAN_PRIMER_GOOD=0 stay honored here.
"""
import os
import sys
from pathlib import Path

import lesson_primer as lp


def _act(card: dict) -> dict:
    """card['action'] read accessor — schema says dict, but marker cards
    carry scalars ('spec-review'). Returns {} for non-dict WITHOUT
    writing, so read-only passes don't stamp action:{} onto cards."""
    a = card.get("action")
    return a if isinstance(a, dict) else {}


TASK_RAILS = """
---
Rails: you are processing kanban card '{id}' (docs/ssot/kanban/cards/{id}.yml).
- Work in the worktree devin-dispatch gave you; do NOT push unless the
  card spec explicitly says to.
- While you work, post progress to the card so the board stays live:
    curl -s -X POST {api}/comment \\
      -H 'Content-Type: application/json' \\
      -d '{{"id":"{id}","from":"devin","text":"<short status>"}}'
- When done, post a final comms entry summarizing outcome + where the
  deliverables are. The dispatcher will mark the action done and move
  the card to review.
- If you need Tony to answer something, raise a board request — do NOT
  edit the card YAML directly (that races the API's flock). Always pass
  options (the click-able choices) and suggested (YOUR recommendation —
  must match one option; the ssot-optimize gate flags open requests
  without it). Marking the recommended option is enough: a dict option's
  recommended:true or a ★ in its label/id auto-fills suggested.
    curl -s -X POST {api}/request \\
      -H 'Content-Type: application/json' \\
      -d '{{"id":"{id}","from":"devin","ask":"<question>","options":["<choice A>","<choice B>"],"suggested":"<choice A>"}}'
- Filing follow-up cards: POST /card with a real spec: — agent-filed
  specced backlog cards auto-arm to queued at create (OPS-2688 loop
  closure), so a spec'd follow-up needs no separate queue step. Pass
  "queue": false only when the card is triage, not work to run.
- If you raised a request and kept working, the answer may arrive while
  you run: board-api appends it to $TASK_DIR/answers.jsonl (one JSON
  object per line: {{"at","card","from","kind","request_id","answer"}}).
  Check that file before finishing; newest line wins per request_id.
- answers.jsonl lines may also carry kind:"comment" — card comms pushed
  live (Tony's notes, Ada's [opinion]-tagged report takes). Treat them
  as review input to weigh; request_id/answer lines (kind:"answer")
  remain the authoritative answer channel.
- If the card opts into the CI pipeline (a `pipeline: ci` field), run
  `python3 scripts/ci/card-pipeline.py {id} --api {api}` near the end —
  it audits your worktree diff and records benchmark before/after on the
  card (docs/ssot/ssot.ci.yml).
- If the task legitimately produces no commits (already done upstream,
  investigation found nothing to change, spec satisfied), post
  'no-op: <reason>' as its own card comms line — merge-sweep's verified
  gate accepts it as the deliverable. A zero-commit finish with no
  marker fails the gate and burns a retry.
- Job cards (the spec adds/changes docs/ssot/infrastructure/ssot.jobs.yml
  entries or systemd/ units): 'merged to master' is NOT done — dispatch
  close-out does not install units. The card's done-when must carry
  install evidence (auto_done_when: file_exists on the committed
  systemd/generated/<host>/<id>.timer + service_active:<id>.timer@<ssh-
  alias>, plus first-run rc=0 or a documented reason it hasn't fired —
  see docs/ssot/templates/card.yml 'job cards'). If your card lacks
  those checks, say so in the outcome — kanban-act holds the card in
  review until the timer is actually active, and jobs-render-drift.py
  FAILs daily on declared-but-uninstalled units.
- Spec coverage is part of done (card dispatch-closeout-spec-coverage-
  gate): merge-sweep/kanban-act hold any verified card whose outcome
  doc declares spec items not-done/partial, and auto-card the gap.
  Your dispatch-outcome doc MUST carry a spec_coverage block BEFORE the
  lessons: list — one entry per spec requirement (phase, bullet,
  deliverable), each marked done|partial|not-done with a one-line note:

      spec_coverage:
        - item: "<spec requirement>"
          status: done|partial|not-done
          note: "<evidence pointer or why not>"

  Declare honestly — 'not-done' is not a failure, it keeps the card
  open with the remainder named instead of silently closing it. If this
  dispatch only covers part of the card's spec, say so per-item; do NOT
  mark uncovered items done.
- Multi-phase cards: if the spec enumerates phases/steps and this task
  only covers some of them, the uncovered phases belong in spec_coverage
  as not-done — the sweep cards the remainder automatically. (Card
  creators: prefer splitting multi-phase work into per-phase cards
  upfront — one card per phase closes cleanly.)
- End your dispatch-outcome doc with a `lessons:` list — 0-5 short
  gotcha lines (one `- ` item each; `lessons: []` if none). The dispatch
  primer harvests them into the next run's KNOWN_PITFALLS block.
""".strip()

# Shared data tier (card ops-shared-data-tier): appended for chaba-repo
# cards only. Replaces the recurring 'worktrees lack experiments/*/data'
# re-stage tax — the nightly chaba-data-sync job mirrors the canonical
# gitignored datasets to ~/CascadeProjects/chaba-data on every job host
# and devin-dispatch/claude-dispatch export it as $DATA_DIR. Keep this
# block tight: it rides EVERY chaba dispatch prompt.
DATA_TIER = """
---
DATA_TIER — shared read-only lab datasets (card ops-shared-data-tier):
- $DATA_DIR points at this host's tier root (~/CascadeProjects/chaba-data,
  nightly mirror of canonical gitignored data). If $DATA_DIR is unset the
  tier isn't populated here — pull live from the canonical paths below.
- Layout (mirrors experiment-relative paths):
    $DATA_DIR/fdi-sector-impact/data/      SET archive (set_stocks/ 87
      panels, us_prices/), news_candidates.jsonl pool, seen-state,
      study outputs — canonical: idc03 served checkout
    $DATA_DIR/fdi-sector-impact/catalog/   promoted event catalog
    $DATA_DIR/gold-thb-usd-causality/data/ xau_usd/usd_thb/mai.csv,
      set{,50,100}*_stocks*/, set_pit_stocks*, set-foreign-trade.csv,
      jump_hazard_*, set_intraday/ — canonical: tony-dell exec checkout
      (set50_factsheets/ ~1.1G doc-store NOT in tier — pull live if a
      fundamentals study needs it)
- READ-ONLY: never write into $DATA_DIR — outputs go to your worktree
  data/ as usual. The nightly --delete mirror will drop stray writes.
- Wiring: scripts taking --data/--data-dir args get the tier path
  directly (e.g. --data "$DATA_DIR/gold-thb-usd-causality/data").
  Scripts with hardcoded DATA=ROOT/"data" need a worktree symlink:
  ln -sfn "$DATA_DIR/<exp>/data" experiments/<exp>/data  (data/ is
  gitignored — safe).
- Freshness: nightly mirror — price panels are safe-stale (<=24h, after
  close). The news pool is <=24h stale: for TODAY's candidates pull live
  `GET https://idc03.taila0626a.ts.net:10000/news-candidates?state=all&limit=500&offset=N`
  into your worktree data/news_candidates.jsonl instead.
- Runbook: docs/kb/shared-data-tier.md
""".strip()

# Appended after TASK_RAILS when the card was requeued after a failed
# attempt (action.attempts > 0 or action.last_failure set) — the next
# session gets the failure evidence instead of a blind re-run.
RETRY_RAILS = """
---
This is attempt {n} for this card — the previous run did NOT merge/verify
cleanly. Prior failure: {failure}
- Read the card's comms for the full trail before starting:
    curl -s {api}/cards | python3 -c "import sys,json; print(json.dumps([c.get('comms') for c in json.load(sys.stdin).get('cards',[]) if c.get('id')=='{id}'], indent=1))"
- Fix the reported failure FIRST; do not repeat the failed approach.
""".strip()

# Design docs/design/report-session-loop.md §2b — appended after
# TASK_RAILS when the card carries `report: <cms-slug>`; the session
# keeps ada-cms-pages/<slug> updated via scripts/ada/cms-report-note.py.
REPORT_RAILS = """
This card is report-linked: ada-cms-pages/{slug}.
- Read the report FIRST: python3 scripts/ada/cms-report-note.py {slug} --read
- As you work, mirror progress into the report's session log:
    python3 scripts/ada/cms-report-note.py {slug} --note "<what changed>"
  (appends meta.timeline + the <!-- session-log:auto --> managed block;
   merges meta per the writer contract — never bare-replace a page)
- Before finishing: the report must reflect the outcome. The report is
  the long-lived artifact; this card is the tracking surface.
""".strip()


def build_task_text(card: dict, host: str, api: str,
                    root: Path | None = None) -> tuple:
    """Compose the devin-lane dispatch prompt for `card`.

    Returns (task_text, primer_lines, good_lines) — callers log the
    line lists to card comms (kanban-dispatch start_pending's
    'primer injected N lesson(s)' note) so the board shows exactly
    what the primer added. `root` is the corpus root the primer scans
    (docs/ssot/jobs, docs/kb, outcome docs, card comms); None lets
    lesson_primer default to its own repo root — the right answer when
    this module was resolved out of a chaba checkout.
    """
    spec = (card.get("spec") or "").strip() \
        or f"{card.get('title','')}\n\n{card.get('note','')}"
    task = spec + "\n\n" + TASK_RAILS.format(id=card["id"], api=api)
    repo = (_act(card)).get("repo", "chaba")
    if repo == "chaba":
        task += "\n\n" + DATA_TIER
    primer_lines: list = []
    good_lines: list = []
    if os.environ.get("KANBAN_PRIMER", "1") != "0":
        try:
            primer_lines = lp.build(card, host, repo, root)
        except Exception as e:  # primer is advisory — never block a run
            print(f"warn: lesson primer failed: {e}", file=sys.stderr)
    if primer_lines:
        task += "\n\n" + lp.format_block(primer_lines, host, repo)
    if os.environ.get("KANBAN_PRIMER_GOOD", "1") != "0":
        try:
            good_lines = lp.build_good(card, host, repo, root)
        except Exception as e:  # good primer is advisory too
            print(f"warn: good primer failed: {e}", file=sys.stderr)
    if good_lines:
        task += "\n\n" + lp.format_good_block(good_lines)
    a = _act(card)
    attempts = int(a.get("attempts") or 0)
    lf = str(a.get("last_failure") or "")
    # last_failure can hold success-text pollution — pre-fix do=retry
    # doors promoted action.result ('exit=0 <journal tail>') verbatim,
    # and re-arms that bypass retry (auto-close -> requeue) never clean
    # it (kanban-selftest-71c594 run-6 was handed 'Prior failure:
    # exit=0 licenses=MIT…' for a run that exited 0). Success text is
    # not failure evidence; don't pose it as RETRY_RAILS' prior
    # failure. dr is optional — when it can't be imported, keep the
    # old pass-through rather than guess.
    try:
        import dispatch_repos as _dr
        if lf and not _dr.result_is_failure(lf):
            lf = ""
    except Exception:
        pass
    if attempts > 0 or lf:
        task += "\n\n" + RETRY_RAILS.format(
            id=card["id"], api=api, n=attempts + 1,
            failure=lf[:400] or "(no detail — inspect the card comms)")
    slug = str(card.get("report") or "").strip()
    if slug:
        task += "\n\n" + REPORT_RAILS.format(slug=slug)
    return task, primer_lines, good_lines

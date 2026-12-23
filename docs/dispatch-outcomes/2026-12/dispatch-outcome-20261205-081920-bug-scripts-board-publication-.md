# Dispatch outcome — attempt 2: verify + deploy-gap repair

Card: `lesson-body-max-20000-silent-truncation-190549` · dispatch `20261205-081920-bug-scripts-board-publication-` · host idc02

## Result: DONE — fix verified live; stale-service gap found and closed

Attempt 1's work was already merged (`946b1be56db` → `0a5eb9b71ce` on
origin/master) and the card auto-closed `done`/`verified` at 07:51.
Attempt 2 existed because of the 07:54 "test gate failed — merge held:
suite timeout (240s)" comm. Investigation showed the merge was NOT
held — the code is on master — and surfaced a real residual: the fix
was merged but **not live**.

### What attempt 2 found and did

1. **Test-gate timeout = load flake, not a failure.** Re-ran the exact
   `REPO_TESTS[chaba]` smoke set locally: **411 passed in 213s** —
   under the 240s cap by only ~27s; on the loaded merge host it tips
   over. Same flake class documented in `dispatch_repos.py`
   (OPS-0200/ADA-0201/KNB-0212).

2. **Deploy gap (the real bug residue).** `chaba-board-api.service` on
   idc03 (user unit, runs
   `~/CascadeProjects/chaba-tony-dell/scripts/board/board-api.py`) had
   been up since **2026-12-04 13:46** — serving pre-fix code ~45min
   after the merge, silent truncation still live. Cause: kanban-commit's
   `git-safe-pull` lost the upstream race 3+ consecutive ticks
   ("pull did not complete — upstream not in HEAD"; pull phase takes
   100–224s while origin/master keeps advancing), and the
   board-api.py-diff self-restart check sits *after* the pull inside
   the retry loop (`kanban-commit.sh:434-455`) — pull failure ⇒ restart
   never evaluated. Same class as OPS-1107.
   - **Fix applied:** `systemctl --user try-restart chaba-board-api.service`
     on idc03 at 08:34:48 (the exact command kanban-commit runs);
     new PID, `/health` → `{"ok": true}`. Served checkout already had
     the merge on disk (verified `MERGE-IN-HEAD` + `DOC_KINDS` present).

3. **Card spec verify step — PASSED live:**
   - `POST /lesson` `format=wikitext`, 22569-char probe body → created
     `Education:Dispatch-Probe-Body-Cap-20261205` (revid 1117) + MDDB
     mirror; `op:get source=wiki` returned **all 22568 chars
     byte-identical** (stripped-equal), tail marker intact — no
     20000-cap truncation.
   - `POST /lesson` 200124-char body → **HTTP 400**
     `body exceeds 200000 chars for kind lesson` — loud cap, no write.
   - Probe cleaned up: `op:delete` removed wiki page + MDDB mirror;
     `op:get` confirms gone.

### Follow-ups carded/commented

- `timer-alert-idc03-kanban-commit` (already in backlog): added
  diagnosis comment — pull race + restart-check ordering; suggested
  evaluating the board-api.py-diff restart independently of pull
  success.
- Job trail: `docs/ssot/jobs/board/2026-12-05-board-api-restart-held-by-pull-race.yml`
- Noted: chaba merge-gate 240s timeout has only ~27s headroom now
  (411 tests / 213s) — worth bumping or trimming.

### How to verify

- `systemctl --user show chaba-board-api.service -p ActiveEnterTimestamp`
  on idc03 → 2026-12-05 08:34:48 (post-merge).
- Probe evidence above; card comms carry the same summary.
- Attempt 1's verify steps still stand: `pytest tests/board` subset,
  `board-api.py --selftest`, `op:get` on `lesson-34d534c1f525`.

lessons:
- A merged fix is not a live fix: kanban-commit's board-api self-restart is gated behind git-safe-pull success — when the pull races and fails, service code stays stale indefinitely. Check `ActiveEnterTimestamp` vs merge time after any board-api merge.
- "suite timeout (240s)" on the chaba merge gate is load flake, not signal — the smoke set is 411 tests/~213s with only ~27s headroom; re-run locally before treating it as a merge blocker.
- `op:get source=wiki` returns the lesson body with the `{{Education|…}}` template and categories stripped — byte-identical round-trip input for `format=wikitext` re-files.
- Live-probe pattern that works for /lesson: create a >20k format=wikitext lesson → op:get byte-compare → op:delete cleans both the Education: page and the MDDB mirror.

# Dispatch outcome — ada-ocb-eval-boardapi-timeout-flake (ADA-2826)

## Result: fix delivered on two branches, pending merge-sweep

The card targets the **ada-voice** repo, but this dispatch worktree is
chaba — same situation as `ada-ocb-eval-flake-ssot-cases-fail-while-b7b456`.
Delivered via the established pattern: an ada-voice `dispatch/<tid>`
branch for merge-sweep's origin-reconcile, plus the chaba-side half on
this branch.

### ada-voice — `origin/dispatch/20261220-085118-goal-stop-ada-ocb-eval-service` @ `5e9f6e6`

Card option **(a)**: raise the timeout + one retry for the context call.

- `opencode/ada_mcp.py`: `_board_get()` gained `retries=` — retries
  transport errors only (`URLError`, `TimeoutError`, `ConnectionError`,
  `http.client.HTTPException`); `HTTPError` still raises immediately.
  All `/board/*` doors are read-only, so retry cannot double-apply.
- `ada_card_context()` now calls `/board/context` with `timeout=45,
  retries=1` (~92s worst case vs the prior 20s hard fail).
- `tests/eval_ocb/cases.yml`: `card-context-pack` `max_elapsed_s`
  15 → 120 — required, because the old 15s budget would still fail a
  slow-but-successful call (the case elapsed ~20s on the flake).
- `tests/test_opencode_ada_mcp_board_retry.py`: new, 5 tests covering
  retry semantics and the context call's timeout/retry contract;
  `test_opencode_ada_mcp_context_pack.py` proxy test updated to the new
  `_board_get` signature.
- `docs/ssot/jobs/ada/2026-12-20-ocb-eval-boardapi-context-timeout.yml`:
  job trail.

Verified: `uv run --with pytest --with pyyaml --with httpx --with mcp
pytest` over the opencode/ada_mcp + ocb_eval suites → **107 passed**;
`scripts/ocb-eval.py --dry-run` → **10/10 PASS** (card-context-pack
6.8s healthy path).

### chaba — this branch (`dispatch/20261220-085118-...`)

Card option **(c)**, the server-side root-cause contributor:
`scripts/board/card-context.py` `referenced_files()` ran
`list(repo.glob(f"**/{name}"))[:1]` per bare filename token — a full
recursive walk of the served checkout per token, repeated for duplicate
names. Now `next(repo.glob(...), None)` (early exit at first hit),
names deduped, capped at 15. Verified manually: same resolution output,
0.17s on this checkout. **Note:** board-api is a long-running process —
this takes effect on the next board-api restart/deploy on idc03, not on
merge alone.

## Delivery path / caveats

- mn01 has no GitHub credential for `tonezzz/ada-voice` (only the chaba
  deploy key). Pushed via tony-dell: `git bundle` → scp → fetch into
  `~/CascadeProjects/ada-voice` → `git push origin dispatch/<tid>`.
- merge-sweep's `sweep_stranded_branches` merges `origin/dispatch/*`
  while the card is in `doing`/`review` (non-terminal). Once merged,
  idc02's `ada-ocb-bridge-sync` (15-min timer) fast-forwards the bridge
  and the next 6-hourly eval picks it up.
- **Stranded branch warning:** the earlier wedge-resilience fix
  `5055f33` (`dispatch/20261219-131111-...`, card
  ada-ocb-eval-flake-ssot-cases-fail-while-b7b456) is STILL unmerged on
  ada-voice origin ~27h after its card closed `done` — its card left
  the sweep's in-scope window before the merge landed, so origin
  reconcile now treats the branch as an orphan. Follow-up card filed
  (see card comms). That fix is complementary (degraded-not-fail for
  infra errors); this card's option (a) stands alone.
- Done-when ("next 4 consecutive 6-hourly runs 10/10 or non-timeout
  failure") can only be observed after merge + bridge sync + ~24h of
  runs — verification is pending by design, not claimed here.

## spec_coverage

- item: "stop ada-ocb-eval.service flapping exit-code on card-context-pack"
  status: partial
  note: >-
    Fix implemented + tested + pushed on ada-voice dispatch branch and
    chaba branch; merge/deploy/4-run verification pending merge-sweep
    and the 6-hourly cadence — cannot be verified inside this session.
- item: "Repo: ada-voice (opencode/ada_mcp.py + tests/eval_ocb/cases.yml)"
  status: done
  note: >-
    Both files changed on origin/dispatch/20261220-085118-goal-stop-ada-ocb-eval-service
    (commits 386c934, 5e9f6e6).
- item: "Candidate fixes (pick one)"
  status: done
  note: >-
    Picked (a) — timeout=45 + one retry on /board/context — plus (c)
    server-side glob bound in chaba card-context.py as the root-cause
    complement. (b) already exists unmerged as 5055f33.
- item: "Done-when: next 4 consecutive 6-hourly runs 10/10 or failures show a non-timeout cause"
  status: not-done
  note: >-
    Requires merge to ada-voice main + idc02 bridge sync + ~24h of
    timer runs; out of session scope. Dry-run verified 10/10.

lessons:
- Dispatch cards naming a foreign repo can still arrive with a chaba worktree — check meta.json `repo`; deliver via `<repo> worktree at ./ada-voice-wt` (gitignored convention) + push `origin/dispatch/<tid>` so merge-sweep's origin reconcile picks it up.
- mn01 has no GitHub creds for tonezzz/ada-voice — only the chaba deploy key. Push foreign-repo dispatch branches by `git bundle` → scp → fetch+push on tony-dell (the ada-voice edit point).
- merge-sweep only merges origin dispatch/* branches whose card is still in doing/review — a card that closes before its branch merges strands the branch as an orphan forever (5055f33 is stuck this way).
- ocb-eval cases carry per-case `max_elapsed_s` budgets — raising a tool timeout without bumping the case budget still FAILs on elapsed.
- `Path.glob("**/name")` wrapped in `list(...)[:1]` walks the entire tree; `next(glob, None)` early-exits — matters on big served checkouts under load.

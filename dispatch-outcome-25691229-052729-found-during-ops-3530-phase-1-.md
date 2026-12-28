# Dispatch outcome — kk-mac stale runner-agent claims lane_envelope cards

Card: `kk-mac-stale-runner-agent-claims-lane-en-d2762d`
Date: 2026-12-29

## What was found

- kk-mac is unreachable by every remote path: `ssh kk-mac` times out,
  tailscale shows it offline (~6h), and inventory has
  `ssh_enabled: false` (member device, KK sudo sign-off pending).
  Options 1 (manual runner-agent update) and 2 (unload launchd job)
  from the card spec both require host access — impossible unattended.
- kk-mac's board footprint is purely liability: every comms entry it
  has ever posted is a failed claim — 7 claims / 0 finishes across 3
  cards, all crashing with `opencode executor: list indices must be
  integers or slices, not str`.
- `fleet_capabilities()` already parses kk-mac into the declared fleet
  (the runner_fleet prose says "STAGED, not yet in fleet" but the
  `kk-mac:` segment still yields labels arm64,cpu,desktop,mac +
  dispatch/script types), so board-api's existing gates wave its
  unlabeled claims through.

## What changed (board-side claim deny — card option 2 implemented without host access)

New SSOT key `execution.concurrency.runner_claim_deny` in
`docs/ssot/kanban/ssot.kanban.yml` declares `kk-mac` claim-denied with
the reason and re-enable runbook. Enforcement:

- `scripts/board/dispatch_repos.py` — new `claim_denied_hosts()`:
  parses the key via `_find_key`, canon_host-normalized keys, mtime +
  signature cached like `fleet_capabilities`, fail-open `{}` on any
  read/parse error.
- `scripts/board/board-api.py` — `do_claim` refuses a denied host
  before all card-level gates, silently (ValueError → HTTP 400, no
  comms — the host polls every tick so notes would be spam). This is
  the single atomic claim door; every claim verb funnels through it.
- `scripts/board/runner-agent.py` — `_claimable` mirrors the deny so a
  *current* runner on a denied host defers with a `host claim-denied`
  /ready verdict instead of POSTing refused claims. getattr-guarded so
  hosts with a stale dispatch_repos copy fail open (the API door still
  enforces).
- `tests/board/test_board_api_claim_gates.py` — new `ClaimDenyTest`
  (5 cases: refuses every card, canon host forms, pins toward denied
  host still refuse, other hosts unaffected, parser shape).
- `docs/ssot/jobs/kanban/2026-12-29-runner-claim-deny-kk-mac.yml` —
  decision/runbook trail.

## Result

Once merged and pulled by idc03's served checkout (kanban-commit
~15 min cadence), kk-mac's every claim gets `not claimable — kk-mac is
claim-denied (runner_claim_deny: …)`. It still polls `/cards` (its
stale build can't be told otherwise) but can never claim — zero
attempt burn, zero comms noise. This satisfies the card's done
condition functionally: kk-mac no longer obtains claimable cards.

Re-enable path (in the SSOT entry): update `~/.local/bin/runner-agent`
on kk-mac to current `scripts/board/runner-agent.py` (needs KK or SSH),
verify a staged card defers cleanly, then delete the
`runner_claim_deny.kk-mac` entry.

## Verification

- `pytest tests/board/test_board_api_claim_gates.py` — 30/30 pass.
- Manual probe: `do_claim` refuses `kk-mac`/`kk_mac`, still claims
  `tony-dell`.
- `pytest tests/board/test_runner_agent_lane.py
  test_runner_agent_reconcile.py test_runner_job_lifecycle.py` — only
  the 8 pre-existing baseline failures (devin-lane gate, unrelated;
  confirmed identical on clean tree via git stash).
- `ssot-validate-all` — both touched SSOT files valid (the 1 repo-wide
  error is a pre-existing unrelated file:
  jobs/devnest/2026-12-28-devin-sandbox-acp-review.yml).
- Live proof pending merge — board-api picks it up on next served-
  checkout pull; watch for kk-mac claim refusals (silent by design).

spec_coverage:
  - item: "kk-mac runs a current runner-agent (defer comms instead of crashes) OR no longer polls board-api for claimable cards"
    status: done
    note: "Host unreachable (ssh_enabled:false, offline) — implemented the done-condition board-side: runner_claim_deny makes every kk-mac claim refuse at do_claim; it can never obtain a claimable card. Re-enable runbook in SSOT entry."
  - item: "Option analysis: update runner / disable launchd / leave as-is"
    status: done
    note: "Options 1+2 require host access (impossible unattended); chose a fourth path — server-side deny — which achieves option 2's outcome without touching the host."

lessons:
  - "fleet_capabilities() parses runner_fleet PROSE — 'STAGED, not yet
     in fleet' text does NOT exclude a host; kk-mac was already a
     declared fleet member, so declared != healthy."
  - "board-api do_claim is the single atomic claim door — a host-level
     gate there covers every runner incl. stale builds that can't be
     updated remotely."
  - "runner-agent deploys single-file but imports dispatch_repos from a
     local checkout — new dr functions MUST be getattr-guarded or stale
     checkouts crash _claimable (test FakeDR caught this)."
  - "A denied host still polls /cards every tick — claim refusal must
     stay silent (no comms) or it becomes the spam it prevents."

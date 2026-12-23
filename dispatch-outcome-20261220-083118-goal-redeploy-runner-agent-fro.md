# Dispatch outcome — timer-alert-idc02-ada-ocb-eval (attempt 2, con01)

## What was done

1. **runner-agent redeploy (spec item 1):** `scp scripts/board/runner-agent.py idc02:~/.local/bin/runner-agent` re-run; md5 `b44d3959ef9975516ff61c1d54d5b522` matches the repo copy on both sides. File was already in sync from the 07:29 attempt today; the scp is idempotent and confirms it.

2. **Journal investigation (spec item 2):** `journalctl --user -u ada-ocb-eval.service` on idc02 plus `~/var/chaba/reports/job-runs.jsonl` history.

## Findings — root cause of the recurring exit-code

The failing case is **`card-context-pack`** in `ada-voice/tests/eval_ocb/cases.yml` (probe card ADA-1837 = `ada-ocb-eval-fixture`, which exists and is healthy).

- Runs 2026-12-20 00:22 and 06:22 (+07) scored 9/10; `card-context-pack` elapsed **20.05s** — exactly the `timeout=20` in `ada_card_context → _board_get("context", …)` (`ada-voice/opencode/ada_mcp.py`). On timeout the tool returns `ok:false` JSON with no `pack_markdown`/`mutations_performed`, so all three `answer_contains` needles miss → case FAIL → service rc=1.
- Same signature on 12-17 (3 consecutive fails) and 12-18 (2 fails); self-recovers when board-api is fast. `job-runs.jsonl` shows the flapping pattern across the week.
- Verified live from idc02 during this dispatch: `ada_card_context("ADA-1837")` returned ok:true, pack_markdown len 4946, in 6.3s; `curl /board/context?ref=ADA-1837` from idc02 = HTTP 200 in ~3.3s.
- **Root cause: board-api on idc03 (`/board/context`) intermittently exceeds the 20s client timeout under load** — not runner-agent, not the eval fixture, not the probe card. (Earlier flaps on this card were a different case, `ssot-host-spec-tony-macbook`, tied to mddb-cms latency — same class of infra-latency flake.)
- Secondary observation: `job-emit` mddb leg also errors intermittently (`"mddb": "error"`, HTTP 404 / timeouts) on recent runs — cosmetic, doesn't affect rc.

## Follow-up filed

- **ADA-2826 `ada-ocb-eval-boardapi-timeout-flake`** (queued): fix belongs in ada-voice — raise/retry the board-api timeout for the context call, or mark tool-timeout cases degraded in `scripts/ocb-eval.py`, or speed up `/board/context` server-side.

## How to verify

- `ssh idc02 md5sum ~/.local/bin/runner-agent` → `b44d3959ef9975516ff61c1d54d5b522`
- `ssh idc02 journalctl --user -u ada-ocb-eval.service --since today` — next timer run 2026-12-20 12:24 +07; if board-api is healthy it should score 10/10 and the timer-sentinel will auto-close this card. If it fails again on `card-context-pack` with ~20s elapsed, ADA-2826 is the fix card.

spec_coverage:
  - item: "Redeploy runner-agent from repository to idc02 via scp"
    status: done
    note: "scp re-run this session; md5 b44d3959 matches repo on idc02:~/.local/bin/runner-agent"
  - item: "Resume/investigate timer for ada-ocb-eval.service on idc02"
    status: done
    note: "journal + job-runs.jsonl reviewed; root cause = board-api /board/context >20s client timeout flake; follow-up ADA-2826 filed"

lessons:
  - ada-ocb-eval 'answer missing' fails with elapsed ≈20.0s mean the board-api call hit the client timeout — check elapsed_s before suspecting fixture rot.
  - This card's spec (runner-agent redeploy) is stale boilerplate; the real defect lives in ada-voice/board-api latency — verify which case FAILs in the journal before redoing the deploy.
  - idc02 user journal only retains current boot; job-runs.jsonl on the host has the full rc history — use it for flapping patterns.

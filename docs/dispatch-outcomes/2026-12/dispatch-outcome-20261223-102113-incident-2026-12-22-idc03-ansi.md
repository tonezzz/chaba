# Dispatch outcome — embed-path boot persistence + Ada memory-search debuggability (MEM-2986)

Card: `embed-path-boot-persistence-ada-memory-s-e962c1`
Branch: `dispatch/20261223-102113-incident-2026-12-22-idc03-ansi`

## What this run did

This card was already substantially implemented by the prior devin session
(2026-12-22, commit `66f259ba54a` on master) plus an ada-voice-side change
(`a72fde94`). This dispatch verified each done-when item against the actual
worktree, filled the one real gap (no test coverage for the new outage
carding path), and carded the optional remainder.

### Item 1 — converge enables embed-pool-shim: DONE (pre-existing)

`ansible/playbooks/embed-pool-converge.yml` lines 98–109 run
`ansible.builtin.systemd` with `scope: user`, `enabled: true`,
`state: started` under `embed_pool_apply`. This both asserts and repairs
enablement+active drift on every converge — a disabled unit (the incident
root cause) now self-heals on the next apply, and converge-check's
`--check --diff` run flags the drift even without apply. Verified:
`git merge-base --is-ancestor 66f259ba54a HEAD` → true; playbook parses.

### Item 2 — embed-probe files a card after N consecutive fails: DONE (pre-existing) + test added

`scripts/ada/embed-probe.py` `_track_outage()`/`_file_outage_card()` file
ONE deduped board card via `POST /card` after `ALERT_AFTER_FAILS=2`
consecutive vector-search failures (~30min at the 15min cadence), latched
by `alerted` in `~/.local/share/ada/embed-probe-down.json` and reset on
recovery so a new outage re-alerts. Board-api write failure does NOT set
the latch (retries next run).

Gap found: zero test coverage for the new path. Added
`tests/ada/test_embed_probe_outage_card.py` — 2 tests covering threshold
filing, the alerted latch, recovery reset/re-alert, and the write-failure
path. Both green; committed as `2d47e7fdd12`.

### Item 3 — ada_memory_search per-plane breakdown: DONE upstream (ada-voice), deploy pending

Per card comms (devin, 2026-12-22 14:20): ada-voice `a72fde94` on main —
memory_search results carry `plane=leader|cms|ops|logs` always, plus
`degraded_banks` + `degraded_planes` on degraded paths; 2136 pytest green.
NOT yet deployed — `deploy-ada.sh` to idc03 restarts prod ada-ha-* services
and awaits Tony approval. Nothing to change in the chaba repo; the audit/
voice surfaces consume the result fields opaquely.

### Item 4 — bank=all single-embed fan-out: NOT DONE (optional, cross-repo)

Lives in ada-voice `backend/memory_ops.py` (the `asyncio.gather` per-bank
fan-out — see `scripts/ada/bank-router-probe.py`) and likely needs an mddb
`/v1/vector-search` API addition to accept a precomputed vector (mddb
server source is not in this repo). Filed follow-up card
`ada-memory-search-bank-all-embed-query-o-bf4b39` (MEM-3128, backlog,
queue:false — optional perf item).

## Changes in this dispatch

- `tests/ada/test_embed_probe_outage_card.py` (new, 104 lines) — commit
  `2d47e7fdd12` on the dispatch branch. No push per dispatch rules.

## Verify

- `python3 -m pytest tests/ada/test_embed_probe_outage_card.py -x -q` → 2 passed
- `python3 -m py_compile scripts/ada/embed-probe.py` → ok
- `python3 -c "import yaml; yaml.safe_load(open('ansible/playbooks/embed-pool-converge.yml'))"` → ok
- Converge enablement: `sed -n '98,109p' ansible/playbooks/embed-pool-converge.yml`
- Live state (already verified by prior session 10:08): `systemctl --user
  is-enabled embed-pool-shim` = enabled on idc03; vector-search 200 on
  :11023/:11027.

spec_coverage:
  - item: "(1) embed-pool-converge.yml asserts is-enabled=enabled and enables on converge"
    status: done
    note: "systemd scope:user enabled:true state:started task at playbook lines 103-109 (commit 66f259ba54a, ancestor of HEAD); converge-check --check also gains enablement drift detection"
  - item: "(2) embed-probe failure path files board card/focus-inbox after N consecutive fails"
    status: done
    note: "scripts/ada/embed-probe.py _track_outage/_file_outage_card, ALERT_AFTER_FAILS=2, deduped until recovery; regression test added this dispatch (2d47e7fdd12)"
  - item: "(3) ada_memory_search degraded results carry per-plane breakdown (banks/planes failed, last_error)"
    status: done
    note: "ada-voice a72fde94 on main per card comms 2026-12-22 — plane + degraded_banks/degraded_planes fields, 2136 tests green; deploy to idc03 awaits Tony approval (prod service restart)"
  - item: "(4) optional: bank=all embeds query once, fans vector out"
    status: not-done
    note: "optional; lives in ada-voice memory_ops + likely needs mddb vector-search precomputed-vector API — filed as MEM-3128 (backlog, queue:false)"

lessons:
  - "Card re-dispatches can arrive after the work already landed — always `git merge-base --is-ancestor <claimed-commit> HEAD` and read the card comms before re-implementing; this run's real delta was test coverage only."
  - "embed-probe outage carding writes to BOARD_API /card with a soft latch in ~/.local/share/ada/embed-probe-down.json — board-api downtime must not latch 'alerted' or the next real outage stays silent (covered by test)."
  - "ada-voice backend code is NOT in the chaba repo (integrations/ada-voice holds only *.patch files) — memory_search/memory_ops changes belong to the ada-voice repo; chaba-side work is probes, cards, and SSOT."

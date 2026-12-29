# Dispatch outcome — digest-engine-multi-source spec-gap remainder

Card: `digest-engine-multi-source-spec-gap` (ref OPS-3003), parent
`digest-engine-multi-source` (OPS-2746), branch
`dispatch/25691222-124651-remainder-of-digest-engine-mul`, host tony-dell.

Uncovered item delivered: **DONE WHEN: fleet-health daily digest
arrives email+TG** — verified live on idc03.

## What was done

1. **Installed the declared units on idc03.** The engine merge
   (87c28ceb) landed the code + ssot.jobs.yml entries + rendered unit
   files, but dispatch close-out does not install units — idc03 still
   ran the pre-merge ExecStarts and had no digest-engine timers.
   Ran `render-jobs.py --host idc03 --install --ids
   digest-engine-fleet-health,digest-engine-tierc-mail,
   gmail-netdata-digest,mail-finance-digest` from the idc03 exec
   checkout (verified 87c28ceb ancestor). All four .timer units now
   active; the legacy pair's ExecStart repointed to
   `digest-engine.py --source <name>`.

2. **First live run + arrival evidence.** Manual
   `systemctl --user start digest-engine-fleet-health.service`
   12:48:12–12:49:00 +07: rc=0, journal shows `day/email sent`,
   `day/tg sent`, `day fully delivered`; week/month/year empty windows
   marked processed; job-emit ExecStopPost rc=0 / mddb 200.
   - email: `gmail.py mail-search "in:sent newer_than:1d"` on idc03 →
     "Fleet health 2026-12-22: …" id `1a29c4bbc213dd35` in SENT.
   - tg: board_notify POST `127.0.0.1:8911/send` → 2xx; the relay
     awaits Telegram `sendMessage` before responding, so 2xx =
     accepted by Telegram for chat -5410424865.
   - state: `~/.local/state/digest-engine/fleet-health/state.json`
     `channels {"day|2026-12-22": [email, tg]}`, `last_sent.day` set —
     the per-window channel tracking means tomorrow's 07:10 timer run
     sends the next window, no duplicate for today.

3. **Found + fixed a live defect in the merged source.** The first
   digest rendered "No job-run envelopes in window" —
   `jobruns.fetch_runs` strips the parsed instant (`_ts`) from returned
   envelopes, so fleet_health's 24h window filter, daily buckets and
   partial rollup all saw `None` (timer-timeline + failed-units
   sections worked, masking it). Fix in `_fetch_runs_retry`: re-attach
   `_ts` from `ts_end`/`ts_start`. Also hardened the daily-bucket edge:
   `fetch_runs` truncates the OLDEST tail at MAX_PAGES on busy windows
   (71k docs/48h observed vs 40k cap), so the coverage edge is now the
   oldest fetched envelope's date — its partially-covered date keeps
   its existing bucket instead of being rebuilt from a truncated slice.
   New `tests/ops/test_digest_fleet_health.py` (4 tests) pins both —
   the fixtures mimic real fetch_runs output (no `_ts`). Live dry-run
   post-fix renders real content: "22 broken · 33 recovered · 1415
   failed runs / 40000 total" across 10 hosts.

4. **Trail**: `docs/ssot/jobs/ops/2026-12-22-digest-engine.yml` gained
   an `install_verify:` block (install, first-run, arrival evidence,
   defect, next scheduled runs).

## Verification

- `pytest tests/ops/test_digest_fleet_health.py` — 4/4 pass.
- Live dry-run `digest-engine.py --source fleet-health --cadence day
  --dry-run` on tony-dell against MDDB :11027 — populated BROKEN/
  RECOVERED sections (22/33), 40000 runs / 10 hosts / 437 pairs.
- idc03: `systemctl --user list-timers` — all four digest timers
  active with next runs 2026-12-23 (fleet-health 07:10, tierc 07:33,
  netdata 06:45; finance Mon 07:32).
- Note: merge gate's fixed REPO_TESTS list does not include the new
  test file — it runs under the nightly chaba-pytest-suite.

## What lands when

The `_ts` fix merges → idc03 `chaba-repo-sync` pulls the exec
checkout → the next `digest-engine-fleet-health.timer` run (daily
07:10) emits populated job-run sections. Today's already-sent digest
carried timer-timeline + failed-units sections only; that is the
expected one-day gap, not a recurring state.

spec_coverage:
  - item: "DONE WHEN: fleet-health daily digest arrives email+TG"
    status: done
    note: "units installed on idc03 (all 4 digest timers active); manual first run rc=0 with day/email+day/tg sent; email confirmed in Gmail SENT (1a29c4bbc213dd35), TG confirmed via relay 2xx-after-sendMessage; per-window channel state recorded so scheduled 07:10 runs continue the cadence"

lessons:
  - "jobruns.fetch_runs strips _ts from returned envelopes (internal sort key) — consumers needing the instant must re-derive via jobruns._parse_ts(ts_end or ts_start); a source that keys windows/buckets on _ts renders silently empty."
  - "fetch_runs keeps the NEWEST MAX_PAGES docs — on windows bigger than the cap the OLDEST tail truncates, so bucket-rebuild edge logic must use the oldest FETCHED timestamp, not the requested since."
  - "jobs.yml changes need render-jobs --host <h> --install ON the target host post-merge — dispatch merge alone leaves declared-but-uninstalled drift until jobs-units-converge's next cycle; a spec-gap 'arrives' item is verified by a manual service start, not just an active timer."
  - "board_notify tg 2xx is strong delivery evidence: ada-tg-relay's /send awaits Telegram sendMessage before answering — no need to ask Tony 'did it arrive'."

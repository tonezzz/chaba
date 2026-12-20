# dispatch outcome — remainder of ops-report-distill-flaky-mdbl-timeouts

Spec-gap remainder dispatch (parent outcome:
`dispatch-outcome-20261220-100603-root-cause-verified-2026-12-20.md`).
Scope was ONLY the three uncovered DONE-WHEN items — the fix itself
(host move con01->idc03 + retry-with-backoff) was already merged as
`79780e41489` and is on origin/master (`e89066b213e`).

## What changed / was done this session

Live-state work (no repo code changes; one trail doc committed):

- **idc03 unit INSTALLED** — after `chaba-repo-sync` pulled the merge
  (~10:33, HEAD `1e98a230ec6`), ran
  `python3 scripts/render-jobs.py --host idc03 --ids report-distill --install`
  on idc03. Rendered marked pair landed in `~/.config/systemd/user/`,
  timer enabled — next elapse **Mon 2026-12-21 04:03:13 +07**. This also
  overwrote the stale hand-installed ada-voice prototype units (their
  ExecStart pointed at `~/CascadeProjects/ada-voice/.venv`).
- **con01 unit RETIRED** — `systemctl --user disable --now
  report-distill.timer` (it was still armed for 2026-12-21 04:00 — would
  have double-run beside idc03), removed `report-distill.{service,timer}`,
  daemon-reload. Left `report-distill.service.d/99-cpu-deprioritize.conf`
  — owned by ansible systemd-governance, inert without a unit.
- **Manual verification run fired on idc03** at 10:34:14 — result
  **rc=2 at 10:40:45** (~6.5min): `cannot scan ada-cms-pages: timed
  out`, `automation registry unreachable`, per-call retry-backoff
  visible in journal (attempt 1/2 warns — new `_post` retry code works).
  job-emit recorded it: `job-runs.jsonl` rc=2, jsonl leg ok, mddb leg
  error (job-runs plane is :11027 — also wedged).

## Key finding — the move is necessary but NOT sufficient right now

The first post-move run failed with the SAME signature as con01's,
because the blocker is now proven server-side: **mddb-cms :11027 has
been wedged ~9h** (since ~01:53; canary 67% timeouts per the 09:55
recheck trail doc; `/v1/health` returns 000/8s+ at ~10:50). Co-location
removed the WAN hop — idc03->idc03 still times out. The fix for the
wedge itself is already in flight on another card:
`mddb-embed-throughput-idc03-spec-gap` has the writegate image
(`localhost/mddb:2.19.14-writegate` `007952d3b3ad`) built + staged on
idc03, **awaiting deploy approval**; fork backpressure code on
`feat/write-admission-backpressure @38e1a9d0`. Until :11027 heals, every
report-distill run — on any host — will fail the ada-cms-pages scan.

## What is NOT done (all time/external gated)

- 3-consecutive-green streak: 0/3. First eligible run is the armed
  timer at 2026-12-21 04:03 +07 — and only goes green if :11027 has
  healed (deploy approval pending) or the wedge breaks.
- cms-auto-* filing rate -> zero: unchanged until greens land; the
  2026-12-20 incident's ~33 review cards remain legitimately open
  (pages still stale — closing now would be premature, exactly as the
  prior outcome doc predicted).
- Closing the 33 `cms-auto-*-digest` review cards as duplicates:
  deferred — gated on a green rerun landing fresh pages. Verified all
  33 are still `column: review` / `review_kind: triage`.

## spec_coverage

```yaml
spec_coverage:
  - item: "DONE-WHEN: 7 consecutive daily rc=0 (or 3 green after move)"
    status: not-done
    note: "Install half DONE (idc03 timer armed 04:03, con01 retired). Green streak 0/3 — first post-move run rc=2 at 10:40 because mddb-cms :11027 is wedged ~9h (server-side, unrelated to host). Next chance 2026-12-21 04:03 +07, gated on wedge healing (writegate deploy awaiting approval on mddb-embed-throughput-idc03-spec-gap)."
  - item: "cms-auto-* card filing rate drops to zero"
    status: not-done
    note: "Cannot drop until digests refresh green; last filing was the 2026-12-20 batch (33 review cards). Same :11027 dependency."
  - item: "Close ~30 cms-auto-*-digest 2026-12-20 review cards as duplicates once rerun lands fresh pages"
    status: not-done
    note: "Rerun did NOT land fresh pages (rc=2 on :11027 wedge) — cards correctly left open in review. 33 digest cards verified still in review/triage; close them via /action do=close after first green run refreshes pages."
  - item: "(context, already merged) host move + retry + ssot.jobs.yml note"
    status: done
    note: "79780e41489 on master; verified live — idc03 exec checkout has commit, rendered unit installed/enabled, con01 unit gone."
```

## Commits

- `c1097c3bde0` — trail doc
  `docs/ssot/jobs/ada/2026-12-20-report-distill-idc03-install-verify.yml`

## How to verify

- `ssh idc03 'systemctl --user list-timers report-distill.timer'` → next
  elapse 2026-12-21 ~04:03 +07, unit file carries the
  `rendered from ssot.jobs.yml` marker.
- `systemctl --user list-unit-files | grep report-distill` on con01 →
  empty (disabled + files removed).
- `grep report-distill ~/var/chaba/reports/job-runs.jsonl` on idc03 →
  today's manual run rc=2 (the wedge data point).
- After the wedge clears: next green run refreshes all <domain>-digest
  pages; then bulk-close the 33 review cards.

lessons:
- render-jobs.py --install is runnable per-host over ssh with --ids <job> — no ansible needed for a single-unit install; it enables the timer and daemon-reloads.
- "cannot scan ada-cms-pages: timed out" from idc03 itself proves the failure is mddb-cms :11027 server-side saturation, not network — check :11027 /v1/health before attributing MDDB timeouts to the client host.
- jobs-units-converge prune only removes rendered-marked .service/.timer files — a moved job's systemd-governance .d drop-in dir stays behind (inert); expect it as cruft, not drift.
- systemctl --user start on a oneshot blocks the ssh session until exit — fire-and-check with is-active/show instead.

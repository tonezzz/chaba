# Dispatch outcome — ops-embed-pool-degraded-to-single-upstre-ba85be

Card: ops-embed-pool-degraded-to-single-upstre-ba85be
Date: 2026-12-22 (~07:00-07:45 +07)

## What was done

**Live remediation (options A + B):**

- **A — idc02 ollama restored.** `ollama.service` (quadlet container) had
  been inactive since 2026-12-12 12:10 (+07), exited status=0 — looks like
  a manual/ops stop, not a crash. Restarted it; the `ollama-data` named
  volume was EMPTY (fresh dirs timestamped at start), so the ollama image
  and both declared models were re-pulled per ssot.ollama-models.yml
  (bge-m3:latest 1.2GB, nomic-embed-text:latest 274MB). Verified:
  `/api/embed` bge-m3 returns 1024d (~8.8s cold first call, CPU VPS).
- **B — tony-dell :11446 tunnel leg fixed.** The `tonydell-ollama-tunnel`
  ssh session on idc03 was half-dead: unit `active` but every forwarded
  channel failed `connect failed` while a fresh `ssh -L` to the same
  target worked instantly (dell's system ollama listens 127.0.0.1:11434,
  sshd Match-Address forwarding for idc03 is fine). `systemctl --user
  restart tonydell-ollama-tunnel.service` → `/api/embed` via :11446
  returns 200 in ~10s (i7-6700 cold).
- kk-mac (:11447 admission shim → host offline) and embed-nest-bridge
  (:11440, no workers) remain down by design — now visible to the watch
  instead of hidden.

**Option D — watch covers overflow legs (the durable fix):**

`scripts/ops/embed-upstream-watch.py` gained a defer-tier availability
leg. Key design decision: **direct /api/embed probes, not race stats.**
Defer legs only race after `defer_after_ms=2500` when primaries stall, so
under healthy-primary conditions they get zero attempts — a recovered
leg's `consec` streak stays stale for hours and stats cannot distinguish
"recovered but untried" from "still broken" (verified live: idc02 still
shows consec=2049 minutes after becoming healthy). Each defer upstream
gets a tiny parallel `POST /api/embed` probe (16s timeout = shim's
EMBED_POOL_TIMEOUT_S; probes go through the same ollama-shaped doors —
admission shim, tunnel, bridge — so they answer honestly). Verdicts:
0/N able → high inbox `overflow-tier-down`; 1 able of >1 declared →
medium `overflow-tier-thin`; alert text lists per-leg host:port=up/DOWN
with probe detail. ssot.jobs.yml note updated; 5 new/updated unit tests
(15 pass).

**Option C (ADA_CMS_PLANE_TIMEOUT_S raise) — not done:** lives in
ada-voice repo + needs deploy-ada.sh; done-when was satisfied via D +
restored legs instead. Flagged as follow-up in the trail doc — embed p50
was ~3.5s under omen CPU load vs the 2.5s breaker, so trips will recur
under load.

## Result / verification

- Pool `/api/embed` probes post-fix: ~0.7s (omen GPU warm, last_ms 57);
  earlier ~1.8-2.0s. mddb-side search was never the problem (~50-300ms).
- Overflow tier: 3/5 legs now serve embeds (idc02 ~9s, con01 ~14s,
  dell-tunnel ~10s — slow but real relief vs zero before).
- `pytest tests/ops/test_embed_upstream_watch.py`: 15 passed.
- Live `--no-alert` run: correctly probes tailnet legs and reports
  per-leg up/DOWN; off-host loopback legs refuse as expected (job runs
  on idc03).
- Pre-existing unrelated test failures: test_render_jobs (3,
  embed-lane-banks missing units — fails on clean tree too),
  test_gs_tools/test_image_set_eval (missing numpy — env issue).

## spec_coverage

- item: "Restore idc02 ollama (option A)"
  status: done
  note: unit active, bge-m3+nomic re-pulled (volume was empty), embed verified
- item: "Fix or retire tony-dell :11446 ssh -L tunnel leg (option B)"
  status: done
  note: half-dead ssh session restarted on idc03; embed 200 verified
- item: "Raise ADA_CMS_PLANE_TIMEOUT_S 2.5→~6s in ada-voice (option C)"
  status: not-done
  note: ada-voice repo + deploy gate; done-when met via D + restored legs; flagged as follow-up in trail doc
- item: "Extend embed-upstream-watch to cover overflow legs (option D)"
  status: done
  note: defer-tier probe leg in scripts/ops/embed-upstream-watch.py + tests + ssot.jobs.yml note + trail doc
- item: "Done-when: >=2 live upstreams <2s OR documented single-upstream+timeout OR watch covers overflow"
  status: done
  note: satisfied by third clause — watch now probes all defer legs and alerts on tier collapse; live tier additionally restored to 3 serving legs

## Files changed

- `scripts/ops/embed-upstream-watch.py` — defer-tier probe leg
- `tests/ops/test_embed_upstream_watch.py` — DeferTierLeg tests, hermetic mocks
- `docs/ssot/infrastructure/ssot.jobs.yml` — embed-upstream-watch note updated
- `docs/ssot/jobs/monitoring/2026-12-22-embed-overflow-tier-watch.yml` — trail doc (new)

## How to verify

- `python3 -m pytest tests/ops/test_embed_upstream_watch.py` → 15 passed
- After merge + idc03 repo-sync, next embed-upstream-watch tick probes
  all 5 defer legs; inbox gets `overflow-tier-*` only on real collapse.
- Live: `ssh idc02 'systemctl --user is-active ollama'` → active;
  `ssh idc03 'curl -s localhost:11446/api/version'` → ollama version.

lessons:
- embed-pool-shim /health `consec`/`dead` stats are RACE stats — defer legs only run when primaries stall >2.5s, so a healthy-but-untried leg keeps a stale failure streak for hours; judge defer legs by direct probe, not counters.
- A systemd `active` ssh -L tunnel can be half-dead (channels fail `connect failed` while unit stays active) — restart the unit before debugging sshd/PermitOpen; a fresh manual `ssh -L` isolates session-vs-policy.
- idc02's ollama-data podman volume was found empty on restart (cause unknown — possible volume prune); declared models must be re-pulled after any container/storage cleanup — consider a models-audit check.
- Single-quoted YAML scalars in ssot.jobs.yml break on apostrophes (`can't`) — write `cannot`.

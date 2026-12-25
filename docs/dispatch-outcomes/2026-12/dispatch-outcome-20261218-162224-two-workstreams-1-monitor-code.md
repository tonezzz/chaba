# dispatch outcome — gmail-oauth-token-expires-every-7-days-t-a91796

Card: `gmail-oauth-token-expires-every-7-days-t-a91796` (AUD-2619)
Branch: `dispatch/20261218-162224-two-workstreams-1-monitor-code`
Commit: `53a4b3637f7` — feat(gmail): gmail-token-watch daily OAuth freshness probe on tony_dell+idc03
Attempt 2 (attempt 1 failed the verified gate with zero commits).

## What changed

**Workstream 1 — monitor (delivered):**

- `scripts/ops/gmail-token-watch.py` (new, stdlib-only): per-host daily
  probe of `~/.config/secrets/ada-gmail-token.json` — refresh-token grant
  at `token_uri` + Gmail profile whoami (same liveness check as
  `gmail-auth.py --check`). State `~/.local/state/gmail-token-watch.json`
  tracks `last_ok_at`, per-refresh-token-fingerprint `consent_at` (the
  7-day Testing-mode fuse anchor; warns at >5d before death), and a
  blind-window anchor (>5d without a successful probe -> alert, the token
  may have died silently). Findings -> deduped board-api `/inbox`
  (24h/condition, never Telegram); exit 1 on dead/missing/malformed/
  blind-window so job-health-sweep/timer-sentinel also sees it. OFF
  SWITCH: `~/.config/gmail-token-watch.off`.
- `docs/ssot/infrastructure/ssot.jobs.yml`: `gmail-token-watch` declared
  on **idc03** (daily 06:50) and **tony_dell** (daily 06:55) — the two
  `ada-gmail-token` slots in ssot.secrets.yml. `scripts/render-jobs.py`:
  id added to `FLEET_SHARED_IDS` (per-host instances).
- `systemd/generated/{idc03,tony_dell}/gmail-token-watch.{service,timer}`
  rendered + committed; `docs/ssot/generated/jobs.*.yml` catalogs
  regenerated — also absorbed pre-existing catalog drift
  (deploy-map-audit@con01, news-event-rescore@idc03) that
  jobs-render-drift was already flagging.
- `scripts/ada/gmail-auth.py`: `_write_token` now stamps `consented_at`
  (ISO UTC) so future grants carry an exact mint timestamp; current
  tokens fall back to file mtime recorded per-fingerprint in state
  (immune to secrets-converge mtime rewrites).
- `docs/ssot/infrastructure/ssot.secrets.yml`: ada-gmail-token note
  updated — consent screen PUBLISHED 2026-12-18; watch named as the
  freshness monitor; supersedes backlog card `gmail-auth-health-timer`.
- `tests/ops/test_gmail_token_watch.py`: 11 unittest cases over the pure
  `evaluate()` (dead/missing/malformed/fresh/age-warn/transient/
  blind-window/blind-recovery/grant-reanchor/fp-stable/scope-warn).
- Trail doc: `docs/ssot/jobs/ops/2026-12-18-gmail-token-watch.yml`.

**Workstream 2 — durable fix (decision recorded):** path chosen =
**publish the OAuth consent screen** — already actioned before this
session: request `publish-the-oauth-consent-screen-for-gcp-67fe61` on
card `gmail-oauth-publish-consent-screen` was answered **"published"**
by Tony 2026-12-18 13:47. Recorded on this card via comms. Caveat
documented: the live grant was minted 2026-12-15 under Testing mode —
whether it survives past ~2026-12-22 is unverified; the watch's
consent-age warn + dead alert is the verification lane. If it dies, one
manual `gmail-auth.py` re-run mints a durable post-publish grant.
Automated re-consent stays manual (interactive Google login).

## Verification

- `pytest tests/ops/test_gmail_token_watch.py` — 11 pass;
  `--selftest` 6/6 fixture legs green.
- Simulated expiry: bogus token file -> `FINDING token-dead [high]`,
  rc=1; missing file -> `token-missing`, rc=1.
- **Live**: ran the script over ssh on **idc03 and tony-dell** against
  the real token -> `ok — token refreshes (tonezzzz@gmail.com)`, rc=0,
  0 findings (grant ~3d old, under the 5d warn line).
- `render-jobs.py --check` OK (516 jobs); `jobs-render-drift.py
  --repo-only` -> 0 fail; `test_render_jobs.py` + `test_jobs_render_
  drift.py` 59 pass total.

## How to verify / what's next

- Post-merge install is the standard job-card path: chaba-repo-sync on
  each host -> ansible `jobs-units-converge` installs+arms the timers
  (first elapse ~06:50/06:55 + ≤5min jitter). Until then the host-side
  jobs-render-drift check FAILs on the declared-but-absent unit —
  expected; converge closes it. Card done-when needs
  `service_active:gmail-token-watch.timer@<host>` evidence post-install.
- Manual check anytime: `python3 scripts/ops/gmail-token-watch.py
  --no-alert` on either host.

lessons:
- jobs-render-drift repo-check also diffs docs/ssot/generated/jobs.<host>.yml catalogs — regenerate via scripts/render-jobs-catalog.py --out docs/ssot/generated after ANY ssot.jobs.yml edit, not just systemd/generated/.
- gmail-token-watch (and key-watch) pattern: per-host credential probes beat a single ssh-aggregator when the secret slot exists on multiple hosts — each host verifies its own file with zero remote deps.
- OAuth refresh-token "expiry" can't be read from the token file — anchor the fuse to consent time (consented_at field / first-seen mtime per token fingerprint) and track last_ok_at for the blind window.
- Sibling cards overlap: gmail-auth-health-timer (backlog) is superseded by this job; gmail-oauth-publish-consent-screen already carried the durable-fix decision — check card family before speccing workstream 2.

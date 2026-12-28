# Dispatch outcome — devin-sandbox-partial-containment-acp-review-blocked

**Card:** `devin-sandbox-partial-containment-acp-review-blocked`
**Dispatch:** 20261228-210435-follow-ups-a-decide-if-sandbox (attempt 1 on
con01; ~10 prior attempts all died in ~4s with exit=1 — executor infra
crashes on tony-omen, no repo issue, nothing to fix there)
**Task:** (a) decide whether `devin --sandbox` is adopted for unattended
dispatch given the shared-/tmp caveat; (b) unblock the ACP review agent
(`devin acp --agent-type review`) which stalled in MCP warm-up; (c) wire
PostToolUse hooks per `devin-feature-gap-2026-12-18.md`.

All three parts delivered. Prior "failed" history was unit-level infra
crashes, not work failures — this run did the actual research + code.

## (a) Sandbox decision — ADOPTED as opt-in `DISPATCH_SANDBOX=1`

Verified on devin 3000.18.13 (tony-omen, tony-dell):

- `/tmp` **is** shared host-wide inside `devin --sandbox` — the card's
  caveat reproduces exactly. $HOME writes → EROFS; workspace writes OK.
- **PrivateTmp is NOT usable**: systemd `PrivateTmp`,
  `TemporaryFileSystem`, `PrivateDevices`, `PrivateNetwork` ALL break
  bwrap userns creation on Ubuntu
  (`apparmor_restrict_unprivileged_userns=1`). Instead the dispatch
  wrapper redirects `TMPDIR`/`XDG_CACHE_HOME` into the taskdir — per-task
  tmp isolation without touching systemd.
- Containment needs **per-path `Write()` scopes** (worktree, taskdir,
  git dirs incl. `.git`); a broad `Write(**)` grant neutralizes it.
  `_sandbox_scopes_write()` emits them into `.devin/config.local.json`
  (git-excluded via `.git/info/exclude`). `DISPATCH_SANDBOX_EXTRA_SCOPES`
  env adds more.
- Sandbox sessions only offer `--permission-mode autonomous`
  (Normal/AcceptEdits/Smart/Bypass hidden) — the wrapper forces it.
- bwrap+socat present on tony-omen, tony-dell, mn01; **absent on con01,
  idc02, idc03** → preflight check fails fast in both `cmd_start` and
  `_devin_run`; sandbox stays opt-in, never default.

## (b) ACP review agent — UNBLOCKED

Root cause of the warm-up stall: **MCP server warm-up**, specifically a
managed-marketplace plugin (`aws-lambda`, uvx binary missing →
"cannot find binary path" warnings) plus user MCP config — not a devin
bug and not fixable by config alone on managed hosts.

Fix shipped: `scripts/devin/acp-review.py` — a standalone ACP driver
(JSON-RPC over stdio) that runs `devin acp --agent-type review` under a
**scrubbed HOME** (zero MCP servers). Verified:

- con01: `session/new` in **3.7s**, full review turn ~8s (was: indefinite
  stall).
- tony-omen: end-to-end review of a seeded diff produced a correct
  finding.
- Auth still works under scratch HOME (credentials come from the CLI's
  own store, not HOME dotfiles that matter here).

This makes the ACP review agent usable as a free independent
reviewer for merge-sweep/QC — drive it via `acp-review.py`, not raw
`devin acp`.

## (c) PostToolUse hooks — WIRED

`dispatch-guard-hook.py` extended per the feature-gap report:

- PostToolUse audit mode: `POSTTOOLUSE_MATCHER` covers
  `exec|write_to_process|write|edit|notebook_edit`; payloads with
  `hook_event_name=="PostToolUse"` (or no event name + `tool_response`
  present, for older devin) are **observe-only** — logged as
  `decision=observe rule=posttooluse`, never block.
- `install_main` wires both PreToolUse and PostToolUse into
  `hooks.v1.json` idempotently.
- Verified live on a scratch dir: merged hooks file correct; PostToolUse
  payloads log observe lines; PreToolUse still denies `git push`
  (exit 2) — it even blocked this session's own push attempt mid-run.

## Changes (committed on `dispatch/20261228-210435-follow-ups-a-decide-if-sandbox`)

- `scripts/devin/devin-dispatch.sh` — `DISPATCH_SANDBOX=1` opt-in:
  bwrap/socat preflight, per-path Write scopes, TMPDIR/XDG redirect,
  forced `autonomous` mode, `${DEVIN_SANDBOX:+--sandbox}` on the devin
  invocation.
- `scripts/devin/dispatch-guard-hook.py` — PostToolUse audit mode +
  dual-event install.
- `tests/devin/test_dispatch_guard.py` — 4 new tests (21 total pass).
- `scripts/devin/runner-tooling.manifest.json` — `devin_dispatch`
  content-pin bumped (contract requires same-commit sha256 bump).
- `scripts/devin/acp-review.py` — **new** ACP review driver.
- `docs/ssot/jobs/devnest/2026-12-28-devin-sandbox-acp-review.yml` —
  decision record + runbook.

## Verification

- `python3 -m pytest tests/devin/ tests/board/test_runner_tooling_contract.py`
  → **122 passed, 219 subtests** (incl. the runner-tools-converge drift
  test that initially failed on the stale pin).
- `bash -n` + `python3 -m py_compile` clean on all touched scripts.
- Live `--install` on scratch dir → correct merged `hooks.v1.json`;
  PostToolUse observe lines + PreToolUse deny both confirmed.
- ACP driver verified end-to-end on con01 AND tony-omen.
- Not pushed (dispatch rule); merge-sweep/closeout handles it.

## spec_coverage

```yaml
spec_coverage:
  - item: "(a) decide if sandbox is adopted for unattended dispatch with a /tmp-sharing caveat (or add tmpfs/private-tmp to the bwrap profile)"
    status: done
    note: "DECIDED: adopted as opt-in DISPATCH_SANDBOX=1. /tmp sharing confirmed unavoidable (PrivateTmp/TemporaryFileSystem/PrivateDevices/PrivateNetwork all break bwrap userns under apparmor_restrict_unprivileged_userns=1); mitigated by TMPDIR/XDG_CACHE_HOME redirect into taskdir + per-path Write scopes + bwrap/socat preflight. Host-gated (absent on con01/idc02/idc03). Runbook: docs/ssot/jobs/devnest/2026-12-28-devin-sandbox-acp-review.yml"
  - item: "(b) unblock the ACP review agent (reduced MCP config for review type or fix its warm-up) - it could become a free independent reviewer for merge-sweep/QC"
    status: done
    note: "UNBLOCKED: root cause = MCP warm-up (aws-lambda marketplace plugin + user MCP config). scripts/devin/acp-review.py runs review agent under scrubbed HOME — session/new 3.7s, full turn ~8s on con01; correct finding on seeded diff on tony-omen. Usable now as independent reviewer."
  - item: "(c) if adopted, wire hooks PreToolUse/PostToolUse next per the feature-gap report devin-feature-gap-2026-12-18.md"
    status: done
    note: "WIRED: dispatch-guard-hook.py PostToolUse audit mode (observe-only, matcher exec|write_to_process|write|edit|notebook_edit) + idempotent dual-event install into hooks.v1.json. Live-verified; PreToolUse deny path unchanged. 4 new tests."
```

## Lessons

- Editing a content-pinned runner tool (`runner-tooling.manifest.json`
  `tools.*`) REQUIRES bumping its sha256 in the same commit —
  `test_runner_tools_converge` fails on the stale pin even though the
  script under test is unrelated.
- `devin --sandbox` shares host /tmp and CANNOT get PrivateTmp — systemd
  namespace options all break bwrap userns creation on Ubuntu
  (`apparmor_restrict_unprivileged_userns=1`); redirect TMPDIR into the
  taskdir instead.
- Sandbox containment is only real with per-path `Write()` scopes —
  `Write(**)` silently grants everything.
- ACP `session/new` stalls were MCP warm-up, not ACP itself: a scrubbed
  HOME (zero MCP servers) takes session/new from indefinite-stall to
  ~4s. `scripts/devin/acp-review.py` is the working driver.
- Sandbox sessions hide every permission mode except `autonomous` —
  don't try to pass `--permission-mode` values that don't exist there.

## Trail

- Decision/runbook: `docs/ssot/jobs/devnest/2026-12-28-devin-sandbox-acp-review.yml`
- Source reports: `infra/devin-feature-gap-2026-12-18.md`,
  `infra/devin-feature-probe-results-2026-12-18.md` (chaba repo)
- Driver: `scripts/devin/acp-review.py`; probe artifacts `/tmp/acp-review*`

# Dispatch outcome — aihub-eval-js-wedged-tab-auto-recovery-f-d762aa-spec-gap (gen=1)

Spec-gap remainder of `aihub-eval-js-wedged-tab-auto-recovery-f-d762aa`.
Two uncovered items: (1) apply wedged-tab retry to the deployed
`settrade-flow-capture.py` copy, (2) verify via natural wedge or injected
mid-run reload.

## What changed

**Repo (this worktree, commit on dispatch branch):**

- `stacks/web/public/apps/ai-hub-extension/background.js` — `pollCommands`
  now races every command handler against `withCommandTimeout`
  (`COMMAND_TIMEOUT_MS` = 120s default, per-command `timeout_ms` override
  clamped 10–240s). A handler promise that never settles (wedged/crashed
  renderer can leave `chrome.scripting.executeScript` pending forever)
  previously pinned `commandBusy=true` and silently killed the entire poll
  loop — the mechanism behind the live outage found below. Timed-out
  commands now ack an error result and the loop keeps draining.
- `stacks/web/public/apps/ai-hub-extension/manifest.json` — 0.4.10 → 0.4.11.
- `tests/ops/test_aihub_bridge_hardening.py` — new
  `test_command_handler_timeout` contract check; new
  `TestFlowCaptureWedgedRetryFunctional` (2 mocked-bridge tests: retry
  once with `reload:true` + fresh `-reload` id on the wedged error string;
  no retry on other errors). Manifest pin bumped to 0.4.11.
- `docs/kb/aihub-page-capture.md` — new "Extension-silent failure mode"
  section: symptoms, watchdog signals, the `commandBusy` hang mechanism,
  and the fact that bare `GET /commands` is NOT proof of extension life.

**Live on tony-dell (ssh, reversible ops):**

- `~/.local/share/chaba-ops/settrade-flow-capture.py` — synced byte-identical
  to repo `scripts/ops/settrade-flow-capture.py` (which already carried the
  wedged-tab retry from parent commit f8ca0ab1). Verified: `diff -q`
  identical, `py_compile` OK, retry markers present (lines 45/152/156).
- `systemctl --user disable --now settrade-flow-capture.timer` — the old
  hand-installed timer (2026-12-30, execs the chaba-ops copy, strftime
  tag-switch) was still enabled alongside the two declared units
  (`settrade-flow-capture-auction`/`-session`, installed 2027-01-02 03:37,
  exec the repo copy). Retired it per the job-declare card's
  "retire-manual" intent — otherwise Monday would double-fire every slot
  and append duplicate lines to `~/set-eval/flow/*/flow.jsonl`. Reversible:
  `systemctl --user enable --now settrade-flow-capture.timer`.

## Live-state findings (reported on dell-aihub-bridge-command-timeouts, OPS-4010)

- The AI Hub **extension itself has been silent ~27h**: last extension
  signal `GET /config` at 2027-01-01 08:58:09 ICT, seconds before the main
  Chrome restart (PID 1648481, up since 08:58:38). Zero `/config`,
  `/commands/ack`, `/page-dump` since; bridge `ai-hub-page-dump` healthy
  (200) and watchdog logging `chrome up but extension silent` hourly.
- This — not the wma1 tab — is why `settrade-flow-capture` timed out all
  six slots on 2027-01-01 (empty `~/set-eval/flow/2027-01-01/`), why
  portfolio fails every 30 min (`no ack ... within 300s`), and why the
  sweep/intraday/depth consumers fail. Card OPS-4010 already tracks the
  outage; my comms there narrow the root cause and list remediation
  (reload extension in `chrome://extensions` — also picks up manifest
  0.4.10/0.4.11 — or restart Chrome on tony-dell; GUI/hands needed).
- Extension confirmed installed+enabled in the Default profile
  (`emeljcclmededmnnnoejcccnbeadeilm`, unpacked path
  `~/CascadeProjects/chaba/stacks/web/public/apps/ai-hub-extension`).

## Verification

- `python3 -m unittest tests.ops.test_aihub_bridge_hardening` — 22 tests
  pass (incl. 2 new flow-capture retry tests + handler-timeout contract).
- `node --check background.js` — OK.
- Deployed copy on tony-dell: byte-identical to repo, compiles, retry
  markers present.
- Live smoke/wedge inject NOT possible: the extension has been dead ~27h,
  so no eval_js consumer can run at all (commands only queue). First real
  proof remains the next natural wedge after the extension is revived —
  now also covered by the 0.4.11 hang-guard once the extension is reloaded.

spec_coverage:
  - item: "apply the same retry to scripts/ops/settrade-flow-capture.py (deployed copy at ~/.local/share/chaba-ops/ on tony-dell)"
    status: done
    note: "repo copy already had retry (parent merge f8ca0ab1); this dispatch synced ~/.local/share/chaba-ops/settrade-flow-capture.py on tony-dell — diff-verified identical, py_compile OK; also retired the leftover manual settrade-flow-capture.timer that would double-fire Monday"
  - item: "Verify: next natural wedge OR inject test by reloading tab mid-run"
    status: partial
    note: "live verify blocked ~27h: entire AI Hub extension silent since 2027-01-01 08:58 ICT (OPS-4010, needs chrome://extensions reload or Chrome restart on tony-dell). Substituted deterministic verification: TestFlowCaptureWedgedRetryFunctional proves retry-once-with-reload:true + fresh id, and no-retry on other errors; deployed copy is byte-identical to the tested repo copy. Natural-wedge proof still pending extension revival"

lessons:
  - "The AI Hub extension's real liveness signals are GET /config, POST /commands/ack, POST /page-dump — bare GET /commands polls also come from the credit-usage sweep and prove nothing."
  - "background.js pollCommands had no timeout around handler(cmd): one never-settling chrome API promise (wedged renderer) pinned commandBusy forever and silently killed ALL eval_js consumers for ~27h — now guarded by COMMAND_TIMEOUT_MS (manifest 0.4.11, needs extension reload)."
  - "Retiring a hand-installed systemd timer is part of the ssot.jobs.yml repoint: settrade-flow-capture.timer stayed enabled after the declared -auction/-session units landed and would have double-written flow.jsonl every slot."
  - "wait_result-style consumers match the FIRST result with a command id — retries must enqueue under a fresh -reload id or they read the stale failure."

# Dispatch outcome — uv-fleet-python-tooling-standard (BEN-3293 / OPS-3296)

## What was done

Live fleet survey + benchmark + lockfile audit; recommendation posted to card
comms; durable record at
`docs/ssot/jobs/infrastructure/2026-12-31-uv-python-tooling-survey.yml`;
follow-up migration card filed as **OPS-3786** (`uv-python-tooling-migration`,
queued).

## Fleet survey (verified 2026-12-31 via ssh probe)

| host | python | uv | pipx | pip | notes |
|---|---|---|---|---|---|
| tony-dell | 3.14.4 | 0.13.7 | 1.8.0 — **zero tools** | 25.1.1 | pipx is dead weight |
| tony-omen | 3.14.4 | 0.14.0 | 5 tools (esphome, ghostroute, mcp, py-spy, workflows-mcp) | 25.1.1 | ~13 service venvs |
| tony-macbook | 3.14.4 | 0.13.0 | none | **none** | already uv-only de facto |
| mn01 | 3.14.4 | 0.12.15 (oldest) | 2 tools (podman-compose, vncdotool) | 25.1.1 | below suggested floor |
| idc02 | 3.12.3 | **none** | none | 24.0 | gap |
| idc03 | 3.12.3 | **none** | none | 24.0 | gap — primary service host (doc-archive + ~7 venvs) |
| con01 | 3.12.3 | **none** | none | 24.0 | gap |
| kk-mac | — | — | — | — | member device, ssh disabled, not surveyed |

## Answers to the evaluation questions

1. **Fleet survey** — table above; uv on 4/7 Linux hosts, pipx on 3 (only 2
   with tools), bare pip everywhere except tony-macbook.
2. **uv tool covers pipx use-cases** — yes, 100%: all 7 pipx tools are
   console-script apps in isolated envs, exactly `uv tool install`'s model;
   `uvx` replaces `pipx run`. No pipx inject/shared-lib workflows found.
3. **venv benchmark** (tony-dell, bank-harvest dep set pypdf+cryptography):
   `python3 -m venv` 3.30s + `pip install` 3.45s = ~6.75s vs `uv venv` 0.06s +
   `uv pip install` 0.96s = ~1.0s → **~6.6x end-to-end, ~55x on venv creation
   alone** (uv venv skips ensurepip bootstrap).
4. **Lockfile story** — 0 pyproject.toml/uv.lock in repo, 23 requirements.txt.
   Confirmed live pip-installed service venvs on idc03 (doc-archive.service
   RUNNING from `~/.local/share/doc-archive/venv`, deployed from
   `stacks/idc01/doc-archive/requirements.txt`) and tony-omen (~13 venvs).
   uv.lock worth piloting on doc-archive first (already `==`-pinned,
   playbook-deployed); other dirs use `>=` ranges — per-service adoption.

## Recommendation: adopt-selectively

Standardize uv for all new/changed Python provisioning + the 4 known
playbook sites + tool installs; install uv on idc02/idc03/con01; `uv tool`
replaces pipx (migrate 7 tools, remove dead pipx on dell); uv floor >=0.13;
uv.lock pilot on doc-archive only.

Explicit non-goals: no existing-venv rewrites, no `uv run` for long-lived
services (holds `~/.cache/uv/.lock` — exec `.venv/bin/<tool>` directly),
no uv for apt-owned python, no repo-wide lockfile migration.

## Deliverables

- Comms: full survey + recommendation posted on the card.
- Trail: `docs/ssot/jobs/infrastructure/2026-12-31-uv-python-tooling-survey.yml`.
- Follow-up card: OPS-3786 `uv-python-tooling-migration` (queued, specced).

## How to verify

- `curl -s https://idc03.taila0626a.ts.net:10000/card/uv-fleet-python-tooling-standard | python3 -m json.tool` — comms carry the survey.
- OPS-3786 on the board carries the migration spec.

spec_coverage:
  - item: "Q1 fleet survey — which hosts have uv vs pipx vs bare pip"
    status: done
    note: "live ssh probe of all 7 Linux hosts; table in jobs yml + comms"
  - item: "Q2 does uv tool install cover the pipx use-cases we actually have"
    status: done
    note: "7 pipx tools enumerated per host; all covered by uv tool install; caveats listed"
  - item: "Q3 quantify uv venv vs python3 -m venv + pip on one playbook path"
    status: done
    note: "tony-dell benchmark on bank-harvest dep set: ~6.6x end-to-end, ~55x venv creation"
  - item: "Q4 lockfile story — requirements.txt -> uv.lock candidates"
    status: done
    note: "23 requirements.txt audited; doc-archive confirmed deployed service venv; pilot recommended"
  - item: "DELIVERABLE: recommendation + per-host gap list"
    status: done
    note: "adopt-selectively posted in comms; gap list in jobs yml"
  - item: "DONE WHEN: migration card filed if warranted"
    status: done
    note: "OPS-3786 uv-python-tooling-migration created queued with full spec"

lessons:
  - "board-api POST /card rejects priority 'normal' — valid set is high|medium|low; and free_lane is not a valid action.lane value (lane whitelist is separate)."
  - "uv venv does NOT seed pip by design — playbook migrations must switch `venv/bin/pip` calls to `uv pip install --python venv/bin/python`, not assume pip exists in the new venv."
  - "pipx list --short prints nothing (not 'none') when empty — tony-dell's pipx 1.8.0 looked installed but has zero tools; verify with `pipx list` not just --version."
  - "`find ~ -maxdepth` over ssh on tony-omen hangs (>10s, huge home) — scope venv discovery with ls -d ~/.venvs/*/ instead."

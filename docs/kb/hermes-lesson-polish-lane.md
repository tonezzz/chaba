---
title: Hermes Executor Lane — lesson_polish + bounded classes (OPS-1477)
category: operations
status: verified
created: 2027-01-01
updated: 2027-01-02
tags:
  - hermes
  - kanban
  - lesson-polish
  - idc02
  - ops-1477
  - runner-agent
source: verified-ops
---

# Hermes Executor Lane (`OPS-1477` + bounded-class expansion)

Bounded, non-git Kanban executor lane running NousResearch `hermes-agent` (`v0.23.3`) on `idc02` for recurring Education wiki polish (`OPS-1477` / `lesson-polish-run`) and bounded text classes (`summary`, `structured_extract`), replacing Devin tokens with LiteLLM `gemini-3.5-flash-lite` (`litellm-chaba`).

## Architecture & Safety Invariants

- **Runner entrypoint:** `scripts/hermes/hermes_lesson_polish_runner.py`, launched by `scripts/board/runner-agent.py` (`start_hermes_lane`) via `rt_launch()`.
- **Allowed task classes:** `ALLOWED_TASKS = {"lesson_polish", "summary", "structured_extract"}` (mirrored in `dispatch_repos.HERMES_TASK_CLASSES` / `runner-agent.HERMES_TASK_CLASSES`). Unknown task classes or executors fail closed and **never** fall back to `devin`.
- **Isolated runtime:** every task runs inside its own per-task `$DISPATCH_DIR/tasks/<id>/hermes_home`. `idc02:~/.hermes/config.yaml` and `~/.hermes/kanban.db` are never touched (no second board), and `hermes_home/.env` is unlinked in `finally`.
- **Surgical MCP tools** (`scripts/bench/hermes_lesson_polish_mcp.py`, `lesson_polish` class only):
  - `lesson_get` — reads the lesson payload.
  - `lesson_touch_meta` — metadata-only update (`level`, `next_review`); leaves body bytes untouched.
  - `lesson_insert_pointer` — deterministic pointer insert before `=== ไทย ===` or `<h3>ไทย</h3>`.
- **Deterministic verifier (`verify_run`):** checks `R1/R3/R4` cleared, `no_unsolicited_body_edit`, `thai_preserved`, `pointer_before_thai`, `non_destructive_len`, and `valid_next_review`.
- **Seed-file safety guard:** cards carrying `hermes_seed_file` (restricted to `evals/hermes-lesson-polish/`) are strictly shadow-only — `start_hermes_lane()` forces `HERMES_LIVE_UPSERT=0` and the runner exits `2` if `--seed-file` is combined with `--live-upsert`.
- **Non-git closeout:** `merge-sweep.py` skips `NON_GIT_EXECUTORS = frozenset({"hermes", "nlm_batch"})`; `finish_hermes_lane()` posts review evidence from `verdict.json` + `taskdir/exit_code`.

## Bounded classes (`summary`, `structured_extract`)

Admitted 2027-01-01 (card `hermes-lane-expansion-eval-admit-bounded-e4923a`, PRs `#742`/`#747`) after a shadow parity eval against the `kk_mac_local` lane's own classes (`KK_MAC_TASK_CLASSES` precedent).

- **Contract:** prompt in → one `hermes -z` oneshot with `-t ""` (zero toolsets — pure prompt→response, no MCP, no shell, no mutation surface) → deterministic verify via the **shared `kk_mac_executor.verify()`** (same verifier the kk_mac lane uses, so parity is judged identically) → `hermes_bounded_result.json` + `verdict.json` in the task dir.
- **Prompt resolution** (`runner-agent.start_hermes_lane`): `action.prompt` → card `spec` → `title`+`note`; capped at `HERMES_MAX_PROMPT_CHARS=6000`.
- **Artifact contract:** `action.artifact` must sit under `evals/hermes-lane/out/`, `evals/kk-mac-lane/out/`, `reports/`, or `docs/reports/` (mirrors `kk_mac_executor.ARTIFACT_ROOTS` + a hermes prefix); default `evals/hermes-lane/out/<card-id>.json`.
- **Deliverable surface:** `finish_hermes_lane` posts the bounded response (≤3000 chars) to card comms — the non-git lane has no worktree merge to carry it.
- **Mode:** `bounded-live` in `verdict.json` (there is no upsert/mutation to shadow — the artifact IS the output).
- **No auto-route:** unlike `kk_mac_local` (`kk_mac_route` keyword classifier), hermes bounded classes require an explicit `action.executor: hermes` + `action.task_class` pin on the card.

### Admission gate for future classes (opencode stage-machine pattern, adapted)

The opencode lane's persistent `lane_gate.py` S0–S5 stage.json machine has no hermes equivalent because bounded classes are terminal — there is no S3→S5 progression surface (no writes, no branch work). The same evidence pattern was applied as eval stages instead:

1. **S0-equivalent — frozen corpus replay:** `scripts/bench/hermes-bounded-eval.py` replays `evals/hermes-lane/corpus-*.jsonl` (historical kk_mac/devin cards) in shadow mode; a class admits only on parity with prior-lane outcomes.
2. **S1-equivalent — live canary:** one `executor=hermes` + `task_class=<class>` card on idc02.
3. **Operator attestation escape:** Tony-approved promotion flips admission (PR `#747` promoted `bounded-shadow`→`bounded-live` after the eval + canary).

Eval evidence (`evals/hermes-lane/out/eval-2027-01-01-shadow.md`): 25-card corpus (24 summary + 1 structured_extract replayed from historical `kk_mac_local`/`devin` cards), model `gemini-3.5-flash-lite`, zero toolsets — **24/25 first-pass, effective 25/25** after one transient `hermes` CLI `exit=2` retry; ~9s/item avg; structured_extract produced schema-valid JSON under the shared verifier.

### `verify_only` — evaluated, rejected (2027-01-02)

`verify_only` stays unadmitted for hermes: fleet semantics for the class mean "run the card's verify command and report" — that needs a tool surface the bounded lane deliberately lacks (`-t ""`). A zero-toolset hermes call can only judge evidence inlined in the prompt, which collapses into `summary`/`structured_extract` territory. `verify_only` remains a `claude`-lane class (full dispatch lifecycle). Revisit only if a bounded verify contract (evidence-in/verdict-out with its own verifier) is spec'd and eval'd.

## Card Contract & Producer

`scripts/lessons-audit.py` (`chaba-lessons-audit` timer on `idc03`, daily `07:40`) auto-queues `lesson-polish-run` with:

```json
{
  "type": "dispatch",
  "repo": "chaba",
  "executor": "hermes",
  "task_class": "lesson_polish",
  "target_host": "idc02"
}
```

Optional shadow-canary fields validated at `board-api.py` (`ACTION_KEYS`):
- `hermes_seed_file`: safe repo-relative path under `evals/hermes-lesson-polish/` (`<= 200` chars).
- `hermes_max_lessons`: integer `1..20`.
- Default runner `--max-lessons`: **`30`** (raised from `10` in PR `#702`; fits comfortably under `start_hermes_lane`'s `900s` timeout).

## Verified Production Evidence

- **Pilot v1 → v2 (`2026-12-29`):** tool split raised accuracy from `17/18` to **`18/18` (100%)**, p50 latency **`8.01s`** (3.7× faster than v1, -84% output tokens). Report: `docs/reports/2026-12-29-hermes-lesson-polish-pilot-v2.md`.
- **Shadow canaries (`2026-12-31`):** `OPS-3822` (`hermes-canary-20261231`) and `OPS-3829` (`hermes-canary-20261231-v2`) both passed `1/1` (`exit_code=0`, `upserted=0`, `done`).
- **First live production run (`2027-01-01 07:45`, `OPS-3910`):**
  - `mode: live-upsert`, **`10/10` passed, `0` failed, `10` live upserted**, `exit_code=0`.
  - Median latency **`9.2s`/lesson** (after `85.8s` cold first lesson); all 10 `R1:overdue` cleared to `CLEAN` via `lesson_get, lesson_touch_meta` (`next_review -> 2027-01-22`).
  - Live wiki spot-check (`lesson-049482bc8bc7`): `level="working"`, `next_review="2027-01-22"`, `updated="2027-01-01"`, `=== ไทย ===` count `1`, `flags=[]`.
  - Zero `merge-sweep` worktree warnings; closed `done` at `08:32`.
- **Bounded-class admission (`2027-01-01/02`):**
  - Shadow parity eval: 25-card corpus replayed on idc02 → 24/25 first-pass, effective 25/25 after one transient CLI retry (`evals/hermes-lane/out/eval-2027-01-01-shadow.md`).
  - Live bounded canary `OPS-3996` (`hermes-bounded-canary-20270101`, `task_class=summary`, `target_host=idc02`): claimed 20:55, finished ok 20:56 — `hermes pass (bounded-live): 1/1 passed, 0 upserted, model=gemini-3.5-flash-lite`.
  - PR `#742` admitted the classes (`bounded-shadow` default); PR `#747` promoted to `bounded-live` on Tony's approval (`OPS-3959`).
  - Host scope: **idc02 only** — `con01`/`tony-omen` have runner-agent but no `hermes` binary installed yet; expansion is a tracked follow-up (install hermes + `hermes-lane.conf` drop-in + first bounded canary per host).

## Operational Lessons Learned

1. **Persist `taskdir/exit_code` for `systemd-run --collect`:** `start_hermes_lane()` wraps execution with `rc=$$?; echo $$rc > .../exit_code; exit $$rc` (`rt_launch` canonical `$$` escaping) and the runner also writes `out_dir/exit_code` directly (PR `#615`).
2. **Forward `HERMES_LIVE_UPSERT` via `rt_launch(..., env=...)`:** transient `devin-task-*` units do not inherit `runner-agent.service` drop-in env (PR `#620`).
3. **Use `/lesson` wikitext re-file contract:** `_live_upsert()` posts `from: "chaba"`, `format: "wikitext"`, `no_th: true` (preserving `source`, omitting `"op": "upsert"`) to prevent duplicate Thai appends and preserve MediaWiki wikitext verbatim; `_fetch_flagged_lessons()` sends `"source": "wiki"` (PR `#620`).
4. **Skip non-git executors in `merge-sweep`:** prevents false `"no session/worktree found"` / `"stale_running"` comments (PR `#617`).

## Ansible Deploy & Rollback

Declared in `ansible/inventory/host_vars/idc02/vars.yml` under `runner_lane_dropins.hermes-lane.conf`:

```ini
Environment=HERMES_LANES=1
Environment=HERMES_LIVE_UPSERT=1
```

Scoped apply / 1-line rollback (always run from `~/CascadeProjects/chaba`):

```bash
# Flip HERMES_LIVE_UPSERT=0 in ansible/inventory/host_vars/idc02/vars.yml, then:
scripts/ansible-run.sh playbooks/runner-lane.yml --limit idc02 -e runner_lane_only=hermes-lane.conf
```

> **Note:** Use `-e runner_lane_only=hermes-lane.conf` until `agy` is installed on `idc02` (or removed from `idc02/vars.yml`) — PR `#616` added `agy-lane.conf` (`AGY_LANES=1`), which blocks unscoped `runner-lane.yml --limit idc02` on the `agy` binary preflight.

## PR Trail

- **PR `#531`:** Fleet bot/pilot catalog & Kanban readiness assessment.
- **PR `#604`** (`02c351c05498`): v1/v2 pilots, `executor=hermes` wiring, `board-api` validation, shadow canary plumbing, `idc02` lane.
- **PR `#615`** (`ee728ff21fe9`): `taskdir/exit_code` persistence fix.
- **PR `#617`** (`66c1025955d8`): `merge-sweep` non-git executor skip (`hermes`, `nlm_batch`).
- **PR `#620`** (`85ed3f9cd834`): Live `OPS-1477` cutover, `rt_launch` env forwarding, `/lesson` `format=wikitext` + `no_th=true`, `runner_lane_only` selector.
- **PR `#702`** (`8294478b4dd6`): Default `--max-lessons` bumped `10` → `30`.
- **PR `#735`** (`ddd531b6341`): Catalog + ops KB doc promotion.
- **PR `#742`** (`9ba90157dce`): Bounded `summary`/`structured_extract` classes — `run_bounded()`, `HERMES_TASK_CLASSES` widening, `scripts/bench/hermes-bounded-eval.py` + `evals/hermes-lane/` corpus, tests.
- **PR `#747`** (`d11358ff88b`): Bounded classes promoted `bounded-shadow` → `bounded-live`; `finish_hermes_lane` posts the bounded response to card comms.

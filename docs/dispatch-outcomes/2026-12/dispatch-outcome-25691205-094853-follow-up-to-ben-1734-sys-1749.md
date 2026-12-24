# Dispatch outcome — bench-hardening-model-speed (BEN-1780)

Follow-up to BEN-1734 + SYS-1749. Three changes, one PR — **PR #316 merged**
(squash `c81a0c7` onto master).

## What changed

1. **Server-side memory in `scripts/bench/model-speed.py`** — new
   `ServerMemSampler` reads the model server's systemd unit cgroup
   (`memory.current` / `memory.peak` / `memory.swap.current`, ~1 Hz via
   `sh -s`, locally or `ssh <host> sh -s`), resolved from
   `systemctl [--user] show <unit> -p ControlGroup` (user manager first,
   system fallback, `/proc/self/cgroup` prefix fallback). Per-target yaml
   keys `mem_unit` (default `ollama.service` for provider=ollama only),
   `mem_cgroup`, `mem_ssh`; probe host resolves `mem_ssh > rss_ssh > ssh >
   host_tag` for non-loopback base_urls, else localhost; global
   `--mem-cgroup` override. JSON gains `runs[].server_mem_mb` (per-leg
   peak current), top-level `server_mem` {probe_host, unit, cgroup,
   peak/last/peak_file/swap_mb, samples}, `summary.server_mem_peak_mb`.
   Every failure degrades to null — never fails the bench.

2. **Load-gate + contention stamp** — `summary.contention` records
   server-host loadavg(1/5/15) + MemAvailable + swap-used at run start
   (probed once per target in pre-flight, cached per host).
   `--max-load N` refuses the whole run before any bench work (exit 3,
   per-target server-host load1); `--allow-contended` downgrades to a
   warning and stamps every run `"contention_exceeded": true`.

3. **`ansible/playbooks/ollama-tune.yml` apply-mode verify** — new
   `ollama_run_verify` fact (`mode==verify OR (mode==apply AND NOT
   check_mode)`); all 7 verify tasks (podman exec printenv /
   systemctl show asserts + /api/version + /api/ps) now run at the tail
   of a real apply. Skipped under `--check` so previews stay clean.
   Header + `docs/kb/ollama-tune.md` updated.

Trail: `docs/ssot/jobs/bench/2026-12-05-bench-hardening-model-speed.yml`.

## Verified

- **idc03 live run** (`--provider ollama --base-url
  http://100.102.134.91:11434 --model llama3.2:3b --host-tag idc03
  --runs 1 --timeout 5`): JSON at
  `reports/model-bench/bench-hardening-idc03-llama3.2_3b-20261205-095923.json`
  contains `server_mem` (real quadlet cgroup
  `.../user@1000.service/app.slice/ollama.service`, 15 samples,
  peak_current 2069MB / peak_file 4731MB / swap 617MB),
  `summary.contention` (load1 15.78, load5 12.55, load15 12.88,
  mem_available 4214MB, swap_used 11101MB), `summary.server_mem_peak_mb`,
  per-leg `server_mem_mb`. All 3 legs timed out honestly — idc03 was at
  load ~13-16 with both slots saturated; that IS the contention case the
  feature exists for. Snippet posted to card comms.
- **Load-gate**: `--max-load 4` vs idc03 (load1 ~10.8) → `REFUSING
  idc03: server-host 1-min loadavg 10.78 > --max-load 4.0`, exit 3,
  zero bench work.
- **Sampler unit tests**: local probe, idc03 ssh probe, cgroup resolve +
  sampling, explicit `--mem-cgroup`-style override, bogus host → nulls
  no failure.
- **Fake-server end-to-end**: canned /api/generate → full JSON shape
  incl. real tony-dell system-unit cgroup sampling.
- **Playbook**: `--check --diff` clean (identical to baseline; only
  pre-existing localhost snapshot-JSON preview "changed"). Real apply
  runs: idc02 (quadlet), tony-dell (system), tony-omen (user) — all env
  asserts + API checks green inside apply mode; `changed=1` each =
  backup dir only, zero config drift, no restarts. **idc03 deliberately
  not applied** — its kv-quant env vs flag-off desired is intentional
  SYS-1749 state; reverting needs its own decision.
- **SSOT validate**: new jobs yml valid (1 unrelated pre-existing
  failure in jobs/ops/2026-12-05-converge-coverage-expansion.yml).

## Caveats

- A full timed bench vs idc03 could not complete in-session: load
  ~12-15 saturates both NUM_PARALLEL slots; urllib timeout is per-read
  so `--timeout` bounds recv silence, not leg wall-time (short_qa leg
  ran >25 min, mostly queue). The `--timeout 5` run produced the
  DONE-WHEN JSON; a quiet-window re-run will produce real decode
  numbers with the same fields.
- `summary` is now always present (contention + server_mem_peak_mb even
  when all legs fail) — meta.model-bench.yml consumers read keys
  loosely, verified no strict schema.

## How to verify

```
python3 scripts/bench/model-speed.py --provider ollama \
  --base-url http://100.102.134.91:11434 --model llama3.2:3b \
  --host-tag idc03 --runs 1 --timeout 5 --max-load 4   # -> exit 3 REFUSING
# drop --max-load (or add --allow-contended) for the JSON run;
# inspect reports/model-bench/*.json for server_mem + summary.contention
scripts/ansible-run.sh playbooks/ollama-tune.yml --check --diff
scripts/ansible-run.sh playbooks/ollama-tune.yml --limit idc02 \
  -e ollama_tune_mode=apply -e ollama_tune_approved=true \
  -e card_id=bench-hardening-model-speed   # verify asserts run at tail
```

lessons:
- urllib timeout is per-read, not total — a trickling ollama stream never times out; contended legs can run for tens of minutes (queue-wait included). For observability smoke-runs use a tiny --timeout; it bounds recv silence only.
- `systemctl --user show` over non-interactive ssh needs XDG_RUNTIME_DIR=/run/user/$(id -u); try --user first then system manager for unit cgroup resolution (quadlets=user, dell=system).
- Rootless quadlet ollama.service cgroup covers the whole container subtree — one memory.current path captures api server + all runners.
- ansible apply+verify gating: verify asserts must check `not ansible_check_mode` or --check previews fail on env that hasn't landed yet.
- idc03 kv-quant env in its .container file is intentional SYS-1749 state — a flag-off apply would strip it; exclude idc03 from no-change apply runs.

# dispatch-outcome — tei-cuda-leg-vram-budget (2026-12-08)

## What changed / was found

**ITEM 1 — TEI-CUDA leg (done, measured, NOT recommended for pool
admission).** `tei-embed-bge-m3-cuda.service` (quadlet,
`turing-1.10.1`, tailnet :11440, CDI `AddDevice=nvidia.com/gpu=all`)
verified serving on tony-omen after adding `--dtype float16
--max-batch-tokens 4096` — default fp32 OOMs on the 4 GiB GTX 1650; fp16
is ~1.29 GiB resident. Parity vs ollama bge-m3: **min cosine 0.999545
(PASS ≥0.999, n=420 incl. 120 Thai)**. Perf in the real contended
window: single p50 1140 ms ≈ ollama 1198 ms, but batch throughput 0.48–
0.67 docs/s vs ollama 1.19–1.34 docs/s — ~2× worse, and it adds +1.3 GiB
VRAM pressure on a card that already thrashes. Verdict: **no pool
admission**. Unit stopped post-eval, `expected_state: inactive` in
ssot.audit.hosts.yml.

**ITEM 2 — VRAM budget (repo + ansible, NOT applied live).** Verified
ollama 0.40.3 has no per-model keep_alive (Modelfile `PARAMETER
keep_alive` rejected; env `OLLAMA_KEEP_ALIVE=-1` pins *every* model
forever — qwen3:14b observed with expires_at year 2319). Design landed:
omen env → `15m` in `ollama-tune.yml`; bge-m3 stays pinned via
request-level `keep_alive:-1` in `ollama-warm-bge.sh` + new
`ollama-warm-bge.timer` (10 min); `10-keepalive.conf` retired via
absent-task; `ssot.gpu.yml` gained a `vram_budget` block (supersedes the
stale 2026-07 policy); `ssot.ollama-models.yml` got per-model residency
hints; omen's hand-edited `containers.conf` + the user CDI spec
generation are codified in `tony-omen-user-services.yml`. Apply is
gated (`ollama_tune_approved` / `tony_omen_user_services_apply`) and
left for a maintenance window — restarting ollama briefly drops the
embed pin.

**ITEM 3 — moondream (done, verdict: NO flip).** Omen GPU cold describe
**309 s** — the full card forced ~75 % CPU offload, worse than the ~20 s
idc03-CPU blocker it was meant to beat. idc03 leg timed out >380 s
(saturated). Correct order: apply ITEM 2 → re-measure moondream with
VRAM actually free → then decide. `scripts/ada/vision-moondream-bench.py`
is the reusable tool.

## Deliverables / verify

- Report: `docs/reports/tei-eval-cuda-2026-12-08.md` (verdicts, tables,
  plumbing notes, follow-ups).
- Raw data: `tony-omen:/tmp/tei-eval.json` (corpus + all 3 vector sets +
  perf blocks), `/tmp/moondream-omen.json` local + omen.
- Commits on `dispatch/25691208-200929-context-sys-2038-deployed-tei-`:
  `757d396` (compaction sweep of SYS-2038 restores + ITEM-2 edits),
  `73e875a` (this leg's fixes, report, bench script).
- Card comms posted (final summary line ok:true).
- Verify: `curl http://100.75.102.88:11440/health` (when unit started);
  playbook `ansible-playbook playbooks/tony-omen-user-services.yml
  --limit tony-omen` (read-only report) — syntax-checked.

lessons:
- Quadlet GPU injection: `AddDevice=nvidia.com/gpu=all` (CDI name) is the correct key — `Device=` is invalid and ambient `containers.conf device=` is NOT applied to quadlet runs.
- `/etc/cdi/nvidia.yaml` can be stale (mounts nvidia-persistenced socket while the daemon is masked) and kills every GPU container start at crun "cannot stat" — regenerate a user spec with `nvidia-ctk cdi generate --output ~/.config/cdi/nvidia.yaml` + `cdi_spec_dirs` in the user containers.conf.
- `OLLAMA_KEEP_ALIVE=-1` pins EVERY model forever (qwen3:14b seen with expires_at year 2319) — per-model residency is request-level only; Modelfile `PARAMETER keep_alive` is rejected on 0.40.3.
- Orphaned llama-server processes can hold >1 GiB VRAM while absent from `/api/ps` — trust `nvidia-smi --query-compute-apps`, not ollama's model table, before free-VRAM math.
- pkill -f inside an ssh remote command kills the remote shell itself when the pattern appears in its own cmdline — use `pgrep -f 'pattern[.]char'` style or kill by pid.

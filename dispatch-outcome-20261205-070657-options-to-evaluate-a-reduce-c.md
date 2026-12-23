# Dispatch outcome — tony-dell-memory-pressure-swap-exhaustion (options a–e eval)

Date: 2026-12-05 · Branch: `dispatch/20261205-070657-options-to-evaluate-a-reduce-c` · Commit: `ea103cb3d14` (2 files, NOT pushed — dispatch rules)

## What changed

- **`docs/reports/tony-dell-memory-pressure-options-eval-2026-12-05.md`** (new) — full evidence-backed evaluation of all five options, verified live.
- **`docs/ssot/jobs/infrastructure/2026-12-05-tony-dell-memory-options-eval.yml`** (new) — job record with verified state, per-option verdicts, lessons.

## What was found (verified, not memory)

Ran `ansible-playbook playbooks/memory-pressure-dig.yml --limit tony-dell` from the tony-dell controller (mn01 has no ansible) at 2026-12-05 00:08Z, plus read-only ssh probes:

- Swap is **~100% chronically** (zram0 8G zstd prio100 + nvme 8G prio−1, both full; trend 13.8–16.4G/16.4G all day). Because free swap is always <10%, earlyoom's swap arm is permanently true — **mem<10% is already the sole gate**; the card's "swap>10% fires nonstop" framing is imprecise.
- earlyoom 1.9.0: ~8 SIGTERMs/day over 7d, **all chrome** — working as designed (chrome renderers carry oom_score_adj=300 = the release valve). Kernel OOM: 19 kills/7d incl. **7 devin-desktop** — kernel OOM ignores earlyoom's `--avoid`, and devin-desktop self-sets `oom_score_adj=200` (unprivileged can only raise adj, so it cannot be externally lowered).
- **The real lever is ollama**: llama-server (qwen2.5:7b) commits **~9 GB** (RSS ~2G + VmSwap ~7G) at fleet-default env (`KEEP_ALIVE=30m NUM_PARALLEL=2 MAX_LOADED_MODELS=2`), ~75% swap-resident and already slow (15–21s/req, queue timeouts to 1h40m; ~1490 api/chat/day — a busy lane). AMD iGPU offload is UMA — no RAM relief.
- zram config is right-sized; bigger zram would cost *more* unreclaimable RAM. Chrome footprint fluctuates 1.7–5.2GB — hygiene-tier only.

## Verdicts

- **(a) chrome**: partial — tab discipline/Memory Saver hygiene; it IS the designed valve.
- **(b) earlyoom**: **no change** — thresholds already effectively mem-only; `-s 100` cosmetic; `--sort-by-rss` exists in 1.9.0 but picks worse victims (llama-server or chrome-main = whole-browser kill); `--prefer llama-server` tempting but reload-thrash on a busy lane.
- **(c) zram**: **no change** — demand ~2× RAM is the problem, not swap config.
- **(d) ollama**: **recommended** — per-host `KEEP_ALIVE 30m→5m` + `MAX_LOADED_MODELS 2→1` via existing `ollama-tune.yml` gated apply; frees ~9G during idle. Trade-off (cold reloads on busy lane) is Tony's call.
- **(e) accept+document**: partial — correct steady-state *after* (d); wrong today.

## Actions taken

- Card comms posted with full verdict summary.
- **Board request raised**: which (d) variant — A) keep_alive 5m + max_models 1 (recommended) / B) 2m aggressive / C) num_ctx+parallel shrink / D) defer. No answer yet in answers.jsonl at closeout.
- No host mutations — evaluation only, per dispatch rules.

## How to verify

- Report: `docs/reports/tony-dell-memory-pressure-options-eval-2026-12-05.md`
- Re-run dig: `ssh tony-dell 'cd ~/CascadeProjects/chaba/ansible && ansible-playbook playbooks/memory-pressure-dig.yml --limit tony-dell'`
- Post-apply check (once Tony picks): `top_swap` should show llama-server VmSwap → 0 after unload; `journalctl -u earlyoom`/`journalctl -k` kill counts should fall over following days; mem-trend jsonl on tony-dell tracks hourly.

lessons:
- earlyoom kills when BOTH mem<=-m% AND swap-free<=-s%; chronically-full swap makes the swap arm permanently true — mem% is the only real gate.
- earlyoom 1.9.0 `--sort-by-rss` exists but on this host picks llama-server or the chrome BROWSER process (whole-browser kill — worse than tab loss).
- Kernel OOM ignores earlyoom `--avoid`; devin-desktop self-sets oom_score_adj=200 and can't be lowered externally — 7 kernel kills/7d is the real user-facing pain.
- A mostly-swapped resident model is the worst state: ~9G committed for inference already too slow to serve — keep_alive warmth bought nothing.
- AMD iGPU "GPU offload" is UMA — does not reduce system RAM pressure.
- mn01 has no ansible-playbook; fleet ansible runs go through the tony-dell controller (`cd ~/CascadeProjects/chaba/ansible && ansible-playbook ... --limit <host>`).

# tony-dell memory pressure — options evaluation (card tony-dell-memory-pressure-swap-exhaustion)

Date: 2026-12-05 · Evaluated by: devin dispatch · Verification: `ansible-playbook playbooks/memory-pressure-dig.yml --limit tony-dell` (run from tony-dell controller, ansible-core 2.20.1, 2026-12-05 00:08 UTC) + targeted read-only ssh probes.

## Verified live state (dig + probes)

| Signal | Value |
|---|---|
| RAM | 15354 MB total, ~2460–3100 MB MemAvailable (oscillates; trend 3.8–5.8 GB typical, dips <1.5 GB during events) |
| Swap | 16383/16381 MB used — **~100% permanently**. zram0 8G (zstd, 4 streams, prio 100) + /dev/nvme0n1p2 8G (prio −1), both full |
| zram efficiency | DATA 6.8G → TOTAL 4.3G RAM (ratio ~1.58:1) |
| PSI memory | some avg300 1.62 / full avg300 1.56 (avg10 ~6.4 — currently under pressure) |
| earlyoom | v1.9.0 active, `EARLYOOM_ARGS="-r 3600 --avoid '(^|/)(devin-desktop\|devin)$'"` → defaults −m 10 / −s 10 (SIGTERM), half for SIGKILL |
| earlyoom kills, 7d | **54 SIGTERMs — 53 chrome, 1 antigravity-ide** (~8/day, clustered at pressure dips) |
| kernel OOM kills, 7d | **19 — 11 chrome, 7 devin-desktop, 1 antigravity-ide** |
| oom_score_adj (live) | chrome 300, devin-desktop **200 (self-set by the app)**, llama-server 0 |
| oom_score (live) | chrome renderer 868, **llama-server 858**, devin-desktop ~800 |
| ollama | qwen2.5:7b-instruct via llamacpp; runner pid 1410834: **RSS ~1.7–2.3 GB + VmSwap ~7.0 GB ≈ 9 GB committed, mostly swap-resident**; args `-c 8192 -np 2`; env `KEEP_ALIVE=30m NUM_PARALLEL=2 MAX_LOADED_MODELS=2` (fleet defaults from ollama-tune 2026-12-04) |
| ollama lane load | ~1490 `api/chat` in 24h (~624 in last 6h), 15–21 s/request; recent 500s at 10m/2m/**1h40m** queue timeouts (np=2 slots saturated) |
| GPU | /dev/dri renderD128/129 (AMD iGPU, UMA) — ollama "51% GPU" offest does **not** relieve system RAM |
| chrome | fluctuates 27 procs/1.7 GB RSS (now) ↔ 74 procs/5.2 GB (card dig); no memory flags; managed policy only `line-extension.json` |
| swappiness | 10 |

## Root-cause chain

15.3 GB RAM hosts chrome (1.7–5.2 GB) + devin-desktop + an ollama 7B runner that commits ~9 GB but is ~75% swapped out + desktop/session overhead → MemAvailable oscillates around the earlyoom 10% line. Because swap is chronically ~100% used, earlyoom's swap arm (free swap ≤10%) is **permanently true** — the mem arm alone gates. When MemAvailable dips <10%, earlyoom SIGTERMs the highest-oom_score process: chrome renderers (adj 300). Two pathologies follow:

1. earlyoom often picks **tiny, fully-swapped renderers** (VmRSS 6–10 MiB observed) — freeing ~nothing, so it fires repeatedly ("low memory!" spam) while making no progress; kernel global_oom then does the real kill (19 kills/7d).
2. Kernel OOM does **not** honor earlyoom's `--avoid` — devin-desktop self-marks `oom_score_adj=200` (unprivileged processes can only *raise* adj, so nothing can lower it) and ate **7 kernel kills in 7 days**. That is the actual user-facing pain.

## Option evaluation

### (a) Reduce chrome footprint — PARTIAL, hygiene-tier

- Chrome is simultaneously the dominant RSS consumer *and* the designed release valve (adj 300 → earlyoom's favourite victim). Shrinking it raises MemAvailable headroom but also shrinks the valve; past a point kernel OOM shifts kills to devin-desktop/llama-server.
- Concrete levers are behavioural/config-light: tab/session discipline, verify Chrome Memory Saver is on (default since M110), extension audit (only `line-extension.json` is policy-managed; no memory flags in use). `--disable-features` candidates are marginal.
- **Verdict:** worth doing as hygiene, will not fix the structural deficit. No infra change recommended from this dispatch.

### (b) earlyoom tuning — NO CHANGE RECOMMENDED (documented)

Card hypothesis checked against earlyoom 1.9.0 semantics (man page verified on-host):

- Kills when **both** MemAvailable ≤ −m% **and** free swap ≤ −s%. Swap sits ~100% used → free swap ~0% → swap arm permanently true; **mem <10% is already the sole effective gate**. `-s 100` ("ignore swap") is explicitly supported but changes nothing here — cosmetic.
- Lowering `-m` → kernel OOM arrives first → kills devin-desktop/llama-server (kernel ignores `--avoid`) → **strictly worse**.
- Raising `-m` → earlier, more frequent chrome churn; may preempt some kernel OOMs but increases tab-death noise. Marginal, unmeasurable without a trial.
- `--sort-by-rss` **exists in 1.9.0** ("find process with the largest rss (default oom_score)") — the card's "biggest RSS" idea is implementable. But the biggest-RSS victims here are llama-server (~858→top by RSS) or the chrome **browser** process — killing chrome-main kills the whole browser (worse than losing tabs), and killing llama-server under sustained pressure causes reload-thrash (see d). **Not recommended as-is.**
- `--prefer 'llama-server'` (adds 300 to oom_score → makes the ~9 GB swap-resident model earlyoom's #1 victim) is tempting — one kill frees ~2 GB RSS + ~7 GB swap vs ~10 MB for a renderer. But the lane is busy (~1.5k chats/day): kills hit in-flight requests, ollama reloads on next call, re-faults GBs → pressure returns → kill loop. Only coherent combined with a short keep_alive, and even then the lane cold-start cost is real.
- **Verdict:** current config is already near-optimal for the declared policy (chrome = valve, devin = avoided). The "fires nonstop" framing is inaccurate — ~8 SIGTERMs/day at pressure dips. Keep `-r 3600 --avoid …`; revisit `--prefer llama-server` only if (d) lands and pressure persists.

### (c) zram sizing/algorithm — NO CHANGE RECOMMENDED

- 8G zstd/4-streams/prio-100 ahead of 8G disk swap is the fleet standard (zram-swap-deploy.yml) and correctly prioritised.
- Bigger zram is **counterproductive on this box**: zram's compressed pool is unreclaimable kernel memory — a 12–16G device would pin *more* RAM to hold the same pages (current 6.8G data already costs 4.3G RAM). Disk swap being second priority is correct.
- lz4 vs zstd: lz4 decompresses faster but compresses worse (~1.3:1 vs observed 1.58:1) → more RAM per swapped page. zstd is the right choice for a RAM-bound host; swap-in latency is already dominated by the fact that *everything* is swapped.
- swappiness=10 is fine; raising it increases thrash without adding RAM.
- **Verdict:** swap config is not the problem — total demand (~25+ GB committed) exceeds 15.3 GB RAM by ~2×. No change.

### (d) ollama keep_alive / unload policy — **RECOMMENDED, biggest single lever**

- The llama-server runner commits **~9 GB** (2 GB RSS + 7 GB swap) for a 7B model on a 15 GB box — and it's mostly swap-resident, so it's *already* slow (15–21 s/request; recent queue timeouts to 1h40m). Keeping it "warm" 30 min buys little while anchoring ~9 GB of commit.
- Env is fleet-default (`KEEP_ALIVE=30m NUM_PARALLEL=2 MAX_LOADED_MODELS=2`), not sized for tony-dell. `ollama-tune.yml` already supports per-host desired env — a tony-dell-only override is a one-line vars change + gated apply (service restart).
- Ranked sub-options:
  1. **`OLLAMA_KEEP_ALIVE` 30m → 5m (or 2m) on tony-dell only** — after an idle gap the ~9 GB fully releases → MemAvailable recovers → earlyoom/kernel-OOM events mostly stop during idle. Cost: cold reload (~30–90 s + re-fault) after gaps; with ~1.5k chats/day gaps are frequent, so expect visible cold starts.
  2. **`OLLAMA_MAX_LOADED_MODELS` 2 → 1** — cheap insurance against a second model co-resident.
  3. **`OLLAMA_NUM_PARALLEL` 2 → 1 and/or num_ctx 8192 → 4096** — shrinks KV cache (~1–2 GB); requests already effectively serialize under load.
  4. Structural (Tony decision, not this dispatch): smaller model (3B fits comfortably) or migrate the chat lane to omen/idc02 ollama — the fleet already runs 4 ollama hosts.
- **Verdict:** apply (1)+(2) via `ollama-tune.yml` per-host override — expected to eliminate most pressure events. Trade-off (cold-start latency on a busy lane) is Tony's call → board request raised.

### (e) Accept + document — PARTIALLY CORRECT

- "Chrome tabs dying is the release valve" is the *right* mental model and should be the documented steady state **after** (d) lands.
- But today kernel OOM also kills **devin-desktop 7×/week** — that is not a valve, it's losing the active IDE. Pure accept is wrong for the current state.
- **Verdict:** adopt as the documented fallback for residual chrome churn once (d) is applied; not sufficient alone.

## Recommendation

1. **Apply (d):** per-host ollama override on tony-dell — `KEEP_ALIVE=5m`, `MAX_LOADED_MODELS=1` (optionally `NUM_PARALLEL=1`) via `ansible/playbooks/ollama-tune.yml` gated apply. Biggest expected relief (~9 GB committed released during idle).
2. **Keep (b) and (c) as-is** — both are already correct; changes would trade chrome-tab deaths for devin-desktop kernel-OOM deaths.
3. **(a) hygiene:** Tony-side tab discipline + verify Memory Saver; no dispatch action.
4. **(e) document:** after (d), residual pressure = chrome workload → tab churn is the designed valve. devin-desktop kernel-OOM kills should drop with the added headroom; if they persist, the remaining lever is protecting the desktop lane (app self-sets adj=200 — cannot be lowered externally) or reducing chrome/devin footprint further.

## Decision needed (board request raised)

Which (d) variant to apply: keep_alive 5m+max_models 1 (recommended) / 2m aggressive / num_ctx+parallel reduction instead / defer to Tony.

## How to verify

- `ssh tony-dell 'cd ~/CascadeProjects/chaba/ansible && ansible-playbook playbooks/memory-pressure-dig.yml --limit tony-dell'` — watch `memory:` swap_used and `top_swap` (llama-server should drop off after unload), `ollama_ps` UNTIL shrinking to minutes.
- `ssh tony-dell 'journalctl -u earlyoom --since "24 hours ago" | grep -c SIGTERM'` and `journalctl -k --since "7 days ago" | grep -c "Out of memory"` — expect sharp decline post-apply.
- mem-trend continues hourly on tony-dell (`~/.local/state/mem-trend/mem-trend.jsonl`).

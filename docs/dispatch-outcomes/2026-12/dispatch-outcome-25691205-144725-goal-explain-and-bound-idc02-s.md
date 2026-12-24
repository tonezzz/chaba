# Dispatch outcome — idc02 memory/swap pressure investigation

Card: `idc02-memory-swap-pressure-investigation` — READ-ONLY investigation, completed. No restarts, no sysctl, no ansible mutation, no card YAML edits (comms via board-api only).

## What was found (verified live on idc02 at ~14:50 +07)

State confirmed and still true: load 12.85/12.57/12.19 on 4 vCPU, Mem 10.7G/16G used, zram swap 8,124M/8,191M (99.2%), swap free drained monotonically 2,316M→61M through the day.

**Verdict: aggregate oversubscription, not a single leak.** Resident set (cgroup memory.current / swap.current):

| unit | mem | swap | note |
|---|---|---|---|
| openchamber.service | 1.37G | 2.40G | ocb panes hosting 3 long ansible-playbook jobs (bench-edu-manage ~3.5h, security-plan.yml, archive-pack.yml) |
| mddb-embed.service | 1.77G | 1.23G | podman mddb, restarted 08:15, 60% CPU embed churn |
| open-jev.service | 3.16G | 1.08G | gemma-3-4b torch CPU, stable since Nov-27 |
| ollama.service | 1.20G | 0.93G | llama-server bge-m3 at 228% CPU since 10:17 |
| jevos.service | 1.95G | 0 | at its 2G memcg ceiling |

**earlyoom verdict:** healthy, fired correctly once — 12:19 SIGTERM to a 3.2G ansible-playbook when mem 9.5% AND swap 8.7% both <10% (AND-gate confirmed: swap-only exhaustion at 0.76% free does not trigger). Kernel memcg OOM-killed `jev` once at 10:39 inside jevos.service's 2G limit — that cap bypasses earlyoom; jevos restarted and is at 1.95G again.

**Timeline:** 07:04 embed-lane-banks failed (bank fetches connection-refused); 07:22 openchamber restarted after 5.5G peak; 08:15 mddb-embed restarted; 10:17 ollama restarted (prior had 4d8h CPU); 10:39 jevos memcg OOM; benches spawned 11:20–12:55 inside openchamber cgroup.

**Dispatch pressure:** ruled out — 69 devin-task journal lines today, 0 units running at dig time.

**Side findings:** user `netdata.service` crash-loops every ~10s (27k restarts, 203/EXEC — system netdata already runs fine); user `node-exporter.service` fails every ~10s (status=125); `playlived.service` stop/start flapping; `mddb-lab` (masked) spams checkpoint WARNs every ~10s; `weaviate-embedding` fully swapped out (445M swap / 9M RSS).

## Deliverables

- Full report: `docs/ssot/jobs/infrastructure/2026-12-05-idc02-memory-pressure.yml` (resident-set table, earlyoom verdict, ranked root causes, recommendations)
- Card comms posted via board-api with the summary above.

## Recommendation (fix NOT implemented — separate gated card)

1. Gate/cap OpenChamber-hosted batch ansible (bench/security/archive) — no MemoryMax on openchamber.service, agent panes can eat the box; move heavy benches off the 4vCPU idc02.
2. jevos.service MemoryMax=2G is flapping the /v1/systemone decision lane — raise cap or accept restarts deliberately.
3. Let embed backlog drain / throttle mddb-embed workers; verify embed-lane-banks 14:45 retry.
4. Cheap cleanups: retire broken user netdata/node-exporter units, fix playlived flapper.
5. zram 8G→12G via `playbooks/zram-swap-deploy.yml` is headroom only — do not treat as the fix.

## How to verify

`ssh idc02 'free -m; systemctl --user show openchamber.service mddb-embed.service ollama.service jevos.service -p MemoryCurrent,MemorySwapCurrent'` and `journalctl --user -u earlyoom --since today`.

lessons:
- earlyoom AND-gates on mem% AND swap% — swap-only exhaustion never triggers it; check both counters before assuming protection.
- systemd user units can crash-loop invisibly for weeks (netdata 27k restarts, 203/EXEC) — `systemctl --user list-units --state=failed` plus restart counters are worth a sweep metric.
- OpenChamber (ocb) agent panes spawn ansible/devin workloads as children of openchamber.service with no MemoryMax — attribute memory by cgroup, not just top-RSS processes.
- memcg OOM kills (jevos 2G cap) look like host OOM in `systemctl status` but are per-unit limits — check `journalctl -k` for `constraint=CONSTRAINT_MEMCG`.

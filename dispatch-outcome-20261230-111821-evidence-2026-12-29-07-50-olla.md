# Dispatch outcome — idc03-host-cpu-saturation-wedge-residual

Date: 2026-12-30 ~11:40 +07 · Host: mn01 (worktree) → live changes on idc03
Card: `idc03-host-cpu-saturation-wedge-residual`

## What was found

The residual saturation after PR #488 (ollama loopback-only) was **not**
external eval traffic — it was mddb itself re-arming embeddings:

- **mddb-ops :11026 self-enabled embedding via autodetect.** At its
  2026-12-29 22:30 boot it logged
  `vector search enabled source=autodetected provider=ollama
  model=nomic-embed-text:latest url=http://localhost:11434`. The unit is
  declared no-embedding (no `MDDB_EMBEDDING_*` env), but mddb's boot
  probe found ollama on loopback :11434 and turned vector search on
  anyway. `/v1/config` confirmed `vectorConfig.source=autodetected`,
  `configs:[]` (no stored configs to blame).
- The host-logs embed backlog then drained ~1 embed/s into idc03's local
  llama-server (**134% CPU**, nomic-embed-text runner up 12h+) and 2 embed
  worker threads inside mddb-ops itself (**74% CPU**). `ss -tnpie`
  attributed both persistent :11434 connections to the
  `mddb-ops.service` cgroup.
- CPUWeight option (b) turned out to be **already live**:
  `ssot.systemd-governance.yml` declares mddb/mddb-cms/mddb-ops/mddb-panel
  = datastore (CPUWeight=2000), ollama/embed-pool-shim = inference (400),
  chaba-board-api = interactive (1000); verified effective values on host.
  Saturation was a demand problem, not a priority problem.

## What changed

- `stacks/idc03/mddb-ops/mddb-ops.container`: added
  `Environment=MDDB_EMBEDDING_AUTODETECT=0` with incident comment.
- Live `~/.config/containers/systemd/mddb-ops.container` on idc03 updated
  identically (repo file was in sync otherwise), `daemon-reload` +
  `restart mddb-ops.service` at 11:24:04 +07. Backup of prior quadlet at
  `mddb-ops.container.bak-20261230`.
- `docs/kb/mddb-embedding-providers.md`: new section — autodetect is a
  second env-override layer (stored config AND autodetect both beat env
  absence); check `/v1/config .vectorConfig.source` after boots.

## Verified live

- New mddb-ops boot: `Vector search embedding provider not configured`;
  `/v1/config` → `vectorConfig: null`; vector indexes still load from
  stored vectors (existing embeddings remain searchable).
- Zero `/api/embed` requests to :11434 since 11:25 (was ~1/s).
- Unloaded the spinning nomic-embed-text runner
  (`POST /api/generate keep_alive=0`) — the restart had orphaned its
  in-flight requests and llama.cpp was spinning at 133% with zero
  connections (known failure mode, embed-pool-shim docs).
- **Load: 13–14 → 3.26 (1min) / 6.22 (5min) / 9.23 (15min falling)** at
  11:38 — under the <8 bar on current averages.
- **mddb-cms**: `/health` 200 x3, `NRestarts=1`, up since 2026-12-29
  22:12 — survived the entire overnight+morning saturation window and
  the post-fix window with no watchdog restart.
- Residual CPU: mddb-ops ~87% is TTL-cleanup churn on the host-logs
  backlog (separately carded), not embedding; jev ~28%, tailscaled ~13%.

## spec_coverage

    spec_coverage:
      - item: "(a) find and throttle the qwen3:8b caller on tony-dell — LLM legs via llm-admission-shim/tonydell-ollama-tunnel, not direct :11434"
        status: done
        note: "qwen3 caller killed 12-29 (PRs #485/#488, loopback-only ollama). Residual :11434 caller found this session = mddb-ops autodetect embed loop → killed via MDDB_EMBEDDING_AUTODETECT=0 + restart; zero embed traffic since 11:25."
      - item: "(b) systemd CPUWeight/IOWeight: mddb-cms+mddb leader priority over batch/ollama via ansible"
        status: done
        note: "Already declared in ssot.systemd-governance.yml + applied (verified live: mddb*=2000, ollama=400, board-api=1000, job fleet=50). No change needed — governance playbook owns 99-cpu-*.conf, not idc03-memory-guard.yml."
      - item: "(c) move ollama LLM serving off idc03 entirely"
        status: not-done
        note: "Generative models (qwen3:8b, llama3.2:3b) still local — loopback-only since PR #488; embed fallback is the declared role. Local ollama now idles at 0 requests; removal is a bigger decision left open."
      - item: "(d) shed non-essential idc03 jobs during saturation"
        status: partial
        note: "Not needed post-fix — demand dropped below capacity. Transient board-api job churn remains but yields to datastore weight 2000 vs interactive 1000."
      - item: "Done-when: idc03 load <8 sustained"
        status: done
        note: "Load 3.26/6.22/9.23 at 11:38 +07, falling; zero ollama requests; mddb-ops catch-up CPU is legitimate TTL backlog work."
      - item: "Done-when: mddb-cms survives a saturation window without watchdog restart"
        status: done
        note: "mddb-cms up since 12-29 22:12 (NRestarts=1), health 200 through load 14-24 window and post-fix window; wedge-watchdog firing every ~5min did not restart it."

## Follow-ups worth carding (not filed — board already covers)

- host-logs TTL-cleanup backlog in mddb-ops (~87% CPU sustained) — the
  existing host-logs backlog card owns this.
- Whether qwen3:8b/llama3.2:3b should remain pulled on idc03 (option c
  residual) — disk-only cost now that tailnet :11434 is closed.
- mddb leader :11023 still embeds via stored config → shim :11436
  (designed path); its `nomic-local` staged config still points at
  127.0.0.1:11434 — harmless while non-default, but same autodetect
  class of trap if it ever becomes default.

## lessons

- mddb embedding has THREE enable layers, not one: env, stored
  `/v1/embedding-configs` default, AND boot-time autodetect of
  localhost:11434. "No MDDB_EMBEDDING_* env" does NOT mean embeddings
  off — check `/v1/config .vectorConfig.source` on every mddb instance.
- Killing a client mid-embed leaves llama.cpp's runner spinning at 100%
  CPU with zero connections — unload the model (`keep_alive=0`) after
  any abrupt mddb restart during embed load.
- `ss -tnpie` cgroup attribution is the fast way to name the owner of a
  loopback connection inside rootless quadlet containers (uid 100999).
- systemd CPUWeight was already correctly governed on idc03 — check
  `systemctl --user show <unit> -p CPUWeight` before assuming option (b)
  is open; demand-side fixes beat weight tuning once weights exist.

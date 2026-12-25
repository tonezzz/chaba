#!/usr/bin/env python3
"""Regenerate scripts/colab/ada-nest-job-console.ipynb from the canonical
cell sources so the checked-in notebook can never drift from them.

Usage:
  build-job-console.py           # write the .ipynb in place
  build-job-console.py --check   # exit 1 if the file is stale (tests)
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / 'ada-nest-job-console.ipynb'

CELL1 = HERE / 'preflight-cell.py'
CELL2 = HERE / 'queue-launcher-cell.py'
CELL3 = HERE / 'keepalive-cell.py'

MD_INTRO = """\
# ada-nest job console — the ONE Colab notebook for queue work

All GPU workloads run as **queue jobs + packs** on Drive
(`ada-nest/queue/JOBS.py` + `ada-nest/packs/<name>/pack.yml`) — never as
hand-run per-job cells. This notebook is only the operator surface:
run cell 1 once, then start the shared queue through `mcp-colab` or use
cell 2 as a manual fallback.

## How to run a session

1. **Runtime → Change runtime type → T4.** Consumer Colab runtime
   provisioning remains a manual UI action; this controller does not create
   or stop account runtimes.
2. **Run cell 1** — mounts Drive, prints this VM's identity, checks for a
   managed peer before registering, and starts a small Drive-command watcher.
   After `PREFLIGHT-OK`, `mcp-colab` can start the shared queue for this exact
   boot ID without requiring cell 2.
3. **Optional fallback — run cell 2** to start the shared queue manually if
   the MCP command path is unavailable. The queue exists to fill a GPU;
   cell 2 refuses to start on a CPU runtime.

The queue then drains `JOBS.py` (per-runtime warmup → HF-cache restore →
deps → assets → cache save) and every un-done `packs/<name>` — voice,
video, DevNest, eval packs all ride the same runner in the same VM.

## Watching / stopping

- Fleet-side: `rclone cat gdrive:ada-nest/queue/run-<ts>.out.log`,
  `queue/lease` (unified liveness `{worker,epoch,ts,job,phase}`;
  `queue/heartbeat` is the retired legacy file), `queue/done/`,
  `packs/<name>/done`, `queue/packs-index/`,
  `queue/runtime-sessions/*.json`, `queue/runner.id`.
- In-notebook diagnostics are safe any time (the runner is detached):
  `!nvidia-smi`, `!df -h`, etc.
- **Stopping:** the queue stops with the VM (Runtime → disconnect) or
  Runtime → interrupt execution. Nothing here ever stops *another*
  session — **Google Runtime > Manage Sessions is the authoritative
  inventory** for notebooks that didn't run cell 1.
"""

MD_CELL1 = """\
### Cell 1 — mount Drive + register this managed runtime

Checks for a fresh peer before registering this VM. If a peer is present,
the cell refuses without leaving a heartbeat record. Otherwise it writes
`queue/runtime-sessions/<boot_id>.json` and refreshes it on a background
heartbeat, then starts a watcher for MCP queue-start requests targeted at
this boot ID. Resolve peers in Runtime > Manage Sessions.
"""

MD_CELL2 = """\
### Cell 2 — manual fallback to start the shared queue

Prefer `mcp-colab` `colab_queue_start(boot_id)` after cell 1. Use this cell
only when the MCP control path is unavailable.

Runs the full gate before spawning: Drive mounted, GPU present, no fresh
peer runtime, and runner liveness is **boot-scoped** (`queue/runner.id`
carries `boot_id` — a bare PID on shared Drive is never a process handle,
so a PID from another VM's stale record is never signaled).
"""

MD_CELL3 = """\
### Cell 3 — bounded keep-alive (warm window, auto-run by the connect lane)

`colab-t4-connect` executes this once after a successful queue start.
It keeps one cell executing so Colab doesn't idle-disconnect the runtime
between queue drain and the next demand tick — the ~7min reprovision +
T4 capacity dice it used to pay every cycle. Bounded: ~25min post-drain
(~0.5 CCU on T4 per `ssot.colab-quota.yml`), 6h safety cap, exits early
on an empty queue. Manual runs are safe — it self-terminates.
"""


def md(src):
    return {'cell_type': 'markdown', 'metadata': {}, 'source': src}


def code(path):
    src = path.read_text()
    if not src.endswith('\n'):
        src += '\n'
    return {'cell_type': 'code', 'metadata': {},
            'source': src, 'execution_count': None, 'outputs': []}


def build():
    return {
        'cells': [md(MD_INTRO), md(MD_CELL1), code(CELL1),
                  md(MD_CELL2), code(CELL2),
                  md(MD_CELL3), code(CELL3)],
        'metadata': {
            'colab': {'provenance': []},
            'kernelspec': {'name': 'python3', 'display_name': 'Python 3'},
            'language_info': {'name': 'python'},
        },
        'nbformat': 4,
        'nbformat_minor': 0,
    }


def main():
    nb = build()
    text = json.dumps(nb, indent=1, ensure_ascii=False) + '\n'
    if '--check' in sys.argv:
        if not OUT.exists() or OUT.read_text() != text:
            print(f'{OUT.name} is stale — run build-job-console.py')
            return 1
        return 0
    OUT.write_text(text)
    print(f'wrote {OUT}')
    return 0


if __name__ == '__main__':
    sys.exit(main())

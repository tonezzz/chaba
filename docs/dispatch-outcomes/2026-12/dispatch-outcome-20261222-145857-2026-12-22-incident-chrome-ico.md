# Dispatch outcome — audit-dangling-desktop-launcher-paths

## What changed

`scripts/audit-hosts.py` gained a `launcher_integrity` guard so the
2026-12-22 Chrome-icon incident class (dangling `~/.local/bin` symlink /
.desktop `Exec=` pointing at a moved path = silent no-op on click) is
caught by the existing fleet audit instead of by a human noticing weeks
later.

- New `_LAUNCHER_INTEGRITY_PROBE` remote probe in `linux_services`
  (python3 heredoc over the existing ssh/local `run()` path):
  - `D|` lines for every symlink under `~/.local/bin` whose target does
    not resolve.
  - `E|` lines for every `Exec=` first token in user `.desktop` files —
    scans `~/.local/share/applications/`, `~/Desktop/`, and `~/*.desktop`
    (added ~/Desktop because the phone-screen launcher card installed
    one there the same day; same fragile class). Handles `env VAR=x`
    wrappers and quoted paths via `shlex`; bare command names resolve
    against an augmented PATH.
  - `fragile=cascade` flag when the resolved Exec path lives under
    `~/CascadeProjects/*` (mutable checkouts — the exact fragility that
    caused the incident).
  - `@@NOPY@@` marker if remote python3 is absent.
- `_parse_launcher_integrity()` parses the dump into
  `observed["launcher_integrity"]` (lands in every snapshot yml).
- `diff_against_ssot()` emits three delta classes:
  - `Dangling ~/.local/bin symlink: name -> target`
  - `Desktop launcher Exec target missing: file Exec=path`
  - `Desktop Exec points into mutable checkout: ... (~/CascadeProjects)`
    (only when the target exists — missing+cascade reports as missing,
    no double-count)
  - plus a "probe skipped" delta if remote python3 is missing.

Wiring: none needed — audit-hosts already runs fleet-wide via the
chaba-system-report `--all` chain; deltas flow into
`reports/audit-hosts/*` snapshots, `meta.deltas`, the fleet
FLEET-REPORT attention list, and `audit-auto-<host>` cards. Report-only,
matching the card's "report-only first" ask. Chose audit-hosts.py over
`audit-runner-tools.yml` because the latter is scoped to runner-tool
sha pins — wrong home for this check.

Trail doc: `docs/ssot/jobs/infrastructure/2026-12-22-launcher-integrity-audit.yml`

## Verification

- `python3 -m py_compile scripts/audit-hosts.py` clean.
- Probe executed locally on mn01: 3 desktop Execs resolve ok, zero
  dangling links.
- Synthetic `HOME=/tmp/li-test` fixture: dangling symlink detected,
  resolving symlink not flagged, missing Exec flagged, `env FOO=bar`
  wrapper and quoted path with spaces parsed correctly.
- `diff_against_ssot` emits all three delta strings (temp SSOT +
  synthetic observed).
- Full `audit-hosts.py --host mn01 --no-ssh` run: `launcher_integrity`
  present in snapshot, no launcher deltas (host clean). Unrelated
  pre-existing mn01 deltas unchanged.

## Spec coverage

spec_coverage:
  - item: "(a) every symlink under ~/.local/bin resolves"
    status: done
    note: probe emits D| for islink && !exists; delta "Dangling ~/.local/bin symlink"
  - item: "(b) every Exec= first-token path in ~/.local/share/applications/*.desktop resolves"
    status: done
    note: E| lines cover applications dir + ~/Desktop + ~/*.desktop (superset); shlex tokenization, env-wrapper and bare-name handling; delta "Desktop launcher Exec target missing"
  - item: "(c) optionally flag Exec paths pointing into ~/CascadeProjects/*"
    status: done
    note: fragile=cascade flag -> "Desktop Exec points into mutable checkout" delta when target exists
  - item: "Report-only first; wire into staleness-sentinel or fleet audit if cheap"
    status: done
    note: deltas flow through existing audit-hosts -> meta.deltas -> FLEET-REPORT + audit-auto cards; no new scheduling needed

## Notes / follow-ups

- tony-dell's remaining dangling `corepack`/`pnpx` links (-> absent
  `~/opt/node-v26.13.1-linux-x64/bin/`) will now surface as audit deltas
  on the next run — intentional early warning; cleanup is the low-priority
  item already noted on the card.
- kk-mac (macOS) out of scope — different launcher model; `macos_services`
  has no `launcher_integrity` key and diff skips it.
- answers.jsonl: empty — no pending questions.

lessons:
  - audit-hosts.py probes are remote `bash -c` one-liners; embedding a python3 heredoc works but gates coverage on remote python3 (all fleet Linux hosts have it — ansible requires it).
  - Desktop Exec parsing needs shlex + env-wrapper stripping; naive word-split breaks on quoted paths with spaces (see phone-remote-screen-icon pitfall).
  - Extending an existing observed->delta pipeline (local_bin pattern) is cheaper than a new ansible playbook — deltas reach cards/reports for free.

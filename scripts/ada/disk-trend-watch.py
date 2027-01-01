#!/usr/bin/env python3
"""disk-trend-watch — df trend per host -> disk-auto-* kanban cards + push.

Born from the 2026-10-05 tony-dell disk-full event (/ hit 100%; the
lab-disk-trend-watch card file itself was written 0-bytes). Instantaneous
disk checks already exist in health-monitor.sh (>85/90%), but nothing
watched the *trend* — 8.6G of yt-live-media cache appeared during dub
work and the disk filled between threshold crossings.

One SSH probe per host (df + du watchlist), samples appended to a JSONL
history, least-squares slope per host+mount over a rolling window:

  pct >= CRIT_PCT (90)            -> card (board) + push
  fills in <= FILL_D days (7)     -> card (board) + push
  / pct >= host max_root_disk_percent (SSOT expected_resources,
    default = CRIT_PCT)           -> warn card + push
  / avail < MIN_FREE_GIB (15)     -> warn card + push
  recovered                       -> card auto-closed (done)

Parity with ansible/playbooks/disk-headroom.yml: the flat 90 crit plus
the SSOT-declared per-host / ceiling (85 on dell/omen/mn01, 90 macbook)
and the mddb-backup guard's absolute 15 GiB free floor on /. Underused
mounts (<50% used or >100 GiB free) are flagged in the report so
over-provisioned capacity surfaces for the storage-rebalance card —
they are informational, never cards.

Push goes through board_notify (scripts/board/board_notify.py): default
channels "ha,yomi" — iPhone push now, LINE when the yomi session is
restored and BOARD_NOTIFY_YOMI_CHAT is set (channel decision:
docs/ssot/jobs/kanban/2026-10-05-board-request-notify.yml). Pushes fire
only when a card newly opens/reopens — quiet-by-design.

Top growers: `du -sk` on the watchlist (~/.cache/* + ~/.cache total +
/var/log by default; yt-live-media cache shows up as a child of .cache)
is trended the same way and the largest 24h deltas are flagged in the
report and inside alert card notes.

History/report/meta are NOT in the cards dir:
  ~/var/chaba/health/disk-trend.jsonl   samples (DISK_TREND_HISTORY)
  reports/disk-trend/disk-trend.yml     consolidated trend report
  reports/disk-trend/meta.*.yml         L1 meta (registry node disk-trend)

Runs inside the kanban-sync tick like cms-auto-health — the caller
passes --reports-root pointing at the served checkout so the detached
worktree stays clean; committing cards is kanban-sync's `git add`.

Usage:
  disk-trend-watch.py                    # probe + trend + cards + report
  disk-trend-watch.py --report           # trend table to stdout, no writes
  disk-trend-watch.py --sample-file F    # inject samples instead of probing
  disk-trend-watch.py --selftest         # synthetic >90% fixture end-to-end

Env: DISK_TREND_HISTORY, DISK_TREND_WINDOW_D (7), DISK_TREND_FILL_D (7),
     DISK_TREND_CRIT_PCT (90), DISK_TREND_MIN_SPAN_H (6),
     DISK_TREND_MIN_FREE_GIB (15, / guard floor),
     DISK_TREND_UNDERUSED_PCT (50), DISK_TREND_UNDERUSED_FREE_GIB (100),
     DISK_TREND_HOSTS (csv limit), DISK_TREND_DU_ROOTS (space-sep, remote
     shell-expanded), DISK_TREND_SSH_TIMEOUT (90), DISK_TREND_DU_EACH_S
     (45, per-dir du cap), DISK_TREND_NOTIFY_CHANNELS (default "ha,yomi"),
     DISK_TREND_RETAIN_D (45), plus BOARD_NOTIFY_* from board_notify.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import yaml

REPO = Path(os.environ.get(
    "CHABA_REPO", str(Path(__file__).resolve().parents[2])))
sys.path.insert(0, str(REPO / "scripts"))
sys.path.insert(0, str(REPO / "scripts" / "board"))

import board_notify as bn  # noqa: E402
import card_io  # noqa: E402
from lib.report import append_timeline, now_iso, write_meta  # noqa: E402

HOSTS_SSOT = REPO / "docs" / "ssot" / "infrastructure" / "ssot.audit.hosts.yml"
CARDS = REPO / "docs" / "ssot" / "kanban" / "cards"

HISTORY = Path(os.environ.get(
    "DISK_TREND_HISTORY", "~/var/chaba/health/disk-trend.jsonl")).expanduser()
WINDOW_D = float(os.environ.get("DISK_TREND_WINDOW_D", "7"))
FILL_D = float(os.environ.get("DISK_TREND_FILL_D", "7"))
CRIT_PCT = float(os.environ.get("DISK_TREND_CRIT_PCT", "90"))
# absolute free-space floor on / — same yardstick as the mddb-backup
# pre-flight guard (MDDB_BACKUP_MIN_FREE_GB) and disk-headroom.yml.
MIN_FREE_GIB = float(os.environ.get("DISK_TREND_MIN_FREE_GIB", "15"))
# underused = capacity report signal (storage-rebalance-underused):
# mount <50% used OR >100 GiB free. Informational, never a card.
UNDERUSED_PCT = float(os.environ.get("DISK_TREND_UNDERUSED_PCT", "50"))
UNDERUSED_FREE_GIB = float(
    os.environ.get("DISK_TREND_UNDERUSED_FREE_GIB", "100"))
# a trend alert needs samples spanning this long — blocks single-blip
# false positives from two points minutes apart.
MIN_SPAN_H = float(os.environ.get("DISK_TREND_MIN_SPAN_H", "6"))
RETAIN_D = int(os.environ.get("DISK_TREND_RETAIN_D", "45"))
HISTORY_MAX_LINES = 60000
# directory watchlist: du -sk each; glob expands on the remote side.
# .cache children come BEFORE the .cache parent: the parent total is the
# slowest scan (~77s cold on tony-dell) so if the outer timeout kills it
# we still have the per-child numbers — that is where top-growers live.
# + BrowserMetrics dirs: headless/cast Chrome leaks 4MB .pma files
# (~2/min while running — 42G in 4 days on tony-omen, 2026-10-15).
DU_ROOTS = os.environ.get(
    "DISK_TREND_DU_ROOTS",
    "$HOME/.cache/*/ $HOME/.cache $HOME/.config/*/BrowserMetrics /var/log")
TOP_GROWERS_N = 5
# only flag dirs that grew at least this much in 24h (MiB).
TOP_GROW_MIN_MIB = 256
SSH_TIMEOUT = int(os.environ.get("DISK_TREND_SSH_TIMEOUT", "90"))
# per-dir cap so one monster tree can't starve the rest of the watchlist.
DU_EACH_S = int(os.environ.get("DISK_TREND_DU_EACH_S", "45"))
ESCALATE_H = 12
# Auto-remediation policy (2026-12-06, T1 only / infra Linux hosts):
# dry-run at warn/mid, apply at critical when enabled. Apply is T1-only via
# disk-remediate.yml (rebuildable/ephemeral caches) and always --limit scoped.
DISK_TREND_REMEDIATE = os.environ.get("DISK_TREND_REMEDIATE", "1") == "1"
DISK_TREND_REMEDIATE_APPLY = os.environ.get("DISK_TREND_REMEDIATE_APPLY", "1") == "1"
DISK_TREND_REMEDIATE_TIMEOUT = int(os.environ.get("DISK_TREND_REMEDIATE_TIMEOUT", "300"))
DISK_REMEDIATE_PLAYBOOK = REPO / "ansible" / "playbooks" / "disk-remediate.yml"
ANSIBLE_INVENTORY = REPO / "ansible" / "inventory" / "hosts.yml"

SKIP_FSTYPES = {
    "tmpfs", "devtmpfs", "overlay", "squashfs", "ramfs", "efivarfs",
    "autofs", "binfmt_misc", "debugfs", "tracefs", "securityfs", "pstore",
    "bpf", "hugetlbfs", "mqueue", "devpts", "proc", "sysfs", "cgroup",
    "cgroup2", "nsfs", "fusectl", "configfs", "shm", "none", "selinuxfs",
    "fuse.gvfsd-fuse", "fuse.portal", "fuse.rclone", "fuse.sshfs",
    # macOS autofs maps ("map auto_home") are parsed as fstype=auto_home
    # and report 0 blocks / 100% used — never a real disk alert.
    "map", "auto_home",
}
SKIP_MOUNTS = ("/snap", "/var/snap", "/run", "/dev")

# One probe, both OSes. df first (the essential data — survives a du
# timeout because TimeoutExpired carries partial stdout), then the dir
# watchlist. Linux gets -T so fstype filtering is exact; macOS df -Pk
# has no type column and only /dev/disk* filesystems are kept.
PROBE = """{
if [ -r /proc/loadavg ]; then df -PTk; else df -Pk; fi
echo "@@DIRS@@"
TO=$(command -v timeout || command -v gtimeout || true)
for d in %s; do
  [ -e "$d" ] || continue
  if [ -n "$TO" ]; then "$TO" %d du -sk "$d" 2>/dev/null; else du -sk "$d" 2>/dev/null; fi
done
} 2>/dev/null""" % (DU_ROOTS, DU_EACH_S)


def load_hosts() -> dict[str, dict]:
    """-> {host: {"ip", "max_root_pct"}} — tailscale_ip plus the declared
    expected_resources.max_root_disk_percent ceiling for / (default
    CRIT_PCT when the host doesn't declare one, same as the j2)."""
    doc = yaml.safe_load(HOSTS_SSOT.read_text(encoding="utf-8")) or {}
    out = {}
    for k, v in (doc.get("hosts") or {}).items():
        if not isinstance(v, dict):
            continue
        res = v.get("expected_resources") or {}
        out[k] = {"ip": v.get("tailscale_ip"),
                  "max_root_pct": float(
                      res.get("max_root_disk_percent") or CRIT_PCT)}
    limit = os.environ.get("DISK_TREND_HOSTS")
    if limit:
        keep = {h.strip() for h in limit.split(",") if h.strip()}
        out = {h: c for h, c in out.items() if h in keep}
    return out


_HOST_CFG: dict[str, dict] | None = None


def root_max_pct(host: str) -> float:
    """Declared / ceiling for host; CRIT_PCT when undeclared — matches
    disk-headroom.j2 `(max_root_disk_percent or 90)`."""
    global _HOST_CFG
    if _HOST_CFG is None:
        _HOST_CFG = load_hosts()
    return float((_HOST_CFG.get(host) or {}).get("max_root_pct")
                 or CRIT_PCT)


def _partial_stdout(e: subprocess.TimeoutExpired) -> str:
    """TimeoutExpired.stdout is bytes even under text=True — decode it or
    the partial df section captured before a slow du is silently dropped."""
    out = e.stdout or e.output or ""
    return out.decode("utf-8", "replace") if isinstance(out, bytes) else out


def _probe_local() -> str:
    try:
        r = subprocess.run(["sh", "-c", PROBE], capture_output=True,
                           text=True, timeout=SSH_TIMEOUT)
        return r.stdout or ""
    except subprocess.TimeoutExpired as e:
        return _partial_stdout(e)


def _probe_ssh(host: str, ip: str | None) -> str:
    for target in (host, ip):
        if not target:
            continue
        try:
            r = subprocess.run(
                ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=6",
                 target, PROBE],
                capture_output=True, text=True, timeout=SSH_TIMEOUT)
            if r.stdout and r.stdout.strip():
                return r.stdout
        except subprocess.TimeoutExpired as e:
            # df section usually emitted before a slow du killed the ssh;
            # partial output still parses.
            out = _partial_stdout(e)
            if out.strip():
                return out
        except OSError:
            continue
    return ""


def parse_probe(out: str) -> dict:
    """-> {"mounts": [...], "dirs": [...]} from probe stdout."""
    mounts: dict[str, dict] = {}   # dedupe key: filesystem device
    dirs: dict[str, dict] = {}
    in_dirs = False
    for line in out.splitlines():
        line = line.rstrip()
        if line == "@@DIRS@@":
            in_dirs = True
            continue
        if in_dirs:
            p = line.split(None, 1)
            if len(p) == 2 and p[0].isdigit():
                dirs[p[1]] = {"path": p[1], "kb": int(p[0])}
            continue
        p = line.split()
        if len(p) < 6 or p[0] == "Filesystem":
            continue
        # linux: fs type blocks used avail pct mount (7 cols)
        # macos: fs blocks used avail pct mount     (6 cols)
        has_type = len(p) >= 7 and p[2].isdigit()
        fs, fstype = p[0], (p[1] if has_type else None)
        tail = p[2:] if has_type else p[1:]
        if len(tail) < 5 or not tail[0].isdigit():
            continue
        try:
            size_kb, used_kb, avail_kb = (int(tail[0]), int(tail[1]),
                                          int(tail[2]))
            pct = float(tail[3].rstrip("%"))
        except ValueError:
            continue
        mount = tail[4]
        if size_kb <= 0:
            # synthetic/zero-capacity mount (autofs map, 0Bi) — skip.
            continue
        if fstype:
            if fstype in SKIP_FSTYPES or fstype.startswith("fuse."):
                continue
        elif not fs.startswith("/dev/"):
            continue
        if mount.startswith(SKIP_MOUNTS) and mount != "/":
            continue
        row = {"mount": mount, "fs": fs, "size_kb": size_kb,
               "used_kb": used_kb, "avail_kb": avail_kb, "pct": pct}
        prev = mounts.get(fs)
        # dedupe same device mounted twice (btrfs subvols, APFS roles):
        # keep the shorter mount path — "/" over "/System/Volumes/Data".
        if prev is None or len(mount) < len(prev["mount"]):
            mounts[fs] = row
    return {"mounts": list(mounts.values()), "dirs": list(dirs.values())}


def sample_host(host: str, ip: str | None) -> dict:
    local = host == socket.gethostname()
    out = _probe_local() if local else _probe_ssh(host, ip)
    rec = {"ts": now_iso(), "epoch": time.time(), "host": host,
           "unreachable": not bool(out.strip()), "mounts": [], "dirs": []}
    if out.strip():
        rec.update(parse_probe(out))
    return rec


def load_sample_file(path: Path) -> list[dict]:
    """Fixture mode: {host: {unreachable?, mounts: [...], dirs: [...]}}."""
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    recs = []
    for host, d in doc.items():
        rec = {"ts": now_iso(), "epoch": time.time(), "host": host,
               "unreachable": bool(d.get("unreachable")),
               "mounts": d.get("mounts") or [],
               "dirs": d.get("dirs") or []}
        recs.append(rec)
    return recs


def append_history(recs: list[dict], history: Path) -> None:
    history.parent.mkdir(parents=True, exist_ok=True)
    with history.open("a", encoding="utf-8") as f:
        for r in recs:
            f.write(json.dumps(r, ensure_ascii=False,
                               separators=(",", ":")) + "\n")


def prune_history(history: Path) -> int:
    """Cap the log — rewrite only when it exceeds HISTORY_MAX_LINES."""
    try:
        lines = [l for l in history.read_text(
            encoding="utf-8").splitlines() if l.strip()]
    except OSError:
        return 0
    if len(lines) <= HISTORY_MAX_LINES:
        return 0
    cutoff = time.time() - RETAIN_D * 86400
    kept = []
    for l in lines:
        try:
            if json.loads(l).get("epoch", 0) >= cutoff:
                kept.append(l)
        except json.JSONDecodeError:
            continue
    history.write_text("\n".join(kept[-HISTORY_MAX_LINES:]) + "\n",
                       encoding="utf-8")
    return len(lines) - len(kept)


def load_history(history: Path, window_s: float) -> dict[str, list[dict]]:
    """-> {host: [records in window, oldest-first]}."""
    since = time.time() - window_s
    out: dict[str, list[dict]] = {}
    try:
        lines = history.read_text(encoding="utf-8").splitlines()
    except OSError:
        return out
    for l in lines:
        if not l.strip():
            continue
        try:
            r = json.loads(l)
        except json.JSONDecodeError:
            continue
        try:
            epoch = float(r.get("epoch", 0))
        except (TypeError, ValueError):
            continue  # injected/hand-written sample with a non-numeric epoch
        if epoch >= since and r.get("host"):
            r["epoch"] = epoch
            out.setdefault(r["host"], []).append(r)
    return out


def slope_kb_day(points: list[tuple[float, float]]) -> float | None:
    """Least-squares KiB/day, or None when the span is too thin."""
    if len(points) < 2:
        return None
    if points[-1][0] - points[0][0] < MIN_SPAN_H * 3600:
        return None
    n = len(points)
    mt = sum(t for t, _ in points) / n
    mu = sum(u for _, u in points) / n
    den = sum((t - mt) ** 2 for t, _ in points)
    if den <= 0:
        return None
    return (sum((t - mt) * (u - mu) for t, u in points) / den) * 86400


def mount_trends(hist: list[dict]) -> dict[str, dict]:
    """-> {mount: {slope_kb_day, days_to_full, latest}} for one host."""
    per: dict[str, list[tuple[float, float]]] = {}
    latest: dict[str, dict] = {}
    for rec in hist:
        for m in rec.get("mounts") or []:
            per.setdefault(m["mount"], []).append(
                (rec["epoch"], m["used_kb"]))
            latest[m["mount"]] = m
    out = {}
    for mount, pts in per.items():
        pts.sort()
        slope = slope_kb_day(pts)
        m = latest[mount]
        days = (m["avail_kb"] / slope) if slope and slope > 0 else None
        out[mount] = {"slope_kb_day": slope, "days_to_full": days,
                      "latest": m, "samples": len(pts)}
    return out


def dir_trends(hist: list[dict]) -> dict[str, dict]:
    """-> {path: {kb, delta_24h_kb}} for one host."""
    latest: dict[str, dict] = {}
    ref: dict[str, tuple[float, int]] = {}
    now = time.time()
    for rec in hist:
        for d in rec.get("dirs") or []:
            latest[d["path"]] = d
            # sample closest to now-24h wins the delta baseline
            gap = abs(rec["epoch"] - (now - 86400))
            cur = ref.get(d["path"])
            if cur is None or gap < cur[0]:
                ref[d["path"]] = (gap, d["kb"])
    out = {}
    for path, d in latest.items():
        delta = None
        base = ref.get(path)
        if base is not None and base[0] <= 12 * 3600:
            delta = d["kb"] - base[1]
        out[path] = {"kb": d["kb"], "delta_24h_kb": delta}
    return out


def mount_slug(mount: str) -> str:
    if mount == "/":
        return "root"
    s = "".join(c if c.isalnum() else "-" for c in mount.strip("/"))
    return "-".join(x for x in s.split("-") if x) or "root"


def card_path(host: str, mount: str) -> Path:
    safe = "".join(c if c.isalnum() or c in "-_" else "-" for c in host)
    return CARDS / f"disk-auto-{safe}-{mount_slug(mount)}.yml"


def load_card(path: Path) -> dict:
    try:
        return yaml.safe_load(path.read_text()) or {}
    except Exception:
        return {}


def judge(host: str, mount: str, t: dict) -> tuple[str, str]:
    """-> (state, reason): ok|fill|warn|critical.

    critical: pct >= flat CRIT_PCT on any real mount (disk-headroom crit).
    fill:     projected full within FILL_D days.
    warn:     / over its SSOT-declared max_root_disk_percent, or / avail
              under the MIN_FREE_GIB guard floor (disk-headroom warn)."""
    m = t["latest"]
    if m["pct"] >= CRIT_PCT:
        return "critical", f"{m['pct']:.0f}% used ({m['avail_kb'] / 2**20:.1f} GiB free)"
    days = t["days_to_full"]
    if days is not None and days <= FILL_D:
        rate = t["slope_kb_day"] / 2**20
        return "fill", (f"{m['pct']:.0f}% used, growing {rate:.1f} GiB/day "
                        f"-> full in ~{days:.1f}d")
    if mount == "/":
        reasons = []
        rmax = root_max_pct(host)
        if m["pct"] >= rmax:
            reasons.append(
                f"{m['pct']:.0f}% used >= ssot max_root_disk_percent "
                f"{rmax:g}%")
        if m["avail_kb"] < MIN_FREE_GIB * 2**20:
            reasons.append(
                f"{m['avail_kb'] / 2**20:.1f} GiB free < {MIN_FREE_GIB:g} "
                "GiB guard floor")
        if reasons:
            return "warn", "; ".join(reasons)
    return "ok", ""


def is_underused(m: dict) -> bool:
    """Capacity signal for the storage-rebalance card: mount <50% used
    or >UNDERUSED_FREE_GIB free. Report-only, never opens a card."""
    return (m["pct"] < UNDERUSED_PCT
            or m["avail_kb"] > UNDERUSED_FREE_GIB * 2**20)


def is_fresh_open(path: Path, card: dict) -> bool:
    """True when this write (re)opens the card — push-worthy."""
    return (not path.exists()) or card.get("column") != "review"


def upsert_alert_card(path: Path, host: str, mount: str, state: str,
                      reason: str, note_extra: str, now: float,
                      today: str) -> str:
    """-> 'opened'|'updated'|'unchanged'."""
    card = load_card(path)
    fresh = is_fresh_open(path, card)
    opened = card.get("updated") if card.get("column") == "review" else today
    try:
        age_h = (now - time.mktime(
            time.strptime(str(opened), "%Y-%m-%d"))) / 3600
    except (ValueError, TypeError):
        age_h = 0
    state_title = {"critical": "critical", "warn": "over limit",
                   "fill": f"fills in <{int(FILL_D)}d"}.get(state, state)
    card.update({
        "id": path.stem,
        "title": f"Disk {host} {mount} {state_title}",
        "brief": (f"Disk space on {host} ({mount}) is running "
                  f"{'critically ' if state == 'critical' else ''}low — "
                  "check the note for the rate and top growers, then "
                  "free space or close the card."),
        "column": "review",
        "review_kind": "triage",
        # ops-disk lane (kanban-review-heap-auto-triage): disk/drive
        # alerts need human hands — render-board2 surfaces the tag
        # separately from the generic automation pile.
        "tags": ["ops-disk"],
        "generated": "disk-trend-watch",
        "area": "monitoring",
        "priority": "high" if (state == "critical" or age_h >= ESCALATE_H)
        else "medium",
        "note": reason + (" " + note_extra if note_extra else ""),
        "help": ("Free space or slow the growth — check the top growers in "
                 "reports/disk-trend/disk-trend.yml. Responder loop "
                 "(OPS-2013): 1) ansible/playbooks/disk-dig.yml --limit "
                 "<host> for the whale-hunt report, 2) disk-remediate.yml "
                 "--check then -e disk_remediate_apply=true for rebuildable "
                 "caches (uv/pip/journal/Chrome-SW/devin sessions.db), "
                 "3) archive-offload.yml for archival candidates "
                 "(rclone copy -> check -> delete, approval-gated)."),
        "updated": opened,
    })
    if path.exists() and card == load_card(path):
        return "unchanged"
    card_io.atomic_dump_card(path, card)
    return "opened" if fresh else "updated"


def close_card(path: Path, today: str, why: str) -> bool:
    card = load_card(path)
    if card.get("column") != "review" or \
            card.get("generated") != "disk-trend-watch":
        return False
    card["column"] = "done"
    card["note"] = f"Auto-recovered {today}: {why}"
    card["updated"] = today
    card_io.atomic_dump_card(path, card)
    return True


def top_growers(dt: dict[str, dict], n: int = TOP_GROWERS_N) -> list[dict]:
    """Dirs with the biggest 24h growth (>= TOP_GROW_MIN_MIB)."""
    rows = []
    for path, d in dt.items():
        delta = d.get("delta_24h_kb")
        if delta is not None and delta >= TOP_GROW_MIN_MIB * 1024:
            rows.append({"path": path, "kb": d["kb"],
                         "delta_24h_kb": delta})
    return sorted(rows, key=lambda r: -r["delta_24h_kb"])[:n]


def _remediate_hosts(host_states: dict[str, str], opened_hosts: set[str] | None = None) -> list[dict]:
    """Auto-dispatch T1 disk-remediate for eligible infra Linux hosts.

    Policy: T1 only, infra Linux hosts (all:!macos:!disabled). dry-run for
    warn/mid; apply for critical when DISK_TREND_REMEDIATE_APPLY=1.
    Cooldown/dedupe: dispatch on newly opened alert or when cooldown expired
    (warn dry-run: 6h, critical apply: 2h).
    Returns per-host action records for reporting/notify.
    """
    if os.environ.get("DISK_TREND_REMEDIATE", "1") != "1":
        return []
    apply_enabled = os.environ.get("DISK_TREND_REMEDIATE_APPLY", "1") == "1"
    if not DISK_REMEDIATE_PLAYBOOK.is_file():
        return [{"host": "*", "action": "skip", "reason": "disk-remediate.yml missing"}]
    # eligible hosts = those present in ssot audit hosts (infra inventory) and not macos.
    macos = set()
    try:
        inv = yaml.safe_load((REPO / "ansible" / "inventory" / "hosts.yml").read_text()) or {}
        macos = set(((inv.get("macos") or {}).get("hosts") or {}).keys())
    except Exception:
        pass
    opened_hosts = opened_hosts or set()
    state_path = Path(os.environ.get(
        "DISK_TREND_REMEDIATE_STATE",
        str(Path.home() / "var/chaba/health/disk-remediate-state.json"))).expanduser()
    try:
        state_doc = json.loads(state_path.read_text()) if state_path.exists() else {}
    except Exception:
        state_doc = {}
    last = state_doc.get("last") or {}
    now = time.time()
    cooldown = {"warn": 6 * 3600, "critical": 2 * 3600}
    actions = []
    changed_state = False
    for host, state in sorted(host_states.items()):
        if host in macos or state not in ("warn", "critical"):
            continue
        apply = (state == "critical" and apply_enabled)
        action = "apply" if apply else "dry-run"
        last_ts = float((last.get(host) or {}).get("ts") or 0)
        last_action = (last.get(host) or {}).get("action")
        due = (host in opened_hosts) or ((now - last_ts) >= cooldown.get(state, 6 * 3600)) or (last_action != action)
        if not due:
            actions.append({"host": host, "state": state, "action": action, "ok": True, "skipped": "cooldown"})
            continue
        cmd = [
            "ansible-playbook", "-i", str(ANSIBLE_INVENTORY),
            str(DISK_REMEDIATE_PLAYBOOK), "--limit", host,
        ]
        if apply:
            cmd += ["-e", "disk_remediate_apply=true"]
        else:
            cmd += ["--check", "--diff"]
        rec = {"host": host, "state": state, "action": action, "cmd": " ".join(cmd)}
        try:
            # timeout -k wraps so expiry kills ansible's whole process
            # group — plain subprocess timeout only kills the direct
            # child and forked workers orphan into zombies.
            tbin = shutil.which("timeout")
            cargv = ([tbin, "-k", "30",
                      str(DISK_TREND_REMEDIATE_TIMEOUT), *cmd]
                     if tbin else cmd)
            stimeout = (DISK_TREND_REMEDIATE_TIMEOUT + 90 if tbin
                        else DISK_TREND_REMEDIATE_TIMEOUT)
            r = subprocess.run(cargv, capture_output=True, text=True,
                               timeout=stimeout,
                               cwd=str(REPO / "ansible"))
            rec["rc"] = r.returncode
            if r.returncode == 124:
                rec["ok"] = False
                rec["error"] = (f"ansible-playbook timed out "
                                f"(>{DISK_TREND_REMEDIATE_TIMEOUT}s)")
            else:
                tail = (r.stdout or "").strip().splitlines()[-6:]
                rec["tail"] = " | ".join(tail)[-800:]
                rec["ok"] = r.returncode == 0
        except Exception as e:
            rec["rc"] = -1
            rec["ok"] = False
            rec["error"] = str(e)[:300]
        actions.append(rec)
        last[host] = {"ts": now, "action": action, "state": state, "ok": rec.get("ok")}
        changed_state = True
    if changed_state:
        try:
            state_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = state_path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"last": last}, indent=2) + "\n")
            tmp.replace(state_path)
        except Exception:
            pass
    return actions


def notify_opened(new_cards: list[str]) -> bool:
    """One batched push for cards that (re)opened this tick."""
    if not new_cards:
        return True
    if len(new_cards) == 1:
        title, body = "Disk trend alert", new_cards[0]
    else:
        title = f"Disk trend: {len(new_cards)} mounts filling"
        body = "\n".join(f"• {c}" for c in new_cards[:10])
    return bn.send(title, body, channel=os.environ.get(
        "DISK_TREND_NOTIFY_CHANNELS", "ha,yomi"))


def write_report(host_reports: list[dict], reports_root: Path) -> Path:
    out_dir = reports_root / "disk-trend"
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "disk-trend.yml"
    card_io.atomic_write_text(path, yaml.safe_dump(
        {"generated_at": now_iso(), "window_d": WINDOW_D,
         "fill_threshold_d": FILL_D, "crit_pct": CRIT_PCT,
         "hosts": host_reports},
        sort_keys=False, allow_unicode=True))
    return path


def gib(kb) -> float | None:
    return round(kb / 2**20, 2) if kb is not None else None


def build_host_report(rec: dict, trends: dict, growers: list[dict],
                      states: dict[str, str]) -> dict:
    mounts = []
    for mount in sorted(trends):
        t = trends[mount]
        m = t["latest"]
        mounts.append({
            "mount": mount, "pct": m["pct"], "used_gib": gib(m["used_kb"]),
            "avail_gib": gib(m["avail_kb"]),
            "growth_gib_day": gib(t["slope_kb_day"]),
            "days_to_full": (round(t["days_to_full"], 1)
                             if t["days_to_full"] is not None else None),
            "alert": states.get(mount, "ok"),
            "underused": is_underused(m),
            "samples": t["samples"],
        })
    return {
        "host": rec["host"], "unreachable": rec["unreachable"],
        "ssot_max_root_disk_percent": root_max_pct(rec["host"]),
        "mounts": mounts,
        "top_growers_24h": [
            {"path": g["path"], "gib": gib(g["kb"]),
             "delta_gib": gib(g["delta_24h_kb"])}
            for g in growers],
    }


def format_report(host_reports: list[dict]) -> str:
    lines = [f"disk-trend report ({now_iso()}) — window {WINDOW_D:g}d, "
             f"alert if full <={FILL_D:g}d or pct >={CRIT_PCT:g}%", ""]
    for h in host_reports:
        lines.append(f"{h['host']}" + (" [unreachable]"
                                      if h["unreachable"] else ""))
        for m in h["mounts"]:
            rate = (f"{m['growth_gib_day']:+.2f} GiB/d"
                    if m["growth_gib_day"] is not None else "  n/a slope")
            fill = (f"full in {m['days_to_full']:.1f}d"
                    if m["days_to_full"] is not None else "          -")
            flag = {"ok": "", "fill": "  <== FILLS",
                    "warn": "  <== OVER LIMIT",
                    "critical": "  <== CRITICAL"}[m["alert"]]
            if m.get("underused"):
                flag += "  <== UNDERUSED"
            lines.append(f"  {m['mount']:<28} {m['pct']:>5.0f}% "
                         f"{m['avail_gib']:>7.1f} GiB free  {rate}  {fill}"
                         f"{flag}")
        for g in h["top_growers_24h"]:
            lines.append(f"    grower {g['path']}: +{g['delta_gib']:.2f} "
                         f"GiB/24h ({g['gib']:.1f} GiB)")
        lines.append("")
    return "\n".join(lines)


def run(sample_file: Path | None, history: Path, cards_dir: Path,
        reports_root: Path, no_notify: bool) -> int:
    global CARDS
    CARDS = cards_dir
    now = time.time()
    today = time.strftime("%Y-%m-%d")

    if sample_file:
        recs = load_sample_file(sample_file)
    else:
        hosts = load_hosts()
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
            recs = list(ex.map(
                lambda kv: sample_host(kv[0], kv[1]["ip"]),
                sorted(hosts.items())))
    append_history(recs, history)
    pruned = prune_history(history)

    hist = load_history(history, WINDOW_D * 86400)
    host_reports = []
    opened: list[str] = []
    n_alert = n_close = 0
    host_worst: dict[str, str] = {}
    sev = {"ok": 0, "warn": 1, "critical": 2}
    for rec in recs:
        host = rec["host"]
        if rec["unreachable"]:
            host_reports.append({
                "host": host, "unreachable": True,
                "ssot_max_root_disk_percent": root_max_pct(host),
                "mounts": [], "top_growers_24h": []})
            continue
        trends = mount_trends(hist.get(host, []))
        growers = top_growers(dir_trends(hist.get(host, [])))
        grower_note = ("top grower 24h: "
                       + ", ".join(f"{g['path']} +{g['delta_24h_kb'] / 2**20:.1f} GiB"
                                   for g in growers[:3])) if growers else ""
        states: dict[str, str] = {}
        worst = "ok"
        for mount, t in trends.items():
            state, reason = judge(host, mount, t)
            states[mount] = state
            if sev.get(state, 0) > sev.get(worst, 0):
                worst = state
            path = card_path(host, mount)
            if state != "ok":
                n_alert += 1
                rc = upsert_alert_card(path, host, mount, state, reason,
                                       grower_note, now, today)
                if rc == "opened":
                    opened.append(f"{host} {mount}: {reason}"
                                  + (f" ({grower_note})"
                                     if grower_note else ""))
            else:
                # recovered: pct below crit and trend no longer fills
                if close_card(path, today,
                              f"{host} {mount} back in bounds "
                              f"({t['latest']['pct']:.0f}%, "
                              f"slope {gib(t['slope_kb_day'])} GiB/d)"):
                    n_close += 1
        host_worst[host] = worst
        host_reports.append(
            build_host_report(rec, trends, growers, states))

    # stale cards: mounts that disappeared from samples entirely. Cards
    # for unreachable hosts are kept — no data this tick must not close
    # an open alert (a flaky host would flap the card + re-push later).
    seen = {card_path(r["host"], m["mount"]).stem
            for r in recs if not r["unreachable"]
            for m in r["mounts"]}
    down = {"".join(c if c.isalnum() or c in "-_" else "-"
                    for c in r["host"])
            for r in recs if r["unreachable"]}
    for path in CARDS.glob("disk-auto-*.yml"):
        if any(path.stem.startswith(f"disk-auto-{h}-") for h in down):
            continue
        if path.stem not in seen and close_card(
                path, today, "mount no longer sampled"):
            n_close += 1

    opened_hosts = {x.split()[0] for x in opened if x}
    rem_actions = _remediate_hosts(host_worst, opened_hosts=opened_hosts)
    n_rem = sum(1 for a in rem_actions if a.get("ok") and not a.get("skipped"))
    for a in rem_actions:
        print(f"disk-trend-watch: remediate {a.get('host')} state={a.get('state')} "
              f"action={a.get('action')} ok={a.get('ok')} rc={a.get('rc')}")

    if opened and not no_notify:
        notify_opened(opened)

    report_path = write_report(host_reports, reports_root)
    n_hosts = sum(1 for r in recs if not r["unreachable"])
    n_mounts = sum(len(h["mounts"]) for h in host_reports)
    n_underused = sum(1 for h in host_reports
                      for m in h["mounts"] if m.get("underused"))
    summary = (f"{n_hosts}/{len(recs)} hosts, {n_mounts} mounts trended, "
               f"{n_alert} alerting, {n_close} auto-recovered"
               + (f", {n_underused} underused" if n_underused else "")
               + (f", {n_rem}/{len(rem_actions)} remediated" if rem_actions else ""))
    status = "delta" if n_alert else "ok"
    write_meta(
        reports_root / "disk-trend" / "meta.disk-trend.yml",
        node="disk-trend", layer="L1-producer",
        generated_by="scripts/ada/disk-trend-watch.py via kanban-sync.timer",
        purpose="df trend per host — days-to-full forecast + top-grower "
                "dirs; disk-auto-* kanban cards + push on open",
        status=status, summary=summary,
        sources=[str(report_path), str(history)],
        children=[], extra={"alerting": n_alert,
                            "underused": n_underused,
                            "remediation": rem_actions,
                            "history": str(history)})
    append_timeline("disk-trend", "L1", status, summary, ref=report_path)
    print(f"disk-trend-watch: {summary}"
          + (f", pruned {pruned} history rows" if pruned else ""))
    return 0


def selftest() -> int:
    """Synthetic >90% fixture end-to-end: history -> trend -> card+push."""
    with tempfile.TemporaryDirectory(prefix="disk-trend-test-") as td:
        td = Path(td)
        history, cards, reports = td / "hist.jsonl", td / "cards", td / "reports"
        sink = td / "notify.jsonl"
        cards.mkdir()
        now = time.time()
        # synth host: / at 92%, grew 40 GiB over 3 days; another host ok.
        size = 500 * 2**20          # 500 GiB
        used_now = int(0.92 * size)
        hist_lines = []
        for i, age_h in enumerate((72, 48, 24)):
            used = used_now - int(40 * 2**20 * (age_h / 72))
            hist_lines.append(json.dumps({
                "ts": now_iso(), "epoch": now - age_h * 3600,
                "host": "synth-dell", "unreachable": False,
                "mounts": [{"mount": "/", "fs": "/dev/sda2",
                            "size_kb": size, "used_kb": used,
                            "avail_kb": size - used,
                            "pct": used / size * 100}],
                "dirs": [{"path": "/home/tony/.cache/yt-live-media",
                          "kb": (9 - i) * 2**20}]}))
        history.write_text("\n".join(hist_lines) + "\n")
        sample = {
            "synth-dell": {"mounts": [
                {"mount": "/", "fs": "/dev/sda2", "size_kb": size,
                 "used_kb": used_now, "avail_kb": size - used_now,
                 "pct": 92.0}],
                "dirs": [{"path": "/home/tony/.cache/yt-live-media",
                          "kb": 9 * 2**20}]},
            "synth-omen": {"mounts": [
                {"mount": "/", "fs": "/dev/sda1", "size_kb": size,
                 "used_kb": int(0.4 * size), "avail_kb": int(0.6 * size),
                 "pct": 40.0}]},
        }
        # tony-dell is a real ssot host (max_root_disk_percent 85): / at
        # 87% must warn below the flat 90 crit. idc03 declares no
        # expected_resources (rmax defaults 90) but / avail 12 GiB trips
        # the 15 GiB guard floor. synth-omen at 40%/300 GiB free is the
        # underused signal.
        sample["tony-dell"] = {"mounts": [
            {"mount": "/", "fs": "/dev/sda2", "size_kb": size,
             "used_kb": int(0.87 * size), "avail_kb": int(0.13 * size),
             "pct": 87.0}]}
        small = 60 * 2**20          # 60 GiB — 80% used, 12 GiB free
        sample["idc03"] = {"mounts": [
            {"mount": "/", "fs": "/dev/vda1", "size_kb": small,
             "used_kb": int(0.80 * small), "avail_kb": int(0.20 * small),
             "pct": 80.0}]}
        sf = td / "sample.json"
        sf.write_text(json.dumps(sample))
        os.environ["DISK_TREND_NOTIFY_CHANNELS"] = "file"
        os.environ["BOARD_NOTIFY_FILE"] = str(sink)
        os.environ["DISK_TREND_REMEDIATE"] = "0"
        rc = run(sf, history, cards, reports, no_notify=False)
        assert rc == 0
        card = cards / "disk-auto-synth-dell-root.yml"
        ok = True
        if not card.is_file():
            print("FAIL: alert card not written")
            ok = False
        else:
            doc = yaml.safe_load(card.read_text())
            print(f"card: {doc['id']} col={doc['column']} "
                  f"prio={doc['priority']} note={doc['note'][:80]}")
            ok &= doc["column"] == "review" and doc["priority"] == "high"
        warn_card = cards / "disk-auto-tony-dell-root.yml"
        if not warn_card.is_file():
            print("FAIL: ssot warn card not written (87% >= 85 ceiling)")
            ok = False
        else:
            doc = yaml.safe_load(warn_card.read_text())
            print(f"warn card: {doc['id']} prio={doc['priority']} "
                  f"note={doc['note'][:90]}")
            ok &= (doc["column"] == "review"
                   and doc["priority"] in ("medium", "high")
                   and "max_root_disk_percent" in doc["note"])
        floor_card = cards / "disk-auto-idc03-root.yml"
        if not floor_card.is_file():
            print("FAIL: guard-floor card not written (12 GiB < 15 GiB)")
            ok = False
        else:
            doc = yaml.safe_load(floor_card.read_text())
            print(f"floor card: {doc['id']} prio={doc['priority']} "
                  f"note={doc['note'][:90]}")
            ok &= (doc["column"] == "review"
                   and "guard floor" in doc["note"])
        if not sink.is_file() or "Disk" not in sink.read_text():
            print("FAIL: notify sink empty")
            ok = False
        else:
            print(f"notify: {sink.read_text().strip()[:120]}")
        rep = yaml.safe_load(
            (reports / "disk-trend" / "disk-trend.yml").read_text())
        synth = next(h for h in rep["hosts"] if h["host"] == "synth-dell")
        m0 = synth["mounts"][0]
        print(f"trend: pct={m0['pct']} growth={m0['growth_gib_day']} "
              f"GiB/d fill={m0['days_to_full']}d alert={m0['alert']}")
        ok &= m0["alert"] == "critical" and m0["growth_gib_day"] > 0
        dell = next(h for h in rep["hosts"] if h["host"] == "tony-dell")
        ok &= (dell["mounts"][0]["alert"] == "warn"
               and dell["ssot_max_root_disk_percent"] == 85)
        omen = next(h for h in rep["hosts"] if h["host"] == "synth-omen")
        ok &= (omen["mounts"][0]["alert"] == "ok"
               and omen["mounts"][0]["underused"] is True)
        grower = synth["top_growers_24h"]
        print(f"growers: {grower}")
        print(format_report(rep["hosts"]))
        print("SELFTEST " + ("PASS" if ok else "FAIL"))
        return 0 if ok else 1


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--sample-file", type=Path, default=None,
                   help="JSON fixture replacing live probes")
    p.add_argument("--history", type=Path, default=HISTORY)
    p.add_argument("--cards-dir", type=Path, default=CARDS)
    p.add_argument("--reports-root", type=Path,
                   default=REPO / "reports")
    p.add_argument("--report", action="store_true",
                   help="print the trend table from history; no writes")
    p.add_argument("--selftest", action="store_true")
    p.add_argument("--no-notify", action="store_true")
    args = p.parse_args()

    if args.selftest:
        return selftest()
    if args.report:
        recs_by_host: dict[str, dict] = {}
        for rec_list in load_history(
                args.history, WINDOW_D * 86400).values():
            for r in rec_list:
                recs_by_host[r["host"]] = r
        hist = load_history(args.history, WINDOW_D * 86400)
        reports = []
        for host, rec in sorted(recs_by_host.items()):
            trends = mount_trends(hist.get(host, []))
            growers = top_growers(dir_trends(hist.get(host, [])))
            states = {m: judge(host, m, t)[0]
                      for m, t in trends.items()}
            reports.append(build_host_report(rec, trends, growers, states))
        print(format_report(reports))
        return 0
    return run(args.sample_file, args.history, args.cards_dir,
               args.reports_root, args.no_notify)


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Render ssot.jobs.yml -> systemd user units.

dispatch: systemd     -> generated/<host>/<id>.timer + <id>.service
dispatch: dispatcher  -> no per-job units; emits chaba-jobs.{timer,service}
                         on hosts that have >=1 dispatcher job

Usage:
  render-jobs.py [--host tony_dell]            # write generated/<host>/
  render-jobs.py --check                       # validate manifest only (CI)
  render-jobs.py --host idc02 --install        # DEPRECATED — install units
                                               # + daemon-reload on ONE host;
                                               # routine installs go through
                                               # ansible/playbooks/
                                               # jobs-units-converge.yml
                                               # (jobs_units group,
                                               # jobs_units_apply=true)
  render-jobs.py --host idc02 --ids a,b --install   # same, scoped to jobs

--install ends with a read-back identity assertion: every installed unit
file must be byte-identical to the bytes just rendered (the install-time
analogue of deploy-ada.sh's MainPID/HEAD assertion). A mismatch is a FAIL.
--fail-on-noop additionally exits non-zero when every unit was already
current — useful for a rollout that is supposed to land new code (a plain
convergence run stays idempotent).
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
MANIFEST = REPO / "docs/ssot/infrastructure/ssot.jobs.yml"

# Job ids legitimately declared once per host (fleet-shared jobs — each
# host runs its own instance: repo sync, log shipping, restic, telemetry
# emitters...). Adjudicated set as of OPS-2274/OPS-2367. Any OTHER id
# appearing on multiple hosts is a singleton that must be deduped to its
# canonical host — merge resurrections of stale copies have now happened
# twice (OPS-2274, OPS-2367).
FLEET_SHARED_IDS = frozenset("""
cam-wall-pull-vps chaba-data-sync chaba-fleet-status chaba-handoff-refs chaba-kb-audit chaba-render-memory
chaba-repo-sync chaba-system-report chrome-sw-cache-gc data-quality-audit devin-cleanup
devin-dispatch-prune devin-dispatch-watch devin-session-hide devin-session-prune
devin-taskdir-prune devin-vacuum-idle devin-watchdog dispatch-wt-clean findings-sync
fleet-restic-backup gmail-token-watch google-calendar-token-watch job-health-sweep kk-mac-model-status log-shipper
log-shipper-severe mddb-backup mddb-pre-upgrade-prune
memory-recall-ablation nest-orphan-reaper nest-worker-gc
opencode-models-sync opencode-models-verify retry-storm-watch
runner-tools-converge session-hygiene-audit staleness-sentinel superseded-branch-audit
takeout-nest-pack-worker tmp-reaper tool-events-emit-ada
tool-events-emit-ada-ocb tool-events-emit-devin tool-events-emit-opencode
""".split())

DUR_RE = re.compile(r"^(\d+)(min|s|m|h|d)?$")
UNIT_S = {"s": 1, "m": 60, "min": 60, "h": 3600, "d": 86400}


def dur_s(v) -> int:
    """'90'|90|'90s'|'15m'|'1min'|'2h'|'1d' -> seconds."""
    m = DUR_RE.match(str(v).strip())
    if not m:
        raise ValueError(f"bad duration: {v!r}")
    return int(m.group(1)) * UNIT_S.get(m.group(2) or "s", 1)


def systemd_dur(v) -> str:
    s = dur_s(v)
    return f"{s}s" if s < 60 else f"{s // 60}min" if s % 60 == 0 else f"{s}s"


_SHOW_SPAN_UNITS = {"us": 1e-6, "ms": 1e-3, "s": 1.0, "sec": 1.0,
                    "second": 1.0, "seconds": 1.0, "m": 60.0,
                    "min": 60.0, "mins": 60.0, "minute": 60.0,
                    "minutes": 60.0, "h": 3600.0, "hr": 3600.0,
                    "hour": 3600.0, "hours": 3600.0, "d": 86400.0,
                    "day": 86400.0, "days": 86400.0}


def show_span_sec(s):
    """`systemctl show` monotonic timestamps print as boot-relative spans
    ('2d 13h 31min 51.9s'), not raw usec — parse to seconds."""
    s = (s or "").strip()
    if not s:
        return None
    total, i, n = 0.0, 0, len(s)
    while i < n:
        while i < n and s[i].isspace():
            i += 1
        m = re.match(r"(\d+(?:\.\d+)?)\s*([A-Za-z]*)", s[i:])
        if not m:
            return None
        val, unit = float(m.group(1)), m.group(2).lower()
        if unit:
            if unit not in _SHOW_SPAN_UNITS:
                return None
            total += val * _SHOW_SPAN_UNITS[unit]
        else:
            total += val
        i += m.end()
    return total


def show_mono_us(v):
    """NextElapseUSecMonotonic -> usec-since-boot (0 when unset)."""
    s = str(v or "").strip()
    if not s or s in ("0", "infinity", "n/a"):
        return 0
    try:
        return int(float(s))
    except ValueError:
        sec = show_span_sec(s)
        return int(sec * 1e6) if sec else 0


def load_manifest(path=MANIFEST):
    return yaml.safe_load(Path(path).read_text())


def job_execs(j):
    """exec: may be a string or a list of strings (one ExecStart each,
    run in order). Returns the normalized list."""
    e = j.get("exec")
    return e if isinstance(e, list) else [e]


def validate(man):
    errs = []
    cfg = man.get("config", {})
    hosts = set(cfg.get("repo", {}))
    tick = dur_s(cfg.get("dispatcher_min_interval", "60s"))
    shed = cfg.get("saturation_shed") or {}
    if not isinstance(shed, dict):
        errs.append("config.saturation_shed must be a host-keyed map")
        shed = {}
    for host, pol in shed.items():
        if host not in hosts:
            errs.append(f"config.saturation_shed.{host}: host not in config.repo")
            continue
        if not isinstance(pol, dict):
            errs.append(f"config.saturation_shed.{host}: must be a map")
            continue
        if "enabled" in pol and not isinstance(pol["enabled"], bool):
            errs.append(f"config.saturation_shed.{host}: enabled must be a bool")
        for key in ("load_per_core_enter", "load_per_core_exit"):
            try:
                float(pol.get(key, 0))
            except (TypeError, ValueError):
                errs.append(f"config.saturation_shed.{host}: {key} must be numeric")
        for key in ("enter_samples", "exit_samples"):
            try:
                if int(pol.get(key, 0)) < 1:
                    raise ValueError
            except (TypeError, ValueError):
                errs.append(f"config.saturation_shed.{host}: {key} must be a positive int")
        if pol.get("enabled") and not pol.get("flag_path"):
            errs.append(f"config.saturation_shed.{host}: enabled policy needs flag_path")
        ex = pol.get("exempt_jobs", [])
        if ex is not None and not (
            isinstance(ex, list) and all(isinstance(x, str) for x in ex)
        ):
            errs.append(f"config.saturation_shed.{host}: exempt_jobs must be a list of job ids")
    job_ids = {j.get("id") for j in man.get("jobs", [])}
    for host, pol in shed.items():
        if isinstance(pol, dict):
            for jid in pol.get("exempt_jobs") or []:
                if jid not in job_ids:
                    errs.append(f"config.saturation_shed.{host}: unknown exempt job {jid}")
    for j in man.get("jobs", []):
        jid = j.get("id", "?")
        for f in ("id", "name", "host", "dispatch", "exec"):
            if f not in j:
                errs.append(f"{jid}: missing {f}")
        if "exec" in j and not all(
            isinstance(e, str) and e.strip() for e in job_execs(j)
        ):
            errs.append(f"{jid}: exec must be a non-empty string or list of strings")
        if j.get("host") not in hosts:
            errs.append(f"{jid}: host {j.get('host')!r} not in config.repo")
        if j.get("dispatch") not in ("systemd", "dispatcher"):
            errs.append(f"{jid}: dispatch must be systemd|dispatcher")
        if "critical" in j and not isinstance(j["critical"], bool):
            errs.append(f"{jid}: critical must be a bool")
        if j.get("critical") and j.get("dispatch") != "dispatcher":
            errs.append(f"{jid}: critical only applies to dispatch: dispatcher")
        if j.get("dispatch") == "dispatcher":
            if "every" not in j:
                errs.append(f"{jid}: dispatcher jobs need every: (no on_calendar)")
            elif dur_s(j["every"]) < tick:
                errs.append(
                    f"{jid}: every={j['every']} < dispatcher tick {tick}s — use dispatch: systemd"
                )
        if j.get("dispatch") == "systemd" and "on_calendar" not in j and "every" not in j:
            errs.append(f"{jid}: systemd jobs need on_calendar: or every:")
        if "saturation_shed" in j and not isinstance(j["saturation_shed"], bool):
            errs.append(f"{jid}: saturation_shed must be a bool when present")
        if j.get("dispatch") == "systemd":
            # job-run-metadata-unified-sink contract: every systemd job
            # must declare emit intent — true wires the ExecStopPost
            # job-emit hook, false is the explicit opt-out. An absent
            # key silently bypassed the job-runs/MDDB emit path once
            # already (2026-12-05 superseded-branch-audit entries).
            # dispatch:dispatcher jobs are exempt — they run under
            # job-dispatcher.py, which has no ExecStopPost hook.
            if "emit_run" not in j:
                errs.append(
                    f"{jid}: systemd jobs must declare emit_run "
                    "(true, or false to opt out of the job-runs emit contract)")
            elif not isinstance(j["emit_run"], bool):
                errs.append(f"{jid}: emit_run must be a bool")
            elif j["emit_run"] is False and j.get("emit_metrics"):
                # render_service wires ExecStopPost on emit_metrics too —
                # the job would still emit, so the opt-out is a lie.
                errs.append(
                    f"{jid}: emit_run: false contradicts emit_metrics — "
                    "metrics lift requires the run envelope")
        sli, slb = j.get("start_limit_interval"), j.get("start_limit_burst")
        if (sli is None) != (slb is None):
            errs.append(f"{jid}: start_limit_interval and start_limit_burst must be set together")
        if sli is not None:
            try:
                dur_s(sli)
                int(slb)
            except (ValueError, TypeError):
                errs.append(f"{jid}: bad start_limit values {sli!r}/{slb!r}")
    # uniqueness: an id may repeat only for fleet-shared jobs, and never
    # twice on the same host. Catches merge-resurrected stale copies of
    # singleton jobs (OPS-2274, OPS-2367) before they double-schedule.
    from collections import Counter
    pairs = Counter((j.get("id"), j.get("host")) for j in man.get("jobs", []))
    for (jid, host), n in pairs.items():
        if n > 1:
            errs.append(f"{jid}@{host}: declared {n}x — duplicate entries")
    idc = Counter(j.get("id") for j in man.get("jobs", []))
    for jid, n in idc.items():
        if n > 1 and jid not in FLEET_SHARED_IDS:
            hosts = sorted({j.get("host") for j in man.get("jobs", [])
                            if j.get("id") == jid})
            errs.append(
                f"{jid}: declared on multiple hosts {hosts} — dedup to the "
                "canonical host, or add to FLEET_SHARED_IDS if per-host "
                "declarations are intended")
    return errs


def esc(v: str) -> str:
    # Escape only bare '%' — keep real systemd specifiers (%h, %u, ...) intact.
    return re.sub(r"%(?![a-zA-Z])", "%%", v)


def render_service(j, man):
    cfg = man["config"]
    lines = [
        "[Unit]",
        f"Description={j['name']} (job:{j['id']}, rendered from ssot.jobs.yml — do not edit)",
    ]
    if j.get("on_failure"):
        lines.append(f"OnFailure={esc(j['on_failure'])}")
    # start_limit_interval/start_limit_burst -> StartLimitIntervalSec/
    # StartLimitBurst in [Unit]: rate-limits ALL start attempts (timer AND
    # manual `systemctl start`), so a flapping trigger can't crash-loop or
    # self-extend a oneshot sweep (2026-12-06 embed-probe reindex DoS).
    if j.get("start_limit_interval") is not None:
        lines.append(f"StartLimitIntervalSec={systemd_dur(j['start_limit_interval'])}")
        lines.append(f"StartLimitBurst={int(j['start_limit_burst'])}")
    # Saturation shedding (OPS-3744): a host-local watchdog owns the flag;
    # the renderer only wires the start predicate. While the flag exists,
    # non-exempt timer starts skip cleanly instead of adding batch work to
    # an already saturated host. Exemptions are host policy because they
    # are control-plane/datastore protectors, not ordinary batch work.
    shed = (cfg.get("saturation_shed") or {}).get(j.get("host")) or {}
    if shed.get("enabled") and j.get("saturation_shed", True) \
            and j.get("id") not in set(shed.get("exempt_jobs") or []):
        lines.append(f"ConditionPathExists={esc('!' + str(shed['flag_path']))}")
    # condition_path: string or list — unit is skipped (not failed) when
    # absent; for jobs whose ExecStart lands via a not-yet-merged branch.
    cp = j.get("condition_path")
    for p in ([cp] if isinstance(cp, str) else (cp or [])):
        lines.append(f"ConditionPathExists={esc(p)}")
    for f in ("after", "wants"):
        v = j.get(f)
        if v:
            vals = v if isinstance(v, list) else str(v).split()
            lines.append(f"{f.capitalize()}={' '.join(esc(x) for x in vals)}")
    lines += [
        "",
        "[Service]",
        "Type=oneshot",
        # timeout: infinity preserves hand units that set no
        # TimeoutStartSec (user-manager default = infinity) — earlier
        # batches capped these at catalog standards; verbatim wins.
        "TimeoutStartSec=" + (
            "infinity"
            if str(j.get("timeout", "5m")).strip() == "infinity"
            else str(dur_s(j.get("timeout", "5m")))
        ),
    ]
    if j.get("nice") is not None:
        lines.append(f"Nice={j['nice']}")
    if j.get("exec_condition"):
        lines.append(f"ExecCondition={esc(j['exec_condition'])}")
    # podman stale-name preclean — parity with job-dispatcher.run_job: a
    # timeout-killed `podman run` can orphan the named container and every
    # later run then exits 125 on the name conflict (OPS-0531). The '-'
    # prefix makes the rm best-effort (absent container is fine).
    names = [
        n for e in job_execs(j) if "podman" in e
        for n in re.findall(r"--name[ =]([\w.:-]+)", e)
    ]
    lines += [f"ExecStartPre=-/usr/bin/podman rm -f {n}" for n in names]
    # Later ExecStart lines run only if the previous ones succeeded —
    # chain steps in dependency order.
    lines += [f"ExecStart={esc(e)}" for e in job_execs(j)]
    # job-run emit (job-run-metadata-unified-sink): opt-in per job —
    # emit_run: true wires the ExecStopPost envelope (rc, duration, unit
    # result -> job-runs.jsonl + MDDB job-runs); emit_metrics: [...] also
    # lifts named keys from the job's emit_metrics_from/latest.json.
    # '-' prefix: emit is best-effort and can never fail the job.
    if j.get("emit_run") or j.get("emit_metrics"):
        repo = man["config"]["repo"].get(j.get("host"), "%h/CascadeProjects/chaba")
        emit = (f"{repo}/scripts/ops/job-emit.py --job {j['id']} "
                f"--host {j.get('host')} --unit %n")
        lines.append(f"ExecStopPost=-/usr/bin/python3 {esc(emit)}")
    cwd = j.get("cwd")
    if cwd:
        lines.append(f"WorkingDirectory={cwd}")
    ef = j.get("env_file")
    for f in (ef if isinstance(ef, list) else [ef] if ef else []):
        lines.append(f"EnvironmentFile={esc(f)}")
    for k, v in (j.get("env") or {}).items():
        lines.append(f'Environment="{k}={v}"')
    return "\n".join(lines) + "\n"


def render_timer(j):
    lines = [
        "[Unit]",
        f"Description={j['name']} (job:{j['id']}, rendered from ssot.jobs.yml — do not edit)",
        "",
        "[Timer]",
    ]
    oc = j.get("on_calendar")
    if oc:
        # str or list[str] — repeated OnCalendar= lines are OR'd by
        # systemd (e.g. 6 fixed intraday capture times in one job).
        for cal in ([oc] if isinstance(oc, str) else list(oc)):
            lines.append(f"OnCalendar={cal}")
        # Herd control (2026-12-08): every calendar job elapses on the same
        # wall-clock boundary fleet-wide — :00/:15/:30/:45 stacks and the
        # 06:45 daily-report pileup all land simultaneously, so host load
        # swings in synchronized bursts. RandomizedDelaySec spreads each
        # elapse by 0..N. Default 5min for on_calendar jobs (batch
        # workloads — a few minutes of slip is harmless); jitter: 0 or
        # false disables, jitter: <dur> overrides. every:-cadence jobs
        # (OnUnitActiveSec) are untouched — sub-hourly timers don't herd.
        try:
            jit_s = dur_s(j.get("jitter", "5min"))
        except (ValueError, TypeError):
            jit_s = 0
        if jit_s > 0:
            lines.append(f"RandomizedDelaySec={systemd_dur(j.get('jitter', '5min'))}")
    else:
        lines += ["OnBootSec=1min", f"OnUnitActiveSec={systemd_dur(j['every'])}"]
    if j.get("persistent"):
        lines.append("Persistent=true")
    lines += ["", "[Install]", "WantedBy=timers.target"]
    return "\n".join(lines) + "\n"


def render_dispatcher_units(host, man):
    repo = man["config"]["repo"][host]
    tick = systemd_dur(man["config"].get("dispatcher_tick", "1min"))
    # The service must out-live the slowest dispatcher job plus sequential
    # pileup slack — a hardcoded 55s killed the tick mid-run when a 120s
    # podman job (yomi-update-active) was still running (2026-10-10).
    longest = max(
        (dur_s(j.get("timeout", "60"))
         for j in man["jobs"]
         if j["host"] == host and j["dispatch"] == "dispatcher"
         and j.get("enabled", True)),
        default=60)
    start_cap = max(55, longest * 2 + 60)
    svc = (
        "[Unit]\n"
        "Description=Chaba job dispatcher (runs dispatch:dispatcher jobs from ssot.jobs.yml)\n\n"
        f"[Service]\nType=oneshot\nTimeoutStartSec={start_cap}\n"
        f"ExecStart=/usr/bin/python3 {repo}/scripts/job-dispatcher.py --host {host}\n"
    )
    tim = (
        "[Unit]\n"
        "Description=Chaba job dispatcher tick\n\n"
        "[Timer]\nOnBootSec=1min\n"
        f"OnUnitActiveSec={tick}\nPersistent=true\n\n"
        "[Install]\nWantedBy=timers.target\n"
    )
    return {"chaba-jobs.service": svc, "chaba-jobs.timer": tim}


def timer_units(units):
    """Unit names `--install` must enable — full .timer names, never bare
    ids (a bare name resolves to .service under systemctl)."""
    return sorted(n for n in units if n.endswith(".timer"))


AUDIT_SSOT = REPO / "docs/ssot/infrastructure/ssot.audit.hosts.yml"


def audit_host_key(host: str) -> str:
    """ssot.jobs.yml host id -> ssot.audit.hosts.yml hosts: key.
    The two manifests disagree on separators for the workstation pair
    (tony_dell -> tony-dell, tony_omen -> tony-omen); every other key is
    identical."""
    return host.replace("_", "-")


def _expected_entry(name: str, typ: str, job_id: str) -> dict:
    return {
        "name": name,
        "type": typ,
        "scope": "user",
        "expected_state": "active",
        "critical": False,
        "note": f"derived from ssot.jobs.yml job {job_id}",
    }


def job_expected_services(man, host: str) -> list:
    """expected_services entries derived from ssot.jobs.yml for one host.

    Rendered units are user-scope: <id>.timer must be active; <id>.service
    is a oneshot whose contract (per audit-hosts.py) is 'unit file exists,
    not masked', not 'running'. Hosts with >=1 enabled dispatch:dispatcher
    job get the chaba-jobs meta-units. enabled:false jobs render nothing
    and expect nothing — stale units left behind surface as ordinary
    unexpected-unit drift."""
    out = []
    has_dispatcher = False
    for j in man["jobs"]:
        if j["host"] != host or not j.get("enabled", True):
            continue
        jid = j["id"]
        if j["dispatch"] == "systemd":
            out.append(_expected_entry(f"{jid}.timer", "timer", jid))
            out.append(_expected_entry(f"{jid}.service", "oneshot", jid))
        elif j["dispatch"] == "dispatcher":
            has_dispatcher = True
    if has_dispatcher:
        out.append(_expected_entry("chaba-jobs.timer", "timer", "dispatcher"))
        out.append(_expected_entry("chaba-jobs.service", "oneshot", "dispatcher"))
    return out


def merge_expected_services(audit_ssot: dict, man) -> dict:
    """Merge job-derived expected_services into an ssot.audit.hosts.yml
    document (mutated in place, also returned for convenience).

    Hand-declared entries win on name collision — they carry the notes,
    critical flags and expected_state overrides a generated entry cannot
    know. Generated entries only fill names nobody declared. Hosts in
    ssot.jobs.yml with no audit block are skipped (nothing to merge
    into); hosts with hand entries but no jobs are untouched."""
    hosts = audit_ssot.get("hosts") or {}
    for jhost in (man.get("config") or {}).get("repo") or {}:
        blk = hosts.get(audit_host_key(jhost))
        if blk is None:
            continue
        gen = job_expected_services(man, jhost)
        if not gen:
            continue
        hand = blk.get("expected_services") or []
        hand_names = {e.get("name") for e in hand if isinstance(e, dict)}
        blk["expected_services"] = hand + [
            g for g in gen if g["name"] not in hand_names]
    return audit_ssot


def render_host(man, host, ids=None):
    out = {}
    for j in man["jobs"]:
        if j["host"] != host or not j.get("enabled", True):
            continue
        if ids is not None and j["id"] not in ids:
            continue
        if j["dispatch"] == "systemd":
            out[f"{j['id']}.service"] = render_service(j, man)
            out[f"{j['id']}.timer"] = render_timer(j)
    # dispatcher meta-units are not per-job selectable; a --ids install must
    # leave chaba-jobs.timer untouched either way (OPS-0790 rollout keeps it
    # active until every migrated job is verified).
    if ids is None and any(
        j["host"] == host and j["dispatch"] == "dispatcher" and j.get("enabled", True)
        for j in man["jobs"]
    ):
        out.update(render_dispatcher_units(host, man))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--install", action="store_true")
    ap.add_argument("--fail-on-noop", action="store_true",
                    help="with --install: exit non-zero when no unit file "
                         "changed (a rollout that was meant to land code)")
    ap.add_argument("--ids",
                    help="comma-separated job ids — render/install only these "
                         "jobs' unit pairs (dispatcher meta-units excluded)")
    ap.add_argument("--manifest", default=str(MANIFEST))
    ap.add_argument("--merge-expected-services", action="store_true",
                    help="write ssot.audit.hosts.yml with job-derived "
                         "expected_services merged in (AUD-1673) — the "
                         "consumers' view of 'declared' without hand-"
                         "editing the audit census")
    ap.add_argument("--audit", default=str(AUDIT_SSOT),
                    help="ssot.audit.hosts.yml path for "
                         "--merge-expected-services")
    ap.add_argument("--out", default=None,
                    help="output path for --merge-expected-services — "
                         "REQUIRED by that mode: the merged doc is a "
                         "consumer view, never written back over the "
                         "commented census (yaml round-trip strips "
                         "every comment)")
    args = ap.parse_args()
    if args.merge_expected_services and not args.out:
        ap.error("--merge-expected-services requires --out")

    man = load_manifest(args.manifest)
    errs = validate(man)
    if errs:
        for e in errs:
            print(f"ERR {e}")
        return 2
    if args.check:
        print(f"OK {len(man['jobs'])} jobs, {len(man['config']['repo'])} hosts")
        return 0

    if args.merge_expected_services:
        audit_path = Path(args.audit)
        if not audit_path.exists():
            print(f"ERR audit SSOT not found: {audit_path}")
            return 2
        doc = yaml.safe_load(audit_path.read_text()) or {}
        merge_expected_services(doc, man)
        out = Path(args.out)
        out.write_text(yaml.safe_dump(doc, sort_keys=False,
                                      allow_unicode=True))
        n = sum(len((doc.get("hosts") or {}).get(k, {})
                    .get("expected_services") or [])
                for k in doc.get("hosts") or {})
        print(f"wrote {out} ({n} expected_services entries)")
        return 0

    ids = None
    if args.ids:
        ids = {s.strip() for s in args.ids.split(",") if s.strip()}
        known = {j["id"] for j in man["jobs"]}
        bad = sorted(ids - known)
        if bad:
            print(f"ERR unknown job ids: {', '.join(bad)}")
            return 2

    if args.install and not args.host:
        ap.error("--install requires --host <key> — a bare install renders "
                 "every host's units into the local systemd dir and foreign "
                 "timers fire (OPS-1938). Use --host <key> --install.")

    hosts = [args.host] if args.host else list(man["config"]["repo"])
    rc = 0
    for host in hosts:
        units = render_host(man, host, ids)
        if not units:
            if ids:
                print(f"{host}: no units match --ids")
            continue
        dest = (
            Path.home() / ".config/systemd/user"
            if args.install
            else REPO / man["config"]["generated_dir"] / host
        )
        dest.mkdir(parents=True, exist_ok=True)
        wrote = []
        for name, body in units.items():
            p = dest / name
            if p.exists() and p.read_text() == body:
                continue
            p.write_text(body)
            wrote.append(name)
            print(f"wrote {p}")
        if args.install:
            # Prove the code landed: read back every installed unit and
            # compare its bytes to what the renderer produced. A silent
            # no-op (wrong dest, read-only mount, stale file) must not be
            # reported as a successful install.
            identity_ok = True
            for name, body in units.items():
                p = dest / name
                try:
                    have = p.read_text()
                except OSError as e:
                    print(f"FAIL: installed {name} unreadable: {e}")
                    identity_ok = False
                    continue
                if have != body:
                    print(f"FAIL: installed {name} does not match render "
                          f"({len(have)} bytes on host vs {len(body)} "
                          "rendered) — install did not land")
                    identity_ok = False
            if not identity_ok:
                rc = 1
            subprocess.run(["systemctl", "--user", "daemon-reload"], check=False)
            # keep the .timer suffix — a bare name resolves to .service and
            # `enable --now` would run/enable the service, never the timer.
            timers = timer_units(units)
            if timers:
                r = subprocess.run(
                    ["systemctl", "--user", "enable", "--now", *timers]
                )
                rc = rc or r.returncode
            # Re-arm monotonic-wedged timers (card
            # elapsed-timer-blind-spot-onunitactivesec, 2026-12-24):
            # enable --now is a no-op on an already-active timer, so an
            # active(elapsed) OnUnitActiveSec timer stays Trigger:n/a
            # forever after a re-render + daemon-reload. `restart`
            # recomputes the elapse and fires once immediately — the
            # correct catch-up. Restarting a .timer never disturbs its
            # .service, so no running-job guard is needed here.
            # A monotonic elapse only counts when still in the future —
            # <= CLOCK_MONOTONIC now is past-due (wedged) even when
            # nonzero. (suspend-excluded clock — /proc/uptime overstates
            # it on laptops.)
            try:
                import time as _time
                mono_now_us = int(
                    _time.clock_gettime(_time.CLOCK_MONOTONIC) * 1e6)
            except Exception:
                mono_now_us = 0
            for t in timers:
                r = subprocess.run(
                    ["systemctl", "--user", "show", t,
                     "-p", "ActiveState", "-p", "UnitFileState",
                     "-p", "NextElapseUSecRealtime",
                     "-p", "NextElapseUSecMonotonic"],
                    capture_output=True, text=True)
                kv = dict(l.split("=", 1) for l in r.stdout.splitlines()
                          if "=" in l)
                if kv.get("ActiveState") != "active" \
                        or kv.get("UnitFileState") != "enabled":
                    continue
                rt = kv.get("NextElapseUSecRealtime") or ""
                if rt not in ("", "0", "infinity", "n/a"):
                    continue
                mn = show_mono_us(kv.get("NextElapseUSecMonotonic"))
                if mn and (not mono_now_us or mn > mono_now_us):
                    continue
                print(f"re-arm wedged timer {t}")
                rr = subprocess.run(
                    ["systemctl", "--user", "restart", t])
                rc = rc or rr.returncode
            if args.fail_on_noop and not wrote:
                print(f"no-op install on {host}: all {len(units)} units "
                      "already current — exiting non-zero")
                rc = 1
            print(json.dumps({
                "host": host, "units": sorted(units), "timers": timers,
                "wrote": sorted(wrote),
                "identity": "verified" if identity_ok else "MISMATCH",
            }))
    return rc


if __name__ == "__main__":
    sys.exit(main())

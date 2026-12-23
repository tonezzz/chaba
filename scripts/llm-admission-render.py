#!/usr/bin/env python3
"""llm-admission-render — render ssot.llm-admission.yml -> shim deploy plan.

Reads docs/ssot/infrastructure/ssot.llm-admission.yml (the llm-admission
control plane: every gated local-ollama upstream, its listen addr,
upstream URL, probe type and gate thresholds) and emits the desired
deploy plan for llm-admission-shim.service as JSON:

  - the systemd drop-in ([Service] EnvironmentFile + scalar env)
  - the env file carrying LLM_ADM_UPSTREAMS (JSON — lives in an
    EnvironmentFile so quoting can never corrupt it)
  - the unit file source path + destination

The ansible playbook playbooks/llm-admission-converge.yml consumes this
via `lookup('pipe', ...)` — same renderer->playbook pattern as
scripts/embed-pool-render.py / scripts/systemd-governance.py, so the plan
is unit-testable outside ansible.

Usage:
  llm-admission-render.py --host idc03   # JSON plan for the shim host
  llm-admission-render.py --check        # validate manifest (CI)

Plan shape ({} when the host is not the declared shim host):
  {"scope": "user", "unit": "llm-admission-shim.service",
   "dir": "<abs drop-in dir>",
   "dropin_path": "<abs drop-in file>", "dropin_content": "<body>",
   "env_path": "<abs env file>", "env_content": "<body>",
   "unit_src": "<repo-relative unit>", "unit_path": "<abs unit>",
   "legacy_dropin_paths": ["<abs path>", ...],
   "expected_listens": {"<name>": "<listen>", ...},
   "restart_unit": "llm-admission-shim.service"}
"""
import argparse
import json
import sys
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
SSOT = REPO / "docs/ssot/infrastructure/ssot.llm-admission.yml"

GATE_KEYS = ("max_load_per_core", "max_resident_models",
             "min_mem_avail_mb", "min_disk_free_gb", "max_temp_c")
UPSTREAM_KEYS = ("name", "listen", "upstream", "probe",
                 "deny_file") + GATE_KEYS

HEADER = (
    "# Managed by ansible playbooks/llm-admission-converge.yml — rendered\n"
    "# from docs/ssot/infrastructure/ssot.llm-admission.yml\n"
    "# (card llm-local-admission-shim). Do not edit on host.\n"
)


def load_ssot(path=SSOT):
    return yaml.safe_load(Path(path).read_text())


def enabled_hosts(doc):
    """Enabled upstreams in declared (file) order."""
    return [(name, cfg) for name, cfg in (doc.get("hosts") or {}).items()
            if isinstance(cfg, dict) and cfg.get("enabled")]


def upstream_entry(name, cfg):
    """Shim-facing JSON object for one enabled host."""
    u = {"name": name,
         "listen": str(cfg["listen"]),
         "upstream": str(cfg["upstream"]).rstrip("/"),
         "probe": cfg.get("probe") or "none",
         "enabled": True}
    for k in GATE_KEYS:
        if cfg.get(k) is not None:
            u[k] = cfg[k]
    if cfg.get("deny_file"):
        u["deny_file"] = cfg["deny_file"]
    return u


def upstreams_json(doc):
    return json.dumps([upstream_entry(n, c) for n, c in enabled_hosts(doc)],
                      separators=(",", ":"), sort_keys=True)


def render_dropin_content(doc):
    shim = doc.get("shim") or {}
    s = shim.get("defaults") or {}
    body = HEADER + "[Service]\n"
    body += f"EnvironmentFile=-{shim['env_file']}\n"
    for env, key, default in (
            ("LLM_ADM_CACHE_S", "cache_s", 5),
            ("LLM_ADM_PROBE_TIMEOUT_S", "probe_timeout_s", 4),
            ("LLM_ADM_UPSTREAM_TIMEOUT_S", "upstream_timeout_s", 130)):
        val = shim.get(key, default)
        body += f"Environment={env}={val}\n"
    return body


def render_env_content(doc):
    body = HEADER
    body += f"LLM_ADM_UPSTREAMS='{upstreams_json(doc)}'\n"
    return body


def render_plan(doc, ansible_host):
    """Deploy plan for the shim host; {} elsewhere."""
    shim = doc.get("shim") or {}
    if ansible_host != shim.get("host"):
        return {}
    unit = shim.get("unit", "llm-admission-shim.service")
    scope = shim.get("scope", "user")
    base = ("/etc/systemd/system" if scope == "system"
            else "/home/tony/.config/systemd/user")
    d = f"{base}/{unit}.d"
    dropin = shim.get("dropin", "zzzzzz-llm-admission-ssot.conf")
    legacy_dir = Path(d)
    return {
        "scope": scope,
        "unit": unit,
        "bind_ip": shim.get("bind_ip"),
        "dir": d,
        "dropin_path": f"{d}/{dropin}",
        "dropin_content": render_dropin_content(doc),
        "env_path": shim.get("env_file"),
        "env_content": render_env_content(doc),
        "unit_src": shim.get("unit_src"),
        "unit_path": f"{base}/{unit}",
        "legacy_dropin_paths": [
            str(legacy_dir / name)
            for name in (shim.get("legacy_dropins") or [])
        ],
        "expected_listens": {n: str(c["listen"])
                             for n, c in enabled_hosts(doc)},
        "restart_unit": unit,
    }


def _probe_ok(probe):
    if probe in (None, "", "none", "local"):
        return True
    return probe.startswith("ssh:") or probe.startswith("http:")


def validate(doc):
    errs = []
    shim = doc.get("shim") or {}
    for f in ("host", "bind_ip", "unit", "unit_src", "dropin_dir",
              "dropin", "env_file"):
        if not shim.get(f):
            errs.append(f"shim: missing {f}")
    if shim.get("dropin") and "/" in str(shim["dropin"]):
        errs.append("shim.dropin must be a filename")
    for name in (shim.get("legacy_dropins") or []):
        if "/" in str(name):
            errs.append(f"shim.legacy_dropins: {name!r} must be a filename")
    hosts = doc.get("hosts") or {}
    if not hosts:
        errs.append("no hosts declared")
    listens, upstreams_json_seen = {}, set()
    for name, cfg in hosts.items():
        if not isinstance(cfg, dict):
            errs.append(f"{name}: host entry must be a mapping")
            continue
        if not cfg.get("enabled"):
            continue
        for f in ("listen", "upstream", "probe"):
            if not cfg.get(f):
                errs.append(f"{name}: enabled host missing {f}")
        listen = str(cfg.get("listen") or "")
        if listen:
            if listen in listens:
                errs.append(f"{name}: listen {listen} duplicates "
                            f"{listens[listen]}")
            listens[listen] = name
            host, _, port = listen.rpartition(":")
            if not host or not port.isdigit():
                errs.append(f"{name}: listen {listen!r} not host:port")
        up = str(cfg.get("upstream") or "")
        if up and up in upstreams_json_seen:
            errs.append(f"{name}: upstream {up} duplicates an earlier entry")
        if up:
            upstreams_json_seen.add(up)
            if not (up.startswith("http://") or up.startswith("https://")):
                errs.append(f"{name}: upstream {up!r} not http(s)")
        if not _probe_ok(cfg.get("probe")):
            errs.append(f"{name}: probe {cfg.get('probe')!r} must be "
                        "local|none|ssh:<host>|http:<url>")
    # env-file JSON must survive systemd single-quoting verbatim
    if "'" in upstreams_json(doc):
        errs.append("rendered LLM_ADM_UPSTREAMS contains a single quote — "
                    "EnvironmentFile would corrupt it")
    return errs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", help="ansible inventory hostname")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--ssot", default=str(SSOT))
    args = ap.parse_args()

    doc = load_ssot(args.ssot)

    if args.check:
        errs = validate(doc)
        if errs:
            for e in errs:
                print(f"ERR {e}")
            return 2
        n = len(enabled_hosts(doc))
        print(f"OK shim={((doc.get('shim') or {}).get('host'))} "
              f"upstreams={n} hosts={len(doc.get('hosts') or {})}")
        return 0

    if args.host:
        print(json.dumps(render_plan(doc, args.host)))
        return 0

    ap.error("need --host or --check")


if __name__ == "__main__":
    sys.exit(main())

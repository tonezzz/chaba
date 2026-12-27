#!/usr/bin/env python3
"""embed-pool-render — render ssot.embed-pool.yml -> embed-pool-shim drop-in plan.

Reads docs/ssot/infrastructure/ssot.embed-pool.yml (the embed-pool control
plane: every embed-capable host, its role primary|overflow, enabled flag)
and emits the desired systemd drop-in for embed-pool-shim.service as JSON.

The ansible playbook playbooks/embed-pool-converge.yml consumes this via
`lookup('pipe', ...)` — this script is the single renderer so the plan is
unit-testable outside ansible (same pattern as systemd-governance.py /
render-jobs.py).

Usage:
  embed-pool-render.py --host idc03   # JSON plan for the shim host
  embed-pool-render.py --check        # validate manifest (CI)

Plan shape ({} when the host is not the declared shim host):
  {"scope": "user", "unit": "embed-pool-shim.service",
   "dir": "<abs drop-in dir>", "path": "<abs drop-in file>",
   "content": "<file body>",
   "legacy_dropin_paths": ["<abs path>", ...],
   "restart_unit": "embed-pool-shim.service"}
"""
import argparse
import json
import sys
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
SSOT = REPO / "docs/ssot/infrastructure/ssot.embed-pool.yml"

ROLES = ("primary", "overflow")

HEADER = (
    "# Managed by ansible playbooks/embed-pool-converge.yml — rendered\n"
    "# from docs/ssot/infrastructure/ssot.embed-pool.yml\n"
    "# (card embed-pool-control-plane). Do not edit on host.\n"
)


def load_ssot(path=SSOT):
    return yaml.safe_load(Path(path).read_text())


def _upstream_url(host: str, cfg: dict) -> str:
    if cfg.get("upstream"):
        return cfg["upstream"].rstrip("/")
    return f"http://{cfg['tailnet_ip']}:{int(cfg['port'])}"


def pool_members(doc: dict):
    """Enabled hosts split by role, in declared (file) order."""
    primaries, overflows = [], []
    for name, cfg in (doc.get("hosts") or {}).items():
        if not cfg.get("enabled"):
            continue
        url = _upstream_url(name, cfg)
        (primaries if cfg.get("role") == "primary" else overflows).append(url)
    return primaries, overflows


def extra_defer_upstreams(doc: dict) -> list:
    """Non-host defer-tier upstreams (pool.extra_defer_upstreams) —
    e.g. the embed-nest-bridge, an ollama-shaped door that is not a
    fleet ollama host. Appended after the overflow hosts."""
    pool = doc.get("pool") or {}
    return [str(u).rstrip("/")
            for u in (pool.get("extra_defer_upstreams") or [])]


def render_content(doc: dict) -> str:
    pool = doc.get("pool") or {}
    primaries, overflows = pool_members(doc)
    overflows = overflows + extra_defer_upstreams(doc)
    body = HEADER + "[Service]\n"
    body += f"Environment=EMBED_POOL_UPSTREAMS={','.join(primaries)}\n"
    body += f"Environment=EMBED_POOL_DEFER_UPSTREAMS={','.join(overflows)}\n"
    if pool.get("timeout_s") is not None:
        body += f"Environment=EMBED_POOL_TIMEOUT_S={pool['timeout_s']}\n"
    if pool.get("defer_after_ms") is not None:
        body += f"Environment=EMBED_POOL_DEFER_AFTER_MS={pool['defer_after_ms']}\n"
    if pool.get("abort_losers") is not None:
        body += ("Environment=EMBED_POOL_ABORT_LOSERS="
                 f"{1 if pool['abort_losers'] else 0}\n")
    cap = pool.get("capacity") or {}
    if cap:
        # Phase 2 capacity weighting — only emitted when the manifest
        # declares the capacity plane; absent = shim runs unweighted.
        env = {
            "EMBED_POOL_CAPACITY_URL": cap.get("mddb_url"),
            "EMBED_POOL_CAPACITY_COLLECTION": cap.get("collection"),
            "EMBED_POOL_CAPACITY_TTL_S": cap.get("ttl_s"),
            "EMBED_POOL_CAPACITY_STALE_S": cap.get("stale_s"),
            "EMBED_POOL_CAPACITY_DEFER_MS": cap.get("defer_ms"),
            "EMBED_POOL_SAT_LOAD_CORE": cap.get("sat_load_core"),
            "EMBED_POOL_SAT_QUEUE_DEPTH": cap.get("sat_queue_depth"),
        }
        for k, v in env.items():
            if v is not None:
                body += f"Environment={k}={v}\n"
    return body


def render_plan(doc: dict, ansible_host: str) -> dict:
    """Drop-in plan for the shim host; {} elsewhere."""
    pool = doc.get("pool") or {}
    shim = pool.get("shim") or {}
    if ansible_host != shim.get("host"):
        return {}
    unit = shim.get("unit", "embed-pool-shim.service")
    scope = shim.get("scope", "user")
    base = ("/etc/systemd/system" if scope == "system"
            else "/home/tony/.config/systemd/user")
    d = f"{base}/{unit}.d"
    dropin = shim.get("dropin", "zzzzzz-embed-pool-ssot.conf")
    legacy_dir = Path(d)
    primaries, overflows = pool_members(doc)
    overflows = overflows + extra_defer_upstreams(doc)
    return {
        "scope": scope,
        "unit": unit,
        "listen": shim.get("listen"),
        "expected_upstreams": primaries,
        "expected_defer_upstreams": overflows,
        "dir": d,
        "path": f"{d}/{dropin}",
        "content": render_content(doc),
        "legacy_dropin_paths": [
            str(legacy_dir / name)
            for name in (pool.get("legacy_dropins") or [])
        ],
        "restart_unit": unit,
    }


def _has_model(cfg: dict, model_space: str) -> bool:
    return any(str(m).split(":")[0] == model_space
               for m in (cfg.get("models") or []))


def validate(doc: dict) -> list:
    errs = []
    pool = doc.get("pool") or {}
    shim = pool.get("shim") or {}
    for f in ("host", "listen", "unit", "dropin_dir", "dropin"):
        if not shim.get(f):
            errs.append(f"pool.shim: missing {f}")
    if not pool.get("model_space"):
        errs.append("pool: missing model_space")
    if shim.get("dropin") and "/" in str(shim["dropin"]):
        errs.append("pool.shim.dropin must be a filename")
    for name in (pool.get("legacy_dropins") or []):
        if "/" in str(name):
            errs.append(f"pool.legacy_dropins: {name!r} must be a filename")
    hosts = doc.get("hosts") or {}
    if not hosts:
        errs.append("no hosts declared")
    model_space = pool.get("model_space") or "bge-m3"
    seen_urls = {}
    for name, cfg in hosts.items():
        if not isinstance(cfg, dict):
            errs.append(f"{name}: host entry must be a mapping")
            continue
        if cfg.get("enabled"):
            for f in ("tailnet_ip", "port", "models", "gpu", "role"):
                if f not in cfg:
                    errs.append(f"{name}: enabled host missing {f}")
            if cfg.get("role") not in ROLES:
                errs.append(f"{name}: role must be one of {ROLES}")
            if not _has_model(cfg, model_space):
                errs.append(f"{name}: enabled but models[] lacks "
                            f"{model_space} — cannot serve the pool space")
        url = cfg.get("upstream") or (
            f"http://{cfg.get('tailnet_ip')}:{cfg.get('port')}"
            if cfg.get("tailnet_ip") and cfg.get("port") else None)
        if url:
            if url in seen_urls:
                errs.append(f"{name}: upstream {url} duplicates {seen_urls[url]}")
            seen_urls[url] = name
            if not url.startswith("http://") and not url.startswith("https://"):
                errs.append(f"{name}: upstream {url!r} not http(s)")
    for url in extra_defer_upstreams(doc):
        if not url.startswith("http://") and not url.startswith("https://"):
            errs.append(f"pool.extra_defer_upstreams: {url!r} not http(s)")
        elif url in seen_urls:
            errs.append(f"pool.extra_defer_upstreams: {url} duplicates "
                        f"host upstream {seen_urls[url]}")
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
        prim, ovf = pool_members(doc)
        print(f"OK shim={((doc.get('pool') or {}).get('shim') or {}).get('host')} "
              f"primaries={len(prim)} overflow={len(ovf)} "
              f"hosts={len(doc.get('hosts') or {})}")
        return 0

    if args.host:
        print(json.dumps(render_plan(doc, args.host)))
        return 0

    ap.error("need --host or --check")


if __name__ == "__main__":
    sys.exit(main())

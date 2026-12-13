#!/usr/bin/env python3
"""embed-pool-capacity-producer — publish per-host embed capacity to MDDB.

Phase 2 of the embed-pool control plane (card
embed-pool-capacity-aware-racing / MEM-1883, parent MEM-1881). One run per
enabled host in docs/ssot/infrastructure/ssot.embed-pool.yml measures the
local embed lane and publishes a small JSON record that embed-pool-shim
(idc03 :11436) reads to weight/deprioritize saturated upstreams:

  embed_ready    ollama answers /api/version AND the pool model_space
                 (bge-m3) is present in /api/tags
  load_per_core  5-minute load average / online CPUs
  queue_depth    ESTABLISHED TCP connections to the probe port — the
                 shim opens one connection per in-flight embed call, so
                 this is the effective queue at the upstream

Publish path follows the nest-mgr pattern: a plain MDDB /v1/add doc in
the `embed-pool-capacity` collection keyed by the ssot host name, with
the structured record as contentMd (JSON) plus scalar meta for search.
The shim refetches the collection every EMBED_POOL_CAPACITY_TTL_S and
treats docs older than EMBED_POOL_CAPACITY_STALE_S as unknown — a dead
producer degrades to today's first-200-wins behavior, never to a blind
spot.

The `--host` argument is the ssot.embed-pool.yml hosts: key. The
producer reads the manifest itself so `upstream` (the URL the shim
actually races — loopback shim/tunnel URLs for kk-mac/tony-dell) stays
the single source of truth; `--probe` overrides the local endpoint when
the pool-facing upstream is not directly probeable from the producer's
host (e.g. the kk-mac leg is produced ON idc03 against the
kkmac-admission-shim :11447 — the port the pool traffic actually
arrives on, which is also what queue_depth counts).

Usage:
  embed-pool-capacity-producer.py --host idc02
  embed-pool-capacity-producer.py --host kk-mac \
      --probe http://127.0.0.1:11447          # run on idc03
  embed-pool-capacity-producer.py --host tony-dell \
      --probe http://127.0.0.1:11434          # loopback-only ollama bind
  ... --dry-run                              # print record, no publish

Env:
  MDDB_URL        default http://100.102.134.91:11023/v1
  CAP_COLLECTION  default embed-pool-capacity
  CAP_TIMEOUT_S   per-probe HTTP timeout (default 4)
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SSOT = REPO / "docs/ssot/infrastructure/ssot.embed-pool.yml"

MDDB_URL = os.environ.get(
    "MDDB_URL", "http://100.102.134.91:11023/v1").rstrip("/")
COLLECTION = os.environ.get("CAP_COLLECTION", "embed-pool-capacity")
TIMEOUT_S = float(os.environ.get("CAP_TIMEOUT_S", "4"))
NET_TCP_PATHS = ("/proc/net/tcp", "/proc/net/tcp6")


def load_ssot(path: Path = SSOT) -> dict:
    import yaml
    return yaml.safe_load(Path(path).read_text())


def upstream_url(cfg: dict) -> str:
    """The URL embed-pool-shim races — mirrors embed-pool-render.py."""
    if cfg.get("upstream"):
        return str(cfg["upstream"]).rstrip("/")
    return f"http://{cfg['tailnet_ip']}:{int(cfg['port'])}"


def probe_candidates(cfg: dict, probe: str | None) -> list[str]:
    """Ordered local endpoints to try for readiness. Loopback first
    (works for 0.0.0.0 and loopback binds), then the tailnet bind for
    hosts whose ollama only listens on the tailnet address."""
    if probe:
        return [probe.rstrip("/")]
    port = int(cfg.get("port") or 11434)
    out = [f"http://127.0.0.1:{port}"]
    ip = cfg.get("tailnet_ip")
    if ip:
        out.append(f"http://{ip}:{port}")
    return out


def _get_json(url: str, timeout: float):
    req = urllib.request.Request(url)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read() or b"{}")


def probe_ollama(bases: list[str], model_space: str,
                 timeout: float = TIMEOUT_S) -> dict:
    """First candidate that answers /api/version wins; embed_ready also
    requires the pool model_space in /api/tags. Returns
    {ready, base, detail}."""
    last_err = "no probe candidates"
    for base in bases:
        try:
            _get_json(f"{base}/api/version", timeout)
        except Exception as exc:
            last_err = f"{base}: {exc}"
            continue
        try:
            tags = _get_json(f"{base}/api/tags", timeout)
            models = [str(m.get("name") or m.get("model") or "")
                      for m in (tags.get("models") or [])]
            has_model = any(m.split(":")[0] == model_space
                            for m in models if m)
            return {"ready": bool(has_model), "base": base,
                    "detail": f"version ok; models={models[:4]}; "
                              f"{model_space}={'yes' if has_model else 'no'}"}
        except Exception as exc:
            # ollama up but tags unreadable — not embed-ready proof.
            last_err = f"{base}: tags {exc}"
            continue
    return {"ready": False, "base": None, "detail": last_err}


def load_per_core() -> float:
    try:
        la = os.getloadavg()[1]  # 5-minute average — matches the
        n = os.cpu_count() or 1  # dispatch host-overload gate's window
        return round(la / n, 3)
    except Exception:
        try:
            p = Path("/proc/loadavg").read_text().split()
            return round(float(p[1]) / (os.cpu_count() or 1), 3)
        except Exception:
            return -1.0


def queue_depth(port: int) -> int:
    """ESTABLISHED sockets whose LOCAL port is `port` — i.e. inbound
    connections to the embed listener. The shim opens one HTTP
    connection per in-flight call and closes it after, so this counts
    live embed work (plus any health probes in flight — noise floor ~0).
    Reads /proc/net/tcp{,6} directly: no ss/netstat dependency."""
    want = f"{port:04X}"
    depth = 0
    for path in NET_TCP_PATHS:
        try:
            lines = Path(path).read_text().splitlines()[1:]
        except OSError:
            continue
        for ln in lines:
            f = ln.split()
            if len(f) < 4:
                continue
            local, state = f[1], f[3]
            if state != "01":          # 01 = ESTABLISHED
                continue
            if local.rsplit(":", 1)[-1].upper() == want:
                depth += 1
    return depth


def collect(host: str, doc: dict, args) -> dict:
    cfg = (doc.get("hosts") or {}).get(host)
    if not isinstance(cfg, dict):
        raise SystemExit(f"{host}: not a host in {SSOT}")
    model_space = ((doc.get("pool") or {}).get("model_space")
                   or "bge-m3")
    bases = probe_candidates(cfg, args.probe)
    probe = probe_ollama(bases, model_space, args.timeout)
    # Queue is counted on the port the pool traffic arrives on — the
    # probe URL's port (loopback shim/tunnel port for proxied legs).
    try:
        port = int(urllib.parse.urlsplit(probe["base"]).port
                   or cfg.get("port") or 11434)
    except Exception:
        port = int(cfg.get("port") or 11434)
    if args.port:
        port = args.port
    return {
        "host": host,
        "upstream": upstream_url(cfg),
        "embed_ready": bool(probe["ready"]),
        "load_per_core": load_per_core(),
        "queue_depth": queue_depth(port),
        "queue_port": port,
        "ollama": probe["base"],
        "detail": probe["detail"],
        "model_space": model_space,
        "ts": int(time.time()),
    }


def publish(record: dict, mddb: str, collection: str,
            timeout: float = 30) -> None:
    doc = {
        "collection": collection,
        "key": record["host"],
        "lang": "en",
        "contentMd": json.dumps(record, separators=(",", ":")) + "\n",
        "meta": {
            "host": [record["host"]],
            "kind": ["embed-capacity"],
            "upstream": [record["upstream"]],
            "embed_ready": ["true" if record["embed_ready"] else "false"],
            "load_per_core": [str(record["load_per_core"])],
            "queue_depth": [str(record["queue_depth"])],
            "generated_by": ["embed-pool-capacity-producer.py"],
        },
    }
    req = urllib.request.Request(
        f"{mddb}/add", data=json.dumps(doc).encode(),
        headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=timeout).read()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", required=True,
                    help="ssot.embed-pool.yml hosts: key")
    ap.add_argument("--ssot", default=str(SSOT))
    ap.add_argument("--probe", default=None,
                    help="override the local ollama endpoint "
                         "(e.g. http://127.0.0.1:11447 for kk-mac via "
                         "the idc03 admission shim)")
    ap.add_argument("--port", type=int, default=None,
                    help="override the port queue_depth counts")
    ap.add_argument("--mddb", default=MDDB_URL)
    ap.add_argument("--collection", default=COLLECTION)
    ap.add_argument("--timeout", type=float, default=TIMEOUT_S)
    ap.add_argument("--dry-run", action="store_true",
                    help="print the record; do not publish")
    args = ap.parse_args()

    doc = load_ssot(args.ssot)
    rec = collect(args.host, doc, args)
    if args.dry_run:
        print(json.dumps(rec, indent=2))
        return 0
    publish(rec, args.mddb, args.collection)
    print(json.dumps({"published": args.host,
                      "collection": args.collection,
                      "embed_ready": rec["embed_ready"],
                      "load_per_core": rec["load_per_core"],
                      "queue_depth": rec["queue_depth"]}))
    return 0


if __name__ == "__main__":
    sys.exit(main())

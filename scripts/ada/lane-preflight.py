#!/usr/bin/env python3
"""lane-preflight.py — pre-flight every Ada voice lane before a real test.

Verifies the paths a voice session actually depends on, per lane:
  1. GET  /api/health                  — service up
  2. GET  /api/memory/banks            — bank registry loaded ('trip' present?)
  3. POST /api/memory-bench mode=tool  — real ada_memory_search path incl. embed/vector leg
  4. POST /api/tools/call drive search — trip files reachable in Drive
  5. POST /api/tools/call kanban list  — board-api path alive
  6. GET  /api/speakers                — speaker profiles sane

Config: ~/.config/ada/preflight-lanes.json
  {"lanes": {"<name>": {"url": "https://…/apps/ha/ada-tony",
                       "key_file": "~/.config/secrets/tony-ha/keys.json",
                       "key_name": "chaba-phone"}},
   "mddb_health": "http://100.102.134.91:11023/health"}
key_file may be any JSON {name: {"key": …}} (the per-lane keys.json) or a
bare {"key": "…"} file; "key" literal also accepted (mode 0600 file).

Exit 1 when any check FAILs; WARN does not fail the run.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

DEFAULT_CONFIG = Path.home() / ".config/ada/preflight-lanes.json"
TIMEOUT = 30


def _req(method: str, url: str, key: str | None = None,
         body: dict | None = None, device: str | None = None
         ) -> tuple[int, dict | str]:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if key:
        req.add_header("X-API-Key", key)
    if device:
        req.add_header("X-Device-Id", device)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            raw = r.read().decode()
            try:
                return r.status, json.loads(raw)
            except ValueError:
                return r.status, raw[:400]
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()[:400]
    except Exception as e:
        return 0, f"{type(e).__name__}: {e}"


def _load_env(spec: dict) -> str | None:
    path = Path(spec.get("env_file", "")).expanduser()
    name = spec.get("env_name", "")
    try:
        for line in path.read_text().splitlines():
            if line.startswith(name + "="):
                return line.split("=", 1)[1].strip().strip("\"'")
    except Exception as e:
        print(f"  !! env_file {path}: {e}")
    return None


def _load_key(spec: dict) -> str | None:
    if spec.get("key"):
        return spec["key"]
    path = Path(spec.get("key_file", "")).expanduser()
    name = spec.get("key_name")
    try:
        data = json.loads(path.read_text())
    except Exception as e:
        print(f"  !! key_file {path}: {e}")
        return None
    if name:
        entry = data.get(name)
        return entry.get("key") if isinstance(entry, dict) else entry
    if isinstance(data, dict) and "key" in data:
        return data["key"]
    return None


def check(name: str, ok: bool, detail: str = "", warn: bool = False) -> bool:
    tag = "WARN" if warn and not ok else ("PASS" if ok else "FAIL")
    print(f"  [{tag}] {name}" + (f" — {detail}" if detail else ""))
    return ok or warn


def preflight_lane(lane: str, spec: dict) -> bool:
    base = spec["url"].rstrip("/")
    key = _load_key(spec)
    device = spec.get("device_id") or spec.get("key_name")
    print(f"== {lane}  {base}")
    if not key:
        return check("api key", False, "unresolved")

    ok = True
    code, body = _req("GET", f"{base}/api/health", device=device)
    ok &= check("health", code == 200 and isinstance(body, dict),
                f"HTTP {code}")

    code, body = _req("GET", f"{base}/api/memory/banks", key, device=device)
    banks = (body or {}).get("banks") if isinstance(body, dict) else None
    if banks is None and isinstance(body, dict):
        banks = body  # shape varies — accept either
    trip = None
    if isinstance(banks, dict):
        trip = banks.get("trip")
    ok &= check("memory banks + 'trip'", code == 200 and trip is not None,
                f"HTTP {code}, banks={len(banks) if isinstance(banks, dict) else '?'}",
                warn=code == 200 and trip is None)

    t0 = time.monotonic()
    # bank='all' exercises the embed/vector leg — the failure mode that
    # actually broke (embed-pool wedge 2026-12-23). A named bank like
    # 'trip' is identity-gated and REST callers resolve to the anonymous
    # bank set, so bank availability is verified via /api/memory/banks.
    code, body = _req("POST", f"{base}/api/memory-bench", key,
                      {"query": "cape town trip", "mode": "tool",
                       "bank": "all", "limit": 3}, device=device)
    ms = round((time.monotonic() - t0) * 1000)
    out = (body or {}).get("output") if isinstance(body, dict) else None
    degraded = bool(isinstance(out, dict) and (out.get("degraded")
                                               or out.get("ok") is False))
    hits = len(out.get("hits") or []) if isinstance(out, dict) else 0
    ok &= check("memory_search(all)", code == 200 and not degraded,
                f"{ms}ms hits={hits} degraded={degraded}",
                warn=(code in (404, 405)))

    # Drive/doc-archive is owner-tier identity-gated — REST callers get
    # the anonymous bank set and are denied by design. Verify the backend
    # path Ada uses directly against doc-archive instead (WARN the Ada
    # call for information only).
    code, body = _req("POST", f"{base}/api/tools/call", key,
                      {"tool": "drive",
                       "args": {"action": "search", "query": "cape town",
                                "limit": 3}}, device=device)
    status = (body or {}).get("status") if isinstance(body, dict) else "?"
    check("drive search (ada, info)", status == "ok",
          f"status={status} — denied-by-design on REST identity", warn=True)

    code, body = _req("POST", f"{base}/api/tools/call", key,
                      {"tool": "kanban",
                       "args": {"action": "list", "limit": 3}},
                      device=device)
    ok &= check("kanban list", code == 200
                and (body or {}).get("status") in ("ok", None)
                if isinstance(body, dict) else code == 200,
                f"HTTP {code}")

    code, body = _req("GET", f"{base}/api/speakers", key, device=device)
    speakers = (body or {}).get("speakers") if isinstance(body, dict) else None
    names = [s.get("name") for s in speakers] if isinstance(speakers, list) \
        else []
    ok &= check("speakers", code == 200,
                f"{names}", warn=code == 200 and "tony" not in names)
    return ok


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--config", default=str(DEFAULT_CONFIG))
    ap.add_argument("--lane", action="append",
                    help="only these lanes (default: all)")
    args = ap.parse_args()

    cfg = json.loads(Path(args.config).expanduser().read_text())
    lanes = cfg.get("lanes") or {}
    if args.lane:
        lanes = {k: v for k, v in lanes.items() if k in args.lane}

    failures = 0
    for name, spec in lanes.items():
        try:
            if not preflight_lane(name, spec):
                failures += 1
        except Exception as e:
            print(f"== {name}\n  [FAIL] exception: {e}")
            failures += 1

    da = cfg.get("doc_archive")
    if da:
        da_key = _load_env(da) if da.get("env_file") else da.get("key")
        code, body = _req(
            "GET",
            f"{da['url'].rstrip('/')}/v1/drive/search"
            f"?q=cape%20town&limit=3",
            da_key)
        files = (body or {}).get("files") if isinstance(body, dict) else None
        check("doc-archive drive(cape)", code == 200 and bool(files),
              f"HTTP {code} files={len(files or [])}")
        if not (code == 200 and files):
            failures += 1

    mddb = cfg.get("mddb_health")
    if mddb:
        code, body = _req("GET", mddb)
        if not check("mddb health", code == 200, f"HTTP {code}"):
            failures += 1

    print(f"\n{'ALL GREEN' if failures == 0 else f'{failures} lane(s) FAILED'}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

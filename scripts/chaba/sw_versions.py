#!/usr/bin/env python3
"""sw_versions.py — shared software-version manifest/resolver (OPS-3049).

Single source of truth: docs/ssot/infrastructure/ssot.software-versions.yml.
Used by:

  * scripts/chaba/fleet-status.py      — @@SW@@ warn reasons (live probe)
  * scripts/chaba/tool-versions-report.py — snapshot -> reports + MDDB
  * ansible/playbooks/software-update.yml — `--resolve` prints the latest
    version map the umbrella playbook feeds to per-tool actuators

Latest sources today: `npm` (npm view <pkg> version + `time` for soak) and
`self` (vendor self-update — no upstream probe; never flags outdated).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
MANIFEST_PATH = (REPO / "docs" / "ssot" / "infrastructure"
                 / "ssot.software-versions.yml")
CACHE_PATH = Path.home() / ".local" / "state" / "tool-versions-latest.json"
CACHE_TTL_S = int(os.environ.get("SW_VERSIONS_CACHE_TTL", "21600"))  # 6h
MDDB_BASE = os.environ.get("MDDB_BASE", "http://100.102.134.91:11027")
MDDB_COLLECTION = "infrastructure-ssot"
MDDB_KEY = "software-versions-latest"
REPORTS_DIR = REPO / "reports" / "tool-versions"

NPM_CANDIDATES = [
    shutil.which("npm"),
    str(Path.home() / ".local" / "node" / "bin" / "npm"),
    str(Path.home() / ".npm-global" / "bin" / "npm"),
    str(Path.home() / ".local" / "bin" / "npm"),
    "/usr/bin/npm",
    "/usr/local/bin/npm",
]

SEMVER_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)")
KV_RE = re.compile(r"^([a-z][a-z0-9_]*)=([0-9][0-9A-Za-z.\-+]*)\s*$")


def load_manifest(path: Path = MANIFEST_PATH) -> dict:
    import yaml  # pyyaml — already a repo dep (fleet-status.py imports it)
    with open(path) as f:
        return yaml.safe_load(f) or {}


def _npm_bin() -> str | None:
    for c in NPM_CANDIDATES:
        if c and Path(c).is_file():
            return c
    return None


def _npm_view(package: str, field: str = "version") -> str | None:
    npm = _npm_bin()
    if not npm:
        return None
    try:
        p = subprocess.run([npm, "view", package, field],
                           capture_output=True, text=True, timeout=30)
        if p.returncode == 0:
            out = p.stdout.strip()
            return out.splitlines()[-1].strip() if out else None
    except Exception:  # noqa: BLE001 — probe/report path must fail soft
        return None
    return None


def _npm_publish_time(package: str, version: str) -> float | None:
    """Epoch of a version's publish date via `npm view <pkg> time --json`."""
    npm = _npm_bin()
    if not npm:
        return None
    try:
        p = subprocess.run([npm, "view", package, "time", "--json"],
                           capture_output=True, text=True, timeout=30)
        if p.returncode != 0:
            return None
        ts = (json.loads(p.stdout or "{}").get(version) or "")
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
    except Exception:  # noqa: BLE001
        return None


def _semver_key(v: str) -> tuple[int, ...]:
    m = SEMVER_RE.match(v or "")
    if not m:
        return (-1, -1, -1)
    return tuple(int(x) for x in m.groups())


def semver_lt(a: str, b: str) -> bool:
    return _semver_key(a) < _semver_key(b)


def _read_cache() -> dict:
    try:
        return json.loads(CACHE_PATH.read_text())
    except Exception:  # noqa: BLE001
        return {}


def _write_cache(data: dict) -> None:
    try:
        CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = CACHE_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(data))
        tmp.replace(CACHE_PATH)
    except Exception:  # noqa: BLE001
        pass


def resolve_latest(manifest: dict | None = None,
                   use_cache: bool = True) -> dict[str, dict]:
    """{tool_key: {latest, published_epoch, soaking}} — one entry per tool
    with a resolvable latest source. `soaking` = latest is younger than the
    tool's soak_days (auto tools must not jump onto a fresh release)."""
    manifest = manifest if manifest is not None else load_manifest()
    tools = manifest.get("tools") or {}
    now = time.time()
    cache = _read_cache() if use_cache else {}
    fresh = cache.get("fetched_at", 0) > now - CACHE_TTL_S
    cache_versions = cache.get("versions", {}) if fresh else {}
    cache_times = cache.get("times", {}) if fresh else {}

    out: dict[str, dict] = {}
    dirty = False
    for key, spec in tools.items():
        latest_src = spec.get("latest") or {}
        ltype = latest_src.get("type")
        if ltype == "self":
            out[key] = {"latest": None, "published_epoch": None,
                        "soaking": False}
            continue
        pkg = latest_src.get("package")
        if ltype != "npm" or not pkg:
            out[key] = {"latest": None, "published_epoch": None,
                        "soaking": False}
            continue
        ver = cache_versions.get(pkg)
        pub = cache_times.get(pkg)
        if ver is None:
            ver = _npm_view(pkg, "version")
            dirty = True
        if ver is not None and pub is None:
            pub = _npm_publish_time(pkg, ver)
            dirty = True
        soak_days = int(spec.get("soak_days") or 0)
        soaking = bool(pub and soak_days and
                       now - pub < soak_days * 86400)
        out[key] = {"latest": ver,
                    "published_epoch": pub,
                    "soaking": soaking}
        if ver is not None:
            cache_versions[pkg] = ver
        if pub is not None:
            cache_times[pkg] = pub
    if dirty:
        _write_cache({"fetched_at": now, "versions": cache_versions,
                      "times": cache_times})
    return out


def parse_probe_lines(text: str) -> dict[str, str]:
    """`key=x.y.z` lines -> {key: version}."""
    out = {}
    for line in (text or "").splitlines():
        m = KV_RE.match(line.strip())
        if m:
            out[m.group(1)] = m.group(2)
    return out


def evaluate(snapshot: dict[str, dict[str, str]],
             latest: dict[str, dict],
             manifest: dict | None = None) -> list[dict]:
    """One row per (host, tool) with an installed version.

    status: current | behind | soaking | unknown | unreachable(n/a)
    policy comes from the manifest; 'report' tools never flag outdated —
    their rows still carry installed/latest for the digest."""
    manifest = manifest if manifest is not None else load_manifest()
    tools = manifest.get("tools") or {}
    rows = []
    for host, vers in sorted(snapshot.items()):
        if not isinstance(vers, dict):
            continue
        for key, inst in sorted(vers.items()):
            spec = tools.get(key) or {}
            policy = spec.get("policy", "report")
            lat = (latest.get(key) or {}).get("latest")
            row = {"host": host, "tool": key,
                   "label": spec.get("label", key),
                   "installed": inst, "latest": lat,
                   "policy": policy}
            if lat is None:
                row["status"] = "unknown"
            elif inst == lat:
                row["status"] = "current"
            elif semver_lt(inst, lat):
                row["status"] = ("soaking"
                                 if (latest.get(key) or {}).get("soaking")
                                 else "behind")
            else:
                row["status"] = "ahead"   # running newer than registry
            rows.append(row)
    return rows


def mddb_add_document(content_md: str, key: str = MDDB_KEY,
                      title: str = "Fleet software versions — latest",
                      extra_meta: dict | None = None) -> bool:
    """POST one doc to the mddb content plane (:11027). Fail-soft."""
    meta = {"title": [title], "source": ["tool-versions-probe"],
            "type": ["digest"], "collection": [MDDB_COLLECTION]}
    if extra_meta:
        for k, v in extra_meta.items():
            meta[k] = [str(v)]
    body = {"collection": MDDB_COLLECTION, "key": key, "lang": "en",
            "contentMd": content_md, "meta": meta}
    try:
        req = urllib.request.Request(
            f"{MDDB_BASE}/v1/add", data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as r:
            return 200 <= r.status < 300
    except Exception as e:  # noqa: BLE001
        print(f"mddb_add_document failed: {e}", file=sys.stderr)
        return False


def render_markdown(rows: list[dict], latest: dict[str, dict],
                    manifest: dict | None = None,
                    generated_at: str | None = None) -> str:
    """Digest markdown — same shape family as the os-update digest."""
    manifest = manifest if manifest is not None else load_manifest()
    tools = manifest.get("tools") or {}
    at = generated_at or datetime.now(timezone.utc).isoformat(
        timespec="seconds")
    lines = [
        "# Fleet software versions",
        "",
        f"Generated: {at} by tool-versions-probe "
        f"(ssot.software-versions.yml). Collection: "
        f"`{MDDB_COLLECTION}` key `{MDDB_KEY}`.",
        "",
        "| host | tool | installed | latest | policy | status |",
        "|---|---|---|---|---|---|",
    ]
    n_behind = 0
    for r in rows:
        flag = ""
        if r["status"] in ("behind", "soaking") and \
                r.get("policy") != "report":
            flag = " ⚠" if r["status"] == "behind" else " ⏳"
        if r["status"] == "behind":
            n_behind += 1
        lines.append(
            f"| {r['host']} | {r['tool']} | {r['installed'] or '-'} "
            f"| {r.get('latest') or '-'} | {r.get('policy','-')} "
            f"| {r['status']}{flag} |")
    lines += [
        "",
        f"Summary: {len(rows)} host-tool pairs, {n_behind} actionable "
        f"behind (auto/manual policy). `soaking` = latest release younger "
        f"than the tool's soak_days — do not auto-apply yet. "
        f"`report` tools are visibility-only (pinned/host-divergent).",
        "",
        "Actuators: `ansible/playbooks/software-update.yml` (policy:auto), "
        "per-tool playbooks for manual. Manifest: "
        "`docs/ssot/infrastructure/ssot.software-versions.yml`.",
    ]
    return "\n".join(lines) + "\n"


def main() -> int:
    """CLI: --resolve prints {tool: latest-or-null} JSON for the
    software-update.yml umbrella playbook."""
    import argparse
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--resolve", action="store_true",
                    help="print latest-version map as JSON")
    ap.add_argument("--no-cache", action="store_true")
    args = ap.parse_args()
    if not args.resolve:
        ap.error("nothing to do — pass --resolve")
    manifest = load_manifest()
    latest = resolve_latest(manifest, use_cache=not args.no_cache)
    # null -> "latest" sentinel: actuators that accept a moving target
    # (opencode upgrade with no arg) treat it as vendor-latest.
    print(json.dumps({k: (v.get("latest") or "latest")
                      for k, v in latest.items()}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

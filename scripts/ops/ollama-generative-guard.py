#!/usr/bin/env python3
"""Keep idc03 Ollama embedding-only (OPS-3744).

Ollama remains installed as the last-resort local embedding fallback, but
CPU-generative serving is retired on the host. This guard inspects
/api/ps and unloads any resident model outside the declared embedding
allowlist. It never deletes model blobs — pulls are reproducible, and
cold blobs do not consume CPU/RAM.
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

DEFAULT_ALLOWED = "bge-m3,nomic-embed-text"


def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text)
    tmp.replace(path)


def norm_model(name: str) -> str:
    name = (name or "").strip().lower()
    if ":" not in name:
        name += ":latest"
    return name


def api_json(base: str, path: str, payload=None, timeout=5.0):
    data = None
    headers = {}
    if payload is not None:
        data = json.dumps(payload).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(base.rstrip("/") + path, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body = r.read()
    if not body:
        return {}
    try:
        return json.loads(body)
    except json.JSONDecodeError:
        return {"raw": body.decode(errors="replace")}


def resident_models(base: str, timeout=5.0) -> list[str]:
    data = api_json(base, "/api/ps", timeout=timeout)
    return [m.get("model") or m.get("name") or "" for m in data.get("models", [])]


def unload_model(base: str, model: str, timeout=10.0) -> None:
    api_json(base, "/api/generate", {
        "model": model,
        "prompt": "",
        "stream": False,
        "keep_alive": 0,
    }, timeout=timeout)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default=os.environ.get("OLLAMA_API", "http://127.0.0.1:11454"))
    ap.add_argument("--allowed", default=os.environ.get("OLLAMA_ALLOWED_MODELS", DEFAULT_ALLOWED))
    ap.add_argument("--report-dir", default=os.environ.get(
        "OLLAMA_GENERATIVE_GUARD_REPORT_DIR",
        str(Path.home() / "var/chaba/reports/ollama-generative-guard")))
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    allowed = {norm_model(x) for x in args.allowed.split(",") if x.strip()}
    report = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "api": args.api,
        "allowed": sorted(allowed),
        "dry_run": bool(args.dry_run),
        "ok": False,
        "violations": [],
        "unloaded": [],
        "would_unload": [],
        "errors": [],
    }
    rc = 0
    try:
        models = resident_models(args.api)
        report["resident_before"] = models
        violations = [m for m in models if norm_model(m) not in allowed]
        report["violations"] = violations
        for model in violations:
            try:
                if args.dry_run:
                    report["would_unload"].append(model)
                else:
                    unload_model(args.api, model)
                    report["unloaded"].append(model)
            except Exception as e:  # urllib has several concrete wrappers
                report["errors"].append(f"unload {model}: {e}")
        if not args.dry_run and violations:
            after = resident_models(args.api)
            report["resident_after"] = after
            remaining = [m for m in after if norm_model(m) not in allowed]
            report["remaining_violations"] = remaining
            if remaining:
                rc = 1
        report["ok"] = rc == 0 and not report["errors"]
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        report["errors"].append(f"api: {e}")
        rc = 1

    out = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if not args.dry_run:
        rd = Path(args.report_dir).expanduser()
        atomic_write(rd / "latest.json", out)
        with (rd / "ollama-generative-guard.jsonl").open("a") as f:
            f.write(json.dumps(report, sort_keys=True) + "\n")
    print(json.dumps(report, sort_keys=True))
    return rc


if __name__ == "__main__":
    sys.exit(main())

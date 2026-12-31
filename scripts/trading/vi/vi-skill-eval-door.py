#!/usr/bin/env python3
"""vi-skill-eval-door.py — HTTP door for the trading skill gym
(DEV-2430; card trading-skill-gym-tools-for-clawbot-herm-2eef71).

Wraps scripts/trading/vi/vi-skill-eval.py so agents (clawbot, hermes, devin,
dispatch sessions) can evaluate a skill WITHOUT a repo checkout or
YAML-file ceremony: POST the skill YAML (or reference a registered
skills/<id>.yml) and get back the metrics-contract verdict JSON.

Endpoints (JSON in/out, stdlib http.server):
    GET  /health   -> {ok, host, checkout, sealed_host, busy}
    GET  /skills   -> registered skills/*.yml ids + versions
    POST /eval     -> {"skill_yml": "<yaml text>"}  or
                      {"skill_id": "<slug>"}          or
                      {"skill_path": "skills/<file>.yml"}
                    optional: {"screen_dates": N, "limit": N,
                                "timeout_s": N}
                    -> 200 {ok, verdict} | 4xx/5xx {ok:false, error}

Design contract (same as the CLI door):
  * the eval subprocess runs the protocol ladder stages 1-2
    (screen -> walk-forward + stats); sealed-OOS verdicts are only
    ever READ from job-local artifacts — this door can never produce
    or leak them (it never passes --sealed and never runs inside the
    vi-eval-refresh cgroup).
  * single-flight: one eval at a time (fcntl lock on
    data/vi-eval/eval-door.lock); a second request gets 409 busy.
  * no secrets, no ledger/report writes — vi-skill-eval.py is
    read-only on ledgers by design; the door adds nothing else.
  * bind tailnet-only in production (systemd unit passes the host's
    tailscale IP); default bind is 127.0.0.1.

Usage:
    vi-skill-eval-door.py [--host 127.0.0.1] [--port 8791]
                          [--timeout 1800]
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = ROOT / "data" / "vi-eval"
LOCK_PATH = EVAL_DIR / "eval-door.lock"
LOG_DIR = EVAL_DIR / "door-logs"
MAX_BODY = 256 * 1024
SKILL_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,62}$")

_busy = threading.Lock()


def _json_bytes(obj) -> bytes:
    return json.dumps(obj, indent=1, default=str).encode()


def _run_eval(skill_file: Path, timeout_s: int,
              screen_dates: int | None, limit: int | None) -> dict:
    """Run vi-skill-eval.py on skill_file; return {ok, verdict|error}."""
    EVAL_DIR.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    LOCK_PATH.touch(exist_ok=True)
    with open(LOCK_PATH) as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return {"ok": False, "error": "busy — another eval is "
                    "running (single-flight door)", "busy": True}
        fd, name = tempfile.mkstemp(prefix="verdict-", suffix=".json",
                                    dir=LOG_DIR)
        os.close(fd)
        out_path = Path(name)
        out_path.unlink(missing_ok=True)  # --out writes it fresh
        log_path = out_path.with_suffix(".log")
        cmd = [sys.executable, str(ROOT / "scripts" / "trading" / "vi" / "vi-skill-eval.py"),
               "--skill", str(skill_file), "--out", str(out_path)]
        if screen_dates:
            cmd += ["--screen-dates", str(screen_dates)]
        if limit:
            cmd += ["--limit", str(limit)]
        t0 = time.time()
        try:
            with open(log_path, "w") as lf:
                proc = subprocess.run(cmd, cwd=ROOT, stdout=lf,
                                      stderr=subprocess.STDOUT,
                                      timeout=timeout_s)
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": f"eval timed out after "
                    f"{timeout_s}s", "log": str(log_path)}
        if not out_path.exists():
            tail = ""
            try:
                tail = log_path.read_text()[-2000:]
            except OSError:
                pass
            return {"ok": False,
                    "error": f"eval exited {proc.returncode} without a "
                             "verdict artifact",
                    "log": str(log_path), "log_tail": tail}
        try:
            verdict = json.loads(out_path.read_text())
        except (OSError, json.JSONDecodeError) as e:
            return {"ok": False, "error": f"verdict unreadable: {e}",
                    "log": str(log_path)}
        return {"ok": True, "verdict": verdict,
                "elapsed_s": round(time.time() - t0, 1),
                "log": str(log_path)}


def _resolve_skill(body: dict) -> tuple[Path | None, dict | None]:
    """-> (skill file path, error response)."""
    yml = body.get("skill_yml")
    sid = body.get("skill_id")
    spath = body.get("skill_path")
    if sum(1 for x in (yml, sid, spath) if x) != 1:
        return None, {"ok": False, "error": "give exactly one of "
                      "skill_yml | skill_id | skill_path"}
    if yml is not None:
        if not isinstance(yml, str) or len(yml) > MAX_BODY:
            return None, {"ok": False, "error": "skill_yml must be a "
                          f"string <= {MAX_BODY} bytes"}
        fd, name = tempfile.mkstemp(prefix="skill-", suffix=".yml",
                                    dir=LOG_DIR)
        os.close(fd)
        tmp = Path(name)
        tmp.write_text(yml)
        return tmp, None
    if sid is not None:
        if not SKILL_ID_RE.match(str(sid)):
            return None, {"ok": False, "error": "bad skill_id"}
        cand = ROOT / "skills" / f"{sid}.yml"
        if not cand.exists():
            cand = ROOT / "skills" / f"{sid}.yaml"
        if not cand.exists():
            return None, {"ok": False, "error": f"no registered skill "
                          f"{sid!r} (skills/{sid}.yml)"}
        return cand, None
    # skill_path — repo-relative only, no traversal
    p = Path(str(spath))
    if p.is_absolute() or ".." in p.parts:
        return None, {"ok": False, "error": "skill_path must be "
                      "repo-relative without '..'"}
    cand = ROOT / p
    if not cand.is_file():
        return None, {"ok": False, "error": f"not found: {spath}"}
    return cand, None


def _list_skills() -> list[dict]:
    out = []
    sdir = ROOT / "skills"
    if not sdir.is_dir():
        return out
    try:
        import yaml
        for p in sorted(sdir.glob("*.y*ml")):
            try:
                doc = yaml.safe_load(p.read_text()) or {}
            except Exception:  # noqa: BLE001
                doc = {}
            prov = doc.get("provenance") or {}
            out.append({"id": doc.get("id"), "version": doc.get("version"),
                        "author_agent": doc.get("author_agent"),
                        "file": f"skills/{p.name}",
                        "desc": (doc.get("strategy_spec") or {})
                        .get("desc", "")})
    except ImportError:
        for p in sorted(sdir.glob("*.y*ml")):
            out.append({"file": f"skills/{p.name}"})
    return out


class Handler(BaseHTTPRequestHandler):
    server_version = "vi-skill-eval-door/1"

    def _send(self, code: int, obj: dict):
        body = _json_bytes(obj)
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):  # quieter journal
        sys.stderr.write("%s %s\n" % (self.address_string(),
                                      fmt % args))

    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        if path == "/health":
            self._send(200, {
                "ok": True, "host": __import__("socket").gethostname(),
                "checkout": str(ROOT),
                "sealed_host": (ROOT / "data/vi-eval/sealed").is_dir(),
                "busy": _busy.locked(),
            })
        elif path == "/skills":
            self._send(200, {"ok": True, "skills": _list_skills()})
        else:
            self._send(404, {"ok": False, "error": "unknown path"})

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        if path != "/eval":
            return self._send(404, {"ok": False, "error": "unknown path"})
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = 0
        if n <= 0 or n > MAX_BODY:
            return self._send(400, {"ok": False,
                                    "error": f"bad Content-Length {n}"})
        try:
            body = json.loads(self.rfile.read(n))
        except json.JSONDecodeError as e:
            return self._send(400, {"ok": False,
                                    "error": f"bad JSON: {e}"})
        skill_file, err = _resolve_skill(body)
        if err:
            return self._send(400, err)
        timeout_s = int(body.get("timeout_s") or 1800)
        timeout_s = max(60, min(timeout_s, 7200))
        screen_dates = body.get("screen_dates")
        limit = body.get("limit")
        with _busy:
            try:
                result = _run_eval(skill_file, timeout_s, screen_dates,
                                   limit)
            except Exception as e:  # noqa: BLE001 — never drop the conn
                result = {"ok": False, "error": f"door error: {e}"}
        code = 200 if result.get("ok") else (
            409 if result.get("busy") else 500)
        self._send(code, result)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8791)
    ap.add_argument("--timeout", type=int, default=1800)
    args = ap.parse_args()
    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"vi-skill-eval-door on http://{args.host}:{args.port} "
          f"(repo {ROOT})", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""scenario-provider-gate — fail-fast ExecCondition for ada-scenario-smoke.

(card scenario-spend-guard, 2026-10-11) The hourly smoke tier opens real
/ws sessions against ada-ha-tony; each session opens an upstream Gemini
Live session. When the provider is quota-dead the in-suite sentinel does
NOT trip: the 1011 'exceeded your current quota' close only lives in the
backend journal — scenario-live sees a bare ready-timeout and reports
plain 'fail', so all ~34 scenarios x 2 retries burn connects anyway
(2026-10-11 03:00 run: ~64 billed connect attempts in 6 min while dead).

This gate probes ONCE per scheduled run, before the container starts —
zero API spend (journal + env-file reads + one loopback health GET):

  1. unit live     — target backend unit must be active (else 'infra').
  2. serves        — is-active is not liveness: 2026-11-02 ada-dev sat
                     'active' with ZERO journal lines all day (zombie
                     uvicorn) and the gate waved the suite through —
                     every scenario then failed in ~0.4s. GET
                     /api/health must answer ok:true (else 'infra'; a
                     unit with no resolvable port keeps the
                     journal-only verdict — relays have no HTTP face).
  3. free lane     — the unit's GEMINI_API_KEY must not be the PAID key
                     while a FREE lane exists (sha-compare against
                     gemini-keys.env; key material never logged).
  4. quota-dead    — quota-shaped provider errors in the last --window
                     minutes with no healthy marker newer than the
                     newest error ON THE SAME TRANSPORT (else
                     'skip-quota'). Live-lane dunning (1011/quota close
                     stamps) needs a live marker (usage turn / ready /
                     provider reconnected); REST-lane dunning (LiteLLM
                     key-cap 422s, 429s) is cleared by any served
                     completion 200 — text-mode suites exercise that
                     path, and a lane whose fallback chain still answers
                     is not dead for them.

On a skip verdict it records the skip the way the runner itself would:
one report/<scenario>-<ts> doc per smoke-tier scenario with status
skip-quota|infra (lab-results stays honest), a report/smoke-gate-<ts>
summary doc, and a throttled chaba-event. Exit 1 -> systemd skips the
unit cleanly ('start condition failed', not a failure).

Reconnect churn (always runs, both verdicts): counts ws 'client
connected' + upstream 'provider reconnected' per ada-* unit over the last
hour; >50 ws connects/hour emits a throttled warn to chaba-events —
retry-storming clients are the other half of the quota burn (card
acceptance #4).

Wired as ExecCondition on ada-scenario-smoke.service:
  ExecCondition=/usr/bin/python3 %h/CascadeProjects/chaba/scripts/ada/\\
      scenario-provider-gate.py --unit ada-ha-tony

Env: MDDB_BASE_URL / MDDB_OPS_URL (the unit [Service] env already sets
MDDB_BASE_URL; the gate additionally reads --env-file for MDDB_OPS_URL),
SECRETS_DIR, ADA_PI_DIR, GATE_STATE_FILE. Stdlib only — host python3.

  --dry-run   probe and print the verdict, write nothing, exit by verdict
  --report    force MDDB skip-reporting even when the verdict is 'ok'

Paid-lane override (card bench-off-paid-lanes): prod persona lanes
(ada-ha-tony/ada-ha-michael/ada-kk/ada-pi-pwa — per-persona PAID keys)
are card-requested only. --paid-allow-file names a one-shot sentinel
file whose first line is the authorizing card id; a fresh sentinel
(< --paid-allow-max-age hours) downgrades a paid-lane/unknown verdict
to ok. Quota-dead still gates regardless — an authorized run against a
dead provider is still pointless burn.

Remote-provider mode (--live-url, card ada-scenario-smoke-failure-
loop): the smoke quadlet targets ada-dev on tony-omen, so there is no
local journal to probe. Two checks replace it:

  * provider_alive — GET / on the backend's HTTP face (any answer,
    even 4xx, proves something serves; refused/timeout = infra).
  * rest_canary — ONE minimal /v1/chat/completions through the unit's
    own REST lane (ADA_GEMINI_REST_BASE_URL + ADA_GEMINI_REST_API_KEY
    + ADA_TEXT_MODEL, default or-free-nemotron-nano), fallbacks
    included. provider_alive cannot see upstream death: 2026-12-07
    every LiteLLM leg was capped (OR free daily cap, OR paid key
    $30/$30 hard limit, Gemini free quota) while ada-dev kept
    answering / — ~47 scenarios x 2 runs of empty-transcript 'fail'
    per hourly fire, each turn walking the whole fallback chain onto
    omen's ollama (20k HTTP 400s/day, GTX 1650 thrash). One
    max_tokens=16 call per scheduled run is negligible spend on the
    FREE dev lane; a dead chain becomes a clean skip-quota instead of
    a 2-hour fail loop. 'skip' verdict (no REST env in the env file)
    never gates — missing config is not proof of outage.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

COLLECTION = "ada-ha-scenario-reports"
REPORT_TTL_S = 3 * 86400  # skip-quota/infra TTL — parity with scenario-report.py
DEFAULT_UNITS = ["ada-ha-tony", "ada-ha-michael"]
# Remote-mode canary model when the env file carries no ADA_TEXT_MODEL
# (idc03's ada-dev.env leaves it empty — the backend on omen sets it).
DEFAULT_CANARY_MODEL = "or-free-nemotron-nano"
STATE = Path(os.environ.get(
    "GATE_STATE_FILE",
    "~/.local/share/ada-scenario-runner/gate-state.json")).expanduser()
SECRETS = Path(os.environ.get(
    "SECRETS_DIR", "~/.config/secrets")).expanduser()
SCENARIOS_DIR = Path(os.environ.get(
    "ADA_PI_DIR", "~/CascadeProjects/ada-voice")).expanduser() / \
    "tests" / "scenarios-live"

# Dunning evidence in the backend journal, split by transport — a dead
# provider is only refuted by a success marker on the SAME transport
# (check_quota). 'provider (re)connect failed' is the connect-level
# kill; the quota strings are the reason stamped by the upstream close.
# The bare-429 alternative refuses ',429'/'.429' (log-timestamp millis)
# and 'out=429'/'in=429' (usage-turn lines) — both false-positived on
# real journals (2026-10-11).
RX_CONN_FAIL = re.compile(
    r"provider (connect|reconnect) failed", re.I)
# Live-lane dunning — Gemini Live upstream close/quota stamps.
RX_QUOTA_LIVE = re.compile(
    r"exceeded your current quota|resource.?exhausted|"
    r"received 1011|APIError: 1011|check your plan and billing", re.I)
# REST-lane dunning — LiteLLM per-key budget caps surface as 422
# budget_exceeded ("Budget has been exceeded! Key=bench ...") — observed
# 2026-10-15 when the bench virtual key crossed its $2/30d cap and
# ada-dev text turns fell through to OpenRouter free-tier 429s.
RX_QUOTA_REST = re.compile(
    r"budget.{0,15}exceed|"
    r"HTTP.{0,10}429|status.{0,6}429|(?<![0-9A-Za-z=,.])429(?![0-9A-Za-z])",
    re.I)
RX_QUOTA = re.compile(
    RX_QUOTA_LIVE.pattern + "|" + RX_QUOTA_REST.pattern, re.I)
# Healthy-provider markers — a provider that served anything after the
# last dunning line is not dead. 'prime injected' is deliberately absent:
# it is a local mddb write at session setup, logged even while every
# provider call is failing, so it falsely marks a dead provider healthy.
RX_OK = re.compile(
    r"provider reconnected|usage turn|assistant response|ready event",
    re.I)
# Served completion on the REST text lane — httpx access log,
# 'HTTP Request: POST <url> "HTTP/1.1 200 OK"'. Text-mode providers log
# none of the RX_OK markers (observed on ada-dev 2026-10-16: 2197
# chat/completions lines vs 0 'usage turn'), so without this a text lane
# that serves every turn via the fallback chain reads quota-dead
# forever once a key cap trips.
RX_OK_REST = re.compile(
    r"HTTP Request: POST \S*(?:chat/completions|generateContent)\S*"
    r".*HTTP/[0-9.]+ 200", re.I)
RX_WS_CONNECT = re.compile(r"client connected", re.I)
RX_UPSTREAM = re.compile(r"provider reconnected", re.I)

RX_YAML_NAME = re.compile(r"^name:\s*(\S+)", re.M)
RX_YAML_TIER = re.compile(r"^tier:\s*(\S+)", re.M)

CHURN_WARN_PER_HOUR = 50          # card acceptance: >50 ws connects/hour
CHURN_WARN_MIN_S = 4 * 3600       # warn at most this often per unit
GATE_WARN_MIN_S = 4 * 3600        # repeat the same verdict at most this often

REPORT_STATUSES = {"quota-dead": "skip-quota", "paid-lane": "skip-quota",
                   "upstream-dead": "skip-quota", "infra": "infra"}


def _sh(args: list[str], timeout: int = 40) -> str:
    try:
        return subprocess.run(args, capture_output=True, text=True,
                              timeout=timeout).stdout
    except Exception:
        return ""


def _journal(unit: str, since: str, until: str | None = None,
             timeout: int = 40) -> list[str]:
    cmd = ["journalctl", "--user", "-u", unit, "--since", since,
           "--no-pager", "-o", "short-iso"]
    if until:
        cmd += ["--until", until]
    out = _sh(cmd, timeout)
    return [l for l in out.splitlines() if l.strip()]


def _env_value(path: Path, name: str) -> str:
    try:
        for line in path.read_text().splitlines():
            line = line.strip()
            if line.startswith("export "):
                line = line[7:].lstrip()
            if line.startswith(name + "="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    except OSError:
        pass
    return ""


def _sha(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def _mddb() -> str:
    return (os.environ.get("MDDB_OPS_URL")
            or os.environ.get("MDDB_BASE_URL")
            or "http://127.0.0.1:11023/v1").rstrip("/")


def _post(url: str, payload: dict, timeout: int = 15) -> bool:
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    try:
        urllib.request.urlopen(req, timeout=timeout).read()
        return True
    except Exception as exc:
        print(f"  gate: report write failed: {exc}", file=sys.stderr)
        return False


def _load_state() -> dict:
    try:
        return json.loads(STATE.read_text())
    except (OSError, ValueError):
        return {}


def _save_state(state: dict) -> None:
    try:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps(state))
    except OSError:
        pass


def emit_event(payload: dict) -> None:
    """chaba-event warn — best-effort via scripts/ada/chaba_event.py."""
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import chaba_event
        ok, via = chaba_event.send(payload)
        print(f"  gate: chaba-event {'ok via ' + via if ok else 'failed: ' + via}",
              file=sys.stderr)
    except Exception as exc:
        print(f"  gate: chaba-event failed: {exc}", file=sys.stderr)


def maybe_emit(state: dict, key: str, min_gap_s: float, payload: dict) -> None:
    """Emit payload at most once per min_gap_s per key (state file)."""
    import time
    last = float((state.get("emit_at") or {}).get(key, 0) or 0)
    if time.time() - last < min_gap_s:
        print(f"  gate: chaba-event '{key}' throttled")
        return
    emit_event(payload)
    state.setdefault("emit_at", {})[key] = time.time()
    _save_state(state)


def tier_scenarios(scenarios_dir: Path, tier: str) -> list[str]:
    """Scenario names carrying `tier: <tier>` — flat name:/tier: fields,
    no yaml dep. Benchmark suites (memory/tools/...) are grouped in
    benchmark.yml, not the yaml tier field, so non-yaml tiers return []
    and only the summary doc gets written — still an honest trail."""
    names = []
    try:
        paths = sorted(scenarios_dir.glob("*.yaml"))
    except OSError:
        return names
    for p in paths:
        try:
            text = p.read_text()
        except OSError:
            continue
        t = RX_YAML_TIER.search(text)
        if (t.group(1) if t else "full") != tier:
            continue
        name = RX_YAML_NAME.search(text)
        names.append(name.group(1) if name else p.stem)
    return names


def report_skip(mddb: str, scenario: str, status: str, tier: str,
                reason: str) -> bool:
    """Same doc shape as scenario-report.py._report — lab-results reads
    it identically, so a gated run still shows in the status matrix."""
    now = datetime.datetime.now()
    key = f"report/{scenario}-{now.strftime('%Y%m%d-%H%M%S')}"
    meta = {
        "kind": ["report"], "subject": ["scenario-live"],
        "scenario": [scenario], "status": [status], "tier": [tier],
        "runs": ["0"], "gated": [reason],
        "last_verified": [now.date().isoformat()],
        "valid_until": [
            (now.date() + datetime.timedelta(days=14)).isoformat()],
    }
    body = (f"# {scenario} — {status}\n\nSkipped by scenario-provider-gate "
            f"({reason}) — provider probed dead before the run; zero "
            f"sessions opened. See `report/smoke-gate` for the gate "
            f"verdict trail.\n")
    return _post(f"{mddb}/add", {
        "collection": COLLECTION, "key": key, "lang": "en",
        "contentMd": body, "meta": meta, "ttl": REPORT_TTL_S})


def report_gate_summary(mddb: str, verdict: dict, names: list[str],
                        tier: str) -> bool:
    now = datetime.datetime.now()
    key = f"report/{tier}-gate-{now.strftime('%Y%m%d-%H%M%S')}"
    meta = {
        "kind": ["report"], "subject": ["scenario-gate"],
        "scenario": [f"{tier}-gate"], "status": [verdict["status"]],
        "tier": [tier], "runs": ["0"],
        "last_verified": [now.date().isoformat()],
        "valid_until": [
            (now.date() + datetime.timedelta(days=14)).isoformat()],
    }
    lines = [f"# {tier}-gate — {verdict['status']}", "",
             f"- verdict: **{verdict['status']}** — {verdict['reason']}"]
    for k, v in verdict.get("checks", {}).items():
        lines.append(f"- {k}: {v}")
    lines.append("")
    lines.append(f"Recorded `skip` on {len(names)} {tier} scenarios.")
    return _post(f"{mddb}/add", {
        "collection": COLLECTION, "key": key, "lang": "en",
        "contentMd": "\n".join(lines), "meta": meta, "ttl": REPORT_TTL_S})


def check_paid_allow(path: Path | None, max_age_h: float) -> str:
    """'' or the authorizing card id. The sentinel is a file a human/agent
    drops to authorize ONE prod-lane run (release s4/s5 post-deploy
    smoke, card-requested prod verification — bench-off-paid-lanes).
    First line = the card id (logged, never treated as secret). Expired
    or unreadable files do not authorize."""
    if not path:
        return ""
    try:
        st = path.stat()
        age_h = (datetime.datetime.now().timestamp() - st.st_mtime) / 3600
        if age_h > max_age_h:
            print(f"  gate: paid-allow sentinel {path.name} expired "
                  f"({age_h:.0f}h > {max_age_h:.0f}h) — ignored")
            return ""
        card = path.read_text().splitlines()[0].strip()
        return card or "(unnamed-card)"
    except OSError:
        return ""


def check_unit_active(unit: str) -> tuple[bool, str]:
    out = _sh(["systemctl", "--user", "is-active", unit], timeout=8).strip()
    return out == "active", out or "unknown"


def service_port(unit: str) -> str:
    """Backend listen port — ADA_PORT in the unit environment first,
    then --port in ExecStart. Same resolution as ada-voice
    scripts/deploy-ada.sh service_port(); '' when unresolvable (relays
    and other non-HTTP units keep the journal-only verdict)."""
    env = _sh(["systemctl", "--user", "show", unit,
               "-p", "Environment", "--value"], timeout=8)
    for tok in env.split():
        if tok.startswith("ADA_PORT="):
            port = tok.split("=", 1)[1].strip()
            if port.isdigit():
                return port
    cat = _sh(["systemctl", "--user", "cat", unit], timeout=8)
    m = re.search(r"--port[= ]+(\d{1,5})", cat)
    return m.group(1) if m else ""


def check_live_probe(unit: str, timeout: float = 4.0,
                     attempts: int = 2) -> tuple[str, str]:
    """('ok'|'infra'|'skip', detail) — prove an is-active backend
    actually serves. systemd 'active' is not liveness: 2026-11-02
    ada-dev stayed active with zero journal output all day (zombie
    uvicorn) and every scenario failed in ~0.4s. pwa_server.py exposes
    unauthenticated GET /api/health (ok:true + active_sessions) — one
    loopback GET is cheaper than the suite's first failed connect.
    'skip' = no port resolvable — journal-only verdict stands."""
    import time
    port = service_port(unit)
    if not port:
        return "skip", f"no ADA_PORT/--port resolvable for {unit}"
    url = f"http://127.0.0.1:{port}/api/health"
    last = ""
    for attempt in range(1, attempts + 1):
        try:
            with urllib.request.urlopen(url, timeout=timeout) as r:
                body = json.loads(r.read().decode() or "{}")
            if isinstance(body, dict) and body.get("ok") is True:
                return "ok", (f"{url} ok:true "
                              f"(sessions={body.get('active_sessions', '?')})")
            last = f"{url} answered but ok!=true"
        except Exception as exc:
            last = f"{url} {exc}"
        if attempt < attempts:
            time.sleep(1.5)
    return "infra", f"backend not serving ({last}) — zombie unit?"


def check_remote_alive(live_url: str) -> tuple[bool, str]:
    """(alive, detail) — any HTTP response means the backend answered;
    refused/timeout means infra. ws:// normalizes to http:// and only
    scheme://host:port is probed (GET / — a 403/404 still proves the
    server is up; we only need 'something answered')."""
    base = re.sub(r"^ws", "http", live_url.strip())
    m = re.match(r"(https?://[^/?#]+)", base)
    probe = (m.group(1) if m else base).rstrip("/")
    try:
        urllib.request.urlopen(probe + "/", timeout=8).read(256)
        return True, f"{probe}/ answered"
    except urllib.error.HTTPError as e:
        return True, f"{probe}/ answered (HTTP {e.code})"
    except Exception as e:
        return False, f"{probe}/ unreachable: {e}"


def check_rest_canary(env_file: Path, model: str,
                      timeout: float = 55.0) -> tuple[str, str]:
    """('ok'|'upstream-dead'|'skip', detail) — remote providers only.

    One minimal chat completion through the unit's REST lane
    (ADA_GEMINI_REST_BASE_URL + ADA_GEMINI_REST_API_KEY) — the same
    LiteLLM path the backend's text turns take, fallbacks included.
    Remote mode's journal quota probe is blind (no local journal) and
    check_remote_alive only proves the HTTP face answers; without this
    a fully-capped upstream chain still waves every scenario through
    (2026-12-07: OR keys + Gemini quota dead, ~2h of empty-transcript
    fails per hourly fire, fallback legs hammering omen's ollama).
    'skip' = the env file carries no REST lane — missing config is not
    proof of outage, so it never gates."""
    base = _env_value(env_file, "ADA_GEMINI_REST_BASE_URL").rstrip("/")
    key = _env_value(env_file, "ADA_GEMINI_REST_API_KEY")
    if not (base and key):
        return "skip", (f"no ADA_GEMINI_REST_BASE_URL/API_KEY in "
                        f"{env_file.name} — canary not probed")
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": "ping"}],
        "max_tokens": 16,
        "temperature": 0,
    }
    req = urllib.request.Request(
        f"{base}/v1/chat/completions",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {key}"},
        method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = json.loads(r.read().decode() or "{}")
        served = body.get("model", "?") if isinstance(body, dict) else "?"
        return "ok", f"{base}/v1/chat/completions 200 via {served}"
    except urllib.error.HTTPError as e:
        snippet = ""
        try:
            snippet = e.read().decode(errors="replace")[:200]
        except Exception:
            pass
        return "upstream-dead", f"chat probe HTTP {e.code} {snippet}".strip()
    except Exception as e:
        return "upstream-dead", f"chat probe failed: {e}"


def check_free_lane(unit: str) -> tuple[str, str]:
    """(verdict, detail) — 'ok' | 'paid-lane' | 'unknown'.
    Compares sha256 of the unit's GEMINI_API_KEY against the FREE/PAID
    marks in gemini-keys.env — values are never printed."""
    env_file = SECRETS / f"{unit}.env"
    lanes = SECRETS / "gemini-keys.env"
    live_key = _env_value(env_file, "GEMINI_API_KEY")
    if not live_key:
        return "unknown", f"no GEMINI_API_KEY in {env_file.name}"
    free = _env_value(lanes, "GEMINI_API_KEY_FREE")
    paid = _env_value(lanes, "GEMINI_API_KEY_PAID")
    if not (free or paid):
        return "unknown", f"no GEMINI_API_KEY_FREE/PAID in {lanes.name}"
    live_sha = _sha(live_key)
    if free and live_sha == _sha(free):
        return "ok", "live key = free lane"
    if paid and live_sha == _sha(paid):
        if free:
            return "paid-lane", ("live key is the PAID lane while a free "
                                 "lane exists — refusing to bill the suite")
        return "ok", "live key = paid lane, no free lane configured"
    return "unknown", "live key matches neither FREE nor PAID mark"


def check_quota(unit: str, window_min: int) -> tuple[str, dict]:
    """(verdict, detail) — 'ok' | 'quota-dead' | 'quota-suspect'.

    Dunning is refuted only by a success marker on the SAME transport:
    live-lane quota stamps (1011 / 'exceeded your current quota' /
    resource-exhausted) are cleared only by upstream markers (RX_OK) —
    a REST 200 must not mask a dead Live upstream on a prod suite run.
    REST-lane dunning (key caps, 429s) is cleared by any served
    completion — a text-mode suite exercises exactly that path.
    Connect-fail streaks still need an upstream marker: a live provider
    that cannot connect is dead for live-transport suites regardless of
    REST health.
    """
    lines = _journal(unit, f"-{window_min} min")
    last_quota = last_quota_live = last_fail = -1
    last_ok = last_ok_rest = -1
    n_quota = n_quota_live = n_fail = n_ok = n_ok_rest = 0
    for i, line in enumerate(lines):
        if RX_QUOTA.search(line):
            n_quota += 1
            last_quota = i
            if RX_QUOTA_LIVE.search(line):
                n_quota_live += 1
                last_quota_live = i
        if RX_CONN_FAIL.search(line):
            n_fail += 1
            last_fail = i
        if RX_OK.search(line):
            n_ok += 1
            last_ok = i
        if RX_OK_REST.search(line):
            n_ok_rest += 1
            last_ok_rest = i
    detail = {"window_min": window_min, "quota_lines": n_quota,
              "live_quota_lines": n_quota_live,
              "provider_connect_fails": n_fail, "healthy_markers": n_ok,
              "rest_served": n_ok_rest, "journal_lines": len(lines)}
    if last_quota_live > last_ok:
        return "quota-dead", detail
    if last_quota > max(last_ok, last_ok_rest):
        return "quota-dead", detail
    if n_fail >= 5 and last_fail > last_ok:
        # persistent connect failure without a quota string — treat as an
        # upstream outage; the retry storm burns attempts either way.
        return "quota-dead", {**detail, "note": "connect-fail streak, "
                              "no success marker after last failure"}
    return "ok", detail


def churn_scan(units: list[str], state: dict) -> dict[str, dict]:
    """ws connects + upstream reconnects per unit over the last hour;
    >50 ws connects/hour -> throttled chaba-event warn (acceptance #4)."""
    out = {}
    for unit in units:
        lines = _journal(unit, "-60 min")
        ws = sum(1 for l in lines if RX_WS_CONNECT.search(l))
        up = sum(1 for l in lines if RX_UPSTREAM.search(l))
        out[unit] = {"ws_connects": ws, "upstream_reconnects": up}
        if ws > CHURN_WARN_PER_HOUR:
            maybe_emit(state, f"churn:{unit}", CHURN_WARN_MIN_S, {
                "title": f"reconnect churn: {unit}",
                "category": "ada-scenario",
                "source": "scenario-provider-gate",
                "severity": "warn",
                "body": (f"{unit}: {ws} ws connects/hour "
                         f"(>{CHURN_WARN_PER_HOUR}), "
                         f"{up} upstream reconnects/hour — a retry-storm "
                         "burns billed Live connects; check client "
                         "reconnect loops before the quota does"),
                "requires_response": False,
                "confidence": 0.9,
            })
    return out


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--unit", default="ada-ha-tony",
                    help="backend unit the smoke tier targets")
    ap.add_argument("--live-url", default="",
                    help="remote provider base URL (http://host:port or "
                         "ws://host:port/ws) — when set, the unit-active "
                         "check becomes an HTTP reachability probe and the "
                         "journal quota probe is skipped (local journal "
                         "does not exist for a remote backend); the REST "
                         "canary (--canary-model) is the upstream-death "
                         "backstop. For dev-lane FREE-key providers only.")
    ap.add_argument("--canary-model", default="",
                    help="model for the remote-mode REST canary "
                         "(default: ADA_TEXT_MODEL from --env-file, else "
                         + DEFAULT_CANARY_MODEL + ")")
    ap.add_argument("--canary-timeout", type=float, default=55.0,
                    help="seconds the REST canary waits for a completion "
                         "before declaring the chain dead")
    ap.add_argument("--window", type=int, default=70,
                    help="journal window (minutes) for the quota probe")
    ap.add_argument("--tier", default="smoke",
                    help="tier/suite label for logs, the gate summary doc "
                         "and per-scenario skip docs (yaml `tier:` match)")
    ap.add_argument("--paid-allow-file", type=Path, default=None,
                    help="one-shot sentinel authorizing a prod/paid-lane "
                         "run — first line is the requesting card id "
                         "(card bench-off-paid-lanes: prod lanes are "
                         "card-requested only). Consumed by the suite "
                         "wrapper, not the gate.")
    ap.add_argument("--paid-allow-max-age", type=float, default=168.0,
                    help="hours a paid-allow sentinel stays valid")
    ap.add_argument("--scenarios-dir", type=Path, default=SCENARIOS_DIR)
    ap.add_argument("--env-file", type=Path,
                    default=SECRETS / "ada-ha-tony.env",
                    help="dotenv carrying MDDB_OPS_URL (never logged)")
    ap.add_argument("--churn-units", default=",".join(DEFAULT_UNITS))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--report", action="store_true",
                    help="write the gate summary doc even on verdict ok")
    ap.add_argument("--daily-budget", type=int, default=0,
                    help="max allowed runs per UTC day; 0 = unlimited. The "
                         "incremental ratchet — raise it as the canary "
                         "proves headroom (gemini-live-canary ledger).")
    args = ap.parse_args()

    # MDDB_OPS_URL lives in the instance env file — [Service] only exports
    # MDDB_BASE_URL to ExecCondition, so read the ops URL ourselves.
    ops = _env_value(args.env_file, "MDDB_OPS_URL")
    if ops and "MDDB_OPS_URL" not in os.environ:
        os.environ["MDDB_OPS_URL"] = ops

    state = _load_state()
    checks: dict[str, str] = {}

    remote = bool(args.live_url)
    if remote:
        active, active_detail = check_remote_alive(args.live_url)
        checks["provider_alive"] = f"{args.live_url} -> {active_detail}"
        live, live_detail = "skip", "remote provider — loopback n/a"
    else:
        active, active_detail = check_unit_active(args.unit)
        checks["unit_active"] = f"{args.unit}={active_detail}"
        if active:
            live, live_detail = check_live_probe(args.unit)
        else:
            live, live_detail = "skip", "unit not active — probe skipped"
    checks["live_probe"] = live_detail

    lane, lane_detail = check_free_lane(args.unit)
    paid_card = check_paid_allow(args.paid_allow_file,
                                 args.paid_allow_max_age)
    if lane in ("paid-lane", "unknown") and paid_card:
        lane = "ok"
        lane_detail = (f"paid lane authorized by card {paid_card} "
                       f"({args.paid_allow_file.name}); "
                       f"lane check was: {lane_detail}")
    checks["free_lane"] = lane_detail

    if remote:
        quota, quota_detail = "ok", {
            "remote": True,
            "note": "journal quota probe is local-only — remote provider "
                    "has no local journal; the REST canary is the "
                    "upstream-death check (dev lanes are FREE-key, no "
                    "billing risk)"}
    else:
        quota, quota_detail = check_quota(args.unit, args.window)
    checks["quota_probe"] = json.dumps(quota_detail)

    canary = "skip"
    canary_model = ""
    canary_detail = ""
    if remote and active:
        canary_model = (args.canary_model
                        or _env_value(args.env_file, "ADA_TEXT_MODEL")
                        or DEFAULT_CANARY_MODEL)
        canary, canary_detail = check_rest_canary(
            args.env_file, canary_model, args.canary_timeout)
        checks["rest_canary"] = f"{canary_model}: {canary_detail}"

    churn = churn_scan(
        [u.strip() for u in args.churn_units.split(",") if u.strip()],
        state)
    checks["churn"] = "; ".join(
        f"{u}: {c['ws_connects']}ws/{c['upstream_reconnects']}up"
        for u, c in churn.items())

    if not active:
        status, reason = "infra", f"target unit {args.unit} is {active_detail}"
    elif live == "infra":
        status, reason = "infra", (
            f"{args.unit} is-active but not serving — {live_detail}")
    elif lane in ("paid-lane", "unknown"):
        # fail-closed: an unmarked key may be a NEW paid key not yet added
        # to gemini-keys.env — a QA skip costs nothing, a wrong guess burns
        # credit (2026-10-12: the hole was unknown->ok).
        status, reason = "paid-lane", (
            f"unmarked/PAID lane key — {lane_detail}")
    elif quota == "quota-dead":
        status, reason = "quota-dead", (
            f"provider dunning in last {args.window}min "
            f"({json.dumps(quota_detail)})")
    elif canary == "upstream-dead":
        status, reason = "upstream-dead", (
            f"REST text lane cannot serve {canary_model} — "
            f"{canary_detail}")
    elif args.daily_budget > 0:
        today = datetime.datetime.now(datetime.timezone.utc
                                      ).strftime("%Y-%m-%d")
        runs = [d for d in state.get("allowed_runs", []) if d == today]
        if len(runs) >= args.daily_budget:
            status, reason = "budget", (
                f"daily budget {args.daily_budget} run(s) reached")
        else:
            status, reason = "ok", "provider healthy — run proceeds"
    else:
        status, reason = "ok", "provider healthy — run proceeds"

    print(f"scenario-provider-gate: {status} — {reason}")
    for k, v in checks.items():
        print(f"  {k}: {v}")

    if status == "ok" and not args.report:
        if args.daily_budget > 0 and not args.dry_run:
            allowed = state.setdefault("allowed_runs", [])
            allowed.append(today)
            state["allowed_runs"] = allowed[-64:]
            _save_state(state)
        return 0

    # report path — skip verdicts always; 'ok' only under --report
    names = tier_scenarios(args.scenarios_dir, args.tier)
    report_status = REPORT_STATUSES.get(status, status if status != "ok"
                                        else "pass")
    verdict = {"status": report_status if status != "ok" else "ok",
               "reason": reason, "checks": checks}
    if not args.dry_run:
        mddb = _mddb()
        if status != "ok":
            written = 0
            for name in names:
                if report_skip(mddb, name, report_status, args.tier, reason):
                    written += 1
            report_gate_summary(mddb, verdict, names, args.tier)
            print(f"  gate: recorded {report_status} on "
                  f"{written}/{len(names)} scenarios -> {mddb}")
            maybe_emit(state, f"gate:{status}", GATE_WARN_MIN_S, {
                "title": f"scenario {args.tier} gated: {status}",
                "category": "ada-scenario",
                "source": "scenario-provider-gate",
                "severity": "warn",
                "body": (f"{args.tier} tier skipped — {reason}. "
                         f"{len(names)} scenarios recorded "
                         f"{report_status}, zero sessions opened."),
                "requires_response": False,
                "confidence": 0.9,
            })
        elif args.report:
            report_gate_summary(mddb, verdict, names, args.tier)
    if status == "ok" and args.daily_budget > 0 and not args.dry_run:
        allowed = state.setdefault("allowed_runs", [])
        allowed.append(today)
        state["allowed_runs"] = allowed[-64:]
        _save_state(state)

    return 0 if status == "ok" else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception as exc:  # fail-closed, but loud
        print(f"scenario-provider-gate: INTERNAL ERROR {exc} — "
              "gating the run (fail-closed)", file=sys.stderr)
        emit_event({
            "title": "scenario-provider-gate broke",
            "category": "ada-scenario",
            "source": "scenario-provider-gate",
            "severity": "error",
            "body": f"gate crashed: {exc} — smoke tier gated fail-closed",
            "requires_response": False,
            "confidence": 0.5,
        })
        raise SystemExit(1)

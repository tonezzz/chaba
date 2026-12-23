#!/usr/bin/env python3
"""gmail-token-watch — freshness probe for host-local Google OAuth grants.

card gmail-oauth-token-expires-every-7-days-t-a91796 (AUD-2619,
2026-12-18): the GCP project 517766007004 OAuth consent screen was in
Testing mode, so the refresh token dies 7 days after consent — the
2026-12-12/13 outage; token re-minted 2026-12-15 via
scripts/ada/gmail-auth.py. gmail-auth.py --check verifies a token on
demand, but nothing watched freshness BETWEEN checks — gmail consumers
(gmail-mail-watch/archive on idc03, gmail-statement-index/bank-fetch on
tony-dell, doc-archive door) just start failing. Consent screen was
published 2026-12-18 (card gmail-oauth-publish-consent-screen); until a
post-publish grant proves durable, the 7-day fuse assumption stays.

card gmail-auth-health-timer (SEC-2587, 2026-12-18): the same gap
existed for the calendar grant — ada-google-calendar-token.json died
twice on its own 7-day cycle before the publish. GMAIL_WATCH_SERVICE
selects a per-service preset (gmail default, calendar) so ONE script
watches every Google OAuth slot; only endpoints/labels/hints differ.

Declared per token host — ssot.jobs.yml gmail-token-watch @ tony_dell +
idc03 (the two ada-gmail-token slots in ssot.secrets.yml) and
google-calendar-token-watch @ tony_dell + mn01 + tony_omen + idc03
(the four ada-google-calendar-token slots), daily:

  1. reads the service's token file (GMAIL_TOKEN_FILE override;
     default ~/.config/secrets/ada-<svc>-token.json) — the probe ships
     the refresh grant to Google and only verdict metadata is ever
     recorded; secret values never leave the host and never enter the
     state file (refresh_token is tracked as sha256[:8] fingerprint
     only);
  2. probes liveness the same way <svc>-auth.py --check does:
     refresh-token grant at token_uri, then GET the service profile
     endpoint (GMAIL_WATCH_PROFILE_URL; gmail whoami / calendarList);
  3. tracks freshness in ~/.local/state/<watch-name>.json
     (GMAIL_WATCH_STATE override):
       - grants{fp}.consent_at — first-seen file mtime (or the
         consented_at field *-auth.py now writes) per token
         fingerprint; immune to secrets-converge mtime rewrites. The
         Testing-mode fuse is 7d from consent, so age > WARN_AGE_D
         (5d) warns BEFORE the token dies;
       - last_ok_at — last successful refresh probe. >BLIND_ALERT_D
         (5d) without a success alerts: the probe/job was down and the
         token may have died silently inside the blind window;
       - alerts{} — per-condition dedup timestamps.
  4. findings -> deduped board-api /inbox entries (never Telegram),
     at most once per ALERT_REPEAT_H per condition.

Exit contract: exit 1 when the probe proves the token DEAD or the
blind window exceeded BLIND_ALERT_D — the unit goes red so
job-health-sweep/timer-sentinel also sees it (the non-zero-exit path
card gmail-auth-health-timer asked for). exit 0 on ok/warn/transient-
error — findings ride the inbox, not the exit code (OPS-0581).

Usage:
  gmail-token-watch.py                  # probe + inbox alerts
  gmail-token-watch.py --no-alert       # evaluate + print, no board writes
  gmail-token-watch.py --selftest       # synthetic fixtures through evaluate()

Env: GMAIL_WATCH_SERVICE (gmail|calendar — preset selector),
     GMAIL_TOKEN_FILE, GMAIL_WATCH_STATE, GMAIL_WATCH_OFF,
     GMAIL_WATCH_PROFILE_URL, GMAIL_WATCH_NAME, GMAIL_WATCH_LABEL,
     GMAIL_WATCH_TAGS (csv), GMAIL_WATCH_WHAT, GMAIL_WATCH_CONSUMERS,
     GMAIL_WATCH_AUTH, GMAIL_WATCH_HOSTS (space-sep ssh aliases),
     GMAIL_WATCH_SCOPES, BOARD_API,
     GMAIL_TOKEN_WARN_AGE_D (5), GMAIL_TOKEN_BLIND_ALERT_D (5),
     GMAIL_WATCH_ALERT_REPEAT_H (24), GMAIL_WATCH_HTTP_TIMEOUT_S (30).
Every GMAIL_WATCH_* field env overrides its preset value; the
per-service defaults cover token path, state file, off switch, inbox
label/tags and every operator hint — a calendar job needs only
GMAIL_WATCH_SERVICE=calendar.
OFF SWITCH: `touch ~/.config/<watch-name>.off` — each run exits
silently while present (same contract as the other *-watch jobs).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

HOME = Path.home()

# Per-service presets — the probe mechanics (refresh grant + API
# profile liveness + consent-age fuse + blind window + deduped inbox +
# exit contract) are identical across Google OAuth grants; only the
# endpoints, labels and operator hints differ. GMAIL_WATCH_* envs
# override any field; GMAIL_WATCH_SERVICE picks the preset.
_PRESETS = {
    "gmail": {
        "name": "gmail-token-watch",
        "label": "Gmail OAuth token freshness",
        "tags": "ops,monitor,gmail,oauth,gmail-token-watch",
        "token_file": ".config/secrets/ada-gmail-token.json",
        "profile_url": "https://gmail.googleapis.com/gmail/v1/users/me/profile",
        "what": "gmail",
        "consumers": "statement-index/bank-fetch/mail-watch/mail-archive/doc-archive door",
        "auth": "scripts/ada/gmail-auth.py",
        "hosts": "tony-dell idc03",
        "scopes": "gmail.readonly+modify+send",
    },
    "calendar": {
        "name": "google-calendar-token-watch",
        "label": "Google Calendar OAuth token freshness",
        "tags": "ops,monitor,google-calendar,oauth,calendar-token-watch",
        "token_file": ".config/secrets/ada-google-calendar-token.json",
        "profile_url": "https://www.googleapis.com/calendar/v3/users/me/calendarList?maxResults=1",
        "what": "calendar",
        "consumers": "ada-ha calendar/tasks providers + tasks-report.py",
        "auth": "scripts/ada/google-calendar-auth.py",
        "hosts": "tony-dell mn01 tony-omen idc03",
        "scopes": "calendar.readonly+calendar.events+tasks",
    },
}

SERVICE = os.environ.get("GMAIL_WATCH_SERVICE", "gmail").strip().lower()
_preset = _PRESETS.get(SERVICE) or _PRESETS["gmail"]


def _env(key: str, default: str) -> str:
    v = os.environ.get(key)
    return v if v else default


WATCH_NAME = _env("GMAIL_WATCH_NAME", _preset["name"])
LABEL = _env("GMAIL_WATCH_LABEL", _preset["label"])
TAGS = [t.strip() for t in _env(
    "GMAIL_WATCH_TAGS", _preset["tags"]).split(",") if t.strip()]
TOKEN_FILE = Path(os.environ.get(
    "GMAIL_TOKEN_FILE", HOME / _preset["token_file"]))
STATE = Path(os.environ.get(
    "GMAIL_WATCH_STATE",
    HOME / ".local/state" / f"{WATCH_NAME}.json"))
OFF_PATH = Path(_env(
    "GMAIL_WATCH_OFF", f"~/.config/{WATCH_NAME}.off")).expanduser()
PROFILE_URL = _env("GMAIL_WATCH_PROFILE_URL", _preset["profile_url"])
WHAT = _env("GMAIL_WATCH_WHAT", _preset["what"])
CONSUMERS = _env("GMAIL_WATCH_CONSUMERS", _preset["consumers"])
AUTH_SCRIPT = _env("GMAIL_WATCH_AUTH", _preset["auth"])
TOKEN_HOSTS = _env("GMAIL_WATCH_HOSTS", _preset["hosts"])
SCOPE_HINT = _env("GMAIL_WATCH_SCOPES", _preset["scopes"])
BOARD_API = os.environ.get(
    "BOARD_API", "https://idc03.taila0626a.ts.net:10000").rstrip("/")
WARN_AGE_D = float(os.environ.get("GMAIL_TOKEN_WARN_AGE_D", "5"))
BLIND_ALERT_D = float(os.environ.get("GMAIL_TOKEN_BLIND_ALERT_D", "5"))
ALERT_REPEAT_H = float(os.environ.get("GMAIL_WATCH_ALERT_REPEAT_H", "24"))
HTTP_TIMEOUT_S = float(os.environ.get("GMAIL_WATCH_HTTP_TIMEOUT_S", "30"))


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


def parse_ts(s) -> "datetime | None":
    if not s:
        return None
    try:
        d = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except Exception:
        return None


def load_state() -> dict:
    try:
        st = json.loads(STATE.read_text())
        return st if isinstance(st, dict) else {}
    except Exception:
        return {}


def save_state(st: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_name(STATE.name + ".tmp")
    tmp.write_text(json.dumps(st, indent=1, sort_keys=True))
    tmp.replace(STATE)


def token_meta(path: Path) -> dict:
    """Read the token file -> {present, fp, consent_at, mtime, err}.
    fp is sha256(refresh_token)[:8] — the secret itself is never stored."""
    meta = {"present": False, "fp": None, "consent_at": None,
            "mtime": None, "err": None}
    try:
        st = path.stat()
    except FileNotFoundError:
        meta["err"] = "missing-file"
        return meta
    except Exception as e:
        meta["err"] = f"{type(e).__name__}: {e}"
        return meta
    meta["present"] = True
    meta["mtime"] = st.st_mtime
    try:
        data = json.loads(path.read_text())
    except Exception as e:
        meta["err"] = f"unparseable: {type(e).__name__}"
        return meta
    rt = data.get("refresh_token") or ""
    meta["fp"] = hashlib.sha256(rt.encode()).hexdigest()[:8] if rt else None
    ca = data.get("consented_at")
    if ca:
        meta["consent_at"] = str(ca)
    elif meta["mtime"]:
        meta["consent_at"] = iso(datetime.fromtimestamp(
            meta["mtime"], tz=timezone.utc))
    for k in ("client_id", "client_secret", "refresh_token"):
        if not data.get(k):
            meta["err"] = f"missing-field:{k}"
            return meta
    return meta


def _post_form(url: str, form: dict):
    req = urllib.request.Request(
        url, data=urllib.parse.urlencode(form).encode(),
        headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT_S) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            body = json.loads(e.read() or b"{}")
        except Exception:
            body = {}
        return e.code, body
    except Exception as e:
        return -1, {"error": f"{type(e).__name__}: {e}"}


def probe_token(path: Path) -> dict:
    """Live probe: refresh grant + service profile liveness.
    -> {status: ok|dead|error|warn, detail}."""
    meta = token_meta(path)
    if not meta["present"] or meta["err"]:
        return {"status": "error", "detail": meta["err"] or "unreadable",
                "meta": meta}
    try:
        data = json.loads(path.read_text())
    except Exception as e:
        return {"status": "error", "detail": f"unparseable: {e}",
                "meta": meta}
    uri = data.get("token_uri") or "https://oauth2.googleapis.com/token"
    st, body = _post_form(uri, {
        "grant_type": "refresh_token",
        "client_id": data["client_id"],
        "client_secret": data["client_secret"],
        "refresh_token": data["refresh_token"],
    })
    if st == 200 and body.get("access_token"):
        # refresh grant alive — confirm the service API still accepts
        # the token (scope revocation shows up here, not at refresh).
        prof_st, prof = _get_json(PROFILE_URL, body["access_token"])
        detail = {"email": (prof or {}).get("emailAddress"),
                  "profile_http": prof_st}
        if prof_st in (401, 403):
            return {"status": "warn", "detail": detail, "meta": meta}
        return {"status": "ok", "detail": detail, "meta": meta}
    err = str(body.get("error") or body.get("error_description") or "")
    low = err.lower()
    if "invalid_grant" in low or "invalid_client" in low or st == 401:
        return {"status": "dead",
                "detail": {"http": st, "error": err[:160]}, "meta": meta}
    return {"status": "error",
            "detail": {"http": st, "error": err[:160]}, "meta": meta}


def _get_json(url: str, token: str):
    req = urllib.request.Request(
        url, headers={"Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT_S) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except Exception:
            return e.code, {}
    except Exception as e:
        return -1, {"error": f"{type(e).__name__}: {e}"}


# --- judging ------------------------------------------------------------------

def evaluate(probe: dict, st: dict, now: "datetime") -> tuple[list, dict]:
    """-> (findings [(cond, priority, text)], state_mutations dict).

    probe = probe_token() result; st = persisted state; now = aware dt.
    Pure — no IO — so tests/ops/test_gmail_token_watch.py can drive it.
    """
    findings: list = []
    upd: dict = {}
    meta = probe.get("meta") or {}
    status = probe.get("status")
    grants = dict(st.get("grants") or {})
    fp = meta.get("fp")

    # Anchor the consent-age fuse per token fingerprint. A new fp means a
    # fresh consent (gmail-auth.py rewrite); reuse the recorded consent_at
    # for known fps so secrets-converge mtime rewrites can't fake youth.
    consent_at = None
    if fp:
        g = grants.get(fp) or {}
        consent_at = g.get("consent_at") or meta.get("consent_at")
        if not g:
            grants[fp] = {"consent_at": meta.get("consent_at"),
                          "first_seen": iso(now)}
        upd["grants"] = grants

    cat = parse_ts(consent_at)
    age_d = ((now - cat).total_seconds() / 86400.0) if cat else None

    last_ok = parse_ts(st.get("last_ok_at"))
    # Blind-window anchor: last verified refresh, re-anchored to the
    # consent moment when the grant itself changed (new fuse, unknown
    # liveness until the next successful probe).
    blind_anchor = last_ok
    if fp and st.get("token_fp") and fp != st.get("token_fp"):
        blind_anchor = cat or last_ok
    blind_d = ((now - blind_anchor).total_seconds() / 86400.0) \
        if blind_anchor else None

    host = os.uname().nodename.split(".")[0]
    token_path = str(TOKEN_FILE)
    hosts_arg = " ".join(f"--host {h}" for h in TOKEN_HOSTS.split())

    if not meta.get("present"):
        findings.append((
            "token-missing", "high",
            f"{WATCH_NAME}@{host}: {token_path} absent — every {WHAT} "
            f"consumer on this host is dead ({CONSUMERS}). Re-provision "
            f"via {AUTH_SCRIPT}."))
        upd["last_status"] = "missing"
        return findings, upd

    if meta.get("err"):
        findings.append((
            "token-malformed", "high",
            f"{WATCH_NAME}@{host}: {token_path} {meta['err']} — "
            f"token file incomplete/corrupt; re-run {AUTH_SCRIPT}."))
        upd["last_status"] = "malformed"
        return findings, upd

    if status == "dead":
        det = probe.get("detail") or {}
        findings.append((
            "token-dead", "high",
            f"{WATCH_NAME}@{host}: refresh grant REJECTED "
            f"(http={det.get('http')} {det.get('error')}) — token dead, "
            f"{WHAT} consumers failing NOW. Re-consent: "
            f"{AUTH_SCRIPT} [--manual] then {hosts_arg}. fp=" + str(fp)))
        upd["last_status"] = "dead"
        return findings, upd

    if status == "error":
        det = probe.get("detail") or {}
        upd["last_status"] = "error"
        if blind_d is not None and blind_d > BLIND_ALERT_D:
            findings.append((
                "blind-window", "high",
                f"{WATCH_NAME}@{host}: no successful refresh in "
                f"{blind_d:.1f}d (> {BLIND_ALERT_D:g}d) and the probe is "
                f"still failing ({det}) — the token may have died "
                "silently inside the blind window. Check this host's "
                "network/Google reachability, then re-probe."))
        return findings, upd

    # status ok|warn — refresh grant succeeded.
    upd["last_ok_at"] = iso(now)
    upd["token_fp"] = fp
    upd["last_status"] = status
    if status == "warn":
        det = probe.get("detail") or {}
        findings.append((
            "token-scope", "medium",
            f"{WATCH_NAME}@{host}: refresh OK but service profile "
            f"rejected (http={det.get('profile_http')}) — access token "
            "works yet the API denies it; check granted scopes vs "
            f"{SCOPE_HINT}."))
    elif blind_d is not None and blind_d > BLIND_ALERT_D:
        findings.append((
            "blind-recovered", "medium",
            f"{WATCH_NAME}@{host}: refresh succeeded after "
            f"{blind_d:.1f}d blind (> {BLIND_ALERT_D:g}d) — token alive "
            "but consumers may have failed silently while probes "
            f"errored; check {WHAT} job logs for the gap."))
    if age_d is not None and age_d > WARN_AGE_D:
        fuse_left = max(0.0, 7.0 - age_d)
        findings.append((
            "token-age", "medium",
            f"{WATCH_NAME}@{host}: consent ~{age_d:.1f}d ago "
            f"(fp={fp}) — Testing-mode fuse leaves ~{fuse_left:.1f}d "
            "before the refresh token dies (7d rule; consent screen "
            "published 2026-12-18 — a post-publish grant should be "
            f"durable, re-run {AUTH_SCRIPT} to mint one)."))
    return findings, upd


# --- sinks --------------------------------------------------------------------

def file_inbox(text: str, priority: str = "high") -> bool:
    body = {"text": text, "label": LABEL, "priority": priority,
            "tags": TAGS, "owner": "tony"}
    try:
        req = urllib.request.Request(
            f"{BOARD_API}/inbox", data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=20) as r:
            return 200 <= r.status < 300
    except Exception as e:
        sys.stderr.write(f"{WATCH_NAME}: inbox post failed: {e}\n")
        return False


def recently_alerted(st: dict, cond: str) -> bool:
    try:
        at = parse_ts((st.get("alerts") or {}).get(cond, ""))
        return bool(at) and (
            now_utc() - at).total_seconds() < ALERT_REPEAT_H * 3600
    except Exception:
        return False


SELFTEST = [
    # (name, token_meta, probe_status, state, expect_conds)
    ("dead-token", {"present": True, "fp": "aaaa1111",
                    "consent_at": "2026-12-15T10:00:00+00:00",
                    "mtime": 0, "err": None},
     "dead", {}, {"token-dead"}),
    ("missing-file", {"present": False, "fp": None, "consent_at": None,
                      "mtime": None, "err": "missing-file"},
     "error", {}, {"token-missing"}),
    ("ok-fresh", {"present": True, "fp": "aaaa1111",
                  "consent_at": "2026-12-17T10:00:00+00:00",
                  "mtime": 0, "err": None},
     "ok", {}, set()),
    ("ok-old-consent-warns", {"present": True, "fp": "aaaa1111",
                              "consent_at": "2026-12-10T10:00:00+00:00",
                              "mtime": 0, "err": None},
     "ok", {}, {"token-age"}),
    ("blind-window", {"present": True, "fp": "aaaa1111",
                      "consent_at": "2026-12-01T10:00:00+00:00",
                      "mtime": 0, "err": None},
     "error", {"last_ok_at": "2026-12-10T00:00:00+00:00"},
     {"blind-window"}),
    ("blind-recovers", {"present": True, "fp": "aaaa1111",
                        "consent_at": "2026-12-01T10:00:00+00:00",
                        "mtime": 0, "err": None},
     "ok", {"last_ok_at": "2026-12-10T00:00:00+00:00"},
     {"blind-recovered", "token-age"}),
]


def selftest() -> int:
    now = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)
    fails = 0
    for name, meta, status, st, expect in SELFTEST:
        probe = {"status": status, "detail": {}, "meta": meta}
        findings, _ = evaluate(probe, dict(st), now)
        got = {c for c, _, _ in findings}
        ok = got == expect
        print(f"{'ok  ' if ok else 'FAIL'} {name}: {sorted(got)}")
        if not ok:
            fails += 1
    return 1 if fails else 0


def main() -> int:
    global TOKEN_FILE, STATE, BOARD_API, WARN_AGE_D, BLIND_ALERT_D
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--no-alert", action="store_true",
                    help="evaluate + print verdict, no board writes")
    ap.add_argument("--selftest", action="store_true",
                    help="run synthetic fixtures through evaluate()")
    ap.add_argument("--token-file", default=str(TOKEN_FILE))
    ap.add_argument("--state", default=str(STATE))
    ap.add_argument("--board-api", default=BOARD_API)
    args = ap.parse_args()
    if args.selftest:
        return selftest()
    if SERVICE not in _PRESETS:
        print(f"{WATCH_NAME}: unknown GMAIL_WATCH_SERVICE={SERVICE!r} "
              f"(known: {', '.join(sorted(_PRESETS))})", file=sys.stderr)
        return 2
    if OFF_PATH.exists():
        print(f"{WATCH_NAME}: off switch present — exiting")
        return 0
    TOKEN_FILE = Path(args.token_file).expanduser()
    STATE = Path(args.state).expanduser()
    BOARD_API = args.board_api.rstrip("/")

    st = load_state()
    probe = probe_token(TOKEN_FILE)
    findings, upd = evaluate(probe, st, now_utc())

    st["runs"] = int(st.get("runs", 0)) + 1
    st["last_run_at"] = iso(now_utc())
    for k, v in upd.items():
        st[k] = v

    rc = 0
    alerts = st.setdefault("alerts", {})
    for cond, priority, text in findings:
        if args.no_alert:
            rc = 1 if priority == "high" else rc
            print(f"FINDING {cond} [{priority}]: {text}")
            continue
        if recently_alerted(st, cond):
            print(f"alert muted (deduped): {cond}")
            continue
        if file_inbox(text, priority):
            alerts[cond] = iso(now_utc())
            print(f"alert filed: {cond}")
            if priority == "high":
                rc = 1
        else:
            rc = 1
            print(f"alert FAILED to file: {cond}", file=sys.stderr)

    # Cleared conditions leave the dedup map so a relapse re-alerts.
    active = {c for c, _, _ in findings}
    for cond in list(alerts):
        if cond not in active:
            alerts.pop(cond, None)
            print(f"recovered (silent): {cond}")

    if not findings:
        det = probe.get("detail") or {}
        print(f"ok — token refreshes"
              + (f" ({det.get('email')})" if det.get("email") else "")
              + f"; {len(findings)} finding(s)")
    save_state(st)
    return rc


if __name__ == "__main__":
    sys.exit(main())

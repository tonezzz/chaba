#!/usr/bin/env python3
"""gmail OAuth token freshness watchdog.

Card gmail-oauth-token-expires-every-7-days-t-a91796 (AUD-2619).
scripts/ada/gmail-auth.py mints ~/.config/secrets/ada-gmail-token.json
against GCP project 517766007004 whose OAuth consent screen is still in
Testing status — refresh tokens die 7 days after issuance (the 2026-12-13
outage; token minted 12-05/06 died 12-13 while gmail-statement-index +
gmail-mail-watch exercised it daily, so expiry is from issuance, not
sliding). This watcher gives early warning instead of silent breakage.

Checks (stdlib only, two HTTPS calls max):
  * token-missing — file absent/unreadable/not JSON/missing keys
  * token-dead    — refresh_token grant rejected (invalid_grant &
                    friends) or the minted access_token gets 401/403
                    from the Gmail profile endpoint (gmail.py whoami)
  * probe-error   — transport/5xx/non-auth failure: token state
                    unverifiable, alerted separately so a Google-side
                    blip is not misreported as a dead token
  * token-aging   — token file mtime older than --max-age-days
                    (default 5): consent is >5d old, so a Testing-mode
                    refresh token dies within ~2 days. mtime is the
                    issuance proxy — re-consent rewrites the file and
                    gmail-auth.py --host scp lands it ~seconds later.
                    SKIP this check entirely when the consent screen is
                    published (tokens no longer expire): drop
                    ~/.config/gmail-token-durable or set
                    GMAIL_TOKEN_DURABLE=1 — the dead/missing/probe
                    checks keep running.

Alerts: deduped board-api /inbox entries, at most one per condition per
--repeat-h (default 20h — the job runs daily, so <=1 entry/day while a
condition persists). Recovery is silent + journaled.

Exit 0 on completed checks, including alerts (OPS-0581 contract);
findings ride the board inbox, not the exit code. A crashed run still
fails the unit -> job-health-sweep.

Env: GMAIL_TOKEN_FILE (default ~/.config/secrets/ada-gmail-token.json),
     GMAIL_TOKEN_MAX_AGE_DAYS (default 5; 0 disables the age check),
     GMAIL_TOKEN_DURABLE (1 skips the age check), BOARD_API,
     GMAIL_TOKEN_URI / GMAIL_PROFILE_URI (endpoint overrides — test
     stubs only, never set in the rendered unit).
"""
import argparse
import datetime as dt
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

TOKEN_FILE = Path.home() / ".config/secrets/ada-gmail-token.json"
DURABLE_MARKER = Path.home() / ".config/gmail-token-durable"
STATE = Path.home() / ".local/state/gmail-token-watch.json"
BOARD_API = "https://idc03.taila0626a.ts.net:10000"
TOKEN_URI = os.environ.get(
    "GMAIL_TOKEN_URI", "https://oauth2.googleapis.com/token")
GMAIL_PROFILE = os.environ.get(
    "GMAIL_PROFILE_URI",
    "https://gmail.googleapis.com/gmail/v1/users/me/profile")
LABEL = "Gmail OAuth token unhealthy — re-consent needed"
TAGS = ["ops", "monitor", "gmail", "oauth", "gmail-token-watch"]
REMEDY = ("re-run `python3 scripts/ada/gmail-auth.py` on a host signed "
          "into tonezzzz@gmail.com (then --host tony-dell --host idc03), "
          "or publish the consent screen in GCP project 517766007004 to "
          "make refresh tokens durable")
# token-endpoint errors that mean the refresh token itself is dead —
# anything else (5xx, transport) is probe-error, not token-dead.
DEAD_GRANT_ERRORS = {"invalid_grant", "unauthorized_client",
                     "invalid_client"}


def load_state(path: Path) -> dict:
    try:
        return json.loads(path.read_text())
    except Exception:
        return {}


def save_state(path: Path, st: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w") as f:
        f.write(json.dumps(st))
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(path)


def recently_alerted(st: dict, cond: str, repeat_h: float) -> bool:
    try:
        at = st.get("alerts", {}).get(cond)
        return bool(at) and (
            dt.datetime.now(dt.timezone.utc)
            - dt.datetime.fromisoformat(at)).total_seconds() < repeat_h * 3600
    except Exception:
        return False


def file_inbox(text: str, board_api: str) -> bool:
    body = {"text": text, "label": LABEL, "priority": "high",
            "tags": TAGS, "owner": "tony"}
    try:
        req = urllib.request.Request(
            f"{board_api}/inbox", data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=20) as r:
            return 200 <= r.status < 300
    except Exception as e:
        sys.stderr.write(f"gmail-token-watch: inbox post failed: {e}\n")
        return False


def _post_token(env: dict):
    """refresh_token grant -> token response dict. Raises _Probe for
    transport/HTTP failures; returns (tokens, dead_reason|None)."""
    req = urllib.request.Request(
        env.get("token_uri") or TOKEN_URI,
        data=urllib.parse.urlencode({
            "grant_type": "refresh_token",
            "client_id": env["client_id"],
            "client_secret": env["client_secret"],
            "refresh_token": env["refresh_token"],
        }).encode(),
        headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read()), None
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = json.loads(e.read() or b"{}").get("error", "")
        except Exception:
            pass
        if e.code in (400, 401) and detail in DEAD_GRANT_ERRORS:
            return None, f"refresh grant rejected: {detail} (http {e.code})"
        return None, f"token endpoint http {e.code} {detail or ''}".strip()
    except Exception as e:
        return None, f"token endpoint unreachable: {e}"


def _get_json(url: str, token: str):
    req = urllib.request.Request(
        url, headers={"Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read()), None
    except urllib.error.HTTPError as e:
        return None, f"gmail api http {e.code}"
    except Exception as e:
        return None, f"gmail api unreachable: {e}"


def probe(env: dict):
    """-> (cond|None, detail). cond is token-dead|probe-error|None."""
    tokens, err = _post_token(env)
    if err:
        dead = err.startswith("refresh grant rejected")
        return ("token-dead" if dead else "probe-error"), err
    access = tokens.get("access_token")
    if not access:
        return "probe-error", "refresh response had no access_token"
    profile, err = _get_json(GMAIL_PROFILE, access)
    if err:
        dead = "http 401" in err or "http 403" in err
        return ("token-dead" if dead else "probe-error"), err
    return None, (f"mailbox={profile.get('emailAddress')} "
                  f"messages={profile.get('messagesTotal')}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--token-file", type=Path, default=TOKEN_FILE)
    ap.add_argument("--state", type=Path, default=STATE)
    ap.add_argument("--durable-marker", type=Path, default=DURABLE_MARKER)
    ap.add_argument("--max-age-days", type=float,
                    default=float(os.environ.get(
                        "GMAIL_TOKEN_MAX_AGE_DAYS", "5")))
    ap.add_argument("--repeat-h", type=float, default=20.0)
    ap.add_argument("--board-api",
                    default=os.environ.get("BOARD_API", BOARD_API).rstrip("/"))
    ap.add_argument("--no-alert", action="store_true",
                    help="check only, print verdicts")
    args = ap.parse_args()

    st = load_state(args.state)
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    problems = []

    env = None
    try:
        env = json.loads(args.token_file.read_text())
        for k in ("client_id", "client_secret", "refresh_token"):
            if not env.get(k):
                raise ValueError(f"missing {k}")
    except FileNotFoundError:
        problems.append(("token-missing",
                         f"token file absent: {args.token_file}"))
    except Exception as e:
        problems.append(("token-missing",
                         f"token file unreadable ({e}): {args.token_file}"))

    if env is not None:
        cond, detail = probe(env)
        if cond:
            problems.append((cond, f"{cond}: {detail} — {REMEDY}"))
        else:
            st["last_ok"] = now
            st["last_detail"] = detail

        durable = (os.environ.get("GMAIL_TOKEN_DURABLE") == "1"
                   or args.durable_marker.exists())
        if args.max_age_days > 0 and not durable:
            age_d = (dt.datetime.now().timestamp()
                     - args.token_file.stat().st_mtime) / 86400.0
            if age_d > args.max_age_days:
                problems.append((
                    "token-aging",
                    f"token file is {age_d:.1f}d old > {args.max_age_days:g}d "
                    f"— Testing-mode refresh token dies at ~7d; {REMEDY}. "
                    "Once the GCP consent screen is published, drop "
                    f"{args.durable_marker} (or set GMAIL_TOKEN_DURABLE=1) "
                    "to silence this check"))

    rc = 0
    alerts = st.setdefault("alerts", {})
    for cond, text in problems:
        # OPS-0581: a completed check exits 0; alerts ride the inbox.
        if args.no_alert:
            print(f"ALERT {cond}: {text}")
            continue
        if recently_alerted(st, cond, args.repeat_h):
            print(f"alert muted (deduped): {cond}")
            continue
        if file_inbox(text, args.board_api):
            alerts[cond] = now
            print(f"alert filed: {cond}")
        else:
            print(f"alert FAILED to file: {cond}", file=sys.stderr)
    for cond in list(alerts):
        if not any(c == cond for c, _ in problems):
            print(f"recovered (silent): {cond}")
            del alerts[cond]

    if not problems:
        extra = ""
        if env is not None:
            try:
                age_d = (dt.datetime.now().timestamp()
                         - args.token_file.stat().st_mtime) / 86400.0
                extra = f", token age {age_d:.1f}d"
            except Exception:
                pass
        print(f"ok — gmail token refreshes + profile ok{extra}")
    elif args.no_alert:
        print(f"{len(problems)} problem(s) found (no-alert mode)")
    save_state(args.state, st)
    return rc


if __name__ == "__main__":
    sys.exit(main())

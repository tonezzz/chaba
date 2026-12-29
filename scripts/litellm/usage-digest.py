#!/usr/bin/env python3
"""usage-digest.py — daily LLM gateway usage digest (card
ansible-llm-key-inventory-verify-report, SEC-1689 P3).

Rolls LiteLLM spend + key budgets + live key probes into one markdown
note appended to the ada-cms-pages `llm-usage-digest` dossier via
board-api /report (pull-model — no ansible at report time; the job is
deployed by ssot.jobs.yml like every other scheduled unit).

Data sources:
  psql   podman exec litellm-db psql   — run on idc02 (default):
         LiteLLM_SpendLogs joined to LiteLLM_VerificationToken.token
         for key_alias attribution + LiteLLM_UserTable proxy cap row.
         The gateway backend moved idc03 -> idc02 on 2026-12-06
         (MEM-1879); on hosts without a local litellm-db container
         psql() falls back to `ssh $LITELLM_DB_SSH_HOST podman exec`
         (default idc02) so the idc03-declared job still works.
  api    LITELLM_MASTER_KEY fallback  — /key/list for budgets and
         /global/spend/models for spend when psql is unavailable
         (off-host runs; /global/spend/report is LiteLLM-Enterprise
         gated and 400s, /global/spend/models returns lifetime
         per-model totals — spend rows then carry "?" keys with no
         alias join, no window filter, no calls/tokens).
  probes GET {GW}/v1/models per LITELLM_KEY_* in
         ~/.config/secrets/litellm-keys.env — read-only auth check,
         fingerprinted last-6 only, secrets never printed.

Output: JSON summary to stdout; with --publish (default on the timer)
POSTs the note to board-api /report. --dry-run prints without posting.

    python3 scripts/litellm/usage-digest.py                 # json stdout
    python3 scripts/litellm/usage-digest.py --dry-run       # + markdown, no post
    python3 scripts/litellm/usage-digest.py --days 7        # wider spend window
    python3 scripts/litellm/usage-digest.py --selftest

Env: LITELLM_URL, LITELLM_MASTER_KEY, LITELLM_DB_CONTAINER,
     LITELLM_DB_SSH_HOST, BOARD_API, MDDB_BASE_URL,
     USAGE_DIGEST_SLUG, USAGE_DIGEST_STATE.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import shlex
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

ICT = datetime.timezone(datetime.timedelta(hours=7))
GW = os.environ.get("LITELLM_URL", "http://100.102.134.91:4000").rstrip("/")
MASTER = os.environ.get("LITELLM_MASTER_KEY", "")
DB_CONTAINER = os.environ.get("LITELLM_DB_CONTAINER", "litellm-db")
DB_SSH_HOST = os.environ.get("LITELLM_DB_SSH_HOST", "idc02")
BOARD_API = os.environ.get(
    "BOARD_API", "https://idc03.taila0626a.ts.net:10000").rstrip("/")
MDDB = os.environ.get(
    "MDDB_BASE_URL", "http://100.102.134.91:11027/v1").rstrip("/")
SLUG = os.environ.get("USAGE_DIGEST_SLUG", "llm-usage-digest")
KEYS_ENV = Path(os.environ.get(
    "USAGE_DIGEST_KEYS_ENV",
    "~/.config/secrets/litellm-keys.env")).expanduser()

SPEND_SQL = """
SELECT coalesce(vt.key_alias, 'unmapped:' || left(s.api_key, 10)),
       s.model, count(*) AS calls,
       round(sum(s.spend)::numeric, 4) AS spend_usd,
       sum(s.total_tokens) AS tokens
FROM "LiteLLM_SpendLogs" s
LEFT JOIN "LiteLLM_VerificationToken" vt ON vt.token = s.api_key
WHERE s."startTime" >= now() - interval '{days} days'
GROUP BY 1, 2 ORDER BY spend_usd DESC;
"""

ALIAS_SQL = """
SELECT coalesce(key_alias, '<unnamed>'), token
FROM "LiteLLM_VerificationToken";
"""

BUDGET_SQL = """
SELECT 'proxy-wide', max_budget, budget_duration,
       round(spend::numeric, 4), budget_reset_at
FROM "LiteLLM_UserTable" WHERE user_id = 'litellm-proxy-budget'
UNION ALL
SELECT coalesce(key_alias,'<unnamed>'), max_budget, budget_duration,
       round(spend::numeric, 4), budget_reset_at
FROM "LiteLLM_VerificationToken" ORDER BY 1;
"""

CLASSES = {200: "ok", 400: "bad-request", 401: "invalid", 402: "billing-dead",
           403: "denied", 404: "no-route", 429: "capped",
           500: "upstream-error", 503: "upstream-error"}


def psql(sql: str, timeout: int = 30) -> str:
    args = ["podman", "exec", DB_CONTAINER, "psql", "-U", "litellm",
            "-d", "litellm", "-At", "-F", "|", "-c", sql]
    out = subprocess.run(args, capture_output=True, text=True,
                         timeout=timeout)
    if out.returncode != 0 and DB_SSH_HOST:
        # litellm-db lives on idc02 since the 2026-12-06 gateway move;
        # reach it over ssh when there's no local container. shlex.join
        # keeps the SQL intact through the remote shell re-parse.
        remote = shlex.join(args)
        out = subprocess.run(
            ["ssh", "-o", "BatchMode=yes",
             "-o", f"ConnectTimeout={min(timeout, 15)}",
             DB_SSH_HOST, remote],
            capture_output=True, text=True, timeout=timeout + 15)
    if out.returncode != 0:
        raise RuntimeError(out.stderr.strip()[:200])
    return out.stdout


def key_aliases() -> dict:
    """token-hash -> alias, plus alias -> token for probe labeling."""
    m = {}
    try:
        for line in psql(ALIAS_SQL).strip().splitlines():
            alias, token = (line.split("|") + [""] * 2)[:2]
            if token:
                m[token] = alias
    except Exception:
        pass
    return m


def spend_rows(days: int) -> tuple[list[dict], str]:
    try:
        rows = []
        for line in psql(SPEND_SQL.format(days=days)).strip().splitlines():
            alias, model, calls, spend, toks = \
                (line.split("|") + ["0"] * 5)[:5]
            rows.append({"key": alias, "model": model,
                         "calls": int(calls or 0),
                         "spend_usd": float(spend or 0),
                         "tokens": int(toks or 0)})
        return rows, "postgres:LiteLLM_SpendLogs"
    except Exception as e:
        if not MASTER:
            raise RuntimeError(
                f"psql failed ({e}) and no LITELLM_MASTER_KEY for API fallback")
        # API fallback: /global/spend/report is LiteLLM-Enterprise-gated
        # (400 on OSS); /global/spend/models is OSS but returns lifetime
        # per-model totals — no window filter, no calls/tokens, no keys.
        req = urllib.request.Request(
            f"{GW}/global/spend/models",
            headers={"Authorization": f"Bearer {MASTER}"})
        with urllib.request.urlopen(req, timeout=30) as r:
            data = json.loads(r.read())
        rows = []
        for grp in (data or []):
            rows.append({"key": "?", "model": grp.get("model", "?"),
                         "calls": 0,
                         "spend_usd": float(grp.get("total_spend", 0)),
                         "tokens": 0})
        return rows, "admin:/global/spend/models(lifetime)"


def budget_rows() -> list[dict]:
    try:
        rows = []
        for line in psql(BUDGET_SQL).strip().splitlines():
            alias, cap, dur, spend, reset = \
                (line.split("|") + [""] * 5)[:5]
            cap_f = float(cap) if cap else None
            spend_f = float(spend or 0)
            rows.append({"key": alias, "max_budget": cap_f,
                         "duration": dur or "-", "spend": spend_f,
                         "pct": (spend_f / cap_f * 100) if cap_f else None,
                         "reset": reset or "-"})
        return rows
    except Exception:
        if not MASTER:
            return []
        req = urllib.request.Request(
            f"{GW}/key/list", headers={"Authorization": f"Bearer {MASTER}"})
        with urllib.request.urlopen(req, timeout=30) as r:
            keys = json.loads(r.read()).get("keys", [])
        out = []
        for tok in keys:
            req2 = urllib.request.Request(
                f"{GW}/key/info?key={tok}",
                headers={"Authorization": f"Bearer {MASTER}"})
            try:
                with urllib.request.urlopen(req2, timeout=15) as r2:
                    i = json.loads(r2.read()).get("info", {})
            except Exception:
                continue
            cap = i.get("max_budget")
            spend = float(i.get("spend") or 0)
            out.append({"key": i.get("key_alias") or "<unnamed>",
                        "max_budget": cap, "duration":
                        i.get("budget_duration") or "-",
                        "spend": spend,
                        "pct": (spend / cap * 100) if cap else None,
                        "reset": i.get("budget_reset_at") or "-"})
        return out


def probe_keys(alias_by_token: dict) -> list[dict]:
    """GET /v1/models per LITELLM_KEY_* — read-only auth probe."""
    if not KEYS_ENV.is_file():
        return []
    out = []
    for line in KEYS_ENV.read_text().splitlines():
        line = line.strip()
        if not line.startswith("LITELLM_KEY") or "=" not in line:
            continue
        name, _, val = line.partition("=")
        val = val.strip().strip('"').strip("'")
        if not val.startswith("sk-"):
            continue
        tok = hashlib.sha256(val.encode()).hexdigest()
        try:
            req = urllib.request.Request(
                f"{GW}/v1/models",
                headers={"Authorization": f"Bearer {val}"})
            with urllib.request.urlopen(req, timeout=20) as r:
                status = r.status
        except urllib.error.HTTPError as e:
            status = e.code
        except Exception:
            status = -1
        out.append({"slot": KEYS_ENV.name, "var": name,
                    "alias": alias_by_token.get(tok, "?"),
                    "fp": "…" + val[-6:],
                    "status": status,
                    "class": CLASSES.get(status, f"http-{status}")})
    return out


def fmt_usd(v: float) -> str:
    return f"${v:.4f}" if v < 0.01 else f"${v:.2f}"


def build_note(rep: dict) -> str:
    now = datetime.datetime.now(ICT).strftime("%Y-%m-%d %H:%M %Z")
    lines = [
        f"## llm-usage-digest — {now}",
        "",
        f"Window: trailing {rep['days']}d · source `{rep['source']}` · "
        f"gateway `{GW}`",
        "",
        f"**Total spend: {fmt_usd(rep['total_usd'])}** "
        f"({sum(r['calls'] for r in rep['rows'])} calls)",
        "",
        "### Spend by key x model (top 25)",
        "",
        "| key | model | calls | tokens | spend |",
        "|---|---|---|---|---|",
    ]
    for r in rep["rows"][:25]:
        lines.append(f"| {r['key']} | {r['model']} | {r['calls']} "
                     f"| {r['tokens']} | {fmt_usd(r['spend_usd'])} |")
    if not rep["rows"]:
        lines.append("| – | – | 0 | 0 | $0 |")
    lines += ["", "### Key budgets (LiteLLM_VerificationToken + proxy-wide)", "",
              "| key | window | cap | spend | used | reset |",
              "|---|---|---|---|---|---|"]
    for b in rep["budgets"]:
        cap = f"${b['max_budget']:g}" if b["max_budget"] is not None \
            else "uncapped"
        pct = f"{b['pct']:.0f}%" if b["pct"] is not None else "–"
        flag = " ⚠" if (b["pct"] or 0) >= 80 else ""
        lines.append(f"| {b['key']} | {b['duration']} | {cap} "
                     f"| {fmt_usd(b['spend'])} | {pct}{flag} | {b['reset']} |")
    if rep["probes"]:
        lines += ["", "### Virtual-key probes (GET /v1/models)", "",
                  "| var | alias | fp | status |",
                  "|---|---|---|---|"]
        for p in rep["probes"]:
            lines.append(f"| {p['var']} | {p['alias']} | {p['fp']} "
                         f"| {p['status']} ({p['class']}) |")
    return "\n".join(lines) + "\n"


def _mddb_get_page() -> str:
    """Existing dossier body for append-merge; '' when absent/unreachable
    (MDDB reads are unauthenticated tailnet GETs — writes still go
    through board-api)."""
    try:
        req = urllib.request.Request(
            f"{MDDB}/get", data=json.dumps(
                {"collection": "ada-cms-pages", "key": SLUG,
                 "lang": "en"}).encode(),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=15) as r:
            doc = json.loads(r.read())
        if isinstance(doc, dict):
            return doc.get("contentMd") or ""
        return ""
    except Exception:
        return ""


def _trim_sections(content: str, budget: int = 150_000) -> str:
    """Drop oldest `## llm-usage-digest — ` sections until under budget
    (board-api truncates content_md at 200KB)."""
    marker = "## llm-usage-digest — "
    first = content.find(marker)
    while len(content) > budget:
        second = content.find(marker, first + len(marker))
        if second == -1:
            break
        content = content[:first] + content[second:]
    return content


def post_report(note: str) -> dict:
    # /report note-mode collapses text to a one-line session-log bullet —
    # wrong shape for a markdown digest, and 400s while the page doesn't
    # exist. Create-mode upserts the dossier; merge with the existing
    # body so daily runs accumulate as dated sections.
    prior = _mddb_get_page()
    content = (prior.rstrip() + "\n\n" + note) if prior.strip() \
        else "# LLM Usage Digest\n\n" + note
    content = _trim_sections(content)
    body = {"slug": SLUG, "title": "LLM Usage Digest",
            "content_md": content, "lang": "en"}
    req = urllib.request.Request(
        f"{BOARD_API}/report", data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def run(days: int, publish: bool) -> dict:
    aliases = key_aliases()
    rows, source = spend_rows(days)
    budgets = budget_rows()
    probes = probe_keys(aliases)
    rep = {"run": datetime.datetime.now(datetime.timezone.utc)
           .isoformat(timespec="seconds"),
           "days": days, "source": source,
           "total_usd": round(sum(r["spend_usd"] for r in rows), 6),
           "rows": rows, "budgets": budgets, "probes": probes}
    rep["note_md"] = build_note(rep)
    if publish:
        rep["posted"] = post_report(rep["note_md"])
    return rep


def selftest() -> int:
    rep = {"run": "selftest", "days": 1, "source": "fixture",
           "total_usd": 1.5,
           "rows": [{"key": "chaba", "model": "gemini-3.5-flash-lite",
                     "calls": 3, "spend_usd": 1.5, "tokens": 900}],
           "budgets": [{"key": "chaba", "max_budget": 40.0,
                        "duration": "30d", "spend": 12.0,
                        "pct": 30.0, "reset": "2026-12-20"}],
           "probes": [{"slot": "litellm-keys.env", "var": "LITELLM_KEY_CHABA",
                       "alias": "chaba", "fp": "…vxM1xw",
                       "status": 200, "class": "ok"}]}
    rep["note_md"] = build_note(rep)
    assert "llm-usage-digest" in rep["note_md"]
    assert "chaba" in rep["note_md"] and "gemini-3.5-flash-lite" in rep["note_md"]
    assert "30%" in rep["note_md"] and "200 (ok)" in rep["note_md"]
    print("selftest ok")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--days", type=int, default=1,
                    help="spend window in days (default 1)")
    ap.add_argument("--dry-run", action="store_true",
                    help="print markdown, do not post to board-api")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()
    if args.selftest:
        return selftest()
    rep = run(args.days, publish=not args.dry_run)
    slim = {k: v for k, v in rep.items() if k != "note_md"}
    print(json.dumps(slim, indent=2))
    if args.dry_run:
        print("\n" + rep["note_md"])
    return 0


if __name__ == "__main__":
    sys.exit(main())

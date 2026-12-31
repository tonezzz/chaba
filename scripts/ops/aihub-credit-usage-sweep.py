#!/usr/bin/env python3
"""AI Hub credit/usage sweep — enqueue page captures, wait, evaluate dumps.

Drives the AI Hub extension command channel on a host running the
page-dump bridge (tony-dell): writes navigate_capture commands into
~/.local/ai-hub/commands.json, waits for the extension to consume them
(1-min alarm poll + navigation + render delay), then reads the freshest
page-dump per slug and evaluates credit/usage thresholds.

Checks (defaults):
  gemini_rate_limits  aistudio rate-limit page — tier, credit-depleted banner
  gcp_billing         console billing accounts — non-Active status
  gcp_quotas          iam-admin quotas — any metric >= --quota-warn-pct
  devin_usage         settings/usage — daily/weekly quota %, remaining balance

Exit codes:
  0 = all checks ok
  1 = at least one warn
  2 = at least one crit
  3 = error (bridge down, extension not consuming, missing/invalid dumps)

Examples:
  python3 scripts/ops/aihub-credit-usage-sweep.py                      # auto: local bridge or ssh tony-dell
  python3 scripts/ops/aihub-credit-usage-sweep.py --host tony-dell
  python3 scripts/ops/aihub-credit-usage-sweep.py --local --dry-run    # print commands, don't enqueue
"""
from __future__ import annotations

import argparse
import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

BRIDGE = "http://127.0.0.1:9876"
DUMPS_DIR = "~/.local/ai-hub/page-dumps"
COMMANDS_FILE = "~/.local/ai-hub/commands.json"
CONFIG_FILE = "~/.local/ai-hub/config.json"
STATE_FILE = "~/.local/state/aihub-sweep/latest.json"
ALERTS_FILE = "~/.local/state/aihub-sweep/alerts.json"
SSH_OPTS = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=15"]
# board-api focus-inbox door (same sink embed-upstream-watch uses); the
# sweep's warn/crit findings are alerts, not broken activations — see the
# expected_alert_exit contract in ssot.jobs.yml + ALERT_EXIT_MARKERS in
# job-health-sweep.py.
BOARD_API = os.environ.get(
    "BOARD_API", "https://idc03.taila0626a.ts.net:10000").rstrip("/")
DEVIN_PACE_DAILY_CAP_PCT = int(os.environ.get(
    "DEVIN_PACE_DAILY_CAP_PCT", "25"))
DEVIN_PACE_WEEKLY_RESERVE_PCT = int(os.environ.get(
    "DEVIN_PACE_WEEKLY_RESERVE_PCT", "80"))
# On-demand balance alerting disabled by default (2026-12-31 policy:
# no on-demand top-up; operate strictly inside Pro $15/mo quota).
# Balance is still parsed into findings for _sync_devin_brake.
DEVIN_ALERT_ON_DEMAND_BALANCE = os.environ.get(
    "DEVIN_ALERT_ON_DEMAND_BALANCE", "0") == "1"
ALERT_REPEAT_S = 12 * 3600
ALERT_LABEL = "aihub-credit-usage-sweep"
# Graphical-session env keys borrowed for a chrome relaunch (the sweep
# unit itself has no DISPLAY — chrome needs the lxqt/gnome session's).
SESSION_ENV_KEYS = (
    "DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "DBUS_SESSION_BUS_ADDRESS",
    "XDG_RUNTIME_DIR", "XDG_SESSION_TYPE", "DESKTOP_SESSION",
    "XDG_CURRENT_DESKTOP",
)

# slug -> capture target. Slugs match the bridge config.json recipes so
# auto-capture and command captures land under the same dump names.
TARGETS: List[Dict[str, str]] = [
    {
        "slug": "gemini_rate_limits",
        "url": "https://aistudio.google.com/app/rate-limit"
        "?timeRange=last-28-days&project=gen-lang-client-0048587422",
        # tab_match: reuse a tab that drifted off the exact path (login
        # bounce, project switch) instead of spawning a new tab per run.
        "tab_match": "aistudio.google.com/app/rate-limit",
    },
    {"slug": "gcp_billing", "url": "https://console.cloud.google.com/billing",
     "tab_match": "console.cloud.google.com/billing"},
    {
        "slug": "gcp_quotas",
        "url": "https://console.cloud.google.com/iam-admin/quotas/list"
        "?project=gen-lang-client-0694401188",
        "tab_match": "console.cloud.google.com/iam-admin",
    },
    {
        "slug": "devin_usage",
        "url": "https://app.devin.ai/org/your-organization-d57d938b"
        "/settings/usage",
        "tab_match": "app.devin.ai/org/",
    },
]

LOGIN_MARKERS = (
    "sign in", "log in", "login", "sign-in", "create account",
    "continue with google", "continue with github", "session expired",
    "access denied", "choose an account",
)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.isoformat()


class Target:
    """Execution context: local filesystem+HTTP, or remote via ssh."""

    def __init__(self, host: str):
        self.host = host
        self.local = host in ("", "local", "localhost", socket.gethostname().split(".")[0])

    # --- primitives -----------------------------------------------------
    def run(self, cmd: str, stdin: Optional[str] = None, timeout: int = 60) -> Tuple[int, str]:
        if self.local:
            r = subprocess.run(
                ["bash", "-c", cmd], input=stdin, capture_output=True,
                text=True, timeout=timeout,
            )
            return r.returncode, r.stdout
        r = subprocess.run(
            ["ssh", *SSH_OPTS, self.host, cmd], input=stdin,
            capture_output=True, text=True, timeout=timeout + 15,
        )
        return r.returncode, r.stdout

    def http_json(self, method: str, path: str, payload: Optional[dict] = None,
                  timeout: int = 30) -> Tuple[int, Any]:
        body = json.dumps(payload).encode() if payload is not None else None
        if self.local:
            headers = {"Content-Type": "application/json"}
            tok = self._local_token()
            if tok:
                headers["Authorization"] = f"Bearer {tok}"
            req = urllib.request.Request(
                BRIDGE + path, data=body, method=method, headers=headers)
            try:
                with urllib.request.urlopen(req, timeout=timeout) as r:
                    return r.status, json.loads(r.read() or b"{}")
            except Exception as e:
                return 0, {"error": str(e)}
        # remote: shell out to python3 on the target (curl may be absent);
        # the remote program reads auth_token from the deployed config.json
        # itself so the secret never crosses the ssh channel.
        remote = (
            "python3 -c 'import sys,json,os,urllib.request\n"
            "tok=\"\"\n"
            "try:\n"
            "    tok=json.load(open(os.path.expanduser(\"" + CONFIG_FILE + "\"))).get(\"auth_token\") or \"\"\n"
            "except Exception:\n"
            "    pass\n"
            "hdrs={\"Content-Type\":\"application/json\"}\n"
            "if tok: hdrs[\"Authorization\"]=\"Bearer \"+tok\n"
            "req=urllib.request.Request(\"http://127.0.0.1:9876" + path + "\","
            "data=" + ("sys.stdin.buffer.read()" if body else "None") + ","
            "method=\"" + method + "\","
            "headers=hdrs)\n"
            "print(urllib.request.urlopen(req,timeout=30).read().decode())'"
        )
        rc, out = self.run(remote, stdin=body.decode() if body else None, timeout=timeout)
        try:
            return (200 if rc == 0 else 0), json.loads(out or "{}")
        except Exception:
            return 0, {"error": out[:200] or f"ssh rc={rc}"}

    def _local_token(self) -> str:
        """auth_token from the local deployed bridge config ('' when the
        bridge runs unauthenticated — producers then omit the field)."""
        try:
            cfg = json.loads(
                Path(os.path.expanduser(CONFIG_FILE)).read_text())
            return str(cfg.get("auth_token") or "")
        except Exception:
            return ""

    # --- bridge operations ----------------------------------------------
    def health(self) -> bool:
        rc, out = self.run(
            "python3 -c 'import urllib.request,sys;"
            "print(urllib.request.urlopen(\"http://127.0.0.1:9876/health\",timeout=10).status)'",
            timeout=20,
        )
        return rc == 0 and "200" in out

    def _remote_py_stdin(self, program: str, stdin_text: str,
                         timeout: int = 30) -> bool:
        """Run a python program on the target with stdin_text on stdin.

        The program travels base64-encoded as argv so stdin stays free
        for the payload (works identically via bash -c locally and ssh remotely).
        """
        import base64
        b64 = base64.b64encode(program.encode()).decode()
        cmd = ("python3 -c \"import base64,sys;"
               "exec(base64.b64decode(sys.argv[1]).decode())\" " + b64)
        return self.run(cmd, stdin=stdin_text, timeout=timeout)[0] == 0

    def enqueue(self, commands: List[dict]) -> bool:
        """Merge commands into commands.json atomically (tmp + rename)."""
        program = (
            "import json,os,sys\n"
            "cmds=json.loads(sys.stdin.read())\n"
            "path=os.path.expanduser('" + COMMANDS_FILE + "')\n"
            "try: d=json.load(open(path))\n"
            "except Exception: d={'commands':[]}\n"
            "tok=None\n"
            "try:\n"
            "    tok=json.load(open(os.path.expanduser('" + CONFIG_FILE + "'))).get('auth_token')\n"
            "except Exception:\n"
            "    pass\n"
            "if tok:\n"
            "    for c in cmds:\n"
            "        if isinstance(c,dict): c.setdefault('token',tok)\n"
            "have={c.get('id') for c in d.get('commands',[])}\n"
            "d['commands']=[c for c in d.get('commands',[]) if isinstance(c,dict)]\n"
            "d['commands'] += [c for c in cmds if c.get('id') not in have]\n"
            "tmp=path+'.tmp'\n"
            "json.dump(d,open(tmp,'w'))\n"
            "os.replace(tmp,path)\n"
        )
        return self._remote_py_stdin(program, json.dumps(commands))

    def pending_ids(self) -> Optional[List[str]]:
        _, data = self.http_json("GET", "/commands")
        cmds = data.get("commands") if isinstance(data, dict) else None
        if cmds is None:
            return None
        return [c.get("id") for c in cmds if isinstance(c, dict)]

    def status(self) -> Dict[str, Any]:
        _, data = self.http_json("GET", "/status")
        return data if isinstance(data, dict) else {}

    def newest_dump(self, slug: str) -> Tuple[Optional[str], Optional[dict]]:
        """Return (path, parsed_json) of the newest dump for slug."""
        rc, out = self.run(
            f"ls -1t {DUMPS_DIR}/*_{slug}.json 2>/dev/null | head -1",
            timeout=30,
        )
        path = out.strip().splitlines()[0] if out.strip() else ""
        if not path:
            return None, None
        rc, raw = self.run(f"cat {path}", timeout=30)
        try:
            return path, json.loads(raw)
        except Exception:
            return path, None

    def write_state(self, payload: dict) -> None:
        program = (
            "import json,os,sys\n"
            "doc=sys.stdin.read()\n"
            "path=os.path.expanduser('" + STATE_FILE + "')\n"
            "os.makedirs(os.path.dirname(path),exist_ok=True)\n"
            "tmp=path+'.tmp'\n"
            "open(tmp,'w').write(doc+'\\n')\n"
            "os.replace(tmp,path)\n"
        )
        self._remote_py_stdin(program, json.dumps(payload, indent=2))

    # --- alert lane (board-api /inbox) ------------------------------------
    def board_post(self, path: str, payload: dict, timeout: int = 30) -> bool:
        """POST JSON to board-api on the target's network. Runs the same
        base64-argv python trick as _remote_py_stdin so it works over ssh."""
        program = (
            "import sys,json,urllib.request\n"
            "req=urllib.request.Request(" + repr(BOARD_API + path) + ","
            "data=sys.stdin.buffer.read(),method='POST',"
            "headers={'Content-Type':'application/json'})\n"
            "print(urllib.request.urlopen(req,timeout=25).status)"
        )
        return self._remote_py_stdin(program, json.dumps(payload),
                                     timeout=timeout)

    def read_alerts(self) -> Dict[str, str]:
        program = (
            "import json,os\n"
            "try: print(json.dumps(json.load(open(os.path.expanduser('"
            + ALERTS_FILE + "')))))\n"
            "except Exception: print('{}')"
        )
        import base64
        b64 = base64.b64encode(program.encode()).decode()
        cmd = ("python3 -c \"import base64,sys;"
               "exec(base64.b64decode(sys.argv[1]).decode())\" " + b64)
        rc, out = self.run(cmd, timeout=30)
        try:
            d = json.loads(out.strip().splitlines()[-1])
            return d if isinstance(d, dict) else {}
        except Exception:
            return {}

    def write_alerts(self, alerts: Dict[str, str]) -> None:
        program = (
            "import json,os,sys\n"
            "doc=sys.stdin.read()\n"
            "path=os.path.expanduser('" + ALERTS_FILE + "')\n"
            "os.makedirs(os.path.dirname(path),exist_ok=True)\n"
            "tmp=path+'.tmp'\n"
            "open(tmp,'w').write(doc+'\\n')\n"
            "os.replace(tmp,path)\n"
        )
        self._remote_py_stdin(program, json.dumps(alerts, indent=1))

    # --- chrome self-heal --------------------------------------------------
    def chrome_running(self) -> bool:
        """True when a Chrome *browser* process exists on the target.

        The browser process is the only chrome binary without --type=;
        crashpad_handler / chrome-remote-desktop hosts / renderers are
        excluded."""
        program = (
            "import os\n"
            "found=False\n"
            "for pid in filter(str.isdigit, os.listdir('/proc')):\n"
            "    try:\n"
            "        raw=open('/proc/'+pid+'/cmdline','rb').read()\n"
            "    except Exception:\n"
            "        continue\n"
            "    # cmdline is NUL-separated argv normally, but session-\n"
            "    # restored chrome on tony-dell carries the whole command\n"
            "    # line in argv[0] — normalize both shapes to tokens.\n"
            "    toks=raw.decode('utf8','replace').replace('\\x00',' ').split()\n"
            "    if not toks:\n"
            "        continue\n"
            "    a0=toks[0]\n"
            "    if 'crashpad' in a0 or 'native-messaging' in a0:\n"
            "        continue\n"
            "    if not (a0.endswith('/chrome') or a0.endswith('google-chrome')):\n"
            "        continue\n"
            "    if any(t.startswith('--type=') for t in toks):\n"
            "        continue\n"
            "    found=True\n"
            "    break\n"
            "print('chrome' if found else 'none')"
        )
        import base64
        b64 = base64.b64encode(program.encode()).decode()
        cmd = ("python3 -c \"import base64,sys;"
               "exec(base64.b64decode(sys.argv[1]).decode())\" " + b64)
        rc, out = self.run(cmd, timeout=30)
        return "chrome" in out

    def session_env(self) -> Dict[str, str]:
        """DISPLAY/DBUS/etc from the graphical session leader's environ."""
        program = (
            "import os,json\n"
            "keys=" + repr(list(SESSION_ENV_KEYS)) + "\n"
            "cands={'lxqt-session','gnome-shell','plasmashell','xfce4-session',"
            "'cinnamon','mate-session','lxqt-panel'}\n"
            "env={}\n"
            "for pid in filter(str.isdigit, os.listdir('/proc')):\n"
            "    try:\n"
            "        comm=open('/proc/'+pid+'/comm').read().strip()\n"
            "    except Exception:\n"
            "        continue\n"
            "    if comm not in cands:\n"
            "        continue\n"
            "    try:\n"
            "        raw=open('/proc/'+pid+'/environ','rb').read().decode('utf8','replace')\n"
            "    except Exception:\n"
            "        continue\n"
            "    for item in raw.split('\\0'):\n"
            "        if '=' not in item:\n"
            "            continue\n"
            "        k,v=item.split('=',1)\n"
            "        if k in keys and k not in env:\n"
            "            env[k]=v\n"
            "    if env.get('DISPLAY'):\n"
            "        break\n"
            "print(json.dumps(env))"
        )
        import base64
        b64 = base64.b64encode(program.encode()).decode()
        cmd = ("python3 -c \"import base64,sys;"
               "exec(base64.b64decode(sys.argv[1]).decode())\" " + b64)
        rc, out = self.run(cmd, timeout=30)
        try:
            d = json.loads(out.strip().splitlines()[-1])
            return d if isinstance(d, dict) else {}
        except Exception:
            return {}

    def relaunch_chrome(self) -> Dict[str, Any]:
        """Start Chrome on the graphical session when the browser is gone.

        Prefers a transient systemd --user unit (survives this oneshot's
        cgroup teardown, Restart=on-failure covers crashes); falls back to
        setsid (dies with the sweep unit — last resort)."""
        env = self.session_env()
        if not env.get("DISPLAY") and not env.get("WAYLAND_DISPLAY"):
            # No graphical session to borrow — launching chrome would just
            # crash-loop on a missing display.
            return {"ok": False, "skipped": "no graphical session env found"}
        program = (
            "import json,os,subprocess,sys,time\n"
            "env=json.loads(sys.stdin.read())\n"
            "env.setdefault('DISPLAY',':0')\n"
            "env.setdefault('XAUTHORITY',os.path.expanduser('~/.Xauthority'))\n"
            "env.setdefault('XDG_RUNTIME_DIR','/run/user/'+str(os.getuid()))\n"
            "env.setdefault('DBUS_SESSION_BUS_ADDRESS',"
            "'unix:path=/run/user/'+str(os.getuid())+'/bus')\n"
            "pairs=' '.join(k+'='+v for k,v in env.items())\n"
            "unit='aihub-chrome-ensure-'+str(int(time.time()))\n"
            "cmd=['systemd-run','--user','--unit='+unit,'--collect',"
            "'-p','Type=simple','-p','Restart=on-failure','-p','RestartSec=10',"
            "'-p','StartLimitIntervalSec=300','-p','StartLimitBurst=3',"
            "'-p','Environment='+pairs,"
            "'--','/usr/bin/google-chrome','--profile-directory=Default']\n"
            "runenv=dict(os.environ)\n"
            "runenv.update(env)\n"
            "try:\n"
            "    r=subprocess.run(cmd,capture_output=True,text=True,timeout=30,env=runenv)\n"
            "    if r.returncode==0:\n"
            "        print(json.dumps({'ok':True,'via':'systemd-run','unit':unit}))\n"
            "    else:\n"
            "        raise RuntimeError((r.stdout+r.stderr)[-300:])\n"
            "except Exception as e:\n"
            "    flat=[k+'='+v for k,v in env.items()]\n"
            "    try:\n"
            "        subprocess.Popen(['setsid','-f','env',*flat,"
            "'/usr/bin/google-chrome','--profile-directory=Default'],"
            "stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)\n"
            "        print(json.dumps({'ok':True,'via':'setsid','warn':str(e)[:200]}))\n"
            "    except Exception as e2:\n"
            "        print(json.dumps({'ok':False,'error':str(e2)[:200]}))"
        )
        import base64
        b64 = base64.b64encode(program.encode()).decode()
        cmd = ("python3 -c \"import base64,sys;"
               "exec(base64.b64decode(sys.argv[1]).decode())\" " + b64)
        rc, out = self.run(cmd, stdin=json.dumps(env), timeout=60)
        try:
            d = json.loads(out.strip().splitlines()[-1])
            return d if isinstance(d, dict) else {"ok": False, "error": out[:200]}
        except Exception:
            return {"ok": False, "error": f"rc={rc} {out[:200]}"}


# --- dump evaluation ------------------------------------------------------

def _text_of(dump: dict) -> str:
    return dump.get("text") if isinstance(dump.get("text"), str) else ""


def _rows_of(dump: dict) -> List[str]:
    rows = dump.get("rows")
    return [str(r) for r in rows] if isinstance(rows, list) else []


def _auth_check(slug: str, text: str) -> Dict[str, Any]:
    low = text.lower()
    hits = [m for m in LOGIN_MARKERS if m in low]
    # expected-content markers per surface
    expected = {
        "gemini_rate_limits": ("rate limit", "rpm", "tier"),
        "gcp_billing": ("billing",),
        "gcp_quotas": ("quota",),
        "devin_usage": ("usage", "quota"),
    }.get(slug, ())
    has_expected = any(e in low for e in expected)
    invalid = bool(hits) and not has_expected
    return {"invalid_auth": invalid, "login_markers": hits[:4],
            "has_expected_markers": has_expected}


def _pct(s: str) -> Optional[float]:
    m = re.search(r"(\d+(?:\.\d+)?)\s*%", s)
    return float(m.group(1)) if m else None


def eval_gemini_rate_limits(dump: dict) -> Dict[str, Any]:
    text = _text_of(dump)
    findings: Dict[str, Any] = {}
    status = "ok"
    m = re.search(r"Tier\s*(\d+)", text)
    if m:
        findings["tier"] = int(m.group(1))
    m = re.search(r"Project\s+([^\n|]{2,60}?)\s+Time Range", text)
    if m:
        findings["project"] = m.group(1).strip()
    depleted = re.search(
        r"credits?\s+depleted|prepay credits depleted|purchase credits|"
        r"out of credits|billing (?:is )?(?:suspended|disabled)",
        text, re.I,
    )
    if depleted:
        findings["credit_alert"] = depleted.group(0)
        status = "crit"
    return {"status": status, "findings": findings}


def eval_gcp_billing(dump: dict) -> Dict[str, Any]:
    text = _text_of(dump)
    findings: Dict[str, Any] = {}
    status = "ok"
    # account rows look like: NAME TYPE spend ACCOUNT_ID Status ...
    accounts = []
    for m in re.finditer(
        r"([A-Z][A-Za-z0-9 &'-]{1,40}?)\s+(Direct|Reseller|Invoiced)\s+"
        r"\$?([\d,.]+)\s+([0-9A-F]{6}-[0-9A-F]{6}-[0-9A-F]{6})\s+"
        r"(Active|Suspended|Closed|Pending)",
        text,
    ):
        accounts.append({
            "name": m.group(1).strip(), "type": m.group(2),
            "spend_30d": m.group(3), "id": m.group(4),
            "status": m.group(5),
        })
    if accounts:
        findings["accounts"] = accounts
        bad = [a for a in accounts if a["status"] != "Active"]
        if bad:
            findings["inactive_accounts"] = bad
            status = "crit"
    else:
        findings["note"] = "no billing accounts parsed"
        status = "warn"
    return {"status": status, "findings": findings}


def eval_gcp_quotas(dump: dict) -> Dict[str, Any]:
    findings: Dict[str, Any] = {}
    status = "ok"
    offenders: List[Dict[str, Any]] = []
    for row in _rows_of(dump):
        pcts = [float(x) for x in re.findall(r"(\d+(?:\.\d+)?)\s*%", row)]
        if not pcts:
            continue
        top = max(pcts)
        if top >= 90:
            cells = [c.strip() for c in row.split("|") if c.strip()]
            offenders.append({
                "quota": " | ".join(cells[:3])[:120],
                "pct": top,
            })
    if offenders:
        offenders.sort(key=lambda o: o["pct"], reverse=True)
        findings["over_90pct"] = offenders[:10]
        findings["over_90pct_count"] = len(offenders)
        if any(o["pct"] >= 100 for o in offenders):
            status = "crit"
        else:
            status = "warn"
    else:
        findings["note"] = "no quota rows >=90%"
    return {"status": status, "findings": findings}


_RESET_UNIT_S = {"day": 86400, "hour": 3600, "minute": 60}


def _parse_reset_s(text: str, label: str) -> Optional[int]:
    m = re.search(
        re.escape(label) + r"[^\n]{0,60}?Resets in\s+(\d+)\s*(day|hour|minute)s?",
        text, re.I)
    if not m:
        return None
    return int(m.group(1)) * _RESET_UNIT_S[m.group(2).lower()]


def eval_devin_usage(dump: dict) -> Dict[str, Any]:
    text = _text_of(dump)
    findings: Dict[str, Any] = {}
    status = "ok"
    for label, key, rkey in (
            ("Daily quota", "daily_quota_pct", "daily_reset_s"),
            ("Weekly quota", "weekly_quota_pct", "weekly_reset_s")):
        m = re.search(re.escape(label) + r"[^\n%]{0,60}?(\d+)%\s*used", text, re.I)
        if m:
            findings[key] = int(m.group(1))
        rs = _parse_reset_s(text, label)
        if rs is not None:
            findings[rkey] = rs
    m = re.search(r"Remaining balance\s*(-?)\s*\$([0-9.]+)", text, re.I)
    if m:
        val = float(m.group(2))
        findings["remaining_balance_usd"] = -val if m.group(1) == "-" else val
    m = re.search(r"On-demand usage[^\n$]{0,120}?\$([0-9.]+)", text, re.I)
    if m:
        findings["on_demand_usage_usd"] = float(m.group(1))
    worst = "ok"
    for k in ("daily_quota_pct", "weekly_quota_pct"):
        v = findings.get(k)
        if v is not None and v >= 90:
            worst = "warn"
        if v is not None and v >= 100:
            worst = "crit"
    bal = findings.get("remaining_balance_usd")
    if DEVIN_ALERT_ON_DEMAND_BALANCE and bal is not None:
        if bal < 1:
            worst = "crit"
        elif bal < 5 and worst == "ok":
            worst = "warn"
    if worst != "ok" or not findings:
        status = worst if findings else "warn"
    return {"status": status, "findings": findings}


EVALUATORS = {
    "gemini_rate_limits": eval_gemini_rate_limits,
    "gcp_billing": eval_gcp_billing,
    "gcp_quotas": eval_gcp_quotas,
    "devin_usage": eval_devin_usage,
}

SEVERITY = {"ok": 0, "warn": 1, "crit": 2, "error": 3}


def _sync_devin_brake(tgt: Target, report: Dict[str, Any]) -> None:
    """Arm a quota-scoped fleet brake via board-api /brake when Devin's
    included weekly or daily quota hits hard exhaustion (100%) or soft
    pacing thresholds (DEVIN_PACE_WEEKLY_RESERVE_PCT /
    DEVIN_PACE_DAILY_CAP_PCT) with no on-demand balance remaining.
    Fail-open: errors log to stderr and never alter sweep exit."""
    check = next((c for c in report.get("checks", [])
                  if c.get("slug") == "devin_usage"), None)
    if not check:
        return
    findings = check.get("findings") or {}
    bal = findings.get("remaining_balance_usd")
    no_bal = (bal is None or bal <= 0)
    wq = findings.get("weekly_quota_pct")
    dq = findings.get("daily_quota_pct")
    reason = ""
    ttl_s = 0
    if wq is not None and wq >= 100 and no_bal:
        reason = "weekly_quota_100"
        ttl_s = max(1800, int(findings.get("weekly_reset_s") or 86400))
        sig = f"weekly quota {wq}% (bal {bal}, ttl {ttl_s}s)"
    elif (DEVIN_PACE_WEEKLY_RESERVE_PCT > 0 and wq is not None
          and wq >= DEVIN_PACE_WEEKLY_RESERVE_PCT and no_bal):
        reason = "weekly_reserve_pace"
        ttl_s = max(1800, int(findings.get("weekly_reset_s") or 86400))
        sig = (f"weekly quota {wq}% >= reserve "
               f"{DEVIN_PACE_WEEKLY_RESERVE_PCT}% (bal {bal}, ttl {ttl_s}s)")
    elif dq is not None and dq >= 100 and no_bal:
        reason = "daily_quota_100"
        ttl_s = max(1800, int(findings.get("daily_reset_s") or 3600))
        sig = f"daily quota {dq}% (bal {bal}, ttl {ttl_s}s)"
    elif (DEVIN_PACE_DAILY_CAP_PCT > 0 and dq is not None
          and dq >= DEVIN_PACE_DAILY_CAP_PCT and no_bal):
        reason = "daily_pace"
        ttl_s = max(1800, int(findings.get("daily_reset_s") or 3600))
        sig = (f"daily quota {dq}% >= pace "
               f"{DEVIN_PACE_DAILY_CAP_PCT}% (bal {bal}, ttl {ttl_s}s)")
    if not reason:
        return
    body = {
        "host": socket.gethostname().split(".")[0],
        "family": "devin",
        "source": "quota",
        "ttl_s": ttl_s,
        "sig": sig[:120],
    }
    try:
        ok = bool(tgt.board_post("/brake", body))
    except Exception as e:
        sys.stderr.write(f"devin brake post failed: {e}\n")
        ok = False
    report["devin_brake"] = {"armed": ok, "ttl_s": ttl_s, "reason": reason}


def _file_findings_alerts(tgt: Target, report: Dict[str, Any]) -> None:
    """expected_alert_exit contract: warn/crit are findings, not broken
    activations. File a deduped board-api /inbox entry per non-ok check
    and print the ALERT_EXIT_MARKERS lines job-health-sweep watches for,
    so the unit stays green while the finding still reaches Tony.
    A failed inbox post prints no marker — an unreachable alert lane is
    itself worth a failed-activation count."""
    alerts = tgt.read_alerts()
    now = _now()
    active = set()
    for c in report.get("checks", []):
        status = c.get("status")
        if status not in ("warn", "crit"):
            continue
        slug = str(c.get("slug") or "?")
        cond = f"{slug}:{status}"
        active.add(cond)
        try:
            last = datetime.fromisoformat(str(alerts.get(cond, "")))
            fresh = (now - last).total_seconds() < ALERT_REPEAT_S
        except Exception:
            fresh = False
        if fresh:
            print(f"alert muted (deduped): {cond}")
            continue
        findings = c.get("findings") or {}
        detail = ", ".join(f"{k}={v}" for k, v in list(findings.items())[:8])
        text = (f"[{ALERT_LABEL} {report.get('host')}] {slug} "
                f"{status.upper()}: {(detail or 'see dump')[:600]} — "
                f"dump: {c.get('dump')}")
        body = {
            "text": text,
            "label": f"{ALERT_LABEL} {slug} {status}",
            "priority": "high" if status == "crit" else "medium",
            "tags": ["aihub", "credit-usage", slug],
            "owner": "tony",
        }
        if tgt.board_post("/inbox", body):
            alerts[cond] = _iso(now)
            print(f"alert filed: {cond}")
        else:
            print(f"alert FAILED to file: {cond}", file=sys.stderr)
    for cond in list(alerts):
        if cond not in active:
            del alerts[cond]
            print(f"recovered (silent): {cond}")
    tgt.write_alerts(alerts)


# --- main -----------------------------------------------------------------

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="",
                    help="host running the bridge ('' = auto: local if bridge "
                         "is local, else ssh tony-dell)")
    ap.add_argument("--timeout", type=int, default=420,
                    help="seconds to wait for all captures (default 420)")
    ap.add_argument("--poll", type=int, default=10,
                    help="seconds between queue polls (default 10)")
    ap.add_argument("--relaunch-wait", type=int, default=120,
                    help="extra seconds to wait after a chrome relaunch "
                         "(default 120; sized so 420s timeout + heal + eval "
                         "stays under the unit's 10m TimeoutStartSec)")
    ap.add_argument("--no-heal", action="store_true",
                    help="don't attempt a chrome relaunch when the browser "
                         "process is gone (exit 3 immediately)")
    ap.add_argument("--dry-run", action="store_true",
                    help="print commands and exit without enqueueing")
    ap.add_argument("--no-eval", action="store_true",
                    help="capture only; skip threshold evaluation")
    ap.add_argument("--slugs", default="",
                    help="comma-separated subset of slugs to capture")
    args = ap.parse_args()

    host = args.host
    if not host:
        # auto: use local context only if the bridge answers locally,
        # otherwise default to tony-dell (the standard bridge host).
        probe = Target("local")
        host = "local" if probe.health() else "tony-dell"
    tgt = Target(host)

    wanted = [s.strip() for s in args.slugs.split(",") if s.strip()]
    targets = [t for t in TARGETS if not wanted or t["slug"] in wanted]
    unknown = set(wanted) - {t["slug"] for t in TARGETS}
    if unknown:
        print(json.dumps({"ok": False, "error": f"unknown slugs: {sorted(unknown)}",
                          "known": [t["slug"] for t in TARGETS]}, indent=2))
        return 3

    commands = [{
        "id": f"sweep-{t['slug']}-{uuid.uuid4().hex[:8]}",
        "action": "navigate_capture",
        "url": t["url"],
        "slug": t["slug"],
        "tab_match": t["tab_match"],
        "queued_at": _iso(_now()),
    } for t in targets]
    our_ids = {c["id"] for c in commands}

    report: Dict[str, Any] = {
        "ok": False,
        "host": "local" if tgt.local else tgt.host,
        "started_at": _iso(_now()),
        "commands": [{"id": c["id"], "slug": c["slug"], "url": c["url"]}
                     for c in commands],
        "checks": [],
    }

    if args.dry_run:
        report["dry_run"] = True
        report["ok"] = True
        print(json.dumps(report, indent=2))
        return 0

    # 1. health gate — no bridge, nothing works
    if not tgt.health():
        report["error"] = "bridge /health unreachable"
        report["hint"] = ("is ai-hub-page-dump-bridge.service running on the host? "
                          "is the AI Hub extension loaded and polling?")
        print(json.dumps(report, indent=2))
        return 3

    # 2. enqueue
    if not tgt.enqueue(commands):
        report["error"] = "failed to write commands.json"
        print(json.dumps(report, indent=2))
        return 3

    # 3. wait for all our command ids to leave the pending queue
    remaining = set(our_ids)

    def wait_for_consumption(seconds: float) -> None:
        nonlocal remaining
        deadline = time.time() + seconds
        while remaining and time.time() < deadline:
            time.sleep(args.poll)
            pending = tgt.pending_ids()
            if pending is None:
                continue
            remaining &= set(pending)

    wait_for_consumption(args.timeout)
    if remaining and not args.no_heal and not tgt.chrome_running():
        # Self-heal: the whole browser is gone, not just a wedged
        # extension — the 2026-12-10→12 exit-3 streak was Chrome closed
        # ~55h while the LXQt session stayed up; the extension's 1-min
        # alarm works fine whenever Chrome runs. Relaunch on the session
        # display and give the queue one more window before failing.
        report["chrome_relaunch"] = tgt.relaunch_chrome()
        if report["chrome_relaunch"].get("ok") and args.relaunch_wait > 0:
            wait_for_consumption(args.relaunch_wait)
    report["capture_wait_seconds"] = round(
        (_now() - datetime.fromisoformat(report["started_at"])).total_seconds(), 1)
    if remaining:
        report["error"] = ("timed out waiting for extension to consume "
                           f"{len(remaining)} command(s)")
        report["stuck_ids"] = sorted(remaining)
        report["hint"] = ("extension not polling? check chrome is running, "
                          "extension enabled, bridgeUrl correct"
                          + (" (chrome relaunch attempted: "
                             + json.dumps(report.get("chrome_relaunch")) + ")"
                             if report.get("chrome_relaunch") else ""))
        tgt.write_state(report)
        print(json.dumps(report, indent=2))
        return 3

    # give the bridge a beat to finish writing dump files
    time.sleep(3)

    # 4. collect + evaluate
    for t in targets:
        slug = t["slug"]
        path, dump = tgt.newest_dump(slug)
        check: Dict[str, Any] = {
            "slug": slug, "url": t["url"], "dump": path,
        }
        if dump is None:
            check["status"] = "error"
            check["error"] = "no dump found for slug"
        else:
            check["receivedAt"] = dump.get("receivedAt") or dump.get("captured_at")
            check["title"] = dump.get("title")
            text = _text_of(dump)
            auth = _auth_check(slug, text)
            check["auth"] = auth
            if auth["invalid_auth"]:
                check["status"] = "error"
                check["error"] = "dump looks like a login page — session expired?"
            elif args.no_eval:
                check["status"] = "ok"
            else:
                ev = EVALUATORS.get(slug, lambda d: {"status": "ok", "findings": {}})(dump)
                check["status"] = ev["status"]
                check["findings"] = ev.get("findings", {})
        report["checks"].append(check)

    if any(c["status"] == "error" for c in report["checks"]):
        worst = 3
    else:
        worst = max((SEVERITY.get(c["status"], 1) for c in report["checks"]),
                    default=3)
    report["ok"] = worst == 0
    report["status"] = {v: k for k, v in SEVERITY.items()}.get(worst, "error")
    report["finished_at"] = _iso(_now())

    if worst in (1, 2):
        _file_findings_alerts(tgt, report)
    if not args.no_eval:
        _sync_devin_brake(tgt, report)

    tgt.write_state(report)
    print(json.dumps(report, indent=2))
    return worst


if __name__ == "__main__":
    raise SystemExit(main())

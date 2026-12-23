#!/usr/bin/env python3
"""bank-alert-index — fetch Hotmail message BODIES for alert senders -> JSONL.

Complements bank-harvest.py (PDFs): this indexes the body-text transaction
alerts (kplus, cyberbanking, etoro, paypal, ktc, ktb, ttb, bbl, set,
thanachartsec, kkp, citi) into per-domain JSONL on gdrive:bank-alerts/.

Threaded (6 workers), resumable via state.json, env-reload on token redeem.
"""
import json, os, re, subprocess, sys, threading, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from pathlib import Path

HOME = Path.home()
ENV_FILE = HOME / ".config/secrets/hotmail-graph.env"
META = HOME / "hotmail-meta.jsonl"
WORK = HOME / "bank-alerts"
STATE = WORK / "state.json"
LOG = WORK / "index.log"
GRAPH = "https://graph.microsoft.com/v1.0"
TOKEN_URL = "https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token"
UA = "chaba-bank-alerts/1.0"
THREADS = 6
MAX_TEXT = 8000

SENDERS = {
    "kplus@kasikornbank.com": "kasikorn", "k-cyberbanking@kasikornbank.com": "kasikorn",
    "k-mobilebanking@kasikornbank.com": "kasikorn", "wealthplus@kasikornbank.com": "kasikorn",
    "kbiz@kasikornbank.com": "kasikorn", "info@kasikornbank.com": "kasikorn",
    "k-cyberservice@kasikornbankgroup.com": "kasikorn",
    "no_reply_kpowerpay@kasikornbank.com": "kasikorn",
    "ka.cyberinvest@kasikornasset.com": "kasikornasset",
    "ka.enews@kasikornasset.com": "kasikornasset",
    "noreply@krungthai.com": "krungthai", "netbank@ktb.co.th": "krungthai",
    "onlineservice@ktc.co.th": "ktc",
    "noreply@ttbbank.com": "ttb",
    "bualuangibankingalert@bangkokbank.com": "bangkokbank",
    "bizemailadvice@bangkokbank.com": "bangkokbank",
    "bualuangmbanking@bangkokbank.com": "bangkokbank",
    "bualuangibanking@bangkokbank.com": "bangkokbank",
    "no-reply@connect.etoro.com": "etoro",
    "service@intl.paypal.com": "paypal", "paypal@mail.paypal.com": "paypal",
    "member@paypal.com": "paypal", "no_reply@communications.paypal.com": "paypal",
    "setitpadmin@settrade.com": "set", "investnow@set.or.th": "set",
    "tsd_investorservice@set.or.th": "set",
    "internet@thanachartsec.co.th": "thanachartsec",
    "e-services@thanachartsec.co.th": "thanachartsec",
    "smartonline_prod@thanachartsec.co.th": "thanachartsec",
    "tnsitrade@thanachartsec.co.th": "thanachartsec",
    "onlinebanking@thanachart.co.th": "thanachart",
    "thanachartsec@thanachart.co.th": "thanachart",
    "kkpdeposit@kkpfg.com": "kkp", "no-reply@kkpfg.com": "kkp",
    "citialerts.thailand@citi.com": "citi",
    "citibank@emailapps.apac.citi.com": "citi",
    "citibank@emailapps.globalcommon.citi.com": "citi",
    "ylggoldwallet@ylgcorporation.co.th": "ylg",
}


def load_env():
    env = {}
    for line in open(ENV_FILE):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip()
    return env


def save_refresh_token(rt):
    lines = []
    for line in open(ENV_FILE):
        lines.append(f"HOTMAIL_REFRESH_TOKEN={rt}\n"
                     if line.startswith("HOTMAIL_REFRESH_TOKEN=") else line)
    tmp = ENV_FILE.with_suffix(".tmp")
    tmp.write_text("".join(lines))
    os.chmod(tmp, 0o600)
    os.replace(tmp, ENV_FILE)


class Token:
    def __init__(self):
        self.lock = threading.Lock()
        self.tok = None
        self.at = 0

    def get(self, force=False):
        with self.lock:
            if self.tok and not force and time.time() - self.at < 3000:
                return self.tok
            env = load_env()
            body = urllib.parse.urlencode({
                "grant_type": "refresh_token",
                "client_id": env["HOTMAIL_CLIENT_ID"],
                "refresh_token": env["HOTMAIL_REFRESH_TOKEN"],
                "scope": env.get("HOTMAIL_SCOPES",
                    "https://graph.microsoft.com/Mail.Read offline_access")}).encode()
            req = urllib.request.Request(
                TOKEN_URL.format(tenant=env.get("HOTMAIL_TENANT", "consumers")),
                data=body, headers={"Content-Type": "application/x-www-form-urlencoded"})
            with urllib.request.urlopen(req, timeout=30) as r:
                resp = json.loads(r.read())
            if resp.get("refresh_token"):
                save_refresh_token(resp["refresh_token"])
            self.tok, self.at = resp["access_token"], time.time()
            return self.tok


TOK = Token()


def gget(path, _retry=True):
    url = path if path.startswith("http") else f"{GRAPH}/{path.lstrip('/')}"
    req = urllib.request.Request(url, headers={
        "Authorization": f"Bearer {TOK.get()}", "User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        if e.code == 401 and _retry:
            TOK.get(force=True)
            return gget(path, _retry=False)
        if e.code in (429, 503) and _retry:
            time.sleep(int(e.headers.get("Retry-After", "10")))
            return gget(path, _retry=False)
        raise


class TextExtract(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1
        if tag in ("br", "p", "div", "tr", "li", "h1", "h2", "h3", "td"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self.skip:
            self.skip -= 1
        if tag in ("p", "div", "tr", "li", "h1", "h2", "h3"):
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)

    def text(self):
        t = "".join(self.parts)
        t = re.sub(r"[ \t]+", " ", t)
        t = re.sub(r"\n\s*\n+", "\n", t)
        return t.strip()[:MAX_TEXT]


def fetch_body(r):
    mid = r["id"]
    msg = gget(f"me/messages/{urllib.parse.quote(mid, safe='')}"
               "?$select=subject,from,receivedDateTime,body")
    body = msg.get("body", {})
    content = body.get("content", "")
    if body.get("contentType", "").lower() == "html" or "<" in content[:200]:
        p = TextExtract()
        try:
            p.feed(content)
            text = p.text()
        except Exception:
            text = re.sub(r"<[^>]+>", " ", content)
            text = re.sub(r"\s+", " ", text).strip()[:MAX_TEXT]
    else:
        text = content.strip()[:MAX_TEXT]
    return {
        "msgid": mid, "from": r.get("from", "").lower(),
        "from_name": r.get("from_name"), "subject": msg.get("subject", r.get("subject")),
        "date": msg.get("receivedDateTime", r.get("date")), "text": text,
    }


def main():
    WORK.mkdir(exist_ok=True)
    state = json.loads(STATE.read_text()) if STATE.exists() else {"done": []}
    done = set(state["done"])
    fails = {}

    targets = []
    for line in open(META):
        r = json.loads(line)
        if r.get("from", "").lower() in SENDERS:
            targets.append(r)
    targets.sort(key=lambda r: r.get("date", ""))
    todo = [r for r in targets if r["id"] not in done]
    print(f"targets={len(targets)} todo={len(todo)} done={len(done)}", flush=True)

    out_handles = {}
    def out(domain):
        if domain not in out_handles:
            out_handles[domain] = open(WORK / f"{domain}.jsonl", "a")
        return out_handles[domain]

    counts = {}
    lock = threading.Lock()
    n_done = [0]

    def work(r):
        try:
            row = fetch_body(r)
            domain = SENDERS.get(r.get("from", "").lower(), "misc")
            with lock:
                out(domain).write(json.dumps(row, ensure_ascii=False) + "\n")
                counts[domain] = counts.get(domain, 0) + 1
                done.add(r["id"])
                n_done[0] += 1
                if n_done[0] % 100 == 0:
                    state["done"] = sorted(done)
                    STATE.write_text(json.dumps(state))
                    print(f"[{n_done[0]}/{len(todo)}] " +
                          " ".join(f"{k}:{v}" for k, v in sorted(counts.items())),
                          flush=True)
            time.sleep(0.15)
        except Exception as e:
            with lock:
                fails[r["id"]] = f"{type(e).__name__}: {e}"
                print(f"  FAIL {r.get('from','')}: {e}", flush=True)
            time.sleep(2)

    with ThreadPoolExecutor(max_workers=THREADS) as ex:
        list(ex.map(work, todo))

    for h in out_handles.values():
        h.close()
    state["done"] = sorted(done)
    STATE.write_text(json.dumps(state))
    (WORK / "fails.json").write_text(json.dumps(fails, indent=1))
    print(f"DONE {n_done[0]} rows, {len(fails)} fails", flush=True)

    # upload per-domain JSONL to gdrive
    for f in sorted(WORK.glob("*.jsonl")):
        if f.name == "fails.json":
            continue
        subprocess.run(["rclone", "copyto", "--quiet", str(f),
                        f"gdrive:bank-alerts/{f.name}"], timeout=300)
        print(f"uploaded {f.name}", flush=True)


if __name__ == "__main__":
    main()

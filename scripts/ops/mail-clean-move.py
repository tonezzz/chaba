#!/usr/bin/env python3
"""mail-clean-move.py — bulk-move non-keep Hotmail mail to Junk, mark read.

Reads ~/hotmail-meta.jsonl (id+from+subject), classifies senders,
PATCHes isRead=true and POSTs /move -> junkemail via Graph $batch
(10 msgs = 20 subrequests per batch). Resumable via state file.

Usage: mail-clean-move.py [--dry-run] [--limit N]
"""
import json, os, sys, time, urllib.request, urllib.error, urllib.parse, importlib.util
from pathlib import Path

HERE = Path(__file__).resolve().parent
_hg = HERE / "hotmail-graph.py"
if not _hg.exists():
    _hg = HERE.parent / "hotmail-graph.py"
spec = importlib.util.spec_from_file_location("hg", _hg)
hg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hg)

INDEX = Path(os.path.expanduser("~/hotmail-meta.jsonl"))
STATE = Path(os.path.expanduser("~/.local/state/mail-clean-move.json"))
LOG = HERE / "mail-clean-move.log"
BATCH = "https://graph.microsoft.com/v1.0/$batch"
DEST = "junkemail"

# ---- classification -------------------------------------------------------
KEEP_SUBSTR = [
    # banks / finance / utilities
    "kasikornbank", "ktc.co.th", "krungthai", "citi.com", "kkpfg", "tks.co.th",
    "thanachart", "bangkokbank", "paypal", "etoro", "truecorp", "mea.or.th",
    "settrade", "set.or.th", "sc.com", "echanwanich", "stripe.com",
    "ylgbullion", "ylgcorporation", "billing.ais", "ais.co.th", "mwa.co.th",
    "nominet", "paysbuy", "seamoney", "monee.co.th", "pasarpolis",
    # infra / ops / his services
    "github.com", "star-board", "readyidc", "tklapp", "main-hosting",
    "mxtoolbox", "linode.com", "secureserver", "nipa.cloud", "nipacloud",
    "letsencrypt", "ngrok", "kkgt-aday", "wpwhitesecurity", "wordfence",
    "wisdmlabs", "melapress", "grafana", "sentry.io", "noip.com",
    "thaiprint23", "netway.", "thnic.co.th", "kerrylogistics",
    # security / account
    "accounts.google", "google.com", "id.apple", "appleid", "apple.com",
    "insideapple", "accountprotection", "facebookmail",
    "discord", "mozilla", "firefox", "outlook.com", "live.com",
    # personal freemail domains
    "gmail.com", "hotmail.com", "yahoo.", "aol.com", "me.com", "mac.com",
    "icloud.com", "gmx", "proton", "privaterelay",
    # his business / personal-contact domains
    "windsurf-vietnam", "spaceinvaders.no", "dtechconsultant",
    "fullmoon-village", "dcorp-group", "loxinfo", "arc-thailand",
    "sdconsulting", "thaied.", "fobisia", "highdefdesigns", "waterspeedapp",
    "airstylerskiteschool", "geckodoit", "ongre.no", "magma.ca",
    "alice-smith", "airinside", "cobrainter", "severnesails",
    "juckerhawaii", "arc-windows-doors", "apxth.group", "scg.co.th",
    "scg.com", "neighbourmedia", "tarad.com", "tankjrm", "oiaglobal",
    "dsm.co.th", "netway.co.th", "tgci.co.th", "uber.com",
    # banks / business missed in first pass
    "ttbbank", "ktb.co.th", "kasikornasset", "nspsurfboards",
    "ctlcomposite", "starboard.com", "recognia", "remotasks",
    "ultralytics", "huggingface", "turnkeylinux", "eff.org",
]
MOVE_DOMAINS = [
    "adobe.com", "email2.microsoft", "customermail.microsoft",
    "microsoftrewards", "samsung.com", "birthdayalarm", "ifttt.com",
    "bnn.in.th", "stardock", "lotuss.com", "alibaba.com",
    "email.alibaba", "notice.alibaba", "service.alibaba", "shein",
    "traveloka", "fwd.co.th", "bigc.co.th", "homepro.co.th",
    "pttorcampaign", "arvixe", "dotdigital", "temboo", "empmamanyc",
    "garmin", "stackblitz", "tripadvisor", "linkedin",
    "tuya", "trello", "buildship", "ccpgames", "playstation", "thailife",
    "woocommerce", "agoda", "mensjournal", "united.com", "turing.com",
    "runningconnect", "change.org", "tomtop", "servomotor", "outlier.ai",
    "bluegraphics", "sdhsjhdsdhv", "happyforms",
    "shopee", "lazada", "medium.com", "bloomberg", "iflscience",
    "vacationstogo", "thaivisa", "aseannow", "free-ebooks", "aroonagroup",
    "khaoyainews", "guitarmasterymethod", "beehiiv", "grammarly",
    "wholesuiteplugin", "wholesalesuiteplugin", "supconnect", "jitta",
    "strava", "instagram", "applemusic", "delighted", "ccsend",
    "samsungelectronics", "openlandscape",
]
ROLE_PREFIXES = ("info@", "news@", "newsletter", "noreply", "no-reply",
    "no_reply", "donotreply", "do-not-reply", "hello@", "team@", "admin@",
    "support@", "billing@", "alerts@", "marketing", "promo", "deals@",
    "offers@", "updates@", "notify", "notification", "reminder@",
    "membership@", "editor@", "events@", "action@", "campaign@",
    "recommendations@", "mentions@", "purchases@", "learn@",
    "developer-notify", "inspiration@", "discovery@", "digest",
    "bulletin", "subscriptions@", "order@", "shop@", "store@",
    "customerservice", "contact@", "sales@", "help@", "helpdesk@",
    "community@", "hiring@", "ask@", "hi@", "web@", "register@",
    "points@", "price-alert", "booking@", "reservation@", "secure@",
    "cs@", "review@", "vip@", "list@", "wireless@", "reply@")


def keep_sender(a):
    if any(k in a for k in KEEP_SUBSTR):
        return True
    if any(k in a for k in MOVE_DOMAINS):
        return False
    return not a.startswith(ROLE_PREFIXES)


def main():
    dry = "--dry-run" in sys.argv
    limit = None
    for i, x in enumerate(sys.argv):
        if x == "--limit" and i + 1 < len(sys.argv):
            limit = int(sys.argv[i + 1])
    env = hg.load_env()
    token = hg.get_access_token(env)

    done = set()
    if STATE.exists():
        done = set(json.loads(STATE.read_text()).get("done", []))

    move_ids, stats = [], {"keep": 0, "move": 0, "seen": 0}
    for line in INDEX.open():
        try:
            r = json.loads(line)
        except Exception:
            continue
        a = (r.get("from") or "").lower().strip()
        if "@" not in a:
            continue
        stats["seen"] += 1
        mid = r.get("id")
        if not mid or mid in done:
            continue
        if keep_sender(a):
            stats["keep"] += 1
            continue
        stats["move"] += 1
        move_ids.append(mid)
    print(f"classified: {stats} -> move candidates: {len(move_ids)}",
          flush=True)
    if dry:
        return

    if limit:
        move_ids = move_ids[:limit]

    # process in batches of 10 msgs (2 subrequests each)
    n = 0
    for i in range(0, len(move_ids), 10):
        chunk = move_ids[i:i + 10]
        reqs = []
        for j, mid in enumerate(chunk):
            q = urllib.parse.quote(mid, safe="")
            reqs.append({"id": str(j * 2), "method": "PATCH",
                         "url": f"/me/messages/{q}",
                         "body": {"isRead": True},
                         "headers": {"Content-Type": "application/json"}})
            reqs.append({"id": str(j * 2 + 1), "method": "POST",
                         "url": f"/me/messages/{q}/move",
                         "body": {"destinationId": DEST},
                         "headers": {"Content-Type": "application/json"}})
        payload = json.dumps({"requests": reqs}).encode()
        for attempt in range(4):
            try:
                req = urllib.request.Request(
                    BATCH, data=payload, method="POST", headers={
                        "Authorization": f"Bearer {token}",
                        "Content-Type": "application/json",
                        "User-Agent": "chaba-mail-clean/1.0"})
                with urllib.request.urlopen(req, timeout=60) as resp:
                    body = json.loads(resp.read())
                break
            except urllib.error.HTTPError as e:
                if e.code in (429, 503, 504) and attempt < 3:
                    wait = int(e.headers.get("Retry-After", 5))
                    time.sleep(min(wait, 60))
                    token = hg.get_access_token(env)
                    continue
                print(f"batch {i} HTTP {e.code}: {e.read()[:200]}",
                      file=sys.stderr, flush=True)
                body = None
                break
            except Exception as e:
                print(f"batch {i} err: {e}", file=sys.stderr, flush=True)
                time.sleep(5)
        if body:
            bad = [x for x in body.get("responses", [])
                   if x.get("status", 0) >= 300]
            if bad:
                print(f"batch {i}: {len(bad)} sub-failures "
                      f"e.g. {bad[0].get('status')} {str(bad[0])[:150]}",
                      file=sys.stderr, flush=True)
            done.update(chunk)
        n += len(chunk)
        if n % 500 == 0 or n >= len(move_ids):
            STATE.parent.mkdir(parents=True, exist_ok=True)
            STATE.write_text(json.dumps({"done": sorted(done)}))
            print(f"[{n}/{len(move_ids)}] done_total={len(done)}",
                  flush=True)
            with LOG.open("a") as f:
                f.write(f"{time.strftime('%H:%M:%S')} moved {n}\n")
        time.sleep(0.3)
    STATE.write_text(json.dumps({"done": sorted(done)}))
    print(f"DONE moved={n} total_done={len(done)}", flush=True)


if __name__ == "__main__":
    main()

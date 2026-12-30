#!/usr/bin/env python3
"""settrade_api.py — client lib for the verified SETtrade WMA apigw endpoints.

Card settrade-api-productize-recon-depth-moni-1a8efd (follow-up 3 of the
2026-12-30 recon — docs/reports/settrade-api-recon-2026-12-30.md, PR #522).
Wraps the endpoints proven live so callers stop hand-writing probe JS.

Auth model: every call rides the logged-in Chrome session on tony-dell
through the AI Hub bridge — eval_js runs synchronous XMLHttpRequest with
withCredentials inside the wma1.settrade.com tab, so apigw.settrade.com /
apigwcld.settrade.com accept the session cookies cross-origin. No tokens
are extracted or stored; if the browser session dies, calls fail loudly.

Transport (auto-detected per call):
  * local — ~/.local/ai-hub/commands.json exists AND the bridge answers on
    127.0.0.1:9876 (i.e. running on tony-dell): enqueue the command JSON
    directly and poll GET /status — same path as
    scripts/ops/settrade-flow-capture.py.
  * ssh — anywhere else: shell out to scripts/ops/aihub-cmd.py `cmd
    eval_js`, which ssh'es the command onto the bridge host and prints
    the full result object as JSON.

Bridge limits (stacks/web/public/apps/ai-hub-extension/background.js):
eval results serialize through JSON capped at 200KB — bigger payloads
return {__truncated: true, ...}; individual strings >20k chars are
clipped. eval_js is synchronous-only ('async results unsupported').
instrument_list() therefore paginates in-page; keep snapshot() batches
to ~50 symbols.

Stdlib only.
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

PAGE_URL = os.environ.get(
    "SETTRADE_PAGE_URL",
    "https://wma1.settrade.com/realtime/streaming7/StreamingPage.jsp")
TAB_MATCH = os.environ.get("SETTRADE_TAB_MATCH", "wma1.settrade.com")
API_MKT = "https://apigw.settrade.com/api/marketdata"
API_EREP = "https://apigw.settrade.com/api/ereport"
API_FIS = "https://apigw.settrade.com/api/fis"
API_CLD = "https://apigwcld.settrade.com/api"

AIHUB_BASE = "http://127.0.0.1:9876"
AIHUB_CMD_FILE = os.path.expanduser("~/.local/ai-hub/commands.json")
AIHUB_CONFIG = os.path.expanduser("~/.local/ai-hub/config.json")
REPO = Path(__file__).resolve().parent.parent.parent
AIHUB_CMD = Path(os.environ.get(
    "SETTRADE_AIHUB_CMD", REPO / "scripts" / "ops" / "aihub-cmd.py"))

DEFAULT_TIMEOUT = int(os.environ.get("SETTRADE_API_TIMEOUT", "300"))


class SettradeError(RuntimeError):
    """Bridge/transport/API failure — message is safe to log."""


# ---- bridge transport -------------------------------------------------------

def _bridge_reachable(timeout: float = 3.0) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", 9876), timeout=timeout):
            return True
    except OSError:
        return False


def _local_mode() -> bool:
    """Direct commands.json+status path is only valid on the bridge host."""
    forced = os.environ.get("SETTRADE_API_BRIDGE")
    if forced == "local":
        return True
    if forced == "ssh":
        return False
    return Path(AIHUB_CMD_FILE).exists() and _bridge_reachable()


def _bridge_token() -> str:
    try:
        return json.load(open(AIHUB_CONFIG)).get("auth_token") or ""
    except Exception:
        return ""


def _enqueue_local(cmd: dict) -> None:
    tok = _bridge_token()
    d = json.load(open(AIHUB_CMD_FILE))
    cmd.setdefault("queued_at", datetime.now(timezone.utc).isoformat())
    if tok:
        cmd.setdefault("token", tok)
    d.setdefault("commands", []).append(cmd)
    tmp = AIHUB_CMD_FILE + ".tmp"
    json.dump(d, open(tmp, "w"), indent=1)
    os.replace(tmp, AIHUB_CMD_FILE)


def _wait_local(cmd_id: str, timeout: int):
    tok = _bridge_token()
    headers = {"Authorization": f"Bearer {tok}"} if tok else {}
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            req = urllib.request.Request(f"{AIHUB_BASE}/status", headers=headers)
            st = json.loads(urllib.request.urlopen(req, timeout=10).read())
            for x in (st.get("recentResults") or []):
                if x.get("id") == cmd_id:
                    return x
        except Exception:
            pass
        time.sleep(10)
    return None


def _eval_ssh(code: str, timeout: int, reload_tab: bool = False):
    """Run eval_js through scripts/ops/aihub-cmd.py `cmd` (ssh to bridge host)."""
    argv = [
        sys.executable, str(AIHUB_CMD), "cmd", "eval_js",
        "--url", PAGE_URL,
        "--code", code,
        "--tab-match", TAB_MATCH,
        "--timeout", str(timeout),
    ]
    if reload_tab:
        argv.append("--reload")
    r = subprocess.run(argv, capture_output=True, text=True, timeout=timeout + 120)
    out = r.stdout.strip()
    # aihub-cmd prints one redacted JSON object (the full result) and
    # exits rc=1 whenever res.ok is false — a command-level failure is a
    # RESULT, not a transport error, so parse before judging rc.
    res = None
    try:
        res = json.loads(out)
    except json.JSONDecodeError:
        i = out.find("{")
        if i >= 0:
            try:
                res = json.loads(out[i:])
            except json.JSONDecodeError:
                res = None
    if not isinstance(res, dict) or "ok" not in res:
        raise SettradeError(
            f"aihub-cmd eval_js rc={r.returncode}: "
            f"{(r.stderr or r.stdout).strip()[:300]}")
    return res


# chrome.scripting fails with this when the tab's renderer is wedged
# (stuck navigation/crashed page) even though host permissions are fine —
# observed 2026-12-30 ~10:36 ICT on the wma1 tab; a forced tab reload
# (cmd.reload -> chrome.tabs.reload + waitForComplete) recovered it.
_WEDGED_TAB = "Cannot access contents of the page"


def _run_eval(code: str, timeout: int, reload_tab: bool = False):
    """One eval_js round-trip; returns the raw result dict."""
    if _local_mode():
        cid = f"settrade-api-{int(time.time() * 1000) % 10**10}"
        cmd = {
            "id": cid, "action": "eval_js", "url": PAGE_URL,
            "tab_match": TAB_MATCH, "code": code,
        }
        if reload_tab:
            cmd["reload"] = True
        _enqueue_local(cmd)
        res = _wait_local(cid, timeout)
        if res is None:
            raise SettradeError(f"bridge timeout: no result for {cid} in {timeout}s")
        return res
    return _eval_ssh(code, timeout, reload_tab=reload_tab)


def eval_js(code: str, timeout: int = DEFAULT_TIMEOUT):
    """Run sync JS in the SETtrade WMA tab; return the eval `data` payload.

    Raises SettradeError on transport failure, eval error, or a truncated
    result ({__truncated: ...} means the payload exceeded the bridge's
    200KB cap — shrink the query, don't retry). A wedged tab
    ('Cannot access contents of the page' despite correct host perms)
    is retried once with a forced tab reload.
    """
    res = _run_eval(code, timeout)
    err = (res or {}).get("error") or ""
    if not (res or {}).get("ok") and _WEDGED_TAB in str(err):
        res = _run_eval(code, timeout, reload_tab=True)
    if not res.get("ok"):
        raise SettradeError(f"eval_js failed: {res.get('error') or res}")
    data = res.get("data")
    if isinstance(data, dict) and data.get("__truncated"):
        raise SettradeError(
            f"result truncated by bridge ({data.get('chars')} chars > 200KB cap)")
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except json.JSONDecodeError:
            pass
    return data


# ---- in-page XHR helper -----------------------------------------------------

_XHR_PRELUDE = r"""
function __stReq(m,u,b){
  const x=new XMLHttpRequest(); x.open(m,u,false);
  x.setRequestHeader('Accept','application/json');
  x.setRequestHeader('Content-Type','application/json');
  x.withCredentials=true; x.send(b||null);
  return {http:x.status, body:x.responseText};
}
function __stGet(u){ const r=__stReq('GET',u); return r; }
function __stJson(r){ try{return JSON.parse(r.body)}catch(e){return {__parse_error:String(e).slice(0,120), __http:r.http, __head:(r.body||'').slice(0,300)}} }
"""


def _get(path: str, timeout: int = DEFAULT_TIMEOUT):
    """GET a same-origin-credentialed API path; return parsed JSON or raise."""
    code = (_XHR_PRELUDE + "\n" +
            f"const r=__stReq('GET','{path}');"
            "const d=__stJson(r);"
            "if(r.http<200||r.http>=300){"
            "  const e=new Error('HTTP '+r.http+' '+(r.body||'').slice(0,200));"
            "  e.http=r.http; e.body=r.body; throw e;}"
            "return d;")
    return eval_js(f"(() => {{\n{code}\n}})()", timeout)


def _post(path: str, payload, timeout: int = DEFAULT_TIMEOUT):
    body = json.dumps(payload)
    # embed via JSON string literal to stay quote-safe
    code = (_XHR_PRELUDE + "\n" +
            f"const r=__stReq('POST','{path}',{json.dumps(body)});"
            "const d=__stJson(r);"
            "if(r.http<200||r.http>=300){"
            "  const e=new Error('HTTP '+r.http+' '+(r.body||'').slice(0,200));"
            "  e.http=r.http; e.body=r.body; throw e;}"
            "return d;")
    return eval_js(f"(() => {{\n{code}\n}})()", timeout)


def _v14(path: str):
    return _get(f"{API_MKT}/v14/016/{path}")


# ---- marketdata v14 ---------------------------------------------------------

def snapshot(symbols, timeout: int = DEFAULT_TIMEOUT):
    """POST /marketdata/v14/016/snapshot {symbolList} -> snapshotList.

    Per symbol: summary (lastDone, marketPrice, previousClose,
    percentChange, totalVolume, totalValue, status) + bidOffer
    (bidFlag/askFlag in ATO|NORMAL_PRICE, bidPrice/bidVolume,
    askPrice/askVolume) + projected. Top-of-book only — the full 10-level
    book needs the WS feed (see recon report 'Not yet working').
    Keep batches <= ~50 symbols (200KB bridge cap).
    """
    return _post(f"{API_MKT}/v14/016/snapshot",
                 {"symbolList": list(symbols)}, timeout)


def snapshot_compact(symbols, timeout: int = DEFAULT_TIMEOUT):
    """snapshot() projected to the fields the depth monitor persists."""
    d = snapshot(symbols, timeout)
    out = {}
    for s in (d or {}).get("snapshotList") or []:
        sid = s.get("instrumentID")
        if not sid:
            continue
        m = s.get("summary") or {}
        bo = s.get("bidOffer") or {}
        out[sid] = {
            "last": m.get("lastDone"), "mkt": m.get("marketPrice"),
            "prev": m.get("previousClose"), "pct": m.get("percentChange"),
            "vol": m.get("totalVolume"), "val": m.get("totalValue"),
            "status": m.get("status"),
            "bid": bo.get("bidPrice"), "bidV": bo.get("bidVolume"),
            "ask": bo.get("askPrice"), "askV": bo.get("askVolume"),
            "bflag": bo.get("bidFlag"), "aflag": bo.get("askFlag"),
        }
    return out


def market_summary(timeout: int = DEFAULT_TIMEOUT):
    """GET /marketdata/v14/016/market-summary -> SET index + sub-indices."""
    return _v14("market-summary")


def intraday_chart(symbol: str, timeout: int = DEFAULT_TIMEOUT):
    """GET /marketdata/v14/016/intraday-chart/{SYM} -> list with one entry:

    [{instrumentId, priceDigit, prevClose, last, high, low, minVolume,
      maxVolume, spread, time, intradayChartList: [{dataType, time
      'HH:MM:SS', value, volume, showLabel, vLine}]}]

    Current session only (~135 3-min bars + pre-market skeleton from
    09:15). Poll + persist daily to build history the ~28d 5m panel lacks.
    """
    sym = symbol.strip().upper()
    return _v14(f"intraday-chart/{sym}")


def intraday_charts(symbols, timeout: int = DEFAULT_TIMEOUT):
    """intraday_chart() for many symbols in ONE eval_js round-trip.

    Returns {SYM: <same doc as intraday_chart()>}. Bars are compacted to
    [t, v, vol, dt] quadruples in-page so ~12 symbols stay well under the
    bridge's 200KB cap; per-symbol failures land in {SYM: {"error": ...}}.
    """
    syms = [s.strip().upper() for s in symbols if s and s.strip()]
    code = (_XHR_PRELUDE + "\n" +
            f"const SYMS={json.dumps(syms)};"
            "const out={};"
            "for(const s of SYMS){"
            "  try{"
            f"    const r=__stReq('GET','{API_MKT}/v14/016/intraday-chart/'+s);"
            "    if(r.http!==200){out[s]={error:'HTTP '+r.http};continue;}"
            "    const d=JSON.parse(r.body);"
            "    const e=(Array.isArray(d)?d[0]:d)||{};"
            "    out[s]={instrumentId:e.instrumentId,prevClose:e.prevClose,"
            "      last:e.last,high:e.high,low:e.low,spread:e.spread,"
            "      minVolume:e.minVolume,maxVolume:e.maxVolume,"
            "      time:e.time,"
            "      bars:(e.intradayChartList||[]).map(b=>[b.time,b.value,b.volume,b.dataType])};"
            "  }catch(err){out[s]={error:String(err).slice(0,160)}}"
            "}"
            "return out;")
    return eval_js(f"(() => {{\n{code}\n}})()", timeout)


def historical_chart(symbol: str, timeout: int = DEFAULT_TIMEOUT):
    """GET /marketdata/v14/016/historical-chart/{SYM} -> daily OHLCV bars
    (observed back to >=2026-08)."""
    sym = symbol.strip().upper()
    return _v14(f"historical-chart/{sym}")


def historical_by_date(symbol: str, is_extended: bool = False,
                       timeout: int = DEFAULT_TIMEOUT):
    """GET /marketdata/v14/016/historical-by-date/{SYM}?isExtended=...

    Daily bars ~58 trading days only (isExtended does NOT deepen) plus
    per-day pe, marketCap, dividendYield, avgPrice, totalValue.
    The isExtended param is REQUIRED — omitting it returns HTTP 400.
    """
    sym = symbol.strip().upper()
    ext = "true" if is_extended else "false"
    return _get(f"{API_MKT}/v14/016/historical-by-date/{sym}?isExtended={ext}")


def volume_by_price(symbol: str, timeout: int = DEFAULT_TIMEOUT):
    """GET /marketdata/v14/016/volume-by-price/{SYM} -> stock + sector +
    market buy/sell/noSide volume % and averages. Populated in-session
    only (empty pre-market)."""
    sym = symbol.strip().upper()
    return _v14(f"volume-by-price/{sym}")


def volume_by_price_details(symbol: str, days: int = 5,
                            timeout: int = DEFAULT_TIMEOUT):
    """GET /marketdata/v14/016/volume-by-price-details/{SYM}?numberOfDays=N."""
    sym = symbol.strip().upper()
    return _v14(f"volume-by-price-details/{sym}?numberOfDays={int(days)}")


# ---- marketdata v4 / v3 -----------------------------------------------------

def static_data(symbol: str, timeout: int = DEFAULT_TIMEOUT):
    """GET /marketdata/v4/016/static-data/{SYM}?market=E -> ceiling/floor
    circuit limits, tick size (spreadList), firstBid/firstAsk, prev close."""
    sym = symbol.strip().upper()
    return _get(f"{API_MKT}/v4/016/static-data/{sym}?market=E")


def quote(symbol: str, timeout: int = DEFAULT_TIMEOUT):
    """GET /marketdata/v3/016/quote/{SYM}?market=E -> fundamentals:
    eps, pe, pbv, percentYield, marketStatus, volume splits."""
    sym = symbol.strip().upper()
    return _get(f"{API_MKT}/v3/016/quote/{sym}?market=E")


def instrument_list_page(offset: int = 0, limit: int = 200,
                         timeout: int = DEFAULT_TIMEOUT):
    """One page of GET /marketdata/v4/016/instrument-list/equity.

    The raw response is ~820KB — far over the bridge's 200KB cap — so the
    eval flattens instrumentList[].list[] to {id,en,th,type,mkt} and
    slices in-page. Returns {"total": N, "items": [...]}.
    """
    code = (_XHR_PRELUDE + "\n" +
            f"const r=__stReq('GET','{API_MKT}/v4/016/instrument-list/equity');"
            "const d=__stJson(r);"
            "if(r.http!==200) throw new Error('HTTP '+r.http);"
            "const all=[];"
            "for(const g of (d.instrumentList||[])){"
            "  for(const it of (g.list||[])){"
            "    all.push({id:it.instrumentID,en:it.nameEN,th:it.nameTH,"
            "      type:it.financialProductType||g.type,mkt:it.marketShortName});"
            "  }"
            "}"
            f"return {{total:all.length, offset:{int(offset)}, "
            f"limit:{int(limit)}, items:all.slice({int(offset)},{int(offset) + int(limit)})}};")
    return eval_js(f"(() => {{\n{code}\n}})()", timeout)


def instrument_list(timeout: int = DEFAULT_TIMEOUT):
    """Full equity instrument list, all pages merged (~800 symbols).

    Each page is a separate bridge round-trip (~75s), so a full fetch
    takes several minutes — cache the result if you call it often.
    """
    out = []
    offset = 0
    limit = 200
    while True:
        page = instrument_list_page(offset, limit, timeout)
        items = (page or {}).get("items") or []
        out.extend(items)
        total = (page or {}).get("total") or 0
        offset += len(items)
        if not items or offset >= total:
            return out


RANKING_GROUP_TYPES = ("equity", "futures", "options")  # GroupType enum, chunk 6


def ranking_types(timeout: int = DEFAULT_TIMEOUT):
    """GET /marketdata/v4/016/instrument-list/ranking -> {stringList:[...]}.

    Display names like 'most active value' — pass the literal string to
    ranking(); the API maps it server-side.
    """
    return _get(f"{API_MKT}/v4/016/instrument-list/ranking")


def ranking(ranking_type: str, group_type: str = "equity",
            group_sub_types=None, api_version: str = "v4",
            timeout: int = DEFAULT_TIMEOUT):
    """GET /marketdata/{v3|v4}/016/instrument-list/ranking/{type}
        ?groupType={equity|futures|options}&groupSubType={csv}

    groupType is REQUIRED (enum from the SPA's GroupType: equity,
    futures, options — c6/chunk-6 call sites). ranking_type is the
    display string from ranking_types() — URL-encoded here. v3 returns
    protobuf (arraybuffer) — prefer v4 (JSON).
    """
    from urllib.parse import quote as _q
    path = (f"{API_MKT}/{api_version}/016/instrument-list/ranking/"
            f"{_q(ranking_type, safe='')}?groupType={group_type}")
    if group_sub_types:
        subs = ",".join(group_sub_types) if isinstance(
            group_sub_types, (list, tuple)) else str(group_sub_types)
        path += f"&groupSubType={_q(subs, safe='')}"
    return _get(path)


# ---- ereport / fis ----------------------------------------------------------

def fis_turnover_stocks(timeout: int = DEFAULT_TIMEOUT):
    """GET /ereport/v4/016/fis-turnover-stocks -> turnover-tier symbol
    lists (t1..tn, incl. -F/-O/-W warrants)."""
    return _get(f"{API_EREP}/v4/016/fis-turnover-stocks")


def dgw_turnover_stocks(timeout: int = DEFAULT_TIMEOUT):
    """GET /ereport/v4/016/dgw-turnover-stocks -> same, dgw feed."""
    return _get(f"{API_EREP}/v4/016/dgw-turnover-stocks")


def client_account_info(account: str, timeout: int = DEFAULT_TIMEOUT):
    """GET /ereport/v4/016/client-account-info/{acct} -> holder name/ids."""
    return _get(f"{API_EREP}/v4/016/client-account-info/{account.strip()}")


def account_summary(account: str, timeout: int = DEFAULT_TIMEOUT):
    """GET /fis/v3/016/accounts/{acct} -> account summary."""
    return _get(f"{API_FIS}/v3/016/accounts/{account.strip()}")


def portfolios(account: str, account_type: str = "CASH_BALANCE",
               timeout: int = DEFAULT_TIMEOUT):
    """GET /fis/v5/016/accounts/{acct}/portfolios?accountType=..."""
    return _get(f"{API_FIS}/v5/016/accounts/{account.strip()}"
                f"/portfolios?accountType={account_type}")


def orders(account: str, timeout: int = DEFAULT_TIMEOUT):
    """GET /fis/v5/016/accounts/{acct}/orders -> recent orders (~1-2 days)."""
    return _get(f"{API_FIS}/v5/016/accounts/{account.strip()}/orders")


def order_deals(account: str, order_no_fis: str,
                timeout: int = DEFAULT_TIMEOUT):
    """GET /fis/v5/016/accounts/{acct}/orders/{orderNoFis}/deals ->
    per-order executions (the fills blotter)."""
    return _get(f"{API_FIS}/v5/016/accounts/{account.strip()}"
                f"/orders/{order_no_fis}/deals")

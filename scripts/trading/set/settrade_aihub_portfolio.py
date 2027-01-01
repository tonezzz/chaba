#!/usr/bin/env python3
"""settrade-aihub-portfolio — SETtrade WMA streaming page -> SET live book + MDDB catalog.

Card settrade-aihub-portfolio-catalog (MEM-3123). Tony 2026-12-23:
"use ai hub to extract my portfolio and catalog them, keep them update
and integrate into mddb".

Pipeline:
  1. AI Hub bridge on tony-dell (127.0.0.1:9876, ~/.local/ai-hub) drives
     the logged-in Chrome tab on the SETtrade WMA streaming page. We
     enqueue an eval_js that walks React fibers (__reactFiber$*) from
     the DOM to the app store (hook memoizedState chain) and returns
     accountInfo + equityPortfolio + derivativesPortfolio with
     {value,decimalPlaces} money objects unwrapped. If the store is not
     mounted yet we click the Portfolio tab once and retry.
     Coverage expansion (OPS-3333, 2026-12-25): the same eval also reads
     mmCore.accountData (every account under the login) and calls the
     SPA's own apigw REST endpoints via sync XHR — per-account
     /portfolios + /orders for each equity account, and ereport
     client-account-info — so non-selected accounts (e.g. 2039791) and
     the order blotter are captured without UI account switching.
  2. Writes:
       ~/set-eval/set_positions_aihub.json                  live-book feed
       ~/set-eval/settrade-portfolio/latest.json             full catalog
       ~/set-eval/settrade-portfolio/snapshots/<YYYY-MM-DD>.json
  3. MDDB collection `settrade-portfolio` via board-api POST /memory
     (write-door policy ssot.mddb-write-door.yml): account/<acct>,
     equity/<SYM>, derivatives/<SYM>, snapshot/<date>, catalog/index.
  4. portfolio_pulse.py + set_positions_risk.py prefer
     set_positions_aihub.json when fresh — this is the broker's actual
     book (corporate actions included), fresher than the
     statement+settlement-sync reconstruction.

Cadence: settrade-aihub-portfolio.timer every 30m (ssot.jobs.yml).
SET market 10:00-16:30 ICT — captures live marks in-session, last
close outside. Requires the AI Hub Chrome on tony-dell logged into
SETtrade WMA; if the tab/bridge is down the run fails loudly in
state.json (dead feed distinguishable from a quiet market).

Off switch: ~/.config/settrade-aihub-portfolio.off
Env: AIHUB_PAGE_URL, SETAHP_OUT_DIR, SETAHP_PORTFOLIO_DIR,
     SETAHP_MOCK_JSON (skip browser, replay a saved extract),
     SETAHP_NO_MMDB, SETAHP_EVAL_TIMEOUT (default 300),
     SETAHP_ATTEMPTS (default 3).
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

HOME = Path.home()
REPO = Path(os.environ.get("CHABA_REPO", HOME / "CascadeProjects/chaba"))
AIHUB_CMD = Path(os.environ.get(
    "SETAHP_AIHUB_CMD", REPO / "scripts" / "ops" / "aihub-cmd.py"))
OUT_DIR = Path(os.environ.get("SETAHP_OUT_DIR", HOME / "set-eval"))
LIVE_PATH = OUT_DIR / "set_positions_aihub.json"
PORTFOLIO_DIR = Path(os.environ.get(
    "SETAHP_PORTFOLIO_DIR", OUT_DIR / "settrade-portfolio"))
LATEST_PATH = PORTFOLIO_DIR / "latest.json"
SNAP_DIR = PORTFOLIO_DIR / "snapshots"
STATE_DIR = Path(os.environ.get(
    "SETAHP_STATE_DIR", HOME / ".local/state/settrade-aihub-portfolio"))
STATE_PATH = STATE_DIR / "state.json"
OFF_FILE = Path(os.environ.get(
    "SETAHP_OFF_FILE", HOME / ".config/settrade-aihub-portfolio.off"))
# Shared fills feed — same file settrade_email_sync._iter_fills reads
# when rebuilding ~/set-eval/set_positions_live.json. Writing aihub
# deal executions here IS the settrade-email-sync replacement: the
# consumer needs no change, only the producer switches from mailbox
# parsing to broker REST (card ...925304).
FILLS_PATH = Path(os.environ.get(
    "SETAHP_FILLS_PATH", OUT_DIR / "settrade-sync" / "fills.jsonl"))
PAGE_URL = os.environ.get(
    "AIHUB_PAGE_URL",
    "https://wma1.settrade.com/realtime/streaming7/StreamingPage.jsp")
# tab_match fallback (card aihub-bridge-hardening): when the WMA page
# redirects (expired session -> .../pages/UnauthorizedAccess.html) the
# exact host+path match fails; this substring lets the bridge reuse the
# drifted tab instead of spawning a fresh one each run (2026-12-25 spam).
TAB_MATCH = os.environ.get("SETAHP_TAB_MATCH", "wma1.settrade.com")
MDDB_COLLECTION = os.environ.get("SETAHP_MMDB_COLLECTION",
                                  "settrade-portfolio")
NO_MDDB = os.environ.get("SETAHP_NO_MDDB") == "1"
MOCK_JSON = os.environ.get("SETAHP_MOCK_JSON")
EVAL_TIMEOUT = int(os.environ.get("SETAHP_EVAL_TIMEOUT", "300"))
ATTEMPTS = int(os.environ.get("SETAHP_ATTEMPTS", "3"))
ALERT_AFTER = int(os.environ.get("SETAHP_ALERT_AFTER", "3"))
ALERT_REPEAT_S = int(os.environ.get("SETAHP_ALERT_REPEAT_S", "14400"))

ICT = timezone(timedelta(hours=7))


def say(msg):
    print(f"{datetime.now(ICT):%Y-%m-%d %H:%M} {msg}", flush=True)


def load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---- AI Hub bridge ---------------------------------------------------------

# Injected via eval_js (USER_SCRIPT world — shares the DOM, so the
# __reactFiber$* expandos are visible). Walks every element's React
# fiber to the tree root, traverses the fiber tree, and deep-searches
# each fiber's hook list / props for the app store (the object carrying
# both accountInfo and equityPortfolio). Money fields arrive as
# {value, decimalPlaces} and are unwrapped to plain numbers.
EXTRACT_JS = r"""
(() => {
  const MONEY_KEYS = new Set(['value', 'decimalPlaces']);
  function isMoney(o) {
    if (!o || typeof o !== 'object' || Array.isArray(o)) return false;
    const ks = Object.keys(o);
    return 'value' in o && ks.every(k => MONEY_KEYS.has(k));
  }
  function unwrap(o, depth) {
    if (o === null || typeof o !== 'object' || depth > 8) return o;
    if (isMoney(o)) return o.value;
    if (Array.isArray(o)) return o.map(x => unwrap(x, depth + 1));
    const out = {};
    for (const k of Object.keys(o)) {
      try { out[k] = unwrap(o[k], depth + 1); } catch (e) {}
    }
    return out;
  }
  function isStore(o) {
    try {
      return !!(o && typeof o === 'object' &&
        o.equityPortfolio && typeof o.equityPortfolio === 'object' &&
        o.accountInfo && typeof o.accountInfo === 'object');
    } catch (e) { return false; }
  }
  const seen = new Set();
  const hits = [];
  function dfs(o, path, depth) {
    if (!o || typeof o !== 'object' || depth > 7 || seen.has(o)) return;
    seen.add(o);
    if (isStore(o)) { hits.push({ path, store: o }); return; }
    let keys;
    try { keys = Object.keys(o); } catch (e) { return; }
    for (const k of keys) {
      if (k === 'return' || k === 'child' || k === 'sibling' ||
          k === 'stateNode' || k === 'baseState' || k === 'baseQueue') continue;
      let v;
      try { v = o[k]; } catch (e) { continue; }
      if (v && typeof v === 'object') dfs(v, path ? path + '.' + k : k, depth + 1);
    }
  }
  const roots = new Set();
  const els = document.querySelectorAll('*');
  for (let i = 0; i < els.length; i++) {
    const el = els[i];
    for (const k of Object.keys(el)) {
      if (k.indexOf('__reactFiber$') === 0 || k.indexOf('__reactProps$') === 0) {
        let f = el[k], g = 0;
        while (f && f.return && g++ < 300) f = f.return;
        if (f) roots.add(f);
      }
    }
  }
  for (const root of roots) {
    const stack = [root];
    const local = new Set();
    while (stack.length) {
      const n = stack.pop();
      if (!n || local.has(n)) continue;
      local.add(n);
      let h = n.memoizedState, gh = 0;
      while (h && gh++ < 80) {
        dfs(h.memoizedState, 'hook.memoizedState', 0);
        dfs(h.queue, 'hook.queue', 0);
        h = h.next;
      }
      dfs(n.memoizedProps, 'props', 0);
      dfs(n.pendingProps, 'pendingProps', 0);
      if (n.child) stack.push(n.child);
      if (n.sibling) stack.push(n.sibling);
    }
  }
  if (!hits.length) {
    return { ok: false, error: 'store not found', roots: roots.size,
             url: location.href };
  }
  const uniq = [];
  const uset = new Set();
  for (const h of hits) {
    if (!uset.has(h.store)) { uset.add(h.store); uniq.push(h); }
  }
  uniq.sort((a, b) =>
    ((b.store.equityPortfolio.portfolioItems || []).length) -
    ((a.store.equityPortfolio.portfolioItems || []).length));
  const s = uniq[0].store;
  const ep = s.equityPortfolio || {};
  const dp = s.derivativesPortfolio || {};
  const ms = (s.marketSummary && s.marketSummary.data) || {};
  return {
    ok: true,
    url: location.href,
    title: document.title,
    capturedAt: new Date().toISOString(),
    storePath: uniq[0].path,
    nStoreHits: uniq.length,
    syncTime: s.syncTime || null,
    accountInfo: unwrap(s.accountInfo || {}, 0),
    equityTotal: unwrap(ep.total || {}, 0),
    equityItems: (ep.portfolioItems || []).map(x => unwrap(x, 0)),
    equitySymbolList: ep.symbolList || [],
    derivativesTotal: unwrap(dp.total || {}, 0),
    derivativesItems: (dp.portfolioItems || []).map(x => unwrap(x, 0)),
    derivativesSymbolList: dp.symbolList || [],
    marketStatuses: (ms.setMarketData || []).map(m => ({
      status: m.status,
      market: m.market && (m.market.strShortname ||
                           m.market.strFullname ||
                           m.market.strMarketType) || null })),
    orderStatus: {
      equityOpen: ((s.orderStatus || {}).equityOrderStatusList || []).length,
      equityConditionOpen:
        ((s.orderStatus || {}).equityConditionOrderStatusList || []).length,
      derivativesOpen:
        ((s.orderStatus || {}).derivativesOrderStatusList || []).length,
    },
    // ---- coverage-expansion surfaces (card settrade-aihub-coverage-
    // expansion, OPS-3333): full store order-status lists, the account
    // registry (mmCore.accountData — every equity/deriv/fund account
    // under the login, incl. non-selected ones), and the apigw REST
    // surfaces the SPA itself calls (per-account portfolios + orders,
    // ereport client info). Sync XHR — bridge evals are synchronous.
    orderStatusLists: (() => {
      const os = s.orderStatus || {};
      const names = ['equityOrderStatusList',
        'equityConditionOrderStatusList', 'derivativesOrderStatusList',
        'dcaOrderStatusList', 'derivativesAllOrderStatusList'];
      const o = {};
      for (const n of names) {
        const v = os[n];
        o[n] = Array.isArray(v)
          ? v.slice(0, 100).map(x => unwrap(x, 0)) : [];
      }
      return o;
    })(),
    ereport: (() => {
      const er = s.ereport || {};
      return { info: unwrap(er.ereportInfo || {}, 0),
               needRefresh: !!er.needRefresh,
               isFetching: !!er.isFetching };
    })(),
    rest: (() => {
      function apiGet(path) {
        try {
          const x = new XMLHttpRequest();
          x.open('GET', 'https://apigw.settrade.com/api/' + path, false);
          // NOTE: no x.timeout — synchronous XHR rejects the timeout
          // property in document context (InvalidAccessError), which
          // silently killed every REST call here 2026-12-26.
          x.setRequestHeader('Accept', 'application/json');
          x.withCredentials = true;
          x.send(null);
          if (x.status !== 200) return { http: x.status };
          return { data: JSON.parse(x.responseText) };
        } catch (e) { return { error: String(e).slice(0, 160) }; }
      }
      const ad = (s.mmCore && s.mmCore.accountData) || {};
      const brokerId =
        ((s.ereport && s.ereport.ereportInfo || {}).brokerId) || '016';
      const out = { brokerId: brokerId, registry: null,
                    portfolios: {}, orders: {}, deals: {}, ereport: null };
      try {
        out.registry = {
          defaultAccount: ad.defaultAccount || null,
          currentAccount: ad.currentAccount || null,
          marketRepSystemType: ad.marketRepSystemType || null,
          equity: ad.accountEquityList || [],
          derivatives: ad.accountDerivList || [],
          fund: ad.accountFundList || [],
        };
      } catch (e) {}
      const acctNos = ((ad.accountEquityList || [])
        .map(a => a && a.accountNo)).filter(Boolean);
      const curAcct = (s.accountInfo || {}).accountNo;
      for (const acct of acctNos) {
        out.portfolios[acct] = apiGet(
          'fis/v5/' + brokerId + '/accounts/' + acct +
          '/portfolios?accountType=CASH_BALANCE');
        out.orders[acct] = apiGet(
          'fis/v5/' + brokerId + '/accounts/' + acct + '/orders');
      }
      // fills blotter (card settrade-fills-blotter-e-report-doc-endp-
      // 925304): the only client-readable execution surface for FIS
      // equity is per-order — GET /orders/{orderNoFis}/deals. /orders
      // itself only covers ~1-2 days and ignores all query params, so
      // this MUST run every cycle; matched>0 orders are the only ones
      // that can carry executions (cap 20/acct to bound eval time).
      for (const acct of acctNos) {
        const ores = out.orders[acct] || {};
        const rows = Array.isArray(ores.data) ? ores.data : [];
        const dm = {};
        let n = 0;
        for (const o of rows) {
          const fis = o && o.orderNoFis;
          const matched = Number((o && o.matched) || 0);
          if (!fis || !(matched > 0)) continue;
          if (n >= 20) break;
          n += 1;
          dm[String(fis)] = apiGet(
            'fis/v5/' + brokerId + '/accounts/' + acct + '/orders/' +
            encodeURIComponent(fis) + '/deals');
        }
        out.deals[acct] = dm;
      }
      if (curAcct) {
        out.ereport = apiGet('ereport/v3/' + brokerId +
          '/client-account-info/' + curAcct);
      }
      return out;
    })(),
  };
})()
"""


def _aihub():
    return load_module(AIHUB_CMD, "aihub_cmd")


AIHUB_DIR = Path(os.environ.get(
    "SETAHP_AIHUB_DIR", HOME / ".local/ai-hub"))
BRIDGE_STATUS = os.environ.get(
    "SETAHP_BRIDGE_STATUS", "http://127.0.0.1:9876/status")
_ID_RE = re.compile(r"[A-Za-z0-9._-]+")


def _bridge_local() -> bool:
    """True when the AI Hub bridge lives on this host (the normal case —
    the job runs on tony-dell where the Chrome + bridge are). The
    commands.json existence check alone misfires on hosts that keep a
    stale ~/.local/ai-hub dir (tony-omen has one for the cookie bridge)
    — verify the page-dump bridge actually answers /status."""
    if not (AIHUB_DIR / "commands.json").exists():
        return False
    try:
        d = json.load(urllib.request.urlopen(BRIDGE_STATUS, timeout=3))
        return d.get("service") == "ai-hub-page-dump-bridge"
    except Exception:
        return False


def _bridge_token() -> str:
    """auth_token from the deployed bridge config (empty when unset —
    the bridge then runs unauthenticated and producers omit the field)."""
    try:
        cfg = json.loads((AIHUB_DIR / "config.json").read_text())
        return str(cfg.get("auth_token") or "")
    except Exception:
        return ""


def _enqueue(aihub, cmd):
    if _bridge_local():
        p = AIHUB_DIR / "commands.json"
        try:
            d = json.loads(p.read_text())
        except Exception:
            d = {}
        tok = _bridge_token()
        if tok:
            cmd.setdefault("token", tok)
        cmd.setdefault("queued_at",
                       datetime.now(timezone.utc).isoformat())
        d.setdefault("commands", []).append(cmd)
        p.write_text(json.dumps(d, indent=1))
        return 0, "", ""
    # remote: aihub-cmd.enqueue stamps token/queued_at on the bridge host
    return aihub.enqueue(cmd)


def _wait_result(aihub, cmd_id, timeout):
    """Poll /status for the ack. Local mode reads the bridge HTTP API
    directly; remote mode ssh'es with the id as argv — aihub-cmd's
    wait_result has a bash-quoting bug that strips the id's quotes."""
    if not _ID_RE.fullmatch(cmd_id):
        raise ValueError(f"bad command id {cmd_id!r}")
    deadline = time.time() + timeout
    # /status needs the bridge auth_token once configured — read it on the
    # bridge host (local file or via ssh) and pass it as a Bearer header.
    ssh_script = (
        "TOK=$(python3 -c 'import json,os;"
        "print(json.load(open(os.path.expanduser("
        "\"~/.local/ai-hub/config.json\"))).get(\"auth_token\") or \"\")' "
        "2>/dev/null); "
        "curl -s -m 5 -H \"Authorization: Bearer $TOK\" "
        "http://127.0.0.1:9876/status | python3 -c '"
        "import json,sys\n"
        "d=json.load(sys.stdin)\n"
        "for x in (d.get(\"recentResults\") or []):\n"
        "    if x.get(\"id\")==sys.argv[1]:\n"
        "        print(json.dumps(x)); break\n"
        f"' {cmd_id}")
    while time.time() < deadline:
        try:
            if _bridge_local():
                tok = _bridge_token()
                req = urllib.request.Request(
                    BRIDGE_STATUS,
                    headers={"Authorization": f"Bearer {tok}"} if tok else {})
                d = json.load(urllib.request.urlopen(req, timeout=10))
                for x in d.get("recentResults") or []:
                    if x.get("id") == cmd_id:
                        return x
            else:
                rc, out, err = aihub.ssh(ssh_script)
                out = out.strip()
                if out:
                    return json.loads(out.splitlines()[-1])
        except Exception:
            pass
        time.sleep(15)
    return None


def _enqueue_wait(aihub, cmd, timeout):
    cid = cmd["id"]
    rc, out, err = _enqueue(aihub, cmd)
    if rc != 0:
        raise RuntimeError(f"enqueue failed: {err.strip()[:300]}")
    res = _wait_result(aihub, cid, timeout)
    if res is None:
        raise TimeoutError(f"no ack for {cid} within {timeout}s")
    return res


def _read_state() -> dict:
    try:
        return json.loads(STATE_PATH.read_text())
    except Exception:
        return {}


def _pin_tab(tab_id):
    st = _read_state()
    if tab_id:
        st["tab_id"] = tab_id
    else:
        st.pop("tab_id", None)
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(json.dumps(st, indent=1, ensure_ascii=False))


def _ensure_tab(aihub):
    """Return a tab_id pinned to the SETtrade WMA page, creating at most
    one tab per Chrome session.

    The bridge matches commands to tabs by exact host+path. When the
    SETtrade session expires the page redirects to
    .../pages/UnauthorizedAccess.html, the match fails, and every
    command spawned a fresh tab (2026-12-25: ~3 tabs per 30-min run).
    Pinning tab_id in state.json and re-navigating it each run keeps a
    single tab: stale ids self-heal via the url-based navigate, and a
    dead session just lands back on UnauthorizedAccess in the same tab.
    """
    cid = f"settrade-aihub-nav-{int(time.time())}"
    tid = _read_state().get("tab_id")
    if tid:
        res = _enqueue_wait(aihub, {
            "id": cid, "action": "navigate",
            "tab_id": tid, "url": PAGE_URL, "tab_match": TAB_MATCH,
        }, EVAL_TIMEOUT)
        if res.get("ok"):
            return tid
        say(f"pinned tab {tid} gone ({res.get('error')}) — re-resolving")
        _pin_tab(None)
    res = _enqueue_wait(aihub, {
        "id": f"{cid}-new", "action": "navigate", "url": PAGE_URL,
        "tab_match": TAB_MATCH,
    }, EVAL_TIMEOUT)
    if res.get("ok") and res.get("tab_id"):
        _pin_tab(res["tab_id"])
        return res["tab_id"]
    say(f"navigate failed: {res.get('error')}")
    return None


# chrome.scripting fails with this when the tab's renderer is wedged
# (stuck navigation/crashed page) even though host permissions are
# fine — observed 2026-12-30 ~10:36 ICT on the wma1 tab. Recovery is a
# forced tab reload + one retry (same as scripts/lib/settrade_api.py).
_WEDGED_TAB = "Cannot access contents of the page"

# Set by _eval when it recovered a wedged tab via reload — the reload
# resets SPA state, so extract() must re-click Portfolio afterwards.
_PAGE_RELOADED = False


def _eval(aihub, code, tag, tab_id=None):
    global _PAGE_RELOADED
    cid = f"settrade-aihub-{tag}-{int(time.time())}"
    cmd = {"id": cid, "action": "eval_js", "url": PAGE_URL, "code": code,
           "tab_match": TAB_MATCH}
    if tab_id:
        cmd["tab_id"] = tab_id
    res = _enqueue_wait(aihub, cmd, EVAL_TIMEOUT)
    if not res.get("ok") and _WEDGED_TAB in str(res.get("error") or ""):
        if tab_id:
            # Wedged renderer on the pinned tab. The deployed bridge
            # ignores cmd.reload when tab_id is set, so reload via
            # navigate (a tabs.update on that exact tab) first, then
            # retry the eval on the fresh page. Fresh command id —
            # wait_result matches the FIRST result carrying an id.
            say(f"eval_js wedged tab {tab_id} — reloading and retrying once")
            _enqueue_wait(aihub, {
                "id": f"{cid}-reload", "action": "navigate",
                "tab_id": tab_id, "url": PAGE_URL, "tab_match": TAB_MATCH,
            }, EVAL_TIMEOUT)
            res = _enqueue_wait(aihub, dict(cmd, id=f"{cid}-r"),
                                EVAL_TIMEOUT)
        else:
            # No pinned tab: cmd.reload (chrome.tabs.reload +
            # waitForComplete) is honored by the bridge's url/tab_match
            # resolution path.
            say("eval_js wedged tab — retrying once with reload")
            res = _enqueue_wait(aihub, dict(cmd, id=f"{cid}-r", reload=True),
                                EVAL_TIMEOUT)
        _PAGE_RELOADED = True
    if not res.get("ok"):
        raise RuntimeError(f"eval_js failed: {res.get('error')}")
    return res.get("data") or {}


def _click_portfolio(aihub, tab_id=None):
    cid = f"settrade-aihub-click-{int(time.time())}"
    cmd = {"id": cid, "action": "click", "url": PAGE_URL,
           "text": "Portfolio", "tab_match": TAB_MATCH}
    if tab_id:
        cmd["tab_id"] = tab_id
    res = _enqueue_wait(aihub, cmd, EVAL_TIMEOUT)
    if not res.get("ok"):
        say(f"click Portfolio failed: {res.get('error')}")
    return res


def extract() -> dict:
    """Pull the app store off the live page. Returns the eval payload."""
    global _PAGE_RELOADED
    if MOCK_JSON:
        say(f"mock mode — replaying {MOCK_JSON}")
        return json.loads(Path(MOCK_JSON).read_text())

    aihub = _aihub()
    tab_id = _ensure_tab(aihub)
    last_err = None
    clicked = False
    for attempt in range(1, ATTEMPTS + 1):
        _PAGE_RELOADED = False
        try:
            data = _eval(aihub, EXTRACT_JS, f"eval{attempt}", tab_id)
        except Exception as exc:
            last_err = exc
            say(f"eval attempt {attempt} failed: {exc}")
            time.sleep(20)
            if _PAGE_RELOADED:
                clicked = False
                _PAGE_RELOADED = False
            continue
        if _PAGE_RELOADED:
            # _eval recovered a wedged tab by reloading it — SPA state
            # (incl. the Portfolio view) is gone; re-click next pass.
            clicked = False
            _PAGE_RELOADED = False
        if data.get("ok") and data.get("equityItems"):
            say(f"store found via {data.get('storePath')} "
                f"({data.get('nStoreHits', 1)} hit(s)), "
                f"{len(data['equityItems'])} equity rows")
            return data
        last_err = data.get("error") or "empty equityItems"
        say(f"eval attempt {attempt}: {last_err} — "
            f"{len(data.get('equityItems') or [])} rows")
        if not clicked:
            _click_portfolio(aihub, tab_id)
            clicked = True
            time.sleep(12)   # let the portfolio grid + store populate
        else:
            time.sleep(15)
    raise RuntimeError(f"extract failed after {ATTEMPTS} attempts: {last_err}")


# ---- normalization ---------------------------------------------------------

def _num(v, default=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _position(item: dict) -> dict:
    qty = _num(item.get("actualVolume"))
    px = _num((item.get("marketPrice") or {}).get("value")
              if isinstance(item.get("marketPrice"), dict)
              else item.get("marketPrice"))
    mv = _num((item.get("marketValue") or {}).get("value")
              if isinstance(item.get("marketValue"), dict)
              else item.get("marketValue"))
    cost = _num((item.get("averageCost") or {}).get("value")
                if isinstance(item.get("averageCost"), dict)
                else item.get("averageCost"))
    amount = _num((item.get("amount") or {}).get("value")
                  if isinstance(item.get("amount"), dict)
                  else item.get("amount"))
    upl = _num((item.get("unrealizedPL") or {}).get("value")
               if isinstance(item.get("unrealizedPL"), dict)
               else item.get("unrealizedPL"))
    pup = _num((item.get("percentUnrealizedPL") or {}).get("value")
               if isinstance(item.get("percentUnrealizedPL"), dict)
               else item.get("percentUnrealizedPL"))
    rpl = _num((item.get("realizedPL") or {}).get("value")
               if isinstance(item.get("realizedPL"), dict)
               else item.get("realizedPL"))
    flags = [str(item.get(k) or "") for k in
             ("flag", "portFlag", "caText", "nvdrFlag")]
    flags = [f for f in flags if f]
    return {
        "ticker": item.get("symbol"),
        "qty": qty,
        "qty_avail": _num(item.get("availVolume")),
        "qty_start": _num(item.get("startVolume")),
        "avg_cost": cost,
        "mkt_price": px,
        "px_src": "settrade-wma",
        "mkt_value": mv if mv else qty * px,
        "amount_cost": amount if amount else qty * cost,
        "status": item.get("status") or "",
        "ts_level": item.get("tsLevel") or "",
        "is_ts": bool(item.get("isTs")),
        "unrealized_pl": upl,
        "percent_unrealized_pl": pup,
        "realized_pl": rpl,
        "flags": ",".join(flags),
        "raw": item,
    }


def _mv(item: dict, key: str) -> float:
    v = item.get(key)
    return _num(v.get("value") if isinstance(v, dict) else v)


def _position_rest(item: dict, acct: str) -> dict:
    """Normalize one apigw /portfolios portfolioList row (money objects
    {value,decimalPlaces}) into the live-book position shape."""
    qty = _num(item.get("actualVolume") or item.get("currentVolume")
               or item.get("startVolume"))
    avg = _mv(item, "averagePrice") or _mv(item, "startPrice")
    px = _mv(item, "marketPrice")
    mv = _mv(item, "marketValue") or qty * px
    flags = [str(item.get(k) or "") for k in ("portFlag", "nvdrFlag")]
    flags = [f for f in flags if f and f != " "]
    return {
        "ticker": item.get("symbol"),
        "account": acct,
        "qty": qty,
        "qty_avail": _num(item.get("currentVolume")),
        "qty_start": _num(item.get("startVolume")),
        "avg_cost": avg,
        "mkt_price": px,
        "px_src": "settrade-apigw-rest",
        "mkt_value": mv,
        "amount_cost": _mv(item, "amount") or qty * avg,
        "status": "",
        "ts_level": "",
        "is_ts": False,
        "unrealized_pl": _mv(item, "profit"),
        "percent_unrealized_pl": _mv(item, "percentProfit"),
        "realized_pl": _mv(item, "realizeProfit"),
        "flags": ",".join(flags),
        "raw": item,
    }


def _acct_type(a: dict):
    at = a.get("accountType")
    if isinstance(at, dict):
        return at.get("display") or at.get("commonValue") or ""
    return at or ""


def _acct_meta(a: dict, current_acct) -> dict:
    return {
        "account_no": a.get("accountNo"),
        "account_name": a.get("accountName"),
        "system_type": a.get("systemType"),
        "account_type": _acct_type(a),
        "front_type": a.get("frontType"),
        "can_trade": bool(a.get("canTrade")),
        "is_empty": bool(a.get("isEmptyAccount")),
        "is_current": a.get("accountNo") == current_acct,
    }


def _norm_order(o: dict, acct) -> dict:
    """Normalize one REST /orders row (or a store orderStatus row — both
    carry vol/matched/balance/cancelled under slightly different names)."""
    def pick(*ks):
        for k in ks:
            if o.get(k) is not None:
                return o.get(k)
        return None
    px = pick("price")
    return {
        "order_no": pick("orderNo", "orderNoSeos"),
        "symbol": o.get("symbol"),
        "side": pick("side", "showSide"),
        "status": o.get("status"),
        "show_status": pick("showOrderStatus", "showStatus"),
        "vol": _num(pick("vol", "volume")),
        "matched": _num(pick("matched", "matchedVolume")),
        "balance": _num(pick("balance", "balanceVolume")),
        "cancelled": _num(pick("cancelled", "cancelledVolume")),
        "price": _num(px.get("value") if isinstance(px, dict) else px),
        "price_type": pick("priceType", "showPriceType"),
        "trade_date": pick("tradeDate"),
        "entry_date": pick("entryDate", "orderDate"),
        "entry_time": pick("entryTime", "orderTime"),
        "account": acct or o.get("accountNo"),
        "can_cancel": bool(o.get("canCancel")),
        "validity": pick("validity", "showValidity"),
        "reject_reason": o.get("rejectReason") or "",
    }


def _orders_section(data: dict, as_of: str) -> dict:
    """Open/stale order counts from REST /orders (per equity account)
    plus the store orderStatus lists (derivatives/DCA/conditional
    coverage the equity REST feed lacks)."""
    rest = data.get("rest") or {}
    rest_orders = rest.get("orders") or {}
    today = datetime.now(ICT).strftime("%Y-%m-%d")
    out = {"src": "settrade-apigw-rest", "as_of": as_of,
           "accounts": {}, "open_orders": 0, "stale_open_orders": 0,
           "store_open_orders": 0, "store_lists": {}}
    for acct, res in rest_orders.items():
        payload = (res or {}).get("data")
        rows = payload if isinstance(payload, list) else []
        norm = [_norm_order(o, acct) for o in rows]
        out["accounts"][acct] = norm
        out["open_orders"] += sum(1 for o in norm if o["balance"] > 0)
        out["stale_open_orders"] += sum(
            1 for o in norm
            if o["balance"] > 0 and o["trade_date"]
            and o["trade_date"] < today)
    for lname, rows in (data.get("orderStatusLists") or {}).items():
        rows = rows or []
        out["store_lists"][lname] = len(rows)
        out["store_open_orders"] += sum(
            1 for o in rows
            if _num(o.get("balanceVolume")) > 0)
    return out


def _deal_num(d: dict, *keys):
    """First numeric value among candidate deal-row keys; understands
    {value, decimalPlaces} money objects and numeric strings."""
    for k in keys:
        v = d.get(k)
        if v is None:
            continue
        if isinstance(v, dict):
            v = v.get("value", v.get("amount"))
        try:
            f = float(v)
        except (TypeError, ValueError):
            continue
        if f == f:  # not NaN
            return f
    return None


def _norm_fill(d: dict, order: dict, acct, fis) -> dict:
    """Normalize one /orders/{orderNoFis}/deals execution into the
    settrade-sync fills.jsonl schema consumed by
    settrade_email_sync.build_live_positions (fields: source,
    doc_number, doc_kind, contract, security, trade_date, quantity,
    unit_price, direction, fee_*, net_amount_thb).

    Real deal-row schema observed live 2026-12-28 (verify dispatch
    ...-spec-gap): {dealDateTime ISO, dealId str, tradeId, volume,
    price{value,decimalPlaces}} — NO symbol/side/account/fee fields;
    those come from the parent /orders row (direction) or are simply
    absent (fees -> None; the email-sync consumer only uses
    trade_date/security/quantity/unit_price/direction). deal_raw
    preserves the raw row regardless."""
    qty = _deal_num(d, "volume", "dealVolume", "qty", "quantity",
                    "matchedVolume", "volumeTraded", "dealQty",
                    "executedVolume")
    px = _deal_num(d, "price", "dealPrice", "executionPrice",
                   "avgPrice", "matchedPrice", "dealPriceValue")
    t = next((d.get(k) for k in
              ("tradeTime", "dealTime", "time", "executedTime",
               "transactTime", "dealDateTime", "tradeDateTime")
              if d.get(k) is not None), None)
    side = str(order.get("side") or order.get("showSide") or "")
    direction = ("buy" if side.lower().startswith("b")
                 else "sell" if side.lower().startswith("s") else "")
    fees = {}
    for fk, keys in (("fee_comm", ("commission", "feeCommission",
                                   "brokerageFee", "brokerage")),
                     ("fee_trading", ("tradingFee", "feeTrading",
                                      "feeTradingValue")),
                     ("fee_clearing", ("clearingFee", "feeClearing")),
                     ("fee_vat", ("vat", "feeVat", "vatFee"))):
        v = _deal_num(d, *keys)
        if v is not None:
            fees[fk] = v
    qty = qty or 0.0
    if px is None:
        px = _num((order.get("price") or {}).get("value")
                  if isinstance(order.get("price"), dict)
                  else order.get("price")) or None
    amount = qty * px if (qty and px) else None
    fee_total = sum(fees.values())
    otrade = order.get("tradeDate")
    if t and otrade and len(str(t)) <= 8:
        deal_dt = f"{otrade} {t}"
    else:
        deal_dt = t or otrade
    sym = order.get("symbol") or d.get("symbol")
    try:
        raw_s = json.dumps(d, ensure_ascii=False, default=str)
    except Exception:
        raw_s = str(d)
    row = {
        "source": "settrade-aihub",
        "mailbox_id": f"aihub:{acct}:{fis}",
        "email_date": None,
        "account": acct,
        "doc_number": str(order.get("orderNoSeos")
                          or order.get("orderNo") or fis),
        "doc_kind": "buy" if direction == "buy" else "sell",
        "contract": str(order.get("orderNoSeos")
                        or order.get("orderNo") or ""),
        "security": sym,
        "trade_date": otrade,
        "settle_date": None,
        "quantity": qty,
        "unit_price": px,
        "amount_thb": amount,
        "fee_comm": fees.get("fee_comm"),
        "fee_trading": fees.get("fee_trading"),
        "fee_clearing": fees.get("fee_clearing"),
        "fee_vat": fees.get("fee_vat"),
        "net_amount_thb": (amount - fee_total
                           if amount is not None else None),
        "drcr": "D" if direction == "buy" else "C" if direction == "sell" else "",
        "direction": direction,
        "order_no_fis": str(fis),
        "order_no_seos": str(order.get("orderNoSeos") or ""),
        "order_side": order.get("side"),
        "order_status": order.get("status"),
        "deal_time": deal_dt,
        "deal_id": d.get("dealId"),
        "deal_raw": ({"_truncated": True, "head": raw_s[:4000]}
                     if len(raw_s) > 4000 else d),
    }
    row["dedup_key"] = hashlib.sha1(
        f"{acct}|{fis}|{raw_s}".encode()).hexdigest()[:24]
    return row


def _fills_section(data: dict, as_of: str) -> dict:
    """Fills blotter from rest.deals (per-order executions fetched for
    every matched>0 order in the /orders window) + pending list for
    matched orders whose deals payload is still empty."""
    rest = data.get("rest") or {}
    deals = rest.get("deals") or {}
    orders_rest = rest.get("orders") or {}
    out = {"src": "settrade-apigw-rest", "as_of": as_of,
           "accounts": {}, "n_deals": 0, "n_filled_orders": 0,
           "pending_orders": [], "rows": []}
    for acct, byorder in deals.items():
        ores = orders_rest.get(acct) or {}
        olist = (ores.get("data") if isinstance(ores.get("data"), list)
                 else [])
        omap = {str(o.get("orderNoFis")): o for o in olist
                if o.get("orderNoFis")}
        asec = {}
        for fis, res in (byorder or {}).items():
            payload = (res or {}).get("data")
            order = omap.get(str(fis)) or {}
            matched = _num(order.get("matched"))
            if isinstance(payload, list) and payload:
                asec[str(fis)] = {
                    "symbol": order.get("symbol"),
                    "order_no": order.get("orderNo")
                                or order.get("orderNoSeos"),
                    "matched": matched,
                    "n_deals": len(payload),
                }
                out["n_filled_orders"] += 1
                for d in payload[:50]:
                    if isinstance(d, dict):
                        out["rows"].append(_norm_fill(d, order, acct, fis))
                        out["n_deals"] += 1
            elif matched > 0:
                out["pending_orders"].append({
                    "account": acct, "order_no_fis": str(fis),
                    "order_no": order.get("orderNo")
                                or order.get("orderNoSeos"),
                    "symbol": order.get("symbol"),
                    "matched": matched,
                    "trade_date": order.get("tradeDate"),
                    "note": "matched>0 but /deals empty — executions "
                            "pending propagation or schema drift; "
                            "watched every cycle"})
        if asec:
            out["accounts"][acct] = asec
    out["rows"] = out["rows"][-100:]
    return out


def build_docs(data: dict) -> tuple[dict, dict]:
    items = data.get("equityItems") or []
    store_positions = [_position(it) for it in items]
    store_positions = [p for p in store_positions if p["ticker"]]
    store_by_t = {p["ticker"]: p for p in store_positions}
    total_mv = _num((data.get("equityTotal") or {}).get("marketValue")
                    if isinstance(data.get("equityTotal"), dict)
                    else data.get("equityTotal"))
    acct = data.get("accountInfo") or {}
    current_acct = acct.get("accountNo")
    rest = data.get("rest") or {}
    registry = rest.get("registry") or {}
    portfolios = rest.get("portfolios") or {}
    equity_registry = registry.get("equity") or []
    now = datetime.now(ICT)
    sync_time = data.get("syncTime") or {}
    page_time = (sync_time.get("currentTime") or {}).get("datetime")
    as_of = page_time or data.get("capturedAt") or now.isoformat()
    orders = _orders_section(data, as_of)
    fills = _fills_section(data, as_of)

    er_store = data.get("ereport") or {}
    er_rest = ((rest.get("ereport") or {}).get("data")) or {}
    ereport = {
        "src": "settrade-apigw-rest",
        "as_of": as_of,
        "info": er_store.get("info") or er_rest or {},
        "needRefresh": er_store.get("needRefresh"),
        "isFetching": er_store.get("isFetching"),
    }

    accounts = []
    if equity_registry:
        # per-account books from apigw /portfolios — every equity
        # account under the login, selected or not (OPS-3333).
        for a in equity_registry:
            acct_no = a.get("accountNo")
            res = portfolios.get(acct_no) or {}
            pf = res.get("data") or {}
            positions = []
            for it in (pf.get("portfolioList") or []):
                p = _position_rest(it, acct_no)
                if not p["ticker"]:
                    continue
                if acct_no == current_acct:
                    sp = store_by_t.get(p["ticker"])
                    if sp:
                        for k in ("status", "ts_level", "is_ts",
                                  "qty_avail"):
                            p[k] = sp.get(k)
                        if sp.get("mkt_price"):
                            p["mkt_price"] = sp["mkt_price"]
                            p["px_src"] = "settrade-wma"
                positions.append(p)
            if acct_no == current_acct:
                have = {p["ticker"] for p in positions}
                for sp in store_positions:
                    if sp["ticker"] not in have:
                        sp = dict(sp)
                        sp["account"] = acct_no
                        positions.append(sp)
            tot = pf.get("totalPortfolio") or {}
            t_mv = _mv(tot, "marketValue")
            if not t_mv:
                t_mv = sum(p["mkt_value"] for p in positions)
            meta = _acct_meta(a, current_acct)
            meta.update({
                "account": acct_no,
                "n_positions": len(positions),
                "mkt_value_thb": t_mv,
                "positions": positions,
                "rest_status": ("ok" if isinstance(pf, dict) and
                                pf.get("portfolioList") is not None
                                else (res.get("http") or res.get("error")
                                      or "no-data")),
            })
            accounts.append(meta)
    else:
        # legacy fallback: store walk only sees the selected account.
        for p in store_positions:
            p["account"] = current_acct
        accounts.append({
            "account": current_acct,
            "account_no": current_acct,
            "account_name": acct.get("accountName"),
            "account_type": acct.get("systemType"),
            "system_type": acct.get("systemType"),
            "is_current": True,
            "n_positions": len(store_positions),
            "mkt_value_thb": total_mv or sum(
                p["mkt_value"] for p in store_positions),
            "positions": store_positions,
        })

    all_positions = [p for a in accounts for p in a["positions"]]
    grand_mv = sum(a["mkt_value_thb"] for a in accounts)
    if not grand_mv:
        grand_mv = total_mv or sum(p["mkt_value"] for p in all_positions)

    live = {
        "ok": True,
        "source": "settrade-aihub-streaming",
        "generated_at": now.isoformat(),
        "as_of": as_of,
        "page_url": PAGE_URL,
        "account": {
            "account_no": acct.get("accountNo"),
            "account_type": acct.get("systemType"),
            "cash_balance": acct.get("cashBalance"),
            "credit_limit": acct.get("creditLimit"),
            "line_available": acct.get("lineAvailable"),
        },
        "accounts": accounts,
        "account_registry": {
            "src": "settrade-wma-store",
            "as_of": as_of,
            "default_account": _acct_meta(
                registry.get("defaultAccount") or {}, current_acct)
            if registry.get("defaultAccount") else None,
            "current_account": _acct_meta(
                registry.get("currentAccount") or {}, current_acct)
            if registry.get("currentAccount") else None,
            "market_rep_system_type":
                registry.get("marketRepSystemType"),
            "equity": [_acct_meta(a, current_acct)
                       for a in equity_registry],
            "derivatives": [_acct_meta(a, current_acct)
                            for a in (registry.get("derivatives") or [])],
            "fund": [_acct_meta(a, current_acct)
                     for a in (registry.get("fund") or [])],
        },
        "orders": orders,
        "fills": fills,
        "ereport": ereport,
        "total_mkt_value_thb": grand_mv,
        "sync": {
            "baseline": "settrade-wma-streaming",
            "store_path": data.get("storePath"),
            "coverage": "SETtrade WMA streaming page via AI Hub eval_js "
                        "(React store) + apigw REST portfolios/orders "
                        "per account; broker book incl. corporate "
                        "actions; prices = last streamed marks",
            "n_derivatives": len(data.get("derivativesItems") or []),
            "n_accounts": len(accounts),
        },
    }

    catalog = {
        "schema": "settrade-portfolio/1",
        "generated_at": now.isoformat(),
        "as_of": as_of,
        "captured_at": data.get("capturedAt"),
        "source": "settrade-wma-streaming",
        "page_url": PAGE_URL,
        "account": acct,
        "accounts": live["account_registry"],
        "equity": {
            "total": data.get("equityTotal") or {},
            "symbolList": data.get("equitySymbolList") or [],
            "items": items,
        },
        "derivatives": {
            "total": data.get("derivativesTotal") or {},
            "symbolList": data.get("derivativesSymbolList") or [],
            "items": data.get("derivativesItems") or [],
        },
        "market": {
            "statuses": data.get("marketStatuses") or [],
            "syncTime": data.get("syncTime"),
        },
        "orders": orders,
        "fills": fills,
        "ereport": ereport,
        "positions": all_positions,
    }
    return live, catalog


# ---- writers ---------------------------------------------------------------

def write_outputs(live: dict, catalog: dict):
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    PORTFOLIO_DIR.mkdir(parents=True, exist_ok=True)
    SNAP_DIR.mkdir(parents=True, exist_ok=True)
    LIVE_PATH.write_text(json.dumps(live, indent=1, ensure_ascii=False))
    LATEST_PATH.write_text(json.dumps(catalog, indent=1,
                                      ensure_ascii=False))
    day = datetime.now(ICT).strftime("%Y-%m-%d")
    snap = SNAP_DIR / f"{day}.json"
    snap.write_text(json.dumps(catalog, indent=1, ensure_ascii=False))
    say(f"wrote {LIVE_PATH} ({sum(a['n_positions'] for a in live['accounts'])}"
        f" positions across {len(live['accounts'])} accounts, "
        f"฿{live['total_mkt_value_thb']:,.0f})")
    say(f"wrote {LATEST_PATH} + {snap}")


def _fmt(v, nd=2):
    try:
        return f"{float(v):,.{nd}f}"
    except (TypeError, ValueError):
        return "-"


def _position_md(p: dict, as_of: str) -> tuple[str, dict]:
    t = p["ticker"]
    md = [
        f"# {t} — SET equity position",
        "",
        f"qty {_fmt(p['qty'], 0)} · avail {_fmt(p['qty_avail'], 0)} · "
        f"avg ฿{_fmt(p['avg_cost'], 5)} · mkt ฿{_fmt(p['mkt_price'])} · "
        f"MV ฿{_fmt(p['mkt_value'])}",
        f"cost ฿{_fmt(p['amount_cost'])} · uPL ฿{_fmt(p['unrealized_pl'])} "
        f"({_fmt(p['percent_unrealized_pl'])}%) · realized "
        f"฿{_fmt(p['realized_pl'])}",
        f"status {p.get('status') or '-'} · ts {p.get('ts_level') or '-'}"
        f"{' (TS)' if p.get('is_ts') else ''}"
        + (f" · flags {p['flags']}" if p.get("flags") else ""),
        "",
        f"as of {as_of} · source SETtrade WMA streaming (AI Hub) · "
        "collection settrade-portfolio",
    ]
    meta = {
        "kind": ["position"],
        "symbol": [t],
        "qty": [_fmt(p["qty"], 0)],
        "avg_cost": [_fmt(p["avg_cost"], 5)],
        "mkt_price": [_fmt(p["mkt_price"])],
        "mkt_value": [_fmt(p["mkt_value"])],
        "unrealized_pl": [_fmt(p["unrealized_pl"])],
        "percent_unrealized_pl": [_fmt(p["percent_unrealized_pl"])],
        "realized_pl": [_fmt(p["realized_pl"])],
        "status": [p.get("status") or ""],
        "ts_level": [p.get("ts_level") or ""],
        "as_of": [as_of],
        "source": ["settrade-wma-streaming"],
        "written_by": ["settrade-aihub-portfolio"],
    }
    return "\n".join(md), meta


def mddb_push(live: dict, catalog: dict) -> dict:
    """Upsert the catalog into MDDB via board-api /memory. Best-effort
    per doc; returns counts. Policy: collection settrade-portfolio must
    be declared in ssot.mddb-write-door.yml (door: required)."""
    if NO_MDDB:
        return {"skipped": "SETAHP_NO_MDDB"}
    sys.path.insert(0, str(REPO / "scripts"))
    try:
        from lib import memory_door
    except Exception as exc:
        return {"error": f"memory_door import: {exc}"}

    col = MDDB_COLLECTION
    as_of = str(catalog.get("as_of") or catalog.get("generated_at") or "")
    acct = catalog.get("account") or {}
    positions = catalog.get("positions") or []
    accounts = live.get("accounts") or []
    orders = catalog.get("orders") or live.get("orders") or {}
    stats = {"put": 0, "delete": 0, "errors": []}
    pos_keys = set()

    def put(key, md, meta):
        try:
            memory_door.put(collection=col, key=key, content_md=md,
                            meta=meta, tool="settrade-aihub-portfolio",
                            frm="chaba", timeout=30)
            stats["put"] += 1
        except Exception as exc:
            stats["errors"].append(f"{key}: {str(exc)[:160]}")

    def delete(key):
        try:
            memory_door.post_memory(
                {"op": "delete", "collection": col, "key": key,
                 "lang": "en", "from": "chaba"}, timeout=30)
            stats["delete"] += 1
        except Exception as exc:
            stats["errors"].append(f"del {key}: {str(exc)[:160]}")

    # account docs — one per equity account under the login (OPS-3333);
    # cash/credit fields only exist for the selected account.
    for a in accounts:
        ano = a.get("account_no") or a.get("account") or "unknown"
        is_cur = a.get("is_current") or ano == acct.get("accountNo")
        acct_md = [
            f"# SETtrade account {ano}",
            "",
            f"{a.get('account_name') or a.get('account_type') or '-'} · "
            f"system {a.get('system_type') or '-'} · "
            f"{'current' if is_cur else 'not selected'} · "
            f"{'empty' if a.get('is_empty') else 'active'}",
            f"positions {a.get('n_positions', len(a.get('positions') or []))}"
            f" · MV ฿{_fmt(a.get('mkt_value_thb'))}",
        ]
        if is_cur:
            acct_md += [
                "",
                f"cash ฿{_fmt(acct.get('cashBalance'))} · credit ฿"
                f"{_fmt(acct.get('creditLimit'), 0)} · line ฿"
                f"{_fmt(acct.get('lineAvailable'))}",
            ]
        acct_md += [
            "",
            f"as of {as_of} · source SETtrade WMA streaming + apigw "
            "REST (AI Hub)",
        ]
        put(f"account/{ano}", "\n".join(acct_md),
            {"kind": ["account"], "account_no": [str(ano)],
             "system_type": [str(a.get("system_type") or "")],
             "account_name": [str(a.get("account_name") or "")],
             "is_current": ["true" if is_cur else "false"],
             "n_positions": [str(a.get("n_positions",
                                      len(a.get("positions") or [])))],
             "market_value": [_fmt(a.get("mkt_value_thb"))],
             "as_of": [as_of], "source": ["settrade-wma-streaming"],
             "written_by": ["settrade-aihub-portfolio"]})

    # per-position docs — key equity/<SYM>, or equity/<acct>/<SYM> when
    # the same symbol is held in more than one account.
    ticker_accts = {}
    for p in positions:
        ticker_accts.setdefault(p["ticker"], set()).add(
            p.get("account") or "")
    seen = set()
    for p in positions:
        t = p["ticker"]
        seen.add(t)
        acct_no = p.get("account") or ""
        key = (f"equity/{acct_no}/{t}"
               if len(ticker_accts.get(t) or ()) > 1 else f"equity/{t}")
        pos_keys.add(key)
        md, meta = _position_md(p, as_of)
        meta["account_no"] = [str(acct_no)]
        meta["px_src"] = [str(p.get("px_src") or "")]
        put(key, md, meta)
    for it in catalog.get("derivatives", {}).get("items") or []:
        sym = it.get("symbol") or it.get("underlying") or "?"
        seen.add(f"DERIV:{sym}")
        body = json.dumps(it, ensure_ascii=False, indent=1)[:4000]
        put(f"derivatives/{sym}",
            f"# {sym} — SET derivatives position\n\n```json\n{body}\n```\n\n"
            f"as of {as_of} · source SETtrade WMA streaming (AI Hub)",
            {"kind": ["position"], "symbol": [str(sym)],
             "book": ["derivatives"], "as_of": [as_of],
             "source": ["settrade-wma-streaming"],
             "written_by": ["settrade-aihub-portfolio"]})

    # drop position docs no longer held — previous doc-key set comes
    # from state.json position_keys (LATEST_PATH is already overwritten).
    prev_keys = set()
    try:
        st = json.loads(STATE_PATH.read_text())
        prev_keys = set(st.get("position_keys") or [])
        if not prev_keys:  # pre-OPS-3333 state: bare ticker symbols
            prev_keys = {f"equity/{t}" for t in (st.get("symbols") or [])
                         if not str(t).startswith("DERIV:")}
            prev_keys |= {f"derivatives/{str(t)[6:]}"
                          for t in (st.get("symbols") or [])
                          if str(t).startswith("DERIV:")}
    except Exception:
        pass
    deriv_keys = {f"derivatives/{it.get('symbol') or it.get('underlying') or '?'}"
                  for it in catalog.get("derivatives", {}).get("items") or []}
    for key in sorted(prev_keys - pos_keys - deriv_keys):
        delete(key)

    # orders doc — today's order blotter per account + open/stale counts
    o_rows = ["| acct | order | symbol | side | status | vol | matched "
              "| bal | px | date |", "|---|---|---|---|---|---|---|---|---|---|"]
    n_orders = 0
    for acct_no, orows in sorted((orders.get("accounts") or {}).items()):
        for o in orows or []:
            n_orders += 1
            if len(o_rows) > 120:
                break
            o_rows.append(
                f"| {acct_no} | {o.get('order_no') or '-'} | "
                f"{o.get('symbol') or '-'} | {o.get('side') or '-'} | "
                f"{o.get('show_status') or o.get('status') or '-'} | "
                f"{_fmt(o.get('vol'), 0)} | {_fmt(o.get('matched'), 0)} | "
                f"{_fmt(o.get('balance'), 0)} | {_fmt(o.get('price'))} | "
                f"{o.get('trade_date') or '-'} |")
    orders_md = [
        f"# SET order blotter {as_of[:10]}",
        "",
        f"{n_orders} orders · open {_fmt(orders.get('open_orders'), 0)} · "
        f"stale-open {_fmt(orders.get('stale_open_orders'), 0)} · "
        f"store-list open {_fmt(orders.get('store_open_orders'), 0)}",
        "",
        "store lists: " + ", ".join(
            f"{k}={v}" for k, v in sorted(
                (orders.get("store_lists") or {}).items())),
        "",
        "\n".join(o_rows),
        "",
        f"as of {as_of} · source apigw /orders + WMA store "
        "orderStatus (AI Hub)",
    ]
    put("orders/latest", "\n".join(orders_md),
        {"kind": ["orders"], "as_of": [as_of],
         "n_orders": [str(n_orders)],
         "open_orders": [str(int(orders.get("open_orders") or 0))],
         "stale_open_orders":
             [str(int(orders.get("stale_open_orders") or 0))],
         "store_open_orders":
             [str(int(orders.get("store_open_orders") or 0))],
         "source": ["settrade-apigw-rest"],
         "written_by": ["settrade-aihub-portfolio"]})

    # fills doc — per-order executions captured this run + matched
    # orders still awaiting deal propagation (card ...925304)
    fl = catalog.get("fills") or {}
    f_rows = ["| acct | order | symbol | qty | px | time |",
              "|---|---|---|---|---|---|"]
    for r in (fl.get("rows") or [])[-60:]:
        f_rows.append(
            f"| {r.get('account') or '-'} | {r.get('doc_number') or '-'} | "
            f"{r.get('security') or '-'} | {_fmt(r.get('quantity'), 0)} | "
            f"{_fmt(r.get('unit_price'))} | {r.get('deal_time') or '-'} |")
    pend = fl.get("pending_orders") or []
    fills_md = [
        f"# SETtrade fills {as_of[:10]}",
        "",
        f"{fl.get('n_deals', 0)} executions across "
        f"{fl.get('n_filled_orders', 0)} filled order(s) · "
        f"{len(pend)} matched order(s) awaiting /deals",
        "",
        "\n".join(f_rows),
    ]
    if pend:
        fills_md += ["", "pending:"] + [
            f"- {p.get('account')} order {p.get('order_no') or p.get('order_no_fis')} "
            f"{p.get('symbol')} matched {p.get('matched')} ({p.get('trade_date')})"
            for p in pend[:20]]
    fills_md += [
        "",
        f"as of {as_of} · source apigw /orders/{{orderNoFis}}/deals "
        "(AI Hub) · shared feed ~/set-eval/settrade-sync/fills.jsonl",
    ]
    put("fills/latest", "\n".join(fills_md),
        {"kind": ["fills"], "as_of": [as_of],
         "n_deals": [str(int(fl.get("n_deals") or 0))],
         "n_filled_orders": [str(int(fl.get("n_filled_orders") or 0))],
         "n_pending": [str(len(pend))],
         "source": ["settrade-apigw-rest"],
         "written_by": ["settrade-aihub-portfolio"]})

    # daily snapshot doc — all equity accounts under the login
    et = catalog.get("equity", {}).get("total") or {}
    acct_lines = [f"{a.get('account_no')}: {a.get('n_positions')} pos · "
                  f"฿{_fmt(a.get('mkt_value_thb'))}"
                  for a in accounts]
    rows = ["| account | symbol | qty | avg | mkt | MV | uPL | %uPL |",
            "|---|---|---|---|---|---|---|---|"]
    for p in sorted(positions, key=lambda x: -x["mkt_value"]):
        rows.append(
            f"| {p.get('account') or '-'} | {p['ticker']} | "
            f"{_fmt(p['qty'], 0)} | "
            f"{_fmt(p['avg_cost'], 5)} | {_fmt(p['mkt_price'])} | "
            f"{_fmt(p['mkt_value'])} | {_fmt(p['unrealized_pl'])} | "
            f"{_fmt(p['percent_unrealized_pl'])}% |")
    snap_md = [
        f"# SET equity snapshot {as_of[:10]}",
        "",
        "accounts: " + " · ".join(acct_lines),
        "",
        f"{len(positions)} positions · cost ฿{_fmt(et.get('amount'))} · "
        f"MV ฿{_fmt(live.get('total_mkt_value_thb'))} · P/L ฿"
        f"{_fmt(et.get('profit'))} ({_fmt(et.get('percentProfit'))}%) · "
        f"realized ฿{_fmt(et.get('realizeProfit'))}",
        "",
        "\n".join(rows),
        "",
        f"source SETtrade WMA streaming + apigw REST (AI Hub)",
    ]
    put(f"snapshot/{as_of[:10]}", "\n".join(snap_md),
        {"kind": ["snapshot"], "as_of": [as_of],
         "n_positions": [str(len(positions))],
         "n_accounts": [str(len(accounts))],
         "market_value": [_fmt(live.get("total_mkt_value_thb"))],
         "amount": [_fmt(et.get("amount"))],
         "profit": [_fmt(et.get("profit"))],
         "source": ["settrade-wma-streaming"],
         "written_by": ["settrade-aihub-portfolio"]})

    # catalog index
    idx_md = [
        "# SETtrade portfolio catalog",
        "",
        f"{len(accounts)} equity accounts · {len(positions)} positions · "
        f"MV ฿{_fmt(live.get('total_mkt_value_thb'))} · as of {as_of}",
        "",
        "accounts: " + ", ".join(
            str(a.get("account_no")) for a in accounts),
        "",
        "symbols: " + ", ".join(sorted({p["ticker"] for p in positions})),
        "",
        f"orders: {orders.get('open_orders', 0)} open / "
        f"{orders.get('stale_open_orders', 0)} stale (orders/latest)",
        "",
        "keys: account/<acct> · equity/<SYM> (or equity/<acct>/<SYM> "
        "on cross-account collision) · derivatives/<SYM> · orders/latest "
        "· fills/latest · snapshot/<YYYY-MM-DD> · catalog/index",
        "",
        "source SETtrade WMA streaming + apigw REST via AI Hub "
        "(scripts/trading/set/settrade_aihub_portfolio.py)",
    ]
    put("catalog/index", "\n".join(idx_md),
        {"kind": ["index"], "as_of": [as_of],
         "n_positions": [str(len(positions))],
         "n_accounts": [str(len(accounts))],
         "open_orders": [str(int(orders.get("open_orders") or 0))],
         "stale_open_orders":
             [str(int(orders.get("stale_open_orders") or 0))],
         "symbols": [",".join(sorted({p["ticker"] for p in positions}))],
         "source": ["settrade-wma-streaming"],
         "written_by": ["settrade-aihub-portfolio"]})

    stats["collection"] = col
    return stats


def emit_fills(catalog: dict) -> dict:
    """Append newly-seen deal executions to the shared fills feed
    (FILLS_PATH = ~/set-eval/settrade-sync/fills.jsonl — the same file
    settrade_email_sync._iter_fills consumes when rebuilding
    set_positions_live.json, so the daily positions rebuild picks up
    aihub fills with zero consumer changes).

    Dedup is mandatory: /orders covers only ~1-2 days and this job runs
    every 30min, so each execution is seen dozens of times. seen keys
    persist in state.json (survives via save_state's read-modify-write)."""
    rows = ((catalog.get("fills") or {}).get("rows")) or []
    if not rows:
        return {"new": 0, "seen_total": 0}
    st = _read_state()
    seen = set(st.get("seen_fills") or [])
    new_keys = []
    n_new = 0
    FILLS_PATH.parent.mkdir(parents=True, exist_ok=True)
    with FILLS_PATH.open("a") as tf:
        for r in rows:
            key = r.get("dedup_key")
            if not key or key in seen:
                continue
            seen.add(key)
            new_keys.append(key)
            tf.write(json.dumps(r, ensure_ascii=False, default=str) + "\n")
            n_new += 1
    if new_keys:
        st["seen_fills"] = (list(st.get("seen_fills") or [])
                            + new_keys)[-4000:]
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        STATE_PATH.write_text(json.dumps(st, indent=1, ensure_ascii=False))
    if n_new:
        say(f"fills: appended {n_new} new execution(s) -> {FILLS_PATH}")
    return {"new": n_new, "seen_total": len(seen)}


# ---- state -----------------------------------------------------------------

def market_open(now=None):
    """SET session approx: Mon-Fri 10:00-16:30 ICT. SET holidays are not
    modeled — a holiday outage can false-positive one alert."""
    now = now or datetime.now(ICT)
    if now.weekday() >= 5:
        return False
    mins = now.hour * 60 + now.minute
    return 10 * 60 <= mins <= 16 * 60 + 30


def _send_alert(text: str) -> bool:
    """TG via the shared gold-bot sender (ChabaGold group), relay
    fallback. Best-effort — returns True only on a confirmed send."""
    try:
        sys.path.insert(0, str(REPO / "experiments" / "gold-thb-usd-causality" / "live"))
        import tg_send
        resp = tg_send.send_gold_bot(text)
        if resp is None:
            resp = tg_send.send_relay(8919, text, project_id="portfolio")
        return bool(resp and resp.get("ok"))
    except Exception as exc:
        say(f"alert send failed: {exc}")
        return False


def save_state(live: dict, catalog: dict, mddb: dict):
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    positions = catalog.get("positions") or []
    syms = sorted({p["ticker"] for p in positions}
                  | {f"DERIV:{it.get('symbol') or it.get('underlying') or '?'}"
                     for it in (catalog.get("derivatives", {})
                                .get("items") or [])})
    # MDDB doc keys actually written this run (equity/<SYM> or
    # equity/<acct>/<SYM> on cross-account collision) — the deletion
    # sweep in mddb_push diffs these against the previous run.
    ticker_accts = {}
    for p in positions:
        ticker_accts.setdefault(p["ticker"], set()).add(
            p.get("account") or "")
    pos_keys = set()
    for p in positions:
        t = p["ticker"]
        acct_no = p.get("account") or ""
        pos_keys.add(f"equity/{acct_no}/{t}"
                     if len(ticker_accts.get(t) or ()) > 1
                     else f"equity/{t}")
    orders = live.get("orders") or {}
    st = _read_state()
    st.update({
        "last_run": datetime.now(ICT).isoformat(),
        "last_ok": True,
        "generated_at": live.get("generated_at"),
        "as_of": live.get("as_of"),
        "n_positions": sum(a.get("n_positions", 0)
                           for a in live.get("accounts") or []),
        "n_accounts": len(live.get("accounts") or []),
        "accounts": [a.get("account_no") or a.get("account")
                     for a in live.get("accounts") or []],
        "total_mkt_value_thb": live["total_mkt_value_thb"],
        "symbols": syms,
        "position_keys": sorted(pos_keys),
        "open_orders": orders.get("open_orders", 0),
        "stale_open_orders": orders.get("stale_open_orders", 0),
        "store_open_orders": orders.get("store_open_orders", 0),
        "mddb": mddb,
        "fail_streak": 0,
        "alerted_at": None,
    })
    STATE_PATH.write_text(json.dumps(st, indent=1, ensure_ascii=False))


def _alert_stale_orders(live: dict):
    """TG alert when working orders carried over from a previous trade
    date exist (forgotten-order risk). Throttled by ALERT_REPEAT_S."""
    orders = live.get("orders") or {}
    n = int(orders.get("stale_open_orders") or 0)
    if not n:
        return
    now = datetime.now(ICT)
    if not market_open(now):
        return
    st = _read_state()
    last = st.get("orders_alerted_at")
    try:
        age = ((now - datetime.fromisoformat(str(last))).total_seconds()
               if last else None)
    except Exception:
        age = None
    if age is not None and age <= ALERT_REPEAT_S:
        return
    stale = [o for rows in (orders.get("accounts") or {}).values()
             for o in rows
             if o.get("balance", 0) > 0 and o.get("trade_date")
             and o["trade_date"] < now.strftime("%Y-%m-%d")]
    detail = "; ".join(
        f"{o.get('symbol')} {o.get('side')} {o.get('vol')}@"
        f"{_fmt(o.get('price'))} ({o.get('trade_date')})"
        for o in stale[:5])
    text = (f"[settrade-orders] {n} stale open order(s) on SETtrade "
            f"(working since before today): {detail}. "
            f"Check WMA order status.")
    if _send_alert(text):
        st["orders_alerted_at"] = now.isoformat()
        STATE_PATH.write_text(json.dumps(st, indent=1, ensure_ascii=False))
        say(f"stale-order alert sent (n={n})")


def fail_state(exc: Exception):
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    try:
        st = json.loads(STATE_PATH.read_text())
    except Exception:
        st = {}
    now = datetime.now(ICT)
    streak = int(st.get("fail_streak") or 0) + 1
    st.update({
        "last_run": now.isoformat(),
        "last_ok": False,
        "last_error": str(exc)[:400],
        "fail_streak": streak,
    })
    STATE_PATH.write_text(json.dumps(st, indent=1, ensure_ascii=False))
    # Market-hours-gated dead-feed alert: >=ALERT_AFTER consecutive
    # failures while SET is open, repeat at most every ALERT_REPEAT_S.
    # Off-hours/holiday failures stay quiet (stale data is expected).
    if streak >= ALERT_AFTER and market_open(now):
        last_alert = st.get("alerted_at")
        try:
            age = (now - datetime.fromisoformat(str(last_alert))
                   ).total_seconds() if last_alert else None
        except Exception:
            age = None
        if age is None or age > ALERT_REPEAT_S:
            last_good = st.get("generated_at") or "never"
            text = (
                f"[settrade-feed] WMA portfolio extract failing "
                f"({streak} runs) — last good {last_good}. "
                f"Error: {str(exc)[:160]}. If the SETtrade session "
                f"expired, re-login on tony-dell.")
            if _send_alert(text):
                st["alerted_at"] = now.isoformat()
                STATE_PATH.write_text(
                    json.dumps(st, indent=1, ensure_ascii=False))
                say(f"alert sent (streak={streak})")


def main() -> int:
    if OFF_FILE.exists():
        say("off-file present — exit")
        return 0
    try:
        data = extract()
        if not data.get("ok"):
            raise RuntimeError(f"extract returned not-ok: {data.get('error')}")
        live, catalog = build_docs(data)
        write_outputs(live, catalog)
        mddb = mddb_push(live, catalog)
        fills_stats = emit_fills(catalog)
        save_state(live, catalog, mddb)
        _alert_stale_orders(live)
        if mddb.get("errors"):
            say(f"mddb: {mddb['put']} put / {mddb.get('delete', 0)} del, "
                f"{len(mddb['errors'])} error(s): {mddb['errors'][0]}")
        else:
            say(f"mddb: {mddb.get('put', 0)} put / "
                f"{mddb.get('delete', 0)} del -> {mddb.get('collection')}")
        fl = catalog.get("fills") or {}
        say(f"fills: {fl.get('n_deals', 0)} deal(s) / "
            f"{fl.get('n_filled_orders', 0)} filled order(s), "
            f"{len(fl.get('pending_orders') or [])} pending, "
            f"{fills_stats.get('new', 0)} new -> fills.jsonl")
        return 0
    except Exception as exc:
        say(f"FAILED: {exc}")
        fail_state(exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())

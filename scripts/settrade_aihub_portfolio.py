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
PAGE_URL = os.environ.get(
    "AIHUB_PAGE_URL",
    "https://wma1.settrade.com/realtime/streaming7/StreamingPage.jsp")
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
    the job runs on tony-dell where the Chrome + bridge are)."""
    return (AIHUB_DIR / "commands.json").exists()


def _enqueue(aihub, cmd):
    if _bridge_local():
        p = AIHUB_DIR / "commands.json"
        try:
            d = json.loads(p.read_text())
        except Exception:
            d = {}
        d.setdefault("commands", []).append(cmd)
        p.write_text(json.dumps(d, indent=1))
        return 0, "", ""
    return aihub.enqueue(cmd)


def _wait_result(aihub, cmd_id, timeout):
    """Poll /status for the ack. Local mode reads the bridge HTTP API
    directly; remote mode ssh'es with the id as argv — aihub-cmd's
    wait_result has a bash-quoting bug that strips the id's quotes."""
    if not _ID_RE.fullmatch(cmd_id):
        raise ValueError(f"bad command id {cmd_id!r}")
    deadline = time.time() + timeout
    ssh_script = (
        "curl -s -m 5 http://127.0.0.1:9876/status | python3 -c '"
        "import json,sys\n"
        "d=json.load(sys.stdin)\n"
        "for x in (d.get(\"recentResults\") or []):\n"
        "    if x.get(\"id\")==sys.argv[1]:\n"
        "        print(json.dumps(x)); break\n"
        f"' {cmd_id}")
    while time.time() < deadline:
        try:
            if _bridge_local():
                d = json.load(urllib.request.urlopen(
                    BRIDGE_STATUS, timeout=10))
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
            "tab_id": tid, "url": PAGE_URL,
        }, EVAL_TIMEOUT)
        if res.get("ok"):
            return tid
        say(f"pinned tab {tid} gone ({res.get('error')}) — re-resolving")
        _pin_tab(None)
    res = _enqueue_wait(aihub, {
        "id": f"{cid}-new", "action": "navigate", "url": PAGE_URL,
    }, EVAL_TIMEOUT)
    if res.get("ok") and res.get("tab_id"):
        _pin_tab(res["tab_id"])
        return res["tab_id"]
    say(f"navigate failed: {res.get('error')}")
    return None


def _eval(aihub, code, tag, tab_id=None):
    cid = f"settrade-aihub-{tag}-{int(time.time())}"
    cmd = {"id": cid, "action": "eval_js", "url": PAGE_URL, "code": code}
    if tab_id:
        cmd["tab_id"] = tab_id
    res = _enqueue_wait(aihub, cmd, EVAL_TIMEOUT)
    if not res.get("ok"):
        raise RuntimeError(f"eval_js failed: {res.get('error')}")
    return res.get("data") or {}


def _click_portfolio(aihub, tab_id=None):
    cid = f"settrade-aihub-click-{int(time.time())}"
    cmd = {"id": cid, "action": "click", "url": PAGE_URL,
           "text": "Portfolio"}
    if tab_id:
        cmd["tab_id"] = tab_id
    res = _enqueue_wait(aihub, cmd, EVAL_TIMEOUT)
    if not res.get("ok"):
        say(f"click Portfolio failed: {res.get('error')}")
    return res


def extract() -> dict:
    """Pull the app store off the live page. Returns the eval payload."""
    if MOCK_JSON:
        say(f"mock mode — replaying {MOCK_JSON}")
        return json.loads(Path(MOCK_JSON).read_text())

    aihub = _aihub()
    tab_id = _ensure_tab(aihub)
    last_err = None
    clicked = False
    for attempt in range(1, ATTEMPTS + 1):
        try:
            data = _eval(aihub, EXTRACT_JS, f"eval{attempt}", tab_id)
        except Exception as exc:
            last_err = exc
            say(f"eval attempt {attempt} failed: {exc}")
            time.sleep(20)
            continue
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


def build_docs(data: dict) -> tuple[dict, dict]:
    items = data.get("equityItems") or []
    positions = [_position(it) for it in items]
    positions = [p for p in positions if p["ticker"]]
    total_mv = _num((data.get("equityTotal") or {}).get("marketValue")
                    if isinstance(data.get("equityTotal"), dict)
                    else data.get("equityTotal"))
    if not total_mv:
        total_mv = sum(p["mkt_value"] for p in positions)
    acct = data.get("accountInfo") or {}
    now = datetime.now(ICT)
    sync_time = data.get("syncTime") or {}
    page_time = (sync_time.get("currentTime") or {}).get("datetime")
    as_of = page_time or data.get("capturedAt") or now.isoformat()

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
        "accounts": [{
            "account": "merged", "account_type": "all",
            "n_positions": len(positions),
            "mkt_value_thb": total_mv,
            "positions": positions,
        }],
        "total_mkt_value_thb": total_mv,
        "sync": {
            "baseline": "settrade-wma-streaming",
            "store_path": data.get("storePath"),
            "coverage": "SETtrade WMA streaming page via AI Hub eval_js "
                        "(React store); broker book incl. corporate "
                        "actions; prices = last streamed marks",
            "n_derivatives": len(data.get("derivativesItems") or []),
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
        "orders": data.get("orderStatus") or {},
        "positions": positions,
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
    say(f"wrote {LIVE_PATH} ({len(live['accounts'][0]['positions'])} "
        f"positions, ฿{live['total_mkt_value_thb']:,.0f})")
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
    stats = {"put": 0, "delete": 0, "errors": []}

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

    # account doc
    acct_md = [
        "# SETtrade account " + str(acct.get("accountNo") or "?"),
        "",
        f"system {acct.get('systemType') or '-'} · cash ฿"
        f"{_fmt(acct.get('cashBalance'))} · credit ฿"
        f"{_fmt(acct.get('creditLimit'), 0)} · line ฿"
        f"{_fmt(acct.get('lineAvailable'))}",
        "",
        f"as of {as_of} · source SETtrade WMA streaming (AI Hub)",
    ]
    put(f"account/{acct.get('accountNo') or 'unknown'}",
        "\n".join(acct_md),
        {"kind": ["account"], "account_no": [str(acct.get("accountNo"))],
         "system_type": [str(acct.get("systemType") or "")],
         "as_of": [as_of], "source": ["settrade-wma-streaming"],
         "written_by": ["settrade-aihub-portfolio"]})

    # per-position docs
    seen = set()
    for p in positions:
        t = p["ticker"]
        seen.add(t)
        md, meta = _position_md(p, as_of)
        put(f"equity/{t}", md, meta)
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

    # drop position docs for symbols no longer held — previous symbol
    # set comes from state.json (LATEST_PATH is already overwritten).
    prev_syms = set()
    try:
        st = json.loads(STATE_PATH.read_text())
        prev_syms = set(st.get("symbols") or [])
    except Exception:
        pass
    for t in sorted(prev_syms - seen):
        if t.startswith("DERIV:"):
            delete(f"derivatives/{t[6:]}")
        else:
            delete(f"equity/{t}")

    # daily snapshot doc
    et = catalog.get("equity", {}).get("total") or {}
    rows = ["| symbol | qty | avg | mkt | MV | uPL | %uPL |",
            "|---|---|---|---|---|---|---|"]
    for p in sorted(positions, key=lambda x: -x["mkt_value"]):
        rows.append(
            f"| {p['ticker']} | {_fmt(p['qty'], 0)} | "
            f"{_fmt(p['avg_cost'], 5)} | {_fmt(p['mkt_price'])} | "
            f"{_fmt(p['mkt_value'])} | {_fmt(p['unrealized_pl'])} | "
            f"{_fmt(p['percent_unrealized_pl'])}% |")
    snap_md = [
        f"# SET equity snapshot {as_of[:10]}",
        "",
        f"{len(positions)} positions · cost ฿{_fmt(et.get('amount'))} · "
        f"MV ฿{_fmt(et.get('marketValue'))} · P/L ฿"
        f"{_fmt(et.get('profit'))} ({_fmt(et.get('percentProfit'))}%) · "
        f"realized ฿{_fmt(et.get('realizeProfit'))}",
        "",
        "\n".join(rows),
        "",
        f"source SETtrade WMA streaming (AI Hub) · account "
        f"{acct.get('accountNo')}",
    ]
    put(f"snapshot/{as_of[:10]}", "\n".join(snap_md),
        {"kind": ["snapshot"], "as_of": [as_of],
         "n_positions": [str(len(positions))],
         "market_value": [_fmt(et.get("marketValue"))],
         "amount": [_fmt(et.get("amount"))],
         "profit": [_fmt(et.get("profit"))],
         "source": ["settrade-wma-streaming"],
         "written_by": ["settrade-aihub-portfolio"]})

    # catalog index
    idx_md = [
        "# SETtrade portfolio catalog",
        "",
        f"account {acct.get('accountNo')} · {len(positions)} equity "
        f"positions · MV ฿{_fmt(et.get('marketValue'))} · as of {as_of}",
        "",
        "symbols: " + ", ".join(sorted(p["ticker"] for p in positions)),
        "",
        "keys: account/<acct> · equity/<SYM> · derivatives/<SYM> · "
        "snapshot/<YYYY-MM-DD> · catalog/index",
        "",
        "source SETtrade WMA streaming via AI Hub "
        "(scripts/settrade_aihub_portfolio.py)",
    ]
    put("catalog/index", "\n".join(idx_md),
        {"kind": ["index"], "as_of": [as_of],
         "n_positions": [str(len(positions))],
         "symbols": [",".join(sorted(p["ticker"] for p in positions))],
         "source": ["settrade-wma-streaming"],
         "written_by": ["settrade-aihub-portfolio"]})

    stats["collection"] = col
    return stats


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
    syms = sorted({p["ticker"] for p in catalog.get("positions") or []}
                  | {f"DERIV:{it.get('symbol') or it.get('underlying') or '?'}"
                     for it in (catalog.get("derivatives", {})
                                .get("items") or [])})
    st = _read_state()
    st.update({
        "last_run": datetime.now(ICT).isoformat(),
        "last_ok": True,
        "generated_at": live.get("generated_at"),
        "as_of": live.get("as_of"),
        "n_positions": live["accounts"][0]["n_positions"],
        "total_mkt_value_thb": live["total_mkt_value_thb"],
        "symbols": syms,
        "mddb": mddb,
        "fail_streak": 0,
        "alerted_at": None,
    })
    STATE_PATH.write_text(json.dumps(st, indent=1, ensure_ascii=False))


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
        save_state(live, catalog, mddb)
        if mddb.get("errors"):
            say(f"mddb: {mddb['put']} put / {mddb.get('delete', 0)} del, "
                f"{len(mddb['errors'])} error(s): {mddb['errors'][0]}")
        else:
            say(f"mddb: {mddb.get('put', 0)} put / "
                f"{mddb.get('delete', 0)} del -> {mddb.get('collection')}")
        return 0
    except Exception as exc:
        say(f"FAILED: {exc}")
        fail_state(exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())

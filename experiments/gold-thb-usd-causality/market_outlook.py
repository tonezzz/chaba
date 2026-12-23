#!/usr/bin/env python3
"""Market-Outlook call template + next-morning scorer — closes the
benchmark loop (card market-calls-auto-score).

Three subcommands, all stdlib-only (no pandas — runs on any checkout):

  emit [--date YYYY-MM-DD] [--out PATH]
      Write the canonical Market-Outlook wikitext skeleton. Each call
      carries a horizon tag (1h|halfday|1d|5d) and a screen marker:
      screen=cell:<ASSET>:<SIGNAL>:<HD> only when the call cites a
      signal-screen survivor (directional language licensed); anything
      else is screen=regime (descriptive only). Every call also gets a
      machine-readable CALL| line the scorer parses.

  score [--data DIR] [--state FILE] [--api URL] [--dry-run]
      Read every Education:Market-Outlook-YYYY-MM-DD lesson via
      board-api /lesson op=get, evaluate each CALL| line against the
      lab data dir, and rewrite the == Scorecard == / == Call detail ==
      block of Education:Market-Calls-Scorecard. Pending calls (window
      not yet reached) re-evaluate each run; state lives in
      data/market_calls_state.json so re-runs are idempotent.

  refresh-eligible [--data DIR] [--grids DIR] [--repo PATH]
      Rebuild the eligible-cell canon from the signal-screen grid CSVs
      (data/signal_screen_grid.csv + data/set_intraday/
      signal_screen_intraday_grid.csv) into
      docs/reports/signal-screen-eligible.json (committed) and
      data/signal_screen_eligible.json (local copy emit() reads).
      Run by the signal-screen-refresh job after signal_screen*.py.

CALL grammar (one per line, inside the <pre> machine block):

  CALL|<cid>|asset=<A>|horizon=<H>|screen=<S>|conf=<C>|expr=<E>|window=<W>

  asset   : XAU USDTHB EURUSD SET S50 SET100 SETHD MAI TDX
            K-FA K-WP K-TR K-FX GOLD FX
  horizon : 1h | halfday | 1d | 5d   (asset trading sessions after the
            outlook date; 1h/halfday use the set_intraday 1h archive)
  screen  : cell:<ASSET>:<SIGNAL>:<1d|5d|20d|60d> | regime
  conf    : low | low-med | med | high
  expr    : band:LO-HI | lt:N | lte:N | gt:N | gte:N |
            trend:up|dn|mixed | manual:<free text>
  window  : free text for humans (ignored by the scorer)

Scoring: band/level/trend evaluate at the horizon's bar close; trend:*
recomputes the px-vs-SMA50/200 state on data up to that bar. manual:*
records 'manual' (mechanical/ledger calls — tracked, not scored).
Missing series or unmatured windows yield no-data / pending.
"""
import argparse
import csv
import json
import re
import sys
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
REPO = ROOT.parent.parent
ICT = timezone(timedelta(hours=7))

try:
    sys.path.insert(0, str(REPO / "scripts" / "board"))
    import dispatch_repos as dr
    API = dr.board_api_base()
except Exception:
    API = "https://idc03.taila0626a.ts.net:10000"

SCORECARD_TOPIC = "Market-Calls-Scorecard"
OUTLOOK_RE = re.compile(r"^Market-Outlook-(\d{4}-\d{2}-\d{2})$")
THAI_MARK = "=== ไทย ==="

# asset -> (daily csv, column) ; NAV funds use 'nav'
DAILY_FILES = {
    "XAU": ("xau_usd.csv", "close"), "USDTHB": ("usd_thb.csv", "close"),
    "EURUSD": ("usd_eur.csv", "close"), "SET": ("set.csv", "close"),
    "S50": ("set50.csv", "close"), "SET100": ("set100.csv", "close"),
    "SETHD": ("sethd.csv", "close"), "MAI": ("mai.csv", "close"),
    "TDX": ("tdex-set50.csv", "close"),
    "K-FA": ("k-fixed-a.csv", "nav"), "K-WP": ("k-wpbalanced.csv", "nav"),
    "K-TR": ("k-treasury.csv", "nav"), "K-FX": ("k-fixedpro.csv", "nav"),
}
# asset -> set_intraday 1h file stem (collect_set_intraday safe_symbol)
INTRADAY_FILES = {
    "SET": "set_bk_1h", "S50": "set50_bk_1h", "SET100": "set100_bk_1h",
    "MAI": "mai_bk_1h", "SETHD": "sethd_bk_1h",
}
HORIZON_BARS = {"1h": 1, "halfday": -1}   # -1 = last bar of the day
HORIZON_DAYS = {"1d": 1, "5d": 5}
HORIZONS = set(HORIZON_BARS) | set(HORIZON_DAYS)

CALL_RE = re.compile(r"^CALL\|([^\n]+)$")
KV_RE = re.compile(r"^([a-z_]+)=(.*)$")


# ------------------------------------------------------------------
# data loading (stdlib)
# ------------------------------------------------------------------

def load_daily(data_dir: Path, asset: str):
    """-> (dates list[date], closes list[float]) or None."""
    spec = DAILY_FILES.get(asset)
    if not spec:
        return None
    fname, col = spec
    p = data_dir / fname
    if not p.exists():
        return None
    dates, vals = [], []
    with open(p, newline="") as f:
        for row in csv.DictReader(f):
            try:
                d = date.fromisoformat(str(row["date"])[:10])
                v = float(row[col])
            except (KeyError, TypeError, ValueError):
                continue
            dates.append(d)
            vals.append(v)
    if not dates:
        return None
    return dates, vals


def _ict_date(ts_epoch: float) -> date:
    return datetime.fromtimestamp(ts_epoch, tz=timezone.utc).astimezone(
        ICT).date()


def load_intraday_day(data_dir: Path, asset: str, day: date):
    """1h bars for one ICT date -> list[(hhmm, close)] or None."""
    stem = INTRADAY_FILES.get(asset)
    if not stem:
        return None
    p = data_dir / "set_intraday" / f"{stem}.csv"
    if not p.exists():
        return None
    rows = []
    with open(p, newline="") as f:
        for row in csv.DictReader(f):
            try:
                ts = float(row["ts"])
                c = float(row["close"])
            except (KeyError, TypeError, ValueError):
                continue
            if _ict_date(ts) == day:
                rows.append((ts, c))
    if not rows:
        return None
    rows.sort()
    return rows


def intraday_days(data_dir: Path, asset: str):
    """Sorted list of ICT dates present in the 1h archive."""
    stem = INTRADAY_FILES.get(asset)
    if not stem:
        return []
    p = data_dir / "set_intraday" / f"{stem}.csv"
    if not p.exists():
        return []
    days = set()
    with open(p, newline="") as f:
        for row in csv.DictReader(f):
            try:
                days.add(_ict_date(float(row["ts"])))
            except (KeyError, TypeError, ValueError):
                continue
    return sorted(days)


# ------------------------------------------------------------------
# CALL parsing + evaluation
# ------------------------------------------------------------------

def parse_calls(content: str):
    """English section only (before the Thai block) -> [call dict]."""
    en = content.split(THAI_MARK)[0]
    calls = []
    for line in en.splitlines():
        m = CALL_RE.match(line.strip())
        if not m:
            continue
        kv = {}
        for part in m.group(1).split("|"):
            part = part.strip()
            if not part:
                continue
            km = KV_RE.match(part)
            if km:
                kv[km.group(1)] = km.group(2).strip()
            elif "cid" not in kv:
                kv["cid"] = part          # bare first field = cid
        cid = kv.get("cid") or f"c{len(calls) + 1}"
        calls.append({
            "cid": cid,
            "asset": kv.get("asset", "").upper(),
            "horizon": kv.get("horizon", "").lower(),
            "screen": kv.get("screen", "regime"),
            "conf": kv.get("conf", ""),
            "expr": kv.get("expr", ""),
            "window": kv.get("window", ""),
        })
    return calls


def _sma(vals, i, w):
    if i + 1 < w:
        return None
    return sum(vals[i + 1 - w:i + 1]) / w


def trend_state_at(dates, vals, idx):
    """px>SMA50 & px>SMA200 state at index idx (up|dn|mixed|warm)."""
    px = vals[idx]
    s50, s200 = _sma(vals, idx, 50), _sma(vals, idx, 200)
    if s50 is None or s200 is None:
        return "warm"
    a50, a200 = px > s50, px > s200
    if a50 and a200:
        return "up"
    if not a50 and not a200:
        return "dn"
    return "mixed"


def _target_daily_idx(dates, outlook_d: date, horizon: str):
    """Index of the bar `horizon` sessions after outlook_d, or None."""
    after = [i for i, d in enumerate(dates) if d > outlook_d]
    if not after:
        return None
    n = HORIZON_DAYS[horizon]
    j = after[0] + (n - 1)
    return j if j < len(dates) else None


def eval_call(call: dict, data_dir: Path, outlook_d: date):
    """-> {result, actual, eval_date, licensed}"""
    asset, hz, expr = call["asset"], call["horizon"], call["expr"]
    licensed = call["screen"].startswith("cell:")
    base = {"licensed": licensed}
    if expr.startswith("manual:") or not expr:
        return {**base, "result": "manual", "actual": expr[7:] or "—",
                "eval_date": None}
    if hz in HORIZON_BARS:
        days = intraday_days(data_dir, asset)
        fut = [d for d in days if d > outlook_d]
        if not fut:
            return {**base, "result": "pending", "actual": "",
                    "eval_date": None}
        day = fut[0]
        bars = load_intraday_day(data_dir, asset, day)
        if not bars:
            return {**base, "result": "no-data", "actual": "",
                    "eval_date": str(day)}
        close = bars[-1][1] if hz == "halfday" else bars[0][1]
        return {**base, "result": _eval_expr(expr, close, None, None),
                "actual": f"{close:.4g} ({day})", "eval_date": str(day)}
    if hz not in HORIZON_DAYS:
        return {**base, "result": "no-data", "actual": f"bad horizon {hz}",
                "eval_date": None}
    spec = DAILY_FILES.get(asset)
    if spec is None:
        return {**base, "result": "no-data",
                "actual": f"no series for {asset or '?'}", "eval_date": None}
    loaded = load_daily(data_dir, asset)
    if loaded is None:
        return {**base, "result": "no-data", "actual": f"missing {spec[0]}",
                "eval_date": None}
    dates, vals = loaded
    ti = _target_daily_idx(dates, outlook_d, hz)
    if ti is None:
        return {**base, "result": "pending", "actual": "",
                "eval_date": None}
    px = vals[ti]
    if expr.startswith("trend:"):
        want = expr.split(":", 1)[1].strip().lower()
        got = trend_state_at(dates, vals, ti)
        ok = got == want or (want == "up" and got == "up")
        # 'mixed' calls accept warm too? keep strict; warm -> miss only
        # when enough history exists, else no-data
        if got == "warm":
            return {**base, "result": "no-data",
                    "actual": f"trend=warm @ {dates[ti]}",
                    "eval_date": str(dates[ti])}
        return {**base, "result": "hit" if ok else "miss",
                "actual": f"trend={got} @ {dates[ti]} px={px:.4g}",
                "eval_date": str(dates[ti])}
    return {**base, "result": _eval_expr(expr, px, None, None),
            "actual": f"{px:.4g} @ {dates[ti]}", "eval_date": str(dates[ti])}


def _eval_expr(expr, px, _a, _b):
    e = expr.strip()
    m = re.match(r"^band:([0-9.]+)\s*-\s*([0-9.]+)$", e)
    if m:
        lo, hi = float(m.group(1)), float(m.group(2))
        return "hit" if lo <= px <= hi else "miss"
    m = re.match(r"^(lte|lt|gte|gt|eq):([0-9.]+)$", e)
    if m:
        op, v = m.group(1), float(m.group(2))
        ok = {"lt": px < v, "lte": px <= v, "gt": px > v,
              "gte": px >= v, "eq": abs(px - v) < 1e-9}[op]
        return "hit" if ok else "miss"
    return "no-data"


# ------------------------------------------------------------------
# board-api lesson IO
# ------------------------------------------------------------------

def api_post(path: str, body: dict, timeout: int = 120) -> dict:
    req = urllib.request.Request(
        API + path, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=timeout))


def lesson_get(slug: str) -> dict:
    return api_post("/lesson", {"op": "get", "slug": slug,
                                "source": "wiki"})


def lesson_slug(topic: str) -> str:
    import hashlib
    return "lesson-" + hashlib.md5(topic.lower().encode()).hexdigest()[:12]


def lesson_list_outlooks() -> list:
    r = api_post("/lesson", {"op": "list", "source": "wiki"})
    rows = r.get("lessons") or []
    out = []
    for row in rows:
        t = str(row.get("topic") or "")
        m = OUTLOOK_RE.match(t)
        if m:
            out.append({"topic": t, "slug": row.get("slug"),
                        "date": m.group(1)})
    return sorted(out, key=lambda x: x["date"])


def strip_thai(content: str) -> str:
    """Drop the '---- === ไทย ===' tail so a wikitext re-file gets a
    fresh translation instead of a doubled section."""
    i = content.find("----")
    j = content.find(THAI_MARK)
    if j > 0:
        # cut at the '----' line preceding the Thai heading
        head = content[:j]
        k = head.rfind("----")
        return (head[:k] if k >= 0 else head).rstrip() + "\n"
    return content


def lesson_file(topic: str, content: str, level: str = "working",
                source: str = "link") -> dict:
    return api_post("/lesson", {
        "topic": topic, "level": level, "source": source,
        "content": content, "format": "wikitext", "from": "devin"})


# ------------------------------------------------------------------
# scorecard rendering
# ------------------------------------------------------------------

def load_state(path: Path) -> dict:
    if path.exists():
        try:
            return json.loads(path.read_text())
        except Exception:
            pass
    return {"calls": {}}


def render_scorecard_block(state: dict) -> str:
    """== Scorecard == + == Call detail == wikitext from state."""
    calls = state.get("calls", {})
    by_date = {}
    for key, rec in calls.items():
        d, cid = key.split("|", 1)
        by_date.setdefault(d, []).append((cid, rec))

    L = ["== Scorecard ==", "",
         "{| class=\"wikitable\" style=\"font-size:0.9em\"",
         "! outlook !! calls !! hits !! notes",
         "|-"]
    detail = ["== Call detail (auto-scored) ==", "",
              "{| class=\"wikitable\" style=\"font-size:0.8em\"",
              "! outlook !! call !! asset !! horizon !! screen !! "
              "conf !! expr !! result !! actual !! eval date", "|-"]
    any_rows = False
    for d in sorted(by_date):
        recs = sorted(by_date[d], key=lambda x: x[0])
        scored = [r for _, r in recs
                  if r.get("result") in ("hit", "miss")]
        pend = sum(1 for _, r in recs if r.get("result") == "pending")
        nodata = sum(1 for _, r in recs if r.get("result") == "no-data")
        man = sum(1 for _, r in recs if r.get("result") == "manual")
        hits = sum(1 for r in scored if r["result"] == "hit")
        notes = []
        if pend:
            notes.append(f"{pend} pending")
        if nodata:
            notes.append(f"{nodata} no-data")
        if man:
            notes.append(f"{man} manual")
        unscreened = sum(1 for _, r in recs if not r.get("licensed"))
        if unscreened:
            notes.append(f"{unscreened} regime-only")
        L.append(f"| {d} || {len(recs)} || "
                 f"{hits}/{len(scored)} || {', '.join(notes) or '—'}")
        any_rows = True
        for cid, r in recs:
            detail.append(
                f"| {d} || {cid} || {r.get('asset', '?')} || "
                f"{r.get('horizon', '?')} || {r.get('screen', '?')} || "
                f"{r.get('conf', '')} || {r.get('expr', '')} || "
                f"'''{r.get('result', '?')}''' || {r.get('actual', '')} || "
                f"{r.get('eval_date') or '—'}")
    if not any_rows:
        L.append("| — || 0 || — || no scored outlooks yet")
        detail.append("| — || — || — || — || — || — || — || — || — || —")
    L = _sep_rows(L)
    detail = _sep_rows(detail)
    L += ["|}", ""]
    detail += ["|}", ""]
    return "\n".join(L + detail)


def _sep_rows(lines):
    """Insert '|-' between data rows of a wikitable line list."""
    out, seen_head = [], False
    for ln in lines:
        if ln.startswith("! "):
            seen_head = True
            out.append(ln)
            continue
        if ln.startswith("{|"):
            out.append(ln)
            continue
        if ln.startswith("|-") or ln == "|}":
            continue
        if ln.startswith("|"):
            if seen_head:
                out.append("|-")
            seen_head = True
            out.append(ln)
        else:
            out.append(ln)
    return out


def merge_scorecard(content: str, state: dict) -> str:
    """Replace the == Scorecard == .. == Method == span with fresh
    auto tables; everything else preserved verbatim."""
    block = render_scorecard_block(state)
    i = content.find("== Scorecard ==")
    j = content.find("== Method ==")
    if i >= 0 and j > i:
        return content[:i] + block + "\n" + content[j:]
    # no sections yet — insert before Thai tail / at end
    head = strip_thai(content).rstrip()
    return head + "\n\n" + block


# ------------------------------------------------------------------
# subcommands
# ------------------------------------------------------------------

def cmd_emit(a):
    d = a.date or date.today().isoformat()
    cells = []
    elig = DATA / "signal_screen_eligible.json"
    if elig.exists():
        try:
            ej = json.loads(elig.read_text())
            for sec in ("daily", "intraday"):
                for c in (ej.get(sec) or {}).get("strong", []):
                    cells.append(
                        f"{c.get('asset')} {c.get('signal')} "
                        f"{c.get('horizon') or c.get('horizon_approx')}")
        except Exception:
            pass
    cheat = ("\nCurrently licensed directional cells (screen=cell:...):\n"
             + "\n".join(f"* {c}" for c in cells[:40])
             + "\n" if cells else
             "\n(No eligible-cell list found — run "
             "market_outlook.py refresh-eligible first. Everything below "
             "is screen=regime.)\n")
    wt = f"""{{{{DISPLAYTITLE:Market Outlook {d}}}}}

''Recorded {d} ~HH:MM ICT. Purpose: falsifiable next-session calls.
Scored automatically next morning by market_outlook.py score ->
[[Education:Market-Calls-Scorecard]]. Benchmark record, not advice.''

== Signal state (asof) ==

{{| class="wikitable" style="font-size:0.9em"
! asset !! last !! signal !! key levels !! source
|- 
| XAU/USD ||  ||  ||  || 
|- 
| USD/THB ||  ||  ||  || 
|- 
| SET ||  ||  ||  || portfolio_snapshot
|}}

== Calls ==

''Rules: horizon tag per call (1h|halfday|1d|5d sessions); directional
language ONLY for screen=cell:... survivors — everything else is
screen=regime descriptive. Every call needs one CALL| machine line in
the block below.''{cheat}
* '''<asset/call>''' ''Confidence: <low|low-med|med|high>'' — <why>
CALL|c1|asset=<ASSET>|horizon=<1d>|screen=<regime|cell:ASSET:SIGNAL:HD>|conf=<low>|expr=<band:LO-HI|lt:N|gt:N|trend:up|manual:...>|window=<human window>

== Machine-readable calls ==

<pre>
CALL|c1|asset=XAU|horizon=1d|screen=regime|conf=low|expr=band:3650-3780|window=us-session
</pre>

== Invalidation ==

* <level that breaks the read>

== Scoring ==

Auto-scored by market_outlook.py into [[Education:Market-Calls-Scorecard]]
(== Call detail ==). Pending calls mature at their horizon bar.
----
=== ไทย ===
{{{{DISPLAYTITLE:Market Outlook {d}}}}}
''(กรอกส่วนภาษาไทยหรือปล่อยให้ระบบแปลอัตโนมัติ)''
"""
    out = Path(a.out) if a.out else DATA / f"market_outlook_{d}.wikitext"
    out.write_text(wt)
    print(f"template -> {out}")
    return 0


def cmd_score(a):
    data_dir = Path(a.data)
    state_path = Path(a.state) if a.state else data_dir / "market_calls_state.json"
    state = load_state(state_path)
    calls_state = state.setdefault("calls", {})

    outlooks = lesson_list_outlooks()
    if a.date:
        outlooks = [o for o in outlooks if o["date"] == a.date]
    print(f"score: {len(outlooks)} outlook lesson(s)")

    changed = False
    for o in outlooks:
        d = date.fromisoformat(o["date"])
        try:
            les = lesson_get(o["slug"] or lesson_slug(o["topic"]))
        except Exception as e:
            print(f"  !! get {o['topic']}: {e}")
            continue
        content = les.get("content") or ""
        calls = parse_calls(content)
        if not calls:
            print(f"  {o['date']}: no CALL| lines — skipped")
            continue
        for c in calls:
            key = f"{o['date']}|{c['cid']}"
            prev = calls_state.get(key, {})
            # mature results are frozen; pending/no-data re-evaluate
            if prev.get("result") in ("hit", "miss", "manual"):
                continue
            r = eval_call(c, data_dir, d)
            rec = {**c, **r, "scored_at": datetime.now(
                timezone.utc).isoformat(timespec="seconds")}
            if prev.get("result") != r["result"] or \
               prev.get("actual") != r.get("actual"):
                changed = True
            calls_state[key] = rec
            print(f"  {o['date']} {c['cid']} {c['asset']} "
                  f"{c['horizon']} {c['expr']}: {r['result']} "
                  f"({r.get('actual', '')})")

    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps(state, indent=2, default=str))

    # render + post scorecard unless dry-run
    try:
        sc = lesson_get(lesson_slug(SCORECARD_TOPIC))
        content = sc.get("content") or ""
    except Exception as e:
        print(f"  !! scorecard get: {e}")
        return 1
    thai_tail = ""
    j = content.find(THAI_MARK)
    if j > 0:
        k = content.rfind("----", 0, j)
        thai_tail = content[k:] if k >= 0 else content[j - 1:]
    merged = merge_scorecard(content, state)
    merged = strip_thai(merged)
    if a.dry_run:
        print("--- dry-run: scorecard block ---")
        i = merged.find("== Scorecard ==")
        j = merged.find("== Method ==")
        print(merged[i:j if j > i else i + 4000])
        return 0
    res = lesson_file(SCORECARD_TOPIC, merged,
                      level=sc.get("level") or "working",
                      source="link")
    print(f"scorecard: {res.get('message')} (th={res.get('th')})")
    if not res.get("th") and thai_tail:
        # Gemini Thai failed — don't ship a Thai-less scorecard: re-file
        # verbatim with the preserved Thai tail (no_th keeps it as-is).
        print("scorecard: Thai translation failed — preserving prior "
              "Thai section verbatim")
        body = {"topic": SCORECARD_TOPIC, "level": "working",
                "source": "link",
                "content": merged.rstrip() + "\n\n" + thai_tail.strip()
                + "\n",
                "format": "wikitext", "no_th": True, "from": "devin"}
        res2 = api_post("/lesson", body, timeout=120)
        print(f"scorecard: {res2.get('message')} (preserved-Thai)")
    return 0


def cmd_refresh_eligible(a):
    data_dir = Path(a.data)
    grids = Path(a.grids) if a.grids else data_dir
    repo = Path(a.repo) if a.repo else REPO
    out_local = data_dir / "signal_screen_eligible.json"
    out_repo = repo / "docs" / "reports" / "signal-screen-eligible.json"

    def read_grid(path):
        if not path.exists():
            return []
        with open(path, newline="") as f:
            return list(csv.DictReader(f))

    def fnum(v):
        try:
            return round(float(v), 6)
        except (TypeError, ValueError):
            return None

    def cells(rows, intraday=False):
        surv, strong = [], []
        for r in rows:
            try:
                if str(r.get("survive")).lower() not in ("true", "1"):
                    continue
            except Exception:
                continue
            cell = {
                "asset": r.get("asset"),
                "signal": r.get("signal"),
                "horizon": (r.get("horizon_approx") if intraday
                            else r.get("horizon")),
                "edge_all": fnum(r.get("edge_all")),
                "hit_t_all": fnum(r.get("hit_t_all")),
                "tstat_all": fnum(r.get("tstat_all")),
                "ann_edge_pct": fnum(r.get("ann_edge_pct")),
            }
            surv.append(cell)
            try:
                t = abs(float(r.get("tstat_all") or 0))
                ann = float(r.get("ann_edge_pct") or 0)
                mat = str(r.get("material", "")).lower() in ("true", "1") \
                    if "material" in r else ann > 2.0
                bar = 5.0 if intraday else 2.0
                if t >= 2.0 and mat and ann > bar:
                    strong.append(cell)
            except (TypeError, ValueError):
                pass
        return surv, strong

    daily_rows = read_grid(grids / "signal_screen_grid.csv")
    intra_rows = read_grid(
        data_dir / "set_intraday" / "signal_screen_intraday_grid.csv")
    if not intra_rows:
        intra_rows = read_grid(grids / "signal_screen_intraday_grid.csv")

    d_surv, d_strong = cells(daily_rows)
    i_surv, i_strong = cells(intra_rows, intraday=True)
    doc = {
        "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "canon": "Education:Signal-Horizon-Screen + full-grid lessons; "
                 "regenerate via signal-screen-refresh job",
        "daily": {"grid": str(grids / "signal_screen_grid.csv"),
                  "cells": len(daily_rows), "survivors": d_surv,
                  "strong": d_strong},
        "intraday": {"grid": "data/set_intraday/"
                              "signal_screen_intraday_grid.csv",
                     "cells": len(intra_rows), "survivors": i_surv,
                     "strong": i_strong},
    }
    txt = json.dumps(doc, indent=2)
    out_local.write_text(txt + "\n")
    out_repo.parent.mkdir(parents=True, exist_ok=True)
    out_repo.write_text(txt + "\n")
    print(f"eligible: daily {len(d_surv)} surv/{len(d_strong)} strong | "
          f"intraday {len(i_surv)} surv/{len(i_strong)} strong -> "
          f"{out_repo}")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    pe = sub.add_parser("emit", help="write outlook template skeleton")
    pe.add_argument("--date", default=None)
    pe.add_argument("--out", default=None)
    pe.set_defaults(fn=cmd_emit)

    ps = sub.add_parser("score", help="score outlook calls -> scorecard")
    ps.add_argument("--data", default=str(DATA))
    ps.add_argument("--state", default=None)
    ps.add_argument("--api", default=None)
    ps.add_argument("--date", default=None)
    ps.add_argument("--dry-run", action="store_true")
    ps.set_defaults(fn=cmd_score)

    pr = sub.add_parser("refresh-eligible",
                        help="rebuild eligible-cell canon from grids")
    pr.add_argument("--data", default=str(DATA))
    pr.add_argument("--grids", default=None)
    pr.add_argument("--repo", default=None)
    pr.set_defaults(fn=cmd_refresh_eligible)

    a = ap.parse_args()
    if getattr(a, "api", None):
        global API
        API = a.api.rstrip("/")
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())

from __future__ import annotations

import sys
from pathlib import Path

_EVAL_ROOT = Path(__file__).resolve().parents[1]
if str(_EVAL_ROOT) not in sys.path:
    sys.path.insert(0, str(_EVAL_ROOT))
ROOT = _EVAL_ROOT
import json
import os
import re
import subprocess
import time
from datetime import datetime, timedelta, timezone
import urllib.parse
import urllib.request
import shadow_alerts as sa  # noqa: E402
from .text import brief_card_text
from .util import LIVE, WIKI_JOURNAL_URL


# --- market surface consolidation (card tg-market-brief-consolidation,
# parent tg-report-system-consolidation phase 3) -------------------------
#
# One ChabaGold 'market' surface carries the whole trading day as a
# thread: the 08:45 brief photo (market_chart PNG + consolidated
# caption = brief card + buy-zone screen + news digest) is the anchor;
# track-midday/close and the reconcile post as reply_parameters
# replies under it — reply-chaining works WITHOUT forum Topics, and
# once Tony enables Topics on ChabaGold market_topic_id() additionally
# routes the anchor into the literal 'market' topic. The 07:20
# set-stock-screen no longer posts standalone — its card_text is
# persisted in SCREEN_JSON and absorbed into the brief; the news
# section reads the wiki-market-news-digest leaf
# News/Desks/Markets/<day>.

MARKET_NEWS_API = os.environ.get(
    "WIKI_API_URL", "https://wiki.h3.gizmo-thailand.com/api.php")
MARKET_NEWS_LEAF = "News/Desks/Markets"
SCREEN_JSON_NAME = "set50_stock_screen.json"
SCREEN_STALE_S = 26 * 3600   # screen job runs 07:20 ICT daily
TG_CAPTION_CAP = 1000        # sendPhoto caption hard limit
MARKET_BRIEF_MAX_ACTIONABLE = 4


def screen_summary(data_dir: Path) -> dict | None:
    """Buy-zone screen snapshot absorbed from set_stock_screen's json —
    None on missing/stale/unparseable. Freshness is file mtime (the
    job runs 07:20 ICT daily; its `date` field is the last TRADING
    day, which legitimately lags over weekends)."""
    p = Path(data_dir) / SCREEN_JSON_NAME
    try:
        if time.time() - p.stat().st_mtime > SCREEN_STALE_S:
            return None
        j = json.loads(p.read_text())
    except (OSError, ValueError):
        return None
    stocks = [s for s in (j.get("stocks") or [])
              if isinstance(s, dict)]
    if not stocks:
        return None
    bz = sorted((s for s in stocks if s.get("zone") == "BUY_ZONE"),
                key=lambda s: -(s.get("mom6") or -9))
    return {"date": j.get("date"), "index": j.get("index") or {},
            "buy_zone": bz, "card_text": j.get("card_text")}


def screen_brief_line(scr: dict) -> str:
    """One-line screen digest for the consolidated caption."""
    idx = scr.get("index") or {}
    bz = scr.get("buy_zone") or []
    names = ", ".join(s["t"] for s in bz[:4])
    if len(bz) > 4:
        names += f" +{len(bz) - 4}"
    reg = ("above" if idx.get("above") else "BELOW") + " sma200"
    return (f"Screen {scr.get('date')}: {len(bz)} BUY ZONE"
            + (f" ({names})" if names else "")
            + f" · SET50 {reg}")


def _shift_day(day: str, delta: int) -> str:
    return (datetime.strptime(day, "%Y-%m-%d").date()
            + timedelta(days=delta)).isoformat()


def _news_leaf_items(day: str) -> list[dict]:
    """Parse the wiki-market-news-digest leaf News/Desks/Markets/<day>
    wikitext into [{section,title,source,link}] in page order."""
    q = urllib.parse.urlencode({
        "action": "query", "prop": "revisions",
        "titles": f"{MARKET_NEWS_LEAF}/{day}",
        "rvprop": "content", "rvslots": "main", "format": "json"})
    with urllib.request.urlopen(MARKET_NEWS_API + "?" + q,
                                timeout=20) as r:
        d = json.loads(r.read())
    pages = (d.get("query") or {}).get("pages") or {}
    page = next(iter(pages.values()), {})
    if "missing" in page:
        return []
    text = str((((page.get("revisions") or [{}])[0])
                .get("slots") or {}).get("main", {}).get("*", ""))
    items, section = [], None
    for ln in text.splitlines():
        ln = ln.strip()
        if ln.startswith("==="):
            section = ln.strip("= ").strip() or section
            continue
        m = re.match(r"^\*\s+\[([^\]]+)\](.*)$", ln)
        if not m:
            continue
        link_title, tail = m.groups()
        url, _, title = link_title.partition(" ")
        src = ""
        sm = re.search(r"—\s*([^·—]+?)\s*(?:·|$)", tail)
        if sm:
            src = sm.group(1).strip()
        items.append({"section": section or "News", "title": title,
                      "source": src, "link": url})
    return items


def news_items(day: str, limit: int = 3) -> list[dict]:
    """Top market-news items for the brief — today's digest leaf,
    falling back to the previous day (the digest runs 07:30 ICT; a
    missing/empty leaf on a holiday weekend carries Friday's). At most
    one item per section so the caption spans Gold/FX-THB/SET rather
    than three gold headlines."""
    for d in (day, _shift_day(day, -1)):
        try:
            items = _news_leaf_items(d)
        except Exception as e:  # noqa: BLE001 — news is additive
            print(f"[daily-loop] news leaf {d} fetch failed: {e}",
                  file=sys.stderr)
            items = []
        if not items:
            continue
        seen, picked = set(), []
        for it in items:
            if it["section"] in seen:
                continue
            seen.add(it["section"])
            picked.append(it)
            if len(picked) >= limit:
                break
        return picked
    return []


def _news_caption_line(items: list[dict]) -> str | None:
    if not items:
        return None
    def _t(it):
        title = it["title"]
        return title if len(title) <= 60 else title[:57].rstrip() + "…"
    return "News: " + " · ".join(
        f"{_t(it)} — {it.get('source') or it['section']}"
        for it in items)


def market_brief_text(day: str, plans: list[dict], regime: dict,
                      n_open: int, errors: list[str],
                      sector: dict | None = None,
                      screen: dict | None = None,
                      news: list | None = None,
                      card_extra: list | None = None) -> str:
    """The consolidated 08:45 message — brief card + buy-zone screen +
    news digest, trimmed to the TG photo-caption budget. News items
    drop first (3 -> 0), then actionable plans shrink; hard-truncate
    only as a last resort. card_extra lines (e.g. panic-dip queue)
    sit ahead of the news line in the caption budget."""
    scr_line = screen_brief_line(screen) if screen else None
    news = news or []
    txt = ""
    for n_news in range(min(len(news), 3), -1, -1):
        for n_act in (MARKET_BRIEF_MAX_ACTIONABLE, 3, 2):
            extra = [x for x in (scr_line, *(card_extra or []),
                                 _news_caption_line(news[:n_news]))
                     if x]
            txt = brief_card_text(day, plans, regime, n_open, errors,
                                  sector=sector, extra_lines=extra,
                                  max_actionable=n_act)
            if len(txt) <= TG_CAPTION_CAP:
                return txt
    return txt[:TG_CAPTION_CAP - 1].rstrip() + "…"


def _market_chart_png(data_dir: Path, day: str) -> str | None:
    """Render market_chart.py (NW/XAU-THB/SET50 sparklines + zone bar)
    via SYSTEM python3 — the lab .venv has no matplotlib (the
    portfolio_digest precedent: system python carries it). Returns the
    PNG path, or None on any failure — the text card always delivers."""
    try:
        out = Path(data_dir) / f"market_chart-{day}.png"
        r = subprocess.run(
            ["python3", str(LIVE / "market_chart.py"),
             "--data", str(data_dir), "--out", str(out)],
            capture_output=True, text=True, timeout=120)
        if r.returncode != 0 or not out.exists():
            print(f"[daily-loop] market chart failed: "
                  f"{(r.stderr or r.stdout or '')[-300:]}",
                  file=sys.stderr)
            return None
        return str(out)
    except Exception as e:  # noqa: BLE001
        print(f"[daily-loop] market chart failed: {e}", file=sys.stderr)
        return None


def _trendlines_photo(regime: dict, data_dir: Path, day: str,
                      state_dir: Path) -> str | None:
    """Render the T1b trendline status card (docs/kb/tg-card-catalog.md)
    to PNG via scripts/ops/tg_card_render.py — returns the PNG path for
    publish meta tg_photo_path, or None on any failure (image cards are
    additive; the text card always delivers)."""
    try:
        sig = regime.get("donchian_index") or {}
        if not any(isinstance(s, dict) and s.get("state") in ("flat", "long")
                   for s in sig.values()):
            return None
        repo = ROOT.parent.parent
        sys.path.insert(0, str(repo / "scripts" / "ops"))
        import tg_card_render as tcr  # noqa: PLC0415
        closes_by_leg = {}
        for leg, csv_name in sa.DONCHIAN_INDEX_CSV.items():
            try:
                df = sa.te.load_index(Path(data_dir), csv_name)
                closes_by_leg[leg] = [
                    float(x) for x in df["close"].astype(float).tail(30)]
            except Exception:
                continue
        variables = tcr.trendlines_vars(
            sig, closes_by_leg=closes_by_leg, day=day,
            journal_url=WIKI_JOURNAL_URL)
        out_dir = Path(state_dir).parent / "tg-cards"
        out_dir.mkdir(parents=True, exist_ok=True)
        png = tcr.render_card(
            "trendlines", variables, fmt="portrait",
            out=out_dir / f"trendlines-{day}.png")
        # The telegram sink + devnest relay both run on idc03 — the
        # photo_path must be readable THERE, so push the PNG over ssh
        # and hand the sink the remote path. ssh failure -> no photo
        # (text card still delivers).
        remote = f"set-eval/tg-cards/trendlines-{day}.png"
        r = subprocess.run(
            ["ssh", "-o", "ConnectTimeout=8", "-o", "BatchMode=yes",
             "idc03", f"mkdir -p set-eval/tg-cards && cat > {remote}"],
            input=Path(png).read_bytes(), capture_output=True, timeout=30)
        if r.returncode != 0:
            print(f"[daily-loop] photo push to idc03 failed: "
                  f"{r.stderr.decode()[:200]}", file=sys.stderr)
            return None
        return f"/home/tony/{remote}"
    except Exception as e:  # noqa: BLE001
        print(f"[daily-loop] trendlines photo failed: {e}",
              file=sys.stderr)
        return None

"""Panic-dip shadow tracker surface for the daily brief (OPS-3993).

Reads ~/set-eval/panic-dip-shadow/{status.json,signals.jsonl} written by
~/.local/share/chaba-ops/panic-dip-shadow.py (panic-dip-shadow.timer,
daily 18:30). A signal detected on day D's close has entry_date = next
trading day, so at the D+1 08:45 brief the rows with entry_date == day
are exactly today's actionable queue (buy-at-open candidates, 5d hold).
Those rows are unresolved by construction, so no return is shown — only
sym/tier/signal_date.

Missing/corrupt files degrade to None — the brief never breaks on the
shadow's absence. Staleness is surfaced, not hidden: a dead TR sync shows
up as status.stale / old asof.
"""
import json
from pathlib import Path

SHADOW_DIR = Path.home() / "set-eval" / "panic-dip-shadow"

_CARD_MAX_ENTRIES = 5


def panic_dip_status(day: str) -> dict | None:
    """Status + today's queued entries. None when the tracker has never
    written status.json."""
    try:
        st = json.loads((SHADOW_DIR / "status.json").read_text())
    except Exception:
        return None
    out = {
        "asof": st.get("asof"),
        "stale": bool(st.get("stale")),
        "open_positions": int(st.get("open_positions") or 0),
        "p8": st.get("p8") or {},
        "total_signals": int(st.get("total_signals") or 0),
        "resolved": int(st.get("resolved") or 0),
        "entries_today": [],
    }
    sig = SHADOW_DIR / "signals.jsonl"
    try:
        rows = []
        for line in sig.read_text().splitlines():
            try:
                r = json.loads(line)
            except Exception:
                continue
            if r.get("entry_date") == day \
                    and r.get("status", "open") == "open":
                rows.append(r)
    except Exception:
        rows = []
    rows.sort(key=lambda r: (r.get("tier") != "p8", r.get("sym") or ""))
    out["n_entries_today"] = len(rows)
    out["entries_today"] = [
        {"sym": r.get("sym"), "tier": r.get("tier"),
         "signal_date": r.get("signal_date")}
        for r in rows[:_CARD_MAX_ENTRIES]]
    return out


def panic_dip_card_line(pd: dict | None) -> str | None:
    """One TG-card line, or None when there is nothing worth a line
    (quiet tape, fresh data)."""
    if not pd:
        return None
    if pd.get("stale"):
        return f"⚠ panic-dip shadow STALE (asof {pd.get('asof')})"
    n = pd.get("n_entries_today") or 0
    op = pd.get("open_positions") or 0
    if n or op:
        bits = []
        if n:
            syms = ", ".join(e["sym"] for e in pd["entries_today"])
            more = f" +{n - len(pd['entries_today'])}" \
                if n > len(pd["entries_today"]) else ""
            bits.append(f"{n} open-entry candidates: {syms}{more}")
        if op:
            bits.append(f"{op} open")
        return "🩸 panic-dip: " + " | ".join(bits)
    return None


def panic_dip_block(pd: dict | None) -> str | None:
    """Long-form audit block for body_full (wiki journal)."""
    if not pd:
        return None
    p8 = pd.get("p8") or {}
    lines = [
        f"Panic-dip shadow (OPS-3993) — asof {pd.get('asof')}"
        + (" STALE" if pd.get("stale") else "")
        + f" | signals {pd.get('total_signals')}/{pd.get('resolved')} resolved"
        + f" | open {pd.get('open_positions')}",
        f"  p8 tier: n={p8.get('n', 0)} mean {p8.get('mean_bp', 0):+.0f}bp "
        f"med {p8.get('med_bp', 0):+.0f}bp pos {p8.get('pos', 0):.0%}",
    ]
    if pd.get("n_entries_today"):
        lines.append("  Today's open-entry queue (buy next open, 5d hold):")
        for e in pd["entries_today"]:
            lines.append(f"    {e['sym']} ({e['tier']}, sig {e['signal_date']})")
    return "\n".join(lines)

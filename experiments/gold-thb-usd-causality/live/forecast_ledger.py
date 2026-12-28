#!/usr/bin/env python3
"""Forecast-vs-reality ledger writer — OPS-2434 / market-theory-reality-ledger.

Append-only prediction + resolution store for the gold lab. Predictions
are frozen at advice-generation time; an independent resolver
(forecast_resolve.py) scores them at predeclared horizons later.

Storage: JSONL audit mirror under ~/gold-eval/forecast/ is canonical for
MVP scale; an optional Postgres mirror (forecast_predictions /
forecast_resolutions in the chaba DB via `docker exec
chaba-postgres-16 psql`, same pattern as load_bars.py) is attempted
best-effort and never blocks a write. Set FORECAST_PG=0 to disable.

Env:
  FORECAST_LEDGER_DIR  override ledger dir (default ~/gold-eval/forecast)
  FORECAST_PG=0        disable the Postgres mirror
  GOLD_DATA_DIR        lab data dir (default ../data relative to repo
                       checkout — used by forecast_resolve.py)
"""
import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAB = HERE.parent
LEDGER_DIR = Path(os.environ.get(
    "FORECAST_LEDGER_DIR", Path.home() / "gold-eval" / "forecast"))
PREDICTIONS = LEDGER_DIR / "predictions.jsonl"
RESOLUTIONS = LEDGER_DIR / "resolutions.jsonl"
SEEN = LEDGER_DIR / "seen.json"
THEORIES_JSON = LAB / "theories.json"

ICT = timezone(timedelta(hours=7))
UTC = timezone.utc

HORIZONS = {
    "12h": timedelta(hours=12),
    "1d": timedelta(days=1),
    "3d": timedelta(days=3),
    "5d": timedelta(days=5),
    "10d": timedelta(days=10),
    "21d": timedelta(days=21),
    "63d": timedelta(days=63),
}

# forecast.action -> direction sign used by the resolver. HOLD/flat
# actions are real decisions: they are scored on opportunity cost, not
# on a directional hit.
DIRECTION_OF = {
    "ACCUMULATE": "up", "BUY": "up", "buy": "up",
    "GOLD-DIPBUY": "up",   # OPS-3330 conditioned dip-buy (gold_dip_signal)
    "DISTRIBUTE": "down", "SELL": "down", "SELL_GOLD": "down",
    "sell": "down",
    "HOLD": "flat", "CONVERT": "flat", "CONVERT->FLAT": "flat",
    "FLAT": "flat",
}

DEFAULT_COST = {"roundtrip_pct": 0.0012, "source": "ylg-measured-spread"}
DEFAULT_HORIZONS = ["12h", "1d", "3d", "5d"]

_theories_cache = None


def _load_theories():
    """theories.json -> {theory_id: meta}. Stdlib JSON keeps registry
    loading dependency-free inside the slim gold venv; missing/broken
    registry degrades to {} rather than breaking producers."""
    global _theories_cache
    if _theories_cache is not None:
        return _theories_cache
    _theories_cache = {}
    try:
        doc = json.loads(THEORIES_JSON.read_text())
        for t in doc.get("theories") or []:
            if isinstance(t, dict) and t.get("theory_id"):
                _theories_cache[t["theory_id"]] = t
    except Exception:
        pass
    return _theories_cache


def theory_meta(theory_id):
    return _load_theories().get(theory_id) or {}


def _now():
    return datetime.now(UTC)


def _canon(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      default=str)


def prediction_id_for(created_ts, theory_id, variant_id, producer,
                      asset, forecast):
    """Deterministic id: identical re-emitted calls at the same instant
    dedupe to the same row."""
    h = hashlib.sha256(_canon({
        "created_ts": created_ts, "theory_id": theory_id,
        "variant_id": variant_id, "producer": producer,
        "asset": asset, "forecast": forecast}).encode())
    return h.hexdigest()[:24]


def _git_rev():
    try:
        return subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], cwd=LAB,
            capture_output=True, text=True, timeout=10).stdout.strip()
    except Exception:
        return None


def _seen_load():
    try:
        return json.loads(SEEN.read_text())
    except Exception:
        return {}


def _seen_save(seen):
    try:
        LEDGER_DIR.mkdir(parents=True, exist_ok=True)
        SEEN.write_text(json.dumps(seen))
    except Exception:
        pass


def record_prediction(*, theory_id, variant_id, producer, asset,
                      action, input_snapshot, direction=None,
                      confidence_label=None, forecast_extra=None,
                      horizons=None, spec_version=None, cost_model=None,
                      decision_timeframe=None, dedupe_key=None,
                      created_ts=None, data_revision_hash=None):
    """Append one immutable prediction event. Returns the event dict, the
    previously-recorded id when dedupe_key already seen, or None on hard
    failure (ledger writes must never break a producer)."""
    try:
        LEDGER_DIR.mkdir(parents=True, exist_ok=True)
        created = created_ts or _now()
        if isinstance(created, str):
            created = datetime.fromisoformat(created)
        if created.tzinfo is None:
            created = created.replace(tzinfo=UTC)
        created = created.astimezone(UTC)
        direction = direction or DIRECTION_OF.get(str(action), "flat")
        meta = theory_meta(theory_id)
        spec_version = spec_version or meta.get("spec_version")
        horizons = horizons or meta.get("horizons") or DEFAULT_HORIZONS
        cost_model = cost_model or meta.get("cost_model") or DEFAULT_COST
        forecast = {"action": action, "direction": direction,
                    "confidence_label": confidence_label}
        if forecast_extra:
            forecast.update(forecast_extra)
        pid = prediction_id_for(
            created.isoformat(), theory_id, variant_id, producer,
            asset, forecast)

        seen = _seen_load()
        if dedupe_key and dedupe_key in seen:
            return {"prediction_id": seen[dedupe_key], "deduped": True}

        resolve_at = {h: (created + HORIZONS[h]).isoformat()
                      for h in horizons if h in HORIZONS}
        ev = {
            "prediction_id": pid,
            "created_ts": created.isoformat(),
            "theory_id": theory_id,
            "spec_version": spec_version,
            "variant_id": variant_id,
            "producer": producer,
            "actor": "system",
            "asset": asset,
            "decision_timeframe": decision_timeframe or "30m",
            "input_snapshot": input_snapshot,
            "forecast": forecast,
            "horizons": [h for h in horizons if h in HORIZONS],
            "resolve_at": resolve_at,
            "cost_model": cost_model,
            "input_hash": hashlib.sha256(
                _canon(input_snapshot).encode()).hexdigest()[:16],
            "code_git_rev": _git_rev(),
            "data_revision_hash": data_revision_hash,
            "status": "open",
        }
        with PREDICTIONS.open("a") as f:
            f.write(json.dumps(ev, default=str) + "\n")
        if dedupe_key:
            seen[dedupe_key] = pid
            _seen_save(seen)
        _pg_mirror("predictions", ev)
        return ev
    except Exception as e:  # ledger must never break the producer
        print(f"forecast_ledger: record_prediction failed: {e}",
              file=sys.stderr)
        return None


def record_resolution(prediction_id, horizon, *, status, outcome=None,
                      scores=None, resolved_ts=None, reason=None):
    """Append one terminal resolution record (resolved|invalid)."""
    try:
        LEDGER_DIR.mkdir(parents=True, exist_ok=True)
        rec = {
            "prediction_id": prediction_id,
            "horizon": horizon,
            "resolved_ts": (resolved_ts or _now()).isoformat(),
            "status": status,
            "reason": reason,
            "outcome": outcome,
            "scores": scores,
        }
        with RESOLUTIONS.open("a") as f:
            f.write(json.dumps(rec, default=str) + "\n")
        _pg_mirror("resolutions", rec)
        return rec
    except Exception as e:
        print(f"forecast_ledger: record_resolution failed: {e}",
              file=sys.stderr)
        return None


def load_jsonl(path):
    out = []
    try:
        with path.open() as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        out.append(json.loads(line))
                    except Exception:
                        continue
    except FileNotFoundError:
        pass
    return out


def load_predictions():
    return load_jsonl(PREDICTIONS)


def load_resolutions():
    return load_jsonl(RESOLUTIONS)


def resolved_keys():
    """{(prediction_id, horizon)} -> latest resolution record."""
    out = {}
    for r in load_resolutions():
        out[(r.get("prediction_id"), r.get("horizon"))] = r
    return out


# ── optional Postgres mirror (best-effort, never fatal) ─────────────

_PG_CONTAINER = os.environ.get("FORECAST_PG_CONTAINER",
                               "chaba-postgres-16")
_PG_USER = "chaba"
_PG_DB = "chaba"

_DDL = """
CREATE TABLE IF NOT EXISTS forecast_predictions (
  prediction_id text PRIMARY KEY,
  created_ts timestamptz NOT NULL,
  theory_id text, spec_version text, variant_id text, producer text,
  asset text, action text, direction text, confidence_label text,
  decision_timeframe text,
  horizons jsonb, resolve_at jsonb,
  input_snapshot jsonb, forecast jsonb, cost_model jsonb,
  input_hash text, code_git_rev text, data_revision_hash text,
  raw jsonb, recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS forecast_resolutions (
  prediction_id text NOT NULL,
  horizon text NOT NULL,
  resolved_ts timestamptz NOT NULL,
  status text NOT NULL,
  reason text,
  outcome jsonb, scores jsonb, raw jsonb,
  recorded_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (prediction_id, horizon)
);
"""

_PRED_HEADER = ["prediction_id", "created_ts", "theory_id",
                "spec_version", "variant_id", "producer", "asset",
                "action", "direction", "confidence_label",
                "decision_timeframe", "horizons", "resolve_at",
                "input_snapshot", "forecast", "cost_model",
                "input_hash", "code_git_rev", "data_revision_hash",
                "raw"]
_RES_HEADER = ["prediction_id", "horizon", "resolved_ts", "status",
               "reason", "outcome", "scores", "raw"]


def _pg_ok():
    return os.environ.get("FORECAST_PG", "1") != "0"


def _pg_exec(sql):
    proc = subprocess.run(
        ["docker", "exec", "-i", _PG_CONTAINER, "psql", "-U", _PG_USER,
         "-d", _PG_DB, "-v", "ON_ERROR_STOP=1", "-q"],
        input=sql, capture_output=True, text=True, timeout=60)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr[-300:])


def _stage_copy(stage, target, header, row, conflict):
    import csv
    import io
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(header)
    w.writerow(["" if v is None else str(v) for v in row])
    cols = ", ".join(header)
    script = (
        f"CREATE UNLOGGED TABLE IF NOT EXISTS {stage} "
        f"(LIKE {target} INCLUDING DEFAULTS);\n"
        f"TRUNCATE {stage};\n"
        f"\\copy {stage} ({cols}) FROM STDIN WITH CSV HEADER\n"
        + buf.getvalue() +
        "\\.\n"
        f"INSERT INTO {target} ({cols}) SELECT {cols} FROM {stage} "
        f"{conflict};\n"
        f"TRUNCATE {stage};\n")
    return script


def _pg_mirror(kind, rec):
    if not _pg_ok():
        return
    try:
        _pg_exec(_DDL)
        raw = json.dumps(rec, default=str)
        if kind == "predictions":
            f = rec.get("forecast") or {}
            row = [rec["prediction_id"], rec["created_ts"],
                   rec.get("theory_id"), rec.get("spec_version"),
                   rec.get("variant_id"), rec.get("producer"),
                   rec.get("asset"), f.get("action"), f.get("direction"),
                   f.get("confidence_label"),
                   rec.get("decision_timeframe"),
                   json.dumps(rec.get("horizons")),
                   json.dumps(rec.get("resolve_at")),
                   json.dumps(rec.get("input_snapshot"), default=str),
                   json.dumps(f, default=str),
                   json.dumps(rec.get("cost_model")),
                   rec.get("input_hash"), rec.get("code_git_rev"),
                   rec.get("data_revision_hash"), raw]
            script = _stage_copy(
                "forecast_predictions_stage", "forecast_predictions",
                _PRED_HEADER, row, "ON CONFLICT (prediction_id) DO NOTHING")
        else:
            row = [rec["prediction_id"], rec["horizon"],
                   rec["resolved_ts"], rec["status"], rec.get("reason"),
                   json.dumps(rec.get("outcome"), default=str),
                   json.dumps(rec.get("scores"), default=str), raw]
            script = _stage_copy(
                "forecast_resolutions_stage", "forecast_resolutions",
                _RES_HEADER, row,
                "ON CONFLICT (prediction_id, horizon) DO NOTHING")
        _pg_exec(script)
    except Exception as e:
        print(f"forecast_ledger: pg mirror {kind} failed: {e}",
              file=sys.stderr)


if __name__ == "__main__":
    # smoke: python3 live/forecast_ledger.py  -> registry summary
    th = _load_theories()
    print(f"theories: {len(th)} "
          f"({', '.join(sorted(th)) or 'none'})")
    print(f"predictions: {PREDICTIONS} "
          f"({PREDICTIONS.stat().st_size if PREDICTIONS.exists() else 0}B)")

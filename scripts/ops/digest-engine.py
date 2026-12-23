#!/usr/bin/env python3
"""digest-engine — one digest engine, N sources.

Card digest-engine-multi-source (ref OPS-2746). Generalizes the
mail-digest pattern proven by OPS-1733 (netdata lane) and OPS-2680
(tier-C triage) into a source-agnostic envelope: any noisy stream ->
per-source cadences -> deterministic template -> email + Telegram.

Source = a module in scripts/ops/digest_sources/<name>.py exposing:

    NAME: str                    # source id (state dir, off switch, lock)
    TITLE: str                   # human title for subjects/logs
    CADENCES: tuple              # subset of day/week/month/year
    CHANNELS: tuple              # subset of ("email", "tg") — default both
    OFF_FILES: list[Path]        # optional extra off-switch paths honored
    LEGACY_STATE: Path|None      # optional pre-engine state file — moved
                                 # into ~/.local/state/digest-engine/<name>/
                                 # on first run (single source of truth)

    prepare(now, state, dry_run)                      # optional, once/run
    due(cadence, now, state) -> bool                  # optional
    collect(cadence, now, state, dry_run) -> dict|None
        {"subject","body","count","send_empty","note"?}  -> digest to send
        {"empty": True, "note"?}                      -> window processed,
                                                        nothing sent
        None                                          -> skip cadence
    after_run(now, state, completed, dry_run)         # optional
        completed = {cadence: set(channels)} for cadences whose full
        CHANNELS set was delivered this run.

Engine owns, per source:
  off switch   ~/.config/digest-engine/<name>.off  (+ OFF_FILES)
  flock        /tmp/digest-engine-<name>.lock      (non-blocking)
  state        ~/.local/state/digest-engine/<name>/state.json
  cadence gate default_due(): day always due (collect decides content),
               week Sunday or >7d catch-up, month 1st or >40d, year
               Jan 1 or >400d — measured from state["last_sent"][cad]
  delivery     per-window per-channel tracking in
               state["channels"]["<cad>|<period>"] — a failed channel
               retries next run without duplicating the landed one;
               last_sent[cad] stamps only on full delivery (or empty)
  channels     email via scripts/gmail.py mail-send (gmail.send scope,
               recipient = DIGEST_ENGINE_TO or the token profile
               address), Telegram via board_notify channel=tg
               (ada-tg-relay 127.0.0.1:8911 — loopback on idc03, so the
               ssot.jobs.yml timers live there)

CLI:
  digest-engine.py --list
  digest-engine.py [--source a[,b]] [--cadence day] [--dry-run]
"""
from __future__ import annotations

import argparse
import fcntl
import importlib.util
import json
import os
import subprocess
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve()
REPO = HERE.parents[2]
GMAIL_PY = Path(os.environ.get("GMAIL_PY", HERE.parent.parent / "gmail.py"))
SOURCES_DIR = HERE.parent / "digest_sources"
STATE_ROOT = Path(os.environ.get(
    "DIGEST_ENGINE_STATE", Path.home() / ".local/state/digest-engine"))
OFF_ROOT = Path(os.environ.get(
    "DIGEST_ENGINE_OFF", Path.home() / ".config/digest-engine"))
TO = os.environ.get("DIGEST_ENGINE_TO", "")
SUBPROCESS_TIMEOUT = 120
MAX_CHANNEL_KEYS = 200
TG_BODY_CAP = 3400          # relay truncates at 3500 — splice head+tail
TG_HEAD = 2000
TG_TAIL = 1300

sys.path.insert(0, str(HERE.parent.parent / "board"))
import board_notify  # noqa: E402

CADENCES = ("day", "week", "month", "year")
CHANNELS_ALL = ("email", "tg")
# catch-up fuses: a missed calendar slot still fires after this many days
CATCHUP_DAYS = {"week": 7, "month": 40, "year": 400}
WINDOW_DAYS = {"week": 7, "month": 30, "year": 365}


# ---------------------------------------------------------------- sources

def list_sources() -> list[str]:
    if not SOURCES_DIR.is_dir():
        return []
    return sorted(p.stem for p in SOURCES_DIR.glob("*.py")
                  if not p.stem.startswith("_"))


def _load_module(path: Path):
    spec = importlib.util.spec_from_file_location(
        f"digest_source_{path.stem.replace('-', '_')}", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    for attr in ("NAME", "TITLE"):
        if not getattr(mod, attr, None):
            raise ValueError(f"digest source {path.stem}: missing {attr}")
    mod.CADENCES = tuple(getattr(mod, "CADENCES", CADENCES))
    bad_cad = set(mod.CADENCES) - set(CADENCES)
    if bad_cad:
        raise ValueError(f"digest source {path.stem}: bad cadences "
                         f"{sorted(bad_cad)}")
    mod.CHANNELS = tuple(getattr(mod, "CHANNELS", CHANNELS_ALL))
    bad_ch = set(mod.CHANNELS) - set(CHANNELS_ALL)
    if bad_ch:
        raise ValueError(f"digest source {path.stem}: bad channels "
                         f"{sorted(bad_ch)}")
    mod.OFF_FILES = list(getattr(mod, "OFF_FILES", []) or [])
    return mod


def load_source(name: str):
    """Resolve --source by filename stem OR the module's NAME attr
    (state dir / off-switch / lock all key on NAME)."""
    direct = SOURCES_DIR / f"{name}.py"
    if direct.is_file():
        return _load_module(direct)
    for stem in list_sources():
        mod = _load_module(SOURCES_DIR / f"{stem}.py")
        if mod.NAME == name:
            return mod
    raise FileNotFoundError(f"no digest source {name!r}")


# ---------------------------------------------------------------- state/io

def state_path(name: str) -> Path:
    return STATE_ROOT / name / "state.json"


def load_state(name: str, mod) -> dict:
    sp = state_path(name)
    legacy = getattr(mod, "LEGACY_STATE", None)
    if legacy and not sp.exists() and Path(legacy).exists():
        # one-time move of the pre-engine state file — pending items,
        # daily buckets and last_sent carry over untouched.
        sp.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.replace(legacy, sp)
            print(f"digest-engine: migrated legacy state "
                  f"{legacy} -> {sp}")
        except OSError as e:
            print(f"digest-engine: legacy state migrate failed: {e}",
                  file=sys.stderr)
    try:
        st = json.loads(sp.read_text())
        if isinstance(st, dict):
            return st
    except Exception:
        pass
    return {}


def save_state(name: str, state: dict) -> None:
    sp = state_path(name)
    sp.parent.mkdir(parents=True, exist_ok=True)
    errs = state.get("errors")
    if isinstance(errs, list) and len(errs) > 50:
        state["errors"] = errs[-50:]
    ch = state.get("channels") or {}
    if len(ch) > MAX_CHANNEL_KEYS:
        for k in sorted(ch)[:-MAX_CHANNEL_KEYS]:
            ch.pop(k, None)
    tmp = sp.with_suffix(".tmp")
    tmp.write_text(json.dumps(state))
    os.chmod(tmp, 0o600)
    tmp.replace(sp)


# ---------------------------------------------------------------- cadence

def period_key(cad: str, now: datetime) -> str:
    if cad == "day":
        return now.date().isoformat()
    if cad == "week":
        iso = now.isocalendar()
        return f"{iso.year}-W{iso.week:02d}"
    if cad == "month":
        return now.strftime("%Y-%m")
    return str(now.year)


def default_due(cad: str, now: datetime, state: dict) -> bool:
    """Calendar gate + catch-up fuse. day is always due — collect()
    decides whether there is anything to say."""
    if cad == "day":
        return True
    last = (state.get("last_sent") or {}).get(cad)
    today = now.date()
    if cad == "week":
        if now.weekday() == 6:
            return True
        return last is None or (today - date.fromisoformat(last)).days \
            >= CATCHUP_DAYS["week"]
    if cad == "month":
        if now.day == 1:
            return True
        return last is None or (today - date.fromisoformat(last)).days \
            >= CATCHUP_DAYS["month"]
    if cad == "year":
        if now.month == 1 and now.day == 1:
            return True
        return last is None or (today - date.fromisoformat(last)).days \
            >= CATCHUP_DAYS["year"]
    return False


# ---------------------------------------------------------------- delivery

def _gmail_module():
    import importlib.util
    spec = importlib.util.spec_from_file_location("gmail_client", GMAIL_PY)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _gmail_recipient(state: dict):
    if TO:
        return TO
    cached = state.get("_email_to")
    if cached:
        return cached
    try:
        addr = (_gmail_module().api("GET", "profile")
                .get("emailAddress", ""))
        if not addr:
            raise RuntimeError("profile has no emailAddress")
        state["_email_to"] = addr
        return addr
    except Exception as e:
        print(f"digest-engine: recipient resolve failed: {e}",
              file=sys.stderr)
        return ""


def send_email(subject: str, body: str, state: dict,
               workdir: Path) -> bool:
    to = _gmail_recipient(state)
    if not to:
        print("digest-engine: no email recipient", file=sys.stderr)
        return False
    bf = workdir / "digest-body.txt"
    bf.write_text(body)
    try:
        subprocess.run(
            [sys.executable, str(GMAIL_PY), "mail-send",
             "--to", to, "--subject", subject, "--body-file", str(bf)],
            check=True, capture_output=True, text=True,
            timeout=SUBPROCESS_TIMEOUT)
        return True
    except Exception as e:
        print(f"digest-engine: mail-send failed: {e}", file=sys.stderr)
        return False


def send_tg(subject: str, body: str) -> bool:
    if len(body) > TG_BODY_CAP:
        body = body[:TG_HEAD] + "\n…\n" + body[-TG_TAIL:]
    return board_notify.send(subject, body, channel="tg")


DELIVER = {"email": send_email, "tg": send_tg}


# ---------------------------------------------------------------- runner

def run_source(name: str, args, now: datetime) -> int:
    mod = load_source(name)
    name = mod.NAME

    off = OFF_ROOT / f"{name}.off"
    if off.exists() or any(Path(p).exists() for p in mod.OFF_FILES):
        print(f"digest-engine[{name}]: off switch present — skipping")
        return 0
    if not GMAIL_PY.is_file() and "email" in mod.CHANNELS:
        print(f"digest-engine[{name}]: gmail.py missing at {GMAIL_PY}",
              file=sys.stderr)
        return 1

    lock_path = f"/tmp/digest-engine-{name}.lock"
    lock = open(lock_path, "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print(f"digest-engine[{name}]: another run holds the lock — "
              "skipping")
        return 0

    state = load_state(name, mod)
    channels_state = state.setdefault("channels", {})
    last_sent = state.setdefault("last_sent", {})

    prep = getattr(mod, "prepare", None)
    if prep:
        try:
            prep(now, state, args.dry_run)
        except (Exception, SystemExit) as e:
            # SystemExit: gmail.py api() raises it for HTTP/transport
            # errors — a source fetch failure must degrade to the
            # source's error digest, not kill the engine run.
            print(f"digest-engine[{name}]: prepare failed: {e}",
                  file=sys.stderr)
            state["last_error"] = f"{now.isoformat()} prepare: {e}"

    due_fn = getattr(mod, "due", None) or default_due
    # --cadence forces that cadence due (bypasses the gate) like the
    # legacy scripts' --cadence flag.
    if args.cadence:
        due_fn = lambda cad, n, st: cad == args.cadence  # noqa: E731

    completed: dict[str, set] = {}
    failed = []
    workdir = state_path(name).parent / "work"
    workdir.mkdir(parents=True, exist_ok=True)
    for cad in mod.CADENCES:
        if args.cadence and cad != args.cadence:
            continue
        try:
            due = due_fn(cad, now, state)
        except Exception as e:
            print(f"digest-engine[{name}]: due({cad}) failed: {e}",
                  file=sys.stderr)
            due = False
        if not due:
            continue
        collect = getattr(mod, "collect", None)
        if collect is None:
            print(f"digest-engine[{name}]: no collect() — skipping",
                  file=sys.stderr)
            break
        try:
            digest = collect(cad, now, state, args.dry_run)
        except (Exception, SystemExit) as e:
            print(f"digest-engine[{name}]: collect({cad}) failed: {e}",
                  file=sys.stderr)
            state.setdefault("errors", []).append(
                f"{now.isoformat()} collect {cad}: {e}")
            failed.append(f"{cad}/collect")
            continue
        if digest is None:
            continue
        if digest.get("empty") or (
                not digest.get("send_empty")
                and not digest.get("count")):
            last_sent[cad] = now.date().isoformat()
            print(f"digest-engine[{name}]: {cad} — empty window, "
                  "marked processed (no send)")
            continue

        subject = digest["subject"]
        body = digest.get("body", "")
        key = f"{cad}|{period_key(cad, now)}"
        done = set(channels_state.get(key) or [])
        want = [c for c in mod.CHANNELS
                if c in DELIVER and c not in done]
        if args.dry_run:
            print(f"--- {name}/{cad} ({key}) would send via "
                  f"{want or 'none (already delivered)'}\n{subject}\n"
                  f"{body[:800]}" + ("…" if len(body) > 800 else ""))
            continue
        cad_done = set(done)
        for chan in want:
            fn = DELIVER[chan]
            ok = (fn(subject, body, state, workdir)
                  if chan == "email" else fn(subject, body))
            if ok:
                cad_done.add(chan)
                channels_state[key] = sorted(cad_done)
                print(f"digest-engine[{name}]: {cad}/{chan} sent")
            else:
                failed.append(f"{cad}/{chan}")
                print(f"digest-engine[{name}]: {cad}/{chan} FAILED",
                      file=sys.stderr)
        if cad_done >= set(mod.CHANNELS):
            completed[cad] = cad_done
            last_sent[cad] = now.date().isoformat()
            print(f"digest-engine[{name}]: {cad} fully delivered "
                  f"({sorted(cad_done)})")

    after = getattr(mod, "after_run", None)
    if after:
        try:
            after(now, state, completed, args.dry_run)
        except (Exception, SystemExit) as e:
            print(f"digest-engine[{name}]: after_run failed: {e}",
                  file=sys.stderr)
            state.setdefault("errors", []).append(
                f"{now.isoformat()} after_run: {e}")
            failed.append("after_run")

    state["last_run"] = now.isoformat()
    if not args.dry_run:
        save_state(name, state)
    else:
        print("DRY-RUN — no sends, no state save.")
    if failed:
        print(f"digest-engine[{name}]: FAILED: {failed} — retry next "
              "run", file=sys.stderr)
        return 1
    print(f"digest-engine[{name}]: done (completed "
          f"{sorted(completed) or 'none'})")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--source", default="",
                    help="comma-separated source names (default: all)")
    ap.add_argument("--cadence", choices=CADENCES, default=None,
                    help="restrict to one cadence (forces it due)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args()

    if args.list:
        for n in list_sources():
            try:
                m = load_source(n)
                print(f"{n:20s} {m.TITLE}  cadences={m.CADENCES} "
                      f"channels={m.CHANNELS}")
            except Exception as e:
                print(f"{n:20s} <load failed: {e}>")
        return 0

    if args.source:
        names = [s.strip() for s in args.source.split(",") if s.strip()]
    else:
        names = list_sources()
    if not names:
        print("digest-engine: no sources", file=sys.stderr)
        return 2

    now = datetime.now().astimezone()
    rc = 0
    for n in names:
        try:
            rc = max(rc, run_source(n, args, now))
        except FileNotFoundError as e:
            print(f"digest-engine: {e}", file=sys.stderr)
            rc = 1
        except Exception as e:
            print(f"digest-engine[{n}]: crashed: {e}", file=sys.stderr)
            rc = 1
    return rc


if __name__ == "__main__":
    sys.exit(main())

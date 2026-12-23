#!/usr/bin/env python3
"""trl_stage.py — TRL stage-artifact tool (card trl-schema-and-registry,
OPS-2598; spec docs/ssot/trading-lifecycle.yml).

Subcommands:

  stages                      dump the stage/gate table from the SSOT
  validate <artifact.json>    schema-check one stage artifact
  gate <artifact.json>        evaluate the artifact's stage exit gate
                              (exit 0 = may advance, 1 = blocked,
                              2 = invalid artifact)
  next <artifact.json>        emit the next-stage board-api /card payload
                              as JSON (POST to /card on idc03)
  registry-apply <artifact>   consume a stage-6 VERDICT artifact into
                              strategy-registry.json. Dry-run by default;
                              --write mutates. See registry_writeback in
                              docs/ssot/trading-lifecycle.yml.

Artifact contract: docs/reports/trading-lifecycle/<card-id>/stage-<n>.json
(schema_version trl-stage-artifact/v1, see schemas/trading-stage-
artifact.schema.json). Stage numbering is 0-indexed: VERDICT = stage 6.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import date
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover - yaml is a repo-standard dep
    yaml = None

ROOT = Path(__file__).resolve().parents[2]
SSOT_PATH = ROOT / "docs" / "ssot" / "trading-lifecycle.yml"
REGISTRY_PATH = (ROOT / "experiments" / "trading-strategy-eval"
                 / "strategy-registry.json")
ARTIFACT_DIR = ROOT / "docs" / "reports" / "trading-lifecycle"
SCHEMA_VERSION = "trl-stage-artifact/v1"
VERDICTS = ("pass", "marginal", "fail", "dead")
STAGE_N_MAX = 8
TERMINAL_REGISTRY_STATUSES = {"dead", "retire", "reject"}
LIVE_STATUSES = {"live", "pilot", "adopt"}


# ---------------------------------------------------------------- loading

def load_lifecycle(path: Path | None = None) -> dict:
    p = Path(path) if path else SSOT_PATH
    if yaml is None:
        raise RuntimeError("PyYAML required to read trading-lifecycle.yml")
    with open(p, encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_json(path: Path) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_artifact(path: Path) -> dict:
    art = load_json(path)
    if not isinstance(art, dict):
        raise ValueError(f"{path}: artifact is not a JSON object")
    return art


# ------------------------------------------------------- artifact schema
# Hand-rolled equivalent of schemas/trading-stage-artifact.schema.json so
# the tool stays stdlib+PyYAML only (no jsonschema dep on job hosts).

_REQUIRED = [
    "schema_version", "card", "strategy", "stage", "verdict", "metrics",
    "reproduce_cmd", "data_snapshot", "cost_model_version", "created",
]
_STRING_FIELDS = ["schema_version", "card", "strategy", "reproduce_cmd",
                  "cost_model_version", "created"]


def validate_artifact(art: dict, lifecycle: dict | None = None,
                      artifact_path: Path | None = None) -> list[str]:
    """Return a list of schema violations; empty means valid."""
    errs: list[str] = []
    if not isinstance(art, dict):
        return ["artifact is not a JSON object"]
    for k in _REQUIRED:
        if k not in art:
            errs.append(f"missing required field: {k}")
    if errs:
        return errs
    if art["schema_version"] != SCHEMA_VERSION:
        errs.append(f"schema_version must be {SCHEMA_VERSION!r} "
                    f"(got {art['schema_version']!r})")
    for k in _STRING_FIELDS:
        if not isinstance(art.get(k), str) or not art[k].strip():
            errs.append(f"{k} must be a non-empty string")
    st = art.get("stage")
    if not isinstance(st, int) or isinstance(st, bool) \
            or not (0 <= st <= STAGE_N_MAX):
        errs.append(f"stage must be an integer 0..{STAGE_N_MAX}")
    if art.get("verdict") not in VERDICTS:
        errs.append(f"verdict must be one of {list(VERDICTS)}")
    if not isinstance(art.get("metrics"), dict):
        errs.append("metrics must be an object")
    ds = art.get("data_snapshot")
    if isinstance(ds, str):
        if not ds.strip():
            errs.append("data_snapshot string must be non-empty")
    elif isinstance(ds, dict):
        w = ds.get("window")
        if (not isinstance(w, list) or len(w) != 2
                or not all(isinstance(x, str) for x in w)):
            errs.append("data_snapshot.window must be [start, end] strings")
    else:
        errs.append("data_snapshot must be a string or object")
    if lifecycle is not None:
        known = {str(v.get("id")) for v in lifecycle.get("cost_model_versions", [])}
        cmv = art.get("cost_model_version")
        if known and isinstance(cmv, str) and cmv not in known:
            errs.append(f"cost_model_version {cmv!r} not in "
                        f"cost_model_versions {sorted(known)}")
    if artifact_path is not None:
        m = re.search(r"stage-(\d+)\.json$", artifact_path.name)
        if m and isinstance(st, int) and int(m.group(1)) != st:
            errs.append(f"filename says stage-{m.group(1)} but artifact "
                        f"stage={st}")
    return errs


# ------------------------------------------------------------------ gates

def _stage_def(lifecycle: dict, n: int) -> dict | None:
    for s in lifecycle.get("stages", []):
        if s.get("n") == n:
            return s
    return None


def _metric_path(metrics: dict, dotted: str):
    """Resolve 'a.b.c' inside metrics; returns (found, value)."""
    cur = metrics
    for part in dotted.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return False, None
        cur = cur[part]
    if cur is None:
        return False, None
    return True, cur


def _check_paths(art: dict, paths, any_of=False) -> tuple[bool, list[str]]:
    """paths: list of dot-paths (or list-of-lists for any_of groups).
    Returns (ok, failures)."""
    metrics = art.get("metrics") or {}
    failures: list[str] = []
    groups = paths if any_of else [[p] for p in paths]
    for group in groups:
        group = group if isinstance(group, list) else [group]
        hits = [p for p in group if _metric_path(metrics, p)[0]]
        if hits:
            return True, []
        failures.append(" or ".join(group))
    return False, failures


def check_gate(art: dict, lifecycle: dict,
               registry: dict | None = None) -> dict:
    """Evaluate the exit gate of the artifact's own stage.

    Returns {stage, stage_id, verdict, advance, terminal, downgraded,
    effective_verdict, reasons[], checks[]}. advance=None means the gate
    is not evaluable (e.g. unknown stage).
    """
    res = {"stage": art.get("stage"), "stage_id": None, "verdict": None,
           "advance": None, "terminal": False, "downgraded": False,
           "effective_verdict": None, "reasons": [], "checks": []}
    n = art.get("stage")
    sd = _stage_def(lifecycle, n) if isinstance(n, int) else None
    if sd is None:
        res["reasons"].append(f"unknown stage {n!r} in trading-lifecycle.yml")
        return res
    res["stage_id"] = sd.get("id")
    eg = sd.get("exit_gate")
    if isinstance(eg, str):          # e.g. `exit_gate: terminal`
        eg = {"to": eg}
    eg = eg or {}
    verdict = art.get("verdict")
    res["verdict"] = verdict
    res["effective_verdict"] = verdict

    checks: list[dict] = []

    def rec(name, ok, detail=""):
        checks.append({"check": name, "ok": bool(ok), "detail": detail})
        if not ok:
            res["reasons"].append(f"{name}: {detail}" if detail
                                  else name)

    allow = set(eg.get("allow_verdicts") or VERDICTS[:2])
    terminal_v = set(eg.get("terminal_verdicts") or [])
    rec("verdict_in_allow", verdict in allow,
        f"verdict={verdict!r} not in {sorted(allow)}")
    # fail is never terminal — it means rework the named stage; dead is
    # the only evidence-terminal verdict.
    res["terminal"] = ((verdict in terminal_v and verdict != "fail")
                       or eg.get("to") == "terminal")
    if verdict == "fail":
        res["reasons"].append("fail = evidence insufficient -> rework, "
                              "not a stage verdict")

    for p in eg.get("require_metric_paths") or []:
        ok, val = _metric_path(art.get("metrics") or {}, p)
        rec(f"metric:{p}", ok, "missing or null" if not ok else "")
    for p in eg.get("require_fields") or []:
        ok = p in art and art.get(p) not in (None, "", [], {})
        rec(f"field:{p}", ok, "missing or empty" if not ok else "")
    if eg.get("any_of_metric_paths"):
        ok, missing = _check_paths(art, eg["any_of_metric_paths"], any_of=True)
        rec("any_of_metrics", ok, "none of: " + "; ".join(missing)
            if not ok else "")

    mpd = eg.get("min_paper_days")
    if mpd is not None:
        found, days = _metric_path(art.get("metrics") or {},
                                   "paper_oos_days")
        ok = (found and isinstance(days, (int, float))
              and not isinstance(days, bool) and days >= mpd)
        rec("min_paper_days", ok,
            f"paper_oos_days={days!r} < {mpd}" if not ok else "")

    # cost stage marginal_rule: flat-cost pass downgrades to marginal
    if sd.get("id") == "cost" and verdict == "pass" \
            and art.get("cost_model_version") in \
            {v.get("id") for v in lifecycle.get("cost_model_versions", [])
             if v.get("status") == "screen-only"}:
        res["downgraded"] = True
        res["effective_verdict"] = "marginal"
        res["reasons"].append(
            "pass on screen-only cost model downgraded to marginal — "
            "cost-model-v2 evidence required for pass")

    # verdict stage: registry writeback is mandatory on decision verdicts
    if sd.get("id") == "verdict" and verdict in ("pass", "marginal", "dead"):
        if registry is not None:
            sid = art.get("strategy")
            hit = any(s.get("id") == sid
                      for s in registry.get("strategies", []))
            rec("registry_membership", hit,
                "" if hit else
                f"strategy {sid!r} not in strategy-registry.json")

    # entry-side warning: does the NEXT stage have unmet entry needs we
    # can already check? (screen entry requires registry membership)
    nxt = _stage_def(lifecycle, n + 1) if isinstance(n, int) else None
    if nxt and registry is not None:
        ent = nxt.get("entry_gate") or {}
        if ent.get("registry_membership") == "required":
            sid = art.get("strategy")
            hit = any(s.get("id") == sid
                      for s in registry.get("strategies", []))
            if not hit:
                res["reasons"].append(
                    f"next stage {nxt.get('id')!r} entry requires registry "
                    f"membership — register {sid!r} before dispatch")

    res["checks"] = checks
    # advance only when the verdict allows it AND no hard check failed;
    # the cost downgrade still advances (as marginal).
    hard_fail = any(not c["ok"] for c in checks
                    if c["check"] != "verdict_in_allow")
    res["advance"] = (verdict in allow) and not hard_fail \
        and not res["terminal"]
    return res


# ------------------------------------------------------------- next card

def _slug(text: str, maxlen: int = 30) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")
    return s[:maxlen].strip("-") or "strategy"


def next_stage_payload(art: dict, lifecycle: dict,
                       gate: dict | None = None,
                       target_host: str | None = None) -> dict:
    """Build a board-api POST /card payload for the next TRL stage."""
    n = art.get("stage")
    nxt_n = n + 1 if isinstance(n, int) else None
    nxt = _stage_def(lifecycle, nxt_n) if nxt_n is not None else None
    if nxt is None:
        return {"ok": False,
                "error": f"no stage {nxt_n} defined — {n} is terminal "
                         "or unknown; no next-stage card"}
    card_id = str(art.get("card") or "unknown")
    strategy = str(art.get("strategy") or "unknown")
    stage_name = (nxt or {}).get("name") or f"stage-{nxt_n}"
    stage_id = (nxt or {}).get("id") or f"stage-{nxt_n}"
    art_rel = (f"docs/reports/trading-lifecycle/{card_id}/"
               f"stage-{nxt_n}.json")
    digest = hashlib.sha1(f"{card_id}|{strategy}|{nxt_n}".encode()
                          ).hexdigest()[:6]
    cid = f"trl-{_slug(strategy)}-s{nxt_n}-{digest}"[:60]
    spec = (
        f"TRL {stage_name} stage for strategy `{strategy}` (parent card "
        f"`{card_id}`).\n\n"
        f"Prior artifact: docs/reports/trading-lifecycle/{card_id}/"
        f"stage-{n}.json (verdict {art.get('verdict')}).\n"
        f"Stage contract: docs/ssot/trading-lifecycle.yml stage n={nxt_n} "
        f"({stage_id}).\n\n"
        f"TASKS:\n"
        f"1. Run the {stage_name} evaluation for `{strategy}` under the "
        f"stage's entry gate.\n"
        f"2. Write the stage artifact to {art_rel} conforming to "
        f"schemas/trading-stage-artifact.schema.json "
        f"(schema_version trl-stage-artifact/v1).\n"
        f"3. Validate: python3 scripts/trading/trl_stage.py validate "
        f"{art_rel} && python3 scripts/trading/trl_stage.py gate {art_rel}\n"
        f"4. Comment the verdict + key metrics on this card."
    )
    payload = {
        "id": cid,
        "title": f"TRL {stage_name}: {strategy} (from {card_id})",
        "brief": (f"Auto-filed by trl_stage.py next from {card_id} "
                  f"stage-{n} verdict={art.get('verdict')}. Stage "
                  f"{nxt_n}={stage_id}."),
        "spec": spec,
        "program": "trading-lifecycle",
        "tags": ["trading", "lifecycle", "trl"],
        "priority": "medium",
        "action": {
            "type": "dispatch",
            "repo": "chaba",
            "executor": "devin",
            "target_host": target_host or "tony-dell",
        },
        "on_exists": "queue",
        "queue": False,
        "trl": {"parent_card": card_id, "stage": nxt_n,
                "stage_id": stage_id, "from_artifact": art_rel},
    }
    if gate is not None:
        payload["trl"]["gate"] = {"advance": gate.get("advance"),
                                  "downgraded": gate.get("downgraded"),
                                  "reasons": gate.get("reasons")}
    return payload


# --------------------------------------------------------- registry apply

def _registry_index(registry: dict) -> dict:
    return {s.get("id"): s for s in registry.get("strategies", [])
            if isinstance(s, dict)}


def apply_verdict(art: dict, registry: dict, artifact_rel: str,
                  write: bool = False, allow_resurrect: bool = False
                  ) -> dict:
    """Consume a stage-6 VERDICT artifact into the registry dict.

    Returns {ok, error?, dry_run, changes[], warnings[], registry?}.
    Mutates `registry` in place only when write=True (caller dumps).
    """
    out = {"ok": False, "dry_run": not write, "changes": [],
           "warnings": [], "error": None}
    if art.get("stage") != 6:
        out["error"] = (f"registry-apply consumes stage-6 VERDICT "
                        f"artifacts only (got stage={art.get('stage')!r})")
        return out
    verdict = art.get("verdict")
    if verdict == "fail":
        out["error"] = ("verdict=fail means rework, not a registry "
                        "verdict — file a new stage artifact instead")
        return out
    if verdict not in ("pass", "marginal", "dead"):
        out["error"] = f"verdict {verdict!r} cannot write back"
        return out

    idx = _registry_index(registry)
    sid = art.get("strategy")
    entry = idx.get(sid)
    if entry is None:
        out["error"] = (f"strategy {sid!r} not in strategy-registry.json "
                        "— register it (exact_rules + edge_hypothesis) "
                        "before its first score")
        return out

    today = str(art.get("created") or date.today().isoformat())[:10]
    reg_override = art.get("registry") or {}
    evidence_links = [artifact_rel] + [
        e for e in (art.get("evidence") or []) if isinstance(e, str)]

    new_status = entry.get("status")
    outcome = None
    reason = None
    if verdict in ("pass", "marginal"):
        new_status = "incubate-paper"
        outcome = "incubate-marginal" if verdict == "marginal" else "incubate"
    else:  # dead
        new_status = str(reg_override.get("status") or "dead")
        reason = str(reg_override.get("status_reason")
                     or art.get("metrics", {}).get("registry_status_reason")
                     or "trl-verdict")
        outcome = str(reg_override.get("outcome") or "retire")

    cur_status = str(entry.get("status") or "")
    if cur_status in LIVE_STATUSES:
        out["error"] = (f"strategy {sid!r} is {cur_status} — LIVE exit "
                        "is a fresh VERDICT on the incumbent, refused "
                        "here to prevent silent demotion")
        return out
    if cur_status in TERMINAL_REGISTRY_STATUSES \
            and new_status not in TERMINAL_REGISTRY_STATUSES \
            and not allow_resurrect:
        out["error"] = (f"strategy {sid!r} is {cur_status} — refusing to "
                        "resurrect to "
                        f"{new_status} without --allow-resurrect")
        return out

    # build the decision block
    decision = {
        "date": today,
        "outcome": outcome,
        "card": art.get("card"),
        "evidence": artifact_rel,
        "trl_stage": 6,
        "verdict": verdict,
    }
    rationale = art.get("decision_rationale") \
        or (art.get("metrics") or {}).get("decision_rationale")
    if rationale:
        decision["note"] = str(rationale)[:600]

    changes: list[str] = []

    def set_field(key, new_val, label=None):
        old = entry.get(key)
        if old != new_val:
            changes.append(f"{sid}.{key}: {old!r} -> {new_val!r}")
            if write:
                entry[key] = new_val
        return old != new_val

    set_field("status", new_status)
    if reason:
        set_field("status_reason", reason)
    # merge decision block — keep prior fields, refresh ours
    old_dec = entry.get("decision") or {}
    merged = dict(old_dec)
    merged.update(decision)
    if merged != old_dec:
        changes.append(f"{sid}.decision updated "
                       f"(outcome={outcome}, evidence={artifact_rel})")
        if write:
            entry["decision"] = merged
    # append evidence links once (idempotent)
    notes = entry.get("execution_notes")
    if not isinstance(notes, list):
        notes = []
        if write:
            entry["execution_notes"] = notes
    note_line = (f"TRL stage-6 verdict {verdict} ({today}, card "
                 f"{art.get('card')}): {artifact_rel}")
    if not any(artifact_rel in str(x) for x in notes):
        changes.append(f"{sid}.execution_notes += TRL verdict line")
        if write:
            notes.append(note_line)
    # record the artifact path under evidence too when an evidence block
    # already exists (registry entries use evidence:{report,...})
    ev = entry.get("evidence")
    if isinstance(ev, dict):
        art_key = "trl_artifact"
        if ev.get(art_key) != artifact_rel:
            changes.append(f"{sid}.evidence.{art_key} -> {artifact_rel}")
            if write:
                ev[art_key] = artifact_rel
    # bump registry updated stamp
    if write:
        registry["updated"] = today
    out.update({"ok": True, "changes": changes,
                "applied": bool(write)})
    if not changes:
        out["warnings"].append("no diff — registry already reflects "
                               "this verdict (idempotent)")
    return out


# ------------------------------------------------------------------ cli

def _print(obj) -> None:
    print(json.dumps(obj, indent=1, ensure_ascii=False))


def cmd_stages(args) -> int:
    lc = load_lifecycle(args.ssot)
    rows = []
    for s in lc.get("stages", []):
        eg = s.get("exit_gate")
        if isinstance(eg, str):
            eg = {"to": eg}
        eg = eg or {}
        rows.append({
            "n": s.get("n"), "id": s.get("id"), "name": s.get("name"),
            "to": eg.get("to", "terminal"),
            "allow": eg.get("allow_verdicts"),
            "terminal": eg.get("terminal_verdicts"),
        })
    _print({"stages": rows,
            "artifact_template":
                (lc.get("artifact") or {}).get("path_template"),
            "cost_models": [v.get("id") for v in
                            lc.get("cost_model_versions", [])]})
    return 0


def cmd_validate(args) -> int:
    p = Path(args.artifact)
    try:
        art = load_artifact(p)
    except Exception as e:
        print(f"INVALID: {e}", file=sys.stderr)
        return 2
    lc = load_lifecycle(args.ssot)
    errs = validate_artifact(art, lifecycle=lc, artifact_path=p)
    if errs:
        for e in errs:
            print(f"INVALID: {e}", file=sys.stderr)
        return 2
    print(f"OK: {p} (card={art['card']} strategy={art['strategy']} "
          f"stage={art['stage']} verdict={art['verdict']})")
    return 0


def cmd_gate(args) -> int:
    p = Path(args.artifact)
    try:
        art = load_artifact(p)
    except Exception as e:
        print(f"INVALID: {e}", file=sys.stderr)
        return 2
    lc = load_lifecycle(args.ssot)
    errs = validate_artifact(art, lifecycle=lc, artifact_path=p)
    if errs:
        for e in errs:
            print(f"INVALID: {e}", file=sys.stderr)
        return 2
    reg = None
    rp = Path(args.registry) if args.registry else REGISTRY_PATH
    if rp.exists():
        reg = load_json(rp)
    res = check_gate(art, lc, registry=reg)
    _print(res)
    if res["advance"]:
        return 0
    return 1


def cmd_next(args) -> int:
    p = Path(args.artifact)
    try:
        art = load_artifact(p)
    except Exception as e:
        print(f"INVALID: {e}", file=sys.stderr)
        return 2
    lc = load_lifecycle(args.ssot)
    errs = validate_artifact(art, lifecycle=lc, artifact_path=p)
    if errs:
        for e in errs:
            print(f"INVALID: {e}", file=sys.stderr)
        return 2
    reg = None
    rp = Path(args.registry) if args.registry else REGISTRY_PATH
    if rp.exists():
        reg = load_json(rp)
    gate = check_gate(art, lc, registry=reg)
    if not gate["advance"]:
        _print({"ok": False, "gate": gate,
                "error": "gate does not allow advance — no next-stage "
                         "card emitted"})
        return 1
    payload = next_stage_payload(art, lc, gate=gate,
                                 target_host=args.target_host)
    if payload.get("ok") is False:
        _print(payload)
        return 1
    if args.queue:
        payload["queue"] = True
    _print(payload)
    return 0


def cmd_registry_apply(args) -> int:
    p = Path(args.artifact)
    try:
        art = load_artifact(p)
    except Exception as e:
        print(f"INVALID: {e}", file=sys.stderr)
        return 2
    lc = load_lifecycle(args.ssot)
    errs = validate_artifact(art, lifecycle=lc, artifact_path=p)
    if errs:
        for e in errs:
            print(f"INVALID: {e}", file=sys.stderr)
        return 2
    rp = Path(args.registry) if args.registry else REGISTRY_PATH
    reg = load_json(rp)
    try:
        rel = str(p.resolve().relative_to(ROOT))
    except ValueError:
        rel = str(p)
    res = apply_verdict(art, reg, rel, write=args.write,
                        allow_resurrect=args.allow_resurrect)
    if res["ok"] and args.write:
        rp.write_text(json.dumps(reg, indent=1, ensure_ascii=False)
                      + "\n", encoding="utf-8")
        res["registry_written"] = str(rp)
    _print(res)
    return 0 if res["ok"] else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="TRL stage-artifact validator / gate / next-stage "
                    "card emitter / stage-6 registry writeback")
    ap.add_argument("--ssot", default=str(SSOT_PATH),
                    help="path to trading-lifecycle.yml")
    ap.add_argument("--registry", default=str(REGISTRY_PATH),
                    help="path to strategy-registry.json")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sp0 = sub.add_parser("stages", help="dump stage/gate table")
    sp0.set_defaults(func=cmd_stages)

    for name, fn, helptext in (
            ("validate", cmd_validate, "schema-check an artifact"),
            ("gate", cmd_gate, "evaluate the stage exit gate"),
            ("next", cmd_next, "emit next-stage /card payload"),
            ("registry-apply", cmd_registry_apply,
             "consume a stage-6 verdict into the registry")):
        sp = sub.add_parser(name, help=helptext)
        sp.add_argument("artifact", help="path to stage-<n>.json")
        sp.set_defaults(func=fn)
        if name == "next":
            sp.add_argument("--queue", action="store_true",
                            help="set queue:true on the emitted payload")
            sp.add_argument("--target-host", default=None,
                            help="action.target_host for the spawned card")
        if name == "registry-apply":
            sp.add_argument("--write", action="store_true",
                            help="actually mutate the registry "
                                 "(default: dry-run)")
            sp.add_argument("--allow-resurrect", action="store_true",
                            help="permit dead/retire/reject -> active "
                                 "status transitions")

    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())

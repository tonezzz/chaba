#!/usr/bin/env python3
"""card_schema — shared card-field validation against the program
registry (docs/ssot/ssot.programs.yml) and the kanban column enum
(docs/ssot/kanban/ssot.kanban.yml columns[]).

Single source for the write-door checks so board-api (/card create,
/card-set) and the merge-card-yaml git driver all warn the same way —
card card-schema-program-registry-validation (2026-12-19). The CI-side
lint lives in scripts/ssot-validate-all.mjs; keep the RULES in sync
(both read the same registry + kanban SSOT, severities differ: the door
always warns, never blocks during burn-in).

Severity ladder lives in the registry `config.lint` map — flip
program/epic/ref_unique/spec_freshness to "error" after the seed
settles (~2 weeks); `column` ships as error already.
"""
from __future__ import annotations

import re
from datetime import date, datetime
from pathlib import Path

try:
    import yaml
except Exception:  # deployed single-file contexts may lack PyYAML —
    yaml = None      # the ansible-gate path never touches it

_HERE = Path(__file__).resolve().parent
SSOT_DIR = _HERE.parents[1] / "docs" / "ssot"
REPO_ROOT = _HERE.parents[1]
HOSTS_FILE = REPO_ROOT / "ansible" / "inventory" / "hosts.yml"
REGISTRY_FILE = SSOT_DIR / "ssot.programs.yml"
KANBAN_FILE = SSOT_DIR / "kanban" / "ssot.kanban.yml"

FALLBACK_COLUMNS = {"backlog", "doing", "review", "done", "lab"}

# Live-infra identifiers that rot inside card spec/brief text — fleet
# hostnames, Tailscale names, systemd units, HA entity ids. Kept
# deliberately narrow: a spec freshness nudge, not a prose linter.
# INFRA_RE is the BASE pattern; infra_re() merges in hostnames
# declared in ansible/inventory/hosts.yml so a new host joins the
# corpus without a code edit (OPS-3150 weakpoint review).
_BASE_HOST_ALT = (
    r"tony-omen|tony-dell|tony-macbook|kk-macbook|kk-mac|"
    r"michael-ha|mn01|idc0[1-9]|con0[1-9]"
)
INFRA_RE = re.compile(
    r"(?:"
    r"\b(?:" + _BASE_HOST_ALT + r")\b"
    r"|[\w.-]+\.taila0626a\.ts\.net"
    r"|\b[a-zA-Z0-9_.-]+\.(?:service|timer|socket|path|mount)\b"
    r"|\b(?:sensor|binary_sensor|switch|light|fan|media_player|person|"
    r"script|automation|input_boolean|input_number|input_select|"
    r"input_datetime|zone|device_tracker|weather|sun)\.[a-z0-9_]+\b"
    r")"
)

_HOST_ALT_CACHE = {"mtime": -2.0, "alt": _BASE_HOST_ALT}
_RE_CACHE = {"mtime": -2.0, "pattern": INFRA_RE}
_INV_CACHE = {"mtime": -2.0, "names": frozenset()}


def _inventory_host_names() -> frozenset:
    """Hostnames declared under any `hosts:` map in
    ansible/inventory/hosts.yml — cached per file mtime. Empty when the
    inventory is unreadable (deployed single-file contexts have no repo
    layout — callers fall back to the hardcoded alternation)."""
    try:
        mtime = HOSTS_FILE.stat().st_mtime
    except OSError:
        return frozenset()
    if _INV_CACHE["mtime"] == mtime:
        return _INV_CACHE["names"]
    names = set()
    if yaml is not None:
        try:
            doc = yaml.safe_load(HOSTS_FILE.read_text()) or {}
        except Exception:
            doc = {}

        def _walk(node):
            if isinstance(node, dict):
                for k, v in node.items():
                    if k == "hosts" and isinstance(v, dict):
                        names.update(h for h in v
                                     if isinstance(h, str))
                    else:
                        _walk(v)
            elif isinstance(node, list):
                for v in node:
                    _walk(v)
        _walk(doc)
    names = {n for n in names
             if re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", n)}
    _INV_CACHE["mtime"] = mtime
    _INV_CACHE["names"] = frozenset(names)
    return _INV_CACHE["names"]


def infra_host_alt() -> str:
    """The host alternation for infra-identifier regexes: the hardcoded
    base PLUS every ansible inventory hostname (regex-escaped). Cached
    per inventory mtime — new hosts join without a code edit."""
    try:
        mtime = HOSTS_FILE.stat().st_mtime
    except OSError:
        mtime = -1.0
    if _HOST_ALT_CACHE["mtime"] != mtime:
        inv = sorted(_inventory_host_names())
        alt = _BASE_HOST_ALT
        if inv:
            alt += "|" + "|".join(re.escape(h) for h in inv)
        _HOST_ALT_CACHE["mtime"] = mtime
        _HOST_ALT_CACHE["alt"] = alt
    return _HOST_ALT_CACHE["alt"]


def infra_re() -> "re.Pattern":
    """INFRA_RE with inventory-derived hostnames merged in — the
    single pattern every consumer should use (write-door warnings,
    the OPS-3150 ansible gate, CI lint mirrors)."""
    try:
        mtime = HOSTS_FILE.stat().st_mtime
    except OSError:
        mtime = -1.0
    if _RE_CACHE["mtime"] != mtime:
        _RE_CACHE["mtime"] = mtime
        _RE_CACHE["pattern"] = re.compile(
            r"(?:"
            r"\b(?:" + infra_host_alt() + r")\b"
            r"|[\w.-]+\.taila0626a\.ts\.net"
            r"|\b[a-zA-Z0-9_.-]+\.(?:service|timer|socket|path|mount)\b"
            r"|\b(?:sensor|binary_sensor|switch|light|fan|media_player|"
            r"person|script|automation|input_boolean|input_number|"
            r"input_select|input_datetime|zone|device_tracker|weather|"
            r"sun)\.[a-z0-9_]+\b"
            r")"
        )
    return _RE_CACHE["pattern"]

_CACHE = {"mtime": 0.0, "registry": None, "columns": None}


def _load_registry() -> dict:
    try:
        mtime = REGISTRY_FILE.stat().st_mtime
    except OSError:
        mtime = 0.0
    if _CACHE["registry"] is not None and _CACHE["mtime"] == mtime:
        return _CACHE["registry"]
    doc = {}
    try:
        doc = yaml.safe_load(REGISTRY_FILE.read_text()) or {}
    except Exception:
        doc = {}
    _CACHE["mtime"] = mtime
    _CACHE["registry"] = doc
    return doc


def registry_programs() -> dict:
    """program slug -> registry entry ({} when the file is unreadable)."""
    progs = _load_registry().get("programs")
    return progs if isinstance(progs, dict) else {}


def lint_severity(rule: str) -> str:
    """'error' | 'warn' for a lint rule; default warn."""
    lint = (_load_registry().get("config") or {}).get("lint") or {}
    sev = str(lint.get(rule) or "warn").strip().lower()
    return "error" if sev == "error" else "warn"


def spec_freshness_days() -> int:
    try:
        return int((_load_registry().get("config") or {})
                   .get("spec_freshness_days") or 90)
    except (TypeError, ValueError):
        return 90


def column_enum() -> set:
    """Live column vocabulary — ssot.kanban.yml columns[].id, with a
    hardcoded fallback so the door still validates if the file is
    unreadable."""
    if _CACHE["columns"] is not None:
        return _CACHE["columns"]
    cols = set(FALLBACK_COLUMNS)
    try:
        doc = yaml.safe_load(KANBAN_FILE.read_text()) or {}
        ids = [c.get("id") for c in doc.get("columns") or []
               if isinstance(c, dict) and c.get("id")]
        if ids:
            cols = set(ids)
    except Exception:
        pass
    _CACHE["columns"] = cols
    return cols


def _parse_day(v) -> "date | None":
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    try:
        return datetime.strptime(str(v).strip()[:10], "%Y-%m-%d").date()
    except (ValueError, TypeError):
        return None


def program_warning(program: str) -> "str | None":
    """One-line warning when `program` is set but not in the registry.
    None when absent/empty/registered."""
    p = str(program or "").strip()
    if not p:
        return None
    if p in registry_programs():
        return None
    return (f"program '{p}' is not in docs/ssot/ssot.programs.yml — "
            "register it there or fix the slug (unregistered programs "
            "mint phantom sections on program-grouped surfaces)")


# `ansible:` disposition shapes (OPS-3150): an exemption prefix with a
# reason (`na: <reason>` and friends) or a path/file-ish value
# (playbook path, .yml, ansible/... ). A bare word like "yes" is NOT a
# disposition — the recorded triage is the point.
_ANSIBLE_EXEMPT_RE = re.compile(
    r"(?i)^\s*(?:n/?a|none|no|skip|manual|exempt|waived)\s*:\s*\S")
_ANSIBLE_BARE_EXEMPT_RE = re.compile(
    r"(?i)^\s*(?:n/?a|none|no|skip|manual|exempt|waived)\s*:?\s*$")
_ANSIBLE_PATH_RE = re.compile(r"\S*[/.]\S*")


def ansible_disposition_gap(card: dict) -> str:
    """OPS-3150 ansible-first gate — '' when the card carries its
    triage disposition, else the reason it doesn't.

    A spec/brief (or action.script/container command) that references
    live infra (infra_re(): fleet hostnames incl. ansible inventory,
    systemd units, HA entity ids, tailscale names) must record the
    ansible-first check outcome in a top-level `ansible:` field:
    either a playbook path (the change goes through
    scripts/ansible-run.sh / ansible/playbooks/deploy-*.yml) or
    `na: <reason>` for the exemptions the ansible-first skill triage
    defines (local/repo work, board-api surfaces, read-only
    diagnosis). A bare `na`/`none`/`yes` without the prefix+reason or
    path shape does NOT count. Done cards are exempt (history, not a
    live contract)."""
    if not isinstance(card, dict):
        return ""
    if str(card.get("column") or "") == "done":
        return ""
    v = str(card.get("ansible") or "").strip()
    if v and not _ANSIBLE_BARE_EXEMPT_RE.match(v) and (
            _ANSIBLE_EXEMPT_RE.match(v) or _ANSIBLE_PATH_RE.search(v)):
        return ""
    parts = [str(card.get(k) or "") for k in ("spec", "brief")]
    a = card.get("action")
    if isinstance(a, dict):
        for key in ("script", "container"):
            blk = a.get(key)
            if isinstance(blk, dict):
                parts.append(str(blk.get("cmd") or ""))
                parts.append(str(blk.get("image") or ""))
    if not infra_re().search("\n".join(parts)):
        return ""
    return ("spec/brief/action cites live infra but `ansible:` is "
            "missing or not a valid disposition — set ansible: "
            "<playbook path> or `na: <reason>` (ansible-first triage; "
            "card OPS-3150)")


# Stamped at the write doors (/card create, card_io.atomic_dump_card)
# when an infra-citing card lacks a disposition — the untriaged state
# is explicit data ('triage on first touch'), not silent A2 debt.
ANSIBLE_TRIAGE_PLACEHOLDER = "na: uncategorized — triage on first touch"


def stamp_ansible_triage(card: dict) -> bool:
    """Set card['ansible'] to ANSIBLE_TRIAGE_PLACEHOLDER when the card
    trips ansible_disposition_gap. -> True when stamped. Done cards and
    cards already carrying a valid disposition are untouched."""
    if not isinstance(card, dict) or not ansible_disposition_gap(card):
        return False
    card["ansible"] = ANSIBLE_TRIAGE_PLACEHOLDER
    return True


def card_warnings(card: dict, today: "date | None" = None) -> list:
    """Write-door warnings for one card dict — non-blocking by design
    during burn-in. Returns a list of human-readable strings."""
    out = []
    if not isinstance(card, dict):
        return out
    col = card.get("column")
    if col is not None:
        cols = column_enum()
        if str(col) not in cols:
            out.append(
                f"column '{col}' is not in the kanban column enum "
                f"{sorted(cols)} (docs/ssot/kanban/ssot.kanban.yml)")
    pw = program_warning(card.get("program"))
    if pw:
        out.append(pw)
    # spec freshness — only when the text cites live infra, so prose
    # specs never nag. spec_verified: YYYY-MM-DD stamps the last time a
    # human/agent re-checked the infra references still hold. The door
    # always warns (severity in the registry governs CI, not this path).
    # Done cards are exempt: a finished card's spec is history, not a
    # live contract — 389/510 warnings on 2026-12-19 were done-column
    # noise. A reopened card returns to a live column and re-earns the
    # check.
    text = "\n".join(str(card.get(k) or "")
                     for k in ("spec", "brief"))
    if infra_re().search(text) and str(col) != "done":
        verified = _parse_day(card.get("spec_verified"))
        today = today or date.today()
        stale = verified is None or \
            (today - verified).days > spec_freshness_days()
        if stale:
            why = ("missing" if verified is None
                   else f"{verified.isoformat()} is "
                        f">{spec_freshness_days()}d old")
            out.append(
                "spec/brief references live infra identifiers but "
                f"spec_verified is {why} — re-verify the references "
                "and stamp spec_verified: YYYY-MM-DD via "
                "POST /card-set {set:{spec_verified}}")
    agap = ansible_disposition_gap(card)
    if agap:
        out.append("ansible-first: " + agap)
    return out


if __name__ == "__main__":
    import json
    import sys

    if yaml is None:
        sys.exit("PyYAML required for card-file mode")
    cards = []
    for arg in sys.argv[1:]:
        p = Path(arg)
        if p.is_file():
            try:
                cards.append((str(p), yaml.safe_load(p.read_text())))
            except Exception as e:
                print(json.dumps({"path": str(p), "error": str(e)}))
    res = [{"path": p, "warnings": card_warnings(c)}
           for p, c in cards if isinstance(c, dict)]
    print(json.dumps(res, indent=2))

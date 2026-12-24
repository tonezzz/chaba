#!/usr/bin/env python3
"""spec-refs-verify.py — mechanically verify live-infra references in kanban card specs.

The kanban lint (scripts/ssot-validate-all.mjs) WARNS when a spec/brief cites
infra identifiers (hostnames, systemd units, HA entity ids, tailscale names)
and the card lacks a fresh `spec_verified:` stamp. This script is the
evidence-producing half of that loop: it extracts the same reference classes
and resolves each against declared truth, so a human/agent can re-verify and
stamp with reproducible evidence instead of honor-system claims.

Reference classes and resolution sources:
  hosts    -> ansible/inventory/hosts.yml (+ host_vars/, HA instance SSOT,
              `tailscale status` with --live). Hosts marked enabled:false
              (e.g. retired idc01) resolve as STALE, not ok.
  units    -> *.service|timer|socket|path|mount tokens declared anywhere in
              docs/ssot/**/*.yml or ansible/**/*.yml
  entities -> HA domain.object_id tokens declared in
              docs/ssot/infrastructure/ssot.home-assistant*.yml and
              ssot.command-truth.yml

Usage:
  spec-refs-verify.py CARD_ID [CARD_ID ...]   # verify specific cards
  spec-refs-verify.py --all [--include-done]  # all live-column cards
  spec-refs-verify.py --file path/to/card.yml # verify one card file

Options:
  --json          machine-readable output
  --strict        exit 1 when any ref is missing or stale
  --live          also resolve hosts against `tailscale status` (live tailnet)
  --corpus DIR    override repo root (default: this script's repo)
  --api-base URL  board-api base (default https://idc03.taila0626a.ts.net:10000);
                  card args not found locally are fetched via GET /card/<id>
                  so freshly-created cards verify before checkout sync

Verdicts per ref: ok | stale:<reason> | missing. Card verdict is the worst
ref verdict. Exit 0 unless --strict and something failed.
"""

import argparse
import datetime
import json
import os
import re
import subprocess
import sys
from pathlib import Path

try:
    import yaml
except ImportError:
    sys.exit("PyYAML required (python3 -c 'import yaml')")

# --- reference patterns: MUST stay in sync with INFRA_RE in
# scripts/ssot-validate-all.mjs (the lint this script evidences) -----------

# OPS-3150: prefer card_schema.infra_host_alt() — inventory-derived
# hostnames join the corpus without a code edit; static fallback keeps
# the tool alive outside a repo checkout.
try:
    sys.path.insert(0, str(Path(__file__).resolve().parent / "board"))
    import card_schema as _card_schema
    _HOST_ALT = _card_schema.infra_host_alt()
except Exception:
    _HOST_ALT = (
        r"tony-omen|tony-dell|tony-macbook|kk-macbook|kk-mac|"
        r"michael-ha|mn01|idc0[1-9]|con0[1-9]"
    )
HOST_RE = re.compile(r"\b(?:" + _HOST_ALT + r")\b")
FQDN_RE = re.compile(r"[\w.-]+\.taila0626a\.ts\.net")
UNIT_RE = re.compile(
    r"\b[a-zA-Z0-9_.-]+\.(?:service|timer|socket|path|mount)\b"
)
ENTITY_RE = re.compile(
    r"\b(?:sensor|binary_sensor|switch|light|fan|media_player|person|"
    r"script|automation|input_boolean|input_number|input_select|"
    r"input_datetime|zone|device_tracker|weather|sun)\.[a-z0-9_]+\b"
)
TAILNET_DOMAIN = "taila0626a.ts.net"
LIVE_COLUMNS = {"backlog", "doing", "review", "lab"}


# --- corpus builders -------------------------------------------------------

def _walk_yaml_files(root: Path):
    for dirpath, _dirs, files in os.walk(root):
        for fn in files:
            if fn.endswith((".yml", ".yaml")):
                yield Path(dirpath) / fn


def load_declared_hosts(repo: Path):
    """Return (hosts, retired) name sets from ansible inventory + host_vars
    + HA instance SSOT."""
    hosts, retired = set(), set()
    inv = repo / "ansible" / "inventory" / "hosts.yml"
    if inv.exists():
        try:
            data = yaml.safe_load(inv.read_text()) or {}
        except Exception as exc:
            print(f"warn: cannot parse {inv}: {exc}", file=sys.stderr)
            data = {}

        def collect(node):
            if not isinstance(node, dict):
                return
            h = node.get("hosts")
            if isinstance(h, dict):
                for name, vars_ in h.items():
                    if not isinstance(name, str):
                        continue
                    hosts.add(name)
                    vars_ = vars_ or {}
                    if vars_.get("enabled") is False:
                        retired.add(name)
            for v in node.values():
                collect(v)

        collect(data)

    hv = repo / "ansible" / "inventory" / "host_vars"
    if hv.is_dir():
        for p in hv.iterdir():
            hosts.add(p.stem if p.suffix == ".yml" else p.name)

    # HA instances are tailnet hosts too (HAOS appliances, not ansible-managed).
    # Scan raw text — parsed YAML contains date objects json can't serialize.
    for f in _walk_yaml_files(repo / "docs" / "ssot" / "infrastructure"):
        if "home-assistant" not in f.name:
            continue
        try:
            text = f.read_text(errors="replace")
        except Exception:
            continue
        for m in re.finditer(
                r"^\s*(?:id|hostname):\s*['\"]?([a-z0-9][a-z0-9-]*)",
                text, re.M):
            hosts.add(m.group(1))
        for m in re.finditer(
                r"^\s*fqdn:\s*['\"]?([a-z0-9][a-z0-9.-]*)",
                text, re.M):
            fqdn = m.group(1).strip("'\"")
            if TAILNET_DOMAIN in fqdn:
                hosts.add(fqdn[: -len("." + TAILNET_DOMAIN)]
                          .split(".")[-1])
    return hosts, retired


def load_live_hosts():
    """`tailscale status` peer names (first column), empty set on failure."""
    try:
        out = subprocess.run(
            ["tailscale", "status", "--json"],
            capture_output=True, text=True, timeout=10,
        )
        if out.returncode != 0:
            return set()
        data = json.loads(out.stdout)
        peers = data.get("Peer") or {}
        names = {p.get("HostName") for p in peers.values()}
        self_node = data.get("Self") or {}
        if self_node.get("HostName"):
            names.add(self_node["HostName"])
        return {n for n in names if n}
    except Exception:
        return set()


# docs/ssot subtrees that are records/history, not declarations — units
# mentioned there describe the past and must not satisfy a live-infra ref.
SSOT_RECORD_DIRS = {"jobs", "kanban", "focus-inbox", "audit"}


def load_declared_units(repo: Path):
    """Units considered declared-live:
      1. literal *.service|timer|socket|path|mount tokens in declaration
         surfaces (docs/ssot minus record dirs, ansible/)
      2. the <job-id>.timer|.service convention for every job id in
         docs/ssot/generated/jobs.*.yml (rendered from ssot.jobs.yml)
    """
    units = set()
    ssot = repo / "docs" / "ssot"
    for f in _walk_yaml_files(ssot):
        rel = f.relative_to(ssot)
        if rel.parts and rel.parts[0] in SSOT_RECORD_DIRS:
            continue
        try:
            text = f.read_text(errors="replace")
        except Exception:
            continue
        units.update(UNIT_RE.findall(text))
    for f in _walk_yaml_files(repo / "ansible"):
        try:
            text = f.read_text(errors="replace")
        except Exception:
            continue
        units.update(UNIT_RE.findall(text))
    # job-id -> unit convention (ssot.jobs.yml dispatch: systemd renders
    # <id>.timer + <id>.service)
    gen = ssot / "generated"
    if gen.is_dir():
        for f in gen.glob("jobs.*.yml"):
            try:
                text = f.read_text(errors="replace")
            except Exception:
                continue
            for m in re.finditer(r"^\s*-\s+id:\s*([a-zA-Z0-9_-]+)\s*$",
                                 text, re.M):
                jid = m.group(1)
                units.add(f"{jid}.timer")
                units.add(f"{jid}.service")
    return units


def load_declared_entities(repo: Path):
    ents = set()
    infra = repo / "docs" / "ssot" / "infrastructure"
    files = [f for f in _walk_yaml_files(infra)
             if "home-assistant" in f.name or f.name == "ssot.command-truth.yml"]
    for f in files:
        try:
            text = f.read_text(errors="replace")
        except Exception:
            continue
        ents.update(ENTITY_RE.findall(text))
    return ents


# --- extraction ------------------------------------------------------------

def extract_refs(text: str):
    """Return list of (kind, ref) deduped, preserving order."""
    found = []
    seen = set()

    def add(kind, ref):
        key = (kind, ref)
        if key not in seen:
            seen.add(key)
            found.append(key)

    for m in HOST_RE.finditer(text):
        add("host", m.group(0))
    for m in FQDN_RE.finditer(text):
        fqdn = m.group(0)
        # host label = rightmost label before the tailnet domain
        host = fqdn[: -len("." + TAILNET_DOMAIN)].split(".")[-1]
        add("host", host)
        add("fqdn", fqdn)
    for m in UNIT_RE.finditer(text):
        add("unit", m.group(0))
    for m in ENTITY_RE.finditer(text):
        add("entity", m.group(0))
    return found


# --- card loading ----------------------------------------------------------

def card_files(repo: Path):
    cards_dir = repo / "docs" / "ssot" / "kanban" / "cards"
    for f in sorted(cards_dir.glob("*.yml")):
        yield f


def load_card(path: Path):
    try:
        data = yaml.safe_load(path.read_text()) or {}
    except Exception as exc:
        return None, f"unparseable: {exc}"
    if not isinstance(data, dict):
        return None, "not a mapping"
    return data, None


def fetch_card_api(base: str, card_id: str):
    """GET /card/<id> from board-api; returns card dict or None."""
    import urllib.request
    import urllib.error
    url = f"{base.rstrip('/')}/card/{urllib.parse.quote(card_id)}"
    try:
        with urllib.request.urlopen(url, timeout=15) as resp:
            data = json.loads(resp.read().decode())
    except Exception:
        return None
    if data.get("ok") and isinstance(data.get("card"), dict):
        return data["card"]
    return None


def resolve_card_arg(repo: Path, arg: str):
    cards_dir = repo / "docs" / "ssot" / "kanban" / "cards"
    for cand in (cards_dir / f"{arg}.yml", cards_dir / arg):
        if cand.exists():
            return cand
    # id match scan (only when arg doesn't look like a path)
    if "/" not in arg and not arg.endswith(".yml"):
        for f in card_files(repo):
            data, _ = load_card(f)
            if data and str(data.get("id")) == arg:
                return f
    return None


# --- verification ----------------------------------------------------------

def verify_card(data: dict, corpora: dict) -> dict:
    text = "\n".join(str(data.get(k) or "")
                    for k in ("spec", "brief"))
    refs = extract_refs(text)
    results = []
    worst = "ok"
    for kind, ref in refs:
        if kind == "fqdn":
            # already covered by the host verdict; record as informational ok
            verdict, detail = "ok", "fqdn"
        elif kind == "host":
            if ref in corpora["retired"]:
                verdict, detail = "stale", "retired host"
            elif ref in corpora["hosts"]:
                verdict, detail = "ok", "declared"
            elif ref in corpora["live_hosts"]:
                verdict, detail = "ok", "live-tailnet"
            else:
                verdict, detail = "missing", "not in inventory/host_vars/HA-instances/tailscale"
        elif kind == "unit":
            if ref in corpora["units"]:
                verdict, detail = "ok", "ssot-declared"
            else:
                verdict, detail = "missing", "not found in docs/ssot or ansible"
        else:  # entity
            if ref in corpora["entities"]:
                verdict, detail = "ok", "ha-ssot"
            else:
                verdict, detail = "missing", "not in home-assistant SSOT"
        results.append({"kind": kind, "ref": ref,
                        "verdict": verdict, "detail": detail})
        if verdict == "missing":
            worst = "missing"
        elif verdict.startswith("stale") and worst != "missing":
            worst = verdict
    return {"refs": results, "verdict": worst}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cards", nargs="*", help="card id or file path")
    ap.add_argument("--all", action="store_true",
                    help="verify all live-column cards")
    ap.add_argument("--include-done", action="store_true",
                    help="with --all, include done-column cards")
    ap.add_argument("--file", help="verify a single card file")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--strict", action="store_true")
    ap.add_argument("--live", action="store_true",
                    help="resolve hosts against live `tailscale status`")
    ap.add_argument("--corpus", default=None, help="repo root override")
    ap.add_argument("--api-base",
                    default="https://idc03.taila0626a.ts.net:10000",
                    help="board-api base for cards missing locally")
    args = ap.parse_args()

    repo = Path(args.corpus).resolve() if args.corpus else \
        Path(__file__).resolve().parent.parent

    corpora = {
        "hosts": set(), "retired": set(), "live_hosts": set(),
        "units": set(), "entities": set(),
    }
    corpora["hosts"], corpora["retired"] = load_declared_hosts(repo)
    corpora["units"] = load_declared_units(repo)
    corpora["entities"] = load_declared_entities(repo)
    if args.live:
        corpora["live_hosts"] = load_live_hosts()

    # select card files
    files = []
    if args.file:
        files = [Path(args.file)]
    elif args.all:
        cols = LIVE_COLUMNS | ({"done"} if args.include_done else set())
        for f in card_files(repo):
            data, _ = load_card(f)
            if data and str(data.get("column")) in cols:
                files.append((f, data))
        files = [(f, d) for f, d in files]
    else:
        for arg in args.cards:
            f = resolve_card_arg(repo, arg)
            if f is not None:
                files.append(f)
                continue
            data = fetch_card_api(args.api_base, arg)
            if data is None:
                print(f"error: no card matches '{arg}' "
                      f"(local or {args.api_base})", file=sys.stderr)
                sys.exit(2)
            files.append((None, data))

    if not files:
        print("no cards selected", file=sys.stderr)
        sys.exit(2)

    out_cards = []
    totals = {"ok": 0, "stale": 0, "missing": 0, "refs": 0}
    for item in files:
        if isinstance(item, tuple):
            path, data = item
        else:
            path = item
            data, err = load_card(path)
            if data is None:
                out_cards.append({"file": str(path), "error": err})
                continue
        res = verify_card(data, corpora)
        cid = data.get("id") or (path.stem if path else "?")
        ref_label = data.get("ref") or "-"
        col = data.get("column") or "-"
        if path is None:
            file_label = f"api:{args.api_base}"
        else:
            file_label = str(path.relative_to(repo)) \
                if str(path).startswith(str(repo)) else str(path)
        entry = {
            "id": cid, "ref": ref_label, "column": col,
            "file": file_label,
            "verdict": res["verdict"], "refs": res["refs"],
        }
        out_cards.append(entry)
        for r in res["refs"]:
            totals["refs"] += 1
            if r["verdict"] == "ok":
                totals["ok"] += 1
            elif r["verdict"] == "missing":
                totals["missing"] += 1
            else:
                totals["stale"] += 1

    stamp = datetime.date.today().isoformat()
    evidence = (f"spec-refs-verify {stamp}: {totals['refs']} refs checked, "
                f"{totals['ok']} ok, {totals['stale']} stale, "
                f"{totals['missing']} missing "
                f"(hosts={len(corpora['hosts'])}, units={len(corpora['units'])}, "
                f"entities={len(corpora['entities'])}"
                f"{' +live' if args.live else ''})")

    if args.json:
        print(json.dumps({"evidence": evidence, "totals": totals,
                          "cards": out_cards}, indent=2))
    else:
        for c in out_cards:
            if "error" in c:
                print(f"{c['file']}: ERROR {c['error']}")
                continue
            flag = "" if c["verdict"] == "ok" else f"  [{c['verdict']}]"
            print(f"{c.get('ref','-')} {c['id']} ({c['column']}){flag}")
            for r in c["refs"]:
                if r["verdict"] != "ok":
                    print(f"    {r['verdict']:>8} {r['kind']:>6} {r['ref']}"
                          f" — {r['detail']}")
        print(f"\n{evidence}")
        bad = [c for c in out_cards
               if c.get("verdict") in ("missing", "stale")
               or "error" in c]
        if bad:
            print(f"{len(bad)}/{len(out_cards)} cards have unresolved refs")

    if args.strict and (totals["missing"] or totals["stale"]
                        or any("error" in c for c in out_cards)):
        sys.exit(1)


if __name__ == "__main__":
    main()

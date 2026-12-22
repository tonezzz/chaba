#!/usr/bin/env python3
"""Retire/repoint consumer-surface grep — the missing half of expected_state.

When a service/unit is retired or repointed, ssot.audit.hosts.yml
expected_state only proves the *unit* is in its declared state — nothing
checks who still *points at* it. Card
service-retirement-env-drift-check-7e3d35 (bankq lesson 2026-12-22:
ada-bankq-student.service went expected_state:inactive but
ADA_BANKQ_ROUTER_{MODE,URL} kept rendering into three converge-managed
env slots, so every ada memory_search hit a dead :8791 until commit
683067f6f75).

This script greps every consumer surface for the unit's name/port/env
prefix BEFORE the retirement is marked done:

  repo surfaces (git grep -F -i over the target repo):
    - ansible/inventory/host_vars/*/secrets-config.yml  (plaintext env slots)
    - ansible/inventory/host_vars/*/vault.yml           (decrypted in-memory,
      KEY PATHS ONLY — values never printed)
    - docs/ssot/infrastructure/ssot.jobs.yml            (env_file consumers)
    - code dirs (scripts/ apps/ stacks/ ansible/ systemd/ mcp*/ web/ edge/
      tools/ workflows/ infra/ docker/ integrations/ public/ esp32/ tests/
      evals/ experiments/)                              (env defaults, URLs)
    - other tracked files                               (docs/backups —
      reference hits are usually historical/benign, eyeball them)
  live surfaces (--host, repeatable):
    - ~/.config/secrets/** on the host via ssh grep — prints
      path:line KEY=<redacted> only, never values

Usage:
  retire-service-check.py ada-bankq-student.service --term BANKQ --term 8791
  retire-service-check.py ada-bankq-student.service --host idc03 --strict
  retire-service-check.py --repo /path/to/other-repo ADA_BANKQ_ROUTER_URL

Unit names (anything ending .service/.timer/.socket/.scope/.path) expand
to case/separator variants (foo-bar.service -> foo-bar, FOO-BAR,
foo_bar, FOO_BAR). Env prefixes and ports do NOT derive from the unit
name reliably — pass them explicitly: --term BANKQ --term 8791, or as
bare positionals. --deep additionally derives distinctive >=4-char name
tokens (bankq, student) — useful for sweeps, noisy for gates.

Matching: non-numeric terms are case-insensitive substrings; all-digit
terms (ports, ids) must stand alone — ':8791' hits, '0.0018791' in a CSV
float does not. Every hit records which term matched so noise is
attributable.

Exit: 0 normally; 1 with --strict when an ACTIONABLE surface
(secrets-config / vault / ssot.jobs.yml / code / live env) still hits.
Doc/reference hits never fail the gate — they need eyeballing, not edits.
"""
import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

UNIT_SUFFIXES = (".service", ".timer", ".socket", ".scope", ".path", ".mount", ".target")

# Tokens this generic produce pure noise when derived from unit names.
STOP_TOKENS = {
    "service", "timer", "socket", "scope", "path", "mount", "target", "oneshot",
    "user", "system", "systemd", "chaba", "tony", "dell", "omen", "mn01",
    "macbook", "idc01", "idc02", "idc03", "ada", "dev", "prod", "test",
    "live", "env", "backup", "sync", "watch", "check", "health", "report",
    "digest", "nightly", "daily", "hourly", "weekly", "monthly", "launch",
    "agent", "card", "board", "ssot", "api", "mcp", "job", "jobs",
}

# Repo path -> surface bucket. (prefixes, required_suffix|None);
# first match wins.
SURFACES = [
    ("secrets-config", (["ansible/inventory/host_vars/"], "secrets-config.yml")),
    ("vault-declared", (["ansible/inventory/host_vars/"], "vault.yml")),
    ("ssot.jobs", (["docs/ssot/infrastructure/ssot.jobs.yml"], None)),
    ("ssot-other", (["docs/ssot/"], None)),
    ("code", ([
        "scripts/", "apps/", "stacks/", "ansible/", "systemd/", "mcp/",
        "mcp-servers/", "web/", "edge/", "tools/", "workflows/", "infra/",
        "docker/", "integrations/", "public/", "esp32/", "tests/", "evals/",
        "experiments/", "tony-dell/", "ncm-code-blocks/", "gemini-colab-iac/",
        "frigate/", "skills/", ".devin/", ".agents/", "architecture/",
    ], None)),
    ("docs", (["docs/"], None)),
]
NOISE_PREFIXES = ("backups/", "data/")
NOISE_NAMES = ("dispatch-outcome-", "snapshot.json", "package-lock.json")

ACTIONABLE = {"secrets-config", "vault-declared", "ssot.jobs", "code", "live-env"}

REMOTE_GREP = r"""
import json, os, re
terms = json.loads(__TERMS_JSON__)
_digit_bound = r"(?<![0-9A-Za-z_.]){t}(?![0-9A-Za-z_]|\.[0-9])"
OFF_WORDS = {"", "off", "disabled", "none", "false", "0", "no", "null"}
def term_hit(text, term):
    if term.isdigit():
        return bool(re.search(_digit_bound.replace('{t}', re.escape(term)), text, re.I))
    return term.lower() in text.lower()
def vclass(value):
    v = value.split("#", 1)[0].strip().strip("'\"").lower()
    if v in OFF_WORDS:
        return "off"
    if "://" in v or re.search(r"\d+\.\d+\.\d+\.\d+|:\d{2,5}\b", v):
        return "addr"
    return "set"
base = os.path.expanduser("~/.config/secrets")
out = []
if os.path.isdir(base):
    for root, dirs, files in os.walk(base):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for fn in files:
            p = os.path.join(root, fn)
            try:
                with open(p, "r", encoding="utf-8", errors="replace") as f:
                    for i, line in enumerate(f, 1):
                        if not any(term_hit(line, t) for t in terms):
                            continue
                        hit = next(t for t in terms if term_hit(line, t))
                        m = re.match(r"\s*(#?)\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$", line)
                        if m:
                            commented = bool(m.group(1))
                            key = m.group(2) + ("#" if commented else "")
                            cls = "commented" if commented else vclass(m.group(3))
                        else:
                            key, cls = "<non-env-line>", "?"
                        out.append({"file": os.path.relpath(p, base), "line": i,
                                    "key": key, "vclass": cls, "term": hit})
            except OSError:
                continue
print(json.dumps(out))
"""


def is_unit(term: str) -> bool:
    return term.lower().endswith(UNIT_SUFFIXES)


def derive_terms(raw: list[str], deep: bool = False) -> list[str]:
    terms: set[str] = set()
    for arg in raw:
        arg = arg.strip()
        if not arg:
            continue
        if is_unit(arg):
            base = re.sub(r"\.(service|timer|socket|scope|path|mount|target)$",
                          "", arg, flags=re.I)
            terms.update({base, base.upper(),
                          base.replace("-", "_"),
                          base.replace("-", "_").upper()})
            if deep:
                for tok in re.split(r"[-_.\s]+", base):
                    if len(tok) >= 4 and tok.lower() not in STOP_TOKENS:
                        terms.add(tok)
        else:
            terms.add(arg)
    return sorted(terms, key=lambda t: (-len(t), t.lower()))


# All-digit terms (ports, ids) get boundary matching so '8791' hits
# ':8791' but not the '8791' inside a CSV float like 0.0018791111.
# Lookbehind rejects digit/letter/_/. predecessors (decimals, versions);
# lookahead rejects word chars and '.<digit>' continuations but allows a
# sentence-ending '8791.'
_DIGIT_BOUND = r"(?<![0-9A-Za-z_.]){t}(?![0-9A-Za-z_]|\.[0-9])"


def term_matcher(term: str):
    """Return predicate(text)->bool for one term."""
    if term.isdigit():
        pat = _DIGIT_BOUND.replace("{t}", re.escape(term))
        rx = re.compile(pat, re.I)
        return lambda text: bool(rx.search(text))
    tl = term.lower()
    return lambda text: tl in text.lower()


def matching_terms(text: str, terms: list[str]) -> list[str]:
    return [t for t in terms if term_matcher(t)(text)]


def bucket_for(path: str) -> str:
    parts = path.split("/")
    if "archive" in parts or path.startswith("archive/"):
        return "reference"   # archived playbooks/cards are not live consumers
    if any(path.startswith(p) for p in NOISE_PREFIXES) or \
            any(path == n or path.endswith("/" + n) or n in Path(path).name
                for n in NOISE_NAMES):
        return "reference"
    for name, (prefixes, suffix) in SURFACES:
        if any(path.startswith(p) for p in prefixes) and \
                (suffix is None or path.endswith(suffix)):
            return name
    return "other"


def repo_grep(repo: Path, terms: list[str]) -> dict[str, list[dict]]:
    """git grep -F -i over tracked files; vault.yml excluded (handled
    separately via decrypt — ciphertext can't match plaintext terms)."""
    cmd = ["git", "-C", str(repo), "grep", "-F", "-i", "-n", "-I"]
    for t in terms:
        cmd += ["-e", t]
    cmd += ["--", ":(exclude)**/vault.yml"]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if r.returncode not in (0, 1):
        raise RuntimeError(f"git grep failed: {r.stderr.strip()[:300]}")
    hits: dict[str, list[dict]] = {}
    for line in r.stdout.splitlines():
        # git grep -n format: path:lineno:content
        m = re.match(r"^([^:]+):(\d+):(.*)$", line)
        if not m:
            continue
        path, lineno, content = m.group(1), int(m.group(2)), m.group(3)
        # git grep matched a substring; re-check with per-term predicates
        # so digit terms don't count float noise like 0.0018791111.
        mts = matching_terms(content, terms)
        if not mts:
            continue
        bucket = bucket_for(path)
        hits.setdefault(bucket, []).append(
            {"file": path, "line": lineno, "term": mts[0],
             "text": content.strip()[:200]})
    return hits


def vault_hits(repo: Path, terms: list[str]) -> tuple[list[dict], str | None]:
    """Decrypt host_vars vaults in-memory; report KEY PATHS only."""
    pw = Path(os.path.expanduser("~/.config/secrets/ansible-vault-password"))
    if not pw.exists():
        return [], f"skipped — no vault password at {pw}"
    try:
        from ansible.parsing.dataloader import DataLoader
        from ansible.parsing.vault import get_file_vault_secret, VaultSecretsContext
    except ImportError:
        return [], "skipped — ansible python package not importable"
    dl = DataLoader()
    secret = get_file_vault_secret(str(pw), loader=dl)
    secret.load()
    VaultSecretsContext.initialize(VaultSecretsContext([("default", secret)]))
    dl.set_vault_secrets([("default", secret)])

    hits: list[dict] = []
    hv = repo / "ansible/inventory/host_vars"
    if not hv.is_dir():
        return hits, None
    for vf in sorted(hv.glob("*/vault.yml")) + sorted(hv.glob("*.yml")):
        if vf.name != "vault.yml":
            continue
        try:
            data = dl.load_from_file(str(vf)) or {}
        except Exception as e:
            hits.append({"file": str(vf.relative_to(repo)), "line": 0,
                         "term": "-", "text": f"<decrypt failed: {e}>"})
            continue
        rel = str(vf.relative_to(repo))

        def walk(node, path):
            if isinstance(node, dict):
                for k, v in node.items():
                    ks = str(k)
                    kt = matching_terms(ks, terms)
                    if kt:
                        hits.append({"file": rel, "line": 0, "term": kt[0],
                                     "text": f"{path}.{ks}  (key-name match)"})
                    walk(v, f"{path}.{ks}")
            elif isinstance(node, list):
                for i, v in enumerate(node):
                    walk(v, f"{path}[{i}]")
            elif isinstance(node, str):
                t = matching_terms(node, terms)
                if t:
                    hits.append({"file": rel, "line": 0, "term": t[0],
                                 "text": f"{path}  (value match — redacted)"})

        walk(data, "")
    return hits, None


def live_env_hits(host: str, terms: list[str]) -> tuple[list[dict], str | None]:
    """ssh-grep ~/.config/secrets/** — returns key names + matched term only.
    Script+terms go over stdin (`python3 -`) so remote-shell quoting of the
    JSON term list can't split argv."""
    # repr() yields a valid python literal for the JSON term list — safe
    # for terms containing quotes that would break a naive '...' embed.
    script = REMOTE_GREP.replace("__TERMS_JSON__",
                                 repr(json.dumps(terms)))
    cmd = ["ssh", "-o", "ConnectTimeout=10", "-o", "BatchMode=yes",
           host, "python3", "-"]
    try:
        r = subprocess.run(cmd, input=script, capture_output=True,
                           text=True, timeout=120)
    except (subprocess.TimeoutExpired, FileNotFoundError) as e:
        return [], f"ssh {host} failed: {e}"
    if r.returncode != 0:
        return [], f"ssh {host} rc={r.returncode}: {r.stderr.strip()[:200]}"
    try:
        rows = json.loads(r.stdout.strip().splitlines()[-1])
    except (json.JSONDecodeError, IndexError):
        return [], f"ssh {host}: unparseable output"
    hits = []
    for x in rows:
        rel = x["file"]
        # dated backups and _attic quarantine dirs are reference hits,
        # not live config — they must not fail a --strict gate forever.
        archived = ".bak" in rel or "_attic" in rel or "/_" in "/" + rel
        hits.append({"file": f"{host}:~/.config/secrets/{rel}",
                     "line": x["line"], "term": x["term"],
                     "archive": archived,
                     "text": f"{x['key']}=<redacted:{x.get('vclass', '?')}>'"})
    return hits, None


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Grep all consumer surfaces for a retired/repointed "
                    "unit's name, port and env prefix.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__)
    ap.add_argument("terms", nargs="*",
                    help="unit names (foo.service) and/or raw grep terms "
                         "(ports, env prefixes, URLs)")
    ap.add_argument("--term", action="append", default=[],
                    help="extra raw grep term (repeatable)")
    ap.add_argument("--host", action="append", default=[],
                    help="also grep live ~/.config/secrets/** on HOST via "
                         "ssh (repeatable)")
    ap.add_argument("--repo", default=None,
                    help="repo to grep (default: this script's repo)")
    ap.add_argument("--deep", action="store_true",
                    help="also derive distinctive >=4-char tokens from unit "
                         "names (noisy — for sweeps, not gates)")
    ap.add_argument("--strict", action="store_true",
                    help="exit 1 when an actionable surface still hits")
    ap.add_argument("--json", action="store_true", help="JSON output")
    args = ap.parse_args()

    repo = Path(args.repo).resolve() if args.repo else \
        Path(__file__).resolve().parents[1]
    terms = derive_terms(args.terms + args.term, deep=args.deep)
    if not terms:
        ap.error("no terms — pass a unit name and/or --term values")

    report = {"repo": str(repo), "terms": terms, "surfaces": {},
              "notes": []}
    try:
        report["surfaces"].update(repo_grep(repo, terms))
    except RuntimeError as e:
        report["notes"].append(str(e))
    vh, vnote = vault_hits(repo, terms)
    if vnote:
        report["notes"].append(vnote)
    if vh:
        report["surfaces"]["vault-declared"] = vh
    for host in args.host:
        lh, lnote = live_env_hits(host, terms)
        if lnote:
            report["notes"].append(lnote)
        for h in lh:
            bucket = "live-env-archive" if h.pop("archive") else "live-env"
            report["surfaces"].setdefault(bucket, []).append(h)

    if args.json:
        print(json.dumps(report, indent=1))
    else:
        print(f"terms: {', '.join(terms)}")
        print(f"repo:  {repo}")
        for note in report["notes"]:
            print(f"note:  {note}")
        actionable_hits = 0
        for bucket in ["secrets-config", "vault-declared", "ssot.jobs", "code",
                       "live-env", "live-env-archive", "ssot-other", "docs",
                       "other", "reference"]:
            hits = report["surfaces"].get(bucket) or []
            if not hits:
                continue
            if bucket in ACTIONABLE:
                actionable_hits += len(hits)
            print(f"\n== {bucket} ({len(hits)})")
            for h in hits[:100]:
                print(f"  {h['file']}:{h['line']}  [{h['term']}]  {h['text']}")
            if len(hits) > 100:
                print(f"  ... {len(hits) - 100} more")
        total = sum(len(v) for v in report["surfaces"].values())
        print(f"\n{total} hit(s) total, {actionable_hits} on actionable "
              f"surfaces" + (" — REVIEW BEFORE MARKING DONE" if actionable_hits
                             else " — consumer surfaces clean"))
    return 1 if (args.strict and any(
        report["surfaces"].get(b) for b in ACTIONABLE)) else 0


if __name__ == "__main__":
    sys.exit(main())

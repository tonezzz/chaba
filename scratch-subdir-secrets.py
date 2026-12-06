#!/usr/bin/env python3
"""Classify ~/.config/secrets/<lane>/backend.env vars into secrets_config vs
secrets_vault for idc03 — prints key names + fingerprints only, never values."""
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile

import yaml


class _Loader(yaml.SafeLoader):
    pass


def _unknown_tag(loader, tag_suffix, node):
    if isinstance(node, yaml.ScalarNode):
        return loader.construct_scalar(node)
    if isinstance(node, yaml.SequenceNode):
        return loader.construct_sequence(node)
    return loader.construct_mapping(node)


_Loader.add_multi_constructor("!", _unknown_tag)

HOST = "idc03"
SECRETS_DIR = "/home/tony/.config/secrets"
FILES = [
    "tony-ha/backend.env",
    "ada-ha/backend.env",
    "kk-ha/backend.env",
    "michael-ha/backend.env",
]
REPO = os.path.dirname(os.path.abspath(__file__))


def fetch(path):
    r = subprocess.run(
        ["ssh", "-o", "ConnectTimeout=10", HOST, f"cat {SECRETS_DIR}/{path}"],
        capture_output=True,
    )
    if r.returncode != 0:
        raise SystemExit(f"fetch failed {path}: {r.stderr.decode()[:200]}")
    return r.stdout.decode("utf-8", "replace")


def parse_env(text):
    """Return {key: (raw_value, was_quoted, meta)} preserving order."""
    out = {}
    order = []
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        k, v = s.split("=", 1)
        k = k.strip()
        if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", k):
            continue
        v = v.strip()
        quoted = False
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
            quoted = True
            v = v[1:-1]
        meta = {
            "len": len(v),
            "space": " " in v or "\t" in v,
            "hash": "#" in v,
            "dollar": "$" in v,
            "brace": v[:1] in "{[",
            "quote": '"' in v or "'" in v,
            "fp": hashlib.sha256(v.encode()).hexdigest()[:8],
        }
        out[k] = (v, quoted, meta)
        order.append(k)
    return out, order


def main():
    tmp = tempfile.mkdtemp(prefix="vault-dec-")
    os.chmod(tmp, 0o700)
    dec = os.path.join(tmp, "vault.yml")
    env = dict(os.environ, ANSIBLE_CONFIG=os.path.join(REPO, "ansible", "ansible.cfg"))
    subprocess.run(
        ["ansible-vault", "decrypt",
         os.path.join(REPO, "ansible/inventory/host_vars/idc03/vault.yml"),
         "--output", dec],
        check=True, env=env, capture_output=True,
    )
    vault = yaml.load(open(dec), Loader=_Loader)
    os.unlink(dec)
    os.rmdir(tmp)

    cfg = yaml.load(
        open(os.path.join(REPO, "ansible/inventory/host_vars/idc03/secrets-config.yml")),
        Loader=_Loader,
    )

    # key -> list of (dest, slot, value_str)
    known = {}
    for slot, c in (cfg.get("secrets_config") or {}).items():
        for k, v in ((c or {}).get("vars") or {}).items():
            known.setdefault(k, []).append(("config", slot, str(v)))
    for slot, sv in ((vault or {}).get("secrets_vault") or {}).items():
        fmt = (sv or {}).get("format", "env")
        if fmt != "env":
            continue
        for k, v in ((sv or {}).get("vars") or {}).items():
            known.setdefault(k, []).append(("vault", slot, str(v)))

    report = {}
    for rel in FILES:
        parsed, order = parse_env(fetch(rel))
        rows = []
        for k in order:
            val, quoted, meta = parsed[k]
            hits = [h for h in known.get(k, []) if h[2] == val]
            dests = sorted({h[0] for h in hits})
            slots = sorted({h[1] for h in hits})
            if dests:
                verdict = "REUSE-" + "+".join(dests)
            elif k in known:
                verdict = "REVIEW-differs"
            else:
                verdict = "NEW"
            rows.append({
                "key": k, "verdict": verdict, "reuse_slots": slots[:3],
                "quoted": quoted, **meta,
            })
        report[rel] = rows

    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()

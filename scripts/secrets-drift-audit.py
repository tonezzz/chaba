#!/usr/bin/env python3
"""secrets drift audit — rendered (vault+config) vs live, hashes only.

Never prints secret values: compares sha256 per key / whole file.
Usage: secrets-drift-audit.py <host> [<host>...]
Run from anywhere; uses ansible DataLoader for vault decrypt in-memory.
"""
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

from ansible.parsing.dataloader import DataLoader
from ansible.parsing.vault import get_file_vault_secret, VaultSecretsContext

REPO = Path(__file__).resolve().parents[1]
HV = f"{REPO}/ansible/inventory/host_vars"
VAULT_PW = os.path.expanduser("~/.config/secrets/ansible-vault-password")

REMOTE = r'''
import hashlib, json, os
slots = json.loads(open("/tmp/.secrets-slots.json").read())
base = os.path.expanduser("~/.config/secrets")
out = {}
for s in slots:
    p = os.path.join(base, s["name"])
    e = {"exists": os.path.exists(p)}
    if e["exists"]:
        try:
            st = os.stat(p)
        except OSError as ex:
            e["error"] = str(ex)
            out[s["name"]] = e
            continue
        e.update(mtime=st.st_mtime, mode=oct(st.st_mode & 0o777), size=st.st_size)
        try:
            data = open(p, "rb").read()
        except OSError as ex:
            e["error"] = str(ex)
            out[s["name"]] = e
            continue
        e["sha256"] = hashlib.sha256(data).hexdigest()
        if s.get("format", "env") == "env":
            keys = {}
            for line in data.decode("utf-8", "replace").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, _, v = line.partition("=")
                k = k.strip()
                if k.startswith("export "):
                    k = k[7:].strip()
                if k and (k[0].isalpha() or k[0] == "_") and all(c.isalnum() or c == "_" for c in k):
                    keys[k] = hashlib.sha256(v.encode()).hexdigest()[:16]
            e["keys"] = keys
    out[s["name"]] = e
print(json.dumps(out))
'''


def h16(s):
    return hashlib.sha256(str(s).encode()).hexdigest()[:16]


def load_host(dl, host):
    vars_ = dl.load_from_file(f"{HV}/{host}/vars.yml") or {}
    cfg = (dl.load_from_file(f"{HV}/{host}/secrets-config.yml") or {}).get("secrets_config") or {}
    vault = (dl.load_from_file(f"{HV}/{host}/vault.yml") or {}).get("secrets_vault") or {}
    return vars_.get("secrets_slots") or [], cfg, vault


def expected_for(slot, cfg, vault):
    """Return dict describing expected render: kind, keys->hash, raw_sha."""
    name = slot["name"]
    fmt = slot.get("format") or (vault.get(name) or {}).get("format") or "env"
    if fmt == "raw":
        content = (vault.get(name) or {}).get("content")
        if content is None:
            return {"kind": "raw", "error": "declared raw slot has no vault content"}
        return {"kind": "raw", "sha256": hashlib.sha256(str(content).encode()).hexdigest(),
                "size": len(str(content).encode())}
    merged = {}
    merged.update(((cfg.get(name) or {}).get("vars") or {}))
    merged.update(((vault.get(name) or {}).get("vars") or {}))
    return {"kind": "env", "keys": {k: h16(v) for k, v in merged.items()},
            "rotating": set(slot.get("rotating_vars") or [])}


def fetch_live(host, slots, vault):
    payload = json.dumps([{"name": s["name"],
                           "format": s.get("format")
                           or (vault.get(s["name"]) or {}).get("format")
                           or "env"} for s in slots])
    # ship slots manifest + script via stdin is impossible (one stream);
    # write manifest to remote /tmp first via a tiny ssh call
    subprocess.run(["ssh", "-o", "ConnectTimeout=10", host,
                    "cat > /tmp/.secrets-slots.json"],
                   input=payload, text=True, check=True, timeout=60)
    cmd = ["ssh", "-o", "ConnectTimeout=10", host, "python3", "/tmp/secrets-remote.py"]
    # push script too (same trick), then run it
    subprocess.run(["ssh", "-o", "ConnectTimeout=10", host,
                    "cat > /tmp/secrets-remote.py"],
                   input=REMOTE, text=True, check=True, timeout=60)
    with open("/dev/null") as devnull:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        raise RuntimeError(f"ssh {host} failed: {r.stderr.strip()[:300]}")
    return json.loads(r.stdout.strip().splitlines()[-1])


def main():
    dl = DataLoader()
    secret = get_file_vault_secret(VAULT_PW, loader=dl)
    secret.load()
    VaultSecretsContext.initialize(VaultSecretsContext([('default', secret)]))
    dl.set_vault_secrets([("default", secret)])

    grand = {}
    for host in sys.argv[1:]:
        slots, cfg, vault = load_host(dl, host)
        live = fetch_live(host, slots, vault)
        report = {}
        for slot in slots:
            name = slot["name"]
            exp = expected_for(slot, cfg, vault)
            lv = live.get(name, {})
            drift = []
            if not lv.get("exists"):
                drift.append("MISSING-LIVE")
            else:
                if lv.get("mode") != "0o600":
                    drift.append(f"MODE={lv.get('mode')}")
                if exp["kind"] == "env":
                    lk = lv.get("keys") or {}
                    ek = exp["keys"]
                    rot = exp.get("rotating", set())
                    for k in sorted(set(lk) - set(ek)):
                        drift.append(f"LIVE-ONLY-KEY {k}")
                    for k in sorted(set(ek) - set(lk)):
                        drift.append(f"VAULT-ONLY-KEY {k}")
                    for k in sorted(set(ek) & set(lk)):
                        if k in rot:
                            continue
                        if ek[k] != lk[k]:
                            drift.append(f"VALUE-DIFF {k}")
                else:
                    if lv.get("sha256") != exp.get("sha256"):
                        drift.append("RAW-CONTENT-DIFF")
            report[name] = {"drift": drift, "consumers": slot.get("consumers") or [],
                            "live_mtime": lv.get("mtime"), "live_size": lv.get("size"),
                            "vault_backed": name in vault, "config_backed": name in cfg}
        grand[host] = report
        n_drift = sum(1 for r in report.values() if r["drift"])
        print(f"== {host}: {len(slots)} slots, {n_drift} drifted")
        for name, r in report.items():
            if r["drift"]:
                print(f"   {name}: {'; '.join(r['drift'])}  consumers={r['consumers']}")
    with open("/tmp/secrets-drift-report.json", "w") as f:
        json.dump(grand, f, indent=1)


if __name__ == "__main__":
    main()

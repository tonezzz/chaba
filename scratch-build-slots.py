#!/usr/bin/env python3
"""Declare ~/.config/secrets/<lane>/backend.env as secrets_slots on idc03.

- Fetches live env files over SSH (values stay in memory).
- Splits vars: non-secret operational flags -> secrets_config (plaintext),
  everything else -> secrets_vault (raw RHS preserved verbatim, quotes kept).
- Appends slot entries to decrypted vault.yml, re-encrypts in place.
- Appends slot entries to secrets-config.yml.
Prints counts only — never values.
"""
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
REPO = os.path.dirname(os.path.abspath(__file__))
IDIR = os.path.join(REPO, "ansible/inventory/host_vars/idc03")

SLOTS = ["tony-ha/backend.env", "ada-ha/backend.env",
         "kk-ha/backend.env", "michael-ha/backend.env"]

# Non-secret operational flags — mirrors the SEC-1658 secrets_config
# convention (flags/IDs/models/people/thresholds stay out of the vault).
CONFIG_KEYS = {
    "ADA_INSTANCE_ID", "ADA_PWA_NAME", "ADA_ADMIN_PERSON",
    "HOME_ASSISTANT_PERSON", "HOME_ASSISTANT_HOME_PLUGS",
    "ADA_CMS_COLLECTION", "ADA_DASHBOARD_URL_PATH",
    "ADA_COMMAND_LANE_TIMEOUT_S", "ADA_SPEAKER_THRESHOLD",
    "ADA_VISION_MODE", "ADA_VISION_MODEL", "ADA_BANKQ_ROUTER_MODE",
    "ADA_TOOL_CALL_BUDGET", "ADA_RENDER_VIDEO_OPEN",
    "TG_VOICE_TRANSCRIBE", "TG_WHISPER_MODEL",
    "ADA_BGE_SHADOW_ENABLED", "ADA_BGE_SHADOW_TIMEOUT_S",
    "ADA_INPUT_POLISH", "ADA_CMS_CATALOG_PRIME", "ADA_CMS_ANON_READ",
    "ADA_PRIME_SKIP_HISTORY", "ADA_SESSION_PRIME",
    "ADA_INCLUDED_TOOLS", "ADA_EXCLUDED_TOOLS",
    "DISABLE_GET_HOME_STATE",
}

ENV = dict(os.environ, ANSIBLE_CONFIG=os.path.join(REPO, "ansible", "ansible.cfg"))


def fetch(rel):
    r = subprocess.run(
        ["ssh", "-o", "ConnectTimeout=10", HOST, f"cat {SECRETS_DIR}/{rel}"],
        capture_output=True,
    )
    if r.returncode != 0:
        raise SystemExit(f"fetch failed {rel}: {r.stderr.decode()[:200]}")
    return r.stdout.decode("utf-8", "replace")


def parse_raw_rhs(text):
    """{key: raw_rhs_rstripped} preserving file order; skips comments/blanks."""
    out, order = {}, []
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        k, v = s.split("=", 1)
        k = k.strip()
        if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", k):
            continue
        out[k] = v.strip()
        order.append(k)
    return out, order


def unquote(v):
    if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
        return v[1:-1]
    return v


def dump_block(obj, indent):
    """yaml.safe_dump obj, indent every line, sort keys alphabetically."""
    txt = yaml.safe_dump(obj, sort_keys=True, allow_unicode=True,
                         default_flow_style=False, width=10**6)
    pad = " " * indent
    return "".join(pad + l if l.strip() else l for l in txt.splitlines(True))


def main():
    vault_path = os.path.join(IDIR, "vault.yml")
    cfg_path = os.path.join(IDIR, "secrets-config.yml")

    # sanity: slots must not already exist (vault view -> memory only)
    r = subprocess.run(["ansible-vault", "view", vault_path],
                       capture_output=True, text=True, env=ENV, check=True)
    vault_plain = r.stdout
    cfg_plain = open(cfg_path).read()
    for s in SLOTS:
        pat = rf"^  {re.escape(s)}:"
        if re.search(pat, vault_plain, re.M) or re.search(pat, cfg_plain, re.M):
            raise SystemExit(f"slot {s} already declared")

    tmp = tempfile.mkdtemp(prefix="vault-edit-")
    os.chmod(tmp, 0o700)
    dec = os.path.join(tmp, "vault.dec.yml")
    try:
        subprocess.run(["ansible-vault", "decrypt", vault_path,
                        "--output", dec], check=True, env=ENV,
                       capture_output=True)
        vault_txt = open(dec).read()
        if not vault_txt.endswith("\n"):
            vault_txt += "\n"

        vault_add = {}
        cfg_add = {}
        summary = {}
        for slot in SLOTS:
            parsed, order = parse_raw_rhs(fetch(slot))
            vvars, cvars = {}, {}
            for k in order:
                raw = parsed[k]
                if k in CONFIG_KEYS:
                    cvars[k] = unquote(raw)
                else:
                    vvars[k] = raw
            vault_add[slot] = {"vars": vvars}
            if cvars:
                cfg_add[slot] = {"vars": cvars}
            summary[slot] = {"total": len(order), "vault": len(vvars),
                             "config": len(cvars)}

        # append new slots under secrets_vault (only top-level key -> EOF)
        snippet = ""
        for slot in sorted(vault_add):
            snippet += dump_block({slot: vault_add[slot]}, indent=2)
        vault_txt += snippet
        open(dec, "w").write(vault_txt)

        # verify round-trip: reload and confirm slots+counts
        data = yaml.load(open(dec), Loader=_Loader)
        sv = data.get("secrets_vault") or {}
        for slot in SLOTS:
            ent = sv.get(slot) or {}
            got = len((ent.get("vars") or {}))
            want = summary[slot]["vault"]
            if got != want:
                raise SystemExit(f"vault round-trip mismatch {slot}: {got}!={want}")

        subprocess.run(["ansible-vault", "encrypt", dec,
                        "--output", vault_path], check=True, env=ENV,
                       capture_output=True)
    finally:
        for f in os.listdir(tmp):
            os.unlink(os.path.join(tmp, f))
        os.rmdir(tmp)

    # secrets-config.yml — append new entries (plaintext, sorted slots)
    cfg_txt = open(cfg_path).read()
    if not cfg_txt.endswith("\n"):
        cfg_txt += "\n"
    for slot in sorted(cfg_add):
        cfg_txt += dump_block({slot: cfg_add[slot]}, indent=2)
    open(cfg_path, "w").write(cfg_txt)

    # verify config file parses + counts
    cfg = yaml.safe_load(open(cfg_path))
    for slot in SLOTS:
        ent = (cfg.get("secrets_config") or {}).get(slot)
        want = summary[slot]["config"]
        got = len(((ent or {}).get("vars") or {}))
        if got != want:
            raise SystemExit(f"config mismatch {slot}: {got}!={want}")

    for s, m in summary.items():
        print(f"{s}: total={m['total']} vault={m['vault']} config={m['config']}")
    print("OK — vault.yml re-encrypted, secrets-config.yml updated")


if __name__ == "__main__":
    main()

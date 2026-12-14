#!/usr/bin/env python3
"""DevJev renderer + verifier skeleton self-test. Concept §17 step 2.

Proves: a clean block renders + verifies; output is deterministic (clean
replay, byte-identical); verifier CATCHES injected bad cases. No execution,
no network, no secrets. Exit nonzero on any failure.

Run: python3 selftest.py
"""
from __future__ import annotations

import copy
import json
import sys

from renderer import render
from verifier import verify, verify_sequence, _scan_secrets

RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    RESULTS.append((name, bool(cond), detail))
    print(f"{'PASS' if cond else 'FAIL'}  {name}  {detail}")


def base_block() -> dict:
    return {
        "id": "example-render",
        "version": "1.0.0",
        "role": "render",
        "block_catalog_version": "v0",
        "params": [
            {"name": "width", "kind": "scalar", "type": "integer",
             "required": True, "default": 640, "min": 1, "max": 8192},
            {"name": "height", "kind": "scalar", "type": "integer",
             "required": True, "default": 384, "min": 1, "max": 8192},
            {"name": "gpu_gb", "kind": "resource", "type": "integer",
             "default": 0, "dest": "needs.gpu_gb"},
            {"name": "timeout_s", "kind": "scalar", "type": "integer",
             "default": 600, "min": 1, "dest": "timeout_s"},
            {"name": "model_repo", "kind": "string", "default": "Lightricks/LTX-Video"},
            {"name": "auth_token_name", "kind": "secret-reference"},
        ],
        "template": {
            "name": "devjev-example-render",
            "needs": {"gpu_gb": "{{gpu_gb}}", "disk_gb": 2, "ram_gb": 4,
                      "egress_only_ok": True},
            "produces": ["packs/example/out.mp4"],
            "consumes": [],
            "requires": [],
            "artifacts": ["packs/example/out.mp4", "packs/example/verdict.json"],
            "venv": False,
            "prep": "echo prep {{width}}x{{height}}",
            "run": "echo render {{model_repo}}; echo verdict-on-failure",
            "timeout_s": "{{timeout_s}}",
        },
    }


def json_short(o, n=160) -> str:
    s = json.dumps(o)
    return s[:n] + ("..." if len(s) > n else "")


def main() -> int:
    block = base_block()

    # ---- 1. clean render + verify -----------------------------------------
    art, errs = render(block, {"width": 640, "height": 384})
    check("clean render no errors", not errs, str(errs))
    verdict = verify(art, block)
    check("clean block verifier PASS", verdict["ok"], json_short(verdict["errors"]))

    # ---- 2. clean replay: byte-identical ----------------------------------
    art2, errs2 = render(block, {"width": 640, "height": 384})
    check("replay byte-identical", art.pack_yml == art2.pack_yml)
    check("replay no errors", not errs2)

    # ---- 3. deterministic: param order does not matter --------------------
    art3, _ = render(block, {"height": 384, "width": 640})
    check("param order deterministic", art.pack_yml == art3.pack_yml)

    # ---- 4. secret-reference NAME only; no secret VALUE emitted -----------
    art4, errs4 = render(block, {"width": 640, "height": 384,
                                 "auth_token_name": "MY_API_TOKEN_NAME"})
    v4 = verify(art4, block)
    check("secret-reference name ok", (not errs4) and v4["ok"],
          json_short(v4["errors"] + errs4))
    check("no secret value in output", not _scan_secrets(art4.pack_yml),
          json_short(_scan_secrets(art4.pack_yml)))

    # ================= injected bad cases ==================================
    def injected_render(name, block_mut=None, params=None, check_substr=None):
        b = base_block()
        if block_mut:
            block_mut(b)
        a, e = render(b, params if params is not None else {"width": 640, "height": 384})
        v = verify(a, b)
        rejected = bool(e) or (not v["ok"])
        extra = True
        if check_substr:
            joined = (" ".join(e) + " " + " ".join(v["errors"])).lower()
            extra = check_substr.lower() in joined
        check(f"reject injected: {name}", rejected and extra,
              json_short(e + v["errors"]))

    def injected_mut(name, mutate, check_substr=None, params=None):
        b = base_block()
        a, e = render(b, params or {"width": 640, "height": 384})
        a = mutate(a, e)
        v = verify(a, b)
        rejected = bool(e) or (not v["ok"])
        extra = True
        if check_substr:
            joined = (" ".join(e) + " " + " ".join(v["errors"])).lower()
            extra = check_substr.lower() in joined
        check(f"reject injected: {name}", rejected and extra,
              json_short(e + v["errors"]))

    # schema
    def drop_width_default(b):
        for p in b["params"]:
            if p["name"] == "width":
                p.pop("default", None)
    injected_render("missing required param", block_mut=drop_width_default,
                    params={"height": 384}, check_substr="required")
    injected_render("unknown param", params={"width": 640, "height": 384, "bogus": 1},
                    check_substr="unknown parameter")
    injected_render("type mismatch", params={"width": "not-an-int", "height": 384},
                    check_substr="type")
    injected_render("out of range min", params={"width": -5, "height": 384},
                    check_substr="min")
    injected_render("out of range max", params={"width": 99999, "height": 384},
                    check_substr="max")

    def enum_mut(b):
        b["params"].append({"name": "frame_rate", "kind": "enum",
                            "enum": [12, 24, 30], "default": 24})
    injected_render("enum violation", block_mut=enum_mut,
                    params={"width": 640, "height": 384, "frame_rate": 25},
                    check_substr="enum")

    # secret VALUE injected for a secret-reference param
    injected_render("secret value not name",
                    params={"width": 640, "height": 384,
                            "auth_token_name": "token=abcdef1234567890"},
                    check_substr="secret")

    # artifact mutations -> verifier
    injected_mut("unresolved placeholder", lambda a, e: _set_yml(a, a.pack_yml + "\nfoo: {{nope}}"),
                 check_substr="placeholder")
    injected_mut("empty produces", lambda a, e: _set_pack(a, produces=[]),
                 check_substr="produces")
    injected_mut("missing contract key", lambda a, e: _del_pack(a, "venv"),
                 check_substr="contract key")
    injected_mut("authority key 'tools'", lambda a, e: _set_pack(a, tools=["rm -rf /"]),
                 check_substr="authority key")
    injected_mut("authority key 'permissions'",
                 lambda a, e: _set_yml(a, a.pack_yml + "\npermissions: {}\n"),
                 check_substr="authority key")
    injected_mut("secret value in output",
                 lambda a, e: _set_yml(a, a.pack_yml + "\nfoo: token=abcdef1234567890\n"),
                 check_substr="secret")
    injected_mut("private key in output",
                 lambda a, e: _set_yml(a, a.pack_yml + "\nkey: -----BEGIN RSA PRIVATE KEY-----\n"),
                 check_substr="secret")
    injected_mut("timeout not set", lambda a, e: _set_pack(a, timeout=None, timeout_s=None),
                 check_substr="timeout")
    injected_mut("invalid shell syntax", lambda a, e: _set_pack(a, run="if ; then echo bad"),
                 check_substr="static")
    injected_mut("compat requires missing", lambda a, e: _set_pack(a, requires=["nonexistent-pack"]),
                 check_substr="requires")
    injected_mut("compat self-cycle", lambda a, e: _set_pack(a, produces=[a.pack["name"]]),
                 check_substr="cycle")

    # compat across sequence
    seq1, _ = render(base_block(), {"width": 640, "height": 384})
    b2 = base_block(); b2["id"] = "second"; b2["template"]["name"] = "second"
    b2["template"]["requires"] = ["devjev-example-render"]
    seq2, _ = render(b2, {"width": 640, "height": 384})
    ok_seq = verify_sequence([seq1, seq2])
    check("sequence compat in order", not ok_seq, str(ok_seq))
    bad_seq = verify_sequence([seq2, seq1])  # requires before producer
    check("reject sequence out of order", bool(bad_seq), str(bad_seq))

    n = len(RESULTS); passed = sum(1 for _, ok, _ in RESULTS if ok)
    print(f"\n{passed}/{n} checks passed")
    return 0 if passed == n else 1


def _set_yml(a, yml):
    a.pack_yml = yml
    return a


def _set_pack(a, **kw):
    a.pack.update(kw)
    return a


def _del_pack(a, k):
    a.pack.pop(k, None)
    return a


if __name__ == "__main__":
    sys.exit(main())

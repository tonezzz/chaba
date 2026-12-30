#!/usr/bin/env python3
"""ollama-catalog-check — validate litellm ollama legs against the declared
model catalog (docs/ssot/infrastructure/ssot.ollama-models.yml).

Two checks:

1. STATIC (always): every `model: ollama_chat/<m>` / `ollama/<m>` leg in
   stacks/idc02/litellm/config.yaml must resolve through its api_base to a
   catalog host (ssot litellm_endpoints) that declares <m>. Catches
   dangling references — a fallback leg pointing at a model nobody
   declared/pulled is a silent 3am failure (the ADA-1697 gap).
   Ephemeral endpoints (colab worker) are reported, not failed.

2. LIVE (--live): GET {endpoint}/api/tags per enabled host and diff
   against declared models + known extras — missing declared models and
   undeclared extras, both directions. Read-only; never pulls.

Exit 0 when clean, 1 on drift/dangling legs. Output lines are
machine-greppable: `OLLAMA-CATALOG ...`.

Env: CHABA_REPO overrides repo root (default: parent of this script's
../../.. — i.e. run from a chaba checkout).
"""
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

try:
    import yaml
except ImportError:
    sys.exit("pyyaml required")

REPO = Path(os.environ.get(
    "CHABA_REPO",
    Path(__file__).resolve().parents[2])).expanduser()
SSOT = REPO / "docs/ssot/infrastructure/ssot.ollama-models.yml"
EMBED_POOL_SSOT = REPO / "docs/ssot/infrastructure/ssot.embed-pool.yml"
LITELLM_CFG = REPO / "stacks/idc02/litellm/config.yaml"

MODEL_NAME_RE = re.compile(r"model_name:\s*(\S+)")


def norm(name: str) -> str:
    """ollama tag normalization — 'moondream' == 'moondream:latest'."""
    return name[:-7] if name.endswith(":latest") else name


def load_ssot():
    return yaml.safe_load(SSOT.read_text())


def embed_pool_hosts() -> set[str]:
    """Enabled upstream host names from the embed-pool control plane."""
    try:
        data = yaml.safe_load(EMBED_POOL_SSOT.read_text()) or {}
    except Exception:
        return set()
    return {
        name for name, spec in (data.get("hosts") or {}).items()
        if isinstance(spec, dict) and spec.get("enabled") is not False
    }


def _parse_legs():
    legs = []
    pending = None
    for raw in LITELLM_CFG.read_text().splitlines():
        stripped = raw.strip()
        if stripped.startswith("#"):
            continue
        m = re.match(r"-\s*model_name:\s*(\S+)", stripped)
        if m:
            if pending and pending.get("ollama_model"):
                legs.append(pending)
            pending = {"model_name": m.group(1)}
            continue
        if pending is None:
            continue
        mm = re.search(r"model:\s*ollama(?:_chat)?/([^\s]+)", stripped)
        if mm and "ollama_model" not in pending:
            pending["ollama_model"] = mm.group(1)
        ab = re.search(r"api_base:\s*(\S+)", stripped)
        if ab:
            pending["api_base"] = ab.group(1)
    if pending and pending.get("ollama_model"):
        legs.append(pending)
    return legs


def live_tags(endpoint: str, timeout: int = 15) -> list[str]:
    req = urllib.request.Request(endpoint.rstrip("/") + "/api/tags")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.load(r)
    return [m["name"] for m in data.get("models", [])]


def main():
    live = "--live" in sys.argv
    ssot = load_ssot()
    hosts = ssot.get("hosts", {})
    endpoints = ssot.get("litellm_endpoints", {})
    drift = []

    # declared[(host, norm_model)] = entry
    declared = {}
    for h, spec in hosts.items():
        if not isinstance(spec, dict) or spec.get("enabled") is False:
            continue
        for mdl in spec.get("models", []) or []:
            declared[(h, norm(mdl["name"]))] = (h, mdl)

    # --- static: litellm legs -> declared catalog ---
    legs = _parse_legs()
    n_ollama = 0
    for leg in legs:
        base = leg.get("api_base", "")
        target = endpoints.get(base)
        if target is None:
            drift.append(f"leg {leg['model_name']}: api_base {base} not in "
                         f"ssot.ollama-models litellm_endpoints")
            continue
        n_ollama += 1
        if target == "colab":
            print(f"OLLAMA-CATALOG leg={leg['model_name']} model="
                  f"{leg['ollama_model']} -> colab (ephemeral, skipped)")
            continue
        if target == "embed-pool":
            pool_hosts = embed_pool_hosts()
            matches = [h for h in sorted(pool_hosts)
                       if (h, norm(leg["ollama_model"])) in declared]
            if matches:
                print(f"OLLAMA-CATALOG leg={leg['model_name']} model="
                      f"{leg['ollama_model']} -> embed-pool "
                      f"({','.join(matches)}) OK")
            else:
                drift.append(
                    f"leg {leg['model_name']}: {leg['ollama_model']} @ "
                    f"{base} -> embed-pool NOT DECLARED on any enabled pool host")
            continue
        key = (target, norm(leg["ollama_model"]))
        if key not in declared:
            drift.append(
                f"leg {leg['model_name']}: {leg['ollama_model']} @ "
                f"{base} -> {target} NOT DECLARED in ssot.ollama-models")
        else:
            print(f"OLLAMA-CATALOG leg={leg['model_name']} model="
                  f"{leg['ollama_model']} -> {target} OK")
    print(f"OLLAMA-CATALOG litellm-legs={n_ollama} "
          f"dangling={sum('NOT DECLARED' in d or 'not in' in d for d in drift)}")

    # --- live diff (optional) ---
    if live:
        for h, spec in hosts.items():
            if not isinstance(spec, dict) or spec.get("enabled") is False:
                continue
            ep = spec.get("endpoint")
            if not ep:
                continue
            try:
                tags = live_tags(ep)
            except Exception:
                # loopback-bound endpoints (tony-dell) are unreachable
                # off-host — retry via the host's tailnet IP when the
                # ollama bind is wildcard/tailnet (omen binds *).
                tip = spec.get("tailnet_ip")
                if tip and "127.0.0.1" in ep:
                    ep2 = ep.replace("127.0.0.1", tip)
                    try:
                        tags = live_tags(ep2)
                        ep = ep2
                    except Exception as e2:
                        drift.append(f"live {h}: /api/tags unreachable: {e2}")
                        print(f"OLLAMA-CATALOG host={h} endpoint={ep} "
                              f"UNREACHABLE {e2}")
                        continue
                else:
                    drift.append(f"live {h}: /api/tags unreachable: {e}")
                    print(f"OLLAMA-CATALOG host={h} endpoint={ep} "
                          f"UNREACHABLE {e}")
                    continue
            live_set = {norm(t) for t in tags}
            declared_set = {norm(m["name"]) for m in spec.get("models", [])}
            known = declared_set | {
                norm(x) for x in (spec.get("known_extras") or [])}
            missing = sorted(declared_set - live_set)
            extras = sorted(live_set - known)
            policy = spec.get("extras_policy", "strict")
            print(f"OLLAMA-CATALOG host={h} live={len(live_set)} "
                  f"declared={len(declared_set)} missing={missing} "
                  f"extras={extras} extras_policy={policy}")
            for m in missing:
                drift.append(f"live {h}: declared model missing: {m}")
            if extras and policy == "strict":
                drift.append(f"live {h}: undeclared extras: {extras}")

    for d in drift:
        print(f"OLLAMA-CATALOG DRIFT {d}")
    print(f"OLLAMA-CATALOG verdict={'drift' if drift else 'clean'}")
    return 1 if drift else 0


if __name__ == "__main__":
    sys.exit(main())

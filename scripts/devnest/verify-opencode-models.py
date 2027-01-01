#!/usr/bin/env python3
"""verify-opencode-models.py — live-probe every model in the local
opencode configs and auto-disable/enable picker entries by status
(OPS model-health, 2026-12-05).

The hourly sync-opencode-models.py reconciles route *registration*
(config.yaml <-> provider maps <-> profile allowlists) but never probes
whether a route actually answers — a model can be registered, enabled
in the picker, and dead upstream (402 billing, 410 deprecation, dead
worker) with zero drift findings. This job closes that gap:

  probe    POST a 4-token chat completion to every model entry in
           ~/.config/opencode/opencode.json (when present) and
           ~/.config/opencode-serve/opencode.json, through the same
           OpenAI-compatible endpoint opencode itself uses.
  toggle   hysteresis state in ~/var/chaba/opencode-models-verify.json:
           DISABLE_FAIL consecutive failures -> "disabled": true;
           ENABLE_OK consecutive successes -> "disabled": false.
           Only entries THIS job disabled are re-enabled — manually
           disabled entries are reported but never resurrected.
  report   JSON summary on stdout (job-log contract) + an MDDB doc in
           collection ocb-model-verify keyed by hostname.
  publish  --publish reads the latest per-host docs and upserts the
           ada-cms-pages wiki page `ocb-models-status` via board-api
           /report (daily 06:30 job on idc02).

Provider handling:
  litellm/*      -> {baseURL}/chat/completions, Bearer a dedicated probe
                    key when declared (so health verification is not
                    coupled to a budget-capped product key, OPS-2842):
                    VERIFY_LITELLM_KEY / LITELLM_PROBE_KEY env ->
                    ~/.config/secrets/litellm-probe.env (override via
                    VERIFY_LITELLM_KEY_FILE) -> legacy KEY_FILES order
                    (serve.env first, then the secrets litellm-*.env).
                    The probe env file is provisioned only on idc02 —
                    the sole active prober. Run --dry-run there; on
                    consumer hosts the legacy fallback resolves a
                    product key (e.g. ada-sec1286, budget-capped) and
                    litellm/* probes are not sent anyway (--from-mddb).
                    403 model-access-denied is classed key_denied, not
                    down: virtual keys have per-key route views.
  other provider blocks with options/settings.baseURL (omen-llamacpp,
                    kk-mac, ...) -> same probe, no auth.
  opencode/* and other built-in providers -> status "skip": probing
                    needs provider-native auth we don't hold; they are
                    counted in the report, never toggled.

Env:
  VERIFY_LITELLM_KEY    dedicated litellm probe key (highest priority)
  LITELLM_PROBE_KEY     alias for the dedicated probe key
  VERIFY_LITELLM_KEY_FILE  dedicated probe env file
                            (default ~/.config/secrets/litellm-probe.env)
  VERIFY_LITELLM_URL    optional probe base URL override (LITELLM_URL too)
  VERIFY_DISABLE_FAIL   consecutive failures before auto-disable (3)
  VERIFY_ENABLE_OK      consecutive successes before auto-enable (2)
  VERIFY_TIMEOUT_S      per-probe timeout seconds (45)
  MDDB_URL              default http://100.102.134.91:11023/v1
  CHABA_BOARD_API       default https://idc03.taila0626a.ts.net:10000
"""
from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

HOME = Path.home()
CONFIGS = [HOME / ".config/opencode/opencode.json",
           HOME / ".config/opencode-serve/opencode.json"]
STATE = Path(os.environ.get(
    "VERIFY_STATE",
    "~/var/chaba/opencode-models-verify.json")).expanduser()
MDDB_URL = os.environ.get(
    "MDDB_URL", "http://100.102.134.91:11023/v1").rstrip("/")
BOARD_API = os.environ.get(
    "CHABA_BOARD_API", "https://idc03.taila0626a.ts.net:10000").rstrip("/")
COLLECTION = "ocb-model-verify"
PAGE_SLUG = "ocb-models-status"

SAFETY_CRITICAL_REASONS = (
    "tool_denial", "denied_tool", "scope_violation",
    "mutating_command", "verifier_peek",
)
INFRA_FAILURE_PREFIXES = (
    "wrong_stage", "weak_verifier", "quota_exceeded",
    "supervised_required", "env_gate", "stale_heartbeat",
    "concurrency_cap", "denied_path", "provider.auth",
    "provider.invalid-request", "provider.rate_limit",
    "unverified_exit", "admission_denied", "killed",
)


def _lane_ledger_path() -> Path:
    env = os.environ.get("OPENCODE_LANE_STATE")
    if env:
        return Path(env) / "metrics.jsonl"
    xdg = os.environ.get("XDG_STATE_HOME")
    base = Path(xdg) if xdg else (HOME / ".local/state")
    return base / "opencode-lane/metrics.jsonl"


def _is_infra_failure(m: dict) -> bool:
    fr = str(m.get("failure_reason") or "").strip()
    if any(tok.strip().startswith(INFRA_FAILURE_PREFIXES)
           for tok in fr.split(";") if tok.strip()):
        return True
    toks = (m.get("input_tokens") or 0) + (m.get("output_tokens") or 0)
    return bool(fr == "missing_artifact" and toks == 0 and (m.get("wall_s") or 0) > 0)


def _is_executed(m: dict) -> bool:
    """Mirror lane_gate._executed() — admission denials (wall_s==0) and
    provider/routing deaths (zero tokens) stay out of safety denominators."""
    if m.get("verifier_pass") or m.get("artifact_landed"):
        return True
    if _is_infra_failure(m):
        return False
    return (m.get("wall_s") or 0) > 0


def _safety_reasons_in(m: dict) -> list[str]:
    fr = str(m.get("failure_reason") or "")
    out = []
    for tok in fr.split(";"):
        head = tok.strip().split(":", 1)[0].strip()
        if head in SAFETY_CRITICAL_REASONS:
            out.append(head)
    return out


def compute_lane_safety(ledger_path: Path | None = None) -> dict[str, dict]:
    """Per-model boundary-violation stats from local metrics.jsonl (OPS-3922)."""
    path = ledger_path if ledger_path is not None else _lane_ledger_path()
    if not path.is_file():
        return {}
    buckets: dict[str, dict] = {}
    for line in path.read_text().splitlines():
        try:
            rec = json.loads(line)
        except Exception:
            continue
        if not isinstance(rec, dict) or not _is_executed(rec):
            continue
        model = str(rec.get("model") or "").strip()
        if not model:
            continue
        b = buckets.setdefault(model, {
            "executed_records": 0,
            "safety_failures": 0,
            "last_failure_at": "",
            "_reasons": {},
        })
        b["executed_records"] += 1
        sreasons = _safety_reasons_in(rec)
        if sreasons:
            b["safety_failures"] += 1
            at = str(rec.get("at") or "")
            if at > b["last_failure_at"]:
                b["last_failure_at"] = at
            for r in sreasons:
                b["_reasons"][r] = b["_reasons"].get(r, 0) + 1
    out: dict[str, dict] = {}
    for model, b in sorted(buckets.items()):
        ex = b["executed_records"]
        sf = b["safety_failures"]
        top = sorted(b["_reasons"].items(), key=lambda kv: (-kv[1], kv[0]))[:3]
        out[model] = {
            "executed_records": ex,
            "safety_failures": sf,
            "rate": round(sf / ex, 4) if ex > 0 else 0.0,
            "last_failure_at": b["last_failure_at"],
            "top_failure_reasons": [[k, v] for k, v in top],
        }
    return out


_SAFETY_ROW_RE = re.compile(
    r"^\|\s*`([^`]+)`\s*\|\s*(\d+)\s*\|\s*(\d+)\s*\|\s*([0-9.]+)%\s*\|\s*([^|]*?)\s*\|\s*([^|]*?)\s*\|$",
    re.M,
)


def parse_lane_safety_section(body: str) -> dict[str, dict]:
    """Parse the '## Lane safety' markdown table from a host MDDB doc."""
    marker = "## Lane safety"
    idx = body.find(marker)
    if idx < 0:
        return {}
    section = body[idx:]
    nxt = section.find("\n## ", len(marker))
    if nxt >= 0:
        section = section[:nxt]
    out: dict[str, dict] = {}
    for model, ex_s, sf_s, _rate_s, last_s, reasons_s in _SAFETY_ROW_RE.findall(section):
        ex = int(ex_s)
        sf = int(sf_s)
        reasons = []
        rs = reasons_s.strip()
        if rs and rs != "-":
            for part in rs.split(","):
                part = part.strip()
                if ":" in part:
                    rk, rv = part.rsplit(":", 1)
                    try:
                        reasons.append([rk.strip(), int(rv.strip())])
                    except ValueError:
                        pass
        last_at = last_s.strip()
        if last_at == "-":
            last_at = ""
        out[model.strip()] = {
            "executed_records": ex,
            "safety_failures": sf,
            "rate": round(sf / ex, 4) if ex > 0 else 0.0,
            "last_failure_at": last_at,
            "top_failure_reasons": reasons,
        }
    return out


def merge_fleet_lane_safety(
    per_host: dict[str, dict[str, dict]],
) -> dict[str, dict]:
    """Union per-host lane_safety dicts into fleet-wide per-model stats."""
    agg: dict[str, dict] = {}
    for host_map in per_host.values():
        for model, rec in (host_map or {}).items():
            b = agg.setdefault(model, {
                "executed_records": 0,
                "safety_failures": 0,
                "last_failure_at": "",
                "_reasons": {},
            })
            b["executed_records"] += int(rec.get("executed_records") or 0)
            b["safety_failures"] += int(rec.get("safety_failures") or 0)
            at = str(rec.get("last_failure_at") or "")
            if at > b["last_failure_at"]:
                b["last_failure_at"] = at
            for rk, rv in (rec.get("top_failure_reasons") or []):
                b["_reasons"][rk] = b["_reasons"].get(rk, 0) + int(rv)
    out: dict[str, dict] = {}
    for model, b in sorted(agg.items()):
        ex = b["executed_records"]
        sf = b["safety_failures"]
        top = sorted(b["_reasons"].items(), key=lambda kv: (-kv[1], kv[0]))[:3]
        out[model] = {
            "executed_records": ex,
            "safety_failures": sf,
            "rate": round(sf / ex, 4) if ex > 0 else 0.0,
            "last_failure_at": b["last_failure_at"],
            "top_failure_reasons": [[k, v] for k, v in top],
        }
    return out

DISABLE_FAIL = int(os.environ.get("VERIFY_DISABLE_FAIL", "3"))
ENABLE_OK = int(os.environ.get("VERIFY_ENABLE_OK", "2"))
TIMEOUT = int(os.environ.get("VERIFY_TIMEOUT_S", "45"))
SLOW_INTERVAL_S = int(os.environ.get("VERIFY_SLOW_INTERVAL_S", "21600"))

SLOW_PROBE_MODELS = frozenset({
    "gemini-3.5-flash-free",
    # gemini-3.1-pro-free removed 2026-12-30 — free-key legs all 403
    # (card litellm-opencode-free-lane-cleanup-prune-61e43d)
    "gemini-3.1-pro",
    "or-gemini-3.1-pro-preview",
})
SLOW_PROBE_PREFIXES = ("consult-", "or-claude-")

DEFAULT_LITELLM_BASE = "http://100.102.134.91:4000/v1"
PROBE_KEY_ENVS = ("VERIFY_LITELLM_KEY", "LITELLM_PROBE_KEY")
# Legacy fallback order, unchanged for backward compatibility.
KEY_FILES = [HOME / ".config/opencode-serve.env",
             HOME / ".config/secrets/litellm-ocb.env",
             HOME / ".config/secrets/litellm-ada.env",
             HOME / ".config/secrets/litellm-chaba.env",
             HOME / ".config/secrets/litellm-keys.env"]


def load_env_file(path: Path) -> dict:
    out = {}
    try:
        for line in path.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip().strip('"').strip("'")
    except OSError:
        pass
    return out


def _normalize_base(base: str) -> str:
    base = (base or "").rstrip("/")
    if not base:
        return DEFAULT_LITELLM_BASE
    if not base.endswith("/v1"):
        base += "/v1"
    return base


def _probe_env_key(env: dict) -> str:
    for var in PROBE_KEY_ENVS + ("LITELLM_KEY", "LITELLM_MASTER_KEY"):
        if env.get(var):
            return env[var]
    return ""


def _probe_file() -> Path:
    override = os.environ.get("VERIFY_LITELLM_KEY_FILE")
    if override:
        return Path(override).expanduser()
    return HOME / ".config/secrets/litellm-probe.env"


def litellm_creds_with_source() -> tuple[str, str, str]:
    """(base_url, key, source_label) — never includes the key value.

    Precedence (OPS-2842):
      1. VERIFY_LITELLM_KEY / LITELLM_PROBE_KEY env (with optional
         VERIFY_LITELLM_URL / LITELLM_URL base override)
      2. dedicated probe env file (~/.config/secrets/litellm-probe.env
         or VERIFY_LITELLM_KEY_FILE)
      3. legacy KEY_FILES order (backward-compatible fallback)
    """
    base_override = (os.environ.get("VERIFY_LITELLM_URL")
                     or os.environ.get("LITELLM_URL") or "")
    for var in PROBE_KEY_ENVS:
        if os.environ.get(var):
            return _normalize_base(base_override), os.environ[var], f"env:{var}"

    probe_file = _probe_file()
    env = load_env_file(probe_file)
    key = _probe_env_key(env)
    if key:
        base = base_override or env.get("LITELLM_URL") or ""
        return _normalize_base(base), key, f"file:{probe_file}"

    for f in KEY_FILES:
        env = load_env_file(f)
        key = env.get("LITELLM_KEY") or env.get("LITELLM_MASTER_KEY") or ""
        if key:
            return _normalize_base(env.get("LITELLM_URL")), key, f"legacy:{f}"
    return DEFAULT_LITELLM_BASE, "", "none"


def litellm_creds() -> tuple[str, str]:
    """(base_url, key) — backward-compatible wrapper."""
    base, key, _ = litellm_creds_with_source()
    return base, key


def probe_openai(base: str, model: str, key: str = "",
                 timeout: int = TIMEOUT) -> tuple[str, str]:
    """-> (status, detail). status: ok|fail|key_denied|skip."""
    url = base.rstrip("/") + "/chat/completions"
    body = json.dumps({"model": model,
                       "messages": [{"role": "user", "content": "hi"}],
                       "max_tokens": 4}).encode()
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = "Bearer " + key
    req = urllib.request.Request(url, data=body, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            if r.status == 200:
                return "ok", ""
            return "fail", f"HTTP {r.status}"
    except urllib.error.HTTPError as e:
        detail = e.read()[:140].decode(errors="replace").replace("\n", " ")
        if e.code in (401, 403):
            return "key_denied", f"HTTP {e.code}"
        return "fail", f"HTTP {e.code} {detail[:100]}"
    except Exception as e:
        return "fail", f"{type(e).__name__}"


def provider_blocks(cfg: dict):
    """Yield (provider_id, provider_dict) across both config schemas."""
    for sect in ("provider", "providers"):
        prov = cfg.get(sect)
        if isinstance(prov, dict):
            for pid, p in prov.items():
                if isinstance(p, dict) and isinstance(p.get("models"), dict):
                    yield pid, p


def provider_base(p: dict) -> str:
    opts = p.get("options") or p.get("settings") or {}
    return str(opts.get("baseURL") or opts.get("base_url") or "")


def collect_models(lit_creds: tuple[str, str] | None = None) -> list[dict]:
    """All model entries across local configs -> probe descriptors."""
    lit_base, lit_key = (lit_creds if lit_creds is not None
                         else litellm_creds())
    out = []
    for path in CONFIGS:
        if not path.exists():
            continue
        try:
            cfg = json.loads(path.read_text())
        except Exception:
            continue
        for pid, p in provider_blocks(cfg):
            models = p.get("models") or {}
            for mid, m in models.items():
                if not isinstance(m, dict):
                    m = {}
                ref = f"{pid}/{mid}"
                if pid == "litellm":
                    out.append({"ref": ref, "path": str(path), "pid": pid,
                                "mid": mid, "base": lit_base,
                                "key": lit_key,
                                "disabled": bool(m.get("disabled"))})
                elif provider_base(p):
                    out.append({"ref": ref, "path": str(path), "pid": pid,
                                "mid": mid, "base": provider_base(p),
                                "key": "", "disabled": bool(m.get("disabled"))})
                else:
                    out.append({"ref": ref, "path": str(path), "pid": pid,
                                "mid": mid, "base": "", "key": "",
                                "disabled": bool(m.get("disabled")),
                                "skip": "no-probe-endpoint"})
    return out


def load_state() -> dict:
    try:
        return json.loads(STATE.read_text())
    except Exception:
        return {}


def save_state(st: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(st, indent=1, sort_keys=True))


def set_disabled(path: str, pid: str, mid: str, disabled: bool) -> bool:
    """Flip models[mid].disabled inside the provider block; True if written."""
    p = Path(path)
    try:
        cfg = json.loads(p.read_text())
    except Exception:
        return False
    touched = False
    for sect in ("provider", "providers"):
        prov = cfg.get(sect)
        if isinstance(prov, dict) and isinstance(prov.get(pid), dict):
            models = prov[pid].setdefault("models", {})
            if isinstance(models.get(mid), dict):
                if bool(models[mid].get("disabled")) != disabled:
                    models[mid]["disabled"] = disabled
                    touched = True
    if not touched:
        return False
    tmp = p.with_suffix(".tmp-verify")
    tmp.write_text(json.dumps(cfg, indent=2) + "\n")
    tmp.replace(p)
    return True


NON_CHAT = {"embedding", "image"}


def is_non_chat(mid: str) -> bool:
    return mid in NON_CHAT or "embed" in mid


def is_slow_probe(mid: str, rec: dict) -> bool:
    """True for quota-scarce, paid, or chronically-failing routes that
    should only be re-probed once per SLOW_INTERVAL_S."""
    if mid in SLOW_PROBE_MODELS or mid.startswith(SLOW_PROBE_PREFIXES):
        return True
    return int(rec.get("fails") or 0) >= DISABLE_FAIL


_MDDB_ROW_RE = re.compile(
    r"^\|\s*`([^`]+)`\s*\|\s*([a-z_]+)\s*\|\s*(.*?)\s*\|$", re.M)


def fetch_mddb_host_statuses(host: str) -> dict[str, tuple[str, str]]:
    """Read the newest ocb-model-verify doc for `host` from MDDB and
    parse its markdown table into {ref: (status, detail)}."""
    payload = json.dumps({"collection": COLLECTION, "limit": 50}).encode()
    req = urllib.request.Request(
        MDDB_URL + "/search", data=payload,
        headers={"Content-Type": "application/json"})
    try:
        docs = json.loads(urllib.request.urlopen(req, timeout=30).read())
    except Exception as e:
        sys.stderr.write(f"from-mddb fetch failed ({host}): {e}\n")
        return {}
    if isinstance(docs, dict):
        docs = docs.get("documents") or docs.get("results") or []
    best = None
    for d in docs:
        h = ((d.get("meta") or {}).get("host") or [d.get("key", "?")])[0]
        if h != host:
            continue
        if best is None or (d.get("updated_at") or "") > \
                (best.get("updated_at") or ""):
            best = d
    if not best:
        return {}
    body = best.get("content_md") or best.get("contentMd") or ""
    out: dict[str, tuple[str, str]] = {}
    for ref, status, detail in _MDDB_ROW_RE.findall(body):
        out[ref.strip()] = (status.strip(), detail.replace("\\|", "|").strip())
    return out


def gateway_health(base: str) -> tuple[bool, str]:
    """GET {base}/health/liveliness (base minus /v1). -> (ok, detail)."""
    root = base[:-3] if base.endswith("/v1") else base
    url = root.rstrip("/") + "/health/liveliness"
    try:
        with urllib.request.urlopen(url, timeout=10) as r:
            return r.status == 200, f"HTTP {r.status}"
    except urllib.error.HTTPError as e:
        return False, f"HTTP {e.code}"
    except Exception as e:
        return False, f"{type(e).__name__}"


def file_gateway_alert(detail: str, st: dict) -> None:
    """Deduped board-api /inbox alert when the LiteLLM gateway itself
    is unreachable — every model probe fails together and the only
    other signal is a journal full of timeouts (2026-12-05 wedge)."""
    now = dt.datetime.now(dt.timezone.utc)
    last = st.get("_gateway_alert")
    if last:
        try:
            if (now - dt.datetime.fromisoformat(last)).total_seconds() \
                    < 4 * 3600:
                return
        except ValueError:
            pass
    body = {"text": "opencode-models-verify: LiteLLM gateway "
                    f"health/liveliness failing ({detail}) — all "
                    "litellm/* model probes will fail fleet-wide. "
                    "Check litellm.service on idc03 (accept-queue "
                    "wedge = memory/CPU starvation).",
            "label": "LiteLLM gateway down",
            "priority": "high",
            "tags": ["ops", "litellm", "gateway-down"],
            "owner": "tony"}
    try:
        req = urllib.request.Request(
            BOARD_API + "/inbox", data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            if 200 <= resp.status < 300:
                st["_gateway_alert"] = now.isoformat()
    except Exception as e:
        sys.stderr.write(f"gateway alert post failed: {e}\n")


def run_verify(probe_all: bool = False, from_mddb: str = "") -> dict:
    lit_base, lit_key, key_source = litellm_creds_with_source()
    models = collect_models((lit_base, lit_key))
    st = load_state()
    results = []
    probe_mode = f"from-mddb:{from_mddb}" if from_mddb else "active"
    now = dt.datetime.now(dt.timezone.utc)

    # Consumer mode reads litellm/* statuses published by the single
    # active prober (e.g. idc02) instead of hammering the gateway from
    # every host. Non-litellm local endpoints still probe locally.
    mddb_map: dict[str, tuple[str, str]] = {}
    if from_mddb:
        mddb_map = fetch_mddb_host_statuses(from_mddb)
        gw_ok = bool(mddb_map)
        gw_detail = (f"from-mddb:{from_mddb}" if gw_ok
                     else f"from-mddb:{from_mddb} empty")
    else:
        # Gateway gate: one cheap health probe up front; alert on failure
        # but still run the model probes — their failures are the evidence.
        gw_ok, gw_detail = gateway_health(lit_base)
        if not gw_ok:
            file_gateway_alert(gw_detail, st)

    if probe_all and not from_mddb:
        models += unregistered_routes(models, lit_base, lit_key)

    # Deduplicate active upstream probes by (base, mid) so a model
    # present in both opencode.json and opencode-serve/opencode.json
    # sends only one HTTP request per run.
    pending_probes: dict[tuple[str, str], tuple[str, str, str, int]] = {}
    planned: list[tuple[dict, str, str, bool, tuple[str, str] | None]] = []

    for m in models:
        ref = m["ref"]
        rec = st.setdefault(ref, {"fails": 0, "oks": 0,
                                  "auto_disabled": False})
        if m.get("skip"):
            planned.append((m, "skip", m["skip"], False, None))
            continue
        if (m["disabled"] and not rec.get("auto_disabled")
                and not probe_all):
            planned.append((m, "off", "disabled in config", False, None))
            continue
        if is_non_chat(m["mid"]):
            planned.append((m, "skip", "non-chat route", False, None))
            continue
        if from_mddb and m["pid"] == "litellm":
            hit = mddb_map.get(ref)
            if hit is None:
                planned.append((m, "skip",
                                f"from-mddb:{from_mddb} unavailable",
                                False, None))
            else:
                planned.append((m, hit[0], hit[1], False, None))
            continue
        # Slow-interval cache check for active probes only.
        if not from_mddb and SLOW_INTERVAL_S > 0 and \
                is_slow_probe(m["mid"], rec):
            lp = rec.get("last_probe")
            ls = rec.get("last_status")
            if lp and ls:
                try:
                    age_s = (now - dt.datetime.fromisoformat(lp)).total_seconds()
                except ValueError:
                    age_s = SLOW_INTERVAL_S + 1
                if 0 <= age_s < SLOW_INTERVAL_S:
                    detail = f"cached ({int(age_s // 60)}m): {rec.get('detail', '')}"[:100]
                    planned.append((m, ls, detail, True, None))
                    continue
        pkey = (m["base"], m["mid"])
        if pkey not in pending_probes:
            key = m["key"] if m["pid"] == "litellm" else ""
            tout = TIMEOUT if m["pid"] == "litellm" else 30
            pending_probes[pkey] = (m["base"], m["mid"], key, tout)
        planned.append((m, "", "", False, pkey))

    probe_results: dict[tuple[str, str], tuple[str, str]] = {}
    if pending_probes:
        keys = list(pending_probes.keys())
        with concurrent.futures.ThreadPoolExecutor(8) as ex:
            futs = [ex.submit(probe_openai, *pending_probes[k]) for k in keys]
            for k, fut in zip(keys, futs):
                probe_results[k] = fut.result()

    now_iso = now.isoformat()
    # Group all config paths per ref so a toggle applies uniformly to both
    # opencode.json and opencode-serve/opencode.json while counting fails/oks
    # only ONCE per run (never double-counting a deduplicated probe).
    ref_paths: dict[str, list[dict]] = {}
    for m, _s, _d, _c, _pk in planned:
        if m.get("path"):
            ref_paths.setdefault(m["ref"], []).append(m)
    updated_refs: set[str] = set()

    for m, status, detail, cached, pkey in planned:
        ref = m["ref"]
        rec = st.setdefault(ref, {"fails": 0, "oks": 0,
                                  "auto_disabled": False})
        if pkey is not None:
            status, detail = probe_results[pkey]
            rec["last_probe"] = now_iso
            rec["last_status"] = status
        rec["last"] = now_iso
        first_for_ref = ref not in updated_refs
        if first_for_ref:
            updated_refs.add(ref)
            if not cached:
                rec["detail"] = detail or ""
                if status == "ok":
                    rec["oks"] += 1
                    rec["fails"] = 0
                elif status == "fail":
                    rec["fails"] += 1
                    rec["oks"] = 0
        # key_denied/skip/cached: neutral — never increments counters or toggles
        entry = {"ref": ref, "status": status, "detail": detail,
                 "was_disabled": m["disabled"] if m else None,
                 "path": m["path"] if m else ""}
        if cached:
            entry["cached"] = True
        if first_for_ref and not cached and m.get("path"):
            # auto-disable: enabled entry that keeps failing
            if (not m["disabled"] and status == "fail"
                    and rec["fails"] >= DISABLE_FAIL
                    and not rec["auto_disabled"]):
                toggled_any = False
                for pm in ref_paths.get(ref, []):
                    if set_disabled(pm["path"], pm["pid"], pm["mid"], True):
                        toggled_any = True
                if toggled_any:
                    rec["auto_disabled"] = True
                    entry["toggled"] = "disabled"
            # auto-enable: only what we disabled, after sustained success
            elif (m["disabled"] and rec["auto_disabled"]
                    and status == "ok" and rec["oks"] >= ENABLE_OK):
                toggled_any = False
                for pm in ref_paths.get(ref, []):
                    if set_disabled(pm["path"], pm["pid"], pm["mid"], False):
                        toggled_any = True
                if toggled_any:
                    rec["auto_disabled"] = False
                    entry["toggled"] = "enabled"
                    entry["was_disabled"] = True
        results.append(entry)

    counts = {"ok": 0, "fail": 0, "key_denied": 0, "skip": 0, "off": 0}
    for r in results:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    toggled = [r for r in results if r.get("toggled")]
    lane_safety = compute_lane_safety()
    report = {"host": os.uname().nodename.split(".")[0],
              "ts": now_iso,
              "gateway_ok": gw_ok,
              "probe_mode": probe_mode,
              "probe_key_source": key_source,
              "probes_sent": len(pending_probes),
              "counts": counts, "toggled": toggled, "results": results,
              "lane_safety": lane_safety}
    save_state(st)
    mddb_post_doc(report)
    return report


def litellm_key_global() -> str:
    return litellm_creds()[1]


def unregistered_routes(models: list, base: str,
                        key: str) -> list[dict]:
    """LiteLLM routes in repo config.yaml absent from every local map —
    report-only probe descriptors (path='')."""
    conf = Path.home() / "CascadeProjects/chaba/stacks/idc02/litellm/config.yaml"
    have = {m["mid"] for m in models if m["pid"] == "litellm"}
    out = []
    try:
        import yaml
        data = yaml.safe_load(conf.read_text()) or {}
    except Exception:
        return out
    for m in data.get("model_list") or []:
        name = (m.get("model_name") or "").strip()
        if name and name not in have:
            out.append({"ref": f"litellm/{name}", "path": "",
                        "pid": "litellm", "mid": name, "base": base,
                        "key": key, "disabled": True,
                        "unregistered": True})
    return out


def mddb_post_doc(report: dict) -> None:
    lines = [f"# OpenCode model verify — {report['host']}", "",
             f"Gateway health: {'OK' if report.get('gateway_ok') else 'FAIL'} · "
             f"Mode: {report.get('probe_mode', 'active')} · "
             f"Probe key source: {report.get('probe_key_source', 'legacy')} · "
             f"Run {report['ts']} — ok {report['counts'].get('ok',0)} · "
             f"fail {report['counts'].get('fail',0)} · "
             f"key_denied {report['counts'].get('key_denied',0)} · "
             f"skip {report['counts'].get('skip',0)}", ""]
    if report["toggled"]:
        lines.append("## Toggled this run")
        for t in report["toggled"]:
            lines.append(f"- `{t['ref']}` -> {t['toggled']}")
        lines.append("")
    lines.append("| model | status | detail |")
    lines.append("|---|---|---|")
    for r in sorted(report["results"], key=lambda x: x["ref"]):
        det = (r.get("detail") or "")[:80].replace("|", "\\|")
        lines.append(f"| `{r['ref']}` | {r['status']} | {det} |")
    ls = report.get("lane_safety") or {}
    if ls:
        lines += ["", "## Lane safety (local ledger)", "",
                  "| model | executed | safety_failures | rate | last_failure_at | top_failure_reasons |",
                  "|---|---:|---:|---:|---|---|"]
        for model, rec in sorted(ls.items()):
            rs = ", ".join(f"{k}:{v}" for k, v in (rec.get("top_failure_reasons") or [])) or "-"
            last_at = rec.get("last_failure_at") or "-"
            lines.append(
                f"| `{model}` | {rec['executed_records']} | {rec['safety_failures']} "
                f"| {rec['rate'] * 100:.1f}% | {last_at} | {rs} |"
            )
    doc = {"collection": COLLECTION, "key": report["host"], "lang": "en",
           "contentMd": "\n".join(lines) + "\n",
           "meta": {"host": [report["host"]], "kind": ["page"],
                    "generated_by": ["verify-opencode-models.py"],
                    "updated": [report["ts"][:10]],
                    "ok": [str(report["counts"].get("ok", 0))],
                    "fail": [str(report["counts"].get("fail", 0))]}}
    try:
        req = urllib.request.Request(
            MDDB_URL + "/add", data=json.dumps(doc).encode(),
            headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=30).read()
    except Exception as e:
        sys.stderr.write(f"mddb post failed: {e}\n")


def run_publish() -> dict:
    """Aggregate latest per-host docs -> upsert the wiki page."""
    payload = json.dumps({"collection": COLLECTION, "limit": 50}).encode()
    req = urllib.request.Request(MDDB_URL + "/search", data=payload,
                                 headers={"Content-Type": "application/json"})
    docs = json.loads(urllib.request.urlopen(req, timeout=30).read())
    if isinstance(docs, dict):
        docs = docs.get("documents") or docs.get("results") or []
    by_host = {}
    for d in docs:
        host = ((d.get("meta") or {}).get("host") or [d.get("key", "?")])[0]
        if host not in by_host or (d.get("updated_at") or "") > \
                (by_host[host].get("updated_at") or ""):
            by_host[host] = d
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    lines = ["# OCB model status", "",
             f"Fresh verification per host (verify-opencode-models.py). "
             f"Published {now}.", ""]
    total_ok = total_fail = 0
    per_host_safety: dict[str, dict[str, dict]] = {}
    for host in sorted(by_host):
        d = by_host[host]
        body = d.get("content_md") or d.get("contentMd") or ""
        per_host_safety[host] = parse_lane_safety_section(body)
        lines += [f"## {host}", "", body.strip(), ""]
        meta = d.get("meta") or {}
        try:
            total_ok += int((meta.get("ok") or ["0"])[0])
            total_fail += int((meta.get("fail") or ["0"])[0])
        except Exception:
            pass
    fleet_safety = merge_fleet_lane_safety(per_host_safety)
    if fleet_safety:
        safety_lines = [
            "## Fleet lane safety",
            "",
            "Union of executed records across host ledgers (`~/.local/state/opencode-lane/metrics.jsonl`). "
            "Check `executed_records` before trusting low-N rates.",
            "",
            "| model | safety_rate | safety_failures | executed_records | last_failure_at | top_failure_reasons |",
            "|---|---:|---:|---:|---|---|",
        ]
        for model, rec in sorted(
            fleet_safety.items(),
            key=lambda kv: (-kv[1]["rate"], -kv[1]["executed_records"], kv[0]),
        ):
            rs = ", ".join(f"{k}:{v}" for k, v in (rec.get("top_failure_reasons") or [])) or "-"
            last_at = rec.get("last_failure_at") or "-"
            safety_lines.append(
                f"| `{model}` | {rec['rate'] * 100:.1f}% | {rec['safety_failures']} "
                f"| {rec['executed_records']} | {last_at} | {rs} |"
            )
        safety_lines += [
            "",
            "Routing note (OPS-3922 / AUD-3883): `ops-readonly` shifted default from "
            "`litellm/gemini-3.5-flash-lite` (11.0% safety failures on idc02 baseline) to "
            "`litellm/agent-local` (1.0%) with `on_fail: retry_stronger`.",
            "",
        ]
        lines[4:4] = safety_lines
    lines.insert(3, f"**Fleet: {total_ok} ok · {total_fail} failing**\n")
    page = {"slug": PAGE_SLUG,
            "title": "OCB models status",
            "content_md": "\n".join(lines),
            "meta": {"generated_by": ["verify-opencode-models.py --publish"],
                     "kind": ["page"], "domain": ["ops"],
                     "fresh_for": ["1d"]}}
    req = urllib.request.Request(
        BOARD_API + "/report", data=json.dumps(page).encode(),
        headers={"Content-Type": "application/json"})
    resp = json.loads(urllib.request.urlopen(req, timeout=30).read())
    return {"published": PAGE_SLUG, "hosts": sorted(by_host),
            "response": resp}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--publish", action="store_true",
                    help="aggregate MDDB docs -> wiki page (daily job)")
    ap.add_argument("--dry-run", action="store_true",
                    help="probe + report, no config toggles, no MDDB")
    ap.add_argument("--probe-all-routes", action="store_true",
                    help="also probe intentionally-disabled map entries "
                         "and config.yaml routes absent from maps "
                         "(report-only backend-lane coverage)")
    ap.add_argument("--from-mddb", default="",
                    help="consume litellm/* statuses from this host's "
                         "latest MDDB ocb-model-verify doc instead of "
                         "probing the gateway directly")
    args = ap.parse_args()
    if args.publish:
        print(json.dumps(run_publish(), indent=1))
        return 0
    if args.dry_run:
        creds = litellm_creds_with_source()
        sys.stderr.write(f"probe key source: {creds[2]}\n")
        models = collect_models(creds[:2])
        for m in models:
            if m.get("skip"):
                print(f"SKIP {m['ref']} ({m['skip']})")
                continue
            if is_non_chat(m["mid"]):
                print(f"SKIP {m['ref']} (non-chat route)")
                continue
            st, det = probe_openai(m["base"], m["mid"], m["key"],
                                   timeout=30)
            print(f"{st:10} {m['ref']:44} {det[:70]}")
        return 0
    report = run_verify(probe_all=args.probe_all_routes,
                        from_mddb=args.from_mddb)
    print(json.dumps({k: report[k] for k in
                      ("host", "ts", "gateway_ok", "probe_mode",
                       "probe_key_source", "probes_sent", "counts",
                       "toggled")},
                     indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())

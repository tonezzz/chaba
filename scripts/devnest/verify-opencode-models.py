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

DISABLE_FAIL = int(os.environ.get("VERIFY_DISABLE_FAIL", "3"))
ENABLE_OK = int(os.environ.get("VERIFY_ENABLE_OK", "2"))
TIMEOUT = int(os.environ.get("VERIFY_TIMEOUT_S", "45"))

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


def run_verify(probe_all: bool = False) -> dict:
    lit_base, lit_key, key_source = litellm_creds_with_source()
    models = collect_models((lit_base, lit_key))
    st = load_state()
    results = []

    # Gateway gate: one cheap health probe up front; alert on failure
    # but still run the model probes — their failures are the evidence.
    gw_ok, gw_detail = gateway_health(lit_base)
    if not gw_ok:
        file_gateway_alert(gw_detail, st)

    def one(m):
        if m.get("skip"):
            return m["ref"], "skip", m["skip"], None
        # Intentionally-disabled entries (manual curation, internal
        # ada lanes like tool-call/consult-*/embedding that were never
        # picker models) are not probed — a bare "hi" chat call is
        # meaningless for them and the fail noise drowns real signal.
        # --probe-all-routes overrides for report-only backend-lane
        # coverage; toggling is still impossible for these entries.
        if (m["disabled"] and not st.get(m["ref"], {}).get("auto_disabled")
                and not probe_all):
            return m["ref"], "off", "disabled in config", m
        if is_non_chat(m["mid"]):
            return m["ref"], "skip", "non-chat route", m
        if m["pid"] == "litellm":
            status, detail = probe_openai(m["base"], m["mid"], m["key"])
        else:
            status, detail = probe_openai(m["base"], m["mid"], "",
                                          timeout=30)
        return m["ref"], status, detail, m

    with concurrent.futures.ThreadPoolExecutor(8) as ex:
        for ref, status, detail, m in ex.map(one, models):
            rec = st.setdefault(ref, {"fails": 0, "oks": 0,
                                      "auto_disabled": False})
            rec["last"] = dt.datetime.now(dt.timezone.utc).isoformat()
            rec["detail"] = detail or ""
            if status == "ok":
                rec["oks"] += 1
                rec["fails"] = 0
            elif status == "fail":
                rec["fails"] += 1
                rec["oks"] = 0
            # key_denied/skip: neutral — neither counts toward toggles
            entry = {"ref": ref, "status": status, "detail": detail,
                     "was_disabled": m["disabled"] if m else None,
                     "path": m["path"] if m else ""}
            # auto-disable: enabled entry that keeps failing
            if (m and not m["disabled"] and status == "fail"
                    and rec["fails"] >= DISABLE_FAIL
                    and not rec["auto_disabled"]):
                if set_disabled(m["path"], m["pid"], m["mid"], True):
                    rec["auto_disabled"] = True
                    entry["toggled"] = "disabled"
            # auto-enable: only what we disabled, after sustained success
            elif (m and m["disabled"] and rec["auto_disabled"]
                    and status == "ok" and rec["oks"] >= ENABLE_OK):
                if set_disabled(m["path"], m["pid"], m["mid"], False):
                    rec["auto_disabled"] = False
                    entry["toggled"] = "enabled"
                    entry["was_disabled"] = True
            results.append(entry)

    if probe_all:
        models += unregistered_routes(models, lit_base, lit_key)

    counts = {"ok": 0, "fail": 0, "key_denied": 0, "skip": 0, "off": 0}
    for r in results:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    toggled = [r for r in results if r.get("toggled")]
    report = {"host": os.uname().nodename.split(".")[0],
              "ts": dt.datetime.now(dt.timezone.utc).isoformat(),
              "gateway_ok": gw_ok,
              "probe_key_source": key_source,
              "counts": counts, "toggled": toggled, "results": results}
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
    for host in sorted(by_host):
        d = by_host[host]
        body = d.get("content_md") or d.get("contentMd") or ""
        lines += [f"## {host}", "", body.strip(), ""]
        meta = d.get("meta") or {}
        try:
            total_ok += int((meta.get("ok") or ["0"])[0])
            total_fail += int((meta.get("fail") or ["0"])[0])
        except Exception:
            pass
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
    report = run_verify(probe_all=args.probe_all_routes)
    print(json.dumps({k: report[k] for k in
                      ("host", "ts", "gateway_ok", "counts", "toggled")},
                     indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())

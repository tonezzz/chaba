#!/usr/bin/env python3
"""mcp-colab — Colab fleet control plane (OPS-0808).

Wraps the Drive-based nest-pack queue (ada-nest/packs) + the Colab tunnel
+ the LiteLLM gateway so agents/Ada/IDE can manage the free GPU lane
without poking Drive manually.

Tools:
  colab_pack_status    — list packs with claim/done state
  colab_session_status — managed-runtime registry + queue liveness
  colab_queue_start    — request queue start on one confirmed managed runtime
  colab_queue_request_status — read a queue-start request acknowledgement
  colab_pack_submit    — copy a local pack (pack.yml + inputs/) to Drive
  colab_pack_result    — read a pack's out/*.json results
  colab_tunnel_check   — probe the Colab tunnel (idc03 loopback / proxy alias)
  colab_model_probe    — 1-token chat through the LiteLLM gateway
  colab_ui             — Colab web-UI fallback lane via the AI Hub bridge
                          (navigate/capture/click/fill; see OPS-3161)

Env:
  GDRIVE_REMOTE   rclone remote+path for the nest root (default gdrive:ada-nest)
  COLAB_TUNNEL_PROBE  host:port to probe for the tunnel (default 100.102.134.91:4000
                      with a chat against the colab-qwen3 alias)
  LITELLM_KEY     gateway key (sourced from ~/.config/secrets/litellm-chaba.env
                  when not set)
"""
import json
import os
import shutil
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("mcp-colab")

NEST = os.environ.get("GDRIVE_REMOTE", "gdrive:ada-nest").rstrip("/")
PACKS = f"{NEST}/packs"
PROXY = os.environ.get("COLAB_PROXY", "http://100.102.134.91:4000/v1")
MODEL = os.environ.get("COLAB_MODEL", "colab-qwen3")

_SECRETS = Path.home() / ".config/secrets/litellm-chaba.env"


def _api_key() -> str:
    if os.environ.get("LITELLM_KEY"):
        return os.environ["LITELLM_KEY"]
    if _SECRETS.exists():
        for line in _SECRETS.read_text().splitlines():
            if line.startswith("LITELLM_KEY="):
                return line.split("=", 1)[1].strip()
    return ""


def _rclone(*args: str, timeout: int = 120) -> tuple[int, str]:
    r = subprocess.run(["rclone", *args], capture_output=True, text=True, timeout=timeout)
    return r.returncode, r.stdout if r.returncode == 0 else (r.stderr or r.stdout)


def _pack_dir(name: str) -> str:
    return f"{PACKS}/{name}"


def _runtime_records() -> tuple[list[dict], str]:
    """Read only runtime records written by our managed notebook preflight."""
    root = f"{NEST}/queue/runtime-sessions"
    rc, out = _rclone("lsf", root, "--files-only")
    if rc != 0:
        return [], out.strip() or "runtime registry unavailable"
    records = []
    for name in sorted(out.splitlines()):
        name = name.strip()
        if not name.endswith(".json"):
            continue
        rc, data = _rclone("cat", f"{root}/{name}")
        if rc != 0:
            records.append({"boot_id": name, "unparseable": True})
            continue
        try:
            records.append(json.loads(data))
        except Exception:
            records.append({"boot_id": name, "unparseable": True})
    return records, ""


# ---------------------------------------------------------------------------
# quota guard (2026-12-09, colab-lane-hardening)
#
# AI Pro Colab compute is a shared monthly allotment. The queue runner
# publishes the spend picture on Drive; this module reads it BEFORE a
# queue start consumes more:
#   queue/quota-status.json — month actuals + pending snapshot (runner)
#   queue/pack-costs.json   — per-unit est_s/gpu table (runner)
# A live pending recount (packs dirs minus done markers + manifest jobs)
# prices work submitted after the last runner start. Enforcement is OFF
# by default: COLAB_QUOTA_ENFORCE=1 + COLAB_MONTHLY_GPU_MIN=<minutes>
# turns the estimate into a refusal; override_quota=True bypasses once.
# ---------------------------------------------------------------------------

DEFAULT_EST_S = int(os.environ.get("COLAB_DEFAULT_EST_S", "1800"))


def _quota_status() -> dict:
    """queue/quota-status.json written by the live runner — {} on miss."""
    rc, out = _rclone("cat", f"{NEST}/queue/quota-status.json")
    if rc != 0:
        return {}
    try:
        d = json.loads(out)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _pack_costs() -> dict:
    """queue/pack-costs.json — {entries: {name: {kind,scope,est_s,gpu_gb}}}."""
    rc, out = _rclone("cat", f"{NEST}/queue/pack-costs.json")
    if rc != 0:
        return {}
    try:
        d = json.loads(out)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _pending_estimate(costs: dict) -> dict:
    """Live pending-cost recount: pack dirs minus done markers, plus
    manifest jobs (env scope re-runs every boot; work scope needs its
    queue/done marker absent). Prices units via pack-costs.json; units
    absent there (submitted after the last runner start) estimate at
    DEFAULT_EST_S and count as GPU spend — conservative."""
    entries = (costs.get("entries") or {})
    pend = []

    rc, markers = _rclone(
        "lsf", PACKS, "--files-only", "--max-depth", "2",
        "--include", "*/done", "--include", "*/pack.yml")
    done_packs, real_packs = set(), set()
    if rc == 0:
        for l in markers.splitlines():
            l = l.strip()
            if l.endswith("/done"):
                done_packs.add(l.rsplit("/", 1)[0])
            elif l.endswith("/pack.yml"):
                real_packs.add(l.rsplit("/", 1)[0])
    for n in sorted(real_packs - done_packs):
        e = entries.get(n) or {}
        pend.append({"name": n, "kind": "pack",
                     "est_s": int(e.get("est_s") or DEFAULT_EST_S),
                     "gpu": float(e.get("gpu_gb") or 0) > 0
                            or n not in entries})

    rc, job_dones = _rclone("lsf", f"{NEST}/queue/done", "--files-only")
    done_jobs = set()
    if rc == 0:
        done_jobs = {l.strip()[:-5] for l in job_dones.splitlines()
                     if l.strip().endswith(".done")}
    for n, e in sorted(entries.items()):
        if e.get("kind") != "job":
            continue
        if e.get("scope") == "env":
            pend.append({"name": n, "kind": "job", "est_s": int(
                e.get("est_s") or DEFAULT_EST_S),
                "gpu": float(e.get("gpu_gb") or 0) > 0})
        elif n not in done_jobs:
            pend.append({"name": n, "kind": "job", "est_s": int(
                e.get("est_s") or DEFAULT_EST_S),
                "gpu": float(e.get("gpu_gb") or 0) > 0})

    gpu_s = sum(p["est_s"] for p in pend if p["gpu"])
    vm_s = sum(p["est_s"] for p in pend)
    return {"units": len(pend), "gpu_min": round(gpu_s / 60, 1),
            "vm_min": round(vm_s / 60, 1),
            "names": [p["name"] for p in pend][:20]}


def _quota_line(st=None, pend=None) -> str:
    """One-line quota summary for tool responses. Pass st/pend already
    fetched to avoid duplicate Drive reads."""
    if st is None:
        st = _quota_status()
    if pend is None:
        pend = _pending_estimate(_pack_costs())
    month = st.get("month") or time.strftime("%Y-%m")
    actual = float(st.get("gpu_min_actual") or 0)
    events = int(st.get("events") or 0)
    budget = float(os.environ.get("COLAB_MONTHLY_GPU_MIN", "0") or 0)
    enforce = os.environ.get("COLAB_QUOTA_ENFORCE", "0") == "1"
    age = ""
    try:
        age = f", status {time.time() - float(st.get('ts') or 0):.0f}s old"
    except (TypeError, ValueError):
        pass
    b = (f"/budget {budget:.0f}" if budget > 0 else "/no budget set")
    e = "enforce" if enforce else "estimate-only"
    return (f"quota[{month}]: {actual:.1f} GPU-min actual ({events} events)"
            f" + {pend['gpu_min']:.1f} est pending across "
            f"{pend['units']} units{b} [{e}{age}]")


# ---------------------------------------------------------------------------
# tools
# ---------------------------------------------------------------------------


@mcp.tool()
def colab_pack_status() -> str:
    """List nest packs with claim/done/result state (read-only).
    A dir only counts as a pack when it contains pack.yml — stray report
    dirs under packs/ are listed separately instead of showing 'queued'.
    CLAIMED requires a non-empty claim/ dir (the dir can linger empty
    after a worker released its claim)."""
    rc, out = _rclone("lsf", PACKS, "--dirs-only")
    if rc != 0:
        return f"ERROR listing packs: {out.strip()}"
    names = [l.strip().strip("/") for l in out.splitlines() if l.strip()]
    lines, not_packs = [], []
    for n in sorted(names):
        # default lsf lists files AND dirs (dirs end "/"); --files-only would
        # hide claim/ and out/ so CLAIMED/OUT could never display.
        entries = _rclone("lsf", _pack_dir(n))[1].splitlines()
        entries = [e.strip() for e in entries]
        if "pack.yml" not in entries:
            not_packs.append(n)
            continue
        has_done = "done" in entries
        has_out = "out/" in entries
        claimed = False
        if "claim/" in entries:
            claims = _rclone("lsf", f"{_pack_dir(n)}/claim", "--files-only")[1]
            claimed = any(l.strip() for l in claims.splitlines())
        state = "DONE" if has_done else ("CLAIMED" if claimed else ("OUT" if has_out else "queued"))
        lines.append(f"{n:<28} {state}")
    if not_packs:
        lines.append("")
        lines.append("not packs (no pack.yml): " + ", ".join(not_packs))
    return "\n".join(lines) or "(no packs)"


@mcp.tool()
def colab_session_status() -> str:
    """Managed-runtime registry + queue liveness (read-only).

    Reports every record under queue/runtime-sessions/ (boot_id, GPU, RAM, record
    age) with fresh/stale marking, plus queue/heartbeat, queue/lease and
    queue/runner.id — the same state the console notebook's session guard
    reads. Cannot see uninstrumented Colab sessions; Google Runtime >
    Manage Sessions remains authoritative for those."""
    lines = []
    recs, registry_error = _runtime_records()
    now = time.time()
    hidden_stale = 0
    if recs:
        lines.append("managed runtimes (ttl 300s):")
        for r in recs:
            if r.get("unparseable"):
                lines.append(f"  {r['boot_id']}  UNPARSEABLE record")
                continue
            try:
                stamp = float(r.get("ts") or r.get("last_seen"))
                age = now - stamp
                # >24h records are dead-VM clutter — live runtimes GC
                # them via runtime_registry.gc_stale; collapse them here
                # so the listing stays readable until the sweep lands.
                if age > 86400:
                    hidden_stale += 1
                    continue
                mark = ("fresh" if age <= 300 else f"STALE {age/60:.0f}min")
            except (TypeError, ValueError):
                age = None
                mark = "age unknown"
            gpu = r.get("gpu") or "cpu"
            gpu_gb = r.get("gpu_gb")
            if isinstance(gpu, dict):
                gpu_gb = gpu_gb or (
                    float(gpu.get("memory_mib") or 0) / 1024)
                gpu = gpu.get("name") or "gpu"
            gpu_size = f"{float(gpu_gb):.1f}GB" if gpu_gb else "VRAM unknown"
            ram = f"{r['ram_gb']}GB" if r.get("ram_gb") is not None else "RAM unknown"
            drive = ("Drive mounted" if r.get("drive_mounted") else
                     "Drive not mounted" if r.get("drive_mounted") is False
                     else "Drive state unknown")
            runner = r.get("runner") or {}
            rbit = f" runner={runner.get('worker')}" if runner.get("worker") else ""
            lines.append(
                f"  {r.get('boot_id')}  {gpu} {gpu_size}, "
                f"{ram}, {drive}, {mark}{rbit}")
        if hidden_stale:
            lines.append(f"  … {hidden_stale} record(s) >24h old hidden "
                         "(live runtimes GC them via runtime_registry)")
    else:
        lines.append("managed runtimes: " + (
            f"unavailable ({registry_error})" if registry_error
            else "none registered"))
    # unified liveness: queue/lease carries {worker,epoch,ts,job,phase}
    # (ADA-0806); queue/heartbeat text is the pre-unification fallback.
    _, lease_raw = _rclone("cat", f"{NEST}/queue/lease")
    lease_ts = lease_job = lease_phase = None
    try:
        d = json.loads(lease_raw)
        lease_ts = float(d.get("ts") or 0) or None
        lease_job = d.get("job")
        lease_phase = d.get("phase")
    except Exception:
        pass
    if lease_ts is None or not lease_phase:
        _, hb = _rclone("cat", f"{NEST}/queue/heartbeat")
        parts = hb.split()
        if len(parts) >= 3:
            if lease_ts is None:
                try:
                    lease_ts = float(parts[0])
                except ValueError:
                    pass
            if not lease_phase:
                lease_job = " ".join(parts[1:-1])
                lease_phase = parts[-1]
    if lease_ts is not None:
        lines.append(
            f"queue liveness: {lease_job or '?'}/{lease_phase or '?'} "
            f"{now - lease_ts:.0f}s ago")
    else:
        lines.append("queue liveness: absent")
    _, rid = _rclone("cat", f"{NEST}/queue/runner.id")
    try:
        d = json.loads(rid)
        lines.append(f"runner.id: pid {d.get('pid')} boot "
                     f"{str(d.get('boot_id'))[:8]} {d.get('worker')}")
    except Exception:
        lines.append("runner.id: absent")
    try:
        lines.append(_quota_line())
    except Exception:
        pass
    return "\n".join(lines)


@mcp.tool()
def colab_queue_start(boot_id: str, confirm: bool,
                      override_quota: bool = False) -> str:
    """Request the shared queue to start on one already-running managed runtime.

    This does not create or stop a Colab runtime. The target runtime must have
    mounted Drive and run console cell 1; `confirm=True` is required because
    starting the queue consumes that runtime's compute quota and may write
    cache/artifact files to Drive.

    Every call reports the monthly quota estimate (actual GPU-minutes +
    pending pack/job cost) before the request is published. When
    COLAB_QUOTA_ENFORCE=1 and COLAB_MONTHLY_GPU_MIN is set on this server,
    a projection over budget is REFUSED unless override_quota=True.
    """
    if not confirm:
        return "REFUSED: set confirm=true only when you intend to start the shared queue."
    try:
        target = str(uuid.UUID(boot_id))
    except (ValueError, TypeError, AttributeError):
        return "ERROR: boot_id must be the full UUID printed by console cell 1."

    records, error = _runtime_records()
    if error:
        return f"ERROR reading managed runtime registry: {error}"
    now = time.time()
    runtime = next((r for r in records
                    if not r.get("unparseable")
                    and str(r.get("boot_id")) == target), None)
    if not runtime:
        return f"REFUSED: managed runtime {target[:8]} is not registered."
    if runtime.get("kind") != "managed-notebook":
        return f"REFUSED: runtime {target[:8]} is not a console-managed notebook."
    age = now - float(runtime.get("ts") or runtime.get("last_seen") or 0)
    ttl = float(os.environ.get("NEST_RUNTIME_TTL_S", "300"))
    if age > ttl:
        return f"REFUSED: runtime {target[:8]} is stale ({age:.0f}s; ttl {ttl:.0f}s)."
    if not runtime.get("drive_mounted"):
        return f"REFUSED: runtime {target[:8]} reports Drive not mounted."
    if not runtime.get("gpu") or float(runtime.get("gpu_gb") or 0) <= 0:
        return f"REFUSED: runtime {target[:8]} has no GPU."

    rc, runner_id = _rclone("cat", f"{NEST}/queue/runner.id")
    if rc == 0 and runner_id.strip():
        return ("REFUSED: queue/runner.id is present; inspect "
                "colab_session_status before launching another runner.")

    # unified liveness: queue/lease ts is the freshness signal (ADA-0806);
    # queue/heartbeat is the pre-unification fallback.
    rc, lease = _rclone("cat", f"{NEST}/queue/lease")
    liveness_age = float("inf")
    try:
        _lts = float(json.loads(lease).get("ts") or 0)
        if _lts:
            liveness_age = now - _lts
    except (TypeError, ValueError, json.JSONDecodeError):
        pass
    if liveness_age == float("inf"):
        rc, heartbeat = _rclone("cat", f"{NEST}/queue/heartbeat")
        try:
            liveness_age = now - float(heartbeat.split()[0])
        except (ValueError, IndexError):
            pass
    if liveness_age <= 90:
        return (f"REFUSED: queue liveness is fresh ({liveness_age:.0f}s); "
                "the shared queue appears to be running.")

    # quota gate — estimate BEFORE the request consumes the monthly
    # allotment. Enforcement is opt-in (COLAB_QUOTA_ENFORCE=1 +
    # COLAB_MONTHLY_GPU_MIN); estimate-only mode still reports the line.
    quota_note = ""
    try:
        st = _quota_status()
        pend = _pending_estimate(_pack_costs())
        actual = float(st.get("gpu_min_actual") or 0)
        projected = actual + pend["gpu_min"]
        budget = float(os.environ.get("COLAB_MONTHLY_GPU_MIN", "0") or 0)
        enforce = os.environ.get("COLAB_QUOTA_ENFORCE", "0") == "1"
        quota_note = f" | {_quota_line(st, pend)}"
        if (enforce and budget > 0 and projected > budget
                and not override_quota):
            return (f"REFUSED: quota projection {projected:.1f} GPU-min "
                    f"(actual {actual:.1f} + pending {pend['gpu_min']:.1f}) "
                    f"exceeds monthly budget {budget:.0f} GPU-min "
                    f"({pend['units']} units pending). Raise "
                    f"COLAB_MONTHLY_GPU_MIN, disarm packs, or pass "
                    f"override_quota=True to proceed anyway.")
    except Exception as e:
        quota_note = f" | quota estimate unavailable: {e}"

    request_id = uuid.uuid4().hex
    request = {
        "request_id": request_id,
        "command": "start_queue",
        "confirmed": True,
        "target_boot_id": target,
        "created_at": now,
    }
    for directory in (
            f"{NEST}/queue/control/requests",
            f"{NEST}/queue/control/acks"):
        rc, out = _rclone("mkdir", directory)
        if rc != 0:
            return f"ERROR preparing control queue: {out.strip()[:240]}"
    request_path = ""
    try:
        with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", suffix=".json", delete=False) as f:
            json.dump(request, f)
            f.write("\n")
            request_path = f.name
        remote = f"{NEST}/queue/control/requests/{request_id}.json"
        rc, out = _rclone("copyto", request_path, remote)
        if rc != 0:
            return f"ERROR publishing queue request: {out.strip()[:240]}"
    finally:
        if request_path:
            try:
                os.unlink(request_path)
            except OSError:
                pass

    ack_path = f"{NEST}/queue/control/acks/{request_id}.json"
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        rc, data = _rclone("cat", ack_path)
        if rc == 0 and data:
            try:
                ack = json.loads(data)
                status = ack.get("status", "unknown")
                message = str(ack.get("message") or "").strip()
                return (f"{status}: boot {target[:8]}, request {request_id}"
                        + (f" — {message}" if message else "")
                        + quota_note)
            except Exception:
                pass
        time.sleep(2)
    return (f"QUEUED: request {request_id} targets boot {target[:8]}, "
            "but no notebook watcher acknowledged it within 45s. "
            "Ensure cell 1 is active and check colab_session_status."
            + quota_note)


@mcp.tool()
def colab_queue_request_status(request_id: str) -> str:
    """Read status for a prior colab_queue_start request; does not change Drive."""
    try:
        request_id = uuid.UUID(hex=request_id).hex
    except (ValueError, TypeError, AttributeError):
        return "ERROR: request_id must be the hex id returned by colab_queue_start."
    ack_path = f"{NEST}/queue/control/acks/{request_id}.json"
    rc, data = _rclone("cat", ack_path)
    if rc == 0:
        try:
            ack = json.loads(data)
            return (f"{ack.get('status', 'unknown')}: "
                    f"boot {str(ack.get('target_boot_id') or '')[:8]} "
                    f"{str(ack.get('message') or '')[:500]}")
        except Exception:
            return "ERROR: control acknowledgement is unreadable."
    req_path = f"{NEST}/queue/control/requests/{request_id}.json"
    rc, data = _rclone("cat", req_path)
    if rc == 0:
        try:
            req = json.loads(data)
            age = time.time() - float(req.get("created_at") or 0)
            return (f"PENDING: {req.get('command')} for boot "
                    f"{str(req.get('target_boot_id') or '')[:8]} "
                    f"({age:.0f}s old)")
        except Exception:
            return "ERROR: control request is unreadable."
    return "NOT FOUND: no request or acknowledgement exists."


@mcp.tool()
def colab_pack_result(pack: str) -> str:
    """Read a pack's result JSON(s) from Drive (out/*.json)."""
    rc, out = _rclone("lsf", f"{_pack_dir(pack)}/out", "--files-only")
    if rc != 0:
        return f"ERROR: no out/ dir (rc={rc}): {out.strip()}"
    files = [l.strip() for l in out.splitlines() if l.strip().endswith(".json")]
    if not files:
        return f"(pack {pack}: no result json yet — queued or running)"
    results = []
    for f in files:
        _, data = _rclone("cat", f"{_pack_dir(pack)}/out/{f}")
        try:
            parsed = json.loads(data)
            results.append(f"{f}: {json.dumps(parsed, indent=1)}")
        except Exception:
            results.append(f"{f}: (non-json) {data[:300]}")
    return "\n\n".join(results)


@mcp.tool()
def colab_pack_submit(local_dir: str, pack_name: str) -> str:
    """Submit a local pack dir (containing pack.yml + optional inputs/) to
    ada-nest/packs/<pack_name>. Local dir is on the host running this MCP.
    Refuses to overwrite an existing pack."""
    src = Path(local_dir).expanduser()
    yml = src / "pack.yml"
    if not yml.exists():
        return f"ERROR: {yml} not found"
    # runner keys claim/done/PACK_DIR off pack.yml's name: — it must equal
    # the target dir or markers land on a different pack.
    declared = ""
    for line in yml.read_text().splitlines():
        if line.startswith("name:"):
            declared = line.split(":", 1)[1].strip().strip("'\"")
            break
    if declared and declared != pack_name:
        return (f"ERROR: pack.yml name={declared!r} != pack_name={pack_name!r} "
                f"— the runner would write claim/done under packs/{declared}")
    rc, out = _rclone("lsf", _pack_dir(pack_name))
    if rc == 0:
        return f"ERROR: pack {pack_name} already exists on Drive"
    # copy pack.yml then inputs/ (best-effort)
    rc1, out1 = _rclone("copyto", str(src / "pack.yml"), f"{_pack_dir(pack_name)}/pack.yml")
    notes = []
    if rc1 == 0:
        notes.append("pack.yml uploaded")
    else:
        return f"ERROR uploading pack.yml: {out1.strip()}"
    inp = src / "inputs"
    if inp.is_dir():
        rc2, out2 = _rclone("copy", str(inp), f"{_pack_dir(pack_name)}/inputs")
        notes.append("inputs uploaded" if rc2 == 0 else f"inputs failed: {out2.strip()[:120]}")
    # Demand marker for the lane arbiter (OPS-3166): a submitted pack is
    # intent-to-run — the arbiter treats queue/demand/<pack>.json as batch
    # demand (preempting serve if needed) until packs/<pack>/done exists.
    demand_dir = f"{NEST}/queue/demand"
    _rclone("mkdir", demand_dir)
    marker = json.dumps({"pack": pack_name, "ts": time.time(),
                         "source": "colab_pack_submit"})
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        f.write(marker + "\n")
        marker_path = f.name
    rc3, out3 = _rclone("copyto", marker_path, f"{demand_dir}/{pack_name}.json")
    os.unlink(marker_path)
    notes.append("demand marker" if rc3 == 0 else f"demand marker failed: {out3.strip()[:120]}")
    return "; ".join(notes)


@mcp.tool()
def colab_tunnel_check() -> str:
    """Check whether the Colab worker tunnel is live (probe the gateway's
    colab-qwen3 alias with a 1-token chat)."""
    key = _api_key()
    if not key:
        return "ERROR: LITELLM_KEY not available"
    body = json.dumps({
        "model": MODEL,
        "messages": [{"role": "user", "content": "say ok"}],
        "max_tokens": 5,
    }).encode()
    import urllib.request
    req = urllib.request.Request(
        f"{PROXY}/chat/completions", data=body,
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
        method="POST")
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            d = json.loads(r.read())
            c = d.get("choices", [{}])[0].get("message", {}).get("content", "")
            return f"TUNNEL UP: {MODEL} replied {c[:40]!r}"
    except urllib.error.HTTPError as e:
        detail = e.read().decode()[:200]
        return f"TUNNEL DOWN (HTTP {e.code}): {detail}"
    except Exception as e:
        return f"TUNNEL DOWN: {e}"


@mcp.tool()
def colab_model_probe(model: str = MODEL) -> str:
    """1-token chat through the LiteLLM gateway against any registered model
    (e.g. bench, ollama-qwen3, ollama-hermes8b, colab-qwen3)."""
    key = _api_key()
    if not key:
        return "ERROR: LITELLM_KEY not available"
    body = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": "reply with just: ok"}],
        "max_tokens": 5,
    }).encode()
    import urllib.request
    req = urllib.request.Request(
        f"{PROXY}/chat/completions", data=body,
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
        method="POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            d = json.loads(r.read())
            c = d.get("choices", [{}])[0].get("message", {}).get("content", "")
            return f"{model}: ok -> {c[:40]!r}"
    except urllib.error.HTTPError as e:
        return f"{model}: HTTP {e.code} {e.read().decode()[:160]}"
    except Exception as e:
        return f"{model}: {e}"


_AIHUB_CMD = Path(os.environ.get(
    "AIHUB_CMD",
    str(Path(__file__).resolve().parents[2] / "scripts" / "ops" / "aihub-cmd.py")))


@mcp.tool()
def colab_ui(action: str, url: str = "", selector: str = "", text: str = "",
             value: str = "", code: str = "", slug: str = "",
             timeout: int = 240) -> str:
    """Drive the Colab web UI through the AI Hub bridge (tony-dell Chrome).

    Fallback lane for surfaces the notebook JS API / CDP loop cannot reach:
    session dialogs, Connect button, quota pages, non-notebook Colab UI.
    Actions: navigate, navigate_capture, click, fill, eval_js.
    click/fill take selector OR text; fill takes value; eval_js takes code
    (page globals like window.colab are NOT reachable — USER_SCRIPT world
    does not share them, MAIN world is CSP-blocked on Colab).
    navigate_capture dumps page text+rows to ~/.local/ai-hub/page-dumps/
    on tony-dell; read it back with `aihub-cmd.py parse`.
    Requires the AI Hub extension polling the bridge (60s cadence).
    """
    import subprocess
    if not Path(_AIHUB_CMD).exists():
        return f"ERROR: aihub-cmd.py not found at {_AIHUB_CMD}"
    argv = ["python3", _AIHUB_CMD, "cmd", action]
    for flag, v in (("--url", url), ("--selector", selector), ("--text", text),
                    ("--value", value), ("--code", code), ("--slug", slug)):
        if v:
            argv += [flag, v]
    argv += ["--timeout", str(timeout)]
    try:
        r = subprocess.run(argv, capture_output=True, text=True, timeout=timeout + 60)
    except subprocess.TimeoutExpired:
        return f"ERROR: aihub-cmd timed out after {timeout}s"
    out = (r.stdout or "") + (("\n" + r.stderr) if r.stderr else "")
    return out.strip()[:8000] or f"(no output, rc={r.returncode})"


if __name__ == "__main__":
    mcp.run()
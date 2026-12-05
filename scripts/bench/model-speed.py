#!/usr/bin/env python3
"""model-speed.py — one harness, fixed prompt set, identical across hosts.

Card: model-fleet-benchmark (docs/kb/model-fleet-benchmark-plan.md)

Per (host x model): N timed runs of a fixed 3-prompt suite
(short QA / ~500-token generation / Thai prompt). Records TTFT, decode
tok/s, peak server RSS (VmHWM delta where readable), warm-vs-cold delta.
Results append as JSON under reports/model-bench/.

Server-side observability (added for bench-hardening-model-speed):
  * summary.server_mem / per-run server_mem_mb — the model server's
    cgroup memory.current sampled ~1/s during the run (peak/last/swap +
    memory.peak high-water), resolved via `systemctl [--user] show
    <unit> -p ControlGroup`. Per-target keys: mem_unit (default
    ollama.service for provider=ollama, else none), mem_cgroup (explicit
    cgroupfs path), mem_ssh (host to probe; defaults rss_ssh -> ssh ->
    host_tag for remote base_urls -> localhost). Global --mem-cgroup
    overrides all targets lacking their own. Unresolvable -> nulls,
    never fails the bench.
  * summary.contention — server-host loadavg(1/5/15) + MemAvailable +
    swap-used sampled once at run start.
  * --max-load N refuses the whole run (exit 3) when any target's
    server-host 1-min loadavg exceeds N; --allow-contended downgrades
    to a warning and stamps every run "contention_exceeded": true.

Targets:
  ollama       native /api/generate (precise eval_count/eval_duration);
               optional `ssh` field pipes the stream through remote curl
               for loopback-only ollama (tony-dell), `rss_ssh` names the
               host to probe runner VmHWM on
  openai       OpenAI-compat /v1/chat/completions, streamed (llama.cpp,
               vllm, remote ollama /v1 — anything OpenAI-shaped)
  ssh_openai   same call piped over ssh to a remote loopback endpoint
               (ssh prefix from --ssh, e.g. "idc02" or
               "tony-dell ssh -o BatchMode=yes macbook" for a hop)

Usage:
  model-speed.py --provider ollama --base-url http://127.0.0.1:11434 \
      --model llama3.2:1b --host-tag tony-omen
  model-speed.py --provider ssh_openai --ssh idc02 --remote-port 8114 \
      --model bench --host-tag idc02
  model-speed.py --targets scripts/bench/targets.example.yml
"""
import argparse
import json
import os
import re
import shlex
import subprocess
import sys
import threading
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

SUITE = [
    {"id": "short_qa", "max_tokens": 32,
     "prompt": "What is the capital of Thailand? Answer in one sentence."},
    {"id": "gen500", "max_tokens": 600,
     "prompt": "Write a detailed 500-word explanation of how a transformer "
               "neural network works."},
    {"id": "thai", "max_tokens": 200,
     "prompt": "อธิบายวิธีทำต้มยำกุ้งแบบสั้น ๆ"},
]

def _repo_root():
    """Repo root for report output — no fixed-depth parents[N] index.

    Walks up from this file for checkout markers (.git is a file in
    linked worktrees; reports/ and docs/ssot cover .git-less copies),
    then falls back to the canonical <root>/scripts/bench layout, then
    cwd — a shallow copy gets a writable reports dir, not IndexError.
    """
    here = Path(__file__).resolve().parent
    for d in (here, *here.parents):
        if ((d / ".git").exists() or (d / "reports").is_dir()
                or (d / "docs" / "ssot").is_dir()):
            return d
    if here.name == "bench" and here.parent.name == "scripts":
        return here.parent.parent
    return Path.cwd()


REPO_REPORTS = _repo_root() / "reports" / "model-bench"


# ---------- transports ----------

def _post(url, payload, timeout):
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def _post_stream(url, payload, timeout):
    """Yield parsed SSE/JSONL objects with monotonic timestamps."""
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        for raw in r:
            line = raw.decode("utf-8", "replace").strip()
            if not line or line == "data: [DONE]":
                continue
            if line.startswith("data:"):
                line = line[5:].strip()
            try:
                yield time.monotonic(), json.loads(line)
            except json.JSONDecodeError:
                continue


def _ollama_stream_iter(base_url, model, prompt, max_tokens, timeout, ssh):
    """Yield (ts, obj) for a streamed /api/generate call — direct or
    piped through `ssh <host> curl --data-binary @-` for loopback-only
    ollama (e.g. tony-dell's system unit on 127.0.0.1:11434)."""
    payload = {"model": model, "prompt": prompt, "stream": True,
               "options": {"num_predict": max_tokens, "temperature": 0}}
    if ssh:
        url = base_url.rstrip("/") + "/api/generate"
        cmd = (f"ssh -o BatchMode=yes {ssh} curl -sS --max-time {int(timeout)}"
               f" -N -X POST {url} -H Content-Type:application/json"
               " --data-binary @-")
        proc = subprocess.Popen(cmd, shell=True, stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, text=True)
        proc.stdin.write(json.dumps(payload))
        proc.stdin.close()

        def _gen():
            try:
                for line in proc.stdout:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        yield time.monotonic(), json.loads(line)
                    except json.JSONDecodeError:
                        continue
            finally:
                try:
                    proc.wait(timeout=15)
                except Exception:
                    proc.kill()
        return _gen()
    return _post_stream(base_url.rstrip("/") + "/api/generate",
                        payload, timeout)


def ollama_generate(base_url, model, prompt, max_tokens, timeout, ssh=None):
    """Native ollama generate — precise eval counts/durations."""
    t0 = time.monotonic()
    ttft = None
    last = None
    for ts, obj in _ollama_stream_iter(base_url, model, prompt, max_tokens,
                                       timeout, ssh):
        if ttft is None and obj.get("response"):
            ttft = ts - t0
        last = obj
        if obj.get("done"):
            break
    wall = time.monotonic() - t0
    last = last or {}
    eval_count = last.get("eval_count") or 0
    eval_ns = last.get("eval_duration") or 0
    return {
        "ttft_ms": round((ttft or wall) * 1000),
        "wall_ms": round(wall * 1000),
        "completion_tokens": eval_count,
        "decode_toks": round(eval_count / (eval_ns / 1e9), 2) if eval_ns else None,
        "prefill_toks": round((last.get("prompt_eval_count") or 0) /
                            ((last.get("prompt_eval_duration") or 1) / 1e9), 2),
        "load_ms": round((last.get("load_duration") or 0) / 1e6),
        "text_tail": (last.get("response") or "")[-40:],
    }


def openai_chat(base_url, model, prompt, max_tokens, timeout, ssh=None):
    """OpenAI-compat streamed chat; ssh pipes the same call to a remote
    loopback endpoint (payload over stdin, curl on the far side)."""
    payload = json.dumps({
        "model": model, "temperature": 0,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": max_tokens, "stream": True,
        "stream_options": {"include_usage": True}})
    url = base_url.rstrip("/") + "/v1/chat/completions"
    t0 = time.monotonic()
    ttft = None
    chunks = 0
    usage = {}
    first_t = last_t = None

    if ssh:
        cmd = (f"ssh -o BatchMode=yes {ssh} curl -sS --max-time {int(timeout)}"
               f" -N -X POST {url} -H Content-Type:application/json"
               " --data-binary @-")
        proc = subprocess.Popen(cmd, shell=True, stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, text=True)
        proc.stdin.write(payload)
        proc.stdin.close()
        lines = proc.stdout
    else:
        lines = _post_stream(url, json.loads(payload), timeout)

    def _iter():
        for item in lines:
            if isinstance(item, tuple):          # _post_stream yields (ts, obj)
                yield item
            else:                                # ssh stdout yields raw lines
                line = item.strip()
                if not line or line == "data: [DONE]":
                    continue
                if line.startswith("data:"):
                    line = line[5:].strip()
                try:
                    yield time.monotonic(), json.loads(line)
                except json.JSONDecodeError:
                    continue

    for ts, obj in _iter():
        delta = ((obj.get("choices") or [{}])[0].get("delta") or {})
        if delta.get("content"):
            chunks += 1
            last_t = ts
            if ttft is None:
                ttft = ts - t0
                first_t = ts
        if obj.get("usage"):
            usage = obj["usage"]
    wall = time.monotonic() - t0
    if ssh:
        proc.wait(timeout=10)

    comp = usage.get("completion_tokens") or chunks
    decode_s = (last_t - first_t) if (first_t and last_t and last_t > first_t) else None
    return {
        "ttft_ms": round((ttft or wall) * 1000),
        "wall_ms": round(wall * 1000),
        "completion_tokens": comp,
        "decode_toks": round(comp / decode_s, 2) if decode_s else None,
        "prefill_toks": None,
        "load_ms": None,
        "token_source": "usage" if usage else "chunks",
    }


# ---------- memory probes ----------

def _vmhwm_kb(pid):
    try:
        for line in Path(f"/proc/{pid}/status").read_text().splitlines():
            if line.startswith("VmHWM"):
                return int(line.split()[1])
    except Exception:
        return None
    return None


def _find_server_pid(base_url):
    """Local server pid bound to the target port; for ollama prefer the
    `ollama runner` child that actually holds the model."""
    port = base_url.rsplit(":", 1)[-1].split("/")[0]
    try:
        out = subprocess.check_output(
            f"ss -tlnp 2>/dev/null | grep ':{port} '", shell=True, text=True)
        m = re.search(r"pid=(\d+)", out)
        if not m:
            return None
        pid = int(m.group(1))
        children = Path(f"/proc/{pid}/task/{pid}/children")
        if children.exists():
            for cpid in children.read_text().split():
                cmdline = Path(f"/proc/{cpid}/cmdline").read_bytes()
                if b"runner" in cmdline or b"llama" in cmdline:
                    return int(cpid)
        return pid
    except Exception:
        return None


def _remote_hwm_kb(ssh, pattern):
    """Sum VmHWM (kB) across remote processes matching `pattern`.

    Runs entirely on the remote side so it works for processes owned by
    other users (e.g. tony-dell's User=ollama unit) — pgrep lists all
    users' processes and /proc/<pid>/status is world-readable.
    """
    remote = (
        "total=0; "
        f"for p in $(pgrep -f '{pattern}'); do "
        "v=$(awk '/VmHWM/{print $2}' /proc/$p/status 2>/dev/null); "
        "total=$((total+${v:-0})); done; echo $total"
    )
    try:
        out = subprocess.check_output(
            ["ssh", "-o", "BatchMode=yes", ssh, remote],
            text=True, timeout=20)
        return int(out.strip()) if out.strip().isdigit() else None
    except Exception:
        return None


# ---------- server-host probe + cgroup memory sampler ----------

def _target_base_url(tcfg):
    if tcfg["provider"] == "ollama":
        return tcfg["base_url"]
    return tcfg.get("base_url") or \
        f"http://127.0.0.1:{tcfg.get('remote_port', 8114)}"


def _server_ssh(tcfg, base_url):
    """SSH target that reaches the host running the model server.

    None means localhost. Order: mem_ssh > rss_ssh > ssh (the transport
    fields already name the server host) > host_tag, but only when the
    base_url is non-loopback — host_tag is the fleet tailscale name in
    practice and a failed ssh just disables the probe (nulls, never a
    bench failure).
    """
    host = (tcfg.get("mem_ssh") or tcfg.get("rss_ssh")
            or tcfg.get("ssh"))
    if host:
        return host
    netloc = re.sub(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", "",
                    base_url or "").split("/")[0].split(":")[0]
    if netloc in ("", "localhost", "127.0.0.1", "::1"):
        return None
    return tcfg.get("host_tag") or None


def _probe_load_mem(ssh):
    """loadavg(1/5/15) + MemAvailable/swap-used from the server host.

    Returns a dict or None — observability must never fail the bench.
    """
    cmd = ("cat /proc/loadavg; "
           "awk '/^MemAvailable:/{print \"MemAvailable:\"$2} "
           "/^SwapTotal:/{print \"SwapTotal:\"$2} "
           "/^SwapFree:/{print \"SwapFree:\"$2}' /proc/meminfo")
    try:
        if ssh:
            out = subprocess.check_output(
                ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8",
                 ssh, cmd], text=True, timeout=25,
                stderr=subprocess.DEVNULL)
        else:
            out = subprocess.check_output(["sh", "-c", cmd], text=True,
                                          timeout=15,
                                          stderr=subprocess.DEVNULL)
    except Exception:
        return None
    lines = out.splitlines()
    if not lines:
        return None
    try:
        la = [float(x) for x in lines[0].split()[:3]]
    except Exception:
        return None
    info = {}
    for ln in lines[1:]:
        if ":" in ln:
            k, v = ln.split(":", 1)
            try:
                info[k.strip()] = int(v.strip())
            except ValueError:
                pass
    mem_avail = info.get("MemAvailable")
    swap_used = (info["SwapTotal"] - info["SwapFree"]
                 if "SwapTotal" in info and "SwapFree" in info else None)
    return {"load1": la[0], "load5": la[1], "load15": la[2],
            "mem_available_mb": (round(mem_avail / 1024)
                                 if mem_avail is not None else None),
            "swap_used_mb": (round(swap_used / 1024)
                             if swap_used is not None else None)}


# Resolve a systemd unit's cgroup to an absolute cgroupfs path.
# Tries the user manager first (rootless quadlets / user units), then
# the system manager. ControlGroup is normally the full unified path;
# the /proc/self/cgroup fallback covers relative returns.
_CGROUP_RESOLVE_SH = r'''
unit="__UNIT__"
cg=""
for mgr in "--user" ""; do
  cg=$(XDG_RUNTIME_DIR=/run/user/$(id -u) systemctl $mgr show "$unit" \
       -p ControlGroup --value 2>/dev/null)
  [ -n "$cg" ] && break
done
[ -z "$cg" ] && exit 0
p="/sys/fs/cgroup$cg"
if [ ! -f "$p/memory.current" ]; then
  root=$(cut -d: -f3 /proc/self/cgroup)
  p="/sys/fs/cgroup$root$cg"
fi
[ -f "$p/memory.current" ] && echo "$p"
'''

# ~1 Hz sampler: "<memory.current> <memory.swap.current> <memory.peak>"
# per line (bytes). Exits when the cgroup disappears.
_MEM_SAMPLER_SH = r'''
p="__CGROUP__"
while :; do
  c=$(cat "$p/memory.current" 2>/dev/null) || exit 0
  s=$(cat "$p/memory.swap.current" 2>/dev/null || echo 0)
  k=$(cat "$p/memory.peak" 2>/dev/null || echo 0)
  echo "$c $s $k"
  sleep 1
done
'''


def _normalize_cgroup(path):
    """Accept an absolute cgroupfs path or one relative to it."""
    if path.startswith("/sys/fs/cgroup"):
        return path
    if path.startswith("/"):
        return "/sys/fs/cgroup" + path
    return "/sys/fs/cgroup/" + path


class ServerMemSampler:
    """Background ~1 Hz sampler for a unit's cgroup memory files.

    Runs the sampler loop locally (`sh -s`) or on the server host over
    ssh (`ssh <host> sh -s`). Every failure mode degrades to zero
    samples — callers record nulls, the bench never fails for this.
    """

    def __init__(self, ssh=None, cgroup=None, unit="ollama.service"):
        self.ssh = ssh
        self.cgroup = _normalize_cgroup(cgroup) if cgroup else None
        self.unit = unit
        self.path = None
        self.samples = []          # (mono_ts, current_B, swap_B, peak_B)
        self._proc = None
        self._thread = None

    def _popen_sh_s(self):
        if self.ssh:
            return subprocess.Popen(
                ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8",
                 self.ssh, "sh", "-s"],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, text=True)
        return subprocess.Popen(["sh", "-s"], stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, text=True)

    def _sh_once(self, script, timeout=25):
        try:
            proc = subprocess.run(
                (["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8",
                  self.ssh, "sh", "-s"] if self.ssh else ["sh", "-s"]),
                input=script, capture_output=True, text=True,
                timeout=timeout)
            return proc.stdout
        except Exception:
            return ""

    def start(self):
        try:
            path = self.cgroup
            if not path:
                out = self._sh_once(
                    _CGROUP_RESOLVE_SH.replace("__UNIT__", self.unit))
                lines = [l.strip() for l in out.splitlines() if l.strip()]
                path = lines[-1] if lines else ""
            if not path:
                return False
            self.path = path
            self._proc = self._popen_sh_s()
            self._proc.stdin.write(
                _MEM_SAMPLER_SH.replace("__CGROUP__", shlex.quote(path)))
            self._proc.stdin.close()
            self._thread = threading.Thread(target=self._reader,
                                            daemon=True)
            self._thread.start()
            return True
        except Exception:
            return False

    def _reader(self):
        try:
            for line in self._proc.stdout:
                parts = line.split()
                if len(parts) < 3:
                    continue
                try:
                    self.samples.append(
                        (time.monotonic(), int(parts[0]),
                         int(parts[1]), int(parts[2])))
                except ValueError:
                    continue
        except Exception:
            pass

    def stop(self):
        try:
            if self._proc:
                self._proc.terminate()
                try:
                    self._proc.wait(timeout=5)
                except Exception:
                    self._proc.kill()
        except Exception:
            pass
        if self._thread:
            self._thread.join(timeout=5)

    def mark(self):
        return len(self.samples)

    def _window_stats(self, mark):
        wins = self.samples[mark:]
        if not wins:
            return None
        cur = [s[1] for s in wins]
        swp = [s[2] for s in wins]
        pk = [s[3] for s in wins]
        mb = 1048576
        return {"peak_current_mb": round(max(cur) / mb),
                "last_current_mb": round(wins[-1][1] / mb),
                "peak_file_mb": round(max(pk) / mb),
                "swap_peak_mb": round(max(swp) / mb),
                "samples": len(wins)}

    def window_peak_mb(self, mark):
        st = self._window_stats(mark)
        if st:
            return st["peak_current_mb"]
        # Leg shorter than the sample interval — the latest sample is
        # still ~accurate (cgroup memory doesn't move in <1s).
        return (round(self.samples[-1][1] / 1048576)
                if self.samples else None)

    def stats(self):
        st = self._window_stats(0)
        if st is None:
            return {"peak_current_mb": None, "last_current_mb": None,
                    "peak_file_mb": None, "swap_peak_mb": None,
                    "samples": 0}
        return st


# ---------- runner ----------

def run_target(tcfg, runs, timeout, out_dir, label=None,
               contention=None, contended=False):
    provider = tcfg["provider"]
    model = tcfg["model"]
    host_tag = tcfg.get("host_tag", "unknown")
    ssh = tcfg.get("ssh")
    # rss_ssh: host to probe model-runner RSS on (defaults to ssh for
    # ssh-piped providers). Set it for direct-URL remote targets too —
    # local _find_server_pid can't see another host's (or a container's)
    # runner. remote_proc defaults suit the provider's runner naming.
    rss_ssh = tcfg.get("rss_ssh") or ssh
    remote_proc = tcfg.get("remote_proc") or (
        "llama-server" if provider == "ollama" else "llama")
    base_url = _target_base_url(tcfg)

    # Server-host observability: loadavg/meminfo stamp + cgroup memory
    # sampler. Both degrade to nulls — never fail the bench for them.
    probe_ssh = _server_ssh(tcfg, base_url)
    if contention is None:
        contention = _probe_load_mem(probe_ssh)
    mem_unit = tcfg.get("mem_unit") or (
        "ollama.service" if provider == "ollama" else None)
    sampler = ServerMemSampler(ssh=probe_ssh,
                               cgroup=tcfg.get("mem_cgroup"),
                               unit=mem_unit or "")
    sampler.start()

    pid = (_find_server_pid(base_url)
           if not ssh and not rss_ssh else None)
    hwm_before = (_vmhwm_kb(pid) if pid else
                  (_remote_hwm_kb(rss_ssh, remote_proc) if rss_ssh else None))

    result = {"host": host_tag, "model": model, "provider": provider,
              "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "runs": []}
    try:
        for i in range(runs):
            for p in SUITE:
                mark = sampler.mark()
                try:
                    if provider == "ollama":
                        r = ollama_generate(base_url, model, p["prompt"],
                                            p["max_tokens"], timeout,
                                            ssh=ssh)
                    else:
                        r = openai_chat(base_url, model, p["prompt"],
                                        p["max_tokens"], timeout, ssh=ssh)
                    r.update({"run": i, "prompt": p["id"], "ok": True,
                              "warm": i > 0})
                except Exception as e:
                    r = {"run": i, "prompt": p["id"], "ok": False,
                         "error": str(e)[:200]}
                r["server_mem_mb"] = sampler.window_peak_mb(mark)
                if contended:
                    r["contention_exceeded"] = True
                result["runs"].append(r)
                print(f"  [{host_tag}/{model}] run{i} {p['id']}: "
                      f"{r.get('decode_toks')} tok/s ttft={r.get('ttft_ms')}ms"
                      f"{'' if r.get('ok') else ' ERR ' + r.get('error','')}",
                      flush=True)
    finally:
        sampler.stop()

    result["server_mem"] = {
        "probe_host": probe_ssh or "localhost",
        "unit": mem_unit,
        "cgroup": sampler.path,
        **sampler.stats()}

    hwm_after = (_vmhwm_kb(pid) if pid else
                 (_remote_hwm_kb(rss_ssh, remote_proc) if rss_ssh else None))
    result["peak_rss_mb"] = round((hwm_after or 0) / 1024) if hwm_after else None
    result["rss_grew_mb"] = (round((hwm_after - hwm_before) / 1024)
                             if hwm_after and hwm_before else None)

    ok = [r for r in result["runs"] if r.get("ok") and r.get("decode_toks")]
    result["summary"] = {
        "contention": contention,
        "server_mem_peak_mb": result["server_mem"]["peak_current_mb"],
    }
    if ok:
        cold = [r for r in ok if not r["warm"]]
        warm = [r for r in ok if r["warm"]]
        result["summary"].update({
            "decode_toks_median": sorted(r["decode_toks"] for r in ok)[len(ok) // 2],
            "decode_toks_warm": (round(sum(r["decode_toks"] for r in warm) / len(warm), 2)
                                  if warm else None),
            "decode_toks_cold": (round(sum(r["decode_toks"] for r in cold) / len(cold), 2)
                                  if cold else None),
            "ttft_ms_median": sorted(r["ttft_ms"] for r in ok)[len(ok) // 2],
        })

    out_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", model)
    prefix = f"{label}-" if label else ""
    path = out_dir / f"{prefix}{host_tag}-{safe}-{ts}.json"
    path.write_text(json.dumps(result, indent=2))
    print(f"  -> {path}")
    _update_meta(out_dir, result, path.name)
    return result


def _update_meta(out_dir, result, filename):
    """L1 meta so system-report can read state without parsing artifacts."""
    meta_path = out_dir / "meta.model-bench.yml"
    meta = {}
    if meta_path.exists():
        try:
            import yaml  # noqa
            meta = yaml.safe_load(meta_path.read_text()) or {}
        except Exception:
            meta = {}
    cell = f"{result['host']}/{result['model']}"
    meta.setdefault("id", "model-bench")
    meta["layer"] = "L1-producer"
    meta["generated_at"] = result["at"]
    meta["status"] = "ok"
    meta["last_run"] = result["at"]
    cells = meta.setdefault("cells", {})
    cells[cell] = {
        "artifact": filename,
        "provider": result["provider"],
        **(result.get("summary") or {}),
        "peak_rss_mb": result.get("peak_rss_mb"),
    }
    meta["summary"] = f"{len(cells)} model cells"
    try:
        import yaml
        meta_path.write_text(yaml.safe_dump(meta, sort_keys=False))
    except ImportError:
        # stdlib fallback — flat dump good enough for the meta reader
        lines = [f"id: model-bench", "layer: L1-producer",
                 f"generated_at: \"{meta['generated_at']}\"",
                 "status: ok", f"last_run: \"{meta['last_run']}\"",
                 f"summary: \"{meta['summary']}\"", "cells:"]
        for k, v in cells.items():
            lines.append(f"  \"{k}\":")
            for kk, vv in v.items():
                lines.append(f"    {kk}: {json.dumps(vv)}")
        meta_path.write_text("\n".join(lines) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--targets", help="yaml file: list of target cfgs")
    ap.add_argument("--provider", choices=["ollama", "openai", "ssh_openai"])
    ap.add_argument("--base-url")
    ap.add_argument("--model")
    ap.add_argument("--ssh")
    ap.add_argument("--remote-port", type=int, default=8114)
    ap.add_argument("--host-tag", default=os.uname().nodename)
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--timeout", type=int, default=600)
    ap.add_argument("--out", default=str(REPO_REPORTS))
    ap.add_argument("--label", help="filename prefix for result JSONs")
    ap.add_argument("--only", help="substring filter on host_tag")
    ap.add_argument("--max-load", type=float, default=None,
                    help="refuse the run (exit 3) when any target's "
                         "server-host 1-min loadavg exceeds N; a contended "
                         "A/B is worse than no A/B")
    ap.add_argument("--allow-contended", action="store_true",
                    help="with --max-load: don't refuse — run anyway and "
                         "stamp every run 'contention_exceeded': true")
    ap.add_argument("--mem-cgroup",
                    help="override the server cgroup for memory sampling "
                         "(absolute cgroupfs path or path relative to "
                         "/sys/fs/cgroup); applies to targets without "
                         "their own mem_cgroup")
    ap.add_argument("--push-meta",
                    help="scp meta.model-bench.yml to <host>:<dir> after the "
                         "run — remote push-back contract (ssot.reports.yml "
                         "contract.remote_pushback)")
    args = ap.parse_args()

    targets = []
    if args.targets:
        import yaml
        targets = yaml.safe_load(Path(args.targets).read_text())
    elif args.provider and args.model:
        targets = [{"provider": args.provider, "base_url": args.base_url,
                    "model": args.model, "ssh": args.ssh,
                    "remote_port": args.remote_port,
                    "host_tag": args.host_tag}]
    else:
        ap.error("need --targets or --provider + --model")

    # Pre-flight: apply the global mem override, resolve each target's
    # server host once, and probe contention — the --max-load gate must
    # refuse BEFORE any bench work starts, not mid-run.
    planned = []
    probe_cache = {}
    for t in targets:
        if args.only and args.only not in str(t.get("host_tag", "")):
            continue
        tt = dict(t)
        if args.mem_cgroup and "mem_cgroup" not in tt:
            tt["mem_cgroup"] = args.mem_cgroup
        burl = _target_base_url(tt)
        ph = _server_ssh(tt, burl)
        if ph not in probe_cache:
            probe_cache[ph] = _probe_load_mem(ph)
        planned.append((tt, probe_cache[ph]))

    if args.max_load is not None and not args.allow_contended:
        refused = [(t.get("host_tag", "?"), c["load1"])
                   for t, c in planned
                   if c and c["load1"] > args.max_load]
        if refused:
            for tag, l1 in refused:
                print(f"REFUSING {tag}: server-host 1-min loadavg {l1} "
                      f"> --max-load {args.max_load}", file=sys.stderr)
            print("Re-run with --allow-contended to bench anyway "
                  "(runs get stamped contention_exceeded).",
                  file=sys.stderr)
            return 3

    failures = 0
    for t, contention in planned:
        contended = bool(args.max_load is not None and contention
                         and contention["load1"] > args.max_load)
        if contended:
            print(f"  !! {t.get('host_tag', '?')}: server-host 1-min "
                  f"loadavg {contention['load1']} > --max-load "
                  f"{args.max_load} — running contended "
                  f"(--allow-contended)", flush=True)
        try:
            run_target(t, args.runs, args.timeout, Path(args.out),
                       label=args.label, contention=contention,
                       contended=contended)
        except Exception as e:
            print(f"TARGET FAILED {t}: {e}", file=sys.stderr)
            failures += 1

    meta = Path(args.out) / "meta.model-bench.yml"
    if meta.exists():
        try:
            import yaml
            data = yaml.safe_load(meta.read_text()) or {}
            data["status"] = "error" if failures else "ok"
            data["summary"] = (f"{len(data.get('cells', {}))} model cells; "
                               f"{failures} target failure(s)")
            meta.write_text(yaml.safe_dump(data, sort_keys=False))
        except Exception as e:
            print(f"META UPDATE FAILED: {e}", file=sys.stderr)
            failures += 1

    if args.push_meta:
        try:
            if not meta.is_file():
                raise FileNotFoundError(meta)
            subprocess.run(["scp", "-q", str(meta), args.push_meta],
                           check=True, timeout=30)
            print(f"meta pushed -> {args.push_meta}")
        except Exception as e:
            print(f"META PUSH FAILED {args.push_meta}: {e}",
                  file=sys.stderr)
            failures += 1
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())

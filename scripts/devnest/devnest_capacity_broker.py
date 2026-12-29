#!/usr/bin/env python3
"""Route explicit DevNest task specs to eligible worker inboxes.

This is deliberately a broker, not a task generator. Upstream producers place
normalized JSON specs in the shared inbox. The broker routes KK-Mac work when
its admission gate is green and stages complete Colab packs without launching
or stopping a runtime.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import time
from pathlib import Path

if __package__:
    from .kk_mac_admission import snapshot
else:
    from kk_mac_admission import snapshot

SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{1,60}$")
# Mirrors kk_mac_llm.ALLOWED_TASKS — operator_brief/safe_route held
# pending re-eval (card kk-mac-admitted-classes-narrow).
KK_CLASSES = {"summary", "structured_extract"}
DEVNEST_REMOTE = "gdrive:ada-nest/devnest"
KK_LLM_REMOTE = "gdrive:ada-nest/kk-llm"
HELD_STATE = (
    Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state"))
    / "devnest-capacity-broker-held.json"
)
# Held specs are re-evaluated at most this often — while the KK gate is
# closed they would otherwise eat the whole spec-read budget every pass
# and starve colab-lane specs behind them (OPS-1712).
HOLD_RETRY_SECS = int(os.environ.get("DEVNEST_HOLD_RETRY_SECS", "21600"))


def rc(*args: str, input_text: str | None = None) -> str:
    p = subprocess.run(
        ["rclone", *args], input=input_text, text=True,
        capture_output=True, timeout=90,
    )
    if p.returncode:
        raise RuntimeError(p.stderr.strip()[:300] or "rclone failed")
    return p.stdout


def inbox(remote: str) -> list[str]:
    return [
        x for x in rc("lsf", f"{remote}/inbox", "--files-only").splitlines()
        if x.endswith(".json")
    ]


def queue_depth(remote: str) -> int:
    # One recursive listing avoids one remote API call per historical pack.
    entries = rc("lsf", f"{remote}/packs", "--recursive").splitlines()
    packs = {line.split("/", 1)[0] for line in entries if line.strip()}
    terminal = {
        line.split("/", 1)[0]
        for line in entries
        if line.endswith("/done") or line.endswith("/failed")
    }
    return len(packs - terminal)


def read_spec(remote: str, filename: str) -> dict:
    spec = json.loads(rc("cat", f"{remote}/inbox/{filename}"))
    if not isinstance(spec, dict):
        raise ValueError("spec must be an object")
    if not SLUG.fullmatch(str(spec.get("task_id", ""))):
        raise ValueError("task_id must be a safe slug")
    lane = spec.get("lane")
    if lane not in {"kk_mac_local", "colab"}:
        raise ValueError("lane must be kk_mac_local or colab")
    if not spec.get("task_class"):
        raise ValueError("task_class is required")
    return spec


def mark_routed(remote: str, filename: str, destination: str) -> None:
    rc(
        "rcat", f"{remote}/inbox/{filename}.routed",
        input_text=json.dumps({"destination": destination}) + "\n",
    )


def mark_rejected(remote: str, filename: str, reason: str) -> None:
    rc(
        "rcat", f"{remote}/inbox/{filename}.rejected",
        input_text=json.dumps({"reason": reason[:200]}) + "\n",
    )


def route_kk(
    spec: dict, source: str, filename: str, destination: str
) -> str:
    if spec["task_class"] not in KK_CLASSES:
        raise ValueError(f"KK task class not admitted: {spec['task_class']}")
    if not spec.get("prompt"):
        raise ValueError("KK task requires prompt")
    target = f"{destination}/inbox/{spec['task_id']}.json"
    rc("copyto", f"{source}/inbox/{filename}", target)
    return target


def route_colab(spec: dict, source: str, destination: str) -> str:
    pack_source = Path(str(spec.get("pack_source", ""))).resolve()
    repo = Path(__file__).resolve().parents[2]
    allowed = (repo / "scripts" / "colab" / "packs").resolve()
    if not str(pack_source).startswith(str(allowed) + "/"):
        raise ValueError("pack_source must be under scripts/colab/packs")
    pack_name = str(spec.get("pack_name") or pack_source.name)
    if not SLUG.fullmatch(pack_name):
        raise ValueError("pack_name must be a safe slug")
    # Staging is intentional; runtime launch remains an explicit Colab gate.
    rc("copy", str(pack_source), f"{destination}/packs/{pack_name}")
    return f"{destination}/packs/{pack_name}"


def produce(
    source: str = DEVNEST_REMOTE,
    kk_remote: str = KK_LLM_REMOTE,
    colab_remote: str = "gdrive:ada-nest",
    max_depth: int = 3,
) -> dict:
    result = {"source": source, "routed": [], "held": [], "rejected": []}
    gate = snapshot()
    kk_enabled = os.environ.get("DEVNEST_KK_MAC_ENABLED", "true").lower() == "true"
    # One listing serves both the candidate set and the routed/rejected
    # marker checks — a second lsf of the same dir costs ~20s on gdrive.
    entries = rc("lsf", f"{source}/inbox", "--files-only").splitlines()
    entry_set = set(entries)
    max_routes = int(os.environ.get("DEVNEST_MAX_ROUTES", "5"))
    max_spec_reads = int(os.environ.get("DEVNEST_MAX_SPEC_READS", "20"))
    held_until = _load_held()
    now = time.time()
    spec_reads = 0
    for filename in entries:
        if not filename.endswith(".json"):
            continue
        try:
            if len(result["routed"]) >= max_routes:
                break
            if spec_reads >= max_spec_reads:
                break
            if (f"{filename}.routed" in entry_set
                    or f"{filename}.rejected" in entry_set):
                continue
            if held_until.get(filename, 0) > now:
                continue
            spec_reads += 1
            spec = read_spec(source, filename)
            if f"{spec['task_id']}.routed" in entry_set:
                continue
            if spec["lane"] == "kk_mac_local":
                if not kk_enabled:
                    result["held"].append(f"{filename}:kk_disabled")
                    held_until[filename] = now + HOLD_RETRY_SECS
                    continue
                if not gate.get("eligible"):
                    result["held"].append(f"{filename}:kk_admission")
                    held_until[filename] = now + HOLD_RETRY_SECS
                    continue
                destination = route_kk(
                    spec, source, filename, kk_remote
                )
            else:
                destination = route_colab(spec, source, colab_remote)
            mark_routed(source, filename, destination)
            held_until.pop(filename, None)
            result["routed"].append({
                "task_id": spec["task_id"],
                "lane": spec["lane"],
                "destination": destination,
            })
        except ValueError as exc:
            # Permanent spec rejection — mark it so later passes skip the
            # remote cat instead of re-paying ~15s every run (OPS-1712).
            try:
                mark_rejected(source, filename, str(exc))
            except Exception:
                pass
            result["rejected"].append(f"{filename}:{type(exc).__name__}")
        except Exception as exc:
            # Transient (rclone/network) — leave unmarked, retry next pass.
            result["rejected"].append(f"{filename}:{type(exc).__name__}")
    _save_held(held_until)
    result["kk_gate"] = gate
    return result


def _load_held() -> dict:
    try:
        data = json.loads(HELD_STATE.read_text())
        return {k: float(v) for k, v in data.items()}
    except Exception:
        return {}


def _save_held(held_until: dict) -> None:
    try:
        cutoff = time.time() - 7 * 86400
        kept = {k: v for k, v in held_until.items() if v > cutoff}
        HELD_STATE.parent.mkdir(parents=True, exist_ok=True)
        HELD_STATE.write_text(json.dumps(kept))
    except Exception:
        pass


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default=DEVNEST_REMOTE)
    ap.add_argument("--kk-remote", default=KK_LLM_REMOTE)
    ap.add_argument("--colab-remote", default="gdrive:ada-nest")
    ap.add_argument("--max-depth", type=int, default=3)
    args = ap.parse_args()
    print(json.dumps(produce(
        args.source, args.kk_remote, args.colab_remote, args.max_depth
    ), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

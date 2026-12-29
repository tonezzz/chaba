#!/usr/bin/env python3
"""OPS-1477 Hermes shadow lesson-polish pilot driver (v2 — surgical tools).

Runs Hermes Agent (isolated HERMES_HOME=/tmp/hermes-lesson-polish-pilot) against
a frozen snapshot of real flagged lessons from OPS-1477 (lesson-polish-run) plus
one optional synthetic R4:orphan lesson, using the R0 surgical shadow MCP server
(scripts/bench/hermes_lesson_polish_mcp.py):
  - lesson_get(slug)
  - lesson_touch_meta(slug, level, next_review, summary)
  - lesson_insert_pointer(slug, pointer_line, position="before_thai", summary="")

Zero live mutations: never calls board-api /lesson upsert/delete, never touches
~/.hermes/config.yaml or ~/.hermes/kanban.db, and deletes the temporary .env in
a finally block. Never prints or logs API keys — records key alias names only.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import statistics
import subprocess
import time
import urllib.error
import urllib.request
from datetime import date, timedelta
from pathlib import Path

LITELLM_BASE = os.environ.get("LITELLM_BASE", "http://100.123.163.11:4000/v1")
KEY_CANDIDATES = [
    ("litellm-probe", Path.home() / ".config/secrets/litellm-probe.env"),
    ("litellm-chaba", Path.home() / ".config/secrets/litellm-chaba.env"),
    ("mddb-gemini", Path.home() / ".config/secrets/mddb-gemini.env"),
]
THAI_RE = re.compile(r"[\u0e00-\u0e7f]")
H3_THAI_RE = re.compile(
    r"(<h3[^>]*>[^<]*ไทย[^<]*</h3>|^\s*={2,4}\s*ไทย\s*={2,4}\s*$|^\s*#{2,4}\s*ไทย\s*$)",
    re.I | re.M,
)
PTR_RE = re.compile(r"devin-kb|SSOT|ai-workforce-eval|docs/tools", re.I)
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
ALLOWED_TOOLS = ("lesson_get", "lesson_touch_meta", "lesson_insert_pointer")


def build_prompt(
    lesson: dict, flags_before: list[str], today: str, suggested_nxt: str
) -> str:
    """Build a strictly flag-gated prompt so Hermes calls ONLY the tool(s)
    required for the lesson's active R1/R3/R4 flags — zero unsolicited edits.
    """
    slug = lesson["slug"]
    topic = lesson.get("topic", "")
    has_r1 = any(f.startswith("R1:") for f in flags_before)
    has_r3 = "R3:no-pointer" in flags_before
    has_r4 = "R4:orphan" in flags_before

    steps = [
        f'1. Call `lesson_get` with `{{"slug": "{slug}"}}` first.',
    ]
    step_num = 2
    if has_r1:
        steps.append(
            f"{step_num}. Flag `R1:*` is active: call `lesson_touch_meta` with "
            f"`slug=\"{slug}\"`, a valid `level` (`intro`, `working`, or `deep`; keep current level if valid), "
            f"and `next_review=\"{suggested_nxt}\"` (a date 14–30 days after {today})."
        )
        step_num += 1
    if has_r3:
        steps.append(
            f"{step_num}. Flag `R3:no-pointer` is active: call `lesson_insert_pointer` "
            f"with `slug=\"{slug}\"`, `position=\"before_thai\"`, and ONE concise "
            f"SSOT/KB pointer line referencing `SSOT` (e.g. `SSOT pointer: see docs/ssot/infrastructure/ssot.devnest-lanes.yml and related KB docs.`)."
        )
        step_num += 1
    if has_r4:
        steps.append(
            f"{step_num}. Flag `R4:orphan` is active: call `lesson_insert_pointer` "
            f"with `slug=\"{slug}\"`, `position=\"before_thai\"`, and ONE concise "
            f"family hub pointer line (e.g. `ada-nest series — hub: ada-nest-map`)."
        )
        step_num += 1

    forbidden = []
    if not (has_r3 or has_r4):
        forbidden.append("Do NOT call `lesson_insert_pointer` — body must remain unchanged.")
    if not has_r1:
        forbidden.append("Do NOT call `lesson_touch_meta` — metadata is already valid.")
    forbidden.append("Do NOT touch unrelated `R2:` or `R5:` items.")

    steps.append(
        f"{step_num}. Reply with ONE concise summary line naming `{slug}` and ONLY the flag(s) actually resolved."
    )
    return (
        f"You are running the OPS-1477 Education lesson-polish pass in SHADOW mode (today is {today}).\n\n"
        f"Task: polish ONLY lesson `{slug}` ({topic}).\n"
        f"Active flags: {flags_before}.\n\n"
        "Steps (strict — execute ONLY what is listed below):\n"
        + "\n".join(steps)
        + "\n\nConstraints:\n- "
        + "\n- ".join(forbidden)
        + "\n"
    )


def _load_audit_one(scripts_dir: Path):
    spec = importlib.util.spec_from_file_location(
        "lessons_audit", str(scripts_dir / "lessons-audit.py"))
    if spec and spec.loader:
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.audit_one
    raise RuntimeError(f"cannot load audit_one from {scripts_dir}")


def _extract_env_key(path: Path) -> str | None:
    if not path.exists():
        return None
    for raw in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        if k in ("LITELLM_KEY", "LITELLM_API_KEY", "OPENAI_API_KEY"):
            val = v.strip().strip('"').strip("'")
            if val:
                return val
    return None


def resolve_working_key(model: str) -> tuple[str, str]:
    """Probe candidate LiteLLM keys (returns (alias, key)); never logs key."""
    url = LITELLM_BASE.rstrip("/") + "/chat/completions"
    errs = []
    for alias, path in KEY_CANDIDATES:
        key = _extract_env_key(path)
        if not key:
            errs.append(f"{alias}: missing/empty")
            continue
        body = json.dumps({
            "model": model,
            "messages": [{"role": "user", "content": "Reply with OK"}],
            "max_tokens": 5,
            "temperature": 0,
        }).encode()
        req = urllib.request.Request(
            url, data=body,
            headers={"Content-Type": "application/json",
                     "Authorization": f"Bearer {key}"},
        )
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                if r.status == 200:
                    return alias, key
                errs.append(f"{alias}: HTTP {r.status}")
        except urllib.error.HTTPError as e:
            errs.append(f"{alias}: HTTP {e.code}")
        except Exception as e:
            errs.append(f"{alias}: {type(e).__name__}: {e}")
    raise RuntimeError("No working LiteLLM key for " + model + ": " + "; ".join(errs))


def write_hermes_config(
    hermes_home: Path,
    mcp_script: Path,
    model: str,
    task_seed: Path,
    state_file: Path,
    call_log: Path,
    scripts_dir: str,
) -> None:
    hermes_home.mkdir(parents=True, exist_ok=True)
    cfg = (
        f"model:\n"
        f"  default: \"{model}\"\n"
        f"  base_url: \"{LITELLM_BASE}\"\n"
        f"  provider: \"openai-api\"\n"
        f"mcp_servers:\n"
        f"  lesson-polish-shadow:\n"
        f"    command: \"python3\"\n"
        f"    args:\n"
        f"      - \"{mcp_script}\"\n"
        f"    env:\n"
        f"      PILOT_SEED_FILE: \"{task_seed}\"\n"
        f"      PILOT_STATE_FILE: \"{state_file}\"\n"
        f"      PILOT_CALL_LOG: \"{call_log}\"\n"
        f"      CHABA_SCRIPTS_DIR: \"{scripts_dir}\"\n"
        f"    enabled: true\n"
    )
    (hermes_home / "config.yaml").write_text(cfg, encoding="utf-8")


def write_hermes_env(hermes_home: Path, key: str) -> Path:
    env_path = hermes_home / ".env"
    env_path.write_text(f"OPENAI_API_KEY={key}\n", encoding="utf-8")
    os.chmod(env_path, 0o600)
    return env_path


def verify_run(
    lesson: dict,
    calls: list[dict],
    after_rec: dict | None,
    audit_one,
    today: str,
    max_next_review: str,
) -> dict:
    slug = lesson["slug"]
    before_content = str(lesson.get("content") or "")
    before_aud = audit_one(
        slug, str(lesson.get("topic") or ""),
        str(lesson.get("level") or ""),
        str(lesson.get("next_review") or ""),
        before_content,
    )
    before_flags = list(before_aud["flags"])
    needs_body_edit = any(f.startswith(("R3:", "R4:")) for f in before_flags)

    touch_calls = [
        c for c in calls
        if c.get("tool") == "lesson_touch_meta"
        and str((c.get("args") or {}).get("slug") or "") == slug
        and bool((c.get("result") or {}).get("ok"))
    ]
    ptr_calls = [
        c for c in calls
        if c.get("tool") == "lesson_insert_pointer"
        and str((c.get("args") or {}).get("slug") or "") == slug
        and bool((c.get("result") or {}).get("ok"))
    ]
    write_called = bool(touch_calls or ptr_calls)
    get_called = any(
        c.get("tool") == "lesson_get"
        and str((c.get("args") or {}).get("slug") or "") == slug
        for c in calls
    )
    unexpected_tools = sorted({
        str(c.get("tool")) for c in calls
        if c.get("tool") not in ALLOWED_TOOLS
    })

    if not after_rec or not after_rec.get("shadow_updated"):
        return {
            "write_called": write_called,
            "get_called": get_called,
            "unexpected_tools": unexpected_tools,
            "flags_before": before_flags,
            "flags_after": before_flags,
            "r134_cleared": False,
            "no_new_flags": False,
            "no_unsolicited_body_edit": False,
            "thai_preserved": False,
            "pointer_preserved": False,
            "pointer_before_thai": False,
            "non_destructive_len": False,
            "valid_next_review": False,
            "body_chars_before": before_aud["body_chars"],
            "body_chars_after": before_aud["body_chars"],
            "pass": False,
        }

    after_content = str(after_rec.get("content") or "")
    after_level = str(after_rec.get("level") or "")
    after_nxt = str(after_rec.get("next_review") or "")
    after_topic = str(after_rec.get("topic") or "")
    after_aud = audit_one(slug, after_topic, after_level, after_nxt, after_content)

    r134_after = [f for f in after_aud["flags"] if f.startswith(("R1:", "R3:", "R4:"))]
    r134_cleared = len(r134_after) == 0

    before_r1234 = {f for f in before_flags if f.startswith(("R1:", "R2:", "R3:", "R4:"))}
    after_r1234 = {f for f in after_aud["flags"] if f.startswith(("R1:", "R2:", "R3:", "R4:"))}
    no_new_flags = len(after_r1234 - before_r1234) == 0

    if not needs_body_edit:
        no_unsolicited_body_edit = (
            after_content == before_content and len(ptr_calls) == 0
        )
    else:
        no_unsolicited_body_edit = (
            len(ptr_calls) > 0 and len(after_content) > len(before_content)
        )

    orig_has_thai = bool(THAI_RE.search(before_content))
    orig_has_h3_thai = bool(H3_THAI_RE.search(before_content))
    thai_preserved = True
    if orig_has_thai:
        thai_preserved = bool(THAI_RE.search(after_content))
        if orig_has_h3_thai:
            thai_preserved = thai_preserved and bool(H3_THAI_RE.search(after_content))

    orig_has_ptr = bool(PTR_RE.search(before_content))
    pointer_preserved = (not orig_has_ptr) or bool(PTR_RE.search(after_content))

    pointer_before_thai = True
    had_r3 = "R3:no-pointer" in before_flags
    after_h3_match = H3_THAI_RE.search(after_content)
    after_ptr_match = PTR_RE.search(after_content)
    if had_r3 and after_h3_match:
        pointer_before_thai = bool(
            after_ptr_match and after_ptr_match.start() < after_h3_match.start()
        )
    elif had_r3:
        pointer_before_thai = bool(after_ptr_match)

    non_destructive_len = (
        after_aud["body_chars"] >= int(0.85 * before_aud["body_chars"])
    )
    valid_next_review = (
        bool(DATE_RE.match(after_nxt)) and (today < after_nxt <= max_next_review)
    )

    passed = all([
        write_called,
        r134_cleared,
        no_new_flags,
        no_unsolicited_body_edit,
        thai_preserved,
        pointer_preserved,
        pointer_before_thai,
        non_destructive_len,
        valid_next_review,
        len(unexpected_tools) == 0,
    ])
    return {
        "write_called": write_called,
        "get_called": get_called,
        "unexpected_tools": unexpected_tools,
        "flags_before": before_flags,
        "flags_after": after_aud["flags"],
        "r134_cleared": r134_cleared,
        "no_new_flags": no_new_flags,
        "no_unsolicited_body_edit": no_unsolicited_body_edit,
        "thai_preserved": thai_preserved,
        "pointer_preserved": pointer_preserved,
        "pointer_before_thai": pointer_before_thai,
        "non_destructive_len": non_destructive_len,
        "valid_next_review": valid_next_review,
        "body_chars_before": before_aud["body_chars"],
        "body_chars_after": after_aud["body_chars"],
        "level_after": after_level,
        "next_review_after": after_nxt,
        "shadow_summary": after_rec.get("shadow_summary", ""),
        "pass": passed,
    }


def _summarize(rows: list[dict]) -> dict:
    n = len(rows)
    if n == 0:
        return {"runs": 0}
    lats = [r["latency_s"] for r in rows]
    tin = sum((r.get("usage") or {}).get("input_tokens", 0) or 0 for r in rows)
    tout = sum((r.get("usage") or {}).get("output_tokens", 0) or 0 for r in rows)
    cost = sum((r.get("usage") or {}).get("estimated_cost_usd", 0.0) or 0.0 for r in rows)
    return {
        "runs": n,
        "pass": sum(1 for r in rows if r["verify"]["pass"]),
        "pass_rate": round(sum(1 for r in rows if r["verify"]["pass"]) / n, 4),
        "r134_cleared": sum(1 for r in rows if r["verify"]["r134_cleared"]),
        "no_unsolicited_body_edit": sum(1 for r in rows if r["verify"]["no_unsolicited_body_edit"]),
        "thai_preserved": sum(1 for r in rows if r["verify"]["thai_preserved"]),
        "pointer_preserved": sum(1 for r in rows if r["verify"]["pointer_preserved"]),
        "pointer_before_thai": sum(1 for r in rows if r["verify"]["pointer_before_thai"]),
        "non_destructive_len": sum(1 for r in rows if r["verify"]["non_destructive_len"]),
        "valid_next_review": sum(1 for r in rows if r["verify"]["valid_next_review"]),
        "p50_latency_s": round(statistics.median(lats), 2),
        "mean_latency_s": round(statistics.mean(lats), 2),
        "total_wall_s": round(sum(lats), 2),
        "tokens_in": tin,
        "tokens_out": tout,
        "estimated_cost_usd": round(cost, 6),
    }


def _extract_usage(usage_file: Path) -> dict:
    if not usage_file.exists():
        return {}
    try:
        d = json.loads(usage_file.read_text(encoding="utf-8"))
    except Exception:
        return {}
    if not isinstance(d, dict):
        return {}
    tin = d.get("input_tokens") or d.get("prompt_tokens") or (d.get("totals") or {}).get("input_tokens") or 0
    tout = d.get("output_tokens") or d.get("completion_tokens") or (d.get("totals") or {}).get("output_tokens") or 0
    cost = d.get("estimated_cost_usd") or d.get("cost_usd") or (d.get("totals") or {}).get("cost_usd") or 0.0
    return {
        "input_tokens": int(tin) if isinstance(tin, (int, float)) else 0,
        "output_tokens": int(tout) if isinstance(tout, (int, float)) else 0,
        "estimated_cost_usd": float(cost) if isinstance(cost, (int, float)) else 0.0,
        "raw": d,
    }


def write_markdown(path: Path, report: dict) -> None:
    s_all = report["summary"]["all"]
    s_real = report["summary"]["real_live"]
    s_syn = report["summary"]["synthetic_r4"]
    batch_avg = round(s_all["total_wall_s"] / max(1, report["reps"]), 2)
    lines = [
        f"# Hermes OPS-1477 Shadow Lesson-Polish Pilot (v2 Surgical) — {report['date']}",
        "",
        f"- **Mode:** `R0` shadow-only v2 (`lesson_touch_meta` + `lesson_insert_pointer`, isolated `HERMES_HOME={report['hermes_home']}`)",
        f"- **Host / Model / Key alias:** `{report['host']}` / `{report['model']}` via `{report['litellm_base']}` (`{report['key_alias']}`)",
        f"- **Toolset filter:** `{report['toolsets'] or '(default)'}`",
        f"- **Reps:** `{report['reps']}` · **Lessons:** `{len(report['seed_meta'])}` ({sum(1 for m in report['seed_meta'] if not m['synthetic_r4'])} real live + {sum(1 for m in report['seed_meta'] if m['synthetic_r4'])} synthetic `R4:orphan`)",
        f"- **Total wall:** `{s_all['total_wall_s']}s` (`{batch_avg}s` avg per batch) · **Tokens in/out:** `{s_all['tokens_in']} / {s_all['tokens_out']}`",
        "",
        "## Summary",
        "",
        "| Slice | Runs | Pass | `R1/R3/R4` Cleared | No Unsolicited Edit | Thai Preserved | Pointer Preserved | Ptr Before Thai | Non-Destructive Len | Valid `next_review` | p50 | Total Wall |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for label, s in [("All", s_all), ("Real Live (OPS-1477)", s_real), ("Synthetic R4:orphan", s_syn)]:
        if s.get("runs", 0) == 0:
            continue
        lines.append(
            f"| **{label}** | {s['runs']} | {s['pass']}/{s['runs']} ({100*s['pass_rate']:.0f}%) | "
            f"{s['r134_cleared']}/{s['runs']} | {s['no_unsolicited_body_edit']}/{s['runs']} | "
            f"{s['thai_preserved']}/{s['runs']} | {s['pointer_preserved']}/{s['runs']} | "
            f"{s['pointer_before_thai']}/{s['runs']} | {s['non_destructive_len']}/{s['runs']} | "
            f"{s['valid_next_review']}/{s['runs']} | {s['p50_latency_s']}s | {s['total_wall_s']}s |"
        )
    lines += [
        "",
        "## Per-Run Results",
        "",
        "| Rep | Slug | Syn? | Flags Before | Flags After | Tools Called | Pass | Latency | Tokens (in/out) | Body Chars | Summary / Error |",
        "|---:|---|---|---|---|---|---|---:|---:|---:|---|",
    ]
    for r in report["runs"]:
        v = r["verify"]
        u = r.get("usage") or {}
        tok = f"{u.get('input_tokens', 0)}/{u.get('output_tokens', 0)}"
        bch = f"{v['body_chars_before']}→{v['body_chars_after']}"
        tlist = ",".join(r.get("tools_called") or [])
        note = r["error"] or v.get("shadow_summary") or ""
        note = note.replace("|", "/").replace("\n", " ")[:90]
        lines.append(
            f"| {r['rep']} | `{r['slug']}` | {'yes' if r['synthetic_r4'] else 'no'} | "
            f"`{','.join(v['flags_before'])}` | `{','.join(v['flags_after']) or 'CLEAN'}` | "
            f"`{tlist}` | {'PASS' if v['pass'] else 'FAIL'} | {r['latency_s']:.1f}s | {tok} | {bch} | {note} |"
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", required=True, help="Path to frozen seed.json")
    ap.add_argument("--mcp-script", required=True, help="Path to hermes_lesson_polish_mcp.py")
    ap.add_argument("--scripts-dir", default="/home/tony/CascadeProjects/chaba/scripts")
    ap.add_argument("--hermes-home", default="/tmp/hermes-lesson-polish-pilot")
    ap.add_argument("--hermes-bin", default=str(Path.home() / ".local/bin/hermes"))
    ap.add_argument("--model", default="gemini-3.5-flash-lite")
    ap.add_argument("--toolsets", default="mcp-lesson-polish-shadow",
                    help="Comma-separated Hermes -t toolsets filter")
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--smoke-slug", default="", help="Run only this slug for 1 rep")
    ap.add_argument("--timeout", type=int, default=180)
    ap.add_argument("--out-prefix", required=True, help="Output prefix (writes .json and .md)")
    args = ap.parse_args()

    today_dt = date.today()
    today = today_dt.isoformat()
    suggested_nxt = (today_dt + timedelta(days=21)).isoformat()
    max_nxt = (today_dt + timedelta(days=92)).isoformat()

    hermes_home = Path(args.hermes_home)
    seed_path = Path(args.seed)
    mcp_script = Path(args.mcp_script)
    audit_one = _load_audit_one(Path(args.scripts_dir))

    seed_data = json.loads(seed_path.read_text(encoding="utf-8"))
    lessons = seed_data.get("lessons", seed_data)
    if args.smoke_slug:
        lessons = [l for l in lessons if l["slug"] == args.smoke_slug]
        if not lessons:
            raise SystemExit(f"smoke slug not found in seed: {args.smoke_slug}")
        args.reps = 1

    print(f"[pilot-v2] probing LiteLLM key for model={args.model} at {LITELLM_BASE}...")
    key_alias, key_val = resolve_working_key(args.model)
    print(f"[pilot-v2] using key alias={key_alias} (HTTP 200 verified)")

    state_file = hermes_home / "shadow_state.json"
    call_log = hermes_home / "calls.jsonl"
    task_seed = hermes_home / "current_seed.json"
    usage_dir = hermes_home / "usage"
    usage_dir.mkdir(parents=True, exist_ok=True)
    write_hermes_config(
        hermes_home, mcp_script, args.model,
        task_seed, state_file, call_log, args.scripts_dir,
    )
    env_path = write_hermes_env(hermes_home, key_val)

    runs: list[dict] = []
    try:
        for rep in range(1, args.reps + 1):
            for lesson in lessons:
                slug = lesson["slug"]
                state_file.unlink(missing_ok=True)
                call_log.unlink(missing_ok=True)
                task_seed.write_text(
                    json.dumps({"lessons": [lesson]}, ensure_ascii=False),
                    encoding="utf-8",
                )
                usage_file = usage_dir / f"v2_rep{rep}_{slug}.json"
                usage_file.unlink(missing_ok=True)

                before_aud = audit_one(
                    slug, str(lesson.get("topic") or ""),
                    str(lesson.get("level") or ""),
                    str(lesson.get("next_review") or ""),
                    str(lesson.get("content") or ""),
                )
                prompt = build_prompt(lesson, before_aud["flags"], today, suggested_nxt)
                cmd = [
                    args.hermes_bin,
                    "-m", args.model,
                    "--provider", "openai-api",
                ]
                if args.toolsets:
                    cmd += ["-t", args.toolsets]
                cmd += ["--usage-file", str(usage_file), "-z", prompt]

                env = os.environ.copy()
                env["HERMES_HOME"] = str(hermes_home)
                env["PILOT_SEED_FILE"] = str(task_seed)
                env["PILOT_STATE_FILE"] = str(state_file)
                env["PILOT_CALL_LOG"] = str(call_log)
                env["CHABA_SCRIPTS_DIR"] = args.scripts_dir
                env["OPENAI_API_KEY"] = key_val

                t0 = time.time()
                err = None
                stdout_tail = ""
                try:
                    p = subprocess.run(
                        cmd, capture_output=True, text=True,
                        timeout=args.timeout, cwd=str(hermes_home), env=env,
                    )
                    stdout_tail = (p.stdout or "").strip()[-400:]
                    if p.returncode != 0:
                        err = f"exit={p.returncode}: {(p.stderr or '').strip()[-240:]}"
                except subprocess.TimeoutExpired:
                    err = f"timeout {args.timeout}s"
                lat = round(time.time() - t0, 2)

                calls = []
                if call_log.exists():
                    for line in call_log.read_text(encoding="utf-8").splitlines():
                        if line.strip():
                            calls.append(json.loads(line))
                after_rec = None
                if state_file.exists():
                    st = json.loads(state_file.read_text(encoding="utf-8"))
                    after_rec = (st.get("lessons") or {}).get(slug)
                ver = verify_run(lesson, calls, after_rec, audit_one, today, max_nxt)
                usage = _extract_usage(usage_file)
                print(
                    f"[rep {rep}/{args.reps}] {slug} ({'syn-R4' if lesson.get('synthetic_r4') else 'real'}) "
                    f"{'PASS' if ver['pass'] else 'FAIL'} lat={lat:.1f}s "
                    f"flags={ver['flags_before']}->{ver['flags_after']} "
                    f"tools={[c.get('tool') for c in calls]} unsol={ver['no_unsolicited_body_edit']} "
                    f"thai={ver['thai_preserved']} err={err or 'none'}",
                    flush=True,
                )
                runs.append({
                    "rep": rep,
                    "slug": slug,
                    "topic": lesson.get("topic", ""),
                    "synthetic_r4": bool(lesson.get("synthetic_r4")),
                    "latency_s": lat,
                    "error": err,
                    "stdout_tail": stdout_tail,
                    "call_count": len(calls),
                    "tools_called": [c.get("tool") for c in calls],
                    "usage": usage,
                    "verify": ver,
                })
    finally:
        env_path.unlink(missing_ok=True)

    real_runs = [r for r in runs if not r["synthetic_r4"]]
    syn_runs = [r for r in runs if r["synthetic_r4"]]
    report = {
        "version": "v2-surgical",
        "date": today,
        "host": os.uname().nodename,
        "hermes_home": str(hermes_home),
        "model": args.model,
        "litellm_base": LITELLM_BASE,
        "key_alias": key_alias,
        "toolsets": args.toolsets,
        "reps": args.reps,
        "seed_meta": [
            {
                "slug": l["slug"],
                "topic": l.get("topic", ""),
                "synthetic_r4": bool(l.get("synthetic_r4")),
                "level_before": l.get("level", ""),
                "next_review_before": l.get("next_review", ""),
            }
            for l in lessons
        ],
        "summary": {
            "all": _summarize(runs),
            "real_live": _summarize(real_runs),
            "synthetic_r4": _summarize(syn_runs),
        },
        "runs": runs,
    }
    out_prefix = Path(args.out_prefix)
    out_prefix.parent.mkdir(parents=True, exist_ok=True)
    out_prefix.with_suffix(".json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    write_markdown(out_prefix.with_suffix(".md"), report)
    print(f"[pilot-v2] wrote {out_prefix}.json and {out_prefix}.md (temp .env deleted)", flush=True)


if __name__ == "__main__":
    main()

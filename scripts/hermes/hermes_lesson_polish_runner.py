#!/usr/bin/env python3
"""Bounded Hermes runner for Chaba's executor=hermes lane.

Invoked by runner-agent.py (`start_hermes_lane`) with HERMES_LANES=1.
Strictly scoped to ALLOWED_TASKS = {"lesson_polish", "summary",
"structured_extract"} — fails closed on any unknown task class.
lesson_polish is the MCP-tool class — it defaults to shadow-only dry-run
(HERMES_LIVE_UPSERT=0) and only posts live `POST {board_api}/lesson
{op: "upsert"}` writes when explicitly opted in via --live-upsert or
HERMES_LIVE_UPSERT=1 AND every deterministic verification check in
verify_run() passes. summary/structured_extract are the bounded
zero-toolset text classes (run_bounded — live-admitted after the
2027-01-01 shadow parity eval, card
hermes-lane-expansion-eval-admit-bounded-e4923a); they have no mutation
surface, so the artifact/verdict IS the deliverable.

Never touches ~/.hermes/config.yaml or ~/.hermes/kanban.db (always runs
inside an isolated per-task HERMES_HOME=<out_dir>/hermes_home and scrubs
.env in finally). Never calls op=delete. Never logs secret values.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import date, timedelta
from pathlib import Path

ALLOWED_TASKS = {"lesson_polish", "summary", "structured_extract"}
# Bounded non-git text classes (hermes-lane-expansion-eval-admit-bounded):
# prompt in -> single `hermes -z` oneshot with -t "" (zero toolsets) ->
# deterministic kk_mac-style verifier -> artifact under the task dir.
# No MCP, no live mutation surface — the artifact IS the deliverable.
BOUNDED_TASKS = {"summary", "structured_extract"}
BOUNDED_MAX_PROMPT_CHARS = 6000
BOUNDED_DEFAULT_MODEL = "gemini-3.5-flash-lite"
# repo-relative roots the bounded artifact may mirror under — mirrors
# kk_mac_executor.ARTIFACT_ROOTS with a hermes lane prefix added.
BOUNDED_ARTIFACT_ROOTS = ("evals/hermes-lane/out/", "evals/kk-mac-lane/out/",
                          "reports/", "docs/reports/")
POLISH_FLAG_PREFIXES = ("R1:", "R3:", "R4:")
DEFAULT_BOARD_API = "https://idc03.taila0626a.ts.net:10000"


def _load_mod(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    if not spec or not spec.loader:
        raise RuntimeError(f"cannot load module {name} from {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _fetch_flagged_lessons(board_api: str, audit_one, max_lessons: int) -> list[dict]:
    url = board_api.rstrip("/") + "/lesson"
    req = urllib.request.Request(
        url,
        data=json.dumps({"op": "list", "content": 1, "source": "wiki"}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=90) as r:
        data = json.loads(r.read().decode("utf-8"))
    items = data.get("lessons") or data.get("items") or (
        data if isinstance(data, list) else [])
    flagged = []
    for rec in items:
        if not isinstance(rec, dict):
            continue
        slug = str(rec.get("slug") or rec.get("id") or "").strip()
        if not slug:
            continue
        topic = str(rec.get("topic") or rec.get("title") or "")
        level = str(rec.get("level") or "")
        nxt = str(rec.get("next_review") or "")
        content = str(rec.get("content") or "")
        aud = audit_one(slug, topic, level, nxt, content)
        if any(f.startswith(POLISH_FLAG_PREFIXES) for f in aud["flags"]):
            flagged.append({
                "slug": slug,
                "topic": topic,
                "level": level,
                "source": str(rec.get("source") or "").strip(),
                "next_review": nxt,
                "content": content,
                "flags_seed": aud["flags"],
            })
            if len(flagged) >= max_lessons:
                break
    return flagged


def _live_upsert(board_api: str, rec: dict) -> tuple[bool, str]:
    url = board_api.rstrip("/") + "/lesson"
    payload = {
        "from": "chaba",
        "topic": rec["topic"],
        "level": rec["level"],
        "next_review": rec["next_review"],
        "content": rec["content"],
        "format": "wikitext",
        "no_th": True,
    }
    if rec.get("source"):
        payload["source"] = rec["source"]
    req = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=45) as r:
            return (200 <= r.status < 300), f"HTTP {r.status}"
    except urllib.error.HTTPError as e:
        return False, f"HTTP {e.code}"
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"


def _write_result_md(path: Path, verdict: dict) -> None:
    lines = [
        f"# Hermes lesson-polish run — {verdict['date']}",
        "",
        f"- **Card:** `{verdict['card_id'] or '(none)'}` · **Task class:** `{verdict['task_class']}`",
        f"- **Mode:** `{verdict['mode']}` (live upsert only when `HERMES_LIVE_UPSERT=1` / `--live-upsert`)",
        f"- **Model / Key alias:** `{verdict['model']}` (`{verdict['key_alias']}`)",
        f"- **Score:** `{verdict['passed']}/{verdict['total']}` passed · `{verdict['failed']}` failed · `{verdict['upserted']}` live upserted",
        "",
        "| Slug | Flags Before | Flags After | Tools | Pass | Upserted | Latency | Note |",
        "|---|---|---|---|---|---|---:|---|",
    ]
    for r in verdict["results"]:
        v = r["verify"]
        lines.append(
            f"| `{r['slug']}` | `{','.join(v['flags_before'])}` | "
            f"`{','.join(v['flags_after']) or 'CLEAN'}` | "
            f"`{','.join(r['tools_called'])}` | "
            f"{'PASS' if v['pass'] else 'FAIL'} | "
            f"{'yes' if r.get('upserted') else 'no'} | "
            f"{r['latency_s']:.1f}s | {str(r.get('error') or v.get('shadow_summary') or '')[:80]} |"
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _load_kk_mac_executor(scripts_dir: Path):
    """Load scripts/devnest/kk_mac_executor.py for its deterministic
    verify()/artifact contract — the SAME verifier the kk_mac_local lane
    uses, so bounded-class parity is judged identically."""
    return _load_mod(
        "kk_mac_executor",
        scripts_dir / "devnest" / "kk_mac_executor.py",
    )


def _bounded_artifact_allowed(path: str) -> bool:
    p = (path or "").strip().lstrip("/")
    if not p or ".." in p.split("/") or p.startswith("/"):
        return False
    return any(p == r.rstrip("/") or p.startswith(r)
               for r in BOUNDED_ARTIFACT_ROOTS)


def _write_bounded_config(hermes_home: Path, model: str,
                          base_url: str) -> None:
    """Minimal HERMES_HOME for bounded classes: model routing only, zero
    mcp_servers — combined with `-t ""` the oneshot has no tool surface
    at all (pure prompt -> response)."""
    hermes_home.mkdir(parents=True, exist_ok=True)
    cfg = (
        f"model:\n"
        f"  default: \"{model}\"\n"
        f"  base_url: \"{base_url}\"\n"
        f"  provider: \"openai-api\"\n"
    )
    (hermes_home / "config.yaml").write_text(cfg, encoding="utf-8")


def _read_prompt_arg(args) -> str:
    if args.prompt_file:
        return Path(args.prompt_file).read_text(encoding="utf-8")
    return args.prompt or ""


def _load_expect(path: str) -> dict:
    if not path:
        return {}
    try:
        v = json.loads(Path(path).read_text(encoding="utf-8"))
        return v if isinstance(v, dict) else {}
    except Exception:
        return {}


def run_bounded(args, pilot_mod, out_dir: Path) -> int:
    """summary/structured_extract: one zero-toolset hermes -z call,
    verified by the shared kk_mac verifier. Live-admitted bounded lane —
    there is no mutation surface; the durable outputs are
    hermes_bounded_result.json + verdict.json (+ artifact mirror), and
    runner-agent's finish posts the response to card comms."""
    tc = args.task_class
    prompt = _read_prompt_arg(args).strip()
    if not prompt:
        print("hermes runner: bounded task requires --prompt/--prompt-file",
              file=sys.stderr)
        return 2
    if len(prompt) > BOUNDED_MAX_PROMPT_CHARS:
        print(f"hermes runner: prompt exceeds {BOUNDED_MAX_PROMPT_CHARS} "
              "chars (bounded read-only lane limit)", file=sys.stderr)
        return 2
    art = str(args.artifact or "").strip()
    if art and not _bounded_artifact_allowed(art):
        print(f"hermes runner: artifact {art!r} outside the bounded roots "
              f"{BOUNDED_ARTIFACT_ROOTS}", file=sys.stderr)
        return 2
    expect = _load_expect(args.expect_file)
    model = str(args.model or BOUNDED_DEFAULT_MODEL).strip()

    repo_root = Path(args.repo_root)
    scripts_dir = repo_root / "scripts"
    kme = _load_kk_mac_executor(scripts_dir)

    hermes_home = (Path(args.hermes_home) if args.hermes_home
                   else out_dir / "hermes_home_bounded")
    usage_dir = hermes_home / "usage"
    usage_dir.mkdir(parents=True, exist_ok=True)
    usage_file = usage_dir / "run.json"
    usage_file.unlink(missing_ok=True)

    key_alias, key_val = pilot_mod.resolve_working_key(model)
    _write_bounded_config(hermes_home, model, pilot_mod.LITELLM_BASE)
    env_path = hermes_home / ".env"
    env_path.write_text(f"OPENAI_API_KEY={key_val}\n", encoding="utf-8")
    os.chmod(env_path, 0o600)

    if tc == "structured_extract":
        task_prompt = (
            "You are a bounded structured-extraction worker. Complete the "
            "task below and respond with a single JSON object only — no "
            "preamble, no markdown fences.\n\n" + prompt)
    else:
        task_prompt = (
            "You are a bounded summarization worker. Complete the task "
            "below and respond with concise plain text.\n\n" + prompt)

    cmd = [
        args.hermes_bin,
        "-m", model,
        "--provider", "openai-api",
        "-t", "",
        "--usage-file", str(usage_file),
        "-z", task_prompt,
    ]
    env = os.environ.copy()
    env["HERMES_HOME"] = str(hermes_home)
    env["OPENAI_API_KEY"] = key_val

    t0 = time.time()
    err = None
    p = None
    try:
        p = subprocess.run(
            cmd, capture_output=True, text=True,
            timeout=args.timeout or 300, cwd=str(hermes_home), env=env,
        )
        if p.returncode != 0:
            err = f"exit={p.returncode}: {(p.stderr or '').strip()[-240:]}"
    except subprocess.TimeoutExpired:
        err = f"timeout {args.timeout or 300}s"
    except Exception as e:
        err = f"{type(e).__name__}: {e}"
    lat = round(time.time() - t0, 2)
    response = (p.stdout or "").strip() if p is not None else ""
    try:
        env_path.unlink(missing_ok=True)
    except OSError:
        pass

    ver = kme.verify(tc, response, expect)
    usage = pilot_mod._extract_usage(usage_file)
    passed = 1 if ver["verdict"] == "pass" else 0
    result = {
        "executor": "hermes",
        "card": args.card_id,
        "task_class": tc,
        "mode": "bounded-live",
        "model": model,
        "key_alias": key_alias,
        "latency_s": lat,
        "error": err,
        "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
        "prompt_chars": len(prompt),
        "artifact": art or None,
        "expect": expect,
        "usage": usage,
        "response": response[:20000],
        "verify": ver,
    }
    (out_dir / "hermes_bounded_result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    if art:
        try:
            dest = out_dir / "artifact" / art
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(json.dumps(result, ensure_ascii=False,
                                       indent=2) + "\n",
                            encoding="utf-8")
        except OSError:
            pass
    verdict = {
        "ok": ver["verdict"] == "pass" and err is None,
        "date": date.today().isoformat(),
        "card_id": args.card_id,
        "task_class": tc,
        "mode": "bounded-live",
        "model": model,
        "key_alias": key_alias,
        "total": 1,
        "passed": passed,
        "failed": 1 - passed,
        "upserted": 0,
        "latency_s": lat,
        "error": err,
        "verify": ver,
        "results": [result],
    }
    (out_dir / "verdict.json").write_text(
        json.dumps(verdict, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    rc = 0 if verdict["ok"] else 1
    (out_dir / "exit_code").write_text(f"{rc}\n", encoding="utf-8")
    return rc


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--task-class", default="lesson_polish")
    ap.add_argument("--card-id", default="")
    ap.add_argument("--prompt", default="")
    ap.add_argument("--prompt-file", default="")
    ap.add_argument("--expect-file", default="")
    ap.add_argument("--artifact", default="")
    ap.add_argument("--hermes-home", default="",
                    help="bounded classes only: reuse an existing "
                         "HERMES_HOME (eval batches share one bootstrap)")
    ap.add_argument("--board-api", default=os.environ.get("BOARD_API", DEFAULT_BOARD_API))
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--repo-root", default=str(Path(__file__).resolve().parents[2]))
    ap.add_argument("--hermes-bin", default=str(Path.home() / ".local/bin/hermes"))
    ap.add_argument("--model", default=os.environ.get("HERMES_MODEL", "gemini-3.5-flash-lite"))
    ap.add_argument("--toolsets", default="mcp-lesson-polish-shadow")
    ap.add_argument("--max-lessons", type=int, default=30)
    ap.add_argument("--seed-file", default="")
    ap.add_argument("--timeout", type=int, default=120)
    ap.add_argument("--live-upsert", action="store_true",
                    default=os.environ.get("HERMES_LIVE_UPSERT", "0") == "1")
    args = ap.parse_args()

    if args.task_class not in ALLOWED_TASKS:
        print(f"hermes runner: unsupported task_class={args.task_class!r} "
              f"(allowed: {sorted(ALLOWED_TASKS)})", file=sys.stderr)
        return 2
    if args.task_class in BOUNDED_TASKS:
        # Bounded classes need only the pilot module (key resolution +
        # usage extraction) — no lesson audit/MCP machinery.
        out_dir = Path(args.out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        pilot_mod = _load_mod(
            "hermes_polish_pilot",
            Path(args.repo_root) / "scripts" / "bench"
            / "hermes-lesson-polish-pilot.py",
        )
        return run_bounded(args, pilot_mod, out_dir)
    if args.seed_file and args.live_upsert:
        print("hermes runner: --seed-file is strictly shadow-only "
              "(cannot combine with --live-upsert / HERMES_LIVE_UPSERT=1)",
              file=sys.stderr)
        return 2

    repo_root = Path(args.repo_root)
    scripts_dir = repo_root / "scripts"
    pilot_mod = _load_mod(
        "hermes_polish_pilot",
        scripts_dir / "bench" / "hermes-lesson-polish-pilot.py",
    )
    audit_mod = _load_mod("lessons_audit", scripts_dir / "lessons-audit.py")
    mcp_script = scripts_dir / "bench" / "hermes_lesson_polish_mcp.py"
    if not mcp_script.is_file():
        print(f"hermes runner: missing {mcp_script}", file=sys.stderr)
        return 2

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    hermes_home = out_dir / "hermes_home"
    state_file = hermes_home / "shadow_state.json"
    call_log = hermes_home / "calls.jsonl"
    task_seed = hermes_home / "current_seed.json"
    usage_dir = hermes_home / "usage"
    usage_dir.mkdir(parents=True, exist_ok=True)

    today_dt = date.today()
    today = today_dt.isoformat()
    suggested_nxt = (today_dt + timedelta(days=21)).isoformat()
    max_nxt = (today_dt + timedelta(days=92)).isoformat()
    mode = "live-upsert" if args.live_upsert else "shadow"

    key_alias, key_val = pilot_mod.resolve_working_key(args.model)
    pilot_mod.write_hermes_config(
        hermes_home, mcp_script, args.model,
        task_seed, state_file, call_log, str(scripts_dir),
    )
    env_path = pilot_mod.write_hermes_env(hermes_home, key_val)

    if args.seed_file:
        root_resolved = repo_root.resolve()
        seed_path = (repo_root / args.seed_file).resolve()
        if root_resolved not in seed_path.parents or not seed_path.is_file():
            print(f"hermes runner: invalid or missing --seed-file={args.seed_file!r}",
                  file=sys.stderr)
            return 2
        seed_data = json.loads(seed_path.read_text(encoding="utf-8"))
        raw_lessons = seed_data.get("lessons") or []
        lessons = []
        for rec in raw_lessons[:args.max_lessons]:
            if not isinstance(rec, dict):
                continue
            item = dict(rec)
            if not item.get("flags_seed"):
                aud = audit_mod.audit_one(
                    str(item.get("slug") or item.get("id") or ""),
                    str(item.get("topic") or item.get("title") or ""),
                    str(item.get("level") or ""),
                    str(item.get("next_review") or ""),
                    str(item.get("content") or ""),
                )
                item["flags_seed"] = aud["flags"]
            lessons.append(item)
    else:
        lessons = _fetch_flagged_lessons(args.board_api, audit_mod.audit_one, args.max_lessons)
    results: list[dict] = []
    upserted = 0
    try:
        for lesson in lessons:
            slug = lesson["slug"]
            state_file.unlink(missing_ok=True)
            call_log.unlink(missing_ok=True)
            task_seed.write_text(
                json.dumps({"lessons": [lesson]}, ensure_ascii=False),
                encoding="utf-8",
            )
            usage_file = usage_dir / f"{slug}.json"
            usage_file.unlink(missing_ok=True)
            prompt = pilot_mod.build_prompt(
                lesson, lesson["flags_seed"], today, suggested_nxt)
            cmd = [
                args.hermes_bin,
                "-m", args.model,
                "--provider", "openai-api",
                "-t", args.toolsets,
                "--usage-file", str(usage_file),
                "-z", prompt,
            ]
            env = os.environ.copy()
            env["HERMES_HOME"] = str(hermes_home)
            env["PILOT_SEED_FILE"] = str(task_seed)
            env["PILOT_STATE_FILE"] = str(state_file)
            env["PILOT_CALL_LOG"] = str(call_log)
            env["CHABA_SCRIPTS_DIR"] = str(scripts_dir)
            env["OPENAI_API_KEY"] = key_val

            t0 = time.time()
            err = None
            try:
                p = subprocess.run(
                    cmd, capture_output=True, text=True,
                    timeout=args.timeout, cwd=str(hermes_home), env=env,
                )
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
            ver = pilot_mod.verify_run(
                lesson, calls, after_rec, audit_mod.audit_one, today, max_nxt)

            did_upsert = False
            upsert_note = ""
            if args.live_upsert and ver["pass"] and after_rec:
                ok_u, upsert_note = _live_upsert(args.board_api, after_rec)
                did_upsert = ok_u
                if ok_u:
                    upserted += 1
                else:
                    ver["pass"] = False
                    err = f"live_upsert failed: {upsert_note}"

            results.append({
                "slug": slug,
                "latency_s": lat,
                "error": err,
                "tools_called": [c.get("tool") for c in calls],
                "upserted": did_upsert,
                "upsert_note": upsert_note,
                "usage": pilot_mod._extract_usage(usage_file),
                "verify": ver,
            })
    finally:
        env_path.unlink(missing_ok=True)

    passed = sum(1 for r in results if r["verify"]["pass"])
    failed = len(results) - passed
    verdict = {
        "ok": failed == 0,
        "date": today,
        "card_id": args.card_id,
        "task_class": args.task_class,
        "mode": mode,
        "seed_file": args.seed_file or None,
        "model": args.model,
        "key_alias": key_alias,
        "total": len(results),
        "passed": passed,
        "failed": failed,
        "upserted": upserted,
        "results": results,
    }
    (out_dir / "verdict.json").write_text(
        json.dumps(verdict, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    _write_result_md(out_dir / "result.md", verdict)
    rc = 0 if failed == 0 else 1
    (out_dir / "exit_code").write_text(f"{rc}\n", encoding="utf-8")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())

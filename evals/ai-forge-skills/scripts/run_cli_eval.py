#!/usr/bin/env python3
"""Run one instrumented CLI eval for ai-forge-skills iteration 3.

Uses `opencode run --format json`, whose step_finish event carries real token
counts and cost. Raw JSONL stays in /tmp; only sanitized artifacts are written
to the repo iteration directory. No skill text is copied into the repo.
"""

import argparse
import json
import shutil
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IT = ROOT / "iteration-3"
FIX = ROOT / "fixtures"
RAW = Path("/tmp/opencode/ai-forge-cli-raw")
WORK = Path("/tmp/opencode/ai-forge-cli")

SKILLS = {
    4: "/tmp/opencode/ai-forge/ansible-collection-standards/module/commands/ansible-cop-review.md",
    5: "/tmp/opencode/ai-forge/ansible-content-development/module/skills/write-content/SKILL.md",
    6: "/tmp/opencode/ai-forge/ansible-collection-sdlc/module/skills/security-scan/SKILL.md",
}
FIXTURE_SRC = {
    4: FIX / "cop-heldout/role",
    5: FIX / "write-content-heldout",
    6: FIX / "security-heldout/scanme",
}
FIXTURE_DEST = {
    4: Path("fixtures/cop-heldout/role"),
    5: Path("fixtures/write-content-heldout"),
    6: Path("fixtures/security-heldout/scanme"),
}
OUTPUT_NAME = {4: "review.md", 5: "tasks.yml", 6: "security-report.md"}
OUTPUT_HINT = {
    4: "Write your review to outputs/review.md.",
    5: "Write the task file to outputs/tasks.yml.",
    6: "Write your security report to outputs/security-report.md.",
}


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("eval_id", type=int, choices=(4, 5, 6))
    ap.add_argument("config", choices=("with_skill", "baseline"))
    ap.add_argument("seed", type=int, choices=(1, 2, 3))
    ap.add_argument("--model", default="litellm/gemini-2.5-flash")
    ap.add_argument("--timeout", type=int, default=240)
    args = ap.parse_args()

    evals = json.loads((ROOT / "evals.json").read_text())["evals"]
    ev = next(e for e in evals if e["id"] == args.eval_id)
    tag = f"eval-{args.eval_id}-{args.config}-seed-{args.seed}"
    ws = WORK / tag
    if ws.exists():
        shutil.rmtree(ws)
    (ws / FIXTURE_DEST[args.eval_id]).parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(FIXTURE_SRC[args.eval_id], ws / FIXTURE_DEST[args.eval_id])
    (ws / "outputs").mkdir()
    output_abs = ws / "outputs" / OUTPUT_NAME[args.eval_id]
    hint = OUTPUT_HINT[args.eval_id].replace("outputs/", f"{ws}/outputs/")
    base_prompt = ev["prompt"] + "\n" + hint + "\nUse these exact absolute paths; do not change them.\n"

    skill_pointer = None
    if args.config == "with_skill":
        shutil.copy2(SKILLS[args.eval_id], ws / "SKILL.md")
        skill_pointer = SKILLS[args.eval_id]
        prompt = (
            f"Read {ws}/SKILL.md first and follow its workflow exactly.\n\n" + base_prompt
        )
    else:
        prompt = base_prompt

    RAW.mkdir(parents=True, exist_ok=True)
    raw_path = RAW / f"{tag}.jsonl"
    err_path = RAW / f"{tag}.stderr.txt"
    cmd = [
        "opencode", "run", "--format", "json", "--auto",
        "--model", args.model, "--dir", str(ws), "--title", tag, prompt,
    ]
    started_at = now()
    t0 = time.monotonic()
    try:
        proc = subprocess.run(cmd, cwd=ws, capture_output=True, text=True, timeout=args.timeout)
        rc = proc.returncode
        stdout, stderr = proc.stdout, proc.stderr
    except subprocess.TimeoutExpired as exc:
        stdout = exc.stdout or b""
        stderr = exc.stderr or b""
        if isinstance(stdout, bytes):
            stdout = stdout.decode("utf-8", errors="replace")
        if isinstance(stderr, bytes):
            stderr = stderr.decode("utf-8", errors="replace")
        rc, stderr = 124, stderr + "\nTIMEOUT"
    duration = time.monotonic() - t0
    raw_path.write_text(stdout)
    err_path.write_text(stderr)

    events = []
    texts = []
    usage = None
    cost = None
    session_id = None
    tool_events = []
    for line in stdout.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        events.append(event.get("type", "?"))
        session_id = session_id or event.get("sessionID")
        part = event.get("part") or {}
        ptype = part.get("type", "")
        if ptype == "text":
            texts.append(part.get("text", ""))
        elif "tool" in ptype:
            tool_events.append({"event": event.get("type"), "part": ptype,
                                "tool": part.get("tool") or part.get("name")})
        if ptype == "step-finish":
            usage = part.get("tokens") or usage
            cost = part.get("cost", cost)

    run_dir = IT / f"eval-{args.eval_id}" / args.config / f"run-{args.seed}"
    out_dir = run_dir / "outputs"
    out_dir.mkdir(parents=True, exist_ok=True)

    output_file = output_abs
    if output_file.exists():
        shutil.copy2(output_file, out_dir / OUTPUT_NAME[args.eval_id])
        output_error = None
    else:
        stray = Path("/tmp/opencode/outputs") / OUTPUT_NAME[args.eval_id]
        if stray.exists():
            shutil.copy2(stray, out_dir / OUTPUT_NAME[args.eval_id])
            output_error = f"output written to wrong path {stray} (copied for grading)"
        else:
            (out_dir / OUTPUT_NAME[args.eval_id]).write_text("")
            output_error = "model did not write the expected output file"

    diff = subprocess.run(
        ["diff", "-r", str(FIXTURE_SRC[args.eval_id]),
         str(ws / FIXTURE_DEST[args.eval_id])],
        capture_output=True, text=True,
    )
    (out_dir / "fixture-diff.txt").write_text(diff.stdout)

    tokens_in = (usage or {}).get("input", 0)
    tokens_out = (usage or {}).get("output", 0)
    reasoning = (usage or {}).get("reasoning", 0)
    total_tokens = (usage or {}).get("total") or (tokens_in + tokens_out + reasoning)
    timing = {
        "total_tokens": total_tokens,
        "duration_ms": int(duration * 1000),
        "total_duration_seconds": round(duration, 3),
        "cost": cost,
        "usage": usage,
        "executor_start": started_at,
        "executor_end": now(),
        "note": "Measured by opencode run --format json step_finish; raw JSONL kept in /tmp.",
    }
    (run_dir / "timing.json").write_text(json.dumps(timing, indent=2) + "\n")
    (out_dir / "metrics.json").write_text(json.dumps({
        "tool_event_count": len(tool_events),
        "tool_events": tool_events,
        "errors_encountered": 0 if rc == 0 and output_error is None else 1,
        "output_chars": len(output_file.read_text()) if output_file.exists() else 0,
        "note": output_error or "CLI run completed",
    }, indent=2) + "\n")
    (run_dir / "eval_metadata.json").write_text(json.dumps({
        "eval_id": args.eval_id,
        "config": args.config,
        "seed": args.seed,
        "model": args.model,
        "session_id": session_id,
        "skill_pointer": skill_pointer,
        "prompt": base_prompt,
        "assertions": ev["expectations"],
        "raw_jsonl": str(raw_path),
        "return_code": rc,
    }, indent=2) + "\n")
    transcript = (
        f"# Transcript — eval-{args.eval_id} {args.config} run-{args.seed}\n\n"
        f"- Model: `{args.model}`\n"
        f"- Config: {args.config} ({'skill file read from workspace' if skill_pointer else 'no skill file in workspace'})\n"
        f"- Prompt: {prompt.strip()}\n"
        f"- Raw JSONL: `{raw_path}` (kept outside the repo)\n"
        f"- Event types: {', '.join(sorted(set(events)))}\n"
        f"- Tool events: {len(tool_events)}\n"
        f"- Tokens: input={tokens_in}, output={tokens_out}, reasoning={reasoning}, total={total_tokens}\n"
        f"- Cost: {cost}\n"
        f"- Duration: {duration:.3f}s\n\n"
        "## Model text\n\n" + "\n\n".join(texts) + "\n"
    )
    (run_dir / "transcript.md").write_text(transcript)
    print(json.dumps({
        "eval": args.eval_id, "config": args.config, "seed": args.seed,
        "rc": rc, "tokens": total_tokens, "duration_s": round(duration, 3),
        "cost": cost, "output_error": output_error,
    }))


if __name__ == "__main__":
    main()

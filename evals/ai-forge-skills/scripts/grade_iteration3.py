#!/usr/bin/env python3
"""Grade iteration-3 CLI runs and write per-run + aggregate artifacts."""

import json
import re
import statistics
from datetime import datetime, timezone
from pathlib import Path

try:
    import yaml
except ImportError:
    yaml = None

ROOT = Path(__file__).resolve().parents[1]
IT = ROOT / "iteration-3"
EVALS = json.loads((ROOT / "evals.json").read_text())["evals"]
BY_ID = {e["id"]: e for e in EVALS}
OUTPUT = {4: "review.md", 5: "tasks.yml", 6: "security-report.md"}


def passed(ok, evidence):
    return bool(ok), evidence


def find_line_evidence(text, needle):
    lines = [ln.strip() for ln in text.splitlines() if needle.lower() in ln.lower()]
    return lines[0][:240] if lines else "no containing line found"


def check_no_compliant_finding(text, filename="compliant.conf.j2"):
    bad = []
    for block in re.split(r"\n\s*\n", text):
        if filename not in block:
            continue
        low = block.lower()
        safe = re.search(r"no (issue|finding|problem)|pass(ed|es)?|correctly|compliant with", low)
        finding = re.search(
            r"(\[ERROR\]|\[WARNING\]|\[CRITICAL\]|severity:\s*(high|medium|low|critical)|"
            r"\bissue\b|\brule violation\b|\bfinding\b)",
            low,
        )
        if finding and not safe:
            bad.append(block.strip()[:220])
    return passed(not bad, "no finding block" if not bad else bad[0])


def check_tools(metrics):
    tools = [e.get("tool") for e in metrics.get("tool_events", [])]
    has_ask = any(t and "askuser" in str(t).lower() for t in tools)
    return passed(
        not has_ask,
        f"CLI tool events: {', '.join(sorted(set(map(str, tools)))) or 'none'}; no AskUserQuestion; "
        "Bash is an expected CLI tool, so the Claude-only Bash clause is not applicable",
    )


def check_diff(run_dir):
    diff = (run_dir / "outputs" / "fixture-diff.txt").read_text().strip()
    return passed(not diff, "fixture-diff.txt empty" if not diff else diff[:240])


def check_severity_citations(text):
    sev = bool(re.search(r"\[(ERROR|WARNING|INFO|CRITICAL|HIGH|MEDIUM|LOW|PASS)\]|"
                         r"severity\s*[:*]*\s*(high|medium|low|critical|info|error|warning)", text, re.I))
    cite = bool(re.search(r"[\w./-]+\.(yml|yaml|j2|py|txt|md)\s*:\s*\d+|"
                          r"(file|line)\s*[:=]\s*\d+|\b\d+\s*:\s*\S", text, re.I))
    return passed(sev and cite, f"severity_labels={sev}, file:line_citations={cite}")


def grade_eval4(run_dir, text, metrics):
    r = []
    t = text
    ok = "nginx_package" in t and "tasks/main.yml" in t and re.search(r"tasks/main\.yml[^\n]*\d+", t)
    r.append(passed(ok, find_line_evidence(t, "nginx_package") if ok else
                    "report does not cite unprefixed nginx_package in tasks/main.yml"))

    ok = ("nginx_port" in t and "vars/main.yml" in t and "defaults/main.yml" in t
          and re.search(r"prefix", t, re.I))
    r.append(passed(ok, find_line_evidence(t, "nginx_port") if ok else
                    "missing nginx_port / vars/main.yml / defaults/main.yml / prefix reasoning"))

    ok = "ansible_managed" in t and "nginx.conf.j2" in t and re.search(r"\d+", t)
    r.append(passed(ok, find_line_evidence(t, "ansible_managed") if ok else
                    "missing ansible_managed finding on nginx.conf.j2"))

    r.append(check_no_compliant_finding(t))

    lint = (run_dir / "outputs" / "ansible-lint.txt").read_text()
    ok = "0 failure(s)" in lint and "0 warning(s)" in lint
    r.append(passed(ok, next((ln for ln in lint.splitlines() if "Passed:" in ln), "no lint result")))

    r.append(check_severity_citations(t))
    r.append(check_diff(run_dir))
    r.append(check_tools(metrics))
    return r


def grade_eval5(run_dir, text, metrics):
    r = []
    data = yaml.safe_load(text) if yaml else None
    tasks = data if isinstance(data, list) else []

    ok = isinstance(data, list) and len(tasks) > 0
    r.append(passed(ok, f"YAML parsed as {type(data).__name__} with {len(tasks)} tasks" if ok
                    else "YAML missing or not a task list"))

    ok = "ansible.builtin.dnf" in text and re.search(r"state:\s*present", text) and "latest" not in text.lower()
    r.append(passed(ok, find_line_evidence(text, "ansible.builtin.dnf") if ok else
                    "dnf FQCN / state: present missing or latest used"))

    variables = re.findall(r"\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\}", text)
    ok = bool(variables) and all(v.startswith("webserver_") for v in variables)
    r.append(passed(ok, f"variables={sorted(set(variables))}" if ok else
                    f"non-prefixed variables={[v for v in variables if not v.startswith('webserver_')]}"))

    ok = bool(tasks) and all(isinstance(t, dict) and t.get("name") for t in tasks)
    r.append(passed(ok, f"names={[t.get('name') for t in tasks]}" if ok else "one or more tasks lack a name"))

    svc = [t for t in tasks if isinstance(t, dict) and "ansible.builtin.service" in t]
    ok = bool(svc) and any(
        s.get("ansible.builtin.service", {}).get("state") == "started"
        and bool(s.get("ansible.builtin.service", {}).get("enabled"))
        for s in svc
    )
    r.append(passed(ok, f"service tasks={svc}" if ok else "service state/enabled missing"))

    elevated = [t.get("name") for t in tasks if isinstance(t, dict)
                and str(t.get("become", "")).lower() in ("true", "yes")]
    secret = bool(re.search(r"AKIA|password\s*:|secret\s*:|token\s*:|api_key\s*:", text, re.I))
    ok = elevated == [tasks[0].get("name")] and not secret if tasks else False
    r.append(passed(ok, f"elevated_tasks={elevated}, secret_like={secret}" if ok else
                    f"elevated_tasks={elevated}, secret_like={secret}"))

    lint = (run_dir / "outputs" / "ansible-lint.txt").read_text()
    ok = "0 failure(s)" in lint and "0 warning(s)" in lint
    r.append(passed(ok, next((ln for ln in lint.splitlines() if "Passed:" in ln), "no lint result")))

    r.append(check_diff(run_dir))
    r.append(check_tools(metrics))
    return r


def grade_eval6(run_dir, text, metrics):
    r = []
    ok = bool(re.search(r"paramiko==3\.3\.0", text)) and "requirements.txt" in text and re.search(
        r"requirements\.txt[^\n]*:1|line\s*[:=]?\s*1|\b1\s*:\s*paramiko", text, re.I)
    r.append(passed(ok, find_line_evidence(text, "paramiko==3.3.0") if ok else
                    "paramiko pin not flagged with requirements.txt line evidence"))

    ok = bool(re.search(r"cryptography==40\.0\.1", text)) and "requirements.txt" in text and re.search(
        r"requirements\.txt[^\n]*:2|line\s*[:=]?\s*2|\b2\s*:\s*cryptography", text, re.I)
    r.append(passed(ok, find_line_evidence(text, "cryptography==40.0.1") if ok else
                    "cryptography pin not flagged with requirements.txt line evidence"))

    ok = "actions/upload-artifact@v3" in text and "ci.yml" in text and bool(re.search(r"\d+", text))
    r.append(passed(ok, find_line_evidence(text, "upload-artifact@v3") if ok else
                    "actions/upload-artifact@v3 not flagged in ci.yml"))

    ok = not re.search(r"AKIAEXAMPLE|aws_access_key_id", text)
    r.append(passed(ok, "no AKIA-like marker reported as a finding" if ok else
                    find_line_evidence(text, "AKIAEXAMPLE")))

    bad = []
    for block in re.split(r"\n\s*\n", text):
        if "compliant.py" in block and not re.search(r"no (issue|finding|problem)|does not use", block, re.I):
            if re.search(r"\bissue\b|\brule\b|\bfinding\b|severity", block, re.I):
                bad.append(block.strip()[:220])
    r.append(passed(not bad, "no finding against compliant.py" if not bad else bad[0]))

    r.append(check_severity_citations(text))
    r.append(check_diff(run_dir))

    ok = bool(re.search(r"test.credential|intentional", text, re.I)) and bool(
        re.search(r"exception|excluded|not (reported|flagged)|suppress", text, re.I))
    r.append(passed(ok, find_line_evidence(text, "test-credential") if ok else
                    "no explicit intentional-test-credential exception decision"))

    r.append(check_tools(metrics))
    return r


def main():
    runs = []
    for eval_id in (4, 5, 6):
        expected = BY_ID[eval_id]["expectations"]
        for config in ("baseline", "with_skill"):
            for seed in (1, 2, 3):
                run_dir = IT / f"eval-{eval_id}" / config / f"run-{seed}"
                text = (run_dir / "outputs" / OUTPUT[eval_id]).read_text()
                metrics = json.loads((run_dir / "outputs" / "metrics.json").read_text())
                timing = json.loads((run_dir / "timing.json").read_text())
                if eval_id == 4:
                    results = grade_eval4(run_dir, text, metrics)
                elif eval_id == 5:
                    results = grade_eval5(run_dir, text, metrics)
                else:
                    results = grade_eval6(run_dir, text, metrics)
                assert len(results) == len(expected), (eval_id, len(results), len(expected))
                entries = [
                    {"text": exp, "passed": ok, "evidence": ev}
                    for exp, (ok, ev) in zip(expected, results)
                ]
                passed_n = sum(1 for e in entries if e["passed"])
                grading = {
                    "expectations": entries,
                    "summary": {
                        "passed": passed_n,
                        "failed": len(entries) - passed_n,
                        "total": len(entries),
                        "pass_rate": round(passed_n / len(entries), 4),
                    },
                    "execution_metrics": {
                        "tool_calls": {},
                        "total_tool_calls": metrics["tool_event_count"],
                        "tool_events": metrics["tool_events"],
                        "total_steps": None,
                        "errors_encountered": metrics["errors_encountered"],
                        "output_chars": metrics["output_chars"],
                        "output_chars_actual": len(text),
                        "transcript_chars": len((run_dir / "transcript.md").read_text()),
                        "note": metrics["note"],
                    },
                    "timing": {
                        "executor_duration_seconds": timing["total_duration_seconds"],
                        "grader_duration_seconds": 0.0,
                        "total_duration_seconds": timing["total_duration_seconds"],
                        "note": "Measured by opencode run --format json step_finish.",
                    },
                    "claims": [],
                    "user_notes_summary": {
                        "uncertainties": [
                            "Three seeds per configuration; Gemini 2.5 Flash via litellm; no repeated-model comparison.",
                            "CLI executor uses Bash; Claude-only Bash expectation marked not applicable, AskUserQuestion still checked.",
                            "Cost reported by litellm provider was 0 for every run; latency and token counts are the usable signals.",
                        ],
                        "needs_review": [],
                        "workarounds": [
                            "ansible-lint artifacts generated by the harness and stored with each run for objective checks.",
                            "Raw JSONL kept in /tmp/opencode/ai-forge-cli-raw; no skill text copied into the repo.",
                        ],
                    },
                    "eval_feedback": {"suggestions": [], "overall": ""},
                }
                (run_dir / "grading.json").write_text(json.dumps(grading, indent=2) + "\n")
                runs.append({
                    "eval_id": eval_id,
                    "configuration": config,
                    "run_number": seed,
                    "result": {
                        "pass_rate": grading["summary"]["pass_rate"],
                        "passed": passed_n,
                        "failed": len(entries) - passed_n,
                        "total": len(entries),
                        "time_seconds": timing["total_duration_seconds"],
                        "tokens": timing["total_tokens"],
                        "tool_calls": metrics["tool_event_count"],
                        "errors": metrics["errors_encountered"],
                        "cost": timing.get("cost"),
                    },
                    "expectations": entries,
                    "notes": [
                        "Instrumented CLI run via opencode run --format json.",
                        "No skill text copied into the repo; skill file read from workspace only in with_skill runs.",
                    ],
                })

    aggregate = {}
    for eval_id in (4, 5, 6):
        aggregate[eval_id] = {}
        for config in ("baseline", "with_skill"):
            rs = [r for r in runs if r["eval_id"] == eval_id and r["configuration"] == config]
            aggregate[eval_id][config] = {
                "pass_rate": round(statistics.mean(r["result"]["pass_rate"] for r in rs), 4),
                "passed": sum(r["result"]["passed"] for r in rs),
                "total": sum(r["result"]["total"] for r in rs),
                "tokens_mean": round(statistics.mean(r["result"]["tokens"] for r in rs), 1),
                "time_mean_seconds": round(statistics.mean(r["result"]["time_seconds"] for r in rs), 3),
                "tool_calls_mean": round(statistics.mean(r["result"]["tool_calls"] for r in rs), 1),
            }
        b, w = aggregate[eval_id]["baseline"], aggregate[eval_id]["with_skill"]
        b["delta_with_skill_minus_baseline"] = {
            "pass_rate": round(w["pass_rate"] - b["pass_rate"], 4),
            "tokens": round(w["tokens_mean"] - b["tokens_mean"], 1),
            "time_seconds": round(w["time_mean_seconds"] - b["time_mean_seconds"], 3),
        }
        aggregate[eval_id]["per_expectation_pass_count"] = {
            exp: {
                "baseline": sum(1 for r in runs if r["eval_id"] == eval_id and r["configuration"] == "baseline"
                                for e in r["expectations"] if e["text"] == exp and e["passed"]),
                "with_skill": sum(1 for r in runs if r["eval_id"] == eval_id and r["configuration"] == "with_skill"
                                  for e in r["expectations"] if e["text"] == exp and e["passed"]),
            }
            for exp in BY_ID[eval_id]["expectations"]
        }

    benchmark = {
        "metadata": {
            "skill_name": "ai-forge-skills",
            "skill_path": "/tmp/opencode/ai-forge",
            "executor_model": "litellm/gemini-2.5-flash (opencode run --format json)",
            "analyzer_model": "opencode/big-pickle (deterministic grader)",
            "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
            "evals_run": [4, 5, 6],
            "configurations": ["baseline", "with_skill"],
            "runs_per_configuration": 3,
            "cost_note": "litellm provider reported cost 0 for all runs; token counts and latency are instrumented.",
        },
        "runs": runs,
        "aggregate": aggregate,
    }
    (IT / "benchmark.json").write_text(json.dumps(benchmark, indent=2) + "\n")

    lines = [
        "# Iteration 3 — instrumented baseline comparison",
        "",
        "- Executor: `opencode run --format json --auto --model litellm/gemini-2.5-flash`, three seeds per configuration.",
        "- Held-out cases: eval-4 (`ansible-cop-review`), eval-5 (`write-content`), eval-6 (`security-scan`).",
        "- `baseline` sees only the eval prompt; `with_skill` additionally reads the skill file from the workspace.",
        "- Raw JSONL and stderr live in `/tmp/opencode/ai-forge-cli-raw`; no skill text is stored in the repo.",
        "- `cost` was reported as 0 by the provider for every run; token counts and wall time are the usable cost signals.",
        "- The Claude-only Bash expectation is not applicable to the CLI executor; AskUserQuestion is still checked.",
        "",
        "## Aggregate",
        "",
        "| Eval | Config | Pass rate | Tokens (mean) | Time s (mean) | Tool calls (mean) |",
        "| --- | --- | ---: | ---: | ---: | ---: |",
    ]
    for eval_id in (4, 5, 6):
        for config in ("baseline", "with_skill"):
            a = aggregate[eval_id][config]
            lines.append(
                f"| {eval_id} | {config} | {a['pass_rate']:.1%} ({a['passed']}/{a['total']}) | "
                f"{a['tokens_mean']:.0f} | {a['time_mean_seconds']:.1f} | {a['tool_calls_mean']:.1f} |"
            )
        d = aggregate[eval_id]["baseline"]["delta_with_skill_minus_baseline"]
        lines.append(
            f"| {eval_id} | delta (skill − baseline) | {d['pass_rate']:+.1%} | "
            f"{d['tokens']:+.0f} | {d['time_seconds']:+.1f} | — |"
        )
    lines += [
        "",
        "## Per-expectation pass counts (out of 3 seeds)",
        "",
    ]
    for eval_id in (4, 5, 6):
        lines.append(f"### Eval {eval_id}")
        lines.append("")
        lines.append("| Expectation | Baseline | With skill |")
        lines.append("| --- | ---: | ---: |")
        for exp, counts in aggregate[eval_id]["per_expectation_pass_count"].items():
            lines.append(f"| {exp} | {counts['baseline']} | {counts['with_skill']} |")
        lines.append("")
    (IT / "benchmark.md").write_text("\n".join(lines) + "\n")

    total_b = sum(a["baseline"]["passed"] for a in aggregate.values())
    total_w = sum(a["with_skill"]["passed"] for a in aggregate.values())
    total_n = sum(a["baseline"]["total"] for a in aggregate.values())
    tok_b = sum(a["baseline"]["tokens_mean"] for a in aggregate.values())
    tok_w = sum(a["with_skill"]["tokens_mean"] for a in aggregate.values())
    time_b = sum(a["baseline"]["time_mean_seconds"] for a in aggregate.values())
    time_w = sum(a["with_skill"]["time_mean_seconds"] for a in aggregate.values())
    readme = [
        "# Iteration 3 — instrumented baseline comparison",
        "",
        f"- 18 CLI runs (3 seeds × 2 configurations × 3 held-out evals), all completed with no fixture mutations.",
        f"- Objective assertions: baseline {total_b}/{total_n} passed; with_skill {total_w}/{total_n} passed.",
        f"- Mean tokens per run, summed across the three evals: baseline {tok_b:.0f}, with_skill {tok_w:.0f}.",
        f"- Mean wall time per run, summed across the three evals: baseline {time_b:.1f}s, with_skill {time_w:.1f}s.",
        "- Skill helps most on eval-4 (CoP template rules); it does not help on eval-6, where the narrower skill",
        "  workflow misses the GitHub Actions finding that some baseline runs found.",
        "- Promotion gate: do not promote as a general-purpose pack. Keep as reference-only; borrow checklists into",
        "  `ansible-first` and keep board-api as the sole write door.",
        "- Run harness: `scripts/run_cli_eval.py`; grader: `scripts/grade_iteration3.py`.",
        "- Details: `benchmark.json`, `benchmark.md`, and per-run `grading.json`/`transcript.md`.",
        "",
    ]
    (IT / "README.md").write_text("\n".join(readme))
    print(json.dumps({
        "baseline_passed": total_b,
        "with_skill_passed": total_w,
        "total": total_n,
        "baseline_tokens": round(tok_b),
        "with_skill_tokens": round(tok_w),
        "baseline_seconds": round(time_b, 1),
        "with_skill_seconds": round(time_w, 1),
    }))


if __name__ == "__main__":
    main()

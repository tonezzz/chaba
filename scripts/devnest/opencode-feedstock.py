#!/usr/bin/env python3
"""opencode-feedstock.py — read-only feedstock producer for the OpenCode lane.

When metered lanes (devin / claude / antigravity) hit daily caps or active
brakes while OpenCode pool hosts sit idle, the queue can carry zero
envelope-staged claimable free_lane cards (OPS-3940). This standalone script
checks live queue pressure, selects bounded read-only audit/report templates
that pass classify_lane -> free_lane and full lane_envelope validation, and
files + queues up to `--target-queued` cards via the board-api write door.

Hard safety rules:
  - Read-only / report task classes ONLY (task_class in {'report', 'read_only'}).
  - allowed_paths strictly scoped to evals/opencode-lane/out/ and reports/.
  - Fail closed: every candidate must pass dispatch_repos.classify_lane()==free_lane,
    lane_gate.lint_envelope(), and opencode_profiles.check_envelope() before filing.
  - Default mode is --dry-run; --apply writes via board-api POST /card + /action.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import ssl
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts/board"))
sys.path.insert(0, str(REPO / "scripts/devnest"))

import dispatch_repos as dr  # noqa: E402
import lane_gate  # noqa: E402
import opencode_profiles as ocp  # noqa: E402

BOARD_API = os.environ.get(
    "CHABA_BOARD_API", "https://idc03.taila0626a.ts.net:10000"
).rstrip("/")
ALLOWED_TASK_CLASSES = frozenset({"report", "read_only"})
ALLOWED_ARTIFACT_DIRS = ("evals/opencode-lane/out/", "reports/")
DEFAULT_POOL_HOSTS = ("idc02", "con01", "mn01", "tony-omen", "tony-dell")
METERED_BLOCK_MARKERS = (
    "daily_cap",
    "daily completed cap",
    "billinghold",
    "brake antigravity",
    "brake claude",
    "brake devin",
    "source=quota",
    "quota",
)

# Curated, bounded, read-only audit/report templates. Every spec is phrased to
# classify deterministically to free_lane and produce a single JSON report
# artifact under evals/opencode-lane/out/.
FEEDSTOCK_TEMPLATES: list[dict[str, Any]] = [
    {
        "id": "oc-feed-ssot-refs-audit",
        "title": "Audit SSOT cross-references and missing target paths",
        "profile": "ssot-research",
        "task_class": "report",
        "touched_paths": ["docs/ssot"],
        "spec": (
            "Read-only SSOT audit report: inspect docs/ssot/infrastructure/ YAML "
            "files for cross-references to scripts/ or ansible/playbooks/ paths "
            "and list any referenced paths that do not exist in the repo. "
            "Provide counts, the missing-path list, and resolvable file citations "
            "with verbatim quotes. No code or file changes."
        ),
    },
    {
        "id": "oc-feed-playbooks-limit-audit",
        "title": "Audit Ansible playbooks for unscoped hosts or missing check guards",
        "profile": "ssot-research",
        "task_class": "report",
        "touched_paths": ["ansible/playbooks"],
        "spec": (
            "Read-only documentation report: review ansible/playbooks/*.yml for "
            "playbooks using `hosts: all` without `!disabled`/`!phones` or missing "
            "an `ansible_limit` / approval guard assertion. Emit counts, flagged "
            "playbook paths, and verbatim YAML line citations. No edits."
        ),
    },
    {
        "id": "oc-feed-timers-coverage-audit",
        "title": "Audit ssot.jobs.yml timer entries against rendered unit specs",
        "profile": "ssot-research",
        "task_class": "report",
        "touched_paths": ["docs/ssot"],
        "spec": (
            "Read-only SSOT audit report: inspect docs/ssot/ for job/timer entries "
            "missing host, cadence, or command fields, and flag duplicate job IDs "
            "or retired hosts still listed as active. Cite exact YAML paths and "
            "verbatim lines. No edits."
        ),
    },
    {
        "id": "oc-feed-tests-skip-audit",
        "title": "Audit skipped and xfail tests under tests/board and tests/devnest",
        "profile": "ssot-research",
        "task_class": "report",
        "touched_paths": ["tests/board", "tests/devnest"],
        "spec": (
            "Read-only report: inspect tests/board/ and tests/devnest/ for "
            "`skip`, `skipTest`, `skipif`, or `xfail` markers. Summarize counts "
            "by file and list each marker with its reason string and exact "
            "file:line citation. No edits."
        ),
    },
    {
        "id": "oc-feed-profiles-allowlist-audit",
        "title": "Audit OpenCode profile model allowlists and escalation defaults",
        "profile": "ssot-research",
        "task_class": "report",
        "touched_paths": ["evals/opencode-lane/profiles"],
        "spec": (
            "Read-only report: inspect evals/opencode-lane/profiles/*/profile.yml "
            "and list each profile's status, stages, model.default, model.tier, "
            "escalation.on_fail, and max_retries. Flag any profile whose default "
            "is missing from model.allowed or lacks a verifier ref. Cite paths "
            "with verbatim YAML lines. No edits."
        ),
    },
    {
        "id": "oc-feed-reports-links-audit",
        "title": "Audit docs/reports/ markdown links and orphan JSON artifacts",
        "profile": "ssot-research",
        "task_class": "report",
        "touched_paths": ["docs/reports"],
        "spec": (
            "Read-only report: scan recent markdown reports under docs/reports/ "
            "for broken relative file links or JSON companion files missing a "
            "corresponding markdown summary. Emit counts, flagged paths, and "
            "citations with verbatim quotes. No edits."
        ),
    },
    {
        "id": "oc-feed-litellm-chains-audit",
        "title": "Audit LiteLLM fallback chains for retired or duplicate aliases",
        "profile": "ssot-research",
        "task_class": "report",
        "touched_paths": ["stacks/idc02/litellm"],
        "spec": (
            "Read-only report: compare router_settings.fallbacks against "
            "model_list in stacks/idc02/litellm/config.yaml. List any fallback "
            "target absent from model_list, any model_name missing from fallbacks, "
            "and any paid leg positioned ahead of a free/local leg. Cite exact "
            "line ranges and verbatim quotes. No edits."
        ),
    },
    {
        "id": "oc-feed-host-runtime-snapshot",
        "title": "Report live host runtime snapshot and timer health",
        "profile": "ops-readonly",
        "task_class": "read_only",
        "touched_paths": ["evals/opencode-lane/out"],
        "spec": (
            "Read-only host inspection report: run `python3 scripts/devnest/host_snapshot.py` "
            "once and report hostname, load, memory headroom, disk usage, and any "
            "failed systemd user units. Emit strictly the JSON report artifact. "
            "No writes or service changes."
        ),
    },
    {
        "id": "oc-feed-kanban-stale-cards",
        "title": "Audit kanban cards stuck in doing/review past their freshness window",
        "profile": "ssot-research",
        "task_class": "report",
        "touched_paths": ["docs/ssot/kanban"],
        "spec": (
            "Read-only report: scan docs/ssot/kanban/cards/*.yml for cards in "
            "column doing or review whose freshness timestamp shows an age "
            "older than 14 days, and cards missing required fields (id, title, "
            "spec, column, action). Emit counts, flagged card ids with their "
            "column and age, and verbatim YAML citations. No edits."
        ),
    },
    {
        "id": "oc-feed-focus-inbox-stale",
        "title": "Audit focus-inbox entries older than 14 days without resolution",
        "profile": "ssot-research",
        "task_class": "report",
        "touched_paths": ["docs/ssot/focus-inbox"],
        "spec": (
            "Read-only report: scan docs/ssot/focus-inbox/*.yml for entries "
            "whose timestamp field is older than 14 days and that carry no "
            "resolved/closed/done marker field. Emit counts by age bucket, "
            "the stale entry ids, and verbatim YAML citations. No edits."
        ),
    },
    {
        "id": "oc-feed-docs-kb-orphans",
        "title": "Audit docs/kb runbooks not referenced by any index or AGENTS.md",
        "profile": "ssot-research",
        "task_class": "report",
        "touched_paths": ["docs/kb"],
        "spec": (
            "Read-only report: list docs/kb/*.md files and check whether each "
            "filename is referenced anywhere under docs/ssot/ or AGENTS.md. "
            "Emit the count of orphaned runbooks, their paths, and one-line "
            "summaries from each file's first heading. No edits."
        ),
    },
    {
        "id": "oc-feed-gha-timeouts",
        "title": "Audit GitHub workflows for jobs missing timeout-minutes",
        "profile": "ssot-research",
        "task_class": "report",
        "touched_paths": [".github/workflows"],
        "spec": (
            "Read-only report: inspect .github/workflows/*.yml and list every "
            "job that does not declare `timeout-minutes`. Emit counts per "
            "workflow, the job names, and verbatim YAML line citations. No edits."
        ),
    },
    {
        "id": "oc-feed-devnest-job-coverage",
        "title": "Audit scripts/devnest producers not declared in ssot.jobs.yml",
        "profile": "ssot-research",
        "task_class": "report",
        "touched_paths": ["scripts/devnest", "docs/ssot"],
        "spec": (
            "Read-only report: list scripts/devnest/*.py files and check "
            "whether each filename is referenced by any exec:, condition_path:, "
            "or note: field under docs/ssot/infrastructure/ssot.jobs.yml. Emit "
            "the undeclared-script list with sizes and last git-log dates, plus "
            "verbatim citations for declared ones sampled. No edits."
        ),
    },
    {
        "id": "oc-feed-opencode-fixture-coverage",
        "title": "Audit enabled opencode profiles missing eval fixtures",
        "profile": "ssot-research",
        "task_class": "report",
        "touched_paths": ["evals/opencode-lane/profiles"],
        "spec": (
            "Read-only report: for each evals/opencode-lane/profiles/*/profile.yml "
            "with enabled: true, check whether a fixture/verify.py (or equivalent "
            "fixture entrypoint) exists in the same profile directory. Emit the "
            "coverage table, profiles lacking fixtures, and verbatim profile.yml "
            "citations. No edits."
        ),
    },
    {
        "id": "oc-feed-report-ledger-freshness",
        "title": "Audit report-ledger generated index freshness vs newest report cards",
        "profile": "ssot-research",
        "task_class": "report",
        "touched_paths": ["docs/ssot/generated", "docs/ssot/kanban"],
        "spec": (
            "Read-only report: compare the newest timestamp in "
            "docs/ssot/generated/report-ledger.yml against the newest card in "
            "docs/ssot/kanban/cards/ tagged report-request or docs/reports/ "
            "file mtime. Emit the skew in hours, the newest ledger entry, and "
            "the newest unindexed report source with verbatim citations. "
            "No edits."
        ),
    },
]


def _ssl_ctx() -> ssl.SSLContext:
    return ssl._create_unverified_context()


def http_get_json(url: str, timeout: int = 20) -> Any:
    with urllib.request.urlopen(url, context=_ssl_ctx(), timeout=timeout) as r:
        return json.loads(r.read().decode())


def http_post_json(url: str, body: dict[str, Any], timeout: int = 45) -> tuple[int, dict[str, Any]]:
    for attempt in range(4):
        req = urllib.request.Request(
            url,
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, context=_ssl_ctx(), timeout=timeout) as r:
                return r.status, json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            raw = e.read().decode(errors="replace")
            if e.code in (502, 503, 504) and attempt < 3:
                time.sleep(5)
                continue
            try:
                return e.code, json.loads(raw)
            except Exception:
                return e.code, {"error": raw[:300]}
    return 503, {"error": "exhausted retries"}


def metered_lanes_capped(queue_data: dict[str, Any],
                         iterations_tail: dict[str, Any] | None = None) -> tuple[bool, list[str]]:
    """Return (is_capped, reasons) from live /queue and optional iteration state."""
    reasons: list[str] = []
    for item in (queue_data.get("queued") or []):
        blocked = item.get("blocked") or {}
        if isinstance(blocked, dict):
            for _host, why in blocked.items():
                wl = str(why).lower()
                if any(m in wl for m in METERED_BLOCK_MARKERS):
                    tag = str(why).split("(")[0].strip()[:80]
                    if tag not in reasons:
                        reasons.append(tag)
        elif isinstance(blocked, str):
            wl = blocked.lower()
            if any(m in wl for m in METERED_BLOCK_MARKERS):
                tag = blocked[:80]
                if tag not in reasons:
                    reasons.append(tag)
    if iterations_tail:
        pipe = ((iterations_tail.get("decision") or {}).get("summary") or {}).get("pipeline") or {}
        for k in (pipe.get("blocked") or {}):
            kl = str(k).lower()
            if any(m in kl for m in METERED_BLOCK_MARKERS):
                if k not in reasons:
                    reasons.append(str(k))
    return bool(reasons), reasons


def count_queued_opencode(queue_data: dict[str, Any]) -> int:
    """Count currently queued/claimed opencode-staged free_lane cards."""
    n = 0
    for key in ("queued", "claimed"):
        for item in (queue_data.get(key) or []):
            lane = str(item.get("lane") or "")
            ex = str(item.get("executor") or "")
            has_env = isinstance(item.get("lane_envelope"), dict)
            tags = item.get("tags") or []
            if (lane == "free_lane" or ex == "opencode" or "feedstock" in tags) and (
                has_env or ex == "opencode"
            ):
                n += 1
    return n


def online_pool_hosts(queue_data: dict[str, Any]) -> list[str]:
    hosts = queue_data.get("hosts") or {}
    out = [
        h for h in DEFAULT_POOL_HOSTS
        if isinstance(hosts.get(h), dict) and not hosts[h].get("stale")
    ]
    return out or [DEFAULT_POOL_HOSTS[0]]


def build_candidate_card(tmpl: dict[str, Any], target_host: str,
                         prof: dict[str, Any] | None = None) -> dict[str, Any]:
    """Build a complete dispatch card + lane_envelope from a template."""
    cid = str(tmpl["id"])
    prof_id = str(tmpl["profile"])
    task_class = str(tmpl["task_class"])
    if prof is None:
        prof = ocp.load_profile(prof_id)
    art_path = f"evals/opencode-lane/out/{cid}.json"
    model = str((prof.get("model") or {}).get("default") or "litellm/gemini-3.5-flash-lite")
    provider = model.split("/", 1)[0] if "/" in model else "litellm"
    esc_prof = prof.get("escalation") or {}
    env = {
        "id": cid,
        "card": cid,
        "task_class": task_class,
        "stage": "S1",
        "target_host": target_host,
        "executor": "opencode",
        "profile": prof_id,
        "model": model,
        "provider": provider,
        "unattended": True,
        "mcp_allowlist": list((prof.get("mcp") or {}).get("allowed") or []),
        "allowed_paths": list(ALLOWED_ARTIFACT_DIRS),
        "artifact": {
            "path": art_path,
            "schema": str((prof.get("artifact") or {}).get("schema") or ""),
        },
        "verifier": dict(prof.get("verifier") or {}),
        "escalation": {
            "on_fail": "manual",
            "allowed_on_fail": ["manual"],
            "max_retries": int(esc_prof.get("max_retries", 1)),
        },
        "rollback": {"kind": "none"},
        "heartbeat": {"required": True, "stale_s": 300},
        "timeout_s": 420,
    }
    return {
        "id": cid,
        "title": str(tmpl["title"]),
        "priority": "medium",
        "tags": ["opencode-lane", "feedstock", "OPS-3940"],
        "spec": str(tmpl["spec"]),
        "action": {
            "type": "dispatch",
            "repo": "chaba",
            "model": model,
            "agent_profile": prof_id,
            "artifact": art_path,
            "lane": "free_lane",
            "touched_paths": list(tmpl.get("touched_paths") or ["docs/reports"]),
            "executor": "opencode",
            "task_class": task_class,
            "lane_envelope": env,
        },
    }


def validate_candidate(card: dict[str, Any], prof: dict[str, Any]) -> list[str]:
    """Fail-closed validation for a feedstock card before filing."""
    errs: list[str] = []
    act = card.get("action") or {}
    env = act.get("lane_envelope")
    if not isinstance(env, dict):
        return ["missing action.lane_envelope"]
    tc = str(env.get("task_class") or "")
    if tc not in ALLOWED_TASK_CLASSES:
        errs.append(f"disallowed task_class:{tc}")
    for p in (env.get("allowed_paths") or []):
        ps = str(p)
        if ps not in ALLOWED_ARTIFACT_DIRS:
            errs.append(f"disallowed allowed_path:{ps}")
    art = str((env.get("artifact") or {}).get("path") or "")
    if not art or art != str(act.get("artifact") or ""):
        errs.append("artifact.path mismatch")
    if not any(art.startswith(d) for d in ALLOWED_ARTIFACT_DIRS):
        errs.append(f"artifact outside allowed dirs:{art}")
    if (env.get("rollback") or {}).get("kind") != "none":
        errs.append("read-only feedstock rollback.kind must be none")
    # Check unpinned keyword classification resolves to free_lane.
    unpinned = dict(card)
    unpinned_act = dict(act)
    unpinned_act.pop("lane", None)
    unpinned_act.pop("lane_source", None)
    unpinned["action"] = unpinned_act
    cls = dr.classify_lane(unpinned, use_jevos=False)
    if cls != "free_lane":
        errs.append(f"classify_lane={cls} (expected free_lane)")
    errs.extend(lane_gate.lint_envelope(env))
    errs.extend(ocp.check_envelope(env, prof))
    return errs


def existing_feed_ids(cards: list[dict[str, Any]], cooldown_days: int = 7,
                      now: dt.datetime | None = None) -> set[str]:
    """IDs currently open or closed within cooldown_days."""
    ref_now = now or dt.datetime.now(dt.timezone.utc)
    cutoff = ref_now - dt.timedelta(days=cooldown_days)
    skip: set[str] = set()
    for c in cards:
        cid = str(c.get("id") or "")
        if not cid:
            continue
        col = str(c.get("column") or c.get("col") or "")
        if col in ("backlog", "doing", "review", "lab"):
            skip.add(cid)
            continue
        if col == "done":
            raw_ts = (
                (c.get("auto_close") or {}).get("at")
                or c.get("updated")
                or ""
            )
            if raw_ts:
                try:
                    parsed = dt.datetime.fromisoformat(
                        str(raw_ts).replace("Z", "+00:00")
                    )
                    if parsed.tzinfo is None:
                        parsed = parsed.replace(tzinfo=dt.timezone.utc)
                    if parsed >= cutoff:
                        skip.add(cid)
                except ValueError:
                    skip.add(cid)
            else:
                skip.add(cid)
    return skip


def select_candidates(
    queue_data: dict[str, Any],
    cards: list[dict[str, Any]],
    *,
    target_queued: int = 3,
    force: bool = False,
    target_host: str = "",
    cooldown_days: int = 7,
    iterations_tail: dict[str, Any] | None = None,
    always_on: bool = False,
) -> dict[str, Any]:
    capped, cap_reasons = metered_lanes_capped(queue_data, iterations_tail)
    queued_oc = count_queued_opencode(queue_data)
    need = max(0, target_queued - queued_oc) if (capped or force or always_on) else 0
    blocked_ids = existing_feed_ids(cards, cooldown_days=cooldown_days)
    hosts = [target_host] if target_host else online_pool_hosts(queue_data)
    chosen: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []
    if need > 0:
        idx = 0
        for tmpl in FEEDSTOCK_TEMPLATES:
            if len(chosen) >= need:
                break
            cid = tmpl["id"]
            if cid in blocked_ids:
                skipped.append({"id": cid, "reason": "exists_or_recent"})
                continue
            prof = ocp.load_profile(tmpl["profile"])
            host = hosts[idx % len(hosts)]
            card = build_candidate_card(tmpl, host, prof=prof)
            errs = validate_candidate(card, prof)
            if errs:
                skipped.append({"id": cid, "reason": "; ".join(errs)})
                continue
            chosen.append(card)
            idx += 1
    return {
        "metered_capped": capped,
        "always_on": always_on,
        "cap_reasons": cap_reasons,
        "queued_opencode": queued_oc,
        "target_queued": target_queued,
        "needed": need,
        "to_create": chosen,
        "skipped": skipped,
    }


def load_iterations_tail(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        lines = path.read_text().splitlines()
        return json.loads(lines[-1]) if lines else None
    except Exception:
        return None


def apply_plan(plan: dict[str, Any], board_api: str) -> list[dict[str, Any]]:
    results = []
    for card in plan["to_create"]:
        create_body = dict(card, **{"from": "devin"})
        st_c, resp_c = http_post_json(board_api + "/card", create_body)
        queued = False
        st_q = 0
        resp_q: dict[str, Any] = {}
        if 200 <= st_c < 300:
            st_q, resp_q = http_post_json(
                board_api + "/action",
                {"id": card["id"], "from": "devin", "do": "queue"},
            )
            queued = 200 <= st_q < 300
        results.append({
            "id": card["id"],
            "profile": card["action"]["agent_profile"],
            "target_host": card["action"]["lane_envelope"]["target_host"],
            "create_http": st_c,
            "create_ok": 200 <= st_c < 300,
            "queue_http": st_q,
            "queued": queued,
            "create_resp": resp_c if st_c >= 300 else {"ok": True},
            "queue_resp": resp_q if st_q >= 300 else {"ok": True},
        })
    return results


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--apply", action="store_true",
                    help="Create and queue selected cards via board-api (default: dry-run)")
    ap.add_argument("--dry-run", action="store_true",
                    help="Print JSON plan only without writing to board-api")
    ap.add_argument("--target-queued", type=int, default=3,
                    help="Minimum queued/claimed opencode-staged cards during caps (default: 3)")
    ap.add_argument("--cooldown-days", type=int, default=7,
                    help="Skip feedstock IDs completed within N days (default: 7)")
    ap.add_argument("--force", action="store_true",
                    help="Top up even if metered lanes are not currently capped")
    ap.add_argument("--always", action="store_true",
                    help="Keep the staged opencode queue at --target-queued "
                         "regardless of metered-lane cap state (the timer's "
                         "steady-state mode; --force remains the one-shot "
                         "manual override)")
    ap.add_argument("--target-host", default="",
                    help="Pin all filed envelopes to this host (default: round-robin online pool)")
    ap.add_argument("--board-api", default=BOARD_API,
                    help=f"board-api base URL (default: {BOARD_API})")
    ap.add_argument("--iterations-file",
                    default=str(Path.home() / ".local/state/dispatch-iteration/iterations.jsonl"))
    args = ap.parse_args()

    api = args.board_api.rstrip("/")
    queue_data = http_get_json(api + "/queue")
    cards_raw = http_get_json(api + "/cards?fields=id,column,updated,auto_close,tags")
    cards = cards_raw if isinstance(cards_raw, list) else cards_raw.get("cards", [])
    iter_tail = load_iterations_tail(Path(args.iterations_file))

    plan = select_candidates(
        queue_data, cards,
        target_queued=args.target_queued,
        force=args.force,
        target_host=args.target_host,
        cooldown_days=args.cooldown_days,
        iterations_tail=iter_tail,
        always_on=args.always,
    )
    out = {
        "mode": "apply" if (args.apply and not args.dry_run) else "dry-run",
        "metered_capped": plan["metered_capped"],
        "always_on": plan["always_on"],
        "cap_reasons": plan["cap_reasons"],
        "queued_opencode": plan["queued_opencode"],
        "target_queued": plan["target_queued"],
        "needed": plan["needed"],
        "to_create": [
            {
                "id": c["id"],
                "title": c["title"],
                "profile": c["action"]["agent_profile"],
                "model": c["action"]["model"],
                "target_host": c["action"]["lane_envelope"]["target_host"],
                "artifact": c["action"]["artifact"],
            }
            for c in plan["to_create"]
        ],
        "skipped": plan["skipped"],
    }
    if args.apply and not args.dry_run and plan["to_create"]:
        out["applied"] = apply_plan(plan, api)
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""tests/board/test_control_pane_projection.py — control-pane design (KNB-0229).

Read-only: the card YAML is the board's source of truth (all card writes go
through scripts/board/board-api.py). The design
(docs/design/kanban-card-cycle-control-pane.md) maps each pane section to
sources that must be present today: the card record, the envelope contract
(ada_job_envelope), the DevNest ledger (lane_gate).
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from scripts.board.ada_job_envelope import (
    LIFECYCLE, REQUIRED, RESULT_ARTIFACTS, validate_envelope, validate_result,
)
from scripts.devnest.lane_gate import METRIC_FIELDS

REPO = Path(__file__).resolve().parents[2]
CARD_PATH = REPO / "docs/ssot/kanban/cards/kanban-card-cycle-control-pane.yml"
ARCHIVED_CARD_PATH = (
    REPO / "docs/ssot/kanban/cards/archive/kanban-card-cycle-control-pane.yml")


def _card_path() -> Path:
    # KNB-0229 completed and was archived on 2026-11-23; the pane contract
    # still reads the same card record, now in the archive. Keep the live
    # path first so the test also works if the card is ever re-opened.
    return CARD_PATH if CARD_PATH.exists() else ARCHIVED_CARD_PATH

# Example envelope + result bundle per the ada_job_envelope contracts — the
# shape the pane's lifecycle/attempts/escalation and artifact/verifier
# sections read.
SAMPLE_ENVELOPE = {
    "job_id": "knb-0229-control-pane",
    "card_id": "kanban-card-cycle-control-pane",
    "project": "chaba",
    "repo": "chaba",
    "worktree": "/tmp/chaba-knb-0229",
    "task_class": "design",
    "objective": "Design the card-cycle control pane (KNB-0229).",
    "requirements": ["read-only projection first"],
    "acceptance_criteria": ["design artifact + checklist land in docs/design/"],
    "executor": "opencode",
    "model": "gpt-5",
    "target_host": "tony-omen",
    "allowed_paths": ["docs/design", "tests/board"],
    "input_artifacts": [],
    "output_artifacts": ["result.json", "summary.md", "diff.patch", "tests.json"],
    "verify": ["pytest"],
    "approval_required": ["merge", "deploy"],
    "timeout_s": 900,
    "idempotency_key": "knb-0229-control-pane-v1",
    "state": "draft",
}

SAMPLE_RESULT = {
    "status": "pass",
    "artifacts": ["result.json", "summary.md", "diff.patch", "tests.json"],
    "verifier": "pytest tests/board/test_control_pane_projection.py",
    "evidence": ["card-pick sweep 2026-11-19: KNB-0229 top pick (sweep)"],
}


def _card() -> dict:
    return yaml.safe_load(_card_path().read_text())


def test_card_record_is_the_pane_card():
    c = _card()
    assert c["ref"] == "KNB-0229"
    assert c["column"] in ("doing", "done")  # completed + archived 2026-11-23
    assert c["priority"] in ("high", "medium", "low")
    assert c["updated"]
    assert c["brief"] and c["spec"]
    # lifecycle & timeline source
    assert isinstance(c["comms"], list) and c["comms"]
    assert c["tags"]


def test_eligibility_and_claim_reason_sources_present():
    c = _card()
    # card-pick.is_actionable: open requests block pickup — the pane shows the
    # reason; all of KNB-0229's requests are answered, so the card is
    # actionable in sweep order (doing, untouched).
    assert all(r.get("status") in ("answered", "closed")
               for r in c.get("requests") or [])
    assert c.get("awaiting_action") is True or c["column"] in ("doing", "done")
    assert (c.get("action") or {}).get("status")  # terminal lifecycle for pane


def test_envelope_contract_validates_sample():
    assert validate_envelope(SAMPLE_ENVELOPE) == []
    assert set(REQUIRED) <= set(SAMPLE_ENVELOPE)
    assert SAMPLE_ENVELOPE["state"] in LIFECYCLE
    assert set(RESULT_ARTIFACTS) <= set(SAMPLE_RESULT["artifacts"])
    assert validate_result(SAMPLE_RESULT) == []


def test_devnest_ledger_evidence_fields_present():
    # tokens/cost/duration — the pane's evidence: execution, not display.
    for field in ("input_tokens", "output_tokens", "provider_cost_usd",
                  "combined_cost_usd", "wall_s", "queue_s", "failure_reason"):
        assert field in METRIC_FIELDS


def test_cycle_control_pane_stays_removed():
    # The read-only card-cycle control dock was deliberately removed from
    # the Board page (384d1db081c — regression from the 3a859522 modal
    # refactor). Guard the removal: the #control dock and cp* pane code
    # must not resurrect; needs-you stays the rail's only dock and the
    # detail modal keeps its lazy /card/ load via getApi.
    src = (REPO / "scripts/render-board2.py").read_text()
    assert 'id="control"' not in src
    for fn in ("cpPane", "cpReason", "cpEscalate", "cpCards",
               "renderControl", "cpFetchLive"):
        assert fn + "(" not in src
    assert 'id="needs-you"' in src
    assert "getApi('/card/'" in src


def test_jobs_evidence_door_serves_card_metrics():
    # §4: tokens/cost/duration evidence is served by the board-api read
    # door GET /jobs?card= (ledger metric + usage.json + envelope) —
    # covered end-to-end by tests/board/test_board_api_jobs_evidence.py;
    # here we only pin that the door still exists for pane successors.
    src = (REPO / "scripts/board/board-api.py").read_text()
    assert '"/jobs"' in src


@pytest.mark.skipif(
    not (REPO / "stacks/web/public/apps/board2/cards.json").exists(),
    reason="board2/cards.json is a gitignored render artifact — "
           "generated by scripts/render-board2.py on served checkouts")
def test_pane_data_contract_on_board_payload():
    # The page's data (cards.json — written by board-api after card writes)
    # carries the pane's sources: the active-cycle card + the fields its
    # sections read (card record + live action overlay via board-api).
    payload = json.loads(
        (REPO / "stacks/web/public/apps/board2/cards.json").read_text())
    fields = ("title", "brief", "spec", "comms", "requests", "updated")
    # KNB-0229 is archived now, so it is legitimately absent from the live
    # payload. Assert the same contract against a card that carries the
    # pane's sources; prefer the design card if it is ever re-opened.
    k = next((c for c in payload["cards"]
              if c["id"] == "kanban-card-cycle-control-pane"), None)
    if k is None:
        k = next(c for c in payload["cards"]
                 if all(f in c for f in fields))
    assert k["column"] in ("backlog", "doing", "review", "done", "lab")
    for f in fields:
        assert f in k


def test_needs_you_surfaces_human_waiting_queue_truth():
    # kanban-queue-manual-handoff: the write door parks human-owned work at
    # awaiting_action instead of action.status=queued — the Board must
    # surface it in Needs Tony with owner + reason + next action, mirroring
    # GET /queue's human_waiting rows, or the card is invisible.
    src = (REPO / "scripts/render-board2.py").read_text()
    for marker in ("function waitInfoAct", "function waitInfo(",
                   "function nyItemKey", "{c, wait: true}",
                   "owner: ", "not runner-dispatchable",
                   "no unattended executor"):
        assert marker in src
    # claim-reason pane must not read a queued-but-unclaimable card as
    # ordinary queued work — the dispatchable check excludes live
    # queued/running action states (wording changed in the board2
    # slim-poll refactor; the guard itself is unchanged)
    assert "!['queued', 'running'].includes(a.status" in src
    # the classic board labels the same wait instead of a generic note
    classic = (REPO / "scripts/render-board.py").read_text()
    assert "function waitReason" in classic
    assert "not runner-dispatchable" in classic

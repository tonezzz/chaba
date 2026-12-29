"""Mutation-guard tests for kanban_mcp.tools — board.run is monkeypatched,
no board-api traffic."""
from __future__ import annotations

import pytest

from kanban_mcp import tools


@pytest.fixture
def calls(monkeypatch):
    seen = []

    def fake_run(*args):
        seen.append(args)
        return {"ok": True}

    monkeypatch.setattr(tools, "run", fake_run)
    return seen


def test_move_rejects_unknown_action(calls):
    r = tools.kanban_move("c1", "reopen", confirm=True)
    assert r["ok"] is False and "unsupported action" in r["error"]
    assert calls == []


def test_move_requires_column(calls):
    r = tools.kanban_move("c1", "move", confirm=True)
    assert r["ok"] is False and "column" in r["error"]
    assert calls == []


def test_move_rejects_bad_column(calls):
    r = tools.kanban_move("c1", "move", column="wip", confirm=True)
    assert r["ok"] is False
    assert calls == []


def test_move_requires_confirm(calls):
    r = tools.kanban_move("c1", "close")
    assert r["ok"] is False and "confirm" in r["error"]
    assert calls == []


def test_move_dry_run_no_call(calls):
    r = tools.kanban_move("c1", "move", column="review", dry_run=True)
    assert r["ok"] is True and r["dry_run"] is True
    assert calls == []


def test_move_close_builds_argv(calls, monkeypatch):
    monkeypatch.setattr(tools, "kanban_get",
                        lambda *a, **k: {"card": {"comms": []}})
    r = tools.kanban_move("c1", "close", confirm=True, from_="tester")
    assert r["ok"] is True
    assert calls == [("action", "c1", "close", "--from", "tester")]


def test_move_column_builds_argv(calls):
    r = tools.kanban_move("c1", "move", column="doing",
                          confirm=True, from_="tester")
    assert calls == [("action", "c1", "move", "doing", "--from", "tester")]


def test_close_refused_on_reopen_comms(calls, monkeypatch):
    monkeypatch.setattr(
        tools, "kanban_get",
        lambda *a, **k: {"card": {"comms": [
            {"text": "moved done -> backlog by tony"}]}})
    r = tools.kanban_move("c1", "close", confirm=True)
    assert r["ok"] is False and "refused" in r["error"]
    assert calls == []


def test_close_force_overrides_reopen_guard(calls, monkeypatch):
    monkeypatch.setattr(
        tools, "kanban_get",
        lambda *a, **k: {"card": {"comms": [
            {"text": "moved done -> backlog"}]}})
    r = tools.kanban_move("c1", "close", confirm=True, force=True)
    assert r["ok"] is True
    assert calls == [("action", "c1", "close", "--from", "devin")]


def test_comment_dry_run(calls):
    r = tools.kanban_comment("c1", "hi", dry_run=True)
    assert r["ok"] is True and r["dry_run"] is True
    assert calls == []


def test_comment_empty_rejected(calls):
    r = tools.kanban_comment("c1", "  ")
    assert r["ok"] is False
    assert calls == []


def test_set_fields_requires_field(calls):
    r = tools.kanban_set_fields("c1")
    assert r["ok"] is False and "no fields" in r["error"]
    assert calls == []


def test_set_fields_argv(calls):
    r = tools.kanban_set_fields("c1", ansible="na: x",
                                spec_verified="2026-12-29",
                                reason="triage", from_="tester")
    assert calls == [("card-set", "c1", "--ansible", "na: x",
                      "--spec-verified", "2026-12-29", "--reason", "triage",
                      "--from", "tester")]


def test_close_candidates_never_mutates(calls):
    # scorer is read-only: it may call `get` but never action/comment/set
    calls.clear()
    tools.kanban_close_candidates(limit=5)
    bad = [a for a in calls
           if a and a[0] in ("action", "comment", "card-set", "card")]
    assert bad == []

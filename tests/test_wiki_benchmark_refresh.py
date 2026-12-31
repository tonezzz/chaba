"""Fixture tests for experiments/trading-strategy-eval/wiki_benchmark_refresh.py
(card god-benchmark-wiki-refresh)."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "wiki_benchmark_refresh",
    REPO / "experiments" / "trading-strategy-eval" /
    "wiki_benchmark_refresh.py")
wbr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(wbr)


# --- fixtures -----------------------------------------------------------------

def _write_json(repo: Path, rel: str, obj) -> None:
    p = repo / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj))


def make_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    _write_json(repo, wbr.REGISTRY_PATH, {
        "schema_version": "x", "updated": "2026-12-14",
        "wave_1": ["god-a"],
        "strategies": [
            {"id": "god-a", "name": "God A", "wave": 1,
             "status": "incubate-paper", "registered": "2026-12-14",
             "primary_horizon": "H3-months",
             "edge_hypothesis": "edge a",
             "asset_class": "thai-equities",
             "universe": {"primary": "set100_stocks"}},
            {"id": "god-b", "name": "God B", "wave": 1,
             "status": "retire", "registered": "2026-12-14",
             "primary_horizon": "H1-month",
             "decision": {"date": "2026-12-14", "outcome": "retire",
                          "card": "card-b",
                          "note": "Retired after evidence collapsed. "
                                  "Second sentence here."}},
            {"id": "god-dead", "name": "God Dead", "wave": None,
             "status": "dead"},
        ],
        "deferred_or_reference": [
            {"id": "gold-macro", "role": "reference implementation"},
        ],
    })
    _write_json(repo, wbr.SCORECARDS_PATH, {
        "schema_version": "x", "generated_at": "2026-12-14T00:00:00+00:00",
        "data": {"end": "2026-12-11"},
        "strategies": [
            {"id": "god-a", "name": "God A", "wave": 1,
             "status": "incubate-paper",
             "evidence": {"window": ["2016-01-04", "2026-12-11"],
                          "total_ret_pct": 75.09,
                          "cagr_pct": 4.98, "sharpe": 0.63,
                          "maxdd_pct": -20.9,
                          "win_rate_pct": 42.59,
                          "benchmark": {"total_ret_pct": -67.9}},
             "verdict": {"state": "incubate", "reasons": ["r"]},
             "verification": {"state": "verified", "reasons": ["r"]}},
        ],
    })
    _write_json(repo, wbr.ORACLE_PATH, {
        "generated_at": "2026-12-14T00:00:00+00:00",
        "summaries": {"god-a": {"hindsight_capture_pct": {"median": 100.0},
                                "constrained_capture_pct": {"median": 99.9}}},
    })
    return repo


MASTER_PAGE = """= Program =

== Tony's operating decisions — locked inputs ==

Hand-written narrative that must survive regeneration.

== Wave 1 — the first three Gods ==

{| class="wikitable sortable"
! God !! Edge hypothesis !! Universe/horizon !! Current evidence !! Initial verdict
|-
|| '''God A''' || hyp a || uni a || evidence a || '''incubate/paper'''
|-
|| '''God B''' || hyp b || uni b || evidence b || '''retired 2026-12-14''' — old hand text
|}

== Full registry — expansion queue ==

Hand-owned table stays untouched.

== Reporting surfaces ==

=== 1. Master benchmark page ===

One always-current table:

{| class="wikitable sortable"
! God !! Horizon !! Stage !! OOS age !! Return !! Sharpe !! Max DD !! Hit % !! Capture vs Oracle !! Verdict
|-
|| God A || H3 || incubate || old || old || old || old || old || old || old
|}

Tail narrative stays untouched.
"""


def ctx_for(repo: Path) -> dict:
    # source_sha shells out to git — repo fixture isn't a git repo,
    # so pin it for determinism.
    ctx = wbr.build_ctx(repo)
    ctx["source_sha"] = "testsha12345"
    return ctx


# --- unit tests -----------------------------------------------------------------

def test_fmt_and_cell():
    assert wbr.fmt(586.87) == "586.87"
    assert wbr.fmt(100.0) == "100"
    assert wbr.fmt(-0.03) == "-0.03"
    assert wbr.fmt(None) == "—"
    assert wbr._cell("a|b") == "a{{!}}b"
    assert wbr._cell("x\ny  z") == "x y z"


def test_first_sentence():
    assert wbr._first_sentence("One. Two.") == "One."
    assert wbr._first_sentence("No terminator here") == "No terminator here"
    long = "word " * 60
    assert len(wbr._first_sentence(long)) <= 141


def test_benchmark_table_rows(tmp_path):
    ctx = ctx_for(make_repo(tmp_path))
    table = wbr._benchmark_table(ctx)
    assert "God A" in table and "incubate/paper" in table
    assert "75.09% vs -67.9% bench" in table
    assert "100% median hindsight" in table
    assert "God Dead" not in table           # dead strategies excluded
    assert "Gold Macro" in table             # deferred queue row present
    assert "reference implementation" in table


def test_wave1_verdict_render(tmp_path):
    ctx = ctx_for(make_repo(tmp_path))
    a = wbr.render_wave1_verdict(ctx, "god-a")
    assert a == "'''incubate/paper''' — scorecard incubate · verified"
    b = wbr.render_wave1_verdict(ctx, "god-b")
    assert b.startswith("'''retired 2026-12-14'''")
    assert "Retired after evidence collapsed." in b
    assert "Second sentence" not in b       # first sentence only


def test_god_stub_first_run_and_idempotent(tmp_path, monkeypatch):
    ctx = ctx_for(make_repo(tmp_path))
    gen = "= God A — God page =\n\n== 1. Plain-language definition ==\n\nhi\n"
    wiki = {}  # title -> wikitext, simulates the live wiki

    def fake_fetch(opener, api, title):
        return wiki.get(title, ""), 1 if title in wiki else None

    def fake_push(title, text, summary, base=None):
        wiki[title] = text
        return {"ok": True, "revid": len(wiki)}

    monkeypatch.setattr(wbr, "fetch_page", fake_fetch)
    monkeypatch.setattr(wbr, "push_wiki_page", fake_push)
    rep = wbr.refresh_god_stub("God-A", gen, ctx, tmp_path / "state",
                               None, "api", False, "base")
    assert rep["ok"] is True
    assert rep["write_result"]["revid"] == 1
    pushed = wiki["Reports:Trading-Gods/God-A"]
    assert "Auto-refreshed by" in pushed and "fp " in pushed
    # second run: live == last pushed -> unchanged, no write
    rep2 = wbr.refresh_god_stub("God-A", gen, ctx, tmp_path / "state",
                                None, "api", False, "base")
    assert rep2["ok"] is True and rep2.get("unchanged")


def test_god_stub_hand_edit_pauses_refresh(tmp_path, monkeypatch):
    ctx = ctx_for(make_repo(tmp_path))
    gen = "= God A — God page =\n\nbody\n"
    state = tmp_path / "state"
    # seed last-good with what a previous push looked like
    pushed = wbr._norm_wikitext(gen) + "\n" + wbr._god_stamp(ctx, "God-A", gen)
    lg = wbr.last_good_path(state, "Reports:Trading-Gods/God-A")
    lg.parent.mkdir(parents=True, exist_ok=True)
    lg.write_text(pushed)

    def fake_fetch(opener, api, title):
        return pushed + "\nHuman note added on-wiki.\n", 9

    monkeypatch.setattr(wbr, "fetch_page", fake_fetch)
    rep = wbr.refresh_god_stub("God-A", gen + "changed\n", ctx, state,
                               None, "api", False, "base")
    assert rep["ok"] is False
    assert "hand edit" in rep["error"]


def test_god_stub_matches_current_gen_resyncs_without_false_positive(
        tmp_path, monkeypatch):
    ctx = ctx_for(make_repo(tmp_path))
    old_gen = "= God A — God page =\n\nold\n"
    new_gen = "= God A — God page =\n\nupdated\n"
    state = tmp_path / "state"
    # last-good holds an older push, while live holds exact new_gen (manual publish)
    lg = wbr.last_good_path(state, "Reports:Trading-Gods/God-A")
    lg.parent.mkdir(parents=True, exist_ok=True)
    lg.write_text(wbr._norm_wikitext(old_gen) + "\n" + wbr._god_stamp(ctx, "God-A", old_gen))
    wiki = {"Reports:Trading-Gods/God-A": new_gen}

    def fake_fetch(opener, api, title):
        return wiki.get(title, ""), 10

    def fake_push(title, text, summary, base=None):
        wiki[title] = text
        return {"ok": True, "revid": 11}

    monkeypatch.setattr(wbr, "fetch_page", fake_fetch)
    monkeypatch.setattr(wbr, "push_wiki_page", fake_push)
    rep = wbr.refresh_god_stub("God-A", new_gen, ctx, state,
                               None, "api", False, "base")
    assert rep["ok"] is True
    assert rep["write_result"]["revid"] == 11
    assert lg.read_text() == wiki["Reports:Trading-Gods/God-A"]


def test_god_stub_accept_regen_overwrites_and_updates_last_good(
        tmp_path, monkeypatch):
    ctx = ctx_for(make_repo(tmp_path))
    old_gen = "= God A — God page =\n\nold\n"
    new_gen = "= God A — God page =\n\nnew\n"
    state = tmp_path / "state"
    lg = wbr.last_good_path(state, "Reports:Trading-Gods/God-A")
    lg.parent.mkdir(parents=True, exist_ok=True)
    lg.write_text(wbr._norm_wikitext(old_gen))
    wiki = {"Reports:Trading-Gods/God-A": old_gen + "stale bot revision\n"}

    def fake_fetch(opener, api, title):
        return wiki.get(title, ""), 20

    def fake_push(title, text, summary, base=None):
        wiki[title] = text
        return {"ok": True, "revid": 21}

    monkeypatch.setattr(wbr, "fetch_page", fake_fetch)
    monkeypatch.setattr(wbr, "push_wiki_page", fake_push)
    rep = wbr.refresh_god_stub("God-A", new_gen, ctx, state,
                               None, "api", False, "base", accept_regen=True)
    assert rep["ok"] is True
    assert rep["accepted_regen"] is True
    assert rep["write_result"]["revid"] == 21
    assert "new\n" in wiki["Reports:Trading-Gods/God-A"]
    assert lg.read_text() == wiki["Reports:Trading-Gods/God-A"]


def test_plan_page_bootstrap_and_idempotent(tmp_path):
    ctx = ctx_for(make_repo(tmp_path))
    new_text, rep = wbr.plan_page(wbr.MASTER_TITLE, MASTER_PAGE, ctx, True)
    assert rep["problems"] == []
    assert rep["bootstrapped"] is True
    assert set(rep["refreshed"]) == {
        "benchmark-master", "wave1-verdict:god-a", "wave1-verdict:god-b"}
    # markers landed
    assert "CHABA-GEN:BEGIN benchmark-master" in new_text
    assert "CHABA-GEN:BEGIN wave1-verdict:god-a" in new_text
    # narrative preserved
    assert "Hand-written narrative that must survive" in new_text
    assert "Hand-owned table stays untouched." in new_text
    # second run is a no-op
    again, rep2 = wbr.plan_page(wbr.MASTER_TITLE, new_text, ctx, True)
    assert again is None


def test_plan_page_preserves_hand_edits(tmp_path):
    ctx = ctx_for(make_repo(tmp_path))
    edited = MASTER_PAGE.replace(
        "Hand-written narrative that must survive regeneration.",
        "Hand-written narrative EDITED by a human.")
    new_text, rep = wbr.plan_page(wbr.MASTER_TITLE, edited, ctx, True)
    assert "EDITED by a human" in new_text


def _page_with_hand_rows() -> str:
    hand_rows = (
        "|-\n"
        "|| PIT Liquidity Premium (all-listed) || H3 || evaluated || "
        "hand numbers || hand sharpe || hand dd || n/a || hand cap || "
        "recommend reject — curated ahead of registry\n"
        "|-\n"
        "| Gold Macro || H0-H2 || reference || existing ledgers || "
        "curated reference row ||")
    return MASTER_PAGE.replace(
        "\n|}\n\nTail narrative stays untouched.",
        "\n" + hand_rows + "\n|}\n\nTail narrative stays untouched.")


def test_benchmark_table_preserves_unclaimed_hand_rows(tmp_path):
    ctx = ctx_for(make_repo(tmp_path))
    page = _page_with_hand_rows()
    new_text, rep = wbr.plan_page(wbr.MASTER_TITLE, page, ctx, True)
    # unclaimed curated row carried through verbatim
    assert "PIT Liquidity Premium (all-listed)" in new_text
    assert "recommend reject — curated ahead of registry" in new_text
    # deferred-claiming hand row replaces the compact queue row
    assert "curated reference row" in new_text
    assert "reference implementation" not in new_text  # compact row gone
    # generated strategy row still refreshed (old cells replaced)
    assert "75.09% vs -67.9% bench" in new_text
    assert rep["preserved_hand_rows"] == [
        "PIT Liquidity Premium (all-listed)", "Gold Macro"]
    # idempotent: second plan is a no-op
    again, _ = wbr.plan_page(wbr.MASTER_TITLE, new_text, ctx, True)
    assert again is None


def test_benchmark_table_hand_row_claimed_when_registry_lands(tmp_path):
    ctx = ctx_for(make_repo(tmp_path))
    page = _page_with_hand_rows()
    new_text, _ = wbr.plan_page(wbr.MASTER_TITLE, page, ctx, True)
    # registry gains the PIT strategy -> hand row is claimed and dropped
    repo = make_repo(tmp_path / "r2")
    reg = json.loads((repo / wbr.REGISTRY_PATH).read_text())
    reg["strategies"].append(
        {"id": "pit-liquidity-premium", "name": "PIT Liquidity Premium",
         "status": "retire", "registered": "2026-12-15",
         "primary_horizon": "H3-months",
         "decision": {"date": "2026-12-15", "outcome": "reject"}})
    _write_json(repo, wbr.REGISTRY_PATH, reg)
    ctx2 = ctx_for(repo)
    new_text2, rep2 = wbr.plan_page(wbr.MASTER_TITLE, new_text, ctx2, True)
    assert new_text2 is not None
    # generated row present once; curated hand phrasing gone
    assert new_text2.count("PIT Liquidity Premium") == 1
    assert "curated ahead of registry" not in new_text2


def test_registry_status_change_flows_through(tmp_path):
    repo = make_repo(tmp_path)
    ctx = ctx_for(repo)
    new_text, _ = wbr.plan_page(wbr.MASTER_TITLE, MASTER_PAGE, ctx, True)
    # flip registry status -> next plan differs
    reg = json.loads((repo / wbr.REGISTRY_PATH).read_text())
    reg["strategies"][0]["status"] = "pilot"
    _write_json(repo, wbr.REGISTRY_PATH, reg)
    ctx2 = ctx_for(repo)
    new_text2, rep2 = wbr.plan_page(wbr.MASTER_TITLE, new_text, ctx2, True)
    assert new_text2 is not None
    assert "pilot" in new_text2


def test_subpage_without_markers_skipped(tmp_path):
    ctx = ctx_for(make_repo(tmp_path))
    new_text, rep = wbr.plan_page(
        "Reports:Trading-Strategy-Evaluation-Program/Journal",
        "# Journal\n\nplain content\n", ctx, False)
    assert new_text is None
    assert rep["skipped"] == "no CHABA-GEN markers"


def test_unknown_block_kind_is_problem(tmp_path):
    ctx = ctx_for(make_repo(tmp_path))
    page = ("intro\n<!-- CHABA-GEN:BEGIN god-summary:god-a -->\nold\n"
            "<!-- CHABA-GEN:END god-summary:god-a -->\n")
    new_text, refreshed, problems, _info = wbr.splice_all(page, ctx)
    assert "god-summary:god-a" not in refreshed
    assert any("unknown block" in p for p in problems)


def test_verify_readback(tmp_path):
    pad = "narrative " * 80  # master page is ~40KB; guard floor is 500
    expected = (pad + "\n<!-- CHABA-GEN:BEGIN benchmark-master -->\n"
                "t\n<!-- CHABA-GEN:END benchmark-master -->\n"
                "· fp a1b2c3d4e5f6\n")
    # empty readback -> hard problem
    probs = wbr.verify_readback(wbr.MASTER_TITLE, expected, "", [], True)
    assert any("EMPTY" in p for p in probs)
    # good readback -> clean
    probs = wbr.verify_readback(wbr.MASTER_TITLE, expected, expected,
                                ["benchmark-master"], True)
    assert probs == []
    # marker stripped -> problem
    bad = expected.replace("CHABA-GEN:BEGIN benchmark-master", "GONE")
    probs = wbr.verify_readback(wbr.MASTER_TITLE, expected, bad,
                                ["benchmark-master"], True)
    assert probs


def test_missing_scorecards_fails_loud(tmp_path):
    repo = make_repo(tmp_path)
    (repo / wbr.SCORECARDS_PATH).unlink()
    try:
        wbr.build_ctx(repo)
        assert False, "expected WikiError"
    except wbr.WikiError as e:
        assert "scorecards" in str(e)

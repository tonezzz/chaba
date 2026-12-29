"""Unit tests for the provider-neutral publication layer
(card devnest-publication-adapter-layer / OPS-0913):
scripts/board/publication.py schema, routing, visibility, noise policy,
idempotency and outbox — plus the board-api /publish wiring proving WP
is only one adapter (a mock + JsonSink receive the same canonical
event). No network: sinks are mocked, state dirs are tmp.
"""

from __future__ import annotations

import fcntl
import importlib.util
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

os.environ["BOARD_API_COMMIT"] = "0"  # tmp dirs aren't repo files

REPO = Path(__file__).resolve().parents[2]


def _load(name: str):
    spec = importlib.util.spec_from_file_location(
        name.replace("-", "_"), REPO / "scripts" / "board" / name)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


pub = _load("publication.py")


class RecSink(pub.Sink):
    """Mock sink — records the canonical events it receives."""

    def __init__(self, name="mock", surface="private", kinds=None,
                 fail=False):
        super().__init__(name=name, surface=surface,
                         kinds=kinds or pub.KINDS)
        self.events = []
        self.fail = fail

    def publish(self, ev):
        if self.fail:
            raise pub.DeliveryError("mock down")
        self.events.append(dict(ev))
        return {"ref": f"mock:{ev['event_id']}"}


def ev(**kw):
    base = {"kind": "progress", "title": "t", "source": "tester"}
    base.update(kw)
    return base


def _mw_api(calls, state, pageid=1, revid=2, existing=None):
    """MediaWiki Action-API fake for the wiki sinks: login + csrf +
    edit + the OPS-2450 post-write readback (prop=revisions whose
    rvprop carries 'size'). `state['text']` records the last submitted
    wikitext; set `state['readback']` to simulate a blank/corrupt
    stored revision. `existing` answers the pre-write page fetch the
    lesson meta-merge makes (None -> missing page)."""
    def fake(params, post=False):
        calls.append((dict(params), post))
        if params.get("type") == "login":
            return {"query": {"tokens": {"logintoken": "lt"}}}
        if params.get("action") == "login":
            return {"login": {"result": "Success"}}
        if params.get("meta") == "tokens":
            return {"query": {"tokens": {"csrftoken": "ct"}}}
        if params.get("action") == "edit":
            state["text"] = params.get("text", "")
            return {"edit": {"result": "Success", "pageid": pageid,
                             "newrevid": revid}}
        if params.get("prop") == "revisions":
            rvprop = str(params.get("rvprop") or "")
            if "size" in rvprop:
                text = state.get("readback", state.get("text", ""))
                return {"query": {"pages": {str(pageid): {
                    "pageid": pageid,
                    "title": params.get("titles") or "Page",
                    "revisions": [{"revid": revid,
                                   "size": len(text.encode("utf-8")),
                                   "slots": {"main": {"*": text}}}]}}}}
            if existing is None:
                return {"query": {"pages": {"-1": {"missing": ""}}}}
            return {"query": {"pages": {str(pageid): {
                "pageid": pageid, "title": "Page",
                "revisions": [{"slots": {"main": {"*": existing}}}]}}}}
        return {}
    return fake


def _edit_call(calls):
    """The action=edit call out of a recorded _mw_api call list — the
    post-write readback is a query, not an edit."""
    return [c for c in calls if c[0].get("action") == "edit"][-1]


class PubTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.box = pub.Outbox(self.tmp / "state")
        self.noise = pub.NoisePolicy(self.tmp / "noise.json",
                                     progress_min_s=900,
                                     alert_min_s=60,
                                     telegram_min_s=600)

    def rejects(self, fn, frag):
        try:
            fn()
        except pub.PubError as e:
            self.assertIn(frag, str(e))
            return
        raise AssertionError(f"expected PubError containing {frag!r}")


class EventSchemaTest(PubTestBase):
    def test_required_fields(self):
        self.rejects(lambda: pub.validate_event({}), "kind must be")
        self.rejects(lambda: pub.validate_event(ev(kind="nope")),
                     "kind must be")
        self.rejects(lambda: pub.validate_event(ev(title="  ")),
                     "title required")
        self.rejects(lambda: pub.validate_event(
            ev(source="")), "source required")
        self.rejects(lambda: pub.validate_event(
            ev(source="Bad Name!")), "source required")
        self.rejects(lambda: pub.validate_event(
            ev(confidence="guessed")), "confidence must be")
        self.rejects(lambda: pub.validate_event(
            ev(visibility="world")), "visibility must be")
        self.rejects(lambda: pub.validate_event(
            ev(occurred_at="yesterday-ish")), "occurred_at must be")
        self.rejects(lambda: pub.validate_event(
            ev(card="Bad..Card")), "card must match")

    def test_body_required_kinds(self):
        for k in ("lesson", "report", "news"):
            self.rejects(lambda: pub.validate_event(
                ev(kind=k, evidence=["e"])), "body required")
        # progress/milestone/alert get by on a title
        for k in ("progress", "milestone", "alert"):
            e = pub.validate_event(ev(kind=k))
            self.assertEqual(e["kind"], k)

    def test_news_evidence_and_public_gate(self):
        self.rejects(lambda: pub.validate_event(
            ev(kind="news", body="b")), "news requires")
        self.rejects(lambda: pub.validate_event(
            ev(kind="news", body="b", evidence=["http://x"],
               visibility="public")), "public news requires")
        e = pub.validate_event(
            ev(kind="news", body="b", evidence=["http://x"],
               visibility="public", confidence="verified"))
        self.assertEqual(e["visibility"], "public")
        # members news needs evidence but not verified confidence
        e = pub.validate_event(ev(kind="news", body="b",
                                  evidence=["http://x"],
                                  visibility="members"))
        self.assertEqual(e["confidence"], "observed")

    def test_defaults_private_first(self):
        e = pub.validate_event(ev())
        self.assertEqual(e["visibility"], "private")
        self.assertEqual(e["confidence"], "observed")
        self.assertTrue(e["occurred_at"])
        self.assertTrue(e["event_id"].startswith("evt-"))
        self.assertTrue(e["idempotency_key"].startswith("pub-"))

    def test_deterministic_idempotency(self):
        a = pub.validate_event(ev(title="same"))
        b = pub.validate_event(ev(title="same"))
        self.assertEqual(a["idempotency_key"], b["idempotency_key"])
        self.assertEqual(a["event_id"], b["event_id"])
        c = pub.validate_event(
            ev(title="same", idempotency_key="my-key", event_id="evt-1"))
        self.assertEqual(c["idempotency_key"], "my-key")
        self.assertEqual(c["event_id"], "evt-1")

    def test_refs_and_lists(self):
        e = pub.validate_event(ev(
            project="devnest", job="job-1", card="card-1",
            parent="job-0", evidence=["a", "b"], media=["m.png"],
            audience=["tony"], meta={"x": 1}))
        self.assertEqual(e["project"], "devnest")
        self.assertEqual(e["job"], "job-1")
        self.assertEqual(e["card"], "card-1")
        self.assertEqual(e["parent"], "job-0")
        self.assertEqual(e["evidence"], ["a", "b"])
        self.assertEqual(e["media"], ["m.png"])
        self.rejects(lambda: pub.validate_event(
            ev(sinks=[])), "sinks must be a non-empty list")

    def test_document_kinds_keep_page_sized_bodies(self):
        # card lesson-body-max-20000-silent-truncation-190549: lesson/
        # report/news bodies are document payloads — the old silent
        # BODY_MAX cut lost lesson tails on re-file.
        big = "<p>" + "x" * (pub.BODY_MAX + 5000) + "</p>"
        for k in ("lesson", "report", "news"):
            e = pub.validate_event(ev(
                kind=k, body=big,
                evidence=["https://x"] if k == "news" else []))
            self.assertEqual(e["body"], big.strip())

    def test_document_body_hard_cap_is_loud(self):
        # past DOC_BODY_MAX the write fails loudly (400) instead of
        # silently keeping a truncated payload
        big = "x" * (pub.DOC_BODY_MAX + 1)
        for k in ("lesson", "report", "news"):
            self.rejects(lambda: pub.validate_event(
                ev(kind=k, body=big,
                   evidence=["https://x"] if k == "news" else [])),
                "exceeds")

    def test_notification_kinds_still_truncate(self):
        # progress/milestone/alert bodies are advisory comms lines —
        # the quiet 20k bound stays for them
        big = "x" * (pub.BODY_MAX + 100)
        e = pub.validate_event(ev(kind="progress", body=big))
        self.assertEqual(len(e["body"]), pub.BODY_MAX)


class SchemaV2Test(PubTestBase):
    """ReportEvent schema v2 (card tg-report-event-schema-freshness):
    sections/artifacts/sources/freshness/actions are additive fields;
    media+artifacts are one unified field; freshness lint warns (never
    rejects) on report/news/milestone without freshness.kind."""

    def test_new_fields_accepted(self):
        e = pub.validate_event(ev(
            kind="report", body="b",
            sections=[{"heading": "Exec", "body": "up 3%",
                       "freshness": {"kind": "eod",
                                     "as_of": "2026-12-29"}},
                      {"heading": "Detail", "body": "x"}],
            artifacts=[{"type": "png", "ref": "/tmp/chart.png",
                        "caption": "allocation"},
                       "https://x/report.txt"],
            media=["gdrive:legacy/ref.png"],
            sources=["set.csv", "journal"],
            freshness={"kind": "stmt", "as_of": "2026-11-30"},
            actions=[{"label": "Open", "url": "https://x"},
                     {"label": "Cmd", "command": "refresh"}]))
        self.assertEqual(len(e["sections"]), 2)
        self.assertEqual(e["sections"][0]["freshness"]["kind"], "eod")
        self.assertNotIn("freshness", e["sections"][1])
        self.assertEqual(e["sources"], ["set.csv", "journal"])
        self.assertEqual(e["freshness"],
                         {"as_of": "2026-11-30", "kind": "stmt"})
        self.assertEqual(len(e["actions"]), 2)
        self.assertEqual(e["actions"][1]["url"], "refresh")

    def test_media_artifacts_unified_and_deduped(self):
        # bare string refs and structured dicts land in one artifacts
        # list; `media` stays the flat ref list for old consumers;
        # a ref present in both keys is not duplicated.
        e = pub.validate_event(ev(
            media=["chart.png", {"type": "html", "path": "/tmp/r.html",
                                 "caption": "full"}],
            artifacts=[{"type": "png", "ref": "chart.png"},
                       "notes.txt"]))
        refs = [(a["type"], a["ref"]) for a in e["artifacts"]]
        self.assertEqual(refs.count(("png", "chart.png")), 1)
        self.assertIn(("html", "/tmp/r.html"), refs)
        self.assertIn(("text", "notes.txt"), refs)
        self.assertEqual(e["media"],
                         ["chart.png", "/tmp/r.html", "notes.txt"])

    def test_artifact_type_inference_and_validation(self):
        e = pub.validate_event(ev(artifacts=["a.png", "b.htm",
                                             "c.txt"]))
        types = {a["ref"]: a["type"] for a in e["artifacts"]}
        self.assertEqual(types["a.png"], "png")
        self.assertEqual(types["b.htm"], "html")
        self.assertEqual(types["c.txt"], "text")
        self.rejects(lambda: pub.validate_event(
            ev(artifacts=[{"type": "video", "ref": "x"}])),
            "type must be one of")
        self.rejects(lambda: pub.validate_event(
            ev(artifacts=[{"type": "png"}])), "needs ref or path")

    def test_sections_and_actions_validation(self):
        self.rejects(lambda: pub.validate_event(
            ev(sections=[{"body": "no heading"}])),
            "heading required")
        self.rejects(lambda: pub.validate_event(
            ev(actions=[{"label": "no url"}])),
            "needs label and url")

    def test_freshness_validation(self):
        self.rejects(lambda: pub.validate_event(
            ev(freshness={"kind": "realtime"})),
            "freshness.kind must be one of")
        self.rejects(lambda: pub.validate_event(
            ev(freshness={"kind": "eod", "as_of": "yesterday"})),
            "as_of must be ISO-8601")
        self.rejects(lambda: pub.validate_event(
            ev(freshness="live")), "freshness must be an object")
        # empty dict normalizes away
        e = pub.validate_event(ev(freshness={}))
        self.assertIsNone(e["freshness"])

    def test_freshness_lint_warns_not_rejects(self):
        # report/news/milestone without freshness.kind -> warning,
        # the event still validates
        for k in ("report", "milestone"):
            e = pub.validate_event(
                ev(kind=k, body="b",
                   evidence=["http://x"] if k == "report" else []))
            self.assertTrue(any("freshness" in w
                                for w in e["warnings"]), k)
        e = pub.validate_event(ev(kind="news", body="b",
                                  evidence=["http://x"]))
        self.assertTrue(e["warnings"])
        # declaring freshness silences the lint; progress/lesson/alert
        # are not linted
        e = pub.validate_event(ev(kind="report", body="b",
                                  freshness={"kind": "eod"}))
        self.assertEqual(e["warnings"], [])
        for k in ("progress", "lesson", "alert"):
            e = pub.validate_event(ev(kind=k, body="b",
                                      evidence=["http://x"]
                                      if k == "lesson" else []))
            self.assertEqual(e["warnings"], [], k)

    def test_freshness_badge_vocabulary(self):
        # assessment §3d: ·live / ·EOD / ·stmt <month> / ·NAV <date> /
        # ·wk / ·qtr
        self.assertEqual(pub.freshness_badge({"kind": "live"}),
                         "·live")
        self.assertEqual(pub.freshness_badge({"kind": "eod"}), "·EOD")
        self.assertEqual(
            pub.freshness_badge({"kind": "stmt",
                                 "as_of": "2026-11-30"}),
            "·stmt Nov")
        self.assertEqual(
            pub.freshness_badge({"kind": "nav",
                                 "as_of": "2026-12-26"}),
            "·NAV 2026-12-26")
        self.assertEqual(pub.freshness_badge({"kind": "weekly"}),
                         "·wk")
        self.assertEqual(pub.freshness_badge({"kind": "quarterly"}),
                         "·qtr")
        self.assertEqual(pub.freshness_badge({}), "")
        self.assertEqual(pub.freshness_badge(None), "")

    def test_badge_number_lines(self):
        text = "Portfolio 04:02 — ฿5,500,000\nno digits here\n" \
               "already ·live tagged 3"
        out = pub.badge_number_lines(text, "·EOD")
        self.assertIn("฿5,500,000 ·EOD", out)
        self.assertIn("\nno digits here\n", out)
        self.assertNotIn("no digits here ·EOD", out)
        # already-badged lines are left alone (idempotent)
        self.assertIn("already ·live tagged 3", out)
        self.assertNotIn("tagged 3 ·EOD", out)
        # no badge -> passthrough
        self.assertEqual(pub.badge_number_lines(text, ""), text)

    def test_telegram_render_badges_number_lines(self):
        e = pub.validate_event(ev(
            kind="milestone", title="Digest",
            body="Gold 10.5 BG — ฿1,000,000\nplain words only",
            freshness={"kind": "eod", "as_of": "2026-12-29"},
            visibility="members"))
        text = pub.TelegramSink.render(e)
        self.assertIn("฿1,000,000 ·EOD", text)
        self.assertIn("plain words only", text)
        self.assertNotIn("plain words only ·EOD", text)

    def test_telegram_render_section_badges(self):
        e = pub.validate_event(ev(
            kind="report", body="Top 3 things",
            sections=[{"heading": "Live tape", "body": "px 100.5",
                       "freshness": {"kind": "live"}},
                      {"heading": "Books", "body": "nav 1.02"}],
            freshness={"kind": "stmt", "as_of": "2026-11-30"},
            visibility="members"))
        text = pub.TelegramSink.render(e)
        self.assertIn("Live tape", text)
        self.assertIn("px 100.5 ·live", text)
        # section without its own freshness falls back to event badge
        self.assertIn("nav 1.02 ·stmt Nov", text)

    def test_render_markdown_full(self):
        e = pub.validate_event(ev(
            kind="report", body="Body line 42",
            sections=[{"heading": "Sec", "body": "sec 7",
                       "freshness": {"kind": "nav",
                                     "as_of": "2026-12-26"}}],
            artifacts=[{"type": "png", "ref": "/tmp/c.png",
                        "caption": "chart"}],
            sources=["set.csv"],
            freshness={"kind": "eod", "as_of": "2026-12-29"},
            actions=[{"label": "Open", "url": "https://x"}],
            visibility="members"))
        md = pub.render_markdown(e)
        self.assertIn("## ", md)
        self.assertIn("freshness: eod", md)
        self.assertIn("Body line 42 ·EOD", md)
        self.assertIn("### Sec", md)
        self.assertIn("sec 7 ·NAV 2026-12-26", md)
        self.assertIn("[png](/tmp/c.png)", md)
        self.assertIn("sources: set.csv", md)
        self.assertIn("[Open](https://x)", md)

    def test_publish_event_surfaces_warnings(self):
        rec = RecSink()
        sinks = {"mock": rec}
        res = pub.publish_event(
            pub.validate_event(ev(kind="report", body="b")),
            sinks, self.box, self.noise, "t")
        self.assertTrue(any("freshness" in w
                            for w in res.get("warnings", [])))


class RoutingTest(PubTestBase):
    def test_default_routes(self):
        self.assertEqual(pub.DEFAULT_ROUTES["progress"],
                         ["job", "board"])
        # progress never defaults to telegram/news — no heartbeats
        for k, route in pub.DEFAULT_ROUTES.items():
            if k == "progress":
                self.assertNotIn("telegram", route)
                self.assertNotIn("news", route)
        self.assertIn("telegram", pub.DEFAULT_ROUTES["alert"])
        self.assertIn("news", pub.DEFAULT_ROUTES["news"])

    def test_explicit_sinks_and_unknown(self):
        sinks = {"a": RecSink("a"), "b": RecSink("b")}
        res = pub.publish_event(
            ev(sinks=["a"]), sinks, self.box, self.noise, "t")
        self.assertEqual(list(res["receipts"]), ["a"])
        self.assertEqual(len(sinks["a"].events), 1)
        self.assertEqual(len(sinks["b"].events), 0)
        self.rejects(lambda: pub.publish_event(
            ev(sinks=["a", "zzz"]), sinks, self.box, self.noise, "t"),
            "unknown sink")

    def test_same_event_to_two_sinks(self):
        """Provider-neutrality proof: the wp-like adapter and a second
        sink receive the byte-identical canonical event."""
        rec = RecSink("wp-like")
        js = pub.JsonSink(self.tmp / "out.jsonl")
        sinks = {"wp-like": rec, "json": js}
        e = pub.validate_event(ev(kind="milestone", job="j1",
                                  visibility="members"))
        res = pub.publish_event(
            {**e, "sinks": ["wp-like", "json"]}, sinks,
            self.box, self.noise, "t")
        self.assertEqual(res["receipts"]["wp-like"]["status"],
                         "delivered")
        line = json.loads(
            (self.tmp / "out.jsonl").read_text().splitlines()[-1])
        self.assertEqual(rec.events[0], line["event"])
        self.assertEqual(rec.events[0]["event_id"], res["event_id"])

    def test_unrouted_kind_defaults_nothing(self):
        sinks = {"x": RecSink("x")}
        # no default routes match registry names -> empty receipts,
        # event still recorded (not an error — callers pick sinks)
        res = pub.publish_event(ev(), sinks, self.box, self.noise, "t")
        self.assertEqual(res["receipts"], {})


class VisibilityTest(PubTestBase):
    def test_private_never_reaches_members(self):
        mem = RecSink("mem", surface="members")
        prv = RecSink("prv", surface="private")
        sinks = {"mem": mem, "prv": prv}
        res = pub.publish_event(
            ev(sinks=["mem", "prv"]), sinks, self.box, self.noise, "t")
        self.assertEqual(res["receipts"]["mem"]["status"], "skipped")
        self.assertIn("visibility", res["receipts"]["mem"]["reason"])
        self.assertEqual(res["receipts"]["prv"]["status"], "delivered")
        self.assertEqual(len(mem.events), 0)

    def test_public_reaches_all_surfaces(self):
        sinks = {"a": RecSink("a", surface="public"),
                 "b": RecSink("b", surface="members"),
                 "c": RecSink("c", surface="private")}
        res = pub.publish_event(
            ev(visibility="public", sinks=["a", "b", "c"]),
            sinks, self.box, self.noise, "t")
        for r in res["receipts"].values():
            self.assertEqual(r["status"], "delivered")

    def test_sink_capability_kind_and_evidence(self):
        narrow = RecSink("narrow", kinds={"lesson"})
        needev = pub.Sink("needev", surface="private",
                          evidence_required=True)
        needev.publish = lambda e: {"ref": "x"}
        sinks = {"narrow": narrow, "needev": needev}
        res = pub.publish_event(
            ev(kind="progress", sinks=["narrow", "needev"]),
            sinks, self.box, self.noise, "t")
        self.assertEqual(res["receipts"]["narrow"]["status"], "skipped")
        self.assertIn("unsupported", res["receipts"]["narrow"]["reason"])
        self.assertIn("evidence", res["receipts"]["needev"]["reason"])

    def test_capabilities_report(self):
        s = pub.TelegramSink(poster=lambda p: {"ok": True})
        caps = s.capabilities()
        self.assertEqual(caps["surface"], "members")
        self.assertIn("milestone", caps["kinds"])
        self.assertNotIn("progress", caps["kinds"])


class IdempotencyTest(PubTestBase):
    def test_retry_dedupes(self):
        rec = RecSink()
        sinks = {"mock": rec}
        res1 = pub.publish_event(
            ev(sinks=["mock"]), sinks, self.box, self.noise, "t")
        res2 = pub.publish_event(
            ev(sinks=["mock"]), sinks, self.box, self.noise, "t")
        self.assertFalse(res1["deduped"])
        self.assertTrue(res2["deduped"])
        self.assertEqual(len(rec.events), 1)
        self.assertEqual(res2["receipts"]["mock"]["status"], "delivered")

    def test_distinct_keys_deliver(self):
        rec = RecSink()
        sinks = {"mock": rec}
        pub.publish_event(ev(title="one", sinks=["mock"]),
                          sinks, self.box, self.noise, "t")
        pub.publish_event(ev(title="two", sinks=["mock"]),
                          sinks, self.box, self.noise, "t")
        self.assertEqual(len(rec.events), 2)


class OutboxTest(PubTestBase):
    def test_failure_queues_then_drains(self):
        bad = RecSink("flaky", fail=True)
        sinks = {"flaky": bad}
        res = pub.publish_event(
            ev(sinks=["flaky"]), sinks, self.box, self.noise, "t")
        self.assertEqual(res["receipts"]["flaky"]["status"], "queued")
        self.assertEqual(self.box.pending_count(), 1)
        # not due yet
        res = self.box.drain(sinks)
        self.assertEqual(res["pending"], 1)
        # force due: fix the sink and backdate next_at
        bad.fail = False
        entries = self.box._pending()
        entries[0]["next_at"] = 0
        self.box._write_pending(entries)
        res = self.box.drain(sinks)
        self.assertEqual(len(res["delivered"]), 1)
        self.assertEqual(res["pending"], 0)
        self.assertEqual(len(bad.events), 1)
        # delivered receipt merged into delivered.json
        key = pub.validate_event(ev())["idempotency_key"]
        stored = self.box.delivered(key)
        self.assertEqual(stored["receipts"]["flaky"]["via"], "outbox")

    def test_dead_letter_after_cap(self):
        bad = RecSink("dead", fail=True)
        sinks = {"dead": bad}
        pub.publish_event(ev(sinks=["dead"]), sinks,
                          self.box, self.noise, "t")
        for _ in range(pub.Outbox.MAX_ATTEMPTS + 1):
            entries = self.box._pending()
            for e in entries:
                e["next_at"] = 0
            self.box._write_pending(entries)
            self.box.drain(sinks)
        self.assertEqual(self.box.pending_count(), 0)
        dead = (self.tmp / "state" / "dead.jsonl").read_text().splitlines()
        self.assertEqual(len(dead), 1)

    def test_unknown_sink_dead_letters(self):
        bad = RecSink("gone", fail=True)
        pub.publish_event(ev(sinks=["gone"]), {"gone": bad},
                          self.box, self.noise, "t")
        entries = self.box._pending()
        entries[0]["next_at"] = 0
        self.box._write_pending(entries)
        res = self.box.drain({})   # registry lost the sink
        self.assertEqual(res["dead"], 1)


class HangSink(pub.Sink):
    """Sink that hangs — proves the per-sink deadline bounds it."""

    def __init__(self, name="hang", sleep_s=30):
        super().__init__(name=name, surface="private", kinds=pub.KINDS)
        self.sleep_s = sleep_s
        self.events = []

    def publish(self, ev):
        time.sleep(self.sleep_s)
        self.events.append(dict(ev))
        return {"ref": "hang:done"}


class DeadlineTest(PubTestBase):
    """Card board-api-wedged-8min-on-hung-outbound-h-389be8: urllib's
    timeout is per-socket-op, not a deadline — run_bounded + the
    per-sink deadline + the drain budget keep one hung peer from
    parking the write door."""

    def test_run_bounded_returns_and_times_out(self):
        self.assertEqual(pub.run_bounded(lambda: 42, 5, "ok"), 42)
        t0 = time.monotonic()
        with self.assertRaises(pub.DeadlineError):
            pub.run_bounded(lambda: time.sleep(30), 0.2, "slow")
        self.assertLess(time.monotonic() - t0, 10)

    def test_hung_sink_queues_not_wedges(self):
        real = pub.PUB_SINK_DEADLINE_S
        pub.PUB_SINK_DEADLINE_S = 0.3
        try:
            hang = HangSink()
            res = pub.publish_event(
                ev(sinks=["hang"]), {"hang": hang},
                self.box, self.noise, "t")
            self.assertEqual(
                res["receipts"]["hang"]["status"], "queued")
            self.assertIn("deadline", res["receipts"]["hang"]
                          .get("reason", ""))
            self.assertEqual(self.box.pending_count(), 1)
        finally:
            pub.PUB_SINK_DEADLINE_S = real

    def test_drain_budget_defers_backlog(self):
        # two due entries; a zero budget must defer every launch
        rec = RecSink()
        for i in range(2):
            self.box.enqueue(
                pub.validate_event(ev(title=f"t{i}", sinks=["mock"])),
                "mock", "seed", now="2020-01-01T00:00:00+00:00")
        res = self.box.drain({"mock": rec}, budget_s=0)
        self.assertEqual(res["deferred"], 2)
        self.assertEqual(res["pending"], 2)
        self.assertEqual(rec.events, [])

    def test_flock_bounded_times_out(self):
        f = self.tmp / "held.lock"
        fd = f.open("w")
        fcntl.flock(fd, fcntl.LOCK_EX)
        try:
            with f.open("a") as fh, self.assertRaises(TimeoutError):
                pub._flock_bounded(fh, timeout_s=0.2)
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
            fd.close()


class NoiseTest(PubTestBase):
    def test_progress_throttled_per_topic(self):
        rec = RecSink()
        sinks = {"mock": rec}
        r1 = pub.publish_event(
            ev(job="j1", sinks=["mock"]), sinks, self.box,
            self.noise, "t", now="2026-10-26T10:00:00+00:00")
        self.assertEqual(r1["receipts"]["mock"]["status"], "delivered")
        r2 = pub.publish_event(
            ev(job="j1", title="different title", sinks=["mock"],
               idempotency_key="k2"),
            sinks, self.box, self.noise, "t",
            now="2026-10-26T10:05:00+00:00")
        self.assertEqual(r2["receipts"]["mock"]["status"], "suppressed")
        # a different topic is NOT suppressed — throttle is per topic
        r3 = pub.publish_event(
            ev(job="j2", sinks=["mock"], idempotency_key="k3"),
            sinks, self.box, self.noise, "t",
            now="2026-10-26T10:05:00+00:00")
        self.assertEqual(r3["receipts"]["mock"]["status"], "delivered")

    def test_milestone_not_throttled_force_bypasses(self):
        rec = RecSink()
        sinks = {"mock": rec}
        pub.publish_event(
            ev(kind="milestone", job="j1", sinks=["mock"]),
            sinks, self.box, self.noise, "t")
        r = pub.publish_event(
            ev(kind="milestone", job="j1", sinks=["mock"],
               idempotency_key="k2"),
            sinks, self.box, self.noise, "t")
        self.assertEqual(r["receipts"]["mock"]["status"], "delivered")
        r = pub.publish_event(
            ev(job="j1", sinks=["mock"], idempotency_key="k3",
               force=True),
            sinks, self.box, self.noise, "t")
        self.assertEqual(r["receipts"]["mock"]["status"], "delivered")

    def test_telegram_floor(self):
        posted = []
        tg = pub.TelegramSink(
            url="mock://tg", poster=lambda p: posted.append(p) or {"ok": True})
        sinks = {"telegram": tg}
        ev1 = pub.validate_event(
            ev(kind="alert", title="a1", card="c1", visibility="members"))
        r = pub.publish_event({**ev1, "sinks": ["telegram"]},
                              sinks, self.box, self.noise, "t",
                              now="2026-10-26T10:00:00+00:00")
        self.assertEqual(r["receipts"]["telegram"]["status"], "delivered")
        ev2 = pub.validate_event(
            ev(kind="milestone", title="a2", card="c1",
               visibility="members"))
        r = pub.publish_event({**ev2, "sinks": ["telegram"]},
                              sinks, self.box, self.noise, "t",
                              now="2026-10-26T10:01:00+00:00")
        self.assertEqual(r["receipts"]["telegram"]["status"],
                         "suppressed")
        self.assertEqual(len(posted), 1)

    def test_telegram_render(self):
        e = pub.validate_event(
            ev(kind="news", title="Flood watch upgraded",
               body="Three agencies confirm.", evidence=["http://x"],
               visibility="members"))
        text = pub.TelegramSink.render(e)
        self.assertIn("[DevNest news]", text)
        self.assertIn("Flood watch upgraded", text)
        self.assertIn("http://x", text)

    def test_telegram_uses_project_card_and_job_refs_for_topic_routing(self):
        posted = []

        def poster(payload):
            posted.append(dict(payload))
            return {"ok": True, "message_thread_id": 33}

        tg = pub.TelegramSink(poster=poster)
        e = pub.validate_event(ev(
            kind="milestone", title="Preview rendered",
            project="kk-video-c9f99fee6146",
            job="kk-video-c9f99fee6146-preview",
            card="kk-video-c9f99fee6146",
            visibility="members"))
        tg.publish(e)
        self.assertEqual(posted[0]["project_id"], "kk-video-c9f99fee6146")
        self.assertEqual(posted[0]["card_ref"], "kk-video-c9f99fee6146")
        self.assertEqual(posted[0]["job_ref"],
                         "kk-video-c9f99fee6146-preview")
        self.assertNotIn("message_thread_id", posted[0])

    def test_telegram_explicit_thread_overrides_project_refs(self):
        posted = []

        def poster(payload):
            posted.append(dict(payload))
            return {"ok": True, "message_thread_id": 44}

        tg = pub.TelegramSink(poster=poster)
        e = pub.validate_event(ev(
            kind="milestone", title="Pinned elsewhere",
            project="kk-video-c9f99fee6146", card="kk-video-c9f99fee6146",
            visibility="members", meta={"tg_thread_id": 44}))
        tg.publish(e)
        self.assertEqual(posted[0]["message_thread_id"], 44)
        self.assertNotIn("project_id", posted[0])
        self.assertNotIn("card_ref", posted[0])

    def test_telegram_render_includes_artifact_refs_and_qc_meta(self):
        e = pub.validate_event(ev(
            kind="milestone", title="Preview artifact ready",
            body="Rendered teaser.",
            media=["gdrive:ada-nest/projects/kk-video/teaser.mp4"],
            meta={"qc": "pass", "sha256": "abc123",
                  "job_status": "done"},
            visibility="members"))
        text = pub.TelegramSink.render(e)
        self.assertIn("refs: gdrive:ada-nest/projects/kk-video/teaser.mp4",
                      text)
        self.assertIn("qc=pass", text)
        self.assertIn("sha256=abc123", text)
        self.assertIn("job_status=done", text)

    def test_mediawiki_sink_login_edit_and_metadata(self):
        calls = []
        state = {}

        sink = pub.MediaWikiSink(
            "https://wiki.example/api.php", "ada", "secret",
            api=_mw_api(calls, state, pageid=7, revid=8))
        e = pub.validate_event(ev(
            kind="news", title="Thailand AI update", body="A test story.",
            evidence=["https://example/source"], confidence="verified",
            visibility="public", meta={
                "wiki_title": "News/Countries/Thailand/AI/Test",
                "summary": "Verified Thailand AI test story.",
                "geo_scope": "country", "country": "Thailand",
                "region": "Asia", "topic": "Artificial Intelligence",
            }))
        result = sink.publish(e)
        self.assertEqual(result["pageid"], 7)
        self.assertEqual(result["revid"], 8)
        self.assertEqual(result["readback"]["revid"], 8)
        edit_call = _edit_call(calls)
        edit = edit_call[0]
        self.assertEqual(edit["title"], "News/Countries/Thailand/AI/Test")
        self.assertIn("Thailand AI update", edit["text"])
        self.assertIn("Quick summary:", edit["text"])
        self.assertIn("Category:News/Geography/Thailand", edit["text"])
        self.assertTrue(edit_call[1])
        # OPS-2450: a post-write readback query ran after the edit
        rb = [c for c in calls
              if "size" in str(c[0].get("rvprop") or "")]
        self.assertTrue(rb)

    def test_mediawiki_sink_desk_category_follows_meta_desk(self):
        calls = []
        state = {}

        sink = pub.MediaWikiSink(
            "https://wiki.example/api.php", "ada", "secret",
            api=_mw_api(calls, state, pageid=7, revid=8))
        e = pub.validate_event(ev(
            kind="news", title="Market digest", body="Items.",
            evidence=["https://example/source"], confidence="verified",
            visibility="public", meta={
                "wiki_title": "News/Desks/Markets/2026-12-13",
                "summary": "Daily market news digest.",
                "desk": "Markets", "topic": "markets",
            }))
        sink.publish(e)
        text = _edit_call(calls)[0]["text"]
        self.assertIn("Category:News/Desks/Markets", text)
        self.assertIn("|desk=Markets", text)
        self.assertNotIn("News/Desks/DevNest", text)

    def test_mediawiki_sink_blank_readback_fails_write(self):
        # OPS-2450 regression: edit returns Success but the stored
        # revision is empty — publish must fail loudly, not report
        # delivered (the Reports:Trading-Strategy-Evaluation-Program
        # blanking incidents, revids 1650/1658/1664).
        calls = []
        state = {"readback": ""}
        sink = pub.MediaWikiSink(
            "https://wiki.example/api.php", "ada", "secret",
            api=_mw_api(calls, state, pageid=7, revid=8))
        e = pub.validate_event(ev(
            kind="news", title="Blank test", body="body",
            evidence=["https://example/source"], confidence="verified",
            visibility="public", meta={
                "wiki_title": "News/Countries/Thailand/AI/Blank",
                "summary": "blank readback test."}))
        with self.assertRaises(pub.WikiReadbackError):
            sink.publish(e)

    def test_mediawiki_sink_markerless_readback_fails_write(self):
        # readback returns *different* content — event marker missing
        # and expect_text diverges -> loud failure.
        calls = []
        state = {"readback": "some other page entirely\n"}
        sink = pub.MediaWikiSink(
            "https://wiki.example/api.php", "ada", "secret",
            api=_mw_api(calls, state, pageid=7, revid=8))
        e = pub.validate_event(ev(
            kind="news", title="Divergent test", body="body",
            evidence=["https://example/source"], confidence="verified",
            visibility="public", meta={
                "wiki_title": "News/Countries/Thailand/AI/Divergent",
                "summary": "divergent readback test."}))
        with self.assertRaises(pub.WikiReadbackError):
            sink.publish(e)

    def test_mediawiki_sink_is_public_only(self):
        sink = pub.MediaWikiSink(
            "https://wiki.example/api.php", "ada", "secret",
            api=lambda *_: {})
        e = pub.validate_event(ev(
            kind="news", title="private", body="test",
            evidence=["https://example/source"], visibility="members"))
        reason = sink.check(e)
        self.assertIn("visibility", reason)

    def test_mediawiki_private_sink_accepts_private_namespace_only(self):
        sink = pub.MediaWikiSink(
            "https://wiki.example/api.php", "ada", "secret",
            api=lambda *_: {}, name="wiki-private", surface="private",
            namespace_prefix="PrivateNews:")
        private = pub.validate_event(ev(
            kind="news", title="private", body="test",
            evidence=["https://example/source"], visibility="private",
            meta={"wiki_title": "PrivateNews/Countries/Thailand/test",
                  "summary": "Private review test."}))
        self.assertIsNone(sink.check(private))
        public = pub.validate_event(ev(
            kind="news", title="public", body="test",
            evidence=["https://example/source"], visibility="public",
            confidence="verified",
            meta={"wiki_title": "News/Countries/Thailand/test",
                  "summary": "Public test."}))
        self.assertIn("private events only", sink.check(public))


class HtmlToWikitextTest(unittest.TestCase):
    """Lesson-body HTML -> wikitext converter
    (card wiki-member-knowledge-surface-migrate-wp-3a1cf2)."""

    def test_basic_markup(self):
        html = ("<p>Intro <strong>bold</strong> and <em>it</em>.</p>"
                "<h3>ไทย</h3><p>ไทย body</p><hr>"
                "<ul><li>one</li><li>two</li></ul>"
                "<p><a href='https://x/y'>the link</a></p>")
        wt = pub.html_to_wikitext(html)
        self.assertIn("'''bold'''", wt)
        self.assertIn("''it''", wt)
        self.assertIn("=== ไทย ===", wt)
        self.assertIn("----", wt)
        self.assertIn("* one\n* two", wt)
        self.assertIn("[https://x/y the link]", wt)

    def test_nested_lists_and_ol(self):
        html = ("<ol><li>a<ul><li>a1</li><li>a2</li></ul></li>"
                "<li>b</li></ol>")
        wt = pub.html_to_wikitext(html)
        self.assertIn("# a", wt)
        self.assertIn("#* a1\n#* a2", wt)
        self.assertIn("# b", wt)

    def test_bare_url_link_and_h1(self):
        wt = pub.html_to_wikitext(
            "<h1>T</h1><p><a href='https://x/y'>https://x/y</a></p>")
        self.assertTrue(wt.startswith("== T =="))
        self.assertIn("[https://x/y]", wt)

    def test_script_style_dropped_unknown_flattened(self):
        wt = pub.html_to_wikitext(
            "<p>keep<style>.x{}</style><script>bad()</script>"
            "<marquee>me</marquee></p>")
        self.assertIn("keep", wt)
        self.assertIn("me", wt)
        self.assertNotIn("bad()", wt)
        self.assertNotIn(".x{}", wt)

    def test_img_becomes_labeled_link(self):
        wt = pub.html_to_wikitext(
            '<p>see<img src="https://x/y/chart.png" alt="cost chart">'
            " below</p><img src='https://x/y/d.png'/>")
        self.assertIn("[https://x/y/chart.png cost chart]", wt)
        self.assertIn("[https://x/y/d.png d.png]", wt)
        self.assertIn("see", wt)
        self.assertIn("below", wt)


class WikiTableLintTest(unittest.TestCase):
    """lint_wikitext_tables — the 2026-12-23 merged-row breakage guard:
    rows without '|-' collapse into one <tr>; lone '|' never splits
    cells (card follow-up to the 25-page wiki table repair)."""

    def test_merged_table_flagged(self):
        wt = ("{| class=wikitable\n! a !! b\n"
              "| 1 || 2\n| 3 || 4\n|}")
        probs = pub.lint_wikitext_tables(wt)
        self.assertTrue(any("|-" in p for p in probs))

    def test_lone_pipe_flagged(self):
        wt = ("{| class=wikitable\n|-\n! a !! b\n|-\n"
              "| 1 | 2 | 3 |\n|}")
        probs = pub.lint_wikitext_tables(wt)
        self.assertTrue(any("lone" in p for p in probs))

    def test_good_table_clean(self):
        wt = ("{| class=wikitable\n|-\n! a !! b\n|-\n"
              "| 1 || 2\n|-\n| 3 || 4\n|}")
        self.assertEqual(pub.lint_wikitext_tables(wt), [])

    def test_pipes_inside_links_and_templates_clean(self):
        wt = ("{| class=wikitable\n|-\n! a !! b\n|-\n"
              "| [[X|Y]] || {{t|p}} || [https://x|▶] || lit \\| pipe\n|}")
        self.assertEqual(pub.lint_wikitext_tables(wt), [])

    def test_single_row_table_clean(self):
        wt = "{| class=wikitable\n| only || one || row\n|}"
        self.assertEqual(pub.lint_wikitext_tables(wt), [])

    def test_no_table_clean(self):
        self.assertEqual(pub.lint_wikitext_tables(
            "hello | world\n{{template|a|b}}"), [])


class LessonWikiTitleTest(unittest.TestCase):
    def test_readable_title(self):
        self.assertEqual(pub.lesson_wiki_title("ada-nest-map"),
                         "Education:Ada-Nest-Map")
        self.assertEqual(pub.lesson_wiki_title("cloud object storage"),
                         "Education:Cloud Object Storage")
        self.assertEqual(pub.lesson_wiki_title("WP REST API"),
                         "Education:WP REST API")
        # forbidden title chars fold to spaces, md5 slug never leaks
        t = pub.lesson_wiki_title("a<b>[c]|d_{e}")
        self.assertNotRegex(t, r"[#<>\[\]|{}_]")


class WikiLessonSinkTest(PubTestBase):
    """WikiLessonSink — protected Education: namespace adapter."""

    def _sink(self, calls, state=None):
        return pub.WikiLessonSink(
            "https://wiki.example/api.php", "ada", "secret",
            api=_mw_api(calls, state if state is not None else {},
                        pageid=9, revid=10))

    def _ev(self, body="<p>Block storage <strong>basics</strong>.</p>",
            **meta):
        m = {"topic": "cloud object storage", "level": "working",
             "status": "open", "next_review": "2026-11-15",
             "wiki_title": "Education:Cloud Object Storage"}
        m.update(meta)
        return pub.validate_event(ev(
            kind="lesson", title="cloud object storage",
            body=body, visibility="private", meta=m))

    def test_publish_edit_and_metadata(self):
        calls = []
        r = self._sink(calls).publish(self._ev())
        self.assertEqual(r["pageid"], 9)
        edit = _edit_call(calls)[0]
        self.assertEqual(edit["title"], "Education:Cloud Object Storage")
        self.assertIn("{{แม่แบบ:Education", edit["text"])
        self.assertIn("|level=working", edit["text"])
        self.assertIn("|next_review=2026-11-15", edit["text"])
        self.assertIn("'''basics'''", edit["text"])   # html converted
        self.assertIn("[[Category:Education/Level/working]]",
                      edit["text"])
        self.assertIn("[[Category:Education/Topics/"
                      "cloud-object-storage]]", edit["text"])

    def test_wikitext_format_passthrough(self):
        calls = []
        self._sink(calls).publish(
            self._ev(format="wikitext",
                     body="already '''wiki''' text"))
        self.assertIn("already '''wiki''' text", _edit_call(calls)[0]["text"])

    def test_title_derives_from_topic(self):
        calls = []
        e = self._ev()
        del e["meta"]["wiki_title"]
        self._sink(calls).publish(e)
        self.assertEqual(_edit_call(calls)[0]["title"],
                         "Education:Cloud Object Storage")

    _OLD_PAGE = (
        "{{แม่แบบ:Education\n"
        "|topic=cloud object storage\n|level=working\n|source=voice\n"
        "|learned_at=2026-01-01\n|next_review=2026-02-01\n"
        "|status=learned\n|updated=2026-01-01\n|no_th=1\n"
        "|event_id=ev-old\n}}\n\nold body\n[[Category:Education]]\n")

    def _sink_with_page(self, calls, page_wikitext, state=None):
        """fake_api additionally answers the existing-page fetch the
        meta-merge makes (page_wikitext=None -> missing page)."""
        return pub.WikiLessonSink(
            "https://wiki.example/api.php", "ada", "secret",
            api=_mw_api(calls, state if state is not None else {},
                        pageid=9, revid=10, existing=page_wikitext))

    def _queries(self, calls):
        # pre-write existing-page fetches only — the OPS-2450
        # post-write readback also uses prop=revisions (rvprop carries
        # 'size') and is not what this counts.
        return [c[0] for c in calls
                if c[0].get("prop") == "revisions"
                and "size" not in str(c[0].get("rvprop") or "")]

    def test_sparse_meta_inherits_existing_state(self):
        calls = []
        e = self._ev()
        for k in ("learned_at", "next_review", "status", "level"):
            e["meta"].pop(k, None)
        self._sink_with_page(calls, self._OLD_PAGE).publish(e)
        text = _edit_call(calls)[0]["text"]
        self.assertIn("|learned_at=2026-01-01", text)
        self.assertIn("|next_review=2026-02-01", text)
        self.assertIn("|status=learned", text)
        self.assertIn("|level=working", text)
        self.assertIn("|source=voice", text)     # lesson_source merged

    def test_explicit_meta_wins_over_existing(self):
        calls = []
        e = self._ev(next_review="2026-12-31", status="open",
                     learned_at="2026-11-07", level="intro",
                     lesson_source="chat", no_th=True)
        self._sink_with_page(calls, self._OLD_PAGE).publish(e)
        text = _edit_call(calls)[0]["text"]
        self.assertIn("|next_review=2026-12-31", text)
        self.assertIn("|learned_at=2026-11-07", text)
        self.assertIn("|status=open", text)
        self.assertNotIn("|status=learned", text)

    def test_no_th_exemption_carried_on_thai_free_refile(self):
        calls = []
        e = self._ev()          # Thai-free body, no explicit no_th
        for k in ("learned_at", "next_review", "status"):
            e["meta"].pop(k, None)
        self._sink_with_page(calls, self._OLD_PAGE).publish(e)
        self.assertIn("|no_th=1", _edit_call(calls)[0]["text"])

    def test_no_th_exemption_dropped_when_thai_lands(self):
        calls = []
        e = self._ev(body="<p>มีไทยแล้ว</p>")
        for k in ("learned_at", "next_review", "status"):
            e["meta"].pop(k, None)
        self._sink_with_page(calls, self._OLD_PAGE).publish(e)
        self.assertIn("|no_th=\n", _edit_call(calls)[0]["text"])

    def test_full_meta_skips_existing_page_fetch(self):
        calls = []
        e = self._ev(learned_at="2026-11-07", lesson_source="chat",
                     no_th=True)
        self._sink_with_page(calls, self._OLD_PAGE).publish(e)
        self.assertFalse(self._queries(calls))
        self.assertIn("|learned_at=2026-11-07", _edit_call(calls)[0]["text"])

    def test_on_delivered_gets_merged_meta(self):
        # card lessons-mddb-mirror-thin: /publish lesson events routed to
        # wiki-education must still reach the chaba-lessons mirror; the
        # hook sees the post-merge event so sparse re-files keep the
        # preserved provenance the wiki page stored.
        calls = []
        seen = []

        sink = pub.WikiLessonSink(
            "https://wiki.example/api.php", "ada", "secret",
            api=_mw_api(calls, {}, pageid=9, revid=10,
                        existing=self._OLD_PAGE),
            on_delivered=lambda ev: seen.append(ev) or
            {"status": "delivered", "key": "lesson-x"})
        e = self._ev()
        for k in ("learned_at", "next_review", "status", "level"):
            e["meta"].pop(k, None)
        r = sink.publish(e)
        self.assertEqual(r["mddb"]["status"], "delivered")
        self.assertEqual(len(seen), 1)
        # merged meta — learned_at/next_review/status came from the page
        self.assertEqual(seen[0]["meta"]["learned_at"], "2026-01-01")
        self.assertEqual(seen[0]["meta"]["next_review"], "2026-02-01")
        self.assertEqual(seen[0]["meta"]["status"], "learned")

    def test_on_delivered_failure_is_receipt_not_exception(self):
        calls = []

        def boom(ev):
            raise RuntimeError("mddb down")

        sink = pub.WikiLessonSink(
            "https://wiki.example/api.php", "ada", "secret",
            api=_mw_api(calls, {}, pageid=9, revid=10),
            on_delivered=boom)
        r = sink.publish(self._ev())
        self.assertEqual(r["pageid"], 9)          # wiki write unaffected
        self.assertEqual(r["mddb"]["status"], "failed")
        self.assertIn("mddb down", r["mddb"]["reason"])

    def test_missing_page_no_merge(self):
        calls = []
        e = self._ev()
        for k in ("learned_at", "next_review", "status"):
            e["meta"].pop(k, None)
        self._sink_with_page(calls, None).publish(e)
        text = _edit_call(calls)[0]["text"]
        self.assertIn("|next_review=\n", text)
        self.assertNotIn("2026-02-01", text)

    def test_gates(self):
        sink = self._sink([])
        # wrong kind
        news = pub.validate_event(ev(
            kind="news", title="n", body="b",
            evidence=["https://x"], visibility="private",
            meta={"wiki_title": "Education:X"}))
        self.assertIn("unsupported", sink.check(news))
        # members/public can't reach a private namespace
        mem = self._ev()
        mem["visibility"] = "members"
        self.assertIn("private events only", sink.check(mem))
        # title outside the namespace
        bad = self._ev(wiki_title="News/Cloud")
        try:
            sink._title(bad)
        except pub.Skip as e:
            self.assertIn("Education:", str(e))
        else:
            raise AssertionError("expected Skip")


class ReportWikiTitleTest(unittest.TestCase):
    def test_living_page_title(self):
        self.assertEqual(
            pub.report_wiki_title("usage-ledger", "rolling-14d"),
            "Reports:Usage-Ledger/rolling-14d")
        self.assertEqual(pub.report_wiki_title("usage-ledger"),
                         "Reports:Usage-Ledger")

    def test_forbidden_chars_fold(self):
        t = pub.report_wiki_title("a<b>", "p|x_y")
        self.assertNotRegex(t, r"[#<>\[\]|{}_]")


class WikiReportSinkTest(PubTestBase):
    """WikiReportSink — protected Reports: namespace adapter
    (card wiki-member-knowledge-surface-migrate-wp-3a1cf2)."""

    def _sink(self, calls, state=None):
        return pub.WikiReportSink(
            "https://wiki.example/api.php", "ada", "secret",
            api=_mw_api(calls, state if state is not None else {},
                        pageid=11, revid=12))

    def _ev(self, body="<p>Rolling usage <strong>ledger</strong>.</p>",
            **meta):
        m = {"report_type": "usage-ledger", "period": "rolling-14d",
             "source_key": "idc03-usage-feed",
             "wiki_title": "Reports:Usage-Ledger/rolling-14d"}
        m.update(meta)
        return pub.validate_event(ev(
            kind="report", title="usage-ledger", body=body,
            visibility="private", meta=m))

    def test_publish_edit_and_metadata(self):
        calls = []
        r = self._sink(calls).publish(self._ev())
        self.assertEqual(r["pageid"], 11)
        edit = _edit_call(calls)[0]
        self.assertEqual(edit["title"],
                         "Reports:Usage-Ledger/rolling-14d")
        self.assertIn("{{แม่แบบ:Report", edit["text"])
        self.assertIn("|report_type=usage-ledger", edit["text"])
        self.assertIn("|period=rolling-14d", edit["text"])
        self.assertIn("|source_key=idc03-usage-feed", edit["text"])
        self.assertIn("'''ledger'''", edit["text"])   # html converted
        self.assertIn("[[Category:Reports/Type/usage-ledger]]",
                      edit["text"])

    def test_wikitext_format_passthrough(self):
        calls = []
        self._sink(calls).publish(
            self._ev(format="wikitext",
                     body="already '''wiki''' text"))
        self.assertIn("already '''wiki''' text", _edit_call(calls)[0]["text"])

    def test_title_derives_from_report_meta(self):
        calls = []
        e = self._ev()
        del e["meta"]["wiki_title"]
        self._sink(calls).publish(e)
        self.assertEqual(_edit_call(calls)[0]["title"],
                         "Reports:Usage-Ledger/rolling-14d")

    def test_gates(self):
        sink = self._sink([])
        lesson = pub.validate_event(ev(
            kind="lesson", title="l", body="b", visibility="private",
            meta={"wiki_title": "Reports:X"}))
        self.assertIn("unsupported", sink.check(lesson))
        mem = self._ev()
        mem["visibility"] = "members"
        self.assertIn("private events only", sink.check(mem))
        bad = self._ev(wiki_title="Education:X")
        try:
            sink._title(bad)
        except pub.Skip as e:
            self.assertIn("Reports:", str(e))
        else:
            raise AssertionError("expected Skip")


class BoardApiWiringTest(PubTestBase):
    """do_publish in board-api: WP adapter + JsonSink receive the same
    canonical event — WP is only one adapter."""

    @classmethod
    def setUpClass(cls):
        cls.ba = _load("board-api.py")

    def setUp(self):
        super().setUp()
        m = self.ba
        self._saved = {k: getattr(m, k) for k in
                       ("wp_api", "PUB_STATE_DIR", "PUB_TG_URL",
                        "WIKI_ENV_FILE", "WIKI_API_CALL",
                        "WIKI_UPLOAD_CALL",
                        "_wiki_login", "_wiki_api_call")}
        m.PUB_STATE_DIR = self.tmp / "pub-state"
        m.PUB_TG_URL = "http://127.0.0.1:1/send"   # closed port
        m.WIKI_ENV_FILE = self.tmp / "no-wiki.env"  # absent by default
        m.WIKI_API_CALL = None
        m.WIKI_UPLOAD_CALL = None

    def tearDown(self):
        for k, v in self._saved.items():
            setattr(self.ba, k, v)

    def _fake_wp(self):
        posts = []

        def fake(route, data=None, method=None):
            if data is None:
                return []
            posts.append((route, data))
            return {"id": 42}
        self.ba.wp_api = fake
        return posts

    def test_progress_to_job_and_json(self):
        posts = self._fake_wp()
        res = self.ba.do_publish(
            {"kind": "progress", "title": "bench 50%",
             "job": "thonburian-bench", "source": "queue-mgr",
             "visibility": "members", "confidence": "measured",
             "sinks": ["job", "json"]}, "queue-mgr")
        self.assertEqual(res["receipts"]["job"]["status"], "delivered")
        self.assertEqual(res["receipts"]["json"]["status"], "delivered")
        route, payload = posts[-1]
        self.assertEqual(route, "/wp/v2/nest_job")
        self.assertEqual(payload["slug"], "thonburian-bench")
        self.assertEqual(payload["meta"]["status"], "running")
        self.assertEqual(payload["meta"]["event_id"], res["event_id"])
        line = json.loads(
            (self.tmp / "pub-state" / "published.jsonl")
            .read_text().splitlines()[-1])
        self.assertEqual(line["event"]["event_id"], res["event_id"])

    def test_milestone_to_job_board_tg(self):
        posts = self._fake_wp()
        res = self.ba.do_publish(
            {"kind": "milestone", "title": "bench done", "job": "j1",
             "source": "queue-mgr", "visibility": "members"},
            "queue-mgr")
        # default route: job + board + telegram; board skips (no card),
        # telegram queues (relay down) — honest partial delivery
        self.assertEqual(res["receipts"]["job"]["status"], "delivered")
        self.assertEqual(res["receipts"]["board"]["status"], "skipped")
        self.assertEqual(res["receipts"]["telegram"]["status"], "queued")

    def test_news_maps_to_wp_news(self):
        posts = self._fake_wp()
        res = self.ba.do_publish(
            {"kind": "news", "title": "Pilot A passed",
             "body": "Free lane merged with zero tokens.",
             "evidence": ["docs/reports/devnest-free-lane-pilot-a.md"],
             "source": "devin", "visibility": "members"},
            "devin")
        self.assertEqual(res["receipts"]["news"]["status"], "delivered")
        route, payload = posts[-1]
        self.assertEqual(route, "/wp/v2/news")
        self.assertEqual(payload["status"], "private")  # members surface
        self.assertIn("Evidence", payload["content"])
        self.assertIn("devnest-free-lane-pilot-a.md", payload["content"])

    def test_report_to_dossier(self):
        noted = []

        class FakeCRN:
            @staticmethod
            def note(slug, text, lang):
                noted.append((slug, text))
                return {"slug": slug, "line": text, "updated": "u"}
        real_crn = self.ba._crn
        self.ba._crn = lambda: FakeCRN
        try:
            res = self.ba.do_publish(
                {"kind": "report", "title": "session log",
                 "body": "did the thing", "project": "dev-kanban",
                 "source": "devin", "visibility": "members",
                 "sinks": ["report"]}, "devin")
        finally:
            self.ba._crn = real_crn
        self.assertEqual(res["receipts"]["report"]["status"], "delivered")
        self.assertEqual(noted[0][0], "dev-kanban")
        self.assertIn(res["event_id"], noted[0][1])

    def test_sinks_op_lists_capabilities(self):
        res = self.ba.do_publish({"op": "sinks"}, "devin")
        self.assertIn("telegram", res["sinks"])
        self.assertEqual(res["sinks"]["job"]["surface"], "members")
        self.assertTrue(res["sinks"]["news"]["evidence_required"])

    def _wiki_env(self, extra=""):
        env = self.tmp / "wiki.env"
        env.write_text(
            "WIKI_HOST=https://wiki.example\nWIKI_USER=ada\n"
            f"WIKI_PASSWORD=secret\n{extra}")
        self.ba.WIKI_ENV_FILE = env

    def test_wiki_education_sink_registers(self):
        self._wiki_env()
        res = self.ba.do_publish({"op": "sinks"}, "devin")
        s = res["sinks"]["wiki-education"]
        self.assertEqual(s["kinds"], ["lesson"])
        self.assertEqual(s["surface"], "private")

    def test_do_lesson_dual_write_behind_flag(self):
        self._wiki_env("WIKI_EDUCATION_WRITE=dual\n")
        posts = []
        self.ba.wp_api = lambda route, data=None, method=None: (
            posts.append((route, data)) or {"id": 42} if data else [])
        self.ba._gemini_thai = lambda c: None
        sent = []

        class FakeSink:
            def __init__(self, api, u, p, **kw):
                sent.append(api)

            def publish(self, ev):
                sent.append(ev)
                return {"ref": "wiki:x"}

        real = self.ba.pub.WikiLessonSink
        self.ba.pub.WikiLessonSink = FakeSink
        try:
            r = self.ba.do_lesson(
                {"topic": "wiki dual write", "content": "<p>c</p>",
                 "no_th": True}, "devin")
        finally:
            self.ba.pub.WikiLessonSink = real
        self.assertEqual(r["wiki"]["status"], "delivered")
        self.assertEqual(sent[0], "https://wiki.example/api.php")
        self.assertEqual(sent[1]["meta"]["wiki_title"],
                         "Education:Wiki Dual Write")
        # flag off -> no wiki key at all
        self._wiki_env("WIKI_EDUCATION_WRITE=off\n")
        r = self.ba.do_lesson(
            {"topic": "wiki dual write", "content": "<p>c</p>",
             "no_th": True}, "devin")
        self.assertNotIn("wiki", r)

    # --- WIKI_EDUCATION_WRITE=wiki — wiki-primary write (card
    #     wiki-education-write-cutover-make-wiki-t-7f2e7d) -------------

    def _wiki_primary_rig(self, sent, page_wikitext=None):
        """Fake sink + login + single-page fetch for the wiki-primary
        path. sent collects (api, published events)."""
        class FakeSink:
            def __init__(self, api, u, p, **kw):
                sent.append(("sink-api", api))

            def publish(self, ev):
                sent.append(ev)
                return {"ref": f"wiki:{ev['meta']['wiki_title']}",
                        "pageid": 9}
        self.ba.pub.WikiLessonSink = FakeSink
        self.ba._wiki_login = lambda api, env: (object(), "ct")

        def fake_api(api_url, opener, params, post=False):
            if params.get("prop") == "revisions":
                if page_wikitext is None:
                    return {"query": {"pages": {"-1": {"missing": ""}}}}
                return {"query": {"pages": {"1": {
                    "title": params["titles"],
                    "revisions": [{
                        "timestamp": "2026-01-02T00:00:00Z",
                        "slots": {"main": {"*": page_wikitext}}}]}}}}
            return {}
        self.ba._wiki_api_call = fake_api

    def test_do_lesson_wiki_primary_create(self):
        self._wiki_env("WIKI_EDUCATION_WRITE=wiki\n")
        wp_calls = []
        self.ba.wp_api = lambda route, data=None, method=None: \
            wp_calls.append(route) or []
        self.ba._gemini_thai = lambda c: None
        sent = []
        real = self.ba.pub.WikiLessonSink
        self._wiki_primary_rig(sent)
        try:
            r = self.ba.do_lesson(
                {"topic": "wiki primary write", "content": "<p>c</p>",
                 "no_th": True}, "devin")
        finally:
            self.ba.pub.WikiLessonSink = real
        self.assertFalse(wp_calls)              # WP never touched
        self.assertEqual(r["action"], "created")
        self.assertEqual(r["store"], "wiki")
        self.assertEqual(r["wiki_title"], "Education:Wiki Primary Write")
        self.assertNotIn("post_id", r)
        self.assertIn("index.php?title=", r["url"])
        self.assertEqual(sent[0], ("sink-api",
                                   "https://wiki.example/api.php"))
        self.assertEqual(sent[1]["meta"]["learned_at"],
                         str(__import__("datetime").date.today()))

    _WIKI_PRIMARY_OLD = (
        "{{แม่แบบ:Education\n"
        "|topic=wiki primary write\n|level=working\n|source=voice\n"
        "|learned_at=2026-01-01\n|next_review=2026-02-01\n"
        "|status=learned\n|updated=2026-01-01\n|no_th=1\n"
        "|event_id=ev-old\n}}\n\nold body\n[[Category:Education]]\n")

    def test_do_lesson_wiki_primary_refile_preserves_state(self):
        self._wiki_env("WIKI_EDUCATION_WRITE=wiki\n")
        self.ba.wp_api = lambda *a, **kw: []
        self.ba._gemini_thai = lambda c: None
        sent = []
        real = self.ba.pub.WikiLessonSink
        self._wiki_primary_rig(sent, self._WIKI_PRIMARY_OLD)
        try:
            r = self.ba.do_lesson(
                {"topic": "wiki primary write", "content": "<p>v2</p>"},
                "devin")
        finally:
            self.ba.pub.WikiLessonSink = real
        self.assertEqual(r["action"], "updated")
        meta = sent[-1]["meta"]
        # first-learn provenance + review state carried from the page
        self.assertEqual(meta["learned_at"], "2026-01-01")
        self.assertEqual(meta["next_review"], "2026-02-01")
        self.assertEqual(meta["status"], "learned")
        # Thai-free re-file keeps the prior exemption
        self.assertTrue(meta["no_th"])

    def test_do_lesson_wiki_primary_next_review_override(self):
        self._wiki_env("WIKI_EDUCATION_WRITE=wiki\n")
        self.ba.wp_api = lambda *a, **kw: []
        self.ba._gemini_thai = lambda c: None
        sent = []
        real = self.ba.pub.WikiLessonSink
        self._wiki_primary_rig(sent, self._WIKI_PRIMARY_OLD)
        try:
            self.ba.do_lesson(
                {"topic": "wiki primary write", "content": "<p>v2</p>",
                 "next_review": "2026-12-31"}, "devin")
        finally:
            self.ba.pub.WikiLessonSink = real
        self.assertEqual(sent[-1]["meta"]["next_review"], "2026-12-31")
        self.assertEqual(sent[-1]["meta"]["learned_at"], "2026-01-01")

    def test_do_lesson_wiki_primary_creds_missing_fails(self):
        self._wiki_env("WIKI_EDUCATION_WRITE=wiki\nWIKI_USER=\n"
                       "WIKI_PASSWORD=\n")
        self.ba.wp_api = lambda *a, **kw: []
        self.ba._gemini_thai = lambda c: None
        try:
            self.ba.do_lesson(
                {"topic": "t", "content": "<p>x</p>"}, "devin")
        except Exception as e:
            self.assertIn("no fallback store", str(e))
        else:
            raise AssertionError("expected UpstreamError")

    def _wiki_primary_capture(self, sent, page_wikitext=None):
        """wiki-primary rig + mddb capture. Returns (restore, mddb_docs)."""
        real = self.ba.pub.WikiLessonSink
        self._wiki_primary_rig(sent, page_wikitext)
        mddb_docs = []
        real_mddb = self.ba._mddb_post
        self.ba._mddb_post = lambda p, payload, timeout=30: \
            mddb_docs.append(payload) or {}

        def restore():
            self.ba.pub.WikiLessonSink = real
            self.ba._mddb_post = real_mddb
        return restore, mddb_docs

    def test_do_lesson_wiki_primary_large_body_not_truncated(self):
        # regression for lesson-body-max-20000-silent-truncation-190549:
        # lesson bodies over publication.BODY_MAX were silently cut by
        # validate_event before the wiki write — permanent tail loss.
        self._wiki_env("WIKI_EDUCATION_WRITE=wiki\n")
        self.ba.wp_api = lambda *a, **kw: []
        self.ba._gemini_thai = lambda c: None
        sent = []
        restore, mddb_docs = self._wiki_primary_capture(sent)
        try:
            big = "<p>" + ("lesson body " * 4000) + "tail-marker</p>"
            self.ba.do_lesson(
                {"topic": "big lesson body", "content": big,
                 "no_th": True}, "devin")
        finally:
            restore()
        self.assertGreater(len(big), pub.BODY_MAX)
        ev = sent[-1]
        self.assertEqual(ev["body"], big.strip())
        self.assertTrue(ev["body"].endswith("tail-marker</p>"))
        # the MDDB mirror leg got the full body too (it always did —
        # it reads `content`, not the validated event)
        self.assertGreater(len(mddb_docs[-1]["contentMd"]),
                           pub.BODY_MAX)

    def test_do_lesson_wiki_primary_wikitext_format(self):
        # format=wikitext: op:get source=wiki output re-files verbatim —
        # no html round-trip, Thai section lands as wiki markup.
        self._wiki_env("WIKI_EDUCATION_WRITE=wiki\n")
        self.ba.wp_api = lambda *a, **kw: []
        self.ba._gemini_thai = lambda c: "<p>แปล</p>"
        sent = []
        restore, mddb_docs = self._wiki_primary_capture(sent)
        wt = "== Heading ==\n\nSome [[link]] and ''italic'' text.\n"
        try:
            self.ba.do_lesson(
                {"topic": "wt lesson", "content": wt,
                 "format": "wikitext"}, "devin")
        finally:
            restore()
        ev = sent[-1]
        self.assertEqual(ev["meta"]["format"], "wikitext")
        self.assertTrue(ev["body"].startswith("== Heading =="))
        self.assertIn("=== ไทย ===", ev["body"])
        self.assertNotIn("<h3>", ev["body"])
        # mirror stores wikitext verbatim — no html_to_wikitext pass
        cmd = mddb_docs[-1]["contentMd"]
        self.assertIn("== Heading ==", cmd)
        self.assertIn("แปล", cmd)
        self.assertNotIn("<p>แปล</p>", cmd)

    def test_do_lesson_wikitext_thai_free_keeps_body(self):
        # Thai-free wikitext re-file with no_th: body stays byte-exact
        self._wiki_env("WIKI_EDUCATION_WRITE=wiki\n")
        self.ba.wp_api = lambda *a, **kw: []
        self.ba._gemini_thai = lambda c: "<p>SHOULD-NOT-RUN</p>"
        sent = []
        restore, _docs = self._wiki_primary_capture(sent)
        wt = "first\n\n\nsecond  \nthird\n"
        try:
            self.ba.do_lesson(
                {"topic": "wt exact", "content": wt,
                 "format": "wikitext", "no_th": True}, "devin")
        finally:
            restore()
        self.assertEqual(sent[-1]["body"], wt.strip())

    def test_do_lesson_bad_format_rejected(self):
        # format validates before the Thai leg — no upstream calls
        try:
            self.ba.do_lesson(
                {"topic": "t", "content": "<p>x</p>",
                 "format": "markdown"}, "devin")
        except ValueError as e:
            self.assertIn("format", str(e))
        else:
            raise AssertionError("expected format ValueError")

    def test_lesson_read_default_follows_write_mode(self):
        # flag=wiki -> bare op=list reads Education:, not the WP archive
        self._wiki_env("WIKI_EDUCATION_WRITE=wiki\n")
        calls = []
        self._fake_wiki_lesson_api(calls, {
            "Education:Ada-Nest-Map": self._LESSON_WT_A})
        r = self.ba.do_lesson({"op": "list"}, "devin")
        self.assertEqual(r["source"], "wiki")
        self.assertEqual(r["count"], 1)
        # op=topics follows too
        t = self.ba.do_lesson_topics({}, "devin")
        self.assertEqual(t["source"], "wiki")
        self.assertEqual(t["topics"][0]["topic"], "ada-nest-map")
        # explicit source=wp still reads the archive
        posts = []
        self.ba.wp_api = lambda route, data=None, method=None: (
            posts.append(route) or [] if data is None else [])
        r = self.ba.do_lesson({"op": "list", "source": "wp"}, "devin")
        self.assertEqual(r["source"], "wp")
        self.assertTrue(posts)

    def test_lesson_delete_wiki_mode_targets_wiki_page(self):
        # wiki mode: op=delete removes the Education: page (live store),
        # never the WP archive post
        self._wiki_env("WIKI_EDUCATION_WRITE=wiki\n")
        calls = []
        self._fake_wiki_lesson_api(calls, {
            "Education:Ada-Nest-Map": self._LESSON_WT_A})
        posts = []
        self.ba.wp_api = lambda route, data=None, method=None: \
            posts.append(route)
        r = self.ba.do_lesson(
            {"op": "delete", "topic": "ada-nest-map"}, "devin")
        self.assertEqual(r["store"], "wiki")
        self.assertEqual(r["wiki_title"], "Education:Ada-Nest-Map")
        deletes = [c[0] for c in calls
                   if c[0].get("action") == "delete"]
        self.assertEqual(deletes[0]["title"], "Education:Ada-Nest-Map")
        self.assertFalse(posts)

    def test_wiki_reports_sink_registers(self):
        self._wiki_env()
        res = self.ba.do_publish({"op": "sinks"}, "devin")
        s = res["sinks"]["wiki-reports"]
        self.assertEqual(s["kinds"], ["report"])
        self.assertEqual(s["surface"], "private")

    def _fake_wiki_api(self, calls, namespaces=(), state=None):
        if state is None:
            state = {}

        def fake(params, post=False):
            calls.append((dict(params), post))
            if params.get("siprop") == "namespaces":
                return {"query": {"namespaces": {
                    str(i): {"id": i, "*": n, "canonical": n}
                    for i, n in enumerate(namespaces)}}}
            if params.get("type") == "login":
                return {"query": {"tokens": {"logintoken": "lt"}}}
            if params.get("action") == "login":
                return {"login": {"result": "Success"}}
            if params.get("meta") == "tokens":
                return {"query": {"tokens": {"csrftoken": "ct"}}}
            if params.get("action") == "edit":
                state["text"] = params.get("text", "")
                return {"edit": {"result": "Success", "pageid": 20,
                                 "newrevid": 21}}
            if params.get("prop") == "revisions" and \
                    "size" in str(params.get("rvprop") or ""):
                # OPS-2450 post-write readback — serves the last edit
                # (state['readback'] simulates a blank/corrupt store)
                text = state.get("readback", state.get("text", ""))
                return {"query": {"pages": {"20": {
                    "pageid": 20, "title": "Page",
                    "revisions": [{"revid": 21,
                                   "size": len(text.encode("utf-8")),
                                   "slots": {"main": {"*": text}}}]}}}}
            return {}
        self.ba.WIKI_API_CALL = fake

    def test_wiki_page_template_write(self):
        self._wiki_env()
        calls = []
        self._fake_wiki_api(calls)
        r = self.ba.do_wiki_page(
            {"title": "แม่แบบ:Education", "wikitext": "{| x |}"},
            "devin")
        self.assertEqual(r["action"], "success")
        edit = _edit_call(calls)[0]
        self.assertEqual(edit["title"], "แม่แบบ:Education")
        # template writes never consult the namespace table
        self.assertFalse(any(c[0].get("siprop") == "namespaces"
                             for c in calls))

    def test_wiki_page_rejects_unlisted_title(self):
        self._wiki_env()
        calls = []
        self._fake_wiki_api(calls)
        for bad in ("News/x", "PrivateNews:x", "Main Page",
                    "Template:NewsReport"):
            try:
                self.ba.do_wiki_page(
                    {"title": bad, "wikitext": "x"}, "devin")
            except ValueError as e:
                self.assertIn("not allowed", str(e))
            else:
                raise AssertionError(f"{bad} should be refused")
        self.assertFalse(calls)     # nothing reached the wiki

    def test_wiki_page_ns_gate_before_localsettings(self):
        self._wiki_env()
        calls = []
        # Education not yet registered -> refuse, don't litter main ns
        self._fake_wiki_api(calls, namespaces=["Template"])
        try:
            self.ba.do_wiki_page(
                {"title": "Education:Index", "wikitext": "x"}, "devin")
        except ValueError as e:
            self.assertIn("not registered", str(e))
        else:
            raise AssertionError("expected namespace gate")
        # registered -> write goes through
        calls.clear()
        self._fake_wiki_api(calls, namespaces=["Template", "Education"])
        r = self.ba.do_wiki_page(
            {"title": "Education:Index", "wikitext": "x"}, "devin")
        self.assertEqual(r["wiki_title"], "Education:Index")

    def test_wiki_page_infrastructure_ns(self):
        # card wiki-page-door-infrastructure-namespace: Infrastructure:
        # (ns 3000, Lockdown-protected) joins the write allowlist —
        # host pages like Infrastructure:Hosts/tony-dell/Backup-and-Recovery
        # go through the same siteinfo gate as Education:/Reports:.
        self._wiki_env()
        calls = []
        self._fake_wiki_api(calls, namespaces=[
            "Template", "Infrastructure"])
        r = self.ba.do_wiki_page(
            {"title": "Infrastructure:Hosts/tony-dell/Backup-and-Recovery",
             "wikitext": "= DR plan ="}, "devin")
        self.assertEqual(
            r["wiki_title"],
            "Infrastructure:Hosts/tony-dell/Backup-and-Recovery")
        # unregistered Infrastructure -> refuse, don't litter main ns
        calls.clear()
        self._fake_wiki_api(calls, namespaces=["Template"])
        try:
            self.ba.do_wiki_page(
                {"title": "Infrastructure:Hosts/x", "wikitext": "x"},
                "devin")
        except ValueError as e:
            self.assertIn("not registered", str(e))
        else:
            raise AssertionError("expected namespace gate")

    def test_wiki_page_edit_uses_login_session(self):
        # Regression (live 502, 2026-11-06): the edit must ride the
        # opener _wiki_login returns — it holds the session cookies.
        # Sending it on the pre-login anon opener makes MediaWiki reject
        # the logged-in csrf token (badtoken -> empty edit result).
        self._wiki_env()
        sentinel = object()
        calls = []
        self.ba._wiki_login = lambda api, env: (sentinel, "ct")

        state = {}

        def fake_api(api_url, opener, params, post=False):
            calls.append((opener, dict(params), post))
            if params.get("action") == "edit":
                state["text"] = params.get("text", "")
                return {"edit": {"result": "Success", "pageid": 1}}
            if params.get("prop") == "revisions" and \
                    "size" in str(params.get("rvprop") or ""):
                text = state.get("text", "")
                return {"query": {"pages": {"1": {
                    "pageid": 1, "title": "แม่แบบ:Education",
                    "revisions": [{"revid": 1,
                                   "size": len(text.encode("utf-8")),
                                   "slots": {"main": {"*": text}}}]}}}}
            return {}
        self.ba._wiki_api_call = fake_api
        r = self.ba.do_wiki_page(
            {"title": "แม่แบบ:Education", "wikitext": "x"}, "devin")
        self.assertEqual(r["action"], "success")
        edits = [c for c in calls if c[1].get("action") == "edit"]
        self.assertTrue(edits)
        self.assertIs(edits[0][0], sentinel)

    def test_wiki_page_blank_readback_fails(self):
        # OPS-2450 regression: edit Success + empty stored revision
        # must surface as an upstream failure, not 'success' — the
        # master trading-eval page was blanked three times this way.
        self._wiki_env()
        calls = []
        state = {"readback": ""}
        self._fake_wiki_api(calls, state=state)
        try:
            self.ba.do_wiki_page(
                {"title": "แม่แบบ:Education", "wikitext": "{| x |}"},
                "devin")
        except self.ba.UpstreamError as e:
            self.assertIn("readback", str(e).lower())
        else:
            raise AssertionError("expected UpstreamError")

    def test_wiki_page_markers_verified(self):
        self._wiki_env()
        calls = []
        state = {}
        self._fake_wiki_api(calls, state=state)
        r = self.ba.do_wiki_page(
            {"title": "แม่แบบ:Education", "wikitext": "{| x |}",
             "markers": ["{|"]}, "devin")
        self.assertEqual(r["action"], "success")
        self.assertEqual(r["readback"]["revid"], 21)
        # stored content diverges -> marker + text checks fail loudly
        state["readback"] = "totally different content"
        try:
            self.ba.do_wiki_page(
                {"title": "แม่แบบ:Education", "wikitext": "{| x |}",
                 "markers": ["{|"]}, "devin")
        except self.ba.UpstreamError as e:
            self.assertIn("marker", str(e))
        else:
            raise AssertionError("expected UpstreamError")
        # markers must be a list of short strings
        try:
            self.ba.do_wiki_page(
                {"title": "แม่แบบ:Education", "wikitext": "x",
                 "markers": "notalist"}, "devin")
        except ValueError as e:
            self.assertIn("markers", str(e))
        else:
            raise AssertionError("expected markers ValueError")

    def test_wiki_page_panel_templates_allowed(self):
        # card wiki-rich-docs-standard-charts-media: the Panel UI
        # templates from wiki-panel-ui-standard.md §3 are writable via
        # the door — pinned names, not a generic Template: backdoor.
        self._wiki_env()
        calls = []
        self._fake_wiki_api(calls)
        for t in ("Template:Panel", "Template:PanelChart",
                  "แม่แบบ:Panel"):
            r = self.ba.do_wiki_page(
                {"title": t, "wikitext": "<div>{{{body|}}}</div>"},
                "devin")
            self.assertEqual(r["action"], "success")
        # an unlisted Template: name is still refused
        try:
            self.ba.do_wiki_page(
                {"title": "Template:Vandal", "wikitext": "x"}, "devin")
        except ValueError as e:
            self.assertIn("not allowed", str(e))
        else:
            raise AssertionError("expected template refusal")

    def _fake_wiki_upload_api(self, calls, state=None):
        """_wiki_api_call fake covering login + the imageinfo readback
        do_wiki_upload runs after action=upload."""
        if state is None:
            state = {}

        def fake(params, post=False):
            calls.append((dict(params), post))
            if params.get("type") == "login":
                return {"query": {"tokens": {"logintoken": "lt"}}}
            if params.get("action") == "login":
                return {"login": {"result": "Success"}}
            if params.get("meta") == "tokens":
                return {"query": {"tokens": {"csrftoken": "ct"}}}
            if params.get("prop") == "imageinfo":
                size = state.get("size", 0)
                return {"query": {"pages": {"50": {
                    "pageid": 50, "title": "File:X.svg",
                    "imageinfo": [{"size": size,
                                   "mime": "image/svg+xml",
                                   "url": "https://wiki.example/x.svg"}]}}}}
            return {}
        self.ba.WIKI_API_CALL = fake

    def test_wiki_upload_success(self):
        self._wiki_env()
        calls = []
        svg = b'<svg xmlns="http://www.w3.org/2000/svg"></svg>'
        state = {"size": len(svg)}
        self._fake_wiki_upload_api(calls, state=state)
        ups = []
        self.ba.WIKI_UPLOAD_CALL = lambda params, fn, data: (
            ups.append((params, fn, data))
            or {"upload": {"result": "Success"}})
        r = self.ba.do_wiki_upload(
            {"filename": "Chart-Test.svg", "text": svg.decode(),
             "description": "test chart"}, "devin")
        self.assertEqual(r["file_title"], "File:Chart-Test.svg")
        self.assertEqual(r["size"], len(svg))
        params, fn, data = ups[0]
        self.assertEqual(params["action"], "upload")
        self.assertEqual(params["filename"], "Chart-Test.svg")
        self.assertEqual(params["token"], "ct")
        self.assertEqual(data, svg)
        # File: prefix in the request is normalized, not doubled
        calls.clear()
        ups.clear()
        state["size"] = len(svg)
        r = self.ba.do_wiki_upload(
            {"title": "File:Chart-Test2.svg", "content_b64":
             __import__("base64").b64encode(svg).decode()}, "devin")
        self.assertEqual(r["file_title"], "File:Chart-Test2.svg")
        # byte-identical re-upload -> result Warning + warnings dict
        # carrying nochange (real MediaWiki shape, verified live
        # 2026-12-19) — still verified by the imageinfo readback
        calls.clear()
        ups.clear()
        self.ba.WIKI_UPLOAD_CALL = lambda params, fn, data: {
            "upload": {"result": "Warning",
                       "warnings": {"exists": "Chart-Test3.svg",
                                    "nochange": {"timestamp": "t"}}}}
        state["size"] = len(svg)
        r = self.ba.do_wiki_upload(
            {"filename": "Chart-Test3.svg", "text": svg.decode()},
            "devin")
        self.assertEqual(r["file_title"], "File:Chart-Test3.svg")

    def test_wiki_upload_rejects_bad_input(self):
        self._wiki_env()
        calls = []
        self._fake_wiki_upload_api(calls)
        self.ba.WIKI_UPLOAD_CALL = lambda *a: {"upload": {"result": "Success"}}
        for body in (
                {"filename": "Reports:x.png", "text": "x"},
                {"filename": "evil.php", "text": "x"},
                {"filename": "noext", "text": "x"},
                {"filename": "x.svg"},                      # no content
                {"filename": "x.svg", "content_b64": "!!!"},
                {"filename": "a\nb.svg", "text": "x"}):
            try:
                self.ba.do_wiki_upload(body, "devin")
            except ValueError:
                pass
            else:
                raise AssertionError(f"{body} should be refused")
        self.assertFalse(calls)   # nothing reached the wiki

    def test_wiki_upload_readback_mismatch_fails(self):
        # OPS-2450 analog: upload Success but stored size differs ->
        # loud upstream failure, not 'success'.
        self._wiki_env()
        calls = []
        state = {"size": 999}
        self._fake_wiki_upload_api(calls, state=state)
        self.ba.WIKI_UPLOAD_CALL = lambda *a: {
            "upload": {"result": "Success"}}
        try:
            self.ba.do_wiki_upload(
                {"filename": "Chart-Bad.svg",
                 "text": "<svg></svg>"}, "devin")
        except self.ba.UpstreamError as e:
            self.assertIn("size mismatch", str(e))
        else:
            raise AssertionError("expected UpstreamError")

    def test_report_wp_read_modes(self):
        posts = []

        def fake(route, data=None, method=None):
            posts.append(route)
            if "slug=" in route:
                return [{"slug": "usage-ledger",
                         "title": {"rendered": "Usage"},
                         "content": {"rendered": "<p>c</p>"},
                         "meta": {"report_type": "usage-ledger"},
                         "modified": "2026-11-06", "status": "private"}]
            return [{"slug": "usage-ledger",
                     "title": {"rendered": "Usage"},
                     "meta": {"report_type": "usage-ledger",
                              "period": "rolling-14d",
                              "source_key": "idc03-usage-feed"},
                     "modified": "2026-11-06", "status": "private"}]
        self.ba.wp_api = fake
        r = self.ba.do_report({"mode": "wp-list"}, "devin")
        self.assertEqual(r["count"], 1)
        self.assertEqual(r["reports"][0]["report_type"], "usage-ledger")
        self.assertIn("/wp/v2/report", posts[0])
        g = self.ba.do_report({"mode": "wp-get", "slug": "usage-ledger"},
                              "devin")
        self.assertEqual(g["content"], "<p>c</p>")
        try:
            self.ba.do_report({"mode": "wp-get"}, "devin")
        except ValueError as e:
            self.assertIn("slug", str(e))
        else:
            raise AssertionError("expected slug required")

    def test_dedupe_across_adapters(self):
        posts = self._fake_wp()
        body = {"kind": "milestone", "title": "done", "job": "j1",
                "source": "q", "visibility": "members",
                "sinks": ["job", "json"]}
        r1 = self.ba.do_publish(dict(body), "q")
        r2 = self.ba.do_publish(dict(body), "q")
        self.assertTrue(r2["deduped"])
        wp_posts = [p for p in posts if p[0] == "/wp/v2/nest_job"]
        self.assertEqual(len(wp_posts), 1)

    # --- OPS-0923: milestones never silently complete a job ---

    def _fake_wp_existing(self, existing):
        posts = []

        def fake(route, data=None, method=None):
            if data is None:
                return existing
            posts.append((route, data))
            return {"id": 42}
        self.ba.wp_api = fake
        return posts

    def test_milestone_does_not_complete_job(self):
        """A generic milestone annotates the job — it must NOT write
        status=done (the pre-OPS-0923 implicit mapping)."""
        posts = self._fake_wp()
        res = self.ba.do_publish(
            {"kind": "milestone", "title": "bench checkpoint",
             "job": "j1", "source": "q", "visibility": "members",
             "sinks": ["job", "json"]}, "q")
        self.assertEqual(res["receipts"]["job"]["status"], "delivered")
        route, payload = posts[-1]
        self.assertEqual(route, "/wp/v2/nest_job")
        self.assertNotEqual(payload["meta"].get("status"), "done")
        self.assertNotIn("status", payload["meta"])

    def test_explicit_done_needs_evidence(self):
        posts = self._fake_wp()
        res = self.ba.do_publish(
            {"kind": "milestone", "title": "bench done", "job": "j1",
             "source": "q", "visibility": "members",
             "meta": {"job_status": "done"},
             "sinks": ["job", "json"]}, "q")
        # do_job rejects bare done -> the job sink Skips (never retried);
        # sibling sinks still deliver — honest partial receipt
        self.assertEqual(res["receipts"]["job"]["status"], "skipped")
        self.assertIn("result_ref", res["receipts"]["job"]["reason"])
        self.assertEqual(res["receipts"]["json"]["status"], "delivered")
        self.assertEqual(
            [p for p in posts if p[0] == "/wp/v2/nest_job"], [])

    def test_explicit_done_with_evidence_delivers(self):
        posts = self._fake_wp()
        res = self.ba.do_publish(
            {"kind": "milestone", "title": "bench done", "job": "j1",
             "source": "q", "visibility": "members",
             "confidence": "verified",
             "evidence": ["ada-nest/packs/j1/done"],
             "meta": {"job_status": "done"},
             "sinks": ["job"]}, "q")
        self.assertEqual(res["receipts"]["job"]["status"], "delivered")
        route, payload = posts[-1]
        meta = payload["meta"]
        self.assertEqual(meta["status"], "done")
        self.assertEqual(meta["result_ref"], "ada-nest/packs/j1/done")
        self.assertEqual(meta["artifact_verified"], "true")
        self.assertIn("ada-nest/packs/j1/done", meta["evidence"])

    def test_card_scoped_event_never_touches_nest_job(self):
        """runner-lifecycle events carry `card`, not `job` — they audit
        via board/telegram sinks and must not mint nest_job posts."""
        posts = self._fake_wp()
        res = self.ba.do_publish(
            {"kind": "milestone", "title": "card finish: c-1",
             "card": "c-1", "source": "runner-lifecycle",
             "visibility": "members"}, "runner-lifecycle")
        self.assertEqual(res["receipts"]["job"]["status"], "skipped")
        self.assertIn("job ref", res["receipts"]["job"]["reason"])
        self.assertEqual(
            [p for p in posts if p[0] == "/wp/v2/nest_job"], [])

    def test_progress_cannot_resurrect_done_job(self):
        """done is terminal — a late progress/alert write that would
        regress it is rejected by the transition guard -> Skip."""
        posts = self._fake_wp_existing(
            [{"id": 7, "meta": {"status": "done",
                               "result_ref": "packs/j1/done",
                               "artifact_verified": "true"}}])
        res = self.ba.do_publish(
            {"kind": "progress", "title": "late heartbeat", "job": "j1",
             "source": "q", "visibility": "members",
             "sinks": ["job"]}, "q")
        self.assertEqual(res["receipts"]["job"]["status"], "skipped")
        self.assertIn("invalid transition", res["receipts"]["job"]["reason"])
        self.assertEqual(
            [p for p in posts if "nest_job/7" in p[0]], [])

    # --- /lesson source=wiki read path (card
    #     wiki-member-knowledge-surface-migrate-wp-3a1cf2, step 4)

    _LESSON_WT_A = (
        "{{แม่แบบ:Education\n"
        "|topic=ada-nest-map\n|level=working\n|source=chat\n"
        "|learned_at=2026-10-20\n|next_review=2026-11-03\n"
        "|status=open\n|updated=2026-10-20\n|no_th=\n|event_id=ev1\n"
        "}}\n\nNest hub body text.\n"
        "[[Category:Education]]\n[[Category:Education/Level/working]]\n")
    _LESSON_WT_B = (
        "{{Template:Education\n"
        "|topic=object storage\n|level=intro\n|source=voice\n"
        "|learned_at=2026-11-01\n|next_review=2026-12-01\n"
        "|status=learned\n|updated=2026-11-01\n|no_th=1\n|event_id=ev2\n"
        "}}\n\nObject storage body.\n[[Category:Education]]\n")

    def _fake_wiki_lesson_api(self, calls, pages,
                              namespaces=("Education",)):
        """pages: {title: wikitext}. Serves the siteinfo/allpages/
        revisions calls the wiki lesson read makes."""
        def fake(params, post=False):
            calls.append((dict(params), post))
            if params.get("siprop") == "namespaces":
                return {"query": {"namespaces": {
                    str(3000 + i): {"id": 3000 + i, "*": n,
                                    "canonical": n}
                    for i, n in enumerate(namespaces)}}}
            if params.get("type") == "login":
                return {"query": {"tokens": {"logintoken": "lt"}}}
            if params.get("action") == "login":
                return {"login": {"result": "Success"}}
            if params.get("meta") == "tokens":
                return {"query": {"tokens": {"csrftoken": "ct"}}}
            if params.get("list") == "allpages":
                return {"query": {"allpages":
                                  [{"title": t} for t in sorted(pages)]}}
            if params.get("prop") == "revisions":
                return {"query": {"pages": {
                    t: {"title": t, "revisions": [{
                        "timestamp": "2026-11-01T00:00:00Z",
                        "slots": {"main": {"*": pages[t]}}}]}
                    for t in sorted(pages)}}}
            return {}
        self.ba.WIKI_API_CALL = fake

    def test_lesson_read_wiki_list(self):
        import hashlib
        self._wiki_env()
        calls = []
        self._fake_wiki_lesson_api(calls, {
            "Education:Ada-Nest-Map": self._LESSON_WT_A,
            "Education:Index": "generated index, no template",
            "Education:Object-Storage": self._LESSON_WT_B,
            # sink-written support page: carries the template but
            # status=index marks it generated, not a lesson
            "Education:Roller-Index": self._LESSON_WT_A.replace(
                "ada-nest-map", "roller index").replace(
                "status=open", "status=index")})
        r = self.ba.do_lesson(
            {"op": "list", "source": "wiki"}, "devin")
        self.assertEqual(r["source"], "wiki")
        self.assertEqual(r["count"], 2)
        self.assertEqual(r["skipped_non_lesson"], 2)
        by_topic = {l["topic"]: l for l in r["lessons"]}
        a = by_topic["ada-nest-map"]
        want_slug = "lesson-" + hashlib.md5(
            b"ada-nest-map").hexdigest()[:12]
        self.assertEqual(a["slug"], want_slug)   # WP-slug parity
        self.assertEqual(a["wiki_title"], "Education:Ada-Nest-Map")
        self.assertEqual(a["next_review"], "2026-11-03")
        self.assertEqual(a["level"], "working")
        self.assertFalse(a["no_th"])
        # canonical page URL — /wiki/<t> 404s on wiki.h3 (no
        # $wgArticlePath); the door emits the index.php?title= form
        self.assertIn("wiki.example/index.php?title=", a["url"])
        self.assertTrue(by_topic["object storage"]["no_th"])

    def test_lesson_read_wiki_get(self):
        import hashlib
        self._wiki_env()
        self._fake_wiki_lesson_api([], {
            "Education:Ada-Nest-Map": self._LESSON_WT_A,
            "Education:Object-Storage": self._LESSON_WT_B})
        # by wiki_title
        g = self.ba.do_lesson(
            {"op": "get", "source": "wiki",
             "wiki_title": "Education:Ada-Nest-Map"}, "devin")
        self.assertEqual(g["meta"]["topic"], "ada-nest-map")
        self.assertEqual(g["meta"]["learned_at"], "2026-10-20")
        self.assertEqual(g["content"], "Nest hub body text.")
        self.assertNotIn("Category:", g["content"])
        # by WP-style slug
        slug = "lesson-" + hashlib.md5(
            b"ada-nest-map").hexdigest()[:12]
        g2 = self.ba.do_lesson(
            {"op": "get", "source": "wiki", "slug": slug}, "devin")
        self.assertEqual(g2["wiki_title"], "Education:Ada-Nest-Map")
        # by topic -> lesson_wiki_title
        g3 = self.ba.do_lesson(
            {"op": "get", "source": "wiki",
             "topic": "object storage"}, "devin")
        self.assertEqual(g3["wiki_title"], "Education:Object-Storage")
        self.assertEqual(g3["meta"]["status"], "learned")
        # missing -> ValueError
        try:
            self.ba.do_lesson(
                {"op": "get", "source": "wiki",
                 "wiki_title": "Education:Nope"}, "devin")
        except ValueError as e:
            self.assertIn("not found", str(e))
        else:
            raise AssertionError("expected not-found ValueError")

    def test_lesson_read_source_validation(self):
        try:
            self.ba.do_lesson(
                {"op": "list", "source": "bogus"}, "devin")
        except ValueError as e:
            self.assertIn("source", str(e))
        else:
            raise AssertionError("expected source ValueError")

    def test_lesson_read_wiki_ns_missing(self):
        self._wiki_env()
        self._fake_wiki_lesson_api([], {}, namespaces=("Template",))
        try:
            self.ba.do_lesson(
                {"op": "list", "source": "wiki"}, "devin")
        except Exception as e:
            self.assertIn("not registered", str(e))
        else:
            raise AssertionError("expected namespace UpstreamError")


if __name__ == "__main__":
    unittest.main()

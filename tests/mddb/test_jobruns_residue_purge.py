#!/usr/bin/env python3
"""Offline unit tests for scripts/ops/mddb-jobruns-residue-purge.py.

Pure-logic coverage: ts parsing, contentMd envelope extraction, the
meta.ts keep-rule, and — the regression that broke attempt-1's resume —
classify() byte-stability: candidates.jsonl must be identical across
runs so apply_done_batches indices and the apply_candidates_sha guard
stay valid. No network.
"""

from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

OPS = Path(__file__).resolve().parents[2] / "scripts" / "ops"
spec = importlib.util.spec_from_file_location(
    "mddb_jobruns_residue_purge", OPS / "mddb-jobruns-residue-purge.py")
purge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(purge)

NOW = datetime(2026, 12, 23, 12, 0, tzinfo=timezone.utc)
OLD = "2026-12-09T10:00:00+00:00"      # ~14d before NOW -> candidate @10d
FRESH = "2026-12-20T10:00:00+00:00"    # ~3d before NOW -> keep @10d


def _doc(key, content_md, meta=None, lang="en"):
    return {"key": key, "lang": lang, "contentMd": content_md,
            "meta": meta or {}}


def _env_doc(key, ts_end, meta_ts=None):
    env = {"kind": "job-run", "job_id": "j", "ts_end": ts_end}
    meta = {"kind": ["job-run"]}
    if meta_ts:
        meta["ts"] = [meta_ts]
    return _doc(key, "```json\n" + json.dumps(env) + "\n```", meta)


class TestParseTs(unittest.TestCase):
    def test_iso_z_and_offset(self):
        a = purge.parse_ts("2026-12-09T22:56:26+07:00")
        b = purge.parse_ts("2026-12-09T15:56:26Z")
        self.assertEqual(a, b)

    def test_naive_gets_utc(self):
        self.assertEqual(purge.parse_ts("2026-12-09T10:00:00")
                         .tzinfo, timezone.utc)

    def test_garbage_none(self):
        for bad in ("", None, "not-a-date", "{}"):
            self.assertIsNone(purge.parse_ts(bad))


class TestEnvelopeTsEnd(unittest.TestCase):
    def test_fenced_json(self):
        raw, ok = purge.envelope_ts_end(_env_doc("k", OLD))
        self.assertTrue(ok)
        self.assertEqual(raw, OLD)

    def test_bare_json(self):
        d = _doc("k", json.dumps({"ts_end": OLD}))
        raw, ok = purge.envelope_ts_end(d)
        self.assertTrue(ok)
        self.assertEqual(raw, OLD)

    def test_unparseable(self):
        raw, ok = purge.envelope_ts_end(_doc("k", "plain text"))
        self.assertFalse(ok)
        self.assertIsNone(raw)

    def test_missing_ts_end(self):
        raw, ok = purge.envelope_ts_end(_doc("k", '{"kind":"job-run"}'))
        self.assertTrue(ok)
        self.assertIsNone(raw)


class TestMetaHasTs(unittest.TestCase):
    def test_list_scalar_absent(self):
        self.assertTrue(purge.meta_has_ts({"meta": {"ts": ["2026-01-01"]}}))
        self.assertTrue(purge.meta_has_ts({"meta": {"ts": "2026-01-01"}}))
        self.assertFalse(purge.meta_has_ts({"meta": {"ts": []}}))
        self.assertFalse(purge.meta_has_ts({"meta": {"kind": ["x"]}}))
        self.assertFalse(purge.meta_has_ts({}))


class TestClassifyDeterminism(unittest.TestCase):
    """Regression: attempt-1 resume would have refused --apply because a
    re-classify drifted cutoff+age_days -> new candidates sha. The fix
    pins classify_cutoff from state and writes only deterministic
    fields, so two classify() calls minutes apart must produce
    byte-identical candidates.jsonl."""

    def _spool(self, bdir: Path) -> None:
        docs = [
            _env_doc("job/old1", OLD),
            _env_doc("job/old2", OLD),
            _env_doc("job/fresh", FRESH),
            _env_doc("job/meta-ts", OLD, meta_ts="2026-12-01T00:00:00Z"),
            _env_doc("job/undated", None),
            _doc("job/badjson", "not json at all"),
        ]
        with open(bdir / "job-runs.tsless.w0.ndjson", "w") as f:
            for d in docs:
                f.write(json.dumps(d) + "\n")

    def test_byte_identical_across_runs(self):
        with tempfile.TemporaryDirectory() as td:
            bdir = Path(td)
            self._spool(bdir)
            state = {"version": 2, "export_via": "search",
                     "export_verified": True, "export_count": 6}
            purge.classify(bdir, "job-runs", state, 10.0,
                           NOW + timedelta(minutes=5))
            first = (bdir / "candidates.jsonl").read_bytes()
            st1 = dict(state)

            # second run ~40min later, same --days -> pinned cutoff
            state2 = dict(st1)
            purge.classify(bdir, "job-runs", state2, 10.0,
                           NOW + timedelta(minutes=45))
            second = (bdir / "candidates.jsonl").read_bytes()

            self.assertEqual(first, second)
            cands = [json.loads(l) for l in first.splitlines()]
            self.assertEqual([c["key"] for c in cands],
                             ["job/old1", "job/old2"])
            self.assertTrue(all(set(c) == {"key", "lang", "ts_end"}
                                for c in cands))
            # pinned cutoff reused, not recomputed from the later `now`
            self.assertEqual(state2["classify_cutoff"],
                             st1["classify_cutoff"])
            self.assertEqual(state2["classify_counts"]["candidate"], 2)
            self.assertEqual(state2["classify_counts"]["keep_meta_ts"], 1)
            self.assertEqual(state2["classify_counts"]["keep_fresh_tsless"],
                             1)
            self.assertEqual(state2["classify_counts"]["keep_undated"], 1)
            self.assertEqual(state2["classify_counts"]["keep_unparseable"],
                             1)

    def test_days_change_recomputes_cutoff(self):
        with tempfile.TemporaryDirectory() as td:
            bdir = Path(td)
            self._spool(bdir)
            state = {"version": 2, "export_via": "search",
                     "export_verified": True, "export_count": 6}
            purge.classify(bdir, "job-runs", state, 10.0, NOW)
            cutoff10 = state["classify_cutoff"]
            purge.classify(bdir, "job-runs", state, 30.0,
                           NOW + timedelta(days=1))
            # wider window -> fresh doc (3d) still fresh, cutoff moved
            self.assertNotEqual(state["classify_cutoff"], cutoff10)
            self.assertEqual(state["classify_days"], 30.0)


if __name__ == "__main__":
    unittest.main()

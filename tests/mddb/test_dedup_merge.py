#!/usr/bin/env python3
"""Offline unit tests for scripts/mddb/dedup-merge.py — pure logic only:
shingle hashing, minhash signature determinism, LSH candidate generation,
union-find grouping, clique check, canonical ordering, stamp/revert meta
round-trip. No network.
"""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts" / "mddb"
MODULE = SCRIPTS / "dedup-merge.py"


def load():
    spec = importlib.util.spec_from_file_location("dedup_merge", MODULE)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["dedup_merge"] = mod
    spec.loader.exec_module(mod)
    return mod


DM = load()


def doc(key, content, status="active", added=1, lang="en", **meta):
    m = {"status": [status]}
    for k, v in meta.items():
        m[k] = v if isinstance(v, list) else [str(v)]
    return {"key": key, "lang": lang, "meta": m,
            "contentMd": content, "addedAt": added}


class TestShingles(unittest.TestCase):
    def test_short_doc_single_shingle(self):
        hs = DM._shingle_hashes("hello world")
        self.assertEqual(len(hs), 1)

    def test_empty_doc_no_hashes(self):
        self.assertEqual(DM._shingle_hashes(""), [])
        self.assertEqual(DM._shingle_hashes("   \n\t "), [])

    def test_deterministic(self):
        a = DM._shingle_hashes("the quick brown fox jumps over")
        b = DM._shingle_hashes("the quick brown fox jumps over")
        self.assertEqual(a, b)

    def test_case_and_punct_insensitive(self):
        a = DM._shingle_hashes("Hello, World! Foo bar baz qux")
        b = DM._shingle_hashes("hello world foo bar baz qux")
        self.assertEqual(a, b)

    def test_near_copy_high_signature_similarity(self):
        base = " ".join(f"word{i}" for i in range(200))
        near = base + " extra tail words here"
        sa = DM.text_signature(base)
        sb = DM.text_signature(near)
        self.assertIsNotNone(sa)
        self.assertGreater(DM.sig_similarity(sa, sb), 0.8)

    def test_unrelated_low_similarity(self):
        a = " ".join(f"alpha{i}" for i in range(200))
        b = " ".join(f"omega{i}" for i in range(200))
        self.assertLess(DM.sig_similarity(DM.text_signature(a),
                                          DM.text_signature(b)), 0.4)

    def test_signature_size_and_determinism(self):
        s1 = DM.text_signature("some reasonably long document body " * 20)
        s2 = DM.text_signature("some reasonably long document body " * 20)
        self.assertEqual(len(s1), DM._MH_K)
        self.assertEqual(s1, s2)


class TestGrouping(unittest.TestCase):
    def test_uf_basic(self):
        uf = DM._UF([1, 2, 3])
        uf.union(1, 2)
        uf.union(2, 3)
        self.assertEqual(uf.find(1), uf.find(3))
        self.assertNotEqual(uf.find(1), uf.find(3) if False else 99)

    def test_clique_check_rejects_chain(self):
        # A~B and B~C verified, but A~C below threshold -> not a clique
        members = [("k/a", "en"), ("k/b", "en"), ("k/c", "en")]
        sigs = {m: [i] * DM._MH_K for i, m in enumerate(members)}
        pair_scores = {tuple(sorted([members[0], members[1]])): 0.9,
                       tuple(sorted([members[1], members[2]])): 0.9}
        # A~C missing from pair_scores -> computed from sigs; make sigs
        # differ enough that similarity < threshold
        sigs[members[0]] = [1] * DM._MH_K
        sigs[members[2]] = [2] * DM._MH_K
        clique, worst = DM._clique_check(members, pair_scores, sigs,
                                         threshold=0.85, max_auto=50)
        self.assertFalse(clique)

    def test_clique_check_accepts_clique(self):
        members = [("k/a", "en"), ("k/b", "en")]
        sigs = {m: [7] * DM._MH_K for m in members}
        clique, worst = DM._clique_check(members, {}, sigs,
                                         threshold=0.85, max_auto=50)
        self.assertTrue(clique)
        self.assertAlmostEqual(worst, 1.0)

    def test_clique_oversize_rejected(self):
        members = [(f"k/{i}", "en") for i in range(60)]
        sigs = {m: [1] * DM._MH_K for m in members}
        clique, _ = DM._clique_check(members, {}, sigs, 0.85, max_auto=50)
        self.assertFalse(clique)


class TestMeta(unittest.TestCase):
    def test_effective_status(self):
        self.assertEqual(DM.effective_status({}), "active")
        self.assertEqual(DM.effective_status(
            {"meta": {"status": ["superseded"]}}), "superseded")
        self.assertEqual(DM.effective_status(
            {"meta": {"status": "active"}}), "active")

    def test_stamp_meta_replaces_status_keeps_rest(self):
        d = doc("k/1", "body", bank=["devin"], subject=["x"])
        meta = DM._stamp_meta(d, "k/canon", "exact", 1.0, "2026-12-31T00:00:00Z")
        self.assertEqual(meta["status"], ["superseded"])
        self.assertEqual(meta["merge_group"], ["k/canon"])
        self.assertEqual(meta["merged_into"], ["k/canon"])
        self.assertEqual(meta["superseded_by"], ["k/canon"])
        self.assertEqual(meta["dedup_prev_status"], ["active"])
        self.assertEqual(meta["bank"], ["devin"])
        self.assertEqual(meta["subject"], ["x"])

    def test_stamp_prev_status_preserved(self):
        d = doc("k/1", "body", status="draft")
        meta = DM._stamp_meta(d, "k/c", "text", 0.9, "t")
        self.assertEqual(meta["dedup_prev_status"], ["draft"])

    def test_already_stamped_idempotent(self):
        d = doc("k/1", "body")
        meta = DM._stamp_meta(d, "k/c", "exact", 1.0, "t")
        d["meta"] = meta
        self.assertTrue(DM._already_stamped(d, "k/c"))
        self.assertFalse(DM._already_stamped(d, "k/other"))

    def test_stamp_absent_status_sentinel(self):
        d = {"key": "k/1", "lang": "en", "meta": {"bank": ["devin"]},
             "contentMd": "body"}
        meta = DM._stamp_meta(d, "k/c", "exact", 1.0, "t")
        self.assertEqual(meta["dedup_prev_status"], ["(absent)"])

    def test_restore_meta_roundtrip_active(self):
        d = doc("k/1", "body", bank=["devin"])
        stamped = dict(d)
        stamped["meta"] = DM._stamp_meta(d, "k/c", "exact", 1.0, "t")
        restored = DM.restore_meta(stamped)
        self.assertIsNotNone(restored)
        self.assertEqual(restored["status"], ["active"])
        self.assertEqual(restored["bank"], ["devin"])
        for f in DM.STAMP_FIELDS:
            if f != "status":
                self.assertNotIn(f, restored)

    def test_restore_meta_absent_status(self):
        d = {"key": "k/1", "lang": "en", "meta": {"bank": ["devin"]},
             "contentMd": "body"}
        stamped = dict(d)
        stamped["meta"] = DM._stamp_meta(d, "k/c", "exact", 1.0, "t")
        restored = DM.restore_meta(stamped)
        self.assertNotIn("status", restored)
        self.assertEqual(restored["bank"], ["devin"])

    def test_restore_meta_unstamped_returns_none(self):
        self.assertIsNone(DM.restore_meta(doc("k/1", "body")))


class TestGroupRecord(unittest.TestCase):
    def test_members_sorted_canonical_first(self):
        docs = {
            ("k/new", "en"): {"key": "k/new", "lang": "en", "status": "active",
                              "addedAt": 200, "content_sha": "x" * 64},
            ("k/old", "en"): {"key": "k/old", "lang": "en", "status": "active",
                              "addedAt": 100, "content_sha": "x" * 64},
        }
        members = sorted(docs, key=lambda i: (docs[i]["addedAt"],
                                              docs[i]["key"]))
        g = DM._group_record("exact", 1.0, members, docs)
        self.assertEqual(g["members"][0]["key"], "k/old")
        self.assertEqual(g["tier"], "exact")
        self.assertTrue(g["clique"])


if __name__ == "__main__":
    unittest.main()

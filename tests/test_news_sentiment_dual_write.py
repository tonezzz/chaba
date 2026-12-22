"""Parallel lexicon comparison series tests (spec-gap remainder of
lab-flip-live-thb-sentiment-scorer-to-ll-ced026).

news_sentiment.py now writes news_sentiment_<asset>_lexicon.csv next to
the used-scorer CSV on every non-dry run, tags CSV rows with a scorer
column, and records scorer + lexicon_score per headline in the JSONL —
so the lexicon construct keeps accumulating for llm-vs-lexicon
comparison after the NEWS_SENTIMENT_SCORER=llm flip. No network.
"""

from __future__ import annotations

import csv
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "experiments" / "gold-thb-usd-causality" / "news_sentiment.py"

spec = importlib.util.spec_from_file_location("news_sentiment", SCRIPT)
ns = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ns)


def _cfg(tmp, name="a"):
    return {"csv": tmp / f"news_sentiment_{name}.csv",
            "lex_csv": tmp / f"news_sentiment_{name}_lexicon.csv",
            "legacy": None, "mirror": None,
            "bull": ["rally"], "bear": ["plunge"],
            "bull_th": [], "bear_th": [], "th_rules": []}


def _headlines():
    return [{"title": "gold rally continues", "source": "A",
             "pub": "2026-12-22T01:00:00+00:00", "lang": "en"},
            {"title": "market plunge feared", "source": "B",
             "pub": "2026-12-22T02:00:00+00:00", "lang": "en"},
            {"title": "quiet news day", "source": "C",
             "pub": "2026-12-22T03:00:00+00:00", "lang": "en"}]


def _read(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


class ScoreHeadlinesTest(unittest.TestCase):
    def test_lexicon_mode_returns_lexicon_for_both(self):
        cfg = _cfg(Path("/tmp"))
        scores, used, lex = ns.score_headlines(
            "a", cfg, _headlines(), "lexicon")
        self.assertEqual(used, "lexicon")
        self.assertEqual(scores, [1, -1, 0])
        self.assertEqual(lex, scores)

    def test_llm_mode_keeps_parallel_lexicon_pass(self):
        cfg = _cfg(Path("/tmp"))
        with patch.object(ns, "score_with_llm",
                          return_value=[-1, 1, 1]) as m:
            scores, used, lex = ns.score_headlines(
                "a", cfg, _headlines(), "llm")
        m.assert_called_once()
        self.assertEqual(used, "llm")
        self.assertEqual(scores, [-1, 1, 1])
        # lexicon pass over the SAME pool — differs from the mocked llm
        self.assertEqual(lex, [1, -1, 0])

    def test_llm_failure_falls_back_to_lexicon(self):
        cfg = _cfg(Path("/tmp"))
        with patch.object(ns, "score_with_llm",
                          side_effect=RuntimeError("gateway down")):
            scores, used, lex = ns.score_headlines(
                "a", cfg, _headlines(), "llm")
        self.assertEqual(used, "lexicon")
        self.assertEqual(scores, [1, -1, 0])
        self.assertEqual(lex, scores)


class CsvWriteTest(unittest.TestCase):
    def setUp(self):
        self._tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.tmp = Path(self._tmp)
        self._data = patch.object(ns, "DATA", self.tmp)
        self._data.start()
        self.addCleanup(self._data.stop)

    def test_main_csv_gains_scorer_column(self):
        cfg = _cfg(self.tmp)
        ns.write_csv(cfg, "2026-12-22", 0.25, 3, scorer="llm")
        rows = _read(cfg["csv"])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["date"], "2026-12-22")
        self.assertEqual(rows[0]["score"], "0.2500")
        self.assertEqual(rows[0]["n_headlines"], "3")
        self.assertEqual(rows[0]["scorer"], "llm")

    def test_legacy_3col_rows_roundtrip_with_empty_scorer(self):
        cfg = _cfg(self.tmp)
        cfg["csv"].write_text(
            "date,score,n_headlines\n2026-12-20,0.1000,5\n")
        ns.write_csv(cfg, "2026-12-22", -0.5, 4, scorer="lexicon")
        rows = _read(cfg["csv"])
        self.assertEqual(len(rows), 2)
        old = next(r for r in rows if r["date"] == "2026-12-20")
        new = next(r for r in rows if r["date"] == "2026-12-22")
        self.assertEqual(old["scorer"], "")
        self.assertEqual(new["scorer"], "lexicon")
        # second write keeps history and refreshes today
        ns.write_csv(cfg, "2026-12-22", 0.75, 6, scorer="llm")
        rows = _read(cfg["csv"])
        self.assertEqual(len(rows), 2)
        new = next(r for r in rows if r["date"] == "2026-12-22")
        self.assertEqual(new["score"], "0.7500")
        self.assertEqual(new["scorer"], "llm")

    def test_lex_csv_is_parallel_and_self_seeded(self):
        cfg = _cfg(self.tmp)
        # main CSV already holds an llm row — the lexicon file must NOT
        # seed from it (would fabricate lexicon history over llm rows)
        ns.write_csv(cfg, "2026-12-22", 0.9, 3, scorer="llm")
        ns.write_lex_csv(cfg, "2026-12-22", -0.3, 3)
        main = _read(cfg["csv"])
        lex = _read(cfg["lex_csv"])
        self.assertEqual(len(main), 1)
        self.assertEqual(len(lex), 1)
        self.assertEqual(lex[0]["scorer"], "lexicon")
        self.assertEqual(lex[0]["score"], "-0.3000")
        # next day: both accumulate independently
        ns.write_csv(cfg, "2026-12-23", 0.1, 3, scorer="llm")
        ns.write_lex_csv(cfg, "2026-12-23", 0.2, 3)
        self.assertEqual(len(_read(cfg["csv"])), 2)
        self.assertEqual(len(_read(cfg["lex_csv"])), 2)
        self.assertEqual(_read(cfg["lex_csv"])[0]["date"], "2026-12-22")

    def test_lex_csv_missing_key_is_a_noop(self):
        cfg = _cfg(self.tmp)
        del cfg["lex_csv"]
        self.assertEqual(ns.write_lex_csv(cfg, "2026-12-22", 0.1, 3), 0)


class JsonlDualScoreTest(unittest.TestCase):
    def test_records_carry_scorer_and_lexicon_score(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "news_headlines_2026-12.jsonl"
            hs = _headlines()
            ns.append_jsonl(path, "2026-12-22", "a", [-1, 1, 0], hs,
                            scorer="llm", lex_scores=[1, -1, 0])
            recs = [json.loads(l)
                    for l in path.read_text().splitlines()]
            self.assertEqual(len(recs), 3)
            for r, lex in zip(recs, [1, -1, 0]):
                self.assertEqual(r["scorer"], "llm")
                self.assertEqual(r["lexicon_score"], lex)
            self.assertEqual([r["score"] for r in recs], [-1, 1, 0])
            # same-day re-run dedupes — no double append
            ns.append_jsonl(path, "2026-12-22", "a", [-1, 1, 0], hs,
                            scorer="llm", lex_scores=[1, -1, 0])
            self.assertEqual(len(path.read_text().splitlines()), 3)

    def test_lexicon_score_omitted_when_absent(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "news_headlines_2026-12.jsonl"
            ns.append_jsonl(path, "2026-12-22", "a", [1, -1, 0],
                            _headlines())
            recs = [json.loads(l)
                    for l in path.read_text().splitlines()]
            self.assertTrue(all(r["scorer"] == "lexicon" for r in recs))
            self.assertTrue(all("lexicon_score" not in r for r in recs))


if __name__ == "__main__":
    unittest.main()

"""Metric conformance tests for the DevJev line.

Each metric is checked against an independent implementation (sklearn) or a
deliberately different algorithm (floor-binning for ECE), on fixtures that
include the failure cases that bit us historically:
  - ECE with confidence < 0.5 (the 2026-12 bug measured 1 - conf),
  - AUC with tied probabilities (fixed 2026-12-14),
  - run directories: never overwrite.
"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import p1_train as t1  # noqa: E402
from needs_train import auc  # noqa: E402
from p1_run16a import micro_f1  # noqa: E402
from runio import run_dir  # noqa: E402


def ref_ece_floor(conf, correct, bins=10):
    """Independent ECE: floor binning over unique bins (different algorithm)."""
    idx = np.minimum((conf * bins).astype(int), bins - 1)
    total, e = len(conf), 0.0
    for b in np.unique(idx):
        m = idx == b
        e += m.sum() / total * abs(correct[m].mean() - conf[m].mean())
    return float(e)


def test_ece_matches_independent_binning():
    rng = np.random.default_rng(0)
    for _ in range(5):
        conf = rng.uniform(0, 1, 300)
        correct = rng.integers(0, 2, 300)
        assert np.isclose(t1.ece(conf, correct), ref_ece_floor(conf, correct), atol=1e-12)


def test_ece_uses_top1_confidence_not_complement():
    # regression for the 2026-12 bug: for conf < 0.5 it measured 1 - conf
    conf = np.array([0.1, 0.2, 0.3])
    correct = np.array([0, 0, 0])
    assert np.isclose(t1.ece(conf, correct), 0.2)  # (0.1+0.2+0.3)/3
    assert not np.isclose(t1.ece(conf, correct), 0.8)  # what the bug produced


def test_ece_accepts_2d_prob():
    rng = np.random.default_rng(1)
    prob = rng.dirichlet(np.ones(5), size=200)
    correct = rng.integers(0, 2, 200)
    assert np.isclose(t1.ece(prob, correct), t1.ece(prob.max(axis=1), correct))


def test_micro_f1_matches_sklearn():
    from sklearn.metrics import f1_score
    rng = np.random.default_rng(2)
    universe = ["a", "b", "c", "d"]
    pairs = []
    for _ in range(80):
        g = set(rng.choice(universe, size=2, replace=False))
        p = set(rng.choice(universe, size=2, replace=False))
        pairs.append((p, g))
    P = np.array([[1 if u in p else 0 for u in universe] for p, _ in pairs])
    G = np.array([[1 if u in g else 0 for u in universe] for _, g in pairs])
    assert micro_f1(pairs) == np.round(f1_score(G, P, average="micro"), 4)


def test_auc_matches_sklearn_no_ties():
    from sklearn.metrics import roc_auc_score
    rng = np.random.default_rng(3)
    prob = rng.uniform(0, 1, 200)
    y = rng.integers(0, 2, 200)
    assert np.isclose(auc(prob, y), roc_auc_score(y, prob))


def test_auc_handles_ties():
    from sklearn.metrics import roc_auc_score
    rng = np.random.default_rng(4)
    prob = np.round(rng.uniform(0, 1, 150), 1)  # deliberate ties
    y = rng.integers(0, 2, 150)
    assert len(set(prob)) < len(prob)
    assert np.isclose(auc(prob, y), roc_auc_score(y, prob))


def test_run_dir_never_overwrites(tmp_path):
    a = run_dir("p1v99", root=tmp_path)
    assert a.name == "p1v99"
    (a / "results.json").write_text("{}")
    b = run_dir("p1v99", root=tmp_path)
    assert b.name == "p1v99-r2"
    assert not (b / "results.json").exists()
    (b / "results.json").write_text("{}")
    assert run_dir("p1v99", root=tmp_path).name == "p1v99-r3"


def test_run_dir_smoke_prefix(tmp_path):
    d = run_dir("p1v99", smoke=True, root=tmp_path)
    assert d.parent.name == "smoke" and d.name == "p1v99"


def test_run_dir_reuses_empty_dir(tmp_path):
    (tmp_path / "p1v98").mkdir()
    assert run_dir("p1v98", root=tmp_path).name == "p1v98"

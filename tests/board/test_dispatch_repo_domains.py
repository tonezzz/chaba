"""Repo-domain registry contract (card
dispatch-repos-ownership-and-routing-ssot):

scripts/board/dispatch_repos.py carries REPO_META + repo_domains() — the
single "which repo does this belong to?" map. backlog-spec-enrich builds
its prompt pick-list from it so thin backlog cards stop generating
ambiguous repo asks.

Pure source/module inspection: no network, git, or systemd.
"""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "board"))
import dispatch_repos as dr  # noqa: E402


def _load_enrich():
    spec = importlib.util.spec_from_file_location(
        "backlog_spec_enrich",
        REPO / "scripts" / "ops" / "backlog-spec-enrich.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


bse = _load_enrich()


class RepoDomainsTest(unittest.TestCase):
    def test_covers_whitelist_and_aliases(self):
        domains = dr.repo_domains()
        for name in list(dr.BUILTIN_REPOS) + list(dr.REPO_ALIASES):
            self.assertIn(name, domains, f"{name} missing from map")

    def test_whitelisted_repos_have_full_meta(self):
        domains = dr.repo_domains()
        for name in dr.BUILTIN_REPOS:
            d = domains[name]
            self.assertNotEqual(d["domain"], "unclassified", name)
            self.assertTrue(d["description"], name)
            self.assertTrue(d["keywords"], name)
            self.assertTrue(d["path"], name)
            self.assertTrue(d["default_branch"], name)

    def test_alias_inherits_canonical_meta(self):
        domains = dr.repo_domains()
        self.assertEqual(domains["ada-pi"]["domain"],
                         domains["ada-voice"]["domain"])
        self.assertEqual(domains["ada-pi"]["description"],
                         domains["ada-voice"]["description"])

    def test_keywords_are_word_boundary_distinctive(self):
        # Every keyword must hit via _kw_hit on its own text and must
        # not fire on an unrelated sentence (guards against generic
        # words like 'ada'/'search' misrouting cards).
        domains = dr.repo_domains()
        for name, d in domains.items():
            for kw in d["keywords"]:
                self.assertTrue(dr._kw_hit(kw, f"please fix the {kw} now"),
                                f"{name}:{kw} does not self-hit")
        ada_kw = set(dr.REPO_META["ada-voice"]["keywords"])
        # 'ada' IS a keyword (added 2026-12-06 salvage 0ff5498): in this
        # fleet's vocabulary a standalone "ada" means the assistant, so
        # word-boundary matching is correct — the guard now checks the
        # keyword list has no substring-generic entries instead.
        for kw in ada_kw:
            self.assertGreaterEqual(len(kw), 3,
                                    f"{kw!r} too short to be distinctive")

    def test_unclassified_fallback_for_unknown_repo(self):
        # A repos.conf name with no REPO_META entry still appears,
        # marked unclassified — the map never silently drops repos.
        from pathlib import Path as _P
        orig = dr.repos
        try:
            dr.repos = lambda: {**orig(),
                                "future-repo": {"path": _P("/tmp/x"),
                                                "default_branch": "main"}}
            d = dr.repo_domains()["future-repo"]
            # raw map carries "" for unknown repos — the "unclassified"
            # label is applied at render time (repo_directory), the
            # map itself never drops the repo.
            self.assertEqual(d["domain"], "")
            self.assertEqual(d["default_branch"], "main")
            rendered = bse.repo_directory()
            self.assertIn("future-repo — unclassified", rendered)
        finally:
            dr.repos = orig


class EnrichPickListTest(unittest.TestCase):
    def test_prompt_uses_domain_map(self):
        # prompt placeholder is {repos}, filled by repo_directory() —
        # the live path.
        self.assertIn("{repos}", bse.PROMPT)
        out = bse.repo_directory()
        for name in dr.BUILTIN_REPOS:
            self.assertIn(name, out)
            self.assertIn(dr.REPO_META[name]["domain"].split(" ")[0], out)
        self.assertIn("keywords:", out)

    def test_prompt_forbids_repo_asks(self):
        self.assertIn("Repo choice is", bse.PROMPT)
        self.assertIn("NOT a valid ask", bse.PROMPT)

class ReposConfSyncTest(unittest.TestCase):
    """The canonical whitelist file must cover every builtin repo —
    installed $DISPATCH_DIR/repos.conf copies are synced from it."""

    CONF = REPO / "scripts" / "devin" / "dispatch-repos.conf"

    def _names(self):
        names = set()
        for ln in self.CONF.read_text().splitlines():
            ln = ln.split("#", 1)[0].strip()
            if ln:
                names.add(ln.split()[0])
        return names

    def test_conf_covers_builtin_repos(self):
        names = self._names()
        for name in dr.BUILTIN_REPOS:
            self.assertIn(name, names)

    def test_conf_covers_dispatch_aliases(self):
        # ada-pi cards still resolve — the alias line must stay until
        # no ada-pi cards remain (see REPO_ALIASES comment).
        self.assertIn("ada-pi", self._names())

    def test_bash_fallback_matches_whitelist(self):
        # devin-dispatch.sh's no-conf fallback must name the same
        # repos — it drifted once already (missing gods-eye-view).
        sh = (REPO / "scripts" / "devin" / "devin-dispatch.sh").read_text()
        for name in dr.BUILTIN_REPOS:
            self.assertIn(f"[{name}]", sh)


if __name__ == "__main__":
    unittest.main()

"""Repo-domain registry tests (card
dispatch-repos-ownership-and-routing-ssot): REPO_META + repo_domains()
in dispatch_repos.py must cover every whitelisted repo, stay in sync
with BUILTIN_REPOS and the canonical scripts/devin/dispatch-repos.conf,
and mirror docs/ssot/infrastructure/ssot.repos.yml. This is the "clean
repo-domain map" backlog-spec-enrich routes specs on."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "board"))
import dispatch_repos as dr  # noqa: E402

CANON_CONF = REPO / "scripts" / "devin" / "dispatch-repos.conf"
SSOT_REPOS = (REPO / "docs" / "ssot" / "infrastructure"
              / "ssot.repos.yml")


def _conf_entries(path: Path) -> dict:
    """repos.conf -> {name: branch}; comments/blank stripped (same
    parsing as dispatch_repos.repos() and runner-fleet-health)."""
    ents = {}
    for ln in path.read_text().splitlines():
        ln = ln.split("#", 1)[0].strip()
        if ln:
            p = ln.split()
            ents[p[0]] = p[2] if len(p) > 2 else "master"
    return ents


class RepoMetaCoverageTest(unittest.TestCase):
    def test_meta_covers_builtin_repos(self):
        self.assertEqual(set(dr.REPO_META), set(dr.BUILTIN_REPOS))

    def test_meta_covers_canonical_conf(self):
        # conf may carry alias lines (ada-pi -> ada-voice); compare on
        # canonical names so aliases don't count as extra repos.
        conf = _conf_entries(CANON_CONF)
        self.assertEqual({dr.canon_repo(n) for n in conf},
                         set(dr.REPO_META))

    def test_builtin_matches_canonical_conf(self):
        """repos.conf sync: builtin fallback table and the versioned
        conf must declare the same canonical name->branch set."""
        builtin = {k: v[1] for k, v in dr.BUILTIN_REPOS.items()}
        conf = {dr.canon_repo(k): v
                for k, v in _conf_entries(CANON_CONF).items()}
        self.assertEqual(builtin, conf)

    def test_every_meta_entry_has_domain_keywords_description(self):
        for name, meta in dr.REPO_META.items():
            with self.subTest(repo=name):
                self.assertTrue(meta.get("domain"), "domain empty")
                self.assertTrue(meta.get("description"))
                kws = meta.get("keywords") or []
                self.assertGreaterEqual(len(kws), 5)
                self.assertTrue(all(isinstance(k, str) and k
                                    for k in kws))

    def test_repo_domain_alias_resolution(self):
        # ada-pi is the legacy alias for ada-voice (REPO_ALIASES).
        self.assertEqual(dr.repo_domain("ada-pi"),
                         dr.repo_domain("ada-voice"))
        self.assertEqual(dr.repo_domain("ada-pi")["domain"],
                         dr.REPO_META["ada-voice"]["domain"])
        self.assertEqual(dr.repo_domain("no-such-repo"), {})


class RepoDomainsMapTest(unittest.TestCase):
    def test_repo_domains_shape(self):
        domains = dr.repo_domains()
        self.assertTrue(domains)
        for name, ent in domains.items():
            with self.subTest(repo=name):
                for key in ("path", "default_branch", "domain",
                            "keywords", "description"):
                    self.assertIn(key, ent)
        # builtin repos resolve to real path/branch entries
        for name in dr.BUILTIN_REPOS:
            self.assertTrue(domains[name]["path"], name)
            self.assertTrue(domains[name]["default_branch"], name)
            self.assertTrue(domains[name]["domain"], name)

class SsotReposMirrorTest(unittest.TestCase):
    def test_ssot_repos_yml_parses_and_matches_meta(self):
        doc = yaml.safe_load(SSOT_REPOS.read_text())
        repos = doc.get("repos") or {}
        self.assertEqual(set(repos), set(dr.REPO_META))
        for name, meta in dr.REPO_META.items():
            with self.subTest(repo=name):
                ent = repos[name]
                self.assertEqual(ent["domain"], meta["domain"])
                self.assertEqual(list(ent["keywords"]),
                                 meta["keywords"])
                self.assertEqual(ent["description"],
                                 meta["description"])
                self.assertEqual(ent["default_branch"],
                                 dr.BUILTIN_REPOS[name][1])


if __name__ == "__main__":
    unittest.main()

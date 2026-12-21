import importlib.util
from pathlib import Path
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/ssot-validate-refs.py"
SPEC = importlib.util.spec_from_file_location("ssot_validate_refs", SCRIPT)
VALIDATOR = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(VALIDATOR)


class ValidateRefsTests(unittest.TestCase):
    def test_git_base_ref_is_not_treated_as_ssot_path(self):
        refs = VALIDATOR.scan_refs(
            {"base_ref": "origin/master", "source_ref": "docs/ssot/example.yml"},
            "docs/ssot/example-card.yml",
            {},
        )

        self.assertEqual(
            refs,
            [
                (
                    "docs/ssot/example-card.yml",
                    "source_ref",
                    "docs/ssot/example.yml",
                )
            ],
        )

    def test_evals_ref_resolves_repo_relative(self):
        # card verifier/artifact refs point at repo-root evals/, not
        # docs/ssot/evals — the validator must not rewrite them under
        # docs/ssot (ADA-0242 pilot card false positive).
        self.assertIsNone(VALIDATOR.resolve_ref(
            "evals/opencode-lane/profiles/ops-readonly/fixture/verify.py",
            "docs/ssot/kanban/cards/example.yml", {}))

    def test_host_local_path_is_external(self):
        self.assertIsNone(VALIDATOR.resolve_ref(
            "~/set-eval/paper/ledger_{oos,oos-liq50m}_lowvolq.csv",
            "docs/ssot/idea-register.yml", {}))

    def test_prose_ref_with_path_like_text_is_not_a_file_target(self):
        self.assertIsNone(VALIDATOR.resolve_ref(
            "OPS-2706 (spec option c — the minimal CI check; options a/b deferred)",
            "docs/ssot/jobs/ops/example.yml", {}))
        self.assertIsNone(VALIDATOR.resolve_ref(
            "OPS-1731 (inventory), disk-remediate.yml (playbook contract)",
            "docs/ssot/jobs/ops/example.yml", {}))

    def test_file_path_containing_whitespace_is_still_validated(self):
        err = VALIDATOR.resolve_ref(
            "docs/ssot/missing file.yml",
            "docs/ssot/jobs/ops/example.yml", {})
        self.assertIn("missing file", err)

    def test_list_item_selector_resolves(self):
        # indexes[id=mddb] selects the entry of the `indexes` list whose
        # `id` matches — used by ssot.data-catalog.yml refs into
        # infrastructure/ssot.search-indexes.yml.
        files = {
            "docs/ssot/infrastructure/ssot.search-indexes.yml": {
                "indexes": [
                    {"id": "mddb", "kind": "http-api"},
                    {"id": "board-api", "kind": "http-api"},
                ]
            }
        }
        self.assertIsNone(VALIDATOR.resolve_ref(
            "infrastructure/ssot.search-indexes.yml#indexes[id=mddb]",
            "docs/ssot/infrastructure/ssot.data-catalog.yml", files))

    def test_list_item_selector_missing_id_fails(self):
        files = {
            "docs/ssot/infrastructure/ssot.search-indexes.yml": {
                "indexes": [{"id": "mddb"}]
            }
        }
        err = VALIDATOR.resolve_ref(
            "infrastructure/ssot.search-indexes.yml#indexes[id=nope]",
            "docs/ssot/infrastructure/ssot.data-catalog.yml", files)
        self.assertIn("missing key", err)

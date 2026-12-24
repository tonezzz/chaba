"""outcome_spec_coverage parser tests (card
dispatch-completion-should-stamp-auto-done): the spec_coverage gate
held ~55 verified dispatch cards in review because ~90 outcome docs on
master declare coverage as a '## spec_coverage' markdown section while
the parser only accepted the bare 'spec_coverage:' YAML key. The parser
now accepts both forms — these tests pin the contract."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "board"))
import dispatch_repos as dr  # noqa: E402

KEY_FORM = """\
# outcome

spec_coverage:
  - item: "phase one"
    status: done
    note: evidence
  - item: "phase two"
    status: partial
    note: half landed

lessons:
- a lesson
"""

HEADING_FORM = """\
# outcome

## spec_coverage

- item: "phase one"
  status: done
  note: evidence
- item: "phase two"
  status: not-done
  note: not attempted

## lessons

- a lesson
"""

NARRATIVE_HEADING_PLUS_KEY = """\
# outcome

## Spec coverage

The dispatch covered the first phase and deferred the second.

spec_coverage:
  - item: "phase one"
    status: done
    note: evidence

## lessons

- a lesson
"""

HEADING_WITH_SUBSECTION = """\
# outcome

## spec_coverage

- item: "phase one"
  status: done
  note: evidence

### detail

prose under a deeper heading is a YAML comment line-wise only when it
starts with '#'; this prose line breaks the YAML parse -> fail closed.

## lessons

- a lesson
"""

PROSE_HEADING_NO_ITEMS = """\
# outcome

## spec_coverage

Coverage was assessed informally; nothing machine-readable here.

## lessons

- a lesson
"""


class OutcomeSpecCoverageTest(unittest.TestCase):

    def test_key_form_unchanged(self):
        r = dr.outcome_spec_coverage(KEY_FORM)
        self.assertIsNotNone(r)
        self.assertEqual(len(r["items"]), 2)
        self.assertEqual(r["uncovered"], ["phase two"])

    def test_heading_form_parses(self):
        r = dr.outcome_spec_coverage(HEADING_FORM)
        self.assertIsNotNone(r)
        self.assertEqual(len(r["items"]), 2)
        self.assertEqual(r["uncovered"], ["phase two"])

    def test_key_block_wins_over_narrative_heading(self):
        # '## Spec coverage' is a narrative section here; the real
        # spec_coverage: block later in the doc must be the one parsed.
        r = dr.outcome_spec_coverage(NARRATIVE_HEADING_PLUS_KEY)
        self.assertIsNotNone(r)
        self.assertEqual(len(r["items"]), 1)
        self.assertEqual(r["uncovered"], [])

    def test_heading_section_ends_at_same_level_heading(self):
        # '## lessons' (same level as '## spec_coverage') ends the block;
        # without that stop the lesson bullets would parse as items.
        r = dr.outcome_spec_coverage(HEADING_FORM)
        self.assertEqual([i["item"] for i in r["items"]],
                         ["phase one", "phase two"])

    def test_deeper_heading_does_not_end_block_but_breaks_yaml(self):
        # '### detail' is deeper than '## spec_coverage' so it stays in
        # the block; the prose under it is not YAML -> whole parse fails
        # closed (None), never a partial/wrong coverage verdict.
        self.assertIsNone(dr.outcome_spec_coverage(
            HEADING_WITH_SUBSECTION))

    def test_prose_heading_section_fails_closed(self):
        self.assertIsNone(dr.outcome_spec_coverage(PROSE_HEADING_NO_ITEMS))

    def test_no_declaration_returns_none(self):
        self.assertIsNone(dr.outcome_spec_coverage("# outcome\n\ntext\n"))
        self.assertIsNone(dr.outcome_spec_coverage(""))


if __name__ == "__main__":
    unittest.main()

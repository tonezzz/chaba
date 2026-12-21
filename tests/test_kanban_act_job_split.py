from pathlib import Path
import unittest

import yaml

REPO = Path(__file__).resolve().parents[1]


class KanbanActJobSplitTests(unittest.TestCase):
    def setUp(self):
        manifest = yaml.safe_load(
            (REPO / "docs/ssot/infrastructure/ssot.jobs.yml").read_text()
        )
        self.jobs = {job["id"]: job for job in manifest["jobs"]}

    def test_brief_chain_no_longer_contains_kanban_act(self):
        execs = self.jobs["chaba-kanban-brief"]["exec"]
        self.assertFalse(any("kanban-act.py" in step for step in execs))
        self.assertEqual(
            [step.rsplit("/", 1)[-1] for step in execs],
            ["kanban-brief.py", "nest-overview.py"],
        )

    def test_kanban_act_has_independent_systemd_job(self):
        job = self.jobs["chaba-kanban-act"]
        self.assertEqual(job["host"], "idc03")
        self.assertEqual(job["dispatch"], "systemd")
        self.assertTrue(job["emit_run"])
        self.assertEqual(len(job["exec"]), 1)
        self.assertIn("scripts/ada/kanban-act.py", job["exec"][0])
        self.assertNotEqual(
            job["on_calendar"], self.jobs["chaba-kanban-brief"]["on_calendar"]
        )

    def test_generated_units_mirror_the_failure_domain_split(self):
        generated = REPO / "systemd/generated/idc03"
        brief = (generated / "chaba-kanban-brief.service").read_text()
        act = (generated / "chaba-kanban-act.service").read_text()
        self.assertNotIn("ExecStart=/usr/bin/python3 %h/CascadeProjects/chaba-tony-dell/scripts/ada/kanban-act.py", brief)
        self.assertIn("ExecStart=/usr/bin/python3 %h/CascadeProjects/chaba-tony-dell/scripts/ada/kanban-act.py", act)
        self.assertIn("job-emit.py --job chaba-kanban-act", act)
        self.assertTrue((generated / "chaba-kanban-act.timer").exists())


if __name__ == "__main__":
    unittest.main()

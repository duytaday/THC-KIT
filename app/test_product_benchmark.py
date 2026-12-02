
"""Keep product acceptance distinct from media and task execution."""
from datetime import datetime, timedelta, timezone
import tempfile
import unittest
from pathlib import Path

import product_benchmark as benchmark
import product_benchmark_jobs as jobs
from style_quality import load, save


class ProductBenchmarkTests(unittest.TestCase):
    def test_scope_change_keeps_core_release_denominator_and_pins_optional(self):
        current = benchmark.manifest()
        earlier = load(benchmark.BASELINE.with_name("product-v1.json"))
        self.assertEqual(current["scope_change"]["previous"], earlier["benchmark_version"])
        mandatory = lambda definition: {r["criterion_id"] for r in definition["criteria"] if r["scope"]!="OPTIONAL"}
        self.assertEqual(mandatory(current), mandatory(earlier))
        self.assertIn("learning.prefix",current["scope_change"]["added"])

    def test_task_heartbeat_expires_and_completion_cannot_change_scores(self):
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory).resolve()
            task = jobs.task_event(workspace,"start","excerpt.playable")
            ident = task["id"]
            self.assertEqual(jobs.observed_tasks(workspace)[0]["state"],"RUNNING")
            path = benchmark.root_for(workspace)/"tasks"/(ident+".json")
            task["events"][-1]["at"]=(datetime.now(timezone.utc)-timedelta(minutes=2)).isoformat()
            save(path,task)
            self.assertEqual(jobs.observed_tasks(workspace)[0]["state"],"DISCONNECTED")
            jobs.task_event(workspace,"heartbeat",ident)
            self.assertEqual(jobs.observed_tasks(workspace)[0]["state"],"RUNNING")
            jobs.task_event(workspace,"finish",ident)
            status = benchmark.status(workspace)
            self.assertEqual(status["tasks"][0]["state"],"COMPLETED")
            self.assertEqual(status["mvp"]["passed"],0)

    def test_fixture_hash_distinguishes_fault_injection_from_quality_change(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fixture = root/"A/references/continuous.mp4"
            fixture.parent.mkdir(parents=True)
            fixture.write_bytes(b"known test bytes")
            old = jobs.fixture_hashes({},root,["A"])
            fixture.write_bytes(b"shifted test bytes")
            self.assertNotEqual(old,jobs.fixture_hashes({},root,["A"]))

    def test_required_negative_control_cannot_go_missing(self):
        excerpt = next(row for row in benchmark.manifest()["criteria"] if row["criterion_id"]=="excerpt.playable")
        checks = [dict(check_id=key,control="positive",result="PASS",evidence_refs=[{"path":"synthetic"}])
                  for key in excerpt["required_checks"]]
        self.assertEqual(jobs.grade(excerpt,{"checks":checks,"calls":[]})["verification_result"],"FAIL")


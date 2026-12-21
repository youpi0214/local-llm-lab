"""End-to-end crash, artifact, scheduling and fault tests with no model."""

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLI = [sys.executable, "orchestrator/campaign.py"]


def task(name, mode="ok", **spec):
    return dict(
        name=name, script="tests/campaign_task.py", args=[mode], hardware=False, **spec
    )


class Recovery(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.state = self.home / ".local/state/ai-campaign"
        self.env = dict(os.environ, HOME=tmp.name, PATH=tmp.name)

    def cli(self, *args, code=0):
        p = subprocess.run(
            CLI + list(args),
            env=self.env,
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        self.assertEqual(p.returncode, code, p.stdout + p.stderr)
        return p.stdout

    def init(self, *jobs):
        path = self.home / "plan.json"
        path.write_text(json.dumps({"jobs": jobs}))
        self.cli("init", str(path))

    def jobs(self):
        return json.loads((self.state / "STATE.json").read_text())["jobs"]

    def waiting(self):
        p = subprocess.Popen(
            CLI + ["worker"], cwd=ROOT, env=self.env, stdout=subprocess.DEVNULL
        )
        self.addCleanup(self.cleanup, p)
        for _ in range(150):
            if list(self.state.glob("attempts/*/*/progress")):
                return p
            time.sleep(0.05)
        self.fail("test job failed to reach checkpoint")

    def cleanup(self, p):
        if p.poll() is None:
            p.terminate()
        p.wait(10)

    def test_crash_recovery(self):
        self.init(task("first"), task("second", "wait", needs=["first"]))
        p = self.waiting()
        self.cli("worker", code=9)
        p.kill()
        p.wait(5)
        (self.state / "released").touch()
        for _ in range(60):
            if "Worker idle" in self.cli("status"):
                break
            time.sleep(0.1)
        self.cli("worker")
        rows = self.jobs()
        self.assertEqual(rows["first"]["attempts"], 1)
        self.assertEqual(rows["second"]["attempts"], 2)
        with sqlite3.connect(self.state / "jobs.db") as db:
            self.assertEqual(
                db.execute(
                    "SELECT count(*) FROM attempts WHERE reason='interrupted'"
                ).fetchone()[0],
                1,
            )
        (self.state / "report.md").unlink()
        self.cli("worker")
        self.assertIn("complete", self.cli("report"))
        self.assertEqual(self.jobs(), rows)

    def test_pause_after_job(self):
        self.init(task("first", "wait"), task("next"))
        p = self.waiting()
        self.cli("pause")
        (self.state / "released").touch()
        self.assertEqual(p.wait(5), 0)
        self.assertEqual(self.jobs()["next"]["state"], "pending")
        self.cli("resume", "--foreground")
        self.assertEqual(self.jobs()["next"]["state"], "done")

    def test_stop_then_resume(self):
        self.init(task("first", "wait"))
        p = self.waiting()
        self.cli("stop")
        self.assertEqual(p.wait(5), 0)
        (self.state / "released").touch()
        self.cli("resume", "--foreground")
        self.assertEqual(self.jobs()["first"]["attempts"], 2)
        self.assertEqual(self.jobs()["first"]["state"], "done")

    def test_interrupted_commit(self):
        self.init(task("first"))
        self.cli("worker")
        with sqlite3.connect(self.state / "jobs.db") as db:
            db.execute("UPDATE jobs SET state='running',result=NULL,sha=NULL")
            db.execute("UPDATE attempts SET ended=NULL")
        self.cli("worker")
        self.assertEqual(self.jobs()["first"]["reason"], "recovered receipt")
        self.assertEqual(self.jobs()["first"]["attempts"], 1)

    def test_corrupt_and_changed_inputs(self):
        f = self.home / "input"
        f.write_text("a")
        self.init(
            task("one", files=[str(f)], artifacts=["evidence.txt"]), task("independent")
        )
        self.cli("worker")
        old = self.jobs()
        (self.state / old["one"]["evidence"] / "receipt.json").write_text("corrupt")
        self.cli("worker")
        self.assertEqual(self.jobs()["one"]["attempts"], 2)
        (self.state / self.jobs()["one"]["evidence"] / "evidence.txt").write_text(
            "changed"
        )
        self.cli("worker")
        self.assertEqual(self.jobs()["one"]["attempts"], 3)
        f.write_text("b")
        self.cli("worker")
        self.assertNotEqual(self.jobs()["one"]["id"], old["one"]["id"])
        self.assertEqual(self.jobs()["independent"], old["independent"])

    def test_failure_isolation(self):
        self.init(
            task("bad", "invalid"),
            task("blocked", needs=["bad"]),
            task("mismatch", weights={"tests/campaign_task.py": "0" * 64}),
            task("oom", "oom", fallback=["smaller"]),
            task("slow", "timeout", stall=0.25),
            task("other"),
        )
        self.cli("worker", code=2)
        rows = self.jobs()
        self.assertEqual(rows["bad"]["state"], "failed")
        self.assertEqual(rows["blocked"]["state"], "blocked")
        self.assertEqual(rows["mismatch"]["state"], "blocked")
        self.assertEqual(rows["oom"]["state"], "done")
        self.assertEqual(rows["oom-oom"]["state"], "oom")
        self.assertNotEqual(rows["oom"]["id"], rows["oom-oom"]["id"])
        self.assertEqual(rows["slow"]["attempts"], 2)
        self.assertEqual(rows["slow"]["state"], "failed")
        self.assertEqual(rows["other"]["state"], "done")
        self.cli("retry-failed", rows["bad"]["id"][:12])
        self.cli("worker", code=2)
        self.assertEqual(self.jobs()["bad"]["attempts"], 2)
        self.assertEqual(self.jobs()["slow"]["attempts"], 2)

    def test_selection_and_quality(self):
        self.init(
            task("regression", "bad"),
            task("pass", runtime=["a"]),
            task("target", select=True, needs=["regression", "pass"]),
        )
        self.cli("worker", code=2)
        rows = self.jobs()
        self.assertEqual(rows["regression"]["state"], "failed-checks")
        self.assertEqual(rows["target"]["selected"], "pass")
        self.assertEqual(rows["target"]["result"]["argv"][-1], "a")

    def test_isolated_engine_adapter(self):
        import runpy

        runtime = self.home / ".local/share/basalt-local/runtime"
        binary = runtime / "bin/basalt"
        binary.parent.mkdir(parents=True)
        binary.write_text(
            "#!" + sys.executable + "\n" + (ROOT / "tests/mock_basalt.py").read_text()
        )
        binary.chmod(0o700)
        task_fn = runpy.run_path(str(ROOT / "benchmarks/fixtures.py"))["task"]
        (runtime / "answer.json").write_text(json.dumps(task_fn(0)[1]))
        self.init(
            {
                "name": "pilot",
                "script": "benchmarks/trial.py",
                "args": ["0"],
                "runtime": ["nvfp4", "dflash2"],
                "hardware": False,
            }
        )
        self.cli("worker")
        row = self.jobs()["pilot"]
        self.assertEqual(row["state"], "done")
        self.assertEqual(row["result"]["input"], 128000)
        self.assertFalse((self.state / row["evidence"] / "trial.key").exists())
        self.cli("worker")
        self.assertEqual(self.jobs()["pilot"]["attempts"], 1)

    def test_prepare_only_creates_missing_notes(self):
        self.cli("prepare")

        expected = {
            "HARDWARE.md",
            "RESEARCH.md",
            "SELECTIONS.md",
            "PLAN.md",
            "DECISIONS.md",
        }
        self.assertEqual({path.name for path in self.state.glob("*.md")}, expected)

        for name in expected:
            template = (ROOT / "templates" / name).read_text()
            self.assertEqual((self.state / name).read_text(), template)

        self.assertFalse((self.state / "jobs.db").exists())
        self.assertFalse((self.state / "plan.json").exists())

        notes = self.state / "PLAN.md"
        notes.write_text("My local experiment plan")
        (self.state / "RESEARCH.md").unlink()

        self.cli("prepare")
        self.assertTrue((self.state / "RESEARCH.md").exists())

        self.init(task("pilot"))
        self.assertIn("pilot", (self.state / "JOBS.md").read_text())

        self.cli("worker")
        self.cli("resume", "--foreground")
        self.assertEqual(notes.read_text(), "My local experiment plan")
        self.assertEqual(self.jobs()["pilot"]["attempts"], 1)

    def test_fresh_campaign_excludes_historical_results(self):
        self.cli("init")

        self.assertEqual(self.jobs(), {})
        self.assertFalse((self.state / "benchmark-results.json").exists())
        self.assertFalse((self.state / "versions.json").exists())

        plan = (self.state / "plan.json").read_text()
        self.assertNotIn("archive/reference-experiment", plan)
        self.assertEqual(len(json.loads(plan)["jobs"]), 6)

        for template in (ROOT / "templates").glob("*.md"):
            self.assertEqual(
                (self.state / template.name).read_bytes(), template.read_bytes()
            )

    def test_missing_plan_cannot_replace_existing_checkpoint(self):
        self.init(task("pilot"))
        self.cli("worker")
        original = self.jobs()

        (self.state / "plan.json").unlink()
        self.cli("init", code=1)

        self.assertEqual(self.jobs(), original)

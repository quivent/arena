import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


SCRIPT = Path(__file__).parents[1] / "orchestrator" / "aggregate_runs.py"


class AggregateMemoryTests(unittest.TestCase):
    def test_only_evidence_backed_high_score_lessons_are_counted(self):
        with tempfile.TemporaryDirectory() as raw_root:
            root = Path(raw_root)
            run = root / "runs" / "test-run"
            run.mkdir(parents=True)
            (run / "summary.json").write_text(json.dumps({"run_id": "test-run", "failures": 0, "status": "incomplete_or_unstable"}))
            base = {"cycle": 1, "artifact_sha256": "abc", "latency_ms": {"qwen": 10, "gemma": 10}}
            accepted = {**base, "verdict": {"measured_score": 95, "lesson": "Literal evidence wins.", "metric_evidence": "Digest matched."}}
            rejected = {**base, "cycle": 2, "verdict": {"measured_score": 84, "lesson": "Plausible but weak.", "metric_evidence": "Artifact omitted."}}
            (run / "cycle-01.json").write_text(json.dumps(accepted))
            (run / "cycle-02.json").write_text(json.dumps(rejected))
            env = {**os.environ, "COUNCIL_TRAINING_DIR": str(root)}
            subprocess.run(["python3", str(SCRIPT)], check=True, env=env, capture_output=True, text=True)
            report = json.loads((root / "hour-report.json").read_text())
            self.assertEqual(report["schema"], "council.hive-training-hour-report/v2")
            self.assertEqual(report["unique_evidence_backed_lessons"], 1)
            self.assertEqual(report["rejected_memory_candidates"], 1)


if __name__ == "__main__":
    unittest.main()

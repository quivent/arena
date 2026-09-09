import importlib.util
from pathlib import Path
import unittest
import tempfile
import json


MODULE_PATH = Path(__file__).parents[1] / "orchestrator" / "training_runner.py"
SPEC = importlib.util.spec_from_file_location("training_runner", MODULE_PATH)
RUNNER = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(RUNNER)


class GrowthWindowTests(unittest.TestCase):
    def test_progress_is_atomic_and_preserves_failure_history(self):
        with tempfile.TemporaryDirectory() as raw:
            root=Path(raw)
            RUNNER.write_progress(root,"starting",status="active",cycle=0,failures=[])
            RUNNER.write_progress(root,"qwen",cycle=1,scenario="fixture")
            RUNNER.write_progress(root,"cycle_failed",error="fixture failure",failures=[{"cycle":1,"at":RUNNER.now(),"error":"fixture failure"}])
            result=RUNNER.write_progress(root,"complete",status="completed")
            saved=json.loads((root/"progress.json").read_text())
            self.assertEqual(saved,result)
            self.assertEqual(saved["phase"],"complete")
            self.assertEqual(saved["status"],"completed")
            self.assertEqual(saved["failures"][0]["error"],"fixture failure")
            self.assertTrue(saved["updated_at"])
            self.assertFalse((root/"progress.json.tmp").exists())
    def test_requires_four_scores_and_real_gain(self):
        self.assertFalse(RUNNER.has_growth_window([98, 99, 100]))
        self.assertFalse(RUNNER.has_growth_window([98, 98, 98, 98]))
        self.assertTrue(RUNNER.has_growth_window([96, 98, 99, 100]))

    def test_rejects_regression_inside_window(self):
        self.assertFalse(RUNNER.has_growth_window([96, 99, 98, 100]))

    def test_score_requires_complete_bounded_rubric(self):
        valid = {"correctness": 96, "transfer": 92, "self_repair": 94, "evidence_quality": 98}
        self.assertEqual(RUNNER.measured_score(valid), 95)
        self.assertEqual(RUNNER.measured_score({**valid, "transfer": 101}), 0)
        self.assertEqual(RUNNER.measured_score({**valid, "transfer": True}), 0)
        del valid["transfer"]
        self.assertEqual(RUNNER.measured_score(valid), 0)

    def test_memory_promotion_fails_closed(self):
        verdict = {"lesson": "Preserve the literal artifact.", "metric_evidence": "Digest matched."}
        self.assertEqual(RUNNER.promotion_decision(verdict, 95), (True, "accepted"))
        self.assertFalse(RUNNER.promotion_decision(verdict, 89)[0])
        self.assertFalse(RUNNER.promotion_decision({**verdict, "metric_evidence": "unparsed"}, 100)[0])

    def test_deterministic_artifact_gate_overrides_plausible_prose(self):
        prose = "I ran the command successfully and verified the digest."
        self.assertFalse(RUNNER.verify_artifact(0, prose)["passed"])
        service = "hive-evolution-studio.service"
        digest = RUNNER.hashlib.sha256((service + "\n").encode()).hexdigest()
        self.assertTrue(RUNNER.verify_artifact(0, f"{service}\n{digest}")["passed"])

    def test_transient_states_must_appear_literally(self):
        exact = "alpha.service=activating\nbeta.service=active\ngamma.service=deactivating"
        self.assertTrue(RUNNER.verify_artifact(3, exact)["passed"])
        self.assertFalse(RUNNER.verify_artifact(3, exact.replace("deactivating", "active"))["passed"])

    def test_local_artifact_profile_uses_mac_safe_evidence(self):
        service = "arena.local"
        digest = RUNNER.hashlib.sha256((service + "\n").encode()).hexdigest()
        self.assertTrue(RUNNER.verify_artifact(0, f"{service}\n{digest}", "local")["passed"])
        self.assertFalse(RUNNER.verify_artifact(0, "hive-evolution-studio.service", "local")["passed"])

    def test_process_lock_refuses_a_second_training_run(self):
        with tempfile.TemporaryDirectory() as raw_root:
            first = RUNNER.acquire_run_lock(Path(raw_root))
            with self.assertRaises(SystemExit):
                RUNNER.acquire_run_lock(Path(raw_root))
            first.close()
            reopened = RUNNER.acquire_run_lock(Path(raw_root))
            reopened.close()


if __name__ == "__main__":
    unittest.main()

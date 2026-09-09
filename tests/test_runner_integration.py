import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest


RUNNER = Path(__file__).parents[1] / "orchestrator" / "training_runner.py"


def handler_for(role, observe=None):
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            size = int(self.headers.get("content-length", "0"))
            request = json.loads(self.rfile.read(size))
            prompt = request["messages"][-1]["content"]
            if role == "qwen":
                service = "hive-evolution-studio.service"
                digest = hashlib.sha256((service + "\n").encode()).hexdigest()
                if "CYCLE 1" in prompt:
                    content = f"HYPOTHESIS: literal output matches.\nARTIFACT:\n{service}\n{digest}\nOBSERVED EVIDENCE: both literals reproduced."
                else:
                    content = "ARTIFACT:\ncaddy.service\nhive-evolution-studio.service\ngemstone-qwen-agentic-gateway-8001.service\nOBSERVED EVIDENCE: three rows reproduced."
            else:
                if observe:observe()
                content = 'Evidence is literal. {"score":100,"correctness":100,"transfer":100,"self_repair":100,"evidence_quality":100,"metric_evidence":"Required literals are present.","lesson":"Preserve exact observed bytes.","next_mutation":"Change the scenario.","status":"CONTINUE"}'
            payload = json.dumps({"choices": [{"message": {"content": content}}]}).encode()
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *_args):
            pass

    return Handler


class RunnerIntegrationTests(unittest.TestCase):
    def test_two_model_cycle_writes_verified_council_evidence(self):
        observations=[]; run_path=[]
        def observe():
            run=run_path[0]
            observations.append({"progress":json.loads((run/"progress.json").read_text()),"has_summary":(run/"summary.json").exists()})
        servers = [ThreadingHTTPServer(("127.0.0.1", 0), handler_for(role,observe)) for role in ("qwen", "gemma")]
        threads = [threading.Thread(target=server.serve_forever, daemon=True) for server in servers]
        for thread in threads: thread.start()
        try:
            with tempfile.TemporaryDirectory() as raw_root:
                root = Path(raw_root)
                run_path.append(root/"runs"/"integration")
                env = {
                    **os.environ,
                    "COUNCIL_TRAINING_DIR": str(root),
                    "QWEN_GATEWAY": f"http://127.0.0.1:{servers[0].server_port}/v1/chat/completions",
                    "GEMMA_GATEWAY": f"http://127.0.0.1:{servers[1].server_port}/v1/chat/completions",
                }
                subprocess.run(["python3", str(RUNNER), "--cycles", "2", "--run-id", "integration", "--mission", "byte fidelity"], check=True, env=env, capture_output=True, text=True)
                run = root / "runs" / "integration"
                first = json.loads((run / "cycle-01.json").read_text())
                second = json.loads((run / "cycle-02.json").read_text())
                summary = json.loads((run / "summary.json").read_text())
                lessons = (root / "promoted-lessons.jsonl").read_text().splitlines()
                aggregate = json.loads((root / "hour-report.json").read_text())
                self.assertTrue(first["verification"]["passed"])
                self.assertTrue(second["verification"]["passed"])
                self.assertEqual(first["director"]["authority"], "curriculum_only")
                self.assertEqual(first["scenario_index"], 0)
                self.assertEqual(second["scenario_index"], 1)
                self.assertTrue((run / "director-decisions.jsonl").exists())
                self.assertIsNone(first["score_delta"])
                self.assertEqual(second["score_delta"], 0)
                self.assertEqual(summary["scores"], [100, 100])
                self.assertFalse(summary["growth_window"])
                self.assertEqual(len(lessons), 1)
                self.assertEqual(first["memory"]["status"], "provisional")
                self.assertEqual(len(second["memory"]["validated_prior"]), 1)
                self.assertEqual(summary["promoted_lessons"], 1)
                self.assertEqual(summary["provisional_lessons"], 1)
                self.assertFalse(summary["durable"])
                self.assertEqual(aggregate["schema"], "council.arena-hour-report/v3")
                self.assertEqual(aggregate["cycles"], 2)
                self.assertEqual(len(observations),2)
                self.assertTrue(all(row["progress"]["phase"]=="gemma" and row["progress"]["artifact"] and not row["has_summary"] for row in observations))
                progress=json.loads((run/"progress.json").read_text())
                self.assertEqual(progress["status"],"completed")
                self.assertEqual(progress["phase"],"complete")
                self.assertEqual(summary["mission"],"byte fidelity")
        finally:
            for server in servers: server.shutdown(); server.server_close()


if __name__ == "__main__":
    unittest.main()

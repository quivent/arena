import json,os,subprocess,tempfile,threading,unittest
import importlib.util
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path

RUNNER=Path(__file__).parents[1]/"orchestrator"/"discourse_runner.py"
class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        size=int(self.headers.get("content-length","0")); body=json.loads(self.rfile.read(size)); prompt=body["messages"][-1]["content"]
        content='[{"title":"Verifiable agency","question":"What proves an action occurred?","why":"Separates evidence from assertion.","track":"advancement"}]' if "Propose" in prompt else "A bounded discourse artifact."
        payload=json.dumps({"choices":[{"message":{"content":content}}]}).encode();self.send_response(200);self.send_header("content-length",str(len(payload)));self.end_headers();self.wfile.write(payload)
    def log_message(self,*_):pass
class DiscourseRunnerTests(unittest.TestCase):
    def test_roles_alternate_without_changing_solo(self):
        spec=importlib.util.spec_from_file_location("discourse",RUNNER);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        for formation in ("dialectic","parallel","relay","council"):
            for depth,count in module.DEPTH.items():
                self.assertEqual(module.roles_for({**module.DEFAULT,"depth":depth,"formation":formation}),["qwen" if i%2==0 else "gemma" for i in range(count)])
        for role in ("qwen","gemma"):
            self.assertEqual(module.roles_for({**module.DEFAULT,"depth":"deep","models":role,"formation":"solo"}),[role]*5)
        self.assertEqual(module.roles_for({**module.DEFAULT,"depth":"deep","formation":"solo"}),["qwen"]*5)
    def test_generate_then_run_is_durable_and_unverified(self):
        server=ThreadingHTTPServer(("127.0.0.1",0),Handler);threading.Thread(target=server.serve_forever,daemon=True).start()
        try:
            with tempfile.TemporaryDirectory() as raw:
                root=Path(raw); endpoint=f"http://127.0.0.1:{server.server_port}/v1/chat/completions";env={**os.environ,"ARENA_DATA_DIR":raw,"QWEN_GATEWAY":endpoint,"GEMMA_GATEWAY":endpoint}
                subprocess.run(["python3",str(RUNNER),"--action","generate"],env=env,check=True)
                subprocess.run(["python3",str(RUNNER),"--action","run-next"],env=env,check=True)
                queue=json.loads((root/"hive"/"discourse"/"queue.json").read_text());self.assertEqual(queue[0]["status"],"completed");self.assertEqual(queue[0]["track"],"advancement");self.assertFalse(queue[0]["content_verified"]);self.assertEqual(queue[0]["steps"],3)
                receipts=(root/"hive"/"discourse"/"runs"/queue[0]["id"]/"receipts.jsonl").read_text().splitlines();self.assertEqual(len(receipts),3);first=json.loads(receipts[0]);self.assertEqual(first["previous_hash"],"0"*64);self.assertEqual(first["agentic"],"off")
        finally:server.shutdown();server.server_close()
if __name__=="__main__":unittest.main()

import importlib.util
from pathlib import Path
import unittest
import json, threading, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

MODULE_PATH = Path(__file__).parents[1] / "local" / "gateway.py"
SPEC = importlib.util.spec_from_file_location("local_gateway", MODULE_PATH)
GATEWAY = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(GATEWAY)

class LocalGatewayTests(unittest.TestCase):
    def stream_tool_case(self, command, director=False):
        received=[]; events=[]
        class Upstream(BaseHTTPRequestHandler):
            def do_POST(self):
                body=json.loads(self.rfile.read(int(self.headers["content-length"])));received.append(body)
                if body.get("stream"):
                    self.send_response(200);self.send_header("content-type","text/event-stream");self.end_headers()
                    if any(message["role"]=="tool" for message in body["messages"]):
                        frames=[{"choices":[{"delta":{"content":"Verified result"}}]},{"choices":[{"delta":{},"finish_reason":"stop"}]}]
                    else:
                        args=json.dumps({"cmd":command});middle=len(args)//2
                        frames=[{"choices":[{"delta":{"tool_calls":[{"index":0,"id":"call_1","function":{"name":"shell","arguments":args[:middle]}}]}}]}, {"choices":[{"delta":{"tool_calls":[{"index":0,"function":{"arguments":args[middle:]}}]},"finish_reason":"tool_calls"}]}]
                    for frame in frames:self.wfile.write(("data: "+json.dumps(frame)+"\r\n\r\n").encode());self.wfile.flush()
                    self.wfile.write(b"data: [DONE]\r\n\r\n")
                else:
                    self.send_response(200);self.send_header("content-type","application/json");self.end_headers()
                    self.wfile.write(json.dumps({"choices":[{"message":{"tool_calls":[{"id":"call_1","function":{"name":"shell","arguments":json.dumps({"cmd":command})}}]}}]}).encode())
            def log_message(self,*_):pass
        upstream=ThreadingHTTPServer(("127.0.0.1",0),Upstream)
        gateway=ThreadingHTTPServer(("127.0.0.1",0),GATEWAY.make_handler("qwen",f"http://127.0.0.1:{upstream.server_port}","test","director-test"))
        for server in (upstream,gateway):threading.Thread(target=server.serve_forever,daemon=True).start()
        try:
            headers={"content-type":"application/json"}
            if director:headers["X-Arena-Director-Token"]="director-test"
            req=urllib.request.Request(f"http://127.0.0.1:{gateway.server_port}/v1/chat/completions",data=json.dumps({"stream":True,"messages":[{"role":"user","content":"fixture"}]}).encode(),headers=headers)
            with patch.object(GATEWAY,"execute_tool",return_value="observed fixture") as execute:
                with urllib.request.urlopen(req,timeout=5) as response:
                    events=[json.loads(line[6:]) for line in response.read().decode().splitlines() if line.startswith("data: ")]
                count=execute.call_count
            return events,count,received
        finally:
            for server in (gateway,upstream):server.shutdown();server.server_close()

    def test_split_tool_arguments_execute_once_after_validation(self):
        events,count,_=self.stream_tool_case("printf 'arena.local\\n' | shasum -a 256")
        self.assertEqual(count,1);self.assertEqual(events[-1]["type"],"done")
        self.assertEqual([event["content"] for event in events if event["type"]=="delta"],["Verified result"])
        self.assertTrue(any(event.get("stage")=="tool_result" for event in events))

    def test_split_refused_command_never_executes_or_announces_tool(self):
        events,count,_=self.stream_tool_case("printf 'arena.local\\n' | shasum -a 256; uname -a")
        self.assertEqual(count,0);self.assertEqual(events[-1]["type"],"error")
        self.assertFalse(any(event.get("stage")=="tool" for event in events))

    def test_director_stream_denies_calls_and_never_requests_upstream_stream(self):
        events,count,received=self.stream_tool_case("printf 'arena.local\\n' | shasum -a 256",True)
        self.assertEqual(count,0);self.assertEqual(events[-1]["type"],"error")
        self.assertEqual(received[0]["tools"],[]);self.assertFalse(received[0]["stream"])
        self.assertFalse(any(event.get("stage")=="tool" for event in events))

    def test_stream_requires_terminal_marker(self):
        with self.assertRaises(ValueError):GATEWAY.collect_stream([b'data: {"choices":[{"delta":{"content":"partial"}}]}\n',b'\n'],lambda _:None)

    def test_director_denies_reassembled_call(self):
        lines=["data: "+json.dumps({"choices":[{"delta":{"tool_calls":[{"index":0,"function":{"name":"shell","arguments":fragment}}]},**({"finish_reason":"tool_calls"} if i==1 else {})}]})+"\n\n" for i,fragment in enumerate(['{"cmd":','"refused"}'])]
        result=GATEWAY.collect_stream("".join(lines).splitlines()+["data: [DONE]", ""],lambda _:None)
        with self.assertRaises(ValueError):GATEWAY.validated_call(result["choices"][0]["message"],set(),True)

    def test_json_escaped_newline_maps_to_exact_allowlisted_command(self):
        proposed = "printf 'arena.local\\n' | shasum -a 256"
        canonical = GATEWAY.canonicalize_command(proposed)
        self.assertIn(canonical, GATEWAY.ALLOWED_COMMANDS)

    def test_non_allowlisted_command_remains_refused(self):
        self.assertNotIn(GATEWAY.canonicalize_command("uname -a"), GATEWAY.ALLOWED_COMMANDS)

    def test_director_never_receives_execution_tools(self):
        self.assertEqual(GATEWAY.tools_for_request("qwen", True), [])
        self.assertIn(GATEWAY.SHELL_TOOL, GATEWAY.tools_for_request("qwen", False))
        self.assertNotIn(GATEWAY.SHELL_TOOL, GATEWAY.tools_for_request("gemma", False))
        self.assertEqual([tool["function"]["name"] for tool in GATEWAY.tools_for_request("gemma", False)], ["council_report", "sha256_evidence"])
        self.assertTrue(GATEWAY.is_director_request({"X-Arena-Director-Token":"secret"},"secret"))
        self.assertFalse(GATEWAY.is_director_request({"X-Arena-Director-Token":"wrong"},"secret"))
        self.assertFalse(GATEWAY.is_director_request({"X-Arena-Director-Token":""},""))
        self.assertFalse(GATEWAY.is_director_request({"X-Arena-Director-Token":"much-longer-wrong-token"},"x"))
        self.assertFalse(GATEWAY.director_response_is_safe({"tool_calls":[{"function":{"name":"shell"}}]}))

    def test_governor_evidence_hash_is_bounded_and_exact(self):
        result = __import__("json").loads(GATEWAY.execute_tool("sha256_evidence", {"text":"arena"}))
        self.assertEqual(result["utf8_bytes"], 5)
        self.assertEqual(len(result["sha256"]), 64)
        with self.assertRaises(ValueError): GATEWAY.execute_tool("sha256_evidence", {"text":"x"*20_001})

if __name__ == "__main__":
    unittest.main()

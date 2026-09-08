#!/usr/bin/env python3
"""Local-only deterministic gateway pair for Studio integration checks."""
import argparse, hashlib, json, signal, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

def handler_for(role):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            payload=json.dumps({"data":[{"id":"governor"}]}).encode()
            self.send_response(200); self.send_header("content-type","application/json"); self.send_header("content-length",str(len(payload))); self.end_headers(); self.wfile.write(payload)
        def do_POST(self):
            size=int(self.headers.get("content-length","0")); request=json.loads(self.rfile.read(size)); prompt=request["messages"][-1]["content"]
            service="hive-evolution-studio.service"; digest=hashlib.sha256((service+"\n").encode()).hexdigest()
            if role=="qwen" and "CYCLE 1" in prompt: content=f"ARTIFACT:\n{service}\n{digest}\nOBSERVED EVIDENCE: exact literals."
            elif role=="qwen": content="ARTIFACT:\ncaddy.service\nhive-evolution-studio.service\ngemstone-qwen-agentic-gateway-8001.service\nOBSERVED EVIDENCE: exact rows."
            else: content='Verified literal evidence. {"score":100,"correctness":100,"transfer":100,"self_repair":100,"evidence_quality":100,"metric_evidence":"Required literals present.","lesson":"Preserve exact bytes.","next_mutation":"Change scenario.","status":"CONTINUE"}'
            payload=json.dumps({"choices":[{"message":{"content":content}}]}).encode()
            self.send_response(200); self.send_header("content-type","application/json"); self.send_header("content-length",str(len(payload))); self.end_headers(); self.wfile.write(payload)
        def log_message(self,*_args): pass
    return Handler

ap=argparse.ArgumentParser(); ap.add_argument("--gemma-port",type=int,required=True); ap.add_argument("--qwen-port",type=int,required=True); args=ap.parse_args()
servers=[ThreadingHTTPServer(("127.0.0.1",args.gemma_port),handler_for("gemma")),ThreadingHTTPServer(("127.0.0.1",args.qwen_port),handler_for("qwen"))]
for server in servers: threading.Thread(target=server.serve_forever,daemon=True).start()
signal.pause()

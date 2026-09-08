#!/usr/bin/env python3
"""Loopback-only, allowlisted tool gateway for local Arena models."""
import argparse, json, subprocess, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ALLOWED_COMMANDS = {
    "printf 'hive-evolution-studio.service\n' | sha256sum",
    "printf 'caddy.service\nhive-evolution-studio.service\ngemstone-qwen-agentic-gateway-8001.service\n'",
    "for u in caddy.service hive-evolution-studio.service; do printf '%s=' \"$u\"; systemctl is-active \"$u\"; done",
    "printf 'alpha.service=activating\nbeta.service=active\ngamma.service=deactivating\n'",
    "printf '{\"service\":\"hive-evolution-studio.service\",\"state\":\"active\",\"samples\":1}\n'",
    "systemctl is-active hive-evolution-studio.service; printf 'name=hive-evolution-studio.service\n'",
    "printf 'arena.local\n' | shasum -a 256",
    "printf 'gemma=8000\nqwen=8001\nweb=3460\n'",
    "for p in 8000 8001; do nc -z 127.0.0.1 $p && printf 'port_%s=reachable\n' $p; done",
    "printf 'alpha=starting\nbeta=ready\ngamma=stopping\n'",
    "printf '{\"profile\":\"local\",\"state\":\"ready\",\"samples\":1}\n'",
    "curl -fsS http://127.0.0.1:8000/health; printf '\nname=arena.local\n'",
}
SHELL_TOOL = {"type":"function","function":{"name":"shell","description":"Run the one exact bounded verification command specified by the exercise.","parameters":{"type":"object","properties":{"cmd":{"type":"string"}},"required":["cmd"],"additionalProperties":False}}}

def upstream(url, body, model):
    body={**body,"model":model,"stream":False,"chat_template_kwargs":{"enable_thinking":False}}
    request=urllib.request.Request(url,data=json.dumps(body).encode(),headers={"content-type":"application/json"})
    with urllib.request.urlopen(request,timeout=240) as response: return json.load(response)

def make_handler(role, upstream_url, model):
    class Handler(BaseHTTPRequestHandler):
        def send_json(self,status,payload):
            encoded=json.dumps(payload).encode(); self.send_response(status); self.send_header("content-type","application/json"); self.send_header("content-length",str(len(encoded))); self.end_headers(); self.wfile.write(encoded)
        def do_GET(self):
            if self.path in ("/health","/v1/models"): self.send_json(200,{"object":"list","data":[{"id":"governor","role":role}]}); return
            self.send_json(404,{"error":"not found"})
        def do_POST(self):
            if self.path!="/v1/chat/completions": self.send_json(404,{"error":"not found"}); return
            try:
                size=int(self.headers.get("content-length","0"))
                if size<2 or size>250_000: raise ValueError("request size refused")
                body=json.loads(self.rfile.read(size)); body["tools"]=[SHELL_TOOL] if role=="qwen" else body.get("tools",[])
                first=upstream(upstream_url,body,model)
                message=first.get("choices",[{}])[0].get("message",{})
                calls=message.get("tool_calls") or []
                if role!="qwen" or not calls: self.send_json(200,first); return
                if len(calls)!=1: raise ValueError("exactly one tool call is allowed")
                call=calls[0]; function=call.get("function",{})
                arguments=function.get("arguments",{})
                if isinstance(arguments,str): arguments=json.loads(arguments)
                command=arguments.get("cmd") if isinstance(arguments,dict) else None
                if function.get("name")!="shell" or command not in ALLOWED_COMMANDS: raise ValueError("tool call is outside the exercise allowlist")
                completed=subprocess.run(["/bin/zsh","-lc",command],text=True,capture_output=True,timeout=10,check=False)
                tool_output=(completed.stdout+completed.stderr)[:20_000]
                messages=list(body.get("messages",[]))+[message,{"role":"tool","tool_call_id":call.get("id","shell"),"name":"shell","content":tool_output}]
                self.send_json(200,upstream(upstream_url,{**body,"messages":messages},model))
            except Exception as error: self.send_json(502,{"error":str(error)[:500]})
        def log_message(self,*_args): pass
    return Handler

def main():
    parser=argparse.ArgumentParser(); parser.add_argument("--role",choices=("gemma","qwen"),required=True); parser.add_argument("--model",required=True); parser.add_argument("--upstream",required=True); parser.add_argument("--port",type=int,required=True); args=parser.parse_args()
    ThreadingHTTPServer(("127.0.0.1",args.port),make_handler(args.role,args.upstream,args.model)).serve_forever()

if __name__=="__main__": main()

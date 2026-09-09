#!/usr/bin/env python3
"""Loopback-only, allowlisted tool gateway for local Arena models."""
import argparse, hashlib, hmac, json, os, subprocess, threading, urllib.request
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

def canonicalize_command(command):
    return command.replace("\\n","\n") if isinstance(command,str) else command

def is_director_request(headers, expected_token):
    supplied=headers.get("X-Arena-Director-Token","")
    if not expected_token or not supplied: return False
    left=hashlib.sha256(supplied.encode()).digest(); right=hashlib.sha256(expected_token.encode()).digest()
    return hmac.compare_digest(left,right)

def tools_for_request(role, director_identity=False, agentic=True):
    """Tool denial is credential-bound, never inferred from a model name."""
    return [] if director_identity or not agentic else ([SHELL_TOOL] if role=="qwen" else [])

def director_response_is_safe(message):
    return not (message.get("tool_calls") or message.get("function_call"))

def upstream(url, body, model):
    body={**body,"model":model,"stream":False,"enable_thinking":False,"chat_template_kwargs":{"enable_thinking":False}}
    request=urllib.request.Request(url,data=json.dumps(body).encode(),headers={"content-type":"application/json"})
    with urllib.request.urlopen(request,timeout=240) as response: return json.load(response)

def make_handler(role, upstream_url, model, director_token=""):
    request_lock=threading.Lock()
    class Handler(BaseHTTPRequestHandler):
        def send_json(self,status,payload):
            encoded=json.dumps(payload).encode(); self.send_response(status); self.send_header("content-type","application/json"); self.send_header("content-length",str(len(encoded))); self.end_headers(); self.wfile.write(encoded)
        def do_GET(self):
            if self.path in ("/health","/v1/models"): self.send_json(200,{"object":"list","data":[{"id":"governor","role":role,"agentic_toggle":True,"tools":["allowlisted_shell"] if role=="qwen" else []}]}); return
            self.send_json(404,{"error":"not found"})
        def do_POST(self):
            if self.path!="/v1/chat/completions": self.send_json(404,{"error":"not found"}); return
            acquired=False
            try:
                acquired=request_lock.acquire(blocking=False)
                if not acquired:
                    self.send_json(429,{"error":"this model already has an active request"}); return
                size=int(self.headers.get("content-length","0"))
                if size<2 or size>250_000: raise ValueError("request size refused")
                body=json.loads(self.rfile.read(size)); director_identity=is_director_request(self.headers,director_token); agentic=body.pop("arena_agentic",True) is True
                body["tools"]=tools_for_request(role,director_identity,agentic) if role=="qwen" else []
                first=upstream(upstream_url,body,model)
                message=first.get("choices",[{}])[0].get("message",{})
                calls=message.get("tool_calls") or []
                if director_identity and not director_response_is_safe(message): raise ValueError("Director response attempted a tool call")
                if role!="qwen" or not calls: self.send_json(200,first); return
                if len(calls)!=1: raise ValueError("exactly one tool call is allowed")
                call=calls[0]; function=call.get("function",{})
                arguments=function.get("arguments",{})
                if isinstance(arguments,str): arguments=json.loads(arguments)
                command=arguments.get("cmd") if isinstance(arguments,dict) else None
                canonical=canonicalize_command(command)
                if function.get("name")!="shell" or canonical not in ALLOWED_COMMANDS: raise ValueError("tool call is outside the exercise allowlist")
                completed=subprocess.run(["/bin/zsh","-lc",canonical],text=True,capture_output=True,timeout=10,check=False)
                tool_output=(completed.stdout+completed.stderr)[:20_000]
                messages=list(body.get("messages",[]))+[message,{"role":"tool","tool_call_id":call.get("id","shell"),"name":"shell","content":tool_output}]
                followup={**body,"messages":messages}
                followup.pop("tools",None); followup.pop("tool_choice",None)
                final=upstream(upstream_url,followup,model)
                content=final.get("choices",[{}])[0].get("message",{}).get("content")
                if not isinstance(content,str) or not content.strip(): raise ValueError("model returned no final artifact after the tool result")
                self.send_json(200,final)
            except Exception as error: self.send_json(502,{"error":str(error)[:500]})
            finally:
                if acquired: request_lock.release()
        def log_message(self,*_args): pass
    return Handler

def main():
    parser=argparse.ArgumentParser(); parser.add_argument("--role",choices=("gemma","qwen"),required=True); parser.add_argument("--model",required=True); parser.add_argument("--upstream",required=True); parser.add_argument("--port",type=int,required=True); args=parser.parse_args()
    ThreadingHTTPServer(("127.0.0.1",args.port),make_handler(args.role,args.upstream,args.model,os.environ.get("ARENA_DIRECTOR_TOKEN",""))).serve_forever()

if __name__=="__main__": main()

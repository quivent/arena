#!/usr/bin/env python3
"""Loopback-only, allowlisted tool gateway for local Arena models."""
import argparse, hashlib, hmac, json, os, subprocess, threading, urllib.request
from pathlib import Path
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
COUNCIL_REPORT_TOOL = {"type":"function","function":{"name":"council_report","description":"Read the current evidence-backed Arena Council training report. This is read-only and never exposes credentials.","parameters":{"type":"object","properties":{},"additionalProperties":False}}}
SHA256_TOOL = {"type":"function","function":{"name":"sha256_evidence","description":"Compute the SHA-256 digest of bounded evidence text so a claim can cite exact bytes.","parameters":{"type":"object","properties":{"text":{"type":"string","maxLength":20000}},"required":["text"],"additionalProperties":False}}}
READ_ONLY_TOOLS = [COUNCIL_REPORT_TOOL, SHA256_TOOL]

def canonicalize_command(command):
    return command.replace("\\n","\n") if isinstance(command,str) else command

def is_director_request(headers, expected_token):
    supplied=headers.get("X-Arena-Director-Token","")
    if not expected_token or not supplied: return False
    left=hashlib.sha256(supplied.encode()).digest(); right=hashlib.sha256(expected_token.encode()).digest()
    return hmac.compare_digest(left,right)

def tools_for_request(role, director_identity=False, agentic=True):
    """Tool denial is credential-bound, never inferred from a model name."""
    if director_identity or not agentic: return []
    return [*READ_ONLY_TOOLS, *([SHELL_TOOL] if role=="qwen" else [])]

def execute_tool(name, arguments):
    if name=="sha256_evidence":
        text=arguments.get("text") if isinstance(arguments,dict) else None
        if not isinstance(text,str) or len(text)>20_000: raise ValueError("sha256_evidence requires at most 20000 characters")
        return json.dumps({"sha256":hashlib.sha256(text.encode()).hexdigest(),"utf8_bytes":len(text.encode())})
    if name=="council_report":
        root=Path(os.environ.get("COUNCIL_TRAINING_DIR",Path.home()/".council"/"arena")).expanduser().resolve()
        report=(root/"hour-report.md").resolve()
        if report.parent!=root or not report.is_file(): raise ValueError("Council report is unavailable")
        return report.read_text(errors="replace")[:20_000]
    if name=="shell":
        command=arguments.get("cmd") if isinstance(arguments,dict) else None; canonical=canonicalize_command(command)
        if canonical not in ALLOWED_COMMANDS: raise ValueError("tool call is outside the exercise allowlist")
        completed=subprocess.run(["/bin/zsh","-lc",canonical],text=True,capture_output=True,timeout=10,check=False)
        return (completed.stdout+completed.stderr)[:20_000]
    raise ValueError("unknown tool")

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
            if self.path in ("/health","/v1/models"): self.send_json(200,{"object":"list","data":[{"id":"governor","role":role,"agentic_toggle":True,"tools":[tool["function"]["name"] for tool in tools_for_request(role)]}]}); return
            self.send_json(404,{"error":"not found"})
        def do_POST(self):
            if self.path!="/v1/chat/completions": self.send_json(404,{"error":"not found"}); return
            acquired=False
            try:
                acquired=request_lock.acquire(timeout=90)
                if not acquired:
                    self.send_json(503,{"error":"model queue wait exceeded 90 seconds"}); return
                size=int(self.headers.get("content-length","0"))
                if size<2 or size>250_000: raise ValueError("request size refused")
                body=json.loads(self.rfile.read(size)); director_identity=is_director_request(self.headers,director_token); agentic=body.pop("arena_agentic",True) is True
                body["tools"]=tools_for_request(role,director_identity,agentic) if role=="qwen" else []
                first=upstream(upstream_url,body,model)
                message=first.get("choices",[{}])[0].get("message",{})
                calls=message.get("tool_calls") or []
                if director_identity and not director_response_is_safe(message): raise ValueError("Director response attempted a tool call")
                if not calls: self.send_json(200,first); return
                if len(calls)!=1: raise ValueError("exactly one tool call is allowed")
                call=calls[0]; function=call.get("function",{})
                arguments=function.get("arguments",{})
                if isinstance(arguments,str): arguments=json.loads(arguments)
                name=function.get("name"); allowed={tool["function"]["name"] for tool in tools_for_request(role,director_identity,agentic)}
                if name not in allowed: raise ValueError("tool call is not available to this role")
                tool_output=execute_tool(name,arguments)
                messages=list(body.get("messages",[]))+[message,{"role":"tool","tool_call_id":call.get("id",name),"name":name,"content":tool_output}]
                followup={**body,"messages":messages}
                followup.pop("tools",None); followup.pop("tool_choice",None)
                final=upstream(upstream_url,followup,model)
                content=final.get("choices",[{}])[0].get("message",{}).get("content")
                if not isinstance(content,str) or not content.strip(): raise ValueError("model returned no final artifact after the tool result")
                final["governor"]={"agentic":True,"tool":name,"evidence_bytes":len(tool_output.encode())}
                self.send_json(200,final)
            except Exception as error: self.send_json(502,{"error":str(error)[:500]})
            finally:
                if acquired: request_lock.release()
        def log_message(self,*_args): pass
    return Handler

def main():
    parser=argparse.ArgumentParser(); parser.add_argument("--role",choices=("gemma","qwen"),required=True); parser.add_argument("--model",required=True); parser.add_argument("--upstream",required=True); parser.add_argument("--port",type=int,required=True); parser.add_argument("--director-token-file"); args=parser.parse_args()
    director_token=os.environ.get("ARENA_DIRECTOR_TOKEN","")
    if args.director_token_file and not director_token: director_token=Path(args.director_token_file).expanduser().read_text().strip()
    ThreadingHTTPServer(("127.0.0.1",args.port),make_handler(args.role,args.upstream,args.model,director_token)).serve_forever()

if __name__=="__main__": main()

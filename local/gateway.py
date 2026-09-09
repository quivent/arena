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

def streamed_upstream(url, body, model, emit):
    payload={**body,"model":model,"stream":True,"enable_thinking":False,"chat_template_kwargs":{"enable_thinking":False}}
    request=urllib.request.Request(url,data=json.dumps(payload).encode(),headers={"content-type":"application/json"})
    with urllib.request.urlopen(request,timeout=240) as response:
        if "text/event-stream" not in response.headers.get("content-type",""):
            result=json.load(response)
            content=result.get("choices",[{}])[0].get("message",{}).get("content")
            if content:emit({"type":"delta","content":content})
            return result
        return collect_stream(response,emit)

def collect_stream(lines, emit):
    """Read SSE lines; tool fragments are inert until the completed message is validated."""
    content=[]; calls={}; data=[]; finished=False; ended=False; legacy=False
    def consume(raw):
        nonlocal finished,ended,legacy
        if raw=="[DONE]":ended=True;return
        event=json.loads(raw)
        if event.get("error"):raise ValueError("upstream stream failed")
        for choice in event.get("choices",[]):
            if choice.get("index",0)!=0:continue
            delta=choice.get("delta",{})
            if delta.get("function_call"):legacy=True
            text=delta.get("content")
            if text:content.append(text);emit({"type":"delta","content":text})
            for fragment in delta.get("tool_calls") or []:
                index=fragment.get("index",0)
                call=calls.setdefault(index,{"id":"","type":"function","function":{"name":"","arguments":""}})
                call["id"]+=fragment.get("id","")
                for key in ("name","arguments"):call["function"][key]+=fragment.get("function",{}).get(key,"")
            if choice.get("finish_reason") in ("stop","tool_calls"):finished=True
            elif choice.get("finish_reason"):raise ValueError("upstream response was truncated")
    for raw in lines:
        line=raw.decode("utf-8").rstrip("\r\n") if isinstance(raw,bytes) else raw.rstrip("\r\n")
        if line.startswith("data:"):data.append(line[5:].lstrip(" "))
        elif not line and data:
            consume("\n".join(data));data=[]
            if ended:break
    if data:consume("\n".join(data))
    if not ended or not finished:raise ValueError("upstream stream ended before completion")
    message={"role":"assistant","content":"".join(content)}
    if calls:message["tool_calls"]=[calls[key] for key in sorted(calls)]
    if legacy:message["function_call"]={"refused":True}
    return {"choices":[{"message":message}]}

def validated_call(message, allowed, director_identity=False):
    if message.get("function_call"):raise ValueError("legacy function calls are refused")
    calls=message.get("tool_calls") or []
    if director_identity and calls:raise ValueError("Director response attempted a tool call")
    if not calls:return None
    if len(calls)!=1:raise ValueError("exactly one tool call is allowed")
    call=calls[0];function=call.get("function",{});name=function.get("name")
    if name not in allowed:raise ValueError("tool call is not available to this role")
    arguments=function.get("arguments",{})
    if isinstance(arguments,str):arguments=json.loads(arguments)
    if not isinstance(arguments,dict):raise ValueError("tool arguments must be an object")
    if name=="shell" and (set(arguments)!={"cmd"} or canonicalize_command(arguments.get("cmd")) not in ALLOWED_COMMANDS):raise ValueError("tool call is outside the exercise allowlist")
    if name=="sha256_evidence" and (set(arguments)!={"text"} or not isinstance(arguments["text"],str) or len(arguments["text"])>20000):raise ValueError("invalid evidence text")
    if name=="council_report" and arguments:raise ValueError("council_report takes no arguments")
    return call,name,arguments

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
            acquired=False; streaming=False
            def emit(event):
                self.wfile.write(("data: "+json.dumps(event)+"\n\n").encode());self.wfile.flush()
            try:
                size=int(self.headers.get("content-length","0"))
                if size<2 or size>250_000: raise ValueError("request size refused")
                body=json.loads(self.rfile.read(size)); director_identity=is_director_request(self.headers,director_token); agentic=body.pop("arena_agentic",True) is True
                streaming=body.get("stream") is True
                if streaming:
                    self.send_response(200);self.send_header("content-type","text/event-stream");self.send_header("cache-control","no-cache");self.send_header("connection","close");self.end_headers();self.close_connection=True
                    emit({"type":"activity","stage":"queued","label":role+" waiting for model capacity"})
                acquired=request_lock.acquire(timeout=90)
                if not acquired:
                    if streaming:raise ValueError("model queue wait exceeded 90 seconds")
                    self.send_json(503,{"error":"model queue wait exceeded 90 seconds"}); return
                body["tools"]=tools_for_request(role,director_identity,agentic) if role=="qwen" else []
                if streaming:emit({"type":"activity","stage":"inference","label":role+" model request started"})
                first=streamed_upstream(upstream_url,body,model,emit) if streaming and not director_identity else upstream(upstream_url,body,model)
                message=first.get("choices",[{}])[0].get("message",{})
                allowed={tool["function"]["name"] for tool in body["tools"]}
                validated=validated_call(message,allowed,director_identity)
                if not validated:
                    if streaming:
                        if director_identity:emit({"type":"delta","content":message.get("content","")})
                        emit({"type":"done"})
                    else:self.send_json(200,first)
                    return
                call,name,arguments=validated
                if streaming:emit({"type":"activity","stage":"tool","label":"Running validated tool: "+name})
                tool_output=execute_tool(name,arguments)
                if streaming:emit({"type":"activity","stage":"tool_result","label":name+" returned "+str(len(tool_output.encode()))+" evidence bytes"})
                messages=list(body.get("messages",[]))+[message,{"role":"tool","tool_call_id":call.get("id",name),"name":name,"content":tool_output}]
                followup={**body,"messages":messages}
                followup.pop("tools",None); followup.pop("tool_choice",None)
                final=streamed_upstream(upstream_url,followup,model,emit) if streaming else upstream(upstream_url,followup,model)
                final_message=final.get("choices",[{}])[0].get("message",{})
                validated_call(final_message,set(),director_identity)
                content=final_message.get("content")
                if not isinstance(content,str) or not content.strip(): raise ValueError("model returned no final artifact after the tool result")
                final["governor"]={"agentic":True,"tool":name,"evidence_bytes":len(tool_output.encode())}
                if streaming:emit({"type":"done","governor":final["governor"]})
                else:self.send_json(200,final)
            except (BrokenPipeError,ConnectionResetError):pass
            except Exception as error:
                if streaming:
                    try:emit({"type":"error","message":str(error)[:500]})
                    except (BrokenPipeError,ConnectionResetError):pass
                else:self.send_json(502,{"error":str(error)[:500]})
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

#!/usr/bin/env python3
"""Launch a complete Mac-native Arena stack on Apple silicon."""
import os, platform, secrets, signal, subprocess, sys, time, urllib.request
from pathlib import Path

ROOT=Path(__file__).parents[1]; STATE=Path.home()/".council"/"arena"; LOGS=STATE/"logs"
QWEN=os.environ.get("ARENA_QWEN_MODEL","mlx-community/Qwen3.8-27B-4bit")
GEMMA=os.environ.get("ARENA_GEMMA_MODEL","goodolclint/gemma-4-31B-it-qat-q4_0-mlx")
PORT=os.environ.get("ARENA_PORT","3460")

def require_machine():
    if platform.system()!="Darwin" or platform.machine()!="arm64": raise SystemExit("make local requires an Apple-silicon Mac")
    memory=int(subprocess.check_output(["sysctl","-n","hw.memsize"],text=True).strip())
    if memory < 96*1024**3: raise SystemExit(f"local dual-model profile requires at least 96 GiB RAM; detected {memory/1024**3:.0f} GiB")

def wait(url,process,minutes=45):
    deadline=time.monotonic()+minutes*60
    while time.monotonic()<deadline:
        if process.poll() is not None: raise SystemExit(f"service exited early; inspect {LOGS}")
        try:
            with urllib.request.urlopen(url,timeout=2) as response:
                if response.status==200: return
        except Exception: time.sleep(2)
    raise SystemExit(f"timed out waiting for {url}")

def start(command,name,env=None):
    log=(LOGS/f"{name}.log").open("a",encoding="utf-8")
    return subprocess.Popen(command,cwd=ROOT,env=env or os.environ.copy(),stdout=log,stderr=subprocess.STDOUT)

def main():
    require_machine(); STATE.mkdir(parents=True,exist_ok=True); LOGS.mkdir(parents=True,exist_ok=True)
    token_path=STATE/"operator-token"; token=token_path.read_text().strip() if token_path.exists() else secrets.token_urlsafe(32)
    if not token_path.exists(): token_path.write_text(token+"\n"); token_path.chmod(0o600)
    gemma_server=str(ROOT/".arena-local-gemma"/"bin"/"mlx_lm.server")
    qwen_server=str(ROOT/".arena-local-qwen"/"bin"/"mlx_vlm.server")
    gateway_python=sys.executable
    gemma_args=["--host","127.0.0.1","--max-tokens","2400","--prompt-cache-size","2","--prompt-cache-bytes","4GB","--decode-concurrency","1","--prompt-concurrency","1","--chat-template-args",'{"enable_thinking":false}']
    processes=[]
    try:
        processes.append(start([gemma_server,"--model",GEMMA,"--port","8100",*gemma_args],"gemma-model"))
        processes.append(start([qwen_server,"--model",QWEN,"--host","127.0.0.1","--port","8101"],"qwen-model"))
        print("Arena local: loading Gemma and Qwen (first run downloads resumably through the Hugging Face cache)…",flush=True)
        wait("http://127.0.0.1:8100/health",processes[0]); wait("http://127.0.0.1:8101/health",processes[1])
        processes.append(start([gateway_python,str(ROOT/"local"/"gateway.py"),"--role","gemma","--model",GEMMA,"--upstream","http://127.0.0.1:8100/v1/chat/completions","--port","8000"],"gemma-gateway"))
        processes.append(start([gateway_python,str(ROOT/"local"/"gateway.py"),"--role","qwen","--model",QWEN,"--upstream","http://127.0.0.1:8101/v1/chat/completions","--port","8001"],"qwen-gateway"))
        wait("http://127.0.0.1:8000/health",processes[2],1); wait("http://127.0.0.1:8001/health",processes[3],1)
        env={**os.environ,"ARENA_PROFILE":"local","COUNCIL_TRAINING_DIR":str(STATE),"HIVE_STUDIO_TOKEN":token,"GEMMA_GATEWAY":"http://127.0.0.1:8000/v1/chat/completions","QWEN_GATEWAY":"http://127.0.0.1:8001/v1/chat/completions","GEMMA_HEALTH_URL":"http://127.0.0.1:8000/v1/models","QWEN_HEALTH_URL":"http://127.0.0.1:8001/v1/models"}
        replica=os.environ.get("ARENA_REPLICA_DIR");
        if replica: env["ARENA_REPLICA_DIR"]=replica
        processes.append(start(["npm","run","dev","--","--hostname","127.0.0.1","--port",PORT],"web",env))
        wait(f"http://127.0.0.1:{PORT}/api/health",processes[4],2)
        print(f"Arena → http://127.0.0.1:{PORT}\nOperator key → {token}\nLogs → {LOGS}\nPress Ctrl-C to stop all five local services.",flush=True)
        signal.pause()
    except KeyboardInterrupt: pass
    finally:
        for process in reversed(processes):
            if process.poll() is None: process.terminate()
        for process in reversed(processes):
            try: process.wait(timeout=10)
            except subprocess.TimeoutExpired: process.kill()

if __name__=="__main__": main()

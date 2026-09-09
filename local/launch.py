#!/usr/bin/env python3
"""Launch a complete Mac-native Arena stack on Apple silicon."""
import os, platform, secrets, signal, subprocess, sys, time, urllib.request
from pathlib import Path

ROOT=Path(__file__).parents[1]; STATE=Path.home()/".council"/"arena"; ARENA_STATE=Path.home()/".arena"; LOGS=ARENA_STATE/"logs"
QWEN=os.environ.get("ARENA_QWEN_MODEL","mlx-community/Qwen3.8-27B-4bit")
GEMMA=os.environ.get("ARENA_GEMMA_MODEL","mlx-community/gemma-4-31B-it-qat-OptiQ-4bit")
QWEN_DRAFT=os.environ.get("ARENA_QWEN_DRAFT_MODEL","mlx-community/Qwen3.8-27B-MTP-4bit")
GEMMA_DRAFT=os.environ.get("ARENA_GEMMA_DRAFT_MODEL","google/gemma-4-31B-it-qat-q4_0-unquantized-assistant")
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

def load_or_create_secret(path):
    try: return path.read_text().strip()
    except FileNotFoundError:
        value=secrets.token_urlsafe(32); descriptor=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(descriptor,"w") as handle: handle.write(value+"\n")
        return value

def main():
    require_machine(); STATE.mkdir(parents=True,exist_ok=True); ARENA_STATE.mkdir(parents=True,exist_ok=True); LOGS.mkdir(parents=True,exist_ok=True)
    state_link=ROOT/".arena-state"
    if not state_link.exists(): state_link.symlink_to(STATE,target_is_directory=True)
    control=ARENA_STATE/"control"; control.mkdir(mode=0o700,parents=True,exist_ok=True)
    token_path=control/"operator-token"; token=load_or_create_secret(token_path)
    director_token_path=control/"director-token"; director_token=load_or_create_secret(director_token_path)
    if not token or not director_token: raise SystemExit("Arena token file is empty; refusing to start")
    dev_vars=ROOT/".dev.vars"
    dev_vars.write_text(f'HIVE_STUDIO_TOKEN="{token}"\nARENA_DATA_DIR="{ARENA_STATE}"\nCOUNCIL_TRAINING_DIR="{STATE}"\nSTUDIO_DIRECT_CHAT_ENABLED="1"\n')
    dev_vars.chmod(0o600)
    gemma_server=str(ROOT/".arena-local-gemma"/"bin"/"optiq")
    qwen_server=str(ROOT/".arena-local-qwen"/"bin"/"mlx_vlm.server")
    gateway_python=sys.executable
    common=["--host","127.0.0.1","--max-tokens","2400"]
    processes=[]
    try:
        processes.append(start([gemma_server,"serve","--model",GEMMA,"--drafter",GEMMA_DRAFT,"--max-concurrent","1","--max-tokens","2400","--chat-template-args",'{"enable_thinking":false}',"--port","8100","--host","127.0.0.1"],"gemma-model"))
        processes.append(start([qwen_server,"--model",QWEN,"--draft-model",QWEN_DRAFT,"--port","8101",*common],"qwen-model"))
        print("Arena local: loading Gemma and Qwen (first run downloads resumably through the Hugging Face cache)…",flush=True)
        wait("http://127.0.0.1:8100/health",processes[0]); wait("http://127.0.0.1:8101/health",processes[1])
        gateway_env={**os.environ,"ARENA_DIRECTOR_TOKEN":director_token,"COUNCIL_TRAINING_DIR":str(STATE)}
        processes.append(start([gateway_python,str(ROOT/"local"/"gateway.py"),"--role","gemma","--model",GEMMA,"--upstream","http://127.0.0.1:8100/v1/chat/completions","--port","8000"],"gemma-gateway",gateway_env))
        processes.append(start([gateway_python,str(ROOT/"local"/"gateway.py"),"--role","qwen","--model",QWEN,"--upstream","http://127.0.0.1:8101/v1/chat/completions","--port","8001"],"qwen-gateway",gateway_env))
        wait("http://127.0.0.1:8000/health",processes[2],1); wait("http://127.0.0.1:8001/health",processes[3],1)
        env={**os.environ,"ARENA_LOCAL":"1","ARENA_PROFILE":"local","STUDIO_DIRECT_CHAT_ENABLED":"1","ARENA_DATA_DIR":str(ARENA_STATE),"COUNCIL_TRAINING_DIR":str(STATE),"HIVE_STUDIO_TOKEN":token,"GEMMA_GATEWAY":"http://127.0.0.1:8000/v1/chat/completions","QWEN_GATEWAY":"http://127.0.0.1:8001/v1/chat/completions","DIRECTOR_GATEWAY":"http://127.0.0.1:8001/v1/chat/completions","DIRECTOR_MODEL":"director","ARENA_DIRECTOR_TOKEN":director_token,"GEMMA_HEALTH_URL":"http://127.0.0.1:8000/v1/models","QWEN_HEALTH_URL":"http://127.0.0.1:8001/v1/models"}
        replica=os.environ.get("ARENA_REPLICA_DIR");
        if replica: env["ARENA_REPLICA_DIR"]=replica
        processes.append(start(["npm","run","dev","--","--hostname","127.0.0.1","--port",PORT],"web",env))
        processes.append(start([gateway_python,str(ROOT/"orchestrator"/"discourse_scheduler.py")],"discourse-scheduler",env))
        wait(f"http://127.0.0.1:{PORT}/api/health",processes[4],2)
        print(f"Arena → http://127.0.0.1:{PORT}\nOperator key file → {token_path}\nLogs → {LOGS}\nPress Ctrl-C to stop all six local services.",flush=True)
        signal.pause()
    except KeyboardInterrupt: pass
    finally:
        for process in reversed(processes):
            if process.poll() is None: process.terminate()
        for process in reversed(processes):
            try: process.wait(timeout=10)
            except subprocess.TimeoutExpired: process.kill()
        dev_vars.unlink(missing_ok=True)

if __name__=="__main__": main()

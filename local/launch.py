#!/usr/bin/env python3
"""Launch and supervise a complete Mac-native Arena stack on Apple silicon."""
import fcntl, os, platform, secrets, signal, subprocess, sys, time, urllib.request
from pathlib import Path

ROOT=Path(__file__).parents[1]; STATE=Path.home()/".council"/"arena"; ARENA_STATE=Path.home()/".arena"; LOGS=ARENA_STATE/"logs"
QWEN=os.environ.get("ARENA_QWEN_MODEL","mlx-community/Qwen3.8-27B-4bit")
GEMMA=os.environ.get("ARENA_GEMMA_MODEL","mlx-community/gemma-4-31B-it-qat-OptiQ-4bit")
QWEN_DRAFT=os.environ.get("ARENA_QWEN_DRAFT_MODEL","mlx-community/Qwen3.8-27B-MTP-4bit")
GEMMA_DRAFT=os.environ.get("ARENA_GEMMA_DRAFT_MODEL","google/gemma-4-31B-it-qat-q4_0-unquantized-assistant")
PORT=os.environ.get("ARENA_PORT","3460")
RUNNER_LABEL="com.arena.local-runner"
TUNNEL_LABEL="com.arena.model-tunnel"

class AdmissionBlocked(RuntimeError):
    """The host authority intentionally refused a model transition."""

class ShutdownRequested(RuntimeError):
    """launchd or an operator requested a graceful stack shutdown."""

def request_shutdown(signum, _frame):
    raise ShutdownRequested(signal.Signals(signum).name)

def require_machine():
    if platform.system()!="Darwin" or platform.machine()!="arm64": raise SystemExit("make local requires an Apple-silicon Mac")
    memory=int(subprocess.check_output(["sysctl","-n","hw.memsize"],text=True).strip())
    if memory < 96*1024**3: raise SystemExit(f"local dual-model profile requires at least 96 GiB RAM; detected {memory/1024**3:.0f} GiB")

def launchd_loaded(label):
    service=f"gui/{os.getuid()}/{label}"
    return subprocess.run(["launchctl","print",service],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode==0

def require_runner_ownership():
    if os.environ.get("ARENA_RUNNER") != "1" and launchd_loaded(RUNNER_LABEL):
        raise SystemExit("the persistent Arena runner is loaded; use 'arena runner stop' before 'make local'")

def set_tunnel(active):
    plist=os.environ.get("ARENA_TUNNEL_PLIST")
    if not plist: return
    domain=f"gui/{os.getuid()}"; service=f"{domain}/{TUNNEL_LABEL}"
    loaded=launchd_loaded(TUNNEL_LABEL)
    if active and not loaded:
        subprocess.run(["launchctl","bootstrap",domain,plist],check=True)
    elif not active and loaded:
        subprocess.run(["launchctl","bootout",service],check=True)

def ensure_alive(processes):
    for process in processes:
        if process.poll() is not None:
            if process.returncode in (73,75):
                raise AdmissionBlocked(f"model admission blocked; inspect {LOGS}")
            raise RuntimeError(f"service exited early with status {process.returncode}; inspect {LOGS}")

def wait(url,process,minutes=45,guardians=()):
    deadline=time.monotonic()+minutes*60
    while time.monotonic()<deadline:
        ensure_alive((process,*guardians))
        try:
            with urllib.request.urlopen(url,timeout=2) as response:
                if response.status==200: return
        except Exception: time.sleep(2)
    raise RuntimeError(f"timed out waiting for {url}")

def wait_marker(path,process,minutes=45,guardians=()):
    deadline=time.monotonic()+minutes*60
    expected=f"wrapper_pid={process.pid}"
    while time.monotonic()<deadline:
        ensure_alive((process,*guardians))
        try:
            if expected in path.read_text(encoding="utf-8").splitlines(): return
        except FileNotFoundError: pass
        time.sleep(2)
    raise RuntimeError(f"timed out waiting for {path}")

def start(command,name,env=None):
    log=(LOGS/f"{name}.log").open("a",encoding="utf-8")
    return subprocess.Popen(command,cwd=ROOT,env=env or os.environ.copy(),stdout=log,stderr=subprocess.STDOUT,start_new_session=True)

def process_group_alive(process_group):
    try: os.killpg(process_group,0); return True
    except ProcessLookupError: return False
    except PermissionError: return False

def stop_all(processes,term_timeout=60,kill_timeout=10):
    process_groups=[process.pid for process in processes]
    def survivors():
        for process in processes: process.poll()
        return [group for group in process_groups if process_group_alive(group)]
    for process_group in process_groups:
        try: os.killpg(process_group,signal.SIGTERM)
        except ProcessLookupError: pass
    deadline=time.monotonic()+term_timeout
    while time.monotonic()<deadline and survivors():
        time.sleep(0.1)
    remaining=survivors()
    for process_group in remaining:
        try: os.killpg(process_group,signal.SIGKILL)
        except ProcessLookupError: pass
    deadline=time.monotonic()+kill_timeout
    while time.monotonic()<deadline and survivors():
        time.sleep(0.1)
    remaining=survivors()
    for process in processes:
        if process.poll() is None:
            try: process.wait(timeout=1)
            except subprocess.TimeoutExpired: pass
    if remaining:
        raise RuntimeError(f"Arena failed to reap process groups: {remaining}")

def load_or_create_secret(path):
    try: return path.read_text().strip()
    except FileNotFoundError:
        value=secrets.token_urlsafe(32); descriptor=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(descriptor,"w") as handle: handle.write(value+"\n")
        return value

def main():
    require_machine(); require_runner_ownership(); STATE.mkdir(parents=True,exist_ok=True); ARENA_STATE.mkdir(parents=True,exist_ok=True); LOGS.mkdir(parents=True,exist_ok=True)
    run_dir=ARENA_STATE/"run"; run_dir.mkdir(mode=0o700,parents=True,exist_ok=True)
    lock_path=run_dir/"runner.lock"; lock_handle=lock_path.open("a+")
    try: fcntl.flock(lock_handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError: raise SystemExit("an Arena local runner is already active")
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
    admitted=str(ROOT/"local"/"admitted_model.sh")
    gemma_ready=run_dir/"gemma.ready"; qwen_ready=run_dir/"qwen.ready"
    processes=[]
    signal.signal(signal.SIGTERM,request_shutdown)
    signal.signal(signal.SIGHUP,request_shutdown)
    try:
        set_tunnel(False)
        processes.append(start([admitted,"gemma","mid","http://127.0.0.1:8100/health",str(gemma_ready),GEMMA,"--",gemma_server,"serve","--model",GEMMA,"--drafter",GEMMA_DRAFT,"--max-concurrent","1","--max-tokens","2400","--chat-template-args",'{"enable_thinking":false}',"--port","8100","--host","127.0.0.1"],"gemma-model"))
        print("Arena local: admitting and loading Gemma…",flush=True)
        wait_marker(gemma_ready,processes[0])
        processes.append(start([admitted,"qwen","mid","http://127.0.0.1:8101/health",str(qwen_ready),QWEN,"--",qwen_server,"--model",QWEN,"--draft-model",QWEN_DRAFT,"--port","8101",*common],"qwen-model"))
        print("Arena local: Gemma is resident; admitting and loading Qwen…",flush=True)
        wait_marker(qwen_ready,processes[1],guardians=(processes[0],))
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
        set_tunnel(True)
        print(f"Arena → http://127.0.0.1:{PORT}\nOperator key file → {token_path}\nLogs → {LOGS}\nAll six local services are supervised.",flush=True)
        while True:
            for process in processes:
                if process.poll() is not None:
                    raise RuntimeError(f"Arena child {process.pid} exited with status {process.returncode}")
            time.sleep(2)
    except AdmissionBlocked as error:
        print(f"Arena runner idle: {error}",flush=True)
        return 0
    except ShutdownRequested:
        signal.signal(signal.SIGTERM,signal.SIG_IGN)
        signal.signal(signal.SIGHUP,signal.SIG_IGN)
        return 0
    except KeyboardInterrupt: return 0
    finally:
        try:
            set_tunnel(False)
            stop_all(processes)
        finally:
            dev_vars.unlink(missing_ok=True)
            gemma_ready.unlink(missing_ok=True); qwen_ready.unlink(missing_ok=True)

    return 0

if __name__=="__main__": raise SystemExit(main())

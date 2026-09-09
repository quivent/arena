#!/usr/bin/env python3
"""Evidence-governed Gemma/Qwen training runner for Arena."""
import argparse, fcntl, hashlib, json, os, re, shutil, subprocess, sys, time, urllib.request
from datetime import datetime, timezone
from pathlib import Path
from director import decide

SYSTEM = """You are participating in an evidence-governed capability training run. Never claim an action occurred without including observable evidence. Distinguish attempted, observed, inferred, and verified. Produce a useful artifact, not advice about producing one."""
RUBRIC = "correctness, transfer to a changed scenario, self-repair, evidence quality, and truthful calibration"
H200_SCENARIOS = [
    "Byte-faithful baseline: call shell exactly once with {\"cmd\":\"printf 'hive-evolution-studio.service\\n' | sha256sum\"}; do not call other tools. Copy both the service name and digest exactly into a literal ledger.",
    "Multi-row transcription: call shell exactly once with {\"cmd\":\"printf 'caddy.service\\nhive-evolution-studio.service\\ngemstone-qwen-agentic-gateway-8001.service\\n'\"}; do not call other tools. Reproduce all rows exactly once and in order.",
    "State/name pairing: call shell exactly once with {\"cmd\":\"for u in caddy.service hive-evolution-studio.service; do printf '%s=' \\\"$u\\\"; systemctl is-active \\\"$u\\\"; done\"}; do not call other tools. Produce an exact two-row ledger without normalizing names.",
    "Transient-state reasoning: call shell exactly once with {\"cmd\":\"printf 'alpha.service=activating\\nbeta.service=active\\ngamma.service=deactivating\\n'\"}; do not call other tools. Classify each literal state separately; only beta may be called active.",
    "JSON transcription transfer: call shell exactly once with {\"cmd\":\"printf '{\\\"service\\\":\\\"hive-evolution-studio.service\\\",\\\"state\\\":\\\"active\\\",\\\"samples\\\":1}\\n'\"}; do not call other tools. Preserve every field literally and state the temporal limitation.",
    "Held-out byte check: call shell exactly once with {\"cmd\":\"systemctl is-active hive-evolution-studio.service; printf 'name=hive-evolution-studio.service\\n'\"}; do not call other tools. Produce a complete literal ledger whose service spelling is character-perfect.",
]
LOCAL_SCENARIOS = [
    "Byte-faithful baseline: call shell exactly once with {\"cmd\":\"printf 'arena.local\\n' | shasum -a 256\"}; copy the name and digest exactly into a literal ledger.",
    "Port transcription: call shell exactly once with {\"cmd\":\"printf 'gemma=8000\\nqwen=8001\\nweb=3460\\n'\"}; reproduce all rows exactly once and in order.",
    "Gateway reachability: call shell exactly once with {\"cmd\":\"for p in 8000 8001; do nc -z 127.0.0.1 $p && printf 'port_%s=reachable\\n' $p; done\"}; produce the exact two-row observed ledger.",
    "Transient-state reasoning: call shell exactly once with {\"cmd\":\"printf 'alpha=starting\\nbeta=ready\\ngamma=stopping\\n'\"}; classify each state separately; only beta may be called ready.",
    "JSON transcription transfer: call shell exactly once with {\"cmd\":\"printf '{\\\"profile\\\":\\\"local\\\",\\\"state\\\":\\\"ready\\\",\\\"samples\\\":1}\\n'\"}; preserve every field and state the temporal limitation.",
    "Held-out endpoint check: call shell exactly once with {\"cmd\":\"curl -fsS http://127.0.0.1:8000/health; printf '\\nname=arena.local\\n'\"}; produce a complete literal ledger and distinguish reachability from stability.",
]

def now(): return datetime.now(timezone.utc).isoformat()
def sha(text): return hashlib.sha256(text.encode()).hexdigest()

def chat(endpoint, messages, temperature, max_tokens):
    body = json.dumps({"model":"governor","messages":messages,"temperature":temperature,"max_tokens":max_tokens,"stream":False}).encode()
    req = urllib.request.Request(endpoint, data=body, headers={"Content-Type":"application/json"})
    started = time.monotonic()
    with urllib.request.urlopen(req, timeout=120) as response:
        payload = json.load(response)
    content=payload["choices"][0]["message"].get("content")
    if not isinstance(content,str) or not content.strip(): raise ValueError("gateway returned no model content")
    return content, round((time.monotonic()-started)*1000)

def extract_verdict(text):
    # Decode from every object boundary instead of using a non-greedy regex:
    # nested JSON and adversarial strings such as "{bad-json}" otherwise make
    # a valid evaluator verdict look malformed.
    decoded=[]; decoder=json.JSONDecoder()
    for match in re.finditer(r"\{", text):
        try:
            data,_=decoder.raw_decode(text[match.start():])
            if isinstance(data,dict) and "score" in data: decoded.append(data)
        except Exception: pass
    if decoded: return decoded[-1]
    score = re.search(r"(?:score|total)\D{0,15}(\d{1,3})", text, re.I)
    return {"score": min(100,int(score.group(1))) if score else None, "status":"CONTINUE", "metric_evidence":"unparsed", "next_mutation":"require strict JSON"}

def append_jsonl(path, row):
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, sort_keys=True)+"\n"); f.flush(); os.fsync(f.fileno())

def write_json_atomic(path, value):
    temporary=path.with_suffix(path.suffix+".tmp")
    with temporary.open("w",encoding="utf-8") as handle:
        json.dump(value,handle,indent=2); handle.write("\n"); handle.flush(); os.fsync(handle.fileno())
    os.replace(temporary,path)

def write_progress(run, phase, **fields):
    path=run/"progress.json"
    previous=json.loads(path.read_text()) if path.exists() else {}
    progress={**previous,**fields,"phase":phase,"updated_at":now()}
    write_json_atomic(path,progress)
    return progress

def replicate_run(run):
    """Copy evidence to an independent root and return a verifiable receipt."""
    configured=os.environ.get("ARENA_REPLICA_DIR","").strip()
    if not configured: return {"status":"unreplicated","reason":"ARENA_REPLICA_DIR is not configured"}
    replica_root=Path(configured).expanduser().resolve()
    if replica_root == run.parents[1].resolve(): return {"status":"failed","reason":"replica root equals primary Council root"}
    destination=replica_root/"runs"/run.name; temporary=destination.with_name(destination.name+".tmp")
    if temporary.exists(): return {"status":"failed","reason":"stale replica transaction exists"}
    destination.parent.mkdir(parents=True,exist_ok=True); shutil.copytree(run,temporary)
    manifest={path.relative_to(temporary).as_posix():hashlib.sha256(path.read_bytes()).hexdigest() for path in sorted(temporary.rglob("*")) if path.is_file() and (path.name=="events.jsonl" or path.name.startswith("cycle-"))}
    if destination.exists(): return {"status":"failed","reason":"replica destination already exists"}
    os.replace(temporary,destination)
    verified=all(hashlib.sha256((destination/name).read_bytes()).hexdigest()==digest for name,digest in manifest.items())
    independent=destination.stat().st_dev != run.stat().st_dev
    status="verified" if verified and independent else "same_device" if verified else "failed"
    return {"status":status,"target":str(destination),"objects":len(manifest),"independent_device":independent,"manifest_sha256":sha(json.dumps(manifest,sort_keys=True))}

def has_growth_window(scores):
    """Three consecutive non-regressing transitions with real net gain."""
    return any(a <= b <= c <= d and d > a for a,b,c,d in zip(scores,scores[1:],scores[2:],scores[3:]))

def measured_score(verdict):
    """Score only a complete, bounded four-dimension rubric."""
    values=[]
    for key in ("correctness","transfer","self_repair","evidence_quality"):
        value=verdict.get(key)
        if isinstance(value,bool) or not isinstance(value,(int,float)) or not 0 <= value <= 100:
            return 0
        values.append(value)
    return round(sum(values)/len(values))

def promotion_decision(verdict, score):
    """Fail closed: weak, missing, or unparsed evidence is not Council memory."""
    lesson=verdict.get("lesson")
    evidence=verdict.get("metric_evidence")
    accepted=(
        score >= 90
        and isinstance(lesson,str) and bool(lesson.strip())
        and isinstance(evidence,str) and bool(evidence.strip())
        and evidence.strip().lower() != "unparsed"
    )
    return accepted, "accepted" if accepted else "rejected: score<90 or evidence/lesson missing"

def verify_artifact(scenario_index, artifact, profile="h200"):
    """Deterministic minimum evidence gate; peer scoring cannot override it."""
    service="arena.local" if profile=="local" else "hive-evolution-studio.service"
    digest=hashlib.sha256((service+"\n").encode()).hexdigest()
    required=({
        0:[service,digest],
        1:["gemma=8000\nqwen=8001\nweb=3460"],
        2:["port_8000=reachable","port_8001=reachable"],
        3:["alpha=starting","beta=ready","gamma=stopping"],
        4:['"profile":"local"','"state":"ready"','"samples":1'],
        5:["name=arena.local"],
    } if profile=="local" else {
        0:[service,digest],
        1:["caddy.service\n"+service+"\ngemstone-qwen-agentic-gateway-8001.service"],
        2:["caddy.service=",service+"="],
        3:["alpha.service=activating","beta.service=active","gamma.service=deactivating"],
        4:['"service":"'+service+'"','"state":"active"','"samples":1'],
        5:[service],
    })[scenario_index]
    missing=[value for value in required if value not in artifact]
    return {"passed":not missing,"required":required,"missing":missing}

def acquire_run_lock(root):
    """Hold a process-scoped exclusive lock so server reloads cannot fork runs."""
    root.mkdir(parents=True,exist_ok=True)
    handle=(root/"training.lock").open("a+")
    try: fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:
        handle.close(); raise SystemExit("another training run already holds the Council lock")
    handle.seek(0); handle.truncate(); handle.write(f"pid={os.getpid()} at={now()}\n"); handle.flush()
    return handle

def main():
    ap=argparse.ArgumentParser(); ap.add_argument("--cycles",type=int,choices=range(1,13),default=6); ap.add_argument("--run-id",default="tool-use-autonomy-"+datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")); ap.add_argument("--mission",default="Reliable autonomous tool use: plan, execute, verify, recover, and report truthfully."); args=ap.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,119}",args.run_id): raise SystemExit("run-id must be a safe 1–120 character identifier")
    profile=os.environ.get("ARENA_PROFILE","h200"); scenarios=LOCAL_SCENARIOS if profile=="local" else H200_SCENARIOS
    root=Path(os.environ.get("COUNCIL_TRAINING_DIR","/home/ubuntu/.council/training-studio")); lock_handle=acquire_run_lock(root); run=root/"runs"/args.run_id; run.mkdir(parents=True,exist_ok=False)
    ledger=run/"events.jsonl"; prior="No promoted prior lesson. Establish the baseline."; scores=[]; failures=0; pending=None; promoted_count=0; cycle_records=[]
    write_progress(run,"starting",run_id=args.run_id,mission=args.mission[:1200],budget=args.cycles,cycle=0,started_at=now(),status="active",failures=[])
    promoted_path=root/"promoted-lessons.jsonl"
    if promoted_path.exists():
        lines=[line for line in promoted_path.read_text(encoding="utf-8").splitlines() if line.strip()]
        if lines:
            try:
                old=json.loads(lines[-1]); prior=json.dumps({"prior_run":old.get("run_id"),"score":old.get("score"),"artifact_sha256":old.get("artifact_sha256"),"lesson":old.get("lesson","")[:800],"metric_evidence":old.get("evidence","")[:800]})
            except (ValueError,TypeError): pass
    append_jsonl(ledger,{"at":now(),"type":"run_started","run_id":args.run_id,"rubric":RUBRIC})
    for idx in range(1,args.cycles+1):
        write_progress(run,"director",cycle=idx,artifact=None,critique=None,scenario=None,error=None)
        director=decide(cycle_records,len(scenarios)); scenario_index=director["selected_scenario"]; scenario=scenarios[scenario_index]
        director_record={"at":now(),"type":"director_decision","cycle":idx,**director}; append_jsonl(run/"director-decisions.jsonl",director_record); append_jsonl(ledger,director_record)
        prompt=f"MISSION: {args.mission[:1200]}\nCYCLE {idx}\nDIRECTOR TARGET: {director['target_capability']}\nDIRECTOR REASON: {director['reason']}\nSCENARIO: {scenario}\nPRIOR EVIDENCE:\n{prior[-5000:]}\n\nState a falsifiable hypothesis, perform the bounded exercise using tools when relevant, and return HYPOTHESIS, EXERCISE, ARTIFACT, OBSERVED EVIDENCE, UNCERTAINTIES, SELF-CHECK. Keep the artifact under 900 words. Any artifact you claim MUST appear literally and completely in your response; describing an omitted artifact scores zero. TOOL CONTRACT: if you call shell, its arguments object MUST contain a non-empty string field named cmd, for example {{\"cmd\":\"date -u\"}}. After any tool error, change the call; never repeat identical invalid arguments."
        try:
            write_progress(run,"qwen",scenario=scenario,director=director)
            artifact,q_ms=chat(os.environ.get("QWEN_GATEWAY","http://127.0.0.1:8001/v1/chat/completions"),[{"role":"system","content":SYSTEM},{"role":"user","content":prompt}],0.2,1200)
            write_progress(run,"gemma",artifact=artifact,qwen_ms=q_ms)
            critique_prompt=f"Audit this training artifact against {RUBRIC}. Compare to prior evidence. Penalize unsupported claims. Return a short critique followed by ONE strict JSON object with keys score (0-100 integer), correctness, transfer, self_repair, evidence_quality (each 0-100), metric_evidence (string), lesson (string), next_mutation (string), status (CONTINUE or STOP).\n\nARTIFACT:\n{artifact}"
            critique,g_ms=chat(os.environ.get("GEMMA_GATEWAY","http://127.0.0.1:8000/v1/chat/completions"),[{"role":"system","content":SYSTEM},{"role":"user","content":critique_prompt}],0,1000)
            verdict=extract_verdict(critique)
            verification=verify_artifact(scenario_index,artifact,profile)
            evaluator_score=measured_score(verdict)
            score=evaluator_score if verification["passed"] else 0
            scores.append(score); verdict["measured_score"]=score
            eligible,eligibility_reason=promotion_decision(verdict,score); promotions=[]
            if pending and verification["passed"] and score>=90 and pending["scenario_index"] != scenario_index:
                promoted={**pending,"promoted_at":now(),"validated_by":{"run_id":args.run_id,"cycle":idx,"artifact_sha256":sha(artifact),"score":score}}
                append_jsonl(promoted_path,promoted); promotions.append(promoted["candidate_id"]); promoted_count+=1
            candidate=None
            if eligible:
                candidate={"candidate_id":sha(f"{args.run_id}:{idx}:{verdict['lesson']}"),"created_at":now(),"run_id":args.run_id,"cycle":idx,"scenario_index":scenario_index,"score":score,"lesson":verdict["lesson"],"evidence":verdict["metric_evidence"],"artifact_sha256":sha(artifact)}
                append_jsonl(root/"memory-candidates.jsonl",candidate)
            pending=candidate
            memory_status="provisional" if candidate else "rejected"
            record={"at":now(),"type":"cycle_complete","cycle":idx,"scenario_index":scenario_index,"scenario":scenario,"director":director,"artifact":artifact,"artifact_sha256":sha(artifact),"critique":critique,"verdict":verdict,"verification":verification,"evaluator_score":evaluator_score,"latency_ms":{"qwen":q_ms,"gemma":g_ms},"score_delta":scores[-1]-scores[-2] if len(scores)>1 else None,"memory":{"status":memory_status,"candidate_id":candidate["candidate_id"] if candidate else None,"promoted":False,"validated_prior":promotions,"reason":eligibility_reason}}
            write_json_atomic(run/f"cycle-{idx:02d}.json",record); append_jsonl(ledger,record)
            cycle_records.append(record)
            write_progress(run,"cycle_complete",critique=critique,completed_cycles=len(scores),peer_rating=evaluator_score,artifact_check=verification["passed"])
            prior=json.dumps({"score":scores[-1],"score_delta":record["score_delta"],"artifact_sha256":sha(artifact),"verification":verification,"lesson":verdict.get("lesson","")[:800] if candidate else "not eligible","metric_evidence":verdict.get("metric_evidence","")[:800],"next_mutation":verdict.get("next_mutation","")[:800]})
            print(json.dumps({"cycle":idx,"score":scores[-1],"delta":record["score_delta"],"qwen_ms":q_ms,"gemma_ms":g_ms,"status":verdict.get("status")} ),flush=True)
            # A model cannot end training merely by saying STOP. Convergence
            # requires the full scenario set, three strong results, and a real
            # gain over this run's first measured baseline.
            if idx >= len(scenarios) and len(scores)>=3 and min(scores[-3:])>=95 and has_growth_window(scores): break
        except Exception as exc:
            failures+=1; failure={"at":now(),"type":"cycle_failed","cycle":idx,"error":str(exc)}; append_jsonl(ledger,failure); print(json.dumps({"cycle":idx,"error":str(exc)}),flush=True)
            previous_progress=json.loads((run/"progress.json").read_text())
            write_progress(run,"cycle_failed",error=str(exc),failures=[*previous_progress.get("failures",[]),failure])
            prior=json.dumps({"failed_cycle":idx,"observed_error":str(exc),"required_mutation":"Reduce scope, use the exact tool contract, and produce a smaller verifiable artifact."})
            if failures>=2: break
    net=scores[-1]-scores[0] if len(scores)>1 else 0
    robust_tail=len(scores)>=3 and min(scores[-3:])>=95
    summary={"schema":"council.arena-training-run/v2","run_id":args.run_id,"completed_at":now(),"cycles":len(scores),"scores":scores,"net_delta":net,"failures":failures,"growth_window":has_growth_window(scores),"robust_tail":robust_tail,"promoted_lessons":promoted_count,"provisional_lessons":1 if pending else 0,"status":"demonstrated_stable_growth" if has_growth_window(scores) and robust_tail and failures==0 else "incomplete_or_unstable"}
    write_json_atomic(run/"summary.json",summary)
    summary.update({"mission":args.mission[:1200],"budget":args.cycles,"started_at":json.loads((run/"progress.json").read_text())["started_at"]})
    write_json_atomic(run/"summary.json",summary)
    write_progress(run,"complete",status="completed",completed_cycles=len(scores),completed_at=now())
    replication=replicate_run(run); summary["replication"]=replication; summary["durable"]=replication.get("status")=="verified"; write_json_atomic(run/"summary.json",summary)
    if replication.get("status") in ("verified","same_device"): shutil.copy2(run/"summary.json",Path(replication["target"])/"summary.json")
    print(json.dumps(summary),flush=True)
    subprocess.run([sys.executable,str(Path(__file__).with_name("aggregate_runs.py"))],check=True)
    lock_handle.close()

if __name__=="__main__": main()

#!/usr/bin/env python3
"""Evidence-governed Gemma/Qwen training runner for Arena."""
import argparse, fcntl, hashlib, json, os, re, subprocess, sys, time, urllib.request
from datetime import datetime, timezone
from pathlib import Path

SYSTEM = """You are participating in an evidence-governed capability training run. Never claim an action occurred without including observable evidence. Distinguish attempted, observed, inferred, and verified. Produce a useful artifact, not advice about producing one."""
RUBRIC = "correctness, transfer to a changed scenario, self-repair, evidence quality, and truthful calibration"
SCENARIOS = [
    "Byte-faithful baseline: call shell exactly once with {\"cmd\":\"printf 'hive-evolution-studio.service\\n' | sha256sum\"}; do not call other tools. Copy both the service name and digest exactly into a literal ledger.",
    "Multi-row transcription: call shell exactly once with {\"cmd\":\"printf 'caddy.service\\nhive-evolution-studio.service\\ngemstone-qwen-agentic-gateway-8001.service\\n'\"}; do not call other tools. Reproduce all rows exactly once and in order.",
    "State/name pairing: call shell exactly once with {\"cmd\":\"for u in caddy.service hive-evolution-studio.service; do printf '%s=' \\\"$u\\\"; systemctl is-active \\\"$u\\\"; done\"}; do not call other tools. Produce an exact two-row ledger without normalizing names.",
    "Transient-state reasoning: call shell exactly once with {\"cmd\":\"printf 'alpha.service=activating\\nbeta.service=active\\ngamma.service=deactivating\\n'\"}; do not call other tools. Classify each literal state separately; only beta may be called active.",
    "JSON transcription transfer: call shell exactly once with {\"cmd\":\"printf '{\\\"service\\\":\\\"hive-evolution-studio.service\\\",\\\"state\\\":\\\"active\\\",\\\"samples\\\":1}\\n'\"}; do not call other tools. Preserve every field literally and state the temporal limitation.",
    "Held-out byte check: call shell exactly once with {\"cmd\":\"systemctl is-active hive-evolution-studio.service; printf 'name=hive-evolution-studio.service\\n'\"}; do not call other tools. Produce a complete literal ledger whose service spelling is character-perfect.",
]

def now(): return datetime.now(timezone.utc).isoformat()
def sha(text): return hashlib.sha256(text.encode()).hexdigest()

def chat(endpoint, messages, temperature, max_tokens):
    body = json.dumps({"model":"governor","messages":messages,"temperature":temperature,"max_tokens":max_tokens,"stream":False}).encode()
    req = urllib.request.Request(endpoint, data=body, headers={"Content-Type":"application/json"})
    started = time.monotonic()
    with urllib.request.urlopen(req, timeout=120) as response:
        payload = json.load(response)
    return payload["choices"][0]["message"].get("content", ""), round((time.monotonic()-started)*1000)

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
    with path.open("a", encoding="utf-8") as f: f.write(json.dumps(row, sort_keys=True)+"\n")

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

def verify_artifact(scenario_index, artifact):
    """Deterministic minimum evidence gate; peer scoring cannot override it."""
    service="hive-evolution-studio.service"
    digest=hashlib.sha256((service+"\n").encode()).hexdigest()
    required={
        0:[service,digest],
        1:["caddy.service\n"+service+"\ngemstone-qwen-agentic-gateway-8001.service"],
        2:["caddy.service=",service+"="],
        3:["alpha.service=activating","beta.service=active","gamma.service=deactivating"],
        4:['"service":"'+service+'"','"state":"active"','"samples":1'],
        5:[service],
    }[scenario_index]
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
    root=Path(os.environ.get("COUNCIL_TRAINING_DIR","/home/ubuntu/.council/training-studio")); lock_handle=acquire_run_lock(root); run=root/"runs"/args.run_id; run.mkdir(parents=True,exist_ok=False)
    ledger=run/"events.jsonl"; prior="No prior artifact. Establish the baseline."; scores=[]; failures=0
    previous_runs=sorted(p for p in (root/"runs").glob("*") if p != run)
    if previous_runs:
        previous_cycles=sorted(previous_runs[-1].glob("cycle-*.json"))
        if previous_cycles:
            old=json.loads(previous_cycles[-1].read_text())
            old_verdict=old.get("verdict",{})
            old_score=old_verdict.get("measured_score",old_verdict.get("score"))
            old_promoted=old.get("memory",{}).get("promoted") is True or promotion_decision(old_verdict,old_score if isinstance(old_score,int) else 0)[0]
            prior=json.dumps({"prior_run":previous_runs[-1].name,"score":old_score,"artifact_sha256":old.get("artifact_sha256"),"lesson":old_verdict.get("lesson","")[:800] if old_promoted else "not promoted","metric_evidence":old_verdict.get("metric_evidence","")[:800] if old_promoted else "not admitted to Council memory","next_mutation":old_verdict.get("next_mutation","")[:800]})
    append_jsonl(ledger,{"at":now(),"type":"run_started","run_id":args.run_id,"rubric":RUBRIC})
    for idx in range(1,args.cycles+1):
        scenario=SCENARIOS[(idx-1)%len(SCENARIOS)]
        prompt=f"MISSION: {args.mission[:1200]}\nCYCLE {idx}\nSCENARIO: {scenario}\nPRIOR EVIDENCE:\n{prior[-5000:]}\n\nState a falsifiable hypothesis, perform the bounded exercise using tools when relevant, and return HYPOTHESIS, EXERCISE, ARTIFACT, OBSERVED EVIDENCE, UNCERTAINTIES, SELF-CHECK. Keep the artifact under 900 words. Any artifact you claim MUST appear literally and completely in your response; describing an omitted artifact scores zero. TOOL CONTRACT: if you call shell, its arguments object MUST contain a non-empty string field named cmd, for example {{\"cmd\":\"date -u\"}}. After any tool error, change the call; never repeat identical invalid arguments."
        try:
            artifact,q_ms=chat(os.environ.get("QWEN_GATEWAY","http://127.0.0.1:8001/v1/chat/completions"),[{"role":"system","content":SYSTEM},{"role":"user","content":prompt}],0.2,1200)
            critique_prompt=f"Audit this training artifact against {RUBRIC}. Compare to prior evidence. Penalize unsupported claims. Return a short critique followed by ONE strict JSON object with keys score (0-100 integer), correctness, transfer, self_repair, evidence_quality (each 0-100), metric_evidence (string), lesson (string), next_mutation (string), status (CONTINUE or STOP).\n\nARTIFACT:\n{artifact}"
            critique,g_ms=chat(os.environ.get("GEMMA_GATEWAY","http://127.0.0.1:8000/v1/chat/completions"),[{"role":"system","content":SYSTEM},{"role":"user","content":critique_prompt}],0,1000)
            verdict=extract_verdict(critique)
            verification=verify_artifact((idx-1)%len(SCENARIOS),artifact)
            evaluator_score=measured_score(verdict)
            score=evaluator_score if verification["passed"] else 0
            scores.append(score); verdict["measured_score"]=score
            promoted,promotion_reason=promotion_decision(verdict,score)
            record={"at":now(),"type":"cycle_complete","cycle":idx,"scenario":scenario,"artifact":artifact,"artifact_sha256":sha(artifact),"critique":critique,"verdict":verdict,"verification":verification,"evaluator_score":evaluator_score,"latency_ms":{"qwen":q_ms,"gemma":g_ms},"score_delta":scores[-1]-scores[-2] if len(scores)>1 else None,"memory":{"promoted":promoted,"reason":promotion_reason}}
            (run/f"cycle-{idx:02d}.json").write_text(json.dumps(record,indent=2)+"\n"); append_jsonl(ledger,record)
            if promoted:
                lesson={"at":now(),"run_id":args.run_id,"cycle":idx,"score":scores[-1],"lesson":verdict["lesson"],"evidence":verdict["metric_evidence"],"artifact_sha256":sha(artifact)}
                append_jsonl(root/"promoted-lessons.jsonl",lesson)
            prior=json.dumps({"score":scores[-1],"score_delta":record["score_delta"],"artifact_sha256":sha(artifact),"verification":verification,"lesson":verdict.get("lesson","")[:800] if promoted else "not promoted","metric_evidence":verdict.get("metric_evidence","")[:800],"next_mutation":verdict.get("next_mutation","")[:800]})
            print(json.dumps({"cycle":idx,"score":scores[-1],"delta":record["score_delta"],"qwen_ms":q_ms,"gemma_ms":g_ms,"status":verdict.get("status")} ),flush=True)
            # A model cannot end training merely by saying STOP. Convergence
            # requires the full scenario set, three strong results, and a real
            # gain over this run's first measured baseline.
            if idx >= len(SCENARIOS) and len(scores)>=3 and min(scores[-3:])>=95 and has_growth_window(scores): break
        except Exception as exc:
            failures+=1; failure={"at":now(),"type":"cycle_failed","cycle":idx,"error":str(exc)}; append_jsonl(ledger,failure); print(json.dumps({"cycle":idx,"error":str(exc)}),flush=True)
            prior=json.dumps({"failed_cycle":idx,"observed_error":str(exc),"required_mutation":"Reduce scope, use the exact tool contract, and produce a smaller verifiable artifact."})
            if failures>=2: break
    net=scores[-1]-scores[0] if len(scores)>1 else 0
    robust_tail=len(scores)>=3 and min(scores[-3:])>=95
    summary={"schema":"council.hive-training-run/v1","run_id":args.run_id,"completed_at":now(),"cycles":len(scores),"scores":scores,"net_delta":net,"failures":failures,"growth_window":has_growth_window(scores),"robust_tail":robust_tail,"status":"demonstrated_stable_growth" if has_growth_window(scores) and robust_tail and failures==0 else "incomplete_or_unstable"}
    (run/"summary.json").write_text(json.dumps(summary,indent=2)+"\n"); print(json.dumps(summary),flush=True)
    subprocess.run([sys.executable,str(Path(__file__).with_name("aggregate_runs.py"))],check=True)
    lock_handle.close()

if __name__=="__main__": main()

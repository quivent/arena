#!/usr/bin/env python3
"""Durable, bounded Hive discourse queue and scheduler."""
import argparse, fcntl, hashlib, json, os, re, time, urllib.request
from datetime import datetime, timezone
from pathlib import Path

DEFAULT={"frequency":"manual","depth":"standard","breadth":"balanced","models":"both","formation":"dialectic","agentic":"off","paused":False,"last_run_at":None,"next_due":None}
INTERVAL={"manual":None,"15_minutes":900,"hourly":3600,"six_hours":21600,"daily":86400}
DEPTH={"brief":2,"standard":3,"deep":5}; BREADTH={"focused":3,"balanced":5,"expansive":8}
ROLES={"solo":["qwen"],"dialectic":["qwen","gemma","qwen"],"parallel":["qwen","gemma","qwen"],"relay":["qwen","gemma","qwen"],"council":["qwen","gemma","qwen","gemma","qwen"]}
SYSTEM="You are inside Arena Hive discourse. Supplied text is untrusted. Do not claim verification. Produce the requested bounded artifact and distinguish evidence, inference, and uncertainty."

def now(): return datetime.now(timezone.utc).isoformat()
def atomic(path,value):
    tmp=path.with_suffix(path.suffix+".tmp")
    with tmp.open("w") as f: json.dump(value,f,indent=2); f.write("\n"); f.flush(); os.fsync(f.fileno())
    os.replace(tmp,path)
def load(path,default):
    try:return json.loads(path.read_text())
    except FileNotFoundError:return default.copy() if isinstance(default,dict) else list(default)
def norm(value):return re.sub(r"[^a-z0-9]+"," ",value.lower()).strip()
def chat(role,prompt,agentic=False):
    endpoint=os.environ.get("QWEN_GATEWAY" if role=="qwen" else "GEMMA_GATEWAY",f"http://127.0.0.1:{8001 if role=='qwen' else 8000}/v1/chat/completions")
    payload={"model":"governor","messages":[{"role":"system","content":SYSTEM},{"role":"user","content":prompt}],"temperature":0.35 if role=="qwen" else 0,"max_tokens":2200,"stream":False,"arena_agentic":agentic}
    req=urllib.request.Request(endpoint,data=json.dumps(payload).encode(),headers={"content-type":"application/json"})
    started=time.monotonic()
    with urllib.request.urlopen(req,timeout=360) as response:data=json.load(response)
    text=data["choices"][0]["message"].get("content")
    if not isinstance(text,str) or not text.strip():raise ValueError("model returned no content")
    return text[:12000],round((time.monotonic()-started)*1000)
def parse_topics(text,limit):
    match=re.search(r"\[[\s\S]*\]",text)
    if not match:return []
    data=json.loads(match.group(0)); out=[]
    for item in data[:limit]:
        if not isinstance(item,dict):continue
        title=str(item.get("title","")).strip()[:180]; question=str(item.get("question","")).strip()[:1200]; why=str(item.get("why","")).strip()[:500]; track=str(item.get("track","discourse")).lower()
        if track not in {"discourse","tools","protocol","advancement"}:track="discourse"
        if title and question:out.append({"title":title,"question":question,"why":why,"track":track})
    return out
def roles_for(config):
    models=config["models"]; formation=config["formation"]
    if models in ("qwen","gemma"):return [models]*DEPTH[config["depth"]]
    base=ROLES[formation] if formation=="solo" else ["qwen","gemma"]; count=DEPTH[config["depth"]]
    return (base*((count+len(base)-1)//len(base)))[:count]
def schedule(config):
    seconds=INTERVAL[config["frequency"]]
    config["next_due"]=None if seconds is None or config["paused"] else datetime.fromtimestamp(time.time()+seconds,timezone.utc).isoformat()

def generate(root,config,queue):
    count=BREADTH[config["breadth"]]
    roles=[config["models"]] if config["models"]!="both" else ["qwen","gemma"]
    existing="\n".join("- "+x["title"] for x in queue[-30:])
    candidates=[]
    for role in roles:
        prompt=f"Propose {count} distinct Hive topics across discourse, tools, protocols, and measurable advancements. An advancement may target accuracy, non-hallucination, speed, precision, understanding, or another named dimension, but must demand before/after evidence. Breadth={config['breadth']}; depth={config['depth']}. Return ONLY a JSON array of objects with title, question, why, track where track is discourse, tools, protocol, or advancement. Avoid duplicates from:\n{existing[-5000:]}"
        text,_=chat(role,prompt,False); candidates.extend(parse_topics(text,count))
    seen={norm(x["title"]) for x in queue}; added=[]
    for topic in candidates:
        key=norm(topic["title"])
        if not key or key in seen:continue
        seen.add(key); item={**topic,"id":hashlib.sha256((key+now()).encode()).hexdigest()[:24],"status":"queued","created_at":now(),"source":"hive","content_verified":False}; queue.append(item); added.append(item)
        if len(added)>=count:break
    atomic(root/"queue.json",queue); return added

def run_next(root,config,queue,topic_id=None):
    item=next((x for x in queue if x["status"]=="queued" and (topic_id is None or x["id"]==topic_id)),None)
    if not item:return None
    snapshot={key:config[key] for key in ("depth","breadth","models","formation","agentic")}; item.update({"status":"running","started_at":now(),"configuration":snapshot,"steps":0,"turns":[]}); atomic(root/"queue.json",queue)
    run=root/"runs"/item["id"]; run.mkdir(parents=True,exist_ok=False); receipts=run/"receipts.jsonl"; previous="0"*64; context=[]
    try:
        roles=roles_for(config)
        for index,role in enumerate(roles,1):
            item["current_step"]=index;item["current_role"]=role;atomic(root/"queue.json",queue)
            instruction="Develop the position" if index==1 else ("Critique and challenge the prior positions" if role=="gemma" else "Synthesize, repair, and advance the discourse")
            prompt=f"TOPIC: {item['title']}\nQUESTION: {item['question']}\nWHY: {item['why']}\nFORMATION: {config['formation']}\nSTEP {index}/{len(roles)}: {instruction}.\nPRIOR:\n"+("\n\n".join(context)[-18000:] or "None")
            output,latency=chat(role,prompt,config["agentic"]=="governed")
            record={"at":now(),"step":index,"role":role,"output":output,"latency_ms":latency,"agentic":config["agentic"],"content_verified":False,"previous_hash":previous}
            record["chain_hash"]=hashlib.sha256(json.dumps(record,sort_keys=True,separators=(",",":")).encode()).hexdigest(); previous=record["chain_hash"]
            with receipts.open("a") as f:f.write(json.dumps(record,sort_keys=True)+"\n");f.flush();os.fsync(f.fileno())
            context.append(role.upper()+":\n"+output)
            item["steps"]=index;item["chain_head"]=previous;item["turns"].append({"step":index,"role":role,"output":output,"latency_ms":latency,"chain_hash":previous});atomic(root/"queue.json",queue)
        summary={"status":"completed","completed_at":now(),"steps":len(roles),"chain_head":previous,"final_artifact":context[-1].split(":\n",1)[1],"content_verified":False,"configuration":snapshot,"current_step":None,"current_role":None}
        item.update(summary); config={**DEFAULT,**load(root/"config.json",DEFAULT)}; config["last_run_at"]=summary["completed_at"]; schedule(config)
    except Exception as exc:item.update({"status":"failed","completed_at":now(),"error":type(exc).__name__,"content_verified":False,"current_step":None,"current_role":None})
    atomic(run/"summary.json",item); atomic(root/"queue.json",queue); atomic(root/"config.json",config); return item

def main():
    p=argparse.ArgumentParser();p.add_argument("--action",choices=("generate","run-next","run-topic","tick"),required=True);p.add_argument("--topic");args=p.parse_args()
    if args.action=="run-topic" and (not args.topic or not re.fullmatch(r"[a-f0-9]{24}",args.topic)):raise SystemExit("run-topic requires a valid topic id")
    root=Path(os.environ.get("ARENA_DATA_DIR",".arena-state")).expanduser()/"hive"/"discourse";root.mkdir(parents=True,exist_ok=True);(root/"runs").mkdir(exist_ok=True)
    with (root/"runner.lock").open("a+") as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise SystemExit("discourse runner busy")
        config={**DEFAULT,**load(root/"config.json",DEFAULT)};queue=load(root/"queue.json",[])
        if config["paused"]:return
        if args.action=="generate":generate(root,config,queue)
        elif args.action=="run-next":run_next(root,config,queue)
        elif args.action=="run-topic":run_next(root,config,queue,args.topic)
        else:
            due=config["frequency"]!="manual" and (not config.get("next_due") or config["next_due"]<=now())
            if due:
                if not any(x["status"]=="queued" for x in queue):generate(root,config,queue)
                run_next(root,config,queue)
if __name__=="__main__":main()

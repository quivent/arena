#!/usr/bin/env python3
import json, subprocess, time, urllib.request
from datetime import datetime, timezone
from pathlib import Path

out=Path('/home/ubuntu/.council/training-studio/stability-20260908.jsonl')
targets=['http://127.0.0.1:8000/health','http://127.0.0.1:8001/health','http://127.0.0.1:8450/api/health','https://arena.sakure.network/']
for sample in range(1,21):
    row={'at':datetime.now(timezone.utc).isoformat(),'sample':sample,'targets':{},'gpu':{}}
    for url in targets:
        started=time.monotonic()
        try:
            with urllib.request.urlopen(url,timeout=8) as response:
                response.read(4096); row['targets'][url]={'status':response.status,'latency_ms':round((time.monotonic()-started)*1000)}
        except Exception as exc: row['targets'][url]={'error':str(exc),'latency_ms':round((time.monotonic()-started)*1000)}
    try:
        raw=subprocess.check_output(['nvidia-smi','--query-gpu=utilization.gpu,memory.used','--format=csv,noheader,nounits'],text=True,timeout=5).strip().split(',')
        row['gpu']={'utilization_pct':int(raw[0]),'memory_used_mib':int(raw[1])}
    except Exception as exc: row['gpu']={'error':str(exc)}
    with out.open('a') as f: f.write(json.dumps(row,sort_keys=True)+'\n')
    print(json.dumps({'sample':sample,'failures':sum('error' in v for v in row['targets'].values()),'max_latency_ms':max(v['latency_ms'] for v in row['targets'].values()),'gpu':row['gpu']}),flush=True)
    if sample<20: time.sleep(30)

#!/usr/bin/env python3
import json, os, statistics
from datetime import datetime, timezone
from pathlib import Path

root=Path(os.environ.get('COUNCIL_TRAINING_DIR','/home/ubuntu/.council/training-studio'))
runs=[]; cycles=[]
for directory in sorted((root/'runs').glob('*')):
    summary=directory/'summary.json'
    if not summary.exists(): continue
    s=json.loads(summary.read_text()); runs.append(s)
    for path in sorted(directory.glob('cycle-*.json')):
        d=json.loads(path.read_text()); v=d.get('verdict',{}); score=v.get('measured_score',v.get('score'))
        cycles.append({'run_id':directory.name,'cycle':d.get('cycle'),'score':score,'delta':d.get('score_delta'),'artifact_sha256':d.get('artifact_sha256'),'latency_ms':d.get('latency_ms',{}),'lesson':v.get('lesson') if isinstance(v.get('lesson'),str) else '','evidence':v.get('metric_evidence') if isinstance(v.get('metric_evidence'),str) else ''})
scores=[c['score'] for c in cycles if isinstance(c['score'],int)]
latencies=[sum(c['latency_ms'].values()) for c in cycles if c['latency_ms']]
def read_jsonl(path):
    if not path.exists(): return []
    rows=[]
    for line in path.read_text(encoding='utf-8').splitlines():
        try: rows.append(json.loads(line))
        except ValueError: continue
    return rows
promoted=read_jsonl(root/'promoted-lessons.jsonl'); candidates=read_jsonl(root/'memory-candidates.jsonl')
lessons=[]; seen=set()
for row in promoted:
    identity=row.get('candidate_id') or ' '.join(str(row.get('lesson','')).lower().split())
    if identity and identity not in seen: seen.add(identity); lessons.append(row)
promoted_ids={row.get('candidate_id') for row in promoted if row.get('candidate_id')}
unpromoted=sum(1 for row in candidates if row.get('candidate_id') not in promoted_ids)
report={'schema':'council.arena-hour-report/v3','generated_at':datetime.now(timezone.utc).isoformat(),'runs':len(runs),'cycles':len(cycles),'scored_cycles':len(scores),'score_min':min(scores) if scores else None,'score_max':max(scores) if scores else None,'score_mean':round(statistics.mean(scores),2) if scores else None,'zero_score_cycles':sum(s==0 for s in scores),'high_quality_cycles':sum(s>=95 for s in scores),'runtime_failures':sum(r.get('failures',0) for r in runs),'stable_growth_runs':[r['run_id'] for r in runs if r.get('status')=='demonstrated_stable_growth'],'durable_runs':sum(r.get('durable') is True for r in runs),'median_cycle_latency_ms':round(statistics.median(latencies)) if latencies else None,'unique_evidence_backed_lessons':len(lessons),'unpromoted_memory_candidates':unpromoted,'latest_run':runs[-1] if runs else None,'lessons':lessons}
(root/'hour-report.json').write_text(json.dumps(report,indent=2)+'\n')
lines=['# Arena — supervised run report','',f"Generated: {report['generated_at']}",'',f"- Runs: {report['runs']}",f"- Measured cycles: {report['cycles']}",f"- Score range / mean: {report['score_min']}–{report['score_max']} / {report['score_mean']}",f"- High-quality cycles (≥95): {report['high_quality_cycles']}",f"- Zero-score cycles: {report['zero_score_cycles']}",f"- Runtime failures: {report['runtime_failures']}",f"- Median full-cycle latency: {report['median_cycle_latency_ms']} ms",f"- Stable-growth runs: {len(report['stable_growth_runs'])}",f"- Independently durable runs: {report['durable_runs']}",f"- Promoted lessons: {report['unique_evidence_backed_lessons']}",f"- Unpromoted candidates: {report['unpromoted_memory_candidates']}",'','## Stable-growth run IDs','']+[f'- `{x}`' for x in report['stable_growth_runs']]
(root/'hour-report.md').write_text('\n'.join(lines)+'\n')
print(json.dumps({k:v for k,v in report.items() if k!='lessons'},indent=2))

import { NextRequest, NextResponse } from "next/server";
import { access, readdir, readFile, realpath, stat } from "node:fs/promises";
import { timingSafeEqual } from "node:crypto";
import path from "node:path";
import snapshotAggregate from "../../../data/hour-report.json";
import snapshotLatest from "../../../data/runs/latest/summary.json";
import snapshotFeedback from "../../../data/model-feedback.json";
import { studioToken, trainingRoot } from "../local-config";

const validId = /^[A-Za-z0-9][A-Za-z0-9._-]{0,119}$/;
const headers = { "cache-control": "no-store" };
async function record(file: string, boundary: string): Promise<Record<string, unknown> | null> {
  try {
    const resolved = await realpath(file);
    if (!resolved.startsWith(boundary + path.sep) || (await stat(resolved)).size > 2_000_000) return null;
    const value = JSON.parse(await readFile(resolved, "utf8"));
    return value && typeof value === "object" && !Array.isArray(value) ? value : null;
  } catch { return null; }
}

export async function GET(req: NextRequest) {
  const expected = await studioToken();
  const supplied = req.headers.get("authorization")?.replace(/^Bearer\s+/i, "");
  if (!expected || !supplied || Buffer.byteLength(expected) !== Buffer.byteLength(supplied) || !timingSafeEqual(Buffer.from(expected), Buffer.from(supplied))) {
    return new NextResponse("operator authorization required", { status: 401, headers });
  }
  const selected = req.nextUrl.searchParams.get("run_id");
  if (selected !== null && !validId.test(selected)) return new NextResponse("invalid run id", { status: 400, headers });
  let root: string;
  try { root = await realpath(trainingRoot()); await access(root); }
  catch {
    if (selected !== null) return new NextResponse("run not found", { status: 404, headers });
    return NextResponse.json({ latest: snapshotLatest, aggregate: snapshotAggregate, feedback: snapshotFeedback, cycle_records: [], runs: [], progress: null, snapshot: true }, { headers });
  }
  const aggregate = await record(path.join(root, "hour-report.json"), root);
  if (aggregate) delete aggregate.lessons;
  let runsRoot: string;
  try { runsRoot = await realpath(path.join(root, "runs")); }
  catch {
    if (selected !== null) return new NextResponse("run not found", { status: 404, headers });
    return NextResponse.json({ latest: null, aggregate, feedback: [], cycle_records: [], runs: [], progress: null, snapshot: false }, { headers });
  }
  const names = (await readdir(runsRoot)).filter(name => validId.test(name));
  const rows: Array<{ id: string; summary: Record<string, unknown> | null; progress: Record<string, unknown> | null; updated: string }> = [];
  for (let offset = 0; offset < names.length; offset += 4) {
    const batch = await Promise.all(names.slice(offset, offset + 4).map(async id => {
      const directory = path.join(runsRoot, id);
      try {
        if (await realpath(directory) !== directory || !(await stat(directory)).isDirectory()) return null;
        const [summary, progress] = await Promise.all([record(path.join(directory, "summary.json"), directory), record(path.join(directory, "progress.json"), directory)]);
        if (!summary && !progress) return null;
        const updated = String(progress?.started_at || summary?.started_at || summary?.completed_at || (await stat(directory)).mtime.toISOString());
        return { id, summary, progress, updated };
      } catch { return null; }
    }));
    for (const row of batch) if (row) rows.push(row);
  }
  rows.sort((a, b) => b.updated.localeCompare(a.updated));
  const chosen = selected !== null ? rows.find(row => row.id === selected) : rows[0];
  if (selected !== null && !chosen) return new NextResponse("run not found", { status: 404, headers });
  const runs = rows.slice(0, 100).map(row => ({ run_id: row.id, mission: row.summary?.mission || row.progress?.mission || "Legacy evaluation", status: row.summary ? "completed" : "last_recorded", cycles: row.summary?.cycles ?? row.progress?.completed_cycles ?? 0, updated_at: row.updated }));
  if (!chosen) return NextResponse.json({ latest: null, aggregate, feedback: [], cycle_records: [], runs, progress: null, snapshot: false }, { headers });
  const directory = path.join(runsRoot, chosen.id);
  const cycleRecords = [];
  for (const name of (await readdir(directory)).filter(name => /^cycle-\d+\.json$/.test(name)).sort()) {
    const cycle = await record(path.join(directory, name), directory);
    if (!cycle) continue;
    cycleRecords.push({ cycle: cycle.cycle, scenario: cycle.scenario, director: cycle.director || null, artifact: String(cycle.artifact || "").slice(0, 12_000), critique: String(cycle.critique || "").slice(0, 12_000), verdict: cycle.verdict || {}, evaluator_score: cycle.evaluator_score ?? null, verification: cycle.verification || null, latency_ms: cycle.latency_ms || {}, memory: cycle.memory || null, artifact_sha256: cycle.artifact_sha256 });
  }
  const scores = cycleRecords.map(cycle => cycle.evaluator_score).filter(score => typeof score === "number");
  const latest = chosen.summary || { run_id: chosen.id, mission: chosen.progress?.mission, cycles: cycleRecords.length, scores, net_delta: 0, failures: Array.isArray(chosen.progress?.failures) ? chosen.progress.failures.length : 0, status: "in_progress" };
  return NextResponse.json({ latest, aggregate, cycle_records: cycleRecords, runs, progress: chosen.progress, feedback: snapshotFeedback, snapshot: false }, { headers });
}

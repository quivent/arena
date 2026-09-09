import { NextResponse } from "next/server";
import { access, readdir, readFile } from "node:fs/promises";
import path from "node:path";
import snapshotAggregate from "../../../data/hour-report.json";
import snapshotLatest from "../../../data/runs/latest/summary.json";
import snapshotFeedback from "../../../data/model-feedback.json";
import { trainingRoot } from "../local-config";

export async function GET() {
  let root = trainingRoot();
  try {
    await access(root);
  } catch {
    root = path.join(process.cwd(), "data");
  }
  try {
    let aggregate = null;
    try {
      aggregate = JSON.parse(
        await readFile(path.join(root, "hour-report.json"), "utf8"),
      );
      delete aggregate.lessons;
    } catch {}
    const names = (await readdir(path.join(root, "runs"))).sort().reverse();
    for (const name of names) {
      try {
        const latest = JSON.parse(
          await readFile(path.join(root, "runs", name, "summary.json"), "utf8"),
        );
        const cycleRecords = [];
        for (const cycleName of (await readdir(path.join(root, "runs", name))).filter((item) => /^cycle-\d+\.json$/.test(item)).sort()) {
          try {
            const cycle = JSON.parse(await readFile(path.join(root, "runs", name, cycleName), "utf8"));
            cycleRecords.push({
              cycle: cycle.cycle,
              scenario: cycle.scenario,
              director: cycle.director || null,
              artifact: String(cycle.artifact || "").slice(0, 12_000),
              critique: String(cycle.critique || "").slice(0, 12_000),
              verdict: cycle.verdict || {},
              verification: cycle.verification || null,
              latency_ms: cycle.latency_ms || {},
              memory: cycle.memory || null,
              artifact_sha256: cycle.artifact_sha256,
            });
          } catch {}
        }
        return NextResponse.json({
          latest,
          aggregate,
          cycle_records: cycleRecords,
          feedback: snapshotFeedback,
          snapshot: false,
        }, { headers: { "cache-control": "no-store" } });
      } catch {
        continue;
      }
    }
  } catch {}
  return NextResponse.json({
    latest: snapshotLatest,
    aggregate: snapshotAggregate,
    feedback: snapshotFeedback,
    cycle_records: [],
    snapshot: true,
  }, { headers: { "cache-control": "no-store" } });
}
